"""Connect to a branch's build on Odoo.sh over SSH and pull its database and filestore (Task 109, steps 2 and 3).

Off by default (ODOOSH_SSH_ENABLED). The panel keeps one key pair per project (the private key encrypted in the vault,
never shown; the public key is shown so the person adds it under their own Odoo.sh profile). Each branch has the SSH
address the person pastes from Odoo.sh. It asks for and stores no Odoo.sh login, token or password.

What runs on the build is a fixed list of ordinary commands (COMMANDS), the same a developer types: psql to read the
database name and Odoo's version, pg_dump (plain SQL, no owner) and tar of the filestore, streamed over the SSH channel.
Nothing is written to, installed on or left on the build, and nothing here hides or changes anything there. The host
key is pinned the first time and checked strictly afterwards; BatchMode, no agent, no forwarding of any kind.

A pull makes an Odoo backup zip (dump.sql, filestore/, manifest.json) and stores it as an upload of the panel's import
(instances/imports.py), which the guided move or Import database then takes as any uploaded file. Limits (size, time,
retries, pause between pulls) are settings. Pushing back to Odoo.sh is not built here.
"""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
import threading
import time
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from sudoo import projects
from sudoo.config import settings
from sudoo.core import audit, vault
from sudoo.instances import imports
from sudoo.storage import storage

COLLECTION = "odoosh_ssh"
ADDRESS_RE = re.compile(
    r"^(?:ssh )?([0-9]{1,12})@([a-z0-9][a-z0-9-]{0,100}(?:\.[a-z0-9][a-z0-9-]{0,100}){1,6}\.odoo\.com)$"
)
"""What Odoo.sh shows: <build number>@<project>-<branch>-<build number>.dev.odoo.com (a leading "ssh " is allowed)."""
DB_RE = re.compile(r"^[A-Za-z0-9_.-]{1,63}$")
PATH_RE = re.compile(r"^[~A-Za-z0-9_./-]{1,100}$")
FINGERPRINT_RE = re.compile(r"^[A-Za-z0-9+/=:]{10,100}$")

COMMANDS = {
    "database": "psql -At -c 'SELECT current_database()'",
    "version": "psql -At -c \"SELECT latest_version FROM ir_module_module WHERE name = 'base'\"",
    "dump": "pg_dump --no-owner",
    "filestore": "tar -C {filestore} -cf - {database}",
}
"""The only commands the panel runs on a build. `{filestore}` and `{database}` are checked values, never user text."""


class SshError(Exception):
    """The step cannot be done: (sentence for people, HTTP status)."""

    def __init__(self, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def command_list() -> list[str]:
    """The commands as the person sees them on the screen."""
    return [
        COMMANDS[name].format(filestore=settings.odoosh_ssh_filestore_path, database="<database>") for name in COMMANDS
    ]


# ---------------------------------------------------------------- stored state


def _blank() -> dict[str, Any]:
    return {"key": None, "public": None, "notice": False, "branches": {}}


def state(project_id: str) -> dict[str, Any]:
    found = storage().get(COLLECTION, project_id)
    return {**_blank(), **(found or {})}


def _change(project_id: str, fn: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    def apply(found: dict[str, Any] | None) -> dict[str, Any]:
        doc = {**_blank(), **(found or {})}
        doc["branches"] = {k: dict(v) for k, v in doc["branches"].items()}
        fn(doc)
        return doc

    storage().change(COLLECTION, project_id, apply)
    return state(project_id)


def _label(project_id: str) -> str:
    return f"odoosh-ssh:{project_id}"


def enabled() -> bool:
    return bool(settings.odoosh_ssh_enabled)


def _require_enabled() -> None:
    if not enabled():
        raise SshError("Moving over SSH is off. An administrator turns it on in Settings (ODOOSH_SSH_ENABLED).", 403)


def public_view(project_id: str) -> dict[str, Any]:
    """What the screen shows: never the private key."""
    doc = state(project_id)
    return {
        "enabled": enabled(),
        "notice_accepted": bool(doc["notice"]),
        "public_key": doc["public"],
        "panel_ip": settings.odoosh_ssh_panel_ip or None,
        "commands": command_list(),
        "branches": {
            name: {"address": item.get("address"), "fingerprint": item.get("fingerprint"), "tested": item.get("tested")}
            for name, item in sorted(doc["branches"].items())
        },
    }


def accept_notice(project_id: str, user: str) -> dict[str, Any]:
    _require_enabled()
    result = _change(project_id, lambda doc: doc.update(notice=True))
    audit.record(user, None, "odoo.sh ssh: notice accepted", detail=project_id)
    return result


def make_key(project_id: str, user: str) -> dict[str, Any]:
    """The project's key pair, made once. The private half is stored encrypted and is never returned."""
    _require_enabled()
    if state(project_id)["key"]:
        return state(project_id)
    private = Ed25519PrivateKey.generate()
    pem = private.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH, serialization.NoEncryption()
    ).decode()
    public = (
        private.public_key().public_bytes(serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH).decode()
        + f" {project_id}"
    )

    def put(doc: dict[str, Any]) -> None:
        if not doc["key"]:  # two requests: the first key wins
            doc.update(key=vault.encrypt(pem, _label(project_id)), public=public)

    result = _change(project_id, put)
    audit.record(user, None, "odoo.sh ssh: key made", detail=project_id)
    return result


def set_address(project_id: str, branch: str, address: str, user: str) -> dict[str, Any]:
    """The branch's SSH address as pasted. A new address (a rebuild gives a new one) forgets the pinned host key."""
    _require_enabled()
    found = ADDRESS_RE.match((address or "").strip())
    if not found:
        raise SshError(
            "That is not an Odoo.sh SSH address. It looks like 1234567@project-branch-1234567.dev.odoo.com.", 400
        )
    cleaned = f"{found.group(1)}@{found.group(2)}"

    def put(doc: dict[str, Any]) -> None:
        old = doc["branches"].get(branch) or {}
        if old.get("address") != cleaned:
            doc["branches"][branch] = {"address": cleaned}

    result = _change(project_id, put)
    audit.record(user, None, "odoo.sh ssh: address set", detail=f"{project_id}, {branch}")
    return result


def remove_address(project_id: str, branch: str, user: str) -> dict[str, Any]:
    result = _change(project_id, lambda doc: doc["branches"].pop(branch, None) and None)
    audit.record(user, None, "odoo.sh ssh: address removed", detail=f"{project_id}, {branch}")
    return result


# ---------------------------------------------------------------- running a command


@dataclass
class Target:
    address: str
    key_pem: str
    known_hosts: str  # "" until the host key is pinned


@dataclass
class Result:
    code: int
    stderr: str
    known_hosts: str


class LimitExceeded(Exception):
    pass


class Runner:
    """Runs one fixed command on a build and streams its output into `sink`. The real one is OpenSSH. `options`: extra
    ssh -o options (the container test of tests/docker/odoosh_ssh points the address at a local container with
    HostName and Port); the panel itself never sets any."""

    def __init__(self, options: tuple[str, ...] = ()) -> None:
        self.options = options

    def run(self, target: Target, command: str, sink: BinaryIO, deadline: float, max_bytes: int) -> Result:
        with tempfile.TemporaryDirectory(prefix="sudoo-ssh-") as folder:
            root = Path(folder)
            os.chmod(root, 0o700)
            key, hosts = root / "key", root / "known_hosts"
            key.write_text(target.key_pem if target.key_pem.endswith("\n") else target.key_pem + "\n")
            os.chmod(key, stat.S_IRUSR | stat.S_IWUSR)
            hosts.write_text(target.known_hosts)
            pinned = bool(target.known_hosts.strip())
            argv = [
                "ssh", "-T", "-i", str(key), "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes",
                "-o", f"StrictHostKeyChecking={'yes' if pinned else 'accept-new'}", "-o", f"UserKnownHostsFile={hosts}",
                "-o", "GlobalKnownHostsFile=/dev/null", "-o", "ForwardAgent=no", "-o", "ClearAllForwardings=yes",
                "-o", "ForwardX11=no", "-o", "PermitLocalCommand=no", "-o", "ServerAliveInterval=15",
                "-o", f"ConnectTimeout={int(settings.odoosh_ssh_connect_timeout_seconds)}",
                *[part for option in self.options for part in ("-o", option)],
                "--", target.address, command,
            ]  # fmt: skip
            proc = subprocess.Popen(
                argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL
            )  # noqa: S603
            assert proc.stdout is not None and proc.stderr is not None
            errors: list[bytes] = []
            reader = threading.Thread(target=lambda: errors.append(proc.stderr.read(20000)), daemon=True)  # type: ignore[union-attr]
            reader.start()
            total = 0
            try:
                while True:
                    if time.time() > deadline:
                        raise LimitExceeded("The time limit for this move ran out.")
                    block = proc.stdout.read(1024 * 256)
                    if not block:
                        break
                    total += len(block)
                    if total > max_bytes:
                        raise LimitExceeded("The data is larger than the limit set for this move.")
                    sink.write(block)
            except LimitExceeded:
                proc.kill()
                raise
            finally:
                if proc.poll() is None:
                    proc.kill()
            code = proc.wait()
            reader.join(2)
            return Result(code, b"".join(errors).decode("utf-8", "replace")[-600:], hosts.read_text())


def _pinned_fingerprint(known_hosts: str) -> str | None:
    """The SHA256 fingerprint of the pinned host key, for the screen."""
    if not known_hosts.strip():
        return None
    with tempfile.TemporaryDirectory(prefix="sudoo-ssh-") as folder:
        path = Path(folder) / "known_hosts"
        path.write_text(known_hosts)
        done = subprocess.run(
            ["ssh-keygen", "-l", "-f", str(path)], capture_output=True, text=True, timeout=20
        )  # noqa: S603, S607
    found = re.search(r"SHA256:[A-Za-z0-9+/=]+", done.stdout)
    return found.group(0) if found else None


def _refusal(result: Result) -> str:
    """A plain sentence for a failed run, without guessing the cause."""
    if result.code == 255:
        return (
            "The connection was refused or timed out. That can mean the panel's address is not allowed yet in "
            "Odoo.sh, the build was rebuilt (paste its new address), the key is not in your Odoo.sh profile, or an "
            "idle limit. Check those and test again."
        )
    return f"The command on the build stopped with code {result.code}."


def _target(project_id: str, branch: str) -> tuple[Target, dict[str, Any]]:
    doc = state(project_id)
    item = doc["branches"].get(branch)
    if not doc["notice"]:
        raise SshError("Read and accept the notice first.", 409)
    if not doc["key"]:
        raise SshError("Make the project's key first and add it in Odoo.sh.", 409)
    if not item or not item.get("address"):
        raise SshError("Paste the SSH address of this branch first.", 409)
    return Target(item["address"], vault.decrypt(doc["key"], _label(project_id)), item.get("known_hosts", "")), item


def _store_host(project_id: str, branch: str, result: Result) -> None:
    if not result.known_hosts.strip():
        return

    def put(doc: dict[str, Any]) -> None:
        item = doc["branches"].get(branch)
        if item is not None and not item.get("known_hosts"):
            item["known_hosts"] = result.known_hosts
            item["fingerprint"] = _pinned_fingerprint(result.known_hosts)

    _change(project_id, put)


def _text(runner: Runner, target: Target, command: str, deadline: float) -> tuple[Result, str]:
    sink = io.BytesIO()
    result = runner.run(target, command, sink, deadline, 64 * 1024)
    return result, sink.getvalue().decode("utf-8", "replace").strip()


def test_connection(project_id: str, branch: str, user: str, runner: Runner | None = None) -> dict[str, Any]:
    """Run the two read-only commands: the database name and Odoo's version. Pins the host key the first time."""
    _require_enabled()
    runner = runner or Runner()
    target, _item = _target(project_id, branch)
    deadline = time.time() + int(settings.odoosh_ssh_connect_timeout_seconds) * 3
    answer: dict[str, Any] = {"ok": False}
    try:
        result, database = _text(runner, target, COMMANDS["database"], deadline)
        _store_host(project_id, branch, result)
        if result.code != 0 or not DB_RE.match(database):
            answer["detail"] = _refusal(result)
        else:
            more, version = _text(runner, Target(target.address, target.key_pem, result.known_hosts or target.known_hosts),
                                  COMMANDS["version"], deadline)  # fmt: skip
            answer = {"ok": True, "database": database, "version": version if more.code == 0 else None}
    except LimitExceeded as problem:
        answer["detail"] = str(problem)
    fresh = state(project_id)["branches"].get(branch) or {}
    answer["fingerprint"] = fresh.get("fingerprint")
    if answer["ok"]:
        _change(project_id, lambda doc: doc["branches"].get(branch, {}).update(tested=round(time.time())))
    audit.record(user, None, "odoo.sh ssh: connection tested", ok=bool(answer["ok"]), detail=f"{project_id}, {branch}")
    return answer


# ---------------------------------------------------------------- pull

_LAST: dict[str, float] = {}
_LAST_LOCK = threading.Lock()


def _retrying(
    runner: Runner,
    target: Target,
    command: str,
    path: Path,
    deadline: float,
    max_bytes: int,
    progress: Callable[[str], None],
) -> Result:
    """One streamed command into a file; a dropped connection (ssh's code 255) starts it again, a few times."""
    last: Result | None = None
    for attempt in range(int(settings.odoosh_ssh_retries) + 1):
        if attempt:
            progress(f"The connection dropped. Trying again ({attempt} of {settings.odoosh_ssh_retries}).")
            time.sleep(min(float(settings.odoosh_ssh_retry_pause_seconds), max(0.0, deadline - time.time())))
        with open(path, "wb") as sink:
            last = runner.run(target, command, sink, deadline, max_bytes)
        if last.code != 255:
            return last
    assert last is not None
    return last


def _safe(name: str) -> str | None:
    parts = [p for p in name.split("/") if p not in ("", ".")]
    if not parts or any(p == ".." or "\\" in p or "\x00" in p for p in parts):
        return None
    return "/".join(parts)


def _filestore_into(zf: zipfile.ZipFile, tar_path: Path, database: str, budget: int) -> int:
    """Copy the regular files of the filestore's tar into the zip as filestore/..., refusing unsafe names."""
    count = 0
    total = 0
    with tarfile.open(tar_path, mode="r|") as archive:
        for member in archive:
            if not member.isreg():
                continue  # links and special files are never copied
            clean = _safe(member.name)
            if clean is None:
                continue
            head, _, rest = clean.partition("/")
            if head != database or not rest:
                continue
            total += member.size
            if total > budget:
                raise SshError("The filestore is larger than the limit set for this move.", 413)
            source = archive.extractfile(member)
            if source is None:
                continue
            with zf.open(
                zipfile.ZipInfo(f"filestore/{rest}", time.gmtime(max(member.mtime, 315532800))[:6]), "w"
            ) as out:
                shutil.copyfileobj(source, out, 1024 * 1024)
            count += 1
    return count


def pull(
    project_id: str,
    branch: str,
    holder: str,
    user: str,
    runner: Runner | None = None,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Pull one branch's database and filestore into an upload of the panel's import held by `holder` (an instance, or
    the move's holder name), started by `user`. Returns the upload (imports.public). Nothing is kept on the build."""
    _require_enabled()
    say = progress or (lambda _line: None)
    runner = runner or Runner()
    target, _item = _target(project_id, branch)
    pause = float(settings.odoosh_ssh_min_seconds_between_pulls)
    with _LAST_LOCK:
        wait = _LAST.get(project_id, 0.0) + pause - time.time()
        if wait > 0:
            raise SshError(
                f"Wait {int(wait) + 1} seconds before the next pull. This pause protects the Odoo.sh build.", 429
            )
        _LAST[project_id] = time.time()
    deadline = time.time() + float(settings.odoosh_ssh_timeout_minutes) * 60
    budget = int(float(settings.odoosh_ssh_max_gb) * 2**30)
    audit.record(user, None, "odoo.sh ssh: pull started", detail=f"{project_id}, {branch}")
    ok = False
    work = Path(tempfile.mkdtemp(prefix="sudoo-pull-"))
    try:
        os.chmod(work, 0o700)
        try:
            say("Reading the database name and the version")
            _result, database = _text(runner, target, COMMANDS["database"], deadline)
            if _result.code != 0 or not DB_RE.match(database):
                raise SshError(_refusal(_result))
            _store_host(project_id, branch, _result)
            target = Target(target.address, target.key_pem, _result.known_hosts or target.known_hosts)
            _result, version = _text(runner, target, COMMANDS["version"], deadline)
            version = version if _result.code == 0 and re.fullmatch(r"[0-9][0-9A-Za-z.]{0,30}", version) else ""
            if not PATH_RE.match(settings.odoosh_ssh_filestore_path):
                raise SshError("The filestore path in the settings is not valid.", 400)
            dump_path, tar_path = work / "dump.sql", work / "filestore.tar"
            say("Taking the database dump")
            done = _retrying(runner, target, COMMANDS["dump"], dump_path, deadline, budget, say)
            if done.code != 0 or dump_path.stat().st_size == 0:
                raise SshError(_refusal(done))
            say("Taking the filestore")
            command = COMMANDS["filestore"].format(filestore=settings.odoosh_ssh_filestore_path, database=database)
            done = _retrying(
                runner, target, command, tar_path, deadline, max(0, budget - dump_path.stat().st_size), say
            )
            if done.code != 0:
                raise SshError(_refusal(done))
        except LimitExceeded as problem:
            raise SshError(str(problem), 413) from problem
        say("Making the backup file")
        zip_path = work / "backup.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
            zf.write(dump_path, "dump.sql")
            files = _filestore_into(zf, tar_path, database, budget)
            zf.writestr(
                "manifest.json",
                json.dumps(
                    {
                        "db_name": database,
                        "version": version or "version not stated",
                        "date": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()),
                        "filestore_files": files,
                    }
                ),
            )
        size = zip_path.stat().st_size
        try:
            meta = imports.start(holder, user, f"{database}.zip", size)
        except imports.ImportProblem as problem:
            raise SshError(str(problem), 413) from problem
        say("Storing it as an upload")
        with open(zip_path, "rb") as source:
            offset = 0
            while chunk := source.read(imports.CHUNK_SIZE):
                meta = imports.append(meta, offset, chunk)
                offset += len(chunk)
        ok = True
        return imports.public(meta)
    finally:
        shutil.rmtree(work, ignore_errors=True)
        audit.record(user, None, "odoo.sh ssh: pull finished", ok=ok, detail=f"{project_id}, {branch}")


def forget(project_id: str) -> None:
    """Remove a project's SSH state (its key and addresses)."""
    storage().delete(COLLECTION, project_id)


def known(project_id: str) -> bool:
    return projects.get(project_id) is not None


# ---------------------------------------------------------------- a pull in the background

PULLS = "odoosh_ssh_pulls"
_LINES_MAX = 40


def pull_status(project_id: str, branch: str) -> dict[str, Any] | None:
    return storage().get(PULLS, f"{project_id}/{branch}")


def start_pull(project_id: str, branch: str, holder: str, user: str, runner: Runner | None = None) -> dict[str, Any]:
    """Start a pull in the background (one at a time per branch) and return its status; the screen reads pull_status."""
    _require_enabled()
    _target(project_id, branch)  # the notice, the key and the address, before anything starts
    key = f"{project_id}/{branch}"

    def claim(found: dict[str, Any] | None) -> dict[str, Any]:
        if found and found.get("state") == "running" and time.time() - float(found.get("touched", 0)) < 3600:
            raise SshError("A pull of this branch is running already.", 409)
        return {"state": "running", "lines": [], "upload": None, "error": None, "user": user, "touched": time.time()}

    storage().change(PULLS, key, claim)

    def note(line: str) -> None:
        def add(found: dict[str, Any] | None) -> dict[str, Any]:
            doc = dict(found or {})
            doc["lines"] = [*doc.get("lines", []), line][-_LINES_MAX:]
            doc["touched"] = time.time()
            return doc

        storage().change(PULLS, key, add)

    def work() -> None:
        try:
            upload = pull(project_id, branch, holder, user, runner, note)
            final: dict[str, Any] = {"state": "done", "upload": upload, "error": None}
        except SshError as problem:
            final = {"state": "failed", "upload": None, "error": problem.message}
        except Exception:  # noqa: BLE001 - the status says it failed; the details are in the server log
            final = {"state": "failed", "upload": None, "error": "The pull failed. See the server log."}
        storage().change(PULLS, key, lambda found: {**(found or {}), **final, "touched": time.time()})

    threading.Thread(target=work, name=f"odoosh-ssh-{project_id}", daemon=True).start()
    return pull_status(project_id, branch) or {}
