"""A copy of production is made safe before anything of it runs, or it never runs (instances/built_code.py), with the
sample framework and commands that really run."""

from __future__ import annotations

import os
import time
import zipfile
from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import Any

import pytest
from tests.sample_framework import SampleFramework
from tests.test_built_code import KEY, BuiltSample, inside, plan
from tests.test_built_code import built as built
from tests.test_framework_lifecycle import NAME, OTHER, World
from tests.test_framework_lifecycle import world as world

from sudoo import frameworks
from sudoo.config import live, settings
from sudoo.core import jobs
from sudoo.core.jobs import Job, JobError
from sudoo.core.state import STATE
from sudoo.engines.docker import DockerEngine
from sudoo.frameworks import data
from sudoo.frameworks.copies import Ask, SafeCopy
from sudoo.frameworks.update import Installation, Needs, NewCode, Step
from sudoo.instances import backups, built_code, integrity, operations, store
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
        found.happened("mark" if values.get(MARK) else "open")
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


# ------------------------------------------------------------------ refreshing a copy


def refreshed(world: World, copies: CopiedSample) -> Job:
    copies.events.clear()
    job = world.job(OTHER)
    built_code.refresh(job, OTHER)
    return job


def test_a_refreshed_copy_is_made_anew_in_its_place(world: World, copies: CopiedSample) -> None:
    make(world)
    mine = lambda path: world.engine.inside(OTHER, "web", path)  # noqa: E731
    password, port = store.admin_password(OTHER), store.read_env(OTHER)["SAMPLE_PORT"]
    mine("/data.txt").write_text("changed in the copy\n")
    mine("/left.txt").write_text("a file of the copy")
    inside(world, "data.txt").write_text("newer rows\n")
    store.update_env(NAME, **{KEY: "built:2"})  # production got other code since
    job = refreshed(world, copies)
    # as for a new copy: after the mark, nothing of the application ran before it was safe
    assert copies.events[0][0] == "mark"
    assert copies.events[1:] == [("clean", {"db"}), ("check", {"db"}), ("open", set())]
    assert mine("/data.txt").read_text() == "newer rows\n" and not mine("/left.txt").exists()
    env = store.read_env(OTHER)
    assert env[KEY] == "built:2" and env[MARK] == "" and env["COPY_OF"] == NAME and env["STAGE"] == "staging"
    assert store.admin_password(OTHER) == password and env["SAMPLE_PORT"] == port
    assert mine("/password.txt").read_text().strip() == password
    assert world.running(OTHER) and world.running(NAME)
    assert [found["kind"] for found in backups.of_instance(OTHER)] == ["before-restore"]
    assert any("The state before is kept as" in note["text"] for note in job.notes)
    assert inside(world, "data.txt").read_text() == "newer rows\n"  # production is as it was


def test_the_mark_is_there_before_the_old_data_goes(
    world: World, copies: CopiedSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    make(world)
    seen: list[str] = []
    remove = world.engine.remove

    def removed(job: Job, name: str, **more: Any) -> None:
        seen.append(store.read_env(name)[MARK])
        remove(job, name, **more)

    monkeypatch.setattr(world.engine, "remove", removed)
    refreshed(world, copies)
    assert seen == [NAME]


@pytest.mark.parametrize(("what", "value"), [("cleaning", "exit 1"), ("on", True), ("fails", "false")])
def test_a_refresh_that_fails_leaves_the_copy_off_and_can_be_repeated(
    world: World, copies: CopiedSample, what: str, value: Any
) -> None:
    make(world)
    before = getattr(copies, what)
    setattr(copies, what, value)
    with pytest.raises(JobError, match="could not be refreshed") as raised:
        refreshed(world, copies)
    assert "Refresh it again, or delete it" in str(raised.value.hint)
    assert not world.engine.running.get(OTHER) and store.read_env(OTHER)[MARK] == NAME
    with pytest.raises(JobError, match="was not finished"):
        operations.wake(world.job(OTHER), OTHER)
    assert world.running(NAME)
    setattr(copies, what, before)
    refreshed(world, copies)
    assert world.running(OTHER) and store.read_env(OTHER)[MARK] == ""


@pytest.mark.parametrize("back", [operations.rollback, lambda job, name: operations.restore(job, name, None)])
def test_an_unfinished_copy_cannot_go_back_and_a_finished_one_can(
    world: World, copies: CopiedSample, back: Callable[[Job, str], None]
) -> None:
    make(world)
    operations.backup(world.job(OTHER), OTHER)
    world.engine.inside(OTHER, "web", "/data.txt").write_text("rows of the copy\n")
    store.update_env(NAME, **{KEY: "built:2"})  # production got other code since
    copies.cleaning, before = "exit 1", copies.cleaning
    with pytest.raises(JobError, match="could not be refreshed"):
        refreshed(world, copies)
    env, job = store.read_env(OTHER), world.job(OTHER)
    with pytest.raises(JobError, match="was not finished"):
        back(job, OTHER)
    assert store.read_env(OTHER) == env and not job.notes and not world.engine.running.get(OTHER)
    copies.cleaning = before
    refreshed(world, copies)
    operations.rollback(world.job(OTHER), OTHER)
    assert world.engine.inside(
        OTHER, "web", "/data.txt"
    ).read_text() == "rows of the copy\nmigrated\n" and world.running(OTHER)


def test_nothing_changes_when_the_state_before_cannot_be_kept(
    world: World, copies: CopiedSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    make(world)
    create = backups.create

    def fails(job: Job, name: str, kind: str = "manual", **more: Any) -> Any:
        if kind == "before-restore":
            raise JobError("the disk is full")
        return create(job, name, kind, **more)

    monkeypatch.setattr(backups, "create", fails)
    with pytest.raises(JobError, match="the disk is full"):
        refreshed(world, copies)
    assert copies.events == [] and world.running(OTHER) and store.read_env(OTHER)[MARK] == ""


def test_rollback_brings_back_the_state_and_the_code_of_the_copy(world: World, copies: CopiedSample) -> None:
    make(world)
    data = world.engine.inside(OTHER, "web", "/data.txt")
    data.write_text("changed in the copy\n")
    store.update_env(OTHER, **{KEY: "built:9"})  # a newer release, tried in the copy
    refreshed(world, copies)
    assert store.read_env(OTHER)[KEY] == "built:1" and data.read_text() == "rows\n"
    operations.rollback(world.job(OTHER), OTHER)
    assert store.read_env(OTHER)[KEY] == "built:9" and data.read_text().startswith("changed in the copy\n")
    # and forward again: the state from before the rollback goes with production's code
    [again] = [found["file"] for found in backups.of_instance(OTHER) if found["kind"] == "before-rollback"]
    operations.restore(world.job(OTHER), OTHER, again)
    assert store.read_env(OTHER)[KEY] == "built:1" and data.read_text().startswith("rows\n")


def test_the_code_of_a_kept_state_is_not_cleaned_up(world: World, copies: CopiedSample) -> None:
    make(world)
    store.update_env(OTHER, **{KEY: "built:9"})
    asked: list[set[str]] = []
    copies.clean_up_images = lambda envs, busy: asked.append({env.get(KEY, "") for env in envs}) or []  # type: ignore[method-assign]
    refreshed(world, copies)
    assert asked == [{"built:1", "built:9"}]


def test_the_backup_before_can_be_left_out(world: World, copies: CopiedSample) -> None:
    make(world)
    copies_before = len(backups.of_instance(OTHER))
    live._current = live._current.model_copy(update={"copy_refresh_backup": False})
    try:
        refreshed(world, copies)
    finally:
        live._current = live._current.model_copy(update={"copy_refresh_backup": True})
    assert len(backups.of_instance(OTHER)) == copies_before == 0


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ((OTHER, {"COPY_OF": ""}), "is not a safe copy"), ((OTHER, {"STAGE": "production"}), "is a production instance now"),
        ((OTHER, {"COPY_OF": "gone"}), "does not exist any more"), ((NAME, {"STAGE": "staging"}), "any more"),
    ],
)  # fmt: skip
def test_what_cannot_be_refreshed(
    world: World, copies: CopiedSample, change: tuple[str, dict[str, str]], why: str
) -> None:
    make(world)
    store.update_env(change[0], **change[1])
    with pytest.raises(JobError, match=why):
        refreshed(world, copies)
    assert copies.events == [] and world.running(OTHER)


def test_a_copy_moved_to_production_while_production_is_copied_keeps_its_data(
    world: World, copies: CopiedSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Copying may wait half an hour for production, and a busy instance can get another stage meanwhile."""
    make(world)
    data = world.engine.inside(OTHER, "web", "/data.txt")
    data.write_text("somebody's work\n")
    copy = built_code._copy

    def meanwhile(job: Job, source: str, framework: Any) -> Any:
        found = copy(job, source, framework)
        store.update_env(OTHER, STAGE="production")
        return found

    monkeypatch.setattr(built_code, "_copy", meanwhile)
    with pytest.raises(JobError, match="is a production instance now"):
        refreshed(world, copies)
    assert copies.events == [] and world.running(OTHER) and store.read_env(OTHER)[MARK] == ""
    assert world.engine.inside(OTHER, "web", "/data.txt").read_text() == "somebody's work\n"


def test_the_job_of_a_copy_does_not_say_whose_copy_it_is(world: World, copies: CopiedSample) -> None:
    """Its steps and notes are for everybody who sees the copy."""

    def said(job: Job) -> str:
        return str([[step["title"] for step in job.steps], job.notes, job.expected_steps])

    assert NAME not in said(make(world)).replace(OTHER, "")
    job = refreshed(world, copies)
    assert NAME not in said(job).replace(OTHER, "") and "production" in said(job)


def notes_of(job: Job) -> str:
    return " ".join(str(note) for note in job.notes)


@pytest.mark.parametrize("without_backup", [False, True])
def test_deleting_an_unfinished_copy_keeps_the_last_state_it_had(
    world: World, copies: CopiedSample, without_backup: bool
) -> None:
    """The refresh saved people's work first; what it left behind is not safe, so it is not kept."""
    make(world)
    world.engine.inside(OTHER, "web", "/data.txt").write_text("somebody's work\n")
    operations.backup(world.job(OTHER), OTHER, "daily")
    refreshed(world, copies)
    [kept] = backups.of_instance(OTHER, ("before-restore",))
    held = (settings.backups_dir / kept["file"]).read_bytes()
    secrets_folder = built_code._secrets_folder()
    secret = data.unseal(kept["file"], secrets_folder)
    assert secret
    store.update_env(OTHER, **{MARK: NAME})
    told: list[tuple[str, str, list[str]]] = []
    backups.on_created(listener := lambda name, kind, paths: told.append((name, kind, [p.name for p in paths])))
    job = world.job(OTHER)
    try:
        operations.delete(job, OTHER, without_backup)
    finally:
        backups._CREATED.remove(listener)
    [left] = backups.of_instance(OTHER)  # the daily one goes, as for any deleted instance
    assert (left["kind"], left["created"]) == ("deletion", kept["created"])
    assert (settings.backups_dir / left["file"]).read_bytes() == held
    assert data.unseal(left["file"], secrets_folder) == secret and data.unseal(kept["file"], secrets_folder) == {}
    assert left["file"] in notes_of(job) and told == [(OTHER, "deletion", [left["file"]])]
    assert not store.exists(OTHER)


def test_the_newest_state_is_the_one_that_is_kept(world: World, copies: CopiedSample) -> None:
    """Nothing has to be made of a backup taken by hand after the last refresh: it stays anyway."""
    make(world)
    refreshed(world, copies)
    time.sleep(1.1)  # the names of backups count seconds
    operations.backup(world.job(OTHER), OTHER)
    [by_hand] = backups.of_instance(OTHER, ("manual",))
    store.update_env(OTHER, **{MARK: NAME})
    job = world.job(OTHER)
    operations.delete(job, OTHER)
    assert [found["file"] for found in backups.of_instance(OTHER)] == [by_hand["file"]]
    assert by_hand["file"] in notes_of(job)


def test_an_unfinished_copy_that_never_was_finished_leaves_nothing(world: World, copies: CopiedSample) -> None:
    """Neither started for a backup, nor is anything removed or said to be kept."""
    make(world)
    earlier = settings.backups_dir / f"{OTHER}__data__20260101-000000__daily.zip"  # of a deleted one of the same name
    earlier.write_bytes(b"")
    os.utime(earlier, (1_700_000_000, 1_700_000_000))
    before = {found["file"] for found in backups.all_backups()}
    store.update_env(OTHER, **{MARK: NAME})
    job = world.job(OTHER)
    try:
        operations.delete(job, OTHER)
        assert not store.exists(OTHER) and {found["file"] for found in backups.all_backups()} == before
    finally:
        earlier.unlink()
    assert "not finished" in notes_of(job) and "kept" not in notes_of(job)


def test_the_log_of_a_copys_job_does_not_name_production(
    world: World, copies: CopiedSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The lines of a failed step are shown to people who may read the copy's logs."""

    def fails(job: Job, name: str, *more: Any, **options: Any) -> None:
        job.write(f"$ docker compose -p odoo-{name}\n{name}__data__1.zip: no space left\n")
        raise JobError(f"the disk of {name} is full")

    make(world)
    monkeypatch.setattr(backups, "create", fails)
    job = Job(OTHER, "Refresh", "restore", "tests")
    jobs._run_locked(job, built_code.refresh, (OTHER,))
    assert job.status == "failed" and "no space left" in "".join(job.log)
    assert NAME not in "".join(job.log) and NAME not in str((job.failure, job.hint, job.steps, job.notes))


def left_unfinished(world: World, copies: CopiedSample) -> tuple[Any, Any]:
    """An unfinished copy with a daily backup and a newer kept state: both, newest first."""
    make(world)
    operations.backup(world.job(OTHER), OTHER, "daily")
    time.sleep(1.1)  # the names of backups count seconds
    refreshed(world, copies)
    store.update_env(OTHER, **{MARK: NAME})
    newest, before = backups.own_backups(OTHER)
    assert (newest["kind"], before["kind"]) == ("before-restore", "daily")
    return newest, before


def test_the_last_state_of_an_unfinished_copy_does_not_expire(world: World, copies: CopiedSample) -> None:
    """It is all that is left of people's work until the copy is refreshed or deleted, days later."""
    newest, _ = left_unfinished(world, copies)
    later = time.time() + (settings.rollback_hours + 1) * 3600
    assert newest["file"] not in [found["file"] for found in backups.expired_snapshots(later)]
    store.update_env(OTHER, **{MARK: ""})
    assert newest["file"] in [found["file"] for found in backups.expired_snapshots(later)]


def test_a_damaged_state_is_not_taken_for_the_last_good_one(world: World, copies: CopiedSample) -> None:
    newest, before = left_unfinished(world, copies)
    path = settings.backups_dir / newest["file"]
    content = bytearray(path.read_bytes())
    with zipfile.ZipFile(path) as archive:
        first = archive.infolist()[0]
    content[first.header_offset + 30 + len(first.filename) + 20] ^= 0xFF  # in what it holds; its directory is whole
    path.write_bytes(content)
    assert zipfile.is_zipfile(path)
    job = world.job(OTHER)
    operations.delete(job, OTHER)
    [left] = backups.of_instance(OTHER)
    assert (left["kind"], left["created"]) == ("deletion", before["created"])
    assert left["file"] in notes_of(job) and "damaged" in notes_of(job)


def test_when_every_state_is_damaged_nothing_is_removed(world: World, copies: CopiedSample) -> None:
    states = left_unfinished(world, copies)
    for state in states:
        path = settings.backups_dir / state["file"]
        path.write_bytes(path.read_bytes()[:100])
    job = world.job(OTHER)
    operations.delete(job, OTHER)
    assert {found["file"] for found in backups.of_instance(OTHER)} == {state["file"] for state in states}
    assert "is kept" not in notes_of(job)


def test_a_last_state_whose_passwords_cannot_be_read(world: World, copies: CopiedSample) -> None:
    """Deleted only by somebody who says so and may; the state is kept all the same, and the job says what it lacks."""
    newest, _ = left_unfinished(world, copies)
    data._sealed_file(newest["file"], built_code._secrets_folder()).write_text("not what was sealed")
    job = world.job(OTHER)
    with pytest.raises(JobError, match="passwords"):
        operations.delete(job, OTHER)
    assert store.exists(OTHER) and backups.path_of(newest["file"])
    assert "Sudoo.sh: " in "".join(job.log)
    job = world.job(OTHER)
    operations.delete(job, OTHER, True)
    [left] = backups.of_instance(OTHER)
    assert not store.exists(OTHER) and (left["kind"], left["created"]) == ("deletion", newest["created"])
    assert left["file"] in notes_of(job) and "passwords" in notes_of(job)


def test_the_code_of_the_kept_state_is_known_before_it_has_its_new_name(
    world: World, copies: CopiedSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    newest, _ = left_unfinished(world, copies)
    code = built_code._codes(OTHER)[newest["file"]]

    def cut_off(path: Any, target: Any) -> Any:
        raise KeyboardInterrupt

    monkeypatch.setattr(type(settings.backups_dir), "rename", cut_off)
    with pytest.raises(KeyboardInterrupt):
        backups.keep_last_state(world.job(OTHER), OTHER)
    known = STATE.get(OTHER)["code_then"]
    assert code and known[newest["file"]] == code
    assert known[newest["file"].replace("__before-restore", "__deletion")] == code


@pytest.mark.parametrize("own", ["live-test", "test-live", "live-live"])
def test_the_jobs_own_name_stays_when_productions_is_in_it(own: str) -> None:
    """A masked "********-test" would tell the name to whoever knows the instance."""
    job = Job(own, "Test", "test", "tests")
    job.mask_name("live")
    job.write(f"odoo-{own}-db-1 {own}__data.zip odoo-live-db-1 live__data.zip")
    assert "".join(job.log) == f"odoo-{own}-db-1 {own}__data.zip odoo-********-db-1 ********__data.zip"


def test_productions_name_is_hidden_whole_when_the_jobs_own_is_in_it() -> None:
    job = Job("live", "Test", "test", "tests")
    job.mask_name("live-shop")
    job.write("live-shop__data.zip live__data.zip")
    assert "".join(job.log) == "********__data.zip live__data.zip"


def test_a_masked_name_is_hidden_only_where_it_stands_alone() -> None:
    job = Job(OTHER, "Test", "test", "tests")
    job.mask_name("live")
    job.write("odoo-live-db-1 live__data.zip deliver alive /live/ live")
    assert "".join(job.log) == "odoo-********-db-1 ********__data.zip deliver alive /********/ ********"


def test_a_finished_copy_is_still_backed_up_before_it_is_deleted(world: World, copies: CopiedSample) -> None:
    make(world)
    operations.delete(world.job(OTHER), OTHER)
    assert [found["kind"] for found in backups.of_instance(OTHER)] == ["deletion"]


def test_one_instance_never_stops_the_check_of_the_others(
    world: World, copies: CopiedSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One of a framework this panel does not have, and one whose check fails for another reason."""
    make(world)
    monkeypatch.setattr(store, "names", lambda: ["broken", NAME, OTHER])
    monkeypatch.setattr(integrity, "_inspect_all", lambda full=True: {})
    checked: list[str] = []

    def findings(name: str, containers: Any = None) -> list[integrity.Finding]:
        if name == "broken":
            raise RuntimeError("its record cannot be read")
        return []

    monkeypatch.setattr(integrity, "findings", findings)
    monkeypatch.setattr(integrity, "handle", lambda name, found: checked.append(name))
    store.update_env(NAME, FRAMEWORK="elsewhere")
    assert integrity.unfinished(NAME) is False
    integrity.check_all(force=True)
    assert checked == [NAME, OTHER]


def test_docker_removes_the_networks_and_keeps_the_data(monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[list[str]] = []
    monkeypatch.setattr(Job, "run", lambda job, cmd, timeout=None, input=None: ran.append(cmd))
    DockerEngine().take_down(Job(NAME, "Test", "test", "tests"), NAME)
    assert ran[0][-2:] == ["down", "--remove-orphans"] and "-v" not in ran[0]


def test_the_automatic_repair_does_not_start_an_unfinished_copy(
    world: World, copies: CopiedSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What the panel leaves when it is stopped in the middle: the database runs, the application is not there yet."""
    make(world)
    world.engine.stop(world.job(OTHER), OTHER, "web")
    gone = integrity.Finding("web", "web was removed")
    monkeypatch.setattr(integrity, "_inspect_all", lambda full=True: {})
    monkeypatch.setattr(integrity, "findings", lambda name, containers=None: [gone] if name == OTHER else [])
    begun: list[str] = []
    monkeypatch.setattr(integrity, "_maybe_repair", lambda name, found, signature: begun.append(name))
    store.update_env(OTHER, **{MARK: NAME})
    for _ in range(3):
        integrity.check_all(force=True)
    assert begun == [] and not STATE.get(OTHER).get("drift")
    with pytest.raises(JobError, match="was not finished"):
        operations.repair(world.job(OTHER), OTHER)
    store.update_env(OTHER, **{MARK: ""})
    for _ in range(3):
        integrity.check_all(force=True)
    assert begun  # a finished one is repaired as any other instance


def test_an_unfinished_copy_that_runs_is_stopped_by_the_check(
    world: World, copies: CopiedSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The automatic repair of versions before 3.18.0 could start one; the update alone does not stop it."""
    make(world)
    monkeypatch.setattr(integrity, "_inspect_all", lambda full=True: {})
    monkeypatch.setattr(integrity, "findings", lambda name, containers=None: [])
    monkeypatch.setattr(built_code, "_stopped_at", {})
    begun: list[Job] = []

    def start(name: str, action: str, kind: str, fn: Any, *args: Any, user: str = "") -> Job:
        begun.append(Job(name, action, kind, user))
        fn(begun[-1], *args)
        return begun[-1]

    monkeypatch.setattr(jobs, "start", start)
    running, others = set(world.engine.running[OTHER]), set(world.engine.running[NAME])
    integrity.check_all(force=True)
    assert not begun and world.engine.running[OTHER] == running  # a finished copy is never touched

    store.update_env(OTHER, **{MARK: NAME})
    integrity.check_all(force=True)
    [job] = begun
    assert (job.instance, job.action) == (OTHER, built_code.STOP_UNFINISHED)
    assert "Refresh it from production, or delete it" in notes_of(job) and NAME not in notes_of(job)
    data_services = set(frameworks.of(OTHER).data_services)
    assert running - data_services and world.engine.running[OTHER] == running & data_services
    assert store.read_env(OTHER)[MARK] == NAME and world.engine.running[NAME] == others
    integrity.check_all(force=True)
    assert len(begun) == 1

    world.engine.running[OTHER] = set(running)  # it runs again: not asked at every check, but after the time set
    integrity.check_all(force=True)
    assert len(begun) == 1
    built_code._stopped_at[OTHER] -= settings.copy_stop_retry_seconds
    integrity.check_all(force=True)
    assert len(begun) == 2 and world.engine.running[OTHER] == running & data_services


def test_a_copy_that_was_finished_meanwhile_is_not_stopped(world: World, copies: CopiedSample) -> None:
    """The job waits for a refresh that is under way."""
    make(world)
    running = set(world.engine.running[OTHER])
    built_code._stop_unfinished(job := world.job(OTHER), OTHER)
    assert world.engine.running[OTHER] == running and not job.notes


@pytest.mark.parametrize("action", [operations.update_code, operations.wake, operations.restart, operations.backup])
def test_work_on_an_unfinished_copy_never_ends_with_it_running(world: World, copies: CopiedSample, action: Any) -> None:
    """An update that is refused starts an instance again "as it was": not this one."""
    make(world)
    world.engine.stop(world.job(OTHER), OTHER)
    copies.new = NewCode("built:9", Needs(), "", "newer code", {})
    store.update_env(OTHER, **{MARK: NAME})
    with pytest.raises(JobError, match="was not finished"):
        action(world.job(OTHER), OTHER)
    built_code._as_it_was(world.job(OTHER), OTHER)
    assert not world.engine.running.get(OTHER)
