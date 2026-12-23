"""Safe code updates (operations.update_code): a before-update backup when the code changes, and the instance put
back when a later step fails. Git runs for real on repositories in a temporary folder; Docker never runs (the steps
that would use it are replaced and recorded)."""

from __future__ import annotations

import shutil
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from sudoo.config import live, settings
from sudoo.core import audit, jobs
from sudoo.core.hints import friendly_hint
from sudoo.core.state import STATE
from sudoo.instances import backups, operations, store
from sudoo.triggers.polling import Polling

NAME = "upd"
GIT_USER = ["-c", "user.name=t", "-c", "user.email=t@t"]


def _git(path: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(path), *GIT_USER, *args], check=True, capture_output=True, text=True).stdout


def _head(path: Path) -> str:
    return _git(path, "rev-parse", "HEAD").strip()


class World:
    """The instance, its GitHub repository (a bare one here) and what the replaced steps were asked to do."""

    def __init__(self, root: Path) -> None:
        self.origin, self.work = root / "origin.git", root / "work"
        self.addons = store.addons_dir(NAME)
        self.paused = False
        self.done: list[Any] = []
        self.upgrade_fails = False
        self.start_failures = 0  # how many starts fail, from the first one
        self.starts = 0

    def push(self, text: str = "x") -> str:
        """A developer pushes a change to the module."""
        manifest = self.work / "shop_mod" / "__manifest__.py"
        manifest.write_text(f"{{'name': 'Shop', 'summary': {text!r}}}\n")
        _git(self.work, "commit", "-qam", f"change {text}")
        _git(self.work, "push", "-q", "origin", "main")
        return _head(self.work)

    def kinds(self) -> list[str]:
        return [what for what, *_ in self.done]


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[World]:
    found = World(tmp_path)
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(found.origin))
    subprocess.run(["git", "clone", "-q", str(found.origin), str(found.work)], check=True, capture_output=True)
    (found.work / "shop_mod").mkdir()
    (found.work / "shop_mod" / "__manifest__.py").write_text("{'name': 'Shop'}\n")
    _git(found.work, "checkout", "-q", "-b", "main")
    _git(found.work, "add", ".")
    _git(found.work, "commit", "-qm", "first")
    _git(found.work, "push", "-q", "-u", "origin", "main")
    store.folder(NAME).mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "clone", "-q", str(found.origin), str(found.addons)], check=True, capture_output=True)
    store.write_env(
        NAME,
        {"ODOO_VERSION": "18.0", "EDITION": "community", "DB_NAME": "upd", "GIT_BRANCH": "main",
         "AUTO_UPDATE": "true", "AUTO_UPGRADE": "true", "AUTO_PAUSE": "false", "DELETE_AFTER_DAYS": "0",
         "CREATED_AT": int(time.time()) - 3600},
    )  # fmt: skip

    def run(self: jobs.Job, cmd: list[str], timeout: float | None = None, input: str | None = None) -> None:
        if cmd[0] != "git":  # docker compose: recorded, never run
            after = next((i + 1 for i, arg in enumerate(cmd) if arg.endswith("docker-compose.yml")), 0)
            found.done.append(("docker", " ".join(cmd[after:])))
            return
        result = subprocess.run(cmd, capture_output=True, text=True)
        self.write(result.stdout + result.stderr)
        if result.returncode:
            raise jobs.JobError(f"command failed: {' '.join(cmd[:4])} ...")

    def create(job: jobs.Job, name: str, kind: str = "manual", revision: str | None = None) -> list[Path]:
        found.done.append(("backup", kind, _head(found.addons)))
        return [settings.backups_dir / f"{name}__upd__20261117-000000__{kind}.zip"]

    def upgrade(job: jobs.Job, name: str, modules: list[str]) -> None:
        found.done.append(("upgrade", modules))
        if found.upgrade_fails:
            job.write("odoo.tools.convert.ParseError: while parsing views.xml\n")
            raise jobs.JobError("command failed: docker compose run ...")

    def start(job: jobs.Job, name: str, restart: bool = False, strict: bool = False) -> None:
        found.starts += 1
        found.done.append(("start", _head(found.addons), restart, strict))
        if found.starts <= found.start_failures:
            raise jobs.JobError("Odoo did not answer after it was started")

    monkeypatch.setattr(jobs.Job, "run", run)
    monkeypatch.setattr(backups, "create", create)
    monkeypatch.setattr(backups, "restore", lambda job, name, b, db=None: found.done.append(("restore", b["file"])))
    monkeypatch.setattr(operations, "_upgrade", upgrade)
    monkeypatch.setattr(operations, "_start_odoo", start)
    monkeypatch.setattr(operations, "refresh_addons_path", lambda job, name: None)
    monkeypatch.setattr(operations, "_require_branch", lambda job, name, addons: None)
    monkeypatch.setattr(operations, "_paused", lambda name: found.paused)
    yield found
    shutil.rmtree(store.folder(NAME), ignore_errors=True)
    shutil.rmtree(settings.backups_dir, ignore_errors=True)
    STATE.remove(NAME)
    live.change(dict.fromkeys(live.overrides()))


def _update(user: str = "admin1", submodules_only: bool = False) -> jobs.Job:
    job = jobs.Job(NAME, "Get latest code", "update", user)
    operations.update_code(job, NAME, submodules_only)
    return job


def _failing_update(user: str = "admin1") -> tuple[jobs.Job, str]:
    job = jobs.Job(NAME, "Get latest code", "update", user)
    with pytest.raises(jobs.JobError) as failure:
        operations.update_code(job, NAME)
    assert friendly_hint("".join(job.log)) == str(failure.value)  # what the job shows as its error
    return job, str(failure.value)


# ---------------------------------------------------------------- the backup


def test_a_backup_is_taken_before_an_update_that_changes_the_code(world: World) -> None:
    before = _head(world.addons)
    new = world.push()
    job = _update()
    assert before != new and world.done == [
        ("docker", "stop odoo"),  # the code is there already: nothing is written after the backup
        ("backup", "before-update", new),
        ("upgrade", ["shop_mod"]),
        ("start", new, False, True),
    ]
    assert _head(world.addons) == new and job.notes[1]["text"].startswith("Backup taken before the update")
    assert STATE.get(NAME).get("update_failed") is None


def test_no_update_when_the_backup_fails(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(job: jobs.Job, name: str, kind: str = "manual", revision: str | None = None) -> list[Path]:
        raise jobs.JobError("database dump failed")

    monkeypatch.setattr(backups, "create", broken)
    before = _head(world.addons)
    world.push()
    job = jobs.Job(NAME, "Get latest code", "update", "admin1")
    with pytest.raises(jobs.JobError, match="failed at backing up the database; the instance was put back") as failure:
        operations.update_code(job, NAME)
    assert _head(world.addons) == before and world.done == [("docker", "stop odoo"), ("start", before, True, True)]
    assert operations.UPDATE_BACKUP_FAILED in str(failure.value)


def test_no_backup_when_already_up_to_date(world: World) -> None:
    job = _update()
    assert world.done == [] and "Already up to date" in job.notes[0]["text"]


def test_the_backup_kind_is_listed_and_kept_by_its_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    assert "before-update" in backups.KINDS and backups.FILE_RE.match("upd__upd__20261117-000000__before-update.zip")
    settings.backups_dir.mkdir(parents=True, exist_ok=True)
    store.folder(NAME).mkdir(parents=True, exist_ok=True)
    store.write_env(NAME, {"ODOO_VERSION": "18.0", "EDITION": "community"})
    stamps = iter(["20261117-000001", "20261117-000002", "20261117-000003"])

    def write(job: jobs.Job, name: str, db: str, facts: Any, stamp: str, kind: str) -> Path:
        path = settings.backups_dir / f"{name}__{db}__{next(stamps)}__{kind}.zip"
        path.write_bytes(b"zip")
        return path

    monkeypatch.setattr(backups, "_database_up", lambda job, name: None)
    monkeypatch.setattr(backups, "_backup_database", write)
    monkeypatch.setattr(operations.odoo, "databases", lambda name: ["upd"])
    job = jobs.Job(NAME, "Get latest code", "update", "admin1")
    monkeypatch.setattr(settings, "backups_keep_before_update", 1)
    monkeypatch.setattr(settings, "backup_delete_protect_hours", 0)
    (first,) = backups.create(job, NAME, "before-update")
    (second,) = backups.create(job, NAME, "before-update")
    assert not first.exists() and second.exists()  # BACKUPS_KEEP_BEFORE_UPDATE=1: only the latest is kept
    STATE.update(NAME, keep_backups=[second.name])  # an automatic rollback failed: kept for a restore by hand
    (third,) = backups.create(job, NAME, "before-update")
    assert second.exists() and third.exists()
    STATE.remove(NAME)
    shutil.rmtree(store.folder(NAME), ignore_errors=True)
    shutil.rmtree(settings.backups_dir, ignore_errors=True)


# ---------------------------------------------------------------- failures put the instance back


def test_a_pull_that_fails_puts_the_code_back(world: World) -> None:
    world.push("on github")
    (world.addons / "shop_mod" / "local.py").write_text("x = 1\n")  # changed on the server: the branches diverge
    _git(world.addons, "add", ".")
    _git(world.addons, "commit", "-qm", "on the server")
    before = _head(world.addons)
    job, message = _failing_update()
    assert message.startswith(
        f"The update to {_git(world.origin, 'rev-parse', 'main').strip()[:7]} failed at downloading the code; "
        f"the instance was put back to {before[:7]}."
    )
    assert "went in different directions" in message  # the explanation of the failure (core/hints.py)
    assert _head(world.addons) == before
    assert "restore" not in world.kinds()  # the database was not touched
    assert world.done == []  # Odoo was never stopped, and is not restarted
    assert job.steps[-1]["title"] == f"Putting the instance back to {before[:7]}"
    failed = STATE.get(NAME)["update_failed"]
    assert failed["rolled_back"] and failed["message"] == message
    assert audit.latest(instance=NAME)[0]["event"] == "update failed, instance put back"


def _failures(world: World, monkeypatch: pytest.MonkeyPatch, times: int) -> list[str]:
    """`times` automatic updates of the same commit, each as soon as it is due; their messages."""
    from sudoo.instances import update_retries

    messages, clock = [], [time.time()]
    monkeypatch.setattr(update_retries.time, "time", lambda: clock[0])
    for _ in range(times):
        messages.append(_failing_update(user="system")[1])
        due = STATE.get(NAME)["update_failed"]["next_try"]
        if due is None:
            break
        if due > clock[0]:
            assert not Polling.has_new_commits(NAME)  # not yet
            quiet = _update(user="system")  # a webhook delivered again
            assert "not tried again yet" in quiet.notes[0]["text"]
        clock[0] = due
        assert Polling.has_new_commits(NAME)
    return messages


def test_a_download_that_fails_for_a_moment_is_tried_again(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    new, pull = world.push(), operations._pull
    monkeypatch.setattr(
        operations, "_pull", lambda job, addons: (_ for _ in ()).throw(jobs.JobError("Could not resolve host"))
    )
    messages = _failures(world, monkeypatch, 5)
    assert len(messages) == 5 and world.done == []  # Odoo serves all the time
    assert "tried again at the next check for new code" in messages[0] and "tried again after" in messages[4]
    monkeypatch.setattr(operations, "_pull", pull)
    _update(user="system")
    assert _head(world.addons) == new and STATE.get(NAME)["update_failed"] is None


@pytest.mark.parametrize("times", [2, 0])
def test_a_backup_that_fails_is_tried_a_limited_number_of_times(
    world: World, monkeypatch: pytest.MonkeyPatch, times: int
) -> None:
    live.change({"update_backup_retry_times": times})
    before = _head(world.addons)
    world.push()

    def broken(job: jobs.Job, name: str, kind: str = "manual", revision: str | None = None) -> list[Path]:
        raise jobs.JobError("no space left")

    monkeypatch.setattr(backups, "create", broken)
    messages = _failures(world, monkeypatch, 9)
    assert len(messages) == times + 1 and world.kinds() == ["docker", "start"] * (times + 1)
    assert f"Its backup failed {times + 1} time" in messages[-1]
    assert all("tried again after" in message for message in messages[:-1])
    assert _head(world.addons) == before and not Polling.has_new_commits(NAME)
    world.push("newer")  # another commit starts from the beginning
    assert Polling.has_new_commits(NAME)
    _failing_update(user="system")
    assert STATE.get(NAME)["update_failed"]["tries"] == 1


def test_the_pause_grows_and_a_failure_of_the_code_is_not_tried_again(world: World) -> None:
    from sudoo.instances import update_retries
    from sudoo.instances.update_retries import DOWNLOAD

    pauses = []
    for tries in range(4):
        STATE.update(NAME, update_failed={"target": "abc", "counts": {"backup": tries}})
        found, _ = update_retries.after_failure(NAME, "abc", "backing up the database")
        pauses.append(round((found["next_try"] - time.time()) / 60) if found["next_try"] else None)
    assert pauses == [15, 30, 60, None]
    assert update_retries.after_failure(NAME, "new", "upgrading modules") == ({"tries": 1, "next_try": None}, "")
    for _ in range(9):  # failed downloads use up no try of the backup, and the other way round
        STATE.update(NAME, update_failed={"target": "new", **update_retries.after_failure(NAME, "new", DOWNLOAD)[0]})
    failed, message = update_retries.after_failure(NAME, "new", "stopping Odoo")
    assert failed["counts"] == {"download": 9, "backup": 1} and failed["next_try"] and "tried again after" in message
    store.update_env(NAME, AUTO_UPDATE="false")  # nothing would start it again
    assert update_retries.after_failure(NAME, "new", update_retries.DOWNLOAD)[0]["next_try"] is None


def test_a_failed_upgrade_puts_back_the_code_and_the_database(world: World) -> None:
    before = _head(world.addons)
    new = world.push()
    world.upgrade_fails = True
    _, message = _failing_update()
    assert message.startswith(f"The update to {new[:7]} failed at upgrading modules; the instance was put back to "
                              f"{before[:7]}.")  # fmt: skip
    assert "error in its XML files" in message
    assert _head(world.addons) == before
    assert world.kinds() == ["docker", "backup", "upgrade", "docker", "restore", "start"]
    assert world.done[4] == ("restore", "upd__upd__20261117-000000__before-update.zip")
    assert world.done[-1] == ("start", before, True, True)


def test_odoo_not_answering_after_the_update_puts_everything_back(world: World) -> None:
    before = _head(world.addons)
    world.push()
    world.start_failures = 1  # the new version does not answer; the previous one does
    _, message = _failing_update()
    assert f"failed at starting Odoo; the instance was put back to {before[:7]}." in message
    assert world.kinds() == ["docker", "backup", "upgrade", "start", "docker", "restore", "start"]
    assert _head(world.addons) == before


def test_without_an_upgrade_the_database_is_not_restored(world: World) -> None:
    store.update_env(NAME, AUTO_UPGRADE="false")
    before = _head(world.addons)
    world.push()
    world.start_failures = 1
    _, message = _failing_update()
    assert "failed at starting Odoo" in message and "restore" not in world.kinds()
    assert _head(world.addons) == before


def test_when_putting_back_fails_the_backup_is_kept_and_named(world: World) -> None:
    world.push()
    world.upgrade_fails, world.start_failures = True, 99
    _, message = _failing_update()
    assert "failed at upgrading modules, and putting the instance back to" in message and "failed too" in message
    assert "kept for a restore by hand: upd__upd__20261117-000000__before-update.zip" in message
    state = STATE.get(NAME)
    assert not state["update_failed"]["rolled_back"]
    assert state["keep_backups"] == ["upd__upd__20261117-000000__before-update.zip"]
    assert audit.latest(instance=NAME)[0]["event"] == "update failed, rollback failed"


def test_a_failed_commit_is_not_tried_again_automatically(world: World) -> None:
    from sudoo.web.v1.resources import update_failure

    new = world.push()
    world.upgrade_fails = True
    _failing_update(user="system")
    shown = update_failure(STATE.get(NAME).get("update_failed"))
    assert shown is not None and shown["rolled_back"] and shown["job"].startswith("/api/v1/jobs/")
    assert not Polling.has_new_commits(NAME)  # polling does not ask for it again
    world.done.clear()
    job = _update(user="system")  # a webhook delivered again: skipped
    assert world.done == [] and "not tried again automatically" in job.notes[0]["text"]

    world.upgrade_fails = False
    _update()  # Get latest code tries it again
    assert _head(world.addons) == new and STATE.get(NAME).get("update_failed") is None
    assert update_failure(STATE.get(NAME).get("update_failed")) is None


# ---------------------------------------------------------------- paused instances and the setting


def test_a_paused_instance_is_backed_up_only_before_an_upgrade(world: World) -> None:
    world.paused = True
    store.update_env(NAME, AUTO_UPGRADE="false")
    world.push("one")
    _update()
    assert world.done == []  # code updated, applied on the next start, as before

    store.update_env(NAME, AUTO_UPGRADE="true")
    new = world.push("two")
    _update()
    # the backup comes after the pull (only then is it known that an upgrade runs) and before the upgrade
    assert world.done == [("backup", "before-update", new), ("upgrade", ["shop_mod"]), ("docker", "stop")]


def test_a_paused_instance_stays_paused_when_put_back(world: World) -> None:
    world.paused = True
    before = _head(world.addons)
    world.push()
    world.upgrade_fails = True
    _, message = _failing_update()
    assert f"put back to {before[:7]}" in message and _head(world.addons) == before
    # stopped after the failed upgrade, and again after the backup was put back (which starts the database)
    assert world.kinds() == ["backup", "upgrade", "docker", "docker", "restore", "docker"]
    assert world.done[-1] == ("docker", "stop") and "start" not in world.kinds()


def test_with_safe_updates_off_updates_work_as_before(world: World) -> None:
    live.change({"safe_updates": False})
    new = world.push()
    world.upgrade_fails = True
    job = jobs.Job(NAME, "Get latest code", "update", "admin1")
    with pytest.raises(jobs.JobError, match="command failed"):
        operations.update_code(job, NAME)
    assert world.kinds() == ["upgrade"]  # no backup, nothing put back
    assert _head(world.addons) == new and STATE.get(NAME).get("update_failed") is None


def test_a_production_instance_is_updated_safely_even_with_safe_updates_off(world: World) -> None:
    live.change({"safe_updates": False})
    store.update_env(NAME, STAGE="production")
    before = _head(world.addons)
    world.push()
    world.upgrade_fails = True
    job, message = _failing_update()
    assert world.kinds()[:2] == ["docker", "backup"] and "restore" in world.kinds()  # backed up first, then put back
    assert _head(world.addons) == before and "was put back" in message


def test_recent_commits_have_iso_times_and_full_hashes(tmp_path: Path) -> None:
    """The instance page shows when each commit was made in the reader's language: the API gives ISO times in UTC
    (never git's English "3 hours ago"), the whole hash for links, and subjects with a "|" intact."""
    from sudoo.repos.gitrepo import commits

    env = {"GIT_AUTHOR_NAME": "Lena", "GIT_AUTHOR_EMAIL": "l@example.com", "GIT_COMMITTER_NAME": "Lena"}
    env |= {"GIT_COMMITTER_EMAIL": "l@example.com", "GIT_COMMITTER_DATE": "2026-11-18T08:34:19+02:00"}
    run = {"cwd": tmp_path, "check": True, "capture_output": True, "env": {**env, "PATH": "/usr/bin:/bin"}}
    subprocess.run(["git", "init", "-q"], **run)  # type: ignore[call-overload]
    subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "Totals | per payment method"], **run)  # type: ignore[call-overload]
    (found,) = commits(tmp_path)
    assert found["when"] == "2026-11-18T06:34:19Z" and found["author"] == "Lena"
    assert found["subject"] == "Totals | per payment method"
    assert len(found["full_sha"]) == 40 and found["full_sha"].startswith(found["sha"])
