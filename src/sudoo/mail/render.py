"""Turning one of the panel's e-mails into a message: subject, an HTML part and a plain-text part (for mail programs
that show text only).

The text of each e-mail is its built-in text (catalog.py), or the one changed on the E-mail templates page
(overrides.py), in the plain format of textformat.py: placeholders and a little formatting, never template code. The
HTML part puts it in the frame every e-mail shares, templates/layout.html (Jinja, part of the panel's code). To
change that frame, put a layout.html in a folder and set MAIL_TEMPLATES_DIR to it. The accent colour is BRAND_COLOR.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from jinja2 import ChoiceLoader, Environment, FileSystemLoader, PackageLoader, select_autoescape

from sudoo.config import Settings, settings

from . import overrides, textformat
from .catalog import MESSAGES, MOODS, Message, details_block

log = logging.getLogger(__name__)

FOOTER = "--\nSudoo.sh - Your Odoo instances, on your own server."
FOOTER_AR = "--\nSudoo.sh - بيئات Odoo على خادمك الخاص."


@dataclass(frozen=True, slots=True)
class Text:
    """What can be changed of an e-mail."""

    subject: str
    title: str
    body: str


@dataclass(frozen=True, slots=True)
class Composed:
    subject: str
    text: str
    html: str


@cache
def _environment(custom_dir: str) -> Environment:
    loaders: list[Any] = [FileSystemLoader(custom_dir)] if custom_dir and Path(custom_dir).is_dir() else []
    loaders.append(PackageLoader("sudoo.mail", "templates"))
    return Environment(
        loader=ChoiceLoader(loaders),
        autoescape=select_autoescape(enabled_extensions=("html",), default_for_string=True),
        trim_blocks=True,
        lstrip_blocks=True,
    )


def panel_url() -> str | None:
    try:
        from sudoo import exposure

        return exposure.address(exposure.PANEL)
    except Exception:  # noqa: BLE001 - an e-mail without the panel's link is still worth sending
        return None


def default_text(message: Message) -> Text:
    return Text(message.subject, message.title, message.body)


def current_text(message: Message) -> Text:
    """The text in use: the changed one when it is still valid, else the built-in one."""
    saved = overrides.get(message.key)
    if not saved:
        return default_text(message)
    text = Text(str(saved.get("subject", "")), str(saved.get("title", "")), str(saved.get("body", "")))
    if textformat.problems(text.subject, text.title, text.body, message.spec, message.required):
        log.warning("mail: the changed text of %s is no longer valid; the built-in text is used", message.key)
        return default_text(message)
    return text


def _brand(link: str | None) -> dict[str, str]:
    """The company's name and logo for an e-mail to its customers; {} when it has set neither or they cannot be
    read (the e-mail is sent with the usual header)."""
    try:
        from sudoo.sales import brand

        return brand.for_mail(link)
    except Exception:  # noqa: BLE001 - an e-mail without the logo is still worth sending
        return {}


def is_rtl(key: str) -> bool:
    """Whether the e-mail `key` is written in a right-to-left language (its Arabic version: the key ends in _ar)."""
    return key.endswith("_ar")


def pictures(link: str | None, mood: str, rtl: bool) -> dict[str, str]:
    """The addresses of the pictures an e-mail of this mood shows; {} without the panel's address, which serves them
    (web/public/mail/): the e-mail is then plain paper. They are see-through where they fade, so they also fit a sheet
    that a mail program darkened by itself; mark_dark and night are for programs that follow the dark mode below."""
    if not link:
        return {}
    base = f"{link.rstrip('/')}/mail"
    side = "-rtl" if rtl else ""  # the sun stands on the side where the lines end
    return {
        "mark": f"{base}/letter-mark.png",
        "mark_dark": f"{base}/letter-mark-dark.png",
        "top": f"{base}/top-{mood}.png",
        "land": f"{base}/land-{mood}{side}.png",
        "night": f"{base}/land-night{side}.png",  # one night for all moods
    }


def compose(key: str, values: dict[str, Any], text: Text | None = None, mood: str | None = None) -> Composed:
    """The e-mail `key` with these placeholder values, in its current text (or `text`, for a preview). `mood`
    (catalog.MOODS) when the sender knows how it went; else the one of the e-mail."""
    message = MESSAGES[key]
    chosen = text or current_text(message)
    link = panel_url()
    known = {"panel_link": link or "", **{k: v for k, v in values.items() if k in message.spec}}
    subject = textformat.fill(chosen.subject, known)[: textformat.MAX_SUBJECT]
    pieces = textformat.parts(chosen.body, known, settings.brand_color)
    (above, text_above), (below, text_below) = map(textformat.joined, textformat.split(pieces))
    host = urlsplit(link).netloc if link else ""
    filled = {**known, "panel_host": host}
    facts = [(label, textformat.fill(value, filled)) for label, value in message.facts]
    facts = [(label, value) for label, value in facts if value.strip()]
    timeline = [
        (textformat.fill(when, filled), textformat.fill(what, filled), one) for when, what, one in message.timeline
    ]
    timeline = [(when, what, one) for when, what, one in timeline if when.strip()]
    middle = [f"{when}: {what}" for when, what, _ in timeline] + [f"{label}: {value}" for label, value in facts]
    body_text = "\n\n".join(part for part in (text_above, "\n".join(middle), text_below) if part)
    rtl = is_rtl(key)
    contact = settings.admin_contact
    if rtl and contact.get("name") == Settings.model_fields["admin_contact_name"].default:
        contact = {**contact, "name": "المسؤول"}
    tone = mood if mood in MOODS else message.mood
    context = {
        "subject": subject,
        "kicker": textformat.fill(message.kicker, known),
        "title": textformat.fill(chosen.title, known),
        "preheader": textformat.fill(message.preheader, known)[:120],
        # the whole text for a layout of your own, with the times in it: one made before them does not ask for them
        "body": above + (details_block([(what, when) for when, what, _ in timeline]).html if timeline else "") + below,
        # the same body in two: up to its first button, and the rest. The facts and the times stand between them
        "body_above": above,
        "body_below": below,
        "timeline": timeline,
        "facts_block": details_block(facts).html,
        "mood": tone,
        "pictures": pictures(link, tone, rtl),
        "panel_url": link,
        "panel_host": host,
        # for a layout of your own (MAIL_TEMPLATES_DIR); served by the panel, so it needs the panel's address
        "hero_url": f"{link.rstrip('/')}/mail/{message.hero}" if message.hero and link else "",
        "facts": facts,
        "contact": contact,
        "accent": settings.brand_color,
        "rtl": rtl,
        "brand": _brand(link) if message.branded else {},
    }
    page = _environment(settings.mail_templates_dir).get_template("message.html").render(context)
    footer = FOOTER_AR if rtl else FOOTER
    return Composed(subject, f"{body_text}\n\n{footer}\n", page)
