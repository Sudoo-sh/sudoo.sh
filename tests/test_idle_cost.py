"""What the panel does while nothing happens stays cheap: each repository is read once per check, the SSH command git
starts loads no settings, the health checks load only the standard library, the containers are listed once, and a
sleeping instance's database does not keep running (perf/idle_cost.py measures it)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from tests.instance_helpers import clear, make_instance

from sudoo import background, projects
from sudoo.config import Settings, settings
from sudoo.core import jobs, vault
from sudoo.core.state import STATE
from sudoo.instances import integrity, monitor, odoo, store
from sudoo.projects import automation, branches, previews
from sudoo.repos import git_ssh, github, readings
from sudoo.triggers import polling

REPO = Path(__file__).resolve().parent.parent


def _git(cwd: Path, *args: str) -> str:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    done = subprocess.run(["git", *identity, *args], cwd=cwd, check=True, capture_output=True, text=True)
    return done.stdout.strip()


class Shop:
    """One repository, three instances that follow it, and a count of the times it is read."""

    def __init__(self, tmp_path: Path) -> None:
        self.origin, self.work = tmp_path / "shop.git", tmp_path / "work"
        self.names = ["idle-a", "idle-b", "idle-c"]
        self.reads: list[str] = []
        self.fetches = 0

    def push(self) -> str:
        _git(self.work, "commit", "-q", "--allow-empty", "-m", "more")
        _git(self.work, "push", "-q", "origin", "main")
        return _git(self.work, "rev-parse", "HEAD")

    def round(self) -> list[str]:
        """One round of the check for new commits; the instances an update is asked for."""
        asked: list[str] = []
        with readings.since(time.monotonic()):
            polling.Polling(Settings()).poll_instances(lambda name, reason: asked.append(name))
        return asked


@pytest.fixture
def shop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Shop]:
    found, made = Shop(tmp_path), []
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(found.origin))
    _git(tmp_path, "clone", "-q", str(found.origin), str(found.work))
    _git(found.work, "checkout", "-q", "-B", "main")
    found.push()
    for name in found.names:
        make_instance(made, name, "development", GIT_BRANCH="main", AUTO_UPDATE="true")
        _git(tmp_path, "clone", "-q", str(found.origin), str(store.addons_dir(name)))
        STATE.remove(name)
    monkeypatch.setattr(store, "names", lambda: list(found.names))
    run = subprocess.run

    def counted(cmd: Any, *args: Any, **kwargs: Any) -> Any:
        if cmd[:2] == ["git", "ls-remote"]:
            found.reads.append(cmd[-3])
        found.fetches += "fetch" in cmd
        return run(cmd, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", counted)
    readings.forget()
    yield found
    readings.forget()
    for name in found.names:
        STATE.remove(name)
    clear(made)


# ---------------------------------------------------------------- one reading per repository


def test_a_check_reads_a_repository_once_for_all_its_instances(shop: Shop) -> None:
    assert shop.round() == []
    assert len(shop.reads) == 1 and shop.fetches == 0  # nothing new: nothing is downloaded either
    assert shop.round() == []
    assert len(shop.reads) == 2  # every check reads again


def test_a_new_commit_is_noticed_by_the_next_check_and_downloaded_once(shop: Shop) -> None:
    shop.round()
    new = shop.push()
    assert shop.round() == shop.names
    assert shop.fetches == 3
    assert _git(store.addons_dir("idle-a"), "rev-parse", "refs/remotes/origin/main") == new
    assert shop.round() == shop.names  # still not applied (busy, outside its window): asked for again
    assert shop.fetches == 3  # without downloading it again


def test_a_failed_or_empty_reading_changes_nothing(shop: Shop, monkeypatch: pytest.MonkeyPatch) -> None:
    shop.push()
    for answer in (({}, None, "GitHub did not answer in time."), ({}, None, None)):
        monkeypatch.setattr(github, "_read_heads", lambda address, answer=answer: answer)
        assert shop.round() == []
        assert all(not STATE.get(name).get("branch_missing") for name in shop.names)
    monkeypatch.setattr(github, "_read_heads", lambda address: ({"other": "a" * 40}, "other", None))
    assert shop.round() == []
    assert all(STATE.get(name).get("branch_missing") for name in shop.names)  # really gone
    monkeypatch.setattr(github, "_read_heads", lambda address: ({}, None, "not reachable"))
    shop.round()
    assert all(STATE.get(name).get("branch_missing") for name in shop.names)  # and not "back" either


def test_one_instances_trouble_never_ends_the_check(shop: Shop, monkeypatch: pytest.MonkeyPatch) -> None:
    def new_commits(name: str) -> bool:
        if name == "idle-a":
            raise OSError("its folder is being removed")
        return True

    monkeypatch.setattr(polling.Polling, "has_new_commits", staticmethod(new_commits))
    assert shop.round() == ["idle-b", "idle-c"]


def _heads(sha: str = "a" * 40, error: str | None = None) -> readings.Heads:
    return ({} if error else {"main": sha}), None, error


def test_readings_are_shared_only_inside_a_check_and_only_recent_ones() -> None:
    readings.forget()
    count: list[int] = []

    def fresh() -> readings.Heads:
        count.append(1)
        return _heads(str(len(count)))

    readings.read("acme/shop", "x", fresh)
    readings.read("acme/shop", "x", fresh)
    assert len(count) == 2  # a refresh, a webhook: always read
    with readings.since(time.monotonic()):
        found = readings.read("acme/shop", "x", fresh)
        found[0]["added"] = "by a caller"
        assert readings.read("acme/shop", "y", fresh)[0] == {"main": "3"}
        readings.read("acme/other", "z", fresh)
    assert len(count) == 4
    readings.read("acme/shop", "x", fresh)
    assert len(count) == 5


def test_a_failure_is_shared_for_the_same_address_only() -> None:
    readings.forget()
    with readings.since(time.monotonic()):
        assert readings.read("acme/shop", "git@github.com:acme/shop", lambda: _heads(error="refused"))[2] == "refused"
        assert readings.read("acme/shop", "git@github.com:acme/shop", _heads)[2] == "refused"
        assert readings.read("acme/shop", "https://github.com/Acme/Shop", _heads)[2] is None


def test_two_checks_at_once_wait_for_one_reading() -> None:
    readings.forget()
    count: list[int] = []

    def slow() -> readings.Heads:
        count.append(1)
        time.sleep(0.2)
        return _heads()

    began = time.monotonic()

    def check() -> None:
        with readings.since(began):
            assert readings.read("acme/shop", "x", slow)[0]

    threads = [threading.Thread(target=check) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert len(count) == 1


@pytest.mark.parametrize(
    ("elapsed", "pause", "began"),
    [(0.0, 120, 0), (30.0, 90, 0), (120.001, 119.999, 120), (119.9999, 120.0001, 120), (250.0, 110, 240)],
)
def test_rounds_are_counted_from_the_start(
    monkeypatch: pytest.MonkeyPatch, elapsed: float, pause: float, began: float
) -> None:
    monkeypatch.setattr(readings, "_STARTED", 1000.0)
    monkeypatch.setattr(readings.time, "monotonic", lambda: 1000.0 + elapsed)
    assert readings.pause(120) == pytest.approx(pause)
    assert readings.began(120) == pytest.approx(1000 + began)


def test_the_two_background_checks_share_one_reading(monkeypatch: pytest.MonkeyPatch) -> None:
    readings.forget()
    reads: list[str] = []
    monkeypatch.setattr(github, "_read_heads", lambda address: reads.append(address) or _heads())
    project = {"id": "shop", "repository": "Acme/Shop", "repository_id": "acme/shop", "seen": ["main"]}
    monkeypatch.setattr(projects, "all_projects", lambda: [project])
    monkeypatch.setattr(previews, "poll", lambda project: {})
    monkeypatch.setattr(store, "names", lambda: ["one"])
    monkeypatch.setattr(polling.Polling, "poll_products", staticmethod(lambda: None))
    monkeypatch.setattr(polling.Polling, "idle_and_new",
                        lambda self, name: bool(github.heads("git@github.com:acme/shop")[2]))  # fmt: skip

    def one_round(loop: Any) -> None:
        pauses, here, really = iter([None]), threading.get_ident(), time.sleep

        def sleep(seconds: float) -> None:
            if threading.get_ident() != here:  # a background thread of the panel: left alone
                return really(seconds)
            assert 0 < seconds <= settings.poll_minutes * 60 + 1
            if next(pauses, "over") == "over":
                raise SystemExit

        monkeypatch.setattr(time, "sleep", sleep)
        with pytest.raises(SystemExit):
            loop()
        monkeypatch.setattr(time, "sleep", really)

    one_round(lambda: polling.Polling(Settings())._run(lambda name, reason: None))
    one_round(automation.sync_forever)
    assert len(reads) == 1


def test_a_page_uses_the_reading_a_check_just_made_until_the_project_is_forgotten(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    readings.forget()
    reads: list[str] = []
    monkeypatch.setattr(github, "_read_heads", lambda address: reads.append(address) or _heads())
    project = {"id": "idle-page", "repository": "Acme/Page"}
    with readings.since(time.monotonic()):
        github.heads("git@github.com:acme/page")
    assert branches.heads(project)[0] == {"main": "a" * 40}
    assert len(reads) == 1
    branches.forget("idle-page")  # a push arrived: what was read before it is too old
    branches.heads(project)
    assert len(reads) == 2
    branches.heads(project, refresh=True)
    assert len(reads) == 3


# ---------------------------------------------------------------- the SSH command


FAKE_SSH = """#!{python}
import json, os, stat, sys
key = sys.argv[sys.argv.index("-i") + 1]
with open(key) as fh:
    text = fh.read()
with open(os.environ["SEEN"], "w") as fh:
    json.dump({{"args": sys.argv[1:], "key": key, "text": text, "mode": stat.S_IMODE(os.stat(key).st_mode)}}, fh)
sys.exit(7)
"""


@pytest.fixture
def ssh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A repository with a deploy key, git's environment as the panel sets it, and a stand-in ssh. The file it writes
    what it saw to."""
    program = tmp_path / "bin" / "ssh"
    program.parent.mkdir()
    program.write_text(FAKE_SSH.format(python=sys.executable))
    program.chmod(0o755)
    memory = tmp_path / "memory"
    memory.mkdir()
    settings.deploy_keys_dir.mkdir(parents=True, exist_ok=True)
    key = github.key_file("acme/shop")
    vault.write_private(key, vault.encrypt("the private key", github.key_label("acme/shop")))
    before = dict(os.environ)
    github.configure_git()
    monkeypatch.setenv(git_ssh.MEMORY_ENV, str(memory))
    monkeypatch.setenv("SEEN", str(tmp_path / "seen.json"))
    monkeypatch.setenv("PATH", f"{program.parent}:{os.environ['PATH']}")
    yield tmp_path / "seen.json"
    key.unlink(missing_ok=True)
    os.environ.clear()
    os.environ.update(before)


def _connect(repository: str = "acme/shop", **env: str) -> subprocess.CompletedProcess[str]:
    command = [*os.environ["GIT_SSH_COMMAND"].split(), "-o", "SendEnv=GIT_PROTOCOL", "git@github.com",
               f"git-upload-pack '{repository}.git'"]  # fmt: skip
    return subprocess.run(command, capture_output=True, text=True, env={**os.environ, **env})


def test_the_key_is_readable_only_during_the_connection(ssh: Path, tmp_path: Path) -> None:
    assert _connect("Acme/Shop").returncode == 7  # ssh's own answer reaches git
    seen = json.loads(ssh.read_text())
    assert seen["text"] == "the private key" and seen["mode"] == 0o600
    assert Path(seen["key"]).parent == tmp_path / "memory"
    assert list((tmp_path / "memory").iterdir()) == []  # deleted
    options = [seen["args"][i + 1] for i, arg in enumerate(seen["args"]) if arg == "-o"]
    assert options == ["IdentitiesOnly=yes", f"UserKnownHostsFile={settings.keys_dir / 'known_hosts'}",
                       "StrictHostKeyChecking=accept-new", "ConnectTimeout=15", "SendEnv=GIT_PROTOCOL"]  # fmt: skip
    assert "the private key" not in github.key_file("acme/shop").read_text()


def test_the_folders_come_from_the_settings_when_git_was_not_configured(ssh: Path) -> None:
    assert _connect(**{git_ssh.KEYS_ENV: ""}).returncode == 7
    assert json.loads(ssh.read_text())["text"] == "the private key"


def test_a_missing_or_changed_key_never_connects(ssh: Path) -> None:
    done = _connect("acme/other")
    assert done.returncode == 1 and "no deploy key for acme/other" in done.stderr
    shutil.copy(github.key_file("acme/shop"), github.key_file("acme/other"))  # another repository's key
    try:
        done = _connect("acme/other")
    finally:
        github.key_file("acme/other").unlink()
    assert done.returncode == 1 and "Cannot decrypt" in done.stderr and "Traceback" not in done.stderr
    assert not ssh.exists()


@pytest.mark.parametrize(
    "module", ["sudoo.repos.git_ssh", "sudoo.mailcatcher.health", "sudoo.instances.gateway_health"]
)
def test_what_starts_all_the_time_loads_no_settings(module: str) -> None:
    code = f"import sys, {module}; print([m for m in ('pydantic', 'flask', 'sudoo.config') if m in sys.modules])"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert done.stdout.strip() == "[]"


def test_the_mail_catchers_container_uses_the_light_check() -> None:
    assert '["CMD", "python", "-m", "sudoo.mailcatcher.health"]' in (REPO / "compose.yaml").read_text()


# ---------------------------------------------------------------- the containers


def test_the_containers_are_listed_once_and_chosen_by_label_or_name(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [
        ("1", "odoo-shop-odoo-1", f"a=b,com.docker.compose.project=odoo-shop,{odoo.LABEL_INSTANCE}=shop"),
        ("2", "someones-database", "maintainer=com.docker.compose.project"),
        ("3", f"{settings.connector_prefix}shop", ""),
        ("4", "pretender", f"{odoo.LABEL_MANAGED}="),
    ]
    calls: list[list[str]] = []

    def capture(cmd: list[str], timeout: float = 30) -> str:
        calls.append(cmd)
        if cmd[1] == "ps":
            return "\n".join("\t".join(row) for row in rows)
        return json.dumps([{"Name": f"/{row[1]}"} for row in rows if row[0] in cmd[2:]])

    monkeypatch.setattr(integrity, "capture", capture)
    assert set(integrity._inspect_all()) == {"odoo-shop-odoo-1", f"{settings.connector_prefix}shop", "pretender"}
    assert [cmd[1] for cmd in calls] == ["ps", "inspect"]


# ---------------------------------------------------------------- databases left running


@pytest.fixture
def asleep(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    """The instance "sleeper": paused, its Odoo stopped, its database running. The databases that were stopped."""
    made: list[str] = []
    stopped: list[str] = []
    make_instance(made, "sleeper", "development")
    monkeypatch.setattr(store, "names", lambda: ["sleeper"])
    monkeypatch.setitem(monitor.STATUS, "sleeper", {"running": False, "db_running": True})
    STATE.update("sleeper", paused=True, switched_off=False)

    def succeeds(cmd: list[str], timeout: float = 30) -> bool:
        assert jobs.busy("sleeper")  # nothing else works on it meanwhile
        stopped.append(" ".join(cmd[-2:]))
        return True

    monkeypatch.setattr(background, "succeeds", succeeds)
    yield stopped
    STATE.remove("sleeper")
    clear(made)


def test_a_sleeping_instances_database_is_stopped_once(asleep: list[str]) -> None:
    assert background.stop_left_databases() == ["sleeper"]
    assert background.stop_left_databases() == []
    assert asleep == ["stop db"] and not jobs.busy("sleeper")


@pytest.mark.parametrize(
    ("measured", "state"),
    [
        ({"running": True, "db_running": True}, {}),  # it runs
        ({"running": False, "db_running": False}, {}),  # both stopped already
        ({"running": False, "db_running": True}, {"paused": False}),  # starting, or stopped some other way
    ],
)
def test_a_database_that_may_be_needed_is_left_alone(
    asleep: list[str], monkeypatch: pytest.MonkeyPatch, measured: dict[str, bool], state: dict[str, bool]
) -> None:
    monkeypatch.setitem(monitor.STATUS, "sleeper", measured)
    STATE.update("sleeper", **state)
    assert background.stop_left_databases() == [] and asleep == []


def test_a_database_another_job_reads_is_left_alone(asleep: list[str]) -> None:
    with jobs.INSTANCE_LOCKS["sleeper"]:  # a backup, or a staging instance's copy of it (projects/staging.py)
        assert background.stop_left_databases() == []
    assert asleep == []
