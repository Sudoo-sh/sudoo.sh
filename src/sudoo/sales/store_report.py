"""Telling the hub's store how an order it pushed is coming along (docs/PANEL_API.md, "Selling", the store).

The store pushes paid orders and free trials with its orders.write token (web/v1/orders.py); the order keeps the
store's order id as its Idempotency-Key and `store: true`. As the panel prepares it, the panel reports to the hub,
signed with its installation identity (hub/client.py):

    POST /api/v1/store/panel/orders/<store order id>/progress
        {"status": "provisioning" | "ready" | "failed", "step": "database" | "apps" | "settings" | "ready",
         "apps_installed", "installed_version"?, "last_backup_at"?, "panel_subscription"}

`panel_subscription` is in every report: the panel's subscription id once it exists (orders.panel_subscription), else
null, so the store can push renewals and paid updates against it. A report the hub could not take is kept on the
order (`store_report`: what was sent, `sent`, `attempts`, `error`) and sent again by the selling timer
(sales/__init__.py) up to ORDERS_REPORT_ATTEMPTS_MAX times; a newer report replaces an unsent older one. A refusal from the hub
(the order is no longer being prepared there) is not sent again.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from sudoo.config import settings
from sudoo.storage import storage

from . import timeline

log = logging.getLogger(__name__)
STEPS = {
    "pending": ("provisioning", "database"),
    "approved": ("provisioning", "apps"),
    "waiting_capacity": ("provisioning", "database"),  # the instance is not made yet: the panel waits for room
    "installing": ("provisioning", "apps"),
    "install_failed": ("provisioning", "apps"),  # an administrator installs it again: not over for the store
    "installed": ("ready", "ready"),
    "completed": ("ready", "ready"),
    "cancelled": ("failed", "apps"),
}


def is_store_order(order: Mapping[str, Any]) -> bool:
    return bool(order.get("store") and order.get("idempotency_key"))


def body(order: Mapping[str, Any]) -> dict[str, Any] | None:
    """The progress report of `order` now, or None when its status says nothing to the store (returned)."""
    from . import orders

    found = STEPS.get(str(order.get("status")))
    if found is None:
        return None
    status, step = found
    report: dict[str, Any] = {
        "schema": 2,
        "steps": timeline.for_hub(order),
        "status": status,
        "step": step,
        "apps_installed": len(order.get("modules") or []) if status == "ready" else 0,
        "panel_subscription": orders.panel_subscription(order),
    }
    if status == "ready" and order.get("product_version"):
        report["installed_version"] = str(order["product_version"])
    backup_at = (order.get("install") or {}).get("backup_at")
    if backup_at:
        report["last_backup_at"] = datetime.fromtimestamp(float(backup_at), UTC).isoformat().replace("+00:00", "Z")
    return report


def send(path: str, report: Mapping[str, Any]) -> None:
    """One signed call to the hub (the tests replace it). Raises client.HubUnavailable or client.HubRefused."""
    from sudoo.hub import client

    client.request("POST", path, dict(report))


def report(order_id: str) -> dict[str, Any] | None:
    """Report the order's progress to the store now (store orders only); what is kept of it on the order."""
    from . import orders

    order = orders.get(order_id)
    if order is None or not is_store_order(order):
        return None
    sent = body(order)
    if sent is None:
        return None
    before = order.get("store_report") or {}
    attempts = int(before.get("attempts") or 0) + 1 if before.get("body") == sent and not before.get("sent") else 1
    kept: dict[str, Any] = {"body": sent, "at": time.time(), "attempts": attempts, "sent": False, "error": ""}
    from sudoo.hub import client

    try:
        send(f"/api/v1/store/panel/orders/{order['idempotency_key']}/progress", sent)
        kept["sent"] = True
    except client.HubRefused as error:
        kept |= {"error": str(error)[:300], "final": True}
    except Exception as error:  # noqa: BLE001 - not reached: sent again by the timer
        kept["error"] = (str(error) or type(error).__name__)[:300]

    def keep(current: dict[str, Any] | None) -> dict[str, Any] | None:
        if current is None:
            return None
        return {**current, "store_report": kept}  # not a decision: the order's version stays

    storage().change(orders.COLLECTION, order_id, keep)
    if not kept["sent"]:
        log.info("store progress of order %s not sent: %s", order_id, kept["error"])
    return kept


def resend() -> list[str]:
    """Send again the reports the hub did not take (the selling timer)."""
    from . import orders

    again = []
    for order in orders.all_orders():
        kept = order.get("store_report") or {}
        if not is_store_order(order) or kept.get("sent") or kept.get("final"):
            continue
        current = body(order)
        if current is None or (
            kept
            and kept.get("body") == current
            and int(kept.get("attempts") or 0) >= int(settings.orders_report_attempts_max)
        ):
            continue
        if not kept and current["status"] == "provisioning" and current["step"] == "database":
            continue  # nothing to say yet: the order waits for its layers
        report(str(order["id"]))
        again.append(str(order["id"]))
    return again
