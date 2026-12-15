"""Mail checks of an instance: test inbound e-mails for staging and development (mailcatcher/inbound.py), and the
outgoing mail status of production (instances/mail_status.py).

    GET  /api/v1/instances/<name>/inbound-mail   {"enabled", "reason", "address"}
    POST /api/v1/instances/<name>/inbound-mail   {"alias", "from", "subject", "body"} -> 202, the job that hands the
                                                 e-mail to the instance's Odoo
    GET  /api/v1/instances/<name>/mail-status    {"enabled", "days", "daily_limit", "measured", "sent", "failed",
                                                 "queued", "sent_today", "last_error": {"at", "text"} | null}

Reading needs instances.view; sending a test e-mail needs instances.operate and is in the activity log; the mail
status reads Odoo's queue, so it needs instances.logs. MAIL_INBOUND_TEST off, or a production instance: no test
e-mails (409). MAIL_STATUS_PRODUCTION off, or not production: {"enabled": false}.
"""

from __future__ import annotations

from flask import Blueprint, Response, abort, g

from sudoo.config import settings
from sudoo.core import jobs
from sudoo.instances import mail_status, stages, store
from sudoo.limits import quotas
from sudoo.mailcatcher import inbound

from .. import validation as check
from ..security import log, require
from . import instances as instances_api
from .responses import ok

blueprint = Blueprint("mail_checks", __name__)


@blueprint.get("/instances/<name>/inbound-mail")
@require("instances.view")
def inbound_state(name: str) -> Response:
    env = store.read_env(instances_api.existing(name))
    reason = inbound.refusal(env)
    return ok(
        {"enabled": reason is None, "reason": reason, "address": inbound.address(name) if reason is None else None}
    )


@blueprint.post("/instances/<name>/inbound-mail")
@require("instances.operate")
def send_test(name: str) -> Response:
    env = store.read_env(instances_api.existing(name))
    reason = inbound.refusal(env)
    if reason:
        abort(409, reason)
    try:
        fields = inbound.clean(check.body())
    except ValueError as error:
        abort(400, str(error))
    with quotas.LOCK:  # the busy check where jobs are registered
        instances_api.refuse_busy(name, f"{name} is busy; try again when its job has finished.")
        job = jobs.start(name, "Deliver a test e-mail", "inbound-mail", inbound.deliver, name, fields,
                         user=g.user["name"])  # fmt: skip
    log("test e-mail delivered into an instance", instance=name, detail=f"to alias {fields['alias']}")
    return instances_api._accepted(job)


@blueprint.get("/instances/<name>/mail-status")
@require("instances.logs")
def outgoing(name: str) -> Response:
    env = store.read_env(instances_api.existing(name))
    if not settings.mail_status_production or not stages.is_production(env):
        return ok({"enabled": False})
    return ok({"enabled": True, **mail_status.status(name)})
