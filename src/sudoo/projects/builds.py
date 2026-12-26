"""The history of a project's branches: one build per commit an instance was built from, and what else happened.

Odoo.sh keeps a history per branch; so does the panel. A **build** is recorded when an instance of a project gets code
from its branch: created ("create"), updated by a push (an automatic update or a staging rebuild on push, "push"),
updated by someone (Get latest code, Update submodules: "manual"), or rebuilt from production by hand ("rebuild"). It
starts as "building" when its job starts and ends as

    success     the job succeeded
    warning     the job succeeded, but Odoo's log of the job has WARNING or ERROR lines (module loading), the job
                left a warning note (some modules could not be upgraded), or the tests passed with warnings
    failed      the job failed (an update put back keeps the instance on its previous build), or the build's tests
                failed ("At least one test failed when loading the modules (module_x)"; projects/testing.py)
    dropped     the instance moved on: a newer build of it succeeded, it follows another branch now, or it was deleted
                (only the latest build of an instance is live, as on Odoo.sh)

An update that found nothing new on GitHub is no build: its record is removed when its job ends.

Next to the builds, a branch's timeline has **stage** entries (who moved the branch from which stage to which, with
what the new stage does), **restore** entries (a backup restored into one of its instances, or a restore rolled
back) and **commit** entries (a commit pushed to a branch that builds nothing on new commits,
projects/build_options.py).

When a build starts and ends, its commit's status on GitHub follows (projects/commit_status.py). When its job
succeeded, the build's code checks run beside it and report their summary into the build ("checks"; checks/).

Storage: collection "build_history", one document per project and branch (key "<project id>:<branch>"):
{"project", "branch", "entries": [oldest first]}. Each branch keeps its last PROJECT_BUILDS_KEPT builds (and the
timeline entries since the oldest of them). Every new or changed entry is published as a live "build" event, with the
entry as the API shows it (web/v1/projects.py).
"""

from __future__ import annotations

import re
import threading
import time
import uuid
from collections.abc import Callable, Mapping
from typing import Any

from sudoo import projects
from sudoo.config import settings
from sudoo.core import events, failure, jobs
from sudoo.core.hints import GENERAL_HINT
from sudoo.core.jobs import Job
from sudoo.instances import stages, store, update_retries
from sudoo.projects import app_instances, module_outcome, repository_app
from sudoo.repos import gitrepo
from sudoo.storage import Document, storage

COLLECTION = "build_history"
STATUSES = ("building", "success", "warning", "failed", "dropped")  # builds; commit entries: skipped, included
LIVE = ("success", "warning")  # what a newer build of the instance drops
TRIGGERS = ("create", "push", "manual", "rebuild")
MESSAGES_KEPT = 10  # warning and error lines of Odoo's log kept with a build
STAGE_MEANING = {
    stages.DEVELOPMENT: (
        "Development: for trying changes. New instances get demo data (when the project says so), catch every e-mail "
        "and are deleted when their lifetime ends."
    ),
    stages.STAGING: (
        "Staging: for testing with real data. The instance runs on a neutralised copy of production's data (rebuilt "
        "on push when the project says so) and catches every e-mail."
    ),
    stages.PRODUCTION: (
        "Production: the live database. The instance is kept, never paused when idle, backed up every day, and "
        "sends real e-mail."
    ),
}
# Odoo's log lines: "2026-11-22 10:00:00,123 7 WARNING acme odoo.modules.loading: ..."
_ODOO_LINE = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d+ \d+ (WARNING|ERROR|CRITICAL) \S+ (\S+): (.*)$")

_lock = threading.Lock()
_started: dict[str, dict[str, Any]] = {}  # job id -> what the job started with (project, branch, build, code)
_pending: dict[str, list[str]] = {}  # job id -> commits marked "pending" on GitHub (projects/commit_status.py)
_carried: dict[str, list[str]] = {}  # instance -> those of updates a newer push replaced: its next build reports them


# ---------------------------------------------------------------- the documents


def _key(project_id: str, branch: str) -> str:
    return f"{project_id}:{branch}"


def _limit() -> int:
    return max(1, int(settings.project_builds_kept))


def _trimmed(entries: list[Document]) -> list[Document]:
    """The entries a branch keeps: its last PROJECT_BUILDS_KEPT builds and the timeline entries since the oldest of
    them (at most as many again when the branch has fewer builds)."""
    keep = _limit()
    builds = [e for e in entries if e["type"] == "build"]
    if len(builds) > keep:
        oldest = builds[-keep]
        entries = entries[entries.index(oldest) :]
    others = [e for e in entries if e["type"] != "build"]
    if len(others) > keep:
        drop = {e["id"] for e in others[:-keep]}
        entries = [e for e in entries if e["id"] not in drop]
    return entries


def _change_branch(project_id: str, branch: str, fn: Callable[[list[Document]], list[Document]]) -> list[Document]:
    """Atomically change a branch's entries; returns the entries fn changed or added (for the live events)."""
    touched: list[Document] = []

    def apply(found: Document | None) -> Document | None:
        doc = found or {"project": project_id, "branch": branch, "entries": []}
        before = {e["id"]: dict(e) for e in doc["entries"]}
        entries = _trimmed(fn([dict(e) for e in doc["entries"]]))
        touched.extend(e for e in entries if before.get(e["id"]) != e)
        return {**doc, "entries": entries} if entries else None

    with _lock:
        storage().change(COLLECTION, _key(project_id, branch), apply)
    for entry in touched:
        events.publish("build", entry["id"], None)
    return touched


def _add(entry: Document) -> Document:
    entry = {"id": uuid.uuid4().hex[:12], "at": time.time(), **entry}
    _change_branch(entry["project"], entry["branch"], lambda entries: [*entries, entry])
    return entry


def add_entry(entry: Document) -> Document:
    """Add a timeline entry made elsewhere (a scheduled staging refresh, projects/refresh.py); it is published as a
    live "build" event like every entry."""
    return _add(entry)


def _update(project_id: str, branch: str, entry_id: str, **values: Any) -> None:
    def apply(entries: list[Document]) -> list[Document]:
        return [{**e, **values} if e["id"] == entry_id else e for e in entries]

    _change_branch(project_id, branch, apply)


def set_fix_pull(project_id: str, branch: str, entry_id: str, pull: Document) -> None:
    """Remember the pull request opened with the fix of a failed build (projects/build_fixes.py)."""
    _update(project_id, branch, entry_id, fix_pull=dict(pull))


def set_checks(project_id: str, branch: str, entry_id: str, checks: Mapping[str, Any]) -> None:
    """Keep the summary of a build's code checks with it (checks/results.py)."""
    _update(project_id, branch, entry_id, checks=dict(checks))


def _remove(project_id: str, branch: str, entry_id: str) -> None:
    _change_branch(project_id, branch, lambda entries: [e for e in entries if e["id"] != entry_id])
    events.publish("build", entry_id, {"id": entry_id, "project": project_id, "branch": branch, "removed": True})


def histories(project_id: str) -> dict[str, list[Document]]:
    """{branch: entries, oldest first} of a project."""
    prefix = f"{project_id}:"
    return {
        str(doc["branch"]): list(doc.get("entries") or [])
        for key, doc in storage().all(COLLECTION).items()
        if key.startswith(prefix)
    }


def latest_builds(project_id: str | None = None) -> dict[str, dict[str, Document]]:
    """{project id: {branch: its newest build}} in one look at the histories (the project lists' last deploy);
    `project_id`: that project's only."""
    found: dict[str, dict[str, Document]] = {}
    for key, doc in storage().all(COLLECTION).items():
        if project_id is not None and not key.startswith(f"{project_id}:"):
            continue
        newest = next((e for e in reversed(doc.get("entries") or []) if e.get("type") == "build"), None)
        if newest is not None:
            found.setdefault(str(newest["project"]), {})[str(doc["branch"])] = newest
    return found


def history(project_id: str, branch: str) -> list[Document]:
    """A branch's entries, newest first."""
    doc = storage().get(COLLECTION, _key(project_id, branch)) or {}
    return list(reversed(doc.get("entries") or []))


def builds(project_id: str, per_branch: int) -> dict[str, list[Document]]:
    """{branch: its last `per_branch` builds, newest first} of a project (branches with at least one build)."""
    found: dict[str, list[Document]] = {}
    for branch, entries in histories(project_id).items():
        shown = [e for e in reversed(entries) if e["type"] == "build"][:per_branch]
        if shown:
            found[branch] = shown
    return found


def find(entry_id: str, project_id: str | None = None) -> Document | None:
    """An entry by its id (in one project when given), or None."""
    for key, doc in storage().all(COLLECTION).items():
        if project_id is not None and not key.startswith(f"{project_id}:"):
            continue
        for entry in doc.get("entries") or []:
            if entry["id"] == entry_id:
                return dict(entry)
    return None


def forget_project(project_id: str) -> None:
    """Remove the history of a deleted project."""
    for key in [k for k in storage().all(COLLECTION) if k.startswith(f"{project_id}:")]:
        storage().delete(COLLECTION, key)
    from sudoo.checks import results

    results.forget_project(project_id)


# ---------------------------------------------------------------- timeline entries


def stage_changed(project_id: str, branch: str, before: str, after: str, user: str, reason: str = "") -> None:
    """Record that a branch moved from stage `before` to `after` (nothing when they are the same)."""
    if not project_id or not branch or before == after:
        return
    _add(
        {
            "type": "stage",
            "project": project_id,
            "branch": branch,
            "by": user,
            "from": before,
            "to": after,
            "explanation": STAGE_MEANING.get(after, ""),
            **({"reason": reason} if reason else {}),
        }
    )


NOT_BUILT = "New commit; this branch builds nothing on new commits (its Behaviour upon new commits)."
INCLUDED = "Included in the later update"


def pushes_covered(job: Job) -> int:
    """How many pushes the job's update covers (instances/deploy_queue.py; projects/deploy_windows.py)."""
    queued = job.details.get("queued") or {}
    return max(int(queued.get("pushes") or 0), int(job.details.get("held_pushes") or 0))


def included_total(addons: Any, before: str, after: str) -> int:
    """How many commits an update from `before` to `after` brought, `after` included."""
    from sudoo.core.shell import capture

    found = capture(gitrepo.git(addons, "rev-list", "--count", f"{before}..{after}", "--")).strip()
    return int(found) if found.isdigit() else 0


def included_commits(addons: Any, before: str, after: str) -> list[dict[str, str]]:
    """The commits between `before` and `after` (both excluded: `after` is the build's own), oldest first, the newest
    PUSH_COMMITS_SHOWN of them: those an update included for the pushes that became one (deploy_queue.py)."""
    from sudoo.core.shell import capture

    if not before or not after or before == after:
        return []
    shown = int(settings.push_commits_shown)
    output = capture(gitrepo.git(addons, "log", f"-{shown + 1}", "--format=%H%x1f%s%x1f%an%x1f%cI",
                                 f"{before}..{after}", "--"))  # fmt: skip
    found = []
    for line in output.splitlines():
        sha, subject, author, when = (line.split("\x1f") + ["", "", "", ""])[:4]
        if sha and sha != after:
            found.append({"sha": sha[:7], "full_sha": sha, "subject": subject[:200], "author": author[:100],
                          "when": when})  # fmt: skip
    return list(reversed(found[:shown]))


def record_included(project_id: str, branch: str, build_id: str, instance: str, commits: list[dict[str, str]]) -> None:
    """Show `commits` in the branch's history, just before build `build_id`, as "included in the later update" (the
    pushes a waiting deploy coalesced: one build of the newest head)."""
    if not commits:
        return

    def apply(entries: list[Document]) -> list[Document]:
        index = next((i for i, e in enumerate(entries) if e["id"] == build_id), len(entries))
        known = {(e.get("commit") or {}).get("full_sha") for e in entries if e["type"] == "commit"}
        added = [
            {"id": uuid.uuid4().hex[:12], "at": entries[index]["at"] if index < len(entries) else time.time(),
             "type": "commit", "project": project_id, "branch": branch, "instance": instance, "by": "system",
             "commit": dict(commit), "status": "included", "result": INCLUDED, "build": build_id}
            for commit in commits
            if commit["full_sha"] not in known
        ]  # fmt: skip
        return [*entries[:index], *added, *entries[index:]]

    _change_branch(project_id, branch, apply)


def commit_recorded(project_id: str, branch: str, instance: str, sha: str) -> bool:
    """Record a commit pushed to a branch that builds nothing on new commits (build_options on_new_commit
    "nothing"): a "commit" entry, once per commit. True when it was recorded now."""
    if not project_id or not branch or not sha:
        return False
    entry = {
        "id": uuid.uuid4().hex[:12],
        "at": time.time(),
        "type": "commit",
        "project": project_id,
        "branch": branch,
        "instance": instance,
        "by": "system",
        "commit": {"sha": sha[:7], "full_sha": sha, "subject": "", "author": "", "when": ""},
        "status": "skipped",
        "result": NOT_BUILT,
    }

    def once(entries: list[Document]) -> list[Document]:  # checked in the same write: two reports record it once
        newest = entries[-20:]
        if any(e["type"] in ("commit", "build") and (e.get("commit") or {}).get("full_sha") == sha for e in newest):
            return entries
        return [*entries, entry]

    return bool(_change_branch(project_id, branch, once))


# ---------------------------------------------------------------- builds from jobs


def _where(job: Job) -> tuple[str, str]:
    """(project id, branch) of the job's instance; ("", "") outside every project."""
    if job.kind == "create" and not store.exists(job.instance):
        return str(job.details.get("project") or ""), str(job.details.get("branch") or "")
    if not store.exists(job.instance):
        return "", ""
    env = store.read_env(job.instance)
    return env.get("PROJECT", ""), env.get("GIT_BRANCH", "")


def _code(name: str) -> dict[str, str] | None:
    """The commits checked out in the instance (repository and submodules), or None before it has any."""
    if not store.exists(name):
        return None
    if (apps := app_instances.code_of(name)) is not None:
        return apps
    if not (store.addons_dir(name) / ".git").exists():
        return None
    return gitrepo.snapshot(store.addons_dir(name))


def job_started(job: Job) -> None:
    """jobs.on_start: a job that builds an instance of a project (job.details["build"]: its trigger) starts a build."""
    if jobs.is_panel_job(job.instance):
        return
    project_id, branch = _where(job)
    if not project_id or projects.get(project_id) is None:
        return
    found: dict[str, Any] = {"project": project_id, "branch": branch}
    trigger = job.details.get("build")
    if trigger in TRIGGERS and branch:
        _drop_unfinished(project_id, job.instance)
        entry = _add(
            {
                "type": "build",
                "project": project_id,
                "branch": branch,
                "instance": job.instance,
                "trigger": trigger,
                "status": "building",
                "by": job.user,
                "job": job.id,
                "action": job.action,
                "queued_at": job.started,
                "started_at": time.time(),
                "finished_at": None,
                "commit": None,
                "result": "",
                "messages": [],
                # how a deploy window applied it (projects/deploy_windows.py): {"kind", "by", "reason"}
                **({"deploy": dict(job.details["deploy"])} if job.details.get("deploy") else {}),
                # several pushes in one run: how many, and at its end the commits it covers
                **({"merged": {"pushes": pushes_covered(job), "commits": [], "total": 0}}
                   if pushes_covered(job) > 1 else {}),
            }
        )  # fmt: skip
        found |= {"build": entry["id"], "code": _code(job.instance)}
        _report_start(job, project_id, branch, str(trigger), (found["code"] or {}).get("."))
    with _lock:
        _started[job.id] = found


def _report_start(job: Job, project_id: str, branch: str, trigger: str, before: str | None) -> None:
    """ "pending" on GitHub for the commit the build is about to build (projects/commit_status.py): the branch's head
    on GitHub, unless an update would find nothing new there (the instance has that commit already)."""
    from sudoo.projects import branches as project_branches
    from sudoo.projects import commit_status

    def sha_of() -> str | None:
        project = projects.get(project_id)
        if project is None:
            return None
        heads, _, error = project_branches.heads(project, refresh=True)
        sha = None if error else heads.get(branch)
        if not sha or (trigger in ("push", "manual") and sha == before):
            return None
        with _lock:
            if job.superseded:  # replaced while GitHub was asked: the next build reports it
                _carried.setdefault(job.instance, []).append(sha)
            else:
                _pending.setdefault(job.id, []).append(sha)
        return sha

    commit_status.started(project_id, branch, _stage(project_id, branch, job.instance), sha_of)


def _stage(project_id: str, branch: str, instance: str) -> str:
    """The stage a build is reported under: its instance's, else its branch's."""
    if store.exists(instance):
        return stages.of(store.read_env(instance))
    project = projects.get(project_id)
    return projects.branch_stage(project, branch) if project else stages.DEVELOPMENT


def odoo_messages(log: str) -> tuple[int, int, list[str]]:
    """(warnings, errors, the first lines) of Odoo's log lines in a job's log."""
    warnings = errors = 0
    lines: list[str] = []
    for line in log.splitlines():
        match = _ODOO_LINE.match(line.strip())
        if not match:
            continue
        if match[1] == "WARNING":
            warnings += 1
        else:
            errors += 1
        if len(lines) < MESSAGES_KEPT:
            lines.append(f"{match[1]} {match[2]}: {match[3]}"[:300])
    return warnings, errors, lines


def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


DONE = {
    "create": "Instance created",
    "push": "Built from the pushed commit",
    "manual": "Built from the latest commit",
    "rebuild": "Rebuilt from a new copy of production",
}


AT_LEAST_ONE = "At least one test failed when loading the modules."


def outcome(job: Job, trigger: str) -> tuple[str, str, list[str]]:
    """(status, result, messages) of a finished build job. The build's tests (projects/testing.py,
    job.details["tests"]) come first; Odoo's log outside the tests says whether it built with warnings."""
    if job.status == "failed":
        return "failed", (job.hint or GENERAL_HINT)[:500], []
    tests = job.details.get("tests") or {}
    if tests.get("status") == "failed":
        return "failed", str(tests.get("result") or AT_LEAST_ONE)[:500], list(tests.get("messages") or [])
    log = _build_log(job)
    modules = module_outcome.summarise(log, job.details.get("modules_upgrade"))
    missed = module_outcome.not_upgraded(modules) if modules["state"] == "failed" else []
    if missed and settings.build_failed_modules_status == "failed":
        return "failed", _missed(missed), []
    warnings, errors, lines = odoo_messages(log)
    noted = [n["text"] for n in job.notes if n.get("level") == "warning" and n["text"] != tests.get("result")]
    if missed and not (warnings or errors):
        return "warning", _missed(missed), []
    if warnings or errors:
        parts = [_plural(n, w) for n, w in ((warnings, "warning"), (errors, "error")) if n]
        return "warning", f"{' and '.join(parts)} in Odoo's log while loading the modules", lines
    if noted:
        return "warning", noted[0][:500], []
    if tests.get("status") == "warning":
        return "warning", str(tests.get("result"))[:500], list(tests.get("messages") or [])
    done = DONE.get(trigger, "Built")
    return "success", f"{done}. {tests['result']}" if tests.get("result") else done, []


def _build_log(job: Job) -> str:
    """Odoo's log of a build job without its tests' part (the tests' warnings and errors are their own result)."""
    log = job.log
    span = job.details.get("tests_log")
    if span:
        log = [*job.log[: span[0]], *job.log[span[1] :]]
    return "".join(log)


def _missed(modules: list[str]) -> str:
    shown = ", ".join(modules[:5]) + (f" and {len(modules) - 5} more" if len(modules) > 5 else "")
    return (
        f"The code was deployed, but {_plural(len(modules), 'module')} {'was' if len(modules) == 1 else 'were'} "
        f"not upgraded: {shown}."
    )


def modules_summary(job: Job) -> dict[str, Any]:
    """What happened to the modules the build upgraded (projects/module_outcome.py), kept with the build."""
    return module_outcome.summarise(_build_log(job), job.details.get("modules_upgrade"))


def build_failure(job: Job, status: str, result: str) -> dict[str, Any] | None:
    """ "Why it failed" of a failed build (core/failure.py): the job's own when the job failed, else the failing
    tests (the job succeeded, the build did not); None when it did not fail."""
    if status != "failed":
        return None
    if job.failure:
        return dict(job.failure)
    tests = job.details.get("tests") or {}
    step = next((s["title"] for s in job.steps if "test" in s["title"].lower()), None)
    return failure.describe(step, result, "", tests if tests.get("status") == "failed" else None)


TEST_KEYS = ("status", "tests", "failed", "errors", "warnings", "modules")


def tests_summary(report: Mapping[str, Any]) -> dict[str, Any]:
    """What a build keeps of its tests' report (projects/testing.py): the status and the counts, the modules with a
    failing test."""
    found = {key: report.get(key) for key in TEST_KEYS}
    return found | {"modules": list(found["modules"] or [])[:20]}


def job_ended(job: Job) -> None:
    """jobs.on_end: finish the job's build; record restores; drop builds of instances that moved on or are gone."""
    with _lock:
        found = _started.pop(job.id, None)
    if not found:
        return
    project_id, branch = found["project"], found["branch"]
    build_id = found.get("build")
    if build_id:
        _finish(job, project_id, branch, build_id, found.get("code"))
    elif job.kind == "restore" and (branch or projects.no_repository(projects.get(project_id) or {})):
        # (an instance of plain Odoo in a project that has a repository has no branch: no entry under "")
        status, result, _ = outcome(job, "")
        found_failure = build_failure(job, status, result)
        _add(
            {
                "type": "restore",
                "project": project_id,
                "branch": branch,
                "instance": job.instance,
                "by": job.user,
                "job": job.id,
                "action": job.action,
                "status": status if status == "failed" else "success",
                "result": result if status == "failed" else job.action,
                **({"failure": found_failure} if found_failure else {}),
            }
        )
    if job.kind == "delete" and job.status == "success":
        _drop(project_id, job.instance, keep=None, branch=None)
    elif job.kind == "update" and not build_id and store.exists(job.instance):  # switch branch, connect, images
        _drop(project_id, job.instance, keep=None, branch=store.read_env(job.instance).get("GIT_BRANCH", ""))


def _take_pending(job: Job) -> list[str]:
    """The commits marked "pending" on GitHub for this build, and for those of the instance it replaced."""
    with _lock:
        return [*_carried.pop(job.instance, []), *_pending.pop(job.id, [])]


def _finish(job: Job, project_id: str, branch: str, build_id: str, code_before: dict[str, str] | None) -> None:
    trigger = str(job.details.get("build"))
    if job.superseded:  # a newer push replaced it before anything changed: the update that follows is the build
        _remove(project_id, branch, build_id)
        with _lock:
            _carried.setdefault(job.instance, []).extend(_pending.pop(job.id, []))
        return
    code_after = _code(job.instance)
    if job.status == "success" and job.kind == "update" and code_before is not None and code_after == code_before:
        _remove(project_id, branch, build_id)  # nothing new on GitHub: no build
        pending = _take_pending(job)
        if pending:  # never left "pending" on GitHub
            from sudoo.projects import commit_status

            stage = _stage(project_id, branch, job.instance)
            commit_status.finished(project_id, branch, stage, "success", "Nothing new to build", pending)
        return
    commit = None
    project = projects.get(project_id) or {}
    if repository_app.framework_of(project):  # there also when the creation failed and nothing of the instance is left
        failed = job.status == "failed"
        sha = (failed and app_instances.tried(job.details, project)) or repository_app.commit_of(job.instance)
        commit = app_instances.commit(project, sha) if sha else None
    elif store.exists(job.instance):  # a failed update was put back: the commit it tried is the one fetched
        commit = gitrepo.commit(store.addons_dir(job.instance), "@{upstream}" if job.status == "failed" else "HEAD")
    status, result, messages = outcome(job, trigger)
    found_failure = build_failure(job, status, result)
    _update(
        project_id,
        branch,
        build_id,
        status=status,
        result=result,
        messages=messages,
        **({"failure": found_failure} if found_failure else {}),
        finished_at=job.finished or time.time(),
        modules=modules_summary(job),
        **({"commit": commit} if commit else {}),
        **({"tests": tests_summary(job.details["tests"])} if job.details.get("tests") else {}),
        # how the new code was switched in (instances/seamless.py)
        **({"switch": dict(job.details["switch"])} if isinstance(job.details.get("switch"), dict) else {}),
    )
    pushes = pushes_covered(job)
    if pushes > 1 and commit and code_before and store.exists(job.instance):
        try:  # several pushes became this one build: the commits it included
            addons = app_instances.history_folder(job.instance) or store.addons_dir(job.instance)
            sha = str(commit.get("full_sha") or "")
            before = str(code_before.get(".") or "")
            found_commits = included_commits(addons, before, sha)
            total = max(included_total(addons, before, sha), len(found_commits) + 1) if before else 1
            _update(project_id, branch, build_id,
                    merged={"pushes": pushes, "commits": [*found_commits, dict(commit)], "total": total})  # fmt: skip
            record_included(project_id, branch, build_id, job.instance, found_commits)
        except Exception as error:  # noqa: BLE001 - the build's result stands whatever happens to this list
            job.write(f"Could not list the commits the update included: {error!r}\n")
    # tell who pushed, once for each commit (projects/push_failed.py): when it is tried again, after the last try
    if found_failure and trigger == "push" and not update_retries.will_try(job.instance, job.id):
        from sudoo.projects import push_failed

        try:
            notified = push_failed.notify(job, project_id, branch, commit, found_failure)
        except Exception as error:  # noqa: BLE001 - the build's result stands whatever happens to the e-mail
            job.write(f"Could not e-mail who pushed: {error!r}\n")
            notified = {"emailed": False, "reason": "mail_failed"}
        _update(project_id, branch, build_id, notified=notified)
    if status in LIVE:
        _drop(project_id, job.instance, keep=build_id, branch=None)
    if job.status == "success" and store.exists(job.instance):  # its code checks report beside it (checks/)
        from sudoo.checks import runner

        try:
            runner.schedule(job.instance, project_id, branch, build_id)
        except Exception as error:  # noqa: BLE001 - the build's result stands whatever happens to its checks
            job.write(f"The code checks could not start: {error!r}\n")
    from sudoo.projects import commit_status

    pending = _take_pending(job)
    shas = [sha for sha in [str((commit or {}).get("full_sha") or ""), *pending] if sha]
    commit_status.finished(
        project_id, branch, _stage(project_id, branch, job.instance), status, result, shas,
        tests_failed=(job.details.get("tests") or {}).get("status") == "failed",
        failure=found_failure,
    )  # fmt: skip


def _drop(project_id: str, instance: str, keep: str | None, branch: str | None) -> None:
    """Mark the live (or unfinished) builds of `instance` dropped: every one but `keep`; with `branch`, only those of
    other branches (the instance follows `branch` now)."""
    now = time.time()
    for other in histories(project_id):
        if branch is not None and other == branch:
            continue

        def apply(entries: list[Document]) -> list[Document]:
            return [
                (
                    {**e, "status": "dropped", "dropped_at": now}
                    if e["type"] == "build"
                    and e.get("instance") == instance
                    and e["id"] != keep
                    and e.get("status") in (*LIVE, "building")
                    else e
                )
                for e in entries
            ]

        _change_branch(project_id, other, apply)


def _drop_unfinished(project_id: str, instance: str) -> None:
    """Builds of `instance` still "building" when a new one starts were cut off (the panel restarted)."""
    _drop_building(lambda key: key.startswith(f"{project_id}:"), instance)


def _drop_building(wanted: Callable[[str], bool], instance: str | None) -> None:
    now = time.time()
    for key, doc in storage().all(COLLECTION).items():
        if not wanted(key) or not any(
            e.get("status") == "building" and (instance is None or e.get("instance") == instance)
            for e in doc.get("entries") or []
        ):
            continue

        def apply(entries: list[Document]) -> list[Document]:
            return [
                (
                    {**e, "status": "dropped", "dropped_at": now, "result": e.get("result") or CUT_OFF}
                    if e.get("status") == "building" and (instance is None or e.get("instance") == instance)
                    else e
                )
                for e in entries
            ]

        _change_branch(str(doc["project"]), str(doc["branch"]), apply)


CUT_OFF = "The panel restarted before this build finished."


def listen() -> None:
    """Follow jobs (called once when the panel starts). Builds left "building" by a restart are dropped."""
    _drop_building(lambda key: True, None)
    from sudoo.checks import results

    results.cut_off()
    jobs.on_start(job_started)
    jobs.on_end(job_ended)
