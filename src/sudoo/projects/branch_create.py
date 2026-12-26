"""Create a branch on GitHub from the panel (the Create branch button of a project's New branch dialog).

The panel's GitHub App reads code with Contents: read. This feature is the one place that uses Contents: write, and it
does one thing with it: a single POST that adds a new ref, refs/heads/<name>, pointing at the commit of a chosen base. It
never writes a commit or a file, never moves, deletes or force-updates a ref, and never touches a tag. The token comes
from repo_guard.github.token(): minted for this one call, limited to the one repository, Contents: write and Metadata:
read only, never cached, never logged.

The button is offered only where the access is real. access() reads, from GitHub, what the installation was granted
and whether it covers the repository (cached for BRANCH_CREATE_ACCESS_CACHE_SECONDS, cleared when GitHub sends an installation event), and
create() reads it again, uncached, before it writes: a dialog that was opened before the App lost write access is
refused in plain words. Anything but a clear "write" (read-only, the repository not selected, GitHub not answering, no
App) leaves the dialog with the git commands it has always had.

Stages: staging and development, never production. A staging branch is recorded as staging before its ref exists, so
the panel's own handling of GitHub's "create" event starts no development instance for it. What starts the instance is
BRANCH_CREATE_START_INSTANCE (each project can change it: the option branch_create_start_instance): "true" starts one
for development and staging branches, "development_only" for development branches, "false" for none. A development
branch gets its instance through the same automation as any new branch (projects/automation.py branch_created, the
project's own options and limits). A staging branch gets its instance from `start`, which the route gives (it holds the
caller's rights): a copy of production's data, neutralised as always, when production has an instance and the caller
may copy it, else an empty instance like a development one. Nothing is asked in a dialog: the project's defaults are
used and said in the branch's history.

A press that stops half-way (the ref exists, the stage or the instance step failed) is resumable: the panel records
what it is doing under the branch's "panel_created" before the first call, and a second press with resume=true
finishes the remaining steps without creating the ref again.
"""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Callable, Mapping
from typing import Any

from sudoo import projects
from sudoo.config import settings
from sudoo.instances import stages
from sudoo.projects import automation, branches
from sudoo.repo_guard import github as guard
from sudoo.repos import github_app
from sudoo.repos.github_app import GitHubError

STAGES = (stages.STAGING, stages.DEVELOPMENT)
NAME_RE = re.compile(r"^(?!-)(?!.*\.\.)[A-Za-z0-9._/-]{1,200}$")
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
REREAD_TRIES = 4

WRITE = "write"
READ_ONLY = "read_only"
NOT_IN_INSTALLATION = "repo_not_in_installation"
UNKNOWN = "unknown"

_lock = threading.Lock()
_cache: dict[str, tuple[float, dict[str, str]]] = {}
_running: set[tuple[str, str]] = set()
sleep: Callable[[float], None] = time.sleep  # replaced in tests
StartStaging = Callable[[Mapping[str, Any], str], Mapping[str, Any]]


class BranchCreateError(Exception):
    """A refusal or a failure, in a sentence for people. `status`: the HTTP status."""

    def __init__(self, message: str, status: int = 409, **extra: Any) -> None:
        super().__init__(message)
        self.status = status
        self.extra = extra


# ------------------------------------------------------------------------------------------------ the access


def forget() -> None:
    """Read the access from GitHub again next time (an installation or its repositories changed)."""
    with _lock:
        _cache.clear()


LABELS = {"contents": "Contents", "pull_requests": "Pull requests"}


def _read_access(repository: str, permission: str = "contents") -> dict[str, str]:
    owner = repository.partition("/")[0]
    if not github_app.connected():
        return {"state": UNKNOWN, "message": "The panel's app is not connected on the Code access page."}
    number = github_app.installation_for(owner)
    if number is None:
        return {"state": UNKNOWN, "message": f"The panel's app is not added to the account {owner}."}
    try:
        found = github_app.request("GET", f"/app/installations/{number}", bearer=github_app.app_jwt(), timeout=10)
        granted = str((found.get("permissions") or {}).get(permission) or "")
        if found.get("repository_selection") != "all":
            github_app._repositories.pop(number, None)  # a fresh list: the cache is for the repository pages
            names = {
                str(r["full_name"]).lower()
                for r in github_app.installation_repositories({"id": number, "account": owner})
            }
            if repository.lower() not in names:
                return {
                    "state": NOT_IN_INSTALLATION,
                    "message": f"The panel's app is added to the account {owner}, but {repository} is not among the "
                    "repositories it may use.",
                }
    except (GitHubError, KeyError, AttributeError, TypeError, ValueError):
        return {
            "state": UNKNOWN,
            "message": "The code host did not say what the panel's app may do on this repository.",
        }
    if granted != "write":
        if permission == "contents":
            text = "The panel's app can read this repository but not write to it (Contents: read)."
        else:
            label = LABELS.get(permission, permission)
            text = f"The panel's app may not do this on the repository ({label}: {granted or 'none'}; it needs write)."
        return {"state": READ_ONLY, "message": text}
    return {"state": WRITE, "message": ""}


def access(
    project: Mapping[str, Any], refresh: bool = False, now: float | None = None, permission: str = "contents"
) -> dict[str, str]:
    """{"state": "write" | "read_only" | "repo_not_in_installation" | "unknown", "message"} for the project's repository:
    whether the installation grants `permission` ("contents", "pull_requests") with write access."""
    if projects.no_repository(project):
        return {"state": UNKNOWN, "message": "A Workspace has no code repository of its own."}
    repository = str(project["repository"])
    key = repository.lower() if permission == "contents" else f"{repository.lower()}#{permission}"
    moment = time.time() if now is None else now
    with _lock:
        cached = _cache.get(key)
    if cached and not refresh and moment - cached[0] < int(settings.branch_create_access_cache_seconds):
        return dict(cached[1])
    found = _read_access(repository, permission)
    with _lock:
        _cache[key] = (moment, found)
    return dict(found)


def available(project: Mapping[str, Any], may: bool) -> dict[str, Any]:
    """What the dialog is told: whether the button may be drawn, why not, and the stages it works for."""
    suffix = str(settings.branch_fork_suffix)
    if not settings.branch_create_from_panel:
        return {"available": False, "state": "off", "message": "", "stages": list(STAGES), "fork_suffix": suffix}
    if not may:
        return {"available": False, "state": "no_right", "message": "", "stages": list(STAGES), "fork_suffix": suffix}
    found = access(project)
    return {
        "available": found["state"] == WRITE,
        "state": found["state"],
        "message": found["message"] if found["state"] in (READ_ONLY, NOT_IN_INSTALLATION) else "",
        "stages": list(STAGES),
        "fork_suffix": suffix,
    }


# ------------------------------------------------------------------------------------------------ the names


def check_name(name: str) -> str:
    """The branch name when git would accept it as a new branch, else BranchCreateError (400)."""
    parts = name.split("/")
    bad = (
        not NAME_RE.match(name)
        or name.startswith(("refs/", "/", "."))
        or name.endswith(("/", ".", ".lock"))
        or "//" in name
        or any(p.startswith(".") or p.endswith(".lock") for p in parts)
        or name in ("HEAD", "@")
        or SHA_RE.match(name) is not None
    )
    if bad:
        raise BranchCreateError(
            "That is not a branch name git accepts: letters, digits and . _ - / only, no leading dash, no "
            '".." or "//", not ending in "/", "." or ".lock", and not a commit hash.',
            400,
        )
    return name


BASE_SEARCH_SECONDS = 25  # how long the branches are asked whether they have a commit


def _in_a_branch(repository: str, sha: str, heads: Mapping[str, str], token: str) -> bool:
    """Whether a branch of the repository has the commit: the code host also answers for commits that are only in a copy
    (fork) of the repository or in a pull request from one. Asked branch by branch, "main" and "master" first."""
    if sha in heads.values():
        return True
    until = time.monotonic() + BASE_SEARCH_SECONDS
    asked: set[str] = set()
    for name in sorted(heads, key=lambda name: (name not in ("main", "master"), name)):
        if heads[name] in asked:
            continue
        asked.add(heads[name])
        if time.monotonic() > until:
            raise BranchCreateError(
                "The panel could not find out in time which branch has that commit. Choose a branch as the base.", 409
            )
        path = f"/repos/{repository}/compare/{heads[name]}...{sha}?per_page=1&page=2"  # without the changed files
        try:
            found = github_app.request("GET", path, bearer=token)
        except GitHubError as error:
            if error.status == 404:  # the two have no commit in common
                continue
            raise
        if (found or {}).get("status") in ("behind", "identical"):
            return True
    return False


def _base_sha(repository: str, base: str, heads: Mapping[str, str], token: str) -> str:
    """The commit the new branch starts at: the head of a branch of the project, or a full commit hash that one of the
    repository's branches has. A tag or any other ref name is not a base."""
    if base in heads:
        return str(heads[base])
    if SHA_RE.match(base):
        try:
            found = github_app.request("GET", f"/repos/{repository}/commits/{base}", bearer=token)
            sha = str((found or {}).get("sha") or base)
            known = _in_a_branch(repository, sha, heads, token)
        except GitHubError as error:
            if error.status in (404, 422):
                raise BranchCreateError("That commit is not in the repository.", 404) from None
            raise
        if not known:
            raise BranchCreateError("That commit is not in a branch of the repository.", 404)
        return sha
    raise BranchCreateError(
        "Choose a branch of the project, or a full commit hash, as the base. A tag or another name is not accepted.",
        400,
    )


# ------------------------------------------------------------------------------------------------ the creation


def _refuse_for_access(found: Mapping[str, str]) -> None:
    if found["state"] == WRITE:
        return
    if found["state"] == UNKNOWN:
        raise BranchCreateError(
            "The panel could not check what its app may do on this repository, so it did not create the "
            "branch. Use the commands shown, or try again in a moment.",
            409,
            state=UNKNOWN,
        )
    raise BranchCreateError(
        (
            "The panel's app no longer has write access to this repository, so the panel cannot create the branch. "
            "Use the commands shown, or give the app Contents: write on the Code access page."
            if found["state"] == READ_ONLY
            else str(found["message"])
            + " Use the commands shown, or add the repository to the app on the Code access page."
        ),
        409,
        state=found["state"],
    )


def _wait_for(project: Mapping[str, Any], name: str) -> bool:
    for attempt in range(REREAD_TRIES):
        branches.forget(project["id"])
        heads, _, error = branches.heads(project, refresh=True)
        if not error and name in heads:
            return True
        if attempt + 1 < REREAD_TRIES:
            sleep(1.0 + attempt)
    return False


def _github_refusal(error: GitHubError) -> BranchCreateError:
    if error.status == 422 and "exist" in str(error).lower():
        return BranchCreateError("A branch with that name exists already. Choose another name.", 409)
    if error.status in (401, 403, 404):
        forget()
        return BranchCreateError(
            "The code host refused to create the branch: the panel's app may no longer have write access to this "
            "repository. Use the commands shown, or give the app Contents: write on the Code access page.",
            409,
            state=READ_ONLY,
        )
    return BranchCreateError(f"The code host could not create the branch ({error}). Nothing was changed.", 502)


def create(
    project: Mapping[str, Any],
    name: str,
    base: str,
    stage: str,
    user: str,
    resume: bool = False,
    start: StartStaging | None = None,
) -> dict[str, Any]:
    """Create `name` at `base` for `stage`, assign the stage and start the instance. Returns the result: {"branch",
    "stage", "base", "sha", "instance", "instance_note", "instance_retry", "steps"}. Raises BranchCreateError; `extra["created"]` says
    when the ref exists. `start(project, name)`: starts a staging branch's instance and returns {"instance", "note"}."""
    if not settings.branch_create_from_panel:
        raise BranchCreateError("Creating branches from the panel is switched off (BRANCH_CREATE_FROM_PANEL).", 409)
    if stage not in STAGES:
        raise BranchCreateError("Branches are created for staging or development only, never for production.", 409)
    name = check_name(name)
    if projects.no_repository(project):
        raise BranchCreateError("A Workspace has no code repository of its own.", 409)
    repository, project_id = str(project["repository"]), str(project["id"])
    key = (project_id, name)
    with _lock:
        if key in _running:
            raise BranchCreateError("This branch is being created right now. Wait a moment.", 409)
        _running.add(key)
    try:
        return _create(project, repository, name, base, stage, user, resume, start)
    finally:
        with _lock:
            _running.discard(key)


def start_mode(project: Mapping[str, Any]) -> str:
    """ "true", "development_only" or "false": the project's own choice, else the panel's BRANCH_CREATE_START_INSTANCE."""
    return str(projects.option(project, "branch_create_start_instance"))


def _start_instance(
    project_id: str, repository: str, name: str, stage: str, user: str, start: StartStaging | None
) -> tuple[str | None, str, bool]:
    """(instance name or None, a sentence saying why there is none or what was started, whether Try again can start it). A branch that has an instance
    already (a Try again after the instance step) is not given a second one."""
    project = projects.get(project_id) or {}
    mode = start_mode(project)
    if mode == "false" or (mode == "development_only" and stage != stages.DEVELOPMENT):
        return None, "The project does not start an instance for branches created from the panel.", False
    members = projects.by_branch(project_id).get(name, [])
    if members:
        return str(members[0]), "", False
    if stage == stages.DEVELOPMENT:
        found = automation.branch_created(repository, name, user=user)
        if found:
            return found, "", False
        return None, "The project's settings for new branches started no instance (see the audit log for why).", False
    if start is None:
        return None, "No instance was started.", False
    started = start(project, name)
    return started.get("instance"), str(started.get("note") or ""), bool(started.get("retry"))


def _create(
    project: Mapping[str, Any],
    repository: str,
    name: str,
    base: str,
    stage: str,
    user: str,
    resume: bool,
    start: StartStaging | None,
) -> dict[str, Any]:
    project_id = str(project["id"])
    _refuse_for_access(access(project, refresh=True))  # uncached: the dialog may be minutes old
    heads, _, error = branches.heads(project, refresh=True)
    if error:
        raise BranchCreateError(f"The repository's branches could not be read ({error}). Nothing was changed.", 502)
    before = ((projects.get(project_id) or project).get("branches") or {}).get(name) or {}
    pending = before.get("panel_created") if isinstance(before.get("panel_created"), dict) else None
    exists = name in heads
    if exists and not (resume and pending and pending.get("sha") == heads[name] and pending.get("by") == user):
        raise BranchCreateError("A branch with that name exists already. Choose another name.", 409)
    if not exists and resume and pending and pending.get("state") == "done":
        raise BranchCreateError("That branch was created and then deleted in the repository. Start again.", 409)
    owner = repository.partition("/")[0]
    if exists:  # resuming: the ref is there already, it is not made twice
        sha = str(heads[name])
    else:
        try:
            bearer = guard.token(owner, {"contents": "write"}, repository)  # the one token of this press
            sha = _base_sha(repository, base, heads, bearer)
        except GitHubError as failed:
            raise _github_refusal(failed) from None
        made = {"sha": sha, "base": base, "stage": stage, "by": user, "state": "creating", "at": int(time.time())}
        projects.record_branch(project_id, name, stage=stage, panel_created=made)  # before the ref: no development
        try:  # instance for a staging branch is made by GitHub's "create" event
            github_app.request(
                "POST", f"/repos/{repository}/git/refs", bearer=bearer,
                body={"ref": f"refs/heads/{name}", "sha": sha},
            )  # fmt: skip
        except BaseException as failed:
            projects.put_back_branch(project_id, name, before, {"stage": stage, "panel_created": made})
            if isinstance(failed, GitHubError):
                raise _github_refusal(failed) from None
            raise
    steps = ["ref"]
    if not _wait_for(project, name):
        raise BranchCreateError(
            f"The branch {name} was created in the repository but did not show up in the branch list yet. Press Try again.",
            502,
            created=True,
            resume=True,
        )
    steps.append("listed")
    try:
        projects.record_branch(
            project_id, name, stage=stage, changed_by=user, changed_at=int(time.time()),
            panel_created={"sha": sha, "base": base, "stage": stage, "by": user, "state": "done", "at": int(time.time())},
        )  # fmt: skip
        steps.append("stage")
        instance, note, retry = _start_instance(project_id, repository, name, stage, user, start)
        steps.append("instance")
    except Exception as failed:  # the ref exists: say so, and let the person press Try again
        raise BranchCreateError(
            f"The branch {name} exists in the repository, but a later step failed ({type(failed).__name__}). Press Try again; "
            "the branch is not created twice.",
            500,
            created=True,
            resume=True,
        ) from None
    return {
        "branch": name,
        "stage": stage,
        "base": base,
        "sha": sha,
        "instance": instance,
        "instance_note": note,
        "instance_retry": retry,
        "steps": steps,
    }
