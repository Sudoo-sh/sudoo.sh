"""The guided "Connect a repository" (repos/connecting.py), for the dialog that every "cannot read" message opens.

POST   /api/v1/repository-setup                         {"repo"}: any pasted address; is it connected, and what each
                                                        way needs. Nothing is created
GET    /api/v1/repository-setup/<owner>/<repo>?check=   where its setup is; check=true asks GitHub now
POST   /api/v1/repository-setup/<owner>/<repo>/way      {"way": "github" | "key"}: connect it this way. What works
                                                        now keeps working until the new way does
POST   /api/v1/repository-setup/<owner>/<repo>/key      another key instead of the one that waits to be accepted -> 201
POST   /api/v1/repository-setup/<owner>/<repo>/messages the address and the secret for instant pushes, the secret
                                                        shown once; {"new_secret": true} when there is one -> 201
DELETE /api/v1/repository-setup/<owner>/<repo>          stop: no more "Finish setup"; a key that was never accepted
                                                        is deleted -> 204

For whoever manages repository access (github.manage), a project's repository only with projects.manage in it.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, Response, abort, g, request

from sudoo.config import settings
from sudoo.repos import connecting
from sudoo.repos import github as gh
from sudoo.triggers import push_messages

from .. import validation as check
from ..security import can, log, require
from . import github as pages
from .responses import PREFIX, created, no_content, ok

blueprint = Blueprint("repository_setup", __name__)


def _repository(owner: str, repo: str) -> tuple[str, str]:
    """(id, name) of the repository in the path, when the caller may manage it."""
    name = gh.repo_name(f"{owner}/{repo}")
    if name is None:
        abort(404, "There is no such repository.")
    rid = name.lower()
    pages._refuse_unless_managed(rid)
    doc = connecting.get(rid)
    return rid, str(doc["repository"]) if doc else name


def _begun(owner: str, repo: str) -> tuple[str, str, dict[str, Any]]:
    rid, name = _repository(owner, repo)
    doc = connecting.get(rid)
    if doc is None:
        abort(404, "No setup of this repository is open.")
    return rid, name, doc


def _state(rid: str, name: str, reading: dict[str, Any] | None = None, ways: bool = False) -> dict[str, Any]:
    """step: choose (a way), github or key (the panel cannot read the code that way yet), messages (it can, pushes do
    not arrive at once yet) or done."""
    doc = connecting.get(rid)
    messages = pages._push_repository(rid, name, push_messages.get(rid), pages._own_address())
    github: dict[str, Any] | None = None
    if doc is None:
        readable = bool(reading and reading["ok"])
        github = connecting.through_github(name, can("settings.manage"))
        told = messages["state"] in ("ready", "working") or (github["action"] == "ready" and pages._trigger_running())
        step = "done" if readable and told else "messages" if readable and gh.has_key(rid) else "choose"
        way = "key" if gh.has_key(rid) else "github" if github["action"] == "ready" else None
    else:
        way, step = doc["way"], messages["setup"] or "done"
        if ways or step == "github":
            github = connecting.through_github(name, can("settings.manage"))
    return {
        "repo": rid,
        "name": name,
        "way": way,
        "step": step,
        "started": doc is not None,
        "reading": reading,
        "github": github,
        "instant": messages["state"] in ("ready", "working") or (way == "github" and pages._trigger_running()),
        "key": {"public_key": connecting.public_key(rid), "page_url": gh.add_key_url(rid)} if step == "key" else None,
        "messages": {
            **messages,
            "new_page_url": f"{pages._hook_page(rid)}/new",
            "address_public": bool(pages._own_address()),
        },
    }


def _meta() -> dict[str, Any]:
    return {
        "check_seconds": connecting.check_seconds(),
        "check_minutes": settings.repository_setup_check_minutes,
    }


@blueprint.post("/repository-setup")
@require("github.manage")
def look() -> Response:
    name = connecting.pasted(check.text(check.body(), "repo", max_length=500))
    if name is None:
        abort(400, "Paste the address of a repository on GitHub, for example https://github.com/company/repository.")
    rid = name.lower()
    pages._refuse_unless_managed(rid)
    return ok(_state(rid, name, _look(rid, name), ways=True), meta=_meta())


@blueprint.get("/repository-setup/<owner>/<repo>")
@require("github.manage")
def show(owner: str, repo: str) -> Response:
    rid, name = _repository(owner, repo)
    reading = _look(rid, name) if request.args.get("check") == "true" else None
    return ok(_state(rid, name, reading), meta=_meta())


def _look(rid: str, name: str) -> dict[str, Any]:
    """connecting.look; at the moment the app reads a repository that was to change to it, the webhook it had of its
    own goes, unless the app does not tell about pushes here (UPDATE_TRIGGERS)."""
    before = connecting.get(rid)
    reading = connecting.look(rid, name)
    changed = before is not None and before["way"] == connecting.GITHUB and not before.get("read_at")
    if changed and reading["ok"] and pages._trigger_running() and push_messages.get(rid) is not None:
        push_messages.remove(rid)
        log("instant updates removed", detail=f"{rid} (the GitHub App tells about its pushes)")
    return reading


@blueprint.post("/repository-setup/<owner>/<repo>/way")
@require("github.manage")
def choose(owner: str, repo: str) -> Response:
    rid, name = _repository(owner, repo)
    way = check.text(check.body(), "way", max_length=10)
    if way not in connecting.WAYS:
        abort(400, "way must be github or key.")
    before = connecting.get(rid)
    if way == connecting.GITHUB:
        needs = connecting.through_github(name, can("settings.manage"))
        if not needs["possible"]:
            abort(409, "This repository cannot be connected this way now.")
        connecting.choose(rid, name, way, g.user["name"])
        reading = _look(rid, name)
    else:
        if before is None or before["way"] != way:  # else: going on with it
            connecting.choose(rid, name, way, g.user["name"])
        reading = None
        if not gh.has_key(rid) and not connecting.key_waits(rid) and not connecting.is_public(name):
            connecting.make_key(rid, name)
        elif not connecting.key_waits(rid):
            reading = _look(rid, name)
    log("repository setup", detail=f"{rid} ({way})")
    return ok(_state(rid, name, reading), meta=_meta())


@blueprint.post("/repository-setup/<owner>/<repo>/key")
@require("github.manage")
def another_key(owner: str, repo: str) -> Response:
    rid, name, doc = _begun(owner, repo)
    if doc["way"] != connecting.KEY or doc.get("read_at"):
        abort(409, "The panel can read this repository already: it needs no new key.")
    if not connecting.key_waits(rid) and gh.has_key(rid):
        gh.delete_key(rid)  # one from before that GitHub does not accept
    connecting.make_key(rid, name, another=True)
    log("repository setup: another key made", detail=rid)
    return created(_state(rid, name), f"{PREFIX}/repository-setup/{rid}", meta=_meta())


@blueprint.post("/repository-setup/<owner>/<repo>/messages")
@require("github.manage")
def make_messages(owner: str, repo: str) -> Response:
    rid, name = _repository(owner, repo)
    base = pages.panel_address_for_messages()
    if check.flag(check.body(), "new_secret"):
        secret = push_messages.rotate(rid, base)
        if secret is None:
            abort(404, "Instant updates are not set up for this repository.")
    else:
        secret = push_messages.create(rid, name, base, g.user["name"])
        if secret is None:
            abort(409, "Instant updates are set up for this repository already. Make a new secret instead.")
    log("instant updates set up", detail=rid)
    state = _state(rid, name)
    state["messages"]["secret"] = secret
    return created(state, f"{PREFIX}/repository-setup/{rid}", meta=_meta())


@blueprint.delete("/repository-setup/<owner>/<repo>")
@require("github.manage")
def stop(owner: str, repo: str) -> Response:
    rid, _, _ = _begun(owner, repo)
    connecting.stop(rid)
    log("repository setup ended", detail=rid)
    return no_content()
