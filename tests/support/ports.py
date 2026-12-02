"""Collision-free local ports for tests that bind a server after choosing its port.

Binding port 0 returns an ephemeral port, which the kernel may hand to any other socket (another
xdist worker's server, or any outgoing connection) between the reservation closing and the server
binding. Each worker instead draws from its own block below the Linux ephemeral range (32768+),
so only that worker can choose a port in it.
"""

from __future__ import annotations

import itertools
import os
import socket

_BASE = 20000
_BLOCK = 100
_counter = itertools.count()


def _worker_index() -> int:
    worker = os.environ.get("PYTEST_XDIST_WORKER", "gw0")
    digits = worker.removeprefix("gw")
    return int(digits) if digits.isdigit() else 0


def free_port() -> int:
    """A free 127.0.0.1 port from this worker's block."""
    start = _BASE + (_worker_index() * _BLOCK) % (32768 - _BASE - _BLOCK)
    for _ in range(_BLOCK):
        port = start + next(_counter) % _BLOCK
        with socket.socket() as sock:
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                continue
        return port
    raise RuntimeError(f"no free port in {start}..{start + _BLOCK - 1}")
