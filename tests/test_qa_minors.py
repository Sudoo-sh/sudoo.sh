"""Findings of the local QA run of 2026-12-16 (SA-5, ED-5, AC-6, AC-7 and the settings page): a body that is not JSON
is refused instead of being read as {}, text with a lone surrogate is refused, a time filter out of range answers 422
instead of 500, a wrong value in .env no longer blocks every other setting, the server's figures and the list of
servers are for those who manage servers, and a change of project access names who was added, removed or changed."""

from __future__ import annotations

import time
from collections.abc import Iterator
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient
from tests.credential_helpers import protection_off

from conftest import sign_in
from sudoo import accounts, projects
from sudoo.config import live
from sudoo.core import audit
from sudoo.projects import access

Client = tuple[FlaskClient, dict[str, str]]
PASSWORD = "harbour-quill-meadow-58"


def _person(role: str) -> str:
    name = f"qa{role[:4]}{time.time_ns() % 10**9}"
    accounts.create(name, role, PASSWORD, must_change=False, first_name="Rana", email=f"{name}@example.com")
    return name


# ---------------------------------------------------------------- SA-5: the body


def test_a_body_that_is_not_json_is_refused_with_400(admin: Client) -> None:
    client, headers = admin
    for raw in ("{bad", '{"a": 1', "\xff\xfe", '{"a": 1} trailing', "[" * 20000 + "]" * 20000):
        answer = client.put("/api/v1/account/preferences", data=raw, content_type="application/json", headers=headers)
        assert answer.status_code == 400, (raw, answer.get_json())
        assert "JSON" in answer.get_json()["detail"]
    fine = client.put("/api/v1/account/preferences", json={"projects.view": "list"}, headers=headers)
    assert fine.status_code == 200, fine.get_json()


def test_a_body_that_is_not_json_never_runs_the_action(admin: Client) -> None:
    client, headers = admin
    answer = client.post(
        "/api/v1/instances/nowhere-dev/actions/backup", data="{bad", content_type="application/json", headers=headers
    )
    assert answer.status_code == 400, answer.get_json()


def test_text_with_a_lone_surrogate_is_refused_with_422(admin: Client) -> None:
    client, headers = admin
    for raw in ('{"name": "Beta\\ud800"}', '{"x\\udfff": 1}', '{"list": ["ok", {"deep": "\\ud83d"}]}'):
        answer = client.put("/api/v1/account/preferences", data=raw, content_type="application/json", headers=headers)
        assert answer.status_code == 422, (raw, answer.get_json())
        assert "character" in answer.get_json()["detail"]
    # a pair is a real character (an emoji): accepted
    paired = client.put(
        "/api/v1/account/preferences",
        data='{"projects.view": "list", "x": "\\ud83d\\ude00"}',
        content_type="application/json",
        headers=headers,
    )
    assert paired.status_code != 422, paired.get_json()


# ---------------------------------------------------------------- ED-5: time filters


@pytest.mark.parametrize("path", ["/api/v1/audit", "/api/v1/audit/export"])
@pytest.mark.parametrize("key", ["since", "until"])
@pytest.mark.parametrize("value", ["99999999999999999999", "2026-13-01", "²", "-5", "yesterday"])
def test_a_time_filter_out_of_range_answers_422(admin: Client, path: str, key: str, value: str) -> None:
    client, _ = admin
    answer = client.get(path, query_string={key: value})
    assert answer.status_code == 422, answer.get_json()
    assert key in answer.get_json()["detail"]


def test_a_time_filter_in_range_still_works(admin: Client) -> None:
    client, _ = admin
    assert client.get("/api/v1/audit", query_string={"since": "1700000000"}).status_code == 200
    assert client.get("/api/v1/audit", query_string={"until": "2026-12-01T10:00:00Z"}).status_code == 200


@pytest.mark.parametrize("value", ["99999999999999999999", "9" * 30, "yesterday"])
def test_a_notification_time_filter_out_of_range_answers_422(admin: Client, value: str) -> None:
    client, _ = admin
    answer = client.get("/api/v1/notifications", query_string={"since": value})
    assert answer.status_code == 422, answer.get_json()


# ---------------------------------------------------------------- settings with a wrong value in .env


@pytest.fixture
def wrong_env_value(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    monkeypatch.setenv("ODOO_IMAGE_CHECK_HOURS", "0")
    yield "odoo_image_check_hours"
    live.change({"idle_hours": None})
    live._problems.pop("odoo_image_check_hours", None)  # noqa: SLF001 - the test put it there


def test_one_wrong_value_in_env_does_not_block_other_settings(admin: Client, wrong_env_value: str) -> None:
    client, headers = admin
    answer = client.patch("/api/v1/settings", json={"idle_hours": 7}, headers=headers)
    assert answer.status_code == 200, answer.get_json()
    shown = {s["key"]: s for s in answer.get_json()["data"]}
    assert shown["idle_hours"]["value"] == 7
    # the page says which value is wrong and what it holds, and the value in .env is left as it is
    wrong = shown[wrong_env_value]
    assert "greater than or equal to 1" in wrong["problem"]
    assert wrong["invalid_value"] == "0"
    assert shown["idle_hours"]["problem"] is None
    assert wrong_env_value not in live.overrides()


def test_a_wrong_value_for_the_setting_changed_is_still_refused(admin: Client, wrong_env_value: str) -> None:
    client, headers = admin
    answer = client.patch("/api/v1/settings", json={"idle_hours": -3}, headers=headers)
    assert answer.status_code == 400
    assert answer.get_json()["detail"].startswith("IDLE_HOURS")


def test_the_wrong_setting_itself_can_be_fixed_from_the_panel(admin: Client, wrong_env_value: str) -> None:
    client, headers = admin
    answer = client.patch("/api/v1/settings", json={wrong_env_value: 6}, headers=headers)
    assert answer.status_code == 200, answer.get_json()
    assert live.overrides()[wrong_env_value] == 6
    live.change({wrong_env_value: None})


def test_a_secret_with_a_wrong_value_is_named_but_never_shown(admin: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo.web.v1 import settings as settings_api

    monkeypatch.setattr(live, "_problems", {**live.problems(), "smtp_password": "not valid"})
    shown = {s["key"]: s for s in settings_api.resource()}
    assert shown["smtp_password"]["problem"] == "not valid" and shown["smtp_password"]["invalid_value"] is None


# ---------------------------------------------------------------- AC-6: the server and the servers


@pytest.mark.parametrize("role", ["viewer", "developer", "maintainer", "member"])
def test_the_server_and_the_servers_are_not_for_everyone(app: Flask, role: str) -> None:
    client, _ = sign_in(app, _person(role), PASSWORD)
    assert client.get("/api/v1/server").status_code == 403
    for path in ("/api/v1/servers", "/api/v1/servers/main"):
        assert client.get(path).status_code == 403, path


def test_those_who_manage_servers_read_them(app: Flask, admin: Client) -> None:
    for client in (admin[0], sign_in(app, _person("admin"), PASSWORD)[0]):
        assert client.get("/api/v1/server").status_code == 200
        assert client.get("/api/v1/servers").status_code == 402  # without the servers package: its plan card


# ---------------------------------------------------------------- AC-7: who was added or removed


@pytest.fixture
def access_project(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    from sudoo.web.v1 import projects as projects_api

    monkeypatch.setattr(projects_api, "refuse_without_premium", lambda *args: None)
    monkeypatch.setattr(projects_api, "refuse_without_feature", lambda *args: None)
    project = projects.create(repository="Acme/Access", odoo_version="18.0", edition="community", origin="linked",
                              user="t")  # fmt: skip
    with protection_off("the audit of an access change, not its proof"):
        yield str(project["id"])
    access.forget_restrictions()


def _last(event: str, project: str) -> list[dict[str, Any]]:
    found, _ = audit.search({"event": event, "text": project}, limit=50)
    return found


def test_an_access_change_names_who_was_added_removed_and_changed(admin: Client, access_project: str) -> None:
    client, headers = admin
    project = access_project
    stay, leave, joins = _person("developer"), _person("developer"), _person("developer")

    def put(grants: list[tuple[str, str]], branches: dict[str, Any] | None = None) -> None:
        body = {
            "mode": "restricted",
            "grants": [{"type": "user", "id": "admin1", "level": "admin"}]
            + [{"type": "user", "id": who, "level": level} for who, level in grants],
            "branches": branches or {},
        }
        answer = client.put(f"/api/v1/projects/{project}/access", json=body, headers=headers)
        assert answer.status_code == 200, answer.get_json()

    put([(stay, "developer"), (leave, "view")])
    put([(stay, "maintainer"), (joins, "view")], {"main": {"restricted": False, "grants": [
        {"type": "user", "id": stay, "level": "admin"}]}})  # fmt: skip
    entries = _last("project access grant changed", project)[:4]  # the second change's, newest first
    named = {(e["target"], e["detail"].split(": ", 1)[1].split(f"{e['target']} ", 1)[-1].split(") ", 1)[-1]):
             e["detail"].split(": ", 1)[0] for e in entries}  # fmt: skip
    assert named == {
        (stay, "developer -> maintainer"): project,
        (leave, "view -> removed"): project,
        (joins, "added as view"): project,
        (stay, "added as admin"): f"{project} branch main",
    }
    summary = _last("project access changed", project)[0]["detail"]
    assert "mode restricted -> restricted, 2 added, 1 removed, 1 changed" in summary
