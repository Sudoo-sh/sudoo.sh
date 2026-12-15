"""Metrics history on disk (instances/metrics_history.py): its own SQLite file, raw points, 5-minute and hourly
points, writes batched in memory, retention, deleted instances, the chart's ranges and the API that serves them."""

from __future__ import annotations

import shutil
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from flask.testing import FlaskClient

from sudoo.config import Settings, settings
from sudoo.instances import metrics, metrics_history, store
from sudoo.instances.metrics_history import HistoryFile

Client = tuple[FlaskClient, dict[str, str]]

DAY = 86400
T0 = 1_800_000_000 - 1_800_000_000 % DAY  # a midnight: bucket boundaries are easy to see


def _point(cpu: float, memory_percent: float = 10.0, p95: float | None = None) -> dict[str, float | None]:
    return {
        "cpu_percent": cpu,
        "memory_percent": memory_percent,
        "memory_bytes": 1000.0,
        "requests_per_minute": 0.0,
        "error_rate_percent": None,
        "response_ms_avg": p95,
        "response_ms_p95": p95,
    }


@pytest.fixture
def history(tmp_path: Path) -> Iterator[HistoryFile]:
    opened = HistoryFile(tmp_path / "metrics.db")
    yield opened
    opened.close()


def _fill(history: HistoryFile, name: str, start: int, end: int, step: int, cpu: float = 1.0) -> None:
    """Samples every `step` seconds from `start` to before `end`, written at once."""
    for t in range(start, end, step):
        history.add(name, t, _point(cpu))
    history.flush(end)


# ---------------------------------------------------------------- the file


def test_the_history_has_its_own_file_next_to_the_panel_store() -> None:
    assert metrics_history.path() == settings.manager_dir / "metrics.db"
    assert metrics_history.path() != settings.manager_dir / "sudoo.db"


def test_points_survive_a_restart(tmp_path: Path) -> None:
    first = HistoryFile(tmp_path / "metrics.db")
    _fill(first, "shop", T0, T0 + 600, 5)
    first.close()
    again = HistoryFile(tmp_path / "metrics.db")  # a new process opens the same file
    found = again.instance_range("shop", "1h", now=T0 + 600)
    again.close()
    assert found["available"] and len(found["history"]["t"]) == 120
    assert found["history"]["t"][0] == T0 and found["history"]["cpu_percent"][0] == 1.0


def test_samples_are_written_in_batches(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "metrics_write_seconds", 60)
    writer = HistoryFile(tmp_path / "metrics.db")
    writer.add("shop", T0, _point(1.0))
    assert writer.maybe_flush(T0 + 30) is False  # still in memory: a restart now loses it
    reader = HistoryFile(tmp_path / "metrics.db")
    assert reader.instance_range("shop", "1h", now=T0 + 30)["history"]["t"] == []
    assert writer.instance_range("shop", "1h", now=T0 + 30)["history"]["t"] == [T0]  # the writer shows it already
    writer.add("shop", T0 + 55, _point(2.0))
    assert writer.maybe_flush(T0 + 61) is True
    assert reader.instance_range("shop", "1h", now=T0 + 61)["history"]["t"] == [T0, T0 + 55]
    writer.close()
    reader.close()


# ---------------------------------------------------------------- downsampling


def test_five_minute_points_average_their_samples_and_split_at_the_boundary(history: HistoryFile) -> None:
    history.add("shop", T0 + 0, _point(2.0))
    history.add("shop", T0 + 299, _point(4.0))  # last second of the first 5 minutes
    history.add("shop", T0 + 300, _point(10.0))  # first second of the next
    history.flush(T0 + 310)
    found = history.instance_range("shop", "6h", now=T0 + 310)
    assert found["step_seconds"] == 300
    assert found["history"]["t"] == [T0, T0 + 300]
    assert found["history"]["cpu_percent"] == [3.0, 10.0]


def test_empty_figures_are_left_out_of_an_average(history: HistoryFile) -> None:
    history.add("shop", T0, _point(1.0, p95=None))
    history.add("shop", T0 + 5, _point(1.0, p95=200.0))
    history.flush(T0 + 10)
    assert history.instance_range("shop", "6h", now=T0 + 10)["history"]["response_ms_p95"] == [200.0]


def test_a_later_batch_completes_the_same_five_minutes(history: HistoryFile) -> None:
    history.add("shop", T0, _point(2.0))
    history.flush(T0 + 60)
    history.add("shop", T0 + 120, _point(4.0))
    history.flush(T0 + 180)
    assert history.instance_range("shop", "6h", now=T0 + 180)["history"]["cpu_percent"] == [3.0]


def test_hourly_points_weigh_five_minute_points_by_their_samples(history: HistoryFile) -> None:
    for t in range(T0, T0 + 3600, 60):  # one sample a minute at 1 %...
        history.add("shop", t, _point(1.0))
    for t in range(T0 + 3000, T0 + 3600, 5):  # ...and many more samples at 7 % in its last 10 minutes
        history.add("shop", t + 1, _point(7.0))
    history.add("shop", T0 + 3600, _point(50.0))  # first second of the next hour
    history.flush(T0 + 3610)
    found = history.instance_range("shop", "7d", now=T0 + 3610)
    assert found["step_seconds"] == 3600
    assert found["history"]["t"] == [T0, T0 + 3600]
    samples_at_1, samples_at_7 = 60, 120
    expected = round((samples_at_1 * 1.0 + samples_at_7 * 7.0) / (samples_at_1 + samples_at_7), 2)
    assert found["history"]["cpu_percent"] == [expected, 50.0]


def test_each_range_uses_the_finest_points_still_kept(history: HistoryFile, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "metrics_raw_hours", 2)
    monkeypatch.setattr(settings, "metrics_five_minute_hours", 48)
    monkeypatch.setattr(settings, "metrics_history_days", 30)
    steps = {code: history.instance_range("shop", code, now=T0)["step_seconds"] for code in metrics_history.RANGES}
    assert steps == {
        "1h": settings.metrics_interval_seconds,
        "6h": 300,
        "24h": 300,
        "2d": 300,
        "7d": 3600,
        "30d": 3600,
    }


# ---------------------------------------------------------------- retention


def test_raw_points_go_after_metrics_raw_hours_and_five_minute_points_stay(
    history: HistoryFile, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "metrics_raw_hours", 1)
    _fill(history, "shop", T0, T0 + 600, 5)
    now = T0 + 600 + 3600 + 5  # an hour after the last sample
    history.flush(now)
    assert history.instance_range("shop", "1h", now=now)["history"]["t"] == []
    assert history.instance_range("shop", "6h", now=now)["history"]["t"] == [T0, T0 + 300]


def test_five_minute_points_go_after_their_hours_and_hourly_points_stay(
    history: HistoryFile, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "metrics_five_minute_hours", 2)
    _fill(history, "shop", T0, T0 + 600, 5, cpu=4.0)
    now = T0 + 3 * 3600
    history.flush(now)
    assert history.instance_range("shop", "6h", now=now)["step_seconds"] == 3600  # beyond the 5-minute window
    assert history.instance_range("shop", "6h", now=now)["history"]["cpu_percent"] == [4.0]
    assert history.count("shop", step=300) == 0


def test_nothing_is_kept_beyond_metrics_history_days(history: HistoryFile, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "metrics_history_days", 2)
    _fill(history, "shop", T0, T0 + 600, 60)
    history.flush(T0 + 2 * DAY - 3600)
    assert history.count("shop", step=3600) == 1
    history.flush(T0 + 2 * DAY + 3600)
    assert history.count("shop", step=3600) == 0


def test_a_range_longer_than_the_history_is_unavailable(history: HistoryFile, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "metrics_history_days", 7)
    found = history.instance_range("shop", "30d", now=T0)
    assert found["available"] is False and found["history"]["t"] == []
    assert "7 days" in found["reason"] and "METRICS_HISTORY_DAYS" in found["reason"]
    assert history.instance_range("shop", "7d", now=T0)["available"] is True
    listed = {r["range"]: r for r in metrics_history.ranges()}
    assert listed["30d"]["available"] is False and listed["30d"]["reason"] == found["reason"]
    assert listed["7d"]["available"] is True and listed["7d"]["reason"] is None
    assert all(r["kept_days"] == 7 for r in listed.values())
    monkeypatch.setattr(settings, "metrics_history_days", 30)
    assert history.instance_range("shop", "30d", now=T0)["available"] is True


def test_an_unknown_range_is_refused(history: HistoryFile) -> None:
    with pytest.raises(ValueError):
        history.instance_range("shop", "3w", now=T0)


# ---------------------------------------------------------------- gaps and deletion


def test_a_gap_in_samples_is_shown_as_a_gap(history: HistoryFile) -> None:
    _fill(history, "shop", T0, T0 + 600, 5)
    _fill(history, "shop", T0 + 2 * 3600, T0 + 2 * 3600 + 600, 5)  # the panel was down for 1 h 50 min
    found = history.instance_range("shop", "6h", now=T0 + 2 * 3600 + 600)
    t, cpu = found["history"]["t"], found["history"]["cpu_percent"]
    assert t == [T0, T0 + 300, T0 + 600, T0 + 7200, T0 + 7500]  # nothing made up for the missing time...
    assert cpu == [1.0, 1.0, None, 1.0, 1.0]  # ...and one empty point, so the line is broken there


def test_deleting_an_instance_deletes_its_history(tmp_path: Path) -> None:
    history = HistoryFile(tmp_path / "metrics.db")
    _fill(history, "shop", T0, T0 + 600, 5)
    _fill(history, "other", T0, T0 + 600, 5)
    history.add("shop", T0 + 605, _point(1.0))  # not written yet
    history.forget("shop")
    history.flush(T0 + 700)
    history.close()
    again = HistoryFile(tmp_path / "metrics.db")
    assert all(again.count("shop", step=step) == 0 for step in (0, 300, 3600))
    assert again.count("other", step=0) == 120
    again.close()


# ---------------------------------------------------------------- with the monitor


def test_the_monitor_samples_reach_the_file_and_deleted_instances_leave_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "metrics_write_seconds", 5)
    usage = metrics.Usage(True, 3.2, 500, 2000, time.time() - 60, None)
    metrics.sample({}, {"hist-a": usage, "hist-b": usage})
    metrics_history.flush()
    opened = metrics_history.history_file()
    assert opened.count("hist-a", step=0) >= 1 and opened.count("hist-b", step=0) >= 1
    metrics.sample({}, {"hist-a": usage})  # hist-b was deleted
    assert opened.count("hist-b", step=0) == 0 and opened.count("hist-a", step=0) >= 1


def test_the_last_hour_is_back_in_memory_after_a_restart() -> None:
    now = int(time.time())
    opened = metrics_history.history_file()
    for t in range(now - 1800, now, 60):
        opened.add("hist-c", t, _point(9.0))
    opened.flush(now)
    metrics._INSTANCE_HISTORY.pop("hist-c", None)  # a new process: nothing in memory
    metrics.restore(["hist-c"])
    assert metrics.instance_history("hist-c")["cpu_percent"][:2] == [9.0, 9.0]
    assert len(metrics.instance_history("hist-c")["t"]) == 30


def test_restore_forgets_instances_that_no_longer_exist() -> None:
    opened = metrics_history.history_file()
    opened.add("hist-gone", int(time.time()) - 60, _point(1.0))
    opened.flush(int(time.time()))
    metrics.restore(["hist-kept"])
    assert opened.count("hist-gone", step=0) == 0


# ---------------------------------------------------------------- settings


@pytest.mark.parametrize(
    ("name", "too_low", "too_high"),
    [
        ("metrics_history_days", 0, 91),
        ("metrics_raw_hours", 0, 25),
        ("metrics_five_minute_hours", 0, 2161),
        ("metrics_write_seconds", 4, 3601),
    ],
)
def test_history_settings_have_limits(name: str, too_low: int, too_high: int) -> None:
    from pydantic import ValidationError

    for wrong in (too_low, too_high):
        with pytest.raises(ValidationError):
            Settings(**{name: wrong})  # type: ignore[arg-type]


def test_history_settings_defaults_and_live() -> None:
    from sudoo.config import EDITABLE

    defaults = Settings()
    assert (defaults.metrics_history_days, defaults.metrics_raw_hours) == (7, 2)
    assert (defaults.metrics_five_minute_hours, defaults.metrics_write_seconds) == (48, 60)
    assert {
        "metrics_history_days",
        "metrics_raw_hours",
        "metrics_five_minute_hours",
        "metrics_write_seconds",
    } <= set(EDITABLE)


# ---------------------------------------------------------------- the API


@pytest.fixture
def instance() -> Iterator[str]:
    name = "hist-api"
    folder = store.folder(name)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "docker-compose.yml").write_text("services: {}\n")
    yield name
    shutil.rmtree(folder, ignore_errors=True)
    metrics_history.history_file().forget(name)


def test_the_api_serves_ranges_from_memory_and_the_file(admin: Client, instance: str) -> None:
    client, _ = admin
    now = int(time.time())
    base = now - now % 300
    opened = metrics_history.history_file()
    for t in range(base - 5 * 3600, base - 3600, 60):
        opened.add(instance, t, _point(6.0))
    opened.flush(now)
    answer = client.get(f"/api/v1/instances/{instance}/metrics/history?range=6h")
    assert answer.status_code == 200
    found = answer.get_json()["data"]
    assert found["range"] == "6h" and found["available"] is True and found["step_seconds"] == 300
    assert set(found["history"]) == {"t", *metrics.INSTANCE_SERIES}
    assert len(found["history"]["t"]) == 48 and found["history"]["cpu_percent"][0] == 6.0
    assert client.get(f"/api/v1/instances/{instance}/metrics/history?range=3w").status_code == 400
    assert client.get("/api/v1/instances/nope/metrics/history?range=6h").status_code == 404


def test_the_api_reports_an_unavailable_range(admin: Client, instance: str, monkeypatch: pytest.MonkeyPatch) -> None:
    client, _ = admin
    monkeypatch.setattr(settings, "metrics_history_days", 1)
    found = client.get(f"/api/v1/instances/{instance}/metrics/history?range=2d").get_json()["data"]
    assert found["available"] is False and "METRICS_HISTORY_DAYS" in found["reason"]
    listed = client.get("/api/v1/metrics/ranges").get_json()["data"]
    assert [r["range"] for r in listed] == ["1h", "6h", "24h", "2d", "7d", "30d"]
    assert [r["available"] for r in listed] == [True, True, True, False, False, False]


def test_the_monitor_fills_memory_from_the_file_when_it_starts(monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo.instances import monitor

    class Stop(BaseException):
        pass

    restored: list[list[str]] = []
    monkeypatch.setattr(store, "names", lambda: ["hist-x", "hist-y"])
    monkeypatch.setattr(metrics, "restore", restored.append)
    monkeypatch.setattr(monitor, "collect", lambda: (_ for _ in ()).throw(Stop()))
    with pytest.raises(Stop):
        monitor.run_forever()
    assert restored == [["hist-x", "hist-y"]]


def test_a_batch_is_written_exactly_after_metrics_write_seconds(
    history: HistoryFile, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "metrics_write_seconds", 60)
    history.add("shop", T0, _point(1.0))
    assert history.maybe_flush(T0 + 59) is False
    assert history.maybe_flush(T0 + 60) is True
    assert history.maybe_flush(T0 + 200) is False  # nothing waits


def test_a_point_is_kept_until_all_of_its_time_is_older_than_the_limit(
    history: HistoryFile, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "metrics_history_days", 2)
    _fill(history, "shop", T0, T0 + 600, 60)
    history.flush(T0 + 2 * DAY + 3599)  # its last second is still within the 2 days
    assert history.count("shop", step=3600) == 1
    history.flush(T0 + 2 * DAY + 3600)
    assert history.count("shop", step=3600) == 0


def test_the_write_at_exit_never_raises(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    opened = metrics_history.history_file()

    def full_disk(now: float) -> None:
        raise OSError(122, "Disk quota exceeded")

    monkeypatch.setattr(opened, "flush", full_disk)
    metrics_history.flush()  # registered with atexit: an error there would fail the process's exit
    assert "Disk quota exceeded" in capsys.readouterr().out
