"""The panel makes a Workspace's production instance itself after the last approval layer (sales/provision.py):
ORDERS_CREATE_INSTANCE on and off, an order that waits for capacity with its reason and a Retry, the timer's own retry,
and the install that follows once the instance is ready. Docker, the planner and the hub are replaced; nothing runs."""

from __future__ import annotations

import time
from collections.abc import Iterator
from typing import Any

import pytest
from flask import Flask

from sales_support import wipe
from sudoo import projects
from sudoo.config import live, settings
from sudoo.core import jobs
from sudoo.instances import capacity, planning
from sudoo.premium import servers
from sudoo.sales import install, orders, provision, store_report
from sudoo.storage import storage
from test_sales_products import _answer, _product, _push, _store, people  # noqa: F401
from test_workspace_orders import _body

pytestmark = pytest.mark.usefixtures("people")


class World:
    def __init__(self) -> None:
        self.planned: list[dict[str, Any]] = []
        self.started: list[str] = []
        self.installed: list[str] = []
        self.refuse: str | None = None
        self.existing: str | None = None


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    wipe()
    for key, value in list(storage().all(projects.COLLECTION).items()):
        if value.get("kind") == "workspace":
            storage().delete(projects.COLLECTION, key)
    yield
    from sudoo import products

    storage().delete(products.COLLECTION, "crm-plus")
    live.change(dict.fromkeys(live.overrides()))


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> World:
    w = World()

    def build(**kwargs: Any) -> dict[str, Any]:
        w.planned.append(kwargs)
        return {"name": f"ws-{len(w.planned)}"}

    monkeypatch.setattr(planning, "build", build)
    monkeypatch.setattr(servers, "start_planned", lambda plan, user, server_id="": w.started.append(plan["name"]))
    monkeypatch.setattr(capacity, "refusal", lambda *a, **k: w.refuse)
    monkeypatch.setattr(provision, "instance_of", lambda order: w.existing)
    monkeypatch.setattr(jobs, "unfinished", lambda name: False)
    monkeypatch.setattr(jobs, "creating", lambda name: name in w.started)
    real = install.start_install

    def start_install(order_id: str, by: str) -> Any:
        if w.existing is None:  # no instance yet: the real one hands the order to provision.start
            return real(order_id, by)
        w.installed.append(order_id)
        return None

    monkeypatch.setattr(install, "start_install", start_install)
    monkeypatch.setattr(store_report, "send", lambda path, body: None)
    return w


def _approved(app: Flask, admin: Any, key: str = "p1") -> str:
    """A Workspace order pushed by the store and approved by both layers (the last approval starts the provisioning)."""
    _product()
    order_id = _push(_store(app, admin), _body(), key).get_json()["data"]["id"]
    assert _answer(app, "spfin", order_id, "approve").status_code == 200
    assert _answer(app, "sptech", order_id, "approve").status_code == 200
    return str(order_id)


def test_the_last_approval_makes_the_production_instance_once(app: Flask, admin: Any, world: World) -> None:
    order_id = _approved(app, admin)
    assert len(world.planned) == 1 and world.started == ["ws-1"]
    plan = world.planned[0]
    assert plan["stage"] == "production" and plan["repo"] == "" and plan["version"] == "19.0"
    assert plan["install_modules"] is False and plan["demo"] is False
    order = orders.get(order_id) or {}
    assert order["status"] == "approved" and order["provision"]["instance"] == "ws-1"
    assert world.installed == []  # the modules wait for the instance
    assert provision.start(order_id) == "ws-1" and len(world.planned) == 1  # a second call does not plan again


def test_a_second_start_with_an_instance_present_makes_nothing_more(app: Flask, admin: Any, world: World) -> None:
    order_id = _approved(app, admin)
    world.existing = "ws-1"
    assert provision.start(order_id) == "ws-1" and len(world.planned) == 1


def test_the_timer_installs_when_the_instance_is_ready(app: Flask, admin: Any, world: World) -> None:
    order_id = _approved(app, admin)
    world.existing = "ws-1"
    assert provision.advance() == [order_id] and world.installed == [order_id]


def test_the_timer_waits_while_the_instance_is_still_being_made(
    app: Flask, admin: Any, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    order_id = _approved(app, admin)
    world.existing = "ws-1"
    monkeypatch.setattr(jobs, "unfinished", lambda name: True)
    assert provision.advance() == [] and world.installed == [] and order_id


def test_install_on_approval_off_makes_the_instance_but_installs_nothing(
    app: Flask, admin: Any, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "orders_install_on_approval", False)
    _approved(app, admin)
    world.existing = "ws-1"
    assert provision.advance() == [] and world.installed == []


def test_no_room_waits_with_its_reason_and_retry_counts(app: Flask, admin: Any, world: World) -> None:
    world.refuse = "The server has no memory left for one more instance."
    order_id = _approved(app, admin)
    order = orders.get(order_id) or {}
    assert order["status"] == "waiting_capacity" and world.planned == []
    assert "no memory left" in order["provision"]["reason"] and order["provision"]["tries"] == 1
    sent = store_report.body(order) or {}
    assert sent.pop("schema") == 2 and sent.pop("steps")  # the timed steps (sales/timeline.py), tested there
    assert sent == {
        "status": "provisioning", "step": "database", "apps_installed": 0, "panel_subscription": None,
    }  # fmt: skip
    client, headers = admin
    still = client.post(f"/api/v1/orders/{order_id}/retry", json={}, headers=headers)
    assert still.status_code == 200 and still.get_json()["data"]["status"] == "waiting_capacity"
    assert (orders.get(order_id) or {})["provision"]["tries"] == 2
    world.refuse = None  # room again
    done = client.post(f"/api/v1/orders/{order_id}/retry", json={}, headers=headers)
    assert done.status_code == 202 and world.started == ["ws-1"]
    assert (orders.get(order_id) or {})["status"] == "approved"


def test_the_timer_retries_a_waiting_order_by_itself_after_the_interval(app: Flask, admin: Any, world: World) -> None:
    world.refuse = "The server has its maximum of 5 instances."
    order_id = _approved(app, admin)
    assert provision.advance() == []  # just tried: not yet
    world.refuse = None

    def old(order: dict[str, Any]) -> dict[str, Any]:
        order["provision"]["last"] = time.time() - 11 * 60
        return order

    orders._change(order_id, old)
    assert order_id in provision.advance() and world.started == ["ws-1"]


def test_retry_is_refused_for_an_order_that_does_not_wait(app: Flask, admin: Any, world: World) -> None:
    order_id = _approved(app, admin)
    client, headers = admin
    refused = client.post(f"/api/v1/orders/{order_id}/retry", json={}, headers=headers)
    assert refused.status_code == 409 and "waits for capacity" in refused.get_json()["detail"]


def test_with_the_setting_off_the_order_stays_approved_as_before(
    app: Flask, admin: Any, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "orders_create_instance", False)
    order_id = _approved(app, admin)
    order = orders.get(order_id) or {}
    assert order["status"] == "approved" and "provision" not in order
    assert world.planned == [] and provision.advance() == []


def test_an_order_of_another_kind_is_left_alone(app: Flask, admin: Any, world: World) -> None:
    order_id = _approved(app, admin)
    orders._change(order_id, lambda o: {**o, "kind": "renew", "status": "approved"})
    assert provision.start(order_id) is None and len(world.planned) == 1


def test_a_creation_that_vanished_is_made_again_and_then_needs_attention(
    app: Flask, admin: Any, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo.core import audit

    order_id = _approved(app, admin)
    assert world.planned and (orders.get(order_id) or {})["provision"]["instance"] == "ws-1"
    for round_ in (1, 2):  # the job is gone and the instance does not exist: the timer makes it again
        world.started.clear()
        assert provision.advance() == [order_id]
        assert len(world.planned) == round_ + 1
        assert (orders.get(order_id) or {})["provision"]["failures"] == round_
    world.started.clear()  # the third loss: no more tries, a person is asked
    assert provision.advance() == [order_id] and len(world.planned) == 3
    kept = (orders.get(order_id) or {})["provision"]
    assert kept["attention"] is True and kept["failures"] == 3 and "failed 3 times" in kept["reason"]
    assert audit.search({"event": "order needs attention"})
    assert provision.advance() == [] and len(world.planned) == 3  # the timer leaves it alone
    # the limit is a setting
    assert settings.orders_create_failures_max == 3
    # staff press Try again now: the count starts over
    assert provision.retry(order_id, "admin1") == "ws-4"
    kept = (orders.get(order_id) or {})["provision"]
    assert not kept["attention"] and kept["failures"] == 0 and kept["instance"] == "ws-4"


def test_a_creation_still_running_is_left_alone(app: Flask, admin: Any, world: World) -> None:
    order_id = _approved(app, admin)
    assert provision.advance() == [] and len(world.planned) == 1  # ws-1 is still in started: its job runs
    assert "failures" not in (orders.get(order_id) or {})["provision"]


def test_an_order_that_never_went_through_the_approval_gets_its_instance_from_the_timer(
    app: Flask, admin: Any, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "orders_create_instance", False)  # approved while the panel did not make instances
    order_id = _approved(app, admin)
    assert world.planned == [] and (orders.get(order_id) or {})["status"] == "approved"
    monkeypatch.setattr(settings, "orders_create_instance", True)
    assert provision.advance() == [order_id] and len(world.planned) == 1


def test_a_locked_or_closed_branch_gets_no_instance_from_an_order(
    app: Flask, admin: Any, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    held: list[tuple[object, object]] = []

    def held_reason(project_id: object, branch: object, instance: str | None = None) -> str | None:
        held.append((project_id, branch))
        return f"The branch {branch} is locked or closed, so its instance is not changed now."

    monkeypatch.setattr(install, "held_reason", held_reason)
    order_id = _approved(app, admin)
    order = orders.get(order_id) or {}
    assert world.planned == [] and world.started == []
    assert order["status"] == "waiting_capacity" and "locked or closed" in order["provision"]["reason"]
    assert held
