"""Who may change a project's icon and banner (projects/images.py): the permission "projects.branding".

    super admins and administrators   by their role (roles.py): the panel's owner side and its override. Both also
                                      need to see the project, like every other change in it (a project they cannot
                                      see answers 404).
    admins of the project             the Admin level of the project (project_roles.PROJECT_RIGHTS, or the legacy
                                      Admin level): the right belongs to that level only (project_roles.ADMIN_ONLY:
                                      the matrix cannot give it to another level).
    company heads                     the client accounts that lead the customer company of the project
                                      (sales/heads.py), only while the setting PROJECT_BRANDING_BY_CLIENTS is on (it
                                      is off by default). Other client accounts of the project never change it.
    everyone else                     no: a maintainer, who could change the pictures with projects.manage before,
                                      cannot unless the role has projects.branding.

An API token is judged by its scope and by its owner: a client-owned token follows its owner (a write token of a
company head may change, any token of another client is refused). Every change and every refusal is audit-logged by
the route (web/v1/projects.py, web/v1/clients.py). Nothing here reads the stage matrix beyond that one right: the
right is about the project's picture, not about its instances.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from sudoo.config import settings
from sudoo.projects import access, clients

PERMISSION = "projects.branding"


def via(user: Mapping[str, Any], project: Mapping[str, Any]) -> str | None:
    """How `user` may change the project's pictures: "role" (the role or the Admin level of the project has
    projects.branding and the project is visible to them), "company_head" (a client account that leads the customer
    company, the setting is on), or None."""
    if user.get("support"):
        return None
    from sudoo.sales import heads  # sales/ imports projects/, so the other way round it waits until used

    if PERMISSION in access.permissions(user, project, with_lock=False) and access.sees_project(user, project):
        return "role"
    if access.is_client(user) and settings.project_branding_by_clients:
        name = access.person(user)
        if name and clients.entry(project, name) is not None and name in heads.of_project(str(project["id"])):
            return "company_head"
    return None


def allowed(user: Mapping[str, Any], project: Mapping[str, Any]) -> bool:
    return via(user, project) is not None


def refusal(user: Mapping[str, Any], project: Mapping[str, Any]) -> str:
    """The sentence that answers a refused change (403): who may, and what to do."""
    if access.is_client(user):
        if not settings.project_branding_by_clients:
            return "Client accounts cannot change this project's pictures. Ask the company that runs the panel."
        return (
            "Only the company heads of this project can change its pictures. "
            "Ask one of them or the panel's administrators."
        )
    return (
        "Your role cannot change a project's pictures (projects.branding). "
        "Ask an administrator or an admin of the project."
    )
