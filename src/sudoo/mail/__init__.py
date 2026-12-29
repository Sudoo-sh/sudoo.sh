"""Sending e-mail, through the mailer plugin named by the MAILER setting (base.py).

Every e-mail the panel sends is listed in catalog.py; its text is the built-in one or the one changed on the
E-mail templates page, and render.py turns it into a message. Call send(to, key, **values) with the values of its
placeholders.
"""

from __future__ import annotations

from functools import cache
from typing import Any

from sudoo import plugin_guard, plugins
from sudoo.config import settings

from .base import Attachment, Mailer, MailError

__all__ = ["Attachment", "MailError", "Mailer", "mailer", "send", "send_with_attachments"]


@cache
def mailer() -> Mailer:
    """The MAILER plugin; the default mailer when it cannot be loaded. An unexpected error from a mailer plugin
    becomes a MailError, which every sender handles (plugin_guard.py)."""
    plugin: Mailer = plugin_guard.load_safely(
        plugins.MAILER_GROUP, settings.mailer, settings, plugin_guard.default_of("mailer"),
        passthrough=(MailError,), wrap=MailError,
    )  # fmt: skip
    if plugin is None:
        from .none import NoMail

        return NoMail(settings)
    return plugin


plugin_guard.on_reset(plugins.MAILER_GROUP, mailer.cache_clear)


def send(to: str, key: str, *, mood: str | None = None, **values: Any) -> None:
    """Compose the e-mail `key` (catalog.MESSAGES) with these placeholder values and send it; raises MailError.
    `mood` (catalog.MOODS) chooses its colours when the sender knows how it went: "trouble", "done" or "calm".
    Nothing is sent for a plugin notice, which goes to super admins only, while SUPER_ADMIN_MAIL_PLUGINS is off."""
    from .render import compose

    if key in ("plugin_notice", "plugin_notice_ar") and not settings.super_admin_mail_plugins:
        return
    message = compose(key, values, mood=mood)
    mailer().send(to, message.subject, message.text, message.html)


def send_with_attachments(to: str, key: str, attachments: list[Attachment], **values: Any) -> None:
    """send(), with files (an .ics) when the mailer takes them (base.Mailer.send); without them otherwise."""
    from .render import compose

    message = compose(key, values)
    sender: Any = mailer()
    if attachments and _takes_attachments(sender):
        sender.send(to, message.subject, message.text, message.html, attachments=attachments)
    else:
        sender.send(to, message.subject, message.text, message.html)


def _takes_attachments(sender: Any) -> bool:
    import inspect

    try:
        parameters = inspect.signature(sender.send).parameters
    except (TypeError, ValueError):
        return False
    return "attachments" in parameters or any(p.kind is p.VAR_KEYWORD for p in parameters.values())
