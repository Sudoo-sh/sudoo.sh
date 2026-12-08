"""Orders and their approval chain (sales/orders.py): finance layers first, then technical layers; nothing is
installed before the last layer approved.

    GET  /api/v1/orders[?status=]           the orders the caller may see, each cut to what they may read (orders.py:
                                            every field with orders.manage; a layer member sees their own layers'
                                            orders, finance or technical part only)
    POST /api/v1/orders                     {"customer", "customer_name", "solution", "product", "version"?,
                                            "modules", "project", "branch", "finance": {"amount", "currency",
                                            "term", "updates", "payment", "reference", "options"?,
                                            "trial_days"?}} (orders.manage; the store's orders.write token) ->
                                            201. "modules" left out or empty: the Product's. payment "trial": a
                                            free trial, straight to the technical layers. {"kind": "renew" |
                                            "reactivate", "subscription", "finance"} and {"kind": "update",
                                            "subscription", "version", "finance"} for a subscription. Every answer
                                            has "panel_subscription" (and "subscription"): the panel's
                                            subscription id once there is one, else null
    GET  /api/v1/orders/<id>                one order (404 when the caller may not see it)
    POST /api/v1/orders/<id>/approve        {"version"}: approve at the layer it waits for (its members)
    POST /api/v1/orders/<id>/return         {"reason", "version"}: back to whoever entered it
    POST /api/v1/orders/<id>/resubmit       {"note"}: a returned order to the first layer again (orders.manage)
    POST /api/v1/orders/<id>/cancel         {"reason"} (orders.manage)
    POST /api/v1/orders/<id>/install        install an approved order now, or again after a failure (orders.manage)
                                            -> 202 with the job

An answer that names an older `version` than the order's is refused with 409: two people answering at once decide
once. Changes need selling to be on (the hub lease, sales/gate.py). Everything is audit-logged.
"""

from __future__ import annotations

import contextlib
import time
from collections.abc import Mapping
from typing import Any

from flask import Blueprint, Response, abort, g, request

from sudoo.config import settings
from sudoo.projects import access
from sudoo.sales import install, notify, orders, placement, provision, timeline

from .. import validation as check
from ..security import log, refuse_unless
from .responses import PREFIX, iso, ok
from .sales import refuse_while_read_only

blueprint = Blueprint("orders", __name__)


def resource(shown: dict[str, Any]) -> dict[str, Any]:
    chain = orders.team.layers()
    layer = shown.get("layer")
    waiting = chain[layer] if isinstance(layer, int) and 0 <= layer < len(chain) else None
    found = orders.get(str(shown["id"])) or {}
    mine = orders.waiting_for(g.user, found) is not None
    return {
        **{
            key: value
            for key, value in shown.items()
            if key not in ("created_at", "approved_at", "installed_at", "completed_at")
        },
        "created_at": iso(shown.get("created_at")),
        "approved_at": iso(shown.get("approved_at")),
        "installed_at": iso(shown.get("installed_at")),
        "completed_at": iso(shown.get("completed_at")),
        "steps": [{**step, "at": iso(step.get("at"))} for step in shown.get("steps") or []],
        **(
            {
                "timeline": timeline.shown(found),
                "poll_seconds": (
                    int(settings.orders_poll_seconds)
                    if shown.get("status") in ("pending", "approved", "waiting_capacity", "installing")
                    else None
                ),
            }
            if "all" in orders._kinds_seen(g.user, found)
            or "technical" in orders._kinds_seen(g.user, found)  # noqa: SLF001
            else {}
        ),
        **(
            {
                "provision": {
                    **shown["provision"],
                    **{
                        k: iso(shown["provision"][k]) for k in ("since", "last", "started") if shown["provision"].get(k)
                    },
                }
            }
            if shown.get("provision")
            else {}
        ),
        "waiting_for": {"id": waiting["id"], "name": waiting["name"], "kind": waiting["kind"]} if waiting else None,
        "can_decide": mine,
        "placement": _placement_shown(found),
        "panel_subscription": orders.panel_subscription(found or shown),
        "trial_ends_at": iso(shown.get("trial_ends_at")) if shown.get("trial_ends_at") else None,
        "links": {"self": f"{PREFIX}/orders/{shown['id']}"},
    }


def _placement_shown(order: Mapping[str, Any]) -> dict[str, Any] | None:
    """Where the instance goes, for the people who see the technical part (the figures at the choice, and whether a
    warning was placed anyway); None for the others and before a choice."""
    kinds = orders._kinds_seen(g.user, order)  # noqa: SLF001
    chosen = order.get("placement")
    if not chosen or not kinds & {"all", "technical"}:
        return None
    return {**chosen, "at": iso(chosen.get("at"))}


def _visible(order_id: str) -> dict[str, Any]:
    found = orders.get(order_id)
    shown = orders.view(g.user, found) if found is not None else None
    if shown is None:
        abort(404, "There is no such order.")
    return shown


def _manages() -> bool:
    return "orders.manage" in access.role_permissions(g.user)


@blueprint.get("/orders")
def list_orders() -> Response:
    status = request.args.get("status") or None
    if status is not None:
        check.one_of(status, orders.STATUSES, "Unknown status.")
    found = orders.visible(g.user, status)
    return ok(
        [resource(shown) for shown in found],
        meta={"manage": _manages(), "count": len(found), "refresh_seconds": int(settings.orders_queue_refresh_seconds)},
    )


@blueprint.post("/orders")
def create() -> Response:
    if not _manages() and "orders.create" not in access.role_permissions(g.user):
        refuse_unless("orders.manage", "enter an order")
    refuse_while_read_only()
    key = request.headers.get("Idempotency-Key", "").strip() or None
    try:
        fields = orders.check_new(check.body(), g.user["name"], str(g.user.get("token_id") or ""))
        if not _manages():  # the store's token (orders.write): its orders are reported back to it (store_report.py)
            fields["store"] = True
        made, new = orders.create_once(fields, g.user["name"], "api" if str(g.user["name"]).startswith("api:") else
                                       "panel", key, str(g.user.get("token_id") or ""),
                                       staff=_manages() and not g.user.get("token_id"))  # fmt: skip
    except orders.OrderError as error:
        abort(error.status, str(error))
    if new:
        notify.order_waiting(made)
    shown = orders.view(g.user, made)
    if shown is None:  # the store's token (orders.write) reads nothing back but what it needs to match its order
        data: dict[str, Any] = {"id": made["id"], "status": made["status"], "kind": made.get("kind", "new"),
                                "idempotency_key": made.get("idempotency_key"),
                                "panel_project": made.get("project"),
                                "subscription": orders.panel_subscription(made),
                                "panel_subscription": orders.panel_subscription(made),
                                "trial_ends_at": iso(made.get("trial_ends_at")) if made.get("trial_ends_at") else None,
                                "links": {"self": f"{PREFIX}/orders/{made['id']}"}}  # fmt: skip
    else:
        data = resource(shown)
    return ok(data, status=201 if new else 200)


@blueprint.get("/orders/by-key")
def order_by_key() -> Response:
    """Staff only: the order made with an Idempotency-Key, for an order no token owns (entered by staff, or made before
    owners were recorded). A token never reaches this."""
    if not _manages() or g.user.get("token_id"):
        refuse_unless("orders.manage", "look an order up by its Idempotency-Key")
        abort(403, "Only staff look an order up by its Idempotency-Key.")
    key = request.args.get("key", "").strip()
    if not key or not orders.IDEMPOTENCY_RE.match(key):
        abort(400, "key: the Idempotency-Key, 1 to 100 letters, digits, dots, colons, hyphens or underscores.")
    found = orders.by_idempotency_key(key)
    shown = orders.view(g.user, found) if found is not None else None
    if shown is None:
        abort(404, "No order has this Idempotency-Key.")
    return ok(resource(shown))


@blueprint.get("/orders/<order_id>")
def get_order(order_id: str) -> Response:
    return ok(resource(_visible(order_id)))


def _version(data: dict[str, Any]) -> int | None:
    value = data.get("version")
    if value is None:
        return None
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        abort(400, "version is the order's version number.")
    return value


def _decide(order_id: str, action: str) -> Response:
    _visible(order_id)
    refuse_while_read_only()
    data = check.body()
    reason = check.text(data, "reason", max_length=500)
    try:
        changed = orders.decide(
            order_id,
            g.user,
            action,
            reason,
            _version(data),
            server=check.text(data, "server", max_length=100) if action == "approve" else "",
            override=check.flag(data, "override"),
        )
    except orders.OrderError as error:
        abort(error.status, str(error))
    if changed["status"] == "pending":
        notify.order_waiting(changed)
    elif changed["status"] == "returned":
        notify.order_returned(changed)
        notify.order_customer_returned(changed)
    elif changed["status"] == "approved" and changed.get("kind", "new") in ("renew", "reactivate"):
        _apply_follow_up(changed)
        changed = orders.get(order_id) or changed
    elif changed["status"] == "approved" and settings.orders_install_on_approval:
        with contextlib.suppress(orders.OrderError):  # busy: an administrator starts it from the order
            install.start_install(order_id, g.user["name"])
        changed = orders.get(order_id) or changed
    return ok(resource(orders.view(g.user, changed) or {"id": order_id}))


def _apply_follow_up(order: dict[str, Any]) -> None:
    """The last layer approved a renewal or a reactivation: apply it to its subscription now."""
    from sudoo.sales import subscriptions

    reason = f"Order {order['id']} approved"
    try:
        if order["kind"] == "renew":
            subscriptions.renew(str(order["renews"]), g.user["name"], reason, order["finance"]["term"], order["id"])
            orders.mark(order["id"], "completed", completed_at=time.time())
        else:
            orders.mark(order["id"], "installing")
            install.start_reactivate(str(order["renews"]), g.user["name"], reason, order["id"])
    except subscriptions.SubscriptionError as error:
        orders.mark(order["id"], "install_failed", install={"error": str(error)[:300]})
        log("order not applied", ok=False, detail=f"{order['id']}: {error}"[:300])


@blueprint.post("/orders/<order_id>/approve")
def approve(order_id: str) -> Response:
    return _decide(order_id, "approve")


@blueprint.post("/orders/<order_id>/return")
def give_back(order_id: str) -> Response:
    return _decide(order_id, "return")


def _managed(order_id: str) -> None:
    if not _manages():
        refuse_unless("orders.manage", "change an order")
    _visible(order_id)
    refuse_while_read_only()


@blueprint.post("/orders/<order_id>/resubmit")
def resubmit(order_id: str) -> Response:
    _managed(order_id)
    try:
        changed = orders.resubmit(order_id, g.user["name"], check.text(check.body(), "note", max_length=500))
    except orders.OrderError as error:
        abort(error.status, str(error))
    notify.order_waiting(changed)
    return ok(resource(orders.view(g.user, changed) or {}))


@blueprint.post("/orders/<order_id>/cancel")
def cancel(order_id: str) -> Response:
    _managed(order_id)
    try:
        changed = orders.cancel(order_id, g.user["name"], check.text(check.body(), "reason", max_length=500))
    except orders.OrderError as error:
        abort(error.status, str(error))
    notify.order_declined(changed)
    return ok(resource(orders.view(g.user, changed) or {}))


@blueprint.post("/orders/<order_id>/install")
def start_install(order_id: str) -> Response:
    _managed(order_id)
    from .resources import job_resource

    try:
        job = install.start_install(order_id, g.user["name"])
    except orders.OrderError as error:
        abort(error.status, str(error))
    if job is None:
        kept = orders.get(order_id) or {}
        if kept.get("status") == provision.WAITING:
            abort(409, f"The order waits for capacity: {(kept.get('provision') or {}).get('reason') or 'no room yet'}")
        if kept.get("provision", {}).get("instance"):
            abort(409, "The instance is being made. The panel installs the order when it is ready.")
        abort(409, "The order's branch has no instance yet. Create it, then install again.")
    return ok(job_resource(job), status=202)


@blueprint.get("/placement/servers")
def placement_servers() -> Response:
    """The servers a pin may name: id, name and region of each, the main one first (premium/servers.py choices)."""
    from sudoo.premium import servers

    return ok(
        [{"id": s["id"], "name": s.get("name") or s["id"], "region": s.get("region") or ""} for s in servers.choices()]
    )


@blueprint.get("/orders/<order_id>/placement")
def order_placement(order_id: str) -> Response:
    """Where the order's instance may go: the servers with their use now and after this instance, the warning,
    the suggested one, and whether the caller may choose (sales/placement.py). Staff who see the technical part."""
    found = orders.get(str(_visible(order_id)["id"])) or {}
    if not orders._kinds_seen(g.user, found) & {"all", "technical"}:  # noqa: SLF001
        abort(403, "Only people who see the technical part of an order see where it goes.")
    return ok(placement.options(found, g.user))


@blueprint.post("/orders/<order_id>/retry")
def retry_waiting(order_id: str) -> Response:
    """Try again now an order that waits for capacity (sales/provision.py); the order says why when it still waits."""
    _managed(order_id)
    data = request.get_json(silent=True) if request.data else {}
    data = data if isinstance(data, dict) else {}
    try:
        name = provision.retry(
            order_id,
            g.user["name"],
            server=check.text(data, "server", max_length=100),
            override=check.flag(data, "override"),
        )
    except orders.OrderError as error:
        abort(error.status, str(error))
    except placement.PlacementError as error:
        abort(error.status, str(error))
    return ok(
        resource(orders.view(g.user, orders.get(order_id) or {}) or {"id": order_id}), status=202 if name else 200
    )
