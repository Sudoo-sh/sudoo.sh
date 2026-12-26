"""Projects: one project is one GitHub repository, and every branch of it can run as an instance (the Odoo.sh model).

A project is a document in the storage (collection "projects", key: the project's id):

    id, name            "acme-erp" (letters, digits, hyphens; never changes) and the name people read ("Acme ERP"):
                        unique in the panel as normal_name() compares them (claim_name); a new project without one
                        is named after its repository (friendly_name: "acme-erp" -> "Acme Erp")
    repository          "Owner/Repo" as GitHub spells it (repository_id: the same in lower case, unique)
    odoo_version, edition   what new instances of its branches get (a branch can choose its own version: below)
    origin              how it came: "linked" (an existing repository), "created" (a new, empty repository made from
                        the panel), "adopted" (made from existing instances when projects arrived, or by creating an
                        instance of a repository that had no project yet)
    created_at, created_by
    options             the project's own choices; a missing (or null) one follows the panel's setting (OPTIONS)
    branches            {branch: {"stage", "changed_at", "changed_by", "auto_created", "options", "odoo_version"}}:
                        the stage of each branch someone chose (or the panel recorded), which instance the panel
                        created by itself, the branch's own build options (projects/build_options.py) and its own
                        Odoo version (recorded when someone creates its instance with one; missing or null: the
                        project's), which every new instance of the branch gets (branch_version)
    seen                the branches found on GitHub at the last look (projects/automation.py): a branch missing
                        from it is new, one that disappears was deleted
    access              who may work in it: {"mode": "panel_roles"} today (projects/access.py)
    framework           what its instances run, when that is not the default; version and edition above are then ""
    code                of a project of such a framework with a repository: the app the repository holds, and the
                        version and other apps new instances get (repository_app.py)

A plain project (kind "plain"): a project with a name and an Odoo version and no repository. Instances of plain Odoo
(no repository, no branches) live in one, so no instance is ever outside a project. Like a Workspace's project it has an
empty `repository_id` and no GitHub operation reaches it (no_repository). Its instances are all development-less plain
Odoo: the stage of each is its own. `origin` is "created" (made on purpose) or "adopted" (made by the upgrade that
gathered loose instances; adopt.py).

A Workspace's project (kind "workspace", made for the hub's store): the customer's own Workspace, bound to the hub's
immutable `workspace_id` (a UUID, unique here; never a name). Its code source is a Product's repository
(`code_source`: {"product", "repository"}): `repository` is where its instances clone from and is not that
repository's project, so `repository_id` is empty and by_repository never finds it (many Workspaces of one Product
stay apart). It has one production branch, made from the Product version of its first order. The code source, the
kind, the `workspace_id`, `bound_to` and `bound_token` never change (change() refuses it; a direct storage write is not covered).
`bound_token` is the id of the API token that made it (`bound_to` its name, to read): only that token orders into
it; a new token with a revoked one's name is another connection and is refused (nothing here re-binds a Workspace to
a new token: that is not decided). The order's `customer` is ignored for a Workspace: no client account is made or linked from an order (the seller's staff
add clients). Only the functions marked repo_guard.github_only and commit_status posting refuse or skip it; other
GitHub-touching code is not all proven unreachable.

An instance belongs to a project through PROJECT=<id> in its .env (written once, when it is created or adopted, so
nothing restarts). An instance of plain Odoo has no repository and stays outside every project ("standalone").

A branch's stage is the one recorded for it; a branch without a record takes the highest stage of its instances,
and a branch without either is a development branch. Changing a branch's stage moves every instance of the branch
to that stage (web/v1/projects.py), with the rules of instances/stages.py.
"""

from __future__ import annotations

import copy
import re
import time
import unicodedata
from collections.abc import Callable, Iterable, Mapping
from typing import Any

from sudoo import frameworks
from sudoo.config import settings
from sudoo.core.hidden_text import without_hidden
from sudoo.core.shared import SharedLock
from sudoo.instances import stages
from sudoo.instances.naming import slug
from sudoo.storage import Document, storage

COLLECTION = "projects"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
ORIGINS = ("linked", "created", "adopted")
WORKSPACE = "workspace"
PLAIN = "plain"
SANDBOX_NAME = "Sandbox"
FIXED_WORKSPACE_FIELDS = (
    "kind", "workspace_id", "code_source", "repository", "repository_id", "bound_to", "bound_token",
    "odoo_version", "edition",
)  # fmt: skip
LOCK = SharedLock(
    "projects"
)  # every worker process; reading and changing a project's branches and instances happen together

OPTIONS: dict[str, str] = {
    "auto_development": "project_auto_development",
    # the Odoo version of a new branch's instance (projects/module_versions.py): modules, project
    "new_branch_version": "project_new_branch_version",
    "max_auto_development": "project_max_auto_development",
    "development_demo_data": "project_development_demo_data",
    "staging_on_push": "project_staging_on_push",
    "branch_deleted": "project_branch_deleted",
    "upgrade_test_on_push": "project_upgrade_test_on_push",
    # personal data masked in copies of production (instances/masking.py)
    "mask_personal_data": "staging_mask_personal_data",
    "development_lifetime_days": "delete_after_days",
    "staging_lifetime_days": "staging_delete_after_days",
    # build options (projects/build_options.py: each branch can change them too)
    "development_on_new_commit": "project_development_on_new_commit",
    "module_install": "project_module_install",
    "modules": "project_modules",
    "test_suite": "project_test_suite",
    "test_tags": "project_test_tags",
    "submodule_modules": "project_submodule_modules",
    "submodule_paths": "project_submodule_paths",
    # the code's requirements.txt installed on builds and updates (instances/python_requirements.py)
    "python_requirements": "install_python_requirements",
    "update_mode": "project_update_mode",  # seamless updates (instances/seamless.py): server, seamless, restart
    "upgrade_mode": "project_upgrade_mode",  # upgrades (instances/seamless_upgrade.py): server, rehearse_then_hold, restart
    "long_upgrade_action": "project_long_upgrade_action",  # a long upgrade: server, ask, proceed
    "when_full": "project_when_full",  # no room for a seamless update (instances/deploy_queue.py)
    "staging_tests": "project_staging_tests",
    "commit_statuses": "project_commit_statuses",
    "email_pusher": "project_email_pusher",
    # pull-request previews (projects/previews.py)
    "pr_previews": "project_pr_previews",
    "pr_preview_limit": "project_pr_preview_limit",
    "pr_previews_forks": "project_pr_previews_forks",
    # automatic Odoo updates (instances/odoo_updates.py): server (follow ODOO_AUTO_UPDATE), on, off
    "odoo_auto_update": "project_odoo_auto_update",
    # the New branch dialog's Create branch (projects/branch_create.py): true, development_only, false
    "branch_create_start_instance": "branch_create_start_instance",
    # restore tests of production's latest backup (instances/restore_test.py), every N days; 0: off
    "restore_test_every_days": "restore_test_every_days",
}
"""A project's options and the panel settings that give their defaults."""

STAGE_RANK = {stages.DEVELOPMENT: 0, stages.STAGING: 1, stages.PRODUCTION: 2}


class ProjectError(Exception):
    """A change to a project that is not allowed; the message is meant for people."""

    def __init__(self, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.status = status


class NameTaken(ProjectError):
    """Another project has this name already (as normal_name compares names)."""

    def __init__(self, name: str, other: str) -> None:
        super().__init__(f"Another project is already called “{name}”. Choose another name.")
        self.name, self.other = name, other


# ---------------------------------------------------------------- names

_SPACES = re.compile(r"\s+")
_WORD_BREAKS = re.compile(r"[\s_.-]+")


def clean_name(text: str) -> str:
    """A name as it is kept: Unicode NFKC, without invisible or direction-changing characters (the API refuses them;
    names made from a store order or an instance lose them here), spaces trimmed and collapsed to one."""
    return _SPACES.sub(" ", without_hidden(unicodedata.normalize("NFKC", text))).strip()


def normal_name(text: str) -> str:
    """What two names are compared by: clean_name in any case ("Daet  Kall", "daet kall" and the full-width
    "Ｄａｅｔ Ｋａｌｌ" are one name). The web app's lib/naming.ts normalName does the same."""
    return clean_name(text).casefold()


def friendly_name(repository: str) -> str:
    """The name a project of `repository` ("Owner/Repo" or "repo") gets when none is given: the repository's own
    name in words, each starting with a capital ("daet-kall" -> "Daet Kall", "odoo_17.addons" -> "Odoo 17 Addons")."""
    words = [w for w in _WORD_BREAKS.split(repository.split("/")[-1]) if w]
    return " ".join(w[:1].upper() + w[1:] for w in words) or repository.split("/")[-1]


def name_owner(name: str, except_id: str | None = None) -> str | None:
    """The id of the project (other than `except_id`) whose name is `name` as normal_name compares them, or None."""
    wanted = normal_name(name)
    return next(
        (p["id"] for p in storage().all(COLLECTION).values()
         if p["id"] != except_id and normal_name(str(p.get("name") or "")) == wanted),
        None,
    )  # fmt: skip


def claim_name(name: str, except_id: str | None = None) -> str:
    """`name` cleaned (clean_name), or NameTaken when another project has it. Call it holding LOCK, and keep holding it
    until the name is stored, so two creations or renames at the same moment cannot both take one name."""
    shown = clean_name(name)
    other = name_owner(shown, except_id)
    if other is not None:
        raise NameTaken(shown, other)
    return shown


def _free_name(repository: str) -> str:
    """friendly_name(repository), or the first free one of "Name (Owner)", "Name 2", "Name 3"... (holding LOCK)."""
    base = friendly_name(repository)
    owner = repository.split("/")[0] if "/" in repository else ""
    tried = [base] + ([f"{base} ({owner})"] if owner else [])
    tried += [f"{base} {n}" for n in range(2, 1000)]
    return next(n for n in tried if name_owner(n) is None)


# ---------------------------------------------------------------- reading


def all_projects() -> list[Document]:
    """Every project, by name."""
    return sorted(storage().all(COLLECTION).values(), key=lambda p: (str(p.get("name", "")).lower(), p["id"]))


def get(project_id: str) -> Document | None:
    return storage().get(COLLECTION, project_id) if project_id else None


def by_repository(repository: str) -> Document | None:
    """The project of a repository ("owner/repo", any case), or None."""
    wanted = repository.lower()
    return next((p for p in storage().all(COLLECTION).values() if p.get("repository_id") == wanted), None)


def read_as_public(project: Mapping[str, Any]) -> bool:
    """Whether the panel reads the project's repository without its own access: a fork's project, made for a preview
    ("made_for_fork", projects/previews.py) or named in PROJECT_FORK_REPOSITORIES, while
    PROJECT_PR_PREVIEWS_FORKS_ACCESS is off."""
    if settings.project_pr_previews_forks_access:
        return False
    named = str(project.get("repository_id") or "") in settings.project_fork_repositories.split(",")
    return bool(project.get("repository_id")) and (named or bool(project.get("made_for_fork")))


def repository_read_as_public(repository: str) -> bool:
    """read_as_public() for a repository ("owner/repo", any case), also before it has a project."""
    return read_as_public(by_repository(repository) or {"repository_id": repository.lower()})


def is_workspace(project: Mapping[str, Any]) -> bool:
    """A Workspace's project of the store (kind "workspace"): no GitHub operation belongs to it."""
    return project.get("kind") == WORKSPACE


def is_plain(project: Mapping[str, Any]) -> bool:
    """A plain project (kind "plain"): no repository of its own."""
    return project.get("kind") == PLAIN


def framework_of(project: Mapping[str, Any]) -> str:
    """The id of the framework the project's instances run."""
    return str(project.get("framework") or frameworks.DEFAULT)


def no_repository(project: Mapping[str, Any]) -> bool:
    """A project with no GitHub repository of its own (a Workspace's or a plain one): nothing is read from or written
    to GitHub for it."""
    return is_workspace(project) or is_plain(project)


def by_workspace(workspace_id: str) -> Document | None:
    """The project of the hub's Workspace `workspace_id` (its immutable id), or None. Never matched by name."""
    wanted = str(workspace_id).lower()
    return next((p for p in storage().all(COLLECTION).values() if p.get("workspace_id") == wanted), None)


def project_of(name: str) -> str | None:
    """The id of the project instance `name` belongs to, or None (standalone)."""
    from sudoo.premium import servers  # every server's instances

    return servers.env(name).get("PROJECT") or None


def of_workspace_instance(name: str) -> bool:
    """True when instance `name` belongs to a Workspace's project."""
    found = get(project_of(name) or "")
    return found is not None and is_workspace(found)


def index() -> dict[str, list[str]]:
    """{project id: its instances, those being created included, sorted}, from one look at every instance. For
    callers that need the instances of many projects at once: instances() looks at every instance of the server
    each time, so asking it once per project costs projects x instances reads (minutes with 1,000 of each)."""
    from sudoo.core import jobs  # late: core/jobs.py is imported by most of the panel
    from sudoo.premium import servers

    found: dict[str, set[str]] = {}
    for name in servers.names():
        project_id = servers.env(name).get("PROJECT")
        if project_id:
            found.setdefault(project_id, set()).add(name)
    for name in jobs.being_created():
        job = jobs.creating(name)
        project_id = job.details.get("project") if job is not None else None
        if project_id:
            found.setdefault(str(project_id), set()).add(name)
    return {project_id: sorted(names) for project_id, names in found.items()}


_INDEX_KEY = "_sudoo_project_index"


def _reading_index() -> dict[str, list[str]] | None:
    """index(), made once for a request that only reads (GET or HEAD) and kept until its answer, else None.

    The access checks of a list ask for a project's instances once per branch or instance they show (the stage of a
    branch is that of its instances), so a list of 1,000 projects or instances asked for them a million times: two
    minutes for one person's project list. Within one read nothing creates an instance; a write to an instance's
    .env during it (store.write_env) drops the copy. Background work and changing requests look every time."""
    from flask import g, has_request_context, request

    if not has_request_context() or request.method not in ("GET", "HEAD"):
        return None
    found: dict[str, list[str]] | None = g.get(_INDEX_KEY)
    if found is None:
        found = index()
        setattr(g, _INDEX_KEY, found)
    return found


def forget_reading_index() -> None:
    """Drop the copy _reading_index() keeps for the current request (an instance's .env was written)."""
    from flask import g, has_request_context

    if has_request_context():
        g.pop(_INDEX_KEY, None)


def instances(project_id: str, known: Mapping[str, list[str]] | None = None) -> list[str]:
    """The instances of a project, those being created included, sorted. `known`: an index() made for this answer,
    when many projects are looked at in a row (within a reading request, one is made and kept by itself)."""
    known = _reading_index() if known is None else known
    if known is not None:
        return list(known.get(project_id, []))
    from sudoo.core import jobs  # late: core/jobs.py is imported by most of the panel
    from sudoo.premium import servers

    found = {name for name in servers.names() if servers.env(name).get("PROJECT") == project_id}
    for name in jobs.being_created():
        job = jobs.creating(name)
        if job is not None and job.details.get("project") == project_id:
            found.add(name)
    return sorted(found)


def branch_of(name: str) -> str:
    """The branch an instance follows ("" for plain Odoo; the plan's branch while it is being created)."""
    from sudoo.core import jobs
    from sudoo.premium import servers

    if servers.exists(name):
        return servers.env(name).get("GIT_BRANCH", "")
    job = jobs.creating(name)
    return str(job.details.get("branch") or "") if job else ""


def stage_of_instance(name: str) -> str:
    from sudoo.core import jobs
    from sudoo.premium import servers

    if servers.exists(name):
        return stages.of(servers.env(name))
    job = jobs.creating(name)
    return str(job.details.get("stage") or stages.DEFAULT) if job else stages.DEFAULT


def rights_stage(name: str) -> str:
    """The stage whose rights decide who may do what with the instance (stages.for_rights)."""
    from sudoo.premium import servers

    return stages.for_rights(servers.env(name)) if servers.exists(name) else stage_of_instance(name)


def by_branch(project_id: str, known: Mapping[str, list[str]] | None = None) -> dict[str, list[str]]:
    """{branch: instances following it} of a project (`known`: as for instances())."""
    found: dict[str, list[str]] = {}
    for name in instances(project_id, known):
        found.setdefault(branch_of(name), []).append(name)
    return found


def branch_stage(project: Mapping[str, Any], branch: str, members: Iterable[str] | None = None) -> str:
    """The stage of a branch: the one recorded, else the highest of its instances, else development."""
    recorded = (project.get("branches") or {}).get(branch, {}).get("stage")
    if recorded in stages.STAGES:
        return str(recorded)
    names = list(members) if members is not None else by_branch(project["id"]).get(branch, [])
    found = [stage_of_instance(name) for name in names]
    return max(found, key=STAGE_RANK.__getitem__) if found else stages.DEVELOPMENT


def branch_version(project: Mapping[str, Any], branch: str) -> str:
    """The Odoo version new instances of `branch` get: the branch's own (recorded on it), else the project's."""
    own = ((project.get("branches") or {}).get(branch) or {}).get("odoo_version")
    return str(own) if own else str(project.get("odoo_version") or "")


def production_branches(project: Mapping[str, Any], grouped: Mapping[str, list[str]] | None = None) -> list[str]:
    """Branches of the project in production: recorded as production, or with a production instance. `grouped`:
    the project's by_branch() when the caller has it already."""
    grouped = by_branch(project["id"]) if grouped is None else grouped
    names = set(project.get("branches") or {}) | set(grouped)
    return sorted(
        branch
        for branch in names
        if branch
        and (
            branch_stage(project, branch, grouped.get(branch, [])) == stages.PRODUCTION
            or any(stage_of_instance(name) == stages.PRODUCTION for name in grouped.get(branch, []))
        )
    )


def production_limit() -> int:
    """Production branches one project may have (PROJECT_PRODUCTION_BRANCHES); 0: no limit. The plan's own limit on
    the whole panel is entitlements.production_refusal."""
    return int(settings.project_production_branches)


def production_refusal(
    project: Mapping[str, Any], branch: str, replacing: str | None = None, replacing_key: str | None = None
) -> str | None:
    """Why `branch` may not become one more production branch of `project`, or None: the project's limit, then the
    plan's (entitlements.py: production branches of the whole panel, withheld production, an expired licence).
    `replacing`: a branch of the project that leaves production as `branch` comes in (it is not counted);
    `replacing_key`: the plan's key that leaves production instead (a plain instance joining the project)."""
    limit = production_limit()
    current = [b for b in production_branches(project) if b not in (branch, replacing)]
    if limit and len(current) >= limit:
        return (
            f"{project['name']} may have {limit} production {'branch' if limit == 1 else 'branches'}, and "
            f"{', '.join(current)} {'is' if len(current) == 1 else 'are'} in production already. Move it to staging or "
            "development first, or raise Production branches per project (Settings, Projects)."
        )
    from sudoo import entitlements  # late: entitlements counts every project's production branches

    return entitlements.production_refusal(
        f"{project['id']}/{branch}", replacing_key or (f"{project['id']}/{replacing}" if replacing else None)
    )


def stays_production(project_id: str, branch: str, without: str) -> bool:
    """Whether another production instance than `without` follows `branch` of the project (the branch then stays a
    production branch whatever happens to `without`)."""
    return any(
        name != without and stage_of_instance(name) == stages.PRODUCTION
        for name in by_branch(project_id).get(branch, [])
    )


def move_production(project_id: str, before: str, after: str, user: str, keep_before: bool) -> Callable[[], None]:
    """Record `after` as a production branch of the project in place of `before` (whose recorded stage is dropped
    unless `keep_before`: another production instance keeps it production); returns what puts both records back as
    they were."""
    saved: dict[str, Any] = {}

    def apply(project: Document) -> Document:
        branches = dict(project.get("branches") or {})
        saved.update({b: branches.get(b) for b in (before, after)})
        branches[after] = {**branches.get(after, {}), "stage": stages.PRODUCTION, "changed_by": user,
                           "changed_at": int(time.time())}  # fmt: skip
        if before in branches and not keep_before:
            branches[before] = {k: v for k, v in branches[before].items() if k != "stage"}
        project["branches"] = branches
        return project

    change(project_id, apply)

    def undo() -> None:
        def restore(project: Document) -> Document:
            branches = dict(project.get("branches") or {})
            for branch, entry in saved.items():
                if entry is None:
                    branches.pop(branch, None)
                else:
                    branches[branch] = entry
            project["branches"] = branches
            return project

        change(project_id, restore)

    return undo


def option(project: Mapping[str, Any], key: str) -> Any:
    """The project's own value of an option, else the panel's setting."""
    own = (project.get("options") or {}).get(key)
    return own if own is not None else getattr(settings, OPTIONS[key])


def options(project: Mapping[str, Any]) -> dict[str, Any]:
    return {key: option(project, key) for key in OPTIONS}


def lifetime_days(project: Mapping[str, Any], stage: str) -> int:
    """Days a new instance of the project in `stage` is kept; 0: kept (always in production)."""
    if stage == stages.PRODUCTION:
        return 0
    return int(option(project, "staging_lifetime_days" if stage == stages.STAGING else "development_lifetime_days"))


# ---------------------------------------------------------------- changing


def _new_id(name: str) -> str:
    base = slug(name)[:36].strip("-") or "project"
    taken = set(storage().all(COLLECTION))
    found, counter = base, 2
    while found in taken:
        found, counter = f"{base[:33].strip('-')}-{counter}", counter + 1
    return found


def create(
    *,
    repository: str,
    origin: str,
    user: str,
    odoo_version: str = "",
    edition: str = "",
    name: str = "",
    framework: str = frameworks.DEFAULT,
    code: Mapping[str, Any] | None = None,
) -> Document:
    """A new project for `repository` ("Owner/Repo"). Raises ProjectError when the repository has one already, and
    NameTaken when `name` is another project's; without a name it gets a free one made from the repository's.
    `framework`, `code`: for another framework than the default, whose repository is one app (repository_app.py)."""
    with LOCK:
        if by_repository(repository) is not None:
            raise ProjectError(f"{repository} has a project already.")
        shown = claim_name(name) if clean_name(name) else _free_name(repository)
        project: Document = {
            "id": _new_id(shown),
            "name": shown,
            **({} if framework == frameworks.DEFAULT else {"framework": framework, "code": dict(code or {})}),
            "repository": repository,
            "repository_id": repository.lower(),
            "odoo_version": odoo_version,
            "edition": edition,
            "origin": origin,
            "created_at": round(time.time()),
            "created_by": user,
            "options": {},
            "branches": {},
            "seen": None,
            # project roles (projects/project_roles.py), or the earlier model when PROJECT_ACCESS_MODEL says so
            "access": {
                "mode": "panel_roles",
                "model": settings.project_access_model,
                "github_read_role": settings.github_read_role,
            },
        }
        storage().put(COLLECTION, project["id"], project)
        return project


def create_plain(
    *,
    name: str,
    odoo_version: str,
    edition: str = "community",
    origin: str = "created",
    framework: str = frameworks.DEFAULT,
    user: str,
) -> Document:
    """A new plain project called `name` (NameTaken when another project has it). It has no repository. `framework`: what
    its instances run; for another one than the default, the version and the edition are ""."""
    with LOCK:
        shown = claim_name(name)
        if not shown:
            raise ProjectError("A project needs a name.", 400)
        project: Document = {
            "id": _new_id(shown),
            "name": shown,
            "kind": PLAIN,
            **({} if framework == frameworks.DEFAULT else {"framework": framework}),
            "repository": "",
            "repository_id": "",
            "odoo_version": odoo_version,
            "edition": edition,
            "origin": origin,
            "created_at": round(time.time()),
            "created_by": user,
            "options": {},
            "branches": {},
            "seen": None,
            "access": {
                "mode": "panel_roles",
                "model": settings.project_access_model,
                "github_read_role": settings.github_read_role,
            },
        }
        storage().put(COLLECTION, project["id"], project)
        return project


def create_workspace(
    *,
    workspace_id: str,
    name: str,
    product: str,
    repository: str,
    branch: str,
    odoo_version: str,
    user: str,
    bound_token: str = "",
    customer_name: str = "",
) -> tuple[Document, bool]:
    """(the project, True) made now for the hub's Workspace `workspace_id`; (the one made earlier, False) when it has
    one: the same Workspace never gets a second project, whatever its name or how often its first order is sent."""
    wanted = str(workspace_id).lower()
    with LOCK:
        found = by_workspace(wanted)
        if found is not None:
            return found, False
        # the store names it; a name another project has gets a number (names are unique: claim_name)
        base = clean_name(name) or "workspace"
        shown = next(n for n in [base, *(f"{base} {k}" for k in range(2, 1000))] if name_owner(n) is None)
        now = round(time.time())
        project: Document = {
            "id": _new_id(shown),
            "name": shown,
            "kind": WORKSPACE,
            "workspace_id": wanted,
            "customer_name": clean_name(customer_name),  # the customer company, as the project lists show it
            "code_source": {"product": product, "repository": repository},
            "repository": repository,
            "repository_id": "",
            "odoo_version": odoo_version,
            "edition": "community",
            "origin": "linked",
            "created_at": now,
            "created_by": user,
            "bound_token": bound_token,  # the id of that token: what orders are checked against
            "bound_to": user,  # the authenticated caller (the store's token) that made it: only it may order into it
            "options": {},
            "branches": {branch: {"stage": "production", "changed_at": now, "changed_by": user, "auto_created": False}},
            "seen": None,
            "access": {
                "mode": "panel_roles",
                "model": settings.project_access_model,
                "github_read_role": settings.github_read_role,
            },
        }
        storage().put(COLLECTION, project["id"], project)
        return project, True


def rebind_workspaces(old_token: str, new_token: str, new_name: str, only: str | None = None) -> list[str]:
    """Staff action: move the Workspaces bound to API token `old_token` (only `only`, or all of them) to `new_token`;
    the bound id and its name label change together. Returns the ids moved. This is the one writer of the two fields:
    change() still refuses them. Orders keep the token they were made by (see sales/orders.py)."""
    if not old_token or not new_token or old_token == new_token:
        raise ProjectError("Choose a different token to move the Workspace to.", 400)
    moved: list[str] = []
    with LOCK:
        for found in all_projects():
            if not is_workspace(found) or str(found.get("bound_token") or "") != old_token:
                continue
            if only is not None and found["id"] != only:
                continue

            def apply(current: Document | None) -> Document | None:
                if current is None or str(current.get("bound_token") or "") != old_token:
                    return current
                return {**current, "bound_token": new_token, "bound_to": new_name}

            storage().change(COLLECTION, found["id"], apply)
            moved.append(str(found["id"]))
    return moved


def change(project_id: str, fn: Callable[[Document], Document | None]) -> Document | None:
    """Atomically change a project: fn gets the stored document and returns the new one (None deletes it)."""
    with LOCK:

        def apply(found: Document | None) -> Document | None:
            if found is None:
                raise ProjectError("This project does not exist.", 404)
            before = copy.deepcopy(found)
            changed = fn(dict(found))
            fixed = changed is not None and (
                is_workspace(before) or is_workspace(changed)
            )  # a change into a Workspace too
            if fixed and any(changed.get(key) != before.get(key) for key in FIXED_WORKSPACE_FIELDS):  # type: ignore[union-attr]
                raise ProjectError("A Workspace's code source and identity cannot be changed.", 409)
            return changed

        return storage().change(COLLECTION, project_id, apply)


def rename(project_id: str, name: str, fn: Callable[[Document], Document] | None = None) -> Document | None:
    """Give a project another name (and apply `fn`, the rest of the same change, when given): NameTaken when another
    project has it. A name that is the same as the current one as normal_name compares them is not checked again, so a
    project that shared its name with another before the rule keeps working until it is renamed."""
    with LOCK:
        found = get(project_id)
        if found is None:
            raise ProjectError("This project does not exist.", 404)
        shown = clean_name(name)
        if normal_name(shown) != normal_name(str(found.get("name") or "")):
            shown = claim_name(shown, project_id)
        return change(project_id, lambda p: {**(fn(p) if fn else p), "name": shown})


def record_branch(project_id: str, branch: str, **values: Any) -> None:
    """Record facts about a branch (its stage, who changed it, the instance created for it)."""

    def update(project: Document) -> Document:
        branches = dict(project.get("branches") or {})
        branches[branch] = {**branches.get(branch, {}), **values}
        project["branches"] = branches
        return project

    change(project_id, update)


def put_back_branch(project_id: str, branch: str, before: Mapping[str, Any], wrote: Mapping[str, Any]) -> None:
    """Undo only what a start wrote into a branch: each key in `wrote` goes back to its value in `before` (absent: removed),
    and only while it still holds what was written, so another writer's later change to the branch stays."""

    def update(project: Document) -> Document:
        branches = dict(project.get("branches") or {})
        current = dict(branches.get(branch) or {})
        for key, value in wrote.items():
            if current.get(key) != value:
                continue
            if key in before:
                current[key] = copy.deepcopy(before[key])
            else:
                current.pop(key, None)
        if current:
            branches[branch] = current
        else:
            branches.pop(branch, None)
        project["branches"] = branches
        return project

    change(project_id, update)


def remove(project_id: str) -> None:
    storage().delete(COLLECTION, project_id)
    from sudoo import notifications  # late: notifications/ reads projects
    from sudoo.status import pages

    notifications.remove_project(project_id)  # a later project with the same id starts without them
    from sudoo.projects import images

    images.forget(project_id)
    pages.remove(project_id)
    from sudoo import repo_guard

    repo_guard.forget(project_id)


def for_repository(repository: str, odoo_version: str, edition: str, user: str) -> Document:
    """The project of `repository` ("Owner/Repo"), created ("adopted") when there is none yet."""
    with LOCK:
        return by_repository(repository) or create(
            repository=repository, odoo_version=odoo_version, edition=edition, origin="adopted", user=user
        )
