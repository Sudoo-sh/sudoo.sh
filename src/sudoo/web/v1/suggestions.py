"""The Suggestions board (sales/suggestions.py): the company's own people only (client accounts never reach it).

    GET    /api/v1/suggestions                      every suggestion, most votes first; meta.lead: may set status
    POST   /api/v1/suggestions                      {"title", "body", "kind"} -> 201 (the author's vote included)
    PATCH  /api/v1/suggestions/<id>                 {"title", "body"}: the author, while it is new
    DELETE /api/v1/suggestions/<id>                 the author while it is new, or a lead -> 204
    POST   /api/v1/suggestions/<id>/vote            {"on": true | false}
    POST   /api/v1/suggestions/<id>/comments        {"text"} -> 201
    POST   /api/v1/suggestions/<id>/status          {"status": new | planned | done | declined, "reply"}: leads
                                                    (suggestions.manage, or named in Selling settings)

404 for everything while SUGGESTIONS_ENABLED is off. Everything is audit-logged.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, Response, abort, g

from sudoo import account_pictures, accounts, roles
from sudoo.config import settings
from sudoo.sales import suggestions

from .. import validation as check
from .responses import PREFIX, iso, ok

blueprint = Blueprint("suggestions", __name__)


@blueprint.before_request
def _only_the_company() -> None:
    if not settings.suggestions_enabled:
        abort(404, "The Suggestions board is off on this panel.")
    if g.user["role"] == roles.CLIENT or str(g.user["name"]).startswith(("api:", "support")):
        abort(403, "The Suggestions board is for the company's own people.")


def _name(name: str) -> str:
    return accounts.display_name(name, accounts.get(name) or {})


def _picture(name: str) -> str | None:
    return account_pictures.address(name)


def resource(found: dict[str, Any]) -> dict[str, Any]:
    me = str(g.user["name"])
    reply = found.get("reply")
    return {
        "id": found["id"],
        "title": found["title"],
        "body": found.get("body") or "",
        "kind": found.get("kind"),
        "by": found.get("by"),
        "by_name": _name(str(found.get("by"))),
        "by_picture_url": _picture(str(found.get("by"))),
        "at": iso(found.get("at")),
        "status": found.get("status"),
        "reply": (
            {
                **reply,
                "at": iso(reply.get("at")),
                "by_name": _name(str(reply.get("by"))),
                "by_picture_url": _picture(str(reply.get("by"))),
            }
            if reply
            else None
        ),
        "votes": len(found.get("votes") or []),
        "voted": me in (found.get("votes") or []),
        "mine": found.get("by") == me,
        "comments": [{**c, "at": iso(c.get("at")), "by_name": _name(str(c.get("by"))),
                      "by_picture_url": _picture(str(c.get("by")))}
                     for c in found.get("comments") or []],  # fmt: skip
        "links": {"self": f"{PREFIX}/suggestions/{found['id']}"},
    }


def _run(fn: Any, *args: Any, status: int = 200) -> Response:
    try:
        changed = fn(*args)
    except suggestions.SuggestionError as error:
        abort(error.status, str(error))
    return ok(resource(changed), status=status)


@blueprint.get("/suggestions")
def list_suggestions() -> Response:
    return ok([resource(dict(item)) for item in suggestions.all_suggestions()],
              meta={"lead": suggestions.is_lead(g.user)})  # fmt: skip


@blueprint.post("/suggestions")
def submit() -> Response:
    return _run(suggestions.submit, check.body(), g.user["name"], status=201)


@blueprint.patch("/suggestions/<suggestion_id>")
def edit(suggestion_id: str) -> Response:
    return _run(suggestions.edit, suggestion_id, g.user["name"], check.body())


@blueprint.delete("/suggestions/<suggestion_id>")
def delete(suggestion_id: str) -> Response:
    try:
        suggestions.delete(suggestion_id, g.user)
    except suggestions.SuggestionError as error:
        abort(error.status, str(error))
    return Response(status=204)


@blueprint.post("/suggestions/<suggestion_id>/vote")
def vote(suggestion_id: str) -> Response:
    return _run(suggestions.vote, suggestion_id, g.user["name"], check.flag(check.body(), "on", default=True))


@blueprint.post("/suggestions/<suggestion_id>/comments")
def comment(suggestion_id: str) -> Response:
    return _run(suggestions.comment, suggestion_id, g.user["name"],
                check.text(check.body(), "text", max_length=2000), status=201)  # fmt: skip


@blueprint.post("/suggestions/<suggestion_id>/status")
def set_status(suggestion_id: str) -> Response:
    data = check.body()
    return _run(suggestions.set_status, suggestion_id, g.user, check.text(data, "status", max_length=20),
                check.text(data, "reply", max_length=2000))  # fmt: skip
