"""Data made elsewhere comes into an instance (instances/site_import.py): nothing of the application runs until it is
whole, and safe outside production, and what was there comes back when anything fails. The sample framework, with
commands that really run."""

from __future__ import annotations

import json
import os
import shutil
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from flask.testing import FlaskClient
from tests.test_built_code import KEY, inside
from tests.test_built_code import built as built
from tests.test_framework_lifecycle import NAME, World
from tests.test_framework_lifecycle import world as world
from tests.test_safe_copy import MARK, CopiedSample
from tests.test_safe_copy import copies as copies

from sudoo import frameworks
from sudoo.config import settings
from sudoo.core import jobs
from sudoo.core.jobs import Job, JobError, Superseded
from sudoo.core.state import STATE
from sudoo.frameworks.copies import COPY_OF, SafeCopy
from sudoo.frameworks.importing import IMPORTED, ImportProblem, Incoming, Missing, Versions
from sudoo.frameworks.update import Step
from sudoo.instances import backups, built_code, gateway, imports, integrity, operations, site_import, store
from sudoo.web.v1.resources import instance_resource

Client = tuple[FlaskClient, dict[str, str]]
SECRET = "their-key"
PIECE = {"Content-Type": "application/octet-stream"}


class ImportedSample(CopiedSample):
    """Takes data.txt and key.json. Every step and every service that runs with it is in `events`."""

    manifest = replace(CopiedSample.manifest, capabilities=frozenset({"import"}))
    refuses = ""
    is_offered = True
    import_files = "Upload the files that bench backup makes."
    asks: tuple[str, ...] = ()
    breaks = ""  # the step that fails

    def offered(self) -> bool:
        return self.is_offered

    def import_part(self, file_name: str) -> str | None:
        return file_name if file_name in ("data.txt", "key.json") else None

    def import_missing(self, files: Mapping[str, Path], stage: str) -> list[Missing]:
        if "data.txt" not in files:
            raise ImportProblem("The data is missing.")
        return [] if "key.json" in files else [Missing("key", "There is no key.")]

    def code_versions(self) -> tuple[str, Step, Callable[[str], dict[str, str | None]]]:
        return "web", Step(("echo", '{"web": "2"}')), json.loads

    def incoming(self, files: Mapping[str, Path], folder: Path, versions: Versions, stage: str, stamp: str) -> Incoming:
        assert versions == {"web": "2"}
        self.happened("check")
        if self.refuses:
            raise ImportProblem(self.refuses)
        (folder / "data.txt").write_bytes(files["data.txt"].read_bytes())
        copy = self.safe_copy({}, stage, stamp, {}) if stage != "production" else self.kept(stamp)
        return Incoming(
            copy, 10, (SECRET,), ("It has the app web.",), ("The key was missing.",) if len(files) < 2 else ()
        )

    def kept(self, stamp: str) -> SafeCopy:
        restore = self.restore("", stamp, {"key.txt": SECRET})
        return SafeCopy((), restore, lambda ask: [], lambda ask: self.happened("forget jobs"), cleans=False)

    def safe_copy(self, env: Mapping[str, str], stage: str, stamp: str, secrets: Mapping[str, str]) -> SafeCopy:
        return replace(super().safe_copy(env, stage, stamp, secrets), settle=lambda ask: self.happened("settle"))

    def put_back(self, stamp: str, secrets: Mapping[str, str]) -> SafeCopy:
        self.happened("put back")
        if self.breaks == "put back":
            raise JobError("no room")
        return replace(self.kept(stamp), restore=self.restore("", stamp, secrets))

    def migration(self) -> tuple[str, Step]:
        self.happened("migrate")
        return "web", Step(("sh", "-c", "echo migrated >> data.txt" + ("; exit 1" * (self.breaks == "migrate"))))

    def happened(self, what: str) -> None:
        self.events.append((what, set(self.seen.engine.running.get(NAME, ()))))

    @property
    def order(self) -> list[str]:
        return [what for what, _ in self.events]


@pytest.fixture
def site(world: World, copies: CopiedSample, monkeypatch: pytest.MonkeyPatch) -> Iterator[ImportedSample]:
    found = ImportedSample(copies.settings)
    found.events, found.seen, found.new = [], world, copies.new
    monkeypatch.setitem(frameworks._REGISTRY._made, "sample", found)

    def set_inputs(job: Job, name: str, values: Mapping[str, str]) -> None:
        found.happened("mark" if values.get(MARK) else "open")
        store.update_env(name, **values)

    monkeypatch.setattr(integrity, "set_inputs", set_inputs)
    monkeypatch.setattr(imports, "FREE_SPACE_MARGIN", 0)
    store.update_env(NAME, STAGE="development")
    shutil.rmtree(imports.folder(), ignore_errors=True)  # uploads other tests left
    yield found
    shutil.rmtree(imports.folder(), ignore_errors=True)


def uploaded(content: bytes = b"their rows\n", *more: str) -> dict[str, str]:
    found = {}
    for part, text in {"data.txt": content, **dict.fromkeys(more, b"{}")}.items():
        meta = imports.start(NAME, "admin1", part, len(text))
        imports.append(meta, 0, text)
        found[part] = meta["id"]
    return found


def bring(world: World, production: bool = False, **more: Any) -> Job:
    job = world.job()
    site_import.import_site(job, NAME, uploaded(**more), "admin1", production)
    return job


def rows(world: World) -> str:
    return inside(world, "data.txt").read_text()


def origin() -> str:
    return store.read_env(NAME).get(COPY_OF, "")


def test_outside_production_it_is_made_safe_before_anything_runs(world: World, site: ImportedSample) -> None:
    job = bring(world)
    assert site.order == ["check", "mark", "settle", "migrate", "clean", "check", "open"]
    # it ran while the files were checked; then only what holds the data did, and nothing when the way out was opened
    assert [running for _, running in site.events] == [{"web"}, {"web"}, *[{"db"}] * 4, set()]
    assert rows(world) == "their rows\nmigrated\n" and world.running()
    assert store.read_env(NAME)[MARK] == "" and origin() == IMPORTED  # it keeps the closed network of a copy
    assert inside(world, "password.txt").read_text().strip() == store.admin_password(NAME)
    assert [found["kind"] for found in backups.of_instance(NAME)] == ["before-restore"]
    titles = [step["title"] for step in job.steps]
    assert titles[:3] == ["Checking the files", "Saving the current state first", "Preparing the instance"]
    assert "Migrating the data to the instance's code" in titles and "Putting the instance back" not in titles
    assert not list(imports.folder().iterdir()) and STATE.get(NAME).get("keep_backups") == []


def test_into_production_it_stays_as_it_is(world: World, site: ImportedSample) -> None:
    store.update_env(NAME, STAGE="production")
    job = bring(world, production=True)
    assert site.order == ["check", "mark", "migrate", "forget jobs", "open"]
    assert all(running <= {"db"} for what, running in site.events[2:])
    assert inside(world, "key.txt").read_text() == SECRET and origin() == ""
    assert {"The key was missing."} < {note["text"] for note in job.notes}
    assert SECRET not in "".join(job.log)
    assert not [step for step in job.steps if "Switching off" in str(step)]


def test_a_refused_file_changes_nothing(world: World, site: ImportedSample) -> None:
    site.refuses = "It has an app this instance does not have."
    with pytest.raises(JobError, match="app this instance does not have") as raised:
        bring(world)
    assert site.order == ["check"] and world.running() and rows(world) == "rows\n"
    assert raised.value.hint == f"{site.refuses} Nothing was changed in the instance."
    assert not backups.of_instance(NAME) and not list(imports.folder().iterdir())


def test_a_full_disk_is_seen_before_anything_is_replaced(
    world: World, site: ImportedSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(site_import.restore_preview, "free_disk", lambda: 5)
    with pytest.raises(JobError, match="not enough free disk space"):
        bring(world)
    assert site.order == ["check"] and world.running()


def test_a_backup_that_fails_leaves_the_instance_running(
    world: World, site: ImportedSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(backups, "create", lambda *_, **__: (_ for _ in ()).throw(JobError("the disk is full")))
    with pytest.raises(JobError, match="the disk is full"):
        bring(world)
    assert site.order == ["check"] and world.running() and rows(world) == "rows\n"


@pytest.mark.parametrize("stage", ["development", "production"])
@pytest.mark.parametrize(
    ("what", "value"), [("breaks", "migrate"), ("cleaning", "exit 1"), ("on", True), ("ready", False)]
)
def test_what_was_there_comes_back_when_a_step_fails(
    world: World, site: ImportedSample, stage: str, what: str, value: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    if stage == "production" and what in ("cleaning", "on"):
        pytest.skip("nothing is switched off in production")
    store.update_env(NAME, STAGE=stage)
    setattr(site, what, value)
    if what == "ready":  # the imported data does not answer; what was there does
        store.update_env(NAME, **{KEY: "built:9"})
        monkeypatch.setattr(ImportedSample, "answers", lambda self, env: "put back" in self.order)
    with pytest.raises(JobError, match="The import failed") as raised:
        bring(world, production=stage == "production")
    said = raised.value.hint  # what people read, and nothing of the server's in it
    assert said.endswith("The instance was put back to what it held before.") and "This step did not succeed: " in said
    assert "command failed" not in said and "/" not in said
    assert rows(world) == "rows\n" and inside(world, "key.txt").read_text() == "K3Y" and world.running()
    assert store.read_env(NAME)[MARK] == "" and origin() == ""
    before = site.order.index("put back")
    if what != "ready":  # nothing of the application ran with the data that failed
        assert all(running <= {"db"} for event, running in site.events[2:before])
        assert "open" not in site.order[:before]


def test_when_nothing_comes_back_it_stays_off_and_rollback_tries_again(world: World, site: ImportedSample) -> None:
    site.breaks = "put back"
    site.on = True
    with pytest.raises(JobError, match="could not be put back") as raised:
        bring(world)
    [saved] = backups.of_instance(NAME)
    assert saved["file"] in raised.value.hint and "stays off" in raised.value.hint
    assert not world.engine.running.get(NAME) and store.read_env(NAME)[MARK] == IMPORTED
    assert STATE.get(NAME)["keep_backups"] == [saved["file"]]
    for work in (operations.wake, operations.restart, operations.update_code, operations.backup, operations.repair):
        with pytest.raises(JobError, match="import into this instance was not finished"):
            work(world.job(), NAME)
        assert not world.engine.running.get(NAME)
    assert instance_resource(NAME)["import_unfinished"] is True and instance_resource(NAME)["safe_copy"] is None
    site.breaks = ""
    operations.rollback(world.job(), NAME)
    assert rows(world).startswith("rows\n") and world.running() and origin() == ""
    assert store.read_env(NAME)[MARK] == "" and STATE.get(NAME)["keep_backups"] == []
    assert instance_resource(NAME)["import_unfinished"] is False


def test_nothing_reaches_an_instance_whose_import_was_cut_off(
    world: World, site: ImportedSample, admin: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    store.update_env(NAME, **{MARK: IMPORTED})
    world.engine.stop(world.job(), NAME)
    woken: list[str] = []
    monkeypatch.setattr(gateway, "_wake", woken.append)
    assert gateway.wake_decision(NAME)[0] == "off" and not woken
    changed = admin[0].patch(f"/api/v1/instances/{NAME}", json={"stage": "production"}, headers=admin[1])
    assert changed.status_code == 409 and "was not finished" in changed.json["detail"]
    monkeypatch.setattr(integrity, "_inspect_all", lambda full=True: {})
    monkeypatch.setattr(integrity, "findings", lambda *args: [integrity.Finding("web", "web was removed")])
    monkeypatch.setattr(integrity, "_maybe_repair", lambda name, *args: woken.append(name))
    for _ in range(3):
        integrity.check_all(force=True)
    assert NAME not in woken


def test_after_an_import_that_was_cut_off_another_one_works(world: World, site: ImportedSample) -> None:
    """The panel stopped in the middle: nothing put the instance back."""
    with pytest.MonkeyPatch.context() as stopped:
        stopped.setattr(built_code, "fill", lambda *_, **__: (_ for _ in ()).throw(KeyboardInterrupt))
        with pytest.raises(KeyboardInterrupt):
            bring(world)
    assert site_import.cut_off(NAME)
    site.on = True
    with pytest.raises(JobError, match="The import failed"):
        bring(world)
    assert rows(world) == "rows\n" and origin() == ""  # what it held before the first one


def test_rollback_and_back_again_bring_the_network_along(world: World, site: ImportedSample) -> None:
    operations.backup(world.job(), NAME)
    [older] = backups.of_instance(NAME, ("manual",))
    time.sleep(1.1)  # a backup is named after its second
    bring(world)
    [taken] = operations.backup(world.job(), NAME)  # of the imported data
    operations.rollback(world.job(), NAME)
    assert rows(world).startswith("rows\n") and origin() == "" and world.running()
    operations.restore(world.job(), NAME, taken.name)
    assert rows(world).startswith("their rows\n") and origin() == IMPORTED
    operations.restore(world.job(), NAME, older["file"])
    assert rows(world).startswith("rows\n") and origin() == ""


def test_a_restore_that_fails_after_an_import_stays_off(world: World, site: ImportedSample) -> None:
    bring(world)
    site.breaks = "migrate"
    with pytest.raises(JobError, match="could not be put back") as raised:
        operations.rollback(world.job(), NAME)
    assert "stays off" in raised.value.hint and not world.running() and site_import.cut_off(NAME)


def test_the_stage_is_looked_at_again(world: World, site: ImportedSample) -> None:
    """Confirmed as development, production by now: its data would lose everything that is switched off."""
    store.update_env(NAME, STAGE="production")
    with pytest.raises(JobError, match="stage of the instance was changed"):
        bring(world)
    assert "mark" not in site.order and world.running() and rows(world) == "rows\n"


def test_a_copy_of_production_stays_one_and_an_unfinished_one_is_refused(world: World, site: ImportedSample) -> None:
    store.update_env(NAME, **{COPY_OF: "live"})
    bring(world)
    assert origin() == "live"
    store.update_env(NAME, **{MARK: "live"})
    with pytest.raises(JobError, match="copy of production that is not finished"):
        bring(world)


def test_imported_data_is_no_copy_to_refresh(world: World, site: ImportedSample) -> None:
    bring(world)
    assert "has imported data" in (built_code.refresh_problem(NAME) or "")
    assert instance_resource(NAME)["safe_copy"] is None
    assert not store.NAME_RE.match(IMPORTED)


def test_an_open_network_that_is_left_stops_the_import(
    world: World, site: ImportedSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    left = iter([False, True, True])
    monkeypatch.setattr(world.engine, "networks_differ", lambda name: next(left, False), raising=False)
    with pytest.raises(JobError, match="The import failed"):
        bring(world)
    assert "settle" not in site.order and rows(world) == "rows\n"


# ------------------------------------------------------------------ the API


def send(admin: Client, part: str, content: bytes = b"their rows\n") -> str:
    client, headers = admin
    answer = client.post(
        f"/api/v1/instances/{NAME}/imports", json={"file_name": part, "size": len(content)}, headers=headers
    )
    assert answer.status_code == 201, answer.json
    upload = answer.json["data"]
    assert upload["format"] == part
    path = f"/api/v1/instances/{NAME}/imports/{upload['id']}"
    assert client.put(f"{path}?offset=0", data=content, headers={**headers, **PIECE}).status_code == 200
    assert client.get(path).json["data"]["complete"]
    return str(upload["id"])


def ask(admin: Client, upload: str, **body: Any) -> Any:
    return admin[0].post(f"/api/v1/instances/{NAME}/imports/{upload}/restore", json=body, headers=admin[1])


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, ...]]:
    from sudoo.core import jobs

    calls: list[tuple[Any, ...]] = []

    def start(name: str, title: str, kind: str, work: Any, *args: Any, **_: Any) -> Job:
        calls.append((work, *args))
        return Job(name, title, kind, "admin1")

    monkeypatch.setattr(jobs, "start", start)
    return calls


def test_the_files_are_sent_and_imported(admin: Client, world: World, site: ImportedSample, started: list[Any]) -> None:
    one, two = send(admin, "data.txt"), send(admin, "key.json", b"{}")
    answer = ask(admin, one, uploads=[two])
    assert answer.status_code == 202, answer.json
    assert started == [(site_import.import_site, NAME, {"data.txt": one, "key.json": two}, started[0][3], False)]
    assert instance_resource(NAME)["importable"] is True


def test_what_is_missing_is_said_first(admin: Client, world: World, site: ImportedSample, started: list[Any]) -> None:
    upload = send(admin, "data.txt")
    answer = ask(admin, upload)
    assert answer.status_code == 409 and answer.json["code"] == "incomplete_backup"
    assert answer.json["missing"] == [{"code": "key", "text": "There is no key."}] and not started
    assert ask(admin, upload, accept_missing=True).status_code == 202


def test_production_asks_for_the_same_as_any_import(
    admin: Client, world: World, site: ImportedSample, started: list[Any]
) -> None:
    store.update_env(NAME, STAGE="production")
    upload = send(admin, "data.txt")
    for body in ({}, {"confirm_production": True}, {"confirm_stage": "production"}):
        assert ask(admin, upload, accept_missing=True, **body).status_code == 400
    assert not started
    confirmed = {"confirm_production": True, "confirm_stage": "production", "accept_missing": True}
    assert ask(admin, upload, **confirmed).status_code == 202 and started[0][-1] is True


def test_what_cannot_be_imported_is_refused(
    admin: Client, world: World, site: ImportedSample, started: list[Any]
) -> None:
    client, headers = admin
    path = f"/api/v1/instances/{NAME}/imports"
    answer = client.post(path, json={"file_name": "old.zip", "size": 5}, headers=headers)
    assert answer.status_code == 400 and "bench backup" in answer.json["detail"]
    key = send(admin, "key.json", b"{}")
    answer = ask(admin, key)
    assert answer.status_code == 400 and "data is missing" in answer.json["detail"]
    upload = send(admin, "data.txt")
    assert ask(admin, upload, uploads=["nothere" * 4]).status_code == 404
    assert ask(admin, upload, uploads="x").status_code == 400
    again = send(admin, "data.txt")
    answer = ask(admin, upload, uploads=[again])
    assert answer.status_code == 400 and "twice" in answer.json["detail"]
    # making it safe is not a choice here
    assert ask(admin, upload, accept_missing=True, neutralize=False).status_code == 400
    store.update_env(NAME, **{MARK: "live"})
    assert ask(admin, upload, accept_missing=True).status_code == 409 and not started


def test_it_is_offered_only_with_its_framework(admin: Client, world: World, site: ImportedSample) -> None:
    site.is_offered = False
    client, headers = admin
    path = f"/api/v1/instances/{NAME}/imports"
    assert client.post(path, json={"file_name": "data.txt", "size": 5}, headers=headers).status_code == 404
    assert instance_resource(NAME)["importable"] is False


def test_a_job_that_is_asked_to_stop_does_so_before_the_instance_is_stopped(
    world: World, site: ImportedSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    def stop(job: Job, last: bool = False) -> None:
        raise Superseded

    monkeypatch.setattr(Job, "safe_point", stop)
    with pytest.raises(Superseded):
        bring(world)
    assert site.order == ["check"] and world.running() and not backups.of_instance(NAME)


def cut_short(world: World) -> None:
    """The panel stopped in the middle of an import."""
    with pytest.MonkeyPatch.context() as stopped:
        stopped.setattr(built_code, "fill", lambda *_, **__: (_ for _ in ()).throw(KeyboardInterrupt))
        with pytest.raises(KeyboardInterrupt):
            bring(world)
    assert site_import.cut_off(NAME)


def test_an_instance_of_an_unfinished_import_that_runs_is_stopped_by_the_check(
    world: World, site: ImportedSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    running = set(world.engine.running[NAME])
    cut_short(world)
    monkeypatch.setattr(integrity, "_inspect_all", lambda full=True: {})
    monkeypatch.setattr(built_code, "_stopped_at", {})
    begun: list[Job] = []

    def start(name: str, action: str, kind: str, fn: Any, *args: Any, user: str = "") -> Job:
        begun.append(Job(name, action, kind, user))
        fn(begun[-1], *args)
        return begun[-1]

    monkeypatch.setattr(jobs, "start", start)
    world.engine.running[NAME] = set(running)
    integrity.check_all(force=True)
    [job] = begun
    data_services = set(frameworks.of(NAME).data_services)
    assert running - data_services and world.engine.running[NAME] == running & data_services
    assert job.action == built_code.STOP_IMPORT and site_import.cut_off(NAME)
    said = " ".join(str(note) for note in job.notes)
    assert "import into this instance was not finished" in said and "production" not in said


def test_the_last_state_before_an_unfinished_import_is_kept_when_it_is_deleted(
    world: World, site: ImportedSample
) -> None:
    cut_short(world)
    [saved] = backups.of_instance(NAME, ("before-restore",))
    shown = instance_resource(NAME)
    assert shown["import_unfinished"] and shown["import_last_state_at"]
    os.utime(settings.backups_dir / saved["file"], (1, 1))  # older than ROLLBACK_HOURS
    assert not backups.expired_snapshots()
    operations.delete(job := world.job(), NAME)
    [kept] = [backup for backup in backups.all_backups() if backup["instance"] == NAME]
    assert kept["kind"] == "deletion" and kept["stamp"] == saved["stamp"]
    assert "the import into it, was not finished" in " ".join(str(note) for note in job.notes)


def test_a_deletion_that_fails_leaves_the_way_back_from_an_unfinished_import(
    world: World, site: ImportedSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The backup has another name by then."""
    cut_short(world)
    with monkeypatch.context() as failing:
        failing.setattr(world.engine, "remove", lambda *_: (_ for _ in ()).throw(JobError("no answer")), raising=False)
        with pytest.raises(JobError, match="no answer"):
            operations.delete(world.job(), NAME)
    [kept] = backups.of_instance(NAME, ("deletion",))
    assert STATE.get(NAME)["keep_backups"] == [kept["file"]] and STATE.get(NAME)[site_import.SAVED] == kept["file"]
    site.breaks = "migrate"
    with pytest.raises(JobError, match="import failed"):
        bring(world)
    assert rows(world) == "rows\n" and world.running()
