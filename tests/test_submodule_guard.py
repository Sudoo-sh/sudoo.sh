"""A customer repository's submodules may only be fetched over https or ssh, from public hosts."""

from __future__ import annotations

import ipaddress
import subprocess
from pathlib import Path

import pytest

from sudoo.core.jobs import JobError
from sudoo.repos import submodule_guard as guard

ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


def _git(folder: Path, *args: str) -> None:
    import os

    subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True, env={**os.environ, **ENV})


class FakeJob:
    def __init__(self) -> None:
        self.commands: list[list[str]] = []

    def run(self, cmd: list[str], timeout: float | None = None) -> None:
        import os

        self.commands.append(cmd)
        subprocess.run(cmd, check=True, capture_output=True, env={**os.environ, **ENV})


def _public(monkeypatch: pytest.MonkeyPatch, mapping: dict[str, str]) -> None:
    def resolve(host: str):
        if host not in mapping:
            raise JobError("not found")
        return [ipaddress.ip_address(mapping[host])]

    monkeypatch.setattr(guard, "resolve", resolve)


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc",
        "/srv/secret/repo",
        "ext::sh -c id",
        "git://github.com/a/b",
        "http://github.com/a/b.git",
        "ftp://github.com/a/b",
        "-oProxyCommand=id",
        "https:///nohost",
    ],
)
def test_other_ways_of_fetching_are_refused(url: str) -> None:
    with pytest.raises(JobError):
        guard.host_of(url)


@pytest.mark.parametrize(
    ("url", "host"),
    [
        ("https://github.com/a/b.git", "github.com"),
        ("git@github.com:a/b.git", "github.com"),
        ("ssh://git@git.example.com/a/b", "git.example.com"),
        ("../sibling.git", None),
    ],
)
def test_https_ssh_and_relative_addresses_are_understood(url: str, host: str | None) -> None:
    assert guard.host_of(url) == host


@pytest.mark.parametrize(
    "address", ["127.0.0.1", "10.0.0.5", "169.254.169.254", "192.168.1.9", "::1", "::ffff:10.0.0.1"]
)
def test_private_hosts_are_refused(monkeypatch: pytest.MonkeyPatch, address: str) -> None:
    _public(monkeypatch, {"internal.example": address})
    with pytest.raises(JobError, match="private or local"):
        guard.check_address("https://internal.example/a/b.git")
    with pytest.raises(JobError, match="private or local"):
        guard.check_address("git@internal.example:a/b.git")


def test_a_host_with_one_private_answer_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        guard, "resolve", lambda host: [ipaddress.ip_address("8.8.8.8"), ipaddress.ip_address("10.0.0.1")]
    )
    with pytest.raises(JobError):
        guard.check_address("https://mixed.example/x")


def test_a_public_host_and_a_relative_address_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    _public(monkeypatch, {"github.com": "140.82.121.4"})
    guard.check_address("https://github.com/a/b.git")
    guard.check_address("../b.git")


def test_unknown_host_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    _public(monkeypatch, {})
    with pytest.raises(JobError):
        guard.check_address("https://nowhere.example/a")


def _repo_with_submodule(tmp_path: Path, url: str) -> Path:
    parent = tmp_path / "parent"
    parent.mkdir()
    _git(parent, "init", "-q", "-b", "main")
    (parent / ".gitmodules").write_text(f'[submodule "x"]\n\tpath = addons_x\n\turl = {url}\n')
    (parent / "a.txt").write_text("a")
    _git(parent, "add", ".")
    _git(parent, "commit", "-qm", "c")
    return parent


def test_a_submodule_with_a_local_path_is_not_fetched(tmp_path: Path) -> None:
    secret = tmp_path / "secret"
    secret.mkdir()
    _git(secret, "init", "-q")
    (secret / "private.txt").write_text("SECRET")
    _git(secret, "add", ".")
    _git(secret, "commit", "-qm", "s")
    parent = _repo_with_submodule(tmp_path, str(secret))
    job = FakeJob()
    target = tmp_path / "out"
    with pytest.raises(JobError):
        # the parent itself is a local path here, so the protocol limit has to be relaxed for this one call
        original = guard.PROTOCOLS
        guard.PROTOCOLS = ("-c", "protocol.file.allow=always", *original)
        try:
            guard.clone(job, str(parent), "main", target)
        finally:
            guard.PROTOCOLS = original
    assert (target / "a.txt").exists()
    assert not (target / "addons_x" / "private.txt").exists()
    assert not any("submodule" in command for command in job.commands)


def test_git_itself_refuses_the_file_transport_with_the_limit(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    _git(source, "init", "-q", "-b", "main")
    (source / "f").write_text("f")
    _git(source, "add", ".")
    _git(source, "commit", "-qm", "c")
    done = subprocess.run(
        ["git", *guard.PROTOCOLS, "clone", "--", str(source), str(tmp_path / "copy")], capture_output=True, text=True
    )
    assert done.returncode != 0
    assert "not allowed" in done.stderr


def test_a_public_submodule_is_checked_then_fetched_with_the_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    parent = tmp_path / "top"
    parent.mkdir()
    _git(parent, "init", "-q", "-b", "main")
    (parent / ".gitmodules").write_text('[submodule "m"]\n\tpath = mid\n\turl = https://github.com/a/mid.git\n')
    _git(parent, "add", ".gitmodules")
    _git(parent, "commit", "-qm", "t")
    _public(monkeypatch, {"github.com": "140.82.121.4"})
    checked: list[str] = []
    real = guard.check_address
    monkeypatch.setattr(guard, "check_address", lambda url, path=None: (checked.append(url), real(url, path))[1])
    # no network: record what would run instead of running the submodule updates
    job = FakeJob()
    _git(parent, "update-index", "--add", "--cacheinfo", f"160000,{'1' * 40},mid")
    monkeypatch.setattr(job, "run", lambda cmd, timeout=None: job.commands.append(cmd))
    guard.fetch_submodules(job, parent)
    assert checked == ["https://github.com/a/mid.git"]
    assert [command[9:] for command in job.commands] == [
        ["submodule", "init", "--", "mid"],
        ["submodule", "sync", "--", "mid"],
        ["submodule", "update", "--init", "--", "mid"],
    ]
    assert all(command[3:9] == list(guard.PROTOCOLS) for command in job.commands)
