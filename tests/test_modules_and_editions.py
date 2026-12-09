"""Modules-only starter data, the edition of a template, several Odoo versions in the module picker's list of apps
(GET /odoo-apps), and Enterprise modules refused for a Community instance. Odoo never runs."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from flask.testing import FlaskClient

from sudoo import projects, starter_data
from sudoo.config import live
from sudoo.core import jobs
from sudoo.core.jobs import Job
from sudoo.instances import odoo_apps
from sudoo.limits import quotas
from sudoo.starter_data import load
from sudoo.storage import storage

Client = tuple[FlaskClient, dict[str, str]]


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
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


# ---------------------------------------------------------------- modules only


def test_a_modules_only_template_installs_modules_and_creates_no_records(monkeypatch: pytest.MonkeyPatch) -> None:
    template = starter_data.cleaned({"name": "Sales apps", "content": "modules_only", "modules": ["sale_management"]})
    assert template["content"] == "modules_only" and template["records"] == [] and template["edition"] == ""
    shown = starter_data.preview(template)
    assert [step["kind"] for step in shown["steps"]] == ["modules"] and shown["ok"]
    ran: list[list[str]] = []
    scripts: list[str | None] = []

    def run(self: Job, command: list[str], timeout: int = 0, input: str | None = None) -> None:  # noqa: A002
        ran.append(command)
        scripts.append(input)

    monkeypatch.setattr(Job, "run", run)
    monkeypatch.setattr(Job, "step", lambda self, text: None)
    monkeypatch.setattr(Job, "note", lambda self, text: None)
    load.apply(Job("x", "Create instance", "create", "t"), "x", "x", {"id": "m", "name": "Sales apps", **template})
    assert len(ran) == 1 and "sale_management" in ran[0] and scripts == [None]  # no odoo shell script: no records


@pytest.mark.parametrize(
    ("change", "where"),
    [
        ({"records": [{"model": "res.partner", "values": {"name": "A"}}]}, "records"),
        ({"modules": []}, "modules"),
        ({"content": "nothing"}, "content"),
    ],
)
def test_a_modules_only_template_needs_modules_and_no_records(change: dict[str, Any], where: str) -> None:
    data = {"name": "Sales apps", "content": "modules_only", "modules": ["crm"], **change}
    problems = starter_data.validate(data)
    assert [problem["where"] for problem in problems if problem["where"] == where]


def test_todays_templates_stay_records_and_modules() -> None:
    assert starter_data.validate({"name": "Old", "modules": ["crm"], "records": []}) == []
    old = starter_data.cleaned({"name": "Old", "modules": ["crm"]})
    assert old["content"] == "records_and_modules" and old["edition"] == ""
    assert starter_data.SAMPLE_TEMPLATE["content"] == "records_and_modules"


# ---------------------------------------------------------------- edition


def test_an_enterprise_template_is_not_offered_for_a_community_instance() -> None:
    template = starter_data.cleaned({"name": "Helpdesk", "edition": "enterprise", "modules": ["helpdesk"]})
    assert template["edition"] == "enterprise"
    named = {"id": "helpdesk", "name": "Helpdesk", **template}
    assert starter_data.usable(named, "19.0", "community") == "Helpdesk needs an Enterprise instance."
    assert starter_data.usable(named, "19.0", "enterprise") is None
    assert starter_data.usable(named, "19.0") is None  # edition not known: not refused
    community = {"id": "crm", "name": "CRM", **starter_data.cleaned({"name": "CRM", "modules": ["crm"]})}
    assert starter_data.usable(community, "19.0", "enterprise") is None  # Community data fits every database
    rule = {"policy": "ask", "allowed": []}
    storage().put(starter_data.COLLECTION, "helpdesk", {**named, "revision": 1})
    storage().put(starter_data.COLLECTION, "crm", {**community, "revision": 1})
    assert [t["id"] for t in starter_data.choices(rule, "19.0", "community")] == ["sample", "crm"]
    assert [t["id"] for t in starter_data.choices(rule, "19.0", "enterprise")] == ["sample", "crm", "helpdesk"]
    with pytest.raises(starter_data.StarterDataError) as refused:
        starter_data.resolve(None, "", "development", "19.0", "helpdesk", "community")
    assert refused.value.status == 409 and "needs an Enterprise instance" in str(refused.value)
    assert starter_data.resolve(None, "", "development", "19.0", "helpdesk", "enterprise")["id"] == "helpdesk"


def test_the_offer_follows_the_version_too() -> None:
    template = starter_data.cleaned({"name": "Only 18", "versions": ["18.0"], "modules": ["crm"]})
    storage().put(starter_data.COLLECTION, "only-18", {"id": "only-18", **template, "revision": 1})
    rule = {"policy": "ask", "allowed": []}
    assert "only-18" in [t["id"] for t in starter_data.choices(rule, "18.0", "community")]
    assert "only-18" not in [t["id"] for t in starter_data.choices(rule, "19.0", "community")]


def test_a_community_template_cannot_name_enterprise_modules() -> None:
    problems = starter_data.validate({"name": "Mixed", "modules": ["crm", "helpdesk"]})
    assert (
        problems and problems[0]["where"] == "modules" and "helpdesk is an Enterprise module" in problems[0]["message"]
    )
    assert starter_data.validate({"name": "Mixed", "edition": "enterprise", "modules": ["crm", "helpdesk"]}) == []
    assert starter_data.validate({"name": "Mixed", "edition": "gold"})[0]["where"] == "edition"


def test_the_template_resource_says_its_content_and_edition(admin: Client) -> None:
    client, headers = admin
    answer = client.post(
        "/api/v1/starter-data",
        json={"name": "Helpdesk apps", "content": "modules_only", "edition": "enterprise", "modules": ["helpdesk"]},
        headers=headers,
    )
    assert answer.status_code == 201, answer.get_json()
    data = answer.get_json()["data"]
    assert (data["content"], data["edition"], data["records"]) == ("modules_only", "enterprise", [])
    shown = client.get("/api/v1/starter-data/sample").get_json()["data"]
    assert (shown["content"], shown["edition"]) == ("records_and_modules", "")


# ---------------------------------------------------------------- the list of apps


def test_the_apps_of_several_versions_say_where_one_is_missing(admin: Client) -> None:
    client, _ = admin
    answer = client.get("/api/v1/odoo-apps?version=15.0&version=18.0&edition=community").get_json()
    found = {app["name"]: app for app in answer["data"]}
    assert found["crm"]["missing_in"] == []
    assert found["note"]["missing_in"] == ["18.0"]  # the note app ended with 16
    assert found["project_todo"]["missing_in"] == ["15.0"]
    assert "helpdesk" not in found
    commas = client.get("/api/v1/odoo-apps?version=15.0,18.0&edition=enterprise").get_json()["data"]
    assert {"helpdesk", "knowledge"} <= {app["name"] for app in commas}
    knowledge = next(app for app in commas if app["name"] == "knowledge")
    assert knowledge["missing_in"] == ["15.0"] and knowledge["enterprise"] is True
    assert (
        client.get("/api/v1/odoo-apps?version=18.0&edition=community").get_json()["data"][0].get("missing_in") is None
    )


def test_an_app_no_chosen_version_has_is_not_listed() -> None:
    names = [app["name"] for app in odoo_apps.apps_for(["14.0", "15.0"], "enterprise")]
    assert "knowledge" not in names and "helpdesk" in names


def test_the_number_of_versions_is_a_setting(admin: Client) -> None:
    client, _ = admin
    live.change({"apps_max_versions": 2})
    ok = client.get("/api/v1/odoo-apps?version=17.0&version=18.0&edition=community")
    assert ok.status_code == 200 and ok.get_json()["meta"]["max_versions"] == 2
    many = client.get("/api/v1/odoo-apps?version=16.0&version=17.0&version=18.0&edition=community")
    assert many.status_code == 400 and "APPS_MAX_VERSIONS" in many.get_data(as_text=True)


# ---------------------------------------------------------------- creating


def test_an_enterprise_module_is_refused_for_a_community_instance(admin: Client, started: list[Any]) -> None:
    client, headers = admin
    body = {"version": "18.0", "edition": "community", "name": "picked", "modules": ["crm", "helpdesk"]}
    refused = client.post("/api/v1/instances", json=body, headers=headers)
    assert refused.status_code == 400 and started == []
    assert "helpdesk is an Enterprise module and needs an Enterprise instance." in refused.get_data(as_text=True)
