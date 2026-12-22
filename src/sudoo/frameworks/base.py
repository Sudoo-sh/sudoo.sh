"""What a framework says about the application an instance runs. An engine (engines/base.py) says where it runs and
knows nothing about the application; a framework knows nothing about Docker or Kubernetes.

For now a framework is its manifest and the versions it offers. The hooks for installing, updating, backing up and
signing in (docs/FRAMEWORKS.md, section 5) are added by the changes that move the code behind them, so that every
method here has a caller and a test.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass
from typing import ClassVar

from sudoo.config import Settings

CAPABILITIES = frozenset(
    {
        "editions", "enterprise_sources", "modules", "tests", "upgrades", "seamless_relay", "staging_neutralise",
        "python_requirements", "starter_data", "import", "connect_as", "profiler", "mail_catcher", "odoosh_tools",
    }
)  # fmt: skip
"""What a framework may support beyond what every one does (docs/FRAMEWORKS.md, section 6)."""


@dataclass(frozen=True, slots=True)
class Manifest:
    id: str  # the entry point's name, and the FRAMEWORK key of its instances
    name: str  # as people read it
    services: tuple[str, ...]  # what an instance is made of; the first is the one visitors reach
    editions: tuple[str, ...] = ()  # () when there is only one
    capabilities: frozenset[str] = frozenset()
    code: tuple[str, ...] = ()
    """Modules of the panel outside frameworks/<id>/ that belong to this framework only, until they move there."""

    def __post_init__(self) -> None:
        if not self.services:
            raise ValueError(f"the framework {self.id} has no services")
        unknown = self.capabilities - CAPABILITIES
        if unknown:
            raise ValueError(f"the framework {self.id} names unknown capabilities: {', '.join(sorted(unknown))}")


class Framework(ABC):
    manifest: ClassVar[Manifest]

    def __init__(self, config: Settings) -> None:
        self.settings = config

    def supports(self, capability: str) -> bool:
        if capability not in CAPABILITIES:
            raise ValueError(f"unknown capability {capability!r}")
        return capability in self.manifest.capabilities

    def offered(self) -> bool:
        """Whether new instances can be made with it. An installed framework that is not offered only runs what it has."""
        return True

    @abstractmethod
    def versions(self) -> list[str]:
        """The versions offered for new instances, oldest first."""

    @abstractmethod
    def version_of(self, env: Mapping[str, str]) -> str:
        """The version an instance runs, from its .env."""

    def edition_of(self, env: Mapping[str, str]) -> str | None:
        """The edition an instance runs, from its .env; None for a framework without editions."""
        return None
