"""A repository that holds one Frappe app at its root, as a project's repository does: which app it is and which versions
it says it works with. Everything here comes from somebody's code. It is read and compared, never run, and a name goes on only
when it has the form of one."""

from __future__ import annotations

import ast
import re
import tomllib
from collections.abc import Collection, Sequence
from typing import Any

from sudoo.core.jobs import JobError
from sudoo.repos.change_kind import NotRead

from ..base import RepositoryApp
from ..update import Read
from .apps import RELEASE
from .images import required_apps
from .manifest import supported

NAME = re.compile(r"[a-z][a-z0-9_]{0,59}")
_BRANCH = re.compile(r"(?!-)(?!.*\.\.)[A-Za-z0-9._/+-]{1,200}")  # as apps.App takes it
NO_APP = "This repository is not a Frappe app"
ONE_APP = "A project's repository holds one app at its root: a folder with the app's name that has a hooks.py."


def refused(code: str, message: str, hint: str, **values: str) -> JobError:
    """`code`, `values`: the same for the web app, which says it in the reader's language (i18n/app-projects.ts)."""
    return JobError(message, hint=hint, info={"key": "refusal", "code": code, "values": values})


def app_of(paths: Sequence[str], read: Read, reserved: Collection[str] = ()) -> RepositoryApp:
    """The app of a repository with these files. `reserved`: names of apps every instance has or is offered. Raises
    JobError with what is wrong, as people read it."""
    files = set(paths)
    if not files:
        raise refused("repository_empty", "This repository is empty", "Push the app to it first.")
    roots = sorted({path.split("/")[0] for path in files if path.count("/") == 1 and path.endswith("/hooks.py")})
    folders = [folder for folder in roots if f"{folder}/__init__.py" in files]
    if not folders:
        deeper = any(path.count("/") > 1 and path.endswith("/hooks.py") for path in files)
        raise refused(
            "app_deeper" if deeper else "app_none",
            NO_APP,
            ONE_APP + (" Here it is in a folder further down." if deeper else ""),
        )
    if len(folders) > 1:
        raise refused("app_several", f"This repository holds {len(folders)} apps", ONE_APP, count=str(len(folders)))
    name = folders[0]
    if not NAME.fullmatch(name):
        raise refused(
            "app_name",
            "The name of the app cannot be used",
            "It has to begin with a small letter and may have small letters, digits and underscores, at most 60.",
        )
    if name in {"frappe", "erpnext", *reserved}:
        raise refused(
            "app_official",
            f"This repository is {name} itself",
            "Connect the repository of your own app. The project chooses the release of the others.",
            app=name,
        )
    if not files & {"pyproject.toml", "setup.py"}:
        raise refused(
            "app_no_package", NO_APP, "It has no pyproject.toml or setup.py at its root, so it cannot be installed."
        )
    try:
        hooks = read(f"{name}/hooks.py") or ""
    except NotRead:  # a link, or too large: what it says is not known
        hooks = ""
    said = _constant(hooks, "app_name")
    if said is not None and said != name:
        raise refused(
            "app_two_names",
            "The app has two names",
            f"Its code is in the folder {name}, but app_name in its hooks.py is another one.",
            app=name,
            file="hooks.py",
        )
    try:
        project = _toml(read("pyproject.toml")) if "pyproject.toml" in files else {}
    except NotRead:
        raise _no_toml() from None
    packaged = _table(project, "project").get("name")
    if isinstance(packaged, str) and re.sub(r"[-.]+", "_", packaged).lower() != name:
        raise refused(
            "app_two_names",
            "The app has two names",
            f"Its code is in the folder {name}, but the name in its pyproject.toml is another one.",
            app=name,
            file="pyproject.toml",
        )
    needed = _table(project, "tool", "bench", "frappe-dependencies")
    wanted = [other for other in (*required_apps(hooks), *needed) if isinstance(other, str)]
    requires = tuple(dict.fromkeys(one for one in wanted if NAME.fullmatch(one) and one not in ("frappe", name)))
    return RepositoryApp(name, _supports(needed.get("frappe")), requires)


def branch_problem(branch: str) -> str | None:
    if not _BRANCH.fullmatch(branch):
        return (
            "This branch cannot run as an instance: its name may only have letters, digits and . _ / + -. Rename the "
            "branch, or push the same code to another one."
        )
    if RELEASE.fullmatch(branch):
        return (
            f"The branch {branch} is named like a release, so it cannot run as an instance. Push the same code to a "
            "branch with another name."
        )
    return None


def _supports(condition: Any) -> tuple[str, ...]:
    if condition is None:
        return ()
    try:
        found = supported(str(condition)[:200])
    except ValueError:
        raise refused(
            "app_versions_unreadable",
            "The versions this app works with cannot be read",
            'In its pyproject.toml, [tool.bench.frappe-dependencies] names them: frappe = ">=16.0.0,<17.0.0".',
        ) from None
    if not found:
        raise refused(
            "app_versions_none",
            "This app works with no version of Frappe that this panel can run",
            "Its pyproject.toml says so, under [tool.bench.frappe-dependencies].",
        )
    return found


def _constant(source: str, name: str) -> str | None:
    """The text a module gives `name`, without running it; None when it gives none, or it cannot be read."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            value = node.value
            return value.value if isinstance(value, ast.Constant) and isinstance(value.value, str) else None
    return None


def _toml(text: str | None) -> dict[str, Any]:
    try:
        return tomllib.loads(text or "")
    except (tomllib.TOMLDecodeError, RecursionError):
        raise _no_toml() from None


def _no_toml() -> JobError:
    return refused("app_toml", "The pyproject.toml of this app cannot be read", "Correct it, push it, and try again.")


def _table(found: Any, *names: str) -> dict[str, Any]:
    for name in names:
        found = found.get(name) if isinstance(found, dict) else None
    return found if isinstance(found, dict) else {}
