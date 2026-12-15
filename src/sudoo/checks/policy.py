"""Which code checks a build runs, on three levels (layered.py resolves each check):

    server    CHECKS_ENABLED (off: no check anywhere), CHECKS_DEFAULT (the built-in checks on) in the stages of
              CHECKS_STAGES, the server's own custom checks (CHECKS_CUSTOM, on in those stages), and CHECKS_LOCKED:
              the checks a project cannot switch off ("on" is stricter than "off": a lower level may switch a
              locked check on, never off; a value saved before the lock does not apply)
    project   each check on or off for the whole project, and the project's own custom checks (on by default)
    stage     each check on or off for the project's development, staging or production branches

The repository's own checks ("repository") are off unless a level switches them on. Who changes a project's checks:
its admins (projects.access), and its maintainers too when CHECKS_FOR_MAINTAINERS is on.

In this version every check only reports (warning level): nothing here stops a build, a promotion or a deployment.

Stored in the project's document: project["checks"] = {"own": {check: "on" | "off"}, "stages": {stage: {check:
"on" | "off"}}, "custom": [{"name", "command" (as typed), "minutes"}], "changed_by", "changed_at"}.
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from typing import Any

from sudoo import layered, projects
from sudoo.checks import catalogue
from sudoo.config import settings
from sudoo.instances import stages
from sudoo.projects import access

KEY = "checks"
ON, OFF = "on", "off"
ORDER = (OFF, ON)
STAGES = (stages.DEVELOPMENT, stages.STAGING, stages.PRODUCTION)


class Refused(ValueError):
    """A change that is not allowed; the text says why, for people."""


def _ids(text: str) -> list[str]:
    return [part.strip() for part in text.split(",") if part.strip()]


def server_custom() -> list[dict[str, Any]]:
    try:
        return catalogue.parse_custom(settings.checks_custom, int(settings.check_timeout_minutes))
    except ValueError:
        return []


def project_custom(project: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    saved = ((project or {}).get(KEY) or {}).get("custom") or []
    try:
        return catalogue.parse_custom(list(saved), int(settings.check_timeout_minutes), prefix="project")
    except ValueError:
        return []


def checks(project: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """Every check a build of `project` may run: [{"id", "name", "kind" (builtin, custom), "command", "minutes"}]."""
    minutes = int(settings.check_timeout_minutes)
    found = [{"id": c, "name": c, "kind": "builtin", "command": [], "minutes": minutes} for c in catalogue.BUILTIN]
    for custom in [*server_custom(), *project_custom(project)]:
        found.append({**custom, "kind": "custom"})
    return found


def _server_value(check: Mapping[str, Any], stage: str) -> str:
    if not settings.checks_enabled or stage not in _ids(settings.checks_stages):
        return OFF
    if check["kind"] == "custom":
        return ON
    return ON if check["id"] in _ids(settings.checks_default) else OFF


def _own(project: Mapping[str, Any] | None) -> dict[str, Any]:
    return dict(((project or {}).get(KEY) or {}).get("own") or {})


def _stage_own(project: Mapping[str, Any] | None, stage: str) -> dict[str, Any]:
    return dict(((((project or {}).get(KEY) or {}).get("stages") or {}).get(stage)) or {})


def resolve(project: Mapping[str, Any] | None, check: Mapping[str, Any], stage: str) -> layered.Resolved:
    levels: list[tuple[str, str | None]] = [("server", _server_value(check, stage))]
    if project is not None:
        levels += [("project", _own(project).get(check["id"])), ("stage", _stage_own(project, stage).get(check["id"]))]
    return layered.resolve(levels, {"server": check["id"] in _ids(settings.checks_locked)}, ORDER)


def plan(project: Mapping[str, Any] | None, stage: str) -> list[dict[str, Any]]:
    """The checks a build of `project` in `stage` runs, in their order."""
    if not settings.checks_enabled:
        return []
    return [check for check in checks(project) if resolve(project, check, stage).value == ON]


def view(project: Mapping[str, Any]) -> dict[str, Any]:
    """The project's checks as its Checks card shows them: per check the server's value, the project's own, the
    lock, and per stage what applies and where it comes from."""
    own = _own(project)
    shown = []
    for check in checks(project):
        per_stage = {}
        for stage in STAGES:
            found = resolve(project, check, stage)
            per_stage[stage] = {"value": found.value, "source": found.source,
                                "own": _stage_own(project, stage).get(check["id"]), "locked_by": found.locked_by}  # fmt: skip
        shown.append(
            {
                "id": check["id"],
                "name": check["name"],
                "kind": check["kind"],
                "level": "project" if check["id"].startswith("project:") else "server",
                "minutes": check["minutes"],
                "server": ON if any(_server_value(check, s) == ON for s in STAGES) else OFF,
                "own": own.get(check["id"]),
                "locked": check["id"] in _ids(settings.checks_locked),
                "stages": per_stage,
            }
        )
    saved = project.get(KEY) or {}
    return {
        "enabled": bool(settings.checks_enabled),
        "checks": shown,
        "custom": [dict(c) for c in saved.get("custom") or []],
        "changed_by": saved.get("changed_by"),
        "changed_at": saved.get("changed_at"),
    }


def may_change(user: Mapping[str, Any], project: Mapping[str, Any]) -> bool:
    """A project's admins; its maintainers too when CHECKS_FOR_MAINTAINERS is on."""
    if access.allowed(user, "projects.access", project):
        return True
    return bool(settings.checks_for_maintainers) and access.allowed(user, "projects.manage", project)


def _switches(values: Any, known: set[str], what: str) -> dict[str, str | None]:
    if not isinstance(values, dict):
        raise Refused(f'{what}: an object of checks, each "on", "off" or null.')
    for check, value in values.items():
        if check not in known:
            raise Refused(f"{what}: unknown check {str(check)[:40]}.")
        if value not in (ON, OFF, None):
            raise Refused(f'{what}: {check} is "on", "off" or null.')
    return dict(values)


def _merged(saved: Mapping[str, Any], changes: Mapping[str, str | None]) -> dict[str, str]:
    found = {**saved, **changes}
    return {k: v for k, v in found.items() if v in (ON, OFF)}


def change(project_id: str, body: Mapping[str, Any], user: str) -> dict[str, Any]:
    """Change a project's checks: {"own"?: {check: on|off|null}, "stages"?: {stage: {check: on|off|null}},
    "custom"?: [{"name", "command", "minutes"?}]}; null inherits. Raises Refused (nothing changed) for an unknown
    key, check, stage or value, a bad custom check, or a locked check switched off."""
    if not isinstance(body, Mapping) or not body or set(body) - {"own", "stages", "custom"}:
        raise Refused("Send one or more of: own, stages, custom.")
    current = projects.get(project_id) or {}
    saved = dict(current.get(KEY) or {})
    if "custom" in body:
        custom = body["custom"]
        try:
            catalogue.parse_custom(custom if isinstance(custom, list) else "x", int(settings.check_timeout_minutes),
                                   prefix="project")  # fmt: skip
        except ValueError as error:
            raise Refused(str(error)) from None
        saved["custom"] = [
            {"name": str(c["name"]).strip(), "command": str(c["command"]).strip(),
             "minutes": int(c.get("minutes", settings.check_timeout_minutes))}  # fmt: skip
            for c in custom
        ]
    known = {c["id"] for c in checks({**current, KEY: saved})}
    if "own" in body:
        saved["own"] = _merged(saved.get("own") or {}, _switches(body["own"], known, "own"))
    if "stages" in body:
        if not isinstance(body["stages"], dict) or set(body["stages"]) - set(STAGES):
            raise Refused(f"stages: an object with {', '.join(STAGES)}.")
        per_stage = dict(saved.get("stages") or {})
        for stage, values in body["stages"].items():
            per_stage[stage] = _merged(per_stage.get(stage) or {}, _switches(values, known, f"stages.{stage}"))
        saved["stages"] = {s: v for s, v in per_stage.items() if v}
    locked = set(_ids(settings.checks_locked))
    turned_off = [c for c, v in (body.get("own") or {}).items() if v == OFF and c in locked]
    for values in (body.get("stages") or {}).values():
        turned_off += [c for c, v in values.items() if v == OFF and c in locked]
    if turned_off:
        raise Refused(f"The server's setting keeps {turned_off[0]} on (CHECKS_LOCKED): it cannot be switched off.")
    saved |= {"changed_by": user, "changed_at": int(time.time())}

    def update(project: dict[str, Any]) -> dict[str, Any]:
        project[KEY] = saved
        return project

    projects.change(project_id, update)
    return view(projects.get(project_id) or {})
