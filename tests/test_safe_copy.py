"""A copy of production is made safe before anything of it runs, or it never runs (instances/built_code.py), with the
sample framework and commands that really run."""

from __future__ import annotations

import time
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

import pytest
from tests.sample_framework import SampleFramework
from tests.test_built_code import KEY, BuiltSample, inside, plan
from tests.test_built_code import built as built
from tests.test_framework_lifecycle import NAME, OTHER, World
from tests.test_framework_lifecycle import world as world

from sudoo import frameworks
from sudoo.core.jobs import Job, JobError
from sudoo.core.state import STATE
from sudoo.engines.docker import DockerEngine
from sudoo.frameworks.copies import Ask, SafeCopy
from sudoo.frameworks.update import Installation, Needs, NewCode, Step
from sudoo.instances import backups, integrity, operations, store
from sudoo.projects import health

MARK = "SAMPLE_COPYING"


class CopiedSample(BuiltSample):
    """Its data says "live" until it was cleaned. `events`: what happened, with the services that ran then."""

    manifest = replace(SampleFramework.manifest, services=("web", "db"))
    data_services = ("db",)
    copying_key = MARK
    inputs = (*BuiltSample.inputs, MARK)

    def installation(self, env: Mapping[str, str], password: str) -> Installation:
        return replace(super().installation(env, password), start=("db",))

    def same_code(self, env: Mapping[str, str]) -> NewCode:
        return NewCode(env[KEY], Needs(), "", "the code of production", {"SAMPLE_VERSION": env["SAMPLE_VERSION"]})

    def safe_copy(self, env: Mapping[str, str], stage: str, stamp: str, secrets: Mapping[str, str]) -> SafeCopy:
        restore = self.restore("", stamp, {})
        return SafeCopy(
            (("web", Step(("sh", "-c", "cat > config.txt"), stdin=f"copy for {stage}")),),
            restore,
            self.clean,
            self.check,
            ("Look at the app web.",),
        )

    def clean(self, ask: Ask) -> list[str]:
        self.happened("clean")
        assert ask("db", ("cat",), "asked") == "asked"
        ask("db", ("sh", "-c", self.cleaning), "")
        return ["Switch off everything"]

    def check(self, ask: Ask) -> None:
        self.happened("check")
        if self.on:
            raise JobError("the copy could not be made safe")

    cleaning = "true"
    on = False
    events: list[tuple[str, set[str]]]
    seen: World

    def happened(self, what: str) -> None:
        self.events.append((what, set(self.seen.engine.running.get(OTHER, ()))))


@pytest.fixture
def copies(world: World, built: BuiltSample, monkeypatch: pytest.MonkeyPatch) -> CopiedSample:
    found = CopiedSample(built.settings)
    found.events, found.seen, found.new = [], world, built.new
    monkeypatch.setitem(frameworks._REGISTRY._made, "sample", found)

    def set_inputs(job: Job, name: str, values: Mapping[str, str]) -> None:
        found.happened("open")
        store.update_env(name, **values)

    monkeypatch.setattr(integrity, "set_inputs", set_inputs)
    store.update_env(NAME, STAGE="production")
    world.engine.apply(world.job(), NAME)
    return found


def make(world: World, **more: Any) -> Job:
    job = world.job(OTHER)
    operations.create(job, plan(**{"stage": "staging", "copy_of": NAME, "apps": [], **more}))
    return job


@pytest.mark.parametrize("stage", ["staging", "development"])
def test_nothing_of_the_application_runs_before_the_copy_is_safe(
    world: World, copies: CopiedSample, stage: str
) -> None:
    job = make(world, stage=stage)
    # `db` alone ran while it was cleaned and checked, and nothing at all when the way out was opened
    assert copies.events == [("clean", {"db"}), ("check", {"db"}), ("open", set())]
    made = lambda path: world.engine.inside(OTHER, "web", path).read_text()  # noqa: E731
    assert made("/data.txt") == "rows\n" and made("/config.txt") == f"copy for {stage}"
    assert made("/key.txt") == "none"  # production's key stays with production
    assert made("/password.txt").strip() == store.admin_password(OTHER)
    env = store.read_env(OTHER)
    assert env[KEY] == "built:1" and env[MARK] == "" and env["COPY_OF"] == NAME and env["STAGE"] == stage
    assert world.running(OTHER) and world.running(NAME)
    assert {"Look at the app web."} < {note["text"] for note in job.notes}
    assert inside(world, "data.txt").read_text() == "rows\n"  # production is as it was
    assert [found["kind"] for found in backups.of_instance(NAME)] == ["staging-copy"]
    assert health._restore_age(NAME, time.time()) == 0.0  # the health score's proof that production's data restores


@pytest.mark.parametrize(("what", "value"), [("cleaning", "exit 1"), ("on", True), ("fails", "false")])
def test_a_copy_that_is_not_safe_is_removed_without_having_run(
    world: World, copies: CopiedSample, what: str, value: Any
) -> None:
    setattr(copies, what, value)
    with pytest.raises(JobError):
        make(world)
    assert "open" not in [event for event, _ in copies.events]
    assert all(running <= {"db"} for _, running in copies.events)
    assert not store.folder(OTHER).exists() and OTHER not in world.exposure.exposed
    assert world.running(NAME)


def test_an_unfinished_copy_is_never_started(world: World, copies: CopiedSample) -> None:
    """The panel stopped in the middle: nothing removed the copy."""
    make(world)
    store.update_env(OTHER, **{MARK: NAME})
    world.engine.running[OTHER] = set()
    STATE.update(OTHER, paused=True)
    for work in (
        operations.wake,
        operations.restart,
        operations.update_code,
        operations.backup,
        lambda job, name: operations.restore(job, name, backups.of_instance(NAME)[0]["file"]),
    ):
        with pytest.raises(JobError):
            work(world.job(OTHER), OTHER)
        assert not world.engine.running[OTHER]
    with pytest.raises(JobError, match="was not finished, so it is not started"):
        operations.wake(world.job(OTHER), OTHER)


@pytest.mark.parametrize("source", [OTHER, "nothere"])
def test_only_production_is_copied(world: World, copies: CopiedSample, source: str) -> None:
    with pytest.raises(JobError, match="is not a production instance"):
        make(world, copy_of=source)
    store.update_env(NAME, STAGE="staging")
    with pytest.raises(JobError, match="is not a production instance"):
        make(world)
    assert not store.folder(OTHER).exists()


def test_a_copy_is_no_production_instance(world: World, copies: CopiedSample) -> None:
    with pytest.raises(JobError, match="cannot be a production instance"):
        make(world, stage="production")


def test_new_code_in_the_middle_ends_the_copy(
    world: World, copies: CopiedSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    create = backups.create

    def updated(job: Job, name: str, *more: Any, **named: Any) -> Any:
        saved = create(job, name, *more, **named)
        store.update_env(NAME, **{KEY: "built:2"})
        return saved

    monkeypatch.setattr(backups, "create", updated)
    with pytest.raises(JobError, match="got new code while it was copied"):
        make(world)


def test_productions_backup_is_not_restored_into_another_instance(world: World, copies: CopiedSample) -> None:
    [path] = operations.backup(world.job(), NAME)
    make(world)
    with pytest.raises(JobError) as raised:
        operations.restore(world.job(OTHER), OTHER, path.name)
    assert "of another instance" in str(raised.value) and "safe copy" in str(raised.value.hint)
    operations.restore(world.job(), NAME, path.name)  # into itself it is, as before


def test_docker_removes_the_networks_and_keeps_the_data(monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[list[str]] = []
    monkeypatch.setattr(Job, "run", lambda job, cmd, timeout=None, input=None: ran.append(cmd))
    DockerEngine().take_down(Job(NAME, "Test", "test", "tests"), NAME)
    assert ran[0][-2:] == ["down", "--remove-orphans"] and "-v" not in ran[0]
