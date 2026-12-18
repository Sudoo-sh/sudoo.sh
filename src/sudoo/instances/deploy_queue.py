"""The deploy queue: seamless updates start when the server has room for their second copy of Odoo, in turn.

A seamless update (instances/seamless.py: the relay of a code-only update, or the rehearsal of an upgrade in
seamless_upgrade.py) runs a second copy of the instance's Odoo beside the one that serves. Before it starts, the
memory gate checks there is room for that copy:

    needed     the instance's Odoo container as the monitor measured it, else what its limits reserve for Odoo
               (resources.odoo_reserved_bytes), else CAPACITY_INSTANCE_MEMORY_MB
    free       the memory the server has available - SEAMLESS_MEMORY_HEADROOM_PERCENT of its memory - what the
               seamless updates already under way still expect to take (their expected memory less what their copy
               uses already: a copy that runs shows in the available memory)
    parallel   at most SEAMLESS_MAX_PARALLEL seamless updates at a time (jobs admitted through the gate, relays or
               upgrades under way, copies that run)

Before the first measurement nothing is refused. Updates that restart Odoo (the restart mode, the Kubernetes engine,
a paused or stopped instance) need no second copy and are never held by the gate.

The queue. A deploy the gate refuses, and a push (or any update) that arrives while its instance is busy with
another job, waits here (collection "deploy_queue", one document per instance, kind "deploy"), instead of being
dropped as before. Several pushes to the same instance while it waits become one deploy: the update takes the
branch's newest commit when it starts, and its build lists the commits it included. The order is production first,
then staging, then development, then by arrival. A deploy whose turn comes while an earlier one still waits for room
waits too ("turn"), so production is never overtaken by a smaller update; a deploy that waits only for its busy
instance, a locked branch or a deploy window does not hold the others up.

dispatch() starts what may start now: every CHECK_SECONDS while something waits, and when a job ends. Before a waiting
deploy starts, the deploy window of its branch is checked again (DEPLOY_WINDOWS_APPLY_TO: all, or production only).

When the server stays full (SEAMLESS_WHEN_FULL_<STAGE>, or the build option when_full of the branch or project):

    wait                waits until there is room (production's default: it never restarts by itself)
    wait_then_restart   waits up to SEAMLESS_QUEUE_MAX_WAIT_MINUTES, then runs the usual restart update (staging)
    restart             runs the usual restart update at once (development)

"Update now with a restart" (restart_now, instances.update; production confirms) starts the waiting deploy as the
usual restart update now, audited. Cancel takes it out of the queue.

Several servers: an agent of another server runs this same code for its own instances, so each server gates its
deploys by its own memory. A premium provider may also answer `memory_of(name)` ((total, available) bytes of the
server of `name`), the hook server_memory() asks first.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from sudoo import engines
from sudoo.config import settings
from sudoo.core import audit, events, jobs
from sudoo.core.shared import SharedLock
from sudoo.core.state import STATE
from sudoo.instances import metrics, monitor, stages, store
from sudoo.storage import Document, storage

COLLECTION = "deploy_queue"
KIND = "deploy"
WHEN_FULL = ("wait", "wait_then_restart", "restart")
APPLY_TO = ("all", "production")
REASONS = ("room", "parallel", "turn", "busy", "window", "locked")
CHECK_SECONDS = 10
PUSHES_KEPT = 50
MB = 1024 * 1024
RANK = {stages.PRODUCTION: 0, stages.STAGING: 1, stages.DEVELOPMENT: 2}
_INTERNAL = ("queued", "seamless_slot", "update_mode", "restart_reason")  # job details the queue adds itself
_LOCK = SharedLock("deploy-queue")
LOG = logging.getLogger(__name__)
STATUS = {
    "room": "Waiting for room on the server",
    "parallel": "Waiting for room on the server: another seamless update runs",
    "turn": "Waiting for room on the server: an update before it goes first",
    "busy": "Waiting for the instance's current job",
    "window": "Waiting for the deploy window",
    "locked": "Waiting: the branch is locked or the panel is not linked",
}


def later(fn: Callable[[], None]) -> None:
    """Run `fn` in the background (a job's end never waits for the queue); tests run it at once."""
    threading.Thread(target=fn, daemon=True, name="deploy-queue").start()


def iso(value: float | None) -> str | None:
    return None if value is None else time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(float(value)))


# ---------------------------------------------------------------- the memory gate


@dataclass(frozen=True, slots=True)
class Room:
    """Whether a seamless update of an instance may start its second copy now: `reason` "room" or "parallel" when
    not; `needed` the copy's expected memory; `free` what it may use (None before the first measurement)."""

    ok: bool
    reason: str | None
    needed: int
    free: int | None


def seamless_wanted(name: str) -> bool:
    """Whether the next update of `name` would run a second copy of Odoo: its engine supports seamless updates, Odoo
    runs, and its code-only updates are seamless or its upgrades are rehearsed. A cheap look, without GitHub."""
    from sudoo.instances import seamless, seamless_upgrade

    try:
        if not engines.of(name).supports_seamless or not monitor.STATUS.get(name, {}).get("running"):
            return False
        return seamless.mode(name)[0] == "seamless" or seamless_upgrade.mode(name)[0] == "rehearse_then_hold"
    except OSError:
        return False


def expected_bytes(name: str) -> int:
    """The memory the second copy of `name`'s Odoo is expected to use (see the module's description)."""
    measured = int(monitor.STATUS.get(name, {}).get("odoo_memory") or 0)
    if measured > 0:
        return measured
    from sudoo.instances import resources

    try:
        stage = resources.stage_of(name)
        reserved = resources.odoo_reserved_bytes(stage, resources.effective(name, stage))
    except OSError:
        reserved = 0
    return reserved or int(settings.capacity_instance_memory_mb) * MB


def candidate_bytes(name: str) -> int:
    """What the second copy of `name`'s Odoo uses now, as the monitor measured it (0 when none runs)."""
    return int(monitor.STATUS.get(name, {}).get("candidate_memory") or 0)


def in_flight() -> set[str]:
    """Instances with a seamless update under way: a job admitted through the gate that is queued or running, a
    relay or upgrade recorded in the instance's state (also one a panel stop cut off), or a second copy that runs."""
    found = {job.instance for job in jobs.live() if job.details.get("seamless_slot")}
    found |= {name for name in store.names() if STATE.get(name).get("deploy")}
    found |= {name for name, status in list(monitor.STATUS.items()) if status.get("candidate_memory")}
    return found


def server_memory(name: str) -> tuple[int, int] | None:
    """(total, available) memory in bytes of the server `name` runs on; None before the first measurement. A premium
    provider of several servers may answer for the instances of its servers (memory_of)."""
    from sudoo.premium import servers

    provider = servers.provider()
    ask = getattr(provider, "memory_of", None) if provider is not None else None
    if callable(ask):
        found = ask(name)
        if found:
            return int(found[0]), int(found[1])
    total = int(metrics.SERVER.get("memory_total_bytes") or 0)
    if not total:
        return None
    return total, max(0, total - int(metrics.SERVER.get("memory_used_bytes") or 0))


def room(name: str) -> Room:
    """Whether the seamless update of `name` may start its second copy now (the gate)."""
    needed = expected_bytes(name)
    flying = in_flight() - {name}
    free: int | None = None
    memory = server_memory(name)
    if memory is not None:
        total, available = memory
        expected = sum(max(0, expected_bytes(other) - candidate_bytes(other)) for other in flying)
        free = max(0, int(available - total * float(settings.seamless_memory_headroom_percent) / 100 - expected))
    if len(flying) >= int(settings.seamless_max_parallel):
        return Room(False, "parallel", needed, free)
    if free is not None and needed > free:
        return Room(False, "room", needed, free)
    return Room(True, None, needed, free)


def when_full(name: str) -> tuple[str, str]:
    """(wait, wait_then_restart or restart; where it comes from: "branch", "project" or "server") for `name`."""
    from sudoo.instances import seamless

    env = store.read_env(name)
    chosen = seamless._build_option(env, "when_full", WHEN_FULL)
    if chosen is not None:
        return chosen
    value = str(getattr(settings, f"seamless_when_full_{stages.of(env)}", "wait"))
    return (value if value in WHEN_FULL else "wait"), "server"


def windows_apply(name: str) -> bool:
    """Whether a waiting deploy of `name` waits for its branch's deploy window again (DEPLOY_WINDOWS_APPLY_TO)."""
    if settings.deploy_windows_apply_to == "all":
        return True
    return stages.of(store.read_env(name)) == stages.PRODUCTION


def _mb(value: int | None) -> str:
    return "unknown" if value is None else f"{max(0, value) // MB} MB"


def full_words(found: Room) -> str:
    """Why there is no room, in plain words."""
    if found.reason == "parallel":
        return (
            f"another seamless update runs on this server and at most {int(settings.seamless_max_parallel)} may run "
            "at a time (SEAMLESS_MAX_PARALLEL)"
        )
    return f"the server has no room for a second copy of Odoo (needs about {_mb(found.needed)}, {_mb(found.free)} free)"


def _waits_ahead(name: str) -> bool:
    """Whether a deploy of another instance that comes first (a higher stage, or the same stage and earlier) waits
    for room: a new update does not overtake it."""
    try:
        mine = RANK.get(stages.of(store.read_env(name)), 3)
    except OSError:
        return False
    for item in items():
        if item.get("instance") == name:
            continue
        if item.get("reason") in ("room", "parallel", "turn") and _rank(item)[0] <= mine:
            return True
    return False


@dataclass(frozen=True, slots=True)
class Decision:
    """What an update does now: "go" (with `extra` job details), or "wait" in the queue (`room` says why)."""

    action: str
    extra: dict[str, Any] = field(default_factory=dict)
    room: Room | None = None
    reason: str | None = None


def decide(name: str, details: Mapping[str, Any]) -> Decision:
    """The gate for an update of `name` with job details `details` (the caller holds quotas.LOCK until the job is
    registered, so two updates cannot both take the last room)."""
    if details.get("update_mode") == "restart" or not seamless_wanted(name):
        return Decision("go")
    queued = details.get("queued") or {}
    found = room(name)
    behind = queued.get("behind") if queued else _waits_ahead(name)
    if found.ok and not behind:
        return Decision("go", {"seamless_slot": True}, found)
    if found.ok:  # room for it, but an earlier deploy waits for room: it keeps its turn
        found = Room(False, "turn", found.needed, found.free)
    choice, source = when_full(name)
    words = full_words(found) if found.reason != "turn" else "an earlier update waits for room on the server"
    if choice == "restart":
        return Decision("go", {"update_mode": "restart", "restart_reason": f"{words}, and this instance restarts "
                                                                         f"when the server is full ({source})."},
                        found)  # fmt: skip
    since = queued.get("since")
    limit = float(settings.seamless_queue_max_wait_minutes) * 60
    if choice == "wait_then_restart" and since is not None and time.time() - float(since) >= limit:
        minutes = int(round((time.time() - float(since)) / 60))
        return Decision("go", {"update_mode": "restart", "restart_reason": f"it waited {minutes} min for room on the "
                                                                         f"server ({words}), the longest it waits."},
                        found)  # fmt: skip
    return Decision("wait", {}, found, found.reason)


# ---------------------------------------------------------------- the queue


def _rank(item: Mapping[str, Any]) -> tuple[int, int]:
    name = str(item.get("instance"))
    try:
        stage = stages.of(store.read_env(name))
    except OSError:
        stage = str(item.get("stage") or stages.DEVELOPMENT)
    return RANK.get(stage, 3), int(item.get("seq") or 0)


def items() -> list[Document]:
    """The waiting deploys in their order: production first, then staging, then development, then by arrival."""
    return sorted(storage().all(COLLECTION).values(), key=_rank)


def item_of(name: str) -> Document | None:
    return storage().get(COLLECTION, name)


def position(name: str) -> int | None:
    """1 for the first in line."""
    for number, item in enumerate(items(), start=1):
        if item.get("instance") == name:
            return number
    return None


def _clean(details: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in details.items() if key not in _INTERNAL}


def enqueue(
    name: str,
    reason: str,
    details: Mapping[str, Any],
    why: str,
    found: Room | None = None,
    user: str = "system",
    action: str | None = None,
    push: bool = True,
) -> Document:
    """Keep the deploy of `name` in the queue, or add this request to the one that waits (several pushes become one
    deploy). `why`: one of REASONS; `push`: a new request (a push or someone's update) rather than a new look at one
    that waits."""
    now = time.time()
    first: list[bool] = []
    with _LOCK:
        seq = max((int(doc.get("seq") or 0) for doc in storage().all(COLLECTION).values()), default=0) + 1

        def change(doc: Document | None) -> Document:
            if doc is None:
                first.append(True)
                try:
                    stage = stages.of(store.read_env(name))
                except OSError:
                    stage = stages.DEVELOPMENT
                doc = {"id": uuid.uuid4().hex[:12], "kind": KIND, "instance": name, "stage": stage, "seq": seq,
                       "since": now, "pushes": [], "details": {}, "user": user, "action": action,
                       "restart_now": None}  # fmt: skip
            doc = dict(doc)
            if push:
                doc["pushes"] = [*doc.get("pushes", []), {"at": now, "reason": reason[:200], "user": user}][
                    -PUSHES_KEPT:
                ]
                doc["details"] = {**(doc.get("details") or {}), **_clean(details)}
                if user != "system":  # someone asked: they are who it runs for
                    doc["user"], doc["action"] = user, action or doc.get("action")
            doc.update(reason=why, updated=now)
            if found is not None:
                doc.update(needed=found.needed, free=found.free)
            elif why in ("busy", "window", "locked"):
                doc.update(needed=None, free=None)
            return doc

        stored = storage().change(COLLECTION, name, change)
    if first:
        audit.record(user, None, f"update waiting in the deploy queue ({why})", name, detail=reason[:200])
    events.publish("deploy", name, {"instance": name})
    return dict(stored or item_of(name) or {})


def _note(name: str, why: str, found: Room | None = None) -> None:
    """What a waiting deploy waits for now, written only when it changed and while it still waits."""

    def change(doc: Document | None) -> Document | None:
        if doc is None:
            return None
        values: dict[str, Any] = {"reason": why}
        if found is not None:
            values |= {"needed": found.needed, "free": found.free}
        if all(doc.get(key) == value for key, value in values.items()):
            return doc
        return {**doc, **values, "updated": time.time()}

    with _LOCK:
        storage().change(COLLECTION, name, change)


def take(name: str) -> Document | None:
    """Take the deploy of `name` out of the queue as its job starts (only one caller gets it)."""
    with _LOCK:
        found = storage().get(COLLECTION, name)
        if found is not None:
            storage().delete(COLLECTION, name)
    if found is not None:
        events.publish("deploy", name, {"instance": name})
    return found


def cancel(name: str, user: str) -> bool:
    """Take the waiting deploy of `name` out of the queue; False when nothing waits."""
    found = take(name)
    if found is None:
        return False
    audit.record(user, None, "deploy queue: update cancelled", name, detail=f"{len(found.get('pushes') or [])} push(es)")
    return True


def resource(item: Mapping[str, Any]) -> dict[str, Any]:
    """A waiting deploy as the API shows it."""
    name = str(item.get("instance") or "")
    number = position(name)
    try:
        choice, source = when_full(name)
        stage = stages.of(store.read_env(name))
    except OSError:
        choice, source, stage = "wait", "server", str(item.get("stage") or "")
    since = float(item.get("since") or time.time())
    restart_at = (
        since + float(settings.seamless_queue_max_wait_minutes) * 60 if choice == "wait_then_restart" else None
    )
    why = str(item.get("reason") or "room")
    return {
        "id": item.get("id"),
        "kind": KIND,
        "instance": name,
        "stage": stage,
        "user": item.get("user") or "system",
        "position": number,
        "created_at": round(since),
        "since": iso(since),
        "updated_at": iso(item.get("updated")),
        "reason": why,
        "needed_bytes": item.get("needed"),
        "free_bytes": item.get("free"),
        "pushes": len(item.get("pushes") or []),
        "when_full": choice,
        "when_full_source": source,
        "restart_at": iso(restart_at),
        "restart_now": bool(item.get("restart_now")),
        "status": f"{STATUS.get(why, STATUS['room'])} (position {number})",
    }


def queue_status(name: str) -> dict[str, Any] | None:
    """The waiting deploy of `name` for GET /instances/<name>/deploy, or None."""
    found = item_of(name)
    return resource(found) if found else None


# ---------------------------------------------------------------- starting what may start


def _blocked(name: str) -> bool:
    from sudoo import link_deadline
    from sudoo.projects import access

    return access.instance_lock(name) is not None or link_deadline.restricted()


def _start(item: Mapping[str, Any], behind: bool) -> jobs.Job | None:
    from sudoo import triggers

    name = str(item["instance"])
    pushes = list(item.get("pushes") or [])
    details = dict(item.get("details") or {})
    details["queued"] = {"id": item.get("id"), "since": item.get("since"), "pushes": len(pushes), "behind": behind,
                         "waited_seconds": round(time.time() - float(item.get("since") or time.time()))}  # fmt: skip
    action = item.get("action")
    if item.get("restart_now"):
        by = str((item.get("restart_now") or {}).get("by") or "")
        details |= {"update_mode": "restart", "restart_reason": f"{by} chose Update now with a restart."}
        action = "Update now with a restart"
    reason = pushes[-1]["reason"] if len(pushes) == 1 else f"{len(pushes)} pushes waited"
    user = str((item.get("restart_now") or {}).get("by") or item.get("user") or "system")
    job, _ = triggers.start_update(name, reason, details, user=user, action=action, from_queue=True)
    return job


def dispatch() -> list[str]:
    """Start the waiting deploys that may start now, in their order; the instances started."""
    from sudoo.core import slots
    from sudoo.limits import quotas
    from sudoo.projects import deploy_windows

    started: list[str] = []
    waiting_for_room = False
    try:
        with quotas.LOCK:
            for item in items():
                name = str(item["instance"])
                forced = bool(item.get("restart_now"))
                if not store.exists(name):
                    take(name)
                    continue
                if not forced and item.get("user") == "system" and store.read_env(name).get("AUTO_UPDATE") != "true":
                    take(name)  # automatic updates were switched off since: a push is not applied by itself
                    continue
                if _blocked(name):
                    _note(name, "locked")
                    continue
                # "Apply now", a forced or a scheduled update was decided with the windows in mind already
                chosen = ((item.get("details") or {}).get("deploy") or {}).get("kind")
                if (
                    not forced
                    and chosen not in ("now", "forced", "scheduled")
                    and windows_apply(name)
                    and deploy_windows.closed_now(name) is not None
                ):
                    _note(name, "window")
                    continue
                if jobs.unfinished(name):
                    _note(name, "busy")
                    continue
                job = _start(item, behind=waiting_for_room and not forced)
                if job is not None:
                    started.append(name)
                    continue
                now = item_of(name)
                if now is not None and now.get("reason") in ("room", "parallel", "turn"):
                    waiting_for_room = True
    except (slots.Unavailable, slots.Busy) as exc:  # the admission lock or the running record: next round
        LOG.warning("deploy queue: nothing started this round (%s)", exc)
    return started


def restart_now(name: str, user: str) -> tuple[jobs.Job | None, str | None]:
    """Update now with a restart: the waiting deploy of `name` runs as the usual restart update (no second copy),
    now or, when the instance is busy, as soon as its job ends. (the job or None, why it did not start now)."""
    found = item_of(name)
    if found is None:
        return None, "nothing waits"

    def change(doc: Document | None) -> Document | None:
        return None if doc is None else {**doc, "restart_now": {"by": user, "at": time.time()}}

    with _LOCK:
        storage().change(COLLECTION, name, change)
    audit.record(user, None, "update now with a restart", name,
                 detail=f"waited {round((time.time() - float(found.get('since') or time.time())) / 60)} min")  # fmt: skip
    from sudoo.limits import quotas

    with quotas.LOCK:
        if jobs.unfinished(name):
            return None, "busy"
        current = item_of(name)
        job = _start(current, behind=False) if current is not None else None
    return job, (None if job is not None else "not started")


def job_ended(job: jobs.Job) -> None:
    """jobs.on_end: a job ended, so its instance is free and its slot too: start what waits."""
    if jobs.is_panel_job(job.instance) or not storage().all(COLLECTION):
        return
    later(dispatch)


def listen() -> None:
    """Started with the panel (background.py)."""
    jobs.on_end(job_ended)


def run_forever() -> None:  # pragma: no cover - the loop around dispatch()
    """Every CHECK_SECONDS, when something waits: dispatch()."""
    while True:
        time.sleep(CHECK_SECONDS)
        try:
            if storage().all(COLLECTION):
                dispatch()
        except Exception:  # noqa: BLE001 - one bad round never stops the next
            LOG.exception("deploy queue: dispatch failed")
