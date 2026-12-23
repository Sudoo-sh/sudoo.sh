"""The public link of a new instance."""

from __future__ import annotations

from sudoo import exposure
from sudoo.core.jobs import JobError
from sudoo.instances import gateway


def open_link(name: str) -> str | None:
    """Let the gateway answer for the instance and make it reachable. Its address, or None when it gets one later (with
    its managed name or a custom domain)."""
    gateway.add(name)
    exposure.ensure(name)
    tunnel = bool(exposure.provider().instance_ports())  # a connector per instance: its address comes from it
    url = exposure.wait_for_address(name) if tunnel else exposure.address(name)
    if not url and tunnel:
        raise JobError("Cloudflare did not provide a public address for this instance.")
    return url
