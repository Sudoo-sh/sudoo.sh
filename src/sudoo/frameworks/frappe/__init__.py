"""Frappe: its manifest and versions. Being built (docs/FRAMEWORKS.md): it is installed but not offered, because the
panel cannot create an instance of it yet."""

from __future__ import annotations

from collections.abc import Mapping

from ..base import Framework, Manifest
from .manifest import CAPABILITIES, ID, NAME, VERSIONS

CREATABLE = False
"""Whether the panel can create an instance. Until then FRAPPE_ENABLED changes nothing."""

VERSION_KEY = "FRAPPE_VERSION"  # in an instance's .env


class FrappeFramework(Framework):
    manifest = Manifest(
        id=ID,
        name=NAME,
        services=("proxy", "web", "live", "worker", "worker-short", "worker-long", "scheduler", "cache", "queue", "db"),
        capabilities=CAPABILITIES,
    )

    def offered(self) -> bool:
        return CREATABLE and self.settings.frappe_enabled

    def versions(self) -> list[str]:
        return sorted(self.settings.frappe_versions.split(","), key=VERSIONS.index)

    def version_of(self, env: Mapping[str, str]) -> str:
        return env[VERSION_KEY]
