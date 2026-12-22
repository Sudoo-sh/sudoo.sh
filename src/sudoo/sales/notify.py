"""The e-mails of selling (mail/catalog_sales.py), sent in each person's language: an account's own (or the panel's
default), a customer's as recorded with their request. A missing mail server or a failed e-mail never stops what
sent it: the failure is audit-logged.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Mapping
from typing import Any

from sudoo import accounts, roles, super_admin_mail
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


def when(at: float | None, arabic: bool = False) -> str:
    """A time in the e-mail's language, in the panel's time zone (mail/dates.py)."""
    if not at:
        return ""
    from sudoo.mail.dates import long_date

    return f"{long_date(float(at), settings.zone, arabic, settings.mail_arabic_digits)} {settings.timezone}"


def contact() -> str:
    name, email, phone = settings.admin_contact_name, settings.admin_contact_email, settings.admin_contact_phone
    details = ", ".join(value for value in (email, phone) if value)
    who = name or brand.name() or "the seller"
    return f"{who} ({details})" if details else who


def _send(address: str, key: str, arabic: bool, **values: Any) -> bool:
    from sudoo.mail import Attachment, MailError, send_with_attachments

    attachments: list[Attachment] = values.pop("attachments", None) or []
    # a value that depends on the language (a date) is given as a function of it
    values = {key: value(arabic) if callable(value) else value for key, value in values.items()}
    try:
        send_with_attachments(address, f"{key}_ar" if arabic else key, attachments, **values)
    except (MailError, KeyError, ValueError) as error:
        audit.record(WHO, None, "e-mail not sent", ok=False, detail=f"{key}: {address}: {error}"[:300])
        return False
    return True


def _at(at: float | None) -> Any:
    """A date written in the language of whoever gets the e-mail."""
    return lambda arabic: when(at, arabic)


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


def _customer(order: Mapping[str, Any]) -> tuple[str, dict[str, Any]] | None:
    """The client account the order belongs to, when it has an e-mail address (else the customer gets no e-mail)."""
    name = str(order.get("customer") or "")
    account = accounts.get(name) if name else None
    if not account or not account.get("email") or accounts.is_disabled(account):
        return None
    return name, account


def _to_customer(order: Mapping[str, Any], key: str, reason: str = "", workspace_link: str = "", **more: Any) -> bool:
    found = _customer(order)
    if not found or not _ready():
        return False
    name, account = found
    return _send(str(account["email"]), key, accounts.language(account) == "ar",
                 name=account.get("first_name") or name, solution=order["solution"],
                 company=brand.name() or settings.admin_contact_name, contact=contact(),
                 workspace_link=workspace_link, reason=reason if settings.orders_email_share_reason else "",
                 **more)  # fmt: skip


def _signin_note(order: Mapping[str, Any]) -> Callable[[bool], str]:
    """The sentence about signing in for the ready e-mail (ORDERS_FIRST_SIGNIN), in the reader's language. Only a
    real invitation is promised: odoo_invite says "check your inbox" when Odoo sent it, else the plain sentence."""
    mode = settings.orders_first_signin
    sent = (order.get("first_signin") or {}).get("result") in ("invited", "exists")

    def note(arabic: bool) -> str:
        if mode == "odoo_invite" and sent:
            return ("تحقق من بريدك: وصلتك دعوة من Odoo الخاص بك لتعيين كلمة المرور. تصل الدعوة من عنوان Odoo الخاص بك، فليست رسالة مزعجة." if arabic
                    else "Check your inbox for the invitation from your Odoo, where you set your password. It comes from your own Odoo address, so it is not spam.")  # fmt: skip
        if mode == "seller_sends":
            return ("ستصلك دعوة تسجيل الدخول في رسالة منفصلة." if arabic
                    else "Your sign-in invitation will follow in a separate e-mail.")  # fmt: skip
        return ""

    return note


def order_ready(order: Mapping[str, Any]) -> bool:
    """ "Your Workspace is ready" (ORDERS_EMAIL_READY): once, to the order's customer, with the Workspace's address and
    never a password."""
    from sudoo.exposure import address

    if not settings.orders_email_ready or order.get("ready_email_at") or not order.get("instance"):
        return False
    return _to_customer(order, "order_ready", workspace_link=address(str(order["instance"])) or "",
                        signin_note=_signin_note(order))  # fmt: skip


def order_customer_returned(order: Mapping[str, Any]) -> bool:
    """A store order a layer returned (ORDERS_EMAIL_RETURNED): the customer cannot correct it, so they are told."""
    if not settings.orders_email_returned or order.get("source") != "api":
        return False
    step = (order.get("steps") or [{}])[-1]
    return _to_customer(order, "order_customer_returned", reason=str(step.get("reason") or ""))


def order_declined(order: Mapping[str, Any]) -> bool:
    """A store order the seller cancelled (ORDERS_EMAIL_DECLINED)."""
    if not settings.orders_email_declined or order.get("source") != "api":
        return False
    step = (order.get("steps") or [{}])[-1]
    return _to_customer(order, "order_declined", reason=str(step.get("reason") or ""))


# ---------------------------------------------------------------- demos


def _label(request: Mapping[str, Any]) -> str:
    """What the demo is of, for a mail: the solution, else the Product, else the branch, else "a demo" (sales/demos.py)."""
    from . import demos

    return demos.label(request, request.get("language") == "ar")


def demo_requested(request: Mapping[str, Any]) -> None:
    if not _ready():
        return
    who = f"{request['name']} ({request['email']})" + (f", {request['company']}" if request.get("company") else "")
    for name, account in accounts.all_users().items():
        role = str(account.get("role"))
        if role == roles.CLIENT or "demos.manage" not in roles.permissions(roles.normalize(role)):
            continue
        if super_admin_mail.skips(account, "demo_requests"):
            continue
        _to_account(name, "demo_requested", solution=_label(request), who=who,
                    preferred=request.get("preferred") or "-", link=f"{_base()}/demos")  # fmt: skip


def _calendar(request: Mapping[str, Any], cancel: bool = False) -> list[Any]:
    from sudoo.mail import Attachment

    from . import demos

    sequence = sum(1 for step in request.get("history") or [] if step.get("action") in ("scheduled", "rescheduled"))
    organizer = brand.name() or settings.admin_contact_name or "Sudoo.sh"
    data = demos.ics(request, organizer, settings.admin_contact_email, sequence + (1 if cancel else 0), cancel)
    return [Attachment("demo.ics", "text/calendar", data)]


def _specialists(request: Mapping[str, Any]) -> str:
    from . import demos

    return ", ".join(accounts.display_name(n, accounts.get(n) or {}) for n in demos.assignees_of(request))


def demo_booked(request: Mapping[str, Any]) -> None:
    from . import demos

    if not _ready():
        return
    company = brand.name() or settings.admin_contact_name
    common = {"solution": _label(request), "when": _at(request["start"]), "minutes": str(request["minutes"])}
    _send(str(request["email"]), "demo_booked", request.get("language") == "ar", name=request["name"],
          specialist=_specialists(request), company=company, contact=contact(),
          attachments=_calendar(request), **common)  # fmt: skip
    who = str(request["name"]) + (f", {request['company']}" if request.get("company") else "")
    for name in demos.assignees_of(request):
        _to_account(name, "demo_assigned", who=who, link=f"{_base()}/demos", attachments=_calendar(request),
                    **common)  # fmt: skip


def demo_reminder(request: Mapping[str, Any], key: str, now: float | None = None) -> None:
    if not _ready():
        return
    hours = max(1, math.ceil((float(request["start"]) - (time.time() if now is None else now)) / 3600))
    values = {"solution": _label(request), "when": _at(request["start"]), "hours": str(hours),
              "company": brand.name() or settings.admin_contact_name}  # fmt: skip
    _send(str(request["email"]), "demo_reminder", request.get("language") == "ar", name=request["name"], **values)
    from . import demos

    for name in demos.assignees_of(request):
        _to_account(name, "demo_reminder", **values)


def demo_cancelled(request: Mapping[str, Any], reason: str) -> None:
    if not _ready() or not request.get("start"):
        return
    _send(str(request["email"]), "demo_cancelled", request.get("language") == "ar", name=request["name"],
          solution=_label(request), when=_at(request["start"]), reason=reason,
          company=brand.name() or settings.admin_contact_name, contact=contact(),
          attachments=_calendar(request, cancel=True))  # fmt: skip


def demo_ready(request: Mapping[str, Any]) -> bool:
    """ "Your demo is ready" (DEMO_READY_EMAIL): to the customer who asked, in the language of their request; when
    the request has no address, to the person who booked it, in theirs."""
    from sudoo.exposure import address
    from sudoo.instances import operations, store

    if not _ready():
        return False
    name = str(request.get("instance") or "")
    try:
        ends = operations.expires_at(store.read_env(name))
    except (OSError, KeyError, ValueError):
        ends = None
    values = {
        "solution": _label(request),
        "demo_link": address(name) or "",
        "expires": _at(ends) if ends else "",
        "company": brand.name() or settings.admin_contact_name,
        "link": f"{_base()}/demos?tab=instances",
    }
    if request.get("email"):
        return _send(str(request["email"]), "demo_ready", request.get("language") == "ar",
                     name=request.get("name") or "", **values)  # fmt: skip
    booked = next((s.get("by") for s in reversed(request.get("history") or []) if s.get("action") == "scheduled"), "")
    return _to_account(str(booked), "demo_ready", **values) if booked else False


# ---------------------------------------------------------------- subscriptions


def _portal() -> str:
    from sudoo.projects import clients

    return clients.portal_url().rstrip("/")


def subscription_reminder(found: Mapping[str, Any], key: str, now: float | None = None) -> None:
    from . import heads

    if not _ready():
        return
    days = max(1, math.ceil((float(found["ends_at"]) - (time.time() if now is None else now)) / 86400))
    for name in heads.of_subscription(found):
        _to_account(name, "subscription_ending", solution=found["solution"], ends=_at(found["ends_at"]),
                    days=str(days), company=brand.name() or settings.admin_contact_name, contact=contact())  # fmt: skip
    audit.record(WHO, None, "subscription reminder sent", instance=found.get("instance"),
                 detail=f"{found['id']}: {key} days before the end")  # fmt: skip


def subscription_ended(found: Mapping[str, Any]) -> None:
    from . import heads

    if not _ready():
        return
    for name in heads.of_subscription(found):
        _to_account(name, "subscription_ended", solution=found["solution"],
                    ended=_at((found.get("end") or {}).get("finished_at") or found.get("ends_at")),
                    company=brand.name() or settings.admin_contact_name, contact=contact(),
                    link=f"{_portal()}/subscriptions")  # fmt: skip
