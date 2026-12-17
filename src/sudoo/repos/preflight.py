"""Repository preflight: before an automatic build of a project's branch takes a running slot, check what would make
it fail at once, and fail fast with the exact reason instead (BUILD_PREFLIGHT, on by default).

    access     git can read the repository (the GitHub App's token, a deploy key or anonymously)
    branch     the branch exists on GitHub
    submodule  every submodule's address in the branch's .gitmodules passes the same checks as the clone does
               (repos/submodule_guard.py: https or ssh, a public host, not another project's repository unless allowed)
    pinned     with BUILD_PREFLIGHT_PINNED (off by default: one more request per submodule), each submodule's pinned
               commit can be fetched from its repository

Each check may take BUILD_PREFLIGHT_TIMEOUT_SECONDS. The .gitmodules is read from the panel's own copy of the repository
(repos/mirror.py), never from an instance; nothing is checked out or run. A problem is a dict {"code", "message",
"hint"}; triggers/__init__.py turns the first one into a build that failed with that reason, without a running slot.
"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path
from typing import Any

from sudoo.config import settings


def _git(args: list[str], cwd: Path | None = None) -> tuple[bool, str, str]:
    """(succeeded, standard output, standard error) of a git command, within the timeout."""
    from sudoo.repos.mirror import run_git
    from sudoo.repos.submodule_guard import PROTOCOLS

    where = ["-C", str(cwd)] if cwd is not None else []
    try:
        done = run_git(["git", *PROTOCOLS, *where, *args], timeout=settings.build_preflight_timeout_seconds,
                       lazy=True)  # fmt: skip
    except subprocess.TimeoutExpired:
        return False, "", "GitHub did not answer in time."
    except OSError as error:
        return False, "", f"git could not run ({error.__class__.__name__})."
    return done.returncode == 0, done.stdout, done.stderr


def problem(code: str, message: str, hint: str = "") -> dict[str, str]:
    return {"code": code, "message": message, "hint": hint or message}


def parse_gitmodules(out: str) -> list[tuple[str, str]]:
    """[(path, address)] from `git config --get-regexp ^submodule\\..*\\.(path|url)$` output."""
    paths: dict[str, str] = {}
    urls: dict[str, str] = {}
    for line in out.splitlines():
        key, _, value = line.strip().partition(" ")
        if not key.startswith("submodule.") or not value:
            continue
        name, _, field = key[len("submodule.") :].rpartition(".")
        (paths if field == "path" else urls if field == "url" else {})[name] = value
    return [(paths[name], urls[name]) for name in sorted(paths) if name in urls]


def parse_pinned(out: str) -> dict[str, str]:
    """{path: commit} from `git ls-tree <sha> -- <paths>` output (submodules are entries of type "commit")."""
    found = {}
    for line in out.splitlines():
        meta, _, path = line.partition("\t")
        parts = meta.split()
        if len(parts) == 3 and parts[1] == "commit":
            found[path] = parts[2]
    return found


def check(address: str, branch: str, home: str | None = None) -> list[dict[str, str]]:
    """The problems a build of `branch` of the repository at `address` would meet at once (none: [])."""
    from sudoo.repos import mirror

    try:
        address, branch = mirror.safe_address(address), mirror.safe_ref(branch)
    except mirror.GitError as refused:
        return [problem("access", str(refused))]
    ok, out, err = _git(["ls-remote", "--heads", "--", address, f"refs/heads/{branch}"])
    if not ok:
        from sudoo.core.hints import friendly_hint

        return [problem("access", f"The panel cannot read the repository {address}.",
                        friendly_hint(err) or "Check the deploy key or the GitHub App's access to the repository, "
                        "then push again.")]  # fmt: skip
    head = out.split()[0] if out.split() else ""
    if not head:
        return [problem("branch", f"The branch {branch} does not exist on GitHub any more.",
                        f"Push the branch {branch} again, or delete its instance.")]  # fmt: skip
    return _submodules(address, head, home)


def _submodules(address: str, head: str, home: str | None) -> list[dict[str, str]]:
    from sudoo.repos import mirror, submodule_guard

    try:
        path = mirror.refresh(address)
    except mirror.GitError:
        return []  # the copy cannot be made now: the clone checks the submodules itself
    ok, out, _ = _git(["config", "--blob", f"{head}:.gitmodules", "--get-regexp", r"^submodule\..*\.(path|url)$"],
                      cwd=path)  # fmt: skip
    subs = parse_gitmodules(out) if ok else []
    found = []
    for sub_path, url in subs:
        try:
            submodule_guard.check_address(url, sub_path)
            submodule_guard.check_scope(url, home, sub_path)
        except submodule_guard.SubmoduleRefused as refused:
            found.append(problem("submodule", str(refused), refused.hint or str(refused)))
    if found or not subs or not settings.build_preflight_pinned:
        return found
    ok, out, _ = _git(["ls-tree", head, "--", *(p for p, _ in subs)], cwd=path)
    pinned = parse_pinned(out) if ok else {}
    for sub_path, url in subs:
        commit = pinned.get(sub_path)
        if commit and not _fetchable(url, commit):
            found.append(problem("pinned", f"The submodule {sub_path} points to commit {commit[:12]}, which its "
                                 f"repository {url} does not have.", f"Push that commit to {url}, or point the "
                                 "submodule at a commit it has, then push again."))  # fmt: skip
    return found


def _fetchable(url: str, commit: str) -> bool:
    from sudoo.repos import mirror

    try:
        url, commit = mirror.safe_address(url), mirror.safe_ref(commit)
    except mirror.GitError:
        return False
    with tempfile.TemporaryDirectory(prefix="sudoo-preflight-") as tmp:
        ok, _, _ = _git(["init", "-q", "--bare", tmp])
        if not ok:
            return True  # nothing can be said: not a problem of the repository
        ok, _, _ = _git(["fetch", "-q", "--depth=1", "--", url, commit], cwd=Path(tmp))
        return ok


def project_check(name: str) -> list[dict[str, str]]:
    """check() for instance `name` when it follows a project's repository (BUILD_PREFLIGHT on); [] otherwise."""
    if not settings.build_preflight:
        return []
    from sudoo import projects
    from sudoo.instances import store

    env = store.read_env(name)
    project = projects.get(env.get("PROJECT") or "") if env.get("PROJECT") else None
    if not project or not project.get("repository") or not env.get("GIT_BRANCH"):
        return []
    address = f"https://github.com/{project['repository']}"
    return check(address, env["GIT_BRANCH"], str(project["id"]))


def fail_fast(job: Any, name: str, found: dict[str, str]) -> None:
    """The job of a build stopped by the preflight: it fails with the reason, without starting anything."""
    from sudoo.core.jobs import JobError

    job.step("Checking the repository before the build")
    raise JobError(found["message"], hint=found["hint"])
