"""Exposure plugin "cloudflare-tunnel": a named Cloudflare Tunnel with the owner's own domain (Task 101).

Stable addresses on a domain whose DNS is on Cloudflare (a free account is enough), https from Cloudflare, no open
port: the server only makes outgoing connections (TCP and UDP 7844, and 443). One connector (`cloudflared`, run with
the tunnel's token) serves the whole server, not one per instance:

    the panel        https://panel.<TUNNEL_DOMAIN>       -> 127.0.0.1:PANEL_PORT
    an instance      https://<name>.<TUNNEL_DOMAIN>      -> the gateway's tunnel listener (127.0.0.1:TUNNEL_GATEWAY_PORT),
                                                            which finds the instance by the name in the address

The names are one label, `<branch>-<project>` (`-<stage>`, then `-2`, `-3` when that is taken). One label, because
Cloudflare's free certificate covers `*.<domain>` and nothing deeper (`a.b.<domain>` needs a paid certificate). The
name of an instance never changes when it restarts; it changes only when its branch or project does.

No Cloudflare API key is held. The tunnel's token is a secret (TUNNEL_TOKEN: stored encrypted, never shown again,
passed to the connector in its environment, never on a command line and never logged). The two public hostnames are
added once in the Cloudflare dashboard (docs/ADMIN_GUIDE.md, "Public addresses").
"""

from __future__ import annotations

import base64
import binascii
import contextlib
import json
import os
import re
import subprocess

from sudoo.config import Settings
from sudoo.core.shared import SharedLock
from sudoo.core.shell import capture
from sudoo.exposure.base import Target
from sudoo.storage import storage

_LOCK = SharedLock("tunnel-names")  # every worker process: instances are created by any of them
COLLECTION = "tunnel_names"
CONNECTOR = "server"
PANEL_LABEL = "panel"
_DOMAIN = re.compile(r"^(?=.{1,200}$)(?!-)[a-z0-9-]{1,63}(?<!-)(\.(?!-)[a-z0-9-]{1,63}(?<!-))+$")
_RESERVED = frozenset({PANEL_LABEL, "www", "api", "mail", "hub", "app", "auth", "account"})


def dns_label(text: str) -> str:
    """A DNS label made of a name: lower case, runs of other characters become "-", at most 63 characters."""
    found = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")[:63].strip("-")
    if len(found) >= 4 and found[2:4] == "--":  # no "xn--" look-alikes
        found = (found[:2] + "-" + found[4:].lstrip("-")).strip("-")
    return found


def token_problem(value: str) -> str | None:
    """Why `value` cannot be a Cloudflare Tunnel token, or None when it has the shape of one: base64 of a JSON object
    with the account (a), the tunnel (t) and its secret (s) as text. Only the shape is checked, here, never against
    Cloudflare; the message never contains the value."""
    text = (value or "").strip()
    if not text:
        return None
    wrong = (
        "This is not a tunnel token. In Cloudflare, open the tunnel, choose the Docker connector and copy only the "
        "token (the long text after --token)."
    )
    if len(text) > 4096 or re.search(r"\s", text):
        return wrong
    try:
        data = json.loads(base64.b64decode(text + "=" * (-len(text) % 4), altchars=b"-_", validate=True))
    except (binascii.Error, ValueError):
        return wrong
    if not isinstance(data, dict) or not all(isinstance(data.get(k), str) and data.get(k) for k in ("a", "t", "s")):
        return wrong
    return None


def valid_domain(value: str) -> bool:
    return bool(_DOMAIN.match((value or "").strip().lower()))


def wanted_label(env: dict[str, str], stage: str, nth: int = 0) -> str:
    """The first choice for an instance: <branch>-<project>; nth 1: with the stage; nth 2 and more: with a number."""
    branch = dns_label(env.get("GIT_BRANCH") or "")
    project = dns_label(env.get("PROJECT") or "")
    base = "-".join(part for part in (branch, project) if part) or dns_label(env.get("NAME") or "") or "instance"
    if nth == 0:
        chosen = base
    elif nth == 1:
        chosen = f"{base}-{dns_label(stage)}" if stage else f"{base}-2"
    else:
        chosen = f"{base}-{nth}"
    return chosen[:63].strip("-")


def assign(name: str, env: dict[str, str], stage: str) -> str:
    """The label of instance `name`, kept once given. A label another instance holds is never taken (the first
    keeps it); an instance whose branch or project changed gets a new one."""
    base = wanted_label(env, stage)
    with _LOCK:  # two instances created together must not take the same name
        records = storage().all(COLLECTION)
        mine = records.get(name)
        if mine and mine.get("base") == base and mine.get("label"):
            return str(mine["label"])
        used = {str(r.get("label")) for key, r in records.items() if key != name}
        for nth in range(0, 200):
            label = wanted_label(env, stage, nth)
            if label and label not in used and label not in _RESERVED:
                storage().put(COLLECTION, name, {"label": label, "base": base})
                return label
    raise ValueError("no free name for this instance")


def forget(name: str) -> None:
    storage().delete(COLLECTION, name)


def hosts(domain: str) -> dict[str, str]:
    """{hostname: instance} of every instance with a name; what the gateway's tunnel listener answers."""
    return {f"{r['label']}.{domain}": key for key, r in storage().all(COLLECTION).items() if r.get("label")}


class NamedTunnel:
    """One `cloudflared` connector, started with the tunnel's token, for the panel and every instance."""

    listen_host = "127.0.0.1"
    https = True
    client_ip_header = "CF-Connecting-IP"  # set by Cloudflare: the visitor's real address
    shared_connector = True  # one connector for the panel and every instance: no instance owns it

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    # ---- settings
    def domain(self) -> str:
        return str(self.settings.tunnel_domain or "").strip().lower().strip(".")

    def ready(self) -> bool:
        token = str(self.settings.tunnel_token or "")
        return bool(token) and token_problem(token) is None and valid_domain(self.domain())

    def container(self) -> str:
        return f"{self.settings.connector_prefix}{CONNECTOR}"

    def instance_ports(self) -> dict[str, int]:
        return {}

    def panel_env(self) -> dict[str, str]:
        return {}

    def tunnel_hosts(self) -> dict[str, str]:
        return hosts(self.domain()) if valid_domain(self.domain()) else {}

    # ---- the connector
    def ensure(self, target: Target) -> None:
        """Start the one connector (or the stopped one); give an instance its name. Does nothing while the token or
        the domain is not set. A running connector is left alone."""
        if target.name != "panel":
            from sudoo.instances import stages

            with contextlib.suppress(ValueError):  # no free name: the instance has no address yet
                assign(target.name, dict(target.env), stages.of(dict(target.env)))
        if not self.ready():
            return
        state = capture(["docker", "inspect", "-f", "{{.State.Status}}", self.container()])
        if state == "running":
            return
        if state:
            subprocess.run(["docker", "start", self.container()], capture_output=True, timeout=300, check=False)
            return
        subprocess.run(  # noqa: S603 - fixed argument list; the token goes in the environment, not on the command line
            self._run_command(),
            capture_output=True,
            timeout=300,
            check=False,
            env={**os.environ, "TUNNEL_TOKEN": str(self.settings.tunnel_token)},
        )

    def renew(self, target: Target) -> bool:
        """A new token was saved: a connector that exists still runs with the old one (its token is in the container's
        environment), so it is replaced and the new one starts with the new token. Every address drops for a few
        seconds. False when there is none to replace or the saved token is not usable yet (nothing is touched)."""
        if not self.ready():
            return False
        if not capture(["docker", "inspect", "-f", "{{.State.Status}}", self.container()]):
            return False
        subprocess.run(["docker", "rm", "-f", self.container()], capture_output=True, timeout=120, check=False)
        self.ensure(target)
        return True

    def remove(self, target: Target) -> None:
        """An instance goes: its name is free again. The connector stays (it serves the others and the panel)."""
        if target.name != "panel":
            forget(target.name)

    def stop_connector(self) -> None:
        """Remove the connector (the admin switched away from this exposure)."""
        subprocess.run(["docker", "rm", "-f", self.container()], capture_output=True, timeout=120, check=False)

    def address(self, target: Target) -> str | None:
        domain = self.domain()
        if not valid_domain(domain):
            return None
        if target.name == "panel":
            return f"https://{PANEL_LABEL}.{domain}"
        record = storage().get(COLLECTION, target.name)
        return f"https://{record['label']}.{domain}" if record and record.get("label") else None

    def _run_command(self) -> list[str]:
        """As little as possible: host network (it reaches the panel and the gateway on 127.0.0.1), no capabilities,
        no new privileges, read-only files, limits, rotated logs. TUNNEL_TOKEN is passed by name only (its value
        comes from the environment of this call)."""
        return [
            "docker", "run", "-d", "--name", self.container(), "--restart", "unless-stopped",
            "--network", "host", "--label", "sudoo=connector",
            "--label", "sh.sudoo.managed=true", "--label", "sh.sudoo.service=connector",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true", "--read-only", "--tmpfs", "/tmp",
            "--pids-limit", "256", "--memory", "256m", "--init", "-e", "TUNNEL_TOKEN",
            "--log-driver", "json-file", "--log-opt", "max-size=10m", "--log-opt", "max-file=3",
            self.settings.cloudflared_image,
            "tunnel", "--no-autoupdate", "run",
        ]  # fmt: skip
