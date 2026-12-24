"""Visual effects (visual_effects/, docs/PLUGINS.md section 10): what shows now, and what an administrator chooses.

    GET    /api/v1/visual-effects/current              the effect everyone sees now: its description, pictures,
                                                       strength and the drawing limits; 404 when none shows
    GET    /api/v1/visual-effects                      the installed effects and those the marketplace offers
    PATCH  /api/v1/visual-effects/<id>                 {"show": "dates"|"always", "strength": 10-150} -> the effect
    GET    /api/v1/visual-effects/<id>/images/<name>   a picture of an installed effect

Installing, turning on or off and uninstalling are the plugins' own requests (plugins.py): POST /plugins with
{"id", "turn_on": true}, POST /plugins/<id>/enable or disable, DELETE /plugins/<id>.

The list needs "plugins.view" and a change needs "settings.manage", as for every plugin. The effect that shows and its
pictures are for everyone signed in to the panel; the pictures of an effect that does not show need "plugins.view".
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, Response, abort, g, request

from sudoo import plugin_manager, roles, visual_effects
from sudoo.config import settings
from sudoo.hub import HubRefused, HubUnavailable, marketplace
from sudoo.projects import access
from sudoo.visual_effects.format import EffectRefused, check, image_names

from .. import validation
from ..security import require
from .responses import PREFIX, ok

blueprint = Blueprint("visual_effects", __name__)


def _pictures(rec: dict[str, Any], effect: dict[str, Any]) -> dict[str, str]:
    """Each picture's address on the panel; the version is in it, so browsers may keep the picture."""
    return {
        name: f"{PREFIX}/visual-effects/{rec['id']}/images/{name}?v={rec['version']}" for name in image_names(effect)
    }


def installed_resource(rec: dict[str, Any], shown: dict[str, Any] | None) -> dict[str, Any]:
    found = visual_effects.load(rec)
    chosen = visual_effects.choices(rec)
    return {
        "id": rec["id"],
        "name": found[0]["name"] if found else dict.fromkeys(("en", "ar"), rec.get("name", rec["id"])),
        "version": rec["version"],
        "publisher": plugin_manager.store_facts(rec)["publisher"],
        "tier": rec.get("tier", "free"),
        "installed": True,
        "on": bool(rec.get("enabled")),
        "status": visual_effects.status(rec, shown),
        "show": chosen["show"],
        "strength": chosen["strength"],
        "effect": found[0] if found else None,
        "images": _pictures(rec, found[0]) if found else {},
    }


def _offered(item: dict[str, Any]) -> dict[str, Any] | None:
    """An effect of the marketplace's catalogue. The catalogue may carry its description ("effect") for the preview;
    it is checked as strictly as an installed one, and left out when it uses pictures (they come with the package)."""
    plugin_id, name = item.get("id"), item.get("name")
    if not isinstance(plugin_id, str) or not validation.PLUGIN_ID_RE.match(plugin_id) or not isinstance(name, str):
        return None
    try:
        effect = check(item["effect"], visual_effects.limits()) if item.get("effect") else None
    except EffectRefused:
        effect = None
    if effect and image_names(effect):
        effect = {**effect, "particles": []}
    latest = item.get("compatible_version") or item.get("latest_version")
    return {
        "id": plugin_id,
        "name": effect["name"] if effect else {"en": name, "ar": name},
        "version": latest.get("version") if isinstance(latest, dict) else None,
        "publisher": item.get("publisher"),
        "tier": item.get("tier", "free"),
        "installed": False,
        "on": False,
        "status": "available" if item.get("action") == "install" else "marketplace",
        "show": "dates",
        "strength": settings.visual_effects_strength,
        "effect": effect,
        "images": {},
    }


@blueprint.get("/visual-effects")
@require("plugins.view")
def list_effects() -> Response:
    records = [rec for rec in plugin_manager.records().values() if visual_effects.is_effect(rec)]
    shown = visual_effects.showing()
    found = [installed_resource(rec, shown) for rec in records]
    have = {rec["id"] for rec in records}
    reached = marketplace.enabled()
    if reached:
        try:
            items, _meta = marketplace.catalog({"type": visual_effects.TYPE, "limit": "60"})
            offered = [_offered(item) for item in items if isinstance(item, dict) and item.get("id") not in have]
            found += [item for item in offered if item is not None]
        except (HubUnavailable, HubRefused):
            reached = False
    found.sort(key=lambda item: (not item["installed"], str(item["name"]["en"]).lower()))
    return ok(found, meta={"allowed": bool(settings.visual_effects), "marketplace": reached})


@blueprint.get("/visual-effects/current")
def current() -> Response:
    _panel_person()
    rec = visual_effects.showing()
    found = visual_effects.load(rec) if rec else None
    if rec is None or found is None:
        abort(404, "No visual effect shows now.")
    return ok(
        {
            "id": rec["id"],
            "revision": visual_effects.revision(rec),
            "effect": found[0],
            "images": _pictures(rec, found[0]),
            "strength": visual_effects.choices(rec)["strength"],
            "limits": {
                "particles": settings.visual_effects_max_particles,
                "frame_ms": settings.visual_effects_frame_ms,
                "min_fps": settings.visual_effects_min_fps,
                "snow": settings.visual_effects_max_snow,
                "balls": settings.visual_effects_max_balls,
                "grains": settings.visual_effects_max_grains,
            },
        }
    )


def _panel_person() -> None:
    if g.user["role"] == roles.CLIENT:
        abort(403, "Visual effects are part of the panel only.")


@blueprint.patch("/visual-effects/<plugin_id>")
@require("settings.manage")
def configure(plugin_id: str) -> Response:
    rec = plugin_manager.record(validation.plugin_id(plugin_id))
    if rec is None or not visual_effects.is_effect(rec):
        abort(404, "This effect is not installed.")
    data = validation.body()
    unknown = sorted(set(data) - {"show", "strength"})
    if unknown or not data:
        abort(400, "Send show or strength, and nothing else.")
    if "show" in data and data["show"] not in visual_effects.SHOW:
        abort(400, "show must be dates or always.")
    low, high = visual_effects.STRENGTH
    if "strength" in data and (type(data["strength"]) is not int or not low <= data["strength"] <= high):
        abort(400, f"strength must be a whole number from {low} to {high}.")
    updated = visual_effects.configure(rec["id"], data, g.user["name"])
    if updated is None:
        abort(404, "This effect is not installed.")
    return ok(installed_resource(updated, visual_effects.showing()))


@blueprint.get("/visual-effects/<plugin_id>/images/<name>")
def image(plugin_id: str, name: str) -> Response:
    _panel_person()
    rec = plugin_manager.record(validation.plugin_id(plugin_id))
    if rec is None or not visual_effects.is_effect(rec):
        abort(404)
    shown = visual_effects.showing()
    if (shown is None or shown["id"] != rec["id"]) and "plugins.view" not in access.role_permissions(g.user):
        abort(404)
    found = visual_effects.load(rec)
    if found is None or name not in found[1]:
        abort(404)
    response = Response(found[1][name], mimetype="image/png")
    response.headers["X-Content-Type-Options"] = "nosniff"
    if request.args.get("v") == rec["version"]:
        response.headers["Cache-Control"] = "private, max-age=604800"
    return response
