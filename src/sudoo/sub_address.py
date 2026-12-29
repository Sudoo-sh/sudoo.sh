"""Sub-addressed e-mail addresses: name+tag@example.com is delivered to the inbox of name@example.com, so one person
can make many accounts with one mailbox.

SUB_ADDRESS_POLICY decides what happens when such an address is used to make an account (an invitation from the
Accounts page or a project's Clients tab, an access request, an e-mail change, a sign-up with GitHub):

    allow    accepted as any address (the default, as before)
    flag     accepted; the account is marked "sub_address_of" the address it shares an inbox with, the mark is
             audit-logged and the super admins are told by e-mail
    refuse   refused (422, audit-logged): an address with a tag, and an address whose normalised form is the
             normalised form of an existing account's (a+x@d when a@d exists, or a@d when a+x@d exists)

The policy applies to the domains of SUB_ADDRESS_DOMAINS (empty: every domain); SUB_ADDRESS_SEPARATORS are the
characters a tag starts with ("+" by default). normalise() is only used to compare: the address as typed is kept and
still receives the mail. Accounts made before the policy changed are not changed; the Accounts page lists them under
"Sub-addresses" (looks_like_one).
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal

from sudoo.config import settings

FIELD = "sub_address_of"
"""The account field of a flagged account: the address it shares an inbox with."""

TAG = "sub_address_tag"
SHARED = "sub_address_shared"


def separators() -> str:
    return str(settings.sub_address_separators or "+")


def domains() -> list[str]:
    return [d.strip().lower().lstrip("@") for d in str(settings.sub_address_domains or "").split(",") if d.strip()]


def _parts(email: str) -> tuple[str, str]:
    local, _, domain = email.strip().lower().rpartition("@")
    return local, domain


def _tag_at(local: str) -> int:
    """Where the tag starts in a local part (-1: none). A separator first in the local part is not a tag."""
    found = [local.find(mark) for mark in separators() if local.find(mark) > 0]
    return min(found) if found else -1


def normalise(email: str) -> str:
    """The address lower-cased, without the tag of its local part: Jane+Shop@Example.com -> jane@example.com. For
    comparing only."""
    local, domain = _parts(email)
    if not domain:
        return email.strip().lower()
    cut = _tag_at(local)
    return f"{local[:cut] if cut > 0 else local}@{domain}"


def in_scope(email: str) -> bool:
    """Whether the policy applies to the address's domain."""
    chosen = domains()
    return not chosen or _parts(email)[1] in chosen


def tagged(email: str) -> bool:
    return _tag_at(_parts(email)[0]) > 0


def twin(email: str, other_than: str | None = None, users: Mapping[str, Mapping[str, Any]] | None = None) -> str | None:
    """The address of another account that reaches the same inbox (same normalised form, another address), or None."""
    from sudoo import accounts

    wanted, typed = normalise(email), email.strip().lower()
    for name, user in (accounts.all_users() if users is None else users).items():
        other = str(user.get("email") or "")
        if name != other_than and other and other.lower() != typed and normalise(other) == wanted:
            return other
    return None


@dataclass(frozen=True)
class Verdict:
    action: Literal["flag", "refuse"]
    code: str
    base: str
    """The address the inbox belongs to: the normalised address, or the existing account's for a shared inbox."""

    @property
    def message(self) -> str:
        if self.code == TAG:
            return (
                f"This panel does not accept sub-addressed e-mail addresses (with a tag such as "
                f"name{separators()[0]}tag@). Use the address without the tag: {self.base}."
            )
        return "This address reaches the same inbox as an existing account. Use another address."


def judge(email: str | None, other_than: str | None = None) -> Verdict | None:
    """What the policy says about using `email` for an account (other_than: the account itself, for a change), or
    None when it is accepted as it is."""
    policy = str(settings.sub_address_policy or "allow")
    if policy == "allow" or not email or "@" not in email or not in_scope(email):
        return None
    action: Literal["flag", "refuse"] = "refuse" if policy == "refuse" else "flag"
    if tagged(email):
        return Verdict(action, TAG, normalise(email))
    shared = twin(email, other_than)
    return Verdict(action, SHARED, shared) if shared else None


class Refused(ValueError):
    def __init__(self, verdict: Verdict) -> None:
        super().__init__(verdict.message)
        self.verdict = verdict


def mark(email: str | None, other_than: str | None, users: Mapping[str, Mapping[str, Any]]) -> str | None:
    """The FIELD value of an account given `email` under "flag" (None: no mark). Called inside the accounts write."""
    if str(settings.sub_address_policy or "allow") != "flag" or not email or not in_scope(email):
        return None
    if tagged(email):
        return normalise(email)
    return twin(email, other_than, users)


def looks_like_one(name: str, account: Mapping[str, Any], users: Mapping[str, Mapping[str, Any]]) -> bool:
    """Whether the account is marked, or its address is a sub-address in the domains the policy covers, whatever the
    policy: what the Accounts page's Sub-addresses filter shows, so accounts made earlier can be reviewed."""
    email = str(account.get("email") or "")
    if account.get(FIELD):
        return True
    if not email or not in_scope(email):
        return False
    return tagged(email) or twin(email, name, users) is not None


# ---------------------------------------------------------------- audit and the super admins' e-mail


def record_refusal(user: str, ip: str | None, email: str, verdict: Verdict, where: str, target: str | None) -> None:
    from sudoo.core import audit

    audit.record(user, ip, "refused: sub-addressed e-mail", ok=False,
                 detail=f"{where}: {email} (same inbox as {verdict.base})", target=target or email)  # fmt: skip


def _spawn(fn: Callable[[], None]) -> None:
    """Run `fn` in the background, so an answer does not wait for the mail server (the tests run it at once)."""
    threading.Thread(target=fn, daemon=True, name="sub-address-mail").start()


def announce(username: str, before: Mapping[str, Any] | None, by: str, ip: str | None, link: str = "") -> bool:
    """After an account was made or its address changed: when it is newly marked, audit-log it and e-mail the super
    admins. Returns whether it was."""
    from sudoo import accounts, roles, super_admin_mail
    from sudoo.core import audit

    account = accounts.get(username) or {}
    base = account.get(FIELD)
    if not base or (before is not None and before.get(FIELD) == base and before.get("email") == account.get("email")):
        return False
    email = str(account.get("email") or "")
    audit.record(by, ip, "account flagged as a sub-address", detail=f"{email}: same inbox as {base}", target=username)
    admins = [
        str(user["email"])
        for user in accounts.all_users().values()
        if user.get("email")
        and roles.normalize(str(user.get("role"))) == "super_admin"
        and not accounts.is_disabled(user)
    ]
    who = f"{accounts.display_name(username, account)} ({email})"

    def tell() -> None:
        from sudoo.mail import MailError, mailer, send

        if not mailer().ready:
            return
        for address in admins:
            try:
                arabic = accounts.language_of(address) == "ar"
                key = "sub_address_flagged_ar" if arabic else "sub_address_flagged"
                send(address, key, account=who, base=str(base), link=link)
            except MailError as error:
                audit.record("system", None, "sub-address notice not sent", ok=False, detail=str(error)[:200],
                             target=username)  # fmt: skip

    if admins and super_admin_mail.wanted("sub_addresses"):
        _spawn(tell)
    return True
