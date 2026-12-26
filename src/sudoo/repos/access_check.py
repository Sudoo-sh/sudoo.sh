"""Code access check before an instance is created: can the panel read the repository, does the branch exist, and
can it read every submodule's repository with the access it has (private ones included)?

The New instance form and a branch's Create instance dialog ask as soon as a repository and branch are chosen
(GET /api/v1/repositories/access-check, CREATE_ACCESS_CHECK), and keep Create waiting while there is a problem. The
creation job asks again first (instances/operations.create, while BUILD_PREFLIGHT is on), so an instance created
through the API or the command line fails at once with the same plain message, before anything is prepared.

It is repos/preflight.check with readable_submodules: the same access, branch and submodule address checks as before
a build, plus one `git ls-remote` per submodule. A result is kept CREATE_ACCESS_CHECK_CACHE_SECONDS for the same
repository and branch, so filling in the form does not ask again and again; one caller asks at a time for each, the
others wait for its answer. `refresh` (Check again) always asks anew, and a creation never trusts a remembered problem:
the access may have been given meanwhile. Both stay small: at most _KEEP results, and a lock only for a repository and
branch being checked right now (dropped when its last caller is done).
"""

from __future__ import annotations

import hashlib
import subprocess
import threading
import time
from collections.abc import Callable
from functools import partial
from typing import Any

from sudoo.config import settings
from sudoo.repos import mirror

_CACHE: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}
_LOCKS: dict[tuple[str, str], list[Any]] = {}  # key -> [lock, callers using it]; only while a check runs
_GUARD = threading.Lock()
_KEEP = 256  # results remembered at most
UNUSED_BRANCH = "none-such-branch"  # stands for a branch that does not exist where only the rights are asked


def _home(address: str) -> str | None:
    """The project whose repository this is (a submodule may not be another project's repository unless allowed)."""
    from sudoo import projects
    from sudoo.repos import github

    found = projects.by_repository(github.repo_name(address) or "")
    return str(found["id"]) if found else None


def _run(address: str, branch: str) -> dict[str, Any]:
    from sudoo.repos import preflight

    problems = preflight.check(address, branch, _home(address), readable_submodules=True)
    return {"ok": not problems, "problems": problems, "checked_at": time.time()}


def _key(address: str, branch: str) -> tuple[str, str]:
    return address.strip().lower().removesuffix(".git").rstrip("/"), branch


def check(address: str, branch: str, refresh: bool = False, trust_problems: bool = True) -> dict[str, Any]:
    """{"ok", "problems": [{"code", "message", "hint", "technical"?, "fix"?}], "checked_at"} for `branch` of the
    repository at `address`, from the cache when it is fresh enough (`refresh`: never; `trust_problems` False: only a
    result without problems is reused)."""
    key = _key(address, branch)
    with _GUARD:
        held = _LOCKS.setdefault(key, [threading.Lock(), 0])
        held[1] += 1
    try:
        with held[0]:
            keep = max(0, int(settings.create_access_check_cache_seconds))
            kept = _CACHE.get(key)
            fresh = kept and keep and time.monotonic() - kept[0] < keep
            if kept and fresh and not refresh and (trust_problems or kept[1]["ok"]):
                return kept[1]
            result = _run(address, branch)
            with _GUARD:
                _CACHE.pop(key, None)  # the newest last, so the oldest goes first
                _CACHE[key] = (time.monotonic(), result)
                while len(_CACHE) > _KEEP:
                    _CACHE.pop(next(iter(_CACHE)))
            return result
    finally:
        with _GUARD:
            held[1] -= 1
            if held[1] == 0 and _LOCKS.get(key) is held:
                del _LOCKS[key]


def stand_in(address: str) -> tuple[str, Callable[[Any], Any]]:
    """For a repository that the caller may not know of: (the address of a name nobody uses in the same account, what
    turns an answer about it into one about `address`). So the words, the way to fix it and the time it takes are those
    of a repository that does not exist, and the hidden one is not read."""
    from sudoo.repos import github

    name = github.repo_name(address) or address
    named, unused = name.rpartition("/")[2], _unused(name.lower())
    before, _, after = address.rpartition(named)

    def said(value: Any) -> Any:
        if isinstance(value, dict):  # "repo" is a repository's id: always in lower case
            return {key: _named(each, unused, named.lower() if key == "repo" else named) for key, each in value.items()}
        return [said(each) for each in value] if isinstance(value, list) else _named(value, unused, named)

    return f"{before}{unused}{after}", said


def _unused(text: str) -> str:
    return "none-" + hashlib.sha256(text.encode()).hexdigest()[:24]


def unused_branch(address: str, branch: str) -> str:
    """The name of a branch nobody uses, in the place of one that the caller may not know of."""
    return _unused(f"{address.lower()} {branch}")


def _named(value: Any, unused: str, named: str) -> Any:
    """`value` (a text, or what holds texts) with `named` for `unused`."""
    if isinstance(value, dict):
        return {key: _named(each, unused, named) for key, each in value.items()}
    if isinstance(value, list):
        return [_named(each, unused, named) for each in value]
    return value.replace(unused, named) if isinstance(value, str) else value


def as_seen(address: str, branch: str, unseen: bool, unseen_branch: bool, read: Callable[[str, str], Any]) -> Any:
    """read(address, branch) for a caller who may not know of the repository (`unseen`) or of the branch: a name nobody
    uses is read in its place, and the answer, or the error that says why there is none, speaks of the one named."""
    if unseen:
        other, said = stand_in(address)
        asked = (other, branch)
    elif unseen_branch:
        unused = unused_branch(address, branch)
        asked, said = (address, unused), partial(_named, unused=unused, named=branch)
    else:
        return read(address, branch)
    try:
        return said(read(*asked))
    except mirror.GitError as error:
        raise type(error)(said(str(error))) from None


def unreachable(address: str, branch: str, *, unseen: bool = False, unseen_branch: bool = False) -> str | None:
    """Why no instance can be given `branch` of the repository: it cannot be read or has no such branch, in plain words,
    or None (CREATE_REPOSITORY_CHECK). A remembered check() that could read them is enough. When the repository does
    not answer, a branch the panel knows is let through, as a creation always was: its job asks again."""
    from sudoo.repos import preflight

    hidden = unseen or unseen_branch
    if not settings.create_repository_check or (not hidden and _read_lately(address, branch)):
        return None
    found = as_seen(address, branch, unseen, unseen_branch, preflight.unreachable)
    if not found or (found["code"] == "unanswered" and not hidden and _known(address, branch)):
        return None
    return f"{found['message']} {found['hint']}"


def _read_lately(address: str, branch: str) -> bool:
    """Whether a check() that is still remembered could read the branch (its submodules may have had a problem)."""
    kept = _CACHE.get(_key(address, branch))
    if kept is None or time.monotonic() - kept[0] >= max(0, int(settings.create_access_check_cache_seconds)):
        return False
    return not any(each["code"] in ("access", "branch") for each in kept[1]["problems"])


def _known(address: str, branch: str) -> bool:
    """Whether the panel knows the branch without asking: from its project, or its own copy of the repository."""
    from sudoo import projects
    from sudoo.repos import github

    project = projects.by_repository(github.repo_name(address) or "")
    if project is not None and (not branch or branch in (project.get("branches") or {})):
        return True
    path = mirror.folder(address)
    if not (path / "HEAD").exists():
        return False
    if not branch:
        return True
    try:
        named = mirror.git(path, "rev-parse", "--verify", "-q", f"refs/heads/{mirror.safe_ref(branch)}")
        return mirror.run_git(named, timeout=5).returncode == 0
    except (mirror.GitError, subprocess.TimeoutExpired, OSError):
        return False


def check_as_missing(address: str, branch: str, *, only_branch: bool = False, refresh: bool = False) -> dict[str, Any]:
    """check() for a repository (`only_branch`: a branch) that the caller may not know of: what it answers for one that
    does not exist."""
    found: dict[str, Any] = as_seen(address, branch, not only_branch, only_branch, partial(check, refresh=refresh))
    return found


def forget() -> None:
    """Drop every remembered result (tests; access given or taken on the Code access page)."""
    with _GUARD:
        _CACHE.clear()  # the locks of running checks stay: their callers release them
