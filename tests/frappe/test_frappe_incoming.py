"""The files of a site made elsewhere, before anything of them gets into an instance (frameworks/frappe/incoming.py)."""

from __future__ import annotations

import io
import json
import sqlite3
import subprocess
import sys
import tarfile
from pathlib import Path
from typing import Any

import pytest
from tests.frappe.site_files import KEY, archive, config, dump, packed
from tests.frappe.test_frappe_copying import Database
from tests.frappe.test_frappe_staging import copy as copy

from sudoo.config import Settings
from sudoo.frameworks.frappe import FrappeFramework, incoming
from sudoo.frameworks.frappe.backup import CONFIG, DATABASE, FILES, PRIVATE_FILES
from sudoo.frameworks.frappe.copying import RESET_KEYS
from sudoo.frameworks.importing import ImportProblem

OURS = {"frappe": "16.68.0", "erpnext": "16.64.0"}
STAMP = "20270101-120000"


@pytest.mark.parametrize(
    ("name", "part"),
    [
        ("20261225_084114-old_example-database.sql.gz", DATABASE),
        ("20261225_084114-old_example-files.tar", FILES),
        ("20261225_084114-old_example-files.tgz", FILES),
        ("20261225_084114-old_example-private-files.tar", PRIVATE_FILES),
        ("20261225_084114-old_example-private-files-enc.tgz", PRIVATE_FILES),
        ("20261225_084114-old_example-site_config_backup.json", CONFIG),
        ("site_config.json", CONFIG),
        ("old.sql.gz", DATABASE),
        ("old.sql", None),
        ("old.zip", None),
        ("old.dump", None),
    ],
)
def test_the_parts_are_known_by_their_names(name: str, part: str | None) -> None:
    assert FrappeFramework(Settings()).import_part(name) == part


@pytest.fixture
def given(tmp_path: Path) -> dict[str, Path]:
    """A whole backup, by its parts."""
    (tmp_path / "given").mkdir()
    contents = {
        DATABASE: packed(dump()),
        FILES: archive(),
        PRIVATE_FILES: archive("private", {"deep/b.txt": b"secret"}),
        CONFIG: config(),
    }
    for name, content in contents.items():
        (tmp_path / "given" / name).write_bytes(content)
    return {name: tmp_path / "given" / name for name in contents}


def read(given: dict[str, Path], tmp_path: Path, stage: str = "production", ours: Any = None, **more: Any) -> Any:
    folder = tmp_path / "anew"
    folder.mkdir(exist_ok=True)
    return FrappeFramework(Settings(**more)).incoming(given, folder, ours or OURS, stage, STAMP)


# ------------------------------------------------------------------ what is seen at once


def missing(given: dict[str, Path], stage: str = "production", **more: Any) -> list[str]:
    return [one.text for one in FrappeFramework(Settings(**more)).import_missing(given, stage)]


def test_a_whole_backup_misses_nothing(given: dict[str, Path]) -> None:
    assert missing(given) == missing(given, "staging") == []


def test_a_missing_key_is_said_before_the_import(given: dict[str, Path]) -> None:
    given[CONFIG].write_bytes(config(encryption_key=None))
    [said] = missing(given)
    assert "no encryption key" in said and "entered again" in said
    assert missing(given, "staging") == []  # its saved passwords are deleted, as in a copy of production
    assert missing(given, "staging", frappe_staging_keep="secrets") == [said]
    for damaged in ("short", "é" * 44, 5):
        given[CONFIG].write_bytes(config(encryption_key=damaged))
        [said] = missing(given)
        assert "is damaged" in said and str(damaged) not in said


def test_parts_that_were_not_given_are_said(given: dict[str, Path]) -> None:
    said = missing({DATABASE: given[DATABASE]})
    assert len(said) == 3 and "site_config backup was not given" in said[0]
    assert len(missing({DATABASE: given[DATABASE]}, "development")) == 3
    with pytest.raises(ImportProblem, match="database is missing"):
        missing({FILES: given[FILES]})


@pytest.mark.parametrize(
    ("name", "content", "says"),
    [
        (DATABASE, b"-- plain sql", "not compressed with gzip"),
        (DATABASE, b"\x8c\x0d\x04\x09", "encrypted"),
        (FILES, b"\x8c\x0d\x04\x09", "encrypted"),
        (FILES, b"PK\x03\x04" + b"x" * 400, "not a .tar or .tgz"),
        (CONFIG, b"{", "cannot be read"),
        (CONFIG, b"[1]", "cannot be read"),
        (CONFIG, b"[" * 100000, "cannot be read"),
        (CONFIG, b"\xff\xfe\x00", "cannot be read"),
        (CONFIG, b'{"a": "' + b"x" * 300 * 1024 + b'"}', "too large"),
    ],
)
def test_a_file_that_is_something_else_is_refused(given: dict[str, Path], name: str, content: bytes, says: str) -> None:
    given[name].write_bytes(content)
    with pytest.raises(ImportProblem, match=says):
        missing(given)


# ------------------------------------------------------------------ the configuration


def test_only_two_keys_of_the_configuration_are_taken(given: dict[str, Path], tmp_path: Path) -> None:
    found = read(given, tmp_path)
    given_in = [step.stdin for _, step in found.copy.configure] + [step.stdin for step in found.copy.restore.steps]
    assert [json.loads(text) for text in given_in if text] == [{"max_file_size": 5242880}, {"encryption_key": KEY}]
    commands = [word for step in found.copy.restore.steps for word in step.command]
    assert KEY not in " ".join(commands) and found.masked == (KEY,)
    assert KEY not in repr(incoming.config(given[CONFIG], Settings())) and KEY not in " ".join(found.notes)


@pytest.mark.parametrize("size", ["5", -1, 0, True, 2**50, [1]])
def test_a_strange_size_is_left_behind(given: dict[str, Path], size: Any) -> None:
    given[CONFIG].write_bytes(config(max_file_size=size))
    assert json.loads(incoming.config(given[CONFIG], Settings()).text()) == {"encryption_key": KEY}


def test_into_production_nothing_is_switched_off(given: dict[str, Path], tmp_path: Path) -> None:
    asked: list[Any] = []

    def ask(service: str, command: tuple[str, ...], text: str) -> str:
        asked.append(service)
        return "OK\n"

    found = read(given, tmp_path)
    assert found.copy.settle is None and found.copy.clean(ask) == [] and not asked
    found.copy.check(ask)
    assert asked == ["queue", "cache"]  # the jobs of the data that was there before
    assert found.warnings == ()
    given[CONFIG].write_bytes(config(encryption_key=None))
    [warning] = read(given, tmp_path).warnings
    assert "encryption key was missing" in warning


@pytest.mark.parametrize("stage", ["staging", "development"])
def test_elsewhere_it_is_made_safe_as_a_copy_of_production(
    given: dict[str, Path], tmp_path: Path, copy: sqlite3.Connection, stage: str
) -> None:
    found, database = read(given, tmp_path, stage), Database(copy)
    [_, (_, step)] = found.copy.configure
    assert json.loads(step.stdin) == {"max_file_size": 5242880, "mute_emails": 1, "pause_scheduler": 1}
    assert KEY not in "".join(step.stdin for step in found.copy.restore.steps)  # as with a copy: the passwords go
    assert found.warnings == ()
    # data of an older version, without a field the panel switches off: it is migrated in between
    copy.execute("DELETE FROM tabDocField WHERE parent = 'Webhook' AND fieldname = 'enabled'")
    copy.execute("DELETE FROM tabDocField WHERE parent = 'Google Settings' AND fieldname = 'api_key'")
    found.copy.settle(database.ask)
    one = lambda text: copy.execute(text).fetchone()[0]  # noqa: E731
    assert one("SELECT COUNT(*) FROM __Auth WHERE encrypted = 1") == 0
    assert one("SELECT value FROM tabSingles WHERE doctype = 'Google Settings' AND field = 'enable'") == "0"
    assert one("SELECT COUNT(*) FROM tabWebhook WHERE enabled = 0") == 0
    copy.execute("INSERT INTO tabDocField VALUES ('Webhook', 'DocType', 'enabled')")
    copy.execute("INSERT INTO tabDocField VALUES ('Google Settings', 'DocType', 'api_key')")
    found.copy.clean(database.ask)
    found.copy.check(database.ask)
    assert one("SELECT SUM(enabled) FROM tabWebhook") == 0


def test_the_files_of_the_instance_go_before_the_others_come(given: dict[str, Path], tmp_path: Path) -> None:
    site = tmp_path / "site"
    for kind in ("public", "private"):
        (site / kind / "files").mkdir(parents=True)
        (site / kind / "files" / "old.txt").write_text("old")
    (site / "private" / "backups").mkdir()
    for stage in ("production", "staging"):
        service, step = read(given, tmp_path, stage).copy.configure[0]
        assert service == "web"
        subprocess.run([*step.command[:-1], str(site)], check=True)
        assert sorted(str(p.relative_to(site)) for p in site.rglob("*")) == [
            "private", "private/backups", "private/files", "public", "public/files",
        ]  # fmt: skip


def test_the_configuration_is_put_back_as_it_was(tmp_path: Path) -> None:
    saved = {"db_password": "old", "encryption_key": "K", "own": 1}
    copy = FrappeFramework(Settings()).put_back(STAMP, {CONFIG: json.dumps(saved)})
    step = next(step for step in copy.restore.steps if RESET_KEYS in step.command)
    path = tmp_path / "site_config.json"
    path.write_text(json.dumps({"db_name": "_n", "db_password": "now", "mute_emails": 1, "maintenance_mode": 1}))
    subprocess.run([sys.executable, *step.command[1:-1], str(path)], input=step.stdin, text=True, check=True)
    assert json.loads(path.read_text()) == {"db_name": "_n", "db_password": "now", "encryption_key": "K", "own": 1}
    assert len(FrappeFramework(Settings()).put_back(STAMP, {}).restore.steps) == 2


# ------------------------------------------------------------------ the archives


def names(path: Path) -> dict[str, bytes | None]:
    with tarfile.open(path) as made:
        return {one.name: (made.extractfile(one).read() if one.isfile() else None) for one in made}  # type: ignore[union-attr]


@pytest.mark.parametrize("mode", ["w", "w:gz"])
def test_the_archives_are_written_under_the_instances_site(given: dict[str, Path], tmp_path: Path, mode: str) -> None:
    given[FILES].write_bytes(archive(files={"é" * 100 + ".txt": b"1", "b c.txt": b""}, mode=mode))
    found = read(given, tmp_path)
    assert names(tmp_path / "anew" / FILES) == {
        "./site.internal/public/files": None,
        f"./site.internal/public/files/{'é' * 100}.txt": b"1",
        "./site.internal/public/files/b c.txt": b"",
    }
    assert names(tmp_path / "anew" / PRIVATE_FILES)["./site.internal/private/files/deep/b.txt"] == b"secret"
    assert [file.name for file in found.copy.restore.files] == [DATABASE, FILES, PRIVATE_FILES]
    assert "4 files and folders" not in found.notes[0] and "5 files and folders" in found.notes[0]


def test_an_archive_that_was_not_given_is_an_empty_one(given: dict[str, Path], tmp_path: Path) -> None:
    del given[FILES]
    read(given, tmp_path)
    assert names(tmp_path / "anew" / FILES) == {"./site.internal/public/files": None}


def with_member(name: str, kind: bytes = tarfile.REGTYPE, link: str = "", size: int = 0) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as made:
        info = tarfile.TarInfo(name)
        info.type, info.linkname, info.size = kind, link, size
        made.addfile(info, io.BytesIO(b"x" * size))
    return buffer.getvalue()


BASE = "./old.example/public/files"


@pytest.mark.parametrize(
    ("content", "says"),
    [
        (with_member("/etc/passwd"), "unsafe path"),
        (with_member("//old.example/public/files/a"), "unsafe path"),
        (with_member(f"{BASE}/../../site_config.json"), "unsafe path"),
        (with_member("../a"), "unsafe path"),
        (with_member(f"{BASE}/a\\b"), "unsafe path"),
        (with_member(f"{BASE}/a", tarfile.SYMTYPE, "../../site_config.json"), "a link"),
        (with_member(f"{BASE}/a", tarfile.LNKTYPE, f"{BASE}/b"), "a link"),
        (with_member(BASE, tarfile.SYMTYPE, "/mnt/files"), "a link"),
        (with_member(f"{BASE}/a", tarfile.CHRTYPE), "neither a file nor a folder"),
        (with_member(f"{BASE}/a", tarfile.BLKTYPE), "neither a file nor a folder"),
        (with_member(f"{BASE}/a", tarfile.FIFOTYPE), "neither a file nor a folder"),
        (with_member("./old.example/site_config.json"), "outside their folder"),
        (with_member("./old.example/public/a"), "outside their folder"),
        (with_member("./a/b/public/files/a"), "outside their folder"),
        (with_member("./old.example/private/files/a"), "outside their folder"),
        (with_member(BASE), "not one that bench backup made"),
        (archive()[:900], "damaged or not complete"),
        (archive(mode="w:gz")[:-20], "damaged or not complete"),
        (b"\x1f\x8bnothing", "damaged or not complete"),
    ],
)
def test_an_unsafe_archive_is_refused(given: dict[str, Path], tmp_path: Path, content: bytes, says: str) -> None:
    given[FILES].write_bytes(content)
    with pytest.raises(ImportProblem, match=says):
        read(given, tmp_path)


@pytest.mark.parametrize("kind", [tarfile.XHDTYPE, tarfile.GNUTYPE_LONGNAME])
def test_a_name_that_would_fill_the_memory_is_refused(given: dict[str, Path], tmp_path: Path, kind: bytes) -> None:
    header = tarfile.TarInfo("x")
    header.type, header.size = kind, 2**40
    given[FILES].write_bytes(header.tobuf(tarfile.GNU_FORMAT) + b"\0" * 2048)
    with pytest.raises(ImportProblem, match="too long"):
        read(given, tmp_path)


def test_the_limits_count_both_archives(given: dict[str, Path], tmp_path: Path) -> None:
    given[FILES].write_bytes(archive(files={"a": b"x" * 700}))
    given[PRIVATE_FILES].write_bytes(archive("private", files={"b": b"x" * 700}))
    with pytest.raises(ImportProblem, match="FRAPPE_IMPORT_FILES_MAX_GB"):
        read(given, tmp_path, frappe_import_files_max_gb=1000 / 2**30)
    with pytest.raises(ImportProblem, match="FRAPPE_IMPORT_FILES_MAX_COUNT"):
        read(given, tmp_path, frappe_import_files_max_count=3)
    read(given, tmp_path, frappe_import_files_max_gb=1400 / 2**30, frappe_import_files_max_count=4)


# ------------------------------------------------------------------ the apps


def test_an_app_the_instance_does_not_have_is_refused(given: dict[str, Path], tmp_path: Path) -> None:
    with pytest.raises(
        ImportProblem, match="uses an app this instance does not have: erpnext. Create an instance with"
    ):
        read(given, tmp_path, ours={"frappe": "16.68.0"})


@pytest.mark.parametrize(
    ("theirs", "says"),
    [
        ({"frappe": "16.69.0", "erpnext": "16.60.0"}, "frappe 16.69.0, which is newer than the 16.68.0"),
        ({"frappe": "17.0.0-dev", "erpnext": "16.60.0"}, "newer"),
        ({"frappe": "16.68.0", "erpnext": "16.64.1"}, "Update the instance first"),
        ({"frappe": "14.9.0", "erpnext": "14.0.0"}, "too far apart"),
        ({"frappe": "unknown", "erpnext": "16.60.0"}, "cannot be compared"),
    ],
)
def test_versions_that_do_not_fit_are_refused(
    given: dict[str, Path], tmp_path: Path, theirs: dict[str, str], says: str
) -> None:
    given[DATABASE].write_bytes(packed(dump(theirs)))
    with pytest.raises(ImportProblem, match=says):
        read(given, tmp_path)


def test_an_older_site_is_taken_and_said(given: dict[str, Path], tmp_path: Path) -> None:
    given[DATABASE].write_bytes(packed(dump({"frappe": "15.90.0", "shop": "x"})))
    notes = read(given, tmp_path, ours={**OURS, "shop": "1.0"}).notes
    assert "earlier major version" in " ".join(notes)
    assert "The versions of shop could not be compared." in notes
    assert "The site does not use these apps of the instance: erpnext." in notes
    with pytest.raises(ImportProblem, match="instance of the same version"):
        read(given, tmp_path, ours={**OURS, "shop": "1.0"}, frappe_import_older_versions=0)


def test_the_versions_come_from_the_instances_code(tmp_path: Path) -> None:
    for app, text in {"frappe": '__version__ = "16.68.0"\n', "shop": "x = 1\n"}.items():
        (tmp_path / "apps" / app / app).mkdir(parents=True)
        (tmp_path / "apps" / app / app / "__init__.py").write_text(text)
    (tmp_path / "apps" / "no_app").mkdir()
    service, step, versions = FrappeFramework(Settings()).code_versions()
    done = subprocess.run([sys.executable, *step.command[1:]], cwd=tmp_path, capture_output=True, text=True, check=True)
    assert service == "web" and versions("a warning\n" + done.stdout) == {"frappe": "16.68.0", "shop": None}


# ------------------------------------------------------------------ the scheduler


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        ("('System Settings','enable_scheduler','1'),\n('Other','a','b');", "enable-scheduler"),
        ("('Other','a','b'),('System Settings','enable_scheduler','1');", "enable-scheduler"),
        ("('System Settings','enable_scheduler','0');", "disable-scheduler"),
        ("('Other','a','(\\'System Settings\\',\\'enable_scheduler\\',\\'1\\')');", "disable-scheduler"),
        ("('Other','a','b');", "disable-scheduler"),
    ],
)
def test_timed_jobs_are_on_as_they_were_where_the_data_is_from(
    given: dict[str, Path], tmp_path: Path, rows: str, expected: str
) -> None:
    """`bench restore` sets them as they are in the instance, and a new one has them off."""
    (tmp_path / "bench").write_text('#!/bin/sh\necho "$*"\n')
    (tmp_path / "bench").chmod(0o755)
    database = tmp_path / "database.sql.gz"
    database.write_bytes(packed(f"INSERT INTO `tabSingles` VALUES\n{rows}\n"))
    for one_copy in (read(given, tmp_path).copy, FrappeFramework(Settings()).put_back(STAMP, {CONFIG: "{}"})):
        [at] = [n for n, one in enumerate(one_copy.restore.steps) if "-scheduler" in " ".join(one.command)]
        command = one_copy.restore.steps[at].command
        assert at == 1 and command[-1] == one_copy.restore.files[0].path  # right after the database
        ran = subprocess.run(
            [*command[:-1], str(database)], env={"PATH": f"{tmp_path}:/usr/bin:/bin"}, capture_output=True, text=True
        )
        assert ran.returncode == 0 and ran.stdout.strip() == f"--site site.internal {expected}"


def test_a_safe_copy_leaves_the_timed_jobs_to_the_settings(given: dict[str, Path], tmp_path: Path) -> None:
    steps = read(given, tmp_path, "staging").copy.restore.steps
    assert not [one for one in steps if "-scheduler" in " ".join(one.command)]
