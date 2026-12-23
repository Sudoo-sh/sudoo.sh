"""The fix of a failed build in the API (GET /projects/<id>/builds/<build>/fix, POST .../fix/pull-request): read from
the code of the build's commit on the server, offered only where it is on and the caller may read the branch's logs;
the pull request comes from a branch of the panel's own, recomputed on the branch's newest commit, and is refused in
plain words without the GitHub App's write access. GitHub is never called: a fake answers."""

from __future__ import annotations

import base64
import subprocess
from collections.abc import Iterator
from typing import Any

import pytest

from sudoo import accounts, projects
from sudoo.config import live
from sudoo.core import audit
from sudoo.instances import store
from sudoo.projects import builds
from sudoo.repos import github_app
from sudoo.repos.github_app import GitHubError
from sudoo.storage import storage

REPOSITORY = "Acme/shop"
INSTANCE = "shop-main-fix"
MANIFEST = "{\n    'name': 'Shop',\n    'version': '18.0.1.0.0',\n    'depends': ['base'],\n    'data': [],\n}\n"
FAILED = ["ModuleNotFoundError: No module named 'yaml'"]


def _git(folder: Any, *args: str) -> str:
    return subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True, text=True).stdout.strip()


class FakeGitHub:
    def __init__(self, files: dict[str, str]) -> None:
        self.files = dict(files)
        self.permissions = {"contents": "write", "pull_requests": "write", "metadata": "read"}
        self.head = "c" * 40
        self.calls: list[tuple[str, str, Any]] = []
        self.pull_exists = False

    def request(self, method: str, path: str, *, bearer: str | None = None, body: Any = None,
                timeout: float = 20) -> Any:  # fmt: skip
        self.calls.append((method, path, body))
        root = f"/repos/{REPOSITORY}"
        if path == "/app/installations/7/access_tokens":
            return {"token": "ghs_fix"}
        if path == f"{root}/git/ref/heads/main":
            return {"object": {"sha": self.head}}
        if path.startswith(f"{root}/git/ref/heads/"):
            raise GitHubError("Not Found", 404)
        if path == f"{root}/git/trees/{self.head}?recursive=1":
            return {"tree": [{"path": p, "type": "blob"} for p in self.files]}
        if path.startswith(f"{root}/contents/"):
            name = path.removeprefix(f"{root}/contents/").split("?")[0]
            if name not in self.files:
                raise GitHubError("Not Found", 404)
            return {"type": "file", "content": base64.b64encode(self.files[name].encode()).decode()}
        if path == f"{root}/git/commits/{self.head}":
            return {"tree": {"sha": "t" * 40}}
        if path == f"{root}/git/trees" and method == "POST":
            return {"sha": "n" * 40}
        if path == f"{root}/git/commits" and method == "POST":
            return {"sha": "d" * 40}
        if path == f"{root}/git/refs" and method == "POST":
            return {"ref": body["ref"]}
        if path == f"{root}/pulls" and method == "POST":
            if self.pull_exists:
                raise GitHubError("GitHub answered 422: A pull request already exists", 422)
            return {"number": 12, "html_url": "https://github.com/Acme/shop/pull/12", "state": "open"}
        if path.startswith(f"{root}/pulls?"):
            return [{"number": 9, "html_url": "https://github.com/Acme/shop/pull/9", "state": "open"}]
        raise GitHubError("not faked: " + path, 404)

    def writes(self) -> list[tuple[str, str, Any]]:
        return [c for c in self.calls if c[0] in ("POST", "PATCH") and "access_tokens" not in c[1]]


@pytest.fixture
def build(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, Any]]:
    """A project, an instance whose clone holds the build's commit, and a failed build of that commit."""
    folder = store.folder(INSTANCE)
    addons = store.addons_dir(INSTANCE)
    addons.mkdir(parents=True)
    (folder / ".env").write_text(f"PROJECT=placeholder\nODOO_VERSION=18.0\nGIT_BRANCH=main\nINSTANCE={INSTANCE}\n")
    _git(addons, "init", "-q", "-b", "main")
    (addons / "shop").mkdir()
    (addons / "shop" / "__manifest__.py").write_text(MANIFEST)
    (addons / "requirements.txt").write_text("requests\n")
    _git(addons, "add", ".")
    _git(addons, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "first")
    sha = _git(addons, "rev-parse", "HEAD")
    project = projects.create(
        repository=REPOSITORY, odoo_version="18.0", edition="community", origin="linked", user="t"
    )
    entry = builds.add_entry({
        "type": "build", "project": project["id"], "branch": "main", "instance": INSTANCE, "status": "failed",
        "trigger": "push", "commit": {"sha": sha[:7], "full_sha": sha},
        "failure": {"step": "Installing", "reason": "x", "kind": "odoo", "details": FAILED, "repository": None},
    })  # fmt: skip
    fake = FakeGitHub({"shop/__manifest__.py": MANIFEST, "requirements.txt": "requests\n"})
    record = {"id": 7, "account": "Acme", "permissions": fake.permissions}
    monkeypatch.setattr(github_app, "connected", lambda: True)
    monkeypatch.setattr(github_app, "request", fake.request)
    monkeypatch.setattr(github_app, "app_jwt", lambda: "jwt")
    monkeypatch.setattr(github_app, "installation_for", lambda owner: 7 if owner.lower() == "acme" else None)
    monkeypatch.setattr(github_app, "installations", lambda: [record])
    yield {"project": project["id"], "id": entry["id"], "fake": fake, "sha": sha}
    builds.forget_project(project["id"])
    for key in list(storage().all(projects.COLLECTION)):
        projects.remove(key)
    live.change(dict.fromkeys(live.overrides()))
    import shutil

    shutil.rmtree(folder, ignore_errors=True)


def _url(found: dict[str, Any]) -> str:
    return f"/api/v1/projects/{found['project']}/builds/{found['id']}/fix"


def test_the_fix_is_read_from_the_builds_commit(admin: Any, build: dict[str, Any]) -> None:
    client, _ = admin
    answer = client.get(_url(build))
    assert answer.status_code == 200, answer.get_json()
    data = answer.get_json()["data"]
    assert data["fix"]["id"] == "python_requirement"
    assert data["fix"]["files"][0]["path"] == "requirements.txt"
    assert "+PyYAML" in data["fix"]["patch"]
    assert data["pull_requests"] == {"enabled": False, "allowed": False, "missing": []}
    assert data["reason"] is None and data["pull"] is None


def test_no_library_is_offered_where_builds_do_not_install_them(admin: Any, build: dict[str, Any]) -> None:
    store.update_env(INSTANCE, ENGINE="kubernetes")
    (store.folder(INSTANCE) / "kubernetes.json").write_text("{}")
    assert admin[0].get(_url(build)).get_json()["data"]["fix"] is None


def test_no_fix_when_the_setting_is_off(admin: Any, build: dict[str, Any]) -> None:
    live.change({"build_fix_suggestions": False})
    data = admin[0].get(_url(build)).get_json()["data"]
    assert data["fix"] is None and data["reason"] == "off"


def test_no_fix_when_the_code_is_gone(admin: Any, build: dict[str, Any]) -> None:
    import shutil

    shutil.rmtree(store.addons_dir(INSTANCE))
    data = admin[0].get(_url(build)).get_json()["data"]
    assert data["fix"] is None and data["reason"] == "code_gone"


def test_no_fix_for_a_build_that_did_not_fail(admin: Any, build: dict[str, Any]) -> None:
    builds._update(build["project"], "main", build["id"], status="success")
    data = admin[0].get(_url(build)).get_json()["data"]
    assert data["fix"] is None and data["reason"] == "not_failed"


def _client(app: Any, name: str, role: str) -> Any:
    from conftest import sign_in

    if accounts.get(name) is None:
        accounts.create(name, role, "amber-orchard-window-58")
    return sign_in(app, name, "amber-orchard-window-58")


def test_someone_who_cannot_see_the_project_gets_nothing(app: Any, build: dict[str, Any]) -> None:
    client, _ = _client(app, "fix-member", "member")
    assert client.get(_url(build)).status_code == 404


def test_the_pull_request_waits_for_the_setting(admin: Any, build: dict[str, Any]) -> None:
    client, headers = admin
    answer = client.post(_url(build) + "/pull-request", json={}, headers=headers)
    assert answer.status_code == 409 and build["fake"].writes() == []


def test_a_pull_request_is_opened_from_the_panels_own_branch(admin: Any, build: dict[str, Any]) -> None:
    live.change({"build_fix_pull_requests": True})
    client, headers = admin
    offered = client.get(_url(build)).get_json()["data"]
    assert offered["pull_requests"] == {"enabled": True, "allowed": True, "missing": []}
    answer = client.post(_url(build) + "/pull-request", json={}, headers=headers)
    assert answer.status_code == 201, answer.get_json()
    assert answer.get_json()["data"]["pull"] == {
        "number": 12, "url": "https://github.com/Acme/shop/pull/12", "branch": f"sudoo/fix-{build['id']}",
    }  # fmt: skip
    writes = build["fake"].writes()
    refs = [body for method, path, body in writes if path.endswith("/git/refs")]
    assert refs == [{"ref": f"refs/heads/sudoo/fix-{build['id']}", "sha": "d" * 40}]
    pulls = [body for method, path, body in writes if path.endswith("/pulls")]
    assert pulls[0]["head"] == f"sudoo/fix-{build['id']}" and pulls[0]["base"] == "main"
    tree = [body for method, path, body in writes if path.endswith("/git/trees")][0]
    assert tree["tree"] == [{"path": "requirements.txt", "mode": "100644", "type": "blob",
                             "content": "requests\nPyYAML\n"}]  # fmt: skip
    commit = [body for method, path, body in writes if path.endswith("/git/commits")][0]
    assert commit["parents"] == ["c" * 40]  # the branch's newest commit, never the build's
    assert not any("/git/refs/heads/main" in path for _, path, _ in writes)  # never the branch itself
    # remembered with the build, and in the activity log
    again = client.get(_url(build)).get_json()["data"]
    assert again["pull"]["number"] == 12
    assert audit.search({"event": "build fix pull request opened"})[0]


def test_an_open_pull_request_is_found_again(admin: Any, build: dict[str, Any]) -> None:
    live.change({"build_fix_pull_requests": True})
    build["fake"].pull_exists = True
    client, headers = admin
    answer = client.post(_url(build) + "/pull-request", json={}, headers=headers)
    assert answer.status_code == 201 and answer.get_json()["data"]["pull"]["number"] == 9


def test_without_write_access_the_patch_is_offered_instead(admin: Any, build: dict[str, Any]) -> None:
    live.change({"build_fix_pull_requests": True})
    build["fake"].permissions.update(contents="read", pull_requests="read")
    client, headers = admin
    offered = client.get(_url(build)).get_json()["data"]
    assert offered["pull_requests"] == {"enabled": True, "allowed": False, "missing": ["contents", "pull_requests"]}
    answer = client.post(_url(build) + "/pull-request", json={}, headers=headers)
    assert answer.status_code == 409 and "Contents" in answer.get_json()["detail"]
    assert build["fake"].writes() == []


def test_a_branch_that_moved_on_and_fixed_it_gets_no_pull_request(admin: Any, build: dict[str, Any]) -> None:
    live.change({"build_fix_pull_requests": True})
    build["fake"].files["requirements.txt"] = "requests\nPyYAML\n"
    client, headers = admin
    answer = client.post(_url(build) + "/pull-request", json={}, headers=headers)
    assert answer.status_code == 409 and "newest commit" in answer.get_json()["detail"]
    assert build["fake"].writes() == []


def test_a_viewer_cannot_open_one(app: Any, build: dict[str, Any]) -> None:
    live.change({"build_fix_pull_requests": True})
    client, headers = _client(app, "fix-viewer", "viewer")
    assert client.get(_url(build)).status_code == 200  # viewers read logs: they see the fix
    answer = client.post(_url(build) + "/pull-request", json={}, headers=headers)
    assert answer.status_code == 403 and build["fake"].writes() == []
