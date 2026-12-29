"""Dates in Arabic e-mails: Arabic day and month names, the ones the Arabic panel shows (web/src/lib/format.test.ts pins
the panel's), also in the e-mails about an instance's end and about temporary access."""

from __future__ import annotations

import re
from typing import Any
from zoneinfo import ZoneInfo

import pytest

import sudoo.mail
from sudoo import accounts
from sudoo.config import settings
from sudoo.instances import expiry
from sudoo.mail.catalog import MESSAGES
from sudoo.mail.dates import long_date
from sudoo.mail.render import compose
from sudoo.projects import notices

AT = 1796205600.0  # Wednesday 2 December 2026, 10:00 UTC
ENGLISH = re.compile(
    r"\b(Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day\b|\b(January|February|March|April|May|June|July|August|September"
    r"|October|November|December)\b"
)


class Mailbox:
    ready = True

    def __init__(self) -> None:
        self.sent: list[dict[str, str]] = []

    def send(self, to: str, subject: str, text: str, html: str | None = None) -> None:
        self.sent.append({"to": to, "subject": subject, "text": text})


@pytest.fixture
def mailbox(monkeypatch: pytest.MonkeyPatch) -> Mailbox:
    box = Mailbox()
    monkeypatch.setattr(sudoo.mail, "mailer", lambda: box)
    return box


def _people(monkeypatch: pytest.MonkeyPatch) -> None:
    people: dict[str, dict[str, Any]] = {
        "sara": {"email": "sara@example.com", "first_name": "سارة", "language": "ar"},
        "tom": {"email": "tom@example.com", "first_name": "Tom", "language": "en"},
    }
    monkeypatch.setattr(accounts, "get", lambda name: people.get(name))
    monkeypatch.setattr(expiry, "recipients", lambda name: list(people.items()))
    monkeypatch.setattr(expiry.store, "read_env", lambda name: {})
    monkeypatch.setattr(expiry.operations, "expires_at", lambda env: AT)


def test_the_e_mail_about_a_stopped_instance_names_the_days_in_the_reader_s_language(
    mailbox: Mailbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    _people(monkeypatch)
    assert expiry.notify_stopped("acme-dev-3", AT + 7 * 86400) == 2
    arabic, english = mailbox.sent
    zone = settings.zone
    assert long_date(AT, zone, True) in arabic["text"]
    assert long_date(AT + 7 * 86400, zone, True) in arabic["subject"]
    assert not ENGLISH.search(arabic["subject"] + arabic["text"])
    assert long_date(AT, zone, False) in english["text"]


@pytest.mark.parametrize("status", ["approved", "refused"])
def test_the_answer_about_temporary_access_is_arabic_with_its_date(
    mailbox: Mailbox, monkeypatch: pytest.MonkeyPatch, status: str
) -> None:
    _people(monkeypatch)
    request = {"user": "sara", "decided_by": "tom", "expires": AT if status == "approved" else None, "status": status,
               "level": "developer", "stage": "production", "hours": 2, "reason": "x"}  # fmt: skip
    assert notices.request_decided({"id": "acme", "name": "Acme"}, request)
    sent = mailbox.sent[0]
    assert not ENGLISH.search(sent["text"]) and status not in sent["subject"] + sent["text"]
    assert (long_date(AT, settings.zone, True) in sent["text"]) == (status == "approved")


@pytest.mark.parametrize("key", ["access_request_decided", "access_request_decided_ar"])
def test_an_answer_without_an_end_has_no_line_about_it(key: str) -> None:
    said = {**MESSAGES[key].samples(), "until": "2 December"}
    ends = {"access_request_decided": "it ends by itself", "access_request_decided_ar": "ينتهي من تلقاء نفسه"}[key]
    approved, refused = compose(key, said), compose(key, {**said, "until": ""})
    assert ends in approved.text and ends in approved.html
    assert ends not in refused.text and ends not in refused.html


def test_the_samples_of_arabic_e_mails_show_no_english_day_or_month() -> None:
    wrong = [
        f"{key}: {place.name}"
        for key, message in MESSAGES.items()
        if key.endswith("_ar")
        for place in message.placeholders
        if ENGLISH.search(str(place.sample))
    ]
    assert not wrong


def test_the_long_date() -> None:
    assert long_date(AT, ZoneInfo("UTC"), True) == "الأربعاء 2 ديسمبر 2026، 10:00"
    assert long_date(AT, ZoneInfo("UTC"), True, indic=True) == "الأربعاء ٢ ديسمبر ٢٠٢٦، ١٠:٠٠"
