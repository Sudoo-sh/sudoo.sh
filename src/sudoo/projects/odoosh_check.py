"""Check my file: what an uploaded Odoo.sh backup holds, read before any import (part of the guided move).

Nothing is restored and no database is made. Only the zip's manifest.json and the rows of ir_module_module in dump.sql
are read, streamed, with the import's own guards (unsafe members, unpacked size). Table data of customers is never
read or stored: the result holds names, counts and sizes.

The result:

    format, size       as uploaded
    version            the Odoo version of the manifest (or the dump's base module)
    installed          the modules the database has installed
    enterprise_found   installed modules that belong to Odoo Enterprise (only when that list is known)
    custom             installed modules that are not Odoo's own (only when the list of Odoo's modules is known)
    missing            custom modules that the repository branch does not have and the store does not offer
    listed             whether the lists of Odoo's modules for this version are known here; when they are not,
                       `custom` and `missing` are None and the answer says so instead of guessing

The lists of Odoo's own modules come from the driver: the Enterprise folder of the add-on source (when Enterprise is
available) and `data/odoo_modules/<major>.json` ({"community": [...]}) when the panel ships one. Without them, nothing
is declared missing.
"""

from __future__ import annotations

import gzip
import json
import zipfile
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

from sudoo.instances import imports

STATES = ("installed", "to upgrade", "to remove")
DATA = Path(__file__).resolve().parent.parent / "data" / "odoo_modules"


def installed_modules(lines: Iterable[str]) -> list[str]:
    """The names of the installed modules in a plain SQL dump (the COPY block of ir_module_module), in order."""
    columns: list[str] | None = None
    found: list[str] = []
    for line in lines:
        if columns is None:
            match = imports._COPY_RE.match(line)
            if match:
                columns = [c.strip().strip('"') for c in match["columns"].split(",")]
                if "name" not in columns or "state" not in columns:
                    return []
            continue
        if line.startswith("\\."):
            break
        values = line.rstrip("\n").split("\t")
        if len(values) == len(columns) and values[columns.index("state")] in STATES:
            found.append(values[columns.index("name")])
    return found


def _lines(meta: dict[str, Any]) -> Iterator[str]:
    path = imports.data_path(meta["id"])
    kind = meta["format"]
    if kind == "zip":
        with zipfile.ZipFile(path) as archive, archive.open("dump.sql") as raw:
            yield from imports._text_lines(raw)
    elif kind == "sql":
        with open(path, "rb") as raw:
            yield from imports._text_lines(raw)
    elif kind == "sql.gz":
        with gzip.open(path, "rb") as raw:
            yield from imports._text_lines(raw)


class Lists:
    """What the check compares with; tests replace it."""

    def odoo(self, version: str) -> tuple[set[str] | None, set[str] | None]:
        """(Odoo's community modules, Odoo Enterprise's modules) of the version, None for a list not known here."""
        major = imports.major(version)
        community: set[str] | None = None
        enterprise: set[str] | None = None
        try:
            data = json.loads((DATA / f"{major}.json").read_text())
            community = {str(n) for n in data.get("community", [])} or None
            enterprise = {str(n) for n in data.get("enterprise", [])} or None
        except (OSError, ValueError, AttributeError):
            pass
        return community, enterprise

    def repository(self, instance: str, repository: str | None = None, branch: str | None = None) -> set[str] | None:
        """The modules of the repository branch (read from the panel's copy of the repository, as the module list of
        a new instance is), else of the instance's own clone; None when they cannot be read."""
        if repository and branch:
            from sudoo.repos import mirror
            from sudoo.repos import modules as repository_modules

            try:
                found = repository_modules.of_branch(f"https://github.com/{repository}", branch)
            except (repository_modules.BranchMissing, mirror.GitError):
                return None
            return {str(m["name"]) for m in found["modules"]}
        from sudoo.instances import store
        from sudoo.repos import gitrepo

        addons = store.addons_dir(instance)
        return {p.name for folder in gitrepo.module_folders(addons) for p in folder.iterdir()
                if (p / "__manifest__.py").exists()}  # fmt: skip

    def store(self, names: Iterable[str]) -> set[str]:
        """Which of `names` the store offers (none here: the store is another service)."""
        return set()


lists: Lists = Lists()


def check(
    meta: dict[str, Any], instance: str, version: str, repository: str | None = None, branch: str | None = None
) -> dict[str, Any]:
    """Read an uploaded file. Raises imports.ImportProblem for a file the import itself would refuse."""
    found = imports.check_file(meta, version)
    if meta["format"] not in ("zip", "sql", "sql.gz"):
        return {
            "format": meta["format"], "size": meta["size"], "version": found.get("version"), "installed": None,
            "enterprise_found": None, "custom": None, "missing": None, "listed": False,
            "note": "A .dump file is read when it is imported; its modules cannot be listed before.",
        }  # fmt: skip
    try:
        names = installed_modules(_lines(meta))
    except (OSError, EOFError, zipfile.BadZipFile) as error:
        raise imports.ImportProblem("The dump cannot be read.") from error
    dump_version = found.get("version") or imports.version_in_sql(_lines(meta))
    community, enterprise = lists.odoo(dump_version or version)
    enterprise_found = sorted(set(names) & enterprise) if enterprise else None
    custom: list[str] | None = None
    missing: list[str] | None = None
    if community:
        custom = sorted(set(names) - community - (enterprise or set()))
        have = lists.repository(instance, repository, branch)
        if have is not None:
            absent = [n for n in custom if n not in have]
            missing = sorted(set(absent) - lists.store(absent))
    return {
        "format": meta["format"], "size": meta["size"], "version": dump_version, "installed": len(names),
        "enterprise_found": enterprise_found, "custom": custom, "missing": missing,
        "listed": bool(community) and missing is not None, "note": "" if community and missing is not None else "The list of Odoo's own modules is not known here "
        "for this version, so no module is declared missing.",
    }  # fmt: skip
