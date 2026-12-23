"""Choosing a repository (GET /github/repositories): every connected one, however it is connected, only for the people
who may see it, without waiting for GitHub; and the one status each connection has (GET /push-messages)."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient

from conftest import sign_in
from sudoo import accounts, exposure, projects, roles
from sudoo.config import settings
from sudoo.projects import access, clients
from sudoo.repos import connecting, github, github_app
from sudoo.storage import storage
from sudoo.triggers import arrivals, push_messages
from sudoo.web.v1 import github as pages

Client = tuple[FlaskClient, dict[str, str]]
ROLES = ("admin", "maintainer", "developer", "viewer")
CREATE = ("admin", "maintainer")  # who may create instances, so who may ask
PASSWORD = "Rp-pass-{}-11!!"
ALL = ("rp/by-app", "rp/by-key", "rp/of-open-project", "rp/of-secret-project", "rp/app-of-secret-project", "rp/half")
SECRET = {"rp/of-secret-project", "rp/app-of-secret-project"}


class FakeApp:
    """The GitHub App's lists, and how long GitHub takes for them."""

    def __init__(self) -> None:
        self.names = ["rp/by-app", "rp/app-of-secret-project"]
        self.asked = 0
        self.answers = threading.Event()
        self.answers.set()
        self.down = False

    def list(self, installation: dict[str, Any]) -> list[dict[str, Any]]:
        self.asked += 1
        self.answers.wait(10)
        if self.down:
            raise github_app.GitHubError("GitHub cannot be reached (TimeoutError).")
        found = [github_app._repository({"full_name": n, "private": True, "default_branch": "18.0",
                                         "pushed_at": "2026-12-01T00:00:00Z"}, installation) for n in self.names]  # fmt: skip
        github_app._repositories[int(installation["id"])] = (time.time(), found)
        return found


@pytest.fixture
def app_lists(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeApp]:
    fake = FakeApp()
    monkeypatch.setattr(github_app, "installation_repositories", fake.list)
    monkeypatch.setattr(github_app, "_listing_failed", 0.0)
    github_app.disconnect()
    github_app._write({"id": 1, "slug": "x", "owner": {"login": "rp"}, "installations": {
        "5": {"id": 5, "account": "rp", "settings_url": "https://github.com/settings/installations/5"}}})  # fmt: skip
    yield fake
    fake.answers.set()
    github_app.disconnect()


@pytest.fixture
def repositories(app: Flask, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(exposure, "address", lambda name: "https://panel.example.com/")
    monkeypatch.setattr(pages, "_trigger_running", lambda: True)
    for role in ROLES:
        if accounts.get(f"rp-{role}") is None:
            accounts.create(f"rp-{role}", role, PASSWORD.format(role), first_name=role, email=f"rp-{role}@example.com")
    for name in ("RP/By-Key", "rp/of-open-project", "rp/of-secret-project"):
        github.create_key(name)
    connecting.choose("rp/half", "rp/half", "key", "admin1")
    made = []
    for name in ("rp/of-open-project", "rp/of-secret-project", "rp/app-of-secret-project"):
        project = projects.create(repository=name, odoo_version="18.0", edition="community", origin="linked", user="t")
        made.append(project["id"])
        if name in SECRET:
            projects.change(project["id"], lambda p: {**p, "access": {"mode": "restricted", "grants": []}})
    access.forget_restrictions()
    yield
    for project_id in made:
        projects.remove(project_id)
    for rid in ("rp/by-key", "rp/of-open-project", "rp/of-secret-project"):
        github.delete_key(rid)
    for rid in ALL:
        connecting.stop(rid)
        arrivals.forget(rid)
        storage().delete(push_messages.COLLECTION, rid)
        storage().delete(github.READINGS, rid)
    access.forget_restrictions()


def picker(client: Client, query: str = "") -> dict[str, Any]:
    answer = client[0].get(f"/api/v1/github/repositories?q={query}")
    assert answer.status_code == 200, answer.get_json()
    found: dict[str, Any] = answer.get_json()
    found["mine"] = {r["full_name"].lower(): r for r in found["data"] if r["full_name"].lower().startswith("rp/")}
    return found


def as_role(app: Flask, role: str) -> Client:
    return sign_in(app, f"rp-{role}", PASSWORD.format(role))


# ---------------------------------------------------------------- what is listed


def test_every_connected_repository_once_however_it_is_connected(
    admin: Client, app_lists: FakeApp, repositories: None
) -> None:
    github.create_key("rp/by-app")  # read with a key, and through the app as well
    try:
        found = picker(admin)
    finally:
        github.delete_key("rp/by-app")
    names = [r["full_name"].lower() for r in found["data"]]
    assert set(found["mine"]) == set(ALL) and len(names) == len(set(names))
    mine = found["mine"]
    assert mine["rp/by-key"]["full_name"] == "RP/By-Key" and mine["rp/by-key"]["connected_by"] == "deploy-key"
    assert mine["rp/by-app"]["connected_by"] == "deploy-key"  # git uses the key
    assert mine["rp/app-of-secret-project"]["connected_by"] == "github-app"
    assert mine["rp/half"]["status"] == "unfinished" and mine["rp/by-key"]["status"] == "connected"
    assert mine["rp/by-key"]["project"] is None
    assert mine["rp/of-open-project"]["project"]["name"]


def test_without_an_app_the_keys_are_listed(admin: Client, repositories: None) -> None:
    github_app.disconnect()
    found = picker(admin)
    assert "rp/by-key" in found["mine"] and "rp/by-app" not in found["mine"]
    assert found["meta"]["connected"] is False and found["meta"]["complete"] is True


def test_the_search_covers_all_of_them(admin: Client, app_lists: FakeApp, repositories: None) -> None:
    assert set(picker(admin, "RP BY")["mine"]) == {"rp/by-app", "rp/by-key"}


# ---------------------------------------------------------------- who sees what


def test_each_role_sees_only_what_it_may(app: Flask, app_lists: FakeApp, repositories: None) -> None:
    seen: dict[str, set[str]] = {}
    for role in ROLES:
        client = as_role(app, role)
        if role not in CREATE:
            assert client[0].get("/api/v1/github/repositories").status_code == 403, role
            continue
        seen[role] = set(picker(client)["mine"])
        projects_shown = {str(p["repository"]).lower() for p in client[0].get("/api/v1/projects").get_json()["data"]}
        assert seen[role] & SECRET == projects_shown & SECRET, role  # exactly those whose project the page shows
        assert {"rp/by-app", "rp/by-key", "rp/half", "rp/of-open-project"} <= seen[role], role
    assert picker(as_role(app, "maintainer"))["mine"]["rp/half"]["can_connect"] is True
    assert not seen["maintainer"] & SECRET  # neither with a key nor through the app


def test_without_the_right_to_manage_access_a_key_no_project_has_is_not_told(
    app: Flask, app_lists: FakeApp, repositories: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    given = roles.permissions
    monkeypatch.setattr(roles, "permissions", lambda role: given(role) - {"github.manage"})
    assert set(picker(as_role(app, "maintainer"))["mine"]) == {"rp/by-app", "rp/of-open-project"}


def test_being_given_the_project_shows_its_repository(app: Flask, app_lists: FakeApp, repositories: None) -> None:
    project = projects.by_repository("rp/of-secret-project")
    assert project is not None
    grant = {"type": "user", "id": "rp-maintainer", "level": "maintainer"}
    projects.change(project["id"], lambda p: {**p, "access": {"mode": "restricted", "grants": [grant]}})
    access.forget_restrictions()
    seen = picker(as_role(app, "maintainer"))["mine"]
    assert seen["rp/of-secret-project"]["project"]["id"] == project["id"]
    assert "rp/app-of-secret-project" not in seen


def test_a_project_closed_by_its_client_does_not_tell_its_repository(
    app: Flask, repositories: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "closed_projects_shut", True)
    project = projects.by_repository("rp/of-open-project")
    assert project is not None
    if accounts.get("rp-client") is None:
        accounts.create("rp-client", "client", PASSWORD.format("client"), first_name="C", email="rp-c@example.com")
    clients.add_client(project["id"], "rp-client", "admin1")
    clients.set_switch(project["id"], None, "closed", "rp-client")
    assert "rp/of-open-project" not in picker(as_role(app, "maintainer"))["mine"]


def test_nothing_of_a_key_or_a_secret_is_told(admin: Client, app_lists: FakeApp, repositories: None) -> None:
    secret = push_messages.create("rp/by-key", "RP/By-Key", "https://panel.example.com", "admin1")
    said = json.dumps(picker(admin))
    channel = push_messages.get("rp/by-key") or {}
    assert secret and secret not in said and str(channel["id"]) not in said
    for word in ("ssh-", "SHA256:", github.public_key("rp/by-key").split()[1], "public_key", 'secret"', "hooks/push"):
        assert word not in said


# ---------------------------------------------------------------- fast, whatever GitHub does


def test_a_slow_github_is_not_waited_for(
    admin: Client, app_lists: FakeApp, repositories: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "repository_list_wait_seconds", 0)
    app_lists.answers.clear()
    found = picker(admin)
    assert "rp/by-key" in found["mine"] and "rp/by-app" not in found["mine"] and found["meta"]["complete"] is False
    picker(admin)
    assert app_lists.asked == 1  # one reading at a time
    app_lists.answers.set()
    until = time.time() + 5
    while time.time() < until and not picker(admin)["meta"]["complete"]:
        time.sleep(0.02)
    assert "rp/by-app" in picker(admin)["mine"]


def test_an_unreachable_github_is_asked_again_only_later(admin: Client, app_lists: FakeApp, repositories: None) -> None:
    app_lists.down = True
    for _ in range(3):
        found = picker(admin)
        assert "rp/by-key" in found["mine"] and found["meta"]["complete"] is False
    assert app_lists.asked == 1


def test_what_was_known_stays_while_github_is_unreachable(
    admin: Client, app_lists: FakeApp, repositories: None
) -> None:
    picker(admin)
    when, known = github_app._repositories[5]
    github_app._repositories[5] = (when - 3600, known)
    app_lists.down = True
    found = picker(admin)
    assert "rp/by-app" in found["mine"] and found["meta"]["complete"] is False


def test_200_repositories_ask_git_for_nothing(
    admin: Client, app_lists: FakeApp, repositories: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    many = [{"repo": f"rp/k{n}", "spelling": f"rp/k{n}", "public_key": "ssh-ed25519 A", "created": 1.0, "github_url": ""}
            for n in range(200)]  # fmt: skip
    monkeypatch.setattr(github, "keys", lambda: many)
    monkeypatch.setattr(github.subprocess, "run", lambda *a, **k: pytest.fail("git was run for the list"))
    monkeypatch.setattr(github_app, "request", lambda *a, **k: pytest.fail("GitHub was asked about one repository"))
    started = time.perf_counter()
    found = picker(admin)
    assert found["meta"]["total"] >= 200 and len(found["data"]) == 200
    assert time.perf_counter() - started < 2


# ---------------------------------------------------------------- one status


def status(admin: Client, rid: str) -> tuple[str, str | None]:
    listed = admin[0].get("/api/v1/push-messages").get_json()["data"]
    return next((r["status"], r["problem"]) for r in listed if r["repo"] == rid)


def test_the_status_of_a_connection(admin: Client, repositories: None) -> None:
    key = "rp/by-key"
    assert status(admin, key) == ("connected", None)  # the code can be read; pushes at once are an extra
    assert status(admin, "rp/half") == ("unfinished", None)
    push_messages.create(key, "RP/By-Key", "https://panel.example.com", "admin1")
    assert status(admin, key) == ("connected", None)  # set up before the steps existed: no push yet
    connecting.choose(key, "RP/By-Key", "key", "admin1")
    connecting._change(key, read_at=time.time())
    assert status(admin, key) == ("connected", None)  # its second step waits
    push_messages._record(key, refused={"at": time.time(), "reason": "signature"})
    assert status(admin, key) == ("attention", "refused")
    push_messages._record(key, refused=None, ok_at=time.time())
    assert status(admin, key) == ("connected", None)


def test_messages_that_go_to_an_old_address_need_attention(admin: Client, repositories: None) -> None:
    push_messages.create("rp/by-key", "RP/By-Key", "https://old.example.com", "admin1")
    assert status(admin, "rp/by-key") == ("attention", "address")


def test_code_that_github_refuses_needs_attention_until_it_is_read(admin: Client, repositories: None) -> None:
    key = "rp/by-key"
    github.note_reading(key, False, "ssh: Could not resolve hostname github.com")
    assert status(admin, key) == ("connected", None)  # GitHub not answering is no lost access
    github.note_reading(key, False, "git@github.com: Permission denied (publickey).")
    assert status(admin, key) == ("attention", "unread")
    github.note_reading(key, True)
    assert status(admin, key) == ("connected", None)


def test_a_public_repository_is_connected_once_it_was_read(admin: Client, repositories: None) -> None:
    github_app.disconnect()
    rid = "rp/app-of-secret-project"  # nothing connects it now
    assert status(admin, rid) == ("unfinished", None)
    github.note_reading(rid, True)
    assert status(admin, rid) == ("connected", None)


def test_only_repositories_in_use_are_remembered(admin: Client) -> None:
    github.note_reading("rp/nobody", False, "Repository not found")
    assert github.reading_of("rp/nobody") is None
