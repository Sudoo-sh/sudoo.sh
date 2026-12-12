"""The signed-in person's own preferences (preferences.py): views, filters, favourites, notification choices.

GET    /api/v1/account/preferences    the saved preferences, {key: value} (only those changed from the default);
                                      meta: "keys" (every key that can be saved), "max_bytes"
PUT    /api/v1/account/preferences    {key: value, ...}: sets the keys given and keeps the others; null puts a key
                                      back to its default -> the saved preferences. 400 for an unknown key or a
                                      value of the wrong kind, 413 beyond PREFERENCES_MAX_KB
DELETE /api/v1/account/preferences    every preference back to its default -> 204 (audit-logged)

For people signed in to the web app only: an API token has no preferences (403), and neither has a session that must
first change its password or set up a second factor (403).
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, Response, abort, g, request, session

from sudoo import preferences, projects
from sudoo.projects import access

from .. import validation as check
from ..security import log
from .responses import no_content, ok

blueprint = Blueprint("preferences", __name__)


def own_account() -> str:
    """The account of a person signed in to the web app (refused for API tokens and restricted sessions)."""
    if g.user.get("token_id") or str(g.user.get("name", "")).startswith("api:"):
        abort(403, "Preferences and notifications belong to a person signed in to the panel, not to an API token.")
    if session.get("restricted"):
        abort(403, "Finish signing in first.")
    return str(g.user["name"])


def _meta() -> dict[str, object]:
    return {"keys": sorted(preferences.KEYS), "max_bytes": preferences.max_bytes()}


_HISTORY_PAGE_PERMISSIONS = {
    "page:/new": "instances.create",
    "page:/backups": "backups.manage",
    "page:/activity": "audit.view",
    "page:/settings": "settings.manage",
    "page:/github": "github.manage",
    "page:/accounts": "accounts.manage",
    "page:/tokens": "tokens.manage",
    "page:/plugins": "plugins.view",
}


def visible_history(values: dict[str, Any]) -> dict[str, Any]:
    """Drop saved destinations that the current account can no longer see, including from API responses."""
    history = values.get("search_history")
    if not isinstance(history, dict) or not history["entries"]:
        return values
    perms = access.role_permissions(g.user)
    entries = history["entries"]
    allowed_projects = (
        {str(project["id"]) for project in access.visible(g.user, projects.all_projects())}
        if any(entry["id"].startswith("project:") for entry in entries)
        else set()
    )
    return {
        **values,
        "search_history": {
            **history,
            "entries": [
                entry
                for entry in entries
                if (
                    entry["id"][8:] in allowed_projects
                    if entry["id"].startswith("project:")
                    else _HISTORY_PAGE_PERMISSIONS.get(entry["id"]) in perms
                    or entry["id"] not in _HISTORY_PAGE_PERMISSIONS
                )
            ],
        },
    }


@blueprint.get("/account/preferences")
def read_preferences() -> Response:
    return ok(visible_history(preferences.get(own_account())), meta=_meta())


@blueprint.put("/account/preferences")
def change_preferences() -> Response:
    name = own_account()
    if (request.content_length or 0) > preferences.max_bytes() * 2 + 1024:
        abort(413, f"Preferences may take at most {preferences.max_bytes() // 1024} KB.")
    try:
        saved = preferences.change(name, check.body(), filter_values=visible_history)
    except preferences.PreferenceError as error:
        abort(413 if isinstance(error, preferences.TooLarge) else 400, str(error))
    return ok(saved, meta=_meta())


@blueprint.delete("/account/preferences")
def reset_preferences() -> Response:
    preferences.reset(own_account())
    log("preferences reset")
    return no_content()
