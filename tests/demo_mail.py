"""The web demo's copy of the e-mails, web/src/demo/backend/mail.json: made from src/sudoo/mail/, so its page shows the
same texts in the same frame. After a change of a text, a block or the layout, write it again:

    uv run python tests/demo_mail.py
    (cd web && npx prettier --write src/demo/backend/mail.json)

tests/test_mail_layout.py checks that the file is up to date.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from unittest import mock

from sudoo.mail import render
from sudoo.mail.catalog import MESSAGES, Message
from sudoo.mail.textformat import Block

FILE = Path(__file__).resolve().parent.parent / "web/src/demo/backend/mail.json"
PANEL = "https://demo.sudoo.sh"


def _value(value: Any) -> Any:
    return {"html": str(value.html), "text": value.text} if isinstance(value, Block) else value


def _context(key: str) -> dict[str, Any]:
    """What the layout gets for this e-mail with its sample values."""
    seen: list[dict[str, Any]] = []

    class Template:
        def render(self, context: dict[str, Any]) -> str:
            seen.append(context)
            return ""

    environment = mock.Mock(get_template=lambda _: Template())
    with (
        mock.patch.object(render, "panel_url", lambda: PANEL),
        mock.patch.object(render, "_environment", lambda _: environment),
        mock.patch.object(render, "_brand", lambda _: {}),
    ):
        render.compose(key, MESSAGES[key].samples(), render.default_text(MESSAGES[key]))
    return seen[0]


def _page(context: dict[str, Any]) -> str:
    return render._environment("").get_template("message.html").render(context)


def _layout(key: str) -> str:
    """The frame with marks where the demo puts the texts and the colours of the mood."""
    marks = {name: f"@@{name.upper()}@@" for name in ("subject", "title", "preheader", "body_above", "body_below")}
    context = {
        **_context(key),
        **marks,
        "mood": "calm",
        "accent": "#714B67",
        "timeline": [],
        "facts_block": "@@MIDDLE@@",
        "contact": {"name": "Operations team", "email": "ops@example.com", "phone": ""},
        "pictures": {name: address.replace(PANEL, "") for name, address in
                     render.pictures(PANEL, "@@MOOD@@", render.is_rtl(key)).items()},
    }  # fmt: skip
    page = _page(context)
    page = re.sub(r"(\.mail-tone \{ color:|\.mail-dot-tone \{ background-color:)#[0-9A-F]{6}", r"\1@@TONE@@", page)
    return "\n".join(line.strip() for line in page.split("\n") if line.strip())


def _middle(key: str) -> dict[str, str]:
    """The facts and the times of an e-mail, which stand above its first button."""
    context = _context(key)
    facts, timeline = context["facts"], context["timeline"]
    if not facts and not timeline:
        return {"html": "", "text": ""}
    page = _page({**context, "body_above": "@@FROM@@", "body_below": "@@TO@@"})
    lines = page.split("@@FROM@@")[1].split("@@TO@@")[0].split("\n")
    text = [f"{when}: {what}" for when, what, _ in timeline] + [f"{label}: {value}" for label, value in facts]
    return {"html": "".join(line.strip() for line in lines), "text": "\n".join(text)}


def _message(message: Message) -> dict[str, Any]:
    return {
        "key": message.key,
        "name": message.name,
        "description": message.description,
        "recipients": message.recipients,
        "mood": message.mood,
        "preheader": message.preheader,
        "default": {"subject": message.subject, "title": message.title, "body": message.body},
        "placeholders": [{"name": p.name, "description": p.description, "kind": p.kind} for p in message.spec.values()],
        "required": list(message.required),
        "middle": _middle(message.key),
        "samples": {name: _value(value) for name, value in message.samples().items()},
    }


def made() -> dict[str, Any]:
    return {
        "layout": _layout("sign_in_code"),
        "layout_ar": _layout("sign_in_code_ar"),
        "messages": [_message(message) for message in MESSAGES.values()],
    }


def written() -> str:
    return json.dumps(made(), ensure_ascii=False, indent=2) + "\n"


if __name__ == "__main__":
    FILE.write_text(written(), encoding="utf-8")
    print(f"{FILE}: {len(MESSAGES)} e-mails")
