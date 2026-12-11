"""Connect as and Open Odoo: open an instance's Odoo signed in as one of its users (instances/connect_as.py,
instances/open_odoo.py).

    GET  /api/v1/instances/<name>/odoo-users    active internal Odoo users: [{"id", "login", "name"}] (read again
                                                after connect_as.USERS_CACHE_SECONDS)
    GET  /api/v1/instances/<name>/open-odoo     what Open Odoo does here: {"default_user", "default_user_source",
                                                "stage", "confirmation", "confirmation_source"}
    POST /api/v1/instances/<name>/connect       {"uid": <Odoo user id>} -> 201 {"url", "expires_at", "login"}: a
                                                single-use link valid for connect_as.TOKEN_SECONDS; production also
                                                needs "confirm_stage": "production"
                                                {"default": true} -> the same for Open Odoo's default user (the
                                                server's, project's or branch's OPEN_ODOO_DEFAULT_USER); 409 with
                                                "code": "default_user_missing" and "login" when that user does not
                                                exist or is not an active internal user (choose one instead)

All need instances.connect in the instance (project roles: Tester and up in staging and development, Maintainer in
production; earlier projects: those who may see Odoo passwords). Open Odoo asks nothing more in development and
staging (OPEN_ODOO_CONFIRM_NON_PRODUCTION: a "Confirm it's you" window there too); in production it asks what
OPEN_PRODUCTION_CONFIRMATION (or the project's or branch's value) says: a "Confirm it's you" window with any method,
one made with a passkey (403 "confirm_required" with "methods": ["passkey"]; 403 "passkey_required" for an account
without one), or nothing. A chosen user (Connect as) keeps its own checks, and in production it is never asked less
than Open Odoo there: with "passkey_only" it needs the passkey window as well.
Every link given is audit-logged (who, instance, which Odoo user), and so is every use (instances/connect_as.py).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from flask import Blueprint, Response, abort, g, session
from werkzeug.exceptions import Conflict

from sudoo import exposure
from sudoo.auth import passkeys
from sudoo.config import settings
from sudoo.instances import access_rules, connect_as, open_odoo, stages, store

from .. import credential_gate, grant_gate, step_up
from .. import validation as check
from ..security import log, require
from .instances import existing
from .responses import ok

blueprint = Blueprint("connect", __name__)

DEFAULT_USER_MISSING = "default_user_missing"
PASSKEY_REQUIRED = "passkey_required"


class Missing(Conflict):
    """A 409 whose problem details say which default user was not found: the web app opens Connect as instead."""

    def __init__(self, detail: str, problem: dict[str, Any]) -> None:
        super().__init__(detail)
        self.problem = problem


def _users(name: str) -> list[dict[str, object]]:
    try:
        return connect_as.odoo_users(name)
    except connect_as.ConnectError as error:
        abort(409, str(error))


@blueprint.get("/instances/<name>/odoo-users")
@require("instances.connect")
def odoo_users(name: str) -> Response:
    return ok(_users(existing(name)))


@blueprint.get("/instances/<name>/open-odoo")
@require("instances.connect")
def open_odoo_view(name: str) -> Response:
    existing(name)
    return ok(open_odoo.for_instance(name, stages.of(store.read_env(name))))


def require_passkey(what: str, name: str, data: dict[str, Any]) -> None:
    """A "Confirm it's you" window of this session made with a passkey; refused otherwise (403 "confirm_required"
    with only the passkey to choose, or "passkey_required" for an account that has none)."""
    account = credential_gate.person(what, name, password_sign_in=False)
    if not passkeys.has_any(account):
        log(f"{what} refused: the account has no passkey", instance=name, ok=False)
        raise credential_gate.Refused(
            "This needs a passkey: add one to your account (Account, Security), then try again.",
            {"code": PASSKEY_REQUIRED},
        )
    stamp = session.get(step_up.KEY)
    if (
        step_up.fresh(g.user["name"], account["session_version"], enrolled=True)
        and isinstance(stamp, dict)
        and stamp.get("method") == passkeys.METHOD
    ):
        return
    log(f"{what} refused: not confirmed with a passkey", instance=name, ok=False)
    raise credential_gate.Refused(
        credential_gate.CONFIRM_FIRST, {"code": credential_gate.CONFIRM_REQUIRED, "methods": [passkeys.METHOD]}
    )


def confirm_open(name: str, confirmation: str, data: dict[str, Any]) -> None:
    """What Open Odoo asks before it gives the link (instances/open_odoo.py: OFF, ANY or PASSKEY)."""
    what = "open odoo"
    if confirmation == open_odoo.OFF:
        if settings.protect_instance_credentials:  # who may connect stays as for Connect as: a person, never a token
            credential_gate.person(what, name, password_sign_in=False)
        return
    if confirmation == open_odoo.PASSKEY:
        require_passkey(what, name, data)
        return
    # any method of the account; with PROTECT_INSTANCE_CREDENTIALS on, a second factor is needed (as for Connect as)
    credential_gate.confirmed(
        what,
        name,
        data,
        factor_required=settings.protect_instance_credentials,
        key=grant_gate.CONFIRM,
        password_sign_in=False,
    )


def _by_login(users: list[dict[str, object]], login: str) -> dict[str, object] | None:
    found = next((u for u in users if u["login"] == login), None)
    if found is None:  # Odoo compares logins as typed; a different case is still the same person to most admins
        found = next((u for u in users if str(u["login"]).casefold() == login.casefold()), None)
    return found


@blueprint.post("/instances/<name>/connect")
@require("instances.connect")
def connect(name: str) -> Response:
    existing(name)
    data = check.body()
    production = stages.is_production(store.read_env(name))
    if data.get("default") is True:
        plan = open_odoo.for_instance(name, stages.PRODUCTION if production else stages.DEVELOPMENT)
        confirm_open(name, str(plan["confirmation"]), data)
        login = str(plan["default_user"])
        target = _by_login(_users(name), login)
        if target is None:
            log("open odoo: default user not found", instance=name, ok=False, detail=login[:100])
            raise Missing(
                f'The Odoo user "{login}" does not exist here or is not an active internal user. Choose the user '
                "to sign in as.",
                {"code": DEFAULT_USER_MISSING, "login": login},
            )
        uid = int(str(target["id"]))
        how = f"Open Odoo, default user from the {plan['default_user_source']} setting"
    else:
        grant_gate.guard("connect as", name)  # protection on: the caller's password and a fresh second factor first
        uid_sent = data.get("uid")
        if not isinstance(uid_sent, int) or isinstance(uid_sent, bool) or uid_sent < 1:
            abort(400, "Choose the Odoo user to connect as.")
        uid = uid_sent
        if production and check.text(data, "confirm_stage", max_length=20) != stages.PRODUCTION:
            log("connect as refused (production not confirmed)", instance=name, ok=False)
            abort(400, 'This is a production instance: type "production" to confirm.')
        if production and open_odoo.for_instance(name, stages.PRODUCTION)["confirmation"] == open_odoo.PASSKEY:
            require_passkey("connect as", name, data)  # never a weaker way in than Open Odoo
        target = next((u for u in _users(name) if u["id"] == uid), None)
        if target is None:
            abort(404, "This Odoo user does not exist or is not an active internal user.")
        how = "Connect as"
    address = exposure.address(name)
    if not address:
        abort(409, "This instance has no public address yet.")
    token, expires = connect_as.issue(name, uid, str(target["login"]), g.user["name"])
    log(
        "connect as link given" + (" (production)" if production else ""),
        instance=name,
        detail=f"{target['login']} (id {uid}); {how}",
    )
    # a production instance with access rules: through a pass, so the link works from anywhere (access_rules.py)
    url, _ = access_rules.pass_url(g.user, name, address, f"{connect_as.PATH}?token={token}")
    return ok(
        {
            "url": url,
            "expires_at": datetime.fromtimestamp(expires, UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "login": target["login"],
        },
        status=201,
    )
