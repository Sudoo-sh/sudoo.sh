"""An instance's services (frameworks/base.py ServiceSet) as a Compose document, hardened the same way whatever they run:

- no extra privileges (no-new-privileges), every capability dropped except those the service keeps;
- read-only system files: only the data volumes and small in-memory folders can be written;
- ports published on 127.0.0.1 only, for the panel's gateway;
- a process limit, rotated logs, an init process, a restart policy the panel sets;
- labels that say which instance and which rendering a container belongs to.

Values are written literally: the file does not depend on the .env next to it. The text and its hash decide whether
Compose recreates a running container, so a change of one character here restarts every instance at its next start:
tests/test_engine_golden.py compares them with what the releases before wrote.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from sudoo.config import settings
from sudoo.frameworks.base import Network, Service, ServiceRules, ServiceSet
from sudoo.instances import store

LABEL_MANAGED = "sh.sudoo.managed"
LABEL_INSTANCE = "sh.sudoo.instance"
LABEL_SERVICE = "sh.sudoo.service"
LABEL_HASH = "sh.sudoo.config-hash"


class UnsafeCompose(ValueError):
    """The compose file about to be written contains something an instance must never have."""


LIMIT_KEYS = frozenset({"cpu_shares", "mem_reservation", "oom_score_adj", "mem_limit", "cpus", "command"})
"""What a service's limits may set (instances/resources.py COMPOSE_KEYS): never a key of its hardening."""

SERVICE_KEYS = LIMIT_KEYS | {
    "image", "restart", "init", "read_only", "security_opt", "cap_drop", "cap_add", "pids_limit", "tmpfs", "logging",
    "labels", "environment", "volumes", "networks", "ports", "depends_on",
}  # fmt: skip
"""The only keys a service of an instance may have; anything else is refused (check)."""

CAPABILITIES = frozenset({"CHOWN", "DAC_OVERRIDE", "FOWNER", "SETGID", "SETUID", "KILL"})
"""The Linux capabilities a framework's rules can allow at all: what an image's entry point needs to prepare its
folders and become another user. None reaches beyond the container."""

_FORBIDDEN_SOURCES = ("/", "/etc", "/proc", "/sys", "/dev", "/run", "/var/run", "/boot", "/root", "/var/lib/docker")


def check(
    name: str,
    spec: Mapping[str, Any],
    rules: tuple[ServiceRules, ...],
    folder_allowed: Callable[[str, str], bool],
) -> None:
    """Refuse a document that gives instance `name` more than its framework's `rules`: another service, unknown keys
    (no plugin or person can add any), more capabilities, a command, ports of a service that has none or on another
    address, the Docker socket or a system folder, writable folders from the server, and any folder from the server
    other than the instance's own and those `folder_allowed(source, target)` accepts."""
    services, allowed = spec.get("services", {}), {rule.name: rule for rule in rules}
    if not allowed or set(services) != set(allowed):
        raise UnsafeCompose(f"an instance has exactly the services {sorted(allowed)}, not {sorted(services)}")
    extra = set(spec) - {"name", "services", "networks", "volumes"}
    if extra:
        raise UnsafeCompose(f"unexpected top-level keys: {sorted(extra)}")
    for service_name, service in services.items():
        rule = allowed[service_name]
        extra = set(service) - SERVICE_KEYS
        if extra:
            raise UnsafeCompose(f"{service_name}: keys that are not allowed: {sorted(extra)}")
        kept = set(service.get("cap_add", []))
        if service.get("cap_drop") != ["ALL"] or not kept <= set(rule.capabilities) & CAPABILITIES:
            raise UnsafeCompose(f"{service_name}: capabilities beyond what the image needs")
        command = service.get("command")
        if command is not None and not _command_allowed(command, rule.command):
            only = "; ".join(f"{r.name}: {' '.join(r.command)}" for r in rules if r.command) or "none"
            raise UnsafeCompose(f"{service_name}: a command that may not be set (allowed: {only})")
        if int(service.get("oom_score_adj", 0)) <= -1000:
            raise UnsafeCompose(f"{service_name}: the out-of-memory killer cannot be switched off (oom_score_adj)")
        if service.get("security_opt") != ["no-new-privileges:true"] or service.get("read_only") is not True:
            raise UnsafeCompose(f"{service_name}: must be read-only and without new privileges")
        for port in service.get("ports", []):
            if not rule.published or not str(port).startswith("127.0.0.1:"):
                raise UnsafeCompose(f"{service_name}: published where it may not be ({port})")
        for volume in service.get("volumes", []):
            _check_volume(name, service_name, str(volume), folder_allowed)


def _command_allowed(command: Any, patterns: tuple[str, ...]) -> bool:
    if not isinstance(command, list) or not patterns or len(command) != len(patterns):
        return False
    return all(re.fullmatch(pattern, str(word)) for pattern, word in zip(patterns, command, strict=True))


def _check_volume(name: str, service: str, volume: str, folder_allowed: Callable[[str, str], bool]) -> None:
    source, _, rest = volume.partition(":")
    if not source.startswith("/"):
        return  # a named volume of the instance
    path = Path(source).resolve()
    if "docker.sock" in source or str(path) in _FORBIDDEN_SOURCES:
        raise UnsafeCompose(f"{service}: {source} cannot be mounted into an instance")
    if not rest.endswith(":ro"):
        raise UnsafeCompose(f"{service}: {source} must be mounted read-only")
    own = bool(store.NAME_RE.match(name)) and store.folder(name).resolve() in path.parents
    if not own and not (store.NAME_RE.match(name) and folder_allowed(source, rest.partition(":")[0])):
        raise UnsafeCompose(f"{service}: {source} is not a folder this instance may have")


def document(name: str, wanted: ServiceSet, *, isolated_network: bool) -> dict[str, Any]:
    """The Compose document (a dict) of instance `name`, without the labels of its hash (stamp).

    `isolated_network`: Docker can keep the server itself off an internal network (Docker 28 and later)."""
    return {
        "name": store.project(name),
        "services": {service.name: _service(name, service) for service in wanted.services},
        "networks": {network.name: _network(network, isolated_network) for network in wanted.networks},
        "volumes": {volume: {} for volume in wanted.volumes},
    }


def _service(name: str, service: Service) -> dict[str, Any]:
    refused = set(service.limits) - LIMIT_KEYS
    if refused:
        raise UnsafeCompose(f"{service.name}: not a limit: {', '.join(sorted(refused))}")
    found: dict[str, Any] = {
        "image": service.image,
        "restart": "unless-stopped",
        "init": True,
        "read_only": True,
        "security_opt": ["no-new-privileges:true"],
        "cap_drop": ["ALL"],
        "pids_limit": settings.container_pids_limit,
        **({"cap_add": list(service.capabilities)} if service.capabilities else {}),
        **service.limits,
        "tmpfs": list(service.memory_folders),
        "labels": {LABEL_MANAGED: "true", LABEL_INSTANCE: name, LABEL_SERVICE: service.name},
        "environment": dict(service.environment),
        "volumes": [f"{m.source}:{m.target}{':ro' if m.read_only else ''}" for m in service.mounts],
        "networks": list(service.networks),
    }
    if service.ports:
        found["ports"] = [f"127.0.0.1:{port.published}:{port.inside}" for port in service.ports]
    if service.after:
        found["depends_on"] = list(service.after)
    found["logging"] = {
        "driver": "json-file",
        "options": {"max-size": settings.container_log_max_size, "max-file": str(settings.container_log_max_files)},
    }
    return found


def _network(network: Network, isolated: bool) -> dict[str, Any]:
    if not network.internal:
        return {}
    if not isolated:
        return {"internal": True}
    # the server itself gets no address on it either
    return {"internal": True, "driver_opts": {"com.docker.network.bridge.gateway_mode_ipv4": "isolated"}}


def stamp(spec: dict[str, Any]) -> dict[str, Any]:
    """`spec` with its hash as a label of every service: a changed rendering replaces the containers."""
    found = config_hash(spec)
    for service in spec["services"].values():
        service["labels"][LABEL_HASH] = found
    return spec


def config_hash(spec: dict[str, Any]) -> str:
    """SHA-256 of a rendering (every value, the database password included), without the hash labels themselves."""
    plain = json.loads(json.dumps(spec))
    for service in plain.get("services", {}).values():
        service.get("labels", {}).pop(LABEL_HASH, None)
    return hashlib.sha256(json.dumps(plain, sort_keys=True).encode()).hexdigest()


def to_yaml(value: Any, indent: int = 0) -> str:
    """A Compose file from a dict: block style, every string quoted, "$" escaped (Compose would expand it)."""
    pad = "  " * indent

    def scalar(item: Any) -> str:
        if isinstance(item, bool):
            return "true" if item else "false"
        if isinstance(item, int | float):
            return json.dumps(item)
        return json.dumps(str(item)).replace("$", "$$")

    lines: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(item, dict | list) and item:
                lines.append(f"{pad}{key}:\n{to_yaml(item, indent + 1)}")
            else:
                lines.append(f"{pad}{key}: {'{}' if item == {} else '[]' if item == [] else scalar(item)}\n")
    else:
        for item in value:
            if isinstance(item, dict | list) and item:
                lines.append(f"{pad}-\n{to_yaml(item, indent + 1)}")
            else:
                lines.append(f"{pad}- {scalar(item)}\n")
    return "".join(lines)


COMPOSE_HEADER = """\
# Generated by Sudoo.sh from its own settings. Do not edit: the panel checks this file and the containers made from
# it, reports any change, and (DRIFT_ACTION=restore) puts its own version back. See docs/SECURITY.md.
"""


def compose_text(spec: dict[str, Any]) -> str:
    return COMPOSE_HEADER + to_yaml(spec)
