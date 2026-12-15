"""Personal data masked in copies (instances/masking.py).

    GET /api/v1/projects/<id>/masking     whether copies of the project are masked, its own choice, its rules and
                                          the standard rules (instances.view in the project)
    PUT /api/v1/projects/<id>/masking     {"mask"?: true | false | null (follow the server), "rules"?: [{"model",
                                          "field", "kind"}]} (projects.manage in the project; audit-logged)
    GET /api/v1/instances/<name>/masking  the report of the last copy masked into the instance, or null
                                          (instances.view)
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from flask import Blueprint, Response, abort

from sudoo import projects
from sudoo.config import settings
from sudoo.instances import masking

from .. import validation as check
from ..security import log, require
from . import instances as instances_api
from .responses import iso, ok

blueprint = Blueprint("masking", __name__)


def project_view(project: Mapping[str, Any]) -> dict[str, Any]:
    own = (project.get("options") or {}).get("mask_personal_data")
    return {
        "enabled": masking.option_of(project),
        "own": own if isinstance(own, bool) else None,
        "server": bool(settings.staging_mask_personal_data),
        "rules": masking.own_rules(project),
        "defaults": [dict(r) for r in masking.DEFAULT_RULES],
        "kinds": [*masking.KINDS, masking.KEEP],
        "rules_max": int(settings.staging_mask_rules_max),
    }


def register(projects_blueprint: Blueprint, _project: Callable[..., Mapping[str, Any]]) -> None:
    @projects_blueprint.get("/projects/<project_id>/masking")
    def read_masking(project_id: str) -> Response:
        return ok(project_view(_project(project_id)))

    @projects_blueprint.put("/projects/<project_id>/masking")
    def change_masking(project_id: str) -> Response:
        found = _project(project_id, "projects.manage")
        data = check.body()
        if "mask" in data:
            mask = data["mask"]
            if mask is not None and not isinstance(mask, bool):
                abort(400, '"mask" is true, false or null (follow the server).')
            projects.change(project_id, lambda p: {**p, "options": {**(p.get("options") or {}),
                                                                    "mask_personal_data": mask}})  # fmt: skip
        if "rules" in data:
            try:
                masking.save_rules(project_id, data["rules"])
            except masking.MaskingError as error:
                abort(400, str(error))
        changed = projects.get(project_id) or found
        view = project_view(changed)
        log("masking of copies changed", detail=f"{project_id}: mask {view['own']}, {len(view['rules'])} own rules")
        return ok(view)


@blueprint.get("/instances/<name>/masking")
@require("instances.view")
def instance_report(name: str) -> Response:
    instances_api.existing(name)
    found = masking.report(name)
    return ok({**found, "at": iso(found.get("at"))} if found else None)
