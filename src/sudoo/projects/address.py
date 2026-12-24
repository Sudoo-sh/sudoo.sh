"""A project's production address, renamed with the project (PROJECT_ADDRESS_RENAME).

Renaming a project changes its name only. This offers to change the address of its production instance too, where
the exposure plugin lets the panel choose names (a plugin with `renames_addresses`: EXPOSURE=cloudflare-tunnel, whose
names are one label under TUNNEL_DOMAIN). Other plugins give addresses the panel cannot choose (the server's own
address and a port, a random tunnel name, a managed name made of the branch): the offer says so and nothing changes.

Before anything is saved, every check runs (check()):

    name         one DNS label, not reserved, not used by another instance (nor still redirecting to one)
    dns          the new name resolves (red when it does not); amber when its addresses are not the panel's
    routing      the new name, served for a few minutes as "pending", answers ADDRESS_CHECK_PATH from this server's
                 gateway with this instance (red otherwise)
    certificate  that answer came over https with a certificate valid for the name (red when it was not)

Saving (rename()) runs them again and refuses on any red item. Then the instance gets the new name, its earlier name
keeps answering with a redirect to the new one for OLD_ADDRESS_REDIRECT_DAYS (0: it stops at once), the gateway is told
at once, and a job updates the instance's web.base.url (apply). The risks are listed before the person confirms
(RISKS). DNS controlled outside the panel is only checked, never set.

The routes (web/v1/branch_flows.py) need projects.manage in production's branch, "confirm_production" and the
"Confirm it's you" window to save; the change is audit-logged.
"""

from __future__ import annotations

import json
import socket
import ssl
import time
import urllib.request
from collections.abc import Callable, Mapping
from typing import Any

from sudoo import engines, exposure, frameworks, projects
from sudoo.config import settings
from sudoo.core import audit, jobs
from sudoo.core.jobs import Job
from sudoo.exposure.named_tunnel import dns_label
from sudoo.instances import gateway, odoo
from sudoo.projects import staging

CHECK_PATH = gateway.ADDRESS_CHECK_PATH
KIND = "address-update"
OK, WARNING, BLOCKED = "ok", "warning", "blocked"
RISKS = (
    "People signed in on the old address are signed out: their sessions and cookies belong to the old name.",
    "Links that hold the old address (e-mails sent, bookmarks, payment and OAuth callbacks, webhooks) use the "
    "redirect while it lasts, then stop working: update them where you set them.",
    "The redirect keeps the old address answering only for the days the panel's setting says.",
    "DNS kept outside the panel is checked, never changed: if it changes later, the address stops working.",
)


class AddressError(Exception):
    """A refusal in a sentence for people; `checks`: the results that refused it."""

    def __init__(self, message: str, status: int = 409, checks: list[dict[str, Any]] | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.checks = checks or []


# ------------------------------------------------------------------------------------------------ seams (tests)


def _resolve(host: str, timeout: float) -> list[str]:
    """The addresses `host` resolves to (raises OSError when it does not)."""
    previous = socket.getdefaulttimeout()
    socket.setdefaulttimeout(timeout)
    try:
        return sorted({str(info[4][0]) for info in socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)})
    finally:
        socket.setdefaulttimeout(previous)


def _probe(url: str, timeout: float) -> dict[str, Any]:
    """GET `url` over https with the certificate checked; the JSON answer."""
    request = urllib.request.Request(url, headers={"User-Agent": "Sudoo.sh address check"})
    with urllib.request.urlopen(request, timeout=timeout, context=ssl.create_default_context()) as answer:  # noqa: S310
        found = json.loads(answer.read(4096) or b"{}")
    return found if isinstance(found, dict) else {}


resolve: Callable[[str, float], list[str]] = _resolve
probe: Callable[[str, float], dict[str, Any]] = _probe


# ------------------------------------------------------------------------------------------------ the offer


def _renamer() -> Any | None:
    plugin = exposure.provider()
    return plugin if getattr(plugin, "renames_addresses", False) else None


def production(project: Mapping[str, Any]) -> str | None:
    """The project's production instance: its production branch's or, in a project without a repository, the first one
    (by name) in production."""
    found = staging.production_instance(project)
    if found or not projects.is_plain(project):
        return found
    from sudoo.status import checks

    return next((name for name, _ in checks.production_instances(project["id"])), None)


def offer(project: Mapping[str, Any]) -> dict[str, Any]:
    """What the dialog shows: {"supported", "reason" (off, exposure, no_production or ""), "instance", "address",
    "label", "suggested", "domain", "redirect_days", "risks"}."""
    instance = production(project)
    plugin = _renamer()
    reason = ""
    if not settings.project_address_rename:
        reason = "off"
    elif plugin is None:
        reason = "exposure"
    elif instance is None:
        reason = "no_production"
    label = plugin.address_label(exposure.target(instance)) if plugin and instance else None
    return {
        "supported": not reason,
        "reason": reason,
        "instance": instance,
        "address": exposure.address(instance) if instance else None,
        "label": label,
        "suggested": dns_label(str(project.get("name") or "")),
        "domain": plugin.domain() if plugin and hasattr(plugin, "domain") else None,
        "redirect_days": int(settings.old_address_redirect_days),
        "risks": list(RISKS),
    }


def _ready(project: Mapping[str, Any]) -> tuple[Any, str]:
    found = offer(project)
    if not found["supported"]:
        texts = {
            "off": "Changing the production address is switched off (PROJECT_ADDRESS_RENAME).",
            "exposure": "The panel's exposure does not let it choose instance addresses.",
            "no_production": "The project has no production instance.",
        }
        raise AddressError(texts[found["reason"]], 409)
    return _renamer(), str(found["instance"])


# ------------------------------------------------------------------------------------------------ the checks


def _item(key: str, status: str, text: str) -> dict[str, Any]:
    return {"key": key, "status": status, "text": text}


def check(project: Mapping[str, Any], label: str) -> dict[str, Any]:
    """Every check of `label` as the production address: {"ok", "url", "checks"}. Nothing is saved (the name is served
    as pending for a few minutes so that the routing check can reach it)."""
    plugin, instance = _ready(project)
    target = exposure.target(instance)
    url = plugin.address_for(label) if label else None
    problem = plugin.label_problem(target, label)
    if problem or not url:
        return {"ok": False, "url": url, "checks": [_item("name", BLOCKED, problem or "Choose a name.")]}
    host = url.split("//", 1)[1]
    timeout = float(settings.address_check_timeout_seconds)
    checks = [_item("name", OK, f"{host} is free.")]
    plugin.propose_address(target, label)
    from sudoo.instances import gateway_link  # late: it starts the gateway's link

    gateway_link.refresh_domains()
    try:
        found = resolve(host, timeout)
    except OSError:
        checks.append(_item("dns", BLOCKED, f"{host} does not resolve: add its DNS record (or a wildcard) first."))
        return {"ok": False, "url": url, "checks": checks}
    panel = exposure.address(exposure.PANEL) or ""
    try:
        theirs = resolve(panel.split("//", 1)[-1].split("/")[0].split(":")[0], timeout) if panel else []
    except OSError:
        theirs = []
    if theirs and not set(found) & set(theirs):
        checks.append(_item("dns", WARNING, f"{host} resolves ({', '.join(found)}), not where the panel's address "
                            "does; the routing check below says whether it reaches this server."))  # fmt: skip
    else:
        checks.append(_item("dns", OK, f"{host} resolves ({', '.join(found)})."))
    try:
        answer = probe(url + CHECK_PATH, timeout)
    except ssl.SSLError as error:
        checks.append(_item("routing", WARNING, f"{host} answered, but not over a trusted https connection."))
        checks.append(_item("certificate", BLOCKED, f"The certificate of {host} is not valid for it ({error})."))
        return {"ok": False, "url": url, "checks": checks}
    except (OSError, ValueError) as error:
        checks.append(_item("routing", BLOCKED, f"{host} does not reach this server yet ({type(error).__name__})."))
        checks.append(_item("certificate", BLOCKED, "The certificate could not be checked without an answer."))
        return {"ok": False, "url": url, "checks": checks}
    if answer.get("host") != host or answer.get("instance") != instance:
        checks.append(_item("routing", BLOCKED, f"{host} reaches another server or instance, not {instance}."))
        checks.append(_item("certificate", OK, f"{host} has a valid certificate."))
        return {"ok": False, "url": url, "checks": checks}
    checks.append(_item("routing", OK, f"{host} reaches {instance} on this server."))
    checks.append(_item("certificate", OK, f"{host} has a valid certificate."))
    return {"ok": all(c["status"] != BLOCKED for c in checks), "url": url, "checks": checks}


# ------------------------------------------------------------------------------------------------ saving


def apply(job: Job, name: str, url: str) -> None:
    """The job after a rename: the instance is told its new public address (Odoo's databases: web.base.url)."""
    job.step(f"Telling {frameworks.title_of(name)} its new address")
    from sudoo.instances import built_code, operations, sleeping

    with sleeping.after_work(job, name, operations._paused(name)):
        if frameworks.of(name).built_image:
            built_code.tell_address(job, name, url)
            job.note(f"The public address is now {url}.")
            return
        engines.of(name).up(job, name, "db", timeout=300)
        for cmd in odoo.public_address_cmds(name, url):
            job.run(cmd, timeout=60)
    job.note(f"web.base.url is now {url}.")


def rename(project: Mapping[str, Any], label: str, user: str, now: float | None = None) -> dict[str, Any]:
    """Check `label` again and, when no check is red, make it the production address: {"address", "old_address",
    "redirect_until", "job"}. Raises AddressError (409, with the checks) otherwise."""
    plugin, instance = _ready(project)
    result = check(project, label)
    if not result["ok"]:
        red = "; ".join(c["text"] for c in result["checks"] if c["status"] == BLOCKED)
        raise AddressError(f"The new address did not pass its checks, so nothing was changed: {red}", 409,
                           result["checks"])  # fmt: skip
    moment = time.time() if now is None else now
    days = int(settings.old_address_redirect_days)
    until = moment + days * 86400 if days > 0 else 0.0
    old_address = exposure.address(instance)
    plugin.rename_address(exposure.target(instance), label, until, now=moment)
    from sudoo.instances import gateway_link

    gateway_link.refresh_domains()
    url = str(result["url"])
    job = jobs.start(instance, "Update the public address", "address-update", apply, url, user=user)
    audit.record(user, None, "production address changed", instance,
                 detail=f"{project['id']}: {old_address} -> {url}; old address redirects {days} days")  # fmt: skip
    return {"address": url, "old_address": old_address, "redirect_until": until or None, "job": job.id}
