"""Backup schedule (instances/backup_schedule.py, background.hourly_backups, web/v1/backup_schedule.py): every N hours
or daily at a time, per stage on the server and layered per project and branch (more often only, never less), the
hourly backups and how many are kept, the daily floor kept as it is, and the sentence the Backups tab shows. Docker
never runs: jobs are recorded, not started."""

from __future__ import annotations

import os
import shutil
import time
import zipfile
from collections.abc import Iterator
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from flask.testing import FlaskClient

from conftest import sign_in
from sudoo import accounts, background, projects
from sudoo.config import live, settings
from sudoo.core import audit, jobs
from sudoo.core.state import STATE
from sudoo.instances import backup_schedule, backups, operations, store
from sudoo.projects import access

Client = tuple[FlaskClient, dict[str, str]]
NAMES = ("bs-prod", "bs-stage", "bs-dev")
CAIRO = ZoneInfo("Africa/Cairo")


def _at(*parts: int) -> float:
    return datetime(*parts, tzinfo=CAIRO).timestamp()  # type: ignore[misc]


def _instance(name: str, stage: str, project: str = "", branch: str = "main") -> None:
    folder = store.folder(name)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "docker-compose.yml").write_text("services: {}\n")
    store.write_env(
        name,
        {
            "ODOO_VERSION": "18.0",
            "EDITION": "community",
            "DB_NAME": name.replace("-", "_"),
            "STAGE": stage,
            "GIT_BRANCH": branch,
            "GATEWAY_PORT": 39400 + 2 * NAMES.index(name),
            "ODOO_PORT": 39401 + 2 * NAMES.index(name),
            "AUTO_UPDATE": "true",
            "AUTO_UPGRADE": "true",
            "AUTO_PAUSE": "false",
            "DELETE_AFTER_DAYS": "30",
            "CREATED_AT": int(time.time() - 60 * 86400),
            **({"PROJECT": project} if project else {}),
        },
    )


def _backup(name: str, kind: str, created: float, stamp: str = "20261116-000000") -> str:
    settings.backups_dir.mkdir(parents=True, exist_ok=True)
    path = settings.backups_dir / f"{name}__{name.replace('-', '_')}__{stamp}__{kind}.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("dump.sql", "-- empty\n")
    os.utime(path, (created, created))
    return path.name


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    live.change({"timezone": "Africa/Cairo"})
    yield
    for name in NAMES:
        shutil.rmtree(store.folder(name), ignore_errors=True)
        STATE.remove(name)
    shutil.rmtree(settings.backups_dir, ignore_errors=True)
    live.change(dict.fromkeys(live.overrides()))


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, Any, tuple[Any, ...]]]:
    calls: list[tuple[str, Any, tuple[Any, ...]]] = []

    def fake_start(instance: str, action: str, kind: str, fn: Any, *args: Any, **_: Any) -> jobs.Job:
        calls.append((instance, fn, args))
        return jobs.Job(instance, action, kind, "system")

    monkeypatch.setattr(jobs, "start", fake_start)
    return calls


@pytest.fixture
def project() -> Iterator[dict[str, Any]]:
    made = projects.create(repository=f"Acme/sched-{time.time_ns()}", odoo_version="18.0", edition="community",
                           origin="linked", user="admin1")  # fmt: skip
    made = projects.change(made["id"], lambda p: {**p, "branches": {"main": {"stage": "production"},
                                                                    "qa": {"stage": "staging"},
                                                                    "dev": {"stage": "development"}}}) or made  # fmt: skip
    access.forget_restrictions()
    yield made
    projects.remove(made["id"])
    access.forget_restrictions()


# ---------------------------------------------------------------- slots


def test_the_slot_of_every_n_hours_counts_from_the_daily_time() -> None:
    assert backup_schedule.slot("4h", "00:00", _at(2026, 11, 12, 15, 30)) == _at(2026, 11, 12, 12, 0)
    assert backup_schedule.slot("4h", "00:00", _at(2026, 11, 12, 3, 59)) == _at(2026, 11, 12, 0, 0)
    assert backup_schedule.slot("4h", "00:00", _at(2026, 11, 12, 4, 0)) == _at(2026, 11, 12, 4, 0)
    assert backup_schedule.slot("6h", "01:30", _at(2026, 11, 12, 1, 0)) == _at(2026, 11, 11, 19, 30)
    assert backup_schedule.slot("1h", "00:15", _at(2026, 11, 12, 9, 14)) == _at(2026, 11, 12, 8, 15)
    assert backup_schedule.slot("12h", "23:00", _at(2026, 11, 12, 22, 0)) == _at(2026, 11, 12, 11, 0)


def test_the_daily_slot_follows_the_stage_time() -> None:
    now = _at(2026, 11, 12, 2, 0)
    assert backup_schedule.daily_time("production") == "00:00"  # DAILY_BACKUP_TIME, as before
    assert backup_schedule.slot("daily", backup_schedule.daily_time("production"), now) == _at(2026, 11, 12, 0, 0)
    live.change({"backup_time_production": "03:00"})
    assert backup_schedule.daily_time("production") == "03:00"
    assert backup_schedule.daily_time("staging") == "00:00"
    assert backup_schedule.slot("daily", "03:00", now) == _at(2026, 11, 11, 3, 0)
    assert backup_schedule.slot("daily", "00:00", now) == backups.daily_slot(now)


def test_hours_of_a_schedule() -> None:
    assert backup_schedule.hours("daily") is None
    assert [backup_schedule.hours(v) for v in backup_schedule.ORDER[1:]] == [12, 8, 6, 4, 3, 2, 1]


# ---------------------------------------------------------------- layers


def test_each_stage_is_daily_by_default_and_can_be_set_on_the_server() -> None:
    for stage in ("production", "staging", "development"):
        found = backup_schedule.effective(stage, None)
        assert (found.value, found.source) == ("daily", "server")
    live.change({"backup_schedule_production": "4h"})
    assert backup_schedule.effective("production", None).value == "4h"
    assert backup_schedule.effective("staging", None).value == "daily"


def test_a_project_and_a_branch_may_only_back_up_more_often(project: dict[str, Any]) -> None:
    live.change({"backup_schedule_development": "12h"})
    backup_schedule.change(project["id"], None, "6h", "admin1")
    current = projects.get(project["id"]) or project
    found = backup_schedule.effective("development", current, "dev")
    assert (found.value, found.source) == ("6h", "project")
    backup_schedule.change(project["id"], "dev", "daily", "admin1")  # weaker than the project: not applied
    current = projects.get(project["id"]) or project
    found = backup_schedule.effective("development", current, "dev")
    assert (found.value, found.source, found.ignored) == ("6h", "project", ("branch",))
    backup_schedule.change(project["id"], "dev", "2h", "branch-admin")
    current = projects.get(project["id"]) or project
    assert backup_schedule.effective("development", current, "dev").value == "2h"
    assert backup_schedule.effective("development", current, "qa").value == "6h"
    assert backup_schedule.bound_for(current, "branch", "development").floor == "6h"
    assert backup_schedule.bound_for(current, "project", "production").floor == "daily"
    assert backup_schedule.bound_for(current, "project", "development").floor == "12h"
    assert backup_schedule.bound_for(None, "branch", "development").value == "12h"
    assert (
        backup_schedule.changed(current, "dev")[0] == "branch-admin" and backup_schedule.changed(current)[0] == "admin1"
    )
    assert (current.get("branches") or {})["dev"]["stage"] == "development"  # the branch keeps what it had
    assert backup_schedule.own(current, "dev") == "2h" and backup_schedule.own(current) == "6h"
    backup_schedule.change(project["id"], "dev", None, "admin1")  # inherit again
    assert backup_schedule.own(projects.get(project["id"]) or project, "dev") is None


def test_a_schedule_is_cleaned() -> None:
    assert backup_schedule.clean(None) is None and backup_schedule.clean("") is None
    assert backup_schedule.clean("3h") == "3h"
    for wrong in ("5h", "hourly", 4, "1H"):
        with pytest.raises(ValueError, match="daily, 12h, 8h, 6h, 4h, 3h, 2h, 1h, or null"):
            backup_schedule.clean(wrong)


# ---------------------------------------------------------------- hourly backups


def test_daily_schedule_takes_no_hourly_backups(started: list[Any]) -> None:
    _instance("bs-prod", "production")
    STATE.update("bs-prod", last_visit=time.time() - 60)
    assert backup_schedule.hourly_slot_due("bs-prod", store.read_env("bs-prod")) is None
    assert background.hourly_backups({}) == []


def test_every_n_hours_backs_up_an_instance_used_since_its_last_backup(started: list[Any]) -> None:
    live.change({"backup_schedule_production": "1h"})
    _instance("bs-prod", "production")
    now = time.time()
    slot = backup_schedule.slot("1h", "00:00", now)
    env = store.read_env("bs-prod")
    assert backup_schedule.hourly_slot_due("bs-prod", env, now) is None  # never used
    STATE.update("bs-prod", last_visit=slot - 30)
    assert backup_schedule.hourly_slot_due("bs-prod", env, now) == slot
    _backup("bs-prod", "hourly", slot - 10)  # taken after that visit, before the slot
    assert backup_schedule.hourly_slot_due("bs-prod", env, now) is None
    STATE.update("bs-prod", last_visit=slot - 5)  # used again since
    assert backup_schedule.hourly_slot_due("bs-prod", env, now) == slot
    _backup("bs-prod", "daily", slot, "20261116-000001")  # a backup taken at the slot covers it
    assert backup_schedule.hourly_slot_due("bs-prod", env, now) is None


def test_hourly_backups_start_once_per_slot_and_never_twice(started: list[Any], monkeypatch: Any) -> None:
    live.change({"backup_schedule_production": "2h", "backup_schedule_development": "4h"})
    for name, stage in (("bs-prod", "production"), ("bs-dev", "development"), ("bs-stage", "staging")):
        _instance(name, stage)
        STATE.update(name, last_visit=time.time() - 3 * 86400)
    tried: dict[str, float] = {}
    assert background.hourly_backups(tried) == ["bs-dev", "bs-prod"]  # staging: daily schedule
    assert started[-1][1] is operations.hourly_backup
    assert background.hourly_backups(tried) == []  # the same slot again
    monkeypatch.setattr(jobs, "busy", lambda name: True)  # a backup already running
    assert background.hourly_backups({}) == []


def test_automatic_backups_off_for_a_stage_mean_no_hourly_ones_either(started: list[Any]) -> None:
    live.change({"backup_schedule_staging": "1h", "backup_schedule_development": "1h"})
    _instance("bs-stage", "staging")
    _instance("bs-dev", "development")
    for name in ("bs-stage", "bs-dev"):
        STATE.update(name, last_visit=time.time() - 3 * 86400)
    live.change({"staging_daily_backups": False})
    assert background.hourly_backups({}) == ["bs-dev"]
    live.change({"daily_backups": False})
    assert background.hourly_backups({}) == []


def test_the_daily_backup_uses_the_stage_daily_time(started: list[Any]) -> None:
    _instance("bs-prod", "production")
    now = time.time()
    live.change({"backup_time_production": "00:00"})
    _backup("bs-prod", "daily", backup_schedule.slot("daily", "00:00", now) + 5)
    assert background.daily_backups({}, now) == []
    later = datetime.fromtimestamp(now, settings.zone).replace(second=0, microsecond=0)
    if later.hour == 23 and later.minute == 59:
        return  # no later minute today
    soon = f"{later.hour:02d}:{later.minute:02d}"
    live.change({"backup_time_production": soon})  # a slot after that backup
    assert background.daily_backups({}, now) == ["bs-prod"]


def test_hourly_backups_keep_the_newest_n(started: list[Any]) -> None:
    _instance("bs-prod", "production")
    live.change({"backup_keep_hourly": 2})
    now = time.time()
    files = [_backup("bs-prod", "hourly", now - 3600 * i, f"20261116-0{i}0000") for i in range(4)]
    daily = _backup("bs-prod", "daily", now - 9000, "20261115-000000")
    removed = backups.prune_hourly("bs-prod")
    assert sorted(removed) == sorted(files[2:])
    left = {b["file"] for b in backups.of_instance("bs-prod")}
    assert left == {files[0], files[1], daily}
    assert backups.prune_hourly("bs-prod") == []


def test_hourly_is_a_kind_and_restorable() -> None:
    match = backups.FILE_RE.match("shop__shop_db__20261112-010000__hourly.zip")
    assert match and match["kind"] == "hourly"
    assert "hourly" in backups.RESTORABLE and "hourly" in backups.KINDS


def test_the_hourly_backup_operation_keeps_the_daily_marker(monkeypatch: Any) -> None:
    _instance("bs-prod", "production")
    STATE.update("bs-prod", used_since=123.0)
    made: list[str] = []
    monkeypatch.setattr(backups, "create", lambda job, name, kind, comment="": made.append(kind) or [])
    monkeypatch.setattr(backups, "prune_hourly", lambda name: [])
    monkeypatch.setattr(operations, "_paused", lambda name: False)
    operations.hourly_backup(jobs.Job("bs-prod", "Hourly backup", "backup", "system"), "bs-prod")
    assert made == ["hourly"] and STATE.get("bs-prod")["used_since"] == 123.0


# ---------------------------------------------------------------- what the Backups tab says


def test_the_description_says_how_often_and_where_it_comes_from(project: dict[str, Any]) -> None:
    _instance("bs-dev", "development", project["id"], "dev")
    found = backup_schedule.describe("bs-dev")
    assert found == {
        "schedule": "daily",
        "every_hours": None,
        "daily_time": "00:00",
        "timezone": "Africa/Cairo",
        "source": "server",
        "automatic": True,
        "production": False,
        "keep_hourly": 24,
    }
    live.change({"backup_time_development": "04:30"})
    assert backup_schedule.describe("bs-dev")["daily_time"] == "04:30"
    backup_schedule.change(project["id"], None, "3h", "admin1")
    found = backup_schedule.describe("bs-dev")
    assert (found["schedule"], found["every_hours"], found["source"]) == ("3h", 3, "project")
    live.change({"daily_backups": False})
    assert backup_schedule.describe("bs-dev")["automatic"] is False


# ---------------------------------------------------------------- the API


def test_project_and_branch_schedules_through_the_api(admin: Client, project: dict[str, Any]) -> None:
    client, headers = admin
    base = f"/api/v1/projects/{project['id']}"
    answer = client.get(f"{base}/backup-schedule", headers=headers)
    assert answer.status_code == 200, answer.get_json()
    data = answer.get_json()["data"]
    assert data["own"] is None and data["order"] == list(backup_schedule.ORDER)
    assert data["server"] == {"production": "daily", "staging": "daily", "development": "daily"}
    answer = client.put(f"{base}/backup-schedule", json={"schedule": "4h"}, headers=headers)
    assert answer.status_code == 200, answer.get_json()
    assert answer.get_json()["data"]["own"] == "4h"
    assert any(e.get("event") == "backup schedule changed" and "4h" in str(e.get("detail")) for e in audit.latest(10))
    answer = client.put(f"{base}/branches/dev/backup-schedule", json={"schedule": "8h"}, headers=headers)
    assert answer.status_code == 400  # less often than the project's
    answer = client.put(f"{base}/branches/dev/backup-schedule", json={"schedule": "1h"}, headers=headers)
    assert answer.status_code == 200
    data = client.get(f"{base}/branches/dev/backup-schedule", headers=headers).get_json()["data"]
    assert data["own"] == "1h" and data["effective"] == {"value": "1h", "source": "branch"}
    assert data["floor"] == "4h" and data["stage"] == "development"
    assert client.put(f"{base}/backup-schedule", json={"schedule": "5h"}, headers=headers).status_code == 400
    assert client.put(f"{base}/backup-schedule", json={"other": 1}, headers=headers).status_code == 400
    answer = client.put(f"{base}/backup-schedule", json={"schedule": None}, headers=headers)
    assert answer.get_json()["data"]["own"] is None


@pytest.fixture(scope="module")
def viewer(app: Any) -> Client:
    accounts.create("bsviewer", "viewer", "copper-meadow-lantern-73")
    return sign_in(app, "bsviewer", "copper-meadow-lantern-73")


def test_a_viewer_cannot_change_a_schedule(viewer: Client, project: dict[str, Any]) -> None:
    client, headers = viewer
    answer = client.put(f"/api/v1/projects/{project['id']}/backup-schedule", json={"schedule": "1h"}, headers=headers)
    assert answer.status_code == 403


def test_the_instance_shows_its_schedule(admin: Client) -> None:
    _instance("bs-prod", "production")
    live.change({"backup_schedule_production": "6h"})
    client, headers = admin
    data = client.get("/api/v1/instances/bs-prod", headers=headers).get_json()["data"]
    assert data["backup_schedule"]["schedule"] == "6h" and data["backup_schedule"]["production"] is True


def test_the_status_check_follows_production_daily_time() -> None:
    from sudoo.status import checks

    now = _at(2026, 11, 12, 10, 0)
    live.change({"status_backup_grace_hours": 1})
    assert checks.backup_deadline(now) == _at(2026, 11, 12, 0, 0)
    live.change({"backup_time_production": "06:00"})
    assert checks.backup_deadline(now) == _at(2026, 11, 12, 6, 0)
    live.change({"backup_time_production": "09:30"})  # its grace hour is not over yet
    assert checks.backup_deadline(now) == _at(2026, 11, 11, 9, 30)
