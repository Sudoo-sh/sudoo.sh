"""How often instances are backed up automatically: daily at a time, or every N hours, per stage on the server and
layered per project and branch (layered.py).

    schedule    "daily" or every "12h", "8h", "6h", "4h", "3h", "2h", "1h" (ORDER, from the least to the most often).
                The server's value is the stage's BACKUP_SCHEDULE_PRODUCTION / _STAGING / _DEVELOPMENT ("daily" by
                default: today's behaviour); a project and then a branch may choose a value of their own, but only one
                that backs up at least as often as the level above (each level binds the levels below it: a less
                frequent value is ignored, and refused when it is written).
    daily time  the stage's BACKUP_TIME_PRODUCTION / _STAGING / _DEVELOPMENT, or DAILY_BACKUP_TIME when it is empty,
                in TIMEZONE. The daily backup runs then, whatever the schedule (production's daily floor stays: it is
                backed up every day, used or not). Every N hours counts from that time: with 00:00 and "6h" the slots
                are 00:00, 06:00, 12:00 and 18:00.

Hourly backups (kind "hourly") are taken for an instance used since its newest hourly or daily backup, once per slot,
and only where automatic backups are on for its stage (production always; the others while DAILY_BACKUPS is on, and
for staging STAGING_DAILY_BACKUPS). A slot is never caught up twice: when a backup newer than the slot exists (the
daily one included) nothing more is due, also after the panel restarted. A backup already running is never started
twice (one job per instance, jobs.busy). Each instance keeps its newest BACKUP_KEEP_HOURLY hourly backups.

Stored in the project's document: project["backup_schedule"] = {"schedule", "changed_by", "changed_at"} and
project["branches"][branch]["backup_schedule"] the same.
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any

from sudoo import layered, projects
from sudoo.config import settings
from sudoo.instances import backups, stages

DAILY = "daily"
ORDER = (DAILY, "12h", "8h", "6h", "4h", "3h", "2h", "1h")
"""The schedules from the least to the most often."""
KEY = "backup_schedule"
_LOCKS = {"server": True, "project": True}  # a level below may only back up more often


def hours(schedule: str) -> int | None:
    """Every how many hours a schedule backs up; None for "daily"."""
    return None if schedule == DAILY else int(schedule.removesuffix("h"))


def clean(value: Any) -> str | None:
    """A schedule as sent: None or "" inherit; otherwise one of ORDER. Raises ValueError with a sentence for people."""
    if value is None or value == "":
        return None
    if not isinstance(value, str) or value not in ORDER:
        raise ValueError(f"schedule: one of {', '.join(ORDER)}, or null to inherit.")
    return value


def daily_time(stage: str) -> str:
    """When the stage's daily backup runs (HH:MM in TIMEZONE)."""
    return str(getattr(settings, f"backup_time_{stage}", "") or settings.daily_backup_time)


def server_value(stage: str) -> str:
    return str(getattr(settings, f"backup_schedule_{stage}", DAILY) or DAILY)


def slot(schedule: str, at: str, now: float | None = None) -> float:
    """The latest time a backup of this schedule was due: the daily time today (or yesterday while it is ahead), or for
    every N hours the latest of the slots counted from the daily time."""
    current = datetime.fromtimestamp(time.time() if now is None else now, settings.zone)
    hour, minute = (int(part) for part in at.split(":"))
    found = current.replace(hour=hour, minute=minute, second=0, microsecond=0)
    step = timedelta(hours=hours(schedule) or 24)
    while found > current:
        found -= step
    while found + step <= current:
        found += step
    return found.timestamp()


def own(project: Mapping[str, Any], branch: str | None = None) -> str | None:
    """The level's own schedule (None: it inherits)."""
    if branch:
        found = ((project.get("branches") or {}).get(branch) or {}).get(KEY) or {}
    else:
        found = project.get(KEY) or {}
    return found.get("schedule") or None


def _levels(stage: str, project: Mapping[str, Any] | None, branch: str | None) -> list[tuple[str, str | None]]:
    levels: list[tuple[str, str | None]] = [("server", server_value(stage))]
    if project is not None:
        levels.append(("project", own(project)))
        if branch:
            levels.append(("branch", own(project, branch)))
    return levels


def effective(stage: str, project: Mapping[str, Any] | None, branch: str | None = None) -> layered.Resolved:
    """The schedule that applies to an instance of `stage` in `project` and `branch`, and the level it comes from."""
    return layered.resolve(_levels(stage, project, branch), _LOCKS, ORDER)


def bound_for(project: Mapping[str, Any] | None, level: str, stage: str) -> layered.Resolved:
    """The bound on `level` ("project" or "branch") from the levels above it (its floor); its own value is left out."""
    if level == "project" or project is None:
        return layered.resolve(_levels(stage, None, None), _LOCKS, ORDER)
    return layered.resolve(_levels(stage, project, None), _LOCKS, ORDER)


def change(project_id: str, branch: str | None, value: str | None, user: str) -> None:
    """Set the project's (or the branch's) own schedule; None inherits. The value must be cleaned already."""

    def update(project: dict[str, Any]) -> dict[str, Any]:
        entry = {"changed_by": user, "changed_at": int(time.time()), **({"schedule": value} if value else {})}
        if not branch:
            project[KEY] = entry
            return project
        found = dict(project.get("branches") or {})
        found[branch] = {**(found.get(branch) or {}), KEY: entry}
        project["branches"] = found
        return project

    projects.change(project_id, update)


def changed(project: Mapping[str, Any], branch: str | None = None) -> tuple[str | None, int | None]:
    """Who changed the level last, and when."""
    found = (((project.get("branches") or {}).get(branch) or {}).get(KEY) or {}) if branch else (project.get(KEY) or {})
    return found.get("changed_by"), found.get("changed_at")


def automatic(env: Mapping[str, str]) -> bool:
    """Whether automatic backups are on for the instance's stage (production: always)."""
    if stages.is_production(env):
        return True
    return settings.daily_backups and (stages.of(env) != stages.STAGING or settings.staging_daily_backups)


def for_instance(name: str, env: Mapping[str, str]) -> layered.Resolved:
    from sudoo.projects import access

    project, branch = access.scope_of_instance(name)
    return effective(stages.of(env), project, branch)


def hourly_slot_due(name: str, env: Mapping[str, str], now: float | None = None) -> float | None:
    """The slot an hourly backup of the instance is due for, or None: its schedule is every N hours, automatic backups
    are on for its stage, it was used since its newest hourly or daily backup, and none was taken since the slot."""
    from sudoo.core.state import STATE

    schedule = for_instance(name, env).value
    if hours(schedule) is None or not automatic(env):
        return None
    due = slot(schedule, daily_time(stages.of(env)), now)
    newest = next(iter(backups.own_backups(name, ("hourly", "daily"))), None)
    newest_at = float(newest["created"]) if newest else 0.0
    used = STATE.get(name).get("last_visit")
    if used is None or float(used) <= newest_at or newest_at >= due:
        return None
    return due


def describe(name: str) -> dict[str, Any]:
    """What the Backups tab says about the instance's automatic backups."""
    from sudoo.instances import store

    env = store.read_env(name)
    found = for_instance(name, env)
    return {
        "schedule": found.value,
        "every_hours": hours(found.value),
        "daily_time": daily_time(stages.of(env)),
        "timezone": settings.timezone,
        "source": found.source,
        "automatic": automatic(env),
        "production": stages.is_production(env),
        "keep_hourly": settings.backup_keep_hourly,
    }
