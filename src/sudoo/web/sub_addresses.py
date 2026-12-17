"""SUB_ADDRESS_POLICY at the API (sub_address.py): screen() refuses an address before anything is made (422 with
the problem code "sub_address_tag" or "sub_address_shared", audit-logged); announce() audit-logs and tells the super
admins when an account was just marked under "flag"."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from flask import g, request
from werkzeug.exceptions import UnprocessableEntity

from sudoo import sub_address

from .security import client_ip


class Refused(UnprocessableEntity):
    """422 whose problem details carry the code (and, for a tag, the address without it) for the web app's words."""

    def __init__(self, verdict: sub_address.Verdict) -> None:
        super().__init__(verdict.message)
        self.problem: dict[str, Any] = {"code": verdict.code}
        if verdict.code == sub_address.TAG:  # never the address of another account
            self.problem["base"] = verdict.base


def _actor() -> str:
    user = g.get("user")
    return str(user["name"]) if user else "-"


def screen(email: str | None, where: str, *, other_than: str | None = None, target: str | None = None) -> None:
    """Refuse (422, audit-logged) an address SUB_ADDRESS_POLICY=refuse does not accept for an account."""
    verdict = sub_address.judge(email, other_than)
    if verdict is not None and verdict.action == "refuse" and email:
        sub_address.record_refusal(_actor(), client_ip(), email, verdict, where, target)
        raise Refused(verdict)


def announce(username: str, before: Mapping[str, Any] | None = None, by: str | None = None) -> bool:
    """After an account was made or its address changed (`before`: the account as it was)."""
    from sudoo.mail.render import panel_url

    base = (panel_url() or request.host_url).rstrip("/")
    return sub_address.announce(username, before, by or _actor(), client_ip(), link=f"{base}/accounts")
