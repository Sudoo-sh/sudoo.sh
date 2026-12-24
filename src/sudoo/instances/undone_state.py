"""What an instance holds when a change is undone after the application ran on the new version.

An update that upgrades modules, a production branch switch, a change of products or a rehearsed upgrade may fail after
the application was started on the new version: it did not answer in time, but scheduled actions ran and visitors may
have written. Putting the backup from before the change back would lose that. So it is stopped first, always, and with
UPDATE_KEEP_UNDONE_STATE (on by default) what the instance holds is saved in a backup of its own. It is a manual backup
with a comment, marked as undone (backups.undone): nothing restores it unless someone chooses it, and it is deleted after
UPDATE_KEEP_UNDONE_DAYS (backup_retention.py). Undoing the change never depends on it: without room on the disk, or when
it fails, the job warns and goes on.

One backup for each failure: an automatic update does not try a commit again whose update was undone
(operations.update_code, built_code.update).
"""

from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

from sudoo import engines, frameworks
from sudoo.config import settings
from sudoo.core.jobs import Job, JobError
from sudoo.instances import backups, restore_preview


def stop(job: Job, name: str) -> bool:
    """Stop the application as the first thing of an undo. False when that failed: the caller stops it again before the
    restore, which must not run beside it."""
    title, framework = frameworks.title_of(name), frameworks.of(name)
    # one built from apps writes from several services, and its backup starts what it needs; others keep their database
    services = () if framework.built_image else framework.manifest.services[:1]
    job.step(f"Stopping {title}")
    try:
        engines.of(name).stop(job, name, *services)
    except Exception as error:  # noqa: BLE001 - tried again before the restore
        job.write(f"{title} could not be stopped yet: {error}\n")
        return False
    return True


def keep(job: Job, name: str, restoring: list[Path], change: str, target: str = "") -> str:
    """Save what the instance holds now, before `restoring` (the backups from before the change) is put back and before
    its code changes back. `change`: "update", "switch", ...; `target`: what it went to. Returns the sentence for the
    job's message, or "" when nothing was kept. Never raises."""
    if not settings.update_keep_undone_state:
        return ""
    job.step("Backing up the database and files")
    try:
        if short := restore_preview.no_room_to_keep(name, restoring):
            raise JobError(short)
        comment = f"After the {change}{f' to {target}' if target else ''}, before it was undone"
        saved = backups.create(job, name, "manual", comment=comment, undone=True)
    except Exception as error:  # noqa: BLE001 - the instance is put back all the same
        job.note(
            f"Records written after the {change} could not be kept in a backup ({error}). The instance is put back "
            "without them.",
            "warning",
        )
        return ""
    files = ", ".join(path.name for path in saved)
    if days := settings.update_keep_undone_days:
        until = datetime.fromtimestamp(time.time() + days * 86400, settings.zone)
        files += f", kept until {until:%Y-%m-%d}"
    return f" Records written after the {change} are in the backup {files}. They do not come back by themselves."
