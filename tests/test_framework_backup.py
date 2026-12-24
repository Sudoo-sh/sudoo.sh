"""A backup of several files (frameworks/data.py): secrets are never in the archive, and what comes back is what was
saved."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from sudoo.core import vault
from sudoo.frameworks.data import Backup, BackupError, BackupFile, forget, pack, seal, unpack, unseal

PLAN = Backup(
    "web", ("make",), (BackupFile("data.gz", "/d"), BackupFile("files.tar", "/f"), BackupFile("conf", "/c", secret=True)),
    ("rm",),
)  # fmt: skip
NAME = "shop__site__20261222-101500__manual.zip"


@pytest.fixture
def made(tmp_path: Path) -> Path:
    for name, text in (("data.gz", "rows"), ("files.tar", "x" * 3_000_000), ("conf", "K3Y")):
        (tmp_path / name).write_text(text)
    return tmp_path


def test_the_archive_comes_back_as_it_was(made: Path, tmp_path_factory: pytest.TempPathFactory) -> None:
    pack(made / NAME, made, PLAN, {"framework": "sample"})
    into = tmp_path_factory.mktemp("restore")
    about = unpack(made / NAME, into)
    assert (about["framework"], about["kept_apart"]) == ("sample", ["conf"])
    assert {file.name: file.read_bytes() for file in into.iterdir()} == {
        name: (made / name).read_bytes() for name in ("data.gz", "files.tar")
    }


def test_no_secret_is_in_the_archive(made: Path) -> None:
    pack(made / NAME, made, PLAN, {})
    assert b"K3Y" not in (made / NAME).read_bytes()
    assert zipfile.ZipFile(made / NAME).namelist() == ["data.gz", "files.tar", "manifest.json"]
    assert (made / NAME).stat().st_mode & 0o777 == 0o600


def test_the_secrets_are_kept_apart_and_encrypted(made: Path) -> None:
    store = made / "apart"
    seal(NAME, made, PLAN, store)
    [file] = store.iterdir()
    assert "K3Y" not in file.read_text() and file.stat().st_mode & 0o777 == 0o600
    assert unseal(NAME, store) == {"conf": "K3Y"}
    assert unseal(NAME.replace("shop", "other"), store) == {}
    # those of one backup cannot be passed off as another's
    file.rename(store / f"{NAME.replace('shop', 'other')}.sealed")
    with pytest.raises(vault.VaultError):
        unseal(NAME.replace("shop", "other"), store)


def test_the_secrets_go_with_the_backup(made: Path) -> None:
    seal(NAME, made, PLAN, made / "apart")
    forget(NAME, made / "apart")
    assert unseal(NAME, made / "apart") == {}
    forget(NAME, made / "apart")  # nothing there: no error


@pytest.mark.parametrize("missing", ["data.gz", "conf"])
def test_a_backup_with_a_missing_or_empty_file_is_not_kept(made: Path, missing: str) -> None:
    (made / missing).write_text("")
    with pytest.raises(BackupError, match=missing):
        pack(made / NAME, made, PLAN, {})
    (made / missing).unlink()
    with pytest.raises(BackupError, match=missing):
        pack(made / NAME, made, PLAN, {})
    assert not list(made.glob("shop__*"))


def rewritten(archive: Path, **files: str) -> Path:
    with zipfile.ZipFile(archive) as old:
        content = {name: old.read(name) for name in old.namelist()} | {k: v.encode() for k, v in files.items()}
    changed = archive.with_name("changed.zip")
    with zipfile.ZipFile(changed, "w") as new:
        for name, data in content.items():
            new.writestr(name, data)
    return changed


def test_a_changed_archive_is_refused(made: Path, tmp_path_factory: pytest.TempPathFactory) -> None:
    pack(made / NAME, made, PLAN, {})
    for text in ("ROWS", "rows and more", "r"):
        with pytest.raises(BackupError, match="not the file that was saved"):
            unpack(rewritten(made / NAME, **{"data.gz": text}), tmp_path_factory.mktemp("restore"))
    evil = json.dumps({"files": {"../evil": {"sha256": "", "size": 1}}})
    with pytest.raises(BackupError, match="cannot have"):
        unpack(rewritten(made / NAME, **{"manifest.json": evil}), tmp_path_factory.mktemp("restore"))
    (made / "other.zip").write_text("no archive")
    with pytest.raises(BackupError, match="damaged"):
        unpack(made / "other.zip", tmp_path_factory.mktemp("restore"))


@pytest.mark.parametrize("name", ["../x", "", "a/b", ".hidden", "manifest.json"])
def test_the_names_of_files_are_plain(name: str) -> None:
    with pytest.raises(ValueError):
        BackupFile(name, "/x")
