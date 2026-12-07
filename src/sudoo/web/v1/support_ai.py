"""AI support tickets (ai_support/tickets.py), for people and for API tokens with the support.ask or support.read scope.

    POST /api/v1/support/tickets                   {"project", "branch", "title", "text", "language"?: en | ar,
                                                    "external_reference"?, "external_group"?} -> 202 with the ticket
                                                    and its estimate; 200 with the existing ticket for the same
                                                    reference and content; 409 for the same reference with other
                                                    content (the existing ticket's id in the detail)
    GET    /api/v1/support/tickets                 ?external_reference= &status= : the tickets you may read
    GET    /api/v1/support/tickets/<id>            status, outcome, what it used and what it may use
    GET    /api/v1/support/tickets/<id>/timeline   ?after=<cursor>: entries after the cursor, and the next cursor
    GET    /api/v1/support/tickets/<id>/report     the report: leads (and the asker, when the setting is on) read the
                                                   details; everyone else the summary line (full: false)
    POST   /api/v1/support/tickets/<id>/cancel     the one who asked, or support.manage

A limit is 429 with Retry-After and a problem body that adds "code", "limit", "used" and "retry_after". A ticket over
the monthly cap is created and waits (status "waiting", reason "cap_not_set" or "cap_reached"). 404 for everything
while AI_SUPPORT_ENABLED is off; client accounts and Sudoo.sh support never reach it.
"""

from __future__ import annotations

import json
from typing import Any

from flask import Blueprint, Response, abort, g, request

from sudoo.ai_support import tickets
from sudoo.config import settings
from sudoo.projects import access

from .. import validation as check
from .responses import PREFIX, iso, ok, problem

blueprint = Blueprint("support_ai", __name__)


@blueprint.before_request
def _gate() -> None:
    if not settings.ai_support_enabled:
        abort(404, "AI support is off on this panel.")
    if access.is_client(g.user) or g.user.get("support"):
        abort(403, "AI support is for the company's own people and API tokens.")
    perms = access.role_permissions(g.user)
    if not perms & {"support.ask", "support.read"}:
        abort(403, "Your role cannot use AI support (support.ask or support.read).")


def resource(found: dict[str, Any]) -> dict[str, Any]:
    report = tickets.report_for(g.user, found)
    return {
        "id": found["id"],
        "project": found["project"],
        "branch": found["branch"],
        "title": found["title"],
        "text": found["text"],
        "language": found["language"],
        "source": found["source"],
        "by": found["by"],
        "external_reference": found.get("external_reference"),
        "external_group": found.get("external_group"),
        "status": found["status"],
        "reason": found.get("reason") or None,
        "estimate": found["estimate"],
        "usage": found["usage"],
        "summary": report["summary"] if report else None,
        "created_at": iso(found.get("created_at")),
        "finished_at": iso(found.get("finished_at")),
        "links": {
            "self": f"{PREFIX}/support/tickets/{found['id']}",
            "timeline": f"{PREFIX}/support/tickets/{found['id']}/timeline",
            "report": f"{PREFIX}/support/tickets/{found['id']}/report",
        },
    }


def _refused(error: tickets.TicketError) -> Response:
    refusal = error.refusal
    if refusal is None:
        abort(error.status, str(error))
    g.retry_after = refusal.retry_after
    response = problem(429, str(error))
    body = response.get_json()
    body.update(code=refusal.code, limit=refusal.limit, used=refusal.used, retry_after=refusal.retry_after)
    response.set_data(json.dumps(body))
    response.headers["Retry-After"] = str(refusal.retry_after)
    return response


def _one(ticket_id: str) -> dict[str, Any]:
    found = tickets.get(ticket_id)
    if found is None or not tickets.can_see(g.user, found):
        abort(404, "There is no such ticket.")
    return dict(found)


@blueprint.post("/support/tickets")
def ask() -> Response:
    data = check.body()
    try:
        found, created = tickets.create(g.user, data, "api" if g.user.get("token_id") else "web")
    except tickets.TicketError as error:
        return _refused(error)
    return ok(resource(dict(found)), status=202 if created else 200)


@blueprint.get("/support/tickets")
def list_tickets() -> Response:
    reference = request.args.get("external_reference")
    status = request.args.get("status")
    shown = [
        t
        for t in tickets.visible_to(g.user)
        if (reference is None or t.get("external_reference") == reference) and (status is None or t["status"] == status)
    ]
    return ok([resource(dict(t)) for t in shown], meta={"total": len(shown)})


@blueprint.get("/support/tickets/<ticket_id>")
def show(ticket_id: str) -> Response:
    return ok(resource(_one(ticket_id)))


@blueprint.get("/support/tickets/<ticket_id>/timeline")
def timeline(ticket_id: str) -> Response:
    found = _one(ticket_id)
    after = check.whole_number(request.args.get("after", "0"), "after", 0, 10**6)
    entries = (found.get("timeline") or [])[after:]
    shown = [{"at": iso(e["at"]), "kind": e["kind"], "text": e["text"]} for e in entries]
    return ok(shown, meta={"cursor": after + len(entries)})


@blueprint.get("/support/tickets/<ticket_id>/report")
def report(ticket_id: str) -> Response:
    found = _one(ticket_id)
    shown = tickets.report_for(g.user, found)
    if shown is None:
        abort(404, "There is no report yet.")
    return ok({**shown, "status": found["status"]})


@blueprint.post("/support/tickets/<ticket_id>/cancel")
def cancel(ticket_id: str) -> Response:
    _one(ticket_id)
    try:
        changed = tickets.cancel(ticket_id, g.user)
    except tickets.TicketError as error:
        return _refused(error)
    return ok(resource(dict(changed)))
