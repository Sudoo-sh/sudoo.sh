"""Personal preferences: how one person likes the panel, kept on the server so it follows them to every browser.

What is kept (KEYS, each with its own check; anything else is refused):

    projects.view          "grid" or "list": how the Projects page lists projects
    projects.sort          "recent", "name" or "attention"
    projects.filters       {"status", "version", "tag", "bucket"}: the Projects page's filters (short texts)
    overview.charts        "open" or "closed": the Overview page's charts
    audit.sort             the Activity page's sort ("-ts", "user", ...)
    audit.size             50, 100 or 200 entries per page
    project.tab            the project page's last tab ("" is Branches)
    instance.chart         the figure the instance page's chart shows
    instance.range         the minutes the instance page's chart covers: 15, 30 or 60
    sidebar.folded         the sidebar's groups folded away
    sidebar.favourites     the menu items starred into Favourites (their paths)
    columns                per list (now "projects"): {"hidden", "shown"} the columns the person hid or showed
                           on top of the interface layout's default (ui_layout.py); at most 20 lists of 40 columns
    notifications          sounds, toasts and desktop notifications per event, volume, scope, quiet hours, mute
                           (NOTIFICATION_KINDS below)
    search_history         navigation IDs and timestamps (no query text or labels); "enabled" is the person's own choice
                           from My account, or null to follow SEARCH_HISTORY_DEFAULT; nothing is kept while it is off or
                           while SEARCH_HISTORY_ENABLED is off
    visual_effects         "on", "paused" (settled snow and frost, nothing moving) or "off": the effect an
                           administrator turned on (visual_effects/); without it, VISUAL_EFFECTS_DEFAULT
    visual_effects_play    whether the person can play with the effect's snow, where VISUAL_EFFECTS_PLAY allows it
    colours                "on" or "off": the colour plugin an administrator turned on (colour_plugins/); without it,
                           COLOUR_PLUGINS_DEFAULT

Storage: collection "account_preferences", one document per account (key: the account's name), {"values": {...}}.
A change sets the keys it names and keeps the others; a key set to null goes back to its default (the web app's).
The stored values of one person are at most PREFERENCES_MAX_KB. Deleting the account deletes them.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable, Mapping
from typing import Any

from sudoo.config import settings
from sudoo.storage import Document, storage

COLLECTION = "account_preferences"

NOTIFICATION_KINDS = ("push_received", "build_started", "build_succeeded", "build_failed", "warning")
"""The events a person can choose sounds, toasts and desktop notifications for (web/src/lib/notify.ts)."""

PROJECT_TABS = ("", "builds", "status", "notifications", "settings", "backups", "access", "clients")
INSTANCE_CHARTS = ("cpu_percent", "memory_percent", "requests_per_minute", "response_ms_p95")
_GROUP = re.compile(r"^[a-z][a-z0-9_-]{0,39}$")
_PATH = re.compile(r"^/[A-Za-z0-9/_.~-]{0,199}$")
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_AUDIT_SORT = re.compile(r"^-?(ts|user|event|instance|ip)$")


class PreferenceError(ValueError):
    """A value that cannot be kept; the text says which and why."""


class TooLarge(PreferenceError):
    """The preferences would take more than PREFERENCES_MAX_KB."""


def _one_of(*allowed: Any) -> Callable[[str, Any], Any]:
    def check(key: str, value: Any) -> Any:
        if isinstance(value, bool) or value not in allowed:
            shown = ", ".join(json.dumps(a) for a in allowed)
            raise PreferenceError(f"{key} must be one of {shown}.")
        return value

    return check


def _yes_or_no(key: str, value: Any) -> bool:
    if not isinstance(value, bool):
        raise PreferenceError(f"{key} must be true or false.")
    return value


def _matching(pattern: re.Pattern[str], what: str) -> Callable[[str, Any], str]:
    def check(key: str, value: Any) -> str:
        if not isinstance(value, str) or not pattern.match(value):
            raise PreferenceError(f"{key} must be {what}.")
        return value

    return check


def _list_of(pattern: re.Pattern[str], most: int, what: str) -> Callable[[str, Any], list[str]]:
    def check(key: str, value: Any) -> list[str]:
        if not isinstance(value, list) or len(value) > most:
            raise PreferenceError(f"{key} must be a list of at most {most} {what}.")
        for item in value:
            if not isinstance(item, str) or not pattern.match(item):
                raise PreferenceError(f"{key} must be a list of {what}.")
        return list(dict.fromkeys(value))

    return check


def _bool(key: str, value: Any) -> bool:
    if not isinstance(value, bool):
        raise PreferenceError(f"{key} must be true or false.")
    return value


def _object(key: str, value: Any, fields: Mapping[str, Callable[[str, Any], Any]]) -> dict[str, Any]:
    """An object with some of `fields`, each checked; any other field is refused."""
    if not isinstance(value, dict):
        raise PreferenceError(f"{key} must be an object.")
    unknown = sorted(set(value) - set(fields))
    if unknown:
        raise PreferenceError(f"{key} has unknown fields: {', '.join(unknown)}.")
    return {name: fields[name](f"{key}.{name}", given) for name, given in value.items()}


def _short_text(key: str, value: Any) -> str:
    if not isinstance(value, str) or len(value) > 100:
        raise PreferenceError(f"{key} must be a text of at most 100 characters.")
    return value


def _filters(key: str, value: Any) -> dict[str, Any]:
    return _object(key, value, dict.fromkeys(("status", "version", "tag", "bucket"), _short_text))


_COLUMN = re.compile(r"^[a-z][a-z0-9_-]{0,39}$")


def _columns(key: str, value: Any) -> dict[str, Any]:
    """Per list, the columns the person hid and showed themselves (over the layout's default)."""
    if not isinstance(value, dict) or len(value) > 20:
        raise PreferenceError(f"{key} must be an object of at most 20 lists.")
    choice = _list_of(_COLUMN, 40, "column names")
    checked: dict[str, Any] = {}
    for name, lists in value.items():
        if not isinstance(name, str) or not _GROUP.match(name):
            raise PreferenceError(f"{key} must name lists by short ids.")
        checked[name] = _object(f"{key}.{name}", lists, {"hidden": choice, "shown": choice})
    return checked


def _volume(key: str, value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 100:
        raise PreferenceError(f"{key} must be a whole number from 0 to 100.")
    return value


def _event_choice(key: str, value: Any) -> dict[str, Any]:
    return _object(key, value, {"sound": _bool, "toast": _bool, "desktop": _bool})


def _notifications(key: str, value: Any) -> dict[str, Any]:
    time = _matching(_TIME, "a time HH:MM")
    return _object(
        key,
        value,
        {
            "events": lambda k, v: _object(k, v, dict.fromkeys(NOTIFICATION_KINDS, _event_choice)),
            "volume": _volume,
            "scope": _one_of("mine", "all"),
            "quiet": lambda k, v: _object(k, v, {"on": _bool, "from": time, "to": time}),
            "muted": _bool,
            "desktop": _bool,
        },
    )


SEARCH_HISTORY_LIMIT = 50
SEARCH_HISTORY_SECONDS = 90 * 86400
_HISTORY_PAGES = frozenset(
    (
        "/",
        "/projects",
        "/new",
        "/backups",
        "/activity",
        "/settings",
        "/github",
        "/accounts",
        "/tokens",
        "/plugins",
        "/help",
        "/account",
    )
)
_HISTORY_PROJECT = re.compile(r"project:[a-z0-9][a-z0-9-]{0,35}")


def _search_history(key: str, value: Any) -> dict[str, Any]:
    """One value keeps opt-out and deletion atomic; no arbitrary search strings are accepted.

    `enabled` is the person's own choice, or None while they have not chosen (SEARCH_HISTORY_DEFAULT applies). The
    entries are dropped while the history is off for them or SEARCH_HISTORY_ENABLED is off.
    """
    if not isinstance(value, dict) or set(value) != {"enabled", "entries"}:
        raise PreferenceError(f"{key} must contain exactly enabled and entries.")
    enabled = None if value["enabled"] is None else _bool(f"{key}.enabled", value["enabled"])
    keeping = history_on(enabled)
    entries = value["entries"]
    if not isinstance(entries, list) or len(entries) > SEARCH_HISTORY_LIMIT:
        raise PreferenceError(f"{key}.entries must be a list of at most {SEARCH_HISTORY_LIMIT} destinations.")
    now = int(time.time())
    accepted: dict[str, int] = {}
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"id", "at"}:
            raise PreferenceError(f"{key} destinations must contain exactly id and at.")
        route, at = entry["id"], entry["at"]
        if not isinstance(route, str) or not (
            (route.startswith("page:") and route[5:] in _HISTORY_PAGES) or _HISTORY_PROJECT.fullmatch(route)
        ):
            raise PreferenceError(f"{key} must contain valid page or project IDs.")
        if type(at) is not int or at < 0 or at > now + 300:
            raise PreferenceError(f"{key} timestamps must be Unix seconds, no more than five minutes ahead.")
        if keeping and at >= now - SEARCH_HISTORY_SECONDS:
            accepted[route] = max(accepted.get(route, 0), min(at, now))
    return {
        "enabled": enabled,
        "entries": [
            {"id": route, "at": at} for route, at in sorted(accepted.items(), key=lambda item: item[1], reverse=True)
        ],
    }


def history_on(choice: bool | None) -> bool:
    """Whether the search history is kept for a person with this choice (None: has not chosen)."""
    if not settings.search_history_enabled:
        return False
    return bool(settings.search_history_default) if choice is None else choice


def history_settings() -> dict[str, bool]:
    """What the web app needs to know (GET /session): the panel's switch and the default for those who never chose."""
    return {"enabled": bool(settings.search_history_enabled), "default": bool(settings.search_history_default)}


def _without_unchosen_history(values: dict[str, Any]) -> dict[str, Any]:
    """An empty history that follows the default is the same as none: it is not kept."""
    history = values.get("search_history")
    if isinstance(history, dict) and history["enabled"] is None and not history["entries"]:
        values.pop("search_history")
    return values


KEYS: dict[str, Callable[[str, Any], Any]] = {
    "projects.view": _one_of("grid", "list"),
    "projects.sort": _one_of("recent", "name", "attention"),
    "projects.filters": _filters,
    "overview.charts": _one_of("open", "closed"),
    "audit.sort": _matching(
        _AUDIT_SORT, 'a column ("ts", "user", "event", "instance" or "ip"), "-" first for newest first'
    ),
    "audit.size": _one_of(50, 100, 200),
    "project.tab": _one_of(*PROJECT_TABS),
    "instance.chart": _one_of(*INSTANCE_CHARTS),
    "instance.range": _one_of(15, 30, 60),
    "sidebar.folded": _list_of(_GROUP, 20, "group names"),
    "sidebar.favourites": _list_of(_PATH, 30, "paths of the panel (starting with /)"),
    "columns": _columns,
    "notifications": _notifications,
    "search_history": _search_history,
    "visual_effects": _one_of("on", "paused", "off"),
    "visual_effects_play": _yes_or_no,
    "colours": _one_of("on", "off"),
}


def max_bytes() -> int:
    return int(settings.preferences_max_kb) * 1024


def size_of(values: Mapping[str, Any]) -> int:
    return len(json.dumps(values, separators=(",", ":"), ensure_ascii=False).encode())


def get(name: str) -> dict[str, Any]:
    """The person's saved preferences (only the keys they changed)."""
    found = storage().get(COLLECTION, name) or {}
    values = found.get("values")
    shown = {k: v for k, v in values.items() if k in KEYS} if isinstance(values, dict) else {}
    if "search_history" in shown:
        shown["search_history"] = _search_history("search_history", shown["search_history"])
    return _without_unchosen_history(shown)


def check(changes: Any) -> dict[str, Any]:
    """The changes, each value checked (None: back to the default); PreferenceError otherwise."""
    if not isinstance(changes, dict) or not changes:
        raise PreferenceError("Send an object with the preferences to change.")
    unknown = sorted(k for k in changes if k not in KEYS)
    if unknown:
        raise PreferenceError(f"Unknown preferences: {', '.join(unknown)[:300]}.")
    return {key: None if value is None else KEYS[key](key, value) for key, value in changes.items()}


def change(
    name: str, changes: Any, *, filter_values: Callable[[dict[str, Any]], dict[str, Any]] | None = None
) -> dict[str, Any]:
    """Set the keys `changes` names (None removes one) in one stored change; returns every saved preference."""
    checked = check(changes)

    def apply(found: Document | None) -> Document | None:
        values = dict((found or {}).get("values") or {})
        for key, value in checked.items():
            if value is None:
                values.pop(key, None)
            else:
                values[key] = value
        if "search_history" in values:
            values["search_history"] = _search_history("search_history", values["search_history"])
            _without_unchosen_history(values)
        if filter_values is not None:
            values = filter_values(values)
        if size_of(values) > max_bytes():
            raise TooLarge(f"Preferences may take at most {settings.preferences_max_kb} KB.")
        return {"values": values} if values else None

    stored = storage().change(COLLECTION, name, apply)
    return dict((stored or {}).get("values") or {})


def reset(name: str) -> None:
    """Every preference back to its default."""
    storage().delete(COLLECTION, name)


forget = reset
"""The account is deleted: its preferences go with it."""
