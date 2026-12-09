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

import re
from typing import Any, NoReturn

from flask import Blueprint, Response, abort, g, request

from sudoo import projects
from sudoo.instances import imports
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
STEP_ACTIONS = ("file", "stage", "skip", "import", "recheck", "check", "pull")


def _move_project(project_id: str) -> dict[str, Any]:
    """The project, for a caller who may restore in it and run its move (projects.move)."""
    project = _project(project_id, PERMISSION)
    _refuse_unless("projects.move", project, "run the move from Odoo.sh of " + project_id)
    return project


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
            for key in (
                "branch",
                "instance",
                "stage",
                "version",
                "file",
                "state",
                "error",
                "health",
                "neutralize",
                "report",
            )
        }
        for step in doc.get("steps", [])
        if access.sees_branch(g.user, project, str(step["branch"]))
    ]
    return shown


def _refuse(error: move.MoveError) -> NoReturn:
    log("odoo.sh move refused", detail=error.message[:300], ok=False)
    abort(error.status, error.message)


def _mine(project_id: str, move_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    project = _move_project(project_id)
    found = move.get(move_id)
    if found is None or found.get("project") != project_id:
        abort(404, "There is no such move.")
    return project, found


@blueprint.get("/projects/<project_id>/odoosh-move")
def list_moves(project_id: str) -> Response:
    project = _move_project(project_id)
    return ok(
        [_resource(doc, project) for doc in move.of_project(project_id)[:20]], meta={"checklist": list(move.CHECKLIST)}
    )


@blueprint.post("/projects/<project_id>/odoosh-move")
def plan(project_id: str) -> Response:
    project = _move_project(project_id)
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
        elif action == "pull":
            doc = move.pull(move_id, branch, actor)
        elif action == "check":
            doc = move.check_file_report(move_id, branch, actor)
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


def _holder_upload(found: dict[str, Any], upload_id: str) -> dict[str, Any]:
    """An upload started under the move for a branch with no instance yet (or moved to its instance since)."""
    for candidate in [move.holder(found), *[str(s["instance"]) for s in found["steps"] if s["instance"]]]:
        meta = imports.get(upload_id, candidate, g.user["name"])
        if meta is not None:
            return meta
    abort(404, "This upload does not exist (any more). Upload the file again.")


@blueprint.post("/projects/<project_id>/odoosh-move/<move_id>/uploads")
def start_upload(project_id: str, move_id: str) -> Response:
    """{"branch", "file_name", "size"} -> 201: the upload (as for an instance), for a branch that has no instance yet.
    Send the pieces to .../uploads/<id>?offset= and then attach it with the step action "file"."""
    project, found = _mine(project_id, move_id)
    data = check.body()
    branch = _branch(check.text(data, "branch", max_length=255))
    if not any(s["branch"] == branch for s in found["steps"]) or not access.sees_branch(g.user, project, branch):
        abort(404, "This project has no such branch in the move.")
    _refuse_unless(PERMISSION, project, f"upload for {branch} in the Odoo.sh move of {project_id}", branch)
    size = data.get("size")
    if not isinstance(size, int) or isinstance(size, bool):
        abort(400, "The field 'size' must be a whole number of bytes.")
    try:
        meta = move.start_upload(move_id, g.user["name"], branch, check.text(data, "file_name", max_length=255), size)
    except move.MoveError as error:
        _refuse(error)
    log("odoo.sh move: upload started", detail=f"{project_id}, {branch}")
    return ok(imports.public(meta), status=201)


@blueprint.get("/projects/<project_id>/odoosh-move/<move_id>/uploads/<upload_id>")
def upload_status(project_id: str, move_id: str, upload_id: str) -> Response:
    project, found = _mine(project_id, move_id)
    _refuse_unless(PERMISSION, project, f"read an upload of the Odoo.sh move of {project_id}")
    return ok(imports.public(_holder_upload(found, upload_id)))


@blueprint.put("/projects/<project_id>/odoosh-move/<move_id>/uploads/<upload_id>")
def upload_piece(project_id: str, move_id: str, upload_id: str) -> Response:
    project, found = _mine(project_id, move_id)
    _refuse_unless(PERMISSION, project, f"upload to the Odoo.sh move of {project_id}")
    meta = _holder_upload(found, upload_id)
    if request.mimetype != "application/octet-stream":
        abort(415, "Send the piece as application/octet-stream.")
    raw = request.args.get("offset", "")
    if not re.fullmatch(r"[0-9]{1,15}", raw):
        abort(400, "'offset' must be a whole number.")
    try:
        meta = imports.append(meta, int(raw), request.get_data(cache=False))
    except imports.ImportProblem as problem:
        current = _holder_upload(found, upload_id)
        return ok({"detail": str(problem)}, status=409, meta={"received": current["received"]})
    return ok(imports.public(meta))


@blueprint.get("/projects/<project_id>/odoosh-move/<move_id>/missing-modules")
def missing_modules(project_id: str, move_id: str) -> Response:
    project, found = _mine(project_id, move_id)
    shown = dict(found)
    shown["steps"] = [s for s in found["steps"] if access.sees_branch(g.user, project, str(s["branch"]))]
    return ok(move.missing_modules(shown))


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
