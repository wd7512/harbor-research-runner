"""Listening-socket evidence for machine checks.

On host networking every task container shares one network namespace, so two
concurrent trials of a task that serves on a fixed port collide. While the
oracle machine-check job runs, this probe samples each compose container's
listening TCP sockets. A socket is attributed to a container only when one of
the container's own processes holds its inode, so sockets from other trials in
a shared namespace are not counted.
"""

from __future__ import annotations

import logging
import re
import subprocess
import threading
from collections.abc import Callable
from types import TracebackType

logger = logging.getLogger(__name__)

PROBE_INTERVAL_S = 1.0
_EXEC_TIMEOUT_S = 10
_COMPOSE_SUFFIX = "__env"
_MARK = "--hrr-listen-probe--"
_LISTEN_STATE = "0A"
# cat the socket tables, then list every visible process's descriptors. `exit 0`
# because /proc entries can vanish mid-listing; completeness is checked from the
# output instead.
_SCRIPT = (
    "cat /proc/net/tcp /proc/net/tcp6 2>/dev/null; "
    f"echo {_MARK}; "
    "ls -l /proc/[0-9]*/fd 2>/dev/null; exit 0"
)
_SOCKET_RE = re.compile(r"socket:\[(\d+)\]")


def parse_listeners(text: str) -> frozenset[int] | None:
    """Listening TCP ports held by this container's processes, or None if unreadable."""
    if _MARK not in text:
        return None
    table, _, descriptors = text.partition(_MARK)
    if "local_address" not in table or "->" not in descriptors:
        return None
    owned = set(_SOCKET_RE.findall(descriptors))
    ports: set[int] = set()
    for line in table.splitlines():
        fields = line.split()
        if len(fields) < 10 or fields[0] == "sl" or fields[3] != _LISTEN_STATE:
            continue
        if fields[9] not in owned:
            continue
        ports.add(int(fields[1].rsplit(":", 1)[1], 16))
    return frozenset(ports)


class ListenProbe:
    """Context manager that samples compose containers until it exits."""

    def __init__(
        self,
        run: Callable = subprocess.run,
        interval_s: float = PROBE_INTERVAL_S,
    ) -> None:
        self._run = run
        self._interval_s = interval_s
        self._ports: dict[str, set[int]] = {}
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
        while not self._stop.is_set():
            try:
                self.sample_once()
            except Exception as error:  # evidence is best-effort; missing samples fail closed
                logger.warning("listen probe sample failed: %s", error)
            self._stop.wait(self._interval_s)

    def sample_once(self) -> None:
        listed = self._run(
            [
                "docker",
                "ps",
                "--filter",
                "label=com.docker.compose.project",
                "--format",
                '{{.ID}}\t{{.Label "com.docker.compose.project"}}',
            ],
            capture_output=True,
            text=True,
            timeout=_EXEC_TIMEOUT_S,
        )
        if listed.returncode != 0:
            return
        for line in listed.stdout.splitlines():
            container, _, project = line.partition("\t")
            if not container or not project.endswith(_COMPOSE_SUFFIX):
                continue
            try:
                result = self._run(
                    ["docker", "exec", container, "sh", "-c", _SCRIPT],
                    capture_output=True,
                    text=True,
                    timeout=_EXEC_TIMEOUT_S,
                )
            except subprocess.TimeoutExpired:
                continue
            if result.returncode != 0:
                continue
            ports = parse_listeners(result.stdout)
            if ports is None:
                continue
            with self._lock:
                self._ports.setdefault(project[: -len(_COMPOSE_SUFFIX)], set()).update(ports)

    def listeners(self) -> dict[str, frozenset[int]]:
        """Ports seen per compose project (without `__env`); absent means never probed."""
        with self._lock:
            return {project: frozenset(ports) for project, ports in self._ports.items()}
