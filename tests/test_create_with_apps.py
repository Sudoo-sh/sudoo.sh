"""POST /instances for a framework whose code is a set of apps: what it accepts, what it refuses, and that a refused
one leaves nothing. No job runs: starting one is recorded."""

from __future__ import annotations

import json
import shutil
from collections.abc import Iterator
from typing import Any

import pytest
from flask.testing import FlaskClient

from sudoo import engines, exposure, frameworks, projects
from sudoo.config import Settings, live, settings
from sudoo.core import jobs
from sudoo.core.jobs import Job
from sudoo.core.state import STATE
from sudoo.frameworks.base import ServerProblem
from sudoo.frameworks.frappe import FrappeFramework
from sudoo.instances import backups, built_code, capacity, planning, resources, store
from sudoo.limits import queue, quotas
from sudoo.projects import access, address
from sudoo.repos import access_check
from sudoo.storage import storage

Client = tuple[FlaskClient, dict[str, str]]
GIB = 1024**3
FRAPPE = {"name": "frappe", "url": "https://github.com/frappe/frappe", "ref": "v16.68.0"}
SHOP = {"name": "shop", "url": "https://github.com/acme/shop", "ref": "main"}


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[tuple[dict[str, Any], dict[str, Any]]]]:
    """The plan and the shown details of every creation started, with Frappe on offer."""
    found: list[tuple[dict[str, Any], dict[str, Any]]] = []

    def start(name: str, action: str, kind: str, fn: Any, plan: dict[str, Any], **more: Any) -> Job:
        store.release_ports(plan["ports"])
        found.append((plan, more["details"]))
        return Job(name, action, kind, more["user"])

    monkeypatch.setattr(jobs, "start", start)
    monkeypatch.setattr(FrappeFramework, "server_problem", lambda self: None)  # tests/frappe/test_frappe_server.py
    offered = settings.model_copy(update={"frappe_enabled": True})
    monkeypatch.setitem(frameworks._REGISTRY._made, "frappe", FrappeFramework(offered))
    before = {one["id"] for one in projects.all_projects()}
    yield found
    for one in projects.all_projects():
        if one["id"] not in before:
            projects.remove(one["id"])
    for key in list(storage().all(queue.COLLECTION)):
        storage().delete(queue.COLLECTION, key)
    storage().delete(quotas.CREATIONS, "admin1")
    live.change({"max_running_instances": None, "capacity_queue": False})


def post(client: Client, **changes: Any) -> Any:
    body = {"framework": "frappe", "version": "16", "apps": [SHOP, FRAPPE], "name": "books", **changes}
    return client[0].post("/api/v1/instances", json=body, headers=client[1])


def test_it_starts_the_creation_in_a_project_of_its_own(admin: Client, started: list[Any]) -> None:
    answer = post(admin, stage="staging")
    assert answer.status_code == 202, answer.json
    ((plan, shown),) = started
    assert (plan["name"], plan["framework"], plan["version"], plan["stage"]) == ("books", "frappe", "16", "staging")
    assert plan["apps"] == [SHOP, FRAPPE] and plan["auto_update"] is False
    assert set(plan["ports"]) >= {"GATEWAY_PORT", FrappeFramework.port_key} and "ODOO_PORT" not in plan["ports"]
    assert shown["framework"] == "frappe" and "apps" not in shown and "ports" not in shown
    project = projects.get(plan["project"])
    assert project is not None and project["name"] == "books" and projects.framework_of(project) == "frappe"
    shown = admin[0].get(f"/api/v1/projects/{project['id']}").json["data"]
    assert (shown["framework"], shown["odoo"]) == ("frappe", None)


def test_without_a_name_it_is_named_after_what_it_runs(admin: Client, started: list[Any]) -> None:
    assert post(admin, name="").status_code == 202
    erpnext = {"name": "erpnext", "url": "https://github.com/frappe/erpnext", "ref": "v16.64.0"}
    assert post(admin, name="", apps=[FRAPPE, erpnext]).status_code == 202
    assert [plan["name"].split("-16-")[0] for plan, _ in started] == ["frappe", "erpnext"]
    assert [shown["app_names"] for _, shown in started] == [["shop", "frappe"], ["frappe", "erpnext"]]


def test_a_project_keeps_to_one_framework(admin: Client, started: list[Any]) -> None:
    assert post(admin).status_code == 202
    ours = started[0][0]["project"]
    assert post(admin, name="more", project=ours).status_code == 202
    odoo = projects.create_plain(name="Odoo things", odoo_version="18.0", user="admin1")
    assert post(admin, name="wrong", project=odoo["id"]).status_code == 409
    client, headers = admin
    body = {"version": "18.0", "edition": "community", "name": "wrong", "project": ours}
    assert client.post("/api/v1/instances", json=body, headers=headers).status_code == 409
    changed = client.patch(f"/api/v1/projects/{ours}", json={"odoo_version": "18.0"}, headers=headers)
    assert changed.status_code == 409
    assert len(started) == 2


@pytest.mark.parametrize(
    ("changes", "says"),
    [
        ({"framework": "nothing"}, "does not offer"),
        ({"version": "18.0"}, "Choose a version of ERPNext"),
        ({"apps": []}, "Send the apps"),
        ({"apps": ["frappe"]}, "Send the apps"),
        ({"apps": [SHOP]}, "has no frappe"),
        ({"apps": [FRAPPE, FRAPPE]}, "more than once"),
        ({"apps": [{**FRAPPE, "ref": "version-16"}]}, "is not a release"),
        ({"apps": [{**FRAPPE, "ref": "v15.1.0"}]}, "not version 16"),
        ({"apps": [FRAPPE, {**SHOP, "url": "https://10.0.0.1/acme/shop"}]}, "not a repository address"),
        ({"apps": [FRAPPE, {**SHOP, "ref": "--upload-pack=id"}]}, "not a branch or tag"),
        ({"apps": [FRAPPE, *({**SHOP, "name": f"app{n}"} for n in range(20))]}, "at most 20 apps"),
        ({"from_backup": "x.zip"}, "New instances of ERPNext cannot be given: from_backup"),
        ({"repo": SHOP["url"], "edition": "enterprise"}, "repo, edition"),
        ({"auto_update": True}, "Instances of ERPNext do not update by themselves"),
        ({"server": "second"}, "main server"),
        ({"engine": "kubernetes"}, "that engine"),
        ({"stage": "production", "delete_after_days": 3}, ""),
    ],
)
def test_what_cannot_be_made_is_refused(admin: Client, started: list[Any], changes: dict[str, Any], says: str) -> None:
    before = len(projects.all_projects())
    answer = post(admin, **changes)
    assert answer.status_code == 400 and says in answer.json["detail"], answer.json
    assert not started and len(projects.all_projects()) == before


def test_it_is_refused_while_it_is_not_offered(admin: Client) -> None:
    assert post(admin).status_code == 400


def test_the_code_of_a_project_needs_access_to_it(
    admin: Client, started: list[Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo.web.v1 import instances

    asked = []
    owner = {"id": "shop", "name": "Shop"}
    monkeypatch.setattr(projects, "by_repository", lambda name: owner if name == "acme/shop" else None)

    def refusal(user: Any, permission: str, project: Any = None, branch: Any = None, *more: Any) -> Any:
        asked.append((permission, project and project["id"], branch))
        return (404, "There is no such project.") if project else None

    monkeypatch.setattr(instances.access, "refusal", refusal)
    assert post(admin).status_code == 404
    # a branch they do not see is asked for as one that does not exist
    assert asked == [("instances.create", "shop", branch) for branch in ("main", access_check.UNUSED_BRANCH)]
    assert not started


def test_it_waits_in_the_capacity_queue(admin: Client, started: list[Any], monkeypatch: pytest.MonkeyPatch) -> None:
    live.change({"capacity_queue": True})
    monkeypatch.setattr(capacity, "refusal", lambda **more: "This server is full.")
    assert post(admin).status_code == 202 and not started
    (item,) = storage().all(queue.COLLECTION).values()
    assert item["plan"]["framework"] == "frappe" and "ports" not in item["plan"]
    ports = queue._ports(item["plan"])
    planning.start({**item["plan"], "ports": ports}, "admin1")
    assert set(ports) >= {"GATEWAY_PORT", FrappeFramework.port_key} and started[0][0]["apps"] == [SHOP, FRAPPE]


def test_its_own_memory_counts(admin: Client, started: list[Any], monkeypatch: pytest.MonkeyPatch) -> None:
    framework = frameworks.named("frappe")
    limits = settings.frappe_memory_limits("production")
    needed = framework.memory("production")
    assert needed is not None and 0 < needed <= sum(resources.memory_bytes(limit) for limit in limits.values())
    monkeypatch.setattr(capacity, "current", lambda: {"memory": {"usable_bytes": needed - 1, "total_bytes": 8 * GIB}})
    monkeypatch.setattr(resources, "reservations", lambda: {"total_bytes": 0})
    answer = post(admin, stage="production")
    assert answer.status_code == 409 and "memory reserved" in answer.json["detail"]
    assert not started and all(one["name"] != "books" for one in projects.all_projects())
    monkeypatch.setattr(capacity, "current", lambda: {"memory": {"usable_bytes": needed, "total_bytes": 8 * GIB}})
    assert post(admin, stage="production").status_code == 202


def test_the_name_the_form_suggests(admin: Client, started: list[Any]) -> None:
    ask = "/api/v1/instance-plan?framework=frappe&version=16"
    found = admin[0].get(ask).json["data"]
    assert found["name"].startswith("erpnext-16-") and found["database"] == ""
    assert admin[0].get(ask + "&apps=frappe,erpnext").json["data"]["name"].startswith("erpnext-16-")
    assert admin[0].get(ask + "&apps=frappe").json["data"]["name"].startswith("frappe-16-")
    assert admin[0].get(ask + "&name=books").json["data"]["name"] == "books"
    assert admin[0].get("/api/v1/instance-plan?framework=other").status_code == 400


def test_the_apps_the_form_lists(admin: Client, started: list[Any], monkeypatch: pytest.MonkeyPatch) -> None:
    listed = [{"name": "frappe", "url": FRAPPE["url"], "required": True, "releases": ["v16.68.0"], "problem": None}]
    monkeypatch.setattr(FrappeFramework, "offered_apps", lambda self, version: listed if version == "16" else [])
    assert admin[0].get("/api/v1/frameworks/frappe/apps?version=16").json["data"] == listed
    assert (
        admin[0].get("/api/v1/frameworks/frappe/apps?version=12").json["detail"]
        == "Choose a version of ERPNext from the list."
    )
    assert admin[0].get("/api/v1/frameworks/other/apps?version=16").status_code == 404
    monkeypatch.setitem(frameworks._REGISTRY._made, "frappe", FrappeFramework(settings))
    assert admin[0].get("/api/v1/frameworks/frappe/apps?version=16").status_code == 404


@pytest.fixture
def production(admin: Client, started: list[Any]) -> Iterator[str]:
    """A production instance of Frappe in a project of its own."""
    assert post(admin, name="live").status_code == 202
    plan, _ = started.pop()
    store.folder("live").mkdir(parents=True)
    (store.folder("live") / "docker-compose.yml").write_text("services: {}\n")
    commits = [{**one, "commit": "a" * 40} for one in plan["apps"]]
    store.write_env(
        "live",
        {"FRAMEWORK": "frappe", "FRAPPE_VERSION": "16", "FRAPPE_APPS": json.dumps(commits), "STAGE": "production",
         "PROJECT": plan["project"], "GIT_BRANCH": "", "CREATED_BY": "admin1",
         # as built_code.create_instance writes them for every instance
         **plan["ports"], "AUTO_UPDATE": "false", "AUTO_UPGRADE": "false", "AUTO_PAUSE": "false", "DELETE_AFTER_DAYS": 0,
         "CREATED_AT": 1_800_000_000, "INSTANCE_ID": "0" * 32, "FRAPPE_IMAGE": "sudoo-frappe:1"},
    )  # fmt: skip
    yield "live"
    shutil.rmtree(store.folder("live"))


def copy_of(client: Client, source: str, **changes: Any) -> Any:
    body = {"framework": "frappe", "copy_of": source, "name": "try", "stage": "staging", **changes}
    return client[0].post("/api/v1/instances", json=body, headers=client[1])


@pytest.mark.parametrize("stage", ["staging", "development"])
def test_a_safe_copy_has_the_code_and_the_project_of_production(
    admin: Client, started: list[Any], production: str, stage: str
) -> None:
    answer = copy_of(admin, production, stage=stage)
    assert answer.status_code == 202, answer.json
    ((plan, shown),) = started
    assert (plan["copy_of"], plan["stage"], plan["version"]) == ("live", stage, "16")
    assert plan["project"] == store.read_env("live")["PROJECT"]
    assert {(one["name"], one["ref"]) for one in plan["apps"]} == {("shop", "main"), ("frappe", "v16.68.0")}
    assert "copy_of" not in shown or shown["copy_of"] == "live"


@pytest.mark.parametrize(
    ("changes", "status"),
    [
        ({"stage": "production"}, 400), ({"apps": [FRAPPE]}, 400), ({"version": "16"}, 400),
        ({"copy_of": "nothere"}, 404), ({"copy_of": "../live"}, 404),
    ],
)  # fmt: skip
def test_what_cannot_be_copied(
    admin: Client, started: list[Any], production: str, changes: dict[str, Any], status: int
) -> None:
    assert copy_of(admin, production, **changes).status_code == status and not started


def test_only_production_is_copied(admin: Client, started: list[Any], production: str) -> None:
    store.update_env("live", STAGE="staging")
    assert copy_of(admin, production).status_code == 409 and not started


def test_a_copy_needs_the_right_to_restore_production(
    admin: Client, started: list[Any], production: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo.web import security

    asked = []

    def refusal(user: Any, permission: str, name: str) -> Any:
        asked.append((permission, name))
        return (403, "Your role cannot do this.") if permission == "instances.restore" else None

    monkeypatch.setattr(security.access, "instance_refusal", refusal)
    assert copy_of(admin, production).status_code == 403
    assert asked == [("instances.restore", "live")] and not started


@pytest.mark.parametrize(
    ("chosen", "elsewhere"), [({}, False), ({"project": "own"}, False), ({"project": "other"}, True),
                              ({"new_project": "Another"}, True)],
)  # fmt: skip
@pytest.mark.parametrize("downloads", [True, False])
def test_a_copy_in_another_project_needs_the_right_to_download_productions_backups(
    admin: Client, started: list[Any], production: str, monkeypatch: pytest.MonkeyPatch,
    chosen: dict[str, str], elsewhere: bool, downloads: bool,
) -> None:  # fmt: skip
    """The people of the other project would see production's data."""
    from sudoo.web import security

    if "project" in chosen:
        other = projects.create_plain(
            name="Other people", odoo_version="", edition="", framework="frappe", user="admin1"
        )["id"]
        chosen = {"project": other if chosen["project"] == "other" else store.read_env("live")["PROJECT"]}

    def refusal(user: Any, permission: str, name: str) -> Any:
        return (403, "Your role cannot do this.") if permission == "backups.manage" and not downloads else None

    monkeypatch.setattr(security.access, "instance_refusal", refusal)
    refused = elsewhere and not downloads
    assert copy_of(admin, production, **chosen).status_code == (403 if refused else 202)
    assert len(started) == (0 if refused else 1)


def test_a_copy_of_a_production_without_a_project_makes_one(
    admin: Client, started: list[Any], production: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo.web import security

    store.update_env("live", PROJECT="")
    monkeypatch.setattr(
        security.access, "instance_refusal",
        lambda user, permission, name: (403, "Your role cannot do this.") if permission == "backups.manage" else None,
    )  # fmt: skip
    assert copy_of(admin, production).status_code == 403 and not started


# ------------------------------------------------------------------ refreshing a safe copy


@pytest.fixture
def copied(started: list[Any], production: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[list[tuple[Any, ...]]]:
    """`try`, a safe copy of `live` in its project; the jobs started on it."""
    folder = store.folder("try")
    folder.mkdir(parents=True)
    (folder / "docker-compose.yml").write_text("services: {}\n")
    # as built_code.create_instance writes them for every instance
    every = {"GATEWAY_PORT": "20990", "FRAPPE_PORT": "20991", "AUTO_UPDATE": "false", "AUTO_UPGRADE": "false",
             "AUTO_PAUSE": "false", "DELETE_AFTER_DAYS": "0", "CREATED_AT": "1800000000"}  # fmt: skip
    store.update_env("live", **every)
    env = store.read_env("live")
    store.write_env("try", {**env, "STAGE": "staging", "COPY_OF": "live"})
    found: list[tuple[Any, ...]] = []

    def start(name: str, action: str, kind: str, fn: Any, *args: Any, **more: Any) -> Job:
        found.append((name, action, fn, args))
        return Job(name, action, kind, more["user"])

    monkeypatch.setattr(jobs, "start", start)
    yield found
    shutil.rmtree(folder)


def refresh(client: Client) -> Any:
    return client[0].post("/api/v1/instances/try/actions/refresh-copy", json={}, headers=client[1])


def test_a_safe_copy_is_refreshed(admin: Client, copied: list[Any]) -> None:
    answer = refresh(admin)
    assert answer.status_code == 202, answer.json
    assert copied == [("try", "Refresh from production", built_code.refresh, ("try",))]


@pytest.mark.parametrize(
    ("name", "change"), [("try", {"COPY_OF": ""}), ("try", {"COPY_OF": "gone"}), ("live", {"STAGE": "staging"})]
)
def test_only_a_copy_of_a_production_instance_is_refreshed(
    admin: Client, copied: list[Any], name: str, change: dict[str, str]
) -> None:
    store.update_env(name, **change)
    assert refresh(admin).status_code == 409 and not copied


@pytest.mark.parametrize(
    ("lacks", "elsewhere", "status"),
    [("instances.restore", False, 403), ("backups.manage", False, 202), ("backups.manage", True, 403)],
)
def test_a_refresh_needs_the_rights_a_new_copy_needs(
    admin: Client, copied: list[Any], monkeypatch: pytest.MonkeyPatch, lacks: str, elsewhere: bool, status: int
) -> None:
    from sudoo.web import security

    def refusal(user: Any, permission: str, name: str) -> Any:
        return (403, "Your role cannot do this.") if (permission, name) == (lacks, "live") else None

    monkeypatch.setattr(security.access, "instance_refusal", refusal)
    if elsewhere:
        store.update_env("try", PROJECT="another")
    answer = refresh(admin)
    assert answer.status_code == status, answer.json
    assert len(copied) == (1 if status == 202 else 0)


def test_what_became_of_production_is_not_for_everybody(
    admin: Client, copied: list[Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo.web import security

    store.update_env("live", STAGE="staging")
    monkeypatch.setattr(
        security.access,
        "instance_refusal",
        lambda user, permission, name: (404, "Not found.") if name == "live" else None,
    )
    answer = refresh(admin)
    assert answer.status_code == 404 and "live" not in json.dumps(answer.json)


@pytest.mark.parametrize("change", [{"COPY_OF": "vanished-shop"}, {"COPY_OF": "live"}])
def test_the_refusal_of_a_refresh_does_not_name_production(
    admin: Client, copied: list[Any], change: dict[str, str]
) -> None:
    store.update_env("live", STAGE="staging")
    store.update_env("try", **change)
    answer = refresh(admin)
    assert answer.status_code == 409 and not copied
    assert change["COPY_OF"] not in json.dumps(answer.json)


def test_an_unfinished_copy_is_not_moved_to_production(admin: Client, copied: list[Any]) -> None:
    """It would lose its warning, and could not be refreshed any more."""

    def move(stage: str) -> Any:
        return admin[0].patch("/api/v1/instances/try", json={"stage": stage}, headers=admin[1])

    store.update_env("try", FRAPPE_COPYING="live")
    answer = move("production")
    assert (answer.status_code, answer.json["code"]) == (409, "copy_unfinished")
    assert "not finished" in answer.json["detail"] and "live" not in json.dumps(answer.json)
    assert store.read_env("try")["STAGE"] == "staging"
    assert move("development").status_code == 200
    store.update_env("try", FRAPPE_COPYING="")
    store.update_env("live", STAGE="staging")  # a project has one production instance
    assert move("production").status_code == 200


def test_the_branch_of_an_unfinished_copy_is_not_moved_to_production(admin: Client, copied: list[Any]) -> None:
    project = store.read_env("try")["PROJECT"]
    store.update_env("try", FRAPPE_COPYING="live", GIT_BRANCH="trial")
    answer = admin[0].put(
        f"/api/v1/projects/{project}/branches/trial/stage",
        json={"stage": "production", "confirm_production": True, "promote_anyway": True}, headers=admin[1],
    )  # fmt: skip
    assert (answer.status_code, answer.json.get("code")) == (409, "copy_unfinished"), answer.json
    assert store.read_env("try")["STAGE"] == "staging"


def test_the_page_knows_a_safe_copy_and_is_not_told_of_which_instance(
    admin: Client, copied: list[Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    STATE.update("try", rebuilt_at=1_700_000_000.0, rebuilt_from="live")

    def shown(name: str) -> Any:
        return admin[0].get(f"/api/v1/instances/{name}").json["data"]

    try:
        assert shown("try")["safe_copy"] == {
            "refreshed_at": "2023-11-14T22:13:20Z", "unfinished": False, "keeps_state": True, "last_state_at": None,
        }  # fmt: skip
        store.update_env("try", FRAPPE_COPYING="live")
        assert shown("try")["safe_copy"]["unfinished"] is True
        assert shown("try")["safe_copy"]["last_state_at"] is None
        monkeypatch.setattr(backups, "last_state", lambda name: {"created": 1.7e9} if name == "try" else None)
        assert shown("try")["safe_copy"]["last_state_at"] == "2023-11-14T22:13:20Z"
        listed = admin[0].get(f"/api/v1/projects/{store.read_env('try')['PROJECT']}/deletion").json["data"]["instances"]
        assert {row["name"]: row["unfinished"] for row in listed} == {"live": False, "try": True}
        assert shown("live")["safe_copy"] is None
        store.update_env("try", STAGE="production")
        assert shown("try")["safe_copy"] is None
    finally:
        STATE.remove("try")


def test_a_server_that_cannot_make_one_says_so_before_anything_starts(
    admin: Client, started: list[Any], monkeypatch: pytest.MonkeyPatch, production: str
) -> None:
    problem = ServerProblem("memory", "This server has too little free memory.", 3 * GIB, GIB)
    monkeypatch.setattr(FrappeFramework, "server_problem", lambda self: problem)
    before = len(projects.all_projects())
    answer = post(admin)
    assert (answer.status_code, answer.json["detail"]) == (409, problem.text)
    assert not started and len(projects.all_projects()) == before
    odoo, erpnext = admin[0].get("/api/v1/frameworks").json["data"]
    assert (odoo["id"], odoo["problem"]) == ("odoo", None)
    assert erpnext["offered"] is True
    assert erpnext["problem"] == {
        "code": "memory", "detail": problem.text, "needed_bytes": 3 * GIB, "free_bytes": GIB,
    }  # fmt: skip
    assert copy_of(admin, production).status_code == 202  # nothing is built for a copy


def test_switched_off_nothing_of_it_can_be_reached(
    admin: Client, started: list[Any], production: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """FRAPPE_ENABLED off, as every panel starts: nothing new, and an instance that exists goes on being managed."""
    assert Settings().frappe_enabled is False
    off = FrappeFramework(settings.model_copy(update={"frappe_enabled": False}))
    monkeypatch.setitem(frameworks._REGISTRY._made, "frappe", off)
    asked: list[str] = []
    monkeypatch.setattr(FrappeFramework, "server_problem", lambda self: asked.append("server"))
    monkeypatch.setattr(FrappeFramework, "offered_apps", lambda self, version: asked.append("apps"))
    client, headers = admin
    before = len(projects.all_projects())
    assert post(admin).status_code == 400 and copy_of(admin, production).status_code == 400
    assert client.get("/api/v1/instance-plan?framework=frappe&version=16").status_code == 400
    assert client.get("/api/v1/frameworks/frappe/apps?version=16").status_code == 404
    listed = {one["id"]: one for one in client.get("/api/v1/frameworks").json["data"]}
    assert listed["odoo"]["offered"] and not listed["frappe"]["offered"] and listed["frappe"]["problem"] is None
    assert not started and not asked and len(projects.all_projects()) == before
    store.update_env(production, FRAMEWORK="odoo")
    assert [one["id"] for one in client.get("/api/v1/frameworks").json["data"]] == ["odoo"]  # nothing runs it
    store.update_env(production, FRAMEWORK="frappe")

    # an administrator of Odoo sees the switch on the Settings page (Server), and none of the others
    def settings_of() -> list[str]:
        shown = [one["key"] for one in client.get("/api/v1/settings").json["data"]]
        return [key for key in shown if key.startswith("frappe_")]

    assert len(settings_of()) > 40  # an instance runs it
    store.update_env(production, FRAMEWORK="odoo")
    assert settings_of() == ["frappe_enabled"]
    store.update_env(production, FRAMEWORK="frappe")

    # the one that exists: shown, listed, and everything that keeps it running is still accepted
    assert client.get(f"/api/v1/instances/{production}").json["data"]["runtime"]["name"] == "Frappe"
    releases = [{"name": "frappe", "ref": "v16.68.0", "releases": ["v16.69.0"], "problem": None}]
    monkeypatch.setattr(FrappeFramework, "newer_releases", lambda self, env: releases)
    assert client.get(f"/api/v1/instances/{production}/releases").json["data"] == releases
    done: list[str] = []

    def start(name: str, action: str, kind: str, *args: Any, **more: Any) -> Job:
        done.append(kind)
        return Job(name, action, kind, more["user"])

    monkeypatch.setattr(jobs, "start", start)
    for action, body in (
        ("restart", {}), ("backup", {}), ("update", {}), ("pause", {}),
        ("change-release", {"releases": {"frappe": "v16.69.0"}}),
    ):  # fmt: skip
        body = {"confirm_production": True, **body}
        answer = client.post(f"/api/v1/instances/{production}/actions/{action}", json=body, headers=headers)
        assert answer.status_code == 202, (action, answer.json)
    assert len(done) == 5


def test_the_switch_works_at_once_in_both_directions(
    admin: Client, started: list[Any], production: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Settings > Instances > ERPNext: no restart, and the instance that exists does not mind."""
    monkeypatch.setitem(frameworks._REGISTRY._made, "frappe", FrappeFramework(settings))  # the panel's own, as it runs
    client, headers = admin

    def turn(on: bool) -> None:
        answer = client.patch("/api/v1/settings", json={"frappe_enabled": on}, headers=headers)
        assert answer.status_code == 200, answer.json
        (row,) = [one for one in answer.json["data"] if one["key"] == "frappe_enabled"]
        assert (row["value"], row["applies"], row["pending_restart"]) == (on, "now", False)

    def offered() -> bool:
        return next(one["offered"] for one in client.get("/api/v1/frameworks").json["data"] if one["id"] == "frappe")

    try:
        for number, on in enumerate((False, True, False, True)):
            turn(on)
            assert offered() is on
            assert client.get("/api/v1/instance-plan?framework=frappe&version=16").status_code == (200 if on else 400)
            assert post(admin, name=f"books{number}").status_code == (202 if on else 400)
            assert copy_of(admin, production, name=f"try{number}").status_code == (202 if on else 400)
            assert client.get(f"/api/v1/instances/{production}").status_code == 200
        assert len(started) == 4
    finally:
        live.change({"frappe_enabled": None})


def test_its_project_has_productions_address(admin: Client, production: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(exposure, "address", lambda name: f"https://{name}.example.com")
    project = store.read_env(production)["PROJECT"]
    read = f"/api/v1/projects/{project}"
    found = admin[0].get(f"{read}/address").get_json()["data"]
    assert (found["instance"], found["address"], found["may"]) == (production, "https://live.example.com", True)
    assert admin[0].get(read).get_json()["data"]["capabilities"] == sorted(FrappeFramework.manifest.capabilities)
    with monkeypatch.context() as hidden:  # someone whose role in the project does not show production
        hidden.setattr(access, "sees_instance", lambda user, name: False)
        assert admin[0].get(f"{read}/address").status_code == 404

    ran: list[Any] = []
    engine = type("E", (), {
        "up": lambda self, job, name, *services, timeout=None: ran.append(services),
        "exec_cmd": lambda self, name, service, *command, stdin=False: [service, *command],
    })  # fmt: skip
    monkeypatch.setattr(engines, "of", lambda name: engine())
    job = Job(production, "Update the public address", "address-update", "ada")
    job.run = lambda command, timeout=None, input=None: ran.append(command)  # type: ignore[method-assign]
    address.apply(job, production, "https://books.example.com")
    assert ran[0] == ("web",) and ran[1][-2:] == ["host_name", "https://books.example.com"]
    assert [step["title"] for step in job.steps] == ["Telling Frappe its new address"]
