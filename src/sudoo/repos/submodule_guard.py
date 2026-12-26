"""Cloning a customer's repository together with its submodules, without letting its .gitmodules reach anywhere.

A repository names its submodules itself, so whoever owns it chooses the addresses the server connects to. Two limits:

* git may use only https and ssh (`protocol.allow=never` with those two allowed again), whatever the host's git
  defaults are: no file path, no ext:: command, no plain git:// or http://. The setting is passed to the submodule
  clones git starts itself.
* before a submodule is fetched, its address from .gitmodules is checked: a relative address stays on the parent's
  host, any other must be https or ssh and its host must resolve to public addresses only (the rule notifications
  use). Submodules of submodules are checked the same way, down to MAX_DEPTH levels.

The host name is resolved once here and again by git, so a name that answers differently the second time is not
caught; the protocol limit and the address check together close the file, command and plain-address routes.

A submodule that is the repository of another project of this panel is not fetched either (check_scope), unless the
project lists that one under Projects allowed as submodules (projects/submodule_projects.py) or
SUBMODULES_OF_OTHER_PROJECTS allows it everywhere. Every refusal is a SubmoduleRefused: it names the submodule's path
and address, says what to do in plain words (the job's hint) and carries the same as data (the job's
failure["submodule"]) so the web app can say it in the reader's language and link to the setting."""

from __future__ import annotations

import ipaddress
import re
import socket
import subprocess
from collections.abc import Collection
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from sudoo.core.jobs import JobError
from sudoo.notifications.guard import public
from sudoo.repos.gitrepo import NO_SSH, public_only, without_access

MAX_DEPTH = 8
CODES = ("other_project", "private_address", "host_not_found", "bad_address", "too_deep")


class SubmoduleRefused(JobError):
    """A submodule the panel did not fetch: `str()` is the short reason, `hint` the full plain explanation with what
    to do, `info` the same as data: {"key": "submodule", "code", "path", "address", "repository", "host", "project":
    {"id", "name"} | None, "home": the id of the project whose code it is, or None}."""

    def __init__(self, code: str, reason: str, todo: str, **details: Any) -> None:
        info: dict[str, Any] = {"key": "submodule", "code": code, "path": None, "address": None, "repository": None,
                                "host": None, "project": None, "home": None}  # fmt: skip
        info.update(details)
        super().__init__(reason, hint=f"{reason} {todo}".strip(), info=info)
        self.code = code


def _named(path: str | None, capital: bool = True) -> str:
    named = f"the submodule {path}" if path else "a submodule"
    return named[0].upper() + named[1:] if capital else named


def _short(url: str) -> str:
    """An address as a message may show it: without a user or password, at most 120 characters."""
    url = re.sub(r"//[^/@\s]*@", "//", url.strip())
    return url[:120]


PROTOCOLS = ("-c", "protocol.allow=never", "-c", "protocol.https.allow=always", "-c", "protocol.ssh.allow=always")
_SCP = re.compile(r"^(?:[\w.-]+@)?([\w.-]+):(?!//)[^\s]+$")


def host_of(url: str) -> str | None:
    """The host an address connects to: None for a relative address (it stays on the parent's host); JobError when
    the address uses a way git may not."""
    url = url.strip()
    if url.startswith(("./", "../")):
        return None
    if "::" in url.split("/", 1)[0] and "://" not in url:
        raise JobError("A submodule address uses a transport that is not allowed.")
    if "://" in url:
        try:
            parts = urlsplit(url)
            host = parts.hostname
        except ValueError:
            raise JobError("A submodule address is not valid.") from None
        if parts.scheme not in ("https", "ssh") or not host:
            raise JobError("A submodule address must start with https:// or ssh://.")
        return host.lower().rstrip(".")
    found = _SCP.match(url)
    if not found or url.startswith(("/", "-")):
        raise JobError("A submodule address must be an https or ssh address.")
    return found.group(1).lower().rstrip(".")


def resolve(host: str) -> list[Any]:
    try:
        return [ipaddress.ip_address(host.strip("[]"))]
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError, OSError):
        raise JobError(f"The host of a submodule ({host[:60]}) could not be found.") from None
    return [ipaddress.ip_address(str(info[4][0]).split("%")[0]) for info in infos]


def check_address(url: str, path: str | None = None) -> None:
    """Raise SubmoduleRefused unless git may fetch this submodule address (`path`: the submodule's folder, named in
    the message)."""
    try:
        host = host_of(url)
    except JobError as error:
        raise SubmoduleRefused(
            "bad_address",
            f"{_named(path)} has an address the panel does not fetch ({_short(url)}): {error}",
            "Change its url in the repository's .gitmodules to an https:// or git@ address (such as "
            "https://github.com/owner/repo.git), push the change and try again.",
            path=path,
            address=_short(url),
        ) from None
    if host is None:
        return
    try:
        found = resolve(host)
    except JobError:
        raise SubmoduleRefused(
            "host_not_found",
            f"The host of {_named(path, capital=False)} ({host[:60]}) could not be found, so it was not downloaded.",
            "Check its url in the repository's .gitmodules for a typing mistake and that the server can reach that "
            "host, then try again.",
            path=path,
            address=_short(url),
            host=host[:60],
        ) from None
    if not found or not all(public(ip) for ip in found):
        raise SubmoduleRefused(
            "private_address",
            f"{_named(path)} points at a private or local address ({host[:60]}), so it was not downloaded.",
            "Submodules must come from a public code host: change its url in the repository's "
            ".gitmodules, push the change and try again.",
            path=path,
            address=_short(url),
            host=host[:60],
        )


def absolute(url: str, parent: str) -> str:
    """The address git makes of a submodule's: a relative one starts at its repository's own (`parent`)."""
    url = url.strip()
    if not url.startswith(("./", "../")):
        return url
    base = parent.strip().rstrip("/")
    while url.startswith(("./", "../")):
        up, _, url = url.partition("/")
        if up == ".." and ("/" in base or ":" in base):
            cut = max(base.rfind("/"), base.rfind(":"))
            base = base[: cut + 1].rstrip("/") if base[cut] == ":" else base[:cut]
    return f"{base}{'' if base.endswith(':') else '/'}{url}"


def _is_relative(url: str) -> bool:
    return url.strip().startswith(("./", "../"))


def _host(url: str) -> str | None:
    """The host of an address; None for one without (a folder of a plain project's own server)."""
    try:
        return host_of(url)
    except JobError:
        return None


def check_from(url: str, parent: str, path: str | None = None) -> None:
    """check_address for a submodule of the repository at `parent`. A relative address may stay where its repository
    is, whatever that is; with enough "../" it leads to another host, which is checked like any other."""
    full = absolute(url, parent)
    if not _is_relative(url) or (parent and _host(full) != _host(parent)):
        check_address(full, path)


_GITHUB_HOSTS = ("github.com", "www.github.com", "ssh.github.com")


def repository_of(url: str) -> str | None:
    """'Owner/Repo' of any address that leads to a GitHub repository, however it is written (https, ssh:// or git@, a
    user, a port, capital letters in the host, extra slashes), else None."""
    from sudoo.repos import github

    try:
        if host_of(url) not in _GITHUB_HOSTS:
            return github.repo_name(url)
    except JobError:
        return github.repo_name(url)
    url = url.strip()
    path = urlsplit(url).path if "://" in url else url.partition(":")[2]
    parts: list[str] = []
    for part in unquote(path).split("/"):
        if part == "..":
            parts = parts[:-1]
        elif part not in ("", "."):
            parts.append(part)
    if len(parts) < 2:
        return None
    return github.repo_name(f"{parts[0]}/{re.sub(r'(?i)[.]git$', '', parts[1])}")


def check_scope(url: str, home: str | None, path: str | None = None, parent: str = "") -> None:
    """Raise SubmoduleRefused when the address is the repository of another project of this panel (`home`: the
    project the code belongs to), unless that project lists it under Projects allowed as submodules
    (projects/submodule_projects.py) or SUBMODULES_OF_OTHER_PROJECTS allows it everywhere: the installation's token
    reads every repository of its owner, so the panel does not fetch a project's code for someone who was not given
    that project. `parent`: the address of the repository that names the submodule, for a relative one."""
    from sudoo import projects
    from sudoo.config import settings
    from sudoo.projects import submodule_projects

    if settings.submodules_of_other_projects:
        return
    named = repository_of(absolute(url, parent))
    repository = named.lower() if named else None
    other = projects.by_repository(repository) if repository else None
    if other is None or str(other["id"]) == (home or ""):
        return
    if home and submodule_projects.allows(home, str(other["id"])):
        return
    name = str(other.get("name") or other["id"])
    shown = named or str(other.get("repository") or repository)
    what = f"The submodule {path} ({shown})" if path else f"A submodule ({shown})"
    if home:
        todo = (
            f"To allow it, add {name} under Settings > Projects allowed as submodules of this project (needs access "
            "to both projects)."
        )
    else:
        todo = (
            "This code is not the repository of a project, so no project can allow it: ask a super admin to turn on "
            "Submodules of other projects in the panel's settings, or use the code through a project."
        )
    raise SubmoduleRefused(
        "other_project",
        f"{what} is the repository of the project {name}, so it was not downloaded.",
        todo,
        path=path,
        address=_short(url),
        repository=shown,
        project={"id": str(other["id"]), "name": name},
        home=home,
    )


def home_of(folder: Path) -> str | None:
    """The project whose repository `folder` is a clone of (None: not a project's repository)."""
    from sudoo import projects
    from sudoo.repos import github

    repository = github.repo_id(_origin(folder))
    found = projects.by_repository(repository) if repository else None
    return str(found["id"]) if found else None


def check_folder(folder: Path) -> None:
    """check_scope for every submodule `folder`'s .gitmodules declares (before they are updated)."""
    subs = declared(folder)
    if subs:
        home, parent = home_of(folder), _origin(folder)
        for path, url in subs:
            check_scope(url, home, path, parent)


def _git(folder: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, errors="replace")
    return done.stdout if done.returncode == 0 else ""


def _entries(out: str) -> list[tuple[str, str, str]]:
    """[(submodule's name, field, value)] of `git config -z --get-regexp`: a name may hold spaces, a value may not be
    cut at one."""
    found = []
    for entry in out.split("\0"):
        key, _, value = entry.partition("\n")
        name, _, field = key[len("submodule.") :].rpartition(".")
        if key.startswith("submodule.") and name:
            found.append((name, field, value))
    return found


FIELDS = r"^submodule\..*\.(path|url)$"


def parse_declared(out: str) -> list[tuple[str, str]]:
    """[(path, address)] of the submodules in `git config -z --get-regexp FIELDS` output. Of several
    addresses for one path each is listed, so each is checked; git never fetches one that has no path."""
    entries = _entries(out)
    paths = {name: value for name, field, value in entries if field == "path"}
    return [(paths[name], value) for name, field, value in entries if field == "url" and name in paths]


def declared(folder: Path) -> list[tuple[str, str]]:
    """[(path, address)] of the submodules `folder`'s .gitmodules declares."""
    return parse_declared(_git(folder, "config", "-z", "-f", ".gitmodules", "--get-regexp", FIELDS))


def _pinned(folder: Path) -> dict[str, str]:
    """{path: commit} of the submodules in `folder`'s index: the only folders git fetches one into."""
    found = {}
    for entry in _git(folder, "ls-files", "-s", "-z").split("\0"):
        meta, _, path = entry.partition("\t")
        if meta.startswith("160000 "):
            found[path] = meta.split()[1]
    return found


def _origin(folder: Path) -> str:
    return _git(folder, "remote", "get-url", "origin").strip()


def check_declared(folder: Path, home: str | None, prefix: str = "", only: Collection[str] | None = None) -> None:
    """check_address and check_scope for the submodules `folder`'s .gitmodules declares (`only`: at these paths)."""
    subs = [(path, url) for path, url in declared(folder) if only is None or path in only]
    parent = _origin(folder) if subs else ""
    for path, url in subs:
        check_from(url, parent, prefix + path)
        check_scope(url, home, prefix + path, parent)


def _check_registered(folder: Path, home: str | None, prefix: str, paths: Collection[str]) -> None:
    """The same for the addresses git wrote into the clone's own configuration for the submodules at `paths`, which are
    the ones it fetches."""
    listed = _entries(_git(folder, "config", "-z", "-f", ".gitmodules", "--get-regexp", FIELDS))
    where = {name: value for name, field, value in listed if field == "path" and value in paths}
    beside = {name for name, field, url in listed if field == "url" and _is_relative(url)}
    parent = _origin(folder)
    for name, _, url in _entries(_git(folder, "config", "-z", "--local", "--get-regexp", r"^submodule\..*\.url$")):
        if name in where:
            if name not in beside or _host(url) != _host(parent):
                check_address(url, prefix + where[name])
            check_scope(url, home, prefix + where[name], parent)


def _present(folder: Path, path: str, commit: str) -> bool:
    """Whether the submodule is there already with this commit, so nothing has to be fetched for it."""
    where = folder / path
    if where.is_symlink() or not (where / ".git").exists():
        return False
    done = subprocess.run(["git", "-C", str(where), "cat-file", "-e", f"{commit}^{{commit}}"], capture_output=True)
    return done.returncode == 0


def fetch_submodules(
    job: Any,
    folder: Path,
    depth: int = 0,
    home: str | None = None,
    prefix: str = "",
    *,
    only: str | None = None,
    remote: bool = False,
    force: bool = False,
    kept: bool = False,
    public: bool | None = None,
) -> None:
    """The submodules of the clone in `folder`, level by level, each address checked before it is fetched (`prefix`:
    where `folder` is in the top clone, so a message names a nested submodule by its whole path).

    `only`: just the submodule at this path, with its own. `remote`: to the latest commit of its branch. `force`: files
    that were changed are put back. `kept`: going back to code this clone had before: what is still here is used as it
    is, without asking its repository again, so going back does not depend on what may be fetched today. `public`: read
    without the panel's access (None: as the instance the folder belongs to, gitrepo.public_only)."""
    if not declared(folder):
        return
    public = public_only(folder) if public is None else public
    pinned = _pinned(folder)
    paths = [path for path in pinned if only is None or path == only]
    here = [path for path in paths if kept and _present(folder, path, pinned[path])]
    asked = [path for path in paths if path not in here]
    if depth >= MAX_DEPTH and asked:
        raise SubmoduleRefused(
            "too_deep",
            f"The submodules are nested more than {MAX_DEPTH} levels deep, so the deeper ones were not downloaded.",
            "Flatten the submodules (add the deep ones to the repository directly), push the change and try again.",
            path=prefix.rstrip("/") or None,
        )
    base = command(public, "-C", str(folder), "submodule")
    options = ["--init", *(["--force"] if force else [])]
    if asked or not here:  # everything the code names, also what git would not fetch
        check_declared(folder, home, prefix, asked if here or only is not None else None)
    if here:
        job.run([*base, "update", *options, "--no-fetch", "--", *here], timeout=1800)
    if asked:
        job.run([*base, "init", "--", *asked])
        job.run([*base, "sync", "--", *asked])  # the address of the code as it is now, not one from before
        _check_registered(folder, home, prefix, asked)
        job.run([*base, "update", *options, *(["--remote"] if remote else []), "--", *asked], timeout=1800)
    for path in paths:
        if (folder / path).is_dir() and not (folder / path).is_symlink():
            fetch_submodules(job, folder / path, depth + 1, home, f"{prefix}{path}/", remote=remote, force=force,
                             kept=kept, public=public)  # fmt: skip


def update(job: Any, folder: Path, **how: Any) -> None:
    """Bring the submodules of a project's clone to what its code asks for now (fetch_submodules, whose options `how`
    are). Every place that moves an instance's code uses this, never `git submodule update` itself."""
    fetch_submodules(job, folder, home=home_of(folder), **how)


def clone(job: Any, repo: str, branch: str, target: Path, public: bool | None = None) -> None:
    """`git clone --recurse-submodules -b branch repo target`, with the limits above (`public`: as fetch_submodules)."""
    public = public_only(target) if public is None else public
    job.run(command(public, "clone", "-b", branch, "--", repo, str(target)), timeout=1800)
    update(job, target, public=public)


def command(public: bool, *args: str) -> list[str]:
    """The git command with the ways to a repository it may use; `public`: without the panel's access."""
    where, args = (args[:2], args[2:]) if args[0] == "-C" else ((), args)
    if public:
        return without_access(["git", *where, *PROTOCOLS, *NO_SSH, *args])
    return ["git", *where, *PROTOCOLS, *args]
