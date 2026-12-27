"""Who is calling, what they may do, and the headers of every answer.

The backend answers:
    /api/v1/*   the API: an API token and signature (other systems), or the web app's session (the browser)
    /hooks/*    webhooks of update triggers, each checking its sender's own signature
    /mcp        assistant programs, through an MCP plugin, with an API token (mcp.py); 404 unless it was turned on
    /docs/*     the documentation's images, for signed-in people
Requests of Sudoo.sh support come from inside the process (support/channel.py), with their user in the WSGI
environment (SUPPORT_ENVIRON) and checked against an active grant.
    /healthz    a health check
A browser session must be valid:
    - a signed session cookie (HttpOnly, SameSite=Strict, Secure)
    - its account still exists and its session_version matches (password changes end other sessions)
    - it was not signed out: each session has a random id (sid), remembered as ended when its owner signs out
    - not idle for more than SESSION_IDLE_MINUTES and not older than SESSION_MAX_HOURS
Every change (non-GET request) must come from the panel's own address, be sent as JSON and carry the session's
CSRF token. Values inside the request are checked by validation.py.
"""

from __future__ import annotations

import hmac
import json
import re
import secrets
import time
from collections.abc import Callable, Mapping
from functools import wraps
from ipaddress import ip_address
from typing import Any, Protocol, cast
from urllib.parse import urlsplit

from flask import Flask, Response, abort, current_app, g, redirect, request, session
from flask.typing import ResponseReturnValue
from werkzeug.exceptions import HTTPException

from sudoo import accounts, api_tokens, config, exposure, licence, limits, roles
from sudoo.config import settings
from sudoo.core import audit
from sudoo.projects import access

PUBLIC_PATHS = {"/healthz"}

SAFE_METHODS = ("GET", "HEAD")

CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
    "font-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)


SVG_POLICY = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; sandbox"
"""An SVG opened by its own address is a picture with its own colours: no script, form, frame or link acts there."""

FORWARDED_POLICY = "default-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; sandbox"
"""What an answer another server's agent built gets (premium/servers.py: it marks it with X-Sudoo-Forwarded): never a
page or a script of the panel's origin, whatever its content."""


def install(app: Flask) -> None:
    app.before_request(_check_request)
    app.before_request(_shut_guard)
    app.before_request(_repository_guard)
    app.before_request(_limit_rate)
    app.after_request(_add_headers)
    app.after_request(_device_cookie)


def _limit_rate() -> None:
    """Requests per minute, per signed-in user or token, else per address (limits/); 429 beyond."""
    if not request.path.startswith(("/api/", "/hooks/")):
        return
    from sudoo.premium import servers

    if servers.is_agent():  # the main panel counted the request already
        return
    user = g.get("user")
    # per token, not per person a token acts for (X-Sudoo-Acting-For): a token cannot multiply its limit
    caller = (
        (f"token:{user['token_id']}" if user.get("token_id") else f"user:{user['name']}")
        if user
        else f"ip:{client_ip()}"
    )
    decision = limits.check_request(caller, changes=request.method not in SAFE_METHODS)
    if decision is None:
        return
    g.rate_limit = decision
    if not decision.allowed:
        g.retry_after = decision.reset_seconds
        abort(429, f"Too many requests. Try again in {decision.reset_seconds} seconds.")


LISTEN_HEADER = "X-Sudoo-Listen"
"""The address the web service listens on, set by itself on every request it forwards (web/Caddyfile)."""


def _behind_what_is_configured(headers: Headers) -> bool:
    """Whether the web service listens where EXPOSURE needs it (web/entrypoint.sh reads .env when it starts, so it
    may still listen where an earlier value said): only then has a request passed what sets the visitor's address."""
    listens = headers.get(LISTEN_HEADER, "").strip()
    if not listens:  # not from the web service, or from one of an earlier release
        return True
    proxied = config.exposure_mode(settings.exposure) == "proxy"
    try:
        found = ip_address(listens.strip("[]"))
    except ValueError:
        return False
    return found == ip_address(str(settings.proxy_listen) if proxied else "127.0.0.1")


def client_ip_of(headers: Headers, remote: str) -> str:
    """The visitor's address. The backend listens on 127.0.0.1 behind the web service, which sets X-Forwarded-For
    to the address it received the request from (replacing any sent by the visitor); in front of that, the
    exposure may name a header set by what is in front (Cloudflare's CF-Connecting-IP, the owner's proxy's
    X-Real-IP; for a list, its last address), and with EXPOSURE=direct the gateway sends it in X-Sudoo-Client-IP
    (the web service listens on 127.0.0.1 only, so nobody else can send that). Those headers count only while the web
    service listens where the exposure needs it."""
    provider = exposure.provider()
    named = (getattr(provider, "panel_client_ip_header", None), getattr(provider, "client_ip_header", None))
    for trusted in named if _behind_what_is_configured(headers) else ():
        if trusted and headers.get(trusted, "").strip():
            return headers.get(trusted, "").split(",")[-1].strip()
    forwarded = headers.get("X-Forwarded-For", "")
    if forwarded and remote in ("127.0.0.1", "::1"):
        return forwarded.split(",")[-1].strip()
    return remote


def client_ip() -> str:
    # remote_addr is always set for a request received over TCP
    return client_ip_of(request.headers, cast(str, request.remote_addr))


PANEL, PORTAL = "panel", "portal"


def audience(host: str) -> str:
    """Which address a request came to: PORTAL when its host is PORTAL_DOMAIN (the client portal), else PANEL."""
    name = host.strip().lower().rsplit(":", 1)[0] if not host.strip().startswith("[") else host.strip().lower()
    portal = str(settings.portal_domain or "")
    return PORTAL if portal and name.rstrip(".") == portal else PANEL


def user_of_session(
    data: Mapping[str, Any], check_idle: bool = True, audience: str | None = None
) -> dict[str, str] | None:
    """{"name", "role"} of a session's account while the session is valid, else None.

    Valid: the account exists, its password was not changed since (session_version), the session was not signed
    out (sid), and it is not older than SESSION_MAX_HOURS nor (with check_idle) unused for SESSION_IDLE_MINUTES.
    With `audience`: the session was started at that address (the panel's, or the client portal's), so a session
    never works at the other one.
    """
    name = data.get("user")
    account = accounts.get(name) if isinstance(name, str) else None
    now = time.time()
    sid = data.get("sid")
    valid = (
        account is not None
        and not accounts.is_disabled(account)
        and (audience is None or str(data.get("aud") or PANEL) == audience)
        and data.get("version") == account["session_version"]
        and (not check_idle or now - data.get("seen", 0) <= settings.session_idle_minutes * 60)
        and now - data.get("started", 0) <= settings.session_max_hours * 3600
        and not (isinstance(sid, str) and accounts.session_ended(sid))
    )
    return {"name": str(name), "role": roles.normalize(account["role"])} if valid and account is not None else None


def current_user() -> dict[str, str] | None:
    """{"name", "role"} of the signed-in account, or None (and the session is cleared)."""
    user = user_of_session(session, audience=audience(request.host))
    if user is None:
        if "user" in session:  # an ended session; a sign-in waiting for its second step is kept
            session.clear()
        return None
    now = time.time()
    if now - session["seen"] > 30:
        session["seen"] = now
    if "sid" not in session:  # a session started before sessions had an id gets one, so signing out can end it
        session["sid"] = secrets.token_urlsafe(16)
    return user


def own_session_version() -> int | None:
    """The session version of the signed-in browser session (None for an API token): a change that ends the other
    sessions refuses when this one was ended meanwhile (accounts.SessionEnded)."""
    version = session.get("version") if session.get("user") == g.user["name"] else None
    return version if isinstance(version, int) else None


def end_current_session() -> None:
    """Sign out: the session's id is remembered as ended (a copy of the cookie stops working), and the cookie is
    cleared."""
    sid = session.get("sid")
    if isinstance(sid, str):
        accounts.end_session(sid, float(session.get("started", time.time())))
    session.clear()


def start_session(name: str, version: int, restricted: str | None = None) -> None:
    """A new session (a new cookie, so nothing from before signing in carries over). A restricted session opens
    only what its task needs (signin.restriction: choose a password, set up a second factor). It belongs to the
    address it started at (audience): the panel's or the client portal's, never both."""
    if accounts.is_disabled(accounts.get(name)):  # every way of signing in ends here
        audit.record(name, client_ip(), "sign-in refused (account disabled)", ok=False)
        abort(403, "This account is disabled. Ask an administrator to enable it.")
    now = time.time()
    session.clear()
    session.permanent = True
    session.update(
        user=name, version=version, sid=secrets.token_urlsafe(16), csrf=secrets.token_urlsafe(32), started=now, seen=now
    )
    session["restricted"] = restricted
    session["aud"] = audience(request.host)


def _same_origin() -> bool:
    origin = request.headers.get("Origin")
    return origin is None or urlsplit(origin).netloc == request.host


API_PREFIX = "/api/v1/"  # the API: an API token and signature (other systems) or a session (the browser)


def is_api(path: str) -> bool:
    """Whether an address is the API's: /api and everything under it (an unknown one answers a 404 problem)."""
    return path == "/api" or path.startswith("/api/")


MCP_PATH = "/mcp"
HOOKS_PREFIX = "/hooks/"  # webhooks of update triggers: each checks its sender's own signature
PUBLIC_API = {
    ("GET", "/api/v1/setup"),
    ("POST", "/api/v1/setup"),
    # the setup wizard: each checks the setup code itself (or, for the server check, a signed-in admin)
    ("GET", "/api/v1/setup/server-check"),
    ("GET", "/api/v1/setup/draft"),
    ("PUT", "/api/v1/setup/draft"),
    ("POST", "/api/v1/setup/test-email"),
    ("GET", "/api/v1/contact"),
    ("GET", "/api/v1/portal"),  # whether this is the client portal's address, its name and colour (sign-in page)
    ("POST", "/api/v1/session"),
    ("POST", "/api/v1/session/second-factor"),
    ("GET", "/api/v1/session/options"),  # which ways to sign in the page offers
    ("POST", "/api/v1/session/email-code"),  # a sign-in code by e-mail, without a password (auth/email_sign_in.py)
    ("POST", "/api/v1/session/email-code/verify"),
    ("POST", "/api/v1/session/github"),  # Continue with GitHub (auth/github.py)
    ("POST", "/api/v1/session/github/callback"),
    ("POST", "/api/v1/session/passkey/options"),  # sign in with a passkey (auth/passkeys.py)
    ("POST", "/api/v1/session/passkey"),
    ("POST", "/api/v1/invitation"),  # an invitee: who is invited, then accepting (web/v1/invitations.py)
    ("POST", "/api/v1/invitation/accept"),
    ("POST", "/api/v1/access-requests"),  # a person asks for an account; the same answer for every address
    ("POST", "/api/v1/access-requests/confirm"),  # and confirms their address from the e-mailed link
    ("GET", "/api/v1/licence/text"),  # the agreement this release bundles, shown at first-run setup
    ("POST", "/api/v1/servers/join"),  # a new server's agent with its join code (402 without several servers)
    ("GET", "/api/v1/company/logo"),  # the company's logo in its customers' e-mails, fetched by mail programs
}
PUBLIC_API_PREFIXES = ("/api/v1/session/second-factor/",)  # sending a code, between the two sign-in steps
PUBLIC_API_READ_PREFIXES = ("/api/v1/servers/agent-packages", "/api/v1/public-status/")
"""GET without a session: a server's agent fetching packages with its join code or its own signature (premium/agent.py;
402 without several servers), and a project's public status page (its token is in the path; web/v1/project_status.py)."""
RESTRICTED_PREFIXES = ("/api/v1/session", "/api/v1/account", "/api/v1/contact")  # all a restricted session opens
LICENCE_PREFIXES = (*RESTRICTED_PREFIXES, "/api/v1/licence")  # all a super admin can open before accepting it


SUPPORT_ENVIRON = "sudoo.support"
"""The WSGI environment key that carries Sudoo.sh support's user for a request the support channel runs in this
process (support/channel.py). Keys from the network never look like this (HTTP headers become HTTP_*)."""

PLUGIN_ENVIRON = "sudoo.plugin_caller"
"""The same for a service call of a plugin (plugin_services.py): the person or token it acts for, already checked, with
the plugin's ceiling (projects/access.py CEILING)."""


def _check_request() -> ResponseReturnValue | None:
    from sudoo.premium import servers

    if servers.is_agent():
        # a server's agent listens on no port: every request is one the main panel passed on over its signed
        # channel, run here in-process for the person it names with the permissions it gives (premium/agent.py)
        forwarded = request.environ.get(servers.FORWARDED_ENV)
        if not isinstance(forwarded, dict) or forwarded.get("via") != "panel":
            abort(404)
        g.user = forwarded
        return None
    support_user = request.environ.get(SUPPORT_ENVIRON)
    if support_user is not None:
        _authenticate_support_call(support_user)
        return None
    plugin_user = request.environ.get(PLUGIN_ENVIRON)
    if plugin_user is not None:
        if not isinstance(plugin_user, dict) or access.CEILING not in plugin_user:
            abort(404)
        g.user = plugin_user
        _check_json_body()
        return None
    if request.path.startswith(HOOKS_PREFIX) or request.path in PUBLIC_PATHS:
        return None
    if request.path.startswith(API_PREFIX):
        if _upload_piece():
            # one piece of an imported database (web/v1/imports.py), or a project's picture (projects/images.py)
            request.max_content_length = (
                ACCOUNT_PICTURE_MAX
                if ACCOUNT_PICTURE_RE.match(request.path)
                else PROJECT_IMAGE_MAX if PROJECT_IMAGE_RE.match(request.path) else UPLOAD_PIECE_MAX
            )
        if "Authorization" in request.headers:
            _authenticate_api_call()
        else:
            _authenticate_browser_call()
        _check_json_body()
        return None
    if request.path == MCP_PATH:  # its view checks the token, the origin and the limits itself (web/mcp.py)
        return None
    if is_api(request.path):  # /api itself, or another version than v1: there is nothing there
        abort(404)
    # the documentation's images: read only, for a signed-in session
    if request.method not in SAFE_METHODS:
        abort(405)
    g.user = current_user()
    if not g.user:
        return redirect("/login")
    return None


SHUT_EXEMPT = frozenset({"projects.list_projects", "clients.ask", "clients.emergency"})
"""The endpoints a shut project still answers: the project list (it shows the card), Ask for access and a super admin's
emergency access."""
_SHUT_TOLD: dict[tuple[str, str], float] = {}
SHUT_TELL_SECONDS = 300
SHUT_TOLD_MAX = 2000


PROJECT_BEARING_ARGS = frozenset(
    {"job_id", "file_name", "build_id", "channel_id", "move_id", "upload_id", "profile_id", "message_id", "domain"}
)
"""Route arguments that belong to a project or an instance without naming it: the guard finds their project, and when
it cannot (and some project is shut to the caller) the request is refused."""


def _shut_scope() -> tuple[Mapping[str, Any] | None, str | None, bool]:
    """(project, branch, unresolved): the project (and branch) the request names: any route with a project_id (outside
    the client portal, whose clients are let through) [and a branch], /instances/<name>, a job (its instance) or a
    backup file (its instance, else the project it recorded); `unresolved` when an argument of PROJECT_BEARING_ARGS
    belongs to something that could not be traced."""
    from sudoo import projects
    from sudoo.core import jobs
    from sudoo.instances import backups

    args = request.view_args or {}
    if args.get("project_id") and not request.path.startswith(f"{API_PREFIX}client/"):
        return projects.get(str(args["project_id"])), (str(args["branch"]) if args.get("branch") else None), False
    if args.get("name") and request.path.startswith(f"{API_PREFIX}instances/"):
        project, branch = access.scope_of_instance(str(args["name"]))
        return project, branch, False
    if args.get("order_id"):  # an order belongs to the project and branch it was entered for
        from sudoo.sales import orders

        order = orders.get(str(args["order_id"]))
        if order is not None and order.get("project"):
            return projects.get(str(order["project"])), (str(order["branch"]) if order.get("branch") else None), False
        return None, None, False
    if args.get("subscription_id"):  # as an order
        from sudoo.sales import subscriptions

        held = subscriptions.get(str(args["subscription_id"])) or {}
        if held.get("project"):
            return projects.get(str(held["project"])), (str(held["branch"]) if held.get("branch") else None), False
        return None, None, False
    if args.get("job_id"):
        job = jobs.find(str(args["job_id"]))
        if job is not None and not jobs.is_panel_job(job.instance):
            project, branch = access.scope_of_instance(job.instance)
            return project, branch, False
        return None, None, job is None
    if args.get("file_name"):
        found = next((b for b in backups.all_backups() if b["file"] == str(args["file_name"])), None)
        if found is None:
            return None, None, True
        recorded = backups.scope(found["file"])
        if recorded and recorded[0]:
            return projects.get(recorded[0]), recorded[1] or None, False
        project, branch = access.scope_of_instance(str(found["instance"]))
        return project, branch, False
    return None, None, bool(PROJECT_BEARING_ARGS & set(args))


def _shut_guard() -> ResponseReturnValue | None:
    """The net under every route of a project: a closed project is shut to the people the client does not let
    through (projects/access.py project_shut) before the view runs, whatever token they use. If the check itself
    fails, the request is refused (never opened up)."""
    from sudoo.premium import servers

    if not settings.closed_projects_shut or not request.path.startswith(API_PREFIX) or servers.is_agent():
        return None  # a server's agent runs what the main panel passed on, after this check ran there
    user = g.get("user")
    if not user or ".".join((request.endpoint or "").split(".")[-2:]) in SHUT_EXEMPT:
        return None
    try:
        project, branch, unresolved = _shut_scope()
        shut = access.project_shut(user, project, branch) if project is not None else None
        if shut is None and unresolved and access.any_shut_to(user):  # cannot tell whose it is: refuse
            shut = (403, "This cannot be opened while a project is closed by its client.")
    except Exception:  # noqa: BLE001 - keep the rules already enforced: refuse
        shut = (403, "This project cannot be opened right now.")
        project, branch = None, None
    if shut is None:
        return None
    now = time.monotonic()
    key = (str(user.get("name")), str((project or {}).get("id")))
    if len(_SHUT_TOLD) >= SHUT_TOLD_MAX:  # expired entries go; the table never grows past SHUT_TOLD_MAX
        for old in [k for k, at in _SHUT_TOLD.items() if now - at > SHUT_TELL_SECONDS]:
            del _SHUT_TOLD[old]
        if len(_SHUT_TOLD) >= SHUT_TOLD_MAX:
            _SHUT_TOLD.clear()
    if now - _SHUT_TOLD.get(key, -1e9) > SHUT_TELL_SECONDS:  # one line per person and project, not one per call
        _SHUT_TOLD[key] = now
        audit.record(
            str(user.get("name")),
            client_ip(),
            "refused: project closed by its client",
            detail=f"{(project or {}).get('id', '?')}{' ' + branch if branch else ''}",
            ok=False,
        )
    abort(shut[0], shut[1])


REPOSITORY_ACTIONS = {"connect-repository": "repo", "add-submodule": "url"}  # the action: the field that names one


def _repository_guard() -> None:
    """The actions that name a repository, for an instance of another server: they are passed on before their view
    runs, and the server's agent does not know the projects, so the panel decides here (refuse_repository). A repository or a
    branch the caller does not see gets the answer the agent gives for one that does not exist."""
    if request.method != "POST" or not g.get("user"):
        return
    from sudoo import projects
    from sudoo.premium import servers
    from sudoo.repos import access_check, github

    args = request.view_args or {}
    field = REPOSITORY_ACTIONS.get(str(args.get("action")))
    if field is None or not args.get("name") or servers.is_agent() or servers.remote(str(args["name"])) is None:
        return
    data = request.get_json(silent=True, force=True)
    data = data if isinstance(data, dict) else {}
    named = data.get(field)
    if not isinstance(named, str) or not named.strip():
        return
    named, asked = named.strip(), data.get("branch")
    if not github.repo_name(named):
        refuse_repository(named)
        return  # not a repository address: the agent says so
    unseen = unseen_repository(named)
    if unseen and args.get("action") == "add-submodule":
        unseen = not _submodule_allowed(str(args["name"]), named)
    branch = asked if isinstance(asked, str) else ""
    if not branch.strip() and args.get("action") == "connect-repository":
        branch = "main"  # what the action takes without one
    unseen_branch = not unseen and restricted_from(projects.by_repository(github.repo_name(named) or ""), branch)
    if unseen or unseen_branch:
        problem = access_check.unreachable(named, branch, unseen=unseen, unseen_branch=unseen_branch)
        abort(409, problem) if problem else abort(*access.NO_SUCH_REPOSITORY)


def _submodule_allowed(name: str, address: str) -> bool:
    """Whether the instance's project may use the repository as a submodule (Projects allowed as submodules)."""
    from sudoo.repos import submodule_guard

    project = access.scope_of_instance(name)[0]
    try:
        submodule_guard.check_scope(address, str(project["id"]) if project is not None else None)
    except submodule_guard.SubmoduleRefused:
        return False
    return True


def restricted_from(project: Mapping[str, Any] | None, branch: str) -> bool:
    """Whether this branch of the project is a restricted one that the caller does not see."""
    if project is None or not access.branch_access(project, branch).get("restricted"):
        return False
    return not access.sees_branch(g.user, project, branch)


UPLOAD_PIECE_RE = re.compile(r"^/api/v1/instances/[a-z0-9][a-z0-9-]{0,30}/imports/[A-Za-z0-9_-]{16,40}$")
MOVE_PIECE_RE = re.compile(
    r"^/api/v1/projects/[a-z0-9][a-z0-9-]{0,39}/odoosh-move/[A-Za-z0-9_-]{6,64}/uploads/[A-Za-z0-9_-]{16,40}$"
)
"""One piece of a file sent under an Odoo.sh move for a branch that has no instance yet (web/v1/odoosh_move.py)."""
LINK_PIECE_RE = re.compile(r"^/api/v1/odoosh-upload/files/[A-Za-z0-9_-]{16,40}$")
"""One piece of a file a client sends through an upload link (web/v1/odoosh_link.py), no account."""
UPLOAD_LINK_PREFIX = "/api/v1/odoosh-upload/"
"""The client's upload link answers without a session: each call checks its own code (X-Upload-Code)."""
UPLOAD_PIECE_MAX = 8 * 2**20 + 1024
"""Requests are small JSON documents, except one piece of a database being imported: PUT on UPLOAD_PIECE_RE as
application/octet-stream, at most 8 MB (instances/imports.py CHUNK_MAX)."""
PROJECT_IMAGE_RE = re.compile(r"^/api/v1/(client/)?projects/[a-z0-9][a-z0-9-]{0,39}/images/(icon|banner)$")
PROJECT_IMAGE_MAX = 2**20 + 1024
ACCOUNT_PICTURE_RE = re.compile(r"^/api/v1/accounts/me/picture$")
ACCOUNT_PICTURE_MAX = 2048 * 1024 + 1024
"""A person's own profile picture (account_pictures.py): PUT on ACCOUNT_PICTURE_RE as application/octet-stream, at most
ACCOUNT_PICTURE_MAX_KB (2 MB at most, checked there)."""
"""A project's icon or banner (projects/images.py): PUT on PROJECT_IMAGE_RE (the staff route, or the client portal's
under /client) as application/octet-stream, the picture itself, at most 1 MB (the icon 256 KB, checked there)."""


def _upload_piece() -> bool:
    return (
        request.method == "PUT"
        and request.mimetype == "application/octet-stream"
        and (
            UPLOAD_PIECE_RE.match(request.path) is not None
            or MOVE_PIECE_RE.match(request.path) is not None
            or LINK_PIECE_RE.match(request.path) is not None
            or PROJECT_IMAGE_RE.match(request.path) is not None
            or ACCOUNT_PICTURE_RE.match(request.path) is not None
        )
    )


BAD_JSON = "The request body is not valid JSON. Send a JSON object, for example {}."
LONE_SURROGATE = (
    "The request contains a broken character (half of a character pair, such as \\ud800). Type the text again."
)
_SURROGATE = re.compile("[\ud800-\udfff]")


def _has_surrogate(value: Any) -> bool:
    """Whether a lone surrogate is anywhere in a JSON value, its keys included (json.loads keeps one as it is; a real
    pair such as an emoji is joined into one character, so only broken halves are left in the range). Walked without
    recursion, so a deeply nested body costs no stack."""
    waiting = [value]
    while waiting:
        item = waiting.pop()
        if isinstance(item, str):
            if _SURROGATE.search(item):
                return True
        elif isinstance(item, dict):
            waiting.extend(item.keys())
            waiting.extend(item.values())
        elif isinstance(item, list):
            waiting.extend(item)
    return False


def _check_json_body() -> None:
    """A JSON body is read once here, for every /api/v1 request: one that is not JSON is refused with 400 (never read
    as {}, which would run the action with its defaults), text with a lone surrogate with 422."""
    if request.mimetype != "application/json" or not request.content_length and not request.get_data(cache=True):
        return
    try:
        data = json.loads(request.get_data(cache=True))
    except (ValueError, RecursionError):  # UnicodeDecodeError and json.JSONDecodeError are ValueErrors
        abort(400, BAD_JSON)
    if _has_surrogate(data):
        abort(422, LONE_SURROGATE)


def _authenticate_support_call(user: Any) -> None:
    """A request Sudoo.sh support makes through the support channel: only /api/v1, only while its grant is active."""
    from sudoo.premium import stubs

    if not isinstance(user, dict) or not request.path.startswith(API_PREFIX):
        abort(404)
    if stubs.support_grant(user) is None:  # without the support package: never
        abort(403, "Support access to this panel was withdrawn or has ended.")
    g.user = user


def _authenticate_browser_call() -> None:
    """An /api/v1 call from the panel's web app: same origin, JSON, a valid session and its CSRF token."""
    if request.method not in SAFE_METHODS:
        if not _same_origin():
            abort(403, "Request blocked: it did not come from this panel.")
        if request.content_length and request.mimetype != "application/json" and not _upload_piece():
            abort(415, "Requests must be sent as JSON.")
    if (
        (request.method, request.path) in PUBLIC_API
        or (request.method == "POST" and request.path.startswith(PUBLIC_API_PREFIXES))
        or (request.method == "GET" and request.path.startswith(PUBLIC_API_READ_PREFIXES))
        or (request.method in ("POST", "PUT") and request.path.startswith(UPLOAD_LINK_PREFIX))
    ):
        return
    g.user = current_user()
    if not g.user:
        abort(401, "Your session has ended. Please sign in again.")
    from . import step_up  # the confirmation window: dropped after an idle gap, moved on by real actions only

    step_up.touch(request.headers.get(step_up.ACTIVITY_HEADER) == "1")
    task = session.get("restricted")
    if task and not request.path.startswith(RESTRICTED_PREFIXES):
        if task == "password":
            abort(403, "Choose your own password first.")
        from sudoo import auth

        if auth.needs_authenticator(accounts.get(g.user["name"]) or {}):
            abort(403, auth.AUTHENTICATOR_NEEDED)
        abort(403, "Set up a second factor first.")
    if g.user["role"] == roles.CLIENT and not _may_call(CLIENT_ENDPOINTS, request.method, request.path):
        audit.record(g.user["name"], client_ip(), "refused: outside the client portal", ok=False,
                     detail=f"{request.method} {request.path}"[:300])  # fmt: skip
        abort(403, CLIENTS_USE_THE_PORTAL)
    if g.user["role"] == "super_admin" and not request.path.startswith(LICENCE_PREFIXES) and licence.pending():
        # instances keep running and serving; only managing them waits for the acceptance (licence/__init__.py)
        abort(403, "Accept the Sudoo.sh Licence Agreement first.")
    if request.method not in SAFE_METHODS and not hmac.compare_digest(
        request.headers.get("X-CSRF-Token", ""), session.get("csrf", "")
    ):
        abort(403, "Your session has expired. Please reload the page.")


class Headers(Protocol):
    """Request headers, looked up without regard to case (Flask's and aiohttp's both are)."""

    def get(self, key: str, default: str, /) -> str: ...

    def __contains__(self, key: str, /) -> bool: ...


SCOPE_ROLES = {
    "read": "viewer",
    "instances": roles.CONNECTED_APP,
    "developer": roles.DEVELOPER_TOKEN,
    "write": "admin",
    "orders.write": roles.ORDERS_APP,
    "support.ask": roles.SUPPORT_ASK_APP,
    "support.read": roles.SUPPORT_READ_APP,
}
"""The role an API token acts as, by its scope (roles.py)."""

ACTING_FOR_HEADER = "X-Sudoo-Acting-For"

_NAME = r"[^/]+"
CONNECTED_APP_ENDPOINTS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (method, re.compile(f"{API_PREFIX}{path}"))
    for method, path in (
        ("GET", "versions"),
        ("GET", "instances"),
        ("POST", "instances"),
        ("GET", f"instances/{_NAME}"),
        ("PATCH", f"instances/{_NAME}"),
        ("DELETE", f"instances/{_NAME}"),
        ("POST", f"instances/{_NAME}/actions/{_NAME}"),  # which actions: v1/instances.CONNECTED_APP_ACTIONS
        ("GET", "instance-quota"),
        ("GET", f"jobs/{_NAME}"),
    )
)
"""All a token with the instances scope may call (method, path): its role's permissions open more endpoints than a
connected app needs (GitHub repositories, metrics, the documentation...), so the scope is narrowed to these."""


DEVELOPER_ENDPOINTS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (method, re.compile(f"{API_PREFIX}{path}"))
    for method, path in (
        ("GET", "versions"),
        ("GET", "instances"),
        ("POST", "instances"),  # development instances only (v1/instances.create)
        ("GET", f"instances/{_NAME}"),
        ("DELETE", f"instances/{_NAME}"),  # development instances only
        ("GET", f"instances/{_NAME}/logs(/files|/entries|/download|/stream)?"),
        ("GET", f"instances/{_NAME}/resources"),
        ("GET", f"instances/{_NAME}/mail(/.+)?"),
        ("POST", f"instances/{_NAME}/actions/{_NAME}"),  # which actions: v1/instances.DEVELOPER_ACTIONS
        ("GET", "instance-quota"),
        ("GET", "instance-plan"),
        ("GET", "repositories/modules"),  # the module picker of a new instance
        ("GET", "odoo-apps"),
        ("GET", "jobs"),
        ("GET", f"jobs/{_NAME}"),
        ("GET", f"jobs/{_NAME}/log"),
        ("GET", "projects"),
        ("GET", f"projects/{_NAME}"),
        ("POST", f"projects/{_NAME}/branches/.+/instances"),  # development branches only (v1/projects)
        ("GET", "events"),
    )
)
"""All a token with the developer scope may call (method, path): its role (roles.DEVELOPER_TOKEN) ∩ its owner's
role still decides, and the project access of its owner applies. Settings, accounts, teams, access, locks, stages,
restores, backups, domains, off-site copies, shells and credentials are not here."""


ORDERS_APP_ENDPOINTS: tuple[tuple[str, re.Pattern[str]], ...] = ((("POST", re.compile(f"{API_PREFIX}orders"))),)
"""All a token with the orders.write scope may call: entering an order (the store, through the hub)."""


SUPPORT_READ_ENDPOINTS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (method, re.compile(f"{API_PREFIX}{path}"))
    for method, path in (
        ("GET", "support/tickets"),
        ("GET", f"support/tickets/{_NAME}"),
        ("GET", f"support/tickets/{_NAME}/timeline"),
        ("GET", f"support/tickets/{_NAME}/report"),
    )
)
"""All a token with the support.read scope may call: reading AI support tickets (api/v1/support_ai.py)."""

SUPPORT_ASK_ENDPOINTS: tuple[tuple[str, re.Pattern[str]], ...] = (
    *SUPPORT_READ_ENDPOINTS,
    ("POST", re.compile(f"{API_PREFIX}support/tickets")),
    ("POST", re.compile(f"{API_PREFIX}support/tickets/{_NAME}/cancel")),
)
"""All a token with the support.ask scope may call: the reads above, asking, and cancelling."""


CLIENT_ENDPOINTS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (method, re.compile(f"{API_PREFIX}{path}"))
    for method, path in (
        ("GET", "session"),
        ("DELETE", "session"),
        ("PUT", "session/password"),
        ("GET", "account"),
        ("PATCH", "account"),
        ("POST", "account/.+"),
        ("PUT", "account/.+"),
        ("DELETE", "account/.+"),
        ("GET", "contact"),
        ("GET", "portal"),
        ("GET", "ui-layout"),  # the interface layout's rules for clients (presentation of what it already sees)
        ("GET", "client(/.+)?"),
        ("POST", "client/.+"),
        ("PUT", "client/.+"),
        ("DELETE", "client/.+"),
        ("GET", f"backups/{_NAME}"),  # downloading one of its projects' backups, where it was given them
        ("GET", f"instances/{_NAME}/shell"),  # a shell, where it was given one
        ("POST", f"instances/{_NAME}/shell/tickets"),
    )
)
"""All a client account may call (method, path): its own session and account, and the client portal's API
(web/v1/clients.py). What it may do there is decided again per project (projects/access.py); nothing of the panel
itself (settings, accounts, the audit log, other projects, instances outside its projects) is reachable."""


def _may_call(endpoints: tuple[tuple[str, re.Pattern[str]], ...], method: str, path_with_query: str) -> bool:
    path = path_with_query.split("?", 1)[0]
    method = "GET" if method == "HEAD" else method
    return any(method == allowed and pattern.fullmatch(path) for allowed, pattern in endpoints)


def _connected_app_may_call(method: str, path_with_query: str) -> bool:
    return _may_call(CONNECTED_APP_ENDPOINTS, method, path_with_query)


def acting_for(headers: Headers) -> str | None:
    """The X-Sudoo-Acting-For header: who, in the calling system, the call is made for (None when not sent).
    Raises PermissionError(message, 400) when it is sent but is not 1-120 letters, digits or ._@+-"""
    if ACTING_FOR_HEADER not in headers:
        return None
    value = headers.get(ACTING_FOR_HEADER, "")
    if not api_tokens.ACTING_FOR_RE.fullmatch(value):
        raise PermissionError(
            f"{ACTING_FOR_HEADER} must be 1 to 120 letters, digits, dots, dashes, underscores, @ or +.", 400
        )
    return value


def refuse_outside_scope(scope: str, name: str, ip: str | None, method: str, path_with_query: str) -> None:
    """PermissionError(message, 403), audit-logged, when a token of `scope` may not make this call at all."""
    if scope == "read" and method not in SAFE_METHODS:
        audit.record(name, ip, "API change refused (read-only token)", ok=False)
        raise PermissionError("This API token can only read. Create a token with the write scope to make changes.", 403)
    if scope == "instances" and not _connected_app_may_call(method, path_with_query):
        audit.record(name, ip, "API call refused (instances scope)", ok=False, detail=f"{method} {path_with_query}")
        raise PermissionError(
            "This API token has the instances scope: it can list, create, start, pause, restart, back up, extend "
            "and delete instances, nothing else.",
            403,
        )
    if scope == "orders.write" and not _may_call(ORDERS_APP_ENDPOINTS, method, path_with_query):
        audit.record(name, ip, "API call refused (orders.write token)", ok=False, detail=f"{method} {path_with_query}")
        raise PermissionError("This API token can only enter orders (POST /api/v1/orders).", 403)
    for support_scope, allowed in (("support.ask", SUPPORT_ASK_ENDPOINTS), ("support.read", SUPPORT_READ_ENDPOINTS)):
        if scope == support_scope and not _may_call(allowed, method, path_with_query):
            audit.record(name, ip, f"API call refused ({scope} token)", ok=False, detail=f"{method} {path_with_query}")
            raise PermissionError(
                f"This API token has the {scope} scope: it can use AI support's tickets "
                f"({'ask, cancel and read' if scope == 'support.ask' else 'read'}), nothing else.",
                403,
            )
    if scope == "developer" and not _may_call(DEVELOPER_ENDPOINTS, method, path_with_query):
        audit.record(name, ip, "API call refused (developer scope)", ok=False, detail=f"{method} {path_with_query}")
        raise PermissionError(
            "This API token has the developer scope: it can read projects, branches, instances, logs, jobs and "
            "caught e-mails, start, pause, restart and update instances, and create development instances; "
            "nothing else.",
            403,
        )


CLIENTS_USE_THE_PORTAL = "Client accounts use the client portal only."


def stream_refusal(
    user: Mapping[str, Any], session_data: Mapping[str, Any] | None, path: str, client_events: bool = False
) -> str | None:
    """Why a session may not open the live address `path`, or None: the same rules as for every other call of the API
    (_authenticate_browser_call). `client_events`: the address serves client accounts itself, with their own part."""
    if session_data is not None and session_data.get("restricted") and not path.startswith(RESTRICTED_PREFIXES):
        return "Finish setting up your sign-in first."
    if access.is_client(user) and not client_events and not _may_call(CLIENT_ENDPOINTS, "GET", path):
        return CLIENTS_USE_THE_PORTAL
    return None


def user_of_token(token: Mapping[str, Any], name: str) -> dict[str, str]:
    """The user a verified token acts as."""
    return {
        "name": name,
        "role": SCOPE_ROLES.get(str(token["scope"]), "viewer"),
        "token_id": str(token["id"]),
        "owner": str(token.get("created_by") or ""),  # whose teams and grants apply (projects/access.py)
    }


def api_caller(headers: Headers, method: str, path_with_query: str, body: bytes, ip: str) -> dict[str, str]:
    """The user an API-token call acts as: {"name": "api:<token name>", "role", "token_id"}; "api:<token name> for
    <person>" when the call says on whose behalf it is made (X-Sudoo-Acting-For, signed). Raises PermissionError
    with the HTTP status as its second argument when the call is refused; refusals are counted and audit-logged."""
    if accounts.THROTTLE.seconds_to_wait(ip, "api-token"):
        raise PermissionError("Too many refused API calls from this address. Try again in 15 minutes.", 429)
    person = acting_for(headers)
    try:
        token = api_tokens.verify(
            headers.get("Authorization", ""),
            headers.get("X-Sudoo-Timestamp", ""),
            headers.get("X-Sudoo-Nonce", ""),
            headers.get("X-Sudoo-Signature", ""),
            method,
            path_with_query,
            body,
            person,
        )
    except PermissionError as error:
        accounts.THROTTLE.failed(ip, "api-token")
        audit.record("api", ip, "API call refused", ok=False, detail=str(error))
        raise PermissionError(str(error), 401) from error
    name = f"api:{token['name']}" + (f" for {person}" if person else "")
    if refused := api_tokens.owner_refusal(token):
        audit.record(name, ip, "API call refused (the token's owner is disabled or deleted)", ok=False)
        raise PermissionError(refused, 403)
    refuse_outside_scope(str(token["scope"]), name, ip, method, path_with_query)
    return user_of_token(token, name)


def _path_with_query() -> str:
    query = request.query_string.decode()
    return f"{request.path}?{query}" if query else request.path


def _authenticate_api_call() -> None:
    """Accept an /api/v1 call with an API token only when its signature is valid; act as "api:<token name>"."""
    if request.content_length and request.mimetype != "application/json" and not _upload_piece():
        abort(415, "Requests must be sent as JSON.")
    try:
        g.user = api_caller(request.headers, request.method, _path_with_query(), request.get_data(), client_ip())
    except PermissionError as error:
        abort(error.args[1], error.args[0])


def _device_cookie(response: Response) -> Response:
    """The browser's long-lived device cookie (auth/devices.py), set at a sign-in. Not the session's cookie: signing out
    keeps it, so the same browser is the same device next time."""
    from sudoo.auth import devices

    value = g.get("device_cookie")
    if value:
        response.set_cookie(
            devices.COOKIE,
            value,
            max_age=settings.device_cookie_days * 86400,
            path="/",
            secure=bool(current_app.config.get("SESSION_COOKIE_SECURE")),
            httponly=True,
            samesite="Lax",
        )
    return response


def _add_headers(response: Response) -> Response:
    # the documentation's diagrams are SVG files with their own colours (an inline <style>) and no scripts
    response.headers["Content-Security-Policy"] = (
        SVG_POLICY if response.mimetype == "image/svg+xml" else CONTENT_SECURITY_POLICY
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    if response.headers.pop("X-Sudoo-Forwarded", None) is not None:
        # an answer of another server's agent: whatever it holds, never a page or a script on the panel's origin
        response.headers["Content-Security-Policy"] = FORWARDED_POLICY
    if response.headers.pop("X-Sudoo-Frame", None) == "caught-mail" and response.mimetype == "text/html":
        # a caught e-mail's HTML (web/v1/caught_mail.py): shown only in a sandboxed frame of the panel itself
        from .v1.caught_mail import HTML_POLICY

        response.headers["Content-Security-Policy"] = HTML_POLICY
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    if exposure.provider().https:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
    if request.path.startswith("/api/") or response.mimetype == "text/html":
        response.headers["Cache-Control"] = "no-store"
    decision = g.get("rate_limit")
    if decision is not None:  # IETF RateLimit header fields
        response.headers["RateLimit-Limit"] = str(decision.limit)
        response.headers["RateLimit-Remaining"] = str(decision.remaining)
        response.headers["RateLimit-Reset"] = str(decision.reset_seconds)
    if response.status_code == 429:
        response.headers["Retry-After"] = str(g.get("retry_after") or 900)
    return response


def _instance_in_path() -> str | None:
    """The instance named in the path (/api/v1/instances/<name>/...), when the endpoint is about one."""
    name = (request.view_args or {}).get("name")
    if isinstance(name, str) and request.path.startswith(f"{API_PREFIX}instances/"):
        return name
    return None


def can(permission: str) -> bool:
    """Whether the caller has `permission`: their role's (roles.py), and in an instance of a project (the instance
    the path names) what their access there gives (projects/access.py: role ∩ grant, locked branches)."""
    name = _instance_in_path()
    if name is not None:
        return access.allowed_instance(g.user, permission, name)
    return permission in access.role_permissions(g.user)


def shows_technical_details() -> bool:
    """Whether the caller sees the technical reason under a plain failure message: ERRORS_TECHNICAL_DETAILS is on and
    they administer the panel (settings.manage, which a super admin has)."""
    if not settings.errors_technical_details or not getattr(g, "user", None):
        return False
    return g.user.get("role") == "super_admin" or "settings.manage" in access.role_permissions(g.user)


def message_for_user(text: str | None) -> str | None:
    """`text`, followed by who to contact when the caller cannot fix things themselves."""
    if getattr(g, "user", None) and not can("accounts.manage"):
        return f"{text} {settings.contact_sentence()}"
    return text


def refuse_unless(permission: str, what: str, instance: str | None = None) -> None:
    """403 (404 for an instance the caller may not see) unless the caller has `permission`, in `instance` (default:
    the instance the path names); audit-logged."""
    name = instance or _instance_in_path()
    if name is not None:
        found = access.instance_refusal(g.user, permission, name)
    elif permission not in access.reach_permissions(g.user):  # each project's role is checked again by the endpoint
        found = (403, "")
    else:
        found = None
    if found is None:
        return
    status, message = found
    audit.record(g.user["name"], client_ip(), f"refused: {what}", instance=name, ok=False)
    if (not message or message.startswith("Your role cannot")) and permission not in access.reach_permissions(g.user):
        needed = roles.PERMISSIONS[permission].lower()
        abort(403, f"Your role cannot do this ({needed}). {settings.contact_sentence()}")
    abort(status, message)


def refuse_support(what: str) -> None:
    """403 for Sudoo.sh support, whose access ends with its grant: it makes nothing that goes on working after that."""
    if g.user.get("support"):
        audit.record(g.user["name"], client_ip(), f"refused: {what}"[:200], ok=False, detail="support access")
        abort(403, "Sudoo.sh support cannot do this: it would stay after the support access has ended.")


def require[**P, R](permission: str) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Decorator: the endpoint needs `permission` (in the instance the path names, when it names one)."""

    def decorate(view: Callable[P, R]) -> Callable[P, R]:
        @wraps(view)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            refuse_unless(permission, request.path)
            return view(*args, **kwargs)

        return wrapper

    return decorate


def refuse_repository(address: str) -> None:
    """404 when the caller may not use the repository they named (REPOSITORIES_WITHOUT_PROJECT); audit-logged."""
    _refuse_repository(address, access.repository_refusal, "use a repository")


def refuse_reading_repository(address: str) -> None:
    """404 when the caller may not read the repository they named or its access: a project's repository is only for
    whoever sees the project (projects/access.py repository_reading_refusal); audit-logged."""
    _refuse_repository(address, access.repository_reading_refusal, "read a repository")


def unseen_repository(address: str) -> bool:
    """Whether `address` is the repository of a project the caller does not see: it is answered as one that does not
    exist (repos/access_check.py stand_in). 404 for who may not name any repository of no project."""
    from sudoo import projects
    from sudoo.repos import github

    name = github.repo_name(address) or ""
    if (
        projects.by_repository(name) is not None
        and access.uses_free_repositories(g.user)
        and access.repository_reading_refusal(g.user, name)
    ):
        audit.record(g.user["name"], client_ip(), "refused: use a repository", ok=False, detail=name[:200])
        return True
    refuse_repository(address)
    return False


def _refuse_repository(
    address: str, rule: Callable[[Mapping[str, Any], str], tuple[int, str] | None], what: str
) -> None:
    from sudoo.repos import github

    name = github.repo_name(address) or ""
    found = rule(g.user, name)
    if found is not None:
        audit.record(g.user["name"], client_ip(), f"refused: {what}", ok=False, detail=name[:200])
        abort(*found)


def refuse_without_feature(feature: str, what: str) -> None:
    """403 when the panel's plan does not include `feature` (entitlements.py), with where to get it; audit-logged."""
    from sudoo import entitlements

    refused = entitlements.feature_refusal(feature)
    if refused:
        audit.record(g.user["name"], client_ip(), f"refused: {what} (plan)", ok=False, detail=refused[:300])
        abort(403, refused)


class PremiumRequired(HTTPException):
    """402: the call needs a premium package that is not installed (premium/); the description names the plans."""

    code = 402


def refuse_without_premium(package_id: str, what: str) -> None:
    """402 when the premium package `package_id` does not run in this process, with which plans have it; logged."""
    from sudoo import premium

    if premium.loaded(package_id):
        return
    refused = premium.refusal(package_id)
    audit.record(g.user["name"], client_ip(), f"refused: {what} (premium feature not installed)", ok=False,
                 detail=refused[:300])  # fmt: skip
    raise PremiumRequired(refused)


def log(
    event: str,
    instance: str | None = None,
    detail: str | None = None,
    ok: bool = True,
    *,
    whole: bool = False,
    target: str | None = None,
) -> None:
    """Audit-log an event of the signed-in user. `whole`: keep `detail` beyond 300 characters; `target`: the account
    the event is about (audit.record)."""
    audit.record(g.user["name"], client_ip(), event, instance=instance, ok=ok, detail=detail, whole=whole,
                 target=target)  # fmt: skip
