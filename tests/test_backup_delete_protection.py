"""Deleting backups by hand: the newest backup of each instance is never deleted, backups younger than
BACKUP_DELETE_PROTECT_HOURS are refused, and a production instance's backup needs "confirm_production" and a fresh
"Confirm it's you" check, as other production actions do. The panel's own retention is not concerned, and still never
removes the newest backup."""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from typing import Any

import pytest
from flask.testing import FlaskClient
from tests.credential_helpers import grant_fresh, unconfirmed
from tests.test_backups import _backup, _instance

from sudoo import config
from sudoo.config import Settings, live, settings
from sudoo.core.state import STATE
from sudoo.instances import backup_retention, backups, store

Client = tuple[FlaskClient, dict[str, str]]


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    yield
    shutil.rmtree(settings.backups_dir, ignore_errors=True)
    for name in ("shop", "prod"):
        shutil.rmtree(store.folder(name), ignore_errors=True)
        STATE.remove(name)
    live.change(dict.fromkeys(live.overrides()))


def _delete(client: Client, file: str, **body: Any) -> Any:
    flask_client, headers = client
    return flask_client.delete(f"/api/v1/backups/{file}", json=body or None, headers=headers)


def _production(name: str = "prod") -> None:
    _instance(name)
    store.update_env(name, STAGE="production")


def test_the_setting_is_live_documented_and_24_hours_by_default() -> None:
    assert Settings.model_fields["backup_delete_protect_hours"].default == 24
    assert "backup_delete_protect_hours" in config.EDITABLE
    live.change({"backup_delete_protect_hours": 0})
    assert settings.backup_delete_protect_hours == 0
    with pytest.raises(ValueError):
        live.change({"backup_delete_protect_hours": -1})


def test_the_newest_backup_of_an_instance_is_never_deleted_by_hand(admin: Client) -> None:
    _instance("shop")
    older = _backup("shop", "manual", age_hours=72, stamp="20261101-000000")
    newest = _backup("shop", "daily", age_hours=48, stamp="20261102-000000")
    refused = _delete(admin, newest)
    assert refused.status_code == 409, refused.get_json()
    problem = refused.get_json()
    assert problem["code"] == "backup_newest" and "newest backup of shop" in problem["detail"]
    assert (settings.backups_dir / newest).exists()
    assert _delete(admin, older).status_code == 204
    assert not (settings.backups_dir / older).exists()
    assert _delete(admin, newest).status_code == 409  # still the newest, now the only one


def test_a_deleted_instances_last_backup_is_kept_too(admin: Client) -> None:
    last = _backup("shop", "deletion", age_hours=200, stamp="20261101-000000")  # its instance is gone
    assert _delete(admin, last).get_json()["code"] == "backup_newest"


def test_backups_younger_than_the_setting_are_refused(admin: Client) -> None:
    _instance("shop")
    fresh = _backup("shop", "manual", age_hours=2, stamp="20261101-000000")
    _backup("shop", "manual", age_hours=1, stamp="20261102-000000")  # the newest
    refused = _delete(admin, fresh)
    assert refused.status_code == 409
    problem = refused.get_json()
    assert problem["code"] == "backup_too_new" and problem["hours"] == 24 and problem["deletable_at"]
    assert "younger than 24 hours" in problem["detail"]
    live.change({"backup_delete_protect_hours": 1})
    assert _delete(admin, fresh).status_code == 204


def test_zero_switches_the_age_protection_off_but_never_the_newest(admin: Client) -> None:
    _instance("shop")
    live.change({"backup_delete_protect_hours": 0})
    fresh = _backup("shop", "manual", age_hours=0.01, stamp="20261101-000000")
    newest = _backup("shop", "manual", age_hours=0.005, stamp="20261102-000000")
    assert _delete(admin, fresh).status_code == 204
    assert _delete(admin, newest).status_code == 409


def test_a_production_backup_needs_the_production_confirmation_and_a_fresh_check(admin: Client) -> None:
    _production()
    old = _backup("prod", "manual", age_hours=72, stamp="20261101-000000")
    _backup("prod", "daily", age_hours=48, stamp="20261102-000000")
    unconfirmed_answer = _delete(admin, old)
    assert unconfirmed_answer.status_code == 400 and "confirm_production" in unconfirmed_answer.get_json()["detail"]
    unconfirmed(admin[0])
    not_fresh = _delete(admin, old, confirm_production=True)
    assert not_fresh.status_code == 403 and not_fresh.get_json()["code"] == "confirm_required"
    assert (settings.backups_dir / old).exists()
    grant_fresh(admin[0], "admin1")
    assert _delete(admin, old, confirm_production=True).status_code == 204


def test_the_list_says_which_backups_are_protected_and_production(admin: Client) -> None:
    _production()
    old = _backup("prod", "manual", age_hours=72, stamp="20261101-000000")
    fresh = _backup("prod", "manual", age_hours=2, stamp="20261102-000000")
    newest = _backup("prod", "daily", age_hours=1, stamp="20261103-000000")
    listed = {b["file"]: b for b in admin[0].get("/api/v1/backups").get_json()["data"]}
    assert listed[old]["production"] is True and listed[old]["delete_refusal"] is None
    assert listed[fresh]["delete_refusal"]["code"] == "backup_too_new"
    assert listed[newest]["delete_refusal"]["code"] == "backup_newest"


def test_retention_never_removes_the_newest_backup() -> None:
    _instance("shop")
    live.change({"backup_retention": True, "backup_keep_manual_days": 1})
    old = _backup("shop", "manual", age_hours=24 * 40, stamp="20261001-000000")
    newest = _backup("shop", "manual", age_hours=24 * 30, stamp="20261002-000000")
    doomed = {b["file"] for b in backup_retention.plan()}
    assert old in doomed and newest not in doomed
    assert backups.all_backups()[0]["file"] == newest
