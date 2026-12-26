"""The "Confirm it's you" check: it opens the confirmation window of this browser session (web/step_up.py) for
every sensitive action, instead of a password or a code on each of them (web/credential_gate.py).

    GET    /api/v1/session/confirm                  {"confirmed", "methods", "idle_minutes"} (how long the window
                                                    lasts is never told: the web app is asked again when it ends;
                                                    idle_minutes is for the web app's own quiet lock when away)
    POST   /api/v1/session/confirm                  {"method", ...}: "totp" or "email" {"code"}, "recovery" {"code"},
                                                    "passkey" {"ceremony", "credential"}, "password" {"password"}
                                                    (only an account with no second factor and no passkey)
                                                    -> the same as GET
    POST   /api/v1/session/confirm/email            e-mail a code for this check -> {"sent_to"} (masked)
    POST   /api/v1/session/confirm/passkey/options  {"ceremony", "options"} for navigator.credentials.get()
    DELETE /api/v1/session/confirm                  end the window now -> 204 (the web app calls it quietly when
                                                    the person is away, asleep or the tab was hidden too long)

The rule for methods (credential_gate.methods_of): a passkey, the authenticator app, an e-mailed code and a recovery
code (with the app) when the account has them; the password only when the account has none of these, because with a
second factor a password alone is never enough. Only a person signed in with a password may confirm (not an API token,
not a connected app). Wrong codes, passkeys and passwords count like wrong sign-ins (accounts.THROTTLE): a try is
reserved before the check, and while the limit holds every method answers 429. Each check is in the audit log:
"confirmed it's you", "confirmation refused" (with the method's name only), "confirmation locked". Nothing here logs a
code, a password or a body. The e-mailed code is its own kind (never a sign-in code), tied to this user and session.
"""

from __future__ import annotations

from typing import Any, NoReturn

from flask import Blueprint, Response, abort, g, session

from sudoo import accounts, auth
from sudoo.auth import email_code, passkeys, recovery
from sudoo.mail import MailError

from .. import credential_gate, signin, step_up
from .. import validation as check
from ..security import client_ip, log
from .responses import no_content, ok

blueprint = Blueprint("confirm", __name__)

WRONG_CODE = "The code is not correct, or it has expired."
WHAT = "confirmation"


def _state(account: dict[str, Any] | None) -> dict[str, Any]:
    confirmed = account is not None and step_up.fresh(
        g.user["name"], account["session_version"], enrolled=auth.has_second_factor(account)
    )
    return {
        "confirmed": confirmed,
        "methods": credential_gate.methods_of(account) if account is not None else [],
        "idle_minutes": step_up.idle() // 60,
    }


@blueprint.get("/session/confirm")
def state() -> Response:
    """Whether this session is confirmed now and how this account can confirm. Never renews it."""
    user = g.user["name"]
    account = accounts.get(user) if not user.startswith("api:") and session.get("csrf") else None
    return ok(_state(account))


def _throttled(user: str) -> None:
    wait = accounts.THROTTLE.try_now(client_ip(), user)
    if wait:
        g.retry_after = wait
        abort(429, "Too many wrong tries. Try again in 15 minutes.")


def _refused(user: str, method: str, status: int = 400, detail: str = WRONG_CODE) -> NoReturn:
    accounts.THROTTLE.failed(client_ip(), user)
    log("confirmation refused", detail=method, ok=False)
    abort(status, detail)


@blueprint.post("/session/confirm")
def confirm() -> Response:
    data = check.body()
    account = credential_gate.person(WHAT, None, password_sign_in=False, or_factor=True)
    user = g.user["name"]
    method = check.text(data, "method", max_length=20)
    allowed = credential_gate.methods_of(account)
    if method not in allowed:
        if method == step_up.PASSWORD and auth.has_second_factor(account):
            log("confirmation refused", detail="password with a second factor", ok=False)
            abort(400, "This account has a second factor: confirm with it, not with the password alone.")
        abort(400, "Choose one of: " + ", ".join(allowed) + ".")
    _throttled(user)
    if method == step_up.PASSWORD:
        if auth.authenticator().authenticate(user, check.secret(data, "password")) is None:
            _refused(user, method, detail="The password is not correct.")
    elif method == passkeys.METHOD:
        challenge = passkeys.take(data.get("ceremony"), "step_up", user=user, sid=session.get("sid"))
        try:
            if challenge is None:
                raise passkeys.failed()
            passkeys.verify(challenge, data.get("credential"), username=user, ip=client_ip())
        except passkeys.PasskeyError as error:
            _refused(user, method, error.status, str(error))
    else:
        code = check.text(data, "code", max_length=40)
        digits = code.replace(" ", "").replace("-", "") if method != recovery.METHOD else code
        if method == recovery.METHOD:
            passed = recovery.use(user, code) is not None
        elif method == "email":
            plugin = auth.factor("email")
            passed = bool(
                isinstance(plugin, email_code.EmailCode)
                and digits.isdigit()
                and plugin.verify_keyed(step_up.mail_key(user), digits)
            )
        else:
            plugin = auth.factor(method)
            passed = bool(plugin and digits.isdigit() and plugin.verify(user, account, digits))
        if not passed:
            _refused(user, method)
    step_up.grant(user, method, account["session_version"])
    log("confirmed it's you", detail=method)
    return ok(_state(accounts.get(user) or account))


@blueprint.post("/session/confirm/email")
def send_code() -> Response:
    """E-mail a code for this check to the account's second-factor address. Asked again too soon: 429."""
    check.body()
    account = credential_gate.person(WHAT, None, password_sign_in=False, or_factor=True)
    plugin = auth.factor("email")
    if not isinstance(plugin, email_code.EmailCode) or "email" not in auth.enrolled(account):
        abort(400, "This account does not use a code that is sent.")
    try:
        sent = plugin.challenge_keyed(g.user["name"], account, signin.request_info(), step_up.mail_key(g.user["name"]))
    except ValueError as error:  # asked again too soon
        abort(429, str(error))
    except MailError as error:
        abort(503, str(error))
    return ok(sent)


@blueprint.post("/session/confirm/passkey/options")
def passkey_options() -> Response:
    """Options for checking one of the account's passkeys, bound to this account and session (works once)."""
    check.body()
    account = credential_gate.person(WHAT, None, password_sign_in=False, or_factor=True)
    rows = passkeys.of(account)
    if not rows:
        abort(409, "This account has no passkey.")
    try:
        options, challenge = passkeys.authentication_options(rows)
    except passkeys.PasskeyError as error:
        abort(error.status, str(error))
    token = passkeys.start("step_up", challenge, user=g.user["name"], sid=session.get("sid"))
    return ok({"ceremony": token, "options": options})


@blueprint.delete("/session/confirm")
def lock() -> Response:
    """End the window now. Always 204."""
    if step_up.lock():
        log("confirmation locked")
    return no_content()
