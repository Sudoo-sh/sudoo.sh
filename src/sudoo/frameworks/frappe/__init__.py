"""Frappe: its manifest and versions. Being built (docs/FRAMEWORKS.md): the class is not an entry point yet, so the
panel neither lists nor offers it; FRAPPE_ENABLED will decide that."""

from __future__ import annotations

from collections.abc import Mapping

from ..base import Framework, Manifest
from .manifest import CAPABILITIES, ID, NAME, VERSIONS

VERSION_KEY = "FRAPPE_VERSION"  # in an instance's .env


class FrappeFramework(Framework):
    manifest = Manifest(
        id=ID,
        name=NAME,
        services=("proxy", "web", "live", "worker", "worker-short", "worker-long", "scheduler", "cache", "queue", "db"),
        capabilities=CAPABILITIES,
    )

    def versions(self) -> list[str]:
        return sorted(self.settings.frappe_versions.split(","), key=VERSIONS.index)

    def version_of(self, env: Mapping[str, str]) -> str:
        return env[VERSION_KEY]
