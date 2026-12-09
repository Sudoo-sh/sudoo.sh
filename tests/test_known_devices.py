"""Known devices (auth/devices.py): the "New sign-in" e-mail goes only for a device the account has not used, the
device cookie's flags, the limit of devices kept, forgetting a device (the person, and staff with accounts.manage)
and SIGN_IN_EMAIL_WHEN "every", which keeps the old behaviour."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient

import sudoo.mail
from sudoo import accounts
from sudoo.auth import devices, sign_in_notice
from sudoo.config import live
from sudoo.core import audit

ORIGIN = {"Origin": "http://localhost"}
PASSWORD = "orchid-pebble-summit-73"
FIREFOX = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0"}
CHROME = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"}


class FakeMailer:
    ready = True

    def __init__(self) -> None:
        self.sent: list[dict[str, str]] = []

    def send(self, to: str, subject: str, text: str, html: str | None = None) -> None:
        self.sent.append({"to": to, "subject": subject, "text": text})


class NowThread:
    def __init__(self, target: Callable[[], None], **_: Any) -> None:
        self.target = target

    def start(self) -> None:
        self.target()


@pytest.fixture(autouse=True)
def clean(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    accounts.THROTTLE.clear()
    monkeypatch.setattr(sign_in_notice.threading, "Thread", NowThread)
    yield
    live.change(dict.fromkeys(live.overrides()))
    accounts.THROTTLE.clear()


@pytest.fixture
def mailbox(monkeypatch: pytest.MonkeyPatch) -> FakeMailer:
    fake = FakeMailer()
    monkeypatch.setattr(sudoo.mail, "mailer", lambda: fake)
    return fake


def _user(role: str = "viewer") -> str:
    name = f"d{time.time_ns() % 10**10}"
    accounts.create(name, role, PASSWORD, email=f"{name}@example.com")
    return name


def _sign_in(client: FlaskClient, name: str, agent: dict[str, str] = FIREFOX) -> Any:
    return client.post("/api/v1/session", json={"username": name, "password": PASSWORD}, headers={**ORIGIN, **agent})


def _headers(client: FlaskClient, agent: dict[str, str] = FIREFOX) -> dict[str, str]:
    token = client.get("/api/v1/session").get_json()["data"]["csrf_token"]
    return {**ORIGIN, **agent, "X-CSRF-Token": token}


def test_the_first_device_is_recorded_without_an_e_mail_and_a_second_sign_in_from_it_is_quiet(
    app: Flask, mailbox: FakeMailer
) -> None:
    name = _user()
    client = app.test_client()
    assert _sign_in(client, name).status_code == 201
    assert mailbox.sent == []
    client.delete("/api/v1/session", headers=_headers(client))  # signing out keeps the device cookie
    assert _sign_in(client, name).status_code == 201
    assert mailbox.sent == []
    assert len((accounts.get(name) or {})[devices.FIELD]) == 1


def test_another_browser_is_a_new_device_and_gets_the_e_mail(app: Flask, mailbox: FakeMailer) -> None:
    name = _user()
    first = app.test_client()
    _sign_in(first, name)
    second = app.test_client()  # no cookie: a private window, another browser or cleared cookies
    _sign_in(second, name)
    [mail] = mailbox.sent
    assert mail["to"] == f"{name}@example.com" and "device we have not seen before" in mail["text"]
    _sign_in(second, name)
    assert len(mailbox.sent) == 1  # recorded at once: the second sign-in from it is quiet


def test_the_same_cookie_with_another_browser_family_is_a_new_device(app: Flask, mailbox: FakeMailer) -> None:
    name = _user()
    client = app.test_client()
    _sign_in(client, name, FIREFOX)
    _sign_in(client, name, CHROME)  # same cookie, another browser and system
    assert len(mailbox.sent) == 1 and "Chrome on Windows" in mailbox.sent[0]["text"]


def test_a_forgotten_device_gets_the_e_mail_again(app: Flask, mailbox: FakeMailer) -> None:
    name = _user()
    client = app.test_client()
    _sign_in(client, name)
    listing = client.get("/api/v1/account/devices", headers=FIREFOX).get_json()["data"]
    [one] = listing["devices"]
    assert one["current"] is True and one["browser"] == "Firefox" and one["system"] == "Linux"
    assert client.delete(f"/api/v1/account/devices/{one['id']}", headers=_headers(client)).status_code == 204
    assert client.delete(f"/api/v1/account/devices/{one['id']}", headers=_headers(client)).status_code == 404
    other = app.test_client()
    _sign_in(other, name)  # the account has no device now: this one is the first again, quietly
    assert mailbox.sent == []
    _sign_in(client, name)
    assert len(mailbox.sent) == 1


def test_forget_all_and_the_audit_line(app: Flask, mailbox: FakeMailer) -> None:
    name = _user()
    first, second = app.test_client(), app.test_client()
    _sign_in(first, name)
    _sign_in(second, name)
    assert len(first.get("/api/v1/account/devices").get_json()["data"]["devices"]) == 2
    assert first.delete("/api/v1/account/devices", headers=_headers(first)).status_code == 204
    assert first.get("/api/v1/account/devices").get_json()["data"]["devices"] == []
    events = [entry["event"] for entry in audit.latest(30)]
    assert "known devices forgotten" in events and "sign-in from a new device" in events


def test_every_keeps_todays_behaviour(app: Flask, mailbox: FakeMailer) -> None:
    live.change({"sign_in_email_when": "every"})
    name = _user()
    client = app.test_client()
    _sign_in(client, name)
    _sign_in(client, name)
    assert len(mailbox.sent) == 2
    assert "device we have not seen before" not in mailbox.sent[0]["text"]
    assert "each sign-in" in mailbox.sent[0]["text"]


def test_the_opt_out_still_wins_over_a_new_device(app: Flask, mailbox: FakeMailer) -> None:
    name = _user()
    first = app.test_client()
    _sign_in(first, name)
    headers = _headers(first)
    assert first.patch("/api/v1/account", json={"sign_in_email": False}, headers=headers).status_code == 200
    _sign_in(app.test_client(), name)
    assert mailbox.sent == []


def test_the_device_cookie_flags_and_lifetime(app: Flask) -> None:
    live.change({"device_cookie_days": 30})
    name = _user()
    client = app.test_client()
    answer = _sign_in(client, name)
    [cookie] = [c for c in answer.headers.getlist("Set-Cookie") if c.startswith(devices.COOKIE + "=")]
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie and "Path=/" in cookie
    assert f"Max-Age={30 * 86400}" in cookie
    value = cookie.split(";")[0].split("=", 1)[1]
    assert devices.id_of(value) == value and len(value) == 43  # 256 bits
    assert ("Secure" in cookie) == bool(app.config["SESSION_COOKIE_SECURE"])
    assert value not in str((accounts.get(name) or {})[devices.FIELD])  # only a keyed digest is kept


def test_a_cookie_that_is_not_this_panels_is_replaced(app: Flask, mailbox: FakeMailer) -> None:
    name = _user()
    client = app.test_client()
    client.set_cookie(devices.COOKIE, "short")
    answer = _sign_in(client, name)
    value = [c for c in answer.headers.getlist("Set-Cookie") if c.startswith(devices.COOKIE + "=")][0]
    assert "short" not in value


def test_the_limit_of_known_devices_drops_the_oldest(app: Flask, mailbox: FakeMailer) -> None:
    live.change({"sign_in_known_devices": 3})
    name = _user()
    first = app.test_client()
    _sign_in(first, name)
    for _ in range(3):
        time.sleep(0.01)
        _sign_in(app.test_client(), name)
    assert len((accounts.get(name) or {})[devices.FIELD]) == 3
    before = len(mailbox.sent)
    _sign_in(first, name)  # the first device was the oldest: it was dropped, so it is new again
    assert len(mailbox.sent) == before + 1


def test_staff_with_accounts_manage_forget_devices_for_an_account(
    app: Flask, mailbox: FakeMailer, admin: tuple[FlaskClient, dict[str, str]]
) -> None:
    name = _user()
    person = app.test_client()
    _sign_in(person, name)
    staff, headers = admin
    listing = staff.get(f"/api/v1/users/{name}/devices").get_json()["data"]["devices"]
    assert len(listing) == 1 and listing[0]["current"] is False
    assert staff.delete(f"/api/v1/users/{name}/devices/{listing[0]['id']}", headers=headers).status_code == 204
    assert staff.get(f"/api/v1/users/{name}/devices").get_json()["data"]["devices"] == []
    assert person.get("/api/v1/users/admin/devices").status_code == 403  # a viewer cannot


def test_the_setting_is_sensitive_and_validated(app: Flask) -> None:
    from sudoo.web.v1 import settings as web_settings

    assert "sign_in_email_when" in web_settings.SENSITIVE
    with pytest.raises(ValueError):
        live.change({"sign_in_email_when": "sometimes"})
