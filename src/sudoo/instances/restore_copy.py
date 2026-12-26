"""Restore to a new instance: a backup goes into a new instance, never into the instance it was taken from.

The new instance is created the usual way (planning.build, operations.create with "from_backup"): the same limits,
capacity checks, audit log and neutralising of another instance's data. This module owns what is particular to it:

    the name     RESTORE_TO_NEW_NAME (<instance>-restored-<YYMMDD>), "-2"... when it is taken, unless the person
                 gives one
    the branches the instance's own branch first, then the project's branches of the stages RESTORE_TO_NEW_STAGES
                 names (development and staging), each with whether its Odoo version is of the backup's series
    the record   FROM_BACKUP, FROM_BACKUP_INSTANCE and FROM_BACKUP_AT in the new instance's .env (operations.create),
                 shown on its page (from_backup())

RESTORE_TO_NEW_INSTANCE switches the offer off. Who may do it (web/v1/restore_copy.py): instances.restore on the
instance, instances.create and instances.restore in the target branch (in a production branch: the right to restore
production), and backups.manage for a backup that is not the instance's own.
"""

from __future__ import annotations

import time
from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any

from sudoo.config import settings
from sudoo.instances import backups, naming
from sudoo.instances.stages import PRODUCTION

ENV_FILE = "FROM_BACKUP"
ENV_INSTANCE = "FROM_BACKUP_INSTANCE"
ENV_AT = "FROM_BACKUP_AT"


def suggested_name(instance: str, now: float | None = None) -> str:
    """RESTORE_TO_NEW_NAME ("{instance}-restored-{date}"), {date} written with RESTORE_TO_NEW_DATE_FORMAT in TIMEZONE,
    with "-2", "-3"... when an instance has that name already. The instance's part is shortened (on a whole word where
    it can) so the whole fits a panel name and keeps the rest of the pattern."""
    pattern = settings.restore_to_new_name
    date = datetime.fromtimestamp(time.time() if now is None else now, settings.zone).strftime(
        settings.restore_to_new_date_format
    )
    for counter in range(1, 100):
        unique = f"-{counter}" if counter > 1 else ""
        rest = len(pattern.replace("{instance}", "").replace("{date}", date)) + len(unique)
        part = naming.shorten(instance, max(0, naming.NAME_MAX - rest)) if "{instance}" in pattern else ""
        name = naming.slug(pattern.replace("{instance}", part).replace("{date}", date) + unique)[: naming.NAME_MAX]
        name = name.strip("-") or "odoo"
        if not naming.taken(name):
            return name
    return name


def target_stages() -> set[str]:
    """The stages of the project's other branches a restored copy may go to (RESTORE_TO_NEW_STAGES)."""
    return {part for part in settings.restore_to_new_stages.split(",") if part}


def branches(
    project: Mapping[str, Any], current: str, known: Iterable[str], version: str, grouped: Mapping[str, list[str]]
) -> list[dict[str, Any]]:
    """The branches a restored copy of an instance of `current` may go to: `current` first (whatever its stage),
    then the project's other branches among `known` whose stage RESTORE_TO_NEW_STAGES names, by name. Each says its stage, and why
    it cannot take the backup (`problem`: the branch runs another Odoo series), or None. The copy runs the Odoo
    version of the instance it comes from (`version`) wherever it goes."""
    from sudoo import projects  # late: projects/ uses the instances package

    wanted = backups.series(version)
    allowed = target_stages()
    found = []
    for name in [current, *sorted(set(known) - {current})]:
        stage = projects.branch_stage(project, name, grouped.get(name, []))
        if name != current and stage not in allowed:
            continue
        own = projects.branch_version(project, name) or version
        problem = (
            None
            if name == current or backups.series(own) == wanted
            else f"{name} runs Odoo {own}; this backup is of Odoo {wanted}."
        )
        found.append({"name": name, "stage": stage, "problem": problem})
    return found


def keep_refusal(
    file: str, instance: str, name: str, project: Mapping[str, Any] | None, stage: str
) -> tuple[str, str] | None:
    """Why the new instance `name` (`project`: the one it goes to, None for none yet) may not keep the data of the backup
    `file` of `instance` as it is, with e-mail and scheduled actions on: (a code, a sentence for people); None when it
    may (RECREATE_KEEP_DATA). Only an instance that brings back the one the backup was taken from: the same name and,
    where the backup recorded it, the same project. Never where copies are masked, nor production's data outside
    production. Who may do it is the caller's to check."""
    from sudoo.instances import masking

    if not settings.recreate_keep_data:
        return "off", "Keeping the data as it is, is switched off on this panel (RECREATE_KEEP_DATA)."
    if name != instance:
        if naming.taken(instance):
            return "exists", f"{instance} still exists: only an instance that brings back a deleted one keeps its data."
        return "name", f"Only a new instance with the name {instance} can keep the data of its backup as it is."
    recorded = (backups.scope(file) or ("", ""))[0]
    if recorded and recorded != (project or {}).get("id"):
        return "project", f"Only a new instance in the project that {instance} was in can keep the data as it is."
    if stage != PRODUCTION and (backups.stage(file) or PRODUCTION) == PRODUCTION:
        return "stage", f"{instance} was a production instance: only a production instance can keep its data as it is."
    if stage != PRODUCTION and masking.option_of(project):
        return "masked", "Personal data is masked in this project's staging and development instances."
    return None


def keep_rights_refusal(
    who: Mapping[str, Any], file: str, project: Mapping[str, Any] | None, branch: str
) -> tuple[int, str] | None:
    """Why `who` may not bring back the data of the backup `file` as it is into `project` (None: none yet): (status,
    message), None when they may. It needs instances.restore in the stage the backup's instance had, which counts as
    production when the backup does not say it."""
    from sudoo.projects import access

    if project is None:
        return access.refusal(who, "instances.restore", None)
    then, scope = backups.stage(file), backups.scope(file)
    source = (scope[1] if scope else "") or branch
    judged = access.stage_of_backup(project, source, then) if then else PRODUCTION
    return access.refusal(who, "instances.restore", project, source, stage=judged)


def record(source: Mapping[str, Any]) -> dict[str, str]:
    """What a new instance started from backup `source` keeps in its .env."""
    return {ENV_FILE: source["file"], ENV_INSTANCE: source["instance"], ENV_AT: str(int(float(source["created"])))}


def from_backup(env: Mapping[str, str]) -> dict[str, Any] | None:
    """The backup an instance was started from, as its .env recorded it: {"file", "instance", "taken_at"} (a Unix
    time), or None."""
    file = env.get(ENV_FILE)
    if not file:
        return None
    try:
        taken = float(env.get(ENV_AT) or "")
    except ValueError:
        taken = None
    return {"file": file, "instance": env.get(ENV_INSTANCE) or None, "taken_at": taken}
