"""Access requests (access_requests.py): people of the allowed e-mail domains ask for an account.

    POST /api/v1/access-requests              {"email", "first_name", "last_name"}: ask (public). The answer is the
                                              same 202 for every address: allowed or not, known or not, throttled or not
    POST /api/v1/access-requests/confirm      {"token"}: the link from the e-mail; the request then waits (public)
    GET  /api/v1/access-requests              the requests, newest first (accounts.manage)
    POST /api/v1/access-requests/<id>/approve {"role"}: invite the person with that role (accounts.manage) -> 200
    POST /api/v1/access-requests/<id>/reject  {"reason"}: reject, with a reason that stays in the list -> 200

Every decision is in the audit log. A request is decided once.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from flask import Blueprint, Response, abort, g

from sudoo import access_requests, accounts, invitations, roles, sub_address, super_admin_mail
from sudoo.config import settings
from sudoo.core import audit
from sudoo.mail import MailError, mailer, send
from sudoo.mail.dates import deadline
from sudoo.mail.render import panel_url

from .. import sub_addresses
from .. import validation as check
from ..security import client_ip, log, require
from . import invitations as invitation_api
from .responses import PREFIX, ok

blueprint = Blueprint("access_requests", __name__)
ANSWER = {"received": True}


def resource(request_id: str, item: dict[str, Any]) -> dict[str, Any]:
    from .responses import iso

    return {
        "id": request_id,
        **access_requests.public_fields(item),
        "requested_at": iso(item.get("created")),
        "confirmed_at": iso(item.get("confirmed")),
        "decided_at": iso(item.get("decided")),
        "links": {"self": f"{PREFIX}/access-requests/{request_id}"},
    }


def _base() -> str:
    from flask import request

    return (panel_url() or request.host_url).rstrip("/")


@blueprint.post("/access-requests")
def ask() -> Response:
    data = check.body()
    email = check.text(data, "email", max_length=254)
    first = check.text(data, "first_name", max_length=60)
    last = check.text(data, "last_name", max_length=60)
    verdict = sub_address.judge(email)
    if verdict is not None and verdict.action == "refuse":
        if verdict.code == sub_address.TAG:  # says nothing about anyone else's account: refused openly
            sub_addresses.screen(email, "access request")
        # an inbox shared with an account: the same answer as for everyone, and no mail (the form tells no one
        # which addresses have an account)
        sub_address.record_refusal("access request", client_ip(), email, verdict, "access request", email)
        return ok(ANSWER, status=202)
    made = access_requests.submit(email, first, last, client_ip())
    if made is not None and mailer().ready:
        request_id, secret = made
        import time

        expires = time.time() + access_requests.CONFIRM_HOURS * 3600
        link = f"{_base()}{access_requests.PATH}#{request_id}.{secret}"  # needs the request: made here
        ip, address, name = client_ip(), email.strip(), first.strip() or email.strip()
        _spawn(lambda: _send_confirmation(ip, address, name, expires, link))
    return ok(ANSWER, status=202)


def _spawn(fn: Callable[[], None]) -> None:
    """Run `fn` in the background, so the answer does not wait for the mail server (the tests run it at once)."""
    threading.Thread(target=fn, daemon=True, name="access-request-mail").start()


def _send_confirmation(ip: str, email: str, name: str, expires: float, link: str) -> None:
    """The confirmation mail. The form has answered already, the same for everyone: a failure is audited (the person
    can ask again; nothing is retried by itself) and never reaches the form. The person has no account and so no
    language of their own: the panel's is used."""
    arabic = settings.default_language == "ar"
    key = "access_request_confirm_ar" if arabic else "access_request_confirm"
    try:
        send(email, key, name=name, expires=deadline(expires, arabic, settings.mail_arabic_digits), link=link)
    except MailError as error:
        audit.record("access request", ip, "access request mail not sent", ok=False, detail=str(error)[:200])
        return
    audit.record("access request", ip, "access request received", detail=email.lower()[:254])


@blueprint.post("/access-requests/confirm")
def confirm() -> Response:
    token = check.text(check.body(), "token", max_length=100)
    ip = client_ip()
    wait = accounts.THROTTLE.seconds_to_wait(ip, "access-request")
    if wait:
        abort(429, f"Too many attempts. Try again in {max(1, wait // 60)} minutes.")
    item = access_requests.confirm(token)
    if item is None:
        accounts.THROTTLE.failed(ip, "access-request")
        abort(400, "This link does not work any more. Ask for access again.")
    audit.record("access request", ip, "access request confirmed", detail=str(item["email"]))
    _tell_administrators(item)
    return ok(ANSWER, status=200)


def _tell_administrators(item: dict[str, Any]) -> None:
    if not mailer().ready:
        return
    who = f"{item.get('first_name', '')} {item.get('last_name', '')}".strip()
    requester = f"{who} ({item['email']})" if who else str(item["email"])
    for account in accounts.all_users().values():
        if (
            account.get("email")
            and not accounts.is_disabled(account)
            and not super_admin_mail.skips(account, "account_requests")
            and "accounts.manage" in roles.permissions(roles.normalize(str(account["role"])))
        ):
            try:
                key = "access_request_admin_ar" if accounts.language(account) == "ar" else "access_request_admin"
                send(str(account["email"]), key, requester=requester, link=f"{_base()}/accounts")
            except MailError:
                continue


@blueprint.get("/access-requests")
@require("accounts.manage")
def list_requests() -> Response:
    found = sorted(access_requests.all_requests().items(), key=lambda pair: -float(pair[1].get("created", 0)))
    awaiting = sum(1 for _, item in found if item["status"] == "unconfirmed")  # a count only: no names, no action
    meta = {
        "domains": access_requests.domains(),
        "enabled": access_requests.enabled(),
        "awaiting_confirmation": awaiting,
    }
    return ok([resource(key, item) for key, item in found if item["status"] != "unconfirmed"], meta=meta)


def _pending(request_id: str) -> dict[str, Any]:
    if not request_id.replace("-", "").replace("_", "").isalnum() or len(request_id) > 40:
        abort(404, "No such request.")
    item = access_requests.get(request_id) or abort(404, "No such request.")
    if item["status"] != "pending":
        abort(409, "This request was decided already.")
    return dict(item)


@blueprint.post("/access-requests/<request_id>/approve")
@require("accounts.manage")
def approve(request_id: str) -> Response:
    item = _pending(request_id)
    data = check.body()
    role = check.one_of(check.text(data, "role"), roles.ROLES, "Choose a role from the list.")
    invitation_api._guard(role)
    if invitation_api.users_module._holds_credentials(role):  # as for POST /invitations: before anything is created
        invitation_api.users_module._step_up(
            "approval of an access request for a role that can read instance passwords", None, data
        )
    invitation_api._may_send()
    if accounts.email_taken(item["email"]) or invitations.pending_for(item["email"]):
        abort(409, "This address has an account or an invitation already.")
    sub_addresses.screen(item["email"], "access request approval", target=item["email"])
    try:
        invitation_id, link = invitations.create(
            item["email"], role, g.user["name"], item.get("first_name", ""), item.get("last_name", "")
        )
    except ValueError as error:
        abort(400, str(error))
    decided = access_requests.decide(request_id, "approved", g.user["name"], role=role)
    if decided is None:
        invitations.revoke(invitation_id)
        abort(409, "This request was decided already.")
    try:
        invitation_api.send_invitation(link, invitations.get(invitation_id) or {})
    except MailError as error:
        invitations.revoke(invitation_id)
        log(
            "access request approved but invitation not sent",
            ok=False,
            detail=f"{item['email']}: {error}",
            target=item["email"],
        )
        abort(502, f"The invitation could not be sent: {error}")
    log("access request approved", detail=f"{item['email']} ({accounts.ROLES[role]})", target=item["email"])
    return ok(resource(request_id, decided))


@blueprint.post("/access-requests/<request_id>/reject")
@require("accounts.manage")
def reject(request_id: str) -> Response:
    item = _pending(request_id)
    reason = check.text(check.body(), "reason", max_length=300).strip()
    if not reason:
        abort(400, "Say why: the reason stays in the list for the other administrators.")
    decided = access_requests.decide(request_id, "rejected", g.user["name"], reason=reason)
    if decided is None:
        abort(409, "This request was decided already.")
    log("access request rejected", detail=f"{item['email']}: {reason}", target=item["email"])
    return ok(resource(request_id, decided))
