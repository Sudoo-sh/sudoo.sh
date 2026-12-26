"""How an instance's submodules are brought up to date (repos/submodule_guard.py): with real git, through every level,
the address is checked however it is written, and going back never depends on what may be fetched today."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest

from sudoo import projects
from sudoo.core.jobs import JobError
from sudoo.projects import submodule_projects
from sudoo.repos import github
from sudoo.repos import submodule_guard as guard

WHO = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


class Job:
    """Runs git for real, with the addresses of github.com led to folders."""

    def __init__(self, hosted: Path) -> None:
        self.env = {**os.environ, **WHO, "GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": f"url.{hosted}/.insteadOf",
                    "GIT_CONFIG_VALUE_0": "https://github.com/", "GIT_CONFIG_KEY_1": "protocol.file.allow",
                    "GIT_CONFIG_VALUE_1": "always"}  # fmt: skip
        self.commands: list[list[str]] = []

    def run(self, cmd: list[str], timeout: float | None = None) -> None:
        self.commands.append(cmd)
        done = subprocess.run(cmd, capture_output=True, text=True, env=self.env)
        if done.returncode:
            raise JobError(done.stderr)


@pytest.fixture
def ids() -> Iterator[tuple[str, str]]:
    made = [
        projects.create(repository=repository, odoo_version="18.0", edition="community", origin="linked", user="t")
        for repository in ("Acme/Mine", "Acme/Theirs")
    ]
    yield str(made[0]["id"]), str(made[1]["id"])
    for project in made:
        projects.remove(project["id"])


@pytest.fixture
def hosted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(guard, "PROTOCOLS", ("-c", "protocol.file.allow=always"))
    monkeypatch.setattr(guard, "check_address", lambda url, path=None: None)  # no name is looked up here
    return tmp_path / "hosted"


def _git(folder: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(folder), "-c", "protocol.file.allow=always", *args], check=True,
                          capture_output=True, text=True, env={**os.environ, **WHO})  # fmt: skip
    return done.stdout.strip()


def _repository(hosted: Path, name: str, subs: dict[str, tuple[str, str, Path]] | None = None) -> Path:
    """A repository `name` ("acme/x"), whose submodules are {name: (path, address in .gitmodules, where it is)}."""
    folder = hosted / f"{name}.git"
    folder.mkdir(parents=True)
    _git(folder, "init", "-q", "-b", "main")
    (folder / "file.txt").write_text(name)
    text = ""
    for sub, (path, address, where) in (subs or {}).items():
        text += f'[submodule "{sub}"]\n\tpath = {path}\n\turl = {address}\n'
        _git(folder, "update-index", "--add", "--cacheinfo", f"160000,{_git(where, 'rev-parse', 'HEAD')},{path}")
    if text:
        (folder / ".gitmodules").write_text(text)
        _git(folder, "add", ".gitmodules")
    _git(folder, "add", "file.txt")
    _git(folder, "commit", "-qm", "c")
    return folder


def _instance(tmp_path: Path, job: Job, repository: str = "acme/mine") -> Path:
    target = tmp_path / "addons"
    job.run(["git", "clone", "-q", "-b", "main", f"https://github.com/{repository}.git", str(target)])
    job.commands.clear()
    return target


@pytest.mark.parametrize(
    "address",
    [
        "https://github.com/acme/theirs.git",
        "../theirs.git",
        "./../theirs",
        "../../acme/theirs.git",
        "https://GitHub.com/Acme/Theirs",
        "https://github.com/acme//theirs.git",
        "https://github.com/acme/./theirs.git/",
        "https://github.com/%61cme/theirs",
        "https://github.com:443/acme/theirs.git",
        "https://someone@github.com/acme/theirs.git",
        "https://www.github.com/acme/theirs",
        "ssh://git@github.com/acme/theirs.git",
        "ssh://git@ssh.github.com:443/acme/theirs.git",
        "github.com:acme/theirs.git",
        "git@github.com:/acme/theirs.GIT",
        "https://github.com./acme/theirs.git",
        "HTTPS://github.com/acme/theirs.git",
        "ssh://git@github.com:22/acme/theirs.git",
    ],
)
def test_another_projects_repository_is_known_however_it_is_written(ids: tuple[str, str], address: str) -> None:
    for parent in ("https://github.com/acme/mine.git", "git@github.com:acme/mine.git", "https://github.com/acme/mine/"):
        with pytest.raises(guard.SubmoduleRefused) as refused:
            guard.check_scope(address, ids[0], "x", parent)
        assert refused.value.code == "other_project"
    submodule_projects.change(ids[0], [ids[1]])
    guard.check_scope(address, ids[0], "x", "https://github.com/acme/mine.git")  # allowed by the project


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        ("../other.git", "https://github.com/acme/other.git"),
        ("../../b/c", "https://github.com/b/c"),
        ("../../../example.org/x/y.git", "https://example.org/x/y.git"),
        ("./inside", "https://github.com/acme/mine.git/inside"),
        ("https://gitlab.example/a/b", "https://gitlab.example/a/b"),
    ],
)
def test_a_relative_address_becomes_what_git_makes_of_it(tmp_path: Path, address: str, expected: str) -> None:
    parent = "https://github.com/acme/mine.git"
    assert guard.absolute(address, parent) == expected
    folder = tmp_path / "r"
    folder.mkdir()
    _git(folder, "init", "-q")
    _git(folder, "remote", "add", "origin", parent)
    (folder / ".gitmodules").write_text(f'[submodule "s"]\n\tpath = s\n\turl = {address}\n')
    _git(folder, "update-index", "--add", "--cacheinfo", f"160000,{'1' * 40},s")
    _git(folder, "submodule", "init")
    assert _git(folder, "config", "submodule.s.url") == expected


def test_an_address_that_comes_back_to_the_same_host_is_known(ids: tuple[str, str]) -> None:
    with pytest.raises(guard.SubmoduleRefused):
        guard.check_scope("../../../github.com/acme/theirs.git", ids[0], "x", "https://github.com/acme/mine.git")
    with pytest.raises(JobError):  # refused as an address, before anything is fetched
        guard.host_of("git+ssh://git@github.com/acme/theirs.git")


def test_a_relative_address_that_leaves_its_host_is_checked_as_an_address(monkeypatch: pytest.MonkeyPatch) -> None:
    parent = "https://github.com/acme/mine.git"
    checked: list[str] = []
    monkeypatch.setattr(guard, "check_address", lambda url, path=None: checked.append(url))
    guard.check_from("../other.git", parent)
    assert checked == []  # beside its repository
    guard.check_from("../../../10.0.0.5/x/y.git", parent)
    guard.check_from("https://gitlab.example/a/b", parent)
    assert checked == ["https://10.0.0.5/x/y.git", "https://gitlab.example/a/b"]


def test_an_update_refuses_a_relative_address_to_a_private_host(
    ids: tuple[str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hosted = tmp_path / "hosted"
    free = _repository(hosted, "acme/free")
    _repository(hosted, "acme/mine", {"s": ("lib", "../../../10.0.0.5/x/y.git", free)})
    job = Job(hosted)
    addons = _instance(tmp_path, job)
    with pytest.raises(guard.SubmoduleRefused):
        guard.update(job, addons)
    assert job.commands == []


def test_going_back_with_one_here_and_one_missing(ids: tuple[str, str], hosted: Path, tmp_path: Path) -> None:
    """Only what is fetched is checked: the one that is here may be of a project that is not allowed any more."""
    theirs, free = _repository(hosted, "acme/theirs"), _repository(hosted, "acme/free")
    _repository(hosted, "acme/mine", {"t": ("lib", "../theirs.git", theirs), "f": ("free", "../free.git", free)})
    job = Job(hosted)
    addons = _instance(tmp_path, job)
    submodule_projects.change(ids[0], [ids[1]])
    guard.update(job, addons, only="lib")
    submodule_projects.change(ids[0], [])
    guard.update(job, addons, force=True, kept=True)
    assert (addons / "free" / "file.txt").read_text() == "acme/free"


def test_a_sibling_that_is_no_project_is_fetched(ids: tuple[str, str], hosted: Path, tmp_path: Path) -> None:
    free = _repository(hosted, "acme/free")
    _repository(hosted, "acme/mine", {"a name with spaces": ("lib free", "../free.git", free)})
    job = Job(hosted)
    addons = _instance(tmp_path, job)
    guard.update(job, addons)
    assert (addons / "lib free" / "file.txt").read_text() == "acme/free"


@pytest.mark.parametrize("name", ["x", "a name with spaces", "a.url"])
def test_an_update_refuses_another_projects_repository(
    ids: tuple[str, str], hosted: Path, tmp_path: Path, name: str
) -> None:
    theirs = _repository(hosted, "acme/theirs")
    _repository(hosted, "acme/mine", {name: ("lib", "../theirs.git", theirs)})
    job = Job(hosted)
    addons = _instance(tmp_path, job)
    with pytest.raises(guard.SubmoduleRefused):
        guard.update(job, addons)
    assert job.commands == [] and not (addons / "lib" / "file.txt").exists()


def test_a_submodule_of_a_submodule_is_checked_too(ids: tuple[str, str], hosted: Path, tmp_path: Path) -> None:
    theirs = _repository(hosted, "acme/theirs")
    middle = _repository(hosted, "acme/middle", {"t": ("deep", "../theirs.git", theirs)})
    _repository(hosted, "acme/mine", {"m": ("mid", "../middle.git", middle)})
    job = Job(hosted)
    addons = _instance(tmp_path, job)
    with pytest.raises(guard.SubmoduleRefused) as refused:
        guard.update(job, addons)
    assert refused.value.info and refused.value.info["path"] == "mid/deep"
    assert not (addons / "mid" / "deep" / "file.txt").exists()
    submodule_projects.change(ids[0], [ids[1]])
    guard.update(job, addons)
    assert (addons / "mid" / "deep" / "file.txt").read_text() == "acme/theirs"


def test_the_address_of_the_new_code_is_the_one_used(ids: tuple[str, str], hosted: Path, tmp_path: Path) -> None:
    one, two = _repository(hosted, "acme/one"), _repository(hosted, "acme/two")
    mine = _repository(hosted, "acme/mine", {"s": ("lib", "../one.git", one)})
    job = Job(hosted)
    addons = _instance(tmp_path, job)
    guard.update(job, addons)
    (mine / ".gitmodules").write_text('[submodule "s"]\n\tpath = lib\n\turl = ../two.git\n')
    _git(mine, "update-index", "--cacheinfo", f"160000,{_git(two, 'rev-parse', 'HEAD')},lib")
    _git(mine, "add", ".gitmodules")
    _git(mine, "commit", "-qm", "moved")
    job.run(["git", "-C", str(addons), "pull", "-q", "--no-recurse-submodules"])
    guard.update(job, addons)
    assert (addons / "lib" / "file.txt").read_text() == "acme/two"


def test_going_back_uses_what_is_here_and_asks_nobody(ids: tuple[str, str], hosted: Path, tmp_path: Path) -> None:
    """The instance has the other project's code since before it was refused: an undone update still works."""
    theirs = _repository(hosted, "acme/theirs")
    middle = _repository(hosted, "acme/middle", {"t": ("deep", "../theirs.git", theirs)})
    _repository(hosted, "acme/mine", {"m": ("mid", "../middle.git", middle)})
    job = Job(hosted)
    addons = _instance(tmp_path, job)
    submodule_projects.change(ids[0], [ids[1]])
    guard.update(job, addons)
    submodule_projects.change(ids[0], [])
    (addons / "mid" / "deep" / "file.txt").write_text("changed on the server")
    hosted.rename(tmp_path / "gone")
    guard.update(job, addons, force=True, kept=True)
    assert (addons / "mid" / "deep" / "file.txt").read_text() == "acme/theirs"


def test_going_back_does_not_fetch_what_was_never_here(ids: tuple[str, str], hosted: Path, tmp_path: Path) -> None:
    theirs = _repository(hosted, "acme/theirs")
    _repository(hosted, "acme/mine", {"t": ("lib", "../theirs.git", theirs)})
    job = Job(hosted)
    addons = _instance(tmp_path, job)
    with pytest.raises(guard.SubmoduleRefused):
        guard.update(job, addons, kept=True)


def test_a_path_that_is_no_submodule_is_left_alone(ids: tuple[str, str], hosted: Path, tmp_path: Path) -> None:
    """Only the submodules of the code are entered, never a folder .gitmodules merely names."""
    free = _repository(hosted, "acme/free")
    beside = tmp_path / "beside"
    beside.mkdir()
    _git(beside, "init", "-q")
    (beside / ".gitmodules").write_text('[submodule "f"]\n\tpath = f\n\turl = https://github.com/acme/free.git\n')
    _git(beside, "update-index", "--add", "--cacheinfo", f"160000,{_git(free, 'rev-parse', 'HEAD')},f")
    mine = _repository(hosted, "acme/mine")
    (mine / ".gitmodules").write_text('[submodule "b"]\n\tpath = ../beside\n\turl = ../free.git\n')
    _git(mine, "add", ".gitmodules")
    _git(mine, "commit", "-qm", "names a folder outside")
    job = Job(hosted)
    addons = _instance(tmp_path, job)
    guard.update(job, addons)
    assert not (beside / "f").exists()


def test_a_repository_elsewhere_is_nobodys_project(ids: tuple[str, str]) -> None:
    for address in ("https://gitlab.example/acme/theirs", "https://github.com.example.org/acme/theirs", "../theirs"):
        guard.check_scope(address, ids[0], "x", "https://gitlab.example/acme/mine.git")
    assert guard.repository_of("https://github.com/acme") is None
    assert github.repo_id("git@github.com:acme/theirs") == "acme/theirs"
