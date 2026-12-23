# ruff: noqa: F401, F811 - the fixtures of test_repository_picker
"""REPOSITORIES_WITHOUT_PROJECT: who sees and uses the repositories that no project has yet. "creators" is what the panel
always did; "project_managers" leaves them to people who may manage projects, on every route, and a refusal never tells
whether the repository exists."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from flask import Flask
from tests.test_repository_picker import (
    PASSWORD,
    Client,
    FakeApp,
    app_lists,
    as_role,
    picker,
    repositories,
)

from sudoo import accounts, projects, roles
from sudoo.config import Settings, settings
from sudoo.projects import access
from sudoo.repos import access_check, github, github_app, modules
from sudoo.web.v1 import instances
from sudoo.web.v1 import products as products_api

FREE, ABSENT, HIDDEN, OWN = "rp/by-app", "rp/there-is-none", "rp/app-of-secret-project", "rp/of-open-project"
NO_PROJECT = {"rp/by-app", "rp/by-key", "rp/half"}
SAID = "This repository does not exist, or you may not use it."


@pytest.fixture
def restricted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "repositories_without_project", "project_managers")


@pytest.fixture
def member(app: Flask, app_lists: FakeApp, repositories: None) -> Iterator[Client]:
    """Someone with no rights on the panel who manages, so creates instances in, one project only."""
    if accounts.get("rp-member") is None:
        accounts.create("rp-member", "member", PASSWORD.format("member"), first_name="M", email="rp-m@example.com")
    project = projects.by_repository(OWN)
    assert project is not None
    grants = [{"type": "user", "id": "rp-member", "level": "admin"}]
    projects.change(
        project["id"], lambda p: {**p, "access": {**p["access"], "model": "project_roles", "grants": grants}}
    )
    access.forget_restrictions()
    yield as_role(app, "member")


@pytest.fixture
def reads(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The repositories that are read: GitHub and git are played."""
    asked: list[str] = []

    def reader(answer: Any) -> Callable[..., Any]:
        return lambda address, *a, **k: (asked.append(github.repo_id(address) or ""), answer)[1]

    monkeypatch.setattr(github, "branches", reader((["main"], "main", None)))
    monkeypatch.setattr(github, "access_report", reader([]))
    monkeypatch.setattr(github, "heads", reader(({"main": "1" * 40}, "main", None)))
    monkeypatch.setattr(access_check, "check", reader({"ok": True, "problems": [], "checked_at": 1}))
    monkeypatch.setattr(modules, "of_branch", reader({"modules": []}))
    return asked


def readings(client: Client, name: str) -> list[Any]:
    """Every way to read something of a repository by its name."""
    address = f"https://github.com/{name}"
    return [
        client[0].get(f"/api/v1/repositories/{path}", query_string={"url": address, "branch": "main"})
        for path in ("branches", "access", "access-check", "modules")
    ]


def create(client: Client, name: str) -> Any:
    body = {"repo": f"https://github.com/{name}", "branch": "main", "version": "18.0", "edition": "community"}
    return client[0].post("/api/v1/instances", json=body, headers=client[1])


# ---------------------------------------------------------------- the setting


def test_what_the_panel_always_did_is_the_default() -> None:
    assert Settings.model_fields["repositories_without_project"].default == "creators"


# ---------------------------------------------------------------- the list


def test_by_default_everybody_who_creates_instances_sees_them(app: Flask, member: Client) -> None:
    assert set(picker(member)["mine"]) == {FREE, OWN}  # a key no project has: only with github.manage, as before
    for role in ("admin", "maintainer"):
        assert set(picker(as_role(app, role))["mine"]) >= NO_PROJECT, role


def test_only_project_managers_see_them(app: Flask, member: Client, restricted: None) -> None:
    found = picker(member)
    assert set(found["mine"]) == {OWN} and found["meta"]["total"] == len(found["data"])
    assert found["meta"]["installations"] == []  # where to add one of them: not theirs to choose
    for role in ("admin", "maintainer"):
        assert set(picker(as_role(app, role))["mine"]) >= NO_PROJECT, role
    assert not set(picker(as_role(app, "developer"))["mine"]) & NO_PROJECT  # of the open project at the most
    assert as_role(app, "viewer")[0].get("/api/v1/github/repositories").status_code == 403


def test_the_search_does_not_find_them(member: Client, restricted: None) -> None:
    for words in ("by-app", "rp by", FREE):
        found = picker(member, words)
        assert found["data"] == [] and found["meta"]["total"] == 0


def test_a_list_kept_from_somebody_else_is_filtered_too(
    app: Flask,
    member: Client,
    app_lists: FakeApp,
    restricted: None,
) -> None:
    assert FREE in picker(as_role(app, "maintainer"))["mine"]
    asked = app_lists.asked
    assert set(picker(member)["mine"]) == {OWN} and app_lists.asked == asked  # from the cache
    when, known = github_app._repositories[5]
    github_app._repositories[5] = (when - 3600, known)
    app_lists.down = True
    found = picker(member)  # what was known while GitHub does not answer
    assert set(found["mine"]) == {OWN} and found["meta"]["complete"] is False


def test_the_choice_counts_at_once(member: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    assert FREE in picker(member)["mine"]
    monkeypatch.setattr(settings, "repositories_without_project", "project_managers")
    assert FREE not in picker(member)["mine"]


def test_a_right_in_one_project_only_is_not_enough_and_the_panels_is(
    app: Flask, member: Client, restricted: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    own = projects.by_repository(OWN)
    user = {"name": "rp-member", "role": "member"}
    assert access.allowed(user, "projects.manage", own) and FREE not in picker(member)["mine"]
    given = roles.permissions
    monkeypatch.setattr(roles, "permissions", lambda role: given(role) - {"projects.manage"})
    assert not set(picker(as_role(app, "maintainer"))["mine"]) & NO_PROJECT  # also those with a deploy key


# ---------------------------------------------------------------- by its name


def test_by_default_a_direct_call_works_as_before(app: Flask, member: Client, reads: list[str]) -> None:
    branches, report, check, listed = readings(member, FREE)
    assert (branches.status_code, report.status_code) == (200, 200)
    assert (check.status_code, listed.status_code) == (403, 403)  # creating outside their project never was theirs
    assert reads == [FREE, FREE]
    assert [r.status_code for r in readings(as_role(app, "maintainer"), FREE)] == [200] * 4
    for role in ("developer", "viewer"):
        assert [r.status_code for r in readings(as_role(app, role), FREE)] == [200, 200, 403, 403], role


def test_a_direct_call_is_refused_and_tells_nothing(
    app: Flask, member: Client, reads: list[str], restricted: None
) -> None:
    for client in (member, as_role(app, "developer"), as_role(app, "viewer")):
        said = {name: [(r.status_code, r.get_json()["detail"]) for r in readings(client, name)[:2]]
                for name in (FREE, "RP/By-App", "rp/by-key", ABSENT, HIDDEN)}  # fmt: skip
        assert all(answers == [(404, SAID)] * 2 for answers in said.values()), said
    for name in (FREE, ABSENT, HIDDEN):
        assert [(r.status_code, r.get_json()["detail"]) for r in readings(member, name)] == [(404, SAID)] * 4
    assert reads == []  # refused before anything is read
    assert [r.status_code for r in readings(member, OWN)] == [200] * 4  # their own project's
    assert [r.status_code for r in readings(as_role(app, "maintainer"), FREE)] == [200] * 4


# ---------------------------------------------------------------- starting something from it


def test_no_instance_is_created_from_it(
    app: Flask, member: Client, restricted: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[str] = []
    monkeypatch.setattr(instances, "_start_creation", lambda data, repo, *a, **k: (started.append(repo), ({}, 202))[1])
    for name in (FREE, ABSENT, HIDDEN):
        answer = create(member, name)
        assert (answer.status_code, answer.get_json()["detail"]) == (404, SAID), name
    assert started == []
    assert create(member, OWN).status_code == 202 and create(as_role(app, "maintainer"), FREE).status_code == 202


@pytest.mark.parametrize(("action", "field"), [("connect-repository", "repo"), ("add-submodule", "url")])
def test_no_instance_is_given_it(app: Flask, member: Client, monkeypatch: pytest.MonkeyPatch, action: str,
                                 field: str) -> None:  # fmt: skip
    from flask import g

    monkeypatch.setattr(instances, "has_repository", lambda name: action != "connect-repository")
    monkeypatch.setattr(instances.store, "read_env", lambda name: {"STAGE": "development"})
    monkeypatch.setattr(instances.projects, "of_workspace_instance", lambda name: None)

    def job(user: str, role: str, name: str) -> int | str:
        from werkzeug.exceptions import HTTPException

        with app.test_request_context("/"):
            g.user = {"name": user, "role": role}
            try:
                instances._job_for(action, "rp-instance", {field: f"https://github.com/{name}", "branch": "main"})
            except HTTPException as refused:
                return f"{refused.code} {refused.description}"
        return 200

    assert job("rp-member", "member", FREE) == 200  # as before
    monkeypatch.setattr(settings, "repositories_without_project", "project_managers")
    for name in (FREE, ABSENT, HIDDEN):
        assert job("rp-member", "member", name) == f"404 {SAID}"
    assert job("rp-maintainer", "maintainer", FREE) == 200


@pytest.mark.parametrize(("action", "field"), [("connect-repository", "repo"), ("add-submodule", "url")])
def test_an_instance_of_another_server_is_not_given_it(app: Flask, member: Client, monkeypatch: pytest.MonkeyPatch,
                                                       action: str, field: str) -> None:  # fmt: skip
    """Those requests are passed on to the server's agent before their view runs."""
    from sudoo.premium import servers

    monkeypatch.setattr(servers, "remote", lambda name: {"server": "srv-a", "env": {}} if name == "far-away" else None)
    passed: list[str] = []

    def pass_on() -> Any:
        from flask import request

        if request.path.startswith("/api/v1/instances/far-away/"):
            passed.append(str((request.get_json() or {}).get(field)))
            return "", 202
        return None

    monkeypatch.setitem(app.before_request_funcs, None, [*app.before_request_funcs[None], pass_on])
    path = f"/api/v1/instances/far-away/actions/{action}"

    def ask(client: Client, name: str) -> int:
        answer = client[0].post(path, json={field: f"https://github.com/{name}"}, headers=client[1])
        assert answer.status_code == 202 or answer.get_json()["detail"] == SAID
        return int(answer.status_code)

    assert ask(member, FREE) == 202
    monkeypatch.setattr(settings, "repositories_without_project", "project_managers")
    maintainer = as_role(app, "maintainer")
    assert [ask(member, name) for name in (FREE, ABSENT, HIDDEN, OWN)] == [404, 404, 404, 202]
    assert ask(maintainer, FREE) == 202 and len(passed) == 3


def test_a_plain_project_is_not_connected_to_it(
    app: Flask, member: Client, reads: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    plain = projects.create_plain(name="Rp plain", odoo_version="18.0", edition="community", user="t")
    grants = [{"type": "user", "id": "rp-member", "level": "admin"}]
    projects.change(plain["id"], lambda p: {**p, "access": {**p["access"], "model": "project_roles", "grants": grants}})
    access.forget_restrictions()
    path = f"/api/v1/projects/{plain['id']}/connect-repository"
    try:
        monkeypatch.setattr(settings, "repositories_without_project", "project_managers")
        for name in (FREE, ABSENT, HIDDEN):
            answer = member[0].post(path, json={"repository": name}, headers=member[1])
            assert (answer.status_code, answer.get_json()["detail"]) == (404, SAID)
        assert reads == []
        monkeypatch.setattr(settings, "repositories_without_project", "creators")
        assert member[0].post(path, json={"repository": FREE}, headers=member[1]).status_code == 200
    finally:
        projects.remove(plain["id"])


# ---------------------------------------------------------------- Code access


def test_code_access_follows_it(
    app: Flask,
    app_lists: FakeApp,
    repositories: None,
    restricted: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    given = roles.permissions
    monkeypatch.setattr(roles, "permissions", lambda role: given(role) - {"projects.manage"})
    client, headers = as_role(app, "maintainer")  # may manage repository access, but not projects
    for path in ("push-messages", "deploy-keys"):
        assert not {r["repo"] for r in client.get(f"/api/v1/{path}").get_json()["data"]} & NO_PROJECT, path
    known = github.public_key("rp/by-key")
    calls = [
        lambda name: client.post("/api/v1/deploy-keys", json={"repo": name}, headers=headers),
        lambda name: client.delete(f"/api/v1/deploy-keys/{name}", headers=headers),
        lambda name: client.post("/api/v1/push-messages", json={"repo": name}, headers=headers),
        lambda name: client.delete(f"/api/v1/push-messages/{name}", headers=headers),
        lambda name: client.post("/api/v1/repository-setup", json={"repo": name}, headers=headers),
        lambda name: client.get(f"/api/v1/repository-setup/{name}"),
        lambda name: client.post(f"/api/v1/repository-setup/{name}/way", json={"way": "key"}, headers=headers),
    ]
    for at, call in enumerate(calls):
        for name in ("rp/by-key", ABSENT):
            answer = call(name)
            assert (answer.status_code, answer.get_json()["detail"]) == (404, SAID), (at, name)
    assert github.public_key("rp/by-key") == known and not github.has_key(ABSENT)


# ---------------------------------------------------------------- products


def test_a_product_does_not_tell_its_repository(
    app: Flask, member: Client, restricted: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo import products

    monkeypatch.setattr(settings, "products_enabled", True)
    monkeypatch.setattr(products_api.product_status, "lifecycle", lambda product: "published")  # not only a draft
    fields = {"name": "Rp product", "repository": FREE, "modules": ["rp_module"], "versions": ["18.0"]}
    product = products.create(fields, "t", None)
    path = f"/api/v1/products/{product['id']}"
    try:
        told = {role: as_role(app, role)[0].get(path).get_json()["data"]["repository"] for role in ("admin", "viewer")}
        assert told["admin"]["full_name"] == FREE and told["viewer"] is None
        assert FREE not in as_role(app, "viewer")[0].get("/api/v1/products").get_data(as_text=True)
        monkeypatch.setattr(settings, "repositories_without_project", "creators")
        assert as_role(app, "viewer")[0].get(path).get_json()["data"]["repository"]["full_name"] == FREE
        monkeypatch.setattr(settings, "repositories_without_project", "project_managers")
        given = roles.permissions
        monkeypatch.setattr(roles, "permissions", lambda role: given(role) - {"projects.manage"})
        client, headers = as_role(app, "admin")  # may define products, but not manage projects
        for name in (FREE, ABSENT):
            for answer in (
                client.post("/api/v1/products", json={**fields, "repository": name}, headers=headers),
                client.patch(path, json={"repository": name}, headers=headers),
                client.post(f"{path}/refresh", json={}, headers=headers),
            ):
                assert (answer.status_code, answer.get_json()["detail"]) == (404, SAID)
    finally:
        products.remove(str(product["id"]))
