"""Open Odoo settings of a project and of its branches (instances/open_odoo.py): who "Open Odoo" signs in as, and
what a production instance asks first.

    GET  /api/v1/projects/<id>/open-odoo                   the server's values, the project's own, what applies and
                                                           where it comes from, the bound a lock sets, and what the
                                                           caller may change
    PUT  /api/v1/projects/<id>/open-odoo                   {"default_user"?, "production_confirmation"?,
                                                           "production_confirmation_locked"?}: a value sets it, null
                                                           (or "") inherits the server's; keys left out are kept
    GET  /api/v1/projects/<id>/branches/<branch>/open-odoo the same for a branch (below the project)
    PUT  /api/v1/projects/<id>/branches/<branch>/open-odoo {"default_user"?, "production_confirmation"?}

Reading needs instances.view in the project (or branch); changing needs projects.manage there. The production values
(production_confirmation and its lock, and anything of a production branch) also need the production rights: as much
as reading production's Odoo passwords (instances.credentials in production; PRODUCTION_RIGHT). A value weaker than a lock
above it (the server's OPEN_PRODUCTION_CONFIRMATION_LOCKED, or the project's lock for its branches) is refused (400);
a stricter one is allowed. Every change is audit-logged with its old and new values.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from flask import Blueprint, Response, abort, g

from sudoo import layered, projects
from sudoo.core import events
from sudoo.instances import open_odoo, stages
from sudoo.projects import access

from .. import validation as check
from ..security import log
from .projects import _branch, _project, _refuse_unless
from .responses import PREFIX, iso, ok

blueprint = Blueprint("open_odoo", __name__)

PROJECT_KEYS = ("default_user", "production_confirmation", "production_confirmation_locked")
BRANCH_KEYS = ("default_user", "production_confirmation")
PRODUCTION_KEYS = ("production_confirmation", "production_confirmation_locked")
PRODUCTION_RIGHT = "instances.credentials"
"""Who may lower what production asks before Open Odoo signs in: someone who could read production's passwords."""


def _resolved(found: layered.Resolved) -> dict[str, Any]:
    return {"value": found.value, "source": found.source}


def _may(project: Mapping[str, Any], branch: str | None, production: bool = False) -> bool:
    if production:
        return access.allowed(g.user, PRODUCTION_RIGHT, project, branch, stages.PRODUCTION)
    return access.allowed(g.user, "projects.manage", project, branch)


def view(project: Mapping[str, Any], branch: str | None = None) -> dict[str, Any]:
    """What applies to the project (or branch), where each value comes from, and what the level may choose."""
    confirmation = open_odoo.production_confirmation(project, branch)
    bound = open_odoo.bound_for(project, "branch" if branch else "project")
    by, at = open_odoo.changed(project, branch)
    found: dict[str, Any] = {
        "project": project["id"],
        "server": open_odoo.server_values(),
        "own": open_odoo.branch_own(project, branch) if branch else open_odoo.project_own(project),
        "default_user": _resolved(open_odoo.default_user(project, branch)),
        "production_confirmation": {
            **_resolved(confirmation),
            "ignored": list(confirmation.ignored),
            "floor": bound.floor,
            "locked_by": bound.locked_by,
        },
        "order": list(open_odoo.ORDER),
        "can_change": _may(project, branch)
        and (not branch or projects.branch_stage(project, branch) != stages.PRODUCTION or _may(project, branch, True)),
        "can_change_production": _may(project, branch) and _may(project, branch, production=True),
        "changed_by": by,
        "changed_at": iso(at),
    }
    base = f"{PREFIX}/projects/{project['id']}"
    if branch:
        found |= {
            "branch": branch,
            "stage": projects.branch_stage(project, branch),
            "inherited": {
                "default_user": _resolved(open_odoo.default_user(project)),
                "production_confirmation": _resolved(open_odoo.production_confirmation(project)),
            },
            "links": {"self": f"{base}/branches/{branch}/open-odoo"},
        }
    else:
        found |= {
            "inherited": {
                "default_user": _resolved(open_odoo.default_user(None)),
                "production_confirmation": _resolved(open_odoo.production_confirmation(None)),
            },
            "links": {"self": f"{base}/open-odoo"},
        }
    return found


def _values(data: Mapping[str, Any], allowed: tuple[str, ...]) -> dict[str, Any]:
    unknown = sorted(set(data) - set(allowed))
    if unknown or not data:
        abort(
            400,
            f"Send one or more of: {', '.join(allowed)}" + (f" (unknown: {unknown[0][:40]!r})." if unknown else "."),
        )
    values: dict[str, Any] = {}
    try:
        if "default_user" in data:
            values["default_user"] = open_odoo.clean_login(data["default_user"])
        if "production_confirmation" in data:
            values["production_confirmation"] = open_odoo.clean_confirmation(data["production_confirmation"])
    except ValueError as error:
        abort(400, str(error))
    if "production_confirmation_locked" in data:
        if not isinstance(data["production_confirmation_locked"], bool):
            abort(400, "production_confirmation_locked: true or false.")
        values["production_confirmation_locked"] = data["production_confirmation_locked"]
    return values


def _refuse_production(project: Mapping[str, Any], branch: str | None, what: str) -> None:
    """Production values also need the production rights (403, audit-logged)."""
    found = access.refusal(g.user, PRODUCTION_RIGHT, project, branch, stages.PRODUCTION)
    if found is not None:
        log(f"refused: {what}", ok=False, detail=f"needs {PRODUCTION_RIGHT} in production")
        abort(found[0] if found[0] != 404 else 403, found[1])


def _refuse_weaker(value: str | None, bound: layered.Resolved) -> None:
    if value is None or layered.permitted(value, bound.floor, open_odoo.ORDER):
        return
    who = "the server's setting" if bound.locked_by == "server" else "the project"
    log("open odoo settings refused", ok=False, detail=f"{value} is weaker than {bound.floor}, locked by {who}")
    abort(
        400,
        f"production_confirmation: {who} requires at least {bound.floor} and locks it. Choose it or a stricter value.",
    )


def _audit(what: str, before: Mapping[str, Any], values: Mapping[str, Any]) -> None:
    changed = ", ".join(f"{key}={before.get(key)}->{values[key]}" for key in sorted(values))
    log("open odoo settings changed", detail=f"{what}: {changed}"[:300])


@blueprint.get("/projects/<project_id>/open-odoo")
def read_project(project_id: str) -> Response:
    return ok(view(_project(project_id)))


@blueprint.put("/projects/<project_id>/open-odoo")
def change_project(project_id: str) -> Response:
    found = _project(project_id)
    _refuse_unless("projects.manage", found, f"change the Open Odoo settings of {project_id}")
    values = _values(check.body(), PROJECT_KEYS)
    if set(values) & set(PRODUCTION_KEYS):
        _refuse_production(found, None, f"change the production Open Odoo settings of {project_id}")
    with projects.LOCK:
        current = projects.get(project_id) or found
        _refuse_weaker(values.get("production_confirmation"), open_odoo.bound_for(current, "project"))
        before = open_odoo.project_own(current)
        open_odoo.change_project(project_id, values, g.user["name"])
    _audit(project_id, before, values)
    events.publish("project", project_id)
    return ok(view(projects.get(project_id) or found))


@blueprint.get("/projects/<project_id>/branches/<path:branch>/open-odoo")
def read_branch(project_id: str, branch: str) -> Response:
    found = _project(project_id)
    branch = _branch(branch)
    _refuse_unless("instances.view", found, f"Open Odoo settings of {project_id} {branch}", branch)
    return ok(view(found, branch))


@blueprint.put("/projects/<project_id>/branches/<path:branch>/open-odoo")
def change_branch(project_id: str, branch: str) -> Response:
    found = _project(project_id)
    branch = _branch(branch)
    _refuse_unless("projects.manage", found, f"change the Open Odoo settings of {project_id} {branch}", branch)
    values = _values(check.body(), BRANCH_KEYS)
    if "production_confirmation" in values or projects.branch_stage(found, branch) == stages.PRODUCTION:
        _refuse_production(found, branch, f"change the production Open Odoo settings of {project_id} {branch}")
    with projects.LOCK:
        current = projects.get(project_id) or found
        _refuse_weaker(values.get("production_confirmation"), open_odoo.bound_for(current, "branch"))
        before = open_odoo.branch_own(current, branch)
        open_odoo.change_branch(project_id, branch, values, g.user["name"])
    _audit(f"{project_id} {branch}", before, values)
    events.publish("project", project_id)
    return ok(view(projects.get(project_id) or found, branch))
