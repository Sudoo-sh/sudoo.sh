"""Hide likely secrets and personal details in the lines of a failed step before anything is shown for sending.

This reduces what leaves; it cannot guarantee that no secret is included. It works on text that failure.clean() has
already cleaned (server paths, addresses, GitHub-style tokens, container names), and adds what clean() does not hide:
Authorization and Bearer values, name=value pairs whose name looks secret (password, secret, token, key...), command
line flags with a secret, addresses with a user name and password of any scheme, private-key blocks, JWTs, well
known key shapes, long random-looking strings, e-mail addresses and IPv6 addresses.

Wrapping is handled only for common cases (a private key block, a credential whose value continues on the next
line, runs of long token lines). Known limits, stated on the screen and in the docs: a secret broken over two lines
in any other way, a secret with no recognisable
name or shape (a plain word after "is"), a personal name or a company name in a message, and text in a language the
patterns do not know are NOT hidden. The person who confirms sees the result before it is sent.
"""

from __future__ import annotations

import ipaddress
import re
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

import regex

from sudoo.core.failure import clean

HIDDEN = "<hidden>"
SECONDS = 1.0
"""Longest time the patterns may take on one text. A crafted line can make a pattern take minutes, and the text comes
from a repository or a log: past the limit nothing of the text is shown, never the text as it was."""
_until = threading.local()


@contextmanager
def bounded(seconds: float) -> Iterator[None]:
    """Everything the patterns of this module do inside ends with TimeoutError after `seconds` in all."""
    before = getattr(_until, "at", None)
    ends = time.monotonic() + seconds
    _until.at = ends if before is None else min(before, ends)
    try:
        yield
    finally:
        _until.at = before


class _Bounded:
    """A pattern that stops at the time limit in force (bounded), and lets other threads work meanwhile."""

    def __init__(self, pattern: str, flags: int = 0) -> None:
        self._pattern = regex.compile(pattern, flags | regex.V0)

    @staticmethod
    def _limits() -> dict[str, Any]:
        at = getattr(_until, "at", None)
        left = SECONDS if at is None else at - time.monotonic()
        if left <= 0:
            raise TimeoutError
        return {"timeout": left, "concurrent": True}

    def sub(self, repl: str | Callable[[Any], str], text: str) -> str:
        return self.subn(repl, text)[0]

    def subn(self, repl: str | Callable[[Any], str], text: str) -> tuple[str, int]:
        found: tuple[str, int] = self._pattern.subn(repl, text, **self._limits())
        return found

    def search(self, text: str) -> Any:
        return self._pattern.search(text, **self._limits())

    def match(self, text: str) -> Any:
        return self._pattern.match(text, **self._limits())


_PEM = _Bounded(
    r"-----BEGIN [A-Z0-9 ]*(?:PRIVATE KEY|CERTIFICATE|PGP[A-Z ]*BLOCK)-----.*?(?:-----END [A-Z0-9 ]*-----|\Z)", regex.S
)
_AUTH = _Bounded(
    r"(?i)\b(authorization|proxy-authorization)(\"?\s*[:=]\s*\"?)(?:(bearer|basic|token|digest)\s+)?[^\s\"',;]+"
)
_BEARER = _Bounded(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}")
_NAME = (
    r"[\w.-]*(?:pass(?:word|wd|phrase)?|pwd|secret|token|api[_-]?key|apikey|access[_-]?key|private[_-]?key|"
    r"credential|auth|signature|cookie|session[_-]?id|dsn|connection[_-]?string|(?<![a-z])key(?![a-z]))[\w.-]*"
)
_PAIR = _Bounded(
    rf"(?i)(?<![\w-])((?:--)?{_NAME})([\"']?\s*[:=]\s*)(\"(?:[^\"\\\n]|\\.)*\"|'(?:[^'\\\n]|\\.)*'|[^\n]+)"
)  # a quoted value may hold a backslash-escaped quote; an unclosed quote falls back to the rest of the line
_FLAG = _Bounded(
    r"(?i)(--[\w-]*(?:pass(?:word|wd)?|token|secret|api[_-]?key|access[_-]?key|auth)[\w-]*\s+)(\"[^\"]*\"|'[^']*'|\S+)"
)
_USERINFO = _Bounded(
    r"\b([a-zA-Z][a-zA-Z0-9+.-]*://)"
    r"(?:[^\s/]*@"  # everything up to the last "@" before the first "/" (a password may hold ":", "@", "?", "#")
    r"|[^\s/@:]*:(?!\d{1,5}(?:/|\s|$))[^\s]*@)"  # a password with a "/" in it: up to the last "@" of the word, unless
)  # what follows the first ":" is a port (host:8080/path?x=a@b is an address, not a credential)
_CLI_USER = _Bounded(r"(?i)(\s(?:-u|--user)(?:\s+|=))[^\s:]+:\S+")  # curl -u user:pass
_CLI_P = _Bounded(r"(?<=\s)-p\S+")  # mysql -pPASSWORD (the value is stuck to the flag)
_IS = _Bounded(r"(?i)\b(pass(?:word|wd|phrase)|secret|token|api key|private key)\b([^\n]{0,60}?\b(?:is|was)\s+)(\S+)")
_WORD_DIGIT = _Bounded(r"(?i)\b(token|secret|password|passwd)(\s+)(?=\S*\d)\S+")  # "token hunter2"
_JWT = _Bounded(r"\beyJ[A-Za-z0-9_-]{5,}\.eyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{3,}")
_KNOWN = _Bounded(
    r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sudoo_[A-Za-z0-9_-]{16,}|sk-[A-Za-z0-9_-]{20,}|"
    r"xox[baprs]-[A-Za-z0-9-]{10,}|AIza[0-9A-Za-z_-]{30,}|(?:AKIA|ASIA)[0-9A-Z]{16}|glpat-[A-Za-z0-9_-]{20,}|"
    r"npm_[A-Za-z0-9]{30,}|pypi-[A-Za-z0-9_-]{30,})\b"
)
_HEX = _Bounded(r"(?<![\w/.-])[0-9a-fA-F]{32,}(?![\w/.-])")
_RANDOM = _Bounded(r"(?<![\w/.+-])[A-Za-z0-9+/_-]{40,}={0,2}(?![\w/.+-])")
_EMAIL = _Bounded(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
_V6 = _Bounded(r"(?<![\w:])[0-9A-Fa-f:]{3,45}(?![\w:])")
_V4 = _Bounded(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")


_TOKEN_LINE = _Bounded(r"^\s*[A-Za-z0-9+/_=.-]{8,}\s*$")
_LONG_TOKEN_LINE = _Bounded(r"^\s*[A-Za-z0-9+/_=-]{20,}\s*$")
_ENDS_WITH_SECRET = _Bounded(rf"(?i)(?<![\w-])(?:--)?{_NAME}[\"']?\s*[:=]\s*\S+$")
_ENDS_WITH_LONG_TOKEN = _Bounded(r"(?:^|\s)[A-Za-z0-9+/_=-]{20,}\s*$")
_ENDS_WITH_BEARER = _Bounded(r"(?i)\b(?:bearer|basic)\s*$")


def _join_wrapped(text: str) -> str:
    """Best-effort: a credential that a tool wrapped onto the next line(s), as one line, so the patterns see it whole.
    Joins a line that ends with a secret-looking name=value, or with Bearer/Basic, to the token-only line after it,
    and runs of long token-only lines (a wrapped key or hash) to each other. Other wrapping is not recognised."""
    lines = text.split("\n")
    out: list[str] = []
    for line in lines:
        if out and _TOKEN_LINE.match(line):
            previous = out[-1]
            if _ENDS_WITH_BEARER.search(previous):
                out[-1] = f"{previous} {line.strip()}"
                continue
            if _ENDS_WITH_SECRET.search(previous):
                out[-1] = previous.rstrip().rstrip("\"'") + line.strip()
                continue
            if _ENDS_WITH_LONG_TOKEN.search(previous) and len(line.strip()) >= 12:
                out[-1] = previous.rstrip() + line.strip()
                continue
        out.append(line)
    return "\n".join(out)


def _random(match: re.Match[str]) -> str:
    text = match.group(0)
    # a long identifier made of letters only, or of lower-case words with dashes, is not a secret; a mix is
    mixed = sum(bool(re.search(p, text)) for p in (r"[a-z]", r"[A-Z]", r"\d")) >= 2
    return HIDDEN if mixed and not text.isalpha() else text


def _v6(match: re.Match[str]) -> str:
    text = match.group(0)
    if text.count(":") < 2:
        return text
    try:
        ipaddress.IPv6Address(text)
    except ValueError:
        return text
    return "<address>"


def scrub(text: str) -> tuple[str, int]:
    """(`text` with likely secrets hidden, how many places were changed). `text` is lines of a failed step. A text the
    patterns cannot finish in time (SECONDS) is hidden whole."""
    try:
        with bounded(SECONDS):
            return _scrub(text)
    except TimeoutError:
        return HIDDEN, 1


def _scrub(text: str) -> tuple[str, int]:
    cleaned = "\n".join(clean(line) for line in text.splitlines())
    count = 0

    def sub(pattern: _Bounded, repl: str | Callable[[re.Match[str]], str], value: str) -> str:
        nonlocal count
        value, n = pattern.subn(repl, value)
        count += n
        return value

    out = sub(_PEM, HIDDEN, _join_wrapped(cleaned))
    out = sub(_AUTH, lambda m: f"{m.group(1)}{m.group(2)}{HIDDEN}", out)
    out = sub(_BEARER, lambda m: f"{m.group(1)} {HIDDEN}", out)
    out = sub(_USERINFO, lambda m: f"{m.group(1)}{HIDDEN}@", out)
    out = sub(_PAIR, lambda m: f"{m.group(1)}{m.group(2)}{HIDDEN}", out)
    out = sub(_FLAG, lambda m: f"{m.group(1)}{HIDDEN}", out)
    out = sub(_CLI_USER, lambda m: f"{m.group(1)}{HIDDEN}", out)
    out = sub(_CLI_P, "-p" + HIDDEN, out)
    out = sub(_IS, lambda m: f"{m.group(1)}{m.group(2)}{HIDDEN}", out)
    out = sub(_WORD_DIGIT, lambda m: f"{m.group(1)}{m.group(2)}{HIDDEN}", out)
    out = sub(_JWT, HIDDEN, out)
    out = sub(_KNOWN, HIDDEN, out)
    out = sub(_HEX, HIDDEN, out)
    before = out
    out = _RANDOM.sub(_random, out)
    count += int(out != before) and out.count(HIDDEN) - before.count(HIDDEN)
    out = sub(_EMAIL, "<email>", out)
    before = out
    out = _V6.sub(_v6, out)
    count += out.count("<address>") - before.count("<address>")
    out = sub(_V4, "<address>", out)
    return out, count
