"""What a framework says about the application an instance runs. An engine (engines/base.py) says where it runs and
knows nothing about the application; a framework knows nothing about Docker or Kubernetes.

For now a framework is its manifest and the versions it offers. The hooks for installing, updating, backing up and
signing in (docs/FRAMEWORKS.md, section 5) are added by the changes that move the code behind them, so that every
method here has a caller and a test.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, ClassVar

from sudoo.config import Settings

from .data import Backup
from .update import Needs, Read

CAPABILITIES = frozenset(
    {
        "editions", "enterprise_sources", "modules", "tests", "upgrades", "seamless_relay", "staging_neutralise",
        "python_requirements", "starter_data", "import", "connect_as", "profiler", "mail_catcher", "odoosh_tools",
    }
)  # fmt: skip
"""What a framework may support beyond what every one does (docs/FRAMEWORKS.md, section 6)."""


@dataclass(frozen=True, slots=True)
class Image:
    """An image an instance runs. `name` and `version` are how people read it; `name` alone goes into a sentence too
    ("the database server")."""

    reference: str
    name: str
    version: str = ""

    def __str__(self) -> str:
        return f"{self.name} {self.version}".rstrip()


@dataclass(frozen=True, slots=True)
class Mount:
    """Something a service sees at `target`: a folder of the server (`source` is its path) or a volume that keeps the
    instance's data (`source` is its name)."""

    source: str
    target: str
    read_only: bool = False
    must_exist: bool = False
    """A file or folder of the server that has to be there already, as one with a secret has: without it the service
    does not start, where Docker would make an empty folder of that name."""

    @property
    def is_folder(self) -> bool:
        return self.source.startswith("/")


@dataclass(frozen=True, slots=True)
class Port:
    """A port the panel's gateway reaches: `inside` the service, `published` on the server itself, never beyond it."""

    published: int | str
    inside: int


@dataclass(frozen=True, slots=True)
class Network:
    name: str
    internal: bool = False  # no way out of it, and no way in


@dataclass(frozen=True, slots=True)
class Health:
    """How a service says it is ready: `command` succeeds in it. Failures in the first `start_seconds` do not count."""

    command: tuple[str, ...]
    start_seconds: int = 30


@dataclass(frozen=True, slots=True)
class Service:
    """One service of an instance. What every service gets whatever it runs (no privileges, read-only system files, a
    process limit, rotated logs) is the engine's and cannot be asked for here."""

    name: str
    image: str  # pinned
    networks: tuple[str, ...]
    environment: Mapping[str, str] = field(default_factory=dict)
    mounts: tuple[Mount, ...] = ()
    ports: tuple[Port, ...] = ()
    capabilities: tuple[str, ...] = ()  # Linux capabilities it keeps; every other one is dropped
    memory_folders: tuple[str, ...] = ()  # folders it may write to that are forgotten when it stops
    after: tuple[str, ...] = ()  # started once these are ready: started, or healthy, or ended well (see below)
    limits: Mapping[str, Any] = field(default_factory=dict)  # as instances/resources.py compose_keys gives them
    entrypoint: tuple[str, ...] = ()  # (): the image's own, as for the command
    command: tuple[str, ...] = ()
    health: Health | None = None  # with it, a service that comes after this one waits until it is healthy
    once: bool = False  # does its work and ends; what comes after it waits for that, and does not start if it fails
    stop_seconds: int = 0  # how long it may take to stop before it is killed; 0: the engine's own time
    stop_signal: str = ""  # "": the image's own


@dataclass(frozen=True, slots=True)
class ServiceSet:
    """What an instance runs, as data: an engine turns it into what its platform needs. The order is kept in what the
    engine writes."""

    services: tuple[Service, ...]
    networks: tuple[Network, ...]

    @property
    def volumes(self) -> tuple[str, ...]:
        mounts = (mount for service in self.services for mount in service.mounts)
        return tuple(dict.fromkeys(mount.source for mount in mounts if not mount.is_folder))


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
    def images(self, version: str) -> tuple[Image, ...]:
        """The images a new instance of `version` needs, the application's own first. The engine makes them available
        before anything of the instance is made (Engine.prepare_images)."""

    def services(self, name: str, values: Mapping[str, str]) -> ServiceSet:
        """What instance `name` runs, with the settings and limits of now. `values`: what shapes its containers, from
        the panel's record of the instance and not from its .env (instances/integrity.py inputs)."""
        raise NotImplementedError(f"the framework {self.manifest.id} does not describe its services yet")

    def needs(self, source: str, paths: Iterable[str], read: Read) -> Needs:
        """What a change to `paths` of `source` (a repository, by the name the framework gives it) needs."""
        raise NotImplementedError(f"the framework {self.manifest.id} does not say what a change needs yet")

    def backup(self, name: str, stamp: str) -> Backup:
        """How instance `name` writes a backup of itself; `stamp`: the time in the backup's name."""
        raise NotImplementedError(f"the framework {self.manifest.id} does not describe its backups yet")

    @abstractmethod
    def version_of(self, env: Mapping[str, str]) -> str:
        """The version an instance runs, from its .env."""

    def edition_of(self, env: Mapping[str, str]) -> str | None:
        """The edition an instance runs, from its .env; None for a framework without editions."""
        return None
