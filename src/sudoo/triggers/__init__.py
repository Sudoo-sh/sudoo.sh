"""What tells the panel to update an instance: the update-trigger plugins named by UPDATE_TRIGGERS.

UPDATE_TRIGGERS is a comma-separated list, so several triggers can work together. Built-in: polling (polling.py)
and github-webhook (github_webhook.py). Writing one: docs/PLUGINS.md.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from functools import cache
from typing import Any

from flask import Blueprint

from sudoo import plugin_guard, plugins
from sudoo.config import settings
from sudoo.core import jobs, resilience
from sudoo.core.coalesce import Coalesced
from sudoo.instances import operations, store
from sudoo.triggers.base import RequestUpdate, UpdateTrigger

__all__ = ["RequestUpdate", "UpdateTrigger", "blueprints", "enabled", "note_pusher", "pusher_of", "request_update",
           "start_all", "start_update"]  # fmt: skip


_PUSHERS: dict[str, tuple[float, dict[str, str]]] = {}  # instance -> (when, who pushed) for its next update
_PUSHERS_LOCK = threading.Lock()
_PUSHER_SECONDS = 600
_CHECKING: set[str] = set()  # instances whose repository is being checked for a push now (_check_and_update)
_CHECKING_LOCK = threading.Lock()


def later(fn: Callable[[], object]) -> None:
    """Run `fn` in the background; tests run it at once."""
    threading.Thread(target=fn, daemon=True, name="push").start()


_RECORDING = Coalesced(lambda fn: later(fn))  # commits of branches that build nothing on new commits


def pusher_of(payload: dict[str, Any]) -> dict[str, str]:
    """Who pushed, from a GitHub push payload: {"name", "email"} of the pusher, else of the head commit's committer
    or author (an address may be empty or GitHub's noreply one; projects/push_failed.py decides)."""
    pusher = payload.get("pusher") or {}
    head = payload.get("head_commit") or {}
    for person in (pusher, head.get("committer") or {}, head.get("author") or {}):
        email = str(person.get("email") or "").strip()
        if email:
            return {"name": str(person.get("name") or person.get("username") or "")[:100], "email": email[:254]}
    return {"name": str(pusher.get("name") or "")[:100], "email": ""}


def note_pusher(name: str, pusher: dict[str, str]) -> None:
    """Remember who pushed the code instance `name` is about to be updated to (the next update job carries it)."""
    with _PUSHERS_LOCK:
        _PUSHERS[name] = (time.time(), dict(pusher))


def _take_pusher(name: str) -> dict[str, str] | None:
    with _PUSHERS_LOCK:
        found = _PUSHERS.pop(name, None)
    return found[1] if found and time.time() - found[0] < _PUSHER_SECONDS else None


@cache
def enabled() -> list[UpdateTrigger]:
    """The configured update triggers, each created once. One that cannot be loaded is left out (and shown to the
    administrators, plugin_guard.py); the others work."""
    names = [name.strip() for name in settings.update_triggers.split(",") if name.strip()]
    loaded = [plugin_guard.load_safely(plugins.UPDATE_TRIGGER_GROUP, name, settings) for name in names]
    return [trigger for trigger in loaded if trigger is not None]


plugin_guard.on_reset(plugins.UPDATE_TRIGGER_GROUP, enabled.cache_clear)


def _tell_centre(name: str, reason: str) -> None:
    """A push received, for the bell of the people who see the branch; never in the way of the update."""
    with _PUSHERS_LOCK:
        found = _PUSHERS.get(name)
    try:
        from sudoo.notifications import centre

        centre.push_received(name, reason, found[1] if found else None)
    except Exception as exc:  # noqa: BLE001 - a notification is never worth failing the update
        print(f"notification centre push {name}: {exc!r}", flush=True)


def request_update(name: str, reason: str) -> None:
    """Update instance `name` to its branch's newest code, if it takes automatic updates. The push waits
    PUSH_SETTLE_SECONDS for more pushes first (kept in the deploy queue's document of the instance), so pushes that
    arrive together become one update; 0: it starts at once. Whatever the number of pushes, the caller only writes that
    document, and each instance has at most one background thread (core/coalesce.py). While the instance is busy with another job, or
    while the server has no room for a seamless update's second copy, the push waits in the deploy queue
    (instances/deploy_queue.py) and is applied when it can be: it is never dropped. A staging
    instance of a project that rebuilds staging on push is rebuilt from production instead (projects/automation.py).
    An instance whose code is a set of apps goes the same way (instances/app_updates.py says which may).
    An instance of a locked branch is never updated automatically (projects/access.py), nor any instance once the days
    to link the panel to a Sudoo.sh account have passed while it is unlinked (link_deadline.py): the skip is
    audit-logged. An instance of another server follows the same rules (what its agent reported says which), and its
    agent is asked for the update instead of a job here. Every call tells the notification centre that new code arrived (notifications/centre.py).
    """
    from sudoo.instances import deploy_queue  # late: it imports the jobs' side of this package

    if reason == deploy_queue.FOUND and deploy_queue.item_of(name) is not None:
        return  # the regular check found what already waits: the waiting update takes the newest code anyway
    _tell_centre(name, reason)
    from sudoo.premium import servers

    here = store.exists(name)
    if servers.env(name).get("AUTO_UPDATE") != "true":
        return
    from sudoo.instances import app_updates

    if app_updates.refused(name):
        return
    from sudoo.projects import access, automation  # late: projects/ imports the instances package, as this does

    if access.instance_lock(name) is not None:
        from sudoo.core import audit

        audit.record("system", None, "automatic update skipped (branch locked)", name, detail=reason[:200])
        return
    from sudoo import link_deadline

    if link_deadline.restricted():  # the days to link the panel have passed (link_deadline.py)
        from sudoo.core import audit

        audit.record("system", None, "automatic update skipped (panel not linked)", name, detail=reason[:200])
        return

    if automation.builds_nothing(name):  # on new commits: the commit is recorded (GitHub is asked which one)
        _RECORDING.ask(name, lambda: automation.skips_update(name))
        return
    from sudoo.projects import deploy_windows

    pusher = _take_pusher(name)
    if deploy_windows.hold(name, reason, pusher):  # outside its deploy window: applied when the window opens
        return
    if not here:  # an instance of another server: its agent gets the new code
        servers.request_update(name, reason)
        return
    details: dict[str, Any] = {"build": "push"}
    if pusher:  # who to tell if it fails (projects/push_failed.py); polling: the commit's author, read then
        details["pusher"] = pusher
    if deploy_queue.settle_seconds(name):  # the queue's dispatcher starts it when no more pushes come
        deploy_queue.enqueue(name, reason, details, "busy" if jobs.unfinished(name) else "settling")
        return
    if settings.build_preflight:  # the repository is checked first, off the caller's thread (a webhook answers now)
        with _CHECKING_LOCK:
            checking = name in _CHECKING
            _CHECKING.add(name)
        if checking:  # one thread per instance: this push joins the one that is being checked
            deploy_queue.enqueue(name, reason, details, "busy")
            return
        threading.Thread(target=_check_and_update, args=(name, reason, details), daemon=True).start()
        return
    _push_update(name, reason, details)


def _check_and_update(name: str, reason: str, details: dict[str, Any]) -> None:
    try:
        _after_preflight(name, reason, details)
    finally:
        with _CHECKING_LOCK:
            _CHECKING.discard(name)


def _push_update(name: str, reason: str, details: dict[str, Any]) -> None:
    from sudoo.projects import deploy_windows

    job, _ = start_update(name, reason, details)
    if job is not None:
        deploy_windows.forget(name)  # applied now: nothing waits for a window any more


def start_update(
    name: str,
    reason: str,
    details: dict[str, Any],
    user: str = "system",
    action: str | None = None,
    queue: bool = True,
    from_queue: bool = False,
) -> tuple[jobs.Job | None, str | None]:
    """Start the update a push asks for (a staging rebuild or a new build where the branch says so,
    projects/automation.py; otherwise operations.update_code), under the running limits and, for a seamless update,
    the memory gate (instances/deploy_queue.py). Returns (the job, None), or (None, why it was refused: None when it
    waits in the deploy queue, or when another job of the instance is unfinished and `queue` is off). Also used by
    the deploy windows (projects/deploy_windows.py) to apply a waiting update, with `user` (who applies it) and
    `action` (the job's whole title), and by the deploy queue (`from_queue`: its document goes when the job starts,
    and the job checks the repository first, _checked_first).

    While another job of the instance is queued or running, the update waits in the deploy queue (`queue`; the
    deploy windows keep their own waiting document instead): before, such a push was dropped."""
    from sudoo.instances import app_updates, deploy_queue
    from sudoo.projects import automation

    title = f"Automatic update: {app_updates.PUSHED if app_updates.has_apps(name) else reason}"

    def waiting(why: str, found: deploy_queue.Room | None = None) -> None:
        deploy_queue.enqueue(name, reason, details, why, found, user=user, action=action, push=not from_queue)

    special = automation.update_for(name)
    if special is not None:
        special_title, kind, fn, args = special

        def begin() -> jobs.Job | None:
            if jobs.unfinished(name):  # checked again where the start happens (quotas.LOCK): see below
                if queue:
                    waiting("busy")
                return None
            run, run_args = _checked_first(from_queue, name, fn, args)
            with deploy_queue.taken(name, details) as merged:
                return jobs.start(name, action or f"{special_title}: {reason}", kind, run, *run_args, user=user,
                                  details=merged, holds_slot=True)  # fmt: skip

    else:

        def begin() -> jobs.Job | None:
            # a job registered a moment ago by another report of the same commit (a webhook and polling, a second
            # delivery) is not busy() yet: it is queued, not running; under quotas.LOCK the second start sees it
            if jobs.unfinished(name):
                if queue:
                    waiting("busy")
                return None
            decision = deploy_queue.decide(name, details)  # the memory gate, under quotas.LOCK with the start
            if decision.action == "wait":
                waiting(str(decision.reason), decision.room)
                return None
            run, run_args = _checked_first(from_queue, name, operations.update_code, (name,))
            with deploy_queue.taken(name, details) as merged:
                return jobs.start(
                    name, action or title, "update", run, *run_args,
                    user=user, details={**merged, **decision.extra}, holds_slot=True,
                )  # fmt: skip

    # one that waits because of a running limit is tried again and again: said once
    said = from_queue and (deploy_queue.item_of(name) or {}).get("reason") == "limit"
    return _admit(name, begin, audited=not said)


def _checked_first(from_queue: bool, name: str, fn: Any, args: tuple[Any, ...]) -> tuple[Any, tuple[Any, ...]]:
    """(the job's function, its arguments): for an update that waited in the deploy queue, with BUILD_PREFLIGHT on,
    the repository check a fresh push goes through (_after_preflight) runs first, inside the job (_check_then)."""
    if from_queue and settings.build_preflight:
        return _check_then, (name, fn, *args)
    return fn, args


def _check_then(job: jobs.Job, name: str, fn: Any, *args: Any) -> None:
    """The job of an update that waited in the deploy queue: check the repository again now, against the branch's
    newest head, which is the one the update takes (the push it waited with may be long past, and several pushes may
    have become this one update). A problem fails the job with its reason ("Why it failed", the step's lines kept
    like any failure's); otherwise the update runs. The check runs in the job, not where the queue starts it, so
    GitHub is never asked while the admission lock (quotas.LOCK) is held."""
    from sudoo.core import audit
    from sudoo.repos import preflight

    job.safe_point()  # a newer push may stop it here, and again once the check is done
    problems = preflight.project_check(name)
    job.safe_point()
    if problems:
        audit.record("system", None, "automatic update stopped (repository check)", name, ok=False,
                     detail=problems[0]["message"][:200])  # fmt: skip
        preflight.fail_fast(job, name, problems[0])
    fn(job, *args)


def _admit(name: str, begin: Any, audited: bool = True) -> tuple[jobs.Job | None, str | None]:
    from sudoo.core import audit
    from sudoo.instances import capacity

    job, why = capacity.start_admitted(name, begin)
    if (
        job is None and why is not None and audited
    ):  # a running limit (or the slot record) refuses it: said so; the next push or poll tries again
        audit.record("system", None, "automatic update skipped (running limit)", name, ok=False, detail=str(why)[:200])
    return job, (str(why) if why is not None else None)


def _after_preflight(name: str, reason: str, details: dict[str, Any]) -> None:
    """BUILD_PREFLIGHT, for an update a push asks for: check the repository (repos/preflight.py); a problem becomes a
    build that failed with its reason at once, without a running slot; otherwise the update starts as usual."""
    from sudoo.core import audit
    from sudoo.limits import quotas
    from sudoo.repos import preflight

    problems = preflight.project_check(name)
    if not problems:
        _push_update(name, reason, details)
        return
    with quotas.LOCK:
        if jobs.unfinished(name):  # the update waits for the instance's job and checks the repository again then
            from sudoo.instances import deploy_queue

            deploy_queue.enqueue(name, reason, details, "busy")
            return
        jobs.start(name, f"Automatic update: {reason}", "update", preflight.fail_fast, name, problems[0],
                   details=details)  # fmt: skip
    audit.record("system", None, "automatic update stopped (repository check)", name, ok=False,
                 detail=problems[0]["message"][:200])  # fmt: skip


def _name(trigger: UpdateTrigger) -> str:
    return str(getattr(trigger, "name", "") or type(trigger).__name__)


def start_all() -> None:
    """Start each trigger; one that fails to start is shown to the administrators and never stops the others."""
    for trigger in enabled():
        resilience.attempt(f"update trigger {_name(trigger)}", trigger.start, request_update)


def blueprints() -> list[Blueprint]:
    """The HTTP endpoints of the enabled triggers (webhooks); a trigger whose endpoint cannot be made has none."""
    found = []
    for trigger in enabled():
        blueprint = resilience.attempt(f"webhook of update trigger {_name(trigger)}", trigger.blueprint)
        if blueprint is not None:
            found.append(blueprint)
    return found
