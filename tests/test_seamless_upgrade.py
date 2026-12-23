"""Upgrades with minimal downtime (instances/seamless_upgrade.py): rehearse on an online copy, decide (ask for a long
one in production), apply while the gateway holds visitors, put everything back from the snapshot on failure, Apply
now / Apply at, and the recovery of an upgrade a panel stop cut off. Git runs for real (tests/test_seamless.py's
world); Docker never runs: the rehearsal, the snapshot, the upgrade and the checks are replaced and recorded."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pytest
from tests.test_seamless import NAME, World, _head, _job, world  # noqa: F401 - the fixture

from sudoo.config import live, settings
from sudoo.core import audit, jobs
from sudoo.core.state import STATE
from sudoo.engines.docker import DockerEngine
from sudoo.instances import backups, disk_use, operations, restore_preview, seamless, seamless_upgrade, store

VIEW = ("shop/views/view.xml", "<odoo/>")  # a change that needs a module upgrade


@pytest.fixture
def upgrade(world: World, monkeypatch: pytest.MonkeyPatch) -> World:  # noqa: F811 - the imported fixture
    world.rehearsal_seconds = 30.0  # type: ignore[attr-defined]
    world.rehearsal_fails = False  # type: ignore[attr-defined]
    world.upgrade_fails = False  # type: ignore[attr-defined]
    world.holds = []  # type: ignore[attr-defined]

    def write_candidate(self: DockerEngine, name: str, ports: Any, environment: Any = None) -> None:
        world.done.append(("write candidate",))

    def rehearse(job: jobs.Job, name: str, modules: list[str]) -> float:
        world.done.append(("rehearse", list(modules), _head(seamless.next_addons(name))))
        if world.rehearsal_fails:  # type: ignore[attr-defined]
            job.write("ERROR odoo.modules.loading: column x does not exist\n")
            raise jobs.JobError("the upgrade logged errors on the copy of seam")
        return float(world.rehearsal_seconds)  # type: ignore[attr-defined]

    def take(job: jobs.Job, name: str) -> dict[str, Any]:
        world.done.append(("snapshot",))
        return {"kind": "fast", "databases": {"seam": "seam_sudoo_snapshot"}}

    def restore(job: jobs.Job, name: str, found: dict[str, Any]) -> None:
        world.done.append(("restore snapshot", found["kind"]))

    def upgrade_modules(job: jobs.Job, name: str, modules: list[str]) -> None:
        world.holds.append(STATE.get(name)["deploy"].get("hold"))  # type: ignore[attr-defined]
        world.done.append(("upgrade", list(modules), _head(store.addons_dir(name))))
        if world.upgrade_fails:  # type: ignore[attr-defined]
            raise jobs.JobError("Odoo could not upgrade shop")

    monkeypatch.setattr(DockerEngine, "write_candidate", write_candidate)
    monkeypatch.setattr(seamless_upgrade, "rehearse", rehearse)
    monkeypatch.setattr(seamless_upgrade, "take_snapshot", take)
    monkeypatch.setattr(seamless_upgrade, "restore_snapshot", restore)
    monkeypatch.setattr(seamless_upgrade, "check_serving", lambda job, name: world.done.append(("check serving",)))
    monkeypatch.setattr(seamless_upgrade, "_drop", lambda job, name, db: world.done.append(("drop", db)))
    monkeypatch.setattr(operations, "_upgrade", upgrade_modules)
    return world


def _confirms(found: World) -> list[Any]:
    return [entry[1] for entry in found.done if entry[0] == "confirm"]


# ---------------------------------------------------------------- the modes


def test_the_upgrade_mode_and_long_action_follow_the_stage(upgrade: World) -> None:
    assert seamless_upgrade.mode(NAME) == ("rehearse_then_hold", "server")  # staging
    assert seamless_upgrade.long_action(NAME) == ("proceed", "server")
    store.update_env(NAME, STAGE="production")
    assert seamless_upgrade.mode(NAME) == ("rehearse_then_hold", "server")
    assert seamless_upgrade.long_action(NAME) == ("ask", "server")
    store.update_env(NAME, STAGE="development")
    assert seamless_upgrade.mode(NAME) == ("restart", "server")
    live.change({"seamless_upgrade_mode_development": "rehearse_then_hold"})
    assert seamless_upgrade.mode(NAME)[0] == "rehearse_then_hold"


def test_settings_defaults() -> None:
    assert settings.seamless_upgrade_mode_production == "rehearse_then_hold"
    assert settings.seamless_upgrade_mode_staging == "rehearse_then_hold"
    assert settings.seamless_upgrade_mode_development == "restart"
    assert settings.seamless_hold_seconds == 20 and settings.seamless_long_upgrade_minutes == 5
    assert settings.seamless_long_upgrade_action_production == "ask"
    assert settings.seamless_long_upgrade_action_staging == "proceed"
    assert settings.seamless_long_upgrade_action_development == "proceed"
    assert settings.seamless_fast_snapshot == "on"


def test_upgrade_mode_and_long_action_are_build_options() -> None:
    from sudoo.projects import build_options

    assert build_options.clean("upgrade_mode", "rehearse_then_hold") == "rehearse_then_hold"
    assert build_options.clean("long_upgrade_action", "ask") == "ask"
    with pytest.raises(ValueError):
        build_options.clean("upgrade_mode", "fast")
    project = {"id": "p", "options": {},
               "branches": {"main": {"stage": "production", "options": {"long_upgrade_action": "proceed"}}}}  # fmt: skip
    found = build_options.effective(project, "main", "production")
    assert found["long_upgrade_action"] == "proceed" and found["upgrade_mode"] == "server"


# ---------------------------------------------------------------- rehearse, decide, apply


def test_a_short_upgrade_is_rehearsed_then_applied_with_a_hold(upgrade: World) -> None:
    before = _head(upgrade.addons)
    target = upgrade.push(*VIEW)
    job = _job()
    assert seamless.attempt(job, NAME) is True
    assert _head(upgrade.addons) == target
    kinds = upgrade.kinds()
    order = ["rehearse", "confirm", "stop", "snapshot", "upgrade", "start", "check serving", "confirm"]
    assert [kind for kind in kinds if kind in order] == order
    assert ("rehearse", ["shop"], target) in upgrade.done  # the new code, on the copy, before anything changed
    assert ("upgrade", ["shop"], target) in upgrade.done  # the live upgrade runs on the new code
    hold = upgrade.holds[0]  # type: ignore[attr-defined]
    assert hold["seconds"] == 20 and hold["minutes"] == 1  # the gateway held visitors during the upgrade
    assert ("drop", "seam_sudoo_snapshot") in upgrade.done  # the snapshot goes after a success
    switch = job.details["switch"]
    assert switch["mode"] == "rehearse_then_hold" and switch["estimate_seconds"] == 30
    assert {phase["id"]: phase["status"] for phase in switch["phases"]} == {
        "preparing": "done", "rehearsing": "done", "approval": "skipped", "holding": "done", "upgrading": "done",
        "done": "done",
    }  # fmt: skip
    assert switch["downtime_seconds"] is not None
    state = STATE.get(NAME)
    assert state.get("deploy") is None and state.get("pending_upgrade") is None and state.get("previous_code") is None
    assert not seamless.previous_addons(NAME).exists()  # no code-only rollback over an upgraded database
    events = [entry["event"] for entry in audit.latest(5)]
    assert events[:2] == ["upgrade applied with a hold", "upgrade rehearsed and applied at once"]
    assert before != target


def test_a_long_production_upgrade_waits_for_approval(upgrade: World) -> None:
    store.update_env(NAME, STAGE="production")
    upgrade.rehearsal_seconds = 9 * 60  # type: ignore[attr-defined]
    before = _head(upgrade.addons)
    target = upgrade.push(*VIEW)
    job = _job()
    assert seamless.attempt(job, NAME) is True
    assert _head(upgrade.addons) == before  # nothing changed: visitors keep the current version
    assert "stop" not in upgrade.kinds() and "snapshot" not in upgrade.kinds()
    assert not seamless.next_addons(NAME).exists()
    found = seamless_upgrade.pending(NAME)
    assert found is not None and found["target"] == target and found["estimate_seconds"] == 540
    approval = next(phase for phase in job.details["switch"]["phases"] if phase["id"] == "approval")
    assert approval["status"] == "waiting" and job.details["switch"]["phase"] == "approval"
    assert any("Ready to apply (~9 min)" in note["text"] for note in job.notes)
    assert audit.latest(1)[0]["event"] == "upgrade rehearsed, waiting for approval"
    shown = seamless.status(NAME)["pending_upgrade"]
    assert shown["estimate_minutes"] == 9 and shown["modules"] == ["shop"] and shown["apply_at"] is None
    # the same commit again (a poll, a push): it keeps waiting, nothing is rehearsed twice
    upgrade.done.clear()
    again = _job("system")
    assert seamless.attempt(again, NAME) is True and "rehearse" not in upgrade.kinds()
    # Apply now
    upgrade.done.clear()
    applying = jobs.Job(NAME, "Apply the upgrade", "update", "admin1")
    seamless_upgrade.apply_pending(applying, NAME)
    assert _head(upgrade.addons) == target
    assert "rehearse" not in upgrade.kinds() and "upgrade" in upgrade.kinds()
    assert seamless_upgrade.pending(NAME) is None
    phases = {phase["id"]: phase["status"] for phase in applying.details["switch"]["phases"]}
    assert phases["rehearsing"] == "done" and phases["approval"] == "done" and phases["done"] == "done"
    assert audit.latest(2)[1]["event"] == "upgrade approved"


def test_a_long_staging_upgrade_proceeds(upgrade: World) -> None:
    upgrade.rehearsal_seconds = 9 * 60  # type: ignore[attr-defined]
    target = upgrade.push(*VIEW)
    assert seamless.attempt(_job(), NAME) is True
    assert _head(upgrade.addons) == target and seamless_upgrade.pending(NAME) is None


def test_a_failed_rehearsal_fails_the_build_and_changes_nothing(upgrade: World) -> None:
    upgrade.rehearsal_fails = True  # type: ignore[attr-defined]
    before = _head(upgrade.addons)
    target = upgrade.push(*VIEW)
    job = _job()
    with pytest.raises(jobs.JobError, match="nothing was changed"):
        seamless.attempt(job, NAME)
    assert _head(upgrade.addons) == before and not seamless.next_addons(NAME).exists()
    assert "stop" not in upgrade.kinds() and "confirm" not in upgrade.kinds()
    assert job.failed_step() == "Rehearsing the upgrade on a copy of the database"
    assert any("column x does not exist" in line for line in job.failure_log().splitlines())  # Why it failed
    failed = STATE.get(NAME)["update_failed"]
    assert failed["target"] == target and failed["rolled_back"] is True
    assert STATE.get(NAME).get("deploy") is None


def test_a_failed_live_upgrade_puts_the_snapshot_and_the_code_back(upgrade: World) -> None:
    upgrade.upgrade_fails = True  # type: ignore[attr-defined]
    before = _head(upgrade.addons)
    upgrade.push(*VIEW)
    job = _job()
    with pytest.raises(jobs.JobError, match="put back"):
        seamless.attempt(job, NAME)
    assert _head(upgrade.addons) == before
    assert ("restore snapshot", "fast") in upgrade.kinds() or ("restore snapshot", "fast") in upgrade.done
    assert ("start", before) in upgrade.done  # the old code runs again
    assert STATE.get(NAME).get("deploy") is None  # the hold is released
    assert len(_confirms(upgrade)) == 2  # hold, then release
    assert STATE.get(NAME)["update_failed"]["rolled_back"] is True
    assert job.failed_step() == "Upgrading modules: shop" or job.failure_log()
    assert audit.latest(1)[0]["event"] == "upgrade failed, put back"


@pytest.mark.parametrize("fails", ["start", "upgrade"])
def test_what_the_new_version_wrote_is_kept_when_it_does_not_answer(
    upgrade: World, monkeypatch: pytest.MonkeyPatch, fails: str
) -> None:
    before = _head(upgrade.addons)
    new = upgrade.push(*VIEW)
    kept: list[tuple[str, str, str]] = []

    def create(job: jobs.Job, name: str, kind: str, comment: str = "", undone: bool = False) -> list[Path]:
        assert undone
        kept.append((kind, comment, _head(upgrade.addons)))
        return [Path("kept.zip")]

    def serving(job: jobs.Job, name: str) -> None:
        raise jobs.JobError("the new version does not answer")

    monkeypatch.setattr(backups, "create", create)
    monkeypatch.setattr(disk_use, "usage", lambda name: {"total_bytes": 1})
    monkeypatch.setattr(restore_preview, "free_disk", lambda: 100)
    if fails == "start":
        monkeypatch.setattr(seamless_upgrade, "check_serving", serving)
    else:
        upgrade.upgrade_fails = True  # type: ignore[attr-defined]
    with pytest.raises(jobs.JobError) as failed:
        seamless.attempt(_job(), NAME)
    assert _head(upgrade.addons) == before and ("restore snapshot", "fast") in upgrade.done
    if fails == "start":  # scheduled actions ran, although visitors were held
        assert kept == [("manual", f"After the update to {new[:7]}, before it was undone", new)]
        assert "Records written after the update are in the backup kept.zip, kept until 20" in str(failed.value)
    else:
        assert kept == [] and "Records" not in str(failed.value)


def test_restart_upgrade_mode_falls_back_to_the_usual_update(upgrade: World) -> None:
    live.change({"seamless_upgrade_mode_staging": "restart"})
    upgrade.push(*VIEW)
    job = _job()
    assert seamless.attempt(job, NAME) is False
    assert job.details["switch"]["mode"] == "restart" and "rehearse" not in upgrade.kinds()


def test_code_only_updates_restart_when_only_upgrades_are_seamless(upgrade: World) -> None:
    live.change({"seamless_updates_staging": "restart"})
    upgrade.push()  # code only
    job = _job()
    assert seamless.attempt(job, NAME) is False
    assert "restart" in job.details["switch"]["fallback_reason"]


# ---------------------------------------------------------------- Apply at, the API, the recovery


def _pending(target: str = "a" * 40, before: str = "b" * 40, at: float | None = None) -> None:
    STATE.update(NAME, pending_upgrade={"target": target, "before": before, "modules": ["shop"],
                                        "estimate_seconds": 600, "rehearsed_at": time.time(), "job": "j", "at": at,
                                        "by": "admin1" if at else None})  # fmt: skip


def test_tick_starts_the_scheduled_upgrades(upgrade: World, monkeypatch: pytest.MonkeyPatch) -> None:
    started: list[tuple[str, str]] = []
    monkeypatch.setattr(seamless_upgrade, "start", lambda name, user: started.append((name, user)))
    _pending(at=time.time() + 600)
    assert seamless_upgrade.tick() == []
    _pending(at=time.time() - 1)
    assert seamless_upgrade.tick() == [NAME] and started == [(NAME, "admin1")]


def test_the_api_applies_now_or_at_a_time(
    upgrade: World, admin: tuple[Any, dict[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, headers = admin
    url = f"/api/v1/instances/{NAME}/deploy/apply"
    assert client.post(url, json={}, headers=headers).status_code == 409  # nothing waits
    _pending()
    data = client.get(f"/api/v1/instances/{NAME}/deploy", headers=headers).get_json()["data"]
    assert data["upgrade_mode"] == "rehearse_then_hold" and data["pending_upgrade"]["estimate_minutes"] == 10
    store.update_env(NAME, STAGE="production")
    assert client.post(url, json={}, headers=headers).status_code == 400  # production: confirm it
    at = time.strftime("%Y-%m-%dT%H:%M:00Z", time.gmtime(time.time() + 3600))
    answer = client.post(url, json={"at": at, "confirm_production": True}, headers=headers)
    assert answer.status_code == 200 and answer.get_json()["data"]["pending_upgrade"]["apply_at"]
    assert seamless_upgrade.pending(NAME)["by"] == "admin1"  # type: ignore[index]
    assert client.post(url, json={"at": "2020-01-01T00:00:00Z", "confirm_production": True},
                       headers=headers).status_code == 400  # fmt: skip
    assert client.post(url, json={"at": None, "confirm_production": True}, headers=headers).status_code == 200
    assert seamless_upgrade.pending(NAME)["at"] is None  # type: ignore[index]
    started: list[str] = []

    def start(name: str, user: str) -> jobs.Job:
        started.append(user)
        return jobs.Job(name, "Apply the upgrade", "update", user)

    monkeypatch.setattr(seamless_upgrade, "start", start)
    answer = client.post(url, json={"confirm_production": True}, headers=headers)
    assert answer.status_code == 202 and started == ["admin1"]


def test_apply_refuses_when_the_code_moved_since_the_rehearsal(upgrade: World) -> None:
    _pending(before="c" * 40)
    with pytest.raises(jobs.JobError, match="code changed since the rehearsal"):
        seamless_upgrade.apply_pending(jobs.Job(NAME, "Apply the upgrade", "update", "admin1"), NAME)
    assert seamless_upgrade.pending(NAME) is None


def test_recovery_puts_an_interrupted_upgrade_back_from_its_snapshot(upgrade: World) -> None:
    STATE.update(NAME, deploy={"kind": "upgrade", "phase": "upgrading", "serving": "normal", "swapped": False,
                               "hold": {"since": time.time(), "seconds": 20, "minutes": 2},
                               "snapshot": {"kind": "fast", "databases": {"seam": "seam_sudoo_snapshot"}}})  # fmt: skip
    seamless.resume(jobs.Job(NAME, "Finish an interrupted update", "update", "system"), NAME)
    assert ("restore snapshot", "fast") in upgrade.done
    assert "start" in upgrade.kinds() and STATE.get(NAME).get("deploy") is None


def test_recovery_of_a_rehearsal_only_cleans_up(upgrade: World) -> None:
    STATE.update(NAME, deploy={"kind": "upgrade", "phase": "rehearsing", "serving": "normal"})
    seamless.resume(jobs.Job(NAME, "Finish an interrupted update", "update", "system"), NAME)
    assert ("drop", "seam_sudoo_rehearsal") in upgrade.done
    assert "restore snapshot" not in upgrade.kinds() and STATE.get(NAME).get("deploy") is None


# ---------------------------------------------------------------- the commands


def test_the_snapshot_and_the_rehearsal_copy_commands(
    world: World, monkeypatch: pytest.MonkeyPatch  # noqa: F811 - the imported fixture
) -> None:
    ran: list[list[str]] = []
    job = _job()
    monkeypatch.setattr(job, "run", lambda cmd, timeout=None: ran.append(list(cmd)) or 0)
    monkeypatch.setattr(job, "run_unchecked", lambda cmd, timeout=None: ran.append(list(cmd)) or 0)
    found = seamless_upgrade.take_snapshot(job, NAME)
    assert found == {"kind": "fast", "databases": {"seam": "seam_sudoo_snapshot"}}
    text = [" ".join(cmd) for cmd in ran]
    assert any('CREATE DATABASE "seam_sudoo_snapshot" OWNER odoo TEMPLATE "seam"' in line for line in text)
    assert any("cp -al" in line and "/var/lib/odoo/filestore/seam_sudoo_snapshot" in line for line in text)
    ran.clear()
    seamless_upgrade._copy_online(job, NAME, "seam", "seam_sudoo_rehearsal")
    text = [" ".join(cmd) for cmd in ran]
    assert any("pg_dump" in line and "seam_sudoo_rehearsal" in line for line in text)
    ran.clear()
    seamless_upgrade.restore_snapshot(job, NAME, found)
    text = [" ".join(cmd) for cmd in ran]
    assert any('ALTER DATABASE "seam_sudoo_snapshot" RENAME TO "seam"' in line for line in text)
    with pytest.raises(jobs.JobError):
        seamless_upgrade._checked("bad name; DROP")


def test_without_the_fast_snapshot_the_usual_backup_is_taken(
    world: World, monkeypatch: pytest.MonkeyPatch  # noqa: F811 - the imported fixture
) -> None:
    live.change({"seamless_fast_snapshot": "off"})
    monkeypatch.setattr(backups, "create", lambda job, name, kind: [Path(f"{name}__seam__1__{kind}.zip")])
    found = seamless_upgrade.take_snapshot(_job(), NAME)
    assert found == {"kind": "backup", "files": ["seam__seam__1__before-update.zip"]}
