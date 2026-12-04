"""Connecting a repository to a plain project (projects/connect.py, POST /projects/<id>/connect-repository): the
project becomes a project of the repository in one write, its instances keep their stored settings, a repository
another project has is refused by that project's name, a Workspace's project and a project with a repository are
never converted. The engine and GitHub are stubs."""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from typing import Any

import pytest
from flask import Flask

from sales_support import project, wipe
from sudoo import projects
from sudoo.core import audit
from sudoo.instances import store
from sudoo.repos import github


def _clear() -> None:
    """Also the instances these tests write (no GATEWAY_PORT): left behind, later files list them and fail."""
    wipe()
    for name in ("demo-abc", "demo-plain1"):
        shutil.rmtree(store.folder(name), ignore_errors=True)
    for found in projects.all_projects():
        projects.change(str(found["id"]), lambda p: None)


@pytest.fixture(autouse=True)
def clean(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    _clear()
    monkeypatch.setattr(github, "heads", lambda address: ({"main": "a" * 40, "dev": "b" * 40}, "main", None))
    yield
    _clear()


def _plain(name: str = "Demo Odoo") -> str:
    return str(projects.create_plain(name=name, odoo_version="19.0", user="admin1", origin="demo")["id"])


def _connect(client: Any, headers: dict[str, str], project_id: str, repository: str) -> Any:
    return client.post(
        f"/api/v1/projects/{project_id}/connect-repository", json={"repository": repository}, headers=headers
    )


def test_a_plain_project_becomes_the_project_of_the_repository(app: Flask, admin: Any) -> None:
    client, headers = admin
    pid = _plain()
    answer = _connect(client, headers, pid, "https://github.com/Acme/Shop")
    assert answer.status_code == 200, answer.get_json()
    data = answer.get_json()["data"]
    assert data["default_branch"] == "main" and data["branches_found"] == ["dev", "main"]
    found = projects.get(pid) or {}
    assert found["repository"] == "Acme/Shop" and found["repository_id"] == "acme/shop"
    assert not projects.is_plain(found) and found["name"] == "Demo Odoo" and found["origin"] == "demo"
    assert projects.by_repository("ACME/shop") is not None
    assert audit.search({"event": "repository connected"})[0]


def test_its_instances_keep_their_stored_settings(app: Flask, admin: Any) -> None:
    client, headers = admin
    pid = _plain()
    store.folder("demo-abc").mkdir(parents=True, exist_ok=True)
    store.write_env("demo-abc", {"PROJECT": pid, "ODOO_VERSION": "19.0", "EDITION": "community"})
    before = store.read_env("demo-abc")
    assert _connect(client, headers, pid, "Acme/Shop").status_code == 200
    assert store.read_env("demo-abc") == before


def test_a_repository_another_project_has_is_refused_by_name(app: Flask, admin: Any) -> None:
    client, headers = admin
    other = project("Acme/Shop")
    pid = _plain()
    answer = _connect(client, headers, pid, "acme/SHOP")
    assert answer.status_code == 409 and (projects.get(other) or {})["name"] in answer.get_json()["detail"]
    assert projects.is_plain(projects.get(pid) or {})


def test_a_project_with_a_repository_and_a_workspace_are_not_converted(app: Flask, admin: Any) -> None:
    client, headers = admin
    has = project("Acme/Retail")
    assert _connect(client, headers, has, "Acme/Other").status_code == 409
    assert (projects.get(has) or {})["repository"] == "Acme/Retail"
    workspace, _ = projects.create_workspace(
        workspace_id="ws1", name="WS", product="p", repository="", branch="main", odoo_version="19.0", user="admin1"
    )
    answer = _connect(client, headers, str(workspace["id"]), "Acme/Other")
    assert answer.status_code == 409 and projects.is_workspace(projects.get(str(workspace["id"])) or {})


def test_a_bad_address_an_unreachable_repository_and_a_missing_right_are_refused(
    app: Flask, admin: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, headers = admin
    pid = _plain()
    assert _connect(client, headers, pid, "not a repository").status_code == 400
    monkeypatch.setattr(github, "heads", lambda address: ({}, None, "GitHub cannot read Acme/Shop."))
    assert _connect(client, headers, pid, "Acme/Shop").status_code == 400
    assert projects.is_plain(projects.get(pid) or {})
    assert client.post(f"/api/v1/projects/{pid}/connect-repository", json={"repository": "Acme/Shop"}).status_code in (
        400,
        401,
        403,
    )


def _plain_instance(pid: str, name: str = "demo-plain1") -> str:
    """An instance of plain Odoo in the project, as the panel stores it (SOURCE=plain, no branch, no repository)."""
    (store.folder(name) / "addons").mkdir(parents=True, exist_ok=True)  # no git repository in it
    (store.folder(name) / "docker-compose.yml").write_text("services: {}\n")
    store.write_env(
        name,
        {
            "PROJECT": pid,
            "SOURCE": "plain",
            "DB_NAME": "demo_plain1",
            "ODOO_VERSION": "19.0",
            "EDITION": "community",
            "STAGE": "development",
        },
    )
    return name


def test_a_plain_instance_of_a_connected_project_stays_plain(
    app: Flask, admin: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """After Connect a repository an instance that ran plain Odoo is still listed, is left alone by the branch
    automation, the commit statuses and the build history, and is never cloned or updated from the repository."""
    import time

    from sudoo.core.jobs import Job, JobError
    from sudoo.projects import automation, branches, builds, commit_status

    client, headers = admin
    pid = _plain()
    name = _plain_instance(pid)
    assert _connect(client, headers, pid, "Acme/Shop").status_code == 200
    found = projects.get(pid) or {}
    # 1. still listed on the project's page (it has no branch: it is shown apart, not lost)
    page = client.get(f"/api/v1/projects/{pid}").get_json()["data"]
    assert name in page["plain_instances"] and all(name not in b["instances"] for b in page["branches_list"])
    listed, _ = branches.listing(found)
    assert [b["name"] for b in listed] == ["main", "dev"] and branches.plain_instances(found) == [name]
    # 2. the branch automation does not take it: not as a branch's instance, not for a push, not on a new build
    assert projects.branch_of(name) == "" and automation.update_for(name) is None
    assert automation.skips_update(name) is False
    posted: list[Any] = []
    monkeypatch.setattr(commit_status, "started", lambda *a, **k: posted.append(a))
    monkeypatch.setattr(commit_status, "finished", lambda *a, **k: posted.append(a))
    # 3. no build history entry and no commit status for a job of it
    job = Job(name, "Restart", "update", "t")
    job.details = {"build": "manual"}
    builds.job_started(job)
    job.status, job.finished = "success", time.time()
    builds.job_ended(job)
    restore = Job(name, "Restore", "restore", "t")  # a restore of it records nothing under a branch either
    builds.job_started(restore)
    restore.status, restore.finished = "success", time.time()
    builds.job_ended(restore)
    assert posted == [] and builds.histories(pid) == {} and builds.latest_builds(pid) == {}
    # 4. it is still plain: an update needs a repository it does not have, so nothing is cloned or fetched
    env = store.read_env(name)
    assert store.plain(env) and env["SOURCE"] == "plain" and "GIT_BRANCH" not in env and "GIT_REPO" not in env
    with pytest.raises(JobError):
        from sudoo.instances import operations

        operations.update_code(Job(name, "Get latest code", "update", "t"), name)
    answer = client.post(f"/api/v1/instances/{name}/actions/update", headers=headers)
    assert answer.status_code == 409 and "plain" in answer.get_json()["detail"].lower()


def test_the_repository_must_have_a_branch_for_the_projects_odoo_version(
    app: Flask, admin: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Branches named after other Odoo versions only (17.0, 18.0) refuse the project's 19.0, saying so; a branch for
    19.0 among them, or no version-named branch at all, is allowed."""
    client, headers = admin
    pid = _plain()
    sha = "c" * 40
    monkeypatch.setattr(github, "heads", lambda address: ({"17.0": sha, "18.0": sha, "main": sha}, "17.0", None))
    refused = _connect(client, headers, pid, "Acme/Shop")
    detail = refused.get_json()["detail"]
    assert refused.status_code == 409 and "Odoo 19.0" in detail and "17.0, 18.0" in detail
    assert projects.is_plain(projects.get(pid) or {})  # nothing changed
    monkeypatch.setattr(github, "heads", lambda address: ({"17.0": sha, "19.0": sha}, "19.0", None))
    assert _connect(client, headers, pid, "Acme/Shop").status_code == 200
    other = _plain("Demo Two")
    monkeypatch.setattr(github, "heads", lambda address: ({"main": sha, "feature-x": sha}, "main", None))
    assert _connect(client, headers, other, "Acme/Two").status_code == 200
