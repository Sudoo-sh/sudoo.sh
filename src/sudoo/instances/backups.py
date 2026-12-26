"""Backups of instances, in Odoo's own backup format, kept in BACKUPS_DIR.

One zip file per database, named <instance>__<database>__<YYYYMMDD-HHMMSS>__<kind>.zip, containing what Odoo's
database manager produces and accepts under "Restore":

    dump.sql        the database, as SQL (pg_dump --no-owner)
    filestore/      attachments and images
    manifest.json   what the backup is (database, Odoo version, edition, and the instance it was taken from:
                    its name, INSTANCE_ID, project and branch; the commit its code was at, "revision", and the
                    comment given with a manual backup, "comment")

Kinds (files of earlier versions have no kind and count as "manual"):

    manual          "Back up now", and the state of an update that was undone (undone_state.py), which goes after
                    UPDATE_KEEP_UNDONE_DAYS (backup_retention.py); the others are kept until deleted by hand
    daily           once a day (DAILY_BACKUP_TIME in TIMEZONE) for each instance used since its last daily backup;
                    each instance keeps only its latest one (while BACKUP_RETENTION is on: those its keep policy
                    keeps, backup_retention.py), and they go when the instance is deleted
    hourly          every N hours (BACKUP_SCHEDULE_*, instances/backup_schedule.py) for each instance used since its
                    newest hourly or daily backup; each instance keeps its newest BACKUP_KEEP_HOURLY, and they go when
                    the instance is deleted
    deletion        taken before an instance is deleted; kept
    before-restore  the state an instance had before a restore; each instance keeps only its latest one, for
                    ROLLBACK_HOURS: while it exists the instance offers "Rollback" (see rollback_snapshot)
    before-rollback the state an instance had before a rollback; kept like before-restore, so a rollback can be
                    undone by hand, but never offered as a rollback itself (a rollback never replaces the snapshot
                    it restores)
    before-repair   taken before the panel recreated a database container that was changed by hand
                    (integrity.py); each instance keeps only its latest one
    before-update   taken before an update that changes the instance's code (operations.update_code, when
                    SAFE_UPDATES is on); put back automatically when the update fails after it may have changed the
                    database. Each instance keeps its newest BACKUPS_KEEP_BEFORE_UPDATE (3; 0: no limit) of each
                    database (prune_before_update); an older one goes only once it is older than
                    BACKUP_DELETE_PROTECT_HOURS and is not the instance's newest backup, and one kept for a manual
                    restore after an automatic rollback failed (STATE "keep_backups") stays
    staging-copy    taken from a production instance to build (or rebuild) a staging instance of its project from
                    its data (projects/staging.py); each production instance keeps only its latest one
    before-upgrade  taken before production is upgraded to a newer Odoo version (upgrades/), with Odoo stopped;
                    put back when the upgrade fails or is cancelled. Each instance keeps only its latest one

The database container is started for a backup if the instance is paused; the instance's state is not changed
otherwise. restore() puts a backup back: the database is replaced and so is the filestore. A backup can be put into
another instance (or a new one) of the same Odoo series: it is loaded under the target's database name and then
neutralised (neutralize()), so the copy sends no e-mail and runs no scheduled actions of the original.

A backup is an instance's own only when it was taken from that very instance (belongs_to), not from an earlier,
deleted instance of the same name: the file name gives the instance's name, the manifest its INSTANCE_ID.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
import time
import uuid
import zipfile
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import IO, Any, cast

from sudoo import engines, frameworks
from sudoo.config import settings
from sudoo.core.cache import FileMemo
from sudoo.core.jobs import Job, JobError
from sudoo.core.shell import capture
from sudoo.core.state import STATE
from sudoo.instances import integrity, odoo, stages, store

FILE_RE = re.compile(
    r"^(?P<instance>[a-z0-9][a-z0-9-]{0,30})__(?P<db>[a-z0-9_]{1,63})__(?P<stamp>\d{8}-\d{6})"
    r"(?:__(?P<kind>manual|daily|hourly|deletion|before-restore|before-rollback|before-repair|before-update|staging-copy|before-upgrade))?\.zip$"
)
DB_NAME_RE = re.compile(r"[a-z0-9_]{1,63}")  # the database names the panel gives (and FILE_RE accepts)
KINDS = (
    "manual",
    "daily",
    "hourly",
    "deletion",
    "before-restore",
    "before-rollback",
    "before-repair",
    "before-update",
    "staging-copy",
    "before-upgrade",
)
RESTORABLE = ("manual", "daily", "hourly", "deletion")  # what "Restore the latest backup" chooses from
SNAPSHOTS = ("before-restore", "before-rollback")  # safety copies, removed ROLLBACK_HOURS after they were taken
_KEEP_ONE = (
    "daily",
    "before-repair",
    "before-update",
    "staging-copy",
    "before-upgrade",
    *SNAPSHOTS,
)  # kinds of which each instance keeps only the latest
PG_DUMP_LOCK_WAIT = "300s"  # a lock held inside the instance makes the dump fail after this, rather than wait for ever
_CREATED: list[Callable[[str, str, list[Path]], None]] = []


def on_created(listener: Callable[[str, str, list[Path]], None]) -> None:
    """Call `listener(instance, kind, paths)` after every backup that was written completely (offsite/ uses it to
    copy it off-site). A listener's failure never fails the backup."""
    if listener not in _CREATED:
        _CREATED.append(listener)


COMMENT_MAX = 200
"""Longest comment a manual backup keeps."""


def create(
    job: Job, name: str, kind: str = "manual", comment: str = "", revision: str | None = None, undone: bool = False
) -> list[Path]:  # fmt: skip
    """Back up every database of instance `name`; return the paths of the backup files. `comment`: kept in the
    manifest (manual backups). `revision`: the commit the data belongs to, when the code changed already (else the
    one the code is at). `undone`: the state is about to be undone (instances/undone_state.py; undone())."""
    settings.backups_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    env = store.read_env(name)
    framework = frameworks.of(name)
    if not framework.built_image:
        if integrity.unfinished(name):  # it would be the instance's own backup, put back later without neutralising
            raise JobError(
                "no backup: the copy of another instance's data was not finished here",
                hint="Rebuild the instance from production if it is a staging instance, restore a backup into it, or "
                "delete it.",
            )
        _database_up(job, name)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    facts = {
        "version": framework.version_of(env),
        "edition": env.get("EDITION", "community"),
        "instance_id": env.get("INSTANCE_ID", ""),
        # whose backup it is once the instance is gone: its project's and branch's access keep applying to it
        "project": env.get("PROJECT", ""),
        "branch": env.get("GIT_BRANCH", "") if env.get("PROJECT") else "",
        "stage": stages.for_rights(env),  # a deleted branch has none any more
        "revision": _revision(name) if revision is None else revision,
        "comment": comment.strip()[:COMMENT_MAX],
        "undone": "yes" if undone else "",
    }
    if framework.built_image:
        from sudoo.instances import built_code  # late: it uses this module

        saved = [built_code.create(job, name, facts, stamp, kind)]
    else:
        saved = [_backup_database(job, name, db, facts, stamp, kind) for db in odoo.databases(name)]
    if kind == "before-update":
        prune_before_update(job, name, {path.name for path in saved})
    elif keeps_one(kind):
        kept = {path.name for path in saved} | set(STATE.get(name).get("keep_backups") or ())
        for older in of_instance(name, (kind,)):
            if older["file"] not in kept:
                _delete_automatically(job, name, older, f"replaced by the newer {kind} backup")
    _tell_created(job, name, kind, saved)
    return saved


def _tell_created(job: Job, name: str, kind: str, saved: list[Path]) -> None:
    for listener in list(_CREATED):
        try:
            listener(name, kind, saved)
        except Exception as error:  # noqa: BLE001 - the backup itself is done; the listener reports its own trouble
            job.write(f"Could not queue the off-site copy: {error!r}\n")


def _delete_automatically(job: Job | None, name: str, backup: dict[str, Any], reason: str) -> None:
    """Delete a backup the panel no longer keeps, saying why in the job's log and the audit log."""
    (settings.backups_dir / backup["file"]).unlink(missing_ok=True)
    if job is not None:
        job.write(f"Removed the {backup['kind']} backup {backup['file']}: {reason}\n")
    from sudoo.core import audit

    audit.record("panel", None, "backup deleted automatically", name, detail=f"{backup['file']}: {reason}")


def prune_before_update(job: Job | None, name: str, kept: set[str] | None = None) -> list[str]:
    """Delete the instance's before-update backups beyond its newest BACKUPS_KEEP_BEFORE_UPDATE of each database (0:
    no limit), except those younger than BACKUP_DELETE_PROTECT_HOURS, the newest backup of the instance and database
    (backup_protection.newest), `kept` and those kept for a restore by hand (STATE "keep_backups"). Returns the
    deleted file names; each deletion is audit-logged with the reason."""
    limit = int(settings.backups_keep_before_update)
    if limit <= 0:
        return []
    from sudoo.instances import backup_protection

    keep = set(kept or ()) | set(STATE.get(name).get("keep_backups") or ())
    newest = backup_protection.newest(of_instance(name))
    protected_since = time.time() - float(settings.backup_delete_protect_hours) * 3600
    seen: dict[str, int] = {}
    removed = []
    for backup in of_instance(name, ("before-update",)):  # newest first
        seen[backup["db"]] = seen.get(backup["db"], 0) + 1
        if seen[backup["db"]] <= limit or backup["file"] in keep or backup["file"] in newest:
            continue
        if float(backup["created"]) > protected_since:
            continue
        reason = (
            f"more than {limit} before-update backups of {backup['db']} (BACKUPS_KEEP_BEFORE_UPDATE), and older than "
            f"{float(settings.backup_delete_protect_hours):g} hours (BACKUP_DELETE_PROTECT_HOURS)"
        )
        _delete_automatically(job, name, backup, reason)
        removed.append(backup["file"])
    return removed


def keeps_one(kind: str) -> bool:
    """Whether a new backup of this kind replaces the instance's earlier one. Daily backups do while BACKUP_RETENTION
    is off; while it is on, its keep policy decides which of them stay (backup_retention.py). Before-update backups
    are kept by their own rule (prune_before_update)."""
    return kind in _KEEP_ONE and kind != "before-update" and not (kind == "daily" and settings.backup_retention)


def _revision(name: str) -> str:
    """The commit the instance's code is at ("" without a repository)."""
    from sudoo.repos.gitrepo import head

    addons = store.addons_dir(name)
    return head(addons) if (addons / ".git").exists() else ""


def _database_up(job: Job, name: str) -> None:
    # --no-recreate: a backup starts the database as it is; containers change only when the instance starts
    engines.of(name).up(job, name, "db", timeout=300, recreate=False)
    if not odoo.wait_for_database(name, timeout=60):
        raise JobError("the database did not start")


def _backup_database(job: Job, name: str, db: str, facts: dict[str, str], stamp: str, kind: str) -> Path:
    """Back up database `db` of instance `name`; `facts`: its "version", "edition", "instance_id", "project" and
    "branch"."""
    if not DB_NAME_RE.fullmatch(db):  # it becomes part of the backup's file name
        raise JobError(f"{db[:70]!r} is not a database name this panel uses")
    target = settings.backups_dir / f"{name}__{db}__{stamp}__{kind}.zip"
    job.write(f"Backing up database {db} to {target}\n")
    with tempfile.TemporaryDirectory(dir=settings.backups_dir) as tmp:
        dump, files = Path(tmp) / "dump.sql", Path(tmp) / "filestore.tar"
        _run_to_file(
            engines.of(name).exec_cmd(
                name, "db", "pg_dump", "-U", "odoo", "--no-owner", f"--lock-wait-timeout={PG_DUMP_LOCK_WAIT}", db
            ),
            dump,
            "database dump",
        )
        # also while Odoo is stopped; a tar stream whose entries start with the folder's name
        _run_to_file(
            engines.of(name).copy_out_cmd(name, "odoo", f"/var/lib/odoo/filestore/{db}"),
            files,
            "file storage copy",
        )
        # the installed modules, for the restore preview and restore tests (instances/restore_preview.py); a
        # database that cannot be asked records none
        modules = sorted(installed_modules(name, db))
        partial = target.with_name(target.name + ".part")
        with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.write(dump, "dump.sql")
            with tarfile.open(files) as tar:
                for member in tar:
                    inside = member.name.split("/", 1)[1] if "/" in member.name else ""
                    if member.isfile() and inside:
                        _copy_member(archive, f"filestore/{inside}", tar, member)
            archive.writestr(
                "manifest.json",
                json.dumps(
                    {
                        "odoo_dump": "1",
                        "db_name": db,
                        "version": facts["version"],
                        "major_version": facts["version"],
                        "created_by": "Sudoo",
                        "instance": name,
                        "edition": facts["edition"],
                        **({"instance_id": facts["instance_id"]} if facts.get("instance_id") else {}),
                        "project": facts.get("project", ""),
                        "branch": facts.get("branch", ""),
                        **({"stage": facts["stage"]} if facts.get("stage") else {}),
                        **({"revision": facts["revision"]} if facts.get("revision") else {}),
                        **({"comment": facts["comment"]} if facts.get("comment") else {}),
                        **({"undone": facts["undone"]} if facts.get("undone") else {}),
                        **({"modules": modules} if modules else {}),
                    },
                    indent=2,
                ),
            )
        os.chmod(partial, 0o600)
        partial.replace(target)
    job.write(f"Backup written: {target.name} ({target.stat().st_size // 1024} KB)\n")
    return target


def _copy_member(archive: zipfile.ZipFile, name: str, tar: tarfile.TarFile, member: tarfile.TarInfo) -> None:
    """Copy a file of the tar into the zip as `name` piece by piece, so a large attachment never sits whole in the
    panel's memory. The entry is the one writestr() would make (time, compression, mode 600)."""
    info = zipfile.ZipInfo(name, date_time=time.localtime(time.time())[:6])
    info.compress_type = archive.compression  # at zlib's default level, as the archive is opened with no level
    info.external_attr = 0o600 << 16
    info.file_size = member.size  # known in advance: very large files get ZIP64 headers, as with writestr()
    with cast(IO[bytes], tar.extractfile(member)) as source, archive.open(info, "w") as target:
        shutil.copyfileobj(source, target, 2**20)


def _run_to_file(cmd: list[str], path: Path, what: str) -> None:
    with open(path, "wb") as out:
        result = subprocess.run(cmd, stdout=out, stderr=subprocess.PIPE, timeout=3600)
    if result.returncode != 0:
        raise JobError(f"{what} failed: {result.stderr.decode(errors='replace').strip()[-300:]}")


def _list_backups(folder: Path) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    try:
        paths = list(folder.iterdir())
    except FileNotFoundError:
        return found
    for path in paths:
        match = FILE_RE.match(path.name)
        if not match:
            continue
        try:
            facts = path.stat()
        except FileNotFoundError:  # removed meanwhile
            continue
        if stat.S_ISREG(facts.st_mode):
            found.append(
                {
                    "file": path.name,
                    "instance": match["instance"],
                    "db": match["db"],
                    "stamp": match["stamp"],
                    "kind": match["kind"] or "manual",
                    "size": facts.st_size,
                    "created": facts.st_mtime,
                }
            )
    return sorted(found, key=lambda b: b["created"], reverse=True)


# A backup file is written under another name and renamed when complete, and removed by unlinking it: both change
# the folder itself, so its signature says when the list must be read again (core/cache.py).
_LISTING = FileMemo(_list_backups, size=4)


def all_backups() -> list[dict[str, Any]]:
    """Every backup file, newest first: [{"file", "instance", "db", "stamp", "kind", "size", "created"}]."""
    return [dict(backup) for backup in _LISTING.get(settings.backups_dir)]


def of_instance(name: str, kinds: tuple[str, ...] = KINDS) -> list[dict[str, Any]]:
    """The instance's backups of these kinds, newest first."""
    return [b for b in all_backups() if b["instance"] == name and b["kind"] in kinds]


def belongs_to(name: str, backup: dict[str, Any]) -> bool:
    """Whether `backup` was taken from the instance `name` that exists now, not from another one or from an earlier,
    deleted instance of the same name.

    Both carry INSTANCE_ID (recorded at creation, and in each backup's manifest): they must be the same. A backup
    without one (taken before it was recorded) is the instance's own when it was taken after the instance was
    created; one with an id is never the own backup of an instance without one. A backup that says which id it was
    taken from ("instance_id", as a copy kept in backup storage does) is judged by that id."""
    if backup["instance"] != name:
        return False
    env = store.read_env(name)
    own, taken_from = env.get("INSTANCE_ID", ""), backup.get("instance_id") or instance_id(backup["file"])
    if taken_from:
        return taken_from == own
    try:
        created = float(env.get("CREATED_AT") or "inf")
    except ValueError:
        return False
    return float(backup["created"]) >= created


def own_backups(name: str, kinds: tuple[str, ...] = KINDS) -> list[dict[str, Any]]:
    """The backups of these kinds taken from the instance `name` that exists now (belongs_to), newest first."""
    return [b for b in of_instance(name, kinds) if belongs_to(name, b)]


def latest(name: str) -> dict[str, Any] | None:
    """The newest backup that "Restore the latest backup" would put back, or None: one of the instance's own, never
    the kept state of an update that was undone."""
    databases = odoo.databases(name)  # none: the framework has one of its own, in every backup
    return next(
        (b for b in own_backups(name, RESTORABLE) if (not databases or b["db"] in databases) and not undone(b["file"])),
        None,
    )


def remove_daily(name: str) -> None:
    """Delete the instance's daily, hourly and safety (before-restore, before-rollback, before-repair, before-update,
    staging-copy) backups (when it is deleted)."""
    for backup in of_instance(name, (*_KEEP_ONE, "hourly")):
        (settings.backups_dir / backup["file"]).unlink(missing_ok=True)


def last_state(name: str) -> dict[str, Any] | None:
    """The newest readable backup of the instance `name` that exists now, of whatever kind; never the kept state of an
    update that was undone. For an unfinished copy, which takes no backup: the last state it had when it was finished.
    """
    return next(
        (
            backup
            for backup in own_backups(name)
            if not undone(backup["file"]) and zipfile.is_zipfile(settings.backups_dir / backup["file"])
        ),
        None,
    )


def keep_last_state(job: Job, name: str, without_secrets: bool = False) -> str | None:
    """Before the instance is deleted without a new backup: its last state that is whole, as a "deletion" backup, which
    stays when remove_daily removes the safety copies. Returns the file's name; None when it has none.
    `without_secrets`: also when the passwords kept apart for it cannot be read."""
    from sudoo.instances import built_code

    found = None
    for backup in own_backups(name):
        if undone(backup["file"]):
            continue
        if built_code.is_whole(backup["file"]):
            found = backup
            break
        job.note(f"The backup {backup['file']} is damaged, so it was passed over.", "warning")
    if found is None:
        return None
    file = str(found["file"])
    if found["kind"] not in (*_KEEP_ONE, "hourly"):
        return file  # by hand, or by an earlier try to delete it: it stays as it is
    new = settings.backups_dir / f"{name}__{found['db']}__{found['stamp']}__deletion.zip"
    if new.exists():
        raise JobError(f"{new.name} exists already, so the last state of {name} could not be kept")
    if not built_code.rename_backup(name, file, new.name, without_secrets):
        job.note(f"The passwords kept apart for {new.name} cannot be read: they are missing from it.", "warning")
    _tell_created(job, name, "deletion", [new])
    return new.name


def prune_hourly(name: str) -> list[str]:
    """Delete the instance's hourly backups beyond its newest BACKUP_KEEP_HOURLY; return the removed file names."""
    removed = []
    for older in of_instance(name, ("hourly",))[settings.backup_keep_hourly :]:
        _delete_automatically(None, name, older, f"more than {settings.backup_keep_hourly} hourly backups "
                              "(BACKUP_KEEP_HOURLY)")  # fmt: skip
        removed.append(older["file"])
    return removed


# ---------------------------------------------------------------- what a backup contains

_DETAILS: dict[tuple[str, float], dict[str, str | None]] = {}  # (file, mtime) -> manifest; files never change


def details(file_name: str) -> dict[str, str | None]:
    """{"version", "series", "edition", "revision", "comment"} read from the backup's manifest.json; None for what
    it does not say.

    "series" is the Odoo release the database belongs to ("17.0", "saas~17.1" gives "17.1"): a database can only be
    opened by Odoo of the same series. "edition" is only recorded by this version of Sudoo.sh on.
    """
    found = _manifest(file_name)
    return {key: found.get(key) for key in ("version", "series", "edition", "revision", "comment")}


def instance_id(file_name: str) -> str | None:
    """The INSTANCE_ID of the instance the backup was taken from (manifest.json), or None for backups taken before
    it was recorded."""
    return _manifest(file_name).get("instance_id")


def undone(file_name: str) -> bool:
    """Whether the backup is the kept state of an update that was undone (instances/undone_state.py). Its database may
    be upgraded for code the instance does not have, so it is restored only when someone chooses it."""
    return _manifest(file_name).get("undone") == "yes"


def scope(file_name: str) -> tuple[str, str] | None:
    """(project id, branch) of the instance the backup was taken from ("" and "" outside every project), recorded in
    its manifest; None for backups taken before they were recorded."""
    found = _manifest(file_name)
    project, branch = found.get("project"), found.get("branch")
    return None if project is None else (project, branch or "")


def stage(file_name: str) -> str | None:
    """The stage its instance had when the backup was taken; None for backups taken before it was recorded."""
    return _manifest(file_name).get("stage")


def _manifest(file_name: str) -> dict[str, str | None]:
    path = path_of(file_name)
    if path is None:
        return dict.fromkeys(
            (
                "version",
                "series",
                "edition",
                "instance_id",
                "project",
                "branch",
                "stage",
                "revision",
                "comment",
                "framework",
                "undone",
            )
        )
    key = (path.name, path.stat().st_mtime)
    if key not in _DETAILS:
        manifest: dict[str, Any] = {}
        try:
            with zipfile.ZipFile(path) as archive, archive.open("manifest.json") as raw:
                loaded = json.load(raw)
            manifest = loaded if isinstance(loaded, dict) else {}
        except (OSError, KeyError, ValueError, zipfile.BadZipFile):
            pass
        version = manifest.get("version") or manifest.get("major_version")
        version = str(version) if isinstance(version, str | int | float) else None
        edition = manifest.get("edition")
        _DETAILS[key] = {
            "version": version,
            "series": series(version),
            "edition": edition if edition in ("community", "enterprise") else None,
            "instance_id": manifest["instance_id"] if isinstance(manifest.get("instance_id"), str) else None,
            "project": manifest["project"] if isinstance(manifest.get("project"), str) else None,
            "branch": manifest["branch"] if isinstance(manifest.get("branch"), str) else None,
            "stage": manifest["stage"] if manifest.get("stage") in stages.STAGES else None,
            "revision": _short_text(manifest.get("revision"), 64),
            "comment": _short_text(manifest.get("comment"), COMMENT_MAX),
            "framework": _short_text(manifest.get("framework"), 40),
            "undone": _short_text(manifest.get("undone"), 3),
        }
    return _DETAILS[key]


def _short_text(value: Any, longest: int) -> str | None:
    return value[:longest] if isinstance(value, str) and value else None


def series(version: str | None) -> str | None:
    """The Odoo series of a version string: "17.0" for "17.0", "17.0+e" or "17.0-20240101", "17.1" for
    "saas~17.1"; None when it is not a version."""
    match = re.match(r"^(?:saas~)?(\d{1,3})\.(\d{1,2})", (version or "").strip())
    return f"{int(match[1])}.{int(match[2])}" if match else None


def problem(file_name: str, version: str, edition: str) -> str | None:
    """Why the backup cannot be put into an instance of Odoo `version` and `edition`, or None when it can."""
    made_by = _manifest(file_name).get("framework")
    if made_by and made_by != frameworks.DEFAULT:
        return f"This backup is of {made_by}, not of Odoo."
    found = details(file_name)
    if found["series"] is None:
        return "This backup does not say which Odoo version it is of (its manifest.json is missing or unreadable)."
    if found["series"] != series(version):
        return f"This backup is of Odoo {found['series']}; it can only go into an Odoo {found['series']} instance."
    if found["edition"] == "enterprise" and edition != "enterprise":
        return "This backup uses Odoo Enterprise; it can only go into an Enterprise instance."
    return None


# ---------------------------------------------------------------- rollback


def rollback_snapshot(name: str, now: float | None = None) -> list[dict[str, Any]]:
    """The before-restore backup(s) a rollback puts back: the newest of the instance (one file per database, all
    with the same stamp), if taken less than ROLLBACK_HOURS ago and the instance was not rolled back to it already
    (STATE "rolled_back"); [] otherwise. Going back to it once more is still possible by restoring the file."""
    found = own_backups(name, ("before-restore",))
    if not found or found[0]["created"] < (time.time() if now is None else now) - settings.rollback_hours * 3600:
        return []
    if STATE.get(name).get("rolled_back") == found[0]["file"]:
        return []
    return [b for b in found if b["stamp"] == found[0]["stamp"]]


def rollback_until(name: str) -> float | None:
    """When the rollback of the instance stops being offered (a timestamp), or None when there is none."""
    snapshot = rollback_snapshot(name)
    return snapshot[0]["created"] + settings.rollback_hours * 3600 if snapshot else None


def expired_snapshots(now: float | None = None) -> list[dict[str, Any]]:
    """Safety backups (before-restore, before-rollback) older than ROLLBACK_HOURS. Those of an unfinished copy stay:
    the last state it had is all that is left of the work in it until it is refreshed or deleted."""
    from sudoo.instances import integrity

    cutoff = (time.time() if now is None else now) - settings.rollback_hours * 3600
    old = [b for b in all_backups() if b["kind"] in SNAPSHOTS and b["created"] < cutoff]
    held = {name for name in {b["instance"] for b in old} if store.exists(name) and integrity.unfinished(name)}
    return [b for b in old if b["instance"] not in held or not belongs_to(b["instance"], b)]


# ---------------------------------------------------------------- daily backups


def daily_slot(now: float | None = None) -> float:
    """The latest time the daily backups were due (DAILY_BACKUP_TIME today, or yesterday if that is still ahead)."""
    zone = settings.zone
    current = datetime.fromtimestamp(time.time() if now is None else now, zone)
    hour, minute = (int(part) for part in settings.daily_backup_time.split(":"))
    slot = current.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if slot > current:
        slot -= timedelta(days=1)
    return slot.timestamp()


def needs_daily(used_since: float | None, slot: float) -> bool:
    """Whether an instance first used at `used_since` (since its last daily backup) is due for one at `slot`."""
    return used_since is not None and used_since < slot


# ---------------------------------------------------------------- restore


def restore(job: Job, name: str, backup: dict[str, Any], db: str | None = None) -> None:
    """Replace the database `db` of instance `name` (the backup's own database by default) and its filestore with
    the backup's. Odoo must be stopped. The dump is plain SQL without database name or owner, so it loads into a
    database of any name."""
    path = path_of(backup["file"])
    if path is None:
        raise JobError("the backup file is gone")
    db = db or backup["db"]
    if not DB_NAME_RE.fullmatch(db):  # it goes into SQL and into a path below: only names the panel gives
        raise JobError(f"{db[:70]!r} is not a database name this panel uses")
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        if "dump.sql" not in names:
            raise JobError("the backup has no dump.sql; it cannot be restored here")
        recreate_database(job, name, db)
        with archive.open("dump.sql") as dump:
            load_sql(name, db, dump)
        check_database(job, name, db)
        replace_filestore(job, name, db, archive)


def recreate_database(job: Job, name: str, db: str) -> None:
    """Drop database `db` of instance `name` (Odoo must be stopped) and create it again, empty."""
    if not DB_NAME_RE.fullmatch(db):  # it goes into SQL: only names the panel gives
        raise JobError(f"{db[:70]!r} is not a database name this panel uses")
    _database_up(job, name)
    from sudoo.mailcatcher import production as production_mail

    production_mail.forget(name)  # the mail servers it remembered were in the database being replaced
    engine = engines.of(name)
    job.write(f"Replacing database {db}\n")
    for sql in (
        f'DROP DATABASE IF EXISTS "{db}" WITH (FORCE)',
        f"CREATE DATABASE \"{db}\" OWNER odoo ENCODING 'UTF8' TEMPLATE template0",
    ):
        job.run(engine.exec_cmd(name, "db", "psql", "-q", "-U", "odoo", "-d", "postgres", "-c", sql), timeout=600)


def load_sql(name: str, db: str, dump: IO[bytes]) -> None:
    """Load a plain SQL dump (pg_dump without owner) into database `db` of instance `name`."""
    command = engines.of(name).exec_cmd(name, "db", "psql", "-q", "-X", "-U", "odoo", "-d", db, stdin=True)
    _feed(command, dump, "database")


def check_database(job: Job, name: str, db: str) -> None:
    """Fail unless database `db` of instance `name` is an Odoo database (it has res_users)."""
    job.run(
        engines.of(name).exec_cmd(name, "db", "psql", "-q", "-U", "odoo", "-d", db, "-c", "SELECT 1 FROM res_users")
    )


def replace_filestore(job: Job, name: str, db: str, archive: zipfile.ZipFile | None) -> None:
    """Replace the filestore of database `db` of instance `name` with the archive's filestore/ (empty without one)."""
    if not DB_NAME_RE.fullmatch(db):  # it becomes part of a path below
        raise JobError(f"{db[:70]!r} is not a database name this panel uses")
    job.write(f"Replacing the filestore of {db}\n")
    with tempfile.TemporaryFile(dir=settings.backups_dir) as tar_file:
        with tarfile.open(fileobj=tar_file, mode="w") as tar:
            for entry in _filestore_entries(archive) if archive is not None else ():
                info = tarfile.TarInfo(entry.filename.removeprefix("filestore/"))
                info.size = entry.file_size
                info.mtime = int(time.mktime((*entry.date_time, 0, 0, -1)))  # not 1970
                with archive.open(entry) as data:  # type: ignore[union-attr]
                    tar.addfile(info, data)
        tar_file.seek(0)
        # the folder is the script's argument ($1), never part of the script's text
        script = 'rm -rf "$1" && mkdir -p "$1" && tar -x -C "$1" && chown -R odoo: "$1"'
        target = f"/var/lib/odoo/filestore/{db}"
        _feed(odoo.filestore_cmd(name, script, target), tar_file, "filestore")


_NEUTRALIZE_SQL = (
    # what Odoo's own "neutralize" does for the base modules: before that command runs, and in its place when it is not
    # there (Odoo 15 and earlier) or fails. No outgoing or incoming mail servers, no scheduled actions except the
    # database cleanup, no payment provider taking real payments
    "UPDATE ir_mail_server SET active = false;"
    "UPDATE ir_cron SET active = false WHERE id NOT IN (SELECT res_id FROM ir_model_data "
    "WHERE model = 'ir.cron' AND module = 'base' AND name = 'autovacuum_job');"
    "DO $$ BEGIN IF to_regclass('fetchmail_server') IS NOT NULL THEN "
    "UPDATE fetchmail_server SET active = false; END IF; END $$;"
    # payment providers (payment_acquirer before Odoo 15) stop taking real payments
    "DO $$ BEGIN IF to_regclass('payment_provider') IS NOT NULL THEN "
    "UPDATE payment_provider SET state = 'disabled' WHERE state = 'enabled'; END IF; "
    "IF to_regclass('payment_acquirer') IS NOT NULL THEN "
    "UPDATE payment_acquirer SET state = 'disabled' WHERE state = 'enabled'; END IF; END $$;"
)


def neutralize(job: Job, name: str, db: str) -> str:
    """Make database `db` of instance `name`, a copy of another instance's, harmless: no e-mail goes out, no
    scheduled action runs, no mail is fetched, and the copy gets its own identity (database.uuid, database.secret)
    so it is not taken for the original by Odoo's services and old sessions do not work. The panel's own SQL does all of
    that and masks the personal data first; only then does "odoo neutralize", which loads the instance's own code, do
    what each module needs. Returns a sentence for the job's notes."""
    _switch_off(job, name, db)
    from sudoo.instances import masking

    masking.apply(job, name, db)
    version = series(store.read_env(name).get("ODOO_VERSION")) or "0.0"
    how = ""
    if int(version.split(".")[0]) >= 16:  # "odoo neutralize" exists since Odoo 16 and knows every module's needs
        if job.run_unchecked(odoo.run_cmd(name, "neutralize", "-d", db), timeout=1800) == 0:
            how = "Odoo's neutralize command"
        else:
            job.write("odoo neutralize failed; its mail servers and scheduled actions are switched off already\n")
    if not how:
        how = "switching off its mail servers and scheduled actions"
        _run_sql(job, name, db, odoo.parameter_sql({"database.is_neutralized": "True"}))
    return (
        f"The data comes from another instance, so it was neutralised ({how}): it sends no e-mail and runs no "
        "scheduled actions until you switch them back on in Odoo."
    )


def neutralize_first(job: Job, name: str, db: str) -> None:
    """Before other work on a copy that loads the instance's code (a database upgrade): the panel's part of neutralize,
    without its report. neutralize still follows: the work may add tables and columns."""
    _switch_off(job, name, db)
    from sudoo.instances import masking

    masking.apply(job, name, db, quiet=True)


def _switch_off(job: Job, name: str, db: str) -> None:
    _run_sql(
        job,
        name,
        db,
        _NEUTRALIZE_SQL
        + odoo.parameter_sql({"database.uuid": str(uuid.uuid4()), "database.secret": str(uuid.uuid4())}),
    )


def _run_sql(job: Job, name: str, db: str, sql: str) -> None:
    job.run(
        engines.of(name).exec_cmd(
            name, "db", "psql", "-q", "-X", "-v", "ON_ERROR_STOP=1", "-U", "odoo", "-d", db, "-c", sql
        )
    )


def installed_modules(name: str, db: str) -> set[str]:
    """Modules installed in database `db` of instance `name` (its database container must be running)."""
    sql = "SELECT name FROM ir_module_module WHERE state = 'installed'"
    found = capture(engines.of(name).exec_cmd(name, "db", "psql", "-U", "odoo", "-d", db, "-tAc", sql))
    return {line.strip() for line in found.splitlines() if line.strip()}


def _filestore_entries(archive: zipfile.ZipFile) -> Iterator[zipfile.ZipInfo]:
    for entry in archive.infolist():
        inside = entry.filename.removeprefix("filestore/")
        if entry.filename.startswith("filestore/") and not entry.is_dir() and ".." not in inside.split("/"):
            yield entry


def _feed(cmd: list[str], data: IO[bytes], what: str) -> None:
    """Run `cmd` with `data` on its standard input; raise JobError if it fails."""
    with tempfile.TemporaryFile() as errors:
        with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=errors) as proc:
            assert proc.stdin is not None
            try:
                while chunk := data.read(1 << 20):
                    proc.stdin.write(chunk)
            except BrokenPipeError:
                pass
            proc.stdin.close()
            code = proc.wait(timeout=3600)
        errors.seek(0)
        message = errors.read().decode(errors="replace").strip()
    if code != 0:
        raise JobError(f"restoring the {what} failed: {message[-300:]}")


def path_of(file_name: str) -> Path | None:
    """The path of an existing backup, or None. Only names in the listing are accepted, never a path."""
    if not FILE_RE.match(file_name or ""):
        return None
    path = settings.backups_dir / file_name
    return path if path.is_file() else None
