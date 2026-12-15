"""Code checks of a project (checks/policy.py) and the results of a build's checks (checks/results.py).

    GET  /api/v1/projects/<id>/checks                  every check with the server's value, the project's own, the
                                                       lock, and per stage what applies and where it comes from; the
                                                       project's custom checks; whether the caller may change them
    PUT  /api/v1/projects/<id>/checks                  {"own"?: {check: "on" | "off" | null}, "stages"?: {stage:
                                                       {check: ...}}, "custom"?: [{"name", "command", "minutes"?}]}
    GET  /api/v1/projects/<id>/builds/<build>/checks   the build's checks: each one's status, seconds, summary and
                                                       output

Reading needs instances.view in the project (the build's branch for its results; the output also needs
instances.logs there, as a build's log lines do). Changing needs the project's admin rights (projects.access), or
projects.manage when CHECKS_FOR_MAINTAINERS is on; a refusal and every change are audit-logged. A check the server
locks (CHECKS_LOCKED) cannot be switched off (400). Checks only report in this version: "level" is "warning".
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from flask import Blueprint, Response, abort, g

from sudoo import projects
from sudoo.checks import policy, results
from sudoo.config import settings
from sudoo.core import events
from sudoo.projects import access, builds

from .. import validation as check
from ..security import log
from .projects import _project
from .responses import PREFIX, iso, ok

blueprint = Blueprint("checks", __name__)
OUTPUT_RIGHT = "instances.logs"


def _ids(text: str) -> list[str]:
    return [part.strip() for part in text.split(",") if part.strip()]


def view(project: Mapping[str, Any]) -> dict[str, Any]:
    found = policy.view(project)
    return found | {
        "project": project["id"],
        "level": "warning",
        "can_change": policy.may_change(g.user, project),
        "changed_at": iso(found["changed_at"]),
        "server": {
            "default": _ids(settings.checks_default),
            "stages": _ids(settings.checks_stages),
            "locked": _ids(settings.checks_locked),
            "for_maintainers": bool(settings.checks_for_maintainers),
            "fetch_network": bool(settings.checks_fetch_network),
        },
        "links": {"self": f"{PREFIX}/projects/{project['id']}/checks"},
    }


def _audit_detail(body: Mapping[str, Any]) -> str:
    parts = [f"own.{k}={v}" for k, v in sorted((body.get("own") or {}).items())]
    for stage, values in sorted((body.get("stages") or {}).items()):
        parts += [f"{stage}.{k}={v}" for k, v in sorted(values.items())]
    if "custom" in body:
        parts.append("custom: " + ", ".join(str(c.get("name")) for c in body["custom"]))
    return "; ".join(parts)


@blueprint.get("/projects/<project_id>/checks")
def read(project_id: str) -> Response:
    return ok(view(_project(project_id)))


@blueprint.put("/projects/<project_id>/checks")
def change(project_id: str) -> Response:
    found = _project(project_id)
    if not policy.may_change(g.user, found):
        who = "admins and maintainers" if settings.checks_for_maintainers else "admins"
        log(f"refused: change the code checks of {project_id}", ok=False, detail=f"needs the project's {who}")
        abort(403, f"Only the project's {who} may change its code checks.")
    body = check.body()
    with projects.LOCK:
        try:
            policy.change(project_id, body, g.user["name"])
        except policy.Refused as error:
            log("code checks refused", ok=False, detail=f"{project_id}: {error}"[:300])
            abort(400, str(error))
    log("code checks changed", detail=f"{project_id}: {_audit_detail(body)}"[:300])
    events.publish("project", project_id)
    return ok(view(projects.get(project_id) or found))


@blueprint.get("/projects/<project_id>/builds/<build_id>/checks")
def build_checks(project_id: str, build_id: str) -> Response:
    found = _project(project_id)
    entry = builds.find(build_id, project_id) if build_id.isalnum() and len(build_id) <= 40 else None
    if entry is None or not access.sees_branch(g.user, found, str(entry["branch"])):
        abort(404, "There is no such build in this project.")
    doc = results.read(build_id)
    if doc is None:
        return ok({"build": build_id, "status": "none", "summary": None, "results": []})
    logs = access.allowed(g.user, OUTPUT_RIGHT, found, str(entry["branch"]))
    shown = [
        {key: r.get(key) for key in ("id", "name", "kind", "status", "seconds", "summary", "output", "cut")}
        | ({} if logs else {"output": ""})
        for r in doc.get("results") or []
    ]
    return ok(
        {
            "build": build_id,
            "status": doc.get("status"),
            "stage": doc.get("stage"),
            "started_at": iso(doc.get("started_at")),
            "finished_at": iso(doc.get("finished_at")),
            "summary": results.summary(doc),
            "results": shown,
        }
    )
