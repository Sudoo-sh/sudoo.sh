"""Local backup retention (Task 103): old backups in BACKUPS_DIR are deleted by a keep policy, never the newest good one.

The kept state of an undone update (a manual backup marked as such, undone_state.py) goes after UPDATE_KEEP_UNDONE_DAYS
(30; 0: only by hand), whether retention is on or off. It stays while it may not be deleted by hand either
(backup_protection.refusal: the newest backup of its instance).

The rest is off by default (BACKUP_RETENTION): until an admin turns it on, nothing else is deleted, as before, and each
instance keeps only its latest daily backup (backups.create). When on, a job deletes:

    daily                                what the keep policy does not keep (keep()): for each instance, the newest
                                         daily backup of each of the BACKUP_KEEP_DAILY (7) most recent days that have
                                         one, of each of the BACKUP_KEEP_WEEKLY (4) most recent weeks (starting on
                                         BACKUP_KEEP_WEEK_START, Monday) and of each of the BACKUP_KEEP_MONTHLY (3) most recent months; days,
                                         weeks and months are counted in TIMEZONE. A day, week or month without a
                                         backup (the instance was not used) does not count, so an instance left alone
                                         keeps its backups.
    before-upgrade                       older than BACKUP_KEEP_BEFORE_UPGRADE_DAYS when it is above 0 (default 0: the
                                         days of the next line, as before)
    manual, deletion                     older than BACKUP_KEEP_MANUAL_DAYS          (default 30)
    before-update, before-repair, staging-copy, before-upgrade
                                         older than BACKUP_KEEP_DAYS_PRODUCTION (14) for a production instance,
                                         BACKUP_KEEP_DAYS_OTHER (7) for the others

BACKUP_KEEP_DAYS_PRODUCTION and BACKUP_KEEP_DAYS_OTHER counted the days daily backups were kept before the keep
policy: when BACKUP_KEEP_DAILY is not set (in .env or the panel) and the stage's older setting is, that number of
daily backups is kept for that stage (one a day). BACKUP_KEEP_DAILY, once set, wins.

Never deleted: the newest good backup (manual, daily or deletion, a readable zip file) of each instance, however old;
the before-restore and before-rollback safety copies (ROLLBACK_HOURS ends those, background.py); the before-update
backups an instance keeps for a restore by hand after an automatic rollback failed. Nothing is deleted while any job
runs (a restore may be reading a file). Running it again deletes nothing more; each deletion is audit-logged.
Off-site copies have their own rules (OFFSITE_KEEP_*) and are not touched.
"""

from __future__ import annotations

import time
import zipfile
from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Any

from sudoo.config import settings
from sudoo.core import audit, jobs
from sudoo.core.state import STATE
from sudoo.instances import backup_protection, backups, stages, store

DAY = 86400
_MANUAL_KINDS = ("manual", "deletion")
_BY_STAGE_KINDS = ("before-update", "before-repair", "staging-copy", "before-upgrade")
_POLICY_KIND = "daily"
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def _good(backup: dict[str, Any]) -> bool:
    try:
        return zipfile.is_zipfile(settings.backups_dir / backup["file"])
    except OSError:
        return False


def _production(name: str) -> bool:
    return store.exists(name) and stages.is_production(store.read_env(name))


def counts(production: bool) -> dict[str, int]:
    """How many daily, weekly and monthly backups an instance of that stage keeps: BACKUP_KEEP_DAILY, else an older
    BACKUP_KEEP_DAYS_PRODUCTION / _OTHER that was set (one daily backup a day), else BACKUP_KEEP_DAILY's default."""
    given = settings.model_fields_set
    older = "backup_keep_days_production" if production else "backup_keep_days_other"
    daily = settings.backup_keep_daily
    if "backup_keep_daily" not in given and older in given:
        daily = int(getattr(settings, older))
    return {"daily": daily, "weekly": settings.backup_keep_weekly, "monthly": settings.backup_keep_monthly}


def policy() -> dict[str, Any]:
    """The rules as the Backups page tells them: whether retention is on, what the keep policy keeps per stage, and
    the rules of the other kinds."""
    return {
        "retention": settings.backup_retention,
        "production": counts(True),
        "other": counts(False),
        "manual_days": settings.backup_keep_manual_days,
        "safety_days": {"production": settings.backup_keep_days_production, "other": settings.backup_keep_days_other},
        "before_upgrade_days": settings.backup_keep_before_upgrade_days,
        "week_start": settings.backup_keep_week_start,
    }


def keep(found: Iterable[dict[str, Any]], daily: int, weekly: int, monthly: int) -> set[str]:
    """The files the keep policy keeps among one instance's daily backups: the newest of each of the `daily` most
    recent days that have one, of the `weekly` most recent weeks and of the `monthly` most recent months (TIMEZONE)."""
    zone = settings.zone
    first = WEEKDAYS.index(settings.backup_keep_week_start)
    newest_first = sorted(found, key=lambda b: b["created"], reverse=True)
    kept: set[str] = set()
    for limit, period in (
        (daily, lambda at: at.date().isoformat()),
        (weekly, lambda at: (at.date() - timedelta(days=(at.weekday() - first) % 7)).isoformat()),
        (monthly, lambda at: f"{at.year}-{at.month:02d}"),
    ):
        seen: set[str] = set()
        for backup in newest_first:
            if len(seen) >= limit:
                break
            key = period(datetime.fromtimestamp(float(backup["created"]), zone))
            if key not in seen:  # the first one met is the newest of its period
                seen.add(key)
                kept.add(backup["file"])
    return kept


def _undone(backup: dict[str, Any]) -> bool:
    return backup["kind"] == "manual" and backups.undone(backup["file"])


def days_for(backup: dict[str, Any]) -> float | None:
    """How many days this backup is kept, or None when retention never deletes it by age (daily backups follow the
    keep policy; the safety copies end with ROLLBACK_HOURS)."""
    if _undone(backup):
        return float(settings.update_keep_undone_days) or None
    if backup["kind"] in _MANUAL_KINDS:
        return float(settings.backup_keep_manual_days)
    if backup["kind"] == "before-upgrade" and settings.backup_keep_before_upgrade_days > 0:
        return float(settings.backup_keep_before_upgrade_days)
    if backup["kind"] in _BY_STAGE_KINDS:
        production = _production(backup["instance"])
        return float(settings.backup_keep_days_production if production else settings.backup_keep_days_other)
    return None


def plan(now: float | None = None) -> list[dict[str, Any]]:
    """The backups retention would delete now, oldest first; while it is off, only kept states of undone updates."""
    now = time.time() if now is None else now
    everything = backups.all_backups()
    protected = backup_protection.newest(everything)
    newest_good: dict[str, str] = {}
    for backup in everything:  # newest first
        if (
            backup["kind"] in backups.RESTORABLE
            and backup["instance"] not in newest_good
            and not backups.undone(backup["file"])  # the state of an undone update is no replacement for a good one
            and _good(backup)
        ):
            newest_good[backup["instance"]] = backup["file"]
    by_policy: set[str] = set()
    dailies: dict[str, list[dict[str, Any]]] = {}
    for backup in everything:
        if backup["kind"] == _POLICY_KIND:
            dailies.setdefault(backup["instance"], []).append(backup)
    for name, found in dailies.items():
        by_policy |= keep(found, **counts(_production(name)))
    doomed = []
    for backup in everything:
        undone = _undone(backup)
        if undone and backup_protection.refusal(backup, protected, now):
            continue
        if not undone and not settings.backup_retention:
            continue
        if backup["kind"] == _POLICY_KIND:
            if backup["file"] in by_policy:
                continue
        else:
            days = days_for(backup)
            if days is None or backup["created"] > now - days * DAY:
                continue
        if newest_good.get(backup["instance"]) == backup["file"]:
            continue
        if (undone or backup["kind"] == "before-update") and backup["file"] in set(
            STATE.get(backup["instance"]).get("keep_backups") or ()
        ):
            continue
        doomed.append(backup)
    return sorted(doomed, key=lambda b: b["created"])


def run(now: float | None = None) -> list[str]:
    """Delete what plan() lists, unless a job is running; return the deleted file names."""
    if jobs.any_unfinished() or any(jobs.busy(name) for name in store.names()):
        return []
    deleted: list[str] = []
    for backup in plan(now):
        if jobs.any_unfinished():  # started meanwhile: it may read the next one
            break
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
