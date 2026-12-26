"""Asking an instance whether it answers (core/probe.py): the status only, no redirect followed, one time limit for the
whole question however slowly the answer comes, and only so much of it read."""

from __future__ import annotations

import socket
import threading
import time
import urllib.error
from collections.abc import Callable, Iterator

import pytest

from sudoo.config import live
from sudoo.core import probe
from sudoo.instances import odoo, seamless
from sudoo.status import DOWN, UP, checks

Serve = Callable[[Callable[[socket.socket], None]], int]


@pytest.fixture
def serve() -> Iterator[Serve]:
    """A server whose answer is what `answer` writes to the connection, once the request was read; its port."""
    servers: list[socket.socket] = []

    def start(answer: Callable[[socket.socket], None]) -> int:
        server = socket.create_server(("127.0.0.1", 0))
        servers.append(server)

        def one(conn: socket.socket) -> None:
            with conn:
                try:
                    conn.recv(65536)
                    answer(conn)
                except OSError:
                    pass  # the panel went away: what the test wants

        def forever() -> None:
            while True:
                try:
                    conn, _ = server.accept()
                except OSError:
                    return
                threading.Thread(target=one, args=(conn,), daemon=True).start()

        threading.Thread(target=forever, daemon=True).start()
        return int(server.getsockname()[1])

    yield start
    for server in servers:
        server.close()


def _redirect_to(port: int) -> Callable[[socket.socket], None]:
    to = f"http://127.0.0.1:{port}/elsewhere"
    return lambda conn: conn.sendall(f"HTTP/1.1 302 Found\r\nLocation: {to}\r\nContent-Length: 0\r\n\r\n".encode())


def _dripping(conn: socket.socket) -> None:
    for _ in range(200):
        conn.sendall(b"H")
        time.sleep(0.05)


def test_a_redirect_is_an_answer_and_is_not_followed(serve: Serve, monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[bytes] = []

    def other(conn: socket.socket) -> None:
        asked.append(b"asked")
        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n")

    port = serve(_redirect_to(serve(other)))
    assert probe.status(f"http://127.0.0.1:{port}/web/health", 5) == 302
    assert odoo.responds(port, 5)
    monkeypatch.setattr(checks, "_gateway_address", lambda name: f"http://127.0.0.1:{port}/web/health")
    assert checks.check_instance("any").state == UP
    assert seamless._status_of(port, "/web/login", 0) == 302
    assert not asked


def test_the_time_limit_is_for_the_whole_answer(serve: Serve, monkeypatch: pytest.MonkeyPatch) -> None:
    port = serve(_dripping)
    started = time.monotonic()
    with pytest.raises(TimeoutError):
        probe.status(f"http://127.0.0.1:{port}/", 0.4)
    assert not odoo.responds(port, 0.4)
    live.change({"status_check_timeout_seconds": 1})
    try:
        monkeypatch.setattr(checks, "_gateway_address", lambda name: f"http://127.0.0.1:{port}/web/health")
        found = checks.check_instance("any")
    finally:
        live.change({"status_check_timeout_seconds": None})
    assert found.state == DOWN and "No answer within 1 second" in str(found)
    assert time.monotonic() - started < 5


def test_only_so_much_of_an_answer_is_read(serve: Serve) -> None:
    def endless(conn: socket.socket) -> None:
        while True:
            conn.sendall(b"x" * 65536)

    with pytest.raises(OSError, match="not HTTP"):
        probe.status(f"http://127.0.0.1:{serve(endless)}/", 10)


def test_a_page_is_followed_within_its_own_server_only(serve: Serve) -> None:
    pages = iter([
        b"HTTP/1.1 303 See Other\r\nLocation: /web/login\r\nContent-Length: 0\r\n\r\n",
        b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok",
    ])  # fmt: skip
    port = serve(lambda conn: conn.sendall(next(pages)))
    with probe.local_opener().open(f"http://127.0.0.1:{port}/web/login?db=x", timeout=5) as page:
        assert page.read() == b"ok"
    away = serve(_redirect_to(port))
    with pytest.raises(urllib.error.HTTPError) as refused:
        probe.local_opener().open(f"http://127.0.0.1:{away}/", timeout=5)
    assert refused.value.code == 302
