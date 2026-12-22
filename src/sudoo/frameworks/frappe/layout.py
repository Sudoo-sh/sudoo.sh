"""The services of an instance as data, and the Compose file made from them.

One instance is one site with its own database. The names are the panel's own: a service is named after what it does, and
the project and the containers follow the engine's pattern (`project`). The images and the commands inside them are the official ones
(github.com/frappe/frappe_docker, MIT licence); this description and the Compose file made from it are not taken from
there, apart from the MariaDB options and the configuration keys that Frappe needs to be given.

Only `proxy` has a published port, on 127.0.0.1, for the panel's gateway. The database's root password is a random one in
a file only the panel can read (`write_secrets`); it is in neither the Compose file nor the .env, and Compose refuses to
start without the file. Frappe's own commands ask for it on their standard input.
"""

from __future__ import annotations

import os
import secrets
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml

from sudoo.config import FRAPPE_SERVICES, STAGES, Settings, memory_bytes
from sudoo.instances import store

from .manifest import SITE

Role = Literal["web", "database", "worker", "support"]

BENCH = "/home/frappe/frappe-bench"
PORT = "FRAPPE_PORT"
"""The key of the instance's .env with the port of `proxy` on 127.0.0.1, one of the panel's own allocation."""

ROOT_PASSWORD = "db-root-password"
"""The file in the instance's config folder with the database's root password; `new-site` and a restore need it."""

SECRETS = (ROOT_PASSWORD,)


@dataclass(frozen=True, slots=True)
class Service:
    name: str
    role: Role
    image: str
    memory: str  # the most it may use, in Docker units
    cpu: float
    command: tuple[str, ...] = ()
    entrypoint: tuple[str, ...] = ()
    environment: Mapping[str, str] = field(default_factory=dict)  # as the container gets it
    secrets: Mapping[str, str] = field(default_factory=dict)  # variable that names the file: one of SECRETS
    ports: tuple[int, ...] = ()  # it listens on these, inside the instance's network only
    published: Mapping[int, str] = field(default_factory=dict)  # port it listens on: .env key of its port on 127.0.0.1
    volumes: Mapping[str, str] = field(default_factory=dict)  # volume: folder in the container
    capabilities: tuple[str, ...] = ()  # Linux capabilities it keeps; every other one is dropped
    health: tuple[str, ...] = ()  # a command that says it is ready
    health_start_seconds: int = 30
    after: tuple[str, ...] = ()  # started once these are ready (or, for one that runs once, have ended well)
    once: bool = False  # does its work and ends
    stop_signal: str = ""
    stop_seconds: int = 10


@dataclass(frozen=True, slots=True)
class Layout:
    services: tuple[Service, ...]  # in the order they start
    outgoing: bool = True  # False: nothing in the instance reaches another network

    def __getitem__(self, name: str) -> Service:
        return next(service for service in self.services if service.name == name)

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(service.name for service in self.services)

    @property
    def volumes(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(volume for service in self.services for volume in service.volumes))

    @property
    def memory(self) -> int:
        """The most all lasting services may use together, in bytes. What runs once ends before the rest starts."""
        return sum(memory_bytes(service.memory) for service in self.services if not service.once)


def layout(settings: Settings, stage: str, image: str, *, outgoing: bool | None = None) -> Layout:
    """The services of an instance of `stage` that runs `image`. `outgoing`: whether it may reach other networks;
    None: as the settings say, which is no for staging."""
    if stage not in STAGES:
        raise ValueError(f"not a stage: {stage}")

    def sized(name: str) -> Any:
        return getattr(settings, f"frappe_{name}_{stage}")

    memory: dict[str, str] = settings.frappe_memory_limits(stage)
    cpu: float = sized("cpu")
    if outgoing is None:
        outgoing = stage != "staging" or settings.frappe_staging_outgoing

    def cache(name: str, evict: str, keep: bool) -> Service:
        most = memory_bytes(memory[name]) * 3 // 4
        return Service(
            name, "support", settings.frappe_cache_image, memory[name], cpu,
            command=(
                "--save", "60 1" if keep else "", "--appendonly", "no",
                "--maxmemory", str(most), "--maxmemory-policy", evict,
            ),
            ports=(6379,),
            volumes={"queue-data": "/data"} if keep else {},
            capabilities=("CHOWN", "SETGID", "SETUID"),
            health=("redis-cli", "ping"),
        )  # fmt: skip

    def bench(name: str, role: Role, command: tuple[str, ...], **more: Any) -> Service:
        return Service(
            name, role, image, memory[name], cpu, command=command,
            volumes={"sites": f"{BENCH}/sites", "logs": f"{BENCH}/logs"}, **{"after": ("setup",), **more},
        )  # fmt: skip

    services = [
        Service(
            "db", "database", settings.frappe_database_image, memory["db"], cpu,
            command=(
                "--character-set-server=utf8mb4",
                "--collation-server=utf8mb4_unicode_ci",
                "--skip-character-set-client-handshake",
                "--innodb-snapshot-isolation=OFF",  # on, it refuses transactions Frappe relies on
                f"--innodb-buffer-pool-size={sized('database_buffer_mb')}M",
            ),
            environment={"MARIADB_AUTO_UPGRADE": "1"},
            secrets={"MARIADB_ROOT_PASSWORD_FILE": ROOT_PASSWORD},
            ports=(3306,),
            volumes={"db-data": "/var/lib/mysql"},
            capabilities=("CHOWN", "DAC_OVERRIDE", "FOWNER", "SETGID", "SETUID"),
            health=("healthcheck.sh", "--connect", "--innodb_initialized"),
            health_start_seconds=120,
            stop_seconds=60,
        ),
        cache("cache", "allkeys-lru", keep=False),
        cache("queue", "noeviction", keep=True),
        bench(
            "setup", "support", ("-ec", _SETUP), entrypoint=("bash",), after=("db", "cache", "queue"), once=True,
        ),
        bench(
            "web", "support", ("start.sh",),
            environment={
                "GUNICORN_WORKERS": str(sized("web_workers")),
                "GUNICORN_THREADS": str(settings.frappe_web_threads),
                "GUNICORN_TIMEOUT": str(settings.frappe_web_timeout_seconds),
                "FORWARDED_ALLOW_IPS": "*",  # only `proxy` and the instance's own services reach it
            },
            ports=(8000,),
            health=_answers(8000),
            health_start_seconds=120,
            stop_seconds=30,
        ),
        bench("live", "support", ("node", f"{BENCH}/apps/frappe/socketio.js"), environment={"BACKEND": "web:8000"},
              ports=(9000,)),
    ]  # fmt: skip
    queues = {"worker": "short,default,long"}
    if sized("workers") == "split":
        queues = {"worker-short": "short,default", "worker-long": "long,default,short"}
    services += [
        # a job that is running gets time to end: Frappe gives a short one 300 seconds
        bench(name, "worker", ("bench", "worker", "--queue", queue), stop_seconds=300)
        for name, queue in queues.items()
    ]
    if sized("scheduler"):
        services.append(bench("scheduler", "worker", ("bench", "schedule")))
    services.append(
        bench(
            "proxy", "web", ("nginx-entrypoint.sh",), after=("web", "live"),
            environment={
                "BACKEND": "web:8000",
                "SOCKETIO": "live:9000",
                "FRAPPE_SITE_NAME_HEADER": SITE,
                "TRUST_UPSTREAM_FORWARDED_PROTO": "on",  # only the gateway reaches it
                "PROXY_READ_TIMEOUT": str(settings.frappe_web_timeout_seconds),
                "CLIENT_MAX_BODY_SIZE": f"{settings.frappe_upload_max_mb}m",
            },
            ports=(8080,),
            published={8080: PORT},
            health=_answers(8080),
            stop_signal="SIGQUIT",  # nginx then ends the requests it has
            stop_seconds=15,
        )
    )  # fmt: skip
    return Layout(tuple(services), outgoing)


def _answers(port: int) -> tuple[str, ...]:
    return ("curl", "-fsS", "-o", "/dev/null", "-H", f"Host: {SITE}", f"http://127.0.0.1:{port}/api/method/ping")


_SETUP = """\
ls -1 apps > sites/apps.txt
bench set-config -g db_host db
bench set-config -gp db_port 3306
bench set-config -g redis_cache redis://cache:6379
bench set-config -g redis_queue redis://queue:6379
bench set-config -g redis_socketio redis://queue:6379
bench set-config -gp socketio_port 9000
bench set-config -g webserver_host web
bench set-config -gp webserver_port 8000
bench set-config -g chromium_path /usr/lib/chromium/chromium-headless-shell
"""
"""Writes where the services are into the configuration shared by the sites. It runs before every start."""

# ------------------------------------------------------------------ names


def container(name: str, service: str) -> str:
    """The container of a service: the engine's pattern, until the framework chooses its own."""
    return store.container(name, service)


def project(name: str) -> str:
    """The Compose project of an instance. Compose names the containers after it."""
    return container(name, "").removesuffix("--1")


# ------------------------------------------------------------------ secrets


def write_secrets(config: Path) -> None:
    """Make each secret of an instance that is not there yet, readable by the panel only. MariaDB takes the password at
    its first start, so an existing file is never changed."""
    for name in SECRETS:
        try:
            handle = os.open(config / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            continue
        with os.fdopen(handle, "w") as file:
            file.write(secrets.token_urlsafe(32))


# ------------------------------------------------------------------ the Compose file

_INSIDE, _VISITORS = "instance", "visitors"


def compose(name: str, services: Layout, settings: Settings, env: Mapping[str, str]) -> str:
    """The Compose file of an instance. `env`: its .env, for the published port."""
    networks: dict[str, Any] = {_INSIDE: {"internal": not services.outgoing}}
    if not services.outgoing:  # Docker publishes no port on an internal network: `proxy` gets a second one
        networks[_VISITORS] = {}
    document = {
        "name": project(name),
        "services": {one.name: _compose_service(one, services, settings, env) for one in services.services},
        "networks": networks,
        "volumes": {volume: {} for volume in services.volumes},
    }
    head = "# Written by the panel. Changes are overwritten.\n"
    return head + yaml.safe_dump(document, sort_keys=False, width=120, allow_unicode=True)


def _compose_service(one: Service, services: Layout, settings: Settings, env: Mapping[str, str]) -> dict[str, Any]:
    def text(value: str) -> str:
        return value.replace("$", "$$")  # Compose reads $ as a variable

    environment = {key: text(value) for key, value in one.environment.items()}
    environment |= {key: f"/run/secrets/{secret}" for key, secret in one.secrets.items()}
    volumes: list[Any] = [f"{volume}:{folder}" for volume, folder in one.volumes.items()]
    volumes += [
        {"type": "bind", "source": f"./config/{secret}", "target": f"/run/secrets/{secret}", "read_only": True,
         "bind": {"create_host_path": False}}
        for secret in one.secrets.values()
    ]  # fmt: skip
    result: dict[str, Any] = {
        "image": one.image,
        "restart": "no" if one.once else "unless-stopped",
        "init": True,
        "security_opt": ["no-new-privileges:true"],
        "cap_drop": ["ALL"],
        "cap_add": list(one.capabilities),
        "pids_limit": settings.container_pids_limit,
        "mem_limit": one.memory,
        "cpus": one.cpu,
        "entrypoint": [text(part) for part in one.entrypoint],
        "command": [text(part) for part in one.command],
        "environment": environment,
        "volumes": volumes,
        "networks": [_INSIDE] + ([_VISITORS] if one.published and not services.outgoing else []),
        "ports": [f"127.0.0.1:{int(env[key])}:{port}" for port, key in one.published.items()],
        "expose": [str(port) for port in one.ports],
        "stop_signal": one.stop_signal,
        "stop_grace_period": f"{one.stop_seconds}s",
        "logging": {
            "driver": "json-file",
            "options": {
                "max-size": settings.container_log_max_size,
                "max-file": str(settings.container_log_max_files),
            },
        },
    }
    if one.health:
        result["healthcheck"] = {
            "test": ["CMD", *(text(part) for part in one.health)],
            "interval": "15s",
            "timeout": "10s",
            "retries": 5,
            "start_period": f"{one.health_start_seconds}s",
        }
    if one.after:
        result["depends_on"] = {other: {"condition": _condition(services[other])} for other in one.after}
    return {key: value for key, value in result.items() if value not in ("", [], {})}


def _condition(service: Service) -> str:
    if service.once:
        return "service_completed_successfully"
    return "service_healthy" if service.health else "service_started"


__all__ = [
    "FRAPPE_SERVICES", "PORT", "SECRETS", "Layout", "Service", "compose", "container", "layout", "project", "write_secrets",
]  # fmt: skip
