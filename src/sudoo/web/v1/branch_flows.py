"""Branch flows of a project: the merge review, the production branch switch and the production address.

    GET    /api/v1/projects/<id>/merge-review?source=&target=&refresh=
                                                     what merging source into target brings: {"source", "target"
                                                     (with its stage), "ahead", "behind", "commits", "files_changed",
                                                     "modules", "migrations", "mergeable" {"state" (clean, conflicts,
                                                     unknown, up_to_date), "conflicts"}, "target_build", "production",
                                                     "checklist" (a production target), "links" {"compare",
                                                     "pull_request" (pre-filled)}, "commands", "actions"
                                                     {"pull_request", "merge"}: {"available", "state", "message"},
                                                     "rollback"} (projects/merge_review.py)
    POST   /api/v1/projects/<id>/merge-review/pull-request
                                                     {"source", "target", "title"?, "body"?} -> 201 {"number", "url"}
                                                     (BRANCH_MERGE_PR_BY_PANEL; the App needs Pull requests: write)
    POST   /api/v1/projects/<id>/merge-review/merge  {"source", "target", "head_sha" (the reviewed commit),
                                                     "confirm_production"?} -> {"merged", "sha", "message"}
                                                     (BRANCH_MERGE_BY_PANEL; the App needs Contents: write; never into
                                                     production unless BRANCH_MERGE_PRODUCTION_ALLOWED)

    GET    /api/v1/projects/<id>/branches/<branch>/production-switch
                                                     "Use this branch for production": {"available", "reason", "branch",
                                                     "production" {"branch", "instance", "address"}, "checklist",
                                                     "maintenance", "warning", "default_branch" {"url", "steps"}}
    POST   /api/v1/projects/<id>/branches/<branch>/production-switch
                                                     {"confirm" (the project's name), "confirm_production": true,
                                                     "promote_anyway"?} -> 202 job on the production instance: backup
                                                     first, the branch's code, upgrade, start, rollback on failure
                                                     (projects/production_switch.py); 422 before anything changes when
                                                     the branch is not on GitHub, cannot be read, has a refused
                                                     submodule or modules of another Odoo version

Reading needs instances.view in both branches. A write needs instances.update in the target branch (the target
stage's update right); a production target also needs projects.manage in it, "confirm_production": true and the
"Confirm it's you" window (403 "confirm_required" otherwise). Every write and every refusal is audit-logged. The production switch needs
projects.manage in the branch and in production's branch, instances.update on the production instance, the
pre-promotion checklist without red items (or "promote_anyway", audit-logged), the typed name, "confirm_production"
and the "Confirm it's you" window.
"""

from __future__ import annotations

import json
import re
from typing import Any

from flask import Blueprint, Response, abort, g, request

from sudoo import projects
from sudoo.config import settings
from sudoo.core import events, jobs
from sudoo.instances import stages
from sudoo.limits import quotas
from sudoo.projects import access, address, merge_review, production_switch, promotion

from .. import credential_gate
from .. import validation as check
from ..security import log
from .projects import _branch, _project, _refuse_unless
from .responses import ok, problem

blueprint = Blueprint("branch_flows", __name__)
SHA_RE = re.compile(r"^[0-9a-f]{40}$")


def _visible(project: dict[str, Any], branch: str) -> str:
    branch = _branch(branch)
    if not access.sees_branch(g.user, project, branch):
        abort(404, "There is no such branch.")
    return branch


def _refused(error: merge_review.MergeError, what: str, project_id: str) -> Response:
    log(f"{what} refused ({error.status})", ok=False, detail=f"{project_id}: {error}"[:300])
    response = problem(error.status, str(error))
    if error.extra:
        response.set_data(json.dumps({**response.get_json(), **error.extra}))
    return response


def _may_write(project: dict[str, Any], target: str) -> bool:
    return access.refusal(g.user, "instances.update", project, target) is None


def _refuse_write(project: dict[str, Any], source: str, target: str, what: str, data: dict[str, Any]) -> None:
    """The target stage's update right; for production also projects.manage there, the confirmation and "Confirm
    it's you"."""
    _refuse_unless("instances.update", project, what, target)
    if merge_review.target_stage(project, target) != stages.PRODUCTION:
        return
    _refuse_unless("projects.manage", project, what, target)
    if check.flag(data, "confirm_production") is not True:
        abort(400, f'{target} is a production branch: confirm that it changes ("confirm_production": true).')
    credential_gate.confirmed(what, None, data, password_sign_in=False)


@blueprint.get("/projects/<project_id>/merge-review")
def read_review(project_id: str) -> Response:
    found = _project(project_id)
    source = _visible(found, request.args.get("source", ""))
    target = _visible(found, request.args.get("target", ""))
    try:
        result = merge_review.review(
            found, source, target, g.user, may=_may_write(found, target), refresh=request.args.get("refresh") == "1"
        )
    except merge_review.MergeError as error:
        abort(error.status, str(error))
    return ok(result)


def _pair(found: dict[str, Any], data: dict[str, Any]) -> tuple[str, str]:
    source = _visible(found, check.text(data, "source", max_length=200))
    target = _visible(found, check.text(data, "target", max_length=200))
    if source == target:
        abort(400, "Choose two different branches.")
    return source, target


@blueprint.post("/projects/<project_id>/merge-review/pull-request")
def open_pull_request(project_id: str) -> Response:
    found = _project(project_id)
    data = check.body()
    source, target = _pair(found, data)
    what = f"open a pull request of {project_id} {source} into {target}"
    _refuse_write(found, source, target, what, data)
    try:
        made = merge_review.pull_request(
            found, source, target, g.user["name"],
            check.text(data, "title", max_length=200), check.text(data, "body", max_length=4000),
        )  # fmt: skip
    except merge_review.MergeError as error:
        return _refused(error, "pull request from the merge review", project_id)
    log("pull request opened from the merge review", detail=f"{project_id} {source} -> {target}: #{made['number']}")
    return ok(made, 201)


@blueprint.post("/projects/<project_id>/merge-review/merge")
def merge_branches(project_id: str) -> Response:
    found = _project(project_id)
    data = check.body()
    source, target = _pair(found, data)
    head = check.text(data, "head_sha", max_length=40)
    if not SHA_RE.match(head):
        abort(400, "Send the reviewed commit of the source branch (head_sha, 40 hexadecimal characters).")
    what = f"merge {project_id} {source} into {target}"
    _refuse_write(found, source, target, what, data)
    try:
        done = merge_review.merge(found, source, target, g.user["name"], head)
    except merge_review.MergeError as error:
        return _refused(error, "merge from the merge review", project_id)
    log(
        "branches merged from the merge review" if done["merged"] else "merge from the merge review: nothing to merge",
        detail=f"{project_id} {source} ({head[:7]}) -> {target}: {done['sha'][:7]}",
    )
    return ok(done)


# ---------------------------------------------------------------- the production branch switch

REASONS = {
    "off": "Switching production to another branch is switched off (BRANCH_PRODUCTION_SWITCH).",
    "production_already": "This branch is a production branch already.",
    "no_production": "The project has no production instance to switch: move the branch into production instead.",
    "same_branch": "Production runs this branch already.",
    "busy": "Production is busy with another job. Try again when it has finished.",
}


@blueprint.get("/projects/<project_id>/branches/<path:branch>/production-switch")
def read_production_switch(project_id: str, branch: str) -> Response:
    found = _project(project_id)
    branch = _visible(found, branch)
    result = production_switch.offer(found, branch, g.user)
    result["may"] = access.refusal(g.user, "projects.manage", found, branch) is None
    result["reason_text"] = REASONS.get(result["reason"], "")
    return ok(result)


@blueprint.post("/projects/<project_id>/branches/<path:branch>/production-switch")
def start_production_switch(project_id: str, branch: str) -> Response:
    from . import instances as instances_api

    found = _project(project_id)
    branch = _visible(found, branch)
    what = f"use {project_id} {branch} for production"
    _refuse_unless("projects.manage", found, what, branch)
    data = check.body()
    plan = production_switch.offer(found, branch, g.user, deep=False)
    if not plan["available"]:
        log(f"refused: {what}", ok=False, detail=plan["reason"])
        abort(409, REASONS.get(plan["reason"], "This branch cannot be used for production now."))
    production, before = str(plan["production"]["instance"]), str(plan["production"]["branch"] or "")
    if before:
        _refuse_unless("projects.manage", found, what, before)
    denied = access.instance_refusal(g.user, "instances.update", production)
    if denied is not None:
        log(f"refused: {what}", instance=production, ok=False, detail=denied[1])
        abort(*denied)
    if check.text(data, "confirm", max_length=200) != found["name"]:
        abort(400, "Type the project's name exactly to confirm.")
    if check.flag(data, "confirm_production") is not True:
        abort(400, f'{production} is production: confirm that its code changes ("confirm_production": true).')
    instances_api.refuse_unlinked("switching production to another branch", f"{what} refused (panel not linked)")
    credential_gate.confirmed(what, production, data, password_sign_in=False)
    invalid = production_switch.branch_refusal(production, branch)  # before any backup, maintenance or stop
    if invalid:
        log(f"refused: {what} (branch check)", instance=production, ok=False, detail=invalid[:300])
        abort(422, invalid)
    checked = promotion.check(found, branch, g.user, merge=True)
    if checked["blocking"]:
        red = "; ".join(i["text"] for i in checked["items"] if i["status"] == promotion.BLOCKED)
        if check.flag(data, "promote_anyway") is not True:
            log(f"refused: {what} (promotion checklist)", ok=False, detail=red[:300])
            abort(409, f"The pre-promotion checklist has red items: {red} Fix them, or switch anyway "
                       '("promote_anyway": true).')  # fmt: skip
        log("promotion checklist overridden", detail=f"{project_id} {branch}: {red}"[:300])
    maintenance = bool(settings.branch_production_switch_maintenance)
    with quotas.LOCK, projects.LOCK:
        keep = projects.stays_production(project_id, before, without=production) if before else True
        refused = projects.production_refusal(found, branch, replacing=None if keep else before)
        if refused:
            log(f"refused: {what} (production branches)", ok=False, detail=refused)
            abort(409, refused)
        instances_api.refuse_busy(production, f"{production} is busy with another job. Try again when it has finished.")
        instances_api.admit_start(production, what)  # it stops and starts Odoo: it holds the running slot
        job = jobs.start(
            production, f"Use {branch} for production", "production-switch", production_switch.run,
            project_id, production, branch, g.user["name"], maintenance, user=g.user["name"], holds_slot=True,
        )  # fmt: skip
    log("production branch switch started", instance=production, detail=f"{project_id}: {before} -> {branch}")
    events.publish("project", project_id)
    return instances_api._accepted(job)


# ---------------------------------------------------------------- the production address


def _production_branch(found: dict[str, Any]) -> str | None:
    instance = address.production(found)
    return projects.branch_of(instance) or None if instance else None


@blueprint.get("/projects/<project_id>/address")
def read_address(project_id: str) -> Response:
    found = _project(project_id)
    result = address.offer(found)
    if result["instance"] and not access.sees_instance(g.user, result["instance"]):
        abort(404, "This project has no production instance that you may see.")
    result["may"] = access.refusal(g.user, "projects.manage", found, _production_branch(found)) is None
    return ok(result)


def _refuse_address(found: dict[str, Any], what: str) -> None:
    _refuse_unless("projects.manage", found, what, _production_branch(found))


@blueprint.post("/projects/<project_id>/address/check")
def check_address(project_id: str) -> Response:
    found = _project(project_id)
    _refuse_address(found, f"check a new production address of {project_id}")
    label = check.text(check.body(), "label", max_length=63)
    try:
        return ok(address.check(found, label))
    except address.AddressError as error:
        abort(error.status, str(error))


@blueprint.put("/projects/<project_id>/address")
def change_address(project_id: str) -> Response:
    found = _project(project_id)
    what = f"change the production address of {project_id}"
    _refuse_address(found, what)
    data = check.body()
    label = check.text(data, "label", max_length=63)
    if check.flag(data, "confirm_production") is not True:
        abort(400, 'This changes where production is reached: confirm it ("confirm_production": true).')
    credential_gate.confirmed(what, None, data, password_sign_in=False)
    try:
        result = address.rename(found, label, g.user["name"])
    except address.AddressError as error:
        log(f"refused: {what}", ok=False, detail=str(error)[:300])
        return problem(error.status, str(error), {"checks": error.checks})
    log("production address changed", detail=f"{project_id}: {result['old_address']} -> {result['address']}")
    events.publish("project", project_id)
    return ok(result)
