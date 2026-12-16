"""The audit log names the account an entry is about (core/audit.py "target"): role changes, disabling, enabling,
password and second-factor resets, deletions and invitations; the API lists it, filters and searches by it, and the
export has it in its last column. No password is ever written there."""

from __future__ import annotations

import csv
import io
import time
from typing import Any

import pytest
from flask.testing import FlaskClient

from sudoo import accounts
from sudoo.core import audit
from test_invitations import FakeMailer, _address, clean, install_mailbox  # noqa: F401

Client = tuple[FlaskClient, dict[str, str]]
PASSWORD = "lagoon-thistle-beacon-63"


@pytest.fixture
def mailbox(monkeypatch: pytest.MonkeyPatch) -> FakeMailer:
    return install_mailbox(monkeypatch)


def _person(role: str = "viewer") -> str:
    name = f"target{time.time_ns() % 10**9}"
    accounts.create(name, role, PASSWORD, must_change=False, first_name="Tala", email=f"{name}@example.com")
    return name


def _last(event: str) -> dict[str, Any]:
    found, _ = audit.search({"event": event}, limit=1)
    assert found, event
    return found[0]


def test_every_change_to_an_account_names_it(admin: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    import sudoo.web.v1.users as users

    monkeypatch.setattr(users, "_step_up", lambda *args: None)  # "Confirm it's you" is tested on its own
    client, headers = admin
    name = _person()

    assert client.patch(f"/api/v1/users/{name}", json={"role": "developer"}, headers=headers).status_code == 200
    changed = _last("account changed")
    assert changed["target"] == name and changed["user"] == "admin1"
    assert "Viewer to Developer" in changed["detail"]

    answer = client.post(f"/api/v1/users/{name}/disable", json={"reason": "on leave"}, headers=headers)
    assert answer.status_code == 200 and _last("account disabled")["target"] == name
    answer = client.post(f"/api/v1/users/{name}/enable", json={"reason": "back"}, headers=headers)
    assert answer.status_code == 200 and _last("account enabled")["target"] == name

    reset = client.post(f"/api/v1/users/{name}/password", json={}, headers=headers)
    assert reset.status_code == 200
    entry = _last("password reset")
    assert entry["target"] == name and reset.get_json()["data"]["password"] not in str(entry)
    assert client.delete(f"/api/v1/users/{name}/second-factors", headers=headers).status_code == 204
    assert _last("second factors removed")["target"] == name

    assert client.delete(f"/api/v1/users/{name}", headers=headers).status_code == 204
    assert _last("account deleted")["target"] == name


def test_invitations_name_the_invited_address(admin: Client, mailbox: FakeMailer) -> None:
    client, headers = admin
    email = _address()
    made = client.post("/api/v1/invitations", json={"email": email, "role": "client"}, headers=headers)
    assert made.status_code == 201 and _last("invitation sent")["target"] == email
    invitation_id = made.get_json()["data"]["id"]
    assert client.delete(f"/api/v1/invitations/{invitation_id}", headers=headers).status_code == 204
    assert _last("invitation revoked")["target"] == email


def test_the_api_lists_filters_searches_and_exports_the_account(admin: Client) -> None:
    client, _ = admin
    since = int(time.time()) - 1
    audit.record("admin1", "10.0.0.5", "target test", detail="someone: role", target="someone.else")
    audit.record("admin1", "10.0.0.5", "target test", detail="other: role", target="another.one")
    listed = client.get(f"/api/v1/audit?event=target+test&since={since}").get_json()["data"]
    assert {e["target"] for e in listed} == {"someone.else", "another.one"}
    only = client.get(f"/api/v1/audit?target=someone.else&since={since}").get_json()["data"]
    assert [e["target"] for e in only] == ["someone.else"]
    searched = client.get(f"/api/v1/audit?q=another.one&since={since}").get_json()["data"]
    assert [e["target"] for e in searched] == ["another.one"]
    exported = client.get(f"/api/v1/audit/export?format=csv&target=someone.else&since={since}")
    rows = list(csv.reader(io.StringIO(exported.get_data(as_text=True).lstrip("﻿"))))
    assert rows[0][-1] == "account" and rows[1][-1] == "someone.else"
