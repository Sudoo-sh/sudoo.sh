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

from flask import Blueprint, Response, abort, g, request, session

from sudoo import preferences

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


@blueprint.get("/account/preferences")
def read_preferences() -> Response:
    return ok(preferences.get(own_account()), meta=_meta())


@blueprint.put("/account/preferences")
def change_preferences() -> Response:
    name = own_account()
    if (request.content_length or 0) > preferences.max_bytes() * 2 + 1024:
        abort(413, f"Preferences may take at most {preferences.max_bytes() // 1024} KB.")
    try:
        saved = preferences.change(name, check.body())
    except preferences.PreferenceError as error:
        abort(413 if isinstance(error, preferences.TooLarge) else 400, str(error))
    return ok(saved, meta=_meta())


@blueprint.delete("/account/preferences")
def reset_preferences() -> Response:
    preferences.reset(own_account())
    log("preferences reset")
    return no_content()
