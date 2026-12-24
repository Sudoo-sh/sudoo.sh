"""Restore to a new instance (instances/restore_copy.py): a backup goes into a new instance; the instance it was taken
from is never touched.

    GET  /api/v1/instances/<name>/restore-to-new     what it would make: {"available", "reason", "name" (the suggested
                                                     name), "branch" (the instance's), "branches": [{"name", "stage",
                                                     "problem"}]} (the instance's branch first, then the project's
                                                     branches of the stages RESTORE_TO_NEW_STAGES names)
    POST /api/v1/instances/<name>/restore-to-new     {"file", "branch"?, "name"?, "confirm_production"?} -> 202,
                                                     Location: the new instance's creation job

Both need instances.restore on the instance. Creating also needs instances.create and instances.restore in the target
branch (projects/access.py: the project's roles, restricted branches and locks), and backups.manage for a backup that
is not the instance's own (as Restore). The new instance goes to the instance's own branch, or to a branch of its
project whose stage RESTORE_TO_NEW_STAGES names (development and staging by default). Into a production branch only
with "confirm_production": true and the right to restore there (a guard, not a setting: production data is never
replaced or added without both). It is created the usual way (web/v1/instances.py
_start_creation): the limits, the capacity checks, the production limits and the audit log apply, and the copied data
is neutralised. RESTORE_TO_NEW_INSTANCE off: 409.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from flask import Blueprint, Response, abort, g

from sudoo import frameworks, projects
from sudoo.config import settings
from sudoo.core import jobs
from sudoo.instances import restore_copy, stages, store
from sudoo.limits import quotas
from sudoo.projects import access, branches

from .. import validation as check
from ..security import log, require
from . import instances as instances_api
from .responses import ok

blueprint = Blueprint("restore_copy", __name__)

OFF = "Restore to a new instance is switched off on this panel (RESTORE_TO_NEW_INSTANCE)."


def _source(name: str) -> tuple[dict[str, str], dict[str, Any] | None, str | None]:
    """The instance's .env, its project (None: none) and why a restored copy cannot be made of it (or None)."""
    env = store.read_env(instances_api.existing(name))
    project = projects.get(env.get("PROJECT") or "")
    if not settings.restore_to_new_instance:
        return env, project, OFF
    if frameworks.id_of(env) != frameworks.DEFAULT:
        return (
            env,
            project,
            "A backup of this instance can only be restored into it: a new instance cannot start from it yet.",
        )
    if project is None:
        return env, None, "Only an instance of a project can be restored to a new instance."
    if projects.is_workspace(project):
        return env, project, "A Workspace's instance follows its order: restore its backups into it instead."
    return env, project, None


def _choices(env: Mapping[str, str], project: Mapping[str, Any]) -> list[dict[str, Any]]:
    current = env.get("GIT_BRANCH", "")
    if projects.is_plain(project):  # no branches: a new instance of plain Odoo in the same project and stage
        return [{"name": current, "stage": stages.of(env), "problem": None}]
    heads, _, _ = branches.heads(project)
    known = set(heads) | set(project.get("branches") or {})
    grouped = projects.by_branch(project["id"])
    found = restore_copy.branches(project, current, known, env["ODOO_VERSION"], grouped)
    found[0]["stage"] = stages.of(env)  # the instance's own stage, whatever its branch records
    # only the branches the caller may create in and restore into (hidden ones are left out)
    return [
        each
        for each in found
        if access.refusal(g.user, "instances.create", project, each["name"]) is None
        and access.refusal(g.user, "instances.restore", project, each["name"]) is None
    ]


@blueprint.get("/instances/<name>/restore-to-new")
@require("instances.restore")
def options(name: str) -> Response:
    env, project, reason = _source(name)
    choices = _choices(env, project) if project is not None and reason is None else []
    return ok(
        {
            "available": reason is None and bool(choices),
            "reason": reason,
            "name": restore_copy.suggested_name(name),
            "branch": env.get("GIT_BRANCH", ""),
            "branches": choices,
        }
    )


@blueprint.post("/instances/<name>/restore-to-new")
@require("instances.restore")
def restore_to_new(name: str) -> Response:
    env, project, reason = _source(name)
    if reason is not None or project is None:
        log("restore to a new instance refused", instance=name, ok=False, detail=reason or "")
        abort(409, reason or OFF)
    data = check.body()
    if instances_api.developer_token():
        instances_api.refuse_developer_token(f"restore {name} to a new instance", "only development instances, "
                                             "without a backup.")  # fmt: skip
    current = env.get("GIT_BRANCH", "")
    plain = projects.is_plain(project)
    branch = current if plain else check.branch(check.text(data, "branch", default=current) or current)
    version, edition = env["ODOO_VERSION"], env.get("EDITION", "community")
    if plain or branch == current:
        stage = stages.of(env)
    else:
        heads, _, error = branches.heads(project, refresh=True)
        if error:
            abort(502, error)
        if branch not in heads:
            abort(404, f"{project['repository']} has no branch {branch}.")
        found = restore_copy.branches(project, current, [branch], version, projects.by_branch(project["id"]))
        target = next((each for each in found if each["name"] == branch), None)
        if target is None:
            abort(400, f"{branch} is a {projects.branch_stage(project, branch)} branch: a backup goes into a new "
                       "instance of the instance's own branch, or of a branch whose stage RESTORE_TO_NEW_STAGES names "
                       f"({settings.restore_to_new_stages or 'none'}).")  # fmt: skip
        if target["problem"]:
            abort(409, target["problem"])
        stage = target["stage"]
    what = f"restore {name} to a new instance of {project['id']} {branch or '(plain)'}"
    instances_api._refuse_in_branch("instances.create", project, branch, what)
    instances_api._refuse_in_branch("instances.restore", project, branch, what)
    if stage == stages.PRODUCTION and check.flag(data, "confirm_production") is not True:
        abort(
            400,
            f"The new instance would be a production instance of {branch or project['name']}: confirm it "
            '("confirm_production": true).',
        )
    chosen = check.text(data, "file", max_length=200)
    if not chosen:
        abort(400, "Choose the backup to restore.")
    file = instances_api._usable_backup(chosen, version, edition, instance=name)
    custom = check.custom_name(check.text(data, "name", max_length=40)) or restore_copy.suggested_name(name)
    lifetime = projects.lifetime_days(project, stage)
    switches = {
        "delete_after_days": lifetime,
        "auto_pause": stage != stages.PRODUCTION and bool(stages.defaults(stage)["auto_pause"]),
        "install_modules": False,  # the backup's database has its modules
    }
    repo = "" if plain else f"https://github.com/{project['repository']}"
    with quotas.LOCK, projects.LOCK:  # the same locks, in the same order, as a new instance of a branch
        if projects.get(project["id"]) is None:
            abort(404, "This project was deleted.")
        key = instances_api.request_key("restore-to-new", data, name)
        if (same := jobs.same_request(key)) is not None:  # sent twice: the first one's creation, not a second one
            return instances_api._accepted(same)
        response = instances_api._start_creation(
            switches, repo, branch, version, edition, custom, file, stage, project=project["id"], request=key
        )
    log("Restore to a new instance", instance=name, detail=f"{file} -> {branch or project['id']} ({stage})")
    return response
