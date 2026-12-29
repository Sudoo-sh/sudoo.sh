"""The panel's settings (permission settings.manage).

    GET    /api/v1/settings              every setting: value, .env value, changed here or not, when it applies, and
                                         for a wrong value in .env why it was not taken (problem, invalid_value)
    PATCH  /api/v1/settings              change settings: {"idle_hours": 4, "smtp_password": "..."}; null resets
    DELETE /api/v1/settings/<key>        bring back the .env value -> 204
    POST   /api/v1/settings/test-email   send the test e-mail to {"to"} with the current mail settings
    GET    /api/v1/settings/tunnel-switch          the guided switch from the quick tunnel to your own domain: step, addresses
    POST   /api/v1/settings/tunnel-switch/start    start the named connector next to the old ones (nothing the people use changes)
    POST   /api/v1/settings/tunnel-switch/confirm  {"confirm": true}: save EXPOSURE=cloudflare-tunnel, remove the old connectors
    POST   /api/v1/settings/tunnel-switch/cancel   before confirming: stop the new connector, keep the old ones

"applies" says when a change takes effect: "now", "restart" (it chooses a plugin; restart the panel with
POST /api/v1/server/restart) or "env" (only in .env: folders, ports, storage). EXPOSURE applies at restart, and
the panel takes only direct, proxy or tunnel, and only while the web service listens on 127.0.0.1 before and after. Changes are kept on top of
.env (config.py, LiveSettings); secrets are stored encrypted and never shown, only whether they are set. The audit
log names every changed setting with its new value, except secrets: "SMTP_PASSWORD=(set)". Changing an off-site
setting (OFFSITE_*) also needs the permission offsite.configure. A wrong value already in .env never blocks changing
another setting: that setting keeps its default, and the page names it with the value .env holds (secrets excepted).
"""

from __future__ import annotations

import os
import re
from typing import Any

from flask import Blueprint, Response, abort, g
from pydantic import ValidationError

from sudoo import accounts, config, frameworks, licence
from sudoo.config import Settings, live, settings
from sudoo.core import events
from sudoo.products import status as product_status

from .. import credential_gate
from .. import validation as check
from ..security import log, refuse_unless, refuse_without_feature, require
from .responses import no_content, ok

blueprint = Blueprint("settings", __name__)

_FIXED = {
    "pause_check_interval_seconds",
    "expiry_check_interval_seconds",
    "integrity_check_interval_seconds",
    "history_samples",
}
_HIDDEN = {"docs_dir", "memory_dir"}


def _type(annotation: Any) -> str:
    return {bool: "boolean", int: "integer", float: "number"}.get(annotation, "string")


def _shown(key: str, value: Any) -> Any:
    if key in config.SECRET:
        return bool(value)  # set or not
    return str(value) if not isinstance(value, bool | int | float | str) else value


def _invalid_value(key: str) -> str | None:
    """What .env holds for a setting whose value was not taken (never for a secret), so the page can say what to fix."""
    if key in config.SECRET:
        return None
    raw = os.environ.get(key.upper())
    return None if raw is None else raw[:200]


def _in_the_way() -> set[str]:
    """The settings of each framework that is switched off and that nothing runs, except the one that offers it: they
    would only be in the way (unless .env has a wrong value for one)."""
    present = {one.manifest.id for one in frameworks.present()}
    absent = [one for one in frameworks.loaded() if one.manifest.id not in present]
    return {
        key
        for one in absent
        for key in Settings.model_fields
        if key != one.switch
        and (key in one.own_settings or (one.settings_prefix and key.startswith(one.settings_prefix)))
    }


def resource() -> list[dict[str, Any]]:
    overrides = live.overrides()
    problems = live.problems()
    in_the_way = _in_the_way()
    result = []
    for key, field in Settings.model_fields.items():
        if key in _FIXED or key in _HIDDEN:
            continue
        if key in in_the_way and key not in problems:
            continue
        minimum = next((getattr(m, "ge", None) for m in field.metadata if getattr(m, "ge", None) is not None), None)
        result.append(
            {
                "key": key,
                "env": key.upper(),
                "value": _shown(key, getattr(settings, key)),
                "env_value": _shown(key, getattr(live.env, key)),
                "changed_in_panel": key in overrides,
                "editable": key in config.EDITABLE or key in config.RESTART,
                "applies": "now" if key in config.EDITABLE else "restart" if key in config.RESTART else "env",
                "pending_restart": live.pending_restart(key),
                "secret": key in config.SECRET,
                "type": _type(field.annotation),
                "minimum": minimum,
                "description": field.description,
                # a wrong value in .env: why it was not taken (its default is used meanwhile) and what .env holds
                "problem": problems.get(key),
                "invalid_value": _invalid_value(key) if key in problems else None,
            }
        )
    return result


@blueprint.get("/settings")
@require("settings.manage")
def read() -> Response:
    return ok(resource())


def audit_value(key: str, value: Any) -> str:
    """How a changed setting appears in the audit log: its value, "(env)" when reset, "(set)" for a secret."""
    if value is None:
        return "(env)"
    return "(set)" if key in config.SECRET else str(value)


def web_bind(values: Settings) -> str:
    """Where the web service listens with these settings (web/entrypoint.sh, which reads .env when it starts)."""
    mode = config.exposure_mode(values.exposure)
    return (
        "0.0.0.0" if mode == "host-ports" else str(values.proxy_listen) if mode == "proxy" else "127.0.0.1"
    )  # noqa: S104


def check_exposure(value: Any) -> None:
    """A change of EXPOSURE in the panel: one of the three modes (or the .env value back), and only where the web
    service, which takes its address from .env when it starts, does not have to move: it must listen on 127.0.0.1
    before and after (otherwise the change is made in .env, and the services recreated)."""
    if value is None or value == live.env.exposure:
        return
    if value not in config.EXPOSURE_MODES:
        abort(400, f"EXPOSURE: choose one of {', '.join(config.EXPOSURE_MODES)}.")
    if web_bind(live.env) != "127.0.0.1" or (value == "proxy" and settings.proxy_listen != "127.0.0.1"):
        abort(
            409,
            "EXPOSURE: the web service would have to listen on another address. Change EXPOSURE in "
            "/opt/odoo/manager/.env instead and recreate the services (docs/ADMIN_GUIDE.md).",
        )
    if value == "proxy" and not (settings.panel_domain or settings.public_host):
        abort(400, "EXPOSURE=proxy needs PANEL_DOMAIN or PUBLIC_HOST: the name your proxy serves the panel under.")


def _keep_break_glass(value: Any) -> None:
    """SIGN_IN_METHODS without "password" must leave a super admin that still signs in with one (auth/methods.py):
    one whose own methods, chosen by an administrator, include it."""
    from sudoo.auth import methods

    chosen = live.env.sign_in_methods if value is None else str(value)
    if "password" in [part.strip().lower() for part in chosen.split(",")]:
        return
    users = accounts.all_users()
    if not any(methods.has_break_glass(user) for user in users.values()):
        return  # nothing to keep (or nothing left already)
    keeps = any(
        user.get("role") == "super_admin" and user.get("hash") and "password" in (methods.own_choice(user) or [])
        for user in users.values()
    )
    if not keeps:
        abort(
            400,
            "SIGN_IN_METHODS: at least one super admin must keep signing in with a password. Choose Password for one "
            "on the Accounts page first.",
        )


SENSITIVE = (
    "protect_instance_credentials",
    "confirm_window_minutes",
    "confirm_idle_minutes",
    "sign_in_pending_seconds",
    "sign_in_code_max_failures",
    "sign_in_code_window_minutes",
    "sign_in_confirms",
    "super_admin_requires_authenticator",
    "totp_clock_window_steps",
    "odoo_admin_password_per_instance",
    "second_factors",
    "require_second_factor",
    "sign_in_methods",
    "client_sign_in_methods",
    "email_code_sign_in",
    "sign_in_email",
    "sign_in_email_opt_out",
    "sign_in_email_when",
    "github_sign_in",
    "github_sign_in_orgs",
    "github_sign_in_role",
    "github_sign_in_skips_second_factor",
    "session_idle_minutes",
    "session_max_hours",
    "passkeys",
    "passkeys_max_per_account",
    "api_clock_skew_seconds",
    "hub_answer_skew_seconds",
    "premium_max_unpacked_mb",
    "plugin_max_package_mb",
    "plugin_max_unpacked_mb",
    "addon_xml_max_mb",
    "webshell_input_max_kb",
    "open_odoo_default_user",
    "open_odoo_confirm_non_production",
    "open_production_confirmation",
    "open_production_confirmation_locked",
    "submodules_of_other_projects",
    "project_delete_with_instances",
    "project_delete_with_instances_role",
    "checks_image",
    "checks_custom",
    "checks_fetch_network",
    "ui_customisation",
    "ui_customisation_roles",
    "ui_customisation_import_confirm",
)
"""The settings that decide how instance passwords are protected, who must use a second factor and how a session
starts or lasts (including the GitHub path that can skip the second factor), who "Open Odoo" signs in as and what it
asks first (instances/open_odoo.py), whether a submodule may be any other project's repository (the GitHub App's
token reads every repository of its installation; repos/submodule_guard.py), whether and by whom a project can be
deleted with its instances (projects/deletion.py), what code checks run and whether one may reach the network
(checks/: the image, custom commands, the hooks download), whether and by whom the interface is customised and whether
importing a layout asks for a confirmation (ui_layout.py), the replay windows of signed requests
and the size guards against archive bombs and oversized frames. Changing or resetting one needs a super
admin with a second factor and a valid "Confirm it's you" window of this session (web/credential_gate.py: 403
"confirm_required" without one, 403 "second_factor_required" for an account without a second factor). Private proposal
for review: not an enabled policy."""


def _guard_sensitive(keys: set[str], data: dict[str, Any]) -> None:
    """Before anything is applied: a super admin signed in with a password, with a second factor, and confirmed in
    this session (POST /session/confirm). `data` may hold a password from an older client: never a setting, never
    logged, and never enough on its own for an account with a second factor."""
    what = "change of " + ", ".join(sorted(k.upper() for k in keys))
    if g.user["role"] != "super_admin":
        log(f"{what} refused: not a super admin", ok=False)
        abort(403, "Only a super admin can change this setting.")
    credential_gate.confirmed(what, None, data, factor_required=True)


_PLAIN = re.compile(r"[A-Za-z0-9_,.@\- ]{0,120}")


def _scalar(value: Any) -> str:
    """A guarded setting's value for the audit line: a number, a flag, or a short plain word list. Anything else
    (a value with other characters) is not written. None: the .env value."""
    if value is None:
        return "(env)"
    if isinstance(value, (bool, int, float)) or (isinstance(value, str) and _PLAIN.fullmatch(value)):
        return str(value)
    return "(not a plain value)"


def _change(values: dict[str, Any], confirmation: dict[str, Any] | None = None) -> None:
    sensitive = set(values) & set(SENSITIVE)
    if sensitive:
        _guard_sensitive(sensitive, confirmation or {})
    before = {key: getattr(settings, key) for key in sensitive}
    offered, chosen = frameworks.not_offered() is None, live.overrides().get("odoo_enabled")
    if "exposure" in values:
        check_exposure(values["exposure"])
    for key in ("panel_domain", "portal_domain"):
        from sudoo.instances import panel_address

        if problem := panel_address.name_refusal(key, values.get(key)):
            abort(409, problem)
    if values.get("tunnel_token"):
        from sudoo.exposure import named_tunnel

        problem = named_tunnel.token_problem(str(values["tunnel_token"]))
        if problem:
            abort(400, f"TUNNEL_TOKEN: {problem}")
    if "sign_in_methods" in values:
        _keep_break_glass(values["sign_in_methods"])
    offsite = sorted(set(values) & set(config.OFFSITE_SETTINGS))
    if offsite:  # where backups go off the server: its own permission, besides settings.manage
        refuse_unless("offsite.configure", f"change {', '.join(k.upper() for k in offsite)}")
    try:
        if "licence_required_version" in values:
            licence.check_required_version(values["licence_required_version"])
        live.change(values)
    except ValidationError as error:
        first = error.errors()[0]
        abort(400, f"{str(first['loc'][0]).upper()}: {first['msg']}.")
    except ValueError as error:
        abort(400, str(error))
    if values.get("tunnel_token"):
        _renew_connector()
    log(
        "settings changed",
        detail=", ".join(
            (
                f"{k.upper()}={_scalar(before[k])}->{_scalar(getattr(settings, k))}"
                if k in sensitive
                else f"{k.upper()}={audit_value(k, v)}"
            )
            for k, v in values.items()
        ),
    )
    if offered != (frameworks.not_offered() is None):
        waiting = product_status.settle_sales()
        if offered and waiting:  # the store would go on selling what cannot be made: as it was
            live.change({"odoo_enabled": True if chosen is None else chosen})
            product_status.settle_sales()
            log("settings changed back", ok=False, detail=f"ODOO_ENABLED: the store was not told ({len(waiting)})")
            abort(503, "ODOO_ENABLED stays on: the store could not be told to stop selling "
                  f"{', '.join(waiting)}. Try again later, or pause their sales first.")  # fmt: skip


def _renew_connector() -> None:
    """A new tunnel token: the running connector still has the old one, which stops working the next time it
    restarts. Replace it now (named_tunnel.NamedTunnel.renew)."""
    from sudoo import exposure
    from sudoo.exposure.named_tunnel import NamedTunnel

    tunnel = exposure.provider()
    if isinstance(tunnel, NamedTunnel) and tunnel.renew(exposure.target(exposure.PANEL)):
        log("tunnel connector renewed", detail="the connector was replaced to use the new token")


@blueprint.patch("/settings")
@require("settings.manage")
def change() -> Response:
    values = check.body()
    confirmation = {"password": values.pop("confirm_password")} if "confirm_password" in values else {}
    if not values:
        abort(400, 'Send the settings to change, for example {"idle_hours": 4}.')
    if values.get("offsite_backups") is True and not settings.offsite_backups:  # turning off-site copies on
        refuse_without_feature("offsite_backups", "turn off-site copies on")
    if values.get("backup_storage") and not settings.backup_storage:  # choosing a first backup storage destination
        refuse_without_feature("offsite_backups", "choose where copies of backups go")
    _change(values, confirmation)
    return ok(resource())


@blueprint.delete("/settings/<key>")
@require("settings.manage")
def reset(key: str) -> Response:
    if key not in config.EDITABLE and key not in config.RESTART:
        abort(404, "No setting with this name can be changed in the panel.")
    data = check.body()
    _change({key: None}, {"password": data["confirm_password"]} if "confirm_password" in data else {})
    return no_content()


@blueprint.post("/settings/test-email")
@require("settings.manage")
def test_email() -> Response:
    from sudoo.mail import MailError, mailer, send

    to = check.text(check.body(), "to", max_length=254)
    if not accounts.EMAIL_RE.match(to):
        abort(400, "Enter the e-mail address to send the test to.")
    if not mailer().ready:
        abort(400, "E-mail is not set up yet: fill in the mail server (SMTP) settings first.")
    server = f"{settings.smtp_host}:{settings.smtp_port} ({settings.smtp_security})"
    try:
        send(to, "test_ar" if accounts.language_of(to) == "ar" else "test", server=server)
    except MailError as error:
        abort(502, f"{error} For Gmail, the password must be an app password.")
    log("test e-mail sent", detail=to)
    return ok({"sent_to": to})


def _switch(action: str) -> Response:
    from sudoo.exposure import tunnel_switch

    try:
        if action == "confirm":
            if check.body().get("confirm") is not True:
                abort(400, 'Send {"confirm": true} to remove the old connectors.')
            check_exposure(tunnel_switch.NAMED)
            result = tunnel_switch.confirm()
        else:
            result = tunnel_switch.start() if action == "start" else tunnel_switch.cancel()
    except tunnel_switch.SwitchError as error:
        log(f"tunnel switch {action} refused", ok=False, detail=str(error)[:200])
        abort(409, str(error))
    log(f"tunnel switch {action}", detail=f"step={result['step']}")
    return ok(result)


@blueprint.get("/settings/tunnel-switch")
@require("settings.manage")
def tunnel_switch_overview() -> Response:
    from sudoo.exposure import tunnel_switch

    return ok(tunnel_switch.overview())


@blueprint.post("/settings/tunnel-switch/start")
@require("settings.manage")
def tunnel_switch_start() -> Response:
    return _switch("start")


@blueprint.post("/settings/tunnel-switch/confirm")
@require("settings.manage")
def tunnel_switch_confirm() -> Response:
    return _switch("confirm")


@blueprint.post("/settings/tunnel-switch/cancel")
@require("settings.manage")
def tunnel_switch_cancel() -> Response:
    return _switch("cancel")


def publish_changes(changed: dict[str, Any]) -> None:
    """Live event "settings" after every change (registered in web/v1/__init__.py)."""
    events.publish("settings", ",".join(sorted(changed)), {"changed": sorted(changed)})
