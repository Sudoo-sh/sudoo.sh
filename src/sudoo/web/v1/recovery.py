"""Recovery: the restore preview and capacity preflight (instances/restore_preview.py), and the restore tests that
verify production's backups (instances/restore_test.py).

    GET  /api/v1/instances/<name>/restore-preview?file=   what restoring the backup (the latest when no file is
                                                          named) replaces: {"backup", "current", "modules",
                                                          "preflight": {"ok", "reasons", "needed_bytes",
                                                          "free_disk_bytes", "free_memory_bytes", "min_memory_bytes",
                                                          "enforced"}}
    GET  /api/v1/instances/<name>/restore-tests           {"last_verified", "last", "every_days", "results"}
    POST /api/v1/instances/<name>/restore-tests           test production's latest backup now -> 202, the job

The preview needs instances.restore on the instance (and backups.manage for another instance's backup, as Restore).
Reading the tests needs instances.view; starting one needs instances.restore and is only for production instances.
The restore action itself (web/v1/instances.py) refuses with the preflight's reason while RESTORE_PREFLIGHT is on.
"""

from __future__ import annotations

from flask import Blueprint, Response, abort, g, request

from sudoo import projects
from sudoo.core import jobs
from sudoo.instances import backups, restore_preview, restore_test, stages, store

from .. import validation as check
from ..security import log, require
from . import instances as instances_api
from .responses import ok

blueprint = Blueprint("recovery", __name__)


@blueprint.get("/instances/<name>/restore-preview")
@require("instances.restore")
def preview(name: str) -> Response:
    instances_api.existing(name)
    file_name = check.text(dict(request.args), "file", max_length=200)
    if file_name:
        env = store.read_env(name)
        file_name = instances_api._usable_backup(file_name, env["ODOO_VERSION"], env.get("EDITION", "community"), name)
        chosen = next((b for b in backups.all_backups() if b["file"] == file_name), None)
    else:
        chosen = backups.latest(name)
    if chosen is None:
        abort(409, "This instance has no backup to restore.")
    return ok(restore_preview.preview(name, chosen))


@blueprint.get("/instances/<name>/restore-tests")
@require("instances.view")
def tests(name: str) -> Response:
    env = store.read_env(instances_api.existing(name))
    project = projects.get(env.get("PROJECT") or "") if env.get("PROJECT") else None
    return ok(restore_test.summary(name, project) | {"results": restore_test.results(name)[:10],
                                                      "production": stages.is_production(env)})  # fmt: skip


@blueprint.post("/instances/<name>/restore-tests")
@require("instances.restore")
def start_test(name: str) -> Response:
    env = store.read_env(instances_api.existing(name))
    if not stages.is_production(env):
        abort(409, "Restore tests are for production instances: their backups are the ones that must work.")
    if restore_test.latest_backup(name) is None:
        abort(409, f"{name} has no backup to test yet.")
    running = [j for j in list(jobs.JOBS.values()) if j.kind == restore_test.KIND
               and j.details.get("restore_test_of") == name and j.status == "running"]  # fmt: skip
    if running:
        return instances_api._accepted(running[0])
    try:
        job = restore_test.start(name, g.user["name"])
    except restore_test.Refused as error:
        abort(409, str(error))
    log("restore test started", instance=name, detail=job.instance)
    return instances_api._accepted(job)
