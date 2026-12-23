"""Updates that need a module upgrade, with minimal downtime: "rehearse_then_hold".

A seamless update (instances/seamless.py) whose new code needs a module upgrade (repos/change_kind.py) goes on here
when the instance's upgrade mode is rehearse_then_hold (mode()); otherwise it falls back to the usual restart.

    1. Rehearsing   each database is copied while Odoo keeps serving (pg_dump into a new database, the filestore
                    copied with hard links when it can be), the copy is neutralised like a staging copy, and the
                    upgrade (-u of the changed modules) runs on it with the new code, its configuration and Python
                    requirements, in a one-off container of the candidate (engine.candidate_run_cmd). Its time is
                    measured; the copy is removed. A failure fails the build ("Why it failed"); nothing changed.
    2. Approval     a rehearsal longer than SEAMLESS_LONG_UPGRADE_MINUTES waits when the instance's long upgrade
                    action is "ask" (production by default): the instance's state "pending_upgrade" says "Ready to
                    apply (~N min)" until someone uses Apply now or Apply at (POST /instances/<name>/deploy/apply,
                    apply_pending, tick). Otherwise the upgrade goes on at once. The decision is in the audit log.
    3. Holding      the gateway holds new visits (the instance's state "deploy" has a "hold", which routes.json and
                    the panel's own gateway carry): they wait up to SEAMLESS_HOLD_SECONDS from the start of the hold
                    and reach Odoo as soon as it ends; after that they get the "Updating, back in about N minutes"
                    page (503, Retry-After). Open WebSockets reconnect and wait too; running requests get
                    SEAMLESS_DRAIN_SECONDS to finish, then Odoo stops.
    4. Upgrading    a fast snapshot (SEAMLESS_FAST_SNAPSHOT: CREATE DATABASE ... TEMPLATE of each database and a hard-
                    linked copy of its filestore; the usual before-update backup when it cannot be taken), the new
                    code swapped in, -u on the live databases, Odoo started and checked (login page of each database,
                    version_info, the WebSocket), and the hold released. The snapshot is then dropped: it lives in
                    the instance's own PostgreSQL; a fallback backup is kept by BACKUPS_KEEP_BEFORE_UPDATE.

A failure after the hold started puts everything back: the snapshot renamed back (or the backup restored), the
previous code and its Python requirements, the old Odoo started, the hold released; the build says why. The state
"deploy" ({"kind": "upgrade", "phase", "hold", "snapshot", "swapped", ...}) lets seamless.recover() settle an upgrade a
panel stop cut off: what was not upgraded yet starts again on the previous code; a started upgrade is put back from
its snapshot.

Modes: the build options "upgrade_mode" (server, rehearse_then_hold, restart) and "long_upgrade_action" (server, ask,
proceed) of the instance's branch or project, else SEAMLESS_UPGRADE_MODE_<STAGE> and SEAMLESS_LONG_UPGRADE_ACTION_<STAGE>.
The Kubernetes engine restarts, as for code-only updates (Engine.supports_seamless).
"""

from __future__ import annotations

import math
import shutil
import threading
import time
from typing import Any

from sudoo import engines
from sudoo.config import settings
from sudoo.core import audit, jobs
from sudoo.core.jobs import Job, JobError
from sudoo.core.state import STATE
from sudoo.instances import gateway, gateway_link, odoo, seamless, stages, store, undone_state
from sudoo.repos.gitrepo import changed_modules, snapshot

MODES = ("rehearse_then_hold", "restart")
ACTIONS = ("ask", "proceed")
CHECK_SECONDS = 30  # how often scheduled upgrades are looked at (tick)
_LINK_SCRIPT = (  # $1 the database's filestore, $2 the copy: hard links when they can be made, else a real copy
    'rm -rf "$2"; if [ -d "$1" ]; then cp -al "$1" "$2" 2>/dev/null || { rm -rf "$2"; cp -a "$1" "$2"; }; fi'
)
_DUMP_SCRIPT = (  # $1 the database, $2 the empty copy; a failing pg_dump fails the copy
    '(set -o pipefail) 2>/dev/null && set -o pipefail; pg_dump -U odoo --no-owner --no-privileges "$1" | '
    'psql -q -X -v ON_ERROR_STOP=1 -U odoo -d "$2"'
)
END_SESSIONS = (
    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '{db}' AND pid <> pg_backend_pid()"
)


# ---------------------------------------------------------------- which mode


def mode(name: str) -> tuple[str, str]:
    """("rehearse_then_hold" or "restart", where it comes from: "branch", "project" or "server")."""
    env = store.read_env(name)
    chosen = seamless._build_option(env, "upgrade_mode", MODES)
    if chosen is not None:
        return chosen
    value = str(getattr(settings, f"seamless_upgrade_mode_{stages.of(env)}", "restart"))
    return (value if value in MODES else "restart"), "server"


def long_action(name: str) -> tuple[str, str]:
    """("ask" or "proceed", where it comes from) for an upgrade whose rehearsal took longer than
    SEAMLESS_LONG_UPGRADE_MINUTES."""
    env = store.read_env(name)
    chosen = seamless._build_option(env, "long_upgrade_action", ACTIONS)
    if chosen is not None:
        return chosen
    value = str(getattr(settings, f"seamless_long_upgrade_action_{stages.of(env)}", "proceed"))
    return (value if value in ACTIONS else "proceed"), "server"


def pending(name: str) -> dict[str, Any] | None:
    """The upgrade rehearsed and waiting for Apply now or Apply at ({"target", "before", "modules",
    "estimate_seconds", "rehearsed_at", "job", "at", "by"}), or None."""
    found = STATE.get(name).get("pending_upgrade")
    return dict(found) if isinstance(found, dict) and found.get("target") else None


def waiting_for(job: Job, name: str, target: str) -> bool:
    """Whether `target` was rehearsed already and waits for approval: the update then says so and ends."""
    found = pending(name)
    if found is None or found["target"] != target:
        return False
    job.note(
        f"The upgrade to {target[:7]} was rehearsed and is ready to apply "
        f"(~{minutes_of(found['estimate_seconds'])} min): use Apply now or Apply at on the instance's page."
    )
    return True


def minutes_of(seconds: Any) -> int:
    return max(1, math.ceil(float(seconds or 0) / 60))


# ---------------------------------------------------------------- the database copies


def _psql(name: str, sql: str, db: str = "postgres") -> list[str]:
    return engines.of(name).exec_cmd(
        name, "db", "psql", "-q", "-X", "-v", "ON_ERROR_STOP=1", "-U", "odoo", "-d", db, "-c", sql
    )


def _checked(db: str) -> str:
    from sudoo.instances import backups

    if not backups.DB_NAME_RE.fullmatch(db):  # it goes into SQL and paths: only names the panel gives
        raise JobError(f"{db[:70]!r} is not a database name this panel uses")
    return db


def rehearsal_name(db: str) -> str:
    return f"{db[:40]}_sudoo_rehearsal"


def snapshot_name(db: str) -> str:
    return f"{db[:40]}_sudoo_snapshot"


def _filestore(name: str, db: str) -> str:
    return f"/var/lib/odoo/filestore/{_checked(db)}"


def _drop(job: Job, name: str, db: str) -> None:
    """Drop a copy (database and filestore), whatever is left of it."""
    job.run_unchecked(_psql(name, f'DROP DATABASE IF EXISTS "{_checked(db)}" WITH (FORCE)'), timeout=600)
    job.run_unchecked(odoo.filestore_cmd(name, 'rm -rf "$1"', _filestore(name, db)), timeout=600)


def _copy_online(job: Job, name: str, db: str, copy: str) -> None:
    """`copy`: a copy of database `db` and its filestore, taken while Odoo keeps serving (pg_dump, hard links)."""
    engine = engines.of(name)
    _drop(job, name, copy)
    job.run(_psql(name, f"CREATE DATABASE \"{_checked(copy)}\" OWNER odoo ENCODING 'UTF8' TEMPLATE template0"))
    job.run(engine.exec_cmd(name, "db", "sh", "-c", _DUMP_SCRIPT, "sh", _checked(db), copy), timeout=7200)
    job.run(odoo.filestore_cmd(name, _LINK_SCRIPT, _filestore(name, db), _filestore(name, copy)), timeout=3600)


# ---------------------------------------------------------------- the rehearsal


def rehearse(job: Job, name: str, modules: list[str]) -> float:
    """Upgrade `modules` on an online copy of each database with the new code (the candidate's one-off container),
    neutralised first; returns the seconds the upgrades took. The copies are removed whatever happens. Raises
    JobError (Odoo's lines in the log) when an upgrade fails or logs errors."""
    from sudoo.instances import backups

    engine = engines.of(name)
    took = 0.0
    for db in odoo.databases(name):
        copy = rehearsal_name(db)
        try:
            job.progress(f"Copying {db} while Odoo keeps serving")
            _copy_online(job, name, db, copy)
            job.note(backups.neutralize(job, name, copy))
            job.progress(f"Upgrading {', '.join(modules)} on the copy of {db}")
            start, began = len(job.log), time.monotonic()
            job.run(
                engine.candidate_run_cmd(
                    name, "odoo", "odoo", "-d", copy, "-u", ",".join(modules), "--stop-after-init", "--no-http"
                ),
                timeout=6 * 3600,
            )
            took += time.monotonic() - began
            problems = seamless.log_problems("".join(job.log[start:]))
            if problems:
                raise JobError(f"the upgrade logged errors on the copy of {db}: {problems[0][:200]}")
        finally:
            _drop(job, name, copy)
    job.write(f"The rehearsal's upgrade took {took:.0f} s.\n")
    return took


# ---------------------------------------------------------------- the build's part


def run(job: Job, name: str, switch: seamless.Switch, target: str, before: dict[str, str], reasons: str) -> bool:
    """Go on from the relay (seamless.relay) with the new code in addons.next/: rehearse, decide, apply. True when
    done or waiting for approval; False when it falls back to the usual restart; raises JobError otherwise."""
    switch.upgrade()
    job.note(f"This update upgrades modules: {reasons.removeprefix('the update needs a module upgrade ')}")
    new = seamless.next_addons(name)
    modules = changed_modules(new, before, snapshot(new))
    if not modules:
        seamless._clean_up(job, name)
        STATE.update(name, deploy=None)
        switch.fall_back("the changed files belong to no module, so nothing can be rehearsed.")
        return False
    seamless._set_deploy(name, kind="upgrade", modules=modules)
    stage = "installing the Python requirements"
    try:
        environment = seamless.prepare_requirements(job, name)
        stage = "rehearsing the upgrade"
        ports = seamless.reserve_ports(name)
        seamless._write_next_config(job, name)
        engines.of(name).write_candidate(
            name, {"odoo": ports["ODOO_NEXT_PORT"], "websocket": ports["ODOO_NEXT_GEVENT_PORT"]}, environment
        )
        switch.enter("rehearsing")
        seamless._set_deploy(name, phase="rehearsing")
        job.step("Rehearsing the upgrade on a copy of the database")
        seconds = rehearse(job, name, modules)
    except Exception as error:
        job.mark_failure()
        switch.failed()
        seamless._clean_up(job, name)
        STATE.update(name, deploy=None)
        _failed(job, name, target, before["."], stage, str(error), put_back=True, changed=False)
    switch.record["estimate_seconds"] = round(seconds)
    limit = float(settings.seamless_long_upgrade_minutes) * 60
    action, source = long_action(name)
    if seconds > limit and action == "ask":
        _wait_for_approval(job, name, switch, target, before["."], modules, seconds)
        return True
    switch.set_phase("approval", "skipped")
    why = "a long upgrade, applied at once (its action is proceed)" if seconds > limit else "a short upgrade"
    audit.record(job.user, None, "upgrade rehearsed and applied at once", name,
                 detail=f"{before['.'][:7]} -> {target[:7]}: {why}, rehearsal {seconds:.0f} s ({source})")  # fmt: skip
    apply(job, name, switch, target, before["."], modules, seconds)
    return True


def _wait_for_approval(
    job: Job, name: str, switch: seamless.Switch, target: str, before: str, modules: list[str], seconds: float
) -> None:
    """Keep the rehearsed upgrade for Apply now or Apply at; the new code's folder and the candidate go (the
    upgrade takes the target again when applied)."""
    minutes = minutes_of(seconds)
    STATE.update(name, pending_upgrade={"target": target, "before": before, "modules": modules,
                                        "estimate_seconds": round(seconds), "rehearsed_at": time.time(),
                                        "job": job.id, "at": None, "by": None})  # fmt: skip
    seamless._clean_up(job, name)
    STATE.update(name, deploy=None)
    switch.set_phase("approval", "waiting")
    job.note(
        f"Ready to apply (~{minutes} min): the upgrade's rehearsal took longer than "
        f"{float(settings.seamless_long_upgrade_minutes):g} min (SEAMLESS_LONG_UPGRADE_MINUTES), so it waits for "
        "Apply now or Apply at on the instance's page. Visitors keep using the current version meanwhile."
    )
    audit.record(job.user, None, "upgrade rehearsed, waiting for approval", name,
                 detail=f"{before[:7]} -> {target[:7]}, about {minutes} min, modules {', '.join(modules)}")  # fmt: skip


# ---------------------------------------------------------------- applying it with a hold


def apply(
    job: Job, name: str, switch: seamless.Switch, target: str, before: str, modules: list[str], seconds: float
) -> None:
    """Hold visitors, snapshot, upgrade the live databases with the new code (addons.next/), start Odoo, release.
    Raises JobError after putting everything back when a step fails."""
    engine = engines.of(name)
    env = store.read_env(name)
    websocket = gateway.websocket_port(env)
    old_ports = {int(env["ODOO_PORT"])} | ({websocket} if websocket else set())
    held_at = time.time()
    stage = "holding visitors"
    try:
        switch.enter("holding")
        job.step("Holding visitors while the upgrade is applied")
        _hold(job, name, held_at, minutes_of(seconds))
        seamless._drain(job, name, old_ports)
        engine.stop(job, name, "odoo")
        switch.enter("upgrading")
        seamless._set_deploy(name, phase="upgrading")
        stage = "taking the snapshot"
        job.step("Taking a fast snapshot of the database and its files")
        seamless._set_deploy(name, snapshot=take_snapshot(job, name))
        stage = "upgrading modules"
        seamless.swap_in(name)
        seamless._set_deploy(name, swapped=True)
        seamless.use_requirements(job, name, "new")
        from sudoo.instances import operations

        operations._upgrade(job, name, modules)
        stage = "starting the new version"
        operations._start_odoo(job, name, strict=True)
        check_serving(job, name)
    except Exception as error:
        job.mark_failure()
        switch.failed()
        kept = ""
        if stage == "starting the new version":  # visitors were held, but scheduled actions ran
            undone_state.stop(job, name)
            kept = undone_state.keep(job, name, [], "update", target[:7])
        problem = put_back(job, name)
        _failed(job, name, target, before, stage, str(error), put_back=not problem, changed=True, kept=kept)
    waited = time.time() - held_at
    _release(job, name)
    switch.record["downtime_seconds"] = round(waited, 1)
    switch.enter("done")
    _finish(job, name)
    job.write(f"The upgrade was applied; visitors were held {waited:.0f} s.\n")
    audit.record(job.user, None, "upgrade applied with a hold", name,
                 detail=f"{before[:7]} -> {target[:7]}, modules {', '.join(modules)}, held {waited:.0f} s")  # fmt: skip


def _hold(job: Job, name: str, since: float, minutes: int) -> None:
    """Make the gateway hold new visits and close the open WebSockets (they reconnect and wait)."""
    hold = {"since": since, "seconds": int(settings.seamless_hold_seconds), "minutes": minutes}
    generation = seamless._next_generation(name)
    seamless._set_deploy(name, phase="holding", hold=hold, generation=generation)
    if not gateway_link.confirm(name, generation, seamless.CONFIRM_SECONDS):
        job.note("The gateway did not confirm the hold in time; visitors may see the update page at once.", "warning")
    try:
        if gateway.loop().is_running():
            gateway.run(gateway.retire(name, set()))
    except Exception as error:  # noqa: BLE001 - the panel's own gateway may not run (tests, a stopped loop)
        job.write(f"Closing the WebSockets here: {error!r}\n")


def _release(job: Job, name: str) -> None:
    generation = seamless._next_generation(name)
    seamless._set_deploy(name, hold=None, generation=generation, phase="releasing")
    if not gateway_link.confirm(name, generation, seamless.CONFIRM_SECONDS):
        job.note("The gateway did not confirm the end of the hold in time; it follows within a few seconds.", "warning")


def _finish(job: Job, name: str) -> None:
    """After a successful upgrade: the snapshot dropped, the candidate and the folders removed. The previous code is
    not kept for a rollback: the database was upgraded, so going back is a restore."""
    found = seamless.deploy_state(name).get("snapshot") or {}
    for copy in (found.get("databases") or {}).values():
        _drop(job, name, str(copy))
    seamless._clean_up(job, name)
    shutil.rmtree(seamless.previous_addons(name), ignore_errors=True)
    STATE.update(name, deploy=None, pending_upgrade=None, update_failed=None, previous_code=None, code_rolled_back=None)


def check_serving(job: Job, name: str) -> None:
    """The checks of a candidate (seamless.check_candidate), on the instance's own Odoo after the upgrade: the login
    page of every database, version_info and the WebSocket handshake."""
    env = store.read_env(name)
    port = int(env["ODOO_PORT"])
    deadline = time.monotonic() + float(settings.seamless_health_timeout_seconds)
    for db in odoo.databases(name) or [""]:
        status = seamless._status_of(port, f"/web/login?db={db}" if db else "/web/login", deadline)
        if status != 200:
            raise JobError(f"the login page of {db or 'the database'} answered {status} instead of 200")
    version = seamless._version_info(port)
    if not version:
        raise JobError("the upgraded Odoo did not answer version_info")
    job.write(f"The upgraded version answers: Odoo {version}.\n")
    gevent = gateway.websocket_port(env)
    if gevent and seamless._major(env.get("ODOO_VERSION", "")) >= 16 and not seamless.websocket_answers(gevent):
        raise JobError("the upgraded Odoo's WebSocket server did not accept a connection")


# ---------------------------------------------------------------- the snapshot


def take_snapshot(job: Job, name: str) -> dict[str, Any]:
    """{"kind": "fast", "databases": {db: copy}} (SEAMLESS_FAST_SNAPSHOT on: a template copy of each database, Odoo
    being stopped, and a hard-linked copy of its filestore), or {"kind": "backup", "files": [...]} (the usual
    before-update backup, when the fast one is off or cannot be taken)."""
    from sudoo.instances import backups

    if settings.seamless_fast_snapshot == "on":
        made: dict[str, str] = {}
        try:
            for db in odoo.databases(name):
                copy = snapshot_name(db)
                made[db] = copy
                _drop(job, name, copy)
                job.run_unchecked(_psql(name, END_SESSIONS.format(db=_checked(db))), timeout=60)
                job.run(_psql(name, f'CREATE DATABASE "{copy}" OWNER odoo TEMPLATE "{db}"'), timeout=3600)
                job.run(odoo.filestore_cmd(name, _LINK_SCRIPT, _filestore(name, db), _filestore(name, copy)),
                        timeout=3600)  # fmt: skip
            job.write(f"Fast snapshot taken: {', '.join(made.values())}.\n")
            return {"kind": "fast", "databases": made}
        except Exception as error:  # noqa: BLE001 - the usual backup instead
            job.write(f"The fast snapshot could not be taken ({error}); taking the usual backup instead.\n")
            for copy in made.values():
                _drop(job, name, copy)
    files = backups.create(job, name, "before-update")
    job.note(f"Backup taken before the upgrade: {', '.join(path.name for path in files)}")
    return {"kind": "backup", "files": [path.name for path in files]}


def restore_snapshot(job: Job, name: str, found: dict[str, Any]) -> None:
    """Put the databases and files of the snapshot back (Odoo stopped): the copies renamed back, or the backup
    restored."""
    from sudoo.instances import backups

    if found.get("kind") == "fast":
        for db, copy in (found.get("databases") or {}).items():
            job.run(_psql(name, f'DROP DATABASE IF EXISTS "{_checked(db)}" WITH (FORCE)'), timeout=600)
            job.run(_psql(name, f'ALTER DATABASE "{_checked(str(copy))}" RENAME TO "{db}"'), timeout=600)
            job.run(odoo.filestore_cmd(name, 'rm -rf "$1"; if [ -d "$2" ]; then mv "$2" "$1"; fi',
                                                   _filestore(name, db), _filestore(name, str(copy))), timeout=1800)  # fmt: skip
        return
    for file in found.get("files") or []:
        match = backups.FILE_RE.match(str(file))
        backups.restore(job, name, {"file": str(file), "db": match["db"] if match else ""})


def put_back(job: Job, name: str) -> str:
    """After a failure while applying: the snapshot back, the previous code and requirements, the old Odoo started,
    the hold released, the candidate removed. Returns "" or what failed (the hold is released either way)."""
    from sudoo.instances import operations

    job.step("Putting the previous version back")
    problem = ""
    try:
        engines.of(name).stop(job, name, "odoo", checked=False)
        found = seamless.deploy_state(name)
        if found.get("snapshot"):
            restore_snapshot(job, name, found["snapshot"])
            seamless._set_deploy(name, snapshot=None)
        if found.get("swapped"):
            seamless.swap_back(name)
            seamless.use_requirements(job, name, "previous")
            seamless._set_deploy(name, swapped=False)
        operations._start_odoo(job, name, restart=True, strict=True)
    except Exception as error:  # noqa: BLE001 - said in the job's message
        problem = str(error) or type(error).__name__
        job.write(f"Putting the previous version back failed: {problem}\n")
    _release(job, name)
    seamless._clean_up(job, name)
    if not problem:
        STATE.update(name, deploy=None)
    return problem


def _failed(job: Job, name: str, target: str, previous: str, stage: str, error: str, put_back: bool,
            changed: bool, kept: str = "") -> None:  # fmt: skip
    """update_failed, the audit log, then JobError with the sentence ("Why it failed"). `kept`: undone_state.keep()."""
    from sudoo.core.hints import panel_hint, specific_hint

    hint = specific_hint("".join(job.log))
    if not changed:
        message = (
            f"The upgrade to {target[:7]} failed at {stage} ({error}); nothing was changed: visitors stayed on "
            f"{previous[:7]} and the instance keeps running it."
        )
    elif put_back:
        message = (
            f"The upgrade to {target[:7]} failed at {stage} ({error}); the database, its files and the code were put "
            f"back to {previous[:7]}, which runs again."
        )
    else:
        message = (
            f"The upgrade to {target[:7]} failed at {stage} ({error}), and putting {previous[:7]} back failed too; "
            "someone needs to look into the instance."
        )
    message += kept
    if hint:
        message += f" {hint}"
    STATE.update(name, update_failed={"target": target, "message": message, "at": time.time(), "job": job.id,
                                      "rolled_back": put_back}, pending_upgrade=None)  # fmt: skip
    audit.record(job.user, None, "upgrade failed" + (", put back" if put_back else ", put back failed"), name,
                 ok=False, detail=message[:500])  # fmt: skip
    job.write(panel_hint(message))
    raise JobError(message)


# ---------------------------------------------------------------- Apply now and Apply at


def apply_pending(job: Job, name: str) -> None:
    """The job of Apply now (or of Apply at, at its time): the rehearsed upgrade, applied with a hold."""
    found = pending(name)
    if found is None:
        raise JobError("There is no upgrade waiting to be applied.")
    target, before = str(found["target"]), str(found["before"])
    addons = store.addons_dir(name)
    if snapshot(addons)["."] != before:
        STATE.update(name, pending_upgrade=None)
        raise JobError(
            "The code changed since the rehearsal, so it is not applied: get the latest code to rehearse it."
        )
    if seamless.refusal(job, name):
        raise JobError(f"The upgrade cannot be applied now: {seamless.refusal(job, name)}")
    switch = seamless.Switch(job, name)
    switch.upgrade()
    switch.record["estimate_seconds"] = found["estimate_seconds"]
    seamless._set_deploy(name, kind="upgrade", phase="preparing", serving="normal", target=target, before=before,
                         job=job.id, swapped=False, started_at=time.time(), requirements=None,
                         modules=list(found["modules"]))  # fmt: skip
    try:
        switch.enter("preparing")
        job.step("Preparing the new version beside the running one")
        seamless._remove_leftovers(job, name)
        job.run(["git", "-C", str(addons), "fetch", "origin"], timeout=900)
        seamless._clone_target(job, name, target)
        seamless.prepare_requirements(job, name)
    except Exception as error:
        job.mark_failure()
        switch.failed()
        seamless._clean_up(job, name)
        STATE.update(name, deploy=None)
        _failed(job, name, target, before, "preparing the new version", str(error), put_back=True, changed=False)
    switch.set_phase("rehearsing", "done")
    switch.set_phase("approval", "done")
    approved = "at its time" if found.get("at") else "now"
    audit.record(job.user, None, "upgrade approved", name,
                 detail=f"{before[:7]} -> {target[:7]}, applied {approved}, about "
                        f"{minutes_of(found['estimate_seconds'])} min")  # fmt: skip
    STATE.update(name, pending_upgrade=None)
    apply(job, name, switch, target, before, list(found["modules"]), float(found["estimate_seconds"]))


def schedule(name: str, at: float | None, by: str) -> dict[str, Any]:
    """Apply at: keep the time (None: cancel it). Returns the pending upgrade."""
    found = pending(name)
    if found is None:
        raise ValueError("There is no upgrade waiting to be applied.")
    found |= {"at": at, "by": by if at else None}
    STATE.update(name, pending_upgrade=found)
    audit.record(by, None, "upgrade scheduled" if at else "upgrade schedule cancelled", name,
                 detail=time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(at)) if at else "")  # fmt: skip
    return found


def start(name: str, user: str) -> Job:
    """Start the job that applies the waiting upgrade."""
    return jobs.start(name, "Apply the upgrade", "update", apply_pending, name, user=user)


def tick(now: float | None = None) -> list[str]:
    """Start the scheduled upgrades whose time came (not on a busy instance: the next tick). Returns the names."""
    now = time.time() if now is None else now
    started = []
    for name in store.names():
        found = pending(name)
        if not found or not found.get("at") or float(found["at"]) > now or jobs.busy(name):
            continue
        try:
            start(name, str(found.get("by") or "system"))
            started.append(name)
        except Exception as error:  # noqa: BLE001 - one instance never stops the others
            print(f"Scheduled upgrade of {name}: {error!r}", flush=True)
    return started


def watch_forever(stop: threading.Event | None = None) -> None:
    """Background loop (background.py): tick() every CHECK_SECONDS."""
    while not (stop and stop.is_set()):
        time.sleep(CHECK_SECONDS)
        try:
            tick()
        except Exception as error:  # noqa: BLE001 - the next check tries again
            print(f"Scheduled upgrades: check failed: {error!r}", flush=True)


# ---------------------------------------------------------------- after a panel stop


def resume(job: Job, name: str, found: dict[str, Any]) -> None:
    """Settle an upgrade a panel stop cut off: the rehearsal's leftovers removed; once the hold started, the snapshot
    put back when one was taken, the previous code and the old Odoo started, the hold released."""
    from sudoo.instances import operations

    phase = found.get("phase")
    job.step("Settling an upgrade the panel was stopped in the middle of")
    job.write(f"Interrupted upgrade: phase {phase}, snapshot: {bool(found.get('snapshot'))}.\n")
    for db in odoo.databases(name):
        _drop(job, name, rehearsal_name(db))
    if phase in ("holding", "upgrading", "releasing") and phase != "releasing":
        problem = put_back(job, name)
        if problem:
            raise JobError(f"The interrupted upgrade could not be put back: {problem}")
        what = "the previous version"
    else:
        if found.get("hold"):
            _release(job, name)
        if not odoo.answers(store.read_env(name)):
            operations._start_odoo(job, name, strict=True)
        seamless._clean_up(job, name)
        what = "the new version" if phase == "releasing" else "the previous version"
    for copy in ((found.get("snapshot") or {}).get("databases") or {}).values():
        if phase == "releasing":
            _drop(job, name, str(copy))
    STATE.update(name, deploy=None)
    job.note(f"The interrupted upgrade was settled: the instance runs {what}.")
    audit.record("system", None, "interrupted upgrade settled", name, detail=what)


# ---------------------------------------------------------------- what the API shows


def status(name: str) -> dict[str, Any]:
    """The upgrade part of GET /api/v1/instances/<name>/deploy."""
    chosen, source = mode(name)
    action, action_source = long_action(name)
    found = pending(name)
    return {
        "upgrade_mode": chosen,
        "upgrade_mode_source": source,
        "long_upgrade_action": action,
        "long_upgrade_action_source": action_source,
        "pending_upgrade": (
            {
                "target": found["target"],
                "previous": found["before"],
                "modules": list(found.get("modules") or []),
                "estimate_seconds": found["estimate_seconds"],
                "estimate_minutes": minutes_of(found["estimate_seconds"]),
                "rehearsed_at": found.get("rehearsed_at"),
                "apply_at": found.get("at"),
                "scheduled_by": found.get("by"),
                "job": found.get("job"),
            }
            if found
            else None
        ),
    }
