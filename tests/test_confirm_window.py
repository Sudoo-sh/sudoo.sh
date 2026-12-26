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
from flask import Flask, session
from flask.testing import FlaskClient
from tests import test_credential_step_up as base
from tests.credential_helpers import ADMIN_PASSWORD, SECRET, enrol_totp, grant_fresh, unconfirmed

from conftest import ORIGIN, sign_in
from sudoo import accounts, config
from sudoo.auth import codes, email_code, recovery, totp
from sudoo.config import Settings, live
from sudoo.core import audit
from sudoo.instances import integrity, store
from sudoo.web import signin, step_up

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


def _stamp(client: FlaskClient) -> dict[str, Any]:
    with client.session_transaction() as held:
        return dict(held[step_up.KEY])


def test_without_a_factor_the_state_offers_the_password_only(app: Flask) -> None:
    _, client, _ = _person(app)
    unconfirmed(client)
    assert _state(client) == {"confirmed": False, "methods": ["password"], "idle_minutes": 5}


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


def test_a_code_opens_the_window_and_the_state_never_says_when_it_ends(admin: Client) -> None:
    client, headers = admin
    enrol_totp("admin1")
    started = time.time()
    answer = _confirm(client, headers, "totp", code=_code())
    assert answer.status_code == 200, answer.get_json()
    data = answer.get_json()["data"]
    assert data == {"confirmed": True, "methods": ["totp"], "idle_minutes": 5}
    state = _state(client)
    assert state == data
    assert "until" not in state and "window_minutes" not in state  # the window is never shown to the person
    stamp = _stamp(client)
    assert stamp["method"] == "totp" and stamp["purpose"] == "sensitive"
    assert abs(stamp["at"] - started) < 5 and stamp["active"] == stamp["at"]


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
    at = _stamp(client)["at"]
    made = client.post(RECOVERY_CODES, json={}, headers=headers)
    assert made.status_code == 201, made.get_json()
    token = client.post("/api/v1/tokens", json={"name": "cw window", "scope": "read"}, headers=headers)
    assert token.status_code == 201, token.get_json()
    assert client.delete(f"/api/v1/tokens/{token.get_json()['data']['id']}", headers=headers).status_code == 204
    shown = client.post("/api/v1/instances/own-a/admin-password/reveal", json={}, headers=headers)
    assert shown.status_code == 200 and shown.get_json()["data"]["admin_password"] == "the-own-value"
    assert _state(client)["confirmed"] is True
    assert _stamp(client)["at"] == at  # using the window never extends it


def test_the_window_ends_after_its_minutes_and_is_dropped(admin: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    client, headers = admin
    live.change({"confirm_idle_minutes": 30})  # longer than the window: this test is about the window's own end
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
    live.change({"confirm_window_minutes": 5, "confirm_idle_minutes": 30})
    enrol_totp("admin1")
    assert _confirm(client, headers, "totp", code=_code()).status_code == 200
    assert step_up.window() == 5 * 60
    started = time.time()
    monkeypatch.setattr(step_up, "time", SimpleNamespace(time=lambda: started + 5 * 60 - 10))
    assert _state(client)["confirmed"] is True
    monkeypatch.setattr(step_up, "time", SimpleNamespace(time=lambda: started + 5 * 60 + 1))
    assert _state(client)["confirmed"] is False


# ---------------------------------------------------------------- what ends it


def test_signing_out_ends_it(app: Flask) -> None:
    name, client, headers = _person(app)
    assert _confirm(client, headers, "password", password=PASSWORD).status_code == 200
    assert _state(client)["confirmed"] is True
    old = _stamp(client)
    assert client.delete("/api/v1/session", headers=headers).status_code == 204
    with client.session_transaction() as held:
        assert step_up.KEY not in held
    again, _ = sign_in(app, name, PASSWORD)
    assert _stamp(again)["sid"] != old["sid"]  # only the new sign-in's own confirmation, never the old one
    unconfirmed(again)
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
    unconfirmed(client)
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
    unconfirmed(client)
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
    assert _state(client) == {"confirmed": False, "methods": ["passkey"], "idle_minutes": 5}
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


# ---------------------------------------------------------------- a finished sign-in confirms


ADD_TOTP = "/api/v1/account/second-factors/totp"  # starting to add a factor: guarded, open to every role


def _guarded(client: FlaskClient, headers: dict[str, str]) -> Any:
    return client.post(ADD_TOTP, json={}, headers=headers)


def test_a_password_sign_in_without_a_factor_confirms_until_the_window_ends(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    live.change({"confirm_idle_minutes": 30})  # longer than the window: this test is about the window's own end
    started = time.time()
    _, client, headers = _person(app)
    stamp = _stamp(client)
    assert stamp["method"] == "password" and stamp["at"] >= started
    assert _state(client)["confirmed"] is True
    made = _guarded(client, headers)  # no password, no confirm: the sign-in was the check
    assert made.status_code == 200, made.get_json()
    monkeypatch.setattr(step_up, "time", SimpleNamespace(time=lambda: started + 15 * 60 + 5))
    late = _guarded(client, headers)
    assert late.status_code == 403 and late.get_json()["code"] == "confirm_required"
    with client.session_transaction() as held:
        assert step_up.KEY not in held


def test_a_sign_in_with_password_and_a_code_confirms_with_the_code(app: Flask) -> None:
    name = f"cw{time.time_ns() % 10**10}"
    accounts.create(name, "developer", PASSWORD, email=f"{name}@example.com")
    accounts.update(name, must_change_password=False)
    enrol_totp(name)
    client = app.test_client()
    step1 = client.post("/api/v1/session", json={"username": name, "password": PASSWORD}, headers=ORIGIN)
    assert step1.status_code == 200 and step1.get_json()["data"]["second_factor"]
    with client.session_transaction() as held:
        assert step_up.KEY not in held  # the password alone, between the steps: nothing
    step2 = client.post("/api/v1/session/second-factor", json={"method": "totp", "code": _code()}, headers=ORIGIN)
    assert step2.status_code == 201, step2.get_json()
    headers = {**ORIGIN, "X-CSRF-Token": step2.get_json()["data"]["csrf_token"]}
    assert _stamp(client)["method"] == "totp"
    made = client.post(RECOVERY_CODES, json={}, headers=headers)  # a guarded action, nothing asked
    assert made.status_code == 201, made.get_json()


def test_a_restricted_sign_in_gets_no_confirmation(app: Flask) -> None:
    live.change({"require_second_factor": "everyone"})
    name = f"cw{time.time_ns() % 10**10}"
    accounts.create(name, "developer", PASSWORD, email=f"{name}@example.com")
    accounts.update(name, must_change_password=False)
    client, _ = sign_in(app, name, PASSWORD)
    with client.session_transaction() as held:
        assert held.get("restricted") == "second_factor"
        assert step_up.KEY not in held


@pytest.mark.parametrize(
    ("method", "first", "factor", "granted"),
    [
        ("", "github", True, None),  # GitHub skipped the second factor: not a confirmation of this account
        ("", "github", False, "github"),  # nothing stronger to skip
        ("", "email_code", True, None),
        ("", "password", False, "password"),
        ("totp", "password", True, "totp"),
        ("recovery", "github", True, "recovery"),
        ("", "passkey", True, "passkey"),
    ],
)
def test_what_a_finished_sign_in_confirms_with(
    app: Flask, method: str, first: str, factor: bool, granted: str | None
) -> None:
    account: dict[str, Any] = {"session_version": 7, "second_factors": {}, "passkeys": []}
    if factor:
        account["second_factors"] = {"totp": {"secret": "x", "last_step": 0, "added": 1}}
    with app.test_request_context():
        session["sid"] = "a-session"
        signin._confirmed_by_sign_in("someone", account, method, first)
        stamp = session.get(step_up.KEY)
        assert (stamp or {}).get("method") == granted
        if granted:
            assert stamp["user"] == "someone" and stamp["sid"] == "a-session" and stamp["version"] == 7


@pytest.mark.parametrize("weak", ["email_code", "github", "password"])
def test_a_weaker_stamp_stops_counting_once_the_account_has_a_factor(app: Flask, weak: str) -> None:
    name, client, headers = _person(app)
    with client.session_transaction() as held:
        held[step_up.KEY] = {**held[step_up.KEY], "method": weak}
    assert _state(client)["confirmed"] is True  # nothing stronger yet: it counts
    enrol_totp(name)
    assert _state(client)["confirmed"] is False
    with client.session_transaction() as held:
        assert step_up.KEY not in held
    refused = client.post(RECOVERY_CODES, json={}, headers=headers)
    assert refused.status_code == 403 and refused.get_json()["code"] == "confirm_required"


# ---------------------------------------------------------------- away for too long


ACTIVITY = {step_up.ACTIVITY_HEADER: "1"}


@pytest.mark.parametrize("activity", [True, False])
def test_a_stamp_idle_longer_than_the_setting_is_dropped_on_the_next_request(app: Flask, activity: bool) -> None:
    _, client, headers = _person(app)
    away = time.time() - 5 * 60 - 20  # inside the 15-minute window, but idle longer than 5 minutes
    with client.session_transaction() as held:
        held[step_up.KEY] = {**held[step_up.KEY], "at": away, "active": away}
    assert client.get("/api/v1/session", headers=ACTIVITY if activity else {}).status_code == 200
    with client.session_transaction() as held:
        assert step_up.KEY not in held  # an activity after the gap does not bring it back
    refused = _guarded(client, headers)
    assert refused.status_code == 403 and refused.get_json()["code"] == "confirm_required"


def test_only_an_activity_request_moves_the_last_activity_and_never_the_start(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, client, headers = _person(app)
    at = _stamp(client)["at"]
    monkeypatch.setattr(step_up, "time", SimpleNamespace(time=lambda: at + 120))
    assert client.get("/api/v1/session", headers=ACTIVITY).status_code == 200
    moved = _stamp(client)
    assert moved["active"] == at + 120 and moved["at"] == at
    monkeypatch.setattr(step_up, "time", SimpleNamespace(time=lambda: at + 200))
    assert client.get("/api/v1/session").status_code == 200  # a background request: no activity
    assert _stamp(client)["active"] == at + 120
    monkeypatch.setattr(step_up, "time", SimpleNamespace(time=lambda: at + 400))  # 280 s after the last activity
    assert _guarded(client, headers).status_code == 200  # without the move it would have been idle for 400 s
    assert _stamp(client)["at"] == at


def test_the_idle_setting_defaults_to_five_minutes_and_is_kept_between_one_and_thirty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert Settings().confirm_idle_minutes == 5
    assert step_up.idle() == 5 * 60
    live.change({"confirm_idle_minutes": 10})
    assert step_up.idle() == 600
    for refused in (0, 31):
        with pytest.raises(Exception):  # noqa: B017 - the setting itself refuses values outside 1..30
            live.change({"confirm_idle_minutes": refused})
    for odd, expected in ((0, 60), (500, 1800), ("x", 300)):
        monkeypatch.setattr(config.settings, "confirm_idle_minutes", odd)
        assert step_up.idle() == expected


def test_an_account_without_a_password_gives_a_role_with_its_second_factor_only(app: Flask) -> None:
    from tests.credential_helpers import unconfirmed

    name, client, headers = _person(app)
    accounts.create(f"{name}b", "maintainer", PASSWORD, must_change=False)
    path, body = f"/api/v1/users/{name}b", {"role": "admin"}
    try:
        with client.session_transaction() as held:
            version = held["version"]

        def without_password(account: Any) -> dict[str, Any]:
            return {key: value for key, value in account.items() if key != "hash"} | {
                "role": "admin", "sign_in_methods": ["github"], "session_version": version}  # fmt: skip

        accounts.storage().change(accounts.USERS, name, without_password)
        unconfirmed(client)
        refused = client.patch(path, json=body, headers=headers)
        assert refused.status_code == 403 and "Ask another administrator" in refused.get_json()["detail"]
        assert _state(client)["methods"] == []

        enrol_totp(name)
        refused = client.patch(path, json=body, headers=headers)
        assert refused.get_json()["code"] == "confirm_required" and refused.get_json()["methods"] == ["totp"]
        assert _state(client)["methods"] == ["totp"]
        assert _confirm(client, headers, "password", password=PASSWORD).status_code == 400
        assert _confirm(client, headers, "totp", code=_code()).status_code == 200
        assert client.patch(path, json=body, headers=headers).status_code == 200
        assert (accounts.get(f"{name}b") or {})["role"] == "admin"
        # what needs the password itself stays closed to this account
        assert client.delete(path, json={}, headers=headers).status_code == 403
    finally:
        accounts.update(f"{name}b", role="viewer")
        accounts.delete(f"{name}b")
