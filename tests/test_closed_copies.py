"""A copy of production that was made with an open network gets a closed one, and no other instance is touched
(instances/built_code.py, engines/docker.py)."""

from __future__ import annotations

import stat
import time
from pathlib import Path

import pytest
from tests.test_built_code import built as built
from tests.test_framework_lifecycle import NAME, OTHER, World
from tests.test_framework_lifecycle import world as world
from tests.test_safe_copy import MARK, CopiedSample, make, refreshed
from tests.test_safe_copy import copies as copies

from sudoo.config import live, settings
from sudoo.core import jobs
from sudoo.core.jobs import JobError
from sudoo.engines import compose
from sudoo.engines.docker import DockerEngine
from sudoo.frameworks.copies import COPY_OF
from sudoo.frameworks.frappe import FrappeFramework
from sudoo.frameworks.frappe.layout import COPYING
from sudoo.instances import built_code, capacity, integrity, operations, resources, store


class Networks:
    """Which instances have a network that is not as it has to be, and what the engine was asked to do."""

    def __init__(self) -> None:
        self.wrong: set[str] = set()
        self.done: list[tuple[str, str]] = []
        self.stuck = False


@pytest.fixture
def networks(world: World, copies: CopiedSample, monkeypatch: pytest.MonkeyPatch) -> Networks:
    found = Networks()
    make(world, stage="development")
    engine = world.engine
    take_down, up = engine.take_down, engine.up

    def down(job: jobs.Job, name: str) -> None:
        take_down(job, name)
        found.done.append(("down", name))
        if not found.stuck:
            found.wrong.discard(name)

    def start(job: jobs.Job, name: str, *services: str, **options: object) -> None:
        up(job, name, *services)
        found.done.append(("up", name))

    monkeypatch.setattr(engine, "networks_differ", lambda name: name in found.wrong)
    monkeypatch.setattr(engine, "take_down", down)
    monkeypatch.setattr(engine, "up", start)
    monkeypatch.setattr(built_code, "_CLOSE_PAUSE", 0.0)
    monkeypatch.setattr(capacity, "admission_refusal", lambda name: None)
    return found


def last_job() -> jobs.Job:
    job = [job for job in jobs.JOBS.values() if job.instance == OTHER][-1]
    while job.finished is None:
        time.sleep(0.01)
    return job


def test_the_panels_start_closes_a_running_copy_and_touches_nothing_else(world: World, networks: Networks) -> None:
    networks.wrong = {NAME, OTHER}  # NAME is no copy: whatever its networks are, it goes on running
    built_code.close_copies()
    assert networks.done == [("down", OTHER), ("up", OTHER)]
    assert world.running(OTHER) and world.running(NAME)
    assert [job.action for job in jobs.JOBS.values() if job.instance == OTHER][-1:] == [built_code.CLOSE_COPY]
    networks.done.clear()
    built_code.close_copies()  # the panel's next start
    assert networks.done == []


@pytest.mark.parametrize(
    "why", ["asleep", "switched off", "stopped by hand", "production", "unfinished", "an Odoo instance"]
)
def test_copies_the_panels_start_leaves_alone(world: World, networks: Networks, why: str) -> None:
    networks.wrong = {OTHER}
    stops = {"asleep": operations.pause, "switched off": operations.switch_off, "stopped by hand": world.engine.stop}
    if why in stops:
        stops[why](world.job(OTHER), OTHER)
    else:
        changed = {"production": {"STAGE": "production"}, "unfinished": {MARK: NAME}}
        store.update_env(OTHER, **changed.get(why, {"FRAMEWORK": "odoo"}))
    built_code.close_copies()
    assert networks.done == []
    assert world.running(OTHER) is (why not in stops)
    if why in stops:  # it is closed before anything of it runs
        operations.wake(world.job(OTHER), OTHER)
        assert networks.done == [("down", OTHER), ("up", OTHER)]


def test_a_copy_that_may_not_start_yet_is_tried_again(
    world: World, networks: Networks, monkeypatch: pytest.MonkeyPatch
) -> None:
    networks.wrong = {OTHER}
    answers = iter(["the server is full", None])
    monkeypatch.setattr(capacity, "admission_refusal", lambda name: next(answers))
    built_code.close_copies()
    assert networks.done == [("down", OTHER), ("up", OTHER)]


def test_an_administrator_is_told_of_a_copy_that_stays_open(
    world: World, networks: Networks, monkeypatch: pytest.MonkeyPatch
) -> None:
    networks.wrong = {OTHER}
    monkeypatch.setattr(built_code, "_CLOSE_PASSES", 3)
    monkeypatch.setattr(capacity, "admission_refusal", lambda name: "the server is full")
    built_code.close_copies()
    job = last_job()
    assert (job.action, job.status) == (built_code.CLOSE_COPY, "failed")
    said = "".join(job.log)
    assert "may still reach other services" in said and "the server is full" in said
    assert networks.done == [] and world.running(OTHER)
    monkeypatch.setattr(capacity, "admission_refusal", lambda name: None)
    built_code.close_copies()  # the panel's next start
    assert networks.done == [("down", OTHER), ("up", OTHER)]


def test_a_copy_whose_networks_cannot_be_read_gets_a_failed_job(
    world: World, networks: Networks, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unreadable(name: str) -> bool:
        raise JobError("the server did not answer in time")

    monkeypatch.setattr(world.engine, "networks_differ", unreadable)
    built_code.close_copies()
    job = last_job()
    assert (job.action, job.status) == (built_code.CLOSE_COPY, "failed") and world.running(OTHER)


def test_a_network_that_cannot_be_closed_keeps_the_copy_stopped(world: World, networks: Networks) -> None:
    networks.wrong, networks.stuck = {OTHER}, True
    with pytest.raises(JobError, match="could not be made anew"):
        operations.restart(world.job(OTHER), OTHER)
    assert networks.done == [("down", OTHER)] and not world.running(OTHER)


@pytest.mark.parametrize("backup", [True, False])
def test_a_refresh_does_not_bring_productions_data_onto_an_open_network(
    world: World, networks: Networks, copies: CopiedSample, monkeypatch: pytest.MonkeyPatch, backup: bool
) -> None:
    networks.wrong, networks.stuck = {OTHER}, True
    monkeypatch.setattr(live, "_current", live._current.model_copy(update={"copy_refresh_backup": backup}))
    with pytest.raises(JobError, match="could not be made anew"):
        refreshed(world, copies)
    assert "clean" not in [what for what, _ in copies.events] and not world.running(OTHER)
    assert store.read_env(OTHER)[MARK] == ("" if backup else NAME)  # with a backup it ends before anything changed


def test_a_migration_does_not_run_on_the_open_network(world: World, networks: Networks) -> None:
    networks.wrong = {OTHER}
    built_code._only(world.job(OTHER), OTHER, "web")
    assert networks.done == [("down", OTHER), ("up", OTHER)]


# ---------------------------------------------------------------- what Docker says


@pytest.fixture
def docker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """What `docker network ls` writes."""
    said, tools = tmp_path / "networks", tmp_path / "bin"
    tools.mkdir()
    (tools / "docker").write_text(f'#!/bin/sh\n[ "$1 $2" = "network ls" ] && cat "{said}"\n')
    (tools / "docker").chmod(stat.S_IRWXU)
    monkeypatch.setenv("PATH", str(tools), prepend=":")
    return said


@pytest.mark.parametrize(
    ("said", "expected"),
    [("bridge false\nP_backend true", False), ("P_backend false", True), ("other_backend false", False), ("", False)],
)
def test_the_networks_docker_has_are_compared(
    docker: Path, monkeypatch: pytest.MonkeyPatch, said: str, expected: bool
) -> None:
    wanted = {"backend": {"internal": True}, "front": None}
    monkeypatch.setattr(integrity, "inputs", lambda name: {})
    monkeypatch.setattr(integrity, "render", lambda name, values: {"networks": wanted})
    docker.write_text(said.replace("P", store.project("shop")))
    assert DockerEngine().networks_differ("shop") is expected
    docker.unlink()
    with pytest.raises(JobError, match="the server did not answer in time"):  # never taken for closed
        DockerEngine().networks_differ("shop")
    with pytest.raises(JobError, match="the server did not answer in time"):
        DockerEngine().runs("shop")


def test_an_instance_that_is_no_copy_is_described_as_before(monkeypatch: pytest.MonkeyPatch) -> None:
    """Its record and .env have no COPY_OF: the same definition, so its next start recreates nothing."""
    monkeypatch.setattr(resources, "stage_of", lambda name: "development")
    before = {key: "1" for key in FrappeFramework.inputs if key not in (COPYING, COPY_OF)}
    framework = FrappeFramework(settings)
    old, new = (
        compose.config_hash(compose.document("shop", framework.services("shop", values), isolated_network=True))
        for values in (before, {**before, COPYING: "", COPY_OF: ""})
    )
    assert old == new


def test_an_older_record_gets_the_copys_mark_from_its_env(monkeypatch: pytest.MonkeyPatch) -> None:
    kept = {key: "kept" for key in FrappeFramework.inputs if key != COPY_OF}
    monkeypatch.setattr(integrity, "record", lambda name: {"inputs": kept})
    monkeypatch.setattr(store, "read_env", lambda name: {COPY_OF: "shop", "FRAMEWORK": "frappe"})
    monkeypatch.setattr(integrity.frameworks, "of", lambda name: FrappeFramework(settings))
    assert integrity.inputs("copy") == {**kept, COPY_OF: "shop"}
    kept[COPY_OF] = "shop"
    monkeypatch.setattr(store, "read_env", lambda name: {"FRAMEWORK": "frappe"})  # removed by hand
    assert integrity.inputs("copy")[COPY_OF] == "shop"
