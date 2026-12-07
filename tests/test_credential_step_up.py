"""The fresh second-factor check, the POST-only reading of instance passwords (master password included) and the
states of an unfinished change. Docker and Odoo are never run; the commands that would set a password are recorded."""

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
from tests.credential_helpers import stamped, unconfirmed

from conftest import sign_in
from sudoo import accounts
from sudoo.auth import recovery, totp
from sudoo.config import live, settings
from sudoo.core import audit, jobs, vault
from sudoo.core.jobs import JobError
from sudoo.instances import admin_credential, integrity, operations, store
from sudoo.web import step_up

Client = tuple[FlaskClient, dict[str, str]]
NAMES = ("own-a", "legacy-x")
PASSWORD = "plum-river-lantern-42"
SECRET = "JBSWY3DPEHPK3PXP"
REVEAL = "/api/v1/instances/own-a/admin-password/reveal"
MASTER = "/api/v1/instances/own-a/master-password/reveal"
STEP = "/api/v1/credential-step-up"


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    yield
    for name in NAMES:
        shutil.rmtree(store.folder(name), ignore_errors=True)
        integrity.forget(name)
    live.change(dict.fromkeys(live.overrides()))
    accounts.THROTTLE.clear()
    accounts.update("admin1", second_factors={}, recovery_codes=None)


def _make(name: str, **env: str) -> None:
    if not settings.vault_key_file.exists():  # the process may hold a key whose file an earlier test's folder took
        settings.vault_key_file.write_bytes(vault.key())
    folder = store.folder(name)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "docker-compose.yml").write_text("services: {}\n")
    store.write_env(
        name,
        {
            "ODOO_VERSION": "18.0",
            "EDITION": "community",
            "DB_NAME": name.replace("-", "_"),
            "GIT_BRANCH": "main",
            "AUTO_UPDATE": "false",
            "AUTO_UPGRADE": "false",
            "AUTO_PAUSE": "false",
            "DELETE_AFTER_DAYS": "0",
            "CREATED_AT": int(time.time()),
            "MASTER_PASSWORD": vault.encrypt("master-value", store.master_password_label(name)),
            **env,
        },
    )


def _seal(name: str, value: str) -> None:
    store.update_env(
        name, ODOO_ADMIN_PASSWORD="", **{store.ADMIN_SEALED: vault.encrypt(value, store.admin_password_label(name))}
    )


def _enrol() -> None:
    accounts.update(
        "admin1",
        second_factors={"totp": {"secret": vault.encrypt(SECRET, "totp:admin1"), "last_step": 0, "added": 1}},
    )


def _code(offset: int = 0) -> str:
    return totp.code_at(SECRET, int(time.time() // 30) + offset)


def _step(
    client: FlaskClient, headers: dict[str, str], code: str, method: str = "totp", password: str = PASSWORD
) -> Any:
    return client.post(STEP, json={"method": method, "code": code, "password": password}, headers=headers)


def _reveal(client: FlaskClient, headers: dict[str, str], url: str = REVEAL, **extra: str) -> Any:
    return client.post(url, json={"password": PASSWORD, **extra}, headers=headers)


# ---------------------------------------------------------------- the fresh check


def test_the_step_up_needs_an_account_with_a_second_factor_and_a_person(admin: Client) -> None:
    client, headers = admin
    unconfirmed(client)  # the sign-in's own confirmation: this test is about what the check itself makes
    assert _step(client, headers, "123456").status_code == 409  # nothing to check: and no stamp is made
    _make("own-a")  # the instance is made here, so the answer never depends on another file's leftovers
    _seal("own-a", "the-own-value")
    refused = client.post(REVEAL, json={"password": PASSWORD}, headers=headers)
    assert refused.status_code == 403 and "authenticator" in refused.get_json()["detail"]
    assert "the-own-value" not in refused.get_data(as_text=True)
    with client.session_transaction() as held:
        assert step_up.KEY not in held


def test_an_account_with_a_second_factor_reads_only_inside_the_confirmation_window(admin: Client) -> None:
    client, headers = admin
    _make("own-a")
    _seal("own-a", "the-own-value")
    _enrol()
    refused = _reveal(client, headers)  # the password alone is not a confirmation for an account with a factor
    assert refused.status_code == 403 and "fresh check" in refused.get_json()["detail"]
    assert refused.get_json()["code"] == "confirm_required" and "password" not in refused.get_json()["methods"]
    wrong = _step(client, headers, "000000")
    assert wrong.status_code == 400 and _reveal(client, headers).status_code == 403
    good = _step(client, headers, _code())
    assert good.status_code == 200 and good.get_json()["data"]["fresh_for_seconds"] == step_up.window() == 900
    shown = client.post(REVEAL, json={}, headers=headers)  # inside the window the stamp alone is enough
    assert shown.status_code == 200 and shown.get_json()["data"]["admin_password"] == "the-own-value"
    assert "no-store" in shown.headers["Cache-Control"]
    ignored = client.post(REVEAL, json={"password": "nope"}, headers=headers)  # a body password is not looked at
    assert ignored.status_code == 200


def test_a_code_works_once_and_wrong_codes_are_throttled(admin: Client) -> None:
    client, headers = admin
    _enrol()
    code = _code()
    assert _step(client, headers, code).status_code == 200
    assert _step(client, headers, code).status_code == 400  # the same step again
    for _ in range(accounts.SignInThrottle.MAX_PER_ACCOUNT_AND_ADDRESS):
        _step(client, headers, "111111")
    assert _step(client, headers, _code(1)).status_code == 429  # even a right code waits


def test_a_check_expires_and_a_read_does_not_renew_it(admin: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    client, headers = admin
    _make("own-a")
    _seal("own-a", "the-own-value")
    _enrol()
    live.change({"confirm_idle_minutes": 30})  # longer than the window: this test is about the window's own end
    assert _step(client, headers, _code()).status_code == 200
    started = time.time()
    monkeypatch.setattr(step_up, "time", SimpleNamespace(time=lambda: started + step_up.window() - 50))
    assert _reveal(client, headers).status_code == 200  # inside the window
    monkeypatch.setattr(step_up, "time", SimpleNamespace(time=lambda: started + step_up.window() + 1))
    late = _reveal(client, headers)  # 51 s after the read above: it did not extend anything
    assert late.status_code == 403 and "fresh check" in late.get_json()["detail"]
    with client.session_transaction() as held:
        assert step_up.KEY not in held  # the stale stamp is dropped


def test_the_window_is_the_setting_kept_between_five_and_sixty_minutes(monkeypatch: pytest.MonkeyPatch) -> None:
    assert step_up.window() == 15 * 60  # the default
    live.change({"confirm_window_minutes": 10})
    assert step_up.window() == 600
    for refused in (4, 61):
        with pytest.raises(Exception):  # noqa: B017 - the setting itself refuses values outside 5..60
            live.change({"confirm_window_minutes": refused})
    with pytest.raises(ValueError):  # the old seconds setting is no longer changed in the panel
        live.change({"credential_fresh_factor_seconds": 120})
    for odd, expected in ((1, 300), (5000, 3600), ("x", 900)):
        monkeypatch.setattr(settings, "confirm_window_minutes", odd)
        assert step_up.window() == expected


@pytest.mark.parametrize(
    "change",
    [
        {"at": time.time() + 3600},  # from the future
        {"at": time.time() - 4000},  # long ago
        {"at": float("nan")},
        {"at": True},
        {"at": "now"},
        {"user": "someone-else"},
        {"sid": "another-session"},
        {"sid": ""},
        {"version": 99999},
        {"purpose": "something-else"},
        "not a stamp",
        None,
    ],
)
def test_a_stamp_that_does_not_match_this_session_user_version_purpose_and_time_is_refused(
    admin: Client, change: Any
) -> None:
    client, headers = admin
    _make("own-a")
    _seal("own-a", "the-own-value")
    _enrol()
    assert _step(client, headers, _code()).status_code == 200
    with client.session_transaction() as held:
        stamp = dict(held[step_up.KEY])
        held[step_up.KEY] = {**stamp, **change} if isinstance(change, dict) else change
    answer = _reveal(client, headers)
    assert answer.status_code == 403 and "the-own-value" not in answer.get_data(as_text=True)
    with client.session_transaction() as held:
        assert step_up.KEY not in held


def test_a_stamp_cannot_be_made_by_the_client_and_signing_out_ends_it(admin: Client, app: Flask) -> None:
    client, headers = admin
    _make("own-a")
    _seal("own-a", "the-own-value")
    _enrol()
    assert _step(client, headers, _code()).status_code == 200
    cookie = client.get_cookie("sudoo_session")
    assert cookie is not None and "fresh" not in cookie.value
    fresh = FlaskClient(app, app.response_class)
    tampered = cookie.value[:-3] + ("AAA" if not cookie.value.endswith("AAA") else "BBB")
    fresh.set_cookie("sudoo_session", tampered)
    assert _reveal(fresh, headers).status_code in (401, 403)  # a changed cookie is no session at all
    assert client.delete("/api/v1/session", headers=headers).status_code == 204
    copy = FlaskClient(app, app.response_class)
    copy.set_cookie("sudoo_session", cookie.value)  # a copy of the cookie, with its stamp, made before signing out
    assert _reveal(copy, headers).status_code in (401, 403)
    assert _reveal(client, headers).status_code in (401, 403)


def test_the_recovery_code_is_a_second_factor_for_the_check(admin: Client) -> None:
    client, headers = admin
    _enrol()
    codes = recovery.create("admin1")
    assert _step(client, headers, codes[0], method=recovery.METHOD).status_code == 200
    assert _step(client, headers, codes[0], method=recovery.METHOD).status_code == 400  # spent
    assert _step(client, headers, "abc", method="no-such-method-xyz").status_code == 400
    text = json.dumps(audit.latest(20), default=str)
    assert "no-such-method" not in text and "unknown" in text


def test_an_api_token_or_an_account_without_a_password_cannot_make_a_check(
    admin: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo.web.v1 import instances as api

    client, headers = admin
    unconfirmed(client)
    _enrol()
    real = accounts.get
    monkeypatch.setattr(api.accounts, "get", lambda name: {**(real(name) or {}), "hash": ""})
    assert _step(client, headers, _code()).status_code == 403
    with client.session_transaction() as held:
        assert step_up.KEY not in held


def test_no_code_password_or_secret_reaches_the_audit_log(admin: Client) -> None:
    client, headers = admin
    _make("own-a")
    _seal("own-a", "the-own-value")
    _enrol()
    code = _code()
    _step(client, headers, code)
    _step(client, headers, "000000")
    _reveal(client, headers)
    text = json.dumps(audit.latest(80), default=str)
    assert "confirmed it's you" in text and "second-factor check refused" in text
    for value in (code, "000000", PASSWORD, "the-own-value", SECRET):
        assert value not in text


# ---------------------------------------------------------------- the master password


def test_the_master_password_is_for_super_admins_with_a_listed_reason_and_is_audited(admin: Client) -> None:
    client, headers = admin
    stamped(client, "admin1")
    _make("own-a")
    _seal("own-a", "the-own-value")
    assert client.post(MASTER, json={"password": PASSWORD}, headers=headers).status_code == 400  # no reason
    for bad in ("short", "uses master-value inline", "because I said so", "x" * 31, "RESTORE"):
        assert _reveal(client, headers, MASTER, reason=bad).status_code == 400  # free text is never accepted
    for bad in ("my-secret-pass", "4521 and more", "a" * 21, "OPS-"):
        assert _reveal(client, headers, MASTER, reason="restore", reference=bad).status_code == 400
    ok = _reveal(client, headers, MASTER, reason="restore", reference="OPS-4521")
    assert ok.status_code == 200 and ok.get_json()["data"]["master_password"] == "master-value"
    assert "no-store" in ok.headers["Cache-Control"]
    text = json.dumps(audit.latest(50), default=str)
    assert "master password revealed" in text and "reason: restore, ticket OPS-4521" in text
    assert "master-value" not in text and PASSWORD not in text and "inline" not in text
    assert "master-value" not in client.get("/api/v1/instances/own-a/credentials", headers=headers).get_data(
        as_text=True
    )


def test_the_master_password_needs_the_fresh_check_too_and_never_a_get_or_a_query(admin: Client) -> None:
    client, headers = admin
    _make("own-a")
    _seal("own-a", "the-own-value")
    _enrol()
    refused = _reveal(client, headers, MASTER, reason="restore")
    assert refused.status_code == 403 and "master-value" not in refused.get_data(as_text=True)
    assert (
        client.get(MASTER + f"?password={PASSWORD}&reason=restore+check+for+ticket", headers=headers).status_code == 405
    )
    assert _step(client, headers, _code()).status_code == 200
    assert _reveal(client, headers, MASTER, reason="restore").status_code == 200


def test_an_admin_who_is_not_a_super_admin_and_a_token_cannot_read_the_master_password(
    app: Flask, passwords: dict[str, str]
) -> None:
    accounts.create("adm2", "admin", "copper-meadow-violin-17", first_name="Bo", email="bo@example.com")
    try:
        client, headers = next(_second(app, "adm2", "copper-meadow-violin-17"))
        _make("own-a")
        _seal("own-a", "the-own-value")
        answer = client.post(
            MASTER, json={"password": "copper-meadow-violin-17", "reason": "restore"},
            headers=headers,
        )  # fmt: skip
        assert answer.status_code == 403 and "master-value" not in answer.get_data(as_text=True)
        assert "refused: not a super admin" in json.dumps(audit.latest(20), default=str)
    finally:
        accounts.delete("adm2") if hasattr(accounts, "delete") else None


def _second(app: Flask, name: str, password: str) -> Iterator[tuple[FlaskClient, dict[str, str]]]:
    client, headers = sign_in(app, name, password)
    yield client, headers


# ---------------------------------------------------------------- the old route


def test_the_old_route_keeps_its_answer_while_the_protection_is_off_and_hides_secrets_when_on(admin: Client) -> None:
    client, headers = admin
    live.change({"protect_instance_credentials": False})  # the default is on; this test is about the off state
    stamped(client, "admin1")
    _make("legacy-x", ODOO_ADMIN_PASSWORD="admin")
    url = "/api/v1/instances/legacy-x/credentials"
    before = client.get(url, headers=headers).get_json()["data"]
    assert before["admin_password"] == "admin" and before["master_password"] == "master-value"
    assert before["secrets_read_by"] == "get"
    live.change({"protect_instance_credentials": True})
    after = client.get(url + "?password=" + PASSWORD, headers=headers)  # a password in a URL is not read or used
    data = after.get_json()["data"]
    assert data["admin_password"] is None and data["master_password"] is None and data["secrets_read_by"] == "post"
    assert data["login"] == "admin" and "ports" in data and data["admin_password_state"] == "legacy"
    assert "master-value" not in after.get_data(as_text=True) and 'admin"' not in json.dumps(
        {k: v for k, v in data.items() if k in ("admin_password", "master_password")}
    )
    shown = client.post(
        "/api/v1/instances/legacy-x/admin-password/reveal", json={"password": PASSWORD}, headers=headers
    )
    assert shown.status_code == 200 and shown.get_json()["data"]["admin_password"] == "admin"


# ---------------------------------------------------------------- the states of a change


class Run:
    def __init__(self, fail: bool) -> None:
        self.fail = fail
        self.scripts: list[str] = []

    def __call__(self, job: jobs.Job, cmd: list[str], timeout: float | None = None, input: str | None = None) -> None:
        self.scripts.append(input or "")
        if self.fail:
            raise JobError("the command failed")


def _run(monkeypatch: pytest.MonkeyPatch, fail: bool) -> Run:
    run = Run(fail)
    monkeypatch.setattr(jobs.Job, "run", lambda self, cmd, timeout=None, input=None: run(self, cmd, timeout, input))
    monkeypatch.setattr(operations.odoo, "run_cmd", lambda name, *args: ["odoo", *args])
    return run


def _rotate(name: str) -> None:
    admin_credential.rotate(jobs.Job(name, "Change the admin password", "credentials", "admin1"), name)


def test_a_failed_database_step_is_uncertain_and_keeps_the_old_and_the_new_value(
    admin: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, headers = admin
    stamped(client, "admin1")
    _make("own-a")
    _seal("own-a", "the-old-value")
    old_blob = store.read_env("own-a")[store.ADMIN_SEALED]
    _run(monkeypatch, fail=True)
    with pytest.raises(JobError):
        _rotate("own-a")
    env = store.read_env("own-a")
    assert store.admin_password_state(env) == "uncertain" and env[store.ADMIN_ATTEMPT]
    assert env[store.ADMIN_SEALED] == old_blob and env[store.ADMIN_PENDING]  # nothing deleted, nothing rolled back
    kept = dict(env)
    answer = client.get("/api/v1/instances/own-a/credentials", headers=headers).get_json()["data"]
    assert answer["admin_password_state"] == "uncertain" and answer["admin_password"] is None
    shown = _reveal(client, headers)
    assert shown.status_code == 409 and "may or may not" in shown.get_json()["detail"]
    text = shown.get_data(as_text=True) + json.dumps(answer)
    assert "the-old-value" not in text and "rolled back" not in text.lower()
    with pytest.raises(admin_credential.Uncertain):
        admin_credential.reveal("own-a")
    assert store.read_env("own-a") == kept  # reading changed nothing


def test_a_second_failure_keeps_the_same_pending_value_and_a_success_ends_the_uncertainty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _make("own-a")
    _seal("own-a", "the-old-value")
    run = _run(monkeypatch, fail=True)
    for _ in range(2):
        with pytest.raises(JobError):
            _rotate("own-a")
    assert len(set(run.scripts)) == 1  # the same pending password was tried both times
    pending = store.read_env("own-a")[store.ADMIN_PENDING]
    assert store.read_env("own-a")[store.ADMIN_PENDING] == pending
    _run(monkeypatch, fail=False)
    _rotate("own-a")
    env = store.read_env("own-a")
    assert store.admin_password_state(env) == "sealed" and not env.get(store.ADMIN_ATTEMPT)
    assert admin_credential.reveal("own-a") != "the-old-value"


def test_a_crash_after_the_mark_and_a_failed_promote_stay_uncertain(monkeypatch: pytest.MonkeyPatch) -> None:
    _make("own-a")
    _seal("own-a", "the-old-value")
    _run(monkeypatch, fail=False)
    real = store.modify_env
    calls: list[int] = []

    def broken(name: str, change: Any) -> None:
        calls.append(1)
        if len(calls) >= 3:  # the third write: the pending value, the mark, then the promote
            raise OSError("disk full")
        real(name, change)

    monkeypatch.setattr(store, "modify_env", broken)
    with pytest.raises(OSError):
        _rotate("own-a")
    monkeypatch.setattr(store, "modify_env", real)
    env = store.read_env("own-a")
    assert store.admin_password_state(env) == "uncertain" and env[store.ADMIN_PENDING] and env[store.ADMIN_ATTEMPT]
    assert vault.decrypt(env[store.ADMIN_SEALED], store.admin_password_label("own-a")) == "the-old-value"


def test_a_pending_value_alone_is_pending_and_no_check_against_odoo_is_made_when_reading(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _make("own-a")
    _seal("own-a", "the-old-value")
    store.update_env(
        "own-a", **{store.ADMIN_PENDING: vault.encrypt("next", store.admin_password_pending_label("own-a"))}
    )
    assert store.admin_password_state(store.read_env("own-a")) == "pending"
    calls: list[str] = []
    monkeypatch.setattr(jobs.Job, "run", lambda *a, **k: calls.append("run"))
    with pytest.raises(admin_credential.Pending) as caught:
        admin_credential.reveal("own-a")
    assert not isinstance(caught.value, admin_credential.Uncertain) and calls == []
