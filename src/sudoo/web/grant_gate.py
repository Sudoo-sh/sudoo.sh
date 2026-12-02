"""Changes that decide who may open an instance's data (project access, project roles, the GitHub read role, the
access model and teams): with PROTECT_INSTANCE_CREDENTIALS on, the caller's own current password
(`confirm_password`) and a fresh check of an enrolled second factor of this session (web/credential_gate.py), before
anything is applied; and an audit line, in fixed fields, when a change gives someone a permission that opens data
(projects/access.py OPENS_DATA) they did not have in that scope. Private proposal for review: not an enabled policy.

The gate does not depend on the widening check, so a miss there is a missing audit line, never a missing gate. The
audit line names the project, a count of principals (people, API tokens, Sudoo.sh support), the scopes (branch names
and stage names) and the permission names: never a body, a password, a code or an account name. Both snapshots use the
panel's own resolver (projects/access.py permissions), so what counts as widening is what the panel would allow."""

from __future__ import annotations

import contextlib
from collections.abc import Iterable, Iterator, Mapping
from typing import Any

from flask import abort, g

from sudoo import projects
from sudoo.config import settings
from sudoo.core import audit
from sudoo.instances import stages
from sudoo.projects import access, project_roles
from sudoo.storage import storage
from sudoo.storage.sqlite import StaleRead

from . import credential_gate
from . import validation as check
from .security import client_ip, log

CONFIRM = "confirm_password"  # "password" already names other things in some bodies

CAP = 20000  # soft row budget: checked between projects (a project is read whole, so a read can pass it by one
# project); once it is reached the remaining projects are not read and the audit says the coverage is partial


class Snapshot(dict[tuple[str, str, str | None], frozenset[str]]):
    """Which data-opening permissions each known principal has in each scope. `complete` is False when the cap cut
    the read short: the audit then says so instead of claiming a full inventory."""

    complete: bool = True
    support: bool = True  # False: Sudoo.sh support was left out (the panel's own check, see taking)
    panel: Snapshot | None = None  # the same read without support, kept when support is loaded (for the fallback)


def guard(what: str, project_id: str | None = None) -> None:
    """Refuse (before any change) unless the caller passes the password + fresh second factor check. Off: nothing."""
    if not settings.protect_instance_credentials:
        return
    credential_gate.confirmed(what, None, check.body(), factor_required=True, key=CONFIRM, password_sign_in=False)


@contextlib.contextmanager
def committing(
    collection: str,
    key: str | None,
    subject: str,
    what: str,
    expect: tuple[tuple[str, ...], str] | None = None,
) -> Iterator[None]:
    """Around the write of a gated change: one fixed line, "data access change committed" (subject and what only: a
    project id or a team, and the kind of change, never a body or a name), stored by the storage in the SAME transaction
    as the first write of `collection` (of `key`, when given). The line exists exactly when that write committed; if the
    line cannot be stored the write is undone and the request fails before anything is kept. Later writes of the same
    request (the clean-up of a deleted team's grants) are not covered by this line. A storage plugin without
    commit_line gets the line right after the change instead: not atomic, said here and nowhere else.
    `expect` (from decision_stamp) binds the change to the exact documents a dry run read: the storage re-reads them in
    the write transaction and writes nothing (StaleRead, answered 409) when any differs."""
    entry = audit.entry_for(
        g.user["name"], client_ip(), "data access change committed", detail=f"{subject}: {what}"
    )  # built before the write: it reads the project's scope
    maker = getattr(storage(), "commit_line", None)
    if maker is None:
        yield
        audit.record(g.user["name"], client_ip(), "data access change committed", detail=f"{subject}: {what}")
        return
    try:
        with maker(collection, key, entry, expect) as state:
            yield
    except StaleRead:
        abort(409, "Access changed while this was being checked. Nothing was changed: try again.")
    if state["written"]:
        audit.notify(entry)


def token_has_credentials(scope: str, owner: str) -> bool:
    """Whether an API token of `scope`, made by `owner`, would resolve instances.credentials somewhere as the panel
    resolves it today: the write scope (it acts as an administrator), or its owner's own grants and teams giving the
    permission in some project (the token takes them: projects/access.py everyone). Other data-opening permissions
    do not count (they are audited, not gated). A grant the owner is given later is not covered here: the grant-route
    audit sees it (the token is a principal named api:<name>). When the row budget is reached the answer is True
    (the gate applies)."""
    from sudoo.web.security import SCOPE_ROLES

    principal: dict[str, Any] = {
        "name": "api:(new)",
        "role": SCOPE_ROLES.get(scope, "viewer"),
        "token_id": "new",
        "owner": owner,
    }
    if scope == "write" or "instances.credentials" in access.role_permissions(principal):
        return True
    checked = 0
    for project in projects.all_projects():
        for branch, stage in _scopes(project):
            checked += 1
            if "instances.credentials" in access.permissions(principal, project, branch, stage):
                return True
        if checked >= CAP:
            return True
    return False


DECISION_COLLECTIONS = (
    "teams",
    "projects",
    "users",
    "api_tokens",
    "role_requests",
    "github_access",
    "github_teams",
)
"""What a removal's dry run can read from storage through the panel's own resolver (projects/access.py): the teams and
project documents, the accounts (their role is a resolver input), API tokens (a token is a principal), temporary role
requests, and the GitHub access records and teams. The ungated removal is bound to ALL of them: a change to any
document of these collections between the dry run and the write makes the write fail (409). Any edit to an account
(also one that changes no permission) therefore gives a harmless retry. Not bound: the code's own role table and the
settings, which cannot change while the process runs, and the clock (a temporary request that ends by itself in that
window can only narrow)."""


def decision_stamp() -> tuple[tuple[str, ...], str] | None:
    """A digest of the documents the dry run is about to read, taken BEFORE it, or None when the storage cannot bind
    a write to it (then a removal is not shown to narrow, and is gated). With a support package loaded the stamp covers
    the panel's own documents only: a change to support's grants between the dry run and the write is not in it."""

    maker = getattr(storage(), "stamp", None)
    return (DECISION_COLLECTIONS, str(maker(DECISION_COLLECTIONS))) if maker else None


def prewarm_team(team_id: str) -> None:
    """Read the projects that name the team once BEFORE the stamp is taken: a read may refresh stale GitHub records,
    which are in the stamp, and a refresh after it would make the write refuse itself (409). A failure here is not
    fatal: the dry run then fails the same way and gates."""
    with contextlib.suppress(Exception):
        snapshot(naming_team(team_id))


def removal_would_widen(team_id: str, members_after: Iterable[str] | None) -> bool:
    """The dry run below, where any failure of it counts as a widening: a check that cannot be made is gated, never a
    500 and never trusted."""
    try:
        return _removal_would_widen(team_id, members_after)
    except Exception:  # noqa: BLE001 - not shown to narrow, so the gate applies
        return True


def _removal_would_widen(team_id: str, members_after: Iterable[str] | None) -> bool:
    """Dry run for a removal (people out of a team, or the team deleted: `members_after` None): True when, with the
    panel's own resolver and the team as it would be, anybody would hold a data-opening permission in some scope of
    a project that names the team that they do not hold now (a restriction, a branch rule or a lock can make a removal
    widen). Also True when the row budget stopped the read: when it cannot be shown to narrow, it is treated as a
    widening. It is a read at one moment; a concurrent change after it is not in it (the audit after the change still
    compares the real before and after). Nothing is stored."""
    from sudoo import accounts, teams

    ids = naming_team(team_id)
    current = teams.get(team_id)
    if current is None:
        return True
    left = set(members_after or ())
    # the dry run knows accounts, tokens and support: a removed member who is none of them is not in it, so not proven
    if any(accounts.get(str(name)) is None for name in set(current.get("members") or ()) - left):
        return True

    def both(with_support: bool) -> tuple[Snapshot, Snapshot]:
        before = snapshot(ids, with_support=with_support)
        with teams.overriding(team_id, members_after):
            return before, snapshot(ids, with_support=with_support)

    try:
        before, after = both(True)
    except Exception:  # noqa: BLE001 - only when a support package is loaded: its failure falls back to the panel
        if not _support_loaded():
            raise
        _fallback_line("removal dry run")
        before, after = both(False)
    return bool(widened(before, after)) or not (before.complete and after.complete)


def project_change_widens(project_id: str, after_project: Mapping[str, Any]) -> bool:
    """Dry run for a change of one project's access document (access, roles, GitHub read role, access model): True when,
    with the panel's own resolver, anybody would hold a data-opening permission in some scope that they do not hold now.
    Scopes are compared over the branches named before AND after, so a rule that is lifted counts. True also when the
    read was cut short, raised, or cannot be evaluated: anything that is not shown to narrow is gated. Nothing is
    stored."""
    current = projects.get(project_id)
    if current is None:
        return True
    named = set(access.access_of(current).get("branches") or {}) | set(
        access.access_of(after_project).get("branches") or {}
    )

    def both(with_support: bool) -> tuple[Snapshot, Snapshot]:
        before = snapshot([project_id], with_support=with_support, extra_branches=named)
        after = snapshot(
            [project_id], with_support=with_support, override={project_id: after_project}, extra_branches=named
        )
        return before, after

    try:
        try:
            before, after = both(True)
        except Exception:  # noqa: BLE001 - a support package that raises: the panel's own check decides
            if not _support_loaded():
                raise
            _fallback_line("project change dry run")
            before, after = both(False)
    except Exception:  # noqa: BLE001 - the check cannot be made: not shown to narrow, so the gate applies
        return True
    return bool(widened(before, after)) or not (before.complete and after.complete)


def _opens(project: Mapping[str, Any], level: str, stage: str | None) -> frozenset[str]:
    return project_roles.rights(project, level, stage) & access.OPENS_DATA


def _monotone(project: Mapping[str, Any]) -> bool:
    """True when a higher level never opens less than a lower one, in any stage (so a lowered level cannot widen)."""
    for stage in (*project_roles.STAGES, None):
        seen: frozenset[str] = frozenset()
        for level in project_roles.LEVELS:
            now = _opens(project, level, stage)
            if not seen <= now:
                return False
            seen = now
    return True


def provably_narrows(before: Mapping[str, Any], after: Mapping[str, Any]) -> bool:
    """A structural proof, over the documents and not over the principals one can see (a dry run knows only existing
    accounts, tokens and support; invitees, external GitHub users and "everyone" are not in it). True only for a
    no-op, a matrix that opens no more in any level and stage, or a grants list that only lowers entries or drops
    team and GitHub team entries of a restricted project, under a matrix ordered by level. Anything else is False:
    unknown shapes, other keys, the model, the mode, branch rules and the GitHub read role are never proven here."""
    old, new = access.access_of(before), access.access_of(after)
    blank: dict[str, Any] = {
        "mode": "panel_roles",
        "grants": [],
        "branches": {},
        "matrix": {},
        "github_read_role": "tester",
    }
    old, new = {**blank, **old}, {**blank, **new}
    if old == new:
        return True
    if access.model(before) != "project_roles" or access.model(after) != "project_roles":
        return False
    changed = {k for k in set(old) | set(new) if old.get(k) != new.get(k)}
    if changed == {"matrix"}:
        return all(
            _opens(after, level, stage) <= _opens(before, level, stage)
            for level in project_roles.LEVELS
            for stage in (*project_roles.STAGES, None)
        )
    if changed != {"grants"} or not _monotone(before):
        return False
    try:
        was = {(str(g["type"]), str(g["id"])): str(g["level"]) for g in old["grants"]}
        now = {(str(g["type"]), str(g["id"])): str(g["level"]) for g in new["grants"]}
    except (KeyError, TypeError):
        return False
    if len(was) != len(old["grants"]) or len(now) != len(new["grants"]):
        return False
    rank = {level: i for i, level in enumerate(project_roles.LEVELS)}
    for key, level in now.items():
        if key not in was or level not in rank or was[key] not in rank or rank[level] > rank[was[key]]:
            return False
    dropped = set(was) - set(now)
    return all(kind in ("team", "github_team") for kind, _ in dropped) and (not dropped or old["mode"] == "restricted")


def guard_unless_narrowing(
    what: str, project_id: str, after_project: Mapping[str, Any]
) -> tuple[tuple[str, ...], str] | None:
    """The gate for a change of one project's access document. A change the dry run shows does not widen anyone's
    access is not gated (audit only); the write is then bound to the documents the dry run read (the returned stamp,
    for `committing`). Anything else needs the password and a fresh second factor, as guard(). Off: nothing, no stamp.
    """
    if not settings.protect_instance_credentials:
        return None
    stamp = decision_stamp()  # before the dry run, as for a team removal
    before = projects.get(project_id)
    if (
        stamp is not None
        and before is not None
        and provably_narrows(before, after_project)
        and not project_change_widens(project_id, after_project)
    ):
        return stamp
    guard(what, project_id)
    return None


def _scopes(project: Mapping[str, Any], extra: Iterable[str] = ()) -> list[tuple[str | None, str | None]]:
    """(branch, stage) pairs worth comparing: the project as a whole, each stage, and each branch with its own rule."""
    found: list[tuple[str | None, str | None]] = [(None, None)]
    found.extend((None, stage) for stage in stages.STAGES)
    named = set(access.access_of(project).get("branches") or {}) | set(extra)
    found.extend((str(branch), None) for branch in sorted(named))
    return found


def _support_loaded() -> bool:
    from sudoo.premium import stubs

    return stubs.support() is not None


def _fallback_line(what: str) -> None:
    """One fixed line: the support package could not be asked, so the panel's own check decided (no exception text)."""
    log("data access check", detail=f"{what}: Sudoo.sh support could not be evaluated; the panel's own check was used")


def taking(project_ids: Iterable[str], what: str) -> Snapshot:
    """The snapshot to take before a change. With a support package loaded it also keeps the panel-only read, so the
    audit after the change can compare like with like when support cannot be asked then. When support cannot be asked
    now, the panel's own read is the snapshot (and a fixed line says so). Without a support package: snapshot()."""
    ids = list(project_ids)
    if not _support_loaded():
        return snapshot(ids)
    try:
        taken = snapshot(ids)
    except Exception:  # noqa: BLE001 - a support package that raises must not become a 500 or a refusal to narrow
        _fallback_line(what)
        return snapshot(ids, with_support=False)
    try:
        taken.panel = snapshot(ids, with_support=False)
    except Exception:  # noqa: BLE001 - the panel-only copy is only for a later fallback
        taken.panel = None
    return taken


def snapshot(
    project_ids: Iterable[str],
    with_support: bool = True,
    override: Mapping[str, Mapping[str, Any]] | None = None,
    extra_branches: Iterable[str] = (),
) -> Snapshot:
    """Which data-opening permissions each principal has in each scope of these projects, as the panel resolves them.
    `with_support` False leaves Sudoo.sh support out (the panel's own check)."""
    out = Snapshot()
    out.support = with_support
    principals = access.everyone(with_support=with_support)
    for project_id in project_ids:
        if len(out) >= CAP:
            out.complete = False
            break
        project = (override or {}).get(project_id) or projects.get(project_id)
        if project is None:
            continue
        for branch, stage in _scopes(project, extra_branches):
            label = f"stage:{stage}" if stage else (f"branch:{branch}" if branch else None)
            for principal in principals:
                found = access.permissions(principal, project, branch, stage) & access.OPENS_DATA
                out[(str(principal["name"]), project_id, label)] = frozenset(found)
    return out


def widened(before: Snapshot, after: Snapshot) -> list[tuple[str, str, int, list[str]]]:
    """(project, scope, principals, permission names) for every scope where some principal has a data-opening
    permission after that it did not have before. A scope that did not exist before is compared with the same
    principal's whole-project answer."""
    names: dict[tuple[str, str], set[str]] = {}
    perms: dict[tuple[str, str], set[str]] = {}
    for (name, project_id, label), now in after.items():
        old = before.get((name, project_id, label))
        if old is None:
            old = before.get((name, project_id, None), frozenset())
        new = now - old
        if new:
            key = (project_id, label or "project")
            names.setdefault(key, set()).add(name)
            perms.setdefault(key, set()).update(new)
    return [(p, label, len(names[(p, label)]), sorted(perms[(p, label)])) for (p, label) in sorted(names)]


def naming_team(team_id: str) -> list[str]:
    """Ids of the projects whose grants, branch grants or locks name the team: a team change can only change access
    there (read from the stored access rules, not from who may see the project)."""
    found = []
    for project in projects.all_projects():
        current = access.access_of(project)
        lists = [current.get("grants") or ()]
        lists += [v.get("grants") or () for v in (current.get("branches") or {}).values()]
        lists += [v.get("allow") or () for v in (current.get("locks") or {}).values()]
        if any(e.get("type") == "team" and e.get("id") == team_id for entries in lists for e in entries):
            found.append(str(project["id"]))
    return found


def record(what: str, before: Snapshot, project_ids: Iterable[str]) -> bool:
    """Audit line when a change widened data access; True when it did. Runs after the change is applied and never
    fails the request: when the second read cannot be made, one fixed line says the check was incomplete (the change
    stays; the gate, which ran before it, does not depend on this). A change is never refused for the audit's sake
    after it was applied; a failed first read (before the change) stops the request before anything is written.
    Counts are of known principals only: accounts, API tokens and Sudoo.sh support. People who have not signed up yet,
    external GitHub users and a public (everyone) rule are not listed."""
    ids = list(project_ids)
    try:
        try:
            after = snapshot(ids, with_support=before.support)
        except Exception:  # noqa: BLE001 - support cannot be asked now: compare the panel's own reads, when kept
            if before.panel is None or not before.support:
                raise
            _fallback_line(what)
            before, after = before.panel, snapshot(ids, with_support=False)
        found = widened(before, after)
    except Exception:  # noqa: BLE001 - the change is applied: say the check is incomplete, do not raise
        log("data access audit incomplete", detail=f"{what}: could not read the access after the change"[:300])
        return False
    for project_id, label, count, perms in found:
        log(
            "data access widened",
            detail=f"{what}: {project_id}, {label}, {count} known principals, {', '.join(perms)}"[:300],
        )
    if not (before.complete and after.complete):  # whether or not anything was found: the read stopped early
        log(
            "data access audit partial",
            detail=f"{what}: the {CAP} row budget was reached between projects; later projects were not compared",
        )
    return bool(found)
