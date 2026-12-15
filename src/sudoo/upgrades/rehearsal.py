"""Upgrade rehearsals: one click copies production into a temporary instance, upgrades the copy to the next Odoo
version with the existing upgrade flow (the same copy and method as an upgrade's test, upgrades/run.py), installs
and tests the modules there, and writes a report to send to the client. Nothing in production changes: production is
only read (a backup of kind staging-copy, its installed modules and its database's size).

The rehearsal's job (run) creates the temporary instance through operations.create with plan["upgrade"] (copy,
upgrade, neutralise, start), then reads, on the copy:

    modules     each module installed in production: "ok" when installed after the upgrade, "failed" when the upgrade
                left it to upgrade, install or remove, "missing" when the new version does not have it (not
                installed, or uninstallable), "not_ported" when installed but the pre-check found the repository's
                upgrade branch does not have it ported (its manifest's version is of the earlier series)
    tests       the tests of the repository's installed modules (UPGRADE_REHEARSAL_RUN_TESTS; parsed like a build's,
                projects/testing.py)
    log         Odoo's ERROR and CRITICAL lines of the whole job, cleaned like "Why it failed" (core/failure.py)
    timings     how long each step took
    database    the size of production's database and of the upgraded copy, and the change in percent

A rehearsal that fails still gets its report (status "failed", the error and the log's errors); its instance is
removed as any failed creation. The panel takes no screenshots (no browser runs on the server): the report says so.
The temporary instance is deleted after UPGRADE_REHEARSAL_KEEP_DAYS (its lifetime, instances/expiry.py); the
report is kept, at most UPGRADE_REHEARSALS_KEPT per instance (collection "upgrade_rehearsals", key: the rehearsal's
id). render_html() makes the report a self-contained page to download and send (printed to PDF from the browser).
"""

from __future__ import annotations

import html
import re
import time
import uuid
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from sudoo.config import settings
from sudoo.core.jobs import Job, JobError
from sudoo.storage import Document, storage

COLLECTION = "upgrade_rehearsals"
ID_RE = re.compile(r"^[0-9a-f]{12}$")
FAILED_STATES = ("to upgrade", "to install", "to remove")
LOG_LINES_KEPT = 50
_ODOO_LINE = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d+ \d+ (WARNING|ERROR|CRITICAL) \S+ (\S+): ?(.*)$")


# ---------------------------------------------------------------- the stored rehearsals


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def get(rehearsal_id: str) -> Document | None:
    return storage().get(COLLECTION, rehearsal_id) if ID_RE.match(rehearsal_id or "") else None


def listed(source: str) -> list[Document]:
    """The rehearsals of instance `source`, newest first."""
    found = [d for d in storage().all(COLLECTION).values() if d.get("source") == source]
    return sorted(found, key=lambda d: (-float(d.get("started_at") or 0), str(d.get("id"))))


def remember_start(
    source: str, target: str, method: str, instance: str, user: str, job: str, rehearsal_id: str | None = None
) -> Document:
    """Record a rehearsal that starts; the oldest beyond UPGRADE_REHEARSALS_KEPT of the instance are forgotten."""
    found_id = rehearsal_id or new_id()
    newest = max((float(d.get("started_at") or 0) for d in listed(source)), default=0.0)
    doc: Document = {
        "id": found_id, "source": source, "target": target, "method": method, "instance": instance,
        "by": user, "job": job, "state": "running",
        # strictly newer than the rehearsals already kept, even within the same clock tick
        "started_at": max(time.time(), newest + 0.001), "finished_at": None, "report": None,
    }  # fmt: skip
    storage().put(COLLECTION, found_id, doc)
    for old in listed(source)[max(1, int(settings.upgrade_rehearsals_kept)) :]:
        storage().delete(COLLECTION, str(old["id"]))
    return doc


def finish(rehearsal_id: str, report: Mapping[str, Any]) -> None:
    def apply(found: Document | None) -> Document | None:
        if found is None:
            return None
        state = "done" if report.get("status") == "success" else "failed"
        return {**found, "state": state, "finished_at": time.time(), "report": dict(report)}

    storage().change(COLLECTION, rehearsal_id, apply)


# ---------------------------------------------------------------- the report


def modules_report(
    installed_before: set[str], states_after: Mapping[str, str], precheck: Mapping[str, Any]
) -> dict[str, Any]:
    """Every module installed in production, as it is after the upgrade; only those that are not "ok" are listed."""
    not_ported = {str(m["name"]) for m in precheck.get("modules") or [] if m.get("status") != "ready"}
    counts = {"checked": len(installed_before), "ok": 0, "failed": 0, "missing": 0, "not_ported": 0}
    modules = []
    for name in sorted(installed_before):
        state = states_after.get(name)
        if state == "installed":
            status = "not_ported" if name in not_ported else "ok"
        elif state in FAILED_STATES:
            status = "failed"
        else:
            status = "missing"
        counts[status] += 1
        if status != "ok":
            modules.append({"name": name, "status": status})
    return {"modules": modules, "counts": counts}


def timings(steps: list[Mapping[str, Any]], finished: float) -> list[dict[str, Any]]:
    found = []
    for i, step in enumerate(steps):
        end = float(steps[i + 1]["started"]) if i + 1 < len(steps) else finished
        found.append({"step": str(step["title"]), "seconds": max(0, round(end - float(step["started"])))})
    return found


def log_errors(log: str) -> dict[str, Any]:
    """Odoo's warnings and errors in the job's log: the counts, and the ERROR and CRITICAL lines, cleaned."""
    from sudoo.core.failure import clean

    warnings = errors = 0
    lines: list[str] = []
    for line in log.splitlines():
        found = _ODOO_LINE.match(line.strip())
        if not found:
            continue
        if found[1] == "WARNING":
            warnings += 1
            continue
        errors += 1
        if len(lines) < LOG_LINES_KEPT:
            lines.append(clean(f"{found[1]} {found[2]}: {found[3]}"))
    return {"errors": errors, "warnings": warnings, "lines": lines}


def verdict(report: Mapping[str, Any]) -> str:
    """failed (the rehearsal did not finish), problems (something to fix first) or ready."""
    if report.get("status") != "success":
        return "failed"
    counts = (report.get("modules") or {}).get("counts") or {}
    tests = report.get("tests") or {}
    problems = (
        any(counts.get(k) for k in ("failed", "missing", "not_ported"))
        or tests.get("status") in ("failed", "error")
        or (report.get("log") or {}).get("errors")
    )
    return "problems" if problems else "ready"


def build_report(
    *,
    source: str,
    target: str,
    from_version: str,
    method: str,
    status: str,
    error: str | None,
    steps: list[Mapping[str, Any]],
    finished: float,
    log: str,
    size_before: int | None,
    size_after: int | None,
    modules: Mapping[str, Any],
    tests: Mapping[str, Any] | None,
    started: float,
) -> dict[str, Any]:
    change = round(100 * (size_after - size_before) / size_before, 1) if size_before and size_after else None
    report: dict[str, Any] = {
        "source": source,
        "from_version": from_version,
        "target": target,
        "method": method,
        "status": status,
        "error": error,
        "started_at": started,
        "finished_at": finished,
        "duration_seconds": max(0, round(finished - started)),
        "timings": timings(steps, finished),
        "log": log_errors(log),
        "database": {"size_before": size_before, "size_after": size_after, "change_percent": change},
        "modules": dict(modules),
        "tests": dict(tests) if tests else None,
        "screenshots": [],
    }
    report["verdict"] = verdict(report)
    return report


def _size(value: Any) -> str:
    if not value:
        return "—"
    number = float(value)
    for unit in ("B", "KB", "MB", "GB"):
        if number < 1024 or unit == "GB":
            return f"{number:.1f} {unit}" if unit != "B" else f"{int(number)} B"
        number /= 1024
    return "—"


def _when(value: Any) -> str:
    if not value:
        return "—"
    return datetime.fromtimestamp(float(value), settings.zone).strftime("%Y-%m-%d %H:%M")


VERDICT_TEXT = {
    "ready": "Ready: the upgrade went through and nothing needs fixing first.",
    "problems": "Possible with work: the upgrade went through, and the points below need fixing first.",
    "failed": "Not possible yet: the upgrade did not go through.",
}
STATUS_TEXT = {
    "failed": "Fails after the upgrade",
    "missing": "Missing in the new version",
    "not_ported": "Not ported to the new version",
}


def render_html(report: Mapping[str, Any], panel_name: str = "Sudoo.sh") -> str:
    """The report as one self-contained HTML page (no outside file is loaded), to download and send."""
    e = html.escape
    database = report.get("database") or {}
    change = database.get("change_percent")
    modules = report.get("modules") or {}
    counts = modules.get("counts") or {}
    tests = report.get("tests")
    log = report.get("log") or {}
    rows = (
        "".join(
            f"<tr><td><code>{e(str(m['name']))}</code></td><td>{e(STATUS_TEXT.get(str(m['status']), str(m['status'])))}"
            "</td></tr>"
            for m in modules.get("modules") or []
        )
        or '<tr><td colspan="2">Every installed module is installed after the upgrade.</td></tr>'
    )
    steps = "".join(
        f"<tr><td>{e(str(t['step']))}</td><td>{int(t['seconds']) // 60} min {int(t['seconds']) % 60} s</td></tr>"
        for t in report.get("timings") or []
    )
    lines = "\n".join(e(str(line)) for line in log.get("lines") or []) or "No errors in Odoo's log."
    tests_text = e(str(tests.get("result") or tests.get("status"))) if tests else "The modules' tests were not run."
    error = f"<p class='bad'><b>Error:</b> {e(str(report['error']))}</p>" if report.get("error") else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Upgrade rehearsal: {e(str(report.get('source')))} to Odoo {e(str(report.get('target')))}</title>
<style>
body{{font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;color:#1d1d1f;background:#fff;max-width:900px;
margin:32px auto;padding:0 16px}}h1{{font-size:26px;margin:0 0 4px}}h2{{font-size:18px;margin:28px 0 8px}}
table{{border-collapse:collapse;width:100%}}td,th{{border-bottom:1px solid #ddd;padding:6px 8px;text-align:left;
vertical-align:top}}pre{{background:#f5f5f7;padding:12px;white-space:pre-wrap;font-size:12px;border-radius:8px}}
.muted{{color:#6e6e73}}.verdict{{padding:12px 16px;border-radius:10px;background:#f5f5f7;font-weight:600}}
.bad{{color:#b3261e}}@media print{{body{{margin:0}}}}
</style></head><body>
<p class="muted">{e(panel_name)} · Upgrade rehearsal</p>
<h1>{e(str(report.get('source')))}: Odoo {e(str(report.get('from_version')))} to Odoo {e(str(report.get('target')))}</h1>
<p class="muted">Rehearsed on {_when(report.get('started_at'))}, in {int(report.get('duration_seconds') or 0) // 60}
minutes, with {e("Odoo's upgrade service" if report.get('method') == 'enterprise' else 'OpenUpgrade')}, on a
temporary copy of the database. Nothing in production was changed.</p>
<p class="verdict">{e(VERDICT_TEXT.get(str(report.get('verdict')), ''))}</p>{error}
<h2>Modules</h2>
<p>{int(counts.get('checked') or 0)} modules installed; {int(counts.get('ok') or 0)} ready,
{int(counts.get('failed') or 0)} fail, {int(counts.get('missing') or 0)} missing,
{int(counts.get('not_ported') or 0)} not ported.</p>
<table><thead><tr><th>Module</th><th>After the upgrade</th></tr></thead><tbody>{rows}</tbody></table>
<h2>Tests</h2><p>{tests_text}</p>
<h2>Database size</h2>
<p>Before: {_size(database.get('size_before'))}. After: {_size(database.get('size_after'))}{
    f" ({change:+.1f}%)" if change is not None else ""}.</p>
<h2>Errors in Odoo's log</h2>
<p>{int(log.get('errors') or 0)} errors and {int(log.get('warnings') or 0)} warnings.</p><pre>{lines}</pre>
<h2>Timings</h2><table><tbody>{steps}</tbody></table>
<h2>Screenshots</h2><p class="muted">Not taken: the panel does not run a browser. Open the rehearsal's instance
while it exists to look at the key pages.</p>
</body></html>
"""


# ---------------------------------------------------------------- the job


def _database_size(name: str) -> int | None:
    from sudoo import engines
    from sudoo.core.shell import capture
    from sudoo.instances import odoo

    try:
        database = odoo.databases(name)[0]
        out = capture(engines.of(name).exec_cmd(name, "db", "psql", "-U", "odoo", "-d", database, "-tAc",
                                                "SELECT pg_database_size(current_database())"))  # fmt: skip
    except Exception:  # noqa: BLE001 - not known
        return None
    return int(out) if out.strip().isdigit() else None


def _module_states(name: str, database: str) -> dict[str, str]:
    from sudoo import engines
    from sudoo.core.shell import capture

    sql = "SELECT name || '|' || state FROM ir_module_module"
    out = capture(engines.of(name).exec_cmd(name, "db", "psql", "-U", "odoo", "-d", database, "-tAc", sql))
    return dict(line.strip().split("|", 1) for line in out.splitlines() if "|" in line)


def _run_tests(job: Job, name: str, database: str, target: str) -> dict[str, Any]:
    from sudoo.instances import backups, odoo, operations, store
    from sudoo.instances.store import compose
    from sudoo.projects import testing
    from sudoo.repos.gitrepo import own_modules

    job.step("Testing the modules on the upgraded copy")
    modules = sorted(set(own_modules(store.addons_dir(name))) & backups.installed_modules(name, database))
    if not modules:
        return {"status": "success", "result": "No module of the repository is installed: no tests to run.",
                "tests": 0, "failed": 0, "errors": 0, "warnings": 0}  # fmt: skip
    minutes = int(settings.project_test_timeout_minutes)
    job.run(compose(name, "stop", "odoo"), timeout=300)
    start, code, timed_out = len(job.log), 0, False
    try:
        code = job.run_unchecked(
            odoo.run_cmd(name, *testing.command_args(target, "selection", "", modules, database)), timeout=minutes * 60
        )
    except JobError:
        timed_out = True
    found = testing.parse_log("".join(job.log[start:]), code, timed_out, minutes)
    operations._start_odoo(job, name)
    return {key: found.get(key) for key in ("status", "result", "tests", "failed", "errors", "warnings", "modules")}


def run(job: Job, plan: dict[str, Any]) -> None:
    """The rehearsal's job: the temporary instance (copy, upgrade, start), then the report."""
    from sudoo.core import audit
    from sudoo.instances import backups, odoo, operations, store

    upgrade = plan["upgrade"]
    rehearsal_id, source, target = str(upgrade["rehearsal"]), str(upgrade["source"]), str(upgrade["target"])
    started = time.time()
    env = store.read_env(source)
    size_before = _database_size(source)
    try:
        installed_before = backups.installed_modules(source, odoo.databases(source)[0])
    except Exception:  # noqa: BLE001 - not known: every module of the copy is checked instead
        installed_before = set()
    status, error = "success", None
    try:
        operations.create(job, plan)
    except Exception as failed:  # noqa: BLE001 - the report says how it failed
        status, error = "failed", str(failed)[:500]
    finally:
        upgrade["code"] = None  # the subscription code is kept no longer than the job
    states: dict[str, str] = {}
    size_after: int | None = None
    tests: dict[str, Any] | None = None
    if status == "success":
        name = plan["name"]
        database = store.read_env(name)["DB_NAME"].split(",")[0]
        job.step("Reading the rehearsal's results")
        states = _module_states(name, database)
        size_after = _database_size(name)
        if not installed_before:
            installed_before = {m for m, state in states.items() if state != "uninstalled"}
        if settings.upgrade_rehearsal_run_tests:
            try:
                tests = _run_tests(job, name, database, target)
            except JobError as failed:
                tests = {"status": "error", "result": str(failed)[:300]}
    report = build_report(
        source=source, target=target, from_version=str(env.get("ODOO_VERSION") or ""), method=str(upgrade["method"]),
        status=status, error=error, steps=list(job.steps), finished=time.time(), log="".join(job.log),
        size_before=size_before, size_after=size_after,
        modules=modules_report(installed_before, states, plan.get("precheck") or precheck_of(source, target)),
        tests=tests, started=started,
    )  # fmt: skip
    finish(rehearsal_id, report)
    audit.record(job.user, None, f"upgrade rehearsal {report['verdict']}", source,
                 detail=f"to Odoo {target} on {plan['name']}")  # fmt: skip
    if status != "success":
        raise JobError(f"The rehearsal of the upgrade to Odoo {target} failed: {error}")
    job.note(f"Rehearsal of {source} on Odoo {target}: {VERDICT_TEXT[report['verdict']]} The report is on {source}'s "
             f"Upgrade tab; {plan['name']} is deleted after {settings.upgrade_rehearsal_keep_days} days.")  # fmt: skip


def precheck_of(source: str, target: str) -> dict[str, Any]:
    from sudoo import upgrades

    found = (upgrades.get(source) or {}).get("report") or {}
    return found if found.get("target") == target else {}
