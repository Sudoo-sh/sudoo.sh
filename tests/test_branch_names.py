"""Branch names on their way through the panel: the names a repository lists, and the names in the API's paths."""

import subprocess
from urllib.parse import quote

import pytest
from flask import Flask, request

from sudoo.repos import github, github_app

SHA = "a" * 40
ALLOWED = [
    "main",
    "19.0",
    "feature/x",
    "fix#12",
    "50%",
    "a%2e%2e",
    "é",
    "فرع",
    "a&b",
    "a@b",
    "@",
    "x" * 150,
    "v1.lock2",
]
REFUSED = ["a..b", "a b", "a?b", "a*", "a[b", "a~1", "a^", "a:b", "a\\b", "a@{b", "a.lock", "a.lock/b", ".a", "a/.b",
           "a//b", "/a", "a/", "a.", "", "a\x07"]  # fmt: skip


@pytest.mark.parametrize("name", [*ALLOWED, *REFUSED])
def test_a_branch_name_is_judged_as_git_judges_it(name: str) -> None:
    asked = subprocess.run(["git", "check-ref-format", f"refs/heads/{name}"], capture_output=True)
    assert github.git_branch(name) is (asked.returncode == 0) is (name in ALLOWED)


def test_a_name_that_reads_as_an_option_is_none() -> None:
    assert github.git_branch("-x") is False


def test_a_repository_lists_the_names_git_allows(monkeypatch: pytest.MonkeyPatch) -> None:
    lines = ["ref: refs/heads/main\tHEAD", f"{SHA}\tHEAD"]
    lines += [f"{SHA}\trefs/heads/{name}" for name in ("main", "fix#12", "a/../b", "a?b", "feature/x")]
    answer = subprocess.CompletedProcess([], 0, stdout="\n".join(lines) + "\n", stderr="")
    monkeypatch.setattr(github_app, "sync_if_stale", lambda: None)
    monkeypatch.setattr(github, "learn_spelling", lambda address: None)
    monkeypatch.setattr(github.subprocess, "run", lambda *args, **kwargs: answer)
    address = "https://git.example.com/acme/shop"
    assert github.branches(address) == (["feature/x", "fix#12", "main"], "main", None)
    assert github._read_heads(address) == ({"main": SHA, "fix#12": SHA, "feature/x": SHA}, "main", None)

    monkeypatch.setattr(github, "access_via", lambda name: "github-app")
    monkeypatch.setattr(github_app, "branches", lambda name: (["a?b", "main"], "main"))
    assert github.branches("https://github.com/Acme/shop") == (["main"], "main", None)


@pytest.mark.parametrize("branch", ["main", "feature/x", "fix#12", "50%", "a%2e%2e/b", "é"])
@pytest.mark.parametrize(
    ("method", "action"),
    [("PUT", "stage"), ("POST", "instances"), ("POST", "rebuild"), ("PUT", "lock"), ("DELETE", "lock"),
     ("GET", "history"), ("PUT", "options")],
)  # fmt: skip
def test_the_api_reads_the_branch_the_web_app_wrote(app: Flask, method: str, action: str, branch: str) -> None:
    path = f"/api/v1/projects/shop/branches/{quote(branch, safe='/')}/{action}"
    with app.test_request_context(path, method=method):
        assert request.view_args == {"project_id": "shop", "branch": branch}


@pytest.mark.parametrize("branch", ["main", "feature/x"])
@pytest.mark.parametrize(("method", "action"), [("PUT", ""), ("DELETE", ""), ("POST", "/test"), ("POST", "/pull")])
def test_the_ssh_move_takes_branches_with_slashes(app: Flask, method: str, action: str, branch: str) -> None:
    path = f"/api/v1/projects/shop/odoosh-ssh/branches/{quote(branch, safe='')}{action}"
    with app.test_request_context(path, method=method):
        assert request.view_args == {"project_id": "shop", "branch": branch}
