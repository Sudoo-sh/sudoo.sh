"""A repository keeps the spelling its owner gave it, and its deploy key is used however an address writes the name:
git's own address rules are case-sensitive (repos/github.py: learn_spelling, configure_git)."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from flask.testing import FlaskClient
from tests.test_push_messages import Sender

from sudoo import exposure, projects
from sudoo.config import settings
from sudoo.repos import connecting, git_ssh, github
from sudoo.storage import storage
from sudoo.triggers import arrivals, push_messages

Client = tuple[FlaskClient, dict[str, str]]
RID, NAME = "odoox/logistic", "OdooX/Logistic"
HTTPS, SSH = f"https://github.com/{NAME}", f"git@github.com:{NAME}"
SETUP = "/api/v1/repository-setup"

# GitHub's side of an SSH connection: it serves the repository when it is asked with a key it was given
SSH_PROGRAM = """#!{python}
import os, sys
key = open(sys.argv[sys.argv.index("-i") + 1]).read()
if "PRIVATE KEY" not in key or not os.path.exists({added!r}):
    sys.exit("git@github.com: Permission denied (publickey).")
os.execvp("git", ["git", "upload-pack", {served!r}])
"""


@pytest.fixture
def added(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """git as the panel runs it, with a stand-in ssh that serves a real repository once the file `added` exists. Any
    connection other than SSH is refused by git itself, so a reading that works has used the deploy key."""
    served, program, added = tmp_path / "served", tmp_path / "bin" / "ssh", tmp_path / "added"
    commit = ["git", "-C", str(served), "-c", "user.name=T", "-c", "user.email=t@example.com", "commit", "-q"]
    subprocess.run(["git", "init", "-q", "-b", "main", str(served)], check=True)
    (served / ".gitmodules").write_text(f'[submodule "addons"]\n\tpath = addons\n\turl = {HTTPS}\n')
    subprocess.run(["git", "-C", str(served), "add", "."], check=True)
    subprocess.run([*commit, "-m", "first"], check=True)
    program.parent.mkdir()
    program.write_text(SSH_PROGRAM.format(python=sys.executable, added=str(added), served=str(served)))
    program.chmod(0o755)
    memory = tmp_path / "memory"
    memory.mkdir()
    before = dict(os.environ)
    monkeypatch.setattr(settings, "memory_dir", memory)
    monkeypatch.setattr(connecting, "LEAST_SECONDS", 1)  # every look asks
    monkeypatch.setattr(exposure, "address", lambda name: "https://panel.example.com/")
    os.environ["PATH"] = f"{program.parent}:{os.environ['PATH']}"
    os.environ["GIT_ALLOW_PROTOCOL"] = "ssh"
    _clean()
    os.environ[git_ssh.MEMORY_ENV] = str(memory)
    yield added
    _clean()
    os.environ.clear()
    os.environ.update(before)


def _clean() -> None:
    connecting.stop(RID)
    storage().delete(push_messages.COLLECTION, RID)
    arrivals.forget(RID)
    if (project := projects.by_repository(RID)) is not None:
        projects.remove(project["id"])
    github.delete_key(RID)


def ask(admin: Client, path: str = "", **body: Any) -> dict[str, Any]:
    answer = admin[0].post(f"{SETUP}{path}", json=body, headers=admin[1])
    assert answer.status_code in (200, 201), answer.get_json()
    return dict(answer.get_json()["data"])


def listed(admin: Client) -> dict[str, Any]:
    rows = admin[0].get("/api/v1/push-messages").get_json()["data"]
    return next(row for row in rows if row["repo"] == RID)


def used(address: str) -> str:
    """The address git connects to for `address`."""
    done = subprocess.run(["git", "ls-remote", "--get-url", address], capture_output=True, text=True, check=True)
    return done.stdout.strip()


def stored_in_lower_case() -> None:
    """A key as version 3.12.0's dialog kept it."""
    github.create_key(f"https://github.com/{RID}")
    assert github.spellings(RID) == [RID]


def project() -> dict[str, Any]:
    return projects.create(repository=NAME, odoo_version="19.0", edition="community", origin="linked", user="test")


@pytest.mark.parametrize("path", [NAME, RID])  # the page of 3.12.0 asked with the name in lower case
def test_from_the_dialog_to_a_real_reading_of_the_code(admin: Client, added: Path, path: str) -> None:
    assert ask(admin, repo=f"{HTTPS}/tree/main")["name"] == NAME
    if path == RID:
        project()  # where the right name is known from
    begun = ask(admin, f"/{path}/way", way="key")
    assert (begun["name"], begun["step"]) == (NAME, "key")
    assert begun["key"]["page_url"] == f"{HTTPS}/settings/keys/new"
    assert listed(admin)["name"] == NAME
    assert github.heads(HTTPS)[2]  # the key is not on GitHub yet: nothing can be read

    added.touch()
    read = admin[0].get(f"{SETUP}/{path}?check=true").get_json()["data"]
    assert (read["name"], read["step"]) == (NAME, "messages")
    for address in (HTTPS, SSH, f"https://github.com/{RID}", "https://github.com/ODOOX/logistic"):
        found, default, error = github.heads(address)
        assert (list(found), default, error) == (["main"], "main", None), address
    clone = subprocess.run(["git", "clone", "-q", HTTPS, str(added.parent / "clone")], capture_output=True, text=True)
    assert clone.returncode == 0, clone.stderr

    made = ask(admin, f"/{path}/messages")
    assert made["messages"]["new_page_url"] == f"{HTTPS}/settings/hooks/new"
    assert (listed(admin)["name"], listed(admin)["page_url"]) == (NAME, f"{HTTPS}/settings/hooks")


def test_a_key_kept_in_lower_case_works_for_its_project_after_a_start(admin: Client, added: Path) -> None:
    stored_in_lower_case()
    project()
    assert used(HTTPS) == HTTPS  # the fault: git would not use the key
    github.configure_git()  # what every start does
    assert used(HTTPS) == SSH and used(f"{HTTPS}.git") == f"{SSH}.git"
    assert listed(admin)["name"] == NAME


def test_reading_an_address_teaches_git_its_spelling(admin: Client, added: Path) -> None:
    stored_in_lower_case()
    added.touch()
    names, default, error = github.branches(HTTPS)
    assert (names, default, error) == (["main"], "main", None)
    assert github.keys()[0]["spelling"] == NAME and listed(admin)["name"] == NAME
    before = github.key_file(RID, ".name").read_text()
    assert github.create_key(f"https://github.com/{RID}")[0] == RID  # asked again in lower case: nothing is forgotten
    assert github.key_file(RID, ".name").read_text() == before


def test_the_submodules_of_a_repository_are_read_as_it_writes_them(added: Path) -> None:
    stored_in_lower_case()
    added.touch()
    main, submodule = github.access_report(f"https://github.com/{RID}")
    assert (main["ok"], submodule["ok"], submodule["url"]) == (True, True, HTTPS)
    assert submodule["github_url"] == f"{HTTPS}/settings/keys/new"


def test_a_submodule_the_panel_does_not_download_is_reported_without_reading_it(
    added: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stored_in_lower_case()
    added.touch()
    served = added.parent / "served"
    other = projects.create(repository="odoox/inner", odoo_version="19.0", edition="community", origin="linked",
                            user="test")  # fmt: skip
    lines = [("a", "https://github.com/OdooX/Inner"), ("b", "ext::sh"), ("c", "https://10.0.0.8/x/y")]
    text = "".join(f'[submodule "{name}"]\n\tpath = {name}\n\turl = {url}\n' for name, url in lines)
    (served / ".gitmodules").write_text(text)
    commit = ["git", "-C", str(served), "-c", "user.name=T", "-c", "user.email=t@example.com", "commit", "-qam", "two"]
    subprocess.run(commit, check=True)
    read: list[str] = []
    readable = github._readable
    monkeypatch.setattr(github, "_readable", lambda address: (read.append(address), readable(address))[1])
    try:
        main, *found = github.access_report(f"https://github.com/{RID}")
    finally:
        projects.remove(other["id"])
    assert main["ok"] and read == [f"https://github.com/{RID}"]
    assert [entry["ok"] for entry in found] == [False] * 3 and all(entry["refused"] for entry in found)
    assert "another project" in found[0]["problem"] and str(other["name"]) not in found[0]["problem"]


def test_githubs_own_message_corrects_the_name(admin: Client, added: Path) -> None:
    stored_in_lower_case()
    made = ask(admin, f"/{RID}/messages")["messages"]
    assert listed(admin)["name"] == RID
    assert Sender(admin[0], made).send({"repository": {"full_name": NAME}}, "ping").status_code == 200
    assert listed(admin)["name"] == NAME and used(HTTPS) == SSH


def test_a_new_project_takes_the_spelling_of_the_key(admin: Client, added: Path) -> None:
    github.create_key(HTTPS)
    added.touch()
    body = {"repository": f"https://github.com/{RID}", "odoo_version": "19.0"}
    answer = admin[0].post("/api/v1/projects", json=body, headers=admin[1])
    assert answer.status_code == 201, answer.get_json()
    assert answer.get_json()["data"]["repository"]["full_name"] == NAME


def test_only_so_many_spellings_are_kept(added: Path) -> None:
    github.create_key(HTTPS)
    for at in range(len(RID)):
        github.learn_spelling(RID[:at] + RID[at].upper() + RID[at + 1 :])
    kept = github.spellings(RID)
    assert len(kept) == github.SPELLINGS_KEPT and kept[0] == NAME
    github.learn_spelling("OdooX/Other")  # a repository without a key
    assert github.spellings("odoox/other") == []


def test_the_name_to_show() -> None:
    assert github.best_spelling(None, "acme/shop", "Acme/Shop", "ACME/shop") == "Acme/Shop"
    assert github.best_spelling("acme/shop", "", "acme/shop") == "acme/shop" and github.best_spelling(None) == ""
