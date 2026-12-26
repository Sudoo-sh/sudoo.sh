"""Wrong codes of the second step are counted for the account, from every address together (accounts.CODES,
SIGN_IN_CODE_MAX_FAILURES, SIGN_IN_CODE_WINDOW_MINUTES)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient
from tests import test_auth as _auth
from tests.test_auth import ORIGIN, FakeMailer, _csrf, clean  # noqa: F401
from tests.test_sign_in_pending import _with_email_factor

from sudoo import accounts
from sudoo.config import live

mailbox = _auth.mailbox


@pytest.fixture(autouse=True)
def few() -> Iterator[None]:
    accounts.CODES.clear()
    live.change({"sign_in_code_max_failures": 3})
    yield
    accounts.CODES.clear()


def _first_step(app: Flask, name: str, password: str, ip: str) -> tuple[FlaskClient, Any]:
    client = app.test_client()
    client.environ_base["REMOTE_ADDR"] = ip
    return client, client.post("/api/v1/session", json={"username": name, "password": password}, headers=ORIGIN)


def _code(client: FlaskClient, code: str, method: str = "email") -> Any:
    return client.post("/api/v1/session/second-factor", json={"method": method, "code": code}, headers=ORIGIN)


def test_wrong_codes_from_many_addresses_count_together(
    app: Flask, mailbox: FakeMailer, monkeypatch: pytest.MonkeyPatch
) -> None:
    name, password = _with_email_factor(app, mailbox, monkeypatch)
    for n in range(3):
        client, _ = _first_step(app, name, password, f"198.51.100.{n}")
        assert _code(client, "000000", "email" if n else "recovery").status_code == 401
    client, first = _first_step(app, name, password, "198.51.100.9")
    assert first.status_code == 200  # the password step and what comes before a code go on
    waits = _code(client, mailbox.sent[-1][1])
    assert waits.status_code == 429 and "Too many wrong codes for this account" in waits.get_json()["detail"]
    later = accounts.time.time() + 31 * 60
    monkeypatch.setattr(accounts.time, "time", lambda: later)
    assert accounts.CODES.wait_for(name) == 0


def test_a_sign_in_that_finishes_forgets_them(app: Flask, mailbox: FakeMailer, monkeypatch: pytest.MonkeyPatch) -> None:
    name, password = _with_email_factor(app, mailbox, monkeypatch)
    for n in range(2):
        client, _ = _first_step(app, name, password, f"198.51.100.{n}")
        assert _code(client, "000000").status_code == 401
    client, _ = _first_step(app, name, password, "198.51.100.7")
    assert _code(client, mailbox.sent[-1][1]).status_code == 201
    assert not accounts.CODES.stored()


def test_who_does_not_know_the_password_makes_nobody_wait(
    app: Flask, mailbox: FakeMailer, monkeypatch: pytest.MonkeyPatch
) -> None:
    name, password = _with_email_factor(app, mailbox, monkeypatch)
    for n in range(6):
        client, refused = _first_step(app, name, "not-the-password-1", f"198.51.100.{n}")
        assert refused.status_code == 401
        assert _code(client, "000000").status_code == 401
    assert not accounts.CODES.stored()
    client, _ = _first_step(app, name, password, "198.51.100.77")
    assert _code(client, mailbox.sent[-1][1]).status_code == 201


def test_codes_that_wait_stop_neither_a_session_that_is_open_nor_passkeys(
    app: Flask, mailbox: FakeMailer, monkeypatch: pytest.MonkeyPatch
) -> None:
    name, password = _with_email_factor(app, mailbox, monkeypatch)
    signed_in, _ = _first_step(app, name, password, "203.0.113.5")
    assert _code(signed_in, mailbox.sent[-1][1]).status_code == 201
    for _ in range(3):
        assert accounts.CODES.wait_for(name) == 0
        accounts.CODES.wrong(name)
    assert signed_in.get("/api/v1/account").status_code == 200
    client, _ = _first_step(app, name, password, "203.0.113.6")
    options = client.post("/api/v1/session/second-factor/passkey/options", headers=ORIGIN)
    assert options.status_code != 429
