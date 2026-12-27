"""Install modules into the database of an instance that exists, from its page.

Odoo's own Install button does it inside the Odoo that serves: it answers nobody meanwhile, every visit waits, and a
module that prints a document or calls Odoo itself can wait for an answer that cannot come. Here Odoo is stopped, so that
visitors see the page that says so, and a run of its own installs the modules, with the module it is at in the job.

A backup comes first (SAFE_UPDATES, always in production). What fails before the installation began changed nothing, and
only starts Odoo again. After that the backup is put back, or without one the modules that were not finished. Somebody can
stop it (ask_to_stop), and so can INSTALL_MODULES_MAX_MINUTES and INSTALL_MODULES_QUIET_MINUTES. STATE "installing" says how
far it is: when the panel was stopped in the middle, it is put back when the panel starts (recover).
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

from sudoo import engines
from sudoo.config import settings
from sudoo.core.hints import panel_hint, specific_hint
from sudoo.core.jobs import JobError, TimedOut
from sudoo.core.state import STATE
from sudoo.instances import backups, odoo, odoo_stall, sleeping, stages, store, undone_state

if TYPE_CHECKING:
    from pathlib import Path

    from sudoo.core.jobs import Job

INSTALLING, STOP = "installing", "install_stop"  # in STATE: how far it is, and the job somebody asked to stop
STAYS_PAUSED = "The instance stays paused. The modules are there when someone opens it."


class _Watch:
    """Odoo's log while it installs: the step's progress, and whether to end it."""

    def __init__(self, job: Job, name: str) -> None:
        self.job, self.name = job, name
        self.module, self.number, self.of = "", "", ""
        self.moved = self.asked = time.monotonic()

    def line(self, text: str) -> None:
        self.moved = time.monotonic()
        if found := odoo_stall.LOADING.search(text):
            self.module, self.number, self.of = found.groups()
        if self.module:
            self.job.progress(f"Setting up the module {self.module}: {self.number} of {self.of}")
        self._end()

    def silence(self) -> None:
        quiet = (time.monotonic() - self.moved) / 60
        if self.module and quiet >= settings.stall_minutes:
            self.job.progress(
                f"Setting up the module {self.module}: {self.number} of {self.of}, nothing new for {int(quiet)} minutes"
            )
        if 0 < settings.install_modules_quiet_minutes <= quiet:
            raise JobError(f"It had done nothing new for {max(1, round(quiet))} minutes, so it was stopped.")
        self._end()

    def _end(self) -> None:
        if time.monotonic() - self.asked < 3:
            return
        self.asked = time.monotonic()
        if STATE.get(self.name).get(STOP) == self.job.id:
            raise JobError("Somebody stopped it.")


def install(job: Job, name: str, modules: list[str]) -> None:
    from sudoo.instances import operations

    paused = operations._paused(name)
    with sleeping.after_work(job, name, paused):
        _install(job, name, modules, paused)


def _install(job: Job, name: str, modules: list[str], paused: bool) -> None:
    from sudoo.instances import operations

    databases = odoo.databases(name)
    safe = stages.safe_updates(store.read_env(name))
    job.expect(4 + safe - paused)
    job.step("Checking which modules are installed")
    engines.of(name).up(job, name, "db", timeout=300)
    if not odoo.wait_for_database(name):
        raise JobError("The instance's database does not answer. Nothing was changed.")
    wanted = {database: _missing(name, database, modules) for database in databases}
    if not any(wanted.values()):
        job.note("All of these modules are installed already. Nothing was changed.")
        return
    operations.refresh_addons_path(job, name)
    run: dict[str, Any] = {"job": job.id, "modules": modules, "safe": safe, "began": False, "backup": []}
    STATE.update(name, **{INSTALLING: run, STOP: None})
    try:
        saved = _prepare(job, name, safe, run, paused)
        starting = False
        try:
            count = len({module for missing in wanted.values() for module in missing})
            job.step(f"Installing modules ({count})")
            for database, missing in wanted.items():
                if missing:
                    _run(job, name, database, missing)
            left = sorted({module for database in databases for module in _missing(name, database, modules)})
            starting = True
            if not paused:
                job.step("Starting Odoo")
                operations._start_odoo(job, name, strict=safe)
        except Exception as error:  # noqa: BLE001 - whatever ended it, the instance goes back to how it was
            raise _undone(job, name, saved, error, paused, starting) from error
    finally:
        STATE.update(name, **{INSTALLING: None, STOP: None})
    if left:  # Odoo ignores a name it does not know, and says so only in its log
        job.note(
            f"Not installed: {', '.join(left)}. This Odoo has no such module, or it cannot be installed. Check the name, "
            "and that its code is in the instance.",
            "warning",
        )
    if paused:
        job.note(STAYS_PAUSED)


def _prepare(job: Job, name: str, safe: bool, run: dict[str, Any], paused: bool) -> list[Path]:
    """Stop Odoo and take the backup. When that fails, nothing was changed: Odoo only starts again."""
    from sudoo.instances import operations

    saved: list[Path] = []
    try:
        job.step("Stopping Odoo")
        engines.of(name).stop(job, name, "odoo")
        if safe:
            job.step("Backing up the database and files before the installation")
            saved = backups.create(job, name, "before-update")
            job.note(f"Backup taken before the installation: {', '.join(path.name for path in saved)}")
        run |= {"began": True, "backup": [path.name for path in saved]}
        STATE.update(name, **{INSTALLING: run})
    except Exception as error:
        job.mark_failure()
        hint = specific_hint("".join(job.log)) or ""
        job.write(f"\nNot ready for the installation: {error}\n")
        if not paused:
            job.step("Starting Odoo")
            operations._start_odoo(job, name)
        message = "The modules were not installed, because the backup before it failed. Nothing was changed."
        job.write(panel_hint(f"{message} {hint}".strip()))
        raise JobError(message) from error
    return saved


def _missing(name: str, database: str, modules: list[str]) -> list[str]:
    installed = backups.installed_modules(name, database)
    return [module for module in modules if module not in installed]


def _run(job: Job, name: str, database: str, modules: list[str]) -> None:
    watch = _Watch(job, name)
    command = odoo.run_cmd(name, "-d", database, "-i", ",".join(modules), "--stop-after-init", "--no-http")
    try:
        failed = job.run_watched(command, settings.install_modules_max_minutes * 60, watch.line, watch.silence)
    except TimedOut:
        raise JobError(f"It took longer than {settings.install_modules_max_minutes} minutes.") from None
    if failed:
        raise JobError("Odoo ended it with an error.")


def _undone(job: Job, name: str, saved: list[Path], error: Exception, paused: bool, started: bool) -> JobError:
    """Put the instance back after the installation began and did not end well; the error to fail the job with."""
    from sudoo.core import audit
    from sudoo.instances import operations

    job.mark_failure()  # the failed step and its log, before this writes its own
    hint = specific_hint("".join(job.log)) or ""
    job.write(f"\nThe installation failed: {error}\n")
    why = str(error) if isinstance(error, JobError) and not started else ""
    if started:
        why = "Odoo did not answer after it."
    problem = written = ""
    stopped = undone_state.stop(job, name)
    if saved and started and not paused:
        written = undone_state.keep(job, name, saved, "installation")
    job.step("Putting the instance back")
    try:
        if not stopped:
            engines.of(name).stop(job, name, "odoo")
        put_back(job, name, [path.name for path in saved])
        if not paused:
            operations._start_odoo(job, name, strict=True)
    except Exception as undo_error:  # noqa: BLE001 - said in the job's message, which ends it
        problem = str(undo_error) or type(undo_error).__name__
        job.write(f"Putting the instance back failed: {problem}\n")  # the details: the server's log only
    message = f"The modules were not installed. {why}".strip()
    if problem:
        message += " Putting the instance back failed too."
        if saved:
            files = [path.name for path in saved]
            message += f" The backup taken before is kept for a restore by hand: {', '.join(files)}."
            kept = list(STATE.get(name).get("keep_backups") or [])
            STATE.update(name, keep_backups=kept + [file for file in files if file not in kept])
    elif saved:
        message += " The instance was put back as it was before."
    else:
        message += " There was no backup to put back: what it had saved until then can still be in the data."
    message += written
    audit.record(job.user, None, "installation of modules failed", name, ok=False, detail=message)
    job.write(panel_hint(f"{message} {hint}".strip()))
    return JobError(message)


def put_back(job: Job, name: str, saved: list[str]) -> None:
    """The backup, or without one what Odoo itself does with the modules that an installation did not finish."""
    for file in saved:
        found = backups.FILE_RE.match(file)
        backups.restore(job, name, {"file": file, "db": found["db"] if found else ""})
    if not saved:
        for database in odoo.databases(name):
            odoo_stall.put_back(name, database)


# ---------------------------------------------------------------- stopped by somebody, or by the end of the panel


def running(name: str) -> dict[str, Any] | None:
    """What is being installed now, for the instance's page; None when nothing is."""
    found = STATE.get(name).get(INSTALLING)
    if not found:
        return None
    stopping = STATE.get(name).get(STOP) == found["job"]
    return {"modules": found["modules"], "stopping": stopping, "backup": found["safe"]}


def ask_to_stop(name: str) -> bool:
    """Ask the installation that runs to stop; it ends within seconds and the instance is put back."""
    found = STATE.get(name).get(INSTALLING)
    if not found:
        return False
    STATE.update(name, **{STOP: found["job"]})
    return True


def recover() -> list[str]:
    """When the panel starts: a job for each installation that its end cut off. Returns the names."""
    from sudoo.core import jobs

    names = [name for name in store.names() if STATE.get(name).get(INSTALLING) and not jobs.busy(name)]
    for name in names:
        try:
            # no slot hold: only an instance that ran is started again, a paused one stays off (resume)
            jobs.start(name, "Finish an interrupted installation", "update", resume, name, user="system")
        except Exception as error:  # noqa: BLE001 - one instance never stops the others' recovery
            print(f"Installation recovery of {name}: {error!r}", flush=True)
    return names


def resume(job: Job, name: str) -> None:
    """Put the instance back after an installation that the end of the panel cut off. Started as it is, Odoo would begin
    the same installation again, and hang where it hung."""
    from sudoo.core import jobs
    from sudoo.instances import operations

    found = STATE.get(name).get(INSTALLING)
    if not found:
        return
    asleep = bool(STATE.get(name).get(sleeping.WOKEN))
    job.step("Stopping Odoo")
    jobs.end_left_commands(found["job"])  # it goes on without the panel, and would write into what is put back
    engines.of(name).stop(job, name, "odoo")
    if found["began"]:
        job.step("Putting the instance back")
        engines.of(name).up(job, name, "db", timeout=300)
        if not odoo.wait_for_database(name):
            raise JobError("The instance's database does not answer.")
        put_back(job, name, found["backup"])
        cut_off = f"The installation of {', '.join(found['modules'])} was cut off by a restart of the panel"
        if found["backup"]:
            job.note(f"{cut_off}, and the instance was put back as it was before. Install them again.", "warning")
        else:
            job.note(
                f"{cut_off}. There was no backup to put back: what it had saved until then can still be in the data.",
                "warning",
            )
    STATE.update(name, **{INSTALLING: None, STOP: None})
    if not asleep:  # a sleeping one goes back to sleep by itself (sleeping.interrupted)
        job.step("Starting Odoo")
        operations._start_odoo(job, name)
