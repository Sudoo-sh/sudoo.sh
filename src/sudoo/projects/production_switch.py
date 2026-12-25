"""Use this branch for production: the production instance keeps its database, its files and its address, and only
the branch whose code feeds it changes.

Moving a branch into production (PUT .../stage) makes that branch's own instances production. This is the other
option, offered next to it (BRANCH_PRODUCTION_SWITCH): the existing production instance switches to the branch's code.
Nothing is written to GitHub. One job on the production instance, each step said in its log. The branch is downloaded
(git fetch) before the first of them, while production serves: when that fails, nothing changed.

    1. maintenance   BRANCH_PRODUCTION_SWITCH_MAINTENANCE (on): Odoo is stopped and visitors see the maintenance page
                     (the gateway asks in_maintenance) until the new code runs; nothing is written meanwhile
    2. backup        a fresh backup of production (before-update); when it fails, Odoo starts again and nothing else
                     happens
    3. code          the branch's code is checked out (with its submodules)
    4. update        the modules whose files changed are upgraded (odoo -u); none changed: the add-ons path only
    5. start         Odoo starts on the new code and must answer
    6. record        only now the branch becomes the project's production branch in place of the earlier one

Without maintenance production serves until it restarts, and what is written after the backup is lost when that is
restored. With UPDATE_STOP_BEFORE_BACKUP the backup then comes after step 3: Odoo stops before it when modules changed.

A failure at 3-5 puts production back: the earlier branch at its earlier commit, the backup restored when
an upgrade ran (a schema change is undone only by that restore, which loses what was written since: the dialog says
so), and Odoo started again. The production branch record is not touched. The GitHub default branch is never changed
by the panel: the job ends with a reminder and the exact steps (default_branch_steps).

Before anything changes (no backup, no maintenance, no stop), branch_refusal checks the branch the way a build's
preflight does (repos/preflight.py: the repository can be read, the branch exists on GitHub, every submodule's
address is allowed) and that none of its modules is written for another Odoo version than production's; the route
answers 422 otherwise. A production instance switched to another branch (POST .../actions/switch-branch) is checked
the same way.

An instance whose code is a set of apps (repository_app.py) goes the way of its other updates (built_code.py
switch_branch): the branch's code of the project's app is built while production serves, then the backup, the exchange,
the migration when it is needed and the start, and everything back when one fails. The other apps stay as they are.

The route (web/v1/branch_flows.py) checks first: projects.manage in both branches, instances.update on production,
the pre-promotion checklist (red items block unless "promote_anyway", audit-logged), "confirm_production", the
project's name typed, and the "Confirm it's you" window.
"""

from __future__ import annotations

import threading
from collections.abc import Mapping
from contextlib import nullcontext
from pathlib import Path
from typing import Any

from sudoo import engines, exposure, projects
from sudoo.config import settings
from sudoo.core import audit, jobs
from sudoo.core.jobs import Job, JobError
from sudoo.core.state import STATE
from sudoo.frameworks.base import Framework
from sudoo.instances import backups, built_code, managed_names, operations, stages, store, undone_state
from sudoo.projects import app_instances, branches, builds, promotion, repository_app, staging
from sudoo.repos import mirror, preflight, submodule_guard
from sudoo.repos import modules as repository_modules
from sudoo.repos.gitrepo import changed_modules, git, origin_url, snapshot

KIND = "production-switch"
MAINTENANCE: set[str] = set()
_lock = threading.Lock()
WARNING = (
    "The production database is kept and upgraded with the branch's modules. If anything fails, the panel puts the "
    "earlier code back; a database change is undone only by restoring the backup taken first, which loses what was "
    "written in between."
)


WARNING_APP = (
    "The production database is kept, and migrated when the branch's code needs that. If anything fails, the panel puts the "
    "earlier code back, and the backup taken first when the data was changed, which loses what was written in between."
)


def in_maintenance(name: str) -> bool:
    """Whether instance `name` is being switched to another branch with its visitors shown the maintenance page."""
    with _lock:
        return name in MAINTENANCE


def default_branch_steps(project: Mapping[str, Any], branch: str) -> dict[str, Any]:
    """How to make `branch` the GitHub default branch by hand (the panel never changes it)."""
    return {
        "url": f"https://github.com/{project['repository']}/settings",
        "steps": [
            f"Open https://github.com/{project['repository']}/settings (General).",
            'Under "Default branch", press the switch button (two arrows).',
            f"Choose {branch} and press Update, then confirm.",
        ],
    }


def offer(project: Mapping[str, Any], branch: str, user: Mapping[str, Any] | None, deep: bool = True) -> dict[str, Any]:
    """What the dialog shows: {"available", "reason" (off, production_already, no_production, busy, same_branch or ""),
    "branch", "production" {"branch", "instance", "address"}, "checklist", "maintenance", "warning",
    "default_branch"}."""
    production = staging.production_instance(project)
    current = projects.branch_of(production) if production else None
    reason = ""
    if not settings.branch_production_switch:
        reason = "off"
    elif projects.branch_stage(project, branch) == stages.PRODUCTION:
        reason = "production_already"
    elif production is None:
        reason = "no_production"
    elif current == branch:
        reason = "same_branch"
    elif jobs.busy(production):
        reason = "busy"
    checklist = None
    if deep and production is not None and not reason:
        found = promotion.check(project, branch, user, merge=True)
        checklist = {k: found[k] for k in ("items", "blocked", "blocking")}
    return {
        "available": not reason,
        "reason": reason,
        "branch": branch,
        "production": {
            "branch": current,
            "instance": production,
            "address": exposure.address(production) if production else None,
        },
        "checklist": checklist,
        "maintenance": bool(settings.branch_production_switch_maintenance),
        "warning": WARNING if repository_app.framework_of(project) is None else WARNING_APP,
        "default_branch": default_branch_steps(project, branch),
    }


def foreign_modules(address: str, branch: str, series: str) -> list[str]:
    """The modules of `branch` whose version names another Odoo series than `series` (read from the panel's own copy
    of the repository, repos/mirror.py); [] when the copy cannot be read (the switch itself then says why)."""
    try:
        path = mirror.refresh(address)
        found = mirror.manifests(path, repository_modules.branch_commit(path, branch))
    except mirror.GitError:
        return []
    return sorted(
        name
        for name, module in found.items()
        if str(module.get("version") or "").count(".") >= 3 and backups.series(module["version"]) not in (None, series)
    )


def branch_refusal(name: str, branch: str) -> str | None:
    """Why production instance `name` cannot take the code of `branch`, found before anything changes, or None: the
    repository cannot be read, the branch is not on GitHub, a submodule's address is not allowed (repos/preflight.py),
    or its modules are written for another Odoo version than the instance runs."""
    env = store.read_env(name)
    project = projects.get(str(env.get("PROJECT") or "")) if env.get("PROJECT") else None
    if project and project.get("repository"):
        address, home = f"https://github.com/{project['repository']}", str(project["id"])
    else:
        address, home = origin_url(store.addons_dir(name)), None
    if not address:
        return None
    if project and (framework := repository_app.framework_of(project)) is not None:
        return _app_refusal(project, framework, env, branch)
    problems = preflight.check(address, branch, home)
    if problems:
        return f"{problems[0]['message']} Nothing was changed."
    series = backups.series(env.get("ODOO_VERSION", "")) or ""
    foreign = foreign_modules(address, branch, series) if series else []
    if foreign:
        return (
            f"Modules of {branch} are written for another Odoo version than {series} ({', '.join(foreign[:8])}): "
            "production cannot run them. Nothing was changed."
        )
    return None


def _app_refusal(project: Mapping[str, Any], framework: Framework, env: Mapping[str, str], branch: str) -> str | None:
    heads, _, error = branches.heads(project, refresh=True)
    if error:
        return f"{error} Nothing was changed."
    if branch not in heads:
        return f"The branch {branch} is not in the repository. Nothing was changed."
    if problem := framework.branch_problem(branch):
        return f"{problem} Nothing was changed."
    try:
        app_instances.check_branch(project, heads[branch], framework.version_of(env))
    except projects.ProjectError as refused:
        return f"{refused} Nothing was changed."
    return None


def _run_with_apps(job: Job, project_id: str, name: str, branch: str, user: str, app: str, maintenance: bool) -> None:
    old = store.read_env(name).get("GIT_BRANCH", "")

    def stopped() -> None:
        if maintenance:  # from the moment production stops, its visitors see the maintenance page
            with _lock:
                MAINTENANCE.add(name)

    try:
        built_code.switch_branch(job, name, app, branch, stopped)
    except Exception as error:
        audit.record(job.user, None, "production branch switch failed", name, ok=False, detail=str(error)[:500])
        raise
    finally:
        with _lock:
            MAINTENANCE.discard(name)
    _record(project_id, name, old, branch, user)
    job.note(f"Production now runs {branch}.")


def run(job: Job, project_id: str, name: str, branch: str, user: str, maintenance: bool) -> None:
    """The switch itself (a job on the production instance `name`)."""
    if (found := repository_app.of_instance(name)) is not None:
        _run_with_apps(job, project_id, name, branch, user, found[2], maintenance)
        return
    addons = store.addons_dir(name)
    old = store.read_env(name).get("GIT_BRANCH", "")
    before = snapshot(addons)
    job.expect(6 + int(maintenance))
    late = settings.update_stop_before_backup and not maintenance  # it serves until it is known that modules change
    saved: list[Path] = []
    touched = started = False
    job.step(f"Downloading the latest code of {branch}")
    job.run(git(addons, "fetch", "origin", branch), timeout=900)  # production serves: a failure here changes nothing
    try:
        if maintenance:
            with _lock:
                MAINTENANCE.add(name)
        if not late:
            try:
                with operations._or_as_it_was(job, name) if maintenance else nullcontext():
                    if maintenance:
                        job.step("Putting production in maintenance")
                        engines.of(name).stop(job, name, "odoo")
                    saved = _back_up(job, name, before)
            except Exception as error:
                raise JobError(f"The backup of production failed ({error}), so nothing was changed.") from error
        try:
            job.step(f"Switching the code to {branch}")
            job.run(git(addons, "checkout", "-B", branch, f"origin/{branch}"))
            job.run(git(addons, "branch", f"--set-upstream-to=origin/{branch}", branch))
            submodule_guard.check_folder(addons)
            job.run(git(addons, "submodule", "update", "--init", "--recursive"), timeout=1800)
            store.update_env(name, GIT_BRANCH=branch)
            modules = changed_modules(addons, before, snapshot(addons))
            if late:
                if modules:
                    job.step("Stopping Odoo")
                    engines.of(name).stop(job, name, "odoo")
                saved = _back_up(job, name, before)
            if modules:
                touched = True
                operations._upgrade(job, name, modules)
            else:
                operations.refresh_addons_path(job, name)
                job.note("No module changed: no upgrade was needed.")
            job.step("Starting Odoo on the new code")
            started = True
            operations._start_odoo(job, name, restart=True, strict=True)
        except Exception as error:
            _put_back(job, name, old, branch, before, saved if touched else [], started, error)
    finally:
        with _lock:
            MAINTENANCE.discard(name)
    _record(project_id, name, old, branch, user)
    project = projects.get(project_id) or {"repository": ""}
    steps = default_branch_steps(project, branch)
    job.note(
        f"Production now runs {branch}. Set the GitHub default branch to {branch} too (the panel does not change it): "
        + " ".join(steps["steps"])
    )


def _back_up(job: Job, name: str, before: dict[str, str]) -> list[Path]:
    job.step("Backing up production before the switch")
    saved = backups.create(job, name, "before-update", revision=before["."])
    job.note(f"Backup taken first: {', '.join(path.name for path in saved)}")
    return saved


def _record(project_id: str, name: str, old: str, branch: str, user: str) -> None:
    keep = projects.stays_production(project_id, old, without=name)
    project = projects.get(project_id) or {}
    earlier = projects.branch_stage(project, branch, [])
    projects.move_production(project_id, old, branch, user, keep)
    STATE.update(name, branch_missing=False)
    managed_names.wake()  # its managed name follows the branch
    builds.stage_changed(
        project_id, branch, earlier, stages.PRODUCTION, user,
        reason=f"Production ({name}) now runs this branch's code; its database, files and address were kept.",
    )  # fmt: skip
    audit.record(user, None, "production branch switched", name, detail=f"{project_id}: {old} -> {branch}")


def _put_back(
    job: Job, name: str, old: str, branch: str, before: dict[str, str], backup: list[Any], started: bool,
    error: Exception,
) -> None:  # fmt: skip
    """After a failure: the earlier branch at its earlier commit, the backup when the database may have changed (what
    was written since Odoo `started` on the new code is kept first: instances/undone_state.py), and Odoo started.
    Always raises JobError saying what happened."""
    job.mark_failure()
    addons = store.addons_dir(name)
    stopped = bool(backup) and undone_state.stop(job, name)
    kept = undone_state.keep(job, name, backup, "switch", branch) if backup and started else ""
    job.step(f"Putting production back on {old}")
    problem = ""
    try:
        job.run(git(addons, "checkout", "-B", old, before["."]))
        job.run(git(addons, "branch", f"--set-upstream-to=origin/{old}", old))
        operations._reset_code(job, addons, before)
        store.update_env(name, GIT_BRANCH=old)
        if backup:
            if not stopped:
                engines.of(name).stop(job, name, "odoo")
            for path in backup:
                found = backups.FILE_RE.match(path.name)
                backups.restore(job, name, {"file": path.name, "db": found["db"] if found else ""})
        operations._start_odoo(job, name, restart=True, strict=True)
    except Exception as undo:  # noqa: BLE001 - said in the job's message, which ends it
        problem = str(undo) or type(undo).__name__
        job.write(f"Putting production back failed: {problem}\n")
    if problem:
        message = (
            f"Switching production to {branch} failed ({error}), and putting it back on {old} failed too. "
            "Restore the backup taken first by hand (Backups tab)."
        )
    else:
        restored = " and its backup restored" if backup else ""
        message = f"Switching production to {branch} failed ({error}); it was put back on {old}{restored}."
    message += kept
    audit.record(job.user, None, "production branch switch failed", name, ok=False, detail=message[:500])
    raise JobError(message) from error
