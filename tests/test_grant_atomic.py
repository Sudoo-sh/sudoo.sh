"""Candidate 9, second part: Connect as (gate, audit set, issuer re-check at redeem), the committed line stored in the
same transaction as the change, the role-request compare-and-set, the token gate and the removal dry run.
Private proposal for review: nothing here is an enabled policy."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from flask import Flask, g
from flask.testing import FlaskClient
from tests.credential_helpers import enrol_totp, grant_fresh, unconfirmed

from sudoo import accounts, projects, teams
from sudoo.config import live
from sudoo.core import audit
from sudoo.instances import connect_as
from sudoo.projects import access, elevation
from sudoo.storage import storage
from sudoo.web import grant_gate

Client = tuple[FlaskClient, dict[str, str]]
PASSWORD = "plum-river-lantern-42"
ADMIN = "admin1"
DEV = "ga-dev"


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    yield
    live.change(dict.fromkeys(live.overrides()))
    accounts.THROTTLE.clear()
    if accounts.get(ADMIN):
        accounts.update(ADMIN, second_factors={}, recovery_codes=None)
    if accounts.get(DEV):
        accounts.delete(DEV)
    access.forget_restrictions()


@pytest.fixture
def project() -> Iterator[str]:
    found = projects.create(
        repository="Acme/Atomic", odoo_version="18.0", edition="community", origin="linked", user="t"
    )
    projects.change(found["id"], lambda p: {**p, "access": {"model": "project_roles"}})
    accounts.create(DEV, "developer", "orchid-pebble-summit-73", email="ga-dev@example.com")
    access.forget_restrictions()
    yield str(found["id"])
    projects.remove(found["id"])


def _count(event: str) -> int:
    """How many lines of `event` are stored (the newest-entries window moves in a full run: do not count in it)."""
    row = storage()._db().execute("SELECT count(*) FROM audit WHERE event = ?", (event,)).fetchone()  # type: ignore[attr-defined]
    return int(row[0])


def _lines(event: str) -> list[dict[str, Any]]:
    return [e for e in audit.latest(300) if e["event"] == event]


# ---------------------------------------------------------------- Connect as


def test_connect_as_is_in_the_set_that_opens_data() -> None:
    assert "instances.connect" in access.OPENS_DATA


def test_a_link_is_refused_when_the_issuer_no_longer_holds_the_right(
    admin: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    made: list[int] = []
    monkeypatch.setattr(connect_as, "create_session", lambda name, uid: made.append(uid) or "sid1")
    token, _ = connect_as.issue("any-instance", 7, "sam@example.com", ADMIN)
    monkeypatch.setattr(access, "allowed_instance", lambda user, permission, name: False)  # the role was lowered
    with pytest.raises(connect_as.ConnectError, match="no longer valid"):
        connect_as.connect("any-instance", token, "203.0.113.9")
    assert made == []  # no session was written
    entry = audit.latest(1, instance="any-instance")[0]
    assert entry["event"] == "connect as refused (issuer no longer allowed)" and entry["ok"] is False


def test_a_link_of_an_issuer_that_is_gone_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(connect_as, "create_session", lambda name, uid: "sid2")
    token, _ = connect_as.issue("any-instance", 7, "sam@example.com", "nobody-by-this-name")
    with pytest.raises(connect_as.ConnectError):
        connect_as.connect("any-instance", token, None)


def test_a_link_works_while_the_issuer_holds_the_right(admin: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(connect_as, "create_session", lambda name, uid: "sid3")
    monkeypatch.setattr(access, "allowed_instance", lambda user, permission, name: permission == "instances.connect")
    token, _ = connect_as.issue("any-instance", 7, "sam@example.com", ADMIN)
    assert connect_as.connect("any-instance", token, None) == "sid3"


# ---------------------------------------------------------------- the committed line is in the same transaction


def test_the_committed_line_is_stored_with_the_change_and_never_without_it(
    admin: Client, project: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, headers = admin
    matrix = {"matrix": {"developer": {"production": ["instances.view", "instances.credentials"]}}}
    live.change({"protect_instance_credentials": False})  # the default is on; this test is about the off state
    before = projects.get(project)["access"]  # type: ignore[index]
    seen = _count("data access change committed")
    done = client.put(f"/api/v1/projects/{project}/access/matrix", json=matrix, headers=headers)
    assert done.status_code == 200
    committed = _lines("data access change committed")
    assert _count("data access change committed") == seen + 1
    assert committed[0]["detail"] == f"{project}: project roles" and committed[0]["project"] == project
    # the line cannot be stored: the change is undone (fail closed before anything is kept)
    projects.change(project, lambda p: {**p, "access": before})
    real = type(storage())._insert_audit
    monkeypatch.setattr(
        type(storage()), "_insert_audit", staticmethod(lambda db, entry: (_ for _ in ()).throw(OSError("full")))
    )
    try:
        answer = client.put(f"/api/v1/projects/{project}/access/matrix", json=matrix, headers=headers)
        assert answer.status_code >= 500
    except OSError:
        pass
    monkeypatch.setattr(type(storage()), "_insert_audit", staticmethod(real))
    assert projects.get(project)["access"] == before  # type: ignore[index]
    assert _count("data access change committed") == seen + 1


def test_a_connect_grant_is_a_widening_in_the_audit(admin: Client, project: str) -> None:
    client, headers = admin
    live.change({"protect_instance_credentials": False})  # the default is on; this test is about the off state
    matrix = {"matrix": {"developer": {"production": ["instances.view", "instances.connect"]}}}
    assert client.put(f"/api/v1/projects/{project}/access/matrix", json=matrix, headers=headers).status_code == 200
    assert any("instances.connect" in e["detail"] for e in _lines("data access widened"))


# ---------------------------------------------------------------- role requests: compare and set


def _pending(request_id: str, project_id: str) -> None:
    storage().put(
        elevation.COLLECTION,
        request_id,
        {"id": request_id, "project": project_id, "user": "u", "stage": "production", "level": "maintainer", "hours": 2,
         "reason": "r", "status": "pending", "asked": time.time()},
    )  # fmt: skip
    elevation.forget_cache()


def _race(request_id: str, first: str) -> tuple[dict[str, str], str]:
    barrier, results = threading.Barrier(2), {}

    def run(name: str, act: Callable[[], dict[str, Any]]) -> None:
        barrier.wait()
        try:
            results[name] = act()["status"]
        except ValueError as error:
            results[name] = f"refused: {error}"

    threads = {
        "approve": threading.Thread(target=run, args=("approve", lambda: elevation.decide(request_id, "boss", True))),
        "end": threading.Thread(target=run, args=("end", lambda: elevation.end(request_id, "boss"))),
    }
    order = ["end", "approve"] if first == "end" else ["approve", "end"]
    for name in order:
        threads[name].start()
    for t in threads.values():
        t.join()
    return results, (storage().get(elevation.COLLECTION, request_id) or {})["status"]


@pytest.mark.parametrize("first", ["approve", "end"])
def test_approve_and_end_at_the_same_moment_never_bring_back_an_ended_request(first: str, project: str) -> None:
    for round_ in range(20):
        request_id = f"cas{first}{round_}"
        _pending(request_id, project)
        results, final = _race(request_id, first)
        assert final == "withdrawn", (results, final)  # approved-then-ended, or ended and the approval refused
        storage().delete(elevation.COLLECTION, request_id)


def test_two_approvals_keep_one_expiry_and_a_refused_request_cannot_be_approved(project: str) -> None:
    _pending("casdouble", project)
    first = elevation.decide("casdouble", "boss", True)
    with pytest.raises(ValueError, match="not waiting"):
        elevation.decide("casdouble", "other", True)
    assert (storage().get(elevation.COLLECTION, "casdouble") or {})["expires"] == first["expires"]
    _pending("casrefused", project)
    elevation.decide("casrefused", "boss", False)
    with pytest.raises(ValueError, match="not waiting"):
        elevation.decide("casrefused", "boss", True)
    assert (storage().get(elevation.COLLECTION, "casrefused") or {})["status"] == "refused"
    for key in ("casdouble", "casrefused"):
        storage().delete(elevation.COLLECTION, key)


# ---------------------------------------------------------------- tokens


def _make_token(client: FlaskClient, headers: dict[str, str], scope: str, **extra: Any) -> Any:
    return client.post("/api/v1/tokens", json={"name": f"ga {scope} tok", "scope": scope, **extra}, headers=headers)


def test_only_a_token_that_resolves_credentials_needs_a_second_factor(admin: Client) -> None:
    client, headers = admin
    unconfirmed(client)  # a session that has not confirmed (the sign-in's own stamp dropped)
    live.change({"protect_instance_credentials": True})
    assert grant_gate.token_has_credentials("write", ADMIN) is True
    assert grant_gate.token_has_credentials("read", ADMIN) is False
    asked = _make_token(client, headers, "read")  # every token a person makes needs the confirmation window
    assert asked.status_code == 403 and asked.get_json()["code"] == "confirm_required"
    no_factor = _make_token(client, headers, "write", password=PASSWORD)
    assert no_factor.status_code == 403 and no_factor.get_json()["code"] == "second_factor_required"
    read = _make_token(client, headers, "read", password=PASSWORD)  # no factor: the password confirms it
    assert read.status_code == 201, read.get_json()  # no second factor asked: it resolves no credentials
    lines = json.dumps(_lines("data access change committed"), default=str)
    assert "token creation" in lines and "ga read tok" not in lines  # audit-only, no name
    enrol_totp(ADMIN)
    assert _make_token(client, headers, "write", password=PASSWORD).status_code == 403  # a password stamp: no more
    grant_fresh(client, ADMIN)
    done = _make_token(client, headers, "write")  # inside the window: nothing more is asked
    assert done.status_code == 201, done.get_json()
    assert "token creation with credentials" in json.dumps(_lines("data access change committed"), default=str)


# ---------------------------------------------------------------- removals: dry run


TEAM = "ga-team"


@pytest.fixture
def team(project: str) -> Iterator[str]:
    storage().put(teams.COLLECTION, TEAM, {"id": TEAM, "name": "Atomic team", "members": [DEV]})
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


def test_the_dry_run_sees_a_plain_removal_as_narrowing_and_changes_nothing(team: str) -> None:
    assert grant_gate.removal_would_widen(team, []) is False
    assert grant_gate.removal_would_widen(team, None) is False
    assert (teams.get(team) or {})["members"] == [DEV]  # nothing stored
    assert teams.of_user(DEV) == frozenset({team})  # the override ended with the block


def test_a_read_that_stops_at_the_budget_counts_as_widening(team: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(grant_gate, "CAP", 0)
    assert grant_gate.removal_would_widen(team, []) is True


def test_a_removal_that_narrows_needs_no_proof_and_leaves_a_committed_line(admin: Client, team: str) -> None:
    client, headers = admin
    live.change({"protect_instance_credentials": True})
    seen = _count("data access change committed")
    done = client.patch(f"/api/v1/teams/{team}", json={"members": []}, headers=headers)  # no password, no factor
    assert done.status_code == 200, done.get_json()
    assert (teams.get(team) or {})["members"] == []
    assert _count("data access change committed") == seen + 1
    gone = client.delete(f"/api/v1/teams/{team}", headers=headers)
    assert gone.status_code == 204 and teams.get(team) is None


def test_a_removal_that_would_widen_is_gated_like_a_widening(
    admin: Client, team: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, headers = admin
    live.change({"protect_instance_credentials": True})
    monkeypatch.setattr(grant_gate, "removal_would_widen", lambda team_id, members: True)
    assert client.patch(f"/api/v1/teams/{team}", json={"members": []}, headers=headers).status_code == 403
    assert client.delete(f"/api/v1/teams/{team}", headers=headers).status_code == 403
    assert (teams.get(team) or {})["members"] == [DEV]
    enrol_totp(ADMIN)
    grant_fresh(client, ADMIN)
    done = client.patch(f"/api/v1/teams/{team}", json={"members": [], "confirm_password": PASSWORD}, headers=headers)
    assert done.status_code == 200, done.get_json()


def test_adding_a_member_is_still_gated(admin: Client, team: str) -> None:
    client, headers = admin
    live.change({"protect_instance_credentials": True})
    answer = client.patch(f"/api/v1/teams/{team}", json={"members": [DEV, ADMIN]}, headers=headers)
    assert answer.status_code == 403 and (teams.get(team) or {})["members"] == [DEV]


def test_a_narrowing_decision_is_bound_to_the_documents_it_read(
    admin: Client, team: str, project: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The dry run says narrowing; before the write another request changes the project. Nothing is written (409)."""
    client, headers = admin
    live.change({"protect_instance_credentials": True})
    real = grant_gate.removal_would_widen

    def narrowing_then_a_concurrent_change(team_id: str, members: Any) -> bool:
        answer = real(team_id, members)
        projects.change(project, lambda p: {**p, "note_changed_in_between": time.time_ns()})
        return answer

    monkeypatch.setattr(grant_gate, "removal_would_widen", narrowing_then_a_concurrent_change)
    seen = _count("data access change committed")
    for call in (
        lambda: client.patch(f"/api/v1/teams/{team}", json={"members": []}, headers=headers),
        lambda: client.delete(f"/api/v1/teams/{team}", headers=headers),
    ):
        answer = call()
        assert answer.status_code == 409, answer.get_json()
        assert (teams.get(team) or {})["members"] == [DEV]
    assert _count("data access change committed") == seen


@pytest.mark.parametrize(
    "collection",
    ["users", "api_tokens", "role_requests", "github_access", "github_teams", "teams", "projects"],
)
def test_a_change_to_any_resolver_input_between_the_dry_run_and_the_write_stops_an_ungated_removal(
    admin: Client, team: str, project: str, collection: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, headers = admin
    live.change({"protect_instance_credentials": True})
    real = grant_gate.removal_would_widen
    other = "ga-other" if collection != "teams" else "ga-other-team"

    def narrowing_then_a_change(team_id: str, members: Any) -> bool:
        answer = real(team_id, members)
        if collection == "projects":  # an existing project changes (a stray document would break its readers)
            projects.change(project, lambda p: {**p, "marker": time.time_ns()})
        else:  # a document appears in the collection, shaped like a real one
            doc = {"id": other, "name": other, "members": [], "scope": "read", "hash": "x", "created": 0}
            storage().put(collection, other, {**doc, "created_by": "x", "last_used": None, "marker": time.time_ns()})
        return answer

    monkeypatch.setattr(grant_gate, "removal_would_widen", narrowing_then_a_change)
    try:
        answer = client.patch(f"/api/v1/teams/{team}", json={"members": []}, headers=headers)
        assert answer.status_code == 409, (collection, answer.get_json())
        assert (teams.get(team) or {})["members"] == [DEV]
    finally:
        storage().delete(collection, other)


def test_a_token_use_does_not_stop_a_bound_removal_but_a_scope_change_does(
    admin: Client, team: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, headers = admin
    live.change({"protect_instance_credentials": True})
    storage().put(
        "api_tokens",
        "ga-tok",
        {"name": "ga-tok", "scope": "read", "created": 1.0, "created_by": ADMIN, "last_used": None},
    )
    real = grant_gate.removal_would_widen
    change: dict[str, Any] = {"last_used": 1.0}

    def narrowing_then_a_change(team_id: str, members: Any) -> bool:
        answer = real(team_id, members)
        storage().change("api_tokens", "ga-tok", lambda doc: {**(doc or {}), **change})
        return answer

    monkeypatch.setattr(grant_gate, "removal_would_widen", narrowing_then_a_change)
    try:
        answer = client.patch(f"/api/v1/teams/{team}", json={"members": []}, headers=headers)
        assert answer.status_code == 200, answer.get_json()  # only last_used changed
        storage().put(teams.COLLECTION, team, {"id": team, "name": "Atomic team", "members": [DEV]})
        change.clear()
        change["scope"] = "write"
        answer = client.patch(f"/api/v1/teams/{team}", json={"members": []}, headers=headers)
        assert answer.status_code == 409, answer.get_json()
    finally:
        storage().delete("api_tokens", "ga-tok")


class _Support:
    """A stand-in for the support package: no active support users, or a package whose question fails."""

    def __init__(self, broken: bool = False) -> None:
        self.broken = broken

    def active_users(self) -> list[dict[str, Any]]:
        if self.broken:
            raise RuntimeError("support package unavailable")
        return []


def test_a_loaded_support_package_does_not_gate_a_removal_that_narrows(
    admin: Client, team: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo.premium import stubs

    client, headers = admin
    live.change({"protect_instance_credentials": True})
    monkeypatch.setattr(stubs, "support", lambda: _Support())
    assert (
        grant_gate.decision_stamp() is not None
    )  # the stamp covers the panel's documents, support's grants are not in it
    assert grant_gate.removal_would_widen(team, []) is False
    done = client.patch(f"/api/v1/teams/{team}", json={"members": []}, headers=headers)  # no password, no factor
    assert done.status_code == 200, done.get_json()
    assert (teams.get(team) or {})["members"] == []


def test_a_support_package_that_fails_falls_back_to_the_panels_own_check_and_never_gives_a_500(
    app: Flask, admin: Client, team: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo.premium import stubs

    client, headers = admin
    live.change({"protect_instance_credentials": True})
    monkeypatch.setattr(stubs, "support", lambda: _Support(broken=True))
    seen = _count("data access check")
    with app.test_request_context():
        g.user = {"name": ADMIN}
        assert grant_gate.removal_would_widen(team, []) is False
    done = client.patch(f"/api/v1/teams/{team}", json={"members": []}, headers=headers)
    assert done.status_code == 200, done.get_json()
    assert (teams.get(team) or {})["members"] == []
    assert _count("data access check") > seen
    lines = _lines("data access check")
    assert lines
    assert all(
        "support package unavailable" not in json.dumps(line) for line in lines
    )  # a fixed line, no exception text


def test_a_removal_that_widens_stays_gated_when_support_cannot_be_asked(
    admin: Client, team: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo.premium import stubs

    client, headers = admin
    live.change({"protect_instance_credentials": True})
    monkeypatch.setattr(stubs, "support", lambda: _Support(broken=True))
    monkeypatch.setattr(grant_gate, "removal_would_widen", lambda team_id, members: True)
    assert client.patch(f"/api/v1/teams/{team}", json={"members": []}, headers=headers).status_code == 403
    assert (teams.get(team) or {})["members"] == [DEV]


def test_the_audit_after_a_change_compares_the_panels_own_reads_when_support_fails_then(
    app: Flask, team: str, project: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo.premium import stubs

    package = _Support()
    monkeypatch.setattr(stubs, "support", lambda: package)
    with app.test_request_context():
        g.user = {"name": ADMIN}
        before = grant_gate.taking([project], "test change")
        assert before.support and before.panel is not None
        package.broken = True  # support cannot be asked after the change
        seen = _count("data access audit incomplete")
        assert grant_gate.record("test change", before, [project]) is False  # nothing widened
    assert _count("data access audit incomplete") == seen  # compared on the panel's own reads, not given up
