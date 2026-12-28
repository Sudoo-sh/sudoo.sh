"""The e-mails about an account (its codes, a new sign-in) are written in the language the account uses."""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

import pytest

import sudoo.mail
from sudoo.auth import codes, email_code, email_sign_in, sign_in_notice
from sudoo.auth.base import RequestInfo
from sudoo.config import live, settings

ORIGIN = RequestInfo("203.0.113.9", "Mozilla/5.0 (Windows NT 10.0) Chrome/140.0 Safari/537.36", 1795513260)
ARABIC = {"email": "huda@example.com", "language": "ar"}
ENGLISH = {"email": "sam@example.com", "language": "en"}
NO_CHOICE = {"email": "lee@example.com"}
LATIN_WORDS = re.compile(r"\b(When|From|Device|How|Requested|Hello|Type|Password|minutes|on|and|Friday)\b")


class Mailbox:
    ready = True

    def __init__(self) -> None:
        self.sent: list[dict[str, str]] = []

    def send(self, to: str, subject: str, text: str, html: str | None = None) -> None:
        self.sent.append({"to": to, "subject": subject, "text": text, "html": html or ""})


@pytest.fixture
def mailbox(monkeypatch: pytest.MonkeyPatch) -> Iterator[Mailbox]:
    box = Mailbox()
    monkeypatch.setattr(sudoo.mail, "mailer", lambda: box)
    monkeypatch.setattr(email_code, "mailer", lambda: box)
    monkeypatch.setattr(email_sign_in, "_deliver", lambda job: job())
    email_sign_in.SEND_LIMIT.clear()
    email_sign_in.ACCOUNT_SEND_LIMIT.clear()
    yield box
    live.change(dict.fromkeys(live.overrides()))


def _send(kind: str, name: str, account: dict[str, Any]) -> None:
    plugin = email_code.EmailCode(settings)
    if kind == "second factor":
        plugin.challenge(name, account, ORIGIN)
    elif kind == "step-up":
        plugin.challenge_keyed(name, account, ORIGIN, (name, "step-up"))
    elif kind == "address":
        plugin.begin_setup(name, account, {}, ORIGIN)
    elif kind == "no password":
        email_sign_in.request_code(account["email"], ORIGIN, find=lambda _: (name, account))
    else:
        sign_in_notice._send(name, account, ORIGIN, "totp", "password", True)


KINDS = {
    "second factor": "لإكمال تسجيل الدخول",
    "step-up": "لا يسجّل هذا الرمز دخول أحد",
    "address": "وستصل رموز تسجيل الدخول إلى هذا العنوان",
    "no password": "لا تحتاج إلى كلمة مرور",
    "notice": "سُجّل الدخول إلى حسابك",
}


@pytest.mark.parametrize("kind", KINDS)
def test_an_account_in_arabic_gets_its_mail_in_arabic(kind: str, mailbox: Mailbox) -> None:
    _send(kind, f"ar-{kind.replace(' ', '-')}", ARABIC)
    (mail,) = mailbox.sent
    assert KINDS[kind] in mail["text"]
    assert '<html lang="ar" dir="rtl">' in mail["html"]
    assert "Chrome على Windows" in mail["text"] and "203.0.113.9" in mail["text"]
    assert not LATIN_WORDS.search(mail["text"]), mail["text"]


@pytest.mark.parametrize("kind", KINDS)
def test_an_account_in_english_gets_its_mail_as_before(kind: str, mailbox: Mailbox) -> None:
    _send(kind, f"en-{kind.replace(' ', '-')}", ENGLISH)
    (mail,) = mailbox.sent
    assert '<html lang="en">' in mail["html"]
    assert "Chrome on Windows" in mail["text"] and "When: " in mail["text"]


def test_an_account_without_a_choice_gets_the_language_of_the_server(mailbox: Mailbox) -> None:
    live.change({"default_language": "ar"})
    _send("second factor", "none-ar", NO_CHOICE)
    assert KINDS["second factor"] in mailbox.sent[0]["text"]


def test_the_code_in_the_arabic_mail_is_the_one_that_works(mailbox: Mailbox) -> None:
    _send("second factor", "ar-code", ARABIC)
    (code,) = re.findall(r"^\d{6}$", mailbox.sent[0]["text"], re.M)
    assert codes.check(("ar-code", "sign-in"), code)[0] is True


def test_a_few_minutes_are_counted_as_arabic_does(mailbox: Mailbox) -> None:
    from sudoo.mail.catalog import code_block

    assert "صالح لمدة 10 دقائق" in code_block("123456", 10, arabic=True).text
    assert "صالح لمدة 15 دقيقة" in code_block("123456", 15, arabic=True).text
