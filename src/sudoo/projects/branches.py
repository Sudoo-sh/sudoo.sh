"""The branches of a project: what GitHub has, with each branch's stage, instances and latest commit.

Branches come from GitHub (`git ls-remote`, through the GitHub App, a deploy key or anonymously: repos/github.heads),
read at most every BRANCHES_CACHE_SECONDS per project unless asked again. When the project's address cannot be read
that way (a repository the GitHub App is not installed on, read for builds with a deploy key whose recorded spelling
differs), the same access the builds use is tried: the deploy key's own address, then the address the project's
instances fetch from (their clone's origin). When one of those works, the first failure is kept only as a quiet hint;
a listing that could not be read stays an error, and nothing treats it as "deleted" (projects/automation.sync). Branches GitHub no longer has but an instance still
follows (or a stage was recorded for) are listed too, marked as not on GitHub. The latest commit of a branch comes from
the clone of one of its instances when it has one at that commit, else from the GitHub App (when it can read the
repository), remembered per commit.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Mapping
from typing import Any

from sudoo import projects
from sudoo.config import settings
from sudoo.instances import store
from sudoo.repos import github, github_app
from sudoo.repos.gitrepo import commits, origin_url

COMMIT_LOOKUPS = 40  # commits asked from GitHub for one listing at most (the rest are shown without details)

FALLBACK_TRIES = 3  # other addresses tried at most when the project's own address cannot be read

_lock = threading.Lock()
_heads: dict[str, tuple[float, dict[str, str], str | None, str | None]] = (
    {}
)  # project id -> (when, heads, default, error)
_hints: dict[str, str] = {}  # project id -> why its own address could not be read, when another one worked
_working: dict[str, str] = {}  # project id -> the other address that worked last (tried first next time)
_commits: dict[tuple[str, str], dict[str, str]] = {}  # (repository id, sha) -> commit


def address(project: Mapping[str, Any]) -> str:
    return f"https://github.com/{project['repository']}"


def heads(project: Mapping[str, Any], refresh: bool = False) -> tuple[dict[str, str], str | None, str | None]:
    """({branch: sha}, default branch, error) of the project's repository. A Workspace's project (store) reads nothing:
    its repository is the Product's, not its own, so only its recorded branches are known."""
    if projects.no_repository(project):
        return {}, next(iter(project.get("branches") or {}), None), "A Workspace has no GitHub repository of its own."
    with _lock:
        cached = _heads.get(project["id"])
    if cached and not refresh and time.time() - cached[0] < int(settings.branches_cache_seconds):
        return cached[1], cached[2], cached[3]
    found, default, error = _read(project)
    with _lock:
        _heads[project["id"]] = (time.time(), found, default, error)
    return found, default, error


def hint(project_id: str) -> str | None:
    """Why the project's own address could not be read when its branches were read another way (the builds'
    access), else None: shown quietly, it is not an error."""
    with _lock:
        return _hints.get(project_id)


def _fallbacks(project: Mapping[str, Any]) -> list[str]:
    """Other addresses of the project's repository that read it the way its builds do: the deploy key's own
    spelling (over SSH), then the addresses its instances' clones fetch from. Only addresses of the same repository
    (owner/repo, case aside) are taken, so another repository's branches can never stand in for these."""
    rid = str(project.get("repository_id") or "").lower()
    primary = address(project)
    found: list[str] = []
    remembered = _working.get(project["id"])
    if remembered:
        found.append(remembered)
    keyed = github.key_address(rid)
    if keyed:
        found.append(keyed)
    for name in projects.instances(project["id"]):
        if not store.exists(name) or store.plain(store.read_env(name)):
            continue
        folder = store.addons_dir(name)
        if not (folder / ".git").exists():
            continue
        origin = origin_url(folder)
        if origin and github.repo_id(origin) == rid:
            found.append(origin)
    unique = [a for a in dict.fromkeys(found) if a != primary]
    return unique[:FALLBACK_TRIES]


def _read(project: Mapping[str, Any]) -> tuple[dict[str, str], str | None, str | None]:
    """The project's heads through its own address, else through the builds' access (_fallbacks)."""
    found, default, error = github.heads(address(project))
    if error is None:
        with _lock:
            _hints.pop(project["id"], None)
            _working.pop(project["id"], None)
        return found, default, None
    for other in _fallbacks(project):
        other_found, other_default, other_error = github.heads(other)
        if other_error is None:
            with _lock:
                _hints[project["id"]] = error
                _working[project["id"]] = other
            return other_found, other_default, None
    with _lock:
        _hints.pop(project["id"], None)
        _working.pop(project["id"], None)
    return found, default, error


def forget(project_id: str) -> None:
    """Read the project's branches from GitHub again next time (after a push, a new or a deleted branch)."""
    with _lock:
        _heads.pop(project_id, None)


def _local_commit(names: list[str], sha: str | None) -> dict[str, str] | None:
    for name in names:
        if not store.exists(name):
            continue
        found = commits(store.addons_dir(name), 1)
        if found and (sha is None or found[0]["full_sha"] == sha):
            return found[0]
    return None


def _github_commit(project: Mapping[str, Any], sha: str) -> dict[str, str] | None:
    key = (str(project["repository_id"]), sha)
    if key in _commits:
        return _commits[key]
    token = github_app.token_for(str(project["repository"]).split("/")[0]) if github_app.connected() else None
    if token is None:
        return None
    try:
        answer = github_app.request("GET", f"/repos/{project['repository']}/commits/{sha}", bearer=token)
    except github_app.GitHubError:
        return None
    details = answer.get("commit") or {}
    author = details.get("author") or {}
    found = {
        "sha": sha[:7],
        "full_sha": sha,
        "subject": str(details.get("message") or "").splitlines()[0][:200] if details.get("message") else "",
        "when": str(author.get("date") or ""),
        "author": str(author.get("name") or ""),
    }
    _commits[key] = found
    if len(_commits) > 5000:
        _commits.pop(next(iter(_commits)))
    return found


def plain_instances(project: Mapping[str, Any]) -> list[str]:
    """The project's instances that run plain Odoo (SOURCE=plain, no branch): they stay in the project when a
    repository is connected to it (projects/connect.py), shown apart from the branches, and nothing that works on
    branches (the automation, the build history, the commit statuses) takes them."""
    return sorted(
        name
        for name in projects.by_branch(project["id"]).get("", [])
        if store.exists(name) and store.plain(store.read_env(name))
    )


def listing(project: Mapping[str, Any], refresh: bool = False) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The project's branches and facts about the listing: ([{"name", "stage", "default", "on_github", "commit",
    "instances", "auto_created", "odoo_version"}], {"default", "error", "hint", "read_at"}); "odoo_version" is the
    branch's own version (null: it follows the project's); "hint": why the project's own address could not be read
    when the branches were read the builds' way instead. Sorted by stage (production first), then name."""
    found, default, error = heads(project, refresh)
    grouped = projects.by_branch(project["id"])
    recorded = project.get("branches") or {}
    names = set(found) | {b for b in grouped if b} | {b for b, v in recorded.items() if v.get("stage")}
    lookups = 0
    result: list[dict[str, Any]] = []
    for name in names:
        members = grouped.get(name, [])
        sha = found.get(name)
        commit = _local_commit(members, sha)
        if commit is None and sha and lookups < COMMIT_LOOKUPS:
            lookups += 1
            commit = _github_commit(project, sha)
        if commit is None and sha:
            commit = {"sha": sha[:7], "full_sha": sha, "subject": "", "when": "", "author": ""}
        result.append(
            {
                "name": name,
                "stage": projects.branch_stage(project, name, members),
                "default": name == default,
                "on_github": None if error else name in found,
                "commit": commit,
                "instances": members,
                "auto_created": recorded.get(name, {}).get("auto_created"),
                "odoo_version": recorded.get(name, {}).get("odoo_version") or None,
            }
        )
    result.sort(key=lambda b: (-projects.STAGE_RANK[b["stage"]], not b["default"], b["name"].lower()))
    return result, {
        "default": default,
        "error": error,
        "hint": None if error else hint(project["id"]),
        "read_at": time.time(),
    }
