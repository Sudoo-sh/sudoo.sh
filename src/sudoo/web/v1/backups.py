"""Backups: Odoo-format zips (dump.sql, the filestore and manifest.json), taken before deletions and on request.

GET    /api/v1/backups          backups, newest first, with the Odoo version and edition they are of;
                                ?instance=<name> those taken from that instance, ?project=<id> those of the
                                project's instances (the ones it has now)
GET    /api/v1/backups/keep-policy  what local retention keeps (instances/backup_retention.py): {"retention" (on
                                or off), "production" and "other": {"daily", "weekly", "monthly"}, "manual_days",
                                "safety_days": {"production", "other"}}
GET    /api/v1/backups/<file>   download the zip
DELETE /api/v1/backups/<file>   delete -> 204; a production instance's backup needs {"confirm_production": true} and
                                a fresh "Confirm it's you" check (403 "confirm_required" otherwise); 409 with "code"
                                "backup_newest" (the newest backup of its instance and database is never deleted by
                                hand) or "backup_too_new" (younger than BACKUP_DELETE_PROTECT_HOURS; with "hours" and
                                "deletable_at")

Each backup listed also says "production" (its instance is in production) and "delete_refusal" (None, or the code,
detail, hours and deletable_at a deletion would be refused with), so the web app can say so before asking.

All need backups.manage; a backup also needs it in the project and branch of the instance it was taken from
(projects/access.py), also once that instance is deleted (they are recorded in the backup's manifest): the backups
of a project or branch hidden from the caller are not listed, and those of a locked branch are only downloaded or
deleted by the people the lock allows. A backup of a deleted instance that does not say where it belonged (taken by
an earlier version) is only for those from whom nothing is hidden.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from flask import Blueprint, Response, abort, g, request, send_file
from werkzeug.exceptions import Conflict

from sudoo import projects
from sudoo.instances import backup_protection, backup_retention, backups, store
from sudoo.projects import access

from .. import credential_gate
from .. import validation as check
from ..security import log, refuse_unless, require
from .resources import backup_resource
from .responses import no_content, ok

blueprint = Blueprint("backups", __name__)


@blueprint.get("/backups")
@require("backups.manage")
def list_backups() -> Response:
    found = backups.all_backups()
    if request.args.get("instance"):
        name = check.instance_name(request.args["instance"])
        found = [b for b in found if b["instance"] == name]
    if request.args.get("project"):
        members = set(projects.instances(request.args["project"]))
        found = [b for b in found if b["instance"] in members]
    existing = {b["instance"] for b in found if store.exists(b["instance"])}
    hidden = existing - set(access.visible_instances(g.user, existing))
    if not access.sees_everything(g.user):  # project roles: backups only where the caller may manage them
        hidden |= {name for name in existing - hidden if not access.allowed_instance(g.user, "backups.manage", name)}
    shown = [b for b in found if b["instance"] not in hidden]
    newest = backup_protection.newest(backups.all_backups())
    return ok(
        [
            backup_resource(b)
            | {
                "production": backup_protection.production(b["instance"]),
                "delete_refusal": backup_protection.refusal(b, newest),
            }
            for b in shown
            if _orphan_refusal(b) is None
        ]
    )


@blueprint.get("/backups/keep-policy")
@require("backups.manage")
def keep_policy() -> Response:
    """The keep policy in numbers, for the Backups page to say in words."""
    return ok(backup_retention.policy())


def _owned(backup: Mapping[str, Any]) -> bool:
    """Whether the backup was taken from the instance of its name that exists now."""
    return store.exists(backup["instance"]) and backups.belongs_to(backup["instance"], dict(backup))


def _orphan_refusal(backup: Mapping[str, Any], permission: str = "backups.manage") -> tuple[int, str] | None:
    """Why the caller may not manage a backup that is not the own backup of an instance that exists now (its instance
    was deleted, maybe replaced by another of the same name), or None: the project and branch recorded in the backup
    ("scope" when given, as for a copy in backup storage) decide; a backup that recorded none (an earlier version's)
    is only for those from whom nothing is hidden. A backup of production stays one when its branch is deleted or changes
    its stage (access.stage_of_backup)."""
    if _owned(backup):
        return None
    missing = (404, "This backup does not exist.")
    recorded = backup["scope"] if "scope" in backup else backups.scope(backup["file"])
    if recorded is None:
        return None if access.sees_everything(g.user) else missing
    project_id, branch = recorded
    if not project_id:  # taken from an instance outside every project: the role decides
        return None
    project = projects.get(project_id)
    if project is None:  # its project was deleted since
        return None if access.sees_everything(g.user) else missing
    then = backup["stage"] if "stage" in backup else backups.stage(backup["file"])
    found = access.refusal(g.user, permission, project, branch or None, access.stage_of_backup(project, branch, then))
    return missing if found and found[0] == 404 else found


def refusal(backup: Mapping[str, Any], permission: str = "backups.manage") -> tuple[int, str] | None:
    """Why the caller may not use the backup with `permission`, or None: in its instance when it is that instance's
    own, else in the project and branch it recorded (as refuse_unusable)."""
    if _owned(backup):
        return access.instance_refusal(g.user, permission, backup["instance"])
    return _orphan_refusal(backup, permission)


def refuse_unusable(backup: Mapping[str, Any], what: str) -> None:
    """403/404 (audit-logged) unless the caller has backups.manage where the backup was taken: in its instance when
    it is that instance's own, else in the project and branch it recorded."""
    if _owned(backup):
        refuse_unless("backups.manage", what, instance=backup["instance"])
        return
    refused = _orphan_refusal(backup)
    if refused:
        log(f"refused: {what}", ok=False, detail=backup["file"])
        abort(*refused)


def _allowed_file(file_name: str, what: str) -> Path:
    """The backup's path, when the caller has backups.manage where it was taken (refuse_unusable)."""
    path = check.backup_file(file_name)
    found = next((b for b in backups.all_backups() if b["file"] == path.name), None)
    if found is not None:
        refuse_unusable(found, f"{what} backup {path.name}")
    return path


@blueprint.get("/backups/<file_name>")
@require("backups.manage")
def download(file_name: str) -> Response:
    path = _allowed_file(file_name, "download")
    log("backup downloaded", detail=path.name)
    return send_file(path, mimetype="application/zip", as_attachment=True, download_name=path.name)


class Protected(Conflict):
    """A 409 whose problem details say why the backup is kept (backup_protection.refusal)."""

    def __init__(self, problem: dict[str, Any]) -> None:
        super().__init__(str(problem["detail"]))
        self.problem = {k: v for k, v in problem.items() if k != "detail"}


def refuse_protected(backup: Mapping[str, Any], newest: set[str], what: str) -> None:
    """409 (audit-logged) when the backup may not be deleted by hand: the newest of its instance, or too new."""
    refused = backup_protection.refusal(backup, newest)
    if refused is not None:
        log(f"refused: {what} ({refused['code']})", instance=backup["instance"], ok=False, detail=backup["file"])
        raise Protected(refused)


def confirm_production_deletion(instance: str, what: str) -> None:
    """A backup of a production instance: "confirm_production": true, then a fresh "Confirm it's you" check of this
    session (web/credential_gate.py), as other production actions ask; never an API token."""
    data = check.body()
    if check.flag(data, "confirm_production") is not True:
        abort(
            400, f'{instance} is a production instance: confirm that you want to {what} ("confirm_production": true).'
        )
    credential_gate.confirmed(what, instance, data, password_sign_in=False)


@blueprint.delete("/backups/<file_name>")
@require("backups.manage")
def delete(file_name: str) -> Response:
    path = _allowed_file(file_name, "delete")
    everything = backups.all_backups()
    found = next((b for b in everything if b["file"] == path.name), None)
    if found is None or not path.exists():
        abort(404, "This backup does not exist.")
    refuse_protected(found, backup_protection.newest(everything), "delete backup")
    if backup_protection.production(found["instance"]):
        confirm_production_deletion(found["instance"], "delete this backup")
    path.unlink()
    log("backup deleted", instance=found["instance"], detail=path.name)
    return no_content()
