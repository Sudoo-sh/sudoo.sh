"""What every backup storage destination shares: its interface, its errors in plain words, and copying within a
bandwidth limit.

A destination is the SDK's BackupDestination (sudoo_plugin_sdk.plugins, entry-point group "sudoo.backups"):

    name, label                  "local", "A mounted folder (NAS)"
    upload(local, name)          store the file `local` as `name` (a flat name, no folders)
    list(prefix="")              the stored files: StoredBackup(name, size, created_at)
    download(name, local)        fetch `name` into the file `local`
    delete(name) -> bool         remove it; False when it was not there

and, when it has one, a `bandwidth_limit` attribute (bytes per second, 0: none) that the panel sets before each
transfer from BACKUP_STORAGE_BANDWIDTH_KBPS; a destination honours it with throttled_copy() or its own client's
limit. The panel does everything else (backup_storage/__init__.py): it encrypts before upload, keeps a SHA-256
beside each copy and checks it after download, so a destination only moves bytes.

A destination may raise anything; the panel turns it into one of the errors below (plain_error), whose text is shown
to people: never a secret in it.
"""

from __future__ import annotations

import errno
import socket
import time
from collections.abc import Callable
from typing import IO


class DestinationError(Exception):
    """A destination could not do what was asked; the text says why, in plain words."""


class DestinationFull(DestinationError):
    """The destination has no room left (disk full, quota reached)."""


class DestinationUnreachable(DestinationError):
    """The destination could not be reached (network, address, a folder that is not mounted)."""


_FULL = {errno.ENOSPC, getattr(errno, "EDQUOT", errno.ENOSPC), errno.EFBIG}


def plain_error(error: BaseException, label: str) -> DestinationError:
    """`error`, raised by the destination `label`, as a DestinationError for people."""
    if isinstance(error, DestinationError):
        return error
    if isinstance(error, OSError) and error.errno in _FULL:
        return DestinationFull(
            f"{label} is full: there is no room left for the copy. Free some space or raise its quota."
        )
    if isinstance(error, ConnectionError | TimeoutError | socket.gaierror):
        return DestinationUnreachable(f"{label} could not be reached: {type(error).__name__}. Check its address and "
                                      "that this server can connect to it.")  # fmt: skip
    return DestinationError(f"{label}: {type(error).__name__}: {str(error)[:200]}")


CHUNK = 1024 * 1024


def throttled_copy(
    source: IO[bytes],
    target: IO[bytes],
    limit: int,
    chunk: int = CHUNK,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Copy `source` into `target` piece by piece, no faster than `limit` bytes per second (0: no limit); return the
    bytes copied."""
    if limit > 0:
        chunk = max(1, min(chunk, limit))
    started, copied = clock(), 0
    while piece := source.read(chunk):
        target.write(piece)
        copied += len(piece)
        if limit > 0:
            ahead = copied / limit - (clock() - started)
            if ahead > 0:
                sleep(ahead)
    return copied
