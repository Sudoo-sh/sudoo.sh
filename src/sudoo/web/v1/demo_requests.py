"""Book a demo (sales/demos.py): the request queue, free specialists, bookings.

    GET  /api/v1/demo-requests                  every request (demos.manage); a specialist: the demos booked for them
    POST /api/v1/demo-requests                  {"name", "email" (required), "company", "language", "solution", "product",
                                                "note", "preferred" (all optional)}: enter a request (demos.manage; another system
                                                with a write token) -> 201
    GET  /api/v1/demo-requests/slots?day=YYYY-MM-DD[&minutes=60]
                                                the times of that day (panel time zone) when a specialist is free,
                                                and who (demos.manage)
    GET  /api/v1/demo-requests/availability?start=&end=[&request=<id>]
                                                every specialist, free or not for that time and why: busy (with the
                                                clashing booking's times) or outside their working hours (demos.manage)
    POST /api/v1/demo-requests/<id>/schedule    {"assignees": [account], "start", "end" (ISO 8601; or "minutes"),
                                                "demo_source": "none" | "product" | "branch" | "plain" (the older "demo_instance": true is "product"),
                                                for branch "project", "branch", "version", for plain "version",
                                                "edition"}: book
                                                (or move) it; the customer gets the confirmation with an .ics file,
                                                the specialist is told (demos.manage). 409 when the person is not
                                                free then (checked again under a lock)
    POST /api/v1/demo-requests/<id>/done        it took place (demos.manage, or the specialist)
    POST /api/v1/demo-requests/<id>/cancel      {"reason"}: the customer is told (demos.manage)
    GET  /api/v1/client/demo-requests           a client's own requests (client portal)
    POST /api/v1/client/demo-requests           {"solution", "note", "preferred"} (all optional): a client asks for
                                                a demo; its name, e-mail and language come from its account

Changes need selling to be on (the hub lease, sales/gate.py). Everything is audit-logged.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from flask import Blueprint, Response, abort, g, request

from sudoo import account_pictures, accounts, roles
from sudoo.config import settings
from sudoo.projects import access
from sudoo.sales import demo_instance, demos, notify, products_hook, team

from .. import validation as check
from ..security import log, refuse_unless, require
from .responses import PREFIX, iso, ok
from .sales import refuse_while_read_only

blueprint = Blueprint("demo_requests", __name__)


def _names(found: dict[str, Any]) -> list[str]:
    return [accounts.display_name(name, accounts.get(name) or {}) for name in demos.assignees_of(found)]


def resource(found: dict[str, Any]) -> dict[str, Any]:
    start = found.get("start")
    return {
        **{key: value for key, value in found.items() if key not in ("created_at", "start", "history")},
        "label": demos.label(found, found.get("language") == "ar"),
        "created_at": iso(found.get("created_at")),
        "start": iso(start),
        "end": iso(float(start) + int(found.get("minutes") or 0) * 60) if start else None,
        "assignees": demos.assignees_of(found),
        "assignee_names": _names(found),
        "assignee_name": ", ".join(_names(found)) or None,
        "history": [{**step, "at": iso(step.get("at"))} for step in found.get("history") or []],
        "links": {"self": f"{PREFIX}/demo-requests/{found['id']}"},
    }


def _client_resource(found: dict[str, Any]) -> dict[str, Any]:
    """What the customer reads of its own request: no notes of the seller's people, no history."""
    start = found.get("start")
    return {
        "id": found["id"],
        "solution": found.get("solution"),
        "label": demos.label(found, found.get("language") == "ar"),
        "note": found.get("note"),
        "preferred": found.get("preferred"),
        "status": found.get("status"),
        "created_at": iso(found.get("created_at")),
        "start": iso(start),
        "minutes": found.get("minutes"),
        "assignee_name": ", ".join(_names(found)) or None,
    }


def _manages() -> bool:
    return "demos.manage" in access.role_permissions(g.user)


def _found(request_id: str) -> dict[str, Any]:
    found = demos.get(request_id)
    if found is None:
        abort(404, "There is no such request.")
    if not _manages() and g.user["name"] not in demos.assignees_of(found):
        abort(404, "There is no such request.")
    return dict(found)


@blueprint.get("/demo-requests")
def list_requests() -> Response:
    found = demos.visible(g.user)
    if not found and not _manages() and not team.is_specialist(str(g.user["name"])):
        refuse_unless("demos.manage", "demo requests")
    meta = {"manage": _manages(), "timezone": settings.timezone, "minutes": settings.demo_minutes,
            "slot_minutes": settings.demo_slot_minutes, "days_ahead": settings.demo_days_ahead,
            "specialists": [s["name"] for s in team.specialists()], "demo_instances": products_hook.available(),
            "demo_sources": demo_instance.options_for(g.user)}  # fmt: skip
    return ok([resource(dict(item)) for item in found], meta=meta)


@blueprint.post("/demo-requests")
@require("demos.manage")
def create() -> Response:
    refuse_while_read_only()
    try:
        fields = demos.check_new(check.body())
    except demos.DemoError as error:
        abort(error.status, str(error))
    source = "api" if str(g.user["name"]).startswith("api:") else "panel"
    made = demos.create(fields, g.user["name"], source)
    notify.demo_requested(made)
    return ok(resource(made), status=201)


@blueprint.get("/demo-requests/slots")
@require("demos.manage")
def slots() -> Response:
    try:
        day = date.fromisoformat(request.args.get("day", ""))
    except ValueError:
        abort(400, "Give the day as YYYY-MM-DD.")
    minutes = check.whole_number(request.args.get("minutes", str(settings.demo_minutes)), "minutes", 15, 480)
    found = demos.slots(day, minutes)
    names = {name: accounts.display_name(name, accounts.get(name) or {}) for slot in found for name in slot["free"]}
    return ok([{"start": iso(slot["start"]), "free": [{"name": n, "display_name": names[n], "picture_url": account_pictures.address(n)} for n in slot["free"]]}
               for slot in found], meta={"day": day.isoformat(), "minutes": minutes, "timezone": settings.timezone})  # fmt: skip


@blueprint.get("/demo-requests/availability")
@require("demos.manage")
def availability() -> Response:
    start = _moment(request.args.get("start", ""))
    end = _moment(request.args.get("end", ""))
    if end <= start:
        abort(400, "The end must come after the start.")
    other = request.args.get("request") or None
    found = demos.availability(start, end, other)
    shown = [{**item, "display_name": accounts.display_name(item["name"], accounts.get(item["name"]) or {}),
              "picture_url": account_pictures.address(item["name"]),
              "busy": [iso(at) for at in item["busy"]] if item["busy"] else None} for item in found]  # fmt: skip
    return ok(shown, meta={"timezone": settings.timezone})


def _moment(text: str) -> float:
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        abort(400, "Give the start as an ISO 8601 time, such as 2026-12-02T08:00:00Z.")
    if moment.tzinfo is None:
        abort(400, "Give the start with its time zone (Z for UTC).")
    return moment.timestamp()


@blueprint.post("/demo-requests/<request_id>/schedule")
@require("demos.manage")
def schedule(request_id: str) -> Response:
    _found(request_id)
    refuse_while_read_only()
    data = check.body()
    given = data.get("assignees", [data.get("assignee")] if data.get("assignee") else [])
    if not isinstance(given, list) or not all(isinstance(n, str) and n for n in given) or len(given) > 10:
        abort(400, "Give the specialists as a list of account names.")
    start = _moment(check.text(data, "start", max_length=40))
    if data.get("end"):
        end = _moment(check.text(data, "end", max_length=40))
        if end <= start:
            abort(400, "The end must come after the start.")
        minutes = int(round((end - start) / 60))
    else:
        minutes = data.get("minutes", settings.demo_minutes)
        if not isinstance(minutes, int) or isinstance(minutes, bool):
            abort(400, "minutes is a whole number.")
    try:
        source = demo_instance.choice(data)
        picked = demo_instance.check(source, data, g.user)
    except demo_instance.DemoSourceError as error:
        abort(error.status, str(error))
    maker = products_hook.demo_instance_maker() if source == "product" else None
    if source == "product" and maker is None:
        abort(400, "Demo instances from a Product need Products, which this panel does not have yet. Book without one.")
    try:
        booked = demos.schedule(request_id, given, start, minutes, g.user["name"])
    except demos.DemoError as error:
        abort(error.status, str(error))
    if source != "none" and not booked.get("instance"):
        try:
            if source == "product":
                if not booked.get("product"):
                    raise ValueError("The request names no Product: a demo instance from a Product needs one.")
                name, project = maker(str(booked["product"]), request_id=request_id, user=g.user["name"]), ""  # type: ignore[misc]
            else:
                name, project = demo_instance.make(request_id, picked, g.user["name"], demos.label(booked))
            booked = demos.set_instance(request_id, name, source, project)
            log("demo instance requested", detail=f"{request_id}: {source} {name}")
        except ValueError as error:
            log("demo instance not made", ok=False, detail=f"{request_id}: {error}"[:300])
    notify.demo_booked(booked)
    return ok(resource(booked))


@blueprint.post("/demo-requests/<request_id>/done")
def done(request_id: str) -> Response:
    _found(request_id)
    refuse_while_read_only()
    try:
        changed = demos.finish(request_id, g.user["name"], "done")
    except demos.DemoError as error:
        abort(error.status, str(error))
    return ok(resource(changed))


@blueprint.post("/demo-requests/<request_id>/cancel")
@require("demos.manage")
def cancel(request_id: str) -> Response:
    _found(request_id)
    refuse_while_read_only()
    reason = check.text(check.body(), "reason", max_length=500)
    try:
        changed = demos.finish(request_id, g.user["name"], "cancelled", reason)
    except demos.DemoError as error:
        abort(error.status, str(error))
    notify.demo_cancelled(changed, reason)
    return ok(resource(changed))


# ---------------------------------------------------------------- the client portal


def _client() -> dict[str, Any]:
    if g.user["role"] != roles.CLIENT:
        abort(403, "This is for client accounts, in the client portal.")
    return accounts.get(str(g.user["name"])) or {}


@blueprint.get("/client/demo-requests")
def client_requests() -> Response:
    _client()
    name = str(g.user["name"])
    found = [dict(item) for item in demos.all_requests() if item.get("customer") == name]
    return ok([_client_resource(item) for item in found], meta={"timezone": settings.timezone,
                                                               "selling": demos_open()})  # fmt: skip


def demos_open() -> bool:
    from sudoo.sales import gate

    return gate.writable()


@blueprint.post("/client/demo-requests")
def client_ask() -> Response:
    account = _client()
    refuse_while_read_only()
    name = str(g.user["name"])
    data = check.body()
    if not account.get("email"):
        abort(400, "Your account has no e-mail address: add one on your account page first.")
    if sum(1 for item in demos.all_requests() if item.get("customer") == name and item.get("status") == "new") >= 5:
        abort(429, "You have five requests waiting already. The seller answers them first.")
    try:
        fields = demos.check_new({
            "name": accounts.display_name(name, account),
            "email": account["email"],
            "company": data.get("company") or "",
            "language": accounts.language(account),
            "solution": data.get("solution"),
            "note": data.get("note") or "",
            "preferred": data.get("preferred") or "",
        })  # fmt: skip
    except demos.DemoError as error:
        abort(error.status, str(error))
    made = demos.create(fields, name, "client", customer=name)
    notify.demo_requested(made)
    return ok(_client_resource(made), status=201)
