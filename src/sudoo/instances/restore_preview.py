"""Restore preview and capacity preflight: before a restore, what the backup holds and what it replaces, and whether
the server has room for it.

    contents(path)     what a backup archive holds: the database's size (dump.sql), the files' size and count
                       (filestore/), and the modules its manifest lists (None for backups that do not list them)
    space_needed(...)  the free disk a restore needs: the state saved first (a before-restore backup, at most the
                       instance's current size) plus the backup's data and RESTORE_SPACE_MARGIN_PERCENT of it
    check(...)         whether the free disk and free memory (RESTORE_MIN_FREE_MEMORY_MB) are enough, with the reasons
    refusal(checked)   the reason a restore is refused, while RESTORE_PREFLIGHT is on (the default)
    preview(name, b)   all of it for the API (web/v1/recovery.py) and the restore action (web/v1/instances.py)

Nothing here changes anything: the archive is only read, and Docker is only asked for figures the panel already
measures (instances/disk_use.py).
"""

from __future__ import annotations

import json
import shutil
import zipfile
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from sudoo.config import settings

MB = 1024**2
MEMINFO = Path("/proc/meminfo")


def contents(path: Path) -> dict[str, Any]:
    """{"database_bytes", "files_bytes", "files", "modules"} of a backup archive (sizes uncompressed)."""
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
            dump = next((e.file_size for e in entries if e.filename == "dump.sql"), None)
            files = [e for e in entries if e.filename.startswith("filestore/") and not e.is_dir()]
            modules = _modules(archive)
    except (OSError, zipfile.BadZipFile):
        return {"database_bytes": None, "files_bytes": None, "files": 0, "modules": None}
    return {
        "database_bytes": dump,
        "files_bytes": sum(e.file_size for e in files),
        "files": len(files),
        "modules": modules,
    }


def _modules(archive: zipfile.ZipFile) -> list[str] | None:
    try:
        with archive.open("manifest.json") as raw:
            manifest = json.load(raw)
    except (KeyError, ValueError, OSError):
        return None
    listed = manifest.get("modules") if isinstance(manifest, dict) else None
    if isinstance(listed, dict):
        listed = list(listed)
    if not isinstance(listed, list):
        return None
    return sorted(str(m) for m in listed if isinstance(m, str))


def space_needed(backup: dict[str, Any], current_bytes: int | None) -> int:
    """Bytes of free disk a restore of `backup` (contents()) needs."""
    data = (backup.get("database_bytes") or 0) + (backup.get("files_bytes") or 0)
    return (current_bytes or 0) + data + data * settings.restore_space_margin_percent // 100


def free_memory(meminfo: Path = MEMINFO) -> int | None:
    """The server's available memory in bytes (MemAvailable), or None when it cannot be read."""
    try:
        for line in meminfo.read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        return None
    return None


def free_disk() -> int:
    """Free bytes on the disk that holds the instances and the backups."""
    return shutil.disk_usage(settings.odoo_root).free


def _size(value: int) -> str:
    if value >= 1024 * MB:
        return f"{value / (1024 * MB):.1f} GB"
    return f"{max(1, round(value / MB))} MB" if value else "0 MB"


def check(needed: int, free_disk: int, free_memory: int | None) -> dict[str, Any]:
    """Whether a restore needing `needed` bytes fits: {"ok", "reasons", and the figures}."""
    minimum = settings.restore_min_free_memory_mb * MB
    reasons = []
    if needed > free_disk:
        reasons.append(
            f"Not enough free disk: the restore needs about {_size(needed)}, the server has {_size(free_disk)} free."
        )
    if minimum and free_memory is not None and free_memory < minimum:
        reasons.append(
            f"Not enough free memory: Odoo needs at least {_size(minimum)} to start again, the server has "
            f"{_size(free_memory)} free."
        )
    return {
        "ok": not reasons,
        "reasons": reasons,
        "needed_bytes": needed,
        "free_disk_bytes": free_disk,
        "free_memory_bytes": free_memory,
        "min_memory_bytes": minimum,
    }


def refusal(checked: dict[str, Any]) -> str | None:
    """The first reason the restore is refused (RESTORE_PREFLIGHT on), or None."""
    if not settings.restore_preflight or checked["ok"]:
        return None
    return str(checked["reasons"][0])


def module_changes(backup: Iterable[str] | None, now: set[str] | None) -> dict[str, Any] | None:
    """The modules the backup brings that are not installed now, those installed now it does not have, and how many
    are in both; None when either side is unknown."""
    if backup is None or now is None:
        return None
    then = set(backup)
    return {"added": sorted(then - now), "removed": sorted(now - then), "same": len(then & now)}


def preflight(name: str, backup: dict[str, Any]) -> dict[str, Any]:
    """check() of restoring `backup` into instance `name`, from the archive and the instance's last measurement."""
    from sudoo.instances import backups, disk_use

    path = backups.path_of(backup["file"]) if backup.get("file") else None
    found = contents(path) if path else {"database_bytes": None, "files_bytes": None}
    needed = space_needed(found, disk_use.usage(name)["total_bytes"])
    return check(needed, free_disk(), free_memory())


def no_room_to_keep(name: str, restoring: list[Path]) -> str | None:
    """Why there is no room for a backup of instance `name` as it is now, taken just before `restoring` is put back;
    None: there is. The backup and the restore after it each need about the instance's size on the disk."""
    from sudoo.instances import disk_use

    saved = [contents(path) for path in restoring]
    data = sum((found["database_bytes"] or 0) + (found["files_bytes"] or 0) for found in saved)
    size = max(disk_use.usage(name)["total_bytes"] or 0, data)
    if not size:  # never measured, and other frameworks' backups do not tell the database's files from the others
        size = sum(path.stat().st_size for path in restoring if path.is_file())
    if not size:
        return "the instance's size is not known, so neither is whether the disk has room for it"
    needed, free = space_needed({"database_bytes": size}, size), free_disk()
    if needed <= free:
        return None
    return f"not enough free disk: it needs about {_size(needed)}, the server has {_size(free)} free"


def preview(name: str, backup: dict[str, Any]) -> dict[str, Any]:
    """What restoring `backup` (a listing entry of instances/backups.py) into instance `name` replaces, and the
    preflight."""
    from sudoo.instances import backups, disk_use, store

    path = backups.path_of(backup["file"])
    found = contents(path) if path else contents(Path("/nonexistent"))
    details = backups.details(backup["file"])
    env = store.read_env(name)
    usage = disk_use.usage(name)
    installed = _installed(name)
    needed = space_needed(found, usage["total_bytes"])
    return {
        "backup": {
            "file": backup["file"],
            "created": backup["created"],
            "kind": backup["kind"],
            "instance": backup["instance"],
            "archive_bytes": backup["size"],
            "version": details["version"],
            "revision": details["revision"],
            **found,
            "module_count": len(found["modules"]) if found["modules"] is not None else None,
        },
        "current": {
            "version": env.get("ODOO_VERSION"),
            "database_bytes": usage["database_bytes"],
            "files_bytes": usage["files_bytes"],
            "measured_at": usage["measured_at"],
            "module_count": len(installed) if installed is not None else None,
        },
        "modules": module_changes(found["modules"], installed),
        "preflight": check(needed, free_disk(), free_memory()) | {"enforced": settings.restore_preflight},
    }


def _installed(name: str) -> set[str] | None:
    """The modules installed now, when the database container runs; None otherwise."""
    from sudoo.instances import backups, monitor, odoo

    if not (monitor.STATUS.get(name) or {}).get("db_running"):
        return None
    try:
        return backups.installed_modules(name, odoo.databases(name)[0]) or None
    except Exception:  # noqa: BLE001 - a preview never fails on a figure it cannot read
        return None
