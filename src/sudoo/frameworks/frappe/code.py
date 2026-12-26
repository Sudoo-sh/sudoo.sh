"""The code of an instance: a set of apps, each at one commit, and what newer commits of them need.

An app chosen from a branch follows it. One chosen from a release (v16.68.0) stays there until another is chosen.
"""

from __future__ import annotations

import json
import re
import subprocess
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from sudoo.config import Settings
from sudoo.core.build_reasons import URLS, info, reason
from sudoo.core.jobs import JobError
from sudoo.frameworks.base import Heads
from sudoo.frameworks.update import Answer, Needs, NewCode, Read, Reason
from sudoo.repos import change_kind, github, guarded_git, mirror

from . import images
from .apps import RELEASE, App, Recipe, app_list, image_key, releases
from .build_errors import code_of
from .follow import followed
from .manifest import version_of_branch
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


def named(apps: Iterable[Mapping[str, str]], version: str, settings: Settings) -> tuple[App, ...]:
    """The apps somebody chose, checked as far as that goes without their code: their commits are still zeros. Raises
    JobError."""
    try:
        found = app_list(App(one["name"], one["url"], one["ref"], "0" * 40) for one in apps)
    except (KeyError, ValueError) as error:
        raise JobError("the list of apps cannot be used", hint=f"{error}.") from error
    if len(found) > settings.frappe_apps_max:
        raise JobError(f"an instance can have at most {settings.frappe_apps_max} apps (FRAPPE_APPS_MAX)")
    images.check_refs(found, settings)
    frappe = found[0].ref
    if version_of_branch(frappe) not in (None, version):
        raise JobError(f"Frappe {frappe} is not version {version}", hint="Choose a release of the same version.")
    return found


def chosen(apps: Iterable[Mapping[str, str]], version: str, settings: Settings) -> tuple[App, ...]:
    """The apps somebody chose, each at the commit its branch or tag is at now."""
    return tuple(replace(app, commit=_commit_of(app, settings)) for app in named(apps, version, settings))


def offered(version: str, settings: Settings) -> list[dict[str, Any]]:
    """The apps of FRAPPE_OFFERED_APPS with their newest releases of `version`, for the form that creates an instance.
    `problem` says why an app has none. Frappe is part of every instance."""
    with ThreadPoolExecutor(max_workers=4) as pool:
        read = list(pool.map(lambda url: _tags(url, settings), settings.frappe_offered.values()))
    return [
        {
            "name": name,
            "url": url,
            "required": name == "frappe",
            "releases": (found := releases(tags, version)[: settings.frappe_releases_shown]),
            "problem": error or (None if found else f"There is no release of version {version}."),
        }
        for (name, url), (tags, error) in zip(settings.frappe_offered.items(), read, strict=True)
    ]


_TAGS: dict[str, tuple[float, list[str]]] = {}  # address: when they were read, and the tags
TAGS_SECONDS = 600


_NETWORK = re.compile(
    r"could not resolve|name resolution|network is unreachable|failed to connect|couldn't connect|timed out|"
    r"connection (was )?(refused|reset)|hung up|early EOF|requested URL returned error: 5\d\d|"
    r"did not answer in time|could not reach the internet",  # the last two: what github.heads says itself
    re.IGNORECASE,
)
_QUICK_SECONDS = 10.0


def _again[T](ask: Callable[[], T], tries: int, quick: bool = False) -> T:
    """What `ask` returns; asked again up to `tries` times while the network fails. `quick`: only after a failure that
    came at once, for a page that waits for the answer. Raises guarded_git.NotReached."""
    for left in range(tries, -1, -1):
        started = time.monotonic()
        try:
            return ask()
        except guarded_git.NotReached:
            if not left or (quick and time.monotonic() - started > _QUICK_SECONDS):
                raise
        time.sleep(images.RETRY_SECONDS)
    raise AssertionError("unreachable")


def _listed(url: str, seconds: float, settings: Settings, *words: str) -> str | None:
    """What `git ls-remote` says of a repository; None when it does not exist or may not be read."""
    allowed = guarded_git.options(url, settings.frappe_app_allowed_hosts)
    try:
        listed = subprocess.run(
            mirror.as_read(url, ["git", *allowed, "ls-remote", *words]),
            capture_output=True, text=True, errors="replace", timeout=seconds,
        )  # fmt: skip
    except subprocess.TimeoutExpired as error:
        raise guarded_git.NotReached from error
    if listed.returncode and _NETWORK.search(listed.stderr):
        raise guarded_git.NotReached
    return None if listed.returncode else listed.stdout


def _tags(url: str, settings: Settings) -> tuple[list[str], str | None]:
    """The tags of a repository, read at most every ten minutes, and why they could not be read."""
    kept = _TAGS.get(url)
    if kept and time.monotonic() - kept[0] < TAGS_SECONDS:
        return kept[1], None
    try:
        listed = _again(lambda: _listed(url, 40, settings, "--refs", "--tags", "--", url), 1, quick=True)
    except guarded_git.NotReached as error:
        return [], f"The repository could not be reached. {error.hint}"
    except JobError as error:
        return [], f"{str(error)[:1].upper()}{str(error)[1:]}."
    if listed is None:
        return [], "The repository could not be read."
    tags = [line.rpartition("refs/tags/")[2] for line in listed.splitlines()]
    _TAGS[url] = (time.monotonic(), tags)
    return tags, None


def _head_of(app: App, settings: Settings) -> str:
    """The commit a branch is at now."""

    def ask() -> tuple[dict[str, str], str | None]:
        heads, _, error = github.heads(app.url, guarded_git.options(app.url, settings.frappe_app_allowed_hosts))
        if error and _NETWORK.search(error):
            raise guarded_git.NotReached
        return heads, error

    heads, error = _again(ask, settings.frappe_download_retries)
    if error or app.ref not in heads:
        why = reason("no_access", app=app.name) if error else reason("branch_missing", app=app.name, branch=app.ref)
        raise JobError(
            f"the code of {app.name} could not be read", hint=error or f"No branch {app.ref}.", info=info(why)
        )
    return heads[app.ref]


def _commit_of(app: App, settings: Settings) -> str:
    """The commit an app's branch or release is at now, asked for as often as a download is tried."""
    with code_of(app):
        return _asked(app, settings)


def _asked(app: App, settings: Settings) -> str:
    try:
        return _release_of(app, settings) if RELEASE.fullmatch(app.ref) else _head_of(app, settings)
    except guarded_git.NotReached as error:
        raise JobError(f"the repository of {app.name} could not be reached", hint=error.hint,
                       info=info(reason("app_download", app=app.name))) from error  # fmt: skip


def _release_of(app: App, settings: Settings) -> str:
    tag, seconds = f"refs/tags/{app.ref}", settings.frappe_download_timeout_seconds
    listed = _again(
        lambda: _listed(app.url, seconds, settings, "--", app.url, tag, tag + "^{}"), settings.frappe_download_retries
    )
    if listed is None:
        raise JobError(
            f"the code of {app.name} could not be read",
            hint="Its repository does not exist, or the panel has no access to it.",
            info=info(reason("no_access", app=app.name)),
        )
    rows = (line.partition("\t") for line in listed.splitlines())
    found = {name: commit for commit, _, name in rows}
    commit = found.get(tag + "^{}") or found.get(tag)  # an annotated tag is an object of its own: what it points at
    if commit is None:
        raise JobError(f"the code of {app.name} could not be read", hint=f"There is no release {app.ref}.",
                       info=info(reason("release_missing", app=app.name, release=app.ref)))  # fmt: skip
    return commit


def first_code(job: Job, apps: Iterable[Mapping[str, str]], version: str, settings: Settings) -> NewCode:
    found = chosen(apps, version, settings)
    _note(job, found)
    made = recipe(version, settings)
    return NewCode(
        image=images.ensure(job, made, found, settings),
        needs=Needs(),
        target=image_key(made, found),
        summary=", ".join(f"{app.name} {app.ref} ({app.commit[:7]})" for app in found),
        values={APPS: to_env(found)},
    )


def newest(apps: Iterable[App], settings: Settings) -> tuple[App, ...]:
    found = []
    for app in apps:
        if RELEASE.fullmatch(app.ref):
            found.append(app)
            continue
        found.append(replace(app, commit=_commit_of(app, settings)))
    return tuple(found)


def recipe(version: str, settings: Settings) -> Recipe:
    return Recipe(settings.frappe_recipe_version.replace("{version}", version))


def new_code(job: Job, env: Mapping[str, str], version: str, settings: Settings) -> NewCode | None:
    old = from_env(env)
    return _between(job, old, newest(old, settings), version, settings)


def on_branch(
    job: Job, env: Mapping[str, str], name: str, branch: str, version: str, settings: Settings
) -> NewCode | None:
    """The instance's apps with `name` at the newest commit of `branch`; None when it follows that branch and runs that
    commit already."""
    old = from_env(env)
    if name not in {app.name for app in old}:
        raise JobError(f"this instance has no app {name}")
    try:
        new = tuple(replace(app, ref=branch) if app.name == name else app for app in old)
    except ValueError as error:
        raise JobError("the branch cannot be used", hint=f"{error}.") from error
    new = tuple(replace(app, commit=_commit_of(app, settings)) if app.name == name else app for app in new)
    if new == old:
        return None
    found = _between(job, old, new, version, settings)
    if found is not None:
        return found
    # the same commit on another branch: nothing to build or migrate, only what it follows
    made = recipe(version, settings)
    return NewCode(env[images.IMAGE_KEY], Needs(), image_key(made, new), f"{name} on {branch}", {APPS: to_env(new)})


def pushed_code(
    job: Job,
    env: Mapping[str, str],
    version: str,
    settings: Settings,
    wanted: Callable[[str], bool] = lambda target: True,
) -> NewCode | None:
    old = from_env(env)
    names = {app.name for app in followed(old, env, settings)}
    new = tuple(replace(app, commit=_commit_of(app, settings)) if app.name in names else app for app in old)
    if new == old or not wanted(image_key(recipe(version, settings), new)):
        return None
    return _between(job, old, new, version, settings)


def pushed_target(
    env: Mapping[str, str], version: str, settings: Settings, heads: Callable[[str, Sequence[str]], Heads]
) -> str | None:
    old, new = from_env(env), []
    names = {app.name for app in followed(old, env, settings)}
    for app in old:
        if app.name in names:
            try:
                found, _, error = heads(app.url, guarded_git.options(app.url, settings.frappe_app_allowed_hosts))
            except JobError:  # the address may not be asked, or its name could not be looked up
                return None
            if error or app.ref not in found:
                return None  # an update would fail, and be asked for again at every look
            app = replace(app, commit=found[app.ref])
        new.append(app)
    return None if tuple(new) == old else image_key(recipe(version, settings), new)


def _number(release: str) -> tuple[int, ...]:
    match = RELEASE.fullmatch(release)
    return tuple(map(int, match.groups())) if match else ()


def newer_releases(env: Mapping[str, str], settings: Settings) -> list[dict[str, Any]]:
    """The apps of an instance that are at a release, each with the releases it can go to: newer ones of the same major
    version, the newest first. `problem` says why they could not be read."""
    apps = [app for app in from_env(env) if RELEASE.fullmatch(app.ref)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        read = list(pool.map(lambda app: _tags(app.url, settings), apps))
    return [
        {
            "name": app.name,
            "ref": app.ref,
            "releases": [one for one in releases(tags, str(_number(app.ref)[0])) if _number(one) > _number(app.ref)][
                : settings.frappe_releases_shown
            ],
            "problem": error,
        }
        for app, (tags, error) in zip(apps, read, strict=True)
    ]


def moved(apps: Iterable[App], wanted: Mapping[str, str]) -> tuple[App, ...]:
    """The apps with those in `wanted` at another release; the others stay as they are. The commits of the moved ones
    are still zeros. Raises JobError for anything but a newer release of the same major version: data that was migrated
    cannot be migrated back, and a new major version is more than an update."""
    old = {app.name: app for app in apps}
    for name, ref in wanted.items():
        if name not in old:
            raise JobError(f"this instance has no app {name}")
        now, then = _number(old[name].ref), _number(ref)
        if not now:
            raise JobError(
                f"{name} follows the branch {old[name].ref}, not a release", hint="Get its newest code instead."
            )
        if not then:
            raise JobError(f"{name} has no release called {ref}", hint="Choose one such as v16.68.0.")
        if then == now:
            raise JobError(f"{name} is at {ref} already")
        if then < now:
            raise JobError(
                f"{name} cannot go back from {old[name].ref} to {ref}",
                hint="Its data was changed for the newer release. Restore a backup to have the data from before.",
            )
        if then[0] != now[0]:
            raise JobError(
                f"{name} cannot go from {old[name].ref} to {ref}: that is another major version",
                hint=f"Choose a release of version {now[0]}.",
            )
    return tuple(
        replace(app, ref=wanted[name], commit="0" * 40) if name in wanted else app for name, app in old.items()
    )


def at_releases(
    job: Job, env: Mapping[str, str], wanted: Mapping[str, str], version: str, settings: Settings
) -> NewCode | None:
    old = from_env(env)
    new = tuple(
        replace(app, commit=_commit_of(app, settings)) if app.name in wanted else app for app in moved(old, wanted)
    )
    return _between(job, old, new, version, settings)


def _between(job: Job, old: tuple[App, ...], new: tuple[App, ...], version: str, settings: Settings) -> NewCode | None:
    """What turns the apps `old` into `new`; None when they are the same code."""
    changed = [(a, b) for a, b in zip(old, new, strict=True) if a.commit != b.commit]
    if not changed:
        return None
    _note(job, new)
    # stays so when the image is there already and the code cannot be downloaded: then nobody knows, so: migrate
    found = [Needs(Answer.UNSURE, assets=True, packages=True, restart=True)]

    def inspect(sources: Path) -> None:
        found[0] = needs_of(job, changed, new, sources, settings)
        if found[0].unresolved:
            files = ", ".join(found[0].unresolved[:5])
            raise JobError("the new code has unresolved merge conflicts", hint=f"Resolve them and push again: {files}",
                           info=info(reason("conflicts", files=files) | {URLS: " ".join(app.url for _, app in changed)}))  # fmt: skip

    made = recipe(version, settings)
    reference = images.ensure(job, made, new, settings, inspect)
    return NewCode(
        image=reference,
        needs=found[0],
        target=image_key(made, new),
        summary=", ".join(
            f"{a.name} {a.commit[:7]} to {b.commit[:7]}" if a.ref == b.ref else f"{a.name} {a.ref} to {b.ref}"
            for a, b in changed
        ),
        values={APPS: to_env(new)},
    )


def _note(job: Job, apps: Iterable[App]) -> None:
    """Which commits a job builds: when it fails, the history says which code that was."""
    job.details["commits"] = {app.name: app.commit for app in apps}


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
    return lambda path: change_kind.read_file(folder, path)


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
