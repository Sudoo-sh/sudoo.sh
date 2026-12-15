"""Deploy windows, the maths: when a policy lets a push be applied to an instance, and when it opens next.

A policy is {"timezone", "windows", "freezes"} (clean() checks what is sent):

    timezone    an IANA name such as "Africa/Cairo", or None: the server's DEPLOY_WINDOW_TIMEZONE (else TIMEZONE)
                decides (projects/deploy_windows.py picks the zone; everything here gets it)
    windows     [{"days": [0..6] (Monday is 0), "start": "HH:MM", "end": "HH:MM" or "24:00"}]: the times pushes are
                applied, on local wall-clock time. A window whose end is not after its start crosses midnight and
                belongs to the day it starts ("22:00"-"02:00" on Friday is Friday night until Saturday 02:00); the
                same start and end is the whole day from the start. The end is not inside the window. No windows at
                all: every time is allowed (freezes still apply).
    freezes     [{"start": "YYYY-MM-DD", "end": "YYYY-MM-DD", "reason"}]: whole local days (both included) when
                nothing is applied, whatever the windows say, with a reason shown to everyone.

The days the clocks change: the windows follow the local clock. A window that starts in the hour skipped in spring
opens when the clock jumps (02:30 on a night that goes from 02:00 to 03:00 opens at 03:00) if it is still open then; one
wholly inside the skipped hour does not open that day. In the hour repeated in autumn a window opens at the first of the
two times (it is open during both). Nothing ever opens at a guessed time.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

MAX_WINDOWS = 20
MAX_FREEZES = 50
REASON_MAX = 300
HORIZON_DAYS = 400
"""How far ahead next_opening() looks for an opening (beyond it the answer is "no opening")."""
DAY_MINUTES = 24 * 60
STATUSES = ("open", "waiting", "frozen", "no_opening")

_START = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_END = re.compile(r"^(([01]\d|2[0-3]):[0-5]\d|24:00)$")
_DATE = re.compile(r"^\d{4}-\d\d-\d\d$")
_KEYS = frozenset({"timezone", "windows", "freezes"})

Policy = dict[str, Any]


# ---------------------------------------------------------------- cleaning what is sent


def clean_timezone(value: Any) -> str | None:
    """An IANA time zone name, or None (the server's). Raises ValueError."""
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ValueError("timezone: a time zone name such as Africa/Cairo, or null for the server's.")
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise ValueError("timezone: unknown time zone; use a name such as UTC or Africa/Cairo.") from error
    return value


def _window(raw: Any, index: int) -> dict[str, Any]:
    where = f"windows[{index}]"
    if not isinstance(raw, Mapping) or set(raw) != {"days", "start", "end"}:
        raise ValueError(f'{where}: {{"days": [0-6], "start": "HH:MM", "end": "HH:MM"}}.')
    days = raw["days"]
    if (
        not isinstance(days, list)
        or not days
        or any(isinstance(d, bool) or not isinstance(d, int) or not 0 <= d <= 6 for d in days)
    ):
        raise ValueError(f"{where}.days: one or more days, 0 (Monday) to 6 (Sunday).")
    start, end = raw["start"], raw["end"]
    if not isinstance(start, str) or not _START.match(start):
        raise ValueError(f"{where}.start: a time HH:MM, 00:00 to 23:59.")
    if not isinstance(end, str) or not _END.match(end):
        raise ValueError(f"{where}.end: a time HH:MM, 00:00 to 24:00.")
    return {"days": sorted(set(days)), "start": start, "end": end}


def _day(value: Any, where: str) -> date:
    if not isinstance(value, str) or not _DATE.match(value):
        raise ValueError(f"{where}: a date YYYY-MM-DD.")
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise ValueError(f"{where}: a date YYYY-MM-DD.") from error


def _freeze(raw: Any, index: int) -> dict[str, str]:
    where = f"freezes[{index}]"
    if not isinstance(raw, Mapping) or set(raw) != {"start", "end", "reason"}:
        raise ValueError(f'{where}: {{"start": "YYYY-MM-DD", "end": "YYYY-MM-DD", "reason": "..."}}.')
    first, last = _day(raw["start"], f"{where}.start"), _day(raw["end"], f"{where}.end")
    if last < first:
        raise ValueError(f"{where}: the end is before the start.")
    reason = raw["reason"]
    if (
        not isinstance(reason, str)
        or not reason.strip()
        or len(reason.strip()) > REASON_MAX
        or any(ord(c) < 32 or ord(c) == 127 for c in reason)
    ):
        raise ValueError(f"{where}.reason: why nothing is deployed, 1 to {REASON_MAX} characters on one line.")
    return {"start": first.isoformat(), "end": last.isoformat(), "reason": reason.strip()}


def clean(raw: Any) -> Policy:
    """A policy as sent, checked and in order. Raises ValueError with a sentence for people."""
    if not isinstance(raw, Mapping):
        raise ValueError('policy: {"timezone", "windows", "freezes"}.')
    unknown = sorted(set(raw) - _KEYS)
    if unknown:
        raise ValueError(f"policy: unknown key {str(unknown[0])[:40]!r}; send timezone, windows and freezes.")
    windows = raw.get("windows") or []
    freezes = raw.get("freezes") or []
    if not isinstance(windows, list) or len(windows) > MAX_WINDOWS:
        raise ValueError(f"windows: a list of at most {MAX_WINDOWS} windows.")
    if not isinstance(freezes, list) or len(freezes) > MAX_FREEZES:
        raise ValueError(f"freezes: a list of at most {MAX_FREEZES} freezes.")
    return {
        "timezone": clean_timezone(raw.get("timezone")),
        "windows": [_window(w, i) for i, w in enumerate(windows)],
        "freezes": [_freeze(f, i) for i, f in enumerate(freezes)],
    }


def restricted(policy: Mapping[str, Any]) -> bool:
    """Whether the policy keeps any time from applying pushes (a window or a freeze)."""
    return bool(policy.get("windows")) or bool(policy.get("freezes"))


# ---------------------------------------------------------------- open or not


def _minutes(text: str) -> int:
    hours, minutes = text.split(":")
    return int(hours) * 60 + int(minutes)


def _in_window(found: Mapping[str, Any], weekday: int, minute: int) -> bool:
    start, end = _minutes(found["start"]), _minutes(found["end"])
    days = found["days"]
    if start < end:
        return weekday in days and start <= minute < end
    # crosses midnight (or the whole day from its start): the evening of its day, the morning of the next
    return (weekday in days and minute >= start) or ((weekday - 1) % 7 in days and minute < end)


def _freeze_on(freezes: Sequence[Mapping[str, str]], day: date) -> dict[str, str] | None:
    for found in freezes:
        if found["start"] <= day.isoformat() <= found["end"]:
            return dict(found)
    return None


def state_at(policy: Mapping[str, Any], zone: ZoneInfo, at: datetime) -> dict[str, Any]:
    """{"open": whether a push may be applied at `at`, "freeze": the freeze that closes it, or None}."""
    local = at.astimezone(zone)
    freeze = _freeze_on(policy.get("freezes") or [], local.date())
    if freeze is not None:
        return {"open": False, "freeze": freeze}
    windows = policy.get("windows") or []
    if not windows:
        return {"open": True, "freeze": None}
    minute = local.hour * 60 + local.minute
    return {"open": any(_in_window(w, local.weekday(), minute) for w in windows), "freeze": None}


# ---------------------------------------------------------------- the next opening


def instant(local: datetime, zone: ZoneInfo) -> datetime:
    """The moment (UTC) a local wall-clock time happens: the first of two in the repeated hour; for a time the clock
    skips, the moment the clock jumps past it."""
    first = local.replace(tzinfo=zone, fold=0).astimezone(UTC)
    if first.astimezone(zone).replace(tzinfo=None) == local:
        return first
    other = local.replace(tzinfo=zone, fold=1).astimezone(UTC)
    moment, last = min(first, other), max(first, other)
    while moment < last and moment.astimezone(zone).replace(tzinfo=None) < local:
        moment += timedelta(minutes=1)
    return moment


def _candidates(policy: Mapping[str, Any], zone: ZoneInfo, day: date) -> list[datetime]:
    """The moments of `day` (local) at which the policy may open: its windows' starts, the end of a freeze."""
    midnight = datetime(day.year, day.month, day.day)
    found = [
        instant(midnight + timedelta(minutes=_minutes(w["start"])), zone)
        for w in policy.get("windows") or []
        if day.weekday() in w["days"]
    ]
    if any(f["end"] == (day - timedelta(days=1)).isoformat() for f in policy.get("freezes") or []):
        found.append(instant(midnight, zone))
    return sorted(found)


def next_opening(policy: Mapping[str, Any], zone: ZoneInfo, at: datetime) -> datetime | None:
    """When pushes may be applied next: `at` itself when the policy is open then, else the first opening within
    HORIZON_DAYS, else None."""
    if state_at(policy, zone, at)["open"]:
        return at
    today = at.astimezone(zone).date()
    for offset in range(HORIZON_DAYS + 1):
        for moment in _candidates(policy, zone, today + timedelta(days=offset)):
            if moment >= at and state_at(policy, zone, moment)["open"]:
                return moment
    return None


def _offset(zone: ZoneInfo, at: datetime) -> str:
    delta = at.astimezone(zone).utcoffset() or timedelta(0)
    minutes = int(delta.total_seconds() // 60)
    sign = "-" if minutes < 0 else "+"
    return f"{sign}{abs(minutes) // 60:02d}:{abs(minutes) % 60:02d}"


def describe(policy: Mapping[str, Any], zone: ZoneInfo, at: datetime) -> dict[str, Any]:
    """What the policy means at `at`: {"restricted", "open", "status" (open, waiting for the next opening, frozen, or
    no opening within the horizon), "freeze", "next_opening" (a UTC datetime or None), "timezone", "utc_offset"}."""
    now = state_at(policy, zone, at)
    opening = next_opening(policy, zone, at)
    if now["open"]:
        status = "open"
    elif now["freeze"] is not None:
        status = "frozen"
    elif opening is not None:
        status = "waiting"
    else:
        status = "no_opening"
    return {
        "restricted": restricted(policy),
        "open": now["open"],
        "status": status,
        "freeze": now["freeze"],
        "next_opening": opening,
        "timezone": zone.key,
        "utc_offset": _offset(zone, at),
    }
