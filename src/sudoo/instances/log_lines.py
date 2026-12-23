"""The lines the programs of an instance write, when it runs another framework than the default one: its services are
several programs (an application server, workers, a web server, a database server), each with a format of its own.

parse(text) gives the parts of a line that starts an entry (level, logger, message; the time is the one the engine gave
the line, so programs in any time zone agree), or None for a line that goes on with the one before it. hide(text) masks
the values of parameters in addresses that open something: a web server writes the address of every request, and one of
them may set a password."""

from __future__ import annotations

import re

LEVELS = {
    "debug": "DEBUG", "info": "INFO", "note": "INFO", "notice": "INFO", "system": "INFO", "warn": "WARNING",
    "warning": "WARNING", "error": "ERROR", "err": "ERROR", "crit": "CRITICAL", "critical": "CRITICAL",
    "alert": "CRITICAL", "emerg": "CRITICAL", "fatal": "CRITICAL",
}  # fmt: skip

_LEVEL = f"(?P<level>{'|'.join(LEVELS)})"
_DAY = r"\d{4}[-/]\d\d[-/]\d\d \d\d:\d\d:\d\d"
_FORMATS = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        # a Python program: 2026-12-23 10:00:00,123 ERROR shop.api text
        rf"^{_DAY}(?:,\d+)? {_LEVEL} (?P<logger>[\w.\-]+):? (?P<message>.*)$",
        # an application server: [2026-12-23 10:00:00 +0000] [7] [INFO] text
        rf"^\[{_DAY} [+-]\d{{4}}\] \[\d+\] \[{_LEVEL}\] (?P<message>.*)$",
        # a web server's problems: 2026/12/23 10:00:00 [error] 7#7: *1 text
        rf"^{_DAY} \[{_LEVEL}\] (?P<message>\d+#\d+: .*)$",
        # a database server: 2026-12-23 10:00:00 0 [Note] text, 2026-12-23 10:00:00+00:00 [Note] [Entrypoint]: text
        rf"^{_DAY}(?:[+-]\d\d:\d\d| +\d+) \[{_LEVEL}\] (?P<message>.*)$",
        # a worker: 10:00:00 text
        r"^\d\d:\d\d:\d\d (?P<message>.*)$",
        # a request: 10.0.0.9 - - [23/Dec/2026:10:00:00 +0000] "GET /app HTTP/1.1" 200 512 "-" "..."
        r'^(?P<message>\S+ \S+ \S+ \[[^\]]+\] "[^"]*" (?P<status>\d{3}) .*)$',
    )
)
_SECRET = re.compile(
    r"(?P<name>[?&][^=&\s\"']*(?:key|token|password|passwd|pwd|secret|signature|otp|sid|code)[^=&\s\"']*=)[^&\s\"']+",
    re.IGNORECASE,
)


def parse(text: str) -> dict[str, str] | None:
    for pattern in _FORMATS:
        found = pattern.match(text)
        if found:
            parts = found.groupdict()
            level = LEVELS.get((parts.get("level") or "").lower(), "")
            if parts.get("status"):  # an answer the server failed to give
                level = "ERROR" if parts["status"].startswith("5") else "INFO"
            return {"level": level, "logger": parts.get("logger") or "", "message": parts["message"]}
    return None


def hide(text: str) -> str:
    return _SECRET.sub(r"\g<name>***", text)
