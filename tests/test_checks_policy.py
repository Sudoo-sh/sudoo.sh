"""Which code checks a build runs (checks/policy.py): the server's default set and lock, the project's own choices and
custom checks, the stage's choices, and who may change them. No Docker: only settings and project documents."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from sudoo import projects
from sudoo.checks import policy
from sudoo.config import settings


@pytest.fixture()
def project() -> Iterator[dict[str, Any]]:
    found = projects.create(repository="Acme/Checks", odoo_version="19.0", edition="community", origin="linked",
                            user="t")  # fmt: skip
    yield found
    projects.remove(found["id"])


def _ids(found: list[dict[str, Any]]) -> list[str]:
    return [c["id"] for c in found]


def test_the_default_set_runs_in_every_stage() -> None:
    for stage in ("development", "staging", "production"):
        assert _ids(policy.plan(None, stage)) == ["formatting", "lint", "module", "frontend", "tests", "security"]


def test_nothing_runs_when_checks_are_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "checks_enabled", False)
    assert policy.plan(None, "development") == []


def test_server_stages_and_default_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "checks_default", "lint,tests")
    monkeypatch.setattr(settings, "checks_stages", "staging,production")
    assert _ids(policy.plan(None, "development")) == []
    assert _ids(policy.plan(None, "staging")) == ["lint", "tests"]


def test_server_custom_checks_join_the_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        settings, "checks_custom", '[{"name": "Upgrade notes", "command": "python3 -m t", "minutes": 99}]'
    )
    found = policy.plan(None, "development")
    assert found[-1] == {"id": "custom:upgrade-notes", "name": "Upgrade notes", "kind": "custom",
                         "command": ["python3", "-m", "t"], "minutes": 10}  # fmt: skip
    assert found[0] == {"id": "formatting", "name": "formatting", "kind": "builtin", "command": [], "minutes": 10}


def test_a_project_switches_checks_and_its_stages_switch_them_again(project: dict[str, Any]) -> None:
    policy.change(project["id"], {"own": {"tests": "off", "repository": "on"},
                                  "stages": {"staging": {"tests": "on"}, "production": {"lint": "off"}}}, "ana")  # fmt: skip
    found = projects.get(project["id"]) or {}
    assert "tests" not in _ids(policy.plan(found, "development"))
    assert "tests" in _ids(policy.plan(found, "staging"))
    assert "repository" in _ids(policy.plan(found, "development"))
    assert "lint" not in _ids(policy.plan(found, "production"))
    view = policy.view(found)
    tests = next(c for c in view["checks"] if c["id"] == "tests")
    assert tests["own"] == "off" and tests["server"] == "on"
    assert tests["stages"]["staging"] == {"value": "on", "source": "stage", "own": "on", "locked_by": None}
    assert tests["stages"]["development"] == {"value": "off", "source": "project", "own": None, "locked_by": None}
    assert view["changed_by"] == "ana"
    # null inherits again
    policy.change(project["id"], {"own": {"tests": None}, "stages": {"staging": {"tests": None}}}, "ana")
    assert "tests" in _ids(policy.plan(projects.get(project["id"]), "development"))


def test_a_server_lock_keeps_a_check_on(project: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "checks_locked", "security")
    with pytest.raises(policy.Refused, match="security"):
        policy.change(project["id"], {"own": {"security": "off"}}, "ana")
    with pytest.raises(policy.Refused, match="security"):
        policy.change(project["id"], {"stages": {"production": {"security": "off"}}}, "ana")
    # a value saved before the lock does not apply
    monkeypatch.setattr(settings, "checks_locked", "")
    policy.change(project["id"], {"own": {"security": "off"}}, "ana")
    monkeypatch.setattr(settings, "checks_locked", "security")
    found = projects.get(project["id"]) or {}
    assert "security" in _ids(policy.plan(found, "development"))
    security = next(c for c in policy.view(found)["checks"] if c["id"] == "security")
    assert security["locked"] is True and security["stages"]["development"]["locked_by"] == "server"


def test_project_custom_checks(project: dict[str, Any]) -> None:
    policy.change(project["id"], {"custom": [{"name": "Our rules", "command": "sh -c 'exit 0'", "minutes": 2}]}, "ana")
    found = projects.get(project["id"]) or {}
    custom = policy.plan(found, "staging")[-1]
    assert custom["id"] == "project:our-rules" and custom["command"] == ["sh", "-c", "exit 0"]
    policy.change(project["id"], {"stages": {"staging": {"project:our-rules": "off"}}}, "ana")
    assert "project:our-rules" not in _ids(policy.plan(projects.get(project["id"]), "staging"))
    view = policy.view(projects.get(project["id"]) or {})
    assert view["custom"] == [{"name": "Our rules", "command": "sh -c 'exit 0'", "minutes": 2}]


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"nope": 1},
        {"own": []},
        {"own": {"unknown": "on"}},
        {"own": {"tests": "maybe"}},
        {"stages": {"testing": {"tests": "on"}}},
        {"stages": {"staging": []}},
        {"custom": "x"},
        {"custom": [{"name": "x"}]},
    ],
)
def test_bad_changes_are_refused(project: dict[str, Any], body: dict[str, Any]) -> None:
    with pytest.raises(policy.Refused):
        policy.change(project["id"], body, "ana")


def test_who_may_change_the_checks(project: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    rights: dict[str, set[str]] = {"admin": {"projects.access", "projects.manage"}, "maint": {"projects.manage"}}
    monkeypatch.setattr(policy.access, "allowed", lambda user, right, *a, **k: right in rights.get(user["name"], set()))
    assert policy.may_change({"name": "admin"}, project)
    assert not policy.may_change({"name": "maint"}, project)
    assert not policy.may_change({"name": "dev"}, project)
    monkeypatch.setattr(settings, "checks_for_maintainers", True)
    assert policy.may_change({"name": "maint"}, project)
