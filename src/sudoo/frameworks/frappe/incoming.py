"""The files of a site that was made elsewhere, as `bench backup --with-files` writes them, checked and written anew
(Framework.incoming). dump.py reads the database; the rest is here: the archives of the site's files, its configuration
and whether its apps fit the instance's.

An archive is never unpacked by the panel. It is read member by member, and one is written with the files and folders
only, each under the place of its kind: `bench restore` unpacks it over the site's folder, where the configuration with
the database's password is too, and the web server gives out what a link points at.
"""

from __future__ import annotations

import base64
import gzip
import json
import re
import tarfile
import zlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import IO, Any, cast

from sudoo.config import Settings
from sudoo.frameworks.importing import ImportProblem, Incoming, Missing, Versions
from sudoo.frameworks.update import Step

from . import dump
from .backup import CONFIG, DATABASE, FILES, PRIVATE_FILES
from .copying import in_place, safe_copy, site_import
from .layout import BENCH
from .manifest import ID, SITE, compared

_PARTS = (
    (re.compile(r".*private-files(-enc)?\.(tar|tgz|tar\.gz)", re.I), PRIVATE_FILES),
    (re.compile(r".*files(-enc)?\.(tar|tgz|tar\.gz)", re.I), FILES),
    (re.compile(r".*\.sql\.gz", re.I), DATABASE),
    (re.compile(r".*site_config.*\.json", re.I), CONFIG),
)
"""The parts of a backup by the ends of the names bench gives them, the first that fits."""

_HEADER_MOST = 2**20  # of a member's name and attributes, which are read into memory; bench writes far less
_PADDING = 2**20  # what may come after an archive's end: tar fills up its last record, which is 10 KB with bench
_GZIP = b"\x1f\x8b"
_ENCRYPTED = (b"\x8c", b"\xc3", b"-----BEGIN PGP")  # how a file begins that was encrypted with a password


def part(file_name: str) -> str | None:
    """Which part of a backup a file is, by its name; None when it is none."""
    return next((name for pattern, name in _PARTS if pattern.fullmatch(file_name)), None)


# ------------------------------------------------------------------ the configuration


@dataclass(frozen=True, slots=True)
class Kept:
    """What is taken from the site's configuration. All other keys stay behind: addresses and passwords of services,
    the old database's name and password, switches such as developer_mode, and whatever apps add."""

    encryption_key: str | None = field(repr=False)  # with it the passwords saved in the database can be read
    max_file_size: int | None = None  # harmless, and without it people could not upload what they could before
    problem: str = ""  # why there is no key
    code: str = ""  # the same for the web app (Missing.code)

    def text(self) -> str:
        return json.dumps(
            {key: value for key in ("encryption_key", "max_file_size") if (value := getattr(self, key)) is not None}
        )


def config(source: Path | None, settings: Settings) -> Kept:
    """The configuration of the site. Raises ImportProblem when the file is not one; its text is never in a message."""
    if source is None:
        return Kept(None, problem="The site_config backup was not given.", code="config")
    if source.stat().st_size > settings.frappe_import_config_max_kb * 1024:
        raise ImportProblem("The site_config backup is too large to be one. Choose the file bench backup made.")
    try:
        found = json.loads(source.read_bytes())
    except (ValueError, RecursionError):
        found = None
    if not isinstance(found, dict):
        raise ImportProblem(
            "The site_config backup cannot be read. Choose the file that ends in -site_config_backup.json, as bench "
            "backup made it."
        )
    size = found.get("max_file_size")
    if not isinstance(size, int) or isinstance(size, bool) or not 0 < size < 2**40:
        size = None
    key = found.get("encryption_key")
    if not key:
        return Kept(None, size, "The site_config backup has no encryption key.", "key")
    if not _is_key(key):
        return Kept(None, size, "The encryption key in the site_config backup is damaged.", "damaged_key")
    return Kept(key, size)


def _is_key(key: object) -> bool:
    try:
        return isinstance(key, str) and len(base64.urlsafe_b64decode(key)) == 32
    except ValueError:
        return False


# ------------------------------------------------------------------ the checks that take no time


def missing(files: Mapping[str, Path], production: bool, settings: Settings) -> list[Missing]:
    """Look at the beginning of every file, and say what the backup is without. Raises
    ImportProblem for a file that is not what its name says."""
    if DATABASE not in files:
        raise ImportProblem("The database is missing. Add the file that ends in -database.sql.gz.")
    for name, path in files.items():
        with path.open("rb") as opened:
            head = opened.read(265)
        if name != CONFIG and head.startswith(_ENCRYPTED):
            raise ImportProblem(
                "This backup is encrypted. Switch off Encrypt Backups in the System Settings of the old site, then make "
                "a new backup."
            )
        if name == DATABASE and not head.startswith(_GZIP):
            raise ImportProblem("The database file is not compressed with gzip, as bench backup writes it (.sql.gz).")
        if name in (FILES, PRIVATE_FILES) and not head.startswith(_GZIP) and head[257:262] != b"ustar":
            raise ImportProblem(f"The archive of the {_KIND[name]} files is not a .tar or .tgz file.")
    kept = config(files.get(CONFIG), settings)
    found = []
    if kept.problem:
        lost = (
            "passwords saved in the site (of e-mail accounts and other services) cannot be read and have to be entered "
            "again. People's own passwords are not affected."
        )
        if production or "secrets" in settings.frappe_staging_kept:
            found.append(Missing(kept.code, f"{kept.problem} Without the key, {lost}"))
        elif CONFIG not in files:
            found.append(
                Missing(
                    "config_only", f"{kept.problem} Saved passwords of other services are deleted here in any case."
                )
            )
    found += [
        Missing(
            f"{_KIND[name]}_files",
            f"The archive of the {_KIND[name]} files was not given: attachments and pictures kept there will be missing.",
        )
        for name in (FILES, PRIVATE_FILES)
        if name not in files
    ]
    return found


_KIND = {FILES: "public", PRIVATE_FILES: "private"}


# ------------------------------------------------------------------ the archives


class _Member(tarfile.TarInfo):
    """A member whose name and attributes are of a sane size: tarfile reads them into memory, whatever they say."""

    _LONG = (
        tarfile.XHDTYPE, tarfile.XGLTYPE, tarfile.SOLARIS_XHDTYPE, tarfile.GNUTYPE_LONGNAME, tarfile.GNUTYPE_LONGLINK,
    )  # fmt: skip

    @classmethod
    def fromtarfile(cls, tarfile_: tarfile.TarFile) -> _Member:
        try:
            return super().fromtarfile(tarfile_)
        except tarfile.EOFHeaderError:  # type: ignore[attr-defined]
            tarfile_.ended = True  # type: ignore[attr-defined] # else tarfile takes a file that was cut off for a whole one
            raise

    def _proc_member(self, archive: tarfile.TarFile) -> tarfile.TarInfo:
        if self.type in self._LONG and not 0 <= self.size <= _HEADER_MOST:
            raise ImportProblem("An archive has a file with a name or attributes that are too long.")
        return super()._proc_member(archive)  # type: ignore[misc]


@dataclass(slots=True)
class Counted:
    files: int = 0
    size: int = 0


def files(source: Path | None, target: Path, name: str, counted: Counted, settings: Settings) -> None:
    """Write the archive `source` of the public or private files (`name`) to `target` with nothing but files and folders
    in it, under the instance's own site. Without a source it is empty. `counted` goes on over both archives."""
    kind, given = {FILES: "public", PRIVATE_FILES: "private"}[name], _KIND[name]
    with tarfile.open(target, "w", format=tarfile.GNU_FORMAT) as into:
        into.addfile(_folder(f"./{SITE}/{kind}/files"))
        if source is None:
            return
        try:
            with _opened(source) as raw, tarfile.open(fileobj=raw, mode="r|", tarinfo=_Member) as archive:
                for member in archive:
                    archive.members = []  # type: ignore[attr-defined] # it keeps every one it saw otherwise
                    _copy(member, archive, into, kind, given, counted, settings)
                left = len(raw.read(_PADDING + 1))  # reading to the end also compares the checksum of a .tgz
                if left > _PADDING or not getattr(archive, "ended", False):
                    raise EOFError
        except ImportProblem:
            raise
        except (tarfile.TarError, EOFError, zlib.error, OSError) as error:
            if isinstance(error, OSError) and error.errno is not None:  # the disk, not the file
                raise
            raise ImportProblem(
                f"The archive of the {given} files is damaged or not complete. Copy it from the old server again."
            ) from error


def _opened(source: Path) -> IO[bytes]:
    with source.open("rb") as raw:
        packed = raw.read(2) == _GZIP
    return cast(IO[bytes], gzip.open(source, "rb") if packed else source.open("rb"))


def _folder(name: str) -> tarfile.TarInfo:
    made = tarfile.TarInfo(name)
    made.type, made.mode = tarfile.DIRTYPE, 0o755
    return made


def _copy(
    member: tarfile.TarInfo, archive: tarfile.TarFile, into: tarfile.TarFile, kind: str, given: str, counted: Counted,
    settings: Settings,
) -> None:  # fmt: skip
    shown = "".join(one if one.isprintable() else "?" for one in member.name)[-80:]
    parts = [one for one in member.name.split("/") if one not in ("", ".")]
    if member.name.startswith("/") or ".." in parts or "\\" in member.name or "\0" in member.name:
        raise ImportProblem(f"The archive of the {given} files contains an unsafe path ({shown}); it is refused.")
    if member.issym() or member.islnk():
        raise ImportProblem(
            f"The archive of the {given} files contains a link ({shown}), which could point at anything, so it is refused. "
            "Replace the link by the file or folder itself on the old server, then make a new backup."
        )
    if member.type not in (tarfile.REGTYPE, tarfile.AREGTYPE, tarfile.DIRTYPE):
        raise ImportProblem(
            f"The archive of the {given} files contains something that is neither a file nor a folder ({shown}); it is "
            "refused."
        )
    if parts[1:3] != [kind, "files"]:
        raise ImportProblem(
            f"The archive of the {given} files has something outside their folder ({shown}). Choose the file that ends in "
            f"{'-private-files.tar' if kind == 'private' else '-files.tar'}, as bench backup made it."
        )
    counted.files += 1
    if counted.files > settings.frappe_import_files_max_count:
        raise ImportProblem(
            f"The archives have more than the {settings.frappe_import_files_max_count} files this panel accepts. An "
            "administrator can raise FRAPPE_IMPORT_FILES_MAX_COUNT."
        )
    path = str(PurePosixPath(SITE, *parts[1:]))
    if member.isdir():
        into.addfile(_folder(f"./{path}"))
        into.members = []  # type: ignore[attr-defined]
        return
    counted.size += member.size
    if counted.size > settings.frappe_import_files_max_gb * 2**30:
        raise ImportProblem(
            f"The archives unpack to more than the {settings.frappe_import_files_max_gb:g} GB this panel accepts. An "
            "administrator can raise FRAPPE_IMPORT_FILES_MAX_GB."
        )
    if len(parts) == 3:  # the folder itself is a file here
        raise ImportProblem(f"The archive of the {given} files is not one that bench backup made.")
    written = tarfile.TarInfo(f"./{path}")
    written.size, written.mtime, written.mode = member.size, max(0, int(member.mtime)), 0o644
    into.addfile(written, archive.extractfile(member))
    into.members = []  # type: ignore[attr-defined]


# ------------------------------------------------------------------ the apps


VERSIONS_OF = """\
import json, os, re
found = {}
for app in sorted(os.listdir("apps")):
    try:
        with open(f"apps/{app}/{app}/__init__.py") as file:
            text = file.read(100000)
    except OSError:
        continue
    match = re.search(r'''^__version__\\s*(?::\\s*\\w+\\s*)?=\\s*["']([^"']+)["']''', text, re.MULTILINE)
    found[app] = match[1] if match else None
print(json.dumps(found))
"""


def code_versions() -> tuple[str, Step, Callable[[str], dict[str, str | None]]]:
    """The versions the instance's own code says it has. An app that follows a branch has no other."""

    def read(output: str) -> dict[str, str | None]:
        found: dict[str, str | None] = json.loads(output.strip().splitlines()[-1])
        return found

    return "web", Step((f"{BENCH}/env/bin/python", "-c", VERSIONS_OF)), read


def check_apps(theirs: Versions, ours: Versions, settings: Settings) -> list[str]:
    """Raise ImportProblem unless every app of the site is among the instance's, in the same or a newer version. What
    people should know otherwise."""
    absent = sorted(set(theirs) - set(ours))
    if absent:
        names = ", ".join(name[:60] for name in absent[:8])
        raise ImportProblem(
            f"The site uses {'an app' if len(absent) == 1 else 'apps'} this instance does not have: {names}. Create an "
            f"instance with {'it' if len(absent) == 1 else 'them'} and import there, or uninstall "
            f"{'it' if len(absent) == 1 else 'them'} on the old server and make a new backup."
        )
    notes = []
    for name in sorted(theirs, key=lambda one: (one != ID, one)):
        their, our = theirs[name], ours[name]
        order = compared(their, our) if their and our else None
        if order is None:
            if name == ID:
                raise ImportProblem(
                    f"The version of Frappe in the backup cannot be compared ({(their or 'none')[:20]})."
                )
            notes.append(f"The versions of {name} could not be compared.")
        elif order > 0:
            raise ImportProblem(
                f"The site has {name} {their}, which is newer than the {our} of this instance. Data cannot go back to an "
                "older version. Update the instance first, or import into one with a newer release."
            )
    their, our = theirs.get(ID), ours[ID]
    if their and our:
        behind = int(re.split(r"\D", our)[0]) - int(re.split(r"\D", their.lstrip("v"))[0])
        most = settings.frappe_import_older_versions
        if behind > most:
            step = "the version before it" if most else "the same version"
            raise ImportProblem(
                f"The site has Frappe {their}, and this instance has {our}: that is too far apart to be migrated at once. "
                f"Import it into an instance of {step}, or update the old site first."
            )
        if behind:
            notes.append(f"The site is of an earlier major version (Frappe {their}); it is migrated to {our}.")
    unused = sorted(set(ours) - set(theirs))
    if unused:
        notes.append(f"The site does not use these apps of the instance: {', '.join(unused)}.")
    return notes


# ------------------------------------------------------------------ all of it


def incoming(
    given: Mapping[str, Path], folder: Path, ours: Versions, stage: str, stamp: str, settings: Settings
) -> Incoming:
    """Check the files of a site and write them into `folder` anew, for an instance of `stage` whose code has the
    versions `ours`."""
    kept = config(given.get(CONFIG), settings)
    site = dump.clean(
        given[DATABASE], folder / DATABASE,
        most_bytes=int(settings.frappe_import_database_max_gb * 2**30),
        most_line=settings.frappe_import_line_max_mb * 2**20,
    )  # fmt: skip
    notes = check_apps(site.versions, ours, settings)
    counted = Counted()
    for name in (FILES, PRIVATE_FILES):
        files(given.get(name), folder / name, name, counted, settings)
    secrets = {CONFIG: kept.text()}
    production = stage == "production"
    make: Any = site_import if production else safe_copy
    warnings = []
    if site.encrypted and kept.encryption_key is None and production:
        warnings.append(
            "The encryption key was missing: passwords saved in the site cannot be read and have to be entered again."
        )
    said = ", ".join(f"{name} {version or '(no version)'}" for name, version in sorted(site.versions.items()))
    return Incoming(
        copy=in_place(make(sorted(site.versions), stage, stamp, secrets, settings)),
        unpacked=site.unpacked + counted.size,
        masked=(kept.encryption_key,) if kept.encryption_key else (),
        notes=(f"The site has {said}, {site.tables} tables and {counted.files} files and folders.", *notes),
        warnings=tuple(warnings),
    )
