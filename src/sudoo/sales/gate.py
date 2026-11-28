"""Whether selling works now: it needs the hub's lease (entitlements.py).

    on          the panel is linked and its lease is valid (or the hub is briefly unreachable, the lease's own
                grace: source "grace")
    grace       the lease expired less than SALES_LEASE_GRACE_HOURS ago: everything still works, with a warning
    read_only   the lease expired longer ago: orders, bookings, subscriptions and their settings can be read, not
                changed; no reminder or end of a subscription runs
    off         the panel was never linked to the hub (or the marketplace is off): selling is off

Running instances keep running in every state: the gate never stops, pauses or uninstalls anything by itself. The
Suggestions board is not selling and does not depend on it.
"""

from __future__ import annotations

import time
from typing import Any

from sudoo.config import settings

STATES = ("on", "grace", "read_only", "off")


def state(now: float | None = None) -> dict[str, Any]:
    """{"state", "until"}: `until` is when the grace ends (grace only)."""
    from sudoo import entitlements

    current = entitlements.current()
    if not current.linked:
        return {"state": "off", "until": None}
    if current.source in ("hub", "grace"):
        return {"state": "on", "until": None}
    moment = time.time() if now is None else now
    expired = float(current.valid_until or 0)
    until = expired + int(settings.sales_lease_grace_hours) * 3600
    if current.source == "expired" and moment < until:
        return {"state": "grace", "until": until}
    return {"state": "read_only", "until": None}


def writable(now: float | None = None) -> bool:
    return state(now)["state"] in ("on", "grace")


def refusal(now: float | None = None) -> str | None:
    """Why a change is refused now, or None."""
    found = state(now)["state"]
    if found == "off":
        return "Selling needs this panel to be linked to Sudoo.sh (Settings, Plan). Running instances are not affected."
    if found == "read_only":
        return (
            "The panel has not heard from Sudoo.sh for too long, so orders, bookings and subscriptions are "
            "read-only until it does again. Running instances keep running."
        )
    return None
