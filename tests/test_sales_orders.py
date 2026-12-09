"""Orders and their approval chain (sales/orders.py, web/v1/orders.py): finance layers first, then technical layers;
each approves or returns with a reason; least privilege (a finance member never reads the technical part and a
technical member never reads the commercial terms, both enforced by the API); two answers at once decide once;
nothing is installed before the last approval; read-only without the hub lease."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from typing import Any

import pytest
from flask import Flask

import sudoo.mail
from sales_support import FakeMailer, client_of, person, project, signed_in, wait_for, wipe
from sudoo.core import audit
from sudoo.sales import gate, install, orders, team


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    wipe()
    yield
    wipe()


@pytest.fixture
def mailbox(monkeypatch: pytest.MonkeyPatch) -> FakeMailer:
    fake = FakeMailer()
    monkeypatch.setattr(sudoo.mail, "mailer", lambda: fake)
    return fake


@pytest.fixture
def installs(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Installations started (none really runs in these tests)."""
    started: list[str] = []
    monkeypatch.setattr(install, "start_install", lambda order_id, by: started.append(order_id))
    return started


@pytest.fixture
def people() -> dict[str, str]:
    names = {
        "fin1": person("fin1", "member"),
        "fin2": person("fin2", "member"),
        "tech1": person("tech1", "developer"),
        "tech2": person("tech2", "developer"),
        "techx": person("techx", "member"),  # in the technical layer, but sees no project
        "outsider": person("outsider", "developer"),
    }
    team.save("admin1", layers=[
        {"id": "finance", "name": "Finance", "kind": "finance", "members": ["fin1", "fin2"]},
        {"id": "technical", "name": "Tech lead", "kind": "technical", "members": ["tech1", "tech2", "techx"]},
    ])  # fmt: skip
    return names


ORDER = {
    "customer_name": "Acme Trading",
    "solution": "Retail Starter",
    "modules": ["sale_custom", "stock_custom"],
    "branch": "main",
    "finance": {
        "amount": "1200",
        "currency": "usd",
        "term": "yearly",
        "payment": "Bank transfer",
        "reference": "INV-7",
    },
}


def _order(app: Flask, admin: Any) -> dict[str, Any]:
    client, headers = admin
    answer = client.post("/api/v1/orders", json={**ORDER, "project": project()}, headers=headers)
    assert answer.status_code == 201, answer.get_json()
    return answer.get_json()["data"]


def _get(app: Flask, name: str, order_id: str) -> tuple[int, dict[str, Any]]:
    client, _ = signed_in(app, name)
    answer = client.get(f"/api/v1/orders/{order_id}")
    return answer.status_code, (answer.get_json() or {}).get("data") or {}


def _answer(app: Flask, name: str, order_id: str, action: str, **body: Any) -> tuple[int, dict[str, Any]]:
    client, headers = signed_in(app, name)
    answer = client.post(f"/api/v1/orders/{order_id}/{action}", json=body, headers=headers)
    return answer.status_code, answer.get_json() or {}


def test_layers_are_checked_finance_before_technical_members_never_clients(app: Flask, admin: Any) -> None:
    client, headers = admin
    project_id = project()
    client_of(project_id, "acmehead")
    person("fin1", "member")
    wrong = [
        [{"id": "t", "name": "T", "kind": "technical", "members": []}, {"id": "f", "name": "F", "kind": "finance",
                                                                       "members": []}],  # fmt: skip
        [{"id": "f", "name": "F", "kind": "finance", "members": []}],
        [{"id": "f", "name": "F", "kind": "finance", "members": ["acmehead"]},
         {"id": "t", "name": "T", "kind": "technical", "members": []}],  # fmt: skip
        [{"id": "f", "name": "F", "kind": "finance", "members": ["nobody-here"]},
         {"id": "t", "name": "T", "kind": "technical", "members": []}],  # fmt: skip
    ]
    for layers in wrong:
        assert client.put("/api/v1/sales/layers", json={"layers": layers}, headers=headers).status_code == 400
    good = [{"id": "f", "name": "Finance", "kind": "finance", "members": ["fin1"]},
            {"id": "t", "name": "Tech", "kind": "technical", "members": []}]  # fmt: skip
    answer = client.put("/api/v1/sales/layers", json={"layers": good}, headers=headers)
    assert answer.status_code == 200
    assert [layer["id"] for layer in team.layers()] == ["f", "t"]
    assert audit.search({"event": "order layers changed"})[0]
    # a layer member without orders.manage cannot change the layers
    fin, fin_headers = signed_in(app, "fin1")
    assert fin.put("/api/v1/sales/layers", json={"layers": good}, headers=fin_headers).status_code == 403


def test_finance_first_then_technical_and_nothing_installed_before_the_last_approval(
    app: Flask, admin: Any, people: dict[str, str], installs: list[str], mailbox: FakeMailer
) -> None:
    made = _order(app, admin)
    order_id = made["id"]
    assert made["status"] == "pending" and made["waiting_for"]["kind"] == "finance"
    assert {mail["to"] for mail in mailbox.sent} == {"fin1@seller.example", "fin2@seller.example"}

    # the technical layer does not see an order that has not reached it
    assert _get(app, "tech1", order_id)[0] == 404
    status, _ = _answer(app, "tech1", order_id, "approve")
    assert status == 404

    status, seen = _get(app, "fin1", order_id)
    assert status == 200 and seen["can_decide"] and seen["view"] == "finance"
    status, answered = _answer(app, "fin1", order_id, "approve", version=seen["version"])
    assert status == 200, answered
    assert answered["data"]["waiting_for"]["kind"] == "technical"
    assert installs == []
    assert "tech1@seller.example" in {mail["to"] for mail in mailbox.sent}

    status, seen = _get(app, "tech1", order_id)
    assert status == 200 and seen["can_decide"] and seen["view"] == "technical"
    status, answered = _answer(app, "tech1", order_id, "approve", version=seen["version"])
    assert status == 200, answered
    assert answered["data"]["status"] == "approved"
    assert installs == [order_id]  # only now
    steps = orders.get(order_id)["steps"]
    assert [(s["action"], s["by"]) for s in steps] == [("submitted", "admin1"), ("approved", "fin1"),
                                                         ("approved", "tech1")]  # fmt: skip
    assert audit.search({"event": "order entered"})[0] and audit.search({"event": "order approved"})[0]


def test_a_finance_member_never_reads_the_technical_part_and_a_technical_member_never_the_terms(
    app: Flask, admin: Any, people: dict[str, str], installs: list[str]
) -> None:
    order_id = _order(app, admin)["id"]
    status, finance_view = _get(app, "fin1", order_id)
    assert status == 200
    assert finance_view["finance"]["amount"] == "1200"
    for key in ("modules", "project", "branch", "instance", "install"):
        assert key not in finance_view
    fin, _ = signed_in(app, "fin1")
    listed = fin.get("/api/v1/orders").get_json()["data"]
    assert [o["id"] for o in listed] == [order_id] and "modules" not in listed[0]

    _answer(app, "fin1", order_id, "approve")
    status, technical_view = _get(app, "tech1", order_id)
    assert status == 200
    assert technical_view["modules"] == ["sale_custom", "stock_custom"] and technical_view["branch"] == "main"
    assert "finance" not in technical_view
    tech, _ = signed_in(app, "tech1")
    assert "finance" not in tech.get("/api/v1/orders").get_json()["data"][0]

    # a reason the technical layer writes is not shown to finance, and the other way round
    _answer(app, "tech1", order_id, "return", reason="sale_custom fails its tests on 19.0")
    _, finance_view = _get(app, "fin1", order_id)
    assert all("fails its tests" not in step["reason"] for step in finance_view["steps"])
    admin_view = admin[0].get(f"/api/v1/orders/{order_id}").get_json()["data"]
    assert any("fails its tests" in step["reason"] for step in admin_view["steps"])
    assert admin_view["view"] == "all" and admin_view["finance"] and admin_view["modules"]


def test_a_technical_member_who_cannot_see_the_project_sees_nothing_and_outsiders_neither(
    app: Flask, admin: Any, people: dict[str, str], installs: list[str]
) -> None:
    order_id = _order(app, admin)["id"]
    _answer(app, "fin1", order_id, "approve")
    assert _get(app, "techx", order_id)[0] == 404
    assert _answer(app, "techx", order_id, "approve")[0] == 404
    assert _get(app, "outsider", order_id)[0] == 404
    out, _ = signed_in(app, "outsider")
    assert out.get("/api/v1/orders").get_json()["data"] == []
    assert _answer(app, "outsider", order_id, "approve")[0] == 404


def test_return_needs_a_reason_goes_back_to_whoever_entered_it_and_can_be_sent_again(
    app: Flask, admin: Any, people: dict[str, str], installs: list[str], mailbox: FakeMailer
) -> None:
    order_id = _order(app, admin)["id"]
    assert _answer(app, "fin1", order_id, "return")[0] == 400
    status, answered = _answer(app, "fin1", order_id, "return", reason="The payment did not arrive yet.")
    assert status == 200 and answered["data"]["status"] == "returned"
    returned = [m for m in mailbox.sent if m["subject"].startswith("Order returned")]  # (sign-in notices go too)
    assert returned[-1]["to"] == "ada@example.com" and "payment did not arrive" in returned[-1]["text"]
    assert _answer(app, "fin2", order_id, "approve")[0] == 409  # not waiting any more
    client, headers = admin
    again = client.post(f"/api/v1/orders/{order_id}/resubmit", json={"note": "Paid now"}, headers=headers)
    assert again.status_code == 200 and again.get_json()["data"]["waiting_for"]["kind"] == "finance"
    assert installs == []
    # a layer member cannot resubmit or cancel
    assert _answer(app, "fin1", order_id, "cancel", reason="x")[0] == 403


def test_two_approvals_at_once_decide_once(app: Flask, admin: Any, people: dict[str, str], installs: list[str]) -> None:
    order_id = _order(app, admin)["id"]
    version = orders.get(order_id)["version"]
    clients = {name: signed_in(app, name) for name in ("fin1", "fin2")}
    barrier = threading.Barrier(2)
    results: dict[str, int] = {}

    def approve(name: str) -> None:
        client, headers = clients[name]
        barrier.wait()
        answer = client.post(f"/api/v1/orders/{order_id}/approve", json={"version": version}, headers=headers)
        results[name] = answer.status_code

    threads = [threading.Thread(target=approve, args=(name,)) for name in clients]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results.values()) == [200, 409]
    found = orders.get(order_id)
    assert [s["action"] for s in found["steps"]].count("approved") == 1
    assert found["layer"] == 1


def test_the_same_person_approves_one_layer_only(
    app: Flask, admin: Any, people: dict[str, str], installs: list[str]
) -> None:
    team.save("admin1", layers=[
        {"id": "finance", "name": "Finance", "kind": "finance", "members": ["tech1"]},
        {"id": "technical", "name": "Tech", "kind": "technical", "members": ["tech1", "tech2"]},
    ])  # fmt: skip
    order_id = _order(app, admin)["id"]
    assert _answer(app, "tech1", order_id, "approve")[0] == 200
    status, answered = _answer(app, "tech1", order_id, "approve")
    assert status == 403 and "someone else" in answered["detail"]
    assert _answer(app, "tech2", order_id, "approve")[0] == 200
    assert installs == [order_id]


def test_selling_is_read_only_without_the_hub_lease(
    app: Flask, admin: Any, people: dict[str, str], installs: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    order_id = _order(app, admin)["id"]
    monkeypatch.setattr(gate, "state", lambda now=None: {"state": "read_only", "until": None})
    assert _get(app, "fin1", order_id)[0] == 200  # still readable
    status, answered = _answer(app, "fin1", order_id, "approve")
    assert status == 403 and "read-only" in answered["detail"]
    client, headers = admin
    assert client.post("/api/v1/orders", json={**ORDER, "project": project()}, headers=headers).status_code == 403
    assert client.put("/api/v1/sales/leads", json={"leads": []}, headers=headers).status_code == 403


def test_the_gate_follows_the_lease(monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo import entitlements

    def lease(source: str, linked: bool = True, until: float | None = 1000.0) -> None:
        current = entitlements.Current({}, source, linked=linked, valid_until=until)
        monkeypatch.setattr(entitlements, "current", lambda: current)

    lease("hub")
    assert gate.state(2000)["state"] == "on"
    lease("grace")
    assert gate.state(2000)["state"] == "on"
    lease("expired")
    assert gate.state(1000 + 71 * 3600)["state"] == "grace"
    assert gate.state(1000 + 73 * 3600)["state"] == "read_only"
    lease("unlinked", linked=False)
    assert gate.state(2000)["state"] == "off" and not gate.writable(2000)


def test_an_order_is_installed_once_with_a_backup_first_and_starts_its_subscription(
    app: Flask, admin: Any, people: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    monkeypatch.setattr(install, "instance_of", lambda project_id, branch: "acme-main")
    monkeypatch.setattr(install, "backup", lambda job, name, comment: calls.append(f"backup {name}"))
    monkeypatch.setattr(install, "install_modules", lambda job, name, modules: calls.append(f"install {modules}"))
    customer = client_of(project(), "acmehead2")
    client, headers = admin
    made = client.post("/api/v1/orders", json={**ORDER, "project": project(), "customer": customer}, headers=headers)
    order_id = made.get_json()["data"]["id"]
    _answer(app, "fin1", order_id, "approve")
    _answer(app, "tech1", order_id, "approve")
    wait_for(lambda: orders.get(order_id)["status"] == "installed")
    assert calls == ["backup acme-main", "install ['sale_custom', 'stock_custom']"]
    found = orders.get(order_id)
    assert found["subscription"]
    from sudoo.sales import subscriptions

    subscription = subscriptions.get(found["subscription"])
    assert subscription["customer"] == customer and subscription["term"] == "yearly"
    # a second start is refused: it was installed once
    again = client.post(f"/api/v1/orders/{order_id}/install", json={}, headers=headers)
    assert again.status_code == 409


def test_a_technical_member_hidden_from_a_restricted_branch_cannot_read_or_approve_its_order(
    app: Flask, admin: Any, people: dict[str, str], installs: list[str]
) -> None:
    from sudoo import projects
    from sudoo.projects import access

    order = _order(app, admin)
    order_id = order["id"]
    _answer(app, "fin1", order_id, "approve")
    rule = {"restricted": True, "grants": [{"type": "user", "id": "admin1", "level": "admin"}]}
    pid = str(order["project"])
    projects.change(pid, lambda p: {**p, "access": {**p["access"], "branches": {"main": rule}}})
    access.forget_restrictions()
    try:
        assert _get(app, "tech1", order_id)[0] == 404
        assert _answer(app, "tech1", order_id, "approve")[0] == 404
        assert installs == []
    finally:
        projects.change(pid, lambda p: {**p, "access": {**p["access"], "branches": {}}})
        access.forget_restrictions()
    assert _get(app, "tech1", order_id)[0] == 200  # an open branch is still theirs to read


def test_the_list_says_how_often_the_queue_asks_again(app: Flask, admin: Any) -> None:
    from sudoo.config import live  # noqa: PLC0415 - the setting is live-editable

    client, _ = admin
    assert client.get("/api/v1/orders").get_json()["meta"]["refresh_seconds"] == 15  # today's behaviour
    live.change({"orders_queue_refresh_seconds": 40})
    try:
        assert client.get("/api/v1/orders").get_json()["meta"]["refresh_seconds"] == 40
    finally:
        live.change({"orders_queue_refresh_seconds": 15})


def test_the_customer_email_is_kept_for_staff_and_hidden_from_a_layer_member(
    app: Flask, admin: Any, people: dict[str, str], installs: list[str]
) -> None:
    client, headers = admin
    answer = client.post(
        "/api/v1/orders",
        json={**ORDER, "project": project(), "customer_email": " Huda@Acme.Example "},
        headers=headers,
    )
    assert answer.status_code == 201, answer.get_json()
    order_id = answer.get_json()["data"]["id"]
    assert client.get(f"/api/v1/orders/{order_id}").get_json()["data"]["customer_email"] == "huda@acme.example"
    fin, _ = signed_in(app, "fin1")
    listed = fin.get("/api/v1/orders").get_json()["data"]
    assert [o["id"] for o in listed] == [order_id] and "customer_email" not in listed[0]
    bad = client.post(
        "/api/v1/orders", json={**ORDER, "project": project(), "customer_email": "not an address"}, headers=headers
    )
    assert bad.status_code == 400
