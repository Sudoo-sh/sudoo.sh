"""Updating the panel from the panel (panel_updates.py, Task 104). Super admins only (updates.manage).

    GET  /api/v1/updates                 this panel's version, the latest release known (version, class major, minor or
                                         patch, notes), the update planned for it, the rules in force and the history
    POST /api/v1/updates/check           Check now: read the latest release from UPDATE_RELEASE_SOURCE (409 while it is off)
    POST /api/v1/updates/plan            {"version", "mode": now|at|window, "start"?: ISO time}: plan the update. A major
                                         update is confirmed by this call; the standing rule never confirms one

The update itself runs as maintenance (windows, reminders, e-mails, the request file for `sudoo-install update`).
"""

from __future__ import annotations

from flask import Blueprint, Response, abort, g

from sudoo import maintenance, panel_updates

from .. import validation as check
from ..security import require
from .responses import ok

blueprint = Blueprint("updates", __name__)


@blueprint.get("/updates")
@require("updates.manage")
def show() -> Response:
    return ok(panel_updates.view())


@blueprint.post("/updates/check")
@require("updates.manage")
def check_now() -> Response:
    try:
        panel_updates.check_now()
    except panel_updates.UpdateError as error:
        abort(error.status, str(error))
    return ok(panel_updates.view())


@blueprint.post("/updates/plan")
@require("updates.manage")
def plan() -> Response:
    data = check.body()
    version = check.text(data, "version", max_length=32)
    mode = check.text(data, "mode", max_length=10)
    if not version:
        abort(400, "version: the version to update to.")
    start = None
    if mode == "at":
        try:
            start = maintenance.start_of({"earliest_start": 0, "deadline": 0}, None, data.get("start"))
        except maintenance.MaintenanceError as error:
            abort(error.status, str(error))
    try:
        panel_updates.propose(version, g.user["name"], mode or "", start=start)
    except panel_updates.UpdateError as error:
        abort(error.status, str(error))
    return ok(panel_updates.view())
