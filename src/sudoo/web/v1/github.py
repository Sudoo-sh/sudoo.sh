"""GitHub: the panel's GitHub App, deploy keys and repository checks.

GET    /api/v1/github/app                          the GitHub App: connected?, installations (read from GitHub at
                                                   most once a minute), webhook
POST   /api/v1/github/app/manifest                 start Connect GitHub: the manifest and where to post it;
                                                   {"create_repositories": true} also asks for Administration:
                                                   write (new projects can get an empty repository);
                                                   {"repository_guard": true} also what the repository guard
                                                   needs (github_app.GUARD_PERMISSIONS)
POST   /api/v1/github/app                          finish it: {"code", "state"} from GitHub's redirect -> 201
DELETE /api/v1/github/app                          disconnect (forget the credentials); links to delete it on GitHub
POST   /api/v1/github/app/installations            record {"installation_id"} after installing on GitHub -> 201
POST   /api/v1/github/app/installations/sync       read the installations from GitHub again
DELETE /api/v1/github/app/installations/<id>       forget an installation -> 204
GET    /api/v1/github/repositories?q=              repositories readable through the app (repository picker);
                                                   meta.installations: where to choose them on GitHub
GET    /api/v1/deploy-keys                         deploy keys
POST   /api/v1/deploy-keys                         create for {"repo"}; the public key to add on GitHub -> 201
DELETE /api/v1/deploy-keys/<owner>/<repo>          delete -> 204
GET    /api/v1/push-messages                       Instant updates: each repository's state, never a secret
POST   /api/v1/push-messages                       set up for {"repo"}: the address and the secret, shown once -> 201
POST   /api/v1/push-messages/<owner>/<repo>/secret a new secret, shown once
DELETE /api/v1/push-messages/<owner>/<repo>        remove -> 204
GET    /api/v1/repositories/branches?url=          branches of a repository and its default branch
GET    /api/v1/repositories/access?url=&branch=    can the server read the repository and its submodules
GET    /api/v1/repositories/access-check?url=&branch=&refresh=
                                                   the check before creating (repos/access_check.py): the repository,
                                                   the branch and every submodule's repository, in plain words

Connecting, installing and disconnecting the app are for super admins (settings.manage); everyone who manages
GitHub access sees its state.
"""

from __future__ import annotations

import hmac
import secrets
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from flask import Blueprint, Response, abort, g, request, session

from sudoo import exposure, projects, triggers
from sudoo.config import settings
from sudoo.projects import access as project_access
from sudoo.repos import access_check, connecting
from sudoo.repos import github as gh
from sudoo.repos import github_app as app
from sudoo.triggers import arrivals, push_messages

from .. import validation as check
from ..security import can, log, refuse_reading_repository, refuse_repository, require, shows_technical_details
from .responses import PREFIX, created, no_content, ok

blueprint = Blueprint("github", __name__)

STATE_SECONDS = 3600  # GitHub's code is valid for one hour too


def _github[T](call: Callable[[], T]) -> T:
    """Run a call to GitHub; its refusals become problem details: 400 when what was sent is not valid (an expired
    code, an installation of another app), 409 for a conflict, 502 when GitHub failed (never 401: that would read
    as the end of the caller's own session)."""
    try:
        return call()
    except app.GitHubError as error:
        status = 400 if error.status in (400, 404, 422) else 409 if error.status == 409 else 502
        abort(status, str(error))


def panel_address() -> str:
    """The panel's address as the browser sees it (its Origin, already checked by security.py), else the public one."""
    origin = request.headers.get("Origin", "")
    if urlsplit(origin).scheme in ("http", "https") and urlsplit(origin).netloc:
        return origin.rstrip("/")
    public = exposure.address(exposure.PANEL)
    if not public:
        abort(409, "The panel has no public address yet. Try again in a minute.")
    return public.rstrip("/")


def _trigger_running() -> bool:
    """Whether the github-app update trigger serves the app's webhook now (UPDATE_TRIGGERS, applied at start)."""
    return any(t.__class__.__name__ == "GitHubAppWebhook" for t in triggers.enabled())


@blueprint.get("/github/app")
@require("github.manage")
def show_app() -> Response:
    app.sync_if_stale()  # installations made on GitHub itself (or whose redirect never came back) show up at once
    described = app.describe()
    public = exposure.address(exposure.PANEL)
    return ok(
        {
            "connected": described is not None,
            "app": described,
            "trigger_running": _trigger_running(),
            "expected_hook_url": public.rstrip("/") + app.HOOK_PATH if public else None,
            "deploy_keys": len(gh.keys()),
        },
        meta={"can_manage": can("settings.manage")},
    )


@blueprint.post("/github/app/manifest")
@require("settings.manage")
def start_connect() -> Response:
    """The manifest the browser posts to GitHub, and a one-time state that GitHub sends back."""
    if app.connected():
        abort(409, "A GitHub App is already connected. Disconnect it first.")
    data = check.body()
    organization = check.text(data, "organization", max_length=39)
    public = check.flag(data, "public")
    panel = panel_address()
    hook_base = (exposure.address(exposure.PANEL) or panel).rstrip("/")
    manifest = _github(
        lambda: app.manifest(
            panel,
            hook_base,
            urlsplit(panel).hostname or "",
            create_repositories=check.flag(data, "create_repositories"),
            repository_guard=check.flag(data, "repository_guard"),
            public=public,
        )
    )
    state = secrets.token_urlsafe(32)
    action = _github(lambda: app.new_app_url(organization or None, state))
    session["github_app"] = {
        "state": state,
        "expires": time.time() + STATE_SECONDS,
        "hook_url": manifest["hook_attributes"]["url"],
        "public": public,
    }
    log("GitHub App connection started", detail=f"organization {organization}" if organization else "personal")
    return ok({"action": action, "manifest": manifest, "state": state})


@blueprint.post("/github/app")
@require("settings.manage")
def finish_connect() -> Response:
    """Exchange the code from GitHub's redirect for the app's credentials, after checking the state."""
    data = check.body()
    code, state = check.text(data, "code", max_length=128), check.text(data, "state", max_length=128)
    started: dict[str, Any] = session.pop("github_app", None) or {}
    if (
        not state
        or not hmac.compare_digest(str(started.get("state", "")), state)
        or float(started.get("expires", 0)) < time.time()
    ):
        log("GitHub App connection refused", detail="state did not match", ok=False)
        abort(
            400, "This answer from GitHub does not belong to a connection started here, or it is too old. Start again."
        )
    described = _github(lambda: app.convert(code, bool(started.get("public"))))
    app.set_hook_url(str(started.get("hook_url", "")))
    log("GitHub App connected", detail=f"{described.get('slug')} ({described.get('owner', {}).get('login')})")
    return created(app.describe(), f"{PREFIX}/github/app")


@blueprint.delete("/github/app")
@require("settings.manage")
def disconnect() -> Response:
    described = app.disconnect()
    if described is None:
        abort(404, "No GitHub App is connected.")
    log("GitHub App disconnected", detail=described.get("slug"))
    return ok(
        {
            "settings_url": described["settings_url"],
            "installations": [
                {"account": i["account"], "settings_url": i.get("settings_url")} for i in described["installations"]
            ],
        }
    )


@blueprint.post("/github/app/installations")
@require("settings.manage")
def add_installation() -> Response:
    """{"installation_id"}: the one GitHub's redirect brought, on the account that owns the app. {"account"}: the app's
    installation on an account a super admin accepts by its name."""
    data = check.body()
    if account := check.text(data, "account", max_length=39):
        record = _github(lambda: app.accept_account(account, g.user["name"]))
    else:
        raw = data.get("installation_id")
        if isinstance(raw, bool) or not isinstance(raw, int | str):
            abort(400, "installation_id must be a number.")
        number = check.whole_number(str(raw), "installation_id", minimum=1, maximum=10**12)
        record = _github(lambda: app.add_installation(number, g.user["name"]))
    log("GitHub App installed", detail=f"{record['account']} ({record['repository_selection']} repositories)")
    return created(record, f"{PREFIX}/github/app")


@blueprint.post("/github/app/installations/sync")
@require("settings.manage")
def sync_installations() -> Response:
    found = _github(app.sync_installations)
    log("GitHub App installations read again", detail=", ".join(i["account"] for i in found))
    return ok(found)


@blueprint.delete("/github/app/installations/<int:number>")
@require("settings.manage")
def remove_installation(number: int) -> Response:
    if not app.remove_installation(number):
        abort(404, "This installation is not known to the panel.")
    log("GitHub App installation forgotten", detail=str(number))
    return no_content()


@blueprint.get("/github/repositories")
@require("instances.create")
def repositories() -> Response:
    """Every connected repository the caller may see, however it is connected, for the forms that choose one. GitHub is
    asked only for the app's lists, and never waited for longer than REPOSITORY_LIST_WAIT_SECONDS.

    Who sees what: a project's repository, whoever sees the project (never the name of another team's); one of the
    app that no project has, everybody who may create instances; any other, whoever may manage repository access.
    With REPOSITORIES_WITHOUT_PROJECT "project_managers" those of no project are only for people who manage projects."""
    words = check.text(request.args, "q", max_length=100).lower().split()
    listed, complete = app.repositories(settings.repository_list_wait_seconds) if app.connected() else ([], True)
    projects_of = {str(p["repository_id"]): p for p in projects.all_projects() if _has_repository(p)}
    channels, known = push_messages.everything(), _Known.read()
    deploy_keys = gh.keys()
    keys = {key["repo"]: key for key in deploy_keys}
    from_app = {str(r["full_name"]).lower(): r for r in listed}
    names = _names(projects_of, keys, channels, known.setups) | {rid: r["full_name"] for rid, r in from_app.items()}
    manages, public = can("github.manage"), _own_address()
    free = project_access.uses_free_repositories(g.user)

    def shown(rid: str) -> bool:
        if not all(word in rid for word in words):
            return False
        project = projects_of.get(rid)
        return _sees(project) if project is not None else free and (manages or rid in from_app)

    def entry(rid: str) -> dict[str, Any]:
        state = _push_repository(rid, names[rid], channels.get(rid), public, known)
        project, there = projects_of.get(rid), from_app.get(rid) or {}
        at = (state["last_push"] or {}).get("at") or (keys.get(rid) or {}).get("created")
        return {
            "full_name": names[rid],
            "url": f"https://github.com/{names[rid]}",
            "private": there.get("private"),
            "default_branch": there.get("default_branch"),
            "description": there.get("description", ""),
            "pushed_at": there.get("pushed_at") or (datetime.fromtimestamp(at, UTC).isoformat() if at else None),
            "account": names[rid].split("/")[0],
            "connected_by": "github-app" if there and rid not in keys else state["connected_by"],
            "status": state["status"],
            "can_connect": manages and (not project or project_access.allowed(g.user, "projects.manage", project)),
            "project": {"id": project["id"], "name": project["name"]} if project else None,
        }

    found = sorted((entry(rid) for rid in names if shown(rid)), key=lambda r: str(r["pushed_at"] or ""), reverse=True)
    # where to change which repositories the app may read (a repository missing from the list is not among them)
    installed = [
        {"account": i["account"], "settings_url": i["settings_url"]}
        for i in app.installations()
        if free and i.get("settings_url")
    ]
    meta = {"connected": app.connected(), "total": len(found), "installations": installed, "complete": complete}
    return ok(found[:200], meta=meta)


def _has_repository(project: Mapping[str, Any]) -> bool:
    return not projects.no_repository(project) and bool(project.get("repository_id"))


def _sees(project: Mapping[str, Any]) -> bool:
    """Whether the caller sees which repository `project` has (a project its client closed shows only its card)."""
    return project_access.sees_project(g.user, project) and project_access.project_shut(g.user, project) is None


@dataclass
class _Known:
    """What is remembered about every repository, read once for a whole list."""

    arrived: Mapping[str, dict[str, Any]]
    setups: Mapping[str, dict[str, Any]]
    readings: Mapping[str, dict[str, Any]]

    @classmethod
    def read(cls) -> _Known:
        return cls(arrivals.everything(), connecting.everything(), gh.readings_known())

    @classmethod
    def of(cls, rid: str) -> _Known:
        found = arrivals.get(rid), connecting.get(rid), gh.reading_of(rid)
        return cls(*({rid: doc} if doc else {} for doc in found))


def _names(
    projects_of: Mapping[str, Any], keys: Mapping[str, Any], channels: Mapping[str, Any], setups: Mapping[str, Any]
) -> dict[str, str]:
    """{repository: its name as written}: of a project, with a deploy key, with Instant updates or being connected."""

    def name(rid: str) -> str:
        found = (docs.get(rid) for docs in (projects_of, keys, channels, setups))
        return gh.best_spelling(*(doc.get("spelling") or doc.get("repository") for doc in found if doc), rid)

    return {rid: name(rid) for rid in {*projects_of, *keys, *channels, *setups}}


def name_of(rid: str, written: str = "") -> str:
    """The name of one repository as its project, its key or its connection writes it, else as `written`."""
    docs = projects.by_repository(rid), push_messages.get(rid), connecting.get(rid)
    project, channel, setup = ((doc or {}).get("repository") for doc in docs)
    return gh.best_spelling(project, gh.spelling_of(rid), channel, setup, written, rid)


# --------------------------------------------------------------------------- deploy keys and checks


@blueprint.get("/deploy-keys")
@require("github.manage")
def list_keys() -> Response:
    listed = gh.keys()
    return ok([key for key in listed if project_access.repository_reading_refusal(g.user, key["repo"]) is None])


@blueprint.post("/deploy-keys")
@require("github.manage")
def create_key() -> Response:
    reference = check.repo_reference(check.text(check.body(), "repo"))
    refuse_reading_repository(reference)
    rid, public_key = gh.create_key(reference)
    log("deploy key created", detail=rid)
    access_check.forget()
    return created(
        {"repo": rid, "public_key": public_key, "github_url": gh.add_key_url(name_of(rid))},
        f"{PREFIX}/deploy-keys/{rid}",
    )


@blueprint.delete("/deploy-keys/<owner>/<repo>")
@require("github.manage")
def delete_key(owner: str, repo: str) -> Response:
    rid = gh.repo_id(f"https://github.com/{owner}/{repo}")
    if rid is not None:
        _refuse_unless_managed(rid, "delete a deploy key")
    if rid is None or not gh.has_key(rid):
        abort(404, "There is no deploy key for this repository.")
    gh.delete_key(rid)
    connecting.stop(rid)
    log("deploy key deleted", detail=rid)
    access_check.forget()
    return no_content()


# --------------------------------------------------------------------------- Instant updates


def _hook_page(name: str) -> str:
    return f"https://github.com/{name}/settings/hooks"


def _refused(channel: dict[str, Any]) -> dict[str, Any] | None:
    """The last refusal, while no message was accepted after it."""
    found: dict[str, Any] | None = channel.get("refused")
    return found if found and found["at"] >= float(channel.get("ok_at") or 0) else None


def _manages(rid: str) -> bool:
    """Whether the caller may manage the project of repository `rid` (one no project has: whoever may manage
    repository access)."""
    project = projects.by_repository(rid)
    if project is None:
        return project_access.uses_free_repositories(g.user)
    return project_access.allowed(g.user, "projects.manage", project)


def _refuse_unless_managed(rid: str, what: str = "instant updates") -> None:
    refuse_reading_repository(rid)
    if not _manages(rid):
        log(f"refused: {what}", detail=rid, ok=False)
        abort(403, "Only people who may manage this repository's project can do this.")


def _push_state(channel: dict[str, Any] | None, arrived: dict[str, Any] | None, works: bool) -> str:
    """failing: the last message was refused; working: messages arrive; missed: a commit came that none announced;
    waiting: none came yet; ready: the first message came, no push yet; off: not set up."""
    if channel is not None and (_refused(channel) or {}).get("reason") in push_messages.FAILING:
        return "failing"
    if works:
        return "working"
    if arrived and arrived.get("missed"):
        return "missed"
    if channel is None:
        return "off"
    return "ready" if channel.get("ok_at") else "waiting"


def _setup_step(
    doc: dict[str, Any] | None, state: str, arrived: dict[str, Any] | None, channel: dict[str, Any] | None
) -> str | None:
    """What is left of a guided setup that was begun (repos/connecting.py): "github" or "key" (the panel cannot read
    the code that way yet), "messages" (its pushes do not arrive at once yet) or nothing."""
    if doc is None:
        return None
    if not doc.get("read_at"):
        return str(doc["way"])
    # the messages of an app the repository is leaving prove nothing about its own webhook
    leaving = channel is None and arrived is not None and arrived.get("via") == arrivals.APP
    told = state in ("ready", "working") and not leaving
    return "messages" if doc["way"] == connecting.KEY and not told else None


def _status(entry: dict[str, Any], reading: dict[str, Any] | None) -> tuple[str, str | None]:
    """The one word for a connection, and what is wrong with it: "connected" (the code can be read; pushes that
    arrive at once are an extra), "unfinished" (it cannot be read yet), or "attention" with a problem: unread
    (GitHub refuses the code), refused, missed or address (the panel's changed: messages go to the old one)."""
    if entry["setup"] in connecting.WAYS:
        return "unfinished", None
    if reading is not None and not reading["ok"]:
        return "attention", "unread"
    if entry["state"] == "failing":
        return "attention", "refused"
    if entry["state"] == "missed":
        return "attention", "missed"
    if entry["address_changed"] and entry["state"] != "working":
        return "attention", "address"
    return "unfinished" if entry["connected_by"] == "public" and reading is None else "connected", None


def _push_repository(
    rid: str, name: str, channel: dict[str, Any] | None, public: str, known: _Known | None = None
) -> dict[str, Any]:
    known = known or _Known.of(rid)
    arrived = known.arrived.get(rid)
    works = arrivals.working(rid, arrived)
    state = _push_state(channel, arrived, works)
    connected_by = gh.access_via(rid)
    last = (channel or {}).get("last_push") or (
        {"at": arrived["at"], "branch": arrived["branch"]} if arrived and arrived.get("at") else None
    )
    entry = {
        "repo": rid,
        "name": name,
        "set_up": channel is not None,
        "address": f"{channel['base']}{push_messages.PATH}{channel['id']}" if channel else None,
        "address_changed": bool(channel and public and channel["base"] != public),
        "state": state,
        "setup": _setup_step(known.setups.get(rid), state, arrived, channel),
        "via": arrived.get("via") if arrived and works else None,
        "last_push": last,
        "last_refused": _refused(channel) if channel else None,
        "missed": arrived.get("missed") if arrived and not works else None,
        "connected_by": connected_by,
        "app_tells": connected_by == "github-app" and _trigger_running(),
        "check_minutes": arrivals.check_minutes(rid, arrived),
        "page_url": _hook_page(name),
    }
    status, problem = _status(entry, known.readings.get(rid))
    return {**entry, "status": status, "problem": problem}


def _own_address() -> str:
    return (exposure.address(exposure.PANEL) or "").rstrip("/")


def _repository_of(owner: str, repo: str) -> str:
    rid = gh.repo_id(f"https://github.com/{owner}/{repo}")
    if rid is not None:
        _refuse_unless_managed(rid)
    if rid is None or push_messages.get(rid) is None:
        abort(404, "Instant updates are not set up for this repository.")
    return rid


def _with_secret(rid: str, secret: str) -> dict[str, Any]:
    name = name_of(rid)
    return {
        **_push_repository(rid, name, push_messages.get(rid) or {}, _own_address()),
        "secret": secret,
        "new_page_url": f"{_hook_page(name)}/new",
    }


@blueprint.get("/push-messages")
@require("github.manage")
def list_push_messages() -> Response:
    """The repositories with a deploy key, with Instant updates, being connected, or of a project; those of a project
    only for the people who may manage it."""
    channels = push_messages.everything()
    known = _Known.read()
    projects_of = {str(p["repository_id"]): p for p in projects.all_projects() if _has_repository(p)}
    deploy_keys = gh.keys()
    names = _names(projects_of, {key["repo"]: key for key in deploy_keys}, channels, known.setups)
    public = _own_address()
    return ok(
        [_push_repository(rid, names[rid], channels.get(rid), public, known) for rid in sorted(names) if _manages(rid)],
        meta={"address_may_change": public.endswith(".trycloudflare.com")},  # a tunnel without an account
    )


@blueprint.post("/push-messages")
@require("github.manage")
def set_up_push_messages() -> Response:
    reference = check.repo_reference(check.text(check.body(), "repo"))
    rid, name = gh.repo_id(reference), gh.repo_name(reference)
    assert rid is not None and name is not None  # repo_reference refused anything else
    _refuse_unless_managed(rid)
    secret = push_messages.create(rid, name_of(rid, name), panel_address_for_messages(), g.user["name"])
    if secret is None:
        abort(409, "Instant updates are set up for this repository already. Make a new secret instead.")
    log("instant updates set up", detail=rid)
    return created(_with_secret(rid, secret), f"{PREFIX}/push-messages/{rid}")


@blueprint.post("/push-messages/<owner>/<repo>/secret")
@require("github.manage")
def rotate_push_secret(owner: str, repo: str) -> Response:
    rid = _repository_of(owner, repo)
    secret = push_messages.rotate(rid, panel_address_for_messages())
    if secret is None:
        abort(404, "Instant updates are not set up for this repository.")
    log("instant updates: new secret", detail=rid)
    return ok(_with_secret(rid, secret))


@blueprint.delete("/push-messages/<owner>/<repo>")
@require("github.manage")
def remove_push_messages(owner: str, repo: str) -> Response:
    rid = _repository_of(owner, repo)
    push_messages.remove(rid)
    connecting.stop(rid)
    log("instant updates removed", detail=rid)
    return no_content()


def panel_address_for_messages() -> str:
    """The panel's public address, which the messages are sent to; the one the browser uses when it has none."""
    return _own_address() or panel_address()


def _unseen(address: str) -> bool:
    """Whether `address` is the repository of a project the caller does not see: it is answered as one that does not
    exist (access_check.stand_in). 404 for who may not name any repository of no project."""
    name = gh.repo_name(address) or ""
    if (
        projects.by_repository(name) is not None
        and project_access.uses_free_repositories(g.user)
        and project_access.repository_reading_refusal(g.user, name)
    ):
        log("refused: read a repository", detail=name[:200], ok=False)
        return True
    refuse_repository(address)
    return False


@blueprint.get("/repositories/branches")
@require("instances.view")
def branches() -> Response:
    address = check.repo_address(check.text(request.args, "url"))
    if _unseen(address):
        other, said = access_check.stand_in(address)
        names, default, error = said(list(gh.branches(other)))
    else:
        names, default, error = gh.branches(address)
    if error:
        abort(400, error)
    home = projects.by_repository(gh.repo_name(address) or "")
    if home is not None:  # as on the project's page: a restricted branch is only for whoever sees it
        names = [name for name in names if project_access.sees_branch(g.user, home, name)]
        default = default if default in names else None
    return ok({"branches": names, "default": default})


@blueprint.get("/repositories/access")
@require("instances.view")
def access() -> Response:
    branch = check.branch(check.text(request.args, "branch"), required=False)
    address = check.repo_address(check.text(request.args, "url"))
    if _unseen(address):
        other, said = access_check.stand_in(address)
        report = said(gh.access_report(other, branch))
    else:
        home = projects.by_repository(gh.repo_name(address) or "")
        named = branch
        if home is not None and not branch and project_access.access_of(home).get("branches"):
            named = gh.branches(address)[1] or ""  # the default branch is read: it may be one they do not see
        if home is not None and named and not project_access.sees_branch(g.user, home, named):
            log("refused: read a repository", detail=f"{home['id']} {named}"[:200], ok=False)
            branch = access_check.unused_branch(address, branch)  # as a branch that does not exist
        report = gh.access_report(address, branch)
    return ok(
        {"repositories": report, "all_ok": all(entry["ok"] for entry in report)},
        meta={"can_manage_keys": can("github.manage"), "github_app": app.connected()},
    )


@blueprint.get("/repositories/access-check")
@require("instances.create")
def access_before_create() -> Response:
    """{"enabled", "ok", "problems": [{"code", "message", "hint", "fix"?, "technical"?}], "checked_at"}: what would
    stop an instance of this branch from being created, in plain words, with the page that fixes it. "technical"
    only for administrators with ERRORS_TECHNICAL_DETAILS. CREATE_ACCESS_CHECK off: {"enabled": false, "ok": true}.

    The same access as creating an instance of that branch (and as GET /repositories/modules): a GitHub address only
    (never a local, private-network or file address), and for a project's repository the caller must be able to
    create in that branch. A project or a branch that the caller does not see is answered as one that does not exist, and
    is not read (access_check.check_as_missing)."""
    from sudoo import projects
    from sudoo.config import settings
    from sudoo.projects import access as project_access

    address = check.repo_address(check.text(request.args, "url"))
    branch = check.branch(check.text(request.args, "branch"))
    missing, only_branch = _unseen(address), False
    home = None if missing else projects.by_repository(gh.repo_name(address) or "")
    refused = project_access.refusal(g.user, "instances.create", home, branch if home is not None else None)
    if home is not None and refused is not None and refused[0] == 404:  # a branch they do not see
        log("refused: check the code access of a repository", ok=False, detail=f"{address} {branch}"[:200])
        missing = only_branch = True
        refused = project_access.refusal(g.user, "instances.create", home, access_check.UNUSED_BRANCH)
    if refused is not None:
        log("refused: check the code access of a repository", ok=False, detail=refused[1])
        abort(*refused)
    if not settings.create_access_check:
        return ok({"enabled": False, "ok": True, "problems": [], "checked_at": None})
    refresh = request.args.get("refresh") == "true"
    if missing:
        found = access_check.check_as_missing(address, branch, only_branch=only_branch, refresh=refresh)
    else:
        found = access_check.check(address, branch, refresh=refresh)
    technical = shows_technical_details()
    problems = [
        {key: value for key, value in each.items() if technical or key != "technical"} for each in found["problems"]
    ]
    return ok({"enabled": True, "ok": found["ok"], "problems": problems, "checked_at": found["checked_at"]})
