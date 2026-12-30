"""Colour plugins (colour_plugins/, docs/PLUGINS.md section 11): which there are, and how strong one is.

    GET    /api/v1/colours         the installed ones and those the marketplace offers
    PATCH  /api/v1/colours/<id>    {"dark": 0-150, "light": 0-150}, either or both -> the colour plugin

The one that shows comes with GET /session ("colours"). Installing, turning on or off and uninstalling are the plugins'
own requests (plugins.py). The list needs "plugins.view" and a change needs "settings.manage", as for every plugin.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, Response, abort, g

from sudoo import colour_plugins, plugin_manager
from sudoo.colour_plugins.format import ColoursRefused, check
from sudoo.config import settings
from sudoo.hub import HubRefused, HubUnavailable, marketplace

from .. import validation
from ..security import require
from .responses import ok

blueprint = Blueprint("colours", __name__)


def installed_resource(rec: dict[str, Any], shown: dict[str, Any] | None) -> dict[str, Any]:
    found = colour_plugins.load(rec)
    return {
        "id": rec["id"],
        "name": found["name"] if found else dict.fromkeys(("en", "ar"), rec.get("name", rec["id"])),
        "version": rec["version"],
        "publisher": plugin_manager.store_facts(rec)["publisher"],
        "tier": rec.get("tier", "free"),
        "installed": True,
        "on": bool(rec.get("enabled")),
        "status": colour_plugins.status(rec, shown),
        **colour_plugins.choices(rec),
        "colours": found,
    }


def _offered(item: dict[str, Any]) -> dict[str, Any] | None:
    """One of the marketplace's catalogue. The catalogue may carry its description ("colours") for the preview; it is
    checked as strictly as an installed one."""
    plugin_id, name = item.get("id"), item.get("name")
    if not isinstance(plugin_id, str) or not validation.PLUGIN_ID_RE.match(plugin_id) or not isinstance(name, str):
        return None
    try:
        found = check(item["colours"]) if item.get("colours") else None
    except ColoursRefused:
        found = None
    latest = item.get("compatible_version") or item.get("latest_version")
    return {
        "id": plugin_id,
        "name": found["name"] if found else {"en": name, "ar": name},
        "version": latest.get("version") if isinstance(latest, dict) else None,
        "publisher": item.get("publisher"),
        "tier": item.get("tier", "free"),
        "installed": False,
        "on": False,
        "status": "available" if item.get("action") == "install" else "marketplace",
        **colour_plugins.choices({}),
        "colours": found,
    }


@blueprint.get("/colours")
@require("plugins.view")
def list_colours() -> Response:
    records = [rec for rec in plugin_manager.records().values() if colour_plugins.is_colours(rec)]
    shown = colour_plugins.showing()
    found = [installed_resource(rec, shown) for rec in records]
    have = {rec["id"] for rec in records}
    reached = marketplace.enabled()
    if reached:
        try:
            items, _meta = marketplace.catalog({"type": colour_plugins.TYPE, "limit": "60"})
            offered = [_offered(item) for item in items if isinstance(item, dict) and item.get("id") not in have]
            found += [item for item in offered if item is not None]
        except (HubUnavailable, HubRefused):
            reached = False
    found.sort(key=lambda item: (not item["installed"], str(item["name"]["en"]).lower()))
    return ok(found, meta={"allowed": bool(settings.colour_plugins), "marketplace": reached})


@blueprint.patch("/colours/<plugin_id>")
@require("settings.manage")
def configure(plugin_id: str) -> Response:
    rec = plugin_manager.record(validation.plugin_id(plugin_id))
    if rec is None or not colour_plugins.is_colours(rec):
        abort(404, "This colour plugin is not installed.")
    data = validation.body()
    if set(data) - {"dark", "light"} or not data:
        abort(400, "Send dark or light, and nothing else.")
    low, high = colour_plugins.STRENGTH
    for name, value in data.items():
        if type(value) is not int or not low <= value <= high:
            abort(400, f"{name} must be a whole number from {low} to {high}.")
    updated = colour_plugins.configure(rec["id"], data, g.user["name"])
    if updated is None:
        abort(404, "This colour plugin is not installed.")
    return ok(installed_resource(updated, colour_plugins.showing()))
