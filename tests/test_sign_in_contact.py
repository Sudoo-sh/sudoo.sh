"""The sign-in page's "Contact the administrator" card: what GET /api/v1/contact gives it, and the page's strict
security policy, which the card (links, a copy button, no inline style or script) leaves as it was."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from flask import Flask

from sudoo.config import live
from sudoo.web import security

ROOT = Path(__file__).resolve().parents[1]

# the policies as they were before the card: a change here must be deliberate
WEB_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
    "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self' https://github.com; "
    "frame-ancestors 'none'"
)
API_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
    "font-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    yield
    live.change(dict.fromkeys(live.overrides()))


def test_the_contact_card_gets_the_administrators_name_e_mail_and_phone_without_signing_in(app: Flask) -> None:
    live.change(
        {"admin_contact_name": "Sam", "admin_contact_email": "sam@example.com", "admin_contact_phone": "+1 555"}
    )
    answer = app.test_client().get("/api/v1/contact")
    assert answer.status_code == 200
    data = answer.get_json()["data"]
    assert (data["name"], data["email"], data["phone"]) == ("Sam", "sam@example.com", "+1 555")


def test_the_contact_card_gets_empty_fields_when_nothing_is_set(app: Flask) -> None:
    data = app.test_client().get("/api/v1/contact").get_json()["data"]
    assert (data["name"], data["email"], data["phone"]) == ("the administrator", "", "")


def test_the_strict_content_security_policy_is_unchanged() -> None:
    caddyfile = (ROOT / "web" / "Caddyfile").read_text()
    policies = re.findall(r'Content-Security-Policy "([^"]+)"', caddyfile)
    assert WEB_POLICY in policies
    assert security.CONTENT_SECURITY_POLICY == API_POLICY
    for policy in [*policies, security.CONTENT_SECURITY_POLICY]:
        assert "unsafe-inline" not in policy and "unsafe-eval" not in policy
