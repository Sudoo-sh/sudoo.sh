"""A paused or switched-off instance that is started for work sleeps again afterwards, with the same mark
(instances/sleeping.py): when the work succeeds, when it fails, and when the panel was restarted in between. And an
instance that lost its mark earlier (Odoo stopped cleanly, only its database running) gets it back, but never one
whose Odoo crashed, one stopped a moment ago, one a job works on, or production."""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from tests.instance_helpers import clear, make_instance

from sudoo import background, engines
from sudoo.config import settings
from sudoo.core import jobs
from sudoo.core.state import STATE
from sudoo.instances import backups, integrity, monitor, odoo_updates, operations, sleeping, store
from sudoo.projects import address

NAME = "nap"
PAUSED = {"paused": True, "switched_off": False}
OFF = {"paused": False, "switched_off": True}
AWAKE = {"paused": False, "switched_off": False}


class Server:
    """The instance's engine: what runs, and every command in order."""

    def __init__(self) -> None:
        self.running: set[str] = set()
        self.done: list[str] = []
        self.answers = True
        self.candidate = False

    def apply(self, job: Any, name: str, pull: bool = False) -> None:
        self.done.append("apply")

    def up(self, job: Any, name: str, *services: str, **_: Any) -> None:
        self.running |= set(services or ("odoo", "db"))
        self.done.append(" ".join(("up", *services)))

    def stop(self, job: Any, name: str, *services: str, **_: Any) -> None:
        self.running -= set(services or ("odoo", "db"))
        self.done.append(" ".join(("stop", *services)))

    def candidate_running(self, name: str, service: str) -> bool:
        return self.candidate and service == "odoo"

    def exec_cmd(self, name: str, service: str, *args: str, **_: Any) -> list[str]:
        return ["true"]


def mark() -> dict[str, bool]:
    state = STATE.get(NAME)
    return {key: bool(state.get(key)) for key in ("paused", "switched_off")}


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Iterator[Server]:
    made: list[str] = []
    make_instance(made, NAME, "development")
    found = Server()
    monkeypatch.setattr(store, "names", lambda: [NAME])
    monkeypatch.setattr(engines, "of", lambda name: found)
    monkeypatch.setitem(monitor.STATUS, NAME, {"running": False, "db_running": False})
    for module, name in (
        (operations, "refresh_addons_path"),
        (operations, "_catch_mail"),
        (operations.resources, "write_conf"),
        (operations.mail_catcher, "prepare"),
        (operations.python_requirements, "ensure_site"),
        (operations.exposure, "ensure"),
        (integrity, "put_back_images"),
    ):
        monkeypatch.setattr(module, name, lambda *args, **kwargs: None)

    def ready(job: jobs.Job, name: str, strict: bool = False) -> None:
        if not found.answers:
            raise jobs.JobError("Odoo did not answer after it was started")
        monitor.mark_running(name)

    def create(job: jobs.Job, name: str, kind: str = "manual", comment: str = "") -> list[Path]:
        found.up(job, name, "db")
        return [Path("b.zip")]

    monkeypatch.setattr(operations, "_wait_until_ready", ready)
    monkeypatch.setattr(backups, "create", create)
    yield found
    STATE.remove(NAME)
    clear(made)


def run(work: Callable[..., object], *args: Any) -> jobs.Job:
    job = jobs.start(NAME, "Work", "update", work, NAME, *args)
    while job.finished is None:
        time.sleep(0.01)
    with jobs.INSTANCE_LOCKS[NAME]:  # held until its end listeners are done: only then is the instance not busy
        pass
    return job


# ---------------------------------------------------------------- the mark survives work


@pytest.mark.parametrize("asleep", [PAUSED, OFF])
@pytest.mark.parametrize("answers", [True, False])
def test_an_odoo_update_leaves_a_sleeping_instance_as_it_was(
    server: Server, asleep: dict[str, bool], answers: bool
) -> None:
    STATE.update(NAME, **asleep)
    server.answers = answers  # False: the check fails, and so does the start of the previous Odoo
    assert run(odoo_updates.update).status == ("success" if answers else "failed")
    assert "up" in server.done  # Odoo was started for the check
    assert server.running == set() and mark() == asleep
    assert monitor.status(NAME) == ("paused" if asleep["paused"] else "switched_off")
    assert sleeping.interrupted() == []


def test_the_update_of_a_sleeping_instance_is_no_visit(server: Server) -> None:
    STATE.update(NAME, **PAUSED, last_visit=1000.0)
    run(odoo_updates.update)
    assert STATE.get(NAME)["last_visit"] == 1000.0 and not STATE.get(NAME).get("used_since")


def test_a_running_instance_is_not_put_to_sleep(server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    server.running = {"odoo", "db"}
    monkeypatch.setitem(monitor.STATUS, NAME, {"running": True, "db_running": True})
    assert run(odoo_updates.update).status == "success"
    assert server.running == {"odoo", "db"} and mark() == AWAKE


def test_a_start_someone_asked_for_wakes_it(server: Server) -> None:
    STATE.update(NAME, **PAUSED)
    assert run(operations.wake).status == "success"
    assert mark() == AWAKE and server.running == {"odoo", "db"}


@pytest.mark.parametrize("fails", [False, True])
@pytest.mark.parametrize(
    "work", [lambda job, name: operations.backup(job, name), lambda job, name: address.apply(job, name, "https://x.y")]
)
def test_work_that_only_needs_the_database_stops_it_again(
    server: Server, monkeypatch: pytest.MonkeyPatch, work: Callable[..., object], fails: bool
) -> None:
    STATE.update(NAME, **OFF)

    def broken(*args: Any, **kwargs: Any) -> None:
        if fails:
            raise jobs.JobError("no space left")

    original = backups.create
    monkeypatch.setattr(backups, "create", lambda *a, **k: (original(*a, **k), broken())[0])
    monkeypatch.setattr(jobs.Job, "run", broken)
    assert run(work).status == ("failed" if fails else "success")
    assert "up db" in server.done and server.running == set() and mark() == OFF


def test_a_failure_to_stop_does_not_hide_why_the_work_failed(server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    STATE.update(NAME, **PAUSED)

    def refuses(*args: Any, **kwargs: Any) -> None:
        raise jobs.JobError("cannot stop")

    monkeypatch.setattr(server, "stop", refuses)
    job = jobs.Job(NAME, "Work", "update", "t")
    with pytest.raises(jobs.JobError, match="the reason"), sleeping.after_work(job, NAME, True):
        raise jobs.JobError("the reason")
    assert mark() == PAUSED


# ---------------------------------------------------------------- the panel was restarted in between


@pytest.mark.parametrize("asleep", [PAUSED, OFF])
def test_work_a_restart_cut_off_is_followed_by_sleep(
    server: Server, monkeypatch: pytest.MonkeyPatch, asleep: dict[str, bool]
) -> None:
    STATE.update(NAME, **asleep)
    job = jobs.Job(NAME, "Work", "update", "system")
    work = sleeping.after_work(job, NAME, True)
    work.__enter__()
    operations._start_odoo(job, NAME)
    monkeypatch.setitem(monitor.STATUS, NAME, {"running": True, "db_running": True})  # and here the panel stopped
    with jobs.INSTANCE_LOCKS[NAME]:
        assert background.finish_interrupted_work() == []  # a job works on it: not now
    assert background.finish_interrupted_work() == [NAME]
    while jobs.unfinished(NAME):
        time.sleep(0.01)
    assert server.running == set() and mark() == asleep
    assert background.finish_interrupted_work() == []


def test_an_instance_someone_started_after_the_restart_stays_awake(server: Server) -> None:
    STATE.update(NAME, **PAUSED)
    sleeping.after_work(jobs.Job(NAME, "Work", "update", "system"), NAME, True).__enter__()
    run(operations.wake)
    assert sleeping.interrupted() == [] and server.running == {"odoo", "db"} and mark() == AWAKE


# ---------------------------------------------------------------- instances that lost their mark


def stamp(minutes_ago: float) -> str:
    return datetime.fromtimestamp(time.time() - minutes_ago * 60, UTC).strftime("%Y-%m-%dT%H:%M:%S.%f") + "789Z"


@pytest.fixture
def lost(server: Server, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The instance as an earlier update left it: no mark, Odoo stopped cleanly days ago, its database running."""
    monkeypatch.setitem(monitor.STATUS, NAME, {"running": False, "db_running": True})
    STATE.update(NAME, **AWAKE)
    found: dict[str, Any] = {
        "odoo": {"Status": "exited", "ExitCode": 0, "OOMKilled": False, "Error": "", "FinishedAt": stamp(5000)},
        "db": {"Status": "running", "StartedAt": stamp(3000)},
    }

    def capture(cmd: list[str], timeout: float = 30) -> str:
        assert cmd[:2] == ["docker", "inspect"]
        return "\n".join(json.dumps(found[part]) for part in ("odoo", "db") if found[part])

    monkeypatch.setattr(sleeping, "capture", capture)
    return found


def test_an_instance_that_lost_its_mark_is_paused_and_its_database_stopped(
    lost: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(background, "succeeds", lambda cmd, timeout=30: cmd[-2:] == ["stop", "db"])
    assert sleeping.mark_forgotten() == [NAME]
    assert mark() == PAUSED and monitor.status(NAME) == "paused"
    assert background.stop_left_databases() == [NAME]
    assert sleeping.mark_forgotten() == []


@pytest.mark.parametrize(
    ("part", "change"),
    [
        ("odoo", {"ExitCode": 1}),  # crashed
        ("odoo", {"ExitCode": 137}),  # killed
        ("odoo", {"OOMKilled": True}),  # out of memory
        ("odoo", {"Error": "port is already allocated"}),  # could not be started again
        ("odoo", {"Status": "restarting"}),
        ("odoo", {"Status": "created", "FinishedAt": "0001-01-01T00:00:00Z"}),  # never ran
        ("odoo", {"FinishedAt": "0001-01-01T00:00:00Z"}),
        ("odoo", {"FinishedAt": stamp(5)}),  # stopped a moment ago
        ("db", {"StartedAt": stamp(5)}),  # someone started its database a moment ago
        ("db", {"Status": "exited"}),
    ],
)
def test_any_other_state_is_left_alone(lost: dict[str, Any], part: str, change: dict[str, Any]) -> None:
    lost[part].update(change)
    assert sleeping.mark_forgotten() == [] and mark() == AWAKE


def test_an_instance_that_cannot_be_read_is_left_alone(lost: dict[str, Any]) -> None:
    lost["db"] = None
    assert sleeping.mark_forgotten() == [] and mark() == AWAKE


def test_a_job_production_or_a_second_copy_keep_it_as_it_is(lost: dict[str, Any], server: Server) -> None:
    with jobs.INSTANCE_LOCKS[NAME]:
        assert sleeping.mark_forgotten() == []
    server.candidate = True  # a seamless update's copy serves its visitors
    assert sleeping.mark_forgotten() == []
    server.candidate = False
    STATE.update(NAME, deploy={"phase": "switched"})
    assert sleeping.mark_forgotten() == []
    STATE.update(NAME, deploy=None)
    store.update_env(NAME, STAGE="production")  # it should run: the alert that it is down must stay
    assert sleeping.mark_forgotten() == [] and mark() == AWAKE


def test_the_time_is_a_setting_and_0_turns_it_off(lost: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    assert settings.forgotten_pause_minutes == 60
    monkeypatch.setattr(settings, "forgotten_pause_minutes", 0)
    assert sleeping.mark_forgotten() == []
    monkeypatch.setattr(settings, "forgotten_pause_minutes", 4000)  # its database started 3000 minutes ago
    assert sleeping.mark_forgotten() == []
    monkeypatch.setattr(settings, "forgotten_pause_minutes", 2000)
    assert sleeping.mark_forgotten() == [NAME]
