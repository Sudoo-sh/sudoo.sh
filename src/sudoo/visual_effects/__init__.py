"""Visual effects for the web app (falling snow, frost, leaves), installed as data-only plugins.

An effect is a marketplace package of type "effect" (plugin_manager.py installs it like any other: signed, hashed,
checked) that holds a description, `assets/effect.json` (format.py), and perhaps a few small PNG pictures, and no
code at all: nothing of it goes on Python's path, so installing one or turning it on needs no restart. The web app has
the drawing engine.

Who decides: VISUAL_EFFECTS allows effects on this panel at all; a super admin installs one and turns it on, chooses
whether it shows in its own dates or always, and how strong it is; each person can turn effects off for themselves
(the preference "visual_effects") or only the playing with its snow ("visual_effects_play"). One effect shows at a time: of those that are on and in season, the one turned on
last. What an administrator chose is kept in the plugin's record under "effect".
"""

from __future__ import annotations

import threading
import time
from datetime import datetime
from typing import Any

from sudoo import plugin_manager
from sudoo.config import settings
from sudoo.core import audit, events

from . import format as effect_format
from .format import EffectRefused, Limits

TYPE = "effect"  # the manifest's type
DESCRIPTION = "assets/effect.json"
SHOW = ("dates", "always")
STRENGTH = (10, 150)  # percent of what the effect's author chose

_LOCK = threading.Lock()
_READ: dict[tuple[str, str], tuple[dict[str, Any], dict[str, bytes]]] = {}  # (id, files' hash) -> what was read


def limits() -> Limits:
    return Limits(
        density=settings.visual_effects_max_density,
        images=settings.visual_effects_max_images,
        image_kb=settings.visual_effects_max_image_kb,
        image_px=settings.visual_effects_max_image_px,
    )


def is_effect(rec: dict[str, Any]) -> bool:
    return rec.get("type") == TYPE


def choices(rec: dict[str, Any]) -> dict[str, Any]:
    """What the administrator chose for an installed effect, with the defaults."""
    kept = rec.get("effect") or {}
    return {
        "show": kept.get("show", "dates"),
        "strength": int(kept.get("strength", settings.visual_effects_strength)),
        "turned_on_at": float(kept.get("turned_on_at") or 0),
    }


def load(rec: dict[str, Any]) -> tuple[dict[str, Any], dict[str, bytes]] | None:
    """The description and pictures of an installed effect, checked again as they are read (the panel's limits may be
    lower than when it was installed); None when its files changed or are no longer accepted."""
    if rec.get("tampered"):
        return None
    key = (str(rec["id"]), str(rec.get("tree_hash")))
    with _LOCK:
        found = _READ.get(key)
    if found is None:
        if not plugin_manager.verify_files(rec):
            return None
        assets = plugin_manager.folder(rec) / "package" / "assets"
        try:
            raw = effect_format.parse((assets / "effect.json").read_bytes(), limits())
            found = raw, {name: (assets / name).read_bytes() for name in effect_format.image_names(raw)}
        except (OSError, EffectRefused):
            return None
        with _LOCK:
            for old in [k for k in _READ if k[0] == key[0]]:
                del _READ[old]
            _READ[key] = found
    try:
        effect_format.check(found[0], limits())
        for name, data in found[1].items():
            effect_format.check_png(name, data, limits())
    except EffectRefused:
        return None
    return found


def today() -> str:
    """The day of the year in the panel's time zone, as MM-DD."""
    return datetime.now(settings.zone).strftime("%m-%d")


def _in_turn(rec: dict[str, Any], day: str) -> bool:
    found = load(rec)
    return found is not None and (
        choices(rec)["show"] == "always" or effect_format.in_season(found[0].get("dates"), day)
    )


def showing() -> dict[str, Any] | None:
    """The record of the effect everyone sees now, or None."""
    if not settings.visual_effects:
        return None
    day = today()
    on = [
        rec
        for rec in plugin_manager.records().values()
        if is_effect(rec) and plugin_manager.allowed(rec)[0] and _in_turn(rec, day)
    ]
    return max(on, key=lambda rec: (choices(rec)["turned_on_at"], rec["id"]), default=None)


def summary() -> dict[str, Any]:
    """What the web app needs to know of effects when someone signs in (GET /session): nothing but nulls while no
    effect shows, so nothing is loaded."""
    rec = showing()
    return {
        "showing": None if rec is None else {"id": rec["id"], "revision": revision(rec), "play": playable(rec)},
        "default": bool(settings.visual_effects_default),
    }


_LAST: list[str | None] = []  # what showed at the watchdog's last pass, in this process


def follow_the_day() -> None:
    """Called by the plugins' watchdog: when another effect shows than at its last pass (a season began or ended, a
    licence ended), tell the open web apps."""
    rec = showing()
    now = rec["id"] if rec else None
    if _LAST and _LAST[0] != now:
        events.publish("plugins", now or "", {"changed": True})
    _LAST[:] = [now]


def playable(rec: dict[str, Any]) -> bool:
    """Whether people may play with this effect's snow: the panel allows it, and the effect has something to play."""
    found = load(rec)
    return bool(settings.visual_effects_play and found and any(found[0].get("play", {}).values()))


def revision(rec: dict[str, Any]) -> str:
    """Changes when the effect looks different: another version, or another strength."""
    return f"{rec['version']}-{choices(rec)['strength']}"


def status(rec: dict[str, Any], shown: dict[str, Any] | None) -> str:
    """showing, off, not_allowed (VISUAL_EFFECTS is off), refused (its files or its licence), out_of_season, or
    behind (another effect shows)."""
    if not rec.get("enabled"):
        return "refused" if rec.get("tampered") else "off"
    if not plugin_manager.allowed(rec)[0] or load(rec) is None:
        return "refused"
    if not settings.visual_effects:
        return "not_allowed"
    if shown is not None and shown["id"] == rec["id"]:
        return "showing"
    return "behind" if _in_turn(rec, today()) else "out_of_season"


def configure(plugin_id: str, changes: dict[str, Any], user: str) -> dict[str, Any] | None:
    """Keep the administrator's choices (`show`, `strength`) for an installed effect; returns its record."""

    def change(rec: dict[str, Any] | None) -> dict[str, Any] | None:
        return None if rec is None else {**rec, "effect": {**(rec.get("effect") or {}), **changes}}

    updated = plugin_manager.change_record(plugin_id, change)
    if updated is not None:
        chosen = ", ".join(f"{key} {value}" for key, value in sorted(changes.items()))
        audit.record(user, None, "visual effect changed", detail=f"{plugin_id}: {chosen}")
        events.publish("plugins", plugin_id, {"changed": True})
    return updated


def turned_on(rec: dict[str, Any], value: bool) -> dict[str, Any]:
    """The part of the record that goes with switching an effect on: when, so the last one turned on shows."""
    kept = dict(rec.get("effect") or {})
    if value:
        kept["turned_on_at"] = time.time()
    return kept
