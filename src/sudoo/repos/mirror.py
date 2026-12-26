"""A copy of each project's repository kept by the panel itself, to compare branches without touching any instance.

One bare clone per repository in <ODOO_ROOT>/manager/mirrors/<owner>__<repo>.git, made without file contents
(`--filter=blob:none`) when the git server supports partial clone filters (GitHub does): git downloads only the history
and the folder listings, and the panel fetches the contents of the few files it reads (the modules' __manifest__.py)
in one request (prefetch). A server that does not support filters (uploadpack.allowFilter off, plain "dumb" HTTP)
gets a complete copy instead, and a light copy whose server stopped supporting them is cloned again whole: git would
otherwise fetch every missing object on its own, one `git fetch` each. git never fetches a missing object behind the
panel's back (GIT_NO_LAZY_FETCH), and at most GIT_MAX_PARALLEL git processes run at once (run_git). It is fetched
again at most every FETCH_SECONDS. git reaches GitHub the usual way (github.configure_git: the GitHub App's token, a deploy key or
anonymously), so a repository the panel can build is a repository it can compare. The repository of a project made for the
preview of a fork is read without that access, and so are its submodules (public_only), into copies of their own
(mirrors/public): what a copy read with access holds is never shown there. Nothing in it is ever checked out
or run: the manifests are read as Python literals (ast.literal_eval), never executed.

    refresh(address)               the clone, made or fetched; GitError when git cannot read the repository
    run_git(args)                  a git command, within GIT_MAX_PARALLEL, never fetching missing objects lazily
    prefetch(path, oids)           download the given files of a light copy in one request
    contents(path, oids)           {object id: text} of the given files (one `git cat-file --batch`)
    counts(path, base, head)       (ahead, behind): commits of head not in base, and of base not in head
    log(path, base, head)          the commits of head not in base, newest first
    changed_files(path, base, head)    the files that differ between the two (paths)
    merge_check(path, base, head)  whether merging head into base would be clean, and the conflicting files
    manifests(path, sha)           {module: {"path", "version", "name"}} of every module at that commit
    migrations(path, sha, folder, version)  the migration scripts of a module for one version
"""

from __future__ import annotations

import ast
import contextlib
import os
import re
import shutil
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path, PurePosixPath
from typing import Any

from sudoo.config import settings
from sudoo.core.shared import KeyedLocks
from sudoo.repos import change_kind
from sudoo.repos.gitrepo import NETWORK, NO_SSH, git, public_env, without_access

FETCH_SECONDS = 30
LOG_LIMIT = 50
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
MANIFEST_MAX_BYTES = 200_000
LINK = "120000"  # the mode git gives a symbolic link
_SKIP = ("/setup/", "/node_modules/", "/__pycache__/")

# one lock per copy for every worker process (a flock): a first clone and a fetch never run twice at once, and the
# fetch throttle reads the time of the last fetch from the copy itself (STAMP), not from one process's memory
_locks = KeyedLocks("mirror-")
STAMP = "panel-fetched"


class GitError(Exception):
    """git could not read the repository or a commit; the message is meant for people."""


# the repository addresses git is ever given here: https://, ssh://, git@host:path (scp form), and file:// or an
# absolute path (local repositories, as the tests use). Never an option (a leading "-", such as --upload-pack=...),
# never a remote helper (ext::, fd::, any "<transport>::"), never whitespace or control characters.
_ADDRESS_RE = re.compile(
    r"^(?:https://(?:[^\s/@:]+(?::[^\s/@]*)?@)?[A-Za-z0-9.-]+(?::\d{1,5})?/[^\s]*"
    r"|ssh://(?:[A-Za-z0-9._-]+@)?[A-Za-z0-9.-]+(?::\d{1,5})?/[^\s]*"
    r"|[A-Za-z0-9._-]+@[A-Za-z0-9.-]+:[^\s/-][^\s]*"
    r"|file:///[^\s]*"
    r"|/[^\s]*)$"
)
_REF_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._/+@-]{0,254}$")


def safe_address(address: str) -> str:
    """`address` when it is a repository address the panel uses (https, ssh, git@host:path, a local path); GitError
    otherwise. Nothing that git could read as an option or a command reaches git."""
    if not isinstance(address, str) or not _ADDRESS_RE.match(address) or "::" in address:
        raise GitError("This is not a repository address the panel can use.")
    if any(ord(char) < 32 or ord(char) == 127 for char in address):
        raise GitError("This is not a repository address the panel can use.")
    return address


def safe_ref(ref: str) -> str:
    """`ref` (a branch name or a commit) when git cannot read it as an option; GitError otherwise."""
    if not isinstance(ref, str) or not _REF_RE.match(ref) or ".." in ref:
        raise GitError("This is not a branch or commit the panel can use.")
    return ref


class _Slots:
    """At most GIT_MAX_PARALLEL git processes at once in this process (read at each start: a change applies at once)."""

    def __init__(self) -> None:
        self._changed = threading.Condition()
        self._running = 0

    @contextlib.contextmanager
    def held(self, until: float | None = None) -> Iterator[None]:
        """A slot, or TimeoutError when there is none by `until` (time.monotonic())."""
        with self._changed:
            while self._running >= max(1, int(settings.git_max_parallel)):
                if until is not None and time.monotonic() >= until:
                    raise TimeoutError("no free slot for git")
                self._changed.wait(timeout=1 if until is None else max(0.01, min(1, until - time.monotonic())))
            self._running += 1
        try:
            yield
        finally:
            with self._changed:
                self._running -= 1
                self._changed.notify()


SLOTS = _Slots()
NO_LAZY_FETCH = {"GIT_NO_LAZY_FETCH": "1"}


def run_git(
    args: list[str],
    *,
    public: bool = False,
    stdin: str | bytes | None = None,
    timeout: float = 120,
    text: bool = True,
    lazy: bool = False,
    env: dict[str, str] | None = None,
    in_all: bool = False,
) -> subprocess.CompletedProcess[Any]:
    """Run a git command (an argument list starting with "git") and return what it did: within GIT_MAX_PARALLEL, and
    without fetching a missing object on its own unless `lazy` (a merge needs the contents it compares; git fetches
    those in batches). The program is always git itself, never taken from the arguments; the callers check the
    addresses and refs they pass (safe_address, safe_ref) and put "--" before them. `in_all`: `timeout` counts the wait
    for a free slot too (TimeoutError when there is none in time)."""
    if not args or args[0] != "git":
        raise GitError("Only git runs here.")
    if public or _reads_as_public(args):  # without the panel's access
        args, env = _without_ssh(args), {**public_env(), **(env or {})}
    extra = {**({} if lazy else NO_LAZY_FETCH), **(env or {})}
    until = time.monotonic() + timeout if in_all else None
    with SLOTS.held(until):
        left = timeout if until is None else max(0.1, until - time.monotonic())
        return subprocess.run(
            ["git", *args[1:]], input=stdin, capture_output=True, text=text, timeout=left,
            env={**os.environ, **extra} if extra else None,
        )  # fmt: skip


def _without_ssh(args: list[str]) -> list[str]:
    """The git command with NO_SSH as the last of its options: a later one counts."""
    end = 1
    while end < len(args) and args[end] in ("-c", "-C"):
        end += 2
    return [*args[:end], *NO_SSH, *args[end:]]


def _reads_as_public(args: list[str]) -> bool:
    """Whether the git command has none of the panel's access: its options leave SSH out (NO_SSH), it runs in a copy
    read that way, or it reads a repository read that way (public_only)."""
    if NO_SSH[-1] in args or _in_public_copy(args):
        return True
    address = args.index("--") + 1 if "--" in args and NETWORK & set(args) else len(args)
    return address < len(args) and public_only(args[address])


def _public_folder() -> Path:
    return settings.manager_dir / "mirrors" / "public"


def _in_public_copy(args: list[str]) -> bool:
    """Whether the git command runs in a copy that is read without the panel's access."""
    where = args.index("-C") + 1 if "-C" in args else len(args)
    return where < len(args) and Path(args[where]).parent == _public_folder()


def public_only(address: str) -> bool:
    """Whether the repository at `address` is read without the panel's access: a fork whose project was made for a
    preview, or one an administrator named (projects.read_as_public), unless it has a deploy key of its own."""
    from sudoo import projects
    from sudoo.repos import github

    rid = github.repo_id(address)
    return rid is not None and projects.repository_read_as_public(rid) and not github.has_key(rid)


def as_read(address: str, command: list[str]) -> list[str]:
    """The git command that asks the repository at `address`: without the panel's access when it is read so."""
    return without_access(_without_ssh(command)) if public_only(address) else command


def folder(address: str, public: bool | None = None) -> Path:
    """Where the copy of the repository at `address` lives. `public`: the copy read without the panel's access (None: as
    the repository's project says, public_only)."""
    from sudoo.repos import github

    public = public_only(address) if public is None else public

    name = github.repo_id(address) or re.sub(r"[^a-z0-9_.-]+", "_", address.lower()).strip("_")[-80:]
    where = _public_folder() if public else settings.manager_dir / "mirrors"
    return where / (name.replace("/", "__") + ".git")


def _run(args: list[str], timeout: float = 120, lazy: bool = False, public: bool = False) -> str:
    try:
        result = run_git(args, timeout=timeout, lazy=lazy, public=public)
    except subprocess.TimeoutExpired:
        raise GitError("GitHub did not answer in time.") from None
    except OSError as error:
        raise GitError(f"git could not run ({error.__class__.__name__}).") from None
    if result.returncode != 0:
        from sudoo.core.hints import friendly_hint

        raise GitError(friendly_hint(result.stderr) or "git could not read the repository.")
    return result.stdout


def refresh(address: str, force: bool = False, public: bool | None = None) -> Path:
    """The copy of the repository, made the first time and fetched again when it is older than FETCH_SECONDS. `public`: as
    for folder()."""
    address = safe_address(address)
    public = public_only(address) if public is None else public
    path = folder(address, public)
    with _locks[f"public-{path.name}" if public else path.name]:
        if not force and (path / "HEAD").exists() and time.time() - _fetched_at(path) < FETCH_SECONDS:
            return path
        if not (path / "HEAD").exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            light = ["--filter=blob:none"] if server_filters(address, public) is True else []
            _run(["git", "clone", "-q", "--bare", *light, "--", address, str(path)], timeout=600, public=public)
        elif partial(path) and server_filters(address, public) is False:
            _make_whole(path, address, public)
        else:
            _run(git(path, "fetch", "-q", "--prune", "origin", "+refs/heads/*:refs/heads/*"), timeout=600)
        stamp = path / STAMP
        stamp.touch()
        os.utime(stamp)
    return path


FILTERS_SECONDS = 3600
_FILTER_CAPABILITY = re.compile(r"(?:ls-remote< fetch=|\\0)[^\n]*\bfilter\b")
_filters: dict[tuple[str, bool], tuple[bool, float]] = {}
_filters_lock = threading.Lock()


def server_filters(address: str, public: bool = False) -> bool | None:
    """Whether the git server at `address` supports partial clone filters (its capabilities name "filter"): False
    for one that does not, or does not speak git's smart protocol (plain HTTP); None when it could not be asked.
    Remembered for an hour."""
    address = safe_address(address)
    with _filters_lock:
        known = _filters.get((address, public))
    if known is not None and time.monotonic() - known[1] < FILTERS_SECONDS:
        return known[0]
    try:
        done = run_git(["git", "ls-remote", "--heads", "--", address], timeout=60, env={"GIT_TRACE_PACKET": "1"},
                       public=public)  # fmt: skip
    except (subprocess.TimeoutExpired, OSError):
        return None
    if done.returncode != 0:
        return None
    supported = bool(_FILTER_CAPABILITY.search(done.stderr or ""))
    with _filters_lock:
        _filters[address, public] = (supported, time.monotonic())
    return supported


def forget_filters() -> None:
    """Ask the servers again whether they support filters (tests)."""
    with _filters_lock:
        _filters.clear()


def partial(path: Path) -> bool:
    """Whether the copy is a light one (made without file contents)."""
    found = run_git(git(path, "config", "--get", "remote.origin.promisor"), timeout=30)
    return found.stdout.strip() == "true"


def _make_whole(path: Path, address: str, public: bool = False) -> None:
    """A light copy whose server no longer supports filters is replaced by a complete one (a new clone), so git never
    looks for a missing object on that server one by one. When the clone fails the light copy stays, unchanged."""
    address = safe_address(address)
    fresh, old = path.with_name(path.name + ".whole"), path.with_name(path.name + ".light")
    for leftover in (fresh, old):
        shutil.rmtree(leftover, ignore_errors=True)
    try:
        _run(["git", "clone", "-q", "--bare", "--", address, str(fresh)], timeout=1800, public=public)
    except GitError:
        shutil.rmtree(fresh, ignore_errors=True)
        raise
    path.rename(old)
    fresh.rename(path)
    shutil.rmtree(old, ignore_errors=True)


def prefetch(path: Path, oids: list[str]) -> None:
    """Download the given files of a light copy in one request (nothing to do for a complete copy)."""
    if not oids or not partial(path):
        return
    _run_input(
        git(path, "-c", "fetch.negotiationAlgorithm=noop", "fetch", "-q", "origin", "--no-tags",
            "--no-write-fetch-head", "--recurse-submodules=no", "--filter=blob:none", "--stdin"),
        "\n".join(oids) + "\n", timeout=600,
    )  # fmt: skip


def _run_input(args: list[str], stdin: str, timeout: float) -> str:
    try:
        result = run_git(args, stdin=stdin, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise GitError("GitHub did not answer in time.") from None
    if result.returncode != 0:
        from sudoo.core.hints import friendly_hint

        raise GitError(friendly_hint(result.stderr) or "git could not read the repository.")
    return str(result.stdout)


def contents(path: Path, oids: list[str], most: int = MANIFEST_MAX_BYTES) -> dict[str, str]:
    """{object id: text} of the given files that are here (one `git cat-file --batch`; a missing one is left out), of
    each its first `most` bytes."""
    if not oids:
        return {}
    try:
        result = run_git(git(path, "cat-file", "--batch"), stdin=("\n".join(oids) + "\n").encode(), timeout=300,
                         text=False)  # fmt: skip
    except subprocess.TimeoutExpired:
        raise GitError("Reading the repository's manifests took too long.") from None
    found: dict[str, str] = {}
    data, at = result.stdout, 0
    while at < len(data):
        end = data.index(b"\n", at)
        header = data[at:end].decode(errors="replace").split()
        at = end + 1
        if len(header) == 3 and header[2].isdigit():
            size = int(header[2])
            found[header[0]] = data[at : at + size][:most].decode(errors="replace")
            at += size + 1
    return found


def _fetched_at(path: Path) -> float:
    """When the copy was last fetched (0: never, by any process)."""
    with contextlib.suppress(OSError):
        return (path / STAMP).stat().st_mtime
    return 0.0


def _sha(value: str) -> str:
    if not SHA_RE.match(value or ""):
        raise GitError("Not a commit.")
    return value


def counts(path: Path, base: str, head: str) -> tuple[int, int]:
    """(ahead, behind): commits in `head` that `base` lacks, and in `base` that `head` lacks."""
    output = _run(git(path, "rev-list", "--left-right", "--count", f"{_sha(base)}...{_sha(head)}"), timeout=60)
    behind, ahead = (int(part) for part in output.split()[:2])
    return ahead, behind


def log(path: Path, base: str, head: str, limit: int = LOG_LIMIT) -> list[dict[str, str]]:
    """The commits of `head` that `base` lacks, newest first: [{"sha", "full_sha", "subject", "author", "when"}]."""
    output = _run(
        git(path, "log", f"-{limit}", "--format=%h%x1f%H%x1f%cI%x1f%an%x1f%s", f"{_sha(base)}..{_sha(head)}", "--"),
        timeout=60,
    )
    from sudoo.repos.gitrepo import _utc

    found: list[dict[str, str]] = []
    for line in output.splitlines():
        sha, full, when, author, subject = (line.split("\x1f", 4) + ["", "", "", ""])[:5]
        found.append({"sha": sha, "full_sha": full, "subject": subject[:200], "author": author, "when": _utc(when)})
    return found


def changed_files(path: Path, base: str, head: str) -> list[str]:
    """The paths that differ between `base` and `head` (what merging head into base changes: from their common
    ancestor)."""
    output = _run(git(path, "diff", "--name-only", "--no-renames", f"{_sha(base)}...{_sha(head)}", "--"), timeout=60)
    return [line for line in output.splitlines() if line]


def merge_check(path: Path, base: str, head: str) -> dict[str, Any]:
    """Whether merging `head` into `base` is clean: {"clean", "conflicts" (paths)}. git computes the merge in memory
    (merge-tree --write-tree): nothing is checked out and no ref moves. GitError when git cannot tell."""
    args = git(path, "merge-tree", "--write-tree", "--name-only", "--no-messages", _sha(base), _sha(head))
    try:
        result = run_git(args, timeout=120, lazy=True)  # a light copy fetches the contents it merges, in batches
    except subprocess.TimeoutExpired:
        raise GitError("GitHub did not answer in time.") from None
    except OSError as error:
        raise GitError(f"git could not run ({error.__class__.__name__}).") from None
    if result.returncode not in (0, 1):
        raise GitError("git could not tell whether the branches merge cleanly.")
    lines = [line for line in result.stdout.splitlines()[1:] if line]
    return {"clean": result.returncode == 0, "conflicts": sorted(set(lines)) if result.returncode == 1 else []}


def _files(path: Path, sha: str) -> list[str]:
    return _run(git(path, "ls-tree", "-r", "--name-only", _sha(sha)), timeout=60).splitlines()


def read_manifest(text: str) -> dict[str, Any]:
    """A module's __manifest__.py as data (a Python dict literal); {} when it is not one."""
    try:
        found = ast.literal_eval(text.strip())
    except (ValueError, SyntaxError, MemoryError, RecursionError):
        return {}
    return found if isinstance(found, dict) else {}


def manifests(path: Path, sha: str, files: list[str] | None = None) -> dict[str, dict[str, Any]]:
    """{module: {"path" (its folder), "version", "name"}} of every module of the repository at commit `sha` (submodules
    are other repositories: not included)."""
    found: dict[str, dict[str, Any]] = {}
    wanted: dict[str, str] = {}  # module -> its manifest's path, the first one found
    for file in files if files is not None else _files(path, sha):
        if not file.endswith("/__manifest__.py") or any(skip in f"/{file}" for skip in _SKIP):
            continue
        wanted.setdefault(file[: -len("/__manifest__.py")].rsplit("/", 1)[-1], file)
    oids = _object_ids(path, sha, list(wanted.values()))
    prefetch(path, list(dict.fromkeys(oids.values())))  # in one request, never one per manifest
    texts = contents(path, list(dict.fromkeys(oids.values())))
    for module, file in wanted.items():
        module_path = file[: -len("/__manifest__.py")]
        if oids.get(file) not in texts:
            continue
        data = read_manifest(texts[oids[file]])
        found[module] = {
            "path": module_path,
            "version": str(data.get("version") or ""),
            "name": str(data.get("name") or module)[:120],
        }
    return found


def _object_ids(path: Path, sha: str, files: list[str]) -> dict[str, str]:
    """{path: object id} of the given files at commit `sha` (from the folder listings: nothing is downloaded)."""
    if not files:
        return {}
    found: dict[str, str] = {}
    output = _run(git(path, "ls-tree", "-r", "-z", "--full-tree", _sha(sha)), timeout=60)
    wanted = set(files)
    for item in output.split("\0"):
        info, _, name = item.partition("\t")
        parts = info.split()
        if name in wanted and len(parts) == 3 and parts[1] == "blob":
            found[name] = parts[2]
    return found


def migrations(files: list[str], module_path: str, version: str, odoo_series: str = "") -> list[str]:
    """The migration scripts of a module for `version` among `files` (the commit's paths): Odoo runs those in
    <module>/migrations/<version>/ (or upgrades/), the version written in full (18.0.1.2.0) or without the Odoo series
    (1.2.0)."""
    short = version[len(odoo_series) + 1 :] if odoo_series and version.startswith(odoo_series + ".") else version
    wanted = {version, short}
    found: list[str] = []
    for file in files:
        for folder_name in ("migrations", "upgrades"):
            prefix = f"{module_path}/{folder_name}/"
            if not file.startswith(prefix):
                continue
            parts = file[len(prefix) :].split("/")
            if len(parts) == 2 and parts[0] in wanted and parts[1].endswith(".py"):
                found.append(file)
    return sorted(found)


def reader(path: Path, sha: str) -> Callable[[str], str | None]:
    """The text of a file at commit `sha`, by its path; None when there is none. Each is fetched when it is asked for.
    With the rules of change_kind.read_file: NotRead for a link, a file behind one, and one that is too large."""
    listed: dict[str, tuple[str, str]] = {}  # path: its mode and object id
    for item in _run(git(path, "ls-tree", "-r", "-z", "--full-tree", _sha(sha)), timeout=60).split("\0"):
        info, _, name = item.partition("\t")
        if len(parts := info.split()) == 3:
            listed[name] = (parts[0], parts[2])

    def read(file: str) -> str | None:
        for one in (file, *(str(folder) for folder in PurePosixPath(file).parents)):
            if listed.get(one, ("",))[0] == LINK:
                raise change_kind.NotRead
        mode, oid = listed.get(file, ("", ""))
        if not mode.startswith("100"):  # none, or a submodule
            return None
        prefetch(path, [oid])
        limit = settings.code_check_max_file_kb * 1024
        if int(_run(git(path, "cat-file", "-s", oid), timeout=60)) > limit:
            raise change_kind.NotRead
        return contents(path, [oid], limit).get(oid)

    return read


def files_at(path: Path, sha: str) -> list[str]:
    """Every file path of the repository at commit `sha`."""
    return _files(path, sha)
