"""A project's own pictures: its icon (square, PNG, JPEG, WebP or SVG, at most 256 KB) and its banner (wide, PNG, JPEG
or WebP, at least 1200 x 300, at most 1 MB). Stored like the company's logo (sales/brand.py): storage "project_images",
key "<project id>:<kind>": {"data" (base64), "media_type", "digest", "width", "height", "changed_by", "changed_at"}.

What arrives is checked by its first bytes, never by its name or the type the browser claims (the products' checks,
products/manifest_check.py). An SVG with a script, an event handler, a foreignObject or a link outside itself is
refused, and every SVG is served with a policy that runs nothing and loads nothing (web/security.py SVG_POLICY).
Without an upload the web app draws one: the initials on a colour chosen from the name, and a gradient banner.
"""

from __future__ import annotations

import base64
import hashlib
import time
from typing import Any

from sudoo.products import manifest_check
from sudoo.storage import storage

COLLECTION = "project_images"
KINDS = ("icon", "banner")
LIMITS = {"icon": 256 * 1024, "banner": 1024 * 1024}
ALLOWED = {"icon": ("png", "jpeg", "webp", "svg"), "banner": ("png", "jpeg", "webp")}
BANNER_MIN = (1200, 300)
MEDIA = {"png": "image/png", "jpeg": "image/jpeg", "webp": "image/webp", "svg": "image/svg+xml"}


def _key(project_id: str, kind: str) -> str:
    return f"{project_id}:{kind}"


def check(kind: str, data: bytes) -> tuple[str, int, int]:
    """(format, width, height) of an acceptable picture for `kind`; ValueError says what is wrong with it."""
    if kind not in KINDS:
        raise ValueError("Choose the icon or the banner.")
    if not data:
        raise ValueError("Choose a picture.")
    if len(data) > LIMITS[kind]:
        raise ValueError(f"The {kind} may be at most {LIMITS[kind] // 1024} KB.")
    found = manifest_check.image_size(data)
    allowed = ALLOWED[kind]
    if found is None or found[0] not in allowed:
        raise ValueError(
            f"The {kind} must be a {', '.join(k.upper() for k in allowed[:-1])} or {allowed[-1].upper()} file."
        )
    kind_of, width, height = found
    if kind_of == "svg":
        if manifest_check.SVG_UNSAFE.search(data) or b"<!entity" in data.lower() or b"<!doctype" in data.lower():
            raise ValueError("The SVG has scripts, outside links or entities; they are not allowed.")
        return kind_of, 0, 0
    if kind == "icon" and (width < 64 or abs(width - height) > max(2, width // 50)):
        raise ValueError(f"The icon must be square, at least 64 x 64; this one is {width} x {height}.")
    if kind == "banner" and (width < BANNER_MIN[0] or height < BANNER_MIN[1] or width < 2 * height):
        raise ValueError(
            f"The banner must be wide, at least {BANNER_MIN[0]} x {BANNER_MIN[1]}; this one is {width} x {height}."
        )
    return kind_of, width, height


def save(project_id: str, kind: str, data: bytes, by: str) -> dict[str, Any]:
    kind_of, width, height = check(kind, data)
    stored = {
        "data": base64.b64encode(data).decode(),
        "media_type": MEDIA[kind_of],
        "digest": hashlib.sha256(data).hexdigest()[:16],
        "width": width,
        "height": height,
        "changed_by": by,
        "changed_at": time.time(),
    }
    storage().put(COLLECTION, _key(project_id, kind), stored)
    return stored


def remove(project_id: str, kind: str) -> None:
    storage().delete(COLLECTION, _key(project_id, kind))


def forget(project_id: str) -> None:
    """A deleted project's pictures go with it."""
    for kind in KINDS:
        remove(project_id, kind)


def get(project_id: str, kind: str) -> tuple[bytes, str, str] | None:
    """(bytes, media type, digest) of the picture, or None."""
    found = storage().get(COLLECTION, _key(project_id, kind)) if kind in KINDS else None
    if not found or not found.get("data"):
        return None
    return base64.b64decode(found["data"]), str(found["media_type"]), str(found["digest"])


def addresses(project_id: str, portal: bool = False) -> dict[str, str | None]:
    """{"icon", "banner"}: where each picture is served (with its digest, so a new one is fetched), or None; for a
    client account (`portal`) the client portal's route."""
    base = "/api/v1/client/projects" if portal else "/api/v1/projects"
    shown: dict[str, str | None] = {}
    for kind in KINDS:
        found = storage().get(COLLECTION, _key(project_id, kind))
        digest = (found or {}).get("digest")
        shown[kind] = f"{base}/{project_id}/images/{kind}?v={digest}" if digest else None
    return shown


def details(project_id: str) -> dict[str, dict[str, Any] | None]:
    """{"icon", "banner"}: the stored picture's size in pixels (0 for an SVG, which has none of its own), its bytes and
    its type, or None without one: the picture window shows them next to the limits."""
    shown: dict[str, dict[str, Any] | None] = {}
    for kind in KINDS:
        found = storage().get(COLLECTION, _key(project_id, kind))
        data = str((found or {}).get("data") or "")
        if not found or not data:
            shown[kind] = None
            continue
        size = len(data) * 3 // 4 - data[-2:].count("=")
        shown[kind] = {
            "width": int(found.get("width") or 0),
            "height": int(found.get("height") or 0),
            "bytes": size,
            "media_type": found.get("media_type"),
        }
    return shown
