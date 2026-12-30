"""Colour plugins: another colouring of the panel, installed as a data-only plugin (docs/PLUGINS.md section 11).

The sibling of visual_effects/: a marketplace package of type "colours" holds one small description,
`assets/colours.json` (format.py), and no code or styles. Installing one or turning it on needs no restart. It is not
the plugin type "theme", which brings style files of its own.

Who decides: COLOUR_PLUGINS allows them on this panel; a super admin installs one, turns it on and sets how strong it
is in dark and in light mode; each person can turn it off for themselves (the preference "colours"). One shows at a
time, the one turned on last, next to whatever visual effect shows. What an administrator chose is kept in the
plugin's record under "colours".
"""

from __future__ import annotations

import threading
import time
from typing import Any

from sudoo import plugin_manager
from sudoo.config import settings
from sudoo.core import audit, events

from .format import ColoursRefused, parse

TYPE = "colours"  # the manifest's type
DESCRIPTION = "assets/colours.json"
STRENGTH = (0, 150)  # percent of what the author chose; 0 leaves the panel's own colours in that theme

_LOCK = threading.Lock()
_READ: dict[str, tuple[str, dict[str, Any]]] = {}  # id -> (its files' hash, the description)
_LAST: list[str | None] = []  # what showed at the watchdog's last pass, in this process


def is_colours(rec: dict[str, Any]) -> bool:
    return rec.get("type") == TYPE


def choices(rec: dict[str, Any]) -> dict[str, int]:
    """How strong an installed one is in each theme, with the defaults."""
    kept = rec.get("colours") or {}
    return {
        "dark": int(kept.get("dark", settings.colour_plugins_dark)),
        "light": int(kept.get("light", settings.colour_plugins_light)),
    }


def load(rec: dict[str, Any]) -> dict[str, Any] | None:
    """The description of an installed one; None when its files changed or are not accepted."""
    if rec.get("tampered"):
        return None
    plugin_id, files = str(rec["id"]), str(rec.get("tree_hash"))
    with _LOCK:
        kept = _READ.get(plugin_id)
    if kept is not None and kept[0] == files:
        return kept[1]
    if not plugin_manager.verify_files(rec):
        return None
    try:
        found = parse((plugin_manager.folder(rec) / "package" / DESCRIPTION).read_bytes())
    except (OSError, ColoursRefused):
        return None
    with _LOCK:
        _READ[plugin_id] = files, found
    return found


def showing() -> dict[str, Any] | None:
    """The record of the one that colours the panel now, or None."""
    if not settings.colour_plugins:
        return None
    on = [
        rec
        for rec in plugin_manager.records().values()
        if is_colours(rec) and plugin_manager.allowed(rec)[0] and load(rec) is not None
    ]
    return max(on, key=lambda rec: (_since(rec), rec["id"]), default=None)


def _since(rec: dict[str, Any]) -> float:
    return float((rec.get("colours") or {}).get("turned_on_at") or 0)


def summary() -> dict[str, Any]:
    """What the web app needs when someone signs in (GET /session). The description is small, so it comes along and
    the first page is painted in its colours."""
    rec = showing()
    return {
        "showing": None if rec is None else {"id": rec["id"], "colours": load(rec), **choices(rec)},
        "default": bool(settings.colour_plugins_default),
    }


def follow() -> None:
    """Called by the plugins' watchdog: tell the open web apps when another one shows than at its last pass (a licence
    ended, files changed)."""
    rec = showing()
    now = rec["id"] if rec else None
    if _LAST and _LAST[0] != now:
        events.publish("plugins", now or "", {"changed": True})
    _LAST[:] = [now]


def status(rec: dict[str, Any], shown: dict[str, Any] | None) -> str:
    """showing, off, not_allowed (COLOUR_PLUGINS is off), refused (its files or its licence), or behind (another one
    shows)."""
    if not rec.get("enabled"):
        return "refused" if rec.get("tampered") else "off"
    if not plugin_manager.allowed(rec)[0] or load(rec) is None:
        return "refused"
    if not settings.colour_plugins:
        return "not_allowed"
    return "showing" if shown is not None and shown["id"] == rec["id"] else "behind"


def configure(plugin_id: str, changes: dict[str, int], user: str) -> dict[str, Any] | None:
    """Keep the administrator's strengths (`dark`, `light`) for an installed one; returns its record."""

    def change(rec: dict[str, Any] | None) -> dict[str, Any] | None:
        return None if rec is None else {**rec, "colours": {**(rec.get("colours") or {}), **changes}}

    updated = plugin_manager.change_record(plugin_id, change)
    if updated is not None:
        chosen = ", ".join(f"{key} {value}" for key, value in sorted(changes.items()))
        audit.record(user, None, "colour plugin changed", detail=f"{plugin_id}: {chosen}")
        events.publish("plugins", plugin_id, {"changed": True})
    return updated


def turned_on(rec: dict[str, Any], value: bool) -> dict[str, Any]:
    """The part of the record that goes with switching one on: when, so the last one turned on shows."""
    kept = dict(rec.get("colours") or {})
    if value:
        kept["turned_on_at"] = time.time()
    return kept
