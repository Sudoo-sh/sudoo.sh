"""Ownership: who owns a staging or development instance and when it ends (instances/ownership.py).

    GET /api/v1/instances/<name>/ownership   {"owner", "created_by", "stage", "expires_at", "expires_text" (the date
                                             written in TIMEZONE), "timezone", "warning_days", "extend_max_days",
                                             "extend_max_count", "may_change_owner"}
    PUT /api/v1/instances/<name>/owner       {"owner": user name} -> the same as GET

Reading needs instances.view. Changing the owner is for staging and development instances, by those
INSTANCE_OWNER_CHANGE names (the owner and the project's administrators, projects.access, by default); the new owner
must be an account that can see the instance. Every change is in the activity log.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from flask import Blueprint, Response, abort, g

from sudoo import accounts, projects, roles
from sudoo.config import settings
from sudoo.instances import operations, ownership, stages, store, support
from sudoo.mail import MailError
from sudoo.projects import access, handoff

from .. import validation as check
from ..security import log, require
from . import instances as instances_api
from .responses import iso, ok

blueprint = Blueprint("ownership", __name__)


def _is_admin(user: dict[str, Any], env: dict[str, str]) -> bool:
    project = projects.get(env.get("PROJECT") or "") if env.get("PROJECT") else None
    if project is not None:
        return access.allowed(user, "projects.access", project)
    return "projects.access" in access.role_permissions(user)


def _may_change(env: dict[str, str]) -> bool:
    if stages.is_production(env):
        return False
    return ownership.may_change(ownership.owner(env) == g.user["name"], _is_admin(g.user, env))


def _view(name: str) -> dict[str, Any]:
    env = store.read_env(name)
    ends = operations.expires_at(env)
    return {
        "owner": ownership.owner(env) or None,
        "created_by": env.get("CREATED_BY") or None,
        "stage": stages.of(env),
        "expires_at": iso(ends),
        "expires_text": datetime.fromtimestamp(ends, settings.zone).strftime("%Y-%m-%d %H:%M") if ends else None,
        "timezone": settings.timezone,
        "warning_days": settings.expiry_warning_days,
        "extend_max_days": settings.expiry_extend_max_days,
        "extend_max_count": settings.expiry_extend_max_count,
        "may_change_owner": _may_change(env),
    }


@blueprint.get("/instances/<name>/ownership")
@require("instances.view")
def read(name: str) -> Response:
    return ok(_view(instances_api.existing(name)))


@blueprint.put("/instances/<name>/owner")
@require("instances.view")
def change_owner(name: str) -> Response:
    env = store.read_env(instances_api.existing(name))
    if stages.is_production(env):
        abort(409, "A production instance has no owner to change: it belongs to its project.")
    if not _may_change(env):
        log("refused: change the owner", instance=name, ok=False)
        abort(403, "You may not change the owner of this instance (INSTANCE_OWNER_CHANGE).")
    new = check.text(check.body(), "owner", max_length=100)
    account = accounts.get(new) if new else None
    if account is None:
        abort(404, "There is no such account.")
    user = {"name": new, "role": roles.normalize(str(account.get("role")))}
    if not access.allowed_instance(user, "instances.view", name):
        abort(409, f"{new} cannot see this instance; give them access to it first.")
    before = ownership.owner(env)
    store.update_env(name, **{ownership.ENV_KEY: new})
    log("instance owner changed", instance=name, detail=f"{before or '?'} -> {new}")
    return ok(_view(name))


# ---------------------------------------------------------------- projects: handoff pack, transfer, full export


def _download(data: bytes, filename: str) -> Response:
    response = Response(data, mimetype="application/zip")
    response.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.headers["Cache-Control"] = "no-store"
    return response


def _stamp() -> str:
    return datetime.now(settings.zone).strftime("%Y%m%d-%H%M")


@blueprint.get("/projects/<project_id>/handoff")
def handoff_pack(project_id: str) -> Response:
    from .projects import _project

    found = _project(project_id, "projects.manage")
    if not settings.project_handoff_export:
        abort(409, "Handoff packs are switched off on this panel (PROJECT_HANDOFF_EXPORT).")
    data = handoff.pack(found, g.user)
    log("project handoff pack downloaded", detail=project_id)
    return _download(data, f"handoff-{project_id}-{_stamp()}.zip")


def _may_transfer(project: dict[str, Any]) -> bool:
    if not settings.project_transfer:
        return False
    return handoff.owner(project) == g.user["name"] or access.allowed(g.user, "projects.access", project)


def _owner_view(project: dict[str, Any]) -> dict[str, Any]:
    return {
        "owner": handoff.owner(project) or None,
        "may_transfer": _may_transfer(project),
        "transfer": settings.project_transfer,
        "handoff_export": settings.project_handoff_export,
    }


@blueprint.get("/projects/<project_id>/owner")
def project_owner(project_id: str) -> Response:
    from .projects import _project

    return ok(_owner_view(_project(project_id)))


@blueprint.put("/projects/<project_id>/owner")
def transfer_project(project_id: str) -> Response:
    from .projects import _project

    found = _project(project_id)
    if not settings.project_transfer:
        abort(409, "Handing projects over is switched off on this panel (PROJECT_TRANSFER).")
    if not _may_transfer(found):
        log(f"refused: hand over project {project_id}", ok=False)
        abort(403, "Only the project's owner or someone who manages its access may hand it over.")
    data = check.body()
    if check.text(data, "confirm", max_length=200) != found.get("name"):
        abort(400, "Type the project's name to confirm the handover.")
    new = check.text(data, "owner", max_length=100)
    account = accounts.get(new) if new else None
    if account is None:
        abort(404, "There is no such account.")
    user = {"name": new, "role": roles.normalize(str(account.get("role")))}
    if not access.allowed(user, "projects.manage", found):
        abort(409, f"{new} does not manage this project yet; give them that access first, then hand it over.")
    before = handoff.transfer(project_id, new)
    log("project handed over", detail=f"{project_id}: {before or '?'} -> {new}")
    return ok(_owner_view(projects.get(project_id) or found))


@blueprint.get("/export")
@require("settings.manage")
def full_export() -> Response:
    if not settings.full_export:
        abort(409, "The full export is switched off on this panel (FULL_EXPORT).")
    # a project its client closed to this person is left out, like everywhere else outside its card
    found = [
        p for p in projects.all_projects() if access.sees_project(g.user, p) and not access.project_shut(g.user, p)
    ]
    data = handoff.full_export(found, g.user)
    log("full export downloaded", detail=f"{len(found)} projects")
    return _download(data, f"sudoo-export-{_stamp()}.zip")


# ---------------------------------------------------------------- support ownership (instances/support.py)


def _parts(raw: object) -> list[str]:
    if not isinstance(raw, list) or not raw or not all(isinstance(p, str) and p in support.PARTS for p in raw):
        abort(400, f"Choose what the bundle includes: one or more of {', '.join(support.PARTS)}.")
    return [str(p) for p in raw]


def _may_send(name: str) -> bool:
    return bool(settings.support_bundle_email) and access.allowed_instance(g.user, "instances.logs", name)


@blueprint.get("/instances/<name>/responsibility")
@require("instances.view")
def responsibility(name: str) -> Response:
    instances_api.existing(name)
    return ok(support.responsible(name) | {"bundle": {
        "available": _may_send(name),
        "recipient": settings.support_bundle_email or None,
        "parts": list(support.PARTS),
    }})  # fmt: skip


@blueprint.post("/instances/<name>/support-bundle/preview")
@require("instances.logs")
def bundle_preview(name: str) -> Response:
    instances_api.existing(name)
    parts = _parts(check.body().get("parts"))
    return ok({"parts": support.build(name, parts), "recipient": settings.support_bundle_email or None})


@blueprint.post("/instances/<name>/support-bundle")
@require("instances.logs")
def send_bundle(name: str) -> Response:
    instances_api.existing(name)
    if not settings.support_bundle_email:
        abort(409, "No support address is set on this panel (SUPPORT_BUNDLE_EMAIL).")
    data = check.body()
    parts = _parts(data.get("parts"))
    if check.flag(data, "confirm") is not True:
        abort(400, 'Check what the bundle includes, then confirm it ("confirm": true).')
    account = accounts.get(g.user["name"]) or {}
    try:
        support.send(name, parts, accounts.display_name(g.user["name"], account))
    except MailError as error:
        log("support bundle not sent", instance=name, ok=False, detail=str(error)[:200])
        abort(502, f"The bundle could not be sent: {error}")
    log("support bundle sent", instance=name, detail=f"{', '.join(parts)} to {settings.support_bundle_email}")
    return ok({"sent": True, "recipient": settings.support_bundle_email, "parts": parts})
