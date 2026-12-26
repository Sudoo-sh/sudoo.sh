"""A repository with a made-up Frappe app, for the tests of ERPNext projects with branches (docs/ERPNEXT_BRANCHES.md). It is a
folder of this computer: `at_github` lets the panel's git find it under its address on GitHub, so what is read is read by git.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from sudoo.repos import github, github_app, mirror, readings
from sudoo.repos.gitrepo import NETWORK

NAME = "Orchard-Foods/orchard-packing"
APP = "orchard_packing"
PYPROJECT = """\
[project]
name = "orchard_packing"
version = "0.1.0"

[tool.bench.frappe-dependencies]
frappe = "{frappe}"
"""


def git(folder: Path, *words: str) -> str:
    who = ("-c", "user.name=Ines Haddad", "-c", "user.email=ines@example.com", "-c", "commit.gpgsign=false")
    done = subprocess.run(["git", "-C", str(folder), *who, *words], check=True, capture_output=True, text=True)
    return done.stdout.strip()


class Repository:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        folder.mkdir(parents=True)
        git(folder, "init", "-q", "-b", "main")
        git(folder, "config", "uploadpack.allowFilter", "true")

    def commit(self, subject: str = "Change", branch: str = "", **files: str | None) -> str:
        """Write files (packing__hooks_dot_py=... is packing/hooks.py; None removes it) and commit them."""
        if branch:
            there = git(self.folder, "branch", "--list", branch)
            git(self.folder, "checkout", "-q", *([branch] if there else ["-b", branch]))
        for key, text in files.items():
            file = self.folder / key.replace("__", "/").replace("_dot_", ".")
            if text is None:
                file.unlink()
                continue
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(text)
        git(self.folder, "add", "-A")
        git(self.folder, "commit", "-q", "--allow-empty", "-m", subject)
        made = git(self.folder, "rev-parse", "HEAD")
        if branch:
            git(self.folder, "checkout", "-q", "main")  # the default branch, as GitHub says it
        return made

    def write(self, path: str, text: str) -> None:
        file = self.folder / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)

    def app(self, name: str = APP, frappe: str = ">=16.0.0,<17.0.0", hooks: str = "") -> str:
        """Commit an app at the root."""
        self.write(f"{name}/__init__.py", '__version__ = "0.1.0"\n')
        self.write(f"{name}/hooks.py", hooks or f'app_name = "{name}"\napp_title = "Packing"\n')
        self.write(f"{name}/patches.txt", "")
        self.write("pyproject.toml", PYPROJECT.format(frappe=frappe).replace(APP, name))
        return self.commit("Begin the app")

    def heads(self) -> dict[str, str]:
        lines = git(self.folder, "for-each-ref", "--format=%(objectname) %(refname:short)", "refs/heads").splitlines()
        return {name: sha for sha, name in (line.split() for line in lines)}


def at_github(monkeypatch: pytest.MonkeyPatch, repository: Repository, name: str = NAME) -> None:
    """The panel's git reads `repository` where it would ask GitHub for `name`."""
    address = f"https://github.com/{name}"
    monkeypatch.setenv("GIT_CONFIG_COUNT", "2")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", f"url.file://{repository.folder}.insteadOf")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", address)
    monkeypatch.setenv("GIT_CONFIG_KEY_1", "protocol.file.allow")
    monkeypatch.setenv("GIT_CONFIG_VALUE_1", "always")
    monkeypatch.setattr(github_app, "sync_if_stale", lambda *args, **more: None)
    monkeypatch.setattr(mirror, "FETCH_SECONDS", 0)
    monkeypatch.setattr(github, "note_reading", lambda *args: None)
    monkeypatch.setattr(github, "learn_spelling", lambda *args: None)
    readings.forget()
    mirror.forget_filters()


def reads(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """For each git command that asks a repository, from now on: whether it could use the panel's access. After at_github,
    whose repository is found either way."""
    found: list[bool] = []
    real = subprocess.run
    at_home = {key: value for key, value in os.environ.items() if key.startswith("GIT_CONFIG_")}

    def run(args: list[str], **more: Any) -> Any:
        if args[0] == "git" and NETWORK & set(args):
            env = more.get("env") or {}
            ssh = [arg for arg in args if arg.startswith("protocol.ssh.allow=")][-1:]
            public = ssh == ["protocol.ssh.allow=never"] and env.get("GIT_CONFIG_VALUE_0") == ""
            found.append(not public)
            more["env"] = {**os.environ, **env, **at_home}
        return real(args, **more)

    monkeypatch.setattr(subprocess, "run", run)
    return found
