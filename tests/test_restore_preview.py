"""Restore preview and capacity preflight (instances/restore_preview.py): before a restore the person sees what the
backup holds and what it replaces, and the panel checks free disk and memory first; with RESTORE_PREFLIGHT on (the
default) a restore without enough of either is refused with the reason. Docker never runs: the figures are given."""

from __future__ import annotations

import json
import zipfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from sudoo.config import live, settings
from sudoo.instances import restore_preview

MB = 1024**2


def _zip(path: Path, dump: bytes = b"x" * 1000, files: dict[str, bytes] | None = None, manifest: object = None) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("dump.sql", dump)
        for name, data in (files or {}).items():
            archive.writestr(f"filestore/{name}", data)
        if manifest is not None:
            archive.writestr("manifest.json", json.dumps(manifest))
    return path


@pytest.fixture
def defaults() -> Iterator[None]:
    yield
    for key in ("restore_preflight", "restore_space_margin_percent", "restore_min_free_memory_mb"):
        live.change({key: None})


def test_contents_reads_sizes_and_modules_from_the_archive(tmp_path: Path) -> None:
    path = _zip(
        tmp_path / "a.zip",
        dump=b"d" * 3000,
        files={"ab/1": b"f" * 500, "cd/2": b"f" * 700},
        manifest={"version": "18.0", "modules": {"base": "18.0.1", "sale": "18.0.2"}},
    )
    found = restore_preview.contents(path)
    assert found == {"database_bytes": 3000, "files_bytes": 1200, "files": 2, "modules": ["base", "sale"]}


def test_contents_without_a_module_list_says_none(tmp_path: Path) -> None:
    assert restore_preview.contents(_zip(tmp_path / "b.zip", manifest={"version": "18.0"}))["modules"] is None
    assert restore_preview.contents(_zip(tmp_path / "c.zip"))["modules"] is None
    listed = _zip(tmp_path / "d.zip", manifest={"modules": ["sale", "base", 3]})
    assert restore_preview.contents(listed)["modules"] == ["base", "sale"]


def test_contents_of_an_unreadable_file_is_empty(tmp_path: Path) -> None:
    broken = tmp_path / "broken.zip"
    broken.write_bytes(b"not a zip")
    assert restore_preview.contents(broken) == {
        "database_bytes": None,
        "files_bytes": None,
        "files": 0,
        "modules": None,
    }


def test_space_needed_counts_the_saved_state_and_the_restored_data_with_the_margin(defaults: None) -> None:
    live.change({"restore_space_margin_percent": 20})
    # the before-restore backup of the current state (its size, at most), then the restored data plus 20 %
    assert restore_preview.space_needed({"database_bytes": 100, "files_bytes": 50}, current_bytes=40) == 40 + 180
    live.change({"restore_space_margin_percent": 0})
    assert restore_preview.space_needed({"database_bytes": 100, "files_bytes": 50}, current_bytes=None) == 150
    assert restore_preview.space_needed({"database_bytes": None, "files_bytes": None}, current_bytes=None) == 0


def test_check_passes_with_room_and_names_each_missing_resource(defaults: None) -> None:
    live.change({"restore_min_free_memory_mb": 512})
    ok = restore_preview.check(needed=100 * MB, free_disk=200 * MB, free_memory=600 * MB)
    assert ok == {"ok": True, "reasons": [], "needed_bytes": 100 * MB, "free_disk_bytes": 200 * MB,
                  "free_memory_bytes": 600 * MB, "min_memory_bytes": 512 * MB}  # fmt: skip
    short = restore_preview.check(needed=300 * MB, free_disk=200 * MB, free_memory=100 * MB)
    assert not short["ok"]
    assert short["reasons"] == [
        "Not enough free disk: the restore needs about 300 MB, the server has 200 MB free.",
        "Not enough free memory: Odoo needs at least 512 MB to start again, the server has 100 MB free.",
    ]


def test_check_at_the_exact_limit_passes(defaults: None) -> None:
    live.change({"restore_min_free_memory_mb": 100})
    assert restore_preview.check(needed=50, free_disk=50, free_memory=100 * MB)["ok"]


def test_unknown_memory_is_not_a_refusal(defaults: None) -> None:
    assert restore_preview.check(needed=1, free_disk=10, free_memory=None)["ok"]


def test_refusal_only_while_the_preflight_is_on(defaults: None) -> None:
    short = restore_preview.check(needed=300, free_disk=200, free_memory=None)
    assert restore_preview.refusal(short) == short["reasons"][0]
    live.change({"restore_preflight": False})
    assert restore_preview.refusal(short) is None
    live.change({"restore_preflight": True})
    assert restore_preview.refusal(restore_preview.check(needed=1, free_disk=2, free_memory=None)) is None


def test_a_backup_entry_without_a_file_counts_as_unknown_sizes(defaults: None, monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo.instances import disk_use

    monkeypatch.setattr(disk_use, "usage", lambda name: {"total_bytes": None})
    monkeypatch.setattr(restore_preview, "free_disk", lambda: 10)
    monkeypatch.setattr(restore_preview, "free_memory", lambda: None)
    found = restore_preview.preflight("any", {"db": "x"})
    assert found["ok"] and found["needed_bytes"] == 0


def test_module_changes_compare_the_backup_with_now() -> None:
    assert restore_preview.module_changes(["base", "sale", "crm"], {"base", "sale", "stock"}) == {
        "added": ["crm"],
        "removed": ["stock"],
        "same": 2,
    }
    assert restore_preview.module_changes(None, {"base"}) is None
    assert restore_preview.module_changes(["base"], None) is None


def test_free_memory_reads_mem_available(tmp_path: Path) -> None:
    meminfo = tmp_path / "meminfo"
    meminfo.write_text("MemTotal:  8000000 kB\nMemAvailable:    2048 kB\n")
    assert restore_preview.free_memory(meminfo) == 2048 * 1024
    meminfo.write_text("MemTotal: 1 kB\n")
    assert restore_preview.free_memory(meminfo) is None
    assert restore_preview.free_memory(tmp_path / "missing") is None


def test_settings_defaults() -> None:
    assert settings.restore_preflight is True
    assert settings.restore_space_margin_percent == 10
    assert settings.restore_min_free_memory_mb == 256


def test_a_backup_records_its_installed_modules_in_the_manifest(monkeypatch: pytest.MonkeyPatch) -> None:
    import tarfile

    from sudoo.core import jobs
    from sudoo.instances import backups

    def fake_run_to_file(cmd: list[str], path: Path, what: str) -> None:
        if cmd[1] == "exec":
            path.write_text("-- dump\n")
            return
        with tarfile.open(path, "w"):
            pass

    monkeypatch.setattr(backups, "_run_to_file", fake_run_to_file)
    monkeypatch.setattr(backups, "installed_modules", lambda name, db: {"sale", "base"})
    settings.backups_dir.mkdir(parents=True, exist_ok=True)
    facts = {"version": "18.0", "edition": "community", "instance_id": ""}
    job = jobs.Job("rp-mods", "Back up", "backup", "admin1")
    target = backups._backup_database(job, "rp-mods", "rp_mods", facts, "20261201-000000", "manual")
    try:
        assert restore_preview.contents(target)["modules"] == ["base", "sale"]
        monkeypatch.setattr(backups, "installed_modules", lambda name, db: set())
        other = backups._backup_database(job, "rp-mods", "rp_mods", facts, "20261201-000001", "manual")
        assert restore_preview.contents(other)["modules"] is None  # not readable: not recorded
        other.unlink()
    finally:
        target.unlink()


def test_sizes_in_the_reasons_switch_to_gb_at_one_gb() -> None:
    assert restore_preview._size(1024 * MB) == "1.0 GB"
    assert restore_preview._size(1024 * MB - 1) == "1024 MB"
    assert restore_preview._size(1536 * MB) == "1.5 GB"
    assert restore_preview._size(1) == "1 MB" and restore_preview._size(0) == "0 MB"
    assert restore_preview._size(3 * MB) == "3 MB"


def test_space_needed_is_a_whole_number_of_bytes(defaults: None) -> None:
    live.change({"restore_space_margin_percent": 10})
    needed = restore_preview.space_needed({"database_bytes": 5, "files_bytes": 0}, current_bytes=None)
    assert needed == 5 and isinstance(needed, int)


def test_preflight_reads_the_backup_archive_and_the_instance_size(
    defaults: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo.instances import disk_use

    live.change({"restore_space_margin_percent": 0, "restore_min_free_memory_mb": 1})
    settings.backups_dir.mkdir(parents=True, exist_ok=True)
    name = "rp-pre__rp_db__20261215-100000__manual.zip"
    path = _zip(settings.backups_dir / name, dump=b"d" * 3000, files={"ab/1": b"f" * 1000})
    try:
        monkeypatch.setattr(disk_use, "usage", lambda instance: {"total_bytes": 500 if instance == "rp-pre" else 0})
        monkeypatch.setattr(restore_preview, "free_disk", lambda: 4499)
        monkeypatch.setattr(restore_preview, "free_memory", lambda: MB // 2)
        found = restore_preview.preflight("rp-pre", {"file": name})
        assert found["needed_bytes"] == 500 + 4000 and found["free_memory_bytes"] == MB // 2
        assert not found["ok"] and len(found["reasons"]) == 2  # 1 byte of disk short, and too little memory
    finally:
        path.unlink()
