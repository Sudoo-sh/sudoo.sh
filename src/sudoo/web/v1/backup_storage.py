"""Backup storage (backup_storage/): where copies of backups are also kept, and the copies each destination holds.

GET    /api/v1/backup-storage                              the destinations chosen (BACKUP_STORAGE), each with its
                                                           label and last copy; whether the plan includes them
                                                           ("entitled"), encryption, the bandwidth limit, the kinds
                                                           copied, and the destinations this panel can use
POST   /api/v1/backup-storage/<dest>/test                  write, list, read back and delete a small file:
                                                           {"ok", "steps", "error", "reason": "full"|"unreachable"|
                                                           "error"|null}
GET    /api/v1/backup-storage/<dest>/copies                the copies it holds, newest first; ?instance=<name>
POST   /api/v1/backup-storage/<dest>/copies/<file>/verify  download it, check its SHA-256 and that it decrypts:
                                                           {"ok", "sha256", "size", "error", "reason"}
DELETE /api/v1/backup-storage/<dest>/copies/<file>         delete the copy and its checksum -> 204

Restoring a copy is the instance action "restore-from-storage" (web/v1/instances.py): {"destination", "file"}, with
the rights and confirmation of any restore, plus offsite.restore.

Reading needs backups.manage, and only shows copies of instances the caller may manage backups of (a deleted
instance's copies only to those from whom nothing is hidden); testing needs offsite.configure, deleting
offsite.delete. Everything but the first call needs the plan's off-site backups (403 otherwise). Tests, failed
checks and deletions are audit-logged.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, Response, abort, g, request

from sudoo import backup_storage
from sudoo.backup_storage import DestinationError
from sudoo.config import settings
from sudoo.instances import backups, store
from sudoo.projects import access

from .. import validation as check
from ..security import log, refuse_unless, refuse_without_feature, require
from .responses import iso, no_content, ok

blueprint = Blueprint("backup_storage", __name__)


def _destination(name: str) -> str:
    if name not in backup_storage.configured():
        abort(404, "That backup storage destination is not set up (BACKUP_STORAGE).")
    return name


def _file(file: str) -> str:
    if not backups.FILE_RE.match(file or ""):
        abort(400, "That is not the name of a backup.")
    return file


def _last(name: str) -> dict[str, Any] | None:
    found = backup_storage.last(name)
    if not found:
        return None
    return {k: found.get(k) for k in ("ok", "file", "instance", "error", "reason")} | {"at": iso(found.get("at"))}


@blueprint.get("/backup-storage")
@require("backups.manage")
def overview() -> Response:
    return ok(
        {
            "entitled": backup_storage.entitled(),
            "encrypt": settings.backup_storage_encrypt,
            "bandwidth_kbps": settings.backup_storage_bandwidth_kbps,
            "kinds": backup_storage.kinds(),
            "keep_days": settings.backup_storage_keep_days,
            "destinations": [
                {"name": name, "label": backup_storage.label(name), "last": _last(name)}
                for name in backup_storage.configured()
            ],
            "available": backup_storage.available(),
        }
    )


def _visible(found: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The copies of instances the caller may manage backups of; those of deleted instances only for those who see
    everything."""
    if access.sees_everything(g.user):
        return found
    names = {c["instance"] for c in found}
    existing = {name for name in names if store.exists(name)}
    shown = set(access.visible_instances(g.user, existing))
    shown = {name for name in shown if access.allowed_instance(g.user, "backups.manage", name)}
    return [c for c in found if c["instance"] in shown]


def _refuse_unseen(file: str) -> None:
    instance = file.split("__", 1)[0]
    if not _visible([{"instance": instance}]):
        abort(404, "There is no such copy.")


@blueprint.post("/backup-storage/<name>/test")
@require("offsite.configure")
def test(name: str) -> Response:
    name = _destination(name)
    refuse_without_feature("offsite_backups", "test backup storage")
    try:
        steps = backup_storage.test(name)
    except DestinationError as error:
        log("backup storage test failed", ok=False, detail=f"{name}: {error}"[:300])
        return ok({"ok": False, "steps": [], "error": str(error), "reason": backup_storage.reason(error)})
    log("backup storage tested", detail=name)
    return ok({"ok": True, "steps": steps, "error": None, "reason": None})


@blueprint.get("/backup-storage/<name>/copies")
@require("backups.manage")
def list_copies(name: str) -> Response:
    name = _destination(name)
    refuse_without_feature("offsite_backups", "list backup copies")
    instance = check.instance_name(request.args["instance"]) if request.args.get("instance") else None
    try:
        found = backup_storage.copies(name, instance)
    except DestinationError as error:
        abort(502, str(error))
    return ok(
        [
            {
                "file": c["file"],
                "instance": c["instance"],
                "database": c["db"],
                "kind": c["kind"],
                "size_bytes": c["size"],
                "created_at": iso(c["created"]),
                "encrypted": c["encrypted"],
                "destination": name,
            }
            for c in _visible(found)
        ]
    )


@blueprint.post("/backup-storage/<name>/copies/<file>/verify")
@require("backups.manage")
def verify(name: str, file: str) -> Response:
    name, file = _destination(name), _file(file)
    refuse_without_feature("offsite_backups", "verify a backup copy")
    _refuse_unseen(file)
    try:
        found = backup_storage.verify(name, file)
    except DestinationError as error:
        log("backup copy check failed", ok=False, detail=f"{name}: {file}: {error}"[:300])
        return ok({"ok": False, "sha256": None, "size": None, "error": str(error),
                   "reason": backup_storage.reason(error)})  # fmt: skip
    return ok({"ok": True, "sha256": found["sha256"], "size": found["size"], "error": None, "reason": None})


@blueprint.delete("/backup-storage/<name>/copies/<file>")
@require("backups.manage")
def delete(name: str, file: str) -> Response:
    name, file = _destination(name), _file(file)
    refuse_without_feature("offsite_backups", "delete a backup copy")
    _refuse_unseen(file)
    instance = file.split("__", 1)[0]
    # the right in the copy's own project, not in any project; a deleted instance's copies are only seen (above) by
    # those who see everything, whose right is the panel's
    refuse_unless("offsite.delete", f"delete the copy {file}", instance=instance if store.exists(instance) else None)
    try:
        removed = backup_storage.delete(name, file)
    except DestinationError as error:
        abort(502, str(error))
    if not removed:
        abort(404, "There is no such copy.")
    log("backup copy deleted", detail=f"{name}: {file}")
    return no_content()
