"""A change of an ERPNext project's app on its way to production: what comparing two branches says, the checklist before
production, moving a branch there, and giving production another branch's code, with everything back when that fails."""

from __future__ import annotations

from typing import Any

import pytest
from tests.app_repository import APP, Repository, git
from tests.test_app_branch_copies import branched as branched
from tests.test_app_branches import apps_at, on
from tests.test_app_branches import project as project
from tests.test_app_branches import started as started
from tests.test_built_code import KEY, inside
from tests.test_built_code import built as built
from tests.test_framework_lifecycle import NAME as SAMPLE
from tests.test_framework_lifecycle import World
from tests.test_framework_lifecycle import world as world
from tests.test_project_apps import OTHER, PROD, STAGE, Client
from tests.test_project_apps import repository as repository
from tests.test_safe_copy import CopiedSample
from tests.test_safe_copy import copies as copies

from sudoo import projects
from sudoo.config import settings
from sudoo.core.jobs import Job, JobError
from sudoo.frameworks.frappe import code
from sudoo.instances import backups, built_code, store
from sudoo.projects import access, compare, merge_review, production_switch, promotion
from sudoo.web import credential_gate


def compared(client: Client, project: str, base: str, head: str) -> dict[str, Any]:
    answer = client[0].get(f"/api/v1/projects/{project}/compare?base={base}&head={head}&refresh=1")
    assert answer.status_code == 200, answer.json
    return dict(answer.json["data"])


def item(found: dict[str, Any], key: str) -> dict[str, Any]:
    return next(one for one in found["items"] if one["key"] == key)


# ---------------------------------------------------------------- comparing


def test_comparing_says_whether_the_data_is_migrated(admin: Client, project: str, repository: Repository) -> None:
    repository.commit("Words only", branch="words", README_dot_md="How to pack")
    found = compared(admin, project, "main", "words")
    assert (found["ahead"], found["behind"], found["files_changed"]) == (1, 0, 1)
    assert found["app"] == {"name": APP, "migration": "no", "reasons": [], "conflicts": []}
    assert found["modules"]["changed"] == [] and found["migrations"] == []
    repository.commit("Weigh", branch="words", **{f"{APP}__patches_dot_txt": f"{APP}.patches.weigh"})
    found = compared(admin, project, "main", "words")["app"]
    assert found["migration"] == "yes" and found["reasons"][0]["path"] == f"{APP}/patches.txt"


def test_code_that_is_not_read_counts_as_needing_a_migration(
    admin: Client, project: str, repository: Repository
) -> None:
    file = f"{APP}__weights_dot_py"
    repository.commit("Weigh", branch="words", **{file: "KG = 1\n" * 40_000})  # longer than a manifest may be
    assert compared(admin, project, "main", "words")["app"]["migration"] == "no"
    repository.commit("Weigh more", branch="words", **{file: "#" * (settings.code_check_max_file_kb * 1024 + 1)})
    assert compared(admin, project, "main", "words")["app"]["migration"] == "unsure"
    git(repository.folder, "checkout", "-q", "words")
    (repository.folder / APP / "weights.py").unlink()
    (repository.folder / APP / "weights.py").symlink_to("/etc/hostname")
    repository.commit("A link", branch="words")
    assert compared(admin, project, "main", "words")["app"]["migration"] == "unsure"


def test_a_merge_review(admin: Client, project: str, repository: Repository) -> None:
    review = merge_review.review(projects.get(project) or {}, "labels", "main", None)
    assert review["mergeable"]["state"] == "clean" and review["app"]["name"] == APP
    assert review["commits"][0]["subject"] == "Print labels" and review["production"] is False


# ---------------------------------------------------------------- the checklist


def test_the_checklist_of_a_branch(admin: Client, project: str, started: list[Job], repository: Repository) -> None:
    on(PROD, project, "production", "main")
    on(STAGE, project, "staging", "staging")
    repository.commit("Weigh", branch="staging", **{f"{APP}__patches_dot_txt": f"{APP}.patches.weigh"})
    url = f"/api/v1/projects/{project}/branches/staging/promotion-check?refresh=1"
    found = admin[0].get(url).json["data"]
    assert [one["key"] for one in found["items"]] == ["build", "backup", "migrations", "version", "lock", "capacity"]
    assert item(found, "version")["status"] == "ok" and "ERPNext" in item(found, "version")["text"]
    needs = item(found, "migrations")
    assert needs["status"] == "warning" and f"{APP}/patches.txt" in needs["text"]
    assert "odoo" not in str([one["text"] for one in found["items"]]).lower()


def test_another_version_and_a_merge_conflict_stop_it(project: str, started: list[Job], repository: Repository) -> None:
    on(PROD, project, "production", "main")
    on(STAGE, project, "staging", "staging")
    store.update_env(STAGE, FRAPPE_VERSION="15")
    mark = "<<<<<<< HEAD\nx = 1\n=======\nx = 2\n>>>>>>> other\n"
    repository.commit("Oops", branch="staging", **{f"{APP}__api_dot_py": mark})
    found = promotion.check(projects.get(project) or {}, "staging", refresh=True)
    assert item(found, "version")["status"] == "blocked" and item(found, "migrations")["status"] == "blocked"
    assert "unresolved merge conflicts" in item(found, "migrations")["text"]
    assert found["blocking"] and {"version", "migrations"} <= set(found["blocked"])


def test_code_that_cannot_be_compared_is_no_green_item(project: str, monkeypatch: pytest.MonkeyPatch) -> None:
    assert promotion.app_items(None, "It could not be read.")[0]["status"] == "warning"
    found = projects.get(project) or {}
    monkeypatch.setattr(compare.github_app, "connected", lambda: True)
    monkeypatch.setattr(compare.github_app, "token_for", lambda owner: "t")
    answer = {"ahead_by": 2, "files": [{"filename": f"{APP}/patches.txt"}]}
    monkeypatch.setattr(compare.github_app, "request", lambda *args, **more: answer)
    said = compare._from_github(found, "a" * 40, "b" * 40)
    assert (
        "app" not in said and said["files_changed"] == 1 and promotion.app_items(said, None)[0]["status"] == "warning"
    )


def test_a_locked_branch_and_the_stage_change(admin: Client, project: str, started: list[Job]) -> None:
    on(OTHER, project, "development", "labels")
    url = f"/api/v1/projects/{project}/branches/labels/stage"

    def move(**more: Any) -> Any:
        return admin[0].put(url, json={"stage": "production", "promote_anyway": True, **more}, headers=admin[1])

    assert move().status_code == 400  # production asks to be confirmed
    assert move(confirm_production=True).status_code == 200
    env = store.read_env(OTHER)
    assert (env["STAGE"], env["AUTO_UPDATE"], env["DELETE_AFTER_DAYS"]) == ("production", "false", "0")
    assert (projects.get(project) or {})["branches"]["labels"]["stage"] == "production"
    assert not started  # nothing runs for it
    history = admin[0].get(f"/api/v1/projects/{project}/branches/labels/history").json["data"]
    assert [(e["type"], e["from"], e["to"]) for e in history] == [("stage", "development", "production")]


# ---------------------------------------------------------------- production takes another branch


def switch(client: Client, project: str, branch: str, **more: Any) -> Any:
    body = {"confirm": "Orchard Foods", "confirm_production": True, "promote_anyway": True, **more}
    url = f"/api/v1/projects/{project}/branches/{branch}/production-switch"
    return client[0].post(url, json=body, headers=client[1])


def test_production_takes_the_code_of_a_branch(
    admin: Client, project: str, started: list[Job], monkeypatch: pytest.MonkeyPatch, repository: Repository
) -> None:
    monkeypatch.setattr(credential_gate, "confirmed", lambda *args, **more: {})
    on(PROD, project, "production", "main")
    offer = admin[0].get(f"/api/v1/projects/{project}/branches/labels/production-switch").json["data"]
    assert offer["available"] and "modules" not in offer["warning"]
    assert switch(admin, project, "labels", confirm="Something").status_code == 400
    repository.commit(branch="broken", **{f"{APP}__hooks_dot_py": None})
    refused = switch(admin, project, "broken")
    assert refused.status_code == 422 and "Nothing was changed" in refused.json["detail"] and not started
    assert switch(admin, project, "labels").status_code == 202
    assert started[0].instance == PROD and started[0].details["ran"] == production_switch.run


def test_it_needs_the_rights_in_both_branches(
    admin: Client, project: str, started: list[Job], monkeypatch: pytest.MonkeyPatch
) -> None:
    on(PROD, project, "production", "main")
    real = access.refusal

    def refusal(user: Any, permission: str, found: Any = None, branch: Any = None, *more: Any, **named: Any) -> Any:
        if branch == "main" and permission == "projects.manage":
            return 403, "Not in production."
        return real(user, permission, found, branch, *more, **named)

    monkeypatch.setattr(access, "refusal", refusal)
    assert switch(admin, project, "labels").status_code == 403 and not started


def run(world: World, branched: CopiedSample) -> Job:
    job = world.job()
    pid = store.read_env(SAMPLE)["PROJECT"]
    projects.record_branch(pid, "main", stage="production")
    production_switch.run(job, pid, SAMPLE, "staging", "admin1", True)
    return job


def test_the_switch_builds_first_and_backs_up(
    world: World, branched: CopiedSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    shown: list[bool] = []
    real = built_code._exchange
    monkeypatch.setattr(built_code, "_exchange", lambda *args, **more: (
        shown.append(production_switch.in_maintenance(SAMPLE)), real(*args, **more)))  # fmt: skip
    job = run(world, branched)
    env = store.read_env(SAMPLE)
    assert (env[KEY], env["GIT_BRANCH"], env["SAMPLE_CODE"]) == ("built:9", "staging", "9")
    assert inside(world, "data.txt").read_text() == "rows\nmigrated\n" and world.running()
    assert [one["kind"] for one in backups.of_instance(SAMPLE)] == ["before-update"]
    assert shown == [True] and not production_switch.in_maintenance(SAMPLE)
    stages = {name: one.get("stage") for name, one in (projects.get(env["PROJECT"]) or {})["branches"].items()}
    assert stages["staging"] == "production" and stages.get("main") is None
    assert "Production now runs staging." in {note["text"] for note in job.notes}


def test_a_switch_that_fails_puts_code_data_and_branch_back(
    world: World, branched: CopiedSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    branched.fails = "false"
    with pytest.raises(JobError, match="the instance was put back"):
        run(world, branched)
    env = store.read_env(SAMPLE)
    assert (env[KEY], env["GIT_BRANCH"]) == ("built:1", "main") and world.running()
    assert inside(world, "data.txt").read_text() == "rows\n"
    assert not production_switch.in_maintenance(SAMPLE)
    assert (projects.get(env["PROJECT"]) or {})["branches"]["main"]["stage"] == "production"


def test_code_that_cannot_be_built_leaves_production_alone(
    world: World, branched: CopiedSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: Any) -> Any:
        raise JobError("the build failed", hint="A mistake in the code.")

    monkeypatch.setattr(type(branched), "branch_code", broken)
    with pytest.raises(JobError):
        run(world, branched)
    assert world.running() and backups.of_instance(SAMPLE) == [] and store.read_env(SAMPLE)["GIT_BRANCH"] == "main"


# ---------------------------------------------------------------- the code of a branch


def test_the_code_of_a_branch(monkeypatch: pytest.MonkeyPatch, project: str, repository: Repository) -> None:
    from sudoo.config import Settings

    heads = repository.heads()
    built_with: list[dict[str, str]] = []

    def ensure(job: Job, recipe: Any, apps: Any, settings: Any, inspect: Any = None) -> str:
        built_with.append({app.name: app.commit for app in apps})
        return "apps:2"

    monkeypatch.setattr(code.images, "ensure", ensure)
    monkeypatch.setattr(code.guarded_git, "options", lambda url, listed="": ())
    env = {"FRAPPE_IMAGE": "apps:1", code.APPS: apps_at(heads["main"], "main")}
    job = Job("t", "t", "t", "t")
    found = code.on_branch(job, env, APP, "labels", "16", Settings())
    assert found is not None and found.image == "apps:2" and built_with[0][APP] == heads["labels"]
    assert built_with[0]["frappe"] == "a" * 40 and job.details["commits"][APP] == heads["labels"]  # type: ignore[index]
    now = {"FRAPPE_IMAGE": found.image, **found.values}
    assert code.on_branch(job, now, APP, "labels", "16", Settings()) is None
    from tests.app_repository import git

    git(repository.folder, "branch", "same", "labels")
    same = code.on_branch(job, now, APP, "same", "16", Settings())
    assert same is not None and same.image == "apps:2" and len(built_with) == 1  # nothing to build
    assert not same.needs.migration.migrate and '"ref": "same"' in same.values[code.APPS]
    with pytest.raises(JobError, match="has no app"):
        code.on_branch(job, env, "nothing", "labels", "16", Settings())
    with pytest.raises(JobError, match="cannot be used"):
        code.on_branch(job, env, APP, "--upload-pack=x", "16", Settings())
