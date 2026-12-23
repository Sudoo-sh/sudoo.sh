"""The backup of a Frappe instance: the database, the public and private files, and the configuration of the site.

The configuration holds the database's password and the encryption key. With the key and the database together, every
password saved in the site can be read, so the panel keeps the configuration apart from the rest (frameworks/data.py).
"""

from __future__ import annotations

import json
import re

from sudoo.frameworks.data import Backup, BackupFile

from .layout import BENCH
from .manifest import SITE

DATABASE, FILES, PRIVATE_FILES, CONFIG = "database.sql.gz", "files.tar", "private-files.tar", "site_config.json"

_STAMP = re.compile(r"[0-9]{8}-[0-9]{6}")


def backup(stamp: str) -> Backup:
    if not _STAMP.fullmatch(stamp):  # it becomes part of a path
        raise ValueError(f"not the time of a backup: {stamp!r}")
    folder = f"{BENCH}/sites/{SITE}/private/backups/panel-{stamp}"
    return Backup(
        service="web",
        command=(
            "bench", "--site", SITE, "backup", "--with-files", "--ignore-backup-conf",
            "--backup-path-db", f"{folder}/{DATABASE}", "--backup-path-files", f"{folder}/{FILES}",
            "--backup-path-private-files", f"{folder}/{PRIVATE_FILES}", "--backup-path-conf", f"{folder}/{CONFIG}",
        ),
        files=(
            BackupFile(DATABASE, f"{folder}/{DATABASE}"),
            BackupFile(FILES, f"{folder}/{FILES}"),
            BackupFile(PRIVATE_FILES, f"{folder}/{PRIVATE_FILES}"),
            BackupFile(CONFIG, f"{folder}/{CONFIG}", secret=True),
        ),
        clean_up=("rm", "-rf", "--", folder),
    )  # fmt: skip


def restored_keys(config: str) -> dict[str, str]:
    """What a restore takes from the saved configuration: the encryption key only. The database's name and password are
    those of the instance restored into."""
    found = json.loads(config)
    key = found.get("encryption_key") if isinstance(found, dict) else None
    return {"encryption_key": key} if isinstance(key, str) and key else {}
