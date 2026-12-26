"""Repository preflight before a build (repos/preflight.py, triggers/__init__.py): the repository can be read, the
branch exists, every submodule's address is allowed (and, with BUILD_PREFLIGHT_PINNED, its pinned commit can be
fetched); a problem fails the build at once with the reason, without a running slot. git's answers are given."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from sudoo.config import Settings, live
from sudoo.core import jobs
from sudoo.repos import mirror, preflight, submodule_guard

ADDRESS = "https://github.com/Acme/Shop"
HEAD = "a" * 40


@pytest.fixture(autouse=True)
def defaults() -> Iterator[None]:
    yield
    for key in ("build_preflight", "build_preflight_pinned"):
        live.change({key: None})


class Git:
    def __init__(self, answers: dict[str, tuple[bool, str, str]]) -> None:
        self.answers, self.calls = answers, []

    def __call__(self, args: list[str], cwd: Path | None = None) -> tuple[bool, str, str]:
        self.calls.append(args)
        return self.answers.get(args[0], (True, "", ""))


@pytest.fixture
def no_mirror(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(mirror, "refresh", lambda address: tmp_path)


def test_the_defaults() -> None:
    assert Settings.model_fields["build_preflight"].default is True
    assert Settings.model_fields["build_preflight_pinned"].default is False


def test_parse_declared_pairs_paths_and_addresses() -> None:
    out = (
        "submodule.my lib.path\nvendor/my lib\0submodule.my lib.url\nhttps://github.com/acme/lib\0"
        "submodule.solo.path\nonly/path\0submodule.x.url\nhttps://github.com/acme/x\0nonsense\0"
    )
    assert submodule_guard.parse_declared(out) == [("vendor/my lib", "https://github.com/acme/lib")]


def test_parse_pinned_reads_commit_entries() -> None:
    out = f"160000 commit {'b' * 40}\tvendor/lib\n100644 blob {'c' * 40}\tREADME.md\n"
    assert preflight.parse_pinned(out) == {"vendor/lib": "b" * 40}


def test_an_unreadable_repository_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(preflight, "_git", Git({"ls-remote": (False, "", "fatal: Authentication failed")}))
    (found,) = preflight.check(ADDRESS, "main")
    assert found["code"] == "access" and "Acme/Shop" in found["message"] and "GitHub" not in found["message"]
    assert found["technical"] == "fatal: Authentication failed"


def test_a_missing_branch_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(preflight, "_git", Git({"ls-remote": (True, "", "")}))
    (found,) = preflight.check(ADDRESS, "gone")
    assert found["code"] == "branch" and "gone" in found["message"]


def test_a_clean_repository_has_no_problems(monkeypatch: pytest.MonkeyPatch, no_mirror: None) -> None:
    git = Git({"ls-remote": (True, f"{HEAD}\trefs/heads/main\n", ""), "config": (False, "", "")})
    monkeypatch.setattr(preflight, "_git", git)
    assert preflight.check(ADDRESS, "main") == []
    assert git.calls[1][:3] == ["config", "--blob", f"{HEAD}:.gitmodules"]


def test_a_refused_submodule_is_named(monkeypatch: pytest.MonkeyPatch, no_mirror: None) -> None:
    out = "submodule.lib.path\nvendor/lib\0submodule.lib.url\nfile:///etc\0"
    monkeypatch.setattr(preflight, "_git", Git({"ls-remote": (True, f"{HEAD}\trefs/heads/main\n", ""),
                                                "config": (True, out, "")}))  # fmt: skip
    (found,) = preflight.check(ADDRESS, "main")
    assert found["code"] == "submodule" and "vendor/lib" in found["hint"]


def test_pinned_commits_are_checked_only_when_asked(monkeypatch: pytest.MonkeyPatch, no_mirror: None) -> None:
    out = "submodule.lib.path\nvendor/lib\0submodule.lib.url\nhttps://github.com/acme/lib\0"
    git = Git({"ls-remote": (True, f"{HEAD}\trefs/heads/main\n", ""), "config": (True, out, ""),
               "ls-tree": (True, f"160000 commit {'b' * 40}\tvendor/lib\n", ""), "fetch": (False, "", "")})  # fmt: skip
    monkeypatch.setattr(preflight, "_git", git)
    monkeypatch.setattr(submodule_guard, "check_address", lambda url, path=None: None)
    monkeypatch.setattr(submodule_guard, "check_scope", lambda url, home, path=None, parent="": None)
    assert preflight.check(ADDRESS, "main") == []
    live.change({"build_preflight_pinned": True})
    (found,) = preflight.check(ADDRESS, "main")
    assert found["code"] == "pinned" and "bbbbbbbbbbbb" in found["message"]


def test_project_check_is_off_with_the_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(preflight, "check", lambda *a: [{"code": "x"}])
    live.change({"build_preflight": False})
    assert preflight.project_check("anything") == []


def test_fail_fast_raises_the_reason() -> None:
    job = jobs.Job("acme", "Automatic update", "update", "system")
    with pytest.raises(jobs.JobError, match="does not exist") as raised:
        preflight.fail_fast(job, "acme", preflight.problem("branch", "The branch x does not exist.", "Push it."))
    assert raised.value.hint == "The branch x does not exist. Push it."


def test_a_problem_becomes_a_failed_build_without_a_slot(monkeypatch: pytest.MonkeyPatch) -> None:
    import sudoo.triggers as triggers

    found = preflight.problem("branch", "The branch main does not exist on GitHub any more.")
    monkeypatch.setattr(preflight, "project_check", lambda name: [found])
    started: list[Any] = []
    monkeypatch.setattr(jobs, "start", lambda *a, **k: started.append((a, k)))
    monkeypatch.setattr(jobs, "unfinished", lambda name: False)
    admitted: list[str] = []
    monkeypatch.setattr(triggers, "_push_update", lambda name, reason, details: admitted.append(name))
    triggers._after_preflight("acme", "pushed", {"build": "push"})
    ((args, kwargs),) = started
    assert args[3] is preflight.fail_fast and args[5] == found and "holds_slot" not in kwargs
    assert admitted == []
    monkeypatch.setattr(preflight, "project_check", lambda name: [])
    triggers._after_preflight("acme", "pushed", {"build": "push"})
    assert admitted == ["acme"]
