"""The backup of a Frappe instance: the database, the public and private files, and the configuration of the site.

The configuration holds the database's password and the encryption key. With the key and the database together, every
password saved in the site can be read, so the panel keeps the configuration apart from the rest (frameworks/data.py).
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping

from sudoo.frameworks.data import Backup, BackupFile, Restore
from sudoo.frameworks.update import Step

from .layout import BENCH, ROOT_PASSWORD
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


_SET_KEYS = """\
import json, os, sys
path, new = sys.argv[1], json.load(sys.stdin)
with open(path) as file:
    found = json.load(file)
found.update(new)
with open(path + ".new", "w") as file:
    json.dump(found, file, indent=1, sort_keys=True)
os.replace(path + ".new", path)
"""


def restore(stamp: str, secrets: Mapping[str, str]) -> Restore:
    """bench asks for the database's root password on its standard input. The encryption key comes after it: `bench
    restore` keeps the configuration of the site as it is, and the saved passwords are read with the backup's key."""
    if not _STAMP.fullmatch(stamp):
        raise ValueError(f"not the time of a backup: {stamp!r}")
    folder = f"{BENCH}/sites/{SITE}/private/backups/restore-{stamp}"
    files = tuple(BackupFile(name, f"{folder}/{name}") for name in (DATABASE, FILES, PRIVATE_FILES))
    steps = [
        Step(
            ("bench", "--site", SITE, "restore", files[0].path, "--with-public-files", files[1].path,
             "--with-private-files", files[2].path),
            secret=ROOT_PASSWORD,
        ),
    ]  # fmt: skip
    keys = restored_keys(secrets.get(CONFIG) or "{}")
    if keys:
        config = f"{BENCH}/sites/{SITE}/site_config.json"
        steps.append(Step((f"{BENCH}/env/bin/python", "-c", _SET_KEYS, config), stdin=json.dumps(keys)))
        steps.append(Step(("bench", "--site", SITE, "clear-cache")))
    return Restore("web", folder, files, tuple(steps))


def restored_keys(config: str) -> dict[str, str]:
    """What a restore takes from the saved configuration: the encryption key only. The database's name and password are
    those of the instance restored into."""
    found = json.loads(config)
    key = found.get("encryption_key") if isinstance(found, dict) else None
    return {"encryption_key": key} if isinstance(key, str) and key else {}
