"""Deploy windows of a project, its stages and its branches (projects/deploy_windows.py): when pushes are applied, what
waits, "Apply now" and "Apply at".

    GET    /api/v1/projects/<id>/deploy-windows                       the project's and each stage's own policy, what
                                                                      applies, what waits on its branches and the
                                                                      deploy log
    PUT    /api/v1/projects/<id>/deploy-windows                       {"stage"?, "policy"?, "locked"?}: the project's
                                                                      own (or one stage's) policy; null inherits
    GET    /api/v1/projects/<id>/branches/<branch>/deploy-windows     the branch: its policy and where it comes from,
                                                                      open or not, the next opening, what waits
    PUT    /api/v1/projects/<id>/branches/<branch>/deploy-windows     {"policy"}: the branch's own (null inherits)
    POST   /api/v1/projects/<id>/branches/<branch>/deploy-windows/apply     {"reason"?}: apply now (202, the job)
    POST   /api/v1/projects/<id>/branches/<branch>/deploy-windows/schedule  {"at": ISO time, "reason"?}: apply at
    DELETE /api/v1/projects/<id>/branches/<branch>/deploy-windows/schedule  drop the scheduled update

Reading needs instances.view there; changing a policy projects.manage (a level that a lock above binds is refused,
400); applying and scheduling instances.update. While the window is closed (and for a time outside the windows)
applying also needs deploys.force and a reason (DEPLOY_FORCE_REQUIRES_REASON), and in production "Confirm it's you"
(403 "confirm_required"). Every change, force and schedule is audit-logged; a force tells the project's admins.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

from flask import Blueprint, Response, abort, g

from sudoo import projects
from sudoo.config import settings
from sudoo.core import events
from sudoo.instances import stages
from sudoo.projects import access, deploy_policy, deploy_windows

from .. import credential_gate
from .. import validation as check
from ..security import log
from .projects import _branch, _project, _refuse_unless
from .resources import job_resource
from .responses import PREFIX, iso, ok

blueprint = Blueprint("deploy_windows", __name__)

REASON_MAX = deploy_policy.REASON_MAX
FORCE = "deploys.force"


def _may(permission: str, project: Mapping[str, Any], branch: str | None = None) -> bool:
    return access.allowed(g.user, permission, project, branch)


def _log_entries(project: Mapping[str, Any], branch: str | None = None) -> list[dict[str, Any]]:
    found = []
    for entry in deploy_windows.log_of(str(project["id"])):
        if branch is not None and entry.get("branch") != branch:
            continue
        if not access.sees_branch(g.user, project, str(entry.get("branch") or "")):
            continue
        found.append({**entry, "at": deploy_windows.iso(entry.get("at"))})
    return found[:20]


def branch_view(project: Mapping[str, Any], branch: str) -> dict[str, Any]:
    by, at = deploy_windows.changed(project, branch)
    stage = projects.branch_stage(project, branch)
    return {
        "project": project["id"],
        "branch": branch,
        "stage": stage,
        **deploy_windows.branch_state(project, branch),
        "own": deploy_windows.branch_own(project, branch),
        "bound": deploy_windows.bound(project, "branch", stage).locked_by,
        "instances": deploy_windows.branch_instances(project, branch),
        "log": _log_entries(project, branch),
        "requires_reason": bool(settings.deploy_force_requires_reason),
        "can_change": _may("projects.manage", project, branch),
        "can_apply": _may("instances.update", project, branch),
        "can_force": _may(FORCE, project, branch),
        "changed_by": by,
        "changed_at": iso(at),
        "links": {"self": f"{PREFIX}/projects/{project['id']}/branches/{branch}/deploy-windows"},
    }


def project_view(project: Mapping[str, Any]) -> dict[str, Any]:
    own = deploy_windows.project_own(project)
    by, at = deploy_windows.changed(project)
    project_policy = deploy_windows._resolve(project, None, None)
    shown_stages = {}
    for stage in deploy_windows.STAGES:
        found = deploy_windows._resolve(project, stage, None)
        shown_stages[stage] = {
            **own["stages"][stage],
            **deploy_windows._describe(found.policy),
            "applies": found.policy,
            "source": found.source,
            "bound": deploy_windows.bound(project, "stage").locked_by,
        }
    waiting = [w for w in deploy_windows.waiting_in(project) if access.sees_branch(g.user, project, str(w["branch"]))]
    return {
        "project": project["id"],
        "own": {"policy": own["policy"], "locked": own["locked"]},
        **deploy_windows._describe(project_policy.policy),
        "applies": project_policy.policy,
        "source": project_policy.source,
        "stages": shown_stages,
        "waiting": waiting,
        "log": _log_entries(project),
        "server": {
            "enabled": bool(settings.deploy_windows_enabled),
            "timezone": str(settings.deploy_window_timezone or settings.timezone),
            "requires_reason": bool(settings.deploy_force_requires_reason),
        },
        "can_change": _may("projects.manage", project),
        "changed_by": by,
        "changed_at": iso(at),
        "links": {"self": f"{PREFIX}/projects/{project['id']}/deploy-windows"},
    }


def _policy(data: Mapping[str, Any]) -> deploy_policy.Policy | None:
    if data.get("policy") is None:
        return None
    try:
        return deploy_policy.clean(data["policy"])
    except ValueError as error:
        abort(400, str(error))


def _refuse_locked(found: deploy_windows.Resolved, what: str) -> None:
    if found.locked_by is None:
        return
    who = "the project" if found.locked_by == "project" else "the stage"
    log("deploy windows refused", ok=False, detail=f"{what}: locked by {who}")
    abort(400, f"The deploy windows here are locked by {who}: change them there, or unlock them first.")


def _summary(policy: deploy_policy.Policy | None) -> str:
    if policy is None:
        return "inherit"
    return f"{len(policy['windows'])} window(s), {len(policy['freezes'])} freeze(s), {policy['timezone'] or 'server'}"


@blueprint.get("/projects/<project_id>/deploy-windows")
def read_project(project_id: str) -> Response:
    return ok(project_view(_project(project_id)))


@blueprint.put("/projects/<project_id>/deploy-windows")
def change_project(project_id: str) -> Response:
    found = _project(project_id)
    _refuse_unless("projects.manage", found, f"change the deploy windows of {project_id}")
    data = check.body()
    unknown = sorted(set(data) - {"stage", "policy", "locked"})
    if unknown or not (set(data) & {"policy", "locked"}):
        abort(400, "Send policy and/or locked, and stage for one stage's.")
    values: dict[str, Any] = {}
    if "policy" in data:
        values["policy"] = _policy(data)
    if "locked" in data:
        if not isinstance(data["locked"], bool):
            abort(400, "locked: true or false.")
        values["locked"] = data["locked"]
    stage = data.get("stage")
    if stage is not None and stage not in deploy_windows.STAGES:
        abort(400, f"stage: one of {', '.join(deploy_windows.STAGES)}.")
    with projects.LOCK:
        current = projects.get(project_id) or found
        if stage is not None:
            _refuse_locked(deploy_windows.bound(current, "stage"), f"{project_id} {stage}")
            deploy_windows.change_stage(project_id, str(stage), values, g.user["name"])
        else:
            deploy_windows.change_project(project_id, values, g.user["name"])
    where = f"{project_id} {stage}" if stage else project_id
    log("deploy windows changed", detail=f"{where}: {_summary(values.get('policy'))}"
        + (f", locked={values['locked']}" if "locked" in values else ""))  # fmt: skip
    events.publish("project", project_id)
    return ok(project_view(projects.get(project_id) or found))


@blueprint.get("/projects/<project_id>/branches/<path:branch>/deploy-windows")
def read_branch(project_id: str, branch: str) -> Response:
    found = _project(project_id)
    branch = _branch(branch)
    _refuse_unless("instances.view", found, f"deploy windows of {project_id} {branch}", branch)
    return ok(branch_view(found, branch))


@blueprint.put("/projects/<project_id>/branches/<path:branch>/deploy-windows")
def change_branch(project_id: str, branch: str) -> Response:
    found = _project(project_id)
    branch = _branch(branch)
    _refuse_unless("projects.manage", found, f"change the deploy windows of {project_id} {branch}", branch)
    data = check.body()
    if set(data) != {"policy"}:
        abort(400, "Send the branch's policy, or null to inherit.")
    policy = _policy(data)
    with projects.LOCK:
        current = projects.get(project_id) or found
        _refuse_locked(deploy_windows.bound(current, "branch", projects.branch_stage(current, branch)),
                       f"{project_id} {branch}")  # fmt: skip
        deploy_windows.change_branch(project_id, branch, {"policy": policy}, g.user["name"])
    log("deploy windows changed", detail=f"{project_id} {branch}: {_summary(policy)}")
    events.publish("project", project_id)
    return ok(branch_view(projects.get(project_id) or found, branch))


# ---------------------------------------------------------------- applying


def _reason(data: Mapping[str, Any], required: bool) -> str:
    raw = data.get("reason")
    reason = raw.strip() if isinstance(raw, str) else ""
    if raw is not None and not isinstance(raw, str):
        abort(400, "reason: text.")
    if len(reason) > REASON_MAX or any(ord(c) < 32 or ord(c) == 127 for c in reason):
        abort(400, f"reason: at most {REASON_MAX} characters on one line.")
    if required and not reason and settings.deploy_force_requires_reason:
        abort(400, "reason: say why it cannot wait for the deploy window.")
    return reason


def _refuse_force(project: Mapping[str, Any], branch: str, data: Mapping[str, Any], what: str) -> None:
    """deploys.force in the branch, and for production a fresh "Confirm it's you"."""
    _refuse_unless(FORCE, project, what, branch)
    if projects.branch_stage(project, branch) == stages.PRODUCTION:
        credential_gate.confirmed(what, None, dict(data), password_sign_in=False)


@blueprint.post("/projects/<project_id>/branches/<path:branch>/deploy-windows/apply")
def apply_now(project_id: str, branch: str) -> Response:
    found = _project(project_id)
    branch = _branch(branch)
    what = f"apply the update of {project_id} {branch} now"
    _refuse_unless("instances.update", found, what, branch)
    data = check.body()
    names = deploy_windows.branch_instances(found, branch)
    if not names:
        abort(409, f"{branch} has no instance to update.")
    state = deploy_windows.branch_state(found, branch)
    forced = not state["open"]
    reason = _reason(data, required=forced)
    if forced:
        _refuse_force(found, branch, data, what)
    started = []
    for name in names:
        job, refused = deploy_windows.apply(name, "forced" if forced else "now", g.user["name"], reason)
        if job is not None:
            started.append(job)
            log(TITLE_FORCED if forced else "update applied now", instance=name, detail=reason[:200] or None)
        elif refused:
            abort(409, refused)
    if not started:
        abort(409, f"{names[0]} is busy with another job. Try again when it has finished.")
    if forced:
        deploy_windows.notify_forced(found, branch, [j.instance for j in started], g.user["name"], reason)
    events.publish("project", project_id)
    response = ok(job_resource(started[0]), status=202)
    response.headers["Location"] = f"{PREFIX}/jobs/{started[0].id}"
    return response


TITLE_FORCED = "update forced outside the deploy window"


def _moment(value: Any) -> datetime:
    if not isinstance(value, str):
        abort(400, "at: a date and time such as 2026-12-15T22:00:00Z.")
    try:
        found = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        abort(400, "at: a date and time such as 2026-12-15T22:00:00Z.")
    if found.tzinfo is None:
        abort(400, "at: give the time zone (Z for UTC, or an offset such as +02:00).")
    return found.astimezone(UTC).replace(second=0, microsecond=0)


@blueprint.post("/projects/<project_id>/branches/<path:branch>/deploy-windows/schedule")
def schedule(project_id: str, branch: str) -> Response:
    found = _project(project_id)
    branch = _branch(branch)
    what = f"schedule the update of {project_id} {branch}"
    _refuse_unless("instances.update", found, what, branch)
    data = check.body()
    at = _moment(data.get("at"))
    current = deploy_windows.now()
    if at <= current or at > current + timedelta(days=deploy_policy.HORIZON_DAYS):
        abort(400, f"at: a time in the future, within {deploy_policy.HORIZON_DAYS} days.")
    policy = deploy_windows.resolved(found, branch).policy
    outside = (
        bool(settings.deploy_windows_enabled)
        and deploy_policy.restricted(policy)
        and not deploy_policy.state_at(policy, deploy_windows.zone_for(policy), at)["open"]
    )
    reason = _reason(data, required=outside)
    if outside:
        _refuse_force(found, branch, data, what)
    try:
        names = deploy_windows.schedule(found, branch, at, g.user["name"], reason, outside)
    except ValueError as error:
        abort(409, str(error))
    for name in names:
        log("update scheduled" + (" outside the deploy window" if outside else ""), instance=name,
            detail=f"{deploy_windows.iso(at)}" + (f": {reason[:200]}" if reason else ""))  # fmt: skip
    if outside:
        deploy_windows.notify_forced(found, branch, names, g.user["name"], f"scheduled {deploy_windows.iso(at)}: "
                                     f"{reason}")  # fmt: skip
    events.publish("project", project_id)
    return ok(branch_view(projects.get(project_id) or found, branch))


@blueprint.delete("/projects/<project_id>/branches/<path:branch>/deploy-windows/schedule")
def cancel(project_id: str, branch: str) -> Response:
    found = _project(project_id)
    branch = _branch(branch)
    _refuse_unless("instances.update", found, f"cancel the scheduled update of {project_id} {branch}", branch)
    for name in deploy_windows.cancel_schedule(found, branch):
        log("scheduled update cancelled", instance=name)
    events.publish("project", project_id)
    return ok(branch_view(projects.get(project_id) or found, branch))
