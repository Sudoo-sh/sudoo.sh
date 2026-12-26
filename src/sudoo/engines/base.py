"""What an engine does for the panel: run an instance's services, whatever they are. The framework of the instance names
them (frameworks/base.py Manifest.services: "odoo" and "db" for Odoo).

The panel's operations (instances/operations.py, backups.py, odoo.py, logs.py) describe an instance's life in steps
that do not depend on where it runs: start the database, run a command once in a new container of a service, run psql
in the database, stream a folder out, read a log. An engine turns each step into what its platform needs:

    lifecycle     up, stop, restart, remove (a job's step: they raise JobError when they fail)
    definition    prepare_images (before a new instance), apply (write or refresh what the platform runs),
                  remove_leftovers (of an earlier instance with the same name)
    commands      exec_cmd, run_cmd, copy_out_cmd, logs_cmd: argument lists run the way every
                  external command of the panel runs (core/shell.py, Job.run), never through a shell
    shell         terminal(): interactive processes with a terminal, for the web shell (webshell/)
    facts         host (where the gateway reaches a service), observe (running or not, CPU, memory)

Engines: "docker" (engines/docker.py, one Docker Compose project per instance through the Docker socket; the default
and every instance created before engines existed) and "kubernetes" (beta, engines/kubernetes/). An instance's engine
is the ENGINE key of its .env; absent means docker. Design: docs/KUBERNETES_ENGINE.md.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping

    from sudoo.config import Settings
    from sudoo.core.jobs import Job
    from sudoo.frameworks.base import Image
    from sudoo.topology.engines import Contributor


@dataclass(frozen=True, slots=True)
class Observation:
    """What an engine measured of one instance (instances/monitor.py)."""

    services: frozenset[str] = frozenset()  # those that run
    uptime: str = ""  # of the service visitors reach: a few words for people ("Up 3 hours"), "" when stopped
    cpu: float = 0.0  # percent of one core, all services together (as docker stats counts it)
    memory: int = 0  # bytes used by all services
    limit: int = 0  # bytes they may use together (0: unknown)
    started: float | None = None  # when the service visitors reach started (Unix time)


class TerminalError(Exception):
    """The platform refused or failed a terminal call; `status` is its HTTP status (0: not reachable, 404: the
    service does not run)."""

    def __init__(self, message: str, status: int = 0) -> None:
        super().__init__(message)
        self.status = status


class TerminalStream(Protocol):
    """The terminal of a started process: what it shows and what is typed into it."""

    async def read(self) -> bytes:
        """The next output (b"" when the process ended)."""
        ...

    async def write(self, data: bytes) -> None: ...

    def close(self) -> None: ...


class Terminal(Protocol):
    """Interactive processes with a terminal in an instance's service (the web shell, webshell/sessions.py). `plan`
    is a webshell.policy.Plan: the instance, its service, the container or pod reached and the user."""

    async def check(self, plan: Any) -> None:
        """Raise policy.Refused unless what `plan` reaches is exactly that instance's running service, and nothing
        that would make a shell in it a shell on the server; TerminalError when the platform cannot tell."""

    async def create(
        self, plan: Any, argv: list[str], *, env: dict[str, str], workdir: str | None, cols: int, rows: int
    ) -> str:
        """Prepare the process; an id for start() and resize()."""
        ...

    async def start(self, process_id: str) -> TerminalStream: ...

    async def resize(self, process_id: str, cols: int, rows: int) -> None: ...

    async def hang_up(self, target: str, session_id: str, user: str) -> None:
        """End every process of the session (marked SUDOO_SHELL=<session id>) in `target` (a plan's container).
        Never raises."""


class Engine(ABC):
    """One way of running instances. Instances of every engine share the panel's files and state; only the
    platform underneath differs."""

    kind: ClassVar[str]
    supports_seamless: ClassVar[bool] = False
    """Whether code-only updates can switch visitors to a candidate beside the running Odoo (instances/seamless.py);
    False: they restart Odoo, as every update did before."""

    def __init__(self, config: Settings | None = None) -> None:  # noqa: B027 - nothing to keep
        """An engine is a plugin (the entry points of sudoo.engines), so it is given the settings; the built-in ones
        read the live settings where they need them."""

    # ------------------------------------------------------------ definition

    def check_access(self) -> None:  # noqa: B027 - not abstract: Docker has nothing to ask
        """Raise JobError when the panel cannot reach the platform now: asked before something is taken apart to be
        put there (operations.change_engine)."""

    @abstractmethod
    def prepare_images(self, job: Job, images: tuple[Image, ...]) -> None:
        """Before a new instance: make its images available, the application's own first (a step of the job)."""

    @abstractmethod
    def apply(self, job: Job, name: str, pull: bool = False) -> None:
        """Write or refresh what the platform runs for the instance from its files (.env, odoo.conf, add-ons), and
        put back what was changed by hand. `pull`: take the newest copies of its images."""

    @abstractmethod
    def remove_leftovers(self, job: Job, name: str) -> None:
        """Remove what an earlier instance with the same name left on the platform, so nothing old is reused."""

    # ------------------------------------------------------------ lifecycle

    @abstractmethod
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
        """Start `services` (all when none). `orphans`: also remove what no longer belongs to the instance;
        `recreate`: replace what runs with an older definition (else keep it running as it is); `ready`: come back once
        each of them says it is ready, for services that have such a check."""

    def last_words(self, name: str, lines: int) -> dict[str, str]:
        """The last `lines` lines of each service that ended with an error or does not answer, by its name: why a
        start failed. {}: this engine cannot say."""
        return {}

    @abstractmethod
    def stop(self, job: Job, name: str, *services: str, timeout: float = 300, checked: bool = True) -> None:
        """Stop `services` (all when none), keeping their data. Unchecked: a failure is only logged."""

    @abstractmethod
    def restart(self, job: Job, name: str, service: str, timeout: float = 300) -> None:
        """Restart one running service."""

    @abstractmethod
    def remove(self, job: Job, name: str, timeout: float = 600, checked: bool = True) -> None:
        """Remove everything the instance runs, its data included (its folder stays: the caller removes it)."""

    def take_down(self, job: Job, name: str) -> None:
        """Stop the instance and remove its services and networks, but not its data: the next start makes them as
        they are described then."""
        raise NotImplementedError(f"the {self.kind} engine cannot take an instance down and keep its data")

    def networks_differ(self, name: str) -> bool:
        """Whether a network the instance has is open where it has to be closed (Network.internal), or the other way.
        Raises JobError when that cannot be told."""
        return False

    def runs(self, name: str) -> bool:
        """Whether anything of the instance runs now. Raises JobError when that cannot be told."""
        return bool(self.services_running(name))

    def services_running(self, name: str) -> frozenset[str]:
        """The services of the instance that run now, without commands that run once beside them. Raises JobError when
        that cannot be told."""
        seen = self.observe([name])
        return frozenset(seen[name].services) if name in seen else frozenset()

    # ------------------------------------------------------------ commands

    @abstractmethod
    def exec_cmd(self, name: str, service: str, *args: str, stdin: bool = False) -> list[str]:
        """Command that runs `args` inside the running `service`; `stdin`: what the command is given goes in."""

    @abstractmethod
    def run_cmd(
        self,
        name: str,
        service: str,
        *args: str,
        entrypoint: str | None = None,
        user: str | None = None,
        capabilities: tuple[str, ...] = (),
    ) -> list[str]:
        """Command that runs `args` once in a new container of `service`, beside the running one and with the same
        configuration, code and files; it also works while the service is stopped. Its standard input goes to the
        command. `entrypoint` replaces the image's own; `user` and `capabilities` (Linux capabilities added to those
        the service has) are for work the service's own user may not do. An engine whose one-off containers can do
        that work already ignores both."""

    def script_cmd(self, name: str, service: str, script: str, *args: str) -> list[str]:
        """run_cmd for the shell `script` (`args` from $0); its standard input goes to the script."""
        return self.run_cmd(name, service, "-c", script, *args, entrypoint="sh")

    def pip_cmd(self, name: str, service: str, script: str, *args: str) -> list[str]:
        """script_cmd for a script that downloads Python libraries, where that needs another command."""
        return self.script_cmd(name, service, script, *args)

    switches_with_code = False  # an installed set of Python libraries is used from next_libraries(), with the code

    def next_libraries(self, name: str, key: str) -> None:
        """Use the installed set `key` of Python libraries when the instance's code is next brought in."""
        raise NotImplementedError(f"the {self.kind} engine switches Python libraries at once")

    def can_download(self) -> bool:
        """Whether pip_cmd can reach a package index at all."""
        return True

    @abstractmethod
    def copy_out_cmd(self, name: str, service: str, path: str) -> list[str]:
        """Command that writes the folder `path` of `service` to its standard output as a tar stream whose
        entries start with the folder's own name; it also works while the service is stopped."""

    @abstractmethod
    def logs_cmd(
        self,
        name: str,
        service: str,
        tail: int,
        follow: bool = False,
        since: str | None = None,
        until: str | None = None,
    ) -> list[str]:
        """Command that prints the log of `service`, each line after its RFC 3339 time stamp: the last `tail` lines (all those
        after `since` when given; before `until`), then new ones when `follow`."""

    @abstractmethod
    def terminal(self) -> Terminal:
        """Interactive processes in the instance's services, for the web shell."""

    # ------------------------------------------------------------ facts

    @abstractmethod
    def host(self, env: Mapping[str, str], service: str) -> str:
        """The address the gateway reaches `service` on, with the ports in the instance's .env."""

    @abstractmethod
    def observe(self, names: list[str]) -> dict[str, Observation]:
        """Figures of these instances of this engine, measured now ({} when the monitor measures them itself)."""

    def topology(self) -> Contributor | None:
        """What the engine adds to the topology of its instances (topology/engines.py); None: nothing."""
        return None

    # ------------------------------------------------------------ seamless updates (supports_seamless)

    def start_candidate(
        self, job: Job, name: str, ports: Mapping[str, int], environment: Mapping[str, str] | None = None
    ) -> None:
        """Start the instance's candidate: its Odoo with the code of addons.next/ and config.next/, on `ports`
        ({"odoo": ..., "websocket": ...}), beside the running Odoo, with `environment` added to its variables (the
        new code's Python requirements, used by the candidate only)."""
        raise NotImplementedError(f"the {self.kind} engine has no seamless updates")

    def write_candidate(
        self, name: str, ports: Mapping[str, int], environment: Mapping[str, str] | None = None
    ) -> None:
        """Write the candidate's definition without starting it (an upgrade's rehearsal runs one-off commands of it,
        candidate_run_cmd)."""
        raise NotImplementedError(f"the {self.kind} engine has no seamless updates")

    def candidate_run_cmd(self, name: str, service: str, *args: str) -> list[str]:
        """run_cmd with the candidate's code, configuration and Python requirements (write_candidate first)."""
        raise NotImplementedError(f"the {self.kind} engine has no seamless updates")

    def remove_candidate(self, job: Job, name: str, checked: bool = False) -> None:
        """Stop and remove the candidate (nothing when there is none)."""
        raise NotImplementedError(f"the {self.kind} engine has no seamless updates")

    def candidate_exec_cmd(self, name: str, service: str, *args: str, stdin: bool = False) -> list[str]:
        """Command that runs `args` inside the candidate's running `service`."""
        raise NotImplementedError(f"the {self.kind} engine has no seamless updates")

    def candidate_logs_cmd(self, name: str, service: str) -> list[str]:
        """Command that prints the whole log of the candidate's `service`."""
        raise NotImplementedError(f"the {self.kind} engine has no seamless updates")

    def candidate_running(self, name: str, service: str) -> bool:
        """Whether the candidate's `service` runs now."""
        return False
