"""The demo Odoo of a booked demo: three sources, chosen when the demo is booked (sales/demos.py).

    none      no instance (the booking alone)
    product   the Product's own code (products/demo.py, through sales/products_hook.py): unchanged rules
    branch    a branch of a project's repository: the project the booker may see and may create instances in, one of
              its branches that is not in production, and an Odoo version (the branch's own by default). A project
              shut to the booker (access.project_shut: the client closed or locked it) is refused and not offered,
              and so is a branch that is locked or closed (access.held)
    plain     plain Odoo, in a new plain project of its own (projects.create_plain, origin "demo"), so no instance
              is left outside a project; the project can be connected to a repository later (projects/connect.py)

Each source is allowed by DEMO_SOURCES (default product,branch,plain). The branch and plain sources follow the rules of
the Product path: a development instance, deleted after DEMO_INSTANCE_DAYS (0: kept), counted in MAX_INSTANCES and the
running limits, refused on a locked or closed branch, with the sample data (Odoo's demo data) unless the branch's
starter data rule picks another. check() tells the person booking what is wrong before anything is booked
(DemoSourceError: a status and a sentence); make() starts the creation and raises ValueError, as the Product path
does, when the panel cannot make it now (the booking is kept without an instance).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from sudoo import frameworks
from sudoo.config import DEMO_SOURCES, settings
from sudoo.core import audit, events

EDITIONS = ("community", "enterprise")
NEW_PROJECT = ("product", "plain")
"""The sources that may make a project: only while new ones are offered."""


class DemoSourceError(Exception):
    """A demo source that cannot be used: the HTTP status and a sentence for people."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def enabled() -> list[str]:
    """The sources DEMO_SOURCES allows, in its order."""
    return [part for part in str(settings.demo_sources).split(",") if part in DEMO_SOURCES]


def choice(data: Mapping[str, Any]) -> str:
    """The source a booking asks for: "demo_source", else the older flag "demo_instance" (true: from the Product)."""
    given = data.get("demo_source")
    if given in (None, ""):
        return "product" if data.get("demo_instance") in (True, "true") else "none"
    if given not in ("none", *DEMO_SOURCES):
        raise DemoSourceError('demo_source is "none", "product", "branch" or "plain".')
    return str(given)


def _text(data: Mapping[str, Any], key: str, limit: int) -> str:
    value = data.get(key)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise DemoSourceError(f"{key} must be text.")
    return value.strip()[:limit]


def _version(data: Mapping[str, Any], fallback: str) -> str:
    from sudoo.instances import odoo

    version = _text(data, "version", 20) or fallback
    if version not in odoo.versions():
        raise DemoSourceError(f"This panel does not offer Odoo {version or '(none)'}.")
    return version


def _edition(data: Mapping[str, Any], fallback: str = "community") -> str:
    edition = _text(data, "edition", 20) or fallback
    if edition not in EDITIONS:
        raise DemoSourceError('The edition is "community" or "enterprise".')
    return edition


def check(source: str, data: Mapping[str, Any], user: Mapping[str, Any]) -> dict[str, Any]:
    """What the booking asks for, checked for `user` (None for "none"): {"source", and for branch the "project",
    "branch", "version"; for plain the "version" and "edition"}. DemoSourceError says why not: the source is off
    (403), the project or branch is not visible (404), the project is shut to the booker (403), the person may not
    create instances there (403), the branch is locked or closed (409) or in production (409)."""
    from sudoo import projects
    from sudoo.projects import access

    if source == "none":
        return {"source": "none"}
    if source not in enabled():
        raise DemoSourceError(f"Demo instances from {source} are turned off (DEMO_SOURCES).", 403)
    refusal = frameworks.not_offered()
    if refusal and source in NEW_PROJECT:
        raise DemoSourceError(refusal, 409)
    if source == "product":
        return {"source": "product"}
    if source == "plain":
        refused = access.refusal(user, "instances.create", None)
        if refused is not None:
            raise DemoSourceError(refused[1], refused[0])
        return {"source": "plain", "version": _version(data, _newest()), "edition": _edition(data)}
    project = projects.get(_text(data, "project", 40) or "")
    branch = _text(data, "branch", 120)
    if project is None or projects.is_plain(project) or projects.is_workspace(project):
        raise DemoSourceError("Choose a project with a repository that you can see.", 404)
    if not branch:
        raise DemoSourceError("Choose a branch.")
    shut = access.project_shut(user, project, branch)
    if shut is not None:  # closed or locked by its client and the booker is not let through
        raise DemoSourceError(shut[1], shut[0])
    refused = access.refusal(user, "instances.create", project, branch)
    if refused is not None:
        raise DemoSourceError(refused[1], refused[0])
    if access.held(project, branch) is not None:
        raise DemoSourceError(f"{branch} of {project['id']} is locked or closed: no demo instance is made there.", 409)
    if projects.branch_stage(project, branch) == "production":
        raise DemoSourceError(f"{branch} of {project['id']} is in production: a demo runs on another branch.", 409)
    version = _version(data, projects.branch_version(project, branch))
    return {"source": "branch", "project": str(project["id"]), "branch": branch, "version": version}


def _newest() -> str:
    from sudoo.instances import odoo

    found = odoo.versions()
    if not found:
        raise DemoSourceError("This panel offers no Odoo version.", 409)
    return str(found[-1])


def options_for(user: Mapping[str, Any]) -> dict[str, Any]:
    """What the booking dialog offers `user`: the sources allowed, the Odoo versions and editions, and the projects
    (with a repository, visible to them and not shut to them, where they may create instances) with their branches'
    names."""
    from sudoo import projects
    from sudoo.instances import odoo
    from sudoo.projects import access

    sources = [one for one in enabled() if one not in NEW_PROJECT or not frameworks.not_offered()]
    offered = []
    if "branch" in sources:
        for project in projects.all_projects():
            if projects.is_plain(project) or projects.is_workspace(project) or not access.sees_project(user, project):
                continue
            if access.project_shut(user, project) is not None:  # a shut project shows only its card: not a source
                continue
            if not access.allowed(user, "instances.create", project, None):
                continue
            offered.append({"id": project["id"], "name": project.get("name"), "version": project.get("odoo_version")})
    return {
        "sources": sources,
        "versions": list(odoo.versions()),
        "editions": list(EDITIONS),
        "projects": offered,
    }


def make(request_id: str, picked: Mapping[str, Any], user: str, label: str) -> tuple[str, str]:
    """Start creating the demo instance `picked` (check() answered it) for the booking; (instance name, project id).
    Raises ValueError with a sentence for people when the panel cannot make it now."""
    from sudoo import link_deadline, projects, starter_data
    from sudoo.core import slots
    from sudoo.instances import capacity, planning, stages, store
    from sudoo.limits import quotas
    from sudoo.premium import servers
    from sudoo.projects import access

    source = picked["source"]
    if link_deadline.restricted():
        raise ValueError("The panel is not linked to a Sudoo.sh account and the days to link it have passed.")
    stage = stages.DEVELOPMENT
    short = "".join(c for c in request_id.lower() if c.isalnum())[:8] or "demo"
    with quotas.LOCK:
        if settings.max_instances and len(store.names()) >= settings.max_instances:
            raise ValueError(f"The server has its maximum of {settings.max_instances} instances.")
        try:
            refused = capacity.refusal(stage=stage, user=None, own_voice=False)
        except slots.Unavailable as error:  # the running record could not be read: refused, said so
            refused = str(error)
        if refused:
            raise ValueError(refused)
        made_project = ""
        if source == "branch":
            project = projects.get(str(picked["project"]))
            branch = str(picked["branch"])
            if project is None:
                raise ValueError("The project is gone.")
            if access.held(project, branch) is not None:
                raise ValueError(f"{branch} of {project['id']} is locked or closed: no demo instance is made there.")
            repo, project_id = f"https://github.com/{project['repository']}", str(project["id"])
            edition = str(project.get("edition") or "community")
        else:
            base = projects.clean_name(f"Demo {label}") or "Demo"
            name = next(n for n in [base, *(f"{base} {k}" for k in range(2, 1000))] if projects.name_owner(n) is None)
            try:
                project = projects.create_plain(
                    name=name, odoo_version=str(picked["version"]), edition=str(picked["edition"]), origin="demo",
                    user=user,
                )  # fmt: skip
            except projects.ProjectError as error:
                raise ValueError(str(error)) from None
            made_project = project_id = str(project["id"])
            repo, branch, edition = "", "", str(picked["edition"])
        try:
            try:
                chosen = starter_data.resolve(project, branch, stage, str(picked["version"]), starter_data.SAMPLE)
            except starter_data.StarterDataError:
                try:  # not allowed here: the rule's own choice
                    chosen = starter_data.resolve(project, branch, stage, str(picked["version"]))
                except starter_data.StarterDataError as error:
                    raise ValueError(f"No starter data can be loaded for the demo: {error}") from None
            plan = planning.build(
                repo=repo,
                branch=branch,
                version=str(picked["version"]),
                edition=edition,
                stage=stage,
                user=user,
                switches={**stages.defaults(stage), "delete_after_days": int(settings.demo_instance_days)},
                custom_name=f"demo-{short}",
                demo=True,
                install_modules=False,
                project=project_id,
                starter_data=starter_data.plan_entry(chosen) if chosen else None,
            )
            servers.start_planned(plan, user, str(project.get("default_server") or ""))
        except BaseException:
            if made_project:  # nothing was created: the project made for it goes too
                projects.remove(made_project)
            raise
    audit.record(user, None, "demo instance created", plan["name"],
                 detail=f"{project_id} {branch or 'plain'}: {source} {picked['version']} for demo {request_id}")  # fmt: skip
    events.publish("project", project_id)
    return str(plan["name"]), project_id
