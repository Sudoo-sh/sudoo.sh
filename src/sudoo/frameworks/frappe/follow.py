"""Which apps of an instance a push updates.

An app at a release stays there, and Frappe and ERPNext never follow a push: they are not the instance's own code. Of
the others, FRAPPE_FOLLOW_DEFAULT says which are followed, and each app of an instance can have a mark that says
otherwise. The marks have a key of their own in .env, so a panel from before them can still read the list of apps.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from sudoo.config import Settings
from sudoo.repos import github

from .apps import RELEASE, App

FOLLOW = "FRAPPE_FOLLOW"
"""The key of an instance's .env with its marks: shop=on,payments=off. An app without one goes by the default."""
NEVER = frozenset({"frappe", "erpnext"})


def marks(env: Mapping[str, str]) -> dict[str, bool]:
    pairs = (part.strip().partition("=") for part in env.get(FOLLOW, "").split(","))
    return {name: value == "on" for name, _, value in pairs if name and value in ("on", "off")}


def _by_default(app: App, settings: Settings) -> bool:
    if settings.frappe_follow_default == "own":
        return github.access_via(github.repo_id(app.url)) != "public"
    return settings.frappe_follow_default == "branches"


def followed(apps: Iterable[App], env: Mapping[str, str], settings: Settings) -> tuple[App, ...]:
    marked = marks(env)
    return tuple(
        app
        for app in apps
        if app.name not in NEVER
        and not RELEASE.fullmatch(app.ref)
        and (marked[app.name] if app.name in marked else _by_default(app, settings))
    )
