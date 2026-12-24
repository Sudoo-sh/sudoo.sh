"""Connecting a repository to a plain project.

A plain project (a demo's, a hand-made one) has no repository. Connecting one turns it into a project of that
repository, in one locked write: the kind and the repository change together, so no other project can take the
repository in between. Nothing else changes: its instances keep running plain Odoo, as they are (SOURCE=plain stays),
they are listed apart from the branches and no automation, build history or commit status takes them. New instances
and branches of the project come from the repository. Nothing is deleted. A Workspace's project is never converted,
a repository another project has is refused with that project's name, and so is a repository whose branches are named
after other Odoo versions than the project's (check_version).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from sudoo import frameworks, projects
from sudoo.storage import Document


class ConnectRefused(projects.ProjectError):
    """The repository cannot be connected to this project (the message says why; the status is the HTTP one)."""


def check(project: dict[str, Any], repository: str) -> None:
    """Raise ConnectRefused unless `repository` ("Owner/Repo") can be connected to `project` now."""
    if projects.is_workspace(project):
        raise ConnectRefused(
            "A Workspace's project is fixed by its order: it cannot be connected to a repository.", 409
        )
    if not projects.is_plain(project):
        raise ConnectRefused(f"{project.get('name')} has a repository already.", 409)
    if projects.framework_of(project) != frameworks.DEFAULT:
        raise ConnectRefused(
            "The code of this project's instances is a set of apps: it has no repository of its own.", 409
        )
    other = projects.by_repository(repository)
    if other is not None:
        raise ConnectRefused(f"{repository} belongs to the project {other.get('name') or other['id']} already.", 409)


VERSION_BRANCH = re.compile(r"^v?(\d{1,2}\.0)$")


def check_version(project: dict[str, Any], branches: Iterable[str], repository: str) -> None:
    """Raise ConnectRefused when the repository's branches are named after Odoo versions (17.0, 18.0...) and none after
    the project's own: its new instances would run another version than its plain ones. A repository without
    version-named branches is allowed."""
    named = {m.group(1) for b in branches if (m := VERSION_BRANCH.match(b))}
    wanted = str(project.get("odoo_version") or "")
    if named and wanted not in named:
        found = ", ".join(sorted(named, key=float))
        raise ConnectRefused(
            f"{project.get('name')} runs Odoo {wanted}, but the branches of {repository} are named after Odoo {found}. "
            f"Connect a repository that has a branch for Odoo {wanted}.",
            409,
        )


def connect(project_id: str, repository: str, user: str) -> Document:
    """The plain project `project_id`, now a project of `repository` ("Owner/Repo", as GitHub writes it). Raises
    ConnectRefused (see check) and ProjectError (404: no such project)."""
    with projects.LOCK:
        found = projects.get(project_id)
        if found is None:
            raise projects.ProjectError("This project does not exist.", 404)
        check(found, repository)

        def update(project: Document) -> Document:
            return {
                **{k: v for k, v in project.items() if k != "kind"},  # a project with a repository has no kind
                "repository": repository,
                "repository_id": repository.lower(),
                "connected_by": user,
            }

        changed = projects.change(project_id, update)
        assert changed is not None
        return changed
