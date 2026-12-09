"""Where an order's instance goes (sales/placement.py, ORDERS_PLACEMENT_*): the suggestion, the warning exactly above
its percent, warn against block, the audited "place it anyway", a stored choice used at creation, a choice that no
longer fits, the automatic mode and the main server alone. The servers package is replaced by a fake provider with
capacity_of; Docker, the planner and the hub are not touched."""

# ruff: noqa: F811
from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from flask import Flask

from sales_support import signed_in
from sudoo.config import settings
from sudoo.core import audit
from sudoo.premium import servers
from sudoo.sales import orders, placement, provision
from test_order_provision import World, _approved, clean, world  # noqa: F401
from test_sales_products import _answer, _product, _push, _store, people  # noqa: F401
from test_workspace_orders import _body

pytestmark = pytest.mark.usefixtures("people")


def _figure(now: float, after: float) -> dict[str, Any]:
    return {"now": now, "after": after}


class Fleet:
    """A fake servers package: two joined servers with the figures each agent last reported."""

    def __init__(self) -> None:
        self.figures: dict[str, dict[str, Any] | None] = {
            "main": {"memory": _figure(40, 50), "cpu": None, "disk": None, "instances": None, "reserve_bytes": 1},
            "eu2": {"memory": _figure(60, 70), "cpu": None, "disk": None, "instances": None, "reserve_bytes": 1},
            "us1": None,
        }

    def choices(self) -> list[dict[str, Any]]:
        return [{"id": key, "name": key.upper(), "region": "x"} for key in self.figures]


@pytest.fixture
def fleet(monkeypatch: pytest.MonkeyPatch) -> Iterator[Fleet]:
    f = Fleet()
    monkeypatch.setattr(servers, "choices", f.choices)
    monkeypatch.setattr(servers, "capacity_of", lambda server_id: f.figures.get(server_id))
    monkeypatch.setattr(placement, "main_figures", lambda: f.figures["main"])
    monkeypatch.setattr(servers, "choose", lambda requested, project=None, **k: "main")
    yield f


def _pushed(app: Flask, admin: Any, key: str = "pl1") -> str:
    _product()
    order_id = _push(_store(app, admin), _body(), key).get_json()["data"]["id"]
    assert _answer(app, "spfin", order_id, "approve").status_code == 200
    return str(order_id)


def _last(app: Flask, order_id: str, **body: Any) -> Any:
    client, headers = signed_in(app, "sptech")
    return client.post(f"/api/v1/orders/{order_id}/approve", json=body, headers=headers)


def test_the_suggestion_is_the_server_the_usual_rules_pick(app: Flask, admin: Any, world: World, fleet: Fleet) -> None:
    order_id = _pushed(app, admin)
    client, headers = signed_in(app, "sptech")
    shown = client.get(f"/api/v1/orders/{order_id}/placement", headers=headers).get_json()["data"]
    assert shown["mode"] == "approver_chooses" and shown["can_choose"] and shown["suggested"] == "main"
    by_id = {row["id"]: row for row in shown["servers"]}
    assert by_id["main"]["suggested"] and not by_id["eu2"]["suggested"]
    assert by_id["us1"]["available"] is False and by_id["us1"]["resources"] == []  # figures not available
    assert by_id["eu2"]["resources"][0]["after"] == 70
    assert shown["roomier"] == "main"


def test_the_first_layer_does_not_choose_and_a_member_does_not_see_it(
    app: Flask, admin: Any, world: World, fleet: Fleet
) -> None:
    order_id = _pushed(app, admin)
    client, headers = signed_in(app, "spfin")
    assert client.get(f"/api/v1/orders/{order_id}/placement", headers=headers).status_code == 403
    assert placement.may_choose({"name": "spfin"}, {}, {"id": "finance", "kind": "finance"}) is False


@pytest.mark.parametrize(("after", "warned", "refused"), [(80, False, False), (79, False, False), (81, True, False)])
def test_the_warning_is_exactly_above_the_percent(
    app: Flask, admin: Any, world: World, fleet: Fleet, after: int, warned: bool, refused: bool
) -> None:
    fleet.figures["eu2"] = {"memory": _figure(after - 10, after)}
    verdict = placement.judge(placement.figures_of("eu2"))
    assert verdict["warn"] is warned and verdict["over"] is False


def test_above_the_warning_needs_the_tick_and_is_audited(app: Flask, admin: Any, world: World, fleet: Fleet) -> None:
    fleet.figures["eu2"] = {"memory": _figure(75, 85)}
    order_id = _pushed(app, admin)
    refused = _last(app, order_id, server="eu2")
    assert refused.status_code == 409 and "place it anyway" in refused.get_json()["detail"]
    assert (orders.get(order_id) or {})["status"] != "approved"
    done = _last(app, order_id, server="eu2", override=True)
    assert done.status_code == 200
    order = orders.get(order_id) or {}
    assert order["placement"]["server"] == "eu2" and order["placement"]["overridden"] is True
    assert world.started == ["ws-1"]
    events = [e for e in audit.latest(50) if "above its warning" in str(e)]
    assert events and "memory 75.0->85.0%" in str(events[0])


def test_block_refuses_a_server_above_the_hard_percent(
    app: Flask, admin: Any, world: World, fleet: Fleet, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "orders_placement_full_action", "block")
    fleet.figures["eu2"] = {"memory": _figure(95, 105)}
    order_id = _pushed(app, admin)
    refused = _last(app, order_id, server="eu2", override=True)
    assert refused.status_code == 409 and "cannot take it" in refused.get_json()["detail"]
    assert "MAIN" in refused.get_json()["detail"]  # the roomier server is named


def test_a_server_that_is_not_offered_is_refused(app: Flask, admin: Any, world: World, fleet: Fleet) -> None:
    order_id = _pushed(app, admin)
    assert _last(app, order_id, server="nowhere").status_code == 400


def test_the_stored_choice_is_what_provision_uses(
    app: Flask, admin: Any, world: World, fleet: Fleet, monkeypatch: pytest.MonkeyPatch
) -> None:
    used: list[str] = []
    order_id = _pushed(app, admin)
    monkeypatch.setattr(servers, "start_planned", lambda plan, user, server_id="": used.append(server_id))
    assert _last(app, order_id, server="eu2").status_code == 200
    assert used == ["eu2"]


def test_a_choice_that_no_longer_fits_waits_and_names_the_server(
    app: Flask, admin: Any, world: World, fleet: Fleet
) -> None:
    order_id = _pushed(app, admin)
    assert _last(app, order_id, server="eu2").status_code == 200
    del fleet.figures["eu2"]  # the server is gone before the instance is made
    orders._change(order_id, lambda o: {**o, "status": "approved", "provision": {}})
    assert provision.start(order_id) is None
    order = orders.get(order_id) or {}
    assert order["status"] == "waiting_capacity"
    assert "EU2" in order["provision"]["reason"]


def test_retry_may_name_another_server(app: Flask, admin: Any, world: World, fleet: Fleet) -> None:
    order_id = _pushed(app, admin)
    assert _last(app, order_id, server="eu2").status_code == 200
    world.refuse = "No room."
    orders._change(order_id, lambda o: {**o, "status": "waiting_capacity"})
    client, headers = admin
    bad = client.post(f"/api/v1/orders/{order_id}/retry", json={"server": "nowhere"}, headers=headers)
    assert bad.status_code == 400
    world.refuse = None
    ok = client.post(f"/api/v1/orders/{order_id}/retry", json={"server": "main"}, headers=headers)
    assert ok.status_code == 202 and (orders.get(order_id) or {})["placement"]["server"] == "main"


def test_automatic_mode_is_the_old_behaviour(
    app: Flask, admin: Any, world: World, fleet: Fleet, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "orders_placement_mode", "automatic")
    order_id = _pushed(app, admin)
    client, headers = signed_in(app, "sptech")
    shown = client.get(f"/api/v1/orders/{order_id}/placement", headers=headers).get_json()["data"]
    assert shown == {"mode": "automatic", "can_choose": False, "chosen": None}
    refused = _last(app, order_id, server="eu2")
    assert refused.status_code == 403 and "placement" not in (orders.get(order_id) or {})
    assert placement.at_creation({"id": order_id}) == ("", None)


def test_without_the_package_only_the_main_server_is_offered(
    app: Flask, admin: Any, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(servers, "provider", lambda: None)
    monkeypatch.setattr(placement, "main_figures", lambda: None)
    order_id = _pushed(app, admin)
    client, headers = signed_in(app, "sptech")
    shown = client.get(f"/api/v1/orders/{order_id}/placement", headers=headers).get_json()["data"]
    assert [row["id"] for row in shown["servers"]] == ["main"] and shown["servers"][0]["available"] is False


def test_capacity_of_answers_none_without_a_package_or_method(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(servers, "provider", lambda: None)
    assert servers.capacity_of("eu2") is None

    class Bare:
        pass

    monkeypatch.setattr(servers, "provider", lambda: Bare())
    assert servers.capacity_of("eu2") is None

    class Broken:
        def capacity_of(self, server_id: str) -> Any:
            raise RuntimeError

    monkeypatch.setattr(servers, "provider", lambda: Broken())
    assert servers.capacity_of("eu2") is None

    class Fake:
        def capacity_of(self, server_id: str) -> dict[str, Any]:
            return {"memory": _figure(1, 2)}

    monkeypatch.setattr(servers, "provider", lambda: Fake())
    assert servers.capacity_of("eu2") == {"memory": _figure(1, 2)}


def test_a_pin_narrows_the_servers_and_says_why(
    app: Flask, admin: Any, world: World, fleet: Fleet, monkeypatch: pytest.MonkeyPatch
) -> None:
    order_id = _pushed(app, admin)
    monkeypatch.setattr(placement, "_project_of", lambda order: {"pinned_servers": ["eu2"]})
    client, headers = signed_in(app, "sptech")
    shown = client.get(f"/api/v1/orders/{order_id}/placement", headers=headers).get_json()["data"]
    assert [row["id"] for row in shown["servers"]] == ["eu2"] and shown["suggested"] == "eu2"
    assert {h["id"] for h in shown["hidden"]} == {"main", "us1"}
    assert _last(app, order_id, server="main").status_code == 400


def test_both_pins_leave_only_the_servers_in_both_and_none_says_so(
    app: Flask, admin: Any, world: World, fleet: Fleet, monkeypatch: pytest.MonkeyPatch
) -> None:
    order_id = _pushed(app, admin)
    monkeypatch.setattr(placement, "_project_of", lambda order: {"pinned_servers": ["main", "eu2"]})
    monkeypatch.setattr(placement, "_product_of", lambda order: {"pinned_servers": ["eu2", "us1"]})
    client, headers = signed_in(app, "sptech")
    shown = client.get(f"/api/v1/orders/{order_id}/placement", headers=headers).get_json()["data"]
    assert [row["id"] for row in shown["servers"]] == ["eu2"]
    assert {h["id"]: h["why"] for h in shown["hidden"]} == {
        "main": "The Product is pinned to other servers.",
        "us1": "The project is pinned to other servers.",
    }
    monkeypatch.setattr(placement, "_product_of", lambda order: {"pinned_servers": ["us1"]})
    none = client.get(f"/api/v1/orders/{order_id}/placement", headers=headers).get_json()["data"]
    assert none["servers"] == [] and none["suggested"] is None and "Change a pin" in none["message"]
    assert _last(app, order_id, server="main").status_code == 400
    assert placement.at_creation({"id": order_id}) == ("", placement.NO_FIT)


def test_a_pin_binds_the_usual_pick_without_a_choice(
    app: Flask, admin: Any, world: World, fleet: Fleet, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(placement, "_product_of", lambda order: {"pinned_servers": ["eu2"]})
    assert placement.at_creation({"id": "x"}) == ("eu2", None)


def test_the_pin_routes_keep_the_list_and_refuse_unknown_servers(
    app: Flask, admin: Any, world: World, fleet: Fleet
) -> None:
    from sudoo import products

    _product()
    client, headers = admin
    assert client.get("/api/v1/placement/servers", headers=headers).get_json()["data"][0]["id"] == "main"
    done = client.put("/api/v1/products/crm-plus/servers", json={"servers": ["eu2", "eu2"]}, headers=headers)
    assert done.status_code == 200 and done.get_json()["data"]["pinned_servers"] == ["eu2"]
    assert (products.get("crm-plus") or {})["pinned_servers"] == ["eu2"]
    bad = client.put("/api/v1/products/crm-plus/servers", json={"servers": ["nowhere"]}, headers=headers)
    assert bad.status_code == 400
    assert client.put("/api/v1/products/crm-plus/servers", json={"servers": []}, headers=headers).status_code == 200


def test_the_project_pin_is_kept_and_shown(app: Flask, admin: Any, world: World, fleet: Fleet) -> None:
    from sales_support import project
    from sudoo import projects

    project_id = project()
    client, headers = admin
    done = client.put(f"/api/v1/projects/{project_id}/servers", json={"servers": ["main"]}, headers=headers)
    assert done.status_code == 200 and done.get_json()["data"]["pinned_servers"] == ["main"]
    assert (projects.get(project_id) or {})["pinned_servers"] == ["main"]
    assert (
        client.put(f"/api/v1/projects/{project_id}/servers", json={"servers": ["x"]}, headers=headers).status_code
        == 400
    )
    assert (
        client.put(f"/api/v1/projects/{project_id}/servers", json={"servers": []}, headers=headers).status_code == 200
    )
