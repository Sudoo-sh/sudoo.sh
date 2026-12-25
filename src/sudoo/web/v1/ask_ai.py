"""Ask AI about a failed build, check or instance (ask_ai/service.py). Off until an administrator turns it on.

    GET  /api/v1/projects/<id>/ask-ai/<kind>/<target>   {"available", "reason", "helper", "sent_to", "latest"}; kind:
                                                        build (the build's id), check ("<build>.<check>") or instance
                                                        (its name)
    POST /api/v1/projects/<id>/ask-ai/<kind>/<target>   {"question"?, "language"?}: start a question -> 202
    GET  /api/v1/ask-ai/questions/<id>                  the question: its status, step, answer and tokens
    POST /api/v1/ask-ai/questions/<id>/cancel           end it
    GET  /api/v1/ask-ai/usage                           this month's questions and tokens of each helper, and the limits

Asking needs a signed-in person with instances.logs and the level ASK_AI_WHO names in the branch, and about an
instance instances.logs in that instance; reading a question the same. The usage needs settings.manage. A refusal adds
"code": role, off, no_plugin, project_off, not_ready, not_failed, busy, person, questions, budget.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, Response, abort, g

from sudoo import plugin_manager, plugins, projects
from sudoo.ask_ai import evidence, service, usage

from .. import validation as check
from ..security import client_ip, log, require
from .projects import _project
from .responses import iso, ok, problem

blueprint = Blueprint("ask_ai", __name__)

SENTENCES = {
    "role": "Your role does not allow asking AI about this branch.",
    "off": "Ask AI is turned off.",
    "no_plugin": "No plugin that answers is installed.",
    "project_off": "Ask AI is not on for this project.",
    "not_ready": "The plugin is not set up yet. An administrator can finish it on the Plugins page.",
    "not_failed": "Nothing failed here.",
    "busy": "Other questions are being answered. Try again in a minute.",
    "person": "You have asked the most questions allowed per hour.",
    "questions": "This month's questions are used up.",
    "budget": "This month's budget is used up.",
}


def _target(project_id: str, kind: str, target: str) -> evidence.Target:
    found = _project(project_id)
    if kind not in evidence.KINDS or len(target) > 200:
        abort(404, "There is no such page.")
    try:
        return evidence.find(g.user, found, kind, target)
    except evidence.NotFound:
        abort(404, "There is no such build, check or instance in this project.")


def _shown(question: dict[str, Any]) -> dict[str, Any]:
    return question | {key: iso(question[key]) for key in ("started_at", "finished_at")}


@blueprint.get("/projects/<project_id>/ask-ai/<kind>/<target>")
def read(project_id: str, kind: str, target: str) -> Response:
    state = service.state(g.user, _target(project_id, kind, target))
    return ok(state | {"latest": _shown(state["latest"]) if state["latest"] else None})


@blueprint.post("/projects/<project_id>/ask-ai/<kind>/<target>")
def ask(project_id: str, kind: str, target: str) -> Response:
    about = _target(project_id, kind, target)
    data = check.body()
    question = check.text(data, "question", max_length=service.QUESTION_MAX)
    language = check.one_of(check.text(data, "language", max_length=5, default="en"), ("en", "ar"), "Choose en or ar.")
    try:
        question_id = service.ask(g.user, client_ip(), about, question, language)
    except service.Refused as refused:
        log("asking AI refused", ok=False, detail=f"{project_id} {kind} {target}: {refused.code}"[:300])
        return problem(refused.status, SENTENCES[refused.code], {"code": refused.code})
    response = ok(_shown(service.shown(service.get(question_id) or {})))
    response.status_code = 202
    return response


def _question(question_id: str) -> dict[str, Any]:
    found = service.get(question_id)
    project = projects.get(str(found["project"])) if found else None
    if found is None or project is None:
        abort(404, "There is no such question.")
    instance = str(found["target"]) if found["kind"] == "instance" else None
    if not service.may_ask(g.user, project, str(found["branch"]), instance):
        abort(404, "There is no such question.")
    return found


@blueprint.get("/ask-ai/questions/<question_id>")
def question(question_id: str) -> Response:
    return ok(_shown(service.shown(_question(question_id))))


@blueprint.post("/ask-ai/questions/<question_id>/cancel")
def cancel(question_id: str) -> Response:
    found = _question(question_id)
    service.cancel(question_id)
    log("AI question cancelled", detail=f"{found['project']} {found['kind']} {found['target']}"[:300])
    return ok(_shown(service.shown(_question(question_id))))


@blueprint.get("/ask-ai/usage")
@require("settings.manage")
def month() -> Response:
    ids = sorted({plugin_id for plugin_id, _entry in plugin_manager.providers(plugins.FAILURE_HELPER_GROUP)})
    names = {plugin_id: str((plugin_manager.record(plugin_id) or {}).get("name") or plugin_id) for plugin_id in ids}
    return ok(
        [
            {"plugin": plugin_id, "name": names[plugin_id], "month": usage.month(), **usage.of(plugin_id)}
            for plugin_id in ids
        ]
    )
