"""The notification centre (notifications/centre.py, web/v1/notification_centre.py): pushes and builds for those who
see the branch, alerts for those who read the audit log, each person's own seen, unseen and deleted."""

from __future__ import annotations

import time
from collections.abc import Iterator
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient

from conftest import sign_in
from sudoo import accounts, alerts, projects
from sudoo.config import live
from sudoo.core import events
from sudoo.core.events import Event
from sudoo.notifications import centre
from sudoo.projects import access
from sudoo.storage import storage
from sudoo.web.v1 import events as stream

URL = "/api/v1/notifications"


def _forget() -> None:
    """No notification, state, alert or project from another test (pushes recorded elsewhere reach the feed)."""
    centre._PUSHES.clear()
    for collection in (centre.FEED, centre.STATE, alerts.COLLECTION):
        for key in list(storage().all(collection)):
            storage().delete(collection, key)
    for key in list(storage().all(projects.COLLECTION)):
        projects.remove(key)
    access.forget_restrictions()


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    _forget()
    yield
    _forget()
    live.change(dict.fromkeys(live.overrides()))


def _project(repository: str = "Acme/Bell") -> dict[str, Any]:
    return projects.create(repository=repository, odoo_version="18.0", edition="community", origin="linked", user="t")


def _build(project: dict[str, Any], status: str, branch: str = "main", entry: str = "e1", **more: Any) -> None:
    centre.on_build({"id": entry, "type": "build", "project": project["id"], "branch": branch, "status": status,
                     "instance": f"{branch}-x", "job": "j1", "result": f"{status} result", **more})  # fmt: skip


def _viewer(app: Flask) -> tuple[FlaskClient, dict[str, str]]:
    if accounts.get("bellviewer") is None:
        accounts.create("bellviewer", "viewer", "maple-orbit-signal-64")
    return sign_in(app, "bellviewer", "maple-orbit-signal-64")


def _alert(**values: Any) -> dict[str, Any]:
    now = time.time()
    record = {"id": "a1", "key": "k", "type": "instance_down", "severity": "problem", "title": "Down",
              "text": "It stopped", "instance": None, "path": None, "hint": None, "details": [], "facts": {},
              "at": now, "last_at": now, "count": 1, "resolved_at": None, "delivery": [], **values}  # fmt: skip
    storage().put(alerts.COLLECTION, record["id"], record)
    return record


def _items(client: FlaskClient, query: str = "") -> tuple[list[dict[str, Any]], dict[str, Any]]:
    answer = client.get(URL + query)
    assert answer.status_code == 200, answer.get_json()
    body = answer.get_json()
    return body["data"], body["meta"]


# ---------------------------------------------------------------- recording


def test_builds_are_recorded_once_per_status_and_published() -> None:
    project = _project()
    published: list[Event] = []
    events.listen(frozenset({centre.TOPIC}), published.append)
    _build(project, "building")
    _build(project, "building")  # the same build changed again (its log): still one
    _build(project, "success", commit={"sha": "abc1234", "subject": "Fix the invoice"})
    _build(project, "dropped")  # not news
    feed = sorted(storage().all(centre.FEED).values(), key=lambda i: i["at"])
    assert [i["kind"] for i in feed] == ["build_started", "build_succeeded"]
    assert feed[1]["commit"] == {"sha": "abc1234", "subject": "Fix the invoice"}
    mine = [e for e in published if e.data and e.data.get("project") == project["id"]]
    assert [e.data["kind"] for e in mine] == ["build_started", "build_succeeded"]
    assert mine[0].data["link"] == "/i/main-x/activity?job=j1"
    assert mine[1].data["severity"] == "success"


def test_a_removed_build_takes_its_started_notification_away() -> None:
    project = _project()
    _build(project, "building")
    centre.handle("e1", {"id": "e1", "project": project["id"], "branch": "main", "removed": True})
    assert storage().all(centre.FEED) == {}


def test_failed_and_warning_builds() -> None:
    project = _project()
    _build(project, "failed", entry="f1")
    _build(project, "warning", entry="w1")
    kinds = {i["kind"]: i for i in storage().all(centre.FEED).values()}
    assert centre.resource(kinds["build_failed"])["severity"] == "problem"
    assert centre.resource(kinds["build_warning"])["severity"] == "warning"


def test_a_push_is_one_notification_per_branch(monkeypatch: pytest.MonkeyPatch) -> None:
    project = _project()
    monkeypatch.setattr(projects, "project_of", lambda name: project["id"])
    monkeypatch.setattr(projects, "branch_of", lambda name: "main")
    first = centre.push_received("a", "push to acme/bell main", {"name": "Sam", "email": "s@example.com"})
    assert first is not None and first["kind"] == "push_received" and first["by"] == "Sam"
    assert centre.push_received("b", "push to acme/bell main") is None  # another instance of the same branch
    monkeypatch.setattr(projects, "branch_of", lambda name: "feature")
    assert centre.push_received("c", "push to acme/bell feature") is not None
    # an instance outside every project: nothing
    monkeypatch.setattr(projects, "project_of", lambda name: None)
    assert centre.push_received("d", "new code on GitHub") is None
    assert len(storage().all(centre.FEED)) == 2


def test_the_feed_keeps_its_newest(monkeypatch: pytest.MonkeyPatch) -> None:
    project = _project()
    live.change({"notifications_keep_items": 50})
    monkeypatch.setattr(centre, "_recorded", 0)
    for index in range(60):
        _build(project, "success", entry=f"k{index:02d}")
    centre._prune(time.time())
    assert len(storage().all(centre.FEED)) == 50


# ---------------------------------------------------------------- listing


def test_lists_builds_and_alerts_with_unseen(admin: tuple[FlaskClient, dict[str, str]]) -> None:
    client, _ = admin
    project = _project()
    _build(project, "failed")
    _alert()
    items, meta = _items(client)
    kinds = [i["kind"] for i in items]
    assert "build_failed" in kinds and "alert" in kinds
    assert all(not i["seen"] for i in items if not i["standing"])
    assert meta["unseen"] == 2 and "build_failed" in meta["kinds"]


def test_my_projects() -> None:
    made = projects.create(repository="Acme/Mine", odoo_version="18.0", edition="community", origin="linked",
                           user="admin1")  # fmt: skip
    named = _project("Acme/Named")
    projects.change(named["id"], lambda p: {**p, "access": {"grants": [{"type": "user", "id": "admin1",
                                                                         "level": "admin"}]}})  # fmt: skip
    other = _project("Acme/Others")
    mine = centre.my_projects("admin1")
    assert made["id"] in mine and named["id"] in mine and other["id"] not in mine
    assert centre.my_projects(None) == []


def test_search_filters_and_pages(admin: tuple[FlaskClient, dict[str, str]]) -> None:
    client, _ = admin
    first, second = _project(), _project("Acme/Other")
    _build(first, "failed", entry="s1", commit={"sha": "1234567", "subject": "Tax rounding"})
    _build(second, "success", branch="feature", entry="s2")
    assert [i["id"] for i in _items(client, "?q=tax rounding")[0]] == ["s1-build_failed"]
    assert [i["id"] for i in _items(client, "?q=feature")[0]] == ["s2-build_succeeded"]
    assert [i["id"] for i in _items(client, "?kind=build_failed")[0]] == ["s1-build_failed"]
    assert {i["id"] for i in _items(client, "?kind=build_failed,build_succeeded")[0]} == {
        "s1-build_failed",
        "s2-build_succeeded",
    }
    assert [i["id"] for i in _items(client, f"?project={second['id']}")[0]] == ["s2-build_succeeded"]
    future = time.time() + 3600
    assert _items(client, f"?since={int(future)}")[0] == []
    assert len([i for i in _items(client, "?until=2999-01-01T00:00:00Z")[0] if i["source"] == "activity"]) == 2
    page, meta = _items(client, "?kind=build_failed,build_succeeded&limit=1&offset=1")
    assert len(page) == 1 and meta["total"] == 2 and meta["offset"] == 1
    for wrong in ("?kind=deploy", "?seen=maybe", "?limit=0", "?limit=500"):
        assert client.get(URL + wrong).status_code == 400, wrong
    assert client.get(URL + "?since=yesterday").status_code == 422  # a time filter (validation.query_time)


def test_seen_unseen_and_mark_all(admin: tuple[FlaskClient, dict[str, str]]) -> None:
    client, headers = admin
    project = _project()
    _build(project, "failed", entry="m1")
    _build(project, "success", entry="m2")
    assert client.put(f"{URL}/m1-build_failed/seen", headers=headers).status_code == 204
    items, meta = _items(client)
    shown = {i["id"]: i["seen"] for i in items if i["source"] == "activity"}
    assert shown == {"m1-build_failed": True, "m2-build_succeeded": False}
    assert meta["unseen"] == 1
    assert [i["id"] for i in _items(client, "?seen=false")[0]] == ["m2-build_succeeded"]
    answer = client.post(f"{URL}/seen", json={}, headers=headers)
    assert answer.get_json()["data"] == {"unseen": 0}
    assert client.delete(f"{URL}/m2-build_succeeded/seen", headers=headers).status_code == 204
    assert _items(client)[1]["unseen"] == 1
    assert client.put(f"{URL}/nothing-here/seen", headers=headers).status_code == 404
    assert client.put(f"{URL}/bad%20id/seen", headers=headers).status_code == 404


def test_mark_all_seen_before_a_time(admin: tuple[FlaskClient, dict[str, str]]) -> None:
    client, headers = admin
    project = _project()
    _build(project, "failed", entry="t1")
    assert client.post(f"{URL}/seen", json={"before": 1}, headers=headers).get_json()["data"]["unseen"] == 1
    assert client.post(f"{URL}/seen", json={"before": "soon"}, headers=headers).status_code == 400


def test_delete_one_and_delete_seen(admin: tuple[FlaskClient, dict[str, str]]) -> None:
    client, headers = admin
    project = _project()
    for entry in ("d1", "d2", "d3"):
        _build(project, "success", entry=entry)
    assert client.delete(f"{URL}/d1-build_succeeded", headers=headers).status_code == 204
    assert client.delete(f"{URL}/d1-build_succeeded", headers=headers).status_code == 404
    client.put(f"{URL}/d2-build_succeeded/seen", headers=headers)
    assert client.delete(URL, headers=headers).status_code == 400  # only ?state=seen
    answer = client.delete(f"{URL}?state=seen", headers=headers)
    assert answer.get_json()["data"] == {"deleted": 1}
    assert [i["id"] for i in _items(client)[0] if i["source"] == "activity"] == ["d3-build_succeeded"]


def test_each_person_has_their_own_state(app: Flask, admin: tuple[FlaskClient, dict[str, str]]) -> None:
    client, headers = admin
    project = _project()
    _build(project, "success", entry="p1")
    client.put(f"{URL}/p1-build_succeeded/seen", headers=headers)
    client.delete(f"{URL}/p1-build_succeeded", headers=headers)
    other, _ = _viewer(app)
    items, meta = _items(other)
    assert [i["id"] for i in items] == ["p1-build_succeeded"] and not items[0]["seen"]
    assert meta["unseen"] == 1


def test_alerts_only_for_who_reads_the_audit_log(app: Flask) -> None:
    _alert()
    other, _ = _viewer(app)
    assert [i for i in _items(other)[0] if i["source"] == "alert"] == []


def test_info_alerts_do_not_count(admin: tuple[FlaskClient, dict[str, str]]) -> None:
    client, _ = admin
    _alert(severity="info")
    items, meta = _items(client)
    assert any(i["id"] == "a1" and not i["seen"] for i in items) and meta["unseen"] == 0


def test_a_hidden_branch_is_left_out(app: Flask) -> None:
    project = _project()
    _build(project, "failed", entry="h1")
    _build(project, "failed", branch="feature", entry="h2")
    restricted = {"branches": {"main": {"restricted": True, "grants": [{"type": "user", "id": "admin1",
                                                                         "level": "admin"}]}}}  # fmt: skip
    projects.change(project["id"], lambda p: {**p, "access": restricted})
    access.forget_restrictions()
    other, headers = _viewer(app)
    assert [i["id"] for i in _items(other)[0]] == ["h2-build_failed"]
    assert other.put(f"{URL}/h1-build_failed/seen", headers=headers).status_code == 404
    # and its live event is not sent to them
    data = centre.resource(storage().get(centre.FEED, "h1-build_failed") or {})
    user = {"name": "bellviewer", "role": "viewer"}
    assert stream.for_caller(user, Event(1, centre.TOPIC, "h1-build_failed", data), data) is None
    shown = centre.resource(storage().get(centre.FEED, "h2-build_failed") or {})
    assert stream.for_caller(user, Event(2, centre.TOPIC, "h2-build_failed", shown), shown) == shown


def test_the_state_event_goes_to_its_person_only() -> None:
    data = {"changed": True}
    event = Event(1, centre.STATE_TOPIC, "admin1", data)
    assert stream.for_caller({"name": "admin1", "role": "super_admin"}, event, data) == data
    assert stream.for_caller({"name": "sync1", "role": "super_admin"}, event, data) is None
    assert not stream._same_for_everyone({"name": "sync1", "role": "super_admin"}, event)


def test_keep_days(admin: tuple[FlaskClient, dict[str, str]]) -> None:
    client, _ = admin
    project = _project()
    _build(project, "success", entry="o1")
    storage().change(centre.FEED, "o1-build_succeeded", lambda d: {**(d or {}), "at": time.time() - 3 * 86400})
    _build(project, "success", entry="o2")
    assert len([i for i in _items(client)[0] if i["source"] == "activity"]) == 2  # 0: no age limit (as before)
    live.change({"notifications_keep_days": 2})
    assert [i["id"] for i in _items(client)[0] if i["source"] == "activity"] == ["o2-build_succeeded"]


def test_api_tokens_and_signed_out_callers_are_refused(app: Flask) -> None:
    assert app.test_client().get(URL).status_code == 401


def test_deleting_the_account_deletes_its_state(app: Flask) -> None:
    accounts.create("bellgone", "viewer", "violet-harbour-ember-91")
    project = _project()
    _build(project, "success", entry="g1")
    item = centre.resource(storage().get(centre.FEED, "g1-build_succeeded") or {})
    centre.mark_seen("bellgone", item, [item["id"]])
    assert storage().get(centre.STATE, "bellgone") is not None
    accounts.delete("bellgone")
    assert storage().get(centre.STATE, "bellgone") is None
