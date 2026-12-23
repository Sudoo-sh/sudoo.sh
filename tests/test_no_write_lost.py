"""Nothing visitors write is lost between a safety backup and the stop of Odoo: updates that upgrade modules
(UPDATE_STOP_BEFORE_BACKUP), restores and rollbacks. Git runs for real; Docker, the database and its visitors are
played here: a visitor writes a row at every step while Odoo runs, also right after the backup read the database."""

from __future__ import annotations

import subprocess
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from sudoo.config import live, settings
from sudoo.core import jobs
from sudoo.instances import backups, monitor, operations, store
from test_updates import NAME, World, _head, world  # noqa: F401 - `world` is a fixture


class Site:
    """An instance that serves: its rows, the backups of them, and everything done to it, in order."""

    def __init__(self) -> None:
        self.rows: list[str] = []
        self.running = True
        self.saved: dict[str, list[str]] = {}
        self.done: list[str] = []
        self.revisions: list[str | None] = []
        self.failing: dict[str, Exception] = {}  # what fails, by its name in `done`
        self.migrated = False

    def visitor(self) -> None:
        if self.running:
            self.rows.append(f"order {len(self.rows) + 1}")

    def act(self, what: str) -> None:
        self.visitor()
        self.done.append(what)
        if what in self.failing:
            raise self.failing[what]

    def command(self, cmd: list[str]) -> None:
        words = " ".join(cmd)
        if words.endswith(" stop odoo") or words.endswith(" stop"):
            self.act("stop odoo" if words.endswith("odoo") else "stop all")
            self.running = False

    def backup(self, job: jobs.Job, name: str, kind: str = "manual", revision: str | None = None) -> list[Path]:
        self.act(f"backup {kind}")
        self.revisions.append(revision)
        path = settings.backups_dir / f"{name}__{name}__20261223-00000{len(self.saved)}__{kind}.zip"
        self.saved[path.name] = list(self.rows)
        self.visitor()  # the dump is read; the files are still being copied
        return [path]

    def restore(self, job: jobs.Job, name: str, backup: dict[str, Any], db: str | None = None) -> None:
        assert not self.running, "restored while Odoo runs"
        self.act("restore")
        self.rows, self.migrated = list(self.saved[backup["file"]]), False

    def upgrade(self, job: jobs.Job, name: str, modules: list[str]) -> None:
        self.running, self.migrated = False, True
        self.act("upgrade")

    def start(self, job: jobs.Job, name: str, restart: bool = False, strict: bool = False) -> None:
        self.act("start")
        self.running = True


@pytest.fixture
def site(monkeypatch: pytest.MonkeyPatch) -> Iterator[Site]:
    found = Site()
    monkeypatch.setattr(backups, "create", found.backup)
    monkeypatch.setattr(backups, "restore", found.restore)
    monkeypatch.setattr(operations, "_upgrade", found.upgrade)
    monkeypatch.setattr(operations, "_start_odoo", found.start)
    monkeypatch.setattr(monitor, "mark_stopped", lambda name: None)
    yield found


def _job(run: Callable[..., None], *args: Any) -> tuple[jobs.Job, str]:
    """`run` as a job; the job and its error ("": it worked)."""
    job = jobs.Job(NAME, "A job", "update", "admin1")
    try:
        run(job, NAME, *args)
    except Exception as error:  # noqa: BLE001 - what the job says is checked
        return job, str(error)
    return job, ""


# ---------------------------------------------------------------- updates


@pytest.fixture
def updating(world: World, site: Site, monkeypatch: pytest.MonkeyPatch) -> Site:  # noqa: F811
    """`world` (real repositories) whose Docker commands and visitors are `site`'s."""
    before = jobs.Job.run

    def run(self: jobs.Job, cmd: list[str], timeout: float | None = None, input: str | None = None) -> None:
        if cmd[0] == "git":
            site.visitor()
        else:
            site.command(cmd)
        before(self, cmd, timeout, input)

    monkeypatch.setattr(jobs.Job, "run", run)
    return site


def test_what_visitors_wrote_survives_a_failed_upgrade(world: World, updating: Site) -> None:  # noqa: F811
    before = _head(world.addons)
    world.push()
    updating.failing = {"upgrade": jobs.JobError("the upgrade failed")}
    _, error = _job(operations.update_code)
    assert "the instance was put back" in error and _head(world.addons) == before
    assert updating.done == ["stop odoo", "backup before-update", "upgrade", "stop odoo", "restore", "start"]
    assert updating.rows and updating.rows == [f"order {n + 1}" for n in range(len(updating.rows))]
    (saved,) = updating.saved.values()
    assert updating.rows == saved and updating.running and not updating.migrated  # nothing came after the backup
    assert updating.revisions == [before]  # the backup names the code its data belongs to, not the new one


def test_the_code_is_downloaded_and_prepared_while_odoo_serves(
    world: World, updating: Site, monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:
    new = world.push()
    seen: list[tuple[str, bool]] = []
    monkeypatch.setattr(
        operations.python_requirements, "apply", lambda job, name: seen.append((_head(world.addons), updating.running))
    )
    job, error = _job(operations.update_code)
    assert error == "" and seen == [(new, True)]
    assert updating.done == ["stop odoo", "backup before-update", "upgrade", "start"]
    assert [step["title"] for step in job.steps].index("Stopping Odoo") == 2  # checking, downloading, then the stop


def test_switched_off_the_backup_is_taken_while_odoo_serves(world: World, updating: Site) -> None:  # noqa: F811
    assert settings.update_stop_before_backup is True  # the default, which every other test here runs with
    live.change({"update_stop_before_backup": False})
    before = _head(world.addons)
    world.push()
    _, error = _job(operations.update_code)
    assert error == "" and updating.done == ["backup before-update", "upgrade", "start"]
    assert updating.revisions == [before]


@pytest.mark.parametrize("what", ["stop odoo", "backup before-update"])
def test_a_failure_before_the_upgrade_loses_nothing(world: World, updating: Site, what: str) -> None:  # noqa: F811
    before = _head(world.addons)
    world.push()
    updating.failing = {what: jobs.JobError("the disk is full")}
    _, error = _job(operations.update_code)
    assert "the instance was put back" in error and _head(world.addons) == before
    assert "restore" not in updating.done and "upgrade" not in updating.done
    assert updating.done[-1] == "start" and updating.running
    assert updating.rows == [f"order {n + 1}" for n in range(len(updating.rows))]


@pytest.mark.parametrize("upgrade", [True, False])  # AUTO_UPGRADE; off: the module's change needs no upgrade
def test_a_code_only_update_is_never_stopped_for_its_backup(
    world: World, updating: Site, upgrade: bool  # noqa: F811
) -> None:
    store.update_env(NAME, AUTO_UPGRADE=str(upgrade).lower())
    before = _head(world.addons)
    if upgrade:  # nothing Odoo reads changes
        (world.work / "README.md").write_text("read me\n")
        for args in (
            ("add", "."),
            ("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "read"),
            ("push", "-q"),
        ):
            subprocess.run(["git", "-C", str(world.work), *args], check=True, capture_output=True)
    else:
        world.push()
    _, error = _job(operations.update_code)
    assert error == "" and updating.done == ["backup before-update", "start"] and updating.revisions == [before]


def test_a_paused_instance_is_not_stopped_before_its_backup(world: World, updating: Site) -> None:  # noqa: F811
    world.paused, updating.running = True, False
    world.push()
    _, error = _job(operations.update_code)
    assert error == "" and updating.done == ["backup before-update", "upgrade", "stop all"]


# ---------------------------------------------------------------- restores and rollbacks


@pytest.fixture
def restoring(site: Site, monkeypatch: pytest.MonkeyPatch) -> Iterator[Site]:
    """An instance with a backup of an earlier state ("restore" puts it back) and one taken before a restore."""
    store.folder(NAME).mkdir(parents=True, exist_ok=True)
    store.write_env(NAME, {"ODOO_VERSION": "18.0", "EDITION": "community", "DB_NAME": NAME})
    chosen = {"file": "old.zip", "db": NAME, "kind": "manual", "created": time.time(), "instance": NAME}
    site.saved["old.zip"] = ["order of last week"]
    monkeypatch.setattr(operations, "chosen_backup", lambda name, file: chosen)
    monkeypatch.setattr(backups, "belongs_to", lambda name, backup: True)
    monkeypatch.setattr(backups, "rollback_snapshot", lambda name: [{**chosen, "kind": "before-restore"}])
    monkeypatch.setattr(operations, "_finish_restore", lambda job, name: site.start(job, name))
    monkeypatch.setattr(operations, "_paused", lambda name: not site.running and not site.done)
    monkeypatch.setattr(jobs.Job, "run", lambda self, cmd, **options: site.command(cmd))
    yield site
    operations.shutil.rmtree(store.folder(NAME), ignore_errors=True)


ACTIONS = [(operations.restore, "before-restore"), (operations.rollback, "before-rollback")]


@pytest.mark.parametrize(("action", "kind"), ACTIONS)
def test_the_saved_state_has_everything_visitors_wrote(restoring: Site, action: Callable[..., None], kind: str) -> None:
    written: list[str] = []
    replace = restoring.restore

    def restore(job: jobs.Job, name: str, backup: dict[str, Any], db: str | None = None) -> None:
        written.extend(restoring.rows)
        replace(job, name, backup, db)

    backups.restore = restore  # type: ignore[assignment]  # the fixture's monkeypatch puts the real one back
    job, error = _job(action)
    assert error == "" and restoring.done == ["stop odoo", f"backup {kind}", "restore", "start"]
    (saved,) = [rows for file, rows in restoring.saved.items() if kind in file]
    assert written and saved == written  # so going back to it brings every row back
    assert [step["title"] for step in job.steps[:2]] == ["Stopping Odoo", "Saving the current state first"]


@pytest.mark.parametrize(("action", "kind"), ACTIONS)
@pytest.mark.parametrize("paused", [False, True])
def test_nothing_is_replaced_when_the_state_cannot_be_saved(
    restoring: Site, action: Callable[..., None], kind: str, paused: bool
) -> None:
    """A rollback goes on when the backup itself fails (below); any other failure stops it too."""
    restoring.running = not paused
    restoring.failing = {f"backup {kind}": OSError("no space left")}
    job, error = _job(action)
    assert error == "no space left" and "restore" not in restoring.done
    assert restoring.done[-1] == ("stop all" if paused else "start") and restoring.running is not paused
    assert job.failed_step() == "Saving the current state first"


@pytest.mark.parametrize(("action", "kind"), ACTIONS)
def test_an_odoo_that_cannot_be_stopped_goes_on(restoring: Site, action: Callable[..., None], kind: str) -> None:
    restoring.failing = {"stop odoo": jobs.JobError("Docker does not answer")}
    _, error = _job(action)
    assert error == "Docker does not answer" and restoring.done == ["stop odoo", "start"]


def test_the_first_error_is_reported_when_odoo_cannot_start_again(restoring: Site) -> None:
    restoring.failing = {"backup before-restore": jobs.JobError("the dump failed"), "start": jobs.JobError("no start")}
    job, error = _job(operations.restore)
    assert error == "the dump failed" and "no start" in job.notes[-1]["text"]


def test_a_rollback_goes_on_without_the_state(restoring: Site) -> None:
    restoring.failing = {"backup before-rollback": jobs.JobError("the database is gone")}
    job, error = _job(operations.rollback)
    assert error == "" and restoring.done == ["stop odoo", "backup before-rollback", "restore", "start"]
    assert job.notes[0]["level"] == "warning"
