"""Installing modules from an instance's page (instances/odoo_install.py), without Odoo: what is undone after what, how it
is stopped, and the API. tests/test_install_docker.py does it on a real one."""

from __future__ import annotations

import sys
import time
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from sudoo import engines
from sudoo.config import live
from sudoo.core import jobs
from sudoo.core.jobs import Job, JobError
from sudoo.core.state import STATE
from sudoo.instances import backups, odoo, odoo_install, odoo_stall, operations, stages, store

NAME = "shop"
LOG = "2026-12-27 10:00:00,000 7 INFO shop odoo.modules.loading: Loading module sale (12/40)"
BACKUP = "shop__shop__2026-12-27.zip"


class Shop:
    def __init__(self) -> None:
        self.did: list[str] = []
        self.installed: set[str] = {"base"}
        self.fails: dict[str, Exception] = {}
        self.command = ["true"]
        self.gives = {"sale"}

    def do(self, what: str) -> None:
        self.did.append(what)
        if what in self.fails:
            raise self.fails[what]


@pytest.fixture
def shop(monkeypatch: pytest.MonkeyPatch) -> Iterator[Shop]:
    one = Shop()
    engine = SimpleNamespace(up=lambda *a, **k: None, stop=lambda *a: one.do("stop"))
    monkeypatch.setattr(engines, "of", lambda name: engine)
    monkeypatch.setattr(store, "read_env", lambda name: {"DB_NAME": NAME, "STAGE": "production"})
    monkeypatch.setattr(store, "names", lambda: [NAME])
    monkeypatch.setattr(odoo, "databases", lambda name: [NAME])
    monkeypatch.setattr(odoo, "wait_for_database", lambda name: True)
    monkeypatch.setattr(odoo, "run_cmd", lambda *a: one.did.append("install") or one.command)
    monkeypatch.setattr(operations, "refresh_addons_path", lambda job, name: None)
    monkeypatch.setattr(operations, "_paused", lambda name: False)
    monkeypatch.setattr(operations, "_start_odoo", lambda job, name, **k: one.do("start"))
    monkeypatch.setattr(backups, "installed_modules", lambda name, db: set(one.installed))
    monkeypatch.setattr(backups, "restore", lambda job, name, backup: one.do(f"restore {backup['file']}"))
    monkeypatch.setattr(odoo_stall, "put_back", lambda name, db: one.do("put back") or [])

    def create(job: Job, name: str, kind: str, **more: Any) -> list[Path]:
        one.do(f"backup {kind}")
        return [Path(BACKUP)]

    monkeypatch.setattr(backups, "create", create)
    yield one
    STATE.update(NAME, installing=None, install_stop=None, keep_backups=None, woken_for_work=None)
    live.change({"install_modules_quiet_minutes": None, "install_modules_max_minutes": None, "safe_updates": None})


def _install(*modules: str) -> Job:
    job = Job(NAME, "Install modules", "install", "admin1")
    odoo_install.install(job, NAME, list(modules or ("sale",)))
    assert STATE.get(NAME).get("installing") is None
    return job


def _prints(shop: Shop, code: str) -> None:
    shop.command = [sys.executable, "-u", "-c", code]


def test_stops_backs_up_installs_and_starts(shop: Shop) -> None:
    job = _install()
    assert shop.did == ["stop", "backup before-update", "install", "start"]
    assert "Not installed: sale" in job.notes[-1]["text"], "Odoo only skips what it does not know"
    assert [step["title"] for step in job.steps][-2:] == ["Installing modules (1)", "Starting Odoo"]


def test_what_is_there_already_changes_nothing(shop: Shop) -> None:
    job = _install("base")
    assert shop.did == [] and "installed already" in job.notes[0]["text"]


def test_a_failed_backup_touches_nothing(shop: Shop) -> None:
    shop.fails["backup before-update"] = JobError("docker run ... no room")
    with pytest.raises(JobError) as error:
        _install()
    assert shop.did == ["stop", "backup before-update", "start"]
    assert "Nothing was changed" in str(error.value) and "docker" not in str(error.value)


def test_a_failed_installation_is_undone_with_the_backup(shop: Shop) -> None:
    shop.command = ["false"]
    with pytest.raises(JobError, match="put back as it was before"):
        _install()
    assert shop.did == ["stop", "backup before-update", "install", "stop", f"restore {BACKUP}", "start"]


def test_without_a_backup_only_the_unfinished_are_put_back(shop: Shop, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(stages, "safe_updates", lambda env: False)
    shop.command = ["false"]
    with pytest.raises(JobError, match="no backup to put back"):
        _install()
    assert shop.did == ["stop", "install", "stop", "put back", "start"]


def test_an_odoo_that_does_not_answer_after_it_goes_back_too(shop: Shop, monkeypatch: pytest.MonkeyPatch) -> None:
    answers = iter([JobError("the container log"), None])

    def start(job: Job, name: str, strict: bool = False) -> None:
        shop.did.append(f"start {strict}")
        if error := next(answers):
            raise error

    monkeypatch.setattr(operations, "_start_odoo", start)
    with pytest.raises(JobError, match="Odoo did not answer after it") as error:
        _install()
    assert "container" not in str(error.value)
    assert [d for d in shop.did if d.startswith(("start", "restore"))] == [
        "start True",
        f"restore {BACKUP}",
        "start True",
    ]


def test_a_backup_that_cannot_be_put_back_is_kept(shop: Shop) -> None:
    shop.command = ["false"]
    shop.fails[f"restore {BACKUP}"] = JobError("no room")
    with pytest.raises(JobError, match="kept for a restore by hand"):
        _install()
    assert STATE.get(NAME)["keep_backups"] == [BACKUP]


def test_a_paused_one_is_not_started(shop: Shop, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(operations, "_paused", lambda name: True)
    monkeypatch.setattr("sudoo.instances.sleeping._stop", lambda job, name: shop.did.append("sleep"))
    job = _install()
    assert "start" not in shop.did and shop.did[-1] == "sleep"
    assert job.notes[-1]["text"] == odoo_install.STAYS_PAUSED


def test_says_which_module_and_stops_when_asked(shop: Shop, monkeypatch: pytest.MonkeyPatch) -> None:
    _prints(shop, f"import time; print({LOG!r}); time.sleep(4); print('x'); time.sleep(60)")
    began = time.monotonic()
    said: list[str] = []
    monkeypatch.setattr(Job, "progress", lambda self, text, percent=None: said.append(text))

    real = odoo_install._Watch.line

    def line(self: Any, text: str) -> None:
        assert odoo_install.running(NAME) == {"modules": ["sale"], "stopping": bool(said), "backup": True}
        assert odoo_install.ask_to_stop(NAME)
        real(self, text)

    monkeypatch.setattr(odoo_install._Watch, "line", line)
    with pytest.raises(JobError, match="Somebody stopped it"):
        _install()
    assert said[0] == "Setting up the module sale: 12 of 40" and time.monotonic() - began < 20
    assert shop.did[-2:] == [f"restore {BACKUP}", "start"]
    assert not odoo_install.ask_to_stop(NAME) and odoo_install.running(NAME) is None


def test_a_quiet_one_is_stopped_only_when_that_is_set(shop: Shop, monkeypatch: pytest.MonkeyPatch) -> None:
    job = Job(NAME, "Install modules", "install", "admin1")
    said: list[str] = []
    monkeypatch.setattr(job, "progress", said.append)
    watch = odoo_install._Watch(job, NAME)
    watch.line(LOG)
    watch.moved -= 600
    watch.silence()
    assert said[-1] == "Setting up the module sale: 12 of 40, nothing new for 10 minutes"
    live.change({"install_modules_quiet_minutes": 10})
    with pytest.raises(JobError, match="nothing new for 10 minutes"):
        watch.silence()


def test_a_command_ends_when_its_watcher_raises(tmp_path: Path) -> None:
    mark = tmp_path / "went on"

    def refuse(line: str) -> None:
        raise ValueError("no")

    code = f"import time; print('x', flush=True); time.sleep(2); open({str(mark)!r}, 'w')"
    with pytest.raises(ValueError, match="no"):
        Job(NAME, "x", "install", "admin1").run_watched([sys.executable, "-c", code], 30, refuse, lambda: None)
    time.sleep(2.5)
    assert not mark.exists()


@pytest.mark.parametrize("began", [True, False])
def test_one_that_the_end_of_the_panel_cut_off(shop: Shop, monkeypatch: pytest.MonkeyPatch, began: bool) -> None:
    ended: list[str] = []
    monkeypatch.setattr(jobs, "end_left_commands", ended.append)
    STATE.update(
        NAME,
        installing={
            "job": "j1",
            "modules": ["sale"],
            "safe": True,
            "began": began,
            "backup": [BACKUP] if began else [],
        },
    )
    started: list[tuple[Any, ...]] = []
    monkeypatch.setattr(jobs, "start", lambda *args, **more: started.append(args))
    assert odoo_install.recover() == [NAME]
    job = Job(NAME, "Finish an interrupted installation", "update", "system")
    started[0][3](job, NAME)
    assert ended == ["j1"] and shop.did == (["stop", f"restore {BACKUP}", "start"] if began else ["stop", "start"])
    assert STATE.get(NAME).get("installing") is None and bool(job.notes) is began
    assert odoo_install.recover() == []


def test_one_cut_off_in_a_paused_instance_leaves_it_off(shop: Shop, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(jobs, "end_left_commands", lambda job: None)
    run = {"job": "j1", "modules": ["sale"], "safe": True, "began": True, "backup": [BACKUP]}
    STATE.update(NAME, installing=run, woken_for_work={"job": "j1", "paused": True, "switched_off": False})
    odoo_install.resume(Job(NAME, "Finish an interrupted installation", "update", "system"), NAME)
    assert shop.did == ["stop", f"restore {BACKUP}"] and STATE.get(NAME).get("woken_for_work")


def test_one_cut_off_without_a_backup_says_what_can_remain(shop: Shop, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(jobs, "end_left_commands", lambda job: None)
    STATE.update(NAME, installing={"job": "j1", "modules": ["sale"], "safe": False, "began": True, "backup": []})
    assert odoo_install.running(NAME) == {"modules": ["sale"], "stopping": False, "backup": False}
    job = Job(NAME, "Finish an interrupted installation", "update", "system")
    odoo_install.resume(job, NAME)
    assert shop.did == ["stop", "put back", "start"] and "can still be in the data" in str(job.notes)
