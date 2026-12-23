"""Backups that may not be deleted by hand (DELETE /api/v1/backups/<file>, and the same for off-site copies), and
which ones belong to a production instance.

    newest      the newest backup of each instance and database, and the newest of those "Restore the latest backup"
                chooses from (backups.RESTORABLE): never deleted by hand, also once the instance is deleted (it may be
                all that is left of its data); it can go once a newer backup exists
    too new     a backup younger than BACKUP_DELETE_PROTECT_HOURS (default 24; 0: no age protection)

A backup of a production instance (one that exists now and is in production) can be deleted only with
"confirm_production": true and a fresh "Confirm it's you" check of the session (web/v1/backups.py). The panel's own
retention (backup_retention.py, backup_storage.expire, hourly and safety backups) does not go through here; it keeps
the newest backup of each instance on its own.
"""

from __future__ import annotations

import time
from collections.abc import Iterable, Mapping
from typing import Any

from sudoo.config import settings
from sudoo.instances import backups, stages, store

NEWEST = "backup_newest"
TOO_NEW = "backup_too_new"


def newest(found: Iterable[Mapping[str, Any]]) -> set[str]:
    """The files of `found` that are the newest of their instance and database: of any kind, and of the kinds a
    restore of the latest backup chooses from."""
    kept: dict[tuple[str, str, bool], tuple[float, str, str]] = {}
    for backup in found:
        rank = (float(backup["created"]), str(backup.get("stamp", "")), str(backup["file"]))
        keys = [(str(backup["instance"]), str(backup["db"]), False)]
        if backup.get("kind", "manual") in backups.RESTORABLE and not backups.undone(str(backup["file"])):
            keys.append((str(backup["instance"]), str(backup["db"]), True))
        for key in keys:
            if key not in kept or rank > kept[key]:
                kept[key] = rank
    return {file for _, _, file in kept.values()}


def refusal(backup: Mapping[str, Any], newest_files: set[str], now: float | None = None) -> dict[str, Any] | None:
    """Why `backup` may not be deleted by hand ({"code", "detail", ...}, the problem details of a 409), or None."""
    if backup["file"] in newest_files:
        return {
            "code": NEWEST,
            "detail": f"This is the newest backup of {backup['instance']}: it cannot be deleted by hand. It can be "
            "deleted once a newer backup exists.",
        }
    hours = float(settings.backup_delete_protect_hours)
    now = time.time() if now is None else now
    until = float(backup["created"]) + hours * 3600
    if hours > 0 and now < until:
        shown = f"{hours:g}"
        return {
            "code": TOO_NEW,
            "detail": f"This backup is younger than {shown} hours: it can be deleted from "
            f"{time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime(until))} (Settings, Backups: Protect new backups "
            "from deletion).",
            "hours": hours if hours != int(hours) else int(hours),
            "deletable_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(until)),
        }
    return None


def production(instance: str) -> bool:
    """Whether `instance` exists now and is a production instance."""
    return store.exists(instance) and stages.is_production(store.read_env(instance))
