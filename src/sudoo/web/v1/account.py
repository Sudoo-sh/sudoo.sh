"""The signed-in person's own account and second factors.

GET    /api/v1/account                          the account, its e-mail, second factors, recovery codes left and
                                                whether it gets the sign-in e-mail
                                                and the e-mails about instances about to expire
PATCH  /api/v1/account                          change the profile (names, e-mail, phone), {"sign_in_email":
                                                true|false|null}, {"expiry_email": true|false|null} and {"language": "en"|"ar"|null} (null: the
                                                server's default) and {"tours": {"mark": [names], "seen": [], "tips":
                                                true|false}} (any key: "mark" adds tours seen, "seen": [] shows every
                                                tour again)
POST   /api/v1/account/second-factors/<name>    start setting one up: e-mail {} (codes go to the account's own
                                                e-mail address) or {"email"} (another address); app {} -> the
                                                secret. Needs the confirmation window (below)
PUT    /api/v1/account/second-factors/<name>    confirm with {"code"}; setting up the app also makes recovery
                                                codes, returned once in meta.recovery_codes
DELETE /api/v1/account/second-factors/<name>    remove it (confirmation window) -> 204
POST   /api/v1/account/recovery-codes           new recovery codes, replacing the old ones (confirmation window)
                                                -> 201 {"codes", ...}, shown this once
GET    /api/v1/account/passkeys                 the account's passkeys, and {"count", "max", "registration_open",
                                                "available"} in meta
POST   /api/v1/account/passkeys/options         start adding a passkey (confirmation window) -> {"ceremony",
                                                "options"} for navigator.credentials.create(); 404 while
                                                PASSKEYS is off
POST   /api/v1/account/passkeys                 {"ceremony", "credential", "name"} -> 201 the passkey added
PATCH  /api/v1/account/passkeys/<id>            {"name"} -> the passkey renamed
DELETE /api/v1/account/passkeys/<id>            remove it (confirmation window) -> 204
DELETE /api/v1/account/sessions                 sign out every other session of the account -> 204
POST   /api/v1/account/github                   link a GitHub account: -> {"url"} of GitHub's page; GitHub sends
                                                the browser back to /login/github (auth/github.py)
DELETE /api/v1/account/github                   unlink it (confirmation window) -> 204

The confirmation window: these changes need a valid "Confirm it's you" check of this session (POST
/api/v1/session/confirm, web/v1/confirm.py); without one they answer 403 with {"code": "confirm_required", "methods"}.
An account without a second factor and without a passkey may still send {"password"} with the change instead (older
clients): the password then confirms and starts the window. With a second factor, a password alone is never enough.
An account that signs in without a password cannot make these changes here (fail closed), except setting up its first
authenticator app in the restricted session of a required second factor.

An e-mail address another account uses is refused. Replacing a second factor, or changing the sign-in e-mail
address, ends the account's other sessions; the one making the change continues.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, Response, abort, g, request, session

from sudoo import account_pictures, accounts, auth, roles
from sudoo.auth import devices, github, github_access, methods, passkeys, recovery, sign_in_notice
from sudoo.config import settings
from sudoo.instances import expiry
from sudoo.mail import MailError

from .. import credential_gate, signin, sub_addresses
from .. import validation as check
from ..security import log, own_session_version
from .github import panel_address
from .responses import iso, no_content, ok

blueprint = Blueprint("account", __name__)


def factors_of(account: dict[str, Any]) -> list[dict[str, Any]]:
    added = account.get("second_factors", {})
    return [
        {
            "name": name,
            "label": plugin.label,
            "enrolled": plugin.enrolled(account),
            "added_at": iso(added.get(name, {}).get("added")) if plugin.enrolled(account) else None,
        }
        for name, plugin in auth.factors().items()
    ]


def _account() -> dict[str, Any]:
    return accounts.get(g.user["name"]) or abort(404, "This account no longer exists.")


EMAIL_TAKEN = "Another account already uses this e-mail address."


def _end_other_sessions() -> None:
    """End every other session of the signed-in account; this one continues, unless it was ended meanwhile."""
    session["version"] = accounts.end_sessions(g.user["name"], keep=own_session_version())


@blueprint.get("/account")
def read() -> Response:
    account = _account()
    role = roles.normalize(account["role"])
    return ok(
        {
            "name": g.user["name"],
            "display_name": accounts.display_name(g.user["name"], account),
            "picture_url": account_pictures.address(g.user["name"]),
            **{key: account.get(key) for key in accounts.PROFILE_FIELDS},
            "role": role,
            "role_label": accounts.ROLES[role],
            "password_managed_here": auth.authenticator().manages_passwords,
            "has_password": bool(account.get("hash")),
            "second_factors": factors_of(account),
            "passkeys": passkeys.status(account),
            "second_factor_required": auth.must_use_second_factor(account),
            "authenticator_required": settings.super_admin_requires_authenticator
            and roles.normalize(account["role"]) == "super_admin",
            "authenticator_needed": auth.needs_authenticator(account),
            "require_second_factor": settings.require_second_factor,
            "recovery_codes": recovery_resource(account),
            "recovery_codes_needed": recovery.needed(account),
            "sign_in_email": sign_in_notice.preference(account),
            "expiry_email": expiry.own_choice(account),
            "sign_in_methods": sign_in_methods_resource(account),
            "tours": tours_resource(account),
            "language": {
                "value": accounts.language(account),
                "own_choice": accounts.own_language(account),
                "default": settings.default_language,
            },
        }
    )


def tours_resource(account: dict[str, Any]) -> dict[str, Any]:
    return {**accounts.tours(account), "enabled": settings.tours_enabled}


def github_resource(account: dict[str, Any]) -> dict[str, Any] | None:
    link = github.link_of(account)
    return link and {"id": link["id"], "login": link.get("login"), "email": link.get("email"),
                     "linked_at": iso(link.get("linked"))}  # fmt: skip


def sign_in_methods_resource(account: dict[str, Any]) -> dict[str, Any]:
    """How the account may sign in: its methods (chosen by an administrator, or the server's default), which of them
    work now, what the server offers, and its GitHub account."""
    return {
        "methods": methods.of(account),
        "own_choice": methods.own_choice(account) is not None,
        "usable": methods.usable(account),
        "offered": methods.offered(),
        "github": github_resource(account),
        "github_login": account.get(github.LOGIN_FIELD),
    }


def recovery_resource(account: dict[str, Any]) -> dict[str, Any] | None:
    found = recovery.state(account)
    return found and {**found, "created_at": iso(found.pop("created"))}


@blueprint.patch("/account")
def change_profile() -> Response:
    data = check.body()
    if "sign_in_email" in data:
        _sign_in_email(data["sign_in_email"])
    if "expiry_email" in data:
        _expiry_email(data["expiry_email"])
    if "language" in data:
        _language(data["language"])
    if "tours" in data:
        _tours(data["tours"])
    values = {key: check.text(data, key, max_length=120) for key in accounts.PROFILE_FIELDS if key in data}
    if not values:
        return read()
    if "email" in values and "email" in account_factor_names():
        abort(400, "Your e-mail address receives sign-in codes: change it by setting up the e-mail code again.")
    problem = accounts.profile_problem(values)
    if problem:
        abort(400, problem)
    if values.get("email") and accounts.email_taken(values["email"], other_than=g.user["name"]):
        abort(400, EMAIL_TAKEN)
    before_account = _account()
    before = str(before_account.get("email") or "").lower()
    if values.get("email") and str(values["email"]).lower() != before:
        sub_addresses.screen(values["email"], "own e-mail change", other_than=g.user["name"], target=g.user["name"])
    if "email" in values and str(values["email"] or "").lower() != before:
        # the address receives sign-in and reset mail: changing it needs the password and, with a second factor, a
        # fresh check. An account without a password (GitHub or e-mail sign-in only) cannot give that proof: refused
        _confirm_password("own e-mail change", message=NO_PASSWORD)
    try:  # the address is checked again inside the write: another account may have taken it meanwhile
        accounts.update(g.user["name"], **{key: (value or None) for key, value in values.items()})
    except ValueError as error:
        abort(400, str(error))
    if "email" in values and str(values["email"] or "").lower() != before:
        _end_other_sessions()  # people sign in with this address
        sub_addresses.announce(g.user["name"], before_account)
    log("own profile changed", detail=", ".join(sorted(values)))
    return read()


def _sign_in_email(choice: Any) -> None:
    """The person's own choice for the sign-in e-mail; turning it off only where the server allows it."""
    if choice is not None and not isinstance(choice, bool):
        abort(400, "sign_in_email must be true, false or null.")
    if choice is False and not settings.sign_in_email_opt_out:
        abort(403, "The sign-in e-mail cannot be turned off on this panel. " + settings.contact_sentence())
    accounts.update(g.user["name"], **{sign_in_notice.FIELD: choice})
    log("sign-in e-mail " + ("turned on" if choice else "turned off" if choice is False else "back to the default"))


def _expiry_email(choice: Any) -> None:
    """The person's own choice for the e-mails about instances that expire (instances/expiry.py)."""
    if choice is not None and not isinstance(choice, bool):
        abort(400, "expiry_email must be true, false or null.")
    accounts.update(g.user["name"], **{expiry.FIELD: choice})
    log("expiry e-mails " + ("turned on" if choice else "turned off" if choice is False else "back to the default"))


def _language(choice: Any) -> None:
    """The person's own language for the web app; null goes back to the server's default."""
    if choice is not None and choice not in accounts.LANGUAGES:
        abort(400, "language must be one of " + ", ".join(accounts.LANGUAGES) + ", or null.")
    accounts.update(g.user["name"], **{accounts.LANGUAGE_FIELD: choice})
    log("language " + (f"set to {choice}" if choice else "back to the default"))


def _tours(value: Any) -> None:
    """The person's own tour state: tours seen to add ("mark"), forgetting all of them, and the tips choice."""
    problem = accounts.tours_problem(value)
    if problem:
        abort(400, problem)
    accounts.update_tours(g.user["name"], value)
    log("tours " + ("shown again" if "seen" in value else "changed"))


def account_factor_names() -> list[str]:
    return auth.enrolled(_account())


def _plugin(name: str) -> auth.SecondFactor:
    return auth.factor(name) or abort(404, "This kind of second factor is not offered on this panel.")


NO_PASSWORD = (
    "This account signs in without a password, so it cannot change its e-mail address or link GitHub here. "
    "Ask an administrator."
)


NO_PASSWORD_FACTOR = (
    "This account signs in without a password, so it cannot set up or change a second factor here. "
    "Ask an administrator."
)
NO_PASSWORD_UNLINK = "This account signs in without a password, so it cannot unlink GitHub here. Ask an administrator."


def _first_factor_carveout(name: str, account: dict[str, Any]) -> bool:
    """The one way an account with no password may set up a second factor: the session is the restricted one the panel
    made at a verified first sign-in because REQUIRE_SECOND_FACTOR applies and no factor exists yet, the factor is the
    authenticator app (it takes no address, so no e-mail can be changed through it) and the account has no factor
    at all (nothing to replace or add next to). Anything else, such as a session that is not restricted, an e-mail
    factor or a second factor next to an existing one, stays refused: there is no password to prove."""
    return (
        name == "totp"
        and session.get("restricted") == "second_factor"
        and session.get("first") in ("github", "email_code")
        and not auth.has_second_factor(account)
    )


def _confirm_password(what: str, *, message: str | None = None) -> None:
    """Refuse unless this session holds a valid confirmation of the account (web/credential_gate.py): 403 with the
    code "confirm_required" and the account's methods otherwise. A stolen session that only knows the password cannot
    remove or replace a factor: with a second factor, the password alone never confirms. `message`: the refusal for an
    account that has no password."""
    account = _account()
    if message and not account.get("hash"):
        log(f"{what} refused: the account has no password", ok=False)
        abort(403, message)
    credential_gate.confirmed(what, None, check.body(), password_sign_in=False)


@blueprint.post("/account/second-factors/<name>")
def begin(name: str) -> Response:
    account = _account()
    carve = not account.get("hash") and _first_factor_carveout(name, account)
    if not account.get("hash") and not carve:  # no password to prove: fail closed, never a password bootstrap
        log("second factor set up refused: the account has no password", ok=False)
        abort(403, NO_PASSWORD_FACTOR)
    plugin = _plugin(name)
    body = check.body()
    session.pop("replacing_factor", None)
    if plugin.enrolled(account):  # replacing it: as for removing it, the confirmation window
        _confirm_password(f"second factor replacement ({name})")
        session["replacing_factor"] = name
    elif auth.has_second_factor(account):  # adding one next to a factor (or a passkey) already set up: the same
        _confirm_password(f"second factor added ({name})")
    elif not carve:  # the first one: confirmed (with the password: no factor exists yet), so a session alone cannot
        _confirm_password(f"second factor set up ({name})")
    email = body.get("email")
    if isinstance(email, str) and accounts.email_taken(email, other_than=g.user["name"]):
        abort(400, EMAIL_TAKEN)
    if isinstance(email, str) and email.strip().lower() != str(account.get("email") or "").lower():
        sub_addresses.screen(email, "own e-mail change (e-mail code)", other_than=g.user["name"], target=g.user["name"])
    details = {key: value for key, value in body.items() if key != "password"}
    try:
        started = plugin.begin_setup(g.user["name"], account, details, signin.request_info())
    except ValueError as error:
        abort(400, str(error))
    except MailError as error:
        abort(503, str(error))
    return ok(started)


@blueprint.put("/account/second-factors/<name>")
def finish(name: str) -> Response:
    account = _account()
    if not account.get("hash") and not _first_factor_carveout(name, account):  # an earlier challenge cannot finish
        log("second factor set up refused: the account has no password", ok=False)
        abort(403, NO_PASSWORD_FACTOR)
    plugin = _plugin(name)
    replacing = plugin.enrolled(account)
    if replacing and session.get("replacing_factor") != name:
        abort(400, "Start again: replacing a second factor that is set up needs a confirmation that it is you.")
    code = check.text(check.body(), "code", max_length=12).replace(" ", "")
    fields = plugin.finish_setup(g.user["name"], account, code) if code.isdigit() else None
    if fields is None:
        abort(400, "The code is not correct, or it has expired.")
    email_changed = "email" in fields and str(fields["email"] or "").lower() != str(account.get("email") or "").lower()
    if email_changed and accounts.email_taken(fields["email"], other_than=g.user["name"]):
        abort(400, EMAIL_TAKEN)
    if email_changed:
        sub_addresses.screen(fields["email"], "own e-mail change (e-mail code)", other_than=g.user["name"],
                             target=g.user["name"])  # fmt: skip
    try:  # onto the factors stored now (a reset meanwhile stays); the address checked again inside the write
        accounts.update_factors(g.user["name"], account, fields)
    except ValueError as error:
        abort(400, str(error))
    session.pop("replacing_factor", None)
    if replacing or email_changed:
        _end_other_sessions()
    if email_changed:
        sub_addresses.announce(g.user["name"], account)
    if session.get("restricted") == "second_factor":
        session["restricted"] = signin.restriction(
            accounts.get(g.user["name"]) or {}, session.get("first") or "password"
        )
    log(f"second factor {'replaced' if replacing else 'set up'} ({name})")
    meta = None
    if name == "totp" and recovery.needed(_account()):  # new to the app: codes for the day the phone is lost
        meta = {"recovery_codes": recovery.create(g.user["name"])}
        log("recovery codes made", detail=f"{len(meta['recovery_codes'])} codes")
    return ok(factors_of(_account()), meta=meta)


@blueprint.delete("/account/second-factors/<name>")
def remove(name: str) -> Response:
    plugin, account = _plugin(name), _account()
    _confirm_password(f"second factor removal ({name})")
    if not plugin.enrolled(account):
        abort(404, "This second factor is not set up.")
    if auth.must_use_second_factor(account) and not passkeys.has_any(account) and auth.enrolled(account) == [name]:
        abort(400, REQUIRED)
    if name == "totp" and auth.needs_authenticator({**account, **plugin.remove(account)}):
        log("second factor removal refused: a super admin must keep the authenticator app", ok=False)
        abort(400, APP_REQUIRED)

    def last_one(after: dict[str, Any]) -> str | None:  # judged on the stored account: two removals at once leave one
        if auth.must_use_second_factor(after) and not auth.has_second_factor(after):
            return REQUIRED
        return APP_REQUIRED if auth.needs_authenticator(after) else None

    try:
        accounts.update_factors(g.user["name"], account, plugin.remove(account), refuse=last_one)
    except ValueError as error:
        abort(400, str(error))
    _end_other_sessions()
    log(f"second factor removed ({name})")
    return no_content()


REQUIRED = "A second factor is required for your account: set up another one before removing this one."
APP_REQUIRED = (
    "Super admins must keep an authenticator app: it cannot be removed while SUPER_ADMIN_REQUIRES_AUTHENTICATOR is on."
)


# ---------------------------------------------------------------- passkeys (auth/passkeys.py)


def _passkey_refused(error: passkeys.PasskeyError) -> Response:
    abort(error.status, str(error))


@blueprint.get("/account/passkeys")
def list_passkeys() -> Response:
    account = _account()
    return ok([passkeys.public(row) for row in passkeys.of(account)], meta=passkeys.status(account))


@blueprint.post("/account/passkeys/options")
def passkey_options() -> Response:
    """Start adding a passkey: as for setting up a second factor, the confirmation window (an account with no password
    cannot). 404 while PASSKEYS is off, 409 at the cap or while the panel has no public address."""
    if not passkeys.enabled():
        abort(404, passkeys.OFF)
    account = _account()
    if not account.get("hash"):
        log("passkey refused: the account has no password", ok=False)
        abort(403, NO_PASSWORD_FACTOR)
    _confirm_password("passkey added")
    if len(passkeys.of(account)) >= passkeys.limit():
        abort(409, passkeys.LIMIT)
    try:
        options, challenge = passkeys.registration_options(g.user["name"], account)
    except passkeys.PasskeyError as error:
        return _passkey_refused(error)
    token = passkeys.start("register", challenge, user=g.user["name"], sid=session.get("sid"))
    return ok({"ceremony": token, "options": options})


@blueprint.post("/account/passkeys")
def add_passkey() -> Response:
    """Finish adding a passkey with the browser's answer. The ceremony belongs to this account and session and works
    once, for CEREMONY_SECONDS; the confirmation was checked when it started."""
    if not passkeys.enabled():
        abort(404, passkeys.OFF)
    data = check.body()
    try:
        name = passkeys.clean_name(data.get("name"))
    except ValueError as error:
        abort(400, str(error))
    challenge = passkeys.take(data.get("ceremony"), "register", user=g.user["name"], sid=session.get("sid"))
    if challenge is None:
        abort(409, passkeys.GONE)
    try:
        row = passkeys.register(g.user["name"], challenge, data.get("credential"), name)
    except passkeys.PasskeyError as error:
        log("passkey not added", detail=error.code, ok=False)
        return _passkey_refused(error)
    account = _account()
    if session.get("restricted") == "second_factor":  # the first second factor of an account that must have one
        session["restricted"] = signin.restriction(account, session.get("first") or "password")
    log("passkey added", detail=name)
    passkeys.tell_later(g.user["name"], account, "added", name, signin.request_info())
    return ok(passkeys.public(row), status=201)


@blueprint.patch("/account/passkeys/<passkey_id>")
def rename_passkey(passkey_id: str) -> Response:
    data = check.body()
    try:
        name = passkeys.clean_name(data.get("name"))
    except ValueError as error:
        abort(400, str(error))
    row = passkeys.rename(g.user["name"], passkey_id[:32], name)
    if row is None:
        abort(404, "No such passkey.")
    log("passkey renamed", detail=name)
    return ok(passkeys.public(row))


@blueprint.delete("/account/passkeys/<passkey_id>")
def remove_passkey(passkey_id: str) -> Response:
    """Remove a passkey: the confirmation window, as for a second factor. Refused when it is the last
    second factor of an account that must have one (REQUIRE_SECOND_FACTOR). Other sessions end."""
    account = _account()
    if not any(row.get("id") == passkey_id for row in passkeys.of(account)):
        abort(404, "No such passkey.")
    _confirm_password("passkey removal")

    def last_one(after: dict[str, Any]) -> str | None:
        return REQUIRED if auth.must_use_second_factor(after) and not auth.has_second_factor(after) else None

    try:
        row = passkeys.remove(g.user["name"], passkey_id, refuse=last_one)
    except ValueError as error:
        abort(400, str(error))
    if row is None:
        abort(404, "No such passkey.")
    _end_other_sessions()
    log("passkey removed", detail=str(row.get("name")))
    passkeys.tell_later(g.user["name"], _account(), "removed", str(row.get("name")), signin.request_info())
    return no_content()


@blueprint.post("/account/recovery-codes")
def new_recovery_codes() -> Response:
    """New recovery codes; every earlier one stops working. The confirmation window, as for a second factor."""
    account = _account()
    if not auth.factor("totp") or "totp" not in auth.enrolled(account):
        abort(400, "Recovery codes are for the authenticator app: set it up first.")
    _confirm_password("new recovery codes")
    codes = recovery.create(g.user["name"])
    log("recovery codes made", detail=f"{len(codes)} codes, the earlier ones no longer work")
    return ok({"codes": codes, **(recovery_resource(_account()) or {})}, status=201)


def _this_device() -> str | None:
    """The digest of the browser asking, when it has a device cookie."""
    found = devices.id_of(request.cookies.get(devices.COOKIE))
    return devices.digest(g.user["name"], found, signin.request_info()) if found else None


@blueprint.get("/account/devices")
def known_devices() -> Response:
    """The devices the account has signed in from (auth/devices.py): browser, system, last seen."""
    return ok(
        {
            "devices": devices.listing(_account(), _this_device()),
            "when": settings.sign_in_email_when,
            "limit": settings.sign_in_known_devices,
        }
    )


@blueprint.delete("/account/devices/<device_id>")
def forget_device(device_id: str) -> Response:
    """Forget one device: its next sign-in sends the e-mail again."""
    if not devices.forget(g.user["name"], device_id):
        abort(404, "No such device.")
    log("known device forgotten", detail=device_id)
    return no_content()


@blueprint.delete("/account/devices")
def forget_all_devices() -> Response:
    """Forget every device of the account."""
    count = devices.forget(g.user["name"], None)
    log("known devices forgotten", detail=f"{count} devices")
    return no_content()


@blueprint.delete("/account/sessions")
def sign_out_elsewhere() -> Response:
    """Sign out every other session of the account (a browser left signed in, a sign-in that was not yours)."""
    _end_other_sessions()
    log("signed out every other session")
    return no_content()


@blueprint.post("/account/github")
def link_github() -> Response:
    """Start linking a GitHub account to this account (it then signs in with GitHub too)."""
    if not methods.allows(_account(), "github"):
        abort(403, "Sign-in with GitHub is not turned on for your account. " + settings.contact_sentence())
    _confirm_password("GitHub link", message=NO_PASSWORD)  # a linked GitHub account can sign in
    return ok(signin.github_start("link", panel_address(), g.user["name"]))


@blueprint.delete("/account/github")
def unlink_github() -> Response:
    account = _account()
    link = github.link_of(account)
    if link is None:
        abort(404, "No GitHub account is linked.")
    _confirm_password("GitHub unlink", message=NO_PASSWORD_UNLINK)  # whether or not the password method is on
    rest = [m for m in methods.usable({**account, github.FIELD: None}) if m != "github"]
    if not rest:
        abort(400, "GitHub is the only way this account signs in. Ask an administrator for another way first.")
    github.unlink(g.user["name"])
    github_access.forget(g.user["name"])
    _end_other_sessions()
    log("GitHub account unlinked", detail=f"{link.get('login')} (GitHub id {link['id']})")
    return no_content()
