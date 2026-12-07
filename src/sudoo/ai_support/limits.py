"""Limits on starting AI support tickets, counted from the stored tickets (so they hold across the panel's processes
and survive a restart) over a sliding hour and day.

A refusal is a `Refusal` with a code (token_hour, token_day, company_hour, company_day, group_hour, group_day,
person_hour, person_day, concurrent), the limit, the used count and when the oldest counted ticket leaves the window.
Concurrent counts the tickets that are queued or running of the same kind (token, company, group). A refused ticket
is not created and does not count. A cancelled ticket still counts in the windows, so cancelling and asking again
does not get around a limit.

The monthly cap is not a refusal: a ticket over it is created and waits (`monthly_state`).
"""

from __future__ import annotations

import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sudoo.config import settings

HOUR = 3600
DAY = 86400
ACTIVE = ("queued", "running")


@dataclass(frozen=True, slots=True)
class Refusal:
    code: str
    limit: int
    used: int
    retry_after: int
    message: str


def _who(kind: str, ticket: Mapping[str, Any]) -> Any:
    if kind == "token":
        return ticket.get("token_id")
    if kind == "group":
        return ticket.get("external_group")
    if kind == "person":
        return ticket.get("owner") if ticket.get("source") == "web" else None
    return True  # company: every ticket


def _limits() -> list[tuple[str, str, int, int | None]]:
    """(kind, window name, limit, window seconds); concurrent has no window."""
    s = settings
    return [
        ("token", "hour", s.ai_support_token_per_hour, HOUR),
        ("token", "day", s.ai_support_token_per_day, DAY),
        ("company", "hour", s.ai_support_company_per_hour, HOUR),
        ("company", "day", s.ai_support_company_per_day, DAY),
        ("group", "hour", s.ai_support_group_per_hour, HOUR),
        ("group", "day", s.ai_support_group_per_day, DAY),
        ("person", "hour", s.ai_support_person_per_hour, HOUR),
        ("person", "day", s.ai_support_person_per_day, DAY),
        ("token", "running", s.ai_support_token_running, None),
        ("company", "running", s.ai_support_company_running, None),
        ("group", "running", s.ai_support_group_running, None),
    ]


def check(new: Mapping[str, Any], tickets: Iterable[Mapping[str, Any]], now: float | None = None) -> Refusal | None:
    """The first limit that `new` (a ticket about to be created) would pass, or None. Per-token limits apply to API
    tokens, per-group limits to tickets with an external group, per-person limits to tickets asked in the web app."""
    now = time.time() if now is None else now
    found = list(tickets)
    for kind, window, limit, seconds in _limits():
        who = _who(kind, new)
        if not limit or who is None:
            continue
        same = [t for t in found if _who(kind, t) == who]
        if seconds is None:  # concurrent
            active = [t for t in same if t.get("status") in ACTIVE]
            if len(active) >= limit:
                return Refusal("concurrent", limit, len(active), 30, _sentence(kind, "running at once", limit))
            continue
        inside = sorted(float(t.get("created_at", 0)) for t in same if now - float(t.get("created_at", 0)) < seconds)
        if len(inside) >= limit:
            wait = int(inside[len(inside) - limit] + seconds - now) + 1
            return Refusal(
                f"{kind}_{window}", limit, len(inside), max(1, wait), _sentence(kind, f"per {window}", limit)
            )
    return None


def _sentence(kind: str, what: str, limit: int) -> str:
    whose = {"token": "This API token", "company": "This panel", "group": "This group", "person": "You"}[kind]
    return f"{whose} may ask AI support for {limit} tickets {what}. Try again later."


def month_start(now: float | None = None) -> float:
    moment = datetime.fromtimestamp(time.time() if now is None else now, UTC)
    return datetime(moment.year, moment.month, 1, tzinfo=UTC).timestamp()


def month_spent(tickets: Iterable[Mapping[str, Any]], now: float | None = None) -> int:
    """Tokens (input and output) used by the tickets created this calendar month (UTC)."""
    start = month_start(now)
    return sum(
        int((t.get("usage") or {}).get("input_tokens", 0)) + int((t.get("usage") or {}).get("output_tokens", 0))
        for t in tickets
        if float(t.get("created_at", 0)) >= start
    )


def monthly_state(tickets: Iterable[Mapping[str, Any]], now: float | None = None) -> dict[str, Any]:
    """{"cap": tokens or None, "spent": tokens, "waits": bool, "why": "" | "cap_not_set" | "cap_reached"}. A cap of 0
    is "not set": new tickets wait until an administrator sets one."""
    cap = settings.ai_support_monthly_tokens
    spent = month_spent(tickets, now)
    if not cap:
        return {"cap": None, "spent": spent, "waits": True, "why": "cap_not_set"}
    return {"cap": cap, "spent": spent, "waits": spent >= cap, "why": "cap_reached" if spent >= cap else ""}
