"""The job a push asks for on an Odoo instance, written down as release 3.17.1 asked for it: work on updates of other
applications (instances/app_updates.py) must not change it. This file runs on that release as it is."""

from __future__ import annotations

import shutil
import subprocess
import time
from collections.abc import Iterator
from typing import Any

import pytest
from flask import Flask

from sudoo import triggers
from sudoo.config import live, settings
from sudoo.core import jobs
from sudoo.core.jobs import Job
from sudoo.core.state import STATE
from sudoo.instances import deploy_queue, operations, store
from sudoo.storage import storage
from sudoo.triggers.github_webhook import GitHubWebhook

NAME = "op-dev"
ADA = {"name": "Ada", "email": "ada@example.com"}


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[dict[str, Any]]]:
    """What jobs.start was given for each job; the instance follows the branch main of acme/shop."""
    given: list[dict[str, Any]] = []

    def start(instance: str, action: str, kind: str, fn: Any, *args: Any, **more: Any) -> Job:
        given.append({"instance": instance, "action": action, "kind": kind, "fn": fn, "args": args, **more})
        return Job(instance, action, kind, str(more.get("user")))

    monkeypatch.setattr(jobs, "start", start)
    monkeypatch.setattr(deploy_queue, "later", lambda fn: fn())
    addons = store.folder(NAME) / "addons"
    addons.mkdir(parents=True)
    (store.folder(NAME) / "docker-compose.yml").write_text("services: {}\n")
    for command in (("init", "-q"), ("remote", "add", "origin", "https://github.com/Acme/Shop")):
        subprocess.run(["git", "-C", str(addons), *command], check=True)
    store.write_env(
        NAME,
        {"ODOO_VERSION": "19.0", "EDITION": "community", "DB_NAME": "op_dev", "GIT_BRANCH": "main", "PROJECT": "",
         "STAGE": "development", "AUTO_UPDATE": "true", "AUTO_UPGRADE": "true", "AUTO_PAUSE": "false",
         "DELETE_AFTER_DAYS": "0", "GATEWAY_PORT": 38590, "ODOO_PORT": 38591, "CREATED_AT": 1},
    )  # fmt: skip
    live.change({"push_settle_seconds": 20, "build_preflight": True})  # as they are by default
    yield given
    live.change(dict.fromkeys(live.overrides()))
    shutil.rmtree(store.folder(NAME), ignore_errors=True)
    STATE.remove(NAME)
    storage().delete(deploy_queue.COLLECTION, NAME)


def test_an_odoo_push_asks_for_the_same_job_as_before(
    started: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    trigger = GitHubWebhook.__new__(GitHubWebhook)
    trigger._request_update = triggers.request_update
    payload = {"ref": "refs/heads/main", "after": "f" * 40, "repository": {"full_name": "Acme/Shop"}, "pusher": ADA}
    with Flask("t").test_request_context():
        assert trigger.push(payload).get_json() == {"ok": True, "instances": [NAME], "created": None}
    (item,) = (item for item in deploy_queue.items() if item["instance"] == NAME)
    assert item["reason"] == "settling" and item["details"] == {"build": "push", "pusher": ADA}
    assert set(item) == {"id", "kind", "instance", "stage", "seq", "since", "pushes", "count", "first_push", "settle_until",
                         "details", "user", "action", "restart_now", "reason", "updated", "needed", "free"}  # fmt: skip
    assert started == []

    at = time.time() + settings.push_settle_seconds + 1
    monkeypatch.setattr(deploy_queue, "now", lambda: at)
    assert deploy_queue.dispatch() == [NAME]
    (job,) = started
    queued = job["details"].pop("queued")
    assert job == {
        "instance": NAME, "action": "Automatic update: push to acme/shop main", "kind": "update", "user": "system",
        "fn": triggers._check_then, "args": (NAME, operations.update_code, NAME), "holds_slot": True,
        "details": {"build": "push", "pusher": ADA},
    }  # fmt: skip
    assert queued == {
        "id": item["id"], "since": item["since"], "pushes": 1, "behind": False, "first_push": item["first_push"],
        "waited_seconds": queued["waited_seconds"], "list": item["pushes"],
    }  # fmt: skip
