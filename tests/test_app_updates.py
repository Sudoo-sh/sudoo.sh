"""New code by itself for instances whose code is a set of apps (instances/app_updates.py): what a push message, the
regular check, the wait for more pushes, deploy windows and locks do for an ERPNext instance. Nothing is built and no
repository is asked: jobs are recorded, and the clock is set by the tests."""

from __future__ import annotations

import json
import re
import shutil
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from sudoo import projects, triggers
from sudoo.config import live, settings
from sudoo.core import audit, jobs
from sudoo.core.jobs import Job
from sudoo.core.state import STATE
from sudoo.frameworks.base import ServerProblem
from sudoo.frameworks.frappe import FrappeFramework, code
from sudoo.frameworks.frappe.apps import App
from sudoo.instances import app_updates, deploy_queue, operations, store, update_retries
from sudoo.instances.job_titles_ar import translate as arabic
from sudoo.projects import access, deploy_windows, staging, testing
from sudoo.repos import github, guarded_git, readings
from sudoo.storage import storage
from sudoo.triggers import arrivals, polling, push_messages
from sudoo.triggers.github_app import GitHubAppWebhook
from sudoo.triggers.github_webhook import GitHubWebhook

FRAPPE = App("frappe", "https://github.com/frappe/frappe", "version-16", "a" * 40)
ERPNEXT = App("erpnext", "https://github.com/frappe/erpnext", "version-16", "b" * 40)
SHOP = App("shop", "https://github.com/Team/Shop", "main", "c" * 40)
TAX = App("tax", "https://github.com/team/tax", "main", "d" * 40)
PAYMENTS = App("payments", "https://github.com/frappe/payments", "version-16", "e" * 40)  # somebody else's
APPS = (FRAPPE, ERPNEXT, PAYMENTS, SHOP, TAX)
NEW = "f" * 40
DEV, STAGE, PROD = "au-dev", "au-stage", "au-prod"
STAGES = {DEV: "development", STAGE: "staging", PROD: "production"}
NIGHTLY = {"windows": [{"days": [0, 1, 2, 3, 4, 5, 6], "start": "22:00", "end": "23:59"}], "freezes": []}
NOON = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
NIGHT = datetime(2026, 12, 15, 22, 1, tzinfo=UTC)


def _write(name: str, project: str = "", **more: str) -> None:
    folder = store.folder(name)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "docker-compose.yml").write_text("services: {}\n")
    port = 38600 + 2 * list(STAGES).index(name)
    shared = {"GATEWAY_PORT": port, "STAGE": STAGES[name], "PROJECT": project, "AUTO_UPDATE": "true",
              "AUTO_UPGRADE": "false", "AUTO_PAUSE": "false", "DELETE_AFTER_DAYS": "0", "CREATED_AT": 1}  # fmt: skip
    own = {"FRAMEWORK": "frappe", "FRAPPE_VERSION": "16", "FRAPPE_PORT": port + 1, "FRAPPE_IMAGE": "apps:1",
           "GIT_BRANCH": "", code.APPS: code.to_env(APPS)}  # fmt: skip
    store.write_env(name, {**shared, **own, **more})


class World:
    """The jobs that were started, what the branches are at, and the time."""

    def __init__(self) -> None:
        self.at = time.time()
        self.started: list[Job] = []
        self.heads = {app.url: {app.ref: app.commit} for app in APPS}
        self.asked: list[str] = []
        self.problem: ServerProblem | None = None

    def pushed(self, app: App = SHOP, commit: str = NEW) -> None:
        self.heads[app.url] = {app.ref: commit}

    def read(self, url: str, *options: str) -> tuple[dict[str, str], str | None, str | None]:
        assert options == ("guarded",)  # somebody typed the address
        self.asked.append(url)
        return (self.heads[url], None, None) if url in self.heads else ({}, None, "not reached")

    def settle(self) -> list[str]:
        """What starts once no more pushes come."""
        self.at += settings.push_settle_seconds + 1
        return deploy_queue.dispatch()

    def end(self, name: str) -> None:
        for job in self.started:
            if job.instance == name:
                job.status = "success"

    @property
    def names(self) -> list[str]:
        return [job.instance for job in self.started]


@pytest.fixture
def closed(monkeypatch: pytest.MonkeyPatch) -> Iterator[World]:
    """The panel as it is shipped: nothing of this starts."""
    found = World()

    def start(instance: str, action: str, kind: str, fn: Any, *args: Any, user: str = "system",
              details: dict[str, Any] | None = None, **_: Any) -> Job:  # fmt: skip
        job = Job(instance, action, kind, user)
        job.details = {**(details or {}), "ran": fn, "with": args}
        job.status, job.started = "running", found.at
        found.started.append(job)
        return job

    monkeypatch.setattr(deploy_queue, "now", lambda: found.at)
    monkeypatch.setattr(deploy_queue, "later", lambda fn: fn())
    monkeypatch.setattr(triggers, "later", lambda fn: fn())
    monkeypatch.setattr(jobs, "start", start)
    monkeypatch.setattr(jobs, "unfinished", lambda name: any(j.instance == name for j in jobs.live()))
    monkeypatch.setattr(jobs, "live", lambda: [j for j in found.started if j.status == "running"])
    monkeypatch.setattr(github, "_read_heads", found.read)
    own = {"team/shop", "team/tax", "frappe/frappe", "frappe/erpnext"}  # a key even for Frappe's: never followed
    monkeypatch.setattr(github, "access_via", lambda rid: "deploy-key" if rid in own else "public")
    monkeypatch.setattr(guarded_git, "options", lambda url, listed="": ("guarded",))
    monkeypatch.setattr(FrappeFramework, "update_problem", lambda self: found.problem)
    for name in (DEV, STAGE, PROD):
        _write(name)
    live.change({"push_settle_seconds": 20})  # as it is by default
    yield found
    for name in STAGES:
        shutil.rmtree(store.folder(name), ignore_errors=True)
        STATE.remove(name)
    for collection in (deploy_queue.COLLECTION, deploy_windows.WAITING, arrivals.COLLECTION):
        for key in list(storage().all(collection)):
            storage().delete(collection, key)
    readings.forget()
    live.change(dict.fromkeys(live.overrides()))


@pytest.fixture
def world(closed: World, monkeypatch: pytest.MonkeyPatch) -> World:
    """As it is once a later change opens the switch."""
    monkeypatch.setattr(app_updates, "OPEN", True)
    return closed


@pytest.fixture
def project(world: World) -> Iterator[str]:
    found = projects.create_plain(framework="frappe", odoo_version="", edition="", user="admin1", name="Orchard")
    for name in (DEV, STAGE, PROD):
        store.update_env(name, PROJECT=found["id"])
    yield str(found["id"])
    projects.remove(found["id"])


def push(app: App = SHOP, branch: str = "", trigger: GitHubWebhook | None = None, **more: Any) -> dict[str, Any]:
    from flask import Flask

    trigger = trigger or GitHubWebhook.__new__(GitHubWebhook)
    trigger._request_update = triggers.request_update
    repository = str(github.repo_name(app.url))
    payload = {"ref": f"refs/heads/{branch or app.ref}", "after": NEW, "repository": {"full_name": repository}, **more}
    with Flask("t").test_request_context():
        return dict(trigger.push(payload).get_json())


def check() -> None:
    """One round of the regular check."""
    with readings.since(time.monotonic()):
        polling.Polling(settings).poll_instances(triggers.request_update)


# ---------------------------------------------------------------- the switch


def test_nothing_starts_for_the_instances_that_are_there_after_a_panel_update(closed: World) -> None:
    """AUTO_UPDATE is false in every ERPNext instance made so far; even one where somebody wrote true starts nothing."""
    assert app_updates.OPEN is False
    store.update_env(DEV, AUTO_UPDATE="false")
    closed.pushed()
    for _ in range(3):
        assert push() == {"ok": True, "instances": [], "created": None}
        push_messages._look_again("team/shop")
        check()
        for name in (DEV, STAGE, PROD):
            triggers.request_update(name, "a push")
        assert closed.settle() == [] and deploy_windows.tick() == []
    assert closed.started == [] and closed.asked == []
    assert deploy_queue.items() == [] and storage().all(deploy_windows.WAITING) == {}


def test_what_waits_does_not_start_when_the_switch_is_closed_again(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    push()
    assert len(deploy_queue.items()) == 2
    monkeypatch.setattr(app_updates, "OPEN", False)
    assert world.settle() == [] and deploy_queue.items() == []


def test_no_setting_opens_it() -> None:
    root = Path(__file__).resolve().parents[1] / "src/sudoo"
    written = [path for path in root.rglob("*.py") if re.search(r"app_updates\.OPEN\s*=[^=]", path.read_text())]
    assert written == [] and "OPEN = False\n" in (root / "instances/app_updates.py").read_text()


# ---------------------------------------------------------------- who is updated


def test_a_push_updates_the_instances_that_follow_the_app(world: World) -> None:
    assert push()["instances"] == [DEV, STAGE]  # production never by itself
    assert world.started == []  # it waits for more pushes
    assert sorted(world.settle()) == [DEV, STAGE]
    job = world.started[0]
    assert job.kind == "update" and job.user == "system" and job.details["build"] == "push"
    assert job.details["ran"] is operations.update_code or job.details["with"][1] is operations.update_code


def test_each_way_a_push_is_told_works(world: World) -> None:
    world.pushed()
    assert push(trigger=GitHubAppWebhook(settings))["instances"] == [DEV, STAGE]
    assert push(trigger=push_messages.RepositoryMessages())["instances"] == [DEV, STAGE]
    assert deploy_queue.pushes_of(deploy_queue.item_of(DEV) or {}) == 2
    for name in (DEV, STAGE):
        deploy_queue.take(name)
    push_messages._look_again("team/other")
    assert deploy_queue.items() == []
    push_messages._look_again("team/shop")  # after a burst that was refused
    assert [item["instance"] for item in deploy_queue.items()] == [STAGE, DEV]


@pytest.mark.parametrize(
    ("app", "branch"), [(SHOP, "develop"), (PAYMENTS, ""), (FRAPPE, ""), (ERPNEXT, "")]
)  # fmt: skip
def test_other_pushes_update_nothing(world: World, app: App, branch: str) -> None:
    assert push(app, branch)["instances"] == [] and deploy_queue.items() == []


def test_a_branch_that_is_deleted_or_a_tag_updates_nothing(world: World) -> None:
    push(deleted=True)
    assert push(ref="refs/tags/v1")["instances"] == [] and deploy_queue.items() == []


def test_an_instance_with_updates_off_or_an_unfinished_copy_is_left_alone(world: World) -> None:
    store.update_env(DEV, AUTO_UPDATE="false")
    store.update_env(STAGE, FRAPPE_COPYING="au-prod")
    assert push()["instances"] == []
    world.pushed()
    check()
    assert deploy_queue.items() == []


def test_a_list_of_apps_that_cannot_be_read_stops_no_other_instance(world: World) -> None:
    store.update_env(DEV, **{code.APPS: "{broken"})
    world.pushed()
    assert push()["instances"] == [STAGE]
    deploy_queue.take(STAGE)
    check()
    assert [item["instance"] for item in deploy_queue.items()] == [STAGE]


def test_a_name_of_a_repository_is_told_to_nobody(world: World) -> None:
    """The app can be another project's, which not everyone who sees this instance may see."""
    push()
    world.settle()
    world.pushed()
    world.end(DEV)
    check()
    world.settle()
    said = json.dumps([job.action for job in world.started]) + json.dumps(deploy_queue.items())
    said += json.dumps([entry for entry in audit.latest(50) if entry.get("instance") in (DEV, STAGE)])
    assert "shop" not in said.lower()
    assert {job.action for job in world.started} == {"Automatic update: new code of its apps"}
    assert "تطبيقات" in arabic("Automatic update: new code of its apps")


# ---------------------------------------------------------------- the regular check


def test_the_regular_check_finds_new_code_and_reads_each_repository_once(world: World) -> None:
    check()
    assert deploy_queue.items() == [] and sorted(world.asked) == [SHOP.url, TAX.url]  # once for both instances
    world.pushed(TAX)
    check()
    assert [item["instance"] for item in deploy_queue.items()] == [STAGE, DEV]
    check()  # a check is not one more push
    assert deploy_queue.pushes_of(deploy_queue.item_of(DEV) or {}) == 1


def test_a_busy_instance_is_looked_at_the_next_time(world: World) -> None:
    world.pushed()
    jobs.start(DEV, "Restart", "restart", None)
    check()
    assert [item["instance"] for item in deploy_queue.items()] == [STAGE]


def test_code_that_failed_is_not_asked_for_again_but_newer_code_is(world: World) -> None:
    world.pushed()
    target = app_updates.waiting_target(DEV, arrivals.heads)
    assert target
    STATE.update(DEV, update_failed={"target": target, "tries": 1, "next_try": None})
    STATE.update(STAGE, update_failed={"target": target, "tries": 1, "next_try": time.time() - 1})  # a download
    check()
    assert [item["instance"] for item in deploy_queue.items()] == [STAGE]
    world.pushed(commit="9" * 40)
    check()
    assert len(deploy_queue.items()) == 2


# ---------------------------------------------------------------- together, in turn


def test_pushes_that_arrive_together_become_one_update(world: World) -> None:
    for app in (SHOP, TAX, SHOP):
        push(app)
        world.at += settings.push_settle_seconds - 1
        assert deploy_queue.dispatch() == []
    assert sorted(world.settle()) == [DEV, STAGE]
    assert [job.details["queued"]["pushes"] for job in world.started] == [3, 3]


def test_a_push_while_an_update_runs_is_not_lost(world: World) -> None:
    push()
    world.settle()
    push(TAX)
    assert world.settle() == []
    world.end(STAGE)
    assert deploy_queue.dispatch() == [STAGE]


def test_the_options_of_branches_and_the_ways_of_odoo_do_not_apply(
    world: World, project: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A new commit "builds nothing" or "builds anew" by the options of a branch, and there are none here."""
    from sudoo.projects import automation

    for chosen in ("nothing", "new_build"):
        monkeypatch.setattr(automation, "_behaviour", lambda *args, chosen=chosen: chosen)
        push()
        assert sorted(world.settle()) == [DEV, STAGE]
        for job in world.started:
            assert not {job.details["ran"], *job.details["with"]} & {testing.new_build, staging.rebuild}
            job.status = "success"


# ---------------------------------------------------------------- deploy windows and locks


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> dict[str, datetime]:
    found = {"at": NOON}
    monkeypatch.setattr(deploy_windows, "now", lambda: found["at"])
    monkeypatch.setattr(deploy_windows, "later", lambda fn: fn())
    return found


def test_the_window_of_the_stage_holds_a_push_until_it_opens(world: World, project: str, clock: dict[str, Any]) -> None:
    deploy_windows.change_stage(project, "staging", {"policy": NIGHTLY}, "admin1")
    push()
    push(TAX)
    assert [item["instance"] for item in deploy_queue.items()] == [DEV]  # the other stage has no window
    (waiting,) = deploy_windows.waiting_in(projects.get(project) or {})
    assert waiting["instance"] == STAGE and waiting["pushes"] == 2
    assert deploy_windows.tick() == []
    clock["at"] = NIGHT
    assert deploy_windows.tick() == [STAGE]
    assert world.started[-1].details["build"] == "push" and world.started[-1].details["held_pushes"] == 2
    assert storage().all(deploy_windows.WAITING) == {}


def test_the_window_of_the_project_applies_to_every_stage(world: World, project: str, clock: dict[str, Any]) -> None:
    push()
    deploy_windows.change_project(project, {"policy": NIGHTLY}, "admin1")
    assert world.settle() == []  # closed since the push came
    assert {item["reason"] for item in deploy_queue.items()} == {"window"}
    clock["at"] = NIGHT
    assert sorted(deploy_queue.dispatch()) == [DEV, STAGE]


def test_what_waits_for_a_window_is_told_without_a_branch(world: World, project: str, clock: dict[str, Any]) -> None:
    from sudoo.notifications import centre

    deploy_windows.change_project(project, {"policy": NIGHTLY}, "admin1")
    push()
    told = [
        item for item in centre.activity_for({"name": "admin1", "role": "admin"}) if item["kind"] == "deploy_waiting"
    ]
    mine = {item["instance"]: item for item in told if item["project"] == project}
    assert set(mine) == {DEV, STAGE} and mine[DEV]["branch"] is None
    assert mine[DEV]["title"] == f"Waiting for the deploy window of {DEV}"
    assert mine[DEV]["link"] == f"/i/{DEV}/activity"


def test_an_instance_moved_to_production_meanwhile_is_not_updated(
    world: World, project: str, clock: dict[str, Any]
) -> None:
    deploy_windows.change_stage(project, "staging", {"policy": NIGHTLY}, "admin1")
    push()
    store.update_env(DEV, STAGE="production")
    store.update_env(STAGE, STAGE="production")
    clock["at"] = NIGHT
    assert world.settle() == [] and deploy_windows.tick() == []
    assert deploy_queue.items() == [] and storage().all(deploy_windows.WAITING) == {}


def test_a_locked_project_is_not_updated_by_itself(world: World, project: str) -> None:
    push()
    lock = {"access": {"locks": {access.PROJECT_LOCK: {"locked_by": "admin1"}}}}
    projects.change(project, lambda found: {**found, **lock})
    world.pushed()
    assert world.settle() == [] and {item["reason"] for item in deploy_queue.items()} == {"locked"}
    for name in (DEV, STAGE):
        deploy_queue.take(name)
    push()
    check()
    assert deploy_queue.items() == []


# ---------------------------------------------------------------- room for the build


def test_an_update_waits_for_room_and_gives_up_after_the_longest_wait(world: World) -> None:
    store.update_env(STAGE, AUTO_UPDATE="false")
    push()
    world.problem = ServerProblem("memory", "Too little.", needed=4 << 30, free=1 << 30, wait=6 * 3600)
    world.at += 7 * 3600  # it waited for something else until now: that does not count
    assert deploy_queue.dispatch() == []
    shown = deploy_queue.queue_status(DEV) or {}
    assert shown["reason"] == "memory" and shown["can_restart"] is False
    world.at += 6 * 3600 - 60
    assert deploy_queue.dispatch() == []
    world.at += 120
    assert deploy_queue.dispatch() == [DEV]  # its job looks again, and fails with the reason


def test_the_wait_for_room_begins_anew_after_there_was_room(world: World) -> None:
    store.update_env(STAGE, AUTO_UPDATE="false")
    push()
    world.problem = ServerProblem("disk", "Too little.", wait=3600)
    world.settle()
    world.at += 3000
    jobs.start(DEV, "Restart", "restart", None)
    deploy_queue.dispatch()  # busy now
    world.end(DEV)
    world.at += 3000
    assert deploy_queue.dispatch() == []  # an hour of waiting for room has not passed


def test_update_retries_know_the_backup_of_such_an_instance(world: World) -> None:
    live.change({"update_triggers": "polling"})
    kept, said = update_retries.after_failure(DEV, "one", app_updates.BACKUP)
    assert kept["counts"] == {"backup": 1} and kept["next_try"] > time.time() and "tried again" in said


# ---------------------------------------------------------------- the API


def test_the_api_does_not_turn_it_on(admin: Any, closed: World) -> None:
    store.update_env(DEV, AUTO_UPDATE="false")
    client, headers = admin
    for body in ({"auto_update": True}, {"auto_upgrade": True}, {"auto_update": True, "stage": "staging"}):
        refused = client.patch(f"/api/v1/instances/{DEV}", json=body, headers=headers)
        assert refused.status_code == 409, refused.json
        assert "ERPNext instances do not" in refused.json["detail"]
    assert store.read_env(DEV)["AUTO_UPDATE"] == "false" and store.read_env(DEV)["STAGE"] == "development"
    assert client.patch(f"/api/v1/instances/{DEV}", json={"auto_update": False}, headers=headers).status_code == 200


def test_a_person_gets_the_newest_code_whatever_the_window(
    admin: Any, world: World, project: str, clock: dict[str, Any]
) -> None:
    """As before: there is no branch where "Apply now" could be chosen instead."""
    deploy_windows.change_project(project, {"policy": NIGHTLY}, "admin1")
    client, headers = admin
    asked = client.post(f"/api/v1/instances/{DEV}/actions/update", json={}, headers=headers)
    assert asked.status_code == 202, asked.json
    assert world.started[-1].user == "admin1" and world.started[-1].details["build"] == "manual"


def test_people_see_what_waits_and_can_take_it_out(admin: Any, world: World) -> None:
    push()
    client, headers = admin
    shown = {item["instance"]: item for item in client.get("/api/v1/deploy-queue").json["data"]}
    assert shown[DEV]["reason"] == "settling" and shown[DEV]["can_restart"] is False
    assert client.delete(f"/api/v1/instances/{DEV}/deploy/queue", headers=headers).status_code == 204
    assert [item["instance"] for item in deploy_queue.items()] == [STAGE]


def test_people_choose_the_apps_a_push_updates(admin: Any, closed: World) -> None:
    client, headers = admin

    def change(name: str, body: dict[str, Any]) -> Any:
        return client.patch(f"/api/v1/instances/{name}", json=body, headers=headers)

    answer = change(DEV, {"follow": {"payments": True, "shop": False}})
    assert answer.status_code == 200, answer.json
    shown = {app["name"]: (app["can_follow"], app["followed"]) for app in answer.json["data"]["apps"]}
    assert shown == {"frappe": (False, False), "erpnext": (False, False), "payments": (True, True),
                     "shop": (True, False), "tax": (True, True)}  # fmt: skip
    assert change(DEV, {"follow": {"erpnext": True}}).status_code == 409
    for wrong in ({"shop": "yes"}, ["shop"], {}):
        assert change(DEV, {"follow": wrong}).status_code == 400
    assert closed.started == [] and closed.settle() == []


def test_updates_by_themselves_can_be_turned_on_once_the_switch_is_open(
    admin: Any, closed: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, headers = admin
    for name in (DEV, PROD):
        store.update_env(name, AUTO_UPDATE="false")

    def change(name: str, **body: Any) -> Any:
        return client.patch(f"/api/v1/instances/{name}", json=body, headers=headers)

    assert change(DEV, auto_pause=False).json["data"]["settings"]["auto_update_possible"] is False
    monkeypatch.setattr(app_updates, "OPEN", True)
    answer = change(DEV, auto_update=True)
    assert answer.status_code == 200 and answer.json["data"]["settings"]["auto_update_possible"] is True
    assert store.read_env(DEV)["AUTO_UPDATE"] == "true" and app_updates.allowed(DEV)
    assert change(DEV, auto_upgrade=True).status_code == 409  # it has no modules to upgrade one by one
    refused = change(PROD, auto_update=True)
    assert refused.status_code == 409 and "production" in refused.json["detail"]
    assert change(DEV, stage="production", auto_update=True).status_code == 409
    store.update_env(PROD, STAGE="staging")  # one production instance is allowed here
    assert change(DEV, stage="production").status_code == 200  # production is never updated by itself
    assert store.read_env(DEV)["AUTO_UPDATE"] == "false"
