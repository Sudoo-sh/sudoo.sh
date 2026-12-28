"""Deploy windows (projects/deploy_windows.py, web/v1/deploy_windows.py): a push outside a window waits and is applied
when the next window opens (only the newest, with every commit listed); "Apply at" schedules an update; "Apply now"
while the window is closed needs deploys.force, a reason and, for production, "Confirm it's you"; the policy is set on
the project, a stage or a branch, and a lock above keeps the levels below from changing it. Docker, Odoo and GitHub
never run: jobs are recorded and the clock is fixed."""

from __future__ import annotations

import shutil
import subprocess
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient
from tests.credential_helpers import grant_fresh, unconfirmed

from conftest import sign_in
from sudoo import accounts, projects, roles, triggers
from sudoo.config import live
from sudoo.core import audit, jobs
from sudoo.core.jobs import Job
from sudoo.core.state import STATE
from sudoo.instances import deploy_queue, operations, store
from sudoo.notifications import centre
from sudoo.premium import servers
from sudoo.projects import access, builds, deploy_windows, project_roles
from sudoo.repos import github
from sudoo.storage import storage

Client = tuple[FlaskClient, dict[str, str]]
NAMES = ("dw-main", "dw-dev", "dw-stage")
REPO = "https://github.com/Acme/Deploy"
SHA = "e" * 40
NIGHTLY = {"windows": [{"days": [0, 1, 2, 3, 4, 5, 6], "start": "22:00", "end": "23:59"}], "freezes": []}
NOON = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)  # a Tuesday
NIGHT = datetime(2026, 12, 15, 22, 1, tzinfo=UTC)
MAINTAINER_PASSWORD = "walnut-harbour-ember-73"


def _instance(name: str, stage: str, branch: str, project_id: str) -> None:
    folder = store.folder(name)
    (folder / "addons").mkdir(parents=True, exist_ok=True)
    (folder / "docker-compose.yml").write_text("services: {}\n")
    subprocess.run(["git", "init", "-q", str(folder / "addons")], check=True)
    subprocess.run(["git", "-C", str(folder / "addons"), "config", "remote.origin.url", REPO], check=True)
    store.write_env(
        name,
        {
            "ODOO_VERSION": "18.0",
            "EDITION": "community",
            "DB_NAME": name.replace("-", "_"),
            "GATEWAY_PORT": 39860 + 2 * NAMES.index(name),
            "ODOO_PORT": 39861 + 2 * NAMES.index(name),
            "GIT_BRANCH": branch,
            "AUTO_UPDATE": "true",
            "AUTO_UPGRADE": "true",
            "AUTO_PAUSE": "true",
            "DELETE_AFTER_DAYS": "30",
            "CREATED_AT": int(time.time() - 3600),
            "STAGE": stage,
            "PROJECT": project_id,
        },
    )


class Clock:
    def __init__(self) -> None:
        self.at = NOON

    def __call__(self) -> datetime:
        return self.at


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    found = Clock()
    monkeypatch.setattr(deploy_windows, "now", found)
    return found


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[Job]:
    calls: list[Job] = []

    def fake_start(instance: str, action: str, kind: str, fn: Any, *args: Any, user: str = "system",
                   details: dict[str, Any] | None = None, **_: Any) -> Job:  # fmt: skip
        job = Job(instance, action, kind, user)
        job.details = dict(details or {})
        job.fn = fn  # type: ignore[attr-defined]
        calls.append(job)
        return job

    monkeypatch.setattr(jobs, "start", fake_start)
    return calls


@pytest.fixture
def project(monkeypatch: pytest.MonkeyPatch, clock: Clock) -> Iterator[dict[str, Any]]:
    monkeypatch.setattr(github, "heads", lambda address: ({"main": SHA, "dev": "d" * 40, "qa": "a" * 40}, "main",
                                                          None))  # fmt: skip
    monkeypatch.setattr(deploy_windows, "read_commits", lambda name: [
        {"sha": "e" * 7, "full_sha": SHA, "subject": "Fix the invoice total", "author": "Huda", "when": ""},
        {"sha": "f" * 7, "full_sha": "f" * 40, "subject": "Add the VAT field", "author": "Omar", "when": ""},
    ])  # fmt: skip
    monkeypatch.setattr(deploy_windows, "later", lambda fn: fn())
    made = projects.create(repository="Acme/Deploy", odoo_version="18.0", edition="community", origin="linked",
                           user="t")  # fmt: skip
    projects.change(made["id"], lambda p: {**p, "branches": {"main": {"stage": "production"},
                                                             "qa": {"stage": "staging"},
                                                             "dev": {"stage": "development"}}})  # fmt: skip
    _instance("dw-main", "production", "main", made["id"])
    _instance("dw-dev", "development", "dev", made["id"])
    _instance("dw-stage", "staging", "qa", made["id"])
    access.forget_restrictions()
    yield projects.get(made["id"]) or made
    for name in NAMES:
        shutil.rmtree(store.folder(name), ignore_errors=True)
        STATE.remove(name)
    for collection in (deploy_windows.WAITING, deploy_windows.LOG, builds.COLLECTION):
        for key in list(storage().all(collection)):
            storage().delete(collection, key)
    projects.remove(made["id"])
    live.change(dict.fromkeys(live.overrides()))
    access.forget_restrictions()


@pytest.fixture
def maintainer(app: Flask, passwords: dict[str, str]) -> Iterator[Client]:
    if accounts.get("dwmaint") is None:
        accounts.create("dwmaint", "maintainer", MAINTAINER_PASSWORD, email="dw@example.com")
    yield sign_in(app, "dwmaint", MAINTAINER_PASSWORD)


def _nightly(project: dict[str, Any], branch: str | None = None) -> None:
    if branch:
        deploy_windows.change_branch(project["id"], branch, {"policy": NIGHTLY}, "t")
    else:
        deploy_windows.change_project(project["id"], {"policy": NIGHTLY}, "t")


# ---------------------------------------------------------------- who may force


def test_deploys_force_belongs_to_administrators_and_project_admins() -> None:
    assert "deploys.force" in roles.PERMISSIONS
    assert "deploys.force" in roles.permissions("super_admin")
    assert "deploys.force" in roles.permissions("admin")
    assert "deploys.force" not in roles.permissions("maintainer")
    assert "deploys.force" not in roles.permissions("developer")
    assert "deploys.force" in project_roles.rights(None, "admin", "production")
    assert "deploys.force" not in project_roles.rights(None, "maintainer", "production")
    assert "deploys.force" in access.PROJECT_PERMISSIONS


def test_deploy_force_roles_can_add_maintainers() -> None:
    live.change({"deploy_force_roles": "maintainers"})
    try:
        assert "deploys.force" in roles.permissions("maintainer")
        assert "deploys.force" in project_roles.rights(None, "maintainer", "production")
        assert "deploys.force" not in roles.permissions("developer")
        assert "deploys.force" not in project_roles.rights(None, "developer", "development")
    finally:
        live.change({"deploy_force_roles": None})


# ---------------------------------------------------------------- the policy on its levels


def test_no_window_keeps_todays_behaviour(project: dict[str, Any], started: list[Job]) -> None:
    triggers.request_update("dw-main", "push")
    assert [j.instance for j in started] == ["dw-main"] and started[0].fn is operations.update_code
    assert storage().get(deploy_windows.WAITING, "dw-main") is None
    found = deploy_windows.branch_state(projects.get(project["id"]) or project, "main")
    assert found["restricted"] is False and found["status"] == "open" and found["waiting"] is None


def test_the_branch_follows_its_stage_then_the_project(project: dict[str, Any]) -> None:
    pid = project["id"]
    _nightly(project)
    current = projects.get(pid) or project
    assert deploy_windows.resolved(current, "dev").source == "project"
    deploy_windows.change_stage(pid, "development", {"policy": {"windows": [], "freezes": []}}, "t")
    current = projects.get(pid) or project
    assert deploy_windows.resolved(current, "dev").source == "stage"
    assert deploy_windows.resolved(current, "dev").policy["windows"] == []
    assert deploy_windows.resolved(current, "main").source == "project"
    deploy_windows.change_branch(pid, "dev", {"policy": NIGHTLY}, "t")
    current = projects.get(pid) or project
    assert deploy_windows.resolved(current, "dev").source == "branch"
    deploy_windows.change_branch(pid, "dev", {"policy": None}, "t")  # inherit again
    assert deploy_windows.resolved(projects.get(pid) or project, "dev").source == "stage"
    assert deploy_windows.resolved(projects.get(pid) or project, "qa").source == "project"


def test_a_lock_keeps_the_levels_below_from_their_own(project: dict[str, Any]) -> None:
    pid = project["id"]
    deploy_windows.change_branch(pid, "main", {"policy": {"windows": [], "freezes": []}}, "t")
    deploy_windows.change_project(pid, {"policy": NIGHTLY, "locked": True}, "t")
    current = projects.get(pid) or project
    found = deploy_windows.resolved(current, "main")
    assert found.source == "project" and found.locked_by == "project" and "branch" in found.ignored
    assert deploy_windows.bound(current, "stage").locked_by == "project"
    assert deploy_windows.bound(current, "branch", "production").locked_by == "project"
    deploy_windows.change_project(pid, {"locked": False}, "t")
    deploy_windows.change_stage(pid, "production", {"policy": NIGHTLY, "locked": True}, "t")
    current = projects.get(pid) or project
    assert deploy_windows.bound(current, "stage").locked_by is None
    assert deploy_windows.bound(current, "branch", "production").locked_by == "stage"
    assert deploy_windows.bound(current, "branch", "staging").locked_by is None


def test_the_time_zone_is_the_policys_then_the_settings(project: dict[str, Any]) -> None:
    assert deploy_windows.zone_for({"timezone": None}).key == "UTC"
    live.change({"deploy_window_timezone": "Africa/Cairo"})
    assert deploy_windows.zone_for({"timezone": None}).key == "Africa/Cairo"
    assert deploy_windows.zone_for({"timezone": "Asia/Gaza"}).key == "Asia/Gaza"
    live.change({"deploy_window_timezone": None, "timezone": "Europe/Berlin"})
    assert deploy_windows.zone_for({"timezone": None}).key == "Europe/Berlin"


# ---------------------------------------------------------------- pushes outside a window


def test_a_push_outside_the_window_waits(project: dict[str, Any], started: list[Job]) -> None:
    _nightly(project)
    triggers.request_update("dw-main", "push to main")
    assert started == []
    waiting = storage().get(deploy_windows.WAITING, "dw-main")
    assert waiting is not None and waiting["branch"] == "main" and waiting["head"] == SHA
    assert [c["subject"] for c in waiting["commits"]] == ["Fix the invoice total", "Add the VAT field"]
    found = deploy_windows.branch_state(projects.get(project["id"]) or project, "main")
    assert found["status"] == "waiting" and found["next_opening"] == "2026-12-15T22:00:00Z"
    assert found["waiting"]["count"] == 2 and found["waiting"]["head"] == SHA
    entry = audit.latest(1, instance="dw-main")[0]
    assert entry["event"] == "automatic update waiting for the deploy window"
    assert any(item["kind"] == "deploy_waiting" for item in storage().all(centre.FEED).values())


def test_several_pushes_apply_the_newest_once_when_the_window_opens(
    project: dict[str, Any], started: list[Job], clock: Clock
) -> None:
    _nightly(project)
    for reason in ("push one", "push two", "push three"):
        triggers.request_update("dw-main", reason)
    waiting = storage().get(deploy_windows.WAITING, "dw-main") or {}
    assert len(waiting["pushes"]) == 3 and started == []
    assert deploy_windows.tick() == []  # still closed
    clock.at = NIGHT
    assert deploy_windows.tick() == ["dw-main"]
    assert len(started) == 1 and started[0].fn is operations.update_code
    assert started[0].details["deploy"]["kind"] == "window" and started[0].details["build"] == "push"
    assert storage().get(deploy_windows.WAITING, "dw-main") is None
    assert deploy_windows.tick() == []  # nothing left
    log = deploy_windows.log_of(project["id"])
    assert log[0]["kind"] == "window" and log[0]["branch"] == "main" and log[0]["commits"] == 2


def test_a_regular_check_is_not_one_more_push(project: dict[str, Any], started: list[Job]) -> None:
    _nightly(project)
    for reason in ("push 1", deploy_queue.FOUND, "push 2", deploy_queue.FOUND):
        triggers.request_update("dw-main", reason)
    doc = storage().get(deploy_windows.WAITING, "dw-main") or {}
    assert started == [] and doc["count"] == 2 and [p["reason"] for p in doc["pushes"]] == ["push 1", "push 2"]


def test_inside_the_window_a_push_is_applied_at_once(project: dict[str, Any], started: list[Job], clock: Clock) -> None:
    _nightly(project)
    clock.at = NIGHT
    triggers.request_update("dw-main", "push")
    assert len(started) == 1 and "deploy" not in started[0].details


def test_a_busy_instance_keeps_waiting_until_the_next_check(
    project: dict[str, Any], started: list[Job], clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    _nightly(project)
    triggers.request_update("dw-main", "push")
    clock.at = NIGHT
    monkeypatch.setattr(jobs, "unfinished", lambda name: True)
    assert deploy_windows.tick() == []
    assert storage().get(deploy_windows.WAITING, "dw-main") is not None
    monkeypatch.setattr(jobs, "unfinished", lambda name: False)
    assert deploy_windows.tick() == ["dw-main"]


def test_a_freeze_holds_pushes_with_its_reason(project: dict[str, Any], started: list[Job], clock: Clock) -> None:
    freeze = {"start": "2026-12-15", "end": "2026-12-16", "reason": "Month-end closing"}
    deploy_windows.change_project(project["id"], {"policy": {"windows": [], "freezes": [freeze]}}, "t")
    triggers.request_update("dw-dev", "push")
    assert started == []
    found = deploy_windows.branch_state(projects.get(project["id"]) or project, "dev")
    assert found["status"] == "frozen" and found["freeze"]["reason"] == "Month-end closing"
    assert found["next_opening"] == "2026-12-17T00:00:00Z"
    clock.at = datetime(2026, 12, 17, 0, 0, tzinfo=UTC)
    assert deploy_windows.tick() == ["dw-dev"]


def test_switching_the_feature_off_applies_at_once_and_releases_what_waits(
    project: dict[str, Any], started: list[Job]
) -> None:
    _nightly(project)
    triggers.request_update("dw-main", "push")
    assert started == []
    live.change({"deploy_windows_enabled": False})
    triggers.request_update("dw-dev", "push")
    assert [j.instance for j in started] == ["dw-dev"]
    assert deploy_windows.tick() == ["dw-main"]


def test_a_locked_branch_is_not_applied_by_the_window(
    project: dict[str, Any], started: list[Job], clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    _nightly(project)
    triggers.request_update("dw-main", "push")
    clock.at = NIGHT
    monkeypatch.setattr(access, "instance_lock", lambda name, closures=True: {"by": "admin1"})
    assert deploy_windows.tick() == []
    assert storage().get(deploy_windows.WAITING, "dw-main") is not None


def test_a_deleted_instance_stops_waiting(project: dict[str, Any], started: list[Job], clock: Clock) -> None:
    _nightly(project)
    triggers.request_update("dw-dev", "push")
    shutil.rmtree(store.folder("dw-dev"))
    clock.at = NIGHT
    assert deploy_windows.tick() == []
    assert storage().get(deploy_windows.WAITING, "dw-dev") is None


# ---------------------------------------------------------------- scheduled updates


def test_a_scheduled_update_runs_at_its_time(project: dict[str, Any], started: list[Job], clock: Clock) -> None:
    _nightly(project)
    current = projects.get(project["id"]) or project
    at = datetime(2026, 12, 15, 22, 30, tzinfo=UTC)
    names = deploy_windows.schedule(current, "dev", at, "admin1", reason="", forced=False)
    assert names == ["dw-dev"]
    found = deploy_windows.branch_state(projects.get(project["id"]) or project, "dev")
    assert found["waiting"]["scheduled"]["at"] == "2026-12-15T22:30:00Z"
    assert found["waiting"]["scheduled"]["by"] == "admin1"
    clock.at = datetime(2026, 12, 15, 22, 29, tzinfo=UTC)
    deploy_windows.change_project(project["id"], {"policy": {"windows": [], "freezes": [
        {"start": "2026-12-15", "end": "2026-12-15", "reason": "x"}]}}, "t")  # fmt: skip
    assert deploy_windows.tick() == []  # not yet, and a freeze keeps the window shut
    clock.at = at
    assert deploy_windows.tick() == ["dw-dev"]  # its time came: it runs (it was checked when it was scheduled)
    assert started[0].details["deploy"]["kind"] == "scheduled" and started[0].user == "admin1"
    assert started[0].details["build"] == "manual"


def test_cancelling_a_schedule_keeps_the_waiting_push(project: dict[str, Any], started: list[Job]) -> None:
    _nightly(project)
    triggers.request_update("dw-main", "push")
    current = projects.get(project["id"]) or project
    deploy_windows.schedule(current, "main", datetime(2026, 12, 15, 22, 10, tzinfo=UTC), "admin1", "", False)
    deploy_windows.cancel_schedule(current, "main")
    waiting = storage().get(deploy_windows.WAITING, "dw-main") or {}
    assert waiting.get("scheduled") is None and waiting["head"] == SHA
    deploy_windows.schedule(current, "dev", datetime(2026, 12, 15, 22, 10, tzinfo=UTC), "admin1", "", False)
    deploy_windows.cancel_schedule(current, "dev")  # nothing waited there: nothing is left
    assert storage().get(deploy_windows.WAITING, "dw-dev") is None


def test_the_scheduled_result_tells_the_scheduler_and_the_admins(
    project: dict[str, Any], started: list[Job], monkeypatch: pytest.MonkeyPatch, passwords: dict[str, str]
) -> None:
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(deploy_windows, "_mail", lambda address, key, account, **values: sent.append((address, key))
                        or True)  # fmt: skip
    job = Job("dw-dev", "Scheduled update", "update", "admin1")
    job.details = {"deploy": {"kind": "scheduled", "by": "admin1", "reason": ""}}
    job.status = "failed"
    deploy_windows.job_ended(job)
    assert ("ada@example.com", "deploy_result") in sent
    assert sum(1 for address, _ in sent if address == "ada@example.com") == 1  # the scheduler is also an admin
    assert any(item["kind"] == "deploy_failed" for item in storage().all(centre.FEED).values())


@pytest.mark.parametrize(("status", "mood"), [("success", "done"), ("failed", "trouble")])
def test_the_result_is_coloured_by_how_it_went(
    status: str, mood: str, project: dict[str, Any], monkeypatch: pytest.MonkeyPatch, passwords: dict[str, str]
) -> None:
    moods: list[object] = []
    monkeypatch.setattr(deploy_windows, "_mail", lambda *_, **values: moods.append(values["mood"]) or True)
    job = Job("dw-dev", "Scheduled update", "update", "admin1")
    job.details = {"deploy": {"kind": "scheduled", "by": "admin1", "reason": ""}}
    job.status = status
    deploy_windows.job_ended(job)
    assert moods and set(moods) == {mood}


# ---------------------------------------------------------------- the API


def test_reading_a_branch_says_when_it_opens(admin: Client, project: dict[str, Any], started: list[Job]) -> None:
    client, headers = admin
    _nightly(project)
    triggers.request_update("dw-main", "push")
    data = client.get(f"/api/v1/projects/{project['id']}/branches/main/deploy-windows", headers=headers).get_json()
    found = data["data"]
    assert found["status"] == "waiting" and found["timezone"] == "UTC" and found["utc_offset"] == "+00:00"
    assert found["source"] == "project" and found["policy"] == {**NIGHTLY, "timezone": None}
    assert found["waiting"]["count"] == 2 and found["can_force"] is True and found["can_apply"] is True


def test_changing_the_policy_needs_projects_manage_and_respects_a_lock(
    admin: Client, operator: Client, project: dict[str, Any]
) -> None:
    client, headers = admin
    url = f"/api/v1/projects/{project['id']}/deploy-windows"
    answer = client.put(url, json={"policy": NIGHTLY, "locked": True}, headers=headers)
    assert answer.status_code == 200, answer.get_json()
    assert answer.get_json()["data"]["own"]["locked"] is True
    assert audit.latest(1)[0]["event"] == "deploy windows changed"
    branch_url = f"/api/v1/projects/{project['id']}/branches/dev/deploy-windows"
    refused = client.put(branch_url, json={"policy": {"windows": [], "freezes": []}}, headers=headers)
    assert refused.status_code == 400 and "locked" in refused.get_json()["detail"]
    bad = client.put(url, json={"policy": {"windows": "always"}}, headers=headers)
    assert bad.status_code == 400
    locked_stage = client.put(url, json={"stage": "staging", "policy": NIGHTLY}, headers=headers)
    assert locked_stage.status_code == 400  # the project's lock binds its stages too
    assert client.put(url, json={"locked": False}, headers=headers).status_code == 200
    stage = client.put(url, json={"stage": "staging", "policy": NIGHTLY}, headers=headers)
    assert stage.status_code == 200 and stage.get_json()["data"]["stages"]["staging"]["policy"]["windows"]
    session, operator_headers = operator
    assert session.put(url, json={"policy": None}, headers=operator_headers).status_code in (403, 404)


def test_apply_now_inside_the_window_needs_only_the_update_right(
    operator: Client, project: dict[str, Any], started: list[Job], clock: Clock
) -> None:
    _nightly(project)
    clock.at = NIGHT
    session, headers = operator
    answer = session.post(f"/api/v1/projects/{project['id']}/branches/dev/deploy-windows/apply", json={},
                          headers=headers)  # fmt: skip
    assert answer.status_code == 202, answer.get_json()
    assert started[-1].instance == "dw-dev" and started[-1].details["deploy"]["kind"] == "now"


def test_forcing_needs_the_right_and_a_reason(
    operator: Client, maintainer: Client, admin: Client, project: dict[str, Any], started: list[Job]
) -> None:
    _nightly(project)
    url = f"/api/v1/projects/{project['id']}/branches/dev/deploy-windows/apply"
    session, headers = operator  # a developer: no deploys.force
    refused = session.post(url, json={"reason": "hotfix"}, headers=headers)
    assert refused.status_code == 403
    session, headers = maintainer
    assert session.post(url, json={"reason": "hotfix"}, headers=headers).status_code == 403
    client, headers = admin
    no_reason = client.post(url, json={}, headers=headers)
    assert no_reason.status_code == 400 and "reason" in no_reason.get_json()["detail"]
    answer = client.post(url, json={"reason": "Customer blocked by a bug"}, headers=headers)
    assert answer.status_code == 202, answer.get_json()
    deploy = started[-1].details["deploy"]
    assert deploy == {"kind": "forced", "by": "admin1", "reason": "Customer blocked by a bug"}
    assert audit.latest(1, instance="dw-dev")[0]["event"] == "update forced outside the deploy window"
    assert any(item["kind"] == "deploy_forced" for item in storage().all(centre.FEED).values())
    assert deploy_windows.log_of(project["id"])[0]["reason"] == "Customer blocked by a bug"
    live.change({"deploy_force_requires_reason": False})
    assert client.post(url, json={}, headers=headers).status_code == 202


def test_maintainers_force_when_the_setting_says_so(
    maintainer: Client, project: dict[str, Any], started: list[Job]
) -> None:
    _nightly(project)
    live.change({"deploy_force_roles": "maintainers"})
    session, headers = maintainer
    url = f"/api/v1/projects/{project['id']}/branches/dev/deploy-windows/apply"
    assert session.post(url, json={"reason": "hotfix"}, headers=headers).status_code == 202


def test_forcing_production_asks_to_confirm_its_you(admin: Client, project: dict[str, Any], started: list[Job]) -> None:
    _nightly(project)
    client, headers = admin
    url = f"/api/v1/projects/{project['id']}/branches/main/deploy-windows/apply"
    unconfirmed(client)
    refused = client.post(url, json={"reason": "hotfix"}, headers=headers)
    assert refused.status_code == 403 and refused.get_json()["code"] == "confirm_required"
    assert started == []
    grant_fresh(client, "admin1")
    assert client.post(url, json={"reason": "hotfix"}, headers=headers).status_code == 202


def test_scheduling_through_the_api(
    admin: Client, operator: Client, project: dict[str, Any], started: list[Job]
) -> None:
    _nightly(project)
    url = f"/api/v1/projects/{project['id']}/branches/dev/deploy-windows/schedule"
    session, headers = operator
    inside = session.post(url, json={"at": "2026-12-15T22:15:00Z"}, headers=headers)
    assert inside.status_code == 200, inside.get_json()
    assert inside.get_json()["data"]["waiting"]["scheduled"]["at"] == "2026-12-15T22:15:00Z"
    outside = session.post(url, json={"at": "2026-12-16T02:00:00Z", "reason": "x"}, headers=headers)
    assert outside.status_code == 403  # outside the windows: deploys.force
    past = session.post(url, json={"at": "2026-12-15T11:00:00Z"}, headers=headers)
    assert past.status_code == 400
    client, admin_headers = admin
    forced = client.post(url, json={"at": "2026-12-16T02:00:00Z"}, headers=admin_headers)
    assert forced.status_code == 400  # a reason is needed outside the windows
    forced = client.post(url, json={"at": "2026-12-16T02:00:00Z", "reason": "Planned with the client"},
                         headers=admin_headers)  # fmt: skip
    assert forced.status_code == 200
    assert forced.get_json()["data"]["waiting"]["scheduled"]["forced"] is True
    assert session.delete(url, headers=headers).status_code == 200
    assert storage().get(deploy_windows.WAITING, "dw-dev") is None


def test_get_latest_code_waits_for_the_window_too(
    admin: Client, project: dict[str, Any], started: list[Job], clock: Clock
) -> None:
    _nightly(project)
    client, headers = admin
    refused = client.post("/api/v1/instances/dw-dev/actions/update", json={}, headers=headers)
    assert refused.status_code == 409 and refused.get_json()["code"] == "deploy_window_closed"
    assert started == []
    clock.at = NIGHT
    assert client.post("/api/v1/instances/dw-dev/actions/update", json={}, headers=headers).status_code == 202


def test_adding_and_removing_a_submodule_wait_for_the_window_too(
    maintainer: Client, project: dict[str, Any], started: list[Job], clock: Clock
) -> None:
    """A submodule added or removed changes the instance's code like Get latest code: refused while the window is
    closed (Apply now or Apply at are the ways), allowed once it is open."""
    _nightly(project)
    client, headers = maintainer
    add = ("/api/v1/instances/dw-dev/actions/add-submodule", {"url": "https://github.com/Acme/Extras"})
    remove = ("/api/v1/instances/dw-dev/actions/remove-submodule", {"path": "extras"})
    for url, body in (add, remove):
        refused = client.post(url, json=body, headers=headers)
        assert refused.status_code == 409 and refused.get_json()["code"] == "deploy_window_closed", refused.get_json()
    assert started == []
    clock.at = NIGHT
    for url, body in (add, remove):
        answer = client.post(url, json=body, headers=headers)
        assert answer.status_code == 202, answer.get_json()


def test_the_project_view_lists_what_waits_and_who_forced(
    admin: Client, project: dict[str, Any], started: list[Job]
) -> None:
    _nightly(project)
    triggers.request_update("dw-main", "push")
    client, headers = admin
    client.post(f"/api/v1/projects/{project['id']}/branches/dev/deploy-windows/apply", json={"reason": "hotfix"},
                headers=headers)  # fmt: skip
    found = client.get(f"/api/v1/projects/{project['id']}/deploy-windows", headers=headers).get_json()["data"]
    assert [w["branch"] for w in found["waiting"]] == ["main"]
    assert found["log"][0]["kind"] == "forced" and found["log"][0]["by"] == "admin1"
    assert found["server"]["timezone"] == "UTC" and found["server"]["enabled"] is True
    assert set(found["stages"]) == {"production", "staging", "development"}


def test_builds_carry_how_they_were_applied(project: dict[str, Any]) -> None:
    job = Job("dw-main", "Automatic update", "update", "system")
    job.details = {"build": "push", "deploy": {"kind": "forced", "by": "admin1", "reason": "hotfix"}}
    builds.job_started(job)
    entry = builds.history(project["id"], "main")[0]
    assert entry["deploy"] == {"kind": "forced", "by": "admin1", "reason": "hotfix"}


# ---------------------------------------------------------------- instances of other servers


class OtherServer:
    """The servers package's hooks, as far as an update goes: one instance, "far", on a server of its own."""

    def __init__(self, project_id: str) -> None:
        self.env = {"PROJECT": project_id, "GIT_BRANCH": "main", "AUTO_UPDATE": "true", "STAGE": "production"}
        self.online = True
        self.asked: list[str] = []

    def names(self) -> list[str]:
        return sorted([*store.names(), "far"])

    def remote(self, name: str) -> dict[str, Any] | None:
        return {"server": "s1", "env": self.env, "resource": {}} if name == "far" else None

    def server_of(self, name: str) -> str:
        return "s1" if name == "far" else servers.MAIN

    def reference(self, server_id: str) -> dict[str, Any]:
        return {"id": server_id, "name": server_id, "region": "", "online": self.online}

    def request_update(self, name: str, reason: str) -> None:
        self.asked.append(name)


@pytest.fixture
def far(project: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> OtherServer:
    found = OtherServer(project["id"])
    monkeypatch.setattr(servers, "provider", lambda: found)
    return found


def test_an_instance_of_another_server_is_updated_at_once_without_a_window(far: OtherServer) -> None:
    triggers.request_update("far", "push to main")
    assert far.asked == ["far"]
    far.env["AUTO_UPDATE"] = "false"
    triggers.request_update("far", "push to main")
    assert far.asked == ["far"]


def test_an_instance_of_another_server_waits_for_its_window(
    project: dict[str, Any], far: OtherServer, clock: Clock, started: list[Job]
) -> None:
    _nightly(project)
    triggers.request_update("far", "push to main")
    triggers.request_update("far", "push to main")
    assert far.asked == [] and deploy_windows.tick() == []
    found = deploy_windows.branch_state(projects.get(project["id"]) or project, "main")
    assert found["status"] == "waiting" and found["waiting"]["instance"] == "far"
    clock.at = NIGHT
    far.online = False  # its server is offline: the update goes on waiting
    assert deploy_windows.tick() == [] and storage().get(deploy_windows.WAITING, "far")
    far.online = True
    assert deploy_windows.tick() == ["far"] and far.asked == ["far"]
    assert storage().get(deploy_windows.WAITING, "far") is None and started == []


def test_an_instance_of_another_server_of_a_locked_branch_or_that_builds_nothing_is_not_updated(
    project: dict[str, Any], far: OtherServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    with monkeypatch.context() as patched:
        patched.setattr(access, "instance_lock", lambda name, closures=True: {"locked_by": "admin1"})
        triggers.request_update("far", "push to main")
    assert far.asked == []
    assert audit.latest(1, instance="far")[0]["event"] == "automatic update skipped (branch locked)"
    far.env.update(GIT_BRANCH="dev", STAGE="development")
    projects.change(project["id"], lambda p: {**p, "branches": {**p["branches"], "dev": {
        "stage": "development", "options": {"on_new_commit": "nothing"}}}})  # fmt: skip
    triggers.request_update("far", "push to dev")
    assert far.asked == []
    projects.change(project["id"], lambda p: {**p, "branches": {**p["branches"], "dev": {"stage": "development"}}})
    triggers.request_update("far", "push to dev")
    assert far.asked == ["far"]
