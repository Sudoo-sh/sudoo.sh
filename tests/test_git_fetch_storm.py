"""The panel's copies of repositories (repos/mirror.py, repos/modules.py) against a git server that does not support
partial clone filters (uploadpack.allowFilter=false, or plain "dumb" HTTP): git must never fall into fetching the
missing files one by one (one `git fetch` per object, which once took the panel from 175 MB to over 3 GB in 30
seconds), and the panel runs at most GIT_MAX_PARALLEL git processes at once."""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from sudoo.config import settings
from sudoo.repos import mirror

MODULES = 12
ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
       "GIT_COMMITTER_EMAIL": "t@t"}  # fmt: skip


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, env=ENV, capture_output=True, text=True).stdout


def _commit(work: Path, start: int, count: int, message: str) -> None:
    for number in range(start, start + count):
        module = work / "addons" / f"acme_{number}"
        module.mkdir(parents=True, exist_ok=True)
        (module / "__manifest__.py").write_text(f"{{'name': 'Acme {number}', 'version': '18.0.1.0.{number}'}}\n")
    _git(work, "add", "-A")
    _git(work, "commit", "-q", "-m", message)


@pytest.fixture
def server(tmp_path: Path) -> Iterator[tuple[Path, Path]]:
    """(work tree, bare server) with MODULES modules; the server allows partial clones until a test says otherwise."""
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    _commit(work, 0, MODULES, "modules")
    bare = tmp_path / "server.git"
    _git(tmp_path, "clone", "-q", "--bare", str(work), str(bare))
    _git(bare, "config", "uploadpack.allowFilter", "true")
    _git(bare, "config", "uploadpack.allowAnySHA1InWant", "true")
    _git(work, "remote", "add", "origin", str(bare))
    mirror.forget_filters()
    yield work, bare
    mirror.forget_filters()
    shutil.rmtree(mirror.folder(f"file://{bare}"), ignore_errors=True)


def _fetches(trace: Path) -> int:
    """How many `git fetch` processes ran (each one writes this line to GIT_TRACE when it starts)."""
    if not trace.exists():
        return 0
    return sum("trace: built-in: git fetch" in line for line in trace.read_text().splitlines())


def _config(path: Path, key: str) -> str:
    done = subprocess.run(["git", "-C", str(path), "config", "--get", key], capture_output=True, text=True)
    return done.stdout.strip()


def test_a_server_without_filters_gets_a_complete_copy(server: tuple[Path, Path]) -> None:
    _, bare = server
    _git(bare, "config", "uploadpack.allowFilter", "false")
    path = mirror.refresh(f"file://{bare}")
    assert _config(path, "remote.origin.promisor") == ""  # a normal copy: git never fetches anything lazily
    assert _config(path, "remote.origin.partialclonefilter") == ""
    sha = _git(path, "rev-parse", "refs/heads/main").strip()
    assert len(mirror.manifests(path, sha)) == MODULES


def test_a_server_with_filters_keeps_the_light_copy(server: tuple[Path, Path]) -> None:
    _, bare = server
    path = mirror.refresh(f"file://{bare}")
    assert _config(path, "remote.origin.promisor") == "true"


def test_reading_the_manifests_fetches_them_in_one_go(
    server: tuple[Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, bare = server
    path = mirror.refresh(f"file://{bare}")
    sha = _git(path, "rev-parse", "refs/heads/main").strip()
    trace = tmp_path / "trace.txt"
    monkeypatch.setenv("GIT_TRACE", str(trace))
    found = mirror.manifests(path, sha)
    assert len(found) == MODULES and found["acme_3"]["version"] == "18.0.1.0.3"
    assert _fetches(trace) <= 1  # one batched request, never one per manifest


def test_a_partial_copy_whose_server_dropped_filters_is_made_whole_without_a_fetch_storm(
    server: tuple[Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    work, bare = server
    address = f"file://{bare}"
    path = mirror.refresh(address)  # a light copy, made while the server allowed filters
    assert _config(path, "remote.origin.promisor") == "true"
    _git(bare, "config", "uploadpack.allowFilter", "false")  # the server changed (or the copy moved hosts)
    _commit(work, MODULES, 5, "more modules")
    _git(work, "push", "-q", "origin", "main")
    mirror.forget_filters()
    trace = tmp_path / "trace.txt"
    monkeypatch.setenv("GIT_TRACE", str(trace))
    path = mirror.refresh(address, force=True)
    sha = _git(path, "rev-parse", "refs/heads/main").strip()
    found = mirror.manifests(path, sha)
    assert len(found) == MODULES + 5
    assert _config(path, "remote.origin.promisor") == ""
    assert _fetches(trace) <= 3, trace.read_text()[-2000:]


def test_git_never_fetches_missing_objects_lazily(server: tuple[Path, Path]) -> None:
    _, bare = server
    path = mirror.refresh(f"file://{bare}")
    blob = _git(path, "rev-parse", "refs/heads/main:addons/acme_1/__manifest__.py").strip()
    done = mirror.run_git(["git", "-C", str(path), "cat-file", "-p", blob], timeout=30)
    assert done.returncode != 0  # missing here, and not fetched behind the panel's back


def test_git_processes_are_bounded_by_git_max_parallel(monkeypatch: pytest.MonkeyPatch) -> None:
    assert settings.git_max_parallel == 4
    monkeypatch.setattr(settings, "git_max_parallel", 2)
    running = 0
    highest = 0
    lock = threading.Lock()

    def slow(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        nonlocal running, highest
        with lock:
            running += 1
            highest = max(highest, running)
        time.sleep(0.05)
        with lock:
            running -= 1
        return subprocess.CompletedProcess(args[0], 0, "", "")

    monkeypatch.setattr(mirror.subprocess, "run", slow)
    threads = [threading.Thread(target=mirror.run_git, args=(["git", "--version"],)) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert highest == 2


# ---------------------------------------------------------------- nothing git could read as an option or a command


@pytest.mark.parametrize(
    "address",
    [
        "--upload-pack=touch /tmp/pwned",
        "-uhttps://github.com/acme/shop",
        "--config=core.sshCommand=touch /tmp/pwned",
        "ext::sh -c touch% /tmp/pwned",
        "fd::17",
        "https://github.com/acme/shop --upload-pack=x",
        "https://github.com/acme/shop\n--upload-pack=x",
        "git@github.com:-oProxyCommand=x",
        "relative/path",
        "",
    ],
)
def test_an_address_git_could_read_as_an_option_or_a_command_is_refused(
    address: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran: list[list[str]] = []
    monkeypatch.setattr(mirror.subprocess, "run", lambda args, **kw: ran.append(args))
    with pytest.raises(mirror.GitError):
        mirror.refresh(address)
    with pytest.raises(mirror.GitError):
        mirror.server_filters(address)
    from sudoo.repos import preflight

    assert preflight.check(address, "main")[0]["code"] == "access"
    assert ran == []  # git never ran


@pytest.mark.parametrize("address", ["https://github.com/acme/shop", "ssh://git@github.com/acme/shop.git",
                                     "git@github.com:acme/shop.git", "file:///srv/git/shop.git", "/srv/git/shop.git",
                                     "https://x-access-token:abc@github.com/acme/shop"])  # fmt: skip
def test_the_addresses_the_panel_uses_are_accepted(address: str) -> None:
    assert mirror.safe_address(address) == address


@pytest.mark.parametrize("ref", ["-main", "--upload-pack=x", "--output=/tmp/x", "main..dev", "a b", ""])
def test_a_ref_git_could_read_as_an_option_is_refused(ref: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo.repos import modules, preflight

    ran: list[list[str]] = []
    monkeypatch.setattr(mirror.subprocess, "run", lambda args, **kw: ran.append(args))
    with pytest.raises(mirror.GitError):
        mirror.safe_ref(ref)
    assert preflight.check("https://github.com/acme/shop", ref)[0]["code"] == "access"
    assert preflight._fetchable("https://github.com/acme/shop", ref) is False
    with pytest.raises(mirror.GitError):
        modules._commit_id(ref)
    assert ran == []


def test_the_refs_the_panel_uses_are_accepted() -> None:
    for ref in ("main", "feature/x-1", "18.0", "release_2026.12", "a" * 40):
        assert mirror.safe_ref(ref) == ref


def test_only_git_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[list[str]] = []
    monkeypatch.setattr(mirror.subprocess, "run", lambda args, **kw: ran.append(args))
    with pytest.raises(mirror.GitError):
        mirror.run_git(["sh", "-c", "touch /tmp/pwned"])
    assert ran == []
