"""The containers code checks run in: the exact docker arguments, refused before anything starts when a setup is not
the one below (CheckRefused).

Every check runs in a fresh container of the checks image (catalogue.py), removed when it ends:

    no network (--network none), no Docker socket, a read-only root, every capability dropped, no-new-privileges,
    the unprivileged user 65534, CPU, memory (no swap), process and scratch limits (CHECKS_CPUS, CHECKS_MEMORY_MB,
    CHECKS_PIDS, CHECKS_TMP_MB), a noexec /tmp as the only writable folder, and only two folders of the host: a
    read-only copy of the branch's code (/code) and read-only inputs the panel wrote (/input: Odoo's module names).
    No variable of the panel's environment reaches it: only HOME (and PRE_COMMIT_HOME for the repository's own
    checks) are set. No panel secret, token, vault key or other instance's data is in any folder it gets.

Folders must be inside the checks work folder (Workspace.base, <ODOO_ROOT>/checks) and carry no character a mount
could misread. The repository's own checks read their hooks from a Docker volume of the project, mounted read-only;
only a separate fetch step, which never gets the branch's code (only its .pre-commit-config.yaml), may write it, with
a network when CHECKS_FETCH_NETWORK allows it.

The Odoo tests run in the instance's own Odoo image (as its unprivileged odoo user, the same limits, no capability)
against a throwaway PostgreSQL container, both on an internal network made for that run only (no way out, no other
container on it); the database lives in memory and everything is removed when the run ends (cleanup_args).

The functions are pure: the tests assert the exact arguments. checks/runner.py runs them.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from sudoo.config import settings
from sudoo.instances import odoo as instance_odoo

USER = "65534:65534"
CODE = "/code"
INPUT = "/input"
CONFIG = "/config"
CACHE = "/cache"
ODOO_ADDONS = "/mnt/checked-addons"
RUN_RE = re.compile(r"^[a-z0-9]{6,32}$")
STEP_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,60}$")
VOLUME_RE = re.compile(r"^sudoo-checks-hooks-[a-z0-9-]{1,60}$")
IMAGE_RE = re.compile(r"^[a-z0-9][a-z0-9._/:@-]{0,199}$")
ALLOWED_ENV = frozenset({"PRE_COMMIT_HOME", "XDG_CACHE_HOME"})
BAD_MOUNT = (",", ":", "\n", "\x00", " ", "=")
LABEL = "sh.sudoo.checks"
FETCH_SCRIPT = (
    "set -eu; mkdir -p /tmp/r && cd /tmp/r && git init -q && cp /config/.pre-commit-config.yaml . "
    "&& pre-commit install-hooks"
)


class CheckRefused(Exception):
    """The setup of a check is not allowed; nothing was started."""


@dataclass(frozen=True)
class Workspace:
    """The host folders of one run: `code` (the copy of the branch), `inputs` (what the panel wrote for the checks)
    and `config` (the repository's .pre-commit-config.yaml alone), all inside `base`."""

    base: str
    code: str
    inputs: str
    config: str = ""

    def validate(self, *folders: str) -> None:
        base = Path(self.base).resolve()
        if not self.base or base == Path("/") or len(base.parts) < 3:
            raise CheckRefused("The checks work folder is not a folder of the panel.")
        for folder in folders:
            if not folder or any(c in folder for c in BAD_MOUNT):
                raise CheckRefused("A folder of the check has a character a mount cannot carry.")
            real = Path(folder).resolve()
            if real == base or base not in real.parents:
                raise CheckRefused("A folder of the check is not inside the checks work folder.")


def _name(run_id: str, step: str) -> str:
    if not RUN_RE.match(run_id or "") or not STEP_RE.match(step or ""):
        raise CheckRefused("The run or step cannot name a container.")
    return f"sudoo-check-{run_id}-{step}"


def network_name(run_id: str) -> str:
    if not RUN_RE.match(run_id or ""):
        raise CheckRefused("The run cannot name a network.")
    return f"sudoo-checks-{run_id}"


def _image(image: str) -> str:
    if not image or not IMAGE_RE.match(image):
        raise CheckRefused("No valid checks image.")
    return image


def _argv(argv: Sequence[str]) -> list[str]:
    if not isinstance(argv, (list, tuple)) or not argv or not all(isinstance(a, str) for a in argv):
        raise CheckRefused("A check's command is a list of texts.")
    if any("\x00" in a for a in argv):
        raise CheckRefused("A check's command has a control character.")
    return list(argv)


def _env(env: Mapping[str, str] | None) -> list[str]:
    found = ["--env", "HOME=/tmp"]
    for key, value in (env or {}).items():
        if key not in ALLOWED_ENV or any(ord(c) < 32 for c in value):
            raise CheckRefused(f"The variable {key[:40]} is not given to checks.")
        found += ["--env", f"{key}={value}"]
    return found


def _limits(memory_mb: int | None = None) -> list[str]:
    memory = f"{memory_mb or settings.checks_memory_mb}m"
    return [
        "--memory", memory, "--memory-swap", memory,
        "--cpus", str(settings.checks_cpus),
        "--pids-limit", str(settings.checks_pids),
    ]  # fmt: skip


def _hardened() -> list[str]:
    return ["--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges"]


def _tmp() -> list[str]:
    return ["--tmpfs", f"/tmp:rw,noexec,nosuid,nodev,size={settings.checks_tmp_mb}m"]


def _volume(cache: str) -> str:
    if not VOLUME_RE.match(cache or ""):
        raise CheckRefused("The hooks cache is not a volume of the checks.")
    return cache


def run_args(
    run_id: str,
    step: str,
    image: str,
    argv: Sequence[str],
    workspace: Workspace,
    *,
    env: Mapping[str, str] | None = None,
    cache: str | None = None,
) -> list[str]:
    """`docker run` of one check: `argv` in `image`, from the read-only copy of the code (see the module's text)."""
    name = _name(run_id, step)
    workspace.validate(workspace.code, workspace.inputs)
    mounts = [
        "--mount", f"type=bind,source={workspace.code},target={CODE},readonly",
        "--mount", f"type=bind,source={workspace.inputs},target={INPUT},readonly",
    ]  # fmt: skip
    if cache is not None:
        mounts += ["--mount", f"type=volume,source={_volume(cache)},target={CACHE},readonly"]
    return [
        "docker", "run", "--rm", "--init",
        "--name", name,
        "--network", "none",
        *_hardened(),
        "--user", USER,
        *_limits(),
        *_tmp(),
        *mounts,
        *_env(env),
        "--workdir", CODE,
        "--label", f"{LABEL}={run_id}",
        _image(image), *_argv(argv),
    ]  # fmt: skip


def fetch_args(run_id: str, image: str, workspace: Workspace, cache: str) -> list[str]:
    """`docker run` that downloads the repository's hooks into the project's cache volume: the configuration file
    only, never the code; the one step that may have a network (CHECKS_FETCH_NETWORK)."""
    name = _name(run_id, "fetch")
    workspace.validate(workspace.config)
    return [
        "docker", "run", "--rm", "--init",
        "--name", name,
        "--network", "bridge",
        *_hardened(),
        "--user", USER,
        *_limits(),
        "--tmpfs", f"/tmp:rw,nosuid,nodev,size={settings.checks_tmp_mb}m",
        "--mount", f"type=bind,source={workspace.config},target={CONFIG},readonly",
        "--mount", f"type=volume,source={_volume(cache)},target={CACHE}",
        *_env({"PRE_COMMIT_HOME": CACHE}),
        "--workdir", "/tmp",
        "--label", f"{LABEL}={run_id}",
        _image(image), "sh", "-c", FETCH_SCRIPT,
    ]  # fmt: skip


def network_args(run_id: str) -> list[str]:
    """The run's own internal network (no way out; only its database and its Odoo are on it)."""
    return ["docker", "network", "create", "--internal", "--label", f"{LABEL}={run_id}", network_name(run_id)]


def db_args(run_id: str, image: str) -> list[str]:
    """The throwaway PostgreSQL of the Odoo tests: on the run's network only, its data in memory, the capabilities
    PostgreSQL's image needs to start (as an instance's database has) and nothing else. Trust authentication: only
    the run's Odoo can reach it, so there is no password to keep."""
    return [
        "docker", "run", "--detach", "--rm", "--init",
        "--name", _name(run_id, "db"),
        "--network", network_name(run_id), "--network-alias", "db",
        *_hardened(),
        *[arg for cap in instance_odoo.DB_CAPABILITIES for arg in ("--cap-add", cap)],
        *_limits(),
        "--tmpfs", f"/var/lib/postgresql/data:rw,nosuid,nodev,size={settings.checks_memory_mb}m",
        "--tmpfs", "/var/run/postgresql:rw,nosuid,nodev",
        "--tmpfs", "/tmp:rw,noexec,nosuid,nodev",
        "--env", "POSTGRES_USER=odoo", "--env", "POSTGRES_DB=postgres", "--env", "POSTGRES_HOST_AUTH_METHOD=trust",
        "--label", f"{LABEL}={run_id}",
        _image(image),
    ]  # fmt: skip


def _enterprise(folder: str | None) -> list[str]:
    if folder is None:
        return []
    path = Path(folder)
    if not path.is_absolute() or path == Path("/") or any(c in folder for c in BAD_MOUNT) or not path.is_dir():
        raise CheckRefused("The Enterprise folder is not a plain folder of this server.")
    return ["--mount", f"type=bind,source={folder},target={instance_odoo.ENTERPRISE_ADDONS_MOUNT},readonly"]


def odoo_args(run_id: str, image: str, workspace: Workspace, enterprise: str | None, odoo: Sequence[str]) -> list[str]:
    """`docker run` of the Odoo tests: `odoo <odoo>` in the instance's image on the run's network, the code (and the
    Enterprise add-ons) read-only, Odoo's files in memory."""
    workspace.validate(workspace.code)
    return [
        "docker", "run", "--rm", "--init",
        "--name", _name(run_id, "odoo"),
        "--network", network_name(run_id),
        *_hardened(),
        "--user", "odoo",
        *_limits(),
        "--tmpfs", f"/var/lib/odoo:rw,nosuid,nodev,size={settings.checks_tmp_mb}m,mode=1777",
        *_tmp(),
        "--mount", f"type=bind,source={workspace.code},target={ODOO_ADDONS},readonly",
        *_enterprise(enterprise),
        *_env(None),
        "--label", f"{LABEL}={run_id}",
        _image(image), "odoo", *_argv(odoo),
    ]  # fmt: skip


def cleanup_args(run_id: str) -> list[list[str]]:
    """What removes a run's Odoo, database and network, whatever happened (missing ones are fine)."""
    return [
        ["docker", "rm", "--force", _name(run_id, "odoo"), _name(run_id, "db")],
        ["docker", "network", "rm", network_name(run_id)],
    ]
