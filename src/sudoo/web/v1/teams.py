"""Teams: named groups of accounts that project and branch access is given to (teams.py, projects/access.py).

    GET    /api/v1/teams              every team with its members and the projects that name it
    POST   /api/v1/teams              {"name", "description"?, "members"?: [account names]} -> 201
    GET    /api/v1/teams/<id>         one team
    PATCH  /api/v1/teams/<id>         {"name"?, "description"?, "members"?}
    DELETE /api/v1/teams/<id>         -> 204; the team leaves every grant and lock

Reading needs teams.manage or projects.access (who grants access chooses among the teams); changing needs
teams.manage. Every change is audit-logged with the members added and removed. Making a team, renaming it and adding
members come with the premium "teams" package (402 without it, with the plans that have it); reading, taking members
out and deleting a team are always possible.
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterator, Mapping
from typing import Any, cast

from flask import Blueprint, Response, abort, g

from sudoo import account_pictures, accounts, premium, projects, teams
from sudoo.projects import access

from .. import grant_gate
from .. import validation as check
from ..security import PremiumRequired, can, log, refuse_unless, refuse_without_premium, require
from .responses import PREFIX, iso, no_content, ok

blueprint = Blueprint("teams", __name__)


def _names(entries: Any, team_id: str) -> bool:
    return any(isinstance(e, Mapping) and e.get("type") == "team" and e.get("id") == team_id for e in entries or ())


def refuse_unless_may_add_members(team_id: str, added: set[str]) -> None:
    """Adding someone to a team gives them what the team is given: every grant and lock that names it. So, except
    for super admins, it needs projects.access wherever the team has a grant, and to be allowed by every lock that
    lets the team through (as changing the grant or the lock would). 403 otherwise."""
    if not added or access.is_super_admin(g.user):
        return
    for project in projects.all_projects():
        current = access.access_of(project)
        if _names(current.get("grants"), team_id) and not access.allowed(g.user, "projects.access", project):
            abort(403, "This team has access to a project whose access you cannot change: you cannot add members.")
        for branch, rules in (current.get("branches") or {}).items():
            named = isinstance(rules, Mapping) and _names(rules.get("grants"), team_id)
            if named and not access.allowed(g.user, "projects.access", project, branch):
                abort(403, "This team has access to a branch whose access you cannot change: you cannot add members.")
        for branch, lock in (current.get("locks") or {}).items():
            named = isinstance(lock, Mapping) and _names(lock.get("allow"), team_id)
            if named and not access.may_unlock(g.user, project, branch):
                abort(403, "A branch lock lets this team through and does not allow you: you cannot add members.")


def _used_in(team_id: str) -> list[dict[str, str]]:
    """The projects whose grants or locks name the team and the caller may see: [{"id", "name"}]."""
    found = []
    for project in projects.all_projects():
        if not access.sees_project(g.user, project):
            continue
        current = access.access_of(project)
        lists = [current.get("grants") or ()]
        lists += [v.get("grants") or () for v in (current.get("branches") or {}).values()]
        lists += [v.get("allow") or () for v in (current.get("locks") or {}).values()]
        if any(e.get("type") == "team" and e.get("id") == team_id for entries in lists for e in entries):
            found.append({"id": str(project["id"]), "name": str(project["name"])})
    return found


def team_resource(team: Mapping[str, Any]) -> dict[str, Any]:
    known = accounts.all_users()
    return {
        "id": team["id"],
        "name": team["name"],
        "description": team.get("description") or "",
        "members": [
            {
                "name": name,
                "display_name": accounts.display_name(name, known[name]),
                "picture_url": account_pictures.address(name),
                "role": known[name]["role"],
            }
            for name in team.get("members") or []
            if name in known
        ],
        "projects": _used_in(str(team["id"])),
        "created_at": iso(team.get("created_at")),
        "created_by": team.get("created_by"),
        "changed_at": iso(team.get("changed_at")),
        "changed_by": team.get("changed_by"),
        "links": {"self": f"{PREFIX}/teams/{team['id']}"},
    }


def _may_read() -> None:
    if not (can("teams.manage") or can("projects.access")):
        refuse_unless("teams.manage", "read teams")


def _team(team_id: str) -> dict[str, Any]:
    found = teams.get(team_id)
    if found is None:
        abort(404, "This team does not exist.")
    return found


def _members(data: Mapping[str, Any]) -> list[str]:
    raw = data.get("members")
    if not isinstance(raw, list) or not all(isinstance(m, str) for m in raw):
        abort(400, 'members: a list of account names, for example ["ada", "omar"].')
    return [str(m) for m in raw]


@blueprint.get("/teams")
def list_teams() -> Response:
    _may_read()
    return ok([team_resource(t) for t in teams.all_teams()])


@blueprint.get("/teams/<team_id>")
def read_team(team_id: str) -> Response:
    _may_read()
    return ok(team_resource(_team(team_id)))


def _premium_view(name: str) -> Any:
    """The teams package's view `name` (create_team, change_team), or a 402 with the plans that have it."""
    refuse_without_premium("teams", name.replace("_", " "))
    found = premium.hook(premium.ACCESS, "teams")
    if found is None:
        raise PremiumRequired(premium.refusal("teams"))
    return getattr(found, name)


@blueprint.post("/teams")
@require("teams.manage")
def create_team() -> Response:
    grant_gate.guard("team creation")
    with _opened("team created"):
        return cast(Response, _premium_view("create_team")())


@blueprint.patch("/teams/<team_id>")
@require("teams.manage")
def change_team(team_id: str) -> Response:
    """Taking members out is always possible; any other change comes with the teams package. Members whose project
    roles change get the access e-mails (projects/notices.py)."""
    before = _team(team_id)
    data = check.body()
    expect = None
    if _only_removes_members(before, data):
        grant_gate.prewarm_team(team_id)  # a GitHub refresh after the stamp would make the write refuse itself
        stamp = grant_gate.decision_stamp()  # before the dry run: the write is bound to what the dry run read
        if stamp is not None and not grant_gate.removal_would_widen(team_id, _members(data)):
            expect = stamp
    if expect is None:
        grant_gate.guard("team change")  # anything but a removal that provably narrows (supervisor: N3 dry run)
    with _opened("team changed", team_id, expect), _watch():
        return _change_team(team_id)


@contextlib.contextmanager
def _opened(what: str, team_id: str | None = None, expect: tuple[tuple[str, ...], str] | None = None) -> Iterator[None]:
    """Audit line (fixed fields) when the change gives someone a permission that opens data in a project. Only the
    projects whose rules name the team are read (a new team is in no rule yet, so a creation reads none)."""
    ids = grant_gate.naming_team(team_id) if team_id else []
    before = grant_gate.taking(ids, what)  # a failure here stops the request before anything is written
    with grant_gate.committing(teams.COLLECTION, team_id, f"team {team_id or 'new'}", what, expect):
        yield
    grant_gate.record(what, before, ids)


def _watch() -> Any:
    from sudoo import accounts, projects
    from sudoo.projects import notices

    by = accounts.display_name(g.user["name"], accounts.get(g.user["name"]) or {})
    return notices.watch([p["id"] for p in projects.all_projects()], by=by)


def _only_removes_members(before: dict[str, Any], data: dict[str, Any]) -> bool:
    return set(data) - {grant_gate.CONFIRM} == {"members"} and set(_members(data)) <= set(before.get("members") or [])


def _change_team(team_id: str) -> Response:
    before = _team(team_id)
    data = check.body()
    if _only_removes_members(before, data):
        removed = sorted(set(before.get("members") or []) - set(_members(data)))
        try:
            team = teams.remove_members(team_id, removed, g.user["name"])
        except teams.TeamError as error:
            abort(error.status, str(error))
        log("team changed", detail=f"{team_id}: removed {', '.join(removed) or 'nobody'}"[:300])
        access.forget_restrictions()
        return ok(team_resource(team))
    if "members" in data:
        refuse_unless_may_add_members(team_id, set(_members(data)) - set(before.get("members") or []))
    return cast(Response, _premium_view("change_team")(team_id))


@blueprint.delete("/teams/<team_id>")
@require("teams.manage")
def delete_team(team_id: str) -> Response:
    _team(team_id)
    grant_gate.prewarm_team(team_id)
    stamp = grant_gate.decision_stamp()
    expect = stamp if stamp is not None and not grant_gate.removal_would_widen(team_id, None) else None
    if expect is None:  # deleting a team that provably narrows needs no proof
        grant_gate.guard("team deletion")
    with _opened("team deleted", team_id, expect), _watch():
        return _delete_team(team_id)


def _delete_team(team_id: str) -> Response:
    _team(team_id)
    try:
        team = teams.remove(team_id)
    except teams.TeamError as error:
        abort(error.status, str(error))
    changed = access.forget_team(team_id)
    access.forget_restrictions()
    log(
        "team deleted",
        detail=f"{team_id} ({team['name']})" + (f"; removed from {', '.join(changed)}" if changed else ""),
    )
    return no_content()
