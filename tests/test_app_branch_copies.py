"""A safe copy of production with the code of a branch (instances/built_code.py), with commands that really run: the
branch's code is built first, and it reaches the copy only once the copy is safe."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import replace
from typing import Any

import pytest
from tests.test_built_code import KEY, inside, plan
from tests.test_built_code import built as built
from tests.test_framework_lifecycle import NAME, OTHER, World
from tests.test_framework_lifecycle import world as world
from tests.test_safe_copy import MARK, CopiedSample
from tests.test_safe_copy import copies as copies

from sudoo import projects
from sudoo.core.jobs import Job, JobError
from sudoo.frameworks.update import Answer, Needs, NewCode
from sudoo.instances import backups, built_code, gateway, integrity, operations, store
from sudoo.projects import repository_app

BRANCH = NewCode("built:9", Needs(Answer.YES), "nine", "web on staging", {"SAMPLE_CODE": "9"})


@pytest.fixture
def branched(world: World, copies: CopiedSample, monkeypatch: pytest.MonkeyPatch) -> Iterator[CopiedSample]:
    """The sample framework with projects whose repository is the app `web`; NAME is production, on main."""
    kind = type(copies)
    capabilities = kind.manifest.capabilities | {"repository_app"}
    monkeypatch.setattr(kind, "manifest", replace(kind.manifest, capabilities=capabilities))
    asked: list[tuple[str, str, str]] = []

    def branch_code(self: Any, job: Job, env: Mapping[str, str], app: str, branch: str) -> NewCode | None:
        copies.happened("built")
        asked.append((env[KEY], app, branch))
        return BRANCH

    monkeypatch.setattr(kind, "branch_code", branch_code, raising=False)
    monkeypatch.setattr(kind, "choose_followed", lambda self, env, chosen: {"FOLLOW": ",".join(chosen)})
    copies.asked = asked  # type: ignore[assignment]
    found = projects.create(
        repository="acme/web", origin="linked", user="admin1", framework="sample",
        code={"app": "web", "supports": [], "version": "1.0", "apps": []},
    )  # fmt: skip
    store.update_env(NAME, PROJECT=found["id"], GIT_BRANCH="main")
    yield copies
    projects.remove(str(found["id"]))


def make(world: World, **more: Any) -> Job:
    job = world.job(OTHER)
    project = store.read_env(NAME)["PROJECT"]
    asked = {"stage": "staging", "copy_of": NAME, "apps": [], "project": project, "branch": "staging", "app": "web"}
    operations.create(job, plan(**{**asked, **more}))
    return job


def test_the_copy_gets_the_code_of_its_branch_once_it_is_safe(world: World, branched: CopiedSample) -> None:
    job = make(world)
    # once more after the branch's own migration, which may have switched something on
    assert [event for event, _ in branched.events] == ["built", "clean", "check", "clean", "check", "open"]
    assert branched.asked == [("built:1", "web", "staging")]
    env = store.read_env(OTHER)
    assert (env[KEY], env["SAMPLE_CODE"], env["GIT_BRANCH"], env["FOLLOW"]) == ("built:9", "9", "staging", "web")
    assert env["COPY_OF"] == NAME and env[MARK] == ""
    assert world.engine.inside(OTHER, "web", "/data.txt").read_text() == "rows\nmigrated\n"
    assert inside(world, "data.txt").read_text() == "rows\n"  # production's data is as it was
    assert world.running(OTHER) and "Code: web on staging." in {note["text"] for note in job.notes}
    assert repository_app.of_instance(OTHER) is not None


def test_code_that_cannot_be_built_does_not_copy_production(
    world: World, branched: CopiedSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: Any) -> NewCode:
        raise JobError("the build failed", hint="A mistake in the code.")

    monkeypatch.setattr(type(branched), "branch_code", broken)
    with pytest.raises(JobError):
        make(world)
    assert not store.exists(OTHER) and backups.of_instance(NAME) == [] and branched.events == []


def test_a_copy_that_cannot_be_migrated_is_removed(
    world: World, branched: CopiedSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    step = branched.migration()
    monkeypatch.setattr(type(branched), "migration", lambda self: (step[0], replace(step[1], command=("false",))))
    with pytest.raises(JobError):
        make(world)
    assert not store.exists(OTHER) and world.running()


def test_a_development_instance_has_no_copy(world: World, branched: CopiedSample) -> None:
    make(world, stage="development", copy_of="", apps=[{"name": "web", "ref": "labels"}], branch="labels")
    env = store.read_env(OTHER)
    assert env["GIT_BRANCH"] == "labels" and env["FOLLOW"] == "web" and branched.events == []


def test_a_refresh_brings_production_and_the_branch_together_again(world: World, branched: CopiedSample) -> None:
    make(world)
    world.engine.inside(OTHER, "web", "/data.txt").write_text("changed\n")
    branched.events.clear()
    built_code.refresh(world.job(OTHER), OTHER)
    assert [event for event, _ in branched.events] == ["built", "mark", "clean", "check", "clean", "check", "open"]
    assert world.engine.inside(OTHER, "web", "/data.txt").read_text() == "rows\nmigrated\n"
    assert store.read_env(OTHER)[KEY] == "built:9" and world.running(OTHER)


def test_a_refresh_whose_migration_fails_leaves_the_copy_off(
    world: World, branched: CopiedSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    make(world)
    step = branched.migration()
    monkeypatch.setattr(type(branched), "migration", lambda self: (step[0], replace(step[1], command=("false",))))
    with pytest.raises(JobError, match="could not be taken to the code of the branch"):
        built_code.refresh(world.job(OTHER), OTHER)
    assert not world.running(OTHER) and world.running(NAME)
    woken: list[str] = []
    monkeypatch.setattr(gateway, "_wake", woken.append)
    assert integrity.unfinished(OTHER) and gateway.wake_decision(OTHER)[0] == "off" and not woken


def test_the_code_of_a_fork_is_not_built(world: World, branched: CopiedSample) -> None:
    """A preview of a fork is read without the panel's access; the build of these instances reads with it."""
    with pytest.raises(JobError, match="pull request of a fork"):
        make(world, public_code=True)
    assert not store.exists(OTHER) and branched.events == []


def test_a_copy_of_no_branch_is_as_before(world: World, branched: CopiedSample) -> None:
    make(world, branch="", app="")
    env = store.read_env(OTHER)
    assert env[KEY] == "built:1" and env["GIT_BRANCH"] == "" and "FOLLOW" not in env
    assert [event for event, _ in branched.events] == ["clean", "check", "open"]
