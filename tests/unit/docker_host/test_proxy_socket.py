from __future__ import annotations

import socket
import stat
from pathlib import Path

import pytest

from harbor_research_runner.docker_host import proxy_socket
from harbor_research_runner.docker_host.proxy_socket import _pipe


def test_pipe_copies_until_eof_then_half_closes_only_the_sink_write_side():
    source_near, source_far = socket.socketpair()
    sink_near, sink_far = socket.socketpair()
    with source_near, source_far, sink_near, sink_far:
        source_far.sendall(b"request")
        source_far.shutdown(socket.SHUT_WR)

        _pipe(source_near, sink_near)

        assert sink_far.recv(1024) == b"request"
        assert sink_far.recv(1024) == b""
        # The reply direction is still open.
        sink_far.sendall(b"reply")
        assert sink_near.recv(1024) == b"reply"


def test_socket_dir_is_the_same_short_path_for_every_session_of_a_run():
    first = proxy_socket.socket_dir_for("7758a2900d975b3c8a81e1a258f2ca8f")
    again = proxy_socket.socket_dir_for("7758a2900d975b3c8a81e1a258f2ca8f")

    assert first == again == Path("/tmp/hrr-proxy-7758a2900d975b3c8a81e1a258f2ca8f")
    assert len(str(first / proxy_socket.SOCKET_NAME)) < 100
    assert proxy_socket.socket_dir_for("0" * 32) != first


def test_make_socket_dir_creates_a_private_folder_and_reuses_an_existing_one(tmp_path: Path):
    path = tmp_path / "hrr-proxy-a"

    assert proxy_socket.make_socket_dir(path) == path
    path.chmod(0o755)
    assert proxy_socket.make_socket_dir(path) == path

    assert stat.S_IMODE(path.stat().st_mode) == 0o700


def test_make_socket_dir_refuses_a_path_that_is_not_a_folder(tmp_path: Path):
    path = tmp_path / "hrr-proxy-a"
    path.write_text("", encoding="utf-8")

    with pytest.raises(FileExistsError):
        proxy_socket.make_socket_dir(path)


def test_make_socket_dir_refuses_a_symlink(tmp_path: Path):
    target = tmp_path / "elsewhere"
    target.mkdir()
    path = tmp_path / "hrr-proxy-a"
    path.symlink_to(target)

    with pytest.raises(RuntimeError, match="not a folder owned by this user"):
        proxy_socket.make_socket_dir(path)
