"""Before-update backups (instances/backups.py, BK-8): each update no longer deletes the previous one. An instance keeps
its newest BACKUPS_KEEP_BEFORE_UPDATE (3; 0: no limit) of them per database; an older one is deleted only when it is
older than BACKUP_DELETE_PROTECT_HOURS and is not the newest backup of its instance, and every deletion the panel
makes on its own is written to the audit log with the reason."""

from __future__ import annotations

import itertools
import os
import shutil
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from sudoo.config import Settings, live, settings
from sudoo.core import audit, jobs
from sudoo.core.state import STATE
from sudoo.instances import backups, store

NAME = "bku"
HOUR = 3600


_OFFSETS = itertools.count(0, 7919)


class Clock:
    """Each backup is taken one step later; its file gets that time."""

    def __init__(self) -> None:
        self.now = time.time() - 100 * HOUR - next(_OFFSETS)  # file names differ from one test to the next
        self.step = 10 * HOUR


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Iterator[Clock]:
    clock = Clock()
    settings.backups_dir.mkdir(parents=True, exist_ok=True)
    store.folder(NAME).mkdir(parents=True, exist_ok=True)
    store.write_env(NAME, {"ODOO_VERSION": "18.0", "EDITION": "community"})

    def write(job: jobs.Job, name: str, db: str, facts: Any, stamp: str, kind: str) -> Path:
        clock.now += clock.step
        stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime(clock.now))
        path = settings.backups_dir / f"{name}__{db}__{stamp}__{kind}.zip"
        path.write_bytes(b"zip")
        os.utime(path, (clock.now, clock.now))
        return path

    monkeypatch.setattr(backups, "_database_up", lambda job, name: None)
    monkeypatch.setattr(backups, "_backup_database", write)
    monkeypatch.setattr(backups.odoo, "databases", lambda name: ["bku"])
    yield clock
    STATE.remove(NAME)
    shutil.rmtree(store.folder(NAME), ignore_errors=True)
    shutil.rmtree(settings.backups_dir, ignore_errors=True)
    live.change(dict.fromkeys(live.overrides()))


def _update(count: int) -> list[Path]:
    job = jobs.Job(NAME, "Get latest code", "update", "admin1")
    return [backups.create(job, NAME, "before-update")[0] for _ in range(count)]


def _deletions(files: list[Path]) -> list[dict[str, Any]]:
    """The audit entries of automatic deletions of these backups."""
    names = {p.name for p in files}
    return [e for e in audit.latest(200, instance=NAME) if e["event"] == "backup deleted automatically"
            and (e.get("detail") or "").split(":")[0] in names]  # fmt: skip


def test_three_are_kept_by_default() -> None:
    assert Settings().backups_keep_before_update == 3


def test_an_update_keeps_the_earlier_before_update_backups(clock: Clock) -> None:
    saved = _update(5)
    assert [p.exists() for p in saved] == [False, False, True, True, True]


def test_each_automatic_deletion_is_audit_logged_with_the_reason(clock: Clock) -> None:
    saved = _update(4)
    (entry,) = _deletions(saved)
    assert "BACKUPS_KEEP_BEFORE_UPDATE" in entry["detail"] and entry["user"] == "panel"


def test_no_limit_keeps_them_all(clock: Clock) -> None:
    live.change({"backups_keep_before_update": 0})
    saved = _update(5)
    assert all(p.exists() for p in saved) and _deletions(saved) == []


def test_a_backup_younger_than_the_delete_protection_stays(clock: Clock) -> None:
    clock.now = time.time() - 2 * HOUR
    clock.step = 60  # five updates within minutes, as in the QA run
    saved = _update(5)
    assert all(p.exists() for p in saved)  # all younger than BACKUP_DELETE_PROTECT_HOURS (24)
    live.change({"backup_delete_protect_hours": 0})
    more = _update(1)
    assert [p.exists() for p in [*saved, *more]] == [False, False, False, True, True, True]


def test_a_limit_of_one_keeps_only_the_latest(clock: Clock) -> None:
    live.change({"backups_keep_before_update": 1, "backup_delete_protect_hours": 0})
    saved = _update(2)
    assert not saved[0].exists() and saved[1].exists()


def test_one_kept_for_a_restore_by_hand_stays(clock: Clock) -> None:
    first, second = _update(2)
    STATE.update(NAME, keep_backups=[first.name])
    later = _update(3)
    assert first.exists() and not second.exists() and all(p.exists() for p in later)
