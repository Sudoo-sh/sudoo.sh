"""The code access check before an instance is created (repos/access_check.py, repos/preflight.py with
readable_submodules): the repository can be read, the branch exists and every submodule's repository can be read; the
create forms ask GET /api/v1/repositories/access-check (CREATE_ACCESS_CHECK), the creation job asks again first
(BUILD_PREFLIGHT) and fails at once in plain words. Also the technical reason kept apart (ERRORS_TECHNICAL_DETAILS).
git's answers are given; nothing reaches GitHub."""

from __future__ import annotations

import json
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from flask.testing import FlaskClient

from sudoo.config import Settings, live, settings
from sudoo.core import jobs
from sudoo.instances import operations, store
from sudoo.repos import access_check, github, mirror, preflight

Client = tuple[FlaskClient, dict[str, str]]
ADDRESS = "https://github.com/Acme/Shop"
HEAD = "a" * 40
GITMODULES = (
    "submodule.payroll.path\nvendor/payroll\0submodule.payroll.url\nhttps://github.com/Acme/payroll-private\0"
    "submodule.web.path\nvendor/web\0submodule.web.url\n../web.git\0"
)
TOOL_WORDS = ("github", "git ", "docker", "deploy key", "ssh", "container")


@pytest.fixture(autouse=True)
def defaults() -> Iterator[None]:
    access_check.forget()
    yield
    access_check.forget()
    live.change(dict.fromkeys(live.overrides()))


class Git:
    """preflight._git with given answers: ls-remote of each address, the .gitmodules of the panel's copy."""

    def __init__(self, unreadable: tuple[str, ...] = (), branch: bool = True) -> None:
        self.unreadable, self.branch, self.calls = unreadable, branch, []

    def __call__(self, args: list[str], cwd: Path | None = None) -> tuple[bool, str, str]:
        self.calls.append(args)
        if args[0] == "ls-remote":
            address = args[3]
            if address in self.unreadable:
                return False, "", "remote: Repository not found.\nfatal: repository not found"
            return True, (f"{HEAD}\trefs/heads/main\n" if self.branch else ""), ""
        if args[0] == "config":
            return True, GITMODULES, ""
        return True, "", ""


@pytest.fixture
def no_mirror(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(mirror, "refresh", lambda address: tmp_path)
    monkeypatch.setattr(github, "diagnose", lambda address: None)  # no app connected


def _maintainer(app: Any) -> Client:
    """A maintainer: creates instances, never sees the technical details."""
    from conftest import sign_in
    from sudoo import accounts

    if accounts.get("checkmaintainer") is None:
        accounts.create("checkmaintainer", "maintainer", "harbor-quartz-fennel-40")
    return sign_in(app, "checkmaintainer", "harbor-quartz-fennel-40")


def _plain(text: str) -> bool:
    return not any(word in text.lower() for word in TOOL_WORDS)


def test_the_defaults() -> None:
    fields = Settings.model_fields
    assert fields["create_access_check"].default is True
    assert fields["create_access_check_cache_seconds"].default == 60
    assert fields["errors_technical_details"].default is False


def test_a_private_submodule_without_access_is_named_with_its_fix(
    monkeypatch: pytest.MonkeyPatch, no_mirror: None
) -> None:
    monkeypatch.setattr(preflight, "_git", Git(unreadable=("https://github.com/Acme/payroll-private",)))
    assert preflight.check(ADDRESS, "main") == []  # a build's check does not read the submodules' repositories
    (found,) = preflight.check(ADDRESS, "main", readable_submodules=True)
    assert found["code"] == "submodule_access" and found["path"] == "vendor/payroll"
    assert found["repository"] == "Acme/payroll-private" and found["fix"] == {"url": "/github",
                                                                              "label": "Open code access"}  # fmt: skip
    assert _plain(found["message"]) and _plain(found["hint"])
    assert "Repository not found" in found["technical"]


def test_relative_submodule_addresses_are_read_from_the_repositorys_owner(
    monkeypatch: pytest.MonkeyPatch, no_mirror: None
) -> None:
    git = Git(unreadable=("https://github.com/Acme/web.git",))
    monkeypatch.setattr(preflight, "_git", git)
    (found,) = preflight.check(ADDRESS, "main", readable_submodules=True)
    assert found["path"] == "vendor/web" and found["repository"] == "Acme/web"


def test_an_unreadable_repository_and_a_missing_branch_are_said_plainly(
    monkeypatch: pytest.MonkeyPatch, no_mirror: None
) -> None:
    monkeypatch.setattr(preflight, "_git", Git(unreadable=(ADDRESS,)))
    (found,) = preflight.check(ADDRESS, "main", readable_submodules=True)
    assert found["code"] == "access" and found["repository"] == "Acme/Shop" and found["fix"]["url"] == "/github"
    assert _plain(found["message"]) and _plain(found["hint"])
    monkeypatch.setattr(preflight, "_git", Git(branch=False))
    (found,) = preflight.check(ADDRESS, "gone", readable_submodules=True)
    assert found["code"] == "branch" and found["branch"] == "gone" and _plain(found["message"])


def test_a_result_is_reused_for_a_while_and_check_again_asks_anew(
    monkeypatch: pytest.MonkeyPatch, no_mirror: None
) -> None:
    git = Git(unreadable=("https://github.com/Acme/payroll-private",))
    monkeypatch.setattr(preflight, "_git", git)
    first = access_check.check(ADDRESS, "main")
    asked = len(git.calls)
    assert not first["ok"] and access_check.check(ADDRESS + ".git", "main") is first
    assert len(git.calls) == asked  # nothing asked again while the form is filled in
    access_check.check(ADDRESS, "main", refresh=True)
    assert len(git.calls) == 2 * asked
    access_check.check(ADDRESS, "main", trust_problems=False)  # a creation never trusts a remembered problem
    assert len(git.calls) == 3 * asked
    live.change({"create_access_check_cache_seconds": 0})
    access_check.check(ADDRESS, "main")
    assert len(git.calls) == 4 * asked


def test_the_endpoint_answers_in_plain_words(
    app: Any, admin: Client, operator: Client, monkeypatch: pytest.MonkeyPatch, no_mirror: None
) -> None:
    client, _ = admin
    monkeypatch.setattr(preflight, "_git", Git(unreadable=("https://github.com/Acme/payroll-private",)))
    url = f"/api/v1/repositories/access-check?url={ADDRESS}&branch=main"
    data = client.get(url).get_json()["data"]
    assert data["enabled"] and not data["ok"] and data["checked_at"]
    (found,) = data["problems"]
    assert found["code"] == "submodule_access" and "technical" not in found
    live.change({"errors_technical_details": True})
    assert "Repository not found" in client.get(url).get_json()["data"]["problems"][0]["technical"]
    assert operator[0].get(url).status_code == 403  # a developer creates no instances, so it may not ask either
    other, _ = _maintainer(app)
    assert "technical" not in other.get(url).get_json()["data"]["problems"][0]  # administrators only
    live.change({"create_access_check": False})
    assert client.get(url).get_json()["data"] == {"enabled": False, "ok": True, "problems": [], "checked_at": None}
    assert client.get(f"/api/v1/repositories/access-check?url={ADDRESS}").status_code == 400  # a branch is needed


NAME = "access-fails"
PLAN: dict[str, Any] = {
    "name": NAME,
    "repo": ADDRESS,
    "branch": "main",
    "ports": {},
    "version": "18.0",
    "edition": "community",
    "db_name": "access_fails",
}


def test_the_creation_fails_at_once_before_anything_is_prepared(
    monkeypatch: pytest.MonkeyPatch, no_mirror: None
) -> None:
    monkeypatch.setattr(preflight, "_git", Git(unreadable=("https://github.com/Acme/payroll-private",)))
    released: list[Any] = []
    monkeypatch.setattr(store, "release_ports", lambda ports: released.append(ports))
    monkeypatch.setattr(operations, "_create", lambda *a: pytest.fail("nothing is prepared"))
    live.change({"build_preflight": True})
    job = jobs.Job(NAME, "Create instance", "create", "system")
    try:
        with pytest.raises(jobs.JobError) as raised:
            operations.create(job, PLAN)
        assert "vendor/payroll" in str(raised.value) and _plain(str(raised.value))
        assert raised.value.hint and "Code access page" in raised.value.hint and _plain(raised.value.hint)
        assert raised.value.info == {"key": "fix", "url": "/github", "label": "Open code access"}
        assert not store.folder(NAME).exists() and released == [{}]
        assert job.steps[0]["title"] == "Checking the repository before the build"
    finally:
        shutil.rmtree(store.folder(NAME), ignore_errors=True)


def test_the_creation_skips_the_check_with_build_preflight_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(access_check, "check", lambda *a, **k: pytest.fail("not checked"))
    monkeypatch.setattr(operations, "_create", lambda job, plan: None)
    monkeypatch.setattr(operations.managed_names, "wake", lambda: None)
    live.change({"build_preflight": False})
    job = jobs.Job(NAME, "Create instance", "create", "system")
    try:
        operations.create(job, PLAN)
    finally:
        shutil.rmtree(store.folder(NAME), ignore_errors=True)


def test_a_failed_job_keeps_the_fix_and_shows_the_technical_reason_to_administrators_only(
    admin: Client, monkeypatch: pytest.MonkeyPatch, no_mirror: None
) -> None:
    from flask import g

    from sudoo.web.v1 import resources

    client, _ = admin
    found = {"step": "Checking", "reason": "The panel cannot read it.", "kind": "other", "details": [],
             "repository": None, "technical": "fatal: x", "fix": {"url": "/github", "label": "Open code access"}}  # fmt: skip
    app = client.application
    with app.test_request_context():
        g.user = {"name": "admin1", "role": "super_admin"}
        shown = resources.failure_resource(found)
        assert shown is not None and shown["fix"] == {"url": "/github", "label": "Open code access"}
        assert "technical" not in shown
        live.change({"errors_technical_details": True})
        assert resources.failure_resource(found)["technical"] == "fatal: x"  # type: ignore[index]
        g.user = {"name": "someone", "role": "viewer"}
        assert "technical" not in resources.failure_resource(found)  # type: ignore[operator]


# ---------------------------------------------------------------- who may ask, and about what


def test_the_endpoint_needs_the_right_to_create_instances(app: Any, no_mirror: None) -> None:
    from conftest import sign_in
    from sudoo import accounts

    if accounts.get("checkviewer") is None:
        accounts.create("checkviewer", "viewer", "harbor-quartz-fennel-39")
    viewer, _ = sign_in(app, "checkviewer", "harbor-quartz-fennel-39")
    answer = viewer.get(f"/api/v1/repositories/access-check?url={ADDRESS}&branch=main")
    assert answer.status_code == 403  # instances.create, the same as creating the instance


@pytest.mark.parametrize(
    "address",
    [
        "file:///etc/passwd",
        "/srv/repositories/shop",
        "https://127.0.0.1/acme/shop",
        "https://10.0.0.5/acme/shop",
        "http://localhost:3000/acme/shop",
        "ssh://git@192.168.1.4/acme/shop.git",
        "https://gitlab.com/acme/shop",
        "git@github.com.evil.example:acme/shop",
    ],
)
def test_the_main_repository_must_be_a_github_address(
    admin: Client, monkeypatch: pytest.MonkeyPatch, no_mirror: None, address: str
) -> None:
    client, _ = admin
    git = Git()
    monkeypatch.setattr(preflight, "_git", git)
    answer = client.get("/api/v1/repositories/access-check", query_string={"url": address, "branch": "main"})
    assert answer.status_code == 400 and git.calls == []  # refused before anything is read


def test_a_project_the_caller_cannot_see_tells_nothing_about_its_repository_or_branch(
    app: Any, admin: Client, monkeypatch: pytest.MonkeyPatch, no_mirror: None
) -> None:
    from sudoo import projects

    secret = {"id": "secret", "name": "Secret", "repository": "Acme/Shop", "access": {"mode": "restricted"}}
    monkeypatch.setattr(projects, "by_repository", lambda name: secret if name.lower() == "acme/shop" else None)
    other, _ = _maintainer(app)

    class Only(Git):  # just the project's repository can be read
        def __call__(self, args: list[str], cwd: Path | None = None) -> tuple[bool, str, str]:
            self.unreadable = (args[3],) if args[0] == "ls-remote" and args[3] != ADDRESS else ()
            return super().__call__(args, cwd)

    def asked(client: FlaskClient, address: str, branch: str) -> tuple[int, str]:
        answer = client.get(f"/api/v1/repositories/access-check?url={address}&branch={branch}")
        said = {key: value for key, value in answer.get_json().items() if key != "request_id"}
        said.get("data", {}).pop("checked_at", None)
        return answer.status_code, json.dumps(said, sort_keys=True)

    for mode in ("creators", "project_managers"):
        monkeypatch.setattr(settings, "repositories_without_project", mode)
        for enabled in (True, False):
            monkeypatch.setattr(settings, "create_access_check", enabled)
            for branch in ("main", "nope"):
                git = Only()
                monkeypatch.setattr(preflight, "_git", git)
                missing = asked(other, "https://github.com/Acme/Gone", branch)
                hidden = asked(other, ADDRESS, branch)
                assert hidden == (missing[0], missing[1].replace("Gone", "Shop"))  # as one that does not exist
                assert not any(ADDRESS in args for args in git.calls)  # it is not read for this caller
    monkeypatch.setattr(settings, "create_access_check", True)
    client, _ = admin  # who may create in the project gets the check
    monkeypatch.setattr(preflight, "_git", Git(branch=False))
    found = client.get(f"/api/v1/repositories/access-check?url={ADDRESS}&branch=main").get_json()["data"]
    assert found["problems"][0]["code"] == "branch"


def test_a_branch_the_caller_cannot_see_is_answered_as_one_that_does_not_exist(
    app: Any, admin: Client, monkeypatch: pytest.MonkeyPatch, no_mirror: None
) -> None:
    from sudoo import projects

    shop = {"id": "shop", "name": "Shop", "repository": "Acme/Shop",
            "access": {"mode": "panel_roles", "branches": {"main": {"restricted": True, "grants": []}}}}  # fmt: skip
    monkeypatch.setattr(projects, "by_repository", lambda name: shop if name.lower() == "acme/shop" else None)
    other, _ = _maintainer(app)

    class Heads(Git):  # the repository has the branch main only
        def __call__(self, args: list[str], cwd: Path | None = None) -> tuple[bool, str, str]:
            self.branch = args[-1] == "refs/heads/main"
            return super().__call__(args, cwd)

    git = Heads()
    monkeypatch.setattr(preflight, "_git", git)
    answers = []
    for branch in ("main", "nope"):
        answer = other.get(f"/api/v1/repositories/access-check?url={ADDRESS}&branch={branch}")
        assert answer.status_code == 200, answer.get_json()
        answers.append(json.dumps(answer.get_json()["data"]["problems"]).replace(branch, "BRANCH"))
    assert answers[0] == answers[1] and '"code": "branch"' in answers[0]
    assert not any("refs/heads/main" in args for args in git.calls)


def test_the_locks_last_only_while_a_check_runs(monkeypatch: pytest.MonkeyPatch, no_mirror: None) -> None:
    monkeypatch.setattr(preflight, "_git", Git())
    monkeypatch.setattr(access_check, "_KEEP", 5)
    for number in range(20):
        access_check.check(f"https://github.com/Acme/repo{number}", "main")
    assert len(access_check._CACHE) == 5 and access_check._LOCKS == {}
    assert ("https://github.com/acme/repo19", "main") in access_check._CACHE  # the newest are kept
