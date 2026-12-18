"""How many instances this server can run at the same time, from what the monitor measured (metrics.py).

Memory decides: an Odoo that runs short of memory slows down every instance on the server (the system starts
swapping, or the kernel stops processes), while a busy processor only makes them wait their turn.

    reserve       = CAPACITY_RESERVE_MB plus CAPACITY_RESERVE_PERCENT of the server's memory (added together)
                    (the operating system, Docker, the page cache)
    panel         = the panel's own memory at its highest over the last hour (backend, web service, connectors)
    candidates    = the memory of the second copies of Odoo that seamless updates run now (deploy_queue.py)
    usable        = server memory - reserve - panel - candidates
    per instance  = the memory of a running instance at its highest over the last hour, averaged over the
                    instances that ran (at least 3 measurements each); CAPACITY_INSTANCE_MEMORY_MB until one has
    comfortable   = floor(usable / per instance), and no more than the processor allows:
                    floor((CAPACITY_WARNING_PERCENT - the panel's average processor use)
                          / the average processor use of a running instance)

`running` counts the instances running now and those a job is creating or starting. Paused instances use only
disk: the disk figures say how many more instances of the average size fit on the free disk.

Nothing here refuses anything unless MAX_RUNNING_INSTANCES is set (`refusal`); the figures are for warnings.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sudoo.config import settings
from sudoo.core import jobs
from sudoo.instances import metrics, stages, store

MB = 1024 * 1024
MIN_SAMPLES = 3  # measurements of a running instance before its memory counts (a starting Odoo uses less)


@dataclass(frozen=True, slots=True)
class Rules:
    """The settings the estimate follows."""

    reserve_mb: int = 1024
    reserve_percent: float = 10
    instance_memory_mb: int = 700
    warning_percent: float = 85
    hard_limit: int = 0

    @classmethod
    def current(cls) -> Rules:
        return cls(
            settings.capacity_reserve_mb,
            settings.capacity_reserve_percent,
            settings.capacity_instance_memory_mb,
            settings.capacity_warning_percent,
            settings.max_running_instances,
        )


@dataclass(frozen=True, slots=True)
class Measured:
    """One instance as it ran over the last hour."""

    name: str
    version: str
    samples: int
    average_bytes: float
    peak_bytes: int
    cpu_percent: float  # average, of the whole server


def _plural(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def warning_text(comfortable: int, running: int) -> str:
    """The warning shown before creating or starting an instance on a full server."""
    return (
        f"This server can run about {_plural(comfortable, 'instance', 'instances')} at once; "
        f"{running} {'is' if running == 1 else 'are'} running. Starting another may slow every instance."
    )


def estimate(
    server: dict[str, Any],
    measured: list[Measured],
    running: int,
    disk_sizes: list[int],
    rules: Rules,
    panel_cpu_average: float | None = None,
) -> dict[str, Any]:
    """The capacity of a server with the figures `server` (metrics.SERVER), from the instances `measured`, with
    `running` instances running or starting and `disk_sizes` the known sizes (database and files) of instances."""
    total = int(server.get("memory_total_bytes") or 0)
    cores = int(server.get("cores") or 1)
    reserve = int(rules.reserve_mb * MB + total * rules.reserve_percent / 100)
    panel_now = int(server.get("panel_memory_bytes") or 0)
    panel = int(max(server.get("panel_memory_peak_bytes") or 0, panel_now))
    candidates = int(server.get("candidate_memory_bytes") or 0)  # seamless updates' second copies (deploy_queue.py)
    usable = max(0, total - reserve - panel - candidates)

    counted = [m for m in measured if m.samples >= MIN_SAMPLES and m.peak_bytes > 0]
    average: float | None
    peak: float | None
    if counted:
        average = sum(m.average_bytes for m in counted) / len(counted)
        peak = sum(m.peak_bytes for m in counted) / len(counted)
        per_instance, source = peak, "measured"
    else:
        average = peak = None
        per_instance, source = float(rules.instance_memory_mb * MB), "default"
    by_memory = math.floor(usable / per_instance) if per_instance > 0 else 0

    panel_cpu = panel_cpu_average if panel_cpu_average is not None else float(server.get("panel_cpu_percent") or 0)
    cpu_each = sum(m.cpu_percent for m in counted) / len(counted) if counted else None
    by_processor = (
        max(0, math.floor((rules.warning_percent - panel_cpu) / cpu_each)) if cpu_each and cpu_each >= 0.01 else None
    )
    comfortable = by_memory if by_processor is None else min(by_memory, by_processor)
    limited_by = "processor" if by_processor is not None and by_processor < by_memory else "memory"

    versions: dict[str, list[Measured]] = {}
    for m in counted:
        versions.setdefault(m.version, []).append(m)
    by_version = [
        {
            "version": version,
            "instances": len(group),
            "average_bytes": int(sum(m.average_bytes for m in group) / len(group)),
            "peak_bytes": int(sum(m.peak_bytes for m in group) / len(group)),
        }
        for version, group in sorted(versions.items())
    ]

    free_disk = max(0, int(server.get("disk_total_bytes") or 0) - int(server.get("disk_used_bytes") or 0))
    sizes = [size for size in disk_sizes if size > 0]
    disk_average = int(sum(sizes) / len(sizes)) if sizes else None

    memory_percent = server.get("memory_percent")
    memory_high = memory_percent is not None and memory_percent >= rules.warning_percent
    over = running > comfortable
    alert = None
    if memory_high:
        alert = (
            f"Memory is at {memory_percent:g}% of this server (the warning starts at {rules.warning_percent:g}%). "
            "Instances may slow down: pause the ones nobody uses, or give the server more memory."
        )
    elif over:
        alert = (
            f"{_plural(running, 'instance is', 'instances are')} running; this server runs about {comfortable} "
            "comfortably. Every instance may be slower until some of them pause."
        )
    hard_limit = rules.hard_limit or None
    return {
        "comfortable": comfortable,
        "running": running,
        "headroom": comfortable - running,
        "limited_by": limited_by,
        "warning": running >= comfortable,  # starting one more goes beyond the estimate
        "message": warning_text(comfortable, running) if running >= comfortable else None,
        "overloaded": memory_high or over,
        "alert": alert,
        "memory_percent": memory_percent,
        "warning_percent": rules.warning_percent,
        "hard_limit": hard_limit,
        "blocked": bool(hard_limit and running >= hard_limit),
        "memory": {
            "total_bytes": total,
            "reserve_bytes": reserve,
            "panel_bytes": panel,
            "candidate_bytes": candidates,
            "usable_bytes": usable,
            "per_instance_bytes": int(per_instance),
            "per_instance_source": source,
            "instance_average_bytes": None if average is None else int(average),
            "instance_peak_bytes": None if peak is None else int(peak),
            "instance_largest_bytes": max((m.peak_bytes for m in counted), default=None),
            "measured_instances": len(counted),
            "instances": by_memory,
        },
        "processor": {
            "cores": cores,
            "panel_percent": round(panel_cpu, 2),
            "per_instance_percent": None if cpu_each is None else round(cpu_each, 2),
            "instances": by_processor,
        },
        "disk": {
            "free_bytes": free_disk,
            "instance_average_bytes": disk_average,
            "more_instances": free_disk // disk_average if disk_average else None,
        },
        "by_version": by_version,
    }


# ---------------------------------------------------------------- from the monitor's figures

_CACHE: dict[str, Any] = {"key": None, "value": None}


def _version_of(name: str) -> str:
    try:
        return store.read_env(name).get("ODOO_VERSION") or "unknown"
    except OSError:
        return "unknown"


def counted_names(strict: bool = True) -> set[str]:
    """The instances that count as running or starting. `strict` (a limit check): the shared record alone, as the
    start's own write will judge it (core/slots.py counted_in): the holds in it and the observations published into
    it, whichever process made them; slots.Unavailable when it cannot be read. `strict=False` is for display: also
    what this process's monitor sees and its own jobs, whatever the record says."""
    from sudoo.core import slots

    snap = slots.snapshot()
    if snap is None and strict:
        raise slots.Unavailable("The panel could not read which instances are running or starting.")
    existing = set(store.names())
    jobs.starting(
        strict, snap
    )  # also ends and forgets the holds an observation released (the record is not counted from it)
    if strict:
        assert snap is not None
        return slots.counted_in(snap.held, snap.observed, existing)
    names = {name for name, figures in metrics.INSTANCES.items() if figures.get("running")}
    names |= jobs.starting(False, snap)
    if snap is not None:
        names |= snap.running() & existing
    return names


def preload(stage: str | None, user: str | None, own_voice: bool) -> Any:
    """Everything the running limits need to judge a start, read now (core/slots.py Admit)."""
    from sudoo.core import slots

    existing = frozenset(store.names())
    production = frozenset(name for name in existing if _stage_of(name) == stages.PRODUCTION)
    owned = frozenset(n for n in existing - production if user and _owner_of(n) == user)
    return slots.Admit(
        existing=existing,
        production=production,
        owned=owned,
        user=user,
        exempt=stage == stages.PRODUCTION,
        max_running=settings.max_running_instances,
        user_limit=user_limit(user) if user else 0,
        own_voice=own_voice,
        fresh=not slots.PUBLISH.failed,
    )


def describe_refusal(decision: Any, admit: Any) -> str:
    """The words of a running-limit refusal (core/slots.py decide)."""
    if decision.kind == "stale":
        return "The panel has no fresh view of what is running right now, so it does not start more. Try again soon."
    if decision.kind == "total":
        return (
            f"This server runs at most {_plural(decision.limit, 'instance', 'instances')} at once and "
            f"{decision.count} {'is' if decision.count == 1 else 'are'} running or starting. Pause one first."
            + _unsettled_note()
        )
    how_many = _plural(decision.limit, "running instance", "running instances")
    if not admit.own_voice:
        return (
            f"{admit.user} has {decision.count} of their {how_many} (not counting production) running or "
            "starting, and this instance counts against them."
        )
    return (
        f"You have {decision.count} of your {how_many} "
        "(not counting production) running or starting. Pause one of yours first." + _unsettled_note()
    )


def _running(strict: bool = True, counted: set[str] | None = None) -> int:
    return len(counted_names(strict) if counted is None else counted)


def admission_refusal(name: str) -> str | None:
    """Why the stopped instance `name` may not be started now (the running limits; its own owner and stage, read from
    its .env), or None. An instance that counts as running holds its slot already and is not asked. The caller holds
    quotas.LOCK from here until the job is registered with holds_slot."""
    counted = counted_names()  # strict: one read, shared with the limits below
    if name in counted:
        return None
    try:
        env = store.read_env(name)
    except OSError:
        return f"{name} could not be read."
    return refusal(
        stage=stages.of(env), user=env.get("CREATED_BY") or None, own_voice=False, counted=counted, instance=name
    )


def start_admitted(name: str, start: Callable[[], Any]) -> tuple[Any, str | None]:
    """(what `start` returned, None) when `name` may start and `start` was called, or (None, why) when a running limit
    or the slot record refuses it. For starts nobody is waiting on (maintenance, triggers, repairs): the caller skips
    and audits, and the next pass tries again. `start` registers the job with holds_slot."""
    from sudoo.core import slots
    from sudoo.limits import quotas

    try:
        with quotas.LOCK:
            why = admission_refusal(name)
            if why is not None:
                return None, why
            return start(), None
    except slots.Unavailable as exc:
        return None, str(exc)


def _stage_of(name: str) -> str:
    try:
        return stages.of(store.read_env(name))
    except OSError:
        return stages.DEFAULT


def _owner_of(name: str) -> str:
    try:
        return store.read_env(name).get("CREATED_BY") or ""
    except OSError:
        return ""


def running_figures(user: str | None = None, strict: bool = True, counted: set[str] | None = None) -> dict[str, int]:
    """What runs or starts now: `total`, `production`, and `own` (the non-production instances `user` created).
    The figures the limits compare and the panel shows ("2 of 3 used")."""
    names = counted_names(strict) if counted is None else counted
    production = sum(1 for name in names if _stage_of(name) == stages.PRODUCTION)
    own = 0
    if user:
        own = sum(1 for name in names if _stage_of(name) != stages.PRODUCTION and _owner_of(name) == user)
    return {"total": len(names), "production": production, "own": own}


def user_limit(user: str) -> int:
    """How many non-production instances `user` may run at once: the number set on their account, else the
    setting; 0: no limit."""
    from sudoo import accounts

    own = (accounts.get(user) or {}).get("running_limit")
    return (
        int(own) if isinstance(own, int) and not isinstance(own, bool) else settings.max_running_non_production_per_user
    )


def current() -> dict[str, Any] | None:
    """The estimate from the latest measurements, the panel's footprint by part included; None before the first.
    Built once per measurement, settings and jobs starting instances."""
    server = dict(metrics.SERVER)
    if not server.get("memory_total_bytes"):
        return None
    rules = Rules.current()
    running = _running(strict=False)
    key = (metrics.version(), rules, running)
    if _CACHE["key"] == key:
        return dict(_CACHE["value"]) | _reservations()
    measured = [
        Measured(
            name,
            _version_of(name),
            int(p["samples"]),
            float(p["average_bytes"]),
            int(p["peak_bytes"]),
            float(p["cpu_percent"]),
        )
        for name, p in metrics.running_profiles().items()
    ]
    sizes = [int(f["disk_bytes"]) for f in metrics.INSTANCES.values() if f.get("disk_bytes")]
    value = estimate(server, measured, running, sizes, rules, metrics.server_average("panel_cpu_percent"))
    value["panel"] = {
        "cpu_percent": server.get("panel_cpu_percent"),
        "cpu_peak_percent": server.get("panel_cpu_peak_percent"),
        "memory_bytes": server.get("panel_memory_bytes"),
        "memory_peak_bytes": server.get("panel_memory_peak_bytes"),
        "parts": {part: dict(figures) for part, figures in metrics.PANEL.items()},
    }
    _CACHE.update(key=key, value=value)
    return dict(value) | _reservations()


def _reservations() -> dict[str, Any]:
    """The memory all instances reserve under load (resources.py), by stage: it changes with settings and stages,
    so it is never cached with the estimate; `running_production`: how many of the running ones are production
    (the dashboard says "including N production")."""
    from sudoo.instances import resources

    return {"reservations": resources.reservations(), "running_production": running_figures(strict=False)["production"]}


def snapshot() -> dict[str, Any]:
    """metrics.snapshot() with the estimate: the "metrics" event and GET /api/v1/metrics."""
    return {**metrics.snapshot(), "capacity": current()}


def start_refusal(name: str) -> str | None:
    """Why the stopped instance `name` may not start now, or None: refusal() with the instance's own stage and
    owner (CREATED_BY), read from its .env. Every start of a stopped instance asks this, with quotas.LOCK held from
    here until its job is registered. Never asked for a visitor's identity: the owner is the instance's, not the
    caller's."""
    env = store.read_env(name)
    return refusal(stage=stages.of(env), user=env.get("CREATED_BY") or None, instance=name)


def _unsettled_note() -> str:
    """Said with a running-limit refusal when instances still count only because the monitor has not measured them
    since a job ended (the monitor is behind or stopped, or its engine did not answer). A count only: the names may
    be other people's instances."""
    waiting = len(jobs.unsettled())
    if not waiting:
        return ""
    return (
        f" {_plural(waiting, 'instance still counts', 'instances still count')} as running because "
        f"{'it has' if waiting == 1 else 'they have'} not been measured since a job ended: the monitor is behind or "
        "cannot reach it."
    )


def refusal(
    reservation: tuple[int, int] | None = None,
    stage: str | None = None,
    user: str | None = None,
    *,
    own_voice: bool = True,
    counted: set[str] | None = None,
    instance: str | None = None,
) -> str | None:
    """Why one more instance may not start (MAX_RUNNING_INSTANCES reached, or the person's own limit), or None.

    `stage`: the stage of the instance to start; a production instance is never refused by either limit (the
    memory checks below are not limits of this kind and still apply). `user`: whose instance it is (CREATED_BY),
    for the limit of non-production instances one person may run (MAX_RUNNING_NON_PRODUCTION_PER_USER, or the
    number set on their account). `own_voice` False: the person is not the one asking (an instance made by
    automation), so the text names them instead of saying "You".

    With `reservation` ((before, after): the memory all instances reserve before and after a change of resources,
    resources.reservations): why the change may not be made, or None. Only a change that raises the reservation
    above the memory the server can spare for instances is refused; lowering it is always allowed, and so is
    anything before the first measurement.

    The running limits are a check: the shared record of what runs must be readable (slots.Unavailable otherwise).
    `counted`: the names the caller read already (counted_names), so one check reads the record once."""
    from sudoo.core import slots as _slots

    _slots.disarm()  # an earlier check that no start followed must not judge the start this check is for
    if reservation is not None:
        before, after = reservation
        found = current()
        usable = int(found["memory"]["usable_bytes"]) if found else 0
        if not usable or after <= before or after <= usable:
            return None
        return (
            f"This change would reserve {after / 1024**3:.1f} GB of memory for instances, more than the "
            f"{usable / 1024**3:.1f} GB this server can spare for them. Lower the workers or memory limits, pause or "
            "delete instances, or give the server more memory."
        )
    from sudoo.core import slots

    admit = preload(stage, user, own_voice)
    if admit.exempt:
        return None
    names = counted_names() if counted is None else counted
    verdict = slots.decide(names, admit, instance)
    if verdict is not None:
        if verdict.kind == "stale":  # a failed publication is a transient fault: 503 through every caller, not a limit
            raise slots.Unavailable(describe_refusal(verdict, admit))
        return describe_refusal(verdict, admit)
    slots.arm(admit, instance)  # the start that follows is judged again inside its own write (slots.record_hold)
    return None


def _register_words() -> None:
    from sudoo.core import slots

    slots.describe = describe_refusal


_register_words()
