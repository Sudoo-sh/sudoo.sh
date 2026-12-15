"""A production instance's outgoing mail (mailcatcher/production.py): its status line, the switch Allowed / Blocked and
"Send the queue now".

    GET  /api/v1/instances/<name>/production-mail             {"available", "production", "blocked", "blocked_at",
                                                              "blocked_by", "reason", "alert", "readable",
                                                              "active_servers", "waiting", "failed_24h",
                                                              "oldest_waiting", "stale_waiting", "stale_hours",
                                                              "alert_hours", "cron_off", "can_change", "failed_path"}
                                                              ({"available": false} when PRODUCTION_MAIL_SWITCH is off)
    POST /api/v1/instances/<name>/production-mail             {"blocked": true | false, "confirm_name", "reason",
                                                              "discard_stale"?} -> the status and "result"
    POST /api/v1/instances/<name>/production-mail/send-queue  {"confirm_name", "reason", "confirm_send": true}
                                                              -> the status and "result"

Reading needs instances.view. Pressing needs a person (never an API token) with instances.mail_switch (super admins
and administrators) and projects.manage in the instance's project, the instance's name typed, a reason, and a valid
"Confirm it's you" (web/credential_gate.py). Every press, and every refused one, is audit-logged.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, Response, abort, g

from sudoo.instances import store
from sudoo.mailcatcher import production

from .. import credential_gate
from .. import validation as check
from ..security import can, client_ip, log, refuse_unless, require
from .instances import existing
from .responses import ok

blueprint = Blueprint("production_mail", __name__)

MAX_REASON = 300


def failed_path(name: str) -> str:
    """Where Odoo lists its e-mails (the failed ones among them): /odoo/... from Odoo 18, /web#... before."""
    try:
        major = int(str(store.read_env(name).get("ODOO_VERSION", "0")).split(".")[0])
    except ValueError:
        major = 0
    if major >= 18:
        return "/odoo/action-mail.action_view_mail_mail"
    return "/web#action=mail.action_view_mail_mail&view_type=list"


def _may_change() -> bool:
    return not str(g.user["name"]).startswith("api:") and can("instances.mail_switch") and can("projects.manage")


def _resource(name: str) -> dict[str, Any]:
    if not production.available():
        return {"available": False}
    if not production.is_production(name):
        return {"available": True, "production": False}
    return {
        "available": True,
        "production": True,
        **production.status(name),
        "can_change": _may_change(),
        "failed_path": failed_path(name),
    }


@blueprint.get("/instances/<name>/production-mail")
@require("instances.view")
def read(name: str) -> Response:
    existing(name)
    return ok(_resource(name))


def _checked(name: str, what: str) -> dict[str, Any]:
    """The body of a press, once every check passed: the switch is offered, the instance is in production, the caller
    holds both rights, typed the name, gave a reason and confirmed it is them."""
    existing(name)
    if not production.available():
        abort(404, "The production outgoing mail switch is not shown on this panel (PRODUCTION_MAIL_SWITCH).")
    if not production.is_production(name):
        abort(409, "The outgoing mail switch is for production instances.")
    refuse_unless("instances.mail_switch", what)
    refuse_unless("projects.manage", what)
    data = check.body()
    if check.text(data, "confirm_name", max_length=100) != name:
        log(f"{what} refused (name not typed)", instance=name, ok=False)
        abort(400, f'Type the instance\'s name, "{name}", to confirm.')
    if not check.text(data, "reason", max_length=MAX_REASON):
        log(f"{what} refused (no reason)", instance=name, ok=False)
        abort(400, "Say why (the reason is kept in the activity log).")
    credential_gate.confirmed(what, name, data, password_sign_in=False)
    return data


def _done(name: str, result: dict[str, Any]) -> Response:
    return ok({**_resource(name), "result": result})


@blueprint.post("/instances/<name>/production-mail")
@require("instances.view")
def switch(name: str) -> Response:
    data = check.body()
    blocked = check.flag(data, "blocked")
    what = "production outgoing mail " + ("block" if blocked else "allow")
    data = _checked(name, what)
    reason = check.text(data, "reason", max_length=MAX_REASON)
    try:
        if blocked:
            result = production.block(name, str(g.user["name"]), client_ip(), reason)
        else:
            discard = check.flag(data, "discard_stale")
            result = production.allow(name, str(g.user["name"]), client_ip(), reason, discard_stale=discard)
    except production.SwitchError as error:
        log(f"{what} refused", instance=name, ok=False, detail=str(error))
        abort(error.status, str(error))
    return _done(name, result)


@blueprint.post("/instances/<name>/production-mail/send-queue")
@require("instances.view")
def send_queue(name: str) -> Response:
    what = "production mail queue send"
    data = _checked(name, what)
    if check.flag(data, "confirm_send") is not True:
        abort(400, 'Sending the queue reaches real recipients. Confirm it ("confirm_send": true).')
    try:
        result = production.send_queue(name, str(g.user["name"]), client_ip(), check.text(data, "reason"))
    except production.SwitchError as error:
        log(f"{what} refused", instance=name, ok=False, detail=str(error))
        abort(error.status, str(error))
    return _done(name, result)
