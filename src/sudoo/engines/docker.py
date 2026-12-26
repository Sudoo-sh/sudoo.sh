"""The Docker engine: one Docker Compose project per instance (odoo-<name>), driven through the Docker socket.

Every instance created before engines existed runs here, and it stays the default. The commands are exactly those the
panel ran before the engine layer: `docker compose` with the instance's hardened compose file (store.compose,
instances/integrity.py), `docker exec` and `docker cp` in its containers, `docker logs` of its Odoo container.
"""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING, Any

from sudoo.core.shell import capture

from .base import Engine, Observation, TerminalStream

if TYPE_CHECKING:
    from collections.abc import Mapping

    from sudoo.core.jobs import Job
    from sudoo.frameworks.base import Image

RUN = ("run", "--rm", "--no-deps", "-T")  # `docker compose` command of a container that runs once
LOCAL = "127.0.0.1"  # Odoo is published on the server's 127.0.0.1 only (engines/compose.py)


def _compose(name: str, *args: str) -> list[str]:
    from sudoo.instances import store

    return store.compose(name, *args)


def _container(name: str, service: str) -> str:
    from sudoo.instances import store

    return store.container(name, service)


class DockerTerminal:
    """The web shell's processes through the Docker Engine API (webshell/docker_exec.py)."""

    async def check(self, plan: Any) -> None:
        from sudoo.webshell import docker_exec, policy

        policy.check_container(await docker_exec.inspect_container(plan.container), plan)

    async def create(
        self, plan: Any, argv: list[str], *, env: dict[str, str], workdir: str | None, cols: int, rows: int
    ) -> str:
        from sudoo.webshell import docker_exec

        return await docker_exec.create(
            plan.container, argv, user=plan.container_user, env=env, workdir=workdir, cols=cols, rows=rows
        )

    async def start(self, process_id: str) -> TerminalStream:
        from sudoo.webshell import docker_exec

        return await docker_exec.start(process_id)

    async def resize(self, process_id: str, cols: int, rows: int) -> None:
        from sudoo.webshell import docker_exec

        await docker_exec.resize(process_id, cols, rows)

    async def hang_up(self, target: str, session_id: str, user: str) -> None:
        from sudoo.webshell import docker_exec

        await docker_exec.hang_up(target, session_id, user)


_STATE = (
    '{{index .Config.Labels "com.docker.compose.service"}} {{.Id}} {{.State.Status}} {{.State.ExitCode}} '
    "{{if .State.Health}}{{.State.Health.Status}}{{end}}"
)


def _listed(*args: str) -> list[str]:
    """The lines `docker` writes. Raises JobError when it does not answer: no answer is not "there is none"."""
    from sudoo.core.jobs import JobError

    try:
        done = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=30, check=True)
    except (subprocess.SubprocessError, OSError) as error:
        raise JobError("the server did not answer in time") from error
    return done.stdout.splitlines()


class DockerEngine(Engine):
    kind = "docker"
    supports_seamless = True

    # ------------------------------------------------------------ definition

    def prepare_images(self, job: Job, images: tuple[Image, ...]) -> None:
        from sudoo.instances import operations

        operations._download_images(job, images)

    def apply(self, job: Job, name: str, pull: bool = False) -> None:
        from sudoo.instances import integrity

        integrity.apply(job, name, pull=pull) if pull else integrity.apply(job, name)

    def remove_leftovers(self, job: Job, name: str) -> None:
        from sudoo.instances import store

        label = f"label=com.docker.compose.project={store.project(name)}"
        containers = capture(["docker", "ps", "-aq", "--filter", label]).split()
        volumes = capture(["docker", "volume", "ls", "-q", "--filter", label]).split()
        if containers:
            job.run(["docker", "rm", "-f", *containers])
        if volumes:
            job.run(["docker", "volume", "rm", "-f", *volumes])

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
        flags = ["-d", *(() if recreate else ("--no-recreate",)), *(("--remove-orphans",) if orphans else ())]
        flags += ["--wait"] if ready else []
        job.run(_compose(name, "up", *flags, *services), timeout=timeout)

    def last_words(self, name: str, lines: int) -> dict[str, str]:
        from sudoo.instances import store

        label = f"label=com.docker.compose.project={store.project(name)}"
        containers = capture(["docker", "ps", "-aq", "--filter", label]).split()
        states = capture(["docker", "inspect", "--format", _STATE, *containers]) if containers else ""
        found = {}
        for service, container, status, code, *health in map(str.split, states.splitlines()):
            ended = status in ("exited", "dead") and code != "0"
            if ended or status == "restarting" or health == ["unhealthy"]:
                said = subprocess.run(  # what a program writes when it fails is on both outputs
                    ["docker", "logs", "--tail", str(lines), container],
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", timeout=30,
                )  # fmt: skip
                found[service] = said.stdout
        return found

    def stop(self, job: Job, name: str, *services: str, timeout: float = 300, checked: bool = True) -> None:
        command = _compose(name, "stop", *services)
        if checked:
            job.run(command, timeout=timeout)
        else:
            job.run_unchecked(command, timeout=timeout)

    def restart(self, job: Job, name: str, service: str, timeout: float = 300) -> None:
        job.run(_compose(name, "restart", service), timeout=timeout)

    def remove(self, job: Job, name: str, timeout: float = 600, checked: bool = True) -> None:
        command = _compose(name, "down", "-v", "--remove-orphans")
        if checked:
            job.run(command, timeout=timeout)
        else:
            job.run_unchecked(command, timeout=timeout)

    def take_down(self, job: Job, name: str) -> None:
        job.run(_compose(name, "down", "--remove-orphans"), timeout=900)

    def networks_differ(self, name: str) -> bool:
        from sudoo.instances import integrity, store

        wanted = integrity.render(name, integrity.inputs(name))["networks"]
        there = dict(line.split() for line in _listed("network", "ls", "--format", "{{.Name}} {{.Internal}}"))
        for key, one in wanted.items():
            is_closed = there.get(f"{store.project(name)}_{key}")
            if is_closed is not None and (is_closed == "true") != bool((one or {}).get("internal")):
                return True
        return False

    def runs(self, name: str) -> bool:
        from sudoo.instances import store

        return bool(_listed("ps", "-q", "--filter", f"label=com.docker.compose.project={store.project(name)}"))

    def services_running(self, name: str) -> frozenset[str]:
        from sudoo.instances import store

        return frozenset(
            _listed(
                "ps", "--filter", f"label=com.docker.compose.project={store.project(name)}",
                "--filter", "label=com.docker.compose.oneoff=False",
                "--format", '{{.Label "com.docker.compose.service"}}',
            )
        )  # fmt: skip

    # ------------------------------------------------------------ commands

    def exec_cmd(self, name: str, service: str, *args: str, stdin: bool = False) -> list[str]:
        return ["docker", "exec", *(("-i",) if stdin else ()), _container(name, service), *args]

    def run_cmd(
        self,
        name: str,
        service: str,
        *args: str,
        entrypoint: str | None = None,
        user: str | None = None,
        capabilities: tuple[str, ...] = (),
    ) -> list[str]:
        options = [
            *(("--user", user) if user else ()),
            *(option for capability in capabilities for option in ("--cap-add", capability)),
            *(("--entrypoint", entrypoint) if entrypoint else ()),
        ]
        return _compose(name, *RUN, *options, service, *args)

    def copy_out_cmd(self, name: str, service: str, path: str) -> list[str]:
        # docker cp also works while the container is stopped; "-" writes the folder as a tar stream
        return ["docker", "cp", f"{_container(name, service)}:{path}", "-"]

    def logs_cmd(
        self,
        name: str,
        service: str,
        tail: int,
        follow: bool = False,
        since: str | None = None,
        until: str | None = None,
    ) -> list[str]:
        cmd = ["docker", "logs", "--timestamps"]
        if since:
            cmd += ["--since", since]
        else:
            cmd += ["--tail", str(tail)]
        if until:
            cmd += ["--until", until]
        if follow:
            cmd.append("--follow")
        return [*cmd, _container(name, service)]

    def terminal(self) -> DockerTerminal:
        return DockerTerminal()

    # ------------------------------------------------------------ facts

    def host(self, env: Mapping[str, str], service: str) -> str:
        return LOCAL

    def observe(self, names: list[str]) -> dict[str, Observation]:
        """{}: the monitor measures Docker instances itself, from one continuous `docker stats` stream that also
        gives the panel's own containers (instances/monitor.py)."""
        return {}

    # ------------------------------------------------------------ seamless updates

    def start_candidate(
        self, job: Job, name: str, ports: Mapping[str, int], environment: Mapping[str, str] | None = None
    ) -> None:
        self.write_candidate(name, ports, environment)
        job.run(_candidate_compose(name, "up", "-d"), timeout=900)

    def write_candidate(
        self, name: str, ports: Mapping[str, int], environment: Mapping[str, str] | None = None
    ) -> None:
        from sudoo.instances import integrity, odoo, store

        kept = integrity.record(name)
        if kept is None:
            raise RuntimeError("the instance has no configuration applied by the panel yet")
        spec = odoo.candidate_spec(
            name, kept["spec"], odoo_port=ports["odoo"], websocket_port=ports.get("websocket"), environment=environment
        )
        path = store.folder(name) / CANDIDATE_COMPOSE
        path.write_text(odoo.compose_text(spec))
        path.chmod(0o600)  # the database password, as in the instance's own file

    def candidate_run_cmd(self, name: str, service: str, *args: str) -> list[str]:
        return _candidate_compose(name, *RUN, service, *args)

    def remove_candidate(self, job: Job, name: str, checked: bool = False) -> None:
        from sudoo.instances import store

        path = store.folder(name) / CANDIDATE_COMPOSE
        label = f"label=com.docker.compose.project={store.candidate_project(name)}"
        containers = capture(["docker", "ps", "-aq", "--filter", label]).split()
        if containers:  # never `compose down`: the networks and the volume are the instance's own
            command = ["docker", "rm", "-f", *containers]
            if checked:
                job.run(command, timeout=300)
            else:
                job.run_unchecked(command, timeout=300)
        path.unlink(missing_ok=True)

    def candidate_exec_cmd(self, name: str, service: str, *args: str, stdin: bool = False) -> list[str]:
        return ["docker", "exec", *(("-i",) if stdin else ()), _candidate_container(name, service), *args]

    def candidate_logs_cmd(self, name: str, service: str) -> list[str]:
        return ["docker", "logs", _candidate_container(name, service)]

    def candidate_running(self, name: str, service: str) -> bool:
        return capture(["docker", "inspect", "-f", "{{.State.Running}}", _candidate_container(name, service)]) == "true"


CANDIDATE_COMPOSE = "docker-compose.next.yml"


def _candidate_container(name: str, service: str) -> str:
    from sudoo.instances import store

    return f"{store.candidate_project(name)}-{service}-1"


def _candidate_compose(name: str, *args: str) -> list[str]:
    from sudoo.instances import store

    path = store.folder(name)
    return [
        "docker", "compose", "--project-directory", str(path), "-f", str(path / CANDIDATE_COMPOSE),
        "-p", store.candidate_project(name), "--env-file", "/dev/null", *args,
    ]  # fmt: skip
