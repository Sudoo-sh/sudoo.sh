"""Before staging is refreshed from production: what will be replaced, what stays, and how a refresh differs from
promoting a branch, in plain words.

It follows what a refresh does (projects/staging.py rebuild): a new copy of production's database and files replaces
the staging instance's, neutralised; the staging branch's latest code is downloaded and the repository's installed
modules upgraded on the copy; the administrator gets the staging instance's admin password and the database the
staging instance's address. The instance's own settings (.env: resources, lifetime, address and domains, automation)
are not touched by it. Nothing of staging is backed up first.

Promoting is the other direction and moves code only: the branch's commits are merged or the branch becomes
production; production's data never changes because of it.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

REPLACED = [
    "The staging database: every record in it (customers, orders, settings changed in Odoo, users made in staging) "
    "is replaced by production's data as it is now.",
    "The staging files: attachments and images are replaced by production's.",
    "The administrator's password in the copied data: it becomes the staging instance's admin password.",
]
KEPT = [
    "The staging branch's code: its latest commit is downloaded and the repository's modules are upgraded on the copy.",
    "The staging instance's settings in the panel: its resources, lifetime, address and domains, automation.",
    "The staging instance's own admin password and its address in Odoo (web.base.url).",
]
NEUTRALISED = [
    "Outgoing and incoming mail servers are switched off; every e-mail goes to the mail catcher.",
    "Scheduled actions are switched off, payment providers are put in test mode or off.",
]
LOST = (
    "Anything made in staging since its last refresh is gone afterwards, and staging is not backed up first: "
    "back it up now if you need any of it."
)
PROMOTE = "Promote moves code only: the branch's commits reach production; production's data stays as it is."
REFRESH = (
    "Refresh moves data only: production's data is copied to staging; production's code and data stay as they are."
)


def preview(project: Mapping[str, Any], branch: str) -> dict[str, Any]:
    """The preview for the staging instances of `branch`."""
    from sudoo import projects
    from sudoo.instances import backups, stages, store
    from sudoo.projects import staging

    production = staging.production_instance(project)
    targets = [n for n in projects.by_branch(str(project["id"])).get(branch, [])
               if store.exists(n) and stages.of(store.read_env(n)) == stages.STAGING]  # fmt: skip
    latest = backups.latest(production) if production else None
    return {
        "branch": branch,
        "source": production,
        "source_branch": projects.branch_of(production) if production else None,
        "targets": [{"name": n, "problem": staging.rebuild_refusal(n)} for n in targets],
        "production_backup_at": latest["created"] if latest else None,
        "replaced": REPLACED,
        "kept": KEPT,
        "neutralised": NEUTRALISED,
        "lost": LOST,
        "promote": PROMOTE,
        "refresh": REFRESH,
    }
