"""A demo does not need a Solution, and its Odoo can come from a Product, a branch of a project or plain Odoo
(sales/demos.py label(), sales/demo_instance.py, web/v1/demo_requests.py): only the name and the e-mail are
required, every place that names the solution reads well without one, each source is allowed by DEMO_SOURCES, the
branch source needs the right to create instances there and is refused on a locked branch, a plain demo goes into a
plain project. The engine is a stub: nothing is started."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from flask import Flask

import sudoo.mail
from sales_support import FakeMailer, person, project, wipe
from sudoo import projects
from sudoo.config import live
from sudoo.core import audit
from sudoo.premium import servers
from sudoo.projects import access, clients
from sudoo.sales import demo_instance, demos, notify, team

NINE = datetime(2026, 12, 3, 7, 0, tzinfo=UTC).timestamp()
NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC).timestamp()
BODY = {"assignee": "spec1", "start": "2026-12-03T07:00:00Z", "minutes": 60}


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    wipe()
    live.change(dict.fromkeys(live.overrides()))
    live.change({"timezone": "Asia/Gaza"})
    team.save("admin1", specialists=[{"name": person("spec1", "member"), "hours": "sun-thu 09:00-12:00"}])
    yield
    live.change(dict.fromkeys(live.overrides()))
    wipe()


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Plans the panel would start (the engine is a stub)."""
    plans: list[dict[str, Any]] = []
    monkeypatch.setattr(servers, "start_planned", lambda plan, user, server_id="": plans.append(plan))
    monkeypatch.setattr(demos, "clock", lambda: NOW)
    return plans


def _request(**values: Any) -> dict[str, Any]:
    return demos.create(demos.check_new({"name": "Lena", "email": "lena@acme.example", **values}), "admin1", "panel")


def _book(client: Any, headers: dict[str, str], request_id: str, **extra: Any) -> Any:
    return client.post(f"/api/v1/demo-requests/{request_id}/schedule", json={**BODY, **extra}, headers=headers)


def test_only_the_name_and_the_email_are_required() -> None:
    made = demos.check_new({"name": "Lena", "email": "lena@acme.example"})
    assert made["solution"] == "" and made["product"] == "" and made["company"] == "" and made["note"] == ""
    for missing in ({"name": "Lena"}, {"email": "lena@acme.example"}):
        with pytest.raises(demos.DemoError):
            demos.check_new(missing)
    assert demos.check_new({"name": "A", "email": "a@b.example", "solution": "Retail"})["solution"] == "Retail"


def test_the_label_falls_back_to_the_product_the_branch_then_odoo() -> None:
    assert demos.label({"solution": "Retail", "product": "p", "branch": "b"}) == "Retail"
    assert demos.label({"product": "retail-starter"}) == "retail-starter"
    assert demos.label({"branch": "feature-x"}) == "feature-x"
    assert demos.label({}) == "Odoo" and demos.label({"solution": "  "}) == "Odoo"
    assert demos.label({}, arabic=True) == "أودو"


def test_the_mails_the_calendar_file_and_the_audit_line_read_well_without_a_solution(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeMailer()
    monkeypatch.setattr(sudoo.mail, "mailer", lambda: fake)
    request = _request(language="ar")
    english = _request()
    demos.schedule(request["id"], "spec1", NINE, 60, "admin1", now=NOW)
    booked = demos.schedule(english["id"], "spec1", NINE + 7200, 60, "admin1", now=NOW)
    notify.demo_booked(demos.get(request["id"]) or {})
    subjects = [m["subject"] for m in fake.sent]
    assert any("أودو" in s for s in subjects) and not any("None" in s or "عرض :" in s for s in subjects)
    assert "SUMMARY:Demo: Odoo" in demos.ics(booked, "Plum", "sales@plum.example").decode()
    assert "SUMMARY:Demo: أودو" in demos.ics(demos.get(request["id"]) or {}, "Plum", "").decode()
    assert any("Odoo for lena@acme.example" in e[0]["detail"] for e in [audit.search({"event": "demo requested"})[0]])
    refusal = demos.refusal("spec1", NINE, NINE + 1800, other_than=None)
    assert refusal is not None and "the demo of Odoo for Lena" in refusal


def test_an_old_request_keeps_working_as_it_is(app: Flask, admin: Any, started: list[dict[str, Any]]) -> None:
    from sudoo.storage import storage

    old = {"id": "oldrequest1", "name": "Omar", "email": "o@acme.example", "language": "en", "solution": "Retail",
           "product": "", "company": "", "note": "", "preferred": "", "status": "new", "assignees": [], "history": [],
           "created_at": 1.0, "version": 1}  # fmt: skip
    storage().put(demos.COLLECTION, "oldrequest1", old)
    client, headers = admin
    done = _book(client, headers, "oldrequest1")
    assert done.status_code == 200 and done.get_json()["data"]["label"] == "Retail"
    assert done.get_json()["data"].get("instance") is None and started == []


def test_the_sources_follow_demo_sources_and_the_list_offers_only_what_is_allowed(app: Flask, admin: Any) -> None:
    client, _ = admin
    project()
    offered = client.get("/api/v1/demo-requests").get_json()["meta"]["demo_sources"]
    assert offered["sources"] == ["product", "branch", "plain"] and offered["editions"] == ["community", "enterprise"]
    assert [p["id"] for p in offered["projects"]] == [project()]
    live.change({"demo_sources": "plain"})
    offered = client.get("/api/v1/demo-requests").get_json()["meta"]["demo_sources"]
    assert offered["sources"] == ["plain"] and offered["projects"] == []
    with pytest.raises(ValueError):
        live.change({"demo_sources": "plain,moon"})


def test_a_source_that_is_off_is_refused(app: Flask, admin: Any, started: list[dict[str, Any]]) -> None:
    client, headers = admin
    live.change({"demo_sources": "product"})
    request = _request()
    for source, extra in (("plain", {"version": "19.0"}), ("branch", {"project": project(), "branch": "main"})):
        answer = _book(client, headers, request["id"], demo_source=source, **extra)
        assert answer.status_code == 403 and "turned off" in answer.get_json()["detail"]
    assert started == [] and (demos.get(request["id"]) or {})["status"] == "new"  # nothing was booked either
    live.change({"demo_sources": ""})
    assert _book(client, headers, request["id"], demo_source="product").status_code == 403
    assert _book(client, headers, request["id"], demo_source="none").status_code == 200


def test_plain_odoo_goes_into_a_new_plain_project(app: Flask, admin: Any, started: list[dict[str, Any]]) -> None:
    client, headers = admin
    request = _request(solution="Hotels")
    answer = _book(client, headers, request["id"], demo_source="plain", version="20.0", edition="community")
    assert answer.status_code == 200
    data = answer.get_json()["data"]
    assert data["instance_source"] == "plain" and data["instance"] == started[0]["name"]
    made = projects.get(data["instance_project"]) or {}
    assert projects.is_plain(made) and made["origin"] == "demo" and made["name"] == "Demo Hotels"
    assert made["odoo_version"] == "20.0" and made["repository"] == ""
    assert started[0]["demo"] is True and started[0]["stage"] == "development"
    assert started[0]["project"] == made["id"]
    # a second demo of the same name gets its own project
    again = _book(client, headers, _request(solution="Hotels")["id"], demo_source="plain", start="2026-12-03T08:30:00Z")
    assert again.status_code == 200 and (projects.get(again.get_json()["data"]["instance_project"]) or {})["name"] == (
        "Demo Hotels 2"
    )
    # wrong choices are refused before anything is booked
    for wrong in ({"version": "9.0"}, {"edition": "gold"}):
        refused = _book(client, headers, _request()["id"], demo_source="plain", start="2026-12-03T09:00:00Z", **wrong)
        assert refused.status_code == 400


def test_a_plain_demo_that_cannot_start_leaves_no_project_behind(
    app: Flask, admin: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(demos, "clock", lambda: NOW)
    monkeypatch.setattr(servers, "start_planned", lambda *a, **k: (_ for _ in ()).throw(ValueError("no room")))
    client, headers = admin
    before = len(projects.all_projects())
    answer = _book(client, headers, _request()["id"], demo_source="plain", version="19.0")
    assert answer.status_code == 200 and answer.get_json()["data"]["instance"] is None  # booked, without an instance
    assert len(projects.all_projects()) == before


def test_a_branch_demo_runs_on_that_branch_in_that_project(
    app: Flask, admin: Any, started: list[dict[str, Any]]
) -> None:
    client, headers = admin
    pid = project("Acme/Retail", "main")
    projects.record_branch(pid, "feature-x", stage="development")
    answer = _book(client, headers, _request()["id"], demo_source="branch", project=pid, branch="feature-x",
                   version="20.0")  # fmt: skip
    assert answer.status_code == 200
    data = answer.get_json()["data"]
    assert data["instance_source"] == "branch" and data["instance_project"] == pid
    plan = started[0]
    assert plan["branch"] == "feature-x" and plan["version"] == "20.0" and plan["stage"] == "development"
    assert plan["project"] == pid and plan["demo"] is True
    default = _book(client, headers, _request()["id"], demo_source="branch", project=pid, branch="feature-x",
                    start="2026-12-03T08:30:00Z")  # fmt: skip
    assert default.status_code == 200 and started[1]["version"] == projects.branch_version(
        projects.get(pid) or {}, "feature-x"
    )


def test_a_branch_demo_is_refused_on_a_locked_branch_in_production_or_without_the_project(
    app: Flask, admin: Any, started: list[dict[str, Any]]
) -> None:
    client, headers = admin
    pid = project("Acme/Locked", "main")  # its own project: the locks and closures set here stay out of the others
    projects.record_branch(pid, "feature-x", stage="development")
    projects.record_branch(pid, "feature-y", stage="development")
    projects.record_branch(pid, "feature-z", stage="development")
    clients.set_lock(pid, "feature-y", True, "client1", "freeze")
    request = _request()
    asked = {"demo_source": "branch", "project": pid}
    # a branch locked by its client is shut to the booker (access.project_shut): refused as every shut page is
    locked = _book(client, headers, request["id"], branch="feature-y", **asked)
    assert locked.status_code == 403 and "closed by its client" in locked.get_json()["detail"]
    # let through a closure, the branch is still held for new instances (access.held)
    clients.set_switch(pid, "feature-z", "closed", "client1")
    clients.set_allow(pid, ["admin1"], "client1")
    held = _book(client, headers, request["id"], branch="feature-z", **asked)
    assert held.status_code == 409 and "locked or closed" in held.get_json()["detail"]
    # an administrator's lock is not a shut-out: the refusal names the lock itself
    projects.change(
        pid, lambda p: {**p, "access": {**dict(p.get("access") or {}), "locks": {"feature-x": {"by": "admin1"}}}}
    )
    access.forget_restrictions()
    by_admin = _book(client, headers, request["id"], branch="feature-x", **asked)
    assert by_admin.status_code == 403 and "locked by" in by_admin.get_json()["detail"]
    production = _book(client, headers, request["id"], branch="main", **asked)
    assert production.status_code == 409 and "production" in production.get_json()["detail"]
    assert _book(client, headers, request["id"], branch="", **asked).status_code == 400
    assert _book(client, headers, request["id"], demo_source="branch", project="nope", branch="x").status_code == 404
    plain = projects.create_plain(name="Loose", odoo_version="19.0", user="admin1")
    assert (
        _book(client, headers, request["id"], demo_source="branch", project=plain["id"], branch="x").status_code == 404
    )
    assert started == [] and (demos.get(request["id"]) or {})["status"] == "new"


def test_a_shut_project_is_refused_and_not_offered(app: Flask, admin: Any, started: list[dict[str, Any]]) -> None:
    """A project the client closed is shut to the booker (projects/access.py project_shut): no demo instance from
    it, and the booking dialog does not offer it; opening it again lets the booking through."""
    client, headers = admin
    pid = project("Acme/Shut", "main")  # its own project: the closure set here stays out of the others
    projects.record_branch(pid, "feature-x", stage="development")
    offered = client.get("/api/v1/demo-requests").get_json()["meta"]["demo_sources"]["projects"]
    assert [p["id"] for p in offered if p["id"] == pid] == [pid]
    clients.set_switch(pid, None, "closed", "client1")
    offered = client.get("/api/v1/demo-requests").get_json()["meta"]["demo_sources"]["projects"]
    assert pid not in [p["id"] for p in offered]  # shut to the booker: not offered
    request = _request()
    refused = _book(client, headers, request["id"], demo_source="branch", project=pid, branch="feature-x")
    assert refused.status_code == 403 and "closed by its client" in refused.get_json()["detail"]
    assert started == [] and (demos.get(request["id"]) or {})["status"] == "new"  # a refused choice books nothing
    clients.set_switch(pid, None, "open", "client1")
    opened = _book(client, headers, request["id"], demo_source="branch", project=pid, branch="feature-x")
    assert opened.status_code == 200


def test_a_branch_needs_the_right_to_create_instances_there(app: Flask) -> None:
    pid = project("Acme/Retail", "main")
    projects.record_branch(pid, "feature-x", stage="development")
    viewer = {"name": person("viewer1", "viewer"), "role": "viewer"}
    with pytest.raises(demo_instance.DemoSourceError) as refused:
        demo_instance.check("branch", {"project": pid, "branch": "feature-x"}, viewer)
    assert refused.value.status in (403, 404)
    assert demo_instance.options_for(viewer)["projects"] == []
    admin_user = {"name": "admin1", "role": "admin"}
    assert demo_instance.check("branch", {"project": pid, "branch": "feature-x"}, admin_user)["branch"] == "feature-x"


def test_the_older_flag_still_means_a_product_and_the_unknown_is_refused(app: Flask, admin: Any) -> None:
    assert demo_instance.choice({"demo_instance": True}) == "product"
    assert demo_instance.choice({"demo_instance": False}) == "none" and demo_instance.choice({}) == "none"
    assert demo_instance.choice({"demo_source": "plain", "demo_instance": True}) == "plain"
    client, headers = admin
    assert _book(client, headers, _request()["id"], demo_source="moon").status_code == 400
