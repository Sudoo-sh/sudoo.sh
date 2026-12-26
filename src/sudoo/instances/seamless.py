"""Seamless updates: a code-only update switches visitors to the new code without a restart page (the "relay").

When an update changes code that needs no module upgrade (repos/change_kind.py), and the instance runs on an engine
that supports it (Docker), the panel does not restart Odoo with the new code. It runs a relay:

    1. Preparing   the new code is cloned beside the running one (addons.next/, `git clone --shared` at the target
                   commit, with its submodules), with a copy of odoo.conf without cron threads (config.next/), and a
                   candidate Odoo is started from them as its own Compose project (odoo-<name>_next) on the instance's
                   networks and odoo-data volume, on two reserved ports (ODOO_NEXT_PORT, ODOO_NEXT_GEVENT_PORT).
    2. Checking    the candidate must answer: the login page of every database, version_info, the WebSocket
                   handshake when Odoo runs with workers, no errors in its log, every stored field of the new code
                   has its column in the database (SEAMLESS_SCHEMA_CHECK), and its assets are built once.
    3. Switching   the gateway's pointer moves to the candidate (the instance's state "deploy"); the gateway service
                   confirms it read the new generation; the old Odoo's WebSockets are closed with 1012 (browsers
                   reconnect to the candidate) and its running requests get SEAMLESS_DRAIN_SECONDS to finish.
    4. Finishing   the old Odoo stops, the folders swap (addons -> addons.prev, addons.next -> addons), the
                   instance's own Odoo starts again on the new code (with its cron threads) and is checked, the
                   pointer moves back to it, and the candidate is removed.

At most two Odoo processes run at a time, and only one runs cron jobs. Sessions and the filestore are shared.

Python requirements (instances/python_requirements.py). While preparing, the requirements.txt files of the new code
are installed into the shared odoo-data volume beside the set the running Odoo uses, without changing it. When the
set differs, the candidate alone uses the new one (PYTHONUSERBASE points at it; the user folder of the Terminal's
own pip installs stays on PYTHONPATH), and the instance's own Odoo is made to use it while finishing, after the old
Odoo stopped. A refused line or a pip failure fails the update before the switch; putting the previous code back
makes the previous set active again.

Failures. Before the switch, visitors never left the old code: the candidate is removed and the build fails with
"Why it failed" (a candidate that does not start or answer), or the update falls back to the usual restart (it
needs a module upgrade after all: a missing column; the gateway did not confirm the switch). After the switch, the
candidate keeps serving while the panel puts the previous code back and starts it, then switches back.

The instance's state "deploy" records where a relay is ({"phase", "serving", "generation", "target", "before",
"swapped", "job", "requirements"}), so recover() can finish or undo a relay the panel was stopped in the middle of. The previous
code is kept SEAMLESS_KEEP_PREVIOUS_HOURS in addons.prev/ for a one-click rollback (rollback_code), itself a relay.

Modes (mode()): the build option "update_mode" of the instance's branch or project (projects/build_options.py:
server, seamless, restart), else SEAMLESS_UPDATES_<STAGE>. The Kubernetes engine restarts (supports_seamless).

Updates that need a module upgrade go on in instances/seamless_upgrade.py when the instance's upgrade mode is
rehearse_then_hold (rehearsed on an online copy, then applied while the gateway holds visitors); otherwise they fall
back to the usual restart.
"""

from __future__ import annotations

import base64
import contextlib
import json
import os
import re
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from sudoo import engines
from sudoo.config import settings
from sudoo.core import audit, events, jobs, probe
from sudoo.core.jobs import Job, JobError
from sudoo.core.shell import capture
from sudoo.core.state import STATE
from sudoo.instances import gateway, gateway_link, monitor, odoo, python_requirements, stages, store, update_retries
from sudoo.repos import change_kind, submodule_guard
from sudoo.repos.gitrepo import git, module_folders, snapshot

PHASES = ("preparing", "checking", "switching", "finishing", "done")
UPGRADE_PHASES = ("preparing", "rehearsing", "approval", "holding", "upgrading", "done")  # seamless_upgrade.py
NEXT_ADDONS, PREVIOUS_ADDONS, NEXT_CONFIG = "addons.next", "addons.prev", "config.next"
MODES = ("seamless", "restart")
UPDATE_MODES = ("server", *MODES)  # the build option update_mode
CONFIRM_SECONDS = 30  # how long the gateway service gets to confirm a switch
NEXT_PORTS = ("ODOO_NEXT_PORT", "ODOO_NEXT_GEVENT_PORT")
_LOG_PROBLEM = re.compile(
    r"Traceback \(most recent call last\)|\bCRITICAL\b|\bERROR\b \S+ odoo\.(modules|registry|service|http)\b"
    r"|Failed to load registry|Some modules are not loaded"
)
SCHEMA_SCRIPT = """
import json
cr = env.cr
cr.execute("SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = 'public'")
columns = set(cr.fetchall())
tables = {table for table, _ in columns}
missing = []
for model_name in sorted(env.registry):
    model = env.registry[model_name]
    if model._abstract or not getattr(model, "_auto", True) or getattr(model, "_table_query", None):
        continue
    if model._table not in tables:
        missing.append(model_name + " (table " + model._table + ")")
        continue
    for field_name, field in model._fields.items():
        if field.store and field.column_type and (model._table, field_name) not in columns:
            missing.append(model_name + "." + field_name)
print("SUDOO_SCHEMA=" + json.dumps(missing))
"""


class Fallback(Exception):
    """The seamless update cannot go on; the usual update (a restart) runs instead. The text says why."""


class CandidateFailed(Exception):
    """The new code did not start or answer as it must: the update fails, visitors stayed on the old code."""


class NeedsUpgrade(Exception):  # noqa: N818 - a turn of the relay, not an error
    """The new code needs a module upgrade and the instance's upgrade mode is rehearse_then_hold: the relay hands over
    to instances/seamless_upgrade.py. The text gives the reasons."""


# ---------------------------------------------------------------- folders, ports and state


def next_addons(name: str) -> Path:
    return store.folder(name) / NEXT_ADDONS


def previous_addons(name: str) -> Path:
    return store.folder(name) / PREVIOUS_ADDONS


def next_config(name: str) -> Path:
    return store.folder(name) / NEXT_CONFIG


def deploy_state(name: str) -> dict[str, Any]:
    return dict(STATE.get(name).get("deploy") or {})


def _set_deploy(name: str, **values: Any) -> dict[str, Any]:
    found = {**deploy_state(name), **values}
    STATE.update(name, deploy=found)
    return found


def _next_generation(name: str) -> int:
    """A number higher than every generation of the instance's pointer so far (kept across updates)."""
    value = int(STATE.get(name).get("deploy_generation") or 0) + 1
    STATE.update(name, deploy_generation=value)
    return value


def reserve_ports(name: str) -> dict[str, int]:
    """ODOO_NEXT_PORT and ODOO_NEXT_GEVENT_PORT, reserved in the instance's .env the first time (store.py treats every
    *_PORT key as the instance's)."""
    env = store.read_env(name)
    missing = {key: settings.odoo_port_start for key in NEXT_PORTS if not env.get(key, "").isdigit()}
    if missing:
        ports = store.reserve_ports({}, only=missing)
        try:
            store.update_env(name, **ports)
        finally:
            store.release_ports(ports)
        env = store.read_env(name)
    return {key: int(env[key]) for key in NEXT_PORTS}


# ---------------------------------------------------------------- which mode


def mode(name: str) -> tuple[str, str]:
    """("seamless" or "restart", where it comes from: "branch", "project" or "server") for the instance's code-only
    updates."""
    env = store.read_env(name)
    stage = stages.of(env)
    chosen = _build_option(env)
    if chosen is not None:
        return chosen
    source = "server"
    value = str(getattr(settings, f"seamless_updates_{stage}", "restart"))
    return (value if value in MODES else "restart"), source


def _build_option(
    env: dict[str, str], key: str = "update_mode", allowed: tuple[str, ...] = MODES
) -> tuple[str, str] | None:
    """The value of build option `key` for the instance's branch and where it comes from ("branch" or "project"),
    when it is one of `allowed` (None: "server", or the instance has no project)."""
    from sudoo import projects
    from sudoo.projects import build_options

    project = projects.get(env.get("PROJECT", "")) if env.get("PROJECT") else None
    branch = env.get("GIT_BRANCH", "")
    if project is None or not branch:
        return None
    found = build_options.effective(project, branch)
    value = str(found.get(key) or "server")
    if value not in allowed:
        return None
    return value, str(found.get("sources", {}).get(key, "project"))


def refusal(job: Job, name: str) -> str | None:
    """Why a seamless update cannot run now, or None. Said on the build when the instance's mode is seamless."""
    env = store.read_env(name)
    if not engines.of(name).supports_seamless:
        return f"the {engines.kind_of(env)} engine does not support seamless updates yet, so Odoo restarts."
    if not monitor.STATUS.get(name, {}).get("running") or not odoo.answers(env):
        return "Odoo is not running, so there is nothing to keep serving: it starts with the new code."
    from sudoo.instances import integrity

    if not integrity.hardened(name):
        return "the instance was not started by this panel version yet, so Odoo restarts once."
    if job.details.get("build") and env.get("PROJECT"):
        from sudoo.projects import testing

        found = testing.options_of(name)
        if found is not None and found.get("test_suite") != "off":
            return "the branch runs its tests with each update, which needs Odoo stopped, so Odoo restarts."
    if deploy_state(name):
        return "an earlier seamless update of this instance is not finished, so Odoo restarts."
    return None


# ---------------------------------------------------------------- the build's record of the switch


class Switch:
    """job.details["switch"]: the relay's phases as the build and the web app show them, published on every change
    (the job's event, and a "deploy" event with the instance as key)."""

    def __init__(self, job: Job, name: str) -> None:
        self.job, self.name = job, name
        self.record: dict[str, Any] = {
            "mode": "seamless",
            "phase": None,
            "phases": [{"id": phase, "status": "pending", "started_at": None, "finished_at": None} for phase in PHASES],
            "downtime_seconds": None,
            "fallback_reason": None,
        }
        job.details["switch"] = self.record

    def _publish(self) -> None:
        self.job.changed()
        events.publish("deploy", self.name, {"instance": self.name, "job": self.job.id, **self.record})

    def enter(self, phase: str) -> None:
        now = time.time()
        for entry in self.record["phases"]:
            if entry["status"] == "running":
                entry["status"], entry["finished_at"] = "done", now
            if entry["id"] == phase:
                entry["status"], entry["started_at"] = "running", now
                if phase == "done":
                    entry["status"], entry["finished_at"] = "done", now
        self.record["phase"] = phase
        self._publish()

    def upgrade(self) -> None:
        """The update needs a module upgrade (seamless_upgrade.py): its phases instead of the relay's, the ones done
        so far kept."""
        done = {entry["id"]: entry for entry in self.record["phases"]}
        self.record["mode"] = "rehearse_then_hold"
        self.record["phases"] = [
            done.get(phase) or {"id": phase, "status": "pending", "started_at": None, "finished_at": None}
            for phase in UPGRADE_PHASES
        ]
        self.record["estimate_seconds"] = None
        self._publish()

    def set_phase(self, phase: str, status: str) -> None:
        """One phase's status without entering it ("skipped" approval, "waiting" for approval, "done" earlier)."""
        now = time.time()
        for entry in self.record["phases"]:
            if entry["id"] == phase:
                entry["status"] = status
                entry["started_at"] = entry["started_at"] or now
                entry["finished_at"] = now if status in ("done", "skipped") else None
        if status == "waiting":
            self.record["phase"] = phase
        self._publish()

    def failed(self) -> None:
        for entry in self.record["phases"]:
            if entry["status"] == "running":
                entry["status"], entry["finished_at"] = "failed", time.time()
        self._publish()

    def fall_back(self, reason: str) -> None:
        self.record |= {"mode": "restart", "fallback_reason": reason, "phase": None}
        for entry in self.record["phases"]:
            if entry["status"] == "running":
                entry["status"], entry["finished_at"] = "skipped", time.time()
        self.job.note(f"No seamless update: {reason} The update restarts Odoo instead.")
        audit.record(self.job.user, None, "seamless update fell back to a restart", self.name, detail=reason[:300])
        self._publish()


def note_restart(job: Job, reason: str) -> None:
    """The instance's mode is seamless but it cannot run: the build says why (no phases)."""
    job.details["switch"] = {"mode": "restart", "phase": None, "phases": [], "downtime_seconds": None,
                             "fallback_reason": reason}  # fmt: skip
    job.note(f"No seamless update: {reason}")
    job.changed()


# ---------------------------------------------------------------- entry point from update_code


def attempt(job: Job, name: str) -> bool:
    """Run a code update of `name` as a seamless update when it can be one. True: done (applied, or nothing new: the
    caller ends); False: the caller runs the usual update (a restart), the reason noted on the build. Raises
    JobError when the new code failed its checks (visitors stayed on the old code) or after a put-back."""
    from sudoo.instances import seamless_upgrade

    if job.details.get("update_mode") == "restart":  # the deploy queue chose the usual update (deploy_queue.py)
        note_restart(job, str(job.details.get("restart_reason") or "the server had no room for a second copy."))
        return False
    chosen, _ = mode(name)
    if chosen != "seamless" and seamless_upgrade.mode(name)[0] != "rehearse_then_hold":
        return False
    refused = refusal(job, name)
    if refused:
        note_restart(job, refused)
        return False
    from sudoo.instances import operations

    addons = store.addons_dir(name)
    job.step("Checking for new code")
    operations._require_branch(job, name, addons)
    job.run(git(addons, "fetch", "origin"), timeout=900)
    target = capture(git(addons, "rev-parse", "@{upstream}"))
    before = snapshot(addons)
    if not target or target == before["."]:
        return False  # nothing new on GitHub, or a submodule only: the usual update says so or applies it
    rolled = STATE.get(name).get("code_rolled_back") or {}
    if job.user == "system" and (update_retries.settled(name, target) or target == rolled.get("target")):
        return False  # the usual update says why it does not try this commit again
    job.safe_point(last=True)  # a newer push may stop it until here: the relay or the rehearsal starts now
    if seamless_upgrade.waiting_for(job, name, target):
        return True  # rehearsed already: it waits for Apply now or Apply at
    return relay(job, name, lambda: _clone_target(job, name, target), target, before)


# ---------------------------------------------------------------- the new code's Python requirements

USER_SITE_SCRIPT = "import site; print(site.getusersitepackages())"


def prepare_requirements(job: Job, name: str) -> dict[str, str]:
    """Install the Python requirements of the new code (addons.next/) beside the set the running Odoo uses, without
    changing what it uses (python_requirements.prepare). Returns the variables the candidate needs to use the new
    set for itself only: none when the set is the same, or when requirements are not installed for this instance.
    The deploy record keeps both sets, so finishing (or a recovery) makes the instance's own Odoo use the new one
    and putting the previous code back the previous one (use_requirements). Raises JobError (pip's lines and the
    reason in the log) when a rule refuses a line or pip fails."""
    addons = next_addons(name)
    files = python_requirements.collect(addons)
    if not python_requirements.enabled(name):
        if files:
            job.note(
                "The code's requirements.txt was not installed: installing Python requirements is switched off for "
                "this instance (INSTALL_PYTHON_REQUIREMENTS, or its project's build options)."
            )
        return {}
    active = STATE.get(name).get("python_requirements") or {}
    active_key = str(active.get("key") or "none")
    if not files and active_key == "none":
        return {}
    job.step("Installing Python requirements" if files else "Removing Python requirements no longer in the code")
    prepared = python_requirements.prepare(job, name, addons)
    if prepared.key == active_key:
        job.write("The new code uses the same Python requirements as the running one.\n")
        return {}
    _set_deploy(name, requirements={"key": prepared.key, "files": list(prepared.files), "previous": active_key,
                                    "previous_files": list(active.get("files") or [])})  # fmt: skip
    return {
        # the candidate's own user folder is the new set: Python adds it (and the .pth files in it) at start, and
        # the instance's user folder, whose sudoo-requirements.pth names the previous set, is not read
        "PYTHONUSERBASE": prepared.folder or f"{python_requirements.STORE}/none",
        # libraries installed from the Terminal (`pip install` in the instance's user folder) are still found
        "PYTHONPATH": user_site(job, name),
    }


def user_site(job: Job, name: str) -> str:
    """Python's user folder of the instance's Odoo image (where the Terminal's pip installs go)."""
    command = store.compose(name, "run", "--rm", "--no-deps", "-T", "--entrypoint", "python3", "odoo")
    found = capture([*command, "-c", USER_SITE_SCRIPT], timeout=120).splitlines()
    folder = found[-1].strip() if found else ""
    if not folder.startswith("/"):
        raise JobError("the Python user folder of the instance's Odoo image could not be read")
    job.write(f"Python user folder of the instance: {folder}\n")
    return folder


def use_requirements(job: Job, name: str, which: str) -> None:
    """Make the instance's own Odoo use the new code's Python requirements ("new") or the previous code's
    ("previous") from its next start, when the relay changed the set (nothing otherwise)."""
    found = deploy_state(name).get("requirements")
    if not isinstance(found, dict):
        return
    key, files = (found["key"], found["files"]) if which == "new" else (found["previous"], found["previous_files"])
    folder = f"{python_requirements.STORE}/{key}" if key != "none" else ""
    python_requirements.activate(job, name, python_requirements.Prepared(str(key), tuple(files), "", folder))


# ---------------------------------------------------------------- the relay


def relay(job: Job, name: str, prepare: Callable[[], None], target: str, before: dict[str, str]) -> bool:
    """The relay (see the module's description). `prepare` makes addons.next/ with the new code. True when the new
    code serves; False after a fallback (nothing changed: the caller restarts); raises JobError otherwise."""
    switch = Switch(job, name)
    engine = engines.of(name)
    old = store.read_env(name)
    websocket = gateway.websocket_port(old)
    old_ports = {int(old["ODOO_PORT"])} | ({websocket} if websocket else set())
    _set_deploy(name, phase="preparing", serving="normal", target=target, before=before["."], job=job.id,
                swapped=False, started_at=time.time(), requirements=None)  # fmt: skip
    stage = "checking the new version"
    try:
        switch.enter("preparing")
        job.step("Preparing the new version beside the running one")
        _remove_leftovers(job, name)
        prepare()
        verdict = _classify(name, before)
        if not verdict.code_only:
            from sudoo.instances import seamless_upgrade

            reasons = f"the update needs a module upgrade ({'; '.join(verdict.reasons)})."
            if seamless_upgrade.mode(name)[0] == "rehearse_then_hold":
                raise NeedsUpgrade(reasons)
            raise Fallback(reasons)
        if mode(name)[0] != "seamless":
            raise Fallback("code-only updates of this instance restart Odoo (its update mode is restart).")
        stage = "installing the Python requirements"
        environment = prepare_requirements(job, name)
        stage = "checking the new version"
        if settings.seamless_backup_code_only == "on" and stages.safe_updates(old):
            from sudoo.instances import backups

            job.step("Backing up the database and files before the update")
            files = backups.create(job, name, "before-update")
            job.note(f"Backup taken before the update: {', '.join(path.name for path in files)}")
        ports = reserve_ports(name)
        _write_next_config(job, name)
        engine.start_candidate(
            job, name, {"odoo": ports["ODOO_NEXT_PORT"], "websocket": ports["ODOO_NEXT_GEVENT_PORT"]}, environment
        )
        switch.enter("checking")
        job.step("Checking the new version")
        check_candidate(job, name, ports)
        switch.enter("switching")
        job.step("Switching visitors to the new version")
        _switch(job, name, "candidate", old_ports)
    except Fallback as reason:
        _clean_up(job, name)
        STATE.update(name, deploy=None)
        switch.fall_back(str(reason))
        return False
    except NeedsUpgrade as reason:
        from sudoo.instances import seamless_upgrade

        return seamless_upgrade.run(job, name, switch, target, before, str(reason))
    except Exception as error:
        job.mark_failure()
        switch.failed()
        _clean_up(job, name)
        STATE.update(name, deploy=None)
        _record_failure(job, name, target, before["."], stage, str(error), put_back=True)
    started = time.time()
    try:
        switch.enter("finishing")
        job.step("Finishing: the instance's own Odoo takes over")
        _finish(job, name)
    except Exception as error:  # noqa: BLE001 - said in the job's message, which ends it
        job.mark_failure()
        switch.failed()
        problem = _put_back_after_switch(job, name)
        _record_failure(job, name, target, before["."], "starting the new version", str(error), put_back=not problem)
    switch.record["downtime_seconds"] = 0.0
    switch.enter("done")
    keep = float(settings.seamless_keep_previous_hours)
    if keep > 0:
        STATE.update(name, previous_code={"commit": before["."], "at": time.time(), "until": time.time() + keep * 3600},
                     code_rolled_back=None)  # fmt: skip
    else:
        shutil.rmtree(previous_addons(name), ignore_errors=True)
        STATE.update(name, previous_code=None, code_rolled_back=None)
    job.write(f"Seamless update finished in {time.time() - started:.0f} s after the switch.\n")
    audit.record(job.user, None, "switched to new code seamlessly", name, detail=f"{before['.'][:7]} -> {target[:7]}")
    return True


def _classify(name: str, before: dict[str, str]) -> change_kind.Verdict:
    upgrade = store.read_env(name).get("AUTO_UPGRADE") == "true"
    if not upgrade:
        return change_kind.Verdict(True)
    after = snapshot(next_addons(name))
    files, problems = change_kind.changed_files(next_addons(name), before, after)
    detection: change_kind.Detection = "strict" if settings.seamless_upgrade_detection == "strict" else "safe"
    return change_kind.classify(
        store.addons_dir(name), next_addons(name), files, detection=detection, upgrade=True, problems=problems
    )


def _remove_leftovers(job: Job, name: str) -> None:
    """What an earlier relay left (a panel stopped in the middle; recover() normally removes it first)."""
    engines.of(name).remove_candidate(job, name)
    shutil.rmtree(next_addons(name), ignore_errors=True)
    shutil.rmtree(next_config(name), ignore_errors=True)


def _clean_up(job: Job, name: str) -> None:
    """Remove the candidate and its folders (after a fallback or a failure before the switch, or when done)."""
    try:
        engines.of(name).remove_candidate(job, name)
    except Exception as error:  # noqa: BLE001 - cleaning up never hides what happened before
        job.write(f"Removing the candidate failed: {error!r}\n")
    shutil.rmtree(next_addons(name), ignore_errors=True)
    shutil.rmtree(next_config(name), ignore_errors=True)


def _clone_target(job: Job, name: str, target: str) -> None:
    """addons.next/: a clone of the instance's repository sharing its objects (`git clone --shared`), at `target`,
    with the same configuration (remote, branch), its submodules, and the linked products of the running code. It is
    then made standalone (its objects copied in), so addons.prev/ can be removed later."""
    addons, folder = store.addons_dir(name), next_addons(name)
    branch = store.read_env(name).get("GIT_BRANCH", "")
    job.run(["git", "clone", "-q", "--shared", "--no-checkout", "--", str(addons), str(folder)], timeout=900)
    shutil.copyfile(addons / ".git" / "config", folder / ".git" / "config")  # remote, branch, submodule addresses
    exclude = addons / ".git" / "info" / "exclude"
    if exclude.is_file():
        (folder / ".git" / "info").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(exclude, folder / ".git" / "info" / "exclude")
    job.run(git(folder, "update-ref", f"refs/remotes/origin/{branch}", target))
    job.run(git(folder, "checkout", "-q", "-B", branch, target))
    job.run(git(folder, "branch", "-q", f"--set-upstream-to=origin/{branch}", branch))
    _dissociate(job, folder)
    submodule_guard.update(job, folder)
    _carry_products(name, folder)


def _dissociate(job: Job, folder: Path) -> None:
    alternates = folder / ".git" / "objects" / "info" / "alternates"
    if alternates.exists():
        job.run(git(folder, "repack", "-a", "-d", "-q"), timeout=1800)
        alternates.unlink()


def _carry_products(name: str, folder: Path) -> None:
    """The linked products (products/apply.py) live in the running code's folder, outside git: the new folder gets
    the same ones, and only those the panel put there."""
    from sudoo.products import apply as products_apply

    linked = [str(entry["id"]) for entry in products_apply.applied(name) if entry.get("way") == "linked"]
    if not linked:
        return
    source = products_apply.linked_root(name)
    target = folder / source.name
    products_apply.own_folder(source)
    products_apply.own_folder(target)
    target.mkdir(exist_ok=True)
    for product_id in linked:
        found = source / product_id
        if found.is_dir() and not found.is_symlink() and not os.path.lexists(target / product_id):
            shutil.copytree(found, target / product_id, symlinks=True)


def _write_next_config(job: Job, name: str) -> None:
    """config.next/odoo.conf: the instance's odoo.conf (as the panel wrote it), with the addons_path of the new code
    and no cron threads; owned and protected as config/."""
    from configparser import RawConfigParser

    from sudoo.instances import integrity
    from sudoo.products import apply as products_apply

    folder, source = next_config(name), store.config_file(name)
    integrity.rewrite_if_changed(name)
    folder.mkdir(mode=0o700, exist_ok=True)
    conf = RawConfigParser()
    conf.read(source)
    new = next_addons(name)
    paths = [
        odoo.CUSTOM_ADDONS_MOUNT if found == new else f"{odoo.CUSTOM_ADDONS_MOUNT}/{found.relative_to(new)}"
        for found in module_folders(new)
    ]
    paths += [path for path in products_apply.addon_paths(name) if path not in paths]
    if store.read_env(name).get("EDITION") == "enterprise":
        paths.append(odoo.ENTERPRISE_ADDONS_MOUNT)
    conf.set("options", "addons_path", ",".join(paths))
    conf.set("options", "max_cron_threads", "0")  # one cron runner: the running Odoo keeps its own
    target = folder / "odoo.conf"
    with open(target, "w") as fh:
        conf.write(fh)
    # the owner and modes of config/ and its odoo.conf exactly (integrity.protect: the Odoo image's user and 0700/0600
    # when the panel runs as root, else readable by everyone), so the candidate reads it as the running Odoo does
    for path, like in ((folder, source.parent), (target, source)):
        stat = like.stat()
        with contextlib.suppress(PermissionError):
            os.chown(path, stat.st_uid, stat.st_gid)
        os.chmod(path, stat.st_mode & 0o777)
    job.write("config.next/odoo.conf written (addons_path of the new code, no cron threads).\n")


# ---------------------------------------------------------------- the checks


def check_candidate(job: Job, name: str, ports: dict[str, int]) -> None:
    """The candidate's checks (see the module's description). Raises CandidateFailed when it does not start or
    answer, Fallback when its schema check finds a missing column."""
    port, gevent = ports["ODOO_NEXT_PORT"], ports["ODOO_NEXT_GEVENT_PORT"]
    env = store.read_env(name)
    timeout = float(settings.seamless_health_timeout_seconds)
    deadline = time.monotonic() + timeout
    job.progress("Waiting for the new version to answer")
    while not odoo.responds(port):
        if not engines.of(name).candidate_running(name, "odoo"):
            _log_tail(job, name)
            raise CandidateFailed("the new version stopped while starting (its log is in the job's details)")
        if time.monotonic() >= deadline:
            _log_tail(job, name)
            raise CandidateFailed(f"the new version did not answer within {timeout:g} seconds")
        time.sleep(2)
    for db in odoo.databases(name) or [""]:
        job.progress(f"Opening the login page of {db or 'the database'}")
        status = _status_of(port, f"/web/login?db={db}" if db else "/web/login", deadline)
        if status != 200:
            _log_tail(job, name)
            raise CandidateFailed(f"the login page of {db or 'the database'} answered {status} instead of 200")
    version = _version_info(port)
    if not version:
        _log_tail(job, name)
        raise CandidateFailed("the new version did not answer version_info")
    job.write(f"The new version answers: Odoo {version}.\n")
    if gateway.websocket_port(env) and _major(env.get("ODOO_VERSION", "")) >= 16:
        job.progress("Opening a WebSocket")
        if not websocket_answers(gevent):
            _log_tail(job, name)
            raise CandidateFailed("the new version's WebSocket server did not accept a connection")
    problems = log_problems(candidate_log(name))
    if problems:
        job.write("".join(f"{line}\n" for line in problems))
        raise CandidateFailed(f"the new version logged errors while starting: {problems[0][:200]}")
    if settings.seamless_schema_check == "on":
        job.progress("Checking that every stored field has its column")
        missing = schema_missing(job, name)
        if missing:
            raise Fallback(
                f"new stored fields have no column yet ({', '.join(missing[:5])}), so modules must be upgraded."
            )
    job.progress("Building the new version's assets")
    warm_assets(job, port, odoo.databases(name)[:1])


def _major(version: str) -> int:
    try:
        return int(version.removeprefix("saas-").split(".")[0])
    except ValueError:
        return 0


def _status_of(port: int, path: str, deadline: float) -> int:
    """The HTTP status of GET `path` (retried while Odoo is still loading, until `deadline`)."""
    status = 0
    while True:
        try:
            with probe.local_opener().open(f"http://127.0.0.1:{port}{path}", timeout=60) as answer:
                return int(answer.status)
        except urllib.error.HTTPError as error:
            status = error.code
        except (urllib.error.URLError, OSError):
            status = 0
        if status not in (0, 502, 503) or time.monotonic() >= deadline:
            return status
        time.sleep(2)


def _version_info(port: int) -> str:
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/web/webclient/version_info",
        data=json.dumps({"jsonrpc": "2.0", "method": "call", "params": {}}).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with probe.local_opener().open(request, timeout=30) as answer:  # the candidate on 127.0.0.1
            data = json.loads(answer.read(probe.HEAD_MAX))
    except (urllib.error.URLError, OSError, ValueError):
        return ""
    result = data.get("result") if isinstance(data, dict) else None
    return str(result.get("server_version") or "") if isinstance(result, dict) else ""


def websocket_answers(port: int, timeout: float = 15) -> bool:
    """Whether Odoo's WebSocket server on 127.0.0.1:`port` accepts a handshake (101 Switching Protocols)."""
    key = base64.b64encode(os.urandom(16)).decode()
    host = f"127.0.0.1:{port}"
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout) as conn:
            conn.sendall(
                (
                    f"GET /websocket HTTP/1.1\r\nHost: {host}\r\nOrigin: http://{host}\r\nUpgrade: websocket\r\n"
                    f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
                ).encode()
            )
            answer = conn.recv(1024).decode("latin-1")
    except OSError:
        return False
    return answer.startswith("HTTP/1.1 101")


def log_problems(text: str) -> list[str]:
    """The lines of a starting Odoo's log that mean the new code is broken (tracebacks, critical errors, errors of
    the module loader or the registry), at most 10."""
    return [line.strip() for line in text.splitlines() if _LOG_PROBLEM.search(line)][:10]


def candidate_log(name: str) -> str:
    """The candidate's log: Odoo writes it to standard error, so both streams are read."""
    try:
        found = subprocess.run(
            engines.of(name).candidate_logs_cmd(name, "odoo"), capture_output=True, text=True, timeout=60
        )
    except (subprocess.TimeoutExpired, OSError):
        return ""
    return found.stdout + found.stderr


def _log_tail(job: Job, name: str) -> None:
    job.write("".join(f"{line}\n" for line in candidate_log(name).splitlines()[-80:]))


def schema_missing(job: Job, name: str) -> list[str]:
    """The stored fields (and tables) of the new code that have no column (table) in the database, read by an
    `odoo shell` inside the candidate for each database."""
    found: list[str] = []
    engine = engines.of(name)
    for db in odoo.databases(name):
        out = run_with_input(
            engine.candidate_exec_cmd(name, "odoo", "odoo", "shell", "-c", "/etc/odoo/odoo.conf", "-d", db, "--no-http",
                                      "--log-level=warn", stdin=True),
            SCHEMA_SCRIPT, timeout=600,
        )  # fmt: skip
        line = next((row for row in out.splitlines() if row.startswith("SUDOO_SCHEMA=")), "")
        if not line:
            job.write(out[-4000:] + "\n")
            raise CandidateFailed(f"the schema check could not run on {db}")
        try:
            found += [f"{db}: {item}" if len(odoo.databases(name)) > 1 else str(item) for item in json.loads(line[13:])]
        except ValueError as error:
            raise CandidateFailed(f"the schema check of {db} gave no answer") from error
    return found


def run_with_input(cmd: list[str], text: str, timeout: float) -> str:
    """The standard output of `cmd` given `text` on its standard input ("" when it cannot run)."""
    try:
        result = subprocess.run(cmd, input=text, capture_output=True, text=True, timeout=timeout)
    except (subprocess.TimeoutExpired, OSError):
        return ""
    return result.stdout


_ASSET_RE = re.compile(r"""(?:href|src)=["'](/web/assets/[^"']+)["']""")


PAGE_MAX = 8 * 2**20  # a login page is far smaller


def warm_assets(job: Job, port: int, databases: list[str]) -> None:
    """Build the new version's asset bundles once (the first visitor would otherwise wait for them): every bundle the
    login page links to. Best effort: a bundle that fails is only written to the log."""
    for db in databases or [""]:
        try:
            with probe.local_opener().open(f"http://127.0.0.1:{port}/web/login?db={db}", timeout=120) as page:
                links = sorted(set(_ASSET_RE.findall(page.read(PAGE_MAX).decode("utf-8", "replace"))))
        except (urllib.error.URLError, OSError):
            return
        for link in links[:20]:
            try:
                with probe.local_opener().open(f"http://127.0.0.1:{port}{link}", timeout=300) as asset:
                    until = time.monotonic() + 300
                    while asset.read1(1 << 20) and time.monotonic() < until:  # built by being asked for; not kept
                        pass
            except (urllib.error.URLError, OSError) as error:
                job.write(f"Asset {link}: {error}\n")


# ---------------------------------------------------------------- switching


def _switch(job: Job, name: str, serving: str, retired_ports: set[int]) -> None:
    """Move the pointer to `serving` ("candidate" or "normal"), wait for the gateway service to confirm it, close
    the WebSockets still open to `retired_ports` and wait for their running requests (SEAMLESS_DRAIN_SECONDS).
    Raises Fallback when moving to the candidate is not confirmed (the pointer is moved back first)."""
    generation = _next_generation(name)
    _set_deploy(
        name, serving=serving, generation=generation, phase="switched" if serving == "candidate" else "finishing"
    )
    if not gateway_link.confirm(name, generation, CONFIRM_SECONDS):
        if serving == "candidate":
            _set_deploy(name, serving="normal", generation=_next_generation(name), phase="checking")
            gateway_link.confirm(name, generation + 1, CONFIRM_SECONDS)
            raise Fallback("the gateway did not confirm the switch in time (it may be an earlier version).")
        job.note("The gateway did not confirm the switch back in time; it follows within a few seconds.", "warning")
    env = store.read_env(name)
    keep = set(gateway.served_ports(env, deploy_state(name))[:2]) - {None}
    try:
        if gateway.loop().is_running():  # the panel's own gateway (embedded, or serving while the service is down)
            gateway.run(gateway.retire(name, keep))  # type: ignore[arg-type]
    except Exception as error:  # noqa: BLE001 - the panel's own gateway may not run (tests, a stopped loop)
        job.write(f"Closing the old WebSockets here: {error!r}\n")
    _drain(job, name, retired_ports)


def _drain(job: Job, name: str, ports: set[int]) -> None:
    deadline = time.monotonic() + float(settings.seamless_drain_seconds)
    while True:
        running = sum(gateway_link.in_flight(name, port) for port in ports)
        if not running:
            return
        if time.monotonic() >= deadline:
            job.write(f"{running} request(s) were still running on the previous version after the drain time.\n")
            return
        job.progress(f"Waiting for {running} request(s) still running on the previous version")
        time.sleep(1)
        if settings.gateway_mode == "service":
            gateway_link.sync()  # the gateway service's counts


def _finish(job: Job, name: str) -> None:
    """Stop the old Odoo, swap the folders, start the instance's own Odoo on the new code, switch back, remove the
    candidate."""
    from sudoo.instances import operations

    engine = engines.of(name)
    engine.stop(job, name, "odoo")
    swap_in(name)
    _set_deploy(name, swapped=True, phase="finishing")
    use_requirements(job, name, "new")  # the old Odoo is stopped: nothing running loaded the previous set any more
    operations._start_odoo(job, name, strict=True)
    env = store.read_env(name)
    for db in odoo.databases(name) or [""]:
        status = _status_of(int(env["ODOO_PORT"]), f"/web/login?db={db}" if db else "/web/login",
                            time.monotonic() + float(settings.seamless_health_timeout_seconds))  # fmt: skip
        if status != 200:
            raise JobError(f"the instance's Odoo answered {status} on the login page of {db or 'the database'}")
    ports = reserve_ports(name)
    _switch(job, name, "normal", {ports["ODOO_NEXT_PORT"], ports["ODOO_NEXT_GEVENT_PORT"]})
    _clean_up(job, name)
    STATE.update(name, deploy=None)


def swap_in(name: str) -> None:
    """addons -> addons.prev, addons.next -> addons (an earlier addons.prev is removed first)."""
    addons, previous, new = store.addons_dir(name), previous_addons(name), next_addons(name)
    if not new.is_dir():
        raise JobError("the new code's folder is missing")
    shutil.rmtree(previous, ignore_errors=True)
    os.rename(addons, previous)
    os.rename(new, addons)


def swap_back(name: str) -> None:
    """The reverse of swap_in: the new code goes back to addons.next, the previous one to addons."""
    addons, previous, new = store.addons_dir(name), previous_addons(name), next_addons(name)
    if not previous.is_dir():
        raise JobError("the previous code's folder is missing")
    shutil.rmtree(new, ignore_errors=True)
    os.rename(addons, new)
    os.rename(previous, addons)


def _put_back_after_switch(job: Job, name: str) -> str:
    """After a failure past the switch (visitors are on the candidate): the previous code back in addons/, the
    instance's own Odoo started on it, visitors switched back, the candidate removed. Returns "" or what failed."""
    from sudoo.instances import operations

    job.step("Putting the previous version back")
    try:
        if deploy_state(name).get("swapped"):
            engines.of(name).stop(job, name, "odoo", checked=False)
            swap_back(name)
            use_requirements(job, name, "previous")
            _set_deploy(name, swapped=False)
        operations._start_odoo(job, name, restart=True, strict=True)
        ports = reserve_ports(name)
        _switch(job, name, "normal", {ports["ODOO_NEXT_PORT"], ports["ODOO_NEXT_GEVENT_PORT"]})
        _clean_up(job, name)
        STATE.update(name, deploy=None)
        return ""
    except Exception as error:  # noqa: BLE001 - said in the job's message
        job.write(f"Putting the previous version back failed: {error!r}\n")
        return str(error) or type(error).__name__


def _record_failure(job: Job, name: str, target: str, previous: str, stage: str, error: str, put_back: bool) -> None:
    """update_failed (the instance page, the automatic retry rule), the audit log, then JobError with the sentence."""
    from sudoo.core.hints import panel_hint, specific_hint

    hint = specific_hint("".join(job.log))
    if put_back:
        message = (
            f"The update to {target[:7]} failed at {stage} ({error}); visitors stayed on {previous[:7]} and the "
            "instance keeps running it."
        )
    else:
        message = (
            f"The update to {target[:7]} failed at {stage} ({error}), and putting {previous[:7]} back failed too; "
            "the new version keeps serving visitors until someone looks into it."
        )
    if hint:
        message += f" {hint}"
    STATE.update(name, update_failed={"target": target, "message": message, "at": time.time(), "job": job.id,
                                      "rolled_back": put_back})  # fmt: skip
    audit.record(job.user, None, "seamless update: candidate failed" if put_back else "seamless update failed",
                 name, ok=False, detail=message[:500])  # fmt: skip
    job.write(panel_hint(message))
    raise JobError(message)


# ---------------------------------------------------------------- the previous code


def previous(name: str) -> dict[str, Any] | None:
    """{"commit", "at", "until"} of the code a seamless update replaced, while addons.prev/ is kept; else None."""
    found = STATE.get(name).get("previous_code")
    if not isinstance(found, dict) or not previous_addons(name).is_dir():
        return None
    if float(found.get("until") or 0) <= time.time():
        return None
    return dict(found)


def rollback_code(job: Job, name: str) -> None:
    """Roll the code back to addons.prev/ with a relay (visitors switch without a restart page). The commit rolled
    back from is not taken again by an automatic update (a push of a newer one is)."""
    found = previous(name)
    if found is None:
        raise JobError("There is no previous code to roll back to any more.")
    addons = store.addons_dir(name)
    before = snapshot(addons)
    target = str(found["commit"])
    refused = refusal(job, name)
    if refused:
        raise JobError(f"The code cannot be rolled back seamlessly now: {refused}")

    def prepare() -> None:
        shutil.copytree(previous_addons(name), next_addons(name), symlinks=True)

    upgrade = store.read_env(name).get("AUTO_UPGRADE")
    store.update_env(name, AUTO_UPGRADE="false")  # rolling back what was code only is code only
    try:
        relay(job, name, prepare, target, before)
    finally:
        store.update_env(name, AUTO_UPGRADE=upgrade or "true")
    STATE.update(name, code_rolled_back={"target": before["."], "at": time.time(), "by": job.user})


def prune() -> None:
    """Remove the previous code of every instance whose rollback time ended (from the monitor's cycle)."""
    for name in store.names():
        found = STATE.get(name).get("previous_code")
        if not found or jobs.busy(name):
            continue
        if float(found.get("until") or 0) <= time.time():
            shutil.rmtree(previous_addons(name), ignore_errors=True)
            STATE.update(name, previous_code=None)


# ---------------------------------------------------------------- after the panel was stopped in the middle


def interrupted() -> list[str]:
    """Instances whose state says a relay is under way while no job of theirs runs."""
    return [name for name in store.names() if deploy_state(name) and not jobs.busy(name)]


def recover() -> list[str]:
    """When the panel starts: a job that finishes or undoes each relay a stop cut off (resume). Returns the names."""
    started = []
    for name in interrupted():
        try:
            # no slot hold: the instance was running when the panel stopped, and resuming keeps that same Odoo
            # running (on the new code or the previous one); it never starts an instance that was stopped
            jobs.start(name, "Finish an interrupted update", "update", resume, name, user="system")
            started.append(name)
        except Exception as error:  # noqa: BLE001 - one instance never stops the others' recovery
            print(f"Seamless recovery of {name}: {error!r}", flush=True)
    return started


def resume(job: Job, name: str) -> None:
    """Finish or undo a relay cut off by a panel stop, from the instance's state "deploy":

    before the switch      the candidate is removed (visitors never left the old code); the old Odoo started
    switched, not swapped  when the candidate still answers, the relay finishes; otherwise visitors go back to the
                           instance's own Odoo (the previous code), started if needed
    swapped                the instance's own Odoo (the new code) is started and visitors go back to it
    """
    from sudoo.instances import operations

    found = deploy_state(name)
    if found.get("kind") == "upgrade":
        from sudoo.instances import seamless_upgrade

        seamless_upgrade.resume(job, name, found)
        return
    phase, serving, swapped = found.get("phase"), found.get("serving"), bool(found.get("swapped"))
    job.step("Finishing an update the panel was stopped in the middle of")
    job.write(f"Interrupted relay: phase {phase}, serving {serving}, folders swapped: {swapped}.\n")
    ports = reserve_ports(name)
    candidate_ports = {ports["ODOO_NEXT_PORT"], ports["ODOO_NEXT_GEVENT_PORT"]}
    if serving == "candidate" and not swapped and odoo.responds(ports["ODOO_NEXT_PORT"]) and next_addons(name).is_dir():
        job.note("The new version was serving visitors: the update is finished.")
        _finish(job, name)
        audit.record("system", None, "interrupted seamless update finished", name)
        return
    if swapped:
        use_requirements(job, name, "new")  # the stop may have come before the new set was made active
    operations._start_odoo(job, name, strict=True)  # the code in addons/: new when swapped, previous otherwise
    _switch(job, name, "normal", candidate_ports)
    _clean_up(job, name)
    STATE.update(name, deploy=None)
    what = "the new version" if swapped else "the previous version"
    job.note(f"The interrupted update was settled: the instance runs {what}.")
    audit.record("system", None, "interrupted seamless update settled", name, detail=what)


# ---------------------------------------------------------------- what the API shows


def status(name: str) -> dict[str, Any]:
    """GET /api/v1/instances/<name>/deploy: the mode, the relay under way, the previous code."""
    from sudoo.instances import seamless_upgrade

    chosen, source = mode(name)
    found = deploy_state(name)
    job = jobs.find(str(found.get("job") or "")) if found.get("job") else None
    kept = previous(name)
    return seamless_upgrade.status(name) | {
        "mode": chosen,
        "mode_source": source,
        "engine_supports": engines.of(name).supports_seamless,
        "deploy": (
            {
                "phase": found.get("phase"),
                "serving": found.get("serving"),
                "target": found.get("target"),
                "previous": found.get("before"),
                "started_at": found.get("started_at"),
                "switch": (job.details.get("switch") if job is not None else None),
                "job": found.get("job"),
                "kind": found.get("kind") or "relay",
                "hold": found.get("hold"),
            }
            if found
            else None
        ),
        "previous_code": (
            {"commit": kept.get("commit"), "kept_until": kept.get("until"), "rollback_possible": True} if kept else None
        ),
    }
