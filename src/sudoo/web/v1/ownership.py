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
from sudoo.instances import operations, ownership, stages, store
from sudoo.projects import access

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
