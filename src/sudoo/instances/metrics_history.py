"""Instance figures kept on disk, for the chart ranges longer than the hour kept in memory (metrics.py).

They are in their own SQLite file, <ODOO_ROOT>/manager/metrics.db, not in the panel's store (sudoo.db): writing them
never waits for, or slows, the panel's own data, and the file can be deleted on its own (the panel makes a new,
empty one; only the charts' older figures are lost).

Three kinds of points, all for the same seven figures (metrics.INSTANCE_SERIES):

    every measurement   kept METRICS_RAW_HOURS (2)
    5-minute points     the average of the measurements in each 5 minutes, kept METRICS_FIVE_MINUTE_HOURS (48)
    hourly points       the average of the 5-minute points in each hour, weighed by their number of measurements,
                        kept METRICS_HISTORY_DAYS (7, at most 90)

5-minute and hourly points are made as the measurements are written (the current 5 minutes and hour are recomputed
with each write), so every kind always covers its whole time and a range is read from one kind only: the finest
still kept for all of it. Nothing is kept beyond METRICS_HISTORY_DAYS; a range longer than that is unavailable.

The monitor's measurements wait in memory and are written together every METRICS_WRITE_SECONDS (60), in one
transaction: a restart loses at most that much. Time the panel did not measure (it was stopped) has no points; the
answer has one empty point there, so the chart's line is broken instead of drawn across. Deleting an instance
deletes its points.

Averages say nothing about the highest use, and the points count an instance's parts together. The right-size advice
(right_size.py) needs both, so its peaks are kept in a table of their own, one row for each hour, part and set of limits
in force: the most memory and processor measured, the busiest whole five minutes, and how much of the hour was
measured. They come from the monitor's own measurements, are kept RIGHT_SIZE_PERIOD_DAYS, and are written
apart from the points: a failure there never costs a point.
"""

from __future__ import annotations

import atexit
import os
import sqlite3
import threading
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sudoo.config import settings

SERIES = (
    "cpu_percent",
    "memory_percent",
    "memory_bytes",
    "requests_per_minute",
    "error_rate_percent",
    "response_ms_avg",
    "response_ms_p95",
)  # the same as metrics.INSTANCE_SERIES (metrics.py imports this module)
RANGES = {"1h": 3600, "6h": 6 * 3600, "24h": 24 * 3600, "2d": 2 * 86400, "7d": 7 * 86400, "30d": 30 * 86400}
RAW, FIVE_MINUTES, HOUR = 0, 300, 3600  # the kinds of points, by the seconds each stands for (0: one measurement)
RAW_GAP_SECONDS = 120  # twice the longest METRICS_INTERVAL_SECONDS: closer measurements are never a gap

_COLUMNS = ", ".join(SERIES)
_SCHEMA = f"""
CREATE TABLE IF NOT EXISTS points (
    instance TEXT NOT NULL,
    step     INTEGER NOT NULL,
    t        INTEGER NOT NULL,
    samples  INTEGER NOT NULL,
    {", ".join(f"{name} REAL" for name in SERIES)},
    PRIMARY KEY (instance, step, t)
) WITHOUT ROWID
"""

_PEAKS_SCHEMA = """
CREATE TABLE IF NOT EXISTS peaks (
    instance       TEXT NOT NULL,
    service        TEXT NOT NULL,
    t              INTEGER NOT NULL,
    limits         TEXT NOT NULL,
    minutes        INTEGER NOT NULL,
    memory_bytes   REAL NOT NULL,
    cpu_cores      REAL NOT NULL,
    cpu_busy_cores REAL,
    PRIMARY KEY (instance, service, t, limits)
) WITHOUT ROWID
"""
_PEAK_COLUMNS = ("service", "t", "limits", "minutes", "memory_bytes", "cpu_cores", "cpu_busy_cores")
_WHOLE_SECONDS = 200  # five minutes count as measured when their measurements span at least this much of them


@dataclass(slots=True)
class _Peak:
    """An hour's highest figures not written yet."""

    memory: float = 0.0
    cpu: float = 0.0
    minutes: int = 0
    busy: float | None = None


@dataclass(slots=True)
class _FiveMinutes:
    """The five minutes being measured: they count once they are over."""

    key: tuple[str, str, int, str]  # the row of peaks they belong to
    start: int
    first: int
    last: int
    count: int = 0
    total: float = 0.0


def peaks_kept_seconds() -> int:
    """How long peaks are kept: as long as the right-size advice looks back, never longer."""
    return int(settings.right_size_period_days) * 86400


def _kept_seconds(step: int) -> int:
    """How long points of a kind are kept: never beyond METRICS_HISTORY_DAYS."""
    days = int(settings.metrics_history_days) * 86400
    hours = {RAW: settings.metrics_raw_hours, FIVE_MINUTES: settings.metrics_five_minute_hours}.get(step)
    return days if hours is None else min(days, int(hours) * 3600)


def _unavailable(seconds: int) -> str | None:
    days = int(settings.metrics_history_days)
    if seconds <= days * 86400:
        return None
    return f"Figures are kept for {days} day{'s' if days != 1 else ''} (METRICS_HISTORY_DAYS)."


def ranges() -> list[dict[str, Any]]:
    """The chart's ranges, and whether the figures kept cover each: [{"range", "seconds", "available", "reason",
    "kept_days"}]."""
    days = int(settings.metrics_history_days)
    return [
        {
            "range": code,
            "seconds": seconds,
            "available": _unavailable(seconds) is None,
            "reason": _unavailable(seconds),
            "kept_days": days,
        }
        for code, seconds in RANGES.items()
    ]


class HistoryFile:
    """One history file. Writes come from the monitor's thread; reads from any thread (one connection each)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not path.exists():
            os.close(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600))
        self._local = threading.local()
        self._connections: list[sqlite3.Connection] = []
        self._lock = threading.Lock()  # the measurements waiting to be written
        self._pending: list[tuple[str, int, dict[str, Any]]] = []
        self._pending_since: float | None = None
        self._peaks: dict[tuple[str, str, int, str], _Peak] = {}  # waiting, by row
        self._five: dict[tuple[str, str], _FiveMinutes] = {}  # by instance and part
        self._db().execute(_SCHEMA)
        try:
            self._db().execute(_PEAKS_SCHEMA)
        except sqlite3.Error as exc:  # the points work without it
            print("right-size peaks error:", repr(exc), flush=True)

    def _db(self) -> sqlite3.Connection:
        db: sqlite3.Connection | None = getattr(self._local, "db", None)
        if db is None:
            db = sqlite3.connect(self.path, timeout=10, isolation_level=None, check_same_thread=False)
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=NORMAL")
            db.execute("PRAGMA busy_timeout=10000")
            self._local.db = db
            self._connections.append(db)
        return db

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        db = self._db()
        db.execute("BEGIN IMMEDIATE")
        try:
            yield db
            db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:  # a COMMIT that failed too: left open, no later write could begin
                db.execute("ROLLBACK")
            raise

    def close(self) -> None:
        for db in self._connections:
            db.close()
        self._connections.clear()
        self._local = threading.local()

    # ------------------------------------------------------------ writing

    def add(self, name: str, t: int, point: dict[str, Any]) -> None:
        """Keep one measurement in memory until the next write."""
        with self._lock:
            self._pending.append((name, int(t), {key: point.get(key) for key in SERIES}))
            if self._pending_since is None:
                self._pending_since = t

    def add_peak(self, name: str, service: str, limits: str, t: int, memory: float, cpu: float) -> None:
        """Count one measurement of a part of an instance (memory in bytes, processor in cores) in its hour's peaks,
        under the limits it ran with; written with the measurements."""
        key = (name, service, t - t % HOUR, limits)
        start = t - t % FIVE_MINUTES
        with self._lock:
            peak = self._peaks.setdefault(key, _Peak())
            peak.memory, peak.cpu = max(peak.memory, memory), max(peak.cpu, cpu)
            five = self._five.get((name, service))
            if five is None or five.start != start or five.key != key:
                if five is not None and five.last - five.first >= _WHOLE_SECONDS:
                    ended = self._peaks.setdefault(five.key, _Peak())
                    average = five.total / five.count
                    ended.minutes += FIVE_MINUTES // 60
                    ended.busy = average if ended.busy is None else max(ended.busy, average)
                five = self._five[(name, service)] = _FiveMinutes(key, start, t, t)
            five.last = t
            five.count += 1
            five.total += cpu

    def maybe_flush(self, now: float) -> bool:
        """Write the measurements waiting in memory once the oldest has waited METRICS_WRITE_SECONDS."""
        since = self._pending_since
        if since is None or now - since < int(settings.metrics_write_seconds):
            return False
        self.flush(now)
        return True

    def flush(self, now: float) -> None:
        """Write the waiting measurements, bring the 5-minute and hourly points they fall in up to date, and remove
        the points no longer kept: one transaction."""
        with self._lock:
            pending, self._pending, self._pending_since = self._pending, [], None
            peaks, self._peaks = self._peaks, {}
        marks = ", ".join("?" for _ in SERIES)
        with self._transaction() as db:
            db.executemany(
                f"INSERT OR REPLACE INTO points (instance, step, t, samples, {_COLUMNS}) VALUES (?, 0, ?, 1, {marks})",
                [(name, t, *(point[key] for key in SERIES)) for name, t, point in pending],
            )
            touched = {(name, t - t % FIVE_MINUTES) for name, t, _ in pending}
            for name, start in touched:
                self._roll_up(db, name, RAW, FIVE_MINUTES, start)
            for name, start in {(name, start - start % HOUR) for name, start in touched}:
                self._roll_up(db, name, FIVE_MINUTES, HOUR, start)
            for step in (RAW, FIVE_MINUTES, HOUR):
                db.execute("DELETE FROM points WHERE step = ? AND t + step <= ?", (step, now - _kept_seconds(step)))
        self._write_peaks(peaks, now)

    def _write_peaks(self, peaks: dict[tuple[str, str, int, str], _Peak], now: float) -> None:
        """Write the waiting peaks and remove those older than RIGHT_SIZE_PERIOD_DAYS, or all of them while
        RIGHT_SIZE_ADVICE is off. After the points and in a transaction of its own: an error is logged, and costs
        these peaks but never a point."""
        if not settings.right_size_advice:
            with self._lock:
                self._five.clear()
            peaks = {}
        try:
            with self._transaction() as db:
                db.executemany(
                    "INSERT INTO peaks (instance, service, t, limits, minutes, memory_bytes, cpu_cores, "
                    "cpu_busy_cores) VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO UPDATE SET "
                    "minutes = minutes + excluded.minutes, "
                    "memory_bytes = MAX(memory_bytes, excluded.memory_bytes), "
                    "cpu_cores = MAX(cpu_cores, excluded.cpu_cores), "
                    "cpu_busy_cores = COALESCE(MAX(cpu_busy_cores, excluded.cpu_busy_cores), cpu_busy_cores, "
                    "excluded.cpu_busy_cores)",
                    [(*key, peak.minutes, peak.memory, peak.cpu, peak.busy) for key, peak in peaks.items()],
                )
                if settings.right_size_advice:
                    db.execute("DELETE FROM peaks WHERE t + ? <= ?", (HOUR, now - peaks_kept_seconds()))
                else:
                    db.execute("DELETE FROM peaks")
        except sqlite3.Error as exc:
            print("right-size peaks error:", repr(exc), flush=True)

    def _forget_peaks(self, names: Iterable[str]) -> None:
        try:
            with self._transaction() as db:
                db.executemany("DELETE FROM peaks WHERE instance = ?", [(name,) for name in names])
        except sqlite3.Error as exc:
            print("right-size peaks error:", repr(exc), flush=True)

    @staticmethod
    def _roll_up(db: sqlite3.Connection, name: str, source: int, step: int, start: int) -> None:
        """The point of kind `step` starting at `start`, from the points of kind `source` in it: each figure is
        the average weighed by measurements, leaving out the empty ones (no requests: no response time)."""
        averages = ", ".join(
            f"SUM({key} * samples) / SUM(CASE WHEN {key} IS NULL THEN NULL ELSE samples END)" for key in SERIES
        )
        db.execute(
            f"INSERT OR REPLACE INTO points (instance, step, t, samples, {_COLUMNS}) "
            f"SELECT ?, ?, ?, SUM(samples), {averages} FROM points "
            "WHERE instance = ? AND step = ? AND t >= ? AND t < ? HAVING COUNT(*) > 0",
            (name, step, start, name, source, start, start + step),
        )

    def forget(self, name: str) -> None:
        """Delete an instance's points, written or waiting."""
        with self._lock:
            self._pending = [entry for entry in self._pending if entry[0] != name]
            if not self._pending:
                self._pending_since = None
            self._peaks = {key: peak for key, peak in self._peaks.items() if key[0] != name}
            self._five = {key: five for key, five in self._five.items() if key[0] != name}
        with self._transaction() as db:
            db.execute("DELETE FROM points WHERE instance = ?", (name,))
        self._forget_peaks([name])

    def forget_all_but(self, names: Iterable[str]) -> None:
        """Delete the points of every instance not named (deleted while the panel was stopped)."""
        kept = set(names)
        for (name,) in self._db().execute("SELECT DISTINCT instance FROM points").fetchall():
            if name not in kept:
                self.forget(name)
        try:
            measured = {name for (name,) in self._db().execute("SELECT DISTINCT instance FROM peaks").fetchall()}
        except sqlite3.Error as exc:
            print("right-size peaks error:", repr(exc), flush=True)
        else:
            self._forget_peaks(measured - kept)

    # ------------------------------------------------------------ reading

    def count(self, name: str, step: int) -> int:
        """How many points of a kind an instance has on disk."""
        row = self._db().execute("SELECT COUNT(*) FROM points WHERE instance = ? AND step = ?", (name, step))
        return int(row.fetchone()[0])

    def _points(self, name: str, step: int, since: float) -> list[dict[str, Any]]:
        rows = self._db().execute(
            f"SELECT t, {_COLUMNS} FROM points WHERE instance = ? AND step = ? AND t + ? >= ? ORDER BY t",
            (name, step, step, since),
        )
        found = [dict(zip(("t", *SERIES), row, strict=True)) for row in rows]
        if step == RAW:  # with those not written yet
            with self._lock:
                waiting = [{"t": t, **point} for n, t, point in self._pending if n == name and t >= since]
            written = {point["t"] for point in found}
            found = sorted(found + [p for p in waiting if p["t"] not in written], key=lambda p: p["t"])
        return found

    def peaks(self, name: str, since: float) -> list[dict[str, Any]]:
        """The hourly peaks of an instance from the hour of `since` on, oldest first, as last written."""
        rows = self._db().execute(
            f"SELECT {', '.join(_PEAK_COLUMNS)} FROM peaks WHERE instance = ? AND t + ? > ? "
            "ORDER BY t, limits, service",
            (name, HOUR, since),
        )
        return [dict(zip(_PEAK_COLUMNS, row, strict=True)) for row in rows]

    def recent(self, name: str, since: float) -> list[dict[str, Any]]:
        """Every measurement of an instance since `since`, oldest first (to fill memory again after a restart)."""
        return self._points(name, RAW, since)

    def instance_range(self, name: str, code: str, now: float) -> dict[str, Any]:
        """An instance's figures over one of RANGES, in columns, from the finest points kept for all of it:
        {"range", "seconds", "step_seconds", "available", "reason", "kept_days", "history": {"t": [...], ...}}.
        ValueError for a range that is not offered."""
        if code not in RANGES:
            raise ValueError(f"Unknown range {code!r}; choose one of {', '.join(RANGES)}.")
        seconds = RANGES[code]
        step = next((s for s in (RAW, FIVE_MINUTES) if seconds <= _kept_seconds(s)), HOUR)
        reason = _unavailable(seconds)
        points = [] if reason else self._points(name, step, now - seconds)
        gap = max(2 * step, RAW_GAP_SECONDS)
        shown: list[dict[str, Any]] = []
        for point in points:
            if shown and point["t"] - shown[-1]["t"] > gap:  # not measured then: one empty point breaks the line
                shown.append({"t": shown[-1]["t"] + (step or RAW_GAP_SECONDS), **dict.fromkeys(SERIES)})
            shown.append(point)
        return {
            "range": code,
            "seconds": seconds,
            "step_seconds": step or settings.metrics_interval_seconds,
            "available": reason is None,
            "reason": reason,
            "kept_days": int(settings.metrics_history_days),
            "history": {
                key: [p[key] if key == "t" or p[key] is None else round(p[key], 2) for p in shown]
                for key in ("t", *SERIES)
            },
        }


# ---------------------------------------------------------------- the panel's file

_FILE: HistoryFile | None = None
_OPEN = threading.Lock()


def path() -> Path:
    return Path(settings.manager_dir) / "metrics.db"


def history_file() -> HistoryFile:
    """The panel's history file, opened (and made) on first use."""
    global _FILE
    if _FILE is None:
        with _OPEN:
            if _FILE is None:
                _FILE = HistoryFile(path())
                atexit.register(flush)  # a clean stop writes what waits in memory
    return _FILE


def flush() -> None:
    """Write what waits in memory now (also when the process stops: an error is logged, never raised)."""
    if _FILE is not None:
        try:
            _FILE.flush(time.time())
        except Exception as exc:  # noqa: BLE001 - at most METRICS_WRITE_SECONDS of figures are lost
            print("metrics history error:", repr(exc), flush=True)
