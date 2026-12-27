# ruff: noqa: F401, F811 - the fixtures of test_repository_picker
"""REPOSITORIES_WITHOUT_PROJECT: who sees and uses the repositories that no project has yet. "creators" is what the panel
always did; "project_managers" leaves them to people who may manage projects, on every route, and a refusal never tells
whether the repository exists."""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from flask import Flask
from tests.test_api import Caller
from tests.test_repository_picker import (
    PASSWORD,
    Client,
    FakeApp,
    app_lists,
    as_role,
    picker,
    repositories,
)

from sudoo import accounts, api_tokens, frameworks, projects, roles
from sudoo.config import Settings, settings
from sudoo.core import jobs
from sudoo.core.jobs import Job
from sudoo.frameworks.frappe import FrappeFramework
from sudoo.instances import store
from sudoo.projects import access
from sudoo.repos import access_check, github, github_app, mirror, modules, preflight
from sudoo.web.v1 import instances
from sudoo.web.v1 import products as products_api

FREE, ABSENT, HIDDEN, OWN = "rp/by-app", "rp/there-is-none", "rp/app-of-secret-project", "rp/of-open-project"
NO_PROJECT = {"rp/by-app", "rp/by-key", "rp/half"}
REAL_UNREACHABLE = preflight.unreachable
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


@pytest.fixture
def git_answers(monkeypatch: pytest.MonkeyPatch, readable_repositories: None) -> list[str]:
    """The repositories of HIDDEN and OWN can be read and have the branches main and quiet; what is asked for."""
    asked: list[str] = []

    def git(args: list[str], cwd: Any = None, seconds: int | None = None) -> tuple[bool, str, str]:
        address, ref = args[-2], args[-1]
        asked.append(f"{github.repo_id(address)} {ref}")
        if github.repo_id(address) not in (HIDDEN, OWN):
            return False, "", "remote: Repository not found."
        return True, f"{'1' * 40}\t{ref}\n" if ref in ("refs/heads/main", "refs/heads/quiet", "HEAD") else "", ""

    def of_branch(address: str, branch: str, refresh: bool = False) -> dict[str, Any]:
        ok, head, _ = git(["ls-remote", "--heads", "--", address, f"refs/heads/{branch}"])
        if not ok:
            raise mirror.GitError(f"The repository {github.repo_name(address)} cannot be read.")
        if not head:
            raise modules.BranchMissing(f"The repository has no branch {branch}.")
        return {"modules": []}

    monkeypatch.setattr(preflight, "_git", git)
    monkeypatch.setattr(preflight, "unreachable", REAL_UNREACHABLE)
    monkeypatch.setattr(modules, "of_branch", of_branch)
    monkeypatch.setattr(github_app, "sync_if_stale", lambda *a, **k: None)
    return asked


@pytest.fixture
def plain(monkeypatch: pytest.MonkeyPatch, member: Client) -> Iterator[str]:
    """An instance without a repository, in a project without one; `jobs.start` only says that it was asked."""
    from tests.test_projects import _instance

    monkeypatch.setattr(jobs, "start", lambda name, action, kind, fn, *a, user="", **k: Job(name, action, kind, user))
    project = str(projects.create_plain(name="RP plain", odoo_version="18.0", user="admin1", origin="demo")["id"])
    _instance("plain-one", None, None)
    _instance("erp-old", "development", OWN)
    yield project
    own = store.read_env("plain-one").get("PROJECT") if store.exists("plain-one") else None
    for name in ("plain-one", "erp-old"):
        shutil.rmtree(store.folder(name), ignore_errors=True)
    projects.remove(project)
    if own and projects.get(own):  # the project it got by itself: other files start without it
        projects.remove(own)


def _tried(client: Client, name: str, branch: str, plain: str) -> list[tuple[int, str]]:
    """What the ways to use a repository answer: a new instance of the branch, giving it to an instance and to a
    project without one, the list of its modules, and adding it as a submodule."""
    address = f"https://github.com/{name}"
    body = {"repo": address, "branch": branch, "version": "18.0", "edition": "community"}
    actions, headers = "/api/v1/instances/plain-one/actions", client[1]
    answers = [
        client[0].post("/api/v1/instances", json=body, headers=headers),
        client[0].post(f"{actions}/connect-repository", json={"repo": address, "branch": branch}, headers=headers),
        client[0].get("/api/v1/repositories/modules", query_string={"url": address, "branch": branch}),
    ]
    submodule = client[0].post(
        "/api/v1/instances/erp-old/actions/add-submodule", json={"url": address, "branch": branch}, headers=headers
    )
    answers.append(submodule)
    if name != OWN:
        path = f"/api/v1/projects/{plain}/connect-repository"
        answers.append(client[0].post(path, json={"repository": address}, headers=headers))
    return [
        (r.status_code, json.dumps({k: v for k, v in r.get_json().items() if k != "request_id"}, sort_keys=True))
        for r in answers
    ]


@pytest.fixture
def maintainer(app: Flask, member: Client, plain: str, monkeypatch: pytest.MonkeyPatch) -> Client:
    """Who sees the project of OWN without its branch quiet, and not the project of HIDDEN."""

    def heads(address: str) -> tuple[dict[str, str], str | None, str | None]:
        return {}, None, f"{github.repo_name(address)} cannot be read."

    monkeypatch.setattr(github, "heads", heads)
    monkeypatch.setattr(instances, "_start_creation", lambda *a, **k: ({}, 202))
    project = projects.by_repository(OWN)
    assert project is not None
    closed = {"quiet": {"restricted": True, "grants": []}}
    projects.change(project["id"], lambda p: {
        **p, "branches": {"main": {}, "quiet": {}},
        "access": {"mode": "panel_roles", "grants": [], "branches": closed}})  # fmt: skip
    access.forget_restrictions()
    access_check.forget()
    return as_role(app, "maintainer")


def _the_same(client: Client, plain: str) -> tuple[list[int], list[int]]:
    """Asserts that HIDDEN answers as ABSENT and the branch quiet as one that does not exist; their statuses."""
    for branch in ("main", "nope"):
        absent = [(status, said.replace(ABSENT, HIDDEN)) for status, said in _tried(client, ABSENT, branch, plain)]
        assert _tried(client, HIDDEN, branch, plain) == absent, branch
    nope = [(status, said.replace("nope", "quiet")) for status, said in _tried(client, OWN, "nope", plain)]
    assert _tried(client, OWN, "quiet", plain) == nope
    return [status for status, _ in absent], [status for status, _ in nope]


@pytest.mark.parametrize("choice", ["creators", "project_managers"])
def test_a_hidden_repository_or_branch_is_answered_as_a_missing_one_wherever_it_is_used(
    maintainer: Client, plain: str, monkeypatch: pytest.MonkeyPatch, git_answers: list[str], choice: str
) -> None:
    monkeypatch.setattr(settings, "repositories_without_project", choice)
    assert _the_same(maintainer, plain) == ([409, 409, 502, 409, 400], [409, 409, 404, 409])
    assert not [each for each in git_answers if each.startswith(HIDDEN) or each.endswith("/quiet")]
    assert [status for status, _ in _tried(maintainer, OWN, "main", plain)] == [202, 202, 200, 202]


@pytest.mark.parametrize(
    "error",
    [
        "git ls-remote timed out.",
        "fatal: Could not resolve host: github.com",
        "The requested URL returned error: 429",
        "returned error: 403 API rate limit exceeded",
    ],
)
def test_a_repository_that_does_not_answer_stops_only_what_the_panel_does_not_know(
    maintainer: Client, plain: str, monkeypatch: pytest.MonkeyPatch, git_answers: list[str], error: str
) -> None:
    monkeypatch.setattr(preflight, "_git", lambda args, cwd=None, seconds=None: (False, "", error))
    assert _the_same(maintainer, plain) == ([409, 409, 502, 409, 400], [409, 409, 404, 409])
    status, said = _tried(maintainer, HIDDEN, "main", plain)[0]
    assert "did not answer" in said and "GitHub" not in said
    # a branch the panel knows, from the project or from its own copy of a repository of no project: as before
    assert [status for status, _ in _tried(maintainer, OWN, "main", plain)[:2]] == [202, 202]
    assert _tried(maintainer, FREE, "main", plain)[0][0] == 409
    copy = mirror.folder(f"https://github.com/{FREE}")
    monkeypatch.setattr(mirror, "folder", lambda address: copy if github.repo_id(address) == FREE else copy / "none")
    subprocess.run(["git", "init", "-q", "--bare", str(copy)], check=True)
    try:
        assert _tried(maintainer, FREE, "main", plain)[0][0] == 409  # a copy without the branch
        tree = subprocess.run(["git", "-C", str(copy), "mktree"], input="", capture_output=True, text=True, check=True)
        who = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
        made = subprocess.run(["git", "-C", str(copy), *who, "commit-tree", "-m", "one", tree.stdout.strip()],
                              capture_output=True, text=True, check=True)  # fmt: skip
        subprocess.run(["git", "-C", str(copy), "update-ref", "refs/heads/main", made.stdout.strip()], check=True)
        assert _tried(maintainer, FREE, "main", plain)[0][0] == 202
    finally:
        shutil.rmtree(copy, ignore_errors=True)


def test_the_question_can_be_switched_off_and_a_remembered_check_answers_it(
    maintainer: Client, plain: str, monkeypatch: pytest.MonkeyPatch, git_answers: list[str]
) -> None:
    address = f"https://github.com/{OWN}"
    access_check._CACHE[access_check._key(address, "main")] = (time.monotonic(), {"ok": True, "problems": []})
    try:
        assert _tried(maintainer, OWN, "main", plain)[0][0] == 202
        assert len(git_answers) == 1  # the list of modules only
    finally:
        access_check.forget()
    monkeypatch.setattr(settings, "create_repository_check", False)
    git_answers.clear()
    created = [_tried(maintainer, name, "main", plain)[0][0] for name in (OWN, ABSENT, HIDDEN)]
    assert created == [202, 202, 404]  # the work starts and fails later; what they do not see is refused all the same
    assert not [each for each in git_answers if each.startswith(HIDDEN)]


def test_a_project_allowed_as_a_submodule_is_added_by_who_does_not_see_it(
    maintainer: Client, plain: str, git_answers: list[str]
) -> None:
    def add(**named: str) -> int:
        body = {"url": f"https://github.com/{HIDDEN}", **named}
        path = "/api/v1/instances/erp-old/actions/add-submodule"
        return int(maintainer[0].post(path, json=body, headers=maintainer[1]).status_code)

    assert add() == 409 and git_answers and not any(each.startswith(HIDDEN) for each in git_answers)
    own, hidden = projects.by_repository(OWN), projects.by_repository(HIDDEN)
    assert own is not None and hidden is not None
    projects.change(own["id"], lambda p: {**p, "submodule_projects": [hidden["id"]]})
    assert add() == 202 and add(branch="main") == 202


@pytest.mark.parametrize(("action", "field"), [("connect-repository", "repo"), ("add-submodule", "url")])
def test_an_instance_of_another_server_is_not_given_a_hidden_one(
    app: Flask, maintainer: Client, monkeypatch: pytest.MonkeyPatch, git_answers: list[str], action: str, field: str
) -> None:
    from sudoo.premium import servers

    def pass_on() -> Any:
        from flask import request

        return ("", 202) if request.path.startswith("/api/v1/instances/far-away/") else None

    monkeypatch.setattr(servers, "remote", lambda name: {"server": "srv-a", "env": {}} if name == "far-away" else None)
    monkeypatch.setitem(app.before_request_funcs, None, [*app.before_request_funcs[None], pass_on])

    def ask(name: str, branch: str) -> tuple[int, str]:
        body = {field: f"https://github.com/{name}", "branch": branch}
        answer = maintainer[0].post(f"/api/v1/instances/far-away/actions/{action}", json=body, headers=maintainer[1])
        return answer.status_code, (answer.get_json(silent=True) or {}).get("detail", "")

    def of_a_missing_one(name: str, branch: str) -> tuple[int, str]:  # what the agent says
        return 409, access_check.unreachable(f"https://github.com/{name}", branch) or ""

    assert ask(OWN, "main")[0] == ask(ABSENT, "main")[0] == 202  # passed on
    assert ask(HIDDEN, "main") == (409, of_a_missing_one(ABSENT, "main")[1].replace(ABSENT, HIDDEN))
    assert ask(OWN, "quiet") == (409, of_a_missing_one(OWN, "nope")[1].replace("nope", "quiet"))


def test_connecting_without_naming_a_branch_does_not_tell_of_a_hidden_main(
    app: Flask, maintainer: Client, monkeypatch: pytest.MonkeyPatch, git_answers: list[str]
) -> None:
    from sudoo.premium import servers

    monkeypatch.setattr(servers, "remote", lambda name: {"server": "srv-a", "env": {}} if name == "far-away" else None)
    monkeypatch.setitem(app.before_request_funcs, None, [*app.before_request_funcs[None], lambda: ("", 202)])
    own = projects.by_repository(OWN)
    assert own is not None

    def ask(**named: str) -> tuple[int, str]:
        path, body = "/api/v1/instances/far-away/actions/connect-repository", {"repo": f"https://github.com/{OWN}"}
        answer = maintainer[0].post(path, json={**body, **named}, headers=maintainer[1])
        return answer.status_code, (answer.get_json(silent=True) or {}).get("detail", "")

    assert ask()[0] == 202  # main, which they see
    projects.change(own["id"], lambda p: {
        **p, "access": {**p["access"], "branches": {"main": {"restricted": True, "grants": []}}}})  # fmt: skip
    access.forget_restrictions()
    access_check.forget()
    missing = access_check.unreachable(f"https://github.com/{OWN}", "nope") or ""
    assert ask() == ask(branch="main") == (409, missing.replace("nope", "main"))


def test_the_question_ends_in_time_also_while_other_git_processes_run(
    monkeypatch: pytest.MonkeyPatch, readable_repositories: None
) -> None:
    monkeypatch.setattr(settings, "create_repository_check_seconds", 1)
    monkeypatch.setattr(settings, "git_max_parallel", 1)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("git was started"))
    started = time.monotonic()
    with mirror.SLOTS.held():
        found = REAL_UNREACHABLE(f"https://github.com/{FREE}", "main")
    assert found is not None and found["code"] == "unanswered" and time.monotonic() - started < 3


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


# ---------------------------------------------------------------- an instance made of apps

FRAPPE = {"name": "frappe", "url": "https://github.com/frappe/frappe", "ref": "v16.68.0"}
ERPNEXT = {"name": "erpnext", "url": "https://github.com/Frappe/ERPNext/", "ref": "v16.64.0"}


@pytest.fixture
def from_apps(
    member: Client, reads: list[str], monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[str, list[dict[str, Any]]]]:
    """The member's project for such instances, and the plan of every creation started (none runs)."""
    started: list[dict[str, Any]] = []

    def start(name: str, action: str, kind: str, fn: Any, plan: dict[str, Any], **more: Any) -> Job:
        store.release_ports(plan["ports"])
        started.append(plan)
        return Job(name, action, kind, more["user"])

    monkeypatch.setattr(jobs, "start", start)
    monkeypatch.setattr(FrappeFramework, "server_problem", lambda self: None)
    offered = settings.model_copy(update={"frappe_enabled": True})
    monkeypatch.setitem(frameworks._REGISTRY._made, "frappe", FrappeFramework(offered))
    before = {one["id"] for one in projects.all_projects()}
    plain = projects.create_plain(name="Rp apps", odoo_version="", edition="", framework="frappe", user="t")
    grants = [{"type": "user", "id": "rp-member", "level": "admin"}]
    projects.change(plain["id"], lambda p: {**p, "access": {**p["access"], "model": "project_roles", "grants": grants}})
    access.forget_restrictions()
    yield plain["id"], started
    for one in projects.all_projects():
        if one["id"] not in before:
            projects.remove(one["id"])
    access.forget_restrictions()


def with_app(name: str, title: str = "shop") -> list[dict[str, str]]:
    return [FRAPPE, {"name": title, "url": f"https://github.com/{name}", "ref": "main"}]


def create_from_apps(client: Client, apps: list[dict[str, str]], **more: Any) -> Any:
    body = {"framework": "frappe", "version": "16", "apps": apps, "stage": "development", **more}
    return client[0].post("/api/v1/instances", json=body, headers=client[1])


def test_no_instance_is_made_of_it_as_an_app(
    app: Flask, member: Client, from_apps: tuple[str, list[Any]], reads: list[str], restricted: None
) -> None:
    project, started = from_apps
    # "frappe": the name of an app that is offered does not make another repository that one
    for name in (FREE, "RP/By-App", ABSENT, HIDDEN):
        for apps in (with_app(name), [{**FRAPPE, "url": f"https://github.com/{name}"}]):
            answer = create_from_apps(member, apps, project=project)
            assert (answer.status_code, answer.get_json()["detail"]) == (404, SAID), name
    assert started == [] and reads == []
    assert create_from_apps(member, with_app(OWN), project=project).status_code == 202  # their own project's
    assert create_from_apps(as_role(app, "maintainer"), with_app(FREE)).status_code == 202


def test_the_apps_the_panel_offers_are_everybodys(
    member: Client, from_apps: tuple[str, list[Any]], restricted: None
) -> None:
    project, started = from_apps
    answer = create_from_apps(member, [FRAPPE, ERPNEXT], project=project)
    assert answer.status_code == 202, answer.get_json()
    assert [one["name"] for one in started[0]["apps"]] == ["frappe", "erpnext"]


@pytest.mark.parametrize("scope", ["instances", "developer"])
def test_a_token_makes_no_instance_of_it_either(
    app: Flask, from_apps: tuple[str, list[Any]], monkeypatch: pytest.MonkeyPatch, scope: str
) -> None:
    _, started = from_apps
    token, secret = api_tokens.create(f"rp-{scope}", scope, "rp-maintainer")
    caller = Caller(app.test_client(), token, secret)

    def ask(apps: list[dict[str, str]]) -> tuple[int, str]:
        body = {"framework": "frappe", "version": "16", "apps": apps, "stage": "development"}
        answer = caller.call("POST", "/api/v1/instances", body)
        return answer.status_code, answer.get_json().get("detail", "")

    try:
        assert ask(with_app(FREE)) == (202, "")  # as before
        monkeypatch.setattr(settings, "repositories_without_project", "project_managers")
        assert [ask(with_app(name)) for name in (FREE, ABSENT)] == [(404, SAID)] * 2
        assert ask([FRAPPE, ERPNEXT]) == (202, "") and len(started) == 2
    finally:
        api_tokens.revoke(token.split("_")[1])


def test_by_default_an_instance_is_made_of_it_as_before(member: Client, from_apps: tuple[str, list[Any]]) -> None:
    project, started = from_apps
    assert create_from_apps(member, with_app(FREE), project=project).status_code == 202 and len(started) == 1


@pytest.mark.parametrize("choice", ["creators", "project_managers"])
def test_an_app_of_a_hidden_repository_or_branch_is_answered_as_a_missing_one(
    from_apps: tuple[str, list[Any]], maintainer: Client, monkeypatch: pytest.MonkeyPatch, git_answers: list[str],
    choice: str,
) -> None:  # fmt: skip
    _, started = from_apps
    monkeypatch.setattr(settings, "repositories_without_project", choice)

    def ask(name: str, ref: str) -> tuple[int, str]:
        apps = [FRAPPE, {"name": "shop", "url": f"https://github.com/{name}", "ref": ref}]
        answer = create_from_apps(maintainer, apps)
        return answer.status_code, answer.get_json().get("detail", "")

    for ref in ("main", "nope", "v16.1.0"):
        status, said = ask(ABSENT, ref)
        assert status == 409 and ask(HIDDEN, ref) == (409, said.replace(ABSENT, HIDDEN)), ref
    status, said = ask(OWN, "nope")
    assert status == 409 and ask(OWN, "quiet") == (409, said.replace("nope", "quiet"))
    assert started == [] and not [each for each in git_answers if each.startswith(HIDDEN) or each.endswith("/quiet")]
    assert not [each for each in git_answers if each.startswith("frappe/")]  # what the panel offers is not asked for
    assert ask(OWN, "main")[0] == 202 and ask(OWN, "v16.1.0")[0] == 202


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


# ---------------------------------------------------------------- the repository of a project


@pytest.mark.parametrize("choice", ["creators", "project_managers"])
def test_a_projects_repository_is_answered_as_a_missing_one_to_who_does_not_see_the_project(
    app: Flask, member: Client, monkeypatch: pytest.MonkeyPatch, choice: str
) -> None:
    monkeypatch.setattr(settings, "repositories_without_project", choice)
    there, asked = {HIDDEN, OWN}, []

    def missing(address: str) -> str:
        asked.append(github.repo_id(address))
        return "" if github.repo_id(address) in there else f"{github.repo_name(address)} was not found."

    def branches(address: str) -> tuple[list[str], str | None, str | None]:
        return ([], None, said) if (said := missing(address)) else (["main"], "main", None)

    monkeypatch.setattr(github, "branches", branches)
    monkeypatch.setattr(github_app, "sync_if_stale", lambda *a, **k: None)
    monkeypatch.setattr(github, "_readable", lambda address: (not (said := missing(address)), said))

    def answers(client: Client, name: str) -> list[tuple[int, str]]:
        found = []
        for answer in readings(client, name)[:2]:
            body = {key: value for key, value in answer.get_json().items() if key != "request_id"}
            found.append((answer.status_code, json.dumps(body, sort_keys=True)))
        return found

    for role in ("maintainer", "viewer"):
        client = as_role(app, role)
        for hidden in (HIDDEN, "RP/App-Of-Secret-Project", f"{HIDDEN}.git"):
            absent = hidden.replace("app-of-secret-project", "none").replace("App-Of-Secret-Project", "None")
            expected = [
                (status, said.replace("rp/none", HIDDEN).replace("RP/None", "RP/App-Of-Secret-Project"))
                for status, said in answers(client, absent)
            ]
            assert answers(client, hidden) == expected, (role, hidden)
    assert HIDDEN not in asked
    monkeypatch.setattr(github, "access_report", lambda address, branch="": [])
    assert [r.status_code for r in readings(as_role(app, "maintainer"), OWN)[:2]] == [200] * 2


def test_the_branches_listed_are_those_the_caller_sees(
    app: Flask, member: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = projects.by_repository(OWN)
    assert project is not None
    monkeypatch.setattr(github, "branches", lambda address: (["main", "quiet"], "quiet", None))
    asked: list[str] = []
    monkeypatch.setattr(github, "access_report", lambda address, branch="": (asked.append(branch), [])[1])
    closed = {"quiet": {"restricted": True, "grants": []}}
    projects.change(project["id"], lambda p: {**p, "access": {"mode": "panel_roles", "grants": [], "branches": closed}})
    access.forget_restrictions()
    maintainer = as_role(app, "maintainer")
    shown = readings(maintainer, OWN)[0].get_json()["data"]
    assert shown == {"branches": ["main"], "default": None}
    for named in ({"branch": "quiet"}, {}):  # by its name, and as the default branch
        query = {"url": f"https://github.com/{OWN}", **named}
        assert maintainer[0].get("/api/v1/repositories/access", query_string=query).status_code == 200
    assert "quiet" not in asked and "" not in asked  # a branch that does not exist was read in its place


def test_the_access_key_of_a_project_is_for_who_manages_it(app: Flask, member: Client) -> None:
    client, headers = as_role(app, "maintainer")
    hidden = "rp/of-secret-project"
    listed = {key["repo"] for key in client.get("/api/v1/deploy-keys").get_json()["data"]}
    assert OWN in listed and hidden not in listed
    assert client.delete(f"/api/v1/deploy-keys/{hidden}", headers=headers).status_code == 404
    answer = client.post("/api/v1/deploy-keys", json={"repo": f"https://github.com/{hidden}"}, headers=headers)
    assert answer.status_code == 404 and github.has_key(hidden)
    project = projects.by_repository(OWN)
    assert project is not None
    grants = [{"type": "user", "id": "rp-maintainer", "level": "view"}]
    projects.change(project["id"], lambda p: {**p, "access": {"mode": "panel_roles", "grants": grants}})
    access.forget_restrictions()
    assert client.delete(f"/api/v1/deploy-keys/{OWN}", headers=headers).status_code == 403 and github.has_key(OWN)
    assert client.delete("/api/v1/deploy-keys/rp/by-key", headers=headers).status_code == 204  # of no project
