"""Handoff: everything another team needs to take a project over, and handing it to another account.

The handoff pack (PROJECT_HANDOFF_EXPORT, on by default) is a zip archive:

    manifest.json    the project (name, repository, Odoo version and edition, owner), its branches with their stages
                     and instances, its options, the people with access and their roles, the latest backups of each
                     instance with their SHA-256 checksums, where the off-site copies go, and the recovery steps
    RECOVERY.md      the recovery steps in plain words
    signature.json   {"algorithm": "Ed25519", "public_key", "signature"}: manifest.json signed with this panel's
                     installation key (hub/client.py), so a reader can tell it was not changed since

It never holds passwords, keys, tokens, e-mail addresses or the backups themselves (they are listed with their
checksums and downloaded on their own). The full export (FULL_EXPORT) is one archive with every project's pack.

The project's owner is "owner" in the project (who created it until it is handed over). PROJECT_TRANSFER (on by
default) lets the owner, or an account that manages the project's access, hand it to another account that already
manages the project (projects.manage in it), after typing the project's name.
"""

from __future__ import annotations

import hashlib
import io
import json
import time
import zipfile
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from sudoo.config import settings

FORMAT = "sudoo-handoff/1"
BACKUPS_PER_INSTANCE = 3

OFFSITE_LOCATIONS: Callable[[], list[dict[str, Any]]] | None = None
"""Set by the off-site package: where off-site copies go, without credentials ([{"provider", "location"}])."""

RECOVERY_STEPS = [
    "Install Sudoo.sh on the new server (docs/ADMIN_GUIDE.md) and link the repository listed under project.",
    "Create the project from the same repository and give each branch the stage listed under branches.",
    "Copy the backup files listed under backups to the new server and check each file's SHA-256 against the list.",
    "Restore the production backup into the new production instance (Backups > Restore), then the others if needed.",
    "Give the people listed under people their roles again, and point the domains at the new server.",
    "Sign in to production, open a few recent documents and send a test e-mail before you announce the move.",
]

_CHECKSUMS: dict[tuple[str, float, int], str] = {}  # (file, mtime, size) -> SHA-256; backup files never change


def owner(project: Mapping[str, Any]) -> str:
    return str(project.get("owner") or project.get("created_by") or "")


def checksum(path: Any) -> str:
    facts = path.stat()
    key = (path.name, facts.st_mtime, facts.st_size)
    if key not in _CHECKSUMS:
        digest = hashlib.sha256()
        with path.open("rb") as raw:
            while chunk := raw.read(1 << 20):
                digest.update(chunk)
        _CHECKSUMS[key] = digest.hexdigest()
    return _CHECKSUMS[key]


def _backups(names: list[str]) -> list[dict[str, Any]]:
    from sudoo.instances import backups

    found = []
    for name in names:
        for backup in backups.own_backups(name)[:BACKUPS_PER_INSTANCE]:
            path = backups.path_of(backup["file"])
            if path is None:
                continue
            found.append({
                "instance": name,
                "file": backup["file"],
                "kind": backup["kind"],
                "created": backup["created"],
                "size": backup["size"],
                "sha256": checksum(path),
            })  # fmt: skip
    return found


def _offsite() -> dict[str, Any]:
    if not settings.offsite_backups:
        return {"enabled": False, "locations": []}
    locations = OFFSITE_LOCATIONS() if OFFSITE_LOCATIONS is not None else []
    return {"enabled": True, "provider": settings.offsite_provider, "locations": locations}


def manifest(
    project: Mapping[str, Any], now: float | None = None, user: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    """What the handoff pack says about `project` (to `user`: only the branches, instances and backups they may see;
    everything when `user` is None)."""
    from sudoo import panel_updates, projects
    from sudoo.instances import stages, store
    from sudoo.projects import access, people

    viewer = None if user is None or access.sees_everything(user) else user  # someone something may be hidden from
    names = [n for n in projects.instances(str(project["id"])) if store.exists(n)]
    if viewer is not None:
        names = [n for n in names if access.sees_instance(viewer, n)]
    grouped: dict[str, list[dict[str, Any]]] = {}
    for name in names:
        env = store.read_env(name)
        grouped.setdefault(env.get("GIT_BRANCH", ""), []).append({"name": name, "stage": stages.of(env),
                                                                   "odoo_version": env.get("ODOO_VERSION")})  # fmt: skip
    branch_names = sorted(set(project.get("branches") or {}) | set(grouped))
    if viewer is not None:
        branch_names = [b for b in branch_names if access.sees_branch(viewer, project, b)]
    return {
        "format": FORMAT,
        "generated_at": time.time() if now is None else now,
        "panel_version": panel_updates.current_version(),
        "project": {
            "id": project["id"],
            "name": project.get("name"),
            "repository": project.get("repository") or None,
            "repository_url": f"https://github.com/{project['repository']}" if project.get("repository") else None,
            "odoo_version": project.get("odoo_version"),
            "edition": project.get("edition"),
            "owner": owner(project) or None,
            "created_at": project.get("created_at"),
        },
        "branches": [
            {"name": b, "stage": projects.branch_stage(project, b), "instances": grouped.get(b, [])}
            for b in branch_names
        ],
        "options": projects.options(project),
        "people": [
            {"user": p["user"], "name": p["name"], "panel_role": p["panel_role"], "role": p["level"],
             "source": p["source"]}
            for p in people.of_project(project) if p["level"] != "none"
        ],  # fmt: skip
        "backups": _backups(names),
        "offsite": _offsite(),
        "recovery_steps": RECOVERY_STEPS,
    }


def _sign(data: bytes) -> dict[str, str]:
    from sudoo.hub import client, crypto

    found = client.identity()
    signature = crypto.b64url(found.key.sign(data))
    return {"algorithm": "Ed25519", "public_key": found.public_key, "signature": signature,
            "signed": "manifest.json"}  # fmt: skip


def verify(data: bytes, signed: Mapping[str, str]) -> bool:
    """Whether `signed` (signature.json) is a valid signature of `data` (manifest.json)."""
    from cryptography.exceptions import InvalidSignature

    from sudoo.hub import crypto

    try:
        key = crypto.public_key_from_b64url(signed["public_key"])
        key.verify(crypto.from_b64url(signed["signature"]), data)
    except (InvalidSignature, KeyError, ValueError, TypeError):
        return False
    return True


def _recovery_text(found: Mapping[str, Any]) -> str:
    lines = [f"# Recovering {found['project']['name']}", ""]
    lines += [f"{i}. {step}" for i, step in enumerate(found["recovery_steps"], 1)]
    lines += ["", "Backups (check each file's SHA-256 before you restore it):", ""]
    lines += [f"- {b['file']}  sha256 {b['sha256']}" for b in found["backups"]] or ["- none yet"]
    return "\n".join(lines) + "\n"


def _write(archive: zipfile.ZipFile, folder: str, project: Mapping[str, Any], user: Mapping[str, Any] | None) -> None:
    found = manifest(project, user=user)
    data = json.dumps(found, indent=2, sort_keys=True).encode()
    archive.writestr(f"{folder}manifest.json", data)
    archive.writestr(f"{folder}signature.json", json.dumps(_sign(data), indent=2))
    archive.writestr(f"{folder}RECOVERY.md", _recovery_text(found))


def pack(project: Mapping[str, Any], user: Mapping[str, Any] | None = None) -> bytes:
    """The handoff pack of one project (as `user` may see it)."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        _write(archive, "", project, user)
    return out.getvalue()


def full_export(found: Sequence[Mapping[str, Any]], user: Mapping[str, Any] | None = None) -> bytes:
    """One archive with the pack of each of these projects (as `user` may see them), each in a folder named by its
    id."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for project in found:
            _write(archive, f"{project['id']}/", project, user)
        archive.writestr("README.md", "# Full export\n\nOne folder per project, each with its handoff pack "
                                      "(manifest.json, signature.json, RECOVERY.md).\n")  # fmt: skip
    return out.getvalue()


def transfer(project_id: str, new_owner: str) -> str:
    """Hand the project to `new_owner`; returns the previous owner."""
    from sudoo import projects

    before: list[str] = []

    def change(doc: dict[str, Any]) -> dict[str, Any]:
        before.append(owner(doc))
        return {**doc, "owner": new_owner, "owner_since": time.time()}

    projects.change(project_id, change)
    return before[0] if before else ""
