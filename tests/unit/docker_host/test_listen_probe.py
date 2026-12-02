from __future__ import annotations

import subprocess
import threading
from types import SimpleNamespace

from harbor_research_runner.docker_host.listen_probe import ListenProbe, Sample, parse_listeners

_HEADER = (
    "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt"
    "   uid  timeout inode\n"
)


def _row(sl: int, port: int, state: str, inode: int) -> str:
    return (
        f"   {sl}: 00000000:{port:04X} 00000000:0000 {state} 00000000:00000000 "
        f"00:00000000 00000000     0        0 {inode} 1 0000000000000000 100 0 0 10 0\n"
    )


def _probe_output(rows: str, owned_inodes: list[int], errors: str = "") -> str:
    fds = "".join(
        f"lrwx------ 1 root root 64 Dec  1 10:00 {n} -> socket:[{inode}]\n"
        for n, inode in enumerate(owned_inodes, start=3)
    )
    return (
        _HEADER
        + rows
        + "--hrr-listen-probe--\n/proc/1/fd:\n"
        + "lrwx------ 1 root root 64 Dec  1 10:00 0 -> /dev/null\n"
        + fds
        + errors
    )


def _ok(text: str) -> SimpleNamespace:
    return SimpleNamespace(returncode=0, stdout=text)


def test_parse_listeners_keeps_listening_sockets_the_container_owns() -> None:
    rows = _row(0, 8000, "0A", 111) + _row(1, 5432, "0A", 222) + _row(2, 40000, "01", 333)

    assert parse_listeners(_probe_output(rows, [111, 333])) == Sample(frozenset({8000}), True)


def test_parse_listeners_ignores_sockets_of_other_trials_in_a_shared_namespace() -> None:
    assert parse_listeners(_probe_output(_row(0, 8000, "0A", 111), [])) == Sample(frozenset(), True)


def test_parse_listeners_reads_ipv6_tables() -> None:
    row = (
        "   0: 00000000000000000000000000000000:1F90 00000000000000000000000000000000:0000 "
        "0A 00000000:00000000 00:00000000 00000000     0        0 444 1 0 100 0 0 10 0\n"
    )

    assert parse_listeners(_probe_output(row, [444])) == Sample(frozenset({8080}), True)


def test_parse_listeners_tolerates_processes_that_exit_mid_listing() -> None:
    errors = "ls: cannot access '/proc/77/fd': No such file or directory\n"

    assert parse_listeners(_probe_output("", [], errors)) == Sample(frozenset(), True)


def test_parse_listeners_marks_partial_descriptor_access_incomplete_but_keeps_ports() -> None:
    errors = "ls: cannot open directory '/proc/12/fd': Permission denied\n"

    assert parse_listeners(_probe_output(_row(0, 8000, "0A", 1), [1], errors)) == Sample(
        frozenset({8000}), False
    )


def test_parse_listeners_without_socket_tables_or_descriptors_is_incomplete() -> None:
    assert parse_listeners("") is None
    assert parse_listeners("--hrr-listen-probe--\n") == Sample(frozenset(), False)
    assert parse_listeners(_HEADER + "--hrr-listen-probe--\n") == Sample(frozenset(), False)


def _fake_docker(containers: str, outputs: dict[str, object]):
    calls: list[list[str]] = []
    lock = threading.Lock()

    def run(argv: list[str], **_kwargs) -> SimpleNamespace:
        with lock:
            calls.append(argv)
        if argv[1] == "ps":
            return _ok(containers)
        output = outputs[argv[2]]
        if isinstance(output, BaseException):
            raise output
        return output

    return run, calls


def test_sample_once_groups_ports_by_trial_project() -> None:
    run, _calls = _fake_docker(
        "c1\ttrial-a__env\nc2\ttrial-a__env\nc3\ttrial-b__env\nc4\tunrelated\n",
        {
            "c1": _ok(_probe_output(_row(0, 8000, "0A", 1), [1])),
            "c2": _ok(_probe_output(_row(0, 5432, "0A", 2), [2])),
            "c3": _ok(_probe_output("", [])),
        },
    )
    probe = ListenProbe(run=run)

    probe.sample_once()

    assert probe.listeners() == {
        "trial-a": frozenset({8000, 5432}),
        "trial-b": frozenset(),
    }


def test_sample_once_skips_the_hrr_proxy_relay() -> None:
    run, calls = _fake_docker(
        "main\ttrial-a__env\tmain\nrelay\ttrial-a__env\thrr-proxy-relay\n",
        {
            "main": _ok(_probe_output("", [])),
            "relay": _ok(_probe_output(_row(0, 8766, "0A", 1), [1])),
        },
    )
    probe = ListenProbe(run=run)

    probe.sample_once()

    assert probe.listeners() == {"trial-a": frozenset()}
    assert not any("relay" in call for call in calls)


def test_an_unreadable_sidecar_leaves_a_quiet_project_unprobed() -> None:
    run, _calls = _fake_docker(
        "main\ttrial-a__env\nsidecar\ttrial-a__env\n",
        {
            "main": _ok(_probe_output("", [])),
            "sidecar": SimpleNamespace(returncode=126, stdout=""),
        },
    )
    probe = ListenProbe(run=run)

    probe.sample_once()

    assert probe.listeners() == {"trial-a": None}


def test_partial_descriptor_access_leaves_a_quiet_project_unprobed() -> None:
    denied = "ls: cannot open directory '/proc/12/fd': Permission denied\n"
    run, _calls = _fake_docker("c1\ttrial-a__env\n", {"c1": _ok(_probe_output("", [], denied))})
    probe = ListenProbe(run=run)

    probe.sample_once()

    assert probe.listeners() == {"trial-a": None}


def test_ports_found_are_kept_when_coverage_is_incomplete() -> None:
    run, _calls = _fake_docker(
        "main\ttrial-a__env\nsidecar\ttrial-a__env\n",
        {
            "main": _ok(_probe_output(_row(0, 8000, "0A", 1), [1])),
            "sidecar": subprocess.TimeoutExpired(["docker"], 10),
        },
    )
    probe = ListenProbe(run=run)

    probe.sample_once()

    assert probe.listeners() == {"trial-a": frozenset({8000})}


def test_one_complete_sample_per_container_is_enough() -> None:
    denied = "ls: cannot open directory '/proc/12/fd': Permission denied\n"
    outputs: dict[str, object] = {"c1": _ok(_probe_output("", [], denied))}
    run, _calls = _fake_docker("c1\ttrial-a__env\n", outputs)
    probe = ListenProbe(run=run)

    probe.sample_once()
    outputs["c1"] = _ok(_probe_output("", []))
    probe.sample_once()

    assert probe.listeners() == {"trial-a": frozenset()}


def test_probe_samples_concurrently_until_exit() -> None:
    both_started = threading.Barrier(2, timeout=5)

    def run(argv: list[str], **_kwargs) -> SimpleNamespace:
        if argv[1] == "ps":
            return _ok("c1\ttrial-a__env\nc2\ttrial-b__env\n")
        both_started.wait()  # deadlocks unless the two containers are probed at once
        return _ok(_probe_output("", []))

    with ListenProbe(run=run, interval_s=0.01, max_workers=2) as probe:
        while len(probe.listeners()) < 2 or None in probe.listeners().values():
            pass

    assert probe.listeners() == {"trial-a": frozenset(), "trial-b": frozenset()}


def test_probe_stops_scheduling_on_exit() -> None:
    calls: list[str] = []

    def run(argv: list[str], **_kwargs) -> SimpleNamespace:
        calls.append(argv[1])
        return _ok("c1\ttrial-a__env\n") if argv[1] == "ps" else _ok(_probe_output("", []))

    probe = ListenProbe(run=run, interval_s=0.01)
    with probe:
        while "exec" not in calls:
            pass
    settled = len(calls)

    assert probe._thread is not None and not probe._thread.is_alive()
    assert len(calls) == settled


def test_probe_survives_docker_errors() -> None:
    attempts: list[int] = []
    retried = threading.Event()

    def run(_argv: list[str], **_kwargs) -> SimpleNamespace:
        attempts.append(1)
        if len(attempts) >= 2:
            retried.set()
        raise FileNotFoundError("docker")

    with ListenProbe(run=run, interval_s=0.01) as probe:
        assert retried.wait(timeout=5)

    assert probe.listeners() == {}
