"""Moving a whole project to another server (projects/move.py): the order, the one-at-a-time lock, the start time,
resume after an interruption, the rollback, move back. The servers package is replaced by a fake driver that only
records where each instance is: these tests prove the state machine and its wiring, not a real backup, restore or
routing."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from sudoo import projects
from sudoo.config import live
from sudoo.core import audit
from sudoo.instances import stages
from sudoo.projects import move
from sudoo.storage import storage

STAGE = {"acme-dev": stages.DEVELOPMENT, "acme-qa": stages.STAGING, "acme-main": stages.PRODUCTION}


class Fake(move.Driver):
    def __init__(self) -> None:
        self.where = dict.fromkeys(STAGE, "main")
        self.calls: list[tuple[str, str]] = []
        self.fail: set[tuple[str, str]] = set()  # (instance, server) that cannot be moved
        self.reasons: list[str] = []
        self.users: set[str] = set()

    def server_of(self, name: str) -> str:
        return self.where[name]

    def blockers(self, names: list[str], server_id: str) -> list[str]:
        return self.reasons

    def move(self, name: str, server_id: str, confirm_production: bool, user: str) -> None:
        self.calls.append((name, server_id))
        self.users.add(user)
        if (name, server_id) in self.fail:
            raise RuntimeError(f"{name} did not start on {server_id}")
        self.where[name] = server_id


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> Iterator[Fake]:
    driver = Fake()
    live.change({"project_move": True})
    monkeypatch.setattr(move, "driver", driver)
    monkeypatch.setattr(projects, "get", lambda pid: {"id": pid} if pid == "acme" else None)
    monkeypatch.setattr(projects, "instances", lambda pid, known=None: list(STAGE) if pid == "acme" else [])
    monkeypatch.setattr(projects, "stage_of_instance", lambda name: STAGE[name])
    yield driver
    live.change(dict.fromkeys(live.overrides()))
    for key in list(storage().all(move.COLLECTION)):
        storage().delete(move.COLLECTION, key)


def test_development_and_staging_move_first_and_production_last(fake: Fake) -> None:
    plan = move.request("acme", "s2", "yousef", confirm_production=True)
    assert [s["instance"] for s in plan["steps"]] == ["acme-dev", "acme-qa", "acme-main"]
    done = move.run(plan["id"])
    assert done["state"] == "done" and fake.calls == [("acme-dev", "s2"), ("acme-qa", "s2"), ("acme-main", "s2")]
    assert set(fake.where.values()) == {"s2"}
    assert fake.users == {"yousef"}  # the package is told whose move it is


def test_production_needs_an_explicit_confirmation_and_one_move_runs_at_a_time(fake: Fake) -> None:
    with pytest.raises(move.MoveError, match="production"):
        move.request("acme", "s2", "yousef")
    move.request("acme", "s2", "yousef", confirm_production=True)
    with pytest.raises(move.MoveError, match="already") as busy:
        move.request("acme", "s3", "yousef", confirm_production=True)
    assert busy.value.status == 409


def test_it_refuses_a_split_project_the_same_server_unknown_projects_and_blockers(fake: Fake) -> None:
    fake.where["acme-qa"] = "s2"
    with pytest.raises(move.MoveError, match="one server"):
        move.request("acme", "s3", "yousef", confirm_production=True)
    fake.where["acme-qa"] = "main"
    with pytest.raises(move.MoveError, match="already"):
        move.request("acme", "main", "yousef", confirm_production=True)
    with pytest.raises(move.MoveError) as missing:
        move.request("nobody", "s2", "yousef")
    assert missing.value.status == 404
    fake.reasons = ["Not enough memory on s2."]
    with pytest.raises(move.MoveError, match="Not enough memory"):
        move.request("acme", "s2", "yousef", confirm_production=True)
    assert fake.calls == []


def test_a_move_waits_for_its_time_and_can_be_cancelled_until_it_starts(fake: Fake) -> None:
    plan = move.request("acme", "s2", "yousef", when=2_000_000_000, confirm_production=True, now=1_999_999_000)
    assert move.run(plan["id"], now=1_999_999_500)["state"] == "planned" and fake.calls == []
    assert move.tick(now=1_999_999_500) == []
    assert move.cancel(plan["id"], "yousef")["state"] == "cancelled"
    assert move.active("acme") is None
    with pytest.raises(move.MoveError):
        move.cancel(plan["id"], "yousef")
    again = move.request("acme", "s2", "yousef", when=2_000_000_000, confirm_production=True, now=1_999_999_000)
    assert move.tick(now=2_000_000_001) == [again["id"]] and fake.calls[0] == ("acme-dev", "s2")


def test_a_failed_step_moves_the_switched_instances_back_in_reverse_order(fake: Fake) -> None:
    fake.fail.add(("acme-main", "s2"))
    plan = move.request("acme", "s2", "yousef", confirm_production=True)
    done = move.run(plan["id"])
    assert done["state"] == "rolled_back" and "acme-main did not start" in done["error"]
    assert fake.calls == [
        ("acme-dev", "s2"),
        ("acme-qa", "s2"),
        ("acme-main", "s2"),
        ("acme-qa", "main"),
        ("acme-dev", "main"),
    ]
    assert set(fake.where.values()) == {"main"}
    assert fake.users == {"yousef"}  # moving back is for the same person
    assert [s["state"] for s in done["steps"]] == ["back", "back", "failed"]
    assert move.active("acme") is None  # the project can be moved again


def test_when_moving_back_fails_too_the_steps_say_where_each_instance_is(fake: Fake) -> None:
    fake.fail.update({("acme-qa", "s2"), ("acme-dev", "main")})
    done = move.run(move.request("acme", "s2", "yousef", confirm_production=True)["id"])
    assert done["state"] == "needs_attention"
    assert fake.where["acme-dev"] == "s2" and "moving back failed" in done["steps"][0]["error"]
    assert audit.latest(limit=5)[0]["event"].startswith("project move")


def test_an_interrupted_move_resumes_without_moving_an_instance_twice(fake: Fake) -> None:
    plan = move.request("acme", "s2", "yousef", confirm_production=True)
    stored = move.get(plan["id"]) or {}
    stored["state"] = "running"
    stored["steps"][0]["state"] = "moved"
    stored["steps"][1]["state"] = "moving"  # the panel stopped while this one moved, and it did arrive
    fake.where["acme-dev"] = fake.where["acme-qa"] = "s2"
    storage().put(move.COLLECTION, plan["id"], stored)
    done = move.run(plan["id"])
    assert done["state"] == "done" and fake.calls == [("acme-main", "s2")]


def test_move_back_is_a_new_move_to_the_earlier_server(fake: Fake) -> None:
    first = move.run(move.request("acme", "s2", "yousef", confirm_production=True)["id"])
    with pytest.raises(move.MoveError, match="no such"):
        move.move_back("missing", "yousef")
    back = move.move_back(first["id"], "yousef")
    assert back["target"] == "main" and move.run(back["id"])["state"] == "done"
    assert set(fake.where.values()) == {"main"}
    with pytest.raises(move.MoveError, match="latest"):
        move.move_back(first["id"], "yousef")


# ---------------------------------------------------------------- the routes


def test_the_routes_need_instances_move_and_the_package(
    fake: Fake, admin: tuple[Any, dict[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    from conftest import sign_in  # noqa: PLC0415
    from sudoo import accounts, premium  # noqa: PLC0415

    client, headers = admin
    monkeypatch.setattr(projects, "ID_RE", __import__("re").compile(r"^acme$"))
    monkeypatch.setattr("sudoo.projects.access.sees_project", lambda user, project: True)
    monkeypatch.setattr("sudoo.projects.access.sees_instance", lambda user, name: True)
    monkeypatch.setattr("sudoo.web.v1.projects.adopt.adopt_once", lambda: None)
    url = "/api/v1/projects/acme/move"
    monkeypatch.setattr(premium, "loaded", lambda package: False)
    assert client.post(url, json={"server": "s2", "confirm_production": True}, headers=headers).status_code == 402
    monkeypatch.setattr(premium, "loaded", lambda package: True)
    assert client.post(url, json={}, headers=headers).status_code == 400
    assert client.post(url, json={"server": "s2"}, headers=headers).status_code == 409
    planned = client.post(
        url, json={"server": "s2", "when": 4_000_000_000, "confirm_production": True}, headers=headers
    )
    assert planned.status_code == 202, planned.get_json()
    move_id = planned.get_json()["data"]["id"]
    assert client.post(url, json={"server": "s3", "confirm_production": True}, headers=headers).status_code == 409
    listed = client.get(url).get_json()
    assert listed["data"][0]["state"] == "planned"
    assert listed["meta"]["enabled"] is True and listed["meta"]["current"] == ["main"]
    assert listed["meta"]["servers"][0]["id"] == "main"
    assert client.post(f"{url}/nope/cancel", json={}, headers=headers).status_code == 404
    assert client.post(f"{url}/{move_id}/cancel", json={}, headers=headers).get_json()["data"]["state"] == "cancelled"
    assert client.post(f"{url}/{move_id}/cancel", json={}, headers=headers).status_code == 409
    accounts.create("moveview", "viewer", "lantern-copper-violet-41")
    viewer, viewer_headers = sign_in(client.application, "moveview", "lantern-copper-violet-41")
    assert viewer.get(url).status_code == 403
    assert (
        viewer.post(url, json={"server": "s2", "confirm_production": True}, headers=viewer_headers).status_code == 403
    )
    assert fake.calls == []


def test_moving_is_off_by_default_and_a_planned_move_does_not_start_while_it_is_off(fake: Fake) -> None:
    plan = move.request("acme", "s2", "yousef", confirm_production=True)
    live.change({"project_move": False})
    assert move.run(plan["id"])["state"] == "planned" and fake.calls == []
    with pytest.raises(move.MoveError, match="switched off") as off:
        move.request("acme", "s3", "yousef", confirm_production=True)
    assert off.value.status == 403
    live.change(dict.fromkeys(live.overrides()))
    from sudoo.config import Settings  # noqa: PLC0415

    assert Settings.model_fields["project_move"].default is False
    with pytest.raises(move.MoveError, match="switched off"):
        move.request("acme", "s3", "yousef", confirm_production=True)


def test_the_limits_are_admin_settings(fake: Fake) -> None:
    live.change({"project_move_max_instances": 2})
    with pytest.raises(move.MoveError, match="at most 2"):
        move.request("acme", "s2", "yousef", confirm_production=True)
    live.change({"project_move_max_instances": 0})
    done = move.request("acme", "s2", "yousef", confirm_production=True)
    assert move.run(done["id"])["state"] == "done"
    live.change({"project_move_max_active": 1})
    fake.where = dict.fromkeys(STAGE, "s2")
    storage().put(move.COLLECTION, "other", {"id": "other", "project": "elsewhere", "state": "running"})
    with pytest.raises(move.MoveError, match="Other projects"):
        move.request("acme", "main", "yousef", confirm_production=True)
    storage().delete(move.COLLECTION, "other")


def test_a_planned_move_is_cancelled_when_the_project_changed_before_its_start(fake: Fake) -> None:
    plan = move.request("acme", "s2", "yousef", when=2_000_000_000, confirm_production=True, now=1_999_999_000)
    fake.where["acme-qa"] = "s3"
    done = move.run(plan["id"], now=2_000_000_001)
    assert done["state"] == "cancelled" and "changed" in done["error"] and fake.calls == []


def test_two_requests_at_once_plan_one_move(fake: Fake) -> None:
    import threading  # noqa: PLC0415

    live.change({"project_move_max_active": 10})
    barrier = threading.Barrier(8)
    outcomes: list[str] = []

    def ask(server: str) -> None:
        barrier.wait()
        try:
            move.request("acme", server, "yousef", confirm_production=True)
            outcomes.append("planned")
        except move.MoveError as error:
            outcomes.append(str(error.status))

    threads = [threading.Thread(target=ask, args=(f"s{n}",)) for n in range(2, 10)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(outcomes) == ["409"] * 7 + ["planned"]
    assert len(move.of_project("acme")) == 1


def test_changes_to_the_instances_and_the_project_are_refused_only_while_its_move_runs(
    fake: Fake, admin: tuple[Any, dict[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo.premium import servers  # noqa: PLC0415

    client, headers = admin
    monkeypatch.setattr(servers, "env", lambda name: {"PROJECT": "acme"} if name in STAGE else {})
    stored = move.request("acme", "s2", "yousef", confirm_production=True)
    paths = ["/api/v1/instances/acme-dev/stop", "/api/v1/projects/acme/staging-refresh/run"]
    for path in paths:  # planned: nothing is locked
        assert "being moved" not in str(client.post(path, json={}, headers=headers).get_json())
    doc = move.get(stored["id"]) or {}
    doc["state"] = "running"
    storage().put(move.COLLECTION, stored["id"], doc)
    for path in paths:
        answer = client.post(path, json={}, headers=headers)
        assert answer.status_code == 409 and "being moved" in str(answer.get_json()), path
    assert client.delete("/api/v1/instances/acme-dev", headers=headers).status_code == 409
    assert client.get("/api/v1/projects/acme/move").status_code != 409  # reading and the move's routes stay open
    other = client.post("/api/v1/instances/not-in-it/stop", json={}, headers=headers)
    assert "being moved" not in str(other.get_json())


def test_a_planned_move_is_cancelled_when_only_the_instance_list_changed(
    fake: Fake, monkeypatch: pytest.MonkeyPatch
) -> None:
    plan = move.request("acme", "s2", "yousef", when=2_000_000_000, confirm_production=True, now=1_999_999_000)
    # every instance still runs on the source server, but one was added to the project since
    monkeypatch.setattr(projects, "instances", lambda pid, known=None: [*STAGE, "acme-new"])
    fake.where["acme-new"] = "main"
    done = move.run(plan["id"], now=2_000_000_001)
    assert done["state"] == "cancelled" and "changed" in done["error"] and fake.calls == []
