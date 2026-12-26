"""Copies of another instance's data and the stages of instances: nothing starts an Odoo instance before the copy in it
is harmless, a copy is switched off and masked before the instance's own code runs on it, where upgrade copies belong,
whose rights a restore test asks for, and who changes a stage. Docker and PostgreSQL never run."""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from sudoo import accounts, frameworks, projects
from sudoo.config import live, settings
from sudoo.core import jobs
from sudoo.core.jobs import Job, JobError
from sudoo.core.state import STATE
from sudoo.frameworks.importing import IMPORTED
from sudoo.instances import (
    backups,
    gateway,
    integrity,
    masking,
    operations,
    planning,
    restore_test,
    stages,
    store,
)
from sudoo.projects import access, staging
from sudoo.repos import gitrepo, mirror, submodule_guard
from sudoo.storage import storage
from sudoo.upgrades import run as upgrade_run

NAME, OTHER = "cas-one", "cas-two"
MARK = "COPYING"


def _instance(name: str = NAME, stage: str = "staging", **env: Any) -> None:
    folder = store.folder(name)
    (folder / "addons").mkdir(parents=True, exist_ok=True)
    (folder / "docker-compose.yml").write_text("services: {}\n")
    store.write_env(
        name,
        {"ODOO_VERSION": "18.0", "EDITION": "community", "GATEWAY_PORT": 39990, "ODOO_PORT": 39991,
            "DB_NAME": name.replace("-", "_"), "GIT_BRANCH": "main",
         "AUTO_UPDATE": "false", "AUTO_UPGRADE": "false", "AUTO_PAUSE": "false", "DELETE_AFTER_DAYS": "0",
         "CREATED_AT": int(time.time()), "STAGE": stage, **env},
    )  # fmt: skip


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    yield
    for name in (NAME, OTHER):
        shutil.rmtree(store.folder(name), ignore_errors=True)
        STATE.remove(name)
    for key in list(storage().all(projects.COLLECTION)):
        projects.remove(key)
    shutil.rmtree(settings.backups_dir, ignore_errors=True)
    live.change(dict.fromkeys(live.overrides()))
    access.forget_restrictions()


@pytest.fixture
def job(monkeypatch: pytest.MonkeyPatch) -> Job:
    made = Job(NAME, "Test", "restore", "t")
    monkeypatch.setattr(made, "run", lambda *a, **k: "")
    monkeypatch.setattr(made, "run_unchecked", lambda *a, **k: 0)
    return made


BACKUP = {
    "file": "cas-two__cas_two__20261112-000000__manual.zip",
    "instance": OTHER,
    "db": "cas_two",
    "created": 1.0,
    "version": "18.0",
    "series": "18.0",
    "kind": "manual",
}


@pytest.fixture
def copying(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The steps of a copy; `fail` names the one that fails, `marks` holds what the .env said during each."""
    world: dict[str, Any] = {"fail": "", "marks": {}, "started": 0}

    def step(what: str, answer: Any = None) -> Callable[..., Any]:
        def work(job: Job, name: str, *args: Any, **kwargs: Any) -> Any:
            world["marks"][what] = store.read_env(name).get(MARK)
            if world["fail"] == what:
                raise JobError(f"{what} failed")
            return answer

        return work

    def started(job: Job, name: str) -> None:
        world["marks"]["start"] = store.read_env(name).get(MARK)
        world["started"] += 1

    monkeypatch.setattr(backups, "all_backups", lambda: [BACKUP])
    monkeypatch.setattr(backups, "problem", lambda *a: None)
    monkeypatch.setattr(backups, "restore", step("restore"))
    monkeypatch.setattr(backups, "neutralize", step("neutralize", "ok"))
    monkeypatch.setattr(operations, "_adopt_admin", step("admin", "admin"))
    monkeypatch.setattr(operations, "_stop_and_save", lambda *a, **k: [])
    monkeypatch.setattr(operations, "_finish_restore", started)
    return world


# ---------------------------------------------------------------- an unfinished copy


@pytest.mark.parametrize("step", ["restore", "neutralize", "admin"])
def test_a_restore_that_fails_in_the_middle_leaves_the_instance_off(
    job: Job, copying: dict[str, Any], step: str
) -> None:
    _instance()
    copying["fail"] = step
    with pytest.raises(JobError, match=f"{step} failed"):
        operations.restore(job, NAME, BACKUP["file"])
    assert store.read_env(NAME)[MARK] == "cas_one" and integrity.unfinished(NAME) and not copying["started"]
    assert any("stays off" in note["text"] for note in job.notes)

    copying["fail"] = ""  # a restore that goes through finishes it
    operations.restore(job, NAME, BACKUP["file"])
    assert set(copying["marks"].values()) - {None} == {"cas_one"} and copying["marks"]["start"] is None
    assert not integrity.unfinished(NAME) and copying["started"] == 1


def test_its_own_data_makes_it_whole_again(job: Job, copying: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    _instance()
    store.update_env(NAME, **{MARK: "cas_one"})
    own = {**BACKUP, "file": "cas-one__cas_one__20261112-000000__manual.zip", "instance": NAME, "db": "cas_one",
           "created": time.time() + 60}  # fmt: skip
    monkeypatch.setattr(backups, "all_backups", lambda: [own])
    operations.restore(job, NAME, own["file"])
    assert not integrity.unfinished(NAME) and "neutralize" not in copying["marks"]


def test_another_database_of_the_instance_does_not_finish_the_copy() -> None:
    _instance()
    integrity.begin_copy(NAME, "cas_one")
    integrity.copy_is_safe(NAME, ["elsewhere"])
    assert integrity.unfinished(NAME)
    integrity.copy_is_safe(NAME, ["elsewhere", "cas_one"])
    assert not integrity.unfinished(NAME)


def test_a_rebuild_from_production_that_fails_leaves_staging_off(
    job: Job, copying: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    pid = projects.create(repository="Acme/Cas", odoo_version="18.0", edition="community", origin="linked", user="t")[
        "id"
    ]
    _instance(OTHER, "production", PROJECT=pid)
    _instance(NAME, "staging", PROJECT=pid, GIT_BRANCH="qa")
    monkeypatch.setattr(backups, "create", lambda *a, **k: [settings.backups_dir / BACKUP["file"]])
    for step in ("_require_branch", "_pull", "refresh_addons_path"):
        monkeypatch.setattr(operations, step, lambda *a, **k: None)
    copying["fail"] = "neutralize"
    with pytest.raises(JobError, match="neutralize failed"):
        staging.rebuild(job, NAME)
    assert integrity.unfinished(NAME) and not copying["started"]


@pytest.mark.parametrize("action", [operations._start_odoo, operations.wake, operations.restart, operations.repair])
def test_nothing_starts_an_unfinished_copy(job: Job, monkeypatch: pytest.MonkeyPatch, action: Any) -> None:
    _instance()
    store.update_env(NAME, **{MARK: "cas_one"})
    ran: list[Any] = []
    monkeypatch.setattr(job, "run", lambda cmd, **k: ran.append(cmd) or "")
    with pytest.raises(JobError, match="was not finished") as refused:
        action(job, NAME)
    assert not any("up" in cmd for cmd in ran)
    assert "delete it" in str(refused.value.hint)


def test_a_visit_does_not_start_an_unfinished_copy(monkeypatch: pytest.MonkeyPatch) -> None:
    _instance()
    store.update_env(NAME, **{MARK: "cas_one"})
    woken: list[str] = []
    monkeypatch.setattr(gateway, "_wake", woken.append)
    assert gateway.wake_decision(NAME)[0] == "off" and not woken


def test_no_backup_is_taken_of_an_unfinished_copy(job: Job) -> None:
    _instance()
    store.update_env(NAME, **{MARK: "cas_one"})
    with pytest.raises(JobError, match="no backup"):
        backups.create(job, NAME)


@pytest.mark.parametrize("no_backup", [False, True])
def test_an_unfinished_copy_can_be_deleted(job: Job, monkeypatch: pytest.MonkeyPatch, no_backup: bool) -> None:
    _instance()
    store.update_env(NAME, **{MARK: "cas_one"})

    class Engine:
        def remove(self, *a: Any, **k: Any) -> None:
            pass

    monkeypatch.setattr(operations.engines, "of", lambda name: Engine())
    monkeypatch.setattr(operations.mail_catcher, "detach", lambda name: None)
    monkeypatch.setattr(operations.gateway, "remove", lambda name: None)
    monkeypatch.setattr(backups, "create", lambda *a, **k: pytest.fail("what it holds now is not backed up"))
    operations.delete(job, NAME, no_backup=no_backup)
    assert not store.folder(NAME).exists()


def test_writing_the_configuration_keeps_what_the_panel_noted(job: Job, monkeypatch: pytest.MonkeyPatch) -> None:
    noted = {MARK: "cas_one", stages.RIGHTS_ENV: "production", gitrepo.PUBLIC_ENV: "true"}
    _instance(**noted)

    class Stop(Exception):
        pass

    def stop(*args: Any) -> None:
        raise Stop

    monkeypatch.setattr(integrity, "pin_images", lambda *a: {"ODOO_IMAGE_REF": "odoo:18.0@sha256:" + "a" * 64})
    monkeypatch.setattr(type(frameworks.of(NAME)), "prepare_inputs", lambda self, name: None)
    monkeypatch.setattr(integrity, "render", stop)  # after the .env was written
    with pytest.raises(Stop):
        integrity.apply(job, NAME)
    env = store.read_env(NAME)
    assert env["ODOO_IMAGE_REF"].startswith("odoo:18.0@") and noted.items() <= env.items()


def test_the_mark_changes_nothing_the_containers_are_made_from() -> None:
    _instance()
    odoo = frameworks.of(NAME)
    assert odoo.copying_key == MARK and MARK not in odoo.inputs


# ---------------------------------------------------------------- a new instance from a backup


@pytest.mark.parametrize(
    ("source", "moved", "foreign"), [(NAME, False, True), (OTHER, False, True), (NAME, True, False)]
)
def test_a_new_instance_is_marked_unless_it_is_the_same_one_from_another_server(
    job: Job, monkeypatch: pytest.MonkeyPatch, source: str, moved: bool, foreign: bool
) -> None:
    written: dict[str, Any] = {}

    class Stop(Exception):
        pass

    def write(name: str, env: dict[str, Any]) -> None:
        written.update(env)
        raise Stop

    monkeypatch.setattr(store, "write_env", write)
    monkeypatch.setattr(operations, "_download_images", lambda *a: None)
    monkeypatch.setattr(backups, "all_backups", lambda: [{**BACKUP, "instance": source}])
    monkeypatch.setattr(backups, "problem", lambda *a: None)
    store.folder(NAME).mkdir(parents=True, exist_ok=True)
    plan = {"name": NAME, "db_name": "cas_one", "version": "18.0", "edition": "community", "repo": "", "branch": "",
            "install_modules": False, "demo": False, "ports": {}, "auto_update": False, "auto_upgrade": False,
            "auto_pause": False, "delete_after_days": 0, "stage": "staging", "from_backup": BACKUP["file"],
            "moved": moved}  # fmt: skip
    with pytest.raises(Stop):
        operations._create(job, plan)
    assert (written.get(MARK) == "cas_one") is foreign


# ---------------------------------------------------------------- before the instance's code runs


def test_a_copy_is_switched_off_and_masked_before_its_own_code_runs(job: Job, monkeypatch: pytest.MonkeyPatch) -> None:
    _instance()
    events: list[str] = []
    monkeypatch.setattr(job, "run", lambda cmd, **k: events.append("sql" if "ir_mail_server" in cmd[-1] else "other"))
    monkeypatch.setattr(job, "run_unchecked", lambda cmd, **k: events.append("odoo neutralize") or 0)
    monkeypatch.setattr(masking, "apply", lambda *a, **k: events.append("mask"))
    backups.neutralize(job, NAME, "cas_one")
    assert events == ["sql", "mask", "odoo neutralize"]


def test_an_upgrade_copy_is_switched_off_and_masked_before_the_upgrade(
    job: Job, monkeypatch: pytest.MonkeyPatch
) -> None:
    _instance()
    events: list[str] = []
    monkeypatch.setattr(job, "run", lambda cmd, **k: events.append("sql" if "ir_mail_server" in cmd[-1] else "code"))
    monkeypatch.setattr(masking, "apply", lambda *a, quiet=False, **k: events.append("mask" if quiet else "report"))
    monkeypatch.setattr(upgrade_run.methods, "openupgrade", lambda *a, **k: events.append("code"))
    monkeypatch.setattr(upgrade_run.methods, "own_modules_upgrade", lambda *a, **k: events.append("code"))
    monkeypatch.setattr(upgrade_run.methods, "verify", lambda *a, **k: None)
    upgrade_run.migrate_copy(job, NAME, "cas_one", {"target": "19.0", "method": "openupgrade", "code": None})
    assert events[:2] == ["sql", "mask"] and "code" in events[2:]


# ---------------------------------------------------------------- the restore test


def test_the_restore_tests_instance_asks_for_productions_rights(job: Job, monkeypatch: pytest.MonkeyPatch) -> None:
    project = projects.create(repository="Acme/Cas", odoo_version="18.0", edition="community", origin="linked",
                              user="t")  # fmt: skip
    projects.change(project["id"], lambda p: {**p, "access": {**p["access"], "model": "project_roles"}})
    _instance(OTHER, "production", PROJECT=project["id"])
    plans: list[dict[str, Any]] = []
    monkeypatch.setattr(planning, "build", lambda **k: {"stage": k["stage"]})
    monkeypatch.setattr(operations, "create", lambda job, plan: plans.append(plan))
    restore_test.LIFE.create(job, OTHER, NAME, BACKUP)
    assert plans[0]["stage"] == "development" and plans[0]["rights_stage"] == "production"

    _instance(NAME, "development", PROJECT=project["id"], **{stages.RIGHTS_ENV: "production"})
    found = projects.get(project["id"]) or {}
    assert access.instance_stage(NAME, found) == "production"
    assert projects.stage_of_instance(NAME) == "development"  # its lifetime and the limits stay development's
    _instance(NAME, "development", PROJECT=project["id"])
    assert access.instance_stage(NAME, found) == "development"


# ---------------------------------------------------------------- who changes a stage


def _member(app: Any, project: dict[str, Any], level: str) -> tuple[Any, dict[str, str]]:
    from conftest import sign_in

    name = f"cas{time.time_ns() % 10**9}"
    accounts.create(name, "maintainer", "garnet-willow-cipher-71", email=f"{name}@example.com")
    projects.change(project["id"], lambda p: {**p, "access": {**p["access"], "model": "project_roles", "grants": [
        {"type": "user", "id": name, "level": level}]}})  # fmt: skip
    access.forget_restrictions()
    return sign_in(app, name, "garnet-willow-cipher-71")


def test_the_stage_needs_the_right_the_branchs_stage_needs(app: Any, admin: Any) -> None:
    project = projects.create(repository="Acme/Cas", odoo_version="18.0", edition="community", origin="linked",
                              user="t")  # fmt: skip
    _instance(NAME, "development", PROJECT=project["id"])
    client, headers = _member(app, project, "maintainer")
    url = f"/api/v1/instances/{NAME}"
    refused = client.patch(url, json={"stage": "staging"}, headers=headers)
    assert refused.status_code == 403 and refused.get_json()["code"] == "stage_not_allowed"
    assert store.read_env(NAME)["STAGE"] == "development"
    same = client.patch(url, json={"stage": "development", "auto_pause": True}, headers=headers)
    assert same.status_code == 200 and store.read_env(NAME)["AUTO_PAUSE"] == "true"
    a_client, a_headers = admin
    assert a_client.patch(url, json={"stage": "staging"}, headers=a_headers).status_code == 200


def test_a_new_instance_needs_the_right_in_the_stage_it_gets(app: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    project = projects.create(repository="Acme/Cas", odoo_version="18.0", edition="community", origin="linked",
                              user="t")  # fmt: skip
    projects.record_branch(project["id"], "dev", stage="development")
    client, headers = _member(app, project, "developer")
    monkeypatch.setattr(jobs, "start", lambda *a, **k: pytest.fail("nothing is created"))
    answer = client.post("/api/v1/instances", headers=headers, json={
        "repo": "https://github.com/Acme/Cas", "branch": "dev", "version": "18.0", "edition": "community",
        "stage": "production"})  # fmt: skip
    assert answer.status_code == 403, answer.get_json()


# ---------------------------------------------------------------- the code of a fork


def test_the_code_of_a_fork_is_read_without_the_panels_access(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    rules = [("credential.helper", "!f() { echo username=x; echo password=given; }; f"),
             ("url.git@github.com:Acme/Cas.insteadOf", "https://github.com/Acme/Cas")]  # fmt: skip
    monkeypatch.setenv("GIT_CONFIG_COUNT", str(len(rules)))
    for i, (key, value) in enumerate(rules):
        monkeypatch.setenv(f"GIT_CONFIG_KEY_{i}", key)
        monkeypatch.setenv(f"GIT_CONFIG_VALUE_{i}", value)
    monkeypatch.setenv("GIT_TERMINAL_PROMPT", "0")
    monkeypatch.setenv("GIT_SSH_COMMAND", "echo ssh-was-used >&2; false")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)

    def asked(command: list[str], text: str = "") -> str:
        done = subprocess.run(command, input=text, capture_output=True, text=True, cwd=tmp_path)
        return done.stdout + done.stderr

    question = "protocol=https\nhost=github.com\npath=Acme/Cas\n\n"
    fill = ["git", "credential", "fill"]
    assert "password=given" in asked(fill, question)
    assert "password=" not in asked(gitrepo.without_access(fill), question)
    where = ["git", "remote", "get-url", "origin"]
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(
        ["git", "-C", str(tmp_path), "config", "remote.origin.url", "https://github.com/Acme/Cas"], check=True
    )
    assert asked(where).startswith("git@github.com:")
    assert asked(gitrepo.without_access(where)).strip() == "https://github.com/Acme/Cas"
    over_ssh = submodule_guard.command(True, "ls-remote", "git@example.com:a/b")
    assert "ssh-was-used" not in asked(over_ssh) and "not allowed" in asked(over_ssh)


def test_an_instance_of_a_fork_keeps_reading_without_the_panels_access() -> None:
    _instance(NAME)
    _instance(OTHER, **{gitrepo.PUBLIC_ENV: "true"})
    fetch = ("fetch", "origin")
    assert gitrepo.git(store.addons_dir(NAME), *fetch)[0] == "git"
    assert gitrepo.git(store.addons_dir(OTHER), *fetch)[0] == "env"
    assert gitrepo.git(store.addons_dir(OTHER), "rev-parse", "HEAD")[0] == "git"
    assert not gitrepo.public_only(store.addons_dir(OTHER) / ".sudoo-products" / "one")
    for part in ("addons.next", "addons.next/sub/module", "addons/sub"):  # a later update's folders too
        assert gitrepo.public_only(store.folder(OTHER) / part) and not gitrepo.public_only(store.folder(NAME) / part)
    ran: list[list[str]] = []

    class Runs:
        def run(self, cmd: list[str], **_: Any) -> None:
            ran.append(cmd)

    submodule_guard.clone(Runs(), "https://github.com/a/b", "main", store.addons_dir(NAME) / "x", public=True)
    submodule_guard.clone(Runs(), "https://github.com/a/b", "main", store.addons_dir(NAME) / "x")
    assert [cmd[0] for cmd in ran] == ["env", "git"]

    code = store.folder(OTHER) / "addons.next"  # an update that brings a submodule
    subprocess.run(["git", "init", "-q", str(code)], check=True)
    (code / ".gitmodules").write_text('[submodule "x"]\n\tpath = x\n\turl = https://github.com/a/x\n')
    subprocess.run(["git", "-C", str(code), "update-index", "--add", "--cacheinfo", f"160000,{'a' * 40},x"], check=True)
    ran.clear()
    submodule_guard.update(Runs(), code)
    assert ran and all(cmd[0] == "env" for cmd in ran)


def _no_ssh(args: list[str]) -> bool:
    return [arg for arg in args if arg.startswith("protocol.ssh.allow=")][-1:] == ["protocol.ssh.allow=never"]


def test_the_repository_of_a_fork_made_for_a_preview_is_read_without_the_panels_access(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fork, own, private = (f"https://github.com/{name}" for name in ("Stranger/Cas", "Acme/Cas", "Acme/Private"))
    for repository in ("Stranger/Cas", "Acme/Cas"):
        projects.create(repository=repository, odoo_version="18.0", edition="community", origin="adopted", user="x")
    fork_project = projects.by_repository("Stranger/Cas") or {}
    projects.change(fork_project["id"], lambda p: {**p, "made_for_fork": True})
    with_access = mirror.folder(private)  # a private repository's copy, read with the panel's access
    with_access.mkdir(parents=True)
    (with_access / "HEAD").write_text("ref: refs/heads/main\n")
    (with_access / mirror.STAMP).touch()
    ran: list[tuple[list[str], dict[str, str]]] = []

    def run(args: list[str], **more: Any) -> subprocess.CompletedProcess[str]:
        ran.append((args, more.get("env") or {}))
        return subprocess.CompletedProcess(args, 1, "", "fatal: could not read Username")

    monkeypatch.setattr(mirror.subprocess, "run", run)

    def without_access() -> bool:
        assert ran
        found = {_no_ssh(args) and "GIT_CONFIG_COUNT" in env for args, env in ran}
        ran.clear()
        assert len(found) == 1, "some commands with the access, some without"
        return found.pop()

    def read(address: str, public: bool | None = None) -> bool:
        with pytest.raises(mirror.GitError):
            mirror.refresh(address, force=True, public=public)
        return without_access()

    try:
        assert read(fork) and not read(own)
        assert mirror.folder(fork).parent != mirror.folder(own).parent
        assert mirror.refresh(private) == with_access and not ran  # fresh: nothing is fetched
        assert read(private, public=True)  # a submodule of the fork: never from the copy read with access
        mirror.run_git(gitrepo.git(mirror.folder(fork), "fetch", "origin"), lazy=True)  # what a merge needs, later
        assert without_access()
        mirror.run_git(["git", *submodule_guard.PROTOCOLS, "-C", str(mirror.folder(fork)), "fetch", "origin"])
        assert without_access()
        live.change({"project_pr_previews_forks_access": True})
        assert not read(fork)
    finally:
        live.change({"project_pr_previews_forks_access": False})
        shutil.rmtree(with_access)
        for repository in ("Stranger/Cas", "Acme/Cas"):
            projects.remove((projects.by_repository(repository) or {})["id"])


def test_the_modules_of_a_forks_submodules_are_read_without_the_panels_access(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from sudoo.repos import modules

    code = tmp_path / "fork"
    git = ["git", "-C", str(code), "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run(["git", "init", "-q", "-b", "main", str(code)], check=True)
    (code / ".gitmodules").write_text('[submodule "x"]\n\tpath = x\n\turl = https://github.com/Acme/Private\n')
    subprocess.run([*git, "add", ".gitmodules"], check=True)
    subprocess.run([*git, "update-index", "--add", "--cacheinfo", f"160000,{'a' * 40},x"], check=True)
    subprocess.run([*git, "commit", "-qm", "one"], check=True)
    asked: list[tuple[str, Any]] = []
    real = mirror.refresh

    def refresh(address: str, force: bool = False, public: bool | None = None) -> Path:
        asked.append((address, public))
        if address.endswith("Private"):
            raise mirror.GitError("not public")
        return real(str(code), force)

    monkeypatch.setattr(mirror, "refresh", refresh)
    made = projects.create(
        repository="Stranger/Mods", odoo_version="18.0", edition="community", origin="adopted", user="x"
    )
    try:
        modules.of_branch("https://github.com/Stranger/Mods", "main")
        assert asked[-1] == ("https://github.com/Acme/Private", None)  # a project of people: as ever
        projects.change(made["id"], lambda p: {**p, "made_for_fork": True})
        found = modules.of_branch("https://github.com/Stranger/Mods", "main")  # the same commit: not the earlier answer
        assert asked[-1] == ("https://github.com/Acme/Private", True) and found["problems"]
    finally:
        projects.remove(made["id"])
        shutil.rmtree(mirror.folder(str(code)), ignore_errors=True)


# ---------------------------------------------------------------- what the page of an unfinished copy says


def test_the_page_says_that_a_copy_is_not_finished_and_what_finishes_it(
    admin: Any, copying: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _ = admin

    def shown() -> Any:
        return client.get(f"/api/v1/instances/{NAME}").get_json()["data"]["unfinished_copy"]

    _instance(NAME, stage="production")
    assert shown() is None
    integrity.begin_copy(NAME, "cas_one")
    assert shown() == {"can_rebuild": False, "last_state_at": None}  # production too: only a restore finishes it
    monkeypatch.setattr(staging, "rebuild_refusal", lambda name: None)
    assert shown()["can_rebuild"] is True
    integrity.copy_is_safe(NAME, ["cas_one"])  # what a restore and a rebuild end with
    assert shown() is None
    store.update_env(
        NAME, **{MARK: IMPORTED}
    )  # an import that was cut off is said in its own words (import_unfinished)
    assert shown() is None
