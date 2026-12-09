"""The production instance of a Workspace, made by the panel itself once the last approval layer has approved the order.

Before this, the first order made the Workspace's project and its production branch, and staff made the instance by
hand; the order stayed "approved" until they did (install.start_install). With ORDERS_CREATE_INSTANCE on (the default)
the panel makes it:

    approved  ->  start(): the checks a person's creation passes (the project's and the plan's production limits, the
                  link deadline, the server's instance limit, memory), then the same plan a person's creation makes
                  (planning.build: the Product's Odoo version and edition, the project's defaults, the usual server
                  rules), started like any planned creation
              ->  advance() (the selling timer): when the instance exists and its creation job has finished,
                  install.start_install installs the sold modules (a backup first), and the order becomes installed

A check that refuses (capacity, a limit) does not fail the order: it becomes "waiting_capacity", with the plain reason,
the time it has waited and how many times it was tried. The selling timer tries again every ORDERS_CAPACITY_RETRY_MINUTES,
and staff can press Retry on the order (web/v1/orders.py). Nothing here fails silently: every refusal is in the audit log
and on the order. With ORDERS_CREATE_INSTANCE off, nothing here runs and the order behaves as it did.

The functions that touch Docker are the planner's (instances/planning.py) and the tests replace them.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Mapping
from typing import Any

from sudoo import link_deadline, projects
from sudoo.config import settings
from sudoo.core import audit, jobs
from sudoo.instances import capacity, planning, stages, store
from sudoo.limits import quotas

from . import placement

log = logging.getLogger(__name__)
WAITING = "waiting_capacity"
BY = "system"


def enabled() -> bool:
    return bool(settings.orders_create_instance)


def _target(order: Mapping[str, Any]) -> tuple[dict[str, Any] | None, str]:
    """(the order's Workspace project, its branch) when the order is one this module makes an instance for."""
    if order.get("kind", "new") != "new":
        return None, ""
    project = projects.get(str(order.get("project") or ""))
    if project is None or not projects.is_workspace(project):
        return None, ""
    return project, str(order.get("branch") or "")


def refusal(project: Mapping[str, Any], branch: str) -> str | None:
    """Why the instance cannot be made now, in a sentence for people, or None."""
    if link_deadline.restricted():
        return "The panel is not linked to a Sudoo.sh account and the days to link it have passed."
    own = projects.branch_stage(project, branch)
    if own != stages.PRODUCTION:
        return f"The branch {branch} is a {own} branch, not production."
    # the branch is already the project's production branch: the limits count it once, the instance is not "one more"
    other = stages.production_refusal()
    if other:
        return other
    if settings.max_instances and len(store.names()) + len(jobs.being_created()) >= settings.max_instances:
        return f"The server has its maximum of {settings.max_instances} instances."
    from sudoo.core import slots

    try:
        return capacity.refusal(stage=stages.PRODUCTION, user=None, own_voice=False)
    except slots.Unavailable as exc:  # the running record could not be read: waiting, said so
        return str(exc)


def instance_of(order: Mapping[str, Any]) -> str | None:
    members = projects.by_branch(str(order.get("project") or "")).get(str(order.get("branch") or ""), [])
    return next((name for name in members if store.exists(name)), None) or (members[0] if members else None)


def _record(order_id: str, **values: Any) -> None:
    from . import orders

    def apply(order: dict[str, Any]) -> dict[str, Any]:
        order["provision"] = {**(order.get("provision") or {}), **values}
        return order

    orders._change(order_id, apply)  # noqa: SLF001 - the order's own record, not a decision: its version stays


def _wait(order_id: str, why: str, by: str) -> None:
    from . import orders

    now = time.time()
    before = (orders.get(order_id) or {}).get("provision") or {}
    _record(order_id, reason=why, since=before.get("since") or now, tries=int(before.get("tries") or 0) + 1, last=now)
    orders.mark(order_id, WAITING)
    audit.record(by, None, "order waits for capacity", detail=f"{order_id}: {why}"[:300], ok=False)


def start(order_id: str, by: str = BY) -> str | None:
    """Make the order's production instance now. Returns the instance's name when it was started (or exists), None when
    the order waits (status "waiting_capacity") or is not one this module serves. Safe to call twice."""
    from . import orders

    order = orders.get(order_id)
    if order is None or not enabled() or order.get("status") not in ("approved", WAITING):
        return None
    project, branch = _target(order)
    if project is None or not branch:
        return None
    with quotas.LOCK, projects.LOCK:
        order = orders.get(order_id) or order
        if order.get("status") not in ("approved", WAITING):
            return None
        known = instance_of(order)
        planned = str((order.get("provision") or {}).get("instance") or "")
        if not known and planned and (store.exists(planned) or jobs.creating(planned)):
            known = planned  # being made right now: a second call plans nothing (a failed creation is made again)
        if known:  # made already (a second press, or a person made it by hand)
            if order.get("status") == WAITING:
                orders.mark(order_id, "approved")
            return known
        current = projects.get(str(project["id"]))
        if current is None:
            return None
        why = refusal(current, branch)
        if not why:  # a locked or closed branch gets no new instance from an order either (install.held_reason)
            from .install import held_reason

            why = held_reason(current["id"], branch)
        chosen_server = ""
        if not why:  # the server the approver chose (sales/placement.py), else the usual rules pick
            chosen_server, why = placement.at_creation(order)
        if why:
            _wait(order_id, why, by)
            return None
        plan = planning.build(
            repo="",  # a Workspace's code is its Product's: plain Odoo plus the Product (branches/products)
            branch=branch,
            version=str(current["odoo_version"]),
            edition=str(current["edition"]),
            stage=stages.PRODUCTION,
            user=by,
            switches=dict(stages.defaults(stages.PRODUCTION)),
            demo=False,
            install_modules=False,  # the sold modules are installed by install.start_install, after a backup
            project=str(current["id"]),
        )
        from sudoo.premium import servers

        servers.start_planned(plan, by, chosen_server or str(current.get("default_server") or ""))
        _record(order_id, instance=plan["name"], started=time.time(), reason="", tries=0, since=None)
        if order.get("status") == WAITING:
            orders.mark(order_id, "approved")
    audit.record(
        by, None, "instance created for an order", plan["name"], detail=f"{order_id}: {current['id']} {branch}"
    )
    return str(plan["name"])


def _lost(order_id: str, name: str) -> bool:
    """The creation the order started is gone: the instance does not exist and no creation job is queued or running
    (the job failed or the panel restarted). Make it again; after ORDERS_CREATE_FAILURES_MAX such losses the order is
    marked as needing a person, with the reason and an audit record, and the timer stops trying. True when it acted."""
    if store.exists(name) or jobs.creating(name) or jobs.unfinished(name):
        return False
    from . import orders

    order = orders.get(order_id) or {}
    failures = int((order.get("provision") or {}).get("failures") or 0) + 1
    limit = max(1, int(settings.orders_create_failures_max))
    if failures >= limit:
        why = f"The instance {name} was not made: its creation failed {failures} times. Look at the instance's log."
        _record(order_id, failures=failures, attention=True, reason=why, last=time.time())
        audit.record(BY, None, "order needs attention", detail=f"{order_id}: {why}"[:300], ok=False)
        return True
    _record(order_id, failures=failures, instance="", last=time.time())
    audit.record(BY, None, "order creation failed, made again", detail=f"{order_id}: {name}, try {failures}", ok=False)
    start(order_id)
    return True


def advance() -> list[str]:
    """One round of the selling timer: an order whose instance is ready is installed; an order that waits is tried
    again when ORDERS_CAPACITY_RETRY_MINUTES have passed since its last try. Returns the orders touched."""
    from . import install, orders

    if not enabled():
        return []
    touched: list[str] = []
    for order in orders.all_orders():
        status, order_id = order.get("status"), str(order["id"])
        if status not in ("approved", WAITING):
            continue
        project, branch = _target(order)
        if project is None or not branch:
            continue
        kept = order.get("provision") or {}
        if kept.get("attention"):  # needs a person: staff press Try again now (retry) when it is fixed
            continue
        if status == WAITING:
            wait = int(settings.orders_capacity_retry_minutes) * 60
            if time.time() - float(kept.get("last") or 0) < wait:
                continue
            if start(order_id) is None:
                touched.append(order_id)
                continue
        name = instance_of(order)
        if name is None:
            if kept.get("instance"):  # started, not listed yet
                if _lost(order_id, str(kept["instance"])):
                    touched.append(order_id)
                continue
            start(order_id)
            touched.append(order_id)
            continue
        if kept.get("instance") == name and not store.exists(name) and _lost(order_id, name):
            touched.append(order_id)
            continue
        if not settings.orders_install_on_approval or jobs.unfinished(name):
            continue
        try:
            install.start_install(order_id, BY)
            touched.append(order_id)
        except orders.OrderError as error:  # busy or claimed by someone else: the next round
            log.info("order %s not installed yet: %s", order_id, error)
    return touched


def retry(order_id: str, by: str, server: str = "", override: bool = False) -> str | None:
    """Staff press Retry on a waiting order: try now, whatever the interval. Returns the instance's name or None (the
    order still waits; its reason is on the order). `server`: another server for it (sales/placement.py rechoose:
    the same checks as the first choice); raises placement.PlacementError when it cannot be kept."""
    from . import orders

    order = orders.get(order_id)
    attention = bool((order or {}).get("provision", {}).get("attention"))
    if order is None or (order.get("status") != WAITING and not attention):
        raise orders.OrderError("Only an order that waits for capacity or needs attention can be tried again.", 409)
    if server:
        chosen = placement.rechoose(order, by, server, override)

        def apply(current: dict[str, Any]) -> dict[str, Any]:
            current["placement"] = chosen
            return current

        orders._change(order_id, apply)  # noqa: SLF001 - the order's own record
        placement.audit_override(order_id, chosen)
    audit.record(by, None, "order retried", detail=order_id + (f" on {server}" if server else ""))
    _record(order_id, attention=False, failures=0, reason="")
    return start(order_id, by)
