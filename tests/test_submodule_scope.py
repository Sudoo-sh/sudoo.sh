"""A submodule that is the repository of another project is not fetched (repos/submodule_guard.py): the installation's
token reads every repository of its owner, so the panel checks the address itself, in every route that fetches one."""

from __future__ import annotations

import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from sudoo import projects
from sudoo.config import settings
from sudoo.core.jobs import JobError
from sudoo.repos import submodule_guard as guard


@pytest.fixture
def two() -> Iterator[tuple[str, str]]:
    first = projects.create(repository="Acme/ScopeOne", odoo_version="18.0", edition="community", origin="linked",
                            user="t")  # fmt: skip
    second = projects.create(repository="Acme/ScopeTwo", odoo_version="18.0", edition="community", origin="linked",
                             user="t")  # fmt: skip
    yield str(first["id"]), str(second["id"])
    projects.remove(first["id"])
    projects.remove(second["id"])


def test_another_projects_repository_is_refused_as_a_submodule(two: tuple[str, str]) -> None:
    mine, _ = two
    with pytest.raises(JobError):
        guard.check_scope("https://github.com/Acme/ScopeTwo.git", mine)
    with pytest.raises(JobError):
        guard.check_scope("git@github.com:acme/scopetwo", None)  # no home: any project's repository is another's
    guard.check_scope("https://github.com/Acme/ScopeOne", mine)  # its own repository
    guard.check_scope("https://github.com/Acme/Unlisted", mine)  # not a project here: as before
    guard.check_scope("../Sibling", mine)  # relative: stays on the parent's repository


def test_the_setting_allows_it_again(two: tuple[str, str], monkeypatch: pytest.MonkeyPatch) -> None:
    mine, _ = two
    monkeypatch.setattr(settings, "submodules_of_other_projects", True)
    guard.check_scope("https://github.com/Acme/ScopeTwo", mine)


def _git(folder: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True)


def test_a_gitmodules_naming_another_project_is_refused_before_any_update(two: tuple[str, str], tmp_path: Path) -> None:
    mine, _ = two
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "remote", "add", "origin", "https://github.com/Acme/ScopeOne.git")
    (tmp_path / ".gitmodules").write_text('[submodule "x"]\n\tpath = x\n\turl = https://github.com/Acme/ScopeTwo.git\n')
    assert guard.home_of(tmp_path) == mine
    with pytest.raises(JobError):
        guard.check_folder(tmp_path)
    (tmp_path / ".gitmodules").write_text('[submodule "x"]\n\tpath = x\n\turl = https://github.com/Acme/Unlisted\n')
    guard.check_folder(tmp_path)


def test_the_add_submodule_job_checks_the_address_first(two: tuple[str, str], tmp_path: Path,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    from sudoo.instances import operations, store

    ran: list[Any] = []

    class Job:
        def step(self, text: str) -> None:
            pass

        def run(self, command: Any, **kwargs: Any) -> None:
            ran.append(command)

    monkeypatch.setattr(store, "addons_dir", lambda name: tmp_path)
    with pytest.raises(JobError):
        operations.add_submodule(Job(), "x", "https://github.com/Acme/ScopeTwo", "two", None)  # type: ignore[arg-type]
    assert ran == []
