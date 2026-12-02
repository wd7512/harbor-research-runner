"""Listening-socket evidence for machine checks.

On host networking every task container shares one network namespace, so two
concurrent trials of a task that serves on a fixed port collide. While the
oracle machine-check job runs, this probe samples each compose container's
listening TCP sockets. A socket is attributed to a container only when one of
the container's own processes holds its inode, so sockets from other trials in
a shared namespace are not counted.

Coverage fails closed. A sample is complete only when the socket tables were
read and every process's descriptors could be listed. A trial project is
reported port-free (empty) only when every container observed for it had at
least one complete sample. Ports found in any sample are always kept, so an
incomplete project that was seen listening still reports those ports.

Sampling guarantee: a round starts every `interval_s` (default 1 s), or as soon
as the previous round finishes if it took longer. A round lists the running
compose containers and probes up to `max_workers` of them at once, each with a
`_EXEC_TIMEOUT_S` limit. A listener that exists only between two rounds of its
container can be missed.
"""

from __future__ import annotations

import logging
import re
import subprocess
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from types import TracebackType

from harbor_research_runner import defaults
from harbor_research_runner.docker_host.proxy_socket import RELAY_SERVICE

logger = logging.getLogger(__name__)

PROBE_INTERVAL_S = 1.0
PROBE_WORKERS = 8
_EXEC_TIMEOUT_S = 10
_COMPOSE_SUFFIX = "__env"
_MARK = "--hrr-listen-probe--"
_LISTEN_STATE = "0A"
# cat the socket tables, then list every visible process's descriptors with
# errors kept. `exit 0` because ls exits non-zero when a process ends mid-listing;
# completeness is judged from the output.
_SCRIPT = (
    "cat /proc/net/tcp /proc/net/tcp6 2>/dev/null; "
    f"echo {_MARK}; "
    "ls -l /proc/[0-9]*/fd 2>&1; exit 0"
)
_SOCKET_RE = re.compile(r"socket:\[(\d+)\]")
# ls reports a process that exited mid-listing as missing: harmless. Any other
# error (permission denied, for example) means some descriptors went unseen.
_LS_ERROR_RE = re.compile(r"^ls: .*$", re.MULTILINE)
_VANISHED = "No such file or directory"


@dataclass(frozen=True)
class Sample:
    ports: frozenset[int]
    complete: bool


def parse_listeners(text: str) -> Sample | None:
    """Listening TCP ports held by this container's processes; None if nothing was readable."""
    if _MARK not in text:
        return None
    table, _, descriptors = text.partition(_MARK)
    owned = set(_SOCKET_RE.findall(descriptors))
    ports: set[int] = set()
    for line in table.splitlines():
        fields = line.split()
        if len(fields) < 10 or fields[0] == "sl" or fields[3] != _LISTEN_STATE:
            continue
        if fields[9] not in owned:
            continue
        ports.add(int(fields[1].rsplit(":", 1)[1], 16))
    unreadable = [
        line for line in _LS_ERROR_RE.findall(descriptors) if not line.endswith(_VANISHED)
    ]
    complete = "local_address" in table and "->" in descriptors and not unreadable
    return Sample(frozenset(ports), complete)


class ListenProbe:
    """Context manager that samples compose containers until it exits."""

    def __init__(
        self,
        run: Callable = subprocess.run,
        interval_s: float = PROBE_INTERVAL_S,
        max_workers: int = PROBE_WORKERS,
    ) -> None:
        self._run = run
        self._interval_s = interval_s
        self._max_workers = max_workers
        self._ports: dict[str, set[int]] = {}
        self._containers: dict[str, set[str]] = {}
        self._inspected: set[str] = set()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    def __enter__(self) -> ListenProbe:
        self._thread = threading.Thread(target=self._loop, name="listen-probe", daemon=True)
        self._thread.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join()

    def _loop(self) -> None:
        with ThreadPoolExecutor(self._max_workers, thread_name_prefix="listen-probe") as pool:
            while not self._stop.is_set():
                try:
                    self.sample_once(pool)
                except Exception as error:  # missing samples leave tasks unprobed
                    logger.warning("listen probe sample failed: %s", error)
                self._stop.wait(self._interval_s)

    def sample_once(self, pool: ThreadPoolExecutor | None = None) -> None:
        listed = self._run(
            [
                "docker",
                "ps",
                "--filter",
                "label=com.docker.compose.project",
                "--format",
                '{{.ID}}\t{{.Label "com.docker.compose.project"}}'
                '\t{{.Label "com.docker.compose.service"}}',
            ],
            capture_output=True,
            text=True,
            timeout=_EXEC_TIMEOUT_S,
        )
        if listed.returncode != 0:
            return
        targets: list[tuple[str, str]] = []
        for line in listed.stdout.splitlines():
            container, _, rest = line.partition("\t")
            project, _, service = rest.partition("\t")
            if not container or not project.endswith(_COMPOSE_SUFFIX):
                continue
            if service == RELAY_SERVICE:  # HRR's proxy relay listens; the task does not
                continue
            key = project[: -len(_COMPOSE_SUFFIX)]
            with self._lock:
                self._containers.setdefault(key, set()).add(container)
            targets.append((key, container))
        if pool is None:
            for key, container in targets:
                self._probe(key, container)
            return
        futures = [
            pool.submit(self._probe, key, container)
            for key, container in targets
            if not self._stop.is_set()
        ]
        for future in futures:
            future.result()

    def _probe(self, key: str, container: str) -> None:
        if self._stop.is_set():
            return
        try:
            result = self._run(
                ["docker", "exec", container, "sh", "-c", _SCRIPT],
                capture_output=True,
                text=True,
                timeout=_EXEC_TIMEOUT_S,
            )
        except subprocess.TimeoutExpired:
            return
        if result.returncode != 0:
            return
        sample = parse_listeners(result.stdout)
        if sample is None:
            return
        with self._lock:
            self._ports.setdefault(key, set()).update(sample.ports)
            if sample.complete:
                self._inspected.add(container)

    def listeners(self) -> dict[str, frozenset[int] | None]:
        """Per compose project (without `__env`): ports seen, or None when coverage is incomplete.

        A project is absent when none of its containers was ever listed.
        """
        with self._lock:
            out: dict[str, frozenset[int] | None] = {}
            for key, containers in self._containers.items():
                ports = frozenset(self._ports.get(key, defaults.DOCKER_LISTENING_PORTS))
                if ports or containers <= self._inspected:
                    out[key] = ports
                else:
                    out[key] = None
            return out
