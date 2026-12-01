"""Local backup retention (Task 103): old backups in BACKUPS_DIR are deleted by age, never the newest good one.

Off by default (BACKUP_RETENTION): until an admin turns it on, nothing is deleted, as before. When on, a job deletes
what is older than:

    manual, deletion                     BACKUP_KEEP_MANUAL_DAYS          (default 30)
    daily, before-update, before-repair, staging-copy, before-upgrade
                                         BACKUP_KEEP_DAYS_PRODUCTION (14) for a production instance,
                                         BACKUP_KEEP_DAYS_OTHER (7) for the others

Never deleted: the newest good backup (manual, daily or deletion, a readable zip file) of each instance, however old;
the before-restore and before-rollback safety copies (ROLLBACK_HOURS ends those, background.py); the before-update
backups an instance keeps for a restore by hand after an automatic rollback failed. Nothing is deleted while any job
runs (a restore may be reading a file). Running it again deletes nothing more; each deletion is audit-logged.
Off-site copies have their own rules (OFFSITE_KEEP_*) and are not touched.
"""

from __future__ import annotations

import time
import zipfile
from typing import Any

from sudoo.config import settings
from sudoo.core import audit, jobs
from sudoo.core.state import STATE
from sudoo.instances import backups, stages, store

DAY = 86400
_MANUAL_KINDS = ("manual", "deletion")
_BY_STAGE_KINDS = ("daily", "before-update", "before-repair", "staging-copy", "before-upgrade")


def _good(backup: dict[str, Any]) -> bool:
    try:
        return zipfile.is_zipfile(settings.backups_dir / backup["file"])
    except OSError:
        return False


def days_for(backup: dict[str, Any]) -> float | None:
    """How many days this backup is kept, or None when retention never deletes its kind."""
    if backup["kind"] in _MANUAL_KINDS:
        return float(settings.backup_keep_manual_days)
    if backup["kind"] in _BY_STAGE_KINDS:
        name = backup["instance"]
        production = store.exists(name) and stages.is_production(store.read_env(name))
        return float(settings.backup_keep_days_production if production else settings.backup_keep_days_other)
    return None  # the safety copies: ROLLBACK_HOURS


def plan(now: float | None = None) -> list[dict[str, Any]]:
    """The backups retention would delete now, oldest first."""
    now = time.time() if now is None else now
    everything = backups.all_backups()
    newest_good: dict[str, str] = {}
    for backup in everything:  # newest first
        if backup["kind"] in backups.RESTORABLE and backup["instance"] not in newest_good and _good(backup):
            newest_good[backup["instance"]] = backup["file"]
    doomed = []
    for backup in everything:
        days = days_for(backup)
        if days is None or backup["created"] > now - days * DAY:
            continue
        if newest_good.get(backup["instance"]) == backup["file"]:
            continue
        if backup["kind"] == "before-update" and backup["file"] in set(
            STATE.get(backup["instance"]).get("keep_backups") or ()
        ):
            continue
        doomed.append(backup)
    return sorted(doomed, key=lambda b: b["created"])


def run(now: float | None = None) -> list[str]:
    """Delete what plan() lists, unless retention is off or a job is running; return the deleted file names."""
    if not settings.backup_retention:
        return []
    if jobs.any_unfinished() or any(jobs.busy(name) for name in store.names()):
        return []
    deleted: list[str] = []
    for backup in plan(now):
        path = settings.backups_dir / backup["file"]
        if not path.exists():
            continue
        path.unlink(missing_ok=True)
        deleted.append(backup["file"])
        audit.record(
            "panel", None, "backup deleted by retention", backup["instance"],
            detail=f"{backup['file']} ({backup['kind']}, {backup['size']} bytes)",
        )  # fmt: skip
    return deleted


RETENTION_CHECK_SECONDS = 3600


def run_forever() -> None:
    """Every hour (idempotent: a second run deletes nothing more)."""
    while True:
        time.sleep(RETENTION_CHECK_SECONDS)
        try:
            run()
        except Exception as error:  # noqa: BLE001 - one bad round must not end the job
            print(f"backup retention: {error!r}", flush=True)
