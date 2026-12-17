"""The Odoo version a new branch's modules are written for, read from their __manifest__.py files.

A module's version starts with the Odoo series it is made for ("20.0.1.0.0" is a module for Odoo 20.0). When a branch
appears and the project's option new_branch_version is "modules" (PROJECT_NEW_BRANCH_VERSION, the default), the
development instance created for it by itself (projects/automation.py) gets the version all its modules agree on, when
the panel offers that version. When the modules do not settle it (none, different versions, a version the panel does
not offer, or the branch's commit is not known yet), a version in the branch's name is used when the panel offers it
(PROJECT_VERSION_FROM_BRANCH_NAME: v20_car_rent is Odoo 20.0); otherwise the project's version, as before. The reason
is kept so the creation (and its build) can say why.

The manifests come from the panel's own copy of the repository (repos/mirror.py): read as Python literals, never run.
Submodules are other repositories and are not read.

    series_of(version)           "20.0" for "20.0.1.0.0"; None when the version does not name an Odoo series
    agreed(manifests)            (the one series every module names or None, {series: modules})
    named(branch)                "20.0" for "v20_car_rent" when the panel offers 20.0; None otherwise
    choose(project, branch, sha) {"version", "from" ("modules", "name" or "project"), "reason"}
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from sudoo import projects
from sudoo.config import settings
from sudoo.repos import mirror

# Odoo's own form: <series>.<x>.<y>.<z> (five parts). A short version (1.0.0) names no series.
_SERIES_RE = re.compile(r"^(\d{1,2}\.0)\.\d+\.\d+\.\d+$")
MODULES_SHOWN = 5
# a version in a branch's name: v20, v20.0 or 20.0, at the start of the name or after - _ / . and followed by one of
# them or the end (release-2024 and issue-1234 name no version)
_NAME_RE = re.compile(r"(?:^|[-_/.])v?(\d{2})(?:\.0)?(?=$|[-_/.])", re.I)
COMMIT_UNKNOWN = "The branch's commit was not known yet when its instance was planned"


def named(branch: str) -> str | None:
    """The Odoo version the branch's name gives ("v20_car_rent" -> "20.0"), when the panel offers it; else None."""
    from sudoo.instances import odoo

    offered = set(odoo.versions())
    for found in _NAME_RE.finditer(branch or ""):
        version = f"{int(found.group(1))}.0"
        if version in offered:
            return version
    return None


def series_of(version: str) -> str | None:
    """The Odoo series a module version is written for ("20.0.1.0.0" -> "20.0"), or None."""
    found = _SERIES_RE.match((version or "").strip())
    return found.group(1) if found else None


def agreed(manifests: Mapping[str, Mapping[str, Any]]) -> tuple[str | None, dict[str, list[str]]]:
    """(the series every module that names one agrees on, else None; {series: its modules, sorted})."""
    groups: dict[str, list[str]] = {}
    for module, info in manifests.items():
        series = series_of(str(info.get("version") or ""))
        if series:
            groups.setdefault(series, []).append(module)
    for modules in groups.values():
        modules.sort()
    return (next(iter(groups)) if len(groups) == 1 else None), groups


def _read(repository: str, sha: str) -> dict[str, dict[str, Any]]:
    """The modules of `repository` at commit `sha` (mirror.GitError when git cannot read it)."""
    path = mirror.refresh(f"https://github.com/{repository}")
    return mirror.manifests(path, sha)


def _listed(modules: list[str]) -> str:
    shown = ", ".join(modules[:MODULES_SHOWN])
    return shown + (f" and {len(modules) - MODULES_SHOWN} more" if len(modules) > MODULES_SHOWN else "")


def choose(project: Mapping[str, Any], branch: str, sha: str | None, unknown: str = "") -> dict[str, str]:
    """The Odoo version a new instance of `branch` (at commit `sha`) gets, where it came from and why. `unknown`: why
    there is no commit to read (said in the reason when `sha` is None)."""
    fallback = projects.branch_version(project, branch)

    def project_version(cause: str) -> dict[str, str]:
        """The version when the modules do not settle it: the branch name's, else the project's; `cause` says why."""
        from_name = named(branch) if settings.project_version_from_branch_name else None
        if from_name and from_name != fallback:
            if cause:
                why = f"{cause}, so Odoo {from_name}, the version in the branch's name, was used"
            else:
                why = f"Odoo {from_name}: the version in the branch's name ({branch})"
            return {"version": from_name, "from": "name", "reason": f"{why}; the project's version is {fallback}."}
        return {"version": fallback, "from": "project",
                "reason": f"{cause}, so the project's version {fallback} was used." if cause else ""}  # fmt: skip

    if str(projects.option(project, "new_branch_version")) != "modules":
        return {"version": fallback, "from": "project", "reason": ""}
    if ((project.get("branches") or {}).get(branch) or {}).get("odoo_version"):
        return {"version": fallback, "from": "project", "reason": ""}  # the branch has its own version: kept
    if projects.no_repository(project):
        return {"version": fallback, "from": "project", "reason": ""}
    if not sha:
        return project_version(unknown)
    try:
        found = _read(str(project["repository"]), sha)
    except mirror.GitError as problem:
        return project_version(f"The modules of the branch could not be read ({problem})")
    if not found:
        return project_version("")  # no module in the branch (yet): nothing to read a version from
    series, groups = agreed(found)
    if not groups:
        return project_version("No module of the branch names an Odoo version")
    if series is None:
        parts = "; ".join(f"{name}: {_listed(modules)}" for name, modules in sorted(groups.items()))
        return project_version(f"The modules of the branch are written for different Odoo versions ({parts})")
    if series == fallback:
        return {"version": series, "from": "modules", "reason": ""}
    from sudoo.instances import odoo

    if series not in odoo.versions():
        return project_version(f"The modules of the branch are written for Odoo {series}, which this panel does not "
                               "offer")  # fmt: skip
    return {
        "version": series,
        "from": "modules",
        "reason": f"Odoo {series}: the version the modules of the branch are written for ({_listed(groups[series])}); "
        f"the project's version is {fallback}.",
    }
