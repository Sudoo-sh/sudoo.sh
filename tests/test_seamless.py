"""Seamless updates (instances/seamless.py): the relay for code-only updates, its fallbacks, its failures and the
recovery of a relay a panel stop cut off. Git runs for real on repositories in a temporary folder; Docker never runs
(the engine's candidate, the checks and the gateway's confirmation are replaced and recorded)."""

from __future__ import annotations

import shutil
import socket
import subprocess
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from sudoo import engines
from sudoo.config import live, settings
from sudoo.core import audit, jobs
from sudoo.core.state import STATE
from sudoo.engines.docker import DockerEngine
from sudoo.instances import gateway_link, integrity, monitor, odoo, operations, seamless, store

NAME = "seam"
GIT_USER = ["-c", "user.name=t", "-c", "user.email=t@t"]
MODEL = "from odoo import fields, models\n\n\nclass Thing(models.Model):\n    _name = 'shop.thing'\n    name = fields.Char()\n"


def _git(path: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(path), *GIT_USER, *args], check=True, capture_output=True, text=True).stdout


def _head(path: Path) -> str:
    return _git(path, "rev-parse", "HEAD").strip()


# the real ones, before the world replaces them
WRITE_NEXT_CONFIG = seamless._write_next_config
CHECK_CANDIDATE = seamless.check_candidate


class World:
    """The instance, its GitHub repository (a bare one) and what the replaced steps did."""

    def __init__(self, root: Path) -> None:
        self.origin, self.work = root / "origin.git", root / "work"
        self.addons = store.addons_dir(NAME)
        self.done: list[Any] = []
        self.candidate_fails = False
        self.schema_missing: list[str] = []
        self.confirm = True
        self.start_fails = 0
        self.environment: dict[str, str] = {}
        self.pip_fails = False

    def push(self, relative: str = "shop/models/thing.py", text: str | None = None) -> str:
        path = self.work / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text if text is not None else MODEL.replace("fields.Char()", "fields.Char()  # tidy"))
        _git(self.work, "add", ".")
        _git(self.work, "commit", "-qm", f"change {relative}")
        _git(self.work, "push", "-q", "origin", "main")
        return _head(self.work)

    def kinds(self) -> list[str]:
        return [entry[0] for entry in self.done]


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[World]:
    found = World(tmp_path)
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(found.origin))
    subprocess.run(["git", "clone", "-q", str(found.origin), str(found.work)], check=True, capture_output=True)
    _git(found.work, "checkout", "-q", "-b", "main")
    (found.work / "shop" / "models").mkdir(parents=True)
    (found.work / "shop" / "__manifest__.py").write_text("{'name': 'Shop'}\n")
    (found.work / "shop" / "models" / "thing.py").write_text(MODEL)
    _git(found.work, "add", ".")
    _git(found.work, "commit", "-qm", "first")
    _git(found.work, "push", "-q", "-u", "origin", "main")
    folder = store.folder(NAME)
    folder.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "clone", "-q", str(found.origin), str(found.addons)], check=True, capture_output=True)
    (folder / "config").mkdir()
    (folder / "docker-compose.yml").write_text("services: {}\n")
    (folder / "config" / "odoo.conf").write_text("[options]\ndb_host = db\nmax_cron_threads = 2\n")
    store.write_env(
        NAME,
        {"ODOO_VERSION": "18.0", "EDITION": "community", "DB_NAME": "seam", "GIT_BRANCH": "main", "STAGE": "staging",
         "AUTO_UPDATE": "true", "AUTO_UPGRADE": "true", "AUTO_PAUSE": "false", "DELETE_AFTER_DAYS": "0",
         "ODOO_PORT": "28500", "GATEWAY_PORT": "8500", "CREATED_AT": int(time.time()) - 3600},
    )  # fmt: skip

    def start_candidate(
        self: DockerEngine, job: jobs.Job, name: str, ports: dict[str, int], environment: Any = None
    ) -> None:
        found.done.append(("candidate", _head(seamless.next_addons(name)), dict(ports)))
        found.environment = dict(environment or {})

    def remove_candidate(self: DockerEngine, job: jobs.Job, name: str, checked: bool = False) -> None:
        found.done.append(("remove candidate",))

    def stop(self: DockerEngine, job: jobs.Job, name: str, *services: str, **kw: Any) -> None:
        found.done.append(("stop", services))

    def check(job: jobs.Job, name: str, ports: dict[str, int]) -> None:
        found.done.append(("check",))
        if found.candidate_fails:
            job.write("odoo.modules.registry: Failed to load registry\n")
            raise seamless.CandidateFailed("the new version logged errors while starting")
        if found.schema_missing:
            raise seamless.Fallback(f"new stored fields have no column yet ({', '.join(found.schema_missing)}).")

    def start_odoo(job: jobs.Job, name: str, restart: bool = False, strict: bool = False) -> None:
        found.done.append(("start", _head(store.addons_dir(name))))
        if found.start_fails:
            found.start_fails -= 1
            raise jobs.JobError("Odoo did not answer after it was started")

    def confirm(name: str, generation: int, timeout: float, every: float = 0.5) -> bool:
        found.done.append(("confirm", STATE.get(name).get("deploy", {}).get("serving"), generation))
        return found.confirm

    monkeypatch.setattr(DockerEngine, "start_candidate", start_candidate)
    monkeypatch.setattr(DockerEngine, "remove_candidate", remove_candidate)
    monkeypatch.setattr(DockerEngine, "stop", stop)
    monkeypatch.setattr(seamless, "check_candidate", check)
    monkeypatch.setattr(seamless, "_status_of", lambda port, path, deadline: 200)
    monkeypatch.setattr(seamless, "_write_next_config", lambda job, name: found.done.append(("config",)))
    monkeypatch.setattr(seamless, "_drain", lambda job, name, ports: None)
    monkeypatch.setattr(gateway_link, "confirm", confirm)
    monkeypatch.setattr(operations, "_start_odoo", start_odoo)
    monkeypatch.setattr(operations, "_require_branch", lambda job, name, addons: None)
    monkeypatch.setattr(odoo, "answers", lambda env, timeout=2: True)
    monkeypatch.setattr(integrity, "hardened", lambda name: True)
    monkeypatch.setitem(monitor.STATUS, NAME, {"running": True})
    yield found
    monitor.STATUS.pop(NAME, None)
    shutil.rmtree(folder, ignore_errors=True)
    STATE.remove(NAME)
    live.change(dict.fromkeys(live.overrides()))


def _job(user: str = "admin1") -> jobs.Job:
    return jobs.Job(NAME, "Get latest code", "update", user)


# ---------------------------------------------------------------- the mode


def test_the_mode_follows_the_stage(world: World) -> None:
    assert seamless.mode(NAME) == ("seamless", "server")  # staging
    store.update_env(NAME, STAGE="development")
    assert seamless.mode(NAME) == ("restart", "server")
    live.change({"seamless_updates_development": "seamless"})
    assert seamless.mode(NAME) == ("seamless", "server")
    store.update_env(NAME, STAGE="production")
    live.change({"seamless_updates_production": "restart"})
    assert seamless.mode(NAME) == ("restart", "server")


def test_the_kubernetes_engine_restarts_with_a_note(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    class Other:
        supports_seamless = False

    monkeypatch.setattr(engines, "of", lambda name: Other())
    job = _job()
    assert seamless.attempt(job, NAME) is False
    assert job.details["switch"]["mode"] == "restart"
    assert "does not support seamless updates" in job.details["switch"]["fallback_reason"]
    assert "No seamless update" in job.notes[-1]["text"]


def test_a_stopped_instance_restarts(world: World) -> None:
    monitor.STATUS[NAME] = {"running": False}
    job = _job()
    assert seamless.attempt(job, NAME) is False
    assert "not running" in job.details["switch"]["fallback_reason"]


def test_restart_mode_does_nothing_here(world: World) -> None:
    store.update_env(NAME, STAGE="development")
    job = _job()
    assert seamless.attempt(job, NAME) is False
    assert "switch" not in job.details and not world.done


# ---------------------------------------------------------------- the relay


def test_a_code_only_update_switches_without_a_restart(world: World) -> None:
    before = _head(world.addons)
    target = world.push()
    job = _job()
    assert seamless.attempt(job, NAME) is True
    assert _head(world.addons) == target  # the new code is the instance's own now
    assert _head(seamless.previous_addons(NAME)) == before  # the previous one is kept for a rollback
    assert not seamless.next_addons(NAME).exists()
    assert world.kinds() == [
        "remove candidate", "config", "candidate", "check", "confirm", "stop", "start", "confirm", "remove candidate",
    ]  # fmt: skip
    assert [entry[1] for entry in world.done if entry[0] == "confirm"] == ["candidate", "normal"]
    assert ("start", target) in world.done
    switch = job.details["switch"]
    assert switch["mode"] == "seamless" and switch["downtime_seconds"] == 0.0 and switch["fallback_reason"] is None
    assert [phase["status"] for phase in switch["phases"]] == ["done"] * 5
    assert STATE.get(NAME).get("deploy") is None
    assert STATE.get(NAME)["previous_code"]["commit"] == before
    assert seamless.previous(NAME) is not None
    env = store.read_env(NAME)
    assert env["ODOO_NEXT_PORT"].isdigit() and env["ODOO_NEXT_GEVENT_PORT"].isdigit()
    assert audit.latest(5)[0]["event"] == "switched to new code seamlessly"


def test_the_new_code_clone_is_standalone_and_follows_the_branch(world: World) -> None:
    target = world.push()
    assert seamless.attempt(_job(), NAME)
    shutil.rmtree(seamless.previous_addons(NAME))  # the previous code is removed after its time
    assert _head(world.addons) == target
    assert not (world.addons / ".git" / "objects" / "info" / "alternates").exists()
    assert _git(world.addons, "rev-parse", "@{upstream}").strip() == target
    assert _git(world.addons, "remote", "get-url", "origin").strip() == str(world.origin)
    _git(world.addons, "fsck")


def test_an_update_that_needs_an_upgrade_falls_back(world: World) -> None:
    live.change({"seamless_upgrade_mode_staging": "restart"})  # rehearse_then_hold: test_seamless_upgrade.py
    before = _head(world.addons)
    world.push("shop/views/view.xml", "<odoo/>")
    job = _job()
    assert seamless.attempt(job, NAME) is False
    assert _head(world.addons) == before and not seamless.next_addons(NAME).exists()
    assert "candidate" not in world.kinds()
    switch = job.details["switch"]
    assert switch["mode"] == "restart" and "module upgrade" in switch["fallback_reason"]
    assert "views/view.xml" in switch["fallback_reason"]
    assert STATE.get(NAME).get("deploy") is None


def test_without_auto_upgrade_every_update_is_seamless(world: World) -> None:
    store.update_env(NAME, AUTO_UPGRADE="false")
    target = world.push("shop/views/view.xml", "<odoo/>")
    assert seamless.attempt(_job(), NAME) is True
    assert _head(world.addons) == target


def test_a_missing_column_falls_back(world: World) -> None:
    world.schema_missing = ["shop.thing.code"]
    before = _head(world.addons)
    world.push()
    job = _job()
    assert seamless.attempt(job, NAME) is False
    assert _head(world.addons) == before
    assert "shop.thing.code" in job.details["switch"]["fallback_reason"]
    assert world.kinds()[-1] == "remove candidate"


def test_a_candidate_that_fails_its_checks_fails_the_build(world: World) -> None:
    world.candidate_fails = True
    before = _head(world.addons)
    target = world.push()
    job = _job()
    with pytest.raises(jobs.JobError, match="visitors stayed on"):
        seamless.attempt(job, NAME)
    assert _head(world.addons) == before and not seamless.next_addons(NAME).exists()
    assert "stop" not in world.kinds() and "confirm" not in world.kinds()
    failed = STATE.get(NAME)["update_failed"]
    assert failed["target"] == target and failed["rolled_back"] is True
    assert [phase["status"] for phase in job.details["switch"]["phases"]][:2] == ["done", "failed"]
    assert job.failed_step() == "Checking the new version"
    assert STATE.get(NAME).get("deploy") is None


def test_an_unconfirmed_switch_moves_back_and_falls_back(world: World) -> None:
    world.confirm = False
    before = _head(world.addons)
    world.push()
    job = _job()
    assert seamless.attempt(job, NAME) is False
    assert _head(world.addons) == before
    assert [entry[1] for entry in world.done if entry[0] == "confirm"] == ["candidate", "normal"]
    assert "did not confirm" in job.details["switch"]["fallback_reason"]
    assert "stop" not in world.kinds()


def test_a_failure_after_the_switch_puts_the_previous_code_back(world: World) -> None:
    world.start_fails = 1
    before = _head(world.addons)
    target = world.push()
    job = _job()
    with pytest.raises(jobs.JobError, match="visitors stayed on"):
        seamless.attempt(job, NAME)
    assert _head(world.addons) == before  # swapped back
    assert ("start", target) in world.done and ("start", before) in world.done
    assert [entry[1] for entry in world.done if entry[0] == "confirm"] == ["candidate", "normal"]
    assert STATE.get(NAME).get("deploy") is None


def test_an_automatic_update_skips_a_commit_that_failed(world: World) -> None:
    target = world.push()
    STATE.update(NAME, update_failed={"target": target})
    assert seamless.attempt(_job("system"), NAME) is False
    assert "candidate" not in world.kinds()


def test_nothing_new_leaves_it_to_the_usual_update(world: World) -> None:
    assert seamless.attempt(_job(), NAME) is False
    assert "switch" in _job().details or not world.done


def test_update_code_ends_after_a_seamless_update(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    called: list[str] = []
    monkeypatch.setattr(seamless, "attempt", lambda job, name: called.append(name) or True)
    monkeypatch.setattr(operations, "_paused", lambda name: False)
    operations.update_code(_job(), NAME)
    assert called == [NAME]
    assert world.kinds() == []  # no restart


# ---------------------------------------------------------------- rollback and recovery


def test_rolling_the_code_back_is_a_relay_too(world: World) -> None:
    before = _head(world.addons)
    target = world.push()
    assert seamless.attempt(_job(), NAME)
    world.done.clear()
    seamless.rollback_code(_job(), NAME)
    assert _head(world.addons) == before
    assert _head(seamless.previous_addons(NAME)) == target
    assert "candidate" in world.kinds() and "stop" in world.kinds()
    assert STATE.get(NAME)["code_rolled_back"]["target"] == target
    assert store.read_env(NAME)["AUTO_UPGRADE"] == "true"


def test_no_rollback_after_its_time(world: World) -> None:
    world.push()
    assert seamless.attempt(_job(), NAME)
    STATE.update(NAME, previous_code={**STATE.get(NAME)["previous_code"], "until": time.time() - 1})
    assert seamless.previous(NAME) is None
    with pytest.raises(jobs.JobError):
        seamless.rollback_code(_job(), NAME)
    seamless.prune()
    assert not seamless.previous_addons(NAME).exists()


def test_recovery_after_the_folders_swapped(world: World) -> None:
    target = world.push()
    _git(world.addons, "fetch", "-q", "origin")
    seamless._clone_target(_job(), NAME, target)
    seamless.swap_in(NAME)
    STATE.update(NAME, deploy={"phase": "finishing", "serving": "candidate", "swapped": True, "generation": 3})
    assert seamless.interrupted() == [NAME]
    seamless.resume(_job("system"), NAME)
    assert ("start", target) in world.done
    assert [entry[1] for entry in world.done if entry[0] == "confirm"] == ["normal"]
    assert STATE.get(NAME).get("deploy") is None and seamless.interrupted() == []


def test_recovery_before_the_switch_keeps_the_previous_code(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    before = _head(world.addons)
    target = world.push()
    _git(world.addons, "fetch", "-q", "origin")
    seamless._clone_target(_job(), NAME, target)
    STATE.update(NAME, deploy={"phase": "checking", "serving": "normal", "swapped": False, "generation": 1})
    monkeypatch.setattr(odoo, "responds", lambda port, timeout=2, host="127.0.0.1": False)
    seamless.resume(_job("system"), NAME)
    assert _head(world.addons) == before and not seamless.next_addons(NAME).exists()
    assert world.kinds()[-1] == "remove candidate"


def test_recovery_finishes_when_the_candidate_still_serves(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    target = world.push()
    _git(world.addons, "fetch", "-q", "origin")
    seamless._clone_target(_job(), NAME, target)
    STATE.update(NAME, deploy={"phase": "switched", "serving": "candidate", "swapped": False, "generation": 2})
    monkeypatch.setattr(odoo, "responds", lambda port, timeout=2, host="127.0.0.1": True)
    seamless.resume(_job("system"), NAME)
    assert _head(world.addons) == target
    assert "stop" in world.kinds()


# ---------------------------------------------------------------- integrity and checks


def test_the_candidate_is_no_stranger_while_a_deploy_names_it(world: World) -> None:
    container = f"{odoo.candidate_project(NAME)}-odoo-1"
    containers = {
        container: {"Config": {"Labels": {odoo.LABEL_INSTANCE: NAME}}, "State": {"Running": True}},
    }
    assert integrity._strangers(NAME, containers, None) == [container]
    STATE.update(NAME, deploy={"phase": "checking"})
    assert integrity._strangers(NAME, containers, None) == []


def test_log_problems() -> None:
    log = (
        "2026-12-17 10:00:00,000 1 INFO seam odoo.modules.loading: 12 modules loaded\n"
        "2026-12-17 10:00:01,000 1 ERROR seam odoo.modules.registry: Failed to load registry\n"
        "2026-12-17 10:00:02,000 1 WARNING seam odoo.http: slow\n"
        "Traceback (most recent call last):\n"
    )
    found = seamless.log_problems(log)
    assert len(found) == 2 and "Failed to load registry" in found[0]
    assert seamless.log_problems("2026-12-17 10:00:00,000 1 INFO seam odoo.service.server: HTTP running\n") == []


def test_websocket_handshake() -> None:
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]

    def answer() -> None:
        conn, _ = server.accept()
        conn.recv(4096)
        conn.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n\r\n")
        conn.close()

    threading.Thread(target=answer, daemon=True).start()
    assert seamless.websocket_answers(port)
    server.close()
    assert not seamless.websocket_answers(port, timeout=1)


def test_schema_check_reads_the_shells_answer(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[list[str]] = []

    def run(cmd: list[str], text: str, timeout: float) -> str:
        asked.append(cmd)
        assert "SUDOO_SCHEMA" in text
        return 'noise\nSUDOO_SCHEMA=["shop.thing.code"]\n'

    monkeypatch.setattr(seamless, "run_with_input", run)
    assert seamless.schema_missing(_job(), NAME) == ["shop.thing.code"]
    assert asked[0][:3] == ["docker", "exec", "-i"] and "shell" in asked[0]
    monkeypatch.setattr(seamless, "run_with_input", lambda cmd, text, timeout: "nothing")
    with pytest.raises(seamless.CandidateFailed):
        seamless.schema_missing(_job(), NAME)


def test_the_candidates_compose_document() -> None:
    folder = store.folder(NAME)
    spec = {
        "name": f"odoo-{NAME}",
        "services": {
            "db": {"image": "postgres:16", "restart": "unless-stopped", "init": True, "read_only": True,
                   "security_opt": ["no-new-privileges:true"], "cap_drop": ["ALL"], "cap_add": list(odoo.DB_CAPABILITIES),
                   "volumes": ["db-data:/var/lib/postgresql/data"], "networks": ["backend"], "labels": {}},
            "odoo": {"image": "odoo:18.0@sha256:abc", "restart": "unless-stopped", "init": True, "read_only": True,
                     "security_opt": ["no-new-privileges:true"], "cap_drop": ["ALL"],
                     "labels": {odoo.LABEL_INSTANCE: NAME, odoo.LABEL_HASH: "x"},
                     "volumes": ["odoo-data:/var/lib/odoo", f"{folder / 'config'}:/etc/odoo:ro",
                                 f"{folder / 'addons'}:{odoo.CUSTOM_ADDONS_MOUNT}:ro"],
                     "networks": ["backend", "default"], "depends_on": ["db"],
                     "ports": ["127.0.0.1:28500:8069", "127.0.0.1:28501:8072"]},
        },
    }  # fmt: skip
    found = odoo.candidate_spec(NAME, spec, odoo_port=28600, websocket_port=28601)
    service = found["services"]["odoo"]
    assert found["name"] == f"odoo-{NAME}_next" and set(found["services"]) == {"odoo"}
    assert service["ports"] == ["127.0.0.1:28600:8069", "127.0.0.1:28601:8072"]
    assert f"{folder / 'addons.next'}:{odoo.CUSTOM_ADDONS_MOUNT}:ro" in service["volumes"]
    assert f"{folder / 'config.next'}:/etc/odoo:ro" in service["volumes"]
    assert service["restart"] == "no" and "depends_on" not in service
    assert service["labels"][odoo.CANDIDATE_LABEL] == "candidate" and odoo.LABEL_HASH not in service["labels"]
    assert found["networks"]["backend"] == {"external": True, "name": f"odoo-{NAME}_backend"}
    assert found["volumes"]["odoo-data"] == {"external": True, "name": f"odoo-{NAME}_odoo-data"}
    assert spec["services"]["odoo"]["ports"][0] == "127.0.0.1:28500:8069"  # the instance's own is not changed
    spec["services"]["odoo"]["volumes"].append("/etc:/mnt/etc:ro")
    with pytest.raises(odoo.UnsafeCompose):
        odoo.candidate_spec(NAME, spec, odoo_port=28600, websocket_port=None)


def test_settings_defaults() -> None:
    assert settings.seamless_updates_production == "seamless"
    assert settings.seamless_updates_staging == "seamless"
    assert settings.seamless_updates_development == "restart"
    assert settings.seamless_health_timeout_seconds == 300 and settings.seamless_drain_seconds == 60
    assert settings.seamless_schema_check == "on" and settings.seamless_upgrade_detection == "safe"
    assert settings.seamless_backup_code_only == "off" and settings.seamless_keep_previous_hours == 24


# ---------------------------------------------------------------- the API and the build option


def test_the_api_shows_the_deploy_and_refuses_a_rollback_without_previous_code(
    world: World, admin: tuple[Any, dict[str, str]]
) -> None:
    client, headers = admin
    data = client.get(f"/api/v1/instances/{NAME}/deploy", headers=headers).get_json()["data"]
    assert data["mode"] == "seamless" and data["mode_source"] == "server" and data["engine_supports"] is True
    assert data["deploy"] is None and data["previous_code"] is None
    answer = client.post(f"/api/v1/instances/{NAME}/actions/rollback-code", json={}, headers=headers)
    assert answer.status_code == 409 and "previous code" in answer.get_json()["detail"]
    STATE.update(NAME, deploy={"phase": "checking", "serving": "normal", "target": "abc", "before": "def"})
    data = client.get(f"/api/v1/instances/{NAME}/deploy", headers=headers).get_json()["data"]
    assert data["deploy"]["phase"] == "checking" and data["deploy"]["target"] == "abc"


def test_update_mode_is_a_build_option() -> None:
    from sudoo.projects import build_options

    assert build_options.clean("update_mode", "seamless") == "seamless"
    with pytest.raises(ValueError):
        build_options.clean("update_mode", "fast")
    project = {
        "id": "p",
        "options": {},
        "branches": {"main": {"stage": "staging", "options": {"update_mode": "restart"}}},
    }
    assert build_options.effective(project, "main", "staging")["update_mode"] == "restart"
    assert build_options.effective(project, "other", "staging")["update_mode"] == "server"


def test_jobs_and_builds_show_the_switch(world: World) -> None:
    from sudoo.web.v1 import resources
    from sudoo.web.v1.project_build_history import switch_resource

    job = _job()
    assert resources.job_resource(job)["switch"] is None and resources.current_job(job)["switch"] is None
    seamless.Switch(job, NAME).enter("preparing")
    shown = resources.job_resource(job)["switch"]
    assert shown["mode"] == "seamless" and shown["phase"] == "preparing"
    assert [p["id"] for p in shown["phases"]] == list(seamless.PHASES)
    assert shown["phases"][0]["status"] == "running" and shown["phases"][1]["status"] == "pending"
    assert resources.current_job(job)["switch"] == shown
    assert switch_resource(None) is None
    assert switch_resource({"mode": "odd", "phases": "x", "downtime_seconds": "1"}) == {
        "mode": "restart",
        "phase": None,
        "phases": [],
        "downtime_seconds": None,
        "fallback_reason": None,
        "estimate_seconds": None,
    }


def test_the_new_configuration_is_owned_and_protected_as_the_running_one(world: World) -> None:
    import os

    from sudoo.instances import integrity as integrity_module

    config = store.folder(NAME) / "config"
    os.chmod(config, 0o751)
    os.chmod(config / "odoo.conf", 0o640)
    (world.addons / "shop").mkdir(exist_ok=True)
    seamless._clone_target(_job(), NAME, _head(world.addons))
    original = integrity_module.rewrite_if_changed
    integrity_module.rewrite_if_changed = lambda name: None
    try:
        WRITE_NEXT_CONFIG(_job(), NAME)
    finally:
        integrity_module.rewrite_if_changed = original
    written = seamless.next_config(NAME) / "odoo.conf"
    assert seamless.next_config(NAME).stat().st_mode & 0o777 == 0o751  # as config/, whatever the panel set
    assert written.stat().st_mode & 0o777 == 0o640 and written.stat().st_uid == (config / "odoo.conf").stat().st_uid
    text = written.read_text()
    assert "max_cron_threads = 0" in text and "db_host = db" in text


def test_a_candidate_that_stops_is_reported_with_its_log(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(odoo, "responds", lambda port, timeout=2, host="127.0.0.1": False)
    monkeypatch.setattr(DockerEngine, "candidate_running", lambda self, name, service: False)
    monkeypatch.setattr(seamless, "candidate_log", lambda name: "grep: /etc/odoo/odoo.conf: Permission denied\n")
    job = _job()
    with pytest.raises(seamless.CandidateFailed, match="stopped while starting"):
        CHECK_CANDIDATE(job, NAME, {"ODOO_NEXT_PORT": 28600, "ODOO_NEXT_GEVENT_PORT": 28601})
    assert "Permission denied" in "".join(job.log)


# ---------------------------------------------------------------- the new code's Python requirements


@pytest.fixture
def pip(world: World, monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """The one-off containers of instances/python_requirements.py, recorded (mode, key) in world.done; pip fails
    while world.pip_fails is set. The Python user folder of the image is a fixed answer."""
    from sudoo.instances import python_requirements

    calls: list[tuple[str, str]] = []

    def run(job: jobs.Job, name: str, mode: str, prepared: python_requirements.Prepared) -> None:
        calls.append((mode, prepared.key))
        world.done.append(("pip " + mode, prepared.key))
        if mode == "install" and world.pip_fails:
            job.write("ERROR: Could not find a version that satisfies the requirement nosuchlib==9.9\n")
            job.write("ERROR: No matching distribution found for nosuchlib==9.9\n")
            raise jobs.JobError("the command failed")

    monkeypatch.setattr(python_requirements, "_run", run)
    monkeypatch.setattr(seamless, "user_site", lambda job, name: "/var/lib/odoo/.local/lib/python3.12/site-packages")
    return calls


def _requirements_key(text: str) -> str:
    """The key python_requirements gives a checkout whose only requirements.txt holds `text`."""
    from sudoo.instances import python_requirements

    folder = store.folder(NAME) / "keyed"
    folder.mkdir(exist_ok=True)
    (folder / "requirements.txt").write_text(text + "\n")
    try:
        found = python_requirements.check(folder, python_requirements.collect(folder))
    finally:
        shutil.rmtree(folder)
    return python_requirements.key_of(found, python_requirements._image(NAME))


def test_requirements_unchanged_change_nothing(world: World, pip: list[tuple[str, str]]) -> None:
    world.push()  # no requirements.txt before or after
    job = _job()
    assert seamless.attempt(job, NAME) is True
    assert pip == [] and world.environment == {}
    assert "Installing Python requirements" not in [step["title"] for step in job.steps]


def test_new_requirements_are_used_by_the_candidate_alone_until_finishing(
    world: World, pip: list[tuple[str, str]]
) -> None:
    target = world.push("requirements.txt", "phonenumbers==8.13.0\n")
    key = _requirements_key("phonenumbers==8.13.0")
    job = _job()
    assert seamless.attempt(job, NAME) is True
    assert _head(world.addons) == target
    # installed beside the running set before the candidate starts, made active only once the old Odoo stopped
    kinds = world.kinds()
    assert kinds.index("pip install") < kinds.index("candidate") < kinds.index("stop") < kinds.index("pip activate")
    assert kinds.index("pip activate") < kinds.index("start")
    assert pip == [("install", key), ("activate", key)]
    assert world.environment == {
        "PYTHONUSERBASE": f"/var/lib/odoo/.local/sudoo-requirements/{key}",
        "PYTHONPATH": "/var/lib/odoo/.local/lib/python3.12/site-packages",
    }
    assert STATE.get(NAME)["python_requirements"] == {"key": key, "files": ["requirements.txt"]}
    assert "Installing Python requirements" in [step["title"] for step in job.steps]
    assert STATE.get(NAME).get("deploy") is None


def test_the_same_requirements_are_not_switched(world: World, pip: list[tuple[str, str]]) -> None:
    key = _requirements_key("phonenumbers==8.13.0")
    (world.work / "requirements.txt").write_text("phonenumbers==8.13.0\n")
    _git(world.work, "add", ".")
    _git(world.work, "commit", "-qm", "requirements")
    _git(world.work, "push", "-q", "origin", "main")
    _git(world.addons, "pull", "-q")
    STATE.update(NAME, python_requirements={"key": key, "files": ["requirements.txt"]})
    world.push()
    assert seamless.attempt(_job(), NAME) is True
    assert pip == [("install", key)]  # found installed already; the running set stays active
    assert world.environment == {}


def test_requirements_removed_from_the_code_are_dropped_at_finishing(world: World, pip: list[tuple[str, str]]) -> None:
    STATE.update(NAME, python_requirements={"key": "abc123", "files": ["requirements.txt"]})
    world.push()
    job = _job()
    assert seamless.attempt(job, NAME) is True
    assert pip == [("activate", "none")]
    assert world.environment["PYTHONUSERBASE"] == "/var/lib/odoo/.local/sudoo-requirements/none"
    assert "Removing Python requirements no longer in the code" in [step["title"] for step in job.steps]
    assert STATE.get(NAME)["python_requirements"]["key"] == "none"


def test_a_pip_failure_fails_before_the_switch(world: World, pip: list[tuple[str, str]]) -> None:
    from sudoo.core import failure

    world.pip_fails = True
    before = _head(world.addons)
    target = world.push("requirements.txt", "nosuchlib==9.9\n")
    job = _job()
    with pytest.raises(jobs.JobError, match="installing the Python requirements.*visitors stayed on"):
        seamless.attempt(job, NAME)
    assert _head(world.addons) == before and not seamless.next_addons(NAME).exists()
    assert "candidate" not in world.kinds() and "confirm" not in world.kinds() and "stop" not in world.kinds()
    assert pip == [("install", _requirements_key("nosuchlib==9.9"))]  # never made active
    assert STATE.get(NAME)["update_failed"]["target"] == target
    assert job.failed_step() == "Installing Python requirements"
    assert failure.extract("".join(job.log))["kind"] == "requirements"
    assert STATE.get(NAME).get("deploy") is None and STATE.get(NAME).get("python_requirements") is None


def test_a_refused_requirement_fails_before_the_switch(world: World, pip: list[tuple[str, str]]) -> None:
    before = _head(world.addons)
    world.push("requirements.txt", "-e ./local\n")
    with pytest.raises(jobs.JobError, match="installing the Python requirements"):
        seamless.attempt(_job(), NAME)
    assert _head(world.addons) == before and pip == [] and "candidate" not in world.kinds()


def test_switched_off_requirements_are_not_installed(world: World, pip: list[tuple[str, str]]) -> None:
    live.change({"install_python_requirements": False})
    world.push("requirements.txt", "phonenumbers==8.13.0\n")
    job = _job()
    assert seamless.attempt(job, NAME) is True
    assert pip == [] and world.environment == {}
    assert any("requirements.txt was not installed" in note["text"] for note in job.notes)


def test_putting_the_previous_code_back_makes_the_previous_set_active(world: World, pip: list[tuple[str, str]]) -> None:
    world.start_fails = 1
    STATE.update(NAME, python_requirements={"key": "old456", "files": ["requirements.txt"]})
    before = _head(world.addons)
    world.push("requirements.txt", "phonenumbers==8.13.0\n")
    key = _requirements_key("phonenumbers==8.13.0")
    with pytest.raises(jobs.JobError, match="visitors stayed on"):
        seamless.attempt(_job(), NAME)
    assert _head(world.addons) == before
    assert pip == [("install", key), ("activate", key), ("activate", "old456")]
    assert STATE.get(NAME)["python_requirements"] == {"key": "old456", "files": ["requirements.txt"]}


def test_recovery_after_the_swap_makes_the_new_set_active(world: World, pip: list[tuple[str, str]]) -> None:
    target = world.push()
    _git(world.addons, "fetch", "-q", "origin")
    seamless._clone_target(_job(), NAME, target)
    seamless.swap_in(NAME)
    STATE.update(NAME, deploy={"phase": "finishing", "serving": "candidate", "swapped": True, "generation": 3,
                               "requirements": {"key": "new789", "files": ["requirements.txt"], "previous": "none",
                                                "previous_files": []}})  # fmt: skip
    seamless.resume(_job("system"), NAME)
    assert pip == [("activate", "new789")]
    assert world.kinds().index("pip activate") < world.kinds().index("start")


def test_the_candidates_environment_is_added_to_its_own() -> None:
    folder = store.folder(NAME)
    spec = {
        "name": f"odoo-{NAME}",
        "services": {
            "db": {"image": "postgres:16", "restart": "unless-stopped", "init": True, "read_only": True,
                   "security_opt": ["no-new-privileges:true"], "cap_drop": ["ALL"], "cap_add": list(odoo.DB_CAPABILITIES),
                   "volumes": ["db-data:/var/lib/postgresql/data"], "networks": ["backend"], "labels": {}},
            "odoo": {"image": "odoo:18.0@sha256:abc", "restart": "unless-stopped", "init": True, "read_only": True,
                     "security_opt": ["no-new-privileges:true"], "cap_drop": ["ALL"], "labels": {},
                     "environment": {"HOST": "db", "USER": "odoo", "PASSWORD": "secret"},
                     "volumes": ["odoo-data:/var/lib/odoo", f"{folder / 'config'}:/etc/odoo:ro",
                                 f"{folder / 'addons'}:{odoo.CUSTOM_ADDONS_MOUNT}:ro"],
                     "networks": ["backend", "default"], "ports": ["127.0.0.1:28500:8069"]},
        },
    }  # fmt: skip
    found = odoo.candidate_spec(NAME, spec, odoo_port=28600, websocket_port=None, environment={"PYTHONUSERBASE": "/x"})
    assert found["services"]["odoo"]["environment"] == {
        "HOST": "db", "USER": "odoo", "PASSWORD": "secret", "PYTHONUSERBASE": "/x",
    }  # fmt: skip
    assert "PYTHONUSERBASE" not in spec["services"]["odoo"]["environment"]  # the instance's own is not changed
    plain = odoo.candidate_spec(NAME, spec, odoo_port=28600, websocket_port=None)
    assert plain["services"]["odoo"]["environment"] == spec["services"]["odoo"]["environment"]


# ---------------------------------------------------------------- the failure keeps its lines (FAILURE_LOG_LINES)


def _ended(job: jobs.Job) -> None:
    deadline = time.time() + 10
    while job.status in ("queued", "running") or (job.status == "failed" and job.failure is None):
        assert time.time() < deadline, job.status
        time.sleep(0.02)


def test_a_failed_candidate_keeps_its_log_lines(world: World) -> None:
    world.candidate_fails = True
    world.push()
    job = jobs.start(NAME, "Get latest code", "update", lambda job: seamless.attempt(job, NAME), user="admin1")
    _ended(job)
    assert job.status == "failed" and job.failure["step"] == "Checking the new version"
    assert any("Failed to load registry" in line for line in job.failure["lines"])
    assert "visitors stayed on" in job.hint


def test_a_requirements_failure_keeps_pips_lines(world: World, pip: list[tuple[str, str]]) -> None:
    world.pip_fails = True
    world.push("requirements.txt", "nosuchlib==9.9\n")
    job = jobs.start(NAME, "Get latest code", "update", lambda job: seamless.attempt(job, NAME), user="admin1")
    _ended(job)
    assert job.status == "failed" and job.failure["step"] == "Installing Python requirements"
    assert job.failure["kind"] == "requirements"
    assert any("No matching distribution found for nosuchlib" in line for line in job.failure["lines"])
    assert "candidate" not in world.kinds()
