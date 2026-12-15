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
        assert '<html lang="en">' in composed.html
        assert "This message concerns your account" in composed.html
    if key in {"sign_in_code", "sign_in_code_ar"}:
        assert 'class="mail-code" dir="ltr"' in composed.html
    if key == "sign_in_code_ar":
        assert "صالح لمدة" in composed.text
        assert "Tap the code" not in composed.html
    if key == "alert_digest_ar":
        assert "التكرار: 3" in composed.text
        assert "times)" not in composed.html


def test_a_button_has_a_version_drawn_for_outlook() -> None:
    """Outlook on Windows ignores the padding of a link, so the coloured cell shrinks to the text: it gets a rounded
    VML button of its own (same link, label and colour), and the usual button is hidden from it."""
    from sudoo.mail import textformat

    html, text = textformat.render("[Open the panel](https://panel.example.com/i/acme)", {}, accent="#2563EB")
    outlook = html.split("<!--[if mso]>", 1)[1].split("<![endif]-->", 1)[0]
    assert "<v:roundrect" in outlook and 'href="https://panel.example.com/i/acme"' in outlook
    assert 'fillcolor="#2563EB"' in outlook and ">Open the panel</center>" in outlook
    assert 'xmlns:v="urn:schemas-microsoft-com:vml"' in outlook
    others = html.split("<!--[if !mso]><!-->", 1)[1].split("<!--<![endif]-->", 1)[0]
    assert 'href="https://panel.example.com/i/acme"' in others and "Open the panel</a>" in others
    assert text == "Open the panel: https://panel.example.com/i/acme"


def test_the_outlook_button_is_as_wide_as_its_label() -> None:
    from sudoo.mail import textformat

    def width(label: str) -> int:
        html = str(textformat.render(f"[{label}](https://panel.example.com)", {})[0])
        return int(html.split("width:", 1)[1].split("px", 1)[0])

    assert width("Go") == 160  # never narrower than a button
    assert width("Accept the invitation and open the project") > width("Open the panel") > 160
    assert width("x" * 400) == 520  # never wider than the e-mail


def _png(width: int, height: int) -> bytes:
    import struct

    return (
        b"\x89PNG\r\n\x1a\n"
        + struct.pack(">I", 13)
        + b"IHDR"
        + struct.pack(">II", width, height)
        + b"\x08\x06\x00\x00\x00"
    )


def _jpeg(width: int, height: int) -> bytes:
    import struct

    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    sof = b"\xff\xc0" + struct.pack(">HBHHB", 11, 8, height, width, 1) + b"\x01\x11\x00"
    return b"\xff\xd8" + app0 + sof + b"\xff\xd9"


def test_the_logo_size_is_read_from_the_picture() -> None:
    from sudoo.sales import brand

    assert brand.size_of(_png(300, 100)) == (300, 100)
    assert brand.size_of(_jpeg(64, 32)) == (64, 32)
    assert brand.size_of(b"\x89PNG\r\n\x1a\n") is None  # cut short
    assert brand.size_of(_png(300, 70_000)[:22]) is None  # cut in the middle of its height
    assert brand.size_of(b"GIF89a") is None


def test_the_logo_gets_a_width_outlook_keeps(monkeypatch: pytest.MonkeyPatch) -> None:
    """Outlook ignores a CSS height: without a width the logo shows at its own size. The width keeps its shape at the
    header's 28 pixels high, at most 140 wide."""
    import base64

    from sudoo.sales import brand

    def stored(picture: bytes) -> dict[str, str]:
        return {"name": "Olive Tools", "logo": base64.b64encode(picture).decode(), "digest": "d1"}

    monkeypatch.setattr(brand, "get", lambda: stored(_png(300, 100)))
    assert brand.for_mail("https://panel.example.com")["logo_width"] == "84"
    monkeypatch.setattr(brand, "get", lambda: stored(_png(2000, 100)))
    assert brand.for_mail("https://panel.example.com")["logo_width"] == "140"
    monkeypatch.setattr(brand, "get", lambda: stored(b"\x89PNG\r\n\x1a\n"))
    assert "logo_width" not in brand.for_mail("https://panel.example.com")

    monkeypatch.setattr(render, "panel_url", lambda: "https://panel.example.com")
    monkeypatch.setattr(
        render, "_brand", lambda _: {"name": "Olive Tools", "logo_url": "https://x/logo.png", "logo_width": "84"}
    )
    composed = render.compose(
        "order_ready", MESSAGES["order_ready"].samples(), render.default_text(MESSAGES["order_ready"])
    )
    assert 'src="https://x/logo.png"' in composed.html and 'width="84" height="28"' in composed.html
