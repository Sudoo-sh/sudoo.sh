"""Create branch from the panel (projects/branch_create.py, GET/POST /api/v1/projects/<id>/branches...): the access is
read from GitHub (write, read-only, repository not in the installation, the check failing, access removed between
the dialog and the press), exactly one narrow call writes, and a press that stops half-way resumes without making the
branch twice. GitHub is never called: its REST calls and git are replaced by a fake."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient

from sudoo import projects, roles
from sudoo.config import live, settings
from sudoo.projects import access, automation, branch_create, project_roles
from sudoo.repos import github, github_app
from sudoo.repos.github_app import GitHubError
from sudoo.storage import storage

REPOSITORY = "Acme/erp"
BASE_SHA = "a" * 40
Client = tuple[FlaskClient, dict[str, str]]


class FakeGitHub:
    def __init__(self) -> None:
        self.permissions: dict[str, str] = {"contents": "write", "metadata": "read"}
        self.selection = "all"
        self.selected = [REPOSITORY]
        self.fail_installation = False
        self.heads: dict[str, str] = {"main": BASE_SHA, "dev": "b" * 40}
        self.hidden_reads = 0  # how many times a new branch is left out of the listing after its ref is made
        self.calls: list[tuple[str, str, dict[str, Any] | None]] = []
        self.token_requests: list[dict[str, Any]] = []
        self.refusal: GitHubError | None = None

    def request(self, method: str, path: str, *, bearer: str | None = None, body: dict[str, Any] | None = None,
                timeout: float = 20) -> Any:  # fmt: skip
        self.calls.append((method, path, body))
        if path == "/app/installations/7":
            if self.fail_installation:
                raise GitHubError("GitHub cannot be reached (OSError).")
            return {"id": 7, "permissions": dict(self.permissions), "repository_selection": self.selection}
        if path == "/app/installations/7/access_tokens":
            self.token_requests.append(body or {})
            return {"token": "ghs_secret_token"}
        if path.startswith(f"/repos/{REPOSITORY}/commits/"):
            sha = path.rsplit("/", 1)[1]
            if sha == "f" * 40:
                raise GitHubError("GitHub answered 422.", 422)
            return {"sha": sha}
        if path == f"/repos/{REPOSITORY}/git/refs" and method == "POST":
            assert body is not None
            if self.refusal:
                raise self.refusal
            name = body["ref"].removeprefix("refs/heads/")
            if name in self.heads:
                raise GitHubError("GitHub answered 422: Reference already exists", 422)
            self.heads[name] = body["sha"]
            self.hidden = {name} if self.hidden_reads else set()
            return {"ref": body["ref"]}
        raise GitHubError("not faked: " + path, 404)

    hidden: set[str] = set()

    def read_heads(self, address: str) -> tuple[dict[str, str], str | None, str | None]:
        shown = {k: v for k, v in self.heads.items() if k not in self.hidden}
        if self.hidden_reads:
            self.hidden_reads -= 1
            if not self.hidden_reads:
                self.hidden = set()
        return shown, "main", None

    def writes(self) -> list[tuple[str, str, dict[str, Any] | None]]:
        return [c for c in self.calls if c[0] == "POST" and "access_tokens" not in c[1]]


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeGitHub]:
    gh = FakeGitHub()
    record = {"id": 7, "account": "Acme", "permissions": {"contents": "write", "metadata": "read"}}
    monkeypatch.setattr(github_app, "connected", lambda: True)
    monkeypatch.setattr(github_app, "request", gh.request)
    monkeypatch.setattr(github_app, "app_jwt", lambda: "jwt")
    monkeypatch.setattr(github_app, "installation_for", lambda owner: 7 if owner.lower() == "acme" else None)
    monkeypatch.setattr(github_app, "installations", lambda: [record])
    monkeypatch.setattr(github_app, "installation_repositories", lambda found: [{"full_name": n} for n in gh.selected])
    monkeypatch.setattr(github, "heads", gh.read_heads)
    monkeypatch.setattr(branch_create, "sleep", lambda seconds: None)
    started: list[tuple[str, str]] = []
    monkeypatch.setattr(
        automation, "branch_created",
        lambda repository, branch, user="system", github_id=None: started.append((repository, branch)) or "inst-1",
    )  # fmt: skip
    gh.started = started  # type: ignore[attr-defined]
    branch_create.forget()
    found = projects.create(repository=REPOSITORY, odoo_version="18.0", edition="community", origin="linked", user="t")
    gh.project_id = found["id"]  # type: ignore[attr-defined]
    yield gh
    for key in list(storage().all(projects.COLLECTION)):
        projects.remove(key)
    live.change(dict.fromkeys(live.overrides()))
    branch_create.forget()


def _project(gh: FakeGitHub) -> dict[str, Any]:
    found = projects.get(gh.project_id)  # type: ignore[attr-defined]
    assert found is not None
    return found


def _create(gh: FakeGitHub, name: str = "feature-x", base: str = "main", stage: str = "development", **more: Any):
    return branch_create.create(_project(gh), name, base, stage, "ada", **more)


# --------------------------------------------------------------------------------------------- the access


def test_write_access_makes_the_button_available(fake: FakeGitHub) -> None:
    found = branch_create.available(_project(fake), True)
    assert (
        found["available"] is True and found["state"] == "write" and set(found["stages"]) == {"staging", "development"}
    )


def test_a_read_only_installation_keeps_the_commands(fake: FakeGitHub) -> None:
    fake.permissions = {"contents": "read", "metadata": "read"}
    found = branch_create.available(_project(fake), True)
    assert found["available"] is False and found["state"] == "read_only" and "Contents: read" in found["message"]
    with pytest.raises(branch_create.BranchCreateError) as refused:
        _create(fake)
    assert refused.value.status == 409 and fake.writes() == [] and fake.token_requests == []


def test_a_repository_outside_the_installation_keeps_the_commands(fake: FakeGitHub) -> None:
    fake.selection, fake.selected = "selected", ["Acme/other"]
    found = branch_create.available(_project(fake), True)
    assert found["available"] is False and found["state"] == "repo_not_in_installation"
    with pytest.raises(branch_create.BranchCreateError):
        _create(fake)
    assert fake.writes() == []
    fake.selected = [REPOSITORY]  # a selected installation that lists it is fine
    branch_create.forget()
    assert branch_create.available(_project(fake), True)["available"] is True


def test_a_check_that_fails_is_unknown_and_never_writes(fake: FakeGitHub) -> None:
    fake.fail_installation = True
    found = branch_create.available(_project(fake), True)
    assert found["available"] is False and found["state"] == "unknown" and found["message"] == ""
    with pytest.raises(branch_create.BranchCreateError) as refused:
        _create(fake)
    assert refused.value.extra["state"] == "unknown" and fake.writes() == []


def test_access_removed_between_opening_and_pressing(fake: FakeGitHub) -> None:
    assert branch_create.available(_project(fake), True)["available"] is True  # the dialog opens: write
    fake.permissions = {"contents": "read", "metadata": "read"}  # the App's permission is taken away
    with pytest.raises(branch_create.BranchCreateError) as refused:
        _create(fake)  # the press reads GitHub again, not the cache
    assert refused.value.status == 409 and "no longer has write access" in str(refused.value)
    assert refused.value.extra["state"] == "read_only"
    assert fake.writes() == [] and fake.token_requests == []


def test_the_access_is_cached_for_three_minutes_and_cleared_by_an_installation_event(
    fake: FakeGitHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _project(fake)
    branch_create.access(project, now=1000.0)
    reads = lambda: [c for c in fake.calls if c[1] == "/app/installations/7"]  # noqa: E731
    assert len(reads()) == 1
    branch_create.access(project, now=1000.0 + 179)
    assert len(reads()) == 1
    branch_create.access(project, now=1000.0 + 181)
    assert len(reads()) == 2
    branch_create.forget()  # what GitHub's installation events do (triggers/github_app.py)
    branch_create.access(project, now=1000.0 + 182)
    assert len(reads()) == 3


def test_the_installation_webhook_clears_the_cache(fake: FakeGitHub, app: Flask) -> None:
    from sudoo.triggers.github_app import GitHubAppWebhook

    branch_create.access(_project(fake))
    fake.permissions = {"contents": "read"}
    with app.test_request_context():
        monkey = pytest.MonkeyPatch()
        monkey.setattr(github_app, "record_installation", lambda found: None)
        try:
            GitHubAppWebhook.installation({"installation": {"id": 7}, "action": "new_permissions_accepted"})
        finally:
            monkey.undo()
    assert branch_create.access(_project(fake))["state"] == "read_only"


# --------------------------------------------------------------------------------------------- creating


def test_one_narrow_call_makes_the_ref_and_the_stage_and_instance_follow(fake: FakeGitHub) -> None:
    result = _create(fake, "feature-x", "main", "development")
    assert result["sha"] == BASE_SHA and result["instance"] == "inst-1"
    assert fake.writes() == [
        ("POST", f"/repos/{REPOSITORY}/git/refs", {"ref": "refs/heads/feature-x", "sha": BASE_SHA})
    ]
    assert fake.token_requests == [{"permissions": {"contents": "write", "metadata": "read"}, "repositories": ["erp"]}]
    assert fake.started == [(REPOSITORY, "feature-x")]  # type: ignore[attr-defined]
    recorded = _project(fake)["branches"]["feature-x"]
    assert recorded["stage"] == "development" and recorded["changed_by"] == "ada"
    assert "ghs_secret_token" not in json.dumps(_project(fake))  # no token is kept


def test_a_staging_branch_is_recorded_as_staging_and_starts_no_instance(fake: FakeGitHub) -> None:
    result = _create(fake, "release-2", "main", "staging")
    assert result["instance"] is None and fake.started == []  # type: ignore[attr-defined]
    assert _project(fake)["branches"]["release-2"]["stage"] == "staging"


def test_production_and_unknown_stages_are_refused(fake: FakeGitHub) -> None:
    for stage in ("production", "other"):
        with pytest.raises(branch_create.BranchCreateError) as refused:
            _create(fake, "x1", "main", stage)
        assert refused.value.status == 409
    assert fake.writes() == []


def test_an_existing_name_is_refused_after_reading_the_branches_again(fake: FakeGitHub) -> None:
    with pytest.raises(branch_create.BranchCreateError, match="exists already"):
        _create(fake, "dev")
    assert fake.writes() == []


@pytest.mark.parametrize(
    "name",
    [
        "",
        "-x",
        "a..b",
        "a b",
        "refs/heads/x",
        "x.lock",
        "a//b",
        "/x",
        "x/",
        "feat/.hidden",
        "HEAD",
        "a" * 40,
        "x" * 201,
    ],
)
def test_names_git_would_not_accept_are_refused(fake: FakeGitHub, name: str) -> None:
    with pytest.raises(branch_create.BranchCreateError) as refused:
        _create(fake, name)
    assert refused.value.status == 400 and fake.writes() == []


def test_the_base_is_a_branch_of_the_project_or_a_full_commit_never_a_tag(fake: FakeGitHub) -> None:
    for base in ("v1.0", "refs/tags/v1", "abc1234", "nonexistent"):
        with pytest.raises(branch_create.BranchCreateError) as refused:
            _create(fake, "from-tag", base)
        assert refused.value.status == 400
    assert fake.writes() == []
    done = _create(fake, "from-sha", "c" * 40)
    assert done["sha"] == "c" * 40
    with pytest.raises(branch_create.BranchCreateError) as refused:
        _create(fake, "from-missing", "f" * 40)
    assert refused.value.status == 404


def test_a_refusal_by_github_is_plain_and_leaves_nothing_recorded(fake: FakeGitHub) -> None:
    fake.refusal = GitHubError("GitHub answered 403: Resource not accessible by integration", 403)
    with pytest.raises(branch_create.BranchCreateError, match="may no longer have write access") as refused:
        _create(fake, "nope")
    assert refused.value.status == 409
    assert "nope" not in (_project(fake).get("branches") or {})


def test_try_again_finishes_without_making_the_ref_twice(fake: FakeGitHub) -> None:
    fake.hidden_reads = 10  # GitHub's listing does not show the new branch for a while
    with pytest.raises(branch_create.BranchCreateError) as half:
        _create(fake, "slow", "main", "staging")
    assert half.value.extra == {"created": True, "resume": True} and len(fake.writes()) == 1
    fake.hidden_reads, fake.hidden = 0, set()
    with pytest.raises(branch_create.BranchCreateError, match="exists already"):
        _create(fake, "slow", "main", "staging")  # without Try again an existing name is refused
    done = _create(fake, "slow", "main", "staging", resume=True)
    assert done["steps"] == ["ref", "listed", "stage", "instance"] and len(fake.writes()) == 1
    assert _project(fake)["branches"]["slow"]["stage"] == "staging"
    with pytest.raises(branch_create.BranchCreateError, match="exists already"):  # another person cannot resume it
        branch_create.create(_project(fake), "slow", "main", "staging", "someone-else", True)


# --------------------------------------------------------------------------------------------- the routes


def test_the_right_goes_to_maintainers_and_admins_only() -> None:
    assert "branches.create" in roles.permissions("maintainer") and "branches.create" in roles.permissions("admin")
    for role in ("developer", "viewer", "member"):
        assert "branches.create" not in roles.permissions(role)
    assert "branches.create" in access.PROJECT_PERMISSIONS
    assert "branches.create" in project_roles.rights(None, "maintainer", None)
    assert "branches.create" in project_roles.rights(None, "admin", "production")
    assert "branches.create" not in project_roles.rights(None, "developer", None)


def test_the_routes(fake: FakeGitHub, admin: Client, operator: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    client, headers = admin
    base = f"/api/v1/projects/{fake.project_id}/branches"  # type: ignore[attr-defined]
    seen = client.get(base + "/create-access").get_json()["data"]
    assert seen["available"] is True and seen["state"] == "write"
    body = {"name": "via-api", "base": "main", "stage": "development"}
    answer = client.post(base, json=body, headers=headers)
    assert answer.status_code == 201 and answer.get_json()["data"]["instance"] == "inst-1"
    again = client.post(base, json=body, headers=headers)
    assert again.status_code == 409 and "exists already" in again.get_json()["detail"]
    production = client.post(base, json={**body, "name": "p1", "stage": "production"}, headers=headers)
    assert production.status_code == 400
    # a developer (no right to create branches) is not offered it and is refused
    dev_client, dev_headers = operator
    assert dev_client.get(base + "/create-access").get_json()["data"]["state"] in ("no_right", "off")
    assert dev_client.post(base, json={**body, "name": "p2"}, headers=dev_headers).status_code in (403, 404)
    # the switch
    monkeypatch.setattr(settings, "branch_create_from_panel", False)
    assert client.get(base + "/create-access").get_json()["data"] == {
        "available": False, "state": "off", "message": "", "stages": ["staging", "development"],
    }  # fmt: skip
    off = client.post(base, json={**body, "name": "p3"}, headers=headers)
    assert off.status_code == 409 and len(fake.writes()) == 1


def test_a_route_refusal_after_access_was_removed(fake: FakeGitHub, admin: Client) -> None:
    client, headers = admin
    base = f"/api/v1/projects/{fake.project_id}/branches"  # type: ignore[attr-defined]
    assert client.get(base + "/create-access").get_json()["data"]["available"] is True
    fake.permissions = {"contents": "read"}
    answer = client.post(base, json={"name": "late", "base": "main", "stage": "staging"}, headers=headers)
    body = answer.get_json()
    assert answer.status_code == 409 and body["state"] == "read_only" and "no longer has write access" in body["detail"]
    assert fake.writes() == []
