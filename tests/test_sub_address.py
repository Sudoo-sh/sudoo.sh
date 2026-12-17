"""Sub-addressed e-mail addresses (sub_address.py): name+tag@example.com reaches the inbox of name@example.com.
SUB_ADDRESS_POLICY decides what the panel does with them: allow (as before), flag (the account is marked, audit-logged
and the super admins told) or refuse (422, audit-logged), for SUB_ADDRESS_DOMAINS only (empty: every domain). The
normalised address is only compared: the address as typed is kept and receives the mail."""

from __future__ import annotations

import time
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient

from sudoo import access_requests, accounts, sub_address
from sudoo.config import live, settings
from sudoo.core import audit
from test_invitations import FakeMailer, clean, install_mailbox  # noqa: F401

Client = tuple[FlaskClient, dict[str, str]]
PASSWORD = "tidal-amber-orchard-58"


@pytest.fixture
def mailbox(monkeypatch: pytest.MonkeyPatch) -> FakeMailer:
    fake = install_mailbox(monkeypatch)
    import sudoo.web.v1.access_requests as requests_api

    monkeypatch.setattr(requests_api, "mailer", lambda: fake)
    monkeypatch.setattr(requests_api, "_spawn", lambda fn: fn())
    monkeypatch.setattr(sub_address, "_spawn", lambda fn: fn())  # the super admins' mail goes out at once
    return fake


def _local() -> str:
    return f"sub{time.time_ns() % 10**10}"


def _last(event: str) -> dict[str, Any]:
    found, _ = audit.search({"event": event}, limit=1)
    assert found, event
    return found[0]


def _accept(app: Flask, token: str) -> FlaskClient:
    client = app.test_client()
    answer = client.post(
        "/api/v1/invitation/accept",
        json={"token": token, "password": PASSWORD, "first_name": "Huda", "last_name": "Ali"},
        headers={"Origin": "http://localhost"},
    )
    assert answer.status_code == 201, answer.get_json()
    return client


# ---------------------------------------------------------------- the helper


def test_normalise_lowercases_and_drops_the_tag() -> None:
    assert sub_address.normalise("Mrash+Admin2@Example.COM") == "mrash@example.com"
    assert sub_address.normalise("mrash@example.com") == "mrash@example.com"
    assert sub_address.normalise("mrash+a+b@example.com") == "mrash@example.com"
    assert sub_address.normalise("+tag@example.com") == "+tag@example.com"  # nothing before the tag: kept
    assert sub_address.normalise("jane-doe@example.com") == "jane-doe@example.com"  # only + by default


def test_other_separators_are_a_setting() -> None:
    live.change({"sub_address_separators": "+-"})
    assert sub_address.normalise("jane-doe@example.com") == "jane@example.com"
    assert sub_address.normalise("jane+doe@example.com") == "jane@example.com"


def test_allow_is_the_default_and_judges_nothing() -> None:
    assert settings.sub_address_policy == "allow"
    assert sub_address.judge("mrash+admin2@example.com") is None


def test_the_domains_limit_where_the_policy_applies() -> None:
    live.change({"sub_address_policy": "refuse", "sub_address_domains": "corp.example, Other.Example"})
    assert sub_address.judge("mrash+x@example.com") is None
    verdict = sub_address.judge("mrash+x@other.example")
    assert verdict is not None and verdict.action == "refuse" and verdict.code == "sub_address_tag"
    assert verdict.base == "mrash@other.example"


def test_the_setting_refuses_unknown_values(admin: Client) -> None:
    client, headers = admin
    answer = client.patch("/api/v1/settings", json={"sub_address_policy": "sometimes"}, headers=headers)
    assert answer.status_code == 400
    answer = client.patch("/api/v1/settings", json={"sub_address_separators": "+x"}, headers=headers)
    assert answer.status_code == 400
    answer = client.patch("/api/v1/settings", json={"sub_address_policy": "flag"}, headers=headers)
    assert answer.status_code == 200 and settings.sub_address_policy == "flag"


# ---------------------------------------------------------------- refuse


def test_refuse_an_invitation_to_a_tagged_address(admin: Client, mailbox: FakeMailer) -> None:
    live.change({"sub_address_policy": "refuse"})
    client, headers = admin
    email = f"{_local()}+client@example.com"
    answer = client.post("/api/v1/invitations", json={"email": email, "role": "developer"}, headers=headers)
    assert answer.status_code == 422
    body = answer.get_json()
    assert body["code"] == "sub_address_tag" and body["base"] == sub_address.normalise(email)
    assert "+" in body["detail"]
    assert not mailbox.sent
    entry = _last("refused: sub-addressed e-mail")
    assert entry["target"] == email and entry["ok"] is False and "invitation" in entry["detail"]


def test_refuse_an_address_that_shares_an_inbox_both_ways(admin: Client, mailbox: FakeMailer) -> None:
    client, headers = admin
    local = _local()
    accounts.create(local + "x", "viewer", PASSWORD, must_change=False, email=f"{local}+old@example.com")
    accounts.create(local + "y", "viewer", PASSWORD, must_change=False, email=f"{local}2@example.com")
    live.change({"sub_address_policy": "refuse"})
    plain = client.post("/api/v1/invitations", json={"email": f"{local}@example.com", "role": "viewer"},
                        headers=headers)  # fmt: skip
    assert plain.status_code == 422 and plain.get_json()["code"] == "sub_address_shared"
    tagged = client.post("/api/v1/invitations", json={"email": f"{local}2+x@example.com", "role": "viewer"},
                         headers=headers)  # fmt: skip
    assert tagged.status_code == 422
    other = client.post("/api/v1/invitations", json={"email": f"{local}3@example.com", "role": "viewer"},
                        headers=headers)  # fmt: skip
    assert other.status_code == 201, other.get_json()


def test_refuse_an_e_mail_change_by_an_administrator(admin: Client) -> None:
    client, headers = admin
    name = _local()
    accounts.create(name, "viewer", PASSWORD, must_change=False, email=f"{name}@example.com")
    live.change({"sub_address_policy": "refuse"})
    answer = client.patch(f"/api/v1/users/{name}", json={"email": f"{name}+new@example.com"}, headers=headers)
    assert answer.status_code == 422 and answer.get_json()["code"] == "sub_address_tag"
    assert accounts.get(name)["email"] == f"{name}@example.com"  # type: ignore[index]
    assert _last("refused: sub-addressed e-mail")["target"] == name


def test_refuse_an_own_e_mail_change(app: Flask) -> None:
    from conftest import sign_in

    name = _local()
    accounts.create(name, "viewer", PASSWORD, must_change=False, email=f"{name}@example.com")
    client, headers = sign_in(app, name, PASSWORD)
    live.change({"sub_address_policy": "refuse"})
    answer = client.patch("/api/v1/account", json={"email": f"{name}+me@example.com"}, headers=headers)
    assert answer.status_code == 422 and answer.get_json()["code"] == "sub_address_tag"


def test_refuse_an_access_request_and_its_approval(app: Flask, admin: Client, mailbox: FakeMailer) -> None:
    live.change({"access_request_domains": "corp.example", "sub_address_policy": "refuse"})
    asked = app.test_client().post(
        "/api/v1/access-requests",
        json={"email": f"{_local()}+x@corp.example", "first_name": "Huda", "last_name": "Ali"},
        headers={"Origin": "http://localhost"},
    )
    assert asked.status_code == 422 and asked.get_json()["code"] == "sub_address_tag"
    assert not mailbox.sent
    # an approval of a request made before the policy changed is refused too
    live.change({"sub_address_policy": "allow"})
    email = f"{_local()}+y@corp.example"
    made = access_requests.submit(email, "Huda", "Ali", "10.0.0.1")
    assert made is not None
    access_requests.confirm(f"{made[0]}.{made[1]}")
    live.change({"sub_address_policy": "refuse"})
    client, headers = admin
    answer = client.post(f"/api/v1/access-requests/{made[0]}/approve", json={"role": "viewer"}, headers=headers)
    assert answer.status_code == 422


# ---------------------------------------------------------------- flag


def test_flag_marks_the_account_tells_the_super_admins_and_audits(
    app: Flask, admin: Client, mailbox: FakeMailer
) -> None:
    live.change({"sub_address_policy": "flag"})
    client, headers = admin
    local = _local()
    email = f"{local}+Dev@example.com"
    answer = client.post("/api/v1/invitations", json={"email": email, "role": "developer"}, headers=headers)
    assert answer.status_code == 201, answer.get_json()
    _accept(app, mailbox.link())
    name = accounts.find(email)
    assert name is not None
    account = accounts.get(name) or {}
    assert account["email"] == email  # kept as typed
    assert account["sub_address_of"] == f"{local}@example.com"
    listed = {u["name"]: u for u in client.get("/api/v1/users").get_json()["data"]}
    assert listed[name]["sub_address_of"] == f"{local}@example.com" and listed[name]["sub_address"] is True
    entry = _last("account flagged as a sub-address")
    assert entry["target"] == name and f"{local}@example.com" in entry["detail"]
    told = [m for m in mailbox.sent if "sub-address" in m["subject"].lower()]
    assert [m["to"] for m in told] == ["ada@example.com"]  # the super admin, admin1


def test_allow_marks_nothing_but_the_list_still_shows_sub_addresses(admin: Client) -> None:
    client, headers = admin
    name = _local()
    accounts.create(name, "viewer", PASSWORD, must_change=False, email=f"{name}+a@example.com")
    found = {u["name"]: u for u in client.get("/api/v1/users").get_json()["data"]}[name]
    assert found["sub_address_of"] is None and found["sub_address"] is True
    assert "sub_address_of" not in (accounts.get(name) or {})


def test_existing_accounts_are_not_changed_when_the_policy_changes(admin: Client) -> None:
    client, headers = admin
    name = _local()
    accounts.create(name, "viewer", PASSWORD, must_change=False, email=f"{name}+a@example.com")
    live.change({"sub_address_policy": "refuse"})
    assert accounts.get(name)["email"] == f"{name}+a@example.com"  # type: ignore[index]
    assert not accounts.is_disabled(accounts.get(name))
    answer = client.patch(f"/api/v1/users/{name}", json={"first_name": "Tala"}, headers=headers)
    assert answer.status_code == 200  # other changes to it still work


# ---------------------------------------------------------------- GitHub sign-ups


def test_a_github_sign_up_follows_the_policy(mailbox: FakeMailer) -> None:
    from sudoo.auth import github

    local = _local()
    person = github.GitHubUser(id=int(local[3:]), login=local, name="Huda Ali", email=f"{local}+gh@example.com",
                               orgs=("acme",))  # fmt: skip
    live.change({"sub_address_policy": "refuse"})
    with pytest.raises(github.GitHubSignInError) as refused:
        github._from_organisation(person)
    assert refused.value.status == 422 and accounts.find(person.email or "") is None
    assert _last("refused: sub-addressed e-mail")["detail"].startswith("GitHub sign-up")
    live.change({"sub_address_policy": "flag"})
    name = github._from_organisation(person)
    assert (accounts.get(name) or {})["sub_address_of"] == f"{local}@example.com"
    assert _last("account flagged as a sub-address")["target"] == name
