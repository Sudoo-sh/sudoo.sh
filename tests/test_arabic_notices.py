"""E-mails and messages that used to stay English for people who use the panel in Arabic: alerts, the notifications to
chat channels, invitations, access requests, the access e-mails and the plugin notices. A person's own language decides;
where there is no person, DEFAULT_LANGUAGE does. What programs read (signed JSON) stays English."""

from __future__ import annotations

import json
import re
import time
from types import SimpleNamespace
from typing import Any

import pytest

import sudoo.mail
from sudoo import accounts, alerts, plugin_manager
from sudoo.alerts import webhooks
from sudoo.auth import methods
from sudoo.config import settings
from sudoo.core.jobs import Job
from sudoo.mail.render import compose
from sudoo.notifications import channels
from sudoo.projects import access, deploy_windows, notices, people, project_roles
from sudoo.web.v1 import access_requests, invitations

PEOPLE: dict[str, dict[str, Any]] = {
    "sara": {"email": "sara@example.com", "first_name": "سارة", "language": "ar", "role": "super_admin"},
    "tom": {"email": "tom@example.com", "first_name": "Tom", "language": "en", "role": "super_admin"},
}
NAMES = r"⁦[^⁩]*⁩|https?://\S+|\S+@\S+|Sudoo\.sh|Odoo|GitHub|HTTP|DNS|UTC|Tom|Acme|acme-main|erp\.client\.com|smtp\S+"


def english(text: str) -> list[str]:
    """The English words left in an Arabic text, without names, addresses and what is kept apart as it is."""
    return re.findall(r"[A-Za-z]{3,}", re.sub(NAMES, "", text))


class Mailbox:
    ready = True

    def __init__(self) -> None:
        self.sent: dict[str, SimpleNamespace] = {}

    def send(self, to: str, subject: str, text: str, html: str | None = None) -> None:
        body = text.split("\n--\n")[0]
        self.sent[to] = SimpleNamespace(subject=subject, text=body, html=html or "", all=f"{subject}\n{body}")


@pytest.fixture
def mailbox(monkeypatch: pytest.MonkeyPatch) -> Mailbox:
    box = Mailbox()
    for module in (sudoo.mail, invitations, access_requests):
        monkeypatch.setattr(module, "mailer", lambda: box)
    monkeypatch.setattr(accounts, "get", PEOPLE.get)
    monkeypatch.setattr(accounts, "all_users", lambda: PEOPLE)
    monkeypatch.setattr(
        accounts, "find", lambda email: next((n for n, a in PEOPLE.items() if a["email"] == email), None)
    )
    return box


def record(title: str, text: str, **values: Any) -> dict[str, Any]:
    return {"id": "a1", "type": "instance_down", "severity": "problem", "title": title, "text": text, "hint": None,
            "details": [], "instance": "acme-main", "path": "/i/acme-main", "count": 1, "at": 1.0, **values}  # fmt: skip


DOWN = record(
    "acme-main is down",
    "Instance acme-main is stopped, for 5 minutes now. Open it to see its log, or restart it.",
    details=["Failed at: Restarting Odoo", "Last line: KeyError: partner", "Started by: omar"],
    count=3,
)


# ------------------------------------------------------------------ alerts


def test_an_alert_is_said_in_the_language_of_who_reads_it(mailbox: Mailbox) -> None:
    alerts.email(DOWN, ["sara@example.com", "tom@example.com"], "https://p.example")
    arabic, same = mailbox.sent["sara@example.com"], mailbox.sent["tom@example.com"]
    assert "acme-main" in arabic.subject and "توقفت" in arabic.subject and 'dir="rtl"' in arabic.html
    assert "5 دقائق" in arabic.text and "3 مرات" in arabic.text
    assert "KeyError: partner" in arabic.text  # the line of the log is quoted as it is
    assert not english(arabic.all), english(arabic.all)
    assert same.subject == "Sudoo.sh Alert: acme-main is down" and "Seen 3 times." in same.text


@pytest.mark.parametrize("language", ["en", "ar"])
def test_an_address_without_an_account_follows_the_panel_s_language(
    mailbox: Mailbox, monkeypatch: pytest.MonkeyPatch, language: str
) -> None:
    monkeypatch.setattr(settings, "default_language", language)
    alerts.email(DOWN, ["ops@example.com"], None)
    assert ("توقفت" in mailbox.sent["ops@example.com"].subject) == (language == "ar")


def test_the_certificate_e_mails_are_arabic_with_their_day(mailbox: Mailbox) -> None:
    facts = {"domain": "erp.client.com", "expires": "02 December 2026"}
    failed = record("Certificate of erp.client.com could not be issued",
                    "http://erp.client.com could not be reached from this server (timed out): port 80 must be open to "
                    "the internet.", type="certificate", key="certificate:x", facts=facts)  # fmt: skip
    soon = record("Certificate of erp.client.com expires on 02 December 2026",
                  "It was not renewed yet: the panel keeps trying.", type="certificate", key="certificate-expiring:x",
                  facts=facts)  # fmt: skip
    for one in (failed, soon):
        alerts.email(one, ["sara@example.com", "tom@example.com"], "https://p.example")
        sent = mailbox.sent["sara@example.com"]
        assert not english(sent.all), english(sent.all)
    assert "2 ديسمبر 2026" in sent.subject and "02 December 2026" in mailbox.sent["tom@example.com"].subject


def test_the_daily_summary_counts_and_lists_in_arabic(mailbox: Mailbox, monkeypatch: pytest.MonkeyPatch) -> None:
    now = time.time()
    monkeypatch.setattr(settings, "alert_digest", True)
    monkeypatch.setattr(alerts, "digest_slot", lambda now=None: now or 0)
    monkeypatch.setattr(alerts, "_all", lambda: {"a1": {**DOWN, "at": now - 60, "count": 1}})
    monkeypatch.setattr(alerts, "_save", lambda record: None)
    monkeypatch.setattr(alerts, "recipients", lambda: ["sara@example.com", "tom@example.com"])
    alerts.storage().delete(alerts.META, "digest")
    assert alerts.send_digest(now) == 1
    assert not english(mailbox.sent["sara@example.com"].all), english(mailbox.sent["sara@example.com"].all)
    assert "تنبيه واحد" in mailbox.sent["sara@example.com"].subject
    assert mailbox.sent["tom@example.com"].subject == "Sudoo.sh: 1 alert in the last day"


# ------------------------------------------------------------------ channels

NOTE = {"id": "n1", "event": "build_failed", "project": "acme", "project_name": "Acme", "severity": "problem",
        "title": "Build of main failed", "text": "The build failed.", "at": 1.0, "instance": None, "branch": "main",
        "details": ["Project: Acme", "Branch: main", "Commit: 3f2a91c <!channel> [x](http://e)"]}  # fmt: skip


@pytest.mark.parametrize("kind", ["slack", "discord", "teams", "telegram"])
def test_a_chat_channel_follows_the_panel_s_language(monkeypatch: pytest.MonkeyPatch, kind: str) -> None:
    english_one = json.dumps(channels.payload(kind, NOTE, "https://p.example", {}), ensure_ascii=False)
    assert "Build of main failed" in english_one and "Project: Acme" in english_one
    monkeypatch.setattr(settings, "default_language", "ar")
    arabic = json.dumps(channels.payload(kind, NOTE, "https://p.example", {}), ensure_ascii=False)
    assert "فشل بناء" in arabic and "المشروع" in arabic and "Build of" not in arabic and "Open Sudoo.sh" not in arabic
    if kind == "slack":
        assert "&lt;!channel&gt;" in arabic and "<!channel>" not in arabic
    if kind in ("discord", "teams"):
        assert "](http" not in arabic


def test_what_programs_read_stays_english(monkeypatch: pytest.MonkeyPatch) -> None:
    before = webhooks.payload(DOWN, "json", None, 1.0), channels.payload("webhook", NOTE, None, {}, 1.0)
    monkeypatch.setattr(settings, "default_language", "ar")
    assert before == (webhooks.payload(DOWN, "json", None, 1.0), channels.payload("webhook", NOTE, None, {}, 1.0))


# ------------------------------------------------------------------ invitations and access requests


@pytest.mark.parametrize(("inviter", "arabic"), [("sara", True), ("tom", False)])
def test_an_invitation_is_in_the_inviter_s_language(mailbox: Mailbox, inviter: str, arabic: bool) -> None:
    from flask import Flask, g

    invitation = {"email": "new@example.com", "role": "developer", "expires": 1796205600.0, "first_name": "Tom"}
    with Flask("t").test_request_context("/"):
        g.user = {"name": inviter, "role": "super_admin"}
        invitations.send_invitation(SimpleNamespace(token="t"), invitation)  # type: ignore[arg-type]
    sent = mailbox.sent["new@example.com"]
    assert ("مطوّر" in sent.text) == arabic and ("ديسمبر" in sent.text) == arabic
    assert not english(sent.all) if arabic else "Link works until: Wednesday 02 December 2026, 10:00 UTC" in sent.text


@pytest.mark.parametrize("language", ["en", "ar"])
def test_an_access_request_is_confirmed_in_the_panel_s_language(
    mailbox: Mailbox, monkeypatch: pytest.MonkeyPatch, language: str
) -> None:
    monkeypatch.setattr(settings, "default_language", language)
    access_requests._send_confirmation("203.0.113.9", "new@example.com", "Tom", 1796205600.0, "https://p.example/x")
    sent = mailbox.sent["new@example.com"]
    if language == "ar":
        assert not english(sent.all) and "الأربعاء 2 ديسمبر 2026" in sent.text
    else:
        assert "until Wednesday 02 December 2026, 10:00 UTC." in sent.text


def test_administrators_read_about_a_request_in_their_own_language(
    mailbox: Mailbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(access_requests, "_base", lambda: "https://p.example")
    access_requests._tell_administrators({"first_name": "Tom", "last_name": "", "email": "new@example.com"})
    assert not english(mailbox.sent["sara@example.com"].all)
    assert "asked for a Sudoo.sh account" in mailbox.sent["tom@example.com"].subject


# ------------------------------------------------------------------ access to a project

PROJECT = {"id": "acme", "name": "Acme"}


def test_the_access_e_mails_name_roles_rights_and_stages_in_arabic(
    mailbox: Mailbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(notices.threading, "Thread", lambda target, **_: SimpleNamespace(start=target))
    monkeypatch.setattr(settings, "access_emails", True)
    for before, after in (("none", "developer"), ("tester", "maintainer"), ("view", "none")):
        notices.storage().delete(notices.COLLECTION, "acme:sara")
        notices.notify(PROJECT, "sara", before, after, "GitHub")
        sent = mailbox.sent["sara@example.com"]
        assert not english(sent.all.replace("SQL", "")), sent.all
    notices.storage().delete(notices.COLLECTION, "acme:tom")
    notices.notify(PROJECT, "tom", "none", "developer", "GitHub")
    assert (
        "Developer" in mailbox.sent["tom@example.com"].text and "Production: " in mailbox.sent["tom@example.com"].text
    )


def test_a_request_for_temporary_access_counts_its_hours_in_arabic(
    mailbox: Mailbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(notices, "mailed_admins", lambda project: list(PEOPLE.items()))
    request = {"user": "omar", "level": "maintainer", "stage": "production", "hours": 2, "reason": "سبب"}
    notices.request_asked(PROJECT, request)
    sent = mailbox.sent["sara@example.com"]
    assert "ساعتين" in sent.text and "الإنتاج" in sent.text and "مشرف صيانة" in sent.text
    assert not english(sent.all.replace("omar", ""))
    assert (
        "**" not in sent.text
        and "Maintainer in production of Acme for 2 hours." in mailbox.sent["tom@example.com"].text
    )
    notices.request_decided(PROJECT, {**request, "user": "sara", "decided_by": "tom", "status": "refused"})
    assert not english(mailbox.sent["sara@example.com"].all)


def test_the_access_review_is_arabic(mailbox: Mailbox, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(notices, "mailed_admins", lambda project: list(PEOPLE.items()))
    monkeypatch.setattr(people.access, "level_and_source", lambda user, project: ("developer", "role"), raising=False)
    notices.send_review(PROJECT)
    sent = mailbox.sent["sara@example.com"]
    assert not english(re.sub("sara|tom", "", sent.all)), sent.all


@pytest.mark.parametrize(("status", "said"), [("success", "نجح"), ("failed", "أُعيدت البيئة كما كانت")])
def test_the_result_of_a_scheduled_update_is_arabic(monkeypatch: pytest.MonkeyPatch, status: str, said: str) -> None:
    sent: dict[str, str] = {}
    monkeypatch.setattr(deploy_windows, "_tell", lambda *_: None)
    monkeypatch.setattr(access, "scope_of_instance", lambda _: (PROJECT, "main"))
    monkeypatch.setattr(deploy_windows, "_recipients", lambda *_: list(PEOPLE.items()))
    monkeypatch.setattr(deploy_windows, "_mail", lambda to, key, account, **values: sent.update({to: values["result"]}))
    job = Job("acme-main", "Scheduled update", "update", "tom")
    job.details, job.status = {"deploy": {"kind": "scheduled", "by": "tom"}}, status
    deploy_windows.job_ended(job)
    assert said in sent["sara@example.com"] and english(sent["tom@example.com"])


def test_every_role_right_stage_and_source_has_its_arabic_word() -> None:
    for same, arabic in (
        (project_roles.LABELS, project_roles.LABELS_AR),
        (project_roles.RIGHT_LABELS, project_roles.RIGHT_LABELS_AR),
        (dict.fromkeys(project_roles.STAGES), project_roles.STAGES_AR),
        (people.SOURCE_LABELS, people.SOURCE_LABELS_AR),
    ):
        assert same.keys() == arabic.keys()
        assert all(re.search("[\u0600-\u06ff]", word) or word == "GitHub" for word in arabic.values())
    for method in methods.METHODS:  # an access e-mail names each way to sign in
        assert notices._how({"sign_in_methods": [method]}, True)


# ------------------------------------------------------------------ plugins


def test_a_plugin_notice_is_in_the_reader_s_language(mailbox: Mailbox) -> None:
    text = ("The licence of Acme ends on 2026-12-02. Renew it on app.sudoo.sh to keep it running; if it is not renewed, "
            "the panel switches it off at the end of its grace period.")  # fmt: skip
    plugin_manager._mail_super_admins("Acme ends soon", "Acme ends soon", text)
    assert (
        not english(mailbox.sent["sara@example.com"].all) and "ينتهي ترخيص" in mailbox.sent["sara@example.com"].subject
    )
    assert text in mailbox.sent["tom@example.com"].text


def test_every_e_mail_to_a_person_has_an_arabic_twin() -> None:
    from sudoo.mail.catalog import MESSAGES

    alone = {key for key in MESSAGES if not key.endswith("_ar") and f"{key}_ar" not in MESSAGES}
    assert alone == {"support_bundle"}  # to the support team's own address
    for key in (key for key in MESSAGES if key.endswith("_ar")):
        shown = compose(key, MESSAGES[key].samples())
        assert "{{" not in shown.text and shown.subject
