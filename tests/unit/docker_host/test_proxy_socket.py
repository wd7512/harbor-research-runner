from __future__ import annotations

import socket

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
