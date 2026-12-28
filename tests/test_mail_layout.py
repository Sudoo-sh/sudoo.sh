"""Local layout fixtures only: no senders, mail accounts, or outbound messages."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import demo_mail
from sudoo.config import settings
from sudoo.mail import render, textformat
from sudoo.mail.catalog import MESSAGES, MOODS

PICTURES = Path(__file__).resolve().parent.parent / "web/public/mail"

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
    assert "max-width:640px" in composed.html
    assert "[if mso]" in composed.html
    assert "prefers-color-scheme: dark" in composed.html
    assert "mso-hide:all" in composed.html
    assert "<script" not in composed.html.lower()
    assert "<table" not in composed.text
    assert composed.subject and composed.text.strip()
    if key.endswith("_ar"):
        assert '<html lang="ar" dir="rtl">' in composed.html
        assert "بيئات Odoo على خادمك الخاص" in composed.text
        assert "Your Odoo instances" not in composed.text
        assert "the administrator" not in composed.html
    else:
        assert '<html lang="en">' in composed.html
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
    assert width("x" * 400) == 512  # never wider than the lines of the e-mail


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


def _composed(key: str, monkeypatch: pytest.MonkeyPatch, link: str | None = "https://panel.example.com",
              mood: str | None = None, **values: object) -> render.Composed:  # fmt: skip
    monkeypatch.setattr(render, "panel_url", lambda: link)
    monkeypatch.setattr(render, "_brand", lambda _: {})
    message = MESSAGES[key]
    return render.compose(key, {**message.samples(), **values}, render.default_text(message), mood)


def test_every_picture_an_e_mail_can_show_is_there_and_small() -> None:
    for mood in MOODS:
        for rtl in (False, True):
            for address in render.pictures("https://panel.example.com/", mood, rtl).values():
                assert address.startswith("https://panel.example.com/mail/")
                picture = PICTURES / address.rsplit("/", 1)[1]
                assert picture.is_file(), picture
                assert picture.stat().st_size < 40_000, picture
                # see-through where they fade: a mail program that darkens a message by itself leaves pictures as they are
                assert picture.read_bytes()[25] == 6, picture  # PNG colour type: with an alpha channel


def test_a_message_has_a_mood_and_the_sender_can_say_how_it_went(monkeypatch: pytest.MonkeyPatch) -> None:
    assert {message.mood for message in MESSAGES.values()} == set(MOODS)
    for key, message in MESSAGES.items():  # an Arabic e-mail looks like its English one
        if key.endswith("_ar"):
            assert message.mood == MESSAGES[key.removesuffix("_ar")].mood, key
    assert "/mail/land-calm.png" in _composed("sign_in_code", monkeypatch).html
    assert "/mail/land-calm-rtl.png" in _composed("sign_in_code_ar", monkeypatch).html
    assert "/mail/top-trouble.png" in _composed("alert", monkeypatch).html
    assert "/mail/top-done.png" in _composed("alert", monkeypatch, mood="done").html
    unknown = _composed("alert", monkeypatch, mood="../../secret").html
    assert "secret" not in unknown and "/mail/top-trouble.png" in unknown


@pytest.mark.parametrize(("severity", "mood"), [("problem", "trouble"), ("recovered", "done"), ("info", "calm")])
def test_an_alert_is_coloured_by_what_it_says(severity: str, mood: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo import alerts, mail

    sent: list[str | None] = []
    monkeypatch.setattr(mail, "mailer", lambda: type("Ready", (), {"ready": True}))
    monkeypatch.setattr(mail, "send", lambda to, key, *, mood=None, **values: sent.append(mood))
    record = {"type": "x", "severity": severity, "title": "T", "text": "t"}
    assert alerts.email(record, ["a@example.com"], None) == 1 and sent == [mood]


def test_without_the_panels_address_there_is_no_picture(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("sign_in_code", "alert", "invitation", "order_ready_ar"):
        page = _composed(key, monkeypatch, link=None).html
        assert "<img" not in page and "url(" not in page and "/mail/" not in page
        assert "Sudoo.sh" in page and 'class="mail-card"' in page


def test_the_facts_and_the_times_stand_above_the_button(monkeypatch: pytest.MonkeyPatch) -> None:
    invitation = _composed("invitation", monkeypatch)
    for part in (invitation.html, invitation.text):
        assert part.index("invites you") < part.index("Link works until") < part.index("Accept the invitation")
    stopped = _composed("instance_stopped", monkeypatch, expires="Tuesday", delete_on="next Tuesday")
    assert "Tuesday: It was stopped\nnext Tuesday: It will be deleted, with a backup" in stopped.text
    assert stopped.html.count('mail-dot-tone"') == 1  # the one that matters
    assert "It will be deleted, with a backup<br>" not in _composed("instance_stopped", monkeypatch, delete_on="").html


def test_a_layout_of_your_own_still_gets_what_it_had(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    (tmp_path / "layout.html").write_text(
        "{{ subject }}|{{ kicker }}|{{ title }}|{{ preheader }}|{{ panel_url }}|{{ panel_host }}|{{ hero_url }}|"
        "{% for label, value in facts %}{{ label }}={{ value }};{% endfor %}|{{ contact.name }}|{{ accent }}|{{ rtl }}|"
        "{{ brand.name }}|{% block content %}{% endblock %}"
    )
    monkeypatch.setattr(settings, "mail_templates_dir", str(tmp_path))
    page = _composed("invitation", monkeypatch).html
    assert "|Invitation|Sara Nassar would like you on the team.|" in page
    assert "|panel.example.com|https://panel.example.com/mail/invitation.gif|Invited by=Sara Nassar;" in page
    assert page.count("Accept the invitation") == 2 and "The link works once" in page  # the button and Outlook's


def test_the_layout_of_3_20_still_shows_everything(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Many own layouts are a copy of the one of 3.20: each fact once, and the times it never heard of."""
    (tmp_path / "layout.html").write_text((Path(__file__).parent / "data/mail-layout-3.20.html").read_text("utf-8"))
    monkeypatch.setattr(settings, "mail_templates_dir", str(tmp_path))
    invitation = _composed("invitation", monkeypatch).html
    assert invitation.count("Link works until") == 1 and "/mail/invitation.gif" in invitation
    for key, line in (("instance_stopped", "It will be deleted, with a backup"), ("instance_stopped_ar", "ستُحذف")):
        shown = _composed(key, monkeypatch, delete_on="on that day").html.split("</div>", 1)[
            1
        ]  # after the preview line
        assert line in shown and "on that day" in shown, key


def test_no_text_has_a_long_dash_or_names_our_tools() -> None:
    for key, message in MESSAGES.items():
        text = " ".join((message.preheader, message.subject, message.title, message.body))
        assert "\u2014" not in text and "\u2013" not in text, key
        assert "docker" not in text.lower() and "github" not in text.lower(), key


def test_the_accent_colours_the_button_also_in_the_dark(monkeypatch: pytest.MonkeyPatch) -> None:
    assert ".mail-button a" in _composed("test", monkeypatch).html  # the plum has a lighter one for the dark
    monkeypatch.setattr(settings, "brand_color", "#2563EB")
    page = _composed("test", monkeypatch).html
    assert 'bgcolor="#2563EB"' in page and ".mail-button a" not in page


def test_a_body_is_cut_at_its_first_button() -> None:
    pieces = textformat.parts("One\n\n[Go](https://a.example)\n\nTwo\n\n[On](https://b.example)", {})
    above, below = textformat.split(pieces)
    assert [p.text for p in above] == ["One"] and [p.button for p in below] == [True, False, True]
    assert textformat.split(textformat.parts("Only words", {}))[1] == []


def test_the_demo_shows_the_same_frame_and_texts() -> None:
    shown = json.loads(demo_mail.FILE.read_text(encoding="utf-8"))
    assert shown == json.loads(demo_mail.written()), "run: uv run python tests/demo_mail.py"


@pytest.mark.parametrize(("status", "mood"), [("approved", "done"), ("refused", "calm")])
def test_the_answer_to_a_request_is_coloured_by_the_answer(
    status: str, mood: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo import accounts
    from sudoo.projects import notices

    sent: list[object] = []
    monkeypatch.setattr(accounts, "get", lambda name: {"email": "a@example.com"})
    monkeypatch.setattr(notices, "_send", lambda *_, **values: sent.append(values["mood"]) or True)
    request = {"user": "a", "level": "maintainer", "stage": "production", "hours": 2, "reason": "r", "status": status}
    assert notices.request_decided({"id": "p"}, request) and sent == [mood]


@pytest.mark.parametrize(
    ("key", "status", "mood"),
    [
        ("maintenance_result", "done", "done"),
        ("maintenance_result", "failed", "trouble"),
        ("maintenance_result", "cancelled", "calm"),
        ("maintenance_planned", "planned", None),
    ],
)
def test_maintenance_is_coloured_by_how_it_went(
    key: str, status: str, mood: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo import mail, maintenance

    sent: list[str | None] = []
    monkeypatch.setattr(mail, "send", lambda to, key, *, mood=None, **values: sent.append(mood))
    monkeypatch.setattr(maintenance, "affected", lambda item: [])
    monkeypatch.setattr(maintenance, "title", lambda item, language: "Update Odoo")
    item = {"status": status, "reason": {"en": "r", "ar": "r"}, "estimated_minutes": 5, "deadline": 1.0}
    maintenance._send(item, key, "a", {"email": "a@example.com"}, "", False)
    assert sent == [mood]
