"""Instances whose code is in an image built here (instances/built_code.py), through operations.py: the sample framework
with commands that really run, on the engine of the tests."""

from __future__ import annotations

import json
import shutil
import time
import zipfile
from collections.abc import Callable, Iterator, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from tests.sample_framework import SampleFramework, sample
from tests.test_framework_lifecycle import NAME, OTHER, World
from tests.test_framework_lifecycle import world as world

from sudoo import engines, frameworks, projects
from sudoo.config import live, settings
from sudoo.core import build_reasons, jobs, vault
from sudoo.core.jobs import CommandFailed, Job, JobError
from sudoo.core.state import STATE
from sudoo.frameworks.base import NoRoom, ServerProblem
from sudoo.frameworks.data import Backup, BackupFile, Restore
from sudoo.frameworks.update import Answer, Installation, Needs, NewCode, Step
from sudoo.instances import (
    admin_credential,
    app_updates,
    backup_retention,
    backups,
    built_code,
    deploy_queue,
    disk_use,
    integrity,
    monitor,
    operations,
    restore_preview,
    store,
    update_retries,
)
from sudoo.notifications import centre
from sudoo.web.v1.resources import update_failure

KEY = "SAMPLE_IMAGE_REF"


class BuiltSample(SampleFramework):
    """Its data is the file data.txt and its secret the file key.txt; migrating adds a line to the data."""

    manifest = replace(SampleFramework.manifest, capabilities=frozenset({"push_updates"}))
    built_image = KEY
    new: NewCode | None = None
    unbuilt: JobError | None = None  # why the build of pushed code fails
    builds = 0
    ready = True
    fails: str = ""
    removed: list[str]
    busy = False
    asked: Mapping[str, str]

    def new_code(self, job: Job, name: str, env: Mapping[str, str]) -> NewCode | None:
        return self.new

    def code_at(self, job: Job, env: Mapping[str, str], releases: Mapping[str, str]) -> NewCode | None:
        self.asked = dict(releases)
        return self.new

    def pushed_code(
        self, job: Job, name: str, env: Mapping[str, str], wanted: Callable[[str], bool] = lambda target: True
    ) -> NewCode | None:
        if isinstance(self.new, JobError):  # its branches cannot be read
            raise self.new
        if self.new is None or not wanted(self.new.target):
            return None
        self.builds += 1
        if self.unbuilt is not None:
            raise self.unbuilt
        return self.new

    def releases_problem(self, env: Mapping[str, str], releases: Mapping[str, str]) -> str | None:
        return "It cannot go back." if releases.get("web") == "v0" else None

    def first_code(self, job: Job, apps: Any, version: str) -> NewCode:
        return NewCode("built:1", Needs(), "one", f"web of {apps[0]['ref']}", {"SAMPLE_VERSION": version})

    def prepare(self, config: Path) -> None:
        (config / "root").write_text("root")

    def installation(self, env: Mapping[str, str], password: str) -> Installation:
        script = f"read root; read admin; echo $root $admin > made.txt; {self.fails or 'true'}"
        return Installation(("web",), (("web", Step(("sh", "-c", script), password + "\n", "root")),), "Boss")

    def address(self, url: str) -> tuple[str, Step]:
        return "web", Step(("sh", "-c", 'echo "$1" > address.txt', "-", url))

    def admin_password(self, password: str) -> tuple[str, Step]:
        return "web", Step(("sh", "-c", f"cat > password.txt; {self.fails or 'true'}"), password + "\n")

    def migration(self) -> tuple[str, Step]:
        return "web", Step(("sh", "-c", f"echo migrated >> data.txt; {self.fails or 'true'}"))

    def backup(self, name: str, stamp: str) -> Backup:
        files = (BackupFile("data.txt", "copy/data.txt"), BackupFile("key.txt", "copy/key.txt", secret=True))
        return Backup("web", ("sh", "-c", "mkdir copy; cp data.txt key.txt copy"), files, ("rm", "-rf", "copy"))

    def restore(self, name: str, stamp: str, secrets: Mapping[str, str]) -> Restore:
        steps = (
            Step(("sh", "-c", 'read password; test "$password" = root && cp back/data.txt data.txt'), secret="root"),
            Step(("sh", "-c", "cat > key.txt"), stdin=secrets.get("key.txt", "none")),
        )
        return Restore("web", "back", (BackupFile("data.txt", "back/data.txt"),), steps)

    def answers(self, env: Mapping[str, str]) -> bool:
        return self.ready or env[KEY] == "built:1"

    def clean_up_images(self, envs: Any, busy: Any) -> list[str]:
        self.busy = busy()
        used = {env.get(KEY) for env in envs}
        self.removed = [image for image in ("built:0", "built:1", "built:2") if image not in used]
        return self.removed


@pytest.fixture
def built(world: World, monkeypatch: pytest.MonkeyPatch) -> Iterator[BuiltSample]:
    framework = BuiltSample(sample().settings)
    monkeypatch.setitem(frameworks._REGISTRY._made, "sample", framework)
    monkeypatch.setattr(built_code, "READY_SECONDS", 0)

    def use(job: Job, name: str, refs: dict[str, str]) -> None:
        store.update_env(name, **refs)

    monkeypatch.setattr(integrity, "put_back_images", use)  # Docker's part: test_integrity_frameworks.py
    store.update_env(NAME, **{KEY: "built:1"})
    (store.folder(NAME) / "config").mkdir()
    (store.folder(NAME) / "config" / "root").write_text("root")
    inside(world, "data.txt").write_text("rows\n")
    inside(world, "key.txt").write_text("K3Y")
    framework.new = NewCode("built:2", Needs(Answer.UNSURE, restart=True), "two", "web 1 to 2", {"SAMPLE_CODE": "2"})
    yield framework
    for file in (settings.manager_dir / "backup-secrets").glob("*"):
        file.unlink()


def inside(world: World, path: str) -> Path:
    return world.engine.inside(NAME, "web", "/" + path)


def env() -> tuple[str, str]:
    found = store.read_env(NAME)
    return found[KEY], found.get("SAMPLE_CODE", "")


def kinds() -> list[str]:
    return [backup["kind"] for backup in backups.of_instance(NAME)]


def test_new_code_is_used_and_the_data_migrated_when_unsure(world: World, built: BuiltSample) -> None:
    operations.update_code(world.job(), NAME)
    assert env() == ("built:2", "2") and world.running()
    assert inside(world, "data.txt").read_text() == "rows\nmigrated\n"
    assert kinds() == ["before-update"] and built.removed == ["built:0", "built:1"]


def test_no_migration_only_when_it_is_certain(world: World, built: BuiltSample) -> None:
    built.new = NewCode("built:2", Needs(Answer.NO, restart=True), "two", "web 1 to 2")
    operations.update_code(world.job(), NAME)
    assert env()[0] == "built:2" and inside(world, "data.txt").read_text() == "rows\n"


def test_nothing_new_changes_nothing(world: World, built: BuiltSample) -> None:
    built.new = None
    operations.update_code(world.job(), NAME)
    assert env() == ("built:1", "") and kinds() == []


def test_a_failed_migration_puts_code_and_data_back(world: World, built: BuiltSample) -> None:
    built.fails = "false"
    with pytest.raises(JobError, match="failed at migrating the data; the instance was put back"):
        operations.update_code(world.job(), NAME)
    assert env() == ("built:1", "") and world.running()
    assert inside(world, "data.txt").read_text() == "rows\n" and inside(world, "key.txt").read_text() == "K3Y"
    failed = STATE.get(NAME)["update_failed"]
    assert failed["target"] == "two" and failed["rolled_back"] is True
    # the same code is not tried again by itself, but a person can
    built.fails = ""
    operations.update_code(Job(NAME, "Test", "test", "system"), NAME)
    assert env()[0] == "built:1"
    operations.update_code(world.job(), NAME)
    assert env()[0] == "built:2" and not STATE.get(NAME).get("update_failed")


def test_another_release_is_backed_up_first_whatever_the_setting(
    world: World, built: BuiltSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(built_code.stages, "safe_updates", lambda env: False)
    operations.change_release(world.job(), NAME, {"web": "v2"})
    assert built.asked == {"web": "v2"} and env() == ("built:2", "2") and kinds() == ["before-update"]


def test_another_release_that_fails_is_put_back(
    world: World, built: BuiltSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(built_code.stages, "safe_updates", lambda env: False)
    built.fails = "false"
    with pytest.raises(JobError, match="put back to the code it had"):
        operations.change_release(world.job(), NAME, {"web": "v2"})
    assert env() == ("built:1", "") and inside(world, "data.txt").read_text() == "rows\n"


def test_asking_for_another_release(admin: Any, world: World, built: BuiltSample) -> None:
    def ask(body: dict[str, Any]) -> Any:
        return admin[0].post(f"/api/v1/instances/{NAME}/actions/change-release", json=body, headers=admin[1])

    assert ask({}).status_code == 400 and ask({"releases": {}}).status_code == 400
    refused = ask({"releases": {"web": "v0"}})
    assert (refused.status_code, refused.json["detail"]) == (409, "It cannot go back.")
    store.update_env(NAME, STAGE="production")
    assert "confirm_production" in ask({"releases": {"web": "v2"}}).json["detail"]


def test_new_code_that_does_not_answer_is_put_back(world: World, built: BuiltSample) -> None:
    built.ready = False
    with pytest.raises(JobError, match="failed at starting Sample; the instance was put back"):
        operations.update_code(world.job(), NAME)
    assert env()[0] == "built:1" and inside(world, "data.txt").read_text() == "rows\n"


# ------------------------------------------------------------------ after a push


@pytest.fixture
def followed(world: World, built: BuiltSample, monkeypatch: pytest.MonkeyPatch) -> Iterator[BuiltSample]:
    """The instance gets new code by itself, as it will once the switch is open."""
    monkeypatch.setattr(app_updates, "OPEN", True)
    store.update_env(NAME, AUTO_UPDATE="true", STAGE="staging")
    live.change({"update_triggers": "polling"})
    yield built
    live.change(dict.fromkeys(live.overrides()))
    deploy_queue.take(NAME)


def pushed(world: World, **details: Any) -> Job:
    """The job of an update after a push, as far as it gets."""
    job = Job(NAME, "Automatic update", "update", "system")
    job.details = {"build": "push", **details}
    jobs._run_locked(job, operations.update_code, (NAME,))
    return job


def failure() -> dict[str, Any]:
    return dict(STATE.get(NAME).get("update_failed") or {})


def because(code: str, **values: str) -> JobError:
    return JobError("it failed", info=build_reasons.info(build_reasons.reason(code, **values)))


def test_a_push_brings_the_code_of_the_followed_apps(world: World, followed: BuiltSample) -> None:
    followed.new_code = lambda *args: pytest.fail("everything was asked for")  # type: ignore[method-assign]
    assert pushed(world).status == "success"
    assert env() == ("built:2", "2") and followed.builds == 1


def test_code_that_cannot_be_built_is_not_tried_again_by_itself(world: World, followed: BuiltSample) -> None:
    followed.unbuilt = because("package_missing", app="shop (main)", package="gone")
    job = pushed(world)
    assert job.status == "failed" and env()[0] == "built:1" and kinds() == []
    kept = failure()
    assert kept["target"] == "two" and kept["job"] == job.id and kept["rolled_back"] and kept["next_try"] is None
    assert "needs the package gone" in kept["message"] and "still has the version from before" in kept["message"]
    shown = update_failure(kept)  # the web app says it in the reader's language
    assert shown is not None and shown["next_try"] is None and shown["build"] == {
        "kept": "version", "reasons": [{"code": "package_missing", "app": "shop (main)", "package": "gone"}],
    }  # fmt: skip
    again = pushed(world)
    assert again.status == "success" and followed.builds == 1  # stopped before anything was built
    assert "is not tried again automatically" in " ".join(note["text"] for note in again.notes)
    assert failure() == kept  # still shown
    followed.unbuilt = None
    followed.new = NewCode("built:3", Needs(Answer.NO), "three", "web 1 to 3")  # a fix was pushed
    assert pushed(world).status == "success" and env()[0] == "built:3" and not failure()


def test_a_download_that_failed_is_tried_again(world: World, followed: BuiltSample) -> None:
    followed.unbuilt = because("app_download", app="shop (main)")
    first = pushed(world)
    assert first.status == "failed" and "tried again at the next check" in str(first.hint)
    assert not update_retries.settled(NAME, "two")
    shown = update_failure(failure())
    assert shown is not None and shown["next_try"] <= shown["failed_at"] and shown["build"]
    pushed(world)
    assert failure()["counts"] == {"download": 2} and update_retries.settled(NAME, "two")  # after a pause
    STATE.update(NAME, update_failed={**failure(), "next_try": 0.0})
    followed.unbuilt = None
    assert pushed(world).status == "success" and env()[0] == "built:2" and not failure()


def test_a_repository_that_cannot_be_read_leaves_nothing_behind(world: World, followed: BuiltSample) -> None:
    """Which code it was is not known, so the next check decides."""
    followed.new = because("app_download", app="shop (main)")  # type: ignore[assignment]
    assert pushed(world).status == "failed" and not failure()


def test_a_backup_that_failed_is_tried_again_a_few_times(
    world: World, followed: BuiltSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fails(*args: Any, **more: Any) -> None:
        raise JobError("no room for the backup")

    monkeypatch.setattr(backups, "create", fails)
    live.change({"update_backup_retry_times": 1})
    for tries in (1, 2):
        job = pushed(world)
        assert job.status == "failed" and env()[0] == "built:1"
        kept = failure()
        assert kept["tries"] == tries and "backing up the data" in kept["message"]
        assert (update_failure(kept) or {})["build"] is None  # nothing the web app has other words for
        assert (kept["next_try"] is None) == (tries == 2)  # the last try says so
        STATE.update(NAME, update_failed={**kept, "next_try": kept["next_try"] and 0.0})
    assert "not tried again automatically" in failure()["message"]
    pushed(world)
    assert followed.builds == 2


def test_a_migration_that_failed_is_not_tried_again(world: World, followed: BuiltSample) -> None:
    followed.fails = "false"
    assert pushed(world).status == "failed" and env()[0] == "built:1"
    assert update_retries.settled(NAME, "two") and pushed(world).status == "success" and followed.builds == 1


def test_a_failure_by_hand_is_left_to_the_person(
    world: World, built: BuiltSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(BuiltSample, "new_code", _cannot_build)
    with pytest.raises(JobError):
        built_code.update(world.job(), NAME, paused=False)
    assert not failure()  # as before


def test_a_job_that_finds_no_room_waits_again_until_the_longest_wait_is_over(
    world: World, followed: BuiltSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    """There was room when it started, and another build took it."""
    monkeypatch.setattr(deploy_queue, "later", lambda fn: None)
    followed.unbuilt = NoRoom(ServerProblem("memory", "Too little free memory.", 4 << 30, 1 << 30, 3600, "MEMORY"))
    since = time.time() - 600
    job = pushed(world, queued={"pushes": 3, "first_push": since, "short_since": since})
    assert job.status == "success" and not failure() and env()[0] == "built:1"
    assert "waits" in " ".join(note["text"] for note in job.notes)
    waiting = deploy_queue.item_of(NAME) or {}
    assert waiting["reason"] == "memory" and waiting["short_since"] == since and deploy_queue.pushes_of(waiting) == 3
    assert waiting["needed"] == 4 << 30 and waiting["user"] == "system" and waiting["details"]["build"] == "push"
    deploy_queue.take(NAME)
    job = pushed(world, queued={"pushes": 3, "short_since": time.time() - 3700})
    assert job.status == "failed" and deploy_queue.item_of(NAME) is None
    assert "too little free memory" in failure()["message"] and failure()["next_try"] is None


def test_an_instance_that_became_production_meanwhile_is_not_touched(world: World, followed: BuiltSample) -> None:
    store.update_env(NAME, STAGE="production")
    job = pushed(world)
    assert job.status == "success" and followed.builds == 0 and env()[0] == "built:1"
    assert "not updated by itself" in " ".join(note["text"] for note in job.notes)


@pytest.mark.parametrize("why", ["build", "migration"])
def test_the_people_of_the_project_are_told_once_for_the_same_code(
    world: World, followed: BuiltSample, monkeypatch: pytest.MonkeyPatch, why: str
) -> None:
    project = projects.create_plain(name=f"Told {why}", odoo_version="", edition="", framework="sample", user="t")
    store.update_env(NAME, PROJECT=project["id"])
    if why == "build":
        followed.unbuilt = because("app_download", app="shop (main)")  # tried again, and fails again
    else:
        followed.fails = "false"
    first = pushed(world)
    pushed(world)
    told = [one for one in centre.activity_for({"name": "admin1", "role": "admin"}) if one["project"] == project["id"]]
    assert len(told) == 1 and told[0]["kind"] == "build_failed" and told[0]["text"] == failure_of(first)
    assert told[0]["title"] == f"New code of {NAME} failed" and told[0]["link"] == f"/i/{NAME}/activity?job={first.id}"
    projects.remove(project["id"])


def failure_of(job: Job) -> str:
    return str(job.hint)


def test_a_newer_push_replaces_an_update_that_changed_nothing_yet(
    world: World, followed: BuiltSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    job = Job(NAME, "Automatic update", "update", "system")
    job.details = {"build": "push"}
    build = BuiltSample.pushed_code

    def meanwhile(self: BuiltSample, *args: Any) -> NewCode | None:
        assert job.ask_to_stop()
        return build(self, *args)

    monkeypatch.setattr(BuiltSample, "pushed_code", meanwhile)
    jobs._run_locked(job, operations.update_code, (NAME,))
    assert job.superseded and env()[0] == "built:1" and kinds() == [] and not failure()


def _cannot_build(*_: object) -> NewCode:
    raise CommandFailed("command failed: docker buildx bake ...")


def test_code_that_cannot_be_built_changes_nothing_and_says_so(
    world: World, built: BuiltSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    before, running = store.read_env(NAME), set(world.engine.running.get(NAME, ()))
    for way, more in (("new_code", {}), ("code_at", {"releases": {"web": "v2"}})):
        monkeypatch.setattr(BuiltSample, way, _cannot_build)
        with pytest.raises(JobError) as raised:
            built_code.update(world.job(), NAME, paused=False, **more)
        assert "The instance was not changed: it still has the version from before." in str(raised.value.hint)
        assert (raised.value.info or {})["kept"] == "version"
    assert store.read_env(NAME) == before and kinds() == []
    assert set(world.engine.running.get(NAME, ())) == running


def test_an_app_of_another_project_is_named_nowhere_in_the_failure(
    world: World, built: BuiltSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = "https://github.com/acme/hidden-app"
    owner = {"id": "other"}
    monkeypatch.setattr(projects, "by_repository", lambda name: owner if name.lower() == "acme/hidden-app" else None)

    def fails(self: BuiltSample, job: Job, name: str, env: Mapping[str, str]) -> NewCode:
        job.write("fatal: hidden-app cannot be read\n")
        reason = build_reasons.reason("no_access", app="hidden-app (main)") | {build_reasons.URLS: url}
        raise JobError("the code of hidden-app could not be read", info=build_reasons.info(reason))

    monkeypatch.setattr(BuiltSample, "new_code", fails)

    def failed() -> tuple[str, dict[str, Any]]:
        job = world.job()
        jobs._run_locked(job, lambda one: built_code.update(one, NAME, paused=False), ())
        assert job.status == "failed" and "hidden-app" in "".join(job.log)  # the server's log has it
        return str(job.hint), dict(job.failure or {})

    hint, failure = failed()
    assert "hidden-app" not in hint + json.dumps(failure) and "another project" in hint
    store.update_env(NAME, PROJECT="other")  # the instance's own project
    hint, failure = failed()
    assert "hidden-app (main)" in hint and failure["lines"] and url not in hint + json.dumps(failure)


def test_a_failed_backup_stops_the_update_before_anything_changes(world: World, built: BuiltSample) -> None:
    inside(world, "data.txt").write_text("")
    with pytest.raises(ValueError, match="the backup has no data.txt"):
        operations.update_code(world.job(), NAME)
    assert env() == ("built:1", "") and kinds() == []
    assert not list((settings.manager_dir / "backup-secrets").glob("*"))


@pytest.fixture
def at_backup(world: World, built: BuiltSample, monkeypatch: pytest.MonkeyPatch) -> list[set[str]]:
    """What runs at each backup, of an instance with a service for visitors and one for background jobs. While any of
    the two runs, the data goes on changing after the backup."""
    monkeypatch.setattr(
        BuiltSample, "manifest", replace(SampleFramework.manifest, services=("web", "visitors", "worker"))
    )
    world.engine.up(world.job(), NAME)
    seen: list[set[str]] = []
    create = backups.create

    def spied(job: Job, name: str, *more: Any, **named: Any) -> list[Path]:
        seen.append(set(world.engine.running[NAME]))
        saved = create(job, name, *more, **named)
        if world.engine.running[NAME] & {"visitors", "worker"}:
            with inside(world, "data.txt").open("a") as data:
                data.write("written meanwhile\n")
        return saved

    monkeypatch.setattr(backups, "create", spied)
    return seen


ALL = {"web", "visitors", "worker"}


def test_nothing_written_is_lost_when_an_update_is_put_back(
    world: World, built: BuiltSample, at_backup: list[set[str]]
) -> None:
    built.fails = "false"
    with pytest.raises(JobError, match="put back to the code it had"):
        operations.update_code(world.job(), NAME)
    assert at_backup == [{"web"}] and inside(world, "data.txt").read_text() == "rows\n"
    assert world.engine.running[NAME] == ALL


def test_nothing_written_is_lost_when_another_release_is_put_back(
    world: World, built: BuiltSample, at_backup: list[set[str]]
) -> None:
    built.fails = "false"
    with pytest.raises(JobError, match="put back to the code it had"):
        operations.change_release(world.job(), NAME, {"web": "v2"})
    assert at_backup == [{"web"}] and world.engine.running[NAME] == ALL


@pytest.fixture
def writes(world: World, built: BuiltSample, monkeypatch: pytest.MonkeyPatch) -> BuiltSample:
    """The new code starts and people write, but it does not answer in time."""

    def answers(self: BuiltSample, env: Mapping[str, str]) -> bool:
        if env[KEY] == "built:2":
            with inside(world, "data.txt").open("a") as data:
                data.write("written after\n")
        return env[KEY] == "built:1"

    monkeypatch.setattr(BuiltSample, "answers", answers)
    return built


def undone() -> list[dict[str, Any]]:
    return [backup for backup in backups.of_instance(NAME) if backups.undone(backup["file"])]


@pytest.mark.parametrize("work", ["update", "release"])
def test_what_was_written_on_new_code_that_does_not_answer_is_kept(
    world: World, writes: BuiltSample, at_backup: list[set[str]], work: str
) -> None:
    with pytest.raises(JobError, match="put back to the code it had. Records written after the update are in") as said:
        if work == "update":
            operations.update_code(world.job(), NAME)
        else:
            operations.change_release(world.job(), NAME, {"web": "v2"})
    assert at_backup == [{"web"}, set()]  # nothing runs that could write when the second one begins
    assert env()[0] == "built:1" and inside(world, "data.txt").read_text() == "rows\n"
    assert world.engine.running[NAME] == ALL
    [kept] = undone()
    assert kept["kind"] == "manual" and kept["file"] in str(said.value)
    assert backups.details(kept["file"])["comment"] == "After the update, before it was undone"
    with zipfile.ZipFile(settings.backups_dir / kept["file"]) as archive:
        assert archive.read("data.txt") == b"rows\nmigrated\nwritten after\n"

    with pytest.raises(JobError, match="no such backup"):  # the latest one to restore is never this one
        operations.restore(world.job(), NAME)
    operations.restore(world.job(), NAME, kept["file"])  # only when someone chooses it
    assert "written after" in inside(world, "data.txt").read_text()


def test_nothing_is_kept_when_the_new_code_never_started_or_the_data_stays(world: World, writes: BuiltSample) -> None:
    writes.fails = "false"
    with pytest.raises(JobError, match="failed at migrating the data; the instance was put back to the code it had.$"):
        operations.update_code(world.job(), NAME)
    assert undone() == []
    writes.fails = ""
    writes.new = NewCode("built:2", Needs(Answer.NO, restart=True), "three", "web 1 to 2")
    with pytest.raises(JobError, match="failed at starting Sample"):
        operations.update_code(world.job(), NAME)
    assert undone() == [] and "written after" in inside(world, "data.txt").read_text()  # nothing was put back


@pytest.mark.parametrize("why", ["switched off", "no room"])
def test_the_update_is_undone_also_when_its_state_is_not_kept(
    world: World, writes: BuiltSample, monkeypatch: pytest.MonkeyPatch, why: str
) -> None:
    if why == "switched off":
        live.change({"update_keep_undone_state": False})
    else:
        monkeypatch.setattr(restore_preview, "free_disk", lambda: 1)
    job = world.job()
    with pytest.raises(JobError, match="the instance was put back to the code it had.$"):
        operations.update_code(job, NAME)
    assert undone() == [] and inside(world, "data.txt").read_text() == "rows\n" and world.running()
    assert ("could not be kept in a backup" in "".join(job.log)) is (why == "no room")


def test_an_instance_that_was_never_measured_is_judged_by_its_backup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved = tmp_path / "one.zip"
    with zipfile.ZipFile(saved, "w") as archive:
        archive.writestr("database.sql.gz", b"x" * 1000)
    monkeypatch.setattr(disk_use, "usage", lambda name: {"total_bytes": None})
    assert restore_preview.no_room_to_keep(NAME, [saved]) is None
    monkeypatch.setattr(restore_preview, "free_disk", lambda: 1000)
    assert "not enough free disk" in (restore_preview.no_room_to_keep(NAME, [saved]) or "")
    assert "size is not known" in (restore_preview.no_room_to_keep(NAME, [tmp_path / "gone.zip"]) or "")


def test_the_kept_state_goes_after_its_days_and_its_secrets_with_it(world: World, writes: BuiltSample) -> None:
    import os

    with pytest.raises(JobError):
        operations.update_code(world.job(), NAME)
    [kept] = undone()
    now, day = time.time(), 86400
    assert backup_retention.plan(now + 31 * day) == []  # the newest backup of the instance
    newer = settings.backups_dir / f"{NAME}__site__20990101-000000__manual.zip"
    shutil.copy(settings.backups_dir / backups.of_instance(NAME, ("before-update",))[0]["file"], newer)
    os.utime(newer, (now + 60, now + 60))
    assert backup_retention.plan(now + 29 * day) == []
    assert backup_retention.run(now + 31 * day) == [kept["file"]] and newer.exists()

    sealed = settings.manager_dir / "backup-secrets" / f"{kept['file']}.sealed"
    os.utime(sealed, (0, 0))
    built_code._sweep(world.job())
    assert not sealed.exists()


def test_an_update_without_a_migration_is_not_stopped_for_its_backup(
    world: World, built: BuiltSample, at_backup: list[set[str]]
) -> None:
    built.new = NewCode("built:2", Needs(Answer.NO, restart=True), "two", "web 1 to 2")
    operations.update_code(world.job(), NAME)
    assert at_backup == [ALL] and inside(world, "data.txt").read_text() == "rows\nwritten meanwhile\n"


def test_the_state_before_a_restore_and_a_rollback_is_the_last_one(
    world: World, built: BuiltSample, at_backup: list[set[str]]
) -> None:
    operations.backup(world.job(), NAME)
    operations.restore(world.job(), NAME)
    operations.rollback(world.job(), NAME)
    assert at_backup == [ALL, {"web"}, {"web"}] and world.engine.running[NAME] == ALL


@pytest.mark.parametrize("work", ["update", "restore", "rollback"])
def test_a_backup_that_fails_starts_the_instance_again(
    world: World, built: BuiltSample, at_backup: list[set[str]], work: str
) -> None:
    operations.backup(world.job(), NAME)
    if work == "rollback":
        operations.restore(world.job(), NAME)
    inside(world, "data.txt").write_text("")
    job = world.job()
    with pytest.raises(ValueError, match="the backup has no data.txt"):
        {"update": operations.update_code, "restore": operations.restore, "rollback": operations.rollback}[work](
            job, NAME
        )
    assert at_backup[-1] == {"web"} and world.engine.running[NAME] == ALL
    assert env() == ("built:1", "") and inside(world, "data.txt").read_text() == ""
    assert job.failed_step() != "Starting Sample"  # what failed is the backup


@pytest.mark.parametrize("work", [operations.update_code, operations.restore])
def test_a_backup_that_fails_leaves_a_sleeping_instance_asleep(
    world: World, built: BuiltSample, at_backup: list[set[str]], work: Any
) -> None:
    operations.backup(world.job(), NAME)
    operations.pause(world.job(), NAME)
    inside(world, "data.txt").write_text("")
    with pytest.raises(ValueError, match="the backup has no data.txt"):
        work(world.job(), NAME)
    assert not world.engine.running[NAME] and STATE.get(NAME)["paused"]


def test_nobody_writes_while_a_move_to_another_engine_is_backed_up(
    world: World, built: BuiltSample, at_backup: list[set[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    class Moved(Exception):
        pass

    def leave(*_: Any, **__: Any) -> None:
        raise Moved

    monkeypatch.setattr(engines, "offered", lambda: ["docker", "kubernetes"])
    monkeypatch.setattr(engines, "named", lambda kind: world.engine)
    monkeypatch.setattr(world.engine, "check_access", lambda: None)
    monkeypatch.setattr(operations, "_leave_engine", leave)
    with pytest.raises(JobError, match="cannot run on the Kubernetes engine yet"):
        operations.change_engine(world.job(), NAME, "kubernetes")
    assert not at_backup and world.engine.running[NAME] == ALL  # refused before the downtime
    monkeypatch.setattr(BuiltSample, "cluster_layout", lambda self: object())
    with pytest.raises(Moved):
        operations.change_engine(world.job(), NAME, "kubernetes")
    assert at_backup == [{"web"}] and inside(world, "data.txt").read_text() == "rows\n"


def test_nobody_writes_while_what_arrived_on_another_engine_is_kept(
    world: World, built: BuiltSample, at_backup: list[set[str]]
) -> None:
    operations._keep_what_arrived(world.job(), NAME, "kubernetes", "docker")
    assert at_backup == [{"web"}] and inside(world, "data.txt").read_text() == "rows\n"


def test_a_backup_that_fails_before_a_move_starts_everything_again(
    world: World, built: BuiltSample, at_backup: list[set[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(*_: Any, **__: Any) -> list[Path]:
        raise JobError("the disk is full")

    monkeypatch.setattr(backups, "create", full)
    with pytest.raises(JobError, match="the disk is full"):
        operations._keep_what_arrived(world.job(), NAME, "kubernetes", "docker")
    assert world.engine.running[NAME] == ALL and not STATE.get(NAME).get("switched_off")


def test_a_paused_instance_is_paused_again(world: World, built: BuiltSample) -> None:
    operations.pause(world.job(), NAME)
    operations.update_code(world.job(), NAME)
    assert env()[0] == "built:2" and not world.running() and STATE.get(NAME)["paused"]
    assert inside(world, "data.txt").read_text().endswith("migrated\n")


@pytest.fixture
def password(world: World, built: BuiltSample) -> str:
    """The administrator's password of the instance, as a creation leaves it."""
    store.update_env(NAME, **{store.ADMIN_SEALED: vault.encrypt("first-one", store.admin_password_label(NAME))})
    return "first-one"


def test_the_administrator_gets_a_new_password(world: World, password: str) -> None:
    job = world.job()
    admin_credential.rotate(job, NAME)
    new = admin_credential.reveal(NAME)
    assert new != password and len(new) >= 24
    assert inside(world, "password.txt").read_text() == new + "\n"
    assert new not in "".join(job.log) + json.dumps(job.result) and world.engine.running[NAME] == {"web"}


def test_a_password_that_may_not_have_arrived_is_not_shown(world: World, built: BuiltSample, password: str) -> None:
    built.fails = "false"
    with pytest.raises(JobError):
        admin_credential.rotate(world.job(), NAME)
    with pytest.raises(admin_credential.Uncertain):
        admin_credential.reveal(NAME)
    tried = inside(world, "password.txt").read_text()
    built.fails = ""
    admin_credential.rotate(world.job(), NAME)  # the same one again, which ends the doubt
    assert admin_credential.reveal(NAME) + "\n" == tried


@pytest.mark.parametrize("mark", ["paused", "switched_off"])
def test_a_new_password_leaves_a_sleeping_instance_asleep(world: World, password: str, mark: str) -> None:
    operations.pause(world.job(), NAME)
    STATE.update(NAME, paused=mark == "paused", switched_off=mark == "switched_off")
    admin_credential.rotate(world.job(), NAME)
    assert admin_credential.reveal(NAME) != password
    assert not world.engine.running[NAME] and STATE.get(NAME)[mark]


def test_the_shown_password_works_after_an_older_backup_is_restored(world: World, password: str) -> None:
    operations.backup(world.job(), NAME)
    [saved] = backups.of_instance(NAME)
    operations.restore(world.job(), NAME, saved["file"])
    assert not inside(world, "password.txt").exists()  # nothing was changed since: people may have set their own
    admin_credential.rotate(world.job(), NAME)
    store.update_env(NAME, **{store.ADMIN_CHANGED: int(time.time()) + 5})  # as if the backup were older
    inside(world, "password.txt").unlink()
    operations.restore(world.job(), NAME, saved["file"])
    assert inside(world, "password.txt").read_text() == admin_credential.reveal(NAME) + "\n"


def test_a_restore_goes_on_when_the_password_cannot_be_set(world: World, built: BuiltSample, password: str) -> None:
    operations.backup(world.job(), NAME)
    [saved] = backups.of_instance(NAME)
    admin_credential.rotate(world.job(), NAME)
    store.update_env(NAME, **{store.ADMIN_CHANGED: int(time.time()) + 5})  # as if the backup were older
    monkey = pytest.MonkeyPatch()
    monkey.setattr(BuiltSample, "admin_password", lambda self, new: ("web", Step(("false",))))
    job = world.job()
    try:
        operations.restore(job, NAME, saved["file"])
    finally:
        monkey.undo()
    assert world.engine.running[NAME] == {"web"} and "set a new one" in str(job.notes)


def test_a_backup_and_its_restore(world: World, built: BuiltSample) -> None:
    [path] = operations.backup(world.job(), NAME, "manual", "before the show")
    assert zipfile.ZipFile(path).namelist() == ["data.txt", "manifest.json"] and b"K3Y" not in path.read_bytes()
    about = json.loads(zipfile.ZipFile(path).read("manifest.json"))
    assert (about["framework"], about["comment"], about["kept_apart"]) == ("sample", "before the show", ["key.txt"])
    [mine] = backups.own_backups(NAME)
    assert "sample" in str(backups.problem(mine["file"], "19.0", "community"))  # never into an instance of Odoo
    assert not inside(world, "copy").exists()

    inside(world, "data.txt").write_text("lost\n")
    inside(world, "key.txt").write_text("other")
    job = world.job()
    operations.restore(job, NAME)
    assert inside(world, "data.txt").read_text() == "rows\nmigrated\n" and inside(world, "key.txt").read_text() == "K3Y"
    assert "K3Y" not in "".join(job.log) and not inside(world, "back").exists() and world.running()

    operations.rollback(world.job(), NAME)
    assert inside(world, "data.txt").read_text() == "lost\nmigrated\n"
    assert inside(world, "key.txt").read_text() == "other"


def test_a_backup_of_another_instance_is_refused(world: World, built: BuiltSample) -> None:
    [path] = operations.backup(world.job(), NAME)
    store.update_env(NAME, INSTANCE_ID="f" * 32)  # a later instance of the same name
    with pytest.raises(JobError, match="of another instance, and is not restored here"):
        operations.restore(world.job(), NAME, path.name)
    assert inside(world, "data.txt").read_text() == "rows\n"


def test_old_secrets_go_when_their_backup_is_gone(world: World, built: BuiltSample) -> None:
    import os

    [first] = operations.backup(world.job(), NAME)
    sealed = settings.manager_dir / "backup-secrets" / f"{first.name}.sealed"
    os.utime(sealed, (0, 0))
    built_code._sweep(world.job())
    assert sealed.exists()  # its backup is here
    first.unlink()
    live.change({})
    built_code._sweep(world.job())
    assert not sealed.exists()


def test_the_images_are_cleaned_up_after_a_deletion(world: World, built: BuiltSample) -> None:
    operations.delete(world.job(), NAME, no_backup=True)
    assert built.removed == ["built:0", "built:1", "built:2"]


def test_no_image_is_removed_while_another_job_may_need_it(
    world: World, built: BuiltSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An image is built before any .env names it, and the one from before is needed when an update is put back."""
    own, others = world.job(), Job(OTHER, "Create", "create", "admin1")
    monkeypatch.setattr(jobs, "live", lambda: [own, others])
    built_code.clean_up(own, built)
    assert not built.busy  # an Odoo instance is created
    others.details["framework"] = "sample"
    built_code.clean_up(own, built)
    assert built.busy
    monkeypatch.setattr(jobs, "live", lambda: [own, world.job()])  # another job of an instance that exists
    built_code.clean_up(own, built)
    assert built.busy
    # its own job, one of the panel itself, and one of an instance that is gone need no image
    monkeypatch.setattr(
        jobs,
        "live",
        lambda: [own, Job("panel:images", "Look", "plugin", "admin1"), Job("gone", "Stop", "stop", "admin1")],
    )
    built_code.clean_up(own, built)
    assert not built.busy
    store.update_env(NAME, FRAMEWORK="odoo")  # the instance of the other job runs another framework
    monkeypatch.setattr(jobs, "live", lambda: [own, world.job()])
    built_code.clean_up(own, built)
    assert not built.busy


def plan(**more: Any) -> dict[str, Any]:
    return {
        "name": OTHER, "framework": "sample", "engine": "fake", "version": "1.0", "stage": "development",
        "ports": store.reserve_ports({}, port="SAMPLE_PORT"), "repo": "", "branch": "", "auto_update": False,
        "auto_upgrade": True, "auto_pause": True, "delete_after_days": 3, "created_by": "admin1",
        "apps": [{"name": "web", "url": "https://git.example.com/web", "ref": "v1.0.0"}], **more,
    }  # fmt: skip


def test_an_instance_is_created(world: World, built: BuiltSample) -> None:
    job = world.job(OTHER)
    operations.create(job, plan())
    found = store.read_env(OTHER)
    assert (found["FRAMEWORK"], found["ENGINE"], found["SAMPLE_VERSION"], found[KEY]) == (
        "sample", "fake", "1.0", "built:1",
    )  # fmt: skip
    assert not {"ODOO_VERSION", "ODOO_PORT", "DB_NAME", "EDITION", "MASTER_PASSWORD"} & set(found)
    assert world.running(OTHER) and OTHER in world.exposure.exposed
    password = store.admin_password(OTHER)
    assert world.engine.inside(OTHER, "web", "/made.txt").read_text() == f"root {password}\n"
    assert world.engine.inside(OTHER, "web", "/address.txt").read_text() == f"https://{OTHER}.example.com\n"
    # the password is in neither the log, nor the result, nor .env as it is
    shown = "".join(job.log) + json.dumps(job.result) + (store.folder(OTHER) / ".env").read_text()
    assert password not in shown and job.result["login"] == "Boss"
    assert (store.folder(OTHER) / "config").stat().st_mode & 0o777 == 0o700
    assert monitor._address_cmds(OTHER, "https://x.example.com")[0][-1] == "https://x.example.com"


def test_a_failed_creation_leaves_nothing(world: World, built: BuiltSample) -> None:
    built.fails = "false"
    with pytest.raises(JobError):
        operations.create(world.job(OTHER), plan())
    assert not store.folder(OTHER).exists() and OTHER not in world.exposure.exposed
    assert not (world.engine.root / OTHER).exists() and not STATE.get(OTHER)


def test_code_that_cannot_be_built_creates_nothing_and_says_so(
    world: World, built: BuiltSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(BuiltSample, "first_code", _cannot_build)
    with pytest.raises(JobError) as raised:
        operations.create(world.job(OTHER), plan())
    assert "No instance was created." in str(raised.value.hint)
    assert not store.folder(OTHER).exists()


def test_a_creation_from_a_backup_says_it_cannot_yet(world: World, built: BuiltSample) -> None:
    with pytest.raises(JobError, match="cannot start from a backup yet"):
        operations.create(world.job(OTHER), plan(from_backup="x.zip"))


def test_the_job_keeps_the_last_lines_of_a_service_that_failed(
    world: World, built: BuiltSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fails(job: Job, name: str, *services: str, **options: Any) -> None:
        raise JobError("command failed: up")

    monkeypatch.setattr(world.engine, "up", fails)
    monkeypatch.setattr(
        world.engine, "last_words", lambda name, lines: {"web": "GET /x?token=abc123\nno memory left"}, raising=False
    )
    job = world.job()
    with pytest.raises(JobError, match="command failed: up"):
        operations.restart(job, NAME)
    log = "".join(job.log)
    assert "The last lines of web:" in log and "no memory left" in log and "abc123" not in log

    def broken(name: str, lines: int) -> dict[str, str]:
        raise OSError("gone")

    monkeypatch.setattr(world.engine, "last_words", broken, raising=False)
    with pytest.raises(JobError, match="command failed: up"):
        operations.restart(world.job(), NAME)
