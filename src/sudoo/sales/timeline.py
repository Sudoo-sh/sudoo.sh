"""The timed steps of an order the hub's store pushed, or any order (docs/PANEL_API.md, "Orders", `timeline`).

The steps are read from what the order record already holds, never invented:

    order_received        done at the order's creation
    payment_confirmed     a store order that was paid (the store pushes it only after payment); not for a trial
    approval_<layer>      one per layer of the chain: done (the approval's time), running (the layer it waits for),
                          failed (it sent the order back), else pending
    address_reserved      inferred: the Workspace's address is the instance's name, fixed when the instance is planned
    capacity_server       running while the order waits for capacity (since, tries, the reason), done once planned
    repository_ready      inferred: the Workspace runs the Product's code, linked when the instance is planned
    instance_created      running from the plan until the instance exists, failed when it needs a person
    build_install         running from the install's start (a backup, then the modules), done, or failed
    dns_https             inferred: done once the order is installed (the instance's address is up with it)
    access_link           inferred: done once the order is installed

"Inferred" steps have no start or end time (`observed` is false): the panel has no event for them. Steps the panel
does not take (starter data, the "ready" e-mail) are not listed; the ready e-mail joins with the order e-mails.

`running_for` (seconds) is computed when the steps are shown, and `stuck` is true for a step that has run longer than
ORDERS_STEP_STUCK_MINUTES. `detail` is for staff only: the customer-facing report to the hub sends the same steps,
and the hub keeps the detail from the buyer (hub: services/store/timeline.py)."""

from __future__ import annotations

import re
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from sudoo.config import settings

NAMES = {
    "order_received": "Order received",
    "payment_confirmed": "Payment confirmed",
    "address_reserved": "Address reserved",
    "capacity_server": "Capacity and server chosen",
    "repository_ready": "Code ready",
    "instance_created": "Instance and database created",
    "build_install": "First build and module install",
    "dns_https": "DNS and HTTPS",
    "access_link": "Access link ready",
    "ready_email": "Ready e-mail sent",
}


def _id(layer_id: str, taken: set[str]) -> str:
    base = ("approval_" + re.sub(r"[^a-z0-9_]", "_", layer_id.lower()))[:39]
    found, n = base, 2
    while found in taken:
        found, n = f"{base[: 38 - len(str(n))]}_{n}", n + 1
    taken.add(found)
    return found


def _step(
    step_id: str, name: str, state: str, started: float | None = None, ended: float | None = None, **more: Any
) -> dict[str, Any]:
    return {"id": step_id, "name": name, "state": state, "started_at": started, "ended_at": ended, "retries": 0,
            "detail": "", "observed": True, **more}  # fmt: skip


def build(order: Mapping[str, Any], now: float | None = None) -> list[dict[str, Any]]:
    """The order's steps as they are now (staff's full view)."""
    from . import team

    now = time.time() if now is None else now
    created = float(order.get("created_at") or 0) or None
    status = str(order.get("status") or "")
    provision = order.get("provision") or {}
    install = order.get("install") or {}
    steps: list[dict[str, Any]] = [_step("order_received", NAMES["order_received"], "done", created, created)]
    finance = order.get("finance") or {}
    if order.get("store") and finance.get("payment") != "trial":
        steps.append(_step("payment_confirmed", NAMES["payment_confirmed"], "done", created, created))
    # approvals: one step per layer of the chain
    history = list(order.get("steps") or [])
    chain = team.layers()
    taken: set[str] = set()
    current = order.get("layer") if status == "pending" else None
    previous = created
    for index, layer in enumerate(chain):
        sid = _id(str(layer["id"]), taken)
        name = f"Approval: {layer['name']}"
        decided = [s for s in history if s.get("layer") == layer["id"] and s.get("action") in ("approved", "returned")]
        if decided and decided[-1]["action"] == "approved":
            at = float(decided[-1].get("at") or 0) or None
            steps.append(_step(sid, name, "done", previous, at))
            previous = at or previous
        elif decided and status == "returned":
            steps.append(_step(sid, name, "failed", previous, float(decided[-1].get("at") or 0) or None,
                               detail=str(decided[-1].get("reason") or "")))  # fmt: skip
        elif current == index:
            steps.append(_step(sid, name, "running", previous, None))
        elif any(s.get("layer") == layer["id"] and s.get("action") == "skipped" for s in history):
            continue
        else:
            steps.append(_step(sid, name, "pending"))
    planned = bool(provision.get("instance")) or bool(order.get("instance"))
    started = float(provision.get("started") or 0) or None
    after_approval = status not in ("pending", "returned", "cancelled")
    steps.append(_step("address_reserved", NAMES["address_reserved"], "done" if planned else "pending", started, started,
                       observed=False))  # fmt: skip
    if status == "waiting_capacity":
        steps.append(_step("capacity_server", NAMES["capacity_server"], "running", float(provision.get("since") or 0) or None,
                           None, retries=int(provision.get("tries") or 0), detail=str(provision.get("reason") or "")))  # fmt: skip
    else:
        chosen = order.get("placement") or {}
        who = ""
        if chosen:
            who = f"Server {chosen.get('name') or chosen.get('server')}, chosen by {chosen.get('by')}"
            who += " (above the warning, placed anyway)" if chosen.get("overridden") else ""
        steps.append(_step("capacity_server", NAMES["capacity_server"], "done" if planned else "pending", started, started,
                           retries=int(provision.get("tries") or 0) if planned else 0, detail=who))  # fmt: skip
    steps.append(_step("repository_ready", NAMES["repository_ready"], "done" if planned else "pending", started, started,
                       observed=False))  # fmt: skip
    ready = status in ("installing", "installed", "completed", "install_failed") or bool(order.get("instance"))
    if provision.get("attention"):
        created_state = _step("instance_created", NAMES["instance_created"], "failed", started, None,
                              retries=int(provision.get("failures") or 0), detail=str(provision.get("reason") or ""))  # fmt: skip
    elif ready:
        created_state = _step("instance_created", NAMES["instance_created"], "done", started, float(install.get("started") or 0) or None,
                              retries=int(provision.get("failures") or 0))  # fmt: skip
    elif planned and after_approval:
        created_state = _step("instance_created", NAMES["instance_created"], "running", started, None,
                              retries=int(provision.get("failures") or 0))  # fmt: skip
    else:
        created_state = _step("instance_created", NAMES["instance_created"], "pending")
    steps.append(created_state)
    began = float(install.get("started") or 0) or None
    if status == "install_failed":
        build_step = _step("build_install", NAMES["build_install"], "failed", began, None,
                           retries=max(int(install.get("tries") or 1) - 1, 0), detail=str(install.get("error") or ""))  # fmt: skip
    elif status == "installing":
        build_step = _step("build_install", NAMES["build_install"], "running", began, None,
                           retries=max(int(install.get("tries") or 1) - 1, 0))  # fmt: skip
    elif status in ("installed", "completed"):
        build_step = _step("build_install", NAMES["build_install"], "done", began, float(order.get("installed_at") or 0) or None,
                           retries=max(int(install.get("tries") or 1) - 1, 0))  # fmt: skip
    else:
        build_step = _step("build_install", NAMES["build_install"], "pending")
    steps.append(build_step)
    done_at = float(order.get("installed_at") or 0) or None
    finished = "done" if status in ("installed", "completed") else "pending"
    steps.append(_step("dns_https", NAMES["dns_https"], finished, done_at, done_at, observed=False))
    steps.append(_step("access_link", NAMES["access_link"], finished, done_at, done_at, observed=False))
    if order.get("ready_email_at") or (settings.orders_email_ready and order.get("customer") and finished == "pending"):
        sent = float(order.get("ready_email_at") or 0) or None
        steps.append(_step("ready_email", NAMES["ready_email"], "done" if sent else "pending", sent, sent))
    limit = int(settings.orders_step_stuck_minutes) * 60
    for step in steps:
        step["running_for"] = None
        step["stuck"] = False
        if step["state"] == "running" and step["started_at"]:
            step["running_for"] = max(int(now - float(step["started_at"])), 0)
            step["stuck"] = step["running_for"] > limit
    return steps


def _instant(value: float | None) -> str | None:
    return datetime.fromtimestamp(value, UTC).isoformat().replace("+00:00", "Z") if value else None


def shown(order: Mapping[str, Any], now: float | None = None) -> list[dict[str, Any]]:
    """The steps for the order resource: times as RFC 3339."""
    return [
        {**step, "started_at": _instant(step["started_at"]), "ended_at": _instant(step["ended_at"])}
        for step in build(order, now)
    ]


def for_hub(order: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The steps in the hub's progress schema 2 (hub: StepIn): ids, state, times, retries, and the staff detail."""
    out = []
    for step in build(order):
        item: dict[str, Any] = {"id": step["id"], "state": step["state"], "retries": step["retries"]}
        for key in ("started_at", "ended_at"):
            if step[key]:
                item[key] = _instant(step[key])
        if step["detail"]:
            item["detail"] = str(step["detail"])[: int(settings.orders_step_detail_max_chars)]
        out.append(item)
    return out
