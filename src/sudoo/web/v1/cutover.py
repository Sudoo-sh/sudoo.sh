"""The cutover checklist of a production instance's upgrade or move (instances/cutover.py).

    GET /api/v1/instances/<name>/cutover   {"mode" (CUTOVER_CHECKLIST), "steps", "valid_hours", "saved" (the last
                                           saved checklist or null), "missing"}
    PUT /api/v1/instances/<name>/cutover   {"operation": "upgrade"|"move", "ticked": {step: bool},
                                           "downtime_minutes": int|null, "notes"?} -> the same as GET

Reading needs instances.view; saving needs instances.upgrade (who may upgrade or move production) and is written to
the activity log. Only production instances have one; CUTOVER_CHECKLIST "off": 409.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, Response, abort, g

from sudoo.config import settings
from sudoo.instances import cutover, stages, store

from .. import validation as check
from ..security import log, require
from . import instances as instances_api
from .responses import ok

blueprint = Blueprint("cutover", __name__)


def _view(name: str) -> dict[str, Any]:
    saved = cutover.get(name)
    return {
        "mode": settings.cutover_checklist,
        "steps": cutover.steps(),
        "valid_hours": settings.cutover_checklist_valid_hours,
        "saved": saved,
        "missing": cutover.missing(saved) if saved else cutover.steps(),
    }


def _production(name: str) -> None:
    if not stages.is_production(store.read_env(instances_api.existing(name))):
        abort(409, "The cutover checklist is for production instances.")


@blueprint.get("/instances/<name>/cutover")
@require("instances.view")
def read(name: str) -> Response:
    instances_api.existing(name)
    return ok(_view(name))


@blueprint.put("/instances/<name>/cutover")
@require("instances.upgrade")
def save(name: str) -> Response:
    _production(name)
    if settings.cutover_checklist == "off":
        abort(409, "The cutover checklist is switched off on this panel (CUTOVER_CHECKLIST).")
    data = check.body()
    operation = check.one_of(check.text(data, "operation", max_length=20), cutover.OPERATIONS,
                             "The operation is upgrade or move.")  # fmt: skip
    ticked = data.get("ticked") or {}
    if not isinstance(ticked, dict) or not all(isinstance(v, bool) for v in ticked.values()):
        abort(400, "The field 'ticked' maps each step to true or false.")
    downtime = data.get("downtime_minutes")
    if downtime is not None and (not isinstance(downtime, int) or isinstance(downtime, bool)
                                 or not 0 <= downtime <= 10080):  # fmt: skip
        abort(400, "The downtime estimate is a whole number of minutes between 0 and 10080, or null.")
    notes = check.text(data, "notes", max_length=cutover.NOTES_MAX)
    doc = cutover.save(name, operation, ticked, downtime, notes, g.user["name"])
    done = [step for step, value in doc["ticked"].items() if value]
    log("cutover checklist saved", instance=name,
        detail=f"{operation}: {', '.join(done) or 'nothing'} ticked; downtime {downtime if downtime is not None else '?'}"
               f" min{'; complete' if doc['complete'] else ''}")  # fmt: skip
    return ok(_view(name))
