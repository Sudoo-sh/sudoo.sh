"""Restore to a new instance (instances/restore_copy.py, web/v1/restore_copy.py): a backup goes into a new instance of
the same branch, or of a development or staging branch of the project; the instance it comes from is never touched,
another production branch is never a target, and its own production branch only with the right to restore there.
GitHub and Docker never run: branches come from a stand-in, jobs are recorded."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from flask.testing import FlaskClient

from sudoo import projects
from sudoo.config import live, settings
from sudoo.core import jobs
from sudoo.core.jobs import Job
from sudoo.core.state import STATE
from sudoo.instances import monitor, naming, operations, restore_copy, store
from sudoo.limits import quotas
from sudoo.projects import access, branches
from sudoo.repos import github
from sudoo.storage import storage
from sudoo.web.v1.resources import instance_resource

Client = tuple[FlaskClient, dict[str, str]]
NAMES = ("rc-main", "rc-feature")
HEADS = {"main": "a" * 40, "feature": "b" * 40, "qa": "c" * 40, "old": "d" * 40, "live2": "e" * 40}


def _instance(name: str, stage: str, branch: str, project: str, **env: Any) -> None:
    folder = store.folder(name)
    (folder / "addons").mkdir(parents=True, exist_ok=True)
    (folder / "docker-compose.yml").write_text("services: {}\n")
    subprocess.run(["git", "init", "-q", str(folder / "addons")], check=True)
    store.write_env(
        name,
        {
            "ODOO_VERSION": "18.0",
            "EDITION": "community",
            "DB_NAME": name.replace("-", "_"),
            "GATEWAY_PORT": 39700 + 2 * NAMES.index(name),
            "ODOO_PORT": 39701 + 2 * NAMES.index(name),
            "GIT_BRANCH": branch,
            "AUTO_UPDATE": "true",
            "AUTO_UPGRADE": "true",
            "AUTO_PAUSE": "true",
            "DELETE_AFTER_DAYS": "30",
            "CREATED_AT": int(time.time() - 3600),
            "INSTANCE_ID": f"{name.replace('-', '')}0" * 2,
            "STAGE": stage,
            "PROJECT": project,
            **env,
        },
    )


def _backup(name: str, version: str = "18.0", hours_ago: float = 2) -> str:
    """A backup of instance `name` (its own: the manifest carries its INSTANCE_ID)."""
    env = store.read_env(name)
    when = time.time() - hours_ago * 3600
    file = f"{name}__{env['DB_NAME']}__{time.strftime('%Y%m%d-%H%M%S', time.gmtime(when))}__manual.zip"
    path = Path(settings.backups_dir) / file
    path.parent.mkdir(parents=True, exist_ok=True)
    manifest = {"version": version, "edition": "community", "instance_id": env["INSTANCE_ID"],
                "project": env["PROJECT"], "branch": env["GIT_BRANCH"]}  # fmt: skip
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("dump.sql", "-- empty\n")
        archive.writestr("manifest.json", json.dumps(manifest))
    os.utime(path, (when, when))
    return file


@pytest.fixture(autouse=True)
def clean(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(github, "heads", lambda address: (dict(HEADS), "main", None))
    yield
    for name in NAMES:
        shutil.rmtree(store.folder(name), ignore_errors=True)
        STATE.remove(name)
        monitor.STATUS.pop(name, None)
    for key in list(storage().all(projects.COLLECTION)):
        projects.remove(key)
    for key in list(branches._heads):
        branches.forget(key)
    shutil.rmtree(settings.backups_dir, ignore_errors=True)
    live.change(dict.fromkeys(live.overrides()))


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, Any, tuple[Any, ...]]]:
    """Jobs are recorded (instance, function, arguments) instead of run."""
    calls: list[tuple[str, Any, tuple[Any, ...]]] = []

    def fake_start(instance: str, action: str, kind: str, fn: Any, *args: Any, user: str = "system",
                   **_: Any) -> Job:  # fmt: skip
        calls.append((instance, fn, args))
        return Job(instance, action, kind, user)

    monkeypatch.setattr(jobs, "start", fake_start)
    monkeypatch.setattr(quotas, "claim", lambda user: None)
    return calls


def _plan(started: list[Any]) -> dict[str, Any]:
    plan: dict[str, Any] = started[-1][2][0]
    store.release_ports(plan["ports"])
    return plan


def _project() -> str:
    project = projects.create(
        repository="Acme/ERP", odoo_version="18.0", edition="community", origin="linked", user="t"
    )
    pid = project["id"]
    projects.record_branch(pid, "main", stage="production")
    projects.record_branch(pid, "qa", stage="staging")
    projects.record_branch(pid, "old", stage="development", odoo_version="17.0")
    projects.record_branch(pid, "live2", stage="production")
    return pid


def test_the_suggested_name_fits_a_panel_name() -> None:
    name = restore_copy.suggested_name("acme-erp-main", now=time.mktime((2026, 12, 7, 12, 0, 0, 0, 0, -1)))
    assert name.startswith("acme-erp") and name.endswith("-restored-261207")
    long = restore_copy.suggested_name("odootec-demos-v19-car-rent-demo")
    assert len(long) <= naming.NAME_MAX and long.startswith("odootec-restored-")  # a whole word kept


def test_the_suggested_name_is_unique_and_keeps_its_date(monkeypatch: pytest.MonkeyPatch) -> None:
    now = time.mktime((2026, 12, 7, 12, 0, 0, 0, 0, -1))
    taken = {"shop-main-restored-261207", "shop-main-restored-261207-2"}
    monkeypatch.setattr(naming, "taken", lambda name: name in taken)
    assert restore_copy.suggested_name("shop-main", now=now) == "shop-main-restored-261207-3"
    taken.add("odootec-restored-261207")
    found = restore_copy.suggested_name("odootec-demos-v19-car-rent-demo", now=now)
    assert found == "odootec-restored-261207-2"


def test_the_targets_are_its_own_branch_and_the_development_and_staging_ones(admin: Client) -> None:
    client, _ = admin
    pid = _project()
    _instance("rc-main", "production", "main", pid)
    answer = client.get("/api/v1/instances/rc-main/restore-to-new")
    assert answer.status_code == 200, answer.get_json()
    data = answer.get_json()["data"]
    assert data["available"] is True and data["branch"] == "main" and "-restored-" in data["name"]
    found = {each["name"]: each for each in data["branches"]}
    assert data["branches"][0]["name"] == "main" and found["main"]["stage"] == "production"
    assert found["feature"]["stage"] == "development" and found["qa"]["stage"] == "staging"
    assert "live2" not in found  # another production branch is never offered
    assert found["old"]["problem"] and "17.0" in found["old"]["problem"]  # another Odoo series


def test_a_backup_goes_into_a_new_instance_and_the_old_one_is_not_touched(admin: Client, started: list[Any]) -> None:
    client, headers = admin
    pid = _project()
    _instance("rc-feature", "development", "feature", pid)
    file = _backup("rc-feature")
    before = store.read_env("rc-feature")
    answer = client.post("/api/v1/instances/rc-feature/restore-to-new", json={"file": file}, headers=headers)
    assert answer.status_code == 202, answer.get_json()
    assert len(started) == 1 and started[0][1] is operations.create  # one job: the creation of the new instance
    plan = _plan(started)
    assert plan["from_backup"] == file and plan["branch"] == "feature" and plan["stage"] == "development"
    assert plan["project"] == pid and plan["name"].startswith("rc-feature-restored-")
    assert plan["install_modules"] is False and plan["version"] == "18.0" and plan["starter_data"] is None
    assert started[0][0] == plan["name"] != "rc-feature"
    assert store.read_env("rc-feature") == before

    # into a staging branch of the project, with a name of one's own
    answer = client.post(
        "/api/v1/instances/rc-feature/restore-to-new",
        json={"file": file, "branch": "qa", "name": "check the bug"},
        headers=headers,
    )
    assert answer.status_code == 202, answer.get_json()
    plan = _plan(started)
    assert plan["branch"] == "qa" and plan["stage"] == "staging" and plan["name"] == "check-the-bug"
    assert plan["from_production"] is None  # the backup, never a copy of production


def test_never_into_another_production_branch_or_another_odoo_series(admin: Client, started: list[Any]) -> None:
    client, headers = admin
    pid = _project()
    _instance("rc-feature", "development", "feature", pid)
    file = _backup("rc-feature")
    url = "/api/v1/instances/rc-feature/restore-to-new"
    refused = client.post(url, json={"file": file, "branch": "live2"}, headers=headers)
    assert refused.status_code == 400 and "production branch" in refused.get_json()["detail"]
    refused = client.post(url, json={"file": file, "branch": "old"}, headers=headers)
    assert refused.status_code == 409 and "17.0" in refused.get_json()["detail"]
    assert client.post(url, json={"file": file, "branch": "gone"}, headers=headers).status_code == 404
    assert client.post(url, json={}, headers=headers).status_code == 400  # which backup
    assert not started


def test_its_own_production_branch_needs_confirmation_and_the_right_to_restore_there(
    admin: Client, started: list[Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, headers = admin
    pid = _project()
    _instance("rc-main", "production", "main", pid)
    live.change({"max_production_instances": 0, "project_production_branches": 0})
    file = _backup("rc-main")
    url = "/api/v1/instances/rc-main/restore-to-new"
    refused = client.post(url, json={"file": file}, headers=headers)
    assert refused.status_code == 400 and "confirm_production" in refused.get_json()["detail"]
    answer = client.post(url, json={"file": file, "confirm_production": True}, headers=headers)
    assert answer.status_code == 202, answer.get_json()
    plan = _plan(started)
    assert plan["stage"] == "production" and plan["delete_after_days"] == 0 and plan["auto_pause"] is False

    # someone without the right to restore in the production branch: refused, and nothing is created
    started.clear()
    real = access.refusal

    def no_production_restore(user: Any, permission: str, project: Any, branch: Any = None, *rest: Any) -> Any:
        if permission == "instances.restore" and branch == "main" and project is not None:
            return (403, "You may not restore in the production branch.")
        return real(user, permission, project, branch, *rest)

    monkeypatch.setattr(access, "refusal", no_production_restore)
    refused = client.post(url, json={"file": file, "confirm_production": True}, headers=headers)
    assert refused.status_code == 403 and not started
    # nor are they offered it: restoring that instance at all is theirs no more
    assert client.get(url).status_code == 403


def test_the_production_limits_still_apply(admin: Client, started: list[Any]) -> None:
    client, headers = admin
    pid = _project()
    _instance("rc-main", "production", "main", pid)
    live.change({"max_production_instances": 1})
    file = _backup("rc-main")
    refused = client.post(
        "/api/v1/instances/rc-main/restore-to-new", json={"file": file, "confirm_production": True}, headers=headers
    )
    assert refused.status_code == 409 and not started


def test_switched_off_by_the_setting(admin: Client, started: list[Any]) -> None:
    client, headers = admin
    pid = _project()
    _instance("rc-feature", "development", "feature", pid)
    file = _backup("rc-feature")
    live.change({"restore_to_new_instance": False})
    data = client.get("/api/v1/instances/rc-feature/restore-to-new").get_json()["data"]
    assert data["available"] is False and "RESTORE_TO_NEW_INSTANCE" in data["reason"]
    refused = client.post("/api/v1/instances/rc-feature/restore-to-new", json={"file": file}, headers=headers)
    assert refused.status_code == 409 and not started
    assert client.get("/api/v1/session").get_json()["data"]["restore_to_new_instance"] is False


def test_it_needs_the_restore_permission(operator: Client, started: list[Any]) -> None:
    client, headers = operator  # a developer: no instances.restore
    pid = _project()
    _instance("rc-feature", "development", "feature", pid)
    file = _backup("rc-feature")
    refused = client.post("/api/v1/instances/rc-feature/restore-to-new", json={"file": file}, headers=headers)
    assert refused.status_code == 403 and not started


def test_the_new_instance_says_which_backup_it_came_from() -> None:
    pid = _project()
    source = {"file": "rc-feature__rc_feature__20261201-000000__manual.zip", "instance": "rc-feature",
              "created": 1_796_083_200.0}  # fmt: skip
    _instance("rc-main", "development", "feature", pid, **restore_copy.record(source))
    found = instance_resource("rc-main")["from_backup"]
    assert found == {"file": source["file"], "instance": "rc-feature", "taken_at": "2026-12-01T00:00:00Z"}
    _instance("rc-feature", "development", "feature", pid)
    assert instance_resource("rc-feature")["from_backup"] is None


def test_the_name_pattern_and_the_target_stages_are_settings(admin: Client, started: list[Any]) -> None:
    now = time.mktime((2026, 12, 7, 12, 0, 0, 0, 0, -1))
    live.change({"restore_to_new_name": "copy-{date}-{instance}", "restore_to_new_date_format": "%Y-%m-%d"})
    assert restore_copy.suggested_name("shop", now=now) == "copy-2026-12-07-shop"
    live.change({"restore_to_new_name": "{instance}-restored"})
    assert restore_copy.suggested_name("shop", now=now) == "shop-restored"
    for wrong in ({"restore_to_new_name": "Bad Name"}, {"restore_to_new_date_format": "%s"},
                  {"restore_to_new_stages": "qa"}):  # fmt: skip
        with pytest.raises(Exception):  # noqa: B017 - pydantic's validation error
            live.change(wrong)
    client, headers = admin
    pid = _project()
    _instance("rc-feature", "development", "feature", pid)
    file = _backup("rc-feature")
    url = "/api/v1/instances/rc-feature/restore-to-new"
    live.change({"restore_to_new_stages": "development"})  # staging branches no more
    names = {each["name"] for each in client.get(url).get_json()["data"]["branches"]}
    assert "qa" not in names and "feature" in names
    assert client.post(url, json={"file": file, "branch": "qa"}, headers=headers).status_code == 400
    live.change({"restore_to_new_stages": "development,staging,production"})  # production branches too
    names = {each["name"] for each in client.get(url).get_json()["data"]["branches"]}
    assert {"main", "live2", "qa"} <= names
    live.change({"max_production_instances": 0, "project_production_branches": 0})
    refused = client.post(url, json={"file": file, "branch": "live2"}, headers=headers)
    assert refused.status_code == 400 and "confirm_production" in refused.get_json()["detail"]  # the guard stays
    answer = client.post(url, json={"file": file, "branch": "live2", "confirm_production": True}, headers=headers)
    assert answer.status_code == 202, answer.get_json()
    assert _plan(started)["stage"] == "production"
