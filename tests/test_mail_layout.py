"""Local layout fixtures only: no senders, mail accounts, or outbound messages."""

from __future__ import annotations

import pytest

from sudoo.mail import render
from sudoo.mail.catalog import MESSAGES

CASES = (
    "sign_in_code",
    "sign_in_code_ar",
    "sign_in_notice",
    "sign_in_notice_ar",
    "role_raised",
    "role_raised_ar",
    "access_granted",
    "access_granted_ar",
    "alert_digest",
    "alert_digest_ar",
    "order_ready",
    "order_ready_ar",
)


@pytest.mark.parametrize("key", CASES)
def test_fixture_layout_and_plain_text(key: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(render, "panel_url", lambda: "https://panel.example.com")
    monkeypatch.setattr(render, "_brand", lambda _: {"name": "Olive Tools"})
    composed = render.compose(key, MESSAGES[key].samples(), render.default_text(MESSAGES[key]))
    assert 1_000 < len(composed.html.encode()) < 100_000
    assert 'class="mail-card"' in composed.html
    assert "max-width:600px" in composed.html
    assert "[if mso]" in composed.html
    assert "prefers-color-scheme: dark" in composed.html
    assert "mso-hide:all" in composed.html
    assert "<script" not in composed.html.lower()
    assert "<table" not in composed.text
    assert composed.subject and composed.text.strip()
    if key.endswith("_ar"):
        assert '<html lang="ar" dir="rtl">' in composed.html
        assert "أرسلت هذه الرسالة" in composed.html
        assert "بيئات Odoo على خادمك الخاص" in composed.text
        assert "Your Odoo instances" not in composed.text
        assert "the administrator" not in composed.html
    else:
        assert '<html lang="en" dir="ltr">' in composed.html
        assert "This message concerns your account" in composed.html
    if key in {"sign_in_code", "sign_in_code_ar"}:
        assert 'class="mail-code" dir="ltr"' in composed.html
    if key == "sign_in_code_ar":
        assert "صالح لمدة" in composed.text
        assert "Tap the code" not in composed.html
    if key == "alert_digest_ar":
        assert "التكرار: 3" in composed.text
        assert "times)" not in composed.html
