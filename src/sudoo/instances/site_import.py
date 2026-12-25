"""Bring data made elsewhere into an instance whose code is in an image built here (Framework.incoming), from the files
of its application's own backup, uploaded in pieces as any import is (imports.py).

The order is the protection, as with a copy of production (frameworks/copies.py):

1. The files are checked and written anew while the instance goes on running. A refusal changes nothing.
2. What the instance holds is backed up, with nobody writing any more.
3. The instance gets the mark of an unfinished copy (Framework.copying_key, with IMPORTED in it). From here on nobody can
   start it, also not after the panel was stopped in the middle: only the services that hold the data run, on a network
   without a way out, and each step runs in a container of its own.
4. The data is put in and migrated. Anywhere but in production, what reaches out is switched off before the
   application's code sees the data, once more after the migration, and counted. Such an instance keeps the closed
   network of a copy (COPY_OF): the data is as real as production's.
5. The mark goes, everything starts, and the instance has to answer.

When a step fails, the backup of 2 comes back the same way. When that fails too, or the panel was stopped, the instance
stays off with its mark, and Rollback or a restore of any of its backups brings it back (`bring_back`).

An instance's own backups are of two kinds after an import: from before it and from after it. They differ in more than
the data (the network, the configuration), so each is remembered with what it belongs to (STATE `code_then`), and
goes back through `bring_back` as well.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import time
from collections.abc import Iterable, Mapping
from pathlib import Path

from sudoo import engines, exposure, frameworks
from sudoo.config import settings
from sudoo.core import slots
from sudoo.core.jobs import CommandFailed, Job, JobError
from sudoo.core.state import STATE
from sudoo.frameworks import data
from sudoo.frameworks.base import Framework
from sudoo.frameworks.copies import COPY_OF, SafeCopy
from sudoo.frameworks.importing import IMPORTED, ImportProblem, Versions
from sudoo.instances import backups, built_code, imports, integrity, restore_preview, stages, store
from sudoo.mailcatcher import panel as mail_catcher

SAVED = "import_saved"
"""The key of STATE with the backup that brings the instance back, while its data is being replaced."""
DATABASE_GROWS = 1.5  # tables and their indexes take more than the text of their rows


def possible(name: str) -> bool:
    """Whether data can be imported into the instance this way: its framework can, and is offered (its switch)."""
    try:
        framework = frameworks.of(name)
    except frameworks.UnknownFramework:
        return False
    return bool(framework.import_files) and framework.supports("import") and framework.offered()


def problem(name: str) -> str | None:
    """Why nothing can be imported into the instance now, as people read it; None: it can."""
    if integrity.unfinished(name) and not cut_off(name):
        return f"{name} is a copy of production that is not finished. Refresh it from production first, or delete it."
    return None


def cut_off(name: str) -> bool:
    """Whether an import into the instance began and did not end: it is off until its data is whole again."""
    key = frameworks.copying_key(env := store.read_env(name))
    return bool(key) and IMPORTED in (env.get(key), integrity.inputs(name).get(key))


def files_of(name: str, uploads: Mapping[str, str], user: str) -> dict[str, Path]:
    """The uploaded files by the parts they are; raises ImportProblem when one is not there or not whole."""
    found: dict[str, Path] = {}
    for part, upload in uploads.items():
        meta = imports.get(upload, name, user)
        if meta is None or meta["format"] != part:
            raise ImportProblem("An uploaded file is gone. Upload it again.")
        if meta["received"] != meta["size"]:
            raise ImportProblem(f"The upload of {meta['file_name']} is not complete yet.")
        found[part] = imports.data_path(upload)
    return found


# ------------------------------------------------------------------ importing


def import_site(job: Job, name: str, uploads: Mapping[str, str], user: str, production: bool) -> None:
    """Replace the data of the instance with the uploaded files (`uploads`: their ids by part). `production`: what the
    instance was when somebody confirmed it. The uploads are removed, however this ends."""
    try:
        if refused := problem(name):
            raise JobError(refused, hint=refused)
        framework, env = frameworks.of(name), store.read_env(name)
        job.expect(9 if production else 11)
        job.step("Checking the files")
        with tempfile.TemporaryDirectory(dir=settings.backups_dir) as temporary:
            folder = Path(temporary)
            try:
                files = files_of(name, uploads, user)
                framework.import_missing(files, stages.of(env))
                ready = framework.incoming(
                    files, folder, _versions(job, name, framework), stages.of(env), time.strftime("%Y%m%d-%H%M%S")
                )
                _room_for(ready.unpacked, folder)
            except ImportProblem as refusal:
                raise JobError(str(refusal), hint=f"{refusal} Nothing was changed in the instance.") from refusal
            for secret in ready.masked:
                job.mask(secret)
            for note in ready.notes:
                job.note(note)
            _replace(job, name, framework, ready.copy, folder, production)
        for warning in (*ready.warnings, *ready.copy.notes):
            job.note(warning, "warning")
        if production:
            job.note(
                "Nothing in the imported data was switched off: it sends e-mail, and runs its timed jobs when they were on."
            )
        else:
            job.note("What reaches out was switched off before the instance started, as in a copy of production.")
        job.note("The administrator has the password shown under Access. Everybody else keeps the one they had.")
    finally:
        for upload in uploads.values():
            imports.remove(upload)


def _versions(job: Job, name: str, framework: Framework) -> Versions:
    service, step, read = framework.code_versions()
    done = subprocess.run(
        engines.of(name).run_cmd(name, service, *step.command), capture_output=True, text=True, timeout=600
    )
    try:
        if done.returncode:
            raise ValueError
        return read(done.stdout)
    except (ValueError, IndexError) as error:
        job.write(done.stderr[-2000:])
        text = "The versions of this instance's apps could not be read, so nothing was changed. Try again."
        raise JobError(text, hint=text) from error


def _room_for(unpacked: int, folder: Path) -> None:
    written = sum(file.stat().st_size for file in folder.iterdir())
    needed = int(unpacked * DATABASE_GROWS) + written + imports.FREE_SPACE_MARGIN
    free = min(restore_preview.free_disk(), shutil.disk_usage(folder).free)
    if free < needed:
        raise ImportProblem(
            f"There is not enough free disk space on the server: about {needed / 2**30:.1f} GB are needed, "
            f"{free / 2**30:.1f} GB are free."
        )


def _replace(job: Job, name: str, framework: Framework, copy: SafeCopy, folder: Path, production: bool) -> None:
    job.safe_point(last=True)  # from here on the instance is stopped, so ending the job would leave it so
    env = store.read_env(name)
    origin = env.get(COPY_OF, "")
    if cut_off(name):  # what it held before the import that was cut off is what comes back
        saved = str(STATE.get(name).get(SAVED) or "")
        origin = built_code.codes(name).get(saved, {}).get(COPY_OF, "")
    else:
        saved = _save(job, name, "before-restore")
        _belong(name, origin)
        job.note(f"The state before the import is kept for {settings.rollback_hours:g} hours as {saved}")
    password = store.admin_password(name)
    job.mask(password)
    job.step("Preparing the instance")
    marked = cut_off(name)
    try:
        # the stage decides whether the data is made safe: looked at together with the mark, which a change of it heeds
        with slots.ADMISSION:
            if stages.is_production(store.read_env(name)) != production:
                text = "The stage of the instance was changed after the import was confirmed. Start the import again."
                raise JobError(text, hint=text)
            _mark(job, name, saved)
            marked = True
        _fill(job, name, framework, copy, folder, password=password, migrate=True)
        # a copy of production stays one, so that it can still be refreshed
        _finish(job, name, origin if production else origin or IMPORTED)
    except Exception as error:
        job.mark_failure()
        if not marked:
            built_code.as_it_was(job, name)
            raise
        why = _why(job, error)
        job.write(f"\nThe import failed ({error}); putting the instance back.\n")
        _undo(job, name, saved, why, error)


def _undo(job: Job, name: str, saved: str, why: str, error: Exception) -> None:
    """The backup from before the import; always raises."""
    try:
        job.step("Putting the instance back")
        _put_back(job, name, saved, migrate=False)
    except Exception as again:  # noqa: BLE001 - said in the message
        job.write(f"Putting the instance back failed: {again}\n")
        _stay_off(job, name)
        kept = f"What it held before is kept in the backup {saved}. " if saved else ""
        text = (
            f"The import failed, and the instance could not be put back. {why} It stays off, so that nothing runs on data "
            f"that is not whole. {kept}Roll back to try again, or restore another of its backups."
        )
        raise JobError(text, hint=text) from error
    text = f"The import failed. {why} The instance was put back to what it held before."
    raise JobError(text, hint=text) from error


def _why(job: Job, error: Exception) -> str:
    """What failed, for people: they see the hint of a failure only, and a command's own message is not for them."""
    step = job.failed_step()
    where = f"This step did not succeed: {step}." if step else ""
    if not isinstance(error, JobError) or isinstance(error, CommandFailed):
        return where
    said = f"{str(error)[:1].upper()}{str(error)[1:]}".rstrip(".") + "."
    hint = error.hint or ""
    return " ".join(filter(None, (where, said, hint if hint not in said else "")))


def _save(job: Job, name: str, kind: str) -> str:
    job.step("Saving the current state first")
    try:
        return built_code.last_state(job, name, kind)[0].name
    except BaseException:
        built_code.as_it_was(job, name)
        raise


# ------------------------------------------------------------------ replacing the data


def _mark(job: Job, name: str, saved: str) -> None:
    """From here on nothing starts the instance, and the backup it goes back to is not cleaned away."""
    kept = list(STATE.get(name).get("keep_backups") or [])
    STATE.update(name, **{SAVED: saved}, keep_backups=[*kept, *([saved] if saved and saved not in kept else [])])
    integrity.set_inputs(job, name, {frameworks.of(name).copying_key: IMPORTED})


def _fill(
    job: Job, name: str, framework: Framework, copy: SafeCopy, folder: Path, *, password: str = "", migrate: bool
) -> None:
    """The data in `folder` in the place of the instance's, which has its mark: nothing but the services that hold the
    data runs, and they on a network of their own."""
    engine = engines.of(name)
    mail_catcher.detach(name)
    engine.take_down(job, name)
    built_code.right_networks(job, name)  # raises when one with a way out is left
    engine.apply(job, name)
    built_code.up(job, name, *framework.data_services, timeout=900, ready=True)
    built_code.fill(job, name, framework, copy, folder, password=password, migrate=migrate)
    if url := exposure.address(name):  # the configuration may have an older one
        built_code.run_once(job, name, *framework.address(url), timeout=600)


def _finish(job: Job, name: str, origin: str) -> None:
    """The data is whole: the mark goes, everything starts, and the instance has to answer. `origin`: its COPY_OF."""
    engines.of(name).take_down(job, name)  # its services never saw another network: they are made anew
    integrity.set_inputs(job, name, {frameworks.of(name).copying_key: "", COPY_OF: origin})
    job.step(f"Starting {frameworks.title_of(name)}")
    built_code.start(job, name, strict=True)
    saved = STATE.get(name).get(SAVED)
    kept = [file for file in STATE.get(name).get("keep_backups") or [] if file != saved]
    STATE.update(name, **{SAVED: None}, keep_backups=kept)


def _put_back(job: Job, name: str, file: str, migrate: bool) -> None:
    """The instance's own backup `file` with everything that belongs to it. `migrate`: it may be of older code."""
    framework, then = frameworks.of(name), dict(built_code.codes(name).get(file, {}))
    origin = then.pop(COPY_OF, store.read_env(name).get(COPY_OF, ""))
    secrets = data.unseal(file, built_code.secrets_folder())
    with built_code.unpacked(file) as folder:
        _mark(job, name, file)
        if then:  # production's code, which a copy had
            built_code.use(job, name, then)
        copy = framework.put_back(time.strftime("%Y%m%d-%H%M%S"), secrets)
        _fill(job, name, framework, copy, folder, migrate=migrate)
    _finish(job, name, origin)


def _stay_off(job: Job, name: str) -> None:
    if not cut_off(name):  # it had started, and did not answer
        try:
            integrity.set_inputs(job, name, {frameworks.of(name).copying_key: IMPORTED})
        except Exception as error:  # noqa: BLE001 - stopped below all the same
            job.write(f"The instance could not be marked: {error}\n")
    built_code.stay_off(job, name)


# ------------------------------------------------------------------ going back


def _belong(name: str, origin: str) -> None:
    """Every backup the instance has now belongs to `origin` (COPY_OF), unless it is known to belong to another."""
    codes = built_code.codes(name)
    mine = [backup["file"] for backup in backups.own_backups(name) if COPY_OF not in codes.get(backup["file"], {})]
    STATE.update(name, code_then={**codes, **{file: {**codes.get(file, {}), COPY_OF: origin} for file in mine}})


def concerns(name: str, file: str) -> bool:
    """Whether backup `file` of the instance goes back this way: an import was cut off, or was between it and now."""
    return cut_off(name) or COPY_OF in built_code.codes(name).get(file, {})


def bring_back(job: Job, name: str, file: str, first: str) -> None:
    """Put a backup of the instance back, from before an import or after it. What is there now is kept in a backup of kind
    `first`, unless it is the rest of an import that was cut off."""
    job.expect(7)
    if not cut_off(name):
        try:
            saved: Iterable[str] = [_save(job, name, first)]
        except JobError as error:
            if first != "before-rollback":
                raise
            job.note(f"The current state could not be saved first ({error}); going on anyway.", "warning")
            saved = []
        _belong(name, store.read_env(name).get(COPY_OF, ""))
        for kept in saved:
            job.note(f"The state before is kept as {kept}")
    job.step(f"Restoring {file}")
    try:
        _put_back(job, name, file, migrate=True)
    except Exception as error:
        job.mark_failure()
        _stay_off(job, name)
        text = (
            f"The backup could not be put back. {_why(job, error)} The instance stays off, so that nothing runs on data that "
            "is not whole. Try again, or restore another of its backups."
        )
        raise JobError(text, hint=text) from error
    job.note(f"Restored {file}")
