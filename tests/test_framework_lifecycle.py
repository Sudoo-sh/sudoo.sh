"""The life of an instance that is not Odoo, through the same operations as Odoo's (tests/sample_framework.py): what
the generic code can do without knowing the application.

What it cannot do yet is marked as an expected failure with the reason and the phase of docs/FRAMEWORKS.md
(section 11) that removes it. The marks are strict and name the error: the change that fixes one, or that breaks it
in another way, has to update its mark.

A `docker` that only records how it was called is first on the PATH: the sample runs on an engine that is not Docker, so
every call is a command that goes around the engine.
"""

from __future__ import annotations

import contextlib
import json
import shutil
import subprocess
import zipfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from flask import Flask
from tests.sample_framework import DATA, FakeEngine, FakeExposure, make_sample, sample

from sudoo import engines, exposure, frameworks
from sudoo.config import live, settings
from sudoo.core.jobs import Job, JobError
from sudoo.core.state import STATE
from sudoo.engines.base import Engine
from sudoo.instances import backups, gateway, integrity, monitor, operations, store

NAME, OTHER = "sampleone", "sampletwo"


def coupled(phase: int, reason: str, *raises: type[BaseException]) -> Any:
    return pytest.mark.xfail(strict=True, raises=raises, reason=f"phase {phase}: {reason}")


@dataclass
class World:
    engine: FakeEngine
    exposure: FakeExposure
    docker_log: Path

    def job(self, name: str = NAME) -> Job:
        return Job(name, "Test", "test", "admin1")

    def running(self, name: str = NAME) -> bool:
        return "web" in self.engine.running.get(name, ())

    def note(self, name: str = NAME) -> Path:
        return self.engine.inside(name, "web", DATA) / "note.txt"

    def docker_calls(self) -> list[str]:
        return self.docker_log.read_text().splitlines() if self.docker_log.exists() else []


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[World]:
    """The sample framework, the fake engine and one running instance of the sample."""
    found = World(FakeEngine(tmp_path / "engine"), FakeExposure(), tmp_path / "docker.log")
    monkeypatch.setitem(engines._REGISTRY._made, "fake", found.engine)
    monkeypatch.setitem(frameworks._REGISTRY._made, "sample", sample())
    monkeypatch.setattr(exposure, "provider", lambda: found.exposure)
    monkeypatch.setattr(gateway, "add", lambda name: None)  # its listeners need the gateway's own thread
    monkeypatch.setattr(gateway, "remove", lambda name: None)
    tools = tmp_path / "bin"
    tools.mkdir()
    (tools / "docker").write_text(f'#!/bin/sh\necho "$*" >> "{found.docker_log}"\nexit 1\n')
    (tools / "docker").chmod(0o755)
    monkeypatch.setenv("PATH", str(tools), prepend=":")
    before = set(settings.backups_dir.glob("*")) if settings.backups_dir.exists() else set()
    make_sample(NAME, found.engine, 39700)
    yield found
    live.change(dict.fromkeys(live.overrides()))
    for name in (NAME, OTHER):
        shutil.rmtree(store.folder(name), ignore_errors=True)
        STATE.remove(name)
        integrity.forget(name)
        monitor.STATUS.pop(name, None)
    for path in set(settings.backups_dir.glob("*")) - before if settings.backups_dir.exists() else ():
        path.unlink()


# ---------------------------------------------------------------- what works without Odoo


def test_the_instance_has_its_framework_and_engine(world: World) -> None:
    assert frameworks.of(NAME).manifest.name == "Sample" and engines.of(NAME) is world.engine
    assert not frameworks.of(NAME).supports("modules") and frameworks.of(NAME).edition_of({}) is None
    assert frameworks.of(NAME).version_of(store.read_env(NAME)) == "1.0"
    assert NAME in store.names()


@pytest.mark.parametrize(("stop", "state"), [(operations.pause, "paused"), (operations.switch_off, "switched_off")])
def test_stopping(world: World, stop: Callable[[Job, str], None], state: str) -> None:
    stop(world.job(), NAME)
    assert not world.running() and STATE.get(NAME)[state]
    assert world.note().exists() and world.docker_calls() == []


def test_the_engine_interface_names_no_application() -> None:
    assert not [name for name in vars(Engine) if "odoo" in name or "filestore" in name]


def test_commands_and_the_log(world: World) -> None:
    def output(command: list[str]) -> str:
        return subprocess.run(command, check=True, capture_output=True, text=True).stdout

    note = f".{DATA}/note.txt"
    assert output(world.engine.exec_cmd(NAME, "web", "cat", note)) == f"the data of {NAME}"
    assert output(world.engine.logs_cmd(NAME, "web", 5)).endswith("started\n")
    operations.pause(world.job(), NAME)
    assert output(world.engine.run_cmd(NAME, "web", "-c", 'cat "$1"', "sh", note, entrypoint="sh"))
    with pytest.raises(JobError, match="no service db"):
        world.engine.run_cmd(NAME, "db", "true")


def test_the_monitor_sees_it(world: World) -> None:
    assert monitor._observed_elsewhere([NAME])[NAME].services == {"web"} == {monitor._main_service(NAME)}
    operations.pause(world.job(), NAME)
    assert not monitor._observed_elsewhere([NAME])[NAME].services


def test_the_monitor_shows_an_instance_of_a_missing_framework_as_stopped(world: World) -> None:
    store.update_env(NAME, FRAMEWORK="not-installed")
    assert monitor._main_service(NAME) == ""  # and goes on with the others


def test_deleting_without_a_backup(world: World) -> None:
    operations.delete(world.job(), NAME, no_backup=True)
    assert not store.exists(NAME) and not store.folder(NAME).exists()
    assert not world.running() and not (world.engine.root / NAME).exists()


# ---------------------------------------------------------------- what is still coupled


def test_ports_are_reserved_as_the_framework_names_them() -> None:
    ports = store.reserve_ports({}, port=sample().port_key)
    store.release_ports(ports)
    assert set(ports) == {"GATEWAY_PORT", "SAMPLE_PORT"}


@coupled(4, "a creation installs an Odoo database and needs its name", KeyError)
def test_creating(world: World) -> None:
    plan = {
        "name": OTHER, "framework": "sample", "engine": "fake", "version": "1.0", "stage": "development",
        "ports": {"GATEWAY_PORT": 39710, "SAMPLE_PORT": 39711}, "repo": "", "branch": "", "auto_update": False,
        "auto_upgrade": False, "auto_pause": True, "delete_after_days": 3, "created_by": "admin1",
    }  # fmt: skip
    operations.create(world.job(OTHER), plan)
    env = store.read_env(OTHER)
    assert (env["FRAMEWORK"], env["ENGINE"], env["SAMPLE_VERSION"]) == ("sample", "fake", "1.0")
    assert not [key for key in env if key.startswith(("ODOO_", "DB_")) or key == "MASTER_PASSWORD"]
    assert world.running(OTHER) and OTHER in world.exposure.exposed


def test_the_steps_name_what_the_instance_runs(world: World) -> None:
    said = []
    for action in (operations.restart, operations.wake):
        job = world.job()
        with contextlib.suppress(Exception):  # only what it is called counts here
            action(job, NAME)
        said.append(job.steps[0]["title"])
    job = world.job()
    operations.delete(job, NAME, no_backup=True)
    said += [step["title"] for step in job.steps]
    assert {"Restarting Sample", "Starting Sample", "Removing Sample, its database and its files"} <= set(said)
    assert not any("Odoo" in title for title in said)


@pytest.mark.parametrize("start", [operations.wake, operations.restart])
@coupled(4, "starting writes Odoo's addons_path and odoo.conf first", KeyError)
def test_starting(world: World, start: Callable[[Job, str], None]) -> None:
    operations.pause(world.job(), NAME)
    start(world.job(), NAME)
    assert world.running() and not STATE.get(NAME)["paused"]


@coupled(4, "the mail catcher is disconnected with docker, whatever the engine", AssertionError)
def test_deleting_runs_nothing_around_the_engine(world: World) -> None:
    operations.delete(world.job(), NAME, no_backup=True)
    assert world.docker_calls() == []


@coupled(5, "a backup is a PostgreSQL dump and a filestore: it starts the service db", JobError)
def test_backing_up(world: World) -> None:
    saved = backups.create(world.job(), NAME, "manual", "before the change")
    assert len(saved) == 1
    with zipfile.ZipFile(saved[0]) as archive:
        assert any(archive.read(entry) == world.note().read_bytes() for entry in archive.namelist())


@coupled(5, "a backup is a PostgreSQL dump and a filestore: it starts the service db", JobError)
def test_restoring(world: World) -> None:
    saved = backups.create(world.job(), NAME, "manual")
    world.note().write_text("changed since")
    operations.restore(world.job(), NAME, saved[0].name)
    assert world.note().read_text() == f"the data of {NAME}" and world.running()


@coupled(5, "a deletion's backup is a PostgreSQL dump and a filestore: it starts the service db", JobError)
def test_deleting_keeps_a_backup(world: World) -> None:
    operations.delete(world.job(), NAME)
    assert not store.exists(NAME) and [b["kind"] for b in backups.of_instance(NAME)] == ["deletion"]


@coupled(5, "a staging copy is a backup of Odoo's database", JobError)
def test_copying_production_for_staging(world: World) -> None:
    from sudoo.projects import staging

    store.update_env(NAME, STAGE="production")
    copy = staging.copy_of_production(world.job(), NAME)
    assert (copy["instance"], copy["kind"]) == (NAME, "staging-copy")


def _repository(root: Path, name: str) -> Callable[[str], None]:
    """A repository for the instance's code; returns what pushes a new commit to it."""

    def git(folder: Path, *args: str) -> None:
        who = ("-c", "user.name=Test", "-c", "user.email=test@example.com")
        subprocess.run(["git", "-C", str(folder), *who, *args], check=True, capture_output=True)

    work, origin = root / "work", root / "origin.git"
    work.mkdir()
    git(work, "init", "-q", "-b", "main")

    def push(text: str) -> None:
        (work / "index.html").write_text(text)
        git(work, "add", "index.html")
        git(work, "commit", "-q", "-m", text)
        if origin.exists():
            git(work, "push", "-q", str(origin), "main")

    push("one")
    git(root, "clone", "-q", "--bare", str(work), str(origin))
    git(root, "clone", "-q", str(origin), str(store.addons_dir(name)))
    store.update_env(name, GIT_BRANCH="main")
    return push


@coupled(6, "after the new code arrived, starting writes Odoo's addons_path", KeyError)
def test_updating_the_code(world: World, tmp_path: Path) -> None:
    live.change({"safe_updates": False})  # else it stops earlier, at the backup before the update (phase 5)
    push = _repository(tmp_path, NAME)
    push("two")
    operations.update_code(world.job(), NAME)
    assert (store.addons_dir(NAME) / "index.html").read_text() == "two" and world.running()


def test_the_gateway_has_a_route_to_it(world: World) -> None:
    from sudoo.instances import gateway_link

    assert json.loads(gateway_link.build_routes("service"))["instances"][NAME]["odoo_port"] == 39701
    store.update_env(NAME, FRAMEWORK="not-installed")
    assert NAME not in json.loads(gateway_link.build_routes("service"))["instances"]


def test_measuring_its_disk(world: World) -> None:
    from sudoo.instances import disk_use

    assert disk_use.measure(NAME, False, True)["files"] > 0


def test_the_api_describes_it(world: World, app: Flask) -> None:
    from sudoo.web.v1 import resources

    with app.test_request_context():
        found = resources.instance_resource(NAME)
    assert found["runtime"] == {
        "framework": "sample", "name": "Sample", "version": "1.0", "edition": None, "database": None
    }  # fmt: skip
    assert found["apps"] == []
    assert found["odoo"] is None and found["capabilities"] == []
    with app.test_request_context():
        assert resources.instance_resource(NAME, full=True)["odoo_updates"] is None
        store.update_env(NAME, FRAMEWORK="not-installed")
        lost = resources.instance_resource(NAME)
    assert lost["runtime"]["framework"] == "not-installed" and lost["odoo"] is None
