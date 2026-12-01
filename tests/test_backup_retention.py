"""Local backup retention (instances/backup_retention.py, Task 103): by age and kind, never the newest good backup,
nothing while a job runs, nothing while it is off, idempotent, audit-logged."""

from __future__ import annotations

import os
import time
import zipfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from sudoo.config import live, settings
from sudoo.instances import backup_retention as retention
from sudoo.instances import backups

DAY = 86400
NOW = 2_000_000_000.0


def make(name: str, kind: str, age_days: float, good: bool = True) -> str:
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime(NOW - age_days * DAY))
    path = Path(settings.backups_dir) / f"{name}__db__{stamp}__{kind}.zip"
    path.parent.mkdir(parents=True, exist_ok=True)
    if good:
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("dump.sql", "x")
    else:
        path.write_bytes(b"not a zip")
    os.utime(path, (NOW - age_days * DAY, NOW - age_days * DAY))
    return path.name


@pytest.fixture(autouse=True)
def clean(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    folder = Path(settings.backups_dir)
    folder.mkdir(parents=True, exist_ok=True)
    for file in folder.glob("*.zip"):
        file.unlink()
    live.change({"backup_retention": True})
    monkeypatch.setattr(retention.jobs, "any_unfinished", lambda: False)
    monkeypatch.setattr(retention.jobs, "busy", lambda name: False)
    monkeypatch.setattr(retention.store, "exists", lambda name: True)
    monkeypatch.setattr(
        retention.store, "read_env", lambda name: {"STAGE": "production" if name.startswith("prod") else "staging"}
    )
    monkeypatch.setattr(retention.store, "names", lambda: ["prod-a", "dev-a"])
    yield
    for file in folder.glob("*.zip"):
        file.unlink()
    live.change({"backup_retention": None})


def left() -> set[str]:
    return {p.name for p in Path(settings.backups_dir).glob("*.zip")}


def test_nothing_is_deleted_while_retention_is_off() -> None:
    old = make("prod-a", "daily", 400)
    live.change({"backup_retention": False})
    assert retention.run(NOW) == [] and old in left()


def test_age_decides_by_kind_and_stage() -> None:
    keep = [make("prod-a", "daily", 13), make("dev-a", "daily", 6), make("prod-a", "manual", 29)]
    gone = [make("prod-a", "daily", 15), make("dev-a", "daily", 8), make("dev-a", "before-update", 9)]
    old_manual = make("prod-a", "manual", 31)
    newer_good = make("prod-a", "manual", 29.5)
    assert set(retention.run(NOW)) == set(gone) | {old_manual}
    assert left() >= set(keep) | {newer_good} and not (left() & set(gone))


def test_the_newest_good_backup_is_kept_however_old() -> None:
    only = make("dev-a", "manual", 900)
    assert retention.run(NOW) == [] and only in left()
    # a newer but unreadable file does not count as good: the older readable one is kept
    broken = make("dev-a", "daily", 100, good=False)
    assert retention.run(NOW) == [broken] and only in left()


def test_safety_copies_and_kept_update_backups_are_never_deleted(monkeypatch: pytest.MonkeyPatch) -> None:
    safety = [make("prod-a", "before-restore", 50), make("prod-a", "before-rollback", 50)]
    kept_update = make("prod-a", "before-update", 50)
    make("prod-a", "manual", 1)
    monkeypatch.setattr(retention.STATE, "get", lambda name: {"keep_backups": [kept_update]})
    assert retention.run(NOW) == [] and left() >= set(safety) | {kept_update}


def test_nothing_is_deleted_while_a_job_runs_and_a_second_run_deletes_nothing_more(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    make("prod-a", "manual", 1)
    old = make("prod-a", "daily", 60)
    monkeypatch.setattr(retention.jobs, "any_unfinished", lambda: True)
    assert retention.run(NOW) == [] and old in left()
    monkeypatch.setattr(retention.jobs, "any_unfinished", lambda: False)
    assert retention.run(NOW) == [old]
    assert retention.run(NOW) == []


def test_deletions_are_audit_logged(monkeypatch: pytest.MonkeyPatch) -> None:
    logged: list[tuple[str, ...]] = []
    monkeypatch.setattr(retention.audit, "record", lambda *args, **kwargs: logged.append(args))
    make("prod-a", "manual", 1)
    old = make("prod-a", "daily", 60)
    retention.run(NOW)
    assert logged and logged[0][2] == "backup deleted by retention" and old not in left()


def test_bounds_and_defaults() -> None:
    from sudoo import config

    assert settings.backup_keep_days_production == 14 and settings.backup_keep_days_other == 7
    assert settings.backup_keep_manual_days == 30 and not config.Settings(_env_file=None).backup_retention
    for key in config.BACKUP_RETENTION_SETTINGS:
        assert key in config.EDITABLE
    with pytest.raises(Exception):  # noqa: B017 - pydantic's validation error
        config.Settings(_env_file=None, backup_keep_days_production=0)


def test_the_job_is_registered() -> None:
    assert backups.KINDS and retention.RETENTION_CHECK_SECONDS == 3600
