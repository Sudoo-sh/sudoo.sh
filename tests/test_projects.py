"""Projects (projects/): one GitHub repository each; branches with stages; existing instances adopted; staging from
production. GitHub and Docker never run: branches come from a stand-in for `git ls-remote`, jobs are recorded."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import shutil
import subprocess
import time
from collections.abc import Iterator
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient
from tests.credential_helpers import ADMIN_PASSWORD, authorized

from conftest import sign_in
from sudoo import accounts, projects, triggers
from sudoo.config import Settings, live, settings
from sudoo.core import jobs
from sudoo.core.jobs import Job, JobError
from sudoo.core.state import STATE
from sudoo.instances import backups, monitor, naming, operations, store
from sudoo.limits import quotas
from sudoo.projects import access, adopt, automation, branches, production_switch, staging
from sudoo.repos import github
from sudoo.storage import storage

Client = tuple[FlaskClient, dict[str, str]]
NAMES = ("erp-main", "erp-dev", "erp-old", "shop-main", "plain-one", "erp-stage")
HEADS: dict[str, dict[str, str]] = {}  # repository address -> {branch: sha}


def _instance(name: str, stage: str | None, repo: str | None, branch: str = "main", **env: Any) -> None:
    """An instance; `repo` "Owner/Repo" gives its add-ons folder that GitHub remote, None makes it plain Odoo."""
    folder = store.folder(name)
    (folder / "addons").mkdir(parents=True, exist_ok=True)
    (folder / "docker-compose.yml").write_text("services: {}\n")
    subprocess.run(["git", "init", "-q", str(folder / "addons")], check=True)
    if repo:
        subprocess.run(
            ["git", "-C", str(folder / "addons"), "config", "remote.origin.url", f"https://github.com/{repo}"],
            check=True,
        )
    store.write_env(
        name,
        {
            "ODOO_VERSION": "18.0",
            "EDITION": "community",
            "DB_NAME": name.replace("-", "_"),
            "GATEWAY_PORT": 39500 + 2 * NAMES.index(name),
            "ODOO_PORT": 39501 + 2 * NAMES.index(name),
            "GIT_BRANCH": branch if repo else "",
            "AUTO_UPDATE": "true",
            "AUTO_UPGRADE": "true",
            "AUTO_PAUSE": "true",
            "DELETE_AFTER_DAYS": "30",
            "CREATED_AT": int(time.time() - 3600),
            **({"STAGE": stage} if stage else {}),
            **({} if repo else {"SOURCE": "plain"}),
            **env,
        },
    )


@pytest.fixture(autouse=True)
def clean(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    HEADS.clear()
    monkeypatch.setattr(
        github,
        "heads",
        lambda address: (dict(HEADS[address]), "main", None) if address in HEADS else ({}, None, "not found"),
    )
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
    # a production branch switch asks GitHub first (production_switch.branch_refusal): the branch is there
    monkeypatch.setattr(production_switch.preflight, "check", lambda address, branch, home=None: [])
    monkeypatch.setattr(production_switch, "foreign_modules", lambda address, branch, series: [])
    return calls


def _plan(started: list[Any]) -> dict[str, Any]:
    plan: dict[str, Any] = started[-1][2][0]
    store.release_ports(plan["ports"])
    return plan


@pytest.fixture(scope="module")
def viewer(app: Flask) -> Client:
    accounts.create("projview", "viewer", "maple-orbit-quarry-58")
    return sign_in(app, "projview", "maple-orbit-quarry-58")


@pytest.fixture(scope="module")
def developer(app: Flask) -> Client:
    accounts.create("projdev", "developer", "basalt-hollow-lyric-63")
    return sign_in(app, "projdev", "basalt-hollow-lyric-63")


def _existing_instances() -> None:
    _instance("erp-main", "production", "Acme/ERP", "main")
    _instance("erp-dev", None, "acme/erp", "feature-x")  # made before stages existed; another spelling of the repo
    _instance("erp-old", "development", "Acme/ERP", "main")  # a second instance of main, development
    _instance("shop-main", "staging", "Acme/Shop", "main")
    _instance("plain-one", None, None)


# ---------------------------------------------------------------- existing instances


def test_existing_instances_join_one_project_per_repository(started: list[Any]) -> None:
    _existing_instances()
    envs = {name: store.read_env(name) for name in NAMES if store.exists(name)}
    report = adopt.adopt()
    assert sorted(report["joined"]) == ["erp-dev", "erp-main", "erp-old", "plain-one", "shop-main"]
    assert report["standalone"] == []  # no instance stays outside a project
    assert len(report["created"]) == 3  # two repositories and the plain instance's own plain project
    erp = projects.by_repository("ACME/erp")
    shop = projects.by_repository("acme/shop")
    assert erp and shop and erp["origin"] == "adopted" and erp["repository"] == "Acme/ERP"
    assert projects.instances(erp["id"]) == ["erp-dev", "erp-main", "erp-old"]
    # only PROJECT was added: name, stage, ports, lifetime stay; nothing was started or restarted
    for name, before in envs.items():
        after = store.read_env(name)
        assert {k: v for k, v in after.items() if k != "PROJECT"} == before
    plain = projects.get(store.read_env("plain-one")["PROJECT"])
    assert plain and projects.is_plain(plain) and plain["name"] == "plain-one" and plain["repository_id"] == ""
    assert started == []
    # the branches got the stage their instances have (the highest when several share a branch)
    assert projects.branch_stage(erp, "main") == "production"
    assert projects.branch_stage(erp, "feature-x") == "development"
    assert projects.branch_stage(shop, "main") == "staging"
    assert store.read_env("erp-old").get("STAGE") == "development"  # its own stage is kept

    # again: nothing changes
    snapshot = storage().all(projects.COLLECTION)
    assert adopt.adopt() == {"joined": [], "created": [], "standalone": []}
    assert storage().all(projects.COLLECTION) == snapshot


def test_an_instance_whose_project_was_deleted_joins_again(started: list[Any]) -> None:
    _instance("erp-main", "production", "Acme/ERP")
    adopt.adopt()
    first = projects.by_repository("acme/erp")
    assert first
    projects.remove(first["id"])
    report = adopt.adopt()
    assert report["joined"] == ["erp-main"] and projects.project_of("erp-main") == report["created"][0]


# ---------------------------------------------------------------- the API


def test_list_and_read_projects(admin: Client, viewer: Client, started: list[Any]) -> None:
    _existing_instances()
    adopt.adopt()
    erp = projects.by_repository("acme/erp")
    assert erp
    HEADS["https://github.com/Acme/ERP"] = {"main": "a" * 40, "feature-x": "b" * 40, "fresh": "c" * 40}
    client, _ = viewer
    answer = client.get("/api/v1/projects").get_json()
    listed = {(p["repository"] or {}).get("full_name") or p["name"]: p for p in answer["data"]}
    assert set(listed) == {"Acme/ERP", "Acme/Shop", "plain-one"} and answer["meta"]["standalone"] == []
    assert listed["plain-one"]["kind"] == "plain" and listed["plain-one"]["repository"] is None
    assert listed["Acme/ERP"]["branches"]["production"] == 1 and listed["Acme/ERP"]["instances"]["total"] == 3

    found = client.get(f"/api/v1/projects/{erp['id']}").get_json()
    rows = {b["name"]: b for b in found["data"]["branches_list"]}
    assert [b["name"] for b in found["data"]["branches_list"]][0] == "main"  # production first
    assert rows["main"]["instances"] == ["erp-main", "erp-old"] and rows["main"]["on_github"] is True
    assert rows["fresh"]["stage"] == "development" and rows["fresh"]["instances"] == []
    assert rows["fresh"]["commit"]["sha"] == "ccccccc"
    assert found["meta"]["default_branch"] == "main"
    assert client.get("/api/v1/projects/no-such").status_code == 404
    assert client.get("/api/v1/projects/..%2F").status_code == 404
    instance = client.get("/api/v1/instances/erp-main").get_json()["data"]
    assert instance["project"]["id"] == erp["id"]
    assert client.get("/api/v1/instances/plain-one").get_json()["data"]["project"]["id"] == "plain-one"


def _count_scans(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Counts the looks at every instance of the server (premium/servers.names) from now on."""
    from sudoo.premium import servers

    seen = [0]
    real = servers.names

    def counted() -> list[str]:
        seen[0] += 1
        return real()

    monkeypatch.setattr(servers, "names", counted)
    return seen


def test_the_project_list_looks_at_every_instance_once(
    admin: Client, developer: Client, started: list[Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A list asked for a project's instances once per project, branch and access check, each time looking at every
    instance: with 1,000 projects and instances, two minutes for an administrator and hours of processor for 50
    developers. Now one look per answer, with the same answer."""
    _existing_instances()
    adopt.adopt()
    erp = projects.by_repository("acme/erp")
    assert erp
    expected = {p["id"]: projects.instances(p["id"]) for p in projects.all_projects()}
    assert projects.index() == {key: value for key, value in expected.items() if value}
    for client, _ in (admin, developer):
        scans = _count_scans(monkeypatch)
        answer = client.get("/api/v1/projects").get_json()
        assert scans[0] <= 2  # the index, and the instances outside every project (meta.standalone)
        assert {p["id"]: p["instances"]["names"] for p in answer["data"]} == expected
        assert next(p for p in answer["data"] if p["id"] == erp["id"])["production_branches"] == ["main"]
        monkeypatch.undo()


def test_a_reading_request_keeps_one_index_and_drops_it_when_an_env_changes(app: Flask) -> None:
    _instance("erp-main", "production", "Acme/ERP")
    _instance("erp-dev", None, "Acme/ERP", "feature-x")
    adopt.adopt()
    erp = projects.by_repository("acme/erp")
    assert erp
    assert projects.instances(erp["id"]) == ["erp-dev", "erp-main"]
    with app.test_request_context("/api/v1/projects", method="GET"):
        assert projects.instances(erp["id"]) == ["erp-dev", "erp-main"]
        _instance("erp-old", "development", "Acme/ERP", PROJECT=erp["id"])  # written during the read: seen
        assert projects.instances(erp["id"]) == ["erp-dev", "erp-main", "erp-old"]
        store.update_env("erp-dev", PROJECT="")
        assert projects.instances(erp["id"]) == ["erp-main", "erp-old"]
    with app.test_request_context("/api/v1/projects", method="POST"):  # a change never keeps a copy
        assert projects.instances(erp["id"]) == ["erp-main", "erp-old"]
        (store.folder("erp-old") / ".env").unlink()
        assert projects.instances(erp["id"]) == ["erp-main"]
    # outside a request (background work): every call looks again
    assert projects.instances(erp["id"]) == ["erp-main"]


def test_link_a_repository(admin: Client, developer: Client) -> None:
    client, headers = admin
    HEADS["https://github.com/Acme/Portal"] = {"main": "d" * 40, "dev": "e" * 40}
    body = {"repository": "https://github.com/Acme/Portal", "odoo_version": "18.0", "edition": "community"}
    dev_client, dev_headers = developer
    assert dev_client.post("/api/v1/projects", json=body, headers=dev_headers).status_code == 403
    answer = client.post("/api/v1/projects", json=body, headers=headers)
    assert answer.status_code == 201, answer.get_json()
    created = answer.get_json()["data"]
    assert (
        created["id"] == "portal" and created["origin"] == "linked" and answer.headers["Location"].endswith("/portal")
    )
    assert sorted(projects.get("portal")["seen"]) == ["dev", "main"]  # type: ignore[index]
    assert client.post("/api/v1/projects", json=body, headers=headers).status_code == 409
    missing = {**body, "repository": "Acme/Nothing"}
    assert client.post("/api/v1/projects", json=missing, headers=headers).status_code == 400
    assert client.post("/api/v1/projects", json={**body, "odoo_version": "7.0"}, headers=headers).status_code == 400


def test_options_follow_the_settings_until_set(admin: Client) -> None:
    client, headers = admin
    project = projects.create(
        repository="Acme/ERP", odoo_version="18.0", edition="community", origin="linked", user="t"
    )
    live.change({"project_max_auto_development": 7, "project_staging_on_push": "keep_data"})
    assert projects.option(project, "max_auto_development") == 7
    change = {"options": {"max_auto_development": 2, "branch_deleted": "delete", "auto_development": False}}
    answer = client.patch(f"/api/v1/projects/{project['id']}", json=change, headers=headers)
    assert answer.status_code == 200, answer.get_json()
    shown = answer.get_json()["data"]
    assert shown["options"]["max_auto_development"] == 2 and shown["options"]["staging_on_push"] == "keep_data"
    assert shown["own_options"] == {"max_auto_development": 2, "branch_deleted": "delete", "auto_development": False}
    reset = {"options": {"max_auto_development": None}}
    shown = client.patch(f"/api/v1/projects/{project['id']}", json=reset, headers=headers).get_json()["data"]
    assert shown["options"]["max_auto_development"] == 7
    for bad in ({"options": {"nope": 1}}, {"options": {"branch_deleted": "burn"}}, {"options": {"staging_lifetime_days": -1}},
                {"name": ""}, {}):  # fmt: skip
        assert client.patch(f"/api/v1/projects/{project['id']}", json=bad, headers=headers).status_code == 400
    renamed = client.patch(f"/api/v1/projects/{project['id']}", json={"name": "Acme ERP"}, headers=headers)
    assert renamed.get_json()["data"]["name"] == "Acme ERP" and renamed.get_json()["data"]["id"] == project["id"]


def test_branch_stage_changes_move_the_instances(admin: Client, started: list[Any]) -> None:
    client, headers = admin
    _instance("erp-main", "development", "Acme/ERP", "main")
    _instance("erp-dev", "development", "Acme/ERP", "feature-x")
    adopt.adopt()
    erp = projects.by_repository("acme/erp")
    assert erp
    HEADS["https://github.com/Acme/ERP"] = {"main": "a" * 40, "feature-x": "b" * 40}
    url = f"/api/v1/projects/{erp['id']}/branches/main/stage"
    assert client.put(url, json={"stage": "production"}, headers=headers).status_code == 400  # not confirmed
    answer = client.put(url, json={"stage": "production", "confirm_production": True}, headers=headers)
    assert answer.status_code == 200, answer.get_json()
    assert answer.get_json()["data"]["stage"] == "production"
    env = store.read_env("erp-main")
    assert env["STAGE"] == "production" and env["AUTO_PAUSE"] == "false" and env["DELETE_AFTER_DAYS"] == "0"

    # one production branch per project (PROJECT_PRODUCTION_BRANCHES), whatever the server allows
    live.change({"max_production_instances": 0})
    other = f"/api/v1/projects/{erp['id']}/branches/feature-x/stage"
    refused = client.put(other, json={"stage": "production", "confirm_production": True}, headers=headers)
    assert refused.status_code == 409 and "production" in refused.get_json()["detail"]
    live.change({"project_production_branches": 2})
    assert (
        client.put(other, json={"stage": "production", "confirm_production": True}, headers=headers).status_code == 200
    )
    # the server-wide limit still applies
    live.change({"max_production_instances": 1, "project_production_branches": 0})
    assert client.put(other, json={"stage": "staging", "confirm_production": True}, headers=headers).status_code == 200
    back = client.put(other, json={"stage": "production", "confirm_production": True}, headers=headers)
    assert back.status_code == 409

    # leaving production needs the confirmation; a branch with a slash in its name works
    assert client.put(url, json={"stage": "development"}, headers=headers).status_code == 400
    HEADS["https://github.com/Acme/ERP"]["fix/login"] = "c" * 40
    slash = f"/api/v1/projects/{erp['id']}/branches/fix/login/stage"
    assert client.put(slash, json={"stage": "staging"}, headers=headers).status_code == 200
    assert projects.branch_stage(projects.get(erp["id"]) or {}, "fix/login") == "staging"
    assert client.put(slash, json={"stage": "live"}, headers=headers).status_code == 400


def test_an_instance_stage_change_records_the_branch_stage(admin: Client, started: list[Any]) -> None:
    client, headers = admin
    _instance("erp-main", "development", "Acme/ERP", "main")
    _instance("erp-dev", "development", "Acme/ERP", "other")
    adopt.adopt()
    assert client.patch("/api/v1/instances/erp-main", json={"stage": "staging"}, headers=headers).status_code == 200
    erp = projects.by_repository("acme/erp") or {}
    assert projects.branch_stage(erp, "main") == "staging"
    # into production through the instance: the project's limit applies too
    live.change({"max_production_instances": 0})
    body = {"stage": "production"}
    assert client.patch("/api/v1/instances/erp-main", json=body, headers=headers).status_code == 200
    refused = client.patch("/api/v1/instances/erp-dev", json=body, headers=headers)
    assert refused.status_code == 409


def test_create_instances_for_branches(admin: Client, developer: Client, started: list[Any]) -> None:
    client, headers = admin
    project = projects.create(
        repository="Acme/ERP", odoo_version="18.0", edition="community", origin="linked", user="t"
    )
    pid = project["id"]
    HEADS["https://github.com/Acme/ERP"] = {"main": "a" * 40, "feature": "b" * 40, "qa": "c" * 40}
    live.change({"delete_after_days": 12, "project_development_demo_data": True})

    answer = client.post(f"/api/v1/projects/{pid}/branches/feature/instances", json={}, headers=headers)
    assert answer.status_code == 202, answer.get_json()
    plan = _plan(started)
    assert plan["project"] == pid and plan["branch"] == "feature" and plan["stage"] == "development"
    assert plan["demo"] is True and plan["delete_after_days"] == 12 and plan["repo"] == "https://github.com/Acme/ERP"
    projects.change(pid, lambda p: {**p, "options": {"development_lifetime_days": 3, "development_demo_data": False}})
    client.post(f"/api/v1/projects/{pid}/branches/feature/instances", json={"name": "feat two"}, headers=headers)
    plan = _plan(started)
    assert plan["demo"] is False and plan["delete_after_days"] == 3 and plan["name"] == "feat-two"

    assert client.post(f"/api/v1/projects/{pid}/branches/gone/instances", json={}, headers=headers).status_code == 404

    # staging needs production's data: refused while the project has no production instance
    projects.record_branch(pid, "qa", stage="staging")
    refused = client.post(f"/api/v1/projects/{pid}/branches/qa/instances", json={}, headers=headers)
    assert refused.status_code == 409 and "production" in refused.get_json()["detail"]
    _instance("erp-main", "production", "Acme/ERP", "main", PROJECT=pid)
    projects.record_branch(pid, "main", stage="production")
    answer = client.post(f"/api/v1/projects/{pid}/branches/qa/instances", json={}, headers=headers)
    assert answer.status_code == 202, answer.get_json()
    plan = _plan(started)
    assert plan["from_production"] == "erp-main" and plan["stage"] == "staging" and plan["demo"] is False

    # a production branch: no lifetime, no pause, no demo data
    projects.change(pid, lambda p: {**p, "branches": {**p["branches"], "main": {"stage": "production"}}})
    live.change({"max_production_instances": 0, "project_production_branches": 0})
    # main has its instance (erp-main): one more only when asked for
    refused = client.post(f"/api/v1/projects/{pid}/branches/main/instances", json={}, headers=headers)
    assert refused.status_code == 409 and "erp-main" in refused.get_json()["detail"]
    client.post(f"/api/v1/projects/{pid}/branches/main/instances", json={"another": True}, headers=headers)
    plan = _plan(started)
    assert plan["stage"] == "production" and plan["delete_after_days"] == 0 and plan["auto_pause"] is False

    dev_client, dev_headers = developer  # developers cannot create instances
    assert (
        dev_client.post(f"/api/v1/projects/{pid}/branches/feature/instances", json={}, headers=dev_headers).status_code
        == 403
    )


def test_a_branch_has_its_own_odoo_version() -> None:
    project = projects.create(
        repository="Acme/ERP", odoo_version="18.0", edition="community", origin="linked", user="t"
    )
    assert projects.branch_version(project, "feature") == "18.0"  # no record: the project's
    projects.record_branch(project["id"], "feature", stage="development", odoo_version=None)
    assert projects.branch_version(projects.get(project["id"]) or {}, "feature") == "18.0"
    projects.record_branch(project["id"], "feature", odoo_version="19.0")
    found = projects.get(project["id"]) or {}
    assert projects.branch_version(found, "feature") == "19.0" and projects.branch_version(found, "main") == "18.0"
    assert found["branches"]["feature"]["stage"] == "development"  # the other facts stay


def test_creating_an_instance_records_the_chosen_odoo_version(admin: Client, started: list[Any]) -> None:
    client, headers = admin
    pid = projects.create(repository="Acme/ERP", odoo_version="18.0", edition="community", origin="linked", user="t")[
        "id"
    ]
    HEADS["https://github.com/Acme/ERP"] = {"main": "a" * 40, "feature": "b" * 40, "qa": "c" * 40}
    url = f"/api/v1/projects/{pid}/branches/feature/instances"

    refused = client.post(url, json={"odoo_version": "12.0"}, headers=headers)
    assert refused.status_code == 400 and started == []
    assert "odoo_version" not in ((projects.get(pid) or {}).get("branches") or {}).get("feature", {})

    answer = client.post(url, json={"odoo_version": "19.0"}, headers=headers)
    assert answer.status_code == 202, answer.get_json()
    assert _plan(started)["version"] == "19.0"
    assert (projects.get(pid) or {})["branches"]["feature"]["odoo_version"] == "19.0"
    listed = client.get(f"/api/v1/projects/{pid}", headers=headers).get_json()["data"]["branches_list"]
    assert {b["name"]: b["odoo_version"] for b in listed} == {"main": None, "feature": "19.0", "qa": None}
    # left out: the branch's own version
    assert client.post(url, json={}, headers=headers).status_code == 202
    assert _plan(started)["version"] == "19.0"
    # the project's version again: the branch follows the project from now on
    assert client.post(url, json={"odoo_version": "18.0"}, headers=headers).status_code == 202
    assert _plan(started)["version"] == "18.0"
    assert projects.branch_version(projects.get(pid) or {}, "feature") == "18.0"
    assert not (projects.get(pid) or {})["branches"]["feature"].get("odoo_version")

    # staging copies production's data, only into the same Odoo series: in another one it starts empty
    _instance("erp-main", "production", "Acme/ERP", "main", PROJECT=pid)
    projects.record_branch(pid, "main", stage="production")
    projects.record_branch(pid, "qa", stage="staging")
    staged = f"/api/v1/projects/{pid}/branches/qa/instances"
    assert client.post(staged, json={"odoo_version": "18.0"}, headers=headers).status_code == 202
    assert _plan(started)["from_production"] == "erp-main"
    answer = client.post(staged, json={"odoo_version": "19.0"}, headers=headers)
    assert answer.status_code == 202, answer.get_json()
    plan = _plan(started)
    assert plan["from_production"] is None and plan["version"] == "19.0" and plan["stage"] == "staging"
    assert (projects.get(pid) or {})["branches"]["qa"]["odoo_version"] == "19.0"
    # the project's own version differing from production's is still refused (nothing was chosen for the branch)
    projects.change(pid, lambda p: {**p, "odoo_version": "20.0"})
    projects.record_branch(pid, "release", stage="staging")
    HEADS["https://github.com/Acme/ERP"]["release"] = "d" * 40
    branches.forget(pid)
    refused = client.post(f"/api/v1/projects/{pid}/branches/release/instances", json={}, headers=headers)
    assert refused.status_code == 409 and "same Odoo version" in refused.get_json()["detail"]


def test_a_branch_being_created_gets_no_second_instance(
    admin: Client, started: list[Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A new branch's instance created by the panel (automation.branch_created) while someone clicks Create instance on
    the same branch: the click is refused, under the same locks."""
    client, headers = admin
    pid = _linked(["main"])
    HEADS["https://github.com/Acme/ERP"] = {"main": "a" * 40, "v19_car_rent_demo": "b" * 40}
    made = automation.branch_created("acme/erp", "v19_car_rent_demo")
    assert made is not None and _plan(started)["branch"] == "v19_car_rent_demo"
    # the creation job is queued or running (the recorded jobs never run): the branch knows its instance
    job = Job(made, "Create instance", "create", "system")
    job.details.update({"project": pid, "branch": "v19_car_rent_demo"})
    monkeypatch.setattr(jobs, "being_created", lambda: [made])
    monkeypatch.setattr(jobs, "creating", lambda name: job if name == made else None)
    url = f"/api/v1/projects/{pid}/branches/v19_car_rent_demo/instances"
    refused = client.post(url, json={}, headers=headers)
    assert refused.status_code == 409 and "already being created" in refused.get_json()["detail"]
    assert len(started) == 1
    # asked for on purpose: a second instance of the branch
    assert client.post(url, json={"another": True}, headers=headers).status_code == 202
    _plan(started)


def test_long_instance_names_end_on_a_whole_word() -> None:
    assert naming.shorten("odootec-demos-v19-car-rent-demo") == "odootec-demos-v19-car-rent"
    assert naming.shorten("acme-erp-main") == "acme-erp-main"
    assert naming.shorten("odootec-demos-v19-car-rent-d") == "odootec-demos-v19-car-rent-d"  # fits: unchanged
    assert naming.shorten("a" * 40) == "a" * 28  # no word to keep whole: cut where the limit falls
    assert naming.shorten("abcdefghijklmnopqrstuvwxyz-0123456789") == "abcdefghijklmnopqrstuvwxyz"
    assert naming.shorten("odootec-demos-v19-car-rent-demo", 26) == "odootec-demos-v19-car-rent"
    name, database = naming.plan_name("https://github.com/OdooTec/odootec-demos", "v19_car_rent_demo", "")
    assert name == "odootec-demos-v19-car-rent" and database == "odootec_demos_v19_car_rent"
    assert len(name) <= naming.NAME_MAX


def test_creating_an_instance_of_a_repository_puts_it_in_its_project(admin: Client, started: list[Any]) -> None:
    client, headers = admin
    body = {"version": "18.0", "edition": "community", "repo": "https://github.com/Acme/Shop", "branch": "main"}
    assert client.post("/api/v1/instances", json=body, headers=headers).status_code == 202
    plan = _plan(started)
    shop = projects.by_repository("acme/shop")
    assert shop and plan["project"] == shop["id"] and shop["origin"] == "adopted"
    assert projects.branch_stage(projects.get(shop["id"]) or {}, "main") == "development"
    plain = {"version": "18.0", "edition": "community"}
    assert client.post("/api/v1/instances", json=plain, headers=headers).status_code == 202
    made = projects.get(_plan(started)["project"])  # plain Odoo gets a plain project of its own, never none
    assert made and projects.is_plain(made) and made["name"] == "New project"

    # the project allows one production branch: a production instance of another branch is refused
    live.change({"max_production_instances": 0})
    _instance("shop-main", "production", "Acme/Shop", "main", PROJECT=shop["id"])
    other = {**body, "branch": "release", "stage": "production"}
    assert client.post("/api/v1/instances", json=other, headers=headers).status_code == 409


def test_delete_a_project(admin: Client, started: list[Any]) -> None:
    client, headers = admin
    project = projects.create(
        repository="Acme/ERP", odoo_version="18.0", edition="community", origin="linked", user="t"
    )
    _instance("erp-main", "development", "Acme/ERP", "main", PROJECT=project["id"])
    url = f"/api/v1/projects/{project['id']}"
    assert client.delete(url, json={"confirm": "wrong"}, headers=headers).status_code == 400
    assert client.delete(url, json={"confirm": project["id"]}, headers=headers).status_code == 409
    shutil.rmtree(store.folder("erp-main"))
    assert client.delete(url, json={"confirm": project["id"]}, headers=headers).status_code == 204
    assert projects.get(project["id"]) is None


def test_access_is_the_panel_roles_until_projects_have_their_own() -> None:
    admin = {"name": "a", "role": "admin"}
    viewer = {"name": "v", "role": "viewer"}
    project = {"id": "p", "access": {"mode": "panel_roles"}}
    assert access.allowed(admin, "projects.manage", project) and not access.allowed(viewer, "projects.manage", project)
    assert access.allowed(viewer, "instances.view", project)
    assert not access.allowed(admin, "instances.view", {"id": "p", "access": {"mode": "teams"}})  # unknown: nothing
    assert access.visible(viewer, [project, {"id": "q", "access": {"mode": "teams"}}]) == [project]


def test_project_settings_are_changed_in_the_panel(admin: Client) -> None:
    client, headers = admin
    change = {
        "project_branch_deleted": "keep",
        "project_staging_on_push": "keep_data",
        "project_production_branches": 3,
    }
    assert client.patch("/api/v1/settings", json=change, headers=headers).status_code == 200
    assert settings.project_branch_deleted == "keep" and settings.project_production_branches == 3
    assert client.patch("/api/v1/settings", json={"project_branch_deleted": "burn"}, headers=headers).status_code == 400


# ---------------------------------------------------------------- staging from production


def test_rebuild_staging_from_production(admin: Client, started: list[Any]) -> None:
    client, headers = admin
    project = projects.create(
        repository="Acme/ERP", odoo_version="18.0", edition="community", origin="linked", user="t"
    )
    pid = project["id"]
    _instance("erp-main", "production", "Acme/ERP", "main", PROJECT=pid)
    _instance("erp-stage", "staging", "Acme/ERP", "qa", PROJECT=pid)
    _instance("erp-dev", "development", "Acme/ERP", "feature", PROJECT=pid)
    url = f"/api/v1/projects/{pid}/branches/qa/rebuild"
    answer = client.post(url, json={}, headers=headers)
    assert answer.status_code == 202, answer.get_json()
    assert started[-1][:2] == ("erp-stage", staging.rebuild)
    refused = client.post(f"/api/v1/projects/{pid}/branches/feature/rebuild", json={}, headers=headers)
    assert refused.status_code == 409  # development: never replaced by production's data
    _instance("erp-main", "production", "Acme/ERP", "main", PROJECT=pid, ODOO_VERSION="19.0")
    assert "same Odoo version" in (staging.rebuild_refusal("erp-stage") or "")


def test_staging_never_copies_a_production_branch_hidden_from_the_caller(
    app: Flask, admin: Client, started: list[Any]
) -> None:
    """A restricted production branch keeps its data from those it does not name: they may not create or rebuild a
    staging instance from it, and a push to staging no longer copies it automatically while they could open it."""
    if accounts.get("projmaint") is None:
        accounts.create("projmaint", "maintainer", "lilac-harbor-quill-91")
    client, headers = sign_in(app, "projmaint", "lilac-harbor-quill-91")
    pid = _linked(["main", "qa"])
    HEADS["https://github.com/Acme/ERP"] = {"main": "a" * 40, "qa": "c" * 40}
    _instance("erp-main", "production", "Acme/ERP", "main", PROJECT=pid)
    _instance("erp-stage", "staging", "Acme/ERP", "qa", PROJECT=pid)
    projects.record_branch(pid, "main", stage="production")
    projects.record_branch(pid, "qa", stage="staging")
    restricted = {"branches": {"main": {"restricted": True, "grants": [{"type": "user", "id": "admin1",
                                                                         "level": "admin"}]}}}  # fmt: skip
    projects.change(pid, lambda p: {**p, "access": restricted})
    access.forget_restrictions()
    try:
        assert client.get("/api/v1/instances/erp-main").status_code == 404
        assert client.get("/api/v1/instances/erp-stage").status_code == 200
        rebuild = client.post(f"/api/v1/projects/{pid}/branches/qa/rebuild", json={}, headers=headers)
        assert rebuild.status_code == 403, rebuild.get_json()
        create = client.post(f"/api/v1/projects/{pid}/branches/qa/instances", json={}, headers=headers)
        assert create.status_code == 403, create.get_json()
        assert not started

        # nobody asks for an automatic rebuild: it would show production's data to the maintainer, so not done
        assert "projmaint" in access.copy_reveals(projects.get(pid) or {}, "main", "qa")
        assert automation.update_for("erp-stage") is None

        # someone the production branch names may
        a_client, a_headers = admin
        answer = a_client.post(f"/api/v1/projects/{pid}/branches/qa/rebuild", json={}, headers=a_headers)
        assert answer.status_code == 202 and started[-1][:2] == ("erp-stage", staging.rebuild)

        # once production's branch is open to the same people again, the push rebuilds as before
        projects.change(pid, lambda p: {**p, "access": {}})
        access.forget_restrictions()
        assert access.copy_reveals(projects.get(pid) or {}, "main", "qa") == []
        found = automation.update_for("erp-stage")
        assert found is not None and found[2] is staging.rebuild
    finally:
        projects.change(pid, lambda p: {**p, "access": {}})
        access.forget_restrictions()


def test_switching_the_only_production_instance_moves_the_production_branch(
    admin: Client, started: list[Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """With the default limit of one production branch, the only production instance of a branch can move to
    another branch: the new branch takes the old one's place in production (recorded at once), and the records go
    back when the switch does not happen."""
    from sudoo.web.v1 import instances as instances_api

    client, headers = admin
    pid = _linked(["main", "feature"])
    _instance("erp-main", "production", "Acme/ERP", "main", PROJECT=pid)
    _instance("erp-dev", "development", "Acme/ERP", "main", PROJECT=pid)  # stays on main, not production
    projects.record_branch(pid, "main", stage="production")
    live.change({"project_production_branches": 1})
    url = "/api/v1/instances/erp-main/actions/switch-branch"
    answer = client.post(url, json={"branch": "feature", "confirm_production": True}, headers=headers)
    assert answer.status_code == 202, answer.get_json()
    fn, args = started[-1][1], started[-1][2]
    assert fn is instances_api._switch_production_branch and args[:2] == ("erp-main", "feature")
    recorded = (projects.get(pid) or {})["branches"]
    assert recorded["feature"]["stage"] == "production" and "stage" not in recorded["main"]

    # the switch fails before the instance reaches the branch: the records are put back
    def failing(job: Any, name: str, branch: str) -> None:
        raise JobError("fetch failed")

    monkeypatch.setattr(operations, "switch_branch", failing)
    with pytest.raises(JobError):
        fn(Job("erp-main", "Switch branch", "update", "t"), *args)
    recorded = (projects.get(pid) or {})["branches"]
    assert recorded["main"]["stage"] == "production" and "stage" not in recorded.get("feature", {})
    assert projects.production_branches(projects.get(pid) or {}) == ["main"]

    # the instance does move: one production branch, the new one
    store.update_env("erp-main", GIT_BRANCH="feature")
    projects.move_production(pid, "main", "feature", "t", keep_before=False)
    assert projects.production_branches(projects.get(pid) or {}) == ["feature"]


def test_switching_production_to_a_branch_missing_on_github_is_refused_at_once(
    admin: Client, started: list[Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """ED-4: the branch is checked before anything happens (no job, no backup, no maintenance): 422."""
    from sudoo.repos import preflight

    client, headers = admin
    pid = _linked(["main", "feature"])
    _instance("erp-main", "production", "Acme/ERP", "main", PROJECT=pid)
    projects.record_branch(pid, "main", stage="production")
    monkeypatch.setattr(production_switch.preflight, "check", lambda address, branch, home=None: [
        preflight.problem("branch", f"The branch {branch} does not exist on GitHub any more.")])  # fmt: skip
    url = "/api/v1/instances/erp-main/actions/switch-branch"
    refused = client.post(url, json={"branch": "gone", "confirm_production": True}, headers=headers)
    assert refused.status_code == 422 and "does not exist" in refused.get_json()["detail"], refused.get_json()
    assert not started and store.read_env("erp-main")["GIT_BRANCH"] == "main"
    assert "gone" not in (projects.get(pid) or {})["branches"]


def test_switching_a_production_instance_refused_beyond_the_production_branch_limit(
    admin: Client, started: list[Any]
) -> None:
    """When another production instance keeps the earlier branch in production, the new branch is one more
    production branch: refused beyond the project's limit, allowed within it (the earlier branch stays recorded)."""
    client, headers = admin
    pid = _linked(["main", "feature"])
    _instance("erp-main", "production", "Acme/ERP", "main", PROJECT=pid)
    _instance("erp-old", "production", "Acme/ERP", "main", PROJECT=pid)
    _instance("erp-dev", "development", "Acme/ERP", "feature", PROJECT=pid)
    projects.record_branch(pid, "main", stage="production")
    live.change({"project_production_branches": 1})
    url = "/api/v1/instances/erp-main/actions/switch-branch"
    refused = client.post(url, json={"branch": "feature", "confirm_production": True}, headers=headers)
    assert refused.status_code == 409 and "production" in refused.get_json()["detail"], refused.get_json()
    assert not started and store.read_env("erp-main")["GIT_BRANCH"] == "main"
    assert "stage" not in (projects.get(pid) or {})["branches"].get("feature", {})
    answer = client.post(url, json={"branch": "main", "confirm_production": True}, headers=headers)  # its own branch
    assert answer.status_code == 202 and started[-1][1] is operations.switch_branch
    other = client.post("/api/v1/instances/erp-dev/actions/switch-branch", json={"branch": "qa"}, headers=headers)
    assert other.status_code == 202  # not production: no limit
    live.change({"project_production_branches": 2})
    answer = client.post(url, json={"branch": "feature", "confirm_production": True}, headers=headers)
    assert answer.status_code == 202 and started[-1][2][:2] == ("erp-main", "feature")
    recorded = (projects.get(pid) or {})["branches"]
    assert recorded["main"]["stage"] == "production" and recorded["feature"]["stage"] == "production"


def test_switching_production_to_another_branch_asks_to_confirm_like_the_production_switch(
    admin: Client, started: list[Any]
) -> None:
    """Moving a production instance to another branch makes that branch production: as the production switch, it
    needs "confirm_production" and "Confirm it's you". A development instance switches as before."""
    from tests.credential_helpers import grant_fresh, unconfirmed

    client, headers = admin
    pid = _linked(["main", "feature"])
    _instance("erp-main", "production", "Acme/ERP", "main", PROJECT=pid)
    _instance("erp-dev", "development", "Acme/ERP", "main", PROJECT=pid)
    projects.record_branch(pid, "main", stage="production")
    url = "/api/v1/instances/erp-main/actions/switch-branch"
    refused = client.post(url, json={"branch": "feature"}, headers=headers)
    assert refused.status_code == 400 and "confirm_production" in refused.get_json()["detail"], refused.get_json()
    unconfirmed(client)
    refused = client.post(url, json={"branch": "feature", "confirm_production": True}, headers=headers)
    assert refused.status_code == 403 and refused.get_json()["code"] == "confirm_required", refused.get_json()
    assert not started and "stage" not in (projects.get(pid) or {})["branches"].get("feature", {})
    grant_fresh(client, "admin1")
    answer = client.post(url, json={"branch": "feature", "confirm_production": True}, headers=headers)
    assert answer.status_code == 202, answer.get_json()
    assert (projects.get(pid) or {})["branches"]["feature"]["stage"] == "production"
    unconfirmed(client)  # development: no confirmation, no step-up
    other = client.post("/api/v1/instances/erp-dev/actions/switch-branch", json={"branch": "qa"}, headers=headers)
    assert other.status_code == 202, other.get_json()


def test_switching_production_to_another_branch_needs_the_right_to_manage_the_project(
    app: Flask, started: list[Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A member whose project roles let them operate production instances, but not manage the project, cannot make
    another branch production by switching production's branch (as they cannot change its stage)."""
    from tests.credential_helpers import grant_fresh

    from sudoo.projects import project_roles

    monkeypatch.setattr(settings, "closed_projects_shut", False)
    pid = _linked(["main", "feature"])
    _instance("erp-main", "production", "Acme/ERP", "main", PROJECT=pid)
    production = sorted(project_roles.DEFAULTS["maintainer"]["production"] | {"instances.operate"})
    projects.change(pid, lambda p: {**p, "access": {**p["access"], "model": "project_roles",
                                                    "grants": [{"type": "user", "id": "swmaint", "level": "maintainer"}],
                                                    "matrix": {"maintainer": {"production": production}}},
                                    "branches": {"main": {"stage": "production"},
                                                 "feature": {"stage": "development"}}})  # fmt: skip
    access.forget_restrictions()
    if accounts.get("swmaint") is None:
        accounts.create("swmaint", "developer", "copper-meadow-signal-81", email="swmaint@example.com")
    client, headers = sign_in(app, "swmaint", "copper-meadow-signal-81")
    grant_fresh(client, "swmaint")
    try:
        url = "/api/v1/instances/erp-main/actions/switch-branch"
        refused = client.post(url, json={"branch": "feature", "confirm_production": True}, headers=headers)
        assert refused.status_code == 403, refused.get_json()
        assert not started and store.read_env("erp-main")["GIT_BRANCH"] == "main"
        assert (projects.get(pid) or {})["branches"]["feature"]["stage"] == "development"
    finally:
        access.forget_restrictions()


def test_connecting_a_repository_to_production_keeps_to_the_production_branch_limit(
    admin: Client, started: list[Any]
) -> None:
    """A plain production instance given a repository becomes a production branch of its project."""
    client, headers = admin
    pid = _linked(["main", "feature"])
    _instance("erp-main", "production", "Acme/ERP", "main", PROJECT=pid)
    projects.record_branch(pid, "main", stage="production")
    _instance("plain-one", "production", None)
    live.change({"project_production_branches": 1})
    url = "/api/v1/instances/plain-one/actions/connect-repository"
    body = {"repo": "https://github.com/Acme/ERP", "branch": "feature"}
    refused = client.post(url, json=body, headers=headers)
    assert refused.status_code == 409 and "production" in refused.get_json()["detail"], refused.get_json()
    assert not started
    answer = client.post(url, json={**body, "branch": "main"}, headers=headers)  # production already
    assert answer.status_code == 202, answer.get_json()
    answer = client.post(url, json={**body, "repo": "https://github.com/Acme/New"}, headers=headers)
    assert answer.status_code == 202  # a new project: its first production branch
    store.update_env("plain-one", STAGE="development")
    assert client.post(url, json=body, headers=headers).status_code == 202  # not production: no limit


def test_moving_a_branch_out_of_production_needs_the_delete_permission(app: Flask, admin: Client) -> None:
    if accounts.get("projmaint") is None:
        accounts.create("projmaint", "maintainer", "lilac-harbor-quill-91")
    client, headers = sign_in(app, "projmaint", "lilac-harbor-quill-91")
    pid = _linked(["main"])
    _instance("erp-main", "production", "Acme/ERP", "main", PROJECT=pid)
    projects.record_branch(pid, "main", stage="production")
    url = f"/api/v1/projects/{pid}/branches/main/stage"
    body = {"stage": "staging", "confirm_production": True}
    assert client.put(url, json=body, headers=headers).status_code == 403
    assert store.read_env("erp-main")["STAGE"] == "production"
    a_client, a_headers = admin
    assert a_client.put(url, json=body, headers=a_headers).status_code == 200
    assert store.read_env("erp-main")["STAGE"] == "staging"


def test_the_rebuild_copies_neutralises_and_upgrades(monkeypatch: pytest.MonkeyPatch) -> None:
    project = projects.create(
        repository="Acme/ERP", odoo_version="18.0", edition="community", origin="linked", user="t"
    )
    pid = project["id"]
    _instance("erp-main", "production", "Acme/ERP", "main", PROJECT=pid)
    _instance("erp-stage", "staging", "Acme/ERP", "qa", PROJECT=pid)
    steps: list[str] = []
    copy = {"file": "erp-main__erp_main__20261118-010000__staging-copy.zip", "instance": "erp-main", "db": "erp_main",
            "created": time.time()}  # fmt: skip

    def backup(job: Job, name: str, kind: str = "manual") -> list[Any]:
        steps.append(f"backup {name} {kind} locked={jobs.INSTANCE_LOCKS[name].locked()}")
        return [settings.backups_dir / copy["file"]]

    monkeypatch.setattr(backups, "create", backup)
    monkeypatch.setattr(backups, "all_backups", lambda: [copy])
    monkeypatch.setattr(backups, "restore", lambda job, name, b, db: steps.append(f"restore {b['file']} {name} {db}"))
    monkeypatch.setattr(backups, "neutralize", lambda job, name, db: steps.append(f"neutralize {name} {db}") or "ok")
    monkeypatch.setattr(backups, "installed_modules", lambda name, db: {"acme_sale", "sale"})
    monkeypatch.setattr(staging, "own_modules", lambda addons: ["acme_sale", "acme_unused"])
    monkeypatch.setattr(operations, "_require_branch", lambda job, name, addons: steps.append("branch"))
    monkeypatch.setattr(operations, "_pull", lambda job, addons: steps.append("pull"))
    monkeypatch.setattr(operations, "_adopt_admin", lambda job, name, db: steps.append("admin") or "admin")
    monkeypatch.setattr(operations, "refresh_addons_path", lambda job, name: None)
    monkeypatch.setattr(operations, "_finish_restore", lambda job, name: steps.append("start"))
    job = Job("erp-stage", "Rebuild", "restore", "t")
    commands: list[list[str]] = []
    monkeypatch.setattr(job, "run", lambda cmd, **_: commands.append(cmd) or "")
    monkeypatch.setattr(job, "run_unchecked", lambda cmd, **_: commands.append(cmd) or 0)
    staging.rebuild(job, "erp-stage")
    assert steps == [
        "backup erp-main staging-copy locked=True",  # production is copied while none of its jobs runs
        "branch",
        "pull",
        f"restore {copy['file']} erp-stage erp_stage",
        "neutralize erp-stage erp_stage",
        "admin",
        "start",
    ]
    upgrade = next(cmd for cmd in commands if "-u" in cmd)
    assert upgrade[upgrade.index("-u") + 1] == "acme_sale"  # the repository's installed modules only
    assert STATE.get("erp-stage")["rebuilt_from"] == "erp-main"
    assert not jobs.INSTANCE_LOCKS["erp-main"].locked()

    # only staging is rebuilt
    with pytest.raises(JobError):
        staging.rebuild(Job("erp-main", "Rebuild", "restore", "t"), "erp-main")


def test_neutralising_without_odoo_neutralize_also_stops_payments() -> None:
    sql = backups._NEUTRALIZE_SQL
    assert "UPDATE ir_mail_server SET active = false" in sql and "UPDATE ir_cron SET active = false" in sql
    assert "payment_provider SET state = 'disabled'" in sql and "payment_acquirer" in sql
    assert backups.FILE_RE.match("erp-main__erp_main__20261118-010000__staging-copy.zip")
    assert "staging-copy" in backups._KEEP_ONE


# ---------------------------------------------------------------- what happens on GitHub


SECRET = "s" * 32


@pytest.fixture
def webhook() -> Iterator[tuple[FlaskClient, list[tuple[str, str]]]]:
    from flask import Flask as App

    from sudoo.triggers.github_webhook import GitHubWebhook

    trigger = GitHubWebhook(Settings(github_webhook_secret=SECRET))
    requested: list[tuple[str, str]] = []
    trigger.start(lambda name, reason: requested.append((name, reason)))
    flask_app = App(__name__)
    blueprint = trigger.blueprint()
    assert blueprint is not None
    flask_app.register_blueprint(blueprint)
    yield flask_app.test_client(), requested


def _push(client: FlaskClient, branch: str, repository: str = "Acme/ERP", **flags: bool) -> Any:
    body = json.dumps({"ref": f"refs/heads/{branch}", "repository": {"full_name": repository}, **flags}).encode()
    signature = "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
    headers = {"X-Hub-Signature-256": signature, "X-GitHub-Event": "push"}
    return client.post("/hooks/github", data=body, headers=headers, content_type="application/json").get_json()


def _linked(seen: list[str] | None = None, **options: Any) -> str:
    project = projects.create(
        repository="Acme/ERP", odoo_version="18.0", edition="community", origin="linked", user="t"
    )
    projects.change(project["id"], lambda p: {**p, "seen": seen, "options": options})
    return str(project["id"])


def test_a_new_branch_gets_a_development_instance(webhook: Any, started: list[Any]) -> None:
    client, requested = webhook
    pid = _linked(["main"], max_auto_development=1)
    live.change({"delete_after_days": 9, "project_development_demo_data": False})
    answer = _push(client, "feature-a", created=True)
    plan = _plan(started)
    assert answer["created"] == plan["name"] and plan["project"] == pid and plan["branch"] == "feature-a"
    assert plan["stage"] == "development" and plan["delete_after_days"] == 9 and plan["demo"] is False
    assert plan["created_by"] == "system" and requested == []
    project = projects.get(pid) or {}
    assert project["branches"]["feature-a"]["auto_created"] == plan["name"] and "feature-a" in project["seen"]

    # told twice (the webhook and the branch check): handled once
    assert automation.branch_created("acme/erp", "feature-a") is None and len(started) == 1
    # the project's limit: one instance created this way exists already (it is being made: counted)
    _instance("erp-dev", "development", "Acme/ERP", "feature-a", PROJECT=pid)
    projects.record_branch(pid, "feature-a", auto_created="erp-dev")
    assert _push(client, "feature-b", created=True)["created"] is None and len(started) == 1
    assert "feature-b" in (projects.get(pid) or {})["seen"]
    # a branch someone made staging before pushing it: created by hand
    projects.change(pid, lambda p: {**p, "options": {}})
    projects.record_branch(pid, "release", stage="staging")
    assert automation.branch_created("acme/erp", "release") is None
    # switched off for the project
    projects.change(pid, lambda p: {**p, "options": {"auto_development": False}})
    assert automation.branch_created("acme/erp", "feature-c") is None and len(started) == 1


def test_a_new_branch_gets_the_branchs_own_odoo_version(started: list[Any]) -> None:
    pid = _linked(["main"])
    assert automation.branch_created("acme/erp", "feature-a") is not None
    assert _plan(started)["version"] == "18.0"  # the project's
    projects.record_branch(pid, "feature-b", odoo_version="19.0")  # chosen before the branch reached the panel
    assert automation.branch_created("acme/erp", "feature-b") is not None
    assert _plan(started)["version"] == "19.0"


def test_a_new_branch_gets_the_version_of_its_modules(started: list[Any], monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo.instances import odoo
    from sudoo.projects import module_versions

    pid = _linked(["main"])
    HEADS["https://github.com/Acme/ERP"] = {"main": "a" * 40, "v20-work": "b" * 40, "mixed": "c" * 40}
    found = {"b" * 40: {"car_rent": {"path": "car_rent", "version": "20.0.1.0.0", "name": "Car rent"}},
             "c" * 40: {"x": {"path": "x", "version": "20.0.1.0.0"}, "y": {"path": "y", "version": "17.0.1.0.0"}}}  # fmt: skip
    monkeypatch.setattr(module_versions, "_read", lambda repository, sha: found[sha])
    monkeypatch.setattr(odoo, "versions", lambda: ["17.0", "18.0", "20.0"])
    assert automation.branch_created("acme/erp", "v20-work") is not None
    plan = _plan(started)
    assert plan["version"] == "20.0" and "car_rent" in plan["version_note"]
    assert (projects.get(pid) or {})["branches"]["v20-work"]["odoo_version"] == "20.0"  # its next instances too
    assert automation.branch_created("acme/erp", "mixed") is not None
    plan = _plan(started)
    assert plan["version"] == "18.0" and "different Odoo versions" in plan["version_note"]
    assert "odoo_version" not in (projects.get(pid) or {})["branches"]["mixed"]


def test_the_first_look_creates_nothing(started: list[Any]) -> None:
    pid = _linked(None)
    HEADS["https://github.com/Acme/ERP"] = {"main": "a" * 40, "old-1": "b" * 40, "old-2": "c" * 40}
    assert automation.sync(projects.get(pid) or {}) == {"created": [], "deleted": []}
    assert (projects.get(pid) or {})["seen"] == ["main", "old-1", "old-2"] and started == []
    HEADS["https://github.com/Acme/ERP"]["new"] = "d" * 40
    assert automation.sync(projects.get(pid) or {})["created"] == ["new"]
    assert _plan(started)["branch"] == "new"
    # a webhook for a project never looked at: the other branches are known, the new one gets its instance
    other = projects.create(repository="Acme/Shop", odoo_version="18.0", edition="community", origin="adopted",
                            user="t")  # fmt: skip
    HEADS["https://github.com/Acme/Shop"] = {"main": "a" * 40, "hotfix": "e" * 40}
    assert automation.branch_created("acme/shop", "hotfix") is not None
    assert (projects.get(other["id"]) or {})["seen"] == ["hotfix", "main"]


def test_a_deleted_branch_archives_or_deletes_by_the_projects_option(webhook: Any, started: list[Any]) -> None:
    client, requested = webhook
    pid = _linked(["main", "qa", "feature", "keepme"], branch_deleted="delete")
    _instance("erp-main", "production", "Acme/ERP", "main", PROJECT=pid)
    _instance("erp-stage", "staging", "Acme/ERP", "qa", PROJECT=pid)
    _instance("erp-dev", "development", "Acme/ERP", "feature", PROJECT=pid)
    assert _push(client, "feature", deleted=True)["branch_deleted"] == ["erp-dev:delete"]
    assert started[-1][:2] == ("erp-dev", operations.delete) and requested == []
    assert STATE.get("erp-dev")["branch_missing"] is True
    automation.branch_deleted("acme/erp", "qa")
    assert started[-1][:2] == ("erp-stage", automation.archive)  # staging: archived, never deleted for this
    assert automation.branch_deleted("acme/erp", "main") == ["erp-main:keep"]  # production: only marked
    assert len(started) == 2
    # the branch check finds deleted branches too; a branch without instances is forgotten
    HEADS["https://github.com/Acme/ERP"] = {"main": "a" * 40}
    assert automation.sync(projects.get(pid) or {})["deleted"] == ["keepme"]
    assert "keepme" not in (projects.get(pid) or {})["seen"]
    projects.change(pid, lambda p: {**p, "options": {"branch_deleted": "keep"}, "seen": ["main", "feature"]})
    assert automation.branch_deleted("acme/erp", "feature") == ["erp-dev:keep"] and len(started) == 2


def test_archiving_backs_up_and_switches_off(monkeypatch: pytest.MonkeyPatch) -> None:
    from pathlib import Path

    from sudoo.web.v1 import resources

    done: list[str] = []

    def backup(job: Job, name: str) -> list[Path]:
        done.append(f"backup {name}")
        return [Path(f"/backups/{name}__erp_dev__20261221__manual.zip")]

    monkeypatch.setattr(operations, "backup", backup)
    monkeypatch.setattr(operations, "switch_off", lambda job, name: done.append(f"off {name}"))
    automation.archive(Job("erp-dev", "Archive", "stop", "t"), "erp-dev", "feature")
    archived = STATE.get("erp-dev")["archived"]
    assert done == ["backup erp-dev", "off erp-dev"] and archived["branch"] == "feature"
    assert archived["backup"] == "erp-dev__erp_dev__20261221__manual.zip"
    # the instance's page shows it (with the backup to download) only while the branch is gone
    assert resources._archived("erp-dev", STATE.get("erp-dev")) is None
    STATE.update("erp-dev", branch_missing=True)
    assert resources._archived("erp-dev", STATE.get("erp-dev")) == {"at": archived["at"], "backup": archived["backup"]}


def test_a_listing_that_could_not_be_read_never_archives_or_deletes(started: list[Any]) -> None:
    pid = _linked(["main", "feature"], branch_deleted="delete")
    _instance("erp-main", "production", "Acme/ERP", "main", PROJECT=pid)
    _instance("erp-dev", "development", "Acme/ERP", "feature", PROJECT=pid)
    # GitHub cannot be read by any way (HEADS knows no address): nothing is done, the known branches stay
    for _ in range(2):
        assert automation.sync(projects.get(pid) or {}) == {"created": [], "deleted": []}
    project = projects.get(pid) or {}
    assert started == [] and project["seen"] == ["main", "feature"]
    assert not STATE.get("erp-dev").get("branch_missing") and not STATE.get("erp-main").get("branch_missing")
    listed, facts = branches.listing(project, refresh=True)
    assert facts["error"] == "not found"
    assert {b["name"]: b["on_github"] for b in listed} == {"main": None, "feature": None}
    # an answer with no branches at all, where branches were seen: not taken as "every branch deleted" either
    HEADS["https://github.com/Acme/ERP"] = {}
    assert automation.sync(projects.get(pid) or {}) == {"created": [], "deleted": []} and started == []


def test_a_deleted_branch_leaves_the_list_with_its_last_instance() -> None:
    pid = _linked(["main", "feature"])
    projects.record_branch(pid, "feature", stage="staging")
    _instance("erp-dev", "development", "Acme/ERP", "feature", PROJECT=pid)
    HEADS["https://github.com/Acme/ERP"] = {"main": "a" * 40}
    listed, _ = branches.listing(projects.get(pid) or {}, refresh=True)
    assert {b["name"]: b["on_github"] for b in listed} == {"main": True, "feature": False}  # its instance is there
    shutil.rmtree(store.folder("erp-dev"))  # the instance is deleted: the branch goes (its record stays, harmless)
    listed, _ = branches.listing(projects.get(pid) or {}, refresh=True)
    assert [b["name"] for b in listed] == ["main"]
    HEADS.clear()  # while the repository cannot be read, every branch with a recorded stage is shown
    listed, _ = branches.listing(projects.get(pid) or {}, refresh=True)
    assert {b["name"]: b["on_github"] for b in listed} == {"feature": None}


def test_an_archive_made_before_its_backup_was_recorded_finds_it_when_certain() -> None:
    from sudoo.web.v1 import resources

    _instance("erp-dev", "development", "Acme/ERP", "feature")
    folder = settings.backups_dir
    folder.mkdir(parents=True, exist_ok=True)
    at = time.time()

    def made(stamp: str, kind: str, ago: float) -> str:
        file = folder / f"erp-dev__erp_dev__{stamp}__{kind}.zip"
        file.write_bytes(b"zip")
        os.utime(file, (at - ago, at - ago))
        return file.name

    STATE.update("erp-dev", branch_missing=True, archived={"branch": "feature", "at": at})
    assert resources._archived("erp-dev", STATE.get("erp-dev")) == {"at": at, "backup": None}  # none: the Backups tab
    made("20261201-010000", "manual", 5 * 86400)  # days before: not the archive's
    made("20261221-020000", "daily", 120)  # not a manual backup
    assert resources._archived("erp-dev", STATE.get("erp-dev"))["backup"] is None
    found = made("20261221-030000", "manual", 300)
    assert resources._archived("erp-dev", STATE.get("erp-dev"))["backup"] == found


def test_a_push_to_staging_rebuilds_it_from_production(webhook: Any, started: list[Any]) -> None:
    pid = _linked(["main", "qa"])
    _instance("erp-main", "production", "Acme/ERP", "main", PROJECT=pid)
    _instance("erp-stage", "staging", "Acme/ERP", "qa", PROJECT=pid)
    triggers.request_update("erp-stage", "push to acme/erp qa")
    assert started[-1][:2] == ("erp-stage", staging.rebuild)
    projects.change(pid, lambda p: {**p, "options": {"staging_on_push": "keep_data"}})
    triggers.request_update("erp-stage", "push to acme/erp qa")
    assert started[-1][:2] == ("erp-stage", operations.update_code)
    triggers.request_update("erp-main", "push")  # production: the usual (safe) update
    assert started[-1][:2] == ("erp-main", operations.update_code)


# ---------------------------------------------------------------- access: narrower grants stay narrow


def _maintainer(app: Flask) -> Client:
    if accounts.get("projmaint") is None:
        accounts.create("projmaint", "maintainer", "lilac-harbor-quill-91")
    return sign_in(app, "projmaint", "lilac-harbor-quill-91")


def _support(monkeypatch: pytest.MonkeyPatch, scope: dict[str, Any]) -> dict[str, Any]:
    """Sudoo.sh support's synthetic user under a grant with `scope`, the support package's answers stood in for."""
    from types import SimpleNamespace

    from sudoo import roles
    from sudoo.premium import stubs

    def level_in(user: Any, project: Any, branch: Any) -> str:
        if project is None:
            return "admin" if scope.get("all") else "none"
        if branch and access.branch_access(project, branch).get("restricted"):
            return "none"
        return "admin" if str(project.get("id")) in {str(p["id"]) for p in scope.get("projects") or ()} else "none"

    hooks = SimpleNamespace(
        grant_of=lambda user: {"id": "g1", "level": "admin", "scope": scope},
        permissions=lambda user: roles.permissions("admin"),
        level_in=level_in,
        chosen_instance=lambda user, name: name in (scope.get("instances") or ()),
    )
    monkeypatch.setattr(stubs, "support", lambda: hooks)
    return {"name": "Sudoo.sh support (Sam)", "role": "admin", "support": {"grant": "g1", "level": "admin"}}


def test_a_support_grant_for_some_projects_does_not_open_instances_outside_every_project(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pid = _linked(["main"])
    _instance("erp-main", "production", "Acme/ERP", "main", PROJECT=pid)
    _instance("plain-one", None, None)
    user = _support(monkeypatch, {"projects": [{"id": pid}]})
    assert access.allowed_instance(user, "instances.credentials", "erp-main")
    for permission in ("instances.view", "instances.credentials", "instances.shell", "instances.operate"):
        assert not access.allowed_instance(user, permission, "plain-one"), permission
    assert access.instance_refusal(user, "instances.credentials", "plain-one") == (404, "This instance does not exist.")
    assert access.visible_instances(user, ["erp-main", "plain-one"]) == ["erp-main"]
    assert access.refusal(user, "instances.create", None) is not None  # no new instance outside every project
    assert access.refusal(user, "projects.manage", None) is not None  # nor a new project
    # an instance the grant names itself, and a grant for everything, still open it
    user = _support(monkeypatch, {"projects": [{"id": pid}], "instances": ["plain-one"]})
    assert access.allowed_instance(user, "instances.credentials", "plain-one")
    user = _support(monkeypatch, {"all": True})
    assert access.allowed_instance(user, "instances.credentials", "plain-one")
    assert access.refusal(user, "instances.create", None) is None


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "notifications"),
        ("PATCH", "notifications/abc"),
        ("POST", "notifications/abc/signing-secret"),
        ("POST", "workspace-token"),
        ("POST", "connect-repository"),
        ("PUT", "status/public"),
    ],
)
def test_support_sets_up_nothing_that_stays_after_its_access(
    app: Flask, monkeypatch: pytest.MonkeyPatch, method: str, path: str
) -> None:
    from sudoo.web import security

    pid = _linked(["main"])
    user = _support(monkeypatch, {"projects": [{"id": pid}]})
    answer = app.test_client().open(
        f"/api/v1/projects/{pid}/{path}", method=method, json={}, environ_overrides={security.SUPPORT_ENVIRON: user}
    )
    assert answer.status_code == 403 and "support" in answer.get_json()["detail"], answer.get_json()


def test_connecting_a_repository_needs_access_to_the_branch_it_joins(app: Flask, started: list[Any]) -> None:
    client, headers = _maintainer(app)
    pid = _linked(["main"])
    _instance("plain-one", None, None)
    projects.change(pid, lambda p: {**p, "access": {"mode": "restricted",
                                                    "grants": [{"type": "user", "id": "admin1", "level": "admin"}]}})  # fmt: skip
    access.forget_restrictions()
    body = {"repo": "https://github.com/Acme/ERP", "branch": "main"}
    answer = client.post("/api/v1/instances/plain-one/actions/connect-repository", json=body, headers=headers)
    assert answer.status_code == 404, answer.get_json()
    assert started == []
    projects.change(pid, lambda p: {**p, "access": {}})
    access.forget_restrictions()
    answer = client.post("/api/v1/instances/plain-one/actions/connect-repository", json=body, headers=headers)
    assert answer.status_code == 202, answer.get_json()


def test_an_admin_hidden_from_a_restricted_branch_cannot_change_its_rule(app: Flask, admin: Client) -> None:
    if accounts.get("projadmin") is None:
        accounts.create("projadmin", "admin", "amber-willow-sonnet-63")
    client, headers = sign_in(app, "projadmin", "amber-willow-sonnet-63")
    pid = _linked(["main", "qa"])
    rule = {"restricted": True, "grants": [{"type": "user", "id": "admin1", "level": "admin"}]}
    qa_rule = {"restricted": False, "grants": [{"type": "user", "id": "projmaint", "level": "view"}]}
    projects.change(pid, lambda p: {**p, "access": {"branches": {"main": rule, "qa": qa_rule}}})
    access.forget_restrictions()
    for branches_wanted in ({"qa": qa_rule}, {"main": {"restricted": True, "grants": [*rule["grants"],
                            {"type": "user", "id": "projadmin", "level": "admin"}]}, "qa": qa_rule}):  # fmt: skip
        proof = authorized(
            client, "projadmin", "amber-willow-sonnet-63", branches=branches_wanted
        )  # so the refusal is the rule
        answer = client.put(f"/api/v1/projects/{pid}/access", json=proof, headers=headers)
        assert answer.status_code == 403, answer.get_json()
        assert (projects.get(pid) or {})["access"]["branches"] == {"main": rule, "qa": qa_rule}
        assert access.level({"name": "projadmin", "role": "admin"}, projects.get(pid), "main") == "none"
    # a branch they do see stays theirs to change, and a super admin may change any
    proof = authorized(client, "projadmin", "amber-willow-sonnet-63", branches={"main": rule})
    answer = client.put(f"/api/v1/projects/{pid}/access", json=proof, headers=headers)
    assert answer.status_code == 200, answer.get_json()
    a_client, a_headers = admin
    answer = a_client.put(
        f"/api/v1/projects/{pid}/access",
        json=authorized(a_client, "admin1", ADMIN_PASSWORD, branches={}),
        headers=a_headers,
    )
    assert answer.status_code == 200, answer.get_json()
    access.forget_restrictions()


def test_an_automatic_copy_counts_api_tokens_and_support_grants(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from sudoo import api_tokens

    pid = _linked(["main", "qa"])
    restricted = {"branches": {"main": {"restricted": True, "grants": [{"type": "user", "id": "admin1",
                                                                         "level": "admin"}]}}}  # fmt: skip
    projects.change(pid, lambda p: {**p, "access": restricted})
    access.forget_restrictions()
    project = projects.get(pid) or {}
    monkeypatch.setattr(accounts, "all_users", lambda: {"admin1": {"role": "super_admin"}})
    tokens: list[dict[str, Any]] = []
    monkeypatch.setattr(api_tokens, "all_tokens", lambda: tokens)  # only this test's tokens
    assert access.copy_reveals(project, "main", "qa") == []
    tokens.append({"id": "a1b2c3d4e5f6", "name": "orphan copy", "scope": "write", "created_by": "someone-deleted"})
    assert access.copy_reveals(project, "main", "qa") == ["api:orphan copy"]
    tokens.clear()
    from sudoo.premium import stubs

    user = _support(monkeypatch, {"projects": [{"id": pid}]})
    hooks = stubs.support()
    hooks.active_users = lambda: [user]
    assert access.copy_reveals(project, "main", "qa") == ["Sudoo.sh support (Sam)"]
    access.forget_restrictions()


def test_jobs_of_an_instance_this_server_does_not_know_go_only_to_who_sees_everything() -> None:
    from sudoo.core.events import Event
    from sudoo.web.v1 import events as live_events

    pid = _linked(["main"])
    _instance("erp-main", "production", "Acme/ERP", "main", PROJECT=pid)
    projects.change(pid, lambda p: {**p, "access": {"mode": "restricted"}})
    access.forget_restrictions()
    viewer = {"name": "projviewer", "role": "viewer"}
    shown = {"id": "elsewhere01", "status": "running", "steps": []}
    event = Event(1, "job", "elsewhere01", shown, time.time())
    assert live_events.for_caller(viewer, event, shown) is None  # another server's job, its instance unknown
    named = {**shown, "instance": "erp-main"}
    assert live_events.for_caller(viewer, event, named) is None
    admin_user = {"name": "admin1", "role": "super_admin"}
    assert live_events.for_caller(admin_user, event, shown) == shown
    # the technical log of a job is never published, whatever it writes
    job = Job("erp-main", "update", "update", "t")
    published: list[Any] = []
    from sudoo.core import events as core_events

    original = core_events.publish
    core_events.publish = lambda *args, **_: published.append(args)  # type: ignore[assignment]
    try:
        job.write("cloning git@github.com:Acme/ERP\n")
    finally:
        core_events.publish = original  # type: ignore[assignment]
    assert published == []
    projects.change(pid, lambda p: {**p, "access": {}})
    access.forget_restrictions()


def test_the_jobs_of_an_instance_that_is_gone_are_for_who_sees_its_project(monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo.core import jobs as job_list

    pid = _linked(["main"])
    _instance("erp-main", "production", "Acme/ERP", "main", PROJECT=pid)
    viewer, chief = {"name": "projviewer", "role": "viewer"}, {"name": "admin1", "role": "super_admin"}
    made = job_list.start("erp-main", "Delete", "delete", lambda job: None)
    assert made.scope == [pid, "main"]
    while made.finished is None:
        time.sleep(0.01)
    shutil.rmtree(store.folder("erp-main"), ignore_errors=True)
    assert access.sees_instance(viewer, "erp-main")
    projects.change(pid, lambda p: {**p, "access": {"mode": "restricted"}})
    access.forget_restrictions()
    try:
        assert access.visible_instances(viewer, ["erp-main"]) == [] and not access.sees_instance(viewer, "erp-main")
        assert (access.instance_refusal(viewer, "instances.view", "erp-main") or (0,))[0] == 404
        assert access.sees_instance(chief, "erp-main")
        # kept with the job's record too, for the panel's other processes
        monkeypatch.setattr(job_list, "JOBS", type(job_list.JOBS)())
        monkeypatch.setattr(job_list, "_scopes", (0.0, {}))
        monkeypatch.setattr(job_list, "_me", lambda: "another process")
        assert job_list.last_scope("erp-main") == [pid, "main"]
        other = projects.create(
            repository="Acme/Second", odoo_version="18.0", edition="community", origin="linked", user="t"
        )
        projects.change(other["id"], lambda p: {**p, "access": {"mode": "restricted"}})
        projects.remove(pid)  # the project is gone too
        access.forget_restrictions()
        assert not access.sees_instance(viewer, "erp-main") and access.sees_instance(chief, "erp-main")
    finally:
        access.forget_restrictions()


# ---------------------------------------------------------------- plain projects: no instance outside a project


def test_a_plain_project_has_no_repository_and_no_github_operation_reaches_it(admin: Client) -> None:
    client, headers = admin
    made = client.post(
        "/api/v1/projects",
        json={"kind": "plain", "name": "Lab", "odoo_version": "18.0", "edition": "community"},
        headers=headers,
    )
    assert made.status_code == 201
    data = made.get_json()["data"]
    assert data["kind"] == "plain" and data["repository"] is None and data["name"] == "Lab"
    project = projects.get(data["id"])
    assert project and projects.is_plain(project) and projects.no_repository(project) and project["repository_id"] == ""
    assert projects.by_repository("acme/erp") is None  # an empty repository id never matches a real one
    assert (
        client.post(
            "/api/v1/projects", json={"kind": "plain", "name": " lab ", "odoo_version": "18.0"}, headers=headers
        ).status_code
        == 409
    )  # names are unique as for every project
    assert (
        client.post(
            "/api/v1/projects", json={"kind": "plain", "name": "", "odoo_version": "18.0"}, headers=headers
        ).status_code
        == 400
    )
    refused = client.post(f"/api/v1/projects/{data['id']}/github/check", headers=headers)
    assert refused.status_code == 409 and "no code repository" in refused.get_data(as_text=True)


def test_a_new_plain_instance_asks_for_a_project_or_makes_one(admin: Client, started: list[Any]) -> None:
    client, headers = admin
    lab = projects.create_plain(name="Lab", odoo_version="18.0", user="t")
    body = {"version": "18.0", "edition": "community"}
    assert client.post("/api/v1/instances", json={**body, "project": lab["id"]}, headers=headers).status_code == 202
    assert _plan(started)["project"] == lab["id"]
    assert client.post("/api/v1/instances", json={**body, "new_project": "Fresh"}, headers=headers).status_code == 202
    fresh = projects.get(_plan(started)["project"])
    assert fresh and projects.is_plain(fresh) and fresh["name"] == "Fresh"
    both = {**body, "project": lab["id"], "new_project": "Other"}
    assert client.post("/api/v1/instances", json=both, headers=headers).status_code == 400
    taken = {**body, "new_project": "lab"}
    assert client.post("/api/v1/instances", json=taken, headers=headers).status_code == 409
    missing = {**body, "project": "no-such"}
    assert client.post("/api/v1/instances", json=missing, headers=headers).status_code == 404
    repo = projects.create(repository="Acme/Shop", odoo_version="18.0", edition="community", origin="linked", user="t")
    assert client.post("/api/v1/instances", json={**body, "project": repo["id"]}, headers=headers).status_code == 404


def test_a_project_made_for_an_instance_that_is_refused_is_not_left_behind(
    admin: Client, started: list[Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, headers = admin

    def refuse(*args: Any, **kwargs: Any) -> None:
        raise quotas.QuotaError("Too many instances.", 429)

    monkeypatch.setattr(quotas, "claim", refuse)
    before = {p["id"] for p in projects.all_projects()}
    body = {"version": "18.0", "edition": "community", "new_project": "Never"}
    assert client.post("/api/v1/instances", json=body, headers=headers).status_code == 429
    assert {p["id"] for p in projects.all_projects()} == before


def test_loose_instances_gather_in_one_sandbox_once_and_nothing_else_changes(admin: Client, started: list[Any]) -> None:
    client, headers = admin
    _instance("plain-one", None, None)
    _instance("erp-stage", None, None)
    _instance("erp-main", "production", "Acme/ERP")
    adopt.adopt()
    before = {n: store.read_env(n) for n in ("plain-one", "erp-stage", "erp-main")}
    assert {projects.get(before[n]["PROJECT"])["name"] for n in ("plain-one", "erp-stage")} == {
        "plain-one",
        "erp-stage",
    }
    storage().delete(adopt.FLAGS, adopt.CHOICE)
    offer = client.get("/api/v1/projects").get_json()["meta"]["sandbox_offer"]
    assert offer == ["erp-stage", "plain-one"]  # the one-time choice is offered to someone who manages projects
    answer = client.post("/api/v1/projects/sandbox", headers=headers)
    assert answer.status_code == 200
    result = answer.get_json()["data"]
    assert sorted(result["moved"]) == ["erp-stage", "plain-one"] and len(result["removed"]) == 2
    sandbox = projects.get(result["project"])
    assert sandbox and sandbox["name"] == "Sandbox" and projects.is_plain(sandbox)
    assert projects.instances(sandbox["id"]) == ["erp-stage", "plain-one"]
    after = {n: store.read_env(n) for n in before}
    assert after["erp-main"] == before["erp-main"]  # an instance of a repository stays in its project
    for name in ("plain-one", "erp-stage"):
        assert {k: v for k, v in after[name].items() if k != "PROJECT"} == {
            k: v for k, v in before[name].items() if k != "PROJECT"
        }
        assert store.exists(name)  # nothing was deleted
    assert started == []  # and nothing restarted
    snapshot = storage().all(projects.COLLECTION)
    again = client.post("/api/v1/projects/sandbox", headers=headers).get_json()["data"]
    assert again["moved"] == [] and storage().all(projects.COLLECTION) == snapshot
    assert client.get("/api/v1/projects").get_json()["meta"]["sandbox_offer"] == []  # made once: not offered again
    storage().delete(adopt.FLAGS, adopt.CHOICE)


def test_keeping_the_loose_instances_apart_ends_the_offer_and_moves_nothing(admin: Client, viewer: Client) -> None:
    client, headers = admin
    _instance("plain-one", None, None)
    adopt.adopt()
    storage().delete(adopt.FLAGS, adopt.CHOICE)
    assert client.get("/api/v1/projects").get_json()["meta"]["sandbox_offer"] == ["plain-one"]
    seen, _ = viewer
    assert seen.get("/api/v1/projects").get_json()["meta"]["sandbox_offer"] == []  # not for those who cannot decide
    before = store.read_env("plain-one")["PROJECT"]
    assert client.post("/api/v1/projects/sandbox", json={"keep": True}, headers=headers).status_code == 200
    assert store.read_env("plain-one")["PROJECT"] == before
    assert client.get("/api/v1/projects").get_json()["meta"]["sandbox_offer"] == []
    assert client.post("/api/v1/projects/sandbox", headers=headers).get_json()["data"]["moved"] == []  # choice made
    storage().delete(adopt.FLAGS, adopt.CHOICE)


def test_the_sandbox_choice_is_for_projects_managers_only(viewer: Client) -> None:
    client, headers = viewer
    assert client.post("/api/v1/projects/sandbox", headers=headers).status_code == 403


# ---------------------------------------------------------------- resource figures: administrators only, switchable


@pytest.fixture(scope="module")
def role_admin(app: Flask) -> Client:
    accounts.create("figadmin", "admin", "ember-glacier-orchid-71")
    return sign_in(app, "figadmin", "ember-glacier-orchid-71")


def _measured(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    from sudoo.instances import metrics

    monkeypatch.setitem(metrics.INSTANCES, name, {"running": True, "cpu_percent": 41.5, "memory_bytes": 123456789})
    monkeypatch.setattr(metrics, "SERVER", {"cpu_percent": 33.0, "memory_percent": 44.0})


def test_resource_figures_reach_administrators_only(
    admin: Client, role_admin: Client, developer: Client, viewer: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    _instance("erp-main", "production", "Acme/ERP", "main")
    _measured(monkeypatch, "erp-main")
    for who, may in ((admin, True), (role_admin, True), (developer, False), (viewer, False)):
        client, _ = who
        answer = client.get("/api/v1/server")  # the server itself: only those who manage it (403 for the others)
        assert answer.status_code == (200 if may else 403)
        if may:
            assert answer.get_json()["data"]["figures"] is True and answer.get_json()["data"]["metrics"] is not None
        shown = client.get("/api/v1/metrics").get_json()["data"]
        assert shown["figures"] is may and (shown["server"] != {}) is may and (shown["instances"] != {}) is may
        assert client.get("/api/v1/metrics/history").status_code == (200 if may else 403)
        assert client.get("/api/v1/instances/erp-main/metrics").status_code == (200 if may else 403)
        listed = {i["name"]: i for i in client.get("/api/v1/instances").get_json()["data"]}
        one = client.get("/api/v1/instances/erp-main").get_json()["data"]
        for shown in (listed["erp-main"], one):
            assert (shown["usage"] is not None) is may
            assert not may or shown["usage"]["cpu_percent"] == 41.5


def test_the_setting_off_hides_the_figures_from_administrators_too(
    admin: Client, role_admin: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    _instance("erp-main", "production", "Acme/ERP", "main")
    _measured(monkeypatch, "erp-main")
    live.change({"show_resource_figures": False})
    for client, _ in (admin, role_admin):
        server = client.get("/api/v1/server").get_json()["data"]
        assert server["figures"] is False and server["metrics"] is None
        shown = client.get("/api/v1/metrics").get_json()["data"]
        assert shown["figures"] is False and shown["server"] == {} and shown["instances"] == {}
        for path in ("/api/v1/metrics/history", "/api/v1/instances/erp-main/metrics"):
            assert client.get(path).status_code == 403
        assert client.get("/api/v1/instances/erp-main").get_json()["data"]["usage"] is None
    live.change({"show_resource_figures": True})
    assert admin[0].get("/api/v1/metrics/history").status_code == 200


def test_the_live_stream_carries_figures_only_to_who_may_see_them() -> None:
    from sudoo.core.events import Event
    from sudoo.web.v1 import events as live_events

    metrics_data = {"at": 1, "server": {"cpu_percent": 5}, "instances": {"a": {"cpu_percent": 9}}}
    instance_data = {"name": "a", "status": "running", "usage": {"cpu_percent": 9, "memory_bytes": 1}}
    metrics_event, instance_event = Event(1, "metrics", "", metrics_data), Event(2, "instance", "a", instance_data)
    super_admin = {"name": "x", "role": "super_admin"}
    administrator = {"name": "y", "role": "admin"}
    developer = {"name": "z", "role": "developer"}
    for who in (super_admin, administrator):
        assert live_events.for_caller(who, metrics_event, metrics_data) == metrics_data
        assert live_events.for_caller(who, instance_event, instance_data) == instance_data
        assert live_events._same_for_everyone(who, metrics_event)
    assert live_events.for_caller(developer, metrics_event, metrics_data) == {
        **metrics_data,
        "server": None,
        "instances": {},
    }
    assert live_events.for_caller(developer, instance_event, instance_data)["usage"] is None
    assert not live_events._same_for_everyone(developer, metrics_event)  # not the shared frame: figures are cut
    job = Event(3, "build", "k", {"x": 1})
    assert live_events._same_for_everyone(developer, job) == access.sees_everything(developer)
    live.change({"show_resource_figures": False})
    assert live_events.for_caller(administrator, metrics_event, metrics_data)["server"] is None
    assert not live_events._same_for_everyone(super_admin, instance_event)
    live.change({"show_resource_figures": True})


def test_who_may_see_figures_is_decided_by_role_never_by_a_token_scope_alone() -> None:
    assert access.figures_allowed({"name": "a", "role": "super_admin"})
    assert access.figures_allowed({"name": "a", "role": "admin"})
    for role in ("developer", "viewer", "operator", ""):
        assert not access.figures_allowed({"name": "a", "role": role})
    assert not access.figures_allowed(None)
    assert not access.figures_allowed({"name": "a", "role": "admin", "support": True})  # Sudoo.sh support never


def test_switching_branch_needs_access_to_the_branch_it_joins(app: Flask, started: list[Any]) -> None:
    client, headers = _maintainer(app)
    pid = _linked(["main", "qa", "secret"])
    _instance("plain-one", "development", "Acme/ERP", PROJECT=pid)
    rule = {"restricted": True, "grants": [{"type": "user", "id": "admin1", "level": "admin"}]}
    projects.change(pid, lambda p: {**p, "access": {"branches": {"secret": rule}}})
    access.forget_restrictions()
    url = "/api/v1/instances/plain-one/actions/switch-branch"
    answer = client.post(url, json={"branch": "secret"}, headers=headers)
    assert answer.status_code == 404, answer.get_json()  # a branch hidden from them is not joined
    assert started == []
    locked = {"by": "admin1", "at": 1, "allow": []}
    projects.change(pid, lambda p: {**p, "access": {"locks": {"qa": locked}}})
    access.forget_restrictions()
    answer = client.post(url, json={"branch": "qa"}, headers=headers)
    assert answer.status_code == 403, answer.get_json()  # nor one that is locked against them
    assert started == []
    projects.change(pid, lambda p: {**p, "access": {}})
    access.forget_restrictions()
    answer = client.post(url, json={"branch": "qa"}, headers=headers)
    assert answer.status_code == 202, answer.get_json()  # an open branch is still theirs to switch to
