"""Every setting of the panel, typed and documented in one place.

Values come from environment variables (the panel's `.env` file, passed in by Docker Compose). Names are case
insensitive: the field `idle_hours` is set with `IDLE_HOURS=6`. A wrong value (for example `IDLE_HOURS=soon`) does
not stop the panel: that setting takes its default, and the administrators are shown which setting is wrong and
why (LiveSettings.problems, core/resilience.py). Settings(), used alone, still refuses a wrong value.

The settings that choose plugins (`exposure`, `enterprise_source`) name an entry point; see plugins.py and
docs/PLUGINS.md.

Almost every setting can also be changed in the panel (Settings page, or PATCH /api/v1/settings): those in
EDITABLE take effect at once, those in RESTART (they choose plugins) when the panel restarts. The changes are kept in
<ODOO_ROOT>/manager/settings.json on top of `.env`, secrets encrypted; removing a change brings back the `.env`
value. Where things are and how they are reached (folders, ports, exposure, storage) is set in `.env` only, because
the web service and the containers read it too.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Literal, cast
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, ValidationError, ValidationInfo, field_validator, model_validator
from pydantic_core import PydanticCustomError
from pydantic_settings import BaseSettings, SettingsConfigDict

PACKAGE_DIR = Path(__file__).resolve().parent

STAGES = ("production", "staging", "development")
CONFIRM_ACTIONS = ("delete", "upgrade", "restore", "rollback", "rebuild", "import")
"""The actions CONFIRM_BY_TYPING_ACTIONS can name (web/src/lib/typed-confirm.ts names the same)."""
DEMO_SOURCES = ("product", "branch", "plain")

MEMORY_PATTERN = r"^(0|\d+(\.\d+)?[bkmg])$"
"""A quantity of memory in Docker units (512m, 2g); 0: none."""

MIN_CONTAINER_MEMORY = 128 * 1024**2

FRAPPE_SERVICES = (
    "proxy", "web", "live", "worker", "worker-short", "worker-long", "scheduler", "cache", "queue", "db", "setup",
)  # fmt: skip
"""The services of a Frappe instance FRAPPE_MEMORY_* names (frameworks/frappe/layout.py)."""

FRAPPE_KEEPABLE = (
    "secrets", "email", "notifications", "webhooks", "automations", "payments", "integrations", "sign_ins", "scripts",
)  # fmt: skip
"""What FRAPPE_STAGING_KEEP can name (frameworks/frappe/staging.py)."""


EXPOSURE_MODES = ("direct", "proxy", "tunnel", "cloudflare-tunnel")
"""The ways the panel and the instances are reached that the Settings page offers (EXPOSURE)."""

EXPOSURE_ALIASES = {"cloudflare-quick": "tunnel"}
"""Earlier names of a mode: the same plugin under its old entry point."""


OFFER_SWITCHES = ("odoo_enabled", "frappe_enabled")
"""What new instances can be made with: at least one is on."""
NOTHING_OFFERED = "Odoo or ERPNext must stay on for new instances. Turn the other one on first."


def exposure_mode(name: str) -> str:
    """The mode an EXPOSURE value stands for: direct, proxy, tunnel, or the value itself (host-ports, or a plugin
    of someone else's)."""
    return EXPOSURE_ALIASES.get(name, name)


MEMORY_UNITS = {"b": "b", "k": "k", "kb": "k", "kib": "k", "m": "m", "mb": "m", "mib": "m", "g": "g", "gb": "g",
                "gib": "g"}  # fmt: skip
"""The units a quantity of memory may be written in, any case, and the Docker unit each stands for (1 GB = 1024 MB,
as Docker counts)."""


def memory_text(text: str) -> str | None:
    """A quantity of memory as typed ("2GB", "512 MiB", "1.5g", "0") in Docker units ("2g", "512m", "1.5g", "0"), or
    None when it does not read as one."""
    found = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([a-z]*)", text.strip().lower())
    if found is None:
        return None
    amount, unit = found.groups()
    if not unit:
        return "0" if float(amount) == 0 else None
    return f"{amount}{MEMORY_UNITS[unit]}" if unit in MEMORY_UNITS else None


def memory_bytes(text: str) -> int:
    """Bytes of a quantity in Docker units ("512m", "2g", "0"); the other units of MEMORY_UNITS read too ("2GB")."""
    text = text.strip().lower()
    if not text or text == "0":
        return 0
    normal = memory_text(text)
    if normal is None:
        raise ValueError(f"not a quantity of memory: {text}")
    if normal == "0":
        return 0
    units = {"b": 1, "k": 1024, "m": 1024**2, "g": 1024**3}
    return int(float(normal[:-1]) * units[normal[-1]])


_LIMIT_TEXT = {
    "workers": "Odoo HTTP workers (odoo.conf workers); 0: threaded mode, Odoo's default.",
    "cron_threads": "Odoo cron workers (odoo.conf max_cron_threads); 0: Odoo's default (2); -1: off.",
    "limit_request": "Requests an Odoo worker handles before recycling (limit_request); 0: Odoo's default.",
    "memory_soft": "Memory per Odoo worker before it is recycled, in MB (limit_memory_soft); 0: Odoo's default.",
    "memory_hard": "Memory per Odoo worker before a request is stopped, in MB (limit_memory_hard); 0: Odoo's default.",
    "time_cpu": "Processor seconds one request may use (limit_time_cpu); 0: Odoo's default.",
    "time_real": "Seconds one request may take (limit_time_real, the HTTP timeout); 0: Odoo's default.",
    "time_real_cron": "Seconds one scheduled action may run (limit_time_real_cron); 0: Odoo's default (the same as "
    "limit_time_real).",
    "db_connections": "Connections the database accepts (PostgreSQL max_connections); Odoo's db_maxconn is then "
    "shared out between its processes. 0: PostgreSQL's and Odoo's defaults (100, 64).",
    "odoo_memory": "Memory the Odoo container may use, in Docker units (512m, 2g); 0: no limit.",
    "odoo_cpu": "Processor cores the Odoo container may use; 0: no limit.",
    "db_memory": "Memory the database container may use, in Docker units (512m, 2g); 0: no limit.",
    "db_cpu": "Processor cores the database container may use; 0: no limit.",
}


def _limit(stage: str, what: str) -> str:
    return f"Default for {stage} instances. {_LIMIT_TEXT[what]}"


def _maximum(what: str, unit: str = "") -> str:
    return (
        f"The most a project owner may set for {what}{unit}, per project or per branch (projects.resources). "
        "Administrators' stage defaults and an instance's own limits are not bound by it. 0: no maximum."
    )


def _cpu_weight(stage: str) -> str:
    return (
        f"Processor weight of {stage} instances (Docker cpu_shares; 1024 is Docker's default). Only acts when the "
        "processor is busy: a container gets processor time in proportion to its weight."
    )


def _oom_score(stage: str) -> str:
    return (
        f"Out-of-memory score adjustment of {stage} instances (-999 to 1000): when the server runs out of memory, "
        "the kernel stops processes with the highest score first. -1000 (never stopped) is not allowed."
    )


def _reservation(stage: str, container: str) -> str:
    return (
        f"Memory reservation of the {container} container of {stage} instances (Docker mem_reservation, a soft "
        "limit): under memory pressure the kernel takes memory back from other containers first. 0: none."
    )


def _plain_https(value: str, required: bool) -> str:
    """An https:// address without a user name, password or #fragment (http:// only for localhost); "" when not
    `required` and empty."""
    from urllib.parse import urlsplit

    value = value.strip()
    if not value and not required:
        return ""
    try:
        parts = urlsplit(value)
        host = parts.hostname
    except ValueError:
        raise ValueError("must be an https:// address") from None
    local = host in ("localhost", "127.0.0.1", "::1")
    if parts.scheme not in ("https", "http") or not host or (parts.scheme == "http" and not local):
        raise ValueError("must be an https:// address (http:// only for localhost)")
    if parts.username or parts.password or parts.fragment or len(value) > 500:
        raise ValueError("must be a plain address, without a user name, password or #fragment")
    return value.rstrip("/")


class Settings(BaseSettings):
    """The panel's configuration. See .env.example for every setting with an explanation."""

    model_config = SettingsConfigDict(env_file=None, extra="ignore", frozen=True)

    # ------------------------------------------------------------------ locations
    odoo_root: Path = Field(Path("/opt/odoo"), description="Folder that holds instances, backups and panel data.")
    docs_dir: Path = Field(
        PACKAGE_DIR.parent.parent / "documentation", description="README.md and docs/ shown in the panel."
    )
    memory_dir: Path = Field(Path("/dev/shm"), description="Memory-backed folder for secrets needed briefly as files.")

    # ------------------------------------------------------------------ Odoo
    odoo_image: str = Field(
        "odoo",
        description="Where Odoo is downloaded from: the package name in the public registry (odoo: Odoo's official "
        "one), followed by the Odoo version as its tag.",
    )
    odoo_versions: str = Field(
        "auto",
        description='Versions offered: "auto" (every version Odoo publishes in its official package, from '
        "odoo_min_version) or a comma-separated list such as 17.0,18.0,saas-18.2.",
    )
    odoo_min_version: str = Field("16.0", description='Oldest version offered when odoo_versions is "auto".')
    prepull_images: bool = Field(
        False,
        description="Download Odoo for every offered version, and PostgreSQL, in the background, so the first "
        "instance of a version does not wait for the download (each Odoo version takes 1-3 GB of disk).",
    )
    odoo_image_check_hours: int = Field(
        24,
        ge=1,
        le=168,
        description="How often, in hours, the panel checks where Odoo is downloaded from, in the background, for a "
        "newer Odoo of every version in use (and of the default version for new instances). New instances use the "
        "newest Odoo on this server at once; existing instances keep theirs until Update Odoo.",
    )
    odoo_auto_update: Literal["off", "automatic", "per_project"] = Field(
        "per_project",
        description="Automatic Odoo updates, when a newer Odoo of an instance's version is on this server: off (each "
        "instance is updated by hand with Update Odoo), automatic (every instance is updated in the next default "
        "maintenance window), or per_project (each project chooses; a project that follows the server updates its "
        "development and staging instances, and its production instances only with ODOO_AUTO_UPDATE_PRODUCTION). "
        "Updates run only inside the default maintenance window, one instance at a time, never while a job or a "
        "project move runs, with a backup first and the previous Odoo put back when Odoo does not answer afterwards.",
    )
    odoo_auto_update_production: bool = Field(
        False,
        description="With ODOO_AUTO_UPDATE=per_project: projects that follow the server also have their production "
        "instances updated automatically in the maintenance window. Off: production waits until someone clicks "
        "Update Odoo (or the project turns automatic updates on).",
    )
    project_odoo_auto_update: Literal["server", "on", "off"] = Field(
        "server",
        description="What new projects choose for automatic Odoo updates when ODOO_AUTO_UPDATE is per_project: server "
        "(follow the server: development and staging yes, production as ODOO_AUTO_UPDATE_PRODUCTION says), on, or "
        "off. Each project can change it.",
    )
    postgres_image: str = Field(
        "postgres:16",
        description="The PostgreSQL package each instance's database runs, as the public registry names it, with its "
        "version (postgres:16).",
    )
    odoo_admin_password: str = Field("admin", description='Password of the Odoo user "admin" in new instances.')
    odoo_admin_password_per_instance: bool = Field(
        False,
        description='Give each new instance its own generated password for the Odoo user "admin", kept encrypted '
        "and shown only after the person asking confirms their own password. Off: new instances use the password "
        "above. Existing instances never change.",
    )
    protect_instance_credentials: bool = Field(
        True,
        description="An instance's passwords are never in the answer of GET /instances/<name>/credentials: they are "
        "read with a POST that needs the caller's own password and, for an account with a second factor, a fresh "
        "check of it (the master password only by a super admin, with a reason). On by default (new and existing "
        "installs): API tokens cannot read passwords, and changes to project access, teams and tokens that can read "
        "passwords need the caller's password and a fresh check. Off: that answer and those routes are as before.",
    )
    confirm_window_minutes: int = Field(
        15,
        ge=5,
        le=60,
        description='How long a "Confirm it\'s you" check lasts in a browser session (5 to 60 minutes): during it, '
        "sensitive actions (instance passwords, second factors, recovery codes, passkeys, API tokens, the security "
        "settings) do not ask again. Using it does not extend it; signing out, changing the password, ending the "
        "other sessions or Lock now ends it. When unset, an older CREDENTIAL_FRESH_FACTOR_SECONDS is used, in whole "
        "minutes.",
    )
    sign_in_confirms: bool = Field(
        True,
        description="A sign-in that finished (password and second factor, a passkey, or for an account with nothing "
        'stronger its password, e-mail code or GitHub) also counts as "Confirm it\'s you" in that new session. '
        "Off: the first sensitive action after signing in always asks.",
    )
    open_odoo_default_user: str = Field(
        "admin",
        max_length=200,
        description='The Odoo user (its login) that "Open Odoo" signs in as, through a one-time Connect as link. A '
        "project or a branch can name another one (empty: they follow this setting). When the user does not exist "
        "or is not an active internal user, the person chooses one in Connect as instead.",
    )
    open_odoo_confirm_non_production: bool = Field(
        False,
        description='Ask for "Confirm it\'s you" before "Open Odoo" signs in to a development or staging instance. '
        "Off: the right to connect (instances.connect) and the project's access rules are enough there.",
    )
    open_production_confirmation: Literal["any_second_factor", "passkey_only", "off"] = Field(
        "any_second_factor",
        description='What "Open Odoo" asks before it signs in to a production instance: "any_second_factor" (a '
        '"Confirm it\'s you" check with any of the account\'s methods), "passkey_only" (the check must be made with a '
        'passkey) or "off" (nothing more than the right to connect). Projects and branches can choose their own value '
        "unless it is locked below.",
    )
    open_production_confirmation_locked: bool = Field(
        False,
        description="Lock OPEN_PRODUCTION_CONFIRMATION: projects and branches can only choose a stricter value, never "
        "a weaker one.",
    )
    confirm_idle_minutes: int = Field(
        5,
        ge=1,
        le=30,
        description='A "Confirm it\'s you" check ends early when the person is away this long (1 to 30 minutes): no '
        "action in the web app, the tab hidden, or the computer asleep. Background refreshes do not count as activity.",
    )
    sign_in_pending_seconds: int = Field(
        300,
        ge=60,
        le=1800,
        description="How long someone has to finish a sign-in after the password (or the first step) was right: "
        "the second-factor screen waits this many seconds (60 to 1800), then returns to the start of the sign-in.",
    )
    sign_in_code_max_failures: int = Field(
        10,
        ge=3,
        le=1000,
        description="Wrong second-factor and recovery codes for one account, from all addresses together and after the "
        "first step was right, before codes wait. Passkeys and open sessions go on working.",
    )
    sign_in_code_window_minutes: int = Field(
        30,
        ge=1,
        le=1440,
        description="For how long a wrong second-factor or recovery code counts toward that number; a "
        "sign-in that finishes forgets them.",
    )
    credential_fresh_factor_seconds: int = Field(
        300,
        ge=60,
        le=900,
        description="Replaced by CONFIRM_WINDOW_MINUTES. Still read when CONFIRM_WINDOW_MINUTES is not set: the "
        "seconds, rounded up to whole minutes and kept between 5 and 60.",
    )

    @model_validator(mode="after")
    def _confirm_window_fallback(self) -> Settings:
        """An older .env that sets only CREDENTIAL_FRESH_FACTOR_SECONDS keeps its window (in minutes, 5 to 60)."""
        if "confirm_window_minutes" not in self.model_fields_set and (
            "credential_fresh_factor_seconds" in self.model_fields_set
        ):
            minutes = min(60, max(5, -(-int(self.credential_fresh_factor_seconds) // 60)))
            object.__setattr__(self, "confirm_window_minutes", minutes)  # frozen: set once, while the object is built
        return self

    # ------------------------------------------------------------------ instance containers (applied at their next start)
    container_pids_limit: int = Field(
        1024,
        ge=64,
        description="Processes and threads each part of an instance (Odoo, its database) may run at the same time.",
    )
    container_log_max_size: str = Field(
        "10m",
        pattern=r"^\d+[kmg]$",
        description="Size of an instance's log file (Odoo or its database) before it is rotated (10m).",
    )
    container_log_max_files: int = Field(
        3, ge=1, le=20, description="Rotated log files kept for Odoo and for the database of each instance."
    )
    drift_restore_parallel: int = Field(
        1,
        ge=1,
        le=50,
        description="How many instances DRIFT_ACTION=restore recreates at the same time; the others wait their turn "
        "(also while the server's memory is at or above CAPACITY_WARNING_PERCENT).",
    )
    drift_restore_retry_minutes: int = Field(
        30,
        ge=1,
        le=1440,
        description="DRIFT_ACTION=restore puts an instance back once for the same differences. When they are still "
        "there, it is tried again after this many minutes.",
    )
    drift_action: Literal["warn", "restore"] = Field(
        "restore",
        description="What happens when an instance's Odoo, database server or files were changed outside the panel: "
        '"warn" (report it) or "restore" (report it, then recreate Odoo and its database from the panel\'s own '
        "configuration). Connectors are only ever reported.",
    )

    # ------------------------------------------------------------------ Enterprise add-ons (plugin: enterprise_source)
    enterprise_source: str = Field(
        "folder", description='Where Enterprise add-ons come from: "folder", "git" or "none".'
    )
    enterprise_path: str = Field(
        "/opt/odoo/enterprise/{version}",
        description="folder source: where the add-ons of a version are; {version} (19.0) and {major} (19) are replaced.",
    )
    enterprise_git_url: str = Field("", description="git source: repository holding one branch per Odoo version.")
    enterprise_git_branch: str = Field("{version}", description="git source: branch name of a version, e.g. {version}.")
    enterprise_marker: str = Field("web_enterprise", description="Module whose presence proves the add-ons are there.")

    # ------------------------------------------------------------------ engine (server_check.py)
    engine: Literal["docker", "kubernetes"] = Field(
        "docker",
        description='What runs the instances: "docker", or "kubernetes" (k3s, beta). Written by the installer, '
        "which prepares the server for it; switch with `sudo sudoo-install engine docker|kubernetes`, never here. "
        "This release runs the instances on Docker until a Kubernetes engine package is installed.",
    )
    engine_wanted: Literal["", "kubernetes"] = Field(
        "",
        description='"kubernetes" while Kubernetes was chosen but not prepared yet (the release had no k3s script); '
        "written and cleared by the installer.",
    )
    engine_k8s_default: bool = Field(
        False,
        description="Pre-select Kubernetes on the setup page where the answers recommend it. Off while the "
        "Kubernetes engine is beta: Docker is pre-selected everywhere.",
    )

    # ------------------------------------------------------------------ exposure (plugin: exposure)
    exposure: str = Field(
        "tunnel",
        description='How people reach the panel and the instances: "direct" (this server answers on ports 80 and 443 '
        'itself, with certificates from an ACME authority such as Let\'s Encrypt), "proxy" (your own reverse proxy '
        'or load balancer in front) or "tunnel" (an outgoing tunnel, for servers that cannot open ports). New '
        "installations get direct; a .env without this setting keeps tunnel, the behaviour of earlier releases. "
        'The earlier names "cloudflare-quick" (tunnel) and "host-ports" still work.',
    )
    panel_domain: str = Field(
        "",
        description="direct and proxy: the name people open the panel with (its DNS points at this server, or at "
        "your proxy). direct serves it on port 443 with a certificate from the ACME authority. Empty: "
        "PUBLIC_HOST when it is a name, else the server's public address with the panel's own certificate.",
    )
    cloudflared_image: str = Field(
        "cloudflare/cloudflared:latest", description="tunnel: where the connector is downloaded from."
    )
    tunnel_token: str = Field(
        "",
        description="cloudflare-tunnel: the token of your named Cloudflare Tunnel (a secret: stored encrypted, never "
        "shown again, never logged). Empty: no connector is started.",
    )
    tunnel_domain: str = Field(
        "",
        description="cloudflare-tunnel: the domain whose DNS is on Cloudflare (for example sudoo.cloud). The panel is "
        "panel.<domain>, an instance <branch>-<project>.<domain>.",
    )
    tunnel_gateway_port: int = Field(
        20380,
        ge=1024,
        le=65535,
        description="cloudflare-tunnel: the local port (127.0.0.1) of the gateway's listener that answers the "
        "instances' names; the Cloudflare public hostname *.<domain> points to it.",
    )
    connector_prefix: str = Field(
        "sudoo-connector-", description="tunnel: prefix of each connector's name on the server."
    )
    connector_status_port_start: int = Field(20300, description="tunnel: first status port of a connector.")
    panel_connector_status_port: int = Field(20242, description="tunnel: status port of the panel connector.")
    public_host: str = Field(
        "",
        description="The server's public name or address, used in addresses that have no name of their own (direct: "
        "an instance without a managed name or custom domain; proxy and host-ports: every address). Empty with "
        "direct: the server's public address (PUBLIC_IPV4, PUBLIC_IPV6, or the one it sends from).",
    )
    public_scheme: Literal["", "http", "https"] = Field(
        "",
        description='proxy and host-ports: scheme of the public addresses; empty: "https" with proxy, "http" with '
        "host-ports.",
    )
    proxy_listen: str = Field(
        "127.0.0.1",
        description="proxy: the address the panel and the gateways listen on. 127.0.0.1 when the proxy runs on this "
        "server; another address only when a firewall lets nothing but the proxy reach those ports.",
    )
    proxy_client_ip_header: str = Field(
        "X-Real-IP",
        description="proxy: the request header in which your proxy sends the visitor's address (it must set it on "
        "every request, replacing any the visitor sent). For X-Forwarded-For the last address is taken.",
    )

    @field_validator("exposure")
    @classmethod
    def _exposure(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("open_odoo_default_user")
    @classmethod
    def _open_odoo_default_user(cls, value: str) -> str:
        value = value.strip()
        if not value or any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError("must be the login of an Odoo user, such as admin")
        return value

    @field_validator("sign_in_methods", "client_sign_in_methods")
    @classmethod
    def _sign_in_methods(cls, value: str) -> str:
        chosen = [part.strip().lower() for part in value.split(",") if part.strip()]
        unknown = [part for part in chosen if part not in ("password", "email_code", "github")]
        if unknown or not chosen:
            raise ValueError('must list one or more of "password", "email_code" and "github", comma-separated')
        return ",".join(dict.fromkeys(chosen))

    @field_validator("github_sign_in_orgs")
    @classmethod
    def _github_orgs(cls, value: str) -> str:
        import re

        chosen = [part.strip() for part in value.split(",") if part.strip()]
        if any(not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})", part) for part in chosen):
            raise ValueError("must be GitHub organisation names, comma-separated")
        return ",".join(dict.fromkeys(chosen))

    @field_validator("sub_address_domains")
    @classmethod
    def _sub_address_domains(cls, value: str) -> str:
        import re

        chosen = [part.strip().lower().lstrip("@") for part in value.split(",") if part.strip()]
        if any(not re.fullmatch(r"(?:[a-z0-9-]{1,63}\.)+[a-z]{2,63}", part) for part in chosen):
            raise ValueError("must be e-mail domains such as example.com, comma-separated")
        return ",".join(dict.fromkeys(chosen))

    @field_validator("panel_domain", "portal_domain")
    @classmethod
    def _panel_domain(cls, value: str) -> str:
        import re

        value = value.strip().lower().rstrip(".")
        label = r"(?!-)[a-z0-9-]{1,63}(?<!-)"
        if value and (len(value) > 253 or not re.fullmatch(rf"{label}(\.{label})+", value)):
            raise ValueError("must be a host name such as panel.example.com")
        return value

    @field_validator("client_open_hours")
    @classmethod
    def _client_open_hours(cls, value: str) -> str:
        parts = [part.strip() for part in value.split(",") if part.strip()]
        try:
            hours = [float(part) for part in parts]
        except ValueError:
            raise ValueError("must be hours separated by commas, such as 1,4,24") from None
        if not hours or len(hours) > 8 or any(not 0 < h <= 8760 for h in hours):
            raise ValueError("must be 1 to 8 durations between 0 and 8760 hours, such as 1,4,24")
        return ",".join(f"{h:g}" for h in hours)

    @field_validator("portal_name")
    @classmethod
    def _portal_name(cls, value: str) -> str:
        value = " ".join(value.split())
        if any(ch in value for ch in "<>{}"):
            raise ValueError("must be plain text")
        return value

    @field_validator("public_host")
    @classmethod
    def _public_host(cls, value: str) -> str:
        import ipaddress
        import re

        value = value.strip().lower().rstrip(".")
        if not value:
            return ""
        try:
            return str(ipaddress.ip_address(value.strip("[]")))
        except ValueError:
            pass
        label = r"(?!-)[a-z0-9-]{1,63}(?<!-)"
        if len(value) > 253 or not re.fullmatch(rf"{label}(\.{label})*", value):
            raise ValueError("must be a host name such as server.example.com, or an IP address")
        return value

    @field_validator("proxy_listen")
    @classmethod
    def _proxy_listen(cls, value: str) -> str:
        import ipaddress

        try:
            return str(ipaddress.ip_address(value.strip().strip("[]")))
        except ValueError:
            raise ValueError("must be an IP address, such as 127.0.0.1") from None

    @field_validator("proxy_client_ip_header")
    @classmethod
    def _proxy_client_ip_header(cls, value: str) -> str:
        import re

        value = value.strip()
        if value and not re.fullmatch(r"[A-Za-z0-9-]{1,64}", value):
            raise ValueError("must be a header name such as X-Real-IP")
        return value

    # ------------------------------------------------------------------ update triggers (plugins)
    update_triggers: str = Field(
        "polling,github-app",
        description='What starts code updates, comma-separated: "polling", "github-app" (the GitHub App\'s webhook), '
        '"github-webhook" (one webhook per repository).',
    )
    github_webhook_secret: str = Field(
        "", description="github-webhook: the secret entered on GitHub (20 or more random characters)."
    )

    # ------------------------------------------------------------------ storage, sign-in, mail (plugins)
    storage: str = Field("sqlite", description='Where the panel keeps its own data: "sqlite".')
    auth: str = Field("local", description='How user names and passwords are checked: "local" (the panel\'s accounts).')
    second_factors: str = Field(
        "email,totp", description='Second factors offered at sign-in, comma-separated: "email", "totp" or both.'
    )
    require_second_factor: Literal["none", "admins", "everyone"] = Field(
        "admins",
        description='Who must use a second factor: "none", "admins" (super admins and administrators) or "everyone". '
        "An account in that group without one can only set one up after signing in.",
    )
    super_admin_requires_authenticator: bool = Field(
        True,
        description="A super admin must have the authenticator app (TOTP), not only a passkey or the e-mail code: one "
        "without it can only set it up after signing in, and cannot remove it. Passkeys and the e-mail code stay "
        "optional extras. Off: super admins follow REQUIRE_SECOND_FACTOR like everyone else.",
    )
    totp_clock_window_steps: int = Field(
        1,
        ge=0,
        le=2,
        description="Authenticator app codes: how many 30-second steps before and after the current one are also "
        "accepted, for a phone whose clock is a little off (0 to 2). 0: only the current code; 1 (default): also the "
        "one before and the one after. Each code still works only once.",
    )
    mailer: str = Field("smtp", description='How the panel sends e-mail: "smtp" or "none".')
    mail_from: str = Field("", description="Sender of the panel's e-mails, e.g. Sudoo.sh <no-reply@example.com>.")
    smtp_host: str = Field("", description="smtp: the mail server; empty: no e-mail (and no e-mail codes).")
    smtp_port: int = Field(587, description="smtp: port (587 for STARTTLS, 465 for SSL).")
    smtp_security: Literal["starttls", "ssl", "none"] = Field("starttls", description="smtp: encryption.")
    smtp_username: str = Field("", description="smtp: user name, usually the full e-mail address.")
    smtp_password: str = Field("", description="smtp: password or app password.")
    mail_templates_dir: str = Field(
        "", description="Folder with a layout.html that replaces the built-in frame of every e-mail."
    )
    invitation_hours: int = Field(
        72, ge=1, le=720, description="Hours an invitation link works before it expires (it works once)."
    )
    invitation_password_fallback: Literal["no_mail", "always", "never"] = Field(
        "no_mail",
        description="When administrators may set a new account's password instead of inviting the person by e-mail: "
        '"no_mail" (only while e-mail is not set up), "always" or "never".',
    )
    access_request_domains: str = Field(
        "",
        description="E-mail domains (comma separated, such as example.com) whose people may ask for an account at "
        "/request-access: they confirm their address, then an administrator approves or rejects. Empty: off, and "
        "everyone is invited instead.",
    )
    invitations_per_hour: int = Field(
        20, ge=1, description="Invitations one administrator may send (new or again) per hour."
    )
    sub_address_policy: Literal["allow", "flag", "refuse"] = Field(
        "allow",
        description="What the panel does with a sub-addressed e-mail address (name+tag@example.com, which reaches the "
        'inbox of name@example.com) in invitations, access requests, e-mail changes and GitHub sign-ups: "allow" (as '
        'any address), "flag" (accepted; the account is marked, audit-logged and the super admins are told) or '
        '"refuse" (refused, as is an address that reaches the same inbox as an existing account).',
    )
    sub_address_domains: str = Field(
        "",
        description="E-mail domains (comma separated) SUB_ADDRESS_POLICY applies to. Empty: every domain.",
    )
    sub_address_separators: str = Field(
        "+",
        pattern=r"^[+\-_=]{1,4}$",
        description='The characters that start the tag of a sub-address: "+" (default); add "-" for providers that '
        "use it (then jane-doe@ counts as jane@). One to four of + - _ =.",
    )
    access_rule_wrong_codes: int = Field(
        5,
        ge=1,
        le=100,
        description="Wrong confirmation codes one person may send for one instance's access rules "
        "within the minutes below before further tries are refused.",
    )
    access_rule_wrong_codes_minutes: int = Field(
        10, ge=1, le=1440, description="The minutes the wrong access-rule codes are counted over (and the wait)."
    )
    recovery_codes_count: int = Field(
        10, ge=4, le=20, description="Recovery codes made for an account that uses an authenticator app."
    )
    passkeys: bool = Field(
        False,
        description="Let people add passkeys (a fingerprint, face or PIN on their device or password manager) to sign "
        "in and as a second factor. Off: no new passkey can be added; passkeys already added keep working.",
    )
    passkeys_max_per_account: int = Field(
        10, ge=1, le=10, description="Passkeys one account may have at most (1 to 10)."
    )
    sign_in_email: bool = Field(
        True,
        description="E-mail people each time their account signs in (when e-mail is set up). This is a security notice: "
        "off, nobody is told of a sign-in they did not make.",
    )
    sign_in_email_opt_out: bool = Field(
        True, description="People may turn the sign-in e-mail off for their own account."
    )
    sign_in_email_when: Literal["new_device", "every"] = Field(
        "new_device",
        description='When the sign-in e-mail goes: "new_device" (only for a browser the account has not signed in '
        'from before; the first device of an account is recorded without an e-mail) or "every" (at each sign-in).',
    )
    sign_in_known_devices: int = Field(
        20,
        ge=1,
        le=200,
        description="Devices remembered per account for the sign-in e-mail (1 to 200); the oldest go first.",
    )
    device_cookie_days: int = Field(
        400, ge=1, le=3650, description="Days the browser keeps its device cookie (1 to 3650), renewed at each sign-in."
    )
    sign_in_methods: str = Field(
        "password,github",
        description='How accounts sign in unless an administrator chose otherwise for one, comma-separated: "password", '
        '"email_code" (a code sent by e-mail, no password) and "github" (Continue with GitHub).',
    )
    client_sign_in_methods: str = Field(
        "email_code",
        description="The same for client accounts (people invited to follow their projects): by default a code sent "
        "by e-mail.",
    )
    email_code_sign_in: bool = Field(
        True,
        description="Offer Send me a code on the sign-in page (when e-mail is set up), for the accounts that may use "
        "it.",
    )
    email_code_sends_per_hour: int = Field(
        10, ge=1, le=1000, description="Sign-in codes by e-mail one address (IP) may ask for per hour."
    )
    email_code_sends_per_hour_per_account: int = Field(
        10,
        ge=1,
        le=1000,
        description="Sign-in codes by e-mail one account may be sent per hour, from all addresses together. Over "
        "it, no new code is sent (the answer to the person is the same), so an account's mailbox cannot be flooded.",
    )
    github_sign_in: bool = Field(
        False,
        description="Offer Continue with GitHub on the sign-in page. Needs the panel's GitHub App (GitHub page) with "
        "the panel's /login/github address as a callback URL.",
    )
    github_sign_in_orgs: str = Field(
        "",
        description="GitHub organisations, comma-separated, whose members may sign in with GitHub without an "
        "invitation; their account is created at the first sign-in. Empty: only people with an account or invitation.",
    )
    github_sign_in_role: Literal["member", "viewer", "developer", "maintainer", "admin"] = Field(
        "member",
        description="The panel role of an account created for a member of GITHUB_SIGN_IN_ORGS. Member: no rights by "
        "itself; each project's role comes from GitHub or from its Access tab.",
    )
    github_sign_in_skips_second_factor: bool = Field(
        False,
        description="Accept GitHub's own two-factor authentication in place of the panel's second factor, for people "
        "whose GitHub account has it on.",
    )
    github_access_from_repositories: bool = Field(
        True,
        description="For accounts linked to GitHub (except administrators), a project's role follows their "
        "permission on its repository: admin gives Admin, maintain Maintainer, write Developer, triage or read "
        "Tester, none nothing. Only with GITHUB_SIGN_IN.",
    )
    github_access_check_minutes: int = Field(
        15, ge=1, le=1440, description="How often repository permissions and GitHub team members are read again."
    )
    github_read_role: Literal["viewer", "tester"] = Field(
        "viewer",
        description="The project role GitHub's read permission gives, for projects made from now on: viewer (can see "
        "the project) or tester (can also open Odoo on staging and development with Connect). Projects made earlier "
        "keep tester until a project Admin changes it on the project's Access tab.",
    )
    project_access_model: Literal["project_roles", "legacy"] = Field(
        "project_roles",
        description='The access model of new projects: "project_roles" (Viewer, Tester, Developer, Maintainer, '
        'Admin, per stage) or "legacy" (the panel role limited by the project\'s grant, the same in every stage).',
    )
    access_emails: bool = Field(
        True, description="E-mail people when they get access to a project, when their role changes, and when it ends."
    )
    role_change_emails: bool = Field(
        True,
        description="E-mail people when their panel role is raised or lowered: the old and new role, who changed it, "
        "what they can now do or can no longer do, and that they must sign in again.",
    )
    access_requests: bool = Field(
        True, description="People may ask a project's admins for temporary access (a higher role in one stage)."
    )
    access_request_max_hours: int = Field(
        8, ge=1, le=168, description="The longest temporary access that can be asked for, in hours."
    )
    access_review: bool = Field(
        True, description="E-mail each project's admins, every ACCESS_REVIEW_DAYS, who has access to it."
    )
    access_review_days: int = Field(30, ge=1, le=365, description="Days between two access reviews of a project.")
    brand_color: str = Field(
        "#714B67", pattern=r"^#[0-9A-Fa-f]{6}$", description="Accent colour of e-mails, as #RRGGBB."
    )
    default_language: Literal["en", "ar"] = Field(
        "en",
        description="Language for accounts that have not chosen one, e-mails to an address without an account and chat "
        'channels: "en" or "ar".',
    )
    tours_enabled: bool = Field(
        True,
        description="Show the guided tours in the web app; off: no tour starts by itself or from Help, for everyone.",
    )
    # ------------------------------------------------------------------ the interface layout (ui_layout.py, docs/ADMIN_GUIDE.md "Customise the interface")
    ui_customisation: bool = Field(
        True,
        description="Those with the ui.customise right may hide, rename and reorder menu items, list columns, page "
        "sections and tabs for everyone or chosen roles (presentation only: no right changes); off: no layout rule "
        "applies and nobody may change them (the rules are kept).",
    )
    ui_customisation_roles: Literal["super_admins", "admins"] = Field(
        "super_admins",
        description='Who holds the ui.customise right: "super_admins" (super admins only) or "admins" (and '
        "administrators).",
    )
    ui_customisation_max_kb: int = Field(
        64, ge=4, le=1024, description="Largest size of the interface layout (and of a file imported), in KB."
    )
    ui_customisation_versions: int = Field(
        50, ge=1, le=1000, description="Earlier versions of the interface layout kept for going back; the oldest go."
    )
    ui_customisation_name_max: int = Field(
        60, ge=1, le=200, description="Longest new name of a menu item, group, section or tab, in characters."
    )
    ui_customisation_import_confirm: bool = Field(
        True,
        description='Importing an interface layout from a file asks "Confirm it\'s you" first; off: the right alone.',
    )
    panel_text_selection: bool = Field(
        False,
        description="Let people select and copy the text of the web app. Off (the default): page text cannot be "
        "selected, except code, addresses, tokens, form fields, logs and tables of identifiers.",
    )
    panel_context_menu: bool = Field(
        True,
        description="A right click on a project, a branch, an instance, a backup or another row with actions opens "
        "those actions. Off: the browser's own menu everywhere.",
    )
    panel_effects: bool = Field(
        True,
        description="The extra interface effects of the web app (a card tilting under the pointer, labels and figures "
        "rolling to their new state, menus growing out of their button, a burst on a star). Off: the plain motion "
        "only. People who ask their device for reduced motion never get them.",
    )
    visual_effects: bool = Field(
        True,
        description="Allow visual effects (snow, leaves) on this panel. Nothing shows until a super admin installs an "
        "effect on the Plugins page and turns it on, and each person can turn it off for themselves. Off: no effect "
        "shows for anyone.",
    )
    visual_effects_default: bool = Field(
        True,
        description="Show the effect that is turned on to people who have not chosen in My account. Off: only those "
        "who turn effects on for themselves see it.",
    )
    visual_effects_strength: int = Field(
        100,
        ge=10,
        le=150,
        description="How strong an effect is when its administrator has not chosen, in percent of what its author "
        "made. Each effect has its own strength on the Plugins page.",
    )
    visual_effects_max_particles: int = Field(
        220,
        ge=10,
        le=600,
        description="Most particles an effect draws at once in one browser window, however large the window is. "
        "Phones and small windows get fewer.",
    )
    visual_effects_frame_ms: int = Field(
        4,
        ge=1,
        le=12,
        description="How long an effect may take to draw one frame, in milliseconds. When a browser needs longer, the "
        "effect draws fewer particles, then stops moving.",
    )
    visual_effects_min_fps: int = Field(
        30,
        ge=0,
        le=60,
        description="Fewest frames a second a page should get while a visual effect moves. A browser that keeps getting "
        "fewer draws less of the effect, step by step, and takes a step back that did not help. 0: only the time for one "
        "frame counts.",
    )
    visual_effects_max_density: int = Field(
        160,
        ge=10,
        le=400,
        description="Most particles per million pixels an effect may ask for. The panel refuses an effect that asks "
        "for more.",
    )
    visual_effects_max_images: int = Field(
        4, ge=0, le=16, description="Most pictures an effect may use. 0: only effects without pictures."
    )
    visual_effects_max_image_kb: int = Field(
        64, ge=4, le=512, description="Largest picture an effect may use, in KB. Only still PNG pictures are accepted."
    )
    visual_effects_max_image_px: int = Field(
        256, ge=16, le=1024, description="Widest and tallest a picture of an effect may be, in pixels."
    )
    visual_effects_play: bool = Field(
        True,
        description="Let people play with an effect's snow, where the effect allows it: brush it with the pointer, roll "
        "and throw snowballs, build a snowman. Links, buttons, fields and text always come first, and each "
        "person can switch it off in My account. Off: the snow only lies there.",
    )
    visual_effects_max_snow: int = Field(
        34,
        ge=4,
        le=60,
        description="Deepest the snow on a card may lie, in pixels, whatever the effect asks for. It never reaches words "
        "or controls above the card.",
    )
    visual_effects_max_balls: int = Field(
        14,
        ge=0,
        le=40,
        description="Most snowballs in one browser window; a new one then takes the place of the oldest. 0: no snowballs.",
    )
    visual_effects_max_grains: int = Field(
        700,
        ge=0,
        le=2000,
        description="Most grains of loose snow in the air at once in one browser window, from brushing and bursting "
        "snowballs. A slow browser gets fewer.",
    )
    colour_plugins: bool = Field(
        True,
        description="Allow colour plugins (another colouring of the web app) on this panel. Nothing changes until a "
        "super admin installs one on the Plugins page and turns it on, and each person can turn it off for "
        "themselves. Off: everyone sees the panel's own colours.",
    )
    colour_plugins_default: bool = Field(
        True,
        description="Show the colour plugin that is turned on to people who have not chosen in My account. Off: only "
        "those who turn it on for themselves see it.",
    )
    colour_plugins_dark: int = Field(
        100,
        ge=0,
        le=150,
        description="How strong a colour plugin is in dark mode when its administrator has not chosen, in percent of "
        "what its author made. 0: the panel's own colours in dark mode.",
    )
    colour_plugins_light: int = Field(
        100,
        ge=0,
        le=150,
        description="How strong a colour plugin is in light mode when its administrator has not chosen, in percent of "
        "what its author made. 0: the panel's own colours in light mode.",
    )
    overview_recent_activity: bool = Field(
        False,
        description="Show the last audit events on the Overview. Off (the default): the Overview shows none and the "
        "API sends none for it; the Audit log page is not affected.",
    )
    account_pictures: bool = Field(
        True,
        description="Profile pictures for people: each person may set one (PNG, JPEG, WebP or SVG) and the panel shows "
        "it wherever their initials were. Off: the panel shows and sends none, and accepts none (the pictures stay "
        "stored).",
    )
    account_picture_max_kb: int = Field(
        512,
        ge=16,
        le=2048,
        description="The largest profile picture, in kilobytes (as it is uploaded).",
    )
    account_picture_min_px: int = Field(
        64,
        ge=16,
        le=512,
        description="The smallest profile picture, in pixels on a side (a PNG, JPEG or WebP; it must be square).",
    )
    account_picture_max_px: int = Field(
        1024,
        ge=64,
        le=4096,
        description="The largest profile picture, in pixels on a side (a PNG, JPEG or WebP).",
    )
    licence_required_version: str = Field(
        "1.0",
        pattern=r"^\d{1,3}\.\d{1,3}$",
        description="Oldest version of the Sudoo.sh Licence Agreement that counts: while no super admin has accepted "
        "it (or a later one), the next super admin to sign in must accept it before anything else. Instances keep "
        "running. It cannot be newer than the version this release bundles.",
    )
    link_deadline_days: int = Field(
        7,
        ge=1,
        le=365,
        description="Days after the panel's first run to link it to a Sudoo.sh account (Settings, Marketplace). "
        "Until then super admins and administrators see a banner; after that, while it is not linked, no new "
        "instances, no stage changes into production and no updates or deploys. Instances keep serving and backups "
        "keep running. The first run is recorded once and never changes.",
    )

    # ------------------------------------------------------------------ limits
    rate_limiter: str = Field(
        "memory", description='Where request counts are kept: "memory" (the panel\'s storage with PANEL_WORKERS > 1).'
    )
    rate_limit_reads_per_minute: int = Field(
        600, ge=0, description="Requests that read, per minute, per signed-in user or address; 0: no limit."
    )
    rate_limit_changes_per_minute: int = Field(
        60, ge=0, description="Requests that change something, per minute, per user or address; 0: no limit."
    )
    max_concurrent_requests: int = Field(
        8,
        ge=0,
        le=64,
        description="Requests the panel works on at once (web/admission.py); the next ones wait their turn. 0: no "
        "limit. The panel is one process: more at once only makes each slower.",
    )
    request_queue_seconds: float = Field(
        10,
        ge=1,
        le=120,
        description='Seconds a request waits for its turn before it is answered 503 "busy, try again" with '
        "Retry-After, nothing done.",
    )
    max_instances: int = Field(0, ge=0, description="Instances on this server at most; 0: no limit.")
    max_instances_per_user: int = Field(0, ge=0, description="Instances one user (or API token) may own; 0: no limit.")
    create_cooldown_minutes: float = Field(
        0, ge=0, description="Minutes a user must wait between two creations; 0: no wait."
    )
    apps_max_versions: int = Field(
        10,
        ge=1,
        le=50,
        description="Odoo versions one call of the module picker's list of apps (GET /odoo-apps) may name at most; "
        "the picker names the versions a starter data template or an instance is meant for.",
    )
    max_initial_modules: int = Field(
        200,
        ge=1,
        le=2000,
        description="Modules one may choose to install in a new instance's database at most (the module picker of "
        "New instance and Create instance; Odoo installs their dependencies too).",
    )

    # ------------------------------------------------------------------ capacity (instances/capacity.py)
    capacity_reserve_mb: int = Field(
        1024,
        ge=0,
        description="Memory kept free for the operating system and the server's own services, in MB (added to "
        "capacity_reserve_percent of the server's memory).",
    )
    capacity_reserve_percent: float = Field(
        10,
        ge=0,
        le=90,
        description="Memory kept free for the operating system and the server's own services, in % of the server's.",
    )
    capacity_instance_memory_mb: int = Field(
        700,
        ge=50,
        description="Memory one running instance is counted with while none has been measured yet, in MB.",
    )
    capacity_warning_percent: float = Field(
        85,
        ge=10,
        le=100,
        description="Server memory use, in %, from which the dashboard warns that instances may slow down.",
    )
    max_running_instances: int = Field(
        0,
        ge=0,
        description="Instances running at once at most: creating or starting one more is refused; 0: never refused, "
        "only warned. Production instances are never refused by it.",
    )
    slot_store_wait_seconds: int = Field(
        5,
        ge=1,
        le=9,
        description="Seconds a start waits to check the running limit and record that it holds a slot, or a job "
        "waits to record that it ended, before the start is refused (try again) or the record is retried. Raise it "
        "only if the database is slow.",
    )
    capacity_queue: bool = Field(
        False,
        description="When a running-instances limit is reached, a new non-production instance or a start waits in "
        "line and starts by itself when there is room, instead of being refused. Production is never queued.",
    )
    max_running_non_production_per_user: int = Field(
        0,
        ge=0,
        le=1000,
        description="Non-production instances one person may have running or starting at once (the ones they "
        "created); one more is refused. 0: no limit. An administrator can set another number for a person on "
        "their page. Production instances are never counted or refused.",
    )

    show_resource_figures: bool = Field(
        True,
        description="Show administrators the resource figures (processor, memory, requests, disk, response time and "
        "the server charts) on project, branch and instance cards, the Overview and an instance's page. Only "
        "administrators ever see them; off: nobody does, administrators included. The figures are left out of the "
        "API and the live stream too, not only hidden on screen.",
    )

    # ------------------------------------------------------------------ the project list (web/v1/projects.py)
    project_pins: bool = Field(
        True,
        description="Let each person pin projects with a star; pinned projects come first in their lists. Off: no "
        "stars, and the lists ignore pins (they are kept on each account for when it is on again).",
    )
    project_pins_max: int = Field(
        50, ge=1, le=500, description="Projects one person may pin at most; one more is refused."
    )
    project_tags_max: int = Field(
        8,
        ge=0,
        le=30,
        description="Tags an administrator may give one project (groups to filter the project list by); 0: no tags "
        "at all (the lists show none, and none can be set; tags already given are kept).",
    )
    project_card_people: int = Field(
        4,
        ge=0,
        le=12,
        description="People with access shown on a project's card (their initials; a + with the number of the "
        "others). Panel administrators, who see every project, are not counted. 0: none shown, and the API sends "
        "none.",
    )
    project_health_dot: bool = Field(
        True,
        description="Show a health dot on each project (green, amber or red, from its production instance's state "
        "and checks), with what it is based on.",
    )
    project_quick_actions: bool = Field(
        True,
        description="Show quick actions on each project card (open Odoo, deploy, logs, settings), each only to "
        "those who may do it. Off: the card only opens the project.",
    )
    health_score: bool = Field(
        True,
        description="Show each project's health score (0-100 and a colour) on the project list, the Overview and "
        "its Status tab, with the three things to fix first.",
    )
    health_weight_backups: int = Field(
        20,
        ge=0,
        le=100,
        description="Weight in the health score of the age of the last backup; 0 leaves it out.",
    )
    health_weight_restore_test: int = Field(
        10,
        ge=0,
        le=100,
        description="Weight in the health score of the last successful restore of production's data (a staging "
        "rebuild from production); 0 leaves it out.",
    )
    health_weight_code_checks: int = Field(
        10,
        ge=0,
        le=100,
        description="Weight in the health score of the result of the production branch's latest build and its "
        "tests; 0 leaves it out.",
    )
    health_weight_errors: int = Field(
        15,
        ge=0,
        le=100,
        description="Weight in the health score of the share of requests answered with an error over the last "
        "hour; 0 leaves it out.",
    )
    health_weight_response_time: int = Field(
        10,
        ge=0,
        le=100,
        description="Weight in the health score of the average response time over the last hour; 0 leaves it out.",
    )
    health_weight_growth: int = Field(
        5,
        ge=0,
        le=100,
        description="Weight in the health score of disk use against the storage quota and the growth of the "
        "database and files; 0 leaves it out.",
    )
    health_weight_certificate: int = Field(
        10,
        ge=0,
        le=100,
        description="Weight in the health score of the days left on the certificates of the instance's own "
        "domains; 0 leaves it out.",
    )
    health_weight_odoo_version: int = Field(
        10,
        ge=0,
        le=100,
        description="Weight in the health score of whether the instance's Odoo version is still supported; 0 "
        "leaves it out.",
    )
    health_weight_updates: int = Field(
        5,
        ge=0,
        le=100,
        description="Weight in the health score of a newer Odoo waiting or a failed update; 0 leaves it out.",
    )
    health_weight_scheduled_actions: int = Field(
        5,
        ge=0,
        le=100,
        description="Weight in the health score of scheduled actions that failed in Odoo; 0 leaves it out.",
    )
    health_backup_hours: float = Field(
        26.0,
        ge=1,
        le=720,
        description="A backup up to this many hours old keeps full points; the points fall to none at four times "
        "as old.",
    )
    health_restore_test_days: int = Field(
        30,
        ge=1,
        le=365,
        description="A successful restore of production's data (a staging rebuild from production) up to this many "
        "days old keeps full points; none at three times as old, or when there was none.",
    )
    health_error_percent: float = Field(
        5.0,
        ge=0.1,
        le=100,
        description="The error rate (share of requests answered with a 5xx error) at which the errors signal has "
        "no points left.",
    )
    health_response_ms: int = Field(
        800,
        ge=50,
        le=60000,
        description="An average response time up to this many milliseconds keeps full points; none at four times "
        "as long.",
    )
    health_growth_percent: float = Field(
        10.0,
        ge=1,
        le=1000,
        description="Growth of the database and files over a week up to this percentage keeps full points; none at "
        "five times as much.",
    )
    health_certificate_days: int = Field(
        21,
        ge=1,
        le=365,
        description="A certificate with at least this many days left keeps full points; none when it has expired.",
    )
    health_supported_odoo_versions: int = Field(
        3,
        ge=1,
        le=10,
        description="How many of the newest Odoo versions are supported: the newer ones keep full points, the "
        "oldest of them 60, older none.",
    )
    health_green: int = Field(
        80,
        ge=1,
        le=100,
        description="A score from this value up is green.",
    )
    health_amber: int = Field(
        50,
        ge=0,
        le=100,
        description="A score from this value up (and below green) is amber; lower is red.",
    )
    health_record_minutes: int = Field(
        60,
        ge=5,
        le=1440,
        description="How often each project's score is recorded for its history.",
    )
    health_history_days: int = Field(
        90,
        ge=1,
        le=730,
        description="Days of each project's score history kept (its chart).",
    )
    health_cache_minutes: int = Field(
        15,
        ge=1,
        le=1440,
        description="How long the failed scheduled actions read from a production database are reused before they "
        "are read again.",
    )

    # ------------------------------------------------------------------ resources (instances/resources.py)
    # Priority under load, by stage: weights that only act when instances compete for the processor or memory.
    # Applied to an instance's Odoo and database containers when it next starts (or when its resources are applied).
    priority_cpu_weight_production: int = Field(4096, ge=2, le=262144, description=_cpu_weight("production"))
    priority_cpu_weight_staging: int = Field(2048, ge=2, le=262144, description=_cpu_weight("staging"))
    priority_cpu_weight_development: int = Field(1024, ge=2, le=262144, description=_cpu_weight("development"))
    priority_oom_score_production: int = Field(0, ge=-999, le=1000, description=_oom_score("production"))
    priority_oom_score_staging: int = Field(300, ge=-999, le=1000, description=_oom_score("staging"))
    priority_oom_score_development: int = Field(600, ge=-999, le=1000, description=_oom_score("development"))
    priority_memory_reservation_production: str = Field(
        "1g", pattern=MEMORY_PATTERN, description=_reservation("production", "Odoo")
    )
    priority_db_memory_reservation_production: str = Field(
        "512m", pattern=MEMORY_PATTERN, description=_reservation("production", "database")
    )
    priority_memory_reservation_staging: str = Field(
        "0", pattern=MEMORY_PATTERN, description=_reservation("staging", "Odoo")
    )
    priority_db_memory_reservation_staging: str = Field(
        "0", pattern=MEMORY_PATTERN, description=_reservation("staging", "database")
    )
    priority_memory_reservation_development: str = Field(
        "0", pattern=MEMORY_PATTERN, description=_reservation("development", "Odoo")
    )
    priority_db_memory_reservation_development: str = Field(
        "0", pattern=MEMORY_PATTERN, description=_reservation("development", "database")
    )
    # Default limits of each stage (an admin can override them per instance). 0 everywhere: not set, so no limit
    # (containers) or Odoo's own default (odoo.conf). Unlimited by default.
    production_odoo_workers: int = Field(0, ge=0, le=256, description=_limit("production", "workers"))
    production_odoo_cron_threads: int = Field(0, ge=-1, le=64, description=_limit("production", "cron_threads"))
    production_odoo_limit_request: int = Field(
        0, ge=0, le=2147483647, description=_limit("production", "limit_request")
    )
    production_odoo_limit_memory_soft_mb: int = Field(
        0, ge=0, le=1048576, description=_limit("production", "memory_soft")
    )
    production_odoo_limit_memory_hard_mb: int = Field(
        0, ge=0, le=1048576, description=_limit("production", "memory_hard")
    )
    production_odoo_limit_time_cpu: int = Field(0, ge=0, le=86400, description=_limit("production", "time_cpu"))
    production_odoo_limit_time_real: int = Field(0, ge=0, le=86400, description=_limit("production", "time_real"))
    production_odoo_memory_limit: str = Field(
        "0", pattern=MEMORY_PATTERN, description=_limit("production", "odoo_memory")
    )
    production_odoo_cpu_limit: float = Field(0, ge=0, le=1024, description=_limit("production", "odoo_cpu"))
    production_db_memory_limit: str = Field("0", pattern=MEMORY_PATTERN, description=_limit("production", "db_memory"))
    production_db_cpu_limit: float = Field(0, ge=0, le=1024, description=_limit("production", "db_cpu"))
    production_odoo_limit_time_real_cron: int = Field(
        0, ge=0, le=86400, description=_limit("production", "time_real_cron")
    )
    production_db_max_connections: int = Field(0, ge=0, le=10000, description=_limit("production", "db_connections"))
    staging_odoo_workers: int = Field(0, ge=0, le=256, description=_limit("staging", "workers"))
    staging_odoo_cron_threads: int = Field(0, ge=-1, le=64, description=_limit("staging", "cron_threads"))
    staging_odoo_limit_request: int = Field(0, ge=0, le=2147483647, description=_limit("staging", "limit_request"))
    staging_odoo_limit_memory_soft_mb: int = Field(0, ge=0, le=1048576, description=_limit("staging", "memory_soft"))
    staging_odoo_limit_memory_hard_mb: int = Field(0, ge=0, le=1048576, description=_limit("staging", "memory_hard"))
    staging_odoo_limit_time_cpu: int = Field(0, ge=0, le=86400, description=_limit("staging", "time_cpu"))
    staging_odoo_limit_time_real: int = Field(0, ge=0, le=86400, description=_limit("staging", "time_real"))
    staging_odoo_memory_limit: str = Field("0", pattern=MEMORY_PATTERN, description=_limit("staging", "odoo_memory"))
    staging_odoo_cpu_limit: float = Field(0, ge=0, le=1024, description=_limit("staging", "odoo_cpu"))
    staging_db_memory_limit: str = Field("0", pattern=MEMORY_PATTERN, description=_limit("staging", "db_memory"))
    staging_db_cpu_limit: float = Field(0, ge=0, le=1024, description=_limit("staging", "db_cpu"))
    staging_odoo_limit_time_real_cron: int = Field(0, ge=0, le=86400, description=_limit("staging", "time_real_cron"))
    staging_db_max_connections: int = Field(0, ge=0, le=10000, description=_limit("staging", "db_connections"))
    development_odoo_workers: int = Field(0, ge=0, le=256, description=_limit("development", "workers"))
    development_odoo_cron_threads: int = Field(0, ge=-1, le=64, description=_limit("development", "cron_threads"))
    development_odoo_limit_request: int = Field(
        0, ge=0, le=2147483647, description=_limit("development", "limit_request")
    )
    development_odoo_limit_memory_soft_mb: int = Field(
        0, ge=0, le=1048576, description=_limit("development", "memory_soft")
    )
    development_odoo_limit_memory_hard_mb: int = Field(
        0, ge=0, le=1048576, description=_limit("development", "memory_hard")
    )
    development_odoo_limit_time_cpu: int = Field(0, ge=0, le=86400, description=_limit("development", "time_cpu"))
    development_odoo_limit_time_real: int = Field(0, ge=0, le=86400, description=_limit("development", "time_real"))
    development_odoo_memory_limit: str = Field(
        "0", pattern=MEMORY_PATTERN, description=_limit("development", "odoo_memory")
    )
    development_odoo_cpu_limit: float = Field(0, ge=0, le=1024, description=_limit("development", "odoo_cpu"))
    development_db_memory_limit: str = Field(
        "0", pattern=MEMORY_PATTERN, description=_limit("development", "db_memory")
    )
    development_db_cpu_limit: float = Field(0, ge=0, le=1024, description=_limit("development", "db_cpu"))
    development_odoo_limit_time_real_cron: int = Field(
        0, ge=0, le=86400, description=_limit("development", "time_real_cron")
    )
    development_db_max_connections: int = Field(0, ge=0, le=10000, description=_limit("development", "db_connections"))

    # The most project owners may set (projects.resources), per project or per branch; 0: no maximum.
    resources_max_odoo_workers: int = Field(
        8,
        ge=0,
        le=256,
        description="The most Odoo HTTP workers a project owner may set, per project or per branch (projects.resources), "
        "and an administrator may set for one instance (instances.resources). Stage defaults are not bound by it. 0: no "
        "maximum.",
    )
    resources_max_odoo_limit_request: int = Field(0, ge=0, le=2147483647, description=_maximum("requests per worker"))
    resources_max_odoo_cron_threads: int = Field(4, ge=0, le=64, description=_maximum("cron workers"))
    resources_max_odoo_limit_memory_soft_mb: int = Field(
        2048, ge=0, le=1048576, description=_maximum("the memory per worker before recycling", ", in MB")
    )
    resources_max_odoo_limit_memory_hard_mb: int = Field(
        2560, ge=0, le=1048576, description=_maximum("the memory per worker", ", in MB")
    )
    resources_max_odoo_limit_time_cpu: int = Field(
        600, ge=0, le=86400, description=_maximum("the processor time per request", ", in seconds")
    )
    resources_max_odoo_limit_time_real: int = Field(
        600, ge=0, le=86400, description=_maximum("the HTTP timeout", ", in seconds")
    )
    resources_max_odoo_limit_time_real_cron: int = Field(
        3600, ge=0, le=86400, description=_maximum("the scheduled actions timeout", ", in seconds")
    )
    resources_max_odoo_memory_limit: str = Field(
        "16g", pattern=MEMORY_PATTERN, description=_maximum("Odoo's memory", " (as 512m or 4g)")
    )
    resources_max_odoo_cpu_limit: float = Field(8, ge=0, le=1024, description=_maximum("Odoo's cores"))
    resources_max_db_memory_limit: str = Field(
        "8g", pattern=MEMORY_PATTERN, description=_maximum("the database's memory", " (as 512m or 4g)")
    )
    resources_max_db_cpu_limit: float = Field(4, ge=0, le=1024, description=_maximum("the database's cores"))
    resources_max_db_max_connections: int = Field(200, ge=0, le=10000, description=_maximum("the database connections"))
    resources_computed_limits: bool = Field(
        True,
        description="With Odoo workers set (a stage default, a project, a branch or an instance), give Odoo a memory and processor "
        "limit computed from them when none is set: resources_base_memory_mb + (workers + cron workers) x memory per worker before "
        "recycling, and max(1, workers) cores. A limit set anywhere wins.",
    )
    resources_base_memory_mb: int = Field(
        512, ge=0, le=65536, description="Odoo's memory beside its workers, in MB, in the computed limit."
    )
    resource_sizes: str = Field(
        "Small=1:1g, Medium=2:2g, Large=4:4g",
        description="Named sizes for an instance's Odoo container, as a shortcut in the Resources card: "
        "name=cores:memory, separated by commas (for example Small=1:1g, Medium=2:2g). A size only fills "
        "ODOO_CPU_LIMIT and ODOO_MEMORY_LIMIT; nothing is applied until the form is applied.",
    )
    resources_reservation_check: bool = Field(
        True,
        description="Refuse a resources change, or a new instance, that raises the memory reserved by all instances "
        "above what the server can spare for them (capacity's usable memory). Lowering is always allowed.",
    )
    capacity_overcommit: float = Field(
        0.5,
        ge=0,
        le=1,
        description="Share of the memory of staging and development instances counted as reserved (they pause "
        "when unused); production always counts fully.",
    )
    # Right-size advice (instances/right_size.py): what an instance's limits could be, from its measured peaks.
    right_size_advice: bool = Field(
        True,
        description="Say in an instance's Resources card when a memory or processor limit is far above its measured "
        "peak or nearly reached, and which value would fit. Advice only: nothing is changed until a person applies it. "
        "Off: nothing is said, and no peaks are kept for it.",
    )
    right_size_period_days: int = Field(
        30,
        ge=1,
        le=90,
        description="How many days of hourly peaks are kept and looked at for the right-size advice; older ones are "
        "removed. The days it needs before advising are never more than these.",
    )
    right_size_min_days: int = Field(
        7,
        ge=1,
        le=90,
        description="Days a staging or development instance is measured with the same limits before anything is "
        "advised; a change of its limits starts them again.",
    )
    right_size_min_days_production: int = Field(
        14, ge=1, le=90, description="The same days for a production instance, which is advised more carefully."
    )
    right_size_measured_percent: float = Field(
        80,
        ge=1,
        le=95,
        description="Share of that time the instance must have run and been measured, in percent. An instance that "
        "sleeps, or was off, for more than the rest gets no advice.",
    )
    right_size_margin_percent: float = Field(
        25,
        ge=0,
        le=400,
        description="Room added above the measured peak in the value advised for staging and development, in percent.",
    )
    right_size_margin_percent_production: float = Field(
        50,
        ge=0,
        le=400,
        description="Room added above the measured peak in the value advised for production, in percent.",
    )
    right_size_nearly_full_percent: float = Field(
        90,
        ge=50,
        le=100,
        description="Share of its limit from which a peak counts as nearly reached and a higher limit is advised, in "
        "percent.",
    )
    right_size_saving_percent: float = Field(
        30,
        ge=1,
        le=95,
        description="A lower limit is advised only when it is at least this much below the one set, in percent.",
    )
    right_size_min_db_memory_mb: int = Field(
        256, ge=128, le=65536, description="The least memory ever advised for an instance's database, in MB."
    )
    right_size_min_odoo_cores: float = Field(
        1, ge=0.1, le=64, description="The fewest processor cores ever advised for an instance's Odoo."
    )
    right_size_min_db_cores: float = Field(
        0.5, ge=0.1, le=64, description="The fewest processor cores ever advised for an instance's database."
    )
    # Storage of each instance (instances/disk_use.py): measured, never enforced.
    storage_measure_minutes: int = Field(
        60, ge=5, le=1440, description="Minutes between two measurements of an instance's database and files."
    )
    storage_quota_gb_production: float = Field(
        20,
        ge=0,
        le=100000,
        description="Soft storage quota of a production instance (database + files), in GB; "
        "0: none. Alerts only: nothing is refused.",
    )
    storage_quota_gb_staging: float = Field(
        10, ge=0, le=100000, description="Soft storage quota of a staging instance, in GB; 0: none."
    )
    storage_quota_gb_development: float = Field(
        5, ge=0, le=100000, description="Soft storage quota of a development instance, in GB; 0: none."
    )
    storage_warning_percent: float = Field(
        80,
        ge=1,
        le=100,
        description="Share of its storage quota from which an instance is shown and alerted as " "almost full.",
    )

    # ------------------------------------------------------------------ gateway (instances/gateway.py)
    gateway_mode: Literal["service", "embedded"] = Field(
        "service",
        description='Where the gateways run: "service" (a service of their own, sudoo-gateway: instances keep '
        "answering while the panel restarts; the panel serves them itself while that service is not running) or "
        '"embedded" (inside the panel process, as before 3.0).',
    )
    gateway_takeover_seconds: float = Field(
        10,
        ge=2,
        le=600,
        description="service mode: seconds the gateway service may not answer the panel before the panel serves "
        "the instances itself (at once when the service stopped normally).",
    )
    gateway_max_upload_mb: int = Field(
        2048, ge=1, description="Largest request body a visitor may send to an instance (uploads, imports), in MB."
    )
    gateway_idle_timeout_seconds: float = Field(
        120,
        ge=5,
        le=3600,
        description="Seconds a visitor may send nothing while sending a request body before the gateway gives up.",
    )
    gateway_websocket_max_message_mb: int = Field(
        16, ge=1, le=1024, description="Largest single WebSocket message passed to or from an instance, in MB."
    )
    gateway_header_timeout_seconds: float = Field(
        30,
        ge=1,
        le=3600,
        description="Seconds a visitor's connection has to send a request's headers (and is kept open while idle).",
    )
    gateway_max_connections: int = Field(
        1000, ge=1, description="Visitors' connections open at once to one instance's gateway; more are answered 503."
    )
    gateway_max_connections_total: int = Field(
        4000, ge=1, description="Visitors' connections open at once to all gateways together; more are answered 503."
    )

    # ------------------------------------------------------------------ custom domains (domains/)
    custom_domains: Literal["", "off", "acme", "external"] = Field(
        "",
        description='Custom domains for instances: "off", "acme" (the gateway answers on ports 80 and 443 and gets '
        'a certificate for each domain from an ACME authority such as Let\'s Encrypt) or "external" (something in '
        "front, such as your own proxy, handles https; the panel only records the domains). Empty: as EXPOSURE "
        'suggests: "acme" with direct, "external" with proxy, "off" otherwise.',
    )
    acme_directory: str = Field(
        "production",
        description='The ACME authority: "production" (Let\'s Encrypt), "staging" (Let\'s Encrypt\'s test '
        "authority: certificates browsers do not trust, for trying things out) or the https address of another "
        "ACME directory.",
    )
    acme_email: str = Field(
        "", description="Contact e-mail given to the ACME authority; empty: ADMIN_CONTACT_EMAIL, or none."
    )
    certificate_renew_days: int = Field(
        30, ge=1, le=90, description="Renew a certificate this many days before it expires."
    )
    certificate_retry_max_hours: float = Field(
        24, ge=1, le=168, description="Longest wait between two attempts after a certificate could not be issued."
    )
    domains_per_instance: int = Field(5, ge=0, le=100, description="Custom domains one instance may have; 0: none.")
    domain_dns_target: str = Field(
        "",
        description="The name (or address) custom domains point to; empty: PUBLIC_HOST. A name is shown as a CNAME "
        "record, an address as an A or AAAA record.",
    )
    domain_dns_timeout_seconds: float = Field(
        5, ge=1, le=60, description="Seconds a DNS lookup of a custom domain may take."
    )
    domain_http_probe: bool = Field(
        True,
        description="Before asking for a certificate, check that the domain reaches this server over http (port "
        "80), as the ACME authority will.",
    )
    moved_certificate_check_chain: bool = Field(
        True,
        description="A moved instance's custom-domain certificate from the old server is kept only when its chain "
        "leads to a trusted authority (the system's trust store). Not checked while ACME_DIRECTORY is staging. Off: "
        "any chain is kept. The key must match the certificate either way.",
    )
    moved_certificate_max_days: int = Field(
        100,
        ge=0,
        le=3650,
        description="The longest remaining lifetime, in days, a moved instance's custom-domain certificate may have to "
        "be kept (a longer one is replaced by this server's own); 0: no limit.",
    )
    domain_http_port: int = Field(80, description="Port the gateway answers custom domains on over http.")
    domain_https_port: int = Field(443, description="Port the gateway answers custom domains on over https.")
    managed_subdomains: bool = Field(
        True,
        description="Give each instance a name under Sudoo.sh's domain (<branch>.<stage>.<company>.<base>) when the "
        "linked account's hub offers them, served with the panel's own certificates (ports 80 and 443 must reach "
        "this server). Off: no name is asked for and none is served; names held are released with their instance.",
    )
    managed_subdomain_company: str = Field(
        "",
        max_length=63,
        description="The company label asked for with the account's first managed name; empty: Sudoo.sh makes it "
        "from the company's name. It cannot change once the account has a name.",
    )
    managed_subdomains_check_minutes: int = Field(
        15, ge=1, le=1440, description="Minutes between two comparisons of the instances with their managed names."
    )
    panel_managed_name: bool = Field(
        True,
        description="direct: when neither PANEL_DOMAIN nor PUBLIC_HOST gives the panel a name, ask the linked "
        "account's hub for one under Sudoo.sh's domain (panel.<company>.<base>) and serve the panel there with a "
        "certificate from the ACME authority. Needs MANAGED_SUBDOMAINS. Off, or once a name is set: a name held is "
        "released and the panel goes back to the server's address.",
    )

    @field_validator("managed_subdomain_company")
    @classmethod
    def _company_label(cls, value: str) -> str:
        import re

        value = value.strip().lower()
        if value and (
            not re.fullmatch(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?", value) or (len(value) >= 4 and value[2:4] == "--")
        ):
            raise ValueError("must be a DNS label: a-z, 0-9 and -, not at either end, at most 63 characters")
        return value

    @field_validator(*(f"{stage}_{part}_memory_limit" for stage in STAGES for part in ("odoo", "db")))
    @classmethod
    def _container_memory(cls, value: str) -> str:
        if value != "0" and memory_bytes(value) < MIN_CONTAINER_MEMORY:
            raise ValueError("is less than 128m: a container needs more to start (0 for no limit)")
        return value

    @field_validator("acme_directory")
    @classmethod
    def _acme_directory(cls, value: str) -> str:
        from urllib.parse import urlsplit

        value = value.strip()
        if value in ("production", "staging"):
            return value
        parts = urlsplit(value)
        local = parts.hostname in ("localhost", "127.0.0.1", "::1")
        if parts.scheme not in ("https", "http") or not parts.hostname or (parts.scheme == "http" and not local):
            raise ValueError('must be "production", "staging" or an https:// address')
        if parts.username or parts.password or parts.fragment or len(value) > 500:
            raise ValueError("must be a plain address, without a user name, password or #fragment")
        return value

    @field_validator("acme_email")
    @classmethod
    def _acme_email(cls, value: str) -> str:
        import re

        value = value.strip()
        if value and not re.fullmatch(r"[^@\s,:]{1,64}@[A-Za-z0-9.-]{1,253}\.[A-Za-z]{2,63}", value):
            raise ValueError("is not an e-mail address")
        return value

    @model_validator(mode="after")
    def _follow_exposure(self) -> Settings:
        """Empty CUSTOM_DOMAINS and PUBLIC_SCHEME take the value the exposure mode suggests."""
        mode = exposure_mode(self.exposure)
        if not self.custom_domains:
            object.__setattr__(
                self, "custom_domains", {"direct": "acme", "proxy": "external"}.get(mode, "off")
            )  # frozen: set once, while the object is built
        if not self.public_scheme:
            object.__setattr__(self, "public_scheme", "https" if mode == "proxy" else "http")
        return self

    @field_validator("domain_dns_target")
    @classmethod
    def _domain_dns_target(cls, value: str) -> str:
        import ipaddress
        import re

        value = value.strip().lower().rstrip(".")
        if not value:
            return ""
        try:
            return str(ipaddress.ip_address(value))
        except ValueError:
            pass
        label = r"(?!-)[a-z0-9-]{1,63}(?<!-)"
        if len(value) > 253 or not re.fullmatch(rf"{label}(\.{label})+", value):
            raise ValueError("must be a host name such as server.example.com, or an IP address")
        return value

    # ------------------------------------------------------------------ ports
    panel_port: int = Field(9000, description="Port of the panel: the web service (sudoo-web) listens here.")
    api_port: int = Field(9002, description="Port of the backend (127.0.0.1 only); the web service forwards to it.")
    panel_workers: int = Field(
        1,
        ge=1,
        le=16,
        description="Worker processes of the backend (gunicorn), each with 32 threads. One of them runs the "
        "background work, the gateway link and the live events; the others hand their events to it.",
    )
    events_port: int = Field(9001, description="Port of the live event stream (127.0.0.1 only).")
    gateway_port_start: int = Field(8069, description="First gateway port (one per instance).")
    odoo_port_start: int = Field(28069, description="First Odoo port (one per instance, 127.0.0.1 only).")

    # ------------------------------------------------------------------ behaviour
    idle_hours: float = Field(6, ge=0, description="Pause an instance after this many hours without visits; 0: never.")
    forgotten_pause_minutes: int = Field(
        60,
        ge=0,
        le=43200,
        description="Pause an instance (never production) whose Odoo was stopped without an error while only its "
        "database keeps running, once both have been so for this many minutes; 0: never.",
    )
    auto_pause: bool = Field(True, description="New instances pause when idle (each instance can change it).")
    auto_update: bool = Field(True, description="New instances get new code automatically.")
    auto_upgrade: bool = Field(True, description="New instances upgrade changed modules after an update.")
    delete_after_days: int = Field(
        30,
        ge=0,
        description="Default lifetime of a new instance, in days; 0: keep. The end date counts from creation, and each person can choose another lifetime when creating.",
    )

    # ------------------------------------------------------------------ stages (instances/stages.py)
    max_production_instances: int = Field(
        1, ge=0, description="Instances that may be in the production stage at the same time; 0: no limit."
    )
    production_auto_update: bool = Field(
        False,
        description="New production instances get new code automatically (off: updates only when someone asks, or "
        "once switched on for the instance).",
    )
    staging_delete_after_days: int = Field(
        90, ge=0, description="Default lifetime of a new staging instance, in days; 0: keep."
    )
    staging_mask_personal_data: bool = Field(
        False,
        description="When production's data is copied into a staging or development instance, mask personal data "
        "in the copy (names, e-mails, phones, addresses, bank accounts, VAT numbers, notes) before "
        "anyone can open it; each project can change it.",
    )
    staging_mask_rules_max: int = Field(
        100,
        ge=0,
        le=1000,
        description="The most masking rules (model, field, kind) a project may add to the standard ones.",
    )
    expiry_extend_max_days: int = Field(
        30,
        ge=0,
        description="The most days someone without the right to extend beyond the limits (instances.extend_unlimited) "
        "may add to an instance's lifetime in one extension; 0: no limit.",
    )
    expiry_extend_max_count: int = Field(
        1,
        ge=0,
        description="How many times an instance's lifetime may be extended by someone without the right to extend "
        "beyond the limits (instances.extend_unlimited); 0: no limit.",
    )
    expiry_extend_presets: str = Field(
        "1,7,30", description="The extensions the Extend menu offers, in days, comma-separated (a custom number too)."
    )
    deleted_history_days: int = Field(
        90,
        ge=0,
        le=3650,
        description="How many days the Deleted tab of the instance list remembers a deleted instance (who deleted it "
        "or that its lifetime ended, and when); 0: not kept.",
    )
    expiry_card_days: int = Field(
        7,
        ge=1,
        le=365,
        description="The expiring-soon card on the home page lists instances that expire within this many days.",
    )
    expiry_card_rows: int = Field(
        5, ge=1, le=50, description="The most instances the expiring-soon card on the home page lists."
    )
    expiry_warning_days: int = Field(
        3,
        ge=0,
        le=60,
        description="E-mail the people who look after an instance this many days before it expires; 0: no e-mail.",
    )
    expiry_grace_days: int = Field(
        7,
        ge=0,
        le=365,
        description="When an instance expires it is stopped, not deleted: it is deleted this many days later "
        "(0: at once). While it is stopped only someone with instances.extend_unlimited can extend it, which "
        "starts it again.",
    )
    staging_daily_backups: bool = Field(
        True, description="Staging instances get the daily backup too (when daily_backups is on)."
    )
    poll_minutes: float = Field(2, gt=0, description="polling: check GitHub for new commits this often.")
    poll_with_pushes_minutes: float = Field(
        0,
        ge=0,
        le=1440,
        description="A repository whose push messages are proven to arrive (Instant updates, or the GitHub App) is "
        "checked only this often, as a safety net. When a check finds a commit no message announced, the repository "
        "goes back to POLL_MINUTES until a message arrives again. 0, or less than POLL_MINUTES: as POLL_MINUTES.",
    )
    push_message_max_kb: int = Field(
        1024,
        ge=16,
        le=25600,
        description="Instant updates: the largest push message accepted, in kilobytes (a push of many commits makes a "
        "large one).",
    )
    push_messages_per_minute: int = Field(
        120,
        ge=0,
        description="Instant updates: messages a minute accepted from one sender for one repository (0: no limit).",
    )
    push_look_again_seconds: int = Field(
        60,
        ge=10,
        le=3600,
        description="Instant updates: a signed push refused only by push_messages_per_minute makes the panel read "
        "its repository once, this many seconds later, so the last push of a burst is not missed.",
    )
    push_look_again_ceiling: int = Field(
        10,
        ge=1,
        le=20,
        description="Instant updates: over the limit, messages are still examined for a signed push up to this "
        "many times push_messages_per_minute a minute for one repository, and never more than 5000. "
        "1: none, so such a push waits for the regular check.",
    )
    repository_setup_check_seconds: int = Field(
        5,
        ge=0,
        le=300,
        description="Connect a repository: while the dialog waits for a step on GitHub, it checks this often by itself "
        "(at least 3 seconds apart; never while the page is hidden). 0: only when Check now is pressed.",
    )
    repository_list_wait_seconds: int = Field(
        2,
        ge=0,
        le=30,
        description="Choosing a repository: the list waits this many seconds at most for GitHub. What GitHub has not "
        "answered by then is added when it does; repositories with a deploy key are there at once.",
    )
    repositories_without_project: Literal["creators", "project_managers"] = Field(
        "creators",
        description="For everyone else such a repository does not exist until it is in a project they may open.",
    )
    repository_setup_check_minutes: int = Field(
        15,
        ge=1,
        le=240,
        description="Connect a repository: the dialog stops checking by itself after this many minutes; Check now "
        "starts it again.",
    )

    # ------------------------------------------------------------------ projects (projects/)
    project_production_branches: int = Field(
        1,
        ge=0,
        description="Production branches one project may have; 0: no limit (MAX_PRODUCTION_INSTANCES still limits "
        "the whole server).",
    )
    project_delete_with_instances: bool = Field(
        False,
        description="A project that still has instances can be deleted together with all of them, in one job that "
        "deletes the instances one by one (each with its usual deletion backup) and then the project; it stops at the "
        "first instance that cannot be deleted and keeps the project. Only the roles in "
        "PROJECT_DELETE_WITH_INSTANCES_ROLE, after typing the project's name and confirming it is them (an account "
        "without a second factor also types a code sent by e-mail). Off: a project must have no instances left "
        "before it can be deleted.",
    )
    project_delete_with_instances_role: Literal["admins", "super_admins"] = Field(
        "admins",
        description="Who may delete a project together with its instances while PROJECT_DELETE_WITH_INSTANCES is on: "
        "admins (administrators and super admins) or super_admins (super admins only).",
    )
    project_auto_development: bool = Field(
        True,
        description="New projects create a development instance for every new branch pushed to their repository "
        "(each project can change it).",
    )
    project_new_branch_version: Literal["modules", "project"] = Field(
        "modules",
        description='The Odoo version of the instance a new branch gets by itself: "modules" (the version all the '
        "branch's modules are written for, read from their __manifest__.py, when the panel offers it; otherwise the "
        "project's) or \"project\" (always the project's version). Each project can change it.",
    )
    project_version_from_branch_name: bool = Field(
        True,
        description="When the modules do not settle the Odoo version of a new branch's instance (or cannot be read "
        "yet), a version in the branch's name is used when the panel offers it: v20, v20.0 or 20.0 at the start of "
        "the name or after - _ / (v20_car_rent is Odoo 20.0). Off: the project's version. Has no effect when "
        'PROJECT_NEW_BRANCH_VERSION is "project".',
    )
    project_new_branch_commit_tries: int = Field(
        3,
        ge=1,
        le=10,
        description="An instance created by itself for a new branch downloads the branch this many times at most "
        "while GitHub does not show it yet (a branch created a moment ago), waiting longer each time "
        "(PROJECT_NEW_BRANCH_COMMIT_WAIT_SECONDS, then twice as long); 1: no second try.",
    )
    project_new_branch_commit_wait_seconds: int = Field(
        20,
        ge=1,
        le=600,
        description="Seconds before the second try of PROJECT_NEW_BRANCH_COMMIT_TRIES; each later wait is twice "
        "the one before (3 tries: 20 s, then 40 s, about a minute in all).",
    )
    project_max_auto_development: int = Field(
        3,
        ge=0,
        description="Development instances a project creates by itself for new branches, at most at the same time "
        "(each project can change it); 0: no limit.",
    )
    project_development_demo_data: bool = Field(
        True, description="Development instances of projects start with Odoo's demo data (each project can change it)."
    )
    project_staging_on_push: Literal["rebuild", "keep_data"] = Field(
        "rebuild",
        description='A push to a staging branch: "rebuild" (a new neutralised copy of production, then the new '
        'code) or "keep_data" (only the new code, like a development instance). Each project can change it.',
    )
    project_branch_deleted: Literal["keep", "archive", "delete"] = Field(
        "archive",
        description='A branch deleted on GitHub: its development instance is kept ("keep"), backed up and switched '
        'off ("archive") or deleted after a backup ("delete"); staging is archived at most, production only '
        "marked. Each project can change it.",
    )
    project_builds_kept: int = Field(
        200,
        ge=1,
        le=10000,
        description="Builds kept in the history of each branch of a project (the oldest are removed first), with the "
        "stage changes and restores since the oldest of them.",
    )
    project_upgrade_test_on_push: bool = Field(
        True,
        description="A push to a project's upgrade branch (named after the next Odoo version, such as 18.0) runs its "
        "database upgrade test again (each project can change it).",
    )
    project_development_on_new_commit: Literal["new_build", "update", "nothing"] = Field(
        "update",
        description='A new commit on a development branch: "update" (the new code in the same database, upgrading '
        'what changed), "new_build" (a new database built from scratch) or "nothing" (the commit is only recorded). '
        "Each project and branch can change it.",
    )
    project_module_install: Literal["repository", "all", "list", "none"] = Field(
        "repository",
        description='Modules a new development database gets: "repository" (every module of the repository), "all" '
        '(every module Odoo has, with the repository\'s; no tests), "list" (only PROJECT_MODULES), or "none" '
        "(base only, with the Enterprise interface). Each project and branch can change it.",
    )
    project_modules: str = Field(
        "",
        max_length=4000,
        description='The modules installed when PROJECT_MODULE_INSTALL is "list", comma-separated (each project and '
        "branch can change it).",
    )
    project_submodule_modules: Literal["off", "all", "chosen"] = Field(
        "off",
        description='The modules of the repository\'s submodules in a new database: "off" (not installed: only the '
        'repository\'s own modules, as before), "all" (the modules of every submodule too) or "chosen" (those of the '
        'submodules PROJECT_SUBMODULE_PATHS names). Not with module_install "list" or "none". Each project and branch '
        "can change it.",
    )
    project_submodule_paths: str = Field(
        "",
        max_length=4000,
        description='The submodules whose modules are installed when PROJECT_SUBMODULE_MODULES is "chosen": their '
        "paths in the repository, comma-separated (each project and branch can change it).",
    )
    project_test_suite: Literal["off", "selection", "custom"] = Field(
        "off",
        description='Tests of development builds: "off", "selection" (the tests of the repository\'s installed '
        'modules) or "custom" (PROJECT_TEST_TAGS). Each project and branch can change it.',
    )
    project_test_tags: str = Field(
        "",
        max_length=1000,
        description='The --test-tags of a "custom" test suite (Odoo\'s syntax, such as "/sale_custom,-slow"); each '
        "project and branch can change it.",
    )
    project_staging_tests: bool = Field(
        False,
        description="Staging builds run the project's tests too, on a throw-away copy of the staging database (each "
        "project can change it).",
    )
    project_test_timeout_minutes: int = Field(
        30, ge=1, le=1440, description="Tests of a build that take longer are stopped and the build fails."
    )
    project_commit_statuses: bool = Field(
        True,
        description="Builds report their result on GitHub as commit statuses (sudoo/<stage>) when the GitHub App may "
        "write statuses (each project can change it).",
    )
    build_fix_suggestions: bool = Field(
        True,
        description="A failed build whose cause has one certain repair (a module missing from a manifest's depends, "
        "a version of another Odoo series, a data file that does not exist, a bare & in XML, a missing Python requirement) offers "
        "that repair as a ready change (a diff).",
    )
    build_fix_pull_requests: bool = Field(
        False,
        description="The fix of a failed build can be opened as a pull request from a branch of the panel's own "
        "(sudoo/fix-<build>), never pushed to the branch itself; needs the GitHub App's Contents: write and Pull "
        "requests: write. Off: the patch is shown to copy.",
    )
    project_email_pusher: bool = Field(
        True,
        description="When a deployment triggered by a push fails (an automatic update, a rebuild on push), e-mail the "
        "person who pushed: what failed, the error details and what to do; at most once per branch and commit (each "
        "project can change it).",
    )
    deploy_windows_enabled: bool = Field(
        True,
        description="Deploy windows (projects/deploy_windows.py): projects, their stages and branches can say when "
        "pushes are applied to their instances (windows such as every day 22:00-23:59, and freezes between two dates "
        "with a reason). A push outside a window waits and is applied when the next window opens. On by default: "
        "nothing waits until a project sets a window. Off: every push is applied at once, as before, and what was "
        "waiting is applied at the next check.",
    )
    deploy_window_timezone: str = Field(
        "",
        description="The time zone of deploy windows that do not name their own (an IANA name such as Africa/Cairo); "
        "empty: TIMEZONE.",
    )
    deploy_force_requires_reason: bool = Field(
        True,
        description='"Apply now" while a deploy window is closed (and a scheduled update outside the windows) asks for '
        "a reason, kept in the activity log and sent to the project's admins.",
    )
    deploy_force_roles: Literal["admins", "maintainers"] = Field(
        "admins",
        description="Who may apply an update while its deploy window is closed (the right deploys.force): "
        '"admins" (super admins, administrators and each project\'s Admins) or "maintainers" (maintainers too). A '
        "project can also give it to other levels in its roles.",
    )
    deploy_windows_apply_to: Literal["all", "production"] = Field(
        "all",
        description="Which deploys that waited in the deploy queue (for room on the server, or for a busy instance) "
        "wait for their branch's deploy window again before they start: all, or production only (the others start "
        "as soon as there is room).",
    )
    push_settle_seconds: int = Field(
        20,
        ge=0,
        le=3600,
        description="How long a push waits for more pushes before its update starts, in seconds: pushes that arrive "
        "meanwhile restart the wait and become one update of the newest code. 0: an update starts at once. An update "
        "asked for by a person never waits.",
    )
    push_settle_max_seconds: int = Field(
        120,
        ge=0,
        le=86400,
        description="The longest a push waits for more pushes in total, in seconds, so a constant stream of pushes is "
        "still built. A run whose first push is older than this is not replaced by a newer push either.",
    )
    push_settle_stages: str = Field(
        "development,staging,production",
        description="The stages whose pushes wait PUSH_SETTLE_SECONDS for more pushes; the others start at once.",
    )
    push_supersede_running: str = Field(
        "development",
        description="The stages where a newer push replaces an update that already runs, while nothing has been changed "
        "yet (it is still checking the repository and looking up the new code). Later than that, and on the other "
        "stages, the running update finishes and one more follows. Empty: never.",
    )
    push_commits_shown: int = Field(
        50, ge=1, le=500, description="The most commits listed for one update that covers several pushes."
    )
    deploy_window_check_seconds: int = Field(
        60,
        ge=15,
        le=600,
        description="How often the panel looks for waiting updates whose deploy window opened or whose scheduled time "
        "came, in seconds.",
    )
    project_promotion_backup_hours: int = Field(
        24,
        ge=0,
        le=720,
        description="Before a branch goes into production, production's newest backup should be younger than this "
        "many hours (the pre-promotion checklist shows an older one in amber); 0: not checked.",
    )
    project_promotion_blocks: bool = Field(
        True,
        description="Red items of the pre-promotion checklist (a failed build, another Odoo version, a lock) stop a "
        'branch from moving into production unless someone who manages the project chooses "Promote anyway".',
    )
    project_move: bool = Field(
        False,
        description="Moving a whole project to another server (projects/move.py) is allowed. Off by default: nothing "
        "starts or is planned until an administrator turns it on.",
    )
    project_move_poll_seconds: int = Field(
        30,
        ge=10,
        le=3600,
        description="How often, in seconds, the panel looks for planned project moves whose time has come and for "
        "interrupted ones.",
    )
    project_move_max_instances: int = Field(
        20,
        ge=0,
        le=500,
        description="Most instances one project may have to be moved in one request; 0: no limit.",
    )
    project_move_max_active: int = Field(
        1,
        ge=1,
        le=10,
        description="Most project moves planned or running at the same time on this panel (each project has one at "
        "most).",
    )
    project_pr_previews: bool = Field(
        False,
        description="Pull requests get a development instance of their branch (a preview), linked from a comment on "
        "the pull request and deleted when it is closed (each project can change it).",
    )
    project_pr_preview_limit: int = Field(
        3,
        ge=0,
        le=50,
        description="Pull request previews one project may have at the same time (each project can change it); 0: no "
        "limit (the server's and the plan's limits still apply).",
    )
    project_pr_previews_forks: bool = Field(
        False,
        description="Pull requests from forks get previews too. Off by default: a fork's code is written by people "
        "outside the repository and runs on this server (each project can change it).",
    )
    project_pr_previews_forks_access: bool = Field(
        False,
        description="Previews of forks read their code and submodules with the panel's own access to GitHub. Off by "
        "default: they read what is public only, so a preview of a private fork is not created.",
    )
    project_fork_repositories: str = Field(
        "",
        description="More repositories (Owner/Repo, comma-separated) whose projects are read as the project of a fork's "
        "preview is: what is public only, unless previews of forks use the panel's access. For projects of forks that "
        "the panel could not recognise by itself.",
    )
    project_guard_checks: bool = Field(
        False,
        description="The repository guard's CI checks start turned on for a project that has not chosen (turning "
        "them on still only shows them; the pull request is opened when someone saves). Each project can change it.",
    )
    project_guard_strictness: Literal["relaxed", "standard", "strict"] = Field(
        "standard",
        description="How strict the repository guard's checks are by default: relaxed (errors that break things), "
        "standard (and the usual Odoo conventions) or strict (every rule). Each project can change it.",
    )
    project_guard_production_approvals: int = Field(
        1,
        ge=0,
        le=10,
        description="Approvals a pull request into a production branch needs, in the branch rules the repository "
        "guard sets on GitHub (0 to 10). Each project can change it.",
    )
    project_guard_staging_approvals: int = Field(
        0,
        ge=0,
        le=10,
        description="Approvals a pull request into a staging branch needs, in the repository guard's branch rules "
        "(0 to 10). Each project can change it.",
    )
    project_guard_linear_history: bool = Field(
        False,
        description="The repository guard's production rules require a linear history (no merge commits). Each "
        "project can change it.",
    )
    project_guard_signed_commits: bool = Field(
        False,
        description="The repository guard's production rules require signed commits. Each project can change it.",
    )
    project_guard_protect_github_dir: bool = Field(
        True,
        description="The repository guard's production rules ask for a review by the code owners of .github/ (a "
        "CODEOWNERS entry for the project's GitHub team, people or personal account), so the workflow that makes the "
        "required check cannot be changed without review. Turn it off for a team of one. Each project can change it.",
    )
    project_guard_pushers: Literal["roles", "anyone"] = Field(
        "roles",
        description="Who may push or merge to production in the repository guard's branch rules: roles (GitHub's "
        "Admin and Maintain roles) or anyone (with write access). Each project can change it, and name teams or "
        "people instead.",
    )
    project_guard_blocks_promotion: bool = Field(
        False,
        description="Failing CI checks of the repository guard stop a promotion to production (a red item of the "
        "pre-promotion checklist); off: they are shown in amber. Each project can change it.",
    )
    # products (products/): building blocks of Odoo modules a company defines, added to branches
    products_enabled: bool = Field(
        True,
        description="Products: sets of Odoo modules from the company's repositories, defined by hand and added to "
        "projects' branches (the Products page). Off: the page and adding products to branches are hidden; products "
        "already on branches stay.",
    )
    odoosh_missing_modules_policy: Literal["warn", "block"] = Field(
        "warn",
        description='Modules a backup from Odoo.sh needs and the repository does not have: "warn" shows them before '
        'production, "block" also keeps production from being imported until none is missing and every file was read.',
    )
    projects_move_for_maintainers: bool = Field(
        True,
        description="Maintainers hold the right to run a project's move from Odoo.sh (projects.move), as they could "
        "before the right existed. Off: only administrators, and the project levels that were given it, can.",
    )
    odoosh_client_link_enabled: bool = Field(
        True,
        description="Members with projects.move may make an upload link for a client's Odoo.sh backup (one move, one "
        "branch, one file, no account). Off: no link can be made and the links already made stop working.",
    )
    odoosh_client_link_days: int = Field(
        7,
        ge=1,
        le=90,
        description="Days an upload link for a client's Odoo.sh backup works.",
    )
    odoosh_client_link_failures_per_minute: int = Field(
        10,
        ge=1,
        le=1000,
        description="Wrong or expired upload-link codes one address may send per minute before it is refused.",
    )
    submodules_of_other_projects: bool = Field(
        False,
        description="A submodule of an instance may be the repository of any other project of this panel. Off: it is "
        "refused (the GitHub App's token reaches every repository of its installation, so a developer could otherwise "
        "have the panel check out a project they may not see), unless the project lists the other one under Projects "
        "allowed as submodules. On: allowed everywhere, as before. Changing it needs a super admin who confirmed "
        "it is them.",
    )
    products_module_way: Literal["linked", "submodule"] = Field(
        "linked",
        description="How a new product's modules reach instances: \"linked\" (the panel downloads the product's branch "
        "and adds it to Odoo's addons path) or \"submodule\" (the panel adds it to the project's repository as a git "
        "submodule, committed and pushed).",
    )
    products_module_way_locked: bool = Field(
        False,
        description="Every product uses PRODUCTS_MODULE_WAY: the way cannot be chosen per product.",
    )
    products_branch_pattern: str = Field(
        "{version}",
        pattern=r"^[A-Za-z0-9_{][A-Za-z0-9._/{}-]{0,79}$",
        description="The name of a product repository's branch for an Odoo version, used when a product does not name "
        "its own: {version} (19.0) and {major} (19) are replaced. The recommended naming is {version}.",
    )
    products_max: int = Field(200, ge=0, le=10000, description="Products this panel may have; 0: no limit.")
    products_archive_needs_no_subscriptions: bool = Field(
        True,
        description="A product whose sales are paused is archived, moved back to draft or taken off the store only "
        "once no customer subscription of it is still running (the store is asked).",
    )
    products_checks_block_production: bool = Field(
        True,
        description="A product version whose checks failed (or that was never checked) cannot be added to a "
        "production branch; elsewhere the panel only warns.",
    )
    # starter data (starter_data/): what the database of a new instance starts with
    starter_data_enabled: bool = Field(
        True,
        description="Starter data: templates of the data a new instance's database starts with (the Starter data "
        "page), and each project's rules for them per stage and branch. Off: new instances start as before.",
    )
    starter_data_policy: Literal["ask", "always"] = Field(
        "ask",
        description='What happens in a stage whose project sets no rule: "ask" (whoever creates an instance may pick '
        'a starter data template, or none) or "always" (they must pick one). Projects can lock a stage or a branch '
        "to one template.",
    )
    starter_data_max_records: int = Field(
        500, ge=1, le=5000, description="Records one starter data template may create."
    )
    starter_data_max_templates: int = Field(100, ge=1, le=1000, description="Starter data templates this panel keeps.")

    @field_validator("products_branch_pattern")
    @classmethod
    def _branch_pattern_valid(cls, value: str) -> str:
        try:  # as addons/folder.expand does (that module cannot be imported while the settings are read)
            expanded = value.format(version="19.0", major="19")
        except (KeyError, IndexError, ValueError):
            raise ValueError("Use {version} or {major} only, such as {version} or odoo-{major}.") from None
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._/-]{0,99}", expanded) or ".." in expanded:
            raise ValueError("The pattern must give a valid branch name, such as 19.0.")
        return value

    @field_validator("project_modules")
    @classmethod
    def _modules_valid(cls, value: str) -> str:
        from sudoo.core.odoo_args import parse_modules

        return ",".join(parse_modules(value))

    @field_validator("project_submodule_paths")
    @classmethod
    def _submodule_paths_valid(cls, value: str) -> str:
        from sudoo.core.odoo_args import parse_submodule_paths

        return ",".join(parse_submodule_paths(value))

    @field_validator("project_test_tags")
    @classmethod
    def _test_tags_valid(cls, value: str) -> str:
        from sudoo.core.odoo_args import parse_test_tags

        return parse_test_tags(value)

    # ------------------------------------------------------------------ database upgrades (upgrades/)
    upgrade_methods: str = Field(
        "enterprise,openupgrade",
        description='How databases may be upgraded to a newer Odoo version, comma-separated: "enterprise" (Odoo\'s '
        'upgrade service, with the customer\'s Enterprise subscription code) and "openupgrade" (OCA OpenUpgrade, '
        "Community); empty: no upgrades.",
    )
    upgrade_service_url: str = Field(
        "https://upgrade.odoo.com",
        description="Address of Odoo's upgrade service; Odoo's upgrade script is downloaded from <address>/upgrade "
        "when an upgrade runs. Only in .env: the subscription code is sent there.",
    )
    openupgrade_repository: str = Field(
        "https://github.com/OCA/OpenUpgrade",
        description="GitHub repository of OpenUpgrade (OCA, AGPL-3.0). Its sources are downloaded at the pinned commit "
        "by the temporary process that runs the upgrade, never bundled with the panel.",
    )
    openupgrade_refs: str = Field(
        "16.0=08eae463b6bc00bd38abdc141b6f6aabe7ce3d44,17.0=0eddd35be9a1ee7db76f2afb138366ed3538403d,"
        "18.0=25f74e95a0f2495b91b771ace697082ee3cd121f,19.0=bdae60ef5cece7c0a5e02ef87bc5834ddb310d35,"
        "20.0=480dce61a36974913d3d883711f4593412e554b0",
        description="The OpenUpgrade commit used to upgrade to each Odoo version, as version=commit pairs, "
        "comma-separated (the commit of the repository's branch of that version); a version without one cannot be "
        "reached with OpenUpgrade.",
    )
    openupgrade_lib: str = Field(
        "openupgradelib==3.13.7", description="The openupgradelib package OpenUpgrade runs with (a pip requirement)."
    )
    upgrade_rollback_minutes: int = Field(
        60,
        ge=0,
        le=10080,
        description="After a production upgrade, how long Cancel the upgrade (back to the backup taken before it) is "
        "offered and Odoo is watched, rolling back by itself when it stops answering; 0: neither.",
    )
    upgrade_max_hours: float = Field(
        8, gt=0, le=72, description="Longest time one database upgrade (Odoo's service or OpenUpgrade) may take."
    )
    upgrade_rehearsal_keep_days: int = Field(
        3,
        ge=1,
        le=60,
        description="An upgrade rehearsal's temporary instance (a copy of production upgraded to the next Odoo "
        "version) is deleted after this many days; its report is kept.",
    )
    upgrade_rehearsal_run_tests: bool = Field(
        True,
        description="An upgrade rehearsal runs the tests of the repository's installed modules on the upgraded "
        "copy (within PROJECT_TEST_TIMEOUT_MINUTES).",
    )
    upgrade_rehearsals_kept: int = Field(
        10,
        ge=1,
        le=200,
        description="Upgrade rehearsals (and their reports) kept per instance; older ones are forgotten.",
    )

    session_idle_minutes: float = Field(60, gt=0, description="Panel sign-out after this long without activity.")
    session_max_hours: float = Field(12, gt=0, description="Longest panel session.")
    admin_contact_name: str = Field("the administrator", description="Who users are told to contact.")
    admin_contact_phone: str = ""
    admin_contact_email: str = ""

    # ------------------------------------------------------------------ production access rules (instances/access_rules.py)
    access_rules_beta: bool = Field(
        False,
        description="Production access rules (beta): let production instances limit who may open them, by country "
        "and by address. Off: the feature is hidden and no rule applies (rules already set are kept).",
    )
    access_rules_geo_missing: Literal["open", "closed"] = Field(
        "open",
        description='When the country database is missing: "open" lets the country part of a rule pass (a warning '
        'shows in the panel), "closed" lets nobody in by country (address rules and passes still work).',
    )
    access_rules_geo_download: bool = Field(
        True,
        description="Download the DB-IP Lite country database once a month while the access rules are switched on. "
        "Off: nothing is downloaded; a table already there keeps being used.",
    )
    access_rules_geo_url: str = Field(
        "https://download.db-ip.com/free/dbip-country-lite-{year}-{month}.csv.gz",
        description="Where the monthly country database is downloaded from ({year} and {month} are filled in); an "
        "https:// address of a DB-IP country CSV file, gzip-compressed or not.",
    )
    access_rules_geo_max_age_days: int = Field(
        45,
        ge=1,
        le=3650,
        description="The country database counts as out of date when it was built more than this many days ago. While "
        "access rules are on and the database is missing or out of date, the panel shows a standing alert to administrators.",
    )
    access_rules_pass_hours: float = Field(
        8,
        gt=0,
        le=24,
        description="How long the pass given when someone opens a production instance from the panel lets their "
        "browser through its access rules, in hours.",
    )
    access_rules_max_used_passes: int = Field(
        100_000,
        ge=1000,
        le=10_000_000,
        description="How many used passes the gateway remembers at once (one small file each, until the pass expires). "
        "When this many are remembered, no new pass is accepted until some expire (fails closed).",
    )
    access_rules_show_ip: bool = Field(
        False, description="Show visitors their full address on the blocked page (their country is always shown)."
    )
    access_rules_contact: str = Field(
        "",
        max_length=300,
        description="The line on the blocked page that says whom to contact; empty: built from ADMIN_CONTACT_NAME, "
        "ADMIN_CONTACT_PHONE and ADMIN_CONTACT_EMAIL.",
    )

    @field_validator("access_rules_geo_url")
    @classmethod
    def _access_rules_geo_url(cls, value: str) -> str:
        return _plain_https(value, required=True)

    metrics_interval_seconds: float = Field(
        5, ge=2, le=60, description="Seconds between two measurements of the server and the instances."
    )
    container_list_seconds: int = Field(
        60,
        ge=0,
        le=3600,
        description="How often every container on the server is listed, in seconds, to find ones the panel does not "
        "know. The instances' own are read at every measurement (METRICS_INTERVAL_SECONDS) in any case, and new ones "
        "are noticed at once; 0: list at every measurement, which costs far more processor time.",
    )
    metrics_history_days: int = Field(
        7,
        ge=1,
        le=90,
        description="Days of instance figures kept on disk (in manager/metrics.db) for the longer chart ranges; a "
        "range longer than this is shown as unavailable.",
    )
    metrics_raw_hours: int = Field(
        2,
        ge=1,
        le=24,
        description="Hours every measurement is kept on disk; older figures are kept as 5-minute points.",
    )
    metrics_five_minute_hours: int = Field(
        48,
        ge=1,
        le=2160,
        description="Hours 5-minute points are kept on disk; older figures are kept as hourly points, up to "
        "METRICS_HISTORY_DAYS.",
    )
    metrics_write_seconds: int = Field(
        60,
        ge=5,
        le=3600,
        description="Seconds measurements wait in memory before they are written to disk together; a restart loses "
        "at most this much.",
    )
    daily_backups: bool = Field(
        True,
        description="Back up every instance that was used since its last daily backup, once a day; each keeps only "
        "its latest daily backup, or, while BACKUP_RETENTION is on, those its keep policy keeps (BACKUP_KEEP_DAILY, "
        "_WEEKLY, _MONTHLY).",
    )
    daily_backup_time: str = Field(
        "00:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$", description="When the daily backups run (HH:MM, 24 hours)."
    )
    timezone: str = Field("UTC", description="Time zone of the daily backup time, for example Africa/Cairo.")
    backup_schedule_production: Literal["daily", "12h", "8h", "6h", "4h", "3h", "2h", "1h"] = Field(
        "daily",
        description="How often production instances are backed up automatically: daily (at BACKUP_TIME_PRODUCTION) "
        "or every 12, 8, 6, 4, 3, 2 or 1 hours (counted from that time; the daily backup is still taken). A project "
        "or branch may choose more often, never less (instances/backup_schedule.py).",
    )
    backup_schedule_staging: Literal["daily", "12h", "8h", "6h", "4h", "3h", "2h", "1h"] = Field(
        "daily", description="The same for staging instances (BACKUP_SCHEDULE_PRODUCTION)."
    )
    backup_schedule_development: Literal["daily", "12h", "8h", "6h", "4h", "3h", "2h", "1h"] = Field(
        "daily", description="The same for development instances (BACKUP_SCHEDULE_PRODUCTION)."
    )
    backup_time_production: str = Field(
        "",
        pattern=r"^$|^([01]\d|2[0-3]):[0-5]\d$",
        description="When production's daily backup runs (HH:MM, 24 hours, in TIMEZONE); empty: DAILY_BACKUP_TIME.",
    )
    backup_time_staging: str = Field(
        "",
        pattern=r"^$|^([01]\d|2[0-3]):[0-5]\d$",
        description="When staging's daily backup runs (HH:MM); empty: DAILY_BACKUP_TIME.",
    )
    backup_time_development: str = Field(
        "",
        pattern=r"^$|^([01]\d|2[0-3]):[0-5]\d$",
        description="When development's daily backup runs (HH:MM); empty: DAILY_BACKUP_TIME.",
    )
    backup_secrets_keep_days: int = Field(
        365,
        ge=0,
        le=36500,
        description="Days the secrets of a backup (an encryption key, kept apart from the file people download) stay on "
        "this server after they were saved when the backup itself is not on it any more, for copies in other storage; "
        "0: always.",
    )
    backup_keep_hourly: int = Field(
        24,
        ge=1,
        le=1000,
        description="Hourly backups (BACKUP_SCHEDULE_* every N hours) kept per instance: the newest this many; the "
        "older ones are deleted when a new one is taken.",
    )
    backups_keep_before_update: int = Field(
        3,
        ge=0,
        le=1000,
        description="Before-update backups kept per instance and database: the newest this many (0: no limit). An "
        "older one is deleted only once it is older than BACKUP_DELETE_PROTECT_HOURS and is not the instance's newest "
        "backup; each deletion is audit-logged.",
    )
    backup_delete_protect_hours: float = Field(
        24,
        ge=0,
        le=8760,
        description="Backups younger than this many hours cannot be deleted by hand (local backups and off-site "
        "copies); 0: no age protection. The newest backup of each instance can never be deleted by hand, whatever "
        "this says. The panel's own retention is not concerned, except the before-update backups beyond "
        "BACKUPS_KEEP_BEFORE_UPDATE, which wait for it too.",
    )
    rollback_hours: float = Field(
        24,
        gt=0,
        le=720,
        description="How long the state before a restore is kept, and Rollback offered, after a restore (hours).",
    )
    safe_updates: bool = Field(
        True,
        description="Back up an instance before an update changes its code, and put it back (code, and the database "
        "when it may have changed) when the update fails.",
    )
    update_stop_before_backup: bool = Field(
        True,
        description="When an update stops Odoo to upgrade modules, stop it before the backup (on), not after it "
        "(off). The same for a change of an instance's products, and for a production branch switch without the "
        "maintenance page. Off: what visitors write from the start of the backup until Odoo stops is lost when the update fails and "
        "the backup is put back. On: nothing is lost, and the instance is also away while the backup is taken. "
        "Updates without an upgrade do not stop for it.",
    )
    update_keep_undone_state: bool = Field(
        True,
        description="When a change is undone after Odoo ran on the new version and the backup from before it is put back, "
        "first keep what the instance holds in a backup of its own: what was written after the change is in "
        "it. For updates that upgrade modules, production branch switches and changes of products. The "
        "instance is also away while that backup is taken. Too little free disk or a failed backup: a "
        "warning, and the change is undone without it. Off: what was written after the change is lost.",
    )
    update_keep_undone_days: int = Field(
        30,
        ge=0,
        le=3650,
        description="Days such a backup is kept, also while the keep policy is off; the newest backup of an instance "
        "stays longer. Copies in a backup storage follow that storage's own days. 0: until someone deletes it.",
    )
    update_backup_retry_times: int = Field(
        3,
        ge=0,
        le=100,
        description="Times an automatic update is tried again after its backup failed; each try stops Odoo for a "
        "moment. After the last one the update waits for a newer commit or a person. 0: it is not tried again.",
    )
    update_backup_retry_minutes: int = Field(
        15,
        ge=1,
        le=1440,
        description="Minutes before an automatic update whose backup failed is tried again; each pause is twice the one "
        "before, at most a day.",
    )
    seamless_updates_production: Literal["seamless", "restart"] = Field(
        "seamless",
        description="How a code-only update of a production instance (Docker) is applied: seamless (the new code "
        "starts beside the old one, is checked, and visitors switch over without a restart page) or restart (Odoo "
        "restarts with the new code, as before). Updates that upgrade modules always restart.",
    )
    seamless_updates_staging: Literal["seamless", "restart"] = Field(
        "seamless", description="The same for staging instances: seamless or restart."
    )
    seamless_updates_development: Literal["seamless", "restart"] = Field(
        "restart", description="The same for development instances: seamless or restart."
    )
    seamless_health_timeout_seconds: int = Field(
        300,
        ge=30,
        le=3600,
        description="How long the new code of a seamless update may take to start and pass its checks (seconds); "
        "after that the update falls back to a restart.",
    )
    seamless_drain_seconds: int = Field(
        60,
        ge=0,
        le=900,
        description="After visitors switch to the new code, how long requests still running on the old code may "
        "take to finish before it stops (seconds).",
    )
    seamless_schema_check: Literal["on", "off"] = Field(
        "on",
        description="Before switching, check that every stored field of the new code has its column in the "
        "database (on), and fall back to a restart with an upgrade when one is missing.",
    )
    seamless_upgrade_detection: Literal["safe", "strict"] = Field(
        "safe",
        description="How the panel decides that an update needs no module upgrade: safe (manifests, data, security, "
        "migrations and model fields count; other Python changes do not) or strict (every Python change counts too).",
    )
    code_check_max_file_kb: int = Field(
        2048,
        ge=64,
        le=65536,
        description="The largest Python file, in KB, that the panel reads to decide whether an update needs a module "
        "upgrade, or for an ERPNext app a migration; a larger one that changed counts as needing it.",
    )
    seamless_backup_code_only: Literal["on", "off"] = Field(
        "off",
        description="Take the before-update backup for seamless code-only updates too (on). Off: no backup, as the "
        "database is not changed and the previous code is kept for a rollback.",
    )
    seamless_keep_previous_hours: float = Field(
        24,
        ge=0,
        le=720,
        description="How long the previous code of a seamless update is kept for a one-click rollback (hours); 0: "
        "removed at once.",
    )
    seamless_upgrade_mode_production: Literal["rehearse_then_hold", "restart"] = Field(
        "rehearse_then_hold",
        description="How an update that upgrades modules reaches a production instance (Docker): rehearse_then_hold "
        "(the upgrade is first rehearsed on an online copy of the database while visitors keep working, then applied "
        "while the gateway holds visitors for a moment) or restart (Odoo stops, upgrades and starts, as before).",
    )
    seamless_upgrade_mode_staging: Literal["rehearse_then_hold", "restart"] = Field(
        "rehearse_then_hold", description="The same for staging instances: rehearse_then_hold or restart."
    )
    seamless_upgrade_mode_development: Literal["rehearse_then_hold", "restart"] = Field(
        "restart", description="The same for development instances: rehearse_then_hold or restart."
    )
    seamless_hold_seconds: int = Field(
        20,
        ge=0,
        le=300,
        description="While an upgrade is applied, how long the gateway holds new visits before it shows the "
        '"Updating" page instead (seconds); a short upgrade ends within it and visitors only wait.',
    )
    seamless_long_upgrade_minutes: float = Field(
        5,
        ge=0,
        le=1440,
        description="An upgrade whose rehearsal took longer than this (minutes) is a long one: it waits for approval "
        "where SEAMLESS_LONG_UPGRADE_ACTION_<STAGE> says ask.",
    )
    seamless_long_upgrade_action_production: Literal["ask", "proceed"] = Field(
        "ask",
        description='What a long upgrade of a production instance does after its rehearsal: ask ("Ready to apply" '
        "with Apply now and Apply at) or proceed (applied at once).",
    )
    seamless_long_upgrade_action_staging: Literal["ask", "proceed"] = Field(
        "proceed", description="The same for staging instances: ask or proceed."
    )
    seamless_long_upgrade_action_development: Literal["ask", "proceed"] = Field(
        "proceed", description="The same for development instances: ask or proceed."
    )
    seamless_fast_snapshot: Literal["on", "off"] = Field(
        "on",
        description="Before an upgrade is applied, take a fast snapshot (a PostgreSQL template copy of each database "
        "and a hard-linked copy of its files) to put back when the upgrade fails (on); the usual before-update "
        "backup when it cannot be taken. Off: always the usual backup.",
    )
    project_upgrade_mode: Literal["server", "rehearse_then_hold", "restart"] = Field(
        "server",
        description="What new projects choose for updates that upgrade modules: server (follow the "
        "SEAMLESS_UPGRADE_MODE_* setting of the instance's stage), rehearse_then_hold or restart. Each project and "
        "branch can change it.",
    )
    project_long_upgrade_action: Literal["server", "ask", "proceed"] = Field(
        "server",
        description="What new projects choose for long upgrades: server (follow the SEAMLESS_LONG_UPGRADE_ACTION_* "
        "setting of the instance's stage), ask or proceed. Each project and branch can change it.",
    )
    seamless_max_parallel: int = Field(
        1,
        ge=1,
        le=20,
        description="How many seamless updates (a code-only relay or an upgrade rehearsal, each a second copy of Odoo) "
        "may run at the same time on this server; more wait in the deploy queue.",
    )
    seamless_memory_headroom_percent: float = Field(
        20,
        ge=0,
        le=90,
        description="Memory of the server kept free when a seamless update starts its second copy of Odoo (percent of "
        "the server's memory): the update starts only when the copy's expected memory fits in what is free beyond it.",
    )
    seamless_when_full_production: Literal["wait", "wait_then_restart", "restart"] = Field(
        "wait",
        description="What a seamless update of a production instance does while the server has no room for its "
        "second copy: wait (in the deploy queue, until there is room or an admin chooses Update now with a restart), "
        "wait_then_restart (wait up to SEAMLESS_QUEUE_MAX_WAIT_MINUTES, then the usual restart update) or restart "
        "(the usual restart update at once).",
    )
    seamless_when_full_staging: Literal["wait", "wait_then_restart", "restart"] = Field(
        "wait_then_restart", description="The same for staging instances: wait, wait_then_restart or restart."
    )
    seamless_when_full_development: Literal["wait", "wait_then_restart", "restart"] = Field(
        "restart", description="The same for development instances: wait, wait_then_restart or restart."
    )
    seamless_queue_max_wait_minutes: float = Field(
        60,
        ge=1,
        le=10080,
        description="How long a seamless update whose stage says wait_then_restart waits for room before it falls "
        "back to the usual restart update (minutes).",
    )
    project_when_full: Literal["server", "wait", "wait_then_restart", "restart"] = Field(
        "server",
        description="What new projects choose for seamless updates while the server is full: server (follow the "
        "SEAMLESS_WHEN_FULL_* setting of the instance's stage), wait, wait_then_restart or restart. Each project and "
        "branch can change it.",
    )
    project_update_mode: Literal["server", "seamless", "restart"] = Field(
        "server",
        description="What new projects choose for applying code-only updates: server (follow the SEAMLESS_UPDATES_* "
        "setting of the instance's stage), seamless or restart. Each project and branch can change it.",
    )
    odoosh_ssh_enabled: bool = Field(
        False,
        description="Offer the move from Odoo.sh over SSH: a person gives the panel a key and a branch's SSH address, "
        "and the panel runs ordinary read commands (psql, pg_dump, tar) on that build to pull its database and "
        "filestore. Off: only the upload of a backup file.",
    )
    odoosh_ssh_panel_ip: str = Field(
        "",
        max_length=64,
        description="The public address this panel connects from, shown on the screen so a person can allow it in "
        "Odoo.sh. Empty: nothing is shown.",
    )
    odoosh_ssh_filestore_path: str = Field(
        "~/data/filestore",
        pattern=r"^[~A-Za-z0-9_./-]{1,100}$",
        description="The folder on an Odoo.sh build that holds one filestore folder per database.",
    )
    odoosh_ssh_max_gb: float = Field(
        20, gt=0, le=1000, description="The most data one pull may take from a build (dump and filestore), in GB."
    )
    odoosh_ssh_timeout_minutes: int = Field(60, ge=5, le=720, description="The longest one pull may take, in minutes.")
    odoosh_ssh_connect_timeout_seconds: int = Field(
        20, ge=5, le=120, description="How long the panel waits for a build to answer a connection, in seconds."
    )
    odoosh_ssh_retries: int = Field(
        2, ge=0, le=10, description="How many times a dump or a filestore is started again after a dropped connection."
    )
    odoosh_ssh_retry_pause_seconds: int = Field(
        15, ge=1, le=600, description="Seconds to wait before starting again after a dropped connection."
    )
    odoosh_ssh_min_seconds_between_pulls: int = Field(
        60,
        ge=0,
        le=3600,
        description="The shortest time between two pulls of one project, in seconds, so a build is never hit in a row.",
    )
    import_max_gb: float = Field(
        20,
        gt=0,
        le=1000,
        description="Largest database dump that can be uploaded with Import database (GB).",
    )
    log_download_max_lines: int = Field(
        100000,
        ge=1000,
        le=1000000,
        description="Lines a log download holds at most (the last ones).",
    )
    log_view_lines: int = Field(
        500,
        ge=100,
        le=5000,
        description="Lines the live view of an instance's Logs tab opens with and keeps while it follows the log "
        "(the most recent ones; 100 to 5000). Earlier lines are still read on request.",
    )
    log_view_refresh_seconds: str = Field(
        "5,30,60",
        description="The refresh intervals the live view of the Logs tab offers, in seconds, comma-separated (1 to 6 "
        "of them, each 1 to 3600); the first is the default until a browser picks another.",
    )

    @field_validator("log_view_refresh_seconds")
    @classmethod
    def _log_view_refresh_seconds(cls, value: str) -> str:
        parts = [part.strip() for part in value.split(",") if part.strip()]
        if not 1 <= len(parts) <= 6 or not all(p.isascii() and p.isdigit() and 1 <= int(p) <= 3600 for p in parts):
            raise ValueError("Give 1 to 6 whole numbers of seconds from 1 to 3600, comma-separated.")
        return ",".join(str(int(p)) for p in dict.fromkeys(parts))

    confirm_by_typing: bool = Field(
        True,
        description="Deleting an instance, upgrading its database to a newer Odoo version, and restoring, rolling "
        "back, rebuilding or importing a database over it ask the person to type the instance's name first. Off: a "
        'plain confirmation; the API still needs its confirmation (deleting: "confirm": true or the name).',
    )
    confirm_by_typing_actions: str = Field(
        ",".join(CONFIRM_ACTIONS),
        description="Which actions ask for the instance's name while CONFIRM_BY_TYPING is on, comma-separated: "
        "delete, upgrade (the database to a newer Odoo version, and cancelling it), restore, rollback, rebuild "
        "(staging from production), import (a database). The others ask a plain question.",
    )

    confirm_production_restart: bool = Field(
        True,
        description='Restarting a production instance asks first, and the API needs "confirm_production": true. '
        "Its users lose access for the minute it takes. Off: one press restarts it, as for development and staging.",
    )

    @field_validator("confirm_by_typing_actions")
    @classmethod
    def _confirm_by_typing_actions(cls, value: str) -> str:
        parts = [part.strip().lower() for part in value.split(",") if part.strip()]
        wrong = [part for part in parts if part not in CONFIRM_ACTIONS]
        if wrong:
            raise ValueError(f"Choose among {', '.join(CONFIRM_ACTIONS)}.")
        return ",".join(dict.fromkeys(parts))

    restore_to_new_instance: bool = Field(
        True,
        description='Offer "Restore to a new instance" next to Restore: a backup goes into a new instance of the same '
        "branch, or of another branch of its project in RESTORE_TO_NEW_STAGES; the instance it was taken from is not "
        "touched. Off: backups only go back into their instance, or into a new instance from New instance.",
    )
    recreate_keep_data: bool = Field(
        True,
        description="Let a new instance that brings back a deleted one keep the data of its backup as it is, with "
        "e-mail and scheduled actions on, when the person asks for it. Only under the deleted instance's name and in "
        "its project, and never where copies are masked. Off: such a backup is always neutralised, as it is by default.",
    )
    restore_to_new_stages: str = Field(
        "development,staging",
        description="The stages of the project's other branches a backup may go to as a new instance, "
        "comma-separated (development, staging, production); its own branch is always offered. Production also "
        "needs the right to restore in that branch, and a confirmation.",
    )

    @field_validator("restore_to_new_stages")
    @classmethod
    def _restore_to_new_stages(cls, value: str) -> str:
        parts = [part.strip().lower() for part in value.split(",") if part.strip()]
        if any(part not in STAGES for part in parts):
            raise ValueError("Choose among development, staging and production.")
        return ",".join(dict.fromkeys(parts))

    restore_to_new_name: str = Field(
        "{instance}-restored-{date}",
        description="The name a restored instance gets unless the person types one: {instance} (the instance the "
        "backup comes from, shortened to fit) and {date} (RESTORE_TO_NEW_DATE_FORMAT, in TIMEZONE); lower-case "
        "letters, digits and dashes otherwise. -2, -3... is added when the name is taken.",
    )

    @field_validator("restore_to_new_name")
    @classmethod
    def _restore_to_new_name(cls, value: str) -> str:
        rest = value.replace("{instance}", "").replace("{date}", "")
        if not value or len(value) > 40 or not re.fullmatch(r"[a-z0-9-]*", rest):
            raise ValueError("Use {instance}, {date}, lower-case letters, digits and dashes (at most 40).")
        return value

    restore_to_new_date_format: str = Field(
        "%y%m%d",
        description="How {date} is written in RESTORE_TO_NEW_NAME: %Y (year), %y (its last two digits), %m, %d, "
        "%H, %M, and dashes.",
    )

    @field_validator("restore_to_new_date_format")
    @classmethod
    def _restore_to_new_date_format(cls, value: str) -> str:
        if not re.fullmatch(r"(%[YymdHM]|-){1,12}", value):
            raise ValueError("Use %Y, %y, %m, %d, %H, %M and dashes.")
        return value

    # ---- Task 151: recovery checks, cutover, deploy results, ownership, handoff, mail checks, support, costs
    restore_test_every_days: int = Field(
        0,
        ge=0,
        le=365,
        description="Test that production's latest backup can really be restored, every this many days: it is "
        "restored into a temporary instance, checked (the database opens, the administrator can sign in, the number "
        "of installed modules matches the backup) and deleted again; the date of the last verified restore is shown "
        "on the production branch. 0: off (as before). Each project can change it.",
    )
    restore_test_offsite: bool = Field(
        True,
        description="A restore test also tests the latest off-site copy, when off-site backups are set up and the "
        "copy can be fetched.",
    )
    restore_test_results_kept: int = Field(
        30, ge=1, le=1000, description="Restore test results kept per instance (the newest ones)."
    )
    restore_preflight: bool = Field(
        True,
        description="Before a restore, check that the server has enough free disk (the state saved first plus the "
        "backup's data and RESTORE_SPACE_MARGIN_PERCENT) and memory (RESTORE_MIN_FREE_MEMORY_MB), and refuse the "
        "restore with the reason when it has not. Off: the restore starts without the check.",
    )
    restore_space_margin_percent: int = Field(
        10, ge=0, le=500, description="Extra free disk a restore needs, as a percentage of the backup's data."
    )
    restore_min_free_memory_mb: int = Field(
        256, ge=0, description="Free memory (MB) the server needs before a restore starts; 0: memory is not checked."
    )
    cutover_checklist: Literal["off", "offer", "require"] = Field(
        "offer",
        description="The cutover checklist of a production upgrade or move (downtime estimate, freezing writes, final "
        'backup, checks afterwards, the way back). "offer": shown and saved in the activity log when ticked, nothing '
        'waits for it (as before); "require": the upgrade or move of production waits until it is complete and saved '
        'within CUTOVER_CHECKLIST_VALID_HOURS; "off": not shown.',
    )
    cutover_checklist_steps: str = Field(
        "downtime,freeze,final_backup,verify,backout",
        description="The steps of the cutover checklist, comma-separated, in order: downtime, freeze, final_backup, "
        "notify, verify, backout.",
    )

    @field_validator("cutover_checklist_steps")
    @classmethod
    def _cutover_checklist_steps(cls, value: str) -> str:
        known = ("downtime", "freeze", "final_backup", "notify", "verify", "backout")
        parts = [part.strip() for part in value.split(",") if part.strip()]
        if not parts or any(part not in known for part in parts) or len(set(parts)) != len(parts):
            raise ValueError(f"Use one or more of {', '.join(known)}, each once.")
        return ",".join(parts)

    cutover_checklist_valid_hours: int = Field(
        24, ge=1, le=720, description="How long a saved cutover checklist counts for the upgrade or move, in hours."
    )
    failure_log_lines: int = Field(
        40,
        ge=0,
        le=500,
        description='Lines of the failed step kept with a failed job and its build, with secrets hidden, so "Why it '
        "failed\" can show them after a restart to people who may read the branch's logs (the last lines, newest "
        "last); 0: none kept.",
    )
    build_failed_modules_status: Literal["warning", "failed"] = Field(
        "warning",
        description="The result of a build whose code was deployed but some modules failed to upgrade: "
        '"warning" (as before) or "failed". Either way the build shows the module result next to the code.',
    )
    install_python_requirements: bool = Field(
        True,
        description="Builds and code updates install the Python libraries listed in the code's requirements.txt files "
        "(the repository's root, each module folder and submodules) for that instance, before Odoo starts. Each "
        "project and branch can change it.",
    )
    install_python_requirements_timeout_seconds: int = Field(
        600, ge=30, le=7200, description="Longest the installation of an instance's Python requirements may take."
    )
    install_python_requirements_max_mb: int = Field(
        500,
        ge=10,
        le=20000,
        description="Most space one instance's installed Python requirements may take, in MB; more fails the build.",
    )
    requirements_pinned_only: bool = Field(
        False,
        description="Only exact versions are accepted in requirements.txt (such as hijridate==2.5.0); a line "
        "without one fails the build.",
    )
    requirements_require_hashes: bool = Field(
        False,
        description="Every requirement must carry its --hash=sha256:..., and pip checks each download against it.",
    )
    requirements_allow: str = Field(
        "",
        max_length=4000,
        description="When set, only these Python packages may be installed from requirements.txt, comma-separated "
        "(their pip names); empty: any package.",
    )
    requirements_deny: str = Field(
        "",
        max_length=4000,
        description="Python packages that may never be installed from requirements.txt, comma-separated (their pip "
        "names).",
    )
    requirements_protect_system: bool = Field(
        True,
        description="pip may not replace a library that the Odoo image already has (in another version): the "
        "versions in the image are given to pip as constraints, so Odoo keeps the libraries it was tested with.",
    )

    @field_validator("requirements_allow", "requirements_deny")
    @classmethod
    def _requirement_names(cls, value: str) -> str:
        import re

        chosen = [part.strip() for part in value.split(",") if part.strip()]
        if any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", part) for part in chosen):
            raise ValueError("must be Python package names such as hijridate, comma-separated")
        return ",".join(dict.fromkeys(chosen))

    build_preflight: bool = Field(
        True,
        description="Before a build of a project's branch takes a place in the queue, check the repository can be "
        "read, the branch exists and every submodule's address is allowed, and stop at once with the exact reason. "
        "Off: these problems show up later, during the build.",
    )
    build_preflight_pinned: bool = Field(
        False,
        description="The repository check before a build also checks that each submodule's pinned commit can be "
        "fetched (one more request per submodule).",
    )
    build_preflight_timeout_seconds: int = Field(
        20, ge=1, le=300, description="Seconds each check before a build may take."
    )
    create_access_check: bool = Field(
        True,
        description="The New instance form and a branch's Create instance dialog check, before Create, that the "
        "panel can read the repository, the branch exists and every submodule's repository can be read; while "
        "something is wrong the problem and its fix are shown and Create waits. Off: the forms do not check (the "
        "creation itself still checks first while BUILD_PREFLIGHT is on).",
    )
    create_repository_check: bool = Field(
        True,
        description="Creating an instance of a repository, connecting one or adding a submodule first asks once whether "
        "the panel can read it and whether it has the branch, and says so at once when not. A branch the panel knows "
        "is accepted when the repository does not answer. Off: the work starts and fails later.",
    )
    create_repository_check_seconds: int = Field(
        10,
        ge=1,
        le=60,
        description="Seconds that question may take at most, waiting for other git processes included.",
    )
    create_access_check_cache_seconds: int = Field(
        60,
        ge=0,
        le=3600,
        description="Seconds the result of the code access check before creating is reused for the same repository "
        "and branch, so filling in the form does not ask again and again (Check again always asks anew; 0: never "
        "reused).",
    )
    errors_technical_details: bool = Field(
        False,
        description="Failure and problem messages are written in plain words, without the names of the tools "
        "behind them. On: administrators (settings.manage) also see a folded Technical details line with the "
        "original technical reason under the message.",
    )
    git_max_parallel: int = Field(
        4,
        ge=1,
        le=64,
        description="Most git processes the panel runs at once to read repositories (its own copies of them, the "
        "module lists, the checks before a build); the others wait their turn.",
    )
    instance_owner_change: Literal["off", "owner_and_admins", "admins"] = Field(
        "owner_and_admins",
        description="Who may change the owner of a staging or development instance: owner_and_admins (its owner and "
        "the project's administrators), admins (the project's administrators only), or off.",
    )
    project_handoff_export: bool = Field(
        True,
        description="Project administrators can download a project's handoff pack: a signed archive with its "
        "repository and branches, settings, people and roles, latest backups with checksums, off-site locations and "
        "recovery steps (never passwords or keys).",
    )
    project_transfer: bool = Field(
        True,
        description="A project's owner (or an administrator) can hand the project over to another account that has "
        "access to it, after typing the project's name.",
    )
    full_export: bool = Field(
        True,
        description="Administrators can download a full export of the panel in one click: every project's handoff "
        "pack (backups with checksums, code links, settings) in one archive.",
    )
    plan_end_notice_days: int = Field(
        14,
        ge=0,
        le=365,
        description="Days before a trial or plan ends that the Plan page shows what will stop and offers the full "
        "export; 0: only once it has ended.",
    )
    mail_inbound_test: bool = Field(
        False,
        description="Staging and development instances get a test inbound address (<instance>@MAIL_INBOUND_DOMAIN): "
        "e-mails sent there are delivered into that instance only, through Odoo's incoming mail, to test aliases and "
        "ticket routing. The panel's form can also send one. Never for production.",
    )
    mail_inbound_domain: str = Field(
        "",
        description="The domain of the test inbound addresses (its MX record points at this server). Empty: only "
        "the panel's form can deliver test e-mails.",
    )
    mail_status_production: bool = Field(
        True,
        description="Production instances show their outgoing mail: sent, failed and queued e-mails of the last "
        "MAIL_STATUS_DAYS days and the last error, read from Odoo's mail queue (never the messages themselves).",
    )
    mail_status_days: int = Field(7, ge=1, le=90, description="Days of outgoing mail the mail status counts.")
    mail_daily_limit: int = Field(
        0,
        ge=0,
        description="The number of e-mails a production instance may send a day with your mail provider, shown next "
        "to what it sent today; 0: no limit shown.",
    )
    support_contact: str = Field(
        "",
        description="Who supports this panel's users (a name, an e-mail address or a link), shown on every "
        "instance's Who is responsible card. Empty: the help panel's support address.",
    )
    support_bundle_email: str = Field(
        "",
        description="The support team's e-mail address that Send to support sends an instance's support bundle to "
        "(recent log lines, versions, recent changes), after the person checks what is included. Empty: no button.",
    )

    @field_validator("support_bundle_email")
    @classmethod
    def _support_bundle_email(cls, value: str) -> str:
        value = value.strip()
        if value and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("Enter one e-mail address, or leave it empty.")
        return value

    support_bundle_log_lines: int = Field(
        300, ge=10, le=5000, description="Recent log lines a support bundle may include."
    )
    server_monthly_cost: float = Field(
        0,
        ge=0,
        description="What this server costs a month, entered by the owner: the cost view shares it between the "
        "projects by the instances they run. 0: no cost view.",
    )
    cost_currency: str = Field("USD", description="The currency of the cost view (a three-letter code).")

    @field_validator("cost_currency")
    @classmethod
    def _cost_currency(cls, value: str) -> str:
        value = value.strip().upper()
        if not re.fullmatch(r"[A-Z]{3}", value):
            raise ValueError("Use a three-letter currency code, for example USD.")
        return value

    cost_per_environment: float = Field(
        0,
        ge=0,
        description="What one environment costs a month with per-environment hosting, for the comparison in the "
        "cost view; 0: no comparison.",
    )

    backup_retention: bool = Field(
        False,
        description="Delete local backups by age (instances/backup_retention.py). Off: nothing is deleted by age, "
        "as before. The newest good backup of each instance is never deleted.",
    )
    backup_keep_days_production: int = Field(
        14, ge=1, le=3650, description="Days a production instance's daily and before-update backups are kept."
    )
    backup_keep_days_other: int = Field(
        7,
        ge=1,
        le=3650,
        description="Days staging and development instances' daily and before-update backups are kept.",
    )
    backup_keep_manual_days: int = Field(
        30,
        ge=1,
        le=3650,
        description="Days manual backups and the backups taken before an instance was deleted are kept.",
    )
    backup_keep_before_upgrade_days: int = Field(
        0,
        ge=0,
        le=3650,
        description="Days the backups taken before an Odoo upgrade are kept. 0: as before, the days of "
        "BACKUP_KEEP_DAYS_PRODUCTION (production) or BACKUP_KEEP_DAYS_OTHER (the others).",
    )
    backup_keep_daily: int = Field(
        7,
        ge=1,
        le=3650,
        description="Daily backups kept per instance while BACKUP_RETENTION is on: the newest of each of this many "
        "most recent days that have one. When unset, an older BACKUP_KEEP_DAYS_PRODUCTION or BACKUP_KEEP_DAYS_OTHER "
        "that was set gives the number for its stage.",
    )
    backup_keep_weekly: int = Field(
        4,
        ge=0,
        le=520,
        description="Also kept: the newest daily backup of each of this many most recent weeks (starting on "
        "BACKUP_KEEP_WEEK_START) that have one; 0: none.",
    )
    backup_keep_week_start: Literal["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"] = (
        Field("monday", description="The day a week starts on for BACKUP_KEEP_WEEKLY (in TIMEZONE).")
    )
    backup_keep_monthly: int = Field(
        3,
        ge=0,
        le=600,
        description="Also kept: the newest daily backup of each of this many most recent months that have one; 0: none.",
    )

    # ------------------------------------------------------------------ backup storage (backup_storage/, docs/ADMIN_GUIDE.md "Backup storage")
    backup_storage: str = Field(
        "",
        description="Where copies of backups are also kept, comma-separated destination names: local (a mounted "
        "folder, BACKUP_STORAGE_LOCAL_PATH) or a destination plugin installed from the marketplace (group "
        "sudoo.backups: S3, SFTP...). Empty: nowhere (as before). Needs the plan's off-site backups.",
    )
    backup_storage_local_path: str = Field(
        "",
        description="local: the folder the copies go to, as the panel's container sees it (a NAS or a second disk "
        "mounted into it). It must exist; a missing folder is reported as unreachable, never created.",
    )
    backup_storage_encrypt: bool = Field(
        True,
        description="Encrypt every copy before it leaves the panel (AES-256-GCM, the key kept in the vault), so a "
        "destination only ever holds encrypted files.",
    )
    backup_storage_bandwidth_kbps: int = Field(
        0, ge=0, le=10_000_000, description="Upload and download speed limit per copy in KB/s; 0: no limit."
    )
    backup_storage_kinds: str = Field(
        "manual,daily,hourly,deletion",
        description="Which backups are copied, comma-separated: manual, daily, hourly, deletion, before-update, "
        "before-restore, before-rollback, before-repair, staging-copy, before-upgrade.",
    )
    backup_storage_keep_days: int = Field(
        0,
        ge=0,
        le=36500,
        description="Copies older than this many days are deleted from each destination after a new copy (the "
        "newest of each instance always stays); 0: never (a destination's own lifecycle rules may still apply).",
    )

    # ------------------------------------------------------------------ off-site copies (offsite/, docs/ADMIN_GUIDE.md "Off-site copies")
    offsite_backups: bool = Field(
        False,
        description="Copy backups off this server, to the storage OFFSITE_PROVIDER chooses (S3-compatible storage, "
        "an SFTP server, a WebDAV folder or Google Drive), each copy with a manifest of SHA-256 checksums signed with "
        "the panel's Ed25519 key.",
    )
    offsite_endpoint: str = Field(
        "",
        description="Address of the storage's S3 API, e.g. https://<account>.r2.cloudflarestorage.com or "
        "https://s3.eu-central-1.amazonaws.com (https; http only for localhost).",
    )
    offsite_region: str = Field(
        "auto", description='Region of the bucket ("auto" for Cloudflare R2; us-east-1, eu-central-1, ... otherwise).'
    )
    offsite_bucket: str = Field("", description="The bucket the copies go to (create it first; keep it private).")
    offsite_prefix: str = Field(
        "sudoo", description="Folder inside the bucket for this panel's copies (several panels can share a bucket)."
    )
    offsite_addressing: Literal["path", "virtual"] = Field(
        "path",
        description='How the bucket is addressed: "path" (endpoint/bucket/file: R2, MinIO, B2, S3) or "virtual" '
        "(bucket.endpoint/file).",
    )
    offsite_access_key_id: str = Field("", description="Access key ID of a key that may read and write the bucket.")
    offsite_secret_access_key: str = Field("", description="The secret of that access key (stored encrypted).")
    offsite_provider: Literal["s3", "sftp", "webdav", "gdrive"] = Field(
        "s3",
        description='Where new off-site copies go: "s3" (S3-compatible storage: the OFFSITE_ENDPOINT... settings), '
        '"sftp" (a server reached over SSH), "webdav" (a WebDAV folder) or "gdrive" (a Google Drive folder). Copies '
        "made before a change stay where they are and stay listed.",
    )
    offsite_sftp_host: str = Field("", description="SFTP: the server's host name or IP address.")
    offsite_sftp_port: int = Field(22, ge=1, le=65535, description="SFTP: the server's SSH port.")
    offsite_sftp_user: str = Field("", description="SFTP: the user name to sign in with.")
    offsite_sftp_password: str = Field(
        "", description="SFTP: the password (stored encrypted); leave it empty when a private key is used."
    )
    offsite_sftp_private_key: str = Field(
        "",
        description="SFTP: a private key without a passphrase, in OpenSSH or PEM format (stored encrypted); used "
        "instead of the password when set.",
    )
    offsite_sftp_host_key: str = Field(
        "",
        description="SFTP: the server's public host key (as ssh-keyscan prints it: type and key, e.g. ssh-ed25519 "
        "AAAA...). Required: the connection is refused when the server shows another key.",
    )
    offsite_sftp_path: str = Field(
        "sudoo-backups",
        description="SFTP: the folder copies go to (relative to the user's home folder, or absolute); made when "
        "missing.",
    )
    offsite_webdav_url: str = Field(
        "",
        description="WebDAV: the address of the folder copies go to, e.g. https://cloud.example.com/remote.php/dav/"
        "files/backup/sudoo (https; http only for localhost).",
    )
    offsite_webdav_user: str = Field("", description="WebDAV: the user name.")
    offsite_webdav_password: str = Field("", description="WebDAV: the password or app password (stored encrypted).")
    offsite_gdrive_folder_id: str = Field(
        "",
        description="Google Drive: the ID of the folder copies go to (the last part of its address). A service "
        "account needs a folder in a shared drive that it is a member of.",
    )
    offsite_gdrive_service_account: str = Field(
        "",
        description="Google Drive: the JSON key of a service account (stored encrypted). Leave it empty to use an "
        "OAuth refresh token instead.",
    )
    offsite_gdrive_client_id: str = Field("", description="Google Drive, OAuth: the client ID of your OAuth client.")
    offsite_gdrive_client_secret: str = Field(
        "", description="Google Drive, OAuth: the client secret of that client (stored encrypted)."
    )
    offsite_gdrive_refresh_token: str = Field(
        "", description="Google Drive, OAuth: a refresh token with the Drive scope (stored encrypted)."
    )
    offsite_other_stages: bool = Field(
        False,
        description="Copy the backups of staging and development instances off-site too (production instances' "
        "backups are always copied while off-site copies are on).",
    )
    offsite_kinds: str = Field(
        "manual,daily,deletion",
        description="Which backups are copied, comma-separated: manual, daily, deletion, before-update, "
        "before-restore, before-rollback, before-repair, staging-copy, before-upgrade.",
    )
    offsite_keep_daily_production: int = Field(
        30, ge=1, le=3650, description="Production: keep the newest copy of each of this many most recent days."
    )
    offsite_keep_monthly_production: int = Field(
        12, ge=0, le=600, description="Production: keep the newest copy of each of this many most recent months too."
    )
    offsite_keep_daily_other: int = Field(
        7, ge=1, le=3650, description="Staging and development: keep the newest copy of each of this many days."
    )
    offsite_keep_monthly_other: int = Field(
        0, ge=0, le=600, description="Staging and development: keep the newest copy of each of this many months too."
    )
    offsite_verify_days: float = Field(
        7,
        ge=0,
        le=365,
        description="Download and check the newest copy of each instance again when none was verified for this many "
        "days (signature and every checksum); 0: only when someone asks.",
    )
    offsite_timeout_seconds: float = Field(
        60, ge=5, le=600, description="Seconds one request to the storage may wait for an answer."
    )

    @field_validator("offsite_endpoint")
    @classmethod
    def _offsite_endpoint(cls, value: str) -> str:
        from urllib.parse import urlsplit

        value = value.strip().rstrip("/")
        if not value:
            return ""
        try:
            parts = urlsplit(value)
            host = parts.hostname
        except ValueError:
            raise ValueError("must be an https:// address") from None
        local = host in ("localhost", "127.0.0.1", "::1")
        if parts.scheme not in ("https", "http") or not host or (parts.scheme == "http" and not local):
            raise ValueError("must be an https:// address (http:// only for localhost)")
        if parts.username or parts.password or parts.query or parts.fragment or parts.path not in ("", "/"):
            raise ValueError("must be a plain address such as https://s3.eu-central-1.amazonaws.com, without a path")
        return value

    @field_validator("offsite_region")
    @classmethod
    def _offsite_region(cls, value: str) -> str:
        import re

        value = value.strip() or "auto"
        if not re.fullmatch(r"[a-z0-9-]{1,40}", value):
            raise ValueError("must be a region name such as auto, us-east-1 or eu-central-1")
        return value

    @field_validator("offsite_bucket")
    @classmethod
    def _offsite_bucket(cls, value: str) -> str:
        import re

        value = value.strip()
        if value and not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", value):
            raise ValueError("must be a bucket name: 3-63 lowercase letters, digits, dots and hyphens")
        return value

    @field_validator("offsite_prefix")
    @classmethod
    def _offsite_prefix(cls, value: str) -> str:
        import re

        value = value.strip().strip("/")
        if value and (not re.fullmatch(r"[A-Za-z0-9._/-]{1,200}", value) or ".." in value or "//" in value):
            raise ValueError("must be a folder name of letters, digits, dots, hyphens, underscores and slashes")
        return value

    @field_validator("offsite_access_key_id")
    @classmethod
    def _offsite_access_key_id(cls, value: str) -> str:
        import re

        value = value.strip()
        if value and not re.fullmatch(r"[A-Za-z0-9._+/=-]{1,256}", value):
            raise ValueError("is not an access key ID")
        return value

    @field_validator("offsite_sftp_host")
    @classmethod
    def _offsite_sftp_host(cls, value: str) -> str:
        value = value.strip().lower()
        if value.startswith("[") and value.endswith("]"):
            value = value[1:-1]
        if value and (not re.fullmatch(r"[a-z0-9:._-]{1,253}", value) or value.startswith(("-", "."))):
            raise ValueError("must be a host name or an IP address")
        return value

    @field_validator("offsite_sftp_user", "offsite_webdav_user")
    @classmethod
    def _offsite_user(cls, value: str) -> str:
        value = value.strip()
        if value and (not re.fullmatch(r"[A-Za-z0-9@._+-]{1,128}", value) or value.startswith("-")):
            raise ValueError("must be a user name of letters, digits and . _ + - @")
        return value

    @field_validator("offsite_sftp_private_key")
    @classmethod
    def _offsite_sftp_private_key(cls, value: str) -> str:
        """A private key pasted into one line (its line breaks lost) is put back into lines."""
        value = value.replace("\\n", "\n").replace("\r", "").strip()
        if not value:
            return ""
        found = re.fullmatch(r"(-----BEGIN ([A-Z0-9 ]+)-----)\s*(.+?)\s*(-----END \2-----)", value, re.DOTALL)
        if not found or "PRIVATE KEY" not in found[2]:
            raise ValueError(
                "must be a private key (-----BEGIN ... PRIVATE KEY----- ... -----END ... PRIVATE KEY-----)"
            )
        if "ENCRYPTED" in found[2] or "Proc-Type: 4,ENCRYPTED" in value:
            raise ValueError("must be a private key without a passphrase")
        body = "".join(found[3].split())
        if not re.fullmatch(r"[A-Za-z0-9+/=]+", body):
            raise ValueError("is not a private key: its middle part must be base64")
        lines = [body[i : i + 70] for i in range(0, len(body), 70)]
        return "\n".join([found[1], *lines, found[4]]) + "\n"

    @field_validator("offsite_sftp_host_key")
    @classmethod
    def _offsite_sftp_host_key(cls, value: str) -> str:
        """`type base64`, also accepted as a whole ssh-keyscan or known_hosts line (host first, comment last)."""
        parts = value.split()
        if not parts:
            return ""
        types = r"(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp(256|384|521)|sk-ssh-ed25519@openssh\.com|sk-ecdsa-sha2-nistp256@openssh\.com)"
        for index, part in enumerate(parts[:-1]):
            if re.fullmatch(types, part) and re.fullmatch(r"[A-Za-z0-9+/]{40,}={0,3}", parts[index + 1]):
                return f"{part} {parts[index + 1]}"
        raise ValueError("must be the server's public host key, e.g. ssh-ed25519 AAAA... (ssh-keyscan prints it)")

    @field_validator("offsite_sftp_path")
    @classmethod
    def _offsite_sftp_path(cls, value: str) -> str:
        value = value.strip()
        value = value.rstrip("/") or value
        if value and (not re.fullmatch(r"[A-Za-z0-9._/~-]{1,300}", value) or ".." in value.split("/")):
            raise ValueError("must be a folder of letters, digits, dots, hyphens, underscores and slashes")
        return value

    @field_validator("offsite_webdav_url")
    @classmethod
    def _offsite_webdav_url(cls, value: str) -> str:
        from urllib.parse import urlsplit

        value = value.strip().rstrip("/")
        if not value:
            return ""
        try:
            parts = urlsplit(value)
            host = parts.hostname
        except ValueError:
            raise ValueError("must be an https:// address") from None
        local = host in ("localhost", "127.0.0.1", "::1")
        if parts.scheme not in ("https", "http") or not host or (parts.scheme == "http" and not local):
            raise ValueError("must be an https:// address (http:// only for localhost)")
        if parts.username or parts.password or parts.query or parts.fragment:
            raise ValueError("must be an address without a user name, password, query or fragment")
        return value

    @field_validator("offsite_gdrive_folder_id")
    @classmethod
    def _offsite_gdrive_folder_id(cls, value: str) -> str:
        value = value.strip()
        found = re.search(r"/folders/([A-Za-z0-9_-]+)", value)  # the whole address pasted
        value = found[1] if found else value
        if value and not re.fullmatch(r"[A-Za-z0-9_-]{10,200}", value):
            raise ValueError("must be a folder ID (the last part of the folder's address)")
        return value

    @field_validator("offsite_gdrive_service_account")
    @classmethod
    def _offsite_gdrive_service_account(cls, value: str) -> str:
        value = value.strip()
        if not value:
            return ""
        try:
            found = json.loads(value)
        except ValueError:
            raise ValueError("must be the JSON key of a service account") from None
        if not isinstance(found, dict) or found.get("type") != "service_account":
            raise ValueError('must be the JSON key of a service account ("type": "service_account")')
        for key in ("client_email", "private_key"):
            if not isinstance(found.get(key), str) or not found[key]:
                raise ValueError(f"must be the JSON key of a service account (it has no {key})")
        token_uri = found.get("token_uri", "https://oauth2.googleapis.com/token")
        if token_uri != "https://oauth2.googleapis.com/token":
            raise ValueError("must be a Google service account key (token_uri https://oauth2.googleapis.com/token)")
        return json.dumps(found, separators=(",", ":"))

    @field_validator("offsite_gdrive_client_id")
    @classmethod
    def _offsite_gdrive_client_id(cls, value: str) -> str:
        value = value.strip()
        if value and not re.fullmatch(r"[A-Za-z0-9._-]{1,200}", value):
            raise ValueError("must be an OAuth client ID, e.g. 1234-abc.apps.googleusercontent.com")
        return value

    @field_validator("offsite_gdrive_refresh_token", "offsite_gdrive_client_secret", "offsite_webdav_password")
    @classmethod
    def _offsite_one_line(cls, value: str) -> str:
        if "\n" in value.strip() or "\r" in value:
            raise ValueError("must be one line")
        return value.strip()

    @field_validator("backup_storage")
    @classmethod
    def _backup_storage(cls, value: str) -> str:
        names = [part.strip() for part in value.split(",") if part.strip()]
        for name in names:
            if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,40}", name):
                raise ValueError(f"{name[:40]!r} is not a destination name")
        return ",".join(dict.fromkeys(names))

    @field_validator("backup_storage_kinds")
    @classmethod
    def _backup_storage_kinds(cls, value: str) -> str:
        known = ("manual", "daily", "hourly", "deletion", "before-update", "before-restore", "before-rollback",
                 "before-repair", "staging-copy", "before-upgrade")  # fmt: skip
        kinds = [part.strip() for part in value.split(",") if part.strip()]
        unknown = [kind for kind in kinds if kind not in known]
        if unknown:
            raise ValueError(f"unknown kind {unknown[0][:30]!r}; use {', '.join(known)}")
        return ",".join(dict.fromkeys(kinds))

    @field_validator("offsite_kinds")
    @classmethod
    def _offsite_kinds(cls, value: str) -> str:
        known = (
            "manual",
            "daily",
            "deletion",
            "before-update",
            "before-restore",
            "before-rollback",
            "before-repair",
            "staging-copy",
            "before-upgrade",
        )
        kinds = [part.strip() for part in value.split(",") if part.strip()]
        unknown = [kind for kind in kinds if kind not in known]
        if unknown:
            raise ValueError(f"unknown kind {unknown[0][:40]!r}; use {', '.join(known)}")
        return ",".join(dict.fromkeys(kinds))

    # ------------------------------------------------------------------ alerts (alerts/, docs/ADMIN_GUIDE.md "Alerts")
    alerts: bool = Field(
        True,
        description="Tell people when something needs attention (a failed job, an instance down, a full disk), by "
        "e-mail and webhooks; off: no alert is sent or listed.",
    )
    alert_super_admins: bool = Field(True, description="Send alert e-mails to every super admin with an address.")
    super_admin_mail_updates: bool = Field(
        True, description="E-mail super admins when a newer version of the panel is available (once per version)."
    )
    super_admin_mail_plugins: bool = Field(
        True,
        description="E-mail super admins about plugins and premium features: a licence that ends, one switched off, "
        "back on or removed. This includes the security warning that a plugin's files were changed: off, that "
        "warning is only in the audit log.",
    )
    super_admin_mail_account_requests: bool = Field(
        True,
        description="E-mail super admins when someone asks for an account (Request access). Administrators are still "
        "e-mailed; off, the request waits on the Accounts page.",
    )
    super_admin_mail_sub_addresses: bool = Field(
        True,
        description="E-mail super admins when an account gets an address that shares its inbox with another one "
        "(SUB_ADDRESS_POLICY flag). This is a security notice: off, it is only in the audit log.",
    )
    super_admin_mail_access_rules: bool = Field(
        True,
        description="E-mail super admins when someone changes who may reach an instance (its access rules). This is a "
        "security notice: off, a super admin finds the change only in the audit log. The project's admins and clients "
        "are still e-mailed.",
    )
    super_admin_mail_maintenance: bool = Field(
        True,
        description="E-mail super admins about planned maintenance: planned, reminders and the result. "
        "Administrators and clients are not affected.",
    )
    super_admin_mail_projects: bool = Field(
        True,
        description="E-mail super admins what a project's admins get: requests for temporary access, access reviews, "
        "and forced or scheduled updates. Off: only the project's other admins are e-mailed, so a request in a "
        "project without one waits until someone opens the project.",
    )
    super_admin_mail_demo_requests: bool = Field(
        True, description="E-mail super admins when someone asks for a demo. Others who manage demos still are."
    )
    alert_emails: str = Field(
        "", description="More addresses that receive alert e-mails, comma-separated (an on-call mailbox, say)."
    )
    alert_job_failed: bool = Field(True, description="Alert when a job fails (with its plain hint and a link).")
    alert_update_failed: bool = Field(
        True, description="Alert when an update failed and was rolled back, or its rollback failed too."
    )
    alert_backup_failed: bool = Field(True, description="Alert when a backup fails (manual, daily or before a change).")
    alert_instance_down: bool = Field(
        True, description="Alert when an instance that should run does not answer for alert_instance_down_minutes."
    )
    alert_instance_down_minutes: float = Field(
        5, ge=1, le=1440, description="Minutes an instance must stay down before the alert."
    )
    alert_wait_for_modules: bool = Field(
        True,
        description="Do not count an instance as down while the application installs or updates modules: it answers "
        "nobody then. The minutes count from the last sign of that work in its log.",
    )
    stall_watch: bool = Field(
        True,
        description="Look at an instance that runs but does not answer: whether it works, for example on modules, or "
        "hangs, and why.",
    )
    stall_minutes: float = Field(
        3, ge=1, le=1440, description="Minutes in which nothing moves in an instance that does not answer until it "
        "counts as stuck."
    )  # fmt: skip
    stall_cpu_percent: float = Field(
        5, ge=0.1, le=100, description="Percent of one processor core, on average, above which an instance that does "
        "not answer counts as working."
    )  # fmt: skip
    stall_long_minutes: float = Field(
        30, ge=1, le=10080, description="Minutes after which an instance that works, answers nobody and writes "
        "nothing new into its log is reported too."
    )  # fmt: skip
    stall_page_seconds: float = Field(
        20, ge=0, le=3600, description="Seconds an instance must not answer, while it installs modules or hangs, until "
        "its visitors get a page that says so instead of waiting. 0: never."
    )  # fmt: skip
    stall_ask_where: bool = Field(
        True,
        description="Ask an application that hangs where in its code it stands. It writes the answer into its own log "
        "and goes on.",
    )
    stall_end_program_minutes: float = Field(
        0, ge=0, le=1440, description="Minutes an instance must be stuck until a program it started and waits for (such "
        "as one that prints a document) is ended by itself. An installation that needs it may end with it. "
        "0: never, somebody decides on the instance's page."
    )  # fmt: skip
    install_modules_max_minutes: float = Field(
        60, ge=1, le=1440, description="Minutes installing modules from an instance's page may take. After that it is "
        "stopped and the instance put back."
    )  # fmt: skip
    install_modules_quiet_minutes: float = Field(
        0, ge=0, le=1440, description="Minutes an installation from an instance's page may write nothing new until it is "
        "stopped by itself and the instance put back. 0: never, somebody decides on the instance's page."
    )  # fmt: skip
    alert_disk: bool = Field(True, description="Alert when the free disk falls below alert_disk_free_percent.")
    alert_storage: bool = Field(
        True,
        description="Alert when an instance's database and files reach storage_warning_percent of its storage quota, "
        "and again (every day for production) when they are over it.",
    )
    alert_disk_free_percent: float = Field(
        10, ge=1, le=90, description="Free disk, in % of the disk holding ODOO_ROOT, below which the alert is sent."
    )
    alert_memory: bool = Field(
        True,
        description="Alert when server memory stays above capacity_warning_percent for alert_memory_minutes.",
    )
    alert_memory_minutes: float = Field(
        10, ge=1, le=1440, description="Minutes memory must stay above the warning before the alert."
    )
    alert_drift: bool = Field(True, description="Alert when an instance was changed outside the panel (drift).")
    alert_offsite_failed: bool = Field(
        True, description="Alert when a backup could not be copied off-site, or a copy failed its check."
    )
    alert_offsite_missing: bool = Field(
        True,
        description="Alert when a production instance has had no successful off-site copy for "
        "alert_offsite_missing_hours (while off-site copies are on).",
    )
    alert_offsite_missing_hours: float = Field(
        26,
        ge=1,
        le=720,
        description="Hours without a successful off-site copy of a production instance before the alert.",
    )
    alert_public_link: bool = Field(
        True,
        description="Alert when the panel or a running instance has no public link for alert_public_link_minutes.",
    )
    alert_public_link_minutes: float = Field(
        10, ge=1, le=1440, description="Minutes without a public link before the alert."
    )
    alert_certificate: bool = Field(
        True,
        description="Alert when a custom domain's certificate cannot be issued or renewed, or expires within "
        "alert_certificate_days.",
    )
    alert_certificate_days: float = Field(
        14, ge=1, le=60, description="Days before a certificate expires from which it is shown and alerted as expiring."
    )
    alert_recovery: bool = Field(
        True, description="Send a notice when a problem that was alerted is over (back online, disk freed)."
    )
    alert_quiet_minutes: float = Field(
        60, ge=0, le=10080, description="The same alert is sent at most once in this many minutes; 0: every time."
    )
    alert_digest: bool = Field(
        False,
        description="E-mail one summary a day instead of each alert as it happens (webhooks and the bell still "
        "get each alert at once).",
    )
    alert_digest_time: str = Field(
        "08:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$", description="When the daily summary is sent (HH:MM, TIMEZONE)."
    )
    alert_webhook_timeout_seconds: float = Field(
        10, ge=1, le=60, description="Seconds a webhook may take to answer before the delivery counts as failed."
    )
    alert_webhook_1_url: str = Field("", description="Webhook 1: address alerts are posted to (https).")
    alert_webhook_1_secret: str = Field("", description="Webhook 1: key of the X-Sudoo-Signature HMAC-SHA256.")
    alert_webhook_1_format: Literal["json", "slack", "discord", "teams"] = Field(
        "json", description='Webhook 1: "json" (signed JSON), "slack", "discord" or "teams" (incoming webhooks).'
    )
    alert_webhook_2_url: str = Field("", description="Webhook 2: address alerts are posted to (https).")
    alert_webhook_2_secret: str = Field("", description="Webhook 2: key of the X-Sudoo-Signature HMAC-SHA256.")
    alert_webhook_2_format: Literal["json", "slack", "discord", "teams"] = Field(
        "json", description='Webhook 2: "json", "slack", "discord" or "teams".'
    )
    alert_webhook_3_url: str = Field("", description="Webhook 3: address alerts are posted to (https).")
    alert_webhook_3_secret: str = Field("", description="Webhook 3: key of the X-Sudoo-Signature HMAC-SHA256.")
    alert_webhook_3_format: Literal["json", "slack", "discord", "teams"] = Field(
        "json", description='Webhook 3: "json", "slack", "discord" or "teams".'
    )

    # ------------------------------------------------------------------ notification centre (notifications/centre.py)
    notifications_keep_days: int = Field(
        0,
        ge=0,
        le=3650,
        description="Days the notification centre (the bell) lists a notification; older ones are no longer listed "
        "and the activity notifications are removed. 0: no age limit (only the counts below).",
    )
    notifications_keep_items: int = Field(
        500,
        ge=50,
        le=10000,
        description="Activity notifications (pushes and builds) kept for the notification centre; the oldest are "
        "removed first. Alerts keep their own 200.",
    )
    preferences_max_kb: int = Field(
        16,
        ge=4,
        le=256,
        description="Largest size of one person's saved preferences (views, filters, favourites, notification "
        "choices), in KB.",
    )
    search_history_enabled: bool = Field(
        True,
        description="Search keeps a history of the pages and projects each person opens from it, with suggestions. "
        "Off: the history and its switch are hidden for everyone and nothing is stored (saved entries are no longer "
        "shown and are cleared on the next change).",
    )
    search_history_default: bool = Field(
        True,
        description="Whether the search history is on for people who have not chosen in My account; a person's own "
        "choice still wins.",
    )

    # ------------------------------------------------------------------ project status (status/, docs/ADMIN_GUIDE.md "Project status")
    status_checks: bool = Field(
        True,
        description="Check each project's production instance (through its gateway), the server and the backups "
        "every status_check_interval_seconds, for the projects' Status tab; off: nothing is checked or recorded.",
    )
    status_check_interval_seconds: float = Field(60, ge=15, le=3600, description="Seconds between two status checks.")
    status_check_timeout_seconds: float = Field(
        10,
        ge=1,
        le=60,
        description="Seconds a production instance may take to answer a check before it counts as down.",
    )
    status_slow_ms: float = Field(
        3000,
        ge=100,
        le=60000,
        description="An answer slower than this, in milliseconds, shows the instance as degraded.",
    )
    status_backup_grace_hours: float = Field(
        2, ge=0, le=48, description="Hours a daily backup may be late before the backups count as failing."
    )
    status_minute_hours: int = Field(
        48, ge=1, le=168, description="Hours the results of every check are kept; older ones are kept per hour only."
    )
    status_min_coverage_percent: float = Field(
        0,
        ge=0,
        le=100,
        description="An uptime figure is shown only when the recorded checks cover at least this share of its window "
        "(day, week, month); less: the Status tab says it is collecting history and shows the coverage. 0: always "
        "show it, as before.",
    )
    status_keep_days: int = Field(90, ge=7, le=400, description="Days hourly results and incidents are kept.")
    status_public_pages: bool = Field(
        True,
        description="Projects may turn on a public status page (a read-only link with a secret token, off for each "
        "project until someone turns it on); off: every public status page answers 404.",
    )

    # ------------------------------------------------------------------ notifications (notifications/, docs/ADMIN_GUIDE.md "Notifications")
    notifications: bool = Field(
        True,
        description="Projects may send notifications to Slack, Discord, Telegram, Microsoft Teams, webhooks and "
        "e-mail; off: nothing is sent.",
    )
    notification_timeout_seconds: float = Field(
        10, ge=1, le=60, description="Seconds a chat service or webhook may take to answer one delivery."
    )
    notification_retries: int = Field(
        5,
        ge=0,
        le=10,
        description="Times a failed delivery is tried again, waiting longer each time (30 seconds, then 1, 2, 4 "
        "minutes and so on).",
    )
    notification_channels_per_project: int = Field(10, ge=1, le=50, description="Channels one project may have.")
    notification_allowed_hosts: str = Field(
        "",
        description="Host names or networks (comma-separated, such as hooks.internal or 10.0.0.0/8) webhooks may reach "
        "although they resolve to a private, local or link-local address.",
    )

    explain_allowed_destinations: str = Field(
        "",
        description="'Explain with AI' (explain/): the exact host:port pairs a failed build's excerpt may be sent to, "
        "comma-separated (api.example.com:443). Only public addresses are reachable; no wildcards, no networks. "
        "Empty: the feature cannot send anything.",
    )

    explain_user_limit_per_hour: int = Field(
        10, ge=1, le=1000, description="'Explain with AI': explanations one person may confirm per hour."
    )
    explain_project_limit_per_hour: int = Field(
        30, ge=1, le=10000, description="'Explain with AI': explanations one project may have confirmed per hour."
    )

    # ------------------------------------------------------------------ plugins that act for a person (plugin_services.py)
    plugin_log_lines: int = Field(
        500, ge=1, le=5000, description="The most log lines a plugin gets with one call, secrets hidden."
    )
    plugin_wait_seconds: int = Field(
        25, ge=1, le=120, description="The longest a plugin's call may wait for a job to finish, in seconds."
    )
    mcp_enabled: bool = Field(
        False,
        description="Answer assistant programs at /mcp, through an installed MCP plugin, with an API token that was "
        "allowed for MCP. Off: /mcp does not exist.",
    )
    mcp_plugin: str = Field(
        "",
        description="The MCP plugin that answers at /mcp when several are installed, by its id such as com.sudoo.mcp. "
        "Empty: the first by name. While the chosen one does not run, /mcp does not exist.",
    )

    @field_validator("mcp_plugin")
    @classmethod
    def _mcp_plugin(cls, value: str) -> str:
        import re

        value = value.strip()
        if value and (len(value) > 128 or not re.fullmatch(r"[a-z][a-z0-9-]*(\.[a-z][a-z0-9-]*){2,6}", value)):
            raise ValueError("must be a plugin's id such as com.sudoo.mcp, or empty")
        return value

    mcp_requests_per_minute: int = Field(
        60, ge=1, le=10_000, description="MCP requests one API token may send per minute."
    )
    mcp_stream_seconds: int = Field(
        60, ge=1, le=600, description="How long one streamed MCP answer may stay open, in seconds."
    )
    mcp_max_streams: int = Field(
        4, ge=1, le=64, description="Streamed MCP answers open at once, in each of the panel's processes."
    )

    # ------------------------------------------------------------------ Ask AI (ask_ai/) and plugins' outbound requests
    ask_ai_enabled: bool = Field(
        False,
        description="Offer 'Ask AI' where a build, check or instance failed, through an installed plugin that is set "
        "up and on for the project. Turning it on sends the failure's text, log excerpts and code "
        "excerpts to the plugin's provider.",
    )
    ask_ai_who: Literal["developers", "maintainers", "admins"] = Field(
        "developers",
        description='Who may ask, by their level in the project: "developers" (who may update an instance), '
        '"maintainers" or "admins", and those above. They must also be allowed to read the branch\'s logs.',
    )
    ask_ai_questions_per_month: int = Field(
        200,
        ge=0,
        le=1_000_000,
        description="Questions one plugin may answer in a calendar month (UTC). 0: none.",
    )
    ask_ai_tokens_per_month: int = Field(
        1_000_000,
        ge=0,
        le=10**12,
        description="The monthly budget: tokens (input and output) one plugin may use in a calendar month (UTC). 0: "
        "none.",
    )
    ask_ai_tokens_per_question: int = Field(
        60_000,
        ge=1000,
        le=10_000_000,
        description="Tokens (input and output) one question may use.",
    )
    ask_ai_seconds: int = Field(
        180,
        ge=10,
        le=1800,
        description="How long one question may take, in seconds.",
    )
    ask_ai_requests: int = Field(
        15,
        ge=1,
        le=200,
        description="Requests to the provider one question may make.",
    )
    ask_ai_file_calls: int = Field(
        60,
        ge=0,
        le=1000,
        description="Times one question may list, read or search the branch's files.",
    )
    ask_ai_per_person_hour: int = Field(
        10,
        ge=1,
        le=1000,
        description="Questions one person may ask per hour.",
    )
    ask_ai_running: int = Field(
        2,
        ge=1,
        le=20,
        description="Questions answered at once on the whole panel.",
    )
    ask_ai_log_lines: int = Field(
        150,
        ge=1,
        le=2000,
        description="The most log lines the plugin is told about a failure, secrets hidden.",
    )
    ask_ai_keep_days: int = Field(
        30,
        ge=1,
        le=3650,
        description="Days a question and its answer are kept.",
    )
    plugin_http_timeout_seconds: int = Field(
        90,
        ge=1,
        le=600,
        description="How long one outbound request of a plugin may take, in seconds.",
    )
    plugin_http_request_kb: int = Field(
        512,
        ge=1,
        le=16_384,
        description="The largest outbound request of a plugin, in KB.",
    )
    plugin_http_answer_kb: int = Field(
        256,
        ge=1,
        le=16_384,
        description="The largest answer to a plugin's outbound request, in KB.",
    )

    # ------------------------------------------------------------------ support access (support/, docs/ADMIN_GUIDE.md)
    support_access: bool = Field(
        True,
        description="Super admins and administrators may grant Sudoo.sh support temporary access to the panel "
        "(Support access); off: no access can be granted and every grant ends.",
    )
    support_access_max_hours: int = Field(
        72,
        ge=1,
        le=72,
        description="The longest support access can be granted for, in hours (the choices are 1 hour, 1 day and 3 "
        "days, up to this).",
    )

    # ------------------------------------------------------------------ client portal (projects/clients.py, docs/ADMIN_GUIDE.md "Client portal")
    portal_domain: str = Field(
        "",
        description="direct and proxy: a second name of the panel for clients (portal.example.com), pointed at this "
        "server (or your proxy). There, the web app shows the client portal and only clients sign in; direct serves "
        "it on port 443 with a certificate from the ACME authority. Empty: clients use the panel's own address.",
    )
    portal_name: str = Field(
        "",
        max_length=60,
        description="Your company's name, shown to clients at the top of the client portal and on its sign-in page; "
        "empty: the portal shows no company name.",
    )
    client_emergency_access: bool = Field(
        True,
        description="New clients' projects start with emergency access allowed: a super admin may open a project "
        "the client closed, for a short time, by typing a reason (the client is told at once). Each client can turn "
        "it off for its projects in the portal.",
    )
    closed_projects_shut: bool = Field(
        True,
        description="A project a client has closed (or locked) is shut: people who are not let through do not see "
        "its instances or open any of its pages, whatever their role; the project stays in the list as a card with "
        'a "Closed by client" ribbon and the Ask for access button. Off: a closure only takes away what changes '
        "the project (it stays view-only for staff).",
    )
    closed_shut_super_admin: bool = Field(
        True,
        description="Needs closed_projects_shut. Shut a closed project to super admins too (they then need the "
        "client's emergency access, or a pass, to open it). Off: super admins keep their view-only access. Turn it "
        "on only on purpose: it takes access away from the people who can fix a panel.",
    )
    client_closing: bool = Field(
        True,
        description="Clients may close a project or a branch from the portal (the switch). Off: the switch is hidden "
        "and the API refuses to close; a closure that already exists stays until the client opens it, and opening "
        "always works.",
    )
    project_locks: bool = Field(
        True,
        description="Clients may lock a whole project from the portal. Off: the button is hidden and the API refuses "
        "a new lock; a lock that already exists stays until the client unlocks it, and unlocking always works.",
    )
    branch_locks: bool = Field(
        True,
        description="Clients may lock a single branch from the portal. Off: the buttons are hidden and the API "
        "refuses a new lock; a lock that already exists stays until the client unlocks it, and unlocking always works.",
    )
    lock_reason_min: int = Field(
        5,
        ge=0,
        le=100,
        description="Needs closed_projects_shut. The fewest characters a reason for a lock must have (project and "
        "branch locks, by clients and by staff); the reason is stored with who and when, and shown on the "
        "project's card and branch.",
    )
    client_emergency_minutes: int = Field(
        60, ge=5, le=1440, description="How long emergency access to a closed project lasts, in minutes."
    )
    client_open_hours: str = Field(
        "1,4,24",
        description='The durations offered to clients for "Open for a time", in hours (comma-separated); they may '
        "also type their own, up to client_open_max_hours.",
    )
    client_open_max_hours: int = Field(
        720, ge=1, le=8760, description="The longest a client can open a project or branch for at once, in hours."
    )
    client_request_hours: int = Field(
        4, ge=1, le=8760, description="The duration an access request asks for unless the person changes it, in hours."
    )
    client_request_max_hours: int = Field(
        168, ge=1, le=8760, description="The longest duration an access request may ask for, in hours."
    )
    client_confirmations: bool = Field(
        True,
        description="Clients confirm every major action in the portal (opening or closing, locks, emergency access, "
        "approvals, the people they let in) with a one-time link or a 6-digit code sent to their e-mail address; "
        "the action waits until then. Needs e-mail to be set up.",
    )
    client_confirm_minutes: int = Field(
        15, ge=5, le=60, description="Minutes a client's confirmation link or code works."
    )
    client_request_expire_hours: int = Field(
        72,
        ge=1,
        le=720,
        description="Hours after which an access request the client did not answer lapses (the person asks again).",
    )

    # ------------------------------------------------------------------ maintenance windows (maintenance.py)
    maintenance_default_window: str = Field(
        "01:00-05:00",
        pattern=r"^([01]\d|2[0-3]):[0-5]\d-([01]\d|2[0-3]):[0-5]\d$",
        description="The default maintenance window (HH:MM-HH:MM in TIMEZONE; it may cross midnight): planned "
        "maintenance nobody chose a time for runs at the start of the first one that fits.",
    )
    maintenance_default_days: str = Field(
        "mon,tue,wed,thu,fri,sat,sun",
        description="The days the default maintenance window opens (comma-separated: mon,tue,wed,thu,fri,sat,sun).",
    )
    maintenance_tonight_time: str = Field(
        "02:00",
        pattern=r"^([01]\d|2[0-3]):[0-5]\d$",
        description='When the "Tonight" and "This weekend" choices start (HH:MM in TIMEZONE).',
    )
    maintenance_weekend_day: Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"] = Field(
        "sat", description='The day the "This weekend" choice falls on.'
    )
    maintenance_choose_hours: int = Field(
        48,
        ge=1,
        le=720,
        description="Hours after planned maintenance arrives during which someone may choose its time before the "
        "default window applies.",
    )
    maintenance_cutoff_hours: int = Field(
        12,
        ge=0,
        le=720,
        description="The default window also applies this many hours before the deadline, if nobody chose earlier.",
    )
    maintenance_lead_minutes: int = Field(
        30, ge=0, le=1440, description="The soonest a chosen maintenance window may start, in minutes from now."
    )
    maintenance_reminder_hours: str = Field(
        "24,1",
        description="Reminders before maintenance starts, in hours (comma-separated); empty: no reminders.",
    )
    maintenance_remind_clients: bool = Field(
        True,
        description="Clients of the projects a maintenance works on get its e-mails too (planned, reminders, result).",
    )
    maintenance_client_choice: bool = Field(
        False,
        description="Clients may choose the time of maintenance that works on their projects, in the client portal "
        "(confirmed by e-mail when CLIENT_CONFIRMATIONS is on).",
    )
    maintenance_backup_first: bool = Field(
        True,
        description="Back up production and staging instances before maintenance updates their Odoo and PostgreSQL.",
    )
    update_release_source: Literal["off", "github"] = Field(
        "off",
        description="Where the Updates page looks for the latest panel release: off (nowhere; no outside request is "
        "made), or github (the public release list of the panel's repository, read-only, over HTTPS).",
    )
    update_release_repo: str = Field(
        "Sudoo-sh/sudoo-panel",
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,38}/[A-Za-z0-9._-]{1,100}$",
        description="The repository (owner/name) whose releases the Updates page reads when UPDATE_RELEASE_SOURCE is github.",
    )
    update_auto_rule: Literal["off", "window"] = Field(
        "off",
        description="Standing rule for minor and patch panel updates: off (a super admin starts each one), or window "
        "(plan each one for the next default maintenance window, MAINTENANCE_DEFAULT_WINDOW on MAINTENANCE_DEFAULT_DAYS).",
    )
    update_auto_major: bool = Field(
        False,
        description="Let a major panel update run in the default window without a super admin's confirmation. Off: a "
        "major update always waits until a super admin confirms it, whatever UPDATE_AUTO_RULE says.",
    )
    maintenance_update_wait_hours: float = Field(
        6,
        gt=0,
        le=168,
        description="How long a planned panel update waits for the new version to be installed (sudoo-install "
        "update) before it counts as failed, in hours.",
    )

    @field_validator("maintenance_default_days")
    @classmethod
    def _maintenance_days(cls, value: str) -> str:
        days = [part.strip().lower() for part in value.split(",") if part.strip()]
        known = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
        if not days or any(day not in known for day in days):
            raise ValueError("must be days such as mon,tue,wed,thu,fri,sat,sun")
        return ",".join(day for day in known if day in days)

    @field_validator("maintenance_reminder_hours")
    @classmethod
    def _maintenance_reminders(cls, value: str) -> str:
        parts = [part.strip() for part in value.split(",") if part.strip()]
        try:
            hours = [float(part) for part in parts]
        except ValueError:
            raise ValueError("must be hours separated by commas, such as 24,1") from None
        if len(hours) > 6 or any(not 0 < h <= 720 for h in hours):
            raise ValueError("must be up to 6 durations between 0 and 720 hours, such as 24,1")
        return ",".join(f"{h:g}" for h in sorted(set(hours), reverse=True))

    # ------------------------------------------------------------------ selling (sales/, docs/ADMIN_GUIDE.md "Selling")
    sales_enabled: bool = Field(
        True, description="Show the Selling group when the plan and the account allow it. Does not change API access."
    )
    sales_lease_grace_hours: int = Field(
        72,
        ge=0,
        le=720,
        description="Hours the selling features (orders, demo bookings, subscriptions) keep working after the hub "
        "lease expired; then they are read-only until the panel hears from the hub again. Running instances keep "
        "running in every case.",
    )
    sales_company_heads_max: int = Field(
        2,
        ge=1,
        le=10,
        description="At most this many client accounts of a project are its company heads (they get the "
        'subscription e-mails and the "subscription ended" page).',
    )
    subscription_retention_days: int = Field(
        30,
        ge=0,
        le=3650,
        description="An ended subscription can be reactivated this many days after its end (its backup and "
        "data are kept as the deletion rules say); later, reactivation is refused.",
    )
    mail_arabic_digits: bool = Field(
        False,
        description="Arabic e-mails write numbers in dates with Arabic-Indic digits (٠١٢...); off: Western digits.",
    )
    orders_separate_approvers: bool = Field(
        True,
        description="One person approves at most one layer of an order: someone in both the finance and the "
        "technical layer approves only one of them.",
    )
    orders_create_instance: bool = Field(
        True,
        description="After an order's last approval layer, the panel makes the Workspace's production instance itself "
        "(the Product's Odoo version and edition, the usual server rules), then installs the sold modules and reports "
        "ready. Capacity full or an instance limit reached: the order waits (waiting for capacity), with the reason "
        "and a Retry. Off: staff make the instance and the order stays approved until they do.",
    )
    orders_capacity_retry_minutes: int = Field(
        10, ge=1, le=1440, description="A waiting order is tried again by itself this often, in minutes."
    )
    orders_create_failures_max: int = Field(
        3,
        ge=1,
        le=20,
        description="An order's instance whose creation failed this many times is marked as needing attention, with "
        "the reason, and is not tried again by itself.",
    )
    orders_step_stuck_minutes: int = Field(
        30,
        ge=1,
        le=1440,
        description="A step of an order's timeline that has run longer than this many minutes is flagged as stuck.",
    )
    orders_poll_seconds: int = Field(
        10,
        ge=2,
        le=300,
        description="How often the order page asks again while the order is not finished, in seconds.",
    )
    orders_queue_refresh_seconds: int = Field(
        15,
        ge=5,
        le=3600,
        description="How often the staff order queue asks the panel for the list again while the page is open, "
        "in seconds.",
    )
    orders_report_attempts_max: int = Field(
        10,
        ge=1,
        le=100,
        description="How many times the panel tries to tell the store about an order's progress before it stops trying "
        "for that report (a newer report starts again).",
    )
    orders_step_detail_max_chars: int = Field(
        500,
        ge=50,
        le=500,
        description="How many characters of a step's detail text the panel keeps in what it tells the store (staff "
        "only). 500 is the most the store accepts today.",
    )
    orders_placement_mode: Literal["approver_chooses", "automatic", "suggest_only"] = Field(
        "approver_chooses",
        description="Where a store order's instance goes. approver_chooses: whoever may choose (ORDERS_PLACEMENT_WHO) "
        "picks the server in the approval step, with the usual choice marked suggested. automatic: no choice is "
        "shown and the usual rules pick the server. suggest_only: the servers and their figures are shown for "
        "information and the suggested one is used.",
    )
    orders_placement_who: Literal["final_layer", "any_technical"] = Field(
        "final_layer",
        description="Who may choose the server: the final approval layer (the default), or any technical layer.",
    )
    orders_placement_warn_percent: int = Field(
        80,
        ge=1,
        le=100,
        description="A server is shown with a warning when, after this instance, one of its resources would be above "
        "this percent.",
    )
    orders_placement_warn_memory_percent: int = Field(
        0, ge=0, le=100, description="The warning percent for memory. 0: use ORDERS_PLACEMENT_WARN_PERCENT."
    )
    orders_placement_warn_cpu_percent: int = Field(
        0, ge=0, le=100, description="The warning percent for processor. 0: use ORDERS_PLACEMENT_WARN_PERCENT."
    )
    orders_placement_warn_disk_percent: int = Field(
        0, ge=0, le=100, description="The warning percent for disk. 0: use ORDERS_PLACEMENT_WARN_PERCENT."
    )
    orders_placement_warn_instances_percent: int = Field(
        0,
        ge=0,
        le=100,
        description="The warning percent for the instance count against its limit. 0: use "
        "ORDERS_PLACEMENT_WARN_PERCENT.",
    )
    orders_placement_hard_percent: int = Field(
        100,
        ge=50,
        le=200,
        description="With ORDERS_PLACEMENT_FULL_ACTION=block, a server whose resource would be above this percent "
        "after the instance cannot be chosen.",
    )
    orders_placement_full_action: Literal["warn", "block"] = Field(
        "warn",
        description='A server above the warning percent. warn: it can be chosen after an explicit "place it anyway" '
        "tick, recorded in the audit log with the figures at that moment. block: a server above the hard percent "
        "cannot be chosen.",
    )
    orders_install_on_approval: bool = Field(
        True,
        description="Install the sold modules on the order's branch as soon as its last layer approves (with a "
        "backup first). Off: an administrator starts the installation.",
    )
    demo_minutes: int = Field(60, ge=15, le=480, description="Default length of a booked demo, in minutes.")
    demo_slot_minutes: int = Field(
        30, ge=5, le=240, description="Demo times are offered on this grid, in minutes (30: 09:00, 09:30, ...)."
    )
    demo_days_ahead: int = Field(30, ge=1, le=365, description="How many days ahead a demo can be booked.")
    demo_reminder_hours: str = Field(
        "24,1",
        description="Reminders before a booked demo, to the customer and the assigned person, in hours, "
        "comma-separated (at most 6). Empty: no reminders.",
    )
    demo_working_hours: str = Field(
        "mon-fri 09:00-17:00",
        description="Working hours of a specialist who has none of their own, in the panel's time zone "
        "(TIMEZONE), such as mon-fri 09:00-17:00 or sun-thu 08:00-16:00.",
    )
    orders_email_ready: bool = Field(
        True,
        description="E-mail the customer when the Workspace they ordered is ready: the address to open and a note that "
        "no password is sent by e-mail. Sent once per order, to the client account of the order. Off: no such e-mail.",
    )
    orders_email_returned: bool = Field(
        True,
        description="E-mail the customer when an order the store sent is returned by an approval layer. The reason is "
        "left out unless ORDERS_EMAIL_SHARE_REASON is on. Off: no such e-mail.",
    )
    orders_email_declined: bool = Field(
        True,
        description="E-mail the customer when an order the store sent is cancelled by the seller. The reason is left "
        "out unless ORDERS_EMAIL_SHARE_REASON is on. Off: no such e-mail.",
    )
    orders_email_share_reason: bool = Field(
        False,
        description="Put the seller's reason for returning or declining an order into the customer's e-mail. Off (the "
        "default): the e-mail says the seller will be in touch, and the reason stays inside the panel.",
    )
    orders_first_signin: Literal["none", "seller_sends", "odoo_invite"] = Field(
        "odoo_invite",
        description="How a store customer first signs in to the Workspace they ordered. none: nothing is done and the "
        "ready e-mail says nothing about an invitation. seller_sends: the seller invites them by hand and the e-mail "
        "says an invitation will follow. odoo_invite: when the instance is ready, the customer's user is made inside "
        "the new Odoo and that Odoo sends its own invitation e-mail to set the password (it never passes through the "
        "panel); the ready e-mail says so only when the invitation really went out. odoo_invite needs the Odoo's own "
        "outgoing mail to work. This is the default.",
    )
    orders_first_signin_access: Literal["user", "admin"] = Field(
        "admin",
        description="What the customer's user made by odoo_invite may do in their Odoo: user (an internal user) or "
        "admin (an administrator of that Odoo: the customer owns their Odoo, the default).",
    )
    enterprise_git_branch_cache_seconds: int = Field(
        600,
        ge=0,
        le=3600,
        description="How long the list of branches of the Enterprise add-ons repository is kept before the panel asks "
        "the repository again, in seconds (ENTERPRISE_SOURCE=git). 0: ask every time.",
    )
    demo_ready_email: bool = Field(
        True,
        description="E-mail the person a demo instance was made for (the customer who asked, else the person who "
        "booked it) once it is ready: its address, when it ends and a link to the Demos page. Sent once per demo. "
        "Off: no such e-mail.",
    )
    demo_instance_days: int = Field(
        7,
        ge=0,
        le=365,
        description="A demo instance made from a Product for a booked demo is deleted this many days after it is "
        "created (0: kept until someone deletes it).",
    )
    demo_sources: str = Field(
        "product,branch,plain",
        description="Where the Odoo of a booked demo can come from, comma-separated: product (a Product's own code), "
        "branch (a branch of a project's repository) and plain (plain Odoo in a new plain project). Empty: no demo "
        "instances. A demo without an instance is always possible.",
    )
    sales_trial_days: int = Field(
        14,
        ge=1,
        le=365,
        description="Length of a free trial order in days, when the order does not say (the store sends its own).",
    )
    subscription_reminder_days: str = Field(
        "7,3.5",
        description="E-mails to the customer before a subscription ends, in days, comma-separated (at most 6; "
        "3.5 is half a week). Empty: none.",
    )
    subscription_daily_reminders: bool = Field(
        True,
        description="After the last of SUBSCRIPTION_REMINDER_DAYS, one more e-mail every day until the end.",
    )
    subscription_end_action: Literal["uninstall", "pause", "both"] = Field(
        "uninstall",
        description='What happens when a subscription ends, always after a backup: "uninstall" the sold modules, '
        '"pause" the instance, or "both".',
    )
    subscription_end_attempts_max: int = Field(
        3,
        ge=1,
        le=20,
        description="How many times the panel tries to end a subscription (uninstall or pause) before it stops and "
        "leaves it for a person.",
    )
    subscription_check_minutes: int = Field(
        10, ge=1, le=1440, description="How often the panel looks for subscription reminders and ends, in minutes."
    )
    project_branding_by_clients: bool = Field(
        False,
        description="Off (the default): only super admins, administrators and the project's admins (permission "
        "projects.branding) change a project's icon and banner. On: the company heads of the project (client accounts) "
        "may too. Every change is audit-logged.",
    )
    suggestions_enabled: bool = Field(
        True,
        description="The Suggestions board: the panel's people submit ideas, vote and comment; leads answer.",
    )

    branch_create_from_panel: bool = Field(
        True,
        description="The Create branch button in a project's New branch dialog: the panel creates the branch on "
        "GitHub itself, only where its GitHub App has Contents: write on the repository (read again each time the "
        "dialog opens). Off: the dialog only shows the git commands.",
    )

    branch_create_start_instance: Literal["true", "development_only", "false"] = Field(
        "true",
        description="Branches created from the panel's New branch dialog start an instance by themselves: true: for "
        "development and staging branches (staging copies production's data, neutralised, when production has an "
        "instance, else starts empty like a development one), development_only, or false: none. Each project can "
        "change it.",
    )

    branch_create_access_cache_seconds: int = Field(
        180,
        ge=0,
        le=3600,
        description="How long what the panel read about its GitHub App's write access to a repository is kept before "
        "the next read, in seconds. The dialog that creates a branch always reads it again. 0: read every time.",
    )

    branches_cache_seconds: int = Field(
        30,
        ge=0,
        le=600,
        description="How long a project's branch list read from GitHub is kept before the panel reads it again, in "
        "seconds (a refresh button reads at once). 0: read every time.",
    )

    branch_merge_review: bool = Field(
        True,
        description="The merge review: dropping a branch onto another (or Merge into... in its menu) shows what "
        "merging it brings (commits, files, modules, whether it merges cleanly, the target's last build) with the git "
        "commands and a pre-filled pull request page on GitHub. It only reads. Off: the git commands only.",
    )

    branch_merge_pr_by_panel: bool = Field(
        False,
        description="The merge review's Open a pull request button: the panel opens the pull request on GitHub "
        "itself, only where its GitHub App has Pull requests: write on the repository (read again before each one). "
        "GitHub's own reviews, checks and branch protection then apply. Off: the pre-filled GitHub page only.",
    )

    branch_merge_by_panel: bool = Field(
        False,
        description="The merge review's Merge button: the panel merges the reviewed commit on GitHub itself, only "
        "where its GitHub App has Contents: write on the repository (read again before each merge). Branch "
        "protection and rulesets can still refuse it. Never into a production branch unless "
        "BRANCH_MERGE_PRODUCTION_ALLOWED. Off: a pull request or the git commands.",
    )

    branch_merge_production_allowed: bool = Field(
        False,
        description="Whether the panel's own Merge (BRANCH_MERGE_BY_PANEL) may merge into a production branch. Off "
        "(the default): production changes only through a pull request or the panel's production flow.",
    )

    branch_fork_suffix: str = Field(
        "-fork",
        max_length=40,
        pattern=r"^[A-Za-z0-9._-]{1,40}$",
        description="What the Fork dialog adds to a branch's name to suggest the new branch's name (then -2, -3 when "
        "that name is taken). The name can always be changed in the dialog.",
    )

    branch_production_switch: bool = Field(
        True,
        description='Offer "Use this branch for production" next to moving a branch into production: the '
        "production instance keeps its database, files and address and only takes the branch's code (backup first, "
        "checks, update, rollback on failure). Off: only the move of the branch's own instance.",
    )

    branch_production_switch_maintenance: bool = Field(
        True,
        description="During a production branch switch, production is stopped and its visitors see the maintenance "
        "page until the new code runs (nothing is written meanwhile). Off: it keeps serving the old code until Odoo "
        "restarts on the new one.",
    )

    project_address_rename: bool = Field(
        True,
        description="Renaming a project offers to change its production address too, where the exposure plugin lets "
        "the panel choose names (EXPOSURE=cloudflare-tunnel): DNS, routing and the certificate are checked before "
        "anything is saved.",
    )

    old_address_redirect_days: int = Field(
        30,
        ge=0,
        le=3650,
        description="After a production address changes, the old address keeps answering with a redirect to the new "
        "one for this many days. 0: it stops answering at once.",
    )

    address_check_timeout_seconds: int = Field(
        10,
        ge=1,
        le=60,
        description="How long each check of a new address (DNS, routing, certificate) may take, in seconds.",
    )

    ai_support_enabled: bool = Field(
        False,
        description="AI support: an investigator that reads a ticket and the project's code and reports what it "
        "found, never changing anything. Off by default; it also needs a provider, a model and a key (below).",
    )
    ai_support_provider: Literal["anthropic"] = Field(
        "anthropic", description="Which AI provider answers for AI support. Only Anthropic (Claude) so far."
    )
    ai_support_model: str = Field(
        "",
        max_length=120,
        description="The provider's model name for AI support. Empty: AI support cannot start. There is no default, "
        "so the panel never picks a model (and its cost) for you.",
    )
    ai_support_api_version: str = Field(
        "2026-10-21",
        pattern=r"^\d{4}-\d{2}-\d{2}$",
        description="The provider's API version for AI support (a date, e.g. 2026-10-21): the one place it is set. "
        "The panel's model proxy sends it as the anthropic-version header and the AI support adapter reads the "
        "same value. The sampling fields temperature, top_p and top_k are refused by this version, so none is sent.",
    )
    ai_support_api_key: str = Field(
        "", description="Your own key at the provider for AI support (a secret: stored encrypted, never shown)."
    )
    ai_support_full_report_to_asker: bool = Field(
        False,
        description="Off (the default): the full report goes to the project's leads and the person who asked sees "
        "the summary line and a link. On: the person or API token that asked gets the full report too.",
    )
    ai_support_token_per_hour: int = Field(
        10, ge=0, le=100000, description="Tickets one API token may start per hour (0: no limit)."
    )
    ai_support_token_per_day: int = Field(
        50, ge=0, le=100000, description="Tickets one API token may start per day (0: no limit)."
    )
    ai_support_token_running: int = Field(
        2, ge=0, le=1000, description="Tickets one API token may have running at once (0: no limit)."
    )
    ai_support_company_per_hour: int = Field(
        30, ge=0, le=100000, description="Tickets the whole panel may start per hour (0: no limit)."
    )
    ai_support_company_per_day: int = Field(
        150, ge=0, le=100000, description="Tickets the whole panel may start per day (0: no limit)."
    )
    ai_support_company_running: int = Field(
        3, ge=0, le=1000, description="Tickets the whole panel may have running at once (0: no limit)."
    )
    ai_support_group_per_hour: int = Field(
        5,
        ge=0,
        le=100000,
        description="Tickets one external group (an Odoo team or project) may start per hour (0: no limit).",
    )
    ai_support_group_per_day: int = Field(
        25, ge=0, le=100000, description="Tickets one external group may start per day (0: no limit)."
    )
    ai_support_group_running: int = Field(
        1, ge=0, le=1000, description="Tickets one external group may have running at once (0: no limit)."
    )
    ai_support_person_per_hour: int = Field(
        5, ge=0, le=100000, description="Tickets one person may start per hour in the web app (0: no limit)."
    )
    ai_support_person_per_day: int = Field(
        20, ge=0, le=100000, description="Tickets one person may start per day in the web app (0: no limit)."
    )
    ai_support_ticket_minutes: int = Field(15, ge=1, le=240, description="Minutes of work one ticket may take.")
    ai_support_ticket_input_tokens: int = Field(
        300000, ge=1000, le=100000000, description="Input tokens one ticket may use."
    )
    ai_support_ticket_output_tokens: int = Field(
        30000, ge=100, le=10000000, description="Output tokens one ticket may use."
    )
    ai_support_ticket_tool_calls: int = Field(60, ge=1, le=1000, description="Tool calls one ticket may make.")
    ai_support_monthly_tokens: int = Field(
        0,
        ge=0,
        le=10**12,
        description="Tokens (input and output) the panel may spend on AI support in a calendar month. 0 (the "
        "default): new tickets wait until an administrator sets a cap. No price or credit value is set anywhere: "
        "the price of AI support is not set.",
    )
    ai_support_allowed_destinations: str = Field(
        "api.anthropic.com:443",
        description="Where the AI proxy may send a request, as exact host:port entries separated by commas. Only "
        "public addresses are reached, over https, without redirects. Empty: nothing can be sent.",
    )
    ai_support_webhook_url: str = Field(
        "",
        description="Where AI support sends a signed ticket.finished message (a secret: https only, stored "
        "encrypted, never shown). Empty: no webhook.",
    )
    ai_support_webhook_secret: str = Field(
        "", description="The key that signs the AI support webhook (a secret: stored encrypted, never shown)."
    )
    ai_support_sandbox_image: str = Field(
        "",
        max_length=200,
        description="The container image of the AI support sandbox. Empty: no investigation can run. The panel "
        "never pulls or builds one by itself.",
    )
    ai_support_sandbox_memory_mb: int = Field(1024, ge=128, le=16384, description="Memory of one sandbox, in MB.")
    ai_support_sandbox_cpus: float = Field(1.0, ge=0.1, le=8.0, description="CPUs of one sandbox.")
    ai_support_sandbox_pids: int = Field(128, ge=16, le=4096, description="Processes one sandbox may have.")
    ai_support_sandbox_tmp_mb: int = Field(64, ge=8, le=1024, description="Scratch space of one sandbox, in MB.")
    ai_support_command_output_bytes: int = Field(
        32768, ge=1024, le=262144, description="Bytes of output kept from one sandbox command."
    )

    @field_validator("demo_reminder_hours")
    @classmethod
    def _demo_reminders(cls, value: str) -> str:
        parts = [part.strip() for part in value.split(",") if part.strip()]
        try:
            hours = [float(part) for part in parts]
        except ValueError:
            raise ValueError("must be hours separated by commas, such as 24,1") from None
        if len(hours) > 6 or any(not 0 < h <= 720 for h in hours):
            raise ValueError("must be up to 6 durations between 0 and 720 hours, such as 24,1")
        return ",".join(f"{h:g}" for h in sorted(set(hours), reverse=True))

    @field_validator("demo_sources")
    @classmethod
    def _demo_sources(cls, value: str) -> str:
        chosen = [part.strip().lower() for part in value.split(",") if part.strip()]
        unknown = [part for part in chosen if part not in DEMO_SOURCES]
        if unknown:
            raise ValueError('must list some of "product", "branch" and "plain", comma-separated (or be empty)')
        return ",".join(dict.fromkeys(chosen))

    @field_validator("subscription_reminder_days")
    @classmethod
    def _subscription_reminders(cls, value: str) -> str:
        parts = [part.strip() for part in value.split(",") if part.strip()]
        try:
            days = [float(part) for part in parts]
        except ValueError:
            raise ValueError("must be days separated by commas, such as 7,3.5") from None
        if len(days) > 6 or any(not 0 < d <= 365 for d in days):
            raise ValueError("must be up to 6 durations between 0 and 365 days, such as 7,3.5")
        return ",".join(f"{d:g}" for d in sorted(set(days), reverse=True))

    @field_validator("demo_working_hours")
    @classmethod
    def _demo_working_hours(cls, value: str) -> str:
        from sudoo.sales.hours import parse

        parse(value)  # raises ValueError with what is wrong
        return value.strip()

    # ------------------------------------------------------------------ web shell (webshell/, docs/ADMIN_GUIDE.md "Web shell")
    shell_enabled: bool = Field(
        True,
        description="People whose role allows it can open a terminal in an instance's Odoo or database from the panel "
        "(the Shell tab); off: nobody can, and open shells close.",
    )
    shell_roles: Literal["admins", "maintainers", "developers"] = Field(
        "admins",
        description='Who may open a shell in an instance\'s Odoo: "admins" (super admins and '
        'administrators), "maintainers" (and maintainers) or "developers" (and developers). Viewers never can; psql '
        "in the database has its own setting (SHELL_PSQL_ROLES).",
    )
    shell_psql_roles: Literal["admins", "maintainers", "developers"] = Field(
        "admins",
        description="Who may open psql (SQL on the whole database) in staging and development instances: "
        '"admins" (super admins and administrators), "maintainers" (and maintainers) or "developers" (and developers). '
        "Never more people than SHELL_ROLES lets in, and never viewers.",
    )
    shell_psql_production_roles: Literal["admins", "maintainers", "developers"] = Field(
        "admins",
        description='Who may open psql in production instances: "admins", "maintainers" or "developers", as in '
        "SHELL_PSQL_ROLES. Never more people than SHELL_PRODUCTION, SHELL_ROLES and SHELL_PSQL_ROLES let in: while "
        "SHELL_PRODUCTION is super_admins, only super admins.",
    )
    shell_production: Literal["off", "super_admins", "allowed"] = Field(
        "super_admins",
        description='Shells in production instances: "off" (nobody), "super_admins" (super admins only) or "allowed" '
        "(whoever may open shells in other instances). Each one is confirmed when it is opened.",
    )
    shell_requires_2fa: bool = Field(
        True,
        description="Opening the Odoo terminal, odoo shell or psql needs an account with a second factor and a fresh "
        '"Confirm it\'s you" check in this session, as Connect as does; off: the role and the project decide alone.',
    )
    shell_root: bool = Field(
        False,
        description="Super admins may open Odoo's shell as root (its extra system rights stay removed); off: every "
        "shell runs as Odoo's own user.",
    )
    shell_pip_protect_system: bool = Field(
        True,
        description="In the Odoo terminal, pip may not replace a library that the Odoo image already has: the "
        "versions in the image are given to pip as constraints (pip install still adds new libraries).",
    )
    shell_idle_minutes: float = Field(15, ge=1, le=1440, description="A shell nobody types in for this long closes.")
    shell_max_minutes: float = Field(
        60, ge=1, le=1440, description="Longest a shell stays open; it then closes (a new one can be opened)."
    )
    shell_max_per_user: int = Field(2, ge=1, le=20, description="Shells one person may have open at the same time.")
    shell_max_per_instance: int = Field(3, ge=1, le=50, description="Shells open in one instance at the same time.")
    shell_ticket_seconds: int = Field(
        15, ge=5, le=60, description="Seconds the one-time ticket that connects a new shell stays valid."
    )
    shell_recording: Literal["off", "production", "all"] = Field(
        "production",
        description='Record what shells show (their output; what is typed is never recorded): "off", "production" '
        '(shells in production instances and root shells) or "all". Recordings are encrypted; only super admins can '
        "play them.",
    )
    shell_recording_days: int = Field(
        30, ge=1, le=3650, description="Days recordings, and the list of past shells, are kept."
    )
    shell_recording_max_mb: float = Field(
        5,
        ge=0.1,
        le=50,
        description="Largest recording of one shell, in MB; the shell closes when its recording reaches this size.",
    )
    shell_recordings_total_mb: int = Field(
        500, ge=10, le=100000, description="Space all shell recordings may take together, in MB; the oldest go first."
    )

    # ------------------------------------------------------------------ code profiler (instances/profiler.py, docs/ADMIN_GUIDE.md "Code profiler")
    profiler_enabled: bool = Field(
        True,
        description="People whose role allows it can record what an instance's Odoo workers spend their time on "
        "(the Tools tab); off: nobody can.",
    )
    profiler_roles: Literal["admins", "maintainers", "developers"] = Field(
        "maintainers",
        description='Who may record a profile: "admins" (super admins and administrators), "maintainers" (and '
        'maintainers) or "developers" (and developers). Viewers never can.',
    )
    profiler_production: bool = Field(
        True,
        description="Profiles of production instances may be recorded (each one is confirmed when it starts); "
        "off: only staging and development instances.",
    )
    profiler_max_minutes: int = Field(
        5, ge=1, le=30, description="Longest recording, in minutes; people choose from 1 minute up to this."
    )
    profiler_keep: int = Field(
        5, ge=1, le=50, description="Recordings kept per instance; the oldest is deleted when a new one is made."
    )
    profiler_rate: int = Field(
        100, ge=10, le=500, description="Samples per second taken of each Odoo process while recording."
    )
    profiler_image: str = Field(
        "",
        max_length=200,
        pattern=r"^$|^[a-z0-9][a-z0-9._/:@-]*$",
        description="Package with py-spy that records profiles, as the public registry names it (its entry point is "
        "not used: the panel runs `sh` and `py-spy` in it). Empty: the panel builds sudoo-profiler from "
        "python:3.12-slim and a pinned, hash-checked py-spy release the first time it is needed.",
    )

    # ------------------------------------------------------------------ code checks (checks/)
    checks_enabled: bool = Field(
        True,
        description="Code checks run after every build of a project's branch (formatting, lint, Odoo module checks, "
        "front-end, Odoo tests, security basics) and report their results with the build. They never stop a build, "
        "a promotion or a deployment.",
    )
    checks_default: str = Field(
        "formatting,lint,module,frontend,tests,security",
        description="The checks on by default (formatting, lint, module, frontend, tests, security, repository); "
        "projects and their stages can switch each one.",
    )
    checks_locked: str = Field(
        "",
        description="Checks projects cannot switch off (built-in names, or custom:<name> for the server's custom "
        "checks). Empty: projects decide.",
    )
    checks_stages: str = Field(
        "development,staging,production",
        description="The stages whose builds run the default checks; a project can change it per stage.",
    )
    checks_for_maintainers: bool = Field(
        False,
        description="Project maintainers may change a project's checks too; off: only the project's admins.",
    )
    checks_image: str = Field(
        "",
        max_length=200,
        pattern=r"^$|^[a-z0-9][a-z0-9._/:@-]*$",
        description="The image the checks run in, as its registry names it. Empty: the panel builds sudoo-checks "
        "from python:3.12-slim with the tool versions of CHECKS_TOOL_VERSIONS the first time it is needed.",
    )
    checks_tool_versions: str = Field(
        "",
        max_length=1000,
        description="Exact versions of the check tools, such as black=24.10.0,ruff=0.8.4 (black, isort, ruff, "
        "pylint-odoo, detect-secrets, pre-commit, prettier, @prettier/plugin-xml, eslint, @eslint/js, globals). "
        "Empty or a tool left out: the panel's tested versions. A new set builds a new image.",
    )
    checks_black_targets: str = Field(
        "14.0=py36,15.0=py37,16.0=py37,17.0=py310,18.0=py310,19.0=py310",
        max_length=500,
        description="Black's --target-version per Odoo series; a series not listed lets black decide.",
    )
    checks_pylint_enable: str = Field(
        "odoolint",
        max_length=1000,
        pattern=r"^[a-z0-9][a-z0-9,_-]*$",
        description="The pylint messages or groups the lint check enables (pylint-odoo's odoolint: all of them).",
    )
    checks_custom: str = Field(
        "",
        max_length=20000,
        description='The server\'s own checks, as a JSON list: [{"name": "Upgrade notes", "command": "python3 -m '
        'tool", "minutes": 5}]. Each command runs in the checks image on the branch\'s code, with the same limits.',
    )
    checks_cpus: float = Field(1.0, ge=0.1, le=16.0, description="CPUs of one check's container.")
    checks_memory_mb: int = Field(1024, ge=128, le=32768, description="Memory of one check's container, in MB.")
    checks_pids: int = Field(256, ge=16, le=8192, description="Processes one check's container may have.")
    checks_tmp_mb: int = Field(512, ge=16, le=8192, description="Scratch space of one check's container, in MB.")
    check_timeout_minutes: int = Field(
        10, ge=1, le=240, description="Minutes one check may take before it is stopped (custom checks never longer)."
    )
    checks_tests_timeout_minutes: int = Field(
        60, ge=1, le=1440, description="Minutes the Odoo tests check may take before it is stopped."
    )
    checks_output_kb: int = Field(64, ge=4, le=1024, description="Output kept from one check, in KB; the rest is cut.")
    checks_parallel: int = Field(1, ge=1, le=16, description="Builds whose checks run at the same time on this server.")
    checks_replace_older: bool = Field(
        True,
        description="A newer build of an instance replaces the checks of its older builds: those that wait are dropped "
        "and one that runs is stopped. Off: every build is checked, one after another.",
    )
    checks_fetch_network: bool = Field(
        False,
        description="The repository's own checks may download their hooks in a separate step with network access "
        "(no code of the branch in it); off: no check ever has a network.",
    )

    @field_validator("checks_default")
    @classmethod
    def _checks_default(cls, value: str) -> str:
        from sudoo.checks import catalogue

        return ",".join(catalogue.parse_ids(value, catalogue.BUILTIN))

    @field_validator("checks_locked")
    @classmethod
    def _checks_locked(cls, value: str) -> str:
        from sudoo.checks import catalogue

        chosen = [part.strip() for part in value.split(",") if part.strip()]
        bad = [
            c for c in chosen if c not in catalogue.BUILTIN and not (c.startswith("custom:") and catalogue.valid_id(c))
        ]
        if bad:
            raise ValueError(f"unknown check: {bad[0][:40]}")
        return ",".join(dict.fromkeys(chosen))

    @field_validator("checks_stages", "push_settle_stages", "push_supersede_running")
    @classmethod
    def _checks_stages(cls, value: str) -> str:
        chosen = [part.strip() for part in value.split(",") if part.strip()]
        if any(c not in STAGES for c in chosen):
            raise ValueError("stages are development, staging and production")
        return ",".join(s for s in reversed(STAGES) if s in chosen)

    @field_validator("checks_tool_versions")
    @classmethod
    def _checks_tool_versions(cls, value: str) -> str:
        from sudoo.checks import catalogue

        return ",".join(f"{k}={v}" for k, v in catalogue.parse_versions(value).items())

    @field_validator("checks_black_targets")
    @classmethod
    def _checks_black_targets(cls, value: str) -> str:
        from sudoo.checks import catalogue

        return ",".join(f"{k}={v}" for k, v in catalogue.parse_targets(value).items())

    @field_validator("checks_custom")
    @classmethod
    def _checks_custom(cls, value: str) -> str:
        from sudoo.checks import catalogue

        catalogue.parse_custom(value, limit_minutes=240)
        return value.strip()

    # ------------------------------------------------------------------ audit log export (core/audit.py)
    audit_export_max_rows: int = Field(
        100_000,
        ge=100,
        le=1_000_000,
        description="Most entries one export of the audit log (CSV or XLSX) contains; an export covers a year at most.",
    )

    # ------------------------------------------------------------------ staying up (core/resilience.py, plugins.py)
    plugin_failure_limit: int = Field(
        5,
        ge=0,
        le=1000,
        description="Failures in a row after which a plugin is switched off and the panel uses its built-in default "
        "instead, until an administrator switches the plugin on again (the banner shown to administrators); 0: never "
        "switched off.",
    )
    background_restart_seconds: float = Field(
        5,
        ge=1,
        le=600,
        description="Seconds before a background job that failed is started again; the pause doubles after each "
        "failure in a row.",
    )
    background_restart_max_seconds: float = Field(
        300, ge=5, le=86_400, description="Longest pause before a background job that keeps failing is started again."
    )
    background_queue_max: int = Field(
        10_000,
        ge=100,
        le=1_000_000,
        description="Alerts and notifications waiting to be delivered, at most; beyond that the oldest waiting one is "
        "dropped (and logged), so a mail server or webhook that is down never fills the memory.",
    )
    job_command_max_hours: float = Field(
        24,
        ge=0,
        le=720,
        description="Hours a command of a job (starting Odoo, git, a backup) may run when it has no time limit of its "
        "own; then it is stopped and the job fails, so a stuck job never holds its instance for good. 0: no limit.",
    )

    # ------------------------------------------------------------------ servers (premium/servers.py, docs/ADMIN_GUIDE.md "Servers")
    server_name: str = Field(
        "Main", min_length=1, max_length=40, description="Name of this server, the main one, where instances show it."
    )
    server_region: str = Field(
        "", max_length=40, description="Region of this server, the main one (for example Frankfurt or eu-central)."
    )
    servers_panel_url: str = Field(
        "",
        description="Address the agents of other servers reach this panel at (https://...); empty: the panel's own "
        "public address. Several servers only.",
    )
    servers_join_code_minutes: int = Field(
        30, ge=5, le=1440, description="Minutes a join code for a new server stays valid; it works once."
    )
    servers_heartbeat_seconds: int = Field(
        15, ge=5, le=300, description="Seconds between two reports of each server's agent (status, instances, jobs)."
    )
    servers_offline_seconds: int = Field(
        90, ge=15, le=3600, description="A server whose agent has not reported for this long is shown offline."
    )
    servers_request_seconds: int = Field(
        30, ge=5, le=300, description="Seconds the panel waits for a server's agent to answer a request."
    )
    servers_wait_minutes: int = Field(
        60,
        ge=1,
        le=10080,
        description="Minutes a job on another server waits for the main panel when it needs it (a GitHub token), "
        "before it fails.",
    )
    servers_package_retry_times: int = Field(
        10,
        ge=0,
        le=1000,
        description="Times a server's agent tries a failed download of its package again before it waits for the next "
        "connection to the panel. A package refused for its signature, hash or version is not tried again.",
    )
    servers_package_retry_seconds: int = Field(
        30,
        ge=1,
        le=3600,
        description="Seconds before the first new try of a failed package download; each pause is twice the one before.",
    )
    servers_package_retry_max_minutes: int = Field(
        30, ge=1, le=1440, description="Longest pause between two tries of a failed package download, in minutes."
    )
    servers_instances_kept: int = Field(
        2000,
        ge=10,
        le=100000,
        description="Instances the panel keeps of what one server's agent reports; beyond that, the rest of that "
        "server's report is not taken.",
    )
    servers_report_kb: int = Field(
        64,
        ge=8,
        le=4096,
        description="Largest description of one instance or job a server's agent may report, in KB; a larger one is "
        "not kept.",
    )
    servers_log_entries_per_day: int = Field(
        5000,
        ge=100,
        le=1000000,
        description="Log entries the panel takes from one server's agent per day; beyond that they are left out until "
        "the next day, which the log says once.",
    )
    move_max_backup_gb: float = Field(
        100, ge=1, le=10000, description="Largest backup an instance may have to be moved to another server, in GB."
    )
    move_chunk_mb: int = Field(8, ge=1, le=64, description="Size of each piece of a backup copied between servers.")
    move_at_once: int = Field(1, ge=1, le=10, description="Moves between servers that may run at the same time.")
    move_health_seconds: int = Field(
        300, ge=30, le=3600, description="Seconds a moved instance has to answer on its new server before the move "
        "is rolled back.",
    )  # fmt: skip

    @field_validator("servers_panel_url")
    @classmethod
    def _servers_panel_url(cls, value: str) -> str:
        return _plain_https(value, required=False)

    # ------------------------------------------------------------------ mail catcher (mailcatcher/, docs/ADMIN_GUIDE.md "Mail catcher")
    compose_project_name: str = Field(
        "",
        pattern=r"^([a-z0-9][a-z0-9_-]{0,62})?$",
        description="The panel's Compose project, set in .env to run several panels on one server (each its own); "
        "empty: sudoo-panel. The panel finds its own mail catcher by it.",
    )
    mail_container: str = Field(
        "",
        pattern=r"^([a-zA-Z0-9][a-zA-Z0-9_.-]{0,62})?$",
        description="The mail catcher's container name (compose.yaml reads the same .env value; default sudoo-mail); "
        "empty: the mail service of the panel's Compose project, else sudoo-mail. A second panel on the same server "
        "sets its own.",
    )
    mail_catcher_retention_days: int = Field(
        7, ge=1, le=365, description="Days the e-mails caught from staging and development instances are kept."
    )
    mail_catcher_max_messages: int = Field(
        500, ge=10, le=100000, description="E-mails kept per instance in the mail catcher; the oldest go first."
    )
    mail_catcher_max_mb: int = Field(
        200,
        ge=10,
        le=100000,
        description="Space the caught e-mails of one instance may take, in MB; the oldest go first.",
    )
    mail_catcher_max_message_mb: int = Field(
        25, ge=1, le=100, description="Largest e-mail the mail catcher accepts, in MB; a larger one is refused."
    )
    mail_catcher_release: bool = Field(
        True,
        description="Administrators may release a caught e-mail: send a copy of it, from the panel's own address, "
        "to an address they type (audit-logged); off: nobody can.",
    )

    # ------------------------------------------------------------------ production outgoing mail switch (mailcatcher/production.py)
    production_mail_switch: bool = Field(
        True,
        description="A production instance's Settings tab shows its outgoing mail and the switch Allowed / Blocked "
        "(for super admins and administrators); nothing changes until someone uses it. Off: neither is shown.",
    )
    production_mail_stale_hours: float = Field(
        24,
        ge=1,
        le=720,
        description="Before outgoing mail is allowed again, waiting e-mails older than this many hours may be "
        "discarded (a choice offered, never automatic).",
    )
    production_mail_block_alert_hours: float = Field(
        4,
        ge=0,
        le=720,
        description="Hours a production instance's outgoing mail may stay blocked before an alert is sent and its "
        "page shows a note; 0: no alert. It is never allowed again automatically.",
    )

    # ------------------------------------------------------------------ help (the "?" button)
    docs_url: str = Field(
        "https://docs.sudoo.sh", description="Where the documentation links of the help panel go (https)."
    )
    support_url: str = Field(
        "",
        description="Where Contact support goes when the panel is not linked to a Sudoo.sh account: an https:// "
        "address or a mailto: address; empty: an e-mail to ADMIN_CONTACT_EMAIL.",
    )
    hub_support_url: str = Field(
        "https://app.sudoo.sh/support",
        description="The help desk Contact support opens when the panel is linked to a Sudoo.sh account (https).",
    )
    plan_pricing_url: str = Field(
        "https://sudoo.sh/pricing",
        description="Where the panel sends people to compare the Sudoo.sh plans (Settings, Plan, and every message "
        "about a plan's limit) (https).",
    )
    plan_account_url: str = Field(
        "https://app.sudoo.sh",
        description="The account site where the plan of the linked account is managed and, after a downgrade, the "
        "production branches to keep are chosen (https).",
    )

    @field_validator("docs_url", "hub_support_url", "plan_pricing_url", "plan_account_url")
    @classmethod
    def _help_url(cls, value: str) -> str:
        return _plain_https(value, required=True)

    @field_validator("support_url")
    @classmethod
    def _support_url(cls, value: str) -> str:
        import re

        value = value.strip()
        if value.lower().startswith("mailto:"):
            if not re.fullmatch(r"mailto:[^@\s,?]{1,64}@[A-Za-z0-9.-]{1,253}\.[A-Za-z]{2,63}", value, re.IGNORECASE):
                raise ValueError("must be mailto: followed by one e-mail address")
            return value
        return _plain_https(value, required=False)

    @field_validator("alert_emails")
    @classmethod
    def _alert_emails(cls, value: str) -> str:
        import re

        addresses = [part.strip() for part in value.replace(";", ",").split(",") if part.strip()]
        for address in addresses:
            if not re.fullmatch(r"[^@\s,]{1,64}@[A-Za-z0-9.-]{1,253}\.[A-Za-z]{2,63}", address):
                raise ValueError(f"{address[:80]} is not an e-mail address")
        if len(addresses) > 50:
            raise ValueError("at most 50 addresses")
        return ",".join(dict.fromkeys(addresses))

    @field_validator("kubernetes_requirements_ports")
    @classmethod
    def _kubernetes_requirements_ports(cls, value: str) -> str:
        found = [part.strip() for part in value.split(",") if part.strip()]
        if not 1 <= len(found) <= 10:
            raise ValueError("1 to 10 ports")
        for part in found:
            if not (part.isascii() and part.isdigit() and 1 <= int(part) <= 65535):
                raise ValueError(f"{part[:20]} is not a port (1 to 65535)")
        return ",".join(dict.fromkeys(str(int(part)) for part in found))

    @field_validator("kubernetes_requirements_addresses")
    @classmethod
    def _kubernetes_requirements_addresses(cls, value: str) -> str:
        import ipaddress

        never = [ipaddress.ip_network(block) for block in ("127.0.0.0/8", "169.254.0.0/16", "::1/128", "fe80::/10")]
        found = []
        for part in (part.strip() for part in value.split(",") if part.strip()):
            try:
                network = ipaddress.ip_network(part, strict=False)
            except ValueError:
                raise ValueError(f"{part[:80]} is not an address range, such as 10.20.0.0/24") from None
            if any(network.version == other.version and network.overlaps(other) for other in never):
                raise ValueError(f"{part[:80]} includes loopback or link-local addresses, which stay closed")
            found.append(str(network))
        if len(found) > 20:
            raise ValueError("at most 20 address ranges")
        return ",".join(dict.fromkeys(found))

    @field_validator("project_fork_repositories")
    @classmethod
    def _repository_names(cls, value: str) -> str:
        import re

        found = [part.strip().lower().removesuffix(".git") for part in value.split(",") if part.strip()]
        for part in found:
            if not re.fullmatch(r"[a-z0-9_.-]+/[a-z0-9_.-]+", part):
                raise ValueError(f"{part[:80]} is not a repository: write it as Owner/Repo")
        return ",".join(dict.fromkeys(found))

    @field_validator("notification_allowed_hosts", "frappe_app_allowed_hosts", "frappe_build_allowed_hosts")
    @classmethod
    def _notification_allowed_hosts(cls, value: str) -> str:
        import ipaddress
        import re

        found = [part.strip().lower() for part in value.split(",") if part.strip()]
        for part in found:
            try:
                ipaddress.ip_network(part, strict=False)
            except ValueError:
                if not re.fullmatch(r"[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?", part):
                    raise ValueError(f"{part[:80]} is neither a host name nor a network") from None
        if len(found) > 50:
            raise ValueError("at most 50 hosts or networks")
        return ",".join(dict.fromkeys(found))

    @field_validator("explain_allowed_destinations")
    @classmethod
    def _explain_allowed_destinations(cls, value: str) -> str:
        import re

        found = [part.strip().lower() for part in value.split(",") if part.strip()]
        for part in found:
            if not re.fullmatch(r"[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?:[0-9]{1,5}", part) or not (
                1 <= int(part.rsplit(":", 1)[1]) <= 65535
            ):
                raise ValueError(f"{part[:80]} is not an exact host:port (no wildcards, no networks)")
        if len(found) > 10:
            raise ValueError("at most 10 destinations")
        return ",".join(dict.fromkeys(found))

    @field_validator("alert_webhook_1_url", "alert_webhook_2_url", "alert_webhook_3_url")
    @classmethod
    def _webhook_url(cls, value: str) -> str:
        from urllib.parse import urlsplit

        value = value.strip()
        if not value:
            return ""
        try:
            parts = urlsplit(value)
            host = parts.hostname
        except ValueError:
            raise ValueError("must be an https:// address") from None
        local = host in ("localhost", "127.0.0.1", "::1")
        if parts.scheme not in ("https", "http") or not host or (parts.scheme == "http" and not local):
            raise ValueError("must be an https:// address (http:// only for localhost)")
        if parts.username or parts.password or parts.fragment or len(value) > 2000:
            raise ValueError("must be a plain address, without a user name, password or #fragment")
        return value

    # ------------------------------------------------------------------ marketplace (docs/MARKETPLACE.md)
    marketplace: bool = Field(
        False,
        description="Use the Sudoo.sh marketplace: register with the hub, send a signed heartbeat every 15 minutes, "
        "install plugins. Off: the panel never contacts the hub; installed free plugins keep working.",
    )
    marketplace_recommended_above: int = Field(
        6,
        ge=0,
        le=60,
        description="Show Recommended on the Plugins page when the marketplace has more plugins than this: in a "
        "small one it would only repeat the list right below it. 0: always show it.",
    )
    share_topology_with_sudoo: bool = Field(
        False,
        description="Share this panel's topology with Sudoo.sh (servers, instances and their parts, statuses, "
        "replicas, CPU and memory, request and error rates; pseudonymous ids, no customer data) for its staff's "
        "infrastructure view. Needs MARKETPLACE. Off: nothing is sent, and what was shared is deleted.",
    )
    topology_include_names: bool = Field(
        False,
        description="With SHARE_TOPOLOGY_WITH_SUDOO: include the real names of servers, projects and instances. Off: "
        "short pseudonyms only.",
    )
    topology_interval_seconds: int = Field(
        30, ge=30, le=300, description="Seconds between two topology snapshots sent to Sudoo.sh (when shared)."
    )
    hub_url: str = Field(
        "https://hub.sudoo.sh",
        description="Address of the Sudoo.sh hub (https; http only for localhost while testing).",
    )
    hub_public_keys: str = Field(
        "",
        description="The hub's root public keys (Ed25519, base64url, comma-separated); empty: the keys this release "
        "ships for hub.sudoo.sh, or the hub's keys as first seen for another hub.",
    )

    # ------------------------------------------------------------------ premium features (premium/, docs/PREMIUM.md)
    premium_public_keys: str = Field(
        "",
        description="The premium signing keys the panel trusts (Ed25519, base64url, comma-separated); empty: the keys "
        "this release ships. Only for a test panel.",
    )
    premium_binding_public_keys: str = Field(
        "",
        description="The premium binding keys the panel trusts (Ed25519, base64url, comma-separated): they sign the "
        "bindings of downloads to a server, never a package; empty: the keys this release ships. Only for a test "
        "panel.",
    )
    public_ipv4: str = Field(
        "",
        description="The server's public IPv4 address, sent to Sudoo.sh for managed subdomains; empty: the address "
        "the server sends from, when it is public.",
    )
    public_ipv6: str = Field(
        "",
        description="The server's public IPv6 address, sent to Sudoo.sh for managed subdomains; empty: the address "
        "the server sends from, when it is public.",
    )

    @field_validator("public_ipv4", "public_ipv6")
    @classmethod
    def _public_address(cls, value: str, info: Any) -> str:
        import ipaddress

        value = value.strip()
        if not value:
            return ""
        try:
            address = ipaddress.ip_address(value)
        except ValueError:
            raise ValueError("must be an IP address") from None
        if address.version != (4 if info.field_name == "public_ipv4" else 6) or not address.is_global:
            raise ValueError("must be a public address of that family")
        return str(address)

    premium_auto_install: bool = Field(
        True,
        description="Install and update the premium features the plan includes automatically, after each signed "
        "lease. Off: they install only when an administrator presses Check now in Settings.",
    )
    premium_check_hours: float = Field(
        6, ge=0.25, le=168, description="Hours between checks for newer versions of the installed premium features."
    )
    premium_retry_minutes: float = Field(
        15, ge=1, le=1440, description="Minutes the panel waits before asking Sudoo.sh again after a check of the "
        "premium features (when one failed, or a feature was not ready yet).",
    )  # fmt: skip
    premium_watch_minutes: float = Field(
        10, ge=1, le=1440, description="Minutes between integrity passes over the installed premium features "
        "(their files, signature and binding to this server).",
    )  # fmt: skip
    premium_binding_renew_days: float = Field(
        7, ge=1, le=60, description="Days before a premium feature's binding to this server ends that the panel "
        "asks Sudoo.sh for a new one.",
    )  # fmt: skip
    api_clock_skew_seconds: int = Field(
        300,
        ge=30,
        le=900,
        description="How far a signed API request's time may be from the panel's clock, in seconds. Each request's "
        "nonce is remembered twice as long, so a repeated request is refused. A security setting: only a super admin "
        "changes it, after confirming.",
    )
    hub_answer_skew_seconds: int = Field(
        300,
        ge=30,
        le=900,
        description="How far the signed time of an answer from the Sudoo.sh hub may be from the panel's clock, in "
        "seconds, before the answer is refused. A security setting: only a super admin changes it, after confirming.",
    )
    premium_max_unpacked_mb: int = Field(
        400,
        ge=50,
        le=2048,
        description="Largest a premium package may be once unpacked, in MB (a guard against an archive bomb). A "
        "security setting: only a super admin changes it, after confirming.",
    )
    plugin_max_package_mb: int = Field(
        25,
        ge=5,
        le=200,
        description="Largest plugin package the panel downloads, in MB. A security setting: only a super admin "
        "changes it, after confirming.",
    )
    plugin_max_unpacked_mb: int = Field(
        200,
        ge=20,
        le=1024,
        description="Largest a plugin package may be once unpacked, in MB (a guard against an archive bomb). A "
        "security setting: only a super admin changes it, after confirming.",
    )
    addon_xml_max_mb: int = Field(
        20,
        ge=1,
        le=100,
        description="Largest XML data file of an add-on the repository check reads, in MB (1 MB is 1,000,000 bytes). "
        "A larger one is reported as not checked. A security setting: only a super admin changes it, after "
        "confirming.",
    )
    webshell_input_max_kb: int = Field(
        64,
        ge=4,
        le=1024,
        description="Largest single message the web shell takes from the browser, in KB (a paste). A larger one "
        "closes the connection. A security setting: only a super admin changes it, after confirming.",
    )
    premium_max_package_mb: int = Field(
        60, ge=5, le=500, description="Largest premium package the panel downloads, in MB."
    )

    @field_validator("hub_public_keys", "premium_public_keys", "premium_binding_public_keys")
    @classmethod
    def _hub_public_keys(cls, value: str) -> str:
        import base64
        import binascii
        import re

        keys = [part.strip() for part in value.split(",") if part.strip()]
        for key in keys:
            try:
                raw = base64.urlsafe_b64decode(key + "=" * (-len(key) % 4))
            except (binascii.Error, ValueError):
                raw = b""
            if not re.fullmatch(r"[A-Za-z0-9_-]{43}", key) or len(raw) != 32:
                raise ValueError("each key must be an Ed25519 public key in base64url (43 characters)")
        return ",".join(keys)

    @field_validator("hub_url")
    @classmethod
    def _hub_url(cls, value: str) -> str:
        from urllib.parse import urlsplit

        parts = urlsplit(value.strip())
        local = parts.hostname in ("localhost", "127.0.0.1", "::1")
        if parts.scheme not in ("https", "http") or not parts.hostname or (parts.scheme == "http" and not local):
            raise ValueError("must be an https:// address (http:// only for localhost)")
        if parts.query or parts.fragment or parts.username or parts.password:
            raise ValueError("must be a plain address such as https://hub.sudoo.sh")
        return value.strip().rstrip("/")

    @field_validator("enterprise_git_url")
    @classmethod
    def _no_credentials_in_git_url(cls, value: str) -> str:
        from urllib.parse import urlsplit

        value = value.strip()
        if "://" in value:
            parts = urlsplit(value)
            if parts.password is not None or (parts.username and parts.scheme not in ("ssh", "git+ssh")):
                raise ValueError(
                    "must not contain a user name or password (they would end up in job logs and in the add-ons' "
                    ".git/config); use an SSH address and give the server a deploy key on the Code access page"
                )
        return value

    @field_validator("upgrade_methods")
    @classmethod
    def _known_upgrade_methods(cls, value: str) -> str:
        methods = [part.strip() for part in value.split(",") if part.strip()]
        unknown = [m for m in methods if m not in ("enterprise", "openupgrade")]
        if unknown:
            raise ValueError(f"unknown method {unknown[0]!r}; use enterprise, openupgrade or both")
        return ",".join(dict.fromkeys(methods))

    @field_validator("openupgrade_refs")
    @classmethod
    def _openupgrade_refs(cls, value: str) -> str:
        import re

        pairs = [part.strip() for part in value.split(",") if part.strip()]
        for pair in pairs:
            if not re.fullmatch(r"\d{1,3}\.\d=[0-9a-f]{40}", pair):
                raise ValueError(f"{pair[:60]!r} is not version=commit (a full 40-character commit)")
        return ",".join(pairs)

    @field_validator("openupgrade_lib")
    @classmethod
    def _openupgrade_lib(cls, value: str) -> str:
        import re

        if not re.fullmatch(r"openupgradelib(==[0-9][0-9A-Za-z.]*)?", value.strip()):
            raise ValueError("must be openupgradelib or openupgradelib==<version>")
        return value.strip()

    @field_validator("openupgrade_repository")
    @classmethod
    def _openupgrade_repository(cls, value: str) -> str:
        import re

        value = value.strip().rstrip("/").removesuffix(".git")
        if not re.fullmatch(r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", value):
            raise ValueError("must be a GitHub repository address, https://github.com/<owner>/<repository>")
        return value

    @field_validator("upgrade_service_url")
    @classmethod
    def _upgrade_service_url(cls, value: str) -> str:
        if not value.startswith("https://") and not value.startswith("http://127.0.0.1"):
            raise ValueError("must be an https:// address")
        return value.rstrip("/")

    @field_validator("deploy_window_timezone")
    @classmethod
    def _deploy_window_timezone(cls, value: str) -> str:
        if not value:
            return ""
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise ValueError("unknown time zone; use a name such as UTC or Africa/Cairo, or leave it empty") from error
        return value

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise ValueError("unknown time zone; use a name such as UTC or Africa/Cairo") from error
        return value

    @property
    def zone(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    # ------------------------------------------------------------------ fixed intervals (not settings)
    # ------------------------------------------------------------------ Kubernetes engine, beta (engines/kubernetes/)
    kubernetes_engine_beta: bool = Field(
        False,
        description="Offer the Kubernetes engine (beta) for new instances, next to Docker (the default). Off: only "
        "Docker; instances already on Kubernetes keep running there.",
    )
    kubernetes_mode: Literal["kubeconfig", "in-cluster"] = Field(
        "kubeconfig",
        description='How the panel reaches the cluster: "kubeconfig" (the file KUBERNETES_KUBECONFIG, as '
        'the installer\'s k3s-prepare.sh writes it) or "in-cluster" (the panel runs in a pod with its ServiceAccount).',
    )
    kubernetes_kubeconfig: str = Field(
        "",
        description="The panel's kubeconfig (JSON, with the ServiceAccount's token); empty: "
        "<ODOO_ROOT>/manager/kubernetes/kubeconfig.json.",
    )
    kubernetes_context: str = Field("", description="The kubeconfig's context to use; empty: its current context.")
    kubernetes_request_timeout_seconds: float = Field(
        30, ge=5, le=300, description="Seconds the panel waits for one answer of the Kubernetes API."
    )
    kubernetes_runner_start_seconds: int = Field(
        900,
        ge=30,
        le=3600,
        description="Seconds a runner Job (backups, restores, odoo -i) may take to start, the first download of "
        "Odoo on a node included.",
    )
    kubernetes_storage_class: str = Field(
        "local-path",
        pattern=r"^[a-z0-9.-]{0,63}$",
        description="Storage class of the instances' volumes (k3s ships local-path); empty: the cluster's default.",
    )
    kubernetes_db_size_gb: int = Field(10, ge=1, le=10000, description="Size asked for each database volume, in GB.")
    kubernetes_files_size_gb: int = Field(
        10, ge=1, le=10000, description="Size asked for each Odoo files volume (filestore, sessions), in GB."
    )
    kubernetes_addons_size_gb: int = Field(2, ge=1, le=1000, description="Size asked for each code volume, in GB.")
    kubernetes_quota_cpu: float = Field(
        8, ge=0.5, le=256, description="Processor limit of one instance's namespace, all its pods together (cores)."
    )
    kubernetes_quota_memory_mb: int = Field(
        8192, ge=512, le=1048576, description="Memory limit of one instance's namespace, all its pods together (MB)."
    )
    kubernetes_quota_pods: int = Field(5, ge=3, le=50, description="Pods one instance's namespace may have at once.")
    kubernetes_container_cpu: float = Field(
        2,
        ge=0.1,
        le=64,
        description="Processor limit of each part of an instance (Odoo, its database, a runner Job) that has none of "
        "its own (cores).",
    )
    kubernetes_container_memory_mb: int = Field(
        2048,
        ge=128,
        le=262144,
        description="Memory limit of each part of an instance (Odoo, its database, a runner Job) that has none of its "
        "own (MB).",
    )
    kubernetes_mail_egress: Literal["off", "production", "all"] = Field(
        "off",
        description="Let the Odoo of a Kubernetes instance send e-mail through the panel's outgoing mail server "
        '(SMTP_HOST and SMTP_PORT): "off" (nothing leaves, as before), "production" (production instances only) or '
        '"all". Only that server\'s addresses on that port are opened, nothing else; applied the next time an instance '
        "is started or updated.",
    )
    engine_move_no_answer: Literal["keep", "undo"] = Field(
        "keep",
        description="For moves between Docker and Kubernetes (beta), when Odoo does not answer within four minutes: "
        "leave the instance there, with a warning (keep), or put it back where it was, from the backup "
        "taken before the move (undo). What visitors wrote after the move is then not in the instance: the "
        "panel keeps it in a second backup first, and does not undo the move without one.",
    )
    kubernetes_requirements_internet: bool = Field(
        True,
        description="Let Kubernetes instances download the Python libraries their code asks for (requirements.txt) from "
        "public addresses. Only the pod that installs them may, never the instance itself, and never private "
        "addresses or the cluster's. Off: such a build fails and says so, unless the libraries come from the address "
        "ranges below.",
    )
    kubernetes_requirements_ports: str = Field(
        "443", description="The ports that pod may connect to, separated by commas."
    )
    kubernetes_requirements_addresses: str = Field(
        "",
        description="More address ranges that pod may connect to, separated by commas, such as 10.20.0.0/24 for a "
        "package index of your own.",
    )
    kubernetes_join_url: str = Field(
        "",
        pattern=r"^(https://[A-Za-z0-9.\-\[\]:]+)?$",
        description="Address new nodes reach the k3s server's API at (https://<address>:6443), for the join command.",
    )
    kubernetes_join_token_minutes: int = Field(
        60, ge=5, le=1440, description="Minutes a node's join token stays valid."
    )
    kubernetes_k3s_version: str = Field(
        "",
        pattern=r"^(v\d+\.\d+\.\d+\+k3s\d+)?$",
        description="k3s version new nodes install (for example v1.36.6+k3s1); empty: the server's own.",
    )

    # -- Frappe and ERPNext (frameworks/frappe/)
    frappe_enabled: bool = Field(
        False,
        description="New instance then asks first what the instance runs. ERPNext instances run on this server only and "
        "need more memory than other instances. Off: nothing new can be made with it, and the ERPNext instances that "
        "exist go on. Its other settings are in .env.",
    )
    odoo_enabled: bool = Field(
        True,
        description="Off: New instance offers ERPNext only, no new Odoo project or demo is made, and "
        "nothing new is sold. The Odoo instances and projects that exist go on as before, with their updates, new "
        "branches, backups, restores and upgrades. Odoo or ERPNext stays on: turn the other one on first.",
    )

    @field_validator("odoo_enabled")
    @classmethod
    def _something_offered(cls, value: bool, info: ValidationInfo) -> bool:
        """Both switched off in .env: Odoo counts as on (LiveSettings takes the default), and Settings says why."""
        if not value and info.data.get("frappe_enabled") is False:
            raise PydanticCustomError("nothing_offered", NOTHING_OFFERED)
        return value

    frappe_check_server: bool = Field(
        True,
        description="Refuse a new Frappe instance, with the reason, while this server cannot build its image: Docker older "
        "than 28, no buildx, less free memory than FRAPPE_BUILD_MEMORY or less free disk than FRAPPE_BUILD_DISK_GB. Off: "
        "the creation starts all the same.",
    )
    frappe_build_disk_gb: int = Field(
        30, ge=0, le=1000, description="Free disk space, in GB, a new Frappe instance needs for its image; 0: any."
    )
    frappe_update_disk_gb: int = Field(
        0,
        ge=0,
        le=1000,
        description="Free disk space, in GB, building new code for a Frappe instance that exists needs; 0: as "
        "FRAPPE_BUILD_DISK_GB. Not asked for while FRAPPE_CHECK_SERVER is off.",
    )
    frappe_build_wait_hours: float = Field(
        6,
        ge=0,
        le=168,
        description="Hours an automatic update of a Frappe instance waits for the memory and disk its build needs, before "
        "it fails with the reason; 0: it does not wait.",
    )
    frappe_versions: str = Field(
        "16,15", description="Frappe versions offered for new instances, the first pre-selected (15 and 16)."
    )
    frappe_recipe_repository: str = Field(
        "https://github.com/frappe/frappe_docker",
        description="Where the recipe of the Frappe images comes from (the official one, MIT licence).",
    )
    frappe_recipe_version: str = Field(
        "v5.0.0+f{version}",
        min_length=1,
        description="The tag or commit of that recipe; {version} stands for the Frappe version (16).",
    )
    frappe_releases_only: bool = Field(
        True, description="Build Frappe and ERPNext from releases only (v16.68.0), never from a branch."
    )
    frappe_offered_apps: str = Field(
        "frappe=https://github.com/frappe/frappe,erpnext=https://github.com/frappe/erpnext",
        description="Apps the form for a new Frappe instance lists, each name=address, Frappe first. Others can still "
        "be added there by their address.",
    )
    frappe_app_allowed_hosts: str = Field(
        "",
        description="Host names or networks (comma-separated, such as git.internal or 10.0.0.0/8) the repositories of "
        "apps may be on although they resolve to a private or local address. Cloud metadata services and link-local "
        "addresses are never asked.",
    )
    frappe_follow_default: Literal["own", "branches", "none"] = Field(
        "own",
        description="Which apps of a Frappe instance a push updates, unless the instance says otherwise: 'own', those "
        "on a branch of a repository the panel has its own access to; 'branches', all on a branch; 'none'. Never "
        "Frappe, ERPNext or an app at a release. For now nothing updates by itself after a push.",
    )
    frappe_password_signs_out: bool = Field(
        True,
        description="A new administrator's password for a Frappe instance also signs out whoever is signed in as the "
        "administrator.",
    )
    frappe_releases_shown: int = Field(
        10, ge=1, le=100, description="Releases of each of those apps the form lists, the newest first."
    )
    frappe_apps_max: int = Field(
        20, ge=1, le=200, description="Most apps a Frappe instance can be created with, Frappe itself included."
    )
    frappe_build_network: Literal["filtered", "open"] = Field(
        "filtered",
        description="What the code of apps may reach while a Frappe image is built. filtered: public addresses only, "
        "never this server, its instances or its network (needs Docker 28 or later); open: whatever this server can.",
    )
    frappe_build_ports: str = Field("443,80", description="Ports a filtered build may connect to, comma-separated.")
    frappe_build_allowed_hosts: str = Field(
        "",
        description="Host names or networks (comma-separated, such as packages.internal or 10.0.0.0/8) a filtered "
        "build may reach although they are private. Cloud metadata services and link-local addresses are never reached.",
    )
    frappe_build_only_hosts: str = Field(
        "",
        description="The only hosts a filtered build may reach, with those below them (comma-separated: github.com "
        "also means codeload.github.com). Empty: every public host.",
    )
    frappe_build_exit_image: str = Field(
        "",
        description="Image that runs the exit of a filtered build; empty: the panel's own. Only for a panel that does "
        "not run from its image.",
    )
    frappe_build_memory: str = Field(
        "4g",
        description="Most memory building a Frappe image may take, and what must be free for it; the build fails when it "
        "needs more.",
    )
    frappe_build_node_memory_mb: int = Field(
        0,
        ge=0,
        le=65536,
        description="Memory each step that builds web pages of a Frappe image may take, in MB, out of "
        "FRAPPE_BUILD_MEMORY; 0: two fifths of it.",
    )
    frappe_build_threads: int = Field(
        1,
        ge=1,
        le=64,
        description="Threads the tools that build a Frappe image use. More is faster and takes more memory.",
    )
    frappe_build_timeout_minutes: int = Field(
        180,
        ge=5,
        le=1440,
        description="Minutes building a Frappe image may take. A slow connection needs more: a build downloads a lot. One "
        "that does nothing any more is ended sooner (FRAPPE_BUILD_STALL_MINUTES).",
    )
    frappe_build_stall_minutes: int = Field(
        10,
        ge=0,
        le=1440,
        description="Minutes without any work after which building a Frappe image is stopped; 0: never.",
    )
    frappe_download_timeout_seconds: int = Field(
        60, ge=5, le=3600, description="Seconds a download for a Frappe image may stand still before it is tried again."
    )
    frappe_download_retries: int = Field(
        5, ge=0, le=50, description="How often a download for a Frappe image is tried again."
    )
    frappe_build_cache_gb: int = Field(
        10, ge=0, le=1000, description="Disk space, in GB, kept to make the next build of a Frappe image faster."
    )
    frappe_build_in_parts: bool = Field(
        False,
        description="Build a Frappe image in two parts: the apps at a release, then those that follow a branch. A new "
        "commit of a branch then builds the second part only, while FRAPPE_BUILD_CACHE_GB has room for the first. Off: "
        "every build makes all apps anew.",
    )
    frappe_images_keep_unused: int = Field(
        2, ge=0, le=100, description="Newest Frappe images without an instance that are kept, to go back to."
    )
    frappe_images_keep_hours: int = Field(
        24, ge=1, le=8760, description="Hours a Frappe image without an instance is kept at least."
    )
    frappe_images_max_gb: int = Field(
        0,
        ge=0,
        le=10000,
        description="Disk space, in GB, the Frappe images may take together, what they share counted once; 0: no limit. Above "
        "it the oldest images without an instance go first, whatever the two settings before say. One that an instance, or "
        "a backup that is kept with its code, needs is never removed.",
    )
    frappe_database_image: str = Field("mariadb:11.8", min_length=1, description="Database image of a Frappe instance.")
    frappe_cache_image: str = Field(
        "valkey/valkey:8.1-alpine",
        min_length=1,
        description="Image of the cache and the job queue of a Frappe instance (Valkey or Redis).",
    )
    frappe_web_workers_development: int = Field(
        1, ge=1, le=64, description="Web processes of a Frappe development instance."
    )
    frappe_web_workers_staging: int = Field(2, ge=1, le=64, description="Web processes of a Frappe staging instance.")
    frappe_web_workers_production: int = Field(
        2, ge=1, le=64, description="Web processes of a Frappe production instance."
    )
    frappe_web_threads: int = Field(4, ge=1, le=64, description="Threads of each web process of a Frappe instance.")
    frappe_ready_check_seconds: int = Field(
        1,
        ge=0,
        le=60,
        description="Seconds between two checks whether a service of a Frappe instance that starts is ready. The next "
        "service waits for it, so a shorter time shortens a start. 0: as Docker does by itself (5), and Docker before 25 "
        "always does.",
    )
    frappe_web_timeout_seconds: int = Field(
        120, ge=10, le=3600, description="Seconds one request to a Frappe instance may take."
    )
    frappe_upload_max_mb: int = Field(50, ge=1, le=10240, description="Largest upload to a Frappe instance, in MB.")
    frappe_workers_development: Literal["one", "split"] = Field(
        "one",
        description="Background workers of a Frappe development instance: one for all queues, or split into short and long jobs.",
    )
    frappe_workers_staging: Literal["one", "split"] = Field(
        "one",
        description="Background workers of a Frappe staging instance: one for all queues, or split into short and long jobs.",
    )
    frappe_workers_production: Literal["one", "split"] = Field(
        "split",
        description="Background workers of a Frappe production instance: one for all queues, or split into short and long jobs.",
    )
    frappe_scheduler_development: bool = Field(
        False, description="Run the timed jobs of a Frappe development instance."
    )
    frappe_scheduler_staging: bool = Field(False, description="Run the timed jobs of a Frappe staging instance.")
    frappe_scheduler_production: bool = Field(True, description="Run the timed jobs of a Frappe production instance.")
    frappe_database_buffer_mb_development: int = Field(
        128,
        ge=32,
        le=1048576,
        description="MariaDB buffer pool of a Frappe development instance, in MB. Keep it well below the memory of db.",
    )
    frappe_database_buffer_mb_staging: int = Field(
        256,
        ge=32,
        le=1048576,
        description="MariaDB buffer pool of a Frappe staging instance, in MB. Keep it well below the memory of db.",
    )
    frappe_database_buffer_mb_production: int = Field(
        1024,
        ge=32,
        le=1048576,
        description="MariaDB buffer pool of a Frappe production instance, in MB. Keep it well below the memory of db.",
    )
    frappe_cpu_development: float = Field(
        1, ge=0.1, le=256, description="Processor limit of each service of a Frappe development instance, in cores."
    )
    frappe_cpu_staging: float = Field(
        1, ge=0.1, le=256, description="Processor limit of each service of a Frappe staging instance, in cores."
    )
    frappe_cpu_production: float = Field(
        2, ge=0.1, le=256, description="Processor limit of each service of a Frappe production instance, in cores."
    )
    frappe_memory_development: str = Field(
        "proxy=48m,web=448m,live=160m,worker=288m,worker-short=320m,worker-long=320m,"
        "scheduler=128m,cache=64m,queue=64m,db=464m,setup=512m",
        description="Most memory each service of a Frappe development instance may use (service=quantity). A service left "
        "out keeps its default.",
    )
    frappe_memory_staging: str = Field(
        "proxy=64m,web=832m,live=160m,worker=448m,worker-short=320m,worker-long=448m,"
        "scheduler=160m,cache=96m,queue=96m,db=832m,setup=512m",
        description="Most memory each service of a Frappe staging instance may use (service=quantity). A service left "
        "out keeps its default.",
    )
    frappe_memory_production: str = Field(
        "proxy=64m,web=1024m,live=160m,worker=512m,worker-short=400m,worker-long=448m,"
        "scheduler=200m,cache=128m,queue=128m,db=1536m,setup=512m",
        description="Most memory each service of a Frappe production instance may use (service=quantity). A service left "
        "out keeps its default.",
    )
    frappe_staging_outgoing: bool = Field(
        False,
        description="Let Frappe staging instances and copies of production reach other networks. Off: nothing leaves "
        "them.",
    )
    copy_refresh_backup: bool = Field(
        True,
        description="Before a safe copy of production is refreshed, keep what it holds in a backup, which Rollback puts "
        "back for ROLLBACK_HOURS. Off: what was written in the copy is lost.",
    )
    copy_stop_retry_seconds: int = Field(
        300,
        ge=20,
        le=86400,
        description="An unfinished copy of production that runs is stopped by the regular check. When that did not work, "
        "it is tried again after this many seconds.",
    )
    frappe_staging_keep: str = Field(
        "",
        description="What stays on in a Frappe staging copy of production: secrets, email, notifications, webhooks, "
        "automations, payments, integrations, sign_ins, scripts. Empty: everything is switched off.",
    )
    frappe_staging_mask_personal_data: bool = Field(
        False, description="Also remove contact details, bank numbers and messages from a Frappe staging copy."
    )

    frappe_import_database_max_gb: float = Field(
        100,
        gt=0,
        le=10000,
        description="Largest database, unpacked, that can be imported into an ERPNext instance (GB). IMPORT_MAX_GB is the "
        "limit of each uploaded file.",
    )
    frappe_import_files_max_gb: float = Field(
        200,
        gt=0,
        le=10000,
        description="Most the public and private files of an imported ERPNext site may take together, unpacked (GB).",
    )
    frappe_import_files_max_count: int = Field(
        1000000, ge=1, le=100000000, description="Most files and folders an imported ERPNext site may have."
    )
    frappe_import_line_max_mb: int = Field(
        64,
        ge=1,
        le=1024,
        description="Longest line of an imported ERPNext database file (MB). A line holds one row or more and is read into "
        "the panel's memory.",
    )
    frappe_import_config_max_kb: int = Field(
        256, ge=1, le=10240, description="Largest site_config backup of an imported ERPNext site (KB)."
    )
    frappe_import_older_versions: int = Field(
        1,
        ge=0,
        le=5,
        description="How many major versions an imported ERPNext site may be behind the instance. 0: the same major "
        "version only.",
    )

    @field_validator("frappe_versions")
    @classmethod
    def _frappe_versions(cls, value: str) -> str:
        versions = [part.strip() for part in value.split(",") if part.strip()]
        if not versions or len(set(versions)) != len(versions) or not set(versions) <= {"15", "16"}:
            raise ValueError("must be 15, 16 or both, separated by a comma")
        return ",".join(versions)

    @field_validator("frappe_recipe_repository")
    @classmethod
    def _frappe_recipe_repository(cls, value: str) -> str:
        if not re.fullmatch(r"https://[A-Za-z0-9.-]+(:\d+)?/[A-Za-z0-9_./-]+", value.strip()):
            raise ValueError("must be the https:// address of a repository, without a user or a password")
        return value.strip().rstrip("/")

    @field_validator("frappe_offered_apps")
    @classmethod
    def _frappe_offered_apps(cls, value: str) -> str:
        apps = {}
        for part in filter(None, (part.strip() for part in value.split(","))):
            name, _, address = (piece.strip() for piece in part.partition("="))
            if not re.fullmatch(r"[a-z][a-z0-9_]*", name) or name in apps:
                raise ValueError(f"{part[:60]!r} is not name=address with a name of its own")
            apps[name] = cls._frappe_recipe_repository(address)
        if next(iter(apps), None) != "frappe":
            raise ValueError("must start with frappe=, which every instance has")
        return ",".join(f"{name}={address}" for name, address in apps.items())

    @property
    def frappe_offered(self) -> dict[str, str]:
        """The name and address of each app of FRAPPE_OFFERED_APPS."""
        return dict(pair.split("=", 1) for pair in self.frappe_offered_apps.split(","))

    @field_validator("frappe_memory_development", "frappe_memory_staging", "frappe_memory_production")
    @classmethod
    def _frappe_memory(cls, value: str) -> str:
        pairs = {}
        for part in filter(None, (part.strip() for part in value.split(","))):
            name, _, amount = (piece.strip() for piece in part.partition("="))
            memory = memory_text(amount)
            if name not in FRAPPE_SERVICES or not memory or memory_bytes(memory) < 16 * 1024**2:
                raise ValueError(
                    f"{part[:60]!r} is not service=quantity with at least 16m; the services are "
                    f"{', '.join(FRAPPE_SERVICES)}"
                )
            pairs[name] = memory
        return ",".join(f"{name}={memory}" for name, memory in pairs.items())

    @field_validator("frappe_build_ports")
    @classmethod
    def _frappe_build_ports(cls, value: str) -> str:
        ports = [part.strip() for part in value.split(",") if part.strip()]
        if not ports or not all(port.isdecimal() and 0 < int(port) < 65536 for port in ports):
            raise ValueError("must be port numbers separated by commas, for example 443,80")
        return ",".join(ports)

    @field_validator("frappe_build_memory")
    @classmethod
    def _frappe_build_memory(cls, value: str) -> str:
        memory = memory_text(value)
        if not memory or memory_bytes(memory) < 1024**3:
            raise ValueError("must be an amount of memory of at least 1g, for example 3g")
        return memory

    @field_validator("frappe_staging_keep")
    @classmethod
    def _frappe_staging_keep(cls, value: str) -> str:
        names = [part.strip() for part in value.split(",") if part.strip()]
        if not set(names) <= set(FRAPPE_KEEPABLE):
            raise ValueError(f"can only name {', '.join(FRAPPE_KEEPABLE)}")
        return ",".join(dict.fromkeys(names))

    @property
    def frappe_staging_kept(self) -> frozenset[str]:
        return frozenset(filter(None, self.frappe_staging_keep.split(",")))

    def frappe_memory_limits(self, stage: str) -> dict[str, str]:
        """The memory limit of every service of a Frappe instance of this stage."""
        field = f"frappe_memory_{stage}"
        both = f"{type(self).model_fields[field].default},{getattr(self, field)}"
        return dict(pair.split("=") for pair in both.split(",") if pair)

    pause_check_interval_seconds: int = 120
    integrity_check_interval_seconds: int = 20  # instances/integrity.py
    expiry_check_interval_seconds: int = 600
    history_samples: int = 120  # the previous pages' short history (instances/monitor.py)

    # ------------------------------------------------------------------ derived locations
    @property
    def instances_dir(self) -> Path:
        return self.odoo_root / "instances"

    @property
    def backups_dir(self) -> Path:
        return self.odoo_root / "backups"

    @property
    def manager_dir(self) -> Path:
        return self.odoo_root / "manager"

    @property
    def kubernetes_kubeconfig_path(self) -> Path:
        return (
            Path(self.kubernetes_kubeconfig)
            if self.kubernetes_kubeconfig
            else self.manager_dir / "kubernetes" / "kubeconfig.json"
        )

    @property
    def gateway_dir(self) -> Path:
        """Shared by the panel and the gateway service (instances/gateway_service.py), readable by root only. The
        only secrets in it are the custom domains' certificate keys (certs/, domains/certificates.py)."""
        return self.odoo_root / "gateway"

    @property
    def mail_catcher_dir(self) -> Path:
        """Shared by the panel and the mail catcher service (mailcatcher/): the caught e-mails of every staging and
        development instance and the catcher's settings, readable by root only."""
        return self.odoo_root / "mail"

    @property
    def keys_dir(self) -> Path:
        return self.manager_dir / "keys"

    @property
    def deploy_keys_dir(self) -> Path:
        """One read-only GitHub deploy key per repository."""
        return self.keys_dir / "deploy"

    @property
    def secret_file(self) -> Path:
        """Signs session cookies."""
        return self.manager_dir / "secret_key"

    @property
    def vault_key_file(self) -> Path:
        """Encrypts stored secrets and peppers password hashes (core/vault.py)."""
        return self.manager_dir / "vault.key"

    @property
    def admin_contact(self) -> dict[str, str]:
        return {"name": self.admin_contact_name, "phone": self.admin_contact_phone, "email": self.admin_contact_email}

    def contact_sentence(self) -> str:
        """'Please contact the administrator, <name> (<phone>, <email>).' for messages shown to sync operators."""
        details = ", ".join(value for value in (self.admin_contact_phone, self.admin_contact_email) if value)
        who = "the administrator"
        if self.admin_contact_name and self.admin_contact_name.lower() != who:
            who += f", {self.admin_contact_name}"
        return f"Please contact {who}" + (f" ({details})." if details else ".")


# ---------------------------------------------------------------------- changes made in the panel

SUPER_ADMIN_MAIL_SETTINGS = tuple(name for name in Settings.model_fields if name.startswith("super_admin_mail_"))
STALL_SETTINGS = tuple(name for name in Settings.model_fields if name.startswith(("stall_", "install_modules_")))
"""How an instance that does not answer is looked at (instances/stall.py), and how long installing modules may take."""

ALERT_SETTINGS = tuple(name for name in Settings.model_fields if name == "alerts" or name.startswith("alert_"))
"""Every alert setting (alerts/); all of them can be changed in the panel."""

RESOURCE_KNOBS = (
    "odoo_workers",
    "odoo_cron_threads",
    "odoo_limit_request",
    "odoo_limit_memory_soft_mb",
    "odoo_limit_memory_hard_mb",
    "odoo_limit_time_cpu",
    "odoo_limit_time_real",
    "odoo_memory_limit",
    "odoo_cpu_limit",
    "db_memory_limit",
    "db_cpu_limit",
    "odoo_limit_time_real_cron",
    "db_max_connections",
)
"""The limits an admin can set per stage (setting <stage>_<knob>) and per instance (instances/resources.py)."""

RESOURCE_SETTINGS = tuple(
    name
    for name in Settings.model_fields
    if name.startswith(("priority_", "resources_", "resource_sizes", "right_size_", "storage_", "capacity_overcommit"))
    or any(name == f"{stage}_{knob}" for stage in STAGES for knob in RESOURCE_KNOBS)
)
"""Priority weights and default limits of each stage (instances/resources.py)."""

BACKUP_STORAGE_SETTINGS = tuple(name for name in Settings.model_fields if name.startswith("backup_storage"))
"""Every setting of backup storage (backup_storage/); all can be changed in the panel, with offsite.configure."""

OFFSITE_SETTINGS = (
    *(name for name in Settings.model_fields if name.startswith("offsite_")),
    *BACKUP_STORAGE_SETTINGS,
)
"""Every setting of off-site copies (offsite/) and backup storage (backup_storage/); changing them also needs the
permission offsite.configure."""

ACCESS_RULES_SETTINGS = tuple(name for name in Settings.model_fields if name.startswith("access_rules_"))
"""Every setting of production access rules (instances/access_rules.py); all of them can be changed in the panel."""

SHELL_SETTINGS = tuple(name for name in Settings.model_fields if name.startswith("shell_"))
"""Every web shell setting (webshell/); all of them can be changed in the panel."""

PROFILER_SETTINGS = tuple(name for name in Settings.model_fields if name.startswith("profiler_"))
"""Every setting of the code profiler (instances/profiler.py); all of them can be changed in the panel."""

SERVER_SETTINGS = tuple(name for name in Settings.model_fields if name.startswith(("server_", "servers_", "move_")))
"""Every setting of servers and moves between them (premium/servers.py); all of them can be changed in the panel."""

PROJECT_SETTINGS = tuple(name for name in Settings.model_fields if name.startswith("project_"))
"""Every setting of projects (projects/); all of them can be changed in the panel."""

PRODUCT_SETTINGS = tuple(name for name in Settings.model_fields if name.startswith(("products_", "starter_data_")))
"""Every setting of products (products/) and starter data (starter_data/); all of them can be changed in the panel."""

CLIENT_SETTINGS = tuple(name for name in Settings.model_fields if name.startswith(("client_", "portal_")))
"""Every setting of the client portal (projects/clients.py); all of them can be changed in the panel."""

HEALTH_SETTINGS = tuple(name for name in Settings.model_fields if name.startswith("health_"))
"""Every setting of the project health score (projects/health.py); all of them can be changed in the panel."""

STATUS_SETTINGS = tuple(name for name in Settings.model_fields if name.startswith(("status_", "notification")))
"""Every setting of project status checks (status/) and notifications (notifications/); all can be changed in the
panel."""

BACKUP_RETENTION_SETTINGS = (
    "backup_retention",
    "backup_keep_days_production",
    "backup_keep_days_other",
    "backup_keep_manual_days",
    "backup_keep_before_upgrade_days",
    "backup_keep_daily",
    "backup_keep_weekly",
    "backup_keep_monthly",
    "backup_keep_week_start",
)
"""The settings of local backup retention (instances/backup_retention.py); all can be changed in the panel."""

MAINTENANCE_SETTINGS = tuple(name for name in Settings.model_fields if name.startswith("maintenance_"))
"""Every setting of maintenance windows (maintenance.py); all of them can be changed in the panel."""

UPDATE_SETTINGS = ("update_release_source", "update_release_repo", "update_auto_rule", "update_auto_major")
"""The settings of the Updates page (panel_updates.py); not update_triggers, which chooses a plugin."""

MAIL_CATCHER_SETTINGS = tuple(name for name in Settings.model_fields if name.startswith("mail_catcher_"))
"""Every setting of the mail catcher (mailcatcher/); all of them can be changed in the panel."""

SALES_SETTINGS = tuple(
    name
    for name in Settings.model_fields
    if name.startswith(("sales_", "orders_", "demo_", "subscription_", "suggestions_"))
)
"""Every setting of selling (sales/: orders, demo bookings, subscriptions, the Suggestions board); all of them can be
changed in the panel."""

AI_SUPPORT_SETTINGS = tuple(name for name in Settings.model_fields if name.startswith("ai_support_"))
"""Every setting of AI support (ai_support/); all of them can be changed in the panel."""

BRANCH_FLOW_SETTINGS = (
    "branch_merge_review",
    "branch_merge_pr_by_panel",
    "branch_merge_by_panel",
    "branch_merge_production_allowed",
    "branch_fork_suffix",
    "branch_production_switch",
    "branch_production_switch_maintenance",
    "project_address_rename",
    "old_address_redirect_days",
    "address_check_timeout_seconds",
)
"""The branch flows of a project (merge review, fork, production branch switch, address rename); all of them can be
changed in the panel."""

EDITABLE = (
    # take effect at once
    "plugin_log_lines",
    "plugin_wait_seconds",
    "mcp_enabled",
    "mcp_plugin",
    "ask_ai_enabled",
    "ask_ai_who",
    "ask_ai_questions_per_month",
    "ask_ai_tokens_per_month",
    "ask_ai_tokens_per_question",
    "ask_ai_seconds",
    "ask_ai_requests",
    "ask_ai_file_calls",
    "ask_ai_per_person_hour",
    "ask_ai_running",
    "ask_ai_log_lines",
    "ask_ai_keep_days",
    "plugin_http_timeout_seconds",
    "plugin_http_request_kb",
    "plugin_http_answer_kb",
    "mcp_requests_per_minute",
    "mcp_stream_seconds",
    "mcp_max_streams",
    "checks_enabled",
    "checks_default",
    "checks_locked",
    "checks_stages",
    "checks_for_maintainers",
    "checks_image",
    "checks_tool_versions",
    "checks_black_targets",
    "checks_pylint_enable",
    "checks_custom",
    "checks_cpus",
    "checks_memory_mb",
    "checks_pids",
    "checks_tmp_mb",
    "check_timeout_minutes",
    "checks_tests_timeout_minutes",
    "checks_output_kb",
    "checks_parallel",
    "checks_replace_older",
    "checks_fetch_network",
    "brand_color",
    "default_language",
    "tours_enabled",
    "ui_customisation",
    "ui_customisation_roles",
    "ui_customisation_max_kb",
    "ui_customisation_versions",
    "ui_customisation_name_max",
    "ui_customisation_import_confirm",
    "panel_text_selection",
    "panel_context_menu",
    "panel_effects",
    "visual_effects",
    "visual_effects_default",
    "visual_effects_strength",
    "visual_effects_max_particles",
    "visual_effects_frame_ms",
    "visual_effects_min_fps",
    "visual_effects_max_density",
    "visual_effects_max_images",
    "visual_effects_max_image_kb",
    "visual_effects_max_image_px",
    "visual_effects_play",
    "visual_effects_max_snow",
    "visual_effects_max_balls",
    "visual_effects_max_grains",
    "colour_plugins",
    "colour_plugins_default",
    "colour_plugins_dark",
    "colour_plugins_light",
    "overview_recent_activity",
    "account_pictures",
    "account_picture_max_kb",
    "account_picture_min_px",
    "account_picture_max_px",
    "show_resource_figures",
    "project_pins",
    "project_pins_max",
    "project_tags_max",
    "project_card_people",
    "project_health_dot",
    "project_quick_actions",
    "licence_required_version",
    "link_deadline_days",
    "require_second_factor",
    "super_admin_requires_authenticator",
    "totp_clock_window_steps",
    "session_idle_minutes",
    "session_max_hours",
    "rate_limit_reads_per_minute",
    "rate_limit_changes_per_minute",
    "max_concurrent_requests",
    "request_queue_seconds",
    "max_instances",
    "max_instances_per_user",
    "create_cooldown_minutes",
    "max_initial_modules",
    "apps_max_versions",
    "capacity_reserve_mb",
    "capacity_reserve_percent",
    "capacity_instance_memory_mb",
    "capacity_warning_percent",
    "max_running_instances",
    "max_running_non_production_per_user",
    "slot_store_wait_seconds",
    "capacity_queue",
    "gateway_max_upload_mb",
    "gateway_idle_timeout_seconds",
    "gateway_websocket_max_message_mb",
    *ACCESS_RULES_SETTINGS,
    "idle_hours",
    "forgotten_pause_minutes",
    "auto_pause",
    "auto_update",
    "auto_upgrade",
    "delete_after_days",
    "max_production_instances",
    "production_auto_update",
    "staging_delete_after_days",
    "staging_mask_personal_data",
    "staging_mask_rules_max",
    "expiry_extend_max_days",
    "expiry_extend_max_count",
    "expiry_extend_presets",
    "deleted_history_days",
    "expiry_card_days",
    "expiry_card_rows",
    "expiry_warning_days",
    "expiry_grace_days",
    "staging_daily_backups",
    *PROJECT_SETTINGS,
    "build_fix_suggestions",
    "build_fix_pull_requests",
    "poll_minutes",
    "poll_with_pushes_minutes",
    "push_message_max_kb",
    "push_messages_per_minute",
    "push_look_again_seconds",
    "push_look_again_ceiling",
    "repository_setup_check_seconds",
    "repository_list_wait_seconds",
    "repositories_without_project",
    "repository_setup_check_minutes",
    "metrics_interval_seconds",
    "container_list_seconds",
    "metrics_history_days",
    "metrics_raw_hours",
    "metrics_five_minute_hours",
    "metrics_write_seconds",
    "daily_backups",
    "daily_backup_time",
    "backup_schedule_production",
    "backup_schedule_staging",
    "backup_schedule_development",
    "backup_time_production",
    "backup_time_staging",
    "backup_time_development",
    "backup_keep_hourly",
    "backup_delete_protect_hours",
    "backups_keep_before_update",
    "timezone",
    "rollback_hours",
    "safe_updates",
    "update_stop_before_backup",
    "update_keep_undone_state",
    "update_keep_undone_days",
    "update_backup_retry_times",
    "update_backup_retry_minutes",
    "seamless_updates_production",
    "seamless_updates_staging",
    "seamless_updates_development",
    "seamless_health_timeout_seconds",
    "seamless_drain_seconds",
    "seamless_schema_check",
    "seamless_upgrade_detection",
    "code_check_max_file_kb",
    "seamless_backup_code_only",
    "seamless_keep_previous_hours",
    "project_update_mode",
    "seamless_upgrade_mode_production",
    "seamless_upgrade_mode_staging",
    "seamless_upgrade_mode_development",
    "seamless_hold_seconds",
    "seamless_long_upgrade_minutes",
    "seamless_long_upgrade_action_production",
    "seamless_long_upgrade_action_staging",
    "seamless_long_upgrade_action_development",
    "seamless_fast_snapshot",
    "project_upgrade_mode",
    "project_long_upgrade_action",
    "seamless_max_parallel",
    "seamless_memory_headroom_percent",
    "seamless_when_full_production",
    "seamless_when_full_staging",
    "seamless_when_full_development",
    "seamless_queue_max_wait_minutes",
    "project_when_full",
    "import_max_gb",
    "projects_move_for_maintainers",
    "odoosh_missing_modules_policy",
    "odoosh_client_link_enabled",
    "odoosh_client_link_days",
    "odoosh_client_link_failures_per_minute",
    "submodules_of_other_projects",
    "odoosh_ssh_enabled",
    "odoosh_ssh_panel_ip",
    "odoosh_ssh_filestore_path",
    "odoosh_ssh_max_gb",
    "odoosh_ssh_timeout_minutes",
    "odoosh_ssh_connect_timeout_seconds",
    "odoosh_ssh_retries",
    "odoosh_ssh_retry_pause_seconds",
    "odoosh_ssh_min_seconds_between_pulls",
    "log_download_max_lines",
    "log_view_lines",
    "log_view_refresh_seconds",
    "confirm_by_typing",
    "project_delete_with_instances",
    "project_delete_with_instances_role",
    "deploy_windows_enabled",
    "deploy_window_timezone",
    "deploy_force_requires_reason",
    "deploy_force_roles",
    "deploy_window_check_seconds",
    "deploy_windows_apply_to",
    "push_settle_seconds",
    "push_settle_max_seconds",
    "push_settle_stages",
    "push_supersede_running",
    "push_commits_shown",
    "confirm_by_typing_actions",
    "confirm_production_restart",
    "restore_to_new_instance",
    "recreate_keep_data",
    "restore_to_new_stages",
    "restore_to_new_name",
    "restore_to_new_date_format",
    "restore_test_every_days",
    "restore_test_offsite",
    "restore_test_results_kept",
    "restore_preflight",
    "restore_space_margin_percent",
    "restore_min_free_memory_mb",
    "cutover_checklist",
    "cutover_checklist_steps",
    "cutover_checklist_valid_hours",
    "build_failed_modules_status",
    "failure_log_lines",
    "install_python_requirements",
    "install_python_requirements_timeout_seconds",
    "install_python_requirements_max_mb",
    "requirements_pinned_only",
    "requirements_require_hashes",
    "requirements_allow",
    "requirements_deny",
    "requirements_protect_system",
    "kubernetes_requirements_internet",
    "kubernetes_requirements_ports",
    "kubernetes_requirements_addresses",
    "build_preflight",
    "git_max_parallel",
    "build_preflight_pinned",
    "build_preflight_timeout_seconds",
    "create_access_check",
    "create_access_check_cache_seconds",
    "create_repository_check",
    "create_repository_check_seconds",
    "errors_technical_details",
    "instance_owner_change",
    "project_handoff_export",
    "project_transfer",
    "full_export",
    "plan_end_notice_days",
    "mail_inbound_test",
    "mail_inbound_domain",
    "mail_status_production",
    "mail_status_days",
    "mail_daily_limit",
    "support_contact",
    "support_bundle_email",
    "support_bundle_log_lines",
    "server_monthly_cost",
    "cost_currency",
    "cost_per_environment",
    "upgrade_methods",
    "openupgrade_repository",
    "openupgrade_refs",
    "openupgrade_lib",
    "upgrade_rollback_minutes",
    "upgrade_max_hours",
    "upgrade_rehearsal_keep_days",
    "upgrade_rehearsal_run_tests",
    "upgrade_rehearsals_kept",
    "odoo_versions",
    "odoo_min_version",
    "prepull_images",
    "odoo_image_check_hours",
    "odoo_auto_update",
    "odoo_auto_update_production",
    "odoo_image",
    "postgres_image",
    "odoo_admin_password",
    "odoo_admin_password_per_instance",
    "protect_instance_credentials",
    "open_odoo_default_user",
    "open_odoo_confirm_non_production",
    "open_production_confirmation",
    "open_production_confirmation_locked",
    "confirm_window_minutes",
    "confirm_idle_minutes",
    "sign_in_pending_seconds",
    "sign_in_code_max_failures",
    "sign_in_code_window_minutes",
    "sign_in_confirms",
    *RESOURCE_SETTINGS,
    "container_pids_limit",
    "container_log_max_size",
    "container_log_max_files",
    "drift_action",
    "drift_restore_parallel",
    "drift_restore_retry_minutes",
    "enterprise_path",
    "enterprise_git_url",
    "enterprise_git_branch",
    "enterprise_marker",
    "github_webhook_secret",
    "mail_from",
    "smtp_host",
    "smtp_port",
    "smtp_security",
    "smtp_username",
    "smtp_password",
    "tunnel_token",
    "tunnel_domain",
    "mail_templates_dir",
    "mail_arabic_digits",
    "recovery_codes_count",
    "passkeys",
    "passkeys_max_per_account",
    "invitation_hours",
    "invitation_password_fallback",
    "access_request_domains",
    "invitations_per_hour",
    "sub_address_policy",
    "sub_address_domains",
    "sub_address_separators",
    "access_rule_wrong_codes",
    "access_rule_wrong_codes_minutes",
    "sign_in_email",
    "sign_in_email_opt_out",
    "sign_in_email_when",
    "sign_in_known_devices",
    "device_cookie_days",
    "sign_in_methods",
    "client_sign_in_methods",
    "email_code_sign_in",
    "email_code_sends_per_hour",
    "email_code_sends_per_hour_per_account",
    "github_sign_in",
    "github_sign_in_orgs",
    "github_sign_in_role",
    "github_sign_in_skips_second_factor",
    "github_access_from_repositories",
    "github_access_check_minutes",
    "github_read_role",
    "project_access_model",
    "access_emails",
    "role_change_emails",
    "access_requests",
    "access_request_max_hours",
    "access_review",
    "access_review_days",
    "cloudflared_image",
    "admin_contact_name",
    "admin_contact_phone",
    "admin_contact_email",
    "marketplace",
    "marketplace_recommended_above",
    "share_topology_with_sudoo",
    "topology_include_names",
    "topology_interval_seconds",
    "premium_auto_install",
    "public_ipv4",
    "public_ipv6",
    "premium_check_hours",
    "premium_retry_minutes",
    "premium_watch_minutes",
    "premium_binding_renew_days",
    "premium_max_package_mb",
    "api_clock_skew_seconds",
    "hub_answer_skew_seconds",
    "premium_max_unpacked_mb",
    "plugin_max_package_mb",
    "plugin_max_unpacked_mb",
    "addon_xml_max_mb",
    "webshell_input_max_kb",
    "custom_domains",
    "panel_domain",
    "public_host",
    "acme_directory",
    "acme_email",
    "certificate_renew_days",
    "certificate_retry_max_hours",
    "domains_per_instance",
    "domain_dns_target",
    "domain_dns_timeout_seconds",
    "domain_http_probe",
    "moved_certificate_check_chain",
    "moved_certificate_max_days",
    "managed_subdomains",
    "managed_subdomain_company",
    "managed_subdomains_check_minutes",
    "panel_managed_name",
    "engine_k8s_default",
    "kubernetes_mail_egress",
    "engine_move_no_answer",
    "frappe_enabled",
    "odoo_enabled",
    *OFFSITE_SETTINGS,
    *ALERT_SETTINGS,
    *STALL_SETTINGS,
    *SUPER_ADMIN_MAIL_SETTINGS,
    "notifications_keep_days",
    "notifications_keep_items",
    "preferences_max_kb",
    "search_history_enabled",
    "search_history_default",
    *MAIL_CATCHER_SETTINGS,
    "production_mail_switch",
    "production_mail_stale_hours",
    "production_mail_block_alert_hours",
    *STATUS_SETTINGS,
    *HEALTH_SETTINGS,
    "docs_url",
    "support_url",
    "hub_support_url",
    "plan_pricing_url",
    "plan_account_url",
    *SHELL_SETTINGS,
    *PROFILER_SETTINGS,
    "audit_export_max_rows",
    "plugin_failure_limit",
    "background_restart_seconds",
    "background_restart_max_seconds",
    "background_queue_max",
    "job_command_max_hours",
    "support_access",
    "support_access_max_hours",
    *CLIENT_SETTINGS,
    *PRODUCT_SETTINGS,
    *SERVER_SETTINGS,
    *MAINTENANCE_SETTINGS,
    *UPDATE_SETTINGS,
    *BACKUP_RETENTION_SETTINGS,
    *SALES_SETTINGS,
    *AI_SUPPORT_SETTINGS,
    *BRANCH_FLOW_SETTINGS,
)
"""Settings that can be changed in the panel, taking effect at once."""

RESTART = ("mailer", "second_factors", "update_triggers", "enterprise_source", "auth", "rate_limiter", "exposure")
"""Settings that can be changed in the panel and take effect when the panel restarts (they choose plugins)."""

SECRET = (
    "odoo_admin_password",
    "github_webhook_secret",
    "smtp_password",
    "tunnel_token",
    "offsite_secret_access_key",
    "offsite_sftp_password",
    "offsite_sftp_private_key",
    "offsite_webdav_password",
    "offsite_gdrive_service_account",
    "offsite_gdrive_client_secret",
    "offsite_gdrive_refresh_token",
    "ai_support_api_key",
    "ai_support_webhook_url",
    "ai_support_webhook_secret",
    *(f"alert_webhook_{n}_{part}" for n in (1, 2, 3) for part in ("url", "secret")),
)
"""Settings whose value is never shown, only whether they are set; kept encrypted in settings.json."""

_CHANGEABLE = frozenset(EDITABLE + RESTART)


_REPLACED_LIMITS = {
    "odoo_memory_limit": "odoo_memory_limit",
    "odoo_cpu_limit": "odoo_cpu_limit",
    "db_memory_limit": "db_memory_limit",
    "db_cpu_limit": "db_cpu_limit",
}
"""Container limits for every instance, before 3.0 (ODOO_MEMORY_LIMIT...) -> the per-stage defaults that replaced
them (<stage>_odoo_memory_limit...)."""


def _migrated(saved: dict[str, Any]) -> dict[str, Any]:
    """settings.json of an earlier panel: a container limit an admin set in the panel for every instance becomes the
    default of every stage (unless one is set already). The values of the template .env are not carried over: the
    limits are off by default since 3.0."""
    saved = dict(saved)
    seconds = saved.pop("credential_fresh_factor_seconds", None)  # before CONFIRM_WINDOW_MINUTES: whole minutes
    if isinstance(seconds, int) and not isinstance(seconds, bool) and "confirm_window_minutes" not in saved:
        saved["confirm_window_minutes"] = min(60, max(5, -(-seconds // 60)))
    for old, knob in _REPLACED_LIMITS.items():
        if old not in saved:
            continue
        value = saved.pop(old)
        for stage in STAGES:
            saved.setdefault(f"{stage}_{knob}", value)
    return saved


class LiveSettings:
    """The current settings: `.env`, with the changes made in the panel on top.

    Reading an attribute gives the current value, so code that keeps a reference (plugins get it in their
    constructor) sees changes at once. Each change builds a new, validated, frozen Settings object. Secrets are
    stored encrypted with the vault key and decrypted when first read (the vault itself needs these settings to
    find its key, so it cannot be used while they load).

    Several worker processes (and the command line) share settings.json: a change is made under an flock on
    settings.lock onto the file as it is then (a change another process made stays), and every process reads the
    file again within RELOAD_SECONDS of it changing (its listeners are called as for its own changes).
    """

    RELOAD_SECONDS = 1.0

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._problems: dict[str, str] = {}  # setting -> why its value was not taken (problems())
        self._env, _ = self._tolerant({})
        self._overrides: dict[str, Any] = {}
        self._encrypted: dict[str, str] = {}
        self._current = self._env
        self._listeners: list[Callable[[dict[str, Any]], None]] = []
        try:
            saved = _migrated(json.loads(self._file.read_text()))
        except FileNotFoundError:
            saved = {}  # no changes made in the panel yet
        except (OSError, ValueError) as error:
            saved = {}
            self._problems["settings.json"] = f"The changes made in the panel cannot be read ({type(error).__name__})."
        self._encrypted = {
            k: v["encrypted"] for k, v in saved.items() if k in SECRET and isinstance(v, dict) and "encrypted" in v
        }
        plain = {k: v for k, v in saved.items() if k in _CHANGEABLE and k not in self._encrypted}
        self._current, replaced = self._tolerant(plain)
        self._overrides = {k: getattr(self._current, k) for k in plain if k not in replaced}
        self._started = self._current  # what the plugins were created with
        self._seen = self._signature()
        self._checked = time.monotonic()
        self._frozen = False  # use(): values given by the main panel, not read from a file

    def _signature(self) -> tuple[int, int, int] | None:
        try:
            found = os.stat(self._file)
        except OSError:
            return None
        return found.st_ino, found.st_size, found.st_mtime_ns

    def _maybe_reload(self) -> None:
        """Read settings.json again when another process changed it (checked at most every RELOAD_SECONDS)."""
        now = time.monotonic()
        if self._frozen or now - self._checked < self.RELOAD_SECONDS:
            return
        self._checked = now
        if self._signature() != self._seen:
            self._reload()

    def _reload(self) -> None:
        signature = self._signature()
        try:
            saved = _migrated(json.loads(self._file.read_text())) if signature is not None else {}
        except (OSError, ValueError):
            return  # being replaced, or broken: the values in use stay; tried again
        from sudoo.core import vault

        encrypted = {k: v["encrypted"] for k, v in saved.items() if k in SECRET and isinstance(v, dict)
                     and "encrypted" in v}  # fmt: skip
        values = {k: v for k, v in saved.items() if k in _CHANGEABLE and k not in encrypted}
        try:
            values.update({k: vault.decrypt(v, f"setting:{k}") for k, v in encrypted.items()})
        except Exception:  # noqa: BLE001 - a secret that cannot be read keeps its current value
            return
        current, replaced = self._tolerant(values)
        with self._lock:
            before = dict(self._overrides)
            self._overrides = {k: getattr(current, k) for k in values if k not in replaced}
            self._encrypted = {}
            self._current = current
            self._seen = signature
        changed = {k: self._overrides.get(k) for k in set(before) | set(self._overrides)
                   if before.get(k) != self._overrides.get(k)}  # fmt: skip
        if changed:
            self.notify(changed)

    def _tolerant(self, values: dict[str, Any]) -> tuple[Settings, set[str]]:
        """Settings from `.env` and `values`, a setting with a wrong value taking its default: the panel starts
        anyway and lists the setting (problems(), shown to administrators) instead of stopping. Also returns the
        names of the settings that took their default."""
        values = dict(values)
        replaced: set[str] = set()
        for _ in range(len(Settings.model_fields)):
            try:
                return Settings(**values), replaced
            except ValidationError as error:
                wrong = {
                    str(item["loc"][0]): str(item.get("msg") or "not valid")
                    for item in error.errors()
                    if item.get("loc") and str(item["loc"][0]) in Settings.model_fields
                }
                wrong = {name: why for name, why in wrong.items() if name not in replaced}
                if not wrong:
                    break
                for name, why in wrong.items():  # pydantic's message names the rule, never the value (a secret)
                    self._problems.setdefault(name, why[:200])
                    values[name] = Settings.model_fields[name].get_default(call_default_factory=True)
                    replaced.add(name)
        self._problems["settings"] = "The settings cannot be read together; every setting has its default."
        return Settings.model_construct(), set(Settings.model_fields)

    def _validated(self, overrides: dict[str, Any], changed: Mapping[str, Any]) -> tuple[Settings, set[str]]:
        """The settings with `overrides`, for a change of `changed`. A wrong value among the settings changed raises
        ValueError naming that setting (pydantic's message names the rule, never the value). A wrong value that was
        there already (in .env, which the panel never writes) does not block the change: that setting keeps its
        default, as when the panel started, and stays listed in problems() until it is fixed."""
        try:
            return Settings(**overrides), set()
        except ValidationError as error:
            wrong = [item for item in error.errors() if item.get("loc")]
            asked = {k for k, v in changed.items() if v is not None}
            ours = [item for item in wrong if str(item["loc"][0]) in asked]
            if ours or len(wrong) < len(error.errors()):  # one of ours, or a rule across several settings
                first = (ours or error.errors())[0]
                name = str(first["loc"][0]).upper() if first.get("loc") else "SETTINGS"
                raise ValueError(f"{name}: {first.get('msg') or 'not valid'}.") from None
            current, replaced = self._tolerant(overrides)
            if replaced & asked:
                raise ValueError("The settings cannot be read together; nothing was changed.") from None
            return current, replaced

    def problems(self) -> dict[str, str]:
        """Settings whose value was not taken at start (a wrong value in .env or settings.json), with why."""
        return dict(self._problems)

    def __getattr__(self, name: str) -> Any:
        if not name.startswith("_"):
            self._maybe_reload()
        if name in SECRET and self._encrypted:
            self._decrypt_secrets()
        return getattr(self._current, name)

    def _decrypt_secrets(self) -> None:
        from sudoo.core import vault

        with self._lock:
            if not self._encrypted:
                return
            plain = {k: vault.decrypt(v, f"setting:{k}") for k, v in self._encrypted.items()}
            self._encrypted = {}
            self._overrides.update(plain)
            self._current, _ = self._tolerant(self._overrides)

    @property
    def _file(self) -> Path:
        return self._env.manager_dir / "settings.json"

    @property
    def env(self) -> Settings:
        """The values from `.env` alone."""
        return self._env

    def overrides(self) -> dict[str, Any]:
        """The settings changed in the panel, with their values."""
        self._decrypt_secrets()
        return dict(self._overrides)

    def pending_restart(self, name: str) -> bool:
        """True when a setting that applies at restart was changed since the panel started."""
        return name in RESTART and getattr(self._current, name) != getattr(self._started, name)

    def change(self, values: Mapping[str, Any]) -> None:
        """Change settings (None removes a change). Raises ValueError, naming the setting, when a value is not
        valid or the setting can only be set in .env."""
        refused = sorted(set(values) - _CHANGEABLE)
        if refused:
            raise ValueError(f"These settings can only be changed in .env: {', '.join(refused)}.")
        self._decrypt_secrets()
        from sudoo.core import vault

        lock = os.open(self._env.manager_dir / "settings.lock", os.O_CREAT | os.O_RDWR | os.O_CLOEXEC, 0o600)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX)  # every process: the file as it is now, then the change, then the write
            if not self._frozen and self._signature() != self._seen:
                self._reload()
            with self._lock:
                overrides = {**self._overrides, **values}
                overrides = {k: v for k, v in overrides.items() if v is not None}
                self._keep_one_offered(overrides, values)
                current, replaced = self._validated(overrides, values)
                self._overrides = {k: getattr(current, k) for k in overrides if k not in replaced}
                self._current = current
                stored = {
                    k: {"encrypted": vault.encrypt(str(v), f"setting:{k}")} if k in SECRET else v
                    for k, v in self._overrides.items()
                }
                vault.write_private(self._file, json.dumps(stored, indent=1))
                self._seen = self._signature()
        finally:
            os.close(lock)  # releases the flock
        self.notify(values)  # each listener on its own: one that fails never undoes the change or stops the others

    def _keep_one_offered(self, overrides: dict[str, Any], changed: Mapping[str, Any]) -> None:
        """Refuses a change that would leave nothing for new instances. Where .env switches everything off, Odoo counts
        as on; it stays on when ERPNext is turned on, instead of going off by itself."""
        if not set(changed) & set(OFFER_SWITCHES):
            return
        if "odoo_enabled" in self._problems and "odoo_enabled" not in changed:
            overrides.setdefault("odoo_enabled", True)
        if not any(overrides.get(key, getattr(self._env, key)) for key in OFFER_SWITCHES):
            raise ValueError(NOTHING_OFFERED)

    def use(self, values: Mapping[str, Any]) -> None:
        """Take these values on top of `.env`, in memory only: the gateway service gets the panel's current values
        from the panel (instances/gateway_service.py) and has no settings.json of its own. Raises ValueError when
        a value is not valid; nothing changes then."""
        current = Settings(**dict(values))
        with self._lock:
            self._frozen = True  # from now on these values, never settings.json
            self._overrides = {k: getattr(current, k) for k in values}
            self._encrypted = {}
            self._current = current

    def notify(self, changed: Mapping[str, Any]) -> None:
        """Call the listeners as after a change (a server's agent took new values from the main panel: use())."""
        for listener in self._listeners:
            try:
                listener(dict(changed))
            except Exception as error:  # noqa: BLE001 - one listener never stops the others
                print(f"settings listener: {error!r}", flush=True)

    def on_change(self, listener: Callable[[dict[str, Any]], None]) -> None:
        """Call `listener(changed values)` after every change."""
        self._listeners.append(listener)


live = LiveSettings()
settings = cast(Settings, live)
"""The current settings. Typed as Settings: everything else in the panel reads it like a Settings object."""
