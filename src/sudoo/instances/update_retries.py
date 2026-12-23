"""When an automatic update that failed is tried again.

An update whose code does not work (its upgrade failed, Odoo did not answer) is not tried again: only a newer commit or
a person starts it. Two failures say nothing about the code, so the same commit is tried again, by the regular check for
new commits (triggers/polling.py):

    downloading the code    the connection was down for a moment. Odoo was not stopped, so there is no last try: at the
                            next check, then with growing pauses, at most LONGEST_PAUSE
    the backup              it comes after Odoo stopped, so each try takes the site away: UPDATE_BACKUP_RETRY_TIMES
                            tries more (3), UPDATE_BACKUP_RETRY_MINUTES (15) after the failure, each pause twice the one
                            before. The message of the last one says why and that nothing more is tried.

Kept in STATE "update_failed": "tries" (failures of this commit) and "next_try" (a time; None: not tried again).
"""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any

from sudoo.config import settings
from sudoo.core.state import STATE
from sudoo.instances import store

DOWNLOAD = "downloading the code"
BACKUP = ("stopping Odoo", "backing up the database")
LONGEST_PAUSE = 24 * 3600.0


def _checked(name: str) -> bool:
    """Whether the regular check for new commits looks at the instance: without it nobody would try again."""
    triggers = [part.strip() for part in settings.update_triggers.split(",")]
    return "polling" in triggers and store.read_env(name).get("AUTO_UPDATE") == "true"


def after_failure(name: str, target: str, stage: str) -> tuple[dict[str, Any], str]:
    """What STATE "update_failed" keeps about trying `target` again after it failed at `stage`, and the sentence for the
    job's message ("" when the failure is the code's)."""
    earlier = STATE.get(name).get("update_failed") or {}
    tries = 1 + (int(earlier.get("tries") or 0) if earlier.get("target") == target else 0)
    found: dict[str, Any] = {"tries": tries, "next_try": None}
    if not target or stage not in (DOWNLOAD, *BACKUP) or not _checked(name):
        return found, ""
    first = settings.update_backup_retry_minutes * 60
    if stage == DOWNLOAD:
        pause = min(LONGEST_PAUSE, first * 2.0 ** min(tries - 2, 20)) if tries > 1 else 0.0
    elif tries > settings.update_backup_retry_times:
        return found, f"This was try {tries} of this commit, the last one: it is not tried again automatically."
    else:
        pause = min(LONGEST_PAUSE, first * 2.0 ** min(tries - 1, 20))
    found["next_try"] = time.time() + pause
    if not pause:
        return found, "It is tried again at the next check for new code."
    at = datetime.fromtimestamp(found["next_try"], settings.zone)
    return found, f"It is tried again after {at:%Y-%m-%d %H:%M} ({settings.timezone})."


def settled(name: str, target: str) -> bool:
    """Whether an automatic update leaves `target` alone now: it failed before, and is not due to be tried again."""
    failed = STATE.get(name).get("update_failed") or {}
    if not target or failed.get("target") != target:
        return False
    due = failed.get("next_try")
    return due is None or time.time() < float(due)


def will_try(name: str, job_id: str | None = None) -> bool:
    """Whether the instance's failed update (`job_id`: only that job's) is tried again by itself."""
    failed = STATE.get(name).get("update_failed") or {}
    return failed.get("next_try") is not None and job_id in (None, failed.get("job"))
