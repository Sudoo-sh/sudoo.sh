"""Instance folders and their files.

An instance lives in INSTANCES_DIR/<name>/:
    .env                  its settings (version, edition, ports, database, automation switches); mode 600,
                          the Odoo master password in it is encrypted (vault.py). A FRAMEWORK key names what the
                          instance runs (frameworks/); without one it is Odoo
    docker-compose.yml    its two containers: odoo and db (PostgreSQL); kubernetes.json instead for an instance of
                          the Kubernetes engine (ENGINE=kubernetes in .env, engines/kubernetes/)
    config/odoo.conf      Odoo configuration
    addons/               clone of its GitHub repository (with submodules); for plain Odoo (SOURCE=plain in .env)
                          an empty folder (a git repository without a remote, so git commands stay inside it)

Each instance gets three ports on 127.0.0.1, allocated together when it is created:
    GATEWAY_PORT          the gateway listens here; the instance's Cloudflare connector points at it
    ODOO_PORT             Odoo itself, reached only by the gateway
    ODOO_GEVENT_PORT      (only once the instance runs with workers) Odoo's WebSocket server, reached by the gateway
    CONNECTOR_METRICS_PORT  the connector reports its public address here
"""

from __future__ import annotations

import fcntl
import os
import re
import socket
import threading
import time
from collections import defaultdict
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path

from sudoo.config import settings
from sudoo.core import vault
from sudoo.core.cache import FileMemo
from sudoo.core.shared import SharedLock, SharedMap

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,30}$")
ENV_KEY_RE = re.compile(r"[A-Z][A-Z0-9_]*")
# a line break in a value would add or replace keys of .env: ASCII and C1 control characters, and the Unicode line
# and paragraph separators (str.splitlines() breaks lines on some of them, and other readers may too)
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")
_COMPOSE = "docker-compose.yml"
_KUBERNETES = "kubernetes.json"  # an instance of the Kubernetes engine (engines/kubernetes/engine.py)


def folder(name: str) -> Path:
    return settings.instances_dir / name


_ROOT: list[tuple[Path, str]] = []  # (ODOO_ROOT, its instances folder as text), worked out once per setting


def _instances_dir() -> str:
    root = settings.odoo_root
    if not _ROOT or _ROOT[0][0] is not root:
        _ROOT[:] = [(root, os.fspath(root / "instances"))]
    return _ROOT[0][1]


def exists(name: str) -> bool:
    # plain strings rather than Path objects: this runs for every visit and for every instance of every list
    if not NAME_RE.match(name or ""):
        return False
    folder = os.path.join(_instances_dir(), name)
    return os.path.exists(os.path.join(folder, _COMPOSE)) or os.path.exists(os.path.join(folder, _KUBERNETES))


def names() -> list[str]:
    """Names of all instances, sorted."""
    try:
        entries = os.listdir(_instances_dir())
    except FileNotFoundError:
        return []
    return sorted(name for name in entries if exists(name))


def addons_dir(name: str) -> Path:
    return folder(name) / "addons"


def config_file(name: str) -> Path:
    return folder(name) / "config" / "odoo.conf"


def _parse_env(path: str) -> dict[str, str]:
    env: dict[str, str] = {}
    try:
        with open(path) as fh:
            text = fh.read()
    except FileNotFoundError:
        return env
    for line in text.split("\n"):  # only "\n" ends a line, as write_env writes them (not splitlines())
        key, sep, value = line.strip().partition("=")
        if sep and not key.startswith("#"):
            env[key.strip()] = value.strip()
    return env


_ENV = FileMemo(_parse_env)  # every API answer and every visit reads it; it changes only when the panel writes it


def read_env(name: str) -> dict[str, str]:
    """The instance's .env file as a dict (a new one each time: callers may change it)."""
    return dict(_ENV.get(os.path.join(_instances_dir(), name, ".env")))


def plain(env: Mapping[str, str]) -> bool:
    """Whether the instance runs plain Odoo, created without a repository (SOURCE=plain in its .env): no code to
    update, no branch, no submodules."""
    return env.get("SOURCE") == "plain"


def master_password_label(name: str) -> str:
    """Vault label of the instance's Odoo master password (stored encrypted in .env, hashed in odoo.conf)."""
    return f"master-password:{name}"


def unsafe_env_value(value: object) -> bool:
    """True when `value` cannot be written into .env as it is: it contains a line break or another control
    character, so it could add keys or replace others."""
    return bool(_CONTROL_RE.search(str(value)))


ADMIN_LOGIN = "ODOO_ADMIN_LOGIN"  # who has the admin password; the same key whatever the instance runs
ADMIN_SEALED = "ODOO_ADMIN_PASSWORD_SEALED"
ADMIN_PENDING = "ODOO_ADMIN_PASSWORD_PENDING"
# set (a time) just before the database step of a change begins and cleared only by the whole promote write: while it
# is there the database may hold the new password or the old one, and nobody can tell which from here
ADMIN_ATTEMPT = "ODOO_ADMIN_PASSWORD_ATTEMPT"
# when (Unix time) the panel last changed the password, of an instance whose framework says how it is set: a backup from
# before holds an older one (instances/built_code.py)
ADMIN_CHANGED = "ADMIN_PASSWORD_CHANGED_AT"
# encrypted values of an unfinished rotation that could not be read back: kept byte for byte, never shown, so an
# operator can still try them; a bounded number of slots (instances/admin_credential.py)
ADMIN_RECOVERY = ("ODOO_ADMIN_PASSWORD_RECOVERY_1", "ODOO_ADMIN_PASSWORD_RECOVERY_2")


def admin_password_label(name: str) -> str:
    """Vault label of the instance's own admin password (stored encrypted in .env)."""
    return f"odoo-admin-password:{name}"


def admin_password_pending_label(name: str) -> str:
    """Vault label of a new admin password that is being applied (see instances/admin_credential.py)."""
    return f"odoo-admin-password-pending:{name}"


def admin_password_state(env: Mapping[str, str]) -> str:
    """ "uncertain" once the database step of a change began and no whole promote write followed it (an error or a
    crash there does not show what the database holds), or while an unreadable earlier value is kept; "pending" while
    a new password is written but its database step has not begun; "sealed" for an instance with its own encrypted
    password; "legacy" for one that uses the panel-wide setting or a plain-text value of an earlier version. An empty
    value is how a key is cleared."""
    if env.get(ADMIN_ATTEMPT) or any(env.get(key) for key in ADMIN_RECOVERY):
        return "uncertain"
    if env.get(ADMIN_PENDING):
        return "pending"
    return "sealed" if env.get(ADMIN_SEALED) else "legacy"


def admin_password(name: str, env: Mapping[str, str] | None = None) -> str:
    """The password the instance's administrator is meant to have: its own sealed one, else the plain value of
    an earlier version, else the panel-wide setting. Raises VaultError when the sealed value cannot be read."""
    from sudoo.core import vault

    env = read_env(name) if env is None else env
    if env.get(ADMIN_SEALED):
        return vault.decrypt(env[ADMIN_SEALED], admin_password_label(name))
    return env.get("ODOO_ADMIN_PASSWORD") or settings.odoo_admin_password


def write_env(name: str, env: Mapping[str, object]) -> None:
    """Write the instance's .env file, readable by its owner only (it holds the database password).

    Keys are upper-case names and values one line without control characters: anything else raises ValueError
    before the file is touched, so no value (some come from an instance's own database) can add or replace keys."""
    from sudoo.instances import integrity

    for key, value in env.items():
        if not ENV_KEY_RE.fullmatch(key) or unsafe_env_value(value):
            raise ValueError(f"refusing to write an unsafe .env entry {key[:40]!r}")
    path = folder(name) / ".env"
    with integrity.writing(name, ".env"):  # a new file moved into place: a reader never sees it half written
        vault.write_private(path, "".join(f"{key}={value}\n" for key, value in env.items()))
    from sudoo import projects  # late: projects/ imports this module

    projects.forget_reading_index()  # the project an instance belongs to may have changed


_ENV_LOCKS: defaultdict[str, threading.Lock] = defaultdict(threading.Lock)


@contextmanager
def env_lock(name: str) -> Iterator[None]:
    """One change of the instance's .env at a time: a thread lock in this process and an flock on the instance's
    folder for every process of the host (the CLI), so a read, change and write is one step."""
    with _ENV_LOCKS[name]:
        try:
            fd = os.open(folder(name), os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_CLOEXEC", 0))
        except OSError:  # no folder (yet): nothing else can be writing its .env
            yield
            return
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)  # releases the flock


def change_env(name: str, fn: Callable[[dict[str, str]], Mapping[str, object]]) -> None:
    """Read the instance's .env, change it with fn(env) -> new env, write it: one step (env_lock), so a change made
    at the same moment by a request, a job or the CLI is never lost."""
    from sudoo.instances import integrity

    # the order of the locks: the files' lock first (integrity.apply holds it while it changes .env), then this .env's
    with integrity.FILES_LOCK, env_lock(name):
        write_env(name, fn(read_env(name)))


def modify_env(name: str, change: Callable[[dict[str, str]], None]) -> None:
    """Read the .env, let `change` edit the dict in place, write it back: one step under the same locks as
    change_env, so two changes never overwrite each other (the admin-password steps in instances/admin_credential.py
    use it)."""

    def apply(env: dict[str, str]) -> Mapping[str, object]:
        change(env)
        return env

    change_env(name, apply)


def update_env(name: str, **values: object) -> None:
    modify_env(name, lambda env: env.update({key: str(value) for key, value in values.items()}))


def project(name: str) -> str:
    """The Compose project of the instance, whatever it runs: its containers, networks and volumes are named after
    it, so it can never change."""
    return f"odoo-{name}"


def candidate_project(name: str) -> str:
    """The Compose project of the instance's candidate, the new code of a seamless update beside the running one. An
    underscore never appears in an instance name (NAME_RE), so no instance's own project can be called the same."""
    return f"{project(name)}_next"


_STARTING = ("up", "run", "create", "start", "restart")  # Compose commands that create or start containers


def compose(name: str, *args: str) -> list[str]:
    """`docker compose` command for the instance's project.

    For an instance the panel has hardened (instances/integrity.py), the compose file and odoo.conf are first put
    back if someone changed them, before any command that creates or starts containers; the project name is fixed
    and the .env file is not read (the compose file holds every value, and .env could otherwise rename the project
    or switch Compose features on)."""
    from sudoo.instances import integrity

    path = folder(name)
    command = ["docker", "compose", "--project-directory", str(path), "-f", str(path / "docker-compose.yml")]
    if integrity.hardened(name):
        if args and args[0] in _STARTING:
            integrity.rewrite_if_changed(name)
        command += ["-p", project(name), "--env-file", "/dev/null"]
    return [*command, *args]


def container(name: str, service: str) -> str:
    """Docker container name of a service of the instance."""
    return f"{project(name)}-{service}-1"


# --------------------------------------------------------------------------- ports

_PORT_LOCK = SharedLock("ports")
_RESERVED = SharedMap("port_reservations")  # ports planned for a creation, by every worker process, until .env has them
RESERVATION_SECONDS = 6 * 3600  # a reservation never released (a process that died while creating) lapses
_PORT_SUFFIX = "_PORT"  # every .env key ending in _PORT holds a port reserved for the instance


def _free(port: int) -> bool:
    """True when nothing listens on 127.0.0.1:<port>."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def _used_ports() -> set[int]:
    used = {settings.panel_port, settings.panel_connector_status_port} | {int(port) for port in _RESERVED.items()}
    for name in names():
        env = read_env(name)
        used |= {int(value) for key, value in env.items() if key.endswith(_PORT_SUFFIX) and value.isdigit()}
    return used


def _next_free(start: int, used: set[int]) -> int:
    port = start
    while port in used or not _free(port):
        port += 1
    return port


def reserve_ports(
    extra: dict[str, int], only: dict[str, int] | None = None, *, port: str = "ODOO_PORT"
) -> dict[str, int]:
    """Reserve ports for a new instance: GATEWAY_PORT, the framework's own (`port`, Framework.port_key) and the `extra`
    ones the exposure plugin needs, given as {.env key: first port}; or `only` those given (a port an existing
    instance needs later, such as ODOO_GEVENT_PORT). Returns {.env key: port}."""
    wanted = only or {"GATEWAY_PORT": settings.gateway_port_start, port: settings.odoo_port_start, **extra}
    with _PORT_LOCK:
        used = _used_ports()
        ports: dict[str, int] = {}
        for key, start in wanted.items():
            ports[key] = _next_free(start, used)
            used.add(ports[key])
        until = time.time() + RESERVATION_SECONDS
        for number in ports.values():
            _RESERVED.put(str(number), {"expires": until})
        return ports


def release_ports(ports: dict[str, int]) -> None:
    """Forget a reservation once the ports are written to the instance's .env (or creation failed)."""
    with _PORT_LOCK:
        for port in ports.values():
            _RESERVED.delete(str(port))
