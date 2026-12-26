"""The branches of an ERPNext project (projects/app_instances.py): an instance for a branch, what its history says, new code by
hand, and that nothing starts by itself. The repository is a real one on this computer; jobs are recorded, not run."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from tests.app_repository import APP, NAME, Repository, reads
from tests.test_project_apps import ERPNEXT, FRAPPE, OTHER, PROD, STAGE, URL, Client, create, instance
from tests.test_project_apps import repository as repository

from sudoo import projects
from sudoo.config import live
from sudoo.core import audit, jobs
from sudoo.core.jobs import Job
from sudoo.core.state import STATE
from sudoo.frameworks.frappe import FrappeFramework, code
from sudoo.instances import app_updates, capacity, monitor, operations, resources, restore_test, stages, store
from sudoo.projects import (
    access,
    app_instances,
    automation,
    branches,
    build_options,
    builds,
    commit_status,
    deploy_windows,
    repository_app,
    staging,
)
from sudoo.repos import mirror
from sudoo.storage import storage
from sudoo.triggers.github_webhook import GitHubWebhook


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[Job]]:
    """Every job that was started: its function and arguments are in its details."""
    found: list[Job] = []

    def start(name: str, action: str, kind: str, fn: Any, *args: Any, user: str = "system", **more: Any) -> Job:
        job = Job(name, action, kind, user)
        job.details = {**(more.get("details") or {}), "ran": fn, "with": args}
        if kind == "create":
            store.release_ports(args[0]["ports"])
        if more.get("prepare"):
            more["prepare"]()
        found.append(job)
        return job

    monkeypatch.setattr(jobs, "start", start)
    monkeypatch.setattr(FrappeFramework, "server_problem", lambda self: None)
    monkeypatch.setattr(FrappeFramework, "update_problem", lambda self: None)
    monkeypatch.setattr(capacity, "refusal", lambda **more: None)
    monkeypatch.setattr(resources, "creation_refusal", lambda *args: None)
    yield found
    live.change(dict.fromkeys(live.overrides()))
    for name in (PROD, STAGE, OTHER):
        STATE.remove(name)
    for key in list(storage().all(builds.COLLECTION)):
        storage().delete(builds.COLLECTION, key)


@pytest.fixture
def project(admin: Client, repository: Repository) -> str:
    """A project of the repository, whose branches are main, staging and labels."""
    repository.app()
    repository.commit("Ask for the pallet's weight", branch="staging")
    repository.commit("Print labels", branch="labels", packing_dot_txt="labels")
    return str(create(admin, name="Orchard Foods").json["data"]["id"])


def on(name: str, project: str, stage: str, branch: str) -> None:
    """An instance of a branch, as it is once it was made."""
    instance(name, project, stage, ref=branch)
    store.update_env(name, GIT_BRANCH=branch)
    projects.record_branch(project, branch, stage=stage)


def make(client: Client, project: str, branch: str, **body: Any) -> Any:
    url = f"/api/v1/projects/{project}/branches/{branch}/instances"
    return client[0].post(url, json=body, headers=client[1])


def listed(client: Client, project: str) -> dict[str, Any]:
    shown = client[0].get(f"/api/v1/projects/{project}?refresh=1").json["data"]
    return {one["name"]: one for one in shown["branches_list"]}


# ---------------------------------------------------------------- creating


def test_an_instance_for_a_branch(admin: Client, project: str, started: list[Job], repository: Repository) -> None:
    answer = make(admin, project, "labels")
    assert answer.status_code == 202, answer.json
    (job,) = started
    assert job.kind == "create" and job.details["build"] == "create"
    (plan,) = job.details["with"]
    assert plan["apps"] == [FRAPPE, ERPNEXT, {"name": APP, "url": URL, "ref": "labels"}]
    assert (plan["branch"], plan["app"], plan["project"]) == ("labels", APP, project)
    assert (plan["version"], plan["stage"], plan["copy_of"]) == ("16", "development", "")
    assert plan["name"] == "orchard-packing-labels" and plan["auto_update"] is False
    assert plan["delete_after_days"] == projects.lifetime_days(projects.get(project) or {}, "development")


@pytest.mark.parametrize("key", ["odoo_version", "demo", "modules", "starter_data", "install_modules"])
def test_what_is_for_modules_is_refused(admin: Client, project: str, started: list[Job], key: str) -> None:
    assert make(admin, project, "labels", **{key: "x"}).status_code == 400
    assert not started


def test_a_branch_gets_one_instance_unless_another_is_asked_for(
    admin: Client, project: str, started: list[Job]
) -> None:
    on(OTHER, project, "development", "labels")
    refused = make(admin, project, "labels")
    assert refused.status_code == 409 and OTHER in refused.json["detail"]
    assert make(admin, project, "labels", another=True).status_code == 202 and len(started) == 1


def test_a_staging_instance_is_a_safe_copy_with_the_code_of_its_branch(
    admin: Client, project: str, started: list[Job]
) -> None:
    projects.record_branch(project, "staging", stage="staging")
    without = make(admin, project, "staging")
    assert without.status_code == 409 and "no production instance to copy" in without.json["detail"]
    on(PROD, project, "production", "main")
    assert make(admin, project, "staging").status_code == 202
    (plan,) = started[0].details["with"]
    assert (plan["copy_of"], plan["stage"], plan["branch"]) == (PROD, "staging", "staging")
    # the other apps as production has them (ERPNext is older there), and the project's from the branch
    assert {app["name"]: app["ref"] for app in plan["apps"]} == {
        "frappe": "v16.68.0", "erpnext": "v16.60.0", APP: "staging",
    }  # fmt: skip


def test_a_copy_needs_the_right_to_productions_data(
    admin: Client, project: str, started: list[Job], monkeypatch: pytest.MonkeyPatch
) -> None:
    on(PROD, project, "production", "main")
    projects.record_branch(project, "staging", stage="staging")
    monkeypatch.setattr(access, "allowed_instance", lambda user, permission, name: name != PROD)
    assert make(admin, project, "staging").status_code == 403 and not started


@pytest.mark.parametrize(
    ("files", "says"),
    [
        ({f"{APP}__hooks_dot_py": None}, "not a Frappe app"),
        (
            {"pyproject_dot_toml": '[tool.bench.frappe-dependencies]\nfrappe = ">=15.0.0,<16.0.0"'},
            "works with version 15",
        ),
    ],
)
def test_a_branch_that_cannot_run_is_refused_before_a_job(
    admin: Client, project: str, started: list[Job], repository: Repository, files: dict[str, Any], says: str
) -> None:
    repository.commit(branch="broken", **files)
    answer = make(admin, project, "broken")
    assert answer.status_code == 409 and says in answer.json["detail"], answer.json
    assert not started


def test_a_branch_named_like_a_release_is_refused(
    admin: Client, project: str, started: list[Job], repository: Repository
) -> None:
    repository.commit(branch="v16.1.0")
    answer = make(admin, project, "v16.1.0")
    assert answer.status_code == 409 and "named like a release" in answer.json["detail"] and not started
    assert make(admin, project, "nowhere").status_code == 404


def test_a_branch_hidden_from_somebody_is_not_revealed(
    admin: Client, project: str, started: list[Job], monkeypatch: pytest.MonkeyPatch
) -> None:
    def refusal(user: Any, permission: str, found: Any = None, branch: Any = None, *more: Any) -> Any:
        return (404, "There is no such branch.") if branch == "labels" else None

    monkeypatch.setattr(access, "refusal", refusal)
    assert make(admin, project, "labels").status_code == 404 and not started


# ---------------------------------------------------------------- the list


def test_the_branches_with_their_stage_instance_and_commit(
    admin: Client, project: str, started: list[Job], repository: Repository
) -> None:
    on(PROD, project, "production", "main")
    found = listed(admin, project)
    assert {name: one["stage"] for name, one in found.items()} == {
        "main": "production", "staging": "development", "labels": "development",
    }  # fmt: skip
    assert found["main"]["instances"] == [PROD]
    assert found["labels"]["commit"]["subject"] == "Print labels"  # read by git: no app on GitHub is connected
    assert found["labels"]["commit"]["author"] == "Ines Haddad"
    shown = admin[0].get(f"/api/v1/instances/{PROD}").json["data"]
    assert shown["source"] == "repository" and shown["git"]["branch"] == "main"


def test_the_commits_an_instance_runs(admin: Client, project: str, started: list[Job], repository: Repository) -> None:
    on(OTHER, project, "development", "labels")
    apps = [code.App(**one, commit="a" * 40) for one in (FRAPPE, ERPNEXT)]
    head = repository.heads()["labels"]
    store.update_env(OTHER, **{code.APPS: code.to_env([*apps, code.App(APP, URL, "labels", head)])})
    monitor._GIT.pop(OTHER, None)
    text, address = monitor._git_details(OTHER, refresh=True)
    assert text.split("|")[:2] == [head[:7], "Print labels"] and address == URL
    shown = admin[0].get(f"/api/v1/instances/{OTHER}").json["data"]
    assert [one["subject"] for one in shown["recent_commits"]] == ["Print labels", "Begin the app"]


def test_a_deleted_branch(admin: Client, project: str, started: list[Job], repository: Repository) -> None:
    from tests.app_repository import git

    on(OTHER, project, "development", "labels")
    git(repository.folder, "branch", "-q", "-D", "labels")
    projects.change(project, lambda p: {**p, "options": {"branch_deleted": "archive"}})
    found = automation.sync(projects.get(project) or {})
    assert found == {"created": [], "deleted": ["labels"]}
    assert STATE.get(OTHER)["branch_missing"] is True
    assert [(job.instance, job.details["ran"]) for job in started] == [(OTHER, automation.archive)]
    assert listed(admin, project)["labels"]["on_github"] is False


def test_the_settings_of_a_branch(admin: Client, project: str) -> None:
    url = f"/api/v1/projects/{project}/branches/labels/options"
    shown = admin[0].get(url).json["data"]
    assert list(shown["options"]) == ["on_new_commit"] == list(shown["sources"])
    assert admin[0].put(url, json={"on_new_commit": "nothing"}, headers=admin[1]).status_code == 200
    assert admin[0].put(url, json={"test_suite": "selection"}, headers=admin[1]).status_code == 400
    assert build_options.keys_of({}) == build_options.KEYS  # every option for Odoo


# ---------------------------------------------------------------- history


def ran(name: str, kind: str, build: str, status: str = "success", **details: Any) -> Job:
    """A job of `name` from its start to its end; `new`: the apps it puts there."""
    new = details.pop("new", None)
    job = Job(name, "Get latest code", kind, "admin1")
    job.details = {"build": build, **details}
    job.status, job.started = "running", 1.0
    builds.job_started(job)
    if new:
        store.update_env(name, **{code.APPS: new})
    job.status, job.finished = status, 5.0
    if status == "failed":
        job.hint = "The new code has a mistake."
    builds.job_ended(job)
    return job


@pytest.fixture
def quiet(monkeypatch: pytest.MonkeyPatch) -> None:
    """Nothing is posted to GitHub and nobody gets e-mail."""
    monkeypatch.setattr(commit_status, "started", lambda *args: None)
    monkeypatch.setattr(commit_status, "finished", lambda *args, **more: None)


def apps_at(commit: str, ref: str = "labels") -> str:
    known = [code.App(**one, commit="a" * 40) for one in (FRAPPE, ERPNEXT)]
    return code.to_env([*known, code.App(APP, URL, ref, commit)])


def test_builds_name_the_commit_of_the_projects_app(
    admin: Client, project: str, started: list[Job], repository: Repository, quiet: None
) -> None:
    on(OTHER, project, "development", "labels")
    first = repository.heads()["labels"]
    ran(OTHER, "update", "manual", new=apps_at(first))
    ran(OTHER, "update", "manual")  # nothing new: no build
    second = repository.commit("Labels in two languages", branch="labels")
    ran(OTHER, "update", "manual", "failed", commits={APP: second, "frappe": "a" * 40})
    shown = admin[0].get(f"/api/v1/projects/{project}/branches/labels/history").json["data"]
    assert [(e["status"], e["commit"]["subject"], e["by"]) for e in shown] == [
        ("failed", "Labels in two languages", "admin1"), ("success", "Print labels", "admin1"),
    ]  # fmt: skip
    assert shown[0]["commit"]["full_sha"] == second and shown[0]["result"] == "The new code has a mistake."
    assert shown[0]["failure"]["reason"]


def test_a_failed_creation_says_which_commit_it_was(
    admin: Client, project: str, started: list[Job], repository: Repository, quiet: None
) -> None:
    head = repository.heads()["labels"]
    ran("orchard-new", "create", "create", "failed", project=project, branch="labels", commits={APP: head})
    (entry,) = admin[0].get(f"/api/v1/projects/{project}/branches/labels/history").json["data"]
    assert entry["commit"]["subject"] == "Print labels" and entry["trigger"] == "create"


def test_a_commit_that_cannot_be_read_is_shown_by_its_number(project: str) -> None:
    found = projects.get(project) or {}
    assert app_instances.commit(found, "e" * 40) == {
        "sha": "eeeeeee", "full_sha": "e" * 40, "subject": "", "when": "", "author": "",
    }  # fmt: skip
    assert app_instances.commit(found, "--upload-pack=x") is None


# ---------------------------------------------------------------- new code


def test_new_code_by_hand_waits_for_the_deploy_window(admin: Client, project: str, started: list[Job]) -> None:
    on(OTHER, project, "development", "labels")

    def act(action: str, **body: Any) -> Any:
        return admin[0].post(f"/api/v1/instances/{OTHER}/actions/{action}", json=body, headers=admin[1])

    assert act("update").status_code == 202
    assert started[0].details["ran"] == operations.update_code and started[0].details["build"] == "manual"
    today = {"windows": [], "freezes": [{"start": "2020-01-01", "end": "2999-01-01", "reason": "Harvest"}]}
    deploy_windows.change_branch(project, "labels", {"policy": today}, "admin1")
    refused = act("update")
    assert refused.status_code == 409 and refused.json["code"] == "deploy_window_closed"
    assert "Choose it again then" in act("change-release", releases={"erpnext": "v16.99.0"}).json["detail"]
    # an instance of no branch is not held back, as before: it has no page with the way around it
    store.update_env(OTHER, GIT_BRANCH="")
    assert act("update").status_code == 202


def test_apply_now_updates_the_instance_of_the_branch(admin: Client, project: str, started: list[Job]) -> None:
    on(PROD, project, "production", "main")
    url = f"/api/v1/projects/{project}/branches/main/deploy-windows/apply"
    assert admin[0].post(url, json={}, headers=admin[1]).status_code == 202
    assert started[0].instance == PROD and started[0].user == "admin1"
    assert started[0].details["ran"] == operations.update_code and started[0].details["build"] == "manual"


def test_the_commits_that_wait(project: str, started: list[Job], repository: Repository) -> None:
    on(OTHER, project, "development", "labels")
    store.update_env(OTHER, **{code.APPS: apps_at(repository.heads()["labels"])})
    assert deploy_windows.read_commits(OTHER) == []
    repository.commit("One", branch="labels")
    repository.commit("Two", branch="labels")
    assert [one["subject"] for one in deploy_windows.read_commits(OTHER)] == ["Two", "One"]


def pushed(branch: str, **more: Any) -> dict[str, Any]:
    from flask import Flask

    asked: list[str] = []
    trigger = GitHubWebhook.__new__(GitHubWebhook)
    trigger._request_update = lambda name, why: asked.append(name)
    trigger.via = "test"  # type: ignore[misc]
    payload = {"repository": {"full_name": NAME}, "ref": f"refs/heads/{branch}", "after": "f" * 40, **more}
    with Flask("t").test_request_context():
        return {**trigger.push(payload).get_json(), "asked": asked}


def test_a_push_starts_nothing_while_the_switch_is_closed(
    project: str, started: list[Job], repository: Repository
) -> None:
    on(OTHER, project, "development", "labels")
    store.update_env(OTHER, AUTO_UPDATE="true")
    assert app_updates.OPEN is False
    assert pushed("labels")["instances"] == []
    repository.commit(branch="fresh")
    assert pushed("fresh", created=True)["created"] is None and not started
    assert audit.search({"event": "no instance for a new branch"})[0][0]["detail"].endswith("themselves yet")
    assert "fresh" in (projects.get(project) or {})["seen"]  # and it is not asked for again


def test_once_it_is_open_a_push_updates_the_branch_and_never_production(
    project: str, started: list[Job], repository: Repository, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app_updates, "OPEN", True)
    for name, stage, branch in ((OTHER, "development", "labels"), (PROD, "production", "main")):
        on(name, project, stage, branch)
        framework = repository_app.of_instance(name)[1]  # type: ignore[index]
        marks = framework.choose_followed(store.read_env(name), {APP: True})
        store.update_env(name, AUTO_UPDATE="true", **marks)
    assert pushed("labels")["asked"] == [OTHER] and pushed("main")["asked"] == []
    repository.commit(branch="fresh")
    assert pushed("fresh", created=True)["created"] == "orchard-packing-fresh"
    assert started[0].kind == "create" and started[0].details["branch"] == "fresh"
    assert (projects.get(project) or {})["branches"]["fresh"]["auto_created"] == "orchard-packing-fresh"


def test_a_branch_that_does_nothing_on_new_commits(project: str, started: list[Job]) -> None:
    on(OTHER, project, "development", "labels")
    assert automation.builds_nothing(OTHER) is False
    build_options.change(project, "labels", {"on_new_commit": "nothing"}, "admin1")
    assert automation.builds_nothing(OTHER) is True
    store.update_env(OTHER, GIT_BRANCH="")
    assert automation.builds_nothing(OTHER) is False


# ---------------------------------------------------------------- staging from production


def test_rebuilding_staging_is_the_refresh_of_its_copy(
    admin: Client, project: str, started: list[Job], monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo.instances import built_code

    on(PROD, project, "production", "main")
    on(STAGE, project, "staging", "staging")
    url = f"/api/v1/projects/{project}/branches/staging/rebuild"
    refused = admin[0].post(url, json={}, headers=admin[1])
    assert refused.status_code == 409 and "not a safe copy" in refused.json["detail"]
    store.update_env(STAGE, COPY_OF=PROD)
    assert admin[0].post(url, json={}, headers=admin[1]).status_code == 202
    assert started[0].details["ran"] == staging.rebuild and started[0].details["build"] == "rebuild"
    done: list[str] = []
    monkeypatch.setattr(built_code, "refresh", lambda job, name: done.append(name))
    staging.rebuild(started[0], STAGE)
    assert done == [STAGE]


def test_previews_are_not_made(project: str) -> None:
    from sudoo.projects import previews

    projects.change(project, lambda p: {**p, "options": {"pr_previews": True}})
    found = projects.get(project) or {}
    assert previews.opened(found, {})["preview"] is None and previews.poll(found) == {"opened": [], "closed": []}


def test_the_code_of_a_fork_gets_no_preview(project: str, started: list[Job]) -> None:
    from sudoo.projects import previews

    projects.change(project, lambda p: {**p, "options": {"pr_previews": True, "pr_previews_forks": True}})
    head = {"ref": "labels", "sha": "a" * 40, "repo": {"full_name": "somebody/orchard-packing"}}
    event = {"action": "opened", "repository": {"full_name": NAME}, "pull_request": {"number": 3, "head": head}}
    assert previews.pull_request(event)["preview"] is None and not started
    assert projects.by_repository("somebody/orchard-packing") is None


def test_the_stage_of_an_instance_needs_the_right_to_manage_the_project(
    admin: Client, project: str, started: list[Job], monkeypatch: pytest.MonkeyPatch
) -> None:
    on(OTHER, project, "development", "labels")
    refusal = access.refusal

    def no_managing(user: Any, permission: str, *args: Any, **more: Any) -> Any:
        return (403, "no") if permission == "projects.manage" else refusal(user, permission, *args, **more)

    monkeypatch.setattr(access, "refusal", no_managing)
    refused = admin[0].patch(f"/api/v1/instances/{OTHER}", json={"stage": "production"}, headers=admin[1])
    assert refused.status_code == 403 and refused.json["code"] == "stage_not_allowed"
    assert store.read_env(OTHER)["STAGE"] == "development"


def test_the_new_branch_dialog_starts_an_instance(
    admin: Client, project: str, started: list[Job], repository: Repository
) -> None:
    """A person asks for it there, so the closed switch does not matter."""
    repository.commit(branch="asked")
    pushed("asked", created=True)  # the message about it came first
    assert automation.branch_created(NAME, "asked", user="admin1") == "orchard-packing-asked"
    assert started[0].details["branch"] == "asked"
    branches.forget(project)
    assert stages.DEFAULT == stages.DEVELOPMENT


def test_no_restore_test_by_itself(admin: Client, project: str, started: list[Job]) -> None:
    """Its checks read the modules of the restored copy, which an instance of apps does not have."""
    on(PROD, project, "production", "main")
    live.change({"restore_test_every_days": 7})
    assert PROD not in restore_test.due_instances()


def test_the_commits_of_a_fork_are_read_as_public(
    project: str, started: list[Job], repository: Repository, monkeypatch: pytest.MonkeyPatch
) -> None:
    on(OTHER, project, "development", "labels")
    head = repository.heads()["labels"]
    store.update_env(OTHER, **{code.APPS: store.read_env(OTHER)[code.APPS].replace("b" * 40, head)})
    asked = reads(monkeypatch)
    for named in (True, False):
        live.change({"project_fork_repositories": NAME if named else ""})
        found = app_instances.commit(projects.get(project) or {}, head)
        assert found and found["subject"] == "Print labels"
        repository.commit("Print them twice", branch="labels")
        waiting = app_instances.waiting(OTHER)
        assert waiting is not None and waiting[0] == mirror.folder(URL)
        assert (waiting[0].parent.name == "public") is named
        assert app_instances.history_folder(OTHER) == waiting[0]
        assert asked and set(asked) == {not named}
        asked.clear()
