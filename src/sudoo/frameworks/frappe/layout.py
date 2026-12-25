"""The services of a Frappe instance, as the service set an engine runs (frameworks/base.py).

One instance is one site with its own database. A service is named after what it does. The images and the commands inside
them are the official ones (github.com/frappe/frappe_docker, MIT licence); this description is not taken from there,
apart from the MariaDB options and the configuration keys that Frappe needs to be given.

Only `proxy` has a published port, for the panel's gateway. The database's root password is a random one in a file only
the panel can read (`write_secrets`); it is in neither the Compose file nor the .env, and the database does not start
without the file. Frappe's own commands ask for it on their standard input.
"""

from __future__ import annotations

import os
import re
import secrets
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from sudoo.config import STAGES, Settings, memory_bytes
from sudoo.frameworks.base import Health, Mount, Network, Port, Service, ServiceRules, ServiceSet
from sudoo.frameworks.copies import COPY_OF

from .manifest import SITE

BENCH = "/home/frappe/frappe-bench"

BENCH_FOLDERS = ("/tmp", f"{BENCH}/config", f"{BENCH}/config/pids")
"""What bench writes outside the volumes: its lock in config/. It takes a folder for a bench only with config/pids."""

IMAGE, DB_IMAGE, CACHE_IMAGE = "FRAPPE_IMAGE", "FRAPPE_DB_IMAGE_REF", "FRAPPE_CACHE_IMAGE_REF"
"""The keys of an instance's .env with the images it runs: its apps' (images.py), the database's and the cache's."""

PORT = "FRAPPE_PORT"
"""The key of the instance's .env with the port of `proxy` on 127.0.0.1, one of the panel's own allocation."""

COPYING = "FRAPPE_COPYING"
"""The key of the .env of a copy that is not safe yet: whose data it has (copying.py)."""

ROOT_PASSWORD = "db-root-password"
"""The file in the instance's config folder with the database's root password; `new-site` and a restore need it."""

SECRETS = (ROOT_PASSWORD,)

USER = "frappe"  # whom the image runs everything as
INSIDE, VISITORS = "instance", "visitors"


def layout(
    settings: Settings, stage: str, values: Mapping[str, str], config: Path, *, outgoing: bool | None = None
) -> ServiceSet:
    """The services of an instance of `stage`, in the order they start. `values`: its images and its port (IMAGE,
    DB_IMAGE, CACHE_IMAGE, PORT); `config`: its config folder on the server; `outgoing`: whether it may reach other
    networks, None: as the settings say, which is no for staging. A copy that is not safe yet never does."""
    if stage not in STAGES:
        raise ValueError(f"not a stage: {stage}")

    def sized(name: str) -> Any:
        return getattr(settings, f"frappe_{name}_{stage}")

    memory: dict[str, str] = settings.frappe_memory_limits(stage)

    def limits(name: str) -> dict[str, Any]:
        return {"mem_limit": memory[name], "cpus": sized("cpu")}

    if values.get(COPYING):
        outgoing = False
    if outgoing is None:
        closed = stage == "staging" or (stage != "production" and bool(values.get(COPY_OF)))
        outgoing = not closed or settings.frappe_staging_outgoing

    def health(*command: str, start_seconds: int = 30) -> Health:
        return Health(command, start_seconds, settings.frappe_ready_check_seconds)

    def cache(name: str, evict: str, keep: bool) -> Service:
        most = memory_bytes(memory[name]) * 3 // 4
        return Service(
            name, values[CACHE_IMAGE], (INSIDE,),
            command=(
                "--save", "60 1" if keep else "", "--appendonly", "no",
                "--maxmemory", str(most), "--maxmemory-policy", evict,
            ),
            mounts=(Mount("queue-data", "/data"),) if keep else (),
            memory_folders=() if keep else ("/data",),
            capabilities=("CHOWN", "SETGID", "SETUID"),
            health=health("redis-cli", "ping"),
            limits=limits(name),
        )  # fmt: skip

    def bench(
        name: str, command: tuple[str, ...], environment: Mapping[str, str] | None = None, **more: Any
    ) -> Service:
        return Service(
            name, values[IMAGE], **{
                # what the application logs goes to the service's output, which the Logs tab shows, not to files that grow
                "environment": {"FRAPPE_STREAM_LOGGING": "1", **(environment or {})},
                "networks": (INSIDE,), "entrypoint": START, "command": command, "after": ("setup",), "limits": limits(name),
                "mounts": (Mount("sites", f"{BENCH}/sites"), Mount("logs", f"{BENCH}/logs")),
                "memory_folders": BENCH_FOLDERS, **more,
            },
        )  # fmt: skip

    services = [
        Service(
            "db", values[DB_IMAGE], (INSIDE,),
            command=(
                "--character-set-server=utf8mb4",
                "--collation-server=utf8mb4_unicode_ci",
                "--skip-character-set-client-handshake",
                "--innodb-snapshot-isolation=OFF",  # on, it refuses transactions Frappe relies on
                f"--innodb-buffer-pool-size={sized('database_buffer_mb')}M",
            ),
            environment={"MARIADB_AUTO_UPGRADE": "1", "MARIADB_ROOT_PASSWORD_FILE": f"/run/secrets/{ROOT_PASSWORD}"},
            mounts=(
                Mount("db-data", "/var/lib/mysql"),
                Mount(str(config / ROOT_PASSWORD), f"/run/secrets/{ROOT_PASSWORD}", read_only=True, must_exist=True),
            ),
            memory_folders=("/tmp", "/run/mysqld"),
            capabilities=("CHOWN", "DAC_OVERRIDE", "FOWNER", "SETGID", "SETUID"),
            health=health("healthcheck.sh", "--connect", "--innodb_initialized", start_seconds=120),
            stop_seconds=60,
            limits=limits("db"),
        ),
        cache("cache", "allkeys-lru", keep=False),
        cache("queue", "noeviction", keep=True),
        bench("setup", ("-ec", _SETUP), entrypoint=("bash",), after=("db", "cache", "queue"), once=True),
        bench(
            "web", ("start.sh",),
            environment={
                "GUNICORN_WORKERS": str(sized("web_workers")),
                "GUNICORN_THREADS": str(settings.frappe_web_threads),
                "GUNICORN_TIMEOUT": str(settings.frappe_web_timeout_seconds),
                "FORWARDED_ALLOW_IPS": "*",  # only `proxy` and the instance's own services reach it
            },
            health=health(*_answers(8000), start_seconds=120),
            stop_seconds=30,
        ),
        bench("live", ("node", f"{BENCH}/apps/frappe/socketio.js"), entrypoint=START_LIVE,
              environment={"BACKEND": "web:8000"}),
    ]  # fmt: skip
    queues = {"worker": "short,default,long"}
    if sized("workers") == "split":
        queues = {"worker-short": "short,default", "worker-long": "long,default,short"}
    services += [
        # a job that is running gets time to end: Frappe gives a short one 300 seconds
        bench(name, ("bench", "worker", "--queue", queue), stop_seconds=300)
        for name, queue in queues.items()
    ]
    if sized("scheduler"):
        services.append(bench("scheduler", ("bench", "schedule")))
    services.append(
        bench(
            "proxy", ("nginx-entrypoint.sh",), after=("web", "live"),
            environment={
                "BACKEND": "web:8000",
                "SOCKETIO": "live:9000",
                "FRAPPE_SITE_NAME_HEADER": SITE,
                "TRUST_UPSTREAM_FORWARDED_PROTO": "on",  # only the gateway reaches it
                "PROXY_READ_TIMEOUT": str(settings.frappe_web_timeout_seconds),
                "CLIENT_MAX_BODY_SIZE": f"{settings.frappe_upload_max_mb}m",
            },
            # Docker publishes no port on a network without a way out, so there `proxy` gets a second one
            networks=(INSIDE,) if outgoing else (INSIDE, VISITORS),
            ports=(Port(values[PORT], 8080),),
            memory_folders=(*BENCH_FOLDERS, "/run", "/etc/nginx/conf.d", "/var/lib/nginx"),
            health=health(*_answers(8080)),
            stop_signal="SIGQUIT",  # nginx then ends the requests it has
            stop_seconds=15,
        )
    )  # fmt: skip
    networks = (Network(INSIDE),) if outgoing else (Network(INSIDE, internal=True), Network(VISITORS))
    return ServiceSet(tuple(services), networks)


def _answers(port: int) -> tuple[str, ...]:
    return ("curl", "-fsS", "-o", "/dev/null", "-H", f"Host: {SITE}", f"http://127.0.0.1:{port}/api/method/ping")


_CHECK_LIVE = "node /usr/local/lib/check-backend.js --realtime"  # the image's own check of its configuration

START = ("bash", "-ec", 'umask 0002; exec "$@"', "-")
"""In the place of the image's own start script. That one first deletes and makes the link to the web pages' files
(sites/assets), in every service and every single command, on the volume they share: when two did it at once, one ended
with an error, and the instance did not start. Here `setup` makes the link, before any other service starts."""

START_LIVE = ("bash", "-ec", f'umask 0002; {_CHECK_LIVE}; exec "$@"', "-")

_SETUP = """\
[ "$(readlink sites/assets)" = "$PWD/assets" ] || { rm -rf sites/assets; ln -s "$PWD/assets" sites/assets; }
ls -1 apps > sites/apps.txt
python3 -I - <<'END'
import json, os
path = "sites/common_site_config.json"
found = json.load(open(path)) if os.path.exists(path) else {}
wanted = found | {
    "db_host": "db", "db_port": 3306,
    "redis_cache": "redis://cache:6379", "redis_queue": "redis://queue:6379", "redis_socketio": "redis://queue:6379",
    "socketio_port": 9000, "webserver_host": "web", "webserver_port": 8000,
    "chromium_path": "/usr/lib/chromium/chromium-headless-shell",
}
if wanted != found:
    with open(path + ".new", "w") as file:
        json.dump(wanted, file, indent=1, sort_keys=True)
    os.replace(path + ".new", path)
END
"""
"""Writes where the services are into the configuration shared by the sites, and leaves the rest of it alone. It runs
before every start, while nobody can use the instance: bench's own command for one value takes half a second, nine times."""

# ------------------------------------------------------------------ the most a service may be given


def _exactly(*words: str) -> tuple[str, ...]:
    return tuple(re.escape(word) for word in words)


def _bench(name: str, title: str, command: tuple[str, ...], **more: Any) -> ServiceRules:
    return ServiceRules(name, title, IMAGE, command=command, **{"entrypoint": _exactly(*START), **more})


def _cache(name: str, title: str) -> ServiceRules:
    return ServiceRules(
        name, title, CACHE_IMAGE, capabilities=("CHOWN", "SETGID", "SETUID"), health=_exactly("redis-cli", "ping"),
        command=("--save", "(60 1)?", "--appendonly", "no", "--maxmemory", "[0-9]+", "--maxmemory-policy",
                 "allkeys-lru|noeviction"),
    )  # fmt: skip


RULES = (
    _bench("proxy", "the web server", _exactly("nginx-entrypoint.sh"), published=True, health=_exactly(*_answers(8080))),
    _bench("web", "the application", _exactly("start.sh"), health=_exactly(*_answers(8000))),
    _bench("live", "the live updates", _exactly("node", f"{BENCH}/apps/frappe/socketio.js"), entrypoint=_exactly(*START_LIVE)),
    _bench("setup", "the setup", _exactly("-ec", _SETUP), entrypoint=("bash",)),
    *(
        _bench(name, title, ("bench", "worker", "--queue", "[a-z]+(,[a-z]+)*"), optional=True)
        for name, title in (
            ("worker", "the background jobs"),
            ("worker-short", "the short background jobs"),
            ("worker-long", "the long background jobs"),
        )
    ),
    _bench("scheduler", "the scheduler", _exactly("bench", "schedule"), optional=True),
    ServiceRules(
        "db", "the database server", DB_IMAGE,
        capabilities=("CHOWN", "DAC_OVERRIDE", "FOWNER", "SETGID", "SETUID"),
        command=(
            *_exactly(
                "--character-set-server=utf8mb4", "--collation-server=utf8mb4_unicode_ci",
                "--skip-character-set-client-handshake", "--innodb-snapshot-isolation=OFF",
            ),
            "--innodb-buffer-pool-size=[0-9]+M",
        ),
        health=_exactly("healthcheck.sh", "--connect", "--innodb_initialized"),
    ),
    _cache("cache", "the cache"),
    _cache("queue", "the queue of background jobs"),
)  # fmt: skip
"""Written apart from `layout`: what the engine compares it with before anything starts (engines/compose.py check)."""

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
