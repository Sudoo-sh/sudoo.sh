"""The browser's session: first-run setup, sign in, sign out, who is signed in, own password.

    GET    /api/v1/setup                           whether the panel still needs its first account, and the server's
                                                   default language (public)
    POST   /api/v1/setup                           create the first account, a super admin, with the setup code
                                                   printed by the installer, and sign in -> 201 (public); "licence"
                                                   holds the acceptance of the licence agreement (v1/licence.py).
                                                   The final confirm of the setup wizard: the draft's settings are
                                                   checked first and applied once the account exists; the answer's
                                                   "setup" says what was applied (setup_wizard.py, v1/setup_wizard.py)
    GET    /api/v1/contact                         who to contact and the server's default language (public: shown
                                                   on the sign-in page)
    GET    /api/v1/portal                          whether this address is the client portal's, and its company name
                                                   and colour, and the company's own name and logo address from the
                                                   Selling settings (public: the sign-in page's look)
    POST   /api/v1/session                         sign in: {"username", "password"}, where "username" may be the
                                                   e-mail address -> 201 signed in, or 200
                                                   with "second_factor" when a code is needed, or 200 with
                                                   "redirect" {"address", "url"} when the account signs in at the
                                                   other address (staff at the client portal, clients at the
                                                   panel's once PORTAL_DOMAIN is set) (public)
    POST   /api/v1/session/second-factor           the code: {"method", "code"} -> 201 signed in (public)
    POST   /api/v1/session/second-factor/<method>  send a new code (e-mail) (public, between the two steps)
    POST   /api/v1/session/second-factor/passkey/options  options for the account's passkeys: {"ceremony",
                                                   "options"} (public, between the two steps)
    POST   /api/v1/session/second-factor/passkey/verify   {"ceremony", "credential"} -> 201 signed in (public)
    POST   /api/v1/session/passkey/options         sign in with a passkey, no e-mail address: {"ceremony",
                                                   "options"} for navigator.credentials.get() (public)
    POST   /api/v1/session/passkey                 {"ceremony", "credential"} -> 201 signed in, or 200 with
                                                   "redirect" (public; auth/passkeys.py)
    GET    /api/v1/session/options                 which ways to sign in the page offers: {"password", "email_code",
                                                   "github"} (public)
    POST   /api/v1/session/email-code              {"email"}: send a sign-in code when an account uses the address;
                                                   the same answer either way (public)
    POST   /api/v1/session/email-code/verify       {"email", "code"} -> 201 signed in, or 200 with "second_factor"
                                                   (public)
    POST   /api/v1/session/github                  start Continue with GitHub -> {"url"} of GitHub's page (public)
    POST   /api/v1/session/github/callback         {"code", "state"} GitHub sent back to /login/github -> 201 signed
                                                   in, 200 with "second_factor", or 200 {"linked"} when linking from
                                                   the account page (public; auth/github.py)
    GET    /api/v1/session                         the signed-in account, its permissions and the CSRF token
    DELETE /api/v1/session                         sign out -> 204
    PUT    /api/v1/session/password                change own password: {"current", "new"} -> 204

A browser then sends the session cookie with every call, and X-CSRF-Token with every change.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, Response, abort, g, request, session

from sudoo import (
    account_pictures,
    accounts,
    auth,
    colour_plugins,
    frameworks,
    licence,
    preferences,
    roles,
    setup_wizard,
    visual_effects,
)
from sudoo.auth import methods, passkeys, recovery
from sudoo.config import settings
from sudoo.core import audit
from sudoo.projects import access

from .. import signin
from .. import validation as check
from ..security import PANEL, PORTAL, audience, client_ip, end_current_session, log, own_session_version, start_session
from .github import panel_address
from .responses import no_content, ok

blueprint = Blueprint("session", __name__)


def me() -> dict[str, Any]:
    account = accounts.get(g.user["name"]) or {}
    return {
        "user": g.user["name"],
        "display_name": accounts.display_name(g.user["name"], account),
        "picture_url": account_pictures.address(g.user["name"]),
        **{key: account.get(key) for key in accounts.PROFILE_FIELDS},
        "role": g.user["role"],
        "role_label": roles.label(g.user["role"]),
        # the role's, and under project roles what some project gives (each page asks the project again)
        "permissions": sorted(access.reach_permissions(g.user)),
        "csrf_token": session.get("csrf"),
        "restricted": session.get("restricted"),
        "must_set_up_second_factor": session.get("restricted") == "second_factor",
        # SUPER_ADMIN_REQUIRES_AUTHENTICATOR: the setup page leads straight to the authenticator app
        "must_set_up_authenticator": session.get("restricted") == "second_factor" and auth.needs_authenticator(account),
        "recovery_codes_needed": recovery.needed(account),
        "brand_color": settings.brand_color,
        "text_selection": settings.panel_text_selection,  # PANEL_TEXT_SELECTION: the web app marks its page text
        "context_menu": settings.panel_context_menu,  # PANEL_CONTEXT_MENU: a right click on a row opens its actions
        "effects": {"on": settings.panel_effects},  # PANEL_EFFECTS: the web app's extra effects
        # VISUAL_EFFECTS: the effect that shows now (a plugin), or null; it says nothing to a client account
        "visual_effects": visual_effects.summary() if g.user["role"] != roles.CLIENT else None,
        # COLOUR_PLUGINS: the colouring that shows now (a plugin), the same way
        "colours": colour_plugins.summary() if g.user["role"] != roles.CLIENT else None,
        # ACCOUNT_PICTURES: whether this person may set a picture (a client account has none)
        "account_pictures": settings.account_pictures and g.user["role"] != roles.CLIENT,
        "language": accounts.language(account),
        # ODOO_ENABLED: whether new instances can be made with Odoo, and whether what is only for Odoo has a use here
        "odoo": {"offered": frameworks.not_offered() is None, "shown": frameworks.has_use()},
        # whether a project can be made here of a repository that holds one app (projects/repository_app.py)
        "app_projects": any(one.offered() and one.supports("repository_app") for one in frameworks.loaded()),
        # what the project lists show (PROJECT_PINS, PROJECT_TAGS_MAX, PROJECT_CARD_PEOPLE, PROJECT_HEALTH_DOT,
        # PROJECT_QUICK_ACTIONS); the API leaves out what is off, this tells the web app not to draw its place
        "project_list": {
            "pins": settings.project_pins,
            "tags": settings.project_tags_max > 0,
            "tags_max": settings.project_tags_max,
            "people": settings.project_card_people,
            "health": settings.project_health_dot,
            "quick_actions": settings.project_quick_actions,
        },
        # CONFIRM_BY_TYPING: deleting, upgrading and restoring over an instance ask for its name, typed
        "confirm_by_typing": settings.confirm_by_typing,
        # CONFIRM_BY_TYPING_ACTIONS: which of them (delete, upgrade, restore, rollback, rebuild, import)
        "confirm_by_typing_actions": [a for a in settings.confirm_by_typing_actions.split(",") if a],
        # CONFIRM_PRODUCTION_RESTART: restarting a production instance asks first
        "confirm_production_restart": settings.confirm_production_restart,
        # RESTORE_TO_NEW_INSTANCE: "Restore to a new instance" is offered next to Restore
        "restore_to_new_instance": settings.restore_to_new_instance,
        # the guided tours: the ones this person has seen, their tips choice, and the panel's switch (TOURS_ENABLED)
        "tours": {**accounts.tours(account), "enabled": settings.tours_enabled},
        # Search's history: the panel's switch (SEARCH_HISTORY_ENABLED) and the default for those who never chose
        # in My account (SEARCH_HISTORY_DEFAULT)
        "search_history": preferences.history_settings(),
        # a super admin must accept the licence agreement before anything else (security.py)
        "licence_required": g.user["role"] == "super_admin" and licence.pending(),
        # the address this session belongs to: "panel", or "portal" (the client portal's, PORTAL_DOMAIN)
        "address": audience(request.host),
    }


def _signed_in_answer(extra: dict[str, Any] | None = None) -> Response:
    account = accounts.get(session["user"]) or abort(401, "Your session has ended. Please sign in again.")
    g.user = {"name": session["user"], "role": roles.normalize(account["role"])}
    return ok({**me(), **(extra or {})}, status=201)


# ---------------------------------------------------------------- first run


@blueprint.get("/setup")
def setup_state() -> Response:
    return ok(
        {
            "needed": accounts.setup_needed(),
            "contact": settings.contact_sentence(),
            "default_language": settings.default_language,
        }
    )


@blueprint.post("/setup")
def setup() -> Response:
    data = check.body()
    ip = client_ip()
    if accounts.THROTTLE.try_now(ip, "setup"):
        abort(429, "Too many wrong setup codes from this address. Try again in 15 minutes.")
    profile = {key: check.text(data, key, max_length=120) for key in accounts.PROFILE_FIELDS}
    if not profile["first_name"] or not profile["email"]:
        abort(400, "Enter at least your first name and your e-mail address.")
    problem = accounts.profile_problem(profile)
    if problem:
        abort(400, problem)
    try:  # the licence agreement is accepted in the same step, before the account exists
        accepted = licence.check_acceptance(data.get("licence"))
    except licence.LicenceError as error:
        abort(400, str(error))
    # the setup wizard's choices (setup_wizard.py): checked before the account exists, applied after
    draft = setup_wizard.read()
    try:
        changes = setup_wizard.validate(draft)
    except setup_wizard.DraftError as error:
        abort(400, str(error))
    if "exposure" in changes:
        from .settings import check_exposure

        check_exposure(changes["exposure"])
    chosen = check.text(data, "username", max_length=32).lower()
    username = check.username(chosen) if chosen else accounts.username_for(profile["email"])
    try:
        accounts.complete_setup(
            check.text(data, "setup_code", max_length=20), username, check.secret(data, "password"), profile
        )
    except PermissionError as error:
        accounts.THROTTLE.failed(ip, "setup")
        audit.record(username, ip, "first-run setup refused (wrong setup code)", ok=False)
        abort(403, str(error))
    except ValueError as error:
        abort(400, str(error))
    account = accounts.get(username) or {}
    entry = licence.record(
        user=username,
        account=account,
        role="super_admin",
        ip=ip,
        user_agent=request.headers.get("User-Agent", ""),
        surface="panel_setup",
        **accepted,
    )
    start_session(username, account["session_version"], restricted=signin.restriction(account))
    audit.record(username, ip, "first-run setup: super admin account created")
    audit.record(
        username,
        ip,
        "accepted the Sudoo.sh Licence Agreement",
        detail=f"version {entry['version']}, use {entry['use']}",
    )
    from .settings import audit_value

    result = setup_wizard.apply(changes, draft)
    if changes:
        audit.record(
            username,
            ip,
            "first-run setup: settings chosen",
            detail=", ".join(f"{k.upper()}={audit_value(k, v)}" for k, v in changes.items()),
        )
    if result["linked"]:
        audit.record(username, ip, "panel linked to a Sudoo.sh account", detail=result["linked"].get("account_name"))
    return _signed_in_answer({"setup": result})


# ---------------------------------------------------------------- signing in and out


@blueprint.get("/contact")
def contact() -> Response:
    return ok(
        {
            "sentence": settings.contact_sentence(),
            **settings.admin_contact,
            "default_language": settings.default_language,
        }
    )


@blueprint.get("/portal")
def portal() -> Response:
    """What the sign-in page needs to look like the client portal (and the company's own name and logo, the ones its
    customers see on their e-mails, sales/brand.py); never who the clients are."""
    from sudoo.sales import brand

    here = audience(request.host)
    company = brand.get()
    return ok(
        {
            "company": {
                "name": str(company.get("name") or "") or None,
                "logo_url": f"{brand.LOGO_PATH}?v={company.get('digest', '')}" if company.get("logo") else None,
            },
            "address": here,
            "portal": here == PORTAL,
            "portal_configured": bool(settings.portal_domain),
            "name": settings.portal_name or None,
            "brand_color": settings.brand_color,
            "default_language": settings.default_language,
        }
    )


@blueprint.post("/session")
def sign_in() -> Response:
    return _first_step_answer(signin.password_step(check.body()))


def _first_step_answer(result: dict[str, Any]) -> Response:
    if result.get("signed_in"):
        return _signed_in_answer()
    if result.get("redirect"):  # staff at the client portal, or a client at the panel's address: nothing started
        return ok({"redirect": result["redirect"]})
    return ok({"second_factor": result["second_factor"]})


@blueprint.get("/session/options")
def sign_in_options() -> Response:
    return ok({**methods.offered(), "passkey": passkey_offered()})


def passkey_offered() -> bool:
    """Whether the sign-in page offers a passkey: at the panel's own address (the relying party), once it has a public
    address, while PASSKEYS is on or any account still has a passkey (switching it off keeps those working)."""
    if audience(request.host) != PANEL or passkeys.relying_party() is None:
        return False
    return passkeys.enabled() or any(passkeys.has_any(user) for user in accounts.all_users().values())


@blueprint.post("/session/passkey/options")
def passkey_options() -> Response:
    check.body()
    return ok(signin.passkey_options())


@blueprint.post("/session/passkey")
def passkey_sign_in() -> Response:
    return _first_step_answer(signin.passkey_step(check.body()))


@blueprint.post("/session/second-factor/passkey/options")
def passkey_second_options() -> Response:
    check.body()
    return ok(signin.passkey_second_options())


@blueprint.post("/session/second-factor/passkey/verify")
def passkey_second_factor() -> Response:
    signin.passkey_second_step(check.body())
    return _signed_in_answer()


@blueprint.post("/session/email-code")
def email_code() -> Response:
    return ok(signin.email_code_request(check.body()))


@blueprint.post("/session/email-code/verify")
def email_code_verify() -> Response:
    return _first_step_answer(signin.email_code_step(check.body()))


@blueprint.post("/session/github")
def github_start() -> Response:
    check.body()
    return ok(signin.github_start("sign-in", panel_address()))


@blueprint.post("/session/github/callback")
def github_callback() -> Response:
    result = signin.github_finish(check.body())
    if "linked" in result:
        return ok({"linked": result["linked"]})
    return _first_step_answer(result)


@blueprint.post("/session/second-factor")
def second_factor() -> Response:
    signin.second_factor_step(check.body())
    return _signed_in_answer()


@blueprint.post("/session/second-factor/<method>")
def send_code(method: str) -> Response:
    return ok(signin.send_code(method))


@blueprint.get("/session")
def read() -> Response:
    return ok(me())


@blueprint.delete("/session")
def sign_out() -> Response:
    log("signed out")
    end_current_session()  # a copy of the cookie stops working too
    return no_content()


@blueprint.put("/session/password")
def change_password() -> Response:
    data = check.body()
    current, new = check.secret(data, "current"), check.secret(data, "new")
    name = g.user["name"]
    if not auth.authenticator().manages_passwords:
        abort(400, "Passwords of this panel are managed elsewhere (AUTH setting).")
    ip = client_ip()
    signin._refuse_if_throttled(ip, name)  # as every other password check: wrong guesses count, and it waits
    if not accounts.check_password(name, current):
        accounts.THROTTLE.failed(ip, name)
        log("password change refused (wrong current password)", ok=False)
        abort(400, "The current password is not correct.")
    accounts.THROTTLE.succeeded(ip, name)
    if new == current:
        abort(400, "Choose a password different from the current one.")
    account = accounts.get(name) or {}
    names = (str(account.get("first_name") or ""), str(account.get("last_name") or ""))
    problem = accounts.password_problem(new, name, account.get("email"), names)
    if problem:
        abort(400, problem)
    # other sessions of this account end; a reset or sign-out made meanwhile wins (accounts.SessionEnded: 401)
    session["version"] = accounts.set_password(name, new, keep=own_session_version())
    session["restricted"] = signin.restriction(accounts.get(name) or {})
    log("changed own password")
    return no_content()
