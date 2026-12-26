"""E-mails about a change of an account's panel role (role_notices.py, ROLE_CHANGE_EMAILS): raised or lowered, in
the person's language, what they gained or lost, the sign-out, and that a failing mail server never stops the change."""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient
from tests.credential_helpers import ADMIN_PASSWORD

import sudoo.mail
from sudoo import accounts, role_notices, roles
from sudoo.config import settings
from sudoo.core import audit

PASSWORD = "harbour-fennel-quartz-58"
ORIGIN = {"Origin": "http://localhost"}
Client = tuple[FlaskClient, dict[str, str]]


def sign_in(app: Flask, name: str, password: str) -> tuple[FlaskClient, dict[str, str]]:
    """A client signed in through the API, and the headers a change needs (as tests/conftest.py does)."""
    client = app.test_client()
    answer = client.post("/api/v1/session", json={"username": name, "password": password}, headers=ORIGIN)
    assert answer.status_code == 201, answer.get_json()
    return client, {**ORIGIN, "X-CSRF-Token": answer.get_json()["data"]["csrf_token"]}


class Mailbox:
    ready = True

    def __init__(self) -> None:
        self.sent: list[dict[str, str]] = []

    def send(self, to: str, subject: str, text: str, html: str | None = None) -> None:
        self.sent.append({"to": to, "subject": subject, "text": text, "html": html or ""})


class Broken(Mailbox):
    def send(self, to: str, subject: str, text: str, html: str | None = None) -> None:
        raise sudoo.mail.MailError("the mail server is down")


class Now(threading.Thread):  # the e-mail is sent in a thread: run it at once
    def start(self) -> None:
        self.run()


@pytest.fixture
def mailbox(monkeypatch: pytest.MonkeyPatch) -> Mailbox:
    box = Mailbox()
    monkeypatch.setattr(sudoo.mail, "mailer", lambda: box)
    monkeypatch.setattr(role_notices.threading, "Thread", Now)
    monkeypatch.setattr(settings, "role_change_emails", True)
    return box


@pytest.fixture
def made() -> Iterator[list[str]]:
    names: list[str] = []
    yield names
    for name in names:
        if accounts.get(name):
            accounts.update(name, role="viewer")
            accounts.delete(name)


def _account(made: list[str], role: str, **fields: Any) -> str:
    name = f"rc{time.time_ns() % 10**9}"
    fields.setdefault("email", f"{name}@example.com")
    accounts.create(name, role, PASSWORD, must_change=False, first_name="Omar", **fields)
    made.append(name)
    return name


def _change(admin: Client, name: str, role: str) -> Any:
    client, headers = admin
    answer = client.patch(f"/api/v1/users/{name}", json={"role": role}, headers=headers)
    if answer.status_code == 403 and answer.get_json().get("code") == "confirm_required":  # as the web app does
        assert answer.get_json()["methods"] == ["password"]  # this administrator has no second factor
        proof = {"method": "password", "password": ADMIN_PASSWORD}
        assert client.post("/api/v1/session/confirm", json=proof, headers=headers).status_code == 200
        answer = client.patch(f"/api/v1/users/{name}", json={"role": role}, headers=headers)
    assert answer.status_code == 200, answer.get_json()
    return answer.get_json()["data"]


def _mine(box: Mailbox, name: str) -> list[dict[str, str]]:
    return [m for m in box.sent if m["to"] == f"{name}@example.com"]


def test_an_admin_made_super_admin_is_told_and_signs_in_again(
    app: Flask, admin: Client, mailbox: Mailbox, made: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "super_admin_requires_authenticator", True)  # its default (tests turn it off)
    name = _account(made, "admin")
    theirs, _ = sign_in(app, name, PASSWORD)
    mailbox.sent.clear()  # the sign-in notice

    assert _change(admin, name, "super_admin")["role"] == "super_admin"

    [mail] = _mine(mailbox, name)
    assert mail["subject"] == "You are now Super admin on Sudoo.sh"
    text = mail["text"]
    assert "Your role on the panel changed from Administrator to" in text and "Super admin" in text
    assert "What you can now do" in text and "What you can no longer do" not in text
    for gained in ("Change the panel's settings and restart it", "Update the panel", "Set up off-site copies"):
        assert gained in text
    assert "You were signed out" in text
    assert "set up an authenticator app" in text
    assert "Contact your administrator" in text
    assert "Ada" in text  # who changed it (admin1's first name)
    assert any(e.get("event") == "role e-mail sent" and name in str(e.get("user")) for e in audit.latest(20))

    # the old session ended; the next sign-in is a super admin who must set up the authenticator app first
    assert theirs.get("/api/v1/session").status_code == 401
    again, _ = sign_in(app, name, PASSWORD)
    me = again.get("/api/v1/session").get_json()["data"]
    assert me["role"] == "super_admin" and me["must_set_up_authenticator"] is True


def test_a_super_admin_made_admin_is_told_what_they_lost(admin: Client, mailbox: Mailbox, made: list[str]) -> None:
    name = _account(made, "super_admin")
    _change(admin, name, "admin")
    [mail] = _mine(mailbox, name)
    assert mail["subject"] == "Your role on Sudoo.sh is now Administrator"
    assert "What you can no longer do" in mail["text"] and "What you can now do" not in mail["text"]
    assert "Change the panel's settings and restart it" in mail["text"]
    assert "authenticator" not in mail["text"]


@pytest.mark.parametrize(
    ("before", "after", "subject"),
    [
        ("maintainer", "viewer", "Your role on Sudoo.sh is now Viewer"),
        ("viewer", "developer", "You are now Developer on Sudoo.sh"),
        ("admin", "maintainer", "Your role on Sudoo.sh is now Maintainer"),
    ],
)
def test_every_direction_between_roles(
    admin: Client, mailbox: Mailbox, made: list[str], before: str, after: str, subject: str
) -> None:
    name = _account(made, before)
    _change(admin, name, after)
    assert [m["subject"] for m in _mine(mailbox, name)] == [subject]


def test_arabic_accounts_get_it_in_arabic(admin: Client, mailbox: Mailbox, made: list[str]) -> None:
    name = _account(made, "admin", **{accounts.LANGUAGE_FIELD: "ar"})
    _change(admin, name, "super_admin")
    [mail] = _mine(mailbox, name)
    assert mail["subject"] == "أصبحت الآن مسؤول أعلى في Sudoo.sh"
    assert "ما يمكنك فعله الآن" in mail["text"] and "تغيير إعدادات اللوحة وإعادة تشغيلها" in mail["text"]
    assert 'dir="rtl"' in mail["html"] or "rtl" in mail["html"]


def test_nothing_is_sent_when_off_without_address_or_without_mail(
    admin: Client, mailbox: Mailbox, made: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "role_change_emails", False)
    first = _account(made, "admin")
    _change(admin, first, "maintainer")
    monkeypatch.setattr(settings, "role_change_emails", True)
    second = _account(made, "admin", email=None)
    _change(admin, second, "maintainer")
    mailbox.ready = False
    third = _account(made, "admin")
    _change(admin, third, "maintainer")
    assert mailbox.sent == []
    # a change of the profile alone sends nothing either
    mailbox.ready = True
    client, headers = admin
    assert client.patch(f"/api/v1/users/{third}", json={"first_name": "Omar"}, headers=headers).status_code == 200
    assert mailbox.sent == []


def test_a_failing_mail_server_never_stops_the_change(
    admin: Client, made: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sudoo.mail, "mailer", lambda: Broken())
    monkeypatch.setattr(role_notices.threading, "Thread", Now)
    monkeypatch.setattr(settings, "role_change_emails", True)
    name = _account(made, "admin")
    assert _change(admin, name, "viewer")["role"] == "viewer"
    assert accounts.get(name)["role"] == "viewer"
    assert any(e.get("event") == "role e-mail not sent" and e.get("ok") is False for e in audit.latest(20))


def test_only_a_super_admin_can_make_a_super_admin(app: Flask, mailbox: Mailbox, made: list[str]) -> None:
    target, other = _account(made, "admin"), _account(made, "admin")
    client, headers = sign_in(app, other, PASSWORD)
    answer = client.patch(f"/api/v1/users/{target}", json={"role": "super_admin"}, headers=headers)
    assert answer.status_code == 403
    assert accounts.get(target)["role"] == "admin"
    assert _mine(mailbox, target) == []


def test_every_permission_has_a_short_name_in_both_languages() -> None:
    assert set(role_notices.LABELS) == set(roles.PERMISSIONS)
    assert all(english and arabic for english, arabic in role_notices.LABELS.values())
    assert set(role_notices.ROLE_LABELS_AR) == set(roles.ROLES)


def test_raised_compares_permissions_not_names() -> None:
    assert role_notices.raised("admin", "super_admin")
    assert not role_notices.raised("super_admin", "admin")
    assert role_notices.raised("viewer", "maintainer")
    assert not role_notices.raised("maintainer", "member")
