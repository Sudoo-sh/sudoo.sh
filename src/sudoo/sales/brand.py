"""The company's own name and logo, shown on the e-mails customers get (demo bookings, subscription reminders):
storage "sales_brand", key "brand": {"name", "logo" (base64), "media_type", "digest", "changed_by", "changed_at"}.

The logo is a PNG or JPEG of at most LOGO_MAX_BYTES, checked by its first bytes (never SVG: it can carry scripts, and
most mail programs do not show it). It is served without signing in at /api/v1/company/logo, because mail programs
fetch it; it is the same picture the company shows its customers anyway.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import time
from typing import Any

from sudoo.storage import storage

COLLECTION = "sales_brand"
KEY = "brand"
LOGO_MAX_BYTES = 40 * 1024  # base64 in a JSON request, within its 64 KB limit
LOGO_PATH = "/api/v1/company/logo"
_SIGNATURES = {b"\x89PNG\r\n\x1a\n": "image/png", b"\xff\xd8\xff": "image/jpeg"}


def get() -> dict[str, Any]:
    return dict(storage().get(COLLECTION, KEY) or {})


def name() -> str:
    return str(get().get("name") or "")


def logo() -> tuple[bytes, str, str] | None:
    """(bytes, media type, digest) of the logo, or None."""
    found = get()
    if not found.get("logo"):
        return None
    return base64.b64decode(found["logo"]), str(found["media_type"]), str(found["digest"])


def media_type_of(data: bytes) -> str | None:
    for signature, media_type in _SIGNATURES.items():
        if data.startswith(signature):
            return media_type
    return None


LOGO_MAIL_HEIGHT, LOGO_MAIL_MAX_WIDTH = 28, 140  # pixels of the logo in an e-mail's header


def size_of(data: bytes) -> tuple[int, int] | None:
    """(width, height) of a PNG or JPEG from its header, or None when it cannot be read."""
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24 and data[12:16] == b"IHDR":
        width, height = int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
        return (width, height) if width and height else None
    if data.startswith(b"\xff\xd8"):
        at = 2
        while at + 4 <= len(data) and data[at] == 0xFF:
            marker, length = data[at + 1], int.from_bytes(data[at + 2 : at + 4], "big")
            # a start of frame (SOF0-SOF15 but DHT, JPG and DAC) holds the height then the width
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC) and at + 9 <= len(data):
                height, width = int.from_bytes(data[at + 5 : at + 7], "big"), int.from_bytes(
                    data[at + 7 : at + 9], "big"
                )
                return (width, height) if width and height else None
            at += 2 + length
    return None


def save(
    by: str, company: str | None = None, logo_base64: str | None = None, remove_logo: bool = False
) -> dict[str, Any]:
    """Change the name and/or the logo; ValueError says what is wrong with the picture."""
    picture: bytes | None = None
    if logo_base64:
        try:
            picture = base64.b64decode(logo_base64, validate=True)
        except (binascii.Error, ValueError):
            raise ValueError("The logo must be a PNG or JPEG file.") from None
        if len(picture) > LOGO_MAX_BYTES:
            raise ValueError(f"The logo may be at most {LOGO_MAX_BYTES // 1024} KB.")
        if media_type_of(picture) is None:
            raise ValueError("The logo must be a PNG or JPEG file.")

    def apply(current: dict[str, Any] | None) -> dict[str, Any]:
        found = dict(current or {})
        if company is not None:
            found["name"] = company.strip()[:120]
        if picture is not None:
            found.update(logo=base64.b64encode(picture).decode(), media_type=media_type_of(picture),
                         digest=hashlib.sha256(picture).hexdigest()[:16])  # fmt: skip
        elif remove_logo:
            for key in ("logo", "media_type", "digest"):
                found.pop(key, None)
        found["changed_by"], found["changed_at"] = by, time.time()
        return found

    stored = storage().change(COLLECTION, KEY, apply)
    return dict(stored or {})


def for_mail(panel_link: str | None) -> dict[str, str]:
    """{"name", "logo_url"} for an e-mail's header ({} without either)."""
    found = get()
    shown: dict[str, str] = {}
    if found.get("name"):
        shown["name"] = str(found["name"])
    if found.get("logo") and panel_link:
        shown["logo_url"] = f"{panel_link.rstrip('/')}{LOGO_PATH}?v={found.get('digest', '')}"
        # Outlook ignores a CSS height: a width keeps the logo's shape at the header's height
        size = size_of(base64.b64decode(found["logo"]))
        if size:
            width = round(LOGO_MAIL_HEIGHT * size[0] / size[1])
            shown["logo_width"] = str(max(1, min(LOGO_MAIL_MAX_WIDTH, width)))
    return shown
