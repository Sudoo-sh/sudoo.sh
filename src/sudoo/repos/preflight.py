"""Repository preflight: before an automatic build of a project's branch takes a running slot, check what would make
it fail at once, and fail fast with the exact reason instead (BUILD_PREFLIGHT, on by default).

    access     git can read the repository (the GitHub App's token, a deploy key or anonymously)
    branch     the branch exists on GitHub
    submodule  every submodule's address in the branch's .gitmodules passes the same checks as the clone does
               (repos/submodule_guard.py: https or ssh, a public host, not another project's repository unless allowed)
    readable   with readable_submodules (the check before an instance is created, repos/access_check.py), every
               submodule's repository can be read with the access the panel has (private ones included)
    pinned     with BUILD_PREFLIGHT_PINNED (off by default: one more request per submodule), each submodule's pinned
               commit can be fetched from its repository

Each check may take BUILD_PREFLIGHT_TIMEOUT_SECONDS. The .gitmodules is read from the panel's own copy of the repository
(repos/mirror.py), never from an instance; nothing is checked out or run. A problem is a dict {"code", "message",
"hint", "technical", "fix"}: the message and hint in plain words (no tool names), the technical reason kept apart
(shown only to administrators with ERRORS_TECHNICAL_DETAILS), and the panel page or outside page that fixes it;
triggers/__init__.py turns the first one into a build that failed with that reason, without a running slot.
"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path
from typing import Any

from sudoo.config import settings
from sudoo.repos.gitrepo import NO_SSH, PUBLIC_ENV


def _git(args: list[str], cwd: Path | None = None, seconds: int | None = None) -> tuple[bool, str, str]:
    """(succeeded, standard output, standard error) of a git command, within the timeout (`seconds`: the wait for other
    git processes included)."""
    from sudoo.repos.mirror import run_git
    from sudoo.repos.submodule_guard import PROTOCOLS

    where = ["-C", str(cwd)] if cwd is not None else []
    try:
        done = run_git(["git", *PROTOCOLS, *where, *args], timeout=seconds or settings.build_preflight_timeout_seconds,
                       lazy=True, in_all=seconds is not None)  # fmt: skip
    except (subprocess.TimeoutExpired, TimeoutError):
        return False, "", "git ls-remote timed out."
    except OSError as error:
        return False, "", f"git could not run ({error.__class__.__name__})."
    return done.returncode == 0, done.stdout, done.stderr


def _refused(err: str) -> bool:
    """Whether git's error says that the repository is not there or may not be read. Anything else (a time-out, the
    network, too many requests) says nothing about it."""
    from sudoo.repos.github import _NO_ACCESS

    return bool(_NO_ACCESS.search(err)) and "rate limit" not in err.lower()


CODE_ACCESS = {"url": "/github", "label": "Open code access"}


def problem(
    code: str, message: str, hint: str = "", technical: str = "", fix: dict[str, str] | None = None
) -> dict[str, Any]:
    found: dict[str, Any] = {"code": code, "message": message, "hint": hint or message}
    if technical:
        found["technical"] = technical.strip()[:400]
    if fix:
        found["fix"] = fix
    return found


def _fix_for(address: str) -> dict[str, str]:
    """The page that gives the panel access to a repository: the one the panel's app names, else Code access."""
    from sudoo.repos import github

    try:
        found = github.diagnose(address)
    except Exception:  # noqa: BLE001 - the general page is always right
        found = None
    if found and found.get("url"):
        return {"url": str(found["url"]), "label": str(found["label"])}
    return dict(CODE_ACCESS)


def _name(address: str) -> str:
    from sudoo.core.failure import repository_name

    return repository_name(address)


def parse_pinned(out: str) -> dict[str, str]:
    """{path: commit} from `git ls-tree <sha> -- <paths>` output (submodules are entries of type "commit")."""
    found = {}
    for line in out.splitlines():
        meta, _, path = line.partition("\t")
        parts = meta.split()
        if len(parts) == 3 and parts[1] == "commit":
            found[path] = parts[2]
    return found


def check(
    address: str, branch: str, home: str | None = None, readable_submodules: bool = False
) -> list[dict[str, Any]]:
    """The problems a build of `branch` of the repository at `address` would meet at once (none: [])."""
    head, found = _head(address, branch)
    return [found] if found else _submodules(address, head, home, readable_submodules)


def unreachable(address: str, branch: str) -> dict[str, Any] | None:
    """The problem when the repository at `address` cannot be read, does not answer ("unanswered") or has no `branch`:
    one question to it, within CREATE_REPOSITORY_CHECK_SECONDS. No `branch`: its default one, whichever that is."""
    return _head(address, branch, settings.create_repository_check_seconds)[1]


def _head(address: str, branch: str, seconds: int | None = None) -> tuple[str, dict[str, Any] | None]:
    """(the commit of `branch`, None), or ("", the problem). `seconds`: the time for all of it, with a problem of its own
    when the repository did not answer, and without asking which page would give the panel access."""
    from sudoo.repos import mirror

    try:
        # only the short question may leave the branch out
        address, branch = mirror.safe_address(address), mirror.safe_ref(branch) if branch or seconds is None else ""
    except mirror.GitError as refused:
        return "", problem("access", "This repository address cannot be used. Check it and try again.",
                           technical=str(refused))  # fmt: skip
    question = [
        "ls-remote",
        *(["--heads"] if branch else []),
        "--",
        address,
        f"refs/heads/{branch}" if branch else "HEAD",
    ]
    ok, out, err = _git(question) if seconds is None else _git(question, seconds=seconds)
    if not ok and seconds is not None and not _refused(err):
        return "", problem("unanswered", f"The code repository {_name(address)} did not answer.",
                           "Try again in a few minutes.", technical=err) | {"repository": _name(address)}  # fmt: skip
    if not ok:
        return "", problem("access", f"The panel cannot read the code repository {_name(address)}.",
                           "Give the panel access to it on the Code access page, then try again.",
                           technical=err, fix=_fix_for(address) if seconds is None else None) | {"repository": _name(address)}  # fmt: skip
    head = out.split()[0] if out.split() else ""
    if not head and branch:
        return "", problem("branch", f"The branch {branch} does not exist in the code repository {_name(address)}.",
                           f"Check the branch name, or push the branch {branch} again.",
                           technical=f"refs/heads/{branch} not found") | {"repository": _name(address),
                                                                          "branch": branch}  # fmt: skip
    return head, None


def _submodules(address: str, head: str, home: str | None, readable: bool = False) -> list[dict[str, Any]]:
    from sudoo.repos import mirror, submodule_guard

    try:
        path = mirror.refresh(address)
    except mirror.GitError:
        return []  # the copy cannot be made now: the clone checks the submodules itself
    ok, out, _ = _git(["config", "--blob", f"{head}:.gitmodules", "-z", "--get-regexp", submodule_guard.FIELDS],
                      cwd=path)  # fmt: skip
    subs = submodule_guard.parse_declared(out) if ok else []
    found = []
    for sub_path, url in subs:
        try:
            submodule_guard.check_from(url, address, sub_path)
            submodule_guard.check_scope(url, home, sub_path, address)
        except submodule_guard.SubmoduleRefused as refused:
            found.append(problem("submodule", str(refused), refused.hint or str(refused)))
    if found or not subs:
        return found
    fork = _of_a_fork(address)
    if readable:
        found = _unreadable_submodules(address, subs, fork)
        if found:
            return found
    if not settings.build_preflight_pinned:
        return found
    ok, out, _ = _git(["ls-tree", head, "--", *(p for p, _ in subs)], cwd=path)
    pinned = parse_pinned(out) if ok else {}
    for sub_path, url in subs:
        commit = pinned.get(sub_path)
        if commit and not _fetchable(url, commit, fork):
            found.append(problem("pinned", f"The submodule {sub_path} points to a version ({commit[:12]}) that its "
                                 f"repository {_name(url)} does not have.", f"Push that version to {_name(url)}, or "
                                 "point the submodule at a version it has, then try again.",
                                 technical=f"git fetch {url} {commit} failed"))  # fmt: skip
    return found


def _of_a_fork(address: str) -> bool:
    """Whether the submodules of the repository are read without the panel's access (projects.read_as_public), also when
    the repository itself has a deploy key."""
    from sudoo import projects
    from sudoo.repos import github

    project = projects.by_repository(github.repo_name(address) or "")
    return project is not None and projects.read_as_public(project)


def _unreadable_submodules(address: str, subs: list[tuple[str, str]], fork: bool = False) -> list[dict[str, Any]]:
    """A problem for each submodule whose repository the panel cannot read with the access it has (`fork`: as anyone)."""
    from sudoo.repos import github

    found = []
    for sub_path, url in subs:
        whole = github._absolute(address, url)
        ok, _, err = _git([*(NO_SSH if fork else ()), "ls-remote", "--heads", "--", whole])
        if ok:
            continue
        name = _name(whole)
        if fork:
            why = github.not_public(name)
            found.append(problem("submodule_access", f"The panel cannot read the repository of the submodule {sub_path} "
                                 f"({name}).", why["message"], technical=err,
                                 fix={"url": why["url"], "label": why["label"]}) | {"repository": name, "path": sub_path})  # fmt: skip
            continue
        found.append(problem("submodule_access", f"The panel cannot read the repository of the submodule {sub_path} "
                             f"({name}).", f"Give the panel access to {name} on the Code access page, then check "
                             "again.", technical=err, fix=_fix_for(whole)) | {"repository": name, "path": sub_path})  # fmt: skip
    return found


def _fetchable(url: str, commit: str, fork: bool = False) -> bool:
    from sudoo.repos import mirror

    try:
        url, commit = mirror.safe_address(url), mirror.safe_ref(commit)
    except mirror.GitError:
        return False
    with tempfile.TemporaryDirectory(prefix="sudoo-preflight-") as tmp:
        ok, _, _ = _git(["init", "-q", "--bare", tmp])
        if not ok:
            return True  # nothing can be said: not a problem of the repository
        ok, _, _ = _git([*(NO_SSH if fork else ()), "fetch", "-q", "--depth=1", "--", url, commit], cwd=Path(tmp))
        return ok


def project_check(name: str) -> list[dict[str, Any]]:
    """check() for instance `name` when it follows a project's repository (BUILD_PREFLIGHT on); [] otherwise."""
    if not settings.build_preflight:
        return []
    from sudoo import projects
    from sudoo.instances import store

    env = store.read_env(name)
    project = projects.get(env.get("PROJECT") or "") if env.get("PROJECT") else None
    if not project or not project.get("repository") or not env.get("GIT_BRANCH"):
        return []
    if env.get(PUBLIC_ENV) == "true":  # a preview of a fork: the update itself reads it, without the panel's access
        return []
    if projects.read_as_public(project):  # one from before: its update reads as it always did, this check would not
        return []
    address = f"https://github.com/{project['repository']}"
    return check(address, env["GIT_BRANCH"], str(project["id"]))


def fail_fast(job: Any, name: str, found: dict[str, Any]) -> None:
    """The job of a build stopped by the preflight: it fails with the reason, without starting anything."""

    job.step("Checking the repository before the build")
    stop(job, found)


def plain_reason(found: dict[str, Any]) -> str:
    """The message and what to do, as one plain sentence pair."""
    message, hint = str(found["message"]), str(found.get("hint") or "")
    return message if not hint or hint == message else f"{message} {hint}"


def stop(job: Any, found: dict[str, Any]) -> None:
    """Fail the job with the problem: the plain reason as its hint, the technical one in its log only, and the page
    that fixes it with the failure ("fix")."""
    from sudoo.core.jobs import JobError

    if found.get("technical"):
        job.write(f"{found['technical']}\n")
    info = {"key": "fix", **found["fix"]} if isinstance(found.get("fix"), dict) else None
    raise JobError(str(found["message"]), hint=plain_reason(found), info=info)
