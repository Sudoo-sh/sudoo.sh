"""Support ownership: who is responsible for an instance, and the support bundle sent to the support team.

The Who is responsible card names the instance's owner (instances/ownership.py), the project's administrators (the
accounts that manage its access, by name only: no addresses) and the support contact (SUPPORT_CONTACT, else the
help panel's support address).

The support bundle is a text file the person builds from the parts they choose and reads before it goes:

    versions   the instance's Odoo version and edition, its stage, branch and commit, and the panel's version
    changes    the instance's last entries in the activity log (what was done, by whom, when)
    logs       the last SUPPORT_BUNDLE_LOG_LINES lines of Odoo's log, with e-mail addresses replaced

It is sent only to SUPPORT_BUNDLE_EMAIL (empty: no button), only after the person confirms, and the sending is in
the activity log. Logs need the right to read the instance's logs.
"""

from __future__ import annotations

import re
import time
from datetime import datetime
from typing import Any

from sudoo.config import settings

PARTS = ("versions", "changes", "logs")
CHANGES_KEPT = 20
EMAIL_RE = re.compile(r"[^\s<>\"'(),;:]+@[^\s<>\"'(),;:]+\.[a-zA-Z]{2,}")


def contact() -> str | None:
    """The support contact shown on every instance's card."""
    if settings.support_contact.strip():
        return settings.support_contact.strip()
    from sudoo.web.v1.help_panel import support

    return support().get("url") or None


def responsible(name: str) -> dict[str, Any]:
    from sudoo import accounts, projects
    from sudoo.instances import ownership, store

    env = store.read_env(name)
    project = projects.get(env.get("PROJECT") or "") if env.get("PROJECT") else None
    owner = ownership.owner(env)
    owner_account = accounts.get(owner) if owner and not owner.startswith("api:") else None
    return {
        "owner": owner or None,
        "owner_name": accounts.display_name(owner, owner_account) if owner_account else owner or None,
        "project": project["name"] if project else None,
        "project_admins": _admin_names(project),
        "support_contact": contact(),
    }


def _admin_names(project: Any) -> list[str]:
    from sudoo import accounts
    from sudoo.projects import notices

    if not project:
        return []
    return sorted(accounts.display_name(user, account) for user, account in notices.admins(project))


def scrub(text: str) -> str:
    return EMAIL_RE.sub("(address)", text)


def _versions(name: str) -> str:
    from sudoo import panel_updates
    from sudoo.instances import stages, store
    from sudoo.repos import gitrepo

    env = store.read_env(name)
    commit = gitrepo.commit(store.addons_dir(name)) if store.addons_dir(name).exists() else None
    lines = [
        f"Instance: {name}",
        f"Stage: {stages.of(env)}",
        f"Odoo: {env.get('ODOO_VERSION', '?')} {env.get('EDITION', 'community')}",
        f"Branch: {env.get('GIT_BRANCH') or '(none)'}",
        f"Commit: {(commit or {}).get('sha') or '(unknown)'}",
        f"Panel: {panel_updates.current_version()}",
    ]
    return "\n".join(lines)


def _changes(name: str) -> str:
    from sudoo.storage import storage

    found = storage().logs(limit=CHANGES_KEPT, instance=name)
    lines = []
    for entry in found:
        when = datetime.fromtimestamp(float(entry.get("ts") or entry.get("at") or 0), settings.zone)
        detail = f" ({entry['detail']})" if entry.get("detail") else ""
        ok = "" if entry.get("ok", True) else " [failed]"
        lines.append(f"{when:%Y-%m-%d %H:%M} {entry.get('user') or '?'}: {entry.get('event')}{detail}{ok}")
    return scrub("\n".join(lines) or "(nothing recorded)")


def _logs(name: str) -> str:
    from sudoo.instances import odoo

    return scrub(odoo.recent_log(name, settings.support_bundle_log_lines) or "(no log lines)")


def build(name: str, parts: list[str]) -> dict[str, str]:
    """{part: text} of the chosen parts, in the order of PARTS."""
    makers = {"versions": _versions, "changes": _changes, "logs": _logs}
    return {part: makers[part](name) for part in PARTS if part in parts}


def text(name: str, bundle: dict[str, str]) -> str:
    stamp = datetime.fromtimestamp(time.time(), settings.zone).strftime("%Y-%m-%d %H:%M")
    sections = [f"Support bundle of {name}, {stamp} {settings.timezone}"]
    titles = {"versions": "Versions", "changes": "Recent changes", "logs": "Recent log lines"}
    sections += [f"== {titles[part]} ==\n{content}" for part, content in bundle.items()]
    return "\n\n".join(sections) + "\n"


def send(name: str, parts: list[str], sender: str) -> None:
    """Send the bundle to SUPPORT_BUNDLE_EMAIL; raises MailError."""
    from sudoo import mail
    from sudoo.instances import stages, store

    bundle = build(name, parts)
    attachment = mail.Attachment(f"support-{name}.txt", "text/plain", text(name, bundle).encode())
    mail.send_with_attachments(
        settings.support_bundle_email,
        "support_bundle",
        [attachment],
        sender=sender,
        instance=name,
        stage=stages.of(store.read_env(name)),
        parts=", ".join(bundle),
    )
