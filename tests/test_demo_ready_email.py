"""The "Your demo is ready" e-mail (sales/demos.py mail_ready, sales/notify.py demo_ready, mail/catalog_sales.py):
sent once per demo to the customer who asked, in the language of the request, when the demo instance is ready; it
has the demo's address, when it ends, the note that outgoing e-mail is off inside the demo and the button to the
Demos page; DEMO_READY_EMAIL turns it off."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest

import sudoo.mail
from sales_support import FakeMailer, person, wipe
from sudoo.config import live, settings
from sudoo.core import audit
from sudoo.instances import operations, store
from sudoo.sales import demos, team

NINE = datetime(2026, 12, 3, 7, 0, tzinfo=UTC).timestamp()
NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC).timestamp()
ENDS = datetime(2026, 12, 9, 8, 0, tzinfo=UTC).timestamp()


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    wipe()
    live.change(dict.fromkeys(live.overrides()))
    live.change({"timezone": "Asia/Gaza"})
    yield
    live.change(dict.fromkeys(live.overrides()))
    wipe()


@pytest.fixture
def mailbox(monkeypatch: pytest.MonkeyPatch) -> FakeMailer:
    fake = FakeMailer()
    monkeypatch.setattr(sudoo.mail, "mailer", lambda: fake)
    return fake


@pytest.fixture
def ready(monkeypatch: pytest.MonkeyPatch) -> dict[str, bool]:
    """Which demo instances are ready, and their lifetime (no Docker in the tests)."""
    states: dict[str, bool] = {}
    monkeypatch.setattr(demos, "instance_ready", lambda name: states.get(name, False))
    monkeypatch.setattr(store, "read_env", lambda name: {"CREATED_AT": "0"})
    monkeypatch.setattr(operations, "expires_at", lambda env: ENDS)
    from sudoo import exposure

    monkeypatch.setattr(exposure, "address", lambda name: f"https://{name}.demo.example")
    return states


def _booked(language: str = "en", email: str = "lena@acme.example", instance: str = "demo-retail-pos") -> str:
    person("spec1", "member")
    team.save("admin1", specialists=[{"name": "spec1", "hours": ""}])
    fields = demos.check_new({"name": "Lena", "email": email, "solution": "Retail POS", "language": language})
    request = demos.create(fields, "admin1", "panel")
    demos.schedule(request["id"], "spec1", NINE, 60, "admin1", now=NOW)
    demos.set_instance(request["id"], instance)
    return str(request["id"])


def _ready_mails(mailbox: FakeMailer) -> list[dict[str, Any]]:
    return [m for m in mailbox.sent if "ready" in m["subject"].lower() or "جاهز" in m["subject"]]


def test_the_setting_is_on_by_default_and_live() -> None:
    assert settings.demo_ready_email is True


def test_nothing_is_sent_before_the_instance_is_ready(mailbox: FakeMailer, ready: dict[str, bool]) -> None:
    _booked()
    assert demos.mail_ready() == []
    assert _ready_mails(mailbox) == []


def test_it_is_sent_once_with_the_address_the_end_the_note_and_the_button(
    mailbox: FakeMailer, ready: dict[str, bool]
) -> None:
    request_id = _booked()
    ready["demo-retail-pos"] = True
    assert demos.mail_ready() == [request_id]
    assert demos.mail_ready() == []  # once
    sent = _ready_mails(mailbox)
    assert len(sent) == 1
    mail = sent[0]
    assert mail["to"] == "lena@acme.example"
    assert "Your demo is ready" in mail["subject"] and "Your demo is ready" in mail["html"]
    assert "https://demo-retail-pos.demo.example" in mail["text"]
    assert 'href="https://demo-retail-pos.demo.example"' in mail["html"]
    assert "09 December 2026" in mail["text"]  # when it ends, in the panel's time zone
    assert "Outgoing e-mail is turned off inside the demo" in mail["text"]
    assert "Open my demos" in mail["html"] and "/demos?tab=instances" in mail["html"]
    assert demos.get(request_id)["ready_mailed"]  # type: ignore[index]
    assert any(e["event"] == "demo ready e-mail sent" for e in audit.latest(20))


def test_the_end_is_left_out_when_the_demo_is_kept(
    mailbox: FakeMailer, ready: dict[str, bool], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(operations, "expires_at", lambda env: None)
    _booked()
    ready["demo-retail-pos"] = True
    demos.mail_ready()
    mail = _ready_mails(mailbox)[0]
    assert "available until" not in mail["text"]


def test_it_is_written_in_the_language_of_the_request(mailbox: FakeMailer, ready: dict[str, bool]) -> None:
    _booked(language="ar")
    ready["demo-retail-pos"] = True
    demos.mail_ready()
    mail = _ready_mails(mailbox)[0]
    assert "عرضك جاهز" in mail["subject"] and "افتح عروضي" in mail["html"]
    assert "البريد الصادر متوقف" in mail["text"]


def test_two_callers_at_once_send_it_once(mailbox: FakeMailer, ready: dict[str, bool]) -> None:
    _booked()
    ready["demo-retail-pos"] = True
    barrier = threading.Barrier(4)

    def run() -> None:
        barrier.wait()
        demos.mail_ready()

    threads = [threading.Thread(target=run) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(_ready_mails(mailbox)) == 1


def test_the_end_of_the_creation_job_sends_it_at_once(mailbox: FakeMailer, ready: dict[str, bool]) -> None:
    _booked()
    ready["demo-retail-pos"] = True
    demos.job_ended(SimpleNamespace(kind="restart", status="success", instance="demo-retail-pos"))
    demos.job_ended(SimpleNamespace(kind="create", status="failed", instance="demo-retail-pos"))
    assert _ready_mails(mailbox) == []
    demos.job_ended(SimpleNamespace(kind="create", status="success", instance="demo-retail-pos"))
    demos.job_ended(SimpleNamespace(kind="create", status="success", instance="demo-retail-pos"))
    assert len(_ready_mails(mailbox)) == 1


def test_off_sends_nothing_and_on_again_still_tells_the_demos_booked_now(
    mailbox: FakeMailer, ready: dict[str, bool]
) -> None:
    _booked()
    ready["demo-retail-pos"] = True
    live.change({"demo_ready_email": False})
    assert demos.mail_ready() == []
    assert _ready_mails(mailbox) == []
    live.change({"demo_ready_email": None})
    assert len(demos.mail_ready()) == 1


def test_a_cancelled_demo_gets_none(mailbox: FakeMailer, ready: dict[str, bool]) -> None:
    request_id = _booked()
    demos.finish(request_id, "admin1", "cancelled", "Ill")
    ready["demo-retail-pos"] = True
    assert demos.mail_ready() == []


def test_an_email_that_cannot_be_sent_is_not_marked_sent_and_is_tried_again(
    mailbox: FakeMailer, ready: dict[str, bool], monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo.mail import MailError

    request_id = _booked()
    ready["demo-retail-pos"] = True
    good_send = mailbox.send

    def broken(*args: Any, **kwargs: Any) -> None:
        raise MailError("server down")

    def count(event: str) -> int:
        return sum(e["event"] == event for e in audit.latest(200))

    before = count("demo ready e-mail sent")
    monkeypatch.setattr(mailbox, "send", broken)
    assert demos.mail_ready() == []  # not sent: not reported as sent
    assert count("demo ready e-mail sent") == before
    assert any(e["event"] == "demo ready e-mail not sent" for e in audit.latest(20))
    assert not demos.get(request_id).get("ready_mailed")  # type: ignore[union-attr]  # given back
    monkeypatch.setattr(mailbox, "send", good_send)
    assert demos.mail_ready() == [request_id]  # the next try sends it
    assert len(_ready_mails(mailbox)) == 1
    assert demos.mail_ready() == []


def test_it_gives_up_after_three_failed_tries(
    mailbox: FakeMailer, ready: dict[str, bool], monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo.mail import MailError

    request_id = _booked()
    ready["demo-retail-pos"] = True

    def broken(*args: Any, **kwargs: Any) -> None:
        raise MailError("server down")

    monkeypatch.setattr(mailbox, "send", broken)
    for _ in range(5):
        demos.mail_ready()
    found = demos.get(request_id)
    assert found["ready_failed"] == demos.READY_TRIES and found["ready_mailed"]  # type: ignore[index]


def test_nothing_is_marked_while_email_is_not_set_up(
    mailbox: FakeMailer, ready: dict[str, bool], monkeypatch: pytest.MonkeyPatch
) -> None:
    request_id = _booked()
    ready["demo-retail-pos"] = True
    monkeypatch.setattr(mailbox, "ready", False, raising=False)
    assert demos.mail_ready() == []
    assert not demos.get(request_id).get("ready_mailed")  # type: ignore[union-attr]
    monkeypatch.setattr(mailbox, "ready", True, raising=False)
    assert demos.mail_ready() == [request_id]
