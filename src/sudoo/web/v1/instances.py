"""Instances, jobs and Odoo versions.

    GET    /api/v1/instances?limit=&offset=          list (instances being created too, status "creating")
    GET    /api/v1/instances/<name>                  one instance, with commits, submodules and recent jobs; while
                                                     its creation is queued or running: status "creating" and the
                                                     job as current_job (404 once a failed creation left nothing)
    GET    /api/v1/instances/<name>/credentials      Odoo admin and master passwords, ports (null for an instance
                                                     with its own admin password)
    POST   /api/v1/instances/<name>/admin-password/reveal  {"password"} of the caller -> the own admin password
    POST   /api/v1/instances/<name>/admin-password/rotate  {"password"} of the caller -> 202 job
    GET    /api/v1/instances/<name>/logs?lines=      the end of Odoo's log (LOG_VIEW_LINES lines unless `lines`)
    POST   /api/v1/instances                         create; {"from_backup"} optional; without "repo": plain Odoo
                                                     (no code, no branch, no update); "stage" (development by
                                                     default; production within stages.production_limit());
                                                     "install_modules": the repository's modules;
                                                     "modules": [names] more modules (Odoo's apps...) installed
                                                     in the same run
                                                     -> 202, Location: job
    PATCH  /api/v1/instances/<name>                  change automation settings, lifetime and stage (a lifetime
                                                     that ends sooner also needs instances.delete; leaving
                                                     production needs "confirm_production": true)
    POST   /api/v1/instances/<name>/actions/<action> restart, update, pause, ...    -> 202, Location: job
                                                     restore: {"file"} optional (any instance's backup of the
                                                     same Odoo series), the latest backup otherwise
                                                     rollback: back to before the last restore (ROLLBACK_HOURS)
                                                     restore-from-storage: {"destination", "file"} a copy kept in
                                                     backup storage, fetched and checked first, then restored as
                                                     "restore" does (also needs offsite.restore and the plan's
                                                     off-site backups)
                                                     backup: {"comment"} optional, kept with the backup
                                                     connect-repository: {"repo", "branch", "install_modules"}
                                                     gives plain Odoo a repository (its data is kept)
    DELETE /api/v1/instances/<name>                  delete after a backup; body {"confirm": "<name>"} -> 202
                                                     (production: also "confirm_stage": "production");
                                                     CONFIRM_BY_TYPING off (or "delete" not in
                                                     CONFIRM_BY_TYPING_ACTIONS): "confirm": true is enough
                                                     (production: also "confirm_production": true);
                                                     "without_backup": true also when the backup fails (needs
                                                     backups.manage too; audit-logged)
    GET    /api/v1/instances/<name>/resources        priority under load and limits: its own, its stage's
                                                     defaults, what applies, warnings (resources.py)
    PUT    /api/v1/instances/<name>/resources        {"limits": {knob: value or null}} sets the instance's own
                                                     limits (null: the stage's default) and applies them in a job
                                                     -> 202; production needs "confirm_production": true
    GET    /api/v1/instance-plan?repo=&branch=&name=&version=&edition=
                                                     the name and database a new instance would get
    GET    /api/v1/instance-plan/keep-data?file=&name=&repo=&branch=&project=&version=&edition=&stage=
                                                     whether a new instance that brings back a deleted one may
                                                     keep its backup's data as it is ("keep_data" of POST)
    GET    /api/v1/instance-quota                    how many instances the caller may still create, and when
    GET    /api/v1/repositories/modules?url=&branch= the Odoo modules of a repository's branch (submodules too);
                                                     nothing is created
    GET    /api/v1/odoo-apps?version=&edition=       the standard Odoo apps the module picker offers (several versions: each app says missing_in)
    GET    /api/v1/jobs?instance=&limit=&offset=     recent jobs, newest first
    GET    /api/v1/jobs/<id>                         a job (its steps, notes and result; never its technical log)
    GET    /api/v1/versions                          Odoo versions and Enterprise availability

Every endpoint names the permission it needs (roles.py); each action has its own (ACTIONS). Putting another
instance's backup into an instance, or starting a new instance from a backup, also needs backups.manage, the
permission that shows every backup (_usable_backup). An instance of plain Odoo (created without "repo") refuses
the actions and settings that need a repository (REPOSITORY_ACTIONS) with 409.

A token with the instances scope (a connected app, roles.CONNECTED_APP) is narrowed further than its permissions:
only the actions in CONNECTED_APP_ACTIONS, and PATCH only for a later end of the lifetime (_refuse_connected_app);
it has no instances.restore, so it cannot create from a backup either.

A token with the developer scope (roles.DEVELOPER_TOKEN) is narrowed too: only the actions in DEVELOPER_ACTIONS,
creating and deleting development instances only, never PATCH (settings, lifetime, stage).

A production instance (instances/stages.py) asks for more: pausing, switching off, restoring and rolling back need
"confirm_production": true in the body, deleting needs "confirm_stage": "production" besides its name.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import re
import time
from collections.abc import Callable, Iterator, Mapping
from functools import partial
from typing import TYPE_CHECKING, Any, NoReturn, cast

from flask import Blueprint, Response, abort, g, request, session
from werkzeug.exceptions import Conflict

from sudoo import accounts, addons, auth, engines, entitlements, frameworks, link_deadline, projects, roles
from sudoo.auth import email_code, passkeys, recovery
from sudoo.config import settings
from sudoo.core import events, jobs, slots, vault
from sudoo.core.jobs import JobError
from sudoo.core.state import STATE
from sudoo.instances import (
    admin_credential,
    app_updates,
    backups,
    built_code,
    capacity,
    cutover,
    deploy_queue,
    integrity,
    logs,
    naming,
    odoo,
    odoo_apps,
    odoo_updates,
    operations,
    planning,
    resources,
    restore_copy,
    restore_preview,
    right_size,
    seamless,
    site_import,
    stages,
    stall,
    store,
)
from sudoo.limits import queue, quotas
from sudoo.mail import MailError
from sudoo.mailcatcher import panel as mail_catcher
from sudoo.premium import servers
from sudoo.projects import access
from sudoo.repos import access_check, github, mirror, submodule_guard
from sudoo.repos import modules as repository_module_list
from sudoo.repos.gitrepo import origin_url

from .. import credential_gate, signin, step_up
from .. import validation as check
from ..security import (
    can,
    client_ip,
    log,
    message_for_user,
    refuse_unless,
    refuse_without_feature,
    require,
    restricted_from,
    unseen_repository,
)
from .backups import refusal as backup_refusal
from .backups import refuse_unusable
from .resources import instance_resource, job_for, job_resource
from .responses import PREFIX, no_content, ok, page
from .responses import problem as problem_response

if TYPE_CHECKING:
    from sudoo.frameworks import Framework

blueprint = Blueprint("instances", __name__)

# action -> (title shown in the activity list, job kind, permission needed)
ACTIONS = {
    "update": ("Get latest code", "update", "instances.update"),
    "update-submodules": ("Update submodules", "update", "instances.update"),
    "rollback-code": ("Roll back the code", "update", "instances.update"),  # instances/seamless.py
    "change-release": ("Change the release", "update", "instances.update"),  # of an instance built from apps
    "restart": ("Restart", "restart", "instances.update"),
    "start": ("Start", "wake", "instances.update"),
    "add-submodule": ("Add submodule", "submodule", "instances.update"),
    "pause": ("Pause", "pause", "instances.operate"),
    "switch-off": ("Switch off", "stop", "instances.operate"),
    "upgrade": ("Upgrade modules", "upgrade", "instances.operate"),
    "install-modules": ("Install modules", "install", "instances.operate"),
    "remove-submodule": ("Remove submodule", "submodule", "instances.operate"),
    "switch-branch": ("Switch branch", "update", "instances.operate"),
    "connect-repository": ("Connect a repository", "update", "instances.operate"),
    "backup": ("Back up", "backup", "instances.operate"),
    "update-images": ("Update Odoo", "update", "instances.operate"),  # instances/odoo_updates.py
    "unblock": ("Get it answering again", "restart", "instances.operate"),  # one that hangs: instances/stall.py
    "repair": ("Restore the panel's configuration", "repair", "instances.operate"),
    "restore": ("Restore a backup", "restore", "instances.restore"),
    "rollback": ("Roll back the restore", "restore", "instances.restore"),
    "restore-from-storage": ("Restore from backup storage", "restore", "instances.restore"),
    "refresh-copy": ("Refresh from production", "restore", "instances.restore"),  # a safe copy (built_code.refresh)
    "delete": ("Delete instance", "delete", "instances.delete"),
    "change-engine": ("Move to another engine", "move", "instances.move"),
}


STARTING_ACTIONS = frozenset(
    {
        "start",
        "restart",
        "restore",
        "restore-from-storage",
        "refresh-copy",
        "rollback",
        "upgrade",
        "change-engine",
        "unblock",
    }
)
"""Actions that always end with Odoo running (operations.wake, restart, _finish_restore, upgrade_modules): on an
instance that is not running they count as one more running instance, like a start."""

BUILD_ACTIONS = frozenset({"update", "update-submodules", "rollback-code"})
"""Actions that build the instance from its branch's latest code: each is a build of the branch (projects/builds.py)."""

CODE_ACTIONS = (BUILD_ACTIONS - {"rollback-code"}) | {"change-release", "add-submodule", "remove-submodule"}
"""Actions that change the instance's code: they wait for the deploy window like a push (_refuse_closed_window)."""

CONNECTED_APP_ACTIONS = frozenset({"start", "pause", "restart", "backup", "delete"})
"""The only actions a connected app (instances scope) may run, whatever its permissions would allow."""


DEVELOPER_ACTIONS = frozenset({"start", "pause", "restart", "update", "update-submodules"})
"""The only actions a developer token (developer scope) may run, whatever its permissions would allow."""

DEVELOPER_SCOPE = (
    "This API token has the developer scope: it can start, pause, restart and update instances and create and "
    "delete development instances; "
)


def _connected_app() -> bool:
    return g.user["role"] == roles.CONNECTED_APP


def developer_token() -> bool:
    """A token with the developer scope (roles.DEVELOPER_TOKEN)."""
    return g.user["role"] == roles.DEVELOPER_TOKEN


def refuse_developer_token(what: str, rest: str) -> None:
    """403 for a developer token, audit-logged."""
    log(f"refused: {what}", ok=False)
    abort(403, DEVELOPER_SCOPE + rest)


def _refuse_connected_app(what: str, message: str) -> None:
    """403 for a connected app, audit-logged."""
    log(f"refused: {what}", ok=False)
    abort(403, message)


def existing(name: str) -> str:
    """`name` when that instance exists; 409 while it is still being created, 404 otherwise."""
    if not store.exists(check.instance_name(name)):
        if jobs.creating(name):
            abort(409, "This instance is still being created. Try again when its creation has finished.")
        abort(404, "This instance does not exist.")
    return name


def known(name: str) -> str:
    """`name` when that instance exists or is being created; 404 otherwise (also after a creation that failed and
    left nothing: its job stays under /api/v1/jobs)."""
    if not store.exists(check.instance_name(name)) and not jobs.creating(name):
        abort(404, "This instance does not exist.")
    return name


def _accepted(job: jobs.Job) -> Response:
    """202 Accepted for work that continues in the background; Location points to the job."""
    response = ok(job_resource(job), status=202)
    response.headers["Location"] = f"{PREFIX}/jobs/{job.id}"
    return response


def _limits(default: int = 100) -> tuple[int, int]:
    limit = check.whole_number(request.args.get("limit", str(default)), "limit", minimum=1, maximum=500)
    return limit, check.whole_number(request.args.get("offset", "0"), "offset")


# ---------------------------------------------------------------- reading


@blueprint.get("/instances")
@require("instances.view")
def list_instances() -> Response:
    limit, offset = _limits()
    # those being created have status "creating"; other servers' instances as their agents last reported them
    names = sorted(set(store.names()) | set(jobs.being_created()) | set(servers.remote_names()))
    return page(access.visible_instances(g.user, names), limit, offset, any_resource)


@blueprint.get("/deleted-instances")
@require("instances.view")
def deleted_instances() -> Response:
    """The instances deleted in the last DELETED_HISTORY_DAYS days (the instance list's Deleted tab), latest first:
    `name`, `project` (`id`, `name`; or null), `branch`, `stage`, `created_at`, `deleted_at`, `deleted_by` (null when
    the lifetime ended: `expired`). Those of a project the caller may not see are left out."""
    from sudoo.instances import history
    from sudoo.web.v1.responses import iso

    rows = []
    for found in history.recent():
        project = projects.get(found["project"]) if found["project"] else None
        if not access.sees_everything(g.user) and (
            project is None or "instances.view" not in access.permissions(g.user, project, found["branch"])
        ):
            continue
        rows.append(
            {
                "name": found["name"],
                "project": {"id": project["id"], "name": project["name"]} if project else None,
                "branch": found["branch"],
                "stage": found["stage"],
                "created_at": iso(found["created_at"]),
                "deleted_at": iso(found["deleted_at"]),
                "deleted_by": found["deleted_by"],
                "expired": found["expired"],
            }
        )
    return ok(rows)


def figures_for_caller(resource: dict[str, Any]) -> dict[str, Any]:
    """The instance as the caller may see it: without its resource figures (`usage`) unless they may see them
    (administrators, while SHOW_RESOURCE_FIGURES is on: projects/access.py figures_allowed)."""
    return resource if access.figures_allowed(g.user) else {**resource, "usage": None}


def any_resource(name: str) -> dict[str, Any]:
    """An instance of this server, or of another server (premium/servers.py), as the caller may see it."""
    found = None if store.exists(name) or jobs.creating(name) else servers.remote_resource(name)
    return figures_for_caller(found if found is not None else instance_resource(name))


@blueprint.get("/instances/<name>")
@require("instances.view")
def instance(name: str) -> Response:
    """The instance; meta.permissions: what the caller may do in it (role ∩ project access, locked branch)."""
    resource = figures_for_caller(instance_resource(known(name), full=True))
    project, branch = access.scope_of_instance(name)
    permitted = access.permissions(g.user, project, branch, access.instance_stage(name, project))
    if store.exists(name) and permitted & {"instances.shell", "instances.credentials"}:
        # for the commands a project's branch offers (SSH, psql): names only, never a password
        resource["containers"] = {
            "odoo": store.container(name, "odoo"),
            "db": store.container(name, "db"),
            "db_user": "odoo",
            "host": settings.public_host or None,
        }
    return ok(resource, meta={"permissions": sorted(permitted)})


@blueprint.get("/instances/<name>/credentials")
@require("instances.credentials")
def credentials(name: str) -> Response:
    if settings.protect_instance_credentials and g.user.get("token_id"):
        # with the protection on, a token never gets this answer: its secrets are gone for everyone, and a token read
        # of a password would need its own scope (not built: docs/PANEL_API.md, "Reading a password with a token")
        log("instance credentials refused: an API token", instance=name, ok=False)
        abort(
            403,
            "An API token cannot read instance credentials while PROTECT_INSTANCE_CREDENTIALS is on. "
            "A token needs the separate scope instances.credentials, which this panel does not offer yet.",
        )
    env = store.read_env(existing(name))
    state = store.admin_password_state(env)
    log("instance credentials viewed", instance=name)
    # no password here when the instance has its own, or when PROTECT_INSTANCE_CREDENTIALS is on: the two POST routes
    # below read them (admin-password/reveal, master-password/reveal). Off, a legacy instance answers as before.
    no_secret = state != "legacy" or settings.protect_instance_credentials
    return ok(
        {
            "login": env.get("ODOO_ADMIN_LOGIN") or "admin",  # another login when started from a backup
            "admin_password": None if no_secret else env["ODOO_ADMIN_PASSWORD"],
            "master_password": (
                None if no_secret else vault.decrypt(env["MASTER_PASSWORD"], store.master_password_label(name))
            ),
            "admin_password_state": state,
            "secrets_read_by": "post" if no_secret else "get",
            "ports": {key.lower(): int(env[key]) for key in env if key.endswith("_PORT") and env[key].isdigit()},
        }
    )


def _confirmed_by_password(what: str, name: str) -> None:
    """A person signed in with a password, with a second factor, confirmed in this session (POST /session/confirm, or
    the older POST /credential-step-up). An account without a second factor is refused (403, "Set up an authenticator
    to view instance passwords."): there is no password-only read."""
    credential_gate.confirmed(what, name, check.body(), factor_required=True, message=credential_gate.FACTOR_NEEDED)


@blueprint.post("/credential-step-up/challenge")
def credential_step_up_challenge() -> Response:
    """Send the code of the e-mail factor for this check. The caller's password comes first: a wrong one sends
    nothing. The code is its own kind (never a sign-in code) and belongs to this user and this session."""
    data = check.body()
    account = credential_gate.person("second-factor check", None)
    credential_gate.password(account, "second-factor check", None, data)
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


@blueprint.post("/credential-step-up")
def credential_step_up() -> Response:
    """The older form of POST /session/confirm (kept for clients written before it): the account's password and a code
    of its second factor open the same confirmation window (CONFIRM_WINDOW_MINUTES). A wrong password is refused
    before any code is looked at. Wrong codes count like wrong sign-ins."""
    data = check.body()
    account = credential_gate.person("second-factor check", None)
    user, ip = g.user["name"], client_ip()
    enrolled = auth.enrolled(account)
    if not auth.has_second_factor(account):
        abort(409, "This account has no second factor to check.")
    credential_gate.password(account, "second-factor check", None, data)
    method = check.text(data, "method", max_length=20)
    code = check.text(data, "code", max_length=40)
    named = method if method in (*auth.factors(), recovery.METHOD) else "unknown"  # only a known name is logged
    digits = code.replace(" ", "")
    if method == recovery.METHOD:
        passed = bool(auth.factor("totp") and recovery.available(account) and recovery.use(user, code) is not None)
    elif method == "email":
        plugin = auth.factor("email")
        passed = bool(
            isinstance(plugin, email_code.EmailCode)
            and "email" in enrolled
            and digits.isdigit()
            and plugin.verify_keyed(step_up.mail_key(user), digits)
        )
    else:
        plugin = auth.factor(method)
        passed = bool(plugin and method in enrolled and digits.isdigit() and plugin.verify(user, account, digits))
    if not passed:
        accounts.THROTTLE.failed(ip, user)
        log("second-factor check refused", detail=named, ok=False)
        abort(400, "The code is not correct, or it has expired.")
    ends = step_up.grant(user, method, account["session_version"])
    log("confirmed it's you", detail=named)
    return ok({"fresh_for_seconds": step_up.window(), "expires_at": int(ends)})


@blueprint.post("/credential-step-up/passkey/options")
def credential_step_up_passkey_options() -> Response:
    """Options for checking one of the account's passkeys as the fresh check, bound to this account and session."""
    check.body()
    account = credential_gate.person("second-factor check", None)
    rows = passkeys.of(account)
    if not rows:
        abort(409, "This account has no passkey.")
    try:
        options, challenge = passkeys.authentication_options(rows)
    except passkeys.PasskeyError as error:
        abort(error.status, str(error))
    token = passkeys.start("step_up", challenge, user=g.user["name"], sid=session.get("sid"))
    return ok({"ceremony": token, "options": options})


@blueprint.post("/credential-step-up/passkey")
def credential_step_up_passkey() -> Response:
    """The fresh check with a passkey, after the account's password ({"password", "ceremony", "credential"}): it counts
    as a fresh second-factor check, as a code does. A wrong password is refused before the passkey is looked at; a
    failed passkey counts like a wrong code."""
    data = check.body()
    account = credential_gate.person("second-factor check", None)
    user, ip = g.user["name"], client_ip()
    if not passkeys.has_any(account):
        abort(409, "This account has no passkey.")
    credential_gate.password(account, "second-factor check", None, data)
    challenge = passkeys.take(data.get("ceremony"), "step_up", user=user, sid=session.get("sid"))
    try:
        if challenge is None:
            raise passkeys.failed()
        passkeys.verify(challenge, data.get("credential"), username=user, ip=ip)
    except passkeys.PasskeyError as error:
        accounts.THROTTLE.failed(ip, user)
        log("second-factor check refused", detail=passkeys.METHOD, ok=False)
        abort(error.status, str(error))
    ends = step_up.grant(user, passkeys.METHOD, account["session_version"])
    log("confirmed it's you", detail=passkeys.METHOD)
    return ok({"fresh_for_seconds": step_up.window(), "expires_at": int(ends)})


def _no_store(response: Response) -> Response:
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return response


@blueprint.post("/instances/<name>/admin-password/reveal")
@require("instances.credentials")
def reveal_admin_password(name: str) -> Response:
    existing(name)
    _confirmed_by_password("admin password reveal", name)
    try:
        password = admin_credential.reveal(name)
    except admin_credential.Uncertain:
        log("admin password reveal refused: the last change is uncertain", instance=name, ok=False)
        abort(
            409,
            f"The last change of the password may or may not have reached {frameworks.title_of(name)}. No password is "
            "shown. Set a new one to finish it.",
        )
    except admin_credential.Pending:
        abort(409, "A change of the password is not finished. Set a new password to finish it.")
    except vault.VaultError:
        log("admin password reveal failed: cannot be read", instance=name, ok=False)
        abort(500, "The password cannot be read.")
    log("admin password revealed", instance=name)
    return _no_store(ok({"login": store.read_env(name).get("ODOO_ADMIN_LOGIN") or "admin", "admin_password": password}))


@blueprint.post("/instances/<name>/master-password/reveal")
@require("instances.credentials")
def reveal_master_password(name: str) -> Response:
    """The master password: super admins only, each time with a reason that goes to the audit log."""
    existing(name)
    if g.user["role"] != "super_admin":
        log("master password reveal refused: not a super admin", instance=name, ok=False)
        abort(403, "Only a super admin can read the master password.")
    data = check.body()
    reason = check.text(data, "reason", max_length=30)
    if reason not in MASTER_REASONS:  # a fixed list: free text is never written to the audit log
        abort(400, "Choose a reason: " + ", ".join(MASTER_REASONS) + ".")
    reference = check.text(data, "reference", max_length=20)
    if reference and not TICKET_RE.fullmatch(reference):
        abort(400, "The reference is a ticket number such as 4521 or OPS-4521.")
    _confirmed_by_password("master password reveal", name)
    try:
        password = admin_credential.reveal_master(name)
    except vault.VaultError:
        log("master password reveal failed: cannot be read", instance=name, ok=False)
        abort(500, "The password cannot be read.")
    log(
        "master password revealed",
        instance=name,
        detail=f"reason: {reason}" + (f", ticket {reference}" if reference else ""),
    )
    return _no_store(ok({"master_password": password}))


MASTER_REASONS = ("restore", "incident", "support-request", "migration", "audit", "security-review")
TICKET_RE = re.compile(r"(?:[A-Za-z]{1,10}-)?[0-9]{1,10}")  # only the shape of a ticket number: no free text


@blueprint.post("/instances/<name>/admin-password/rotate")
@require("instances.credentials")
def rotate_admin_password(name: str) -> Response:
    existing(name)
    _confirmed_by_password("admin password change", name)
    if jobs.unfinished(name):
        abort(409, "This instance is busy. Try again when its current work has finished.")
    job = jobs.start(name, "Change the admin password", "credentials", admin_credential.rotate, name,
                     user=g.user["name"])  # fmt: skip
    log("admin password change started", instance=name)
    return _accepted(job)


@blueprint.get("/instances/<name>/logs")
@require("instances.logs")
def odoo_log(name: str) -> Response:
    lines = check.whole_number(
        request.args.get("lines", str(settings.log_view_lines)), "lines", minimum=1, maximum=5000
    )
    offered = logs.names(existing(name))
    if offered is not logs.NAMES:
        return ok({"text": "".join(logs.tail(name, offered[0], lines)).rstrip() if offered else ""})
    return ok({"text": odoo.recent_log(name, lines) or ""})


# ---------------------------------------------------------------- creating


def _plan_name(repo: str, branch: str, custom_name: str, version: str = "", edition: str = "") -> tuple[str, str]:
    return naming.plan_name(repo, branch, custom_name, version, edition)


def _usable_backup(file_name: str, version: str, edition: str, instance: str | None = None) -> str:
    """`file_name` when that backup exists, the caller may use it and it fits Odoo `version` and `edition`.

    A backup of `instance` itself needs nothing more than the action's permission; any other backup (another
    instance's, an earlier deleted instance's of the same name, or one to start a new instance from) also needs
    backups.manage, which shows every backup."""
    # the permission first: without backups.manage, other instances' backups must not even be found (404 or not)
    match = backups.FILE_RE.match(file_name)
    found = next((b for b in backups.all_backups() if b["file"] == file_name), None) if match else None
    if instance is None or found is None or not backups.belongs_to(instance, found):
        refuse_unless("backups.manage", f"use backup {file_name[:80]}" + (f" for {instance}" if instance else ""))
    if found is not None and not (instance is not None and backups.belongs_to(instance, found)):
        # another instance's backup, or a deleted one's: its access applies too (restricted project, locked branch),
        # also once that instance is gone (the project and branch recorded in the backup)
        refuse_unusable(found, f"use backup {file_name[:80]}")
    path = check.backup_file(file_name)  # 404 for an unknown file or anything that is not a backup name
    problem = backups.problem(path.name, version, edition)
    if problem:
        abort(400, problem)
    return path.name


@blueprint.get("/instance-plan")
@require("instances.create")
def plan() -> Response:
    """What a new instance would be called, before it is created. `framework`: of another framework than the default,
    with these `apps` (names)."""
    custom_name = check.custom_name(check.text(request.args, "name", max_length=40))
    version = check.text(request.args, "version", max_length=10)
    framework_id = check.text(request.args, "framework", default=frameworks.DEFAULT, max_length=40)
    if framework_id == frameworks.DEFAULT:
        name, database = _plan_name(
            check.text(request.args, "repo"),
            check.text(request.args, "branch"),
            custom_name,
            version,
            check.text(request.args, "edition", max_length=20),
        )
    else:
        framework = _for_new(framework_id)
        apps = check.text(request.args, "apps", max_length=2000)
        title = framework.name_with(apps.split(",")) if apps else framework.manifest.name
        name, database = naming.plan_name("", "", custom_name, version, plain=naming.slug(title))[0], ""
    stage = check.one_of(
        check.text(request.args, "stage", default=stages.DEFAULT, max_length=20), stages.STAGES, STAGE_MESSAGE
    )
    return ok(
        {
            "name": name,
            "database": database,
            "login": "admin",
            "defaults": stages.defaults(stage),
            "stage_defaults": {each: stages.defaults(each) for each in stages.STAGES},
            "production": production_capacity(),
            "servers": servers.choices(),  # where a new instance may go (the main server first)
            "engines": engines.offered(),  # docker, and kubernetes while its beta is on
        }
    )


STAGE_MESSAGE = "Choose a stage: production, staging or development."


@blueprint.get("/repositories/modules")
@require("instances.create")
def repository_modules() -> Response:
    """The Odoo modules of a repository's branch (its submodules' too), read from the panel's copy of the repository
    without creating anything (for API users: the panel's own form offers Odoo's apps only)."""
    address = check.repo_address(check.text(request.args, "url"))
    branch = check.branch(check.text(request.args, "branch", default="main"))
    found, unseen = _project_of_code(address)
    unseen_branch = _unseen_branch(found, branch)
    if found is not None:  # the same access as creating an instance of that branch
        asked = access_check.UNUSED_BRANCH if unseen_branch else branch
        _refuse_in_branch("instances.create", found, asked, f"list the modules of {found['id']} {branch}")
    else:
        refused = access.refusal(g.user, "instances.create", None)
        if refused is not None:
            log("refused: list the modules of a repository outside every project", ok=False, detail=refused[1])
            abort(*refused)
    try:
        result = access_check.as_seen(
            address, branch, unseen, unseen_branch,
            partial(repository_module_list.of_branch, refresh=request.args.get("refresh") == "true"),
        )  # fmt: skip
    except repository_module_list.BranchMissing as error:
        abort(404, str(error))
    except mirror.GitError as error:
        abort(502, str(error))
    return ok(result)


@blueprint.get("/odoo-apps")
@require("instances.create")
def standard_apps() -> Response:
    """The standard Odoo apps the module picker offers for a version and edition (instances/odoo_apps.py)."""
    raw = [part.strip() for value in request.args.getlist("version") for part in value.split(",") if part.strip()]
    versions = list(dict.fromkeys(raw))
    if len(versions) > settings.apps_max_versions:
        abort(400, f"Name at most {settings.apps_max_versions} Odoo versions (APPS_MAX_VERSIONS).")
    if any(len(version) > 20 for version in versions):
        abort(400, "The field 'version' is too long.")
    edition = check.one_of(
        check.text(request.args, "edition", default="community", max_length=20),
        ("community", "enterprise"),
        "Choose Community or Enterprise.",
    )
    if len(versions) > 1:
        shown = odoo_apps.apps_for(versions, edition)
    else:
        shown = odoo_apps.apps(versions[0] if versions else "", edition)
    return ok(shown, meta={"max_modules": settings.max_initial_modules, "max_versions": settings.apps_max_versions})


def production_capacity() -> dict[str, Any]:
    """How many production instances there may be and are, and why one more is refused (None when it is not)."""
    named = stages.production_instances()
    shown = access.visible_instances(g.user, named)
    refusal = stages.production_refusal()
    if len(shown) < len(named) and refusal:  # instances of shut projects are not named: only how many there are
        refusal = (
            f"This server allows {stages.production_limit()} production instance"
            f"{'' if stages.production_limit() == 1 else 's'}, and {len(named)} are in production already. "
            "Move one to staging or development first, or raise Production instances at most (Settings, Instances)."
        )
    return {"limit": stages.production_limit(), "instances": shown, "refusal": refusal}


@blueprint.get("/instance-quota")
@require("instances.view")
def quota() -> Response:
    return ok(quotas.usage(g.user["name"]))


@blueprint.post("/instances")
@require("instances.create")
def create() -> Response:
    data = check.body()
    framework_id = check.text(data, "framework", default=frameworks.DEFAULT, max_length=40)
    if framework_id != frameworks.DEFAULT:
        return _create_with_apps(framework_id, data)
    repo = check.repo_address(check.text(data, "repo"), required=False)
    found, unseen = _project_of_code(repo) if repo else (None, False)
    branch = check.branch(check.text(data, "branch", default="main"))
    version = check.one_of(check.text(data, "version"), odoo.versions(), "Choose an Odoo version from the list.")
    edition = check.one_of(check.text(data, "edition"), ("community", "enterprise"), "Choose Community or Enterprise.")
    custom_name = check.custom_name(check.text(data, "name", max_length=40))
    if edition == "enterprise" and not addons.available(version):
        abort(400, f"Odoo {version} Enterprise is not available on this server.")
    stage = check.one_of(check.text(data, "stage", default=stages.DEFAULT, max_length=20), stages.STAGES, STAGE_MESSAGE)
    from_backup = check.text(data, "from_backup", max_length=200) or None
    if developer_token() and (stage != stages.DEVELOPMENT or from_backup):
        refuse_developer_token(f"create a {stage} instance", "only development instances, without a backup.")
    unseen_branch = _unseen_branch(found, branch)
    if found is None and (repo or not check.text(data, "project", max_length=40)):
        refuse_not_offered("create an instance")
    plain_id: str | None = None
    new_project = ""
    if not repo:
        found, plain_id, new_project = _plain_project(data, custom_name, frameworks.DEFAULT, stage)
    elif found is not None:  # an instance of a project's branch: the caller's access in that branch
        asked = access_check.UNUSED_BRANCH if unseen_branch else branch
        _refuse_in_branch("instances.create", found, asked, f"create an instance of {found['id']} {branch}", stage)
    else:  # a repository with no project yet: its project is made with the instance
        refused = access.refusal(g.user, "instances.create", None)
        if refused is not None:
            log("refused: create an instance outside every project", ok=False, detail=refused[1])
            abort(*refused)
    if repo:
        _refuse_unreachable(repo, branch, unseen, unseen_branch, "create an instance")
    if from_backup:
        refuse_unless("instances.restore", "create an instance from a backup")
        if found is not None:
            _refuse_in_branch("instances.restore", found, branch, "create an instance from a backup", stage)
        from_backup = _usable_backup(from_backup, version, edition)
    keep_data = check.flag(data, "keep_data")
    if keep_data and not from_backup:
        abort(400, '"keep_data" goes with "from_backup".')
    if keep_data and from_backup:
        planned = _plan_name(repo, branch, custom_name, version, edition)[0]
        kept = _keep_data_refusal(from_backup, planned, found, branch, stage)
        if kept:
            log(f"instance creation refused (keep the data of {from_backup})", ok=False, detail=kept[1])
            abort(403 if kept[0] == "rights" else 409, kept[1])
    key = request_key("create", data)
    with quotas.LOCK:  # until the job is registered: from then on it counts toward the limits
        if (same := jobs.same_request(key)) is not None:  # sent twice: the first one's creation, not a second one
            return _accepted(same)
        with _project_for(new_project, frameworks.DEFAULT, odoo_version=version, edition=edition) as made:
            return _start_creation(
                data, repo, branch, version, edition, custom_name, from_backup, stage,
                project=plain_id or made, request=key, keep_data=keep_data,
            )  # fmt: skip


def _keep_data_refusal(
    file: str, name: str, project: Mapping[str, Any] | None, branch: str, stage: str
) -> tuple[str, str] | None:
    """Why the new instance `name` may not keep the data of the backup `file` as it is, for this caller too: (code, a
    sentence); None when it may."""
    found = backups.FILE_RE.match(file)
    assert found is not None  # _usable_backup
    refused = restore_copy.keep_refusal(file, found["instance"], name, project, stage)
    if refused:
        return refused
    denied = restore_copy.keep_rights_refusal(g.user, file, project, branch)
    return ("rights", denied[1]) if denied else None


@blueprint.get("/instance-plan/keep-data")
@require("instances.restore")
def keep_data_offer() -> Response:
    """Whether a new instance from the backup `file` may keep its data as it is ("keep_data" of POST /instances): with
    the `name`, `repo` and `branch` or `project`, `version`, `edition` and `stage` it would be created with."""
    version = check.text(request.args, "version", max_length=10)
    edition = check.text(request.args, "edition", default="community", max_length=20)
    file = _usable_backup(check.text(request.args, "file", max_length=200), version, edition)
    repo = check.repo_address(check.text(request.args, "repo"), required=False)
    branch = check.branch(check.text(request.args, "branch", default="main"))
    stage = check.one_of(
        check.text(request.args, "stage", default=stages.DEFAULT, max_length=20), stages.STAGES, STAGE_MESSAGE
    )
    if repo:
        found = projects.by_repository(github.repo_name(repo) or "")
    else:
        found, branch = projects.get(check.text(request.args, "project", max_length=40)), ""
    if found is not None:
        _refuse_in_branch("instances.create", found, branch, f"plan an instance of {found['id']}", stage)
    custom_name = check.custom_name(check.text(request.args, "name", max_length=40))
    planned = _plan_name(repo, branch, custom_name, version, edition)[0]
    refused = _keep_data_refusal(file, planned, found, branch, stage)
    instance = backups.FILE_RE.match(file)["instance"]  # type: ignore[index]
    return ok({"offered": refused is None, "instance": instance, "code": refused and refused[0],
               "reason": refused and refused[1]})  # fmt: skip


def _plain_project(
    data: Mapping[str, Any], custom_name: str, framework_id: str, stage: str
) -> tuple[dict[str, Any] | None, str | None, str]:
    """The project of a new instance without a repository of its own: (the project, its id, "") for one that exists, or
    (None, None, the name) for one to make with the instance. Refused when the caller may not create in it."""
    plain_id = check.text(data, "project", max_length=40) or None
    new_project = projects.clean_name(check.text(data, "new_project", max_length=80))
    if plain_id and new_project:
        abort(400, "Choose a project for this instance, or give a name to make a new one, not both.")
    if not plain_id and not new_project:  # no instance is left outside a project: it gets one named after it
        base = projects.clean_name(custom_name) or "New project"
        new_project = next(
            n for n in [base, *(f"{base} {k}" for k in range(2, 1000))] if projects.name_owner(n) is None
        )
    if plain_id:
        found = projects.get(plain_id)
        if found is None or not projects.is_plain(found):
            abort(404, "Choose one of your projects without a repository, or give a name to make a new one.")
        _refuse_in_branch("instances.create", found, "", f"create an instance of {found['id']}", stage)
        if projects.framework_of(found) != framework_id:
            abort(
                409, f"The instances of {found['name']} run something else. Choose another project or make a new one."
            )
        return found, plain_id, ""
    # like an instance of a repository with no project yet: the project is made with the instance
    refused = access.refusal(g.user, "instances.create", None)
    if refused is not None:
        log("refused: create a project for a new instance", ok=False, detail=refused[1])
        abort(*refused)
    if projects.name_owner(new_project) is not None:
        abort(409, f"Another project is already called \u201c{new_project}\u201d. Choose another name.")
    return None, None, new_project


@contextlib.contextmanager
def _project_for(new_project: str, framework_id: str, *, odoo_version: str, edition: str) -> Iterator[str | None]:
    """The id of the project made for a new instance (None without `new_project`); it goes again when the creation is
    refused."""
    if not new_project:
        yield None
        return
    try:
        made = projects.create_plain(
            name=new_project, odoo_version=odoo_version, edition=edition, framework=framework_id, user=g.user["name"]
        )["id"]
    except projects.ProjectError as error:
        abort(error.status, str(error))
    log("Create project", detail=made)
    try:
        yield made
    except BaseException:
        projects.remove(made)
        raise


NOT_FOR_APPS = (
    "repo", "branch", "edition", "demo", "install_modules", "modules", "starter_data", "from_backup", "keep_data",
)  # fmt: skip
"""What only an instance with a folder of code can be given."""


def refuse_not_offered(what: str) -> None:
    """Refused while the default framework is switched off for new instances: nothing outside the projects that exist."""
    refused = frameworks.not_offered()
    if refused:
        log(f"refused: {what} (not offered)", ok=False)
        abort(409, refused)


def _for_new(framework_id: str) -> Framework:
    try:
        return frameworks.for_new(framework_id)
    except frameworks.UnknownFramework:
        abort(400, "This panel does not offer that framework for new instances. GET /frameworks lists what it offers.")


def _create_with_apps(framework_id: str, data: Mapping[str, Any]) -> Response:
    """Create an instance of a framework whose code is a set of apps, built into an image (instances/built_code.py)."""
    framework = _for_new(framework_id)
    title = framework.manifest.name
    given = [key for key in NOT_FOR_APPS if data.get(key)]
    if given:
        abort(400, f"New instances of {title} cannot be given: {', '.join(given)}.")
    source = check.text(data, "copy_of", max_length=60)
    if source:
        data = _copying(source, framework_id, data)
    version = check.one_of(
        check.text(data, "version"), framework.versions(), f"Choose a version of {title} from the list."
    )
    custom_name = check.custom_name(check.text(data, "name", max_length=40))
    stage = check.one_of(check.text(data, "stage", default=stages.DEFAULT, max_length=20), stages.STAGES, STAGE_MESSAGE)
    if developer_token() and stage != stages.DEVELOPMENT:
        refuse_developer_token(f"create a {stage} instance", "only development instances.")
    for key in ("auto_update", "auto_upgrade"):
        if check.flag(data, key):
            abort(400, f"Instances of {title} do not update by themselves yet: send {key} false or leave it out.")
    if check.text(data, "server", default=servers.MAIN, max_length=20) != servers.MAIN:
        abort(400, f"{title} instances run on the main server only.")
    if check.text(data, "engine", default=engines.DOCKER, max_length=20) != engines.DOCKER:
        abort(400, f"{title} instances cannot run on that engine.")
    if source:
        if stage == stages.PRODUCTION:
            abort(400, "A copy of production is a staging or a development instance.")
        apps = framework.apps_of(store.read_env(source))  # the code production runs, which was accepted there
    else:

        def refuse_invalid(found: list[dict[str, str]]) -> None:
            if problem := framework.apps_problem(found, version):
                abort(400, problem)

        apps = _apps(data, refuse_invalid)
        cannot = framework.server_problem()
        if cannot:
            log("instance creation refused (this server)", ok=False, detail=cannot.text[:300])
            abort(409, cannot.text)
    _, plain_id, new_project = _plain_project(data, custom_name, framework_id, stage)
    key = request_key("create", data)
    with quotas.LOCK:
        if (same := jobs.same_request(key)) is not None:
            return _accepted(same)
        with _project_for(new_project, framework_id, odoo_version="", edition="") as made:
            project = plain_id or made
            refuse_unlinked("creating instances", "instance creation refused (panel not linked)")
            waits = _refuse_over_capacity("instance creation refused (running instances)", stage, g.user["name"])
            _refuse_over_memory(stage, project, "", "", framework)
            _refuse_production(data, stage, project, "", "")
            _claim_quota()
            plan_data = planning.build_with_apps(
                framework,
                version=version,
                apps=apps,
                stage=stage,
                user=g.user["name"],
                switches=_switches(data, stage),
                custom_name=custom_name,
                project=project or "",
                copy_of=source,
            )
            chosen = (
                f"{title} {version}, {stage}{f', a safe copy of {source}' if source else ''}: "
                + ", ".join(f"{app['name']} {app['ref']}" for app in apps)[:300]
            )
            return _begin(plan_data, waits, key, chosen, chosen)


def _copying(source: str, framework_id: str, data: Mapping[str, Any]) -> dict[str, Any]:
    """The request for a safe copy of the production instance `source`, with what follows from that one: its version,
    its code and, unless another was chosen, its project. Refused unless the caller may restore `source`: a copy shows
    its data. Into another project it also needs the right to download the backups of `source`."""
    if developer_token():
        refuse_developer_token(f"copy {source[:60]}", "only development instances, without a copy of another one.")
    # the right to see it first: whether it exists is not for everybody
    refuse_unless("instances.restore", f"copy {source[:60]}", check.instance_name(source))
    env = store.read_env(existing(source))
    if data.get("apps") or data.get("version"):
        abort(400, "A copy has the version and the apps of production: leave out version and apps.")
    if frameworks.id_of(env) != framework_id:
        abort(409, f"{source} runs something else.")
    if not stages.is_production(env):
        abort(409, f"{source} is not a production instance: only production is copied.")
    own = env.get("PROJECT", "")
    project = {} if data.get("project") or data.get("new_project") else {"project": own}
    _refuse_elsewhere(source, own, {**data, **project}.get("project"))
    return {**data, **project, "version": frameworks.of(source).version_of(env)}


def _refuse_elsewhere(source: str, own: str, project: Any) -> None:
    """A copy of `source`, of project `own`, in another one: its people would see production's data, as after a download
    and an upload."""
    if not own or project != own:
        refuse_unless("backups.manage", f"copy {source} into another project", source)


def _refresh_of(name: str) -> tuple[Callable[..., Any], tuple[Any, ...]]:
    """The job that refreshes a safe copy: for whoever may make one of the same production instance there."""
    env = store.read_env(name)
    source = env.get(built_code.COPY_OF, "")
    if source and store.exists(source):  # the right first: what became of it is not for everybody
        refuse_unless("instances.restore", f"copy {source}", source)
        _refuse_elsewhere(source, store.read_env(source).get("PROJECT", ""), env.get("PROJECT", ""))
    problem = built_code.refresh_problem(name)
    if problem:
        abort(409, problem)
    return built_code.refresh, (name,)


A_RELEASE = re.compile(r"v\d+\.\d+\.\d+")  # as frameworks/frappe/apps.py has it: a tag, not a branch


def _apps(data: Mapping[str, Any], refuse_invalid: Callable[[list[dict[str, str]]], None]) -> list[dict[str, str]]:
    """The apps a request names. One whose repository is a project's needs the caller's access there, as an instance
    of that project does: the panel can read repositories the caller cannot. So does one of no project
    (refuse_repository); only the apps the panel itself offers are everybody's. `refuse_invalid`: aborts, or raises, when
    they do not go together; asked before any repository is."""
    given = data.get("apps")
    if not isinstance(given, list) or not given or not all(isinstance(one, dict) for one in given):
        abort(400, "Send the apps as a list, each with its name, url and ref (a release or a branch).")
    offered = {github.repo_id(address) for address in settings.frappe_offered.values()}
    found: list[dict[str, str]] = []
    for one in given:
        app = {key: check.text(one, key, max_length=length) for key, length in (("name", 60), ("ref", 100))}
        app["url"] = check.repo_address(check.text(one, "url"))
        found.append(app)
    refuse_invalid(found)
    for app in found:
        address, ref = app["url"], app["ref"]
        if github.repo_id(address) in offered:
            owner, unseen = projects.by_repository(github.repo_name(address) or ""), False
        else:
            owner, unseen = _project_of_code(address)
        unseen_branch = _unseen_branch(owner, ref)
        if owner is not None:
            asked = access_check.UNUSED_BRANCH if unseen_branch else ref
            _refuse_in_branch("instances.create", owner, asked, f"use the code of {owner['id']} {ref}")
        if github.repo_id(address) not in offered:
            branch = "" if A_RELEASE.fullmatch(ref) and not unseen_branch else ref
            _refuse_unreachable(address, branch, unseen, unseen_branch, f"use the code of the app {app['name']}")
    return found


def request_key(what: str, data: Mapping[str, Any], name: str = "") -> str:
    """What makes two API requests the same one sent twice: the caller, what it asks for and on which instance, and
    the body it sends (jobs.same_request)."""
    body = json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(f"{g.user['name']}\n{what}\n{name}\n{body}".encode()).hexdigest()


def _project_of_code(address: str) -> tuple[dict[str, Any] | None, bool]:
    """(the project whose repository this is, False); (None, True) for one of a project the caller does not see: it is
    answered as a repository that does not exist."""
    unseen = unseen_repository(address)
    return None if unseen else projects.by_repository(github.repo_name(address) or ""), unseen


def _unseen_branch(project: Mapping[str, Any] | None, branch: str) -> bool:
    """Whether the caller does not see this branch of the project: it is answered as one that does not exist."""
    refused = access.refusal(g.user, "instances.create", project, branch) if project is not None else None
    return refused is not None and refused[0] == 404


def _allowed_submodule(name: str, address: str) -> bool:
    """Whether the code of the instance may use this repository as a submodule (Projects allowed as submodules), also
    when it is of a project the caller does not see."""
    addons = store.addons_dir(name)
    try:
        submodule_guard.check_scope(address, submodule_guard.home_of(addons))
    except submodule_guard.SubmoduleRefused:
        return False
    return True


def _refuse_unreachable(address: str, branch: str, unseen: bool, unseen_branch: bool, what: str) -> None:
    """409 when the panel cannot read the repository or it has no such branch, with the same words when the caller does
    not see them (repos/access_check.py unreachable)."""
    problem = access_check.unreachable(address, branch, unseen=unseen, unseen_branch=unseen_branch)
    if problem:
        log(f"refused: {what}", ok=False, detail=problem[:300])
        abort(409, problem)
    if unseen or unseen_branch:  # the question is switched off: nothing is made of them all the same
        abort(*access.NO_SUCH_REPOSITORY)


def _refuse_in_branch(
    permission: str, project: Mapping[str, Any], branch: str, what: str, stage: str | None = None
) -> None:
    """403 (404 when the branch is hidden from the caller) unless the caller has `permission` in the project's
    branch (projects/access.py), audit-logged. `stage`: also in this stage, the one a new instance gets, which may
    differ from its branch's."""
    found = access.refusal(g.user, permission, project, branch)
    if found is None and stage:
        found = access.refusal(g.user, permission, project, branch, stage=stage)
    if found is not None:
        log(f"refused: {what}", ok=False, detail=found[1])
        abort(*found)


def _starter_data(
    data: Mapping[str, Any],
    project_id: str | None,
    repo: str,
    branch: str,
    stage: str,
    version: str,
    copied: bool,
    edition: str = "",
) -> dict[str, Any] | None:
    """The starter data template a new instance gets (starter_data/): the one picked ("starter_data": an id, or null
    for none), checked against the rule of its project's stage and branch; left out: the rule's own. None for an
    instance started from a backup or a copy of production (its data comes from there)."""
    from sudoo import starter_data

    if copied:
        if data.get("starter_data") not in (None, ""):
            abort(400, "Starter data is for new, empty databases; this instance starts from a backup or a copy.")
        return None
    project = projects.get(project_id) if project_id else None
    if project is None and repo:
        project = projects.by_repository(str(github.repo_name(repo) or ""))
    requested = data.get("starter_data", starter_data.UNSET)
    try:
        chosen = starter_data.resolve(project, branch if project else "", stage, version, requested, edition)
    except starter_data.StarterDataError as error:
        log("instance creation refused (starter data)", ok=False, detail=str(error)[:300])
        abort(error.status, str(error))
    return starter_data.plan_entry(chosen) if chosen else None


def _start_creation(
    data: Mapping[str, Any],
    repo: str,
    branch: str,
    version: str,
    edition: str,
    custom_name: str,
    from_backup: str | None,
    stage: str,
    project: str | None = None,
    from_production: str | None = None,
    request: str | None = None,
    keep_data: bool = False,
) -> Response:
    """Check the limits and start the creation (the caller holds quotas.LOCK). `project`: the project's id when the
    instance is made for one of its branches (web/v1/projects.py); `from_production`: see planning.build; `request`:
    the request_key of the API request (the same request sent again answers with this creation); `keep_data`: the data of
    `from_backup` stays as it is, which the caller has checked (_keep_data_refusal)."""
    refuse_unlinked("creating instances", "instance creation refused (panel not linked)")
    modules = check.initial_modules(data)  # before anything counts toward the limits
    if edition != "enterprise" and modules:
        enterprise_note = odoo_apps.enterprise_message(modules)
        if enterprise_note:
            abort(400, enterprise_note)
    starter = _starter_data(data, project, repo, branch, stage, version, bool(from_backup or from_production), edition)
    server_id = _placement(data, project, repo, from_backup, from_production)
    engine = check.one_of(
        check.text(data, "engine", default=engines.DOCKER, max_length=20),
        engines.offered(),
        "Choose an engine this panel offers (Kubernetes is a beta: KUBERNETES_ENGINE_BETA).",
    )
    if keep_data and server_id != servers.MAIN:
        abort(409, "Only an instance on the main server can keep the data of a backup as it is.")
    if engine != engines.DOCKER and server_id != servers.MAIN:
        abort(400, "The Kubernetes engine (beta) runs instances of the main server only.")
    if engine != engines.DOCKER and edition == "enterprise":
        abort(400, "Enterprise instances cannot run on the Kubernetes engine yet (beta).")
    waits = False
    if server_id == servers.MAIN:  # another server's agent checks its own running instances
        waits = _refuse_over_capacity("instance creation refused (running instances)", stage, g.user["name"])
        _refuse_over_memory(stage, project, repo, branch)
    _refuse_production(data, stage, project, repo, branch)
    _claim_quota()
    switches = _switches(data, stage)
    plan_data = planning.build(
        repo=repo,
        branch=branch,
        version=version,
        edition=edition,
        stage=stage,
        user=g.user["name"],
        switches=switches,
        custom_name=custom_name,
        demo=check.flag(data, "demo"),
        install_modules=check.flag(data, "install_modules"),
        modules=modules,
        from_backup=from_backup,
        from_production=from_production,
        project=project,
        starter_data=starter,
        keep_data=keep_data,
    )
    if engine != engines.DOCKER:
        plan_data["engine"] = engine
    if server_id != servers.MAIN:
        return _start_remote_creation(server_id, plan_data)
    chosen = f"Odoo {version} {edition}, {stage}" + (", data kept as it is" if keep_data else "")
    detail = (
        chosen
        + ("" if repo else " (plain, no repository)")
        + (f" from {from_backup}" if from_backup else "")
        + (f" from a copy of {from_production}" if from_production else "")
        + (f", modules: {', '.join(modules)[:300] or 'none'}" if modules is not None else "")
    )
    return _begin(plan_data, waits, request, chosen, detail)


def _begin(plan: dict[str, Any], waits: bool, request: str | None, chosen: str, detail: str) -> Response:
    """Start the creation, or put it in the capacity queue. `chosen`, `detail`: for the audit log."""
    name = plan["name"]
    if waits:
        waiting = queue.enqueue_create(plan, g.user["name"], g.user["name"], access.role_permissions(g.user))
        log("Create instance (waiting for capacity)", instance=name, detail=chosen)
        return _queued(waiting)
    job = planning.start(plan, g.user["name"])
    job.request_key = request
    log("Create instance", instance=name, detail=detail)
    response = _accepted(job)
    response.headers["Content-Location"] = f"{PREFIX}/instances/{name}"
    return response


def _refuse_production(data: Mapping[str, Any], stage: str, project: str | None, repo: str, branch: str) -> None:
    """For a new production instance: within the limits, and neither deleted nor paused by itself."""
    if stage != stages.PRODUCTION:
        return
    refused = stages.production_refusal() or _project_production_refusal(project, repo, branch)
    if refused:
        log("instance creation refused (production instances)", ok=False, detail=refused)
        abort(409, refused)
    if data.get("delete_after_days", 0) != 0:
        abort(400, PRODUCTION_LIFETIME)
    if check.flag(data, "auto_pause"):
        abort(400, PRODUCTION_PAUSE)


def _claim_quota() -> None:
    try:
        quotas.claim(g.user["name"])
    except quotas.QuotaError as error:
        g.retry_after = error.retry_after
        log("instance creation refused (limit)", ok=False, detail=error.message)
        abort(error.status, error.message)


def _switches(data: Mapping[str, Any], stage: str) -> dict[str, Any]:
    """The automation switches of a new instance: the stage's defaults (stages.defaults: the panel's AUTO_PAUSE,
    AUTO_UPDATE, AUTO_UPGRADE; production never pauses and gets new code only when PRODUCTION_AUTO_UPDATE says) unless
    sent."""
    defaults = stages.defaults(stage)
    return {
        "delete_after_days": (
            check.days(data, "delete_after_days") if "delete_after_days" in data else defaults["delete_after_days"]
        ),
        **{key: check.flag(data, key, bool(defaults[key])) for key in ("auto_update", "auto_upgrade", "auto_pause")},
    }


def _refuse_over_memory(
    stage: str, project: str | None, repo: str, branch: str, framework: Framework | None = None
) -> None:
    """409 when the memory the new instance reserves (its stage's reservations, or the limits its stage, project and
    branch give it) would take the instances' total above what this server can spare for them
    (RESOURCES_RESERVATION_CHECK)."""
    found = (
        projects.get(project) if project else (projects.by_repository(github.repo_name(repo) or "") if repo else None)
    )
    refused = resources.creation_refusal(stage, resources.new_limits(stage, found, branch if found else ""), framework)
    if refused:
        log("instance creation refused (memory)", ok=False, detail=refused)
        abort(409, refused)


def _placement(
    data: Mapping[str, Any], project: str | None, repo: str, from_backup: str | None, from_production: str | None
) -> str:
    """The server the new instance goes to (premium/servers.py): the one asked for ("server"), else the project's
    default server, else this one. 400/409/503 when it cannot go there, 402 without several servers."""
    requested = check.text(data, "server", max_length=20) or None
    found = (
        projects.get(project) if project else (projects.by_repository(github.repo_name(repo) or "") if repo else None)
    )
    try:
        return servers.choose(requested, found, from_backup=from_backup, from_production=from_production)
    except servers.Refused as error:
        log("instance creation refused (server)", ok=False, detail=error.message[:200])
        abort(error.status, error.message)


def _start_remote_creation(server_id: str, plan_data: dict[str, Any]) -> Response:
    """Pass a planned creation to the agent of another server: its job runs there."""
    store.release_ports(plan_data.pop("ports"))  # the other server reserves its own
    try:
        job = servers.start_remote(server_id, plan_data, g.user["name"])
    except servers.Refused as error:
        abort(error.status, error.message)
    log(
        "Create instance",
        instance=plan_data["name"],
        detail=f"Odoo {plan_data['version']} {plan_data['edition']}, {plan_data['stage']}, "
        f"on {servers.reference(server_id)['name']}",
    )
    response = ok(job, status=202)
    response.headers["Location"] = f"{PREFIX}/jobs/{job['id']}"
    response.headers["Content-Location"] = f"{PREFIX}/instances/{plan_data['name']}"
    return response


# ---------------------------------------------------------------- changing


@blueprint.patch("/instances/<name>")
@require("instances.operate")
def change(name: str) -> Response:
    """Change only the settings that are sent; the others keep their value.

    A lifetime that makes the instance expire sooner than now (also from "keep" to any number of days) deletes it
    sooner, so it needs instances.delete as well.

    "stage" moves the instance to another stage (instances/stages.py), which needs projects.manage, as moving its branch
    does. Into production: refused beyond
    stages.production_limit(); the instance is then kept (lifetime "keep") and no longer pauses when idle. Out of
    production: only with "confirm_production": true, and with instances.delete (it can then expire). A production
    instance refuses a lifetime and the automatic pause."""
    existing(name)
    data = check.body()
    if developer_token():
        refuse_developer_token(f"change settings of {name}", "it cannot change an instance's settings or stage.")
    if _connected_app():
        _check_connected_app_change(name, data)
    with quotas.LOCK:  # moving into production counts like a creation: the check and the change happen together
        _refuse_stage_change(name, data)
        return _change(name, data)


def _change(name: str, data: Mapping[str, Any], history: bool = True) -> Response:
    """`history`: record a change of the branch's stage in its history (False when the branch's own stage change
    moves its instances: that records it once)."""
    env = store.read_env(name)
    stage_before = stages.of(env)
    stage = stage_before
    if "stage" in data:
        stage = check.one_of(check.text(data, "stage", max_length=20), stages.STAGES, STAGE_MESSAGE)
    switches = {"auto_update": "AUTO_UPDATE", "auto_upgrade": "AUTO_UPGRADE", "auto_pause": "AUTO_PAUSE"}
    values: dict[str, object] = {
        key: str(check.flag(data, field)).lower() for field, key in switches.items() if field in data
    }
    if stage == stages.PRODUCTION:
        if values.get("AUTO_PAUSE") == "true":
            abort(409, PRODUCTION_PAUSE)
        if "delete_after_days" in data and check.days(data, "delete_after_days") != 0:
            abort(409, PRODUCTION_LIFETIME)
    if _built(name):
        _refuse_auto_update(name, stage, values)
    if "follow" in data:
        values |= _follow(name, data["follow"])
    if stage != stage_before:
        _check_stage_change(name, stage_before, stage, data)
        values["STAGE"] = stage
        if stage == stages.PRODUCTION:
            values |= {"AUTO_PAUSE": "false", "DELETE_AFTER_DAYS": 0}
            if _built(name):  # production is never updated by itself (instances/app_updates.py)
                values["AUTO_UPDATE"] = "false"
    if "delete_after_days" in data and stage != stages.PRODUCTION:
        values["DELETE_AFTER_DAYS"] = check.days(data, "delete_after_days")
    # the expiry with every change of the request applied (a stage leaving production and a lifetime together too)
    current = operations.expires_at(env)
    proposed = operations.expires_at({**env, **{key: str(value) for key, value in values.items()}})
    if proposed is not None and (current is None or proposed < current):
        refuse_unless("instances.delete", f"shorten the lifetime of {name}", instance=name)
    extended = _extends(current, proposed)
    if extended:
        _check_extension(name, env, current, proposed)
    if not values and not {"delete_after_days", "stage"} & set(data):
        abort(400, "Send at least one of: auto_update, auto_upgrade, auto_pause, delete_after_days, stage, follow.")
    if not values:  # the stage it has already, or a production instance's lifetime "keep": nothing changes
        return ok(figures_for_caller(instance_resource(name, full=True)))
    if (values.get("AUTO_UPDATE") == "true" or values.get("AUTO_UPGRADE") == "true") and not _built(name):
        refuse_plain(name)
    store.update_env(name, **values)
    if "DELETE_AFTER_DAYS" in values:  # a new lifetime: automatic deletion starts counting its attempts again
        STATE.update(name, expiry_failures=0, expiry_stopped=False)
    restart_note = _extended(name, env) if extended else None
    if "STAGE" in values:
        log("instance stage changed", instance=name, detail=f"{stage_before} -> {stage}")
        from sudoo.instances import managed_names

        managed_names.wake()  # its managed name names the stage
        if env.get("PROJECT") and env.get("GIT_BRANCH") and (project := projects.get(env["PROJECT"])):
            # the branch takes the stage its instance was given (projects/: a branch's stage is recorded)
            branch_before = (project.get("branches") or {}).get(env["GIT_BRANCH"], {}).get("stage") or stage_before
            projects.record_branch(
                env["PROJECT"], env["GIT_BRANCH"], stage=stage, changed_by=g.user["name"], changed_at=int(time.time())
            )
            if history:
                from sudoo.projects import builds

                builds.stage_changed(env["PROJECT"], env["GIT_BRANCH"], branch_before, stage, g.user["name"],
                                     reason=f"stage of {name} changed")  # fmt: skip
        mail_catcher.stage_changed(name)  # production sends its own e-mail; the other stages to the mail catcher
    log("instance settings changed", instance=name, detail=", ".join(sorted(values)))
    events.publish("instance", name)
    return ok(
        figures_for_caller(instance_resource(name, full=True)), meta={"restart": restart_note} if restart_note else None
    )


def _refuse_auto_update(name: str, stage: str, values: Mapping[str, object]) -> None:
    """409 when automatic updates are turned on for an instance whose code is a set of apps and they cannot be."""
    title = frameworks.title_of(name)
    if values.get("AUTO_UPGRADE") == "true":
        abort(409, f"{title} instances do not have modules that are upgraded one by one.")
    if values.get("AUTO_UPDATE") != "true":
        return
    if not app_updates.OPEN:
        abort(409, f"{title} instances do not update by themselves yet.")
    if stage == stages.PRODUCTION:
        abort(409, f"{title} production instances do not update by themselves: get the newest code when it suits you.")


def _follow(name: str, chosen: object) -> dict[str, str]:
    """What .env gets for the apps a push updates: {"follow": {app: true or false}}."""
    if not isinstance(chosen, dict) or not chosen or not all(isinstance(on, bool) for on in chosen.values()):
        abort(400, 'Send the apps a push updates as "follow": {"<app>": true or false}.')
    try:
        return app_updates.choose(name, chosen)
    except JobError as error:
        abort(409, f"{str(error)[:1].upper()}{str(error)[1:]}.")


def _extends(current: float | None, proposed: float | None) -> bool:
    """Whether the new expiry is later than the current one (None is "keep": no expiry, the latest of all)."""
    if current is None:
        return False
    return proposed is None or proposed > current


def _unlimited_extension(name: str) -> bool:
    """Whether the caller may extend an instance without the limits (instances.extend_unlimited). A connected app
    never may, whatever role its token has."""
    if _connected_app():
        return False
    return access.allowed_instance(g.user, "instances.extend_unlimited", name)


def _check_extension(name: str, env: Mapping[str, Any], current: float | None, proposed: float | None) -> None:
    """403 when the caller may not extend the lifetime of `name` like this: without instances.extend_unlimited, by at
    most EXTENSION_MAX_DAYS, EXTENSION_MAX_COUNT times, never to "keep", and never an instance stopped at the end of
    its lifetime (an administrator restarts that one by extending it)."""
    if _unlimited_extension(name):
        return
    what = f"extend the lifetime of {name}"
    if STATE.get(name).get("expired_at"):
        _refuse_extension(what, f"{name} was stopped at the end of its lifetime: an administrator extends it.")
    if proposed is None or current is None:  # (current is None cannot be: that is not an extension)
        _refuse_extension(
            what, "Keeping an instance without an end date needs the permission to extend without limits."
        )
    added = -(-int(proposed - current) // 86400)  # whole days, rounded up
    if added > settings.expiry_extend_max_days:
        _refuse_extension(
            what, f"You can extend a lifetime by at most {settings.expiry_extend_max_days} days at a time."
        )
    made = int(env.get("EXTENSIONS") or 0)
    if made >= settings.expiry_extend_max_count:
        _refuse_extension(
            what, f"This instance was extended {made} time{'s' if made != 1 else ''} already, the most you can do."
        )


def _refuse_extension(what: str, reason: str) -> NoReturn:
    message = f"{reason} {settings.contact_sentence()}"
    log(f"{what} refused", ok=False, detail=reason)
    abort(403, message)


def _extended(name: str, before: Mapping[str, Any]) -> str | None:
    """After an extension: count it, and when the instance had been stopped at the end of its lifetime, start it
    again unless the server cannot take one more running instance now. Returns the reason it stays stopped, or None."""
    if not _unlimited_extension(name):
        store.update_env(name, EXTENSIONS=int(before.get("EXTENSIONS") or 0) + 1)
    if not STATE.get(name).get("expired_at"):
        return None
    STATE.update(name, expired_at=None)
    with quotas.LOCK:  # from the limit check until the start's job is registered, as in run()
        refused = capacity.start_refusal(name)
        if not refused:
            jobs.start(name, "Start", "wake", operations.wake, name, user=g.user["name"])
    if refused:
        log(f"{name} extended but not restarted", ok=False, detail=refused)
        return f"The lifetime was extended, but {name} stays stopped. {refused}"
    log("started again after its lifetime was extended", instance=name)
    return None


PRODUCTION_LIFETIME = "A production instance is never deleted automatically: its lifetime is always keep (0)."
PRODUCTION_PAUSE = "A production instance is never paused automatically."


def _project_production_refusal(project_id: str | None, repo: str, branch: str, name: str = "") -> str | None:
    """Why `branch` of the project (`project_id`, else the project of `repo`) may not be one more production branch
    (PROJECT_PRODUCTION_BRANCHES, then the plan: entitlements.py), or None. An instance outside every project (plain
    Odoo, `name`; "" for one not created yet) counts as one production branch of the plan."""
    found = projects.get(project_id or "") or (projects.by_repository(github.repo_name(repo) or "") if repo else None)
    if found and branch:
        return projects.production_refusal(found, branch)
    return entitlements.production_refusal(name or "\0new")


def refuse_unlinked(what: str, logged: str) -> None:
    """403 once the days to link the panel to a Sudoo.sh account have passed while it is unlinked
    (link_deadline.py), audit-logged."""
    refused = link_deadline.refusal(what)
    if refused:
        log(logged, ok=False, detail=refused)
        abort(403, refused)


def refuse_unfinished_copy(name: str) -> None:
    """409 for a copy of production that was not made safe: as a production instance it would lose its warning, and
    could not be refreshed any more. The code is for the web app's own words (web/src/api/client.ts)."""
    if integrity.unfinished(name):
        log(f"stage change of {name} refused (unfinished copy)", ok=False)
        detail = (
            f"{name} is a copy of production that is not finished, so it cannot become a production instance. "
            "Refresh or rebuild it from production first, or delete it."
        )
        if site_import.cut_off(name):
            detail = f"The import into {name} was not finished. Roll back, restore a backup or import again first."
            abort(409, detail)
        abort(problem_response(409, detail, {"code": "copy_unfinished"}))


def _refuse_stage_change(name: str, data: Mapping[str, Any]) -> None:
    """403 when the request moves the instance to another stage and the caller may not change stages here: the right the
    branch's own stage change needs (PUT /projects/<id>/branches/<branch>/stage), in both stages."""
    if "stage" not in data:
        return
    before = stages.of(store.read_env(name))
    after = check.one_of(check.text(data, "stage", max_length=20), stages.STAGES, STAGE_MESSAGE)
    if after == before:
        return
    project, branch = access.scope_of_instance(name)
    for stage in (before, after):
        refused = access.refusal(g.user, "projects.manage", project, branch, stage=stage)
        if refused is not None:
            log(f"stage change of {name} refused", instance=name, ok=False, detail=refused[1])
            abort(problem_response(403, refused[1], {"code": "stage_not_allowed"}))


def _check_stage_change(name: str, before: str, after: str, data: Mapping[str, Any]) -> None:
    """Into production: within the limits (the server's, and the project's for its branch), and not while the panel
    waits for its link (link_deadline.py). Out of production: only when confirmed, and with instances.delete."""
    if after == stages.PRODUCTION:
        refuse_unfinished_copy(name)
    if after == stages.PRODUCTION and before != stages.PRODUCTION:
        refuse_unlinked("moving instances into production", f"stage change of {name} refused (panel not linked)")
    if after == stages.PRODUCTION:
        env = store.read_env(name)
        refused = stages.production_refusal(exclude=name) or _project_production_refusal(
            env.get("PROJECT"), "", env.get("GIT_BRANCH", ""), name
        )
        if refused:
            log(f"stage change of {name} refused (production instances)", ok=False, detail=refused)
            abort(409, refused)
    if before == stages.PRODUCTION and check.flag(data, "confirm_production") is not True:
        abort(
            400,
            f"{name} is a production instance. Confirm that it leaves production "
            '("confirm_production": true): it can then be paused and given a lifetime.',
        )
    if before == stages.PRODUCTION:
        # out of production it can be given a lifetime and expire: as much as deleting it
        refuse_unless("instances.delete", f"move {name} out of production", instance=name)


def _check_connected_app_change(name: str, data: Mapping[str, Any]) -> None:
    """A connected app may only make an instance's lifetime end later: "delete_after_days" alone, a number of days
    after which the instance expires later than it does now (never 0, "keep", unless it is kept already)."""
    message = (
        "This API token has the instances scope: it can only extend an instance's lifetime "
        "(delete_after_days, ending later than now)."
    )
    if set(data) - {"delete_after_days"}:
        _refuse_connected_app(f"change settings of {name}", message)
    if "delete_after_days" not in data:
        return
    days = check.days(data, "delete_after_days")
    env = store.read_env(name)
    current = operations.expires_at(env)
    proposed = operations.expires_at({**env, "DELETE_AFTER_DAYS": str(days)})
    later = (current is None and proposed is None) or (
        current is not None and proposed is not None and proposed >= current
    )
    if not later:
        _refuse_connected_app(f"change the lifetime of {name}", message)


REPOSITORY_ACTIONS = ("update", "update-submodules", "switch-branch", "add-submodule", "remove-submodule")
"""Actions that need the instance's repository: refused for plain Odoo."""


def has_repository(name: str) -> bool:
    """False for plain Odoo: SOURCE=plain in .env, or (instances made before it was recorded) no GitHub remote."""
    return not store.plain(store.read_env(name)) and bool(origin_url(store.addons_dir(name)))


def _built(name: str) -> bool:
    """Whether the instance's code is a set of apps built into an image, not a folder of a repository."""
    return bool(frameworks.of(name).built_image)


def refuse_plain(name: str) -> None:
    """409 with a problem detail when the instance runs plain Odoo (nothing that needs a repository applies)."""
    if not has_repository(name):
        abort(
            409,
            f"{name} runs plain Odoo without a GitHub repository: it has no code to update, no branch and no "
            "submodules. Connect a repository to it first.",
        )


PRODUCTION_CONFIRMED = {
    "pause": "pause",
    "switch-off": "switch off",
    "restore": "restore a backup into",
    "restore-from-storage": "restore a backup into",
    "rollback": "roll back",
    "change-engine": "move to another engine (it is switched off during the move)",
    "switch-branch": "put another branch's code on",
    "change-release": "put another release on",
    "unblock": "stop what hangs in",
    "install-modules": "install modules (nobody can use it meanwhile) into",
}
"""Actions on a production instance that need "confirm_production": true (deleting has its own confirmation)."""


def _production_confirmed(action: str) -> str | None:
    """What `action` does to a production instance, when it needs "confirm_production": true; None when it does not.
    Restarting does while CONFIRM_PRODUCTION_RESTART is on (the default)."""
    if action == "restart" and settings.confirm_production_restart:
        return "restart"
    return PRODUCTION_CONFIRMED.get(action)


def _check_delete_confirmed(name: str, data: Mapping[str, Any], production: bool) -> None:
    """400 unless the deletion is confirmed. CONFIRM_BY_TYPING on (and "delete" in CONFIRM_BY_TYPING_ACTIONS):
    "confirm" is the instance's name, as typed (and
    "confirm_stage": "production" for a production instance). Off: the web app asks with a plain question, and the
    request still has to say so: "confirm": true (or the name), and for production "confirm_production": true (or
    "confirm_stage": "production")."""
    confirm = data.get("confirm")
    if confirm is not None and not isinstance(confirm, bool) and not isinstance(confirm, str):
        abort(400, "The field 'confirm' must be the instance's name, or true.")
    stage_typed = check.text(data, "confirm_stage", max_length=20) == stages.PRODUCTION
    if settings.confirm_by_typing and "delete" in settings.confirm_by_typing_actions.split(","):
        if confirm != name:
            abort(400, "Type the instance name exactly to confirm.")
        if production and not stage_typed:
            abort(400, 'This is a production instance: type "production" as well to confirm.')
        return
    if confirm is not True and confirm != name:
        abort(400, 'Confirm the deletion ("confirm": true, or the instance name).')
    if production and not stage_typed and check.flag(data, "confirm_production") is not True:
        abort(400, 'This is a production instance: confirm that it is deleted ("confirm_production": true).')


def _releases(name: str, data: Mapping[str, Any]) -> dict[str, str]:
    """The releases a request chooses for apps of the instance: {"releases": {app: release}}."""
    if not _built(name):
        abort(404, "The code of this instance is a repository's branch: it has no releases to choose from.")
    given = data.get("releases")
    if not isinstance(given, dict) or not given or len(given) > 200:
        abort(400, 'Send the releases, by app: {"releases": {"erpnext": "v16.64.0"}}.')
    releases = {str(app): check.text(given, app, max_length=100) for app in given}
    problem = frameworks.of(name).releases_problem(store.read_env(name), releases)
    if problem:
        abort(409, problem)
    return releases


@blueprint.get("/instances/<name>/releases")
@require("instances.update")
def newer_releases(name: str) -> Response:
    """The apps of an instance that are at a release, and the newer releases each can go to."""
    existing(name)
    return ok(frameworks.of(name).newer_releases(store.read_env(name)))


def _job_for(action: str, name: str, data: Mapping[str, Any]) -> tuple[Callable[..., Any], tuple[Any, ...]]:
    """(function, arguments) of the job for `action`, after validating the request data."""
    if action in REPOSITORY_ACTIONS and not _built(name):
        refuse_plain(name)
    if action == "connect-repository":
        if has_repository(name):
            abort(409, f"{name} has a code repository already. Switch branch changes its code.")
        if projects.of_workspace_instance(name):
            abort(
                409,
                f"{name} belongs to a Workspace, whose code comes from its Product: no repository can be connected.",
            )
        repo = check.repo_address(check.text(data, "repo"))
        branch = check.branch(check.text(data, "branch", default="main"))
        joined, unseen = _project_of_code(repo)
        unseen_branch = _unseen_branch(joined, branch)
        if joined is not None:  # the instance joins that project's branch: as creating an instance of it
            asked = access_check.UNUSED_BRANCH if unseen_branch else branch
            _refuse_in_branch("instances.create", joined, asked, f"connect {name} to {joined['id']} {branch}")
        _refuse_unreachable(repo, branch, unseen, unseen_branch, f"connect {name} to a repository")
        _refuse_joining_production(name, repo, branch)
        return operations.connect_repository, (name, repo, branch, check.flag(data, "install_modules"))
    simple: dict[str, tuple[Callable[..., Any], tuple[Any, ...]]] = {
        "update": (operations.update_code, (name,)),
        "update-submodules": (operations.update_code, (name, True)),
        "restart": (operations.restart, (name,)),
        "start": (operations.wake, (name,)),
        "pause": (operations.pause, (name,)),
        "backup": (operations.backup, (name, "manual", check.text(data, "comment", max_length=backups.COMMENT_MAX))),
        "switch-off": (operations.switch_off, (name,)),
        "update-images": (odoo_updates.update, (name,)),
        "repair": (operations.repair, (name,)),
    }
    production = stages.is_production(store.read_env(name))
    confirmed = _production_confirmed(action) if production else None
    if confirmed and check.flag(data, "confirm_production") is not True:
        abort(
            400,
            f"{name} is a production instance: confirm that you want to {confirmed} it "
            '("confirm_production": true).',
        )
    if action in simple:
        return simple[action]
    if action == "unblock":
        way = check.one_of(check.text(data, "way", max_length=20), stall.WAYS, "Choose one of the ways it offers.")
        if way not in stall.ways(name):
            abort(409, f"{name} does something else now, or answers again. Look at its page.")
        return frameworks.of(name).unblock, (name, way)
    if action == "change-release":
        return operations.change_release, (name, _releases(name, data))
    if action == "rollback-code":
        if seamless.previous(name) is None:
            abort(
                409,
                "There is no previous code to roll back to: it is kept for "
                f"{settings.seamless_keep_previous_hours:g} hours after a seamless update.",
            )
        return seamless.rollback_code, (name,)
    if action == "refresh-copy":
        return _refresh_of(name)
    if action == "delete":
        _check_delete_confirmed(name, data, production)
        if check.flag(data, "without_backup"):
            # the backup may be all that is left of the instance's data: only for those who manage backups
            refuse_unless("backups.manage", f"delete {name} without a complete backup")
            log("instance deletion without a complete backup requested", instance=name)
            return operations.delete, (name, True)
        return operations.delete, (name,)
    if action == "restore":
        file_name = check.text(data, "file", max_length=200) or None
        if _built(name):  # its own backups only: another instance's would need what staging takes out of a copy
            own = [b["file"] for b in backups.own_backups(name)]
            if file_name not in own if file_name else backups.latest(name) is None:
                abort(409, "There is no such backup of this instance to restore.")
            return operations.restore, (name, file_name)
        if file_name:
            env = store.read_env(name)
            file_name = _usable_backup(file_name, env["ODOO_VERSION"], env.get("EDITION", "community"), name)
        elif backups.latest(name) is None:
            abort(409, "This instance has no backup to restore.")
        chosen = next((b for b in backups.all_backups() if b["file"] == file_name), None) or backups.latest(name)
        refused = restore_preview.refusal(restore_preview.preflight(name, chosen)) if chosen else None
        if refused:
            log("restore refused by the capacity check", instance=name, ok=False, detail=refused)
            abort(409, refused)
        return operations.restore, (name, file_name)
    if action == "restore-from-storage":
        return _restore_from_storage(name, data)
    if action == "change-engine":
        kind = check.one_of(
            check.text(data, "engine", max_length=20), engines.offered(), "Choose an engine this panel offers."
        )
        if kind == engines.kind_of(store.read_env(name)):
            abort(409, f"{name} runs on {kind} already.")
        if kind == engines.KUBERNETES and store.read_env(name).get("EDITION") == "enterprise":
            abort(409, "Enterprise instances cannot run on the Kubernetes engine yet (beta).")
        if production and (held := cutover.refusal(name, "move")):
            abort(409, held)
        return operations.change_engine, (name, kind)
    if action == "rollback":
        if not backups.rollback_snapshot(name):
            abort(
                409,
                "There is nothing to roll back to: no restore in the last "
                f"{settings.rollback_hours:g} hours, or the instance was rolled back already.",
            )
        return operations.rollback, (name,)
    if action == "upgrade":
        return operations.upgrade_modules, (name, check.module_list(check.text(data, "modules", max_length=4000)))
    if action == "install-modules":
        wanted = check.initial_modules(data) or abort(400, "Choose at least one module.")
        if refused := frameworks.of(name).install_refusal(name, wanted):
            abort(400, refused)
        return frameworks.of(name).install_modules, (name, wanted)
    if action == "switch-branch":
        branch = check.branch(check.text(data, "branch"))
        env = store.read_env(name)
        home = projects.get(str(env.get("PROJECT") or ""))
        if home is not None:  # the instance joins that branch: as creating an instance of it
            _refuse_in_branch("instances.create", home, branch, f"switch {name} to {home['id']} {branch}")
        if production and branch != env.get("GIT_BRANCH"):
            _check_production_branch_switch(name, home, str(env.get("GIT_BRANCH") or ""), branch, data)
        undo = _move_production_branch(name, branch)
        if undo is not None:
            return _switch_production_branch, (name, branch, undo)
        return operations.switch_branch, (name, branch)
    path = check.text(data, "path")
    if action == "add-submodule":
        url = check.repo_address(check.text(data, "url"))
        unseen = unseen_repository(url) and not _allowed_submodule(name, url)
        branch = check.branch(check.text(data, "branch"), required=False)
        path = check.submodule_path(path or cast(str, github.repo_name(url)).split("/")[-1])
        unseen_branch = not unseen and restricted_from(projects.by_repository(github.repo_name(url) or ""), branch)
        _refuse_unreachable(url, branch, unseen, unseen_branch, f"add a submodule to {name}")
        return operations.add_submodule, (name, url, path, branch)
    return operations.remove_submodule, (name, check.submodule_path(path))


def _restore_from_storage(name: str, data: Mapping[str, Any]) -> tuple[Callable[..., Any], tuple[Any, ...]]:
    """A copy kept in backup storage, restored the usual way once it is fetched and checked (backup_storage)."""
    from sudoo import backup_storage

    refuse_unless("offsite.restore", f"restore {name} from backup storage")
    refuse_without_feature("offsite_backups", f"restore {name} from backup storage")
    destination = check.text(data, "destination", max_length=50)
    if destination not in backup_storage.configured():
        abort(400, "Choose a backup storage destination that is set up (BACKUP_STORAGE).")
    file_name = check.text(data, "file", max_length=200)
    found = backups.FILE_RE.match(file_name)
    if not found:
        abort(400, "Choose a backup copy by its file name.")
    # a copy that is not the instance's own backup (another instance's, or an earlier deleted instance's of the same
    # name): as for a backup still here, backups.manage, and where it was taken (its instance, or the project and
    # branch it recorded); never decided by the name in the file name alone
    copy = backup_storage.origin(destination, file_name)
    foreign = not backups.belongs_to(name, copy)
    if foreign:
        refuse_unless("backups.manage", f"use backup copy {file_name[:80]} for {name}")
        refused = backup_refusal(copy)
        if refused:
            log(f"refused: use backup copy {file_name[:80]} for {name}", instance=name, ok=False)
            abort(*((404, "There is no such copy.") if refused[0] == 404 else refused))
    return backup_storage.restore_from, (name, destination, file_name, foreign)


def _check_production_branch_switch(
    name: str, home: Mapping[str, Any] | None, before: str, branch: str, data: Mapping[str, Any]
) -> None:
    """A production instance moved to another branch makes that branch production: what the production switch asks
    (web/v1/branch_flows.py) is asked here too. In a project, projects.manage in the new branch and the earlier one
    and the right to create instances in the new branch as a production branch; then "Confirm it's you"
    ("confirm_production" is asked beforehand, PRODUCTION_CONFIRMED)."""
    what = f"switch production {name} to {branch}"
    if home is not None:
        checks = [("projects.manage", branch), ("instances.create", branch)]
        if before:
            checks.append(("projects.manage", before))
        for permission, where in checks:
            refused = access.refusal(g.user, permission, home, where, stage=stages.PRODUCTION)
            if refused is not None:
                log(f"refused: {what}", instance=name, ok=False, detail=refused[1])
                abort(*refused)
    credential_gate.confirmed(what, name, dict(data), password_sign_in=False)
    from sudoo.projects import production_switch

    invalid = production_switch.branch_refusal(name, branch)  # before any job, backup or stop
    if invalid:
        log(f"refused: {what} (branch check)", instance=name, ok=False, detail=invalid[:300])
        abort(422, invalid)


def _move_production_branch(name: str, branch: str) -> Callable[[], None] | None:
    """A production instance moved to another branch makes that branch a production branch in place of its earlier
    one, which stays production only while another production instance follows it: 409 when that is beyond the
    project's or the plan's limits, as for a stage change. Within them the project's records follow at once, under
    the same lock as the check; returns what puts them back (None: nothing recorded)."""
    env = store.read_env(name)
    before = env.get("GIT_BRANCH", "")
    if not stages.is_production(env) or branch == before:
        return None
    project = projects.get(env.get("PROJECT", ""))
    with quotas.LOCK:
        if project is None:  # outside every project: the instance is the plan's key, whatever its branch
            refused = entitlements.production_refusal(name)
        else:
            keep_before = projects.stays_production(project["id"], before, without=name)
            refused = projects.production_refusal(project, branch, replacing=None if keep_before else before)
        if refused:
            log(f"switch branch of {name} refused (production branches)", ok=False, detail=refused)
            abort(409, refused)
        if project is None:
            return None
        return projects.move_production(project["id"], before, branch, g.user["name"], keep_before)


def _switch_production_branch(job: Any, name: str, branch: str, undo: Callable[[], None]) -> None:
    """operations.switch_branch of a production instance: when the instance did not reach the new branch, the
    project's records of its production branches are put back."""
    try:
        operations.switch_branch(job, name, branch)
    except BaseException:
        if store.read_env(name).get("GIT_BRANCH") != branch:
            undo()
        raise


def _refuse_joining_production(name: str, repo: str, branch: str) -> None:
    """A plain production instance given a repository joins that repository's project as a production branch, in
    place of counting for itself in the plan: 409 beyond the project's limit (or the plan's)."""
    if not stages.is_production(store.read_env(name)):
        return
    found = projects.by_repository(github.repo_name(repo) or "")
    if found is None:  # a new project: its one production branch replaces the instance in the plan's count
        return
    with quotas.LOCK:
        refused = projects.production_refusal(found, branch, replacing_key=name)
    if refused:
        log(f"connecting a repository to {name} refused (production branches)", ok=False, detail=refused)
        abort(409, refused)


def _running(name: str) -> bool:
    return name in capacity.counted_names(strict=False)  # shown, not checked


def _refuse_over_capacity(
    what: str, stage: str | None = None, user: str | None = None, *, queued: bool = True, instance: str | None = None
) -> bool:
    """403 when MAX_RUNNING_INSTANCES instances run already, or when `user` has the most non-production instances
    running they may (both off by default: the panel only warns). Never for a production instance (`stage`).
    With CAPACITY_QUEUE on, True instead of 403: the request waits (limits/queue.py); `queued` False: it cannot wait
    (the caller needs the answer now, such as an upgrade test), so it is refused as without the queue."""
    refused = capacity.refusal(stage=stage, user=user, instance=instance)  # instance: the one that exists and starts
    if not refused:
        return False
    if queued and queue.enabled():
        return True
    log(what, ok=False, detail=refused)
    abort(403, refused)


def refuse_busy(name: str, message: str) -> None:
    """409 while a job of `name` is queued or running. Called under quotas.LOCK, where jobs are registered: two
    requests at once (a double click, two tabs) cannot both pass it and start the same work twice."""
    if jobs.unfinished(name):
        abort(409, message)


def admit_start(name: str, what: str) -> None:
    """403 when `name` is stopped and starting it would pass a running limit (the instance's own owner and stage, read
    from its .env; no queue: the caller needs the answer now). The caller holds quotas.LOCK from here until the
    job is registered with holds_slot. A running instance is not asked: it holds its slot already."""
    if _running(name):
        return
    env = store.read_env(name)
    _refuse_over_capacity(what, stages.of(env), env.get("CREATED_BY") or None, queued=False, instance=name)


def _queued(item: Mapping[str, Any]) -> Response:
    """202 for a request that waits for capacity: the item (position, status), and where to follow it."""
    response = ok(queue.resource(item), status=202)
    response.headers["Location"] = f"{PREFIX}/capacity-queue/{item['id']}"
    response.headers["Content-Location"] = f"{PREFIX}/instances/{item['instance']}"
    return response


def _queued_deploy(item: Mapping[str, Any]) -> Response:
    """202 for an update that waits in the deploy queue: the item (position, reason), and where to follow it."""
    response = ok(deploy_queue.resource(item), status=202)
    response.headers["Location"] = f"{PREFIX}/instances/{item['instance']}/deploy"
    return response


DEPLOY_WINDOW_CLOSED = "deploy_window_closed"


class _WindowClosed(Conflict):
    """409 with the problem code "deploy_window_closed" and when the window opens next."""

    def __init__(self, detail: str, problem: dict[str, Any]) -> None:
        super().__init__(detail)
        self.problem = problem


def _refuse_closed_window(name: str, action: str) -> None:
    """New code waits for the deploy window like a push (projects/deploy_windows.py): while it is closed, Get latest
    code, Update submodules and adding or removing a submodule (CODE_ACTIONS) are refused; "Apply now" on the branch
    (deploys.force) or "Apply at" are the ways. An instance whose code is a set of apps and that is of no branch has no
    page where people could choose those, so there the window holds back only what nobody asked for."""
    from sudoo.projects import deploy_windows

    if _built(name) and not projects.branch_of(name):
        return
    closed = deploy_windows.closed_now(name)
    if closed is None:
        return
    opens = closed["next_opening"] or "not within a year"
    log(f"{action} refused (deploy window closed)", instance=name, ok=False, detail=f"opens {opens}")
    ways = "Choose it again then." if action == "change-release" else "Use Apply now or Apply at on the branch."
    raise _WindowClosed(
        f"The deploy window of {name} is closed (it opens {opens}). {ways}",
        {"code": DEPLOY_WINDOW_CLOSED, "next_opening": closed["next_opening"], "window_status": closed["status"]},
    )


def run(name: str, action: str) -> Response:
    existing(name)
    if action not in ACTIONS:
        abort(404, "Unknown action.")
    title, kind, permission = ACTIONS[action]
    if developer_token() and action not in DEVELOPER_ACTIONS | {"delete"}:
        refuse_developer_token(
            f"{action} on {name}", "of the actions only start, pause, restart, update and update-submodules."
        )
    if developer_token() and action == "delete" and stages.of(store.read_env(name)) != stages.DEVELOPMENT:
        refuse_developer_token(f"delete {name}", "it deletes development instances only.")
    if _connected_app() and action not in CONNECTED_APP_ACTIONS:
        _refuse_connected_app(
            f"{action} on {name}",
            "This API token has the instances scope: of the actions it can only start, pause, restart, back up "
            "and delete.",
        )
    refuse_unless(permission, f"{action} on {name}")
    if action in link_deadline.DEPLOY_ACTIONS:
        refuse_unlinked("updating and deploying instances", f"{action} on {name} refused (panel not linked)")
    if action in CODE_ACTIONS:
        _refuse_closed_window(name, action)
    data = check.body()
    fn, args = _job_for(action, name, data)
    build = {"build": "manual"} if action in BUILD_ACTIONS else None  # a new build in the branch's history
    key = request_key(action, data, name)
    with quotas.LOCK:  # from the limit check until the start's job is registered (it counts as running from then on)
        if (same := jobs.same_request(key)) is not None:  # sent twice (two tabs, a double click): that one job
            return _accepted(same)
        if action in STARTING_ACTIONS and not _running(name):
            env = store.read_env(name)
            if _refuse_over_capacity(
                f"{action} of {name} refused (running instances)",
                stages.of(env),
                env.get("CREATED_BY") or None,
                queued=action == "start",  # only a plain start can wait in line
            ):
                waiting = queue.enqueue_start(
                    name, g.user["name"], env.get("CREATED_BY") or None, stages.of(env), access.role_permissions(g.user)
                )
                log("Start (waiting for capacity)", instance=name)
                return _queued(waiting)
        if action == "update" and not _built(
            name
        ):  # a seamless update waits for room on the server like a push (deploy_queue.py)
            decision = deploy_queue.decide(name, build or {})
            if decision.action == "wait":
                waiting = deploy_queue.enqueue(name, title, build or {}, str(decision.reason), decision.room,
                                               user=g.user["name"], action=title)  # fmt: skip
                log(f"{title} (waiting for room on the server)", instance=name)
                return _queued_deploy(waiting)
            build = {**(build or {}), **decision.extra}
        # Get latest code takes the pushes that wait with it: it never waits for more, and nothing runs after it
        waiting_pushes = deploy_queue.taken(name, build or {}) if action == "update" else contextlib.nullcontext(build)
        with waiting_pushes as details:
            job = jobs.start(name, title, kind, fn, *args, user=g.user["name"], details=details,
                             holds_slot=True if action in STARTING_ACTIONS else None, request_key=key)  # fmt: skip
    log(title, instance=name)
    return _accepted(job)


@blueprint.post("/instances/<name>/actions/<action>")
def action(name: str, action: str) -> Response:
    return run(name, action)


@blueprint.delete("/instances/<name>")
def delete(name: str) -> Response:
    return run(name, "delete")


# ---------------------------------------------------------------- resources


@blueprint.get("/instances/<name>/deploy")
@require("instances.view")
def read_deploy(name: str) -> Response:
    """How the instance's code updates are applied (instances/seamless.py): the mode and where it comes from, the
    seamless update under way with its phases, and the previous code kept for a rollback."""
    return ok(seamless.status(existing(name)) | {"queue": deploy_queue.queue_status(name)})


@blueprint.get("/deploy-queue")
@require("instances.view")
def read_deploy_queue() -> Response:
    """The deploys waiting in the deploy queue (instances/deploy_queue.py), in their order: those of the instances
    the caller sees."""
    seen = set(access.visible_instances(g.user, [str(item["instance"]) for item in deploy_queue.items()]))
    return ok([deploy_queue.resource(item) for item in deploy_queue.items() if item["instance"] in seen])


@blueprint.post("/instances/<name>/stop-installing")
def stop_installing(name: str) -> Response:
    """Stop the installation of modules that runs (instances.operate): its job ends within seconds and puts the instance
    back. 204, 409 when none runs."""
    existing(name)
    refuse_unless("instances.operate", f"stop the installation of modules in {name}")
    check.body()
    if not frameworks.of(name).stop_installing(name):
        abort(409, "No installation of modules runs in this instance: it ended, or did not begin yet.")
    log("installation of modules stopped", instance=name)
    return no_content()


@blueprint.post("/instances/<name>/deploy/restart-now")
def restart_queued_deploy(name: str) -> Response:
    """Update now with a restart: the deploy of the instance that waits in the deploy queue runs as the usual restart
    update (no second copy of Odoo): 202 with the job, or with the queue item when the instance is busy (it runs as
    soon as its job ends). Needs instances.update; production needs "confirm_production": true. Audited."""
    existing(name)
    what = f"update {name} now with a restart"
    refuse_unless("instances.update", what)
    refuse_unlinked("updating and deploying instances", f"{what} refused (panel not linked)")
    data = check.body()
    if stages.is_production(store.read_env(name)) and check.flag(data, "confirm_production") is not True:
        abort(400, f'{name} is a production instance: confirm the restart ("confirm_production": true).')
    if deploy_queue.item_of(name) is None:
        abort(409, "No update of this instance waits in the deploy queue: it started, or was cancelled.")
    _refuse_closed_window(name, "update now with a restart")
    job, _ = deploy_queue.restart_now(name, g.user["name"])
    log("update now with a restart", instance=name)
    if job is None:
        return _queued_deploy(deploy_queue.item_of(name) or {"instance": name})
    return _accepted(job)


@blueprint.delete("/instances/<name>/deploy/queue")
def cancel_queued_deploy(name: str) -> Response:
    """Take the instance's deploy out of the deploy queue (instances.update): 204, 404 when nothing waits."""
    existing(name)
    refuse_unless("instances.update", f"cancel the waiting update of {name}")
    if not deploy_queue.cancel(name, g.user["name"]):
        abort(404, "No update of this instance waits in the deploy queue.")
    log("waiting update cancelled", instance=name)
    return no_content()


@blueprint.post("/instances/<name>/deploy/apply")
def apply_upgrade(name: str) -> Response:
    """Apply the upgrade that was rehearsed and waits for approval (instances/seamless_upgrade.py): {} applies it now
    (202, the job), {"at": ISO time} at that time (200, the deploy status), {"at": null} cancels the time. Needs
    instances.update; production needs "confirm_production": true. The deploy window of the instance's branch is
    respected: now while it is closed, or a time outside it, is refused (409, deploy_window_closed)."""
    from datetime import UTC, datetime, timedelta

    from sudoo.instances import seamless_upgrade
    from sudoo.projects import deploy_policy, deploy_windows

    existing(name)
    what = f"apply the upgrade of {name}"
    refuse_unless("instances.update", what)
    refuse_unlinked("updating and deploying instances", f"{what} refused (panel not linked)")
    data = check.body()
    if stages.is_production(store.read_env(name)) and check.flag(data, "confirm_production") is not True:
        abort(400, f'{name} is a production instance: confirm the upgrade ("confirm_production": true).')
    found = seamless_upgrade.pending(name)
    if found is None:
        abort(409, "There is no upgrade waiting to be applied: it was applied, or the code changed since.")
    if "at" in data:
        if data["at"] is None:
            seamless_upgrade.schedule(name, None, g.user["name"])
            log("upgrade schedule cancelled", instance=name)
            return ok(seamless.status(name))
        if not isinstance(data["at"], str):
            abort(400, "at: a date and time such as 2026-12-15T22:00:00Z, or null.")
        try:
            at = datetime.fromisoformat(data["at"].replace("Z", "+00:00"))
        except ValueError:
            abort(400, "at: a date and time such as 2026-12-15T22:00:00Z.")
        if at.tzinfo is None:
            abort(400, "at: give the time zone (Z for UTC, or an offset such as +02:00).")
        at = at.astimezone(UTC).replace(second=0, microsecond=0)
        current = deploy_windows.now()
        if at <= current or at > current + timedelta(days=deploy_policy.HORIZON_DAYS):
            abort(400, f"at: a time in the future, within {deploy_policy.HORIZON_DAYS} days.")
        project, branch = access.scope_of_instance(name)
        if settings.deploy_windows_enabled and project is not None and branch:
            policy = deploy_windows.resolved(project, branch).policy
            if deploy_policy.restricted(policy):
                state = deploy_policy.state_at(policy, deploy_windows.zone_for(policy), at)
                if not state["open"]:
                    log("upgrade schedule refused (outside the deploy window)", instance=name, ok=False)
                    raise _WindowClosed(
                        f"{deploy_windows.iso(at)} is outside the deploy window of {name}: choose a time inside it.",
                        {"code": DEPLOY_WINDOW_CLOSED, "next_opening": None, "window_status": state.get("status")},
                    )
        seamless_upgrade.schedule(name, at.timestamp(), g.user["name"])
        log("upgrade scheduled", instance=name, detail=deploy_windows.iso(at) or "")
        events.publish("deploy", name, {"instance": name})
        return ok(seamless.status(name))
    _refuse_closed_window(name, "apply the upgrade")
    with quotas.LOCK:
        if jobs.busy(name):
            abort(409, f"{name} is busy with another job. Try again when it has finished.")
        job = seamless_upgrade.start(name, g.user["name"])
    log(
        "upgrade applied now",
        instance=name,
        detail=f"about {seamless_upgrade.minutes_of(found['estimate_seconds'])} min",
    )
    return _accepted(job)


@blueprint.get("/instances/<name>/resources")
@require("instances.view")
def read_resources(name: str) -> Response:
    """The instance's resources, with the right-size advice for those who may change them and see its figures. For
    another framework than the default one, whose limits are not the instance's own, the advice field alone."""
    env = store.read_env(existing(name))
    allowed = can("instances.resources") and access.figures_allowed(g.user)
    advised = {"right_size": right_size.advice(name) if allowed else None}
    if frameworks.id_of(env) != frameworks.DEFAULT:
        return ok(advised)
    return ok(resources.resource(name) | advised)


@blueprint.put("/instances/<name>/resources")
@require("instances.resources")
def change_resources(name: str) -> Response:
    """Set the instance's own limits and apply them (a job): Odoo is restarted, or recreated when its container
    changes. On production: only when confirmed, after a backup, and put back when Odoo does not answer. With
    "preview": true, only checked: {"plan", "limits", "warnings"} (a value that cannot be applied: 400, as without)."""
    existing(name)
    data = check.body()
    raw = data.get("limits")
    if not isinstance(raw, dict):
        abort(400, 'Send the limits to set: {"limits": {"odoo_workers": 2, "odoo_memory_limit": "4g"}}.')
    try:
        limits = resources.clean(raw)
    except resources.Invalid as error:
        abort(400, str(error))
    stage = resources.stage_of(name)
    after = resources.resolve(resources.layers(name, stage) | {"instance": limits})
    found = resources.plan({name: (stage, after)})
    refused = found["refusal"] if after != resources.effective(name, stage) else None
    if check.flag(data, "preview") is True:  # checked as it is typed: nothing is saved or applied
        return ok(
            {"plan": found | {"refusal": refused}, "limits": after, "warnings": resources.warnings(name, after, stage)}
        )
    if stages.is_production(store.read_env(name)) and check.flag(data, "confirm_production") is not True:
        abort(
            400,
            f'{name} is a production instance: applying resources restarts it. Confirm ("confirm_production": true).',
        )
    if refused:
        log("instance resources refused", instance=name, ok=False, detail=refused)
        abort(409, refused)
    with quotas.LOCK:  # a stopped instance is started by the restart: the running limits, then the hold, as one step
        if jobs.unfinished(name) or slots.held_by_a_job(name):  # a job (of any process) may read the limits halfway
            busy = f"{name} is busy with another job. Try again when it has finished."
            log("instance resources refused", instance=name, ok=False, detail=busy)
            abort(409, busy)
        refused = capacity.admission_refusal(name)
        if refused:
            log("instance resources refused", instance=name, ok=False, detail=refused)
            abort(403, refused)
        previous = resources.overrides(name)
        before = resources.stored(name)
        saved: list[bool] = []

        def save() -> None:  # after the slot is held, before the job exists: a refusal saves nothing
            saved.append(True)  # before the write: a write that failed after it took effect is put back too
            resources.save_overrides(name, limits, g.user["name"])

        try:
            job = jobs.start(
                name, "Apply resources", "restart", operations.apply_resources, name, previous,
                user=g.user["name"], holds_slot=True, prepare=save,
            )  # fmt: skip
        except BaseException:
            if saved:  # saved, and then the job could not begin: put the old limits back, or say they stayed
                try:
                    resources.put_back(name, before)
                except Exception as error:  # noqa: BLE001
                    with contextlib.suppress(Exception):  # the failure below is what the caller must see
                        log("instance resources not restored", instance=name, ok=False, detail=str(error)[:300])
                    raise RuntimeError(
                        f"The new limits of {name} were saved but the change did not start, and the old limits "
                        "could not be put back. Check the instance's resources."
                    ) from error
            raise
    log(
        "instance resources changed",
        instance=name,
        detail=", ".join(f"{k}={v}" for k, v in sorted(limits.items())) or "stage defaults",
    )
    return _accepted(job)


# ---------------------------------------------------------------- jobs


@blueprint.get("/jobs")
@require("instances.view")
def list_jobs() -> Response:
    limit, offset = _limits(default=30)
    instance_name = request.args.get("instance")
    if instance_name:
        check.instance_name(instance_name)
    found: list[Any] = jobs.all_jobs(instance_name or None)  # of every worker process, newest first
    remote = servers.remote_jobs(instance_name or None)  # resources other servers' agents reported
    if remote:  # one list, newest first: this server's jobs as resources too
        found = sorted(
            [job_resource(j) for j in found] + remote, key=lambda j: str(j.get("started_at") or ""), reverse=True
        )

    def instance_of(job: Any) -> str:
        return str(job["instance"] if isinstance(job, dict) else job.instance)

    shown = set(
        access.visible_instances(g.user, {instance_of(j) for j in found if not jobs.is_panel_job(instance_of(j))})
    )
    found = [j for j in found if jobs.is_panel_job(instance_of(j)) or instance_of(j) in shown]
    return page(found, limit, offset, lambda j: job_for(g.user, j if isinstance(j, dict) else job_resource(j)))


def _job(job_id: str, permission: str = "instances.view") -> jobs.Job:
    """The job, when the caller has `permission` in its instance (404 for an instance hidden from them)."""
    found = jobs.find(job_id) or abort(404, "This job does not exist or is too old to be kept.")
    if not jobs.is_panel_job(found.instance):
        refusal = access.instance_refusal(g.user, permission, found.instance)
        if refusal is not None:
            log(f"refused: {permission} in job {job_id}", instance=found.instance, ok=False)
            if refusal[0] == 404:
                abort(404, "This job does not exist or is too old to be kept.")
            abort(*refusal)
    return found


@blueprint.get("/jobs/<job_id>")
@require("instances.view")
def job(job_id: str) -> Response:
    # never its technical log: only the failed step's last lines it kept, for people who may read the logs
    found = job_for(g.user, job_resource(_job(job_id)))
    if found["error"]:
        found["error"] = message_for_user(found["error"])
    return ok(found)


# ---------------------------------------------------------------- versions


def _server_problem(framework: Framework) -> dict[str, Any] | None:
    found = framework.server_problem() if framework.offered() else None
    if found is None:
        return None
    return {"code": found.code, "detail": found.text, "needed_bytes": found.needed, "free_bytes": found.free}


@blueprint.get("/frameworks")
@require("instances.view")
def installed_frameworks() -> Response:
    """What instances can run on this panel: what new ones can be made with (`offered`), and what those that exist run;
    `problem`: why this server cannot make one now, for those who may create. Another one that is installed but switched
    off is not mentioned."""
    may_create = access.refusal(g.user, "instances.create") is None
    return ok(
        [
            {
                "id": framework.manifest.id,
                "name": framework.manifest.name,
                "runs_on": framework.manifest.runs_on or None,
                "offered": framework.offered(),
                "problem": _server_problem(framework) if may_create else None,
                "versions": framework.versions(),
                "editions": list(framework.manifest.editions),
                "capabilities": sorted(framework.manifest.capabilities),
            }
            for framework in frameworks.present()
        ]
    )


@blueprint.get("/frameworks/<framework_id>/apps")
@require("instances.create")
def offered_apps(framework_id: str) -> Response:
    """The apps the form for a new instance lists, with their newest releases of `version`."""
    try:
        framework = frameworks.for_new(framework_id)
    except frameworks.UnknownFramework:
        abort(404, "This panel does not offer that framework for new instances.")
    title = framework.manifest.name
    version = check.one_of(
        request.args.get("version", ""), framework.versions(), f"Choose a version of {title} from the list."
    )
    return ok(framework.offered_apps(version))


@blueprint.get("/versions")
@require("instances.view")
def versions() -> Response:
    return ok([{"version": v, "enterprise": addons.available(v)} for v in odoo.versions()])
