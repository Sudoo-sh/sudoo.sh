"""The apps of a Frappe instance and what newer commits of them need, with real repositories."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from sudoo.config import Settings
from sudoo.core.jobs import Job, JobError
from sudoo.frameworks.frappe import code, images
from sudoo.frameworks.frappe.apps import App
from sudoo.frameworks.update import Answer
from sudoo.repos import github

FRAPPE = App("frappe", "https://github.com/frappe/frappe", "v16.68.0", "a" * 40)
URL = "https://git.example.com/team/shop"


def git(folder: Path, *args: str) -> str:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    return subprocess.run(
        ["git", "-C", str(folder), *identity, *args], check=True, capture_output=True, text=True
    ).stdout


def commit(folder: Path, **files: str) -> str:
    for name, text in files.items():
        path = folder / name.replace("__", "/").replace("_dot_", ".")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    git(folder, "add", "-A")
    git(folder, "commit", "-q", "-m", "x")
    return git(folder, "rev-parse", "HEAD").strip()


@pytest.fixture
def shop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "shop"
    folder.mkdir()
    git(folder, "init", "-q", "-b", "main")
    monkeypatch.setattr(images, "fetch_commit", lambda *args: None)  # every commit is there already
    (tmp_path / "frappe" / "frappe").mkdir(parents=True)
    (tmp_path / "frappe" / "frappe" / "hooks.py").write_text("")
    return folder


def needs(shop: Path, old: str, new: str) -> Answer:
    apps = (App("shop", URL, "main", old), App("shop", URL, "main", new))
    found = code.needs_of(Job("t", "t", "t", "t"), [apps], [FRAPPE, apps[1]], shop.parent, Settings())
    return found.migration


def test_what_a_real_change_needs(shop: Path) -> None:
    first = commit(shop, shop__hooks_dot_py="", shop__patches_dot_txt="", README_dot_md="a")
    second = commit(shop, README_dot_md="b")
    third = commit(shop, shop__patches_dot_txt="shop.patches.one")
    assert needs(shop, first, second) is Answer.NO
    assert needs(shop, second, third) is Answer.YES
    assert needs(shop, "b" * 40, third) is Answer.UNSURE  # the old commit is gone, after a forced push


def test_a_moved_file_counts_with_both_names(shop: Path) -> None:
    first = commit(shop, shop__hooks_dot_py="", shop__patches_dot_txt="shop.patches.one")
    (shop / "shop" / "patches.txt").rename(shop / "notes.txt")
    assert set(code.changed_paths(shop, first, commit(shop)) or ()) == {"shop/patches.txt", "notes.txt"}


def test_an_app_whose_hooks_cannot_be_read_is_unsure(shop: Path) -> None:
    first = commit(shop, shop__hooks_dot_py="broken (", README_dot_md="a")
    assert needs(shop, first, commit(shop, README_dot_md="b")) is Answer.UNSURE


def test_a_branch_is_followed_and_a_release_is_not(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(github, "heads", lambda url: ({"main": "c" * 40}, "main", None))
    old = App("shop", URL, "main", "b" * 40)
    assert [app.commit[0] for app in code.newest([FRAPPE, old])] == ["a", "c"]
    monkeypatch.setattr(github, "heads", lambda url: ({}, None, "GitHub did not answer in time."))
    with pytest.raises(JobError, match="newest code of shop"):
        code.newest([FRAPPE, old])


def test_the_image_is_built_with_the_new_commits(shop: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    first = commit(shop, shop__hooks_dot_py="", README_dot_md="a")
    second = commit(shop, README_dot_md="b")
    env = {code.APPS: code.to_env([App("shop", URL, "main", first), FRAPPE])}
    monkeypatch.setattr(github, "heads", lambda url: ({"main": second}, "main", None))
    asked = []

    def ensure(job, recipe, apps, settings, inspect):  # type: ignore[no-untyped-def]
        asked.append([app.commit for app in apps])
        inspect(shop.parent)
        return "sudoo-frappe-apps:1"

    monkeypatch.setattr(images, "ensure", ensure)
    found = code.new_code(Job("t", "t", "t", "t"), env, "16", Settings())
    assert found is not None and found.image == "sudoo-frappe-apps:1" and asked == [["a" * 40, second]]
    assert found.needs.migration is Answer.NO
    assert code.new_code(Job("t", "t", "t", "t"), dict(found.values), "16", Settings()) is None

    git(shop, "checkout", "-q", first)
    conflict = commit(shop, shop__a_dot_py="<<<<<<< HEAD\nx = 1\n=======\nx = 2\n>>>>>>> other\n")
    monkeypatch.setattr(github, "heads", lambda url: ({"main": conflict}, "main", None))
    with pytest.raises(JobError, match="unresolved merge conflicts"):
        code.new_code(Job("t", "t", "t", "t"), env, "16", Settings())


def test_a_damaged_list_of_apps_is_said() -> None:
    for text in ("", "[]", '[{"name": "shop"}]', "{"):
        with pytest.raises(JobError, match="cannot be read"):
            code.from_env({code.APPS: text})
