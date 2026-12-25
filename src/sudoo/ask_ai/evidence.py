"""What a failure helper is told: one failed build, check or instance, limited to what the asking person may see.

find() checks the person's rights (service.may_ask) and gathers what the panel stored about the failure. complete()
adds what needs the repository (the commit in full, the files changed since the last build that worked) on the
question's own thread. Every text went through the scrubber of "Explain with AI" (explain/scrub.py): secrets,
addresses, e-mail addresses and server paths are hidden. It cannot promise that none is left, which the
administrator is told before turning this on. The name of the person who committed is never included.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from sudoo_plugin_sdk.plugins import CommitInfo, FailureEvidence, LogLine

from sudoo.checks import results
from sudoo.config import settings
from sudoo.core import jobs
from sudoo.core.state import STATE
from sudoo.explain.scrub import scrub
from sudoo.instances import stages, store
from sudoo.projects import access, builds
from sudoo.repos import mirror
from sudoo.repos import modules as repository_modules

from . import files

LINE_MAX = 500
CHANGED_MAX = 200
KINDS = ("build", "check", "instance")
FAILED_CHECK = ("warning", "timed_out", "unavailable")


class NotFound(LookupError):
    """There is no such build, check or instance, or this person may not see it."""


@dataclass(frozen=True)
class Target:
    """What a question is about. `evidence` is None when it did not fail."""

    kind: str
    id: str
    project: dict[str, Any]
    branch: str
    evidence: FailureEvidence | None = None
    sha: str = ""
    good_sha: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def instance(self) -> str | None:
        """The instance's name, when the question is about one."""
        return self.id if self.kind == "instance" else None


def _clean(text: Any, limit: int) -> str:
    return scrub(str(text or ""))[0].strip()[:limit]


def _lines(found: list[str]) -> tuple[LogLine, ...]:
    text, _count = scrub("\n".join(str(line) for line in found))
    kept = [line[:LINE_MAX] for line in text.split("\n")][-settings.ask_ai_log_lines :]
    return tuple(LogLine(number, line) for number, line in enumerate(kept, 1)) if text.strip() else ()


def _cause(failure: Mapping[str, Any]) -> str:
    rule = failure.get("rule")
    if not isinstance(rule, Mapping):
        return ""
    return _clean(" ".join(str(rule.get(part) or "") for part in ("title", "explanation", "fix")), 1500)


def _commit(entry: Mapping[str, Any] | None) -> CommitInfo | None:
    commit = (entry or {}).get("commit") or {}
    sha = str(commit.get("full_sha") or "")
    return CommitInfo(sha, _clean(commit.get("subject"), 200)) if mirror.SHA_RE.match(sha) else None


def _version(entry: Mapping[str, Any]) -> str:
    name = str(entry.get("instance") or "")
    return str(store.read_env(name).get("ODOO_VERSION") or "") if store.exists(name) else ""


def _good(project_id: str, entry: Mapping[str, Any]) -> str:
    """The commit of the newest build of the same instance before `entry` that worked."""
    older = False
    for other in builds.history(project_id, str(entry["branch"])):
        if other["id"] == entry["id"]:
            older = True
        elif (
            older
            and other["type"] == "build"
            and other.get("instance") == entry.get("instance")
            and other.get("status") in ("success", "warning", "dropped")
            and not other.get("failure")
        ):
            return str((other.get("commit") or {}).get("full_sha") or "")
    return ""


def _build(project: dict[str, Any], build_id: str) -> dict[str, Any]:
    entry = builds.find(build_id, str(project["id"])) if build_id.isalnum() and len(build_id) <= 40 else None
    if entry is None or entry.get("type") != "build":
        raise NotFound
    return dict(entry)


def _of_failure(
    kind: str, project: dict[str, Any], entry: Mapping[str, Any], failure: Mapping[str, Any], reason: Any
) -> FailureEvidence:
    return FailureEvidence(
        kind=kind,  # type: ignore[arg-type]
        project=str(project["name"]),
        branch=str(entry["branch"]),
        stage=str(access.stage_of(project, str(entry["branch"])) or stages.DEVELOPMENT),
        odoo_version=_version(entry),
        step=_clean(failure.get("step"), 200),
        reason=_clean(failure.get("reason") or reason, 1000),
        known_cause=_cause(failure),
        lines=_lines(list(failure.get("lines") or failure.get("details") or [])),
        commit=_commit(entry),
    )


def find(user: Mapping[str, Any], project: dict[str, Any], kind: str, target: str) -> Target:
    """The failure behind `target` ("<build>", "<build>.<check>" or an instance's name); NotFound when there is none
    this person may see. The caller checks who may ask."""
    project_id = str(project["id"])
    if kind == "instance":
        return _instance(user, project, target)
    build_id, _, check = target.partition(".")
    entry = _build(project, build_id)
    branch = str(entry["branch"])
    if not access.sees_branch(user, project, branch):
        raise NotFound
    found = Target(kind, target, project, branch, sha=str((entry.get("commit") or {}).get("full_sha") or ""))
    if kind == "build":
        if entry.get("status") != "failed":
            return found
        shown = _of_failure("build", project, entry, entry.get("failure") or {}, entry.get("result"))
        return replace(found, evidence=shown, good_sha=_good(project_id, entry))
    doc = results.read(build_id) or {}
    result = next((r for r in doc.get("results") or [] if r.get("id") == check), None)
    if result is None or doc.get("project") != project_id:
        raise NotFound
    if result.get("status") not in FAILED_CHECK:
        return found
    failure = {
        "step": result.get("name"),
        "reason": result.get("summary"),
        "lines": str(result.get("output") or "").splitlines(),
    }
    return replace(found, evidence=_of_failure("check", project, entry, failure, ""), good_sha=_good(project_id, entry))


def _instance(user: Mapping[str, Any], project: dict[str, Any], name: str) -> Target:
    if not store.NAME_RE.match(name) or not store.exists(name) or not access.sees_instance(user, name):
        raise NotFound
    env = store.read_env(name)
    if env.get("PROJECT") != project["id"]:
        raise NotFound
    branch = str(env.get("GIT_BRANCH") or "")
    found = Target("instance", name, project, branch)
    failed = STATE.get(name).get("update_failed") or {}
    last = next((job for job in jobs.all_jobs(name) if job.status in ("success", "failed")), None)
    job = jobs.find(str(failed["job"])) if failed.get("job") else last if last and last.status == "failed" else None
    if not failed and job is None:
        return found
    job_id = str(failed.get("job") or (job.id if job else ""))
    entry = next((b for b in builds.history(str(project["id"]), branch) if b.get("job") == job_id), None)
    failure = (job.failure if job else None) or (entry or {}).get("failure") or {}
    reason = failed.get("message") or (job.hint if job else "")
    shown = _of_failure("instance", project, {"branch": branch, "instance": name, **(entry or {})}, failure, reason)
    return replace(
        found,
        evidence=replace(shown, stage=stages.of(env)),
        sha=shown.commit.sha if shown.commit else "",
        good_sha=_good(str(project["id"]), entry) if entry else "",
    )


def repository(target: Target) -> tuple[Path, str]:
    """(the panel's copy of the project's repository, the commit to read): the failed commit, else the branch's
    newest. mirror.GitError when it cannot be read."""
    address = str(target.project.get("repository") or "")
    if not address:
        raise mirror.GitError("This project has no repository.")
    copy = mirror.refresh(f"https://github.com/{address}")
    if mirror.SHA_RE.match(target.sha):
        try:
            mirror.files_at(copy, target.sha)
            return copy, target.sha
        except mirror.GitError:  # the branch was rewritten since: its commit is gone
            pass
    return copy, repository_modules.branch_commit(copy, target.branch).strip()


def complete(target: Target, copy: Path | None, sha: str) -> FailureEvidence:
    """The evidence with the files changed since the last build that worked, when the repository can tell."""
    assert target.evidence is not None
    if copy is None or not mirror.SHA_RE.match(target.good_sha) or sha != target.sha or sha == target.good_sha:
        return target.evidence
    try:
        changed = [path for path in mirror.changed_files(copy, target.good_sha, sha) if not files.hidden(path)]
    except mirror.GitError:
        return target.evidence
    return replace(target.evidence, changed_files=tuple(changed[:CHANGED_MAX]))
