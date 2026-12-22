"""Sleeping instances (paused or switched off) stay marked as such, whatever the panel does with them.

Work on a sleeping instance starts its database, sometimes its Odoo too (the check after an Odoo update), and stops
them again. `after_work` is the one way to do that: the instance keeps its mark (STATE "paused" or "switched_off")
meanwhile, sleeps again whether the work succeeds or fails, and is recorded in STATE "woken_for_work", so that when
the panel is stopped in the middle, it is put back to sleep afterwards (interrupted, sleep_again).

Before 3.11.7 an Odoo update took the mark away. `mark_forgotten` gives it back to those instances: Odoo stopped
cleanly, only the database running, for FORGOTTEN_PAUSE_MINUTES.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any

from sudoo import engines
from sudoo.config import settings
from sudoo.core import jobs
from sudoo.core.jobs import Job
from sudoo.core.shell import capture
from sudoo.core.state import STATE
from sudoo.instances import monitor, stages, store

WOKEN = "woken_for_work"  # STATE: {"job", "paused", "switched_off"} while a job works on a sleeping instance
MARKS = ("paused", "switched_off")


@contextmanager
def after_work(job: Job, name: str, asleep: bool) -> Iterator[None]:
    """Work of `job` on instance `name`; when it is `asleep` (operations._paused), everything the work started is
    stopped afterwards and the instance has the mark it had. Nothing special for an instance that is awake, nor
    inside another `after_work` of the same job."""
    if not asleep or at_work(job, name):
        yield
        return
    state = STATE.get(name)
    STATE.update(name, **{WOKEN: {"job": job.id, **{mark: bool(state.get(mark)) for mark in MARKS}}})
    try:
        yield
    except BaseException:
        try:
            _stop(job, name)
        except Exception as error:  # noqa: BLE001 - why the work failed is what people need to read
            job.write(f"The instance could not be stopped again: {error}\n")
        raise
    _stop(job, name)


def at_work(job: Job, name: str) -> bool:
    """Whether `job` started the sleeping instance only for its work: it keeps its mark (operations._start_odoo)."""
    return bool((STATE.get(name).get(WOKEN) or {}).get("job") == job.id)


def _stop(job: Job, name: str) -> None:
    """Stop the instance and give it its mark back. The mark comes first: if stopping fails, the check for databases
    left running (background.py) still knows that it sleeps."""
    state = STATE.get(name)
    before = state.get(WOKEN) or {}
    kept = {} if any(state.get(mark) for mark in MARKS) else {mark: bool(before.get(mark)) for mark in MARKS}
    STATE.update(name, **kept, **{WOKEN: None})
    engines.of(name).stop(job, name)
    monitor.mark_stopped(name)


def interrupted() -> list[str]:
    """Sleeping instances started for work that never ended: the panel was stopped in the middle."""
    return [name for name in store.names() if STATE.get(name).get(WOKEN) and not jobs.unfinished(name)]


def sleep_again(job: Job, name: str) -> None:
    """The job that follows interrupted work. Someone who started the instance meanwhile keeps it running."""
    if not STATE.get(name).get(WOKEN):
        return
    job.step("Pausing to free server resources")
    _stop(job, name)


# ---------------------------------------------------------------- instances that lost their mark


def mark_forgotten(now: float | None = None) -> list[str]:
    """Mark as paused each instance whose Odoo was stopped cleanly and whose database runs alone, both for longer
    than FORGOTTEN_PAUSE_MINUTES (0: never); return their names. Left alone: a crashed Odoo, one that could not be
    started, an instance a job works on or whose visitors a second copy serves, and production, which is never paused
    automatically (stages.pauses_when_idle) and whose alert must stay when it is down."""
    marked: list[str] = []
    if settings.forgotten_pause_minutes <= 0:
        return marked
    before = (time.time() if now is None else now) - settings.forgotten_pause_minutes * 60
    for name in store.names():
        measured, lock = monitor.STATUS.get(name, {}), jobs.INSTANCE_LOCKS[name]
        if measured.get("running") or not measured.get("db_running") or jobs.unfinished(name):
            continue
        env = store.read_env(name)
        if engines.kind_of(env) != engines.DOCKER or stages.is_production(env) or not lock.acquire(blocking=False):
            continue
        try:
            state = STATE.get(name)  # read under the lock: a job that just ended is seen
            if any(state.get(key) for key in (*MARKS, WOKEN, "deploy")) or engines.of(name).candidate_running(
                name, "odoo"
            ):
                continue
            if _stopped_cleanly(name, before):
                STATE.update(name, paused=True, switched_off=False)
                marked.append(name)
                print(f"{name} is marked as paused: its Odoo was stopped, only its database runs", flush=True)
        finally:
            lock.release()
    return marked


def _stopped_cleanly(name: str, before: float) -> bool:
    """Whether Odoo ended without an error and the database started, both earlier than `before`."""
    containers = [store.container(name, "odoo"), store.container(name, "db")]
    try:
        odoo, db = (json.loads(line) for line in
                    capture(["docker", "inspect", "-f", "{{json .State}}", *containers]).splitlines())  # fmt: skip
        return (
            (odoo["Status"], odoo["ExitCode"], odoo["OOMKilled"], odoo["Error"]) == ("exited", 0, False, "")
            and 0 < _moment(odoo["FinishedAt"]) < before
            and db["Status"] == "running"
            and 0 < _moment(db["StartedAt"]) < before
        )
    except (ValueError, KeyError, TypeError):  # not both there, or not readable
        return False


def _moment(text: Any) -> float:
    """Docker's time (nanoseconds, UTC) as Unix time; before 1970 ("0001-01-01...": never) for no time."""
    return datetime.fromisoformat(str(text)[:19] + "+00:00").timestamp()
