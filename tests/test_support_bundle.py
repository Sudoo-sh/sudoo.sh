"""Support ownership (instances/support.py, web/v1/ownership.py): who is responsible for an instance, and the support
bundle sent to SUPPORT_BUNDLE_EMAIL after the person checks what it includes. Mail is recorded, not sent."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from flask.testing import FlaskClient

from sudoo import mail
from sudoo.config import live
from sudoo.instances import odoo, support
from tests.instance_helpers import make_instance, remove

Client = tuple[FlaskClient, dict[str, str]]
MADE: list[str] = []


@pytest.fixture(autouse=True)
def clean(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(odoo, "recent_log", lambda name, lines=300: "ERROR boom for bob@example.com\n")
    yield from remove(MADE)
    for key in ("support_contact", "support_bundle_email"):
        live.change({key: None})


def test_scrub_hides_addresses() -> None:
    assert support.scrub("mail to ada@example.org failed") == "mail to (address) failed"


def test_the_contact_is_the_setting_first() -> None:
    live.change({"support_contact": "Helpdesk, +1 555 0100"})
    assert support.contact() == "Helpdesk, +1 555 0100"


def test_build_keeps_only_the_chosen_parts_in_order() -> None:
    make_instance(MADE, "sb-dev", "development", CREATED_BY="admin1", GIT_BRANCH="main")
    found = support.build("sb-dev", ["logs", "versions"])
    assert list(found) == ["versions", "logs"]
    assert "Odoo: 18.0 community" in found["versions"] and "(address)" in found["logs"]
    assert "bob@example.com" not in support.text("sb-dev", found)


def test_responsibility_names_people_without_addresses(admin: Client) -> None:
    client, _ = admin
    make_instance(MADE, "sb-dev2", "development", CREATED_BY="admin1")
    data = client.get("/api/v1/instances/sb-dev2/responsibility").get_json()["data"]
    assert data["owner"] == "admin1" and data["owner_name"] == "Ada"
    assert data["bundle"] == {"available": False, "recipient": None, "parts": ["versions", "changes", "logs"]}
    assert "@" not in str(data["project_admins"])


def test_the_bundle_is_previewed_then_sent_after_confirming(admin: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    client, headers = admin
    make_instance(MADE, "sb-prod", "production", CREATED_BY="admin1")
    body = {"parts": ["versions", "logs"]}
    assert client.post("/api/v1/instances/sb-prod/support-bundle", json={**body, "confirm": True},
                       headers=headers).status_code == 409  # fmt: skip
    live.change({"support_bundle_email": "support@example.com"})
    preview = client.post("/api/v1/instances/sb-prod/support-bundle/preview", json=body, headers=headers)
    assert preview.status_code == 200 and set(preview.get_json()["data"]["parts"]) == {"versions", "logs"}
    sent: list[Any] = []
    monkeypatch.setattr(mail, "send_with_attachments", lambda to, key, files, **values: sent.append((to, key, files,
                                                                                                    values)))  # fmt: skip
    assert client.post("/api/v1/instances/sb-prod/support-bundle", json=body, headers=headers).status_code == 400
    bad = client.post("/api/v1/instances/sb-prod/support-bundle", json={"parts": ["secrets"], "confirm": True},
                      headers=headers)  # fmt: skip
    assert bad.status_code == 400 and not sent
    answer = client.post("/api/v1/instances/sb-prod/support-bundle", json={**body, "confirm": True}, headers=headers)
    assert answer.status_code == 200
    ((to, key, files, values),) = sent
    assert to == "support@example.com" and key == "support_bundle" and values["parts"] == "versions, logs"
    assert b"bob@example.com" not in files[0].content
    assert client.get("/api/v1/audit?limit=2").get_json()["data"][0]["event"] == "support bundle sent"


def test_a_failing_mail_server_is_said_and_logged(admin: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    client, headers = admin
    make_instance(MADE, "sb-prod2", "production")
    live.change({"support_bundle_email": "support@example.com"})

    def broken(*args: Any, **kwargs: Any) -> None:
        raise mail.MailError("connection refused")

    monkeypatch.setattr(mail, "send_with_attachments", broken)
    answer = client.post("/api/v1/instances/sb-prod2/support-bundle", json={"parts": ["versions"], "confirm": True},
                         headers=headers)  # fmt: skip
    assert answer.status_code == 502


def test_the_support_template_exists() -> None:
    from sudoo.mail import catalog

    assert "support_bundle" in catalog.MESSAGES
