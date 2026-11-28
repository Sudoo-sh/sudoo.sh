"""Subscriptions (sales/subscriptions.py): the end is the end of a day in the panel's time zone; reminders a week and
half a week before, then daily, each sent once even when the timer fires twice; at the end a backup first, then the
sold modules are uninstalled (and/or the instance paused), each step once; the head of the customer company sees the
"ended" page, other client accounts a short notice; nothing runs without the hub lease."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from flask import Flask

import sudoo.mail
from sales_support import FakeMailer, client_of, person, project, signed_in, wait_for, wipe
from sudoo.config import live
from sudoo.core import jobs
from sudoo.sales import gate, install, subscriptions
from sudoo.sales import hours as working

DAY = 86400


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
    return fake


@pytest.fixture
def steps(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """What the end did to the instance, in order (nothing touches Docker)."""
    done: list[str] = []
    monkeypatch.setattr(install, "backup", lambda job, name, comment: done.append(f"backup {name}"))
    monkeypatch.setattr(install, "uninstall_modules", lambda job, name, modules: done.append(f"uninstall {modules}"))
    monkeypatch.setattr(install, "pause", lambda job, name: done.append(f"pause {name}"))
    from sudoo.instances import store

    monkeypatch.setattr(store, "names", lambda: ["acme-main"])
    return done


def _make(ends_at: float, customer: str = "", instance: str | None = "acme-main") -> dict[str, Any]:
    return subscriptions.create(
        {"project": project(), "branch": "main", "instance": instance, "solution": "Retail Starter",
         "modules": ["sale_custom"], "term": "monthly", "customer": customer, "customer_name": "Acme Trading",
         "starts_at": ends_at - 30 * DAY, "ends_at": ends_at},
        "admin1",
    )  # fmt: skip


def test_the_end_is_the_end_of_that_day_in_the_panels_time_zone() -> None:
    live.change({"timezone": "Asia/Gaza"})
    # 30 November 2026, 10:00 in Gaza (UTC+2 in winter)
    morning = datetime(2026, 11, 30, 8, 0, tzinfo=UTC).timestamp()
    end = subscriptions.round_end(morning)
    assert datetime.fromtimestamp(end, UTC) == datetime(2026, 11, 30, 21, 59, 59, tzinfo=UTC)
    # just after midnight in Gaza is already the next day, though it is the 30th in UTC
    late = datetime(2026, 11, 30, 22, 30, tzinfo=UTC).timestamp()
    assert datetime.fromtimestamp(subscriptions.round_end(late), UTC) == datetime(2026, 12, 1, 21, 59, 59, tzinfo=UTC)
    live.change({"timezone": "America/New_York"})
    assert datetime.fromtimestamp(subscriptions.round_end(morning), UTC) == datetime(2026, 12, 1, 4, 59, 59, tzinfo=UTC)
    assert subscriptions.end_of_date("2026-11-30") == datetime(2026, 12, 1, 4, 59, 59, tzinfo=UTC).timestamp()


def test_a_day_of_a_daylight_saving_change_ends_at_its_real_end() -> None:
    zone = live_zone("Europe/Berlin")
    # 25 October 2026 has 25 hours in Berlin: it ends at 23:59:59 CET = 22:59:59 UTC
    noon = datetime(2026, 10, 25, 10, 0, tzinfo=UTC).timestamp()
    assert datetime.fromtimestamp(working.end_of_day(noon, zone), UTC) == datetime(2026, 10, 25, 22, 59, 59,
                                                                                    tzinfo=UTC)  # fmt: skip


def live_zone(name: str) -> Any:
    from zoneinfo import ZoneInfo

    return ZoneInfo(name)


def test_terms_end_a_month_a_year_or_two_years_later_and_lifetime_never() -> None:
    live.change({"timezone": "UTC"})
    start = datetime(2026, 1, 31, 12, 0, tzinfo=UTC).timestamp()
    assert datetime.fromtimestamp(subscriptions.end_for(start, "monthly"), UTC).date().isoformat() == "2026-02-28"
    assert datetime.fromtimestamp(subscriptions.end_for(start, "yearly"), UTC).date().isoformat() == "2027-01-31"
    assert datetime.fromtimestamp(subscriptions.end_for(start, "2y"), UTC).date().isoformat() == "2028-01-31"
    assert subscriptions.end_for(start, "lifetime") is None


def test_reminders_a_week_half_a_week_then_daily_each_once(app: Flask, mailbox: FakeMailer) -> None:
    head = client_of(project(), "remindhead")
    ends = subscriptions.round_end(datetime(2026, 12, 20, 12, tzinfo=UTC).timestamp())
    found = _make(ends, customer=head)
    assert subscriptions.thresholds() == [7, 3.5, 3, 2, 1]
    sent: list[str] = []
    for days_left in (10, 6.9, 6.8, 3.4, 3.3, 2.9, 2.5, 1.9, 0.9, 0.5):
        report = subscriptions.sweep(ends - days_left * DAY)
        sent += [item.split(":")[1] for item in report["reminded"]]
    assert sent == ["7", "3.5", "3", "2", "1"]
    assert len(mailbox.sent) == 5 and all(mail["to"] == "remindhead@customer.example" for mail in mailbox.sent)
    assert "Retail Starter" in mailbox.sent[0]["subject"]
    assert subscriptions.get(found["id"])["status"] == "active"


def test_a_panel_that_was_down_sends_only_the_latest_reminder(app: Flask, mailbox: FakeMailer) -> None:
    head = client_of(project(), "downhead")
    ends = subscriptions.round_end(datetime(2026, 12, 20, 12, tzinfo=UTC).timestamp())
    _make(ends, customer=head)
    report = subscriptions.sweep(ends - 1.5 * DAY)
    assert [item.split(":")[1] for item in report["reminded"]] == ["2"]
    assert subscriptions.sweep(ends - 1.4 * DAY)["reminded"] == []
    assert len(mailbox.sent) == 1


def test_reminder_settings_are_admin_settings(app: Flask, mailbox: FakeMailer) -> None:
    live.change({"subscription_reminder_days": "14,7", "subscription_daily_reminders": False})
    assert subscriptions.thresholds() == [14, 7]


def test_a_timer_firing_twice_at_once_sends_once_and_ends_once(
    app: Flask, mailbox: FakeMailer, steps: list[str]
) -> None:
    head = client_of(project(), "twicehead")
    ends = subscriptions.round_end(datetime(2026, 12, 20, 12, tzinfo=UTC).timestamp())
    found = _make(ends, customer=head)
    barrier = threading.Barrier(2)
    reports: list[dict[str, list[str]]] = []

    def fire(at: float) -> None:
        barrier.wait()
        reports.append(subscriptions.sweep(at))

    for moment in (ends - 6.5 * DAY, ends + 60):
        reports.clear()
        threads = [threading.Thread(target=fire, args=(moment,)) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert sum(len(r["reminded"]) + len(r["ended"]) for r in reports) == 1
    wait_for(lambda: subscriptions.get(found["id"])["status"] == "ended")
    assert steps == ["backup acme-main", "uninstall ['sale_custom']"]  # once each, the backup first
    # and once more later: nothing happens again
    assert subscriptions.sweep(ends + 3600) == {"reminded": [], "ended": []}
    assert steps == ["backup acme-main", "uninstall ['sale_custom']"]
    wait_for(lambda: any("ended" in m["subject"] for m in mailbox.sent))  # sent just after the status changed
    ended_mail = [m for m in mailbox.sent if "ended" in m["subject"]]
    assert len(ended_mail) == 1 and ended_mail[0]["to"] == "twicehead@customer.example"


def test_a_failed_end_is_tried_again_without_a_second_backup(
    app: Flask, steps: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    ends = subscriptions.round_end(datetime(2026, 12, 20, 12, tzinfo=UTC).timestamp())
    found = _make(ends)
    attempts: list[int] = []

    def flaky(job: Any, name: str, modules: list[str]) -> None:
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("Odoo did not answer")
        steps.append(f"uninstall {modules}")

    monkeypatch.setattr(install, "uninstall_modules", flaky)
    subscriptions.sweep(ends + 60)
    wait_for(lambda: (subscriptions.get(found["id"])["end"] or {}).get("error"))
    wait_for(lambda: not jobs.busy("acme-main"))
    assert subscriptions.get(found["id"])["status"] == "ending"
    subscriptions.sweep(ends + 120)
    wait_for(lambda: subscriptions.get(found["id"])["status"] == "ended")
    assert steps == ["backup acme-main", "uninstall ['sale_custom']"]


def test_pause_or_both_by_the_setting(app: Flask, steps: list[str]) -> None:
    live.change({"subscription_end_action": "both"})
    ends = subscriptions.round_end(datetime(2026, 12, 20, 12, tzinfo=UTC).timestamp())
    found = _make(ends)
    subscriptions.sweep(ends + 60)
    wait_for(lambda: subscriptions.get(found["id"])["status"] == "ended")
    assert steps == ["backup acme-main", "uninstall ['sale_custom']", "pause acme-main"]


def test_nothing_runs_without_the_hub_lease(app: Flask, steps: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    ends = subscriptions.round_end(datetime(2026, 12, 20, 12, tzinfo=UTC).timestamp())
    found = _make(ends)
    monkeypatch.setattr(gate, "state", lambda now=None: {"state": "off", "until": None})
    assert subscriptions.sweep(ends + 60) == {"reminded": [], "ended": []}
    assert subscriptions.get(found["id"])["status"] == "active" and steps == []


def test_the_head_sees_the_ended_page_and_others_a_short_notice(app: Flask, steps: list[str]) -> None:
    project_id = project()
    head = client_of(project_id, "pagehead")
    other = client_of(project_id, "pageother")
    stranger = client_of(project("Other/Shop"), "pagestranger")
    ends = subscriptions.round_end(datetime(2026, 12, 20, 12, tzinfo=UTC).timestamp())
    found = _make(ends, customer=head)
    subscriptions.sweep(ends + 60)
    wait_for(lambda: subscriptions.get(found["id"])["status"] == "ended")

    client, _ = signed_in(app, head)
    mine = client.get("/api/v1/client/subscriptions").get_json()
    assert mine["data"][0]["head"] is True and mine["data"][0]["ended"] is True
    assert mine["data"][0]["ends_at"].startswith("2026-12-20") and "contact" in mine["meta"]

    client, _ = signed_in(app, other)
    notice = client.get("/api/v1/client/subscriptions").get_json()["data"][0]
    assert notice == {"id": found["id"], "head": False, "solution": "Retail Starter", "status": "ended", "ended": True}

    client, _ = signed_in(app, stranger)
    assert client.get("/api/v1/client/subscriptions").get_json()["data"] == []
    # client accounts never reach the staff list
    assert client.get("/api/v1/subscriptions").status_code == 403


def test_staff_change_the_end_rounded_and_only_with_the_permission(app: Flask, admin: Any) -> None:
    live.change({"timezone": "Asia/Gaza"})
    client, headers = admin
    made = client.post(
        "/api/v1/subscriptions",
        json={"project": project(), "branch": "main", "customer_name": "Acme", "solution": "Retail Starter",
              "modules": ["sale_custom"], "term": "monthly", "starts_on": "2026-11-01"},
        headers=headers,
    )  # fmt: skip
    assert made.status_code == 201, made.get_json()
    data = made.get_json()["data"]
    assert data["ends_on"] == "2026-12-01" and data["ends_at"] == "2026-12-01T21:59:59Z"
    changed = client.patch(f"/api/v1/subscriptions/{data['id']}", json={"ends_on": "2027-01-15"}, headers=headers)
    assert changed.get_json()["data"]["ends_at"] == "2027-01-15T21:59:59Z"
    viewer = person("subviewer", "viewer")
    other, other_headers = signed_in(app, viewer)
    assert other.get("/api/v1/subscriptions").status_code == 403
    assert other.patch(f"/api/v1/subscriptions/{data['id']}", json={"ends_on": None},
                       headers=other_headers).status_code == 403  # fmt: skip
