"""The routes that decide who may open an instance's data (project access, roles, the GitHub read role, the access
model, teams): with the protection on they need a second factor and the caller's "Confirm it's you" window (and
refuse an API token), and a change that gives someone a data-opening permission leaves a fixed-field audit line. With the
protection off nothing changes. Private proposal for review: not an enabled policy."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import pytest
from flask.testing import FlaskClient
from tests.credential_helpers import enrol_totp, grant_fresh

from sudoo import accounts, projects, teams
from sudoo.config import live, settings
from sudoo.core import audit
from sudoo.projects import access, project_roles
from sudoo.storage import storage
from sudoo.web import grant_gate

Client = tuple[FlaskClient, dict[str, str]]
PASSWORD = "plum-river-lantern-42"
ADMIN = "admin1"
DEV = "gg-dev"
WIDE = {"type": "user", "id": "gg-dev", "level": "admin"}
MATRIX = {"developer": {"production": ["instances.view", "instances.credentials"]}}


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    yield
    live.change(dict.fromkeys(live.overrides()))
    accounts.THROTTLE.clear()
    accounts.update(ADMIN, second_factors={}, recovery_codes=None)
    if accounts.get(DEV):
        accounts.delete(DEV)
    access.forget_restrictions()


@pytest.fixture
def project() -> Iterator[str]:
    found = projects.create(
        repository="Acme/GrantGate", odoo_version="18.0", edition="community", origin="linked", user="t"
    )
    projects.change(found["id"], lambda p: {**p, "access": {"model": "project_roles"}})
    accounts.create(DEV, "developer", "orchid-pebble-summit-73", email="gg-dev@example.com")
    access.forget_restrictions()
    yield str(found["id"])
    projects.remove(found["id"])


def _matrix(client: FlaskClient, headers: dict[str, str], pid: str, body: dict[str, Any] | None = None) -> Any:
    return client.put(f"/api/v1/projects/{pid}/access/matrix", json={"matrix": MATRIX, **(body or {})}, headers=headers)


def _widened() -> int:
    return sum(1 for e in audit.latest(200) if e["event"] == "data access widened")


def _lines() -> str:
    return json.dumps(audit.latest(60), default=str)


def test_off_changes_nothing_but_still_audits_a_widening(admin: Client, project: str) -> None:
    client, headers = admin
    live.change({"protect_instance_credentials": False})  # the default is on; this test is about the off state
    seen = _widened()
    assert _matrix(client, headers, project).status_code == 200  # no password needed while the protection is off
    assert _widened() == seen + 1 and "instances.credentials" in _lines()


def test_on_needs_a_factor_and_the_confirmation_window_and_a_refusal_changes_nothing(
    admin: Client, project: str
) -> None:
    client, headers = admin
    live.change({"protect_instance_credentials": True})
    before = projects.get(project)["access"]  # type: ignore[index]
    seen = _widened()
    assert _matrix(client, headers, project, {"confirm_password": PASSWORD}).status_code == 403  # no factor
    enrol_totp(ADMIN)
    not_confirmed = _matrix(client, headers, project, {"confirm_password": PASSWORD})  # a password is not enough
    assert not_confirmed.status_code == 403 and not_confirmed.get_json()["code"] == "confirm_required"
    assert projects.get(project)["access"] == before  # type: ignore[index]
    assert _widened() == seen  # a refusal leaves no widening line
    grant_fresh(client, ADMIN)
    done = _matrix(client, headers, project)  # inside the window: nothing more is asked
    assert done.status_code == 200, done.get_json()
    assert _widened() == seen + 1
    assert projects.get(project)["access"] != before  # type: ignore[index]


def test_the_other_routes_are_gated_the_same_way(admin: Client, project: str) -> None:
    client, headers = admin
    live.change({"protect_instance_credentials": True})
    cases = [
        ("put", f"/api/v1/projects/{project}/access", {"mode": "panel_roles", "grants": [WIDE]}),
        ("put", f"/api/v1/projects/{project}/access/matrix", {"matrix": MATRIX}),
    ]
    for method, url, body in cases:
        answer = getattr(client, method)(url, json=body, headers=headers)
        assert answer.status_code in (403, 404), (url, answer.status_code)
        if answer.status_code == 403:
            assert "password" in json.dumps(answer.get_json()).lower() or "second factor" in answer.get_json()["detail"]
    # a factor and the password but no confirmation: the gate answers 403 "confirm_required" on each route
    enrol_totp(ADMIN)
    for method, url, body in cases:
        answer = getattr(client, method)(url, json={**body, "confirm_password": PASSWORD}, headers=headers)
        assert answer.status_code in (403, 404), url
        if answer.status_code == 403:
            assert answer.get_json()["code"] == "confirm_required", url
    # inside the window the gate lets each route through
    grant_fresh(client, ADMIN)
    for method, url, body in cases:
        assert getattr(client, method)(url, json=body, headers=headers).status_code in (200, 402, 404), url


def test_an_api_token_is_refused_on_these_routes_when_on(app: Any, admin: Client, project: str) -> None:
    from tests.test_api import Caller, _token

    live.change({"protect_instance_credentials": False})  # a token with this scope is made while off
    token, secret, _ = _token(admin, "grant writer", "write")
    caller = Caller(app.test_client(), token, secret)
    live.change({"protect_instance_credentials": True})
    before = projects.get(project)["access"]  # type: ignore[index]
    answer = caller.call(
        "PUT", f"/api/v1/projects/{project}/access/matrix", {"matrix": MATRIX, "confirm_password": PASSWORD}
    )
    assert answer.status_code == 403
    assert projects.get(project)["access"] == before  # type: ignore[index]


def test_a_widening_is_found_by_scope_and_a_narrowing_or_no_change_is_not(admin: Client, project: str) -> None:
    client, headers = admin
    live.change({"protect_instance_credentials": False})  # the default is on; this test is about the off state
    before = grant_gate.snapshot([project])
    assert grant_gate.widened(before, before) == []
    assert _matrix(client, headers, project).status_code == 200
    after = grant_gate.snapshot([project])
    found = grant_gate.widened(before, after)
    assert found and all(p == project for p, _, _, _ in found)
    assert any(label == "stage:production" and "instances.credentials" in perms for _, label, _, perms in found)
    assert grant_gate.widened(after, before) == []  # going back is a narrowing
    lines = _lines()
    assert DEV not in lines and PASSWORD not in lines and "confirm_password" not in lines


def test_audit_lines_carry_no_body_or_secret(admin: Client, project: str) -> None:
    client, headers = admin
    live.change({"protect_instance_credentials": True})
    enrol_totp(ADMIN)
    grant_fresh(client, ADMIN)
    assert _matrix(client, headers, project, {"confirm_password": PASSWORD}).status_code == 200
    lines = _lines()
    assert PASSWORD not in lines and "confirm_password" not in lines and "orchid-pebble" not in lines


TEAM = "gg-team"


@pytest.fixture
def team(project: str) -> Iterator[str]:
    storage().put(teams.COLLECTION, TEAM, {"id": TEAM, "name": "Grant gate team", "members": [DEV]})
    projects.change(
        project,
        lambda p: {
            **p,
            "access": {"model": "project_roles", "grants": [{"type": "team", "id": TEAM, "level": "admin"}]},
        },
    )
    access.forget_restrictions()
    yield TEAM
    storage().delete(teams.COLLECTION, TEAM)


def test_a_real_team_change_and_delete_are_refused_then_allowed_inside_the_confirmation_window(
    admin: Client, team: str
) -> None:
    client, headers = admin
    live.change({"protect_instance_credentials": True})
    url = f"/api/v1/teams/{team}"
    # a change that adds a member widens: refused without a factor, then without the window, then allowed
    adding = {"members": [DEV, ADMIN]}
    assert client.patch(url, json=adding, headers=headers).status_code == 403  # no factor yet
    assert (teams.get(team) or {})["members"] == [DEV]
    # a removal or a delete that the dry run shows as narrowing needs no proof (supervisor N3); see test_grant_atomic
    enrol_totp(ADMIN)
    refused = client.patch(url, json={**adding, "confirm_password": PASSWORD}, headers=headers)
    assert refused.status_code == 403 and refused.get_json()["code"] == "confirm_required"
    assert (teams.get(team) or {})["members"] == [DEV]
    grant_fresh(client, ADMIN)
    ok = client.patch(url, json=adding, headers=headers)
    assert ok.status_code == 402, ok.get_json()  # past the gate: adding members needs the teams package
    assert (teams.get(team) or {})["members"] == [DEV]


def test_creating_a_team_asks_the_gate_before_the_package_check(admin: Client) -> None:
    client, headers = admin
    live.change({"protect_instance_credentials": True})
    body = {"name": "ops", "members": []}
    assert client.post("/api/v1/teams", json=body, headers=headers).status_code == 403  # the gate first
    enrol_totp(ADMIN)
    grant_fresh(client, ADMIN)
    with_password = client.post("/api/v1/teams", json={**body, "confirm_password": PASSWORD}, headers=headers)
    assert with_password.status_code == 402  # past the gate: this source has no teams package


def test_a_team_change_reads_only_the_projects_that_name_the_team(admin: Client, team: str, project: str) -> None:
    other = projects.create(
        repository="Acme/Other", odoo_version="18.0", edition="community", origin="linked", user="t"
    )
    try:
        assert grant_gate.naming_team(team) == [project]
        assert grant_gate.naming_team("no-such-team") == []
    finally:
        projects.remove(other["id"])


def test_a_failed_second_read_leaves_the_change_and_one_incomplete_line_and_a_failed_first_read_changes_nothing(
    admin: Client, project: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, headers = admin
    real = grant_gate.snapshot
    live.change({"protect_instance_credentials": False})  # the default is on; this test is about the off state
    calls = {"n": 0}

    def second_fails(ids: Any) -> Any:
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("secret-looking text that must not reach the audit")
        return real(ids)

    monkeypatch.setattr(grant_gate, "snapshot", second_fails)
    before = projects.get(project)["access"]  # type: ignore[index]
    done = _matrix(client, headers, project)
    assert done.status_code == 200 and projects.get(project)["access"] != before  # type: ignore[index]
    lines = _lines()
    assert "data access audit incomplete" in lines and "data access widened" not in lines.split("incomplete")[0][-200:]
    assert "secret-looking" not in lines
    # the first read fails: nothing is written
    monkeypatch.setattr(grant_gate, "snapshot", lambda ids: (_ for _ in ()).throw(RuntimeError("boom")))
    current = projects.get(project)["access"]  # type: ignore[index]
    try:
        answer = client.put(
            f"/api/v1/projects/{project}/access/github-read-role", json={"role": "tester"}, headers=headers
        )
        assert answer.status_code >= 500
    except RuntimeError:
        pass
    assert projects.get(project)["access"] == current  # type: ignore[index]


def test_a_read_that_hits_the_cap_logs_partial_even_when_nothing_was_found(
    admin: Client, project: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, headers = admin
    monkeypatch.setattr(grant_gate, "CAP", 1)
    live.change({"protect_instance_credentials": False})  # the default is on; this test is about the off state
    other = projects.create(
        repository="Acme/Capped", odoo_version="18.0", edition="community", origin="linked", user="t"
    )
    try:
        shot = grant_gate.snapshot([project, other["id"]])
        assert shot.complete is False  # the second project was not read
        assert grant_gate.snapshot([project]).complete is True  # the first project is always read whole
        written: list[str] = []
        monkeypatch.setattr(grant_gate, "log", lambda event, **kw: written.append(event))
        both = [project, other["id"]]
        assert grant_gate.record("test", grant_gate.snapshot(both), both) is False
        assert written == ["data access audit partial"]  # nothing found, the coverage still said partial
        monkeypatch.undo()
        monkeypatch.setattr(grant_gate, "CAP", 1)
        # a real route: complete reads log nothing partial
        monkeypatch.setattr(grant_gate, "CAP", 20000)
        seen = sum(1 for e in audit.latest(300) if e["event"] == "data access audit partial")
        assert _matrix(client, headers, project).status_code == 200
        assert sum(1 for e in audit.latest(300) if e["event"] == "data access audit partial") == seen
    finally:
        projects.remove(other["id"])


def test_a_default_install_has_the_protection_on_for_grants_and_tokens(admin: Client, project: str) -> None:
    """No setting is stored (a new install, or one upgraded from before the setting existed): the gate is on."""
    client, headers = admin
    assert "protect_instance_credentials" not in {k for k, v in live.overrides().items() if v is not None}
    assert settings.protect_instance_credentials is True
    before = projects.get(project)["access"]  # type: ignore[index]
    refused = _matrix(client, headers, project)
    assert refused.status_code == 403
    assert projects.get(project)["access"] == before  # type: ignore[index]  # a refused change applies nothing
    made = client.post("/api/v1/tokens", json={"name": "default on", "scope": "write"}, headers=headers)
    assert made.status_code == 403
    enrol_totp(ADMIN)
    grant_fresh(client, ADMIN)
    done = _matrix(client, headers, project, {"confirm_password": PASSWORD})
    assert done.status_code == 200, done.get_json()
    assert projects.get(project)["access"] != before  # type: ignore[index]
    token = client.post(
        "/api/v1/tokens", json={"name": "default on", "scope": "write", "confirm_password": PASSWORD}, headers=headers
    )
    assert token.status_code == 201, token.get_json()
    storage().put(teams.COLLECTION, "gg-default-team", {"id": "gg-default-team", "name": "Default", "members": [DEV]})
    try:
        access.forget_restrictions()
        removal = client.patch("/api/v1/teams/gg-default-team", json={"members": []}, headers=headers)
        assert removal.status_code == 200, removal.get_json()  # taking members out: no proof asked
    finally:
        storage().delete(teams.COLLECTION, "gg-default-team")
        access.forget_restrictions()


def _count(event: str) -> int:
    row = storage()._db().execute("SELECT count(*) FROM audit WHERE event = ?", (event,)).fetchone()  # type: ignore[attr-defined]
    return int(row[0])


def _access(project: str) -> Any:
    return projects.get(project)["access"]  # type: ignore[index]


def _put_access(
    client: FlaskClient, headers: dict[str, str], project: str, grants: list[dict[str, str]], **extra: Any
) -> Any:
    return client.put(
        f"/api/v1/projects/{project}/access", json={"mode": "panel_roles", "grants": grants, **extra}, headers=headers
    )


TEAM_ID = "gg-narrow-team"


@pytest.fixture
def narrow_project(project: str) -> Iterator[str]:
    """A restricted project-roles project: the admin, a developer by own grant, and a team at maintainer."""
    storage().put(teams.COLLECTION, TEAM_ID, {"id": TEAM_ID, "name": "Narrow", "members": [DEV]})
    projects.change(
        project,
        lambda p: {
            **p,
            "access": {
                "model": "project_roles",
                "mode": "restricted",
                "grants": [
                    {"type": "user", "id": ADMIN, "level": "admin"},
                    {"type": "user", "id": DEV, "level": "developer"},
                    {"type": "team", "id": TEAM_ID, "level": "maintainer"},
                ],
            },
        },
    )
    access.forget_restrictions()
    yield project
    storage().delete(teams.COLLECTION, TEAM_ID)
    access.forget_restrictions()


def _grants(**levels: str) -> list[dict[str, str]]:
    own = {"adm": (ADMIN, "user"), "dev": (DEV, "user"), "team": (TEAM_ID, "team")}
    return [{"type": own[k][1], "id": own[k][0], "level": v} for k, v in levels.items()]


def test_a_project_change_proven_not_to_widen_needs_no_proof_and_anything_else_does(
    admin: Client, narrow_project: str
) -> None:
    client, headers = admin
    project = narrow_project
    seen = _count("data access change committed")
    # a team entry removed in a restricted project: no proof asked, and the change is applied
    removed = _put_access(client, headers, project, _grants(adm="admin", dev="developer"), mode="restricted")
    assert removed.status_code == 200, removed.get_json()
    assert _access(project)["grants"] == _grants(adm="admin", dev="developer")
    assert _count("data access change committed") == seen + 1
    # a lowered level passes the proof gate without a proof (the teams package, which a level change needs, is not
    # here: the answer is its 402, not the password request)
    lowered_own = _put_access(client, headers, project, _grants(adm="admin", dev="view"), mode="restricted")
    assert lowered_own.status_code == 402, lowered_own.get_json()
    # the same document again is a no-op, and so is the same GitHub read role
    assert (
        _put_access(client, headers, project, _grants(adm="admin", dev="developer"), mode="restricted").status_code
        == 200
    )
    same = client.put(f"/api/v1/projects/{project}/access/github-read-role", json={"role": "tester"}, headers=headers)
    assert same.status_code == 200  # the stored default is "tester": the same value, not a change
    changed = client.put(
        f"/api/v1/projects/{project}/access/github-read-role", json={"role": "viewer"}, headers=headers
    )
    assert changed.status_code == 403  # a different read role is not proven to narrow
    # a matrix in which nothing opens more than before
    lowered = client.put(
        f"/api/v1/projects/{project}/access/matrix",
        json={"matrix": {"developer": {"production": ["instances.view"]}}},
        headers=headers,
    )
    assert lowered.status_code == 200, lowered.get_json()


def test_what_is_not_proven_to_narrow_is_gated_and_applies_nothing(admin: Client, narrow_project: str) -> None:
    client, headers = admin
    project = narrow_project
    before = _access(project)

    def refused(grants: list[dict[str, str]], **extra: Any) -> bool:
        done = _put_access(client, headers, project, grants, **{"mode": "restricted", **extra})
        return done.status_code == 403 and _access(project) == before

    assert refused(_grants(adm="admin", dev="admin", team="maintainer"))  # a level raised
    assert refused(
        _grants(adm="admin", dev="developer", team="maintainer")
        + [{"type": "github_team", "id": "o/s", "level": "view"}]
    )
    assert refused(
        _grants(adm="admin", team="maintainer")
    )  # an own grant removed: the person may fall to a higher level
    assert refused(
        _grants(adm="admin", dev="view", team="tester"),
        branches={"main": {"restricted": True, "grants": _grants(adm="admin")}},
    )
    assert (
        _put_access(client, headers, project, _grants(adm="admin", dev="developer", team="maintainer")).status_code
        == 403
    )  # mode to panel_roles
    assert _access(project) == before
    assert _matrix(client, headers, project).status_code == 403  # a matrix that opens credentials
    assert _access(project) == before
    switch = client.post(f"/api/v1/projects/{project}/access/model", json={"model": "project_roles"}, headers=headers)
    assert switch.status_code in (403, 409)  # already project roles: 409 after validation, never ungated narrowing


def test_the_proof_covers_a_matrix_that_is_not_ordered_by_level(admin: Client, narrow_project: str) -> None:
    client, headers = admin
    project = narrow_project
    # a matrix in which the developer opens more than the maintainer: lowering someone from maintainer to developer widens
    projects.change(
        project,
        lambda p: {
            **p,
            "access": {
                **p["access"],
                "matrix": {"developer": {"production": ["instances.view", "instances.credentials"]}},
            },
        },
    )
    access.forget_restrictions()
    before = _access(project)
    done = _put_access(
        client, headers, project, _grants(adm="admin", dev="developer", team="developer"), mode="restricted"
    )
    assert done.status_code == 403 and _access(project) == before


def test_a_lifted_branch_rule_counts_as_widening(admin: Client, project: str) -> None:
    client, headers = admin
    rule = {"restricted": True, "grants": [{"type": "user", "id": ADMIN, "level": "admin"}]}
    projects.change(
        project,
        lambda p: {**p, "access": {**p["access"], "grants": [WIDE], "branches": {"main": rule}}},
    )
    access.forget_restrictions()
    before = _access(project)
    # the branch rule is dropped: people who could not see "main" can now: gated even though a grant is not added
    assert _put_access(client, headers, project, [WIDE]).status_code == 403
    assert _access(project) == before


def test_a_dry_run_that_cannot_be_made_is_gated_not_trusted(
    admin: Client, narrow_project: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, headers = admin
    project = narrow_project

    def broken(*args: Any, **kw: Any) -> Any:
        raise RuntimeError("cannot read")

    monkeypatch.setattr(grant_gate, "snapshot", broken)
    assert grant_gate.project_change_widens(project, projects.get(project)) is True  # type: ignore[arg-type]
    monkeypatch.undo()
    cut = grant_gate.Snapshot()
    cut.complete = False
    monkeypatch.setattr(grant_gate, "snapshot", lambda *a, **k: cut)
    assert grant_gate.project_change_widens(project, projects.get(project)) is True  # type: ignore[arg-type]
    monkeypatch.undo()
    before = _access(project)
    monkeypatch.setattr(grant_gate, "project_change_widens", lambda *a, **k: True)
    assert (
        _put_access(client, headers, project, _grants(adm="admin", dev="developer"), mode="restricted").status_code
        == 403
    )  # a removal that is not shown to narrow
    assert _access(project) == before


def test_a_narrowing_decision_is_bound_to_the_documents_it_read_on_the_project_routes(
    admin: Client, narrow_project: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, headers = admin
    project = narrow_project
    real = grant_gate.project_change_widens

    def narrowing_then_a_change(project_id: str, after: Any) -> bool:
        answer = real(project_id, after)
        projects.change(project_id, lambda p: {**p, "name": "changed in between"})  # a concurrent change
        return answer

    monkeypatch.setattr(grant_gate, "project_change_widens", narrowing_then_a_change)
    before = _access(project)
    done = _put_access(client, headers, project, _grants(adm="admin", dev="developer"), mode="restricted")
    assert done.status_code == 409 and "Nothing was changed" in done.get_json()["detail"]
    assert _access(project) == before


def test_a_team_dry_run_that_raises_is_gated_not_a_500(monkeypatch: pytest.MonkeyPatch, project: str) -> None:
    storage().put(teams.COLLECTION, "gg-raise-team", {"id": "gg-raise-team", "name": "R", "members": [DEV]})
    try:

        def broken(*args: Any, **kw: Any) -> Any:
            raise RuntimeError("cannot read")

        monkeypatch.setattr(grant_gate, "snapshot", broken)
        assert grant_gate.removal_would_widen("gg-raise-team", []) is True
    finally:
        storage().delete(teams.COLLECTION, "gg-raise-team")


def test_the_document_that_was_proven_is_the_document_that_is_stored(admin: Client, narrow_project: str) -> None:
    """The dry run reads `asked`; the write stores `after`. For a proven change the stored access is exactly the proven
    document: the earlier access with only the asked keys replaced, and every other key untouched."""
    client, headers = admin
    project = narrow_project
    before = _access(project)
    done = _put_access(client, headers, project, _grants(adm="admin", dev="developer"), mode="restricted")
    assert done.status_code == 200, done.get_json()
    assert _access(project) == {
        **before,
        "mode": "restricted",
        "branches": {},
        "grants": _grants(adm="admin", dev="developer"),
    }
    proven = _access(project)
    matrix = {"developer": {"production": ["instances.view"]}}
    done = client.put(f"/api/v1/projects/{project}/access/matrix", json={"matrix": matrix}, headers=headers)
    assert done.status_code == 200, done.get_json()
    stored = _access(project)
    assert {k: v for k, v in stored.items() if k != "matrix"} == {k: v for k, v in proven.items() if k != "matrix"}
    assert stored["matrix"] == project_roles.checked(matrix)


def test_a_sign_in_between_the_dry_run_and_the_write_does_not_make_the_write_fail(admin: Client) -> None:
    """An account's last sign-in time is written by use, not by a decision: it is left out of the stamp, as a token's
    last use is. A change of the account's role is not."""
    stamp = storage().stamp(grant_gate.DECISION_COLLECTIONS)
    accounts._change(ADMIN, last_login=12345.0)
    assert storage().stamp(grant_gate.DECISION_COLLECTIONS) == stamp
    role = (accounts.get(ADMIN) or {}).get("role")
    accounts._change(ADMIN, role="viewer")
    assert storage().stamp(grant_gate.DECISION_COLLECTIONS) != stamp
    accounts._change(ADMIN, role=role)


def test_a_removed_member_the_dry_run_cannot_see_is_not_proven(narrow_project: str) -> None:
    team = storage().get(teams.COLLECTION, TEAM_ID)
    storage().put(teams.COLLECTION, TEAM_ID, {**team, "members": [DEV, "gg-ghost-without-account"]})
    assert grant_gate.removal_would_widen(TEAM_ID, [DEV]) is True
    assert grant_gate.removal_would_widen(TEAM_ID, [DEV, "gg-ghost-without-account"]) is False


def test_the_dry_run_of_a_team_deletion_is_what_the_cleanup_leaves(narrow_project: str) -> None:
    """The team's entries are inert once it does not exist (nobody is a member), so the dry run, which leaves them in
    place, reads the same as the stored documents after the cleanup (access.forget_team)."""
    project = narrow_project
    with teams.overriding(TEAM_ID, None):
        dry = dict(grant_gate.snapshot([project], with_support=False))
    teams.remove(TEAM_ID)
    access.forget_team(TEAM_ID)
    access.forget_restrictions()
    assert dict(grant_gate.snapshot([project], with_support=False)) == dry
    assert all(e.get("id") != TEAM_ID for e in access.access_of(projects.get(project))["grants"])


def test_provably_narrows_is_false_for_shapes_it_does_not_know() -> None:
    def doc(**access_keys: Any) -> dict[str, Any]:
        return {"id": "x", "access": {"model": "project_roles", "mode": "restricted", **access_keys}}

    grants = [{"type": "user", "id": "a", "level": "admin"}, {"type": "team", "id": "t", "level": "developer"}]
    base = doc(grants=grants)
    assert grant_gate.provably_narrows(base, doc(grants=grants[:1])) is True  # team entry dropped
    assert grant_gate.provably_narrows(base, doc(grants=grants[1:])) is False  # own grant dropped
    assert (
        grant_gate.provably_narrows(base, doc(grants=[*grants, {"type": "team", "id": "u", "level": "view"}])) is False
    )
    assert grant_gate.provably_narrows(doc(mode="weird", grants=grants), doc(grants=grants[:1])) is False
    assert (
        grant_gate.provably_narrows(base, doc(grants=[grants[0], {"type": "team", "id": "t", "level": "bogus"}]))
        is False
    )
    assert grant_gate.provably_narrows(base, doc(grants=[*grants, *grants])) is False  # duplicate entries
    assert grant_gate.provably_narrows(base, doc(grants="nope")) is False
    assert grant_gate.provably_narrows(base, doc(grants=grants[:1], locks={"main": {"allow": []}})) is False
    legacy = {"id": "x", "access": {"mode": "restricted", "grants": grants}}
    assert (
        grant_gate.provably_narrows(legacy, {"id": "x", "access": {"mode": "restricted", "grants": grants[:1]}})
        is False
    )
    assert (
        grant_gate.provably_narrows(base, doc(grants=grants, matrix={"bogus": {"production": ["x"]}})) is True
    )  # inert key
