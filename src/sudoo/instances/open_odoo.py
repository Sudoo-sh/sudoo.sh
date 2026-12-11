"""Open Odoo: who the button signs in as, and what it asks before it does (web/v1/connect.py gives the link).

"Open Odoo" uses the same one-time Connect as link (instances/connect_as.py) for a default Odoo user, so the person
lands in Odoo already signed in. Two settings decide it, each on three levels (the server's setting, the project,
the branch; layered.py resolves them):

    default_user               the Odoo login to sign in as: OPEN_ODOO_DEFAULT_USER ("admin"), a project's or a
                               branch's own login (empty: inherit). No lock: a lower level may always name another.
    production_confirmation    what a production instance asks first: "any_second_factor" (a "Confirm it's you"
                               window, any of the account's methods), "passkey_only" (the window made with a passkey)
                               or "off". OPEN_PRODUCTION_CONFIRMATION, then the project, then the branch; the server
                               (OPEN_PRODUCTION_CONFIRMATION_LOCKED) and a project (for its branches) can lock it,
                               and then a lower level may only choose a stricter value (ORDER).

Development and staging ask nothing more than the right to connect (instances.connect, the project's access rules),
unless OPEN_ODOO_CONFIRM_NON_PRODUCTION is on: then they ask as "any_second_factor" does. Who may connect never
changes here.

Stored in the project's document: project["open_odoo"] = {"default_user", "production_confirmation",
"production_confirmation_locked", "changed_by", "changed_at"} and project["branches"][branch]["open_odoo"] =
{"default_user", "production_confirmation", "changed_by", "changed_at"}.
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from typing import Any

from sudoo import layered, projects
from sudoo.config import settings
from sudoo.instances import stages

ANY = "any_second_factor"
PASSKEY = "passkey_only"
OFF = "off"
ORDER = (OFF, ANY, PASSKEY)
"""The confirmation's values from the weakest to the strictest."""
LOGIN_MAX = 200
KEY = "open_odoo"


def clean_login(value: Any) -> str | None:
    """A default user as sent: None or "" inherit; otherwise an Odoo login (no control characters, at most
    LOGIN_MAX). Raises ValueError with a sentence for people."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if not isinstance(value, str) or len(value.strip()) > LOGIN_MAX or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError(f"default_user: the login of an Odoo user (at most {LOGIN_MAX} characters), or empty.")
    return value.strip()


def clean_confirmation(value: Any) -> str | None:
    """A production confirmation as sent: None or "" inherit, otherwise one of ORDER."""
    if value is None or value == "":
        return None
    if value not in ORDER:
        raise ValueError(f"production_confirmation: {', '.join(ORDER)}, or null to inherit.")
    return str(value)


def project_own(project: Mapping[str, Any]) -> dict[str, Any]:
    found = project.get(KEY) or {}
    return {
        "default_user": found.get("default_user") or None,
        "production_confirmation": found.get("production_confirmation") or None,
        "production_confirmation_locked": bool(found.get("production_confirmation_locked")),
    }


def branch_own(project: Mapping[str, Any], branch: str) -> dict[str, Any]:
    found = (((project.get("branches") or {}).get(branch) or {}).get(KEY)) or {}
    return {
        "default_user": found.get("default_user") or None,
        "production_confirmation": found.get("production_confirmation") or None,
    }


def server_values() -> dict[str, Any]:
    return {
        "default_user": settings.open_odoo_default_user,
        "production_confirmation": settings.open_production_confirmation,
        "production_confirmation_locked": bool(settings.open_production_confirmation_locked),
        "confirm_non_production": bool(settings.open_odoo_confirm_non_production),
    }


def _levels(project: Mapping[str, Any] | None, branch: str | None, key: str) -> list[tuple[str, str | None]]:
    levels: list[tuple[str, str | None]] = [("server", str(server_values()[key]))]
    if project is not None:
        levels.append(("project", project_own(project)[key]))
        if branch:
            levels.append(("branch", branch_own(project, branch)[key]))
    return levels


def _locks(project: Mapping[str, Any] | None) -> dict[str, bool]:
    return {
        "server": bool(settings.open_production_confirmation_locked),
        "project": project is not None and project_own(project)["production_confirmation_locked"],
    }


def default_user(project: Mapping[str, Any] | None, branch: str | None = None) -> layered.Resolved:
    """The Odoo login "Open Odoo" signs in as, and the level it comes from."""
    return layered.resolve(_levels(project, branch, "default_user"))


def production_confirmation(project: Mapping[str, Any] | None, branch: str | None = None) -> layered.Resolved:
    """What a production instance of `branch` asks before "Open Odoo" signs in, the level it comes from, and the
    bound (floor, locked_by) a level below would meet."""
    return layered.resolve(_levels(project, branch, "production_confirmation"), _locks(project), ORDER)


def bound_for(project: Mapping[str, Any] | None, level: str) -> layered.Resolved:
    """The bound on `level` ("project" or "branch") set by the levels above it: its floor and the level that locks it.
    The branch's own value is left out (it is the one being written)."""
    if level == "project" or project is None:
        return layered.resolve(_levels(None, None, "production_confirmation"), _locks(None), ORDER)
    return layered.resolve(_levels(project, None, "production_confirmation"), _locks(project), ORDER)


def for_instance(name: str, stage: str | None = None) -> dict[str, Any]:
    """What "Open Odoo" does for instance `name`: {"default_user", "default_user_source", "stage", "confirmation"
    (OFF, ANY or PASSKEY), "confirmation_source"}."""
    from sudoo.projects import access

    project, branch = access.scope_of_instance(name)
    if stage is None:
        from sudoo.instances import store

        stage = stages.of(store.read_env(name)) if store.exists(name) else projects.stage_of_instance(name)
    user = default_user(project, branch)
    if stage == stages.PRODUCTION:
        found = production_confirmation(project, branch)
        confirmation, source = found.value, found.source
    else:
        confirmation = ANY if settings.open_odoo_confirm_non_production else OFF
        source = "server"
    return {
        "default_user": user.value,
        "default_user_source": user.source,
        "stage": stage,
        "confirmation": confirmation,
        "confirmation_source": source,
    }


def change_project(project_id: str, values: Mapping[str, Any], user: str) -> dict[str, Any]:
    """Set the project's own values (keys left out are kept; None inherits). Values must be cleaned already."""

    def update(project: dict[str, Any]) -> dict[str, Any]:
        own = {**(project.get(KEY) or {}), **values}
        kept = {k: v for k, v in own.items() if v not in (None, "", False) and k not in ("changed_by", "changed_at")}
        project[KEY] = {**kept, "changed_by": user, "changed_at": int(time.time())}
        return project

    projects.change(project_id, update)
    return project_own(projects.get(project_id) or {})


def change_branch(project_id: str, branch: str, values: Mapping[str, Any], user: str) -> dict[str, Any]:
    """Set the branch's own values (keys left out are kept; None inherits). Values must be cleaned already."""

    def update(project: dict[str, Any]) -> dict[str, Any]:
        found = dict(project.get("branches") or {})
        entry = dict(found.get(branch) or {})
        own = {**(entry.get(KEY) or {}), **values}
        kept = {k: v for k, v in own.items() if v not in (None, "") and k not in ("changed_by", "changed_at")}
        entry[KEY] = {**kept, "changed_by": user, "changed_at": int(time.time())}
        found[branch] = entry
        project["branches"] = found
        return project

    projects.change(project_id, update)
    return branch_own(projects.get(project_id) or {}, branch)


def changed(project: Mapping[str, Any], branch: str | None = None) -> tuple[str | None, int | None]:
    """Who changed the level last, and when."""
    found = (((project.get("branches") or {}).get(branch) or {}).get(KEY) or {}) if branch else (project.get(KEY) or {})
    return found.get("changed_by"), found.get("changed_at")
