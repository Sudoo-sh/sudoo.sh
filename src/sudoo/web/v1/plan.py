"""The panel's Sudoo.sh plan (entitlements.py): what it allows, what the panel uses, and where to manage it.

    GET    /api/v1/plan       the plan, its source ("hub", "grace", "expired", "unlinked", "default"), whether the
                              panel is linked to an account, the entitlements (production branches, servers,
                              projects, teams, features, support level, add-ons; period and renewal when the hub
                              says them), production_withheld, banned, usage (servers, projects, production branches
                              and their names, instances by stage), why one more production branch would be refused,
                              and the links to the pricing page and the account site; link_deadline: whether
                              the panel is linked, its first run, the deadline to link it, the days left and
                              whether managing is limited because the deadline passed (link_deadline.py); for
                              super admins and administrators only (null for everyone else, who see no banner)

    GET    /api/v1/plan/readiness   before a trial or plan ends (plan_readiness.py): {"plan", "trial", "ends_at",
                              "days_left", "ended", "notice", "notice_days", "stops", "export": {"enabled"}}
                              (settings.manage: administrators)
    GET    /api/v1/server/costs     the cost view (costs.py): {"enabled"} or {"enabled", "currency", "monthly_cost",
                              "instances", "per_instance", "projects", "comparison"} (settings.manage)

Everyone signed in may read the plan (instances.view): the web app uses it to say what a plan allows before someone tries.
Nothing secret is in it. Changing the plan happens on the account site, never in the panel.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from flask import Blueprint, Response, g

from sudoo import costs, entitlements, link_deadline, plan_readiness, projects, roles
from sudoo.projects import access

from ..security import require
from .responses import iso, ok

blueprint = Blueprint("plan", __name__)


def _shown_keys(user: Mapping[str, Any], keys: Iterable[str]) -> list[str]:
    """The production branches ("<project>/<branch>") and instances outside a project ("<instance>") of `keys` the
    caller may see; the others are not named (the plan still counts them)."""
    keys = list(keys)
    if access.sees_everything(user):
        return keys
    shown = []
    for key in keys:
        project_id, _, branch = key.partition("/")
        if branch:
            project = projects.get(project_id)
            if project is not None and access.sees_project(user, project) and access.sees_branch(user, project, branch):
                shown.append(key)
        elif access.sees_instance(user, key):
            shown.append(key)
    return shown


@blueprint.get("/plan")
@require("instances.view")
def plan() -> Response:
    found = entitlements.status()
    usage = found["usage"]
    found["usage"] = {**usage, "production_branch_names": _shown_keys(g.user, usage["production_branch_names"])}
    found["received_at"] = iso(found["received_at"])
    found["valid_until"] = iso(found["valid_until"])
    found["checked_at"] = iso(found["checked_at"])
    found["link_deadline"] = None
    if g.user["role"] in roles.ADMINISTRATORS:  # only super admins and administrators see the banner
        deadline = link_deadline.status()
        found["link_deadline"] = {
            **deadline,
            "first_run": iso(deadline["first_run"]),
            "deadline": iso(deadline["deadline"]),
        }
    return ok(found)


@blueprint.get("/plan/readiness")
@require("settings.manage")
def readiness() -> Response:
    found = plan_readiness.readiness(entitlements.status(), entitlements.FREE)
    found["ends_at"] = iso(found["ends_at"])
    return ok(found)


@blueprint.get("/server/costs")
@require("settings.manage")
def server_costs() -> Response:
    return ok(costs.current())
