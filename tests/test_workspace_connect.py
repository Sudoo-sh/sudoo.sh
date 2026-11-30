# ruff: noqa: F811
"""A Workspace's instances and the jobs that give an instance a GitHub repository. Synthetic fixtures only: local git
folders, no Docker, no network, no GitHub."""

from __future__ import annotations

import subprocess
from typing import Any

import pytest

from sudoo import projects
from sudoo.core import jobs
from sudoo.instances import operations, store
from test_plain import CODED, PLAIN, Client, instances, started  # noqa: F401

PRODUCT = "Acme/crm-plus"


def _workspace_project() -> str:
    found, _ = projects.create_workspace(
        workspace_id="ws-conn-1", name="Acme", product="crm-plus", repository=PRODUCT, branch="main",
        odoo_version="18.0", user="admin1",
    )  # fmt: skip
    return str(found["id"])


def _source(tmp_path: Any) -> Any:
    source = tmp_path / "product"
    (source / "crm_plus").mkdir(parents=True)
    (source / "crm_plus" / "__manifest__.py").write_text("{'name': 'CRM plus'}\n")
    for cmd in (
        ["init", "-q", "-b", "main"],
        ["add", "."],
        ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"],
    ):
        subprocess.run(["git", "-C", str(source), *cmd], check=True)
    return source


def _fake_run(monkeypatch: pytest.MonkeyPatch) -> None:
    def run(self: jobs.Job, cmd: list[str], **kwargs: Any) -> None:
        assert cmd[0] == "git", cmd
        subprocess.run(cmd, check=True)

    monkeypatch.setattr(jobs.Job, "run", run)
    monkeypatch.setattr(operations, "_apply_code_change", lambda job, name: None)


def test_connecting_a_repository_does_not_move_a_workspace_instance_out_of_its_workspace(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    pid = _workspace_project()
    store.change_env(PLAIN, lambda env: {**env, "PROJECT": pid})
    _fake_run(monkeypatch)
    from sudoo.repos import github

    monkeypatch.setattr(github, "repo_name", lambda repo: PRODUCT)  # the synthetic source stands for the Product
    job = jobs.Job(PLAIN, "Connect a repository", "update", "admin1")
    with pytest.raises(jobs.JobError, match="Workspace"):
        operations.connect_repository(job, PLAIN, str(_source(tmp_path)), "main")
    assert store.read_env(PLAIN)["PROJECT"] == pid  # still the Workspace's
    assert projects.by_repository(PRODUCT) is None  # no project made for the Product's repository
    assert [e.name for e in store.addons_dir(PLAIN).iterdir() if e.name != ".git"] == []  # nothing copied in


def test_the_route_refuses_a_workspace_instance_before_any_job_starts(admin: Client, started: list[Any]) -> None:
    pid = _workspace_project()
    store.change_env(PLAIN, lambda env: {**env, "PROJECT": pid})
    client, headers = admin
    body = {"repo": f"https://github.com/{PRODUCT}", "branch": "main"}
    refused = client.post(f"/api/v1/instances/{PLAIN}/actions/connect-repository", json=body, headers=headers)
    assert refused.status_code == 409 and "Workspace" in refused.get_json()["detail"], refused.get_json()
    assert started == []
