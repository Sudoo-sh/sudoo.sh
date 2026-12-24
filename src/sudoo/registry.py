"""The plugins an instance names in its .env: its engine (engines/) and its framework (frameworks/).

Every other plugin is chosen once for the panel, by a setting. These are chosen by each instance, so several are in
use at the same time: each is created at its first use and kept.

They are loaded like every plugin (plugins.load through plugin_guard.load_safely: a failure is logged, audited and
shown to the administrators), with one difference: there is no fallback. An instance cannot run on another engine or
framework than its own, so when it cannot be loaded the call fails and names it. The default one (Docker, Odoo) is
tried again even after it was switched off for failing too often: nothing could take its place.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import cast

from sudoo import plugin_guard, plugins
from sudoo.config import settings


class Registry[Plugin]:
    def __init__(
        self,
        group: str,
        default: str,
        unknown: type[LookupError],
        created: Callable[[str, Plugin], None] | None = None,
    ) -> None:
        """`unknown`: what get() raises for a name without a usable plugin; `created`: called with every plugin right
        after it was created."""
        self.group, self.default = group, default
        self._unknown, self._on_created = unknown, created
        self._made: dict[str, Plugin] = {}
        self._lock = threading.RLock()
        plugin_guard.on_reset(group, self.forget)

    def names(self) -> list[str]:
        """The installed plugins, the default first."""
        return sorted(set(plugins.available(self.group)), key=lambda name: (name != self.default, name))

    def get(self, name: str) -> Plugin:
        found = self._made.get(name)
        return found if found is not None else self._make(name)

    def _make(self, name: str) -> Plugin:
        with self._lock:
            if name in self._made:  # made by another thread meanwhile
                return self._made[name]
            what = plugin_guard.label(self.group)
            if name not in plugins.available(self.group):  # a wrong name in an .env is not a failure of a plugin
                raise self._unknown(f"unknown {what} {name[:40]!r}")
            plugin = plugin_guard.load_safely(self.group, name, settings)
            if plugin is None and name == self.default:
                plugin = plugins.load(self.group, name, settings)
            if plugin is None:
                raise self._unknown(f"the {what} {name[:40]!r} cannot be loaded; the server's log says why")
            if self._on_created is not None:
                self._on_created(name, cast(Plugin, plugin))
            self._made[name] = plugin
            return cast(Plugin, plugin)

    def forget(self) -> None:
        """Create every plugin again at its next use."""
        self._made.clear()
