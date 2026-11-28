"""Starter data (starter_data/): templates made in the panel, checked before they are kept and before they are used,
previewed; the rules of a project's stages and branches (ask, always, lock) set by its leads; what a new instance
gets. Odoo never runs: the load step is checked through the script it would run."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient

from conftest import sign_in
from sudoo import accounts, projects, starter_data
from sudoo.config import live
from sudoo.core import jobs
from sudoo.core.jobs import Job, JobError
from sudoo.instances import planning, store
from sudoo.limits import quotas
from sudoo.repos import github
from sudoo.starter_data import load
from sudoo.storage import storage

Client = tuple[FlaskClient, dict[str, str]]

GOOD = {
    "name": "Retail demo",
    "description": "A shop with customers",
    "demo": False,
    "language": "ar_001",
    "company": {"name": "Acme Retail", "country": "SA", "currency": "SAR"},
    "modules": ["sale_management"],
    "records": [
        {"model": "res.partner", "key": "acme", "values": {"name": "Acme", "is_company": True}},
        {"model": "res.partner", "values": {"name": "Omar", "parent_id": {"ref": "acme"},
                                            "country_id": {"xmlid": "base.sa"}}},  # fmt: skip
    ],
    "versions": ["19.0"],
}


@pytest.fixture(autouse=True)
def clean(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(github, "heads", lambda address: ({"main": "a" * 40, "dev": "b" * 40}, "main", None))
    yield
    for key in list(storage().all(projects.COLLECTION)):
        projects.remove(key)
    for key in list(storage().all(starter_data.COLLECTION)):
        storage().delete(starter_data.COLLECTION, key)
    live.change(dict.fromkeys(live.overrides()))


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, Any, tuple[Any, ...]]]:
    calls: list[tuple[str, Any, tuple[Any, ...]]] = []

    def fake_start(instance: str, action: str, kind: str, fn: Any, *args: Any, user: str = "system",
                   **_: Any) -> Job:  # fmt: skip
        calls.append((instance, fn, args))
        return Job(instance, action, kind, user)

    monkeypatch.setattr(jobs, "start", fake_start)
    monkeypatch.setattr(quotas, "claim", lambda user: None)
    return calls


@pytest.fixture(scope="module")
def maintainer(app: Flask) -> Client:
    accounts.create("sdmaint", "maintainer", "harbor-quill-sienna-64")
    return sign_in(app, "sdmaint", "harbor-quill-sienna-64")


@pytest.fixture(scope="module")
def developer(app: Flask) -> Client:
    accounts.create("sddev", "developer", "lantern-moss-cobalt-29")
    return sign_in(app, "sddev", "lantern-moss-cobalt-29")


def _create(admin: Client, **values: Any) -> dict[str, Any]:
    client, headers = admin
    answer = client.post("/api/v1/starter-data", json={**GOOD, **values}, headers=headers)
    assert answer.status_code == 201, answer.get_json()
    found: dict[str, Any] = answer.get_json()["data"]
    return found


def _project() -> str:
    project = projects.create(repository="Acme/ERP", odoo_version="19.0", edition="community", origin="linked",
                              user="t")  # fmt: skip
    return str(project["id"])


def _plan(started: list[Any]) -> dict[str, Any]:
    plan: dict[str, Any] = started[-1][2][0]
    store.release_ports(plan["ports"])
    return plan


# ---------------------------------------------------------------- checking templates


def test_a_good_template_has_no_problems() -> None:
    assert starter_data.validate(GOOD) == []
    shown = starter_data.preview(GOOD)
    assert shown["ok"] and shown["models"] == {"res.partner": 2}
    assert [step["kind"] for step in shown["steps"]] == ["modules", "language", "company", "records"]


@pytest.mark.parametrize(
    ("record", "where"),
    [
        ({"model": "res.users", "values": {"name": "x", "login": "x"}}, "records[1].model"),
        ({"model": "ir.config_parameter", "values": {"key": "a", "value": "b"}}, "records[1].model"),
        ({"model": "res.groups", "values": {"name": "x"}}, "records[1].model"),
        ({"model": "res.partner", "values": {"name": "x", "create_uid": 1}}, "records[1].values.create_uid"),
        ({"model": "res.partner", "values": {"name": {"ref": "later"}}}, "records[1].values.name"),
        ({"model": "res.partner", "values": {"name": ["a"]}}, "records[1].values.name"),
        ({"model": "res.partner", "values": {"name": {"xmlid": "no dots"}}}, "records[1].values.name"),
        ({"model": "res.partner", "values": {"Name; drop": "x"}}, "records[1].values"),
        ({"model": "Res Partner", "values": {"name": "x"}}, "records[1].model"),
        ({"model": "res.partner", "values": {}}, "records[1].values"),
        ({"model": "res.partner", "values": {"name": "x"}, "key": "Bad Key"}, "records[1].key"),
        ({"model": "res.partner", "values": {"name": "x"}, "code": "print(1)"}, "records[1]"),
    ],
)
def test_templates_that_would_change_the_system_or_cannot_load_are_refused(record: dict[str, Any], where: str) -> None:
    problems = starter_data.validate({**GOOD, "records": [record]})
    assert where in [p["where"] for p in problems], problems


def test_too_many_records_and_wrong_codes_are_refused() -> None:
    live.change({"starter_data_max_records": 1})
    problems = starter_data.validate({**GOOD, "language": "Arabic", "company": {"country": "Saudi"}})
    assert {"records", "language", "company.country"} <= {p["where"] for p in problems}


def test_the_load_script_takes_the_template_only_as_data() -> None:
    template = {**GOOD, "records": [{"model": "res.partner", "values": {"name": "'); import os; os.system('x"}}]}
    script = load.script(template)
    compile(script, "<starter>", "exec")
    payload = script.split("\n", 1)[0].removeprefix("PAYLOAD = ")
    assert json.loads(eval(payload))["records"][0]["values"]["name"] == "'); import os; os.system('x"  # noqa: S307
    assert "os.system" not in script.split("\n", 1)[1]


def test_a_template_with_problems_is_never_loaded() -> None:
    job = Job("x", "Create instance", "create", "t")
    with pytest.raises(JobError):
        load.apply(job, "x", "x", {**GOOD, "records": [{"model": "res.users", "values": {"login": "a"}}]})


# ---------------------------------------------------------------- the templates page's API


def test_templates_are_made_checked_previewed_and_changed(admin: Client) -> None:
    client, headers = admin
    listed = client.get("/api/v1/starter-data").get_json()
    assert listed["data"][0]["id"] == "sample" and listed["data"][0]["builtin"] and listed["data"][0]["demo"]
    refused = client.post("/api/v1/starter-data", json={**GOOD, "records": [{"model": "res.users",
                          "values": {"login": "x"}}]}, headers=headers)  # fmt: skip
    assert refused.status_code == 400 and refused.get_json()["problems"][0]["where"] == "records[1].model"
    checked = client.post("/api/v1/starter-data/validate", json={**GOOD, "name": ""}, headers=headers).get_json()
    assert checked["data"]["ok"] is False and checked["data"]["problems"][0]["where"] == "name"
    template = _create(admin)
    assert template["id"] == "retail-demo" and template["ok"] and template["revision"] == 1
    preview = client.get("/api/v1/starter-data/retail-demo/preview").get_json()["data"]
    assert preview["models"] == {"res.partner": 2}
    changed = client.patch("/api/v1/starter-data/retail-demo", json={"demo": True, "revision": 1}, headers=headers)
    assert changed.status_code == 200 and changed.get_json()["data"]["revision"] == 2
    stale = client.patch("/api/v1/starter-data/retail-demo", json={"demo": False, "revision": 1}, headers=headers)
    assert stale.status_code == 409
    assert client.patch("/api/v1/starter-data/sample", json={"demo": False}, headers=headers).status_code == 409
    assert client.delete("/api/v1/starter-data/sample", headers=headers).status_code == 409
    events = [e["event"] for e in storage().logs(limit=20)]
    assert "starter data template created" in events and "starter data template changed" in events
    assert client.delete("/api/v1/starter-data/retail-demo", headers=headers).status_code == 204


def test_only_starter_data_managers_make_templates(admin: Client, maintainer: Client, developer: Client) -> None:
    _create(admin)
    for client, headers in (maintainer, developer):
        assert client.get("/api/v1/starter-data").status_code == 200
        assert client.post("/api/v1/starter-data", json={**GOOD, "name": "X"}, headers=headers).status_code == 403
        assert client.patch("/api/v1/starter-data/retail-demo", json={"demo": True}, headers=headers).status_code == 403
        assert client.delete("/api/v1/starter-data/retail-demo", headers=headers).status_code == 403


def test_two_edits_of_a_template_at_once_both_stay(admin: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    _create(admin)
    original = starter_data.cleaned
    other: list[threading.Thread] = []

    def slow(data: Any, current: Any = None) -> dict[str, Any]:
        if "description" in data and not other and current is not None:
            thread = threading.Thread(target=lambda: starter_data.change("retail-demo", {"demo": True}, "b"))
            other.append(thread)
            thread.start()
            time.sleep(0.2)
        return original(data, current)

    monkeypatch.setattr(starter_data, "cleaned", slow)
    starter_data.change("retail-demo", {"description": "Changed"}, "a")
    other[0].join(10)
    found = starter_data.get("retail-demo") or {}
    assert found["description"] == "Changed" and found["demo"] is True and found["revision"] == 3


# ---------------------------------------------------------------- rules and what a new instance gets


def test_leads_set_rules_and_others_pick_from_what_they_allow(
    admin: Client, developer: Client, maintainer: Client
) -> None:
    pid = _project()
    _create(admin)
    _create(admin, name="Other")
    client, headers = developer
    rule = {"stage": "development", "rule": {"policy": "lock", "template": "retail-demo"}}
    assert client.put(f"/api/v1/projects/{pid}/starter-data", json=rule, headers=headers).status_code == 403
    client, headers = maintainer  # projects.manage in the project: a lead
    answer = client.put(f"/api/v1/projects/{pid}/starter-data", json=rule, headers=headers)
    assert answer.status_code == 200, answer.get_json()
    assert answer.get_json()["data"]["stages"]["development"]["policy"] == "lock"
    choices = client.get(f"/api/v1/projects/{pid}/branches/dev/starter-data").get_json()["data"]
    assert choices["policy"] == "lock" and [c["id"] for c in choices["choices"]] == ["retail-demo"]
    assert choices["required"] and choices["source"] == "stage"
    # a branch's own rule wins over its stage's
    branch_rule = {"branch": "dev", "rule": {"policy": "ask", "allowed": ["other"]}}
    assert client.put(f"/api/v1/projects/{pid}/starter-data", json=branch_rule, headers=headers).status_code == 200
    choices = client.get(f"/api/v1/projects/{pid}/branches/dev/starter-data").get_json()["data"]
    assert choices["source"] == "branch" and [c["id"] for c in choices["choices"]] == ["other"]
    # the template's page says where it applies, and who set it
    rules = client.get("/api/v1/starter-data/retail-demo").get_json()["data"]["rules"]
    assert rules == [{"project": pid, "project_name": "ERP", "stage": "development", "policy": "lock",
                      "mandatory": True, "locked": True, "changed_by": "sdmaint", "changed_at": rules[0]["changed_at"]}]  # fmt: skip
    # a template named by a rule cannot be deleted; a rule naming a missing template is refused
    client, headers = admin
    assert client.delete("/api/v1/starter-data/retail-demo", headers=headers).status_code == 409
    bad = {"stage": "staging", "rule": {"policy": "lock"}}
    assert client.put(f"/api/v1/projects/{pid}/starter-data", json=bad, headers=headers).status_code == 400
    missing = {"stage": "staging", "rule": {"policy": "ask", "allowed": ["nope"]}}
    assert client.put(f"/api/v1/projects/{pid}/starter-data", json=missing, headers=headers).status_code == 404
    cleared = {"branch": "dev", "rule": None}
    assert client.put(f"/api/v1/projects/{pid}/starter-data", json=cleared, headers=headers).status_code == 200
    assert "dev" not in client.get(f"/api/v1/projects/{pid}/starter-data").get_json()["data"]["branches"]
    assert any(e["event"] == "starter data rule changed" for e in storage().logs(limit=20))


def test_resolve_follows_ask_always_and_lock() -> None:
    pid = _project()
    starter_data.create(GOOD, "t")
    starter_data.create({**GOOD, "name": "Other"}, "t")
    project = projects.get(pid)
    assert starter_data.resolve(project, "dev", "development", "19.0") is None  # ask, nothing picked
    assert (starter_data.resolve(project, "dev", "development", "19.0", "other") or {})["id"] == "other"
    assert starter_data.resolve(project, "dev", "development", "19.0", None) is None
    with pytest.raises(starter_data.StarterDataError):  # meant for 19.0 only
        starter_data.resolve(project, "dev", "development", "18.0", "other")
    starter_data.set_rule(pid, "t", {"policy": "always", "template": "retail-demo", "allowed": ["retail-demo"]},
                          stage="development")  # fmt: skip
    project = projects.get(pid)
    assert (starter_data.resolve(project, "dev", "development", "19.0") or {})["id"] == "retail-demo"
    with pytest.raises(starter_data.StarterDataError) as refused:
        starter_data.resolve(project, "dev", "development", "19.0", None)
    assert refused.value.status == 400
    with pytest.raises(starter_data.StarterDataError) as refused:
        starter_data.resolve(project, "dev", "development", "19.0", "other")
    assert refused.value.status == 403
    starter_data.set_rule(pid, "t", {"policy": "lock", "template": "other", "allowed": []}, branch="dev")
    project = projects.get(pid)
    assert (starter_data.resolve(project, "dev", "development", "19.0") or {})["id"] == "other"
    with pytest.raises(starter_data.StarterDataError) as refused:
        starter_data.resolve(project, "dev", "development", "19.0", "retail-demo")
    assert refused.value.status == 409
    live.change({"starter_data_enabled": False})
    assert starter_data.resolve(project, "dev", "development", "19.0") is None


def test_a_new_instance_gets_the_template_picked_and_checked(admin: Client, started: list[Any]) -> None:
    client, headers = admin
    pid = _project()
    _create(admin)
    answer = client.post(f"/api/v1/projects/{pid}/branches/dev/instances", json={"starter_data": "retail-demo"},
                         headers=headers)  # fmt: skip
    assert answer.status_code == 202, answer.get_json()
    plan = _plan(started)
    assert plan["starter_data"]["id"] == "retail-demo" and plan["starter_data"]["records"] == GOOD["records"]
    assert plan["demo"] is False  # the template says whether the database gets Odoo's sample data
    client.post(f"/api/v1/projects/{pid}/branches/dev/instances", json={"starter_data": "sample", "another": True},
                headers=headers)  # fmt: skip
    plan = _plan(started)
    assert plan["starter_data"]["id"] == "sample" and plan["demo"] is True
    starter_data.set_rule(pid, "t", {"policy": "lock", "template": "retail-demo", "allowed": []}, stage="development")
    refused = client.post(f"/api/v1/projects/{pid}/branches/dev/instances",
                          json={"starter_data": "sample", "another": True}, headers=headers)  # fmt: skip
    assert refused.status_code == 409 and len(started) == 2
    assert any(e["event"] == "instance creation refused (starter data)" for e in storage().logs(limit=10))
    # nobody picks: the locked template
    client.post(f"/api/v1/projects/{pid}/branches/dev/instances", json={"another": True}, headers=headers)
    assert _plan(started)["starter_data"]["id"] == "retail-demo"


def test_the_panel_s_own_creations_follow_the_rule() -> None:
    pid = _project()
    starter_data.create(GOOD, "t")
    switches = {"delete_after_days": 0, "auto_update": False, "auto_upgrade": False, "auto_pause": False}
    common = {"repo": "https://github.com/Acme/ERP", "branch": "dev", "version": "19.0", "edition": "community",
              "stage": "development", "user": "system", "switches": switches, "project": pid}  # fmt: skip
    plan = planning.build(**common)
    store.release_ports(plan["ports"])
    assert plan["starter_data"] is None
    starter_data.set_rule(pid, "t", {"policy": "lock", "template": "retail-demo", "allowed": []}, stage="development")
    plan = planning.build(**common)
    store.release_ports(plan["ports"])
    assert plan["starter_data"]["id"] == "retail-demo"
    plan = planning.build(**common, from_backup="x.zip")  # a backup brings its own data
    store.release_ports(plan["ports"])
    assert plan["starter_data"] is None


def test_a_rule_and_a_deletion_at_the_same_moment_never_leave_a_missing_template() -> None:
    pid = _project()
    starter_data.create(GOOD, "t")
    results: list[Any] = []
    gate = threading.Barrier(2)

    def rule() -> None:
        gate.wait()
        try:
            starter_data.set_rule(pid, "t", {"policy": "lock", "template": "retail-demo", "allowed": []},
                                  stage="staging")  # fmt: skip
            results.append("rule")
        except starter_data.StarterDataError:
            results.append("rule refused")

    def delete() -> None:
        gate.wait()
        try:
            starter_data.remove("retail-demo")
            results.append("deleted")
        except starter_data.StarterDataError:
            results.append("delete refused")

    threads = [threading.Thread(target=rule), threading.Thread(target=delete)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    named = ((projects.get(pid) or {}).get("starter_data") or {}).get("staging")
    exists = starter_data.get("retail-demo") is not None
    assert not named or exists, results  # never a rule that names a template that is gone
