"""Orders and their approval chain (sales/orders.py): finance layers first, then technical layers; nothing is
installed before the last layer approved.

    GET  /api/v1/orders[?status=]           the orders the caller may see, each cut to what they may read (orders.py:
                                            every field with orders.manage; a layer member sees their own layers'
                                            orders, finance or technical part only)
    POST /api/v1/orders                     {"customer", "customer_name", "solution", "product", "modules",
                                            "project", "branch", "finance": {"amount", "currency", "term",
                                            "updates", "payment", "reference"}} (orders.manage) -> 201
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
from typing import Any

from flask import Blueprint, Response, abort, g, request

from sudoo.config import settings
from sudoo.projects import access
from sudoo.sales import install, notify, orders

from .. import validation as check
from ..security import refuse_unless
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
        **{key: value for key, value in shown.items() if key not in ("created_at", "approved_at", "installed_at")},
        "created_at": iso(shown.get("created_at")),
        "approved_at": iso(shown.get("approved_at")),
        "installed_at": iso(shown.get("installed_at")),
        "steps": [{**step, "at": iso(step.get("at"))} for step in shown.get("steps") or []],
        "waiting_for": {"id": waiting["id"], "name": waiting["name"], "kind": waiting["kind"]} if waiting else None,
        "can_decide": mine,
        "links": {"self": f"{PREFIX}/orders/{shown['id']}"},
    }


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
    return ok([resource(shown) for shown in found], meta={"manage": _manages(), "count": len(found)})


@blueprint.post("/orders")
def create() -> Response:
    if not _manages():
        refuse_unless("orders.manage", "enter an order")
    refuse_while_read_only()
    try:
        fields = orders.check_new(check.body())
    except orders.OrderError as error:
        abort(error.status, str(error))
    source = "api" if str(g.user["name"]).startswith("api:") else "panel"
    made = orders.create(fields, g.user["name"], source)
    notify.order_waiting(made)
    shown = orders.view(g.user, made) or {}
    return ok(resource(shown), status=201)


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
        changed = orders.decide(order_id, g.user, action, reason, _version(data))
    except orders.OrderError as error:
        abort(error.status, str(error))
    if changed["status"] == "pending":
        notify.order_waiting(changed)
    elif changed["status"] == "returned":
        notify.order_returned(changed)
    elif changed["status"] == "approved" and settings.orders_install_on_approval:
        with contextlib.suppress(orders.OrderError):  # busy: an administrator starts it from the order
            install.start_install(order_id, g.user["name"])
        changed = orders.get(order_id) or changed
    return ok(resource(orders.view(g.user, changed) or {"id": order_id}))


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
        abort(409, "The order's branch has no instance yet. Create it, then install again.")
    return ok(job_resource(job), status=202)
