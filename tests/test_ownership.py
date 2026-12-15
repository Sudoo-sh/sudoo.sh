"""Staging and development instances: their exact expiry and their owner (instances/ownership.py,
web/v1/ownership.py). The owner is who made it until someone changes it (INSTANCE_OWNER_CHANGE: the owner and the
project's administrators by default); the expiry warnings go to the owner."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from flask.testing import FlaskClient

from sudoo import accounts
from sudoo.config import live, settings
from sudoo.instances import expiry, ownership, store
from tests.instance_helpers import make_instance, remove

Client = tuple[FlaskClient, dict[str, str]]
MADE: list[str] = []


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    if accounts.get("own2") is None:
        accounts.create("own2", "developer", "basil-harbor-quartz-91", email="own2@example.com")
    yield from remove(MADE)
    live.change({"instance_owner_change": None})


def test_the_owner_is_the_maker_until_changed() -> None:
    assert ownership.owner({"CREATED_BY": "ada"}) == "ada"
    assert ownership.owner({"CREATED_BY": "ada", "OWNER": "own2"}) == "own2"
    assert ownership.owner({}) == ""


def test_who_may_change_follows_the_setting() -> None:
    assert settings.instance_owner_change == "owner_and_admins"
    assert ownership.may_change(is_owner=True, is_admin=False)
    assert ownership.may_change(is_owner=False, is_admin=True)
    assert not ownership.may_change(is_owner=False, is_admin=False)
    live.change({"instance_owner_change": "admins"})
    assert not ownership.may_change(is_owner=True, is_admin=False)
    assert ownership.may_change(is_owner=False, is_admin=True)
    live.change({"instance_owner_change": "off"})
    assert not ownership.may_change(is_owner=True, is_admin=True)


def test_expiry_warnings_go_to_the_owner_not_the_maker() -> None:
    make_instance(MADE, "ow-dev", "development", CREATED_BY="admin1", OWNER="own2")
    assert [user for user, _ in expiry.recipients("ow-dev")] == ["own2"]


def test_the_api_shows_and_changes_the_owner(admin: Client) -> None:
    client, headers = admin
    make_instance(MADE, "ow-dev2", "development", CREATED_BY="admin1", DELETE_AFTER_DAYS="7")
    read = client.get("/api/v1/instances/ow-dev2/ownership").get_json()["data"]
    assert read["owner"] == "admin1" and read["may_change_owner"] and read["timezone"] == settings.timezone
    assert read["expires_at"] is not None and read["warning_days"] == settings.expiry_warning_days
    changed = client.put("/api/v1/instances/ow-dev2/owner", json={"owner": "own2"}, headers=headers)
    assert changed.status_code == 200 and changed.get_json()["data"]["owner"] == "own2"
    assert store.read_env("ow-dev2")["OWNER"] == "own2"
    entry = client.get("/api/v1/audit?limit=3").get_json()["data"][0]
    assert entry["event"] == "instance owner changed" and "admin1 -> own2" in entry["detail"]
    assert client.put("/api/v1/instances/ow-dev2/owner", json={"owner": "nobody9"}, headers=headers).status_code == 404


def test_production_has_no_owner_to_change(admin: Client) -> None:
    client, headers = admin
    make_instance(MADE, "ow-prod", "production", CREATED_BY="admin1")
    assert client.put("/api/v1/instances/ow-prod/owner", json={"owner": "own2"}, headers=headers).status_code == 409


def test_someone_else_cannot_change_the_owner(operator: Client) -> None:
    client, headers = operator
    make_instance(MADE, "ow-dev3", "development", CREATED_BY="admin1")
    assert client.put("/api/v1/instances/ow-dev3/owner", json={"owner": "sync1"}, headers=headers).status_code == 403
    assert client.get("/api/v1/instances/ow-dev3/ownership").get_json()["data"]["may_change_owner"] is False


def test_the_owner_may_hand_it_on(operator: Client) -> None:
    client, headers = operator
    make_instance(MADE, "ow-dev4", "development", CREATED_BY="sync1")
    answer = client.put("/api/v1/instances/ow-dev4/owner", json={"owner": "own2"}, headers=headers)
    assert answer.status_code == 200
