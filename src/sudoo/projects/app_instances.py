"""Instances of the branches of a project whose repository is one app (repository_app.py): what a new one is made of, and the
commits its history shows.

A new instance gets the version and the other apps the project chooses, and the project's app from the branch. In
staging it is a safe copy of production instead: production's data and its other apps, with the branch's code of the
project's app (instances/built_code.py). The commits come from the panel's own copy of the repository, since such an
instance has no folder of code.
"""

from __future__ import annotations

import subprocess
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sudoo.instances import planning, store
from sudoo.projects import repository_app
from sudoo.repos import mirror
from sudoo.repos.gitrepo import commit as read_commit
from sudoo.repos.gitrepo import commits as read_commits

RECENT = 8


class NotPossible(repository_app.Refused):
    """No instance of the branch can be made as things are; the message is for people."""


def apps_for(project: Mapping[str, Any], branch: str, source: str | None = None) -> tuple[str, list[dict[str, str]]]:
    """(the version, the apps) of a new instance of `branch`; `source`: the production instance it is a copy of."""
    framework = repository_app.framework_of(project)
    code = repository_app.code_of(project)
    if framework is None:
        raise NotPossible("This project's repository is not one app.")
    if problem := framework.branch_problem(branch):
        raise NotPossible(problem, 409, "branch_name")
    ours = {"name": code["app"], "url": repository_app.address(str(project["repository"])), "ref": branch}
    if source is None:
        version, others = str(code["version"]), [dict(one) for one in code["apps"]]
    else:
        env = store.read_env(source)
        version = framework.version_of(env)
        others = repository_app._others(framework.apps_of(env), ours["name"])
    apps = [*others, ours]
    if problem := framework.apps_problem(apps, version):
        raise NotPossible(problem)
    return version, apps


def check_branch(project: Mapping[str, Any], commit: str, version: str) -> None:
    """Refuse a branch that does not hold the project's app, or whose app does not work with `version`, before anything
    is built. Raises projects.ProjectError."""
    framework = repository_app.framework_of(project)
    assert framework is not None
    found, wanted = repository_app.read(framework, str(project["repository"]), commit), repository_app.code_of(project)
    if found.name != wanted["app"]:
        raise NotPossible(
            f"This branch holds the app {found.name}, not {wanted['app']} as the project does.", 409,
            "branch_other_app", app=found.name, wanted=str(wanted["app"]),
        )  # fmt: skip
    if found.supports and version not in found.supports:
        raise NotPossible(
            f"The app on this branch works with version {', '.join(found.supports)}, and the instance would have {version}.",
            409, "branch_version", supports=", ".join(found.supports), version=version,
        )  # fmt: skip


def plan(
    project: Mapping[str, Any],
    branch: str,
    stage: str,
    user: str,
    switches: Mapping[str, Any],
    custom_name: str = "",
    source: str | None = None,
) -> dict[str, Any]:
    """The plan of a new instance of `branch`. Raises NotPossible."""
    framework = repository_app.framework_of(project)
    version, apps = apps_for(project, branch, source)
    assert framework is not None
    return planning.build_with_apps(
        framework,
        version=version,
        apps=apps,
        stage=stage,
        user=user,
        switches=switches,
        custom_name=custom_name,
        project=str(project["id"]),
        copy_of=source or "",
        repo=repository_app.address(str(project["repository"])),
        branch=branch,
        app=str(repository_app.code_of(project)["app"]),
    )


# ---------------------------------------------------------------- commits


def code_of(name: str) -> dict[str, str] | None:
    """The commits instance `name` runs, as gitrepo.snapshot gives them: "." is the project's app, the others by their
    name. None when it is no instance of a branch."""
    found = repository_app.of_instance(name)
    if found is None:
        return None
    _, framework, app = found
    return {
        ("." if one["name"] == app else one["name"]): one["commit"] for one in framework.apps_of(store.read_env(name))
    }


def _copy(project: Mapping[str, Any], commit: str = "") -> Path | None:
    """The panel's copy of the repository, fetched when `commit` is not in it yet; None when it cannot be made now."""
    address = repository_app.address(str(project["repository"]))
    path = mirror.folder(address)
    if commit and (path / "HEAD").exists() and _has(path, commit):
        return path
    try:
        path = mirror.refresh(address)
        return path if not commit or _has(path, commit) else mirror.refresh(address, force=True)
    except (mirror.GitError, OSError, subprocess.SubprocessError):
        return None


def _has(path: Path, commit: str) -> bool:
    return read_commit(path, commit) is not None


def commit(project: Mapping[str, Any], sha: str) -> dict[str, str] | None:
    """One commit of the project's app, as gitrepo.commit shows it; only its number while it cannot be read."""
    if not mirror.SHA_RE.match(sha or ""):
        return None
    path = _copy(project, sha)
    found = read_commit(path, sha) if path else None
    return found or {"sha": sha[:7], "full_sha": sha, "subject": "", "when": "", "author": ""}


def tried(details: Mapping[str, Any], project: Mapping[str, Any]) -> str:
    """The commit of the project's app that a job was building (Framework notes it in the job), "" when it did not get
    that far."""
    found = details.get("commits")
    return str(found.get(repository_app.code_of(project).get("app"), "")) if isinstance(found, Mapping) else ""


def history_folder(name: str) -> Path | None:
    """Where the history of the code of instance `name` is, for git; None when it is no instance of a branch."""
    found = repository_app.of_instance(name)
    return _copy(found[0], repository_app.commit_of(name)) if found else None


def waiting(name: str) -> tuple[Path, str] | None:
    """(the folder, the range of commits) that the branch of instance `name` has and the instance does not run yet, for
    git; None when it is no instance of a branch."""
    found = repository_app.of_instance(name)
    if found is None:
        return None
    path = mirror.refresh(repository_app.address(str(found[0]["repository"])))
    return path, f"{repository_app.commit_of(name)}..refs/heads/{store.read_env(name)['GIT_BRANCH']}"


def recent(name: str) -> list[dict[str, str]] | None:
    """The newest commits instance `name` runs; None when it is no instance of a branch."""
    found = repository_app.of_instance(name)
    if found is None:
        return None
    sha = repository_app.commit_of(name)
    path = _copy(found[0], sha)
    return read_commits(path, RECENT, sha) if path else []


def described(name: str) -> tuple[str, str] | None:
    """("sha|subject|age|author", the repository) of an instance of a branch, as the monitor keeps it."""
    found = repository_app.of_instance(name)
    if found is None:
        return None
    one = commit(found[0], repository_app.commit_of(name))
    text = "|".join((one["sha"], one["subject"].replace("|", "/"), _age(one["when"]), one["author"])) if one else ""
    return text, repository_app.address(str(found[0]["repository"]))


def _age(when: str) -> str:
    """How long ago, as git's %cr says it."""
    try:
        seconds = time.time() - datetime.fromisoformat(when).astimezone(UTC).timestamp()
    except ValueError:
        return ""
    for size, unit in ((31536000, "year"), (2592000, "month"), (604800, "week"), (86400, "day"), (3600, "hour")):
        if seconds >= size:
            count = int(seconds // size)
            return f"{count} {unit}{'' if count == 1 else 's'} ago"
    minutes = max(int(seconds // 60), 1)
    return f"{minutes} minute{'' if minutes == 1 else 's'} ago"
