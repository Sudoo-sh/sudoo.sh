"""An instance with its own Odoo admin password (odoo_admin_password_per_instance): created sealed, shown only
inside the caller's "Confirm it's you" window, changed with a recovery state. Docker and Odoo are never run; the commands that
would set the password are recorded instead."""

from __future__ import annotations

import json
import shutil
import time
from collections.abc import Iterator
from typing import Any

import pytest
from flask.testing import FlaskClient
from tests.credential_helpers import grant_fresh, stamped

from sudoo import accounts
from sudoo.config import live, settings
from sudoo.core import audit, jobs, vault
from sudoo.core.jobs import JobError
from sudoo.instances import admin_credential, integrity, operations, store
from sudoo.web.v1 import instances as instances_api

Client = tuple[FlaskClient, dict[str, str]]
NAMES = ("own-a", "own-b", "legacy-x", "legacy-a")
PLAN = {
    "version": "18.0",
    "edition": "community",
    "db_name": "own_a",
    "repo": "",
    "branch": "",
    "created_by": "admin1",
    "auto_update": False,
    "auto_upgrade": False,
    "auto_pause": True,
    "delete_after_days": 3,
}
PASSWORD = "plum-river-lantern-42"  # the test administrator's own password (conftest.passwords)


@pytest.fixture
def admin(admin: Client) -> Client:
    """The administrator with an authenticator app and a fresh second-factor check (secret reads need both)."""
    stamped(admin[0], "admin1")
    return admin


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    yield
    for name in NAMES:
        shutil.rmtree(store.folder(name), ignore_errors=True)
        integrity.forget(name)
    live.change(dict.fromkeys(live.overrides()))
    accounts.THROTTLE.clear()


def _make(name: str, **env: str) -> None:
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


class Stop(Exception):
    pass


def _create_until_files(monkeypatch: pytest.MonkeyPatch, name: str) -> dict[str, str]:  # the .env at that point
    monkeypatch.setattr(operations, "_download_images", lambda job, version: None)
    monkeypatch.setattr(operations, "refresh_addons_path", lambda job, name: None)
    monkeypatch.setattr(operations.events, "publish", lambda topic, key, data=None: None)
    monkeypatch.setattr(jobs.Job, "run_unchecked", lambda self, cmd, timeout=None, input=None: 0)
    # the undo after the stop would call the real gateway (a 15 second wait when an earlier file left it unserved)
    monkeypatch.setattr(operations.gateway, "remove", lambda name: None)
    monkeypatch.setattr(operations.exposure, "remove", lambda name: None)

    seen: dict[str, str] = {}

    def stop(job: jobs.Job, name: str, pull: bool = False) -> None:
        seen.update(store.read_env(name))  # a failed creation removes its files, so the .env is read here
        raise Stop

    monkeypatch.setattr(operations.integrity, "apply", stop)
    plan = {**PLAN, "name": name, "ports": store.reserve_ports({}), "install_modules": False,
            "demo": False, "from_backup": None, "stage": "production"}  # fmt: skip
    with pytest.raises(Stop):
        operations.create(jobs.Job(name, "Create instance", "create", "admin1"), plan)
    return seen


def test_a_new_instance_gets_its_own_sealed_password_when_the_setting_is_on(monkeypatch: pytest.MonkeyPatch) -> None:
    live.change({"odoo_admin_password_per_instance": True})
    first, second = _create_until_files(monkeypatch, "own-a"), _create_until_files(monkeypatch, "own-b")
    for name, env in (("own-a", first), ("own-b", second)):
        assert env["ODOO_ADMIN_PASSWORD"] == "" and env[store.ADMIN_SEALED].startswith(vault.PREFIX)
        own = vault.decrypt(env[store.ADMIN_SEALED], store.admin_password_label(name))
        assert len(own) >= 24 and own != settings.odoo_admin_password
        assert store.admin_password_state(env) == "sealed"
    assert vault.decrypt(first[store.ADMIN_SEALED], store.admin_password_label("own-a")) != vault.decrypt(
        second[store.ADMIN_SEALED], store.admin_password_label("own-b")
    )  # not shared between instances


def test_the_setting_is_read_once_per_creation_so_a_change_mid_job_cannot_split_the_decision(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The step count and the work use one reading: the setting is switched off right after the first read."""
    live.change({"odoo_admin_password_per_instance": True})
    real, reads = operations._own_admin_password, []

    def once_then_off(plan: dict) -> bool:  # type: ignore[type-arg]
        reads.append(1)
        found = real(plan)
        live.change({"odoo_admin_password_per_instance": False})
        return found

    monkeypatch.setattr(operations, "_own_admin_password", once_then_off)
    env = _create_until_files(monkeypatch, "own-a")
    assert len(reads) == 1  # no second read of the live setting in the same job
    assert env["ODOO_ADMIN_PASSWORD"] == "" and env[store.ADMIN_SEALED].startswith(vault.PREFIX)


def test_with_the_setting_off_a_new_instance_is_as_before(monkeypatch: pytest.MonkeyPatch) -> None:
    env = _create_until_files(monkeypatch, "own-a")
    assert store.ADMIN_SEALED not in env and env["ODOO_ADMIN_PASSWORD"] == settings.odoo_admin_password
    assert store.admin_password_state(env) == "legacy"


def test_the_old_answer_keeps_no_secret_for_an_instance_with_its_own_password(admin: Client) -> None:
    client, headers = admin
    _make("own-a")
    _seal("own-a", "the-own-value")
    data = client.get("/api/v1/instances/own-a/credentials", headers=headers).get_json()["data"]
    assert (
        data["admin_password"] is None and data["master_password"] is None and data["admin_password_state"] == "sealed"
    )
    assert "the-own-value" not in json.dumps(data) and "master-value" not in json.dumps(data)
    live.change({"protect_instance_credentials": False})  # the default is on; this test is about the off state
    _make("legacy-x", ODOO_ADMIN_PASSWORD="admin")  # unchanged for an instance of an earlier kind
    old = client.get("/api/v1/instances/legacy-x/credentials", headers=headers).get_json()["data"]
    assert old["admin_password"] == "admin" and old["master_password"] == "master-value"


def test_reveal_needs_the_confirmation_window_and_a_password_alone_is_not_one(admin: Client) -> None:
    client, headers = admin
    _make("own-a")
    _seal("own-a", "the-own-value")
    url = "/api/v1/instances/own-a/admin-password/reveal"
    ok = client.post(url, json={}, headers=headers)  # inside the window: nothing more is asked
    assert ok.status_code == 200 and ok.get_json()["data"]["admin_password"] == "the-own-value"
    assert "no-store" in ok.headers["Cache-Control"]
    assert client.delete("/api/v1/session/confirm", headers=headers).status_code == 204  # "Lock now"
    refused = client.post(url, json={"password": PASSWORD}, headers=headers)  # the account has a second factor
    assert refused.status_code == 403 and refused.get_json()["code"] == "confirm_required"
    assert "the-own-value" not in refused.get_data(as_text=True)
    grant_fresh(client, "admin1")
    assert (
        client.post(
            url, json={"password": PASSWORD}, headers={k: v for k, v in headers.items() if k != "X-CSRF-Token"}
        ).status_code
        == 403
    )


def test_reveal_is_audited_without_the_value_and_refusals_outside_the_window_are_logged(admin: Client) -> None:
    client, headers = admin
    _make("own-a")
    _seal("own-a", "the-own-value")
    url = "/api/v1/instances/own-a/admin-password/reveal"
    assert client.delete("/api/v1/session/confirm", headers=headers).status_code == 204
    for _ in range(accounts.SignInThrottle.MAX_PER_ACCOUNT_AND_ADDRESS):
        assert client.post(url, json={"password": "nope"}, headers=headers).status_code == 403
    grant_fresh(client, "admin1")
    assert client.post(url, json={"password": "nope"}, headers=headers).status_code == 200  # the body is not read
    text = json.dumps(audit.latest(50), default=str)
    assert "admin password revealed" in text and "refused: not confirmed" in text
    assert "the-own-value" not in text and "nope" not in text


def test_reveal_is_refused_for_an_account_without_a_password_and_never_falls_back(
    admin: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, headers = admin
    _make("own-a")
    _seal("own-a", "the-own-value")
    real = accounts.get
    monkeypatch.setattr(instances_api.accounts, "get", lambda name: {**(real(name) or {}), "hash": ""})
    for path in ("reveal", "rotate"):
        answer = client.post(
            f"/api/v1/instances/own-a/admin-password/{path}", json={"password": PASSWORD}, headers=headers
        )
        assert answer.status_code == 403 and "the-own-value" not in answer.get_data(as_text=True)


def test_a_person_without_the_credentials_permission_is_refused(operator: Client) -> None:
    client, headers = operator
    _make("own-a")
    _seal("own-a", "the-own-value")
    for path in ("reveal", "rotate"):
        answer = client.post(
            f"/api/v1/instances/own-a/admin-password/{path}",
            json={"password": "copper-meadow-violin-17"},
            headers=headers,
        )
        assert answer.status_code == 403


def test_reveal_of_a_legacy_instance_gives_its_plain_value_and_an_unfinished_one_is_a_conflict(admin: Client) -> None:
    client, headers = admin
    url = "/api/v1/instances/{}/admin-password/reveal"
    _make("legacy-x", ODOO_ADMIN_PASSWORD="admin")
    assert client.delete("/api/v1/session/confirm", headers=headers).status_code == 204
    assert client.post(url.format("legacy-x"), json={}, headers=headers).status_code == 403  # the confirmation first
    grant_fresh(client, "admin1")
    legacy = client.post(url.format("legacy-x"), json={}, headers=headers)
    assert legacy.status_code == 200 and legacy.get_json()["data"]["admin_password"] == "admin"
    _make("own-a")
    _seal("own-a", "the-own-value")
    store.update_env(
        "own-a", **{store.ADMIN_PENDING: vault.encrypt("next", store.admin_password_pending_label("own-a"))}
    )
    answer = client.post(url.format("own-a"), json={"password": PASSWORD}, headers=headers)
    assert answer.status_code == 409 and "the-own-value" not in answer.get_data(as_text=True)


class Recorder:
    """Stands in for Job.run: records the stdin scripts, and fails the first `fail` calls."""

    def __init__(self, fail: int = 0) -> None:
        self.scripts: list[str] = []
        self.fail = fail

    def __call__(self, job: jobs.Job, cmd: list[str], timeout: float | None = None, input: str | None = None) -> None:
        self.scripts.append(input or "")
        if self.fail:
            self.fail -= 1
            job.write("odoo said: " + (input or ""))  # a log line that would hold the password if it were not masked
            raise JobError("the command failed")


def _rotate(name: str) -> jobs.Job:
    job = jobs.Job(name, "Change the admin password", "credentials", "admin1")
    admin_credential.rotate(job, name)
    return job


def test_rotation_seals_the_new_value_and_never_shows_it(monkeypatch: pytest.MonkeyPatch) -> None:
    _make("own-a")
    _seal("own-a", "the-old-value")
    record = Recorder()
    monkeypatch.setattr(jobs.Job, "run", lambda self, cmd, timeout=None, input=None: record(self, cmd, timeout, input))
    monkeypatch.setattr(operations.odoo, "run_cmd", lambda name, *args: ["odoo", *args])
    job = _rotate("own-a")
    env = store.read_env("own-a")
    new = store.admin_password("own-a", env)
    assert new != "the-old-value" and len(new) >= 24 and store.admin_password_state(env) == "sealed"
    assert env[store.ADMIN_PENDING] == "" and env["ODOO_ADMIN_PASSWORD"] == ""
    assert len(record.scripts) == 1 and new in record.scripts[0]
    assert new not in json.dumps(job.result) and "the-old-value" not in record.scripts[0]
    assert admin_credential.reveal("own-a") == new


def test_a_failed_rotation_leaves_a_known_pending_state_that_the_next_run_finishes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _make("own-a")
    _seal("own-a", "the-old-value")
    record = Recorder(fail=1)
    monkeypatch.setattr(jobs.Job, "run", lambda self, cmd, timeout=None, input=None: record(self, cmd, timeout, input))
    monkeypatch.setattr(operations.odoo, "run_cmd", lambda name, *args: ["odoo", *args])
    job = jobs.Job("own-a", "Change the admin password", "credentials", "admin1")
    with pytest.raises(JobError):
        admin_credential.rotate(job, "own-a")
    env = store.read_env("own-a")
    pending = vault.decrypt(env[store.ADMIN_PENDING], store.admin_password_pending_label("own-a"))
    assert store.admin_password_state(env) == "uncertain"
    assert store.admin_password("own-a", env) == "the-old-value"  # the old value is kept, never overwritten
    with pytest.raises(admin_credential.Pending):
        admin_credential.reveal("own-a")
    assert pending not in "".join(job.log) and "********" in "".join(job.log)  # masked where the command echoed it
    _rotate("own-a")  # the same pending value is applied again and becomes the sealed one
    after = store.read_env("own-a")
    assert store.admin_password_state(after) == "sealed" and admin_credential.reveal("own-a") == pending
    assert record.scripts[0] == record.scripts[1]


def test_rotation_works_for_a_legacy_instance_and_clears_its_plain_value(monkeypatch: pytest.MonkeyPatch) -> None:
    _make("legacy-x", ODOO_ADMIN_PASSWORD="plain-legacy")
    recorder = Recorder()
    monkeypatch.setattr(
        jobs.Job, "run", lambda self, cmd, timeout=None, input=None: recorder(self, cmd, timeout, input)
    )
    monkeypatch.setattr(operations.odoo, "run_cmd", lambda name, *args: ["odoo", *args])
    _rotate("legacy-x")
    env = store.read_env("legacy-x")
    assert env["ODOO_ADMIN_PASSWORD"] == "" and "plain-legacy" not in (store.folder("legacy-x") / ".env").read_text()
    assert store.admin_password_state(env) == "sealed"


def test_the_rotation_route_starts_a_job_after_the_confirmation_and_refuses_a_busy_instance(
    admin: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, headers = admin
    _make("own-a")
    started: list[Any] = []
    monkeypatch.setattr(
        instances_api.jobs,
        "start",
        lambda *a, **k: started.append((a, k)) or jobs.Job("own-a", "x", "credentials", "admin1"),
    )
    url = "/api/v1/instances/own-a/admin-password/rotate"
    assert client.delete("/api/v1/session/confirm", headers=headers).status_code == 204
    assert client.post(url, json={"password": PASSWORD}, headers=headers).status_code == 403 and not started
    grant_fresh(client, "admin1")
    monkeypatch.setattr(instances_api.jobs, "unfinished", lambda name: True)
    assert client.post(url, json={"password": PASSWORD}, headers=headers).status_code == 409 and not started
    monkeypatch.setattr(instances_api.jobs, "unfinished", lambda name: False)
    assert client.post(url, json={"password": PASSWORD}, headers=headers).status_code == 202 and len(started) == 1


def test_a_moved_instance_is_never_given_a_new_sealed_password(monkeypatch: pytest.MonkeyPatch) -> None:
    live.change({"odoo_admin_password_per_instance": True})
    assert operations._own_admin_password({}) is True
    assert operations._own_admin_password({"moved": True}) is False  # its database keeps the passwords it has
    assert operations._own_admin_password({"admin_password": "carried"}) is False


def test_the_env_is_written_whole_and_private_and_changes_do_not_overwrite_each_other() -> None:
    import stat
    import threading

    _make("own-a")
    store.write_env("own-a", {**store.read_env("own-a"), "X": "1"})
    folder = store.folder("own-a")
    assert stat.S_IMODE((folder / ".env").stat().st_mode) == 0o600 and not list(folder.glob(".env.*.tmp"))
    threads = [threading.Thread(target=store.update_env, args=("own-a",), kwargs={f"K{n}": n}) for n in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    env = store.read_env("own-a")
    assert all(env[f"K{n}"] == str(n) for n in range(20)) and env["X"] == "1"  # no change was lost
    assert not list(folder.glob(".env.*.tmp"))


def test_restore_and_test_runs_set_the_sealed_value_not_the_shared_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    live.change({"odoo_admin_password": "shared-marker-value"})
    _make("own-a")
    _seal("own-a", "the-own-value")
    recorder = Recorder()
    monkeypatch.setattr(
        jobs.Job, "run", lambda self, cmd, timeout=None, input=None: recorder(self, cmd, timeout, input)
    )
    monkeypatch.setattr(operations.odoo, "run_cmd", lambda name, *args: ["odoo", *args])
    monkeypatch.setattr(operations, "_record_admin_login", lambda name, db: "admin")
    job = jobs.Job("own-a", "Restore", "restore", "admin1")
    operations._adopt_admin(job, "own-a", "own_a")  # what a restore or a copy of data runs
    assert "the-own-value" in recorder.scripts[0] and "shared-marker-value" not in recorder.scripts[0]
    assert "the-own-value" not in "".join(job.log)


def test_a_creation_that_fails_after_the_password_was_sealed_leaves_no_instance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    live.change({"odoo_admin_password_per_instance": True})
    monkeypatch.setattr(operations.events, "publish", lambda topic, key, data=None: None)
    monkeypatch.setattr(operations.gateway, "remove", lambda name: None)
    monkeypatch.setattr(operations.exposure, "remove", lambda name: None)

    def fail(job: jobs.Job, plan: dict[str, Any]) -> None:
        store.write_env(
            plan["name"], {"X": "1", store.ADMIN_SEALED: vault.encrypt("v", store.admin_password_label("own-a"))}
        )
        raise JobError("the password step failed")

    monkeypatch.setattr(operations, "_create", fail)
    plan = {**PLAN, "name": "own-a", "ports": store.reserve_ports({})}
    with pytest.raises(JobError):
        operations.create(jobs.Job("own-a", "Create instance", "create", "admin1"), plan)
    assert not store.folder("own-a").exists()  # the half-made instance, with its sealed value, is removed


def test_an_account_with_a_second_factor_is_refused_without_a_fresh_check(
    admin: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, headers = admin
    with client.session_transaction() as held:
        held.pop("step_up", None)  # the fixture's fresh check is taken away
    _make("own-a")
    _seal("own-a", "the-own-value")
    monkeypatch.setattr(instances_api.auth, "enrolled", lambda account: ["totp"])
    for path in ("reveal", "rotate"):
        answer = client.post(
            f"/api/v1/instances/own-a/admin-password/{path}", json={"password": PASSWORD}, headers=headers
        )
        assert answer.status_code == 403 and "fresh check" in answer.get_json()["detail"]
        assert "the-own-value" not in answer.get_data(as_text=True)


def _unreadable(name: str, text: str) -> str:
    blob = vault.encrypt(text, "some-other-label")  # cannot be read back under the instance's own label
    store.update_env(name, **{store.ADMIN_PENDING: blob})
    return blob


def _patch_run(monkeypatch: pytest.MonkeyPatch, *, fail: bool) -> None:
    def run(self: jobs.Job, cmd: list[str], timeout: float | None = None, input: str | None = None) -> None:
        if fail:
            raise JobError("the command failed")

    monkeypatch.setattr(jobs.Job, "run", run)
    monkeypatch.setattr(operations.odoo, "run_cmd", lambda name, *args: ["odoo", *args])


def test_an_unreadable_pending_value_is_kept_byte_for_byte_and_only_cleared_after_a_whole_promote(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _make("own-a")
    _seal("own-a", "the-old-value")
    blob = _unreadable("own-a", "lost")
    _patch_run(monkeypatch, fail=True)
    with pytest.raises(JobError):
        _rotate("own-a")
    env = store.read_env("own-a")
    assert env[store.ADMIN_RECOVERY[0]] == blob and not env.get(store.ADMIN_RECOVERY[1])
    assert store.admin_password_state(env) == "uncertain" and env[store.ADMIN_PENDING] != blob
    assert vault.decrypt(env[store.ADMIN_SEALED], store.admin_password_label("own-a")) == "the-old-value"
    with pytest.raises(admin_credential.Pending):
        admin_credential.reveal("own-a")
    _patch_run(monkeypatch, fail=False)
    _rotate("own-a")  # the new pending value is readable: it is applied and promoted
    after = store.read_env("own-a")
    assert store.admin_password_state(after) == "sealed" and not any(after.get(k) for k in store.ADMIN_RECOVERY)
    assert admin_credential.reveal("own-a") not in ("the-old-value", "lost")


def test_a_retry_that_fails_again_keeps_the_recovery_value_and_a_second_unreadable_one_takes_the_next_slot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _make("own-a")
    _seal("own-a", "the-old-value")
    first = _unreadable("own-a", "lost-1")
    _patch_run(monkeypatch, fail=True)
    for _ in range(2):  # a readable pending value is reused: the recovery value is not touched or duplicated
        with pytest.raises(JobError):
            _rotate("own-a")
    env = store.read_env("own-a")
    assert env[store.ADMIN_RECOVERY[0]] == first and not env.get(store.ADMIN_RECOVERY[1])
    second = _unreadable("own-a", "lost-2")
    with pytest.raises(JobError):
        _rotate("own-a")
    env = store.read_env("own-a")
    assert env[store.ADMIN_RECOVERY[0]] == first and env[store.ADMIN_RECOVERY[1]] == second


def test_when_no_recovery_slot_is_free_rotation_stops_and_changes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    _make("own-a")
    _seal("own-a", "the-old-value")
    one = vault.encrypt("lost-1", "some-other-label")
    two = vault.encrypt("lost-2", "some-other-label")
    third = _unreadable("own-a", "lost-3")
    store.update_env("own-a", **{store.ADMIN_RECOVERY[0]: one, store.ADMIN_RECOVERY[1]: two})
    before = (store.folder("own-a") / ".env").read_text()
    _patch_run(monkeypatch, fail=False)
    with pytest.raises(JobError, match="operator"):
        _rotate("own-a")
    assert (store.folder("own-a") / ".env").read_text() == before
    assert store.read_env("own-a")[store.ADMIN_PENDING] == third


def test_a_promote_write_that_fails_keeps_pending_and_recovery_values(monkeypatch: pytest.MonkeyPatch) -> None:
    _make("own-a")
    _seal("own-a", "the-old-value")
    blob = _unreadable("own-a", "lost")
    _patch_run(monkeypatch, fail=True)
    with pytest.raises(JobError):
        _rotate("own-a")
    pending = store.read_env("own-a")[store.ADMIN_PENDING]
    _patch_run(monkeypatch, fail=False)
    real = store.write_env
    calls: list[int] = []

    def broken(name: str, env: Any) -> None:
        calls.append(1)
        raise OSError("disk full")

    monkeypatch.setattr(store, "write_env", broken)
    with pytest.raises(OSError):
        _rotate("own-a")  # the database accepted the password, the promote write failed
    monkeypatch.setattr(store, "write_env", real)
    env = store.read_env("own-a")
    assert calls and env[store.ADMIN_PENDING] == pending and env[store.ADMIN_RECOVERY[0]] == blob
    assert store.admin_password_state(env) == "uncertain"
    assert vault.decrypt(env[store.ADMIN_SEALED], store.admin_password_label("own-a")) == "the-old-value"
    _rotate("own-a")  # the retry applies the same pending value again and promotes it
    assert store.admin_password_state(store.read_env("own-a")) == "sealed"
    assert not any(store.read_env("own-a").get(k) for k in store.ADMIN_RECOVERY)


def test_the_old_answer_and_reveal_stay_closed_while_only_a_recovery_value_is_left(admin: Client) -> None:
    _make("own-a")
    _seal("own-a", "the-old-value")
    store.update_env("own-a", **{store.ADMIN_RECOVERY[0]: vault.encrypt("lost", "some-other-label")})
    assert store.admin_password_state(store.read_env("own-a")) == "uncertain"
    with pytest.raises(admin_credential.Pending):
        admin_credential.reveal("own-a")


class _Guarded:
    """Records the database calls and the key file / .env state around a refused operation."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, name: str) -> None:
        self.called: list[str] = []
        self.name = name
        self.key_file = settings.vault_key_file
        self.saved = self.key_file.read_bytes()
        self.env = (store.folder(name) / ".env").read_text()
        monkeypatch.setattr(jobs.Job, "run", lambda job, cmd, timeout=None, input=None: self.called.append("db"))
        monkeypatch.setattr(operations.odoo, "run_cmd", lambda n, *args: ["odoo", *args])

    def refused(self, monkeypatch: pytest.MonkeyPatch, match: str) -> None:
        with pytest.raises(JobError, match=match):
            _rotate(self.name)
        with pytest.raises(vault.VaultError):
            admin_credential.reveal_master(self.name)
        assert self.called == [] and (store.folder(self.name) / ".env").read_text() == self.env

    def restore(self) -> None:
        self.key_file.write_bytes(self.saved)


@pytest.mark.parametrize("state", ["missing", "short", "long"])
def test_a_missing_or_wrong_sized_key_file_refuses_and_creates_nothing(
    monkeypatch: pytest.MonkeyPatch, state: str
) -> None:
    _make("own-a")
    _seal("own-a", "the-old-value")
    guard = _Guarded(monkeypatch, "own-a")
    try:
        guard.key_file.unlink()
        if state != "missing":
            guard.key_file.write_bytes(b"x" * (31 if state == "short" else 33))
        guard.refused(monkeypatch, "vault key file")
        assert (not guard.key_file.exists()) if state == "missing" else len(guard.key_file.read_bytes()) in (31, 33)
    finally:
        guard.restore()


def test_a_swapped_valid_key_is_refused_with_the_process_cache_and_after_a_restart(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _make("own-a")
    _seal("own-a", "the-old-value")
    guard = _Guarded(monkeypatch, "own-a")
    try:
        guard.key_file.write_bytes(bytes(reversed(guard.saved)))
        guard.refused(monkeypatch, "differs")  # this process still holds the old key
        monkeypatch.setattr(vault, "_KEY", None)  # as after a restart
        guard.refused(monkeypatch, "cannot be decrypted")  # the instance's own ciphertext does not open
        assert vault._KEY is None  # the guard never loaded or created a key for the process
    finally:
        guard.restore()
        monkeypatch.setattr(vault, "_KEY", None)


def test_a_tampered_sealed_or_master_value_refuses(monkeypatch: pytest.MonkeyPatch) -> None:
    _make("own-a")
    _seal("own-a", "the-old-value")
    env = store.read_env("own-a")
    store.update_env("own-a", **{store.ADMIN_SEALED: env[store.ADMIN_SEALED][:-4] + "AAAA"})
    _Guarded(monkeypatch, "own-a").refused(monkeypatch, "cannot be decrypted")
    _make("legacy-a")  # only its master password is there
    store.update_env("legacy-a", MASTER_PASSWORD=store.read_env("legacy-a")["MASTER_PASSWORD"][:-4] + "AAAA")
    _Guarded(monkeypatch, "legacy-a").refused(monkeypatch, "cannot be decrypted")
    _make("legacy-a", MASTER_PASSWORD=vault.encrypt("x", "master-password:another-instance"))  # another label
    _Guarded(monkeypatch, "legacy-a").refused(monkeypatch, "cannot be decrypted")


def test_a_legacy_instance_with_a_valid_master_value_can_rotate_and_one_with_neither_value_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _make("legacy-a")  # no sealed admin value; its master password is sealed under this key and label
    record = Recorder()
    monkeypatch.setattr(jobs.Job, "run", lambda self, cmd, timeout=None, input=None: record(self, cmd, timeout, input))
    monkeypatch.setattr(operations.odoo, "run_cmd", lambda name, *args: ["odoo", *args])
    job = _rotate("legacy-a")
    env = store.read_env("legacy-a")
    assert store.admin_password_state(env) == "sealed" and len(record.scripts) == 1
    assert "master-value" not in "".join(job.log) + json.dumps(job.result) + record.scripts[0]
    assert admin_credential.reveal("legacy-a") not in ("master-value", "")
    _make("legacy-a", MASTER_PASSWORD="")
    store.update_env("legacy-a", MASTER_PASSWORD="")
    before = (store.folder("legacy-a") / ".env").read_text()
    with pytest.raises(JobError, match="cannot be matched"):
        _rotate("legacy-a")
    assert (store.folder("legacy-a") / ".env").read_text() == before and len(record.scripts) == 1


def test_the_guard_and_the_rotation_never_call_the_vault_that_can_create_or_reload_a_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _make("own-a")
    _seal("own-a", "the-old-value")
    blob = vault.encrypt("lost", "some-other-label")
    store.update_env("own-a", **{store.ADMIN_PENDING: blob})  # also exercises the recovery path
    monkeypatch.setattr(jobs.Job, "run", lambda self, cmd, timeout=None, input=None: None)
    monkeypatch.setattr(operations.odoo, "run_cmd", lambda name, *args: ["odoo", *args])

    def boom(*args: object, **kwargs: object) -> None:
        raise AssertionError("the vault was called")

    for function in ("key", "encrypt", "decrypt", "decrypt_bytes"):
        monkeypatch.setattr(vault, function, boom)
    monkeypatch.setattr(vault, "_KEY", None)
    _rotate("own-a")
    env = store.read_env("own-a")
    assert store.admin_password_state(env) == "sealed" and vault._KEY is None
    with pytest.raises(AssertionError):
        vault.key()  # (the replacement is in force, so the test would have failed above otherwise)
    assert admin_credential.reveal("own-a")


def test_the_real_password_step_failing_in_create_stops_before_the_instance_is_reachable_and_removes_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    live.change({"odoo_admin_password_per_instance": True})
    monkeypatch.setattr(operations, "_download_images", lambda job, version: None)
    monkeypatch.setattr(operations, "refresh_addons_path", lambda job, name: None)
    monkeypatch.setattr(operations.events, "publish", lambda topic, key, data=None: None)
    monkeypatch.setattr(jobs.Job, "run_unchecked", lambda self, cmd, timeout=None, input=None: 0)
    monkeypatch.setattr(operations.odoo, "run_cmd", lambda name, *args: ["odoo", *args])
    monkeypatch.setattr(operations.integrity, "apply", lambda job, name, pull=False: None)
    reached: list[str] = []
    monkeypatch.setattr(operations.gateway, "add", lambda name: reached.append("gateway"))
    monkeypatch.setattr(operations.gateway, "remove", lambda name: None)
    monkeypatch.setattr(operations.exposure, "ensure", lambda name: reached.append("exposure"))
    monkeypatch.setattr(operations.exposure, "remove", lambda name: None)
    scripts: list[str] = []

    def run(self: jobs.Job, cmd: list[str], timeout: float | None = None, input: str | None = None) -> None:
        if input and "res.users" in input:  # the password step
            scripts.append(input)
            raise JobError("The admin password could not be set.")

    monkeypatch.setattr(jobs.Job, "run", run)
    plan = {**PLAN, "name": "own-a", "ports": store.reserve_ports({}), "install_modules": False,
            "demo": False, "from_backup": None, "stage": "production"}  # fmt: skip
    with pytest.raises(JobError):
        operations.create(jobs.Job("own-a", "Create instance", "create", "admin1"), plan)
    assert len(scripts) == 1  # the real step ran and failed
    assert reached == []  # no public link and no start before the password was set
    assert not store.folder("own-a").exists()
