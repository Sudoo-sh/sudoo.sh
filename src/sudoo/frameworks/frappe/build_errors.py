"""What was missing when the build of an instance's apps failed, read from what its installer wrote."""

from __future__ import annotations

import re
from collections.abc import Iterable

from sudoo.core.build_reasons import info, reason
from sudoo.core.jobs import JobError

from .apps import App

_NAME = r"[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?"
_RANGE = r"[<>=!~][0-9A-Za-z.,<>=!~*+]*[0-9A-Za-z*]"
_FOR = re.compile(rf"and you require ({_NAME}),")
_MISSING = re.compile(rf"\b({_NAME}) was not found in the package registry")
_NO_VERSION = re.compile(rf"there is no version of ({_NAME})({_RANGE})")
_ONLY = re.compile(rf"Because only ({_NAME}){_RANGE} is available and \S+ depends on \1({_RANGE})")
_PYTHON = re.compile(rf"current Python version \(([0-9.]+)\) does not satisfy Python({_RANGE})")
_INSTALLING = re.compile(r"Error occured during app install: .*/apps/([a-z][a-z0-9_]*)(?=\s|$)", re.MULTILINE)


def called(app: App) -> str:
    """An app with the branch or release it is at, as people chose it."""
    return f"{app.name} ({app.ref})"


def _plain(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()  # the installer writes my-shop for the app my_shop


def _package(name: str, versions: str) -> str:
    return f"{name} {versions.removeprefix('==')}".strip()


def explain(log: str, apps: Iterable[App]) -> JobError | None:
    """The reason for a failed build of `apps`, or None when it is not recognised."""
    chosen = {_plain(app.name): app for app in apps}
    asked = _FOR.findall(log) if "No solution found when resolving dependencies" in log else []
    app = chosen.get(_plain(asked[-1])) if asked else None
    if app is None:
        failed = _INSTALLING.findall(log)
        app = chosen.get(_plain(failed[-1])) if failed else None
        if app is None:
            return None
        found = reason("app_failed", app=called(app))
    elif match := _MISSING.search(log):
        wanted = re.search(rf"depends on {re.escape(match[1])}({_RANGE})", log)
        found = reason("package_missing", app=called(app), package=_package(match[1], wanted[1] if wanted else ""))
    elif match := _NO_VERSION.search(log) or _ONLY.search(log):
        found = reason("package_version", app=called(app), package=_package(match[1], match[2]))
    elif match := _PYTHON.search(log):
        found = reason("python_version", app=called(app), needed=match[2], found=match[1])
    elif own := re.findall(rf"\b{re.escape(asked[-1])}==\S+ depends on ({_NAME})({_RANGE})", log):
        found = reason("package_conflict", app=called(app), package=_package(*own[-1]))
    else:
        found = reason("app_failed", app=called(app))
    return JobError(f"the app {app.name} could not be installed", info=info(found))
