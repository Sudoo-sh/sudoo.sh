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
