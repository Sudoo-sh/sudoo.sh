"""What a framework says about the application an instance runs. An engine (engines/base.py) says where it runs and
knows nothing about the application; a framework knows nothing about Docker or Kubernetes.

For now a framework is its manifest and the versions it offers. The hooks for installing, updating, backing up and
signing in (docs/FRAMEWORKS.md, section 5) are added by the changes that move the code behind them, so that every
method here has a caller and a test.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar

from sudoo.config import Settings
from sudoo.core.build_reasons import info, reason
from sudoo.core.jobs import JobError

from .copies import SafeCopy
from .data import Backup, Restore
from .importing import Incoming, Missing, Versions
from .update import Installation, Needs, NewCode, Read, Step

if TYPE_CHECKING:
    from sudoo.core.jobs import Job
    from sudoo.engines.kubernetes.layout import ClusterLayout

CAPABILITIES = frozenset(
    {
        "editions", "enterprise_sources", "modules", "tests", "upgrades", "seamless_relay", "staging_neutralise",
        "python_requirements", "starter_data", "import", "connect_as", "profiler", "mail_catcher", "odoosh_tools",
        "push_updates", "repository_app",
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
class ServerProblem:
    """Why this server cannot make an instance now, or not build new code for one."""

    code: str  # the web app has its own words for it: "server_version", "build_tool", "memory", "disk"
    text: str  # as people read it, with what helps
    needed: int = 0  # in bytes, for "memory" and "disk"
    free: int = 0
    wait: float = 0  # the seconds an update that nobody asked for waits until this is over, before it fails with it
    setting: str = ""  # the one that says how much is needed, for "memory" and "disk"


GB = 1024**3


class NoRoom(JobError):
    """New code cannot be built now, for a `problem` of the server ("memory" or "disk") and not of the code."""

    def __init__(self, problem: ServerProblem) -> None:
        sizes = {"needed": f"{problem.needed / GB:.1f} GB", "free": f"{problem.free / GB:.1f} GB"}
        said = reason(f"{problem.code}_short", **sizes, setting=problem.setting)
        super().__init__("the new code cannot be built now", hint=problem.text, info=info(said))
        self.problem = problem


@dataclass(frozen=True, slots=True)
class RepositoryApp:
    """The app a repository holds, as its code says (Framework.repository_app)."""

    name: str
    supports: tuple[str, ...] = ()  # the versions it says it works with, oldest first; () when it does not say
    requires: tuple[str, ...] = ()  # the other apps it needs, by name


Heads = tuple[dict[str, str], str | None, str | None]
"""What reading a repository's branches says: each with its commit, the default branch, and why it could not be read."""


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
    """How a service says it is ready: `command` succeeds in it. Failures in the first `start_seconds` do not count;
    during them it is asked every `starting_every` seconds until it succeeds, 0: as often as the engine does by itself.
    """

    command: tuple[str, ...]
    start_seconds: int = 30
    starting_every: int = 0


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
class ServiceRules:
    """The most a service may ever be given. Written apart from `Framework.services`, which says what it is given now,
    so a mistake there is refused instead of started (engines/compose.py check)."""

    name: str
    title: str  # as people read it, in a sentence: "the database server"
    image: str  # the .env key of its image, pinned by digest; services that run the same image name the same key
    capabilities: tuple[str, ...] = ()
    published: bool = False  # whether the gateway may reach it, on 127.0.0.1
    command: tuple[str, ...] = ()  # a pattern for each word of the only command it may be given; (): none
    entrypoint: tuple[str, ...] = ()  # likewise, and
    health: tuple[str, ...] = ()  # the command that says it is ready
    optional: bool = False  # an instance may be without it, as the settings say


@dataclass(frozen=True, slots=True)
class Shell:
    """Something people may open in a running instance (webshell/policy.py, which has the rules)."""

    target: str  # "shell": a terminal; "console": the application's own; "database": its database
    service: str
    user: str  # who it runs as there; never root
    command: tuple[str, ...] = ()  # (): the terminal, which the panel starts itself
    folder: str = "/"  # where it starts, shown as ~
    help: tuple[tuple[str, str], ...] = ()  # commands worth knowing in the terminal, and what each does
    database_help: tuple[tuple[str, str], ...] = ()  # the same, listed only to people who may open "database" too


@dataclass(frozen=True, slots=True)
class Manifest:
    id: str  # the entry point's name, and the FRAMEWORK key of its instances
    name: str  # as people read it: what they choose for a new instance
    services: tuple[str, ...]  # what an instance is made of; the first is the one visitors reach
    editions: tuple[str, ...] = ()  # () when there is only one
    logs: tuple[str, ...] = ()
    """The services whose output people may read, the one they look at first in front. An instance may be without one."""
    capabilities: frozenset[str] = frozenset()
    runs_on: str = ""
    """What `name` is an application of, when that is something else: ERPNext runs on Frappe."""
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
    inputs: ClassVar[tuple[str, ...]] = ()
    """The .env keys that shape an instance's containers. They come from the panel's record once there is one, so
    editing .env by hand changes none of them (instances/integrity.py)."""
    late_inputs: ClassVar[tuple[str, ...]] = ()
    """Those of `inputs` that may get their value after the instance was made."""
    built_image: ClassVar[str] = ""
    """Which of `inputs` names an image built on this server, for this instance's code: no registry has it, so it is
    neither downloaded nor among `images`."""
    data_services: ClassVar[tuple[str, ...]] = ()
    """What holds an instance's data and runs none of the application's code."""
    copying_key: ClassVar[str] = ""
    """The .env key that marks a copy of another instance that is not safe yet (copies.py): nothing starts it. When it is
    one of `inputs`, `services` also gives the copy no network with a way out, and nothing but `data_services` runs."""
    port_key: ClassVar[str] = ""
    """The .env key of the port on 127.0.0.1 the gateway sends visitors to. The panel reserves it before a creation."""
    disk_folders: ClassVar[Mapping[str, tuple[str, str]]] = {}
    """Where an instance keeps its data: "db" and "files", each with a service and a folder in it, to measure."""
    health_signals: ClassVar[frozenset[str]] = frozenset(
        {"backups", "errors", "response_time", "growth", "certificate", "updates"}
    )
    """Which signals of the health score (projects/health.py SIGNALS) an instance can have. The others are no part of its
    score: not measured, not shown, not among what to fix. These are the ones the panel measures for any application."""
    config_file: ClassVar[str] = ""
    """The application's configuration file in the instance's folder, protected and put back like the Compose file."""
    settings_prefix: ClassVar[str] = ""
    """How the panel's settings for this framework begin. While it is switched off and nothing runs it, only `switch` of
    them is shown."""
    switch: ClassVar[str] = ""
    """The setting that offers it for new instances; "": it always is."""
    own_settings: ClassVar[tuple[str, ...]] = ()
    """More settings that are for this framework only, whose names do not begin alike."""
    owner_input: ClassVar[str] = ""
    """Which of `inputs` holds the "uid:gid" the configuration file belongs to, so that only the application reads it."""

    def __init__(self, config: Settings) -> None:
        self.settings = config

    shells: tuple[Shell, ...] = ()

    def supports(self, capability: str) -> bool:
        if capability not in CAPABILITIES:
            raise ValueError(f"unknown capability {capability!r}")
        return capability in self.manifest.capabilities

    def offered(self) -> bool:
        """Whether new instances can be made with it. An installed framework that is not offered only runs what it has."""
        return True

    def needed(self) -> bool:
        """Whether something other than an instance still needs it while it is switched off (a project, for one)."""
        return False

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

    def memory(self, stage: str) -> int | None:
        """The most bytes the services of an instance of `stage` may take together; None when the panel's own limits
        for a stage, project and branch say it (instances/resources.py)."""
        return None

    def needs(self, source: str, paths: Iterable[str], read: Read) -> Needs:
        """What a change to `paths` of `source` (a repository, by the name the framework gives it) needs."""
        raise NotImplementedError(f"the framework {self.manifest.id} does not say what a change needs yet")

    def backup(self, name: str, stamp: str) -> Backup:
        """How instance `name` writes a backup of itself; `stamp`: the time in the backup's name."""
        raise NotImplementedError(f"the framework {self.manifest.id} does not describe its backups yet")

    @property
    def rules(self) -> tuple[ServiceRules, ...]:
        """The most each service of an instance may be given; the main one first. Always the same, whatever the
        instance or the settings."""
        return ()

    def folder_allowed(self, name: str, source: str, target: str, kept: Mapping[str, str] | None) -> bool:
        """Whether folder `source` of the server, which is not in the instance's own folder, may be mounted at
        `target`. `kept`: the inputs of the panel's record, None before the first."""
        return False

    def prepare_inputs(self, name: str) -> None:  # noqa: B027 - most need nothing
        """Before the inputs are read: reserve what the current settings need (a port, say)."""

    def complete_inputs(
        self,
        name: str,
        values: Mapping[str, str],
        kept: Mapping[str, str] | None,
        env: Mapping[str, str],
        refresh: bool,
    ) -> dict[str, str]:
        """The inputs to apply: `values` with what is missing. `kept`: the inputs of the panel's record, None before
        the first; `refresh`: the images may have changed."""
        return dict(values)

    def applied(self, name: str, spec: Mapping[str, Any]) -> None:  # noqa: B027 - most need nothing
        """The Compose document `spec` is about to be written: note in .env what the rest of the panel reads there."""

    def earlier_image(self, name: str, service: str, env: Mapping[str, str]) -> str | None:
        """The image (name and tag) `service` was made with, for an instance older than the panel's records."""
        return None

    def cluster_layout(self) -> ClusterLayout | None:
        """How the application runs on the Kubernetes engine; None when it does not."""
        return None

    # An application whose code is in an image built here (`built_image`): instances/built_code.py runs these.

    def offered_apps(self, version: str) -> list[dict[str, Any]]:
        """The apps a new instance of `version` can be made of without looking for them, each with its name, url,
        `required`, its newest `releases` and, without any, the `problem`."""
        return []

    def apps_problem(self, apps: Iterable[Mapping[str, str]], version: str) -> str | None:
        """Why an instance of `version` cannot be made of these apps, in a sentence, before anything is downloaded; None
        when nothing speaks against it. `apps`: as for `first_code`."""
        return f"{self.manifest.name} instances cannot be created from apps."

    def server_problem(self) -> ServerProblem | None:
        """Why this server cannot make a new instance now; None when nothing speaks against it. Asked before
        a creation, not for a copy: that one runs the code of the other."""
        return None

    def update_problem(self) -> ServerProblem | None:
        """Why this server has no room now to build new code for an instance: "memory" or "disk". A cheap look, asked
        every few seconds while an update waits (instances/deploy_queue.py)."""
        return None

    def first_code(self, job: Job, apps: Iterable[Mapping[str, str]], version: str) -> NewCode:
        """The code of a new instance, in an image built now. `apps`: what was chosen, each with a name, a url and a
        ref (a branch or tag); `values` of the answer is everything of the framework's own that .env gets."""
        raise NotImplementedError(f"the framework {self.manifest.id} does not build images")

    def prepare(self, config: Path) -> None:  # noqa: B027 - most need nothing
        """Write what a new instance needs in its config folder before anything starts: passwords, say."""

    def installation(self, env: Mapping[str, str], password: str) -> Installation:
        """How the data of a new instance is made; `password`: the administrator's."""
        raise NotImplementedError(f"the framework {self.manifest.id} does not build images")

    def admin_password(self, password: str) -> tuple[str, Step]:
        """The service that gives the administrator this password, and how; the password on its standard input only."""
        raise NotImplementedError(f"the framework {self.manifest.id} does not build images")

    def address(self, url: str) -> tuple[str, Step]:
        """The service that is told the instance's public address, for the links in its e-mails, and how."""
        raise NotImplementedError(f"the framework {self.manifest.id} does not build images")

    def new_code(self, job: Job, name: str, env: Mapping[str, str]) -> NewCode | None:
        """The newest code of the instance, in an image built now; None when it runs that already. The instance is
        not touched."""
        raise NotImplementedError(f"the framework {self.manifest.id} does not build images")

    def followed(self, env: Mapping[str, str]) -> list[dict[str, str]]:
        """The apps a push updates, as in `apps_of`; with the capability `push_updates` only."""
        return []

    def followable(self, env: Mapping[str, str]) -> list[str]:
        """The names of the apps people may choose to have updated by a push."""
        return []

    def choose_followed(self, env: Mapping[str, str], chosen: Mapping[str, bool]) -> dict[str, str]:
        """What .env gets for these choices (app: whether a push updates it); the other apps stay as they are. Raises
        JobError for an app that cannot be chosen."""
        raise JobError(f"no app of an instance of {self.manifest.name} is updated by a push")

    def pushed_target(self, env: Mapping[str, str], heads: Callable[[str, Sequence[str]], Heads]) -> str | None:
        """Which code a push would bring now (`target` of `pushed_code`), without building or downloading any; None when
        that is what the instance runs, or while a branch it follows cannot be read. `heads`: reads the branches of the
        repository at an address, with options for git that have to be passed on."""
        return None

    def pushed_code(
        self, job: Job, name: str, env: Mapping[str, str], wanted: Callable[[str], bool] = lambda target: True
    ) -> NewCode | None:
        """As `new_code`, with the newest code of the `followed` apps only. `wanted`: asked with its `target` before
        anything is built; when it says no, nothing is, and the answer is None."""
        raise NotImplementedError(f"the framework {self.manifest.id} is not updated by a push")

    def newer_releases(self, env: Mapping[str, str]) -> list[dict[str, Any]]:
        """The apps of an instance that are at a release, each with its name, its `ref`, the `releases` it can go to
        and, when they could not be read, the `problem`."""
        return []

    def releases_problem(self, env: Mapping[str, str], releases: Mapping[str, str]) -> str | None:
        """Why the apps of an instance cannot go to these releases (app: release), as people read it; None: they can.
        Asked before the job, without reading any repository."""
        return "The apps of this instance have no releases to choose from."

    def code_at(self, job: Job, env: Mapping[str, str], releases: Mapping[str, str]) -> NewCode | None:
        """The instance's code with these apps at these releases, built; None when it is what it has already."""
        raise NotImplementedError

    def same_code(self, env: Mapping[str, str]) -> NewCode:
        """The code the instance with this .env runs, for a copy of it: `values` as in `first_code`."""
        raise NotImplementedError(f"the framework {self.manifest.id} does not build images")

    def safe_copy(self, env: Mapping[str, str], stage: str, stamp: str, secrets: Mapping[str, str]) -> SafeCopy:
        """How a new instance takes the data of another without being able to act for it. `env`: the .env of the other
        one, `stage`: the new one's; `stamp`, `secrets`: as for `restore`."""
        raise NotImplementedError(f"the framework {self.manifest.id} does not make copies")

    # A project whose repository is one app, which the instances of its branches run (capability "repository_app").

    def repository_app(self, paths: Sequence[str], read: Read) -> RepositoryApp:
        """The one app at the root of a repository with these files; `read`: the text of one. Nothing of it is run.
        Raises JobError, for people, when it is none that can be used."""
        raise JobError(f"a project of {self.manifest.name} has no repository")

    def branch_problem(self, branch: str) -> str | None:
        """Why no instance can follow a branch with this name, as people read it; None: it can."""
        return None

    def branch_code(self, job: Job, env: Mapping[str, str], app: str, branch: str) -> NewCode | None:
        """The code of the instance with this .env, with its `app` at the newest commit of `branch` and everything else
        as it is, in an image built now; None when it runs exactly that."""
        raise NotImplementedError(f"the framework {self.manifest.id} does not run branches")

    def migration(self) -> tuple[str, Step]:
        """The service that migrates the data to new code, and how."""
        raise NotImplementedError(f"the framework {self.manifest.id} does not build images")

    def restore(self, name: str, stamp: str, secrets: Mapping[str, str]) -> Restore:
        """How instance `name` takes the backup of time `stamp` back; `secrets`: its secret files by name, empty when
        this server does not have them."""
        raise NotImplementedError(f"the framework {self.manifest.id} does not describe its backups yet")

    # Data made elsewhere, from the files of the application's own backup (importing.py): instances/site_import.py runs
    # these. A framework without them (`import_files` is empty) has an import of its own, or none.

    import_files: ClassVar[str] = ""
    """Which files are imported, in a sentence for whoever chose another."""

    def import_part(self, file_name: str) -> str | None:
        """Which part of a backup a file is, by its name; None when it is none."""
        return None

    def import_missing(self, files: Mapping[str, Path], stage: str) -> list[Missing]:
        """Look at the files of a backup (by their parts) without reading all of them, and say what it is
        without, for an instance of `stage`: people are asked whether to go on. Raises ImportProblem."""
        raise NotImplementedError(f"the framework {self.manifest.id} does not import files")

    def code_versions(self) -> tuple[str, Step, Callable[[str], dict[str, str | None]]]:
        """How an instance is asked for the versions of the apps in its code: the service, the command, and what reads
        its output."""
        raise NotImplementedError(f"the framework {self.manifest.id} does not import files")

    def incoming(self, files: Mapping[str, Path], folder: Path, versions: Versions, stage: str, stamp: str) -> Incoming:
        """Check all of the files and write them anew into `folder`, with the names `Restore.files` have. `versions`: what
        the instance's code has; `stage`: the instance's; `stamp`: as for `restore`. Raises ImportProblem."""
        raise NotImplementedError(f"the framework {self.manifest.id} does not import files")

    def put_back(self, stamp: str, secrets: Mapping[str, str]) -> SafeCopy:
        """How an instance gets its own backup back after an import: also its files and its configuration are as they
        were. `stamp`, `secrets`: as for `restore`."""
        raise NotImplementedError(f"the framework {self.manifest.id} does not import files")

    def answers(self, env: Mapping[str, str]) -> bool:
        """Whether the instance answers visitors now."""
        raise NotImplementedError(f"the framework {self.manifest.id} does not build images")

    # An instance that runs and answers nobody (instances/stall.py). None and False: it cannot be told.

    def progress(self, name: str) -> dict[str, Any] | None:
        """The module the application installs or updates now, which somebody may have started inside it: {"module",
        "number", "of", "since", "at" (the last sign of it in the log)}, times in seconds since 1970."""
        return None

    def database_works(self, name: str) -> bool:
        """Whether a query of the instance runs in its database now and does not wait for a lock."""
        return False

    def stall_cause(self, name: str) -> dict[str, Any] | None:
        """Why the instance hangs: {"kind": one of stall.KINDS, ...}. It changes nothing in the instance."""
        return None

    def stall_ways(self, cause: dict[str, Any] | None) -> tuple[str, ...]:
        """What `unblock` can do about that cause (stall.WAYS), the least first; none: it can only be restarted."""
        return ()

    def unblock(self, job: Job, name: str, way: str) -> None:
        """Get an instance that hangs to answer again, one of the ways `stall_ways` gave. It looks again first, and fails
        when the instance does something else by now."""
        raise NotImplementedError(f"the framework {self.manifest.id} has no way out of a hang")

    def install_modules(self, job: Job, name: str, modules: list[str]) -> None:
        """Install modules into the data of an instance that exists, with its visitors kept away meanwhile."""
        raise NotImplementedError(f"the framework {self.manifest.id} installs no modules")

    def install_refusal(self, name: str, modules: list[str]) -> str:
        """Why these modules cannot be installed there, for people; "" when they can."""
        return ""

    def installing(self, name: str) -> dict[str, Any] | None:
        """What `install_modules` installs now: {"modules": [...], "stopping": whether it was asked to stop,
        "backup": whether a backup is taken first, so that stopping puts everything back}."""
        return None

    def stop_installing(self, name: str) -> bool:
        """Ask the installation that runs to stop and to put the instance back; False when none runs."""
        return False

    def recover_installations(self) -> list[str]:
        """When the panel starts: a job that puts back each instance whose installation was cut off; their names."""
        return []

    def clean_up_images(self, envs: Iterable[Mapping[str, str]], busy: Callable[[], bool]) -> list[str]:
        """Remove the images built here that no instance needs; which those were. `envs`: the .env of every instance,
        and the code of the backups that are kept with it. `busy`: asked before each; while true, nothing is removed."""
        return []

    def name_with(self, apps: Iterable[str]) -> str:
        """What an instance with these apps (their names) is called."""
        return self.manifest.name

    def name_of(self, env: Mapping[str, str]) -> str:
        """What an instance is called, from its .env."""
        return self.name_with(app["name"] for app in self.apps_of(env))

    def apps_of(self, env: Mapping[str, str]) -> list[dict[str, str]]:
        """The apps an instance runs, each with its name, url, ref and commit; none where the code is a folder."""
        return []

    @abstractmethod
    def version_of(self, env: Mapping[str, str]) -> str:
        """The version an instance runs, from its .env."""

    def edition_of(self, env: Mapping[str, str]) -> str | None:
        """The edition an instance runs, from its .env; None for a framework without editions."""
        return None
