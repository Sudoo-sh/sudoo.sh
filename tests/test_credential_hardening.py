"""Password before factor in the credential check, the e-mail code of that check kept apart from the sign-in code, and
the guard on the two settings that decide how instance passwords are protected. No mail is sent and no Odoo is run."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest
from flask.testing import FlaskClient
from tests.credential_helpers import grant_fresh, unconfirmed

from sudoo import accounts
from sudoo.auth import codes, email_code, totp
from sudoo.config import live, settings
from sudoo.core import audit, vault
from sudoo.web import step_up

Client = tuple[FlaskClient, dict[str, str]]
PASSWORD = "plum-river-lantern-42"
SECRET = "JBSWY3DPEHPK3PXP"
STEP = "/api/v1/credential-step-up"
CHALLENGE = "/api/v1/credential-step-up/challenge"
SENSITIVE = {"protect_instance_credentials": True, "confirm_window_minutes": 10}


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    yield
    live.change(dict.fromkeys(live.overrides()))
    accounts.THROTTLE.clear()
    accounts.update("admin1", second_factors={}, recovery_codes=None)
    codes._CODES.clear()


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The codes the panel would have e-mailed (nothing is sent)."""
    mails: list[str] = []
    monkeypatch.setattr(email_code, "mailer", lambda: SimpleNamespace(ready=True))
    monkeypatch.setattr(email_code, "send_code", lambda address, name, code, origin, template: mails.append(code))
    return mails


def _enrol(*kinds: str) -> None:
    factors: dict[str, Any] = {}
    if "totp" in kinds:
        factors["totp"] = {"secret": vault.encrypt(SECRET, "totp:admin1"), "last_step": 0, "added": 1}
    if "email" in kinds:
        factors["email"] = {"added": 1}
    accounts.update("admin1", second_factors=factors)


def _totp(offset: int = 0) -> str:
    return totp.code_at(SECRET, int(time.time() // 30) + offset)


def _step(client: FlaskClient, headers: dict[str, str], code: str, method: str, password: str = PASSWORD) -> Any:
    return client.post(STEP, json={"method": method, "code": code, "password": password}, headers=headers)


def _ask(client: FlaskClient, headers: dict[str, str], password: str = PASSWORD) -> Any:
    return client.post(CHALLENGE, json={"method": "email", "password": password}, headers=headers)


# ---------------------------------------------------------------- password before factor


def test_a_wrong_or_missing_password_is_refused_before_any_code_is_looked_at(admin: Client) -> None:
    client, headers = admin
    unconfirmed(client)  # a session that has not confirmed (the sign-in's own stamp dropped)
    _enrol("totp")
    code = _totp()
    assert client.post(STEP, json={"method": "totp", "code": code}, headers=headers).status_code == 400
    assert _step(client, headers, code, "totp", password="nope").status_code == 400
    stored = accounts.get("admin1")["second_factors"]["totp"]
    assert stored["last_step"] == 0  # the right code was not used up by the refused tries
    with client.session_transaction() as held:
        assert step_up.KEY not in held
    assert _step(client, headers, code, "totp").status_code == 200  # the same code still works with the password


def test_wrong_passwords_are_throttled_and_the_throttle_stops_a_right_one(admin: Client) -> None:
    client, headers = admin
    _enrol("totp")
    for _ in range(accounts.SignInThrottle.MAX_PER_ACCOUNT_AND_ADDRESS):
        assert _step(client, headers, _totp(), "totp", password="nope").status_code == 400
    assert _step(client, headers, _totp(), "totp").status_code == 429


def test_a_wrong_password_sends_no_mail_and_the_right_one_sends_one(admin: Client, sent: list[str]) -> None:
    client, headers = admin
    _enrol("email")
    assert client.post(CHALLENGE, json={"method": "email"}, headers=headers).status_code == 400
    assert _ask(client, headers, "nope").status_code == 400
    assert sent == []
    ok = _ask(client, headers)
    assert ok.status_code == 200 and len(sent) == 1 and "***" in ok.get_json()["data"]["sent_to"]


def test_the_check_and_the_audit_never_hold_a_body_value(admin: Client, sent: list[str]) -> None:
    client, headers = admin
    _enrol("email")
    _ask(client, headers)
    _step(client, headers, sent[0], "email")
    _step(client, headers, "000000", "email", password="a-wrong-secret-word")
    text = json.dumps(audit.latest(50), default=str)
    for value in (sent[0], PASSWORD, "a-wrong-secret-word", "000000"):
        assert value not in text


# ---------------------------------------------------------------- the e-mail code is its own kind


def test_the_step_up_code_works_once_for_the_check_and_leaves_the_sign_in_code_alone(
    admin: Client, sent: list[str]
) -> None:
    client, headers = admin
    _enrol("email")
    pending = codes.new(("admin1", "sign-in"))  # a sign-in code that is waiting for its owner
    assert _ask(client, headers).status_code == 200
    assert _step(client, headers, pending, "email").status_code == 400  # a sign-in code is not a step-up code
    assert codes.check(("admin1", "sign-in"), pending)[0] is True  # and the check did not use it up either
    assert _ask(client, headers).status_code == 429  # the resend limit of this kind (one a minute)
    accounts.THROTTLE.clear()
    good = _step(client, headers, sent[0], "email")
    assert good.status_code == 200
    assert _step(client, headers, sent[0], "email").status_code == 400  # used up


def test_a_step_up_code_does_not_sign_anyone_in_and_does_not_replace_a_sign_in_code(
    admin: Client, sent: list[str]
) -> None:
    client, headers = admin
    _enrol("email")
    waiting = codes.new(("admin1", "sign-in"))
    assert _ask(client, headers).status_code == 200
    step_code = sent[0]
    assert codes.check(("admin1", "sign-in"), step_code)[0] is False  # not accepted where a sign-in code is
    assert codes.check(("admin1", "sign-in"), waiting)[0] is True  # not replaced by the step-up code


def test_five_wrong_codes_use_the_step_up_code_up(admin: Client, sent: list[str]) -> None:
    client, headers = admin
    _enrol("email")
    assert _ask(client, headers).status_code == 200
    with client.session_transaction() as held:
        key = ("admin1", f"{step_up.PURPOSE}:{held['sid']}")
    for _ in range(codes.MAX_TRIES):
        assert codes.check(key, "000000")[0] is False
    assert codes._CODES.get(codes._key(key)) is None  # gone: the right code no longer works
    accounts.THROTTLE.clear()
    assert _step(client, headers, sent[0], "email").status_code == 400


def test_a_step_up_code_asked_for_in_one_session_does_not_work_in_another(
    admin: Client, sent: list[str], app: Any, passwords: dict[str, str]
) -> None:
    from conftest import sign_in

    client, headers = admin
    other, other_headers = sign_in(app, "admin1", passwords["admin"])  # a second session, before the factor exists
    _enrol("email")
    assert _ask(client, headers).status_code == 200
    assert _step(other, other_headers, sent[0], "email").status_code == 400
    assert _step(client, headers, sent[0], "email").status_code == 200


def test_the_sign_in_code_slot_cannot_be_used_through_the_keyed_calls() -> None:
    plugin = email_code.EmailCode(settings)
    with pytest.raises(ValueError):
        plugin.challenge_keyed("admin1", {"email": "a@example.com"}, SimpleNamespace(), ("admin1", "sign-in"))  # type: ignore[arg-type]
    codes.new(("admin1", "sign-in"))
    assert plugin.verify_keyed(("admin1", "sign-in"), "000000") is False


# ---------------------------------------------------------------- the two settings


def _patch(client: FlaskClient, headers: dict[str, str], values: dict[str, Any], **extra: Any) -> Any:
    return client.patch("/api/v1/settings", json={**values, **extra}, headers=headers)


def _fresh(client: FlaskClient, headers: dict[str, str]) -> None:
    assert _step(client, headers, _totp(), "totp").status_code == 200


def test_a_sensitive_setting_is_refused_without_an_enrolled_factor_and_nothing_changes(admin: Client) -> None:
    client, headers = admin
    live.change({"protect_instance_credentials": False})  # the default is on; this test is about the off state
    for body in ({"protect_instance_credentials": True}, {"confirm_window_minutes": 30}):
        answer = _patch(client, headers, body, confirm_password=PASSWORD)
        assert answer.status_code == 403 and "second factor" in answer.get_json()["detail"]
    assert settings.protect_instance_credentials is False and settings.confirm_window_minutes == 15
    reset = client.delete(
        "/api/v1/settings/protect_instance_credentials", json={"confirm_password": PASSWORD}, headers=headers
    )
    assert reset.status_code == 403


def test_with_a_factor_it_needs_the_confirmation_window_and_the_whole_body_waits(admin: Client) -> None:
    client, headers = admin
    live.change({"protect_instance_credentials": False})
    _enrol("totp")
    body = {**SENSITIVE, "idle_hours": 7}
    refused = _patch(client, headers, body, confirm_password=PASSWORD)  # the password alone is not a confirmation
    assert refused.status_code == 403 and refused.get_json()["code"] == "confirm_required"
    assert settings.protect_instance_credentials is False and settings.idle_hours == 6
    _fresh(client, headers)
    mixed = _patch(client, headers, {**body, "confirm_window_minutes": 2})
    assert mixed.status_code == 400  # one bad value: none applied
    assert settings.protect_instance_credentials is False and settings.idle_hours == 6
    ok = _patch(client, headers, body)  # inside the window the stamp alone is enough
    assert ok.status_code == 200, ok.get_json()
    assert settings.protect_instance_credentials is True and settings.confirm_window_minutes == 10
    assert settings.idle_hours == 7


def test_a_reset_is_guarded_the_same_way_and_the_audit_has_only_old_and_new_plain_values(admin: Client) -> None:
    client, headers = admin
    _enrol("totp")
    _fresh(client, headers)
    assert _patch(client, headers, SENSITIVE, confirm_password=PASSWORD).status_code == 200
    url = "/api/v1/settings/confirm_window_minutes"
    assert client.delete("/api/v1/session/confirm", headers=headers).status_code == 204  # "Lock now"
    refused = client.delete(url, json={"confirm_password": PASSWORD}, headers=headers)
    assert refused.status_code == 403 and refused.get_json()["code"] == "confirm_required"
    assert client.delete(url, json={"confirm_password": "nope"}, headers=headers).status_code == 403
    assert settings.confirm_window_minutes == 10  # refused, not reset
    grant_fresh(client, "admin1")  # a new check (the code above is used up)
    assert client.delete(url, headers=headers).status_code == 204
    assert settings.confirm_window_minutes == 15  # a reset is back to the default
    text = json.dumps(audit.latest(60), default=str)
    assert "PROTECT_INSTANCE_CREDENTIALS=False->True" in text or "PROTECT_INSTANCE_CREDENTIALS=True" in text
    assert "CONFIRM_WINDOW_MINUTES=15->10" in text
    assert PASSWORD not in text and "confirm_password" not in text and "nope" not in text


def test_the_stamp_is_not_renewed_by_a_setting_change(admin: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    client, headers = admin
    _enrol("totp")
    _fresh(client, headers)
    started = time.time()
    monkeypatch.setattr(step_up, "time", SimpleNamespace(time=lambda: started + 200))
    assert _patch(client, headers, {"confirm_window_minutes": 5}).status_code == 200  # the window is now 300 s
    monkeypatch.setattr(step_up, "time", SimpleNamespace(time=lambda: started + 301))
    late = _patch(client, headers, {"confirm_window_minutes": 6})
    assert late.status_code == 403  # the first change did not extend the window
    assert settings.confirm_window_minutes == 5


def test_other_settings_need_no_confirmation_and_the_confirmation_field_is_never_a_setting(admin: Client) -> None:
    client, headers = admin
    assert _patch(client, headers, {"idle_hours": 8}).status_code == 200
    assert _patch(client, headers, {"idle_hours": 9}, confirm_password=PASSWORD).status_code == 200
    assert "confirm_password" not in json.dumps(client.get("/api/v1/settings", headers=headers).get_json())
    assert PASSWORD not in json.dumps(audit.latest(30), default=str)


def test_an_account_that_is_not_a_super_admin_cannot_change_them(app: Any) -> None:
    from conftest import sign_in

    accounts.create("adm3", "admin", "copper-meadow-violin-17", first_name="Cy", email="cy@example.com")
    client, headers = sign_in(app, "adm3", "copper-meadow-violin-17")
    live.change({"protect_instance_credentials": False})
    answer = _patch(client, headers, {"protect_instance_credentials": True}, confirm_password="copper-meadow-violin-17")
    assert answer.status_code == 403 and settings.protect_instance_credentials is False


def test_the_step_up_code_is_mailed_with_its_own_template_and_wording(
    admin: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only the step-up check uses "step_up_code"; sign-in and set-up keep theirs. The mail says it does not sign anyone
    in, and its subject and body carry only the code and the request details."""
    from sudoo.auth.base import RequestInfo
    from sudoo.mail.catalog import code_block, details_block
    from sudoo.mail.render import compose

    used: list[str] = []
    monkeypatch.setattr(email_code, "mailer", lambda: SimpleNamespace(ready=True))
    monkeypatch.setattr(email_code, "send_code", lambda address, name, code, origin, template: used.append(template))
    client, headers = admin
    _enrol("email")
    assert _ask(client, headers).status_code == 200
    plugin = email_code.EmailCode(SimpleNamespace())  # type: ignore[arg-type]
    origin = RequestInfo("203.0.113.9", "Mozilla/5.0 Chrome/140.0", 0)
    plugin.challenge("admin1", {"email": "a@example.com"}, origin)  # type: ignore[arg-type]
    assert used == ["step_up_code", "sign_in_code"]
    message = compose(
        "step_up_code",
        {"name": "sam", "code": "123456", "minutes": 10, "code_box": code_block("123456", 10),
         "request": details_block([("When", "now"), ("From", "203.0.113.9"), ("Device", "Chrome")])},
    )  # fmt: skip
    assert message.subject == "123456 is your Sudoo.sh confirmation code"
    assert "does not sign anyone in" in message.text.replace("\n", " ")
    assert "Sign in" not in message.text


def test_the_protection_is_on_by_default_and_is_documented_so() -> None:
    from sudoo.config import Settings

    assert Settings.model_fields["protect_instance_credentials"].default is True
    root = __import__("pathlib").Path(__file__).resolve().parent.parent
    assert "`PROTECT_INSTANCE_CREDENTIALS` | bool | `true`" in (root / "docs/CONFIGURATION.md").read_text()
    assert "PROTECT_INSTANCE_CREDENTIALS=true" in (root / ".env.example").read_text()
    assert "credential protection is on by default" in (root / "CHANGELOG.md").read_text()
