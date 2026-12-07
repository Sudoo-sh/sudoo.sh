"""The "Confirm it's you" window (web/v1/confirm.py, web/step_up.py, web/credential_gate.py): one check opens it for
every sensitive action of the session, it is never renewed by use, and it ends with time, a sign-out, a password change,
ending the other sessions or "Lock now". The methods follow the account (the password only without a second factor),
it belongs to one session and one user, wrong tries are limited like sign-ins and no code reaches the audit log. Also
the setting CONFIRM_WINDOW_MINUTES (and the older CREDENTIAL_FRESH_FACTOR_SECONDS it replaces) and the e-mail factor
set up with the account's own address. No mail is sent and no Odoo is run."""

from __future__ import annotations

import json
import shutil
import time
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient
from tests import test_credential_step_up as base
from tests.credential_helpers import ADMIN_PASSWORD, SECRET, enrol_totp, grant_fresh

from conftest import sign_in
from sudoo import accounts, config
from sudoo.auth import codes, email_code, recovery, totp
from sudoo.config import Settings, live
from sudoo.core import audit
from sudoo.instances import integrity, store
from sudoo.web import step_up

Client = tuple[FlaskClient, dict[str, str]]
PASSWORD = "orchid-pebble-summit-73"
CONFIRM = "/api/v1/session/confirm"
RECOVERY_CODES = "/api/v1/account/recovery-codes"


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    accounts.THROTTLE.clear()
    yield
    shutil.rmtree(store.folder("own-a"), ignore_errors=True)
    integrity.forget("own-a")
    live.change(dict.fromkeys(live.overrides()))
    accounts.THROTTLE.clear()
    if accounts.get("admin1"):
        accounts.update("admin1", second_factors={}, recovery_codes=None)
    codes._CODES.clear()


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """(address, code) of every mail the panel would have sent (nothing is sent)."""
    mails: list[tuple[str, str]] = []
    monkeypatch.setattr(email_code, "mailer", lambda: SimpleNamespace(ready=True))
    monkeypatch.setattr(
        email_code, "send_code", lambda address, name, code, origin, template: mails.append((address, code))
    )
    return mails


def _person(app: Flask) -> tuple[str, FlaskClient, dict[str, str]]:
    """A new account with a password and no second factor, signed in."""
    name = f"cw{time.time_ns() % 10**10}"
    accounts.create(name, "developer", PASSWORD, email=f"{name}@example.com")
    accounts.update(name, must_change_password=False)
    client, headers = sign_in(app, name, PASSWORD)
    return name, client, headers


def _state(client: FlaskClient) -> dict[str, Any]:
    answer = client.get(CONFIRM)
    assert answer.status_code == 200, answer.get_json()
    return dict(answer.get_json()["data"])


def _code(offset: int = 0) -> str:
    return totp.code_at(SECRET, int(time.time() // 30) + offset)


def _confirm(client: FlaskClient, headers: dict[str, str], method: str, **body: Any) -> Any:
    return client.post(CONFIRM, json={"method": method, **body}, headers=headers)


def _lines(user: str, count: int = 60) -> str:
    return json.dumps(audit.latest(count, user=user), default=str)


# ---------------------------------------------------------------- what the account can confirm with


def test_without_a_factor_the_state_offers_the_password_only(app: Flask) -> None:
    _, client, _ = _person(app)
    assert _state(client) == {"confirmed": False, "until": None, "methods": ["password"], "window_minutes": 15}


def test_with_factors_the_methods_follow_the_account_and_never_include_the_password(
    app: Flask, sent: list[tuple[str, str]]
) -> None:
    name, client, _ = _person(app)
    enrol_totp(name)
    assert _state(client)["methods"] == ["totp"]
    recovery.create(name)
    assert _state(client)["methods"] == ["totp", "recovery"]
    factors = dict((accounts.get(name) or {})["second_factors"])
    accounts.update(name, second_factors={**factors, "email": {"added": 1}})
    assert _state(client)["methods"] == ["totp", "email", "recovery"]
    accounts.update(name, second_factors={}, recovery_codes=None, passkeys=[{"id": "pk1", "name": "Laptop"}])
    assert _state(client)["methods"] == ["passkey"]  # a passkey alone is a second factor too


def test_a_code_opens_the_window_and_the_state_says_until_when(admin: Client) -> None:
    client, headers = admin
    enrol_totp("admin1")
    started = time.time()
    answer = _confirm(client, headers, "totp", code=_code())
    assert answer.status_code == 200, answer.get_json()
    data = answer.get_json()["data"]
    assert data["confirmed"] is True and data["until"] and data["methods"] == ["totp"]
    state = _state(client)
    assert state["confirmed"] is True and state["until"] == data["until"]
    ends = time.mktime(time.strptime(state["until"], "%Y-%m-%dT%H:%M:%SZ")) - time.timezone
    assert abs(ends - (started + 15 * 60)) < 5
    with client.session_transaction() as held:
        assert held[step_up.KEY]["method"] == "totp" and held[step_up.KEY]["purpose"] == "sensitive"


def test_a_recovery_code_and_an_unknown_method_are_handled(admin: Client) -> None:
    client, headers = admin
    enrol_totp("admin1")
    kept = recovery.create("admin1")
    assert _confirm(client, headers, "sms", code="123456").status_code == 400  # not one of the account's methods
    assert _confirm(client, headers, "recovery", code=kept[0]).status_code == 200
    assert _state(client)["confirmed"] is True


# ---------------------------------------------------------------- one window, many actions


def test_the_window_covers_several_sensitive_actions_in_a_row_without_asking_again(admin: Client) -> None:
    client, headers = admin
    enrol_totp("admin1")
    base._make("own-a")
    base._seal("own-a", "the-own-value")
    assert _confirm(client, headers, "totp", code=_code()).status_code == 200
    until = _state(client)["until"]
    made = client.post(RECOVERY_CODES, json={}, headers=headers)
    assert made.status_code == 201, made.get_json()
    token = client.post("/api/v1/tokens", json={"name": "cw window", "scope": "read"}, headers=headers)
    assert token.status_code == 201, token.get_json()
    assert client.delete(f"/api/v1/tokens/{token.get_json()['data']['id']}", headers=headers).status_code == 204
    shown = client.post("/api/v1/instances/own-a/admin-password/reveal", json={}, headers=headers)
    assert shown.status_code == 200 and shown.get_json()["data"]["admin_password"] == "the-own-value"
    assert _state(client)["until"] == until  # using the window never extends it


def test_the_window_ends_after_its_minutes_and_is_dropped(admin: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    client, headers = admin
    enrol_totp("admin1")
    assert _confirm(client, headers, "totp", code=_code()).status_code == 200
    started = time.time()
    monkeypatch.setattr(step_up, "time", SimpleNamespace(time=lambda: started + 15 * 60 - 30))
    assert client.post(RECOVERY_CODES, json={}, headers=headers).status_code == 201
    monkeypatch.setattr(step_up, "time", SimpleNamespace(time=lambda: started + 15 * 60 + 1))
    late = client.post(RECOVERY_CODES, json={}, headers=headers)
    assert late.status_code == 403 and late.get_json()["code"] == "confirm_required"
    assert _state(client)["confirmed"] is False
    with client.session_transaction() as held:
        assert step_up.KEY not in held


def test_the_window_follows_the_setting(admin: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    client, headers = admin
    live.change({"confirm_window_minutes": 5})
    enrol_totp("admin1")
    assert _confirm(client, headers, "totp", code=_code()).status_code == 200
    assert _state(client)["window_minutes"] == 5
    started = time.time()
    monkeypatch.setattr(step_up, "time", SimpleNamespace(time=lambda: started + 5 * 60 + 1))
    assert _state(client)["confirmed"] is False


# ---------------------------------------------------------------- what ends it


def test_signing_out_ends_it(app: Flask) -> None:
    name, client, headers = _person(app)
    assert _confirm(client, headers, "password", password=PASSWORD).status_code == 200
    assert _state(client)["confirmed"] is True
    assert client.delete("/api/v1/session", headers=headers).status_code == 204
    again, _ = sign_in(app, name, PASSWORD)
    assert _state(again)["confirmed"] is False


def test_changing_the_own_password_ends_it(app: Flask) -> None:
    _, client, headers = _person(app)
    assert _confirm(client, headers, "password", password=PASSWORD).status_code == 200
    changed = client.put(
        "/api/v1/session/password", json={"current": PASSWORD, "new": "violet-harbor-engine-93"}, headers=headers
    )
    assert changed.status_code == 204
    assert client.get("/api/v1/session").status_code == 200  # this session continues, its window does not
    assert _state(client)["confirmed"] is False


def test_ending_the_other_sessions_ends_it(app: Flask) -> None:
    _, client, headers = _person(app)
    assert _confirm(client, headers, "password", password=PASSWORD).status_code == 200
    assert client.delete("/api/v1/account/sessions", headers=headers).status_code == 204
    assert client.get("/api/v1/session").status_code == 200
    assert _state(client)["confirmed"] is False


def test_lock_now_ends_it_and_is_audited(admin: Client) -> None:
    client, headers = admin
    enrol_totp("admin1")
    assert _confirm(client, headers, "totp", code=_code()).status_code == 200
    assert client.delete(CONFIRM, headers=headers).status_code == 204
    assert _state(client)["confirmed"] is False
    refused = client.post(RECOVERY_CODES, json={}, headers=headers)
    assert refused.status_code == 403 and refused.get_json()["code"] == "confirm_required"
    assert "confirmation locked" in _lines("admin1")
    assert client.delete(CONFIRM, headers=headers).status_code == 204  # nothing to lock: still 204


# ---------------------------------------------------------------- one session, one user


def test_a_stamp_copied_into_another_session_does_not_count(app: Flask) -> None:
    name, client, headers = _person(app)
    other, other_headers = sign_in(app, name, PASSWORD)  # before the factor: no second step
    enrol_totp(name)
    grant_fresh(client, name)
    assert _state(client)["confirmed"] is True
    with client.session_transaction() as held:
        stamp = dict(held[step_up.KEY])
    with other.session_transaction() as held:
        assert held["sid"] != stamp["sid"]
        held[step_up.KEY] = stamp
    refused = other.post(RECOVERY_CODES, json={}, headers=other_headers)
    assert refused.status_code == 403 and refused.get_json()["code"] == "confirm_required"
    with other.session_transaction() as held:
        assert step_up.KEY not in held  # dropped
        held[step_up.KEY] = stamp
    assert _state(other)["confirmed"] is False
    assert _state(client)["confirmed"] is True  # the session it was made in keeps it


def test_a_stamp_naming_another_user_does_not_count(app: Flask) -> None:
    name, client, headers = _person(app)
    enrol_totp(name)
    other_name, other, _ = _person(app)
    enrol_totp(other_name)
    grant_fresh(other, other_name)
    with client.session_transaction() as held:
        held[step_up.KEY] = {
            "purpose": "sensitive",
            "user": other_name,
            "sid": held["sid"],
            "version": held["version"],
            "method": "totp",
            "at": time.time(),
        }
    assert _state(client)["confirmed"] is False
    refused = client.post(RECOVERY_CODES, json={}, headers=headers)
    assert refused.status_code == 403 and refused.get_json()["code"] == "confirm_required"


# ---------------------------------------------------------------- the password and a second factor


def test_the_password_alone_is_refused_when_the_account_has_a_factor(admin: Client) -> None:
    client, headers = admin
    enrol_totp("admin1")
    answer = _confirm(client, headers, "password", password=ADMIN_PASSWORD)
    assert answer.status_code == 400 and "second factor" in answer.get_json()["detail"]
    assert _state(client)["confirmed"] is False
    guarded = client.post(RECOVERY_CODES, json={"password": ADMIN_PASSWORD}, headers=headers)
    assert guarded.status_code == 403
    problem = guarded.get_json()
    assert problem["code"] == "confirm_required" and problem["methods"] == ["totp"]
    assert "fresh check" in problem["detail"] and problem["status"] == 403
    assert "confirmation refused" in _lines("admin1")


def test_a_password_stamp_from_before_the_factor_stops_counting(app: Flask) -> None:
    name, client, headers = _person(app)
    assert _confirm(client, headers, "password", password=PASSWORD).status_code == 200
    assert _state(client)["confirmed"] is True
    version = (accounts.get(name) or {})["session_version"]
    enrol_totp(name)
    assert (accounts.get(name) or {})["session_version"] == version  # the version is not what ends it
    assert _state(client)["confirmed"] is False
    refused = client.post(RECOVERY_CODES, json={}, headers=headers)
    assert refused.status_code == 403 and refused.get_json()["code"] == "confirm_required"
    assert _confirm(client, headers, "totp", code=_code()).status_code == 200
    assert client.post(RECOVERY_CODES, json={}, headers=headers).status_code == 201


def test_without_a_factor_the_password_sent_with_an_action_still_confirms(app: Flask) -> None:
    """Clients written before the window: the body's password, checked now, confirms and opens the window."""
    _, client, headers = _person(app)
    path = "/api/v1/account/second-factors/totp"
    bare = client.post(path, json={}, headers=headers)
    assert bare.status_code == 403 and bare.get_json()["code"] == "confirm_required"
    assert bare.get_json()["methods"] == ["password"]
    wrong = client.post(path, json={"password": "not-the-password-1"}, headers=headers)
    assert wrong.status_code == 400 and wrong.get_json()["detail"] == "The password is not correct."
    assert _state(client)["confirmed"] is False
    started = client.post(path, json={"password": PASSWORD}, headers=headers)
    assert started.status_code == 200, started.get_json()
    assert _state(client)["confirmed"] is True
    with client.session_transaction() as held:
        assert held[step_up.KEY]["method"] == "password"
    assert client.post(path, json={}, headers=headers).status_code == 200  # the window now, no password


def test_a_wrong_password_on_the_confirm_route_is_refused(app: Flask) -> None:
    _, client, headers = _person(app)
    wrong = _confirm(client, headers, "password", password="not-the-password-1")
    assert wrong.status_code == 400 and _state(client)["confirmed"] is False


# ---------------------------------------------------------------- limits and the audit log


def test_wrong_codes_are_limited_like_sign_ins(admin: Client) -> None:
    client, headers = admin
    enrol_totp("admin1")
    answers = [_confirm(client, headers, "totp", code="000000").status_code for _ in range(8)]
    assert answers[0] == 400 and 429 in answers
    assert _confirm(client, headers, "totp", code=_code()).status_code == 429  # even a right code waits
    assert _state(client)["confirmed"] is False


def test_the_audit_log_names_the_method_and_never_the_code(admin: Client) -> None:
    client, headers = admin
    enrol_totp("admin1")
    good = _code()
    assert _confirm(client, headers, "totp", code="012345").status_code == 400
    assert _confirm(client, headers, "totp", code=good).status_code == 200
    text = _lines("admin1")
    assert "confirmed it's you" in text and "confirmation refused" in text
    for value in (good, "012345", SECRET, ADMIN_PASSWORD):
        assert value not in text


def test_an_e_mailed_code_confirms_once(admin: Client, sent: list[tuple[str, str]]) -> None:
    client, headers = admin
    accounts.update("admin1", second_factors={"email": {"added": 1}})
    asked = client.post(f"{CONFIRM}/email", json={}, headers=headers)
    assert asked.status_code == 200 and "***" in asked.get_json()["data"]["sent_to"]
    code = sent[-1][1]
    assert _confirm(client, headers, "email", code=code).status_code == 200
    assert _state(client)["confirmed"] is True
    assert client.delete(CONFIRM, headers=headers).status_code == 204
    assert _confirm(client, headers, "email", code=code).status_code == 400  # used up
    assert code not in _lines("admin1")


def test_a_passkey_confirms(app: Flask, monkeypatch: pytest.MonkeyPatch) -> None:
    from tests import test_passkeys as pk

    monkeypatch.setattr(pk.passkeys, "relying_party", lambda: (pk.RP_ID, pk.RP_ORIGIN))
    monkeypatch.setattr(pk.passkeys.threading, "Thread", pk.NowThread)
    live.change({"passkeys": True})
    name = pk._user()
    client, headers, key = pk._with_passkey(app, name)
    with client.session_transaction() as held:
        held.pop(step_up.KEY, None)  # the window the password opened to add it: a passkey now, so it is gone anyway
    assert _state(client) == {"confirmed": False, "until": None, "methods": ["passkey"], "window_minutes": 15}
    started = client.post(f"{CONFIRM}/passkey/options", json={}, headers=headers).get_json()["data"]
    body = {"ceremony": started["ceremony"], "credential": key.get(started["options"])}
    answer = _confirm(client, headers, "passkey", **body)
    assert answer.status_code == 200, answer.get_json()
    assert _state(client)["confirmed"] is True
    assert _confirm(client, headers, "passkey", **body).status_code == 401  # the ceremony works once


# ---------------------------------------------------------------- the setting


def test_the_window_setting_defaults_to_fifteen_minutes_and_reads_the_older_seconds() -> None:
    assert Settings().confirm_window_minutes == 15
    assert Settings(credential_fresh_factor_seconds=300).confirm_window_minutes == 5
    assert Settings(credential_fresh_factor_seconds=301).confirm_window_minutes == 6  # rounded up
    assert Settings(credential_fresh_factor_seconds=60).confirm_window_minutes == 5  # kept at 5 at least
    assert Settings(credential_fresh_factor_seconds=900).confirm_window_minutes == 15
    both = Settings(credential_fresh_factor_seconds=300, confirm_window_minutes=30)
    assert both.confirm_window_minutes == 30  # the new setting wins
    with pytest.raises(ValueError):
        Settings(confirm_window_minutes=61)


def test_the_older_seconds_are_read_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CREDENTIAL_FRESH_FACTOR_SECONDS", "600")
    assert Settings().confirm_window_minutes == 10
    monkeypatch.setenv("CONFIRM_WINDOW_MINUTES", "20")
    assert Settings().confirm_window_minutes == 20


def test_saved_settings_move_to_the_minutes() -> None:
    assert config._migrated({"credential_fresh_factor_seconds": 600}) == {"confirm_window_minutes": 10}
    assert config._migrated({"credential_fresh_factor_seconds": 30}) == {"confirm_window_minutes": 5}
    kept = config._migrated({"credential_fresh_factor_seconds": 600, "confirm_window_minutes": 25})
    assert kept == {"confirm_window_minutes": 25}
    assert config._migrated({"credential_fresh_factor_seconds": True}) == {}  # not a number of seconds: dropped
    assert "credential_fresh_factor_seconds" not in config.EDITABLE and "confirm_window_minutes" in config.EDITABLE


# ---------------------------------------------------------------- the e-mail factor with the own address


def test_the_e_mail_factor_is_set_up_with_the_accounts_own_address_when_none_is_given(
    app: Flask, sent: list[tuple[str, str]]
) -> None:
    name, client, headers = _person(app)
    path = "/api/v1/account/second-factors/email"
    started = client.post(path, json={"password": PASSWORD}, headers=headers)
    assert started.status_code == 200, started.get_json()
    assert sent[-1][0] == f"{name}@example.com"
    assert started.get_json()["data"]["sent_to"].endswith("@example.com")
    finished = client.put(path, json={"code": sent[-1][1]}, headers=headers)
    assert finished.status_code == 200, finished.get_json()
    assert "email" in (accounts.get(name) or {})["second_factors"]
    assert (accounts.get(name) or {})["email"] == f"{name}@example.com"
