"""Automatic Odoo updates (instances/odoo_updates.py): the server's modes and each project's choice; updates run only
inside the default maintenance window, one instance at a time with production last, never during a job, planned
maintenance or a project move, nor on a locked branch; the update backs up first and puts the previous Odoo back when
Odoo does not answer; who may change a project's choice (people who manage it, clients given the right); what the
instance's notice says."""

from __future__ import annotations

import shutil
import threading
import time
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from flask import Flask

from conftest import sign_in
from sudoo import accounts, projects
from sudoo.config import live, settings
from sudoo.core import jobs
from sudoo.core.state import STATE
from sudoo.instances import odoo_updates, store
from sudoo.projects import access, clients
from sudoo.projects import move as project_move
from sudoo.storage import storage

NAMES = ("au-prod", "au-stage", "au-dev", "au-loose")
PASSWORD = "harbour-violet-meadow-{}"
FAIL: set[str] = set()


def _instance(name: str, project_id: str | None, branch: str, stage: str) -> None:
    folder = store.folder(name)
    (folder / "addons").mkdir(parents=True, exist_ok=True)
    (folder / "docker-compose.yml").write_text("services: {}\n")
    store.write_env(name, {"ODOO_VERSION": "18.0", "EDITION": "community", "DB_NAME": name.replace("-", "_"),
                           "GATEWAY_PORT": 39900 + 2 * NAMES.index(name), "ODOO_PORT": 39901 + 2 * NAMES.index(name),
                           "GIT_BRANCH": branch, "CREATED_AT": int(time.time() - 3600), "STAGE": stage,
                           "PROJECT": project_id or ""})  # fmt: skip


def _account(name: str, role: str) -> None:
    if accounts.get(name) is None:
        accounts.create(name, role, PASSWORD.format(name), first_name=name, email=f"{name}@example.com")
        if role == "client":
            accounts.update(name, sign_in_methods=["password", "email_code"])


@pytest.fixture(autouse=True)
def server_defaults() -> Iterator[None]:
    live.change({"timezone": "UTC", "maintenance_default_window": "00:00-00:00", "maintenance_default_days": None})
    FAIL.clear()
    yield
    live.change({
        "timezone": None, "maintenance_default_window": None, "maintenance_default_days": None,
        "odoo_auto_update": None, "odoo_auto_update_production": None, "project_odoo_auto_update": None,
    })  # fmt: skip
    for name in NAMES:
        STATE.update(name, odoo_update_failed=None, switched_off=False)


@pytest.fixture
def project() -> Iterator[str]:
    """A project with production, staging and development instances (client au-client), and a loose instance."""
    found = projects.create(repository="Acme/AutoUpdate", odoo_version="18.0", edition="community", origin="linked",
                            user="t")  # fmt: skip
    _instance("au-prod", found["id"], "main", "production")
    _instance("au-stage", found["id"], "staging", "staging")
    _instance("au-dev", found["id"], "dev", "development")
    _instance("au-loose", None, "", "development")
    _account("au-client", "client")
    clients.add_client(found["id"], "au-client", "admin1")
    access.forget_restrictions()
    yield str(found["id"])
    for name in NAMES:
        shutil.rmtree(store.folder(name), ignore_errors=True)
    for key, doc in list(storage().all(project_move.COLLECTION).items()):
        if doc.get("project") == found["id"]:
            storage().delete(project_move.COLLECTION, key)
    projects.remove(found["id"])
    access.forget_restrictions()


def _choose(project_id: str, choice: str | None) -> None:
    projects.change(project_id, lambda p: {**p, "options": {**(p.get("options") or {}), "odoo_auto_update": choice}})


@pytest.fixture
def updated(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Every instance has a newer Odoo waiting; the update job records the instance (one in FAIL fails)."""
    done: list[str] = []

    def update(job: jobs.Job, name: str, automatic: bool = False) -> None:
        job.step("Backing up first")
        done.append(name)
        if name in FAIL:
            raise jobs.JobError("Odoo did not answer after it was started")

    monkeypatch.setattr(odoo_updates, "update", update)
    monkeypatch.setattr("sudoo.instances.integrity.newer_odoo_image", lambda name: True)
    monkeypatch.setattr(odoo_updates, "newer_ref", lambda name: "odoo:18.0@sha256:" + "b" * 64)
    return done


# ---------------------------------------------------------------- the modes and the project's choice


@pytest.mark.parametrize(
    ("mode", "choice", "production_too", "expected"),
    [
        ("off", "on", False, {"production": False, "staging": False, "development": False}),
        ("automatic", "off", False, {"production": True, "staging": True, "development": True}),
        ("per_project", "server", False, {"production": False, "staging": True, "development": True}),
        ("per_project", "server", True, {"production": True, "staging": True, "development": True}),
        ("per_project", "on", False, {"production": True, "staging": True, "development": True}),
        ("per_project", "off", True, {"production": False, "staging": False, "development": False}),
    ],
)
def test_modes_and_the_projects_choice(
    project: str, mode: str, choice: str, production_too: bool, expected: dict[str, bool]
) -> None:
    live.change({"odoo_auto_update": mode, "odoo_auto_update_production": production_too})
    _choose(project, choice)
    found = projects.get(project)
    assert {stage: odoo_updates.decision(stage, found)["automatic"] for stage in expected} == expected


def test_the_default_is_per_project_development_and_staging_only(project: str) -> None:
    assert settings.odoo_auto_update == "per_project" and settings.odoo_auto_update_production is False
    assert settings.project_odoo_auto_update == "server"
    assert odoo_updates.project_choice(projects.get(project)) == "server"
    assert odoo_updates.decision_of("au-dev") == {"automatic": True, "reason": "server_default"}
    assert odoo_updates.decision_of("au-stage")["automatic"] is True
    assert odoo_updates.decision_of("au-prod") == {"automatic": False, "reason": "server_default"}
    assert odoo_updates.decision_of("au-loose")["automatic"] is True  # outside every project: follows the server
    live.change({"project_odoo_auto_update": "off"})  # what new projects (and projects without a choice) get
    assert odoo_updates.decision_of("au-dev") == {"automatic": False, "reason": "project_off"}


# ---------------------------------------------------------------- when


def test_updates_run_only_inside_the_maintenance_window(project: str, updated: list[str]) -> None:
    now = time.time()
    hour = datetime.fromtimestamp(now, settings.zone)
    outside = (hour + timedelta(hours=3)).strftime("%H:00")
    until = (hour + timedelta(hours=4)).strftime("%H:00")
    live.change({"maintenance_default_window": f"{outside}-{until}"})
    assert odoo_updates.window_open(now) is None
    assert odoo_updates.run_pass(now) == []
    assert updated == []
    nxt = odoo_updates.next_window(now)
    assert nxt is not None and nxt > now and datetime.fromtimestamp(nxt, settings.zone).strftime("%H:%M") == outside
    inside = (hour - timedelta(minutes=30)).strftime("%H:%M")
    live.change({"maintenance_default_window": f"{inside}-{until}"})
    assert odoo_updates.window_open(now) is not None
    assert [name for name, what in odoo_updates.run_pass(now) if what == "done"] == ["au-dev", "au-loose", "au-stage"]


def test_a_day_without_a_window_runs_nothing(project: str, updated: list[str]) -> None:
    today = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")[datetime.now(settings.zone).weekday()]
    others = ",".join(d for d in ("mon", "tue", "wed", "thu", "fri", "sat", "sun") if d != today)
    live.change({"maintenance_default_window": "00:00-23:59", "maintenance_default_days": others})
    assert odoo_updates.run_pass() == [] and updated == []


def test_one_at_a_time_production_last_and_not_after_a_failure(project: str, updated: list[str]) -> None:
    live.change({"odoo_auto_update": "automatic"})
    assert odoo_updates.due() == ["au-dev", "au-loose", "au-stage", "au-prod"]
    FAIL.add("au-stage")
    results = dict(odoo_updates.run_pass())
    assert updated == ["au-dev", "au-loose", "au-stage"]
    assert results["au-stage"] == "failed"
    assert results["au-prod"].startswith("skipped") and "failed" in results["au-prod"]


def test_off_updates_nothing(project: str, updated: list[str]) -> None:
    live.change({"odoo_auto_update": "off"})
    assert odoo_updates.due() == [] and odoo_updates.run_pass() == [] and updated == []


def test_a_project_that_turned_it_off_is_left_alone(project: str, updated: list[str]) -> None:
    _choose(project, "off")
    assert odoo_updates.due() == ["au-loose"]
    odoo_updates.run_pass()
    assert updated == ["au-loose"]


# ---------------------------------------------------------------- never during a job, maintenance or a move


def test_never_while_a_job_runs_on_the_instance(project: str, updated: list[str]) -> None:
    release = threading.Event()
    job = jobs.start("au-dev", "Back up", "backup", lambda job: release.wait(10))
    try:
        assert odoo_updates.blocker("au-dev") == "A job runs on it."
        results = dict(odoo_updates.run_pass())
        assert results["au-dev"] == "skipped: A job runs on it."
        assert "au-dev" not in updated and "au-stage" in updated
    finally:
        release.set()
        while job.finished is None:
            time.sleep(0.05)


def test_never_during_a_project_move(project: str, updated: list[str]) -> None:
    storage().put(project_move.COLLECTION, "au-move", {"id": "au-move", "project": project, "state": "planned"})
    assert odoo_updates.blocker("au-prod") == "Its project is being moved."
    odoo_updates.run_pass()
    assert updated == ["au-loose"]  # the project's instances wait; the loose one is not in it
    storage().put(project_move.COLLECTION, "au-move", {"id": "au-move", "project": project, "state": "running"})
    assert odoo_updates.blocker("au-dev") == "Its project is being moved."
    storage().put(project_move.COLLECTION, "au-move", {"id": "au-move", "project": project, "state": "done"})
    assert odoo_updates.blocker("au-dev") is None


def test_never_during_planned_maintenance_on_it(
    project: str, updated: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo import maintenance

    monkeypatch.setattr(maintenance, "running_on", lambda name: name == "au-stage")
    odoo_updates.run_pass()
    assert "au-stage" not in updated and "au-dev" in updated


def test_never_on_a_branch_its_client_closed_nor_when_switched_off(project: str, updated: list[str]) -> None:
    clients.set_switch(project, "dev", "closed", "au-client")
    STATE.update("au-stage", switched_off=True)
    try:
        assert odoo_updates.blocker("au-dev") == "Its branch is locked or closed by its client."
        assert odoo_updates.blocker("au-stage") == "It is switched off."
        odoo_updates.run_pass()
        assert updated == ["au-loose"]
    finally:
        clients.set_switch(project, "dev", "open", "au-client")


def test_an_update_that_was_undone_is_not_tried_again_by_itself(project: str, updated: list[str]) -> None:
    STATE.update("au-dev", odoo_update_failed={"at": time.time(), "message": "x", "rolled_back": True,
                                               "to": "odoo:18.0@sha256:" + "b" * 64})  # fmt: skip
    assert "only a person" in (odoo_updates.blocker("au-dev") or "")
    found = odoo_updates.resource("au-dev", True)
    assert found["automatic"] is False and found["reason"] == "undone_before" and found["failure"]["rolled_back"]
    odoo_updates.run_pass()
    assert "au-dev" not in updated
    STATE.update(
        "au-dev",
        odoo_update_failed={
            "at": time.time(),
            "message": "x",
            "rolled_back": True,
            "to": "odoo:18.0@sha256:" + "a" * 64,
        },
    )  # an even newer Odoo: tried
    assert odoo_updates.blocker("au-dev") is None


# ---------------------------------------------------------------- the update: backup first, rollback


@pytest.fixture
def steps(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    from sudoo.instances import backups, integrity, operations

    done: list[str] = []
    refs = {"ODOO_IMAGE_REF": "odoo:18.0@sha256:" + "a" * 64, "DB_IMAGE_REF": "postgres:16@sha256:" + "c" * 64}
    monkeypatch.setattr(odoo_updates, "_refs", lambda name: dict(refs))
    monkeypatch.setattr(odoo_updates, "newer_ref", lambda name: "odoo:18.0@sha256:" + "b" * 64)
    monkeypatch.setattr(operations, "_paused", lambda name: False)
    monkeypatch.setattr(backups, "create", lambda job, name, kind: done.append(f"backup {kind}") or [Path("b.zip")])
    monkeypatch.setattr(operations, "update_images", lambda job, name: done.append("update"))

    def ready(job: jobs.Job, name: str, strict: bool = False) -> None:
        done.append("check")
        if name in FAIL:
            raise jobs.JobError("Odoo did not answer after it was started")

    monkeypatch.setattr(operations, "_wait_until_ready", ready)
    monkeypatch.setattr(integrity, "put_back_images", lambda job, name, before: done.append(f"put back {before}"))
    monkeypatch.setattr(operations, "_start_odoo", lambda job, name, restart=False, strict=False: done.append("start"))
    return done


def _run(name: str, automatic: bool) -> jobs.Job:
    job = jobs.start(name, odoo_updates.AUTO_TITLE if automatic else odoo_updates.TITLE, "update",
                     odoo_updates.update, name, automatic)  # fmt: skip
    while job.finished is None:
        time.sleep(0.05)
    return job


def test_the_update_backs_up_first_and_checks_odoo(project: str, steps: list[str]) -> None:
    job = _run("au-dev", True)
    assert job.status == "success"
    assert steps == ["backup before-update", "update", "check"]
    assert STATE.get("au-dev").get("odoo_update_failed") is None


def test_a_failed_check_puts_the_previous_odoo_back(project: str, steps: list[str]) -> None:
    FAIL.add("au-prod")
    job = _run("au-prod", False)
    assert job.status == "failed"
    assert steps[:3] == ["backup before-update", "update", "check"]
    assert steps[3].startswith("put back") and "a" * 64 in steps[3] and "c" * 64 in steps[3] and steps[4] == "start"
    failed = STATE.get("au-prod").get("odoo_update_failed") or {}
    assert failed["rolled_back"] is True and failed["to"].endswith("b" * 64)
    assert "previous Odoo was put back" in failed["message"]
    for word in ("image", "docker", "container", "pull"):
        assert word not in failed["message"].lower()
    found = odoo_updates.resource("au-prod", True)
    assert found["failure"] and found["failure"]["rolled_back"] is True


# ---------------------------------------------------------------- who may choose, and what the pages show


def test_people_who_manage_the_project_choose_others_do_not(
    app: Flask, project: str, admin: tuple[Any, dict[str, str]], operator: tuple[Any, dict[str, str]]
) -> None:
    web, headers = admin
    answer = web.patch(f"/api/v1/projects/{project}", json={"options": {"odoo_auto_update": "on"}}, headers=headers)
    assert answer.status_code == 200, answer.get_json()
    found = answer.get_json()["data"]
    assert found["options"]["odoo_auto_update"] == "on"
    assert found["odoo_updates"] == {"choice": "on", "server_mode": "per_project", "production_follows_server": False,
                                     "applies": {"production": True, "staging": True, "development": True}}  # fmt: skip
    bad = web.patch(f"/api/v1/projects/{project}", json={"options": {"odoo_auto_update": "always"}}, headers=headers)
    assert bad.status_code == 400
    other, other_headers = operator
    refused = other.patch(f"/api/v1/projects/{project}", json={"options": {"odoo_auto_update": "off"}},
                          headers=other_headers)  # fmt: skip
    assert refused.status_code in (403, 404)
    assert odoo_updates.project_choice(projects.get(project)) == "on"


def test_a_client_chooses_only_when_given_the_right(app: Flask, project: str, passwords: dict[str, str]) -> None:
    web, headers = sign_in(app, "au-client", PASSWORD.format("au-client"))
    seen = web.get(f"/api/v1/client/projects/{project}").get_json()["data"]
    assert seen["given"]["updates"] is False and seen["odoo_updates"]["choice"] == "server"
    url = f"/api/v1/client/projects/{project}/odoo-updates"
    assert web.put(url, json={"choice": "off"}, headers=headers).status_code == 403
    assert odoo_updates.project_choice(projects.get(project)) == "server"
    clients.add_client(project, "au-client", "admin1", updates=True)
    assert web.put(url, json={"choice": "never"}, headers=headers).status_code == 400
    answer = web.put(url, json={"choice": "off"}, headers=headers)
    assert answer.status_code == 200, answer.get_json()
    assert answer.get_json()["data"]["odoo_updates"]["applies"] == {
        "production": False, "staging": False, "development": False}  # fmt: skip
    assert odoo_updates.project_choice(projects.get(project)) == "off"
    assert web.get(f"/api/v1/client/projects/{project}").get_json()["data"]["given"]["updates"] is True


def test_staff_give_a_client_the_right(app: Flask, project: str, admin: tuple[Any, dict[str, str]],
                                       monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    from sudoo.web.v1 import clients as client_routes

    monkeypatch.setattr(client_routes, "_gate", lambda project_id: None)  # the plan check (test_client_portal.py)
    web, headers = admin
    answer = web.patch(f"/api/v1/projects/{project}/clients/au-client", json={"updates": True}, headers=headers)
    assert answer.status_code == 200, answer.get_json()
    assert clients.may_choose_updates(projects.get(project), "au-client") is True
    listed = web.get(f"/api/v1/projects/{project}/clients").get_json()["data"]["clients"]
    assert [c["updates"] for c in listed if c["name"] == "au-client"] == [True]


def test_the_notice_says_when_odoo_is_updated(project: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(odoo_updates, "newer_ref", lambda name: None)
    live.change({"maintenance_default_window": "02:00-04:00"})
    found = odoo_updates.resource("au-dev", True)
    assert found["automatic"] is True and found["reason"] == "server_default"
    assert found["next_window"] and found["next_window"].endswith("T02:00:00Z")
    prod = odoo_updates.resource("au-prod", True)
    assert prod == {"automatic": False, "reason": "server_default", "next_window": None, "failure": None}
    assert odoo_updates.resource("au-dev", False)["next_window"] is None  # nothing newer: nothing to announce
    live.change({"odoo_auto_update": "off"})
    assert odoo_updates.resource("au-dev", True)["reason"] == "server_off"


def test_the_instance_page_wording_has_no_container_words() -> None:
    root = Path(__file__).resolve().parent.parent
    text = (root / "web" / "src" / "i18n" / "odoo-updates.ts").read_text()
    assert "A newer Odoo ${version} is available on this server." in text
    assert "Odoo will be updated in the next maintenance window (${when})." in text
    assert '"Update now"' in text and 'update: "Update Odoo"' in text
    from sudoo.web.v1 import instances as instance_routes

    assert instance_routes.ACTIONS["update-images"][0] == "Update Odoo"
    for word in ("image", "docker", "container", "pull"):
        assert word not in odoo_updates.AUTO_TITLE.lower() and word not in odoo_updates.TITLE.lower()


def test_only_projects_that_run_odoo_have_them(
    app: Flask, project: str, admin: tuple[Any, dict[str, str]], passwords: dict[str, str]
) -> None:
    web, headers = admin
    other = projects.create_plain(name="Books", odoo_version="", edition="", framework="frappe", user="admin1")["id"]
    empty = projects.create_plain(name="Nothing yet", odoo_version="18.0", user="admin1")["id"]
    clients.add_client(other, "au-client", "admin1", updates=True)
    client, client_headers = sign_in(app, "au-client", PASSWORD.format("au-client"))
    try:
        listed = {one["id"]: one for one in web.get("/api/v1/projects").get_json()["data"]}
        shown = {i: web.get(f"/api/v1/projects/{i}").get_json()["data"] for i in (project, other, empty)}
        for answer in (listed, shown):
            assert answer[other]["odoo_updates"] is None
            assert answer[project]["odoo_updates"]["choice"] == answer[empty]["odoo_updates"]["choice"] == "server"
        assert client.get(f"/api/v1/client/projects/{other}").get_json()["data"]["odoo_updates"] is None
        refused = [
            web.patch(f"/api/v1/projects/{other}", json={"options": {"odoo_auto_update": "on"}}, headers=headers),
            client.put(f"/api/v1/client/projects/{other}/odoo-updates", json={"choice": "on"}, headers=client_headers),
        ]
        assert [(one.status_code, one.get_json()["detail"]) for one in refused] == [
            (409, "This project's instances do not run Odoo.")
        ] * 2
        assert odoo_updates.project_choice(projects.get(other)) == "server"
    finally:
        for one in (other, empty):
            projects.remove(one)
