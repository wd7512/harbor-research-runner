import sys
from collections.abc import Mapping
from pathlib import Path

import yaml

from harbor_research_runner.job_config.job_file import Job
from harbor_research_runner.records.limits import DEFAULT_MEMORY_MULTIPLIER

NEUTRAL_RESUME_FILTER = "hrr-erases-nothing"
PLUGIN = "harbor_research_runner.harbor_adapter.plugin:RunPlugin"
MEMORY_ENVIRONMENT = "harbor_research_runner.harbor_adapter.plugin:RunDockerEnvironment"


def python_command(*arguments: str) -> list[str]:
    return [sys.executable, *arguments]


def harbor_executable_path() -> Path:
    return Path(sys.executable).parent / "harbor"


def harbor_command() -> str:
    path = harbor_executable_path()
    if not path.exists():
        raise FileNotFoundError(f"Harbor executable not found at {path}")
    return str(path)


def job_config(
    job: Job,
    task_names: list[str],
    agents: list[tuple[str, dict]],
    verifier_timeout_multiplier: float,
    job_name: str = "harbor-job",
) -> dict:
    config = {
        "job_name": job_name,
        "n_attempts": job.repetitions,
        "n_concurrent_trials": job.concurrency,
        "retry": {"max_retries": 0},
        "verifier_timeout_multiplier": verifier_timeout_multiplier,
        "agents": [
            {"import_path": import_path, "kwargs": settings} for import_path, settings in agents
        ],
    }
    config.update(_task_entries(job, task_names))
    return config


def apply_host_policy(
    config: dict,
    profile: Mapping,
    images: str,
    overlay_path: Path,
    *,
    memory_kill_multiplier: float = DEFAULT_MEMORY_MULTIPLIER,
    task_network: str = "declared",
) -> dict:
    if task_network not in {"declared", "public"}:
        raise ValueError(f"unsupported task network {task_network!r}")
    memory_cap = profile["memory_cap"]
    if memory_cap == "none":
        environment = config.setdefault("environment", {})
        environment["memory_enforcement_policy"] = "ignore"
        environment["cpu_enforcement_policy"] = "ignore"
    elif memory_cap == "kernel":
        environment = config.setdefault("environment", {})
        environment["import_path"] = MEMORY_ENVIRONMENT
        environment.setdefault("kwargs", {})["memory_multiplier"] = memory_kill_multiplier
    else:
        raise ValueError(f"unsupported memory cap {memory_cap!r}")
    if images == "build":
        config.setdefault("environment", {})["force_build"] = True
    elif images != "prebuilt":
        raise ValueError(f"unsupported task image mode {images!r}")
    container_network = profile["container_network"]
    if container_network == "host":
        main: dict = {"network_mode": "host"}
        if images == "build":
            main["build"] = {"network": "host"}
        compose_content = yaml.safe_dump({"services": {"main": main}}, sort_keys=True)
        overlay_path.write_text(compose_content, encoding="utf-8")
        environment = config.setdefault("environment", {})
        environment["extra_docker_compose"] = [str(overlay_path.resolve())]
    elif container_network != "bridge":
        raise ValueError(f"unsupported container network {container_network!r}")
    if container_network == "host" or task_network == "public":
        # RunDockerEnvironment refuses a task's network restriction it cannot enforce on the
        # host network, or drops it when the job sets tasks.network: public.
        environment = config.setdefault("environment", {})
        environment["import_path"] = MEMORY_ENVIRONMENT
        kwargs = environment.setdefault("kwargs", {})
        kwargs["host_network"] = container_network == "host"
        kwargs["task_network"] = task_network
    return config


def _task_entries(job: Job, task_names: list[str]) -> dict:
    if job.tasks.kind == "dataset":
        return {"datasets": [{"name": job.tasks.dataset, "task_names": task_names}]}
    if job.tasks.kind == "path":
        return {"datasets": [{"path": job.tasks.path, "task_names": task_names}]}
    prefix = f"{job.tasks.git_path}/" if job.tasks.git_path else ""
    return {
        "tasks": [
            {
                "path": f"{prefix}{task_name}",
                "git_url": job.tasks.git_url,
                "git_commit_id": job.tasks.git_commit,
            }
            for task_name in task_names
        ]
    }


def oracle_job_config(job: Job, task_names: list[str], agent_name: str, job_name: str) -> dict:
    if agent_name not in {"oracle", "nop"}:
        raise ValueError(f"unsupported machine-check agent {agent_name!r}")
    return {
        "job_name": job_name,
        "n_attempts": 1,
        "n_concurrent_trials": job.concurrency,
        "retry": {"max_retries": 0},
        "verifier_timeout_multiplier": 1.0,
        "agents": [{"name": agent_name}],
        **_task_entries(job, task_names),
    }


def machine_check_command(check_dir: Path, job_name: str, config_name: str) -> list[str]:
    return [
        harbor_command(),
        "run",
        "--config",
        str(check_dir / config_name),
        "--jobs-dir",
        str(check_dir),
        "--job-name",
        job_name,
    ]


def write_job_config(path: Path, config: dict) -> None:
    content = yaml.safe_dump(config, sort_keys=True)
    if path.exists():
        if path.read_text(encoding="utf-8") != content:
            raise FileExistsError(f"job config already exists with different content: {path}")
        return
    path.write_text(content, encoding="utf-8")


def run_command(
    run_dir: Path,
    job_name: str,
    proxy_url: str,
    task_order: str,
    stop_launching_at: str | None = None,
) -> list[str]:
    command = [
        harbor_command(),
        "run",
        "--config",
        str(run_dir / f"{job_name}-config.yaml"),
        "--jobs-dir",
        str(run_dir),
        "--job-name",
        job_name,
        "--plugin",
        PLUGIN,
        "--pk",
        f"proxy_url={proxy_url}",
        "--pk",
        f"limits_file={run_dir / 'proxy-config.json'}",
        "--pk",
        f"task_order={task_order}",
    ]
    if stop_launching_at is not None:
        command.extend(["--pk", f"stop_launching_at={stop_launching_at}"])
    return command


def resume_command(
    run_dir: Path,
    job_name: str,
    proxy_url: str,
    task_order: str,
    stop_launching_at: str | None = None,
) -> list[str]:
    command = [
        harbor_command(),
        "jobs",
        "resume",
        "-p",
        str(run_dir / job_name),
        "-f",
        NEUTRAL_RESUME_FILTER,
        "--plugin",
        PLUGIN,
        "--pk",
        f"proxy_url={proxy_url}",
        "--pk",
        f"limits_file={run_dir / 'proxy-config.json'}",
        "--pk",
        f"task_order={task_order}",
    ]
    if stop_launching_at is not None:
        command.extend(["--pk", f"stop_launching_at={stop_launching_at}"])
    return command
