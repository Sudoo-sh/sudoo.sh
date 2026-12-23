"""Local backup retention (instances/backup_retention.py, Task 103): daily backups by the keep policy (days, weeks and
months, across their boundaries), the other kinds by age, never the newest good backup, nothing while a job runs,
nothing while it is off, idempotent, audit-logged."""

from __future__ import annotations

import os
import time
import zipfile
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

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
    backups._DETAILS.clear()  # the same names and times come back with other contents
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
    keep = [make("prod-a", "before-update", 13), make("dev-a", "before-repair", 6), make("prod-a", "manual", 29)]
    gone = [make("prod-a", "staging-copy", 15), make("dev-a", "before-upgrade", 8), make("dev-a", "before-update", 9)]
    old_manual = make("prod-a", "manual", 31)
    newer_good = make("prod-a", "manual", 29.5)
    assert set(retention.run(NOW)) == set(gone) | {old_manual}
    assert left() >= set(keep) | {newer_good} and not (left() & set(gone))


def test_before_upgrade_backups_follow_their_own_days_once_set() -> None:
    old = make("prod-a", "before-upgrade", 20)  # kept 14 days as before: gone
    assert retention.days_for({"kind": "before-upgrade", "instance": "prod-a"}) == 14.0  # 0: today's rule
    live.change({"backup_keep_before_upgrade_days": 30})
    assert retention.days_for({"kind": "before-upgrade", "instance": "prod-a"}) == 30.0
    assert retention.policy()["before_upgrade_days"] == 30
    assert old not in retention.run(NOW) and old in left()
    live.change({"backup_keep_before_upgrade_days": 0})


def test_the_newest_good_backup_is_kept_however_old() -> None:
    only = make("dev-a", "manual", 900)
    assert retention.run(NOW) == [] and only in left()
    # a newer but unreadable file does not count as good: the older readable one is kept
    broken = make("dev-a", "before-update", 100, good=False)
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
    old = make("prod-a", "before-update", 60)
    monkeypatch.setattr(retention.jobs, "any_unfinished", lambda: True)
    assert retention.run(NOW) == [] and old in left()
    monkeypatch.setattr(retention.jobs, "any_unfinished", lambda: False)
    assert retention.run(NOW) == [old]
    assert retention.run(NOW) == []


def test_deletions_are_audit_logged(monkeypatch: pytest.MonkeyPatch) -> None:
    logged: list[tuple[str, ...]] = []
    monkeypatch.setattr(retention.audit, "record", lambda *args, **kwargs: logged.append(args))
    make("prod-a", "manual", 1)
    old = make("prod-a", "before-update", 60)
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


# ---------------------------------------------------------------- the keep policy of daily backups


def at(name: str, when: str, kind: str = "daily") -> str:
    """A backup taken at `when` (ISO 8601 in UTC, the tests' TIMEZONE)."""
    moment = datetime.fromisoformat(when).replace(tzinfo=UTC).timestamp()
    return make(name, kind, (NOW - moment) / DAY)


@pytest.fixture
def policy() -> Iterator[None]:
    yield
    live.change(dict.fromkeys(("backup_keep_daily", "backup_keep_weekly", "backup_keep_monthly", "backup_keep_days_other", "backup_keep_days_production", "timezone", "backup_keep_week_start")))  # fmt: skip


def test_the_policy_keeps_the_newest_of_each_of_the_most_recent_days(policy: None) -> None:
    live.change({"backup_keep_daily": 7, "backup_keep_weekly": 0, "backup_keep_monthly": 0})
    days = [at("dev-a", f"2033-05-{day:02d}T00:30:00") for day in range(1, 11)]  # ten days, the 1st to the 10th
    assert set(retention.run(NOW)) == set(days[:3]) and left() == set(days[3:])
    assert retention.run(NOW) == []  # a second run deletes nothing more


def test_two_backups_of_one_day_count_once_and_midnight_starts_a_new_day(policy: None) -> None:
    live.change({"backup_keep_daily": 2, "backup_keep_weekly": 0, "backup_keep_monthly": 0})
    early = at("dev-a", "2033-05-16T08:00:00")
    late = at("dev-a", "2033-05-16T23:59:00")
    after_midnight = at("dev-a", "2033-05-17T00:01:00")
    day_before = at("dev-a", "2033-05-15T12:00:00")
    assert set(retention.run(NOW)) == {early, day_before}
    assert left() == {late, after_midnight}


def test_days_without_a_backup_do_not_count(policy: None) -> None:
    """An instance nobody used for weeks keeps its last daily backups: only days that have one are counted."""
    live.change({"backup_keep_daily": 3, "backup_keep_weekly": 0, "backup_keep_monthly": 0})
    kept = [at("dev-a", "2033-01-10T00:30:00"), at("dev-a", "2033-01-09T00:30:00"), at("dev-a", "2033-01-02T00:30:00")]
    gone = at("dev-a", "2032-12-20T00:30:00")
    assert retention.run(NOW) == [gone] and left() == set(kept)


def test_a_week_runs_from_monday_to_sunday(policy: None) -> None:
    live.change({"backup_keep_daily": 1, "backup_keep_weekly": 2, "backup_keep_monthly": 0})
    sunday = at("dev-a", "2033-05-15T23:00:00")  # the end of the week of the 9th
    monday = at("dev-a", "2033-05-16T01:00:00")  # the start of the week of the 16th
    tuesday = at("dev-a", "2033-05-17T01:00:00")  # the newest: the daily one and the newest of its week
    older_in_week = at("dev-a", "2033-05-12T01:00:00")  # the week of the 9th, older than Sunday's
    assert set(retention.run(NOW)) == {monday, older_in_week}
    assert left() == {sunday, tuesday}


def test_a_month_ends_on_its_last_day_and_weeks_across_years(policy: None) -> None:
    live.change({"backup_keep_daily": 1, "backup_keep_weekly": 0, "backup_keep_monthly": 3})
    may = at("dev-a", "2033-05-01T00:30:00")
    april_last = at("dev-a", "2033-04-30T23:30:00")
    april_earlier = at("dev-a", "2033-04-29T00:30:00")
    march = at("dev-a", "2033-03-31T00:30:00")
    february = at("dev-a", "2033-02-28T00:30:00")  # a fourth month: beyond the three kept
    assert set(retention.run(NOW)) == {april_earlier, february}
    assert left() == {may, april_last, march}
    # 31 December 2032 and 1 January 2033 are in the same ISO week (it starts on Monday 27 December)
    live.change({"backup_keep_daily": 1, "backup_keep_weekly": 1, "backup_keep_monthly": 0})
    for file in left():
        (Path(settings.backups_dir) / file).unlink()
    new_year = at("prod-a", "2033-01-01T10:00:00")
    old_year = at("prod-a", "2032-12-31T10:00:00")
    assert retention.run(NOW) == [old_year] and left() == {new_year}


def test_days_weeks_and_months_are_counted_in_the_panel_time_zone(policy: None) -> None:
    live.change({"backup_keep_daily": 1, "backup_keep_weekly": 0, "backup_keep_monthly": 0, "timezone": "Asia/Tokyo"})
    # 14:00 and 16:00 UTC on the 16th: 23:00 on the 16th and 01:00 on the 17th in Tokyo (UTC+9)
    first = at("dev-a", "2033-05-16T14:00:00")
    second = at("dev-a", "2033-05-16T16:00:00")
    assert retention.run(NOW) == [first] and left() == {second}


def test_the_policy_is_per_instance_and_leaves_other_kinds_to_their_rules(policy: None) -> None:
    live.change({"backup_keep_daily": 1, "backup_keep_weekly": 0, "backup_keep_monthly": 0})
    prod = [at("prod-a", "2033-05-16T00:30:00"), at("prod-a", "2033-05-15T00:30:00")]
    dev = [at("dev-a", "2033-05-16T00:30:00"), at("dev-a", "2033-05-15T00:30:00")]
    manual = at("dev-a", "2033-05-01T00:30:00", "manual")  # 17 days old: within BACKUP_KEEP_MANUAL_DAYS
    snapshot = at("dev-a", "2033-01-01T00:30:00", "before-restore")  # ROLLBACK_HOURS ends those, never retention
    assert set(retention.run(NOW)) == {prod[1], dev[1]}
    assert left() == {prod[0], dev[0], manual, snapshot}


def test_older_day_settings_give_the_daily_number_until_the_new_one_is_set(policy: None) -> None:
    assert retention.counts(True) == retention.counts(False) == {"daily": 7, "weekly": 4, "monthly": 3}
    live.change({"backup_keep_days_other": 3})  # set by an earlier panel: staging and development keep 3 daily
    assert retention.counts(False)["daily"] == 3 and retention.counts(True)["daily"] == 7
    live.change({"backup_keep_days_production": 20})
    assert retention.counts(True)["daily"] == 20
    live.change({"backup_keep_daily": 5})  # the new setting, once set, wins for every stage
    assert retention.counts(True)["daily"] == retention.counts(False)["daily"] == 5
    found = retention.policy()
    assert found["production"] == {"daily": 5, "weekly": 4, "monthly": 3} and found["manual_days"] == 30
    assert found["safety_days"] == {"production": 20, "other": 3} and found["retention"] is True


def test_daily_backups_replace_the_previous_one_only_while_retention_is_off() -> None:
    assert not backups.keeps_one("daily") and backups.keeps_one("before-repair")
    assert not backups.keeps_one("before-update")  # kept by BACKUPS_KEEP_BEFORE_UPDATE (prune_before_update)
    live.change({"backup_retention": False})
    assert backups.keeps_one("daily") and not backups.keeps_one("manual")


def test_policy_bounds() -> None:
    from sudoo import config

    for key, low in (("backup_keep_daily", 0), ("backup_keep_weekly", -1), ("backup_keep_monthly", -1)):
        with pytest.raises(Exception):  # noqa: B017 - pydantic's validation error
            config.Settings(_env_file=None, **{key: low})
    assert {"backup_keep_daily", "backup_keep_weekly", "backup_keep_monthly"} <= set(config.BACKUP_RETENTION_SETTINGS)


def test_the_backups_page_reads_the_policy(admin: tuple[Any, dict[str, str]], operator: tuple[Any, Any]) -> None:
    client, _ = admin
    answer = client.get("/api/v1/backups/keep-policy")
    assert answer.status_code == 200
    found = answer.get_json()["data"]
    assert found["retention"] is True and found["other"] == {"daily": 7, "weekly": 4, "monthly": 3}
    assert found["manual_days"] == 30 and found["safety_days"] == {"production": 14, "other": 7}
    developer, _ = operator  # no backups.manage
    assert developer.get("/api/v1/backups/keep-policy").status_code == 403


def test_the_week_starts_on_the_day_the_setting_names(policy: None) -> None:
    live.change({"backup_keep_daily": 1, "backup_keep_weekly": 2, "backup_keep_monthly": 0,
                 "backup_keep_week_start": "saturday"})  # fmt: skip
    friday = at("dev-a", "2033-05-13T12:00:00")  # the end of the week that started on Saturday the 7th
    saturday = at("dev-a", "2033-05-14T12:00:00")  # the start of the next week
    tuesday = at("dev-a", "2033-05-17T12:00:00")
    assert retention.run(NOW) == [saturday] and left() == {friday, tuesday}
    assert retention.policy()["week_start"] == "saturday"
    live.change({"backup_keep_week_start": None})


def test_the_kept_state_of_an_undone_update_is_not_the_newest_good_backup(monkeypatch: pytest.MonkeyPatch) -> None:
    good, kept = make("prod-a", "manual", 60), make("prod-a", "manual", 31)
    make("prod-a", "before-update", 1)
    monkeypatch.setattr(backups, "undone", lambda file: file == kept)
    assert retention.run(NOW) == [kept] and good in left()


def undone(name: str, age_days: float) -> str:
    """The kept state of an undone update (instances/undone_state.py), marked in its manifest."""
    file = make(name, "manual", age_days)
    path = Path(settings.backups_dir) / file
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("manifest.json", '{"undone": "yes"}')
    os.utime(path, (NOW - age_days * DAY, NOW - age_days * DAY))
    return file


@pytest.fixture(params=[False, True], ids=["retention off", "retention on"])
def either(request: pytest.FixtureRequest) -> Iterator[None]:
    live.change({"backup_retention": request.param, "backup_keep_manual_days": 60})
    yield
    live.change({"update_keep_undone_days": None, "backup_keep_manual_days": None})


def test_the_kept_state_of_an_undone_update_goes_after_its_days(either: None, monkeypatch: pytest.MonkeyPatch) -> None:
    logged: list[Any] = []
    monkeypatch.setattr(retention.audit, "record", lambda *args, **kw: logged.append((args[2], args[3], kw["detail"])))
    kept, gone = undone("prod-a", 29), undone("prod-a", 31)
    normal = make("prod-a", "manual", 31.5)
    newest = make("prod-a", "manual", 1)
    assert settings.update_keep_undone_days == 30
    assert retention.run(NOW) == [gone] and left() == {kept, normal, newest}
    ((action, instance, detail),) = logged
    assert (action, instance) == ("backup deleted by retention", "prod-a") and detail.startswith(gone)
    live.change({"update_keep_undone_days": 7})
    assert retention.run(NOW) == [kept]


def test_the_kept_state_stays_until_deleted_by_hand_with_no_days(either: None) -> None:
    live.change({"update_keep_undone_days": 0})
    files = {undone("prod-a", 400), make("prod-a", "manual", 1)}
    assert retention.run(NOW) == [] and left() == files


def test_the_kept_state_stays_while_it_is_protected_or_a_job_runs(
    either: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    good, alone = make("prod-a", "manual", 40), undone("prod-a", 31)  # the newest backup: not deleted by hand either
    assert retention.run(NOW) == [] and left() == {good, alone}
    make("prod-a", "manual", 1)
    monkeypatch.setattr(retention.STATE, "get", lambda name: {"keep_backups": [alone]})
    assert retention.run(NOW) == []
    monkeypatch.setattr(retention.STATE, "get", lambda name: {})
    monkeypatch.setattr(retention.jobs, "any_unfinished", lambda: True)  # it may be the file a restore reads
    assert retention.run(NOW) == [] and alone in left()
    monkeypatch.setattr(retention.jobs, "any_unfinished", lambda: False)
    assert retention.run(NOW) == [alone]


def test_a_restore_that_starts_meanwhile_ends_the_round(either: None, monkeypatch: pytest.MonkeyPatch) -> None:
    first, second = undone("prod-a", 33), undone("prod-a", 32)
    make("prod-a", "manual", 1)
    monkeypatch.setattr(retention.jobs, "any_unfinished", lambda: first not in left())
    assert retention.run(NOW) == [first] and second in left()
