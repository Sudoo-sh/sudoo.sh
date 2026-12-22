"""A public GitHub App can be installed by anyone: only the installations the panel accepted count. Strangers' ones give
no code, no events, no repositories and leave nothing behind; the one a person made to connect a repository they may
manage here is accepted. GitHub is a stand-in that counts what it is asked."""

from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Iterator
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient

from sudoo import exposure, projects
from sudoo.config import Settings
from sudoo.core import vault
from sudoo.repos import connecting, github, github_app
from sudoo.storage import storage
from sudoo.triggers import arrivals, deliveries, push_messages
from sudoo.triggers.github_app import GitHubAppWebhook
from sudoo.web.v1 import github as pages

Client = tuple[FlaskClient, dict[str, str]]
SECRET = "hook-secret-" + "x" * 20
SHOP, NAME = "acme/shop", "Acme/Shop"
PATH = f"/api/v1/repository-setup/{SHOP}"


class FakeGitHub:
    """GitHub's side: which installations exist, and what each may read."""

    def __init__(self) -> None:
        self.installations: dict[int, dict[str, Any]] = {}
        self.moved: dict[str, int] = {}  # a repository's old name -> the installation of its new owner
        self.public = True
        self.permissions: dict[str, str] = {"contents": "read", "metadata": "read"}
        self.calls: list[tuple[str, str]] = []
        self.down = False

    def install(self, number: int, account: str, *repos: str, everything: bool = False, **more: Any) -> dict[str, Any]:
        self.installations[number] = {
            "id": number,
            "account": {"login": account, "type": "Organization"},
            "repository_selection": "all" if everything else "selected",
            "html_url": f"https://github.com/organizations/{account}/settings/installations/{number}",
            "permissions": self.permissions,
            "repos": list(repos),
            **more,
        }
        return self.installations[number]

    def _of(self, name: str) -> dict[str, Any]:
        for found in self.installations.values():
            if name.lower() in [r.lower() for r in found["repos"]] or self.moved.get(name.lower()) == found["id"]:
                return found
        raise github_app.GitHubError("GitHub answered 404: Not Found.", 404)

    def request(
        self, method: str, path: str, *, bearer: str | None = None, body: Any = None, timeout: float = 20
    ) -> Any:
        self.calls.append((method, path))
        if self.down:
            raise github_app.GitHubError("GitHub cannot be reached (OSError).")
        parts = path.split("?")[0].strip("/").split("/")
        if parts[0] == "users" and len(parts) == 2:
            return {"type": "Organization"}
        if parts[0] == "apps":
            assert bearer is None  # with the app's key GitHub shows a private app too
            if self.public:
                return {"slug": parts[1]}
        elif parts == ["app"]:
            return {"permissions": self.permissions}
        elif parts == ["app", "installations"]:
            return list(self.installations.values())
        elif parts[:2] == ["app", "installations"] and int(parts[2]) in self.installations:
            found = self.installations[int(parts[2])]
            if len(parts) == 3:
                return found
            for wanted in (body or {}).get("repositories", []):
                if wanted.lower() not in [r.split("/")[1].lower() for r in found["repos"]]:
                    raise github_app.GitHubError("GitHub answered 422: not accessible.", 422)
            return {"token": f"ghs_{parts[2]}", "expires_at": "2099-01-01T00:00:00Z"}
        elif parts[0] == "repos" and parts[-1] == "installation":
            return self._of("/".join(parts[1:3]))
        elif parts[0] == "repos":
            return {"full_name": "/".join(parts[1:3])} if self._of("/".join(parts[1:3])) else None
        elif parts[0] in ("orgs", "users") and parts[-1] == "installation":
            for found in self.installations.values():
                if found["account"]["login"].lower() == parts[1].lower():
                    return found
        elif path.startswith("/installation/repositories"):
            assert bearer
            found = self.installations[int(bearer.removeprefix("ghs_"))]
            return {"repositories": [{"full_name": r, "private": True} for r in found["repos"]]}
        raise github_app.GitHubError("GitHub answered 404: Not Found.", 404)


@pytest.fixture
def hub(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeGitHub]:
    fake = FakeGitHub()
    monkeypatch.setattr(github_app, "request", fake.request)
    monkeypatch.setattr(github_app, "app_jwt", lambda: "jwt")
    monkeypatch.setattr(connecting, "LEAST_SECONDS", 1)
    monkeypatch.setattr(connecting, "_APP_SECONDS", 0)
    monkeypatch.setattr(connecting, "_git_reads", lambda *a, **k: (False, "fatal: could not read Username"))
    monkeypatch.setattr(exposure, "address", lambda name: "https://panel.example.com/")
    monkeypatch.setattr(pages, "_trigger_running", lambda: True)
    _clean()
    app_is(True)
    yield fake
    _clean()


def app_is(public: bool, owner: str = "yousef") -> None:
    """Connect the app, owned by a person's own account."""
    github_app._write(
        {"id": 1, "slug": "sudoo-sh-x", "name": "Sudoo.sh x", "client_id": "c", "owner": {"login": owner, "type": "User"},
         "public": public, "installations": {}, "webhook_secret": vault.encrypt(SECRET, "github-app:webhook_secret")}
    )  # fmt: skip


def _clean() -> None:
    github_app.disconnect()
    github_app._owner_types.clear()
    connecting.stop(SHOP)
    github.delete_key(SHOP)
    for collection, key in ((push_messages.COLLECTION, SHOP), (deliveries.COLLECTION, "recent")):
        storage().delete(collection, key)
    arrivals.forget(SHOP)


def accounts() -> list[str]:
    return sorted(i["account"] for i in github_app.installations())


def start(admin: Client) -> dict[str, Any]:
    answer = admin[0].post(f"{PATH}/way", json={"way": "github"}, headers=admin[1])
    assert answer.status_code == 200, answer.get_json()
    return dict(answer.get_json()["data"])


def poll(admin: Client) -> dict[str, Any]:
    return dict(admin[0].get(f"{PATH}?check=true").get_json()["data"])


class Hook:
    """The app's webhook, with GitHub's signature on everything (strangers' events have it too)."""

    def __init__(self) -> None:
        self.updates: list[Any] = []
        trigger = GitHubAppWebhook(Settings())
        app = Flask("hook")
        app.register_blueprint(trigger.blueprint())  # type: ignore[arg-type]
        trigger.start(lambda *a, **k: self.updates.append((a, k)))
        self.client = app.test_client()
        self.count = 0

    def send(self, event: str, payload: dict[str, Any]) -> Any:
        self.count += 1
        body = json.dumps(payload).encode()
        signature = "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
        return self.client.post(
            github_app.HOOK_PATH,
            data=body,
            headers={"X-Hub-Signature-256": signature, "X-GitHub-Event": event, "Content-Type": "application/json",
                     "X-GitHub-Delivery": f"public-{self.count}"},
        )  # fmt: skip


def push(number: int | None, repository: str) -> dict[str, Any]:
    event = {"ref": "refs/heads/main", "before": "0" * 40, "after": "a" * 40, "repository": {"full_name": repository}}
    return {**event, "installation": {"id": number}} if number else event


# ---------------------------------------------------------------- strangers


def test_a_strangers_installation_is_never_kept(admin: Client, hub: FakeGitHub) -> None:
    hub.install(666, "evil", "evil/shop")
    assert github_app.sync_installations() == []
    assert admin[0].get("/api/v1/github/app").get_json()["data"]["app"]["installations"] == []
    assert github_app.repositories(5) == ([], True) and github_app.token_for("evil") is None
    assert not github_app.covers("evil/shop")
    assert not [path for _, path in hub.calls if "access_tokens" in path or path.startswith("/installation/")]


def test_the_id_in_the_address_accepts_nothing(admin: Client, hub: FakeGitHub) -> None:
    """GitHub's redirect brings an installation id that anybody can write in a link to the panel."""
    hub.install(666, "evil", "evil/shop")
    answer = admin[0].post("/api/v1/github/app/installations", json={"installation_id": 666}, headers=admin[1])
    assert answer.status_code == 409 and accounts() == []


@pytest.mark.parametrize("event", ["push", "create", "delete", "pull_request", "installation_repositories"])
def test_a_strangers_events_do_nothing(hub: FakeGitHub, monkeypatch: pytest.MonkeyPatch, event: str) -> None:
    hub.install(666, "evil", "evil/shop")
    handled: list[str] = []
    monkeypatch.setattr(GitHubAppWebhook, "handle", lambda self, event, payload: handled.append(event))
    hook = Hook()
    for payload in (push(666, "evil/shop"), push(666, NAME), push(None, NAME), {}):
        answer = hook.send(event, {"action": "opened", "ref_type": "branch", **payload})
        assert answer.status_code == 202 and answer.get_json()["ignored"] is True
    assert handled == [] and hook.updates == [] and hub.calls == []


def test_a_flood_leaves_nothing_behind(hub: FakeGitHub) -> None:
    before = (github_app._file().read_text(), storage().all(deliveries.COLLECTION), len(storage().logs(limit=500)))
    hook = Hook()
    for number in range(1000, 1050):
        account = {"login": f"stranger-{number}", "type": "User"}
        for action in ("created", "suspend", "unsuspend", "new_permissions_accepted", "deleted"):
            answer = hook.send("installation", {"action": action, "installation": {"id": number, "account": account}})
            assert answer.status_code == 202
        hook.send("push", push(number, f"stranger-{number}/shop"))
    after = (github_app._file().read_text(), storage().all(deliveries.COLLECTION), len(storage().logs(limit=500)))
    assert after == before and hub.calls == []


def test_strangers_cannot_push_ours_out(hub: FakeGitHub) -> None:
    """A public app's list on GitHub is as long as strangers make it: ours are asked about one by one."""
    hub.install(7, "Acme", NAME)
    assert github_app.accept_for(NAME, "sara")
    for number in range(1000, 1100):
        hub.install(number, f"stranger-{number}")
    hub.calls.clear()
    assert [i["account"] for i in github_app.sync_installations()] == ["Acme"]
    assert not [path for _, path in hub.calls if path.startswith("/app/installations?")]


def test_a_stranger_with_a_repository_of_the_same_name(admin: Client, hub: FakeGitHub) -> None:
    hub.install(666, "evil", "evil/shop", everything=True)
    assert start(admin)["step"] == "github"
    hook = Hook()
    account = {"login": "evil", "type": "User"}
    created = {"action": "created", "installation": {"id": 666, "account": account},
               "repositories": [{"full_name": NAME, "name": "Shop"}]}  # fmt: skip
    assert hook.send("installation", created).status_code == 202
    found = poll(admin)
    assert found["step"] == "github" and found["reading"]["reason"] == "app_waiting" and accounts() == []


def test_a_repository_that_moved_to_a_stranger_is_not_accepted(admin: Client, hub: FakeGitHub) -> None:
    hub.install(666, "evil", "evil/shop")
    hub.moved[SHOP] = 666  # GitHub follows the old name to the new owner
    start(admin)
    assert poll(admin)["step"] == "github" and accounts() == []


# ---------------------------------------------------------------- the one that was started here


def test_the_installation_started_here_is_accepted(admin: Client, hub: FakeGitHub) -> None:
    found = start(admin)
    assert found["step"] == "github"
    assert (found["github"]["action"], found["github"]["public"]) == ("install", True)
    assert found["github"]["url"] == "https://github.com/apps/sudoo-sh-x/installations/new"
    hub.install(7, "Acme", NAME)
    found = poll(admin)
    assert found["step"] == "done" and found["instant"]
    record = github_app.installations()[0]
    assert record["account"] == "Acme" and record["accepted"]["for"] == SHOP and record["accepted"]["by"]
    assert github_app.sync_installations()[0]["accepted"] == record["accepted"]


def test_an_installation_without_the_repository_is_not_accepted(admin: Client, hub: FakeGitHub) -> None:
    start(admin)
    hub.install(7, "Acme", "Acme/Other")
    assert poll(admin)["step"] == "github" and accounts() == []
    # GitHub knows the installation, but it was not given this repository
    hub.moved[SHOP] = 7
    assert poll(admin)["step"] == "github" and accounts() == []


def test_an_installation_nobody_started_waits_for_somebody_who_does(admin: Client, hub: FakeGitHub) -> None:
    hub.install(7, "Acme", NAME)
    hook = Hook()
    created = {"action": "created", "installation": {"id": 7, "account": {"login": "Acme"}}}
    assert hook.send("installation", created).get_json()["ignored"] is True
    looked = admin[0].post("/api/v1/repository-setup", json={"repo": NAME}, headers=admin[1]).get_json()["data"]
    assert looked["step"] == "choose" and accounts() == []  # looking accepts nothing
    assert start(admin)["step"] == "done" and accounts() == ["Acme"]  # and nothing is left to do on GitHub


def test_an_owners_approval_counts_after_the_page_was_closed(admin: Client, hub: FakeGitHub) -> None:
    start(admin)
    hub.install(7, "Acme", NAME)
    created = {"action": "created", "installation": {"id": 7, "account": {"login": "Acme"}}}
    assert Hook().send("installation", created).get_json()["ignored"] is False
    assert accounts() == ["Acme"]


def test_only_who_may_manage_the_project_starts_it(
    operator: Client, hub: FakeGitHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    hub.install(7, "Acme", NAME)
    monkeypatch.setattr(projects, "all_projects", lambda: [{"id": "shop", "repository": NAME, "repository_id": SHOP}])
    answer = operator[0].post(f"{PATH}/way", json={"way": "github"}, headers=operator[1])
    assert answer.status_code in (403, 404) and accounts() == []


def test_repositories_added_later_follow_and_only_there(admin: Client, hub: FakeGitHub) -> None:
    mine = hub.install(7, "Acme", NAME)
    hub.install(666, "evil", "evil/shop")
    start(admin)
    assert [r["full_name"] for r in github_app.repositories(5)[0]] == [NAME]
    mine["repos"].append("Acme/Second")
    hook = Hook()
    assert hook.send("installation_repositories", {"action": "added", "installation": {"id": 7}}).status_code == 200
    assert sorted(r["full_name"] for r in github_app.repositories(5)[0]) == ["Acme/Second", NAME]
    mine["repos"].remove("Acme/Second")
    hook.send("installation_repositories", {"action": "removed", "installation": {"id": 7}})
    assert not github_app.covers("Acme/Second")


def test_ours_is_suspended_and_uninstalled_a_strangers_event_does_not_touch_it(admin: Client, hub: FakeGitHub) -> None:
    hub.install(7, "Acme", NAME)
    start(admin)
    hook = Hook()
    for number, account in ((666, "Acme"), (666, "evil")):  # a stranger's number, whatever the account says
        gone = {"action": "deleted", "installation": {"id": number, "account": {"login": account}}}
        assert hook.send("installation", gone).status_code == 202
    assert accounts() == ["Acme"]
    ours = {"id": 7, "account": {"login": "Acme"}, "suspended_at": "2026-12-22T00:00:00Z"}
    assert hook.send("installation", {"action": "suspend", "installation": ours}).status_code == 200
    assert github_app.installation_for("acme") is None and accounts() == ["Acme"]
    assert hook.send("installation", {"action": "deleted", "installation": ours}).status_code == 200
    assert accounts() == []


def test_uninstalled_while_the_panel_was_away(admin: Client, hub: FakeGitHub) -> None:
    hub.install(7, "Acme", NAME)
    start(admin)
    hub.down = True
    with pytest.raises(github_app.GitHubError):
        github_app.sync_installations()
    assert accounts() == ["Acme"]  # GitHub's silence takes nothing away
    hub.down = False
    del hub.installations[7]
    assert github_app.sync_installations() == []


def test_a_super_admin_accepts_an_account_by_name(admin: Client, operator: Client, hub: FakeGitHub) -> None:
    hub.install(7, "Acme", NAME)
    path = "/api/v1/github/app/installations"
    assert operator[0].post(path, json={"account": "acme"}, headers=operator[1]).status_code == 403
    assert admin[0].post(path, json={"account": "nobody"}, headers=admin[1]).status_code == 400
    assert admin[0].post(path, json={"account": "a/b"}, headers=admin[1]).status_code == 400
    assert admin[0].post(path, json={"account": "acme"}, headers=admin[1]).status_code == 201
    assert accounts() == ["Acme"]


# ---------------------------------------------------------------- the app itself


def test_a_private_app_works_as_before(hub: FakeGitHub) -> None:
    hub.public = False
    app_is(False, owner="Acme")
    hub.install(7, "Acme", NAME)
    assert [i["account"] for i in github_app.sync_installations()] == ["Acme"]
    assert github_app.explain("other/shop")["reason"] == "app_owned_elsewhere"  # type: ignore[index]
    assert github_app.describe()["only_owners"] == ["private"]  # type: ignore[index]


def test_an_app_made_public_on_github_is_noticed(hub: FakeGitHub) -> None:
    app_is(False, owner="Acme")
    hub.permissions = {"contents": "read", "members": "read", "administration": "write"}
    hub.install(7, "Acme", NAME)
    hub.install(666, "evil", "evil/shop")
    assert github_app.record_installation(hub.installations[7])  # accepted while it was private: it stays
    assert not github_app.ours(push(666, "evil/shop"))  # also before the panel knows that it is public
    assert [i["account"] for i in github_app.sync_installations()] == ["Acme"]
    described = github_app.describe()
    assert described is not None and described["public"]
    assert described["only_owners"] == ["administration", "members"]
    assert github_app.explain("other/shop")["reason"] == "not_installed"  # type: ignore[index]


def test_somebody_elses_installation_shows_that_it_is_public(hub: FakeGitHub, monkeypatch: pytest.MonkeyPatch) -> None:
    app_is(False, owner="Acme")
    monkeypatch.setattr(github_app, "_read_visibility", lambda: None)  # GitHub did not say
    assert github_app.record_installation(hub.install(7, "Acme", NAME))
    hub.install(666, "evil", "evil/shop")
    assert [i["account"] for i in github_app.sync_installations()] == ["Acme"]
    assert github_app.is_public()


def test_the_manifest_of_a_public_app_asks_nothing_only_an_owner_may_give(admin: Client, hub: FakeGitHub) -> None:
    github_app.disconnect()
    path = "/api/v1/github/app/manifest"
    made = admin[0].post(path, json={"public": True}, headers=admin[1]).get_json()["data"]
    assert made["action"].startswith("https://github.com/settings/apps/new?state=")
    asked = made["manifest"]["default_permissions"]
    assert made["manifest"]["public"] is True and not {"members", "administration"} & set(asked)
    assert not [name for name in asked if name.startswith("organization")]
    private = admin[0].post(path, json={}, headers=admin[1]).get_json()["data"]["manifest"]
    assert private["public"] is False and private["default_permissions"]["members"] == "read"
    refused = admin[0].post(path, json={"public": True, "create_repositories": True}, headers=admin[1])
    assert refused.status_code == 400
