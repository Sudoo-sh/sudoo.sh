"""Right-size advice (instances/right_size.py): the hourly peaks kept beside the chart's averages, what is advised from
them and when nothing is, and who gets it. Docker is never run here."""

from __future__ import annotations

import shutil
import sqlite3
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from flask.testing import FlaskClient

from sudoo.config import EDITABLE, Settings, live, memory_bytes, settings
from sudoo.core import jobs
from sudoo.core.state import STATE
from sudoo.instances import integrity, metrics, metrics_history, monitor, odoo, resources, right_size, store
from sudoo.instances.metrics_history import HistoryFile

Client = tuple[FlaskClient, dict[str, str]]
NAME = "fit"
REFS = {"ODOO_IMAGE_REF": "odoo:18.0@sha256:" + "1" * 64, "DB_IMAGE_REF": "postgres:16@sha256:" + "2" * 64}
GB = 1024**3
MB = 1024**2
HOUR = 3600
DAY = 86400
T0 = 1_800_000_000 - 1_800_000_000 % DAY


@pytest.fixture(autouse=True)
def instance(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    folder = store.folder(NAME)
    (folder / "config").mkdir(parents=True)
    (folder / "addons").mkdir()
    store.write_env(
        NAME,
        {"ODOO_VERSION": "18.0", "EDITION": "community", "ODOO_PORT": 28300, "GATEWAY_PORT": 8300,
         "DB_NAME": NAME, "DB_PASSWORD": "pw", "AUTO_PAUSE": "false", "DELETE_AFTER_DAYS": 0,
         "CREATED_AT": int(time.time()), "GIT_BRANCH": "main", "STAGE": "staging"},
    )  # fmt: skip
    (folder / "docker-compose.yml").write_text("services: {}\n")
    odoo.write_config(NAME, NAME, "pw", "master")
    monkeypatch.setattr(integrity, "pin_images", lambda job, name, pull: store.update_env(name, **REFS) or REFS)
    monkeypatch.setattr(integrity, "odoo_user", lambda reference: "100:101")
    monkeypatch.setattr(integrity, "isolated_networks", lambda: True)
    monkeypatch.setattr(integrity, "_image", lambda ref: {"Id": "sha256:" + "a" * 64, "RepoDigests": []})
    monkeypatch.setattr(resources, "cores", lambda: 8)
    monkeypatch.setattr(resources, "_server_memory", lambda: (32 * GB, 28 * GB))
    monkeypatch.setitem(metrics.INSTANCES, NAME, {"running": True})
    yield
    shutil.rmtree(folder, ignore_errors=True)
    integrity.forget(NAME)
    resources.forget(NAME)
    metrics_history.history_file().forget(NAME)
    right_size.forget_cached()
    STATE.remove(NAME)
    live.change(dict.fromkeys(live.overrides()))


def limit(stage: str = "staging", **limits: Any) -> str:
    """Give the instance these limits as an applied change does; returns what its peaks are kept under."""
    store.update_env(NAME, STAGE=stage)
    resources.save_overrides(NAME, limits, "admin")
    resources.write_conf(NAME)
    integrity.apply(jobs.Job(NAME, "test", "test", "system"), NAME)
    right_size.forget_cached()
    key = right_size.limits_key(NAME)
    assert key is not None
    return key


def measured(
    key: str,
    days: float,
    odoo_memory: float = 1 * GB,
    db_memory: float = 200 * MB,
    odoo_cpu: float = 0.4,
    odoo_busy: float = 0.2,
    db_cpu: float = 0.2,
    minutes: int = 60,
    ago_days: float = 0,
) -> None:
    """Hourly peaks over the last `days`, as the monitor would have kept them."""
    now = time.time()
    end = int(now - ago_days * DAY)
    first = int(end - days * DAY)
    rows = []
    for t in range(first - first % HOUR, end, HOUR):
        rows.append((NAME, "odoo", t, key, minutes, odoo_memory, odoo_cpu, odoo_busy))
        rows.append((NAME, "db", t, key, minutes, db_memory, db_cpu, db_cpu / 2))
    metrics_history.history_file()._db().executemany("INSERT INTO peaks VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)


def advice() -> dict[str, Any]:
    found = right_size.advice(NAME)
    assert found is not None
    return found


def by_knob(found: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["knob"]: item for item in found["advice"]}


# ---------------------------------------------------------------- the peaks


@pytest.fixture
def history(tmp_path: Path) -> Iterator[HistoryFile]:
    opened = HistoryFile(tmp_path / "metrics.db")
    yield opened
    opened.close()


def test_an_hour_keeps_its_highest_measurement_over_several_writes(history: HistoryFile) -> None:
    history.add_peak("shop", "odoo", "k", T0, 100, 0.5)
    history.add_peak("shop", "odoo", "k", T0 + 5, 900, 2.0)
    history.flush(T0 + 60)
    history.add_peak("shop", "odoo", "k", T0 + 65, 300, 0.1)
    history.flush(T0 + 120)
    (row,) = history.peaks("shop", T0)
    assert (row["service"], row["t"], row["memory_bytes"], row["cpu_cores"]) == ("odoo", T0, 900, 2.0)


def test_hours_services_and_limits_are_kept_apart(history: HistoryFile) -> None:
    for service, key, t in (("odoo", "a", T0), ("db", "a", T0), ("odoo", "b", T0 + 10), ("odoo", "b", T0 + HOUR)):
        history.add_peak("shop", service, key, t, 1, 0.1)
    history.flush(T0 + HOUR + 60)
    assert [(r["service"], r["limits"], r["t"]) for r in history.peaks("shop", T0)] == [
        ("db", "a", T0), ("odoo", "a", T0), ("odoo", "b", T0), ("odoo", "b", T0 + HOUR),
    ]  # fmt: skip


def test_the_busiest_five_minutes_are_an_average_of_whole_ones(history: HistoryFile) -> None:
    for t in range(0, 300, 5):  # 5 whole minutes: one short burst, on average 0.5 of a core
        history.add_peak("shop", "odoo", "k", T0 + t, 1, 6.0 if t < 25 else 0.0)
    history.add_peak("shop", "odoo", "k", T0 + 300, 1, 8.0)  # five minutes that have only begun do not count yet
    history.flush(T0 + 310)
    (row,) = history.peaks("shop", T0)
    assert row["cpu_busy_cores"] == pytest.approx(0.5)
    assert row["cpu_cores"] == 8.0 and row["minutes"] == 5


def test_a_few_measurements_are_not_five_measured_minutes(history: HistoryFile) -> None:
    history.add_peak("shop", "odoo", "k", T0 + 10, 1, 4.0)
    history.add_peak("shop", "odoo", "k", T0 + 20, 1, 4.0)
    history.add_peak("shop", "odoo", "k", T0 + 900, 1, 0.0)
    history.flush(T0 + 910)
    (row,) = history.peaks("shop", T0)
    assert row["minutes"] == 0 and row["cpu_busy_cores"] is None and row["cpu_cores"] == 4.0


def test_peaks_go_with_the_instance_and_after_the_period(history: HistoryFile, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "right_size_period_days", 15)
    for name in ("shop", "gone"):
        history.add_peak(name, "odoo", "k", T0, 1, 0.1)
    history.flush(T0 + 60)
    history.forget_all_but(["shop"])
    assert history.peaks("gone", T0) == [] and len(history.peaks("shop", T0)) == 1
    history.flush(T0 + 15 * DAY + HOUR)
    assert history.peaks("shop", T0) == []
    history.add_peak("shop", "odoo", "k", T0 + 16 * DAY, 1, 0.1)
    history.forget("shop")  # those still waiting too
    history.flush(T0 + 16 * DAY + 60)
    assert history.peaks("shop", T0) == []


def test_a_failure_of_the_peaks_never_costs_a_point(history: HistoryFile, capsys: pytest.CaptureFixture[str]) -> None:
    from tests.test_metrics_history import _point

    history._db().execute("DROP TABLE peaks")
    for name in ("shop", "gone"):
        history.add(name, T0, _point(1.0))
        history.add_peak(name, "odoo", "k", T0, 1, 0.1)
    history.flush(T0 + 60)
    assert history.count("shop", step=0) == 1 and history.count("shop", step=HOUR) == 1
    history.forget_all_but(["shop"])
    assert history.count("gone", step=0) == 0 and history.count("shop", step=0) == 1
    assert "right-size peaks error" in capsys.readouterr().out


def test_an_existing_history_keeps_its_figures_and_gets_the_new_table(tmp_path: Path) -> None:
    """An installation from before the advice: many points and no table of peaks."""
    path = tmp_path / "metrics.db"
    old = sqlite3.connect(path, isolation_level=None)
    old.execute(metrics_history._SCHEMA)
    old.execute(
        "WITH RECURSIVE n(i) AS (SELECT 0 UNION ALL SELECT i + 1 FROM n WHERE i < 199999) "
        "INSERT INTO points (instance, step, t, samples) SELECT 'shop' || (i % 50), 0, ? + i, 1 FROM n",
        (T0,),
    )
    before = old.execute("SELECT * FROM points ORDER BY instance, step, t").fetchall()
    old.close()
    opened = HistoryFile(path)
    try:
        assert opened._db().execute("SELECT * FROM points ORDER BY instance, step, t").fetchall() == before
        opened.add_peak("shop0", "odoo", "k", T0, 1, 0.1)
        opened.flush(T0 + 60)
        assert len(opened.peaks("shop0", T0)) == 1
    finally:
        opened.close()


def test_a_table_of_peaks_that_cannot_be_made_leaves_the_points(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from tests.test_metrics_history import _point

    path = tmp_path / "metrics.db"
    other = sqlite3.connect(path, isolation_level=None)
    other.execute("CREATE TABLE x (y)")
    other.execute("CREATE INDEX peaks ON x (y)")  # its name is taken
    other.close()
    opened = HistoryFile(path)
    try:
        opened.add("shop", T0, _point(1.0))
        opened.flush(T0 + 60)
        assert opened.count("shop", step=0) == 1
        assert "right-size peaks error" in capsys.readouterr().out
    finally:
        opened.close()


def test_peaks_that_cannot_be_committed_never_block_the_points_after_them(history: HistoryFile) -> None:
    from tests.test_metrics_history import _point

    db = history._db()
    db.execute("PRAGMA foreign_keys=ON")  # a reference checked at COMMIT: SQLite then leaves the transaction open
    db.execute("CREATE TABLE owner (id INTEGER PRIMARY KEY)")
    db.execute("CREATE TABLE owned (id REFERENCES owner (id) DEFERRABLE INITIALLY DEFERRED)")
    db.execute("CREATE TRIGGER broken AFTER INSERT ON peaks BEGIN INSERT INTO owned VALUES (1); END")
    for t in (T0, T0 + 60):
        history.add("shop", t, _point(1.0))
        history.add_peak("shop", "odoo", "k", t, 1, 0.1)
        history.flush(t + 5)
    assert history.count("shop", step=0) == 2 and not db.in_transaction


def test_switching_the_advice_off_removes_the_peaks(history: HistoryFile) -> None:
    history.add_peak("shop", "odoo", "k", T0, 1, 0.1)
    history.flush(T0 + 60)
    for t in range(T0 + 100, T0 + 400, 50):  # five minutes still being measured when it is switched off
        history.add_peak("shop", "odoo", "k", t, 1, 0.1)
    live.change({"right_size_advice": False})
    history.flush(T0 + 400)
    assert history.peaks("shop", T0) == []
    live.change({"right_size_advice": True})
    history.add_peak("shop", "odoo", "k", T0 + 2 * HOUR, 1, 0.1)
    history.flush(T0 + 2 * HOUR + 60)
    assert [row["t"] for row in history.peaks("shop", T0)] == [T0 + 2 * HOUR]  # measured from then


def _seen(memory: int = GB, memory_limit: int = 4 * GB, cpu: float = 150.0) -> dict[str, tuple[float, int, int]]:
    return {
        store.container(NAME, "odoo"): (cpu, memory, memory_limit),
        store.container(NAME, "db"): (10.0, 100 * MB, 32 * GB),
    }


def _kept() -> dict[str, dict[str, Any]]:
    opened = metrics_history.history_file()
    opened.flush(time.time())
    return {row["service"]: row for row in opened.peaks(NAME, 0)}


def test_the_monitor_keeps_each_part_apart_in_cores() -> None:
    limit(odoo_memory_limit="4g")
    right_size.record(NAME, _seen(), time.time())
    kept = _kept()
    assert kept["odoo"]["memory_bytes"] == GB and kept["odoo"]["cpu_cores"] == 1.5
    assert kept["db"]["memory_bytes"] == 100 * MB and kept["db"]["cpu_cores"] == pytest.approx(0.1)


def test_the_monitor_hands_the_figures_over(monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.test_slot_hold import _collect_with_stubs

    given: list[str] = []
    monkeypatch.setattr(monitor.right_size, "record", lambda name, usage, now: given.append(name))
    _collect_with_stubs(monkeypatch, {"col-d": "docker", "col-k": "kubernetes"}, {})
    assert given == ["col-d"]
    given.clear()
    _collect_with_stubs(monkeypatch, {"col-d": "docker"}, {}, state="exited")
    assert given == []


def test_nothing_is_kept_while_the_containers_still_run_with_other_limits() -> None:
    limit(odoo_memory_limit="2g")
    right_size.record(NAME, _seen(memory_limit=4 * GB), time.time())  # not recreated yet
    assert "odoo" not in _kept()
    resources.save_overrides(NAME, {"odoo_memory_limit": "1g"}, "admin")  # saved, not applied
    right_size.forget_cached()
    right_size.record(NAME, _seen(memory_limit=2 * GB), time.time())
    assert "odoo" not in _kept()


def test_a_limit_above_the_servers_memory_is_measured_against_the_server() -> None:
    limit(odoo_memory_limit="64g")  # its container reports the server's 32 GB
    right_size.record(NAME, _seen(memory_limit=32 * GB), time.time())
    assert _kept()["odoo"]["memory_bytes"] == GB


def test_nothing_is_kept_while_the_advice_is_off() -> None:
    limit(odoo_memory_limit="4g")
    live.change({"right_size_advice": False})
    right_size.record(NAME, _seen(), time.time())
    assert _kept() == {}


def test_a_failure_never_stops_the_measurements(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def broken(name: str) -> str:
        raise OSError("disk")

    monkeypatch.setattr(right_size, "limits_key", broken)
    right_size.forget_cached()
    right_size.record(NAME, _seen(), time.time())
    assert "right-size" in capsys.readouterr().out


# ---------------------------------------------------------------- the advice


def test_a_limit_far_above_the_peak_is_advised_lower_with_a_margin() -> None:
    measured(limit(odoo_memory_limit="8g"), 8, odoo_memory=1.5 * GB)
    found = advice()
    assert found["reason"] is None and 7.9 < found["days"] <= 8.1
    item = by_knob(found)["odoo_memory_limit"]
    assert item["direction"] == "lower" and item["limit"] == 8 * GB and item["peak"] == 1.5 * GB
    assert item["value"] == "2g"  # 1.5 GB and 25 %, up to the next 256 MB


def test_one_high_hour_decides_and_not_the_average() -> None:
    key = limit(odoo_memory_limit="8g")
    measured(key, 8, odoo_memory=1 * GB)
    metrics_history.history_file()._db().execute(
        "UPDATE peaks SET memory_bytes = ? WHERE service = 'odoo' AND t = (SELECT MIN(t) + 7200 FROM peaks)", (6 * GB,)
    )
    assert advice()["advice"] == [] and advice()["reason"] == "no_change"


def test_a_nearly_reached_limit_is_advised_higher() -> None:
    measured(limit(odoo_memory_limit="2g"), 8, odoo_memory=1.9 * GB)
    item = by_knob(advice())["odoo_memory_limit"]
    assert item["direction"] == "raise" and item["value"] == "2560m"
    measured_below = 1.79 * GB  # under 90 %
    metrics_history.history_file()._db().execute("UPDATE peaks SET memory_bytes = ?", (measured_below,))
    assert advice()["reason"] == "no_change"


def test_a_full_database_is_no_reason_for_more_memory() -> None:
    """A database server fills what it is given with files it read: only a limit far above its peak says something."""
    measured(limit(db_memory_limit="2g"), 8, db_memory=2 * GB)
    assert advice()["reason"] == "no_change"


def test_processor_is_lowered_by_its_peak_and_raised_by_its_busiest_five_minutes() -> None:
    key = limit(odoo_cpu_limit=6)
    measured(key, 8, odoo_cpu=1.5, odoo_busy=0.3)
    item = by_knob(advice())["odoo_cpu_limit"]
    assert (item["direction"], item["peak"], item["value"]) == ("lower", 1.5, 2.0)
    db = metrics_history.history_file()._db()
    db.execute("UPDATE peaks SET cpu_cores = 6, cpu_busy_cores = 3")
    assert advice()["reason"] == "no_change"  # short bursts at the limit are ordinary
    db.execute("UPDATE peaks SET cpu_busy_cores = 5.8")
    item = by_knob(advice())["odoo_cpu_limit"]
    assert (item["direction"], item["peak"], item["value"]) == ("raise", 5.8, 7.5)


def test_no_more_cores_or_memory_than_the_server_has() -> None:
    measured(limit(odoo_cpu_limit=8, odoo_memory_limit="32g"), 8, odoo_memory=31 * GB, odoo_cpu=8, odoo_busy=8)
    assert advice()["reason"] == "no_more" and advice()["advice"] == []


def test_without_a_margin_a_nearly_reached_limit_is_still_advised_higher() -> None:
    live.change({"right_size_margin_percent": 0})
    measured(limit(odoo_memory_limit="2g", odoo_cpu_limit=2), 8, odoo_memory=1.9 * GB, odoo_cpu=2, odoo_busy=1.9)
    found = {k: v["value"] for k, v in by_knob(advice()).items()}
    assert found == {"odoo_memory_limit": "2304m", "odoo_cpu_limit": 2.5}


def test_a_process_that_does_not_measure_still_advises(monkeypatch: pytest.MonkeyPatch) -> None:
    """With PANEL_WORKERS above 1 only one process runs the monitor; any of them answers the card."""
    measured(limit(odoo_memory_limit="2g"), 8, odoo_memory=1.9 * GB)
    del metrics.INSTANCES[NAME]
    monkeypatch.setattr(resources, "_server_memory", lambda: (0, 0))
    seen = right_size.slots.Snapshot(observed={NAME: {"seq": 1, "running": True}})
    monkeypatch.setattr(right_size.slots, "snapshot", lambda: seen)
    assert by_knob(advice())["odoo_memory_limit"]["value"] == "2560m"
    seen.observed[NAME]["running"] = False
    assert advice()["reason"] == "not_running"


def test_never_below_what_odoo_needs() -> None:
    key = limit(odoo_memory_limit="8g", odoo_cpu_limit=4, db_memory_limit="4g", db_cpu_limit=4)
    measured(key, 8, odoo_memory=50 * MB, odoo_cpu=0.01, db_memory=10 * MB, db_cpu=0.01)
    found = {k: v["value"] for k, v in by_knob(advice()).items()}
    assert found == {"odoo_memory_limit": "512m", "odoo_cpu_limit": 1.0, "db_memory_limit": "256m", "db_cpu_limit": 0.5}


def test_never_below_what_the_workers_need() -> None:
    limits = {"odoo_memory_limit": "16g", "odoo_workers": 4, "odoo_cron_threads": 2}
    measured(limit(**limits), 8, odoo_memory=1 * GB)
    value = by_knob(advice())["odoo_memory_limit"]["value"]
    assert memory_bytes(value) == 6 * GB  # half of 6 processes at 2 GB: below it the panel warns
    after = resources.effective(NAME) | {"odoo_memory_limit": value}
    assert "workers_memory" not in {w["code"] for w in resources.warnings(NAME, after)}


def test_production_waits_longer_and_keeps_more() -> None:
    key = limit("production", odoo_memory_limit="8g")
    measured(key, 8, odoo_memory=1.5 * GB)
    found = advice()
    assert found["reason"] == "collecting" and found["needed_days"] == 14 and found["advice"] == []
    metrics_history.history_file().forget(NAME)
    measured(key, 15, odoo_memory=1.5 * GB)
    item = by_knob(advice())["odoo_memory_limit"]
    assert item["value"] == "2304m"  # 1.5 GB and 50 %
    assert advice()["margin_percent"] == 50


def test_production_never_goes_below_its_reservation() -> None:
    measured(limit("production", odoo_memory_limit="8g"), 15, odoo_memory=100 * MB)
    assert by_knob(advice())["odoo_memory_limit"]["value"] == "1g"


def test_a_small_saving_is_not_worth_a_restart() -> None:
    measured(limit(odoo_memory_limit="2g"), 8, odoo_memory=1.2 * GB)  # 1.5 GB would fit: 25 % less
    assert advice()["reason"] == "no_change"


def test_a_raise_the_server_cannot_hold_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(resources, "plan", lambda changes: {"refusal": "no room"})
    measured(limit(odoo_memory_limit="2g"), 8, odoo_memory=2 * GB)
    assert advice()["refusal"] == "no room"


# ---------------------------------------------------------------- when nothing is advised


def test_nothing_from_a_short_period() -> None:
    measured(limit(odoo_memory_limit="8g"), 6)
    found = advice()
    assert found["reason"] == "collecting" and found["advice"] == [] and found["needed_days"] == 7
    assert found["advice_from"] == pytest.approx(time.time() + DAY, abs=2 * HOUR)  # a day is missing


def test_nothing_before_the_first_figures() -> None:
    limit(odoo_memory_limit="8g")
    found = advice()
    assert found["reason"] == "collecting" and found["days"] == 0
    assert found["advice_from"] == pytest.approx(time.time() + 7 * DAY, abs=60)


def test_never_more_days_are_needed_than_are_kept() -> None:
    measured(limit("production", odoo_memory_limit="8g"), 11)
    live.change({"right_size_period_days": 10})
    assert advice()["needed_days"] == 10 and advice()["advice"]


def test_peaks_that_cannot_be_read_leave_the_rest_of_the_resources(admin: Client) -> None:
    client, headers = admin
    limit(odoo_memory_limit="8g")
    db = metrics_history.history_file()._db()
    db.execute("ALTER TABLE peaks RENAME TO away")
    try:
        answer = client.get(f"/api/v1/instances/{NAME}/resources", headers=headers)
        assert answer.status_code == 200 and answer.get_json()["data"]["right_size"] is None
    finally:
        db.execute("ALTER TABLE away RENAME TO peaks")


def test_a_change_of_limits_starts_the_period_again() -> None:
    old = limit(odoo_memory_limit="8g")
    measured(old, 20, ago_days=2)
    new = limit(odoo_memory_limit="6g")
    assert new != old
    measured(new, 2)
    assert advice()["reason"] == "collecting" and advice()["days"] < 3
    limit(odoo_memory_limit="8g")  # and back: what came before the change does not count again
    assert advice()["reason"] == "collecting"


def test_other_limits_count_as_a_change_too() -> None:
    first = limit(odoo_memory_limit="8g")
    assert limit(odoo_memory_limit="8g", odoo_workers=2) != first


def test_nothing_for_an_instance_that_sleeps() -> None:
    measured(limit(odoo_memory_limit="8g"), 10, minutes=30)  # awake half the time
    assert advice()["reason"] == "sleeps" and advice()["advice"] == []


def test_nothing_while_it_does_not_run() -> None:
    measured(limit(odoo_memory_limit="8g"), 10)
    metrics.INSTANCES[NAME] = {"running": False}
    assert advice()["reason"] == "not_running"
    del metrics.INSTANCES[NAME]
    assert advice()["reason"] == "not_running"


def test_nothing_when_figures_stopped_coming() -> None:
    measured(limit(odoo_memory_limit="8g"), 10, ago_days=4)
    assert advice()["reason"] == "sleeps"  # measured less than the share of the time asked for


def test_nothing_for_an_unfinished_copy(monkeypatch: pytest.MonkeyPatch) -> None:
    measured(limit(odoo_memory_limit="8g"), 10)
    monkeypatch.setattr(integrity, "unfinished", lambda name: True)
    assert advice()["reason"] == "unfinished_copy"


def test_nothing_while_other_limits_wait_for_a_restart() -> None:
    measured(limit(odoo_memory_limit="8g"), 10)
    resources.save_overrides(NAME, {"odoo_memory_limit": "6g"}, "admin")
    assert advice()["reason"] == "pending"


def test_nothing_without_a_limit() -> None:
    measured(limit(), 10)
    assert advice()["reason"] == "no_limit"


def test_nothing_where_the_limits_are_not_the_instances_own(monkeypatch: pytest.MonkeyPatch) -> None:
    measured(limit(odoo_memory_limit="8g"), 10)
    monkeypatch.setattr(resources, "_framework_memory", lambda name, stage: 4 * GB)  # ERPNext: settings by stage
    assert advice()["reason"] == "not_adjustable"


def test_nothing_where_its_parts_are_not_measured_apart(monkeypatch: pytest.MonkeyPatch) -> None:
    limit(odoo_memory_limit="8g")
    monkeypatch.setattr(right_size.engines, "kind_of", lambda env: "kubernetes")
    assert advice()["reason"] == "not_measured"


def test_one_switch_turns_it_off() -> None:
    measured(limit(odoo_memory_limit="8g"), 10)
    live.change({"right_size_advice": False})
    assert right_size.advice(NAME) is None


def test_advice_changes_nothing() -> None:
    measured(limit(odoo_memory_limit="8g"), 10)
    before = resources.stored(NAME), store.read_env(NAME)
    assert advice()["advice"]
    assert (resources.stored(NAME), store.read_env(NAME)) == before


# ---------------------------------------------------------------- settings and the API


def test_every_limit_is_a_setting() -> None:
    names = {name for name in Settings.model_fields if name.startswith("right_size_")}
    assert len(names) == 12 and names <= set(EDITABLE)
    example = (Path(__file__).parent.parent / ".env.example").read_text()
    documented = (Path(__file__).parent.parent / "docs" / "CONFIGURATION.md").read_text()
    for name in names:
        assert name.upper() in example and f"`{name.upper()}`" in documented


def test_the_settings_are_followed() -> None:
    measured(limit(odoo_memory_limit="8g"), 4, odoo_memory=1.5 * GB)
    live.change({"right_size_min_days": 3, "right_size_margin_percent": 100})
    assert by_knob(advice())["odoo_memory_limit"]["value"] == "3g"
    live.change({"right_size_saving_percent": 70})
    assert advice()["reason"] == "no_change"


def test_the_api_gives_it_to_those_who_change_resources(admin: Client) -> None:
    client, headers = admin
    measured(limit(odoo_memory_limit="8g"), 10)
    data = client.get(f"/api/v1/instances/{NAME}/resources", headers=headers).get_json()["data"]
    assert data["right_size"]["advice"][0]["knob"] == "odoo_memory_limit"
    live.change({"show_resource_figures": False})  # its figures are resource figures: nobody sees them
    data = client.get(f"/api/v1/instances/{NAME}/resources", headers=headers).get_json()["data"]
    assert data["right_size"] is None


def test_the_api_keeps_it_from_the_others(operator: Client) -> None:
    client, headers = operator
    measured(limit(odoo_memory_limit="8g"), 10)
    data = client.get(f"/api/v1/instances/{NAME}/resources", headers=headers).get_json()["data"]
    assert data["right_size"] is None
