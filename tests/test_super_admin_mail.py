"""Which notices super admins get by e-mail (super_admin_mail.py, SUPER_ADMIN_MAIL_*): each kind goes to them by
default and stops when its switch is off, for super admins alone; the others who get the same e-mail still do."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator

import pytest
from flask import Flask

from sudoo import accounts, maintenance, panel_updates, plugin_manager, projects, sub_address
from sudoo.config import SUPER_ADMIN_MAIL_SETTINGS, Settings, live
from sudoo.instances import access_rules
from sudoo.premium import loader
from sudoo.projects import access, deploy_windows, notices
from sudoo.sales import notify
from sudoo.storage import storage
from sudoo.web.v1 import access_requests as requests_api
from test_invitations import FakeMailer, install_mailbox

ROOT, ADMIN = "sam-root", "sam-admin"
ROOT_MAIL, ADMIN_MAIL = f"{ROOT}@example.com", f"{ADMIN}@example.com"


@pytest.fixture
def mailbox(app: Flask, monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeMailer]:
    fake = install_mailbox(monkeypatch)
    monkeypatch.setattr(requests_api, "mailer", lambda: fake)
    monkeypatch.setattr(requests_api, "panel_url", lambda: "https://panel.example.com")
    monkeypatch.setattr(sub_address, "_spawn", lambda fn: fn())
    for name, role in ((ROOT, "super_admin"), (ADMIN, "admin")):
        accounts.create(name, role, "lantern-orchard-cobalt-58", must_change=False, email=f"{name}@example.com")
    yield fake
    for name in (ROOT, ADMIN):
        accounts.delete(name)
    live.change(dict.fromkeys(live.overrides()))


def _update() -> None:
    storage().delete(panel_updates.COLLECTION, panel_updates.STATE)
    panel_updates.record_release("99.0.0", "New.", None, "github")
    panel_updates.announce()


def _account_request() -> None:
    requests_api._tell_administrators({"email": "new@example.com", "first_name": "Huda"})


def _sub_address() -> None:
    name = f"sam{time.time_ns() % 10**10}"
    accounts.create(name, "viewer", "lantern-orchard-cobalt-58", must_change=False, email=f"{name}+a@example.com")
    accounts.update(name, **{sub_address.FIELD: f"{name}@example.com"})
    assert sub_address.announce(name, None, "admin1", None)
    accounts.delete(name)


def _maintenance() -> None:
    item = {"id": "m1", "kind": "panel_update", "version": "9.9.9", "status": "scheduled", "instances": [],
            "reason": {"en": "Because", "ar": "سبب"}, "estimated_minutes": 5, "window_start": time.time() + 7200,
            "deadline": time.time() + 86400}  # fmt: skip
    maintenance._mail(item, "maintenance_reminder")


def _project_request() -> None:
    made = projects.create(repository=f"Acme/mail-{time.time_ns()}", odoo_version="18.0", edition="community",
                           origin="linked", user="admin1")  # fmt: skip
    access.forget_restrictions()
    try:
        notices.request_asked(made, {"user": "someone", "level": "maintainer", "stage": "staging", "hours": 2,
                                     "reason": "a fix"})  # fmt: skip
    finally:
        projects.remove(made["id"])


def _demo_request() -> None:
    notify.demo_requested({"name": "Lena", "email": "lena@acme.example", "preferred": "", "language": "en"})


# the setting's kind -> what sends it, and whether an administrator gets the same e-mail
SENDERS: dict[str, tuple[Callable[[], None], bool]] = {
    "updates": (_update, False),
    "account_requests": (_account_request, True),
    "sub_addresses": (_sub_address, False),
    "maintenance": (_maintenance, True),
    "projects": (_project_request, True),
    "demo_requests": (_demo_request, True),
}


@pytest.mark.parametrize("kind", SENDERS)
def test_a_kind_is_sent_by_default_and_its_switch_stops_it_for_super_admins_only(
    mailbox: FakeMailer, kind: str
) -> None:
    send, administrators_too = SENDERS[kind]
    send()
    told = [mail["to"] for mail in mailbox.sent]
    assert ROOT_MAIL in told and (ADMIN_MAIL in told) is administrators_too
    mailbox.sent.clear()
    live.change({f"super_admin_mail_{kind}": False})
    send()
    told = [mail["to"] for mail in mailbox.sent]
    assert ROOT_MAIL not in told and (ADMIN_MAIL in told) is administrators_too


def test_plugin_and_premium_notices_have_one_switch(mailbox: FakeMailer) -> None:
    def both() -> list[str]:
        mailbox.sent.clear()
        plugin_manager._mail_super_admins("Ends soon", "Ends soon", "The licence ends soon.")
        loader._mail_super_admins("Switched off", "The plan changed.")
        return [mail["to"] for mail in mailbox.sent]

    assert both().count(ROOT_MAIL) == 2
    live.change({"super_admin_mail_plugins": False})
    assert both() == []


def test_access_rule_changes(mailbox: FakeMailer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(access_rules, "may_change", lambda user, name: user["name"] in (ROOT, ADMIN))
    monkeypatch.setattr(access_rules, "clients_of", lambda name: [])
    assert set(access_rules.recipients("shop", "someone")) == {ADMIN, ROOT}
    live.change({"super_admin_mail_access_rules": False})
    assert access_rules.recipients("shop", "someone") == [ADMIN]


def test_a_version_found_while_the_switch_is_off_is_told_once_it_is_on(mailbox: FakeMailer) -> None:
    live.change({"super_admin_mail_updates": False})
    _update()
    assert mailbox.sent == []
    live.change({"super_admin_mail_updates": True})
    assert panel_updates.announce() >= 1


def test_who_scheduled_an_update_is_told_whatever_the_switch_says(mailbox: FakeMailer) -> None:
    live.change({"super_admin_mail_projects": False})
    made = projects.create(repository=f"Acme/mail-{time.time_ns()}", odoo_version="18.0", edition="community",
                           origin="linked", user="admin1")  # fmt: skip
    try:
        assert ROOT not in dict(deploy_windows._recipients(made))
        assert ROOT in dict(deploy_windows._recipients(made, ROOT))
    finally:
        projects.remove(made["id"])


def test_every_switch_is_on_by_default_and_the_security_ones_say_so() -> None:
    assert set(SUPER_ADMIN_MAIL_SETTINGS) == {
        f"super_admin_mail_{kind}" for kind in (*SENDERS, "plugins", "access_rules")
    }
    for name in SUPER_ADMIN_MAIL_SETTINGS:
        assert Settings.model_fields[name].default is True
    for name in ("super_admin_mail_plugins", "super_admin_mail_sub_addresses", "super_admin_mail_access_rules",
                 "sign_in_email"):  # fmt: skip
        assert "security" in (Settings.model_fields[name].description or ""), name
