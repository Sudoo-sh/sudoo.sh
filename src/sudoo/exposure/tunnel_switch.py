"""The guided switch from the quick tunnel to the named Cloudflare Tunnel (Task 101): in three steps, with the old
connectors kept until the admin confirms.

    idle       nothing started; the quick tunnel serves everything
    started    the one named connector runs next to the old quick-tunnel connectors; every instance has its new
               name; the admin sees both addresses side by side. Nothing the people use has changed.
    confirmed  EXPOSURE is saved as cloudflare-tunnel (it applies when the panel restarts) and the old connectors
               are removed

Cancelling (before confirming) stops the named connector and frees the new names; the old connectors were never
touched. Instances keep running throughout: no step stops, restarts or recreates one. No Cloudflare API key is used.
"""

from __future__ import annotations

import time
from typing import Any

from sudoo.config import live, settings
from sudoo.core.shell import capture, succeeds
from sudoo.exposure import named_tunnel
from sudoo.exposure.named_tunnel import COLLECTION, PANEL_LABEL, NamedTunnel
from sudoo.instances import stages, store
from sudoo.storage import storage

STATE = "tunnel_switch"
QUICK_MODES = ("tunnel", "cloudflare-quick")
NAMED = "cloudflare-tunnel"


class SwitchError(ValueError):
    """The step cannot be taken now; the message says why in words for the admin."""


def current_exposure() -> str:
    return str(live.env.exposure)


def step() -> str:
    record = storage().get(STATE, "state") or {}
    return str(record.get("step") or "idle")


def _set(value: str) -> None:
    storage().put(STATE, "state", {"step": value, "at": int(time.time())})


def old_connectors() -> list[str]:
    """The quick-tunnel connector containers (the panel's and each instance's), not the named one."""
    listed = capture(["docker", "ps", "-a", "--filter", "label=sudoo=connector", "--format", "{{.Names}}"])
    named = f"{settings.connector_prefix}{named_tunnel.CONNECTOR}"
    return sorted(line.strip() for line in listed.splitlines() if line.strip() and line.strip() != named)


def new_names() -> dict[str, str]:
    """The label each instance has, or would get (the same rule and order as assigning; nothing is written)."""
    records = storage().all(COLLECTION)
    used = {str(r.get("label")) for r in records.values() if r.get("label")}
    result: dict[str, str] = {}
    for name in sorted(store.names()):
        env = store.read_env(name)
        base = named_tunnel.wanted_label(env, stages.of(env))
        mine = records.get(name)
        if mine and mine.get("base") == base and mine.get("label"):
            result[name] = str(mine["label"])
            continue
        for nth in range(200):
            label = named_tunnel.wanted_label(env, stages.of(env), nth)
            if label and label not in used and label not in named_tunnel._RESERVED:
                used.add(label)
                result[name] = label
                break
    return result


def _connector_running() -> bool:
    state = capture(["docker", "inspect", "-f", "{{.State.Status}}", NamedTunnel(settings).container()])
    return state == "running"


def overview() -> dict[str, Any]:
    """What the Settings screen shows. The token is never in it, only whether it is usable."""
    from sudoo import exposure

    tunnel = NamedTunnel(settings)
    domain = tunnel.domain()
    token = str(settings.tunnel_token or "")
    problem = named_tunnel.token_problem(token) if token else "No tunnel token is set yet."
    domain_ok = named_tunnel.valid_domain(domain)
    current = current_exposure()
    quick = current in QUICK_MODES
    names = new_names() if domain_ok else {}
    where = step()
    instances = [
        {
            "name": name,
            "current_address": exposure.default_address(name) if quick else None,
            "new_address": f"https://{label}.{domain}" if domain_ok else None,
        }
        for name, label in names.items()
    ]
    ready = problem is None and domain_ok
    return {
        "step": where,
        "exposure": current,
        "token_set": bool(token),
        "token_problem": problem,
        "domain": domain or None,
        "domain_ok": domain_ok,
        "panel": {
            "current_address": exposure.default_address(exposure.PANEL) if quick else None,
            "new_address": f"https://{PANEL_LABEL}.{domain}" if domain_ok else None,
        },
        "instances": instances,
        "old_connectors": old_connectors() if quick else [],
        "connector_running": _connector_running() if where == "started" else False,
        "can_start": quick and ready and where == "idle",
        "can_confirm": where == "started",
        "can_cancel": where == "started",
    }


def start() -> dict[str, Any]:
    """Start the named connector next to the old ones and give every instance its new name."""
    if step() != "idle":
        raise SwitchError("The switch is already started. Confirm it or cancel it.")
    if current_exposure() not in QUICK_MODES:
        raise SwitchError("The switch is for a server that uses the quick tunnel now.")
    token = str(settings.tunnel_token or "")
    problem = named_tunnel.token_problem(token) if token else "No tunnel token is set yet."
    if problem:
        raise SwitchError(f"Save the tunnel token first. {problem}")
    if not named_tunnel.valid_domain(NamedTunnel(settings).domain()):
        raise SwitchError("Save your domain first (for example sudoo.cloud).")
    for name in sorted(store.names()):
        env = store.read_env(name)
        try:
            named_tunnel.assign(name, env, stages.of(env))
        except ValueError as error:
            _free_names()
            raise SwitchError(f"{name}: {error}") from error
    NamedTunnel(settings).ensure(_panel_target())
    if not _connector_running():
        _free_names()
        raise SwitchError(
            "The new connector did not start. The old addresses are unchanged. Check the server and retry."
        )
    _set("started")
    return overview()


def confirm() -> dict[str, Any]:
    """Save EXPOSURE=cloudflare-tunnel, then remove the old connectors. Only after the new connector runs."""
    if step() != "started":
        raise SwitchError("Start the switch first.")
    if not _connector_running():
        raise SwitchError("The new connector is not running. Nothing was changed. Cancel and start again.")
    live.change({"exposure": NAMED})
    for container in old_connectors():
        succeeds(["docker", "rm", "-f", container], timeout=120)
    _set("confirmed")
    return overview()


def cancel() -> dict[str, Any]:
    """Back out before confirming: stop the named connector, free the new names. The old connectors stay."""
    if step() != "started":
        raise SwitchError("There is no started switch to cancel.")
    NamedTunnel(settings).stop_connector()
    _free_names()
    _set("idle")
    return overview()


def _free_names() -> None:
    for name in list(storage().all(COLLECTION)):
        storage().delete(COLLECTION, name)


def _panel_target() -> Any:
    from sudoo.exposure.base import Target

    return Target("panel", settings.panel_port, {})
