"""The code of an instance: a set of apps, each at one commit, and what newer commits of them need.

An app chosen from a branch follows it. One chosen from a release (v16.68.0) stays there until another is chosen.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Iterable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

from sudoo.config import Settings
from sudoo.core.jobs import JobError
from sudoo.frameworks.update import Answer, Needs, NewCode, Read, Reason
from sudoo.repos import github

from . import images
from .apps import RELEASE, App, Recipe, app_list, image_key
from .needs import migration_hooks, needs

if TYPE_CHECKING:
    from sudoo.core.jobs import Job

APPS = "FRAPPE_APPS"
"""The key of an instance's .env with its apps: a JSON list of name, url, ref and commit."""


def to_env(apps: Iterable[App]) -> str:
    return json.dumps([{"name": a.name, "url": a.url, "ref": a.ref, "commit": a.commit} for a in app_list(apps)])


def from_env(env: Mapping[str, str]) -> tuple[App, ...]:
    try:
        return app_list(App(**one) for one in json.loads(env.get(APPS) or ""))
    except (TypeError, ValueError) as error:
        raise JobError("the list of this instance's apps cannot be read", hint=str(error)) from error


def newest(apps: Iterable[App]) -> tuple[App, ...]:
    found = []
    for app in apps:
        if RELEASE.fullmatch(app.ref):
            found.append(app)
            continue
        heads, _, error = github.heads(app.url)
        if error or app.ref not in heads:
            raise JobError(f"the newest code of {app.name} could not be read", hint=error or f"No branch {app.ref}.")
        found.append(replace(app, commit=heads[app.ref]))
    return tuple(found)


def recipe(version: str, settings: Settings) -> Recipe:
    return Recipe(settings.frappe_recipe_version.replace("{version}", version))


def new_code(job: Job, env: Mapping[str, str], version: str, settings: Settings) -> NewCode | None:
    old = from_env(env)
    new = newest(old)
    changed = [(a, b) for a, b in zip(old, new, strict=True) if a.commit != b.commit]
    if not changed:
        return None
    # an image that is there already was built without looking at the changes; then nobody knows, so: migrate
    found = [Needs(Answer.UNSURE, assets=True, packages=True, restart=True)]

    def inspect(sources: Path) -> None:
        found[0] = needs_of(job, changed, new, sources, settings)
        if found[0].unresolved:
            files = ", ".join(found[0].unresolved[:5])
            raise JobError("the new code has unresolved merge conflicts", hint=f"Resolve them and push again: {files}")

    made = recipe(version, settings)
    reference = images.ensure(job, made, new, settings, inspect)
    return NewCode(
        image=reference,
        needs=found[0],
        target=image_key(made, new),
        summary=", ".join(f"{a.name} {a.commit[:7]} to {b.commit[:7]}" for a, b in changed),
        values={APPS: to_env(new)},
    )


def needs_of(
    job: Job, changed: Iterable[tuple[App, App]], apps: Iterable[App], sources: Path, settings: Settings
) -> Needs:
    """What going from the first to the second commit of each app needs. `sources`: the code of all apps after it."""
    hooks: list[str] = []
    unread = []
    for app in apps:
        named = migration_hooks(app.name, reader(sources / app.name))
        hooks += named or ()
        if named is None:
            unread.append(app.name)
    result = Needs()
    for name in unread:
        result |= Needs(Answer.UNSURE, reasons=(Reason(f"{name}/hooks.py", Answer.UNSURE, "it cannot be read"),))
    for old, new in changed:
        folder = sources / new.name
        images.fetch_commit(job, old.url, old.commit, folder, settings)
        paths = changed_paths(folder, old.commit, new.commit)
        if paths is None:
            result |= Needs(Answer.UNSURE, assets=True, packages=True, restart=True)
            continue
        called = [name for name in hooks if name.split(".")[0] == new.name]
        result |= needs(new.name, paths, reader(folder), called)
    return result


def reader(folder: Path) -> Read:
    return lambda path: images.read_file(folder, path)


def changed_paths(folder: Path, old: str, new: str) -> list[str] | None:
    """Every path that differs, both names of a moved file; None when git cannot say."""
    found = subprocess.run(
        ["git", "-C", str(folder), "diff", "--name-only", "--no-renames", "--no-ext-diff", "-z", old, new, "--"],
        capture_output=True,
        text=True,
        errors="replace",
        timeout=300,
    )
    return [path for path in found.stdout.split("\0") if path] if found.returncode == 0 else None
