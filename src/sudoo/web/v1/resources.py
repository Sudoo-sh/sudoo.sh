"""The resources of /api/v1 as JSON documents: the same shapes in answers and in live events.

No resource contains a password, a key or a port; the instance's credentials are a separate resource that only
roles with "instances.credentials" can read (GET /api/v1/instances/<name>/credentials).
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from typing import Any

from sudoo import engines, exposure, frameworks, projects
from sudoo.config import settings
from sudoo.core import build_reasons, jobs
from sudoo.core.cache import VersionedMemo
from sudoo.core.state import STATE
from sudoo.frameworks.importing import IMPORTED
from sudoo.instances import (
    app_updates,
    backup_schedule,
    backups,
    gateway,
    integrity,
    metrics,
    monitor,
    operations,
    restore_copy,
    stages,
    store,
)
from sudoo.projects import app_instances, repository_app
from sudoo.repos.gitrepo import commits, origin_url, submodules

from .responses import PREFIX, iso


def job_reference(job: jobs.Job) -> dict[str, Any]:
    return {
        "id": job.id,
        "action": job.action,
        "status": job.status,
        "progress_percent": job.progress_percent(),
        "expected_steps": job.expected_steps,
        "links": {"self": f"{PREFIX}/jobs/{job.id}"},
    }


def job_steps(job: jobs.Job) -> list[dict[str, Any]]:
    """The job's steps as users see them: title, status, when it started, and while it runs how far it is (a plain
    sentence and, when known, a percentage). Never the job's technical log, which stays on the server."""
    shown = []
    for step in job.steps:
        running = step["status"] == "running"
        shown.append(
            {
                "title": step["title"],
                "status": step["status"],
                "started_at": iso(step.get("started")),
                "progress": step.get("progress") if running else None,
                "progress_percent": step.get("percent") if running else None,
            }
        )
    return shown


def _build_reasons(found: object) -> dict[str, Any] | None:
    """Why code could not be built (core/build_reasons.py), for the reader's own language; None for anything else."""
    if not isinstance(found, dict) or not (reasons := build_reasons.known(found)):
        return None
    kept = found.get("kept")
    return {"kept": kept if kept in build_reasons.KEPT else None, "reasons": reasons}


def failure_resource(found: dict[str, Any] | None) -> dict[str, Any] | None:
    """ "Why it failed" (core/failure.py): {"step", "reason", "kind", "details": [lines], "repository"} and, when
    core/failure_rules.py recognised the cause, "rule" ({"id", "title", "explanation", "fix", "captured",
    "excerpt_line"?}); None when nothing failed. The details are the few lines that explain the failure, cleaned;
    never the technical log. "lines": the last lines of the failed step the job kept (FAILURE_LOG_LINES, secrets
    hidden; [] for older entries), only for people who may read the branch's logs (failure_without_log empties them).
    A submodule the panel did not download adds "submodule" (repos/submodule_guard.SubmoduleRefused), and code that could not be
    built adds "build" (core/build_reasons.py): what was missing, for everyone who sees the failure."""
    if not found:
        return None
    shown: dict[str, Any] = {
        "step": found.get("step"),
        "reason": found.get("reason") or "",
        "kind": found.get("kind") or "other",
        "details": list(found.get("details") or []),
        "repository": found.get("repository"),
        "lines": [str(line) for line in found.get("lines") or []],
    }
    submodule = found.get("submodule")
    if isinstance(submodule, dict):
        shown["submodule"] = {
            key: submodule.get(key) for key in ("code", "path", "address", "repository", "host", "project", "home")
        }
    if built := _build_reasons(found.get("build")):
        shown["build"] = built
    rule = found.get("rule")
    if isinstance(rule, dict) and rule.get("id"):  # older entries and unrecognised causes have no "rule" key
        shown["rule"] = {
            "id": str(rule["id"]),
            "title": str(rule.get("title") or ""),
            "explanation": str(rule.get("explanation") or ""),
            "fix": str(rule.get("fix") or ""),
            "captured": {str(k): str(v) for k, v in dict(rule.get("captured") or {}).items()},
        } | ({"excerpt_line": int(rule["excerpt_line"])} if rule.get("excerpt_line") else {})
    fix = found.get("fix")
    if isinstance(fix, dict) and fix.get("url"):  # the page that solves it (a check before a build or a creation)
        shown["fix"] = {"url": str(fix["url"]), "label": str(fix.get("label") or "")}
    if found.get("technical") and _technical_shown():  # ERRORS_TECHNICAL_DETAILS, administrators only
        shown["technical"] = str(found["technical"])
    return shown


def _technical_shown() -> bool:
    from flask import has_request_context

    from ..security import shows_technical_details

    return has_request_context() and shows_technical_details()


def failure_without_log(failure: Any) -> Any:
    """A failure for someone who may not read the logs: the step, the reason and the recognised cause's own text,
    without the lines, the repository or what the cause captured from the log."""
    if not isinstance(failure, dict):
        return failure
    hidden = {**failure, "details": [], "repository": None, "lines": []}
    rule = failure.get("rule")
    if isinstance(rule, dict):
        hidden["rule"] = {k: v for k, v in rule.items() if k != "excerpt_line"} | {"captured": {}}
    return hidden


def job_for(user: Any, resource: dict[str, Any]) -> dict[str, Any]:
    """A job resource for `user`: without the failure's lines and details when they may not read the logs of its
    instance (a panel job's, or another server's, is shown as it is: only people who see everything get those)."""
    from sudoo.projects import access

    instance = str(resource.get("instance") or "")
    failure = resource.get("failure")
    if not failure or not instance or jobs.is_panel_job(instance) or not isinstance(user, dict):
        return resource
    if access.allowed_instance(user, "instances.logs", instance):
        return resource
    return {**resource, "failure": failure_without_log(failure)}


def current_job(job: jobs.Job) -> dict[str, Any]:
    """An instance's job in progress: its reference with the steps so far, and a seamless update's phases."""
    return job_reference(job) | {"steps": job_steps(job), "switch": _switch(job.details.get("switch"))}


def job_resource(job: jobs.Job) -> dict[str, Any]:
    """A job as the API and the live events show it: its steps, notes, result and, when it failed, the plain-language
    hint. The technical log is never part of it (docker logs sudoo-panel has it)."""
    return {
        "id": job.id,
        "instance": job.instance,
        "action": job.action,
        "kind": job.kind,
        "status": job.status,  # queued, running, success, failed
        "progress_percent": job.progress_percent(),  # None when the number of steps is not known in advance
        "expected_steps": job.expected_steps,
        "requested_by": job.user,
        "started_at": iso(job.started),
        "finished_at": iso(job.finished),
        "steps": job_steps(job),
        "notes": job.notes,
        "error": job.hint if job.status == "failed" else None,
        "failure": failure_resource(job.failure) if job.status == "failed" else None,
        "switch": _switch(job.details.get("switch")),  # a seamless update's phases (instances/seamless.py)
        "links": {
            "self": f"{PREFIX}/jobs/{job.id}",
            "instance": None if jobs.is_panel_job(job.instance) else f"{PREFIX}/instances/{job.instance}",
        },
    }


def _switch(found: Any) -> dict[str, Any] | None:
    from .project_build_history import switch_resource  # late: that module imports this one

    return switch_resource(found)


def _usage(name: str) -> dict[str, Any]:
    figures = metrics.INSTANCES.get(name)
    if figures:
        return {key: value for key, value in figures.items() if key != "running"}
    measured = monitor.STATUS.get(name, {})
    return {"cpu_percent": measured.get("cpu", 0), "memory_bytes": measured.get("memory", 0)}


def rollback(name: str) -> dict[str, Any] | None:
    """The instance's Rollback offer after a restore: {"backups", "taken_at", "until"}, or None (no restore in the
    last ROLLBACK_HOURS, or it was rolled back already)."""
    snapshot = backups.rollback_snapshot(name)
    if not snapshot:
        return None
    return {
        "backups": [b["file"] for b in snapshot],
        "taken_at": iso(snapshot[0]["created"]),
        "until": iso(snapshot[0]["created"] + settings.rollback_hours * 3600),
    }


def update_failure(found: dict[str, Any] | None) -> dict[str, Any] | None:
    """The instance's last update failed (operations.update_code): when, the job, the sentence that says what happened,
    and whether the instance was put back to its previous version; None after an update that worked. "build": what was
    missing when the code could not be built, else None; "next_try": when it is tried again by itself, else None."""
    if not found:
        return None
    return {
        "message": found.get("message", ""),
        "failed_at": iso(found.get("at")),
        "rolled_back": bool(found.get("rolled_back")),
        "job": f"{PREFIX}/jobs/{found['job']}" if found.get("job") else None,
        "build": _build_reasons(found.get("build")),
        "next_try": iso(found.get("next_try")),
    }


def drift(found: dict[str, Any] | None) -> dict[str, Any] | None:
    """Changes made to the instance outside the panel (instances/integrity.py), or None: when they were found, what
    they are, and whether the panel puts its configuration back ("restore") or only reports them ("warn")."""
    if not found:
        return None
    return {"detected_at": iso(found.get("found_at")), "items": list(found.get("items", [])), "action": found["action"]}


# An instance's commits and submodules come from git (several commands); its code changes through jobs, so they are
# read again after every job on it, while one runs, and at least every 30 seconds (changes made by hand).
_CODE: VersionedMemo[tuple[list[dict[str, str]], list[dict[str, str]]]] = VersionedMemo(seconds=30)


def code(name: str) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """(recent commits, submodules) of the instance."""
    addons_dir = store.addons_dir(name)
    version = jobs.generation(name) if not jobs.busy(name) else -time.monotonic_ns()

    def read() -> tuple[list[dict[str, str]], list[dict[str, str]]]:
        found = app_instances.recent(name)
        return (commits(addons_dir), submodules(addons_dir)) if found is None else (found, [])

    return _CODE.get(name, version, read)


def backup_resource(backup: dict[str, Any]) -> dict[str, Any]:
    """A backup as GET /api/v1/backups lists it: the file's facts and what its manifest says."""
    return backup | backups.details(backup["file"])


def project_reference(project_id: str | None) -> dict[str, Any] | None:
    """{"id", "name", "links"} of the project an instance belongs to, or None."""
    found = projects.get(project_id or "")
    if found is None:
        return None
    return {"id": found["id"], "name": found["name"], "links": {"self": f"{PREFIX}/projects/{found['id']}"}}


def branch_lock(project_id: str | None, branch: str | None) -> dict[str, Any] | None:
    """The lock of the branch an instance follows: {"locked_by", "locked_at", "reason", "allow"}, or None."""
    from sudoo.projects import access

    found = projects.get(project_id or "")
    return access.describe_lock(access.lock_of(found, branch)) if found and branch else None


def branch_client_access(project_id: str | None, branch: str | None) -> dict[str, Any] | None:
    """The client's switch of the branch an instance follows (projects/clients.py), or None: the project has no
    client."""
    from sudoo.projects import clients

    found = projects.get(project_id or "")
    return clients.describe(found, branch or None) if found else None


def server_reference() -> dict[str, Any]:
    """The server an instance of this process runs on: the main server (an agent's answers are given the server's
    own reference by the panel)."""
    from sudoo.premium import servers

    return servers.reference(servers.MAIN)


def runtime(
    framework_id: str, version: str, edition: str | None, database: str | None, apps: list[str] | None = None
) -> dict[str, Any]:
    """What an instance runs, whatever that is: its "runtime", and the "capabilities" of its framework (none when this
    panel does not have it). `apps`: the names of its apps, for a framework that calls it after them."""
    try:
        framework = frameworks.named(framework_id)
        title = framework.manifest.name if apps is None else framework.name_with(apps)
        capabilities = sorted(framework.manifest.capabilities)
    except frameworks.UnknownFramework:
        title, capabilities = framework_id, []
    facts: dict[str, Any] = {
        "framework": framework_id,
        "name": title,
        "version": version,
        "edition": edition,
        "database": database,
    }
    return {"runtime": facts, "capabilities": capabilities}


def _runtime_of(env: dict[str, str]) -> dict[str, Any]:
    framework_id = frameworks.id_of(env)
    try:
        framework = frameworks.named(framework_id)
        version, edition, apps = framework.version_of(env), framework.edition_of(env), framework.apps_of(env)
    except frameworks.UnknownFramework:
        version, edition, apps = "", None, []
    names = [app["name"] for app in apps]
    return {**runtime(framework_id, version, edition, env.get("DB_NAME") or None, names), "apps": apps}


def creating_resource(job: jobs.Job, full: bool = False) -> dict[str, Any]:
    """An instance whose creation is queued or running and whose files do not exist yet: the instance resource with
    what the creation's plan says (job.details), status "creating" and the job as current_job; the rest is empty."""
    plan = job.details
    repo = plan.get("repo") or None
    odoo = None
    if (plan.get("framework") or frameworks.DEFAULT) == frameworks.DEFAULT:
        odoo = {
            "version": plan.get("version", ""),
            "edition": plan.get("edition", "community"),
            "database": plan.get("db_name", ""),
        }
    resource: dict[str, Any] = {
        "name": job.instance,
        "status": "creating",
        "server": server_reference(),
        "stage": plan.get("stage") or stages.DEFAULT,
        "project": project_reference(plan.get("project")),
        "lock": branch_lock(plan.get("project"), plan.get("branch")),
        "client_access": branch_client_access(plan.get("project"), plan.get("branch")),
        "url": None,
        "odoo": odoo,
        **runtime(
            plan.get("framework") or frameworks.DEFAULT,
            str(plan.get("version") or ""),
            plan.get("edition") or None,
            plan.get("db_name") or None,
            plan.get("app_names"),
        ),
        "apps": [],  # known once their code is fetched
        "source": "repository" if repo else "plain",
        "git": {
            "repository": repo,
            "branch": plan.get("branch") or None,
            "branch_deleted_on_github": False,
            "branch_archived": None,
            "commit": None,
        },
        "settings": {
            "auto_update": bool(plan.get("auto_update")),
            "auto_upgrade": bool(plan.get("auto_upgrade")),
            "auto_pause": bool(plan.get("auto_pause")),
            "delete_after_days": int(plan.get("delete_after_days") or 0),
        },
        "usage": {"cpu_percent": 0, "memory_bytes": 0},
        "uptime": None,
        "gateway_error": None,
        "drift": None,
        "update_failure": None,
        "created_at": iso(job.started),
        "created_by": plan.get("created_by") or job.user,
        "owner": plan.get("created_by") or job.user,
        "last_visit_at": None,
        "pauses_at": None,
        "expires_at": None,
        "current_job": current_job(job),
        "links": {"self": f"{PREFIX}/instances/{job.instance}"},
    }
    if full:
        resource |= {
            "disk": {"database_bytes": None, "files_bytes": None},
            "recent_commits": [],
            "submodules": [],
            "backups": [],
            "restorable_backup": None,
            "rollback": None,
            "newer_odoo_image": False,
            "odoo_updates": None,
            "recent_jobs": [job_reference(job)],
        }
    return resource


ARCHIVE_BACKUP_SECONDS = 3600  # an archive's backup ends at most this long before the instance is switched off


def _archived(name: str, state: dict[str, Any]) -> dict[str, Any] | None:
    """{"at", "backup"} of an instance backed up and switched off because its branch was deleted, while the branch is
    still gone; "backup" is the file name (downloaded through /api/v1/backups/<file>) or None when it is not certain
    which backup it was (the page then links the instance's Backups tab). Archives made before the file was recorded
    take the instance's newest manual backup that ended within ARCHIVE_BACKUP_SECONDS before the switch-off."""
    found = state.get("archived")
    if not state.get("branch_missing") or not isinstance(found, dict):
        return None
    file = found.get("backup") or None
    at = found.get("at")
    if file is None and "backup" not in found and isinstance(at, int | float):
        made = [
            b
            for b in backups.of_instance(name, ("manual",))
            if at - ARCHIVE_BACKUP_SECONDS <= float(b["created"]) <= at + 60
        ]
        file = max(made, key=lambda b: float(b["created"]))["file"] if made else None
    return {"at": at, "backup": file}


def _from_backup(env: dict[str, str]) -> dict[str, Any] | None:
    """{"file", "instance", "taken_at"} of the backup the instance was started from (instances/restore_copy.py)."""
    found = restore_copy.from_backup(env)
    return found and {**found, "taken_at": iso(found["taken_at"])}


def _safe_copy(name: str, env: Mapping[str, str], state: Mapping[str, Any]) -> dict[str, Any] | None:
    """What a safe copy of a production instance is at: when its data was taken, whether it is `unfinished` (it stays
    off then), whether a refresh keeps what it holds, and, of an unfinished one, when the last state was taken that a
    deletion keeps (None: there is none). None for any other instance. Which instance it is a copy of is
    not for everybody who sees the copy, so it is not said."""
    from sudoo.instances import built_code

    if env.get(built_code.COPY_OF, "") in ("", IMPORTED) or stages.is_production(env):
        return None
    key = frameworks.copying_key(env)
    unfinished = bool(key and env.get(key))
    last = backups.last_state(name) if unfinished else None
    return {
        "refreshed_at": iso(state.get("rebuilt_at")),
        "unfinished": unfinished,
        "last_state_at": iso(last["created"]) if last else None,
        "keeps_state": bool(settings.copy_refresh_backup),
    }


def _unfinished_copy(name: str, env: Mapping[str, str]) -> dict[str, Any] | None:
    """For an instance that stays off because another instance's data was not made ready in it (integrity.begin_copy):
    whether a rebuild from production would finish it (`can_rebuild`; the restore of a backup does too), and when the
    last state was taken that a deletion keeps (None: there is none). None for every other instance, for a safe
    copy (_safe_copy) and for an import that was cut off (import_unfinished). Which instance the data is of is not said.
    """
    from sudoo.instances import built_code
    from sudoo.projects import staging

    key = frameworks.copying_key(env)
    if not key or env.get(key, "") in ("", IMPORTED) or env.get(built_code.COPY_OF):
        return None
    last = backups.last_state(name)
    return {
        "can_rebuild": staging.rebuild_refusal(name) is None,
        "last_state_at": iso(last["created"]) if last else None,
    }


def _importable(name: str, env: Mapping[str, str]) -> bool:
    from sudoo.instances import site_import

    return frameworks.id_of(env) == frameworks.DEFAULT or site_import.possible(name)


def not_answering(name: str) -> dict[str, Any] | None:
    from sudoo.instances import stall

    found = stall.of(name)
    if found is None:
        return None
    progress = found["progress"]
    return {
        "state": found["state"],
        "since": iso(found["since"]),
        "moved_at": iso(found["moved_at"]),
        "progress": (
            {**{k: progress[k] for k in ("module", "number", "of")}, "since": iso(progress["since"])}
            if progress
            else None
        ),
        "cause": found["cause"],
        "ways": list(stall.ways(name)),
    }


def instance_resource(name: str, full: bool = False) -> dict[str, Any]:
    """An instance as the API shows it: grouped, ISO times, no passwords or ports. While it is being created, its
    status is "creating"; before its files exist, what its creation's plan says (creating_resource)."""
    creation = jobs.creating(name)
    if creation and not store.exists(name):
        return creating_resource(creation, full)
    env, measured, state = store.read_env(name), monitor.STATUS.get(name, {}), STATE.get(name)
    status = "creating" if creation else monitor.status(name)
    commit = (measured.get("commit") or "").split("|")
    last_visit = state.get("last_visit")
    pausing = stages.pauses_when_idle(env) and settings.idle_hours > 0 and status == "online" and last_visit
    current = jobs.ACTIVE_JOB.get(name) or creation
    resource: dict[str, Any] = {
        "name": name,
        "status": status,  # creating, online, starting, busy, paused, switched_off, stopped, unknown
        "server": server_reference(),  # this server; another server's instances: premium/servers.py
        "engine": engines.kind_of(env),  # docker, or kubernetes (beta): engines/
        "stage": stages.of(env),  # production, staging, development (instances/stages.py)
        "project": project_reference(env.get("PROJECT")),  # None: standalone (plain Odoo)
        "lock": branch_lock(env.get("PROJECT"), env.get("GIT_BRANCH")),  # the branch's lock (projects/access.py)
        "client_access": branch_client_access(env.get("PROJECT"), env.get("GIT_BRANCH")),  # projects/clients.py
        "url": exposure.address(name),
        "odoo": (  # None for another framework: "runtime" says what every instance runs
            {"version": env["ODOO_VERSION"], "edition": env["EDITION"], "database": env["DB_NAME"]}
            if frameworks.id_of(env) == frameworks.DEFAULT
            else None
        ),
        **_runtime_of(env),
        # "plain": Odoo without a repository (store.plain; instances made before SOURCE was recorded: no remote)
        "source": (
            "plain"
            if store.plain(env)
            or not (repository_app.of_instance(name) is not None or origin_url(store.addons_dir(name)))
            else "repository"
        ),
        "git": {
            "repository": measured.get("repo") or None,
            "branch": env["GIT_BRANCH"] or None,
            "branch_deleted_on_github": bool(state.get("branch_missing")),
            # backed up and switched off by the project's branch_deleted option (projects/automation.archive)
            "branch_archived": _archived(name, state),
            "commit": (
                dict(zip(("sha", "subject", "age", "author"), commit, strict=True)) if len(commit) == 4 else None
            ),
        },
        "settings": {
            "auto_update": env["AUTO_UPDATE"] == "true",
            "auto_update_possible": app_updates.possible(name),
            "auto_upgrade": env["AUTO_UPGRADE"] == "true",
            "auto_pause": env["AUTO_PAUSE"] == "true",
            "delete_after_days": int(env["DELETE_AFTER_DAYS"]),
        },
        "usage": _usage(name),
        "uptime": measured.get("uptime") or None,
        "gateway_error": gateway.LISTENER_ERRORS.get(name),
        "drift": drift(state.get("drift")),
        "update_failure": update_failure(state.get("update_failed")),
        "created_at": iso(env["CREATED_AT"]),
        "created_by": env.get("CREATED_BY") or None,
        "owner": env.get("OWNER") or env.get("CREATED_BY") or None,  # instances/ownership.py
        # the backup it was started from (Restore to a new instance, or New instance from a backup), or None
        "from_backup": _from_backup(env),
        "safe_copy": _safe_copy(name, env, state),
        "unfinished_copy": _unfinished_copy(name, env),
        "importable": _importable(name, env),  # whether Import database is offered
        # an import replaced its data and did not end: it stays off until it is rolled back, restored or imported again
        "import_unfinished": (cut_off := env.get(frameworks.copying_key(env) or "-") == IMPORTED),
        # when the last state was taken that a deletion keeps then (None: there is none)
        "import_last_state_at": iso(last["created"]) if cut_off and (last := backups.last_state(name)) else None,
        "last_visit_at": iso(last_visit),
        "pauses_at": iso(float(last_visit or 0) + settings.idle_hours * 3600) if pausing else None,
        "expires_at": iso(operations.expires_at(env)),
        # stopped at the end of its lifetime (not production, not yet deleted): when, and when it will be deleted
        "built_seconds": state.get("built_seconds"),
        "expired_at": iso(state.get("expired_at")),
        "deletes_at": (
            iso(float(state["expired_at"]) + settings.expiry_grace_days * 86400) if state.get("expired_at") else None
        ),
        "not_answering": not_answering(name),  # what it does while it runs and answers nobody (instances/stall.py)
        "installing": frameworks.of(name).installing(name) if current else None,
        "current_job": current_job(current) if current else None,
        "links": {"self": f"{PREFIX}/instances/{name}"},
    }
    from sudoo.instances import managed_names

    resource["managed_name"] = managed_names.resource(name)  # its name under Sudoo.sh's domain (every plan), or None
    if full:
        resource["apps"] = app_updates.shown_apps(env, resource["apps"])
        recent_commits, found_submodules = code(name)
        from sudoo.instances import disk_use

        monitor.disk_usage(name)  # measured again first when it is due
        latest = backups.latest(name)
        from sudoo.instances import odoo_updates

        newer = integrity.newer_odoo_image(name)
        resource |= {
            "disk": disk_use.usage(name, stages.of(env)),
            "recent_commits": recent_commits,
            "submodules": found_submodules,
            "backups": [
                {
                    "file": b["file"],
                    "kind": b["kind"],
                    "database": b["db"],
                    "size_bytes": b["size"],
                    "created_at": iso(b["created"]),
                    "revision": backups.details(b["file"])["revision"],
                    "comment": backups.details(b["file"])["comment"],
                }
                for b in backups.own_backups(name)
            ],
            "restorable_backup": (latest or {}).get("file"),
            # how often it is backed up automatically (instances/backup_schedule.py), for the Backups tab's sentence
            "backup_schedule": backup_schedule.describe(name),
            "rollback": rollback(name),
            # a newer copy of its Odoo image is on this server: "Update Odoo" moves it there (instances/odoo_updates.py)
            "newer_odoo_image": newer,
            # automatic Odoo updates: whether they apply, why, the next window, the last failed update
            "odoo_updates": odoo_updates.resource(name, newer) if resource["odoo"] else None,
            "recent_jobs": [job_reference(job) for job in reversed(jobs.JOBS.values()) if job.instance == name][
                :15
            ],  # fmt: skip
        }
    return resource
