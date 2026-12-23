"""What the panel tells Docker and Kubernetes for an Odoo instance, byte for byte: the Compose files and their hash, the
panel's record of them, the Kubernetes objects, and every command the engines build (docs/FRAMEWORKS.md, section 7).

These files are the proof that the work on the engines changes nothing for instances that exist: a Compose file with
one other character has another hash, and Compose would then replace the containers of every instance.

The commands are taken where the panel uses them (a restore, a rehearsal, reading the log), not from the engine's
methods, so this file does not change when the methods do.

The expected results are in tests/golden/engines/. Nothing rewrites them: a test that fails puts what it got in its
temporary folder and names it. A change that is meant to alter one is not a refactoring; it replaces the file by hand, in
a change of its own that says what happens to the instances that run.
"""

from __future__ import annotations

import difflib
import itertools
import json
import re
import shutil
import subprocess
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from tests.test_kubernetes_engine import FakeApi

from sudoo import engines
from sudoo.config import live, settings
from sudoo.core import jobs
from sudoo.core.state import STATE
from sudoo.engines import docker
from sudoo.engines.kubernetes import cli, engine
from sudoo.instances import (
    backups,
    gateway,
    integrity,
    logs,
    monitor,
    odoo,
    operations,
    resources,
    seamless,
    seamless_upgrade,
    store,
)

GOLDEN = Path(__file__).with_name("golden") / "engines"
NAME, DB = "goldie", "goldie"
ENTERPRISE = Path("/srv/enterprise/18.0")
ENV = {
    "ODOO_VERSION": "18.0", "EDITION": "community", "ODOO_PORT": 28100, "ODOO_GEVENT_PORT": 28101,
    "GATEWAY_PORT": 8100, "DB_NAME": DB, "DB_PASSWORD": "s3cret$pw", "GIT_BRANCH": "main", "STAGE": "development",
    "INSTANCE_ID": "0" * 32, "CREATED_AT": 1_800_000_000,
}  # fmt: skip
CONF = "[options]\ndb_host = db\ndb_password = s3cret$pw\n\n"
REFS = {"ODOO_IMAGE_REF": "odoo:18.0@sha256:" + "1" * 64, "DB_IMAGE_REF": "postgres:16@sha256:" + "2" * 64}


@pytest.fixture
def expect(tmp_path: Path) -> Callable[[str, Any], None]:
    """Compare a result with its golden file. Folders of this run and the command line's interpreter are replaced by
    fixed names first; nothing else is."""

    def compare(name: str, found: Any) -> None:
        text = found if isinstance(found, str) else json.dumps(found, indent=1, ensure_ascii=False) + "\n"
        text = _placed(text)
        path = GOLDEN / name
        wanted = path.read_text(encoding="utf-8") if path.exists() else ""
        if text != wanted:
            got = tmp_path / name
            got.write_text(text, encoding="utf-8")
            lines = difflib.unified_diff(wanted.splitlines(), text.splitlines(), "expected", "found", lineterm="", n=1)
            pytest.fail(f"{name} is not what it was; what was found is in {got}\n" + "\n".join(list(lines)[:60]))

    return compare


def _placed(text: str) -> str:
    return text.replace(str(settings.instances_dir), "/srv/sudoo/instances").replace(engine.CLI[0], "<python>")


@pytest.fixture(params=["docker", "kubernetes"])
def kind(request: pytest.FixtureRequest) -> str:
    return str(request.param)


@pytest.fixture(autouse=True)
def instance(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    folder = store.folder(NAME)
    (folder / "config").mkdir(parents=True)
    (folder / "addons").mkdir()
    settings.backups_dir.mkdir(parents=True, exist_ok=True)
    store.write_env(NAME, ENV)
    store.config_file(NAME).write_text(CONF)
    monkeypatch.setattr(integrity, "pin_images", lambda job, name, pull: store.update_env(name, **REFS) or REFS)
    monkeypatch.setattr(integrity, "odoo_user", lambda reference: "100:101")
    monkeypatch.setattr(integrity, "isolated_networks", lambda: True)
    monkeypatch.setattr(integrity, "_image", lambda ref: {"Id": f"id of {ref}", "RepoDigests": []})
    monkeypatch.setattr(resources, "cores", lambda: 8)
    yield
    shutil.rmtree(folder, ignore_errors=True)
    integrity.forget(NAME)
    STATE.remove(NAME)
    monitor.STATUS.pop(NAME, None)
    monitor.HISTORY.pop(NAME, None)
    live.change(dict.fromkeys(live.overrides()))


class RecordingJob(jobs.Job):
    """A job that keeps its commands instead of running them."""

    def __init__(self) -> None:
        super().__init__(NAME, "Test", "test", "admin1")
        self.commands: list[list[str]] = []

    def run(self, cmd: list[str], *args: Any, **options: Any) -> None:
        self.commands.append(cmd)

    def run_unchecked(self, cmd: list[str], *args: Any, **options: Any) -> int:
        self.commands.append(cmd)
        return 0


def _apply(**env: Any) -> dict[str, Any]:
    store.update_env(NAME, **env)
    integrity.apply(jobs.Job(NAME, "Test", "test", "admin1"), NAME)
    found = integrity.record(NAME)
    assert found is not None
    return found


# ---------------------------------------------------------------- Compose files

LIMITS = {
    "production_odoo_workers": 2, "production_odoo_memory_limit": "2g", "production_odoo_cpu_limit": 1.5,
    "production_db_memory_limit": "1g", "production_db_max_connections": 80,
}  # fmt: skip
CASES: dict[str, dict[str, Any]] = {
    "community": {},
    "staging": {"STAGE": "staging"},
    "production": {"STAGE": "production"},
    "enterprise": {"EDITION": "enterprise", "ENTERPRISE_FOLDER": str(ENTERPRISE)},
    "limits": {"STAGE": "production"},
    "shared-network": {},  # Docker before 28 cannot keep the server off an internal network
}


def _hashes(spec: dict[str, Any]) -> str:
    """The hash the instance would have in a fixed folder: this run's folder is part of the hashed text."""
    return odoo.config_hash(json.loads(_placed(json.dumps(spec))))


@pytest.mark.parametrize("case", CASES)
def test_the_compose_file_and_its_hash(
    case: str, expect: Callable[[str, Any], None], monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo import addons

    monkeypatch.setattr(addons, "owns", lambda path: path == ENTERPRISE)
    if case == "limits":
        live.change(LIMITS)
    if case == "shared-network":
        monkeypatch.setattr(integrity, "isolated_networks", lambda: False)
    found = _apply(**CASES[case])
    text = (store.folder(NAME) / "docker-compose.yml").read_text()
    assert text == found["compose"] == odoo.compose_text(found["spec"])
    labels = {service["labels"][odoo.LABEL_HASH] for service in found["spec"]["services"].values()}
    assert labels == {found["hash"]} == {odoo.config_hash(found["spec"])}
    text = text.replace(found["hash"], _hashes(found["spec"]))
    expect(f"compose-{case}.yml", text)


def test_the_candidate_s_compose_file(expect: Callable[[str, Any], None]) -> None:
    live.change(LIMITS)
    _apply(STAGE="production")
    engines.of(NAME).write_candidate(NAME, {"odoo": 28600, "websocket": 28601}, {"PYTHONUSERBASE": "/x"})
    expect("compose-candidate.yml", (store.folder(NAME) / docker.CANDIDATE_COMPOSE).read_text())


def test_the_panel_s_record(expect: Callable[[str, Any], None]) -> None:
    """What the integrity check compares the containers with: a release that reads or writes it otherwise would report
    every instance as changed."""
    found = _apply()
    found["applied_at"] = 0
    assert set(found["files"]) == {"docker-compose.yml", "config/odoo.conf", ".env"}
    found["files"] = dict.fromkeys(found["files"], "sha256")
    fixed = _hashes(found["spec"])
    expect("record.json", json.dumps(found, indent=1, sort_keys=True).replace(found["hash"], fixed) + "\n")


# ---------------------------------------------------------------- Kubernetes objects


@pytest.fixture
def cluster(monkeypatch: pytest.MonkeyPatch) -> FakeApi:
    found = FakeApi()
    monkeypatch.setattr(engine, "api", lambda: found)
    monkeypatch.setattr(engine, "wait", lambda what, check, timeout, every=1.0: check())
    engine.write_record(NAME, addons=engine._addons_fingerprint(store.addons_dir(NAME)))  # nothing to copy
    store.update_env(NAME, ENGINE="kubernetes")
    return found


@pytest.mark.parametrize("workers", [0, 2])
def test_the_kubernetes_objects(workers: int, cluster: FakeApi, expect: Callable[[str, Any], None]) -> None:
    store.update_env(NAME, ODOO_WORKERS=workers)
    engines.of(NAME).apply(RecordingJob(), NAME)
    expect(f"kubernetes-{'workers' if workers else 'objects'}.json", list(cluster.objects.values()))


def test_the_kubernetes_runner(
    cluster: FakeApi, expect: Callable[[str, Any], None], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli.secrets, "token_hex", lambda size: "0" * 2 * size)
    pod = {"metadata": {"name": "runner"}, "status": {"phase": "Running"}}
    monkeypatch.setattr(cluster, "list", lambda kind, namespace=None, selector="": [pod])
    with cli.Runner(cluster, NAME) as name:  # type: ignore[arg-type]
        assert name == "runner"
    expect("kubernetes-runner.json", cluster.created)


def test_what_the_monitor_reads_from_kubernetes(
    cluster: FakeApi, expect: Callable[[str, Any], None], monkeypatch: pytest.MonkeyPatch
) -> None:
    kube = engines.of(NAME)
    kube.apply(RecordingJob(), NAME)
    for replaced, value in {
        "capture": "", "_container_figures": {}, "_host_memory": (16 * 1024**3, 1024**3), "_host_cpu_percent": 0.0,
        "_host_uptime": 1, "_git_details": ("", ""), "disk_usage": {}, "panel_footprint": {},
    }.items():  # fmt: skip
        monkeypatch.setattr(monitor, replaced, lambda *a, _value=value, **k: _value)
    monkeypatch.setattr(monitor.containers, "look", dict)  # no container of Docker's
    monkeypatch.setattr(monitor.odoo, "answers", lambda env: True)
    monkeypatch.setattr(monitor.store, "names", lambda: [NAME])
    monkeypatch.setattr(monitor.metrics, "sample", lambda host, usage, panel=None: None)
    monkeypatch.setattr(monitor.os, "cpu_count", lambda: 4)
    found = {}
    for services in ((), ("db",), ("odoo",), ("db", "odoo")):
        kube.stop(RecordingJob(), NAME)
        if services:
            kube.up(RecordingJob(), NAME, *services)
        monitor.collect()
        status = dict(monitor.STATUS[NAME])
        status["uptime"] = re.sub(r"\d+", "N", status["uptime"])
        found["+".join(services) or "stopped"] = status
    expect("kubernetes-monitor.json", found)


# ---------------------------------------------------------------- commands


def _use(kind: str) -> None:
    if kind == "docker":
        _apply()
        shutil.copytree(store.folder(NAME) / "config", store.folder(NAME) / "config.next")
    else:
        store.update_env(NAME, ENGINE="kubernetes", ODOO_HOST="10.43.0.17")


def test_the_commands(kind: str, expect: Callable[[str, Any], None], monkeypatch: pytest.MonkeyPatch) -> None:
    _use(kind)
    ran: list[list[str]] = []

    def capture(cmd: list[str], *args: Any, **options: Any) -> str:
        ran.append(cmd)
        return ""

    monkeypatch.setattr(odoo, "capture", capture)
    monkeypatch.setattr(backups, "_feed", lambda cmd, data, what: ran.append(cmd))
    odoo.recent_log(NAME, 40)
    backups.replace_filestore(RecordingJob(), NAME, DB, None)
    this = engines.of(NAME)
    commands = {
        "one-off Odoo": odoo.run_cmd(NAME, "-d", DB, "-u", "sale", "--stop-after-init"),
        "one-off shell": odoo.run_cmd(NAME, "shell", "-d", DB),
        "recent log": ran[0],
        "restore the files": ran[1],
        "log": logs.odoo_log_command(NAME, 50),
        "log, followed": logs.odoo_log_command(NAME, 50, True),
        "log, between": logs.odoo_log_command(NAME, 50, False, "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z"),
        "in the database": this.exec_cmd(NAME, "db", "psql", "-U", "odoo", "-c", "SELECT 1"),
        "into the database": this.exec_cmd(NAME, "db", "psql", "-U", "odoo", stdin=True),
        "copy the files out": this.copy_out_cmd(NAME, "odoo", f"/var/lib/odoo/filestore/{DB}"),
    }
    expect(f"commands-{kind}.json", commands)
    address = "127.0.0.1" if kind == "docker" else "10.43.0.17"
    env = store.read_env(NAME)
    assert odoo.host(env) == gateway.odoo_host(env) == address


def test_the_commands_of_a_seamless_update(expect: Callable[[str, Any], None], monkeypatch: pytest.MonkeyPatch) -> None:
    _use("docker")
    live.change({"seamless_fast_snapshot": "on"})
    found: dict[str, list[list[str]]] = {}

    def during(what: str, work: Callable[[RecordingJob], Any]) -> None:
        job = RecordingJob()
        found[what] = job.commands
        monkeypatch.setattr(docker, "capture", lambda cmd, *a, **k: job.commands.append(cmd) or "false")
        monkeypatch.setattr(
            seamless, "run_with_input", lambda cmd, *a, **k: job.commands.append(cmd) or "SUDOO_SCHEMA=[]"
        )

        def run(cmd: list[str], **options: Any) -> subprocess.CompletedProcess[str]:
            job.commands.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "", "")

        monkeypatch.setattr(seamless.subprocess, "run", run)
        work(job)

    def stopped(job: RecordingJob) -> None:
        with pytest.raises(seamless.CandidateFailed, match="stopped while starting"):
            seamless.check_candidate(job, NAME, {"ODOO_NEXT_PORT": 28600, "ODOO_NEXT_GEVENT_PORT": 28601})

    monkeypatch.setattr(backups, "neutralize", lambda job, name, db: "")
    monkeypatch.setattr(odoo, "responds", lambda *args, **options: False)
    snapshot: dict[str, Any] = {}
    this, ports = engines.of(NAME), {"odoo": 28600, "websocket": 28601}
    during("start the candidate", lambda job: this.start_candidate(job, NAME, ports))
    during("a candidate that stops", stopped)
    during("its columns", lambda job: seamless.schema_missing(job, NAME))
    during("the rehearsal", lambda job: seamless_upgrade.rehearse(job, NAME, ["sale", "stock"]))
    during("the snapshot", lambda job: snapshot.update(seamless_upgrade.take_snapshot(job, NAME)))
    during("putting it back", lambda job: seamless_upgrade.restore_snapshot(job, NAME, snapshot))
    during("remove the candidate", lambda job: this.remove_candidate(job, NAME))
    assert snapshot["kind"] == "fast"
    expect("commands-seamless.json", found)


# ---------------------------------------------------------------- images


@pytest.mark.parametrize("missing", ["nothing", "odoo:18.0", "postgres:16"])
def test_the_images_of_a_new_instance(
    kind: str, missing: str, expect: Callable[[str, Any], None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The creation's first step: its title, the images it makes sure of and what it logs."""

    class Prepared(Exception):
        pass

    class Creation(jobs.Job):
        def step(self, title: str, *args: Any, **options: Any) -> None:
            if title == "Preparing the instance":
                raise Prepared
            super().step(title, *args, **options)

    ensured: list[str] = []
    monkeypatch.setattr(integrity, "present", lambda image: image != missing)
    monkeypatch.setattr(integrity, "ensure_image", lambda job, image: ensured.append(image))
    clock = itertools.count(0, 7)
    monkeypatch.setattr(operations.time, "monotonic", lambda: float(next(clock)))
    plan = {"name": NAME, "db_name": DB, "version": "18.0", "edition": "community", "repo": "", "install_modules": False,
            "engine": kind}  # fmt: skip
    job = Creation(NAME, "Create instance", "create", "admin1")
    with pytest.raises(Prepared):
        operations._create(job, plan)
    log = re.sub(r"in \d+ s\.", "in N s.", "".join(job.log))
    log = re.sub(r"\d{2}:\d{2}:\d{2}", "TIME", log)
    name = f"images-{kind}-{missing.split(':')[0]}.json"
    expect(name, {"steps": [step["title"] for step in job.steps], "images": ensured, "log": log.splitlines()})
