"""Installing modules from an instance's page (instances/odoo_install.py) on a real Odoo 17 made the way the panel makes
one: what visitors see meanwhile, and that the instance is as before after each way it can go wrong.

Skipped unless SUDOO_DOCKER_TESTS=1, like test_seamless_docker.py, whose instance it uses.

    SUDOO_DOCKER_TESTS=1 uv run pytest tests/test_install_docker.py
"""

from __future__ import annotations

import os
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from typing import Any

import pytest

from sudoo import engines
from sudoo.config import live
from sudoo.core import jobs
from sudoo.core.jobs import Job, JobError
from sudoo.core.shell import capture
from sudoo.core.state import STATE
from sudoo.instances import backups, monitor, odoo, odoo_install, operations, store
from test_seamless_docker import DB, NAME, _limit_ours, instance  # noqa: F401 - the fixture

pytestmark = pytest.mark.skipif(
    os.environ.get("SUDOO_DOCKER_TESTS") != "1", reason="needs Docker (SUDOO_DOCKER_TESTS=1)"
)

SECOND = f"{DB}_two"
GOOD = "def hook(env):\n    env['ir.config_parameter'].set_param('{name}', 'here')\n"
FAILS = "def hook(env):\n    raise ValueError('it cannot')\n"
HANGS = "import time\n\n\ndef hook(env):\n    time.sleep(3600)\n"


def _module(name: str, code: str, depends: str = "base") -> None:
    folder = store.addons_dir(NAME) / name
    folder.mkdir(exist_ok=True)
    (folder / "__init__.py").write_text(code.replace("{name}", name))
    (folder / "__manifest__.py").write_text(repr({"name": name, "depends": [depends], "post_init_hook": "hook"}))


def _sql(query: str, db: str = DB) -> str:
    return capture(engines.of(NAME).exec_cmd(NAME, "db", "psql", "-U", "odoo", "-d", db, "-tAc", query)).strip()


def _state(name: str, db: str = DB) -> str:
    return _sql(f"SELECT state FROM ir_module_module WHERE name = '{name}'", db)


def _pending(db: str = DB) -> str:
    return _sql("SELECT count(*) FROM ir_module_module WHERE state IN ('to install', 'to upgrade', 'to remove')", db)


def _left() -> str:
    return capture(["docker", "ps", "-q", "--filter", "name=^sudoo-run-"]).strip()


def _answers(port: int) -> tuple[int, str]:
    request = urllib.request.Request(f"http://127.0.0.1:{port}/web/login", headers={"Accept": "text/html"})
    try:
        with urllib.request.urlopen(request, timeout=30) as answer:
            return answer.status, answer.read().decode()
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode()


def _why(job: Job) -> str:
    return str((job.failure or {}).get("reason") or "") + str(job.hint or "")


def _install(*modules: str, meanwhile: Callable[[Job], Any] | None = None) -> Job:
    job = jobs.start(NAME, "Install modules", "install", odoo_install.install, NAME, list(modules))
    until = time.time() + 400
    while job.status in ("queued", "running") and time.time() < until:
        if meanwhile:
            meanwhile(job)
        time.sleep(1)
    print(modules, job.status, [s["title"] for s in job.steps], [n["text"] for n in job.notes], _why(job))
    assert job.status in ("success", "error", "failed"), job.status
    assert not _left() and not STATE.get(NAME).get(odoo_install.INSTALLING)
    monitor.collect()
    return job


@pytest.fixture(autouse=True)
def as_it_was(request: pytest.FixtureRequest) -> Iterator[None]:
    yield
    live.change({"safe_updates": None, "install_modules_quiet_minutes": None})


def test_installs_and_says_so_to_visitors(instance: dict[str, Any]) -> None:  # noqa: F811
    _module("in_good", GOOD + "    import time\n    time.sleep(8)\n")
    seen: set[tuple[int, str]] = set()
    progress: set[str] = set()

    def look(job: Job) -> None:
        status, text = _answers(instance["gateway_port"])
        seen.add((status, text.partition("<h1>")[2].partition("</h1>")[0]))
        progress.update(str(s.get("progress")) for s in job.steps if s.get("progress"))

    job = _install("in_good", "in_nothing", meanwhile=look)
    print(seen, progress)
    assert job.status == "success" and _state("in_good") == "installed"
    assert any("in_nothing" in note["text"] and note["level"] == "warning" for note in job.notes)
    assert (503, "Installing apps") in seen and all(status in (200, 503) for status, _ in seen)
    assert any(text.startswith("Setting up the module in_good: ") for text in progress)
    assert _answers(instance["gateway_port"])[0] == 200
    assert "installed already" in _install("in_good").notes[0]["text"]


def test_one_that_fails_leaves_nothing(instance: dict[str, Any]) -> None:  # noqa: F811
    _module("in_first", GOOD)
    _module("in_fails", FAILS, "in_first")
    job = _install("in_fails")
    assert job.status != "success" and _state("in_first") != "installed" and _pending() == "0"
    assert _sql("SELECT count(*) FROM ir_config_parameter WHERE key = 'in_first'") == "0"
    assert _answers(instance["gateway_port"])[0] == 200
    # without a backup it is what Odoo itself leaves: it saves what a module writes before it marks it as installed
    store.update_env(NAME, STAGE="development")
    live.change({"safe_updates": False})
    try:
        job = _install("in_fails")
    finally:
        store.update_env(NAME, STAGE="production")
    assert job.status != "success" and not any("Backing up" in step["title"] for step in job.steps)
    assert (_state("in_fails"), _pending()) == ("uninstalled", "0")
    assert "can still be in the data" in _why(job)
    assert _answers(instance["gateway_port"])[0] == 200


def test_one_that_hangs_is_stopped(instance: dict[str, Any]) -> None:  # noqa: F811
    _module("in_hangs", HANGS)

    def stop(job: Job) -> None:
        if any("in_hangs" in str(step.get("progress")) for step in job.steps):
            assert odoo_install.running(NAME)["modules"] == ["in_hangs"]  # type: ignore[index]
            odoo_install.ask_to_stop(NAME)

    began = time.time()
    job = _install("in_hangs", meanwhile=stop)
    assert job.status != "success" and time.time() - began < 200 and "Somebody stopped it" in _why(job)
    assert _state("in_hangs") != "installed" and _pending() == "0"
    assert _answers(instance["gateway_port"])[0] == 200
    live.change({"install_modules_quiet_minutes": 0.3})  # and by itself, when that is chosen
    job = _install("in_hangs")
    assert "nothing new" in _why(job) and _pending() == "0"
    assert _answers(instance["gateway_port"])[0] == 200


def test_a_backup_that_fails_changes_nothing(
    instance: dict[str, Any], monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:
    _module("in_never", GOOD)

    def no_room(*args: Any, **kwargs: Any) -> None:
        raise JobError("no room")

    monkeypatch.setattr(backups, "create", no_room)
    monkeypatch.setattr(odoo_install, "put_back", lambda *args: pytest.fail("nothing to put back"))
    job = _install("in_never")
    assert "Nothing was changed" in _why(job) and _state("in_never") != "installed"
    assert _answers(instance["gateway_port"])[0] == 200


def test_a_paused_instance_stays_paused(instance: dict[str, Any]) -> None:  # noqa: F811
    _module("in_paused", GOOD)
    operations.pause(Job(NAME, "Pause", "pause", "admin1"), NAME)
    monitor.collect()
    assert operations._paused(NAME)
    for modules, good in ((["in_paused"], True), (["in_hangs2"], False)):
        if not good:
            _module("in_hangs2", FAILS)
        job = _install(*modules)
        assert (job.status == "success") is good and STATE.get(NAME).get("paused")
        assert not any(step["title"] == "Starting Odoo" for step in job.steps)
        assert not monitor.STATUS[NAME].get("running")
    operations.wake(Job(NAME, "Start", "wake", "admin1"), NAME)
    _limit_ours()
    monitor.collect()
    assert (_state("in_paused"), _pending()) == ("installed", "0") and _state("in_hangs2") != "installed"


def test_cut_off_by_the_end_of_the_panel(instance: dict[str, Any]) -> None:  # noqa: F811
    _module("in_cut", HANGS)
    before = Job(NAME, "Install modules", "install", "admin1")
    engines.of(NAME).stop(before, NAME, "odoo")
    saved = [path.name for path in backups.create(before, NAME, "before-update")]
    STATE.update(NAME, installing={"job": before.id, "modules": ["in_cut"], "began": True, "backup": saved})
    command, container = jobs._named_compose_run(
        odoo.run_cmd(NAME, "-d", DB, "-i", "in_cut", "--stop-after-init", "--no-http"), before.id
    )
    client = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    until = time.time() + 90
    while _state("in_cut") != "to install" and time.time() < until:
        time.sleep(1)
    client.kill()
    client.wait()
    assert _left(), "the installation goes on without the panel"
    assert odoo_install.recover(jobs.start) == [NAME]
    until = time.time() + 200
    while (jobs.unfinished(NAME) or STATE.get(NAME).get("installing")) and time.time() < until:
        time.sleep(1)
    assert not _left() and not STATE.get(NAME).get("installing")
    assert _state("in_cut") != "installed" and _pending() == "0"
    assert _answers(instance["gateway_port"])[0] == 200


def test_every_database_of_the_instance(instance: dict[str, Any]) -> None:  # noqa: F811
    _module("in_both", GOOD)
    _module("in_both_fails", FAILS)
    quiet = Job(NAME, "x", "restart", "admin1")
    engines.of(NAME).stop(quiet, NAME, "odoo")
    _sql(f'CREATE DATABASE "{SECOND}" TEMPLATE "{DB}"', "postgres")
    copy = 'cp -a "/var/lib/odoo/filestore/$1" "/var/lib/odoo/filestore/$2"'
    quiet.run(odoo.filestore_cmd(NAME, copy, DB, SECOND), timeout=120)
    store.update_env(NAME, DB_NAME=f"{DB},{SECOND}")
    try:
        job = _install("in_both")
        assert job.status == "success" and [_state("in_both", db) for db in (DB, SECOND)] == ["installed"] * 2
        job = _install("in_both_fails")
        assert job.status != "success" and [_pending(db) for db in (DB, SECOND)] == ["0", "0"]
        assert [_state("in_both", db) for db in (DB, SECOND)] == ["installed"] * 2
    finally:
        store.update_env(NAME, DB_NAME=DB)
