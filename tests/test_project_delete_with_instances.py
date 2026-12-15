"""Deleting a project together with its instances (PROJECT_DELETE_WITH_INSTANCES, projects/deletion.py, DELETE
/api/v1/projects/<id> with "with_instances"): off refuses as before; on, only the roles the setting names, after the
project's name, production confirmed, "Confirm it's you" and (without a second factor) an e-mailed code. The job
deletes the instances one by one and stops, keeping the project, at the first that fails. No Docker runs: the instance
deletion is a stand-in that removes the folder (or fails for one name)."""

from __future__ import annotations

import json
import shutil
import time
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient
from tests.credential_helpers import enrol_totp, grant_fresh, unconfirmed

from conftest import sign_in
from sudoo import accounts, projects
from sudoo.auth import codes, email_code
from sudoo.config import live
from sudoo.core import audit, jobs
from sudoo.core.jobs import Job, JobError
from sudoo.core.state import STATE
from sudoo.instances import operations, store
from sudoo.projects import access, deletion
from sudoo.storage import storage

Client = tuple[FlaskClient, dict[str, str]]
NAMES = ("pdw-prod", "pdw-dev", "pdw-stage")
PASSWORD = "lichen-harbour-quartz-61"


def _instance(name: str, stage: str, project_id: str, branch: str = "main") -> None:
    folder = store.folder(name)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "docker-compose.yml").write_text("services: {}\n")
    store.write_env(
        name,
        {
            "ODOO_VERSION": "18.0",
            "EDITION": "community",
            "DB_NAME": name.replace("-", "_"),
            "GIT_BRANCH": branch,
            "STAGE": stage,
            "PROJECT": project_id,
            "CREATED_AT": int(time.time()),
        },
    )


@pytest.fixture(autouse=True)
def clean(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(deletion, "POLL_SECONDS", 0.02)
    accounts.THROTTLE.clear()
    yield
    for name in NAMES:
        shutil.rmtree(store.folder(name), ignore_errors=True)
        STATE.remove(name)
    for key in list(storage().all(projects.COLLECTION)):
        projects.remove(key)
    live.change(dict.fromkeys(live.overrides()))
    accounts.THROTTLE.clear()
    codes.clear()


@pytest.fixture
def deleted(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The instance deletion as a stand-in: it removes the folder, or fails for an instance whose .env says FAIL."""
    calls: list[str] = []

    def fake_delete(job: Job, name: str, *_: Any) -> None:
        calls.append(name)
        if store.read_env(name).get("FAIL"):
            raise JobError("The backup taken before the deletion failed.")
        shutil.rmtree(store.folder(name))

    monkeypatch.setattr(operations, "delete", fake_delete)
    return calls


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    mails: list[tuple[str, str]] = []
    monkeypatch.setattr(email_code, "mailer", lambda: SimpleNamespace(ready=True))
    monkeypatch.setattr(
        email_code, "send_code", lambda address, name, code, origin, template: mails.append((address, code))
    )
    return mails


def _person(app: Flask, role: str) -> tuple[str, FlaskClient, dict[str, str]]:
    name = f"pdw{time.time_ns() % 10**10}"
    accounts.create(name, role, PASSWORD, email=f"{name}@example.com")
    accounts.update(name, must_change_password=False)
    client, headers = sign_in(app, name, PASSWORD)
    return name, client, headers


def _verified(app: Flask, role: str = "admin") -> Client:
    """A person with an authenticator app, confirmed in this session."""
    name, client, headers = _person(app, role)
    enrol_totp(name)
    grant_fresh(client, name)
    return client, headers


def _project(*stages: str) -> dict[str, Any]:
    project = projects.create(
        repository="Acme/PDW", odoo_version="18.0", edition="community", origin="linked", user="t"
    )
    for name, stage in zip(NAMES, stages, strict=False):
        _instance(name, stage, project["id"])
    return project


def _body(project: dict[str, Any], **more: Any) -> dict[str, Any]:
    return {"with_instances": True, "confirm": project["name"], **more}


def _finished(answer: Any) -> Job:
    assert answer.status_code == 202, answer.get_json()
    job = jobs.find(answer.get_json()["data"]["id"])
    assert job is not None
    deadline = time.time() + 20
    while job.finished is None and time.time() < deadline:
        time.sleep(0.02)
    assert job.finished is not None
    return job


def _on(role: str = "admins") -> None:
    live.change({"project_delete_with_instances": True, "project_delete_with_instances_role": role})


def test_off_refuses_a_project_with_instances_as_before(app: Flask, deleted: list[str]) -> None:
    client, headers = _verified(app)
    project = _project("development")
    url = f"/api/v1/projects/{project['id']}"
    plain = client.delete(url, json={"confirm": project["id"]}, headers=headers)
    assert plain.status_code == 409 and "Delete them first" in plain.get_json()["detail"]
    answer = client.delete(url, json=_body(project), headers=headers)
    assert answer.status_code == 409 and "PROJECT_DELETE_WITH_INSTANCES" in answer.get_json()["detail"]
    assert projects.get(project["id"]) is not None and store.exists("pdw-prod")
    assert deleted == []
    plan = client.get(f"{url}/deletion", headers=headers).get_json()["data"]
    assert plan["with_instances"] == {
        "enabled": False,
        "allowed": False,
        "role": "admins",
        "refusal": answer.get_json()["detail"],
    }


def test_on_an_admin_who_confirmed_deletes_every_instance_then_the_project(app: Flask, deleted: list[str]) -> None:
    _on()
    client, headers = _verified(app)
    project = _project("production", "development", "staging")
    url = f"/api/v1/projects/{project['id']}"
    plan = client.get(f"{url}/deletion", headers=headers).get_json()["data"]
    assert [(row["name"], row["production"]) for row in plan["instances"]] == [
        ("pdw-dev", False),
        ("pdw-prod", True),
        ("pdw-stage", False),
    ]
    assert plan["with_instances"]["allowed"] and plan["backups"] == "deletion" and plan["email_code"] is False
    assert client.delete(url, json=_body(project, confirm="wrong"), headers=headers).status_code == 400
    missing = client.delete(url, json=_body(project), headers=headers)  # production not confirmed (typing is on)
    assert missing.status_code == 400 and "pdw-prod" in missing.get_json()["detail"]
    job = _finished(client.delete(url, json=_body(project, confirm_stage="production"), headers=headers))
    assert job.status == "success", job.log
    assert deleted == ["pdw-dev", "pdw-prod", "pdw-stage"]
    assert projects.get(project["id"]) is None
    events = json.dumps(audit.latest(40), default=str)
    assert "project deletion with its instances requested" in events
    assert events.count("instance deleted with its project") >= 3
    assert "project deleted" in events


def test_a_maintainer_or_an_admin_below_the_setting_is_refused(app: Flask, deleted: list[str]) -> None:
    _on()
    project = _project("development")
    url = f"/api/v1/projects/{project['id']}"
    client, headers = _verified(app, "maintainer")  # has projects.manage, is not an administrator
    answer = client.delete(url, json=_body(project), headers=headers)
    assert answer.status_code == 403 and "administrators" in answer.get_json()["detail"]
    _on("super_admins")
    client, headers = _verified(app, "admin")
    answer = client.delete(url, json=_body(project), headers=headers)
    assert answer.status_code == 403 and "super admins" in answer.get_json()["detail"]
    assert deleted == [] and projects.get(project["id"]) is not None


def test_without_confirm_its_you_nothing_is_deleted(app: Flask, deleted: list[str]) -> None:
    _on()
    client, headers = _verified(app)
    unconfirmed(client)
    project = _project("development")
    answer = client.delete(f"/api/v1/projects/{project['id']}", json=_body(project), headers=headers)
    assert answer.status_code == 403 and answer.get_json()["code"] == "confirm_required"
    assert deleted == [] and projects.get(project["id"]) is not None


def test_an_account_without_a_second_factor_also_types_an_emailed_code(
    app: Flask, deleted: list[str], sent: list[tuple[str, str]]
) -> None:
    _on()
    name, client, headers = _person(app, "admin")  # confirmed by its password at sign-in, no second factor
    project = _project("development")
    url = f"/api/v1/projects/{project['id']}"
    assert client.get(f"{url}/deletion", headers=headers).get_json()["data"]["email_code"] is True
    refused = client.delete(url, json=_body(project), headers=headers)
    assert refused.status_code == 403 and refused.get_json()["code"] == "email_code_required"
    asked = client.post(f"{url}/deletion/code", json={}, headers=headers)
    assert asked.status_code == 200 and asked.get_json()["data"]["sent_to"].endswith("@example.com")
    assert sent and sent[-1][0] == f"{name}@example.com"
    wrong = "000000" if sent[-1][1] != "000000" else "111111"
    assert client.delete(url, json=_body(project, email_code=wrong), headers=headers).status_code == 400
    assert deleted == [] and projects.get(project["id"]) is not None
    asked_again = client.post(f"{url}/deletion/code", json={}, headers=headers)
    assert asked_again.status_code == 429  # one code a minute; the wrong try above did not use it up
    job = _finished(client.delete(url, json=_body(project, email_code=sent[-1][1]), headers=headers))
    assert job.status == "success" and projects.get(project["id"]) is None


def test_a_failing_instance_stops_the_deletion_and_keeps_the_project(app: Flask, deleted: list[str]) -> None:
    _on()
    client, headers = _verified(app)
    project = _project("development", "development", "development")
    store.write_env("pdw-prod", {**store.read_env("pdw-prod"), "FAIL": "1"})  # sorted: pdw-dev, pdw-prod, pdw-stage
    job = _finished(client.delete(f"/api/v1/projects/{project['id']}", json=_body(project), headers=headers))
    assert job.status == "failed"
    assert deleted == ["pdw-dev", "pdw-prod"]  # stopped at the failing one: pdw-stage was never tried
    assert projects.get(project["id"]) is not None
    assert store.exists("pdw-prod") and store.exists("pdw-stage") and not store.exists("pdw-dev")
    assert "pdw-prod could not be deleted" in (job.hint or "") and "is kept" in (job.hint or "")
    assert "project deletion stopped" in json.dumps(audit.latest(20), default=str)


def test_a_busy_instance_keeps_the_deletion_from_starting(
    app: Flask, deleted: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _on()
    client, headers = _verified(app)
    project = _project("development")
    monkeypatch.setattr(jobs, "unfinished", lambda name: name == "pdw-prod")
    answer = client.delete(f"/api/v1/projects/{project['id']}", json=_body(project), headers=headers)
    assert answer.status_code == 409 and "pdw-prod is busy" in answer.get_json()["detail"]
    assert deleted == []


def test_the_plan_names_only_the_instances_the_caller_may_see(app: Flask, deleted: list[str]) -> None:
    _on()
    client, headers = _verified(app)
    project = projects.create(repository="Acme/PDW", odoo_version="18.0", edition="community", origin="linked",
                              user="t")  # fmt: skip
    _instance("pdw-prod", "production", project["id"])
    _instance("pdw-dev", "development", project["id"], branch="dev")
    restricted = {"branches": {"main": {"restricted": True, "grants": [{"type": "user", "id": "admin1",
                                                                         "level": "admin"}]}}}  # fmt: skip
    projects.change(project["id"], lambda p: {**p, "access": restricted})
    access.forget_restrictions()
    try:
        url = f"/api/v1/projects/{project['id']}"
        plan = client.get(f"{url}/deletion", headers=headers).get_json()["data"]
        assert [row["name"] for row in plan["instances"]] == ["pdw-dev"]
        assert "pdw-prod" not in json.dumps(plan)
        assert plan["with_instances"]["allowed"] is False
        answer = client.delete(url, json=_body(project, confirm_stage="production"), headers=headers)
        assert answer.status_code == 403 and "pdw-prod" not in json.dumps(answer.get_json())
        assert deleted == [] and projects.get(project["id"]) is not None
    finally:
        projects.change(project["id"], lambda p: {**p, "access": {}})
        access.forget_restrictions()
