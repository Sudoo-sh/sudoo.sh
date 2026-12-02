"""The checks in front of reading or changing instance passwords and the settings that protect them: a person signed
in with a password, the person's own current password on this request, and for an account with a second factor a
fresh check of it in this session (web/step_up.py). Used by web/v1/instances.py and web/v1/settings.py.

Wrong passwords count like wrong sign-ins (accounts.THROTTLE). Nothing here logs a request body, a password or a code.
CSRF and the same-origin rule are the panel's own, applied to every POST, PATCH and DELETE before a route runs; an API
token or a connected app is refused here as well (it is not a person)."""

from __future__ import annotations

from typing import Any, NoReturn

from flask import abort, g, session

from sudoo import accounts, auth, roles
from sudoo.auth import methods

from . import step_up
from . import validation as check
from .security import client_ip, log


def person(what: str, name: str | None, *, password_sign_in: bool = True) -> dict[str, Any]:
    """The account of the caller when it is a person signed in with a password (not an API token, not a connected
    app); refused otherwise."""
    user = g.user["name"]
    account = accounts.get(user) if not user.startswith("api:") and session.get("csrf") else None
    if (
        account is None
        or g.user["role"] in (roles.CONNECTED_APP, roles.DEVELOPER_TOKEN)
        or not account.get("hash")
        or (password_sign_in and not methods.allows(account, "password"))
    ):
        log(f"{what} refused: needs a person signed in with a password", instance=name, ok=False)
        abort(403, "Only a person signed in with a password can do this. Sign in with your password and try again.")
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


def fresh_factor(account: dict[str, Any], what: str, name: str | None) -> None:
    """Refuse unless this session holds a valid fresh second-factor stamp of this account."""
    if not step_up.fresh(g.user["name"], account["session_version"]):
        log(f"{what} refused: no fresh second-factor check", instance=name, ok=False)
        abort(403, "This needs a fresh check of your second factor. Check it, then try again.")


FACTOR_NEEDED = "Set up an authenticator to view instance passwords."


def refuse_without_factor(what: str, name: str | None, message: str | None = None) -> NoReturn:
    log(f"{what} refused: the account has no second factor", instance=name, ok=False)
    abort(403, message or "This needs an account with a second factor set up. Set one up first.")


def confirmed(
    what: str,
    name: str | None,
    data: dict[str, Any],
    *,
    factor_required: bool = False,
    key: str = "password",
    message: str | None = None,
    password_sign_in: bool = True,
) -> dict[str, Any]:
    """Person, then (an account with a second factor, or `factor_required`: no account without one) the fresh check,
    then the password. Returns the account. The fresh check is looked at first so that a refusal costs no password
    try; nothing is renewed."""
    account = person(what, name, password_sign_in=password_sign_in)
    enrolled = auth.has_second_factor(account)  # a passkey counts (auth/passkeys.py)
    if factor_required and not enrolled:
        refuse_without_factor(what, name, message)
    if enrolled:
        fresh_factor(account, what, name)
    password(account, what, name, data, key)
    return account
