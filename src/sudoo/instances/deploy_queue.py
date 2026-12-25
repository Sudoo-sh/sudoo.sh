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

Pushes together. A push waits PUSH_SETTLE_SECONDS for more pushes before its update starts ("settling"; the stages of
PUSH_SETTLE_STAGES). Each further push restarts the wait, up to PUSH_SETTLE_MAX_SECONDS after the first one, so a
constant stream of pushes is still built. The wait is kept in the instance's document ("settle_until"), so it outlives
a restart of the panel. A person's update never waits, and takes what waits with it. However many pushes arrive, an
instance has one document, the pushes are only counted, and nothing else is read or started for one: the
dispatcher's single thread starts what is due.

A newer push also replaces the update of an older one that already runs (PUSH_SUPERSEDE_RUNNING, by stage), but only
while that update has changed nothing yet: the job stops by itself at its next safe point (jobs.Job.safe_point) and
its pushes join the waiting document (carry). Past its last safe point it runs to its end and one update follows. An
update whose first push is older than PUSH_SETTLE_MAX_SECONDS is never replaced.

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

An application whose code is built into an image on this server (Framework.built_image) runs no second copy. Its
update waits here while the server has too little memory or disk for the build ("memory", "disk"), at most the time its
framework says.

Several servers: an agent of another server runs this same code for its own instances, so each server gates its
deploys by its own memory. A premium provider may also answer `memory_of(name)` ((total, available) bytes of the
server of `name`), the hook server_memory() asks first.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from sudoo import engines, frameworks
from sudoo.config import settings
from sudoo.core import audit, events, jobs
from sudoo.core.coalesce import Coalesced
from sudoo.core.shared import SharedLock
from sudoo.core.state import STATE
from sudoo.frameworks.base import ServerProblem
from sudoo.instances import app_updates, metrics, monitor, stages, store
from sudoo.storage import Document, storage

COLLECTION = "deploy_queue"
KIND = "deploy"
WHEN_FULL = ("wait", "wait_then_restart", "restart")
APPLY_TO = ("all", "production")
REASONS = ("room", "parallel", "turn", "busy", "window", "locked", "settling", "limit", "memory", "disk")
BUILD_REASONS = ("memory", "disk")  # what building new code on this server lacks (Framework.update_problem)
CHECK_SECONDS = 10
PUSHES_KEPT = 50
FOUND = "new code on GitHub"  # why the regular check (triggers/polling.py) asks: it looked, nobody pushed
MB = 1024 * 1024
RANK = {stages.PRODUCTION: 0, stages.STAGING: 1, stages.DEVELOPMENT: 2}
_INTERNAL = (
    "queued",
    "seamless_slot",
    "update_mode",
    "restart_reason",
    "superseded",
)  # job details the queue adds itself
_LOCK = SharedLock("deploy-queue")
LOG = logging.getLogger(__name__)
STATUS = {
    "room": "Waiting for room on the server",
    "parallel": "Waiting for room on the server: another seamless update runs",
    "turn": "Waiting for room on the server: an update before it goes first",
    "busy": "Waiting for the instance's current job",
    "window": "Waiting for the deploy window",
    "locked": "Waiting: the branch is locked or the panel is not linked",
    "settling": "Waiting for more pushes",
    "limit": "Waiting: no more instances may run on the server now",
    "memory": "Waiting for free memory to build the new code",
    "disk": "Waiting for free disk to build the new code",
}
_WAKE = threading.Event()  # something new waits: the dispatcher looks again at when it is due
_seq_lock = threading.Lock()
_last_seq = 0


def now() -> float:
    """The time (tests set it)."""
    return time.time()


def _next_seq() -> int:
    """The arrival number of a new document: the time in nanoseconds, always higher than the last one of this process.
    Nothing is read for it, however many documents wait."""
    global _last_seq
    with _seq_lock:
        _last_seq = max(_last_seq + 1, time.time_ns())
        return _last_seq


def later(fn: Callable[[], object]) -> None:
    """Run `fn` in the background (a job's end never waits for the queue); tests run it at once."""
    threading.Thread(target=fn, daemon=True, name="deploy-queue").start()


_DISPATCHER = Coalesced(lambda fn: later(fn))  # many jobs that end together: one round, then one more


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


def _decide_build(problem: ServerProblem | None, details: Mapping[str, Any]) -> Decision:
    """The gate for an update whose code is built into an image on this server: no second copy runs, but the build
    needs memory and disk. After the longest wait it starts all the same: its job checks again and fails with the
    reason, which people then see as a failed update."""
    since = (details.get("queued") or {}).get("short_since")
    if problem is None or now() - float(since if since is not None else now()) >= problem.wait:
        return Decision("go")
    return Decision("wait", {}, Room(False, problem.code, problem.needed, problem.free), problem.code)


def decide(name: str, details: Mapping[str, Any]) -> Decision:
    """The gate for an update of `name` with job details `details` (the caller holds quotas.LOCK until the job is
    registered, so two updates cannot both take the last room)."""
    framework = frameworks.of(name)
    if framework.built_image:
        return _decide_build(framework.update_problem(), details)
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
    if choice == "wait_then_restart" and since is not None and now() - float(since) >= limit:
        minutes = int(round((now() - float(since)) / 60))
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


def pushes_of(item: Mapping[str, Any]) -> int:
    """How many pushes (or requests) a waiting deploy covers; only the newest PUSHES_KEPT are listed in it."""
    return max(int(item.get("count") or 0), len(item.get("pushes") or []))


def _stages(text: str) -> list[str]:
    return [part for part in text.split(",") if part]


def _stage(name: str) -> str:
    try:
        return stages.of(store.read_env(name))
    except OSError:
        return stages.DEVELOPMENT


def settle_seconds(name: str) -> int:
    """How long a push to `name` waits for more pushes (PUSH_SETTLE_SECONDS, for the stages of PUSH_SETTLE_STAGES)."""
    seconds = min(int(settings.push_settle_seconds), int(settings.push_settle_max_seconds))
    return seconds if seconds > 0 and _stage(name) in _stages(settings.push_settle_stages) else 0


def _settled(item: Mapping[str, Any]) -> bool:
    """Whether a waiting deploy has waited long enough for more pushes."""
    return float(item.get("settle_until") or 0) <= now()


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
    at = now()
    first: list[bool] = []
    # an update a deploy window applies has waited for its window already
    settle = settle_seconds(name) if push and user == "system" and not details.get("deploy") else 0
    with _LOCK:

        def change(doc: Document | None) -> Document:
            if doc is None:
                first.append(True)
                doc = {"id": uuid.uuid4().hex[:12], "kind": KIND, "instance": name, "stage": _stage(name),
                       "seq": _next_seq(), "since": at, "pushes": [], "count": 0, "first_push": at,
                       "settle_until": None, "details": {}, "user": user, "action": action,
                       "restart_now": None}  # fmt: skip
            doc = dict(doc)
            if push and (reason != FOUND or not doc["pushes"]):  # a check never adds to what waits, nor makes it longer
                doc["count"] = pushes_of(doc) + 1
                doc["pushes"] = [*doc.get("pushes", []), {"at": at, "reason": reason[:200], "user": user}][
                    -PUSHES_KEPT:
                ]
                if user != "system":  # a person's update never waits for more pushes
                    doc["settle_until"] = None
                elif settle and doc.get("user") == "system":
                    longest = float(doc.get("first_push") or doc["since"]) + int(settings.push_settle_max_seconds)
                    doc["settle_until"] = min(at + settle, longest)
                doc["details"] = {**(doc.get("details") or {}), **_clean(details)}
                if user != "system":  # someone asked: they are who it runs for
                    doc["user"], doc["action"] = user, action or doc.get("action")
            doc.update(reason=why, updated=at)
            _count_short(doc, why, at)
            if found is not None:
                doc.update(needed=found.needed, free=found.free)
            elif why in ("busy", "window", "locked", "settling"):
                doc.update(needed=None, free=None)
            return doc

        stored = storage().change(COLLECTION, name, change)
    if first:
        audit.record(user, None, f"update waiting in the deploy queue ({why})", name, detail=reason[:200])
        _WAKE.set()
    events.publish("deploy", name, {"instance": name})
    if push and user == "system":
        _supersede(name)
    return dict(stored or item_of(name) or {})


def _count_short(doc: Document, why: str, at: float) -> None:
    """Since when a waiting build lacks memory or disk: only that time counts for its longest wait, not what it waited
    for a window, a lock or its busy instance. Other updates have no such note."""
    if why in BUILD_REASONS:
        doc["short_since"] = doc.get("short_since") or at
    else:
        doc.pop("short_since", None)


def _supersede(name: str) -> bool:
    """A newer push waits for `name`: ask the update of an older push that is queued or runs to stop at its next safe
    point (PUSH_SUPERSEDE_RUNNING). It is left alone when a person started it, or when its first push is older than
    PUSH_SETTLE_MAX_SECONDS: a constant stream of pushes would otherwise never be built."""
    if _stage(name) not in _stages(settings.push_supersede_running):
        return False
    asked = False
    for job in jobs.live():
        if job.instance != name or job.user != "system" or job.details.get("build") != "push":
            continue
        first = float((job.details.get("queued") or {}).get("first_push") or job.started)
        if now() - first < int(settings.push_settle_max_seconds):
            asked = job.ask_to_stop() or asked
    return asked


def carry(job: jobs.Job) -> None:
    """The update `job` stopped for a newer push: its pushes join the document that waits. When that one is gone (it was
    cancelled meanwhile) they wait again themselves: no push is lost."""
    queued = job.details.get("queued") or {}
    count = max(1, int(queued.get("pushes") or 0))
    first = float(queued.get("first_push") or job.started)
    longest = first + int(settings.push_settle_max_seconds)
    listed = list(queued.get("list") or []) or [{"at": job.started, "reason": job.action[:200], "user": job.user}]

    def change(doc: Document | None) -> Document:
        if doc is None:
            doc = {"id": uuid.uuid4().hex[:12], "kind": KIND, "instance": job.instance, "stage": _stage(job.instance),
                   "seq": _next_seq(), "since": now(), "pushes": [], "count": 0, "settle_until": None, "details": {},
                   "user": job.user, "action": None, "restart_now": None, "reason": "busy"}  # fmt: skip
        settle = doc.get("settle_until")
        return {
            **doc,
            "count": pushes_of(doc) + count,
            "pushes": [*listed, *(doc.get("pushes") or [])][-PUSHES_KEPT:],
            "first_push": min(first, float(doc.get("first_push") or first)),
            "settle_until": min(float(settle), longest) if settle else None,
            "details": {**_clean(job.details), **(doc.get("details") or {})},
            "updated": now(),
        }

    with _LOCK:
        storage().change(COLLECTION, job.instance, change)
    events.publish("deploy", job.instance, {"instance": job.instance})


def wait_for_room(job: jobs.Job, problem: ServerProblem) -> bool:
    """The build of `job` found too little memory or disk when its turn came, and nothing was changed: its pushes wait
    again. False when they waited for room as long as they may: then it fails with the reason."""
    at = now()
    since = float((job.details.get("queued") or {}).get("short_since") or at)
    if at - since >= problem.wait:
        return False
    carry(job)

    def change(doc: Document | None) -> Document | None:
        return doc and {
            **doc,
            "reason": problem.code,
            "short_since": since,
            "needed": problem.needed,
            "free": problem.free,
        }

    with _LOCK:
        storage().change(COLLECTION, job.instance, change)
    _WAKE.set()
    return True


@contextmanager
def taken(name: str, details: Mapping[str, Any]) -> Iterator[dict[str, Any]]:
    """Around the start of an update of `name`: what waits for it leaves the queue, since the update takes the newest
    code, and the job details say how many pushes it covers ("queued"). Put back when the job could not start."""
    found = take(name)
    merged = dict(details)
    if found is not None:
        queued = dict(details.get("queued") or {})
        # a push that starts its own update now is one more than those that waited; the queue's own start is not
        own = 1 if not queued and details.get("build") == "push" else 0
        merged = {**_clean(found.get("details") or {}), **merged}
        merged["queued"] = {
            "id": found.get("id"), "since": found.get("since"),
            "waited_seconds": max(0, round(now() - float(found.get("since") or now()))), **queued,
            "pushes": pushes_of(found) + own, "first_push": found.get("first_push") or found.get("since"),
            "list": list(found.get("pushes") or []),
        }  # fmt: skip
    try:
        yield merged
    except BaseException:
        if found is not None:
            with _LOCK:
                storage().change(COLLECTION, name, lambda doc: found if doc is None else doc)
        raise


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
        changed = {**doc, **values, "updated": now()}
        _count_short(changed, why, now())
        return changed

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
    audit.record(user, None, "deploy queue: update cancelled", name, detail=f"{pushes_of(found)} push(es)")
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
    since = float(item.get("since") or now())
    restart_at = since + float(settings.seamless_queue_max_wait_minutes) * 60 if choice == "wait_then_restart" else None
    why = str(item.get("reason") or "room")
    if why in BUILD_REASONS:  # a restart would not make room
        choice, restart_at = "wait", None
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
        "pushes": pushes_of(item),
        "settles_at": iso(item.get("settle_until")) if why == "settling" else None,
        "when_full": choice,
        "when_full_source": source,
        "restart_at": iso(restart_at),
        "restart_now": bool(item.get("restart_now")),
        "can_restart": not _built_here(name),
        "status": STATUS[why] if why == "settling" else f"{STATUS.get(why, STATUS['room'])} (position {number})",
    }


def _built_here(name: str) -> bool:
    """Whether the code of `name` is built into an image: its updates always restart it, so there is no other way."""
    try:
        return bool(frameworks.of(name).built_image)
    except (OSError, frameworks.UnknownFramework):
        return False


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
    from sudoo.projects import deploy_windows

    name = str(item["instance"])
    pushes = list(item.get("pushes") or [])
    details = dict(item.get("details") or {})
    count = pushes_of(item)
    details["queued"] = {"id": item.get("id"), "since": item.get("since"), "pushes": count, "behind": behind,
                         "waited_seconds": max(0, round(now() - float(item.get("since") or now())))}  # fmt: skip
    if item.get("short_since"):
        details["queued"]["short_since"] = item["short_since"]
    action = item.get("action")
    if item.get("restart_now"):
        by = str((item.get("restart_now") or {}).get("by") or "")
        details |= {"update_mode": "restart", "restart_reason": f"{by} chose Update now with a restart."}
        action = "Update now with a restart"
    reason = pushes[-1]["reason"] if count == 1 and pushes else f"{count} pushes waited"
    user = str((item.get("restart_now") or {}).get("by") or item.get("user") or "system")
    job, refused = triggers.start_update(name, reason, details, user=user, action=action, from_queue=True)
    if job is not None and details.get("build") == "push":
        deploy_windows.forget(name)  # applied now: nothing waits for a window any more
    elif refused is not None:  # a running limit: it waits, and is tried again
        _note(name, "limit")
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
                if (
                    not forced
                    and item.get("user") == "system"
                    and (store.read_env(name).get("AUTO_UPDATE") != "true" or app_updates.refused(name))
                ):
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
                if not forced and not _settled(item):
                    _note(name, "settling")
                    continue
                job = _start(item, behind=waiting_for_room and not forced)
                if job is not None:
                    started.append(name)
                    continue
                left = item_of(name)
                if left is not None and left.get("reason") in ("room", "parallel", "turn"):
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
        return None if doc is None else {**doc, "restart_now": {"by": user, "at": now()}}

    with _LOCK:
        storage().change(COLLECTION, name, change)
    audit.record(user, None, "update now with a restart", name,
                 detail=f"waited {round((now() - float(found.get('since') or now())) / 60)} min")  # fmt: skip
    from sudoo.limits import quotas

    with quotas.LOCK:
        if jobs.unfinished(name):
            return None, "busy"
        current = item_of(name)
        job = _start(current, behind=False) if current is not None else None
    return job, (None if job is not None else "not started")


def job_ended(job: jobs.Job) -> None:
    """jobs.on_end: a job ended, so its instance is free and its slot too: start what waits."""
    if job.superseded:
        carry(job)
    if jobs.is_panel_job(job.instance) or not storage().all(COLLECTION):
        return
    _DISPATCHER.ask("dispatch", dispatch)


def listen() -> None:
    """Started with the panel (background.py)."""
    jobs.on_end(job_ended)


def next_look() -> float:
    """Seconds until the dispatcher looks again: when the next wait for more pushes ends, at most CHECK_SECONDS."""
    at = now()
    due = [float(doc.get("settle_until") or 0) - at for doc in storage().all(COLLECTION).values()]
    return max(0.2, min([float(CHECK_SECONDS), *(left for left in due if left > 0)]))


def run_forever() -> None:  # pragma: no cover - the loop around dispatch()
    """Every CHECK_SECONDS, and when a wait for more pushes ends, while something waits: dispatch(). One thread for
    every instance; what waited before a restart of the panel is found in the storage."""
    wait = 0.2
    while True:
        if _WAKE.wait(wait):  # something new waits: only the time of the next look may change
            _WAKE.clear()
        wait = float(CHECK_SECONDS)
        try:
            wait = next_look()
            if storage().all(COLLECTION):
                dispatch()
        except Exception:  # noqa: BLE001 - one bad round never stops the next
            LOG.exception("deploy queue: dispatch failed")
