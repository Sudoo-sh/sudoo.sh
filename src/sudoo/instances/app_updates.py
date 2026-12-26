"""New code by itself for instances whose code is a set of apps, each from a repository of its own (the framework's
capability "push_updates"): which of them a push concerns, and whether they may be updated without being asked.

An instance whose code is a folder follows one branch of one repository. Such an instance follows several, or none: its framework says
which of its apps (Framework.followed). From there on both go the same way (triggers.request_update): the wait for more
pushes, deploy windows, locks, the queue. What differs is decided here, so that nothing else has to know:

    the switch          OPEN. While it is closed nothing is started, held or read for any of them, whatever an .env says
    production          never by itself, whatever its .env says
    an unfinished copy  never: it may not start
    what is said        that its apps have new code, and never whose repository it was: that can be another project's,
                        which not everyone who sees the instance may see

An instance of another framework passes through here untouched.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from sudoo import frameworks
from sudoo.core.jobs import Job, JobError
from sudoo.frameworks.base import Framework, Heads
from sudoo.instances import integrity, stages, store, update_retries
from sudoo.repos import github

OPEN = False
"""Whether pushes update such instances at all. Closed until an update after a push was tried on real instances: the
change that opens it also lets the API and the web app turn it on for an instance. Not a setting, so that no server has it
open before."""

PUSHED = "new code of its apps"  # why a push asks for the update, as people read it in the job's title
BACKUP = "backing up the data"  # the step of an update (built_code.py) whose failure says nothing about the code
log = logging.getLogger(__name__)


def _framework(env: Mapping[str, str]) -> Framework | None:
    """The framework of an instance whose code is a set of apps; None for every other instance."""
    try:
        found = frameworks.named(frameworks.id_of(env))
    except frameworks.UnknownFramework:
        return None
    return found if found.supports("push_updates") else None


def has_apps(name: str) -> bool:
    return _framework(store.read_env(name)) is not None


def possible(name: str) -> bool:
    """Whether people may turn automatic updates on for `name`; always for an instance whose code is a folder."""
    env = store.read_env(name)
    return _framework(env) is None or (OPEN and not stages.is_production(env))


def shown_apps(env: Mapping[str, str], apps: list[dict[str, str]]) -> list[dict[str, Any]]:
    """The apps of an instance for its page: whether a push updates each, and whether people may choose that."""
    framework = _framework(env)
    if framework is None or not apps:
        return list(apps)
    followed, can = {app["name"] for app in framework.followed(env)}, framework.followable(env)
    return [{**app, "followed": app["name"] in followed, "can_follow": app["name"] in can} for app in apps]


def choose(name: str, chosen: Mapping[str, bool]) -> dict[str, str]:
    """What the .env of `name` gets for these choices. Raises JobError."""
    env = store.read_env(name)
    framework = _framework(env)
    if framework is None:
        raise JobError("this instance follows one branch, not several apps")
    return framework.choose_followed(env, chosen)


def tell(job: Job, name: str, target: str, message: str) -> None:
    """An update after a push failed: the bell of those who see the project, once for the same code. Who pushed gets no
    e-mail, because the app can be another project's. Never in the way of what the job does."""
    try:
        from sudoo import projects  # late: they use this package
        from sudoo.notifications import centre

        project = projects.get(store.read_env(name).get("PROJECT") or "")
        if project is not None:
            centre.record(f"apps-{project['id']}-{name}-{target[:32]}", "build_failed", project, "", instance=name, job=job.id,
                          title=f"New code of {name} failed", text=message[:500])  # fmt: skip
    except Exception as error:  # noqa: BLE001 - only the notification is missing
        log.warning("Nobody was told that new code of %s failed: %r", name, error)


def allowed(name: str) -> bool:
    """Whether `name`, whose code is a set of apps, may get new code by itself now."""
    env = store.read_env(name)
    return (
        OPEN and env.get("AUTO_UPDATE") == "true" and not stages.is_production(env) and not integrity.unfinished(name)
    )


def refused(name: str) -> bool:
    """Whether `name` is such an instance and may not get new code by itself. Never true for an instance
    whose code is a folder."""
    return has_apps(name) and not allowed(name)


def following(repository: str, branch: str | None = None) -> list[str]:
    """The instances that a push to `branch` of `repository` (owner/name, lower case) updates; None: to any branch."""
    if not OPEN:
        return []
    found = []
    for name in store.names():
        env = store.read_env(name)
        framework = _framework(env)
        if framework is None or not allowed(name):
            continue
        try:
            apps = framework.followed(env)
        except JobError as error:  # its list of apps cannot be read: the others are updated all the same
            log.warning("The apps %s follows are not known: %s", name, error)
            continue
        if any(github.repo_id(app["url"]) == repository and branch in (None, app["ref"]) for app in apps):
            found.append(name)
    return found


def waiting_target(name: str, heads: Callable[[str, Sequence[str]], Heads]) -> str | None:
    """Which code an update of `name` would bring now, when it is to be brought: newer than what it runs, and not one
    that failed and is not due to be tried again. `heads`: as for Framework.pushed_target."""
    env = store.read_env(name)
    framework = _framework(env)
    if framework is None or not allowed(name):
        return None
    target = framework.pushed_target(env, heads)
    return None if target is None or update_retries.settled(name, target) else target
