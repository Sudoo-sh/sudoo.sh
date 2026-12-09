"""Cloning a customer's repository together with its submodules, without letting its .gitmodules reach anywhere.

A repository names its submodules itself, so whoever owns it chooses the addresses the server connects to. Two limits:

* git may use only https and ssh (`protocol.allow=never` with those two allowed again), whatever the host's git
  defaults are: no file path, no ext:: command, no plain git:// or http://. The setting is passed to the submodule
  clones git starts itself.
* before a submodule is fetched, its address from .gitmodules is checked: a relative address stays on the parent's
  host, any other must be https or ssh and its host must resolve to public addresses only (the rule notifications
  use). Submodules of submodules are checked the same way, down to MAX_DEPTH levels.

The host name is resolved once here and again by git, so a name that answers differently the second time is not
caught; the protocol limit and the address check together close the file, command and plain-address routes."""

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


def check_address(url: str) -> None:
    """Raise JobError unless git may fetch this submodule address."""
    host = host_of(url)
    if host is None:
        return
    found = resolve(host)
    if not found or not all(public(ip) for ip in found):
        raise JobError(f"A submodule points at a private or local address ({host[:60]}), so it was not fetched.")


def check_scope(url: str, home: str | None) -> None:
    """Raise JobError when the address is the repository of another project of this panel (`home`: the project the
    code belongs to), unless SUBMODULES_OF_OTHER_PROJECTS allows it: the installation's token reads every repository of
    its owner, so the panel does not fetch a project's code for someone who was not given that project."""
    from sudoo import projects
    from sudoo.config import settings
    from sudoo.repos import github

    if settings.submodules_of_other_projects or url.strip().startswith(("./", "../")):
        return
    repository = github.repo_id(url)
    other = projects.by_repository(repository) if repository else None
    if other is not None and str(other["id"]) != (home or ""):
        raise JobError("A submodule is the repository of another project, so it was not fetched.")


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
        for _, url in subs:
            check_scope(url, home)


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


def fetch_submodules(job: Any, folder: Path, depth: int = 0, home: str | None = None) -> None:
    """The submodules of the clone in `folder`, level by level, each address checked before it is fetched."""
    subs = declared(folder)
    if not subs:
        return
    if depth >= MAX_DEPTH:
        raise JobError("The submodules are nested too deeply.")
    for _, url in subs:
        check_address(url)
        check_scope(url, home)
    job.run(["git", "-C", str(folder), *PROTOCOLS, "submodule", "update", "--init"], timeout=1800)
    for path, _ in subs:
        if (folder / path).is_dir():
            fetch_submodules(job, folder / path, depth + 1, home)


def clone(job: Any, repo: str, branch: str, target: Path) -> None:
    """`git clone --recurse-submodules -b branch repo target`, with the limits above."""
    job.run(["git", *PROTOCOLS, "clone", "-b", branch, "--", repo, str(target)], timeout=1800)
    fetch_submodules(job, target, home=home_of(target))
