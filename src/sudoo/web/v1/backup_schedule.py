"""Backup schedule of a project and of its branches (instances/backup_schedule.py): how often their instances are
backed up automatically, daily or every N hours, more often only than the level above.

    GET  /api/v1/projects/<id>/backup-schedule                   the server's value per stage, the project's own,
                                                                 what applies to each stage and where it comes from
    PUT  /api/v1/projects/<id>/backup-schedule                   {"schedule": "daily"|"12h"|...|"1h"|null}: null
                                                                 inherits the server's
    GET  /api/v1/projects/<id>/branches/<branch>/backup-schedule the same for a branch (its stage), with the bound the
                                                                 levels above set ("floor")
    PUT  /api/v1/projects/<id>/branches/<branch>/backup-schedule {"schedule": ...}

Reading needs instances.view in the project (or branch); changing needs projects.manage there. A value that backs up
less often than the level above (the server's stage value, or the project's for its branches) is refused (400): a
lower level may only back up more often. Every change is audit-logged with its old and new values.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from flask import Blueprint, Response, abort, g

from sudoo import layered, projects
from sudoo.core import events
from sudoo.instances import backup_schedule, stages
from sudoo.projects import access

from .. import validation as check
from ..security import log
from .projects import _branch, _project, _refuse_unless
from .responses import PREFIX, iso, ok

blueprint = Blueprint("backup_schedule", __name__)


def _resolved(found: layered.Resolved) -> dict[str, Any]:
    return {"value": found.value, "source": found.source}


def project_floor() -> str:
    """The least frequent value a project may choose: the least frequent of the server's stage values (a project holds
    branches of every stage; for a stage whose server value is more frequent, that one still applies)."""
    return min((backup_schedule.server_value(s) for s in stages.STAGES), key=backup_schedule.ORDER.index)


def view(project: Mapping[str, Any], branch: str | None = None) -> dict[str, Any]:
    by, at = backup_schedule.changed(project, branch)
    base = f"{PREFIX}/projects/{project['id']}"
    found: dict[str, Any] = {
        "project": project["id"],
        "server": {stage: backup_schedule.server_value(stage) for stage in stages.STAGES},
        "own": backup_schedule.own(project, branch),
        "order": list(backup_schedule.ORDER),
        "can_change": access.allowed(g.user, "projects.manage", project, branch),
        "changed_by": by,
        "changed_at": iso(at),
    }
    if branch:
        stage = projects.branch_stage(project, branch)
        effective = backup_schedule.effective(stage, project, branch)
        found |= {
            "branch": branch,
            "stage": stage,
            "effective": _resolved(effective),
            "ignored": list(effective.ignored),
            "floor": backup_schedule.bound_for(project, "branch", stage).value,
            "daily_time": backup_schedule.daily_time(stage),
            "links": {"self": f"{base}/branches/{branch}/backup-schedule"},
        }
    else:
        found |= {
            "effective": {stage: _resolved(backup_schedule.effective(stage, project)) for stage in stages.STAGES},
            "floor": project_floor(),
            "links": {"self": f"{base}/backup-schedule"},
        }
    return found


def _value() -> str | None:
    data = check.body()
    if set(data) != {"schedule"}:
        abort(400, 'Send {"schedule": one of ' + ", ".join(backup_schedule.ORDER) + ", or null to inherit}.")
    try:
        return backup_schedule.clean(data["schedule"])
    except ValueError as error:
        abort(400, str(error))


def _refuse_less_often(value: str | None, floor: str, who: str) -> None:
    if value is None or layered.permitted(value, floor, backup_schedule.ORDER):
        return
    log("backup schedule refused", ok=False, detail=f"{value} is less often than {floor} ({who})")
    abort(400, f"schedule: {who} backs up {floor}; choose that or more often.")


@blueprint.get("/projects/<project_id>/backup-schedule")
def read_project(project_id: str) -> Response:
    return ok(view(_project(project_id)))


@blueprint.put("/projects/<project_id>/backup-schedule")
def change_project(project_id: str) -> Response:
    found = _project(project_id)
    _refuse_unless("projects.manage", found, f"change the backup schedule of {project_id}")
    value = _value()
    with projects.LOCK:
        current = projects.get(project_id) or found
        _refuse_less_often(value, project_floor(), "the server")
        before = backup_schedule.own(current)
        backup_schedule.change(project_id, None, value, g.user["name"])
    log("backup schedule changed", detail=f"{project_id}: {before}->{value}")
    events.publish("project", project_id)
    return ok(view(projects.get(project_id) or found))


@blueprint.get("/projects/<project_id>/branches/<path:branch>/backup-schedule")
def read_branch(project_id: str, branch: str) -> Response:
    found = _project(project_id)
    branch = _branch(branch)
    _refuse_unless("instances.view", found, f"backup schedule of {project_id} {branch}", branch)
    return ok(view(found, branch))


@blueprint.put("/projects/<project_id>/branches/<path:branch>/backup-schedule")
def change_branch(project_id: str, branch: str) -> Response:
    found = _project(project_id)
    branch = _branch(branch)
    _refuse_unless("projects.manage", found, f"change the backup schedule of {project_id} {branch}", branch)
    value = _value()
    with projects.LOCK:
        current = projects.get(project_id) or found
        stage = projects.branch_stage(current, branch)
        floor = backup_schedule.bound_for(current, "branch", stage).value
        _refuse_less_often(value, floor, "the project" if backup_schedule.own(current) else "the server")
        before = backup_schedule.own(current, branch)
        backup_schedule.change(project_id, branch, value, g.user["name"])
    log("backup schedule changed", detail=f"{project_id} {branch}: {before}->{value}")
    events.publish("project", project_id)
    return ok(view(projects.get(project_id) or found, branch))
