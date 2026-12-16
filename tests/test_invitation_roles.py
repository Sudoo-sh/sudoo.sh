"""The role an invitation gives (invitations.py, web/v1/invitations.py, web/v1/access_requests.py): an invited client
becomes a client and reaches only its own projects; an invitation that names client projects with a staff role, or
no known role, gives nothing when it is accepted; an unknown role is never read as one that sees every project."""

from __future__ import annotations

import time
from collections.abc import Iterator
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient

from sudoo import access_requests, accounts, invitations, projects, roles
from sudoo.core import audit
from sudoo.projects import access, clients
from sudoo.storage import storage
from test_invitations import (  # noqa: F401
    ORIGIN,
    PASSWORD,
    FakeMailer,
    _accept,
    _address,
    _invite,
    clean,
    install_mailbox,
)

Client = tuple[FlaskClient, dict[str, str]]


@pytest.fixture
def mailbox(monkeypatch: pytest.MonkeyPatch) -> FakeMailer:
    return install_mailbox(monkeypatch)


@pytest.fixture
def two_projects() -> Iterator[tuple[str, str]]:
    own = projects.create(repository="Acme/Invited", odoo_version="18.0", edition="community", origin="linked",
                          user="t")  # fmt: skip
    other = projects.create(repository="Acme/Elsewhere", odoo_version="18.0", edition="community", origin="linked",
                            user="t")  # fmt: skip
    access.forget_restrictions()
    yield str(own["id"]), str(other["id"])
    projects.remove(own["id"])
    projects.remove(other["id"])
    access.forget_restrictions()


def _stored(invitation_id: str) -> dict[str, Any]:
    return dict(storage().get(invitations.INVITATIONS, invitation_id) or {})


def _accepted(app: Flask, token: str) -> tuple[FlaskClient, dict[str, Any]]:
    """Accept the invitation; the browser that accepted is signed in as the new account."""
    client = app.test_client()
    answer = client.post("/api/v1/invitation/accept",
                         json={"token": token, "password": PASSWORD, "first_name": "Huda", "last_name": "Ali"},
                         headers=ORIGIN)  # fmt: skip
    assert answer.status_code == 201, answer.get_json()
    return client, answer.get_json()["data"]


def test_a_client_invited_from_the_accounts_page_is_a_client_and_sees_no_staff_list(
    app: Flask, admin: Client, mailbox: FakeMailer, two_projects: tuple[str, str]
) -> None:
    email = _address()
    made = _invite(admin, email, role="client")
    assert made["role"] == "client" and _stored(str(made["id"]))["role"] == "client"
    client, me = _accepted(app, mailbox.link())
    assert me["role"] == "client"
    name = accounts.find(email)
    assert name and (accounts.get(name) or {})["role"] == "client"
    who = {"name": name, "role": "client"}
    assert not any(access.sees_project(who, p) for p in projects.all_projects())
    for path in ("/api/v1/projects", "/api/v1/instances", "/api/v1/users"):
        assert client.get(path).status_code == 403, path
    assert client.get("/api/v1/client/projects").get_json()["data"] == []


def test_a_client_invited_to_a_project_reaches_that_project_only(
    app: Flask, admin: Client, mailbox: FakeMailer, two_projects: tuple[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    import sudoo.web.v1.clients as clients_api
    from sudoo import premium

    monkeypatch.setattr(premium, "loaded", lambda package_id: package_id == "teams")
    monkeypatch.setattr(clients_api, "mailer", lambda: mailbox)
    own, other = two_projects
    email = _address()
    answer = admin[0].post(f"/api/v1/projects/{own}/clients", json={"email": email}, headers=admin[1])
    assert answer.status_code == 201, answer.get_json()
    assert _stored(answer.get_json()["data"]["invitation"])["role"] == "client"
    client, me = _accepted(app, mailbox.link())
    assert me["role"] == "client"
    name = accounts.find(email)
    assert name and [p["id"] for p in clients.projects_of(name)] == [own]
    assert [p["id"] for p in client.get("/api/v1/client/projects").get_json()["data"]] == [own]
    assert client.get(f"/api/v1/client/projects/{other}").status_code == 404
    assert client.get("/api/v1/projects").status_code == 403


def test_an_access_request_approved_as_client_makes_a_client(app: Flask, admin: Client, mailbox: FakeMailer) -> None:
    email = _address()
    request_id = "rq" + str(time.time_ns())[-8:]
    storage().put(access_requests.COLLECTION, request_id, {"email": email, "status": "pending",
                                                          "created": time.time(), "confirmed": time.time()})  # fmt: skip
    answer = admin[0].post(f"/api/v1/access-requests/{request_id}/approve", json={"role": "client"}, headers=admin[1])
    assert answer.status_code == 200, answer.get_json()
    pending = invitations.pending_for(email)
    assert pending and _stored(pending)["role"] == "client"
    status, body = _accept(app, mailbox.link())
    assert status == 201 and body["data"]["role"] == "client"
    storage().delete(access_requests.COLLECTION, request_id)


def test_an_invitation_naming_client_projects_with_a_staff_role_gives_nothing(
    app: Flask, admin: Client, mailbox: FakeMailer, two_projects: tuple[str, str]
) -> None:
    own, _ = two_projects
    email = _address()
    made = _invite(admin, email, role="viewer")
    token = mailbox.link()
    # an invitation saved wrongly: a client's projects, but the role of staff that sees every project
    entry = {"id": own, "backups": False, "shell": False}
    storage().change(invitations.INVITATIONS, str(made["id"]), lambda found: {**(found or {}), "projects": [entry]})
    assert invitations.add_project(str(made["id"]), entry) is None  # never added to a staff invitation
    status, body = _accept(app, token)
    assert status == 410, body
    assert accounts.find(email) is None
    assert invitations.get(str(made["id"])) is not None  # still listed: an administrator revokes it and invites again
    refused = audit.latest(5)
    assert any(e["event"].startswith("invitation refused") and e.get("target") == email for e in refused)


def test_an_invitation_without_a_known_role_gives_nothing(app: Flask, admin: Client, mailbox: FakeMailer) -> None:
    email = _address()
    made = _invite(admin, email, role="developer")
    token = mailbox.link()
    for role in ("owner", ""):
        storage().change(invitations.INVITATIONS, str(made["id"]), lambda found, r=role: {**(found or {}), "role": r})
        assert app.test_client().post("/api/v1/invitation", json={"token": token}, headers=ORIGIN).status_code == 410
        status, _ = _accept(app, token)
        assert status == 410 and accounts.find(email) is None
    again = admin[0].post(f"/api/v1/invitations/{made['id']}/resend", headers=admin[1])
    assert again.status_code == 400 and "Revoke" in again.get_json()["detail"]


def test_an_unknown_role_is_read_as_the_role_without_rights() -> None:
    assert roles.normalize("owner") == "member" and roles.normalize("") == "member"
    assert roles.permissions(roles.normalize("owner")) == frozenset()
    assert roles.normalize("client") == "client" and roles.normalize("viewer") == "viewer"


def test_the_github_login_typed_in_an_invitation_is_kept(admin: Client, mailbox: FakeMailer) -> None:
    client, headers = admin
    email = _address()
    answer = client.post("/api/v1/invitations", json={"email": email, "role": "client", "github_login": "@octo-client"},
                         headers=headers)  # fmt: skip
    assert answer.status_code == 201, answer.get_json()
    assert answer.get_json()["data"]["github_login"] == "octo-client"
    assert _stored(answer.get_json()["data"]["id"])["github_login"] == "octo-client"


def test_client_projects_go_with_the_client_role_only() -> None:
    with pytest.raises(ValueError, match="client"):
        invitations.create(_address(), "viewer", "admin1", projects=[{"id": "acme"}])
