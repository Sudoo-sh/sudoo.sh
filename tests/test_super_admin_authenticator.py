"""SUPER_ADMIN_REQUIRES_AUTHENTICATOR (auth.needs_authenticator, web/signin.py restriction, web/v1/account.py): a super
admin must have the authenticator app itself. Without it (even with a passkey or the e-mail code) a sign-in opens only
the restricted session that sets it up; removing it is refused; an administrator who is not a super admin is not
affected; turned off, super admins follow REQUIRE_SECOND_FACTOR like everyone else. Also SIGN_IN_CONFIRMS."""

from __future__ import annotations

import time
from collections.abc import Iterator
from typing import Any

import pytest
from flask import Flask
from tests.credential_helpers import enrol_totp, grant_fresh

from conftest import sign_in
from sudoo import accounts, auth
from sudoo.config import Settings, live
from sudoo.web import signin, step_up

PASSWORD = "orchid-pebble-summit-73"
NEEDED = "Super admins must set up an authenticator app."


MADE: list[str] = []


@pytest.fixture(autouse=True)
def rule_on() -> Iterator[None]:
    live.change({"super_admin_requires_authenticator": True})
    yield
    live.change({"super_admin_requires_authenticator": None, "sign_in_confirms": None})
    while MADE:  # the shared super admin stays the last one for the other tests
        name = MADE.pop()
        accounts.update(name, role="viewer")
        accounts.delete(name)


def _person(role: str = "super_admin", **fields: Any) -> str:
    name = f"sa{time.time_ns() % 10**10}"
    accounts.create(name, role, PASSWORD, must_change=False, email=f"{name}@example.com")
    MADE.append(name)
    if fields:
        accounts.update(name, **fields)
    return name


PASSKEY = {"id": "pk1", "credential_id": "Y3JlZA", "public_key": "a2V5", "sign_count": 0, "name": "Laptop",
           "transports": [], "added": 1, "last_used": None}  # fmt: skip


def test_the_setting_is_on_by_default() -> None:
    assert Settings.model_fields["super_admin_requires_authenticator"].default is True
    assert Settings.model_fields["sign_in_confirms"].default is True


def test_passkey_only_and_e_mail_code_only_super_admins_must_set_up_the_app(app: Flask) -> None:
    with app.test_request_context():
        with_passkey = accounts.get(_person(passkeys=[PASSKEY])) or {}
        with_email = accounts.get(_person(second_factors={"email": {"added": 1}})) or {}
        assert auth.has_second_factor(with_passkey)
        for account in (with_passkey, with_email):
            assert auth.needs_authenticator(account)
            assert signin.restriction(account, "password") == "second_factor"
            assert signin.restriction(account, "passkey") == "second_factor"


def test_a_super_admin_without_the_app_signs_in_to_a_restricted_session(app: Flask) -> None:
    name = _person()
    client, headers = sign_in(app, name, PASSWORD)
    me = client.get("/api/v1/session").get_json()["data"]
    assert me["restricted"] == "second_factor" and me["must_set_up_authenticator"] is True
    refused = client.get("/api/v1/instances")
    assert refused.status_code == 403 and refused.get_json()["detail"] == NEEDED
    account = client.get("/api/v1/account").get_json()["data"]
    assert account["authenticator_required"] is True and account["authenticator_needed"] is True
    with client.session_transaction() as held:
        assert step_up.KEY not in held  # a restricted session is not confirmed by the sign-in


def test_setting_up_the_app_lifts_the_restriction(app: Flask) -> None:
    name = _person()
    client, headers = sign_in(app, name, PASSWORD)
    enrol_totp(name)
    with app.test_request_context():
        assert signin.restriction(accounts.get(name) or {}, "password") is None


def test_a_super_admin_with_the_app_and_extras_is_not_restricted(app: Flask) -> None:
    name = _person(passkeys=[PASSKEY])
    enrol_totp(name)
    with app.test_request_context():
        account = accounts.get(name) or {}
        assert not auth.needs_authenticator(account)
        assert signin.restriction(account, "passkey") is None


def test_an_administrator_who_is_not_a_super_admin_is_not_affected(app: Flask) -> None:
    name = _person("admin", passkeys=[PASSKEY])
    with app.test_request_context():
        account = accounts.get(name) or {}
        assert not auth.needs_authenticator(account)
        assert signin.restriction(account, "passkey") is None
    plain = _person("admin")
    client, _ = sign_in(app, plain, PASSWORD)
    assert client.get("/api/v1/instances").status_code == 200
    assert client.get("/api/v1/account").get_json()["data"]["authenticator_required"] is False


def test_making_an_account_super_admin_applies_at_its_next_sign_in(app: Flask) -> None:
    name = _person("admin")
    client, _ = sign_in(app, name, PASSWORD)
    assert client.get("/api/v1/instances").status_code == 200
    accounts.update(name, role="super_admin")
    again, _ = sign_in(app, name, PASSWORD)
    refused = again.get("/api/v1/instances")
    assert refused.status_code == 403 and refused.get_json()["detail"] == NEEDED


def test_removing_the_app_is_refused_for_a_super_admin(app: Flask) -> None:
    name = _person()
    live.change({"super_admin_requires_authenticator": False})
    client, headers = sign_in(app, name, PASSWORD)  # signed in before any factor: no second step to pass here
    live.change({"super_admin_requires_authenticator": True})
    accounts.update(name, passkeys=[PASSKEY])  # a passkey too: the rule is about the app, not about any factor
    enrol_totp(name)
    grant_fresh(client, name)
    refused = client.delete("/api/v1/account/second-factors/totp", headers=headers)
    assert refused.status_code == 400 and "authenticator app" in refused.get_json()["detail"]
    assert "totp" in (accounts.get(name) or {}).get("second_factors", {})
    live.change({"super_admin_requires_authenticator": False})
    grant_fresh(client, name)
    assert client.delete("/api/v1/account/second-factors/totp", headers=headers).status_code == 204


def test_the_setting_off_restores_the_earlier_behaviour(app: Flask) -> None:
    live.change({"super_admin_requires_authenticator": False})
    name = _person(passkeys=[PASSKEY])
    with app.test_request_context():
        assert not auth.needs_authenticator(accounts.get(name) or {})
    plain = _person()
    client, _ = sign_in(app, plain, PASSWORD)
    me = client.get("/api/v1/session").get_json()["data"]
    assert me["restricted"] is None and me["must_set_up_authenticator"] is False
    assert client.get("/api/v1/instances").get_json().get("detail") != NEEDED
    assert client.get("/api/v1/account").get_json()["data"]["authenticator_required"] is False


def test_sign_in_confirms_can_be_turned_off(app: Flask) -> None:
    live.change({"super_admin_requires_authenticator": False})
    name = _person("admin")
    client, _ = sign_in(app, name, PASSWORD)
    with client.session_transaction() as held:
        assert held[step_up.KEY]["method"] == "password"  # no factor: the password confirms
    live.change({"sign_in_confirms": False})
    again, _ = sign_in(app, name, PASSWORD)
    with again.session_transaction() as held:
        assert step_up.KEY not in held
