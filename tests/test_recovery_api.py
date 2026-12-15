"""The recovery API (web/v1/recovery.py): the restore preview, the restore action's capacity check, and the restore
tests of production. Docker never runs; jobs are not started for real."""

from __future__ import annotations

import json
import zipfile
from collections.abc import Iterator
from typing import Any

import pytest
from flask.testing import FlaskClient

from sudoo.config import live, settings
from sudoo.core import jobs
from sudoo.instances import restore_preview, restore_test
from sudoo.storage import storage
from tests.instance_helpers import make_instance, remove

Client = tuple[FlaskClient, dict[str, str]]
MADE: list[str] = []


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    yield from remove(MADE)
    for path in settings.backups_dir.glob("rv-*"):
        path.unlink()
    for key in list(storage().all(restore_test.COLLECTION)):
        storage().delete(restore_test.COLLECTION, key)
    live.change({"restore_preflight": None})


def _backup(instance: str, instance_id: str, modules: list[str] | None = None) -> str:
    settings.backups_dir.mkdir(parents=True, exist_ok=True)
    name = f"{instance}__{instance.replace('-', '_')}__20261201-000000__manual.zip"
    with zipfile.ZipFile(settings.backups_dir / name, "w") as archive:
        archive.writestr("dump.sql", "x" * 2048)
        archive.writestr("filestore/ab/one", "y" * 1024)
        manifest: dict[str, Any] = {"version": "18.0", "instance_id": instance_id, "project": "", "branch": ""}
        if modules:
            manifest["modules"] = modules
        archive.writestr("manifest.json", json.dumps(manifest))
    return name


def test_the_preview_shows_what_the_backup_holds_and_the_preflight(admin: Client) -> None:
    client, _ = admin
    make_instance(MADE, "rv-shop", "development", INSTANCE_ID="a" * 32)
    file_name = _backup("rv-shop", "a" * 32, ["base", "sale"])
    answer = client.get(f"/api/v1/instances/rv-shop/restore-preview?file={file_name}")
    assert answer.status_code == 200, answer.get_json()
    data = answer.get_json()["data"]
    assert data["backup"]["file"] == file_name and data["backup"]["database_bytes"] == 2048
    assert data["backup"]["files_bytes"] == 1024 and data["backup"]["module_count"] == 2
    assert data["current"]["version"] == "18.0" and data["modules"] is None  # not running: unknown now
    assert data["preflight"]["ok"] and data["preflight"]["enforced"]
    latest = client.get("/api/v1/instances/rv-shop/restore-preview")
    assert latest.get_json()["data"]["backup"]["file"] == file_name


def test_the_preview_without_any_backup_is_409(admin: Client) -> None:
    client, _ = admin
    make_instance(MADE, "rv-empty", "development")
    assert client.get("/api/v1/instances/rv-empty/restore-preview").status_code == 409


def test_a_restore_without_room_is_refused_with_the_reason(admin: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    client, headers = admin
    make_instance(MADE, "rv-full", "development", INSTANCE_ID="b" * 32)
    file_name = _backup("rv-full", "b" * 32)
    monkeypatch.setattr(restore_preview, "free_disk", lambda: 10)
    started: list[Any] = []
    monkeypatch.setattr(jobs, "start", lambda *a, **k: started.append(a) or jobs.Job("rv-full", "x", "restore", "t"))
    answer = client.post("/api/v1/instances/rv-full/actions/restore", json={"file": file_name}, headers=headers)
    assert answer.status_code == 409 and "Not enough free disk" in answer.get_json()["detail"]
    assert started == []
    live.change({"restore_preflight": False})
    answer = client.post("/api/v1/instances/rv-full/actions/restore", json={"file": file_name}, headers=headers)
    assert answer.status_code == 202 and started


def test_restore_tests_are_read_and_started_for_production_only(
    admin: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, headers = admin
    make_instance(MADE, "rv-prod", "production", INSTANCE_ID="c" * 32)
    make_instance(MADE, "rv-dev", "development")
    restore_test.record("rv-prod", {"at": 100.0, "ok": True})
    read = client.get("/api/v1/instances/rv-prod/restore-tests").get_json()["data"]
    assert read["last_verified"] == 100.0 and read["production"] and len(read["results"]) == 1
    assert client.post("/api/v1/instances/rv-dev/restore-tests", headers=headers).status_code == 409
    assert client.post("/api/v1/instances/rv-prod/restore-tests", headers=headers).status_code == 409  # no backup
    _backup("rv-prod", "c" * 32)
    monkeypatch.setattr(restore_test, "start", lambda name, user: jobs.Job(f"{name}-rt", "Restore test", "restore-test",
                                                                          user))  # fmt: skip
    answer = client.post("/api/v1/instances/rv-prod/restore-tests", headers=headers)
    assert answer.status_code == 202
    entry = client.get("/api/v1/audit?limit=3").get_json()["data"][0]
    assert entry["event"] == "restore test started"


def test_a_developer_cannot_start_a_restore_test(operator: Client) -> None:
    client, headers = operator
    make_instance(MADE, "rv-prod2", "production")
    assert client.post("/api/v1/instances/rv-prod2/restore-tests", headers=headers).status_code == 403
