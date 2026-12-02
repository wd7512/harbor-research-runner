from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest
from harbor.environments.docker.docker import DockerEnvironment
from harbor.environments.factory import EnvironmentFactory
from harbor.models.task.config import EnvironmentConfig as TaskEnvironmentConfig
from harbor.models.task.config import NetworkMode, NetworkPolicy
from harbor.models.trial.config import EnvironmentConfig as TrialEnvironmentConfig
from harbor.models.trial.paths import TrialPaths
from harbor.trial.hooks import TrialEvent

from harbor_research_runner.harbor_adapter.plugin import (
    RunDockerEnvironment,
    RunPlugin,
    StopLaunchingGate,
)
from harbor_research_runner.records.limits import Limits
from harbor_research_runner.records.proxy_control import ProxyConfig


def _limits_file(tmp_path: Path) -> Path:
    limits = Limits.from_dict({}, 1, 1.0).to_row()
    config = ProxyConfig(
        host="127.0.0.1",
        port=8766,
        ledger_path=str(tmp_path / "proxy-ledger.jsonl"),
        bodies_dir=None,
        model={"id": "fixture/model"},
        limits=limits,
        restart_cooldown_s=0.0,
    )
    path = tmp_path / "proxy-config.json"
    path.write_text(config.to_json(), encoding="utf-8")
    return path


def _task(root: Path, name: str, timeout: int | float | None) -> Path:
    task_dir = root / name
    task_dir.mkdir()
    agent = "" if timeout is None else f"timeout_sec = {timeout}\n"
    (task_dir / "task.toml").write_text(
        f"[agent]\n{agent}\n[verifier]\ntimeout_sec = 10\n", encoding="utf-8"
    )
    return task_dir


def _trial_config(name: str, path: Path | None, *, task_name: str | None = None, task_id=None):
    task = SimpleNamespace(
        path=path,
        name=task_name,
        get_task_id=(lambda: task_id),
        is_git_task=(lambda: False),
    )
    return SimpleNamespace(task=task, trial_name=name)


class _Job:
    def __init__(self, configs, downloaded=None):
        self._remaining_trial_configs = configs
        self._task_download_results = downloaded or {}
        self.hooks = []

    def add_hook(self, event, callback):
        self.hooks.append((event, callback))


def _plugin(tmp_path: Path, task_order: str = "as_listed") -> RunPlugin:
    return RunPlugin(
        proxy_url="http://127.0.0.1:8766",
        limits_file=str(_limits_file(tmp_path)),
        task_order=task_order,
    )


def test_run_plugin_registers_start_and_agent_hooks(tmp_path: Path) -> None:
    job = _Job([])

    asyncio.run(_plugin(tmp_path).on_job_start(job))

    assert [event for event, _ in job.hooks] == [
        TrialEvent.START,
        TrialEvent.AGENT_START,
        TrialEvent.AGENT_END,
        TrialEvent.END,
    ]


def test_harbor_factory_applies_scaled_memory_without_mutating_task_environment(tmp_path):
    task_environment = TaskEnvironmentConfig(memory_mb=128, docker_image="python:3.12-slim")
    trial_environment = TrialEnvironmentConfig(
        import_path="harbor_research_runner.harbor_adapter.plugin:RunDockerEnvironment",
        kwargs={"memory_multiplier": 1.5},
    )

    environment = EnvironmentFactory.create_environment_from_config(
        trial_environment,
        environment_dir=tmp_path,
        environment_name="trial",
        session_id="trial-session",
        trial_paths=TrialPaths(tmp_path / "trial"),
        task_env_config=task_environment,
    )

    assert isinstance(environment, RunDockerEnvironment)
    assert environment._effective_memory_mb == 192
    assert task_environment.memory_mb == 128


def _environment(tmp_path: Path, monkeypatch, mode: str, **kwargs) -> RunDockerEnvironment:
    monkeypatch.setattr(
        DockerEnvironment, "_egress_control_kernel_support", classmethod(lambda cls: True)
    )
    return RunDockerEnvironment(
        environment_dir=tmp_path,
        environment_name="trial",
        session_id="trial-session",
        trial_paths=TrialPaths(tmp_path / "trial"),
        task_env_config=TaskEnvironmentConfig(docker_image="python:3.12-slim"),
        network_policy=NetworkPolicy(network_mode=NetworkMode(mode)),
        **kwargs,
    )


def test_public_task_network_drops_a_declared_restriction(tmp_path, monkeypatch):
    environment = _environment(tmp_path, monkeypatch, "no-network", task_network="public")

    assert environment._enable_egress_control is False
    environment.validate_network_policy_support(NetworkPolicy(network_mode=NetworkMode.NO_NETWORK))
    asyncio.run(environment.set_network_policy(NetworkPolicy(network_mode=NetworkMode.NO_NETWORK)))


def test_declared_task_network_keeps_the_restriction_off_the_host_network(tmp_path, monkeypatch):
    environment = _environment(tmp_path, monkeypatch, "no-network")

    assert environment._enable_egress_control is True


def test_host_network_refuses_a_declared_restriction_at_start(tmp_path, monkeypatch):
    environment = _environment(tmp_path, monkeypatch, "no-network", host_network=True)

    with pytest.raises(RuntimeError, match=r"no-network.*tasks\.network: public"):
        asyncio.run(environment.start(force_build=False))


def test_host_network_starts_a_public_task(tmp_path, monkeypatch):
    started = []

    async def fake_start(self, force_build):
        started.append(force_build)

    monkeypatch.setattr(DockerEnvironment, "start", fake_start)
    environment = _environment(tmp_path, monkeypatch, "public", host_network=True)

    asyncio.run(environment.start(force_build=False))

    assert started == [False]


def test_run_docker_environment_rejects_an_unknown_task_network(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="declared or public"):
        _environment(tmp_path, monkeypatch, "public", task_network="open")


def test_run_plugin_slowest_first_sorts_by_agent_timeout_stably(tmp_path: Path) -> None:
    fast = _task(tmp_path, "fast", 600)
    mid_a = _task(tmp_path, "mid-a", 900)
    slow = _task(tmp_path, "slow", 3600)
    mid_b = _task(tmp_path, "mid-b", 900)
    configs = [
        _trial_config("fast", fast),
        _trial_config("mid-a", mid_a),
        _trial_config("slow", slow),
        _trial_config("mid-b", mid_b),
    ]
    job = _Job(configs)

    asyncio.run(_plugin(tmp_path, "slowest_first").on_job_start(job))

    assert [config.trial_name for config in job._remaining_trial_configs] == [
        "slow",
        "mid-a",
        "mid-b",
        "fast",
    ]


def test_run_plugin_as_listed_preserves_trial_config_list_identity(tmp_path: Path) -> None:
    configs = [_trial_config("fast", None), _trial_config("slow", None)]
    job = _Job(configs)
    original = job._remaining_trial_configs

    asyncio.run(_plugin(tmp_path, "as_listed").on_job_start(job))

    assert job._remaining_trial_configs is original


def test_run_plugin_slowest_first_refuses_unresolvable_task(tmp_path: Path) -> None:
    config = _trial_config("unresolved", None, task_name="org/unresolved", task_id="missing")
    job = _Job([config])

    with pytest.raises(ValueError, match="org/unresolved"):
        asyncio.run(_plugin(tmp_path, "slowest_first").on_job_start(job))


def test_run_plugin_slowest_first_refuses_task_without_agent_timeout(tmp_path: Path) -> None:
    task_dir = _task(tmp_path, "no-timeout", None)
    config = _trial_config("no-timeout", task_dir)
    job = _Job([config])

    with pytest.raises(ValueError, match="no-timeout"):
        asyncio.run(_plugin(tmp_path, "slowest_first").on_job_start(job))


@pytest.mark.parametrize("value", [-1, -0.5, float("nan"), float("inf"), True])
def test_invalid_launch_min_interval_fails_closed(tmp_path: Path, value: float) -> None:
    limits = Limits.from_dict({}, 1, 1.0).to_row()
    limits["launch_min_interval_s"] = value
    config = ProxyConfig(
        host="127.0.0.1",
        port=8766,
        ledger_path=str(tmp_path / "proxy-ledger.jsonl"),
        bodies_dir=None,
        model={"id": "fixture/model"},
        limits=limits,
        restart_cooldown_s=0.0,
    )
    path = tmp_path / "proxy-config.json"
    path.write_text(config.to_json(), encoding="utf-8")

    with pytest.raises(ValueError, match="launch_min_interval_s"):
        RunPlugin("http://127.0.0.1:8766", str(path), "as_listed")


def test_run_plugin_rejects_unknown_task_order(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="task_order"):
        _plugin(tmp_path, "fastest_first")


def test_stop_launching_gate_passes_before_deadline() -> None:
    async def run() -> None:
        async def must_not_sleep(_seconds: float) -> None:
            raise AssertionError("gate blocked before the deadline")

        gate = StopLaunchingGate(100.0, clock=lambda: 99.0, sleep=must_not_sleep)

        await gate.wait_until_open(trial="trial", task="task")

    asyncio.run(run())


def test_stop_launching_gate_waits_after_deadline() -> None:
    class Blocked(Exception):
        pass

    async def run() -> None:
        async def signal_wait(_seconds: float) -> None:
            raise Blocked

        gate = StopLaunchingGate(100.0, clock=lambda: 100.0, sleep=signal_wait)

        with pytest.raises(Blocked):
            await gate.wait_until_open(trial="trial", task="task")

    asyncio.run(run())
