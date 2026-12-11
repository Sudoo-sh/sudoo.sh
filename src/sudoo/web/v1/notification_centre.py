"""The notification centre: the bell of the web app, with each person's own seen, unseen and deleted
(notifications/centre.py).

GET    /api/v1/notifications                 the notifications the caller may see, newest first (standing alerts
                                             first), each with "seen". Filters: q (text in the title, text, branch,
                                             instance, project), kind (alert, push_received, build_started,
                                             build_succeeded, build_failed, build_warning; several comma-separated),
                                             project (an id), since and until (ISO 8601 or a Unix time), seen (true or
                                             false); limit 1-200 (default 50) and offset. meta: total, count, limit,
                                             offset, "unseen" (all unseen that count, whatever the filters), "kinds",
                                             "my_projects" (the projects the caller works in: pinned, made by them, or
                                             naming them or one of their teams in the project's access)
PUT    /api/v1/notifications/<id>/seen       mark one seen -> 204
DELETE /api/v1/notifications/<id>/seen       mark one unseen again -> 204
POST   /api/v1/notifications/seen            mark everything seen; {"before": time} marks only what came until then
                                             -> {"unseen"}
DELETE /api/v1/notifications/<id>            delete one, for the caller only -> 204 (a standing alert cannot be: 409)
DELETE /api/v1/notifications?state=seen      delete every seen one, for the caller only -> {"deleted"}

Alerts are listed for those who may read the audit log (as GET /api/v1/alerts); pushes and builds for those who may
see their branch. For people signed in to the web app only (an API token has no bell: 403). Not audit-logged: it is
the person's own view.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from flask import Blueprint, Response, abort, g, request

from sudoo.notifications import centre

from .. import validation as check
from ..security import can
from .alerts import country_database_alert, default_password_alert
from .preferences import own_account
from .responses import no_content, ok

blueprint = Blueprint("notification_centre", __name__)
_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")


def _all_items() -> list[dict[str, Any]]:
    """Every notification the caller may see, before their own state."""
    role = g.user["role"]
    standing = [
        alert
        for alert in (
            default_password_alert(role, can("settings.manage")),
            country_database_alert(role, can("settings.manage")),
        )
        if alert is not None
    ]
    return [*centre.alerts_for(g.user, standing), *centre.activity_for(g.user)]


def _when(name: str) -> float | None:
    raw = (request.args.get(name) or "").strip()
    if not raw:
        return None
    if re.fullmatch(r"\d{1,12}(\.\d+)?", raw):
        return float(raw)
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        abort(400, f"{name} must be a date and time (ISO 8601) or a Unix time.")
    return (parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)).timestamp()


def _matches(item: dict[str, Any], words: str) -> bool:
    fields = ("title", "text", "branch", "instance", "project", "project_name", "by", "type")
    haystack = " ".join(str(item.get(f) or "") for f in fields)
    commit = item.get("commit") or {}
    haystack += f" {commit.get('sha') or ''} {commit.get('subject') or ''}"
    return all(word in haystack.lower() for word in words.lower().split())


@blueprint.get("/notifications")
def list_notifications() -> Response:
    name = own_account()
    limit = check.whole_number(request.args.get("limit", "50"), "limit", minimum=1, maximum=200)
    offset = check.whole_number(request.args.get("offset", "0"), "offset", maximum=100000)
    words = (request.args.get("q") or "").strip()[:200]
    kinds = {k.strip() for k in (request.args.get("kind") or "").split(",") if k.strip()}
    if kinds - set(centre.ALL_KINDS):
        abort(400, f"kind must be one of {', '.join(centre.ALL_KINDS)}.")
    project = (request.args.get("project") or "").strip()[:100]
    since, until = _when("since"), _when("until")
    seen = request.args.get("seen")
    if seen not in (None, "", "true", "false"):
        abort(400, 'seen must be "true" or "false".')
    items = centre.listed(name, _all_items())
    unseen = centre.unseen_count(items)
    chosen = [
        item
        for item in items
        if (not words or _matches(item, words))
        and (not kinds or item["kind"] in kinds)
        and (not project or item.get("project") == project)
        and (since is None or float(item.get("last_at") or 0) >= since)
        and (until is None or float(item.get("last_at") or 0) < until)
        and (seen in (None, "") or item["seen"] == (seen == "true"))
    ]
    page = chosen[offset : offset + limit]
    meta = {
        "total": len(chosen),
        "count": len(page),
        "limit": limit,
        "offset": offset,
        "unseen": unseen,
        "kinds": list(centre.ALL_KINDS),
        "my_projects": centre.my_projects(name),
    }
    return ok(page, meta=meta)


def _item(item_id: str) -> tuple[dict[str, Any], list[str]]:
    """The notification (as the caller sees it, deleted ones excepted) and the ids listed now."""
    if not _ID_RE.match(item_id):
        abort(404, "This notification does not exist.")
    items = _all_items()
    known = [i["id"] for i in items]
    for item in centre.listed(own_account(), items):
        if item["id"] == item_id:
            return item, known
    abort(404, "This notification does not exist.")


@blueprint.put("/notifications/<item_id>/seen")
def mark_seen(item_id: str) -> Response:
    item, known = _item(item_id)
    centre.mark_seen(own_account(), item, known)
    return no_content()


@blueprint.delete("/notifications/<item_id>/seen")
def mark_unseen(item_id: str) -> Response:
    item, known = _item(item_id)
    if item.get("standing"):
        abort(409, "This notice stays until its cause is fixed.")
    centre.mark_unseen(own_account(), item, known)
    return no_content()


@blueprint.post("/notifications/seen")
def mark_all_seen() -> Response:
    name = own_account()
    data = check.body()
    before = data.get("before")
    if before is not None and (isinstance(before, bool) or not isinstance(before, (int, float)) or before < 0):
        abort(400, "before must be a Unix time.")
    items = _all_items()
    centre.mark_all_seen(name, [i["id"] for i in items], None if before is None else float(before))
    return ok({"unseen": centre.unseen_count(centre.listed(name, items))})


@blueprint.delete("/notifications/<item_id>")
def delete_one(item_id: str) -> Response:
    item, known = _item(item_id)
    if item.get("standing"):
        abort(409, "This notice stays until its cause is fixed.")
    centre.delete(own_account(), [item_id], known)
    return no_content()


@blueprint.delete("/notifications")
def delete_seen() -> Response:
    name = own_account()
    if request.args.get("state") != "seen":
        abort(400, "Only seen notifications can be deleted together: add ?state=seen.")
    items = _all_items()
    gone = [i["id"] for i in centre.listed(name, items) if i["seen"] and not i.get("standing")]
    if gone:
        centre.delete(name, gone, [i["id"] for i in items])
    return ok({"deleted": len(gone)})
