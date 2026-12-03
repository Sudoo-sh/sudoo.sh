"""A person's profile picture: one per account (PNG, JPEG, WebP or SVG), modelled on a project's icon
(projects/images.py). Stored like it: storage "account_pictures", key "<account name>":
{"data" (base64), "media_type", "digest", "width", "height", "changed_by", "changed_at"}.

What arrives is checked by its first bytes, never by its name or the type the browser claims: PNG, JPEG, WebP or an
SVG without a script, an event handler, a foreignObject, an entity or a link outside itself (every SVG is served with
a policy that runs nothing and loads nothing, web/security.py SVG_POLICY). A PNG, JPEG or WebP is square and between
ACCOUNT_PICTURE_MIN_PX and ACCOUNT_PICTURE_MAX_PX on a side, and at most ACCOUNT_PICTURE_MAX_KB. While ACCOUNT_PICTURES
is off nothing is shown, sent or accepted; the pictures stay stored. Without a picture the web app draws the initials.
"""

from __future__ import annotations

import base64
import hashlib
import time
from typing import Any

from sudoo.config import settings
from sudoo.products import manifest_check
from sudoo.storage import storage

COLLECTION = "account_pictures"
MEDIA = {"png": "image/png", "jpeg": "image/jpeg", "webp": "image/webp", "svg": "image/svg+xml"}
ALLOWED = ("png", "jpeg", "webp", "svg")


def enabled() -> bool:
    return settings.account_pictures


def max_bytes() -> int:
    return settings.account_picture_max_kb * 1024


def check(data: bytes) -> tuple[str, int, int]:
    """(format, width, height) of an acceptable picture; ValueError says what is wrong with it."""
    if not data:
        raise ValueError("Choose a picture.")
    if len(data) > max_bytes():
        raise ValueError(f"The picture may be at most {settings.account_picture_max_kb} KB.")
    found = manifest_check.image_size(data)
    if found is None or found[0] not in ALLOWED:
        raise ValueError("The picture must be a PNG, JPEG, WebP or SVG file.")
    kind, width, height = found
    if kind == "svg":
        if manifest_check.SVG_UNSAFE.search(data) or b"<!entity" in data.lower() or b"<!doctype" in data.lower():
            raise ValueError("The SVG has scripts, outside links or entities; they are not allowed.")
        return kind, 0, 0
    low, high = settings.account_picture_min_px, settings.account_picture_max_px
    if abs(width - height) > max(2, width // 50):
        raise ValueError(f"The picture must be square; this one is {width} x {height}.")
    if width < low or height < low:
        raise ValueError(f"The picture must be at least {low} x {low}; this one is {width} x {height}.")
    if width > high or height > high:
        raise ValueError(f"The picture may be at most {high} x {high}; this one is {width} x {height}.")
    return kind, width, height


def save(name: str, data: bytes, by: str) -> dict[str, Any]:
    kind, width, height = check(data)
    stored = {
        "data": base64.b64encode(data).decode(),
        "media_type": MEDIA[kind],
        "digest": hashlib.sha256(data).hexdigest()[:16],
        "width": width,
        "height": height,
        "changed_by": by,
        "changed_at": time.time(),
    }
    storage().put(COLLECTION, name, stored)
    return stored


def remove(name: str) -> bool:
    """Whether there was a picture to remove."""
    had = storage().get(COLLECTION, name) is not None
    storage().delete(COLLECTION, name)
    return had


def forget(name: str) -> None:
    """A deleted account's picture goes with it."""
    storage().delete(COLLECTION, name)


def get(name: str) -> tuple[bytes, str, str] | None:
    """(bytes, media type, digest) of the picture, or None."""
    found = storage().get(COLLECTION, name)
    if not found or not found.get("data"):
        return None
    return base64.b64decode(found["data"]), str(found["media_type"]), str(found["digest"])


def address(name: str) -> str | None:
    """Where the picture is served (with its digest, so a new one is fetched), or None: no picture, or the feature is
    off. Every answer that lists people carries it as `picture_url`."""
    if not settings.account_pictures:
        return None
    found = storage().get(COLLECTION, name)
    digest = (found or {}).get("digest")
    return f"/api/v1/accounts/{name}/picture?v={digest}" if digest else None


def details(name: str) -> dict[str, Any] | None:
    """The stored picture's size in pixels (0 for an SVG), its bytes and type, or None: the picture window shows
    them next to the limits."""
    found = storage().get(COLLECTION, name)
    data = str((found or {}).get("data") or "")
    if not found or not data:
        return None
    size = len(data) * 3 // 4 - data[-2:].count("=")
    return {
        "width": int(found.get("width") or 0),
        "height": int(found.get("height") or 0),
        "bytes": size,
        "media_type": found.get("media_type"),
    }


def limits() -> dict[str, Any]:
    """What the picture window shows: the limits of this panel."""
    return {
        "enabled": settings.account_pictures,
        "max_kb": settings.account_picture_max_kb,
        "min_px": settings.account_picture_min_px,
        "max_px": settings.account_picture_max_px,
    }
