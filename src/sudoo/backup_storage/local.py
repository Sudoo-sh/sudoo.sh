"""The built-in destination "local": a folder mounted into the panel's container (a NAS share, a second disk).

The folder must exist (BACKUP_STORAGE_LOCAL_PATH): when it is not there the destination is unreachable (the share is
not mounted), and it is never created, so copies never land on the panel's own disk by mistake. Files are written
under "<name>.part" and renamed when complete; a disk that fills up is reported as full and the partial file removed.
Only flat names are accepted, so nothing is written outside the folder.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from sudoo_plugin_sdk.plugins import StoredBackup

from . import base
from .base import DestinationError, DestinationUnreachable, plain_error

_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,250}")
PART = ".part"


class LocalFolder:
    name = "local"
    label = "A mounted folder (NAS)"

    def __init__(self, root: Path | None) -> None:
        self.root = root
        self.bandwidth_limit = 0

    def _folder(self) -> Path:
        if self.root is None:
            raise DestinationUnreachable("No folder is set for the local destination (BACKUP_STORAGE_LOCAL_PATH).")
        if not self.root.is_dir():
            raise DestinationUnreachable(f"The folder {self.root} is not there: is the disk or share mounted?")
        return self.root

    def _path(self, name: str) -> Path:
        if not _NAME.fullmatch(name or "") or ".." in name:
            raise DestinationError("That is not a name of a copy.")
        return self._folder() / name

    def upload(self, local: Path, name: str) -> None:
        target = self._path(name)
        partial = target.with_name(target.name + PART)
        try:
            with open(local, "rb") as source, open(partial, "wb") as out:
                base.throttled_copy(source, out, self.bandwidth_limit)
            os.replace(partial, target)
        except OSError as error:
            partial.unlink(missing_ok=True)
            raise plain_error(error, f"The folder {self.root}") from error

    def list(self, prefix: str = "") -> list[StoredBackup]:
        found = []
        for path in self._folder().iterdir():
            if path.name.endswith(PART) or not path.name.startswith(prefix) or not _NAME.fullmatch(path.name):
                continue
            try:
                facts = path.stat()
            except FileNotFoundError:
                continue
            if path.is_file():
                found.append(StoredBackup(path.name, facts.st_size, facts.st_mtime))
        return sorted(found, key=lambda c: c.created_at, reverse=True)

    def download(self, name: str, local: Path) -> None:
        source = self._path(name)
        try:
            with open(source, "rb") as data, open(local, "wb") as out:
                base.throttled_copy(data, out, self.bandwidth_limit)
        except FileNotFoundError as error:
            raise DestinationError(f"There is no copy {name} in {self.root}.") from error
        except OSError as error:
            raise plain_error(error, f"The folder {self.root}") from error

    def delete(self, name: str) -> bool:
        path = self._path(name)
        try:
            path.unlink()
        except FileNotFoundError:
            return False
        return True
