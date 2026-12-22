"""One reading of a repository's branches (`git ls-remote`, github.heads) for everything that asks in the same check.

Many instances follow one repository, and the checks for new commits (triggers/polling.py) and for new and deleted
branches (projects/automation.py) look at the same ones. Inside `since(moment)` a reading another caller made at or
after `moment` is used instead of connecting again; anywhere else github.heads always reads. A reading that failed is
shared too: nothing changes on it, and the next check reads again.

The two checks begin together (`pause`, `began`): rounds are counted from the panel's start, so each repository is
read once per round and never later than one interval after the last time.
"""

from __future__ import annotations

import contextlib
import threading
import time
from collections.abc import Callable, Iterator
from typing import NamedTuple

Heads = tuple[dict[str, str], str | None, str | None]  # github.heads: branches, default branch, error
KEPT = 500  # repositories remembered at most
_STARTED = time.monotonic()
_EARLY = 0.5  # seconds a round may seem to begin before its time (rounding)


class Reading(NamedTuple):
    at: float  # when it was asked for (time.monotonic)
    address: str
    heads: Heads


_asked = threading.local()
_readings: dict[str, Reading] = {}
_locks: dict[str, threading.Lock] = {}
_lock = threading.Lock()


@contextlib.contextmanager
def since(moment: float) -> Iterator[None]:
    """In this thread, a reading made at or after `moment` (time.monotonic) is recent enough."""
    before = getattr(_asked, "since", None)
    _asked.since = moment
    try:
        yield
    finally:
        _asked.since = before


def moment() -> float | None:
    """The moment given to since() in this thread; None outside it."""
    found: float | None = getattr(_asked, "since", None)
    return found


def read(repository: str, address: str, fresh: Callable[[], Heads]) -> Heads:
    """The branches of `repository`: a recent enough reading (since), else fresh(). Threads asking for the same
    repository inside since() wait for one reading. A failure counts for the very `address` it was read at only:
    another way of writing it may work."""
    recent = moment()
    if recent is None:
        return _keep(repository, address, fresh)
    with _lock:
        one = _locks.setdefault(repository, threading.Lock())
    with one:
        found = _readings.get(repository)
        if found is not None and found.at >= recent and (not found.heads[2] or found.address == address):
            return _copy(found.heads)
        return _keep(repository, address, fresh)


def _keep(repository: str, address: str, fresh: Callable[[], Heads]) -> Heads:
    at = time.monotonic()
    heads = fresh()
    with _lock:
        known = _readings.get(repository)
        if known is None or known.at <= at:
            _readings.pop(repository, None)  # the newest is last
            _readings[repository] = Reading(at, address, _copy(heads))
        while len(_readings) > KEPT:
            _readings.pop(next(iter(_readings)))
    return heads


def _copy(heads: Heads) -> Heads:
    return dict(heads[0]), heads[1], heads[2]


def age(repository: str) -> float:
    """Seconds since the latest reading of `repository` (0 when there is none: just read some other way)."""
    found = _readings.get(repository)
    return max(0.0, time.monotonic() - found.at) if found else 0.0


def forget() -> None:
    """Forget every reading (tests)."""
    with _lock:
        _readings.clear()


# ---------------------------------------------------------------- rounds


def pause(interval: float) -> float:
    """Seconds until the next round of a check that runs every `interval` seconds."""
    left = interval - (time.monotonic() - _STARTED) % interval
    return left if left > min(_EARLY, interval / 2) else left + interval


def began(interval: float) -> float:
    """When the current round of a check that runs every `interval` seconds began (time.monotonic)."""
    rounds = (time.monotonic() - _STARTED + min(_EARLY, interval / 2)) // interval
    return _STARTED + rounds * interval
