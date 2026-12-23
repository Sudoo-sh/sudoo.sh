"""The only way out of a build (engines/build_exit.py): what it lets through, and that it ends with the panel."""

from __future__ import annotations

import asyncio
import http.server
import os
import re
import socket
import subprocess
import sys
import threading
from collections.abc import Iterator

import pytest

from sudoo.engines import build_exit
from sudoo.engines.build_exit import NotFound, Rules
from sudoo.notifications.guard import Refused

PUBLIC = "140.82.121.4"


@pytest.fixture
def names(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[str]]:
    found = {"github.com": [PUBLIC], "git.internal": ["10.0.0.7"], "both.example.com": [PUBLIC, "10.0.0.7"]}

    def lookup(host: str, port: int) -> list[str]:
        if host not in found:
            raise OSError("not known")
        return found[host]

    monkeypatch.setattr(build_exit, "lookup", lookup)
    return found


def test_a_public_address_is_used_as_it_was_checked(names: dict[str, list[str]]) -> None:
    assert Rules().check("GitHub.com.", 443) == [PUBLIC]


@pytest.mark.parametrize(
    "host",
    [
        "git.internal", "both.example.com", "127.0.0.1", "10.0.0.7", "172.17.0.1", "192.168.1.1", "100.64.0.1",
        "169.254.169.254", "0.0.0.0", "::1", "[::1]", "fe80::1", "fd00::1", "::ffff:10.0.0.7", "64:ff9b::a00:7",
        "2130706433", "0x7f.1", "a b", "",
    ],
)  # fmt: skip
def test_nothing_private_or_local_is_reached(names: dict[str, list[str]], host: str) -> None:
    with pytest.raises(Refused):
        Rules().check(host, 443)


def test_a_name_that_is_not_found_is_looked_up_again_and_is_no_refusal(
    names: dict[str, list[str]], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """One failed lookup must not tell a download tool that the address is forbidden: it would not try again."""
    monkeypatch.setattr(build_exit, "LOOK_AGAIN", (0.0, 0.0))
    known, asked = build_exit.lookup, []

    def lookup(host: str, port: int) -> list[str]:
        asked.append(host)
        if len(asked) < 3:
            raise OSError("try again")
        return known(host, port)

    monkeypatch.setattr(build_exit, "lookup", lookup)
    assert asyncio.run(build_exit.Exit(Rules())._look_up("github.com", 443)) == [PUBLIC]
    with pytest.raises(NotFound):
        asyncio.run(build_exit.Exit(Rules())._look_up("nowhere.example.com", 443))

    async def answer() -> bytes:
        server = await asyncio.start_server(build_exit.Exit(Rules()).serve, "127.0.0.1", 0)
        reader, writer = await asyncio.open_connection(*server.sockets[0].getsockname())
        writer.write(b"CONNECT nowhere.example.com:443 HTTP/1.1\r\n\r\n")
        return await reader.read()

    assert asyncio.run(answer()).startswith(b"HTTP/1.1 502")
    assert "refused" not in capsys.readouterr().out


@pytest.mark.parametrize("port", [22, 25, 5432, 6379, 8080, 0])
def test_other_ports_are_refused(names: dict[str, list[str]], port: int) -> None:
    with pytest.raises(Refused):
        Rules().check("github.com", port)
    if port:
        assert Rules(ports=frozenset({port})).check("github.com", port) == [PUBLIC]


def test_an_administrator_can_allow_a_private_host_or_network(names: dict[str, list[str]]) -> None:
    assert Rules(allowed="git.internal").check("git.internal", 443) == ["10.0.0.7"]
    assert Rules(allowed="10.0.0.0/8").check("git.internal", 443) == ["10.0.0.7"]


def test_metadata_services_are_never_reached(names: dict[str, list[str]]) -> None:
    names["meta.internal"] = ["169.254.169.254"]
    for host in ("meta.internal", "169.254.169.254"):
        with pytest.raises(Refused):
            Rules(allowed="meta.internal,169.254.0.0/16").check(host, 80)


def test_the_servers_own_public_addresses_are_refused(names: dict[str, list[str]]) -> None:
    with pytest.raises(Refused):
        Rules(own=frozenset({PUBLIC})).check("github.com", 443)


def test_only_the_listed_hosts_and_those_below_them(names: dict[str, list[str]]) -> None:
    names["codeload.github.com"] = names["notgithub.com"] = [PUBLIC]
    rules = Rules(only="github.com")
    assert rules.check("github.com", 443) and rules.check("codeload.github.com", 443)
    for host in ("notgithub.com", PUBLIC):
        with pytest.raises(Refused):
            rules.check(host, 443)


# ---------------------------------------------------------------- the running process


class Site(http.server.BaseHTTPRequestHandler):
    seen: list[tuple[str, str]] = []

    def do_GET(self) -> None:
        Site.seen.append((self.path, self.headers.get("Host", "")))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"hello")

    def log_message(self, *_: object) -> None:
        pass


@pytest.fixture
def site() -> Iterator[int]:
    Site.seen = []
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_port
    server.shutdown()
    server.server_close()


class Exit:
    def __init__(self, *options: str) -> None:
        self.process = subprocess.Popen(
            [sys.executable, "-m", "sudoo.engines.build_exit", "--listen", "127.0.0.1", "--port", "0", *options],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            env={k: v for k, v in os.environ.items() if k in ("PATH", "PYTHONPATH", "ODOO_ROOT")},
        )
        assert self.process.stdout
        ready = re.fullmatch(r"ready 127\.0\.0\.1:(\d+)\n", self.process.stdout.readline())
        assert ready
        self.port = int(ready[1])

    def ask(self, *parts: bytes) -> bytes:
        with socket.create_connection(("127.0.0.1", self.port), timeout=10) as sock:
            for part in parts[:-1]:
                sock.sendall(part)
                assert sock.recv(1000).startswith(b"HTTP/1.1 200")
            sock.sendall(parts[-1])
            answer = b""
            while more := sock.recv(4096):
                answer += more
        return answer


@pytest.fixture
def started() -> Iterator[list[Exit]]:
    made: list[Exit] = []
    yield made
    for one in made:
        one.process.kill()
        one.process.communicate()


def test_it_passes_on_what_is_allowed(site: int, started: list[Exit]) -> None:
    started.append(Exit("--ports", str(site), "--allowed", "127.0.0.0/8"))
    target = f"127.0.0.1:{site}"
    tunnel = f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n\r\n".encode()
    assert started[0].ask(tunnel, b"GET /tunnel HTTP/1.0\r\n\r\n").endswith(b"hello")
    plain = f"GET http://{target}/plain?a=1 HTTP/1.1\r\nHost: other\r\nProxy-Connection: keep-alive\r\n\r\n"
    assert started[0].ask(plain.encode()).endswith(b"hello")
    assert Site.seen == [("/tunnel", ""), ("/plain?a=1", target)]


def test_it_says_what_it_refused(site: int, started: list[Exit]) -> None:
    started.append(Exit("--ports", str(site)))
    for asked in (f"CONNECT 127.0.0.1:{site} HTTP/1.1", f"GET http://127.0.0.1:{site}/ HTTP/1.1", "nonsense"):
        answer = started[0].ask(f"{asked}\r\n\r\n".encode())
        assert answer.startswith((b"HTTP/1.1 403", b"HTTP/1.1 400"))
    assert Site.seen == []
    assert started[0].process.stdout
    assert started[0].process.stdout.readline() == f"refused 127.0.0.1:{site}\n"


def test_it_ends_when_the_panel_does(started: list[Exit]) -> None:
    started.append(Exit())
    process = started[0].process
    assert process.stdin
    process.stdin.close()  # what a panel that stops leaves behind, whatever stopped it
    assert process.wait(timeout=10) == 0
    process.stdin = None


def test_it_ends_after_its_time(started: list[Exit]) -> None:
    started.append(Exit("--seconds", "1"))
    assert started[0].process.wait(timeout=10) == 0
