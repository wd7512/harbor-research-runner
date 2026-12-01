from __future__ import annotations

import subprocess
import threading
from types import SimpleNamespace

from harbor_research_runner.docker_host.listen_probe import ListenProbe, parse_listeners

_HEADER = (
    "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt"
    "   uid  timeout inode\n"
)


def _row(sl: int, port: int, state: str, inode: int) -> str:
    return (
        f"   {sl}: 00000000:{port:04X} 00000000:0000 {state} 00000000:00000000 "
        f"00:00000000 00000000     0        0 {inode} 1 0000000000000000 100 0 0 10 0\n"
    )


def _probe_output(rows: str, owned_inodes: list[int]) -> str:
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
    )


def test_parse_listeners_keeps_listening_sockets_the_container_owns() -> None:
    rows = _row(0, 8000, "0A", 111) + _row(1, 5432, "0A", 222) + _row(2, 40000, "01", 333)

    assert parse_listeners(_probe_output(rows, [111, 333])) == frozenset({8000})


def test_parse_listeners_ignores_sockets_of_other_trials_in_a_shared_namespace() -> None:
    rows = _row(0, 8000, "0A", 111)

    assert parse_listeners(_probe_output(rows, [])) == frozenset()


def test_parse_listeners_reads_ipv6_tables() -> None:
    row = (
        "   0: 00000000000000000000000000000000:1F90 00000000000000000000000000000000:0000 "
        "0A 00000000:00000000 00:00000000 00000000     0        0 444 1 0 100 0 0 10 0\n"
    )

    assert parse_listeners(_probe_output(row, [444])) == frozenset({8080})


def test_parse_listeners_is_none_when_the_container_could_not_be_read() -> None:
    assert parse_listeners("") is None
    assert parse_listeners("--hrr-listen-probe--\n") is None
    assert parse_listeners(_HEADER + "--hrr-listen-probe--\n") is None


def _fake_docker(containers: str, outputs: dict[str, SimpleNamespace]):
    calls: list[list[str]] = []

    def run(argv: list[str], **_kwargs) -> SimpleNamespace:
        calls.append(argv)
        if argv[1] == "ps":
            return SimpleNamespace(returncode=0, stdout=containers)
        return outputs[argv[2]]

    return run, calls


def test_sample_once_groups_ports_by_trial_project() -> None:
    owned = SimpleNamespace(returncode=0, stdout=_probe_output(_row(0, 8000, "0A", 1), [1]))
    sidecar = SimpleNamespace(returncode=0, stdout=_probe_output(_row(0, 5432, "0A", 2), [2]))
    quiet = SimpleNamespace(returncode=0, stdout=_probe_output("", []))
    run, _calls = _fake_docker(
        "c1\ttrial-a__env\nc2\ttrial-a__env\nc3\ttrial-b__env\nc4\tunrelated\n",
        {"c1": owned, "c2": sidecar, "c3": quiet},
    )
    probe = ListenProbe(run=run)

    probe.sample_once()

    assert probe.listeners() == {
        "trial-a": frozenset({8000, 5432}),
        "trial-b": frozenset(),
    }


def test_sample_once_leaves_unreadable_containers_unprobed() -> None:
    run, _calls = _fake_docker(
        "c1\ttrial-a__env\nc2\ttrial-b__env\nc3\ttrial-c__env\n",
        {
            "c1": SimpleNamespace(returncode=126, stdout=""),
            "c2": SimpleNamespace(returncode=0, stdout="no shell tools"),
        },
    )

    def run_with_timeout(argv: list[str], **kwargs) -> SimpleNamespace:
        if argv[1] == "exec" and argv[2] == "c3":
            raise subprocess.TimeoutExpired(argv, 10)
        return run(argv, **kwargs)

    probe = ListenProbe(run=run_with_timeout)

    probe.sample_once()

    assert probe.listeners() == {}


def test_probe_samples_until_exit() -> None:
    owned = SimpleNamespace(returncode=0, stdout=_probe_output(_row(0, 8000, "0A", 1), [1]))
    run, calls = _fake_docker("c1\ttrial-a__env\n", {"c1": owned})

    with ListenProbe(run=run, interval_s=0.01) as probe:
        while not any(call[1] == "exec" for call in calls):
            pass

    assert probe.listeners() == {"trial-a": frozenset({8000})}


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
