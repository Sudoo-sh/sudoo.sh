"""Git operations on an instance's code (its addons/ folder) and Odoo module discovery."""

from __future__ import annotations

import os
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

from sudoo.core.cache import VersionedMemo, settled, signature
from sudoo.core.shell import capture

_SKIP_DIRS = {"__pycache__", "node_modules", "setup"}


_NETWORK = {"clone", "fetch", "ls-remote", "pull"}
_PUBLIC = {  # the only rules git gets then, in place of those of github.configure_git
    "credential.helper": "",  # no helper, so no token of the GitHub App
    "url.https://github.com/.insteadOf": "git@github.com:",
}
NO_SSH = ("-c", "protocol.ssh.allow=never")  # no deploy key either


def git(path: str | Path, *args: str) -> list[str]:
    """`git -C <path> <args>`; without the panel's access when `path` is code that is read without it (public_only)."""
    command = ["git", "-C", str(path), *args]
    return without_access(command) if args and args[0] in _NETWORK and public_only(path) else command


def public_env() -> dict[str, str]:
    """The environment of a git command that has none of the panel's access to repositories; its arguments need NO_SSH."""
    rules = {"GIT_CONFIG_COUNT": str(len(_PUBLIC))}
    for number, (key, value) in enumerate(_PUBLIC.items()):
        rules |= {f"GIT_CONFIG_KEY_{number}": key, f"GIT_CONFIG_VALUE_{number}": value}
    return rules


def without_access(command: list[str]) -> list[str]:
    """The git command with none of the panel's access to repositories: it reads what is public only."""
    return ["env", *(f"{key}={value}" for key, value in public_env().items()), command[0], *NO_SSH, *command[1:]]


PUBLIC_ENV = "PUBLIC_CODE"


def public_only(path: str | Path) -> bool:
    """Whether `path` is the code of an instance that reads its repository without the panel's access (a preview of a
    fork: PUBLIC_CODE in its .env). Products an administrator added to it are not its own code."""
    from sudoo import products
    from sudoo.config import settings
    from sudoo.instances import store

    try:
        name, *inside = Path(path).relative_to(settings.instances_dir).parts
    except ValueError:  # not an instance's folder
        return False
    if products.LINKED_FOLDER in inside:
        return False
    return store.exists(name) and store.read_env(name).get(PUBLIC_ENV) == "true"


def branch_on_github(addons: Path, branch: str) -> bool | None:
    """True when `branch` exists on GitHub, False when GitHub says it does not, None when GitHub was not reachable."""
    try:
        result = subprocess.run(
            git(addons, "ls-remote", "--heads", "origin", f"refs/heads/{branch}"),
            capture_output=True,
            text=True,
            timeout=60,
        )
    except subprocess.TimeoutExpired:
        return None
    if result.returncode != 0:
        return None
    return bool(result.stdout.strip())


_ORIGINS: VersionedMemo[str] = VersionedMemo(seconds=3600)


def _address_rules() -> tuple[tuple[str, str], ...]:
    """git's address rules for this process (github.configure_git), which change how `get-url` answers."""
    return tuple(sorted((key, value) for key, value in os.environ.items() if key.startswith("GIT_CONFIG_")))


def origin_url(addons: Path) -> str:
    """The repository's address. A webhook delivery asks for it for every instance, so it is remembered while
    .git/config and git's address rules stay the same (core/cache.py)."""
    config = signature(addons / ".git" / "config")
    version = (config if settled(config) else time.monotonic_ns(), _address_rules())
    return _ORIGINS.get(str(addons), version, lambda: capture(git(addons, "remote", "get-url", "origin")))


def head(addons: Path) -> str:
    return capture(git(addons, "rev-parse", "HEAD"))


def commits(addons: Path, count: int = 8, ref: str = "HEAD") -> list[dict[str, str]]:
    """Recent commits, `ref` first: [{"sha" (short), "full_sha", "subject", "when" (ISO 8601, UTC), "author"}]. The fields are
    split by the unit separator, which a subject or a name never contains (a "|" may)."""
    result: list[dict[str, str]] = []
    output = capture(
        git(
            addons, "log", f"-{count}", "--format=%h%x1f%H%x1f%cI%x1f%an%x1f%s", *(() if ref == "HEAD" else (ref, "--"))
        )
    )
    for line in output.splitlines():
        sha, full, when, author, subject = (line.split("\x1f", 4) + ["", "", "", ""])[:5]
        result.append({"sha": sha, "full_sha": full, "subject": subject, "when": _utc(when), "author": author})
    return result


def commit(addons: Path, ref: str = "HEAD") -> dict[str, str] | None:
    """One commit, as commits() shows it ("@{upstream}": the latest one fetched from GitHub), or None."""
    output = capture(git(addons, "log", "-1", "--format=%h%x1f%H%x1f%cI%x1f%an%x1f%s", ref, "--"))
    if not output.strip():
        return None
    sha, full, when, author, subject = (output.strip().split("\x1f", 4) + ["", "", "", ""])[:5]
    return {"sha": sha, "full_sha": full, "subject": subject, "when": _utc(when), "author": author}


def _utc(when: str) -> str:
    """git's ISO 8601 date in UTC (2026-11-18T06:34:19Z), or as given when git wrote something else."""
    try:
        return datetime.fromisoformat(when).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return when


def submodules(addons: Path) -> list[dict[str, str]]:
    """Top-level submodules: [{"path", "sha", "url"}]."""
    result: list[dict[str, str]] = []
    for line in capture(git(addons, "submodule", "status")).splitlines():
        parts = line[1:].split()
        if len(parts) >= 2:
            url = capture(git(addons, "config", "-f", ".gitmodules", f"submodule.{parts[1]}.url"))
            result.append({"path": parts[1], "sha": parts[0][:8], "url": url})
    return result


def snapshot(addons: Path) -> dict[str, str]:
    """{path relative to addons: checked-out commit} for the repository and all submodules."""
    heads = {".": head(addons)}
    for line in capture(git(addons, "submodule", "status", "--recursive")).splitlines():
        parts = line[1:].split()
        if len(parts) >= 2:
            heads[parts[1]] = parts[0]
    return heads


def changed_modules(addons: Path, before: dict[str, str], after: dict[str, str]) -> list[str]:
    """Names of Odoo modules with files changed between two snapshots."""
    modules: set[str] = set()
    for path, new in after.items():
        old = before.get(path)
        if not old or not new or old == new:
            continue
        repo = addons / path
        for changed_file in capture(git(repo, "diff", "--name-only", old, new)).splitlines():
            folder = (repo / changed_file).parent
            while folder != addons and addons in folder.parents:
                if (folder / "__manifest__.py").exists():
                    modules.add(folder.name)
                    break
                folder = folder.parent
    return sorted(modules)


def module_folders(addons: Path, max_depth: int = 4) -> list[Path]:
    """Folders under `addons` that directly contain Odoo modules (these make up Odoo's addons_path)."""
    found: list[Path] = []
    base_depth = len(addons.parts)
    for dirpath, dirnames, filenames in os.walk(addons):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in _SKIP_DIRS)
        if "__manifest__.py" in filenames:
            dirnames[:] = []  # a module: do not look inside it
            continue
        if any((Path(dirpath) / d / "__manifest__.py").exists() for d in dirnames):
            found.append(Path(dirpath))
        if len(Path(dirpath).parts) - base_depth >= max_depth:
            dirnames[:] = []
    return found


def submodule_paths(addons: Path) -> list[str]:
    """The paths of the submodules the repository's .gitmodules declares (its own level only)."""
    return [
        line.split(" ", 1)[1].strip().strip("/")
        for line in capture(git(addons, "config", "-f", ".gitmodules", "--get-regexp", r"\.path$")).splitlines()
        if " " in line
    ]


def _inside(relative: str, paths: list[str]) -> bool:
    return any(relative == s or relative.startswith(s + "/") for s in paths)


def _modules_in(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir() if (p / "__manifest__.py").exists())


def own_modules(addons: Path) -> list[str]:
    """Modules that belong to the repository itself, not to its submodules."""
    paths = submodule_paths(addons)
    modules: list[str] = []
    for folder in module_folders(addons):
        if not _inside(str(folder.relative_to(addons)), paths):
            modules += _modules_in(folder)
    return modules


def submodule_modules(addons: Path, chosen: list[str] | None = None) -> list[str]:
    """Modules found in the repository's submodules (and the submodules inside them): of every submodule when
    `chosen` is None, else only under those paths (a submodule's path, or a folder inside one, such as a nested
    submodule). A chosen path outside every submodule gives nothing, so a list never reaches the repository's own
    folders, which own_modules covers."""
    paths = submodule_paths(addons)
    if chosen is not None:
        paths = [c for c in (c.strip().strip("/") for c in chosen) if c and _inside(c, paths)]
    if not paths:
        return []
    modules: list[str] = []
    for folder in module_folders(addons):
        if _inside(str(folder.relative_to(addons)), paths):
            modules += [m for m in _modules_in(folder) if m not in modules]
    return modules
