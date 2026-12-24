"""The only way out of a build (engines/build_network.py): a small proxy that lets it download from public addresses.

A build runs code other people wrote. Its own network has no way out, so whatever it asks for goes through here:

    - only the ports given (443 and 80);
    - every address a host name has must be public: nothing on this server, in its network or among the instances. A
      host name or network an administrator listed may be private, a cloud metadata service or link-local address never;
    - never this server's own public addresses;
    - the connection goes to an address that was checked, and the name is not looked up a second time;
    - with a list of hosts, those and the ones below them only.

It runs beside the build as a process of its own, `python -m sudoo.engines.build_exit`, and writes `ready ADDRESS:PORT`
and one `refused HOST:PORT` for each it refused. The panel holds its standard input open: when that ends, because the
build is over or the panel stopped for whatever reason, it ends too. It also ends after `--seconds`.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import ipaddress
import os
import re
import socket
import sys
import threading
from dataclasses import dataclass
from urllib.parse import urlsplit

from sudoo.explain.destination import never
from sudoo.notifications import guard
from sudoo.notifications.guard import Refused

PORT = 3128
MAX_HEAD = 64 * 1024
MAX_CONNECTIONS = 256
MAX_REPORTED = 50
CONNECT_SECONDS = 20.0
LOOK_AGAIN = (0.5, 2.0)  # seconds before a host name that was not found is looked up again
_HOST = re.compile(r"[a-z0-9_]([a-z0-9_.-]*[a-z0-9_])?")


def lookup(host: str, port: int) -> list[str]:
    """The addresses of a host name (replaced by the tests)."""
    found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [str(info[4][0]).split("%")[0] for info in found]


class NotFound(Exception):
    """A host name without an address, now. Not a refusal: the next try may find it."""


@dataclass(frozen=True, slots=True)
class Rules:
    ports: frozenset[int] = frozenset({443, 80})
    allowed: str = ""  # host names and networks that may be private, comma-separated
    only: str = ""  # empty: every public host
    own: frozenset[str] = frozenset()  # this server's public addresses

    def check(self, host: str, port: int) -> list[str]:
        """The addresses the connection may go to. Raises Refused, or NotFound."""
        host = host.lower().rstrip(".").removeprefix("[").removesuffix("]")
        if port not in self.ports:
            raise Refused("this port is not allowed")
        only = [name.strip().lower() for name in self.only.split(",") if name.strip()]
        if only and not any(host == name or host.endswith(f".{name}") for name in only):
            raise Refused("this host is not in the list")
        found = _addresses(host, port)
        hosts, networks = guard.listed(self.allowed)
        for ip in found:
            private = host in hosts or any(ip in network for network in networks)
            if never(ip) or str(guard.embedded(ip)) in self.own or not (private or guard.public(ip)):
                raise Refused("this address is private or local")
        return [str(ip) for ip in found]


def _addresses(host: str, port: int) -> list[guard.IPAddress]:
    with contextlib.suppress(ValueError):
        return [ipaddress.ip_address(host)]
    # an address written in another way (0x7f.1, 2130706433) is no host name: the last part of one is never a number
    if not _HOST.fullmatch(host) or re.match(r"(0x[0-9a-f]*|\d+)$", host.rsplit(".", 1)[-1]):
        raise Refused("this is not a host name")
    try:
        found = lookup(host, port)
    except (OSError, UnicodeError):
        found = []
    if not found:
        raise NotFound
    return [ipaddress.ip_address(one) for one in dict.fromkeys(found)]


class Exit:
    def __init__(self, rules: Rules) -> None:
        self.rules = rules
        self._reported: set[str] = set()
        self._free = asyncio.Semaphore(MAX_CONNECTIONS)

    async def serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        async with self._free:
            try:
                await self._answer(reader, writer)
            except (OSError, ValueError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
                pass  # one side went away, or did not speak HTTP
            finally:
                writer.close()

    async def _answer(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        head = (await reader.readuntil(b"\r\n\r\n")).decode("latin-1")
        first, *headers = head.rstrip("\r\n").split("\r\n")
        try:
            method, target, _ = first.split(" ")
            parts = urlsplit(f"//{target}" if method == "CONNECT" else target)
            host, port = parts.hostname or "", parts.port or (0 if method == "CONNECT" else 80)
            if not host or parts.scheme not in ("", "http") or (method != "CONNECT" and not parts.scheme):
                raise ValueError(target)
        except ValueError:
            await _say(writer, "400 Bad Request")
            return
        try:
            addresses = await self._look_up(host, port)
        except NotFound:
            # what a proxy answers when the way behind it failed: tools try again, which they do not after a refusal
            await _say(writer, "502 Bad Gateway", "This host name could not be found.\n")
            return
        except Refused as error:
            self._report(host, port)
            await _say(writer, "403 Forbidden", f"The build may not reach this address: {error}.\n")
            return
        there = await _connect(addresses, port)
        if there is None:
            await _say(writer, "502 Bad Gateway")
            return
        far_reader, far_writer = there
        try:
            if method == "CONNECT":
                writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
            else:
                dropped = ("host:", "proxy-", "connection:", "keep-alive:")
                kept = [line for line in headers if not line.lower().startswith(dropped)]
                path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
                authority = target.split("/")[2].rsplit("@", 1)[-1]
                lines = [f"{method} {path} HTTP/1.1", f"Host: {authority}", *kept, "Connection: close", "", ""]
                far_writer.write("\r\n".join(lines).encode("latin-1"))
            await asyncio.gather(_copy(reader, far_writer), _copy(far_reader, writer))
        finally:
            far_writer.close()

    async def _look_up(self, host: str, port: int) -> list[str]:
        for wait in LOOK_AGAIN:
            with contextlib.suppress(NotFound):
                return await asyncio.get_running_loop().run_in_executor(None, self.rules.check, host, port)
            await asyncio.sleep(wait)
        return await asyncio.get_running_loop().run_in_executor(None, self.rules.check, host, port)

    def _report(self, host: str, port: int) -> None:
        name = f"{re.sub(r'[^a-zA-Z0-9.:_-]', '?', host)[:200]}:{port}"
        if name not in self._reported and len(self._reported) < MAX_REPORTED:
            self._reported.add(name)
            print(f"refused {name}", flush=True)


async def _say(writer: asyncio.StreamWriter, status: str, text: str = "") -> None:
    writer.write(f"HTTP/1.1 {status}\r\nContent-Length: {len(text)}\r\nConnection: close\r\n\r\n{text}".encode())
    await writer.drain()


async def _connect(addresses: list[str], port: int) -> tuple[asyncio.StreamReader, asyncio.StreamWriter] | None:
    for address in addresses:
        with contextlib.suppress(OSError, TimeoutError):
            return await asyncio.wait_for(asyncio.open_connection(address, port), CONNECT_SECONDS)
    return None


async def _copy(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    """Until one side is done; the other direction may still have something to say."""
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
        if writer.can_write_eof():
            writer.write_eof()
    except OSError:
        writer.close()


def _end_with_the_panel() -> None:
    while os.read(sys.stdin.fileno(), 4096):
        pass
    os._exit(0)


async def _run(listen: str, port: int, rules: Rules, seconds: float) -> None:
    # by default the address on the build's own network, the only one there is when this starts: never all of them
    address = listen or socket.gethostbyname(socket.gethostname())
    server = await asyncio.start_server(Exit(rules).serve, address, port, limit=MAX_HEAD)
    print(f"ready {address}:{server.sockets[0].getsockname()[1]}", flush=True)
    await asyncio.sleep(seconds)
    os._exit(0)


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m sudoo.engines.build_exit")
    parser.add_argument("--listen", default="")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--ports", default="443,80")
    parser.add_argument("--allowed", default="")
    parser.add_argument("--only", default="")
    parser.add_argument("--own", default="")
    parser.add_argument("--seconds", type=float, default=86400)
    given = parser.parse_args()
    threading.Thread(target=_end_with_the_panel, daemon=True).start()
    ports = frozenset(int(port) for port in given.ports.split(","))
    own = frozenset(filter(None, given.own.split(",")))
    asyncio.run(_run(given.listen, given.port, Rules(ports, given.allowed, given.only, own), given.seconds))


if __name__ == "__main__":
    main()
