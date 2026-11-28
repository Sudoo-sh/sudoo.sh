"""Working hours and days in a time zone: when a specialist can give a demo, and where a day ends.

Working hours are written as people say them, in the panel's time zone (TIMEZONE):

    mon-fri 09:00-17:00
    sun-thu 08:00-12:00, sun-thu 13:00-16:00      (several ranges, comma-separated)
    sat 10:00-14:00

parse() turns that into {weekday: [(start minute, end minute)]} (Monday is 0), and raises ValueError with what is
wrong. Nothing here reads the settings or the storage, so config.py may use parse() to check DEMO_WORKING_HOURS.
"""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_RANGE = re.compile(r"^([a-z]{3})(?:-([a-z]{3}))?\s+(\d{1,2}):(\d{2})-(\d{1,2}):(\d{2})$")
MAX_RANGES = 14

Hours = dict[int, list[tuple[int, int]]]


def _days(first: str, last: str | None) -> list[int]:
    if first not in DAYS or (last is not None and last not in DAYS):
        raise ValueError("days are mon, tue, wed, thu, fri, sat, sun")
    start = DAYS.index(first)
    end = DAYS.index(last) if last else start
    found = [start]
    while found[-1] != end:  # sun-thu wraps over the end of the week
        found.append((found[-1] + 1) % 7)
    return found


def parse(text: str) -> Hours:
    """{weekday: [(start, end) in minutes after midnight]}; ValueError for a wrong text. Empty text: no hours."""
    found: Hours = {}
    parts = [part.strip().lower() for part in text.split(",") if part.strip()]
    if len(parts) > MAX_RANGES:
        raise ValueError(f"at most {MAX_RANGES} ranges")
    for part in parts:
        matched = _RANGE.match(re.sub(r"\s+", " ", part))
        if not matched:
            raise ValueError("write working hours like mon-fri 09:00-17:00")
        first, last, h1, m1, h2, m2 = matched.groups()
        start, end = int(h1) * 60 + int(m1), int(h2) * 60 + int(m2)
        if int(m1) > 59 or int(m2) > 59 or not 0 <= start < end <= 24 * 60:
            raise ValueError(f"{part}: the end must come after the start, within one day")
        for day in _days(first, last):
            found.setdefault(day, []).append((start, end))
    for ranges in found.values():
        ranges.sort()
        for (_, end), (start, _) in zip(ranges, ranges[1:], strict=False):
            if start < end:
                raise ValueError("ranges of one day overlap")
    return found


def within(hours: Hours, start: float, minutes: int, zone: ZoneInfo) -> bool:
    """Whether [start, start + minutes) lies inside one working range of its day, in `zone`."""
    local = datetime.fromtimestamp(start, zone)
    end = datetime.fromtimestamp(start + minutes * 60, zone)
    if end.date() != local.date() and not (end.hour == 0 and end.minute == 0):
        return False
    first = local.hour * 60 + local.minute
    last = first + minutes
    return any(a <= first and last <= b for a, b in hours.get(local.weekday(), []))


def end_of_day(at: float, zone: ZoneInfo) -> float:
    """The last second of the day `at` falls on, in `zone` (23:59:59 there), as a Unix time. A day of a daylight
    saving change is as long as it really is."""
    local = datetime.fromtimestamp(at, zone)
    following = datetime.combine(local.date() + timedelta(days=1), time(0), zone)
    return following.astimezone(UTC).timestamp() - 1


def day_start(day: date, zone: ZoneInfo) -> float:
    return datetime.combine(day, time(0), zone).astimezone(UTC).timestamp()


def slots(hours: Hours, day: date, minutes: int, step: int, zone: ZoneInfo) -> list[float]:
    """The start times on `day` (in `zone`) on a `step`-minute grid where a `minutes` long meeting fits in a working
    range."""
    found: list[float] = []
    for start, end in hours.get(day.weekday(), []):
        first = -(-start // step) * step
        for minute in range(first, end - minutes + 1, step):
            local = datetime.combine(day, time(0), zone) + timedelta(minutes=minute)
            moment = local.astimezone(UTC).timestamp()
            if within(hours, moment, minutes, zone):  # a daylight saving change can remove a time
                found.append(moment)
    return found
