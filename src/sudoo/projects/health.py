"""The project health score: one number from 0 to 100 and a colour per project and per production branch, the three
things to fix first, and its history.

Each production instance (one per production branch) is scored on those of these signals its framework has
(Framework.health_signals). Each gives 0 to 100 points, or None when the panel has nothing to measure it with (left
out of the score, never guessed). A signal the framework does not have is nowhere: not in the
score, the coverage, the fixes or the API:

    backups            the age of its newest backup: full points up to HEALTH_BACKUP_HOURS, none at four times as old
                       or with no backup at all
    restore_test       the last time production's data was proven to restore: a staging instance rebuilt from it
                       or made as a safe copy of it (STATE "rebuilt_from"/"rebuilt_at"; a backup alone proves
                       nothing). Full points up to
                       HEALTH_RESTORE_TEST_DAYS, none at three times as old or when there never was one
    code_checks        the branch's latest finished build and its tests: success 100, warning 60, failed 0
    errors             the share of requests answered with a 5xx error over the last hour (the gateway's metrics):
                       100 at 0 %, none from HEALTH_ERROR_PERCENT
    response_time      the average response time over the last hour: full points up to HEALTH_RESPONSE_MS, none at
                       four times as long
    growth             the storage quota (over it: 0; at its warning: 50) and the growth of the database and files over
                       a week, from this score's own history: full points up to HEALTH_GROWTH_PERCENT, none at five
                       times as much; the worse of the two
    certificate        the fewest days left on the certificates of the instance's own domains: full points from
                       HEALTH_CERTIFICATE_DAYS, none once expired
    odoo_version       the newest HEALTH_SUPPORTED_ODOO_VERSIONS versions of ODOO_VERSIONS are supported: the newer
                       ones 100, the oldest supported one 60, older ones 0
    updates            a failed update 0, a newer Odoo waiting for the instance 70, else 100
    scheduled_actions  scheduled actions Odoo marked as failing (ir_cron.failure_count, Odoo 17 and later): 25 points
                       less for each; read from the database at most every HEALTH_CACHE_MINUTES

The score is the average of the measured signals weighted by HEALTH_WEIGHT_<SIGNAL> (0 leaves a signal out); a
project's score is its worst production branch's. Colours: green from HEALTH_GREEN, amber from HEALTH_AMBER, red
below, grey without a score. The three things to fix first are the signals that lose the most weighted points.

History: collection "project_health", one document per project {"points": [{"at", "score", "branches": {branch:
score}, "instances": {instance: {"branch", "score"}}, "disk": {instance: bytes}}]}, a point every
HEALTH_RECORD_MINUTES at most (record(), from the background loop and when the score is read), HEALTH_HISTORY_DAYS
kept. The project list shows the last recorded point. "branches" has the worst score of each branch; points from before
"instances" was kept have only that. Whoever may not see an instance gets no score it is part of: seen() is what
everything that shows a point reads it with.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Collection, Mapping
from typing import Any

from sudoo import frameworks
from sudoo.config import settings
from sudoo.storage import Document, storage

COLLECTION = "project_health"
SIGNALS = (
    "backups", "restore_test", "code_checks", "errors", "response_time", "growth", "certificate", "odoo_version",
    "updates", "scheduled_actions",
)  # fmt: skip
BUILD_POINTS = {"success": 100, "warning": 60, "failed": 0}
FIXES_SHOWN = 3
GROWTH_DAYS = 7  # growth is measured over a week of the score's history
GROWTH_MIN_DAYS = 1  # and only from a point at least a day old
LOOP_SECONDS = 300

_lock = threading.Lock()
_crons: dict[str, tuple[float, int | None]] = {}  # instance -> (read at, failed scheduled actions)


# ---------------------------------------------------------------- points


def weight(key: str) -> int:
    return max(0, int(getattr(settings, f"health_weight_{key}")))


def _linear(value: float, full: float, zero: float) -> int:
    """100 up to `full`, 0 from `zero`, in a straight line between them."""
    if value <= full:
        return 100
    if value >= zero:
        return 0
    return round(100 * (zero - value) / (zero - full))


def _points(key: str, facts: Mapping[str, Any]) -> int | None:
    if key == "backups":
        age = facts.get("backup_age_hours")
        hours = float(settings.health_backup_hours)
        return 0 if age is None else _linear(float(age), hours, hours * 4)
    if key == "restore_test":
        age = facts.get("restore_age_days")
        days = float(settings.health_restore_test_days)
        return 0 if age is None else _linear(float(age), days, days * 3)
    if key == "code_checks":
        return BUILD_POINTS.get(str(facts.get("build_status")))
    if key == "errors":
        rate = facts.get("error_percent")
        return None if rate is None else _linear(float(rate), 0, float(settings.health_error_percent))
    if key == "response_time":
        found = facts.get("response_ms")
        limit = float(settings.health_response_ms)
        return None if found is None else _linear(float(found), limit, limit * 4)
    if key == "growth":
        parts = []
        level = facts.get("disk_level")
        if level in ("ok", "warning", "over"):
            parts.append({"ok": 100, "warning": 50, "over": 0}[str(level)])
        grown = facts.get("growth_percent")
        if grown is not None:
            limit = float(settings.health_growth_percent)
            parts.append(_linear(float(grown), limit, limit * 5))
        return min(parts) if parts else None
    if key == "certificate":
        left = facts.get("certificate_days")
        return None if left is None else _linear(-float(left), -float(settings.health_certificate_days), 0)
    if key == "odoo_version":
        major, latest = facts.get("odoo_major"), facts.get("latest_major")
        if not major or not latest:
            return None
        behind = int(latest) - int(major)
        supported = int(settings.health_supported_odoo_versions)
        return 100 if behind < supported - 1 else 60 if behind == supported - 1 else 0
    if key == "updates":
        if facts.get("update_failed"):
            return 0
        return 70 if facts.get("newer_odoo") else 100
    if key == "scheduled_actions":
        failed = facts.get("failed_crons")
        return None if failed is None else max(0, 100 - 25 * int(failed))
    raise KeyError(key)


VALUES = {
    "backups": "backup_age_hours", "restore_test": "restore_age_days", "code_checks": "build_status",
    "errors": "error_percent", "response_time": "response_ms", "growth": "growth_percent",
    "certificate": "certificate_days", "odoo_version": "odoo_major", "updates": "newer_odoo",
    "scheduled_actions": "failed_crons",
}  # fmt: skip


def signals_of(framework_id: str) -> tuple[str, ...]:
    """The signals an instance of this framework can have, in the order of SIGNALS; none when this panel does not have
    the framework: nothing can be said about such an instance."""
    try:
        has = frameworks.named(framework_id).health_signals
    except frameworks.UnknownFramework:
        return ()
    return tuple(key for key in SIGNALS if key in has)


def signals(facts: Mapping[str, Any], having: Collection[str] = SIGNALS) -> list[dict[str, Any]]:
    """The signals `having` of an instance's facts: {"key", "score" (0-100 or None), "value" (the fact it is read from),
    "weight", "action" (where it is fixed: the web app's place for that signal)}."""
    found = []
    for key in having:
        value = facts.get(VALUES[key])
        if key == "growth" and facts.get("disk_level") in ("warning", "over"):
            value = facts.get("disk_level")
        if key == "updates" and facts.get("update_failed"):
            value = "failed"
        found.append({"key": key, "score": _points(key, facts), "value": value, "weight": weight(key), "action": key})
    return found


def score(found: list[dict[str, Any]]) -> int | None:
    """The weighted average of the measured signals; None when nothing with a weight was measured."""
    measured = [(weight(s["key"]), s["score"]) for s in found if s["score"] is not None and weight(s["key"]) > 0]
    total = sum(w for w, _ in measured)
    return round(sum(w * s for w, s in measured) / total) if total else None


def coverage(found: list[dict[str, Any]]) -> int:
    """The share of the weights that was measured, in percent."""
    total = sum(weight(s["key"]) for s in found)
    measured = sum(weight(s["key"]) for s in found if s["score"] is not None)
    return round(100 * measured / total) if total else 0


def colour(value: int | None) -> str:
    if value is None:
        return "grey"
    if value >= int(settings.health_green):
        return "green"
    return "amber" if value >= int(settings.health_amber) else "red"


def top_fixes(branches: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The FIXES_SHOWN signals that lose the most weighted points, over every branch."""
    lost = []
    for branch in branches:
        for found in branch["signals"]:
            if found["score"] is None or found["score"] >= 100 or weight(found["key"]) == 0:
                continue
            points = weight(found["key"]) * (100 - found["score"])
            lost.append((points, {"branch": branch["branch"], "instance": branch["instance"], **found}))
    lost.sort(key=lambda item: -item[0])
    return [fix for _, fix in lost[:FIXES_SHOWN]]


# ---------------------------------------------------------------- the facts


def production_instances(project_id: str) -> list[tuple[str, str]]:
    from sudoo.status import checks

    return checks.production_instances(project_id)


def _average(values: list[Any]) -> float | None:
    found = [float(v) for v in values if v is not None]
    return round(sum(found) / len(found), 2) if found else None


def _major(version: str) -> int:
    try:
        return int(str(version).split(".")[0])
    except ValueError:
        return 0


def _failed_crons(name: str, now: float) -> int | None:
    """Scheduled actions Odoo marks as failing, read from the instance's database (cached HEALTH_CACHE_MINUTES)."""
    with _lock:
        cached = _crons.get(name)
    if cached and now - cached[0] < int(settings.health_cache_minutes) * 60:
        return cached[1]
    from sudoo import engines
    from sudoo.core.shell import capture
    from sudoo.instances import monitor, odoo, store

    found: int | None = None
    try:
        if monitor.status(name) == "online":
            database = odoo.databases(name)[0]
            sql = (
                "SELECT count(*) FROM ir_cron WHERE active AND failure_count > 0"
                if _major(store.read_env(name).get("ODOO_VERSION", "")) >= 17
                else ""
            )
            if sql:
                out = capture(engines.of(name).exec_cmd(name, "db", "psql", "-U", "odoo", "-d", database, "-tAc", sql))
                found = int(out) if out.strip().isdigit() else None
    except Exception:  # noqa: BLE001 - not measured
        found = None
    with _lock:
        _crons[name] = (now, found)
    return found


def _restore_age(name: str, now: float) -> float | None:
    from sudoo.core.state import STATE
    from sudoo.instances import store

    times = []
    for other in store.names():
        state = STATE.get(other)
        if state.get("rebuilt_from") == name and state.get("rebuilt_at"):
            times.append(float(state["rebuilt_at"]))
    return round((now - max(times)) / 86400, 2) if times else None


def _build_status(project_id: str, branch: str) -> str | None:
    from sudoo.projects import builds

    for entry in builds.history(project_id, branch):
        if entry.get("type") == "build" and entry.get("status") in BUILD_POINTS:
            return str(entry["status"])
        if entry.get("type") == "build" and entry.get("status") == "dropped":
            return "success"  # replaced by a newer build of the instance after it had succeeded
    return None


def _growth(project_id: str, name: str, total: int | None, now: float) -> float | None:
    if not total:
        return None
    older = [p for p in history(project_id) if now - float(p["at"]) >= GROWTH_MIN_DAYS * 86400]
    if not older:
        return None
    week = min(older, key=lambda p: abs(now - float(p["at"]) - GROWTH_DAYS * 86400))
    before = (week.get("disk") or {}).get(name)
    if not before:
        return None
    days = max(GROWTH_MIN_DAYS, (now - float(week["at"])) / 86400)
    return round(100 * (total - float(before)) / float(before) * GROWTH_DAYS / days, 2)


def facts(name: str, now: float | None = None) -> dict[str, Any]:
    """What the signals of production instance `name` are read from."""
    from sudoo.core.state import STATE
    from sudoo.instances import backups, custom_domains, disk_use, metrics, odoo_updates, store

    now = time.time() if now is None else now
    env = store.read_env(name)
    project_id = env.get("PROJECT", "")
    from sudoo import projects

    branch = projects.branch_of(name)
    newest = next(iter(backups.own_backups(name)), None)
    recent = metrics.instance_history(name, 60)
    storage_use = disk_use.usage(name)
    certificates = [
        float(expires)
        for d in custom_domains.for_instance(name)
        if (expires := (d.get("certificate") or {}).get("expires_at"))
    ]
    state = STATE.get(name)
    try:
        newer = odoo_updates.newer_ref(name) is not None
    except Exception:  # noqa: BLE001 - not known
        newer = False
    versions = [_major(v) for v in str(settings.odoo_versions).split(",") if v.strip()]
    return {
        "backup_age_hours": round((now - float(newest["created"])) / 3600, 2) if newest else None,
        "restore_age_days": _restore_age(name, now),
        "build_status": _build_status(project_id, branch) if project_id and branch else None,
        "error_percent": _average(recent.get("error_rate_percent") or []),
        "response_ms": _average(recent.get("response_ms_avg") or []),
        "disk_level": storage_use.get("level"),
        "disk_bytes": storage_use.get("total_bytes"),
        "growth_percent": _growth(project_id, name, storage_use.get("total_bytes"), now),
        "certificate_days": round((min(certificates) - now) / 86400, 1) if certificates else None,
        "odoo_major": _major(env.get("ODOO_VERSION", "")) or None,
        "latest_major": max(versions) if versions else None,
        "update_failed": bool(state.get("update_failed") or state.get("odoo_update_failed")),
        "newer_odoo": newer,
        "failed_crons": _failed_crons(name, now) if "scheduled_actions" in signals_of(frameworks.id_of(env)) else None,
    }


# ---------------------------------------------------------------- a project


def evaluate(project: Mapping[str, Any], now: float | None = None) -> dict[str, Any]:
    """{"score", "colour", "coverage", "branches": [{"branch", "instance", "score", "colour", "coverage",
    "signals"}], "fixes", "disk": {instance: bytes}}: every production branch of the project, worst first."""
    from sudoo.instances import store

    branches: list[dict[str, Any]] = []
    disk: dict[str, int] = {}
    for name, branch in production_instances(str(project["id"])):
        found = facts(name, now)
        listed = signals(found, signals_of(frameworks.id_of(store.read_env(name))))
        value = score(listed)
        if found.get("disk_bytes"):
            disk[name] = int(found["disk_bytes"])
        branches.append({"branch": branch, "instance": name, "score": value, "colour": colour(value),
                         "coverage": coverage(listed), "signals": listed})  # fmt: skip
    branches.sort(key=lambda b: (b["score"] is None, b["score"] if b["score"] is not None else 0))
    scored = [int(b["score"]) for b in branches if b["score"] is not None]
    value = min(scored) if scored else None
    return {
        "score": value,
        "colour": colour(value),
        "coverage": min((int(b["coverage"]) for b in branches), default=0),
        "branches": branches,
        "fixes": top_fixes(branches),
        "disk": disk,
    }


def history(project_id: str) -> list[Document]:
    return list((storage().get(COLLECTION, project_id) or {}).get("points") or [])


def latest(project_id: str) -> Document | None:
    points = history(project_id)
    return points[-1] if points else None


Shows = Callable[[str | None, str], bool]
"""Whether somebody may see a production instance's score: its name (None in a point that does not say which) and its
branch."""


def shown_to(user: Mapping[str, Any], project: Mapping[str, Any]) -> Shows:
    from sudoo.instances import store

    from . import access

    def shows(instance: str | None, branch: str) -> bool:
        if not access.sees_branch(user, project, branch):
            return False
        if instance is not None and store.exists(instance):
            return access.sees_instance(user, instance)
        return not user.get(
            "support"
        )  # support may be let into single instances only, and this one cannot be asked for

    return shows


def seen(point: Mapping[str, Any], shows: Shows | None = None) -> tuple[bool, int | None]:
    """(whether anything of `point` is for the caller, the worst score of the instances they see). Without `shows`
    everything is."""
    if point.get("instances") is not None:
        parts = [(name, str(one["branch"]), one["score"]) for name, one in point["instances"].items()]
    else:
        parts = [(None, branch, value) for branch, value in (point.get("branches") or {}).items()]
    visible = parts if shows is None else [part for part in parts if shows(part[0], part[1])]
    if len(visible) == len(parts):
        return True, point["score"]
    scored = [int(value) for _, _, value in visible if value is not None]
    return bool(visible), min(scored) if scored else None


def record(project: Mapping[str, Any], now: float | None = None) -> dict[str, Any]:
    """Evaluate the project and keep a point of its history when the last one is HEALTH_RECORD_MINUTES old."""
    now = time.time() if now is None else now
    found = evaluate(project, now)
    point = {
        "at": now,
        "score": found["score"],
        # the worst come first, and stay: several instances may have the same branch, or none
        "branches": {b["branch"]: b["score"] for b in reversed(found["branches"])},
        "instances": {b["instance"]: {"branch": b["branch"], "score": b["score"]} for b in found["branches"]},
        "disk": found["disk"],
    }
    keep_from = now - int(settings.health_history_days) * 86400
    every = int(settings.health_record_minutes) * 60

    def apply(doc: Document | None) -> Document:
        points = [p for p in ((doc or {}).get("points") or []) if float(p["at"]) >= keep_from]
        if not points or now - float(points[-1]["at"]) >= every:
            points.append(point)
        return {"project": project["id"], "points": points}

    storage().change(COLLECTION, str(project["id"]), apply)
    return found


def forget(project_id: str) -> None:
    storage().delete(COLLECTION, project_id)


def record_all(now: float | None = None) -> int:
    """Record every project's score (the background loop); returns how many were recorded."""
    from sudoo import projects

    if not settings.health_score:
        return 0
    done = 0
    for project in projects.all_projects():
        last = latest(str(project["id"]))
        moment = time.time() if now is None else now
        if last and moment - float(last["at"]) < int(settings.health_record_minutes) * 60:
            continue
        try:
            record(project, now)
            done += 1
        except Exception as error:  # noqa: BLE001 - the others go on
            print(f"health: {project['id']}: {error!r}", flush=True)
    return done


def record_forever() -> None:  # pragma: no cover - the loop around record_all()
    while True:
        time.sleep(LOOP_SECONDS)
        try:
            record_all()
        except Exception as error:  # noqa: BLE001 - the loop goes on
            print(f"health: {error!r}", flush=True)


def summary(project_id: str, shows: Shows | None = None) -> dict[str, Any] | None:
    """What the project list shows: the last recorded score and its colour, or None (off, never recorded). With
    `shows`, the score is that of the worst production instance they see."""
    if not settings.health_score:
        return None
    last = latest(project_id)
    if last is None:
        return None
    _, value = seen(last, shows)
    return {"score": value, "colour": colour(value)}
