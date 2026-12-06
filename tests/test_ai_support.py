"""AI support tickets (ai_support/, web/v1/support_ai.py): off by default, needs a model and a key, the rights
support.ask and support.read and their API scopes, idempotency by external reference, every limit as a 429 with
Retry-After, the monthly cap (a ticket waits, it is not refused), the leads-first report, cancelling. Nothing here
calls a provider."""

from __future__ import annotations

import secrets
import time
from collections.abc import Iterator
from typing import Any

import pytest
from flask import Flask

from sales_support import client_of, person, project, signed_in, wipe
from sudoo import api_tokens, roles
from sudoo.ai_support import limits, tickets
from sudoo.config import live, settings
from sudoo.storage import storage
from test_api import Caller, _token

BASE = "/api/v1/support/tickets"
ON = {"ai_support_enabled": True, "ai_support_model": "a-model", "ai_support_api_key": "k-not-real",
      "ai_support_monthly_tokens": 1000000}  # fmt: skip


def _empty() -> None:
    wipe()
    for key in list(storage().all(tickets.COLLECTION)):
        storage().delete(tickets.COLLECTION, key)


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    _empty()
    live.change(dict.fromkeys(live.overrides()))
    yield
    live.change(dict.fromkeys(live.overrides()))
    _empty()


def _body(project_id: str, **more: Any) -> dict[str, Any]:
    return {"project": project_id, "branch": "main", "title": "Orders fail to open", "text": "Error 500.", **more}


def _caller(app: Flask, admin: Any, scope: str, user: str = "admin1") -> Caller:
    token, secret, _ = _token(admin, f"ai {secrets.token_hex(4)}", scope, user=user)
    return Caller(app.test_client(), token, secret)


def test_it_is_off_by_default_and_needs_a_model_and_a_key(app: Flask, admin: Any) -> None:
    client, headers = admin
    assert client.get(BASE).status_code == 404
    live.change({"ai_support_enabled": True})
    pid = project()
    assert client.post(BASE, json=_body(pid), headers=headers).status_code == 409
    assert "model" in tickets.not_ready()
    live.change({"ai_support_model": "a-model"})
    assert "key" in tickets.not_ready()
    live.change({"ai_support_api_key": "k-not-real"})
    assert tickets.not_ready() == ""
    assert settings.ai_support_provider == "anthropic" and settings.ai_support_full_report_to_asker is False


def test_the_key_is_a_secret_setting() -> None:
    from sudoo import config

    assert "ai_support_api_key" in config.SECRET
    assert not [n for n in config.Settings.model_fields if n.startswith("ai_support_") and "price" in n]


def test_a_person_asks_and_the_ticket_waits_when_no_monthly_cap_is_set(app: Flask, admin: Any) -> None:
    client, headers = admin
    live.change({**ON, "ai_support_monthly_tokens": 0})
    made = client.post(BASE, json=_body(project()), headers=headers)
    assert made.status_code == 202
    data = made.get_json()["data"]
    assert data["status"] == "waiting" and data["reason"] == "cap_not_set" and data["source"] == "web"
    assert data["estimate"]["price"] is None and data["estimate"]["max_tool_calls"] == 60
    live.change({"ai_support_monthly_tokens": 1000})
    second = client.post(BASE, json=_body(project(), title="Another"), headers=headers).get_json()["data"]
    assert second["status"] == "queued" and second["reason"] is None


def test_rights_by_role_and_scope(app: Flask) -> None:
    assert {"support.ask", "support.read"} <= roles.permissions("maintainer")
    assert {"support.ask", "support.read"} <= roles.permissions("developer")  # developers ask too (owner)
    assert "support.read" not in roles.permissions("viewer") and not roles.permissions("client") & {"support.ask"}
    assert roles.TOKEN_ROLES[roles.SUPPORT_READ_APP].permissions == {"support.read"}
    assert {"support.ask", "support.read"} <= set(api_tokens.SCOPES)


def test_a_viewer_and_a_client_cannot_use_it(app: Flask) -> None:
    live.change(ON)
    pid = project()
    viewer, headers = signed_in(app, person("ai-viewer", "viewer"))
    assert viewer.post(BASE, json=_body(pid), headers=headers).status_code == 403
    assert viewer.get(BASE).status_code == 403
    head = client_of(pid, "ai-client")
    client, client_headers = signed_in(app, head)
    assert client.get(BASE).status_code == 403


def test_the_ask_token_asks_and_reads_only_its_own_and_cannot_call_anything_else(app: Flask, admin: Any) -> None:
    live.change(ON)
    pid = project()
    asker = _caller(app, admin, "support.ask")
    made = asker.call("POST", BASE, _body(pid, external_reference="ODOO-1"))
    assert made.status_code == 202 and made.get_json()["data"]["source"] == "api"
    ticket_id = made.get_json()["data"]["id"]
    assert asker.call("GET", f"{BASE}/{ticket_id}").status_code == 200
    assert asker.call("GET", f"{BASE}?external_reference=ODOO-1").get_json()["meta"]["total"] == 1
    assert asker.call("GET", "/api/v1/instances").status_code == 403
    assert asker.call("GET", "/api/v1/projects").status_code == 403
    other = tickets.create({"name": "admin1", "role": "super_admin"}, _body(pid, title="Mine"), "web")[0]
    assert asker.call("GET", f"{BASE}/{other['id']}").status_code == 404  # not asked by this token
    assert asker.call("GET", BASE).get_json()["meta"]["total"] == 1


def test_the_read_token_reads_and_cannot_ask_or_cancel(app: Flask, admin: Any) -> None:
    live.change(ON)
    pid = project()
    reader = _caller(app, admin, "support.read")
    mine = tickets.create({"name": "admin1", "role": "super_admin"}, _body(pid), "web")[0]
    assert reader.call("GET", f"{BASE}/{mine['id']}").status_code == 200
    assert reader.call("POST", BASE, _body(pid)).status_code == 403
    assert reader.call("POST", f"{BASE}/{mine['id']}/cancel", {}).status_code == 403


def _owned_token(owner: str, scope: str) -> Caller:
    """A token made for `owner` directly: its rights are its scope's role limited by the owner's role."""
    token, secret = api_tokens.create(f"ai {secrets.token_hex(4)}", scope, owner)
    from flask import current_app

    return Caller(current_app.test_client(), token, secret)


def test_a_token_whose_owner_lacks_the_right_is_refused(app: Flask) -> None:
    live.change(ON)
    pid = project()
    person("ai-dev", "viewer")  # viewers may neither ask nor read
    with app.app_context():
        caller = _owned_token("ai-dev", "support.ask")
        assert caller.call("POST", BASE, _body(pid)).status_code == 403


def test_the_same_reference_with_the_same_content_is_one_ticket(app: Flask, admin: Any) -> None:
    live.change(ON)
    pid = project()
    asker = _caller(app, admin, "support.ask")
    first = asker.call("POST", BASE, _body(pid, external_reference="R-1"))
    again = asker.call("POST", BASE, _body(pid, external_reference="R-1"))
    assert first.status_code == 202 and again.status_code == 200
    assert first.get_json()["data"]["id"] == again.get_json()["data"]["id"]
    clash = asker.call("POST", BASE, _body(pid, external_reference="R-1", text="Different"))
    assert clash.status_code == 409 and first.get_json()["data"]["id"] in clash.get_json()["detail"]
    assert len(tickets.all_tickets()) == 1
    assert asker.call("POST", f"{BASE}/{first.get_json()['data']['id']}/cancel", {}).status_code == 200
    assert asker.call("POST", BASE, _body(pid, external_reference="R-1")).status_code == 200  # a retry never reopens


def test_bad_input_and_unknown_branches(app: Flask, admin: Any) -> None:
    client, headers = admin
    live.change(ON)
    pid = project()
    for wrong in (_body(pid, language="fr"), _body(pid, external_reference="has space"), {**_body(pid), "title": ""},
                  {**_body(pid), "branch": "nope"}, {**_body("missing")}):  # fmt: skip
        assert client.post(BASE, json=wrong, headers=headers).status_code in (400, 404)


def test_every_limit_is_a_429_with_retry_after_and_a_code(app: Flask, admin: Any) -> None:
    live.change({**ON, "ai_support_token_per_hour": 2})
    pid = project()
    asker = _caller(app, admin, "support.ask")
    for n in range(2):
        assert asker.call("POST", BASE, _body(pid, title=f"T{n}")).status_code == 202
    refused = asker.call("POST", BASE, _body(pid, title="T3"))
    body = refused.get_json()
    assert refused.status_code == 429 and body["code"] == "token_hour" and body["limit"] == 2 and body["used"] == 2
    assert int(refused.headers["Retry-After"]) == body["retry_after"] and 0 < body["retry_after"] <= 3600
    assert len(tickets.all_tickets()) == 2  # a refused ticket is not created


def test_the_limit_rules_in_isolation() -> None:
    now = 1_000_000.0
    live.change({"ai_support_company_per_hour": 2, "ai_support_group_per_hour": 0, "ai_support_token_per_hour": 0,
                 "ai_support_company_per_day": 0, "ai_support_person_per_hour": 0, "ai_support_person_per_day": 0,
                 "ai_support_token_per_day": 0, "ai_support_group_per_day": 0})  # fmt: skip
    old = [{"created_at": now - 3000, "status": "found"}, {"created_at": now - 100, "status": "found"}]
    refusal = limits.check({"source": "web"}, old, now)
    assert refusal and refusal.code == "company_hour" and refusal.retry_after == 601
    assert limits.check({"source": "web"}, old, now + 700) is None  # the older one has left the hour
    live.change({"ai_support_company_per_hour": 0, "ai_support_group_running": 1})
    busy = [{"external_group": "team-a", "status": "running", "created_at": now}]
    assert limits.check({"external_group": "team-a"}, busy, now).code == "concurrent"  # type: ignore[union-attr]
    assert limits.check({"external_group": "team-b"}, busy, now) is None
    done = [{"external_group": "team-a", "status": "found", "created_at": now}]
    assert limits.check({"external_group": "team-a"}, done, now) is None


def test_cancelled_tickets_still_count_in_the_window(app: Flask, admin: Any) -> None:
    client, headers = admin
    live.change({**ON, "ai_support_person_per_hour": 1})
    pid = project()
    first = client.post(BASE, json=_body(pid), headers=headers).get_json()["data"]
    assert (
        client.post(f"{BASE}/{first['id']}/cancel", json={}, headers=headers).get_json()["data"]["status"] == "stopped"
    )
    assert client.post(BASE, json=_body(pid, title="Again"), headers=headers).status_code == 429


def test_the_monthly_cap_makes_a_ticket_wait_when_used_up() -> None:
    live.change({"ai_support_monthly_tokens": 100})
    now = time.time()
    used = [{"created_at": now, "usage": {"input_tokens": 60, "output_tokens": 40}}]
    last_month = [{"created_at": limits.month_start(now) - 5, "usage": {"input_tokens": 999, "output_tokens": 0}}]
    assert limits.monthly_state(used)["why"] == "cap_reached"
    assert limits.monthly_state(last_month)["waits"] is False


def test_the_report_goes_to_leads_first(app: Flask, admin: Any) -> None:
    live.change(ON)
    pid = project()
    person("ai-maint", "maintainer")  # may ask, does not manage the project's access: not a lead
    with app.app_context():
        asker = _owned_token("ai-maint", "support.ask")
        ticket_id = asker.call("POST", BASE, _body(pid)).get_json()["data"]["id"]
        tickets.finish(ticket_id, "found", "", "The total is rounded twice.", "Details: in sale.py line 40.")
        summary = asker.call("GET", f"{BASE}/{ticket_id}/report").get_json()["data"]
        assert summary["full"] is False and summary["details"] is None and "rounded" in summary["summary"]
        assert asker.call("GET", f"{BASE}/{ticket_id}").get_json()["data"]["summary"].startswith("The total")
        live.change({"ai_support_full_report_to_asker": True})
        assert asker.call("GET", f"{BASE}/{ticket_id}/report").get_json()["data"]["full"] is True
        live.change({"ai_support_full_report_to_asker": False})
    client, _ = admin  # admin1 manages the project's access: a lead
    full = client.get(f"{BASE}/{ticket_id}/report").get_json()["data"]
    assert full["full"] is True and "sale.py" in full["details"]
    # a developer who can see the branch reads the summary only
    dev, _ = signed_in(app, person("ai-dev2", "developer"))
    assert dev.get(f"{BASE}/{ticket_id}/report").get_json()["data"]["details"] is None


def test_the_timeline_pages_with_a_cursor(app: Flask, admin: Any) -> None:
    client, headers = admin
    live.change(ON)
    ticket_id = client.post(BASE, json=_body(project()), headers=headers).get_json()["data"]["id"]
    tickets.note(ticket_id, "step", "Read the log.")
    first = client.get(f"{BASE}/{ticket_id}/timeline").get_json()
    assert [e["kind"] for e in first["data"]] == ["created", "step"] and first["meta"]["cursor"] == 2
    tickets.note(ticket_id, "step", "Read the model.")
    later = client.get(f"{BASE}/{ticket_id}/timeline?after=2").get_json()
    assert [e["text"] for e in later["data"]] == ["Read the model."] and later["meta"]["cursor"] == 3


def test_a_shut_project_is_a_403_like_for_a_person(app: Flask, monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo.projects import clients

    monkeypatch.setattr(settings, "closed_projects_shut", True)
    monkeypatch.setattr(settings, "closed_shut_super_admin", False)
    live.change(ON)
    pid = project("Acme/Shut")
    head = client_of(pid, "ai-shut-client")
    clients.set_switch(pid, None, "closed", head)
    try:
        maintainer, headers = signed_in(app, person("ai-maint2", "maintainer"))
        refused = maintainer.post(BASE, json=_body(pid), headers=headers)
        assert refused.status_code == 403 and "closed by its client" in refused.get_json()["detail"]
    finally:  # the shut project and its client must not reach the tests that run later
        from sudoo import accounts, projects
        from sudoo.projects import access

        storage().delete(projects.COLLECTION, pid)
        accounts.delete(head)
        access.forget_restrictions()
