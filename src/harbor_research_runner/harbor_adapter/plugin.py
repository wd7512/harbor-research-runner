from __future__ import annotations

import asyncio
import ipaddress
import logging
import math
import tempfile
import time
import tomllib
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.request import Request, urlopen

import yaml
from harbor.environments.definition import should_use_prebuilt_docker_image
from harbor.environments.docker.docker import DockerEnvironment
from harbor.job import Job
from harbor.models.job.plugin import BaseJobPlugin
from harbor.models.job.result import JobResult
from harbor.models.task.config import NetworkMode
from harbor.models.trial.config import TrialConfig
from harbor.trial.hooks import TrialEvent, TrialHookEvent

from harbor_research_runner import defaults
from harbor_research_runner.docker_host.cleanup import docker_memory_mb
from harbor_research_runner.docker_host.proxy_socket import RELAY_SERVICE as PROXY_RELAY_SERVICE
from harbor_research_runner.docker_host.proxy_socket import SOCKET_NAME as PROXY_SOCKET_NAME
from harbor_research_runner.harbor_adapter.job_folder import HarborFolderError, task_timeouts
from harbor_research_runner.records.limits import Limits, effective_memory_mb
from harbor_research_runner.records.proxy_control import (
    CloseMessage,
    OpenMessage,
)
from harbor_research_runner.records.proxy_control import (
    read as read_proxy_config,
)

logger = logging.getLogger(__name__)

_TASK_TOML = "task.toml"
_INITIAL_BACKOFF_S = 1.0
_MAX_BACKOFF_S = 60.0


# Relay that gives a container with no network one route: the model proxy. Pinned by digest
# (multi-arch index); it needs only socat and busybox `ip`.
PROXY_RELAY_IMAGE = (
    "alpine/socat@sha256:c95c67c1b4860a195bb2ea1351cb8388e1ec1bf4636633ccac7e0d19661ed5fe"
)
_RELAY_SOCKET_DIR = "/run/hrr-proxy"
_AGENT_SESSION_SUFFIX = "__env"


def host_network_main_service(*, network: str, building: bool) -> dict:
    main: dict = {"network_mode": network}
    if building:
        main["build"] = {"network": "host"}
    return main


def proxy_relay_service(*, socket_dir: str, container_host: str, port: int) -> dict:
    """The relay service: no network of its own except loopback, where it listens on
    container_host:port and forwards each connection to the proxy's Unix socket."""
    address = ipaddress.ip_address(container_host)
    listen = f"TCP-LISTEN:{port},bind={container_host},fork,reuseaddr"
    forward = f"UNIX-CONNECT:{_RELAY_SOCKET_DIR}/{PROXY_SOCKET_NAME}"
    script = f"exec socat {listen} {forward}"
    if not address.is_loopback:
        script = f"ip addr add {container_host}/{address.max_prefixlen} dev lo && {script}"
    return {
        "image": PROXY_RELAY_IMAGE,
        "network_mode": "none",
        "cap_add": ["NET_ADMIN"],
        "volumes": [f"{socket_dir}:{_RELAY_SOCKET_DIR}"],
        "entrypoint": ["sh", "-c", script],
    }


class RunDockerEnvironment(DockerEnvironment):
    """Harbor's Docker environment with HRR's memory scaling and, on a host-network engine,
    HRR's own network enforcement.

    A host-network engine has no bridge network and no packet filtering, so Harbor's egress
    sidecar cannot run, and a container's network cannot change once it starts. Each container
    instead gets the strictest network any of its policies (baseline or phase) asks for, for its
    whole life: the host network when all are public; otherwise no network, except that the
    agent's container shares the namespace of a relay whose only route is the model proxy.
    Phase switches are then no-ops, so a phase that asks for less restriction than another
    runs restricted. Allowlists are refused before anything starts.
    """

    def __init__(
        self,
        *,
        task_env_config,
        memory_multiplier: float | None = None,
        host_network: bool = False,
        proxy_socket_dir: str | None = None,
        proxy_container_host: str | None = None,
        proxy_port: int | None = None,
        **kwargs,
    ):
        if memory_multiplier is not None and task_env_config.memory_mb is not None:
            kwargs["override_memory_mb"] = effective_memory_mb(
                task_env_config.memory_mb, memory_multiplier
            )
        self._hrr_host_network = host_network
        self._hrr_offline = False
        self._hrr_network_error: str | None = None
        self._hrr_overlay_dir: tempfile.TemporaryDirectory[str] | None = None
        self._hrr_overlay_path: Path | None = None
        self._hrr_proxy_route = (proxy_socket_dir, proxy_container_host, proxy_port)
        if host_network:
            modes = {
                policy.network_mode
                for policy in (
                    kwargs.get("network_policy"),
                    *kwargs.get("phase_network_policies", defaults.HARBOR_PHASE_NETWORK_POLICIES),
                )
                if policy is not None
            } or {NetworkMode.PUBLIC}
            self._hrr_offline = NetworkMode.NO_NETWORK in modes
            self._hrr_network_error = _host_network_refusal(modes)
        super().__init__(task_env_config=task_env_config.model_copy(), **kwargs)
        if host_network:
            # Harbor's egress sidecar needs a bridge network and nftables; HRR enforces the
            # network itself (see start()).
            self._enable_egress_control = False

    @property
    def capabilities(self):
        capabilities = super().capabilities
        if self._hrr_offline:
            return capabilities.model_copy(
                update={"disable_internet": True, "dynamic_network_policy": True}
            )
        return capabilities

    async def _apply_network_policy(self, network_policy) -> None:
        if self._hrr_offline:
            # The container already has the strictest network this trial asks for.
            return
        await super()._apply_network_policy(network_policy)

    @property
    def _docker_compose_paths(self) -> list[Path]:
        paths = super()._docker_compose_paths
        if self._hrr_overlay_path is not None:
            paths.append(self._hrr_overlay_path)
        return paths

    def _is_agent_environment(self) -> bool:
        return self.session_id.endswith(_AGENT_SESSION_SUFFIX)

    def _host_network_overlay(self, *, building: bool) -> dict:
        if not self._hrr_offline:
            return {
                "services": {"main": host_network_main_service(network="host", building=building)}
            }
        if not self._is_agent_environment():
            return {
                "services": {"main": host_network_main_service(network="none", building=building)}
            }
        socket_dir, container_host, port = self._hrr_proxy_route
        if socket_dir is None or container_host is None or port is None:
            raise RuntimeError(
                "a no-network agent environment needs proxy_socket_dir, proxy_container_host "
                "and proxy_port"
            )
        main = host_network_main_service(
            network=f"service:{PROXY_RELAY_SERVICE}", building=building
        )
        main["depends_on"] = {PROXY_RELAY_SERVICE: {"condition": "service_started"}}
        relay = proxy_relay_service(socket_dir=socket_dir, container_host=container_host, port=port)
        return {"services": {"main": main, PROXY_RELAY_SERVICE: relay}}

    async def start(self, force_build: bool):
        if self._hrr_host_network:
            if self._hrr_network_error is not None:
                raise RuntimeError(f"task {self.environment_name!r}: {self._hrr_network_error}")
            building = not should_use_prebuilt_docker_image(
                self.environment_dir,
                docker_image=self.task_env_config.docker_image,
                force_build=force_build,
            )
            self._hrr_overlay_dir = tempfile.TemporaryDirectory()
            path = Path(self._hrr_overlay_dir.name) / "docker-compose-hrr-network.yaml"
            path.write_text(
                yaml.safe_dump(self._host_network_overlay(building=building), sort_keys=True),
                encoding="utf-8",
            )
            self._hrr_overlay_path = path
        await super().start(force_build)


def _host_network_refusal(modes: set[NetworkMode]) -> str | None:
    if NetworkMode.ALLOWLIST in modes:
        return (
            "the task declares a network allowlist, which HRR cannot enforce on a host-network "
            "Docker engine (no packet filtering); run it on a bridge-network host"
        )
    return None


class MemoryReservationGate:
    def __init__(
        self,
        *,
        memory_reserve_mb: int,
        launch_min_interval_s: float = 0.0,
        docker_memory_reader: Callable[[], int] = docker_memory_mb,
        sleep: Callable[[float], Any] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
        initial_backoff_s: float = _INITIAL_BACKOFF_S,
        max_backoff_s: float = _MAX_BACKOFF_S,
    ) -> None:
        if isinstance(memory_reserve_mb, bool) or not isinstance(memory_reserve_mb, int):
            raise ValueError("memory_reserve_mb must be an integer")
        if memory_reserve_mb < 0:
            raise ValueError("memory_reserve_mb must be non-negative")
        if (
            isinstance(launch_min_interval_s, bool)
            or not isinstance(launch_min_interval_s, (int, float))
            or not math.isfinite(launch_min_interval_s)
            or launch_min_interval_s < 0
        ):
            raise ValueError(
                "launch_min_interval_s must be a finite non-negative number; "
                f"got {launch_min_interval_s!r}"
            )
        if initial_backoff_s <= 0 or max_backoff_s < initial_backoff_s:
            raise ValueError("backoff bounds must satisfy 0 < initial <= max")
        self.memory_reserve_mb = memory_reserve_mb
        self.launch_min_interval_s = float(launch_min_interval_s)
        self._docker_memory_reader = docker_memory_reader
        self._sleep = sleep
        self._clock = clock
        self._initial_backoff_s = initial_backoff_s
        self._max_backoff_s = max_backoff_s
        self._last_launch: float | None = None
        self._reservations: dict[str, int] = {}

    @property
    def reserved_memory_mb(self) -> int:
        return sum(self._reservations.values())

    async def wait_for_headroom(self, *, trial: str, task: str, memory_mb: int) -> None:
        if isinstance(memory_mb, bool) or not isinstance(memory_mb, int) or memory_mb < 0:
            raise ValueError(f"task {task!r} has invalid memory_mb {memory_mb!r}")
        backoff = self._initial_backoff_s
        attempts = 0
        while True:
            try:
                docker_memory = int(await asyncio.to_thread(self._docker_memory_reader))
            except (OSError, TypeError, ValueError) as exc:
                raise RuntimeError(str(exc)) from exc
            if memory_mb + self.memory_reserve_mb > docker_memory:
                raise RuntimeError(
                    f"task {task!r} reservation exceeds Docker memory: "
                    f"reserved_mb={self.reserved_memory_mb}, task_memory_mb={memory_mb}, "
                    f"memory_reserve_mb={self.memory_reserve_mb}, docker_memory_mb={docker_memory}"
                )
            now = self._clock()
            required_memory = self.reserved_memory_mb + memory_mb + self.memory_reserve_mb
            enough_memory = required_memory <= docker_memory
            since_last = None if self._last_launch is None else now - self._last_launch
            interval_passed = since_last is None or since_last >= self.launch_min_interval_s
            if enough_memory and interval_passed:
                if attempts:
                    logger.info("launch gate: admitting %s after %d deferral(s)", trial, attempts)
                self._reservations[trial] = memory_mb
                self._last_launch = now
                return
            attempts += 1
            if attempts == 1:
                if not enough_memory:
                    logger.warning(
                        "launch gate: deferring %s (task %s): reserved %d MB + task %d MB "
                        "+ reserve %d MB > Docker memory %d MB",
                        trial,
                        task,
                        self.reserved_memory_mb,
                        memory_mb,
                        self.memory_reserve_mb,
                        docker_memory,
                    )
                else:
                    logger.warning(
                        "launch gate: pacing %s (%.1fs since last launch)", trial, since_last
                    )
            else:
                logger.debug("launch gate: still deferring %s (attempt %d)", trial, attempts)
            await self._sleep(backoff)
            backoff = min(self._max_backoff_s, backoff * 2)

    def release(self, trial: str) -> None:
        self._reservations.pop(trial, None)


class StopLaunchingGate:
    def __init__(
        self,
        stop_launching_at: float | None,
        *,
        sleep: Callable[[float], Any] = asyncio.sleep,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.stop_launching_at = stop_launching_at
        self._sleep = sleep
        self._clock = clock

    async def wait_until_open(self, *, trial: str, task: str) -> None:
        if self.stop_launching_at is None:
            return
        backoff = _INITIAL_BACKOFF_S
        attempts = 0
        while self._clock() >= self.stop_launching_at:
            attempts += 1
            if attempts == 1:
                logger.warning(
                    "launch deadline: deferring %s (task %s) until the next run pass",
                    trial,
                    task,
                )
            await self._sleep(backoff)
            backoff = min(_MAX_BACKOFF_S, backoff * 2)


def _post(url: str, body: bytes) -> int:
    request = Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    with urlopen(request, timeout=10) as response:
        return response.status


def sort_slowest_first(
    configs: Sequence[TrialConfig], timeout_sec: Callable[[TrialConfig], float]
) -> list[TrialConfig]:
    return sorted(configs, key=lambda config: -timeout_sec(config))


class RunPlugin(BaseJobPlugin):
    def __init__(
        self,
        proxy_url: str,
        limits_file: str | Path,
        task_order: str,
        stop_launching_at: str | None = None,
    ) -> None:
        super().__init__(
            proxy_url=proxy_url,
            limits_file=limits_file,
            task_order=task_order,
            stop_launching_at=stop_launching_at,
        )
        if task_order not in {"as_listed", "slowest_first"}:
            raise ValueError(f"task_order must be as_listed or slowest_first; got {task_order!r}")
        proxy_config = read_proxy_config(Path(limits_file))
        self._limits = Limits.from_row(proxy_config.limits)
        self.proxy_url = proxy_url.rstrip("/")
        self.task_order = task_order
        self._gate = MemoryReservationGate(
            memory_reserve_mb=self._limits.memory_reserve_mb,
            launch_min_interval_s=self._limits.launch_min_interval_s,
        )
        self._job: Job | None = None
        deadline = None
        if stop_launching_at is not None:
            parsed_deadline = datetime.fromisoformat(stop_launching_at)
            if parsed_deadline.tzinfo is None or parsed_deadline.utcoffset() is None:
                raise ValueError("stop_launching_at must include a timezone")
            deadline = parsed_deadline.timestamp()
        self._stop_launching_gate = StopLaunchingGate(deadline)

    @staticmethod
    def _task_label(config: TrialConfig) -> str:
        if config.task.path is not None:
            return config.task.path.name
        if config.task.name is not None:
            return config.task.name
        return config.trial_name or "<unknown task>"

    @staticmethod
    def _task_dir(job: Job, config: TrialConfig) -> Path | None:
        task = config.task
        if task.path is not None and not task.is_git_task():
            return task.path
        try:
            task_id = task.get_task_id()
            downloaded = job._task_download_results.get(task_id)
        except (AttributeError, TypeError, ValueError):
            return None
        return downloaded.path if downloaded is not None else None

    def _timeout_sec(self, job: Job, config: TrialConfig) -> float:
        label = self._task_label(config)
        task_dir = self._task_dir(job, config)
        if task_dir is None:
            raise HarborFolderError(f"cannot resolve task folder for {label!r}")
        path = task_dir / _TASK_TOML
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise HarborFolderError(f"cannot read task.toml for {label!r}: {exc}") from exc
        agent_timeout, _ = task_timeouts(label, text)
        if not math.isfinite(agent_timeout) or agent_timeout <= 0:
            raise HarborFolderError(
                f"task {label!r} has invalid agent timeout_sec {agent_timeout!r}"
            )
        return agent_timeout

    def _task_memory_mb(self, config: TrialConfig) -> int:
        label = self._task_label(config)
        task_dir = self._task_dir(self._job, config) if self._job is not None else None
        if task_dir is None:
            raise HarborFolderError(f"cannot resolve task folder for {label!r}")
        path = task_dir / _TASK_TOML
        try:
            task_data = tomllib.loads(path.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise HarborFolderError(f"cannot read task memory for {label!r}: {exc}") from exc
        environment = task_data.get("environment", dict(defaults.HARBOR_ENVIRONMENT))
        memory_mb = environment.get("memory_mb") if isinstance(environment, dict) else None
        if isinstance(memory_mb, bool) or not isinstance(memory_mb, int) or memory_mb < 0:
            raise HarborFolderError(
                f"task {label!r} has invalid environment.memory_mb {memory_mb!r}"
            )
        return memory_mb

    async def _on_trial_start(self, event: TrialHookEvent) -> None:
        memory_mb = self._task_memory_mb(event.config)
        await self._gate.wait_for_headroom(
            trial=event.trial_name,
            task=event.task_name,
            memory_mb=effective_memory_mb(memory_mb, self._limits.memory_kill_multiplier),
        )

    async def _on_agent_start(self, event: TrialHookEvent) -> None:
        await self._stop_launching_gate.wait_until_open(
            trial=event.trial_name, task=event.task_name
        )
        kwargs = event.config.agent.kwargs
        arm = kwargs.get("arm_label") if isinstance(kwargs, dict) else None
        if not isinstance(arm, str) or not arm:
            raise ValueError("agent arm_label must be a non-empty string")
        body = OpenMessage(event.trial_name, event.task_name, arm).to_json().encode("utf-8")
        status = await asyncio.to_thread(_post, f"{self.proxy_url}/control/open", body)
        if status != 200:
            raise RuntimeError(f"proxy open returned HTTP {status}")

    async def _on_agent_end(self, event: TrialHookEvent) -> None:
        kwargs = event.config.agent.kwargs
        arm = kwargs.get("arm_label") if isinstance(kwargs, dict) else None
        if arm is None:
            return
        body = CloseMessage(event.trial_name).to_json().encode("utf-8")
        for attempt in range(3):
            try:
                status = await asyncio.to_thread(_post, f"{self.proxy_url}/control/close", body)
                if status != 200:
                    raise RuntimeError(f"proxy close returned HTTP {status}")
                return
            except Exception as exc:
                if attempt == 2:
                    logger.error(
                        "could not close proxy trial %s after 3 attempts: %s", event.trial_name, exc
                    )
                    return
                await asyncio.sleep(1.0)

    async def _on_trial_end(self, event: TrialHookEvent) -> None:
        self._gate.release(event.trial_name)

    async def on_job_start(self, job: Job) -> None:
        self._job = job
        if self.task_order == "slowest_first":
            job._remaining_trial_configs = sort_slowest_first(
                job._remaining_trial_configs,
                lambda config: self._timeout_sec(job, config),
            )
        job.add_hook(TrialEvent.START, self._on_trial_start)
        job.add_hook(TrialEvent.AGENT_START, self._on_agent_start)
        job.add_hook(TrialEvent.AGENT_END, self._on_agent_end)
        job.add_hook(TrialEvent.END, self._on_trial_end)

    async def on_job_end(self, job_result: JobResult) -> None:
        del job_result
