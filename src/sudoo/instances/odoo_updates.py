"""Odoo updates: an instance moved to the newer Odoo of its version that the background check brought to this server.

Every ODOO_IMAGE_CHECK_HOURS the panel downloads a newer Odoo of each version in use (background.refresh_odoo_images);
an instance keeps the Odoo it is pinned to until it is updated (integrity.newer_odoo_image). This module decides
whether that happens by itself, and does the update the same way for a person (Update Odoo) and for the panel.

Who decides (decision)
    ODOO_AUTO_UPDATE    off          nothing is updated by itself: the instance shows the newer Odoo and Update Odoo
                        automatic    every instance is updated in the next default maintenance window
                        per_project  each project chooses ("odoo_auto_update" option: server, on, off; new projects
                                     get PROJECT_ODOO_AUTO_UPDATE). "server" (follow the server): development and
                                     staging yes, production only with ODOO_AUTO_UPDATE_PRODUCTION
    An instance outside every project follows the server like a project that does.

When (run_pass, every CHECK_SECONDS from the background)
    Only inside the default maintenance window (MAINTENANCE_DEFAULT_WINDOW on MAINTENANCE_DEFAULT_DAYS, maintenance.py),
    one instance at a time: development first, then staging, production last; after a failure no production instance
    is touched in that pass. An instance is skipped (blocker) while a job runs on it, while planned maintenance works
    on it, while its project has a move planned or running, while its branch is locked or closed by its client, when
    it is switched off, or when the update to this same Odoo was undone before (only a person tries that again).

How (update: the job of Update Odoo, by hand or automatic)
    A backup first (before-update), then the existing update path (operations.update_images: Odoo and the database
    server pinned to the copies on this server, Odoo restarted), then Odoo must answer. A paused instance is started
    for that check and paused again. When any step fails, the previous Odoo is put back (integrity.put_back_images)
    and started; STATE "odoo_update_failed" records it ({"at", "message", "rolled_back", "job", "to"}) for the
    instance's notice, and the job fails with a plain sentence. A successful update clears it.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Mapping
from typing import Any

from sudoo.config import settings
from sudoo.core import audit, jobs
from sudoo.core.jobs import Job, JobError
from sudoo.core.state import STATE

log = logging.getLogger(__name__)

MODES = ("off", "automatic", "per_project")
CHOICES = ("server", "on", "off")
OPTION = "odoo_auto_update"  # the project's option (projects.OPTIONS)
CHECK_SECONDS = 300
WHO = "odoo-updates"  # the "user" of the jobs and audit entries the panel makes by itself
TITLE = "Update Odoo"
AUTO_TITLE = "Update Odoo (automatic)"
_PASS = threading.Lock()  # one pass at a time


# ---------------------------------------------------------------- who decides


def project_choice(project: Mapping[str, Any] | None) -> str:
    """The project's own choice (server, on, off); "server" for an instance outside every project."""
    if project is None:
        return "server"
    from sudoo import projects

    value = projects.option(project, OPTION)
    return value if value in CHOICES else "server"


def decision(stage: str, project: Mapping[str, Any] | None) -> dict[str, Any]:
    """{"automatic": bool, "reason": ...} for an instance in `stage` of `project` (None: outside every project).
    reason: server_off, server_automatic, project_on, project_off, server_default (per_project, following the server).
    """
    mode = str(settings.odoo_auto_update)
    if mode == "off":
        return {"automatic": False, "reason": "server_off"}
    if mode == "automatic":
        return {"automatic": True, "reason": "server_automatic"}
    choice = project_choice(project)
    if choice == "on":
        return {"automatic": True, "reason": "project_on"}
    if choice == "off":
        return {"automatic": False, "reason": "project_off"}
    automatic = stage != "production" or bool(settings.odoo_auto_update_production)
    return {"automatic": automatic, "reason": "server_default"}


def _project_and_stage(name: str) -> tuple[Mapping[str, Any] | None, str]:
    from sudoo import projects
    from sudoo.instances import stages, store

    env = store.read_env(name)
    project_id = env.get("PROJECT") or None
    return (projects.get(project_id) if project_id else None), stages.of(env)


def decision_of(name: str) -> dict[str, Any]:
    project, stage = _project_and_stage(name)
    return decision(stage, project)


# ---------------------------------------------------------------- when


def window_open(now: float) -> float | None:
    """The start of the default maintenance window that is open at `now`, or None when none is."""
    from sudoo import maintenance

    start, length = maintenance.default_window()
    weekdays = {maintenance.DAYS.index(d) for d in str(settings.maintenance_default_days).split(",") if d}
    opened = maintenance.next_at(start, now - length, now, weekdays)
    return opened if opened is not None and now < opened + length else None


def next_window(now: float | None = None) -> float | None:
    """The start of the window the next automatic update runs in: the open one, else the next one (within 8 days)."""
    from sudoo import maintenance

    now = time.time() if now is None else now
    opened = window_open(now)
    if opened is not None:
        return opened
    start, _length = maintenance.default_window()
    weekdays = {maintenance.DAYS.index(d) for d in str(settings.maintenance_default_days).split(",") if d}
    return maintenance.next_at(start, now, now + 8 * 86400, weekdays)


# ---------------------------------------------------------------- what the instance shows


def newer_ref(name: str) -> str | None:
    """The newer Odoo on this server the instance would move to (pinned reference), or None."""
    from sudoo.instances import integrity

    current = ((integrity.record(name) or {}).get("inputs") or {}).get("ODOO_IMAGE_REF") or ""
    if "@" not in current:
        return None
    local = integrity.local_pinned(current.split("@")[0])
    return local if local and "@" in local and local != current else None


def failure(found: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if not found:
        return None
    from sudoo.web.v1.resources import PREFIX, iso

    return {
        "message": str(found.get("message") or ""),
        "failed_at": iso(found.get("at")),
        "rolled_back": bool(found.get("rolled_back")),
        "job": f"{PREFIX}/jobs/{found['job']}" if found.get("job") else None,
    }


def resource(name: str, newer: bool) -> dict[str, Any]:
    """The instance's "odoo_updates": whether the panel updates it by itself, why, when (the next window, when a
    newer Odoo is waiting) and the last failed update."""
    from sudoo.web.v1.resources import iso

    found = decision_of(name)
    failed = STATE.get(name).get("odoo_update_failed") or {}
    retried = bool(failed) and newer and failed.get("to") == newer_ref(name)
    automatic = found["automatic"] and not retried
    return {
        "automatic": automatic,
        "reason": "undone_before" if found["automatic"] and retried else found["reason"],
        "next_window": iso(next_window()) if automatic and newer else None,
        "failure": failure(failed or None),
    }


# ---------------------------------------------------------------- the update


def _refs(name: str) -> dict[str, str]:
    from sudoo.instances import integrity

    found = integrity.inputs(name)
    return {key: found[key] for key in ("ODOO_IMAGE_REF", "DB_IMAGE_REF") if found.get(key)}


def update(job: Job, name: str, automatic: bool = False) -> None:
    """Update Odoo (and the database server) to the copies on this server: a backup first, the update, Odoo must
    answer; the previous Odoo is put back when a step fails."""
    from sudoo import engines
    from sudoo.instances import backups, monitor, operations

    paused = operations._paused(name)
    before = _refs(name)
    target = newer_ref(name) or ""
    job.expect(4)
    job.step("Backing up first")
    saved = backups.create(job, name, "before-update")
    job.note(f"Backed up as {', '.join(p.name for p in saved)}")
    try:
        operations.update_images(job, name)
        job.step("Checking that Odoo answers")
        if paused:
            operations._start_odoo(job, name, strict=True)
        else:
            operations._wait_until_ready(job, name, strict=True)
    except Exception as error:  # noqa: BLE001 - every failure puts the previous Odoo back
        _put_back(job, name, before, target, paused, automatic, error)
    if paused:
        engines.of(name).stop(job, name)
        monitor.mark_stopped(name)
        job.note("The instance is paused again: it uses the new Odoo when someone opens it.")
    STATE.update(name, odoo_update_failed=None)
    after = _refs(name).get("ODOO_IMAGE_REF", "")
    audit.record(
        job.user,
        None,
        "Odoo updated automatically" if automatic else "Odoo updated",
        name,
        detail=f"{_release(before.get('ODOO_IMAGE_REF', ''))} -> {_release(after)}",
    )


def _release(reference: str) -> str:
    """A short name of an Odoo release for people: the version and the first characters of its fingerprint."""
    tag = reference.split("@")[0].rsplit(":", 1)[-1] if ":" in reference.split("@")[0] else ""
    digest = reference.split("@sha256:")[-1][:12] if "@sha256:" in reference else ""
    return f"Odoo {tag} ({digest})" if digest else f"Odoo {tag}".strip()


def _put_back(
    job: Job, name: str, before: dict[str, str], target: str, paused: bool, automatic: bool, error: Exception
) -> None:
    from sudoo import engines
    from sudoo.instances import integrity, monitor, operations

    reason = str(error) or "the update failed"
    problem = None
    try:
        job.step("Putting the previous Odoo back")
        integrity.put_back_images(job, name, before)
        operations._start_odoo(job, name, strict=True)
        if paused:
            engines.of(name).stop(job, name)
            monitor.mark_stopped(name)
    except Exception as again:  # noqa: BLE001 - said in the message below
        problem = again
    if problem is None:
        message = f"The Odoo update failed ({reason}); the previous Odoo was put back and started."
    else:
        message = (
            f"The Odoo update failed ({reason}), and putting the previous Odoo back failed too ({problem}). "
            "The backup taken before the update is kept for a restore."
        )
    STATE.update(
        name,
        odoo_update_failed={
            "at": time.time(),
            "message": message,
            "rolled_back": problem is None,
            "job": job.id,
            "to": target,
        },
    )
    audit.record(
        job.user,
        None,
        "automatic Odoo update failed" if automatic else "Odoo update failed",
        name,
        ok=False,
        detail=message,
    )
    raise JobError(message) from error


# ---------------------------------------------------------------- the automatic pass


def blocker(name: str, now: float | None = None) -> str | None:
    """Why the panel may not update `name` by itself now (None: it may)."""
    from sudoo import maintenance
    from sudoo.instances import store
    from sudoo.projects import access
    from sudoo.projects import move as project_move

    if not store.exists(name):
        return "It no longer exists."
    if jobs.unfinished(name):
        return "A job runs on it."
    if maintenance.running_on(name):
        return "Planned maintenance works on it."
    project_id = store.read_env(name).get("PROJECT") or None
    if project_id and project_move.active(project_id) is not None:
        return "Its project is being moved."
    if access.instance_lock(name) is not None:
        return "Its branch is locked or closed by its client."
    if STATE.get(name).get("switched_off"):
        return "It is switched off."
    failed = STATE.get(name).get("odoo_update_failed") or {}
    if failed and failed.get("to") and failed.get("to") == newer_ref(name):
        return "The update to this Odoo was undone before; only a person tries it again."
    return None


def due(now: float | None = None) -> list[str]:
    """The instances the panel would update by itself now (newer Odoo waiting, automatic), in the order they run."""
    from sudoo import maintenance
    from sudoo.instances import integrity, store

    if str(settings.odoo_auto_update) == "off":
        return []
    names = []
    for name in store.names():
        try:
            if integrity.newer_odoo_image(name) and decision_of(name)["automatic"]:
                names.append(name)
        except (OSError, KeyError, ValueError):
            continue
    return maintenance.order(names)


def run_pass(now: float | None = None, wait: bool = True) -> list[tuple[str, str]]:
    """Inside the default maintenance window: update each instance that is due, one at a time. Returns what happened
    to each: (name, "done" | "failed" | "skipped: <why>")."""
    from sudoo.instances import capacity, stages, store

    now = time.time() if now is None else now
    if str(settings.odoo_auto_update) == "off" or window_open(now) is None:
        return []
    if not _PASS.acquire(blocking=False):
        return []
    results: list[tuple[str, str]] = []
    try:
        failed_once = False
        for name in due(now):
            if window_open(time.time() if wait else now) is None:
                break  # the window closed: the rest waits for the next one
            stage = stages.of(store.read_env(name))
            why = blocker(name, now)
            if why is None and failed_once and stage == "production":
                why = "Not started: an instance before it failed."
            if why is not None:
                results.append((name, f"skipped: {why}"))
                continue

            def begin(name: str = name) -> Job:
                return jobs.start(name, AUTO_TITLE, "update", update, name, True, user=WHO, holds_slot=True)

            job, why = capacity.start_admitted(name, begin)
            if job is None:
                results.append((name, f"skipped: {why}"))
                continue
            if not wait:
                results.append((name, "started"))
                continue
            while job.finished is None:
                time.sleep(1)
            ok = job.status == "success"
            failed_once = failed_once or not ok
            results.append((name, "done" if ok else "failed"))
    finally:
        _PASS.release()
    for name, what in results:
        if what.startswith("skipped"):
            log.info("Automatic Odoo update of %s %s", name, what)
    return results


def run_forever() -> None:  # pragma: no cover - the loop around run_pass()
    while True:
        try:
            run_pass()
        except Exception:  # noqa: BLE001 - the next pass tries again
            log.exception("Automatic Odoo updates: the pass failed")
        time.sleep(CHECK_SECONDS)
