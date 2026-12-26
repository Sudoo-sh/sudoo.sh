"""Asking an instance whether it answers: one GET, and only the status of the answer.

The answer comes from the code of the instance, so the panel takes no more of it than it needs: a redirect is an answer
like any other and is not followed, `timeout` is for the whole question (connecting, TLS, sending and waiting, however
slowly the bytes come), and at most HEAD_MAX bytes are read. local_opener() is for the few questions that need the page
itself: it follows a redirect only to the same server and port.
"""

from __future__ import annotations

import re
import socket
import ssl
import time
import urllib.request
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

HEAD_MAX = 64 * 1024
_STATUS = re.compile(rb"^HTTP/\d(?:\.\d)? (\d{3})(?: |\r|\n)")


def status(
    url: str, timeout: float, headers: Mapping[str, str] | None = None, context: ssl.SSLContext | None = None
) -> int:
    """The HTTP status `url` answers with, within `timeout` seconds in all. OSError when nothing answers in time
    (TimeoutError) or the answer is not HTTP."""
    parts = urlsplit(url)
    secure = parts.scheme == "https"
    host, port = parts.hostname or "", parts.port or (443 if secure else 80)
    deadline = time.monotonic() + timeout

    def left() -> float:
        seconds = deadline - time.monotonic()
        if seconds <= 0:
            raise TimeoutError("timed out")
        return seconds

    asked = {"Host": parts.netloc, "User-Agent": "Sudoo.sh", **(headers or {}), "Connection": "close"}
    path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    lines = [f"GET {path} HTTP/1.1", *(f"{key}: {value}" for key, value in asked.items()), "", ""]
    conn: socket.socket = socket.create_connection((host, port), timeout=left())
    try:
        if secure:
            conn.settimeout(left())
            if context is None:
                context = ssl.create_default_context()
                context.minimum_version = ssl.TLSVersion.TLSv1_2
            conn = context.wrap_socket(conn, server_hostname=host)
        conn.settimeout(left())
        conn.sendall("\r\n".join(lines).encode("latin-1"))
        head = b""
        while b"\n" not in head and len(head) < HEAD_MAX:
            conn.settimeout(left())
            piece = conn.recv(4096)
            if not piece:
                break
            head += piece
    finally:
        conn.close()
    found = _STATUS.match(head)
    if found is None:
        raise OSError("the answer is not HTTP")
    return int(found.group(1))


class _SameServer(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        if urlsplit(newurl)[:2] != urlsplit(req.full_url)[:2]:
            return None  # answered with the redirect itself, as an HTTPError
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def local_opener() -> urllib.request.OpenerDirector:
    """An opener without proxies that follows a redirect only within the server and port it was asked for."""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _SameServer())
