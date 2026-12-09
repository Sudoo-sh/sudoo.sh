"""Starter data: templates of the data a new instance's database starts with, and the rules of a project's stages and
branches about them (starter_data/).

    GET    /api/v1/starter-data                  every template (the built-in "sample" first), each with "ok" and its
                                                 problems; meta: the panel's policy and limits
    POST   /api/v1/starter-data                  {"name", "description"?, "demo"?, "language"?, "company"?,
                                                 "modules"?, "records"?, "versions"?,
                                                 "content"?: records_and_modules | modules_only,
                                                 "edition"?: "" | "enterprise"} -> 201; 400 with
                                                 meta.problems when it has problems
    POST   /api/v1/starter-data/validate         the same body: {"ok", "problems", "steps", "models"} (nothing kept)
    GET    /api/v1/starter-data/<id>             one template, with the rules that name it
    GET    /api/v1/starter-data/<id>/preview     what loading it does: {"ok", "problems", "steps", "models"}
    PATCH  /api/v1/starter-data/<id>             any of the fields, and "revision" (409 when changed meanwhile)
    DELETE /api/v1/starter-data/<id>             -> 204; 409 while a rule names it
    GET    /api/v1/projects/<id>/starter-data    the project's rules: per stage and per branch, and what applies
    PUT    /api/v1/projects/<id>/starter-data    {"stage" | "branch", "rule": {"policy", "template"?, "allowed"?}
                                                 or null (follow the stage, or the panel)}
    GET    /api/v1/projects/<id>/branches/<branch>/starter-data
                                                 what someone creating an instance of the branch may pick:
                                                 {"policy", "template", "choices", "source"}

Reading templates needs instances.view; making, changing and deleting them needs starter_data.manage. A project's
rules are read with instances.view and changed with projects.manage in the project (for a branch: in the branch); its
leads. STARTER_DATA_ENABLED off: 404 for everything but reading. Every change is audit-logged.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from flask import Blueprint, Response, abort, g

from sudoo import projects, starter_data
from sudoo.config import settings
from sudoo.core import events
from sudoo.instances import stages

from .. import validation as check
from ..security import log, require
from . import projects as projects_api
from .responses import PREFIX, created, iso, no_content, ok, problem

blueprint = Blueprint("starter_data", __name__)


def _enabled() -> None:
    if not settings.starter_data_enabled:
        abort(404, "Starter data is turned off on this panel (STARTER_DATA_ENABLED).")


def _meta() -> dict[str, Any]:
    return {
        "enabled": settings.starter_data_enabled,
        "policy": settings.starter_data_policy,
        "max_records": settings.starter_data_max_records,
        "max_templates": settings.starter_data_max_templates,
    }


def template_resource(template: Mapping[str, Any], used: bool = False) -> dict[str, Any]:
    shown = starter_data.preview(template)
    found = {
        "id": template["id"],
        "name": template["name"],
        "description": template.get("description") or "",
        "builtin": bool(template.get("builtin")),
        "demo": bool(template.get("demo")),
        "language": template.get("language") or "",
        "company": dict(template.get("company") or {}),
        "modules": list(template.get("modules") or []),
        "records": list(template.get("records") or []),
        "versions": list(template.get("versions") or []),
        "content": template.get("content") or "records_and_modules",
        "edition": template.get("edition") or "",
        "ok": shown["ok"],
        "problems": shown["problems"],
        "revision": int(template.get("revision") or 0),
        "created_at": iso(template.get("created_at")),
        "created_by": template.get("created_by"),
        "changed_at": iso(template.get("changed_at")),
        "changed_by": template.get("changed_by"),
        "links": {"self": f"{PREFIX}/starter-data/{template['id']}"},
    }
    if used:
        found["used_by"] = [] if template.get("builtin") else starter_data.users_of(str(template["id"]))
        found["rules"] = [
            {**rule, "changed_at": iso(rule["changed_at"])} for rule in starter_data.rules_naming(str(template["id"]))
        ]
    found["product"] = template.get("product") or None
    return found


def _template(template_id: str) -> dict[str, Any]:
    found = starter_data.get(template_id)
    if found is None:
        abort(404, "This template does not exist.")
    return found


def _refused(error: starter_data.StarterDataError, what: str) -> Response:
    """A refusal as problem details, with the template's problems ("problems": [{"where", "message"}]) when it has
    some, so the page can show each next to its field."""
    log(what, ok=False, detail=str(error)[:300])
    answer = problem(error.status, str(error))
    if error.problems:
        answer.set_data(json.dumps({**(answer.get_json() or {}), "problems": error.problems}))
    return answer


@blueprint.get("/starter-data")
@require("instances.view")
def list_templates() -> Response:
    return ok([template_resource(t) for t in starter_data.all_templates()], meta=_meta())


@blueprint.post("/starter-data/validate")
@require("instances.view")
def validate_template() -> Response:
    """Check a template (a draft not kept yet, or a changed copy) and say what loading it would do."""
    return ok(starter_data.preview(check.body()))


@blueprint.post("/starter-data")
@require("starter_data.manage")
def create_template() -> Response:
    _enabled()
    try:
        template = starter_data.create(check.body(), g.user["name"])
    except starter_data.StarterDataError as error:
        return _refused(error, "starter data template not created")
    log("starter data template created", detail=f"{template['id']}: {template['name']}, "
        f"{len(template['records'])} records"[:300])  # fmt: skip
    return created(template_resource(template, used=True), f"{PREFIX}/starter-data/{template['id']}")


@blueprint.get("/starter-data/<template_id>")
@require("instances.view")
def read_template(template_id: str) -> Response:
    return ok(template_resource(_template(template_id), used=True), meta=_meta())


@blueprint.get("/starter-data/<template_id>/preview")
@require("instances.view")
def preview_template(template_id: str) -> Response:
    return ok(starter_data.preview(_template(template_id)))


@blueprint.patch("/starter-data/<template_id>")
@require("starter_data.manage")
def change_template(template_id: str) -> Response:
    _enabled()
    _template(template_id)
    data = check.body()
    if not data:
        abort(400, f"Send one or more of: {', '.join(starter_data.FIELDS)}.")
    try:
        template, changed = starter_data.change(template_id, data, g.user["name"])
    except starter_data.StarterDataError as error:
        return _refused(error, f"starter data template {template_id} not changed")
    if changed:
        log("starter data template changed", detail=f"{template_id}: {', '.join(changed)}"[:300])
    return ok(template_resource(template, used=True), meta=_meta())


@blueprint.delete("/starter-data/<template_id>")
@require("starter_data.manage")
def delete_template(template_id: str) -> Response:
    _enabled()
    try:
        starter_data.remove(template_id)
    except starter_data.StarterDataError as error:
        log("starter data template not deleted", ok=False, detail=f"{template_id}: {error}"[:300])
        abort(error.status, str(error))
    log("starter data template deleted", detail=template_id)
    return no_content()


# ---------------------------------------------------------------- a project's rules


def _rule_resource(rule: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(rule, Mapping) or rule.get("policy") not in starter_data.POLICIES:
        return None
    return {
        "policy": rule["policy"],
        "template": rule.get("template"),
        "allowed": list(rule.get("allowed") or []),
        "changed_by": rule.get("changed_by"),
        "changed_at": iso(rule.get("changed_at")),
    }


def rules_resource(project: Mapping[str, Any], user: Mapping[str, Any]) -> dict[str, Any]:
    from sudoo.projects import access

    staged = project.get("starter_data") or {}
    branches = {}
    for branch, entry in sorted((project.get("branches") or {}).items()):
        rule = _rule_resource((entry or {}).get("starter_data"))
        if rule is not None and access.sees_branch(user, project, branch):
            branches[branch] = {
                **rule,
                "changed_by": (entry or {}).get("starter_data_changed_by"),
                "changed_at": iso((entry or {}).get("starter_data_changed_at")),
            }
    return {
        "project": project["id"],
        "stages": {stage: _rule_resource(staged.get(stage)) for stage in stages.STAGES},
        "branches": branches,
        "panel": starter_data.panel_rule(),
        "may_change": access.allowed(user, "projects.manage", project),
        "links": {"self": f"{PREFIX}/projects/{project['id']}/starter-data"},
    }


@blueprint.get("/projects/<project_id>/starter-data")
def read_rules(project_id: str) -> Response:
    project = projects_api._project(project_id)
    return ok(rules_resource(project, g.user), meta=_meta())


@blueprint.put("/projects/<project_id>/starter-data")
def change_rule(project_id: str) -> Response:
    """Set or clear the rule of one stage or one branch; the others stay as they are (whoever changed them)."""
    _enabled()
    project = projects_api._project(project_id)
    data = check.body()
    stage = check.text(data, "stage", max_length=20)
    branch = check.text(data, "branch", max_length=100)
    if bool(stage) == bool(branch):
        abort(400, 'Send "stage" or "branch", and "rule".')
    if branch:
        branch = projects_api._branch(branch)
    elif stage not in stages.STAGES:
        abort(400, f"stage: {', '.join(stages.STAGES)}.")
    where = f"{project_id} {branch or stage}"
    projects_api._refuse_unless("projects.manage", project, f"change the starter data rule of {where}",
                                branch or None)  # fmt: skip
    if "rule" not in data:
        abort(400, 'Send "rule": {"policy", "template"?, "allowed"?}, or null.')
    try:
        rule = starter_data.clean_rule(data["rule"])
        starter_data.set_rule(project_id, g.user["name"], rule, stage=stage, branch=branch)
    except (starter_data.StarterDataError, projects.ProjectError) as error:
        log("starter data rule not changed", ok=False, detail=f"{where}: {error}"[:300])
        abort(error.status, str(error))
    described = (
        "follows " + ("the stage" if branch else "the panel")
        if rule is None
        else (f"{rule['policy']}, template {rule['template'] or 'none'}, allowed {', '.join(rule['allowed']) or 'all'}")
    )
    log("starter data rule changed", detail=f"{where}: {described}"[:300])
    events.publish("project", project_id)
    return ok(rules_resource(projects.get(project_id) or project, g.user), meta=_meta())


@blueprint.get("/projects/<project_id>/branches/<path:branch>/starter-data")
def branch_choices(project_id: str, branch: str) -> Response:
    """What someone creating an instance of the branch may pick (the creation checks it again)."""
    project = projects_api._project(project_id)
    branch = projects_api._branch(branch)
    projects_api._refuse_unless("instances.view", project, f"starter data of {project_id} {branch}", branch)
    stage = projects.branch_stage(project, branch)
    version = projects.branch_version(project, branch)
    edition = str(project.get("edition") or "")
    rule = starter_data.effective(project, branch, stage)
    offered = starter_data.choices(rule, version, edition) if settings.starter_data_enabled else []
    return ok(
        {
            "project": project_id,
            "branch": branch,
            "stage": stage,
            "enabled": settings.starter_data_enabled,
            "policy": rule["policy"],
            "template": rule.get("template"),
            "source": rule["source"],
            "required": rule["policy"] in ("always", "lock"),
            "choices": [{"id": t["id"], "name": t["name"], "demo": bool(t.get("demo")),
                         "description": t.get("description") or ""} for t in offered],  # fmt: skip
        }
    )
