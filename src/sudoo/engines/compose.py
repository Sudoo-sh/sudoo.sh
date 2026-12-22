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
from typing import Any

from sudoo.config import settings
from sudoo.frameworks.base import Mount, Network, Service, ServiceSet
from sudoo.instances import store

LABEL_MANAGED = "sh.sudoo.managed"
LABEL_INSTANCE = "sh.sudoo.instance"
LABEL_SERVICE = "sh.sudoo.service"
LABEL_HASH = "sh.sudoo.config-hash"


class UnsafeCompose(ValueError):
    """The compose file about to be written contains something an instance must never have."""


def document(name: str, wanted: ServiceSet, *, isolated_network: bool) -> dict[str, Any]:
    """The Compose document (a dict) of instance `name`, without the labels of its hash (stamp).

    `isolated_network`: Docker can keep the server itself off an internal network (Docker 28 and later)."""
    return {
        "name": store.project(name),
        "services": {service.name: _service(name, service, wanted) for service in wanted.services},
        "networks": {network.name: _network(network, isolated_network) for network in wanted.networks},
        "volumes": {volume: {} for volume in wanted.volumes},
    }


LIMIT_KEYS = frozenset({"cpu_shares", "mem_reservation", "oom_score_adj", "mem_limit", "cpus", "command"})
"""What a service's limits may set (instances/resources.py COMPOSE_KEYS): never a key of its hardening."""


def _service(name: str, service: Service, wanted: ServiceSet) -> dict[str, Any]:
    refused = set(service.limits) - LIMIT_KEYS
    if refused:
        raise UnsafeCompose(f"{service.name}: not a limit: {', '.join(sorted(refused))}")
    found: dict[str, Any] = {
        "image": service.image,
        "restart": "no" if service.once else "unless-stopped",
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
        "volumes": [_mount(mount) for mount in service.mounts],
        "networks": list(service.networks),
    }
    if service.ports:
        found["ports"] = [f"127.0.0.1:{port.published}:{port.inside}" for port in service.ports]
    if service.after:
        found["depends_on"] = _after(service, wanted)
    found["logging"] = {
        "driver": "json-file",
        "options": {"max-size": settings.container_log_max_size, "max-file": str(settings.container_log_max_files)},
    }
    if service.entrypoint:
        found["entrypoint"] = list(service.entrypoint)
    if service.command:
        found["command"] = list(service.command)
    if service.health:
        found["healthcheck"] = {
            "test": ["CMD", *service.health.command],
            "interval": "15s",
            "timeout": "10s",
            "retries": 5,
            "start_period": f"{service.health.start_seconds}s",
        }
    if service.stop_seconds:
        found["stop_grace_period"] = f"{service.stop_seconds}s"
    if service.stop_signal:
        found["stop_signal"] = service.stop_signal
    return found


def _mount(mount: Mount) -> str | dict[str, Any]:
    if mount.must_exist:
        return {"type": "bind", "source": mount.source, "target": mount.target, "read_only": mount.read_only,
                "bind": {"create_host_path": False}}  # fmt: skip
    return f"{mount.source}:{mount.target}{':ro' if mount.read_only else ''}"


def _after(service: Service, wanted: ServiceSet) -> list[str] | dict[str, Any]:
    """A plain list while nothing it names has to be waited for; else each with what is waited for."""
    others = {one.name: one for one in wanted.services}
    conditions = {
        name: "service_completed_successfully" if others[name].once
        else "service_healthy" if others[name].health
        else "service_started"
        for name in service.after
    }  # fmt: skip
    if set(conditions.values()) == {"service_started"}:
        return list(service.after)
    return {name: {"condition": condition} for name, condition in conditions.items()}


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
