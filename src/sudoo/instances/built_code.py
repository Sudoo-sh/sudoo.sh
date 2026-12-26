"""Instances whose code is in an image built on this server (Framework.built_image): creating, updating, backing up, restoring.

operations.py calls these for such an instance, in the place of its own steps, which change a folder of code. The new
image is built while the instance runs on the old one. Then the data is backed up, the image is exchanged and, unless
it is certain that no migration is needed, the data is migrated. When any of it fails, the old image comes back, with
the backup when the data may have been changed.
"""

from __future__ import annotations

import json
import logging
import secrets
import subprocess
import tempfile
import time
import zipfile
import zlib
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, NoReturn

from sudoo import engines, exposure, frameworks
from sudoo.config import settings
from sudoo.core import audit, build_reasons, jobs, slots, vault
from sudoo.core.hints import panel_hint
from sudoo.core.jobs import Job, JobError
from sudoo.core.state import STATE
from sudoo.engines.base import Engine
from sudoo.frameworks import data
from sudoo.frameworks.base import Framework, NoRoom
from sudoo.frameworks.copies import COPY_OF, Ask, SafeCopy
from sudoo.frameworks.data import Restore
from sudoo.frameworks.importing import IMPORTED
from sudoo.frameworks.update import Installation, NewCode, Step
from sudoo.instances import (
    app_updates,
    backups,
    deploy_queue,
    integrity,
    log_lines,
    monitor,
    public_link,
    sleeping,
    stages,
    store,
    undone_state,
    update_retries,
)
from sudoo.mailcatcher import panel as mail_catcher

DATABASE = "site"  # stands in a backup's file name where others have the database's name: there is one
log = logging.getLogger(__name__)

READY_SECONDS = 300.0
_CHECK_SECONDS = 3.0


def secrets_folder() -> Path:
    return settings.manager_dir / "backup-secrets"


@contextmanager
def _said(kept: str, project_id: str | None) -> Iterator[None]:
    """Building, before anything of the instance changes: a failure says what was missing, and what is in use now.
    Nothing about an app of another project than `project_id`, the instance's."""
    try:
        yield
    except JobError as error:
        from sudoo import projects  # late: projects/ uses this package
        from sudoo.repos import github

        def elsewhere(url: str) -> bool:
            owner = projects.by_repository(github.repo_name(url) or "")
            return owner is not None and str(owner["id"]) != (project_id or "")

        raise build_reasons.explained(error, kept, elsewhere) from error


# ------------------------------------------------------------------ creating


def create_instance(job: Job, plan: Mapping[str, Any], framework: Framework, engine: Engine) -> None:
    """Create an instance from `plan`, as operations._create does for one with a folder of code. The caller removes what
    was made when this fails."""
    name, title = str(plan["name"]), framework.name_with(app["name"] for app in plan["apps"])
    if plan.get("public_code"):  # code of a fork, which is read without the panel's access: the build reads with it
        raise JobError(f"a {title} instance cannot be made from the pull request of a fork")
    if plan.get("from_backup") or plan.get("from_production"):
        raise JobError(f"a new {title} instance cannot start from a backup yet")
    copied: Copied | None = None
    if plan.get("copy_of"):
        if plan.get("stage") == stages.PRODUCTION:
            raise JobError("a copy of production cannot be a production instance")
        job.expect(10)  # copying, images, preparing, database, preparing the copy, restoring, making safe, link, ...
        copied = _copy_with(
            job, str(plan["copy_of"]), framework, plan.get("project"), plan.get("app") or "", plan.get("branch") or ""
        )
        code = copied.code
    else:
        job.expect(8)  # code, images, preparing, database, installing, public link, starting, waiting
        if problem := framework.server_problem():  # it may have waited in the queue since it was accepted
            raise JobError("this server cannot make the instance now", hint=problem.text)
        job.step("Building the code")  # first: what is most likely to fail, before anything of the instance is there
        with _said("nothing", plan.get("project")):
            code = framework.first_code(job, plan["apps"], str(plan["version"]))
    engine.prepare_images(job, framework.images(str(plan["version"])))

    job.step("Preparing the instance")
    config = store.folder(name) / "config"
    config.mkdir(mode=0o700)
    engine.remove_leftovers(job, name)
    password = secrets.token_urlsafe(24)  # sealed below, never shown here
    job.mask(password)
    store.write_env(
        name,
        {
            frameworks.ENV_KEY: framework.manifest.id,
            **({engines.ENV_KEY: engine.kind} if engine.kind != engines.DOCKER else {}),
            **{key: str(port) for key, port in plan["ports"].items()},
            framework.built_image: code.image,
            **code.values,
            "GIT_BRANCH": plan.get("branch") or "",
            store.ADMIN_SEALED: vault.encrypt(password, store.admin_password_label(name)),
            "AUTO_UPDATE": str(plan["auto_update"]).lower(),
            "AUTO_UPGRADE": "false",  # there are no modules to upgrade one by one
            "AUTO_PAUSE": str(plan["auto_pause"]).lower(),
            "DELETE_AFTER_DAYS": plan["delete_after_days"],
            "CREATED_AT": int(time.time()),
            "CREATED_BY": plan.get("created_by", ""),
            "INSTANCE_ID": secrets.token_hex(16),
            "STAGE": plan.get("stage") or stages.DEFAULT,
            **({"PROJECT": plan["project"]} if plan.get("project") else {}),
            **({framework.copying_key: copied.name, COPY_OF: copied.name} if copied else {}),
        },
    )
    if plan.get("branch"):  # it follows its branch, whatever the default for other apps is
        store.update_env(name, **framework.choose_followed(store.read_env(name), {plan["app"]: True}))
    framework.prepare(config)
    install = framework.installation(store.read_env(name), password)
    store.update_env(name, **{store.ADMIN_LOGIN: install.login})
    STATE.update(name, last_visit=time.time(), paused=False, switched_off=False)
    engine.apply(job, name)
    _install(job, name, framework, install, copied, password)
    STATE.update(name, built_seconds=int(time.time() - job.started))
    job.note(f"Code: {(copied.branch if copied and copied.branch else code).summary}.")


def _install(
    job: Job, name: str, framework: Framework, install: Installation, copied: Copied | None, password: str
) -> None:
    """The data of an instance that has none, new or `copied`, and everything running."""
    title = framework.name_of(store.read_env(name))
    job.step("Starting the database")
    up(job, name, *install.start, timeout=900, ready=True)
    job.step("Preparing the copy" if copied else f"Installing {title}")
    for service, step in install.steps:
        run_once(job, name, service, step, settings.job_command_max_hours * 3600)
    if copied:
        _fill_safely(job, name, framework, copied, password)

    job.step("Creating the public link")
    url = public_link.open_link(name)
    if url:
        run_once(job, name, *framework.address(url), timeout=600)
    else:
        job.note("No public address yet: the instance gets one with its managed name or a custom domain.")

    job.step(f"Starting {title}")
    start(job, name)
    if copied:  # production's data was restored and works: what the health score calls a restore test
        STATE.update(name, rebuilt_at=time.time(), rebuilt_from=copied.name)
    job.result = {"name": name, "url": url, "login": install.login, "password": "", "db": ""}


# ------------------------------------------------------------------ a safe copy of production (frameworks/copies.py)


@dataclass(frozen=True, slots=True)
class Copied:
    """The data of a production instance, and the code it is of."""

    name: str
    env: dict[str, str]
    code: NewCode
    file: str  # the backup
    branch: NewCode | None = None  # the code of the branch the copy is for, once the data is there and safe


def _copy_with(
    job: Job, source: str, framework: Framework, project_id: str | None, app: str = "", branch: str = ""
) -> Copied:
    """As _copy, for an instance of `branch` with that branch's code of `app`: built first, because that is what is most
    likely to fail, and production is not copied for nothing."""
    code, before = None, store.read_env(source) if branch and store.exists(source) else {}
    if before:
        if problem := framework.server_problem():
            raise JobError("this server cannot make the instance now", hint=problem.text)
        job.step("Building the code")
        with _said("nothing", project_id):
            code = framework.branch_code(job, before, app, branch)
    copied = _copy(job, source, framework)
    if before and copied.env.get(framework.built_image) != before.get(framework.built_image):
        raise JobError("production got new code while it was copied", hint="Create the copy again.")
    return replace(copied, branch=code)


def _bring_in(job: Job, name: str, framework: Framework, code: NewCode) -> None:
    """Give a safe copy, which has production's code and data, the code of its branch, as production would get it. It
    still has its mark: when this fails nothing starts it, no visit either."""
    job.step("Taking the copy to the code of its branch")
    use(job, name, {framework.built_image: code.image, **code.values})
    if code.needs.migration.migrate:
        try:
            run_once(job, name, *framework.migration(), timeout=settings.job_command_max_hours * 3600)
        except JobError as error:
            raise JobError(
                f"production's data could not be taken to the code of the branch: {error}",
                hint="The log says why. Push a fix, then try again. Production was not changed.",
            ) from error


def _copy(job: Job, source: str, framework: Framework) -> Copied:
    from sudoo.projects import staging  # late: projects/ uses this package

    env = store.read_env(source) if store.exists(source) else {}
    if not env or frameworks.id_of(env) != framework.manifest.id or not stages.is_production(env):
        raise JobError("the instance to copy is not a production instance of the same application")
    job.mask_name(source)  # the lines of a failed step are for whoever may read this copy's logs
    file = staging.copy_of_production(job, source, named=False)["file"]
    now = store.read_env(source)
    if now.get(framework.built_image) != env.get(framework.built_image):
        raise JobError("production got new code while it was copied", hint="Create the copy again.")
    return Copied(source, now, framework.same_code(now), file)


def _fill_safely(job: Job, name: str, framework: Framework, copied: Copied, password: str) -> None:
    """Give the new instance the data of `copied`, with everything that reaches out switched off before any service of
    the application starts. Raises when one part fails: the instance then keeps its mark, and cannot start."""
    copy = framework.safe_copy(
        copied.env, stages.of(store.read_env(name)), time.strftime("%Y%m%d-%H%M%S"),
        data.unseal(copied.file, secrets_folder()),
    )  # fmt: skip
    with unpacked(copied.file) as folder:
        fill(job, name, framework, copy, folder, password=password, unchanged=" Production was not changed.")
    if copied.branch:
        _bring_in(job, name, framework, copied.branch)
        job.step("Checking that everything is off")  # the branch's own migration may have switched something on
        ask = _asker(job, name, framework, " Production was not changed.")
        for done in copy.clean(ask):
            job.write(f"{done}\n")
        copy.check(ask)
    # the services of the copy never saw another network: they are made anew once it is safe
    engines.of(name).take_down(job, name)
    integrity.set_inputs(job, name, {framework.copying_key: ""})
    for note in copy.notes:
        job.note(note, "warning")
    job.note("This is a copy of production. What reaches out was switched off before it started.")


def _asker(job: Job, name: str, framework: Framework, unchanged: str) -> Ask:
    """Runs a command with a text as its input in a service that holds the data, and gives what it said."""

    def ask(service: str, command: tuple[str, ...], text: str) -> str:
        if service not in framework.data_services:
            raise JobError(f"{service} may not run while a copy is made")
        done = subprocess.run(
            engines.of(name).exec_cmd(name, service, *command, stdin=True),
            input=text,
            capture_output=True,
            text=True,
            timeout=settings.job_command_max_hours * 3600,
        )
        if done.returncode:
            job.write(done.stderr[-2000:])
            raise JobError("the data could not be made safe", hint=f"The log says why.{unchanged}")
        return done.stdout

    return ask


def fill(
    job: Job, name: str, framework: Framework, copy: SafeCopy, folder: Path, *, password: str = "",
    migrate: bool = False, unchanged: str = "",
) -> None:  # fmt: skip
    """The files in `folder` into an instance of which only the services that hold the data run, through the steps of
    `copy`. `password`: the administrator gets it; `migrate`: the data may be of older code than the instance's, so it is
    migrated, in a container of its own as every step here; `unchanged`: what to say was not touched when it fails."""
    engine, hours = engines.of(name), settings.job_command_max_hours * 3600
    ask = _asker(job, name, framework, unchanged)
    for service, step in copy.configure:
        run_once(job, name, service, step, 600)
    job.step("Restoring the data")
    _put(job, name, copy.restore, folder, lambda *args, stdin=False: engine.run_cmd(name, copy.restore.service, *args),
         lambda step: run_once(job, name, copy.restore.service, step, hours))  # fmt: skip
    if copy.cleans:
        job.step("Switching off what reaches out")
    if migrate:
        if copy.settle:  # before any code of the application sees the data
            copy.settle(ask)
        job.step("Migrating the data to the instance's code")
        run_once(job, name, *framework.migration(), timeout=hours)
        if copy.cleans:
            job.step("Checking that everything is off")
    for done in copy.clean(ask):
        job.write(f"{done}\n")
    if password:
        run_once(job, name, *framework.admin_password(password), timeout=600)
    copy.check(ask)


def refresh_problem(name: str) -> str | None:
    """Why instance `name` cannot be refreshed from production now, as people read it; None: it can. Which instance it
    is a copy of is not for everybody who sees the copy, so it is not named."""
    env = store.read_env(name)
    source = env.get(COPY_OF, "")
    if not source:
        return f"{name} is not a safe copy of a production instance."
    if stages.is_production(env):
        return f"{name} is a production instance now: its data is not replaced."
    if source == IMPORTED:
        return f"{name} has imported data: it is not a copy of a production instance."
    if not store.exists(source):
        return f"The production instance {name} is a copy of does not exist any more."
    found = store.read_env(source)
    if not stages.is_production(found) or frameworks.id_of(found) != frameworks.id_of(env):
        return f"What {name} is a copy of is not a production instance of the same application any more."
    return None


def refresh(job: Job, name: str) -> None:
    """Make the safe copy `name` anew in its place: production's data and code of now, through the same steps as a new
    copy. Its name, address, settings and administrator password stay. A copy whose making failed can be refreshed too;
    when this fails, it is left stopped and with its mark, so nothing starts it."""
    if problem := refresh_problem(name):
        raise JobError(problem)
    job.expect(10)
    framework, engine, env = frameworks.of(name), engines.of(name), store.read_env(name)
    app, branch = _followed_branch(name)
    copied = _copy_with(job, env[COPY_OF], framework, env.get("PROJECT"), app, branch)
    engine.prepare_images(job, framework.images(framework.version_of(copied.env)))
    if not integrity.unfinished(name) and settings.copy_refresh_backup:
        job.step("Saving the current state first")
        try:
            saved = last_state(job, name, "before-restore")
        except BaseException:
            as_it_was(job, name)
            raise
        _remember_code(name, saved, _code_of(framework, env))
        job.note(f"The state before is kept as {', '.join(path.name for path in saved)}")
    password = store.admin_password(name)
    job.mask(password)

    job.step("Preparing the instance")
    job.safe_point(last=True)
    marked = False
    try:
        # Copying may have waited for half an hour: looked at again, together with the mark. A change of the stage holds
        # the same lock, so it is either seen here or refused because of the mark.
        with slots.ADMISSION:
            if problem := refresh_problem(name):
                raise JobError(problem)
            # the mark comes first: from here on nothing starts this instance until it is safe again
            integrity.set_inputs(
                job, name, {framework.copying_key: copied.name, framework.built_image: copied.code.image}
            )
            marked = True
        store.update_env(name, **copied.code.values)
        mail_catcher.detach(name)
        engine.remove(job, name)  # its data too: nothing of the earlier copy is left among the new one's
        right_networks(job, name)  # production's data never gets onto a network that could not be removed
        engine.apply(job, name)
        STATE.update(name, last_visit=time.time(), paused=False, switched_off=False)
        _install(job, name, framework, framework.installation(store.read_env(name), password), copied, password)
    except Exception as error:
        job.mark_failure()
        if integrity.unfinished(name):
            stay_off(job, name)
            raise JobError(
                f"the copy could not be refreshed: {error}",
                hint="It stays off, so that it cannot act for production. Refresh it again, or delete it. Production was "
                "not changed.",
            ) from error
        if not marked:
            as_it_was(job, name)
        raise
    job.note(f"Code: {(copied.branch or copied.code).summary}.")
    clean_up(job, framework)


def _followed_branch(name: str) -> tuple[str, str]:
    """(the project's app, the branch) of an instance of a project's branch; ("", "") for any other."""
    from sudoo.projects import repository_app  # late: projects/ uses this package

    found = repository_app.of_instance(name)
    return (found[2], store.read_env(name)["GIT_BRANCH"]) if found else ("", "")


def stay_off(job: Job, name: str) -> None:
    try:
        engines.of(name).take_down(job, name)
    except Exception as error:  # noqa: BLE001 - the mark keeps it from starting; why it failed is what people need
        job.write(f"The instance could not be stopped: {error}\n")
    monitor.mark_stopped(name)


def must_be_finished(name: str) -> None:
    """Raises JobError for a copy of production that was not made safe: starting it could write to production's
    customers."""
    if integrity.unfinished(name):
        if not frameworks.of(name).built_image:
            raise JobError(
                "the copy of another instance's data was not finished here, so this instance is not started",
                hint="It may still hold personal data, and what lets it write e-mails and call other services for the "
                "other instance. Rebuild it from production if it is a staging instance, restore a backup into it, or "
                "delete it.",
            )
        if store.read_env(name).get(frameworks.of(name).copying_key) == IMPORTED:
            raise JobError(
                "the import into this instance was not finished, so it is not started",
                hint="Its data is not whole. Roll back to what it held before, restore a backup, or import again.",
            )
        raise JobError(
            "this copy of production was not finished, so it is not started",
            hint="It may still hold what lets it write e-mails and call other services for production. Refresh it "
            "from production, or delete it.",
        )


STOP_UNFINISHED = "Stop the unfinished copy"
STOP_IMPORT = "Stop the instance of an unfinished import"
_stopped_at: dict[str, float] = {}  # tried again after COPY_STOP_RETRY_SECONDS


def _not_to_run(name: str) -> list[str]:
    """What runs of an unfinished copy, or of an instance whose import was cut off, beside the services that hold its
    data; [] for every other instance."""
    if not integrity.unfinished(name):
        return []
    return sorted(engines.of(name).services_running(name) - set(frameworks.of(name).data_services))


def stop_unfinished(name: str) -> None:
    """Called by the regular check, the first time when the panel starts (integrity.check_all): stop an unfinished copy
    whose application runs, as the automatic repair of versions before 3.18.0 could start it, and an instance whose
    import was cut off (site_import.cut_off), which has the same mark."""
    from sudoo.instances import site_import  # late: it uses this module

    tried = _stopped_at.get(name)
    if tried is not None and time.monotonic() - tried < settings.copy_stop_retry_seconds:
        return
    if not _not_to_run(name):
        return
    _stopped_at[name] = time.monotonic()
    title = STOP_IMPORT if site_import.cut_off(name) else STOP_UNFINISHED
    jobs.start(name, title, "pause", _stop_unfinished, name, user="system")


def _stop_unfinished(job: Job, name: str) -> None:
    from sudoo.instances import site_import  # late: it uses this module

    services = _not_to_run(name)  # asked again: a refresh may have finished it while this waited
    if not services:
        return
    job.step("Stopping the instance")
    engines.of(name).stop(job, name, *services)
    monitor.mark_stopped(name)
    if site_import.cut_off(name):
        audit.record("system", None, "instance of an unfinished import stopped", name, detail=", ".join(services))
        job.note(
            "The import into this instance was not finished, but it was running, so it was stopped. Its data is not "
            "whole. Roll back to what it held before, restore a backup, or import again.",
            "warning",
        )
        return
    audit.record("system", None, "unfinished copy stopped", name, detail=", ".join(services))
    job.note(
        "This copy of production was not finished, but it was running, so it was stopped. It may still hold what lets "
        "it write e-mails and call other services for production. Refresh it from production, or delete it.",
        "warning",
    )


# ------------------------------------------------------------------ running


def up(job: Job, name: str, *services: str, **options: Any) -> None:
    """Start services. When that fails, the log of the job gets the last lines of those that failed: the engine only
    says which one ended, and their output goes with them when they are made anew. Of an unfinished copy only what
    holds the data is started, whoever asks."""
    engine = engines.of(name)
    if not services or set(services) - set(frameworks.of(name).data_services):
        must_be_finished(name)
    try:
        engine.up(job, name, *services, **options)
    except JobError:
        try:
            said = engine.last_words(name, max(settings.failure_log_lines, 1))
        except Exception as error:  # noqa: BLE001 - what failed first is what people need to read
            said = {"the services": f"could not be read: {error!r}"}
        for service, text in said.items():
            job.write(f"\nThe last lines of {service}:\n{log_lines.hide(text).strip()}\n")
        raise


def start(job: Job, name: str, strict: bool = False) -> None:
    """Start every service with the current settings and wait until the instance answers; with `strict` it has to."""
    must_be_finished(name)
    right_networks(job, name)
    engines.of(name).apply(job, name)
    exposure.ensure(name)
    up(job, name, timeout=900, orphans=True)
    if not sleeping.at_work(job, name):
        STATE.update(name, paused=False, switched_off=False, **{sleeping.WOKEN: None})
        STATE.record_visit(name)
    wait(job, name, strict)


def right_networks(job: Job, name: str) -> None:
    """Remove the networks of an instance that are open where they have to be closed, or the other way: starting it
    keeps a network that is there. Such an instance is taken down, so the caller has to start it. Raises when a
    network cannot be removed: the instance then stays stopped."""
    engine = engines.of(name)
    if not engine.networks_differ(name):
        return
    engine.take_down(job, name)
    if engine.networks_differ(name):
        raise JobError("the instance's network could not be made anew, so it is not started")
    engine.apply(job, name)


CLOSE_COPY = "Close the copy's network"
_CLOSE_PASSES, _CLOSE_PAUSE = 10, 60.0


def _runs_open(name: str) -> bool:
    """Whether `name` is a copy of production that runs on a network with a way out though the settings give it none:
    made before 3.17.1, or while FRAPPE_STAGING_OUTGOING was on. Raises JobError when that cannot be told."""
    env = store.read_env(name)
    if not env.get(COPY_OF) or stages.is_production(env) or any(STATE.get(name).get(mark) for mark in sleeping.MARKS):
        return False
    framework = frameworks.of(name)
    if not framework.built_image or env.get(framework.copying_key):
        return False
    engine = engines.of(name)  # what is stopped stays so, whoever stopped it: its next start closes the network
    return engine.networks_differ(name) and engine.runs(name)


def close_copies() -> None:
    """Once when the panel starts: start each copy that runs on an open network again, one after the other, which
    closes it. No other instance is touched. One that may not start now (a limit) is tried again a few times; after the
    last, a failed job says that its network may still be open, and the panel's next start tries again."""
    from sudoo.instances import capacity, operations  # late: operations imports this module

    tried: set[str] = set()
    waiting: dict[str, str] = {}
    for turn in range(_CLOSE_PASSES):
        if turn:
            time.sleep(_CLOSE_PAUSE)
        waiting = {}
        for name in set(store.names()) - tried:
            try:
                if not _runs_open(name):
                    continue
            except JobError as error:
                waiting[name] = str(error)
                continue
            except Exception as error:  # noqa: BLE001 - the others are looked at all the same
                log.warning("The network of %s could not be checked: %s", name, error)
                continue

            def begin(name: str = name) -> Job:
                return jobs.start(name, CLOSE_COPY, "restart", operations.restart, name, holds_slot=True)

            job, why = capacity.start_admitted(name, begin)
            if job is None:
                waiting[name] = str(why)
                continue
            tried.add(name)
            while job.finished is None:
                time.sleep(0.2)
        if not waiting:
            return
    for name, reason in waiting.items():
        jobs.start(name, CLOSE_COPY, "restart", _still_open, reason)


def _still_open(job: Job, reason: str) -> None:
    job.step("Closing the network")
    raise JobError(
        f"this copy of production may still reach other services: its network could not be closed ({reason})",
        hint=f"This copy of production may still reach other services, because its network could not be closed: "
        f"{reason}. Restart it, or pause it until that is solved: its network is closed when it starts. The panel tries "
        "again when it starts the next time.",
    )


def wait(job: Job, name: str, strict: bool = False) -> None:
    """Wait until the instance answers; when it does not in time: a warning, or with `strict` a failed step."""
    framework = frameworks.of(name)
    until, env = time.monotonic() + READY_SECONDS, store.read_env(name)
    title = framework.name_of(env)
    job.step(f"Waiting for {title} to be ready")
    while not framework.answers(env):
        if time.monotonic() >= until:
            if strict:
                raise JobError(f"{title} did not answer after it was started")
            job.note(f"{title} is taking longer than usual to answer.", "warning")
            return
        time.sleep(_CHECK_SECONDS)
    monitor.mark_running(name)


def _only(job: Job, name: str, service: str) -> None:
    """Stop the instance and start `service` with what it needs: no visitor and no background job in between."""
    must_be_finished(name)
    engines.of(name).stop(job, name, timeout=900)
    right_networks(job, name)
    up(job, name, service, timeout=900)


def last_state(job: Job, name: str, kind: str) -> list[Path]:
    """Back up what is about to be migrated or replaced, with nobody using the instance any more: what is written
    after this backup would be lost when it is put back. The instance stays stopped; when the backup fails, the caller
    has to start it again (as_it_was)."""
    nobody_writes(job, name)
    return backups.create(job, name, kind)


def nobody_writes(job: Job, name: str) -> None:
    """Stop everything that writes the instance's data, whatever its services are, and keep what a backup needs."""
    _only(job, name, frameworks.of(name).backup(name, time.strftime("%Y%m%d-%H%M%S")).service)


def as_it_was(job: Job, name: str) -> None:
    """Nothing was changed, but the instance was stopped for a backup that failed: running again, or asleep again.
    Never raises: why the backup failed is what people need to read."""
    job.mark_failure()
    if sleeping.at_work(job, name):
        return  # sleeping.after_work stops it
    try:
        if any(STATE.get(name).get(mark) for mark in sleeping.MARKS):
            engines.of(name).stop(job, name)
            monitor.mark_stopped(name)
            return
        job.step(f"Starting {frameworks.title_of(name)}")
        right_networks(job, name)
        up(job, name, timeout=900, orphans=True)
        wait(job, name)
    except Exception as error:  # noqa: BLE001 - said in the log
        job.write(f"The instance could not be started again: {error}\n")


def set_admin_password(job: Job, name: str, password: str) -> None:
    """Give the administrator of the instance this password. A sleeping instance sleeps again afterwards."""
    must_be_finished(name)
    asleep = any(STATE.get(name).get(mark) for mark in sleeping.MARKS)
    service, step = frameworks.of(name).admin_password(password)
    with sleeping.after_work(job, name, asleep):
        up(job, name, service, timeout=900, recreate=False)
        _run(job, name, service, step, 600)


def _password_of_now(job: Job, name: str, file: str) -> None:
    """After backup `file` was put back: when the panel changed the administrator's password since, the data has an
    older one than the panel shows, so it gets that again. Otherwise nothing: people may have set one of their own."""
    env, taken = store.read_env(name), backups.FILE_RE.match(file)
    if not taken or store.admin_password_state(env) != "sealed":
        return
    if float(env.get(store.ADMIN_CHANGED) or 0) < time.mktime(time.strptime(taken["stamp"], "%Y%m%d-%H%M%S")):
        return
    try:
        set_admin_password(job, name, store.admin_password(name, env))
    except Exception as error:  # noqa: BLE001 - the data is back, which matters more
        job.write(f"The administrator's password was not set: {error}\n")
        job.note("The administrator has the password from the time of the backup, not the one shown under Access: "
                 "set a new one there.", "warning")  # fmt: skip


def _input(name: str, step: Step) -> str:
    if not step.secret:
        return step.stdin
    return (store.folder(name) / "config" / step.secret).read_text().strip() + "\n" + step.stdin


def _run(job: Job, name: str, service: str, step: Step, timeout: float) -> None:
    text = _input(name, step)
    job.run(
        engines.of(name).exec_cmd(name, service, *step.command, stdin=bool(text)), timeout=timeout, input=text or None
    )


def tell_address(job: Job, name: str, url: str) -> None:
    """Tell the instance its public address; the service that is asked is started when it is not running."""
    from sudoo.instances import operations  # late: operations imports this module

    service, step = frameworks.of(name).address(url)
    job.step(f"Telling {frameworks.title_of(name)} its new address")
    with sleeping.after_work(job, name, operations._paused(name)):
        up(job, name, service, timeout=900)
        _run(job, name, service, step, 60)
    job.note(f"The public address is now {url}.")


def run_once(job: Job, name: str, service: str, step: Step, timeout: float) -> None:
    """The step in a new container of the service, which need not run."""
    job.run(engines.of(name).run_cmd(name, service, *step.command), timeout=timeout, input=_input(name, step) or None)


# ------------------------------------------------------------------ updating


def update(job: Job, name: str, paused: bool, releases: Mapping[str, str] | None = None) -> None:
    """Get the newest code, as operations.update_code does for an instance with a folder of code. `releases`: these
    apps at these releases instead, with a backup first whatever SAFE_UPDATES says."""
    must_be_finished(name)
    framework, env = frameworks.of(name), store.read_env(name)
    safe = stages.safe_updates(env) or releases is not None
    pushed = releases is None and job.details.get("build") == "push"  # the followed apps only (app_updates.py)
    if pushed:
        job.step("Building the newest code")
        try:
            new = _pushed(job, name, framework, env)
        except _LeftAlone:
            return
    elif releases is None:
        job.step("Building the newest code")
        with _said("version", env.get("PROJECT")):
            new = framework.new_code(job, name, env)
    else:
        job.step("Building the code")
        with _said("version", env.get("PROJECT")):
            new = framework.code_at(job, env, releases)
    if new is None:
        job.note("Already up to date: there is nothing new.")
        STATE.update(name, update_failed=None)
        return
    failed = STATE.get(name).get("update_failed") or {}
    if not pushed and job.user == "system" and failed.get("target") == new.target:
        job.note(
            "The update to this code failed before and the instance was put back, so it is not tried again "
            "automatically. Push a fix, or use Get latest code to try it again."
        )
        return
    migrate = new.needs.migration.migrate
    job.note(f"New code: {new.summary}.")
    for reason in new.needs.reasons:
        job.write(f"Migration, {reason.migration.value}: {reason.path}: {reason.why}\n")
    job.safe_point(last=True)
    with sleeping.after_work(job, name, paused):
        _exchange(job, name, framework, new, migrate, safe, pushed)
    STATE.update(name, update_failed=None)
    clean_up(job, framework)


def switch_branch(job: Job, name: str, app: str, branch: str, stopping: Callable[[], None] = lambda: None) -> None:
    """Give the instance the code of `app` from another branch, with a backup first and everything put back when it fails,
    the branch too. `stopping`: called once the code is built, before anything of the instance changes."""
    must_be_finished(name)
    framework, env = frameworks.of(name), store.read_env(name)
    job.step("Building the code of the branch")
    with _said("version", env.get("PROJECT")):
        new = framework.branch_code(job, env, app, branch)
    if new is None:
        job.note("It runs this branch already: there is nothing to change.")
        return
    job.note(f"New code: {new.summary}.")
    for reason in new.needs.reasons:
        job.write(f"Migration, {reason.migration.value}: {reason.path}: {reason.why}\n")
    job.safe_point(last=True)
    stopping()
    asleep = any(STATE.get(name).get(mark) for mark in sleeping.MARKS)
    with sleeping.after_work(job, name, asleep):
        code = replace(new, values={**new.values, "GIT_BRANCH": branch})
        _exchange(job, name, framework, code, code.needs.migration.migrate, safe=True)
    STATE.update(name, update_failed=None, branch_missing=False)
    clean_up(job, framework)


class _LeftAlone(Exception):
    """An update nobody asked for ends without doing anything; the job says why."""


def _pushed(job: Job, name: str, framework: Framework, env: Mapping[str, str]) -> NewCode | None:
    """The newest code of the followed apps, for an update after a push. What failed is kept (update_retries.py), so that
    the regular check does not ask for the same code again and again. Raises _LeftAlone when there is nothing to do."""
    by_itself, target = job.user == "system", ""

    def leave(why: str) -> NoReturn:
        job.note(why)
        raise _LeftAlone

    def wanted(found: str) -> bool:
        nonlocal target
        target = found
        if by_itself and update_retries.settled(name, found):
            again = "yet" if update_retries.will_try(name) else "automatically"
            leave(
                f"The update to this code failed before, so it is not tried again {again}. Push a fix, or use Get latest "
                "code to try it again."
            )
        job.safe_point()
        return True

    if by_itself and app_updates.refused(name):
        leave("This instance is not updated by itself now, so nothing was changed.")
    stage = "building the new code"
    try:
        with _said("version", env.get("PROJECT")):
            try:
                return framework.pushed_code(job, name, env, wanted)
            except NoRoom as error:
                if by_itself and deploy_queue.wait_for_room(job, error.problem):
                    leave("The server has no room to build the new code now. The update waits until it has.")
                raise
            except JobError as error:
                if build_reasons.connection(error):
                    stage = update_retries.DOWNLOAD
                raise
    except JobError as error:
        if not target:  # the branches could not be read: the next check reads them again
            raise
        raise _kept(job, name, target, stage, error.hint or str(error), error, changed=False) from error


def _kept(job: Job, name: str, target: str, stage: str, said: str, error: Exception, changed: bool) -> JobError:
    """Keep that the update to `target` failed at `stage`, and whether it is tried again; the error to raise."""
    retry, again = update_retries.after_failure(name, target, stage)
    message = f"{said} {again}".strip()
    info = error.info if isinstance(error, JobError) else None
    missing = {"build": info} if info and info.get("key") == build_reasons.KEY else {}
    STATE.update(
        name,
        update_failed={
            "target": target, "message": message, "at": time.time(), "job": job.id, "rolled_back": not changed, **retry,
            **missing,
        },
    )  # fmt: skip
    audit.record(job.user, None, "update failed" if changed else "update failed, instance not changed", name, ok=False,
                 detail=message)  # fmt: skip
    app_updates.tell(job, name, target, message)
    return JobError(str(error), hint=message, info=info)


def _exchange(
    job: Job, name: str, framework: Framework, new: NewCode, migrate: bool, safe: bool, pushed: bool = False
) -> None:
    env, title = store.read_env(name), framework.name_of(store.read_env(name))
    before = {key: env.get(key, "") for key in (framework.built_image, *new.values)}
    saved: list[Path] = []
    stage, touched, started = app_updates.BACKUP, False, False
    try:
        if safe:
            job.step("Backing up the data before the update")
            # without a migration the data is never put back: no need to stop the instance for the backup
            saved = (last_state if migrate else backups.create)(job, name, "before-update")
        stage = "exchanging the image"
        use(job, name, {framework.built_image: new.image, **new.values})
        if migrate:
            stage, touched = "migrating the data", True
            job.step("Migrating the data to the new code")
            service, step = framework.migration()
            _only(job, name, service)
            _run(job, name, service, step, settings.job_command_max_hours * 3600)
        stage = f"starting {title}"
        job.step(f"Starting {title}")
        started = True
        start(job, name, strict=safe)
    except Exception as error:
        if safe and not saved and migrate:
            as_it_was(job, name)
        if not safe or not saved:  # nothing was changed yet, or there is nothing to put back
            if not pushed:
                raise
            changed = stage != app_updates.BACKUP
            said = f"The update failed at {stage}" + ("." if changed else "; the instance was not changed.")
            raise _kept(job, name, new.target, stage, said, error, changed) from error
        _put_back(job, name, before, saved if touched else [], saved, new.target, stage, error, started)


def use(job: Job, name: str, values: dict[str, str]) -> None:
    key = frameworks.of(name).built_image
    store.update_env(name, **{k: v for k, v in values.items() if k != key})
    integrity.put_back_images(job, name, {key: values[key]})  # in the record too, which decides


def _put_back(
    job: Job,
    name: str,
    before: dict[str, str],
    restore: list[Path],
    saved: list[Path],
    target: str,
    stage: str,
    error: Exception,
    started: bool,
) -> None:
    """The image from before, the backup when the data may have changed, and the instance started. What was written
    since it `started` on the new code is kept first, in a backup of its own (undone_state.py). Always raises."""
    job.mark_failure()
    job.write(f"\nThe update failed ({error}); putting the instance back.\n")
    written = ""
    if restore and started:  # on the new code still, which its data is of
        undone_state.stop(job, name)  # when that fails, _load stops it again before the restore
        written = undone_state.keep(job, name, restore, "update")
    job.step("Putting the instance back")
    problem = ""
    try:
        use(job, name, before)
        for path in restore:
            _load(job, name, path.name)
        start(job, name, strict=True)
    except Exception as undo_error:  # noqa: BLE001 - said in the job's message, which ends it
        problem = str(undo_error) or type(undo_error).__name__
        job.write(f"Putting the instance back failed: {problem}\n")
    if problem:
        files = [path.name for path in saved]
        message = (
            f"The update failed at {stage}, and putting the instance back failed too. The backup taken before the "
            f"update is kept for a restore by hand: {', '.join(files)}."
        )
        kept = list(STATE.get(name).get("keep_backups") or [])
        STATE.update(name, keep_backups=kept + [file for file in files if file not in kept])
    else:
        message = f"The update failed at {stage}; the instance was put back to the code it had."
    message += written
    STATE.update(
        name,
        update_failed={
            "target": target, "message": message, "at": time.time(), "job": job.id, "rolled_back": not problem,
        },
    )  # fmt: skip
    audit.record(job.user, None, "update failed, instance put back" if not problem else "update failed, rollback failed",
                 name, ok=False, detail=message)  # fmt: skip
    if job.details.get("build") == "push":
        app_updates.tell(job, name, target, message)
    job.write(panel_hint(message))
    raise JobError(message) from error


# ------------------------------------------------------------------ images nobody needs


def clean_up(job: Job, framework: Framework) -> None:
    """Remove the images of `framework` that no instance needs. Never fails the job: they only take space."""
    try:
        envs = [store.read_env(name) for name in store.names()]
        removed = framework.clean_up_images(
            [*envs, *(code for name in store.names() for code in codes(name).values())],
            lambda: _others_at_work(job, framework),
        )
    except Exception as error:  # noqa: BLE001 - tried again after the next update
        job.write(f"Images that are not needed any more could not be removed: {error}\n")
        return
    if removed:
        job.write(f"Removed images that are not needed any more: {', '.join(removed)}\n")


def _others_at_work(job: Job, framework: Framework) -> bool:
    """Whether another job of an instance of `framework` waits or runs: it may have built an image, or need the one from
    before when it fails, and only that job knows. The images are looked at again after the next update."""

    def its(other: Job) -> bool:
        if other.kind == "create":
            return (other.details.get("framework") or frameworks.DEFAULT) == framework.manifest.id
        return (
            store.exists(other.instance) and frameworks.id_of(store.read_env(other.instance)) == framework.manifest.id
        )

    return any(other.id != job.id and its(other) for other in jobs.live() if not jobs.is_panel_job(other.instance))


# ------------------------------------------------------------------ backups


def create(job: Job, name: str, facts: dict[str, str], stamp: str, kind: str) -> Path:
    """Write one backup of the instance (backups.create); its secret files are kept apart, encrypted."""
    must_be_finished(name)
    framework, engine = frameworks.of(name), engines.of(name)
    plan = framework.backup(name, stamp)
    target = settings.backups_dir / f"{name}__{DATABASE}__{stamp}__{kind}.zip"
    up(job, name, plan.service, timeout=900, recreate=False)
    about = {
        **{key: value for key, value in facts.items() if value or key in ("project", "branch")},
        "framework": framework.manifest.id, "instance": name, "created_by": "Sudoo",
    }  # fmt: skip
    with tempfile.TemporaryDirectory(dir=settings.backups_dir) as temporary:
        folder = Path(temporary)
        try:
            job.run(engine.exec_cmd(name, plan.service, *plan.command), timeout=settings.job_command_max_hours * 3600)
            for file in plan.files:
                command = engine.exec_cmd(name, plan.service, "cat", "--", file.path)
                backups._run_to_file(command, folder / file.name, f"the copy of {file.name}")
        finally:
            job.run_unchecked(engine.exec_cmd(name, plan.service, *plan.clean_up), timeout=600)
        # the secrets first: a backup without them would look complete
        data.seal(target.name, folder, plan, secrets_folder())
        try:
            data.pack(target, folder, plan, about)
        except BaseException:
            data.forget(target.name, secrets_folder())
            raise
    _sweep(job)
    job.write(f"Backup written: {target.name} ({target.stat().st_size // 1024} KB)\n")
    return target


def is_whole(file: str) -> bool:
    """Whether every file in the backup `file` is the one that was saved. A backup of a framework with a folder of code
    lists no files of its own: the archive's checksums say it, and its database has to be in it."""
    path = settings.backups_dir / file
    try:
        with zipfile.ZipFile(path) as archive:
            about = json.loads(archive.read("manifest.json"))
            if "files" not in about:  # backups._backup_database
                return "dump.sql" in archive.namelist() and archive.testzip() is None
        data.verify(path)
    except (ValueError, KeyError, TypeError, OSError, EOFError, zipfile.BadZipFile, zlib.error):  # and BackupError
        return False
    return True


def rename_backup(name: str, file: str, new: str, without_secrets: bool = False) -> bool:
    """Give the backup `file` of the instance another name, with its secrets and the code it was made with. Secrets
    that cannot be read stop it, unless `without_secrets`; returns whether they went along."""
    readable = True
    try:
        data.rename(file, new, secrets_folder())  # first: a backup without them would look complete
    except (vault.VaultError, ValueError) as error:
        if not without_secrets:
            raise JobError(f"the passwords kept apart for the backup {file} cannot be read") from error
        readable = False
    known, state = codes(name), STATE.get(name)
    if file in known:  # before it has the name, too: a panel that stops in between still knows the code
        STATE.update(name, code_then={**known, new: known[file]})
    (settings.backups_dir / file).rename(settings.backups_dir / new)
    if file in (state.get("keep_backups") or []):
        STATE.update(name, keep_backups=[new if one == file else one for one in state["keep_backups"]])
    if state.get("import_saved") == file:  # an import that was cut off goes back to it (site_import.SAVED)
        STATE.update(name, import_saved=new)
    if readable:
        data.forget(file, secrets_folder())
    return readable


def _sweep(job: Job) -> None:
    if not settings.backup_secrets_keep_days:
        return
    before = time.time() - settings.backup_secrets_keep_days * 86400
    here = {backup["file"] for backup in backups.all_backups()}
    for name in data.sweep(secrets_folder(), here, before):
        job.write(f"Removed the secrets of {name}, which is not on this server any more\n")


def restore(job: Job, name: str, file_name: str | None) -> None:
    """Put a backup of this instance back, the latest or `file_name`; what is there now is backed up first."""
    own = backups.own_backups(name)
    if file_name:
        wanted = [b for b in own if b["file"] == file_name]
    else:  # never the kept state of an update that was undone: only someone who chooses it
        wanted = [b for b in own if b["kind"] in backups.RESTORABLE and not backups.undone(b["file"])]
    if not wanted and file_name and any(b["file"] == file_name for b in backups.all_backups()):
        raise JobError(
            "this backup is of another instance, and is not restored here",
            hint="With its data this instance could write e-mails and call other services for the other one. Create a "
            "safe copy of production instead: everything that reaches out is switched off in it.",
        )
    if not wanted:
        raise JobError("There is no such backup of this instance to restore.")
    _bring_back(
        job, name, wanted[0]["file"], "before-rollback" if wanted[0]["kind"] == "before-restore" else "before-restore"
    )


def rollback(job: Job, name: str) -> None:
    """Put back the state from before the last restore, while it is kept."""
    snapshot = backups.rollback_snapshot(name)
    if not snapshot:
        raise JobError("There is nothing to roll back to.")
    _bring_back(job, name, snapshot[0]["file"], "before-rollback")
    STATE.update(name, rolled_back=snapshot[0]["file"])


def codes(name: str) -> dict[str, dict[str, str]]:
    """The code each kept state was made with (backup file: the .env values), where it was not the one that came after:
    a refreshed copy gets production's, which may be older than what it ran."""
    return {file: code for file, code in (STATE.get(name).get("code_then") or {}).items() if backups.path_of(file)}


def _code_of(framework: Framework, env: Mapping[str, str]) -> dict[str, str]:
    code = framework.same_code(env)
    return {**code.values, framework.built_image: code.image}


def _remember_code(name: str, saved: Iterable[Path], code: dict[str, str]) -> None:
    STATE.update(name, code_then={**codes(name), **{path.name: code for path in saved}})


def _bring_back(job: Job, name: str, file: str, first: str) -> None:
    from sudoo.instances import site_import  # late: it uses this module

    if site_import.concerns(name, file):
        site_import.bring_back(job, name, file, first)
        return
    must_be_finished(name)  # before its code changes: the way on is another refresh
    title = frameworks.title_of(name)
    framework, then = frameworks.of(name), codes(name).get(file)
    now = _code_of(framework, store.read_env(name)) if then else {}
    job.step("Saving the current state first")
    try:
        saved = last_state(job, name, first)
        if then:
            _remember_code(name, saved, now)
        job.note(f"The state before is kept as {', '.join(p.name for p in saved)}")
    except Exception as error:
        # a rollback goes on: that is the way back from a restore that failed halfway
        if first != "before-rollback" or not isinstance(error, JobError):
            as_it_was(job, name)
            raise
        job.note(f"The current state could not be saved first ({error}); going on anyway.", "warning")
    job.step(f"Restoring {file}")
    if then and then != now:
        use(job, name, then)
        job.note(f"The code of that time is back too: {framework.same_code(store.read_env(name)).summary}.")
    _load(job, name, file)
    # the backup may be of older code than the image has now
    service, step = framework.migration()
    job.step("Migrating the data to the instance's code")
    _run(job, name, service, step, settings.job_command_max_hours * 3600)
    _password_of_now(job, name, file)
    job.step(f"Starting {title}")
    start(job, name)
    job.note(f"Restored {file}")


def _load(job: Job, name: str, file: str) -> None:
    """The data of backup `file` in the place of the instance's. Only the restoring service runs afterwards."""
    engine = engines.of(name)
    kept_apart = data.unseal(file, secrets_folder())
    if not kept_apart:
        job.note("This server does not have the secrets of this backup: passwords saved in the instance cannot be read "
                 "and have to be entered again.", "warning")  # fmt: skip
    plan = frameworks.of(name).restore(name, time.strftime("%Y%m%d-%H%M%S"), kept_apart)
    with unpacked(file) as folder:
        _only(job, name, plan.service)
        _put(job, name, plan, folder, lambda *args, stdin=False: engine.exec_cmd(name, plan.service, *args, stdin=stdin),
             lambda step: _run(job, name, plan.service, step, settings.job_command_max_hours * 3600))  # fmt: skip


@contextmanager
def unpacked(file: str) -> Iterator[Path]:
    """The files of backup `file`, checked, in a folder that is removed afterwards."""
    path = backups.path_of(file)
    if path is None:
        raise JobError("the backup file is gone")
    with tempfile.TemporaryDirectory(dir=settings.backups_dir) as temporary:
        try:
            data.unpack(path, Path(temporary))
        except data.BackupError as error:
            raise JobError(str(error)) from error
        yield Path(temporary)


def _put(
    job: Job, name: str, plan: Restore, folder: Path, command: Callable[..., list[str]], run: Callable[[Step], None]
) -> None:
    """The files of `folder` into the instance, and the steps of `plan` with them. `command`: what runs a command where
    the service's files are; `run`: a step."""
    try:
        job.run(command("mkdir", "-p", "--", plan.folder), timeout=60)
        for wanted in plan.files:
            with (folder / wanted.name).open("rb") as content:
                write = command("sh", "-c", 'cat > "$1"', "-", wanted.path, stdin=True)
                backups._feed(write, content, wanted.name)
        for step in plan.steps:
            run(step)
    finally:
        job.run_unchecked(command("rm", "-rf", "--", plan.folder), timeout=600)
