"""Projects: one GitHub repository each, its branches, their stages and instances (projects/).

    GET    /api/v1/projects                          every project (counts of branches by stage, of instances by
                                                     status); meta.standalone: instances outside every project
    GET    /api/v1/projects/repository-owners        where a new, empty repository can be created (GitHub App
                                                     installations with Administration: write), and what to do
                                                     elsewhere; ?refresh=1 reads the installations again
    POST   /api/v1/projects                          link an existing repository: {"repository" (address or
                                                     owner/name), "name"?, "odoo_version", "edition"}, or create a
                                                     new, empty one: {"create": {"owner", "name", "private",
                                                     "description"}, ...} (also github.manage) -> 201
    GET    /api/v1/projects/<id>?refresh=            the project with its branches (read from GitHub at most every
                                                     30 seconds; refresh=1 reads them again) and the server's
                                                     capacity
    GET    /api/v1/projects/name-check?name=&project=  whether a project could be called `name` (the panel's names are
                                                     unique, compared in any case after NFKC and with spaces
                                                     collapsed; `project`: the one being renamed) -> {"name",
                                                     "available", "message"}                  (projects.manage)
    GET    /api/v1/projects/<id>/images/<kind>       the project's icon or banner (projects/images.py)
    PUT    /api/v1/projects/<id>/images/<kind>       the picture itself, as application/octet-stream: an icon
                                                     (square PNG, JPEG or SVG, 256 KB) or a banner (PNG, JPEG or
                                                     WebP, at least 1200 x 300, 1 MB)        (projects.branding)
    DELETE /api/v1/projects/<id>/images/<kind>       back to the drawn one                    (projects.branding)
    PUT    /api/v1/projects/<id>/pin                 pin the project for yourself (a star; pinned projects come first)
    DELETE /api/v1/projects/<id>/pin                 unpin it -> 204       (anyone who sees it; PROJECT_PINS, _MAX)
    PUT    /api/v1/projects/<id>/servers             {"servers": [ids]}: the servers its instances may go on; [] = any
                                                     (projects.manage in the project; sales/placement.py)
    PUT    /api/v1/projects/<id>/submodule-projects  {"projects": [ids]}: replaces the projects whose repository this
                                                     project's code may use as a submodule; adding one needs
                                                     projects.manage here and instances.view in that project
                                                     (projects/submodule_projects.py; audit-logged)
    PUT    /api/v1/projects/<id>/tags                {"tags": [names]}: replaces the project's tags (administrators;
                                                     PROJECT_TAGS_MAX, 0: off)
    PATCH  /api/v1/projects/<id>                     {"name", "odoo_version", "edition", "options": {option: value
                                                     or null (the panel's setting)}}; a name another project has
                                                     -> 409, as when creating one
    DELETE /api/v1/projects/<id>                     {"confirm": "<id>"}; only a project without instances -> 204
                                                     PROJECT_DELETE_WITH_INSTANCES on: {"with_instances": true,
                                                     "confirm": "<project name>", production as an instance
                                                     deletion asks it, "email_code" without a second factor}
                                                     -> 202 job deleting every instance, then the project
    GET    /api/v1/projects/<id>/deletion            what deleting it removes and asks for (projects.manage)
    POST   /api/v1/projects/<id>/deletion/code       e-mail the code an account without a second factor types
    PUT    /api/v1/projects/<id>/branches/<branch>/stage
                                                     {"stage", "confirm_production", "promote_anyway"?}: the branch
                                                     and every instance of it move to that stage; into production
                                                     only when the pre-promotion checklist has no red item, or
                                                     with "promote_anyway": true (audit-logged; promotion.py)
    POST   /api/v1/projects/<id>/branches/<branch>/instances
                                                     a new instance of the branch in the branch's stage ({"name"?,
                                                     "demo"?, "install_modules"?, "modules"?, "odoo_version"?,
                                                     "starter_data"?, "another"?}); 409 when
                                                     the branch has an instance or one is being created, unless
                                                     "another": true; staging starts
                                                     from a neutralised copy of production; "odoo_version" (one of
                                                     GET /versions) becomes the branch's own version, left out: the
                                                     branch's, else the project's; a staging branch with its own
                                                     version of another series than production's starts empty
                                                     -> 202, Location: job
    POST   /api/v1/projects/<id>/branches/<branch>/rebuild
                                                     rebuild the branch's staging instance from a new copy of
                                                     production -> 202, Location: job
    GET    /api/v1/projects/<id>/builds?per_branch=  the last builds of every branch (10 each by default, at most
                                                     200), newest first (projects/builds.py)
    POST   /api/v1/projects/<id>/connect-repository   {"repository"}: a plain project gets a repository
    GET    /api/v1/projects/<id>/builds/<build_id>   one build, or any other entry of a branch's history
    GET    /api/v1/projects/<id>/branches/<branch>/history?limit=&offset=&commits=
                                                     the branch's timeline, newest first: builds, stage changes
                                                     and restores (commits=1: also the commits a branch that builds
                                                     nothing on new commits recorded); meta.total, meta.limit,
                                                     meta.offset; 404 for a branch the project never had
    GET    /api/v1/projects/<id>/branches/<branch>/options
                                                     the branch's build options: what applies ("options"), where
                                                     each comes from ("sources"), its own values ("own")
    PUT    /api/v1/projects/<id>/branches/<branch>/options
                                                     {"on_new_commit", "module_install", "modules", "test_suite",
                                                     "test_tags", "demo_data", "submodule_modules",
                                                     "submodule_paths", "python_requirements"}: a value sets it,
                                                     null follows the project
                                                     again (projects/build_options.py)
    POST   /api/v1/projects/<id>/github/check        check the link to GitHub (repos/github_check.py): the repository
                                                     can be read, the GitHub App covers it with the permissions and
                                                     events it needs, its webhook reaches the panel, submodules can
                                                     be read; {"status", "checks": [...], "checked_at"}
    GET    /api/v1/projects/<id>/access              who may see and work in the project: mode, grants, branches'
                                                     grants and locks, with names            (projects.access)
    PUT    /api/v1/projects/<id>/access              {"mode", "grants", "branches"}: replaces them (locks stay); a
                                                     grant's type is "user", "team" or "github_team" ("org/slug")
    PUT    /api/v1/projects/<id>/access/github-read-role  {"role": "viewer" | "tester"}: what GitHub's read permission
                                                          gives in this project (made earlier: tester)
    PUT    /api/v1/projects/<id>/access/matrix       {"matrix": {"<level>": {"<stage>": [rights]}}} or null (the
                                                     defaults): what each project role may do in each stage
    GET    /api/v1/projects/<id>/access/people       who can do what: each account, its role, where it comes from,
                                                     its rights per stage and its temporary access
    GET    /api/v1/projects/<id>/access/model        what switching to project roles would change (a project made
                                                     before them keeps the earlier model until switched)
    POST   /api/v1/projects/<id>/access/model        {"model": "project_roles"}: switch, keeping each person's role
                                                     with individual grants where needed
    GET    /api/v1/projects/<id>/role-requests       temporary access: all of the project's for its admins, else
                                                     one's own
    POST   /api/v1/projects/<id>/role-requests       ask: {"stage", "level", "hours", "reason"} -> 201
    POST   /api/v1/projects/<id>/role-requests/<rid>/approve   {"note"?} (projects.access)
    POST   /api/v1/projects/<id>/role-requests/<rid>/refuse    {"note"?} (projects.access)
    DELETE /api/v1/projects/<id>/role-requests/<rid>          withdraw one's own, or end it early -> 204
    PUT    /api/v1/projects/<id>/branches/<branch>/lock
                                                     lock the branch, or change who its lock allows: {"reason"?,
                                                     "allow": [{"type": "team"|"user", "id"}]}
    DELETE /api/v1/projects/<id>/branches/<branch>/lock
                                                     unlock it -> 204

Seeing projects needs instances.view; creating, linking, changing and deleting them, changing a branch's stage or
build options, and checking the link to GitHub need projects.manage; a new instance needs instances.create, a rebuild
instances.restore (it replaces data); access and locks need projects.access. Every check goes through projects/access.py: role ∩ the
caller's level in the project and branch (teams, grants, restricted projects and branches), and locked branches;
projects and branches hidden from the caller answer 404 and are left out of lists. Production asks for more: making a
branch production, or moving it out of production, needs "confirm_production": true; a project has at most
PROJECT_PRODUCTION_BRANCHES production branches, and the server at most MAX_PRODUCTION_INSTANCES production
instances (409 beyond).
"""

from __future__ import annotations

import contextlib
import json
import time
from collections.abc import Mapping
from typing import Any

from flask import Blueprint, Response, abort, g, request, session
from werkzeug.exceptions import HTTPException

from sudoo import accounts, addons, auth, frameworks, projects, teams
from sudoo.auth import codes, github_access
from sudoo.config import settings
from sudoo.core import events, jobs
from sudoo.instances import backups, capacity, monitor, odoo, stages, store
from sudoo.limits import quotas
from sudoo.mail import MailError
from sudoo.premium import servers as premium_servers
from sudoo.projects import (
    access,
    adopt,
    branch_create,
    branches,
    branding,
    build_options,
    builds,
    clients,
    commit_status,
    deletion,
    elevation,
    health,
    images,
    listing,
    notices,
    people,
    project_roles,
    repository_app,
    staging,
    submodule_projects,
)
from sudoo.projects import (
    connect as repository_connect,
)
from sudoo.repos import access_check, github, github_app
from sudoo.sales import placement

from .. import credential_gate, grant_gate, signin
from .. import validation as check
from ..security import (
    client_ip,
    log,
    refuse_support,
    refuse_unless,
    refuse_without_feature,
    refuse_without_premium,
    unseen_repository,
)
from . import instances as instances_api
from . import masking as masking_api
from . import project_apps, project_build_history, project_health
from .project_build_history import build_event as build_event
from .project_build_history import checks_summary
from .resources import job_resource
from .responses import PREFIX, created, iso, no_content, ok, problem

blueprint = Blueprint("projects", __name__)

NAME_MAX = 60
STATUS_ORDER = ("creating", "busy", "starting", "online", "paused", "switched_off", "stopped", "unknown")
OPTION_CHOICES = {
    "staging_on_push": ("rebuild", "keep_data"),
    "branch_deleted": ("keep", "archive", "delete"),
    "new_branch_version": ("modules", "project"),  # projects/module_versions.py
    "development_on_new_commit": build_options.ON_NEW_COMMIT,
    "module_install": build_options.MODULE_INSTALL,
    "test_suite": build_options.TEST_SUITE,
    "submodule_modules": build_options.SUBMODULE_MODULES,
    "update_mode": build_options.UPDATE_MODE,  # instances/seamless.py
    "upgrade_mode": build_options.UPGRADE_MODE,  # instances/seamless_upgrade.py
    "long_upgrade_action": build_options.LONG_UPGRADE_ACTION,
    "when_full": build_options.WHEN_FULL,  # instances/deploy_queue.py
    "odoo_auto_update": ("server", "on", "off"),  # instances/odoo_updates.py
    "branch_create_start_instance": ("true", "development_only", "false"),
}
OPTION_FLAGS = (
    "auto_development", "development_demo_data", "upgrade_test_on_push", "staging_tests", "commit_statuses",
    "pr_previews", "pr_previews_forks", "email_pusher", "mask_personal_data", "python_requirements",
)  # fmt: skip
OPTION_TEXTS = ("modules", "test_tags", "submodule_paths")  # checked by projects/build_options.clean
OPTION_NUMBERS = {
    "max_auto_development": 100, "development_lifetime_days": 3650, "staging_lifetime_days": 3650,
    "pr_preview_limit": 50, "restore_test_every_days": 365,
}  # fmt: skip


def _refuse_unless(permission: str, project: Mapping[str, Any] | None, what: str, branch: str | None = None) -> None:
    """403 unless the caller has `permission` in `project` (and `branch`; projects/access.py), audit-logged; 404 when
    the project or branch is hidden from them."""
    found = access.refusal(g.user, permission, project, branch)
    if found is None:
        return
    if permission not in access.reach_permissions(g.user):
        refuse_unless(permission, what)  # the role lacks it and no project gives it: the usual refusal
    log(f"refused: {what}", ok=False, detail=found[1])
    abort(*found)


def _project(project_id: str, permission: str = "instances.view") -> dict[str, Any]:
    if not projects.ID_RE.match(project_id or ""):
        abort(404, "This project does not exist.")
    adopt.adopt_once()
    found = projects.get(project_id)
    if found is None:
        abort(404, "This project does not exist.")
    if not access.sees_project(g.user, found):
        log(f"refused: {permission} in project {project_id}", ok=False, detail="not visible")
        abort(404, "This project does not exist.")
    if permission != "instances.view":
        _refuse_unless(permission, found, f"{permission} in project {project_id}")
    return found


def _branch(value: str) -> str:
    if not github.valid_branch(value):
        abort(404, "There is no such branch.")
    return value


# ---------------------------------------------------------------- resources


def _status(names: list[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    from sudoo.premium import servers

    for name in names:
        remote = servers.remote_resource(name)  # an instance of another server: what its agent reported
        state = "creating" if jobs.creating(name) else str(remote["status"]) if remote else monitor.status(name)
        state = state if state in STATUS_ORDER else "unknown"
        counts[state] = counts.get(state, 0) + 1
    return dict(sorted(counts.items(), key=lambda item: STATUS_ORDER.index(item[0])))


def _attention(names: list[str]) -> list[str]:
    """Instances of the project that need someone: a failed update, changes made by hand, a deleted branch."""
    from sudoo.core.state import STATE

    found = []
    for name in names:
        state = STATE.get(name)
        if state.get("update_failed") or state.get("drift") or state.get("branch_missing"):
            found.append(name)
    return found


def _hidden_branches(project: Mapping[str, Any], branches_known: set[str], user: Mapping[str, Any] | None) -> set[str]:
    """The branches of `branches_known` hidden from `user` (none when no user is given: the shared resource)."""
    if user is None or access.sees_everything(user):
        return set()
    return {branch for branch in branches_known if not access.sees_branch(user, project, branch)}


def _last_deploy(newest: Mapping[str, Mapping[str, Any]], hidden: set[str]) -> dict[str, Any] | None:
    """The newest build of the branches the caller sees ({branch: newest build}), as the project lists show it."""
    shown = [entry for branch, entry in newest.items() if branch not in hidden]
    if not shown:
        return None
    entry = max(shown, key=lambda e: float(e.get("finished_at") or e.get("started_at") or e.get("at") or 0))
    commit = entry.get("commit") or None
    return {
        "branch": entry["branch"],
        "status": entry.get("status"),
        "at": iso(entry.get("finished_at") or entry.get("started_at") or entry.get("at")),
        "by": entry.get("by") or None,
        "commit": {key: commit.get(key) or "" for key in ("sha", "subject", "author")} if commit else None,
    }


def project_resource(
    project: Mapping[str, Any],
    user: Mapping[str, Any] | None = None,
    index: Mapping[str, list[str]] | None = None,
    latest: Mapping[str, Mapping[str, Mapping[str, Any]]] | None = None,
    pins: set[str] | None = None,
    staff: list[tuple[str, dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """A project as lists show it: no branches from GitHub (those are on its own page), only the branches it knows
    (seen on GitHub, recorded, or followed by an instance) counted by stage, and its last deploy (the newest build of
    a branch the caller sees). With `user`: what that user may see (branches hidden from them, and their instances,
    are left out), and whether they pinned it. `index`: projects.index(), `latest`: builds.latest_builds(), `pins`:
    the user's pins and `staff`: listing.staff_accounts(), each read once for a list."""
    grouped = projects.by_branch(project["id"], index)
    known = set(project.get("seen") or []) | set(project.get("branches") or {}) | {b for b in grouped if b}
    hidden = _hidden_branches(project, known | set(grouped), user)
    known -= hidden
    names = sorted(name for branch, members in grouped.items() if branch not in hidden for name in members)
    by_stage = dict.fromkeys(stages.STAGES, 0)
    for branch in known:
        by_stage[projects.branch_stage(project, branch, grouped.get(branch, []))] += 1
    repository = str(project["repository"])
    found_access = access.access_of(project)
    return {
        "id": project["id"],
        "name": project["name"],
        "kind": project.get("kind") or "repository",  # "plain": no repository of its own
        "repository": (
            None if projects.is_plain(project) else {"full_name": repository, "url": f"https://github.com/{repository}"}
        ),
        "framework": projects.framework_of(project),
        "framework_name": frameworks.title_among(projects.framework_of(project), names),
        "capabilities": frameworks.capabilities(projects.framework_of(project)),
        "odoo": (
            {"version": project["odoo_version"], "edition": project["edition"]}
            if projects.framework_of(project) == frameworks.DEFAULT
            else None
        ),
        # of a project whose repository is one app: that app, and the version and other apps new instances get
        **({"code": code} if (code := repository_app.describe(project)) else {}),
        "origin": project.get("origin", "linked"),
        "created_at": iso(project.get("created_at")),
        "created_by": project.get("created_by") or None,
        "branches": {"total": len(known), **by_stage},
        "instances": {"total": len(names), "by_status": _status(names), "names": names},
        "attention": _attention(names),
        "images": images.addresses(project["id"]),  # uploaded icon and banner, or None: the web app draws them
        "image_details": images.details(project["id"]),  # their size in pixels and bytes, for the picture window
        # the caller's own star (PROJECT_PINS), the project's tags (PROJECT_TAGS_MAX) and who has access to it
        # (PROJECT_CARD_PEOPLE; None: not shown)
        "pinned": project["id"] in (pins if pins is not None else _pins(user)),
        "tags": listing.tags_of(project),
        "pinned_servers": list(project.get("pinned_servers") or []),
        # other projects whose repository this project's code may use as a submodule (projects/submodule_projects.py)
        "submodule_projects": submodule_projects.listing(
            project, (lambda other: access.sees_project(user, other)) if user is not None else None
        ),
        "people": _people(project, user, staff),
        # the last recorded health score and its colour (projects/health.py; None: off or not recorded yet)
        "health": health.summary(
            str(project["id"]),
            # people something may be hidden from: the worst production instance they see
            None if user is None or access.sees_everything(user) else health.shown_to(user, project),
        ),
        # whether this person may change the pictures here (projects/branding.py)
        "can_change_pictures": branding.allowed(user, project) if user is not None else False,
        # a Workspace's project of the store: its customer company and Product instead of a repository of its own
        "workspace": (
            {
                "customer": project.get("customer_name") or None,
                "product": (project.get("code_source") or {}).get("product") or None,
            }
            if projects.is_workspace(project)
            else None
        ),
        "last_deploy": _last_deploy(
            (latest if latest is not None else builds.latest_builds(project["id"])).get(project["id"]) or {}, hidden
        ),
        "production_branches": [b for b in projects.production_branches(project, grouped) if b not in hidden],
        "options": projects.options(project),
        "default_server": project.get("default_server") or "main",  # where its new instances go (premium/servers.py)
        "own_options": {k: v for k, v in (project.get("options") or {}).items() if v is not None},
        # automatic Odoo updates (instances/odoo_updates.py): the server's mode, which decides unless per_project;
        # None: its instances run something else
        "odoo_updates": odoo_update_summary(project),
        "access": {
            "mode": access.mode(project),
            "grants": len(found_access.get("grants") or ()),
            "restricted_branches": sorted(
                b for b, v in (found_access.get("branches") or {}).items() if v.get("restricted") and b not in hidden
            ),
            "locked_branches": sorted(b for b in found_access.get("locks") or {} if b not in hidden),
        },
        # the client's switch of the project as a whole (projects/clients.py), or None: no client
        "client_access": clients.describe(project, None, user),
        "links": {"self": f"{PREFIX}/projects/{project['id']}"},
    }


def refuse_another_framework(project: Mapping[str, Any]) -> None:
    """For what only projects of the default framework have."""
    if projects.framework_of(project) != frameworks.DEFAULT:
        abort(409, "This project's instances do not run Odoo.")


def odoo_update_summary(project: Mapping[str, Any]) -> dict[str, Any] | None:
    """The project's automatic Odoo updates: its choice, the server's mode, and what applies in each stage. None for a
    project whose instances run something else."""
    from sudoo.instances import odoo_updates

    if projects.framework_of(project) != frameworks.DEFAULT:
        return None
    return {
        "choice": odoo_updates.project_choice(project),
        "server_mode": str(settings.odoo_auto_update),
        "production_follows_server": bool(settings.odoo_auto_update_production),
        "applies": {stage: odoo_updates.decision(stage, project)["automatic"] for stage in stages.STAGES},
    }


def _pins(user: Mapping[str, Any] | None) -> set[str]:
    return listing.pinned(access.person(user)) if user is not None else set()


def _people(
    project: Mapping[str, Any], user: Mapping[str, Any] | None, staff: list[tuple[str, dict[str, Any]]] | None
) -> Any:
    """Who has access, for the card; never to a client account (they see the client portal) or without a user."""
    if user is None or access.is_client(user):
        return None
    return listing.people_of(project, staff)


def _capacity() -> dict[str, Any] | None:
    """The server's capacity estimate (instances/capacity.py), for the warning about many branches running."""
    found = capacity.current()
    if found is None:
        return None
    return {key: found.get(key) for key in ("comfortable", "running", "headroom", "warning", "message", "overloaded")}


def full_resource(
    project: Mapping[str, Any], refresh: bool = False, user: Mapping[str, Any] | None = None
) -> tuple[dict[str, Any], dict[str, Any]]:
    """The project's own page: its branches with their lock and, for `user`, what they may do in each."""
    listed, facts = branches.listing(project, refresh)
    if user is not None:
        listed = [b for b in listed if access.sees_branch(user, project, b["name"])]
    newest = builds.latest_builds(project["id"]).get(project["id"]) or {}
    for branch in listed:
        # the code checks of the branch's newest build (checks/), for the branch list's badge
        branch["checks"] = checks_summary((newest.get(branch["name"]) or {}).get("checks"))
        branch["lock"] = access.describe_lock(access.lock_of(project, branch["name"]))
        branch["restricted"] = bool(access.branch_access(project, branch["name"]).get("restricted"))
        branch["client_access"] = clients.describe(project, branch["name"], user)
        if user is not None:
            branch["permissions"] = sorted(
                access.permissions(user, project, branch["name"]) & access.PROJECT_PERMISSIONS
            )
    loose = branches.plain_instances(project)
    if user is not None:
        loose = [name for name in loose if access.sees_instance(user, name)]
    resource = project_resource(project, user) | {"branches_list": listed, "plain_instances": loose}
    meta = {
        "default_branch": facts["default"],
        "branches_error": facts["error"],
        "branches_read_at": iso(facts["read_at"]),
        "capacity": _capacity(),
        "production_limit": projects.production_limit() or None,
        "server_production_limit": stages.production_limit() or None,
        "commit_statuses": {"available": commit_status.available(project)},
    }
    if user is not None:
        meta["permissions"] = sorted(access.permissions(user, project) & access.PROJECT_PERMISSIONS)
    return resource, meta


# ---------------------------------------------------------------- reading


@blueprint.get("/projects")
def list_projects() -> Response:
    adopt.adopt_once()
    shown = access.visible(g.user, projects.all_projects())
    standalone = [name for name in sorted(set(store.names()) | set(jobs.being_created())) if not _project_id_of(name)]
    index = projects.index()  # once for the whole list, not once per project
    latest = builds.latest_builds()  # the same for the last deploys
    pins = _pins(g.user)
    staff = listing.staff_accounts() if settings.project_card_people > 0 else []
    return ok(
        [
            _shut_card(p, g.user, r) or r
            for p, r in ((p, project_resource(p, g.user, index, latest, pins, staff)) for p in shown)
        ],
        meta={"standalone": standalone, "total": len(shown), "sandbox_offer": _sandbox_offer()},
    )


def _shut_card(project: Mapping[str, Any], user: Mapping[str, Any], resource: dict[str, Any]) -> dict[str, Any] | None:
    """The list's card of a project that is shut to `user` (access.project_shut): `resource` (already without the
    branches and instances `user` may not see) with its repository, last deploy, attention list and people taken
    out, and "shut": the ribbon's state, who and when, the client's reason, and that "Ask for access" works."""
    if not access.project_shut(user, project):
        return None
    locked = clients.client_lock(project)
    closure = clients.closure(project) or {}
    return {
        **resource,
        "repository": None,
        "last_deploy": None,
        "attention": [],
        "workspace": None,
        "people": [],
        "health": None,
        "shut": {
            "state": "locked" if locked else "closed",
            "by": (locked or {}).get("by") or closure.get("by"),
            "at": (locked or {}).get("at") or closure.get("at"),
            "reason": (locked or {}).get("reason") or closure.get("reason") or "",
            "ask_for_access": True,
        },
    }


def _sandbox_offer() -> list[str]:
    """The loose instances the one-time Sandbox choice would gather, for someone who may manage projects (else [])."""
    return adopt.sandbox_offer() if access.refusal(g.user, "projects.manage", None) is None else []


def _project_id_of(name: str) -> str | None:
    if store.exists(name):
        return projects.project_of(name)
    job = jobs.creating(name)
    return str(job.details.get("project") or "") or None if job else None


@blueprint.get("/projects/<project_id>")
def project(project_id: str) -> Response:
    found = _project(project_id)
    resource, meta = full_resource(found, refresh=request.args.get("refresh") in ("1", "true"), user=g.user)
    return ok(resource, meta=meta)


# ---------------------------------------------------------------- creating and changing


def _version_and_edition(data: Mapping[str, Any], current: Mapping[str, Any] | None = None) -> tuple[str, str]:
    version = check.text(data, "odoo_version", max_length=10) or (current or {}).get("odoo_version", "")
    edition = check.text(data, "edition", max_length=20) or (current or {}).get("edition", "community")
    version = check.one_of(version, odoo.versions(), "Choose an Odoo version from the list.")
    edition = check.one_of(edition, ("community", "enterprise"), "Choose Community or Enterprise.")
    if edition == "enterprise" and not addons.available(version):
        abort(400, f"Odoo {version} Enterprise is not available on this server.")
    return version, edition


def _name(data: Mapping[str, Any], required: bool = False) -> str:
    name = projects.clean_name(check.text(data, "name", max_length=NAME_MAX))
    if required and not name:
        abort(400, "Give the project a name.")
    return name


NAME_TAKEN = {
    "en": "Another project is already called “{name}”. Choose another name.",
    "ar": "يوجد مشروع آخر باسم «{name}». اختر اسمًا آخر.",
}
"""What a name another project has is answered with, in the language of the person asking (lib/naming.ts says the
same while they type)."""


def _name_taken(name: str) -> str:
    language = accounts.language(accounts.get(g.user["name"]) or {}) if g.get("user") else settings.default_language
    return NAME_TAKEN.get(language, NAME_TAKEN["en"]).format(name=name)


@blueprint.get("/projects/<project_id>/images/<kind>")
def project_image(project_id: str, kind: str) -> Response:
    _project(project_id)
    found = images.get(project_id, kind)
    if found is None:
        abort(404, "The project has no such picture.")
    data, media_type, _ = found
    response = Response(data, mimetype=media_type)
    response.headers["Cache-Control"] = "private, max-age=86400"
    return response  # security.py adds nosniff, and for SVG a policy that runs and loads nothing


def _branding(project_id: str, action: str) -> dict[str, Any]:
    """The project, when the caller may change its pictures (projects/branding.py); a refusal is audit-logged."""
    found = _project(project_id)
    if access.is_client(g.user):  # a client account, or a token owned by one: the portal routes (web/v1/clients.py)
        log(f"refused: {branding.PERMISSION} in project {project_id}", ok=False, detail=f"{action} (client account)")
        abort(403, "Client accounts change a project's pictures in the client portal.")
    if not branding.allowed(g.user, found):
        log(f"refused: {branding.PERMISSION} in project {project_id}", ok=False, detail=action)
        abort(403, branding.refusal(g.user, found))
    return found


@blueprint.put("/projects/<project_id>/images/<kind>")
def upload_project_image(project_id: str, kind: str) -> Response:
    found = _branding(project_id, f"change the {kind}")
    if kind not in images.KINDS:
        abort(404, "Choose the icon or the banner.")
    if request.mimetype != "application/octet-stream":
        abort(415, "Send the picture itself, as application/octet-stream.")
    try:
        saved = images.save(project_id, kind, request.get_data(cache=False), g.user["name"])
    except ValueError as error:
        abort(400, str(error))
    log(
        f"project {kind} changed",
        detail=f"{project_id}: {saved['media_type']}, {saved['digest']}, by {branding.via(g.user, found)}",
    )
    events.publish("project", project_id)
    return ok(images.addresses(project_id))


@blueprint.delete("/projects/<project_id>/images/<kind>")
def remove_project_image(project_id: str, kind: str) -> Response:
    found = _branding(project_id, f"remove the {kind}")
    if kind not in images.KINDS:
        abort(404, "Choose the icon or the banner.")
    images.remove(project_id, kind)
    log(f"project {kind} removed", detail=f"{project_id}, by {branding.via(g.user, found)}")
    events.publish("project", project_id)
    return no_content()


def _pin(project_id: str, on: bool) -> list[str]:
    _project(project_id)
    who = access.person(g.user)
    if who is None or access.is_client(g.user):
        abort(403, "Only panel accounts pin projects.")
    try:
        return listing.set_pin(who, project_id, on, (p["id"] for p in projects.all_projects()))
    except listing.ListingError as error:
        abort(error.status, str(error))


@blueprint.put("/projects/<project_id>/pin")
def pin_project(project_id: str) -> Response:
    return ok({"pinned": _pin(project_id, True)})


@blueprint.delete("/projects/<project_id>/pin")
def unpin_project(project_id: str) -> Response:
    _pin(project_id, False)
    return no_content()


@blueprint.put("/projects/<project_id>/tags")
def change_tags(project_id: str) -> Response:
    found = _project(project_id)
    if not listing.may_tag(g.user):
        log(f"refused: tags of project {project_id}", ok=False, detail="administrators only")
        abort(403, "Only administrators tag projects.")
    data = check.body()
    try:
        tags = listing.clean_tags(data.get("tags"))
    except listing.ListingError as error:
        abort(error.status, str(error))
    projects.change(project_id, lambda project: {**project, listing.TAGS_FIELD: tags})
    log("project tags changed", detail=f"{project_id}: {', '.join(tags) or '(none)'}"[:300])
    events.publish("project", project_id)
    return ok(project_resource(projects.get(project_id) or found, g.user))


@blueprint.put("/projects/<project_id>/servers")
def pin_project_servers(project_id: str) -> Response:
    """The servers this project's instances may go on: {"servers": [ids]}; [] = any server (sales/placement.py; with
    a Product pin too, only a server in both is offered). Needs projects.manage in the project."""
    found = _project(project_id)
    _refuse_unless("projects.manage", found, f"servers of project {project_id}")
    data = check.body()
    try:
        servers = placement.clean_pin(data.get("servers"), [item["id"] for item in premium_servers.choices()])
    except placement.PlacementError as error:
        abort(error.status, str(error))
    projects.change(project_id, lambda project: {**project, "pinned_servers": servers})
    log("project servers changed", detail=f"{project_id}: {', '.join(servers) or '(any)'}"[:300])
    events.publish("project", project_id)
    return ok(project_resource(projects.get(project_id) or found, g.user))


@blueprint.put("/projects/<project_id>/submodule-projects")
def change_submodule_projects(project_id: str) -> Response:
    """Projects allowed as submodules: {"projects": [ids]} replaces the list. Needs projects.manage in this project;
    each project added also needs instances.view in that project (whoever adds it must already have access to its
    code, since the panel will download that code for everyone who works here). Removing one needs only the first."""
    found = _project(project_id)
    _refuse_unless("projects.manage", found, f"projects allowed as submodules of {project_id}")
    data = check.body()
    try:
        wanted = submodule_projects.clean(data.get("projects"), project_id)
    except ValueError as error:
        abort(400, str(error))
    before = submodule_projects.allowed_ids(found)
    for other_id in (i for i in wanted if i not in before):
        other = projects.get(other_id)
        if other is None or not access.sees_project(g.user, other):
            log(f"refused: allow {other_id} as a submodule of {project_id}", ok=False, detail="not visible")
            abort(404, f"There is no project {other_id!r} you have access to.")
        if not access.allowed(g.user, "instances.view", other):
            log(f"refused: allow {other_id} as a submodule of {project_id}", ok=False, detail="no access to it")
            abort(
                403,
                f"You need access to the whole project {other.get('name') or other_id} to allow it as a submodule "
                "here: the panel would download its code for everyone who works in this project.",
            )
    added, removed = submodule_projects.change(project_id, wanted)
    if added or removed:
        changes = [f"+{i}" for i in added] + [f"-{i}" for i in removed]
        log("project submodule projects changed", detail=f"{project_id}: {', '.join(changes)}"[:300])
        events.publish("project", project_id)
    return ok(project_resource(projects.get(project_id) or found, g.user))


@blueprint.post("/projects/sandbox")
def gather_in_sandbox() -> Response:
    """The one-time choice after the upgrade: gather the loose instances the upgrade gave a project each into one
    "Sandbox" project (projects/adopt.py). Only PROJECT in each .env changes: nothing restarts or is deleted."""
    _refuse_unless("projects.manage", None, "gather loose instances in the Sandbox project")
    adopt.adopt_once()
    if check.body().get("keep") is True:  # keep each in its own project: the offer is not made again
        adopt.keep_apart(g.user["name"])
        log("loose instances kept in their own projects")
        return ok({"project": None, "moved": [], "removed": []})
    result = adopt.gather_in_sandbox(g.user["name"])
    log("loose instances gathered in the Sandbox project", detail=f"{len(result['moved'])} moved")
    for project_id in (*result["removed"], result["project"]):
        if project_id:
            events.publish("project", project_id)
    return ok(result)


@blueprint.get("/projects/name-check")
def name_check() -> Response:
    """Whether a project could be called `name` now (the form asks while someone types; creating or renaming checks
    again, under the projects' lock). Only whether it is free: never which project has it."""
    _refuse_unless("projects.manage", None, request.path)
    name = projects.clean_name(check.visible(request.args.get("name", "")[:NAME_MAX], "name"))
    if not name:
        abort(400, "Give the name to check.")
    except_id = request.args.get("project") or None
    current = projects.get(except_id) if except_id else None
    unchanged = current is not None and projects.normal_name(str(current.get("name") or "")) == projects.normal_name(
        name
    )
    available = unchanged or projects.name_owner(name, except_id) is None
    return ok({"name": name, "available": available, "message": None if available else _name_taken(name)})


@blueprint.get("/projects/repository-owners")
def repository_owners() -> Response:
    """Where a new, empty repository can be created (organisations with the GitHub App and its Administration:
    write permission), and for the others what to do; ?refresh=1 reads the installations from GitHub again."""
    _refuse_unless("projects.manage", None, request.path)
    if not github_app.connected():
        return ok([], meta={"connected": False, "creation": github_app.repository_creation("")})
    try:
        if request.args.get("refresh") in ("1", "true"):
            github_app.sync_installations()
        else:
            github_app.sync_if_stale()
    except github_app.GitHubError as error:
        abort(502, str(error))
    return ok(github_app.repository_owners(), meta={"connected": True})


def _create_repository(data: Mapping[str, Any]) -> tuple[str, list[str]]:
    """Create the new, empty repository a project asks for ({"owner", "name", "private", "description"});
    returns ("Owner/Name", its branches: none)."""
    refuse_unless("github.manage", "create a repository on GitHub")
    owner = check.text(data, "owner", max_length=39)
    name = check.text(data, "name", max_length=100)
    if not owner or not name:
        abort(400, "Choose the organisation and the name of the new repository.")
    if projects.by_repository(f"{owner}/{name}") is not None:
        abort(409, f"{owner}/{name} has a project already.")
    try:
        made = github_app.create_repository(
            owner, name, check.flag(data, "private", True), check.text(data, "description", max_length=350)
        )
    except github_app.GitHubError as error:
        log("repository creation refused", ok=False, detail=f"{owner}/{name}: {error}")
        abort(error.status if error.status in (400, 409) else 502, str(error))
    log("repository created on GitHub", detail=made["full_name"])
    return str(made["full_name"]), []


@blueprint.post("/projects")
def create_project() -> Response:
    _refuse_unless("projects.manage", None, "create a project")
    data = check.body()
    framework_id = check.text(data, "framework", default=frameworks.DEFAULT, max_length=40)
    if framework_id != frameworks.DEFAULT:
        adopt.adopt_once()
        return project_apps.create_project(framework_id, data)
    instances_api.refuse_not_offered("create a project")
    version, edition = _version_and_edition(data)
    adopt.adopt_once()
    if data.get("kind") == projects.PLAIN:  # a project with a name and an Odoo version, no repository
        try:
            project = projects.create_plain(
                name=_name(data, required=True), odoo_version=version, edition=edition, user=g.user["name"]
            )
        except projects.NameTaken as refusal:
            abort(409, _name_taken(refusal.name))
        except projects.ProjectError as refusal:
            abort(refusal.status, str(refusal))
        log("project created", detail=f"{project['id']}: plain")
        events.publish("project", project["id"])
        return created(project_resource(project) | {"default_branch": None}, f"{PREFIX}/projects/{project['id']}")
    if isinstance(data.get("create"), dict):
        made, seen = _create_repository(data["create"])
        return _new_project(data, made, version, edition, "created", seen, None)
    repository = _repository_in(data)
    if projects.by_repository(repository) is not None:
        abort(409, f"{repository} has a project already.")
    found, default, error = github.heads(f"https://github.com/{repository}")
    if error:
        abort(400, error)
    return _new_project(data, repository, version, edition, "linked", sorted(found), default)


MOVE_BRANCHES_MAX = 20


@blueprint.post("/projects/from-odoosh")
def create_from_odoosh() -> Response:
    """The "From Odoo.sh" way to start a project: link the project's repository, say which branches it has and what
    stage each is in (at most one production), and the panel plans the move for them, before any instance exists.
    {"repository", "odoo_version", "edition", "name"?, "branches": [{"name", "stage"}]} -> 201: {project, move}.
    The branch list is checked against the repository's own branches. Making the instances and importing the files
    are the usual steps of the move afterwards (projects/odoosh_move.py)."""
    from sudoo.projects import odoosh_move as move

    _refuse_unless("projects.manage", None, "create a project from Odoo.sh")
    instances_api.refuse_not_offered("create a project from Odoo.sh")
    data = check.body()
    version, edition = _version_and_edition(data)
    adopt.adopt_once()
    repository = _repository_in(data)
    raw = data.get("branches")
    if not isinstance(raw, list) or not raw or len(raw) > MOVE_BRANCHES_MAX:
        abort(400, f"Send the branches to move: a list of 1 to {MOVE_BRANCHES_MAX}, each with a name and a stage.")
    wanted: dict[str, str] = {}
    for item in raw:
        if not isinstance(item, dict):
            abort(400, 'Each branch is an object: {"name": "main", "stage": "production"}.')
        name = check.text(item, "name", max_length=255)
        if not github.valid_branch(name):
            abort(400, f"{name} is not a valid branch name.")
        stage = check.one_of(
            check.text(item, "stage", max_length=20, default="development"),
            stages.STAGES,
            "The stage is development, staging or production.",
        )
        if name in wanted:
            abort(400, f"{name} is listed twice.")
        wanted[name] = stage
    limit = projects.production_limit()
    production = [name for name, stage in wanted.items() if stage == stages.PRODUCTION]
    if len(production) > (limit or 1):
        abort(400, f"At most {limit or 1} branch can be production in one project.")
    if projects.by_repository(repository) is not None:
        abort(409, f"{repository} has a project already.")
    found, default, error = github.heads(f"https://github.com/{repository}")
    if error:
        abort(400, error)
    absent = sorted(set(wanted) - set(found))
    if absent:
        abort(400, f"The repository has no branch called {absent[0]}.")
    if production:  # the same rights as making a branch production anywhere else (the limits are asked below)
        for permission in ("instances.restore", "projects.manage"):
            refused = access.refusal(g.user, permission, None, None, stage="production")
            if refused:
                log("refused: production branch in a project made from Odoo.sh", ok=False, detail=refused[1])
                abort(*refused)
    try:
        project = projects.create(
            repository=repository,
            odoo_version=version,
            edition=edition,
            origin=move.ORIGIN,
            user=g.user["name"],
            name=_name(data),
        )
    except projects.NameTaken as refusal:
        abort(409, _name_taken(refusal.name))
    except projects.ProjectError as refusal:
        abort(refusal.status, str(refusal))
    for name in production:  # the project's limit and the plan's, as for any branch made production
        limited = projects.production_refusal(project, name)
        if limited:
            projects.remove(project["id"])
            log("refused: production branch in a project made from Odoo.sh (limits)", ok=False, detail=limited)
            abort(409, limited)
    projects.change(project["id"], lambda p: {**p, "seen": sorted(found)})
    for name, stage in wanted.items():
        projects.record_branch(
            project["id"], name, stage=stage, changed_at=round(time.time()), changed_by=g.user["name"]
        )
    try:
        doc = move.start(project["id"], g.user["name"])
    except move.MoveError as refusal:
        abort(refusal.status, refusal.message)
    log("project created", detail=f"{project['id']}: odoosh {repository}")
    events.publish("project", project["id"])
    project = projects.get(project["id"]) or project
    return created(
        {
            "project": project_resource(project) | {"default_branch": default},
            "move": {"id": doc["id"], "state": doc["state"]},
        },
        f"{PREFIX}/projects/{project['id']}/odoosh-move/{doc['id']}",
    )


def _repository_in(data: Mapping[str, Any]) -> str:
    """The repository ("Owner/Repo") a person gave, spelled as its deploy key has it when they wrote it in lower case."""
    reference = check.text(data, "repository", max_length=200)
    repository = github.repo_name(reference) if reference else None
    if not repository:
        abort(400, "Give the repository's address, for example https://github.com/company/repository.")
    return github.best_spelling(repository, github.spelling_of(repository.lower()))


def _new_project(
    data: Mapping[str, Any],
    repository: str,
    version: str,
    edition: str,
    origin: str,
    seen: list[str],
    default: str | None,
) -> Response:
    try:
        project = projects.create(
            repository=repository,
            odoo_version=version,
            edition=edition,
            origin=origin,
            user=g.user["name"],
            name=_name(data),
        )
    except projects.NameTaken as refusal:
        abort(409, _name_taken(refusal.name))
    except projects.ProjectError as refusal:
        abort(refusal.status, str(refusal))
    projects.change(project["id"], lambda p: {**p, "seen": seen})  # its branches today are not "new"
    log("project created", detail=f"{project['id']}: {origin} {repository}")
    events.publish("project", project["id"])
    project = projects.get(project["id"]) or project
    return created(project_resource(project) | {"default_branch": default}, f"{PREFIX}/projects/{project['id']}")


def _options(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        abort(400, 'Send the options as an object: {"options": {"auto_development": false}}.')
    unknown = sorted(set(raw) - set(projects.OPTIONS))
    if unknown:
        abort(400, f"Unknown option {unknown[0][:40]!r}. Options: {', '.join(projects.OPTIONS)}.")
    cleaned: dict[str, Any] = {}
    for key, value in raw.items():
        if value is None:
            cleaned[key] = None
        elif key in OPTION_FLAGS:
            cleaned[key] = check.flag(raw, key)
        elif key in OPTION_TEXTS:
            try:
                cleaned[key] = build_options.clean(key, value)
            except ValueError as error:
                abort(400, str(error))
        elif key in OPTION_CHOICES:
            cleaned[key] = check.one_of(
                check.text(raw, key, max_length=20), OPTION_CHOICES[key], f"{key}: {' or '.join(OPTION_CHOICES[key])}."
            )
        else:
            if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= OPTION_NUMBERS[key]:
                abort(400, f"{key}: a whole number from 0 to {OPTION_NUMBERS[key]}.")
            cleaned[key] = value
    return cleaned


@blueprint.patch("/projects/<project_id>")
def change_project(project_id: str) -> Response:
    found = _project(project_id, "projects.manage")
    data = check.body()
    values: dict[str, Any] = {}
    if "name" in data:
        values["name"] = _name(data, required=True)
    if "odoo_version" in data or "edition" in data:
        refuse_another_framework(found)
        values["odoo_version"], values["edition"] = _version_and_edition(data, found)
        if projects.is_workspace(found) and (values["odoo_version"], values["edition"]) != (
            found["odoo_version"],
            found["edition"],
        ):  # the order recorded this version and edition: a later edit would no longer match it
            abort(409, "A Workspace's Odoo version and edition are fixed by its order and cannot be edited.")
    if "code" in data:  # the version and the other apps of new instances (projects/repository_app.py)
        values["code"] = project_apps.changed_code(found, data["code"])
    options = _options(data["options"]) if "options" in data else {}
    if "odoo_auto_update" in options:
        refuse_another_framework(found)
    if "default_server" in data:  # where its new instances go when nobody chooses (402 without several servers)
        from sudoo.premium import servers

        values["default_server"] = servers.default_server(check.text(data, "default_server", max_length=20) or None)
    if not values and not options:
        abort(400, "Send at least one of: name, odoo_version, edition, code, options, default_server.")

    def update(project: dict[str, Any]) -> dict[str, Any]:
        own = {**(project.get("options") or {}), **options}
        return {**project, **values, "options": {k: v for k, v in own.items() if v is not None}}

    if options:  # a list without modules, custom tests without tags: refused before they are kept
        own = {k: v for k, v in {**(found.get("options") or {}), **options}.items() if v is not None}
        merged = {**found, "options": own}
        keys = ("module_install", "modules", "test_suite", "test_tags", "submodule_modules", "submodule_paths")
        refused = build_options.problem({key: projects.option(merged, key) for key in keys})
        if refused:
            abort(400, refused)
    try:
        if "name" in values:  # checked and stored under the projects' lock: two renames cannot take one name
            projects.rename(project_id, values["name"], update)
        else:
            projects.change(project_id, update)
    except projects.NameTaken as refusal:
        abort(409, _name_taken(refusal.name))
    changed = sorted(values) + [f"options.{k}={v}" for k, v in sorted(options.items())]
    log("project changed", detail=f"{project_id}: {', '.join(changed)}"[:300])
    events.publish("project", project_id)
    return ok(project_resource(projects.get(project_id) or found, g.user))


@blueprint.post("/projects/<project_id>/connect-repository")
def connect_repository(project_id: str) -> Response:
    """Give a plain project the repository of `repository` (an address or "owner/repo"). Its instances keep running
    plain Odoo, as they are; new instances and branches of the project come from the repository. Refused (409) when the
    repository's branches are named after other Odoo versions than the project's."""
    found = _project(project_id, "projects.manage")
    refuse_support(f"connect a repository to {project_id}")
    data = check.body()
    repository = _repository_in(data)
    address = f"https://github.com/{repository}"
    unseen = unseen_repository(address)  # answered as one that does not exist: neither read nor named
    if unseen:  # named as it was written, not as the panel knows it
        address = f"https://github.com/{github.repo_name(check.text(data, 'repository', max_length=200))}"
    other, said = access_check.stand_in(address)
    try:
        repository_connect.check(found, github.repo_name(other) or "" if unseen else repository)
    except projects.ProjectError as refusal:
        abort(refusal.status, str(refusal))
    if projects.framework_of(found) != frameworks.DEFAULT and not unseen:
        return project_apps.connect(found, repository, data)
    heads, default, error = github.heads(other if unseen else address)
    if error:
        abort(400, said(error) if unseen else error)
    if unseen:
        abort(*access.NO_SUCH_REPOSITORY)
    try:
        repository_connect.check_version(found, heads, repository)
        changed = repository_connect.connect(project_id, repository, g.user["name"])
    except projects.ProjectError as refusal:
        abort(refusal.status, str(refusal))
    log("repository connected", detail=f"{project_id}: {repository}"[:300])
    events.publish("project", project_id)
    return ok(project_resource(changed, g.user) | {"default_branch": default, "branches_found": sorted(heads)})


@blueprint.post("/projects/<project_id>/workspace-token")
def move_workspace_token(project_id: str) -> Response:
    """Move this Workspace, or all the Workspaces of the same connection, to another API token (typed confirmation)."""
    from sudoo import api_tokens, roles

    found = _project(project_id, "projects.manage")
    refuse_support(f"workspace token change in {project_id}")
    if g.user["role"] not in roles.ADMINISTRATORS:
        log(f"refused: workspace token change in {project_id}", ok=False, detail="administrators only")
        abort(403, "Only administrators can move a Workspace to another token.")
    if not projects.is_workspace(found):
        abort(409, "This project is not a Workspace.")
    data = check.body()
    new_id = check.text(data, "token_id", max_length=40)
    scope = check.one_of(check.text(data, "scope", max_length=10) or "one", ("one", "all"), "scope: one or all.")
    wanted = project_id if scope == "one" else "all"
    if check.text(data, "confirm", max_length=60) != wanted:
        abort(400, f"Type {wanted} exactly to confirm.")
    new = next((t for t in api_tokens.all_tokens() if t["id"] == new_id), None)
    if new is None or new.get("scope") != "orders.write":
        abort(400, "token_id: an existing token with the orders.write scope.")
    try:
        moved = projects.rebind_workspaces(
            str(found.get("bound_token") or ""), new_id, f"api:{new['name']}", None if scope == "all" else project_id
        )
    except projects.ProjectError as error:
        abort(error.status, str(error))
    log(
        "workspace token changed",
        detail=f"{', '.join(moved)}: from {found.get('bound_to')} to {new['name']} ({new_id})"[:300],
    )
    for moved_id in moved:
        events.publish("project", moved_id)
    return ok({"moved": moved, "token": new_id})


def _workspace_references(project: dict[str, Any]) -> str:
    """What still refers to a Workspace's project: orders (by project or workspace_id) and subscriptions (by project,
    or by one of those orders; a staff renewal carries the project but no workspace_id). "" when nothing does."""
    from sudoo.sales import orders as sales_orders
    from sudoo.sales import subscriptions as sales_subscriptions

    pid, workspace_id = str(project["id"]), str(project.get("workspace_id") or "")
    found = [
        o for o in sales_orders.all_orders()
        if str(o.get("project") or "") == pid or (workspace_id and str(o.get("workspace_id") or "") == workspace_id)
    ]  # fmt: skip
    order_ids = {str(o["id"]) for o in found}
    subs = [
        s for s in sales_subscriptions.all_subscriptions()
        if str(s.get("project") or "") == pid or str(s.get("order") or "") in order_ids
    ]  # fmt: skip
    parts = []
    if found:
        parts.append(f"has {len(found)} {'order' if len(found) == 1 else 'orders'}")
    if subs:
        parts.append(f"has {len(subs)} {'subscription' if len(subs) == 1 else 'subscriptions'}")
    return " and ".join(parts)


@blueprint.delete("/projects/<project_id>")
def delete_project(project_id: str) -> Response:
    found = _project(project_id, "projects.manage")
    data = check.body()
    if check.flag(data, "with_instances"):
        return _delete_with_instances(found, data)
    if check.text(data, "confirm", max_length=60) != project_id:
        abort(400, "Type the project's id exactly to confirm.")
    # the locks of a creation (create_instance, automation.branch_created), in their order: an instance of the project
    # is either registered before the check (refused here) or refused after the removal (the project is gone)
    with quotas.LOCK, projects.LOCK:
        if projects.is_workspace(found):
            used = _workspace_references(found)
            if used:  # deleting it would free its workspace_id for the next first order of any token
                abort(
                    409,
                    f"{found['name']} is a Workspace that {used}. It cannot be deleted while any order or subscription refers to it.",
                )
        members = projects.instances(project_id)
        if members:
            abort(
                409,
                f"{found['name']} still has {len(members)} {'instance' if len(members) == 1 else 'instances'} "
                f"({', '.join(members[:5])}). Delete them first; the repository on GitHub is never touched.",
            )
        projects.remove(project_id)
    deletion.forget(project_id)
    log("project deleted", detail=f"{project_id} ({found['repository']})")
    return no_content()


HIDDEN_INSTANCES = (
    "Some of this project's instances are hidden from you, so you cannot delete it together with its instances."
)


def _deletion_refusal(found: Mapping[str, Any]) -> tuple[int, str] | None:
    """Why the caller may not delete this project with its instances (status, words), or None."""
    if not deletion.enabled():
        return 409, (
            f"{found['name']} still has instances, and deleting a project together with its instances is switched "
            "off on this panel (PROJECT_DELETE_WITH_INSTANCES). Delete the instances first."
        )
    if not deletion.role_may(str(g.user.get("role") or "")):
        who = "super admins" if settings.project_delete_with_instances_role == "super_admins" else "administrators"
        return 403, f"Only {who} can delete a project together with its instances."
    return None


def _hidden_rows(listed: list[dict[str, Any]]) -> bool:
    """Whether any of these instances is hidden from the caller (their names are never told)."""
    if access.sees_everything(g.user):
        return False
    return any(not access.sees_instance(g.user, row["name"]) for row in listed)


def _production_typed() -> bool:
    """Whether a production instance is confirmed by typing "production" (CONFIRM_BY_TYPING, as for one instance)."""
    return bool(settings.confirm_by_typing) and "delete" in settings.confirm_by_typing_actions.split(",")


def _code_key(project_id: str) -> tuple[str, str]:
    """Where the e-mailed code of this deletion is kept: its own purpose, tied to this session and this project."""
    return (g.user["name"], f"project-delete:{session.get('sid') or ''}:{project_id}")


EMAIL_CODE_REQUIRED = "email_code_required"


def _check_email_code(account: dict[str, Any], project_id: str, data: Mapping[str, Any], what: str) -> None:
    """An account without a second factor confirms with the password alone, so a deletion this large also needs a
    code sent to its e-mail address (POST .../deletion/code): 403 "email_code_required" without one, 400 when wrong
    (counted like a wrong sign-in)."""
    from sudoo.auth import email_code

    if auth.has_second_factor(account):
        return
    code = check.text(data, "email_code", max_length=20).replace(" ", "")
    if not code:
        log(f"{what} refused: no e-mailed code", ok=False)
        raise credential_gate.Refused(
            "Your account has no second factor: type the code sent to your e-mail address as well.",
            {"code": EMAIL_CODE_REQUIRED, "sent_to": email_code.masked(str(account.get("email") or ""))},
        )
    ip, user = client_ip(), g.user["name"]
    wait = accounts.THROTTLE.try_now(ip, user)
    if wait:
        g.retry_after = wait
        abort(429, "Too many wrong tries. Try again in 15 minutes.")
    if not (code.isdigit() and codes.check(_code_key(project_id), code)[0]):
        accounts.THROTTLE.failed(ip, user)
        log(f"{what} refused: wrong e-mailed code", ok=False)
        abort(400, "The code is not correct, or it has expired.")


@blueprint.get("/projects/<project_id>/deletion")
def deletion_plan(project_id: str) -> Response:
    """What deleting this project removes and asks for: its instances (production marked), whether it may be deleted
    with them and by this caller, whether production is confirmed by typing, and whether an e-mailed code is needed."""
    found = _project(project_id, "projects.manage")
    listed = deletion.rows(project_id)
    refusal = _deletion_refusal(found)
    if _hidden_rows(listed):  # the instances of branches hidden from the caller are not named
        listed = [row for row in listed if access.sees_instance(g.user, row["name"])]
        refusal = refusal or (403, HIDDEN_INSTANCES)
    user = g.user["name"]
    account = accounts.get(user) if not user.startswith("api:") else None
    return ok(
        {
            "instances": listed,
            "with_instances": {
                "enabled": deletion.enabled(),
                "allowed": refusal is None,
                "role": settings.project_delete_with_instances_role,
                "refusal": refusal[1] if refusal else None,
            },
            "blockers": deletion.blockers(listed),
            "backups": "deletion",  # each instance gets its usual deletion backup (instances/operations.delete)
            "production_typed": _production_typed(),
            "email_code": account is not None and not auth.has_second_factor(account),
        }
    )


@blueprint.post("/projects/<project_id>/deletion/code")
def deletion_code(project_id: str) -> Response:
    """E-mail the code an account without a second factor types to delete this project with its instances."""
    from sudoo.auth import email_code

    found = _project(project_id, "projects.manage")
    check.body()
    refusal = _deletion_refusal(found)
    if refusal:
        abort(*refusal)
    account = credential_gate.person("project deletion code", None, password_sign_in=False)
    if auth.has_second_factor(account):
        abort(400, "Your account has a second factor: confirm it's you with it, no e-mailed code is needed.")
    address = str(account.get("email") or "")
    if not address or not email_code.mailer().ready:
        abort(
            409,
            "A code cannot be e-mailed: your account has no e-mail address or the panel's e-mail is not set up. "
            "Set up a second factor on your account first.",
        )
    try:
        code = codes.new(_code_key(project_id))
    except ValueError as error:  # asked again too soon
        abort(429, str(error))
    try:
        template = email_code.for_account("step_up_code", account)
        email_code.send_code(address, g.user["name"], code, signin.request_info(), template)
    except MailError as error:
        abort(503, str(error))
    log("project deletion code sent", detail=project_id)
    return ok({"sent_to": email_code.masked(address)})


def _delete_with_instances(found: dict[str, Any], data: Mapping[str, Any]) -> Response:
    """PROJECT_DELETE_WITH_INSTANCES: the project and all its instances, in one job (projects/deletion.py)."""
    project_id = str(found["id"])
    what = f"delete project {project_id} with its instances"
    refusal = _deletion_refusal(found)
    if refusal:
        log(f"refused: {what}", ok=False, detail=refusal[1])
        abort(*refusal)
    listed = deletion.rows(project_id)
    if _hidden_rows(listed):
        log(f"refused: {what}", ok=False, detail="instances hidden from the caller")
        abort(403, HIDDEN_INSTANCES)
    for row in listed:  # every instance must be one the caller may delete
        denied = access.instance_refusal(g.user, "instances.delete", row["name"])
        if denied is not None:
            log(f"refused: {what}", instance=row["name"], ok=False, detail=denied[1])
            abort(denied[0], f"You cannot delete {row['name']}: {denied[1]}")
    if check.text(data, "confirm", max_length=NAME_MAX) != found["name"]:
        abort(400, "Type the project's name exactly to confirm.")
    production = [row["name"] for row in listed if row["production"]]
    if production:
        typed = check.text(data, "confirm_stage", max_length=20) == stages.PRODUCTION
        if _production_typed() and not typed:
            abort(400, f'The project has production instances ({", ".join(production)}): type "production" as well.')
        if not typed and check.flag(data, "confirm_production") is not True:
            abort(
                400,
                f"The project has production instances ({', '.join(production)}): confirm that they are deleted "
                '("confirm_production": true).',
            )
    account = credential_gate.confirmed(what, None, dict(data), password_sign_in=False)
    _check_email_code(account, project_id, data, what)
    label = f"{found['name']} ({found.get('repository') or project_id})"
    with quotas.LOCK, projects.LOCK:
        if projects.is_workspace(found):
            used = _workspace_references(found)
            if used:
                abort(
                    409,
                    f"{found['name']} is a Workspace that {used}. It cannot be deleted while any order or subscription refers to it.",
                )
        if jobs.unfinished(deletion.job_key(project_id)):
            abort(409, f"{found['name']} is being deleted already.")
        listed = deletion.rows(project_id)  # again, under the locks
        blocked = deletion.blockers(listed)
        if blocked:
            abort(409, f"{found['name']} cannot be deleted now: {'; '.join(blocked)}. Try again when that is done.")
        if [row["name"] for row in listed if row["production"]] != production:  # production joined meanwhile
            abort(409, f"The instances of {found['name']} changed meanwhile. Look at the list again and confirm.")
        names = [row["name"] for row in listed]
        job = jobs.start(
            deletion.job_key(project_id), "Delete project with its instances", "project-delete", deletion.run,
            project_id, names, label, user=g.user["name"],
        )  # fmt: skip
    log(
        "project deletion with its instances requested",
        detail=f"{label}: {', '.join(names) or 'no instances'}; job {job.id}",
    )
    return instances_api._accepted(job)


# ---------------------------------------------------------------- branches


PRODUCTION_CONFIRMATION = (
    "Making {branch} production changes how its instances run: they never pause and never expire, are backed up "
    'every day, and get new code only through a backup and an automatic rollback. Confirm ("confirm_production": '
    "true)."
)
LEAVING_PRODUCTION = (
    '{branch} is a production branch. Confirm that it leaves production ("confirm_production": true): its '
    "instances can then pause and expire, and their daily backup follows the panel's settings."
)


def promotion_check(project: Mapping[str, Any], branch: str, anyway: bool) -> None:
    """The pre-promotion checklist's red items stop a move into production (409) unless the caller chose to promote
    anyway (projects/promotion.py); overriding them is audit-logged."""
    from sudoo.projects import promotion

    found = promotion.check(project, branch, g.user, deep=False)
    if not found["blocking"]:
        return
    red = "; ".join(item["text"] for item in found["items"] if item["status"] == promotion.BLOCKED)
    if not anyway:
        log(
            "branch stage change refused (promotion checklist)",
            ok=False,
            detail=f"{project['id']} {branch}: {red}"[:300],
        )
        abort(409, f"The pre-promotion checklist has red items: {red} Fix them, or promote anyway "
                   '("promote_anyway": true).')  # fmt: skip
    log("promotion checklist overridden", detail=f"{project['id']} {branch}: {red}"[:300])


@blueprint.put("/projects/<project_id>/branches/<path:branch>/stage")
def change_stage(project_id: str, branch: str) -> Response:
    """Move a branch, and every instance of it, to another stage."""
    found = _project(project_id)
    branch = _branch(branch)
    _refuse_unless("projects.manage", found, f"change the stage of {project_id} {branch}", branch)
    data = check.body()
    stage = check.one_of(check.text(data, "stage", max_length=20), stages.STAGES, instances_api.STAGE_MESSAGE)
    with quotas.LOCK, projects.LOCK:
        found = projects.get(project_id) or found
        members = projects.by_branch(project_id).get(branch, [])
        before = projects.branch_stage(found, branch, members)
        confirmed = check.flag(data, "confirm_production") is True
        if stage == stages.PRODUCTION:  # before any instance is moved
            for name in members:
                if not stages.is_production(store.read_env(name)):
                    instances_api.refuse_unfinished_copy(name)
        if before != stage:
            if stage == stages.PRODUCTION:
                if not confirmed:
                    abort(400, PRODUCTION_CONFIRMATION.format(branch=branch))
                instances_api.refuse_unlinked(
                    "moving branches into production",
                    f"stage change of {project_id} {branch} refused (panel not linked)",
                )
                refused = projects.production_refusal(found, branch)
                if refused:
                    log("branch stage change refused (production branches)", ok=False, detail=refused)
                    abort(409, refused)
                promotion_check(found, branch, check.flag(data, "promote_anyway") is True)
            if before == stages.PRODUCTION and not confirmed:
                abort(400, LEAVING_PRODUCTION.format(branch=branch))
            if before == stages.PRODUCTION:  # its instances can then expire: as much as deleting them
                _refuse_unless("instances.delete", found, f"move {project_id} {branch} out of production", branch)
        busy = [name for name in members if jobs.creating(name)]
        if busy:
            abort(409, f"{', '.join(busy)} is still being created. Try again when its creation has finished.")
        for name in members:  # each instance with the rules of PATCH /instances/<name> (server-wide limit too)
            if stages.of(store.read_env(name)) != stage:
                instances_api._change(name, {"stage": stage, "confirm_production": True}, history=False)
        projects.record_branch(project_id, branch, stage=stage, changed_by=g.user["name"], changed_at=int(time.time()))
        builds.stage_changed(project_id, branch, before, stage, g.user["name"])
    log("branch stage changed", detail=f"{project_id} {branch}: {before} -> {stage}")
    events.publish("project", project_id)
    notes = []
    if stage == stages.STAGING and members:
        notes.append(
            "Its instances keep their data until they are rebuilt from production (Rebuild, or the next push when "
            "the project rebuilds staging on push)."
        )
    listed, _ = branches.listing(projects.get(project_id) or found)
    shown = next((b for b in listed if b["name"] == branch), None)
    return ok(shown or {"name": branch, "stage": stage, "instances": members}, meta={"notes": notes} if notes else None)


@blueprint.get("/projects/<project_id>/branches/create-access")
def branch_create_access(project_id: str) -> Response:
    """Whether the New branch dialog may offer Create branch: {"available", "state" ("write", "read_only",
    "repo_not_in_installation", "unknown", "off" or "no_right"), "message", "stages"}. Read from GitHub each time the
    dialog opens (cached at most 3 minutes, cleared when GitHub reports an installation change); anything but
    "write" keeps the git commands. Nothing is changed."""
    found = _project(project_id)
    may = access.refusal(g.user, "branches.create", found, None) is None and not instances_api.developer_token()
    return ok(branch_create.available(found, may))


def _staging_source(project: Mapping[str, Any], branch: str, version: str, edition: str) -> tuple[str | None, str]:
    """(production instance to copy or None, why not): never aborts, never asks. The copy needs the same checks as
    create_instance: production exists with the same Odoo series and edition, its branch is not locked against the
    caller, and the caller may restore production's instance."""
    production = staging.production_instance(project)
    if production is None:
        return None, "the project has no production instance to copy"
    problem_text = staging.copy_problem(production, version, edition)
    if problem_text:
        return None, problem_text.rstrip(".")
    lock = access.lock_of(project, projects.branch_of(production))
    if lock is not None and not access.lock_allows(g.user, lock):
        return None, f"the production branch is locked against {g.user['name']}"
    if not access.allowed_instance(g.user, "instances.restore", production):
        return None, f"{g.user['name']} may not restore production's instance"
    return production, ""


def _start_staging_instance(project: Mapping[str, Any], branch: str) -> dict[str, Any]:
    """The instance of a staging branch just made from the panel, with the project's defaults and no question asked:
    production's data, neutralised as for every staging instance, when it may be copied, else an empty instance like a
    development one. Returns {"instance", "note"}; a refusal (limits, capacity, an unlinked panel) leaves the branch
    as it is, with the sentence in "note", and Try again starts it. The branch's history says what was used."""
    if repository_app.framework_of(project) is not None:
        return project_apps.start_staging(project, branch)
    project_id, user = str(project["id"]), g.user["name"]
    version, edition = projects.branch_version(project, branch), str(project["edition"])
    production, why_not = _staging_source(project, branch, version, edition)
    if production:
        used = f"a neutralised copy of production's data ({production})"
    else:
        used = f"an empty database like a development instance ({why_not})"
    demo = False if production else bool(build_options.effective(project, branch, stages.STAGING)["demo_data"])
    switches = {
        "delete_after_days": projects.lifetime_days(project, stages.STAGING),
        "auto_pause": bool(stages.defaults(stages.STAGING)["auto_pause"]),
        "demo": demo,
        "install_modules": True,
    }
    try:
        with quotas.LOCK, projects.LOCK:
            if projects.get(project_id) is None:
                return {"instance": None, "note": "This project was deleted."}
            members = projects.by_branch(project_id).get(branch, [])
            if members:
                return {"instance": members[0], "note": ""}
            instances_api._start_creation(
                switches, f"https://github.com/{project['repository']}", branch, version, edition, "", None,
                stages.STAGING, project=project_id, from_production=production,
            )  # fmt: skip
    except HTTPException as refused:
        note = f"No instance was started: {refused.description}"
        log(
            "instance creation refused (new branch from the panel)",
            ok=False,
            detail=f"{project_id} {branch}: {note}"[:300],
        )
        return {"instance": None, "note": note, "retry": True}
    builds.stage_changed(
        project_id, branch, stages.DEVELOPMENT, stages.STAGING, user,
        reason=f"Created from the panel. Its instance started with the project's defaults: {used}.",
    )  # fmt: skip
    found = projects.by_branch(project_id).get(branch, [])
    return {"instance": found[0] if found else None, "note": f"Started with {used}."}


@blueprint.post("/projects/<project_id>/branches")
def create_branch(project_id: str) -> Response:
    """Create a branch on GitHub from a project's branch (or a full commit hash), give it a stage (staging or
    development, never production) and start its instance when the project does so for new branches:
    {"name", "base", "stage", "resume"?: true}. The access is read again before anything is written."""
    found = _project(project_id)
    _refuse_unless("branches.create", found, f"create a branch of {project_id}")
    if instances_api.developer_token():
        instances_api.refuse_developer_token(f"create a branch of {project_id}", "instances of development branches.")
    data = check.body()
    name = check.text(data, "name", max_length=200)
    base = check.text(data, "base", max_length=200)
    stage = check.one_of(
        check.text(data, "stage", max_length=20), branch_create.STAGES, "Choose staging or development."
    )
    resume = check.flag(data, "resume")
    if github.valid_branch(base):  # the base branch must be one this caller may see
        _refuse_unless("instances.view", found, f"create a branch of {project_id} from {base}", base)
    try:
        result = branch_create.create(found, name, base, stage, g.user["name"], resume, _start_staging_instance)
    except branch_create.BranchCreateError as refused:
        log(f"branch creation refused ({refused.status})", ok=False, detail=f"{project_id} {name}: {refused}"[:300])
        if refused.extra.get("created"):
            events.publish("project", project_id)
        response = problem(refused.status, str(refused))
        if refused.extra:  # state (the access now) and created/resume (a Try again can finish it)
            response.set_data(json.dumps({**response.get_json(), **refused.extra}))
        return response
    log("branch created from the panel", detail=f"{project_id} {name} from {base} ({result['sha'][:7]}); {stage}")
    events.publish("project", project_id)
    return ok(result, 201)


def _refuse_locked_production(project: Mapping[str, Any], production: str | None) -> None:
    """Staging copies production's data: refused unless the caller may restore production itself (a restricted
    production branch that hides it from them keeps its data from them too), and when production's branch is locked
    against the caller."""
    if not production:
        return
    branch = projects.branch_of(production)
    lock = access.lock_of(project, branch)
    if lock is not None and not access.lock_allows(g.user, lock):
        log("refused: copy of a locked production branch", instance=production, ok=False)
        abort(403, f"The production branch {branch} is locked: only the people and teams its lock allows may copy its "
                   "data into staging.")  # fmt: skip
    if not access.allowed_instance(g.user, "instances.restore", production):
        log("refused: copy of production's data into staging", ok=False, detail=project.get("id"))
        abort(403, "Copying production's data into staging needs the right to restore production's instance.")


@blueprint.post("/projects/<project_id>/branches/<path:branch>/instances")
def create_instance(project_id: str, branch: str) -> Response:
    """A new instance of the branch, in the branch's stage, with the chosen Odoo version (else the branch's, else the
    project's) and the project's edition."""
    found = _project(project_id)
    branch = _branch(branch)
    _refuse_unless("instances.create", found, f"create an instance of {project_id} {branch}", branch)
    data = check.body()
    workspace = projects.is_workspace(found)
    if workspace:  # its repository is the Product's, not its own: nothing is asked of GitHub; only recorded branches
        if branch not in (found.get("branches") or {}):
            abort(404, f"{found['name']} has no branch {branch}.")
    else:
        heads, _, error = branches.heads(found, refresh=True)
        if error:
            abort(502, error)
        if branch not in heads:
            abort(404, f"{found['repository']} has no branch {branch}.")
    stage = projects.branch_stage(found, branch)
    if instances_api.developer_token() and stage != stages.DEVELOPMENT:
        instances_api.refuse_developer_token(
            f"create a {stage} instance of {project_id} {branch}", "only instances of development branches."
        )
    if repository_app.framework_of(found) is not None:
        return project_apps.create_instance(found, branch, stage, heads[branch], data)
    chosen = check.text(data, "odoo_version", max_length=10)
    if chosen and workspace and chosen != found["odoo_version"]:
        abort(409, "A Workspace's instance runs the Odoo version of its order.")
    if chosen:
        chosen = check.one_of(chosen, odoo.versions(), "Choose an Odoo version from the list.")
    version, edition = chosen or projects.branch_version(found, branch), found["edition"]
    if workspace:
        version = found["odoo_version"]
        from sudoo import products as product_catalog

        product = product_catalog.get(str((found.get("code_source") or {}).get("product") or ""))
        if product is None:
            abort(409, "This Workspace's Product no longer exists, so there is no code to create its instance from.")
        if (product.get("way") or "linked") != "linked":
            abort(409, "This Workspace's Product is added as a submodule: only a linked Product can be used here.")
        # the branch lists its Product, as for any instance: "Apply products" then finds nothing to remove
        product_catalog.set_branch_products(
            project_id, branch, lambda now: now if product["id"] in now else [*now, product["id"]], g.user["name"]
        )
    if edition == "enterprise" and not addons.available(version):
        abort(409, f"Odoo {version} Enterprise is not available on this server.")
    from_production = None
    production = staging.production_instance(found) if stage == stages.STAGING else None
    # a staging branch given its own Odoo version, of another series than production's, starts empty: production's
    # data cannot go into another version (staging.copy_problem), and its later rebuilds are refused the same way
    own_version = bool(chosen or ((found.get("branches") or {}).get(branch) or {}).get("odoo_version"))
    other_series = (
        own_version
        and production is not None
        and (backups.series(store.read_env(production)["ODOO_VERSION"]) != backups.series(version))
    )
    if stage == stages.STAGING and not other_series:
        _refuse_unless(
            "instances.restore", found, f"create a staging instance of {project_id} from production data", branch
        )
        from_production = production
        _refuse_locked_production(found, from_production)
        problem = staging.copy_problem(from_production, version, edition)
        if problem:
            abort(409, problem)
    switches = {
        "delete_after_days": projects.lifetime_days(found, stage),
        "auto_pause": stage != stages.PRODUCTION and bool(stages.defaults(stage)["auto_pause"]),
    }
    demo = (
        check.flag(data, "demo", bool(build_options.effective(found, branch, stage)["demo_data"]))
        if stage == stages.DEVELOPMENT
        else False
    )
    # the same locks, in the same order, as the creation for a new branch (projects/automation.py branch_created): a
    # branch the panel is creating an instance for, or that has one, gets a second one only when asked for by name
    with quotas.LOCK, projects.LOCK:
        if projects.get(project_id) is None:  # deleted meanwhile: no instance of a project that is gone
            abort(404, "This project was deleted.")
        members = projects.by_branch(project_id).get(branch, [])
        if members and check.flag(data, "another") is not True:
            creating = [name for name in members if jobs.creating(name)]
            log("instance creation refused (the branch has one)", ok=False, detail=f"{project_id} {branch}")
            abort(409, f"An instance of this branch is already being created ({creating[0]}). Wait for it, or open it."
                  if creating else f"{branch} has an instance already ({members[0]}). Open it, or send "
                  '"another": true to create one more.')  # fmt: skip
        response = instances_api._start_creation(
            {
                **switches,
                "demo": demo,
                "install_modules": check.flag(data, "install_modules", True),
                # Odoo apps and other modules installed with the repository's (the branch's build options decide those)
                "modules": data.get("modules"),
                # the starter data template picked (starter_data/); left out: the rule of the branch decides
                **({"starter_data": data["starter_data"]} if "starter_data" in data else {}),
            },
            (
                "" if workspace else f"https://github.com/{found['repository']}"
            ),  # a Workspace's is plain Odoo + the Product
            branch,
            version,
            edition,
            check.custom_name(check.text(data, "name", max_length=40)),
            None,
            stage,
            project=project_id,
            from_production=from_production,
        )
    if chosen:  # the branch's own version from now on (projects.branch_version); the project's: it follows it again
        projects.record_branch(project_id, branch, odoo_version=None if chosen == found["odoo_version"] else chosen)
        events.publish("project", project_id)
    return response


@blueprint.post("/projects/<project_id>/branches/<path:branch>/rebuild")
def rebuild(project_id: str, branch: str) -> Response:
    """Rebuild the branch's staging instance (the first one when it has several) from a new copy of production."""
    found = _project(project_id)
    branch = _branch(branch)
    _refuse_unless("instances.restore", found, f"rebuild {project_id} {branch}", branch)
    instances_api.refuse_unlinked("rebuilding staging", f"rebuild of {project_id} {branch} refused (panel not linked)")
    members = [name for name in projects.by_branch(project_id).get(branch, []) if store.exists(name)]
    if not members:
        abort(404, f"{branch} has no instance to rebuild.")
    name = check.text(check.body(), "instance", max_length=40) or members[0]
    if name not in members:
        abort(404, f"{name} is not an instance of {branch}.")
    refused = staging.rebuild_refusal(name)
    if refused:
        abort(409, refused)
    _refuse_locked_production(found, staging.production_instance(found))
    with quotas.LOCK:  # from the limit check until the job is registered with its slot
        instances_api.refuse_busy(name, f"{name} is busy with another job. Try again when it has finished.")
        instances_api.admit_start(name, f"rebuild of {project_id} {branch}")
        job = jobs.start(
            name, "Rebuild from production", "restore", staging.rebuild, name, user=g.user["name"],
            details={"build": "rebuild"}, holds_slot=True,
        )  # fmt: skip
    log("Rebuild from production", instance=name, detail=f"{project_id} {branch}")
    response = ok(job_resource(job), status=202)
    response.headers["Location"] = f"{PREFIX}/jobs/{job.id}"
    return response


# Keep the build and history routes on the project blueprint.
# _known_branch is defined further down: looked up when a history is read
project_build_history.register(blueprint, _project, _branch, _refuse_unless, lambda p, b: _known_branch(p, b))
project_health.register(blueprint, _project)  # the project health score (projects/health.py)
masking_api.register(blueprint, _project)  # personal data masked in copies (instances/masking.py)


# ---------------------------------------------------------------- build options of a branch


def branch_options_resource(project: Mapping[str, Any], branch: str) -> dict[str, Any]:
    """A branch's build options (projects/build_options.py): what applies, where it comes from, what it sets."""
    stage = projects.branch_stage(project, branch)
    found = build_options.effective(project, branch, stage)
    entry = (project.get("branches") or {}).get(branch) or {}
    keys = build_options.keys_of(project)
    return {
        "project": project["id"],
        "branch": branch,
        "stage": stage,
        "options": {key: found[key] for key in keys},
        "sources": {key: found["sources"][key] for key in keys},
        "own": {key: value for key, value in build_options.own(project, branch).items() if key in keys},
        "project_defaults": {key: build_options.project_default(project, key, stage) for key in keys},
        "changed_by": entry.get("options_changed_by"),
        "changed_at": iso(entry.get("options_changed_at")),
        "commit_statuses": {
            "enabled": bool(projects.option(project, "commit_statuses")),
            "available": commit_status.available(project),
            "context": commit_status.context(stage),
        },
        "links": {"self": f"{PREFIX}/projects/{project['id']}/branches/{branch}/options"},
    }


@blueprint.get("/projects/<project_id>/branches/<path:branch>/options")
def read_branch_options(project_id: str, branch: str) -> Response:
    found = _project(project_id)
    branch = _branch(branch)
    _refuse_unless("instances.view", found, f"build options of {project_id} {branch}", branch)
    return ok(branch_options_resource(found, branch))


@blueprint.put("/projects/<project_id>/branches/<path:branch>/options")
def change_branch_options(project_id: str, branch: str) -> Response:
    """Set (a value) or reset (null: the project's) the branch's own build options; keys left out are kept."""
    found = _project(project_id)
    branch = _branch(branch)
    _refuse_unless("projects.manage", found, f"change the build options of {project_id} {branch}", branch)
    data = check.body()
    unknown = sorted(set(data) - set(build_options.keys_of(found)))
    if unknown or not data:
        known = ", ".join(build_options.keys_of(found))
        abort(400, f"Send one or more of: {known}" + (f" (unknown: {unknown[0][:40]!r})." if unknown else "."))
    try:
        values = {key: build_options.clean(key, value) for key, value in data.items()}
    except ValueError as error:
        abort(400, str(error))
    with projects.LOCK:
        current = projects.get(project_id) or found
        mine = {k: v for k, v in {**build_options.own(current, branch), **values}.items() if v is not None}
        stage = projects.branch_stage(current, branch)
        merged = {key: mine.get(key, build_options.project_default(current, key, stage)) for key in build_options.KEYS}
        refused = build_options.problem(merged)
        if refused:
            abort(400, refused)
        build_options.change(project_id, branch, values, g.user["name"])
    changed = ", ".join(f"{k}={v}" for k, v in sorted(values.items()))
    log("branch build options changed", detail=f"{project_id} {branch}: {changed}"[:300])
    events.publish("project", project_id)
    return ok(branch_options_resource(projects.get(project_id) or found, branch))


# ---------------------------------------------------------------- access and locks

MAX_GRANTS = 200
MAX_BRANCH_RULES = 100
LOCK_REASON_MAX = 200


GITHUB_TEAM_RE = __import__("re").compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}$")


def _subject_name(kind: str, value: str) -> str | None:
    """The name people read for a grant's team or account, None when it does not exist (any more)."""
    if kind == "github_team":
        return f"GitHub team {value}" if GITHUB_TEAM_RE.match(value) else None
    if kind == "team":
        team = teams.get(value)
        return str(team["name"]) if team else None
    account = accounts.get(value)
    return accounts.display_name(value, account) if account else None


def _subjects(raw: Any, what: str, with_level: bool) -> list[dict[str, str]]:
    """Checked grants ({"type", "id", "level"}) or lock entries ({"type", "id"}): known teams and accounts, once each."""
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > MAX_GRANTS:
        abort(400, f"{what}: a list of at most {MAX_GRANTS} entries.")
    found: dict[tuple[str, str], dict[str, str]] = {}
    for entry in raw:
        if not isinstance(entry, dict):
            abort(400, f'{what}: each entry is {{"type": "team" or "user", "id"}}.')
        kind = check.one_of(
            check.text(entry, "type", max_length=12),
            access.GRANT_TYPES if with_level else ("team", "user"),
            f"{what}: type is team, user" + (" or github_team (org/slug)." if with_level else "."),
        )
        value = check.text(entry, "id", max_length=120)
        if _subject_name(kind, value) is None:
            abort(400, f"{what}: there is no {'team' if kind == 'team' else 'account'} {value[:60]!r}.")
        item = {"type": kind, "id": value}
        if with_level:
            item["level"] = check.one_of(
                check.text(entry, "level", max_length=20),
                access.LEVELS,
                f"{what}: level is {', '.join(access.LEVELS)}.",
            )
        found[(kind, value)] = item
    return sorted(found.values(), key=lambda e: (e["type"], e["id"]))


def _described(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [e | {"name": _subject_name(str(e["type"]), str(e["id"]))} for e in entries]


def access_resource(project: Mapping[str, Any]) -> dict[str, Any]:
    found = access.access_of(project)
    locks = {
        branch: (access.describe_lock(lock) or {}) | {"allow": _described(list(lock.get("allow") or []))}
        for branch, lock in (found.get("locks") or {}).items()
    }
    return {
        "mode": access.mode(project),
        "grants": _described(list(found.get("grants") or [])),
        "branches": {
            branch: {"restricted": bool(rule.get("restricted")), "grants": _described(list(rule.get("grants") or []))}
            for branch, rule in sorted((found.get("branches") or {}).items())
        },
        "locks": dict(sorted(locks.items())),
        "levels": list(access.LEVELS),
        "github": github_access.describe(project),
        "model": access.model(project),
        "github_read_role": github_access.read_role(project),
        "roles": project_roles.describe(project),
        "requests_enabled": bool(settings.access_requests),
        "request_max_hours": int(settings.access_request_max_hours),
    }


@blueprint.get("/projects/<project_id>/access")
def read_access(project_id: str) -> Response:
    found = _project(project_id, "projects.access")
    return ok(access_resource(found), meta={"permissions": sorted(access.permissions(g.user, found))})


@blueprint.put("/projects/<project_id>/access")
def change_access(project_id: str) -> Response:
    """Replace the project's mode, grants and branches' rules (its locks stay as they are)."""
    found = _project(project_id, "projects.access")
    data = check.body()
    mode = check.one_of(check.text(data, "mode", max_length=20, default="panel_roles"), access.MODES,
                        "mode: panel_roles (everyone's role applies) or restricted (only those granted).")  # fmt: skip
    grants = _subjects(data.get("grants"), "grants", with_level=True)
    rules_in = data.get("branches") or {}
    if not isinstance(rules_in, dict) or len(rules_in) > MAX_BRANCH_RULES:
        abort(400, f'branches: {{"<branch>": {{"restricted", "grants"}}}}, at most {MAX_BRANCH_RULES} branches.')
    rules: dict[str, Any] = {}
    for branch, rule in rules_in.items():
        if not github.valid_branch(str(branch)) or not isinstance(rule, dict):
            abort(400, f"branches: {str(branch)[:60]!r} is not a branch name with its rules.")
        own = _subjects(rule.get("grants"), f"branches.{branch}.grants", with_level=True)
        restricted = check.flag(rule, "restricted") is True
        if own or restricted:
            rules[str(branch)] = {"restricted": restricted, "grants": own}
    _refuse_branch_rules(found, rules)
    # a change the dry run shows does not widen anyone's access needs no proof; any other needs it (before any write)
    before_open = grant_gate.snapshot([project_id])  # first: it may refresh stale GitHub records
    asked = {**found, "access": {**access.access_of(found), "mode": mode, "grants": grants, "branches": rules}}
    expect = grant_gate.guard_unless_narrowing("change of project access", project_id, asked)
    if not _only_removes(access.access_of(found), mode, grants, rules):  # removing restrictions is always possible
        refuse_without_premium("teams", f"change the access of {project_id}")
        refuse_without_feature("per_project_access", f"change the access of {project_id}")
    with projects.LOCK:
        current = projects.get(project_id) or found
        _refuse_branch_rules(current, rules)
        before_access = access.access_of(current)
        after = {**current, "access": {**access.access_of(current), "mode": mode, "grants": grants, "branches": rules}}
        if not access.allowed(g.user, "projects.access", after):  # nobody locks themselves out of a project
            abort(409, "After this change you could no longer manage this project's access. Grant yourself (or one of "
                       "your teams) the admin level first.")  # fmt: skip
        _read_new_github_teams(grants, rules)
        with notices.watch([project_id], by=accounts.display_name(g.user["name"], accounts.get(g.user["name"]) or {})):
            with grant_gate.committing(projects.COLLECTION, project_id, project_id, "project access", expect):
                projects.change(project_id, lambda p: {**p, "access": after["access"]})
            access.forget_restrictions()
    access.forget_restrictions()
    grant_gate.record("project access", before_open, [project_id])
    restricted_branches = sorted(b for b, v in rules.items() if v["restricted"])
    changes = grant_changes(project_id, before_access, {"grants": grants, "branches": rules})
    counts = {kind: sum(1 for c in changes if c["kind"] == kind) for kind in ("added", "removed", "changed")}
    log("project access changed", detail=f"{project_id}: mode {access.mode(current)} -> {mode}, "
        f"{counts['added']} added, {counts['removed']} removed, {counts['changed']} changed, branch rules "
        f"{', '.join(sorted(rules)) or 'none'}" + (f", restricted {', '.join(restricted_branches)}" if restricted_branches
        else ""))  # fmt: skip
    for change in changes:  # one entry per person or team, naming the account (audit "target") and both levels
        log("project access grant changed", detail=change["detail"][:300],
            target=change["id"] if change["type"] == "user" else None)  # fmt: skip
    events.publish("project", project_id)
    return ok(access_resource(projects.get(project_id) or found))


def grant_changes(project_id: str, before: Mapping[str, Any], after: Mapping[str, Any]) -> list[dict[str, str]]:
    """Who was added, removed or given another level, in the project's own grants and in each branch's: one item per
    team or account, {"kind", "type", "id", "detail"}, the detail naming the old and the new level
    ("acme: user rana developer -> maintainer", "acme branch main: team Support added as view")."""

    def levels(items: Any) -> dict[tuple[str, str], str]:
        return {(str(e.get("type")), str(e.get("id"))): str(e.get("level", "")) for e in items or ()}

    scopes = [("", before.get("grants"), after.get("grants"))]
    old_rules, new_rules = before.get("branches") or {}, after.get("branches") or {}
    scopes += [(branch, (old_rules.get(branch) or {}).get("grants"), (new_rules.get(branch) or {}).get("grants"))
               for branch in sorted(set(old_rules) | set(new_rules))]  # fmt: skip
    found: list[dict[str, str]] = []
    for branch, old_items, new_items in scopes:
        old, new = levels(old_items), levels(new_items)
        for kind, value in sorted(set(old) | set(new)):
            was, now = old.get((kind, value)), new.get((kind, value))
            if was == now:
                continue
            change = "added" if was is None else "removed" if now is None else "changed"
            what = f"added as {now}" if was is None else f"{was} -> removed" if now is None else f"{was} -> {now}"
            name = _subject_name(kind, value) or value
            label = {"user": "user", "team": "team"}.get(kind, "")
            subject = f"{label} {value}" if kind == "user" else f"{label} {name}".strip()
            if kind == "user" and name != value:
                subject += f" ({name})"
            scope = f"{project_id} branch {branch}" if branch else project_id
            found.append({"kind": change, "type": kind, "id": value, "detail": f"{scope}: {subject} {what}"})
    return found


def _refuse_branch_rules(project: Mapping[str, Any], rules: Mapping[str, Any]) -> None:
    """403 unless the caller manages the access of every branch whose rule this change adds, changes or removes: an
    admin of the project that a restricted branch (or the branch's own grants) leaves out cannot change that rule."""
    before = access.access_of(project).get("branches") or {}
    for branch in sorted(set(before) | set(rules)):
        old, new = before.get(branch) or {}, rules.get(branch) or {}
        same = bool(old.get("restricted")) == bool(new.get("restricted")) and _entries(old.get("grants")) == _entries(
            new.get("grants")
        )
        if same:
            continue
        if not access.manages(g.user, project, branch):
            log(f"refused: change the access rule of {project['id']} {branch}", ok=False)
            abort(403, f"Your access to the branch {branch} does not let you change its rule.")


def _entries(items: Any) -> set[tuple[str, str, str]]:
    return {(str(e.get("type")), str(e.get("id")), str(e.get("level", ""))) for e in items or ()}


def _only_removes(before: Mapping[str, Any], mode: str, grants: list[Any], rules: dict[str, Any]) -> bool:
    """Whether the new access only takes away restrictions: no new grant, no higher level, no newly restricted project
    or branch (always allowed, with or without the teams package)."""
    if mode == "restricted" and before.get("mode") != "restricted":
        return False
    if not _entries(grants) <= _entries(before.get("grants")):
        return False
    old_rules = before.get("branches") or {}
    for branch, rule in rules.items():
        old = old_rules.get(branch) or {}
        if rule["restricted"] and not old.get("restricted"):
            return False
        if not _entries(rule["grants"]) <= _entries(old.get("grants")):
            return False
    return True


def _known_branch(project: Mapping[str, Any], branch: str) -> None:
    known = set(projects.by_branch(project["id"])) | set(project.get("branches") or {}) | set(project.get("seen") or [])
    if branch not in known:
        found, _, _ = branches.heads(project)
        if branch not in found:
            abort(404, "There is no such branch.")


def _lock_reason(data: Mapping[str, Any]) -> str:
    """The reason of a lock; with closed_projects_shut on, at least lock_reason_min characters (400 otherwise)."""
    reason = check.text(data, "reason", max_length=LOCK_REASON_MAX)
    if settings.closed_projects_shut and len(reason.strip()) < settings.lock_reason_min:
        abort(400, f"Say why it is locked (at least {settings.lock_reason_min} characters): people read it.")
    return reason


def _may_lock_project(project: Mapping[str, Any]) -> None:
    """projects.manage in this project, its locks left aside: the project's own lock never stops the people who may
    remove it (no lockouts)."""
    if "projects.manage" in access.permissions(g.user, project, with_lock=False):
        return
    _refuse_unless("projects.manage", project, f"lock {project['id']}")
    log(f"refused: lock {project['id']}", ok=False)
    abort(403, "Your access to this project does not let you lock or unlock it.")


@blueprint.put("/projects/<project_id>/lock")
def lock_project(project_id: str) -> Response:
    """Lock the whole project as an administrator (projects.manage): nothing in it changes and no deploy runs; it
    stays visible. A reason is required (lock_reason_min). The client's own lock (the portal) is separate."""
    found = _project(project_id)
    _may_lock_project(found)
    reason = _lock_reason(check.body())
    with projects.LOCK:
        current = projects.get(project_id) or found
        before = access.lock_of(current, None)
        lock = {"by": g.user["name"], "at": int(time.time()), "reason": reason, "allow": []}
        if before is not None:
            lock |= {"by": before.get("by"), "at": before.get("at"), "changed_by": g.user["name"],
                     "changed_at": int(time.time())}  # fmt: skip

        def update(project: dict[str, Any]) -> dict[str, Any]:
            current_access = dict(access.access_of(project))
            current_access["locks"] = {**(current_access.get("locks") or {}), access.PROJECT_LOCK: lock}
            return {**project, "access": current_access}

        projects.change(project_id, update)
    log("project locked" if before is None else "project lock changed", detail=f"{project_id}; {reason}")
    events.publish("project", project_id)
    return ok(access.describe_lock(lock) or {})


@blueprint.delete("/projects/<project_id>/lock")
def unlock_project(project_id: str) -> Response:
    found = _project(project_id)
    _may_lock_project(found)
    lock = (access.access_of(found).get("locks") or {}).get(access.PROJECT_LOCK)
    if not isinstance(lock, dict):
        abort(404, "The project is not locked.")

    def update(project: dict[str, Any]) -> dict[str, Any]:
        current_access = dict(access.access_of(project))
        current_access["locks"] = {
            k: v for k, v in (current_access.get("locks") or {}).items() if k != access.PROJECT_LOCK
        }
        return {**project, "access": current_access}

    projects.change(project_id, update)
    log("project unlocked", detail=f"{project_id} (locked by {lock.get('by')})")
    events.publish("project", project_id)
    return no_content()


@blueprint.put("/projects/<project_id>/branches/<path:branch>/lock")
def lock_branch(project_id: str, branch: str) -> Response:
    """Lock a branch, or change its lock's reason and who it allows (the caller always stays allowed)."""
    found = _project(project_id)
    branch = _branch(branch)
    _refuse_unless(
        "projects.access", found, f"lock {project_id} {branch}", branch if not access.lock_of(found, branch) else None
    )
    _known_branch(found, branch)
    data = check.body()
    reason = _lock_reason(data)
    allow = _subjects(data.get("allow"), "allow", with_level=False)
    with projects.LOCK:
        current = projects.get(project_id) or found
        before = access.lock_of(current, branch)
        if before is not None and not access.may_unlock(g.user, current, branch):
            log(f"refused: change the lock of {project_id} {branch}", ok=False)
            abort(403, f"The branch {branch} is locked by {before.get('by')}: only the people and teams its lock allows "
                       "(and super admins) may change or remove it.")  # fmt: skip
        me = access.person(g.user)
        lock = {"by": g.user["name"], "at": int(time.time()), "reason": reason, "allow": allow}
        if before is not None:
            lock |= {"by": before.get("by"), "at": before.get("at"), "changed_by": g.user["name"],
                     "changed_at": int(time.time())}  # fmt: skip
        if me and not access.lock_allows(g.user, lock):
            lock["allow"] = sorted([*allow, {"type": "user", "id": me}], key=lambda e: (e["type"], e["id"]))

        def update(project: dict[str, Any]) -> dict[str, Any]:
            current_access = dict(access.access_of(project))
            current_access["locks"] = {**(current_access.get("locks") or {}), branch: lock}
            return {**project, "access": current_access}

        projects.change(project_id, update)
    allowed = ", ".join(f"{e['type']} {e['id']}" for e in lock["allow"])
    log("branch locked" if before is None else "branch lock changed", detail=f"{project_id} {branch}: allows {allowed}"
        + (f"; {reason}" if reason else ""))  # fmt: skip
    for name in projects.by_branch(project_id).get(branch, []):
        events.publish("instance", name)
    events.publish("project", project_id)
    return ok((access.describe_lock(lock) or {}) | {"allow": _described(lock["allow"])})


@blueprint.delete("/projects/<project_id>/branches/<path:branch>/lock")
def unlock_branch(project_id: str, branch: str) -> Response:
    found = _project(project_id)
    branch = _branch(branch)
    lock = access.lock_of(found, branch)
    if lock is None:
        abort(404, f"{branch} is not locked.")
    if not access.may_unlock(g.user, found, branch):
        refuse_unless("projects.access", f"unlock {project_id} {branch}")
        log(f"refused: unlock {project_id} {branch}", ok=False)
        abort(403, f"The branch {branch} is locked by {lock.get('by')}: only the people and teams its lock allows (and "
                   "super admins) may unlock it.")  # fmt: skip

    def update(project: dict[str, Any]) -> dict[str, Any]:
        current_access = dict(access.access_of(project))
        current_access["locks"] = {k: v for k, v in (current_access.get("locks") or {}).items() if k != branch}
        return {**project, "access": current_access}

    projects.change(project_id, update)
    log("branch unlocked", detail=f"{project_id} {branch} (locked by {lock.get('by')})")
    for name in projects.by_branch(project_id).get(branch, []):
        events.publish("instance", name)
    events.publish("project", project_id)
    return no_content()


@blueprint.post("/projects/<project_id>/github/check")
def check_github(project_id: str) -> Response:
    """Like Odoo.sh's "Verify Deploy Key" and "Verify Webhook", for every part of the link at once."""
    from sudoo.repos import github_check

    project = _project(project_id, "projects.manage")
    if projects.no_repository(project):  # no repository of its own: nothing of it is checked from here
        abort(409, "This project has no code repository of its own: there is no connection to check.")
    results = github_check.check(project)
    status = github_check.overall(results)
    problems = [f"{r['id']}: {r['status']}" for r in results if r["status"] in ("error", "warning")]
    log("GitHub connection checked", detail=f"{project_id}: {status}" + (f" ({', '.join(problems)})" if problems
                                                                         else ""))  # fmt: skip
    return ok({"status": status, "checks": results, "checked_at": iso(time.time())})


def _read_new_github_teams(grants: list[dict[str, str]], rules: Mapping[str, Any]) -> None:
    """Read the members of GitHub teams named for the first time, so their grant applies at once."""
    named = {g["id"].lower() for g in grants if g["type"] == "github_team"}
    named |= {g["id"].lower() for rule in rules.values() for g in rule["grants"] if g["type"] == "github_team"}
    known = github_access._stored_teams()
    for team in sorted(named - set(known)):
        github_access.refresh_team(team)


@blueprint.put("/projects/<project_id>/access/matrix")
def change_matrix(project_id: str) -> Response:
    """What each project role may do in each stage of this project; null brings the defaults back."""
    found = _project(project_id, "projects.access")
    raw = check.body().get("matrix")
    try:
        kept = {} if raw is None else project_roles.checked(raw)
    except ValueError as error:
        abort(400, str(error))
    before_open = grant_gate.snapshot([project_id])  # first: it may refresh stale GitHub records
    asked = {**found, "access": {**access.access_of(found), "matrix": kept}}
    expect = grant_gate.guard_unless_narrowing("change of project roles", project_id, asked)
    with notices.watch([project_id], by=accounts.display_name(g.user["name"], accounts.get(g.user["name"]) or {})):
        with grant_gate.committing(projects.COLLECTION, project_id, project_id, "project roles", expect):
            projects.change(project_id, lambda p: {**p, "access": {**access.access_of(p), "matrix": kept}})
        access.forget_restrictions()
    grant_gate.record("project roles", before_open, [project_id])
    changed = ", ".join(f"{lv}.{sc}" for lv, scopes in kept.items() for sc in scopes) or "defaults"
    log("project roles changed", detail=f"{project_id}: {changed}"[:300])
    events.publish("project", project_id)
    return ok(access_resource(projects.get(project_id) or found))


@blueprint.put("/projects/<project_id>/access/github-read-role")
def change_github_read_role(project_id: str) -> Response:
    """What GitHub's read permission gives in this project: viewer or tester (people with the permission "read" on the
    repository; a person's own grant still wins)."""
    found = _project(project_id, "projects.access")
    role = check.one_of(check.text(check.body(), "role", max_length=20), github_access.READ_ROLES,
                        'role: "viewer" or "tester".')  # fmt: skip
    before_open = grant_gate.snapshot([project_id])  # first: it may refresh stale GitHub records
    asked = {**found, "access": {**access.access_of(found), "github_read_role": role}}
    expect = grant_gate.guard_unless_narrowing("change of the GitHub read role", project_id, asked)
    if github_access.read_role(found) != role:
        with notices.watch([project_id], by=accounts.display_name(g.user["name"], accounts.get(g.user["name"]) or {})):
            with grant_gate.committing(projects.COLLECTION, project_id, project_id, "GitHub read role", expect):
                projects.change(
                    project_id, lambda p: {**p, "access": {**access.access_of(p), "github_read_role": role}}
                )
            access.forget_restrictions()
        grant_gate.record("GitHub read role", before_open, [project_id])
        log("project access from GitHub changed", detail=f"{project_id}: GitHub read gives {role}")
        events.publish("project", project_id)
    return ok(access_resource(projects.get(project_id) or found))


@blueprint.get("/projects/<project_id>/access/people")
def access_people(project_id: str) -> Response:
    found = _project(project_id, "projects.access")
    return ok(people.of_project(found))


@blueprint.get("/projects/<project_id>/access/model")
def model_preview(project_id: str) -> Response:
    found = _project(project_id, "projects.access")
    return ok(
        {"model": access.model(found), "changes": people.conversion(found) if access.model(found) == "legacy" else []}
    )


@blueprint.post("/projects/<project_id>/access/model")
def switch_model(project_id: str) -> Response:
    """Switch a project made before project roles to them (there is no way back to the earlier model)."""
    found = _project(project_id, "projects.access")
    check.one_of(check.text(check.body(), "model", max_length=20), ("project_roles",), 'model: "project_roles".')
    if access.model(found) == "project_roles":
        abort(409, "This project already uses project roles.")
    before_open = grant_gate.snapshot([project_id])  # first: it may refresh stale GitHub records
    asked = {**found, "access": {**access.access_of(found), "model": "project_roles"}}  # never provably narrowing
    expect = grant_gate.guard_unless_narrowing("switch of the access model", project_id, asked)
    by = accounts.display_name(g.user["name"], accounts.get(g.user["name"]) or {})
    with (
        notices.watch([project_id], by=by),
        grant_gate.committing(projects.COLLECTION, project_id, project_id, "access model", expect),
    ):
        changes = people.convert(project_id, g.user["name"])
    grant_gate.record("access model", before_open, [project_id])
    kept = [c["user"] for c in changes if c["grant"]]
    log("project switched to project roles", detail=f"{project_id}: {len(changes)} people, grants kept for "
        f"{', '.join(kept) or 'nobody'}"[:300])  # fmt: skip
    events.publish("project", project_id)
    return ok({"model": "project_roles", "changes": changes})


def request_resource(request: Mapping[str, Any]) -> dict[str, Any]:
    who = accounts.get(str(request["user"])) or {}
    return {
        "id": request["id"],
        "user": request["user"],
        "name": accounts.display_name(str(request["user"]), who),
        "stage": request["stage"],
        "level": request["level"],
        "hours": request["hours"],
        "reason": request["reason"],
        "status": request["status"],
        "asked_at": iso(request.get("asked")),
        "decided_by": request.get("decided_by"),
        "decided_at": iso(request.get("decided")),
        "expires_at": iso(request.get("expires")),
        "note": request.get("note") or "",
    }


def _request(project_id: str, request_id: str) -> dict[str, Any]:
    found = elevation.get(request_id) if request_id.replace("-", "").replace("_", "").isalnum() else None
    if found is None or found.get("project") != project_id:
        abort(404, "There is no such request.")
    return found


@blueprint.get("/projects/<project_id>/role-requests")
def list_requests(project_id: str) -> Response:
    found = _project(project_id)
    manages = access.allowed(g.user, "projects.access", found)
    listed = [r for r in elevation.of_project(project_id) if manages or r["user"] == g.user["name"]]
    return ok([request_resource(r) for r in listed], meta={"can_decide": manages,
                                                             "enabled": bool(settings.access_requests),
                                                             "max_hours": int(settings.access_request_max_hours)})  # fmt: skip


@blueprint.post("/projects/<project_id>/role-requests")
def ask_access(project_id: str) -> Response:
    found = _project(project_id)
    if g.user.get("token_id"):
        abort(403, "Temporary access is asked for by a person, not an API token.")
    data = check.body()
    hours = data.get("hours")
    if not isinstance(hours, int | float) or isinstance(hours, bool):
        abort(400, "hours: a number of hours.")
    try:
        made = elevation.ask(project_id, g.user["name"], check.text(data, "stage", max_length=20),
                             check.text(data, "level", max_length=20), float(hours),
                             check.text(data, "reason", max_length=500))  # fmt: skip
    except ValueError as error:
        abort(400, str(error))
    log("temporary access asked", detail=f"{project_id}: {made['level']} in {made['stage']} for {made['hours']} h")
    notices.request_asked(found, made)
    return created(request_resource(made), f"{PREFIX}/projects/{project_id}/role-requests/{made['id']}")


def _decide(project_id: str, request_id: str, approve: bool) -> Response:
    found = _project(project_id, "projects.access")
    current = _request(project_id, request_id)
    if current["user"] == g.user["name"]:
        abort(403, "Someone else must decide on your own request.")
    if approve:  # refusing is narrowing and stays open; an approval widens (a person gets a role for a while)
        for branch in sorted(access.access_of(found).get("branches") or {}):
            rule = access.branch_access(found, branch)
            shut = access.stage_of(found, branch) == current["stage"] and (rule.get("restricted") or rule.get("grants"))
            if shut and not access.manages(g.user, found, branch):  # as changing the branch's rule is
                log(f"refused: approve temporary access in {project_id} {branch}", ok=False)
                abort(403, f"Your access to the branch {branch} does not let you grant a role in it.")
        grant_gate.guard("approval of temporary access", project_id)
    before_open = grant_gate.snapshot([project_id]) if approve else None
    try:
        with (
            grant_gate.committing(elevation.COLLECTION, request_id, project_id, "temporary access approval")
            if approve
            else contextlib.nullcontext()
        ):
            decided = elevation.decide(
                request_id, g.user["name"], approve, check.text(check.body(), "note", max_length=300)
            )
    except ValueError as error:
        abort(409, str(error))
    if before_open is not None:
        grant_gate.record("temporary access", before_open, [project_id])
    log(
        f"temporary access {'approved' if approve else 'refused'}",
        detail=f"{project_id}: {decided['user']}, {decided['level']} in {decided['stage']} for {decided['hours']} h",
    )
    notices.request_decided(found, decided)
    events.publish("project", project_id)
    return ok(request_resource(decided))


@blueprint.post("/projects/<project_id>/role-requests/<request_id>/approve")
def approve_request(project_id: str, request_id: str) -> Response:
    return _decide(project_id, request_id, True)


@blueprint.post("/projects/<project_id>/role-requests/<request_id>/refuse")
def refuse_request(project_id: str, request_id: str) -> Response:
    return _decide(project_id, request_id, False)


@blueprint.delete("/projects/<project_id>/role-requests/<request_id>")
def end_request(project_id: str, request_id: str) -> Response:
    found = _project(project_id)
    current = _request(project_id, request_id)
    if current["user"] != g.user["name"] and not access.allowed(g.user, "projects.access", found):
        abort(403, "Only the person who asked, or an admin of the project, can end it.")
    try:
        elevation.end(request_id, g.user["name"])
    except ValueError as error:
        abort(409, str(error))
    log("temporary access ended", detail=f"{project_id}: {current['user']}, {current['level']} in {current['stage']}")
    events.publish("project", project_id)
    return no_content()
