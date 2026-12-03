"""Company heads: the client accounts of a project that lead the customer company (storage "sales_heads", one
document per project: {"heads": [account], "changed_by", "changed_at"}), set by the seller's people with
subscriptions.manage, at most SALES_COMPANY_HEADS_MAX per project.

A subscription's heads are its project's company heads; when none is set, the client account on its order (the
subscription's `customer`). Heads get the subscription e-mails and the "subscription ended" page; the project's other
client accounts see a short notice.
"""

from __future__ import annotations

import time
from collections.abc import Iterable, Mapping
from typing import Any

from sudoo.config import settings
from sudoo.storage import storage

COLLECTION = "sales_heads"


def of_project(project_id: str) -> list[str]:
    found = storage().get(COLLECTION, project_id) or {}
    return [str(name) for name in found.get("heads") or []]


def of_subscription(found: Mapping[str, Any]) -> list[str]:
    """Who leads the customer company of a subscription: the project's company heads, else its customer."""
    from sudoo import projects
    from sudoo.projects import clients

    project = projects.get(str(found.get("project") or ""))
    flagged = [name for name in of_project(str(found.get("project") or "")) if clients.entry(project, name)]
    if flagged:
        return flagged
    customer = str(found.get("customer") or "")
    return [customer] if customer else []


def check(project_id: str, names: Iterable[Any]) -> list[str]:
    """The heads as given, checked: client accounts of the project, at most SALES_COMPANY_HEADS_MAX."""
    from sudoo import projects
    from sudoo.projects import clients

    project = projects.get(project_id)
    if project is None:
        raise ValueError("There is no such project.")
    chosen: list[str] = []
    for name in names:
        if not isinstance(name, str) or clients.entry(project, name) is None:
            raise ValueError(f"{name} is not a client account of this project.")
        if name not in chosen:
            chosen.append(name)
    if len(chosen) > int(settings.sales_company_heads_max):
        raise ValueError(f"A project has at most {settings.sales_company_heads_max} company heads.")
    return chosen


def save(project_id: str, names: list[str], by: str) -> None:
    storage().put(COLLECTION, project_id, {"heads": names, "changed_by": by, "changed_at": time.time()})


def overview() -> list[dict[str, Any]]:
    """Every project with client accounts: its clients and which of them are company heads."""
    from sudoo import account_pictures, accounts, projects
    from sudoo.projects import clients

    shown = []
    for project in projects.all_projects():
        people = [str(e["id"]) for e in clients.entries(project)]
        if not people:
            continue
        heads = of_project(str(project["id"]))
        shown.append({
            "project": project["id"],
            "name": project.get("name") or project["id"],
            "clients": [{"name": name, "display_name": accounts.display_name(name, accounts.get(name) or {}),
                         "picture_url": account_pictures.address(name), "head": name in heads} for name in people],
        })  # fmt: skip
    return shown
