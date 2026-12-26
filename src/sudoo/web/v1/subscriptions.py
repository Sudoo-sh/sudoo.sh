"""Subscriptions (sales/subscriptions.py): until when a customer may use what it bought, and its end.

    GET   /api/v1/subscriptions                 every subscription (subscriptions.manage)
    POST  /api/v1/subscriptions                 {"customer", "customer_name", "project", "branch", "instance",
                                                "solution", "modules", "term", "starts_on", "ends_on"}: enter one
                                                for a customer who bought before (subscriptions.manage) -> 201
    PATCH /api/v1/subscriptions/<id>            {"ends_on": "YYYY-MM-DD" | null}: a new last day (it ends at the end
                                                of that day in the panel's time zone; null: lifetime); reminders
                                                start again (subscriptions.manage)
    POST  /api/v1/subscriptions/<id>/cancel     stop following it; nothing is uninstalled (subscriptions.manage)
    POST  /api/v1/subscriptions/<id>/renew      {"reason", "term"?}: a new term from the old end (subscriptions.manage)
    POST  /api/v1/subscriptions/<id>/reactivate {"reason"}: within SUBSCRIPTION_RETENTION_DAYS of its end, backup,
                                                then the modules again and the instance started -> 202 with the job
    GET   /api/v1/sales/heads                   every project with client accounts, and its company heads
    PUT   /api/v1/sales/heads/<project>         {"heads": [client account]} (at most SALES_COMPANY_HEADS_MAX)
    GET   /api/v1/client/subscriptions          the client portal: the subscriptions of the client's projects, in
                                                full for the head of the customer company, a short notice for others

Changes need selling to be on (the hub lease, sales/gate.py). Everything is audit-logged.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from flask import Blueprint, Response, abort, g

from sudoo import accounts, projects, roles
from sudoo.config import settings
from sudoo.projects import access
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
        **{
            key: value
            for key, value in found.items()
            if key not in ("starts_at", "ends_at", "created_at", "end", "history", "reactivation")
        },
        "starts_at": iso(found.get("starts_at")),
        "ends_at": iso(found.get("ends_at")),
        "ends_on": _local_day(found.get("ends_at")),
        "days_left": _days_left(found),
        "created_at": iso(found.get("created_at")),
        "end": {**end, "claimed_at": iso(end.get("claimed_at")), "finished_at": iso(end.get("finished_at"))},
        "reactivate_until": iso(subscriptions.reactivate_until(found)),
        "history": [{**step, "at": iso(step.get("at"))} for step in found.get("history") or []],
        "reactivation": (
            {**(found.get("reactivation") or {}), "at": iso((found.get("reactivation") or {}).get("at"))}
            if found.get("reactivation")
            else None
        ),
        "links": {"self": f"{PREFIX}/subscriptions/{found['id']}"},
    }


def _local_day(at: Any) -> str | None:
    from datetime import datetime

    return datetime.fromtimestamp(float(at), settings.zone).date().isoformat() if at else None


@blueprint.get("/subscriptions")
@require("subscriptions.manage")
def list_subscriptions() -> Response:
    seen: dict[str, bool] = {}  # without those of a project its client closed to the caller, as for orders
    found = [item for item in subscriptions.all_subscriptions() if not access.entry_shut(g.user, item, seen)]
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
    if shut := access.project_shut(g.user, projects.get(fields["project"]), fields["branch"] or None):
        abort(*shut)
    instance = check.text(data, "instance", max_length=40) or None
    from sudoo.sales import install

    if instance is None:
        instance = install.instance_of(fields["project"], fields["branch"])
    elif instance not in (projects.by_branch(fields["project"]).get(fields["branch"]) or []):
        abort(400, "That instance is not one of the named branch's instances.")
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


@blueprint.post("/subscriptions/<subscription_id>/renew")
@require("subscriptions.manage")
def renew(subscription_id: str) -> Response:
    """Staff renew directly, with a reason; a renewal with a payment goes through the approval layers instead (an
    order of kind renew)."""
    if subscriptions.get(subscription_id) is None:
        abort(404, "There is no such subscription.")
    refuse_while_read_only()
    data = check.body()
    term = check.text(data, "term", max_length=10) or None
    try:
        changed = subscriptions.renew(subscription_id, g.user["name"], check.text(data, "reason", max_length=500), term)
    except subscriptions.SubscriptionError as error:
        abort(error.status, str(error))
    return ok(resource(changed))


@blueprint.post("/subscriptions/<subscription_id>/reactivate")
@require("subscriptions.manage")
def reactivate(subscription_id: str) -> Response:
    """Staff reactivate directly, with a reason, within the retention window: backup first, then the sold modules are
    installed again and the instance started (202 with the job), or at once when no instance is left."""
    if subscriptions.get(subscription_id) is None:
        abort(404, "There is no such subscription.")
    refuse_while_read_only()
    from sudoo.sales import install

    from .resources import job_resource

    try:
        job = install.start_reactivate(subscription_id, g.user["name"],
                                       check.text(check.body(), "reason", max_length=500))  # fmt: skip
    except subscriptions.SubscriptionError as error:
        abort(error.status, str(error))
    if job is not None:
        return ok(job_resource(job), status=202)
    return ok(resource(dict(subscriptions.get(subscription_id) or {})))


@blueprint.get("/sales/heads")
@require("subscriptions.manage")
def list_heads() -> Response:
    from sudoo.sales import heads

    seen: dict[str, bool] = {}
    shown = [each for each in heads.overview() if not access.entry_shut(g.user, {"project": each["project"]}, seen)]
    return ok(shown, meta={"max": settings.sales_company_heads_max})


@blueprint.put("/sales/heads/<project_id>")
@require("subscriptions.manage")
def put_heads(project_id: str) -> Response:
    from sudoo.sales import heads

    from ..security import log

    try:
        chosen = heads.check(project_id, check.body().get("heads") or [])
    except ValueError as error:
        abort(400, str(error))
    heads.save(project_id, chosen, g.user["name"])
    log("company heads changed", detail=f"{project_id}: {', '.join(chosen) or '-'}"[:300])
    return ok({"project": project_id, "heads": chosen})


@blueprint.get("/client/subscriptions")
def client_subscriptions() -> Response:
    if g.user["role"] != roles.CLIENT:
        abort(403, "This is for client accounts, in the client portal.")
    name = str(g.user["name"])
    found = subscriptions.for_client(name)
    shown = []
    for item in found:
        item = dict(item)
        for key in ("starts_at", "ends_at", "ended_at", "reactivate_until"):
            if key in item:
                item[key] = iso(item[key])
        shown.append(item)
    contact = {"name": settings.admin_contact_name, "email": settings.admin_contact_email,
               "phone": settings.admin_contact_phone}  # fmt: skip
    account = accounts.get(name) or {}
    return ok(shown, meta={"contact": contact, "timezone": settings.timezone,
                           "name": accounts.display_name(name, account)})  # fmt: skip
