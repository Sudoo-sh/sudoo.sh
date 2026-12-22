"""Frappe: its manifest and versions. Being built (docs/FRAMEWORKS.md): it is installed but not offered, because the
panel cannot create an instance of it yet."""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from ..base import Framework, Image, Manifest, ServiceRules, ServiceSet
from ..data import Backup
from ..update import Needs, Read
from .backup import backup
from .layout import CACHE_IMAGE, DB_IMAGE, IMAGE, PORT, RULES, layout
from .manifest import CAPABILITIES, ID, NAME, VERSIONS
from .needs import needs

CREATABLE = False
"""Whether the panel can create an instance. Until then FRAPPE_ENABLED changes nothing."""

VERSION_KEY = "FRAPPE_VERSION"  # in an instance's .env


class FrappeFramework(Framework):
    manifest = Manifest(
        id=ID,
        name=NAME,
        # those every instance has; the workers and the scheduler depend on the settings (layout.py), and `setup` ends
        services=("proxy", "web", "live", "cache", "queue", "db"),
        capabilities=CAPABILITIES,
    )

    inputs = (IMAGE, DB_IMAGE, CACHE_IMAGE, PORT)
    built_image = IMAGE

    @property
    def rules(self) -> tuple[ServiceRules, ...]:
        return RULES

    def offered(self) -> bool:
        return CREATABLE and self.settings.frappe_enabled

    def versions(self) -> list[str]:
        return sorted(self.settings.frappe_versions.split(","), key=VERSIONS.index)

    def images(self, version: str) -> tuple[Image, ...]:
        # not the application's own: it is built from the instance's apps (apps.py), so no registry has it
        return (
            Image(self.settings.frappe_database_image, "the database server"),
            Image(self.settings.frappe_cache_image, "the cache"),
        )

    def services(self, name: str, values: Mapping[str, str]) -> ServiceSet:
        from sudoo.instances import resources, store

        return layout(self.settings, resources.stage_of(name), values, store.folder(name) / "config")

    def needs(self, source: str, paths: Iterable[str], read: Read) -> Needs:
        return needs(source, paths, read)

    def backup(self, name: str, stamp: str) -> Backup:
        return backup(stamp)

    def version_of(self, env: Mapping[str, str]) -> str:
        return env[VERSION_KEY]
