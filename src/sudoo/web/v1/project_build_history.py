"""Project build and branch history response formatting and routes."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from flask import Blueprint, Response, abort, g, request

from sudoo import account_pictures, projects
from sudoo.config import settings
from sudoo.projects import access, build_fixes, builds

from .. import validation as check
from ..security import log
from .resources import failure_resource, failure_without_log
from .responses import PREFIX, iso, ok

PER_BRANCH_DEFAULT = 10
HISTORY_PAGE_DEFAULT = 50
HISTORY_PAGE_MAX = 200


def _duration(start: Any, end: Any) -> int | None:
    if not start or not end:
        return None
    return max(0, round(float(end) - float(start)))


def history_resource(entry: Mapping[str, Any]) -> dict[str, Any]:
    """An entry of a branch's history (projects/builds.py) as the API shows it: a build, a stage change or a
    restore."""
    base = f"{PREFIX}/projects/{entry['project']}"
    resource: dict[str, Any] = {
        "id": entry["id"],
        "type": entry["type"],
        "project": entry["project"],
        "branch": entry["branch"],
        "at": iso(entry.get("at")),
        "by": entry.get("by") or None,
        "by_picture_url": account_pictures.address(str(entry["by"])) if entry.get("by") else None,
    }
    job_id = entry.get("job")
    links: dict[str, Any] = {"self": f"{base}/builds/{entry['id']}"}
    if entry["type"] == "commit":  # a commit of a branch that builds nothing on new commits
        commit = entry.get("commit") or None
        resource |= {
            "instance": entry.get("instance"),
            "status": entry.get("status") or "skipped",
            "result": entry.get("result") or "",
            "commit": (
                {key: commit.get(key) or "" for key in ("sha", "full_sha", "subject", "author", "when")}
                if commit
                else None
            ),
        }
        links["instance"] = f"{PREFIX}/instances/{entry.get('instance')}" if entry.get("instance") else None
    elif entry["type"] == "stage":
        resource |= {
            "from": entry.get("from"),
            "to": entry.get("to"),
            "explanation": entry.get("explanation") or "",
            "reason": entry.get("reason") or None,
        }
    else:
        resource |= {
            "instance": entry.get("instance"),
            "status": entry.get("status"),
            "action": entry.get("action") or None,
            "result": entry.get("result") or "",
            "job": job_id or None,
            # why it failed: the step, the reason and only the lines that explain it (core/failure.py)
            "failure": failure_resource(entry.get("failure")) if entry.get("status") == "failed" else None,
            "notified": entry.get("notified") or None,
        }
        links["instance"] = f"{PREFIX}/instances/{entry.get('instance')}" if entry.get("instance") else None
    if entry["type"] == "build":
        commit = entry.get("commit") or None
        resource |= {
            "trigger": entry.get("trigger"),
            "commit": (
                {key: commit.get(key) or "" for key in ("sha", "full_sha", "subject", "author", "when")}
                if commit
                else None
            ),
            "queued_at": iso(entry.get("queued_at")),
            "started_at": iso(entry.get("started_at")),
            "finished_at": iso(entry.get("finished_at")),
            "duration_seconds": _duration(entry.get("started_at"), entry.get("finished_at")),
            "dropped_at": iso(entry.get("dropped_at")),
            "messages": list(entry.get("messages") or []),
            "tests": _tests(entry.get("tests")),
            # the modules the build upgraded, next to its code (projects/module_outcome.py); None for older builds
            "modules": dict(entry["modules"]) if isinstance(entry.get("modules"), Mapping) else None,
            # the summary of its code checks (checks/results.py): None when none ran
            "checks": checks_summary(entry.get("checks")),
            # how the new code was switched in (instances/seamless.py): None for builds that did not try
            "switch": switch_resource(entry.get("switch")),
            # several pushes in one run (instances/deploy_queue.py): None for a build of one push
            "merged": merged_resource(entry.get("merged")),
        }
        links["checks"] = f"{base}/builds/{entry['id']}/checks"
    links["job"] = f"{PREFIX}/jobs/{job_id}" if job_id else None
    resource["links"] = links
    return resource


COMMIT_KEYS = ("sha", "full_sha", "subject", "author", "when")


def merged_resource(found: Any) -> dict[str, Any] | None:
    """The pushes one build covers: {"pushes": how many, "commits": oldest first, the build's own last (at most
    PUSH_COMMITS_SHOWN and that one; empty until the build ends), "total": every commit, listed or not}."""
    if not isinstance(found, Mapping):
        return None
    commits = [{key: str(c.get(key) or "") for key in COMMIT_KEYS} for c in found.get("commits") or []]
    return {"pushes": int(found.get("pushes") or 0), "commits": commits, "total": int(found.get("total") or 0)}


def switch_resource(found: Any) -> dict[str, Any] | None:
    """How a build's new code was switched in (instances/seamless.py): {"mode": "seamless", "rehearse_then_hold" (an
    upgrade, instances/seamless_upgrade.py) or "restart", "phases": [{"id", "status", "started_at", "finished_at"}],
    "downtime_seconds" (an upgrade: how long visitors were held), "fallback_reason", "estimate_seconds" (an upgrade's
    rehearsal)}; None when the build did not try a seamless update."""
    if not isinstance(found, Mapping):
        return None
    phases = [
        {
            "id": str(phase.get("id")),
            "status": str(phase.get("status")),
            "started_at": iso(phase.get("started_at")),
            "finished_at": iso(phase.get("finished_at")),
        }
        for phase in found.get("phases") or []
        if isinstance(phase, Mapping)
    ]
    downtime = found.get("downtime_seconds")
    estimate = found.get("estimate_seconds")
    return {
        "mode": found.get("mode") if found.get("mode") in ("seamless", "rehearse_then_hold", "restart") else "restart",
        "phase": found.get("phase") or None,
        "phases": phases,
        "downtime_seconds": float(downtime) if isinstance(downtime, int | float) else None,
        "fallback_reason": found.get("fallback_reason") or None,
        "estimate_seconds": estimate if isinstance(estimate, int) and not isinstance(estimate, bool) else None,
    }


def _tests(found: Any) -> dict[str, Any] | None:
    """A build's tests (projects/builds.tests_summary): status, counts and the modules with a failing test; None
    when the build ran none."""
    if not isinstance(found, Mapping):
        return None
    counts = {key: int(found.get(key) or 0) for key in ("tests", "failed", "errors", "warnings")}
    return {"status": found.get("status") or "success", **counts, "modules": list(found.get("modules") or [])}


CHECK_KEYS = ("total", "passed", "warnings", "not_run", "unavailable")


def checks_summary(found: Any) -> dict[str, Any] | None:
    """A build's code checks as lists show them: the status (running, pass, warning, unavailable) and the counts."""
    if not isinstance(found, Mapping):
        return None
    return {"status": found.get("status") or "running", **{key: int(found.get(key) or 0) for key in CHECK_KEYS}}


def _sees(project: Mapping[str, Any], branch: str) -> bool:
    return access.sees_branch(g.user, project, branch)


def _shown(project: Mapping[str, Any], branch: str, resource: dict[str, Any]) -> dict[str, Any]:
    """A history entry for someone who may not read the branch's logs (production for developers): the step and
    the reason of a failure, without its lines, its messages or its job."""
    if access.allowed(g.user, "instances.logs", project, branch):
        return resource
    resource["failure"] = failure_without_log(resource.get("failure"))
    if "messages" in resource:
        resource["messages"] = []
    if isinstance(resource.get("modules"), dict):  # the names stay; the log lines go
        resource["modules"] = {**resource["modules"], "view_errors": [], "schema_errors": []}
    resource["job"] = None
    resource.setdefault("links", {})["job"] = None
    return resource


def build_event(entry_id: str) -> dict[str, Any] | None:
    """A "build" live event: the entry as the API shows it, or None when it is gone."""
    entry = builds.find(entry_id)
    return history_resource(entry) if entry else None


def register(
    blueprint: Blueprint,
    _project: Callable[[str], Mapping[str, Any]],
    _branch: Callable[[str], str],
    _refuse_unless: Callable[[str, Mapping[str, Any], str, str], None],
    _known_branch: Callable[[Mapping[str, Any], str], None],
) -> None:
    """Keep the existing project blueprint and its project/branch checks."""

    @blueprint.get("/projects/<project_id>/builds")
    def list_builds(project_id: str) -> Response:
        """The last builds of every branch of the project the caller may see, newest first."""
        found = _project(project_id)
        per_branch = check.whole_number(
            request.args.get("per_branch", str(PER_BRANCH_DEFAULT)), "per_branch", minimum=1, maximum=200
        )
        grouped = projects.by_branch(project_id)
        shown = [
            (projects.branch_stage(found, branch, grouped.get(branch, [])), branch, entries)
            for branch, entries in builds.builds(project_id, per_branch).items()
            if _sees(found, branch)
        ]
        shown.sort(key=lambda found: (-projects.STAGE_RANK[found[0]], found[1].lower()))  # production first
        listed = [
            {"branch": branch, "stage": stage, "builds": [_shown(found, branch, history_resource(e)) for e in entries]}
            for stage, branch, entries in shown
        ]
        return ok(listed, meta={"per_branch": per_branch, "kept_per_branch": int(settings.project_builds_kept)})

    @blueprint.get("/projects/<project_id>/builds/<build_id>")
    def read_build(project_id: str, build_id: str) -> Response:
        found = _project(project_id)
        entry = builds.find(build_id, project_id) if build_id.isalnum() and len(build_id) <= 40 else None
        if entry is None or not _sees(found, str(entry["branch"])):
            abort(404, "There is no such build in this project.")
        return ok(_shown(found, str(entry["branch"]), history_resource(entry)))

    def _failed_build(project_id: str, build_id: str) -> tuple[Mapping[str, Any], Mapping[str, Any]]:
        """The project and the build, for someone who may read the branch's logs (a fix shows the repository's
        files and the error lines)."""
        found = _project(project_id)
        entry = builds.find(build_id, project_id) if build_id.isalnum() and len(build_id) <= 40 else None
        if entry is None or not _sees(found, str(entry["branch"])):
            abort(404, "There is no such build in this project.")
        _refuse_unless("instances.logs", found, f"fix of build {build_id} of {project_id}", str(entry["branch"]))
        return found, entry

    @blueprint.get("/projects/<project_id>/builds/<build_id>/fix")
    def read_build_fix(project_id: str, build_id: str) -> Response:
        """The fix a failed build offers (projects/build_fixes.py): the change, its patch and whether a pull
        request can be opened."""
        found, entry = _failed_build(project_id, build_id)
        return ok(build_fixes.offer(found, entry))

    @blueprint.post("/projects/<project_id>/builds/<build_id>/fix/pull-request")
    def open_build_fix(project_id: str, build_id: str) -> Response:
        """Open the fix as a pull request from the panel's own branch (never a push to the branch itself)."""
        found, entry = _failed_build(project_id, build_id)
        branch = str(entry["branch"])
        _refuse_unless("instances.update", found, f"open the fix of build {build_id} of {project_id}", branch)
        try:
            pull = build_fixes.open_pull(found, entry)
        except build_fixes.FixError as error:
            log("build fix pull request refused", detail=f"{project_id} {branch} {build_id}: {error}", ok=False)
            abort(error.status, str(error))
        log("build fix pull request opened", detail=f"{project_id} {branch} {build_id}: {pull['url']}")
        return ok({"pull": pull}, status=201)

    @blueprint.get("/projects/<project_id>/branches/<path:branch>/history")
    def branch_history(project_id: str, branch: str) -> Response:
        """The branch's timeline, newest first, a page at a time; 404 for a branch the project never had (a branch
        deleted since keeps the history it had)."""
        found = _project(project_id)
        branch = _branch(branch)
        _refuse_unless("instances.view", found, f"history of {project_id} {branch}", branch)
        limit = check.whole_number(
            request.args.get("limit", str(HISTORY_PAGE_DEFAULT)), "limit", minimum=1, maximum=HISTORY_PAGE_MAX
        )
        offset = check.whole_number(request.args.get("offset", "0"), "offset", minimum=0, maximum=1_000_000)
        entries = builds.history(project_id, branch)
        if not entries:
            _known_branch(found, branch)
        if request.args.get("commits") not in ("1", "true"):  # recorded commits only for those who ask for them
            entries = [entry for entry in entries if entry["type"] != "commit"]
        page = [_shown(found, branch, history_resource(entry)) for entry in entries[offset : offset + limit]]
        return ok(page, meta={"total": len(entries), "limit": limit, "offset": offset})
