"""Right-size advice: whether an instance's memory and processor limits fit what it was measured to use, and which
value would. It is advice only: nothing here writes a setting, applies a limit or restarts anything. The Resources
card shows it, and a person applies it with the card's own form.

What it is based on: the peaks of every hour, kept for the application and its database apart (metrics_history.py `peaks`,
written by the monitor through `record`), under the limits the instance ran with. The chart's figures cannot serve:
beyond two days they are hourly averages, and they count both together.

    too high         the highest measurement and the margin, rounded up, is still RIGHT_SIZE_SAVING_PERCENT below
                     the limit
    nearly reached   memory: the highest measurement is at RIGHT_SIZE_NEARLY_FULL_PERCENT of the limit; processor: the
                     busiest whole five minutes are (a moment at the limit is ordinary). What it would have used without
                     the limit cannot be measured, so the value is the limit and the margin, looked at again later

A database server keeps the files it read in the memory it is given, so a full one says nothing: its memory is only
ever advised lower. A value is never below what the framework needs (`least`) nor above what the server has.

Nothing is advised (`reason`) before enough days with the same limits, for an instance that sleeps, is switched off or
is an unfinished copy, while other limits wait for a restart, or where the limits are not the instance's own (ERPNext:
settings by stage). Production waits longer and keeps a larger margin (RIGHT_SIZE_*_PRODUCTION).
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import sqlite3
import time
from collections.abc import Mapping
from typing import Any

from sudoo import engines, frameworks
from sudoo.config import memory_bytes, settings
from sudoo.core import slots
from sudoo.instances import integrity, metrics, metrics_history, resources, stages, store

SERVICES = ("odoo", "db")
MB = 1024**2
MEMORY_STEP = 256 * MB
CORES_STEP = 0.5
_KEY_SECONDS = 60  # how long the limits an instance runs with are remembered between measurements
_KEYS: dict[str, tuple[float, str | None, dict[str, int]]] = {}  # name -> (read at, limits_key, its memory limits)


def forget_cached() -> None:
    _KEYS.clear()


# ---------------------------------------------------------------- the peaks (from the monitor's thread)


def limits_key(name: str) -> str | None:
    """What stands for the limits instance `name` runs with: its peaks are kept under it, so a change starts them
    again. None while its containers run with others, or when its limits are not its own."""
    stage = resources.stage_of(name)
    if resources._framework_memory(name, stage) is not None:
        return None
    if integrity.record(name) is None or resources.pending(name):
        return None
    return _short(resources.effective(name, stage))


def _short(limits: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(limits, sort_keys=True).encode()).hexdigest()[:16]


def record(name: str, usage: Mapping[str, tuple[float, int, int]], now: float) -> None:
    """Count one measurement in the instance's peaks. `usage`: container -> (percent of one core, memory, limit). An
    error is logged and never stops the measurements."""
    if not settings.right_size_advice:
        return
    try:
        known = _KEYS.get(name)
        if known is None or not 0 <= now - known[0] < _KEY_SECONDS:
            limits = resources.effective(name)
            memory_limits = {s: int(_limit(f"{s}_memory_limit", limits)) for s in SERVICES}
            known = _KEYS[name] = (now, limits_key(name), memory_limits)
        _, key, memory_limits = known
        if key is None:
            return
        for service in SERVICES:
            found = usage.get(store.container(name, service))
            if found is None:
                continue
            cpu, memory, applied = found
            limit = memory_limits[service]
            if limit and abs(applied - limit) > limit / 100:  # not made again with the new limit yet
                continue
            metrics_history.history_file().add_peak(name, service, key, int(now), memory, cpu / 100)
    except Exception as exc:  # noqa: BLE001 - the monitor keeps measuring
        print("right-size peaks error:", repr(exc), flush=True)


# ---------------------------------------------------------------- the advice


def least(stage: str, limits: Mapping[str, Any]) -> dict[str, float]:
    """The least ever advised for each limit: the base memory and half of what its workers may take (below it the
    panel warns), the stage's reservations, and the RIGHT_SIZE_MIN_* settings."""
    weights = resources.priority(stage)
    count = resources.workers(limits)
    soft = int(limits.get("odoo_limit_memory_soft_mb") or resources.ODOO_DEFAULTS["odoo_limit_memory_soft_mb"])
    processes = (count + resources.cron_workers(limits)) * soft * MB // 2 if count else 0
    return {
        "odoo_memory_limit": max(
            settings.resources_base_memory_mb * MB, processes, memory_bytes(weights["memory_reservation"])
        ),
        "db_memory_limit": max(
            settings.right_size_min_db_memory_mb * MB, memory_bytes(weights["db_memory_reservation"])
        ),
        "odoo_cpu_limit": settings.right_size_min_odoo_cores,
        "db_cpu_limit": settings.right_size_min_db_cores,
    }


def _up(value: float, step: float) -> float:
    return math.ceil(round(value / step, 6)) * step


def _as_set(knob: str, value: float) -> str | float:
    """A value as the form and the API take it: memory in Docker units, cores as a number."""
    if knob.endswith("cpu_limit"):
        return round(value, 2)
    megabytes = int(value) // MB
    return f"{megabytes // 1024}g" if megabytes % 1024 == 0 else f"{megabytes}m"


def advice(name: str) -> dict[str, Any] | None:
    """What instance `name`'s limits could be: {"advice": [{"knob", "direction" (lower, raise), "limit", "peak",
    "value"}], "reason" (why there is none, else None), "days" measured with these limits, "needed_days",
    "advice_from" (while collecting: the Unix time the days will be complete), "margin_percent",
    "refusal" (why the server cannot hold the values, or None)}. None while RIGHT_SIZE_ADVICE is off."""
    if not settings.right_size_advice:
        return None
    stage = resources.stage_of(name)
    production = stage == stages.PRODUCTION
    asked = settings.right_size_min_days_production if production else settings.right_size_min_days
    needed = min(asked, settings.right_size_period_days)  # older peaks are gone
    margin = settings.right_size_margin_percent_production if production else settings.right_size_margin_percent
    found: dict[str, Any] = {
        "advice": [],
        "reason": None,
        "days": 0.0,
        "needed_days": needed,
        "advice_from": None,
        "margin_percent": margin,
        "refusal": None,
    }
    limits = resources.effective(name, stage)
    found["reason"] = _not_now(name, stage, limits)
    if found["reason"]:
        return found
    now = time.time()
    try:
        rows = metrics_history.history_file().peaks(name, now - metrics_history.peaks_kept_seconds())
    except sqlite3.Error as exc:  # the rest of the resources is answered without it
        print("right-size peaks error:", repr(exc), flush=True)
        return None
    key = _short(limits)
    changed = max((row["t"] for row in rows if row["limits"] != key), default=-1)
    rows = [row for row in rows if row["t"] > changed]  # only since the last change of any limit
    if rows:
        seconds = now - rows[0]["t"]
        found["days"] = round(seconds / 86400, 1)
        if seconds >= needed * 86400:
            share = min(_minutes(rows, service) for service in SERVICES) * 60 / seconds
            if share < settings.right_size_measured_percent / 100:
                found["reason"] = "sleeps"
                return found
            found["advice"], capped = _fitting(stage, limits, rows, 1 + margin / 100)
            if not found["advice"]:
                found["reason"] = "no_more" if capped else "no_change"
            else:
                own = resources.overrides(name) | {item["knob"]: item["value"] for item in found["advice"]}
                after = resources.resolve(resources.layers(name, stage) | {"instance": own})
                found["refusal"] = resources.plan({name: (stage, after)})["refusal"]
            return found
    found["reason"] = "collecting"
    found["advice_from"] = int((rows[0]["t"] if rows else now) + needed * 86400)
    return found


def _not_now(name: str, stage: str, limits: Mapping[str, Any]) -> str | None:
    """Why nothing can be advised for the instance now, whatever was measured."""
    other = frameworks.id_of(store.read_env(name)) != frameworks.DEFAULT
    if other or resources._framework_memory(name, stage) is not None:
        return "not_adjustable"
    if engines.kind_of(store.read_env(name)) != engines.DOCKER:
        return "not_measured"  # its engine gives the figures of all its parts together
    if integrity.unfinished(name):
        return "unfinished_copy"
    if not _running(name):
        return "not_running"
    if resources.pending(name):
        return "pending"
    if not any(_limit(knob, limits) for knob in least(stage, limits)):
        return "no_limit"
    return None


def _running(name: str) -> bool:
    figures = metrics.INSTANCES.get(name)
    if figures is not None:
        return bool(figures.get("running"))
    # this process does not measure (PANEL_WORKERS): what the one that does published
    seen = slots.snapshot()
    return seen is not None and name in seen.running()


def _total_memory() -> int:
    """The server's memory, also in a process that does not measure it."""
    return resources._server_memory()[0] or os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")


def _limit(knob: str, limits: Mapping[str, Any]) -> float:
    """The limit in force, in cores or bytes, never more than the server has; 0 for none."""
    value = limits.get(knob) or 0
    if knob.endswith("cpu_limit"):
        return min(float(value), resources.cores())
    size = memory_bytes(str(value))
    return min(size, _total_memory())


def _minutes(rows: list[dict[str, Any]], service: str) -> int:
    return sum(row["minutes"] for row in rows if row["service"] == service)


def _fitting(
    stage: str, limits: Mapping[str, Any], rows: list[dict[str, Any]], margin: float
) -> tuple[list[dict[str, Any]], bool]:
    """(the advice for each limit that does not fit, whether one is nearly reached with nothing more to give)."""
    total = _total_memory()
    found: list[dict[str, Any]] = []
    capped = False
    for knob, floor in least(stage, limits).items():
        limit = _limit(knob, limits)
        if not limit:
            continue
        service = knob.split("_", 1)[0]
        hours = [row for row in rows if row["service"] == service]
        if knob.endswith("cpu_limit"):
            step, top = CORES_STEP, float(resources.cores())
            peak = max(row["cpu_cores"] for row in hours)
            near = max(row["cpu_busy_cores"] or 0 for row in hours)
        else:
            step, top = float(MEMORY_STEP), float(total)
            peak = max(row["memory_bytes"] for row in hours)
            near = peak if service == "odoo" else 0  # a full database is ordinary
        if near >= limit * settings.right_size_nearly_full_percent / 100:
            above = _up(limit + step / 2, step)  # a margin of 0 still advises more than the limit
            direction, measured, value = "raise", near, min(max(_up(max(limit, near) * margin, step), above), top)
            if value <= limit:
                capped = True
                continue
        else:
            direction, measured, value = "lower", peak, _up(max(peak * margin, floor), step)
            if value > limit * (1 - settings.right_size_saving_percent / 100):
                continue
        found.append(
            {"knob": knob, "direction": direction, "limit": limit, "peak": measured, "value": _as_set(knob, value)}
        )
    return found, capped
