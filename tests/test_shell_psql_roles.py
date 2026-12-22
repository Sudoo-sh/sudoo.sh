"""Who may open psql: SHELL_PSQL_ROLES in staging and development, SHELL_PSQL_PRODUCTION_ROLES in production, never more
people than SHELL_ROLES and SHELL_PRODUCTION let in, never viewers, with the second factor of every shell. In
instances outside projects, projects with the earlier access model, and projects with project roles."""

from __future__ import annotations

import shutil
import time
from collections.abc import Iterator
from typing import Any

import pytest
from flask import Flask

from sudoo import accounts, projects, roles
from sudoo.config import Settings, live, settings
from sudoo.instances import store
from sudoo.projects import access
from sudoo.webshell import policy
from test_shell import DEV, PROD, _instance

PSQL = "instances.database_shell"
CHOICES = ("admins", "maintainers", "developers")
LETS = {"admins": (), "maintainers": ("maintainer",), "developers": ("maintainer", "developer")}
STAGING = "shellstaging"
STAGE_OF = {DEV: "development", STAGING: "staging", PROD: "production"}


@pytest.fixture(autouse=True)
def instances(app: Flask, passwords: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(settings, "closed_projects_shut", False)
    for name, stage in STAGE_OF.items():
        _instance(name, stage)
    live.change({"shell_requires_2fa": False})
    before = set(accounts.all_users())
    yield
    for name in set(accounts.all_users()) - before:
        accounts.delete(name)
    for name in STAGE_OF:
        shutil.rmtree(store.folder(name), ignore_errors=True)
    live.change(dict.fromkeys(live.overrides()))
    access.forget_restrictions()


def _person(role: str) -> dict[str, str]:
    name = f"q{time.time_ns() % 10**10}"
    accounts.create(name, role, "orchid-pebble-summit-73", must_change=False, email=f"{name}@example.com")
    return {"name": name, "role": role}


def _opens(user: dict[str, str], name: str) -> bool:
    try:
        policy.plan(user, name, "psql", confirmed=True)
    except policy.Refused as refused:
        assert refused.status == 403, refused
        return False
    return True


def test_the_defaults_are_administrators_only() -> None:
    assert Settings.model_fields["shell_psql_roles"].default == "admins"
    assert Settings.model_fields["shell_psql_production_roles"].default == "admins"
    live.change({"shell_roles": "developers", "shell_production": "allowed"})  # the widest shells: psql stays
    for role in ("super_admin", "admin"):
        assert all(_opens(_person(role), name) for name in STAGE_OF)
    for role in ("maintainer", "developer", "viewer", "member"):
        assert not any(_opens(_person(role), name) for name in STAGE_OF)


@pytest.mark.parametrize("role", ["maintainer", "developer", "viewer", "member"])
def test_psql_needs_every_setting_to_let_the_role_in(role: str) -> None:
    user = _person(role)
    for shells in CHOICES:
        for psql in CHOICES:
            for production in CHOICES:
                live.change({"shell_roles": shells, "shell_psql_roles": psql, "shell_production": "allowed",
                             "shell_psql_production_roles": production})  # fmt: skip
                elsewhere = role in LETS[shells] and role in LETS[psql]
                chosen = f"{shells} {psql} {production}"
                assert (PSQL in roles.permissions(role)) is elsewhere, chosen
                assert _opens(user, DEV) is elsewhere and _opens(user, STAGING) is elsewhere, chosen
                assert _opens(user, PROD) is (elsewhere and role in LETS[production]), chosen


def test_production_keeps_the_rule_of_every_shell() -> None:
    live.change(dict.fromkeys(("shell_roles", "shell_psql_roles", "shell_psql_production_roles"), "developers"))
    developer, admin, super_admin = _person("developer"), _person("admin"), _person("super_admin")
    assert _opens(developer, DEV)
    assert not _opens(developer, PROD) and not _opens(admin, PROD)  # SHELL_PRODUCTION: super admins only
    assert _opens(super_admin, PROD)
    live.change({"shell_production": "off"})
    assert not _opens(super_admin, PROD)
    live.change({"shell_production": "allowed"})
    with pytest.raises(policy.Refused) as refused:
        policy.plan(developer, PROD, "psql")
    assert refused.value.code == "confirm-production"  # and it is still confirmed each time
    live.change({"shell_psql_production_roles": "admins"})
    with pytest.raises(policy.Refused) as refused:
        policy.plan(developer, PROD, "psql", confirmed=True)
    assert refused.value.code == "production-psql"
    assert policy.plan(developer, PROD, "shell", confirmed=True).production  # the terminal has its own settings


def test_switching_shells_off_closes_psql_too() -> None:
    live.change({"shell_roles": "developers", "shell_psql_roles": "developers", "shell_enabled": False})
    assert PSQL not in roles.permissions("developer") | roles.permissions("super_admin")
    assert not _opens(_person("developer"), DEV)


BRANCH = {"production": "main", "staging": "staging", "development": "dev"}


def _project(model: str, user: dict[str, str], level: str) -> dict[str, Any]:
    made = projects.create(repository=f"Acme/psql-{time.time_ns()}", odoo_version="18.0", edition="community",
                           origin="linked", user="admin1")  # fmt: skip
    grants = [{"type": "user", "id": user["name"], "level": level}]
    projects.change(made["id"], lambda p: {
        **p, "access": {**p["access"], "model": model, "mode": "restricted", "grants": grants},
        "branches": {branch: {"stage": stage} for stage, branch in BRANCH.items()}})  # fmt: skip
    access.forget_restrictions()
    for name, stage in STAGE_OF.items():
        store.update_env(name, PROJECT=made["id"], GIT_BRANCH=BRANCH[stage])
    return projects.get(made["id"]) or made


@pytest.mark.parametrize(
    ("level", "opened"),
    [  # with every setting at "developers", the role matrix of the project still decides within them
        ("view", set()),
        ("tester", set()),
        ("developer", {"development"}),
        ("maintainer", {"development", "staging"}),
        ("admin", {"development", "staging", "production"}),
    ],
)
def test_a_projects_role_matrix_only_narrows_psql(level: str, opened: set[str]) -> None:
    user = _person("member")
    project = _project("project_roles", user, level)
    everyone = dict.fromkeys(("shell_roles", "shell_psql_roles", "shell_psql_production_roles"), "developers")
    live.change({**everyone, "shell_production": "allowed"})
    try:
        for name, stage in STAGE_OF.items():
            assert access.allowed(user, PSQL, project, BRANCH[stage]) is (stage in opened), stage
            if level != "tester" or stage != "production":  # (a tester does not see production: 404)
                assert _opens(user, name) is (stage in opened), stage
        live.change({"shell_psql_production_roles": "admins"})
        assert not access.allowed(user, PSQL, project, "main") and access.allowed(
            user, "instances.shell", project, "main") is (level == "admin")  # fmt: skip
        live.change({"shell_psql_roles": "admins", "shell_psql_production_roles": "developers"})
        assert not any(access.allowed(user, PSQL, project, branch) for branch in BRANCH.values())
        live.change({"shell_psql_roles": "developers", "shell_roles": "admins"})
        assert not any(access.allowed(user, PSQL, project, branch) for branch in BRANCH.values())
    finally:
        projects.remove(project["id"])


@pytest.mark.parametrize("role", ["maintainer", "developer", "viewer"])
def test_a_project_with_the_earlier_access_model_follows_the_panel_role(role: str) -> None:
    user = _person(role)
    project = _project("legacy", user, "maintainer")
    live.change({"shell_roles": "developers", "shell_psql_roles": "developers", "shell_production": "allowed"})
    try:
        for name, stage in STAGE_OF.items():
            expected = role != "viewer" and stage != "production"
            assert access.allowed(user, PSQL, project, BRANCH[stage]) is expected, stage
            assert _opens(user, name) is expected, stage
        live.change({"shell_psql_production_roles": "maintainers"})
        assert access.allowed(user, PSQL, project, "main") is (role == "maintainer")
        assert _opens(user, PROD) is (role == "maintainer")
    finally:
        projects.remove(project["id"])


def test_by_default_no_account_or_token_counts_as_seeing_more_in_staging_than_in_production() -> None:
    """copy_reveals stops an automatic staging rebuild when somebody could open more there: the psql settings at their
    defaults must not cause that, for a token whose owner is gone either."""
    token = {"name": "api:orphan", "role": "admin", "token_id": "t1", "owner": "nobody-now"}
    project = _project("legacy", _person("maintainer"), "maintainer")
    try:
        for user in (token, _person("admin"), _person("maintainer"), _person("developer")):
            staging, production = (access.permissions(user, project, branch) for branch in ("staging", "main"))
            assert (PSQL in staging) is (PSQL in production), user
    finally:
        projects.remove(project["id"])


def test_a_developer_let_in_still_needs_a_second_factor(app: Flask) -> None:
    from conftest import sign_in

    user = _person("developer")
    live.change({"shell_roles": "developers", "shell_psql_roles": "developers", "shell_requires_2fa": None})
    client, headers = sign_in(app, user["name"], "orchid-pebble-summit-73")
    path = f"/api/v1/instances/{DEV}/shell/tickets"
    refused = client.post(path, json={"target": "psql"}, headers=headers)
    assert refused.status_code == 403 and refused.get_json()["code"] == "second_factor_required"
    live.change({"shell_requires_2fa": False})
    assert client.post(path, json={"target": "psql"}, headers=headers).status_code == 201
