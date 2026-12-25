"""The capacity queue of seamless updates (instances/deploy_queue.py): the memory gate (room for a second copy of
Odoo plus headroom, SEAMLESS_MAX_PARALLEL), the queue of deploys that wait for room (production first, several pushes
become one deploy), pushes that arrive while the instance is busy (queued, no longer dropped), what happens when the
server stays full (SEAMLESS_WHEN_FULL_<STAGE>), "Update now with a restart", the deploy windows and the API. Docker,
Odoo and GitHub never run: job starts are recorded and the memory figures are set by the tests."""

from __future__ import annotations

import shutil
import subprocess
import time
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest
from flask.testing import FlaskClient

from sudoo import frameworks, triggers
from sudoo.config import live, settings
from sudoo.core import audit, jobs
from sudoo.core.jobs import Job
from sudoo.core.state import STATE
from sudoo.frameworks.base import ServerProblem
from sudoo.instances import capacity, deploy_queue, metrics, monitor, operations, seamless, store
from sudoo.projects import deploy_windows
from sudoo.storage import storage

Client = tuple[FlaskClient, dict[str, str]]
MB = 1024 * 1024
GB = 1024 * MB
REPO = "https://github.com/Acme/Queue"
NAMES = ("dq-prod", "dq-stage", "dq-dev", "dq-stage2")
STAGES = {"dq-prod": "production", "dq-stage": "staging", "dq-dev": "development", "dq-stage2": "staging"}


def _instance(name: str) -> None:
    folder = store.folder(name)
    (folder / "addons").mkdir(parents=True, exist_ok=True)
    (folder / "docker-compose.yml").write_text("services: {}\n")
    subprocess.run(["git", "init", "-q", str(folder / "addons")], check=True)
    subprocess.run(["git", "-C", str(folder / "addons"), "config", "remote.origin.url", REPO], check=True)
    store.write_env(
        name,
        {"ODOO_VERSION": "18.0", "EDITION": "community", "DB_NAME": name.replace("-", "_"), "GIT_BRANCH": "main",
         "STAGE": STAGES[name], "AUTO_UPDATE": "true", "AUTO_UPGRADE": "true", "AUTO_PAUSE": "false",
         "DELETE_AFTER_DAYS": "0", "GATEWAY_PORT": 39960 + 2 * NAMES.index(name),
         "ODOO_PORT": 39961 + 2 * NAMES.index(name), "CREATED_AT": int(time.time()) - 3600},
    )  # fmt: skip


class Started(list[Job]):
    def names(self) -> list[str]:
        return [job.instance for job in self]


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> Iterator[Started]:
    """Every instance runs Odoo (1 GB measured for its Odoo container), the server has 16 GB of which 6 GB are free,
    and job starts are recorded (a started job counts as unfinished until the test ends it)."""
    calls = Started()
    unfinished: set[str] = set()

    def fake_start(instance: str, action: str, kind: str, fn: Any, *args: Any, user: str = "system",
                   details: dict[str, Any] | None = None, **_: Any) -> Job:  # fmt: skip
        job = Job(instance, action, kind, user)
        job.details = dict(details or {})
        job.status = "running"
        job.fn = fn  # type: ignore[attr-defined]
        job.args = args  # type: ignore[attr-defined]
        calls.append(job)
        unfinished.add(instance)
        return job

    def ended(name: str) -> None:
        unfinished.discard(name)
        for job in calls:
            if job.instance == name:
                job.status = "success"

    calls.end = ended  # type: ignore[attr-defined]
    monkeypatch.setattr(jobs, "start", fake_start)
    monkeypatch.setattr(jobs, "unfinished", lambda name: name in unfinished)
    monkeypatch.setattr(jobs, "busy", lambda name: name in unfinished)
    monkeypatch.setattr(jobs, "live", lambda: [job for job in calls if job.status in ("queued", "running")])
    monkeypatch.setattr(triggers, "_take_pusher", lambda name: None)
    monkeypatch.setattr(deploy_queue, "later", lambda fn: fn())
    for name in NAMES:
        _instance(name)
        monkeypatch.setitem(monitor.STATUS, name, {"running": True, "odoo_memory": 1 * GB})
    monkeypatch.setattr(metrics, "SERVER", {"memory_total_bytes": 16 * GB, "memory_used_bytes": 10 * GB})
    live.change({"build_preflight": False})
    yield calls
    for name in NAMES:
        shutil.rmtree(store.folder(name), ignore_errors=True)
        STATE.remove(name)
    for collection in (deploy_queue.COLLECTION, deploy_windows.WAITING):
        for key in list(storage().all(collection)):
            storage().delete(collection, key)
    live.change(dict.fromkeys(live.overrides()))


def _full(free_gb: float = 0.5) -> None:
    """The server has `free_gb` GB available (of 16)."""
    metrics.SERVER["memory_used_bytes"] = int((16 - free_gb) * GB)


# ---------------------------------------------------------------- the settings


def test_settings_defaults() -> None:
    assert settings.seamless_max_parallel == 1
    assert settings.seamless_memory_headroom_percent == 20
    assert settings.seamless_when_full_production == "wait"
    assert settings.seamless_when_full_staging == "wait_then_restart"
    assert settings.seamless_when_full_development == "restart"
    assert settings.seamless_queue_max_wait_minutes == 60
    assert settings.deploy_windows_apply_to == "all"


def test_when_full_is_a_build_option_per_project_and_branch() -> None:
    from sudoo.projects import build_options

    assert build_options.clean("when_full", "wait") == "wait"
    with pytest.raises(ValueError):
        build_options.clean("when_full", "sometimes")
    project = {"id": "p", "options": {"when_full": "restart"},
               "branches": {"main": {"stage": "production", "options": {"when_full": "wait_then_restart"}},
                            "qa": {"stage": "staging", "options": {}}}}  # fmt: skip
    assert build_options.effective(project, "main", "production")["when_full"] == "wait_then_restart"
    assert build_options.effective(project, "qa", "staging")["when_full"] == "restart"


def test_when_full_follows_the_stage(started: Started) -> None:
    assert deploy_queue.when_full("dq-prod") == ("wait", "server")
    assert deploy_queue.when_full("dq-stage") == ("wait_then_restart", "server")
    assert deploy_queue.when_full("dq-dev") == ("restart", "server")
    live.change({"seamless_when_full_staging": "wait"})
    assert deploy_queue.when_full("dq-stage") == ("wait", "server")


# ---------------------------------------------------------------- code in an image built on this server


@pytest.fixture
def built(started: Started, monkeypatch: pytest.MonkeyPatch) -> dict[str, ServerProblem | None]:
    """dq-stage runs an application whose image is built here; what its framework says of the server."""
    says: dict[str, ServerProblem | None] = {"problem": None}
    framework = SimpleNamespace(built_image="SHOP_IMAGE", update_problem=lambda: says["problem"])
    of = frameworks.of
    monkeypatch.setattr(frameworks, "of", lambda name: framework if name == "dq-stage" else of(name))
    return says


def test_a_build_needs_no_room_for_a_second_copy_of_odoo(built: dict[str, Any], started: Started) -> None:
    _full()
    job, _ = triggers.start_update("dq-stage", "push", {"build": "push"})
    assert job is not None and "seamless_slot" not in job.details


@pytest.mark.parametrize("code", ["memory", "disk"])
def test_a_build_without_room_waits_with_the_reason(built: dict[str, Any], started: Started, code: str) -> None:
    built["problem"] = ServerProblem(code, "Too little.", needed=3 * GB, free=GB, wait=3600)
    assert triggers.start_update("dq-stage", "push", {"build": "push"}) == (None, None)
    shown = deploy_queue.queue_status("dq-stage")
    assert shown is not None and shown["reason"] == code and shown["needed_bytes"] == 3 * GB
    assert shown["status"].startswith(f"Waiting for free {code}")
    assert shown["when_full"] == "wait" and shown["restart_at"] is None  # a restart would not make room
    assert deploy_queue.dispatch() == []
    built["problem"] = None
    assert deploy_queue.dispatch() == ["dq-stage"] and deploy_queue.queue_status("dq-stage") is None


def test_a_build_that_waited_too_long_runs_and_says_why_it_fails(
    built: dict[str, Any], started: Started, monkeypatch: pytest.MonkeyPatch
) -> None:
    built["problem"] = ServerProblem("disk", "Too little.", needed=15 * GB, free=GB, wait=3600)
    triggers.start_update("dq-stage", "push", {"build": "push"})
    at = time.time()
    monkeypatch.setattr(deploy_queue, "now", lambda: at + 3500)
    assert deploy_queue.dispatch() == []
    monkeypatch.setattr(deploy_queue, "now", lambda: at + 3700)
    assert deploy_queue.dispatch() == ["dq-stage"]  # the job checks again itself, and fails with the reason


# ---------------------------------------------------------------- the memory gate


def test_the_candidate_expects_the_measured_memory_of_odoo_else_the_reserved_one(
    started: Started, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert deploy_queue.expected_bytes("dq-stage") == 1 * GB
    monitor.STATUS["dq-stage"] = {"running": True}  # not measured yet: what its limits reserve for Odoo
    found = deploy_queue.expected_bytes("dq-stage")
    assert found > 0
    live.change({"priority_memory_reservation_staging": "3g"})
    assert deploy_queue.expected_bytes("dq-stage") >= 3 * GB


def test_room_needs_the_candidate_and_the_headroom(started: Started) -> None:
    found = deploy_queue.room("dq-stage")  # 6 GB free - 3.2 GB headroom (20 % of 16) = 2.8 GB >= 1 GB
    assert found.ok and found.needed == 1 * GB and abs((found.free or 0) - int(2.8 * GB)) < MB
    _full(4)  # 4 GB free - 3.2 GB headroom = 0.8 GB < 1 GB
    found = deploy_queue.room("dq-stage")
    assert not found.ok and found.reason == "room" and found.needed == 1 * GB
    live.change({"seamless_memory_headroom_percent": 0})
    assert deploy_queue.room("dq-stage").ok


def test_before_the_first_measurement_nothing_is_refused(started: Started, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(metrics, "SERVER", {})
    assert deploy_queue.room("dq-stage").ok


def test_a_candidate_already_running_counts_and_the_parallel_limit_holds(started: Started) -> None:
    STATE.update("dq-prod", deploy={"phase": "preparing", "job": "x"})  # a relay under way on another instance
    found = deploy_queue.room("dq-stage")
    assert not found.ok and found.reason == "parallel"  # SEAMLESS_MAX_PARALLEL=1
    live.change({"seamless_max_parallel": 2})
    # its candidate is not measured yet: its expected 1 GB counts against the free memory (2.8 - 1 = 1.8 >= 1)
    assert deploy_queue.room("dq-stage").ok
    _full(5)  # 5 - 3.2 - 1 = 0.8 GB < 1 GB
    assert deploy_queue.room("dq-stage").reason == "room"
    monitor.STATUS["dq-prod"]["candidate_memory"] = 1 * GB  # it runs now: the system's free memory shows it
    assert deploy_queue.room("dq-stage").ok


def test_an_update_job_admitted_seamlessly_holds_a_slot(started: Started) -> None:
    triggers.request_update("dq-stage", "push")
    assert started.names() == ["dq-stage"] and started[0].details.get("seamless_slot") is True
    assert deploy_queue.in_flight() == {"dq-stage"}
    assert deploy_queue.room("dq-prod").reason == "parallel"


def test_the_capacity_figures_count_the_candidates_memory(started: Started) -> None:
    server = {"memory_total_bytes": 16 * GB, "cores": 4, "panel_memory_bytes": 0, "candidate_memory_bytes": 2 * GB}
    without = capacity.estimate({**server, "candidate_memory_bytes": 0}, [], 0, [], capacity.Rules())
    found = capacity.estimate(server, [], 0, [], capacity.Rules())
    assert found["memory"]["candidate_bytes"] == 2 * GB
    assert found["memory"]["usable_bytes"] == without["memory"]["usable_bytes"] - 2 * GB
    assert found["memory"]["instances"] < without["memory"]["instances"]


# ---------------------------------------------------------------- the queue


def test_a_push_without_room_waits_in_the_queue(started: Started) -> None:
    _full()
    triggers.request_update("dq-prod", "push to main")
    assert started == []
    item = deploy_queue.item_of("dq-prod")
    assert item is not None and item["kind"] == "deploy" and item["reason"] == "room"
    shown = deploy_queue.resource(item)
    assert shown["position"] == 1 and shown["needed_bytes"] == 1 * GB and shown["free_bytes"] == 0
    assert shown["when_full"] == "wait" and shown["status"].startswith("Waiting for room on the server")


def test_production_goes_first_then_staging_then_development_then_by_arrival(started: Started) -> None:
    _full()
    live.change({"seamless_when_full_development": "wait", "seamless_updates_development": "seamless"})
    for name in ("dq-dev", "dq-stage2", "dq-stage", "dq-prod"):
        triggers.request_update(name, "push")
    assert [item["instance"] for item in deploy_queue.items()] == ["dq-prod", "dq-stage2", "dq-stage", "dq-dev"]
    assert [deploy_queue.position(n) for n in ("dq-prod", "dq-stage2", "dq-dev")] == [1, 2, 4]
    _full(6)  # room for one: production takes it, the rest keep their order
    assert deploy_queue.dispatch() == ["dq-prod"]
    assert started.names() == ["dq-prod"] and started[0].details["seamless_slot"] is True
    assert [item["instance"] for item in deploy_queue.items()] == ["dq-stage2", "dq-stage", "dq-dev"]
    assert deploy_queue.item_of("dq-stage2")["reason"] == "parallel"  # type: ignore[index]
    started.end("dq-prod")  # type: ignore[attr-defined]
    assert deploy_queue.dispatch() == ["dq-stage2"]


def test_several_pushes_while_waiting_become_one_deploy_of_the_newest_head(started: Started) -> None:
    _full()
    for number in range(3):
        triggers.request_update("dq-prod", f"push {number}")
    assert len(deploy_queue.items()) == 1
    item = deploy_queue.item_of("dq-prod")
    assert item is not None and len(item["pushes"]) == 3
    _full(6)
    assert deploy_queue.dispatch() == ["dq-prod"]
    assert len(started) == 1 and started[0].fn is operations.update_code
    assert started[0].details["queued"]["pushes"] == 3
    assert started[0].details["build"] == "push"
    assert deploy_queue.item_of("dq-prod") is None


def test_a_higher_stage_waiting_for_room_keeps_its_turn(started: Started) -> None:
    _full(4.1)  # 0.9 GB above the headroom: neither fits
    triggers.request_update("dq-prod", "push")
    monitor.STATUS["dq-stage"]["odoo_memory"] = 512 * MB  # a smaller staging would fit, but production is first
    triggers.request_update("dq-stage", "push")
    assert deploy_queue.dispatch() == []
    assert started == []


# ---------------------------------------------------------------- busy instances (the dropped push)


def test_a_push_while_the_instance_is_busy_is_queued_not_dropped(started: Started) -> None:
    """The bug: request_update returned at once when a job ran on the instance (jobs.busy), and start_update when a
    job was queued or running (jobs.unfinished): the push was lost until the next one."""
    triggers.request_update("dq-stage", "first push")
    assert started.names() == ["dq-stage"]
    triggers.request_update("dq-stage", "second push, while the first update runs")
    assert started.names() == ["dq-stage"]
    item = deploy_queue.item_of("dq-stage")
    assert item is not None and item["reason"] == "busy"
    assert deploy_queue.dispatch() == []  # still busy
    started.end("dq-stage")  # type: ignore[attr-defined]
    assert deploy_queue.dispatch() == ["dq-stage"]
    assert started.names() == ["dq-stage", "dq-stage"]
    assert deploy_queue.item_of("dq-stage") is None


def _queued_behind_a_job(monkeypatch: pytest.MonkeyPatch, started: Started, answers: list[list[Any]]) -> Job:
    """A push waits in the queue for dq-stage's job; then BUILD_PREFLIGHT is on and the job ends: the queued update
    starts. The repository check answers `answers` in turn and counts its calls; updating the code is recorded."""
    from sudoo.repos import preflight

    triggers.start_update("dq-stage", "first push", {"build": "push"})
    triggers.start_update("dq-stage", "second push, while the first update runs", {"build": "push"})
    assert deploy_queue.item_of("dq-stage")["reason"] == "busy"  # type: ignore[index]
    live.change({"build_preflight": True})
    checked: list[str] = []

    def check(name: str) -> list[Any]:
        checked.append(name)
        return answers[len(checked) - 1]

    monkeypatch.setattr(preflight, "project_check", check)
    monkeypatch.setattr(operations, "update_code", lambda job, name: job.write(f"updated {name}\n"))
    started.end("dq-stage")  # type: ignore[attr-defined]
    assert deploy_queue.dispatch() == ["dq-stage"]
    assert checked == []  # checked when the job runs, off the admission lock, against the head it deploys
    job = started[-1]
    job.status = "queued"
    jobs._run(job, job.fn, job.args)  # type: ignore[attr-defined]
    assert checked == ["dq-stage"]
    return job


def test_a_queued_update_runs_the_repository_check_again_when_it_starts(
    started: Started, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Phase 3 left it out: an update that waited in the deploy queue started without the pre-deploy checks a fresh
    push goes through (BUILD_PREFLIGHT, triggers._after_preflight)."""
    from sudoo.repos import preflight

    gone = preflight.problem("branch", "The branch main does not exist on GitHub any more.",
                             "Push the branch main again, or delete its instance.")  # fmt: skip
    job = _queued_behind_a_job(monkeypatch, started, [[gone]])
    assert job.status == "failed"
    assert "updated dq-stage" not in "".join(job.log)  # nothing was deployed
    assert job.failure is not None and job.failure["step"] == "Checking the repository before the build"
    assert job.hint == preflight.plain_reason(gone)
    assert any("does not exist on GitHub" in line for line in job.failure.get("lines") or [])  # FAILURE_LOG_LINES
    assert deploy_queue.item_of("dq-stage") is None  # it failed: it does not wait again
    stopped = [entry for entry in audit.latest(limit=20, instance="dq-stage") if not entry["ok"]]
    assert any(entry["event"] == "automatic update stopped (repository check)" for entry in stopped)


def test_a_queued_update_that_passes_the_check_deploys(started: Started, monkeypatch: pytest.MonkeyPatch) -> None:
    job = _queued_behind_a_job(monkeypatch, started, [[]])
    assert job.status == "success"
    assert "updated dq-stage" in "".join(job.log)


def test_a_busy_instance_that_never_takes_seamless_updates_is_queued_too(started: Started) -> None:
    assert not deploy_queue.seamless_wanted("dq-dev")  # development restarts by default
    triggers.request_update("dq-dev", "push")
    triggers.request_update("dq-dev", "push")
    assert deploy_queue.item_of("dq-dev")["reason"] == "busy"  # type: ignore[index]
    started.end("dq-dev")  # type: ignore[attr-defined]
    assert deploy_queue.dispatch() == ["dq-dev"]


def test_the_end_of_a_job_starts_what_waits_for_the_instance(started: Started) -> None:
    triggers.request_update("dq-stage", "push")
    triggers.request_update("dq-stage", "push")
    started.end("dq-stage")  # type: ignore[attr-defined]
    deploy_queue.job_ended(started[0])
    assert started.names() == ["dq-stage", "dq-stage"]


# ---------------------------------------------------------------- when the server stays full


def test_development_restarts_at_once_when_there_is_no_room(started: Started) -> None:
    live.change({"seamless_updates_development": "seamless"})
    _full()
    triggers.request_update("dq-dev", "push")
    assert started.names() == ["dq-dev"]
    assert started[0].details["update_mode"] == "restart" and "room" in started[0].details["restart_reason"]
    assert deploy_queue.item_of("dq-dev") is None


def test_staging_waits_then_restarts_after_the_wait_limit(started: Started) -> None:
    _full()
    triggers.request_update("dq-stage", "push")
    assert deploy_queue.dispatch() == []
    shown = deploy_queue.resource(deploy_queue.item_of("dq-stage") or {})
    assert shown["when_full"] == "wait_then_restart" and shown["restart_at"]
    storage().change(deploy_queue.COLLECTION, "dq-stage",
                     lambda doc: {**(doc or {}), "since": time.time() - 61 * 60})  # fmt: skip
    assert deploy_queue.dispatch() == ["dq-stage"]
    assert started[0].details["update_mode"] == "restart"


def test_production_never_falls_back_to_a_restart_by_itself(started: Started) -> None:
    _full()
    triggers.request_update("dq-prod", "push")
    storage().change(deploy_queue.COLLECTION, "dq-prod", lambda doc: {**(doc or {}), "since": time.time() - 86400})
    assert deploy_queue.dispatch() == []
    assert deploy_queue.resource(deploy_queue.item_of("dq-prod") or {})["restart_at"] is None


def test_update_now_with_a_restart_is_audited(started: Started) -> None:
    _full()
    triggers.request_update("dq-prod", "push")
    job, why = deploy_queue.restart_now("dq-prod", "admin1")
    assert job is not None and why is None
    assert job.details["update_mode"] == "restart" and job.user == "admin1"
    assert deploy_queue.item_of("dq-prod") is None
    entries = audit.latest(limit=20, instance="dq-prod")
    assert any(e["event"] == "update now with a restart" and e["user"] == "admin1" for e in entries)


def test_cancel_takes_the_deploy_out_of_the_queue(started: Started) -> None:
    _full()
    triggers.request_update("dq-prod", "push")
    assert deploy_queue.cancel("dq-prod", "admin1") is True
    assert deploy_queue.item_of("dq-prod") is None and deploy_queue.cancel("dq-prod", "admin1") is False


def test_the_job_takes_a_restart_when_asked() -> None:
    job = Job("dq-stage", "Update", "update", "system")
    job.details = {"update_mode": "restart", "restart_reason": "the server has no room"}
    assert seamless.attempt(job, "dq-stage") is False  # no instance needed: it never looks
    assert job.details["switch"]["mode"] == "restart"
    assert "no room" in job.details["switch"]["fallback_reason"]


# ---------------------------------------------------------------- deploy windows


def test_the_deploy_windows_hold_queued_deploys(started: Started, monkeypatch: pytest.MonkeyPatch) -> None:
    _full()
    triggers.request_update("dq-stage", "push")
    closed = {"status": "closed", "next_opening": "2026-12-15T22:00:00Z", "freeze": None}
    monkeypatch.setattr(deploy_windows, "closed_now", lambda name: closed)
    _full(6)
    assert deploy_queue.dispatch() == []
    assert deploy_queue.item_of("dq-stage")["reason"] == "window"  # type: ignore[index]
    live.change({"deploy_windows_apply_to": "production"})  # only production's queued deploys wait for windows
    assert deploy_queue.dispatch() == ["dq-stage"]


# ---------------------------------------------------------------- the API


def test_the_api_lists_cancels_and_restarts_now(started: Started, admin: Client) -> None:
    client, headers = admin
    _full()
    triggers.request_update("dq-prod", "push")
    triggers.request_update("dq-stage", "push")
    listed = client.get("/api/v1/deploy-queue", headers=headers).get_json()["data"]
    assert [item["instance"] for item in listed] == ["dq-prod", "dq-stage"]
    assert listed[0]["position"] == 1 and listed[0]["reason"] == "room"
    deploy = client.get("/api/v1/instances/dq-prod/deploy", headers=headers).get_json()["data"]
    assert deploy["queue"]["position"] == 1 and deploy["queue"]["needed_bytes"] == 1 * GB
    url = "/api/v1/instances/dq-prod/deploy/restart-now"
    assert client.post(url, json={}, headers=headers).status_code == 400  # production: confirm it
    answer = client.post(url, json={"confirm_production": True}, headers=headers)
    assert answer.status_code == 202 and started[0].details["update_mode"] == "restart"
    assert client.post(url, json={"confirm_production": True}, headers=headers).status_code == 409  # nothing waits
    assert client.delete("/api/v1/instances/dq-stage/deploy/queue", headers=headers).status_code == 204
    assert client.delete("/api/v1/instances/dq-stage/deploy/queue", headers=headers).status_code == 404
    assert client.get("/api/v1/deploy-queue", headers=headers).get_json()["data"] == []


def test_get_latest_code_waits_for_room_like_a_push(started: Started, admin: Client) -> None:
    client, headers = admin
    _full()
    answer = client.post("/api/v1/instances/dq-prod/actions/update", json={}, headers=headers)
    assert answer.status_code == 202
    data = answer.get_json()["data"]
    assert data["kind"] == "deploy" and data["position"] == 1 and started == []
    assert deploy_queue.item_of("dq-prod")["user"] == "admin1"  # type: ignore[index]


# ---------------------------------------------------------------- the build history


def test_the_build_lists_the_commits_it_included_before_itself(tmp_path: Any) -> None:
    from pathlib import Path

    from sudoo.projects import builds

    repo = Path(tmp_path) / "repo"
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    shas = []
    for number in range(4):
        subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm",
                        f"change {number}", "--allow-empty"], check=True)  # fmt: skip
        shas.append(subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True,
                                   check=True).stdout.strip())  # fmt: skip
    found = builds.included_commits(repo, shas[0], shas[3])
    assert [c["full_sha"] for c in found] == shas[1:3]  # oldest first; neither the running nor the built one
    project, branch = "dq-project", "main"
    build = builds.add_entry({"type": "build", "project": project, "branch": branch, "instance": "dq-prod",
                              "status": "success", "commit": None})  # fmt: skip
    builds.record_included(project, branch, build["id"], "dq-prod", found)
    entries = builds.history(project, branch)
    assert [e["type"] for e in entries] == ["build", "commit", "commit"]  # newest first: the build, then them
    included = [e for e in entries if e["type"] == "commit"]
    assert len(included) == len(found) and all(e["status"] == "included" for e in included)
    assert included[0]["result"] == builds.INCLUDED
    builds.forget_project(project)
