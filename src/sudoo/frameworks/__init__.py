"""Frameworks: what an instance runs (frameworks/base.py says what a framework is).

    of(name)        the framework of an instance (the FRAMEWORK key of its .env; absent: odoo)
    named(id)       the framework with that id ("odoo", ...)
    id_of(env)      the id an instance's .env names
    installed()     the ids of the installed frameworks, the default first
    for_new(id)     the framework with that id, for a new instance: refused while it is not offered

Where an instance runs is its engine (engines/). An Odoo instance has no FRAMEWORK key, and none is ever given one. Design: docs/FRAMEWORKS.md.
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterable, Mapping

from sudoo import plugins
from sudoo.registry import Registry

from .base import Framework, Manifest

DEFAULT = "odoo"
ENV_KEY = "FRAMEWORK"  # in an instance's .env; written only for another framework than the default

__all__ = [
    "DEFAULT",
    "ENV_KEY",
    "Framework",
    "Manifest",
    "UnknownFramework",
    "capabilities",
    "for_new",
    "has_use",
    "id_of",
    "in_use",
    "installed",
    "named",
    "not_offered",
    "of",
    "port_key",
    "present",
    "services_of",
    "title_of",
]


class UnknownFramework(LookupError):
    """An instance names a framework this panel does not have."""


_REGISTRY: Registry[Framework] = Registry(plugins.FRAMEWORK_GROUP, DEFAULT, UnknownFramework)


def installed() -> list[str]:
    """The frameworks this panel has, the default first."""
    return _REGISTRY.names()


def id_of(env: Mapping[str, str]) -> str:
    return env.get(ENV_KEY) or DEFAULT


def named(framework_id: str) -> Framework:
    return _REGISTRY.get(framework_id)


def capabilities(framework_id: str) -> list[str]:
    """What a framework supports beyond what every one does; none when this panel does not have it."""
    try:
        return sorted(named(framework_id).manifest.capabilities)
    except UnknownFramework:
        return []


def title(framework_id: str) -> str:
    """A framework as people read it; its id when this panel does not have it."""
    try:
        return named(framework_id).manifest.name
    except UnknownFramework:
        return framework_id


def title_of(name: str) -> str:
    """What instance `name` runs, as people read it; "the application" when this panel does not have its framework."""
    from sudoo.instances import store

    try:
        env = store.read_env(name)
        return named(id_of(env)).name_of(env)
    except UnknownFramework:
        return "the application"


def title_among(framework_id: str, names: Iterable[str]) -> str:
    """What a project of this framework is said to run: what its instances `names` are called when that is the same for
    all of them, else the framework's own name."""
    from sudoo.instances import store

    if framework_id == DEFAULT:
        return title(framework_id)
    found = {title_of(name) for name in names if store.exists(name)}
    return found.pop() if len(found) == 1 else title(framework_id)


def services_of(name: str) -> tuple[str, ...]:
    """Every service instance `name` may have, the one visitors reach first; () when this panel does not have its
    framework."""
    try:
        framework = of(name)
    except UnknownFramework:
        return ()
    return tuple(dict.fromkeys((*framework.manifest.services, *(rule.name for rule in framework.rules))))


def copying_key(env: Mapping[str, str]) -> str:
    """The .env key that marks an unfinished copy (Framework.copying_key); "" when the framework has none or is not here."""
    try:
        return named(id_of(env)).copying_key
    except UnknownFramework:
        return ""


def port_key(env: Mapping[str, str]) -> str:
    """The .env key of the port the gateway sends the instance's visitors to; KeyError when nobody can say."""
    try:
        found = named(id_of(env)).port_key
    except UnknownFramework as error:
        raise KeyError(ENV_KEY) from error
    if not found:
        raise KeyError(ENV_KEY)
    return found


def for_new(framework_id: str) -> Framework:
    framework = named(framework_id)
    if not framework.offered():
        raise UnknownFramework(f"{framework.manifest.name} is not offered for new instances")
    return framework


def loaded() -> list[Framework]:
    """Those installed that can be loaded. One that cannot (the server's log and the administrators' pages say why) must
    not take a page away that is about all of them."""
    found = []
    for framework_id in installed():
        with contextlib.suppress(UnknownFramework):
            found.append(named(framework_id))
    return found


def present() -> list[Framework]:
    """What an administrator has to do with: what new instances can be made with, and what those that exist run. One that
    is installed but switched off is not among them."""
    return [one for one in loaded() if one.offered() or in_use(one)]


def in_use(framework: Framework) -> bool:
    """Whether an instance runs it, or something else here needs it, whether or not it is offered."""
    from sudoo.instances import store

    def runs(name: str) -> str:
        try:
            return id_of(store.read_env(name))
        except (OSError, ValueError):  # being deleted, or damaged: what it runs cannot be said
            return ""

    return framework.needed() or any(runs(name) == framework.manifest.id for name in store.names())


def has_use(framework_id: str = DEFAULT) -> bool:
    """Whether what is made for this framework only (its pages, settings and downloads) has a use here: it is offered
    for new instances, or something of it exists."""
    framework = named(framework_id)
    return framework.offered() or in_use(framework)


def not_offered(framework_id: str = DEFAULT) -> str | None:
    """Why nothing new can be made with it here, or None. Only asked where a person asks for something new: what exists
    goes on in full (a project's new branches, previews, restore tests, upgrades)."""
    framework = named(framework_id)
    if framework.offered():
        return None
    title = framework.manifest.name
    return (
        f"This panel does not offer {title} for new instances. An administrator can turn it on in Settings > Instances."
    )


def of(name: str) -> Framework:
    """The framework instance `name` runs."""
    from sudoo.instances import store

    return named(id_of(store.read_env(name)))
