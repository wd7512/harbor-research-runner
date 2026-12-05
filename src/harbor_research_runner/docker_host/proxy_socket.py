"""Expose the model proxy on a Unix socket.

On a host-network engine, a container with no network reaches the proxy through a relay
container that has a bind mount of this socket's folder and no network of its own (see
harbor_adapter.plugin.RunDockerEnvironment). This process forwards each connection on the
socket to the proxy's TCP address, byte for byte, until the lifeline closes.
"""

from __future__ import annotations

import argparse
import contextlib
import os
import socket
import stat
import threading
from pathlib import Path

from harbor_research_runner.docker_host.lifeline import start_lifeline_watch

SOCKET_NAME = "proxy.sock"
# Compose service name of the relay container (harbor_adapter.plugin); HRR's, not the task's.
RELAY_SERVICE = "hrr-proxy-relay"
SOCKET_ROOT = Path("/tmp")
_CHUNK = 65536


def socket_dir_for(session_id: str) -> Path:
    """The run's socket folder: the same path in every session of the run, so trials that a
    resume launches from the saved Harbor config reach the resumed proxy. Not under TMPDIR,
    which can differ between sessions, and short, for the Unix socket path limit."""
    return SOCKET_ROOT / f"hrr-proxy-{session_id}"


def make_socket_dir(path: Path) -> Path:
    path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
        raise RuntimeError(f"proxy socket folder {path} is not a folder owned by this user")
    path.chmod(0o700)
    return path


def _pipe(source: socket.socket, sink: socket.socket) -> None:
    """Copy one direction until EOF, then pass the half-close on; the other direction
    keeps running (a client may finish sending before the reply arrives)."""
    try:
        while data := source.recv(_CHUNK):
            sink.sendall(data)
    except OSError:
        for end in (source, sink):
            with contextlib.suppress(OSError):
                end.shutdown(socket.SHUT_RDWR)
        return
    with contextlib.suppress(OSError):
        sink.shutdown(socket.SHUT_WR)


def _forward(client: socket.socket, target: tuple[str, int]) -> None:
    try:
        upstream = socket.create_connection(target, timeout=10)
    except OSError:
        client.close()
        return
    upstream.settimeout(None)
    threading.Thread(target=_pipe, args=(client, upstream), daemon=True).start()
    _pipe(upstream, client)
    client.close()
    upstream.close()


def serve(path: Path, target: tuple[str, int], stopped: threading.Event, *, ready=None) -> None:
    path.unlink(missing_ok=True)
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(path))
    os.chmod(path, 0o600)
    server.listen(128)
    server.settimeout(0.5)
    if ready is not None:
        ready.set()
    try:
        while not stopped.is_set():
            try:
                client, _address = server.accept()
            except TimeoutError:
                continue
            client.settimeout(None)
            threading.Thread(target=_forward, args=(client, target), daemon=True).start()
    finally:
        server.close()
        path.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--socket", type=Path, required=True)
    parser.add_argument("--target-host", required=True)
    parser.add_argument("--target-port", type=int, required=True)
    parser.add_argument("--lifeline-fd", type=int)
    args = parser.parse_args(argv)
    stopped = threading.Event()
    start_lifeline_watch(args.lifeline_fd, stopped)
    serve(args.socket, (args.target_host, args.target_port), stopped)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
