"""A suggestion for an instance's Odoo workers and limits, from the server's memory and processors. It is a
suggestion only: nothing here writes a setting, applies a limit or restarts anything. The card shows it with its
inputs; an admin copies it into the fields.

The formula (the supervisor's settled values; the readings marked "reading" are ours, not his):
  room      = total memory - (1 GB + 10% of the total: the settled reserve for the panel and the system) - the
              panel's own footprint - what the other instances already reserve - this instance's fixed part (its
              database container and the base memory of its Odoo container)
              (reading: the footprint and the fixed part are also taken off; the apply-time check keeps the LARGER
              of 1 GB and 10% as its reserve, not their sum, so the settled sum is the stricter of the two and the
              suggestion never asks for more than the apply check allows. Whether to follow the check's rule
              instead is for the supervisor to say.)
  workers   = min(2 x cores, floor(room / hard limit per worker) - cron threads): the cron threads count like workers
              (the supervisor's answer of 2026-11-30), at least 1 worker when the room allows a worker and one cron
  per worker: soft 2 GB, hard 2.5 GB; a smaller room scales the hard limit down to the room and the soft limit to
              0.8 of it (2048/2560), never below soft 640 MB and hard 768 MB; below that hard limit: no suggestion
  cron      = 1 thread, 2 with 4 or more workers
  time      = cpu 600 s, real 1200 s
  stage     = the same for every stage: the suggestion bounds real memory, so no reduced weight is applied to it
              (the others' reservations still count at their current weights)
No suggestion when the measurement is missing, in the future, or older than 15 minutes.
The apply-time check counts the same way when the Odoo container has workers and no memory limit:
(workers + cron threads) x hard limit plus the base memory, or the reservation if that is more."""

from __future__ import annotations

import time
from typing import Any

MB = 1024**2
GB = 1024**3
HARD_MB, SOFT_MB = 2560, 2048
MIN_HARD_MB, MIN_SOFT_MB = 768, 640
MAX_AGE_SECONDS = 15 * 60
TIME_CPU, TIME_REAL = 600, 1200


def suggest(
    *,
    cores: int,
    total_bytes: int,
    panel_bytes: int = 0,
    others_reserved_bytes: int,
    fixed_bytes: int = 0,
    measured_at: float | None,
    now: float | None = None,
) -> dict[str, Any]:
    """{"suggestion": {...knobs}, "inputs": {...}} or {"suggestion": None, "reason": code, "inputs": {...}}."""
    clock = time.time() if now is None else now
    age = None if not measured_at else int(clock - measured_at)
    reserve = GB + total_bytes * 10 // 100
    room = max(0, total_bytes - reserve - panel_bytes - others_reserved_bytes - fixed_bytes)
    inputs = {
        "cores": cores,
        "total_bytes": total_bytes,
        "reserve_bytes": reserve,
        "panel_bytes": panel_bytes,
        "others_reserved_bytes": others_reserved_bytes,
        "fixed_bytes": fixed_bytes,
        "room_bytes": room,
        "measurement_age_seconds": age,
        "max_age_seconds": MAX_AGE_SECONDS,
    }
    if not total_bytes or age is None or age < 0:
        return {"suggestion": None, "reason": "no_measurement", "inputs": inputs}
    if age > MAX_AGE_SECONDS:
        return {"suggestion": None, "reason": "measurement_too_old", "inputs": inputs}
    room_mb = room // MB
    hard = min(HARD_MB, room_mb // 2)  # room for at least one worker and one cron thread
    if hard < MIN_HARD_MB:
        return {"suggestion": None, "reason": "room_too_small", "inputs": inputs}
    soft = SOFT_MB if hard == HARD_MB else max(MIN_SOFT_MB, hard * SOFT_MB // HARD_MB)
    slots = room_mb // hard  # at least 2
    workers = max(1, min(2 * max(1, cores), slots - 1))
    while workers > 1 and workers + (2 if workers >= 4 else 1) > slots:
        workers -= 1
    cron = 2 if workers >= 4 else 1
    return {
        "suggestion": {
            "odoo_workers": workers,
            "odoo_cron_threads": cron,
            "odoo_limit_memory_soft_mb": soft,
            "odoo_limit_memory_hard_mb": hard,
            "odoo_limit_time_cpu": TIME_CPU,
            "odoo_limit_time_real": TIME_REAL,
        },
        "inputs": inputs,
    }
