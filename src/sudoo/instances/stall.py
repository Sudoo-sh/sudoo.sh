"""An instance that runs and does not answer: does it work, or does it hang?

Whether it answers cannot tell the two apart: during a long installation of modules an application answers nobody
either. What tells them apart, whatever the reason, is whether anything moves:

    working    its services use the processor (STALL_CPU_PERCENT of one core on average), or its database runs a
               query that does not wait for a lock
    stuck      neither, for STALL_MINUTES: it will most likely stay like that
    long       it works, but has answered nobody for STALL_LONG_MINUTES and its log says nothing new: a loop, or
               work much larger than expected
    looking    it is not known yet (it just stopped answering, or it just started)

Why it hangs is a second question, asked once it does: the framework looks (Framework.stall_cause). "Unknown" is an
answer too, and is shown like the others. An instance with a job of the panel is not looked at: the job shows what it does.

Only instances that run, do not answer and have no job are asked anything, each question with a time limit, in a loop of
its own, so that a question that hangs as well delays nobody. With STALL_ASK_WHERE its application is asked where it
stands, which adds a report to its log.

Nothing in an instance is stopped by itself. The ways out (WAYS) are offered on its page and run as a job when somebody
chooses one. Only a program it waits for can also be ended without being asked, once STALL_END_PROGRAM_MINUTES is set.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from sudoo import frameworks
from sudoo.config import settings

if TYPE_CHECKING:
    from sudoo.instances import gateway

log = logging.getLogger(__name__)

LOOKING, WORKING, STUCK, LONG = "looking", "working", "stuck", "long"
KINDS = (
    "print",  # a document that does not get printed
    "helper",  # another program the application started and waits for
    "outside",  # a service outside the instance that does not answer
    "database_lock",  # its database waits for another change to end
    "database",  # an answer of its database
    "memory",  # it has no memory left
    "sleep",  # code that waits on purpose
    "code",  # a place in the code, without a known reason
    "unknown",
)
WAYS = (
    "end_program",  # end the program it waits for
    "end_change",  # end the open change its database waits for
    "start_clean",  # stop it, take back the work it did not finish, start it
)
UNBLOCK, UNBLOCK_AUTO = "Get it answering again", "Get it answering again (automatic)"  # the jobs
CAUSE_AGAIN_SECONDS = 300  # a cause is looked for again after this long while it hangs, then after twice as long
CAUSE_AGAIN_MOST_SECONDS = 4 * 3600
LOG_SECONDS = 10  # how often the log is read for the module it is at
QUIET_LOG_SECONDS = 60  # and when it named none for a while: it only does not start


@dataclass
class Case:
    """One instance that does not answer."""

    since: float
    state: str = LOOKING
    samples: deque[tuple[float, float]] = field(default_factory=lambda: deque(maxlen=2000))  # (time, % of one core)
    moved: float = 0.0  # when it last did anything
    progress: dict[str, Any] | None = None  # the modules it works on (Framework.progress)
    cause: dict[str, Any] | None = None
    looked: float = 0.0
    again: float = 0.0  # seconds until the cause is looked for again
    read: float = 0.0  # when its log was read
    checked: float = 0.0
    ended: bool = False  # the program it waited for was ended by itself


_CASES: dict[str, Case] = {}
_LOCK = threading.Lock()


def _waits() -> dict[str, dict[str, Any]]:
    """The instances to look at: those the monitor saw run without answering, and no job works on them."""
    from sudoo.instances import monitor

    return {name: seen for name, seen in list(monitor.STATUS.items()) if monitor.status(name) == "starting"}


def check(now: float | None = None) -> None:
    """Look at every instance that does not answer, once."""
    now = time.time() if now is None else now
    waiting = _waits() if settings.stall_watch else {}
    with _LOCK:
        for name in [n for n in _CASES if n not in waiting]:
            del _CASES[name]
    for name, seen in waiting.items():
        with _LOCK:
            case = _CASES.setdefault(name, Case(since=now, moved=now))
        try:
            _look(name, case, seen.get("load"), now)
        except Exception:  # noqa: BLE001 - one instance that cannot be looked at does not end the round for the others
            log.exception("%s does not answer, and could not be looked at", name)


def _look(name: str, case: Case, load: float | None, now: float) -> None:
    case.checked = now
    framework = frameworks.of(name)
    if load is not None:
        case.samples.append((now, load))
    window = settings.stall_minutes * 60
    while case.samples and case.samples[0][0] < now - window:
        case.samples.popleft()
    # the average, not the latest number: a database tidies up now and then beside an application that hangs
    average = sum(value for _, value in case.samples) / len(case.samples) if case.samples else None
    if now - case.read >= (LOG_SECONDS if case.progress or now - case.since < window else QUIET_LOG_SECONDS):
        case.progress, case.read = framework.progress(name), now
    if load is None or average is None or average >= settings.stall_cpu_percent:
        case.moved = now  # what was not measured is not said to hang
    if case.progress:
        case.moved = min(now, max(case.moved, float(case.progress["at"])))
    if now - case.moved >= window:
        if framework.database_works(name):  # a query that reads a slow disk uses no processor
            case.moved = now
        else:
            _set(case, STUCK, framework, name, now)
            _end_program(case, framework, name, now)
            return
    said = max(case.since, float(case.progress["at"]) if case.progress else 0)
    if now - said >= settings.stall_long_minutes * 60:
        _set(case, LONG, framework, name, now)
        return
    case.cause = None
    if now - case.since >= min(window, 60):
        case.state = WORKING
    else:
        case.state = LOOKING


def _set(case: Case, state: str, framework: frameworks.Framework, name: str, now: float) -> None:
    if case.state != state or now - case.looked >= case.again:
        case.again = min(case.again * 2, CAUSE_AGAIN_MOST_SECONDS) if case.state == state else CAUSE_AGAIN_SECONDS
        case.cause = framework.stall_cause(name) or {"kind": "unknown"}
        case.looked = now
    case.state = state


def _end_program(case: Case, framework: frameworks.Framework, name: str, now: float) -> None:
    from sudoo.core import jobs

    after = settings.stall_end_program_minutes * 60
    if not after or now - case.moved < after or case.ended or "end_program" not in framework.stall_ways(case.cause):
        return
    if jobs.unfinished(name):
        return
    case.ended = True  # once: when it did not help, a person decides
    jobs.start(name, UNBLOCK_AUTO, "restart", framework.unblock, name, "end_program")


def ways(name: str) -> tuple[str, ...]:
    """The ways out that are offered for instance `name` now, the least first."""
    with _LOCK:
        case = _CASES.get(name)
        if case is None or case.state not in (STUCK, LONG):
            return ()
        cause = case.cause
    return frameworks.of(name).stall_ways(cause)


def of(name: str) -> dict[str, Any] | None:
    """What is known of instance `name` while it does not answer; None when it answers, does not run, or a job works
    on it. "since" and the other times are seconds since 1970."""
    with _LOCK:
        case = _CASES.get(name)
        if case is None:
            return None
        return {
            "state": case.state,
            "since": case.since,
            "moved_at": case.moved,
            "progress": dict(case.progress) if case.progress else None,
            "cause": dict(case.cause) if case.cause else None,
        }


def quiet(name: str, now: float | None = None) -> gateway.Quiet | None:
    """The page visitors of instance `name` get while it installs modules or hangs, or None: they go to it. An
    ordinary start, and work nobody can name, has none: the visit waits for the answer as it always did."""
    from sudoo.instances import gateway  # late: the gateway asks this module

    now = time.time() if now is None else now
    with _LOCK:
        case = _CASES.get(name)
        if case is None or not settings.stall_page_seconds or now - case.since < settings.stall_page_seconds:
            return None
        progress, stuck, since, checked = case.progress, case.state == STUCK, case.since, case.checked
    if not (progress or stuck):
        return None
    until = (checked // 60 + 3) * 60  # in whole minutes: routes.json changes once a minute at most because of it
    if stuck or not progress:
        return gateway.Quiet("unanswered", since, until)
    return gateway.Quiet("installing", since, until, int(progress["number"]), int(progress["of"]))


def seen(name: str) -> tuple[Any, ...]:
    """What changes when a page that shows the instance has to be drawn again."""
    found = of(name)
    if found is None:
        return ()
    progress, cause = found["progress"] or {}, found["cause"] or {}
    return (found["state"], progress.get("number"), progress.get("of"), cause.get("kind"), cause.get("line"))


def run_forever() -> None:
    """Background loop, beside the monitor's."""
    while True:
        time.sleep(max(settings.metrics_interval_seconds, 5))
        check()
