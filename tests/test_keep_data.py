"""Bringing back a deleted instance with its data as it was ("keep_data" of POST /instances, RECREATE_KEEP_DATA): only
under the same name and in the same project, never masked, with the rights of the stage the backup recorded. GitHub and
Docker never run: jobs are recorded."""

from __future__ import annotations

import json
import os
import shutil
import time
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from sudoo import accounts, projects
from sudoo.config import live, settings
from sudoo.core import audit, jobs
from sudoo.core.jobs import Job, JobError
from sudoo.instances import backups, integrity, operations, planning, store
from sudoo.limits import queue, quotas
from sudoo.projects import access
from sudoo.storage import storage

NAME = "kd-shop-main"
REPO = "https://github.com/Kd/Shop"


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    yield
    for key in list(storage().all(projects.COLLECTION)):
        projects.remove(key)
    shutil.rmtree(settings.backups_dir, ignore_errors=True)
    shutil.rmtree(store.folder(NAME), ignore_errors=True)
    live.change(dict.fromkeys(live.overrides()))


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    plans: list[dict[str, Any]] = []

    def fake_start(
        instance: str, action: str, kind: str, fn: Any, plan: Any, *_: Any, user: str = "", **__: Any
    ) -> Job:
        store.release_ports(plan["ports"])
        plans.append(plan)
        return Job(instance, action, kind, user)

    monkeypatch.setattr(jobs, "start", fake_start)
    monkeypatch.setattr(quotas, "claim", lambda user: None)
    return plans


def _project() -> str:
    pid = str(
        projects.create(repository="Kd/Shop", odoo_version="18.0", edition="community", origin="x", user="t")["id"]
    )
    projects.record_branch(pid, "main", stage="production")
    projects.record_branch(pid, "qa", stage="staging")
    return pid


def _backup(project: str | None, stage: str | None, instance: str = NAME, branch: str = "main") -> str:
    """The deletion backup of an instance that is gone; None: not recorded, as in an earlier version's."""
    when = time.time() - 7200
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime(when))
    path = Path(settings.backups_dir) / f"{instance}__{instance.replace('-', '_')}__{stamp}__deletion.zip"
    path.parent.mkdir(parents=True, exist_ok=True)
    manifest = {"version": "18.0", "edition": "community", "instance_id": "f" * 32,
                **({} if project is None else {"project": project, "branch": branch}),
                **({} if stage is None else {"stage": stage})}  # fmt: skip
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("dump.sql", "-- empty\n")
        archive.writestr("manifest.json", json.dumps(manifest))
    os.utime(path, (when, when))
    return path.name


def _body(file: str, **more: Any) -> dict[str, Any]:
    return {"repo": REPO, "branch": "main", "version": "18.0", "edition": "community", "stage": "production",
            "name": NAME, "from_backup": file, "keep_data": True, **more}  # fmt: skip


def _offer(client: Any, body: dict[str, Any]) -> Any:
    asked = {key: body[key] for key in ("repo", "branch", "version", "edition", "stage", "name")}
    answer = client.get("/api/v1/instance-plan/keep-data", query_string={**asked, "file": body["from_backup"]})
    assert answer.status_code == 200, answer.get_json()
    return answer.get_json()["data"]


def test_a_deleted_production_instance_comes_back_as_it_was(admin: Any, started: list[dict[str, Any]]) -> None:
    client, headers = admin
    body = _body(_backup(_project(), "production"))
    assert _offer(client, body) == {"offered": True, "instance": NAME, "code": None, "reason": None}
    answer = client.post("/api/v1/instances", json=body, headers=headers)
    assert answer.status_code == 202, answer.get_json()
    assert started[-1]["name"] == NAME and started[-1]["keep_data"] is True
    assert "data kept as it is" in str(audit.latest(20))
    del body["keep_data"]  # neutralising stays the default
    assert client.post("/api/v1/instances", json=body, headers=headers).status_code == 202
    assert "keep_data" not in started[-1]
    alone = client.post("/api/v1/instances", json={**body, "from_backup": "", "keep_data": True}, headers=headers)
    assert alone.status_code == 400


def test_it_is_only_for_the_same_instance(admin: Any, started: list[dict[str, Any]]) -> None:
    client, headers = admin
    pid = _project()
    mine = _backup(pid, "production")

    def refused(body: dict[str, Any], code: str) -> None:
        assert _offer(client, body)["code"] == code
        answer = client.post("/api/v1/instances", json=body, headers=headers)
        assert answer.status_code == 409, answer.get_json()

    refused(_body(mine, name="kd-other"), "name")
    refused(_body(mine, name=""), "name")  # the name it would get by itself is another one
    refused(_body(mine, branch="qa", stage="staging"), "stage")  # production's data stays in production
    refused(_body(_backup("another-project", "production", "kd-elsewhere"), name="kd-elsewhere"), "project")
    refused(_body(_backup(None, None, "kd-early"), name="kd-early", branch="qa", stage="staging"), "stage")
    staging = _backup(pid, "staging", "kd-qa", "qa")
    qa = _body(staging, name="kd-qa", branch="qa", stage="staging")
    assert _offer(client, qa)["offered"] is True
    projects.change(pid, lambda p: {**p, "options": {"mask_personal_data": True}})
    refused(qa, "masked")
    live.change({"recreate_keep_data": False})
    refused(_body(mine), "off")
    (store.folder(NAME)).mkdir(parents=True, exist_ok=True)
    live.change({"recreate_keep_data": True})
    refused(_body(mine), "exists")  # the name planned is another one, as this one is taken
    assert started == []


def test_the_last_state_kept_of_an_unfinished_copy_is_the_instances_own(
    admin: Any, started: list[dict[str, Any]]
) -> None:
    """Deleted while another instance's data was not made ready in it, an instance leaves the state it had before: that
    may come back as it is, by the same rules; what the copy held is in no backup."""
    client, headers = admin
    pid = _project()
    earlier = _backup(pid, "staging", branch="qa")  # of an instance of this name that was deleted before
    store.folder(NAME).mkdir(parents=True)
    store.write_env(NAME, {"ODOO_VERSION": "18.0", "EDITION": "community", "DB_NAME": "kd", "STAGE": "staging",
                           "PROJECT": pid, "GIT_BRANCH": "qa", "INSTANCE_ID": "a" * 32,
                           "CREATED_AT": int(time.time()) - 3600})  # fmt: skip
    integrity.begin_copy(NAME, "kd")
    job = Job(NAME, "Delete instance", "delete", "t")
    with pytest.raises(JobError, match="not finished"):
        backups.create(job, NAME, "deletion")
    assert backups.keep_last_state(job, NAME) is None  # nothing of its own: the earlier instance's is not taken for it

    about = {"version": "18.0", "edition": "community", "project": pid, "branch": "qa", "stage": "staging",
             "instance_id": "a" * 32}  # fmt: skip
    before = f"{NAME}__kd__20261225-101500__before-restore.zip"
    with zipfile.ZipFile(Path(settings.backups_dir) / before, "w") as archive:
        archive.writestr("dump.sql", "-- its own\n")
        archive.writestr("manifest.json", json.dumps(about))
    broken = Path(settings.backups_dir) / before.replace("101500", "111500")  # newer, but its database is damaged
    shutil.copy(Path(settings.backups_dir) / before, broken)
    broken.write_bytes(broken.read_bytes().replace(b"-- its own", b"-- its 0wn"))
    without = Path(settings.backups_dir) / before.replace("101500", "121500")  # and one without its database
    with zipfile.ZipFile(without, "w") as archive:
        archive.writestr("manifest.json", json.dumps(about))
    os.utime(Path(settings.backups_dir) / before, (time.time() - 60,) * 2)
    kept = backups.keep_last_state(job, NAME)
    assert sum("damaged" in note["text"] for note in job.notes) == 2
    assert kept == before.replace("before-restore", "deletion")
    shutil.rmtree(store.folder(NAME))

    qa = _body(kept, branch="qa", stage="staging")
    assert _offer(client, qa) == {"offered": True, "instance": NAME, "code": None, "reason": None}
    assert client.post("/api/v1/instances", json=qa, headers=headers).status_code == 202
    assert started[-1]["from_backup"] == kept and started[-1]["keep_data"] is True
    assert _offer(client, {**qa, "name": "kd-other"})["code"] == "name"
    projects.change(pid, lambda p: {**p, "options": {"mask_personal_data": True}})
    assert _offer(client, qa)["code"] == "masked"
    assert earlier in {backup["file"] for backup in backups.all_backups()}


def test_it_needs_the_right_to_restore_in_the_stage_the_backup_recorded(
    app: Any, started: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo.web.v1 import instances as api

    pid = _project()
    project = projects.get(pid) or {}
    asked: list[Any] = []

    def refusal(user: Any, permission: str, found: Any, branch: Any = None, stage: Any = None) -> Any:
        asked.append((permission, branch, stage))
        return (403, "no") if stage == "production" else None

    monkeypatch.setattr(access, "refusal", refusal)
    with app.test_request_context():
        from flask import g

        g.user = {"name": "x", "role": "developer"}
        for stage, judged in (("staging", "staging"), (None, "production")):
            file = _backup(pid, stage, f"kd-{stage or 'none'}".lower(), "gone")
            name = backups.FILE_RE.match(file)["instance"]  # type: ignore[index]
            found = api._keep_data_refusal(file, name, project, "main", "production")
            assert asked[-1] == ("instances.restore", "gone", judged)
            assert (found and found[0]) == ("rights" if judged == "production" else None)


@pytest.mark.parametrize("keep", [True, False])
def test_the_creation_leaves_the_data_alone_and_checks_it_again(monkeypatch: pytest.MonkeyPatch, keep: bool) -> None:
    pid = _project()
    file = _backup(pid, "production")
    plan = {"name": NAME, "db_name": "kd", "version": "18.0", "edition": "community", "repo": "", "branch": "",
            "install_modules": False, "demo": False, "ports": {}, "auto_update": False, "auto_upgrade": False,
            "auto_pause": False, "delete_after_days": 0, "stage": "production", "from_backup": file, "project": pid,
            **({"keep_data": True} if keep else {})}  # fmt: skip
    written: dict[str, Any] = {}

    class Stop(Exception):
        pass

    def write(name: str, env: dict[str, Any]) -> None:
        written.update(env)
        raise Stop

    monkeypatch.setattr(store, "write_env", write)
    monkeypatch.setattr(operations, "_download_images", lambda *a: None)
    store.folder(NAME).mkdir(parents=True, exist_ok=True)
    job = Job(NAME, "Create instance", "create", "t")
    with pytest.raises(Stop):
        operations._create(job, plan)
    assert ("COPYING" in written) is not keep  # with the mark, the data is neutralised before anything starts
    if keep:  # it waited for capacity, and the choice was switched off meanwhile
        shutil.rmtree(store.folder(NAME))
        store.folder(NAME).mkdir(parents=True)
        live.change({"recreate_keep_data": False})
        with pytest.raises(JobError, match="RECREATE_KEEP_DATA"):
            operations._create(job, plan)


def test_a_creation_that_waited_is_checked_again_before_it_keeps_the_data(monkeypatch: pytest.MonkeyPatch) -> None:
    pid = _project()
    file = _backup(pid, "staging", branch="qa")
    began: list[str] = []

    def start(plan: dict[str, Any], user: str) -> None:
        store.release_ports(plan["ports"])
        began.append(plan["name"])

    monkeypatch.setattr(planning, "start", start)
    real = access.refusal

    def refusal(user: Any, permission: str, project: Any = None, branch: Any = None, stage: Any = None) -> Any:
        if permission == "instances.restore" and stage == "production":  # a person who may not touch production's data
            return 403, "not in production"
        return real(user, permission, project, branch, stage)

    monkeypatch.setattr(access, "refusal", refusal)

    def dispatched(file: str) -> list[str]:
        plan = {"name": NAME, "stage": "staging", "project": pid, "branch": "main-qa", "ports": {},
                "from_backup": file, "keep_data": True}  # fmt: skip
        held = ["instances.create", "instances.restore", "backups.manage"]
        queue.enqueue_create(plan, "kd-waiting", "kd-waiting", held)
        assert queue.dispatch() == began and queue.items() == []
        return [began.pop()] if began else []

    def why() -> str:
        return str(audit.latest(limit=1)[0]["detail"])

    accounts.create("kd-waiting", "admin", "harbor-lantern-violet-73")
    try:
        assert dispatched(file) == [NAME]
        live.change({"recreate_keep_data": False})
        assert dispatched(file) == [] and "RECREATE_KEEP_DATA" in why()
        live.change({"recreate_keep_data": None})
        projects.record_branch(pid, "qa", stage="production")  # its branch became production meanwhile
        assert dispatched(file) == [] and why() == "not in production"
        Path(settings.backups_dir, file).unlink()  # gone: the creation says so
        assert dispatched(file) == [NAME]
    finally:
        for key in list(storage().all(queue.COLLECTION)):
            storage().delete(queue.COLLECTION, key)
        accounts.delete("kd-waiting")
