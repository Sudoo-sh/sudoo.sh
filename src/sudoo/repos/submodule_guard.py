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
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from sudoo.core.jobs import JobError
from sudoo.notifications.guard import public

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
            "Submodules must come from a public server such as GitHub: change its url in the repository's "
            ".gitmodules, push the change and try again.",
            path=path,
            address=_short(url),
            host=host[:60],
        )


def check_scope(url: str, home: str | None, path: str | None = None) -> None:
    """Raise SubmoduleRefused when the address is the repository of another project of this panel (`home`: the
    project the code belongs to), unless that project lists it under Projects allowed as submodules
    (projects/submodule_projects.py) or SUBMODULES_OF_OTHER_PROJECTS allows it everywhere: the installation's token
    reads every repository of its owner, so the panel does not fetch a project's code for someone who was not given
    that project."""
    from sudoo import projects
    from sudoo.config import settings
    from sudoo.projects import submodule_projects
    from sudoo.repos import github

    if settings.submodules_of_other_projects or url.strip().startswith(("./", "../")):
        return
    repository = github.repo_id(url)
    other = projects.by_repository(repository) if repository else None
    if other is None or str(other["id"]) == (home or ""):
        return
    if home and submodule_projects.allows(home, str(other["id"])):
        return
    name = str(other.get("name") or other["id"])
    shown = github.repo_name(url) or str(other.get("repository") or repository)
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

    done = subprocess.run(["git", "-C", str(folder), "remote", "get-url", "origin"], capture_output=True, text=True)
    repository = github.repo_id(done.stdout.strip()) if done.returncode == 0 else None
    found = projects.by_repository(repository) if repository else None
    return str(found["id"]) if found else None


def check_folder(folder: Path) -> None:
    """check_scope for every submodule `folder`'s .gitmodules declares (before they are updated)."""
    subs = declared(folder)
    if subs:
        home = home_of(folder)
        for path, url in subs:
            check_scope(url, home, path)


def _config(folder: Path, *args: str) -> list[str]:
    done = subprocess.run(
        ["git", "-C", str(folder), "config", "-f", ".gitmodules", *args], capture_output=True, text=True
    )
    return done.stdout.splitlines() if done.returncode == 0 else []


def declared(folder: Path) -> list[tuple[str, str]]:
    """[(path, address)] of the submodules `folder`'s .gitmodules declares."""
    result = []
    for line in _config(folder, "--get-regexp", r"^submodule\..*\.url$"):
        key, _, url = line.partition(" ")
        name = key[len("submodule.") : -len(".url")]
        paths = _config(folder, "--get", f"submodule.{name}.path")
        if paths:
            result.append((paths[0], url))
    return result


def fetch_submodules(job: Any, folder: Path, depth: int = 0, home: str | None = None, prefix: str = "") -> None:
    """The submodules of the clone in `folder`, level by level, each address checked before it is fetched (`prefix`:
    where `folder` is in the top clone, so a message names a nested submodule by its whole path)."""
    subs = declared(folder)
    if not subs:
        return
    if depth >= MAX_DEPTH:
        raise SubmoduleRefused(
            "too_deep",
            f"The submodules are nested more than {MAX_DEPTH} levels deep, so the deeper ones were not downloaded.",
            "Flatten the submodules (add the deep ones to the repository directly), push the change and try again.",
            path=prefix.rstrip("/") or None,
        )
    for path, url in subs:
        check_address(url, prefix + path)
        check_scope(url, home, prefix + path)
    job.run(["git", "-C", str(folder), *PROTOCOLS, "submodule", "update", "--init"], timeout=1800)
    for path, _ in subs:
        if (folder / path).is_dir():
            fetch_submodules(job, folder / path, depth + 1, home, f"{prefix}{path}/")


def clone(job: Any, repo: str, branch: str, target: Path) -> None:
    """`git clone --recurse-submodules -b branch repo target`, with the limits above."""
    job.run(["git", *PROTOCOLS, "clone", "-b", branch, "--", repo, str(target)], timeout=1800)
    fetch_submodules(job, target, home=home_of(target))
