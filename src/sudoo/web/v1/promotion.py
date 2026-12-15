"""Promoting code between a project's branches: the pre-promotion checklist, comparing branches, the scheduled refresh
of staging from production, and pull-request previews.

    GET    /api/v1/projects/<id>/branches/<branch>/promotion-check?refresh=&mode=
                                                     the checklist of the branch going into production (mode=merge:
                                                     being merged into production's branch): {"mode", "items": [{"key", "status" (ok, warning,
                                                     blocked), "text", ...}], "blocked", "blocking", "production",
                                                     "compare"} (projects/promotion.py); refresh=1 reads GitHub again
    GET    /api/v1/projects/<id>/compare?base=<branch>&head=<branch>&refresh=
                                                     what merging head into base brings: commits ahead and behind
                                                     (the commits of head, at most 50), changed files, modules added,
                                                     removed and with a new version, pending migration scripts, the
                                                     GitHub compare address (projects/compare.py)
    GET    /api/v1/projects/<id>/staging-refresh     the scheduled refresh of staging from production: frequency,
                                                     time, weekday, branches, last and next run; meta.branches: the
                                                     project's staging branches
    PUT    /api/v1/projects/<id>/staging-refresh     {"frequency" (off, daily, weekly), "time" ("HH:MM"), "weekday"
                                                     (0 Monday - 6 Sunday), "branches" (empty: every staging branch)}
    POST   /api/v1/projects/<id>/staging-refresh/run refresh the chosen staging branches now -> {"started", "skipped"}
    GET    /api/v1/projects/<id>/previews            the project's pull-request previews and whether the GitHub App
                                                     may comment on pull requests (projects/previews.py)

    GET    /api/v1/projects/<id>/move                the latest moves of the project to another server, newest first
    POST   /api/v1/projects/<id>/move                {"server", "when" ("now", "window", or a Unix time), "confirm_production"}
                                                     plan the move of the whole project -> 202; 409 while another move
                                                     of the project is active (projects/move.py)
    POST   /api/v1/projects/<id>/move/<move>/cancel  a planned move, before it starts
    POST   /api/v1/projects/<id>/move/<move>/back    a finished move: a new move to the server it came from

Reading needs instances.view in the project (and in both branches compared); changing the schedule needs
projects.manage and instances.restore (staging gets production's data), running it now instances.restore. Turning
previews on and off is a project option (PATCH /projects/<id>: pr_previews, pr_preview_limit, pr_previews_forks).
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, Response, abort, g, request

from sudoo import projects
from sudoo.instances import store
from sudoo.projects import access, compare, previews, promotion, refresh
from sudoo.projects import move as project_move
from sudoo.repos import github_app

from .. import validation as check
from ..security import log
from .projects import _branch, _project, _refuse_unless
from .responses import iso, ok

blueprint = Blueprint("promotion", __name__)


def _visible_branch(project: dict[str, Any], branch: str) -> str:
    branch = _branch(branch)
    if not access.sees_branch(g.user, project, branch):
        abort(404, "There is no such branch.")
    return branch


@blueprint.get("/projects/<project_id>/branches/<path:branch>/promotion-check")
def promotion_check(project_id: str, branch: str) -> Response:
    found = _project(project_id)
    branch = _visible_branch(found, branch)
    merge = request.args.get("mode") == "merge"
    result = promotion.check(found, branch, g.user, refresh=request.args.get("refresh") == "1", merge=merge)
    result["checked_at"] = iso(result["checked_at"])
    return ok(result)


@blueprint.get("/projects/<project_id>/compare")
def compare_branches(project_id: str) -> Response:
    found = _project(project_id)
    base = _visible_branch(found, request.args.get("base", ""))
    head = _visible_branch(found, request.args.get("head", ""))
    if base == head:
        abort(400, "Choose two different branches to compare.")
    try:
        result = compare.compare(found, base, head, refresh=request.args.get("refresh") == "1")
    except compare.CompareError as error:
        abort(error.status, str(error))
    return ok(result)


def _schedule_resource(project: dict[str, Any]) -> dict[str, Any]:
    found = refresh.schedule(project)
    return {
        "frequency": found["frequency"],
        "time": found["time"],
        "weekday": found["weekday"],
        "branches": list(found["branches"]),
        "last_run": iso(found.get("refreshed_at")),  # the last refresh; saving the schedule is none
        "next_run": iso(refresh.next_run(found)),
        "changed_by": found.get("changed_by"),
    }


def _staging_branches(project: dict[str, Any]) -> list[dict[str, Any]]:
    targets = refresh.targets({**project, refresh.KEY: {**refresh.schedule(project), "branches": []}})
    return [{"name": branch, "instances": members} for branch, members in targets.items()]


@blueprint.get("/projects/<project_id>/staging-refresh")
def read_schedule(project_id: str) -> Response:
    found = _project(project_id)
    from sudoo.config import settings

    return ok(_schedule_resource(found), meta={"branches": _staging_branches(found), "timezone": settings.timezone})


@blueprint.get("/projects/<project_id>/staging-refresh/preview")
def refresh_preview(project_id: str) -> Response:
    """GET .../staging-refresh/preview?branch=: what a refresh of the branch's staging instances replaces and keeps
    (projects/refresh_preview.py); every staging branch's when none is named. instances.view in the project."""
    found = _project(project_id)
    from flask import request

    from sudoo.projects import refresh_preview as preview

    wanted = check.text(dict(request.args), "branch", max_length=200)
    names = [wanted] if wanted else [b["name"] for b in _staging_branches(found)]
    visible = [b for b in names if access.sees_branch(g.user, found, b)]
    return ok([preview.preview(found, branch) for branch in visible])


@blueprint.put("/projects/<project_id>/staging-refresh")
def change_schedule(project_id: str) -> Response:
    found = _project(project_id, "projects.manage")
    _refuse_unless("instances.restore", found, f"schedule the refresh of {project_id}'s staging from production")
    try:
        values = refresh.clean(check.body())
    except ValueError as error:
        abort(400, str(error))
    refresh.save(project_id, values, g.user["name"])
    log("staging refresh scheduled", detail=f"{project_id}: {values['frequency']} {values['time']} "
        f"{','.join(values['branches']) or 'every staging branch'}"[:300])  # fmt: skip
    updated = projects.get(project_id) or found
    return ok(_schedule_resource(updated), meta={"branches": _staging_branches(updated)})


@blueprint.post("/projects/<project_id>/staging-refresh/run")
def run_schedule(project_id: str) -> Response:
    found = _project(project_id, "instances.restore")
    from .instances import refuse_unlinked
    from .projects import _refuse_locked_production

    refuse_unlinked("refreshing staging", f"staging refresh of {project_id} refused (panel not linked)")
    from sudoo.projects import staging

    _refuse_locked_production(found, staging.production_instance(found))
    result = refresh.run(found, g.user["name"])
    return ok(result, status=202 if result["started"] else 200)


@blueprint.get("/projects/<project_id>/previews")
def list_previews(project_id: str) -> Response:
    found = _project(project_id)
    shown = []
    for record in sorted(previews.records(found).values(), key=lambda r: -int(r.get("number") or 0)):
        name = record.get("instance")
        if name and not access.sees_instance(g.user, str(name)):
            name = None
        shown.append(
            {
                "number": record.get("number"),
                "title": record.get("title") or "",
                "url": record.get("url"),
                "branch": record.get("branch"),
                "repository": record.get("repository"),
                "fork": bool(record.get("fork")),
                "head_sha": record.get("head_sha") or None,
                "instance": name,
                "instance_exists": bool(name and store.exists(str(name))),
                "existing": bool(record.get("existing")),
                "status": record.get("status") or "creating",
                "reason": record.get("reason") or None,
                "commented": bool(record.get("comment_id")),
                "opened_at": iso(record.get("opened_at")),
            }
        )
    owner = str(found["repository"]).split("/")[0]
    try:
        can_comment = not projects.no_repository(found) and github_app.can_comment(owner)
    except Exception:  # noqa: BLE001 - an unreadable app file: no comments
        can_comment = False
    return ok(
        shown,
        meta={
            "enabled": bool(projects.option(found, "pr_previews")),
            "limit": int(projects.option(found, "pr_preview_limit")),
            "forks": bool(projects.option(found, "pr_previews_forks")),
            "app_connected": github_app.connected(),
            "can_comment": can_comment,
            "created": previews.created_count(found),
        },
    )


# ---------------------------------------------------------------- moving a whole project to another server


def _move_resource(doc: dict[str, Any]) -> dict[str, Any]:
    shown = {key: doc.get(key) for key in ("id", "project", "source", "target", "state", "error", "actor")}
    shown["start_at"] = iso(doc["start_at"]) if doc.get("start_at") else None
    shown["steps"] = [
        {key: step.get(key) for key in ("instance", "stage", "state", "error")}
        for step in doc.get("steps", [])
        if access.sees_instance(g.user, str(step["instance"]))
    ]
    return shown


def _refuse_move(error: project_move.MoveError) -> None:
    log("project move refused", detail=error.message[:300], ok=False)
    abort(error.status, error.message)


@blueprint.get("/projects/<project_id>/move")
def list_moves(project_id: str) -> Response:
    _project(project_id, "instances.move")
    from sudoo.config import settings
    from sudoo.premium import servers

    where = sorted({servers.server_of(n) for n in projects.instances(project_id)})
    meta = {
        "enabled": bool(settings.project_move),
        "servers": servers.choices(),  # where a project may go (the main server first)
        "current": where,  # the servers its instances run on now (more than one: it cannot be moved)
        "max_instances": int(settings.project_move_max_instances),
    }
    return ok([_move_resource(doc) for doc in project_move.of_project(project_id)[:20]], meta=meta)


@blueprint.post("/projects/<project_id>/move")
def plan_move(project_id: str) -> Response:
    _project(project_id, "instances.move")
    from sudoo.web.security import refuse_without_premium

    refuse_without_premium("servers", f"moving project {project_id} to another server")
    values = check.body()
    server = values.get("server")
    if not isinstance(server, str) or not server:
        abort(400, '"server" is the server to move to.')
    from sudoo.instances import cutover, stages, store

    for name in projects.instances(project_id):
        if (
            store.exists(name)
            and stages.is_production(store.read_env(name))
            and (held := cutover.refusal(name, "move"))
        ):
            abort(409, held)
    try:
        doc = project_move.request(
            project_id, server, g.user["name"], values.get("when"), values.get("confirm_production") is True
        )
    except project_move.MoveError as error:
        _refuse_move(error)
    log("project move planned", detail=f"{project_id} to {server}")
    return ok(_move_resource(doc), status=202)


@blueprint.post("/projects/<project_id>/move/<move_id>/cancel")
def cancel_move(project_id: str, move_id: str) -> Response:
    _project(project_id, "instances.move")
    found = project_move.get(move_id)
    if found is None or found.get("project") != project_id:
        abort(404, "There is no such move.")
    try:
        doc = project_move.cancel(move_id, g.user["name"])
    except project_move.MoveError as error:
        _refuse_move(error)
    return ok(_move_resource(doc))


@blueprint.post("/projects/<project_id>/move/<move_id>/back")
def move_back(project_id: str, move_id: str) -> Response:
    _project(project_id, "instances.move")
    found = project_move.get(move_id)
    if found is None or found.get("project") != project_id:
        abort(404, "There is no such move.")
    from sudoo.web.security import refuse_without_premium

    refuse_without_premium("servers", f"moving project {project_id} back")
    try:
        doc = project_move.move_back(move_id, g.user["name"])
    except project_move.MoveError as error:
        _refuse_move(error)
    return ok(_move_resource(doc), status=202)


_CHANGING = ("POST", "PUT", "PATCH", "DELETE")


@blueprint.before_app_request
def _refuse_changes_while_moving() -> None:
    """409 for every change to an instance or project whose project is being moved (a running move); reading and the
    move's own routes are not refused. Nothing here touches the instance move of the servers package."""
    if request.method not in _CHANGING or not project_move.any_running() or not getattr(g, "user", None):
        return
    parts = request.path.strip("/").split("/")
    if len(parts) < 4 or parts[:2] != ["api", "v1"]:
        return
    project_id: str | None
    if parts[2] == "projects" and not (len(parts) >= 5 and parts[4] == "move"):
        project_id = parts[3]
    elif parts[2] == "instances":
        from sudoo.premium import servers

        project_id = servers.env(parts[3]).get("PROJECT")
    else:
        return
    if project_id and project_move.moving(project_id):
        log("refused: change while the project moves", detail=request.path[:200], ok=False)
        abort(409, "This project is being moved to another server. Try again when the move is done.")
