"""The e-mails to an order's customer (sales/notify.py order_ready, order_customer_returned, order_declined;
mail/catalog_sales.py): sent to the client account of the order in its language, each with its own switch, the reason
only with ORDERS_EMAIL_SHARE_REASON, the ready e-mail once and never with a password."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

import sudoo.mail
from sales_support import FakeMailer, person, wipe
from sudoo.config import live
from sudoo.sales import notify, timeline

STEP = {"layer": "fin", "layer_name": "Finance", "kind": "finance", "action": "returned", "by": "omar", "at": 1.0,
        "reason": "The payment did not arrive."}  # fmt: skip


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    wipe()
    live.change(dict.fromkeys(live.overrides()))
    yield
    live.change(dict.fromkeys(live.overrides()))
    wipe()


@pytest.fixture
def mailbox(monkeypatch: pytest.MonkeyPatch) -> FakeMailer:
    fake = FakeMailer()
    monkeypatch.setattr(sudoo.mail, "mailer", lambda: fake)
    from sudoo import exposure

    monkeypatch.setattr(exposure, "address", lambda name: f"https://{name}.example.com")
    return fake


def _order(customer: str = "cust1", **more: Any) -> dict[str, Any]:
    return {"id": "o1", "customer": customer, "solution": "Retail Starter", "customer_name": "Acme", "source": "api",
            "instance": "ws-1", "status": "installed", "steps": [STEP], **more}  # fmt: skip


def test_ready_goes_to_the_customer_once_with_the_address_and_no_password(mailbox: FakeMailer) -> None:
    person("cust1", "client", email="huda@acme.example")
    assert notify.order_ready(_order()) is True
    (mail,) = mailbox.sent
    assert mail["to"] == "huda@acme.example" and "Retail Starter" in mail["subject"]
    assert "https://ws-1.example.com" in mail["text"] and "No password is sent" in mail["text"]
    assert notify.order_ready(_order(ready_email_at=5.0)) is False and len(mailbox.sent) == 1


def test_the_ready_e_mail_follows_the_customers_language(mailbox: FakeMailer) -> None:
    person("cust2", "client", email="rana@acme.example", language="ar")
    assert notify.order_ready(_order("cust2")) is True
    assert "لا تُرسل كلمة المرور" in mailbox.sent[0]["text"]


def test_no_customer_account_or_no_address_sends_nothing(mailbox: FakeMailer) -> None:
    assert notify.order_ready(_order("")) is False
    assert notify.order_ready(_order("nobody")) is False
    assert notify.order_ready(_order(instance="")) is False
    assert mailbox.sent == []


def test_each_switch_turns_its_own_e_mail_off(mailbox: FakeMailer) -> None:
    person("cust1", "client", email="huda@acme.example")
    live.change({"orders_email_ready": False, "orders_email_returned": False, "orders_email_declined": False})
    assert not notify.order_ready(_order())
    assert not notify.order_customer_returned(_order(status="returned"))
    assert not notify.order_declined(_order(status="cancelled"))
    assert mailbox.sent == []
    live.change({"orders_email_returned": True})
    assert notify.order_customer_returned(_order(status="returned")) and len(mailbox.sent) == 1


def test_the_reason_is_left_out_unless_the_seller_shares_it(mailbox: FakeMailer) -> None:
    person("cust1", "client", email="huda@acme.example")
    notify.order_declined(_order(status="cancelled"))
    assert "did not arrive" not in mailbox.sent[0]["text"]
    live.change({"orders_email_share_reason": True})
    notify.order_declined(_order(status="cancelled"))
    assert "The payment did not arrive." in mailbox.sent[1]["text"]


def test_returned_and_declined_are_only_for_store_orders(mailbox: FakeMailer) -> None:
    person("cust1", "client", email="huda@acme.example")
    assert not notify.order_customer_returned(_order(source="panel"))
    assert not notify.order_declined(_order(source="panel"))
    assert mailbox.sent == []


def test_the_ready_e_mail_is_a_timeline_step() -> None:
    steps = {s["id"]: s for s in timeline.build(_order(status="installing"))}
    assert steps["ready_email"]["state"] == "pending"
    steps = {s["id"]: s for s in timeline.build(_order(installed_at=9.0, ready_email_at=10.0))}
    assert steps["ready_email"]["state"] == "done"
    assert "ready_email" not in {s["id"] for s in timeline.build(_order(customer="", status="installing"))}
    assert "ready_email" not in {s["id"] for s in timeline.build(_order(installed_at=9.0))}  # installed, never sent
