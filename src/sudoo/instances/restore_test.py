"""Verified recovery: a backup is only proven good once it has been restored. Every RESTORE_TEST_EVERY_DAYS days (0,
the default: never; each project can change it, option restore_test_every_days) the latest backup of each production
instance is restored into a temporary instance, checked and deleted again:

    database  the restored database opens (its installed modules can be read)
    login     the administrator can sign in to it (Odoo's XML-RPC authenticate, with the temporary instance's own
              admin password: the copy is neutralised and adopted like any restore into another instance)
    modules   it has as many installed modules as the backup recorded (instances/backups.py writes them into the
              manifest); "unknown" for a backup that did not record them, which is no failure

With RESTORE_TEST_OFFSITE on, the latest off-site copy is tested the same way when the off-site package can fetch it
(OFFSITE_FETCH, set by that package; absent: only the local backup). The temporary instance is deleted whatever
happens, without a backup (its data is a copy). Results are kept (collection "restore_tests", newest first,
RESTORE_TEST_RESULTS_KEPT of them) and shown as "Last verified restore" on the production instance and its branch
(web/v1/recovery.py). A test can also be started by hand (instances.restore on the production instance).
"""

from __future__ import annotations

import time
import xmlrpc.client
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime
from typing import Any

from sudoo.config import settings
from sudoo.core.jobs import Job, JobError
from sudoo.storage import storage

COLLECTION = "restore_tests"
DAY = 86400
KIND = "restore-test"

OFFSITE_FETCH: Callable[[Job, str], dict[str, Any] | None] | None = None
"""Set by the off-site package: fetch the latest off-site copy of an instance into the backups folder and return its
listing entry (instances/backups.py), or None when there is none."""


# ---------------------------------------------------------------- when


def every_days(project: Mapping[str, Any]) -> int:
    """The project's interval (its own option, else RESTORE_TEST_EVERY_DAYS); 0: off."""
    from sudoo import projects

    return int(projects.option(project, "restore_test_every_days") or 0)


def due(last_at: float | None, days: int, now: float) -> bool:
    """Whether a test is due: on (days > 0) and never tested, or the last test is `days` old."""
    if days <= 0:
        return False
    return last_at is None or now - last_at >= days * DAY


def _production_instances() -> list[tuple[str, Mapping[str, Any]]]:
    """Those whose restored copy can be checked: the checks read its installed modules."""
    from sudoo import frameworks, projects
    from sudoo.instances import stages, store

    found: list[tuple[str, Mapping[str, Any]]] = []
    for name in store.names():
        env = store.read_env(name)
        project = projects.get(env.get("PROJECT") or "") if env.get("PROJECT") else None
        if stages.is_production(env) and project is not None and frameworks.of(name).supports("modules"):
            found.append((name, project))
    return found


def due_instances(now: float | None = None) -> list[str]:
    """The production instances whose restore test is due."""
    now = time.time() if now is None else now
    found = []
    for name, project in _production_instances():
        if not project:
            continue
        last = results(name)
        if due(last[0]["at"] if last else None, every_days(project), now):
            found.append(name)
    return found


# ---------------------------------------------------------------- results


def results(name: str) -> list[dict[str, Any]]:
    """The instance's restore test results, newest first."""
    return list((storage().get(COLLECTION, name) or {}).get("results") or [])


def record(name: str, result: dict[str, Any]) -> None:
    kept = settings.restore_test_results_kept

    def change(found: dict[str, Any] | None) -> dict[str, Any]:
        return {"results": [result, *((found or {}).get("results") or [])][:kept]}

    storage().change(COLLECTION, name, change)


def last_verified(name: str) -> float | None:
    """When a restore of the instance's backup last passed every check, or None."""
    return next((float(r["at"]) for r in results(name) if r.get("ok")), None)


def summary(name: str, project: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """What the instance's page and its branch show."""
    found = results(name)
    return {
        "last_verified": last_verified(name),
        "last": found[0] if found else None,
        "every_days": every_days(project) if project is not None else settings.restore_test_every_days,
    }


def forget(name: str) -> None:
    storage().delete(COLLECTION, name)


# ---------------------------------------------------------------- the checks


def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def evaluate(database: bool, login: bool, expected: Iterable[str] | None, installed: set[str] | None) -> dict[str, Any]:
    """The result of the checks: {"ok", "checks": {"database", "login", "modules"}, "reason", "modules"}."""
    wanted = None if expected is None else len(list(expected))
    have = None if installed is None else len(installed)
    known = wanted is not None and have is not None and database
    modules = ("ok" if (have or 0) >= (wanted or 0) else "failed") if known else "unknown"
    checks = {
        "database": "ok" if database else "failed",
        "login": "ok" if login and database else "failed",
        "modules": modules,
    }
    reason = None
    if not database:
        reason = "The restored database could not be opened."
    elif not login:
        reason = "The administrator could not sign in to the restored database."
    elif modules == "failed":
        reason = f"The restored database has {_plural(have or 0, 'installed module')}; the backup had {wanted}."
    return {"ok": reason is None, "checks": checks, "reason": reason, "modules": {"expected": wanted, "found": have}}


def temporary_name(name: str, now: float | None = None) -> str:
    """A free panel name for the temporary instance: <instance>-rt<day><time>, shortened to fit."""
    from sudoo.instances import naming

    stamp = datetime.fromtimestamp(time.time() if now is None else now, settings.zone).strftime("%d%H%M")
    suffix = f"-rt{stamp}"
    for counter in range(1, 100):
        extra = f"{counter}" if counter > 1 else ""
        candidate = naming.slug(naming.shorten(name, naming.NAME_MAX - len(suffix) - len(extra)) + suffix + extra)
        if not naming.taken(candidate):
            return candidate
    return candidate


def latest_backup(name: str) -> dict[str, Any] | None:
    """The newest of the instance's own backups (never a before-restore or before-rollback snapshot, nor the kept state
    of an update that was undone)."""
    from sudoo.instances import backups

    kinds = tuple(k for k in backups.KINDS if not k.startswith("before-"))
    return next((b for b in backups.own_backups(name, kinds) if not backups.undone(b["file"])), None)


def expected_modules(backup: Mapping[str, Any]) -> list[str] | None:
    from sudoo.instances import backups, restore_preview

    path = backups.path_of(str(backup["file"]))
    return restore_preview.contents(path)["modules"] if path else None


class _Life:
    """The temporary instance: made from the backup the usual way, checked, deleted without a backup."""

    def create(self, job: Job, source: str, temporary: str, backup: Mapping[str, Any]) -> None:
        from sudoo import projects
        from sudoo.instances import operations, planning, stages, store

        env = store.read_env(source)
        project = projects.get(env.get("PROJECT") or "") or {}
        repo = f"https://github.com/{project['repository']}" if project.get("repository") else ""
        plan = planning.build(
            repo=repo,
            branch=env.get("GIT_BRANCH", ""),
            version=env["ODOO_VERSION"],
            edition=env.get("EDITION", "community"),
            stage=stages.DEVELOPMENT,
            user=job.user,
            switches={"delete_after_days": 1, "auto_update": False, "auto_upgrade": False, "auto_pause": False},
            custom_name=temporary,
            install_modules=False,
            from_backup=str(backup["file"]),
            project=project.get("id") or None,
            starter_data=None,
        )
        plan["rights_stage"] = stages.PRODUCTION  # it holds production's data: production's rights apply to it
        operations.create(job, plan)

    def check(self, temporary: str) -> tuple[bool, bool, set[str] | None]:
        from sudoo.instances import backups, odoo, store

        db = odoo.databases(temporary)[0]
        installed = backups.installed_modules(temporary, db) or None
        env = store.read_env(temporary)
        try:
            common = xmlrpc.client.ServerProxy(f"http://127.0.0.1:{env['ODOO_PORT']}/xmlrpc/2/common")
            uid = common.authenticate(db, env.get("ODOO_ADMIN_LOGIN") or "admin", store.admin_password(temporary), {})
            login = isinstance(uid, int) and uid > 0
        except (OSError, xmlrpc.client.Error, KeyError):
            login = False
        return installed is not None, login, installed

    def delete(self, job: Job, temporary: str) -> None:
        from sudoo.instances import operations, store

        if store.folder(temporary).exists():
            operations.delete(job, temporary, no_backup=True)


LIFE: Any = _Life()


def _test_one(job: Job, name: str, temporary: str, backup: Mapping[str, Any], source: str) -> dict[str, Any]:
    result: dict[str, Any] = {"at": time.time(), "backup": backup["file"], "source": source, "backup_at": backup.get(
        "created")}  # fmt: skip
    try:
        job.step(f"Restoring {backup['file']} into the temporary instance {temporary}")
        LIFE.create(job, name, temporary, backup)
        job.step("Checking the restored copy")
        database, login, installed = LIFE.check(temporary)
        result |= evaluate(database, login, expected_modules(backup), installed)
    except JobError as error:
        result |= {"ok": False, "checks": {}, "reason": f"The backup could not be restored: {error}"}
    finally:
        job.step(f"Deleting the temporary instance {temporary}")
        try:
            LIFE.delete(job, temporary)
        except JobError as error:  # recorded with the result; the next test uses another name
            result["cleanup"] = str(error)
    record(name, result)
    return result


def run(job: Job, name: str, temporary: str) -> dict[str, Any]:
    """The job: test the latest local backup of production instance `name` (and its latest off-site copy); raise
    JobError naming the first failure."""
    backup = latest_backup(name)
    if backup is None:
        record(name, {"at": time.time(), "ok": False, "source": "local", "reason": "There is no backup to test."})
        raise JobError(f"{name} has no backup to test yet.")
    result = _test_one(job, name, temporary, backup, "local")
    tested = [result]
    if settings.restore_test_offsite and OFFSITE_FETCH is not None:
        job.step("Fetching the latest off-site copy")
        copy = OFFSITE_FETCH(job, name)
        if copy is not None:
            tested.append(_test_one(job, name, temporary, copy, "offsite"))
    failed = next((r for r in tested if not r["ok"]), None)
    if failed is not None:
        raise JobError(str(failed["reason"]))
    job.note(f"The backup of {name} was restored and checked: the database opens, the administrator can sign in.")
    return result


class Refused(Exception):
    """A restore test cannot start now (a running limit); the message is meant for people."""


def start(name: str, user: str = "system") -> Job:
    """Start a restore test of production instance `name`. The temporary instance runs while it is checked, so it
    passes the running limits and holds a running slot like any new development instance; raises Refused."""
    from sudoo.core import jobs, slots
    from sudoo.instances import capacity, stages
    from sudoo.limits import quotas

    temporary = temporary_name(name)
    try:
        with quotas.LOCK:
            why = capacity.refusal(stage=stages.DEVELOPMENT, user=None, own_voice=False)
            if why is not None:
                raise Refused(why)
            return jobs.start(temporary, f"Restore test of {name}", "restore-test", run, name, temporary, user=user,
                              details={"restore_test_of": name}, holds_slot=True)  # fmt: skip
    except slots.Unavailable as error:
        raise Refused(str(error)) from error


def start_due(now: float | None = None) -> list[str]:
    """Start the tests that are due (the background loop); one at a time per production instance. One refused by a
    running limit is tried again on the next pass."""
    from sudoo.core import jobs

    started = []
    for name in due_instances(now):
        if any(j.kind == KIND and j.details.get("restore_test_of") == name and j.status == "running"
               for j in list(jobs.JOBS.values())):  # fmt: skip
            continue
        try:
            start(name)
        except Refused:
            continue
        started.append(name)
    return started


def run_forever() -> None:
    """Every hour: start the restore tests that are due."""
    while True:
        time.sleep(3600)
        start_due()
