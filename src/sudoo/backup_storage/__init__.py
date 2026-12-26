"""Backup storage: copies of backups kept somewhere else, through destination plugins.

BACKUP_STORAGE names the destinations (comma-separated): "local" (built in, local.py: a folder mounted into the
panel, such as a NAS share) or a plugin of the entry-point group "sudoo.backups" installed from the marketplace (S3,
SFTP, Google Drive...), whose interface is the SDK's BackupDestination (base.py). A destination only stores, lists,
fetches and deletes files; the panel does the rest, the same way for every destination:

    put(name, path)        encrypt the backup (sealed.py; while BACKUP_STORAGE_ENCRYPT is on, the key in the vault) and
                           upload it as "<file>.sealed" (or "<file>" unencrypted), then "<stored>.sha256" with the
                           SHA-256 of what was uploaded; that SHA-256, whether the copy is encrypted, and where the
                           backup was taken (its instance id, project and branch) are recorded in the panel, for
                           checking the copy (fetch) and deciding who may use it (origin)
    copies(name)           the copies a destination holds, as backups ({"file", "instance", "kind", ...})
    fetch(name, file, to)  download a copy, check it against the SHA-256 the panel recorded and decrypt it into `to`: a
                           copy that does not match, or is not in the form it was stored in, is never written there. A
                           copy from before the panel recorded that is checked against the checksum beside it
                           (unrecorded() says so)
    verify(name, file)     the same into a temporary file, removed afterwards
    origin(name, file)     the copy as a backup: who may see, delete or restore it is decided as for a backup still
                           here (backups.belongs_to, else the project and branch it was taken in)
    delete(name, file)     remove a copy and its checksum
    test(name)             write, list, read back and delete a small file: the steps that worked
    expire(name)           remove copies older than BACKUP_STORAGE_KEEP_DAYS (0: never), never an instance's newest

Every transfer is limited to BACKUP_STORAGE_BANDWIDTH_KBPS (the destination's `bandwidth_limit`). Every failure is a
base.DestinationError, told in plain words: DestinationFull when there is no room left, DestinationUnreachable when
the destination cannot be reached.

New backups of the kinds in BACKUP_STORAGE_KINDS are copied to every destination in the background, after the backup
is complete (backups.on_created); each result, and why a copy failed, is kept (last()) and audit-logged. Nothing is
copied, tested or listed unless the plan includes off-site backups (entitlements "offsite_backups"): enforced here,
not only in the web app.

Restore from a destination (restore_from) is the usual restore: the copy is fetched and checked into BACKUPS_DIR
under its own name, operations.restore runs unchanged (it backs up the current state first; the API asks for the
same rights and confirmation as any restore), and the fetched file is removed afterwards. A copy that is not the
instance's own backup (another instance's, or an earlier deleted instance's of the same name) is only restored when
the API allowed it as such.
"""

from __future__ import annotations

import contextlib
import hashlib
import queue
import secrets
import shutil
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from sudoo.config import settings
from sudoo.core import audit, vault
from sudoo.core.jobs import Job, JobError
from sudoo.instances import backups
from sudoo.storage import storage

from . import sealed
from .base import DestinationError, DestinationFull, DestinationUnreachable, plain_error
from .local import LocalFolder

GROUP = "sudoo.backups"
COLLECTION = "backup_storage"
SEALED = ".sealed"
CHECKSUM = ".sha256"
_KEY_LABEL = "backup-storage-key"

__all__ = [
    "DestinationError",
    "DestinationFull",
    "DestinationUnreachable",
    "copies",
    "copy_now",
    "delete",
    "fetch",
    "origin",
    "put",
    "restore_from",
    "test",
    "verify",
]


# ---------------------------------------------------------------- destinations


def configured() -> list[str]:
    """The destinations BACKUP_STORAGE names."""
    return [part for part in settings.backup_storage.split(",") if part]


def available() -> list[str]:
    """Every destination this panel can use: local, and the installed plugins of the group."""
    from sudoo import plugins

    try:
        found = plugins.available(GROUP)
    except Exception:  # noqa: BLE001 - the list of plugins is only offered; the built-in one always is
        found = []
    return ["local", *sorted(set(found) - {"local"})]


def destination(name: str) -> Any:
    """The destination `name` (a BackupDestination); DestinationError when there is none of that name."""
    if name == "local":
        return LocalFolder(Path(settings.backup_storage_local_path) if settings.backup_storage_local_path else None)
    from sudoo import plugins

    try:
        return plugins.load(GROUP, name, settings)
    except Exception as error:  # noqa: BLE001 - not installed, not allowed, or failing: told in words
        raise DestinationError(f'There is no backup storage destination "{name[:40]}": {error}') from error


def label(name: str) -> str:
    try:
        return str(getattr(destination(name), "label", name))
    except DestinationError:
        return name


def entitled() -> bool:
    """Whether the plan includes off-site backups (every destination needs it)."""
    from sudoo import entitlements

    return entitlements.current().has("offsite_backups")


def _call[T](name: str, fn: Callable[[Any], T]) -> T:
    """Call fn with the destination, within the bandwidth limit; its errors become DestinationErrors."""
    found = destination(name)
    with contextlib.suppress(AttributeError):  # a destination without the attribute has no limit of its own
        found.bandwidth_limit = settings.backup_storage_bandwidth_kbps * 1024
    try:
        return fn(found)
    except Exception as error:  # noqa: BLE001 - any failure of a plugin is told in words
        raise plain_error(error, str(getattr(found, "label", name))) from error


# ---------------------------------------------------------------- the key


def key() -> bytes:
    """The key copies are encrypted with: 32 random bytes made once, kept encrypted with the vault key."""

    def ensure(found: dict[str, Any] | None) -> dict[str, Any]:
        if found and found.get("key"):
            return found
        return {"key": vault.encrypt(secrets.token_bytes(32), _KEY_LABEL), "created_at": int(time.time())}

    stored = storage().change(COLLECTION, "key", ensure) or {}
    return vault.decrypt_bytes(str(stored["key"]), _KEY_LABEL)


# ---------------------------------------------------------------- copies


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as data:
        while piece := data.read(1 << 20):
            digest.update(piece)
    return digest.hexdigest()


def _work_dir() -> tempfile.TemporaryDirectory[str]:
    settings.backups_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    return tempfile.TemporaryDirectory(dir=settings.backups_dir, prefix=".storage-")


def put(name: str, path: Path) -> dict[str, Any]:
    """Copy the backup file `path` to the destination `name`; return what was stored."""
    encrypt = settings.backup_storage_encrypt
    stored = path.name + (SEALED if encrypt else "")
    with _work_dir() as tmp:
        upload = path
        if encrypt:
            upload = Path(tmp) / stored
            with open(path, "rb") as source, open(upload, "wb") as out:
                sealed.seal(source, out, key(), path.name)
        digest = _sha256(upload)
        checksum = Path(tmp) / (stored + CHECKSUM)
        checksum.write_text(f"{digest}  {stored}\n")
        _call(name, lambda d: d.upload(upload, stored))
        _call(name, lambda d: d.upload(checksum, stored + CHECKSUM))
        size = upload.stat().st_size
    storage().put(COLLECTION, _origin_key(name, path.name), _recorded(path) | {"sha256": digest, "encrypted": encrypt})
    return {"destination": name, "file": path.name, "stored": stored, "encrypted": encrypt, "sha256": digest,
            "size": size}  # fmt: skip


def _origin_key(name: str, file: str) -> str:
    return f"origin:{name}:{file}"


def _recorded(path: Path) -> dict[str, Any]:
    """Where the backup at `path` was taken, as backups decide who may use one: the instance id, the project and
    branch (None when the backup does not say), its stage then and when it was taken."""
    scope = backups.scope(path.name)
    return {"instance_id": backups.instance_id(path.name), "scope": list(scope) if scope is not None else None,
            "stage": backups.stage(path.name), "created": path.stat().st_mtime}  # fmt: skip


def origin(name: str, file: str) -> dict[str, Any]:
    """The copy of `file` in the destination `name` as a backup, for deciding who may use it as for a backup still
    here (backups.belongs_to, else the project and branch it was taken in): {"file", "instance", "created",
    "instance_id", "scope", "stage"}. For a copy made before put() recorded this: from the backup when it is still here,
    else when it was taken (its file name) and no instance id, project or branch."""
    match = backups.FILE_RE.match(file)
    if not match:
        raise DestinationError("That is not the name of a backup.")
    found = {"file": file, "instance": match["instance"]}
    record = storage().get(COLLECTION, _origin_key(name, file))
    if record is not None:
        scope = record.get("scope")
        return found | {"created": float(record["created"]), "instance_id": record.get("instance_id") or None,
                        "scope": (str(scope[0]), str(scope[1])) if scope else None,
                        "stage": record.get("stage") or backups.stage(file)}  # fmt: skip
    taken = time.mktime(time.strptime(match["stamp"], "%Y%m%d-%H%M%S"))
    return found | {"created": taken, "instance_id": backups.instance_id(file), "scope": backups.scope(file),
                    "stage": backups.stage(file)}  # fmt: skip


def copies(name: str, instance: str | None = None) -> list[dict[str, Any]]:
    """The copies the destination holds, newest first (optionally of one instance)."""
    found: list[dict[str, Any]] = []
    for item in _call(name, lambda d: d.list("")):
        if item.name.endswith(CHECKSUM):
            continue
        file = item.name.removesuffix(SEALED)
        match = backups.FILE_RE.match(file)
        if not match or (instance and match["instance"] != instance):
            continue
        found.append(
            {
                "file": file,
                "stored": item.name,
                "instance": match["instance"],
                "db": match["db"],
                "stamp": match["stamp"],
                "kind": match["kind"] or "manual",
                "size": int(item.size),
                "created": float(item.created_at),
                "encrypted": item.name.endswith(SEALED),
            }
        )
    return sorted(found, key=lambda c: (c["stamp"], c["created"]), reverse=True)


def _stored_name(name: str, file: str) -> str:
    held = {c["stored"] for c in copies(name) if c["file"] == file}
    if not held:
        raise DestinationError(f"There is no copy of {file} in {label(name)}.")
    return file + SEALED if file + SEALED in held else file


UNRECORDED = (
    "This copy was made before the panel kept its own record of copies: it was checked only against the checksum "
    "stored beside it, not against a record of the panel."
)


def _record(name: str, file: str) -> dict[str, Any] | None:
    """What put() recorded about the copy itself ({"sha256", "encrypted", ...}); None for a copy made before that."""
    found = storage().get(COLLECTION, _origin_key(name, file))
    return found if found and found.get("sha256") else None


def unrecorded(name: str, file: str) -> str | None:
    """What to tell about a copy the panel has no checksum of its own for, or None."""
    return None if _record(name, file) else UNRECORDED


def _recorded_name(name: str, file: str, record: dict[str, Any]) -> str:
    """The name the copy was stored under. Another form of it at the destination is not what the panel stored."""
    stored = file + (SEALED if record["encrypted"] else "")
    held = {c["stored"] for c in copies(name) if c["file"] == file}
    if not held:
        raise DestinationError(f"There is no copy of {file} in {label(name)}.")
    if stored not in held:
        raise DestinationError(f"The copy of {file} in {label(name)} is not the one the panel stored: it was "
                               f"{'encrypted' if record['encrypted'] else 'not encrypted'}. It was not used.")  # fmt: skip
    return stored


def _checksum_beside(name: str, file: str, stored: str, into: Path) -> str:
    try:
        _call(name, lambda d: d.download(stored + CHECKSUM, into))
        return into.read_text(errors="replace").split()[0].lower()
    except (DestinationError, IndexError) as error:
        raise DestinationError(f"The copy of {file} has no checksum to check it against.") from error


def fetch(name: str, file: str, into: Path) -> str:
    """Download the copy of `file`, check it against its SHA-256 and decrypt it into `into`; nothing is written there
    unless it is intact and in the form it was stored in. Returns the SHA-256 of the stored copy."""
    if not backups.FILE_RE.match(file):
        raise DestinationError("That is not the name of a backup.")
    record = _record(name, file)
    stored = _recorded_name(name, file, record) if record else _stored_name(name, file)
    with _work_dir() as tmp:
        data, checksum = Path(tmp) / "copy", Path(tmp) / "checksum"
        _call(name, lambda d: d.download(stored, data))
        expected = str(record["sha256"]) if record else _checksum_beside(name, file, stored, checksum)
        if _sha256(data) != expected:
            raise DestinationError(f"The copy of {file} does not match its checksum: it was changed or damaged at "
                                   "the destination. It was not used.")  # fmt: skip
        partial = into.with_name(into.name + ".part")
        try:
            if stored.endswith(SEALED):
                with open(data, "rb") as source, open(partial, "wb") as out:
                    sealed.unseal(source, out, key(), file)
            else:
                shutil.copyfile(data, partial)
            partial.replace(into)
            return expected
        except sealed.SealError as error:
            raise DestinationError(
                f"The copy of {file} matches its checksum but cannot be decrypted: {error}"
            ) from error
        finally:
            partial.unlink(missing_ok=True)


def verify(name: str, file: str) -> dict[str, Any]:
    """Download the copy, check its checksum and that it decrypts; DestinationError when it does not. "notice" is there
    when the panel has no record of its own to check it against (UNRECORDED)."""
    with _work_dir() as tmp:
        target = Path(tmp) / file
        digest = fetch(name, file, target)
        notice = unrecorded(name, file)
        found = {"ok": True, "file": file, "size": target.stat().st_size, "sha256": digest}
        return found | ({"notice": notice} if notice else {})


def delete(name: str, file: str) -> bool:
    """Remove the copy of `file` (both forms) and its checksum; False when there was none."""
    if not backups.FILE_RE.match(file):
        raise DestinationError("That is not the name of a backup.")
    removed = False
    for stored in (file + SEALED, file):
        if _call(name, lambda d, s=stored: d.delete(s)):  # type: ignore[misc]
            removed = True
        _call(name, lambda d, s=stored: d.delete(s + CHECKSUM))  # type: ignore[misc]
    storage().delete(COLLECTION, _origin_key(name, file))
    return removed


def test(name: str) -> list[str]:
    """Write a small file, find it in the list, read it back and delete it; the steps done (DestinationError at the
    first that fails)."""
    probe = f"sudoo-test-{secrets.token_hex(6)}.txt"
    content = secrets.token_bytes(64)
    steps: list[str] = []
    with _work_dir() as tmp:
        sent, back = Path(tmp) / "sent", Path(tmp) / "back"
        sent.write_bytes(content)
        _call(name, lambda d: d.upload(sent, probe))
        steps.append("write")
        if not any(item.name == probe for item in _call(name, lambda d: d.list("sudoo-test-"))):
            raise DestinationError(f"{label(name)} took the test file but does not list it.")
        steps.append("list")
        _call(name, lambda d: d.download(probe, back))
        if back.read_bytes() != content:
            raise DestinationError(f"{label(name)} gave back another file than the test file it was sent.")
        steps.append("read")
        _call(name, lambda d: d.delete(probe))
        steps.append("delete")
    return steps


def expire(name: str, now: float | None = None) -> list[str]:
    """Delete the copies older than BACKUP_STORAGE_KEEP_DAYS, except the newest of each instance; return their files."""
    if settings.backup_storage_keep_days <= 0:
        return []
    cutoff = (time.time() if now is None else now) - settings.backup_storage_keep_days * 86400
    newest: set[str] = set()
    removed: list[str] = []
    for copy in copies(name):  # newest first
        if copy["instance"] not in newest:
            newest.add(copy["instance"])
            continue
        if copy["created"] < cutoff and delete(name, copy["file"]):
            removed.append(copy["file"])
            audit.record("system", "", "backup copy expired", detail=f"{name}: {copy['file']}"[:300])
    return removed


# ---------------------------------------------------------------- copying new backups


def reason(error: DestinationError) -> str:
    if isinstance(error, DestinationFull):
        return "full"
    if isinstance(error, DestinationUnreachable):
        return "unreachable"
    return "error"


def last(name: str) -> dict[str, Any] | None:
    """The last copy made to the destination: {"at", "ok", "file", "instance", "error", "reason"}."""
    return storage().get(COLLECTION, f"last:{name}")


def kinds() -> list[str]:
    return [part for part in settings.backup_storage_kinds.split(",") if part]


def copy_now(instance: str, kind: str, paths: list[Path]) -> list[dict[str, Any]]:
    """Copy new backup files of `instance` to every destination, when their kind is one that is copied and the plan
    includes off-site backups; record and audit-log each result."""
    if not configured() or kind not in kinds() or not entitled():
        return []
    done: list[dict[str, Any]] = []
    for name in configured():
        for path in paths:
            result: dict[str, Any] = {"destination": name, "file": path.name, "instance": instance, "at": time.time()}
            try:
                put(name, path)
                result |= {"ok": True, "error": None, "reason": None}
                audit.record("system", "", "backup copied", instance=instance, detail=f"{name}: {path.name}")
            except DestinationError as error:
                result |= {"ok": False, "error": str(error)[:300], "reason": reason(error)}
                audit.record("system", "", "backup copy failed", ok=False, instance=instance,
                             detail=f"{name}: {path.name}: {error}"[:300])  # fmt: skip
            storage().put(COLLECTION, f"last:{name}", result)
            done.append(result)
        with contextlib.suppress(DestinationError):  # told at the next copy or test
            expire(name)
    return done


_QUEUE: queue.Queue[tuple[str, str, list[Path]]] = queue.Queue()


def _queued(instance: str, kind: str, paths: list[Path]) -> None:
    if configured() and kind in kinds():
        _QUEUE.put((instance, kind, list(paths)))


def _copy_forever() -> None:
    while True:
        instance, kind, paths = _QUEUE.get()
        try:
            copy_now(instance, kind, [p for p in paths if p.exists()])
        except Exception as error:  # noqa: BLE001 - a copy never stops the copies that follow
            audit.record("system", "", "backup copy failed", ok=False, instance=instance, detail=repr(error)[:300])


def start() -> None:
    """Copy every new backup in the background (called once by background.start)."""
    backups.on_created(_queued)
    threading.Thread(target=_copy_forever, name="backup-storage", daemon=True).start()


# ---------------------------------------------------------------- restoring


def restore_from(job: Job, name: str, destination_name: str, file: str, foreign: bool = False) -> None:
    """Restore the copy of `file` kept in the destination into instance `name`: fetched and checked first, then the
    usual restore (operations.restore), the fetched file removed afterwards. A backup still in BACKUPS_DIR is used
    as it is. Unless `foreign` (the API allowed it as another instance's copy), the backup must be the instance's own
    (backups.belongs_to, judged by the fetched backup itself)."""
    from sudoo.instances import operations

    if not backups.FILE_RE.match(file):
        raise JobError("That is not the name of a backup.")
    fetched = False
    if backups.path_of(file) is None:
        job.step(f"Fetching {file} from {label(destination_name)}")
        try:
            fetch(destination_name, file, settings.backups_dir / file)
        except DestinationError as error:
            raise JobError(str(error)) from error
        fetched = True
        job.write("The copy matches its checksum and was decrypted.\n")
        if notice := unrecorded(destination_name, file):
            job.note(notice, "warning")
    if not foreign:
        here = next((b for b in backups.all_backups() if b["file"] == file), None)
        taken = {**here, "created": origin(destination_name, file)["created"]} if fetched and here else here
        if taken is None or not backups.belongs_to(name, taken):
            if fetched:
                (settings.backups_dir / file).unlink(missing_ok=True)
            raise JobError("There is no such copy.")
    try:
        operations.restore(job, name, file)
    finally:
        if fetched:
            (settings.backups_dir / file).unlink(missing_ok=True)
