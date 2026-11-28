"""Book a demo (sales/demos.py, web/v1/demo_requests.py): a client asks, the queue is for demos.manage, a free
specialist is booked within their working hours in the panel's time zone and never twice at once, the customer gets
the branded confirmation with an .ics file, the specialist is told, reminders go once, and the demo instance waits
for Products behind products_hook."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from datetime import UTC, date, datetime
from typing import Any

import pytest
from flask import Flask

import sudoo.mail
from sales_support import FakeMailer, client_of, person, project, signed_in, wipe
from sudoo.config import live
from sudoo.sales import brand, demos, products_hook, team
from sudoo.sales import hours as working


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
def specialists() -> list[str]:
    names = [person("spec1", "member"), person("spec2", "member")]
    team.save("admin1", specialists=[{"name": "spec1", "hours": "sun-thu 09:00-12:00"}, {"name": "spec2", "hours": ""}])
    return names


# Thursday 3 December 2026 in Gaza (UTC+2): 09:00 local is 07:00 UTC
THURSDAY = date(2026, 12, 3)
NINE = datetime(2026, 12, 3, 7, 0, tzinfo=UTC).timestamp()
NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC).timestamp()


def test_working_hours_are_parsed_and_checked() -> None:
    assert working.parse("sun-thu 08:00-12:00, sun-thu 13:00-16:00") == {
        day: [(480, 720), (780, 960)] for day in (6, 0, 1, 2, 3)
    }
    for wrong in ("monday 9-5", "mon-fri 17:00-09:00", "mon 09:00-12:00, mon 11:00-13:00", "xyz 09:00-10:00"):
        with pytest.raises(ValueError):
            working.parse(wrong)
    with pytest.raises(ValueError):
        live.change({"demo_working_hours": "every day"})


def test_free_slots_follow_working_hours_in_the_panels_time_zone_and_bookings(specialists: list[str]) -> None:
    found = demos.slots(THURSDAY, 60, now=NOW)
    starts = {datetime.fromtimestamp(slot["start"], UTC).strftime("%H:%M"): slot["free"] for slot in found}
    # spec1 09:00-12:00 local (07:00-10:00 UTC); spec2 the default mon-fri 09:00-17:00 local (07:00-15:00 UTC)
    assert starts["07:00"] == ["spec1", "spec2"] and starts["09:00"] == ["spec1", "spec2"]
    assert starts["09:30"] == ["spec2"] and starts["14:00"] == ["spec2"] and "14:30" not in starts
    request = demos.create(demos.check_new({"name": "Lena", "email": "lena@acme.example", "solution": "Retail"}),
                           "admin1", "panel")  # fmt: skip
    demos.schedule(request["id"], "spec1", NINE, 60, "admin1", now=NOW)
    again = {datetime.fromtimestamp(slot["start"], UTC).strftime("%H:%M"): slot["free"]
             for slot in demos.slots(THURSDAY, 60, now=NOW)}  # fmt: skip
    assert again["07:00"] == ["spec2"] and again["07:30"] == ["spec2"] and again["08:00"] == ["spec1", "spec2"]
    # Friday: spec1 does not work, spec2 does; Saturday nobody
    assert {n for s in demos.slots(date(2026, 12, 4), 60, now=NOW) for n in s["free"]} == {"spec2"}
    assert demos.slots(date(2026, 12, 5), 60, now=NOW) == []


def test_two_bookings_at_once_never_give_one_person_two_demos(specialists: list[str]) -> None:
    first, second = (
        demos.create(demos.check_new({"name": n, "email": f"{n}@acme.example", "solution": "Retail"}), "admin1",
                     "panel")  # fmt: skip
        for n in ("a", "b")
    )
    barrier = threading.Barrier(2)
    results: list[str] = []

    def book(request_id: str) -> None:
        barrier.wait()
        try:
            demos.schedule(request_id, "spec1", NINE, 60, "admin1", now=NOW)
            results.append("booked")
        except demos.DemoError as error:
            results.append(str(error.status))

    threads = [threading.Thread(target=book, args=(r["id"],)) for r in (first, second)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == ["409", "booked"]


def test_a_client_asks_staff_book_the_customer_gets_a_branded_confirmation_with_an_ics(
    app: Flask, admin: Any, specialists: list[str], mailbox: FakeMailer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(demos, "clock", lambda: NOW)
    from sudoo.mail import render

    monkeypatch.setattr(render, "panel_url", lambda: "https://panel.example.com")
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 40
    import base64

    client, headers = admin
    answer = client.put("/api/v1/company/brand", json={"name": "Plum Partners", "logo": base64.b64encode(png).decode()},
                        headers=headers)  # fmt: skip
    assert answer.status_code == 200 and answer.get_json()["data"]["logo"]
    assert app.test_client().get("/api/v1/company/logo").data == png  # mail programs fetch it without a session

    head = client_of(project(), "demohead")
    customer, customer_headers = signed_in(app, head)
    asked = customer.post("/api/v1/client/demo-requests", json={"solution": "Retail Starter", "note": "Stock",
                                                                "preferred": "Thursday morning"},
                          headers=customer_headers)  # fmt: skip
    assert asked.status_code == 201, asked.get_json()
    request_id = asked.get_json()["data"]["id"]
    assert "ada@example.com" in {m["to"] for m in mailbox.sent}  # the queue's people are told
    assert customer.get("/api/v1/demo-requests").status_code == 403  # the staff queue is not for clients
    mine = customer.get("/api/v1/client/demo-requests").get_json()["data"]
    assert [r["id"] for r in mine] == [request_id] and "history" not in mine[0]

    slots = client.get("/api/v1/demo-requests/slots?day=2026-12-03&minutes=60").get_json()
    assert slots["data"][0]["start"] == "2026-12-03T07:00:00Z"
    booked = client.post(f"/api/v1/demo-requests/{request_id}/schedule",
                         json={"assignee": "spec1", "start": "2026-12-03T07:00:00Z", "minutes": 60},
                         headers=headers)  # fmt: skip
    assert booked.status_code == 200, booked.get_json()
    confirmation = next(m for m in mailbox.sent if m["to"] == "demohead@customer.example" and m["attachments"])
    assert "Thursday 03 December 2026, 09:00 Asia/Gaza" in confirmation["text"]
    assert "Plum Partners" in confirmation["html"] and "/api/v1/company/logo?v=" in confirmation["html"]
    calendar = confirmation["attachments"][0]
    assert calendar.filename == "demo.ics" and calendar.media_type == "text/calendar"
    text = calendar.content.decode()
    assert "DTSTART:20261203T070000Z" in text and "DTEND:20261203T080000Z" in text and "METHOD:REQUEST" in text
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))
    assigned = next(m for m in mailbox.sent if m["to"] == "spec1@seller.example")
    assert assigned["attachments"] and "Demohead" in assigned["text"]

    # the same time for the same person again: refused
    other = demos.create(demos.check_new({"name": "B", "email": "b@acme.example", "solution": "Retail"}), "admin1",
                         "panel")  # fmt: skip
    clash = client.post(
        f"/api/v1/demo-requests/{other['id']}/schedule",
        json={"assignee": "spec1", "start": "2026-12-03T07:30:00Z", "minutes": 30},
        headers=headers,
    )
    assert clash.status_code == 409
    # outside working hours: refused too
    late = client.post(
        f"/api/v1/demo-requests/{other['id']}/schedule",
        json={"assignee": "spec1", "start": "2026-12-03T12:00:00Z", "minutes": 30},
        headers=headers,
    )
    assert late.status_code == 409


def test_the_specialist_sees_only_their_demos_and_reminders_go_once(
    app: Flask, specialists: list[str], mailbox: FakeMailer, monkeypatch: pytest.MonkeyPatch
) -> None:
    mine = demos.create(demos.check_new({"name": "Lena", "email": "lena@acme.example", "solution": "Retail",
                                         "language": "ar"}), "admin1", "panel")  # fmt: skip
    theirs = demos.create(demos.check_new({"name": "Omar", "email": "omar@acme.example", "solution": "Retail"}),
                          "admin1", "panel")  # fmt: skip
    demos.schedule(mine["id"], "spec1", NINE, 60, "admin1", now=NOW)
    demos.schedule(theirs["id"], "spec2", NINE, 60, "admin1", now=NOW)
    client, _ = signed_in(app, "spec1")
    seen = client.get("/api/v1/demo-requests").get_json()["data"]
    assert [r["id"] for r in seen] == [mine["id"]]
    assert client.get("/api/v1/demo-requests/slots?day=2026-12-03").status_code == 403
    outsider, _ = signed_in(app, person("nodemos", "member"))
    assert outsider.get("/api/v1/demo-requests").status_code == 403

    for hours_before in (30, 23.5, 23, 2, 0.9, 0.5):
        demos.remind(NINE - hours_before * 3600)
    to_lena = [m for m in mailbox.sent if m["to"] == "lena@acme.example"]
    assert len(to_lena) == 2 and "تذكير" in to_lena[0]["subject"]  # 24 h and 1 h before, in Arabic
    assert len([m for m in mailbox.sent if m["to"] == "spec1@seller.example" and "Reminder" in m["subject"]]) == 2


def test_cancelling_needs_a_reason_and_tells_the_customer(
    app: Flask, admin: Any, specialists: list[str], mailbox: FakeMailer
) -> None:
    request = demos.create(demos.check_new({"name": "Lena", "email": "lena@acme.example", "solution": "Retail"}),
                           "admin1", "panel")  # fmt: skip
    demos.schedule(request["id"], "spec1", NINE, 60, "admin1", now=NOW)
    client, headers = admin
    assert client.post(f"/api/v1/demo-requests/{request['id']}/cancel", json={}, headers=headers).status_code == 400
    done = client.post(f"/api/v1/demo-requests/{request['id']}/cancel", json={"reason": "Ill"}, headers=headers)
    assert done.status_code == 200 and done.get_json()["data"]["status"] == "cancelled"
    cancelled = [m for m in mailbox.sent if m["attachments"]]  # (sign-in notices carry none)
    assert "METHOD:CANCEL" in cancelled[-1]["attachments"][0].content.decode()


def test_demo_instances_wait_for_products(app: Flask, admin: Any, specialists: list[str], mailbox: FakeMailer,
                                          monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    request = demos.create(demos.check_new({"name": "L", "email": "l@acme.example", "solution": "Retail",
                                            "product": "retail-starter"}), "admin1", "panel")  # fmt: skip
    monkeypatch.setattr(demos, "clock", lambda: NOW)
    client, headers = admin
    body = {"assignee": "spec1", "start": "2026-12-03T07:00:00Z", "minutes": 60, "demo_instance": True}
    assert not products_hook.available()
    refused = client.post(f"/api/v1/demo-requests/{request['id']}/schedule", json=body, headers=headers)
    assert refused.status_code == 400 and "Products" in refused.get_json()["detail"]
    made: list[tuple[str, str]] = []
    monkeypatch.setattr(
        products_hook,
        "demo_instance_maker",
        lambda: lambda product, *, request_id, user: made.append((product, request_id)) or "demo-1",
    )
    answer = client.post(f"/api/v1/demo-requests/{request['id']}/schedule", json=body, headers=headers)
    assert answer.status_code == 200 and answer.get_json()["data"]["instance"] == "demo-1"
    assert made == [("retail-starter", request["id"])]


def test_the_logo_must_be_a_small_png_or_jpeg(app: Flask, admin: Any) -> None:
    import base64

    client, headers = admin
    svg = base64.b64encode(b"<svg onload='x'></svg>").decode()
    assert client.put("/api/v1/company/brand", json={"logo": svg}, headers=headers).status_code == 400
    big = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * (brand.LOGO_MAX_BYTES + 1)).decode()
    assert client.put("/api/v1/company/brand", json={"logo": big}, headers=headers).status_code == 400
    assert app.test_client().get("/api/v1/company/logo").status_code == 404
