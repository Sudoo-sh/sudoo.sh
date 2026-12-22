"""What a failure helper may use while it answers one question: the SDK's FailureRun, counted and limited.

Every use checks again that the question may go on: its time, its limits and the month's, that nobody cancelled it, and
that Ask AI, the plugin, the project's switch and the person's rights still allow it. The tokens are the panel's own
count: an estimate before a request leaves, then what the provider's answer says (tokens_in).
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from typing import Any

from sudoo_plugin_sdk import Caller, ServiceError
from sudoo_plugin_sdk.plugins import (
    FileEntry,
    FileMatch,
    FileText,
    HttpRequest,
    HttpResponse,
    RunLimits,
    RunStopped,
    RunUsage,
)

from sudoo import plugin_transport
from sudoo.config import settings

from . import usage
from .files import Files

STEPS = ("reading", "thinking", "writing")


def limits_now() -> RunLimits:
    return RunLimits(
        seconds=settings.ask_ai_seconds,
        tokens=settings.ask_ai_tokens_per_question,
        requests=settings.ask_ai_requests,
        file_calls=settings.ask_ai_file_calls,
    )


def estimate(body: bytes) -> int:
    """The most tokens a request is likely to use: its size, and the longest answer it asks for."""
    try:
        found = json.loads(body) if body else {}
    except (ValueError, RecursionError):
        found = {}
    asked = 0
    for name in ("max_tokens", "max_completion_tokens", "max_output_tokens"):
        value = found.get(name) if isinstance(found, dict) else None
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            asked = max(asked, value)
    return len(body) // 4 + asked


def tokens_in(answer: bytes) -> tuple[int, int] | None:
    """(input, output) tokens as the provider's answer counts them; None when it does not say. When the answer lists the
    models that ran one after the other (`usage.iterations`), all of them are charged: the total at the top may count
    only the last one, so the larger of the two is taken, never their sum."""
    try:
        found = json.loads(answer)
        counted = found["usage"]
    except (ValueError, KeyError, TypeError, RecursionError):
        return None
    if not isinstance(counted, dict):
        return None
    read, written = _counted(counted)
    each = counted.get("iterations")
    if isinstance(each, list):
        parts = [_counted(part) for part in each if isinstance(part, dict)]
        read = max(read, sum(part[0] for part in parts))
        written = max(written, sum(part[1] for part in parts))
    return (read, written) if read or written else None


def _counted(found: dict[str, Any]) -> tuple[int, int]:
    def number(name: str) -> int:
        value = found.get(name)
        return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0

    read = number("input_tokens") + number("cache_creation_input_tokens") + number("cache_read_input_tokens")
    return max(read, number("prompt_tokens")), max(number("output_tokens"), number("completion_tokens"))


class Run:
    """The FailureRun of one question. `stopped()` tells why it must end now, or None. `log` writes the audit entry of
    a request; `files` is None without the permission code.read."""

    def __init__(
        self,
        *,
        plugin_id: str,
        question_id: str,
        month: str,
        caller: Caller,
        question: str,
        language: str,
        limits: RunLimits,
        files: Files | None,
        stopped: Callable[[], str | None],
        step: Callable[[str], None],
        log: Callable[[bool, str], None],
    ) -> None:
        self._plugin_id, self._id, self._month = plugin_id, question_id, month
        self._caller, self._question, self._language = caller, question, language
        self._limits = limits
        self._source = files
        self._stopped, self._step, self._log = stopped, step, log
        self._lock = threading.Lock()
        self._begun = time.monotonic()
        self._closed = False
        self._input = self._output = self._held = self._requests = self._file_calls = 0

    # ------------------------------------------------------------ what the plugin sees

    @property
    def caller(self) -> Caller:
        return self._caller

    @property
    def question(self) -> str:
        return self._question

    @property
    def language(self) -> str:
        return self._language

    @property
    def limits(self) -> RunLimits:
        return self._limits

    @property
    def files(self) -> _CountedFiles:
        return _CountedFiles(self)

    def used(self) -> RunUsage:
        with self._lock:
            return RunUsage(time.monotonic() - self._begun, self._input, self._output, self._requests, self._file_calls)

    def transport(self, name: str) -> Callable[[HttpRequest], HttpResponse]:
        plugin_transport.destination(self._plugin_id, name)
        return lambda request: self._send(name, request)

    def progress(self, step: str) -> None:
        self.check()
        if step not in STEPS:
            raise ServiceError(400, "Not valid", "There is no such step.")
        self._step(step)

    def check(self) -> None:
        if self._closed:
            raise ServiceError(403, "Not allowed", "This question has ended.")
        if self._left() <= 0:
            raise RunStopped("time")
        if reason := self._stopped():
            raise RunStopped(reason)  # type: ignore[arg-type]

    # ------------------------------------------------------------ the panel's side

    def _left(self) -> float:
        return self._limits.seconds - (time.monotonic() - self._begun)

    def close(self) -> None:
        """The plugin answered, or its time is over: nothing works any more."""
        self._closed = True

    def count_file_call(self) -> Files:
        self.check()
        if self._source is None:
            raise ServiceError(403, "Not allowed", "The files of this branch are not available to the plugin.")
        with self._lock:
            if self._file_calls >= self._limits.file_calls:
                raise RunStopped("files")
            self._file_calls += 1
        return self._source

    def report(self, read: int, written: int) -> None:
        """The plugin's own count, at the end: what it counted above the panel's count is charged too."""
        with self._lock:
            more = max(0, read - self._input), max(0, written - self._output)
            self._input, self._output = self._input + more[0], self._output + more[1]
        if any(more):
            usage.charge(self._month, self._id, 0, *more)

    def _send(self, name: str, request: HttpRequest) -> HttpResponse:
        self.check()
        expected = estimate(bytes(request.body))
        with self._lock:
            if self._requests >= self._limits.requests:
                raise RunStopped("requests")
            if self._input + self._output + self._held + expected > self._limits.tokens:
                raise RunStopped("tokens")
            self._requests += 1
            self._held += expected
        try:
            usage.hold(self._month, self._id, expected, time.time() + self._left())
        except usage.Limit:
            with self._lock:
                self._held -= expected
            raise RunStopped("budget") from None
        charged = (expected, 0)  # when nobody can tell what it used
        outcome = "no answer"
        try:
            response = plugin_transport.send(self._plugin_id, name, request, max(1.0, self._left()))
            outcome = f"status {response.status}, {len(response.body)} bytes received"
            counted = tokens_in(response.body)
            charged = counted or (charged if 200 <= response.status < 300 else (0, 0))
            return response
        except ServiceError as error:  # it never left the panel
            charged, outcome = (0, 0), f"refused ({error.status})"
            raise
        except TimeoutError:
            outcome = "timed out"
            self.check()  # the question's own time ended it: say so
            raise
        finally:
            with self._lock:
                self._held -= expected
                self._input += charged[0]
                self._output += charged[1]
            usage.charge(self._month, self._id, expected, *charged)
            self._log(outcome.startswith("status 2"), f"{name}, {len(request.body)} bytes sent, {outcome}")


class _CountedFiles:
    """BranchFiles, each call counted against the question's limit."""

    def __init__(self, run: Run) -> None:
        self._run = run

    def read(self, path: str, start: int = 1, lines: int = 200) -> FileText:
        return self._run.count_file_call().read(path, start, lines)

    def search(self, text: str, path: str = "", regex: bool = False, max_results: int = 50) -> tuple[FileMatch, ...]:
        return self._run.count_file_call().search(text, path, regex, max_results)

    def list(self, path: str = "") -> list[FileEntry]:
        return self._run.count_file_call().list(path)
