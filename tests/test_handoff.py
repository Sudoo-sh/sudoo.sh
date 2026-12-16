"""Handoff (projects/handoff.py, web/v1/ownership.py): a project's signed handoff pack, handing the project to another
account, and the full export of every project."""

from __future__ import annotations

import io
import json
import zipfile
from collections.abc import Iterator

import pytest
from flask import Flask
from flask.testing import FlaskClient
from tests.instance_helpers import clear, make_instance

from conftest import sign_in
from sudoo import accounts, projects
from sudoo.config import live, settings
from sudoo.projects import access, handoff

Client = tuple[FlaskClient, dict[str, str]]
MADE: list[str] = []


@pytest.fixture
def project() -> Iterator[dict[str, object]]:
    found = projects.create(repository="Acme/Handoff", odoo_version="18.0", edition="community", origin="linked",
                            user="admin1")  # fmt: skip
    make_instance(MADE, "ho-prod", "production", PROJECT=found["id"], GIT_BRANCH="main", INSTANCE_ID="9" * 32)
    settings.backups_dir.mkdir(parents=True, exist_ok=True)
    backup = settings.backups_dir / "ho-prod__ho_prod__20261201-000000__daily.zip"
    with zipfile.ZipFile(backup, "w") as archive:
        archive.writestr("dump.sql", "-- data")
        archive.writestr("manifest.json", json.dumps({"version": "18.0", "instance_id": "9" * 32}))
    yield found
    backup.unlink(missing_ok=True)
    clear(MADE)
    projects.change(str(found["id"]), lambda p: None)
    for key in ("project_handoff_export", "project_transfer", "full_export"):
        live.change({key: None})


def test_the_owner_is_the_creator_until_handed_over() -> None:
    assert handoff.owner({"created_by": "ada"}) == "ada"
    assert handoff.owner({"created_by": "ada", "owner": "bo"}) == "bo"


def test_the_manifest_lists_the_project_without_secrets(project: dict[str, object]) -> None:
    found = handoff.manifest(project, now=5.0)
    assert found["format"] == "sudoo-handoff/1" and found["generated_at"] == 5.0
    assert found["project"]["repository_url"] == "https://github.com/Acme/Handoff"
    assert found["project"]["owner"] == "admin1"
    assert {"name": "main", "stage": "production", "instances": [
        {"name": "ho-prod", "stage": "production", "odoo_version": "18.0"}]} in found["branches"]  # fmt: skip
    (backup,) = found["backups"]
    assert backup["instance"] == "ho-prod" and len(backup["sha256"]) == 64
    assert found["offsite"] == {"enabled": False, "locations": []}
    assert found["recovery_steps"] == handoff.RECOVERY_STEPS
    text = json.dumps(found)
    assert "password" not in text.lower() and "@example.com" not in text


def test_the_pack_is_signed_and_the_signature_checks(project: dict[str, object]) -> None:
    with zipfile.ZipFile(io.BytesIO(handoff.pack(project))) as archive:
        assert sorted(archive.namelist()) == ["RECOVERY.md", "manifest.json", "signature.json"]
        data, signed = archive.read("manifest.json"), json.loads(archive.read("signature.json"))
        assert "sha256" in archive.read("RECOVERY.md").decode()
    assert signed["algorithm"] == "Ed25519" and handoff.verify(data, signed)
    assert not handoff.verify(data + b" ", signed)
    assert not handoff.verify(data, {**signed, "signature": "AAAA"})


def test_the_api_downloads_the_pack_and_logs_it(admin: Client, project: dict[str, object]) -> None:
    client, _ = admin
    answer = client.get(f"/api/v1/projects/{project['id']}/handoff")
    assert answer.status_code == 200 and answer.mimetype == "application/zip"
    assert "attachment" in answer.headers["Content-Disposition"]
    assert client.get("/api/v1/audit?limit=2").get_json()["data"][0]["event"] == "project handoff pack downloaded"
    live.change({"project_handoff_export": False})
    assert client.get(f"/api/v1/projects/{project['id']}/handoff").status_code == 409


def test_handing_over_needs_the_name_and_a_manager(admin: Client, project: dict[str, object]) -> None:
    client, headers = admin
    pid = project["id"]
    if accounts.get("ho-admin2") is None:
        accounts.create("ho-admin2", "admin", "linen-falcon-orbit-58")
    read = client.get(f"/api/v1/projects/{pid}/owner").get_json()["data"]
    assert read["owner"] == "admin1" and read["may_transfer"]
    body = {"owner": "ho-admin2", "confirm": "wrong name"}
    assert client.put(f"/api/v1/projects/{pid}/owner", json=body, headers=headers).status_code == 400
    body["confirm"] = str(project["name"])
    assert client.put(f"/api/v1/projects/{pid}/owner", json={**body, "owner": "nobody9"},
                      headers=headers).status_code == 404  # fmt: skip
    answer = client.put(f"/api/v1/projects/{pid}/owner", json=body, headers=headers)
    assert answer.status_code == 200 and answer.get_json()["data"]["owner"] == "ho-admin2"
    assert handoff.owner(projects.get(str(pid)) or {}) == "ho-admin2"
    assert client.get("/api/v1/audit?limit=2").get_json()["data"][0]["event"] == "project handed over"
    live.change({"project_transfer": False})
    assert client.put(f"/api/v1/projects/{pid}/owner", json=body, headers=headers).status_code == 409


def test_a_developer_cannot_hand_over_or_download(operator: Client, project: dict[str, object]) -> None:
    client, headers = operator
    pid = project["id"]
    body = {"owner": "sync1", "confirm": str(project["name"])}
    assert client.put(f"/api/v1/projects/{pid}/owner", json=body, headers=headers).status_code in (403, 404)
    assert client.get(f"/api/v1/projects/{pid}/handoff").status_code in (403, 404)
    assert client.get("/api/v1/export").status_code == 403


def test_the_full_export_has_one_folder_per_project(admin: Client, project: dict[str, object]) -> None:
    client, _ = admin
    answer = client.get("/api/v1/export")
    assert answer.status_code == 200
    with zipfile.ZipFile(io.BytesIO(answer.data)) as archive:
        assert f"{project['id']}/manifest.json" in archive.namelist() and "README.md" in archive.namelist()
    live.change({"full_export": False})
    assert client.get("/api/v1/export").status_code == 409


def test_the_pack_leaves_out_the_branches_hidden_from_the_caller(app: Flask, admin: Client,
                                                                 project: dict[str, object]) -> None:  # fmt: skip
    pid = str(project["id"])
    make_instance(MADE, "ho-dev", "development", PROJECT=pid, GIT_BRANCH="dev")
    if accounts.get("ho-admin3") is None:
        accounts.create("ho-admin3", "admin", "thistle-copper-harbor-63")
    restricted = {"branches": {"main": {"restricted": True, "grants": [{"type": "user", "id": "admin1",
                                                                         "level": "admin"}]}}}  # fmt: skip
    projects.change(pid, lambda p: {**p, "access": restricted})
    access.forget_restrictions()
    try:
        client, _ = sign_in(app, "ho-admin3", "thistle-copper-harbor-63")
        answer = client.get(f"/api/v1/projects/{pid}/handoff")
        assert answer.status_code == 200
        with zipfile.ZipFile(io.BytesIO(answer.data)) as archive:
            found = json.loads(archive.read("manifest.json"))
            recovery = archive.read("RECOVERY.md").decode()
        assert [b["name"] for b in found["branches"]] == ["dev"]
        assert found["backups"] == [] and "ho-prod" not in recovery
        full = admin[0].get(f"/api/v1/projects/{pid}/handoff")
        with zipfile.ZipFile(io.BytesIO(full.data)) as archive:
            everything = json.loads(archive.read("manifest.json"))
        assert {b["name"] for b in everything["branches"]} == {"dev", "main"}
        assert [b["instance"] for b in everything["backups"]] == ["ho-prod"]
    finally:
        projects.change(pid, lambda p: {**p, "access": {}})
        access.forget_restrictions()
