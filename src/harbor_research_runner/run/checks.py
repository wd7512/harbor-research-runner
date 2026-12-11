from __future__ import annotations

import ipaddress
import os
import socket
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from harbor_research_runner import defaults
from harbor_research_runner.docker_host import cleanup
from harbor_research_runner.docker_host.cleanup import (
    Inventory,
)
from harbor_research_runner.docker_host.host_lock import (
    HostLock,
    HostLockUnavailable,
    HostLockUnsupported,
)
from harbor_research_runner.docker_host.processes import pids_naming_run
from harbor_research_runner.docker_host.profile import profile_differences
from harbor_research_runner.harbor_adapter import commands
from harbor_research_runner.harbor_adapter.task_files import task_content_hash
from harbor_research_runner.harness.manifest import (
    ImageEntry,
    ManifestError,
    local_image_digest,
    verify_arm,
)
from harbor_research_runner.harness.request_path import request_path
from harbor_research_runner.job_config.job_file import Job
from harbor_research_runner.job_config.model_cards import ModelCard
from harbor_research_runner.records.limits import Limits, effective_memory_mb, host_breach
from harbor_research_runner.records.machine_check import MachineCheck
from harbor_research_runner.records.resource_stats import Sample
from harbor_research_runner.run.canary import canary_memory_mb

NATIVE_DOCKER_TOLERANCE_MB = 1024


def _bind_port(host: str, port: int) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind((host, port))


@dataclass(frozen=True)
class CheckResult:
    name: str
    ok: bool
    detail: str


@dataclass(frozen=True)
class CheckDeps:
    select_adapter: Callable[[str, str], object]
    measure: Callable[..., tuple[Sample, int]]
    inventory: Callable[[], Inventory]
    live_run: Callable[[Path], str | None]
    host_lock: HostLock
    read_machine_check: Callable[[Path], MachineCheck]
    host_fingerprint: Callable[[], str]
    harbor_version: Callable[[], str]
    docker_memory_mb: Callable[[], int]
    host_memory_mb: Callable[[], int]
    host_profile: Callable[[], dict] = lambda: {}
    bind_port: Callable[[str, int], None] = _bind_port
    processes: Callable[[Path], list[int]] = pids_naming_run
    digest_of: Callable[[str], str | None] = local_image_digest
    children_resolve: Callable[[], tuple[bool, str]] = lambda: children_resolve_check()


def _evaluate(name: str, check: Callable[[], tuple[bool, str]]) -> CheckResult:
    try:
        ok, detail = check()
    except Exception as exc:
        detail = str(exc) or exc.__class__.__name__
        return CheckResult(name, False, detail)
    return CheckResult(name, ok, detail)


def children_resolve_check(harbor_path: Path | None = None) -> tuple[bool, str]:
    try:
        result = subprocess.run(
            commands.python_command("-c", "import harbor_research_runner"),
            capture_output=True,
            check=False,
            text=True,
            timeout=60,
        )
    except subprocess.TimeoutExpired:
        return False, "hrr Python child did not import harbor_research_runner within 60 s"
    except OSError as exc:
        return False, f"hrr Python child could not start: {str(exc) or exc.__class__.__name__}"
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or str(result.returncode)
        return False, f"hrr Python child cannot import harbor_research_runner: {detail}"
    path = commands.harbor_executable_path() if harbor_path is None else harbor_path
    if not path.exists():
        return False, f"Harbor executable does not exist at {path}"
    if not os.access(path, os.X_OK):
        return False, f"Harbor executable is not executable at {path}"
    return True, f"Python child and Harbor executable resolve; Harbor: {path}"


def docker_clean_check(deps: CheckDeps) -> tuple[bool, str]:
    inventory = deps.inventory()
    if not inventory.daemon_ok:
        return False, inventory.daemon_detail
    residue = cleanup.residue_names(inventory)
    if residue:
        return False, f"Docker residue found: {', '.join(residue)}"
    return True, "Docker inventory is clean"


def single_run_check(runs_dir: Path, deps: CheckDeps) -> tuple[bool, str]:
    try:
        deps.host_lock.acquire()
    except HostLockUnsupported as exc:
        return False, f"host lock unsupported: {exc}"
    except HostLockUnavailable as exc:
        try:
            holder = deps.live_run(runs_dir)
        except Exception as lookup_exc:
            return False, f"host lock is held; holder is unknown: {lookup_exc}"
        if holder is not None and holder != "unknown":
            return False, f"host lock is held by run {holder}"
        if holder == "unknown":
            return False, f"host lock is held; holder is unknown: {exc}"
        return False, f"host lock is held by another process: {exc}"
    return True, "this process holds the host lock"


def host_resources_check(limits: Limits, deps: CheckDeps, disk_path: Path) -> tuple[bool, str]:
    disk_path.mkdir(parents=True, exist_ok=True)
    sample, _ = deps.measure(disk_path=disk_path)
    if host_breach(sample.to_row(), limits):
        return False, "host resource limits are breached"
    return True, "host resources meet the job limits"


def proxy_port_free_check(job: Job, deps: CheckDeps) -> tuple[bool, str]:
    try:
        deps.bind_port(job.proxy_host, job.proxy_port)
    except OSError:
        return False, f"port {job.proxy_port} in use; a previous run's proxy may still be draining"
    return True, f"proxy port {job.proxy_port} is free"


def run_folder_not_live_check(run_dir: Path | None, deps: CheckDeps) -> tuple[bool, str]:
    if run_dir is None:
        return True, "new run folder is not live"
    pids = deps.processes(run_dir)
    if pids:
        return False, f"processes name run folder {run_dir}: {', '.join(map(str, pids))}"
    return True, f"no process names run folder {run_dir}"


def machine_check_launch_checks(
    job: Job, runs_dir: Path, deps: CheckDeps, limits: Limits
) -> list[CheckResult]:
    return [
        _evaluate("children_resolve", deps.children_resolve),
        _evaluate("docker_clean", lambda: docker_clean_check(deps)),
        _evaluate("single_run", lambda: single_run_check(runs_dir, deps)),
        _evaluate("host_resources", lambda: host_resources_check(limits, deps, runs_dir)),
        _evaluate(
            "host_network_concurrency",
            lambda: host_network_concurrency_check(job, deps),
        ),
    ]


def proxy_host_reachable_check(job: Job, deps: CheckDeps) -> tuple[bool, str]:
    if deps.host_profile().get("container_network") != "host":
        return True, "container proxy host is reachable on the bridge network"
    try:
        ipaddress.ip_address(job.container_host)
    except ValueError:
        return False, (
            "proxy.container_host must be an IP address on a host network; "
            "RootlessKit host-loopback address is 10.0.2.2"
        )
    return True, f"proxy.container_host {job.container_host} is an IP address"


def host_network_concurrency_check(job: Job, deps: CheckDeps) -> tuple[bool, str]:
    if deps.host_profile().get("container_network") != "host" or job.concurrency == 1:
        return True, "task container networking supports the job concurrency"
    if job.tasks.host_ports == "none":
        return (
            True,
            "tasks declare no host ports (tasks.host_ports: none); "
            f"concurrency {job.concurrency} on host networking",
        )
    return False, (
        "task containers use host networking and share the host's ports; concurrent trials "
        "of a task that serves on a fixed port collide. Set concurrency: 1 and split the task "
        f"set across hosts for throughput (job concurrency is {job.concurrency}), or declare "
        "tasks.host_ports: none when no included task listens on a fixed port"
    )


def launch_warnings(job: Job, card: ModelCard) -> list[CheckResult]:
    """Settings that reach the model but that neither the job nor the model card chooses."""
    warnings: list[CheckResult] = []
    if card.sampling is None:
        warnings.append(
            CheckResult(
                "sampling",
                False,
                f"model card {card.id!r} declares no sampling: temperature and top_p are whatever "
                "each harness release sends, else the provider's defaults, so they can differ "
                "between arms; declare `sampling` on the card ({} for provider defaults)",
            )
        )
    if card.limits is None:
        warnings.append(
            CheckResult(
                "limits",
                False,
                f"model card {card.id!r} declares no limits: the harness is told a context of "
                f"{defaults.HARNESS_CONTEXT_LIMIT} and an output of {defaults.HARNESS_OUTPUT_LIMIT} "
                "tokens, which may not match the model; declare `limits` on the card",
            )
        )
    if card.variants and job.variant is None and card.default_variant is None:
        warnings.append(
            CheckResult(
                "variant",
                False,
                f"model card {card.id!r} offers variants {', '.join(card.variants)} but neither "
                "the job nor the card selects one: the provider's default applies",
            )
        )
    return warnings


def run_checks(
    job: Job,
    card: ModelCard,
    manifest: dict[tuple[str, str, str], ImageEntry],
    arch: str,
    runs_dir: Path,
    environment: Mapping[str, str],
    deps: CheckDeps,
    *,
    run_dir: Path | None = None,
    frozen_tasks: Sequence[str] | None = None,
) -> list[CheckResult]:
    """Launch checks; on resume, `frozen_tasks` is the task set recorded at launch."""
    try:
        machine_check = deps.read_machine_check(job.machine_check)
        machine_check_error = ""
    except Exception as exc:
        machine_check = None
        machine_check_error = str(exc) or exc.__class__.__name__

    def model_card_check() -> tuple[bool, str]:
        if card.withdrawn:
            return False, card.reason or "model card is withdrawn"
        if job.variant is not None and job.variant not in card.variants:
            return False, f"job variant {job.variant!r} is not declared by model card {card.id!r}"
        return True, "model card is available"

    def keys_present_check() -> tuple[bool, str]:
        missing = [name for name in card.key_env if not environment.get(name)]
        if missing:
            return False, f"unset or empty environment variable(s): {', '.join(missing)}"
        return True, "all model key variables are set"

    def arms_pinned_check() -> tuple[bool, str]:
        problems: list[str] = []
        arches = {arch}
        if machine_check is not None:
            task_arches = {
                task["name"]: task["arch"] if "arch" in task else arch
                for task in machine_check.tasks
            }
            arches.update(
                task_arches[name]
                for name in resolve_tasks(job, machine_check)
                if task_arches.get(name) is not None
            )
        for arm in job.arms:
            if arm.harness != "fake":
                for required_arch in sorted(arches):
                    try:
                        verify_arm(manifest, arm.harness, arm.commit, required_arch, deps.digest_of)
                    except ManifestError as exc:
                        problems.append(str(exc) or exc.__class__.__name__)
            try:
                deps.select_adapter(card.api, request_path(arm.harness))
            except ValueError as exc:
                problems.append(str(exc))
        if problems:
            return False, "; ".join(problems)
        return True, "all arm images and harness adapter pairs are valid"

    def machine_check_present_check() -> tuple[bool, str]:
        if machine_check is None:
            return False, f"machine check is missing or unparseable: {machine_check_error}"
        return True, "machine check is present and parseable"

    def machine_check_matches_check() -> tuple[bool, str]:
        if machine_check is None:
            return False, "machine check is unavailable"
        mismatches: list[str] = []
        if machine_check.task_source != task_source_record(job):
            mismatches.append("task source differs")
        if machine_check.harbor_version != deps.harbor_version():
            mismatches.append("Harbor version differs")
        if machine_check.host_profile is None:
            mismatches.append(
                "the machine check predates host profile recording; rerun `hrr check-machine`"
            )
        else:
            mismatches.extend(profile_differences(machine_check.host_profile, deps.host_profile()))
        if job.concurrency > machine_check.concurrency:
            mismatches.append(
                f"job concurrency {job.concurrency} exceeds checked concurrency "
                f"{machine_check.concurrency}"
            )
        if job.tasks.kind == "path" and job.tasks.path is not None:
            checked_digests = {task.get("name"): task.get("digest") for task in machine_check.tasks}
            drifted: list[str] = []
            for name in resolve_tasks(job, machine_check):
                recorded = checked_digests.get(name)
                try:
                    current = task_content_hash(Path(job.tasks.path) / name)
                except OSError:
                    drifted.append(name)
                    continue
                if not isinstance(recorded, str) or current != recorded:
                    drifted.append(name)
            if drifted:
                mismatches.append(
                    "path task content differs from the machine check for "
                    f"{', '.join(drifted)}; rerun `hrr check-machine`"
                )
        if mismatches:
            return False, "; ".join(mismatches)
        return True, "machine check matches this job and host"

    def tasks_included_check() -> tuple[bool, str]:
        included = set(machine_check.included if machine_check is not None else ())
        missing = [task for task in job.tasks.include if task not in included]
        if missing:
            return False, f"task(s) are not included in the machine check: {', '.join(missing)}"
        if machine_check is not None and not resolve_tasks(job, machine_check):
            if not included:
                return False, "machine check included no tasks"
            return False, "every included task was excluded by tasks.exclude"
        if not job.tasks.include:
            return True, "empty task include selects all machine-check included tasks"
        return True, "all requested tasks are included in the machine check"

    def memory_fits_check() -> tuple[bool, str]:
        limits = Limits.from_dict(job.limit_overrides, job.repetitions, 1.0)
        task_names = resolve_tasks(job, machine_check) if machine_check is not None else []
        task_memory: dict[str, int | None] = {}
        for task in machine_check.tasks if machine_check is not None else []:
            name = task.get("name")
            value = task.get("memory_mb")
            if isinstance(name, str):
                task_memory[name] = (
                    value if isinstance(value, int) and not isinstance(value, bool) else None
                )
        missing: list[str] = []
        memory_values: list[int] = []
        for name in task_names:
            value = task_memory.get(name)
            if value is None:
                missing.append(name)
            else:
                memory_values.append(effective_memory_mb(value, limits.memory_kill_multiplier))
        memory_values.append(effective_memory_mb(canary_memory_mb(), limits.memory_kill_multiplier))
        max_task_memory = max(memory_values) if not missing else None
        concurrency = job.concurrency
        reserve = limits.memory_reserve_mb
        try:
            docker_memory = deps.docker_memory_mb()
        except Exception as exc:
            detail = (
                f"concurrency={concurrency}, max_task_memory_mb={max_task_memory}, "
                f"memory_reserve_mb={reserve}, docker_memory_mb=unavailable; "
                f"could not read Docker memory: {str(exc) or exc.__class__.__name__}"
            )
            return False, detail
        numbers = (
            f"concurrency={concurrency}, max_task_memory_mb={max_task_memory}, "
            f"memory_reserve_mb={reserve}, docker_memory_mb={docker_memory}"
        )
        if machine_check is not None and any("memory_mb" not in t for t in machine_check.tasks):
            return (
                False,
                "the machine check predates task memory recording; rerun `hrr check-machine`",
            )
        if missing:
            names = ", ".join(missing)
            return (
                False,
                f"task {names} declares no memory limit; its container would run unbounded; {numbers}",
            )
        if machine_check is None:
            return False, f"machine check is unavailable; {numbers}"
        if max_task_memory is None:
            return False, f"task memory could not be determined; {numbers}"
        required = max_task_memory + reserve
        if required > docker_memory:
            return False, f"required_memory_mb={required} exceeds Docker memory; {numbers}"
        return True, f"required_memory_mb={required} fits Docker memory; {numbers}"

    def host_headroom_check() -> tuple[bool, str]:
        profile = deps.host_profile()
        host_memory = deps.host_memory_mb()
        docker_memory = profile.get("docker_memory_mb")
        if not isinstance(host_memory, int) or isinstance(host_memory, bool) or host_memory <= 0:
            return False, "host memory unknown"
        if (
            not isinstance(docker_memory, int)
            or isinstance(docker_memory, bool)
            or docker_memory < 0
        ):
            raise ValueError("Docker memory unavailable or invalid")
        if docker_memory >= host_memory - NATIVE_DOCKER_TOLERANCE_MB:
            return True, "docker memory equals host memory (no VM)"
        headroom = host_memory - docker_memory
        reserve = Limits.from_dict(job.limit_overrides, job.repetitions, 1.0).host_reserve_mb
        detail = (
            f"host_memory_mb={host_memory}, docker_memory_mb={docker_memory}, "
            f"headroom_mb={headroom}, host_reserve_mb={reserve}"
        )
        if headroom < reserve:
            return False, f"host headroom is below the required reserve; {detail}"
        return True, f"host headroom meets the required reserve; {detail}"

    def host_ports_evidence_check() -> tuple[bool, str]:
        if deps.host_profile().get("container_network") != "host" or job.concurrency == 1:
            return True, "no shared-port evidence needed"
        if machine_check is None:
            return False, "machine check is unavailable"
        recorded = {task.get("name"): task for task in machine_check.tasks}
        unprobed: list[str] = []
        listening: list[str] = []
        names = (
            list(frozen_tasks) if frozen_tasks is not None else resolve_tasks(job, machine_check)
        )
        for name in names:
            ports = recorded.get(name, defaults.run_recorded_task()).get("listen_ports")
            if not isinstance(ports, list):
                unprobed.append(name)
            elif ports:
                listening.append(f"{name} ({', '.join(map(str, ports))})")
        problems: list[str] = []
        if listening:
            problems.append(
                "task(s) listen on ports in the shared host network namespace: "
                + "; ".join(listening)
                + "; run them at concurrency: 1"
            )
        if unprobed:
            problems.append(
                "the machine check has no listening-port evidence for "
                + ", ".join(unprobed)
                + "; rerun `hrr check-machine`"
            )
        if problems:
            return False, "; ".join(problems)
        return True, (
            f"the machine check saw no task listen on a port; concurrency {job.concurrency} "
            "on host networking"
        )

    return [
        _evaluate("children_resolve", deps.children_resolve),
        _evaluate("model_card", model_card_check),
        _evaluate("keys_present", keys_present_check),
        _evaluate("arms_pinned", arms_pinned_check),
        _evaluate("docker_clean", lambda: docker_clean_check(deps)),
        _evaluate("proxy_port_free", lambda: proxy_port_free_check(job, deps)),
        _evaluate("run_folder_not_live", lambda: run_folder_not_live_check(run_dir, deps)),
        _evaluate("single_run", lambda: single_run_check(runs_dir, deps)),
        _evaluate(
            "host_resources",
            lambda: host_resources_check(
                Limits.from_dict(
                    job.limit_overrides,
                    job.repetitions,
                    machine_check.verifier_timeout_multiplier if machine_check else 1.0,
                ),
                deps,
                runs_dir,
            ),
        ),
        _evaluate("machine_check_present", machine_check_present_check),
        _evaluate("machine_check_matches", machine_check_matches_check),
        _evaluate("tasks_included", tasks_included_check),
        _evaluate("memory_fits", memory_fits_check),
        _evaluate("host_headroom", host_headroom_check),
        _evaluate("proxy_host_reachable", lambda: proxy_host_reachable_check(job, deps)),
        _evaluate(
            "host_network_concurrency",
            lambda: host_network_concurrency_check(job, deps),
        ),
        _evaluate("host_ports_evidence", host_ports_evidence_check),
    ]


def resolve_tasks(job: Job, machine_check: MachineCheck) -> list[str]:
    included = set(job.tasks.include)
    excluded = set(job.tasks.exclude)
    return [
        task
        for task in machine_check.included
        if task not in excluded and (not included or task in included)
    ]


def task_source_record(job: Job) -> dict:
    tasks = job.tasks
    images = {"images": tasks.images} if tasks.images == "build" else {}
    if tasks.kind == "dataset":
        return {"dataset": tasks.dataset, **images}
    if tasks.kind == "path":
        return {"path": tasks.path, **images}
    if tasks.kind == "git":
        git = {"url": tasks.git_url, "commit": tasks.git_commit}
        if tasks.git_path is not None:
            git["path"] = tasks.git_path
        return {"git": git, **images}
    raise ValueError(f"unknown task source kind {tasks.kind!r}")
