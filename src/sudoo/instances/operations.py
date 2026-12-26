"""What the panel can do with an instance. Every function here runs as a job (see jobs.py): fn(job, ...).

Each function is one straight sequence of steps; a failing step raises JobError and the job stops there.
"""

from __future__ import annotations

import contextlib
import re
import secrets
import shutil
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from sudoo import addons as addons_sources
from sudoo import engines, exposure, frameworks
from sudoo.config import settings
from sudoo.core import events, failure_rules, vault
from sudoo.core.hints import panel_hint, specific_hint
from sudoo.core.jobs import Job, JobError
from sudoo.core.odoo_args import demo_args
from sudoo.core.shell import capture
from sudoo.core.state import STATE
from sudoo.frameworks.base import Image
from sudoo.instances import (
    backups,
    built_code,
    disk_use,
    gateway,
    integrity,
    managed_names,
    monitor,
    odoo,
    public_link,
    python_requirements,
    resources,
    restore_copy,
    sleeping,
    stages,
    store,
    undone_state,
    update_retries,
)
from sudoo.instances.store import compose
from sudoo.mailcatcher import panel as mail_catcher
from sudoo.repos import github, submodule_guard
from sudoo.repos.gitrepo import (
    PUBLIC_ENV,
    branch_on_github,
    changed_modules,
    git,
    module_folders,
    own_modules,
    public_only,
    snapshot,
)

# --------------------------------------------------------------------------- helpers


def refresh_addons_path(job: Job, name: str) -> None:
    """Point Odoo's addons_path at every folder of the repository that contains modules, then the linked products'
    (products/apply.py), then Enterprise.

    The instance's own modules come first, so one of them can replace an Enterprise module of the same name.
    """
    from sudoo.products import apply as products_apply  # late: products/ uses this package

    addons = store.addons_dir(name)
    paths = [
        odoo.CUSTOM_ADDONS_MOUNT if folder == addons else f"{odoo.CUSTOM_ADDONS_MOUNT}/{folder.relative_to(addons)}"
        for folder in module_folders(addons)
    ]
    paths += products_apply.addon_paths(name)
    if store.read_env(name)["EDITION"] == "enterprise":
        paths.append(odoo.ENTERPRISE_ADDONS_MOUNT)
    job.write(f"addons_path = {odoo.set_addons_path(name, paths)}\n")


def _remove_leftovers(job: Job, name: str) -> None:
    """Remove containers and volumes of an earlier instance with the same name, so nothing old is reused."""
    engines.of(name).remove_leftovers(job, name)


def _paused(name: str) -> bool:
    return not monitor.STATUS.get(name, {}).get("running") and bool(
        STATE.get(name).get("paused") or STATE.get(name).get("switched_off")
    )


def _wait_until_ready(job: Job, name: str, strict: bool = False) -> None:
    """Wait until Odoo answers. When it does not in time: a warning, or with `strict` a failed step."""
    env = store.read_env(name)
    if odoo.wait_until_ready(env["ODOO_PORT"], 240, **odoo.host_option(env)):
        monitor.mark_running(name)
    elif strict:
        raise JobError("Odoo did not answer after it was started")
    else:
        job.note(
            "Odoo is taking longer than usual to answer. It may still be starting; check the logs if it does "
            "not come up in a few minutes.",
            "warning",
        )


def _start_odoo(job: Job, name: str, restart: bool = False, strict: bool = False) -> None:
    """Start the instance (database and Odoo), restart Odoo if asked, and wait until Odoo answers (with `strict`,
    the step fails when it does not in time).

    Its connector is started too, in case it was stopped, so the instance keeps its public link. A sleeping instance
    started only for the job's work (sleeping.after_work) keeps its mark, and that is no visit.
    """
    if frameworks.of(name).built_image:
        built_code.start(job, name, strict)
        return
    built_code.must_be_finished(name)
    refresh_addons_path(job, name)
    resources.write_conf(name)  # workers and limits in odoo.conf, as the compose file gets them
    mail_catcher.prepare(name)  # staging and development: e-mail goes to the mail catcher
    engines.of(name).apply(job, name)  # current settings and hardening; Compose recreates what changed
    python_requirements.ensure_site(job, name)  # libraries installed later import without a restart
    exposure.ensure(name)
    engines.of(name).up(job, name, timeout=900, orphans=True)
    if restart:
        engines.of(name).restart(job, name, "odoo")
    _catch_mail(job, name)
    if not sleeping.at_work(job, name):
        STATE.update(name, paused=False, switched_off=False, **{sleeping.WOKEN: None})
        STATE.record_visit(name)
    job.step("Waiting for Odoo to be ready")
    _wait_until_ready(job, name, strict)


@contextmanager
def another_instances_data(job: Job, name: str, db: str) -> Iterator[None]:
    """Around loading another instance's data into database `db` and making it harmless (neutralised, masked, with this
    instance's admin password). Until all of it is done nothing starts the instance (integrity.begin_copy): when a step
    fails, or the panel stops in the middle, it stays off."""
    integrity.begin_copy(name, db)
    try:
        yield
    except Exception:
        job.mark_failure()
        try:
            engines.of(name).stop(job, name)
        except Exception as error:  # noqa: BLE001 - the mark keeps it from starting; why it failed is what people need
            job.write(f"The instance could not be stopped: {error}\n")
        monitor.mark_stopped(name)
        job.note(
            f"{name} stays off: the copy of another instance's data was not finished here. Rebuild it from production if "
            "it is a staging instance, restore a backup into it, or delete it.",
            "warning",
        )
        raise
    integrity.copy_is_safe(name, [db])


def _catch_mail(job: Job, name: str) -> None:
    """Staging and development: the mail catcher on the instance's network, its own mail servers switched off."""
    if not mail_catcher.catches(store.read_env(name)):
        mail_catcher.detach(name)
        return
    odoo.wait_for_database(name)
    switched_off = mail_catcher.after_start(name)
    if switched_off:
        job.note(
            f"{switched_off} outgoing mail {'server was' if switched_off == 1 else 'servers were'} switched off: a "
            "staging or development instance sends its e-mail to the mail catcher (the Mail tab), never to real "
            "addresses.",
            "warning",
        )


# --------------------------------------------------------------------------- create and delete


def create(job: Job, plan: dict[str, Any]) -> None:
    """Create an instance from `plan` (see web/api_instances.py). On failure everything created is removed. With
    BUILD_PREFLIGHT on, the code access is checked first (repos/access_check.py): a problem fails the creation at
    once, in plain words, before any folder, image or container work."""
    name, folder = plan["name"], store.folder(plan["name"])
    if plan.get("repo") and settings.build_preflight:
        try:
            _check_code_access(job, plan)
        except BaseException:
            store.release_ports(plan["ports"])
            raise
    try:
        folder.mkdir(parents=True)  # claims the name; the cleanup below never touches another instance
    except FileExistsError as error:
        store.release_ports(plan["ports"])
        raise JobError("An instance with this name already exists. Choose another name.") from error
    try:
        _create(job, plan)
    except Exception:
        job.write("\nRemoving the half-created instance so the same name can be used again.\n")
        compose_file, env_file = folder / "docker-compose.yml", folder / ".env"
        kind = plan.get("engine") or engines.DOCKER

        def containers() -> None:
            if kind != engines.DOCKER:
                engines.named(kind).remove(job, name, timeout=300, checked=False)
            elif compose_file.exists():
                mail_catcher.detach(name)  # Docker keeps a network something is connected to
                engines.of(name).remove(job, name, timeout=300, checked=False)

        def link() -> None:
            if env_file.exists():  # they need its ports, in .env (written after the images and the code)
                gateway.remove(name)
                exposure.remove(name)

        undo: list[tuple[str, Callable[[], object]]] = [
            ("stop its containers", containers),
            ("remove its gateway and public link", link),
            ("remove its folder", lambda: shutil.rmtree(folder, ignore_errors=True)),
            ("forget its state", lambda: STATE.remove(name)),
            ("forget its configuration", lambda: integrity.forget(name)),
            ("remove its caught e-mails", lambda: mail_catcher.forget(name)),
        ]
        for what, step in undo:  # each one on its own: a failing one must not keep the others or the error away
            try:
                step()
            except Exception as error:  # noqa: BLE001 - reported in the log, the creation's own error follows
                job.write(f"Could not {what}: {error!r}\n")
        events.publish("instance.deleted", name, {"name": name})  # it was listed as "creating"; its job keeps the error
        raise
    finally:
        store.release_ports(plan["ports"])
    managed_names.wake()  # its managed name (every plan): asked for now


def _check_code_access(job: Job, plan: dict[str, Any]) -> None:
    """Fail the creation when the panel cannot read the repository, the branch is missing or a submodule's repository
    cannot be read (the same check as the New instance form; a remembered problem is checked again)."""
    from sudoo.repos import access_check, preflight

    if plan.get("public_code"):  # the check reads with the panel's access, the clone of this code does not
        return
    job.step("Checking the repository before the build")
    found = access_check.check(str(plan["repo"]), str(plan.get("branch") or "main"), trust_problems=False)
    if found["problems"]:
        preflight.stop(job, found["problems"][0])


INSTANCE_ID_RE = re.compile(r"^[0-9a-f]{32}$")


def planned_instance_id(plan: dict[str, Any]) -> str | None:
    """The INSTANCE_ID the panel planned for the instance (a move: the one the panel has on record for it), or None
    for a new one. Never taken from a backup: its manifest comes from wherever the backup was made."""
    found = str(plan.get("instance_id") or "")
    return found if INSTANCE_ID_RE.match(found) else None


def clone_branch(job: Job, plan: dict[str, Any], addons: Path) -> None:
    """Clone the plan's branch into `addons`. An instance created by itself for a new branch (plan["new_branch"])
    may start before GitHub shows the branch or its first commit: while git says so, it waits and tries again,
    PROJECT_NEW_BRANCH_COMMIT_TRIES times at most (PROJECT_NEW_BRANCH_COMMIT_WAIT_SECONDS, then twice as long each
    time), and then fails saying the branch was not available yet. Every other failure, and every other creation,
    fails at once as before."""
    tries = max(1, int(settings.project_new_branch_commit_tries)) if plan.get("new_branch") else 1
    wait = float(settings.project_new_branch_commit_wait_seconds)
    waited = 0.0
    for attempt in range(1, tries + 1):
        start = len(job.log)
        try:
            submodule_guard.clone(job, plan["repo"], plan["branch"], addons, public=bool(plan.get("public_code")))
            return
        except JobError as error:
            not_ready = bool(failure_rules.BRANCH_NOT_READY.search("".join(job.log[start:])))
            if not not_ready or tries == 1:
                raise
            if attempt == tries:
                raise JobError(
                    str(error),
                    hint=f"The branch {plan['branch']} was not available in the code repository yet after {tries} tries "
                    f"over about {round(waited)} seconds. If the branch was just created, create the instance again "
                    "from the branch page in a minute; otherwise check that the branch exists and has a commit.",
                ) from error
        shutil.rmtree(addons, ignore_errors=True)  # what the failed try left, so git can clone into it again
        delay = wait * 2 ** (attempt - 1)
        job.progress(f"The branch is not in the repository yet: trying again in {round(delay)} seconds ({attempt + 1} of "
                     f"{tries})")  # fmt: skip
        job.write(
            f"The branch {plan['branch']} is not in the repository yet; trying again in {round(delay)} seconds.\n"
        )
        time.sleep(delay)
        waited += delay


def _create(job: Job, plan: dict[str, Any]) -> None:
    engine = engines.named(plan.get("engine") or engines.DOCKER)
    framework = frameworks.named(plan.get("framework") or frameworks.DEFAULT)  # offered when it was asked for
    if framework.built_image:
        built_code.create_instance(job, plan, framework, engine)
        return
    name, db, version = plan["name"], plan["db_name"], plan["version"]
    enterprise = plan["edition"] == "enterprise"
    addons = store.addons_dir(name)
    # read once: the step count and the work below must agree even if a setting changes while the job runs
    own_admin_wanted = _own_admin_password(plan)
    configured_admin = settings.odoo_admin_password
    if plan.get("version_note"):  # a new branch's version: why this one (projects/module_versions.py)
        job.note(str(plan["version_note"]))
    job.expect(
        len(job.steps)  # the code access check (create), when it ran
        + 7  # Odoo image, preparing, database container, Odoo database, public link, starting Odoo, waiting
        + bool(plan["repo"])
        + enterprise
        + bool(plan.get("modules") or plan.get("products") or (plan["install_modules"] and plan["repo"]))
        + (
            configured_admin != "admin"
            or own_admin_wanted
            or bool(plan.get("from_backup") or plan.get("from_production"))
        )
        + (bool(plan.get("from_backup") or plan.get("from_production")) and not plan.get("keep_data"))  # neutralising
        + bool(plan.get("from_production"))  # copying production
        + 2 * bool(plan.get("upgrade"))  # backing up the instance upgraded, upgrading the copy
        + (len(plan.get("products") or ()) if plan["repo"] else 0)  # the code of each of the branch's products
        + bool(plan.get("workspace"))  # a Workspace's Product code, added once the instance exists
        + bool(plan.get("starter_data"))  # loading the starter data
    )
    source = _backup_to_start_from(job, plan)
    # a new instance: a backup of an earlier one with its name is another instance's data too (backups.belongs_to); one
    # that comes from another server is the same instance, and one that brings back a deleted one may keep its data
    foreign = source is not None and not (
        source["instance"] == name and (plan.get("moved") or plan.get("keep_data"))  # restore_copy.keep_refusal
    )
    engine.prepare_images(job, framework.images(version))
    job.step("Preparing the instance")
    (store.folder(name) / "config").mkdir()
    if engine.kind == engines.DOCKER:
        _remove_leftovers(job, name)
    else:
        engine.remove_leftovers(job, name)
    if plan["repo"]:
        job.step("Downloading the code")
        try:
            clone_branch(job, plan, addons)
        except JobError:
            if plan.get("public_code"):
                job.write(
                    panel_hint(
                        "A preview of a fork reads what is public only. If the fork or one of its submodules is private, "
                        "an administrator can let previews of forks use the panel's access (Settings, Projects)."
                    )
                )
                raise
            found = github.diagnose(plan["repo"])  # the GitHub App says what keeps it from the repository
            if found:
                job.write(panel_hint(found["message"]))
            raise
    else:  # no repository (plain Odoo): an empty add-ons folder, a repository without a remote so git stays inside it
        job.run(["git", "init", "-q", "-b", plan["branch"] or "main", str(addons)])

    enterprise_folder: Path | None = None
    if enterprise:
        job.step(f"Preparing the Odoo {version} Enterprise add-ons")
        enterprise_folder = addons_sources.prepare(version, job.write)

    db_password, master_password = secrets.token_urlsafe(18), secrets.token_urlsafe(16)
    own_admin = secrets.token_urlsafe(24) if own_admin_wanted else None  # sealed below, never shown here
    store.write_env(
        name,
        {
            "ODOO_VERSION": version,
            "EDITION": plan["edition"],
            **{key: str(port) for key, port in plan["ports"].items()},
            "DB_NAME": db,
            "DB_PASSWORD": db_password,
            "GIT_BRANCH": plan["branch"] if plan["repo"] or plan.get("workspace") else "",
            **({} if plan["repo"] else {"SOURCE": "plain"}),
            **({PUBLIC_ENV: "true"} if plan.get("public_code") else {}),
            # an instance moved from another server keeps its admin password (the servers package's moves)
            "ODOO_ADMIN_PASSWORD": "" if own_admin else plan.get("admin_password") or configured_admin,
            **({store.ADMIN_SEALED: vault.encrypt(own_admin, store.admin_password_label(name))} if own_admin else {}),
            "MASTER_PASSWORD": vault.encrypt(master_password, store.master_password_label(name)),
            "AUTO_UPDATE": str(plan["auto_update"]).lower(),
            "AUTO_UPGRADE": str(plan["auto_upgrade"]).lower(),
            "AUTO_PAUSE": str(plan["auto_pause"]).lower(),
            "DELETE_AFTER_DAYS": plan["delete_after_days"],  # 0: keep until deleted by hand
            "CREATED_AT": int(time.time()),
            "CREATED_BY": plan.get("created_by", ""),
            # tells this instance's backups from those of an earlier one; a moved instance keeps its own, as the
            # panel recorded it (the plan), never the one a backup's manifest says
            "INSTANCE_ID": planned_instance_id(plan) or secrets.token_hex(16),
            "ENTERPRISE_FOLDER": str(enterprise_folder or ""),
            "STAGE": plan.get("stage") or stages.DEFAULT,
            **({stages.RIGHTS_ENV: plan["rights_stage"]} if plan.get("rights_stage") else {}),
            **({framework.copying_key: db} if foreign else {}),  # nothing starts it before its data is harmless
            **({engines.ENV_KEY: engine.kind} if engine.kind != engines.DOCKER else {}),
            **({frameworks.ENV_KEY: framework.manifest.id} if framework.manifest.id != frameworks.DEFAULT else {}),
            **({"PROJECT": plan["project"]} if plan.get("project") else {}),  # projects/: its repository's project
            # the backup it was started from, shown on its page (instances/restore_copy.py)
            # (not a move to another server: that is the same instance)
            **(
                restore_copy.record(source)
                if source is not None and plan.get("from_backup") and not plan.get("moved")
                else {}
            ),
        },
    )
    odoo.write_config(name, db, db_password, master_password)
    # workers and limits in odoo.conf, as the compose file gets them (integrity.apply below): without them a project
    # stage with workers would start Odoo in threaded mode while the gateway sends WebSockets to the gevent port
    resources.write_conf(name)
    product_modules = _prepare_products(job, name, plan)
    refresh_addons_path(job, name)
    mail_catcher.prepare(name)  # staging and development: e-mail goes to the mail catcher
    STATE.update(name, last_visit=time.time(), paused=False, switched_off=False)

    engine.apply(job, name)  # the images just downloaded, pinned by digest; hardened compose file; protected files
    # the code's requirements.txt, before any module is installed (Odoo refuses a module whose libraries are
    # missing); Python's user site too, so libraries installed later from the Terminal import without a restart
    if python_requirements.apply(job, name) is None:  # a step of its own when the code has requirements
        python_requirements.ensure_site(job, name)

    job.step("Starting the database")
    engines.of(name).up(job, name, "db", timeout=300)

    if source:
        taken = datetime.fromtimestamp(source["created"], settings.zone).strftime("%Y-%m-%d %H:%M")
        job.step(f"Loading the backup of {source['instance']} of {taken} into database {db}")
        backups.restore(job, name, source, db)
        if plan.get("upgrade"):
            from sudoo.upgrades import run as upgrade_run

            upgrade_run.migrate_copy(job, name, db, plan["upgrade"])
        if foreign:
            job.step("Neutralising the copied data")
            job.note(backups.neutralize(job, name, db))
        elif plan.get("keep_data"):
            job.note(
                f"The data of {name} was kept as it is, as asked: its scheduled actions and integrations work as they did."
                + (" Its e-mail goes out." if plan.get("stage") == stages.PRODUCTION else ""),
                "warning",
            )
    else:
        job.step(f"Creating the Odoo {'Enterprise' if enterprise else 'Community'} database (about 1-2 minutes)")
        # web_enterprise turns the database into Enterprise: Enterprise interface and apps
        init = ["-d", db, "-i", "base,web_enterprise" if enterprise else "base", "--stop-after-init", "--no-http"]
        init += demo_args(version, bool(plan["demo"]))  # the flag depends on the version (core/odoo_args.py)
        job.run(odoo.run_cmd(name, *init), timeout=1800)

    # the repository's modules (or its project branch's choice), and the Odoo apps and other modules picked when the
    # instance was created: all in one run
    chosen = [str(module) for module in plan.get("modules") or []]
    own = _modules_to_install(job, name, db) if plan["install_modules"] and plan["repo"] else []
    modules = list(dict.fromkeys([*own, *chosen, *product_modules]))
    what = "the chosen modules" if chosen else "the repository's modules"
    if modules and source:  # the backup's database may have them already: those are kept as they are
        installed = backups.installed_modules(name, db)
        already = [module for module in modules if module in installed]
        modules = [module for module in modules if module not in installed]
        if already:
            job.note(f"Already installed in the backup, so not installed again: {', '.join(already)}")
        if not modules:
            job.step(f"{what[0].upper()}{what[1:]} are all installed already")
    if modules:
        job.step(f"Installing {what} ({len(modules)})")
        if job.run_unchecked(
            odoo.run_cmd(name, "-d", db, "-i", ",".join(modules), "--stop-after-init", "--no-http"), timeout=3600
        ):
            job.note(
                f"Some of {what} could not be installed. Odoo works; install them from Apps after your administrator "
                "has read the server's log.",
                "warning",
            )

    if plan.get("starter_data") and not source:  # the template chosen for a new, empty database
        from sudoo.starter_data import load as starter_load  # late: starter_data/ reads projects/

        starter_load.apply(job, name, db, plan["starter_data"])

    _before_serving(job, name, db)  # a project's build: its tests, before Odoo serves the instance

    # a new database already has the login admin / admin; a backup's administrator (user 2) gets the panel's
    # password too, so the instance's credentials in the panel work for it
    login = "admin"
    if configured_admin != "admin" or source or own_admin:
        job.step("Setting the admin password")
        if source and plan.get("moved"):  # the same instance on another server: its people keep their passwords
            login = _record_admin_login(name, db)
        elif source:
            login = _adopt_admin(job, name, db)
        else:
            _set_admin_password(job, name, db)

    job.step("Creating the public link")
    url = public_link.open_link(name)
    if url:
        for cmd in odoo.public_address_cmds(name, url):
            job.run(cmd, timeout=60)
    else:  # direct or proxy without a known address yet: Odoo gets it once there is one (monitor.py)
        job.note("No public address yet: the instance gets one with its managed name or a custom domain.")

    integrity.copy_is_safe(name, [db])
    job.step("Starting Odoo")
    built_code.must_be_finished(name)
    engines.of(name).up(job, name)
    _catch_mail(job, name)
    _wait_until_ready(job, name)
    if plan.get("workspace"):
        _workspace_product_code(job, name, plan)
    STATE.update(name, built_seconds=int(time.time() - job.started))  # "built in 4 min 51 s" on the instance list
    job.result = {  # an instance with its own password shows none here: it is revealed on request only
        "name": name,
        "url": url,
        "login": login,
        "password": "" if own_admin else configured_admin,
        "db": db,
    }
    if source:
        job.note(f"Started from the backup {source['file']}")


def _workspace_product_code(job: Job, name: str, plan: dict[str, Any]) -> None:
    """A Workspace instance gets its Product's code the way an order install does (sales/install.product_code), once the
    instance exists. Fails closed: no Product, a submodule Product, or code not recorded afterwards fails the job."""
    from sudoo.products import apply as products_apply
    from sudoo.sales import install

    product_id = str(plan.get("workspace_product") or "")
    if not product_id:
        raise RuntimeError("The Workspace's Product is missing from the plan: its instance was not given any code.")
    entry = next((e for e in products_apply.changes(name)[1] if e["id"] == product_id), None)
    if entry is None:
        raise RuntimeError("The Workspace's Product is not listed on its branch: its instance was not given any code.")
    if entry.get("way") != "linked":  # a submodule would be committed and pushed to an origin: it has none
        raise RuntimeError("A Workspace's Product code is linked, never added as a submodule: nothing was added.")
    install.product_code(job, name, product_id)
    if not any(e.get("id") == product_id for e in products_apply.applied(name)):
        raise RuntimeError("The Workspace's Product code was not recorded on its instance.")


def _prepare_products(job: Job, name: str, plan: dict[str, Any]) -> list[str]:
    """The code of the products of the plan's branch (products/apply.py), and the modules to install for them."""
    entries = [entry for entry in plan.get("products") or [] if isinstance(entry, dict)]
    if not entries or not plan["repo"]:
        return []
    from sudoo.products import apply as products_apply  # late: products/ uses this package

    return products_apply.prepare_new(job, name, entries)


def _modules_to_install(job: Job, name: str, db: str) -> list[str]:
    """The modules a new database gets: the repository's, or what its project's branch asks for (module_install and
    submodule_modules, projects/build_options.py); outside a project, the repository's own modules only."""
    if not store.read_env(name).get("PROJECT"):
        return own_modules(store.addons_dir(name))
    from sudoo.projects import testing  # late: projects/ imports this package

    return testing.modules_to_install(job, name, db)


def _before_serving(job: Job, name: str, db: str | None = None) -> None:
    """A build of a project's branch runs its tests here, with Odoo stopped, before it serves the new code
    (projects/testing.py); nothing for other instances and jobs."""
    if not job.details.get("build") or not store.read_env(name).get("PROJECT"):
        return
    from sudoo.projects import testing  # late: projects/ imports this package

    testing.before_serving(job, name, db)


def _download_images(job: Job, images: tuple[Image, ...]) -> None:
    """The first step of a creation: its images, the application's own first (Framework.images). The copies already on this server are used at
    once (the background refresh keeps them current, background.py); a missing one is downloaded, with its progress
    shown on the step."""
    application = images[0]
    missing = [image for image in images if not integrity.present(image.reference)]
    if application in missing:
        job.step(f"Downloading {application}, first time on this server")
    elif missing:
        job.step(f"Downloading {missing[0]}")
    else:
        job.step(f"Using {application} already on this server")
    started = time.monotonic()
    for image in images:
        integrity.ensure_image(job, image.reference)
    *others, last = (image.name for image in images)
    names = f"{', '.join(others)} and {last}" if others else last
    job.write(f"{names} ready in {round(time.monotonic() - started)} s.\n")


def _backup_to_start_from(job: Job, plan: dict[str, Any]) -> dict[str, Any] | None:
    """The backup a new instance starts from, checked again: plan["from_backup"], or for a staging instance a new
    copy of its project's production instance (plan["from_production"], projects/staging.py); None for an empty
    database."""
    if plan.get("upgrade"):  # the test of a database upgrade: a copy of an instance of the earlier version
        from sudoo.upgrades import run as upgrade_run  # late: upgrades/ uses this module

        return upgrade_run.fresh_copy(job, plan["upgrade"]["source"])
    if plan.get("from_production"):
        from sudoo.projects import staging  # late: projects/ uses this module

        problem = staging.copy_problem(plan["from_production"], plan["version"], plan["edition"])
        if problem:
            raise JobError(problem)
        return staging.copy_of_production(job, plan["from_production"])
    if not plan.get("from_backup"):
        return None
    source = next((b for b in backups.all_backups() if b["file"] == plan["from_backup"]), None)
    if source is None:
        raise JobError("The backup to start from no longer exists.")
    problem = backups.problem(source["file"], plan["version"], plan["edition"])
    if problem:
        raise JobError(problem)
    if plan.get("keep_data"):  # checked when it was asked for; it may have waited since
        from sudoo import projects

        project = projects.get(plan.get("project") or "")
        kept = restore_copy.keep_refusal(source["file"], source["instance"], plan["name"], project, plan["stage"])
        if kept:
            raise JobError(kept[1])
    return source


def _own_admin_password(plan: Mapping[str, Any]) -> bool:
    """A new instance gets its own generated admin password (the setting is on, and the instance is not one moved
    from another server: that keeps its people's passwords and the password the other server held)."""
    return bool(settings.odoo_admin_password_per_instance and not plan.get("admin_password") and not plan.get("moved"))


def _set_admin_password(job: Job, name: str, db: str) -> None:
    """Give the administrator (user 2) of database `db` the instance's admin password (ODOO_ADMIN_PASSWORD)."""
    apply_admin_password(job, name, db, store.admin_password(name))


def apply_admin_password(job: Job, name: str, db: str, password: str) -> None:
    """Set the password of the administrator (user 2) of database `db`. The password never reaches the job's log
    (it is masked) or an error message: the script turns any failure into a plain one."""
    job.mask(password)
    script = (
        "try:\n"
        f"    env['res.users'].browse(2).write({{'password': {password!r}}})\n"
        "    env.cr.commit()\n"
        "except Exception:\n"
        "    env.cr.rollback()\n"
        "    raise SystemExit('The admin password could not be set.') from None\n"
    )
    job.run(odoo.run_cmd(name, "shell", "-d", db), timeout=600, input=script)


def _adopt_admin(job: Job, name: str, db: str) -> str:
    """After another instance's data was loaded into database `db`: its administrator (user 2) gets this instance's
    admin password, and its login is recorded (ODOO_ADMIN_LOGIN), so the credentials the panel shows work. Returns
    the login."""
    _set_admin_password(job, name, db)
    return _record_admin_login(name, db)


ADMIN_LOGIN_MAX_LENGTH = 200


def _record_admin_login(name: str, db: str) -> str:
    """Read the login of the administrator (user 2) of database `db` and keep it as ODOO_ADMIN_LOGIN (shown with the
    instance's credentials). When it cannot be read, the login kept so far is left as it is and returned."""
    sql = "SELECT login FROM res_users WHERE id = 2"
    kept = store.read_env(name).get(store.ADMIN_LOGIN) or "admin"
    login = capture(engines.of(name).exec_cmd(name, "db", "psql", "-U", "odoo", "-d", db, "-tAc", sql)).strip()
    # the database belongs to the instance (its add-ons and its Odoo administrator can change it): only a short,
    # single-line login is kept, anything else leaves the recorded one as it is
    if len(login) > ADMIN_LOGIN_MAX_LENGTH or store.unsafe_env_value(login):
        return kept
    if login and login != kept:
        store.update_env(name, **{store.ADMIN_LOGIN: login})
    return login or kept


def delete(job: Job, name: str, without_backup: bool = False, no_backup: bool = False, expired: bool = False) -> None:
    """Back up every database, then remove the instance completely. No backup, no deletion, unless `without_backup`
    (asked for by someone who may manage backups): then a failed backup is noted and audit-logged, and the instance
    is removed anyway. Code running in the instance can make its own backup fail; this keeps it from staying.
    An unfinished copy of production is never backed up: its data is not safe, and it may not be started for it. The
    last state it had before is kept instead, if there is one.
    `no_backup`: no backup is taken at all (a pull request's preview, projects/previews.py: its data is throw-away).
    `expired`: the automatic deletion at the end of its lifetime (the history says so instead of naming a person)."""
    job.expect(3)
    if not store.folder(name).exists():
        # asked for while its creation was still running, and that creation failed and removed everything: nothing
        # is left to back up or remove, so the deletion is done (not "failed", which would suggest something stayed)
        job.note("Nothing was left to delete: the instance's creation had failed and was already cleaned up.")
        return
    unfinished = integrity.unfinished(name) and not no_backup
    job.step("Backing up the database and files" if not (no_backup or unfinished) else "Leaving out the backup")
    kept: str | None = None
    if unfinished:
        kept = _keep_last_state(job, name, without_backup)
        job.note(
            "No backup of what it holds now: this copy of production, or the import into it, was not finished."
            + (f" The last state it had before is kept: {kept}" if kept else "")
        )
    elif no_backup:
        job.note("No backup: this instance's data is throw-away.")
    else:
        _backup_before_deletion(job, name, without_backup)
    job.step(f"Removing {frameworks.title_of(name)}, its database and its files")
    mail_catcher.detach(name)  # Docker keeps a network something is connected to
    engines.of(name).remove(job, name)
    gateway.remove(name)
    exposure.remove(name)
    from sudoo.instances import custom_domains

    custom_domains.forget_instance(name)
    from sudoo.instances import access_rules

    access_rules.forget(name)  # a later instance of the same name starts without rules
    from sudoo.mailcatcher import production as production_mail

    production_mail.forget(name)  # nor with a block of its outgoing mail
    framework = frameworks.of(name)  # while its .env is there
    job.step("Removing the instance folder")
    from sudoo.instances import history

    try:  # the Deleted tab; before the folder goes. Never stops a deletion that has removed the containers already
        history.record(name, store.read_env(name), job.user, expired)
    except Exception as error:  # noqa: BLE001 - reported; the instance is removed all the same
        job.note(f"The deletion could not be added to the history: {error}")
    shutil.rmtree(store.folder(name))
    STATE.remove(name)
    integrity.forget(name)
    resources.forget(name)
    disk_use.forget(name)
    mail_catcher.forget(name)
    from sudoo.instances import profiler

    profiler.forget_instance(name)  # its recordings
    from sudoo import upgrades  # late: upgrades/ uses this module

    upgrades.forget_staging(name)  # a later instance of the same name is never an upgrade's test instance
    from sudoo.instances import masking

    masking.forget(name)  # the report of what was masked in its copy
    if not unfinished or kept:  # the backup above is newer, or the last state that is kept
        backups.remove_daily(name)
    if framework.built_image:
        built_code.clean_up(job, framework)


def _keep_last_state(job: Job, name: str, without_backup: bool) -> str | None:
    try:
        return backups.keep_last_state(job, name, without_secrets=without_backup)
    except Exception as error:
        if not without_backup:
            job.write(panel_hint(LAST_STATE_NOT_KEPT))
            raise
        from sudoo.core import audit

        job.note(f"The last state it had could not be kept as its deletion backup: {error}", "warning")
        audit.record(job.user, None, "instance deleted without keeping its last state", name, ok=False, detail=error)
        return None


LAST_STATE_NOT_KEPT = (
    "The last state this instance had could not be kept, so the instance was not deleted. Someone who may delete instances "
    'and manage backups can delete it all the same (Delete, then "Delete even if its last state cannot be kept").'
)


def _backup_before_deletion(job: Job, name: str, without_backup: bool) -> None:
    try:
        saved = backups.create(job, name, "deletion")
    except Exception as error:
        if not without_backup:
            job.write(panel_hint(DELETION_BACKUP_FAILED))
            raise
        from sudoo.core import audit

        job.note(f"The backup failed, so the instance is deleted without a complete backup: {error}", "warning")
        audit.record(job.user, None, "instance deleted without a complete backup", name, ok=False, detail=error)
    else:
        job.note(f"Backup kept: {', '.join(path.name for path in saved)}")


DELETION_BACKUP_FAILED = (
    "The backup taken before the deletion failed, so the instance was not deleted. Something in the instance may "
    "keep its backup from working. Someone who may delete instances and manage backups can delete it without a "
    'complete backup (Delete, then "Delete even if the backup fails").'
)
EXPIRY_ATTEMPTS = 3  # failed automatic deletions in a row before the panel switches the instance off instead


def stop_expired(job: Job, name: str, at: float | None = None) -> None:
    """The first step of the end of an instance's lifetime (background.py): stop it, keep everything, and record
    when (STATE "expired_at"); the deletion follows EXPIRY_GRACE_DAYS later. The people who look after it are told."""
    from sudoo.core import audit

    moment = int(time.time() if at is None else at)
    job.step("Stopping the instance: its lifetime is over")
    engines.of(name).stop(job, name)
    STATE.update(name, switched_off=True, paused=False, expired_at=moment)
    monitor.mark_stopped(name)
    deletion = moment + settings.expiry_grace_days * 86400
    audit.record("system", None, "instance stopped at the end of its lifetime", name,
                 detail=f"deleted automatically from {time.strftime('%Y-%m-%d', time.gmtime(deletion))} unless extended")  # fmt: skip
    from sudoo.instances import expiry

    expiry.notify_stopped(name, deletion)


def expire(job: Job, name: str) -> None:
    """The automatic deletion at the end of the instance's lifetime (background.py): delete() with its backup. After
    EXPIRY_ATTEMPTS failures in a row the instance is switched off instead, the attempts stop (STATE
    "expiry_stopped") and the audit log says so, until someone deletes it or gives it another lifetime."""
    try:
        delete(job, name, expired=True)
    except Exception as error:
        failures = int(STATE.get(name).get("expiry_failures") or 0) + 1
        STATE.update(name, expiry_failures=failures)
        if failures >= EXPIRY_ATTEMPTS and store.exists(name):
            from sudoo.core import audit

            job.write(
                panel_hint(
                    f"The automatic deletion failed {failures} times, so the instance was switched off instead and is "
                    "no longer deleted automatically. Delete it by hand (without a complete backup if needed), or "
                    "give it another lifetime."
                )
            )
            engines.of(name).stop(job, name, checked=False)
            STATE.update(name, switched_off=True, paused=False, expiry_stopped=True)
            monitor.mark_stopped(name)
            audit.record("system", None, "automatic deletion stopped, instance switched off", name, ok=False,
                         detail=f"{failures} failed attempts; last: {error}")  # fmt: skip
        raise


def backup(job: Job, name: str, kind: str = "manual", comment: str = "") -> list[Path]:
    """Back up the instance; returns the backup files made."""
    job.step("Backing up the database and files")
    if kind == "daily":
        STATE.update(name, used_since=None)  # visits from now on count for the next one
    with sleeping.after_work(job, name, _paused(name)):
        saved = backups.create(job, name, kind, comment)
    job.note(f"Backup saved: {', '.join(path.name for path in saved)}")
    return list(saved)


def daily_backup(job: Job, name: str) -> None:
    """The daily backup of an instance used since its last one; replaces the previous daily backup."""
    backup(job, name, "daily")


def hourly_backup(job: Job, name: str) -> None:
    """The hourly backup of an instance used since its newest hourly or daily one (instances/backup_schedule.py); the
    hourly backups beyond BACKUP_KEEP_HOURLY are deleted. The daily backup's marker (used_since) is left alone."""
    backup(job, name, "hourly")
    for removed in backups.prune_hourly(name):
        job.write(f"Removed the older hourly backup {removed}\n")


def chosen_backup(name: str, file_name: str | None) -> dict[str, Any]:
    """The backup a restore of instance `name` puts back: `file_name` (a backup of any instance), or the latest
    restorable backup of the instance. Raises JobError when it cannot go into this instance."""
    if file_name:
        chosen = next((b for b in backups.all_backups() if b["file"] == file_name), None)
    else:
        chosen = backups.latest(name)
    if chosen is None:
        raise JobError("There is no such backup to restore." if file_name else "There is no backup of this instance.")
    env = store.read_env(name)
    problem = backups.problem(chosen["file"], env["ODOO_VERSION"], env.get("EDITION", "community"))
    if problem:
        raise JobError(problem)
    if backups.belongs_to(name, chosen) and chosen["db"] not in odoo.databases(name):
        raise JobError(f"The backup is of database {chosen['db']}, which this instance does not have.")
    return chosen


def target_database(name: str, backup: dict[str, Any]) -> str:
    """The database of instance `name` a backup goes into: its own database for a backup of this instance, the
    instance's (first) database for a backup of another one (or of an earlier instance of the same name)."""
    return backup["db"] if backups.belongs_to(name, backup) else odoo.databases(name)[0]


def restore(job: Job, name: str, file_name: str | None = None) -> None:
    """Put a backup back (the latest of this instance, or `file_name`, which may be another instance's): the
    current state is backed up first, with Odoo stopped (before-restore, offered as Rollback for ROLLBACK_HOURS),
    then the database and the filestore are replaced and Odoo starts. Another instance's data is loaded under this
    instance's database name and neutralised.

    Restoring the instance's own before-restore backup is a rollback (see rollback): taking a new before-restore
    first would replace the very file being restored."""
    if frameworks.of(name).built_image:
        built_code.restore(job, name, file_name)
        return
    chosen = chosen_backup(name, file_name)
    foreign = not backups.belongs_to(name, chosen)  # another instance's, or an earlier one's of the same name
    if not foreign and chosen["kind"] == "before-restore":
        _rollback(job, name, [chosen])
        return
    taken = datetime.fromtimestamp(chosen["created"], settings.zone).strftime("%Y-%m-%d %H:%M")
    db = target_database(name, chosen)
    job.expect(5 + 2 * foreign)  # the last step, waiting for Odoo, is _start_odoo's
    saved = _stop_and_save(job, name, "before-restore")
    hours = f"{settings.rollback_hours:g}"
    if saved:
        job.note(f"The state before the restore is kept for {hours} hours as {', '.join(p.name for p in saved)}")
    origin = chosen["instance"] if chosen["instance"] != name else f"an earlier instance named {name}"
    job.step(f"Restoring the backup of {taken}" + (f" from {origin}" if foreign else ""))
    if foreign:
        with another_instances_data(job, name, db):
            backups.restore(job, name, chosen, db)
            job.step("Neutralising the copied data")
            job.note(backups.neutralize(job, name, db))
            job.step("Setting the admin password")
            login = _adopt_admin(job, name, db)
        job.note(f"The administrator ({login}) now has this instance's admin password, shown on its Access tab.")
    else:
        backups.restore(job, name, chosen, db)
        integrity.copy_is_safe(name, [db])  # its own data is back
    _finish_restore(job, name)
    job.note(f"Restored {chosen['file']}" + (f" into database {db}" if db != chosen["db"] else ""))


@contextmanager
def _or_as_it_was(job: Job, name: str) -> Iterator[None]:
    """Stopping Odoo and saving the state before the instance's data or code changes: when that fails the instance goes
    on as it was (a sleeping one sleeps) and the error is raised."""
    paused = _paused(name)
    try:
        yield
    except Exception as error:
        job.mark_failure()
        job.write(f"\nNothing was changed ({error}); the instance goes on as it was.\n")
        try:
            if paused:
                engines.of(name).stop(job, name)
            else:
                _start_odoo(job, name)
        except Exception as again:  # noqa: BLE001 - the first error is the one to report
            job.note(f"The instance could not be put back as it was: {again}", "warning")
        raise


def _stop_and_save(job: Job, name: str, kind: str, required: bool = True) -> list[Path]:
    """Before the data is replaced: stop Odoo, then back up the current state, so that nothing is written after the
    backup and lost. When that fails the instance goes on as it was; not `required`: a backup that fails is only
    noted."""
    with _or_as_it_was(job, name):
        job.step("Stopping Odoo")
        engines.of(name).stop(job, name, "odoo")
        if integrity.unfinished(name):
            job.note("The current state is not saved: the copy of another instance's data was not finished here.")
            return []
        job.step("Saving the current state first")
        try:
            return backups.create(job, name, kind)
        except JobError as error:
            if required:
                raise
            job.note(f"The current state could not be saved first ({error}); rolling back anyway.", "warning")
    return []


def rollback(job: Job, name: str) -> None:
    """Put back the state the instance had before its last restore (the before-restore backup, while it is kept).

    The current state is saved as before-rollback first, never as before-restore: that would replace the snapshot
    being restored. The snapshot itself stays until it expires: the action is offered once per restore, but the
    snapshot can still be put back by restoring its file."""
    if frameworks.of(name).built_image:
        built_code.rollback(job, name)
        return
    snapshot = backups.rollback_snapshot(name)
    if not snapshot:
        raise JobError(
            "There is nothing to roll back to: no restore in the last "
            f"{settings.rollback_hours:g} hours, or the instance was rolled back already."
        )
    _rollback(job, name, snapshot)


def _rollback(job: Job, name: str, snapshot: list[dict[str, Any]]) -> None:
    taken = datetime.fromtimestamp(snapshot[0]["created"], settings.zone).strftime("%Y-%m-%d %H:%M")
    databases = odoo.databases(name)
    snapshot = [b for b in snapshot if b["db"] in databases]
    if not snapshot:
        raise JobError("The state before the restore is of a database this instance no longer has.")
    job.expect(5)
    # a rollback is also the way back from a restore that failed halfway, when the database may be gone and cannot be
    # backed up: that must not block it
    saved = _stop_and_save(job, name, "before-rollback", required=False)
    if saved:
        job.note(f"The state before the rollback is kept as {', '.join(p.name for p in saved)}")
    job.step(f"Rolling back to {taken}, before the restore")
    for chosen in snapshot:
        backups.restore(job, name, chosen)
    integrity.copy_is_safe(name, [chosen["db"] for chosen in snapshot])
    _finish_restore(job, name)
    STATE.update(name, rolled_back=snapshot[0]["file"])
    job.note(f"Rolled back to {', '.join(b['file'] for b in snapshot)}")


def _finish_restore(job: Job, name: str, strict: bool = False) -> None:
    """After a restore: the database gets this instance's public address again, the administrator's login is read
    again (a rollback may bring back another one), and Odoo starts (`strict`: and must answer in time)."""
    _record_admin_login(name, odoo.databases(name)[0])
    url = exposure.address(name)
    if url:
        for cmd in odoo.public_address_cmds(name, url):
            job.run(cmd, timeout=60)
    job.step("Starting Odoo")
    _start_odoo(job, name, strict=strict)


def change_engine(job: Job, name: str, kind: str) -> None:
    """Move the instance to another engine of this server (Docker or Kubernetes) with a backup and a restore, the
    way a move between servers works: switched off (the downtime starts), backed up, removed from its engine (its
    folder, code and state stay), created on the other engine, the backup restored (the same instance: not
    neutralised) and Odoo started. When a step fails, it is put back on its engine from the same backup. Odoo is
    stopped before the backup: what its scheduled actions wrote after it would be lost. When Odoo starts on the other
    engine but does not answer in time, ENGINE_MOVE_NO_ANSWER decides: it stays there, or it is put back too."""
    old = engines.kind_of(store.read_env(name))
    if kind == old:
        raise JobError(f"The instance runs on {kind} already.")
    if kind not in engines.offered():
        raise JobError(f"The {kind} engine is not offered on this panel (KUBERNETES_ENGINE_BETA).")
    if kind == engines.KUBERNETES and store.read_env(name).get("EDITION") == "enterprise":
        raise JobError("Enterprise instances cannot run on the Kubernetes engine yet (beta).")
    if kind == engines.KUBERNETES and frameworks.of(name).cluster_layout() is None:
        raise JobError(f"{frameworks.title_of(name)} instances cannot run on the Kubernetes engine yet.")
    engines.named(kind).check_access()  # before the downtime
    python_requirements.refuse_move(name, kind)
    job.expect(7)
    job.step("Switching the instance off")
    STATE.update(name, switched_off=True, paused=False)
    events.publish("instance", name)
    try:
        _stop_writing(job, name, old)
        job.step("Backing up the database and files")
        saved = backups.create(job, name, "manual", comment=f"Before moving from {old} to {kind}")
    except Exception as error:
        job.write(f"\nNothing was moved ({error}); the instance stays on {old}.\n")
        _go_on_where_it_is(job, name)
        raise
    taken = [b for b in backups.all_backups() if b["file"] in {path.name for path in saved}]
    job.note(f"Backup taken before the move: {', '.join(path.name for path in saved)}")
    job.step(f"Removing the instance from {old}")
    _leave_engine(job, name, old)
    try:
        _arrive_on_engine(job, name, kind, taken)
    except Exception as error:
        if not STATE.get(name).get("switched_off"):  # Odoo ran there and visitors were let in: they may have written
            _keep_what_arrived(job, name, kind, old)
        job.write(f"\nThe move failed ({error!r}); putting the instance back on {old}.\n")
        job.step(f"Putting the instance back on {old}")
        _leave_engine(job, name, kind, checked=False)
        _arrive_on_engine(job, name, old, taken, back=True)
        raise JobError(f"The instance could not start on {kind}; it runs on {old} again, from the backup.") from None
    job.note(f"The instance now runs on {kind}.")


def _stop_writing(job: Job, name: str, kind: str) -> None:
    """Before the backup of a move: stop what writes the instance's data on its engine `kind`; the database stays."""
    if frameworks.of(name).built_image:
        built_code.nobody_writes(job, name)
    else:
        engines.named(kind).stop(job, name, "odoo")


def _go_on_where_it_is(job: Job, name: str) -> None:
    """Take the switched-off mark of a move away and start the instance again. Never raises: the caller reports why the
    move stopped."""
    STATE.update(name, switched_off=False)  # also when the start fails: it may still run
    events.publish("instance", name)
    try:
        _start_odoo(job, name)
    except Exception as error:  # noqa: BLE001 - the first error is the one to report
        job.note(f"Odoo could not be started again: {error}", "warning")


def _keep_what_arrived(job: Job, name: str, kind: str, old: str) -> None:
    """Before a move is undone after visitors were let in on `kind`: a backup of what the instance holds there. Without
    one the move is not undone (JobError)."""
    STATE.update(name, switched_off=True)
    events.publish("instance", name)
    try:
        _stop_writing(job, name, kind)
        job.step("Backing up the database and files")
        saved = backups.create(job, name, "manual", comment=f"On {kind}, before the move back to {old}")
    except Exception as error:
        _go_on_where_it_is(job, name)
        raise JobError(
            f"Odoo did not answer on {kind} in time. The instance stays on {kind}, because what it holds there could "
            f"not be backed up: {error}"
        ) from None
    job.note(
        f"What was written on {kind} is not in the instance on {old}. It is kept in a backup of its own: "
        f"{', '.join(path.name for path in saved)}",
        "warning",
    )


def _leave_engine(job: Job, name: str, kind: str, checked: bool = True) -> None:
    engine = engines.named(kind)
    engine.stop(job, name, checked=False)
    engine.remove(job, name, checked=checked)
    monitor.mark_stopped(name)
    if kind == engines.DOCKER:
        mail_catcher.detach(name)
        integrity.forget(name)  # no compose file to compare any more
    STATE.update(name, python_site=None, python_requirements=None)  # they were in the volume that is gone


def _arrive_on_engine(job: Job, name: str, kind: str, taken: list[dict[str, Any]], back: bool = False) -> None:
    """Create the instance on `kind` from the backups `taken`; `back`: after a move that failed."""
    store.update_env(name, **{engines.ENV_KEY: kind})
    engine = engines.named(kind)
    framework = frameworks.of(name)
    engine.prepare_images(job, framework.images(framework.version_of(store.read_env(name))))
    job.step(f"Creating the instance on {kind}")
    engine.apply(job, name)
    for leftover in ("docker-compose.yml", "kubernetes.json"):  # the other engine's file: one engine at a time
        if (kind == engines.DOCKER) == (leftover == "kubernetes.json"):
            (store.folder(name) / leftover).unlink(missing_ok=True)
    engine.up(job, name, "db", timeout=900)
    job.step("Restoring the backup")
    for backup in taken:
        backups.restore(job, name, backup, backup["db"])
    try:
        python_requirements.apply(job, name)  # the libraries of its code, into the new volume
    except JobError as error:
        if not back:
            raise
        job.note(f"The libraries of the code's requirements.txt could not be installed again: {error}", "warning")
    # its start takes the switched-off mark away, not earlier: the move may still fail
    _finish_restore(job, name, strict=not back and settings.engine_move_no_answer == "undo")


def expires_at(env: dict[str, str]) -> int | None:
    """When the instance is deleted automatically (a timestamp), or None when it is kept (always in production)."""
    days = stages.lifetime_days(env)
    return int(env["CREATED_AT"]) + days * 86400 if days > 0 else None


# --------------------------------------------------------------------------- running state


def restart(job: Job, name: str) -> None:
    job.expect(2)
    job.step(f"Restarting {frameworks.title_of(name)}")
    _start_odoo(job, name, restart=True)


def wake(job: Job, name: str) -> None:
    job.expect(2)
    job.step(f"Starting {frameworks.title_of(name)}")
    _start_odoo(job, name)


def pause(job: Job, name: str) -> None:
    job.step("Pausing to free server resources")
    engines.of(name).stop(job, name)
    STATE.update(name, paused=True, switched_off=False)
    monitor.mark_stopped(name)


def switch_off(job: Job, name: str) -> None:
    job.step("Switching off")
    engines.of(name).stop(job, name)
    STATE.update(name, switched_off=True, paused=False)
    monitor.mark_stopped(name)


# --------------------------------------------------------------------------- configuration and images


def repair(job: Job, name: str) -> None:
    """Put the panel's own configuration back after the instance was changed outside the panel (integrity.py):
    back up the database first when its container is affected, write the panel's files back, stop containers that
    pretend to belong to the instance, and recreate the affected containers. A paused instance stays paused."""
    built_code.must_be_finished(name)
    found = integrity.findings(name)
    restorable = [finding for finding in found if finding.restorable]
    job.expect(3 + any(finding.part == "db" for finding in restorable))
    job.step("Comparing the instance with the panel's configuration")
    for finding in found:
        job.write(f"- {finding.text}\n")
    if any(finding.part == "env" for finding in found):
        integrity.accept_env(name)
        job.note(
            "The .env file was changed by hand. The values that shape the instance (Odoo version, ports, passwords) "
            "still come from the panel's own record; the rest of the file is used as it is now.",
            "warning",
        )
    if not restorable:
        job.note("Nothing else to restore: the instance and its files match the panel's configuration.")
        return
    services = integrity.affected(name, restorable)
    if any(finding.part == "db" for finding in restorable):
        job.step("Backing up the database first")
        saved = backups.create(job, name, "before-repair")
        job.note(f"Backup taken before the repair: {', '.join(path.name for path in saved)}")
    job.step("Putting the panel's configuration back")
    put_back = integrity.rewrite_if_changed(name)
    integrity.protect_again(name)
    stopped = integrity.stop_strangers(job, name)
    if stopped:
        job.note(f"Stopped what pretended to belong to this instance (kept for review): {', '.join(stopped)}")
    paused = _paused(name)
    if services:
        job.step("Recreating " + " and ".join(sorted(services)) + " from the panel's configuration")
        if paused:
            job.run(compose(name, "create", "--force-recreate", *sorted(services)), timeout=600)
        else:
            job.run(compose(name, "up", "-d", "--force-recreate", "--remove-orphans", *sorted(services)), timeout=900)
            if frameworks.of(name).built_image:
                built_code.wait(job, name)
            else:
                _wait_until_ready(job, name)
    left = [finding.text for finding in integrity.findings(name) if finding.restorable]
    if left:
        job.note(f"Still different after the repair: {'; '.join(left)}", "warning")
    from sudoo.core import audit

    audit.record("system", None, "configuration restored", name, ok=not left,
                 detail="; ".join([*put_back, *stopped, *sorted(services)]))  # fmt: skip


def apply_resources(
    job: Job, name: str, previous: dict[str, Any], layer: str = "instance", scope: tuple[str, str] | None = None
) -> None:
    """Apply the instance's resources (resources.py): write odoo.conf and the compose file, and recreate or restart
    Odoo with them. A paused instance gets them when it next starts.

    Production is changed safely, as an update is: a backup first, and when Odoo does not answer with the new
    limits, `previous` (the values of the layer that changed, before the change) is put back and Odoo started with
    them. `layer`: "instance" (the instance's own limits), "project" (scope: (project, stage)) or "branch" (scope:
    (project, branch))."""
    production = stages.is_production(store.read_env(name))
    paused = _paused(name)
    job.expect(1 if paused else 2 + production)
    if paused:
        job.step("Writing the new resources")
        resources.write_conf(name)
        engines.of(name).apply(job, name)
        job.note("The instance is paused: it uses the new resources when it next starts.")
        return
    if production:
        job.step("Backing up the database and files before the change")
        saved = backups.create(job, name, "before-update")
        job.note(f"Backup taken before the change: {', '.join(path.name for path in saved)}")
    job.step("Applying the new resources")
    try:
        _start_odoo(job, name, restart=True, strict=production)
    except JobError:
        if not production:
            raise
        job.step("Putting the previous resources back")
        if layer == "project" and scope:
            resources.save_project(scope[0], scope[1], previous, job.user)
        elif layer == "branch" and scope:
            resources.save_branch(scope[0], scope[1], previous, job.user)
        else:
            resources.save_overrides(name, previous, job.user)
        _start_odoo(job, name, restart=True)
        raise JobError(
            "Odoo did not answer with the new resources, so the previous ones were put back. Check Odoo's log: "
            "a memory limit may be too low for its workers."
        ) from None


def update_images(job: Job, name: str) -> None:
    """Move the instance to the newest copies of its Odoo and PostgreSQL on this server (same names and tags; the
    background check downloads newer ones), pin them and recreate what runs with them. A paused instance gets them
    when it next starts. People call it Update Odoo (instances/odoo_updates.py adds the backup and the rollback)."""
    job.expect(3)
    job.step("Preparing the new Odoo")
    paused = _paused(name)
    engines.of(name).apply(job, name, pull=True)
    if paused:
        job.note("The instance stays paused and uses the new Odoo when someone opens it.")
        return
    job.step("Starting the new Odoo")
    _start_odoo(job, name)


# --------------------------------------------------------------------------- code updates


def _pull(job: Job, addons: Path) -> None:
    job.run(git(addons, "pull", "--ff-only"), timeout=900)
    submodule_guard.update(job, addons)


def upgrade_modules(job: Job, name: str, modules: list[str], stay_paused: bool = False) -> None:
    """Run `odoo -u <modules>` on every database of the instance, with Odoo stopped meanwhile."""
    with sleeping.after_work(job, name, stay_paused):
        _upgrade(job, name, modules)
    if stay_paused:
        job.note(STAYS_PAUSED)
    else:
        job.step("Starting Odoo")
        _start_odoo(job, name)


def _upgrade(job: Job, name: str, modules: list[str]) -> None:
    job.step(f"Upgrading modules: {', '.join(modules)}")
    job.details["modules_upgrade"] = list(modules)  # the build's module result (projects/module_outcome.py)
    refresh_addons_path(job, name)
    engines.of(name).up(job, name, "db", timeout=300)
    engines.of(name).stop(job, name, "odoo")
    for db in odoo.databases(name):
        job.run(odoo.run_cmd(name, "-d", db, "-u", ",".join(modules), "--stop-after-init", "--no-http"), timeout=3600)


STAYS_PAUSED = "The instance stays paused and uses the new code when someone opens it."


class _Update:
    """What an update has done so far, so that a failure can be undone (update_code)."""

    def __init__(self, before: dict[str, str]) -> None:
        self.before = before  # snapshot(): the commit of the repository and of every submodule before the update
        self.target = ""  # the commit the update goes to, when known
        self.stage = update_retries.DOWNLOAD  # what it is doing, in the words of the failure message
        self.backup: list[Path] = []  # the before-update backup
        self.begun = False  # there is new code for a running instance, and the update of it began
        self.database_touched = False  # an upgrade ran or started: the database may have changed


def change_release(job: Job, name: str, releases: Mapping[str, str]) -> None:
    """Move apps of an instance built from apps to other releases ({app: release}): the data is backed up first, and a
    failure puts the instance back."""
    built_code.update(job, name, _paused(name), releases)


def update_code(job: Job, name: str, submodules_only: bool = False) -> None:
    """Get new code from GitHub (or move submodules to their latest commit), upgrade what changed, restart.

    With SAFE_UPDATES (the default; always for a production instance), the instance's database and files are backed up first (before-update) when the
    update changes the code (for a paused instance: only when an upgrade will run), and a failure at any later step
    puts the instance back: the previous code (repository and submodules), the backup when an upgrade may have
    changed the database, and Odoo started again on that version. The job then fails with a plain sentence saying
    so. An automatic update does not try again a commit whose update was rolled back; Get latest code does.

    What is written after that backup is lost when it is put back. With UPDATE_STOP_BEFORE_BACKUP (the default) an update that
    upgrades modules stops Odoo first: the new code is downloaded, its changed modules are found and its Python
    requirements installed while Odoo serves (the new files lie under the running Odoo for as long as they do
    without the setting: from the download to the stop), then Odoo stops, the backup is taken and the upgrade runs. An update without an upgrade does not stop.

    A code-only update of a running instance whose mode is seamless (instances/seamless.py) switches visitors to the
    new code without a restart; when it cannot (it needs an upgrade, the engine has no seamless updates), the build
    says why and the update below runs as usual.

    A newer push may stop it (Job.safe_point, PUSH_SUPERSEDE_RUNNING) until the new code has been looked up, and no
    later: the backup, the code folder, the Python requirements and the database come after the last safe point."""
    job.safe_point()
    if frameworks.of(name).built_image:
        built_code.update(job, name, _paused(name))
        return
    addons = store.addons_dir(name)
    if not capture(git(addons, "remote", "get-url", "origin")):
        raise JobError("This instance has no code repository.")
    paused = _paused(name)
    safe = stages.safe_updates(store.read_env(name))  # always in production
    run = _Update(snapshot(addons))
    upgrade = store.read_env(name)["AUTO_UPGRADE"] == "true"
    # the backup then waits until the changed modules are known: only an upgrade stops Odoo for it
    stop_first = settings.update_stop_before_backup and upgrade and not paused
    if not submodules_only and not paused:
        from sudoo.instances import seamless  # late: seamless uses this module

        if seamless.attempt(job, name):  # code only: the new code switched in without a restart (or nothing new)
            STATE.update(name, update_failed=None)
            return
    try:
        if submodules_only:
            run.stage = "moving the submodules"
            job.step("Moving the submodules to their latest version")
            submodule_guard.update(job, addons, remote=True)
        else:
            job.step("Checking for new code" if safe else "Downloading the latest code")
            _require_branch(job, name, addons)
            if safe:
                job.run(git(addons, "fetch", "origin"), timeout=900)
                run.target = capture(git(addons, "rev-parse", "@{upstream}"))
                if job.user == "system" and update_retries.settled(name, run.target):
                    again = "yet" if update_retries.will_try(name) else "automatically"
                    job.note(
                        f"The update to {run.target[:7]} failed before and the instance was put back, so it is not "
                        f"tried again {again}. Push a fix, or use Get latest code to try it again."
                    )
                    return
                rolled = STATE.get(name).get("code_rolled_back") or {}
                if job.user == "system" and run.target and rolled.get("target") == run.target:
                    job.note(
                        f"The code was rolled back from {run.target[:7]}, so it is not taken again automatically. "
                        "Push a newer commit, or use Get latest code to take it again."
                    )
                    return
                job.safe_point(last=True)
                run.begun = run.target != run.before["."] and not paused
                if run.begun and not stop_first:
                    _back_up_before_update(job, name, run)
                job.step("Downloading the latest code")
            job.safe_point(last=True)
            _pull(job, addons)
        after = snapshot(addons)
        if run.before == after:
            job.note("Already up to date: there is nothing new on GitHub.")
            STATE.update(name, update_failed=None)
            return
        run.target = after["."] if after["."] != run.before["."] else run.target
        modules = changed_modules(addons, run.before, after)
        job.note(f"Changed modules: {', '.join(modules)}" if modules else "New code downloaded.")
        run.stage = "installing the Python requirements"
        python_requirements.apply(job, name)  # before the upgrade: Odoo refuses modules whose libraries are missing
        upgrading = bool(modules) and upgrade
        with sleeping.after_work(job, name, paused and upgrading):
            if safe and not run.backup and (upgrading or not paused):
                if stop_first and upgrading:
                    run.stage = "stopping Odoo"
                    job.step("Stopping Odoo")
                    engines.of(name).stop(job, name, "odoo")
                _back_up_before_update(job, name, run)
            if upgrading:
                run.stage, run.database_touched = "upgrading modules", True
                _upgrade(job, name, modules)
                run.stage = "running the tests"
                _before_serving(job, name)
        if upgrading:
            if paused:
                job.note(STAYS_PAUSED)
            else:
                run.stage = "starting Odoo"
                job.step("Starting Odoo")
                _start_odoo(job, name, strict=safe)
        elif paused:
            refresh_addons_path(job, name)
            job.note(STAYS_PAUSED)
        else:
            run.stage = "running the tests"
            _before_serving(job, name)  # stops Odoo when tests run; the restart below starts it again
            run.stage = "starting Odoo"
            job.step("Restarting Odoo")
            _start_odoo(job, name, restart=True, strict=safe)
    except Exception as error:
        begun = run.begun and stop_first  # its backup would come later: kept as failed all the same (update_retries.py)
        if not safe or not (run.backup or run.database_touched or begun or snapshot(addons) != run.before):
            raise  # nothing was changed yet (GitHub not reachable, branch deleted): nothing to put back
        _put_back(job, name, run, paused, submodules_only, error)
    STATE.update(name, update_failed=None)  # a before-update backup kept after a failed rollback stays kept


def _back_up_before_update(job: Job, name: str, run: _Update) -> None:
    stage, run.stage = run.stage, "backing up the database"
    job.step("Backing up the database and files before the update")
    try:
        # the commit the data belongs to, also when the new code is there already
        run.backup = backups.create(job, name, "before-update", revision=run.before["."])
    except Exception:
        job.write(panel_hint(UPDATE_BACKUP_FAILED))
        raise
    run.stage = stage
    job.note(f"Backup taken before the update: {', '.join(path.name for path in run.backup)}")


UPDATE_BACKUP_FAILED = (
    "The backup taken before the update failed, so the update was not applied. Something in the instance may keep "
    "its backup from working; the server's log shows what."
)


def _put_back(job: Job, name: str, run: _Update, paused: bool, submodules_only: bool, error: Exception) -> None:
    """After an update failed: the previous code, the before-update backup when the database may have changed, and
    Odoo on that version. Before that backup is put back Odoo stops, and what was written since Odoo started on the new
    version is kept in a backup (undone_state.py). Always raises JobError with a sentence that says what happened."""
    from sudoo.core import audit

    job.mark_failure()  # the failed step and its log, before the rollback writes its own ("Why it failed")
    hint = specific_hint("".join(job.log))  # what explains the failure, before the rollback writes its own log
    previous = run.before["."][:7]
    target = "the latest submodules" if submodules_only else (run.target[:7] or "the latest code")
    job.write(f"\nThe update failed ({error}); putting the instance back to {previous}.\n")
    problem = written = ""
    restoring = run.database_touched and bool(run.backup)
    stopped = restoring and undone_state.stop(job, name)
    if restoring and run.stage == "starting Odoo":
        written = undone_state.keep(job, name, run.backup, "update", target)
    job.step(f"Putting the instance back to {previous}")
    serving = run.begun and run.stage == update_retries.DOWNLOAD  # Odoo was not stopped, and only files changed
    try:
        _reset_code(job, store.addons_dir(name), run.before)
        if not serving:
            python_requirements.apply(job, name)  # the previous code's set, kept installed: only used again
        if restoring:
            with sleeping.after_work(job, name, paused):
                if not stopped:
                    engines.of(name).stop(job, name, "odoo")
                for path in run.backup:
                    found = backups.FILE_RE.match(path.name)
                    backups.restore(job, name, {"file": path.name, "db": found["db"] if found else ""})
        if paused:
            refresh_addons_path(job, name)
        elif not serving:
            _start_odoo(job, name, restart=True, strict=True)
    except Exception as undo_error:  # noqa: BLE001 - said in the job's message, which ends it
        problem = str(undo_error) or type(undo_error).__name__
        job.write(f"Putting the instance back failed: {problem}\n")  # the details: the server's log only
    if problem:
        message = (
            f"The update to {target} failed at {run.stage}, and putting the instance back to {previous} failed " "too."
        )
        if run.backup:
            files = ", ".join(path.name for path in run.backup)
            message += f" The backup taken before the update is kept for a restore by hand: {files}."
            kept = list(STATE.get(name).get("keep_backups") or [])
            STATE.update(name, keep_backups=kept + [path.name for path in run.backup if path.name not in kept])
    else:
        message = f"The update to {target} failed at {run.stage}; the instance was put back to {previous}."
    message += written
    retry, again = update_retries.after_failure(name, "" if problem else run.target, run.stage)
    if hint:
        message += f" {hint}"
    if again:
        message += f" {again}"
    STATE.update(
        name,
        update_failed={
            "target": run.target,
            "message": message,
            "at": time.time(),
            "job": job.id,
            "rolled_back": not problem,
            **retry,
        },
    )
    audit.record(job.user, None, "update failed, instance put back" if not problem else "update failed, rollback failed",
                 name, ok=False, detail=message)  # fmt: skip
    job.write(panel_hint(message))
    raise JobError(message) from error


def _reset_code(job: Job, addons: Path, before: dict[str, str]) -> None:
    """Put the repository and every submodule back to the commits of `before` (snapshot())."""
    job.run(git(addons, "reset", "--hard", before["."]))
    submodule_guard.update(job, addons, force=True, kept=True)
    current = snapshot(addons)
    for path in sorted((p for p in before if p != "."), key=lambda p: p.count("/")):
        if current.get(path) != before[path]:  # moved with --remote before the update: back where it was
            job.run(git(addons / path, "checkout", "-q", "--force", "--detach", before[path]))


def _require_branch(job: Job, name: str, addons: Path) -> None:
    """Stop with a clear message when the instance's branch was deleted on GitHub (often after a merged pull
    request); git itself only says "no such ref was fetched"."""
    branch = store.read_env(name)["GIT_BRANCH"]
    exists = branch_on_github(addons, branch)
    STATE.update(name, branch_missing=exists is False)
    if exists is False:
        job.write(f"The branch {branch} no longer exists on GitHub.\n")
        raise JobError(f"branch {branch} no longer exists on GitHub")


def switch_branch(job: Job, name: str, branch: str) -> None:
    addons = store.addons_dir(name)
    job.step(f"Switching the code to branch {branch}")
    job.run(git(addons, "fetch", "origin", branch), timeout=900)
    job.run(git(addons, "checkout", "-B", branch, f"origin/{branch}"))
    job.run(git(addons, "branch", f"--set-upstream-to=origin/{branch}", branch))
    submodule_guard.update(job, addons)
    store.update_env(name, GIT_BRANCH=branch)
    STATE.update(name, branch_missing=False)
    managed_names.wake()  # its managed name follows the branch
    python_requirements.apply(job, name)
    if not _paused(name):
        restart(job, name)


def connect_repository(job: Job, name: str, repo: str, branch: str, install_modules: bool = False) -> None:
    """Give an instance of plain Odoo a GitHub repository: clone it next to the empty add-ons folder, move it in (the
    folder stays the same, so the containers keep their mount), record the branch, install the repository's modules
    if asked, and restart. From then on the instance is like one created from that repository; its data is kept."""
    addons = store.addons_dir(name)
    if capture(git(addons, "remote", "get-url", "origin")):
        raise JobError("This instance already has a code repository.")
    from sudoo import projects  # late: projects/ reads instances' files through this package

    if projects.of_workspace_instance(name):
        raise JobError(
            "This instance belongs to a Workspace, whose code comes from its Product: no repository can be connected."
        )
    clone = store.folder(name) / "addons.connecting"
    shutil.rmtree(clone, ignore_errors=True)  # left over from an attempt that failed halfway
    job.step(f"Downloading the code of {github.repo_name(repo) or repo} ({branch})")
    try:
        submodule_guard.clone(job, repo, branch, clone)
    except JobError:
        shutil.rmtree(clone, ignore_errors=True)
        found = github.diagnose(repo)
        if found:
            job.write(panel_hint(found["message"]))
        raise
    job.step("Putting the code into the instance")
    others = [entry.name for entry in addons.iterdir() if entry.name != ".git"]
    if others:  # a plain instance's add-ons folder is empty: never overwrite what someone put there by hand
        shutil.rmtree(clone, ignore_errors=True)
        raise JobError(f"The add-ons folder is not empty ({', '.join(sorted(others)[:5])}). Empty it first.")
    shutil.rmtree(addons / ".git")
    for entry in clone.iterdir():
        entry.rename(addons / entry.name)
    clone.rmdir()
    env = store.read_env(name)
    from sudoo import projects  # late: projects/ reads instances' files through this package

    project = projects.for_repository(str(github.repo_name(repo)), env["ODOO_VERSION"], env["EDITION"], job.user)
    # it joins its repository's project: one step with any other change of .env made meanwhile
    store.change_env(name, lambda found: {**{k: v for k, v in found.items() if k != "SOURCE"},
                                          "GIT_BRANCH": branch, "PROJECT": project["id"]})  # fmt: skip
    env = store.read_env(name)
    if not (project.get("branches") or {}).get(branch, {}).get("stage"):
        projects.record_branch(project["id"], branch, stage=stages.of(env), changed_by=job.user)
    STATE.update(name, branch_missing=False)
    events.publish("instance", name)
    modules = own_modules(addons) if install_modules else []
    paused = _paused(name)
    python_requirements.apply(job, name)  # before its modules: Odoo refuses those whose libraries are missing
    if modules:
        job.step(f"Installing the repository's modules ({len(modules)})")
        refresh_addons_path(job, name)
        with sleeping.after_work(job, name, paused):
            engines.of(name).up(job, name, "db", timeout=300)
            engines.of(name).stop(job, name, "odoo")
            for db in odoo.databases(name):
                command = odoo.run_cmd(name, "-d", db, "-i", ",".join(modules), "--stop-after-init", "--no-http")
                if job.run_unchecked(command, timeout=3600):
                    job.note(
                        "Some of the repository's modules could not be installed. Odoo works; install them from Apps "
                        "after your administrator has read the server's log.",
                        "warning",
                    )
    elif install_modules:
        job.note("The repository has no Odoo modules to install.")
    job.note(f"Connected to {repo}, branch {branch}. Get latest code and Switch branch work from now on.")
    _apply_code_change(job, name, requirements=False)  # installed above


def _apply_code_change(job: Job, name: str, requirements: bool = True) -> None:
    """After the code changed: its Python requirements, then a paused instance only gets the new addons_path, a
    running one restarts."""
    if requirements:
        python_requirements.apply(job, name)
    if _paused(name):
        refresh_addons_path(job, name)
    else:
        restart(job, name)


def _save_to_github(job: Job, addons: Path, undo: Callable[[], None]) -> None:
    """Push the last commit; if GitHub refuses, run `undo` so the server matches GitHub again, and fail."""
    if not capture(git(addons, "remote", "get-url", "origin")):
        return
    job.step("Saving the change to the repository")
    if job.run_unchecked(git(addons, "push"), timeout=300):
        undo()
        raise JobError(
            "The code repository refused the change. The panel's access key for the repository needs write access "
            "(allow writing for it in the repository's settings). The change was undone on the server."
        )


def add_submodule(job: Job, name: str, url: str, path: str, branch: str | None) -> None:
    addons = store.addons_dir(name)
    job.step(f"Adding submodule {path}")
    home = submodule_guard.home_of(addons)
    parent = capture(git(addons, "remote", "get-url", "origin")).strip()
    submodule_guard.check_scope(url, home, path, parent)
    submodule_guard.check_from(url, parent, path)
    add = ["submodule", "add", *(["-b", branch] if branch else []), "--", url, path]
    job.run(submodule_guard.command(public_only(addons), "-C", str(addons), *add), timeout=1800)
    try:
        submodule_guard.update(job, addons, only=path)
    except Exception:  # one of its own submodules may not be fetched: nothing of it stays
        job.run_unchecked(git(addons, "reset", "--hard", "HEAD"))
        _forget_submodule(job, addons, path)
        raise
    job.run(git(addons, "commit", "-m", f"Add submodule {path}"))

    def undo() -> None:
        job.run_unchecked(git(addons, "reset", "--hard", "HEAD~1"))
        _forget_submodule(job, addons, path)

    _save_to_github(job, addons, undo)
    _apply_code_change(job, name)


def _forget_submodule(job: Job, addons: Path, path: str) -> None:
    job.run_unchecked(git(addons, "submodule", "deinit", "-f", path))
    shutil.rmtree(addons / ".git" / "modules" / path, ignore_errors=True)
    shutil.rmtree(addons / path, ignore_errors=True)


def remove_submodule(job: Job, name: str, path: str) -> None:
    addons = store.addons_dir(name)
    job.step(f"Removing submodule {path}")
    job.run(git(addons, "submodule", "deinit", "-f", path))
    job.run(git(addons, "rm", "-f", path))
    shutil.rmtree(addons / ".git" / "modules" / path, ignore_errors=True)
    job.run(git(addons, "commit", "-m", f"Remove submodule {path}"))

    def undo() -> None:
        job.run_unchecked(git(addons, "reset", "--hard", "HEAD~1"))
        with contextlib.suppress(JobError):
            submodule_guard.update(job, addons, only=path)

    _save_to_github(job, addons, undo)
    _apply_code_change(job, name)
