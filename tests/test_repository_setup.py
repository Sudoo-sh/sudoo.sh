"""The guided "Connect a repository" (repos/connecting.py, web/v1/repository_setup.py): the two ways, the key that is
not used before GitHub accepts it, changing the way without losing access, resuming, and who may do it. Git and the
GitHub App are played by a fake GitHub."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from flask.testing import FlaskClient
from tests.test_push_messages import Sender

from sudoo import exposure, projects
from sudoo.config import settings
from sudoo.repos import connecting, github, github_app
from sudoo.storage import storage
from sudoo.triggers import arrivals, push_messages
from sudoo.web.v1 import github as pages

Client = tuple[FlaskClient, dict[str, str]]
SHOP, NAME = "acme/connect-shop", "Acme/Connect-Shop"
PATH = f"/api/v1/repository-setup/{SHOP}"
DENIED = "git@github.com: Permission denied (publickey).\nfatal: Could not read from remote repository."
ELSEWHERE = "ERROR: Repository not found.\nfatal: Could not read from remote repository."
ANONYMOUS = "fatal: could not read Username for 'https://github.com': terminal prompts disabled"


class FakeGitHub:
    """Which way in works, and what git says when none does."""

    def __init__(self) -> None:
        self.public = False
        self.key_added = False
        self.key_error = DENIED
        self.other_error = ANONYMOUS
        self.app: dict[str, Any] | None = None
        self.app_has: set[str] = set()
        self.reason = "not_selected"
        self.asked: list[tuple[str, bool]] = []  # (address, with a key that waits)

    def reads(self, address: str, **env: str) -> tuple[bool, str]:
        waiting = "SUDOO_GIT_KEYS_DIR" in env
        self.asked.append((address, waiting))
        if waiting or (not env and github.has_key(SHOP)):
            return self.key_added, "" if self.key_added else self.key_error
        through_app = not env and SHOP in self.app_has
        return self.public or through_app, "" if self.public or through_app else self.other_error


@pytest.fixture
def hub(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeGitHub]:
    fake = FakeGitHub()
    monkeypatch.setattr(connecting, "_git_reads", fake.reads)
    monkeypatch.setattr(connecting, "LEAST_SECONDS", 1)  # every look asks
    monkeypatch.setattr(exposure, "address", lambda name: "https://panel.example.com/")
    monkeypatch.setattr(pages, "_trigger_running", lambda: True)
    monkeypatch.setattr(github_app, "describe", lambda: fake.app)
    monkeypatch.setattr(github_app, "sync_if_stale", lambda *a: False)
    monkeypatch.setattr(github_app, "covers", lambda name: name.lower() in fake.app_has)
    monkeypatch.setattr(github_app, "installation_for", lambda owner: 7 if fake.app_has else None)
    monkeypatch.setattr(github_app, "owner_type", lambda owner: "Organization")
    monkeypatch.setattr(github_app, "explain", lambda name: {"reason": fake.reason, "message": "", "label": "",
                                                             "url": "https://github.com/settings/installations/7"})  # fmt: skip
    _clean()
    yield fake
    _clean()


def _clean() -> None:
    connecting.stop(SHOP)
    github.delete_key(SHOP)
    storage().delete(push_messages.COLLECTION, SHOP)
    arrivals.forget(SHOP)


APP = {"owner": {"login": "Acme", "type": "Organization"}}


def look(admin: Client, address: str = f"https://github.com/{NAME}") -> dict[str, Any]:
    answer = admin[0].post("/api/v1/repository-setup", json={"repo": address}, headers=admin[1])
    assert answer.status_code == 200, answer.get_json()
    return dict(answer.get_json()["data"])


def choose(admin: Client, way: str) -> dict[str, Any]:
    answer = admin[0].post(f"{PATH}/way", json={"way": way}, headers=admin[1])
    assert answer.status_code == 200, answer.get_json()
    return dict(answer.get_json()["data"])


def poll(admin: Client) -> dict[str, Any]:
    return dict(admin[0].get(f"{PATH}?check=true").get_json()["data"])


def row(admin: Client) -> dict[str, Any]:
    listed = admin[0].get("/api/v1/push-messages").get_json()["data"]
    return next(entry for entry in listed if entry["repo"] == SHOP)


def messages(admin: Client, **body: Any) -> Any:
    return admin[0].post(f"{PATH}/messages", json=body, headers=admin[1])


# ---------------------------------------------------------------- the address


@pytest.mark.parametrize(
    "text",
    [
        "Acme/Connect-Shop",
        "  https://github.com/Acme/Connect-Shop  ",
        "github.com/Acme/Connect-Shop",
        "https://www.github.com/Acme/Connect-Shop.git",
        "https://github.com/Acme/Connect-Shop/tree/main/addons?tab=readme#top",
        "git@github.com:Acme/Connect-Shop.git",
        "ssh://git@github.com/Acme/Connect-Shop.git",
        "https://someone:ghp_secret@github.com/Acme/Connect-Shop",
    ],
)
def test_any_address_of_the_repository_is_understood(text: str) -> None:
    assert connecting.pasted(text) == NAME


@pytest.mark.parametrize("text", ["", "acme", "https://gitlab.com/acme/shop", "gitlab.com/acme/shop", "https://github.com/acme",
                                  "https://evil.example/github.com/acme/shop", "acme/..", "file:///etc/passwd"])  # fmt: skip
def test_anything_else_is_not_a_repository(admin: Client, hub: FakeGitHub, text: str) -> None:
    assert connecting.pasted(text) is None
    answer = admin[0].post("/api/v1/repository-setup", json={"repo": text}, headers=admin[1])
    assert answer.status_code == 400 and hub.asked == []


def test_looking_creates_nothing(admin: Client, hub: FakeGitHub) -> None:
    found = look(admin)
    assert (found["step"], found["way"], found["started"]) == ("choose", None, False)
    assert found["reading"] == {"ok": False, "reason": "private"}
    assert found["github"]["action"] == "create" and found["github"]["owner_type"] == "Organization"
    assert connecting.get(SHOP) is None and not github.has_key(SHOP) and push_messages.get(SHOP) is None


def test_what_is_connected_already_is_ready(admin: Client, hub: FakeGitHub) -> None:
    hub.app, hub.app_has = APP, {SHOP}
    found = look(admin)
    assert (found["step"], found["way"], found["instant"]) == ("done", "github", True)
    assert found["github"]["action"] == "ready"  # the ways are in the answer although nothing is left to choose


# ---------------------------------------------------------------- the key


def test_the_key_then_the_pushes(admin: Client, hub: FakeGitHub) -> None:
    found = choose(admin, "key")
    assert found["step"] == "key" and found["key"]["public_key"].startswith("ssh-ed25519 ")
    assert found["key"]["page_url"] == f"https://github.com/{SHOP}/settings/keys/new"
    assert row(admin)["setup"] == "key"
    waiting = poll(admin)
    assert waiting["step"] == "key" and waiting["reading"]["reason"] == "key_missing"
    hub.key_added = True
    found = poll(admin)
    assert found["step"] == "messages" and github.public_key(SHOP) == waiting["key"]["public_key"]
    assert found["key"] is None and row(admin)["setup"] == "messages"
    made = messages(admin)
    assert made.status_code == 201
    channel = made.get_json()["data"]["messages"]
    assert channel["secret"] and channel["address"].startswith("https://panel.example.com/hooks/push/")
    Sender(admin[0], channel).send({"repository": {"full_name": NAME}}, "ping")
    found = dict(admin[0].get(PATH).get_json()["data"])
    assert (found["step"], found["instant"]) == ("done", True) and row(admin)["setup"] is None


def test_a_key_that_waits_is_not_used_by_git(admin: Client, hub: FakeGitHub) -> None:
    choose(admin, "key")
    assert not github.has_key(SHOP) and github.access_via(SHOP) == "public"
    folder = settings.keys_dir / "setup"
    assert (folder / "known_hosts").resolve() == (settings.keys_dir / "known_hosts").resolve()
    stored = next((folder / "deploy").glob("*.key")).read_text()
    assert "PRIVATE KEY" not in stored
    hub.key_added = True
    poll(admin)
    assert github.has_key(SHOP) and not connecting.key_waits(SHOP)


def test_a_key_on_another_repository_is_told_apart_and_can_be_replaced(admin: Client, hub: FakeGitHub) -> None:
    first = choose(admin, "key")["key"]["public_key"]
    hub.key_error = ELSEWHERE
    assert poll(admin)["reading"]["reason"] == "key_elsewhere"
    answer = admin[0].post(f"{PATH}/key", headers=admin[1])
    assert answer.status_code == 201 and answer.get_json()["data"]["key"]["public_key"] != first
    hub.key_added = True
    poll(admin)
    assert admin[0].post(f"{PATH}/key", headers=admin[1]).status_code == 409  # it works: never replaced


@pytest.mark.parametrize(
    ("said", "reason"),
    [
        ("ssh: Could not resolve hostname github.com: Temporary failure in name resolution", "unreachable"),
        ("ERROR: The 'acme' organization has enabled or enforced SAML SSO.", "sso"),
        ("something new", "other"),
    ],
)
def test_other_refusals_have_a_reason(admin: Client, hub: FakeGitHub, said: str, reason: str) -> None:
    choose(admin, "key")
    hub.key_error = said
    found = poll(admin)
    assert found["reading"]["reason"] == reason and said not in json.dumps(found)


def test_a_public_repository_needs_no_key(admin: Client, hub: FakeGitHub) -> None:
    hub.public = True
    assert look(admin)["step"] == "choose"
    assert choose(admin, "key")["step"] == "messages"
    assert not github.has_key(SHOP) and not connecting.key_waits(SHOP)


def test_a_lost_secret_is_replaced_when_going_on(admin: Client, hub: FakeGitHub) -> None:
    hub.public = True
    choose(admin, "key")
    first = messages(admin).get_json()["data"]["messages"]["secret"]
    again = look(admin)
    assert again["step"] == "messages" and first not in json.dumps(again)
    assert messages(admin).status_code == 409
    second = messages(admin, new_secret=True)
    assert second.status_code == 201 and second.get_json()["data"]["messages"]["secret"] != first
    assert first not in json.dumps(storage().logs(limit=50), default=str)


def test_going_on_keeps_the_same_key(admin: Client, hub: FakeGitHub) -> None:
    first = choose(admin, "key")["key"]["public_key"]
    assert look(admin)["key"]["public_key"] == first and choose(admin, "key")["key"]["public_key"] == first


def test_ending_a_setup_leaves_nothing_behind(admin: Client, hub: FakeGitHub) -> None:
    choose(admin, "key")
    assert admin[0].delete(PATH, headers=admin[1]).status_code == 204
    assert not connecting.key_waits(SHOP) and connecting.get(SHOP) is None
    assert admin[0].delete(PATH, headers=admin[1]).status_code == 404


def test_ending_a_setup_keeps_what_works(admin: Client, hub: FakeGitHub) -> None:
    choose(admin, "key")
    hub.key_added = True
    poll(admin)
    admin[0].delete(PATH, headers=admin[1])
    assert github.has_key(SHOP) and row(admin)["setup"] is None


# ---------------------------------------------------------------- GitHub


def test_github_is_ready_as_soon_as_the_app_has_the_repository(admin: Client, hub: FakeGitHub) -> None:
    hub.app = APP
    assert look(admin)["github"]["action"] == "choose"
    found = choose(admin, "github")
    assert found["step"] == "github" and found["github"]["url"].endswith("/installations/7")
    assert row(admin)["setup"] == "github"
    hub.app_has = {SHOP}
    found = poll(admin)
    assert (found["step"], found["instant"]) == ("done", True)
    assert not github.has_key(SHOP) and push_messages.get(SHOP) is None


def test_the_app_not_telling_about_pushes_is_said(
    admin: Client, hub: FakeGitHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pages, "_trigger_running", lambda: False)
    hub.app, hub.app_has = APP, {SHOP}
    found = choose(admin, "github")
    assert (found["step"], found["instant"]) == ("done", False)


@pytest.mark.parametrize(("reason", "action"), [("app_owned_elsewhere", "elsewhere"), ("not_found", "missing")])
def test_an_app_that_can_never_read_it_is_not_offered(admin: Client, hub: FakeGitHub, reason: str, action: str) -> None:
    hub.app, hub.reason = APP, reason
    found = look(admin)["github"]
    assert (found["action"], found["possible"], found["app_owner"]) == (action, False, "Acme")
    answer = admin[0].post(f"{PATH}/way", json={"way": "github"}, headers=admin[1])
    assert answer.status_code == 409 and connecting.get(SHOP) is None


# ---------------------------------------------------------------- changing the way


def _by_key(admin: Client, hub: FakeGitHub) -> dict[str, Any]:
    hub.key_added = True
    choose(admin, "key")
    poll(admin)
    channel: dict[str, Any] = messages(admin).get_json()["data"]["messages"]
    Sender(admin[0], channel).send({"repository": {"full_name": NAME}}, "ping")
    assert row(admin)["setup"] is None
    return channel


def test_from_the_key_to_github_the_key_works_until_the_app_does(admin: Client, hub: FakeGitHub) -> None:
    _by_key(admin, hub)
    hub.app = APP
    assert choose(admin, "github")["step"] == "github"
    assert github.has_key(SHOP) and push_messages.get(SHOP) is not None
    hub.app_has = {SHOP}
    assert poll(admin)["step"] == "done"
    assert not github.has_key(SHOP) and push_messages.get(SHOP) is None


def test_the_webhook_stays_while_the_app_does_not_tell_about_pushes(
    admin: Client, hub: FakeGitHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    _by_key(admin, hub)
    monkeypatch.setattr(pages, "_trigger_running", lambda: False)
    hub.app, hub.app_has = APP, {SHOP}
    choose(admin, "github")
    assert push_messages.get(SHOP) is not None


def test_from_github_to_a_key_the_app_works_until_the_key_does(admin: Client, hub: FakeGitHub) -> None:
    hub.app, hub.app_has = APP, {SHOP}
    arrivals.note(SHOP, "main", "a" * 40, arrivals.APP)
    assert choose(admin, "key")["step"] == "key"
    assert github.access_via(SHOP) == "github-app"
    hub.key_added = True
    found = poll(admin)
    assert found["step"] == "messages" and github.access_via(SHOP) == "deploy-key"  # its own webhook comes next


def test_a_later_look_never_takes_a_key_away(admin: Client, hub: FakeGitHub) -> None:
    hub.app, hub.app_has = APP, {SHOP}
    choose(admin, "github")
    github.create_key(SHOP)  # through the API, after the setup was done
    poll(admin)
    assert github.has_key(SHOP)


# ---------------------------------------------------------------- existing connections, and who may


def test_an_existing_deploy_key_is_left_alone(admin: Client, hub: FakeGitHub) -> None:
    github.create_key(NAME)
    hub.key_added = True
    assert row(admin)["setup"] is None
    found = look(admin)
    assert (found["way"], found["step"], found["started"]) == ("key", "messages", False)
    key = github.public_key(SHOP)
    assert choose(admin, "key")["step"] == "messages" and github.public_key(SHOP) == key


def test_only_people_who_may_manage_the_repository(
    admin: Client, operator: Client, hub: FakeGitHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, headers = operator
    assert client.post("/api/v1/repository-setup", json={"repo": SHOP}, headers=headers).status_code == 403
    monkeypatch.setattr(projects, "by_repository", lambda rid: {"id": "p1", "name": "Shop"})
    monkeypatch.setattr(pages.project_access, "allowed", lambda user, what, project: False)
    client, headers = admin
    assert client.post("/api/v1/repository-setup", json={"repo": SHOP}, headers=headers).status_code == 403
    assert client.post(f"{PATH}/way", json={"way": "key"}, headers=headers).status_code == 403
    assert client.get(PATH).status_code == 403 and client.delete(PATH, headers=headers).status_code == 403
    assert hub.asked == [] and connecting.get(SHOP) is None


def test_what_is_done_is_in_the_audit_log(admin: Client, hub: FakeGitHub) -> None:
    choose(admin, "key")
    assert f"{SHOP} (key)" in json.dumps(storage().logs(limit=20), default=str)


# ---------------------------------------------------------------- asking GitHub


def test_pages_that_ask_together_share_one_look(hub: FakeGitHub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(connecting, "LEAST_SECONDS", 30)
    for _ in range(5):
        connecting.look(SHOP, NAME)
    assert len(hub.asked) == 1
    connecting.look(SHOP, NAME, fresh=True)
    assert len(hub.asked) == 2


def test_the_page_never_asks_more_often_than_every_three_seconds(monkeypatch: pytest.MonkeyPatch) -> None:
    for wanted, used in ((0, 0), (1, 3), (5, 5), (60, 60)):
        monkeypatch.setattr(settings, "repository_setup_check_seconds", wanted, raising=False)
        assert connecting.check_seconds() == used


def test_git_is_run_without_the_panels_rules_for_a_waiting_key(monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[tuple[list[str], Any]] = []

    def run(command: list[str], **more: Any) -> subprocess.CompletedProcess[str]:
        ran.append((command, more["env"]))
        raise subprocess.TimeoutExpired(command, 1)

    monkeypatch.setattr(connecting.subprocess, "run", run)
    assert connecting._git_reads("git@github.com:a/b.git", SUDOO_GIT_KEYS_DIR="/x") == (False, "timed out")
    assert ran[0][1]["GIT_CONFIG_COUNT"] == "0" and ran[0][1]["SUDOO_GIT_KEYS_DIR"] == "/x"
    connecting._git_reads("https://github.com/a/b")
    assert ran[1][1] is None  # as every other git command of the panel


def test_the_app_covers_only_what_it_was_given(monkeypatch: pytest.MonkeyPatch) -> None:
    installed = {"id": 7, "account": "Acme", "repository_selection": "selected", "suspended": False}
    monkeypatch.setattr(github_app, "installations", lambda: [installed])
    monkeypatch.setattr(github_app, "installation_repositories", lambda i: [{"full_name": "Acme/Shop"}])
    assert github_app.covers("acme/shop") and not github_app.covers("acme/other")
    assert not github_app.covers("stranger/shop")
    installed["repository_selection"] = "all"
    monkeypatch.setattr(github_app, "installation_token", lambda number: "ghs_fake")

    def answer(method: str, path: str, **more: Any) -> Any:
        if path == "/repos/acme/shop":
            return {}
        raise github_app.GitHubError("no", 404 if path == "/repos/acme/other" else 502)

    monkeypatch.setattr(github_app, "request", answer)
    assert github_app.covers("acme/shop") and not github_app.covers("acme/other")
    with pytest.raises(github_app.GitHubError):
        github_app.covers("acme/broken")
    installed["suspended"] = True
    assert not github_app.covers("acme/shop")


def test_what_an_account_is_comes_from_its_public_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []

    def answer(method: str, path: str, **more: Any) -> Any:
        asked.append(path)
        if path == "/users/ghost":
            raise github_app.GitHubError("no", 404)
        return {"type": "Organization"}

    monkeypatch.setattr(github_app, "request", answer)
    monkeypatch.setattr(github_app, "_owner_types", {})
    assert [github_app.owner_type(name) for name in ("Acme", "acme", "ghost")] == ["Organization"] * 2 + [None]
    assert asked == ["/users/Acme", "/users/ghost"]


def test_no_file_of_the_flow_is_readable_by_others(admin: Client, hub: FakeGitHub) -> None:
    choose(admin, "key")
    folder: Path = settings.keys_dir / "setup" / "deploy"
    assert folder.stat().st_mode & 0o077 == 0 and next(folder.glob("*.key")).stat().st_mode & 0o077 == 0
