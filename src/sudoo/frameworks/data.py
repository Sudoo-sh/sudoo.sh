"""A backup made of several files, whatever the framework (Framework.backup).

The framework names the files and which of them hold secrets. The others go into one archive, which people download and
which is copied to other storage. The secret ones never do: they are kept apart on the panel's server, encrypted, and
only a restore by the panel reads them.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import zipfile
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sudoo.core import vault

from .update import Step

MANIFEST = "manifest.json"  # the name instances/backups.py reads whose backup it is from
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
_CHUNK = 1024 * 1024


class BackupError(ValueError):
    """The backup is not complete, or is not what its manifest says."""


@dataclass(frozen=True, slots=True)
class BackupFile:
    name: str  # in the archive
    path: str  # in the service that writes it
    secret: bool = False  # it holds a password or a key: never in the archive

    def __post_init__(self) -> None:
        if not _NAME.fullmatch(self.name) or self.name == MANIFEST:
            raise ValueError(f"not a name for a file of a backup: {self.name!r}")


@dataclass(frozen=True, slots=True)
class Backup:
    """How an instance writes a backup of itself: `command` makes the files, `clean_up` removes them again, also after
    a failure. Both run in `service`."""

    service: str
    command: tuple[str, ...]
    files: tuple[BackupFile, ...]
    clean_up: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Restore:
    """How an instance takes a backup back: `files` are written into `service` in the emptied `folder`, then the
    `steps` run there. The folder is removed afterwards."""

    service: str
    folder: str
    files: tuple[BackupFile, ...]
    steps: tuple[Step, ...]


def pack(archive: Path, folder: Path, backup: Backup, about: Mapping[str, Any]) -> None:
    """Write `archive` from the files in `folder` (by their names), without the secret ones. `about`: what the manifest
    says beside the list of files (the framework, versions). A file that is missing or empty fails the backup, and
    nothing is left at `archive` unless all of it was written."""
    listed: dict[str, dict[str, Any]] = {}
    part = archive.with_name(f"{archive.name}.part")
    try:
        with (
            os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as raw,
            zipfile.ZipFile(raw, "w", zipfile.ZIP_STORED) as written,  # what a framework writes is compressed already
        ):
            for file in backup.files:
                source = folder / file.name
                if source.is_symlink() or not source.is_file() or not source.stat().st_size:
                    raise BackupError(f"the backup has no {file.name}")
                if file.secret:
                    continue
                digest = hashlib.sha256()
                with source.open("rb") as data, written.open(file.name, "w", force_zip64=True) as into:
                    while chunk := data.read(_CHUNK):
                        digest.update(chunk)
                        into.write(chunk)
                listed[file.name] = {"sha256": digest.hexdigest(), "size": source.stat().st_size}
            apart = [file.name for file in backup.files if file.secret]
            written.writestr(MANIFEST, json.dumps({**about, "files": listed, "kept_apart": apart}, indent=2))
        part.replace(archive)
    finally:
        part.unlink(missing_ok=True)


def unpack(archive: Path, folder: Path) -> dict[str, Any]:
    """Write the files of `archive` into `folder` and return its manifest. Only what the manifest lists is written, and
    each file has to be the one that was saved."""
    return _checked(archive, folder)


def verify(archive: Path) -> dict[str, Any]:
    """As unpack, writing nothing: raises BackupError unless each file is the one that was saved."""
    return _checked(archive, None)


def _read(opened: zipfile.ZipFile, name: str, facts: Mapping[str, Any], take: Callable[[bytes], object]) -> None:
    digest, left = hashlib.sha256(), int(facts["size"])
    with opened.open(name) as data:
        while chunk := data.read(_CHUNK):
            left -= len(chunk)
            if left < 0:
                break
            digest.update(chunk)
            take(chunk)
    if left or digest.hexdigest() != facts["sha256"]:
        raise BackupError(f"{name} is not the file that was saved")


def _checked(archive: Path, folder: Path | None) -> dict[str, Any]:
    try:
        with zipfile.ZipFile(archive) as opened:
            about: dict[str, Any] = json.loads(opened.read(MANIFEST))
            for name, facts in about["files"].items():
                if not _NAME.fullmatch(name):
                    raise BackupError("the backup names a file it cannot have")
                if folder is None:
                    _read(opened, name, facts, lambda chunk: None)
                else:
                    with (folder / name).open("xb") as into:
                        _read(opened, name, facts, into.write)
            return about
    except (zipfile.BadZipFile, KeyError, TypeError, AttributeError, json.JSONDecodeError) as error:
        raise BackupError("this is not a backup of the panel, or it is damaged") from error


# ------------------------------------------------------------------ the secret files


def _label(archive: str) -> str:
    return f"backup-secrets:{archive}"


def _sealed_file(archive: str, store: Path) -> Path:
    if not _NAME.fullmatch(archive.removesuffix(".zip")[-100:]) or "/" in archive:
        raise ValueError(f"not the name of a backup: {archive!r}")
    return store / f"{archive}.sealed"


def seal(archive: str, folder: Path, backup: Backup, store: Path) -> None:
    """Keep the secret files of the backup called `archive` in `store`, encrypted for this backup only."""
    secrets = {file.name: (folder / file.name).read_text() for file in backup.files if file.secret}
    if secrets:
        store.mkdir(mode=0o700, parents=True, exist_ok=True)
        vault.write_private(_sealed_file(archive, store), vault.encrypt(json.dumps(secrets), _label(archive)))


def unseal(archive: str, store: Path) -> dict[str, str]:
    """The secret files of a backup, by name; empty when this server has none (a backup made elsewhere)."""
    try:
        token = _sealed_file(archive, store).read_text()
    except FileNotFoundError:
        return {}
    found: dict[str, str] = json.loads(vault.decrypt(token, _label(archive)))
    return found


def sweep(store: Path, archives: Collection[str], before: float) -> list[str]:
    """Remove the secrets kept before the time `before` for backups that are not among `archives`; which those were.
    Such a backup may still be in other storage, and without its secrets saved passwords cannot be read."""
    removed = []
    for file in sorted(store.glob("*.sealed")):
        if file.name.removesuffix(".sealed") not in archives and file.stat().st_mtime < before:
            file.unlink(missing_ok=True)
            removed.append(file.name.removesuffix(".sealed"))
    return removed


def rename(archive: str, new: str, store: Path) -> None:
    """The secrets of the backup `archive` for its new name too; the old ones stay until forget()."""
    if secrets := unseal(archive, store):
        vault.write_private(_sealed_file(new, store), vault.encrypt(json.dumps(secrets), _label(new)))


def forget(archive: str, store: Path) -> None:
    """Remove the secrets of a backup, with the backup."""
    _sealed_file(archive, store).unlink(missing_ok=True)
