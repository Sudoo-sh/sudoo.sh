"""The project of a fork, made for a preview (projects.read_as_public), is read without the panel's access to
repositories: the check before a build, the branch lists, the commits and the comparisons. git and GitHub never run: their
commands are recorded."""

from __future__ import annotations

import ipaddress
import shutil
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from sudoo import projects
from sudoo.config import live, settings
from sudoo.core.jobs import Job
from sudoo.frameworks.frappe import code, images
from sudoo.instances import store
from sudoo.projects import branches, compare, previews
from sudoo.repos import access_check, github, github_app, guarded_git, mirror, preflight, readings, submodule_guard
from sudoo.triggers import polling
from sudoo.upgrades import precheck

FORK, OWN, PRIVATE = (f"https://github.com/{name}" for name in ("Stranger/Fpr", "Acme/Fpr", "Acme/Fpr-lib"))
HEAD = "a" * 40
NETWORK = {"clone", "fetch", "ls-remote"}
Ran = list[tuple[list[str], dict[str, str]]]


def _project(repository: str, **more: Any) -> dict[str, Any]:
    made = projects.create(repository=repository, odoo_version="18.0", edition="community", origin="adopted", user="x")
    return projects.change(made["id"], lambda p: {**p, **more}) or {}


@pytest.fixture(autouse=True)
def two_projects() -> Iterator[None]:
    _project("Stranger/Fpr", made_for_fork=True)
    _project("Acme/Fpr")
    readings.forget()
    access_check.forget()
    yield
    for project in projects.all_projects():
        projects.remove(project["id"])
    access_check.forget()
    live.change(dict.fromkeys(live.overrides()))


@pytest.fixture
def ran(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Ran:
    """The git commands that ask a repository, with their environment. Each has one branch and one submodule."""
    found: Ran = []

    def run(args: list[str], **more: Any) -> subprocess.CompletedProcess[str]:
        out = ""
        if NETWORK & set(args):
            found.append((args, more.get("env") or {}))
            out = f"{HEAD}\trefs/heads/main\n"
        elif "config" in args:
            out = f"submodule.lib.path\nlib\0submodule.lib.url\n{PRIVATE}\0"
        elif "ls-tree" in args:
            out = f"160000 commit {'b' * 40}\tlib\n"
        return subprocess.CompletedProcess(args, 0, out, "")

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(mirror, "refresh", lambda address: tmp_path)
    monkeypatch.setattr(submodule_guard, "check_from", lambda *a: None)
    monkeypatch.setattr(submodule_guard, "check_scope", lambda *a: None)
    return found


def _with_access(ran: Ran) -> list[bool]:
    """For each command: whether it could use the panel's access."""
    found = []
    for args, env in ran:
        ssh = [arg for arg in args if arg.startswith("protocol.ssh.allow=")][-1:]
        found.append(not (ssh == ["protocol.ssh.allow=never"] and env.get("GIT_CONFIG_VALUE_0") == ""))
    ran.clear()
    return found


def test_the_check_before_a_build(ran: Ran) -> None:
    live.change({"build_preflight_pinned": True})
    assert access_check.check(FORK, "main", refresh=True)["ok"]
    assert _with_access(ran) == [False] * 3  # the repository, its submodule and the submodule's version
    assert access_check.check(OWN, "main", refresh=True)["ok"]
    assert _with_access(ran) == [True] * 3
    live.change({"project_pr_previews_forks_access": True})
    access_check.check(FORK, "main", refresh=True)
    assert _with_access(ran) == [True] * 3


def test_a_fork_with_a_deploy_key_is_read_with_it_and_its_submodules_without(
    ran: Ran, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(github, "has_key", lambda rid: rid == "stranger/fpr")
    preflight.check(FORK, "main", readable_submodules=True)
    assert _with_access(ran) == [True, False]


def test_a_submodule_that_is_not_public_says_what_to_do(ran: Ran, monkeypatch: pytest.MonkeyPatch) -> None:
    real = preflight._git
    monkeypatch.setattr(
        preflight, "_git", lambda args, cwd=None: (False, "", "not found") if PRIVATE in args else real(args, cwd)
    )
    (found,) = preflight.check(FORK, "main", readable_submodules=True)
    assert (
        found["code"] == "submodule_access" and "Settings" in found["hint"] and found["fix"]["url"][:9] == "/settings"
    )


def test_instances_from_before_update_as_they_did(ran: Ran, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(polling, "origin_url", lambda addons: FORK)
    monkeypatch.setattr(polling, "head", lambda addons: "c" * 40)
    monkeypatch.setattr(polling, "capture", lambda args: HEAD)
    live.change({"build_preflight": True})
    name = "fpr-earlier"
    store.folder(name).mkdir(parents=True, exist_ok=True)
    (store.folder(name) / "docker-compose.yml").touch()
    try:
        for repository, asked in (("Stranger/Fpr", False), ("Acme/Fpr", True)):
            project = projects.by_repository(repository) or {}
            store.write_env(name, {"PROJECT": project["id"], "GIT_BRANCH": "main"})
            assert preflight.project_check(name) == []
            assert bool(_with_access(ran)) is asked
        project = projects.by_repository("Stranger/Fpr") or {}
        for public in ("true", ""):  # new commits: a preview reads as anyone, one from before as it did
            env = {"PROJECT": project["id"], "GIT_BRANCH": "main", "AUTO_UPDATE": "true", "PUBLIC_CODE": public}
            store.write_env(name, env)
            readings.forget()
            assert polling.Polling.has_new_commits(name)
            assert _with_access(ran[:1]) == [not public]
            ran.clear()
    finally:
        shutil.rmtree(store.folder(name))


def test_the_branch_lists(ran: Ran, monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []
    monkeypatch.setattr(github_app, "installation_for", lambda owner: 7)
    monkeypatch.setattr(github_app, "sync_if_stale", lambda: None)
    monkeypatch.setattr(github_app, "branches", lambda name: asked.append(name) or (["main"], "main"))
    assert github.heads(FORK, submodule_guard.PROTOCOLS)[0] == {"main": HEAD}
    assert github.branches(FORK)[0] == ["main"]
    assert github.access_report(FORK)[0]["via"] == "public"
    assert not any(_with_access(ran)) and asked == []
    assert github.reading_of("stranger/fpr") is None  # it tells nothing about the panel's access
    github.heads(OWN)
    github.branches(OWN)
    assert all(_with_access(ran)) and asked == ["Acme/Fpr"]


def test_a_fork_that_is_not_public_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(github_app, "explain", lambda name: pytest.fail("the app is not asked"))
    refused = subprocess.CompletedProcess([], 128, "", "fatal: could not read Username")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: refused)
    _, _, error = github.heads(FORK)
    assert error and "Stranger/Fpr" in error and "Settings" in error


def test_commits_and_comparisons_do_not_ask_the_app(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []
    monkeypatch.setattr(github_app, "connected", lambda: True)
    monkeypatch.setattr(github_app, "token_for", lambda owner: asked.append(owner))
    for repository in ("Stranger/Fpr", "Acme/Fpr"):
        project = projects.by_repository(repository) or {}
        assert branches._github_commit(project, HEAD) is None
        with pytest.raises(compare.CompareError):
            compare._from_github(project, HEAD, HEAD)
    assert asked == ["Acme", "Acme"]


def test_the_check_before_an_upgrade(monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[list[str]] = []
    monkeypatch.setattr(precheck, "succeeds", lambda args, timeout: bool(ran.append(args)))
    precheck._branch_modules(FORK, "18.0")
    precheck._branch_modules(OWN, "18.0")
    assert [args[0] for args in ran] == ["env", "git"] and "protocol.ssh.allow=never" in ran[0]


def test_projects_that_earlier_previews_made_are_recognised_when_it_is_sure() -> None:
    now = round(time.time())
    quiet = {"seen": [], "options": {"auto_development": False}, "created_by": "system", "created_at": now}

    def preview(repository: str, at: float, **more: Any) -> dict[str, Any]:
        return {"repository": repository, "fork": True, "existing": False, "opened_at": at, **more}

    sure = _project("Sure/Fpr", **quiet)["id"]
    unsure = [
        _project("Gone/Fpr", **quiet)["id"],  # no preview of it is left
        _project("Later/Fpr", **quiet)["id"],  # there before the preview
        _project("Person/Fpr", **{**quiet, "created_by": "admin"})["id"],
        _project("Works/Fpr", **{**quiet, "options": {}})["id"],  # it makes instances by itself
        _project("Inside/Fpr", **quiet)["id"],  # not of a fork
    ]
    _project("Acme/Parent", previews={
        "1": preview("Sure/Fpr", now + 1.5), "2": preview("Later/Fpr", now + 9000), "3": preview("Person/Fpr", now + 1),
        "4": preview("Works/Fpr", now + 1), "5": preview("Inside/Fpr", now + 1, fork=False),
    })  # fmt: skip
    assert previews.mark_earlier() == [sure] and previews.mark_earlier() == []
    assert projects.read_as_public(projects.get(sure) or {})
    assert not any(projects.read_as_public(projects.get(each) or {}) for each in unsure)
    live.change({"project_fork_repositories": "gone/fpr, Other/Fpr.git"})  # what an administrator does for the others
    assert projects.read_as_public(projects.get(unsure[0]) or {})
    assert not projects.read_as_public(projects.get(unsure[1]) or {})
    live.change({"project_pr_previews_forks_access": True})
    assert not projects.read_as_public(projects.get(sure) or {})
    with pytest.raises(ValueError, match="Owner/Repo"):
        live.change({"project_fork_repositories": "not a repository"})


@pytest.mark.parametrize("named", [True, False])
def test_a_named_repository_without_a_project_and_its_submodules(ran: Ran, named: bool) -> None:
    live.change({"project_fork_repositories": "gone/fpr" if named else "", "build_preflight_pinned": True})
    address = "https://github.com/Gone/Fpr"
    assert access_check.check(address, "main", refresh=True)["ok"]
    assert _with_access(ran) == [not named] * 3
    assert github.access_report(address)[0]["ok"]
    assert _with_access(ran) == [not named] * 3  # the repository, its list of submodules and the submodule


def test_the_download_of_an_app(ran: Ran, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(guarded_git, "_addresses", lambda host, port: [ipaddress.ip_address("140.82.121.3")])
    job = Job("t", "t", "t", "t")
    built: list[list[str]] = []
    monkeypatch.setattr(job, "run_unchecked", lambda command, **_: built.append(command) or 0)
    for address, access in ((FORK, False), (OWN, True)):
        code._listed(address, 40, settings, "--tags", "--", address)
        images.fetch_commit(job, address, HEAD, tmp_path, settings)
        command = built.pop()
        ssh = [arg for arg in command if arg.startswith("protocol.ssh.allow=")][-1]
        assert (ssh == "protocol.ssh.allow=always") is access
        assert ("GIT_CONFIG_VALUE_0=" in command) is not access
        listed = ran.pop()[0]
        assert [arg for arg in listed if arg.startswith("protocol.ssh.allow=")][-1] == ssh
        assert ("GIT_CONFIG_VALUE_0=" in listed) is not access
