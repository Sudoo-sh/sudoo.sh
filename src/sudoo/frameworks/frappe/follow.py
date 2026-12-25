"""Which apps of an instance a push updates.

An app at a release stays there, and Frappe and ERPNext never follow a push: they are not the instance's own code. Of
the others, FRAPPE_FOLLOW_DEFAULT says which are followed, and each app of an instance can have a mark that says
otherwise. The marks have a key of their own in .env, so a panel from before them can still read the list of apps.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from sudoo.config import Settings
from sudoo.core.jobs import JobError
from sudoo.repos import github

from .apps import RELEASE, App

FOLLOW = "FRAPPE_FOLLOW"
"""The key of an instance's .env with its marks: shop=on,payments=off. An app without one goes by the default."""
NEVER = frozenset({"frappe", "erpnext"})


def marks(env: Mapping[str, str]) -> dict[str, bool]:
    pairs = (part.strip().partition("=") for part in env.get(FOLLOW, "").split(","))
    return {name: value == "on" for name, _, value in pairs if name and value in ("on", "off")}


def why_not(app: App) -> str | None:
    """Why an app can never be followed, as people read it; None when it can."""
    if app.name in NEVER:
        return f"{app.name} is never updated by a push: choose a newer release of it instead"
    if RELEASE.fullmatch(app.ref):
        return f"{app.name} is at the release {app.ref}, and only an app on a branch can follow a push"
    return None


def choose(apps: Iterable[App], env: Mapping[str, str], chosen: Mapping[str, bool]) -> str:
    """The marks (FOLLOW) with these choices."""
    there = {app.name: app for app in apps}
    for name in chosen:
        if name not in there:
            raise JobError(f"this instance has no app {name}")
        if why := why_not(there[name]):
            raise JobError(why)
    marked = {name: on for name, on in marks(env).items() if name in there} | dict(chosen)
    return ",".join(f"{name}={'on' if on else 'off'}" for name, on in sorted(marked.items()))


def _by_default(app: App, settings: Settings) -> bool:
    if settings.frappe_follow_default == "own":
        return github.access_via(github.repo_id(app.url)) != "public"
    return settings.frappe_follow_default == "branches"


def followed(apps: Iterable[App], env: Mapping[str, str], settings: Settings) -> tuple[App, ...]:
    marked = marks(env)
    return tuple(
        app
        for app in apps
        if why_not(app) is None and (marked[app.name] if app.name in marked else _by_default(app, settings))
    )
