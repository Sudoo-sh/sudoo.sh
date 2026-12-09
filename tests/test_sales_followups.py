"""Company heads, the store's orders.write token with Idempotency-Key, renewing and reactivating subscriptions
(directly by staff with a reason, or through the approval layers when paid), and dates in Arabic e-mails."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from flask import Flask

import sudoo.mail
from sales_support import FakeMailer, client_of, person, project, signed_in, wait_for, wipe
from sudoo import accounts
from sudoo.config import live
from sudoo.core import jobs
from sudoo.sales import heads, install, orders, subscriptions, team
from test_api import Caller, _token

DAY = 86400


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    wipe()
    from sudoo.storage import storage

    for key in list(storage().all(heads.COLLECTION)):
        storage().delete(heads.COLLECTION, key)
    live.change(dict.fromkeys(live.overrides()))
    accounts.THROTTLE.clear()
    yield
    live.change(dict.fromkeys(live.overrides()))
    wipe()


@pytest.fixture
def mailbox(monkeypatch: pytest.MonkeyPatch) -> FakeMailer:
    fake = FakeMailer()
    monkeypatch.setattr(sudoo.mail, "mailer", lambda: fake)
    return fake


@pytest.fixture
def steps(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    done: list[str] = []
    monkeypatch.setattr(install, "backup", lambda job, name, comment: done.append(f"backup {name}"))
    monkeypatch.setattr(install, "uninstall_modules", lambda job, name, modules: done.append(f"uninstall {modules}"))
    monkeypatch.setattr(install, "install_modules", lambda job, name, modules: done.append(f"install {modules}"))
    monkeypatch.setattr(install, "pause", lambda job, name: done.append(f"pause {name}"))
    from sudoo.instances import store

    monkeypatch.setattr(store, "names", lambda: ["acme-main"])
    return done


def _subscription(ends_at: float, customer: str = "", **extra: Any) -> dict[str, Any]:
    return subscriptions.create(
        {"project": project(), "branch": "main", "instance": "acme-main", "solution": "Retail Starter",
         "modules": ["sale_custom"], "term": "monthly", "customer": customer, "customer_name": "Acme Trading",
         "starts_at": ends_at - 30 * DAY, "ends_at": ends_at, **extra},
        "admin1",
    )  # fmt: skip


def _end(found: dict[str, Any], at: float) -> None:
    subscriptions.sweep(at)
    wait_for(lambda: subscriptions.get(found["id"])["status"] == "ended")


# ---------------------------------------------------------------- company heads


def test_flagged_company_heads_get_the_ended_page_and_e_mails_the_others_a_notice(
    app: Flask, admin: Any, steps: list[str], mailbox: FakeMailer
) -> None:
    project_id = project()
    buyer = client_of(project_id, "fhbuyer")
    boss = client_of(project_id, "fhboss")
    staff = client_of(project_id, "fhstaff")
    client, headers = admin
    listed = client.get("/api/v1/sales/heads").get_json()
    assert listed["meta"]["max"] == 2 and any(p["project"] == project_id for p in listed["data"])
    assert (
        client.put(f"/api/v1/sales/heads/{project_id}", json={"heads": ["admin1"]}, headers=headers).status_code == 400
    )
    assert client.put(f"/api/v1/sales/heads/{project_id}", json={"heads": [boss, staff, buyer]},
                      headers=headers).status_code == 400  # fmt: skip
    assert client.put(f"/api/v1/sales/heads/{project_id}", json={"heads": [boss]}, headers=headers).status_code == 200

    ends = subscriptions.round_end(datetime(2026, 12, 20, 12, tzinfo=UTC).timestamp())
    found = _subscription(ends, customer=buyer)
    _end(found, ends + 60)
    wait_for(lambda: any("ended" in m["subject"] for m in mailbox.sent))
    ended = [m["to"] for m in mailbox.sent if "ended" in m["subject"]]
    assert ended == ["fhboss@customer.example"]  # the flagged head, not the order's client account

    def seen(name: str) -> dict[str, Any]:
        signed, _ = signed_in(app, name)
        return signed.get("/api/v1/client/subscriptions").get_json()["data"][0]

    assert seen(boss)["head"] is True and seen(boss)["ended"] is True
    assert seen(buyer)["head"] is False and seen(staff) == {"id": found["id"], "head": False,
                                                             "solution": "Retail Starter", "status": "ended",
                                                             "ended": True}  # fmt: skip


def test_without_flags_the_order_s_client_account_is_the_head(app: Flask) -> None:
    project_id = project()
    buyer = client_of(project_id, "fhbuyer2")
    other = client_of(project_id, "fhother2")
    found = _subscription(subscriptions.round_end(datetime(2026, 12, 20, tzinfo=UTC).timestamp()), customer=buyer)
    assert heads.of_subscription(found) == [buyer]
    heads.save(project_id, [other], "admin1")
    assert heads.of_subscription(found) == [other]


def test_the_number_of_heads_is_a_setting(app: Flask) -> None:
    project_id = project()
    names = [client_of(project_id, f"fhmany{n}") for n in range(3)]
    with pytest.raises(ValueError):
        heads.check(project_id, names)
    live.change({"sales_company_heads_max": 3})
    assert heads.check(project_id, names) == names


# ---------------------------------------------------------------- the store's token


STORE_ORDER = {"customer_name": "Gaza Sweets", "solution": "Retail Starter", "modules": ["sale_custom"],
               "branch": "main", "finance": {"amount": "300", "currency": "USD", "term": "yearly"}}  # fmt: skip


def _store(app: Flask, admin: Any) -> Caller:
    import secrets

    token, secret, _ = _token(admin, f"store {secrets.token_hex(4)}", "orders.write")
    return Caller(app.test_client(), token, secret)


def _push(store: Caller, body: dict[str, Any], key: str) -> Any:
    data = json.dumps(body).encode()
    headers = {**store.headers("POST", "/api/v1/orders", data), "Idempotency-Key": key}
    return store.client.open("/api/v1/orders", method="POST", data=data, headers=headers,
                             content_type="application/json")  # fmt: skip


def test_the_store_token_enters_orders_once_per_idempotency_key_and_nothing_else(app: Flask, admin: Any) -> None:
    team.save("admin1", layers=[{"id": "f", "name": "F", "kind": "finance", "members": []},
                                {"id": "t", "name": "T", "kind": "technical", "members": []}])  # fmt: skip
    store = _store(app, admin)
    body = {**STORE_ORDER, "project": project()}
    first = _push(store, body, "store-order-1001")
    assert first.status_code == 201, first.get_json()
    made = first.get_json()["data"]
    assert made["status"] == "pending" and made["idempotency_key"] == "store-order-1001"
    assert "finance" not in made and "modules" not in made  # it reads nothing back but the order's id
    again = _push(store, body, "store-order-1001")
    assert again.status_code == 200 and again.get_json()["data"]["id"] == made["id"]
    assert len([o for o in orders.all_orders() if o.get("idempotency_key") == "store-order-1001"]) == 1
    assert orders.get(made["id"])["source"] == "api"
    for method, path in (("GET", "/api/v1/orders"), ("GET", f"/api/v1/orders/{made['id']}"),
                         ("POST", f"/api/v1/orders/{made['id']}/approve"), ("GET", "/api/v1/instances"),
                         ("GET", "/api/v1/subscriptions")):  # fmt: skip
        assert store.call(method, path, {} if method == "POST" else None).status_code == 403, path
    assert _push(store, body, "bad key with spaces").status_code == 400


def test_two_pushes_of_the_same_store_order_at_once_make_one_order(app: Flask, admin: Any) -> None:
    store_a = _store(app, admin)
    body = {**STORE_ORDER, "project": project()}
    barrier = threading.Barrier(2)
    codes: list[int] = []

    def push() -> None:
        barrier.wait()
        codes.append(_push(store_a, body, "store-order-2002").status_code)

    threads = [threading.Thread(target=push) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(codes) == [200, 201]
    assert len([o for o in orders.all_orders() if o.get("idempotency_key") == "store-order-2002"]) == 1


# ---------------------------------------------------------------- renewing and reactivating


def test_renewing_adds_a_term_from_the_old_end_with_no_gap(app: Flask, admin: Any) -> None:
    live.change({"timezone": "Asia/Gaza"})
    ends = subscriptions.end_of_date("2026-12-20")
    found = _subscription(ends)
    client, headers = admin
    assert client.post(f"/api/v1/subscriptions/{found['id']}/renew", json={}, headers=headers).status_code == 400
    renewed = client.post(f"/api/v1/subscriptions/{found['id']}/renew", json={"reason": "Paid by bank transfer"},
                          headers=headers).get_json()["data"]  # fmt: skip
    assert renewed["ends_on"] == "2027-01-20" and renewed["reminders"] == []
    assert renewed["history"][-1]["action"] == "renewed" and renewed["history"][-1]["reason"] == "Paid by bank transfer"
    yearly = client.post(f"/api/v1/subscriptions/{found['id']}/renew", json={"reason": "Upgrade", "term": "yearly"},
                         headers=headers).get_json()["data"]  # fmt: skip
    assert yearly["ends_on"] == "2028-01-20" and yearly["term"] == "yearly"


def test_reactivating_within_the_window_backs_up_first_and_installs_again(
    app: Flask, admin: Any, steps: list[str]
) -> None:
    ends = subscriptions.round_end(datetime(2026, 12, 20, 12, tzinfo=UTC).timestamp())
    found = _subscription(ends)
    _end(found, ends + 60)
    steps.clear()
    client, headers = admin
    started = client.post(f"/api/v1/subscriptions/{found['id']}/reactivate", json={"reason": "Paid again"},
                          headers=headers)  # fmt: skip
    assert started.status_code == 202, started.get_json()
    wait_for(lambda: subscriptions.get(found["id"])["status"] == "active")
    assert steps == ["backup acme-main", "install ['sale_custom']"]
    again = subscriptions.get(found["id"])
    assert again["ends_at"] > ends and again["end"] == {} and again["history"][-1]["action"] == "reactivated"
    # a second reactivation of an active subscription is refused
    assert client.post(f"/api/v1/subscriptions/{found['id']}/reactivate", json={"reason": "x"},
                       headers=headers).status_code == 409  # fmt: skip


def test_reactivating_after_the_retention_window_is_refused_with_the_reason(app: Flask, steps: list[str]) -> None:
    live.change({"subscription_retention_days": 30})
    ends = subscriptions.round_end(datetime(2026, 10, 1, 12, tzinfo=UTC).timestamp())
    found = _subscription(ends)
    _end(found, ends + 60)
    until = subscriptions.reactivate_until(subscriptions.get(found["id"]))
    ended_at = subscriptions.get(found["id"])["end"]["finished_at"]
    assert until == pytest.approx(ended_at + 30 * DAY)
    with pytest.raises(subscriptions.SubscriptionError) as refused:
        subscriptions.claim_reactivate(found["id"], "admin1", "late", now=until + 60)
    assert refused.value.status == 409 and "retention window ended" in str(refused.value)
    assert subscriptions.get(found["id"])["status"] == "ended"  # nothing changed, nothing deleted
    assert subscriptions.claim_reactivate(found["id"], "admin1", "in time", now=until - 60)["status"] == (
        "reactivating"
    )


def test_a_paid_renewal_goes_through_the_approval_layers(app: Flask, admin: Any) -> None:
    fin = person("fufin", "member")
    tech = person("futech", "developer")
    team.save("admin1", layers=[{"id": "f", "name": "F", "kind": "finance", "members": [fin]},
                                {"id": "t", "name": "T", "kind": "technical", "members": [tech]}])  # fmt: skip
    found = _subscription(subscriptions.end_of_date("2026-12-20"))
    client, headers = admin
    made = client.post(
        "/api/v1/orders",
        json={"kind": "renew", "subscription": found["id"], "finance": {"amount": "90", "currency": "USD"}},
        headers=headers,
    )
    assert made.status_code == 201, made.get_json()
    order_id = made.get_json()["data"]["id"]
    assert subscriptions.get(found["id"])["ends_at"] == found["ends_at"]  # nothing before the approvals
    for name in (fin, tech):
        signed, signed_headers = signed_in(app, name)
        assert signed.post(f"/api/v1/orders/{order_id}/approve", json={}, headers=signed_headers).status_code == 200
    assert orders.get(order_id)["status"] == "completed"
    renewed = subscriptions.get(found["id"])
    assert renewed["ends_at"] > found["ends_at"] and renewed["history"][-1]["order"] == order_id


# ---------------------------------------------------------------- dates in Arabic e-mails


def test_arabic_e_mails_write_dates_in_arabic(app: Flask, monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo import maintenance
    from sudoo.mail.dates import long_date
    from sudoo.sales import notify

    live.change({"timezone": "Asia/Gaza"})
    at = datetime(2026, 12, 1, 8, 0, tzinfo=UTC).timestamp()  # Tuesday 1 December, 10:00 in Gaza
    assert notify.when(at) == "Tuesday 01 December 2026, 10:00 Asia/Gaza"
    assert notify.when(at, arabic=True) == "الثلاثاء 1 ديسمبر 2026، 10:00 Asia/Gaza"
    assert maintenance.when(at, arabic=True) == "1 ديسمبر 2026، 10:00 (Asia/Gaza)"
    assert maintenance.when(at) == "2026-12-01 10:00 (Asia/Gaza)"
    live.change({"mail_arabic_digits": True})
    assert notify.when(at, arabic=True) == "الثلاثاء ١ ديسمبر ٢٠٢٦، ١٠:٠٠ Asia/Gaza"
    assert long_date(at, live_zone(), arabic=False) == "Tuesday 01 December 2026, 10:00"  # English never changes


def live_zone() -> Any:
    from sudoo.config import settings

    return settings.zone


def test_an_arabic_reminder_e_mail_carries_the_arabic_date(app: Flask, mailbox: FakeMailer) -> None:
    live.change({"timezone": "Asia/Gaza"})
    head = client_of(project(), "fhar")
    accounts.update(head, language="ar")
    ends = subscriptions.end_of_date("2026-12-20")
    _subscription(ends, customer=head)
    subscriptions.sweep(ends - 6.5 * DAY)
    assert any("الأحد 20 ديسمبر 2026" in m["text"] for m in mailbox.sent if m["to"] == "fhar@customer.example")


# ---------------------------------------------------------------- a locked or closed branch is not changed


def _lock_main(project_id: str, locked: bool) -> None:
    from sudoo import projects
    from sudoo.projects import access

    locks = {"main": {"by": "admin1", "at": 1, "allow": []}} if locked else {}
    projects.change(project_id, lambda p: {**p, "access": {**p["access"], "locks": locks}})
    access.forget_restrictions()


def test_the_end_of_a_subscription_waits_while_its_branch_is_locked(
    app: Flask, steps: list[str], request: pytest.FixtureRequest
) -> None:
    ends = subscriptions.round_end(datetime(2026, 12, 20, 12, tzinfo=UTC).timestamp())
    found = _subscription(ends)
    _lock_main(str(found["project"]), True)
    request.addfinalizer(lambda: _lock_main(str(found["project"]), False))
    assert subscriptions.sweep(ends + 60)["ended"] == []
    assert subscriptions.get(found["id"])["status"] == "active" and steps == []  # nothing backed up or uninstalled
    _lock_main(str(found["project"]), False)
    _end(found, ends + 120)  # once it is open again the end runs, as it always did
    assert steps[0] == "backup acme-main"


def test_reactivation_and_an_order_install_are_refused_on_a_locked_branch(
    app: Flask, steps: list[str], monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    ends = subscriptions.round_end(datetime(2026, 12, 20, 12, tzinfo=UTC).timestamp())
    found = _subscription(ends)
    _end(found, ends + 60)
    wait_for(lambda: not jobs.unfinished("acme-main"))  # the end's own job has finished
    steps.clear()
    _lock_main(str(found["project"]), True)
    request.addfinalizer(lambda: _lock_main(str(found["project"]), False))  # the project outlives the test
    with pytest.raises(subscriptions.SubscriptionError) as refused:
        install.start_reactivate(found["id"], "admin1", "Paid again")
    assert (
        refused.value.status == 409
        and "locked" in str(refused.value)
        and subscriptions.get(found["id"])["status"] == "ended"
        and steps == []
    )
    order = {"id": "o1", "status": "approved", "project": found["project"], "branch": "main", "solution": "x"}
    monkeypatch.setattr(orders, "get", lambda order_id: order)
    monkeypatch.setattr(install, "instance_of", lambda project_id, branch: "acme-main")
    with pytest.raises(orders.OrderError) as held:
        install.start_install("o1", "admin1")
    assert held.value.status == 409 and "locked" in str(held.value) and steps == []


def test_a_hand_made_subscription_must_name_an_instance_of_its_own_branch(app: Flask, admin: Any) -> None:
    client, headers = admin
    body = {"customer_name": "Acme", "project": project(), "branch": "main", "solution": "Retail Starter",
            "modules": ["sale_custom"], "instance": "someone-elses-instance"}  # fmt: skip
    answer = client.post("/api/v1/subscriptions", json=body, headers=headers)
    assert answer.status_code == 400, answer.get_json()
