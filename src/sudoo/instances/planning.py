"""The plan of a new instance (what operations.create gets) and starting its creation, for the API and for the
panel's own creations (projects/automation.py: a development instance for a new branch).

An instance of a repository always belongs to that repository's project: the project is created ("adopted") when it
is the repository's first instance (projects/), and the branch's stage is recorded when the branch has none yet.
"""

from __future__ import annotations

import copy
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Any

from sudoo import exposure
from sudoo.core import jobs
from sudoo.instances import naming, operations, stages, store
from sudoo.repos import github

if TYPE_CHECKING:
    from sudoo.frameworks import Framework

SHOWN = ("version", "edition", "db_name", "repo", "branch", "created_by", "stage", "project")
"""Facts of the plan shown while the instance is being created (web/v1/resources.creating_resource): no ports, no
secrets."""


BY_RULE: Any = object()
"""build(): nobody picked starter data; the rule of the branch's stage decides."""


def projects_is_workspace(project: Mapping[str, Any]) -> bool:
    from sudoo import projects

    return projects.is_workspace(project)


def build(
    *,
    repo: str,
    branch: str,
    version: str,
    edition: str,
    stage: str,
    user: str,
    switches: Mapping[str, Any],
    custom_name: str = "",
    demo: bool = False,
    install_modules: bool = False,
    modules: list[str] | None = None,
    from_backup: str | None = None,
    from_production: str | None = None,
    project: str | None = None,
    starter_data: Any = BY_RULE,
    keep_data: bool = False,
) -> dict[str, Any]:
    """The plan: name, database, ports (reserved: release them if the plan is not used), and what to start from.

    `switches`: auto_update, auto_upgrade, auto_pause, delete_after_days. `install_modules`: the repository's
    modules (or its project branch's choice, operations._modules_to_install). `modules`: more modules (Odoo's apps,
    any other technical name) installed with them in the same first run; a repository is not needed for those.
    `keep_data`: the backup's data stays as it is (restore_copy.keep_refusal). `from_production`: a production instance
    whose data a new staging instance copies (neutralised). `project`: its id; for an instance of a repository
    without one, the repository's project is found or created. `starter_data`: the template picked
    (starter_data.resolve), or None: the rule of the branch's stage decides (a database started from a backup or a
    copy of production gets none). The plan also keeps the products of the branch (products/)."""
    name, db_name = naming.plan_name(repo, branch, custom_name, version, edition)
    if repo and not project:
        from sudoo import projects

        found = projects.for_repository(str(github.repo_name(repo)), version, edition, user)
        project = found["id"]
    from sudoo import products
    from sudoo import starter_data as starter

    found_project = None
    if project:
        from sudoo import projects

        found_project = projects.get(project)
    workspace = bool(found_project and not repo and branch and projects_is_workspace(found_project))
    empty = not from_backup and not from_production
    if starter_data is BY_RULE and empty:
        try:  # nobody picked: the rule's template, if it names one
            chosen = starter.resolve(found_project, branch, stage, version, edition=edition)
        except starter.StarterDataError:
            chosen = None  # a template that cannot be loaded now: the instance starts without it
        starter_data = starter.plan_entry(chosen) if chosen else None
    if not empty or starter_data is BY_RULE:
        starter_data = None
    return {
        "name": name,
        "db_name": db_name,
        "repo": repo,
        "branch": branch,
        "version": version,
        "edition": edition,
        "demo": bool(starter_data["demo"]) if starter_data else demo,  # a template says whether it has Odoo's
        "install_modules": install_modules,
        # an agent of an older version on another server does not know it: it installs the repository's modules
        # (install_modules) and leaves these out
        "modules": list(modules or []),
        "delete_after_days": int(switches["delete_after_days"]),
        **{key: bool(switches[key]) for key in ("auto_update", "auto_upgrade", "auto_pause")},
        "stage": stage,
        # plain Odoo: no code. A Workspace's instance is plain too, but follows its project's branch and gets the code of
        # its Product (the order install's way: products/apply.py), never a repository of its own
        **({} if repo else {"auto_update": False, "auto_upgrade": False, **({} if workspace else {"branch": ""})}),
        "workspace": workspace,
        "ports": store.reserve_ports(exposure.provider().instance_ports()),
        "created_by": user,
        "from_backup": from_backup,
        "from_production": from_production,
        **({"keep_data": True} if keep_data and from_backup else {}),
        "project": project or "",
        "starter_data": starter_data,
        # the branch's products (products/apply.py); an agent of an older version on another server leaves them out
        "products": products.for_branch(found_project, branch, version) if found_project and repo and branch else [],
        # a Workspace's Product: its code is added after the instance exists, the order install's way
        # (sales/install.product_code), never through the creation job's product step
        "workspace_product": (
            str((found_project or {}).get("code_source", {}).get("product") or "") if workspace else ""
        ),
    }


def build_with_apps(
    framework: Framework,
    *,
    version: str,
    apps: list[dict[str, str]],
    stage: str,
    user: str,
    switches: Mapping[str, Any],
    custom_name: str = "",
    project: str = "",
    copy_of: str = "",
    repo: str = "",
    branch: str = "",
    app: str = "",
) -> dict[str, Any]:
    """The plan of an instance whose code is a set of apps built into an image (built_code.create_instance). `copy_of`:
    the production instance it is a safe copy of, with the same code. `repo`, `branch`, `app`: of a project's branch, with
    the app that follows it; a copy then gets this app from the branch (projects/app_instances.py)."""
    name, _ = naming.plan_name(
        repo, branch, custom_name, version, plain=naming.slug(framework.name_with(app["name"] for app in apps))
    )
    return {
        "framework": framework.manifest.id,
        "name": name,
        "db_name": "",  # the framework's own, never chosen
        "repo": repo,
        "branch": branch,
        "version": version,
        "edition": "",
        "apps": apps,
        "app": app,
        "stage": stage,
        "delete_after_days": int(switches["delete_after_days"]),
        "auto_update": False,  # nothing looks for new commits of an instance's apps yet
        "auto_upgrade": False,
        "auto_pause": bool(switches["auto_pause"]),
        "ports": store.reserve_ports(exposure.provider().instance_ports(), port=framework.port_key),
        "created_by": user,
        "from_backup": None,
        "from_production": None,
        "copy_of": copy_of,
        "project": project,
    }


def start(plan: dict[str, Any], user: str, fn: Callable[..., object] | None = None, *args: Any) -> jobs.Job:
    """Start the creation's job; record the branch's stage in its project when the branch has none yet. `fn`: what
    the job runs instead of operations.create, fn(job, plan, *args) (a database upgrade's test instance)."""
    details = {key: plan[key] for key in (*SHOWN, "auto_update", "auto_upgrade", "auto_pause", "delete_after_days")}
    if "framework" in plan:
        details["framework"] = plan["framework"]
        details["app_names"] = [app["name"] for app in plan.get("apps") or []]
    if plan["project"] and plan["branch"]:
        details["build"] = "create"  # the first build of the branch's instance (projects/builds.py)
    before: list[Any] = []

    def prepare() -> None:
        if plan["project"] and plan["branch"]:
            from sudoo import projects

            found = projects.get(plan["project"])
            old = copy.deepcopy(((found or {}).get("branches") or {}).get(plan["branch"]) or {})
            record_stage(plan, user)
            after = ((projects.get(plan["project"]) or {}).get("branches") or {}).get(plan["branch"]) or {}
            keys = {key: after[key] for key in ("stage", "changed_by") if after.get(key) != old.get(key)}
            before.append((old, keys))
            return
        record_stage(plan, user)

    try:
        return jobs.start(  # the branch's stage is recorded once the slot is held: a refused start leaves nothing
            plan["name"], "Create instance", "create", fn or operations.create, plan, *args, user=user, details=details,
            prepare=prepare,
        )  # fmt: skip
    except BaseException:
        if before and plan["project"] and plan["branch"]:  # recorded, and the job then could not begin: undo it
            from sudoo import projects

            projects.put_back_branch(plan["project"], plan["branch"], *before[0])
        raise


def record_stage(plan: Mapping[str, Any], user: str) -> None:
    """Record the stage of the plan's branch in its project when the branch has none yet (also for an instance
    created on another server: the panel keeps the projects)."""
    if plan["project"] and plan["branch"]:
        from sudoo import projects

        project = projects.get(plan["project"])
        if project is not None and not (project.get("branches") or {}).get(plan["branch"], {}).get("stage"):
            projects.record_branch(plan["project"], plan["branch"], stage=plan["stage"], changed_by=user)


def switches_for(stage: str, data: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """The stage's defaults (stages.defaults), with the values `data` gives (already validated)."""
    values = dict(stages.defaults(stage))
    values.update({key: value for key, value in (data or {}).items() if key in values})
    return values
