"""Verified recovery (instances/restore_test.py): production's latest backup is restored into a temporary instance
every RESTORE_TEST_EVERY_DAYS days (0, the default: never; each project can change it), checked and deleted again;
the result is kept and shown as "Last verified restore". Docker never runs: creating, checking and deleting the
temporary instance are stand-ins."""

from __future__ import annotations

import time
from collections.abc import Iterator
from typing import Any

import pytest

from sudoo import projects
from sudoo.config import live, settings
from sudoo.core import jobs
from sudoo.instances import restore_test
from sudoo.storage import storage

DAY = 86400


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    yield
    for key in list(storage().all(restore_test.COLLECTION)):
        storage().delete(restore_test.COLLECTION, key)
    live.change({"restore_test_every_days": None, "restore_test_results_kept": None, "restore_test_offsite": None})


def test_off_by_default_and_due_after_the_interval() -> None:
    assert settings.restore_test_every_days == 0
    now = 1_000_000.0
    assert not restore_test.due(None, 0, now)
    assert restore_test.due(None, 7, now)  # never tested: due at once
    assert not restore_test.due(now - 7 * DAY + 1, 7, now)
    assert restore_test.due(now - 7 * DAY, 7, now)


def test_the_project_option_wins_over_the_setting() -> None:
    live.change({"restore_test_every_days": 7})
    assert restore_test.every_days({"options": {}}) == 7
    assert restore_test.every_days({"options": {"restore_test_every_days": 0}}) == 0
    assert restore_test.every_days({"options": {"restore_test_every_days": 3}}) == 3
    assert projects.OPTIONS["restore_test_every_days"] == "restore_test_every_days"


def test_evaluate_passes_when_everything_holds() -> None:
    found = restore_test.evaluate(database=True, login=True, expected=["base", "sale"], installed={"base", "sale"})
    assert found == {
        "ok": True,
        "checks": {"database": "ok", "login": "ok", "modules": "ok"},
        "reason": None,
        "modules": {"expected": 2, "found": 2},
    }


def test_evaluate_names_the_first_failure() -> None:
    no_db = restore_test.evaluate(database=False, login=False, expected=["base"], installed=None)
    assert not no_db["ok"] and no_db["reason"] == "The restored database could not be opened."
    assert no_db["checks"] == {"database": "failed", "login": "failed", "modules": "unknown"}
    no_login = restore_test.evaluate(database=True, login=False, expected=None, installed={"base"})
    assert no_login["reason"] == "The administrator could not sign in to the restored database."
    assert no_login["checks"]["modules"] == "unknown" and no_login["modules"] == {"expected": None, "found": 1}
    fewer = restore_test.evaluate(database=True, login=True, expected=["base", "sale", "crm"], installed={"base"})
    assert fewer["reason"] == "The restored database has 1 installed module; the backup had 3."
    assert fewer["checks"]["modules"] == "failed"


def test_unknown_module_count_does_not_fail_a_restore() -> None:
    assert restore_test.evaluate(database=True, login=True, expected=None, installed={"base"})["ok"]


def test_results_are_kept_newest_first_and_trimmed() -> None:
    live.change({"restore_test_results_kept": 2})
    for at in (1.0, 2.0, 3.0):
        restore_test.record("rt-prod", {"at": at, "ok": True})
    assert [r["at"] for r in restore_test.results("rt-prod")] == [3.0, 2.0]
    assert restore_test.last_verified("rt-prod") == 3.0


def test_last_verified_is_the_last_passing_one() -> None:
    restore_test.record("rt-prod", {"at": 5.0, "ok": True})
    restore_test.record("rt-prod", {"at": 9.0, "ok": False})
    assert restore_test.last_verified("rt-prod") == 5.0
    assert restore_test.summary("rt-prod") == {
        "last_verified": 5.0,
        "last": {"at": 9.0, "ok": False},
        "every_days": 0,
    }
    assert restore_test.last_verified("nothing") is None


def test_temporary_names_are_short_and_marked() -> None:
    name = restore_test.temporary_name("a-very-long-production-name-x", 1_800_000_000)
    assert name.startswith("a-very") and "-rt" in name and len(name) <= 28


class Fake:
    """The temporary instance's life, recorded."""

    def __init__(self, database: bool = True, login: bool = True, modules: set[str] | None = None) -> None:
        self.calls: list[tuple[str, Any]] = []
        self.database, self.login, self.modules = database, login, modules

    def create(self, job: jobs.Job, source: str, temporary: str, backup: dict[str, Any]) -> None:
        self.calls.append(("create", (source, temporary, backup["file"])))

    def check(self, temporary: str) -> tuple[bool, bool, set[str] | None]:
        self.calls.append(("check", temporary))
        return self.database, self.login, self.modules

    def delete(self, job: jobs.Job, temporary: str) -> None:
        self.calls.append(("delete", temporary))


@pytest.fixture
def backup(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    chosen = {"file": "rt-prod__rt_prod__20261201-000000__daily.zip", "instance": "rt-prod", "created": 1.0}
    monkeypatch.setattr(restore_test, "latest_backup", lambda name: chosen)
    monkeypatch.setattr(restore_test, "expected_modules", lambda backup: ["base", "sale"])
    return chosen


def test_run_restores_checks_records_and_always_deletes(monkeypatch: pytest.MonkeyPatch, backup: Any) -> None:
    fake = Fake(modules={"base", "sale"})
    monkeypatch.setattr(restore_test, "LIFE", fake)
    job = jobs.Job("rt-prod-rt1", "Restore test", "restore-test", "panel")
    result = restore_test.run(job, "rt-prod", "rt-prod-rt1")
    assert [c[0] for c in fake.calls] == ["create", "check", "delete"]
    assert result["ok"] and result["backup"] == backup["file"] and result["source"] == "local"
    assert restore_test.results("rt-prod")[0]["ok"]


def test_a_failed_check_is_recorded_and_the_temporary_instance_still_goes(
    monkeypatch: pytest.MonkeyPatch, backup: Any
) -> None:
    fake = Fake(login=False, modules={"base", "sale"})
    monkeypatch.setattr(restore_test, "LIFE", fake)
    job = jobs.Job("rt-prod-rt2", "Restore test", "restore-test", "panel")
    with pytest.raises(jobs.JobError, match="could not sign in"):
        restore_test.run(job, "rt-prod", "rt-prod-rt2")
    assert fake.calls[-1] == ("delete", "rt-prod-rt2")
    assert not restore_test.results("rt-prod")[0]["ok"]


def test_a_failed_creation_is_recorded_and_cleaned_up(monkeypatch: pytest.MonkeyPatch, backup: Any) -> None:
    fake = Fake()

    def broken(job: jobs.Job, source: str, temporary: str, chosen: dict[str, Any]) -> None:
        raise jobs.JobError("the backup could not be loaded")

    monkeypatch.setattr(fake, "create", broken)
    monkeypatch.setattr(restore_test, "LIFE", fake)
    job = jobs.Job("rt-prod-rt3", "Restore test", "restore-test", "panel")
    with pytest.raises(jobs.JobError):
        restore_test.run(job, "rt-prod", "rt-prod-rt3")
    found = restore_test.results("rt-prod")[0]
    assert not found["ok"] and "could not be loaded" in found["reason"]
    assert fake.calls == [("delete", "rt-prod-rt3")]


def test_no_backup_is_a_failed_test(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(restore_test, "latest_backup", lambda name: None)
    monkeypatch.setattr(restore_test, "LIFE", Fake())
    with pytest.raises(jobs.JobError, match="no backup"):
        restore_test.run(jobs.Job("rt-x", "Restore test", "restore-test", "panel"), "rt-prod", "rt-x")
    assert restore_test.results("rt-prod")[0]["reason"] == "There is no backup to test."


def test_the_off_site_copy_is_tested_too_when_it_can_be_fetched(monkeypatch: pytest.MonkeyPatch, backup: Any) -> None:
    fake = Fake(modules={"base", "sale"})
    monkeypatch.setattr(restore_test, "LIFE", fake)
    copy = {"file": "rt-prod__rt_prod__20261130-000000__daily.zip", "instance": "rt-prod", "created": 0.5}
    monkeypatch.setattr(restore_test, "OFFSITE_FETCH", lambda job, name: copy)
    job = jobs.Job("rt-prod-rt4", "Restore test", "restore-test", "panel")
    restore_test.run(job, "rt-prod", "rt-prod-rt4")
    sources = [r["source"] for r in restore_test.results("rt-prod")]
    assert sources == ["offsite", "local"]
    live.change({"restore_test_offsite": False})
    restore_test.run(job, "rt-prod", "rt-prod-rt4")
    assert [r["source"] for r in restore_test.results("rt-prod")][0] == "local"


def test_due_instances_are_production_ones_of_projects_that_ask(monkeypatch: pytest.MonkeyPatch) -> None:
    project = {"id": "p1", "options": {"restore_test_every_days": 7}}
    monkeypatch.setattr(restore_test, "_production_instances", lambda: [("rt-prod", project), ("rt-other", {})])
    now = time.time()
    assert restore_test.due_instances(now) == ["rt-prod"]
    restore_test.record("rt-prod", {"at": now - DAY, "ok": True})
    assert restore_test.due_instances(now) == []
    restore_test.record("rt-prod", {"at": now - DAY, "ok": False})  # a failure waits for the next interval too
    assert restore_test.due_instances(now) == []
