"""Open Odoo (instances/open_odoo.py, web/v1/connect.py, web/v1/open_odoo.py): it signs in as the default Odoo user
through the one-time Connect as link; the default user and the production confirmation on three levels; no extra
confirmation in development and staging; production per value; who may change what; the audit log. Docker is never
run: the Odoo users are a fixed list."""

from __future__ import annotations

import shutil
import time
from collections.abc import Iterator
from typing import Any

import pytest
from flask.testing import FlaskClient
from tests.credential_helpers import grant_fresh, stamped, unconfirmed

from conftest import sign_in
from sudoo import accounts, exposure, projects
from sudoo.auth import passkeys
from sudoo.config import live
from sudoo.core import audit
from sudoo.core.state import STATE
from sudoo.instances import connect_as, open_odoo, store
from sudoo.projects import access

Client = tuple[FlaskClient, dict[str, str]]
USERS = [{"id": 2, "login": "admin", "name": "Mitchell Admin"}, {"id": 7, "login": "sam@example.com", "name": "Sam"}]
NAMES = {"oo-dev": ("development", "dev"), "oo-stage": ("staging", "qa"), "oo-prod": ("production", "main")}
PASSWORD = "harbour-violet-candle-58"


def _instance(name: str, stage: str, branch: str, project_id: str) -> None:
    folder = store.folder(name)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "docker-compose.yml").write_text("services: {}\n")
    store.write_env(
        name,
        {
            "ODOO_VERSION": "18.0",
            "DB_NAME": name.replace("-", "_"),
            "STAGE": stage,
            "CREATED_AT": int(time.time()),
            "ODOO_PORT": "18998",
            "PROJECT": project_id,
            "GIT_BRANCH": branch,
        },
    )


@pytest.fixture
def project(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, Any]]:
    monkeypatch.setattr(connect_as, "odoo_users", lambda name, now=None: [dict(u) for u in USERS])
    monkeypatch.setattr(exposure, "address", lambda name: f"https://{name}.example.com")
    made = projects.create(repository=f"Acme/open-{time.time_ns()}", odoo_version="18.0", edition="community",
                           origin="linked", user="admin1")  # fmt: skip
    made = projects.change(made["id"], lambda p: {**p, "branches": {"main": {"stage": "production"},
                                                                    "qa": {"stage": "staging"},
                                                                    "dev": {"stage": "development"}}}) or made  # fmt: skip
    for name, (stage, branch) in NAMES.items():
        _instance(name, stage, branch, made["id"])
    access.forget_restrictions()
    yield made
    connect_as._GRANTS.clear()
    for name in NAMES:
        shutil.rmtree(store.folder(name), ignore_errors=True)
        STATE.remove(name)
    projects.remove(made["id"])
    live.change(dict.fromkeys(live.overrides()))
    access.forget_restrictions()


def _open(client: Client, name: str, **body: Any) -> Any:
    session, headers = client
    return session.post(f"/api/v1/instances/{name}/connect", json={"default": True, **body}, headers=headers)


def _passkey_stamp(client: FlaskClient, name: str) -> None:
    grant_fresh(client, name)
    with client.session_transaction() as held:
        held["step_up"] = {**held["step_up"], "method": "passkey"}


# ---------------------------------------------------------------- the default user


def test_open_odoo_signs_in_as_admin_by_default(admin: Client, project: dict[str, Any]) -> None:
    unconfirmed(admin[0])
    answer = _open(admin, "oo-dev")
    assert answer.status_code == 201, answer.get_json()
    data = answer.get_json()["data"]
    assert data["login"] == "admin" and "/__sudoo/connect?token=" in data["url"]
    grant = connect_as.redeem("oo-dev", data["url"].split("token=", 1)[1])
    assert grant is not None and grant.uid == 2 and grant.user == "admin1"  # the same one-time link as Connect as
    entry = audit.latest(1, instance="oo-dev")[0]
    assert entry["event"] == "connect as link given" and entry["user"] == "admin1"
    assert entry["detail"].startswith("admin (id 2)") and "Open Odoo" in entry["detail"]


def test_project_and_branch_choose_another_default_user(admin: Client, project: dict[str, Any]) -> None:
    unconfirmed(admin[0])
    open_odoo.change_project(project["id"], {"default_user": "sam@example.com"}, "t")
    assert _open(admin, "oo-dev").get_json()["data"]["login"] == "sam@example.com"
    open_odoo.change_branch(project["id"], "dev", {"default_user": "ADMIN"}, "t")  # a login in another case
    assert _open(admin, "oo-dev").get_json()["data"]["login"] == "admin"
    open_odoo.change_branch(project["id"], "dev", {"default_user": None}, "t")  # inherit again
    assert _open(admin, "oo-dev").get_json()["data"]["login"] == "sam@example.com"
    found = open_odoo.for_instance("oo-dev")
    assert (found["default_user"], found["default_user_source"]) == ("sam@example.com", "project")


def test_the_server_setting_is_the_default(admin: Client, project: dict[str, Any]) -> None:
    unconfirmed(admin[0])
    live.change({"open_odoo_default_user": "sam@example.com"})
    assert _open(admin, "oo-dev").get_json()["data"]["login"] == "sam@example.com"
    read = admin[0].get("/api/v1/instances/oo-dev/open-odoo").get_json()["data"]
    assert read["default_user"] == "sam@example.com" and read["default_user_source"] == "server"


def test_a_missing_default_user_falls_back_to_choosing(admin: Client, project: dict[str, Any]) -> None:
    unconfirmed(admin[0])
    open_odoo.change_project(project["id"], {"default_user": "nobody"}, "t")
    answer = _open(admin, "oo-dev")
    assert answer.status_code == 409
    body = answer.get_json()
    assert body["code"] == "default_user_missing" and body["login"] == "nobody" and "Choose" in body["detail"]
    assert not connect_as._GRANTS.items()
    entry = audit.latest(1, instance="oo-dev")[0]
    assert entry["ok"] is False and entry["detail"] == "nobody"


# ---------------------------------------------------------------- the confirmation


@pytest.mark.parametrize("name", ["oo-dev", "oo-stage"])
def test_no_confirmation_in_development_and_staging(admin: Client, project: dict[str, Any], name: str) -> None:
    unconfirmed(admin[0])
    assert _open(admin, name).status_code == 201


@pytest.mark.parametrize("name", ["oo-dev", "oo-stage"])
def test_the_setting_asks_in_development_and_staging(admin: Client, project: dict[str, Any], name: str) -> None:
    live.change({"open_odoo_confirm_non_production": True})
    stamped(admin[0], "admin1")
    unconfirmed(admin[0])
    refused = _open(admin, name)
    assert refused.status_code == 403 and refused.get_json()["code"] == "confirm_required"
    grant_fresh(admin[0], "admin1")
    assert _open(admin, name).status_code == 201


def test_production_asks_by_default(admin: Client, project: dict[str, Any]) -> None:
    stamped(admin[0], "admin1")
    unconfirmed(admin[0])
    refused = _open(admin, "oo-prod")
    assert refused.status_code == 403 and refused.get_json()["code"] == "confirm_required"
    assert "totp" in refused.get_json()["methods"]
    grant_fresh(admin[0], "admin1")
    answer = _open(admin, "oo-prod")  # no typed "production" for Open Odoo: the confirmation is the check
    assert answer.status_code == 201, answer.get_json()
    assert audit.latest(1, instance="oo-prod")[0]["event"] == "connect as link given (production)"


def test_production_any_second_factor_needs_one_with_protection_on(admin: Client, project: dict[str, Any]) -> None:
    unconfirmed(admin[0])  # admin1 has no second factor
    refused = _open(admin, "oo-prod")
    assert refused.status_code == 403 and refused.get_json()["code"] == "second_factor_required"


def test_production_passkey_only(admin: Client, project: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    open_odoo.change_project(project["id"], {"production_confirmation": "passkey_only"}, "t")
    stamped(admin[0], "admin1")  # a fresh check made with the authenticator app
    refused = _open(admin, "oo-prod")
    assert refused.status_code == 403 and refused.get_json()["code"] == "passkey_required"  # the account has none
    monkeypatch.setattr(passkeys, "has_any", lambda account: True)
    refused = _open(admin, "oo-prod")
    assert refused.status_code == 403
    assert refused.get_json()["code"] == "confirm_required" and refused.get_json()["methods"] == ["passkey"]
    _passkey_stamp(admin[0], "admin1")
    assert _open(admin, "oo-prod").status_code == 201
    # choosing a user in Connect as is never a weaker way in
    stamped(admin[0], "admin1")
    session, headers = admin
    body = {"uid": 2, "confirm_stage": "production"}
    assert session.post("/api/v1/instances/oo-prod/connect", json=body, headers=headers).status_code == 403
    _passkey_stamp(admin[0], "admin1")
    assert session.post("/api/v1/instances/oo-prod/connect", json=body, headers=headers).status_code == 201


def test_production_off(admin: Client, project: dict[str, Any]) -> None:
    open_odoo.change_branch(project["id"], "main", {"production_confirmation": "off"}, "t")
    unconfirmed(admin[0])
    assert _open(admin, "oo-prod").status_code == 201
    # Connect as keeps its own checks
    session, headers = admin
    assert session.post("/api/v1/instances/oo-prod/connect", json={"uid": 2}, headers=headers).status_code in (400, 403)


def test_a_server_lock_keeps_production_asking(admin: Client, project: dict[str, Any]) -> None:
    live.change({"open_production_confirmation_locked": True})
    open_odoo.change_branch(project["id"], "main", {"production_confirmation": "off"}, "t")  # stored before the lock
    stamped(admin[0], "admin1")
    unconfirmed(admin[0])
    assert _open(admin, "oo-prod").status_code == 403  # the weaker branch value does not apply
    found = open_odoo.production_confirmation(projects.get(project["id"]), "main")
    assert found.value == "any_second_factor" and found.ignored == ("branch",)


def test_who_may_connect_does_not_change(operator: Client, project: dict[str, Any]) -> None:
    assert _open(operator, "oo-dev").status_code == 403  # a developer cannot connect
    assert operator[0].get("/api/v1/instances/oo-dev/open-odoo").status_code == 403
    assert not connect_as._GRANTS.items()


# ---------------------------------------------------------------- project and branch settings


def test_project_settings_read_and_change(admin: Client, project: dict[str, Any]) -> None:
    session, headers = admin
    path = f"/api/v1/projects/{project['id']}/open-odoo"
    read = session.get(path).get_json()["data"]
    assert read["default_user"] == {"value": "admin", "source": "server"}
    assert read["production_confirmation"]["value"] == "any_second_factor"
    assert read["production_confirmation"]["locked_by"] is None and read["can_change_production"] is True
    answer = session.put(path, json={"default_user": "sam@example.com", "production_confirmation": "passkey_only",
                                     "production_confirmation_locked": True}, headers=headers)  # fmt: skip
    assert answer.status_code == 200, answer.get_json()
    data = answer.get_json()["data"]
    assert data["default_user"] == {"value": "sam@example.com", "source": "project"}
    assert data["production_confirmation"]["source"] == "project" and data["own"]["production_confirmation_locked"]
    entry = audit.latest(1)[0]
    assert entry["event"] == "open odoo settings changed" and "production_confirmation=None->passkey_only" in (
        entry["detail"]
    )
    # the branch below the locked project: weaker refused, the same allowed
    branch = f"/api/v1/projects/{project['id']}/branches/main/open-odoo"
    seen = session.get(branch).get_json()["data"]
    assert seen["production_confirmation"]["locked_by"] == "project"
    assert seen["production_confirmation"]["floor"] == "passkey_only" and seen["stage"] == "production"
    refused = session.put(branch, json={"production_confirmation": "any_second_factor"}, headers=headers)
    assert refused.status_code == 400 and "the project requires" in refused.get_json()["detail"]
    assert session.put(branch, json={"production_confirmation": "passkey_only"}, headers=headers).status_code == 200
    assert session.put(branch, json={"default_user": ""}, headers=headers).get_json()["data"]["own"] == {
        "default_user": None,
        "production_confirmation": "passkey_only",
    }


def test_a_server_lock_refuses_weaker_project_values(admin: Client, project: dict[str, Any]) -> None:
    live.change({"open_production_confirmation_locked": True})
    session, headers = admin
    path = f"/api/v1/projects/{project['id']}/open-odoo"
    refused = session.put(path, json={"production_confirmation": "off"}, headers=headers)
    assert refused.status_code == 400 and "the server's setting requires" in refused.get_json()["detail"]
    assert audit.latest(1)[0]["ok"] is False
    assert session.put(path, json={"production_confirmation": "passkey_only"}, headers=headers).status_code == 200
    assert session.get(path).get_json()["data"]["production_confirmation"]["locked_by"] == "server"


def test_bad_values_are_refused(admin: Client, project: dict[str, Any]) -> None:
    session, headers = admin
    path = f"/api/v1/projects/{project['id']}/open-odoo"
    for body in ({}, {"nope": 1}, {"production_confirmation": "maybe"}, {"default_user": "a\nb"},
                 {"default_user": "x" * 300}, {"production_confirmation_locked": "yes"}):  # fmt: skip
        assert session.put(path, json=body, headers=headers).status_code == 400, body
    branch = f"/api/v1/projects/{project['id']}/branches/dev/open-odoo"
    assert session.put(branch, json={"production_confirmation_locked": True}, headers=headers).status_code == 400


def test_changing_needs_projects_manage(operator: Client, project: dict[str, Any]) -> None:
    session, headers = operator
    path = f"/api/v1/projects/{project['id']}/open-odoo"
    assert session.get(path).status_code == 200  # reading: instances.view
    assert session.get(path).get_json()["data"]["can_change"] is False
    assert session.put(path, json={"default_user": "sam"}, headers=headers).status_code == 403
    branch = f"/api/v1/projects/{project['id']}/branches/dev/open-odoo"
    assert session.put(branch, json={"default_user": "sam"}, headers=headers).status_code == 403


def test_production_values_need_production_rights(app: Any, project: dict[str, Any]) -> None:
    """Under project roles: a Maintainer given the project's settings (projects.manage) cannot read production's
    passwords, so it cannot change what production asks, nor a production branch."""
    name = f"m{time.time_ns() % 10**10}"
    accounts.create(name, "maintainer", PASSWORD, must_change=False, email=f"{name}@example.com")
    matrix = {"maintainer": {"project": ["projects.manage", "branches.create", "projects.move"]}}
    projects.change(project["id"], lambda p: {**p, "access": {**p["access"], "model": "project_roles",
                                                              "matrix": matrix,
                                                              "grants": [{"type": "user", "id": name,
                                                                          "level": "maintainer"}]}})  # fmt: skip
    access.forget_restrictions()
    session, headers = sign_in(app, name, PASSWORD)
    path = f"/api/v1/projects/{project['id']}/open-odoo"
    seen = session.get(path).get_json()["data"]
    assert seen["can_change"] is True and seen["can_change_production"] is False
    assert session.put(path, json={"default_user": "sam@example.com"}, headers=headers).status_code == 200
    assert session.put(path, json={"production_confirmation": "off"}, headers=headers).status_code == 403
    assert session.put(path, json={"production_confirmation_locked": True}, headers=headers).status_code == 403
    dev = f"/api/v1/projects/{project['id']}/branches/dev/open-odoo"
    assert session.put(dev, json={"default_user": "admin"}, headers=headers).status_code == 200
    assert session.put(dev, json={"production_confirmation": "off"}, headers=headers).status_code == 403
    main = f"/api/v1/projects/{project['id']}/branches/main/open-odoo"
    assert session.put(main, json={"default_user": "admin"}, headers=headers).status_code == 403


# ---------------------------------------------------------------- server settings


@pytest.mark.parametrize(
    "key,value",
    [
        ("open_odoo_default_user", "odoo"),
        ("open_odoo_confirm_non_production", True),
        ("open_production_confirmation", "passkey_only"),
        ("open_production_confirmation_locked", True),
    ],
)
def test_server_settings_are_sensitive(admin: Client, key: str, value: Any) -> None:
    session, headers = admin
    stamped(session, "admin1")
    unconfirmed(session)
    refused = session.patch("/api/v1/settings", json={key: value}, headers=headers)
    assert refused.status_code == 403 and refused.get_json()["code"] == "confirm_required"
    grant_fresh(session, "admin1")
    answer = session.patch("/api/v1/settings", json={key: value}, headers=headers)
    assert answer.status_code == 200, answer.get_json()
    entry = audit.latest(1)[0]
    assert entry["event"] == "settings changed" and f"{key.upper()}=" in entry["detail"]
    live.change({key: None})


def test_the_server_default_user_must_be_a_login() -> None:
    from pydantic import ValidationError

    from sudoo.config import Settings

    assert Settings(open_odoo_default_user=" admin ").open_odoo_default_user == "admin"
    for bad in ("", "   ", "a\tb"):
        with pytest.raises(ValidationError):
            Settings(open_odoo_default_user=bad)
    with pytest.raises(ValidationError):
        Settings(open_production_confirmation="sometimes")  # type: ignore[arg-type]
