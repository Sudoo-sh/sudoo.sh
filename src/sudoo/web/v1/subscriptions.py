"""Subscriptions (sales/subscriptions.py): until when a customer may use what it bought, and its end.

    GET   /api/v1/subscriptions                 every subscription (subscriptions.manage)
    POST  /api/v1/subscriptions                 {"customer", "customer_name", "project", "branch", "instance",
                                                "solution", "modules", "term", "starts_on", "ends_on"}: enter one
                                                for a customer who bought before (subscriptions.manage) -> 201
    PATCH /api/v1/subscriptions/<id>            {"ends_on": "YYYY-MM-DD" | null}: a new last day (it ends at the end
                                                of that day in the panel's time zone; null: lifetime); reminders
                                                start again (subscriptions.manage)
    POST  /api/v1/subscriptions/<id>/cancel     stop following it; nothing is uninstalled (subscriptions.manage)
    GET   /api/v1/client/subscriptions          the client portal: the subscriptions of the client's projects, in
                                                full for the head of the customer company, a short notice for others

Changes need selling to be on (the hub lease, sales/gate.py). Everything is audit-logged.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from flask import Blueprint, Response, abort, g

from sudoo import accounts, roles
from sudoo.config import settings
from sudoo.sales import orders, subscriptions

from .. import validation as check
from ..security import require
from .responses import PREFIX, iso, ok
from .sales import refuse_while_read_only

blueprint = Blueprint("subscriptions", __name__)


def _days_left(found: dict[str, Any]) -> float | None:
    import time

    ends = found.get("ends_at")
    return None if not ends else round((float(ends) - time.time()) / 86400, 2)


def resource(found: dict[str, Any]) -> dict[str, Any]:
    end = dict(found.get("end") or {})
    return {
        **{key: value for key, value in found.items() if key not in ("starts_at", "ends_at", "created_at", "end")},
        "starts_at": iso(found.get("starts_at")),
        "ends_at": iso(found.get("ends_at")),
        "ends_on": _local_day(found.get("ends_at")),
        "days_left": _days_left(found),
        "created_at": iso(found.get("created_at")),
        "end": {**end, "claimed_at": iso(end.get("claimed_at")), "finished_at": iso(end.get("finished_at"))},
        "links": {"self": f"{PREFIX}/subscriptions/{found['id']}"},
    }


def _local_day(at: Any) -> str | None:
    from datetime import datetime

    return datetime.fromtimestamp(float(at), settings.zone).date().isoformat() if at else None


@blueprint.get("/subscriptions")
@require("subscriptions.manage")
def list_subscriptions() -> Response:
    found = subscriptions.all_subscriptions()
    return ok([resource(dict(item)) for item in found], meta={"timezone": settings.timezone,
              "reminder_days": settings.subscription_reminder_days, "end_action": settings.subscription_end_action})  # fmt: skip


@blueprint.post("/subscriptions")
@require("subscriptions.manage")
def create() -> Response:
    refuse_while_read_only()
    data = check.body()
    try:
        fields = orders.check_new({**data, "finance": {"term": data.get("term", "monthly")}})
    except orders.OrderError as error:
        abort(error.status, str(error))
    instance = check.text(data, "instance", max_length=40) or None
    from sudoo.sales import install

    if instance is None:
        instance = install.instance_of(fields["project"], fields["branch"])
    starts_on = check.text(data, "starts_on", max_length=10)
    try:
        start = subscriptions.working.day_start(date.fromisoformat(starts_on), settings.zone) if starts_on else None
    except ValueError:
        abort(400, "Give the first day as YYYY-MM-DD.")
    values: dict[str, Any] = {
        "customer": fields["customer"],
        "customer_name": fields["customer_name"],
        "project": fields["project"],
        "branch": fields["branch"],
        "instance": instance,
        "solution": fields["solution"],
        "modules": fields["modules"],
        "term": fields["finance"]["term"],
    }
    if start is not None:
        values["starts_at"] = start
    if "ends_on" in data:
        ends_on = data.get("ends_on")
        try:
            values["ends_at"] = subscriptions.end_of_date(str(ends_on)) if ends_on else None
        except subscriptions.SubscriptionError as error:
            abort(error.status, str(error))
    made = subscriptions.create(values, g.user["name"])
    return ok(resource(made), status=201)


@blueprint.patch("/subscriptions/<subscription_id>")
@require("subscriptions.manage")
def change(subscription_id: str) -> Response:
    if subscriptions.get(subscription_id) is None:
        abort(404, "There is no such subscription.")
    refuse_while_read_only()
    data = check.body()
    if "ends_on" not in data:
        abort(400, "Give ends_on: the last day, or null for lifetime.")
    try:
        ends = subscriptions.end_of_date(str(data["ends_on"])) if data["ends_on"] else None
        changed = subscriptions.change_end(subscription_id, ends, g.user["name"])
    except subscriptions.SubscriptionError as error:
        abort(error.status, str(error))
    return ok(resource(changed))


@blueprint.post("/subscriptions/<subscription_id>/cancel")
@require("subscriptions.manage")
def cancel(subscription_id: str) -> Response:
    if subscriptions.get(subscription_id) is None:
        abort(404, "There is no such subscription.")
    refuse_while_read_only()
    try:
        changed = subscriptions.cancel(subscription_id, g.user["name"])
    except subscriptions.SubscriptionError as error:
        abort(error.status, str(error))
    return ok(resource(changed))


@blueprint.get("/client/subscriptions")
def client_subscriptions() -> Response:
    if g.user["role"] != roles.CLIENT:
        abort(403, "This is for client accounts, in the client portal.")
    name = str(g.user["name"])
    found = subscriptions.for_client(name)
    shown = []
    for item in found:
        item = dict(item)
        for key in ("starts_at", "ends_at", "ended_at"):
            if key in item:
                item[key] = iso(item[key])
        shown.append(item)
    contact = {"name": settings.admin_contact_name, "email": settings.admin_contact_email,
               "phone": settings.admin_contact_phone}  # fmt: skip
    account = accounts.get(name) or {}
    return ok(shown, meta={"contact": contact, "timezone": settings.timezone,
                           "name": accounts.display_name(name, account)})  # fmt: skip
