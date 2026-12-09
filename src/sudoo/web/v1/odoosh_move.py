"""Guided move from Odoo.sh: the API of the stored move (projects/odoosh_move.py). Nothing here talks to Odoo.sh: the
person downloads one backup file per branch from their own Odoo.sh and uploads it with the usual import upload
(web/v1/imports.py, on the instance of the branch); the move attaches the finished upload to its branch.

    GET    /api/v1/projects/<id>/odoosh-move                the latest moves of the project, newest first; meta.checklist:
                                                            the keys of the cut-over checklist, in order
    POST   /api/v1/projects/<id>/odoosh-move                plan the move: one step per branch with an instance -> 201;
                                                            409 while another move of the project is active
    GET    /api/v1/projects/<id>/odoosh-move/<move>         one move; running imports are read and the health checks
                                                            of the finished ones run
    POST   /api/v1/projects/<id>/odoosh-move/<move>/step    {"branch", "action", ...}: "file" ("upload": the id of a
                                                            finished upload of the branch's instance), "stage" ("stage"),
                                                            "skip", "import" ("neutralize": true|false, optional; true by
                                                            default outside production, false in production), "recheck"
    POST   /api/v1/projects/<id>/odoosh-move/<move>/enterprise-check
    POST   /api/v1/projects/<id>/odoosh-move/<move>/confirm-production   {"confirm_stage": "production"} (typed)
    POST   /api/v1/projects/<id>/odoosh-move/<move>/checklist            {"item", "done"}
    POST   /api/v1/projects/<id>/odoosh-move/<move>/finish
    POST   /api/v1/projects/<id>/odoosh-move/<move>/cancel

The branch is in the body because branch names may contain slashes. Every call needs instances.restore in the project,
and in the branch for the steps on a branch (as the import itself does); a branch the caller does not see is left out
of what they read and is a 404 when named. Production is imported last, only after the typed confirmation.
"""

from __future__ import annotations

from typing import Any, NoReturn

from flask import Blueprint, Response, abort, g

from sudoo import projects
from sudoo.limits import quotas
from sudoo.projects import access
from sudoo.projects import odoosh_move as move

from .. import validation as check
from ..security import log
from .instances import admit_start
from .projects import _branch, _project, _refuse_unless
from .responses import iso, ok

blueprint = Blueprint("odoosh_move", __name__)

PERMISSION = "instances.restore"
STEP_ACTIONS = ("file", "stage", "skip", "import", "recheck")


def _resource(doc: dict[str, Any], project: dict[str, Any]) -> dict[str, Any]:
    shown = {
        key: doc.get(key) for key in ("id", "project", "state", "edition", "confirm_production", "checklist", "error")
    }
    shown["actor"] = doc.get("actor")
    shown["created"] = iso(doc["created"]) if doc.get("created") else None
    shown["enterprise"] = doc.get("enterprise")
    shown["steps"] = [
        {
            key: step.get(key)
            for key in ("branch", "instance", "stage", "version", "file", "state", "error", "health", "neutralize")
        }
        for step in doc.get("steps", [])
        if access.sees_branch(g.user, project, str(step["branch"]))
    ]
    return shown


def _refuse(error: move.MoveError) -> NoReturn:
    log("odoo.sh move refused", detail=error.message[:300], ok=False)
    abort(error.status, error.message)


def _mine(project_id: str, move_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    project = _project(project_id, PERMISSION)
    found = move.get(move_id)
    if found is None or found.get("project") != project_id:
        abort(404, "There is no such move.")
    return project, found


@blueprint.get("/projects/<project_id>/odoosh-move")
def list_moves(project_id: str) -> Response:
    project = _project(project_id, PERMISSION)
    return ok(
        [_resource(doc, project) for doc in move.of_project(project_id)[:20]], meta={"checklist": list(move.CHECKLIST)}
    )


@blueprint.post("/projects/<project_id>/odoosh-move")
def plan(project_id: str) -> Response:
    project = _project(project_id, PERMISSION)
    try:
        doc = move.start(project_id, g.user["name"])
    except move.MoveError as error:
        _refuse(error)
    log("odoo.sh move planned", detail=project_id)
    return ok(_resource(doc, project), status=201)


@blueprint.get("/projects/<project_id>/odoosh-move/<move_id>")
def read(project_id: str, move_id: str) -> Response:
    project, found = _mine(project_id, move_id)
    if found["state"] in move.ACTIVE:
        try:
            found = move.refresh(move_id)
        except move.MoveError as error:
            _refuse(error)
    return ok(_resource(found, project))


def _refuse_production(project: dict[str, Any], branch: str, what: str) -> None:
    """A branch that is, or becomes, production through the move needs what PUT /branches/<b>/stage needs: the right
    in production (instances.restore, judged at the production stage and not at the branch's current one), the right
    to change stages (projects.manage) and the production limits of the project and the plan."""
    for permission in (PERMISSION, "projects.manage"):
        refused = access.refusal(g.user, permission, project, branch, stage="production")
        if refused:
            log(f"refused: {what}", ok=False, detail=refused[1])
            abort(*refused)
    limit = projects.production_refusal(project, branch)
    if limit:
        log(f"refused: {what} (production branches)", ok=False, detail=limit)
        abort(409, limit)


@blueprint.post("/projects/<project_id>/odoosh-move/<move_id>/step")
def step(project_id: str, move_id: str) -> Response:
    project, found = _mine(project_id, move_id)
    data = check.body()
    branch = _branch(check.text(data, "branch", max_length=255))
    action = check.text(data, "action", max_length=20)
    if action not in STEP_ACTIONS:
        abort(400, "The action is one of: " + ", ".join(STEP_ACTIONS) + ".")
    if not any(s["branch"] == branch for s in found["steps"]) or not access.sees_branch(g.user, project, branch):
        abort(404, "This project has no such branch in the move.")
    stage = next(s["stage"] for s in found["steps"] if s["branch"] == branch)
    _refuse_unless(PERMISSION, project, f"{action} of {branch} in the Odoo.sh move of {project_id}", branch)
    actor = g.user["name"]
    try:
        if action == "file":
            doc = move.attach_file(move_id, branch, check.text(data, "upload", max_length=64), actor)
        elif action == "stage":
            new = check.text(data, "stage", max_length=20)
            if new == "production":  # moving a branch into production needs the right in production too
                _refuse_production(project, branch, f"make {branch} production in the Odoo.sh move")
            doc = move.set_stage(move_id, branch, new, actor)
        elif action == "skip":
            doc = move.skip(move_id, branch, actor)
        elif action == "recheck":
            doc = move.recheck(move_id, branch)
        else:
            if stage == "production":  # asked again right before the stage is written into the project
                _refuse_production(project, branch, f"import of {branch} as production in the Odoo.sh move")
            instance = next(s["instance"] for s in found["steps"] if s["branch"] == branch)
            neutralize = check.flag(data, "neutralize") if "neutralize" in data else None
            with quotas.LOCK:  # from the running-limit check until the import job holds its slot
                if instance:
                    admit_start(str(instance), f"database import into {instance} refused (running instances)")
                doc = move.import_branch(move_id, branch, actor, neutralize)
    except move.MoveError as error:
        _refuse(error)
    log(
        f"odoo.sh move: {action}" + (" (production)" if stage == "production" else ""), detail=f"{project_id}, {branch}"
    )
    return ok(_resource(doc, project))


@blueprint.post("/projects/<project_id>/odoosh-move/<move_id>/enterprise-check")
def enterprise(project_id: str, move_id: str) -> Response:
    project, _ = _mine(project_id, move_id)
    try:
        doc = move.check_enterprise(move_id)
    except move.MoveError as error:
        _refuse(error)
    return ok(_resource(doc, project))


@blueprint.post("/projects/<project_id>/odoosh-move/<move_id>/confirm-production")
def confirm_production(project_id: str, move_id: str) -> Response:
    project, _ = _mine(project_id, move_id)
    data = check.body()
    typed = check.text(data, "confirm_stage", max_length=20)
    try:
        doc = move.confirm_production(move_id, typed, g.user["name"])
    except move.MoveError as error:
        _refuse(error)
    return ok(_resource(doc, project))


@blueprint.post("/projects/<project_id>/odoosh-move/<move_id>/checklist")
def checklist(project_id: str, move_id: str) -> Response:
    project, _ = _mine(project_id, move_id)
    data = check.body()
    done = check.flag(data, "done", default=True)
    try:
        doc = move.tick(move_id, check.text(data, "item", max_length=40), done, g.user["name"])
    except move.MoveError as error:
        _refuse(error)
    return ok(_resource(doc, project))


@blueprint.post("/projects/<project_id>/odoosh-move/<move_id>/finish")
def finish(project_id: str, move_id: str) -> Response:
    project, _ = _mine(project_id, move_id)
    try:
        doc = move.finish(move_id, g.user["name"])
    except move.MoveError as error:
        _refuse(error)
    return ok(_resource(doc, project))


@blueprint.post("/projects/<project_id>/odoosh-move/<move_id>/cancel")
def cancel(project_id: str, move_id: str) -> Response:
    project, _ = _mine(project_id, move_id)
    try:
        doc = move.cancel(move_id, g.user["name"])
    except move.MoveError as error:
        _refuse(error)
    return ok(_resource(doc, project))
