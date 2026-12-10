"""How long a sign-in waits for its second step (SIGN_IN_PENDING_SECONDS), and the seconds left in the answers."""

from __future__ import annotations

import time
import types
from typing import Any

import pytest
from flask import Flask
from tests import test_auth as _auth
from tests.test_auth import ORIGIN, FakeMailer, _csrf, _sign_in, _user, clean  # noqa: F401

from sudoo import accounts
from sudoo.config import live

mailbox = _auth.mailbox  # the same fixture, under the name the tests ask for


def _with_email_factor(app: Flask, mailbox: FakeMailer, monkeypatch: pytest.MonkeyPatch) -> tuple[str, str]:
    monkeypatch.setattr("sudoo.auth.codes.RESEND_SECONDS", 0)
    name, password = _user()
    client, _ = _sign_in(app, name, password)
    headers = _csrf(client)
    address = f"{name}@example.com"
    started = client.post(
        "/api/v1/account/second-factors/email", json={"email": address, "password": password}, headers=headers
    )
    assert started.status_code == 200, started.get_json()
    client.put("/api/v1/account/second-factors/email", json={"code": mailbox.sent[-1][1]}, headers=headers)
    return name, password


def _clock(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """The sign-in module's clock, moved by hand: now[0] is the time it sees."""
    now = [time.time()]
    monkeypatch.setattr("sudoo.web.signin.time", types.SimpleNamespace(time=lambda: now[0]))
    return now


def test_the_second_factor_answer_says_how_many_seconds_are_left(
    app: Flask, mailbox: FakeMailer, monkeypatch: pytest.MonkeyPatch
) -> None:
    name, password = _with_email_factor(app, mailbox, monkeypatch)
    now = _clock(monkeypatch)
    client, step1 = _sign_in(app, name, password)
    first = step1.get_json()["data"]["second_factor"]
    assert first["expires_in"] == 300  # the default
    now[0] += 100
    again: Any = client.post("/api/v1/session/second-factor/email", headers=ORIGIN)
    assert again.status_code == 200 and again.get_json()["data"]["expires_in"] == 200
    assert again.get_json()["data"]["sent_to"].endswith("@example.com")


def test_the_setting_decides_how_long_the_second_step_waits(
    app: Flask, mailbox: FakeMailer, monkeypatch: pytest.MonkeyPatch
) -> None:
    name, password = _with_email_factor(app, mailbox, monkeypatch)
    live.change({"sign_in_pending_seconds": 60})
    now = _clock(monkeypatch)
    client, step1 = _sign_in(app, name, password)
    assert step1.get_json()["data"]["second_factor"]["expires_in"] == 60
    now[0] += 59
    code = mailbox.sent[-1][1]
    wrong = client.post("/api/v1/session/second-factor", json={"method": "email", "code": "000000"}, headers=ORIGIN)
    assert wrong.status_code == 401 and "too long" not in wrong.get_json()["detail"]
    now[0] += 2  # 61 seconds in: the sign-in is over
    late = client.post("/api/v1/session/second-factor", json={"method": "email", "code": code}, headers=ORIGIN)
    assert late.status_code == 401 and "took too long" in late.get_json()["detail"]
    resend = client.post("/api/v1/session/second-factor/email", headers=ORIGIN)
    assert resend.status_code == 401


def test_a_longer_time_is_kept_within_the_limits_and_applies_at_once(
    app: Flask, mailbox: FakeMailer, monkeypatch: pytest.MonkeyPatch
) -> None:
    name, password = _with_email_factor(app, mailbox, monkeypatch)
    live.change({"sign_in_pending_seconds": 1800})
    now = _clock(monkeypatch)
    client, step1 = _sign_in(app, name, password)
    assert step1.get_json()["data"]["second_factor"]["expires_in"] == 1800
    now[0] += 1000  # past the old 300 seconds: still open
    code = mailbox.sent[-1][1]
    done = client.post("/api/v1/session/second-factor", json={"method": "email", "code": code}, headers=ORIGIN)
    assert done.status_code == 201
    assert accounts.get(name)


def test_the_setting_is_a_sensitive_one_with_a_range() -> None:
    from sudoo.config import Settings
    from sudoo.web.v1.settings import SENSITIVE

    field = Settings.model_fields["sign_in_pending_seconds"]
    assert field.default == 300
    bounds = {type(m).__name__: m for m in field.metadata}
    assert bounds["Ge"].ge == 60 and bounds["Le"].le == 1800
    assert "sign_in_pending_seconds" in SENSITIVE
