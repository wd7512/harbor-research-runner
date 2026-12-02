from __future__ import annotations

import shutil
import socket
import tempfile
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from harbor_research_runner.docker_host.proxy_socket import SOCKET_NAME, serve


@pytest.fixture
def short_dir() -> Iterator[Path]:
    # A Unix socket path is limited to about 100 bytes; pytest's tmp_path can be longer.
    path = Path(tempfile.mkdtemp(prefix="hrr-", dir="/tmp"))
    yield path
    shutil.rmtree(path, ignore_errors=True)


def _echo_server() -> tuple[socket.socket, int]:
    server = socket.create_server(("127.0.0.1", 0))

    def run() -> None:
        while True:
            try:
                connection, _address = server.accept()
            except OSError:
                return
            with connection:
                while data := connection.recv(1024):
                    connection.sendall(data.upper())

    threading.Thread(target=run, daemon=True).start()
    return server, server.getsockname()[1]


def _start(path: Path, port: int) -> tuple[threading.Event, threading.Thread]:
    stopped, ready = threading.Event(), threading.Event()
    thread = threading.Thread(
        target=serve, args=(path, ("127.0.0.1", port), stopped), kwargs={"ready": ready}
    )
    thread.start()
    assert ready.wait(5)
    return stopped, thread


def test_proxy_socket_forwards_each_connection_to_the_proxy(short_dir: Path):
    upstream, port = _echo_server()
    path = short_dir / SOCKET_NAME
    stopped, thread = _start(path, port)
    try:
        for message in (b"first", b"second"):
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                client.connect(str(path))
                client.sendall(message)
                client.shutdown(socket.SHUT_WR)
                assert client.recv(1024) == message.upper()
        assert path.stat().st_mode & 0o777 == 0o600
    finally:
        stopped.set()
        thread.join(5)
        upstream.close()

    assert not thread.is_alive()
    assert not path.exists()


def test_proxy_socket_closes_the_client_when_the_proxy_is_down(short_dir: Path):
    unused = socket.create_server(("127.0.0.1", 0))
    port = unused.getsockname()[1]
    unused.close()
    path = short_dir / SOCKET_NAME
    stopped, thread = _start(path, port)
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.connect(str(path))
            client.settimeout(5)
            assert client.recv(1024) == b""
    finally:
        stopped.set()
        thread.join(5)
