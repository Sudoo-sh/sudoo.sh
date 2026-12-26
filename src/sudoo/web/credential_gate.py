"""The checks in front of every sensitive action (instance passwords, own second factors, recovery codes, passkeys,
GitHub unlink, API tokens, the security settings, changes of other accounts and of access): a person signed in with a
password and a valid "Confirm it's you" window of this session (web/step_up.py, granted by web/v1/confirm.py). A
refusal for a missing window is a 403 with the problem code "confirm_required" and the account's methods, so the web
app asks once and sends the action again.

Wrong passwords count like wrong sign-ins (accounts.THROTTLE). Nothing here logs a request body, a password or a code.
CSRF and the same-origin rule are the panel's own, applied to every POST, PATCH and DELETE before a route runs; an API
token or a connected app is refused here as well (it is not a person)."""

from __future__ import annotations

from typing import Any, NoReturn

from flask import abort, g, session
from werkzeug.exceptions import Forbidden

from sudoo import accounts, auth, roles
from sudoo.auth import methods, passkeys, recovery

from . import step_up
from . import validation as check
from .security import client_ip, log

NOTHING_TO_CONFIRM = (
    "Your account has no password and no second factor, so the panel cannot check that it is you. Ask another "
    "administrator to do this, or to set a password for your account."
)


def person(what: str, name: str | None, *, password_sign_in: bool = True, or_factor: bool = False) -> dict[str, Any]:
    """The account of the caller when it is a person signed in with a password (not an API token, not a connected
    app); refused otherwise. `or_factor`: an account that has no password counts too when it has a second factor or a
    passkey to confirm with."""
    user = g.user["name"]
    account = accounts.get(user) if not user.startswith("api:") and session.get("csrf") else None
    if (
        account is None
        or g.user["role"] in (roles.CONNECTED_APP, roles.DEVELOPER_TOKEN)
        or not (account.get("hash") or or_factor)
        or (password_sign_in and not methods.allows(account, "password"))
    ):
        log(f"{what} refused: needs a person signed in with a password", instance=name, ok=False)
        abort(403, "Only a person signed in with a password can do this. Sign in with your password and try again.")
    if not account.get("hash") and not auth.has_second_factor(account):
        log(f"{what} refused: the account has no password and no second factor", instance=name, ok=False)
        abort(403, NOTHING_TO_CONFIRM)
    return account


def password(account: dict[str, Any], what: str, name: str | None, data: dict[str, Any], key: str = "password") -> None:
    """Refuse unless `data[key]` is the account's current password (checked now, throttled). `key` is another name
    where the body's "password" already means something else (a new password for another account)."""
    user, ip = g.user["name"], client_ip()
    if accounts.THROTTLE.try_now(ip, user):
        abort(429, "Too many wrong passwords. Try again in 15 minutes.")
    if auth.authenticator().authenticate(user, check.secret(data, key)) is None:
        accounts.THROTTLE.failed(ip, user)
        log(f"{what} refused: wrong password", instance=name, ok=False)
        abort(400, "The password is not correct.")


CONFIRM_REQUIRED = "confirm_required"
FACTOR_REQUIRED = "second_factor_required"
CONFIRM_FIRST = (
    "This needs a fresh check that it is you: confirm it's you (POST /api/v1/session/confirm), then try again."
)


class Refused(Forbidden):
    """A 403 whose problem details carry extension members: what the web app can do about it."""

    def __init__(self, detail: str, problem: dict[str, Any]) -> None:
        super().__init__(detail)
        self.problem = problem


def methods_of(account: dict[str, Any]) -> list[str]:
    """How this account can confirm it is the person now: a passkey first, then its second factors (a recovery code
    with the authenticator app), and the password only for an account that has no second factor and no passkey (with
    a second factor, a password alone is never enough)."""
    found = ["passkey"] if passkeys.has_any(account) else []
    enrolled = auth.enrolled(account)
    found += sorted(enrolled, key=lambda name: (name != "totp", name != "email", name))
    if "totp" in enrolled and recovery.available(account):
        found.append(recovery.METHOD)
    if not auth.has_second_factor(account) and account.get("hash"):
        found.append(step_up.PASSWORD)
    return found


def require_fresh(
    account: dict[str, Any], what: str, name: str | None, data: dict[str, Any], key: str = "password"
) -> None:
    """Refuse (403, code "confirm_required" and the account's methods) unless this session holds a valid confirmation
    of this account (web/step_up.py). Nothing renews it. For clients written before the confirmation window: an account
    with no second factor and no passkey that sends its current password in `data[key]` is confirmed by it (checked
    now, throttled; the window starts). With a second factor, the password is ignored and the refusal stands."""
    user = g.user["name"]
    enrolled = auth.has_second_factor(account)  # a passkey counts (auth/passkeys.py)
    if step_up.fresh(user, account["session_version"], enrolled=enrolled):
        return
    if not enrolled and account.get("hash") and data.get(key) not in (None, ""):
        password(account, what, name, data, key)
        step_up.grant(user, step_up.PASSWORD, account["session_version"])
        log("confirmed it's you", detail=f"{step_up.PASSWORD}, sent with: {what}"[:200])
        return
    log(f"{what} refused: not confirmed", instance=name, ok=False)
    raise Refused(CONFIRM_FIRST, {"code": CONFIRM_REQUIRED, "methods": methods_of(account)})


FACTOR_NEEDED = "Set up an authenticator to view instance passwords."


def refuse_without_factor(what: str, name: str | None, message: str | None = None) -> NoReturn:
    log(f"{what} refused: the account has no second factor", instance=name, ok=False)
    raise Refused(
        message or "This needs an account with a second factor set up. Set one up first.", {"code": FACTOR_REQUIRED}
    )


def confirmed(
    what: str,
    name: str | None,
    data: dict[str, Any],
    *,
    factor_required: bool = False,
    key: str = "password",
    message: str | None = None,
    password_sign_in: bool = True,
    or_factor: bool = False,
) -> dict[str, Any]:
    """Person, then (`factor_required`: no account without a second factor) a valid confirmation of this session
    (require_fresh). Returns the account. Nothing is renewed."""
    account = person(what, name, password_sign_in=password_sign_in, or_factor=or_factor)
    if factor_required and not auth.has_second_factor(account):
        refuse_without_factor(what, name, message)
    require_fresh(account, what, name, data, key)
    return account
