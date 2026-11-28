"""A demo instance made from a Product, for a booked demo (sales/products_hook.py asks for it).

The rules (no orphan instances: every instance belongs to a project):

    project     the project of the Product's repository (found, or created the way the first instance of a
                repository creates it), so the demo runs the Product's own code on its own branch
    branch      the repository's branch of the version shown (products.repository_branch: its own mapping, else
                PRODUCTS_BRANCH_PATTERN)
    version     the newest version of the Product this panel offers whose checks did not fail
    stage       development, kept DEMO_INSTANCE_DAYS days (0: until someone deletes it)
    modules     the Product's modules, installed while the instance is created
    data        the Product's own starter data template for that version when it offers one, else the built-in
                sample data (Odoo's demo data); the branch's starter data rule still decides when it locks or limits
                the templates (a refused pick falls back to the rule's own)
    limits      the same as a development instance the panel creates by itself (projects/automation.py): a locked
                branch, an unlinked panel past its deadline, MAX_INSTANCES and the running limits refuse it

A refusal is a ValueError with a sentence for people; the booking is kept without an instance.
"""

from __future__ import annotations

from typing import Any

from sudoo.config import settings
from sudoo.core import audit, events

from . import get, repository_branch


def _version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.removeprefix("saas-").split(".") if part.isdigit())


def pick_version(product: dict[str, Any], offered: list[str]) -> str:
    """The version the demo shows: the newest one offered here whose checks did not fail."""
    from . import check_of

    usable = [
        version
        for version in product.get("versions") or []
        if version in offered and (check_of(product, version) or {}).get("status") != "failed"
    ]
    if not usable:
        raise ValueError(f"{product['name']} has no version this panel can run (it supports "
                         f"{', '.join(product.get('versions') or []) or 'none'}).")  # fmt: skip
    return max(usable, key=_version_key)


def pick_starter_data(product: dict[str, Any], project: Any, branch: str, stage: str, version: str) -> Any:
    """The plan entry of the template the demo starts with (None: without one)."""
    from sudoo import starter_data

    own = [
        template
        for template in starter_data.all_templates()
        if template.get("product") == product["id"] and starter_data.usable(template, version) is None
    ]
    wanted = own[0]["id"] if own else starter_data.SAMPLE
    try:
        chosen = starter_data.resolve(project, branch, stage, version, wanted)
    except starter_data.StarterDataError:
        try:  # not allowed here: the rule's own choice
            chosen = starter_data.resolve(project, branch, stage, version)
        except starter_data.StarterDataError as error:
            raise ValueError(f"No starter data can be loaded for the demo: {error}") from None
    return starter_data.plan_entry(chosen) if chosen else None


def create_demo_instance(product_id: str, *, request_id: str, user: str) -> str:
    """Start creating the demo instance of a booked demo; its name. Raises ValueError."""
    from sudoo import link_deadline, projects
    from sudoo.core import slots
    from sudoo.instances import capacity, odoo, planning, stages, store
    from sudoo.limits import quotas
    from sudoo.premium import servers
    from sudoo.projects import access

    from .status import lifecycle

    product = get(product_id)
    if product is None:
        raise ValueError(f"There is no Product {product_id!r}.")
    if lifecycle(product) != "active":
        raise ValueError(f"{product['name']} is {lifecycle(product)}: only an active Product gets demo instances.")
    if not product.get("repository"):
        raise ValueError(f"{product['name']} has no repository.")
    if link_deadline.restricted():
        raise ValueError("The panel is not linked to a Sudoo.sh account and the days to link it have passed.")
    version = pick_version(product, list(odoo.versions()))
    branch = repository_branch(product, version)
    stage = stages.DEVELOPMENT
    with quotas.LOCK:
        if settings.max_instances and len(store.names()) >= settings.max_instances:
            raise ValueError(f"The server has its maximum of {settings.max_instances} instances.")
        try:
            refused = capacity.refusal(stage=stage, user=None, own_voice=False)
        except slots.Unavailable as error:  # the running record could not be read: refused, said so
            refused = str(error)
        if refused:
            raise ValueError(refused)
        project = projects.for_repository(str(product["repository"]), version, "community", user)
        if access.held(project, branch) is not None:
            raise ValueError(f"{branch} of {project['id']} is locked or closed: no demo instance is made there.")
        starter = pick_starter_data(product, project, branch, stage, version)
        defaults = stages.defaults(stage)
        plan = planning.build(
            repo=f"https://github.com/{project['repository']}",
            branch=branch,
            version=version,
            edition=str(project.get("edition") or "community"),
            stage=stage,
            user=user,
            switches={**defaults, "delete_after_days": int(settings.demo_instance_days)},
            custom_name=f"demo-{product['id']}",
            demo=True,
            install_modules=False,
            modules=list(product.get("modules") or []),
            project=str(project["id"]),
            starter_data=starter,
        )
        servers.start_planned(plan, user, str(project.get("default_server") or ""))
    audit.record(user, None, "demo instance created", plan["name"],
                 detail=f"{project['id']} {branch}: {product['id']} {version} for demo {request_id}")  # fmt: skip
    events.publish("project", project["id"])
    return str(plan["name"])
