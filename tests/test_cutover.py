"""The cutover checklist of a production upgrade or move (instances/cutover.py, web/v1/cutover.py): the steps of
CUTOVER_CHECKLIST_STEPS, a downtime estimate, ticked by the person and saved in the activity log. "offer" (the
default) never blocks anything; "require" holds the production upgrade or move until a complete checklist was saved
within CUTOVER_CHECKLIST_VALID_HOURS."""

from __future__ import annotations

import time
from collections.abc import Iterator

import pytest
from flask.testing import FlaskClient
from tests.instance_helpers import make_instance, remove

from sudoo.config import live, settings
from sudoo.instances import cutover
from sudoo.storage import storage

Client = tuple[FlaskClient, dict[str, str]]


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    yield
    for key in list(storage().all(cutover.COLLECTION)):
        storage().delete(cutover.COLLECTION, key)
    for key in ("cutover_checklist", "cutover_checklist_steps", "cutover_checklist_valid_hours"):
        live.change({key: None})


def test_defaults_offer_the_five_steps() -> None:
    assert settings.cutover_checklist == "offer"
    assert cutover.steps() == ["downtime", "freeze", "final_backup", "verify", "backout"]
    live.change({"cutover_checklist_steps": "final_backup,notify"})
    assert cutover.steps() == ["final_backup", "notify"]


def test_wrong_steps_are_refused() -> None:
    with pytest.raises(ValueError):
        live.change({"cutover_checklist_steps": "final_backup,shout"})
    with pytest.raises(ValueError):
        live.change({"cutover_checklist_steps": "verify,verify"})


def test_complete_needs_every_step_and_a_downtime_estimate() -> None:
    every = dict.fromkeys(cutover.steps(), True)
    assert cutover.missing({"ticked": every, "downtime_minutes": 30}) == []
    assert cutover.missing({"ticked": {**every, "verify": False}, "downtime_minutes": 30}) == ["verify"]
    assert cutover.missing({"ticked": every, "downtime_minutes": None}) == ["downtime"]
    live.change({"cutover_checklist_steps": "verify"})
    assert cutover.missing({"ticked": {"verify": True}, "downtime_minutes": None}) == []


def test_ready_only_while_fresh_and_for_the_same_operation() -> None:
    now = 1_000_000.0
    saved = {"operation": "upgrade", "complete": True, "saved_at": now - 3600}
    assert cutover.ready(saved, "upgrade", now)
    assert not cutover.ready(saved, "move", now)
    assert not cutover.ready({**saved, "complete": False}, "upgrade", now)
    assert not cutover.ready({**saved, "saved_at": now - 24 * 3600}, "upgrade", now)
    assert cutover.ready({**saved, "saved_at": now - 24 * 3600 + 1}, "upgrade", now)
    assert not cutover.ready(None, "upgrade", now)


def test_refusal_only_when_required() -> None:
    assert cutover.refusal("prod", "upgrade") is None  # offer: never blocks
    live.change({"cutover_checklist": "require"})
    assert "cutover checklist" in (cutover.refusal("prod", "upgrade") or "")
    cutover.save("prod", "upgrade", dict.fromkeys(cutover.steps(), True), 20, "", "admin1")
    assert cutover.refusal("prod", "upgrade") is None
    live.change({"cutover_checklist": "off"})
    assert cutover.refusal("prod", "move") is None


def test_missing_lists_each_step_once_with_the_estimate_first() -> None:
    every = dict.fromkeys(cutover.steps(), True)
    assert cutover.missing({"ticked": {}, "downtime_minutes": None}) == cutover.steps()
    assert cutover.missing({"ticked": {**every, "verify": False}, "downtime_minutes": None}) == ["downtime", "verify"]


def test_a_checklist_without_a_time_is_as_old_as_can_be() -> None:
    doc = {"operation": "upgrade", "complete": True}
    assert not cutover.ready(doc, "upgrade", 24 * 3600 + 0.5)
    assert cutover.ready(doc, "upgrade", 24 * 3600 - 0.5)


def test_refusal_reads_the_time_it_is_given() -> None:
    live.change({"cutover_checklist": "require"})
    cutover.save("prod", "upgrade", dict.fromkeys(cutover.steps(), True), 20, "", "admin1")
    assert cutover.refusal("prod", "upgrade", now=time.time() + 25 * 3600)  # saved more than a day before then


def test_save_keeps_who_and_when_and_what_was_ticked() -> None:
    doc = cutover.save("prod", "move", {"freeze": True, "unknown": True}, 45, "  call the client  ", "admin1")
    assert doc["ticked"] == {"downtime": False, "freeze": True, "final_backup": False, "verify": False,
                             "backout": False}  # fmt: skip
    assert doc["saved_by"] == "admin1" and doc["notes"] == "call the client" and not doc["complete"]
    assert time.time() - doc["saved_at"] < 5
    assert cutover.get("prod") == doc


MADE: list[str] = []


@pytest.fixture(autouse=True)
def made() -> Iterator[None]:
    yield from remove(MADE)


def _production(name: str) -> None:
    make_instance(MADE, name, "production")


def test_the_api_saves_into_the_activity_log(admin: Client) -> None:
    client, headers = admin
    _production("co-prod")
    answer = client.get("/api/v1/instances/co-prod/cutover")
    assert answer.status_code == 200
    assert answer.get_json()["data"]["mode"] == "offer" and answer.get_json()["data"]["saved"] is None
    body = {"operation": "upgrade", "ticked": dict.fromkeys(cutover.steps(), True), "downtime_minutes": 15}
    saved = client.put("/api/v1/instances/co-prod/cutover", json=body, headers=headers)
    assert saved.status_code == 200 and saved.get_json()["data"]["saved"]["complete"]
    entry = client.get("/api/v1/audit?limit=5").get_json()["data"][0]
    assert entry["event"] == "cutover checklist saved" and "upgrade" in entry["detail"]
    wrong = client.put("/api/v1/instances/co-prod/cutover", json={**body, "operation": "fly"}, headers=headers)
    assert wrong.status_code == 400


def test_the_checklist_is_for_production_only(admin: Client) -> None:
    client, headers = admin
    make_instance(MADE, "co-dev", "development")
    body = {"operation": "upgrade", "ticked": {}, "downtime_minutes": 1}
    assert client.put("/api/v1/instances/co-dev/cutover", json=body, headers=headers).status_code == 409


def test_a_viewer_cannot_save(operator: Client) -> None:
    client, headers = operator
    _production("co-prod2")
    body = {"operation": "upgrade", "ticked": {}, "downtime_minutes": 1}
    assert client.put("/api/v1/instances/co-prod2/cutover", json=body, headers=headers).status_code == 403


def test_a_required_checklist_holds_the_production_upgrade(admin: Client) -> None:
    client, headers = admin
    _production("co-prod3")
    live.change({"cutover_checklist": "require"})
    answer = client.post("/api/v1/instances/co-prod3/upgrade/promote", json={"confirm_production": True},
                         headers=headers)  # fmt: skip
    assert answer.status_code == 409 and "cutover checklist" in answer.get_json()["detail"]
