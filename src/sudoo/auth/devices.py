"""Known devices (Task 123): the browsers an account has signed in from, so the "New sign-in" e-mail goes only when
the device is new (SIGN_IN_EMAIL_WHEN, "new_device" by default).

A device is what the panel can tell about a browser and nothing more:

    the device id   256 random bits in the browser's own long-lived cookie (`sudoo_device`: HttpOnly, SameSite=Lax,
                    Secure on HTTPS, path /, DEVICE_COOKIE_DAYS). It is not tied to the session: signing out keeps it.
    the browser     its family from the User-Agent, without the version ("Chrome")
    the system      from the User-Agent ("Windows")

The account keeps one keyed digest of the account name, the id, the browser family and the system, never the id
itself, with the browser, the system and the time it was last seen, at most SIGN_IN_KNOWN_DEVICES (the oldest go
first). A sign-in whose digest the account has not seen is new: it is recorded at once, so a second sign-in from it
is quiet. The first device an account is seen on is recorded without an alert: there is nothing to compare it with.

Clearing cookies, a private window, another browser or another browser profile count as a new device; so does a
browser whose cookies are refused (every sign-in is then new). A person may forget a device on the account page, and
staff with accounts.manage may forget them for an account; a forgotten device gets the e-mail again at its next
sign-in.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time
from typing import Any

from sudoo.accounts import USERS
from sudoo.config import settings
from sudoo.storage import storage

from .base import RequestInfo

COOKIE = "sudoo_device"
FIELD = "known_devices"  # the account's list: [{"d": digest, "browser": ..., "system": ..., "seen": time}]
VALID = re.compile(r"[A-Za-z0-9_-]{43}")  # 256 bits as unpadded url-safe base64
SHORT = 16  # characters of a digest that name a device on the screen and in the API


def new_id() -> str:
    return secrets.token_urlsafe(32)


def id_of(cookie: str | None) -> str:
    """The device id as the browser sent it, or "" when it is missing or not of the shape this panel makes."""
    value = (cookie or "").strip()
    return value if VALID.fullmatch(value) else ""


def digest(username: str, device_id: str, origin: RequestInfo) -> str:
    from sudoo.core import vault

    key = hmac.new(vault.key(), b"known-devices", hashlib.sha256).digest()
    browser, system = origin.family
    return hmac.new(key, f"{username}|{device_id}|{browser}|{system}".encode(), hashlib.sha256).hexdigest()


def _items(account: dict[str, Any]) -> list[dict[str, Any]]:
    found = account.get(FIELD)
    return [i for i in found if isinstance(i, dict) and isinstance(i.get("d"), str)] if isinstance(found, list) else []


def observe(username: str, device_id: str, origin: RequestInfo) -> bool:
    """Record a finished sign-in from this device. True when the device is new to an account that already had one
    (the case for an e-mail); the first device of an account, or one seen before, is False."""
    mine = digest(username, device_id, origin)
    browser, system = origin.family
    now = time.time()
    outcome = {"new": False}

    def apply(user: dict[str, Any] | None) -> dict[str, Any]:
        if user is None:
            raise ValueError("No such account.")
        items = _items(user)
        known = next((i for i in items if i["d"] == mine), None)
        outcome["new"] = known is None and bool(items)
        if known is not None:
            known["seen"] = now
        else:
            items.append({"d": mine, "browser": browser, "system": system, "seen": now})
        items.sort(key=lambda i: float(i.get("seen") or 0), reverse=True)
        return {**user, FIELD: items[: settings.sign_in_known_devices]}

    storage().change(USERS, username, apply)
    return outcome["new"]


def listing(account: dict[str, Any], current: str | None = None) -> list[dict[str, Any]]:
    """What the account page shows, newest first: the device's name for the API, browser, system, last seen and
    whether it is the browser asking."""
    return [
        {
            "id": i["d"][:SHORT],
            "browser": str(i.get("browser") or ""),
            "system": str(i.get("system") or ""),
            "last_seen": float(i.get("seen") or 0),
            "current": current is not None and i["d"] == current,
        }
        for i in sorted(_items(account), key=lambda i: float(i.get("seen") or 0), reverse=True)
    ]


def forget(username: str, device: str | None) -> int:
    """Forget one device (its id from listing()) or, with None, all of them. Returns how many were forgotten."""
    removed = {"n": 0}

    def apply(user: dict[str, Any] | None) -> dict[str, Any]:
        if user is None:
            raise ValueError("No such account.")
        items = _items(user)
        keep = [] if device is None else [i for i in items if i["d"][:SHORT] != device]
        removed["n"] = len(items) - len(keep)
        return {**user, FIELD: keep}

    storage().change(USERS, username, apply)
    return removed["n"]
