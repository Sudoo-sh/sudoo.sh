"""Guided move from Odoo.sh (private proposal, not an enabled feature): bring a project's branches over one by one.

Nothing here talks to Odoo.sh. The person downloads one backup file per branch from their own Odoo.sh and uploads it
here (instances/imports.py: a zip with dump.sql and filestore, in resumable pieces). This module keeps the plan and
the order, and asks the import and the checks of the panel to do the work.

One document per move (collection "odoosh_moves"). It names the project and has one step per branch:

    branch            the repository branch (the instance following it receives the file)
    stage             the Sudoo stage the branch gets (development, staging or production), proposed from the
                      branch's recorded stage and changed by the person; it is written into the project when the
                      branch's import starts, not before
    file              the upload attached to the branch and what the check found (Odoo version, format, size)
    state             waiting -> file_ready -> importing -> imported -> healthy
                      waiting|failed -> pulling   the panel pulls the branch over SSH (odoosh_ssh.py); when the pull is
                                                  done its upload is attached and the step is file_ready; a failed
                                                  pull puts it back to waiting with the reason
                      importing -> failed        the import job failed (the file stays attached; try again)
                      imported  -> needs_attention  a health check failed
                      waiting|file_ready -> skipped  the person leaves the branch out

Order: development, then staging, then production last. Production starts only when every other branch is healthy or
skipped, the person typed "production" (confirm_production), and, for an Enterprise project, Enterprise is available
for the branch's version. The move ends with a cut-over checklist the person ticks; "done" needs every item ticked
and production healthy. The state is stored before each step, so a restart of the panel loses nothing.

Each branch is imported with the existing import job (imports.import_database): the instance's current state is
saved first and the dump replaces the database and the filestore. Outside production the copy is neutralised by
default; in production it is not, unless the person asks. Health checks (Driver.health) say whether Odoo answers and
the database is there; they do not judge the data.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Mapping
from typing import Any

from sudoo import projects
from sudoo.config import settings
from sudoo.core import audit
from sudoo.core.shared import SharedLock
from sudoo.instances import imports, stages, store
from sudoo.storage import storage

COLLECTION = "odoosh_moves"
ACTIVE = ("planned", "running")
ORIGIN = "odoosh"  # projects.create(origin=...) of a project made by the move from Odoo.sh
_LOCK = SharedLock("odoosh-moves")
_ORDER = {stages.DEVELOPMENT: 0, stages.STAGING: 1, stages.PRODUCTION: 2}
CHECKLIST = ("users", "mail", "scheduled", "payments", "address", "backups", "old_side")
"""The cut-over checklist, in the order shown. The words are in the web app (EN and AR); the keys are stored."""
FINISHED = ("healthy", "skipped")


class MoveError(Exception):
    """The move cannot be changed now: (HTTP status, sentence for people)."""

    def __init__(self, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


class Driver:
    """What the move asks of the rest of the panel; tests replace it."""

    def instance_of(self, project_id: str, branch: str) -> str | None:
        found = sorted(projects.by_branch(project_id).get(branch, []))
        return found[0] if found else None

    def version_of(self, instance: str) -> str:
        return store.read_env(instance)["ODOO_VERSION"]

    def upload(self, instance: str, upload_id: str, user: str) -> dict[str, Any] | None:
        meta = imports.get(upload_id, instance, user)
        return None if meta is None else meta | {"complete": meta["received"] == meta["size"]}

    def check_file(self, meta: dict[str, Any], version: str) -> dict[str, Any]:
        return imports.check_file(meta, version)

    def report(
        self, instance: str, upload_id: str, user: str, version: str, repository: str | None = None,
        branch: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """What the attached file holds, read without importing (projects/odoosh_check.py)."""
        from sudoo.projects import odoosh_check

        meta = self.upload(instance, upload_id, user)
        if meta is None:
            raise imports.ImportProblem("The uploaded file is gone. Upload it again.")
        return odoosh_check.check(meta, instance, version, repository, branch)

    def rebind(self, upload_id: str, old: str, new: str) -> bool:
        return imports.rebind(upload_id, old, new)

    def start_upload(self, holder_name: str, user: str, file_name: str, size: int) -> dict[str, Any]:
        return imports.start(holder_name, user, file_name, size)

    def start_pull(self, project_id: str, branch: str, holder_name: str, user: str) -> None:
        from sudoo.projects import odoosh_ssh

        try:
            odoosh_ssh.start_pull(project_id, branch, holder_name, user)
        except odoosh_ssh.SshError as problem:
            raise MoveError(problem.message, problem.status) from problem

    def pull_status(self, project_id: str, branch: str) -> dict[str, Any] | None:
        from sudoo.projects import odoosh_ssh

        return odoosh_ssh.pull_status(project_id, branch)

    def enterprise_problem(self, version: str) -> str | None:
        from sudoo import addons

        return None if addons.available(version) else f"Enterprise add-ons are not available for Odoo {version}."

    def apply_stage(self, project_id: str, branch: str, stage: str) -> None:
        projects.record_branch(project_id, branch, stage=stage)

    def start_import(
        self, instance: str, upload_id: str, user: str, neutralize: bool, uploader: str | None = None
    ) -> str:
        from sudoo.core import jobs
        from sudoo.limits import quotas

        with quotas.LOCK:
            job = jobs.start(
                instance, "Import a database", "restore", imports.import_database, instance, upload_id,
                uploader or user, neutralize, user=user, holds_slot=True,
            )  # fmt: skip
        return str(job.id)

    def job_state(self, job_id: str) -> tuple[str, str]:
        """("running" | "done" | "failed", the reason when failed)."""
        from sudoo.core import jobs

        job = jobs.find(job_id)
        if job is None:
            return "failed", "The import job is gone (the panel restarted). Try the import again."
        if job.status == "success":
            return "done", ""
        if job.status == "failed":
            why = (job.failure or {}).get("reason") or job.failed_step() or "The import failed."
            return "failed", str(why)[:280]
        return "running", ""

    def health(self, instance: str) -> list[dict[str, Any]]:
        from sudoo.instances import odoo

        env = store.read_env(instance)
        databases = odoo.databases(instance)
        return [
            {"check": "database", "ok": bool(databases)},
            {"check": "odoo_answers", "ok": bool(odoo.answers(env))},
        ]


driver: Driver = Driver()


# ------------------------------------------------------------------------------------------------ the documents


def get(move_id: str) -> dict[str, Any] | None:
    found = storage().get(COLLECTION, move_id)
    return dict(found) if found else None


def of_project(project_id: str) -> list[dict[str, Any]]:
    found = [dict(d) for d in storage().all(COLLECTION).values() if d.get("project") == project_id]
    return sorted(found, key=lambda d: float(d.get("created") or 0), reverse=True)


def active(project_id: str) -> dict[str, Any] | None:
    return next((d for d in of_project(project_id) if d.get("state") in ACTIVE), None)


def _save(doc: dict[str, Any]) -> None:
    doc["updated"] = int(time.time())
    storage().put(COLLECTION, str(doc["id"]), doc)


def _audit(doc: dict[str, Any], event: str, actor: str, ok: bool = True, detail: str = "") -> None:
    audit.record(actor, None, event, instance=None, ok=ok, detail=detail[:280])


def _open(move_id: str) -> dict[str, Any]:
    doc = get(move_id)
    if doc is None:
        raise MoveError("There is no such move.", 404)
    if doc["state"] not in ACTIVE:
        raise MoveError("This move is over.")
    return doc


def holder(doc: Mapping[str, Any]) -> str:
    """The name uploads of a move's branches that have no instance yet are bound to (imports.py binds an upload to
    an instance name; this is never the name of an instance)."""
    return "move:" + str(doc["id"])


def _bind(doc: dict[str, Any], step: dict[str, Any]) -> None:
    """A branch whose instance has been made since the plan: the step takes it, and the file that arrived before it
    moves under the instance's name (the caller saves the document)."""
    if step["instance"]:
        return
    found = driver.instance_of(str(doc["project"]), str(step["branch"]))
    if not found:
        return
    if step["file"] and not driver.rebind(step["file"]["upload"], holder(doc), found):
        step.update(file=None, state="waiting", error="The uploaded file is gone. Upload it again.")
    step["instance"] = found


def _step(doc: dict[str, Any], branch: str) -> dict[str, Any]:
    found = next((s for s in doc["steps"] if s["branch"] == branch), None)
    if found is None:
        raise MoveError("This project has no such branch in the move.", 404)
    _bind(doc, found)
    return found


# ------------------------------------------------------------------------------------------------ planning


def start(project_id: str, actor: str, *, now: float | None = None) -> dict[str, Any]:
    """Plan the move: one step per branch of the project that has an instance. Raises MoveError."""
    now = time.time() if now is None else now
    project = projects.get(project_id)
    if project is None:
        raise MoveError("This project does not exist.", 404)
    grouped = projects.by_branch(project_id)
    branches = sorted(b for b, members in grouped.items() if b and members)
    if project.get("origin") == ORIGIN:  # a project made for the move: its branches have no instance yet
        branches = sorted(set(branches) | {b for b in project.get("branches") or {} if b})
    if not branches:
        raise MoveError("This project has no branch with an instance yet. Create the branches first.", 409)
    steps: list[dict[str, Any]] = []
    for branch in branches:
        stage = projects.branch_stage(project, branch, grouped.get(branch, []))
        steps.append(
            {
                "branch": branch, "instance": driver.instance_of(project_id, branch), "stage": stage,
                "version": projects.branch_version(project, branch), "file": None, "state": "waiting",
                "job": None, "error": None, "health": [], "neutralize": None,
            }
        )  # fmt: skip
    steps.sort(key=lambda s: (_ORDER.get(s["stage"], 0), s["branch"]))
    with _LOCK:
        if active(project_id) is not None:
            raise MoveError("A move from Odoo.sh is already in progress for this project.")
        doc: dict[str, Any] = {
            "id": uuid.uuid4().hex[:12], "project": project_id, "state": "planned", "actor": actor, "created": now,
            "edition": str(project.get("edition") or "community"), "steps": steps, "enterprise": None,
            "confirm_production": False, "checklist": dict.fromkeys(CHECKLIST, False), "error": None,
        }  # fmt: skip
        _save(doc)
    _audit(doc, "odoo.sh move planned", actor, detail=f"{project_id}: {len(steps)} branches")
    return doc


def start_upload(move_id: str, actor: str, branch: str, file_name: str, size: int) -> dict[str, Any]:
    """Start the upload of a branch's file before its instance exists. The upload is bound to the move."""
    with _LOCK:
        doc = _open(move_id)
        step = _step(doc, branch)
        name = step["instance"] or holder(doc)
        _save(doc)
    try:
        return driver.start_upload(name, actor, file_name, size)
    except imports.ImportProblem as problem:
        raise MoveError(str(problem), 413 if size > imports.max_bytes() else 400) from problem


def set_stage(move_id: str, branch: str, stage: str, actor: str) -> dict[str, Any]:
    """Change the stage a branch gets. Only before its import starts; the order of the steps follows."""
    with _LOCK:
        doc = _open(move_id)
        step = _step(doc, branch)
        if stage not in stages.STAGES:
            raise MoveError("The stage is development, staging or production.", 400)
        if step["state"] not in ("waiting", "file_ready", "skipped"):
            raise MoveError("This branch is being imported or is imported already; its stage stays.")
        step["stage"] = stage
        doc["steps"].sort(key=lambda s: (_ORDER.get(s["stage"], 0), s["branch"]))
        doc["confirm_production"] = False  # the plan changed: the typed confirmation is asked again
        _save(doc)
    return doc


def attach_file(move_id: str, branch: str, upload_id: str, actor: str, uploader: str | None = None) -> dict[str, Any]:
    """Attach a finished upload to a branch and check it (zip slip, dump.sql, Odoo version). `uploader`: who the
    upload was started by when that is not `actor` (an upload link, projects/odoosh_link.py)."""
    with _LOCK:
        doc = _open(move_id)
        step = _step(doc, branch)
        _attach(doc, step, upload_id, actor, uploader)
    return doc


def _attach(doc: dict[str, Any], step: dict[str, Any], upload_id: str, actor: str, uploader: str | None) -> None:
    """The work of attach_file on an open document (the caller holds the lock); saves the document."""
    if step["state"] in ("importing", "imported", "healthy"):
        raise MoveError("This branch has its database already.")
    instance = step["instance"] or holder(doc)  # a branch without an instance yet keeps its file under the move
    meta = driver.upload(instance, upload_id, uploader or actor)
    if meta is None:
        raise MoveError("This upload does not exist (any more). Upload the file again.", 404)
    if not meta.get("complete"):
        raise MoveError("The upload is not complete yet. Let it finish.", 409)
    try:
        found = driver.check_file(meta, driver.version_of(instance) if step["instance"] else step["version"])
    except imports.ImportProblem as problem:
        step.update(file=None, state="waiting", error=str(problem))
        _save(doc)
        raise MoveError(str(problem), 400) from problem
    step.update(
        file={"upload": upload_id, "name": meta["file_name"], "size": meta["size"], "version": found.get("version"),
              "uploader": uploader},
        state="file_ready", error=None,
    )  # fmt: skip
    _save(doc)


def pull(move_id: str, branch: str, actor: str) -> dict[str, Any]:
    """Pull the branch's database and filestore over SSH (Task 109). The pull runs in the background; refresh()
    attaches its upload when it is done. Needs the SSH route turned on, a key and the branch's address."""
    with _LOCK:
        doc = _open(move_id)
        step = _step(doc, branch)
        if step["state"] not in ("waiting", "failed", "file_ready"):
            raise MoveError("This branch is being imported or is imported already.")
        driver.start_pull(str(doc["project"]), branch, step["instance"] or holder(doc), actor)
        step.update(state="pulling", error=None, file=None, pull_by=actor)
        _save(doc)
    return doc


def _settle_pull(doc: dict[str, Any], step: dict[str, Any]) -> None:
    found = driver.pull_status(str(doc["project"]), str(step["branch"]))
    if found is None or found.get("state") == "running":
        return
    if found.get("state") == "done" and found.get("upload"):
        try:
            _attach(doc, step, str(found["upload"]["id"]), str(step.get("pull_by") or doc.get("actor")), None)
        except MoveError as problem:
            step.update(state="waiting", error=problem.message)
    else:
        step.update(state="waiting", error=str(found.get("error") or "The pull failed."))
    step.pop("pull_by", None)


def check_file_report(move_id: str, branch: str, actor: str) -> dict[str, Any]:
    """Read the file attached to a branch (no import, nothing restored) and keep what it holds on the step."""
    with _LOCK:
        doc = _open(move_id)
        step = _step(doc, branch)
        if not step.get("file") or step["state"] not in ("file_ready", "failed"):
            raise MoveError("Attach a checked file to this branch first.")
        try:
            step["report"] = driver.report(
                step["instance"] or holder(doc),
                step["file"]["upload"],
                step["file"].get("uploader") or actor,
                step["version"],
                (projects.get(doc["project"]) or {}).get("repository") or None,
                branch,
            )
        except imports.ImportProblem as problem:
            raise MoveError(str(problem), 400) from problem
        step["report"]["at"] = int(time.time())
        _save(doc)
    _audit(doc, "odoo.sh move: file read", actor, detail=branch)
    return doc


def missing_modules(doc: dict[str, Any]) -> dict[str, Any]:
    """The custom modules the files need and the repository does not have, per branch; `checked` lists the branches
    whose file was read, `unknown` those whose list of Odoo's modules is not known here."""
    per: dict[str, list[str]] = {}
    checked: list[str] = []
    unknown: list[str] = []
    for step in doc["steps"]:
        report = step.get("report")
        if not report or step["state"] == "skipped":
            continue
        checked.append(step["branch"])
        if report.get("missing") is None:
            unknown.append(step["branch"])
        elif report["missing"]:
            per[step["branch"]] = list(report["missing"])
    return {"missing": per, "checked": checked, "unknown": unknown, "policy": settings.odoosh_missing_modules_policy}


def skip(move_id: str, branch: str, actor: str) -> dict[str, Any]:
    with _LOCK:
        doc = _open(move_id)
        step = _step(doc, branch)
        if step["state"] not in ("waiting", "file_ready", "failed"):
            raise MoveError("Only a branch that is not imported yet can be left out.")
        step.update(state="skipped", error=None)
        _save(doc)
    _audit(doc, "odoo.sh move: branch left out", actor, detail=branch)
    return doc


def check_enterprise(move_id: str) -> dict[str, Any]:
    """Whether Enterprise add-ons are available for every version in the move (only for an Enterprise project)."""
    with _LOCK:
        doc = _open(move_id)
        if doc["edition"] != "enterprise":
            doc["enterprise"] = {"needed": False, "ok": True, "message": ""}
        else:
            problems = sorted({p for s in doc["steps"] if (p := driver.enterprise_problem(s["version"]))})
            doc["enterprise"] = {"needed": True, "ok": not problems, "message": " ".join(problems)}
        _save(doc)
    return doc


# ------------------------------------------------------------------------------------------------ importing


def confirm_production(move_id: str, typed: str, actor: str) -> dict[str, Any]:
    with _LOCK:
        doc = _open(move_id)
        if typed != stages.PRODUCTION:
            raise MoveError('Type "production" to confirm.', 400)
        if not any(s["stage"] == stages.PRODUCTION and s["state"] != "skipped" for s in doc["steps"]):
            raise MoveError("No branch of this move is production.")
        doc["confirm_production"] = True
        _save(doc)
    _audit(doc, "odoo.sh move: production confirmed", actor)
    return doc


def _blockers(doc: dict[str, Any], step: dict[str, Any]) -> list[str]:
    reasons: list[str] = []
    if not step["instance"]:
        reasons.append("This branch has no instance yet: create it first.")
    if step["state"] not in ("file_ready", "failed"):
        reasons.append("This branch has no checked file, or is already imported.")
    elif step["state"] == "failed" and not step["file"]:
        reasons.append("The file is gone. Upload it again.")
    if doc["edition"] == "enterprise":
        found = doc.get("enterprise")
        if not found:
            reasons.append("Check that Enterprise is available first.")
        elif not found["ok"]:
            reasons.append(found["message"])
    if step["stage"] == stages.PRODUCTION:
        waiting = [s["branch"] for s in doc["steps"] if s["stage"] != stages.PRODUCTION and s["state"] not in FINISHED]
        if waiting:
            reasons.append("Production comes last. Still to do: " + ", ".join(waiting) + ".")
        if not doc["confirm_production"]:
            reasons.append('Production needs your confirmation: type "production".')
        if settings.odoosh_missing_modules_policy == "block":
            found = missing_modules(doc)
            unread = [
                s["branch"] for s in doc["steps"] if s["state"] in ("file_ready", "failed") and not s.get("report")
            ]
            if unread:
                reasons.append("Read the files first (Check my file): " + ", ".join(unread) + ".")
            for branch, names in sorted(found["missing"].items()):
                reasons.append(f"Modules missing from the repository ({branch}): " + ", ".join(names[:20]) + ".")
    return reasons


def import_branch(move_id: str, branch: str, actor: str, neutralize: bool | None = None) -> dict[str, Any]:
    """Start the import of one branch's file. Raises MoveError with what is missing."""
    with _LOCK:
        doc = _open(move_id)
        step = _step(doc, branch)
        reasons = _blockers(doc, step)
        if reasons:
            raise MoveError(" ".join(reasons), 409)
        production = step["stage"] == stages.PRODUCTION
        flag = (not production) if neutralize is None else bool(neutralize)
        driver.apply_stage(doc["project"], branch, step["stage"])
        job = driver.start_import(
            step["instance"], step["file"]["upload"], actor, flag, uploader=step["file"].get("uploader")
        )
        step.update(state="importing", job=job, error=None, neutralize=flag)
        doc["state"] = "running"
        _save(doc)
    _audit(doc, "odoo.sh move: import started" + (" (production)" if production else ""), actor, detail=branch)
    return doc


def refresh(move_id: str) -> dict[str, Any]:
    """Read the state of running imports, then run the health checks of the ones that finished."""
    with _LOCK:
        doc = _open(move_id)
        for step in doc["steps"]:
            _bind(doc, step)
            if step["state"] == "pulling":
                _settle_pull(doc, step)
            if step["state"] == "importing":
                state, reason = driver.job_state(str(step["job"]))
                if state == "done":
                    step["state"] = "imported"
                elif state == "failed":
                    step.update(state="failed", error=reason)
            if step["state"] == "imported":
                checks = driver.health(step["instance"])
                step["health"] = checks
                step["state"] = "healthy" if all(c["ok"] for c in checks) else "needs_attention"
        _save(doc)
    return doc


def recheck(move_id: str, branch: str) -> dict[str, Any]:
    """Run the health checks of a branch again (after the person fixed something)."""
    with _LOCK:
        doc = _open(move_id)
        step = _step(doc, branch)
        if step["state"] not in ("needs_attention", "healthy"):
            raise MoveError("This branch is not imported yet.")
        checks = driver.health(step["instance"])
        step["health"] = checks
        step["state"] = "healthy" if all(c["ok"] for c in checks) else "needs_attention"
        _save(doc)
    return doc


# ------------------------------------------------------------------------------------------------ cut-over


def tick(move_id: str, item: str, done: bool, actor: str) -> dict[str, Any]:
    with _LOCK:
        doc = _open(move_id)
        if item not in CHECKLIST:
            raise MoveError("This is not an item of the checklist.", 400)
        doc["checklist"][item] = bool(done)
        _save(doc)
    return doc


def finish(move_id: str, actor: str) -> dict[str, Any]:
    with _LOCK:
        doc = _open(move_id)
        open_steps = [s["branch"] for s in doc["steps"] if s["state"] not in FINISHED]
        if open_steps:
            raise MoveError("Not finished: " + ", ".join(open_steps) + ".")
        if not any(s["state"] == "healthy" for s in doc["steps"]):
            raise MoveError("No branch was imported.")
        left = [k for k in CHECKLIST if not doc["checklist"].get(k)]
        if left:
            raise MoveError("The cut-over checklist is not complete: " + ", ".join(left) + ".")
        doc["state"] = "done"
        _save(doc)
    _audit(doc, "odoo.sh move finished", actor, detail=doc["project"])
    return doc


def cancel(move_id: str, actor: str) -> dict[str, Any]:
    """Stop the move. Branches already imported stay as they are: nothing is rolled back here (each import kept
    the instance's earlier state for the usual rollback time)."""
    with _LOCK:
        doc = _open(move_id)
        if any(s["state"] == "importing" for s in doc["steps"]):
            raise MoveError("An import is running. Wait for it to end.")
        doc.update(state="cancelled")
        _save(doc)
    _audit(doc, "odoo.sh move cancelled", actor, detail=doc["project"])
    return doc


# ------------------------------------------------------------------------------------------------ the list across projects

OVERVIEW_COLUMNS = ("Project", "Move", "State", "Branch", "Stage", "Branch state", "Waiting on", "Updated")


def waiting_on(doc: dict[str, Any], step: dict[str, Any], link_open: bool) -> str:
    """Who the branch waits for: "client" (the file is not here and a link is out), "member" (the file, a decision or
    an import is theirs to do), "panel" (an import runs) or "" (nothing: finished, skipped or the move is over)."""
    if doc.get("state") not in ACTIVE:
        return ""
    state = step["state"]
    if state == "waiting":
        return "client" if link_open else "member"
    if state in ("file_ready", "failed", "needs_attention", "imported"):
        return "member" if state != "imported" else "panel"
    if state == "importing":
        return "panel"
    return ""


def overview(visible: Any, state: str | None = None, project_id: str | None = None) -> list[dict[str, Any]]:
    """One row per branch of every move whose project `visible(project)` accepts (projects.move there), newest move
    first; `state` filters by the move's state, `project_id` by project. The last step of a move is the branch that
    changed most recently in its order."""
    from sudoo.projects import odoosh_link

    open_links = {
        (d["move"], d["branch"])
        for d in storage().all(odoosh_link.COLLECTION).values()
        if d.get("state") == "open" and float(d.get("expires") or 0) > time.time()
    }
    rows: list[dict[str, Any]] = []
    for doc in sorted(storage().all(COLLECTION).values(), key=lambda d: float(d.get("created") or 0), reverse=True):
        project = projects.get(str(doc.get("project")))
        if project is None or not visible(project):
            continue
        if state and doc.get("state") != state or project_id and doc.get("project") != project_id:
            continue
        for step in doc["steps"]:
            rows.append(
                {
                    "project": doc["project"], "move": doc["id"], "state": doc["state"], "branch": step["branch"],
                    "stage": step["stage"], "branch_state": step["state"], "updated": doc.get("updated"),
                    "waiting_on": waiting_on(doc, step, (doc["id"], step["branch"]) in open_links),
                }
            )  # fmt: skip
    return rows
