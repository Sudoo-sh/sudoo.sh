"""Plan and export readiness: before a trial or plan ends, what will stop, and the full export offered in one click.

The end is the plan's renewal or trial end the hub sends ("renews_at", a timestamp or an ISO date), else the end of
the entitlements the panel holds ("valid_until"). From PLAN_END_NOTICE_DAYS before it (14 by default; 0: only once
it has ended) the Plan page shows what stops when the panel goes back to the Free plan:

    features            each feature the plan has and the Free plan has not (custom domains, off-site copies, ...)
    production_branches the production branches above the Free plan's number
    servers             the joined servers above the Free plan's number
    teams               teams, when the plan has them

and offers the full export (projects/handoff.py full_export: every project's handoff pack, FULL_EXPORT).
Nothing is changed here: the panel only reads its plan.
"""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any

from sudoo.config import settings

DAY = 86400


def end_of(entitlements: dict[str, Any], valid_until: float | None) -> float | None:
    """When the plan ends: renews_at (number or ISO date) when the hub says it, else valid_until."""
    value = entitlements.get("renews_at")
    if isinstance(value, int | float) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
        except ValueError:
            pass
    return float(valid_until) if valid_until else None


def stops(entitlements: dict[str, Any], usage: dict[str, Any], free: dict[str, Any]) -> list[dict[str, Any]]:
    """What stops when the panel goes back to the Free plan."""
    found: list[dict[str, Any]] = []
    for feature, on in sorted((entitlements.get("features") or {}).items()):
        if on is True and not (free.get("features") or {}).get(feature):
            found.append({"kind": "feature", "feature": feature})
    if entitlements.get("teams") and not free.get("teams"):
        found.append({"kind": "feature", "feature": "teams"})
    free_production = int(free.get("max_production_branches") or 0)
    used = int(usage.get("production_branches") or 0)
    if used > free_production:
        found.append({"kind": "production_branches", "over": used - free_production, "allowed": free_production})
    free_servers = int(free.get("max_servers") or 1)
    servers = int(usage.get("servers") or 1)
    if servers > free_servers:
        found.append({"kind": "servers", "over": servers - free_servers, "allowed": free_servers})
    return found


def readiness(status: dict[str, Any], free: dict[str, Any], now: float | None = None) -> dict[str, Any]:
    now = time.time() if now is None else now
    ends = end_of(status.get("entitlements") or {}, status.get("valid_until"))
    days_left = None if ends is None else max(0, int((ends - now) // DAY))
    ended = ends is not None and ends <= now
    paid = status.get("plan") not in (None, "free")
    notice = (
        paid and ends is not None and (ended or (days_left is not None and days_left < settings.plan_end_notice_days))
    )
    return {
        "plan": status.get("plan"),
        "trial": bool((status.get("entitlements") or {}).get("trial_plan")),
        "ends_at": ends,
        "days_left": days_left,
        "ended": ended,
        "notice": bool(notice),
        "notice_days": settings.plan_end_notice_days,
        "stops": stops(status.get("entitlements") or {}, status.get("usage") or {}, free) if paid else [],
        "export": {"enabled": settings.full_export},
    }
