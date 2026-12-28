"""Second factor "email": a 6-digit code sent to the account's e-mail address, from the panel's mailbox.

Setting it up confirms the address: a code is sent to it and must be typed back. Offered only when e-mail is set
up (a mailer that is ready, see mail/).
"""

from __future__ import annotations

import re
import time
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sudoo import accounts
from sudoo.config import Settings, settings
from sudoo.mail import mailer, send
from sudoo.mail.catalog import code_block, details_block
from sudoo.mail.dates import long_date
from sudoo.mail.render import is_rtl

from . import codes
from .base import Account, RequestInfo

EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[A-Za-z0-9.-]{1,253}\.[A-Za-z]{2,63}$")


def masked(address: str) -> str:
    """y***@example.com: enough to recognise, not enough to collect."""
    local, _, domain = address.partition("@")
    return f"{local[:1]}***@{domain}"


def for_account(template: str, account: Account) -> str:
    """The e-mail `template` in the language the account uses: its Arabic version is another one, ending in _ar."""
    return f"{template}_ar" if accounts.language(dict(account)) == "ar" else template


def requested(origin: RequestInfo, arabic: bool) -> dict[str, Any]:
    """The values that say when, from where and from which device a code was asked for, and all three in a box."""
    at = origin.at or time.time()
    if arabic:
        when = f"{long_date(at, ZoneInfo('UTC'), True, settings.mail_arabic_digits)} UTC"
        rows = [("الوقت", when), ("العنوان", origin.ip), ("الجهاز", origin.browser_ar)]
        return {"time": when, "ip": origin.ip, "device": origin.browser_ar,
                "request": details_block(rows, "تفاصيل الطلب")}  # fmt: skip
    when = datetime.fromtimestamp(at, UTC).strftime("%A %d %B %Y, %H:%M UTC")
    rows = [("When", when), ("From", origin.ip), ("Device", origin.browser)]
    return {"time": when, "ip": origin.ip, "device": origin.browser, "request": details_block(rows, "Requested")}


def send_code(address: str, name: str, code: str, origin: RequestInfo, template: str) -> None:
    """E-mail a code (mail/catalog.py: sign_in_code, step_up_code, email_confirmation or email_sign_in_code, or their
    Arabic versions, for_account) with when, from where and from which device it was asked for. Raises MailError."""
    arabic = is_rtl(template)
    minutes = codes.VALID_SECONDS // 60
    send(
        address,
        template,
        name=name,
        code=code,
        minutes=minutes,
        code_box=code_block(code, minutes, arabic=arabic),
        **requested(origin, arabic),
    )


class EmailCode:
    name = "email"
    label = "E-mail code"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @property
    def available(self) -> bool:
        return mailer().ready

    def enrolled(self, account: Account) -> bool:
        return "email" in account.get("second_factors", {}) and bool(account.get("email"))

    def _send(
        self,
        address: str,
        username: str,
        account: Account,
        code: str,
        origin: RequestInfo,
        *,
        setup: bool = False,
        step_up: bool = False,
    ) -> None:
        template = "email_confirmation" if setup else "step_up_code" if step_up else "sign_in_code"
        send_code(address, username, code, origin, for_account(template, account))

    def challenge(self, username: str, account: Account, origin: RequestInfo) -> dict[str, Any]:
        code = codes.new((username, "sign-in"))
        self._send(account["email"], username, account, code, origin)
        return {"sent_to": masked(account["email"])}

    def verify(self, username: str, account: Account, code: str) -> bool:
        return codes.check((username, "sign-in"), code)[0]

    def challenge_keyed(
        self, username: str, account: Account, origin: RequestInfo, key: tuple[str, str]
    ) -> dict[str, Any]:
        """A code of another purpose than signing in, kept under `key` (the caller names the purpose and what it is tied
        to). The sign-in code of the same account is neither replaced nor accepted for it, and the other way round."""
        if key[1] == "sign-in":
            raise ValueError("The sign-in code has its own challenge.")
        code = codes.new(key)
        self._send(account["email"], username, account, code, origin, step_up=True)
        return {"sent_to": masked(account["email"])}

    def verify_keyed(self, key: tuple[str, str], code: str) -> bool:
        return key[1] != "sign-in" and codes.check(key, code)[0]

    def begin_setup(
        self, username: str, account: Account, details: dict[str, Any], origin: RequestInfo
    ) -> dict[str, Any]:
        # the account's own sign-in address unless another one is given ("send codes to another address")
        address = str(details.get("email") or account.get("email") or "").strip()
        if not EMAIL_RE.match(address):
            raise ValueError("Enter a valid e-mail address.")
        code = codes.new((username, "email-setup"), value=address)
        self._send(address, username, account, code, origin, setup=True)
        return {"sent_to": masked(address)}

    def finish_setup(self, username: str, account: Account, code: str) -> dict[str, Any] | None:
        right, address = codes.check((username, "email-setup"), code)
        if not right:
            return None
        factors = {**account.get("second_factors", {}), "email": {"added": int(time.time())}}
        return {"email": address, "second_factors": factors}

    def remove(self, account: Account) -> dict[str, Any]:
        factors = {k: v for k, v in account.get("second_factors", {}).items() if k != "email"}
        return {"second_factors": factors}
