"""Projects allowed as submodules of a project: the other projects of this panel whose repository the project's code
may use as a git submodule.

The panel's GitHub App token reads every repository of its installation, so a submodule that is another project's
repository is not fetched by default (repos/submodule_guard.check_scope): otherwise anyone who may work in project A
could have the panel download the code of a project B they were never given, by naming it in A's .gitmodules. A
project may list the projects it is allowed to use this way (project["submodule_projects"], a list of project ids).
Only someone who may manage project A and who has access to project B can add B (web/v1/projects.py checks both and
writes the change to the audit log); removing one needs only the right to manage A. SUBMODULES_OF_OTHER_PROJECTS,
a super admin's setting, still allows every project's repository everywhere.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from sudoo import projects

FIELD = "submodule_projects"
MAX = 50


def allowed_ids(project: Mapping[str, Any]) -> list[str]:
    """The ids `project` lists, as stored (a project deleted since stays listed until someone saves the list)."""
    return [str(item) for item in project.get(FIELD) or [] if isinstance(item, str)]


def allows(home_id: str, other_id: str) -> bool:
    """Whether project `home_id` lists project `other_id` as allowed for its submodules."""
    home = projects.get(home_id)
    return home is not None and other_id in allowed_ids(home)


def listing(project: Mapping[str, Any], visible: Any = None) -> list[dict[str, Any]]:
    """The listed projects that still exist: {"id", "name", "repository"}. `visible(other) -> bool`: whether the
    reader may see that project; for one they may not, only the id is given ("name" and "repository" are None,
    "hidden": true), so the list does not tell them about a project they were not given."""
    result = []
    for other_id in allowed_ids(project):
        other = projects.get(other_id)
        if other is None:
            continue
        if visible is not None and not visible(other):
            result.append({"id": other_id, "name": None, "repository": None, "hidden": True})
            continue
        result.append(
            {
                "id": other_id,
                "name": other.get("name") or other_id,
                "repository": None if projects.is_plain(other) else other.get("repository"),
                "hidden": False,
            }
        )
    return result


def clean(raw: Any, home_id: str) -> list[str]:
    """The list as it is kept: project ids, each once, in the order given. Raises ValueError with a sentence for
    people (not a list, an id that is not a project, the project itself, too many)."""
    if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
        raise ValueError('Send the projects as a list of project ids: {"projects": ["car-rent"]}.')
    found: list[str] = []
    for item in raw:
        if not projects.ID_RE.match(item):
            raise ValueError(f"{item[:40]!r} is not a project id.")
        if item == home_id:
            raise ValueError("A project's own repository is always allowed: it does not need to be listed.")
        if item not in found:
            found.append(item)
    if len(found) > MAX:
        raise ValueError(f"At most {MAX} projects.")
    return found


def change(project_id: str, ids: Iterable[str]) -> tuple[list[str], list[str]]:
    """Replace the list; returns (added, removed) compared with the list before."""
    wanted = list(ids)
    result: dict[str, list[str]] = {}

    def update(project: dict[str, Any]) -> dict[str, Any]:
        before = allowed_ids(project)
        result["added"] = [i for i in wanted if i not in before]
        result["removed"] = [i for i in before if i not in wanted]
        return {**project, FIELD: wanted}

    projects.change(project_id, update)
    return result.get("added", []), result.get("removed", [])
