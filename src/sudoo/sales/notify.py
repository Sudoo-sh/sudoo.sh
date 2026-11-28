"""The e-mails of selling (mail/catalog_sales.py), sent in each person's language: an account's own (or the panel's
default), a customer's as recorded with their request. A missing mail server or a failed e-mail never stops what
sent it: the failure is audit-logged.
"""

from __future__ import annotations

import math
import time
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from sudoo import accounts, roles
from sudoo.config import settings
from sudoo.core import audit

from . import brand, team

WHO = "sales"


def _ready() -> bool:
    from sudoo.mail import mailer

    return bool(mailer().ready)


def _base() -> str:
    from sudoo.mail.render import panel_url

    return (panel_url() or "").rstrip("/")


def when(at: float | None) -> str:
    if not at:
        return ""
    return f"{datetime.fromtimestamp(float(at), settings.zone):%A %d %B %Y, %H:%M} {settings.timezone}"


def contact() -> str:
    name, email, phone = settings.admin_contact_name, settings.admin_contact_email, settings.admin_contact_phone
    details = ", ".join(value for value in (email, phone) if value)
    who = name or brand.name() or "the seller"
    return f"{who} ({details})" if details else who


def _send(address: str, key: str, arabic: bool, **values: Any) -> bool:
    from sudoo.mail import Attachment, MailError, send_with_attachments

    attachments: list[Attachment] = values.pop("attachments", None) or []
    try:
        send_with_attachments(address, f"{key}_ar" if arabic else key, attachments, **values)
    except (MailError, KeyError, ValueError) as error:
        audit.record(WHO, None, "e-mail not sent", ok=False, detail=f"{key}: {address}: {error}"[:300])
        return False
    return True


def _to_account(name: str, key: str, **values: Any) -> bool:
    account = accounts.get(name)
    if not account or not account.get("email") or accounts.is_disabled(account):
        return False
    return _send(str(account["email"]), key, accounts.language(account) == "ar",
                 name=account.get("first_name") or name, **values)  # fmt: skip


# ---------------------------------------------------------------- orders


def order_waiting(order: Mapping[str, Any]) -> None:
    if not _ready() or order.get("status") != "pending":
        return
    from . import orders

    layer = team.layers()[int(order["layer"])]
    for name in layer["members"]:
        account = accounts.get(name)
        if not account or orders.waiting_for({**account, "name": name}, order) is None:
            continue
        _to_account(name, "order_waiting", solution=order["solution"], customer=order["customer_name"],
                    layer=layer["name"], link=f"{_base()}/orders/{order['id']}")  # fmt: skip


def order_returned(order: Mapping[str, Any]) -> None:
    if not _ready():
        return
    step = (order.get("steps") or [{}])[-1]
    _to_account(str(order.get("created_by")), "order_returned", solution=order["solution"],
                customer=order["customer_name"], layer=step.get("layer_name", ""), reason=step.get("reason", ""),
                by=step.get("by", ""), link=f"{_base()}/orders/{order['id']}")  # fmt: skip


# ---------------------------------------------------------------- demos


def demo_requested(request: Mapping[str, Any]) -> None:
    if not _ready():
        return
    who = f"{request['name']} ({request['email']})" + (f", {request['company']}" if request.get("company") else "")
    for name, account in accounts.all_users().items():
        role = str(account.get("role"))
        if role == roles.CLIENT or "demos.manage" not in roles.permissions(roles.normalize(role)):
            continue
        _to_account(name, "demo_requested", solution=request["solution"], who=who,
                    preferred=request.get("preferred") or "-", link=f"{_base()}/demos")  # fmt: skip


def _calendar(request: Mapping[str, Any], cancel: bool = False) -> list[Any]:
    from sudoo.mail import Attachment

    from . import demos

    sequence = sum(1 for step in request.get("history") or [] if step.get("action") in ("scheduled", "rescheduled"))
    organizer = brand.name() or settings.admin_contact_name or "Sudoo.sh"
    data = demos.ics(request, organizer, settings.admin_contact_email, sequence + (1 if cancel else 0), cancel)
    return [Attachment("demo.ics", "text/calendar", data)]


def _specialist(name: str) -> str:
    account = accounts.get(name) or {}
    return accounts.display_name(name, account)


def demo_booked(request: Mapping[str, Any]) -> None:
    if not _ready():
        return
    company = brand.name() or settings.admin_contact_name
    common = {"solution": request["solution"], "when": when(request["start"]), "minutes": str(request["minutes"])}
    _send(str(request["email"]), "demo_booked", request.get("language") == "ar", name=request["name"],
          specialist=_specialist(str(request["assignee"])), company=company, contact=contact(),
          attachments=_calendar(request), **common)  # fmt: skip
    who = str(request["name"]) + (f", {request['company']}" if request.get("company") else "")
    _to_account(str(request["assignee"]), "demo_assigned", who=who, link=f"{_base()}/demos",
                attachments=_calendar(request), **common)  # fmt: skip


def demo_reminder(request: Mapping[str, Any], key: str, now: float | None = None) -> None:
    if not _ready():
        return
    hours = max(1, math.ceil((float(request["start"]) - (time.time() if now is None else now)) / 3600))
    values = {"solution": request["solution"], "when": when(request["start"]), "hours": str(hours),
              "company": brand.name() or settings.admin_contact_name}  # fmt: skip
    _send(str(request["email"]), "demo_reminder", request.get("language") == "ar", name=request["name"], **values)
    _to_account(str(request["assignee"]), "demo_reminder", **values)


def demo_cancelled(request: Mapping[str, Any], reason: str) -> None:
    if not _ready() or not request.get("start"):
        return
    _send(str(request["email"]), "demo_cancelled", request.get("language") == "ar", name=request["name"],
          solution=request["solution"], when=when(request["start"]), reason=reason,
          company=brand.name() or settings.admin_contact_name, contact=contact(),
          attachments=_calendar(request, cancel=True))  # fmt: skip


# ---------------------------------------------------------------- subscriptions


def _portal() -> str:
    from sudoo.projects import clients

    return clients.portal_url().rstrip("/")


def subscription_reminder(found: Mapping[str, Any], key: str, now: float | None = None) -> None:
    if not _ready() or not found.get("customer"):
        return
    days = max(1, math.ceil((float(found["ends_at"]) - (time.time() if now is None else now)) / 86400))
    _to_account(str(found["customer"]), "subscription_ending", solution=found["solution"], ends=when(found["ends_at"]),
                days=str(days), company=brand.name() or settings.admin_contact_name, contact=contact())  # fmt: skip
    audit.record(WHO, None, "subscription reminder sent", instance=found.get("instance"),
                 detail=f"{found['id']}: {key} days before the end")  # fmt: skip


def subscription_ended(found: Mapping[str, Any]) -> None:
    if not _ready() or not found.get("customer"):
        return
    _to_account(str(found["customer"]), "subscription_ended", solution=found["solution"],
                ended=when((found.get("end") or {}).get("finished_at") or found.get("ends_at")),
                company=brand.name() or settings.admin_contact_name, contact=contact(),
                link=f"{_portal()}/subscriptions")  # fmt: skip
