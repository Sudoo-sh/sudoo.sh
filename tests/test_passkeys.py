"""Passkeys (auth/passkeys.py): adding, renaming and removing them, signing in with one on its own and as the second
step, the fresh check, and the rules around them: server-side single-use challenges that expire, the exact origin and
RP id, user verification, the sign count, the cap, the PASSKEYS switch, the second-factor rules, rate limits, the
audit log and the e-mails. A software authenticator (tests/passkey_tools.py) plays the browser."""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient
from tests.credential_helpers import SECRET, enrol_totp, grant_fresh, unconfirmed
from tests.passkey_tools import ORIGIN as RP_ORIGIN
from tests.passkey_tools import RP_ID, SoftwareAuthenticator

import sudoo.mail
from sudoo import accounts
from sudoo.auth import passkeys, sign_in_notice, totp
from sudoo.config import live
from sudoo.core import audit
from sudoo.storage import storage

ORIGIN = {"Origin": "http://localhost"}
PASSWORD = "orchid-pebble-summit-73"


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
def panel(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The panel's public address is https://panel.example.com, PASSKEYS is on, nobody waits from earlier tests."""
    monkeypatch.setattr(passkeys, "relying_party", lambda: (RP_ID, RP_ORIGIN))
    monkeypatch.setattr(passkeys.threading, "Thread", NowThread)
    monkeypatch.setattr(sign_in_notice.threading, "Thread", NowThread)
    accounts.THROTTLE.clear()
    live.change({"passkeys": True})
    yield
    live.change(dict.fromkeys(live.overrides()))
    accounts.THROTTLE.clear()


@pytest.fixture
def mailbox(monkeypatch: pytest.MonkeyPatch) -> FakeMailer:
    fake = FakeMailer()
    monkeypatch.setattr(sudoo.mail, "mailer", lambda: fake)
    return fake


def _user(role: str = "developer", language: str | None = None) -> str:
    name = f"pk{time.time_ns() % 10**10}"
    accounts.create(name, role, PASSWORD, email=f"{name}@example.com")
    accounts.update(name, must_change_password=False, **({"language": language} if language else {}))
    return name


def _sign_in(app: Flask, name: str) -> tuple[FlaskClient, dict[str, str]]:
    client = app.test_client()
    answer = client.post("/api/v1/session", json={"username": name, "password": PASSWORD}, headers=ORIGIN)
    assert answer.status_code == 201, answer.get_json()
    return client, {**ORIGIN, "X-CSRF-Token": answer.get_json()["data"]["csrf_token"]}


def _options(client: FlaskClient, headers: dict[str, str]) -> dict[str, Any]:
    """Start adding a passkey; an account that has a second factor (a passkey already) checks it freshly first."""
    name = client.get("/api/v1/session").get_json()["data"]["user"]
    if passkeys.has_any(accounts.get(name)):
        grant_fresh(client, name)
    answer = client.post("/api/v1/account/passkeys/options", json={"password": PASSWORD}, headers=headers)
    assert answer.status_code == 200, answer.get_json()
    return dict(answer.get_json()["data"])


def _add(
    client: FlaskClient, headers: dict[str, str], key: SoftwareAuthenticator | None = None, name: str = "Laptop"
) -> tuple[SoftwareAuthenticator, Any]:
    key = key or SoftwareAuthenticator()
    started = _options(client, headers)
    answer = client.post(
        "/api/v1/account/passkeys",
        json={"ceremony": started["ceremony"], "credential": key.create(started["options"]), "name": name},
        headers=headers,
    )
    return key, answer


def _with_passkey(app: Flask, name: str) -> tuple[FlaskClient, dict[str, str], SoftwareAuthenticator]:
    client, headers = _sign_in(app, name)
    key, answer = _add(client, headers)
    assert answer.status_code == 201, answer.get_json()
    return client, headers, key


def _passkey_sign_in(app: Flask, key: SoftwareAuthenticator, **get: Any) -> tuple[FlaskClient, Any]:
    client = app.test_client()
    started = client.post("/api/v1/session/passkey/options", json={}, headers=ORIGIN).get_json()["data"]
    answer = client.post(
        "/api/v1/session/passkey",
        json={"ceremony": started["ceremony"], "credential": key.get(started["options"], **get)},
        headers=ORIGIN,
    )
    return client, answer


def _events(name: str) -> list[str]:
    return [entry["event"] for entry in audit.latest(40, user=name)]


# ---------------------------------------------------------------- adding


def test_adding_a_passkey_checks_the_password_and_asks_for_user_verification(app: Flask, mailbox: FakeMailer) -> None:
    name = _user()
    client, headers = _sign_in(app, name)
    unconfirmed(client)  # a session that has not confirmed (the sign-in's own stamp dropped)
    url = "/api/v1/account/passkeys/options"
    bare = client.post(url, json={}, headers=headers)  # no factor yet: the password is how this account confirms
    assert bare.status_code == 403 and bare.get_json()["methods"] == ["password"]
    assert client.post(url, json={"password": "wrong-password"}, headers=headers).status_code == 400
    options = _options(client, headers)["options"]
    assert options["rp"] == {"id": RP_ID, "name": "Sudoo.sh"}
    assert options["authenticatorSelection"]["userVerification"] == "required"
    assert options["authenticatorSelection"]["residentKey"] == "required"
    assert options["attestation"] == "none"
    assert name not in options["user"]["id"]  # a random handle, never the user name
    key, answer = _add(client, headers, name="  My   laptop ")
    assert answer.status_code == 201, answer.get_json()
    added = answer.get_json()["data"]
    assert added["name"] == "My laptop" and "public_key" not in added and "credential_id" not in added
    listed = client.get("/api/v1/account/passkeys", headers=headers).get_json()
    assert [p["id"] for p in listed["data"]] == [added["id"]]
    assert listed["meta"] == {"count": 1, "max": 10, "registration_open": True, "available": True}
    assert client.get("/api/v1/account").get_json()["data"]["passkeys"]["count"] == 1
    stored = accounts.get(name)["passkeys"][0]  # type: ignore[index]
    assert stored["credential_id"] == key.cid and stored["sign_count"] == 0
    assert "passkey added" in _events(name)
    assert mailbox.sent[-1]["to"] == f"{name}@example.com"
    assert mailbox.sent[-1]["subject"] == "A passkey was added to your Sudoo.sh account"
    assert "My laptop" in mailbox.sent[-1]["text"]


def test_the_e_mail_is_in_the_accounts_language(app: Flask, mailbox: FakeMailer) -> None:
    name = _user(language="ar")
    _with_passkey(app, name)
    assert mailbox.sent[-1]["subject"] == "أُضيف مفتاح مرور إلى حسابك في Sudoo.sh"


def test_an_account_with_a_second_factor_needs_a_fresh_check_to_add_one(app: Flask) -> None:
    name = _user()
    client, headers = _sign_in(app, name)
    enrol_totp(name)
    refused = client.post("/api/v1/account/passkeys/options", json={"password": PASSWORD}, headers=headers)
    assert refused.status_code == 403
    grant_fresh(client, name)
    assert _add(client, headers)[1].status_code == 201


def test_a_key_that_does_not_verify_the_person_is_refused(app: Flask) -> None:
    client, headers = _sign_in(app, _user())
    _, answer = _add(client, headers, SoftwareAuthenticator(verifies=False))
    assert answer.status_code == 400 and "confirm it is you" in answer.get_json()["detail"]


def test_a_wrong_origin_or_rp_id_is_refused_when_adding(app: Flask) -> None:
    name = _user()
    client, headers = _sign_in(app, name)
    for key in (
        SoftwareAuthenticator(origin="https://evil.example.com"),
        SoftwareAuthenticator(origin="https://panel.example.com:8443"),  # the origin is checked exactly
        SoftwareAuthenticator(origin="http://panel.example.com"),
        SoftwareAuthenticator(rp_id="evil.example.com"),
    ):
        _, answer = _add(client, headers, key)
        assert answer.status_code == 400, answer.get_json()
    assert passkeys.of(accounts.get(name)) == []
    assert "passkey not added" in _events(name)


def test_a_registration_challenge_works_once_and_expires(app: Flask) -> None:
    client, headers = _sign_in(app, _user())
    key = SoftwareAuthenticator()
    started = _options(client, headers)
    body = {"ceremony": started["ceremony"], "credential": key.create(started["options"]), "name": "One"}
    assert client.post("/api/v1/account/passkeys", json=body, headers=headers).status_code == 201
    again = client.post("/api/v1/account/passkeys", json=body, headers=headers)
    assert again.status_code == 409 and again.get_json()["detail"] == passkeys.GONE
    started = _options(client, headers)
    for key_name, doc in storage().all(passkeys.CEREMONIES).items():  # the clock moves past its lifetime
        storage().put(passkeys.CEREMONIES, key_name, {**doc, "expires": time.time() - 1})
    other = SoftwareAuthenticator()
    late = {"ceremony": started["ceremony"], "credential": other.create(started["options"]), "name": "Two"}
    assert client.post("/api/v1/account/passkeys", json=late, headers=headers).status_code == 409


def test_a_ceremony_belongs_to_its_account_and_session(app: Flask) -> None:
    name = _user()
    client, headers = _sign_in(app, name)
    started = _options(client, headers)
    other_client, other_headers = _sign_in(app, name)  # the same account, another session
    body = {"ceremony": started["ceremony"], "credential": SoftwareAuthenticator().create(started["options"]),
            "name": "Stolen"}  # fmt: skip
    assert other_client.post("/api/v1/account/passkeys", json=body, headers=other_headers).status_code == 409
    stranger, stranger_headers = _sign_in(app, _user())
    assert stranger.post("/api/v1/account/passkeys", json=body, headers=stranger_headers).status_code == 409


def test_the_server_keeps_only_a_digest_of_the_ceremony_token(app: Flask) -> None:
    client, headers = _sign_in(app, _user())
    token = _options(client, headers)["ceremony"]
    assert token not in json.dumps(storage().all(passkeys.CEREMONIES))


def test_at_most_the_cap_of_passkeys_per_account(app: Flask) -> None:
    client, headers = _sign_in(app, _user())
    assert passkeys.limit() == 10
    for number in range(10):
        assert _add(client, headers, name=f"Key {number}")[1].status_code == 201
    refused = client.post("/api/v1/account/passkeys/options", json={"password": PASSWORD}, headers=headers)
    assert refused.status_code == 409 and refused.get_json()["detail"] == passkeys.LIMIT


def test_the_cap_is_judged_when_the_passkey_is_stored(app: Flask) -> None:
    live.change({"passkeys_max_per_account": 1})
    name = _user()
    client, headers = _sign_in(app, name)
    started = _options(client, headers)  # under the cap when it starts
    other, other_headers = _sign_in(app, name)
    assert _add(other, other_headers)[1].status_code == 201  # another session reaches the cap meanwhile
    body = {"ceremony": started["ceremony"], "credential": SoftwareAuthenticator().create(started["options"]),
            "name": "Two"}  # fmt: skip
    answer = client.post("/api/v1/account/passkeys", json=body, headers=headers)
    assert answer.status_code == 409 and answer.get_json()["detail"] == passkeys.LIMIT
    assert len(passkeys.of(accounts.get(name))) == 1


def test_the_same_passkey_cannot_be_added_twice(app: Flask) -> None:
    client, headers = _sign_in(app, _user())
    key, answer = _add(client, headers)
    assert answer.status_code == 201
    again = _add(client, headers, key)[1]
    assert again.status_code == 409
    other, other_headers = _sign_in(app, _user())
    assert _add(other, other_headers, key)[1].status_code == 409  # not on another account either


# ---------------------------------------------------------------- the PASSKEYS switch


def test_passkeys_are_off_by_default_and_off_stops_only_new_ones(app: Flask) -> None:
    live.change({"passkeys": None})
    assert passkeys.enabled() is False  # the default
    live.change({"passkeys": True})
    name = _user()
    client, headers, key = _with_passkey(app, name)
    live.change({"passkeys": False})
    refused = client.post("/api/v1/account/passkeys/options", json={"password": PASSWORD}, headers=headers)
    assert refused.status_code == 404
    assert client.post("/api/v1/account/passkeys", json={}, headers=headers).status_code == 404
    assert client.get("/api/v1/account/passkeys").get_json()["meta"]["registration_open"] is False
    assert app.test_client().get("/api/v1/session/options").get_json()["data"]["passkey"] is True  # one still works
    _, signed = _passkey_sign_in(app, key)
    assert signed.status_code == 201  # still signs in
    passkey_id = passkeys.of(accounts.get(name))[0]["id"]
    renamed = client.patch(f"/api/v1/account/passkeys/{passkey_id}", json={"name": "Still mine"}, headers=headers)
    assert renamed.status_code == 200


def test_changing_the_switch_needs_a_super_admin_with_a_fresh_check(
    admin: tuple[FlaskClient, dict[str, str]],
) -> None:
    client, headers = admin
    refused = client.patch("/api/v1/settings", json={"passkeys": False}, headers=headers)
    assert refused.status_code == 403  # the super admin has no second factor yet


# ---------------------------------------------------------------- signing in with a passkey on its own


def test_signing_in_with_a_passkey_alone(app: Flask) -> None:
    name = _user()
    _, _, key = _with_passkey(app, name)
    assert app.test_client().get("/api/v1/session/options").get_json()["data"]["passkey"] is True
    client, answer = _passkey_sign_in(app, key)
    assert answer.status_code == 201, answer.get_json()
    assert answer.get_json()["data"]["user"] == name and answer.get_json()["data"]["restricted"] is None
    stored = passkeys.of(accounts.get(name))[0]
    assert stored["sign_count"] == 1 and stored["last_used"]
    assert "signed in with a passkey" in _events(name)
    assert client.get("/api/v1/session").status_code == 200


def test_a_wrong_origin_or_rp_id_cannot_sign_in(app: Flask) -> None:
    _, _, key = _with_passkey(app, _user())
    for origin, rp_id in (("https://evil.example.com", None), ("https://panel.example.com:444", None),
                          (RP_ORIGIN, "evil.example.com")):  # fmt: skip
        key.origin, key.rp_id = origin, rp_id
        _, answer = _passkey_sign_in(app, key)
        assert answer.status_code == 401 and answer.get_json()["detail"] == passkeys.FAILED
    key.origin, key.rp_id = RP_ORIGIN, None
    accounts.THROTTLE.clear()
    assert _passkey_sign_in(app, key)[1].status_code == 201


def test_a_sign_in_challenge_works_once_and_expires(app: Flask) -> None:
    _, _, key = _with_passkey(app, _user())
    client = app.test_client()
    started = client.post("/api/v1/session/passkey/options", json={}, headers=ORIGIN).get_json()["data"]
    body = {"ceremony": started["ceremony"], "credential": key.get(started["options"])}
    assert client.post("/api/v1/session/passkey", json=body, headers=ORIGIN).status_code == 201
    replay = app.test_client().post("/api/v1/session/passkey", json=body, headers=ORIGIN)
    assert replay.status_code == 401
    started = client.post("/api/v1/session/passkey/options", json={}, headers=ORIGIN).get_json()["data"]
    for key_name, doc in storage().all(passkeys.CEREMONIES).items():
        storage().put(passkeys.CEREMONIES, key_name, {**doc, "expires": time.time() - 1})
    late = {"ceremony": started["ceremony"], "credential": key.get(started["options"])}
    assert app.test_client().post("/api/v1/session/passkey", json=late, headers=ORIGIN).status_code == 401


def test_a_failed_try_uses_the_challenge_up(app: Flask) -> None:
    _, _, key = _with_passkey(app, _user())
    client = app.test_client()
    started = client.post("/api/v1/session/passkey/options", json={}, headers=ORIGIN).get_json()["data"]
    key.origin = "https://evil.example.com"
    bad = {"ceremony": started["ceremony"], "credential": key.get(started["options"])}
    assert client.post("/api/v1/session/passkey", json=bad, headers=ORIGIN).status_code == 401
    key.origin = RP_ORIGIN
    good = {"ceremony": started["ceremony"], "credential": key.get(started["options"])}
    assert client.post("/api/v1/session/passkey", json=good, headers=ORIGIN).status_code == 401


def test_the_user_handle_must_be_the_accounts(app: Flask) -> None:
    _, _, key = _with_passkey(app, _user())
    _, answer = _passkey_sign_in(app, key, handle=b"x" * 32)
    assert answer.status_code == 401


def test_a_sign_count_that_goes_backwards_is_refused_and_written_down(app: Flask) -> None:
    name = _user()
    _, _, key = _with_passkey(app, name)
    assert _passkey_sign_in(app, key)[1].status_code == 201
    assert _passkey_sign_in(app, key)[1].status_code == 201
    key.counter = 0  # a copy of the key that went on from an earlier count: it says 1 again
    _, answer = _passkey_sign_in(app, key)
    assert answer.status_code == 401
    assert "passkey refused: its sign count went backwards (it may have been copied)" in _events(name)
    stored = passkeys.of(accounts.get(name))[0]
    assert stored["sign_count"] == 2 and stored["count_warning"]


def test_a_passkey_that_always_reports_zero_still_works(app: Flask) -> None:
    client, headers = _sign_in(app, _user())
    key, answer = _add(client, headers, SoftwareAuthenticator(counts=False))
    assert answer.status_code == 201
    assert _passkey_sign_in(app, key)[1].status_code == 201
    assert _passkey_sign_in(app, key)[1].status_code == 201


def test_a_disabled_account_cannot_sign_in_with_its_passkey(app: Flask) -> None:
    name = _user()
    _, _, key = _with_passkey(app, name)
    accounts.disable(name, "admin1", "Left the company")
    assert _passkey_sign_in(app, key)[1].status_code == 403


def test_failed_passkey_sign_ins_are_rate_limited(app: Flask) -> None:
    _, _, key = _with_passkey(app, _user())
    key.origin = "https://evil.example.com"
    codes = [_passkey_sign_in(app, key)[1].status_code for _ in range(5)]
    assert codes == [401] * 5
    key.origin = RP_ORIGIN
    client = app.test_client()
    assert client.post("/api/v1/session/passkey/options", json={}, headers=ORIGIN).status_code == 429
    assert client.post("/api/v1/session/passkey", json={}, headers=ORIGIN).status_code == 429


def test_no_passkey_ceremony_without_the_panels_public_address(app: Flask, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(passkeys, "relying_party", lambda: None)
    client = app.test_client()
    assert client.get("/api/v1/session/options").get_json()["data"]["passkey"] is False
    assert client.post("/api/v1/session/passkey/options", json={}, headers=ORIGIN).status_code == 409


def test_the_relying_party_is_the_panels_public_address(monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo import exposure

    monkeypatch.undo()
    for address, expected in (
        ("https://Panel.Example.com/", ("panel.example.com", "https://panel.example.com")),
        ("https://panel.example.com:443", ("panel.example.com", "https://panel.example.com")),
        ("https://panel.example.com:8443/x", ("panel.example.com", "https://panel.example.com:8443")),
        (None, None),
        ("ftp://panel.example.com", None),
    ):
        monkeypatch.setattr(exposure, "address", lambda name, found=address: found)
        assert passkeys.relying_party() == expected


# ---------------------------------------------------------------- the second step after a password


def test_a_passkey_is_the_second_step_after_a_password(app: Flask, mailbox: FakeMailer) -> None:
    name = _user()
    client, headers, key = _with_passkey(app, name)
    fresh = app.test_client()
    first = fresh.post("/api/v1/session", json={"username": name, "password": PASSWORD}, headers=ORIGIN)
    assert first.status_code == 200
    assert [m["name"] for m in first.get_json()["data"]["second_factor"]["methods"]] == ["passkey"]
    started = fresh.post("/api/v1/session/second-factor/passkey/options", json={}, headers=ORIGIN).get_json()["data"]
    assert [c["id"] for c in started["options"]["allowCredentials"]] == [key.cid]
    code = fresh.post("/api/v1/session/second-factor", json={"method": "passkey", "code": "123456"}, headers=ORIGIN)
    assert code.status_code == 401  # a passkey is never a typed code
    done = fresh.post(
        "/api/v1/session/second-factor/passkey/verify",
        json={"ceremony": started["ceremony"], "credential": key.get(started["options"])},
        headers=ORIGIN,
    )
    assert done.status_code == 201, done.get_json()
    assert "Password and passkey" in mailbox.sent[-1]["text"]  # the sign-in e-mail names it


def test_the_second_step_ceremony_belongs_to_that_sign_in(app: Flask) -> None:
    name = _user()
    _, _, key = _with_passkey(app, name)
    one, two = app.test_client(), app.test_client()
    for client in (one, two):
        client.post("/api/v1/session", json={"username": name, "password": PASSWORD}, headers=ORIGIN)
    started = one.post("/api/v1/session/second-factor/passkey/options", json={}, headers=ORIGIN).get_json()["data"]
    other = two.post(
        "/api/v1/session/second-factor/passkey/verify",
        json={"ceremony": started["ceremony"], "credential": key.get(started["options"])},
        headers=ORIGIN,
    )
    assert other.status_code == 401
    alone = app.test_client().post("/api/v1/session/second-factor/passkey/options", json={}, headers=ORIGIN)
    assert alone.status_code == 401  # no sign-in waiting for its second step


def test_wrong_second_step_passkeys_count_like_wrong_codes(app: Flask) -> None:
    name = _user()
    _, _, key = _with_passkey(app, name)
    key.origin = "https://evil.example.com"
    client = app.test_client()
    client.post("/api/v1/session", json={"username": name, "password": PASSWORD}, headers=ORIGIN)
    for _ in range(5):
        started = client.post("/api/v1/session/second-factor/passkey/options", json={}, headers=ORIGIN)
        body = {"ceremony": started.get_json()["data"]["ceremony"],
                "credential": key.get(started.get_json()["data"]["options"])}  # fmt: skip
        assert client.post("/api/v1/session/second-factor/passkey/verify", json=body, headers=ORIGIN).status_code == 401
    assert client.post("/api/v1/session/second-factor/passkey/options", json={}, headers=ORIGIN).status_code == 429
    assert "second factor refused (passkey)" in _events(name)


# ---------------------------------------------------------------- a passkey as the account's second factor


def test_a_passkey_satisfies_require_second_factor(app: Flask) -> None:
    live.change({"require_second_factor": "everyone"})
    name = _user()
    client, headers = _sign_in(app, name)
    assert client.get("/api/v1/session").get_json()["data"]["must_set_up_second_factor"] is True
    assert _add(client, headers)[1].status_code == 201  # the restricted session may add one
    assert client.get("/api/v1/session").get_json()["data"]["restricted"] is None
    passkey_id = passkeys.of(accounts.get(name))[0]["id"]
    grant_fresh(client, name)
    refused = client.delete(f"/api/v1/account/passkeys/{passkey_id}", json={"password": PASSWORD}, headers=headers)
    assert refused.status_code == 400 and "required" in refused.get_json()["detail"]  # the last second factor
    assert passkeys.has_any(accounts.get(name))


def test_the_last_app_cannot_go_while_only_a_passkey_would_stay_unless_allowed(app: Flask) -> None:
    live.change({"require_second_factor": "everyone"})
    name = _user()
    client, headers = _sign_in(app, name)
    _add(client, headers)
    enrol_totp(name)
    grant_fresh(client, name)
    removed = client.delete("/api/v1/account/second-factors/totp", json={"password": PASSWORD}, headers=headers)
    assert removed.status_code == 204  # the passkey stays as the second factor
    passkey_id = passkeys.of(accounts.get(name))[0]["id"]
    grant_fresh(client, name)
    last = client.delete(f"/api/v1/account/passkeys/{passkey_id}", json={"password": PASSWORD}, headers=headers)
    assert last.status_code == 400


def test_a_passkey_is_not_a_backup_method(app: Flask) -> None:
    name = _user()
    _with_passkey(app, name)
    account = accounts.get(name) or {}
    assert not account.get("recovery_codes")


def test_removing_a_passkey_needs_the_confirmation_window(app: Flask, mailbox: FakeMailer) -> None:
    name = _user()
    client, headers, key = _with_passkey(app, name)
    elsewhere, _ = _passkey_sign_in(app, key)
    passkey_id = passkeys.of(accounts.get(name))[0]["id"]
    url = f"/api/v1/account/passkeys/{passkey_id}"
    refused = client.delete(url, json={"password": PASSWORD}, headers=headers)  # a passkey: the password is not enough
    assert refused.status_code == 403 and refused.get_json()["code"] == "confirm_required"
    assert "password" not in refused.get_json()["methods"] and "passkey" in refused.get_json()["methods"]
    grant_fresh(client, name)
    assert client.delete(url, headers=headers).status_code == 204  # inside the window
    assert passkeys.of(accounts.get(name)) == []
    assert elsewhere.get("/api/v1/session").status_code == 401  # other sessions end
    assert "passkey removed" in _events(name)
    assert mailbox.sent[-1]["subject"] == "A passkey was removed from your Sudoo.sh account"
    assert client.delete(url, json={"password": PASSWORD}, headers=headers).status_code == 404


def test_an_administrators_reset_removes_passkeys(app: Flask, admin: tuple[FlaskClient, dict[str, str]]) -> None:
    from tests.credential_helpers import ADMIN_PASSWORD, stamped

    name = _user()
    _with_passkey(app, name)
    client, headers = admin
    stamped(client, "admin1")
    answer = client.delete(
        f"/api/v1/users/{name}/second-factors", json={"confirm_password": ADMIN_PASSWORD}, headers=headers
    )
    assert answer.status_code == 204, answer.get_json()
    assert passkeys.of(accounts.get(name)) == []


def test_the_accounts_list_shows_a_passkey_as_a_second_factor(
    app: Flask, admin: tuple[FlaskClient, dict[str, str]]
) -> None:
    name = _user()
    _with_passkey(app, name)
    client, _ = admin
    users = client.get("/api/v1/users").get_json()["data"]
    assert next(u for u in users if u["name"] == name)["second_factors"] == ["passkey"]


# ---------------------------------------------------------------- renaming


def test_renaming_a_passkey(app: Flask) -> None:
    name = _user()
    client, headers, _ = _with_passkey(app, name)
    passkey_id = passkeys.of(accounts.get(name))[0]["id"]
    url = f"/api/v1/account/passkeys/{passkey_id}"
    assert client.patch(url, json={"name": ""}, headers=headers).status_code == 400
    assert client.patch(url, json={"name": "x" * 65}, headers=headers).status_code == 400
    assert client.patch(url, json={"name": "<b>"}, headers=headers).status_code == 400
    answer = client.patch(url, json={"name": "Work phone"}, headers=headers)
    assert answer.status_code == 200 and answer.get_json()["data"]["name"] == "Work phone"
    assert "passkey renamed" in _events(name)
    stranger, stranger_headers = _sign_in(app, _user())
    assert stranger.patch(url, json={"name": "Mine now"}, headers=stranger_headers).status_code == 404
    assert stranger.delete(url, json={"password": PASSWORD}, headers=stranger_headers).status_code == 404
    assert passkeys.of(accounts.get(name))[0]["name"] == "Work phone"


def test_the_account_routes_need_a_session(app: Flask) -> None:
    client = app.test_client()
    assert client.get("/api/v1/account/passkeys").status_code == 401
    assert client.post("/api/v1/account/passkeys/options", json={}, headers=ORIGIN).status_code == 401
    assert client.post("/api/v1/credential-step-up/passkey/options", json={}, headers=ORIGIN).status_code == 401


# ---------------------------------------------------------------- the fresh check


def test_a_passkey_check_counts_as_a_fresh_second_factor_check(app: Flask) -> None:
    name = _user()
    client, headers, key = _with_passkey(app, name)
    passkey_id = passkeys.of(accounts.get(name))[0]["id"]
    url = f"/api/v1/account/passkeys/{passkey_id}"
    assert client.delete(url, json={"password": PASSWORD}, headers=headers).status_code == 403
    started = client.post("/api/v1/credential-step-up/passkey/options", json={}, headers=headers).get_json()["data"]
    wrong = client.post(
        "/api/v1/credential-step-up/passkey",
        json={"password": "wrong-password", "ceremony": started["ceremony"], "credential": key.get(started["options"])},
        headers=headers,
    )
    assert wrong.status_code == 400  # the password first, as for a code
    started = client.post("/api/v1/credential-step-up/passkey/options", json={}, headers=headers).get_json()["data"]
    checked = client.post(
        "/api/v1/credential-step-up/passkey",
        json={"password": PASSWORD, "ceremony": started["ceremony"], "credential": key.get(started["options"])},
        headers=headers,
    )
    assert checked.status_code == 200, checked.get_json()
    assert checked.get_json()["data"]["fresh_for_seconds"] == 15 * 60
    with client.session_transaction() as held:
        assert held["step_up"]["method"] == "passkey"
    assert client.delete(url, headers=headers).status_code == 204


def test_the_fresh_check_ceremony_works_once_and_in_its_session(app: Flask) -> None:
    name = _user()
    client, headers, key = _with_passkey(app, name)
    started = client.post("/api/v1/credential-step-up/passkey/options", json={}, headers=headers).get_json()["data"]
    body = {"password": PASSWORD, "ceremony": started["ceremony"], "credential": key.get(started["options"])}
    other, signed = _passkey_sign_in(app, key)
    other_headers = {**ORIGIN, "X-CSRF-Token": signed.get_json()["data"]["csrf_token"]}
    assert other.post("/api/v1/credential-step-up/passkey", json=body, headers=other_headers).status_code == 401
    assert client.post("/api/v1/credential-step-up/passkey", json=body, headers=headers).status_code == 401
    assert "second-factor check refused" in _events(name)


def test_the_fresh_check_with_a_passkey_needs_one(app: Flask) -> None:
    client, headers = _sign_in(app, _user())
    assert client.post("/api/v1/credential-step-up/passkey/options", json={}, headers=headers).status_code == 409
    assert client.post("/api/v1/credential-step-up/passkey", json={}, headers=headers).status_code == 409


def test_the_fresh_check_with_the_app_still_works_next_to_a_passkey(app: Flask) -> None:
    name = _user()
    client, headers, _ = _with_passkey(app, name)
    enrol_totp(name)
    code = totp.code_at(SECRET, int(time.time() // 30))
    answer = client.post(
        "/api/v1/credential-step-up", json={"password": PASSWORD, "method": "totp", "code": code}, headers=headers
    )
    assert answer.status_code == 200
