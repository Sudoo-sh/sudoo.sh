"""A framework and an engine for tests: they prove what the generic code can do without Odoo and without Docker.

SampleFramework   one web service that keeps its data in a folder. No database, editions, modules or capabilities.
FakeEngine        runs instances of any framework in this process: a service is a folder (its file system) and a
                  place in `running`. Commands are ordinary commands run in that folder, so real jobs run them. It
                  refuses a service the instance's framework does not have, as a real platform would.

An instance of the sample has only the .env keys every framework shares (docs/FRAMEWORKS.md, section 8) and its own:
SAMPLE_VERSION and SAMPLE_PORT. When a test needs an Odoo key to pass, the code it tests is still coupled.
"""

from __future__ import annotations

import shutil
from collections.abc import Mapping
from pathlib import Path, PurePosixPath
from typing import Any, ClassVar

from sudoo import frameworks
from sudoo.config import settings
from sudoo.core.jobs import Job, JobError
from sudoo.engines.base import Engine, Observation, Terminal
from sudoo.frameworks.base import (
    Framework,
    Image,
    Manifest,
    Mount,
    Network,
    Port,
    Service,
    ServiceRules,
    ServiceSet,
    Shell,
)
from sudoo.instances import store

DATA = "/srv/data"  # the sample's data folder, inside its web service


class SampleFramework(Framework):
    manifest = Manifest(id="sample", name="Sample", services=("web",), logs=("web", "worker"))

    shells = (
        Shell("shell", "web", "sample", folder="/srv", help=(("sample check", "Look at it"),)),
        Shell("console", "web", "sample", ("sample", "console")),
    )

    inputs: ClassVar[tuple[str, ...]] = ("SAMPLE_IMAGE_REF", "SAMPLE_PORT", "SAMPLE_OWNER")
    port_key = "SAMPLE_PORT"
    disk_folders: ClassVar = {"files": ("web", DATA.lstrip("/"))}  # commands run in the service's folder here
    config_file = "settings/sample.json"
    owner_input = "SAMPLE_OWNER"

    @property
    def rules(self) -> tuple[ServiceRules, ...]:
        return (ServiceRules("web", "the sample", "SAMPLE_IMAGE_REF", published=True),)

    def services(self, name: str, values: Mapping[str, str]) -> ServiceSet:
        web = Service(
            "web", values["SAMPLE_IMAGE_REF"], networks=("default",), ports=(Port(values["SAMPLE_PORT"], 80),),
            mounts=(Mount("files", DATA), Mount(str(store.folder(name) / "settings"), "/etc/sample", read_only=True)),
        )  # fmt: skip
        return ServiceSet((web,), (Network("default"),))

    def versions(self) -> list[str]:
        return ["1.0", "2.0"]

    def images(self, version: str) -> tuple[Image, ...]:
        return (Image(f"sample:{version}", "Sample", version),)

    def version_of(self, env: Mapping[str, str]) -> str:
        return env["SAMPLE_VERSION"]


class FakeEngine(Engine):
    kind = "fake"

    def __init__(self, root: Path) -> None:
        super().__init__()
        self.root = root
        self.running: dict[str, set[str]] = {}

    def inside(self, name: str, service: str, path: str) -> Path:
        """Where `path` of the service is on this machine."""
        return self.root / name / service / PurePosixPath(path).relative_to("/")

    def _services(self, name: str, asked: tuple[str, ...] = ()) -> tuple[str, ...]:
        has = frameworks.of(name).manifest.services
        missing = [service for service in asked if service not in has]
        if missing:
            raise JobError(f"{name} has no service {', '.join(missing)}: it has {', '.join(has)}")
        return asked or has

    # ------------------------------------------------------------ definition

    def prepare_images(self, job: Job, images: tuple[Image, ...]) -> None:
        job.step(f"Using {', '.join(str(image) for image in images)}")

    def apply(self, job: Job, name: str, pull: bool = False) -> None:
        for service in self._services(name):
            self.inside(name, service, "/").mkdir(parents=True, exist_ok=True)
        # store.exists() knows an instance by the file of one of the two built-in engines
        (store.folder(name) / "docker-compose.yml").write_text("services: {}\n")

    def remove_leftovers(self, job: Job, name: str) -> None:
        shutil.rmtree(self.root / name, ignore_errors=True)

    # ------------------------------------------------------------ lifecycle

    def up(
        self,
        job: Job,
        name: str,
        *services: str,
        timeout: float = 600,
        orphans: bool = False,
        recreate: bool = True,
        ready: bool = False,
    ) -> None:
        self.running.setdefault(name, set()).update(self._services(name, services))

    def stop(self, job: Job, name: str, *services: str, timeout: float = 300, checked: bool = True) -> None:
        self.running.setdefault(name, set()).difference_update(self._services(name, services))

    def restart(self, job: Job, name: str, service: str, timeout: float = 300) -> None:
        self._services(name, (service,))

    def remove(self, job: Job, name: str, timeout: float = 600, checked: bool = True) -> None:
        self.running.pop(name, None)
        shutil.rmtree(self.root / name, ignore_errors=True)

    def take_down(self, job: Job, name: str) -> None:
        self.running.pop(name, None)

    # ------------------------------------------------------------ commands

    def exec_cmd(self, name: str, service: str, *args: str, stdin: bool = False) -> list[str]:
        self._services(name, (service,))
        if service not in self.running.get(name, ()):
            raise JobError(f"{service} of {name} is not running")
        return ["env", "-C", str(self.inside(name, service, "/")), *args]

    def run_cmd(
        self,
        name: str,
        service: str,
        *args: str,
        entrypoint: str | None = None,
        user: str | None = None,
        capabilities: tuple[str, ...] = (),
    ) -> list[str]:
        self._services(name, (service,))
        command = (entrypoint, *args) if entrypoint else args
        return ["env", "-C", str(self.inside(name, service, "/")), *command]

    def copy_out_cmd(self, name: str, service: str, path: str) -> list[str]:
        self._services(name, (service,))
        folder = self.inside(name, service, path)
        return ["tar", "-C", str(folder.parent), "-cf", "-", folder.name]

    def logs_cmd(
        self,
        name: str,
        service: str,
        tail: int,
        follow: bool = False,
        since: str | None = None,
        until: str | None = None,
    ) -> list[str]:
        self._services(name, (service,))
        return ["tail", "-n", str(tail), str(self.inside(name, service, "/log"))]

    def terminal(self) -> Terminal:
        raise NotImplementedError

    # ------------------------------------------------------------ facts

    def host(self, env: Mapping[str, str], service: str) -> str:
        return "127.0.0.1"

    def observe(self, names: list[str]) -> dict[str, Observation]:
        return {name: Observation(services=frozenset(self.running.get(name, ()))) for name in names}


class FakeExposure:
    """An exposure without a connector: every instance has a fixed address."""

    listen_host, https, client_ip_header = "127.0.0.1", False, None

    def __init__(self) -> None:
        self.exposed: set[str] = set()

    def panel_env(self) -> dict[str, str]:
        return {}

    def instance_ports(self) -> dict[str, int]:
        return {}

    def ensure(self, target: Any) -> None:
        self.exposed.add(target.name)

    def remove(self, target: Any) -> None:
        self.exposed.discard(target.name)

    def address(self, target: Any) -> str:
        return f"https://{target.name}.example.com"


def make_sample(name: str, engine: FakeEngine, port: int, **env: Any) -> None:
    """An instance of the sample as its creation would leave it: its folder, its .env and its service, running."""
    folder = store.folder(name)
    folder.mkdir(parents=True)
    store.write_env(
        name,
        {
            "FRAMEWORK": "sample",
            "ENGINE": "fake",
            "SAMPLE_VERSION": "1.0",
            "SAMPLE_PORT": port + 1,
            "GATEWAY_PORT": port,
            "GIT_BRANCH": "",
            "AUTO_UPDATE": "false",
            "AUTO_UPGRADE": "false",
            "AUTO_PAUSE": "true",
            "DELETE_AFTER_DAYS": 3,
            "CREATED_AT": 1_800_000_000,
            "CREATED_BY": "admin1",
            "INSTANCE_ID": f"{port:032x}",
            "STAGE": "development",
            **env,
        },
    )
    job = Job(name, "Create", "create", "tests")
    engine.apply(job, name)
    engine.up(job, name)
    data = engine.inside(name, "web", DATA)
    data.mkdir(parents=True)
    (data / "note.txt").write_text(f"the data of {name}")
    engine.inside(name, "web", "/log").write_text("2026-01-01T00:00:00Z started\n")


def sample(config: Any = settings) -> SampleFramework:
    return SampleFramework(config)
