"""ERPNext projects with a repository (projects/repository_app.py, web/v1/project_apps.py): a new project from a
repository, and connecting a project that has none. The repository is a real one on this computer."""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from flask.testing import FlaskClient
from tests.app_repository import APP, NAME, Repository, at_github, reads

from sudoo import frameworks, projects
from sudoo.config import live, settings
from sudoo.exposure import named_tunnel
from sudoo.frameworks.frappe import FrappeFramework, code
from sudoo.instances import managed_names, store
from sudoo.projects import access, branches, repository_app
from sudoo.repos import github, mirror

Client = tuple[FlaskClient, dict[str, str]]
URL = f"https://github.com/{NAME}"
FRAPPE = {"name": "frappe", "url": "https://github.com/frappe/frappe", "ref": "v16.68.0"}
ERPNEXT = {"name": "erpnext", "url": "https://github.com/frappe/erpnext", "ref": "v16.64.0"}
PROD, STAGE, OTHER = "oa-prod", "oa-stage", "oa-other"


@pytest.fixture
def repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Repository]:
    """The repository, Frappe on offer, and two releases of each app to choose from."""
    made = Repository(tmp_path / "orchard-packing")
    at_github(monkeypatch, made)
    offered = settings.model_copy(update={"frappe_enabled": True})
    monkeypatch.setitem(frameworks._REGISTRY._made, "frappe", FrappeFramework(offered))
    listed = [
        {**one, "required": one is FRAPPE, "releases": [one["ref"], "v16.60.0"], "problem": None}
        for one in (FRAPPE, ERPNEXT)
    ]
    monkeypatch.setattr(FrappeFramework, "offered_apps", lambda self, version: listed)
    before = {one["id"] for one in projects.all_projects()}
    yield made
    for one in projects.all_projects():
        if one["id"] not in before:
            projects.remove(one["id"])
            branches.forget(one["id"])
    for name in (PROD, STAGE, OTHER):
        shutil.rmtree(store.folder(name), ignore_errors=True)
    shutil.rmtree(settings.manager_dir / "mirrors", ignore_errors=True)


def instance(name: str, project: str, stage: str, ref: str = "main", app: bool = True, url: str = URL) -> None:
    folder = store.folder(name)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "docker-compose.yml").write_text("services: {}\n")
    apps = [code.App(**one, commit="a" * 40) for one in (FRAPPE, {**ERPNEXT, "ref": "v16.60.0"})]
    if app:
        apps.append(code.App(APP, url, ref, "b" * 40))
    store.write_env(name, {
        "GATEWAY_PORT": 38700 + 2 * (PROD, STAGE, OTHER).index(name), "STAGE": stage, "PROJECT": project, "GIT_BRANCH": "",
        "AUTO_UPDATE": "false", "AUTO_UPGRADE": "false", "AUTO_PAUSE": "false", "DELETE_AFTER_DAYS": "0", "CREATED_AT": 1,
        "FRAMEWORK": "frappe", "FRAPPE_VERSION": "16", "FRAPPE_IMAGE": "apps:1", code.APPS: code.to_env(apps),
    })  # fmt: skip


def create(client: Client, **changes: Any) -> Any:
    body = {"framework": "frappe", "repository": NAME, **changes}
    return client[0].post("/api/v1/projects", json=body, headers=client[1])


def plain() -> str:
    found = projects.create_plain(framework="frappe", odoo_version="", edition="", user="admin1", name="Orchard Foods")
    return str(found["id"])


def connect(client: Client, project: str, **more: Any) -> Any:
    url = f"/api/v1/projects/{project}/connect-repository"
    return client[0].post(url, json={"repository": URL, **more}, headers=client[1])


def test_a_new_project_from_a_repository(admin: Client, repository: Repository) -> None:
    head = repository.app()
    repository.commit("Print labels", branch="labels")
    answer = create(admin, name="Orchard Foods")
    assert answer.status_code == 201, answer.json
    data = answer.json["data"]
    assert (data["framework"], data["kind"], data["odoo"]) == ("frappe", "repository", None)
    assert data["repository"]["full_name"] == NAME and "repository_app" in data["capabilities"]
    assert data["code"] == {"app": APP, "supports": ["16"], "version": "16", "apps": [FRAPPE, ERPNEXT]}
    assert data["default_branch"] == "main"
    shown = admin[0].get(f"/api/v1/projects/{data['id']}").json["data"]
    assert {b["name"]: b["stage"] for b in shown["branches_list"]} == {"main": "development", "labels": "development"}
    assert next(b for b in shown["branches_list"] if b["name"] == "main")["commit"]["full_sha"] == head
    assert projects.get(data["id"])["seen"] == ["labels", "main"]  # type: ignore[index]
    assert create(admin).status_code == 409  # it has a project already


def test_what_a_repository_holds_is_told_before(admin: Client, repository: Repository) -> None:
    repository.app(frappe=">=15.0.0,<17.0.0")
    answer = admin[0].get(f"/api/v1/projects/repository-app?framework=frappe&repository={NAME}")
    assert answer.status_code == 200, answer.json
    data = answer.json["data"]
    assert (data["app"], data["supports"], data["default_branch"]) == (APP, ["15", "16"], "main")
    assert data["versions"] == ["15", "16"] and data["suggested"] == {"version": "16", "apps": [FRAPPE, ERPNEXT]}


@pytest.mark.parametrize(
    ("changes", "status", "says"),
    [
        ({"version": "15"}, 400, "Send the apps for this version too"),
        ({"version": "15", "apps": [{**FRAPPE, "ref": "v15.1.0"}]}, 409, "works with version 16, not with 15"),
        ({"apps": [ERPNEXT]}, 400, "has no frappe"),
        ({"apps": [FRAPPE]}, 409, "needs the app erpnext"),
        ({"apps": [{**FRAPPE, "ref": "version-16"}, ERPNEXT]}, 400, "is not a release"),
        ({"apps": [FRAPPE, ERPNEXT, {"name": APP, "url": URL, "ref": "main"}]}, 400, "comes from the project's"),
        ({"apps": [{**FRAPPE, "ref": "--upload-pack=id"}, ERPNEXT]}, 400, "not a branch or tag"),
        ({"create": {"owner": "acme", "name": "new"}}, 400, "holds the app already"),
        ({"framework": "nothing"}, 400, "does not offer"),
        ({"repository": "nowhere"}, 400, "Give the repository's address"),
    ],
)
def test_choices_that_do_not_fit_are_refused(
    admin: Client, repository: Repository, changes: dict[str, Any], status: int, says: str
) -> None:
    repository.app(hooks=f'app_name = "{APP}"\nrequired_apps = ["erpnext"]\n')
    before = len(projects.all_projects())
    answer = create(admin, **changes)
    assert answer.status_code == status and says in answer.json["detail"], answer.json
    assert len(projects.all_projects()) == before


def test_a_repository_that_is_no_app_is_refused(admin: Client, repository: Repository) -> None:
    assert "empty" in create(admin).json["detail"]
    repository.commit(README_dot_md="An Odoo module, perhaps")
    answer = create(admin)
    assert answer.status_code == 409 and "not a Frappe app" in answer.json["detail"]


def test_a_repository_the_panel_cannot_read(
    admin: Client, monkeypatch: pytest.MonkeyPatch, repository: Repository
) -> None:
    monkeypatch.setattr(github, "heads", lambda *args: ({}, None, "GitHub cannot read it."))
    answer = create(admin)
    assert answer.status_code == 400 and answer.json["detail"] == "GitHub cannot read it."


def test_a_repository_somebody_may_not_use_is_not_revealed(
    admin: Client, repository: Repository, monkeypatch: pytest.MonkeyPatch
) -> None:
    repository.app()
    pid = plain()
    monkeypatch.setattr(access, "repository_refusal", lambda user, name: (404, "This repository does not exist, or..."))
    monkeypatch.setattr(github, "heads", lambda *args: pytest.fail("it was read"))
    assert create(admin).status_code == 404 and connect(admin, pid).status_code == 404
    asked = admin[0].get(f"/api/v1/projects/repository-app?framework=frappe&repository={NAME}")
    assert asked.status_code == 404
    monkeypatch.setattr(access, "refusal", lambda *args, **more: (403, "no"))
    assert admin[0].get(f"/api/v1/projects/repository-app?framework=frappe&repository={NAME}").status_code == 403


def test_a_repository_of_a_project_somebody_does_not_see_answers_as_a_missing_one(
    admin: Client, repository: Repository, monkeypatch: pytest.MonkeyPatch
) -> None:
    repository.app()
    pid = plain()
    assert create(admin).status_code == 201 and create(admin).status_code == 409
    seen, there, asked = access.sees_project, github.heads, []

    def heads(address: str, *more: Any) -> Any:
        asked.append(address)
        return there(address, *more) if address == URL else ({}, None, f"{github.repo_name(address)} cannot be read.")

    monkeypatch.setattr(github, "heads", heads)
    monkeypatch.setattr(access, "sees_project", lambda user, one, *more: one["id"] == pid and seen(user, one, *more))
    look, missing = "/api/v1/projects/repository-app", "Orchard-Foods/there-is-none"

    def answers(name: str) -> list[tuple[int, str]]:
        found = [
            admin[0].get(look, query_string={"framework": "frappe", "repository": name}),
            admin[0].get(look, query_string={"project": pid, "repository": name}),
            create(admin, repository=name),
            connect(admin, pid, repository=name),
        ]
        return [(one.status_code, one.json["detail"].replace(name, "it")) for one in found]

    assert answers(NAME) == answers(missing) == [(400, "it cannot be read.")] * 4
    assert URL not in asked


def test_connecting_gives_the_instances_of_the_app_their_branch(
    admin: Client, repository: Repository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Those that run it from a branch; nothing else of them changes, and their address stays."""
    repository.app()
    repository.commit(branch="next")
    pid = plain()
    instance(PROD, pid, "production")
    instance(STAGE, pid, "staging", ref="next")
    instance(OTHER, pid, "development", app=False)
    envs = {name: dict(store.read_env(name)) for name in (PROD, STAGE, OTHER)}
    named = {name: (managed_names.wanted(name), named_tunnel.wanted_label(envs[name], "x")) for name in envs}
    asked = admin[0].get(f"/api/v1/projects/repository-app?project={pid}&repository={NAME}").json["data"]
    assert asked["adopts"] == [{"instance": PROD, "branch": "main"}, {"instance": STAGE, "branch": "next"}]
    assert asked["suggested"]["apps"] == [FRAPPE, {**ERPNEXT, "ref": "v16.60.0"}]  # as production has them
    answer = connect(admin, pid)
    assert answer.status_code == 200, answer.json
    assert answer.json["data"]["adopted"] == [PROD, STAGE]
    assert answer.json["data"]["code"]["apps"][1]["ref"] == "v16.60.0"
    kept = {"GIT_BRANCH", repository_app.KEEP_ADDRESS}
    for name, env in envs.items():
        now = store.read_env(name)
        assert {k: v for k, v in now.items() if k not in kept} == {k: v for k, v in env.items() if k not in kept}
        assert (managed_names.wanted(name), named_tunnel.wanted_label(now, "x")) == named[name]
    shown = admin[0].get(f"/api/v1/projects/{pid}").json["data"]
    listed = {b["name"]: (b["stage"], b["instances"]) for b in shown["branches_list"]}
    assert listed == {"main": ("production", [PROD]), "next": ("staging", [STAGE])}
    assert shown["plain_instances"] == [OTHER] and shown["production_branches"] == ["main"]
    assert repository_app.commit_of(PROD) == "b" * 40 and repository_app.commit_of(OTHER) == ""


def test_a_branch_has_the_instances_of_one_stage(admin: Client, repository: Repository) -> None:
    repository.app()
    pid = plain()
    instance(PROD, pid, "production")
    instance(STAGE, pid, "staging")  # the same branch
    instance(OTHER, pid, "development", url="https://github.com/somebody/orchard-packing")
    assert connect(admin, pid).json["data"]["adopted"] == [PROD]
    assert branches.plain_instances(projects.get(pid) or {}) == [OTHER, STAGE]


def test_connecting_again_or_a_project_elsewhere_is_refused(admin: Client, repository: Repository) -> None:
    repository.app()
    pid = plain()
    assert connect(admin, pid).status_code == 200
    assert connect(admin, pid).status_code == 409
    other = projects.create_plain(framework="frappe", odoo_version="", edition="", user="admin1", name="Another")
    refused = connect(admin, str(other["id"]))
    assert refused.status_code == 409 and "Orchard Foods" in refused.json["detail"]


def test_the_version_and_apps_of_new_instances_change(admin: Client, repository: Repository) -> None:
    repository.app()
    pid = create(admin).json["data"]["id"]

    def change(**values: Any) -> Any:
        return admin[0].patch(f"/api/v1/projects/{pid}", json={"code": values}, headers=admin[1])

    newer = [{**FRAPPE, "ref": "v16.69.0"}, ERPNEXT]
    assert change(apps=newer).json["data"]["code"]["apps"] == newer
    assert change(version="15").status_code == 409
    assert change().status_code == 400 and change(app="other").status_code == 400
    odoo = projects.create_plain(name="Odoo things", odoo_version="18.0", user="admin1")
    refused = admin[0].patch(f"/api/v1/projects/{odoo['id']}", json={"code": {"version": "16"}}, headers=admin[1])
    assert refused.status_code == 409
    assert "code" not in admin[0].get(f"/api/v1/projects/{odoo['id']}").json["data"]


def test_a_project_without_a_repository_is_as_before(admin: Client, repository: Repository) -> None:
    pid = plain()
    instance(PROD, pid, "production")
    shown = admin[0].get(f"/api/v1/projects/{pid}").json["data"]
    assert shown["kind"] == "plain" and shown["repository"] is None and "code" not in shown
    assert shown["branches_list"] == [] and repository_app.of_instance(PROD) is None


def test_every_refusal_has_words_of_its_own_in_the_web_app() -> None:
    """The code and values of a refusal are what web/src/i18n/app-projects.ts says it with, in both languages."""
    import re

    root = Path(__file__).parent.parent
    read = [
        (root / "src/sudoo" / path).read_text()
        for path in ("frameworks/frappe/repository.py", "projects/repository_app.py", "projects/app_instances.py")
    ]
    codes = set(re.findall(r'"((?:app|branch|repository)_[a-z_]+)"', "".join(read)))
    codes -= {"app_name", "repository_app"} | {"app_title"}
    words = (root / "web/src/i18n/app-projects.ts").read_text()
    for code_ in sorted(codes | {"app_name"}):
        assert len(re.findall(rf"^    {code_}: \(", words, re.MULTILINE)) == 2, code_


def test_a_refusal_is_told_with_its_code(admin: Client, repository: Repository) -> None:
    repository.app("erpnext")
    refused = create(admin).json
    assert (refused["code"], refused["values"]) == ("app_official", {"app": "erpnext"})


@pytest.mark.parametrize("named", [True, False])
def test_a_repository_of_a_fork_is_read_as_public_before_it_has_a_project_and_after(
    admin: Client, repository: Repository, monkeypatch: pytest.MonkeyPatch, named: bool
) -> None:
    head = repository.app()
    live.change({"project_fork_repositories": NAME if named else ""})
    asked = reads(monkeypatch)
    try:
        look = f"/api/v1/projects/repository-app?framework=frappe&repository={NAME}"
        assert admin[0].get(look).json["data"]["app"] == APP
        assert asked and set(asked) == {not named}
        asked.clear()
        assert create(admin).status_code == 201
        assert asked and set(asked) == {not named}
        asked.clear()
        framework = repository_app.framework_for("frappe")
        assert framework is not None and repository_app.read(framework, NAME, head).name == APP
        assert set(asked) == {not named}
        assert (mirror.folder(URL).parent.name == "public") is named
        public = settings.manager_dir / "mirrors" / "public"
        assert public.exists() is named and mirror.folder(URL).exists()  # no other copy of it was made
    finally:
        live.change({"project_fork_repositories": None})


@pytest.mark.parametrize("named", [True, False])
def test_connecting_a_repository_of_a_fork_reads_it_as_public(
    admin: Client, repository: Repository, monkeypatch: pytest.MonkeyPatch, named: bool
) -> None:
    repository.app()
    project = plain()
    live.change({"project_fork_repositories": NAME if named else ""})
    asked = reads(monkeypatch)
    try:
        answer = connect(admin, project)
        assert answer.status_code == 200, answer.json
        assert asked and set(asked) == {not named}
    finally:
        live.change({"project_fork_repositories": None})
