"""The API for an instance that does not run Odoo: what is listed works, everything else says it is not supported."""

# ruff: noqa: F401, F811 - `world` is a fixture of another file
from __future__ import annotations

from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient
from tests.test_framework_lifecycle import NAME, World, world

from sudoo.core import jobs
from sudoo.core.jobs import Job
from sudoo.instances import backups, built_code, operations, store
from sudoo.web import framework_gate
from sudoo.web.framework_gate import ACTIONS, ALLOWED, INSTANCE

Client = tuple[FlaskClient, dict[str, str]]


def test_reading_what_is_listed_works(admin: Client, world: World) -> None:
    for method, rest in sorted(ALLOWED):
        if method == "GET":
            answer = admin[0].get(f"/api/v1/instances/{NAME}{rest}")
            assert answer.status_code == 200, (rest, answer.json)
    assert world.docker_calls() == []


def test_everything_else_is_not_supported(app: Flask, admin: Client, world: World) -> None:
    asked = 0
    values = {"name": NAME, "index": 0}
    for rule in app.url_map.iter_rules():
        if not rule.rule.startswith(INSTANCE):
            continue
        for method in sorted((rule.methods or set()) - {"HEAD", "OPTIONS"}):
            if (method, rule.rule.removeprefix(INSTANCE)) in ALLOWED:
                continue
            path = app.url_map.bind("localhost").build(
                rule.endpoint, {key: values.get(key, "x") for key in rule.arguments}, method=method
            )
            answer = admin[0].open(path, method=method, json={}, headers=admin[1])
            assert (answer.status_code, answer.json["detail"]) == (404, "Sample instances do not support this."), path
            asked += 1
    assert asked > 40


@pytest.mark.parametrize(
    "action",
    ["upgrade", "switch-branch", "connect-repository", "update-images", "change-engine", "unblock", "install-modules"],
)
def test_actions_only_odoo_has(admin: Client, world: World, action: str) -> None:
    answer = admin[0].post(f"/api/v1/instances/{NAME}/actions/{action}", json={}, headers=admin[1])
    assert answer.status_code == 404 and "do not support" in answer.json["detail"]


def test_the_actions_every_instance_has(admin: Client, world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo.web.v1 import instances

    monkeypatch.setattr(instances, "_built", lambda name: True)
    started: dict[str, Any] = {}

    def start(name: str, title: str, kind: str, fn: Any, *args: Any, **more: Any) -> Job:
        started[more["request_key"]] = fn
        return Job(name, title, kind, more["user"])

    monkeypatch.setattr(jobs, "start", start)
    monkeypatch.setattr(instances, "_releases", lambda name, data: {"web": "v2"})
    saved = {"file": "sampleone__site__20260101-000000__manual.zip", "db": "site", "kind": "manual", "created": 1.0}
    monkeypatch.setattr(backups, "own_backups", lambda name, kinds=(): [saved])
    monkeypatch.setattr(backups, "rollback_snapshot", lambda name: [saved])
    monkeypatch.setattr(built_code, "refresh_problem", lambda name: None)
    for action in sorted(ACTIONS):
        body = {"confirm": NAME} if action == "delete" else {}
        answer = admin[0].post(f"/api/v1/instances/{NAME}/actions/{action}", json=body, headers=admin[1])
        assert answer.status_code == 202, (action, answer.json)
    assert set(started.values()) == {
        operations.wake, operations.restart, operations.pause, operations.switch_off, operations.update_code,
        operations.backup, operations.restore, operations.rollback, operations.repair, operations.delete, operations.change_release,
        built_code.refresh,
    }  # fmt: skip
    other = {"file": "other__site__20260101-000000__manual.zip"}
    assert admin[0].post(f"/api/v1/instances/{NAME}/actions/restore", json=other, headers=admin[1]).status_code == 409


def test_who_may_not_see_it_is_not_told(admin: Client, world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    asked = []

    def sees(user: Any, name: str) -> bool:
        asked.append(name)
        return False

    monkeypatch.setattr(framework_gate.access, "sees_instance", sees)
    answer = admin[0].get(f"/api/v1/instances/{NAME}/upgrade")
    assert NAME in asked and "do not support" not in str(answer.json)
    assert store.exists(NAME)


def test_the_resources_answer_only_that_there_is_no_advice(admin: Client, world: World) -> None:
    """Its Settings tab says so (ResourcesCard.tsx RightSizeNote); nothing of the Odoo resources is told."""
    answer = admin[0].get(f"/api/v1/instances/{NAME}/resources")
    assert answer.status_code == 200, answer.json
    data = answer.json["data"]
    assert set(data) == {"right_size"} and data["right_size"]["reason"] == "not_adjustable"
    assert world.docker_calls() == []
