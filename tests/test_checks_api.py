"""The code checks in the API (web/v1/checks.py): a project's Checks card, who may change it, the audit log, and the
results of a build's checks (output only for those who may read the branch's logs). No Docker runs."""

from __future__ import annotations

import time
from collections.abc import Iterator
from typing import Any

import pytest
from flask.testing import FlaskClient

from sudoo import projects
from sudoo.checks import results
from sudoo.config import settings
from sudoo.core import audit
from sudoo.projects import access, builds
from sudoo.storage import storage

Client = tuple[FlaskClient, dict[str, str]]


@pytest.fixture
def project() -> Iterator[dict[str, Any]]:
    made = projects.create(repository=f"Acme/checks-{time.time_ns()}", odoo_version="19.0", edition="community",
                           origin="linked", user="admin1")  # fmt: skip
    made = projects.change(made["id"], lambda p: {**p, "branches": {"dev": {"stage": "development"}}}) or made
    yield made
    for key in list(storage().all(results.COLLECTION)):
        storage().delete(results.COLLECTION, key)
    builds.forget_project(made["id"])
    projects.remove(made["id"])


def _path(project: dict[str, Any]) -> str:
    return f"/api/v1/projects/{project['id']}/checks"


def test_the_checks_card_reads_what_applies(admin: Client, project: dict[str, Any]) -> None:
    session, _ = admin
    answer = session.get(_path(project))
    assert answer.status_code == 200, answer.get_json()
    data = answer.get_json()["data"]
    assert data["can_change"] is True and data["enabled"] is True
    assert [c["id"] for c in data["checks"]][:7] == ["formatting", "lint", "module", "frontend", "tests", "security",
                                                     "repository"]  # fmt: skip
    assert data["checks"][0]["stages"]["production"]["value"] == "on"
    assert data["level"] == "warning"  # this version only reports
    assert data["server"]["locked"] == [] and data["server"]["for_maintainers"] is False


def test_admins_change_the_checks_and_it_is_audited(admin: Client, project: dict[str, Any]) -> None:
    session, headers = admin
    body = {"own": {"tests": "off"}, "stages": {"staging": {"tests": "on"}},
            "custom": [{"name": "Our rules", "command": "true", "minutes": 1}]}  # fmt: skip
    answer = session.put(_path(project), json=body, headers=headers)
    assert answer.status_code == 200, answer.get_json()
    tests = next(c for c in answer.get_json()["data"]["checks"] if c["id"] == "tests")
    assert tests["own"] == "off" and tests["stages"]["staging"]["value"] == "on"
    entry = audit.latest(1)[0]
    assert entry["event"] == "code checks changed" and entry["user"] == "admin1"
    assert "own.tests=off" in entry["detail"] and "custom" in entry["detail"]


def test_bad_or_locked_changes_are_refused(
    admin: Client, project: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    session, headers = admin
    assert session.put(_path(project), json={"own": {"nope": "on"}}, headers=headers).status_code == 400
    monkeypatch.setattr(settings, "checks_locked", "security")
    answer = session.put(_path(project), json={"own": {"security": "off"}}, headers=headers)
    assert answer.status_code == 400 and "CHECKS_LOCKED" in answer.get_json()["detail"]


def test_who_may_change_follows_the_project_role(
    operator: Client, project: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    session, headers = operator
    data = session.get(_path(project)).get_json()["data"]
    assert data["can_change"] is False
    answer = session.put(_path(project), json={"own": {"tests": "off"}}, headers=headers)
    assert answer.status_code == 403
    assert audit.latest(1)[0]["event"].startswith("refused")


def test_a_builds_checks_with_their_output_for_those_who_read_logs(
    admin: Client, project: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    session, _ = admin
    entry = builds.add_entry({"type": "build", "project": project["id"], "branch": "dev", "instance": "ck-x",
                              "status": "success", "trigger": "push", "job": "j1"})  # fmt: skip
    results.start(entry["id"], {"project": project["id"], "branch": "dev", "instance": "ck-x",
                                "stage": "development"}, [{"id": "lint", "name": "lint", "kind": "builtin"}])  # fmt: skip
    results.record(entry["id"], "lint", status="warning", seconds=3.2, summary="ruff: Found 2 errors.",
                   output="x.py:1:1: F401\n", cut=False)  # fmt: skip
    results.finish(entry["id"])
    url = f"/api/v1/projects/{project['id']}/builds/{entry['id']}/checks"
    data = session.get(url).get_json()["data"]
    assert data["status"] == "done" and data["summary"]["status"] == "warning"
    assert data["results"][0] == {"id": "lint", "name": "lint", "kind": "builtin", "status": "warning",
                                  "seconds": 3.2, "summary": "ruff: Found 2 errors.", "output": "x.py:1:1: F401\n",
                                  "cut": False}  # fmt: skip
    history = session.get(f"/api/v1/projects/{project['id']}/branches/dev/history").get_json()["data"]
    assert history[0]["checks"]["status"] == "warning" and history[0]["links"]["checks"].endswith("/checks")
    real = access.allowed
    monkeypatch.setattr(access, "allowed", lambda user, right, *a, **k: right != "instances.logs" and real(user, right,
                                                                                                          *a, **k))  # fmt: skip
    hidden = session.get(url).get_json()["data"]
    assert hidden["results"][0]["output"] == "" and hidden["results"][0]["summary"] == "ruff: Found 2 errors."
    assert session.get(f"/api/v1/projects/{project['id']}/builds/nope/checks").status_code == 404
    other = builds.add_entry({"type": "build", "project": project["id"], "branch": "dev", "instance": "ck-x",
                              "status": "success", "trigger": "push", "job": "j2"})  # fmt: skip
    none = session.get(f"/api/v1/projects/{project['id']}/builds/{other['id']}/checks").get_json()["data"]
    assert none == {"build": other["id"], "status": "none", "summary": None, "results": []}


def test_the_branch_list_carries_the_latest_checks(admin: Client, project: dict[str, Any], monkeypatch: Any) -> None:
    session, _ = admin
    entry = builds.add_entry({"type": "build", "project": project["id"], "branch": "dev", "instance": "ck-x",
                              "status": "success", "trigger": "push", "job": "j1"})  # fmt: skip
    builds.set_checks(project["id"], "dev", entry["id"], {"status": "pass", "total": 3, "passed": 3, "warnings": 0,
                                                          "not_run": 0, "unavailable": 0})  # fmt: skip
    from sudoo.projects import branches

    monkeypatch.setattr(branches, "heads", lambda project, refresh=False: ({"dev": "a" * 40}, "dev", None))
    data = session.get(f"/api/v1/projects/{project['id']}").get_json()["data"]
    dev = next(b for b in data["branches_list"] if b["name"] == "dev")
    assert dev["checks"]["status"] == "pass"
