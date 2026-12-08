"""Selling and Products together (3.8.0): an order sells a Product (its modules come from it, and installing adds its
code to the branch), the hub's store pushes trials, priced options and paid updates, every answer and progress
report names the panel's subscription, and a booked demo gets a demo instance made from the Product."""

from __future__ import annotations

import json
import secrets
from collections.abc import Iterator
from typing import Any

import pytest
from flask import Flask

from sales_support import client_of, person, project, signed_in, wait_for, wipe
from sudoo import products, projects, starter_data
from sudoo.config import live
from sudoo.core import jobs
from sudoo.hub import client as hub_client
from sudoo.sales import demos, install, orders, store_report, subscriptions, team
from sudoo.storage import storage
from test_api import Caller, _token

DAY = 86400


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    wipe()
    live.change(dict.fromkeys(live.overrides()))
    yield
    wipe()
    live.change(dict.fromkeys(live.overrides()))
    for key in list(storage().all(products.COLLECTION)):
        storage().delete(products.COLLECTION, key)
    for key in list(storage().all(starter_data.COLLECTION)):
        storage().delete(starter_data.COLLECTION, key)
    made = projects.by_repository("Acme/crm-plus")
    if made is not None:
        projects.remove(made["id"])


@pytest.fixture
def people() -> None:
    person("spfin", "member")
    person("sptech", "developer")
    team.save("admin1", layers=[
        {"id": "finance", "name": "Finance", "kind": "finance", "members": ["spfin"]},
        {"id": "technical", "name": "Tech lead", "kind": "technical", "members": ["sptech"]},
    ])  # fmt: skip


@pytest.fixture
def reports(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, dict[str, Any]]]:
    """What the panel reports to the hub's store (nothing leaves the test)."""
    sent: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(store_report, "send", lambda path, body: sent.append((path, dict(body))))
    return sent


@pytest.fixture
def steps(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    done: list[str] = []
    monkeypatch.setattr(install, "instance_of", lambda project_id, branch: "acme-main")
    monkeypatch.setattr(install, "backup", lambda job, name, comment: done.append(f"backup {name}"))
    monkeypatch.setattr(install, "install_modules", lambda job, name, modules: done.append(f"install {modules}"))
    monkeypatch.setattr(install, "upgrade_modules", lambda job, name, modules: done.append(f"upgrade {modules}"))
    monkeypatch.setattr(install, "product_code", lambda job, name, product_id: done.append(f"code {product_id}"))
    monkeypatch.setattr(install, "odoo_version", lambda name: "19.0")
    return done


def _product(product_id: str = "crm-plus", versions: tuple[str, ...] = ("19.0", "20.0"), **values: Any) -> None:
    storage().put(products.COLLECTION, product_id, {
        "id": product_id, "name": "CRM Plus", "repository": "Acme/crm-plus", "path": "", "way": "linked",
        "modules": ["crm_plus", "crm_plus_reports"], "versions": list(versions), "branches": {}, "scope": {},
        "status": "active", "revision": 1, **values,
    })  # fmt: skip


def _store(app: Flask, admin: Any) -> Caller:
    token, secret, _ = _token(admin, f"store {secrets.token_hex(4)}", "orders.write")
    return Caller(app.test_client(), token, secret)


def _push(store: Caller, body: dict[str, Any], key: str) -> Any:
    data = json.dumps(body).encode()
    headers = {**store.headers("POST", "/api/v1/orders", data), "Idempotency-Key": key}
    return store.client.open("/api/v1/orders", method="POST", data=data, headers=headers,
                             content_type="application/json")  # fmt: skip


def _answer(app: Flask, name: str, order_id: str, action: str) -> Any:
    client, headers = signed_in(app, name)
    return client.post(f"/api/v1/orders/{order_id}/{action}", json={}, headers=headers)


def _store_order(**finance: Any) -> dict[str, Any]:
    """What the hub's store pushes (hub: services/store/push.py order_body): no modules, the Product."""
    return {"customer_name": "Gaza Sweets", "solution": "CRM Plus", "product": "crm-plus", "modules": [],
            "project": project(), "branch": "main",
            "finance": {"amount": "300", "currency": "USD", "term": "yearly", "updates": "follow",
                        "payment": "paddle", "reference": "so_1", **finance}}  # fmt: skip


# ---------------------------------------------------------------- the Product of an order


def test_an_order_without_modules_sells_its_product_s_modules(app: Flask, admin: Any, people: None) -> None:
    _product()
    client, headers = admin
    body = {**_store_order(), "modules": []}
    made = client.post("/api/v1/orders", json=body, headers=headers)
    assert made.status_code == 201, made.get_json()
    found = orders.get(made.get_json()["data"]["id"])
    assert found["modules"] == ["crm_plus", "crm_plus_reports"]
    assert found["product"] == "crm-plus" and found["product_version"] == "19.0"  # the branch's Odoo version
    # explicit modules still win, and the Product is still checked
    explicit = client.post("/api/v1/orders", json={**body, "modules": ["crm_plus"]}, headers=headers)
    assert orders.get(explicit.get_json()["data"]["id"])["modules"] == ["crm_plus"]
    for wrong, why in (({"product": "no-such"}, "no Product"), ({"version": "18.0"}, "no version 18.0"),
                       ({"product": ""}, "Give the sold modules")):  # fmt: skip
        refused = client.post("/api/v1/orders", json={**body, **wrong}, headers=headers)
        assert refused.status_code == 400 and why in refused.get_json()["detail"], refused.get_json()


def test_installing_a_product_order_adds_the_product_to_the_branch_first(
    app: Flask, admin: Any, people: None, steps: list[str]
) -> None:
    _product()
    client, headers = admin
    made = client.post("/api/v1/orders", json=_store_order(), headers=headers).get_json()["data"]
    _answer(app, "spfin", made["id"], "approve")
    _answer(app, "sptech", made["id"], "approve")
    wait_for(lambda: orders.get(made["id"])["status"] == "installed")
    assert steps == ["backup acme-main", "code crm-plus", "install ['crm_plus', 'crm_plus_reports']"]
    assert products.of_branch(projects.get(project()), "main") == ["crm-plus"]
    sub = subscriptions.get(orders.get(made["id"])["subscription"])
    assert sub["product"] == "crm-plus" and sub["product_version"] == "19.0" and sub["options"] == []


# ---------------------------------------------------------------- the hub's store


def test_a_store_push_answers_with_panel_subscription_and_keeps_priced_options(
    app: Flask, admin: Any, people: None
) -> None:
    _product()
    store = _store(app, admin)
    first = _push(store, _store_order(options=["priority-support", "arabic-pack"]), "so_1")
    assert first.status_code == 201, first.get_json()
    data = first.get_json()["data"]
    assert data["panel_subscription"] is None and data["subscription"] is None  # none until it is installed
    found = orders.get(data["id"])
    assert found["finance"]["options"] == ["priority-support", "arabic-pack"] and found["store"] is True
    assert _push(store, _store_order(options="all"), "so_2").status_code == 400
    assert _push(store, _store_order(options=["bad id"]), "so_3").status_code == 400
    # staff read it with the same field
    client, _ = admin
    assert client.get(f"/api/v1/orders/{data['id']}").get_json()["data"]["panel_subscription"] is None


def test_a_trial_skips_finance_goes_to_the_technical_layer_and_ends_after_its_days(
    app: Flask, admin: Any, people: None, steps: list[str], reports: list[tuple[str, dict[str, Any]]]
) -> None:
    _product()
    live.change({"timezone": "Asia/Gaza"})
    store = _store(app, admin)
    answer = _push(store, _store_order(amount="0", payment="trial", trial_days=7), "so_trial")
    assert answer.status_code == 201, answer.get_json()
    order_id = answer.get_json()["data"]["id"]
    found = orders.get(order_id)
    assert found["status"] == "pending" and team.layers()[found["layer"]]["kind"] == "technical"
    assert [s["action"] for s in found["steps"]] == ["submitted", "skipped"]
    assert found["trial_ends_at"] == subscriptions.trial_end(found["created_at"], 7)
    assert answer.get_json()["data"]["trial_ends_at"]
    # finance never sees it: there is nothing to pay
    fin, _ = signed_in(app, "spfin")
    assert fin.get(f"/api/v1/orders/{order_id}").status_code == 404
    assert _answer(app, "sptech", order_id, "approve").status_code == 200
    wait_for(lambda: orders.get(order_id)["status"] == "installed")
    sub = subscriptions.get(orders.get(order_id)["subscription"])
    assert sub["trial"] is True and sub["ends_at"] == found["trial_ends_at"]
    # every progress report names the panel's subscription once it exists
    wait_for(lambda: any(body["status"] == "ready" for _, body in reports))
    assert all("panel_subscription" in body for _, body in reports)
    ready = next(body for path, body in reports if body["status"] == "ready")
    assert ready["panel_subscription"] == sub["id"] and ready["apps_installed"] == 2
    assert next(path for path, _ in reports).endswith("/store/panel/orders/so_trial/progress")
    # a trial of a renewal makes no sense: renewals are paid
    renew = _push(store, {"kind": "renew", "subscription": sub["id"],
                          "finance": {"payment": "trial", "term": "monthly"}}, "so_trial_renew")  # fmt: skip
    assert renew.status_code == 400


def test_trial_days_default_to_the_setting_and_are_checked(app: Flask, admin: Any, people: None) -> None:
    _product()
    live.change({"sales_trial_days": 30})
    client, headers = admin
    made = client.post("/api/v1/orders", json=_store_order(payment="trial"), headers=headers).get_json()["data"]
    found = orders.get(made["id"])
    assert found["finance"]["trial_days"] == 30
    assert found["trial_ends_at"] == subscriptions.trial_end(found["created_at"], 30)
    bad = client.post("/api/v1/orders", json=_store_order(payment="trial", trial_days=0), headers=headers)
    assert bad.status_code == 400


def test_trial_end_is_the_end_of_its_last_day_in_the_panel_s_zone(app: Flask) -> None:
    from datetime import datetime
    from zoneinfo import ZoneInfo

    live.change({"timezone": "Asia/Gaza"})
    zone = ZoneInfo("Asia/Gaza")
    start = datetime(2026, 12, 1, 22, 30, tzinfo=zone).timestamp()
    ends = datetime.fromtimestamp(subscriptions.trial_end(start, 14), zone)
    assert (ends.year, ends.month, ends.day, ends.hour, ends.minute, ends.second) == (2026, 12, 14, 23, 59, 59)


def _installed_subscription(version: str = "19.0") -> dict[str, Any]:
    return subscriptions.create(
        {"project": project(), "branch": "main", "instance": "acme-main", "solution": "CRM Plus",
         "product": "crm-plus", "product_version": version, "modules": ["crm_plus"], "term": "yearly",
         "customer_name": "Gaza Sweets"}, "admin1",
    )  # fmt: skip


def test_a_paid_update_moves_the_subscription_to_a_newer_version_after_both_layers(
    app: Flask, admin: Any, people: None, steps: list[str], reports: list[tuple[str, dict[str, Any]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    _product()
    sub = _installed_subscription()
    store = _store(app, admin)
    body = {"kind": "update", "subscription": sub["id"], "version": "20.0",
            "finance": {"amount": "120", "currency": "USD", "term": "yearly", "payment": "paddle"}}  # fmt: skip
    for wrong in ({"version": "19.0"}, {"version": "18.0"}, {"version": "v20"}, {"version": "21.0"},
                  {"subscription": "nosuchsub"}):  # fmt: skip
        assert _push(store, {**body, **wrong}, f"so_upd_{secrets.token_hex(3)}").status_code == 400, wrong
    answer = _push(store, body, "so_update")
    assert answer.status_code == 201, answer.get_json()
    data = answer.get_json()["data"]
    assert data["kind"] == "update" and data["panel_subscription"] == sub["id"] == data["subscription"]
    order = orders.get(data["id"])
    assert order["status"] == "pending" and team.layers()[order["layer"]]["kind"] == "finance"
    assert order["modules"] == ["crm_plus", "crm_plus_reports"] and order["product_version"] == "20.0"

    # the instance runs Odoo 19.0: the update waits for a database upgrade, said so, nothing touched
    _answer(app, "spfin", data["id"], "approve")
    _answer(app, "sptech", data["id"], "approve")
    wait_for(lambda: orders.get(data["id"])["status"] == "install_failed")
    assert "upgrade the database to Odoo 20.0" in orders.get(data["id"])["install"]["error"]
    assert steps == [] and subscriptions.get(sub["id"])["product_version"] == "19.0"
    # the order says "install_failed" a moment before its job has ended (it still audits and holds the instance):
    # the next start waits for the job, or it is refused as busy (see the test after this one)
    wait_for(lambda: not jobs.unfinished("acme-main"))

    monkeypatch.setattr(install, "odoo_version", lambda name: "20.0")
    client, headers = admin
    assert client.post(f"/api/v1/orders/{data['id']}/install", json={}, headers=headers).status_code == 202
    wait_for(lambda: orders.get(data["id"])["status"] == "completed")
    assert steps == ["backup acme-main", "code crm-plus", "upgrade ['crm_plus', 'crm_plus_reports']"]
    after = subscriptions.get(sub["id"])
    assert after["product_version"] == "20.0" and after["history"][-1]["action"] == "updated"
    wait_for(lambda: any(b["status"] == "ready" for _, b in reports))
    ready = next(b for _, b in reports if b["status"] == "ready")
    assert ready["panel_subscription"] == sub["id"] and ready["installed_version"] == "20.0"


def test_an_install_started_while_the_failed_job_still_holds_the_instance_is_refused_as_busy(
    app: Flask, admin: Any, people: None, steps: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:  # fmt: skip
    """The order shows install_failed before its job ends. A start in that moment is a 409 that says the instance is
    busy; once the job is over the same start is taken (the flaky 409 of the test above)."""
    import threading
    from types import SimpleNamespace

    _product()
    sub = _installed_subscription()
    store = _store(app, admin)
    body = {"kind": "update", "subscription": sub["id"], "version": "20.0",
            "finance": {"amount": "120", "currency": "USD", "term": "yearly", "payment": "paddle"}}  # fmt: skip
    order_id = _push(store, body, "so_update_busy").get_json()["data"]["id"]
    hold, held = threading.Event(), threading.Event()
    real_audit = install.audit

    def record(*args: Any, **kwargs: Any) -> None:
        if args[2] == "order update failed":
            held.set()
            assert hold.wait(10)
        real_audit.record(*args, **kwargs)

    monkeypatch.setattr(install, "audit", SimpleNamespace(record=record))
    _answer(app, "spfin", order_id, "approve")
    _answer(app, "sptech", order_id, "approve")
    assert held.wait(10)
    wait_for(lambda: orders.get(order_id)["status"] == "install_failed")
    assert jobs.unfinished("acme-main")  # the precondition: the job has not ended
    client, headers = admin
    busy = client.post(f"/api/v1/orders/{order_id}/install", json={}, headers=headers)
    assert busy.status_code == 409 and "busy" in json.dumps(busy.get_json()).lower(), busy.get_json()
    hold.set()
    wait_for(lambda: not jobs.unfinished("acme-main"))
    monkeypatch.setattr(install, "odoo_version", lambda name: "20.0")
    assert client.post(f"/api/v1/orders/{order_id}/install", json={}, headers=headers).status_code == 202
    wait_for(lambda: orders.get(order_id)["status"] == "completed")


def test_a_report_the_hub_could_not_take_is_sent_again_by_the_timer(
    app: Flask, admin: Any, people: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _product()
    store = _store(app, admin)
    order_id = _push(store, _store_order(), "so_resend").get_json()["data"]["id"]
    calls: list[dict[str, Any]] = []

    def down(path: str, body: dict[str, Any]) -> None:
        calls.append(body)
        raise hub_client.HubUnavailable("down")

    monkeypatch.setattr(store_report, "send", down)
    orders.cancel(order_id, "admin1", "Customer asked")
    wait_for(lambda: (orders.get(order_id).get("store_report") or {}).get("attempts") == 1)
    assert orders.get(order_id)["store_report"]["sent"] is False
    sent: list[dict[str, Any]] = []
    monkeypatch.setattr(store_report, "send", lambda path, body: sent.append(body))
    assert store_report.resend() == [order_id]
    assert [{k: v for k, v in item.items() if k not in ("schema", "steps")} for item in sent] == [
        {"status": "failed", "step": "apps", "apps_installed": 0, "panel_subscription": None}
    ]
    assert sent[0]["schema"] == 2 and sent[0]["steps"][0]["id"] == "order_received"
    assert orders.get(order_id)["store_report"]["sent"] is True
    assert store_report.resend() == []  # sent: never again
    # an order entered in the panel (not the store's) is never reported
    client, headers = admin
    own = client.post("/api/v1/orders", json=_store_order(), headers=headers).get_json()["data"]
    assert store_report.report(own["id"]) is None


# ---------------------------------------------------------------- a demo instance from the Product


@pytest.fixture
def planned(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    from sudoo.instances import odoo
    from sudoo.premium import servers

    found: list[dict[str, Any]] = []
    monkeypatch.setattr(odoo, "versions", lambda: ["18.0", "19.0"])
    monkeypatch.setattr(servers, "start_planned", lambda plan, user, server="": found.append(plan))
    return found


def test_a_demo_instance_is_made_from_the_product_in_its_repository_s_project(
    app: Flask, planned: list[dict[str, Any]]
) -> None:
    _product(versions=("17.0", "19.0", "20.0"), branches={"19.0": "release-19"})
    live.change({"demo_instance_days": 3})
    name = products.create_demo_instance("crm-plus", request_id="req123", user="admin1")
    (plan,) = planned
    assert plan["name"] == name and name.startswith("demo-crm-plus")
    project_found = projects.by_repository("Acme/crm-plus")
    assert project_found is not None and plan["project"] == project_found["id"]  # never an orphan
    assert plan["branch"] == "release-19" and plan["version"] == "19.0"  # the newest version this panel runs
    assert plan["stage"] == "development" and plan["delete_after_days"] == 3
    assert plan["modules"] == ["crm_plus", "crm_plus_reports"]
    assert plan["starter_data"]["id"] == starter_data.SAMPLE  # the sample data by default


def test_a_demo_instance_starts_with_the_product_s_own_starter_data(app: Flask, planned: list[dict[str, Any]]) -> None:
    _product()
    storage().put(starter_data.COLLECTION, "crm-plus-demo", {
        "id": "crm-plus-demo", "name": "CRM demo", "demo": True, "language": "", "company": {}, "modules": [],
        "records": [], "versions": ["19.0"], "product": "crm-plus", "revision": 1,
    })  # fmt: skip
    products.create_demo_instance("crm-plus", request_id="req124", user="admin1")
    assert planned[0]["starter_data"]["id"] == "crm-plus-demo"


def test_a_demo_instance_is_refused_with_a_sentence(app: Flask, planned: list[dict[str, Any]]) -> None:
    with pytest.raises(ValueError, match="no Product"):
        products.create_demo_instance("missing", request_id="r", user="admin1")
    _product(versions=("20.0",))
    with pytest.raises(ValueError, match="no version this panel can run"):
        products.create_demo_instance("crm-plus", request_id="r", user="admin1")
    _product(status="archived")
    with pytest.raises(ValueError, match="archived"):
        products.create_demo_instance("crm-plus", request_id="r", user="admin1")
    assert planned == []


def test_booking_a_demo_with_an_instance_makes_it_from_the_product(
    app: Flask, admin: Any, planned: list[dict[str, Any]]
) -> None:
    from sudoo.sales import products_hook

    assert products_hook.available()
    _product()
    person("spdemo", "member")
    team.save("admin1", specialists=[{"name": "spdemo", "hours": ""}])  # DEMO_WORKING_HOURS: mon-fri 09:00-17:00
    asked = demos.create({"name": "Lina", "email": "lina@customer.example", "company": "Gaza Sweets",
                          "language": "en", "solution": "CRM Plus", "product": "crm-plus", "note": "",
                          "preferred": ""}, "admin1", "panel")  # fmt: skip
    client, headers = admin
    from datetime import UTC, datetime, timedelta

    day = datetime.fromtimestamp(demos.clock(), UTC).date() + timedelta(days=2)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    moment = f"{day.isoformat()}T10:00:00Z"
    booked = client.post(
        f"/api/v1/demo-requests/{asked['id']}/schedule",
        headers=headers,
        json={"assignees": ["spdemo"], "start": moment, "minutes": 60, "demo_instance": True},
    )
    assert booked.status_code == 200, booked.get_json()
    assert demos.get(asked["id"])["instance"] == planned[0]["name"]
    client_of(project(), "spclient")  # the shared selling fixtures stay usable
