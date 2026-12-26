"""Submodules that are other projects' repositories (repos/submodule_guard.py, projects/submodule_projects.py), the
modules of submodules in a new database (projects/build_options.py, repos/gitrepo.py, projects/testing.py) and the
plain-language report of a submodule that was not downloaded (core/jobs.py, web/v1/resources.py)."""

from __future__ import annotations

import ipaddress
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient
from tests.credential_helpers import grant_fresh, stamped, unconfirmed

from conftest import sign_in
from sudoo import accounts, projects
from sudoo.config import live, settings
from sudoo.core import audit, jobs
from sudoo.core.jobs import Job, JobError
from sudoo.core.odoo_args import parse_submodule_paths
from sudoo.projects import access, build_options, submodule_projects, testing
from sudoo.repos import gitrepo
from sudoo.repos import submodule_guard as guard
from sudoo.web.v1.resources import failure_resource

Client = tuple[FlaskClient, dict[str, str]]
MAINTAINER = ("spmaint", "harbor-velvet-anchor-58")
VIEWER = ("spviewer", "lilac-tundra-compass-36")


@pytest.fixture
def two() -> Iterator[tuple[str, str]]:
    first = projects.create(repository="OdooTec/demos", odoo_version="19.0", edition="community", origin="linked",
                            user="t", name="Demos")  # fmt: skip
    second = projects.create(repository="OdooTec/car_rent", odoo_version="19.0", edition="community", origin="linked",
                             user="t", name="Car Rent")  # fmt: skip
    yield str(first["id"]), str(second["id"])
    projects.remove(first["id"])
    projects.remove(second["id"])
    access.forget_restrictions()


def _account(name: str, role: str, password: str) -> None:
    if accounts.get(name) is None:
        accounts.create(name, role, password)


# ---------------------------------------------------------------- the check and its message


def test_a_listed_project_is_allowed_and_others_are_named_in_plain_words(two: tuple[str, str]) -> None:
    home, other = two
    with pytest.raises(guard.SubmoduleRefused) as refused:
        guard.check_scope("git@github.com:OdooTec/car_rent.git", home, "car_rent")
    error = refused.value
    assert str(error) == (
        "The submodule car_rent (OdooTec/car_rent) is the repository of the project Car Rent, so it was not downloaded."
    )
    assert error.hint is not None and "add Car Rent under Settings > Projects allowed as submodules" in error.hint
    assert "needs access to both projects" in error.hint
    assert error.info == {
        "key": "submodule", "code": "other_project", "path": "car_rent", "address": "git@github.com:OdooTec/car_rent.git",
        "repository": "OdooTec/car_rent", "host": None, "project": {"id": other, "name": "Car Rent"}, "home": home,
    }  # fmt: skip
    submodule_projects.change(home, [other])
    guard.check_scope("git@github.com:OdooTec/car_rent.git", home, "car_rent")  # allowed now
    assert submodule_projects.allows(home, other) and not submodule_projects.allows(other, home)
    with pytest.raises(guard.SubmoduleRefused):  # one way only: Car Rent may not use Demos
        guard.check_scope("https://github.com/OdooTec/demos", other, "demos")
    submodule_projects.change(home, [])
    with pytest.raises(guard.SubmoduleRefused):
        guard.check_scope("git@github.com:OdooTec/car_rent.git", home, "car_rent")


def test_code_outside_every_project_cannot_be_allowed_by_a_list(two: tuple[str, str]) -> None:
    with pytest.raises(guard.SubmoduleRefused) as refused:
        guard.check_scope("https://github.com/OdooTec/car_rent", None, "car_rent")
    assert refused.value.hint is not None and "ask a super admin" in refused.value.hint
    assert refused.value.info and refused.value.info["home"] is None


def test_the_server_wide_setting_still_allows_everything(two: tuple[str, str], monkeypatch: pytest.MonkeyPatch) -> None:
    home, _ = two
    monkeypatch.setattr(settings, "submodules_of_other_projects", True)
    guard.check_scope("https://github.com/OdooTec/car_rent", home, "car_rent")


def test_the_other_submodule_refusals_name_the_path_and_what_to_do(monkeypatch: pytest.MonkeyPatch) -> None:
    def resolve(host: str) -> list[Any]:
        if host == "internal.example":
            return [ipaddress.ip_address("10.0.0.5")]
        raise JobError("not found")

    monkeypatch.setattr(guard, "resolve", resolve)
    with pytest.raises(guard.SubmoduleRefused) as private:
        guard.check_address("https://internal.example/a/b.git", "vendor/b")
    assert private.value.code == "private_address" and "The submodule vendor/b points at a private" in str(
        private.value
    )
    assert private.value.hint is not None and ".gitmodules" in private.value.hint
    with pytest.raises(guard.SubmoduleRefused) as missing:
        guard.check_address("https://user:secret@gitlab.nowhere.example/a/b.git", "lib")
    assert missing.value.code == "host_not_found" and "the submodule lib (gitlab.nowhere.example)" in str(missing.value)
    assert missing.value.info and "secret" not in str(missing.value.info["address"])
    with pytest.raises(guard.SubmoduleRefused) as bad:
        guard.check_address("git://github.com/a/b", "old")
    assert bad.value.code == "bad_address" and bad.value.info and bad.value.info["path"] == "old"


def _git(folder: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True)


def test_the_gitmodules_check_names_the_path(two: tuple[str, str], tmp_path: Path) -> None:
    home, other = two
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "remote", "add", "origin", "https://github.com/OdooTec/demos.git")
    (tmp_path / ".gitmodules").write_text(
        '[submodule "car_rent"]\n\tpath = addons/car_rent\n\turl = git@github.com:OdooTec/car_rent.git\n'
    )
    with pytest.raises(guard.SubmoduleRefused, match="The submodule addons/car_rent"):
        guard.check_folder(tmp_path)
    submodule_projects.change(home, [other])
    guard.check_folder(tmp_path)


# ---------------------------------------------------------------- the job's failure


def test_a_refused_submodule_becomes_the_jobs_hint_and_failure(two: tuple[str, str]) -> None:
    home, other = two

    def fetch(job: Job) -> None:
        job.step("Downloading the code")
        guard.check_scope("git@github.com:OdooTec/car_rent.git", home, "car_rent")

    job = jobs.start("sp-instance", "Create instance", "create", fetch, user="t")
    deadline = time.time() + 10
    while job.finished is None:  # its hint is written after its status
        assert time.time() < deadline, job.status
        time.sleep(0.01)
    found = job
    assert found.status == "failed"
    assert found.hint and found.hint.startswith("The submodule car_rent (OdooTec/car_rent) is the repository of the")
    assert found.failure and found.failure["reason"] == found.hint
    shown = failure_resource(found.failure)
    assert shown is not None and shown["submodule"]["code"] == "other_project"
    assert shown["submodule"]["project"] == {"id": other, "name": "Car Rent"} and shown["submodule"]["home"] == home


def test_a_failure_without_a_submodule_keeps_its_shape() -> None:
    shown = failure_resource({"step": "x", "reason": "y", "kind": "other", "details": [], "repository": None})
    assert shown is not None and "submodule" not in shown


# ---------------------------------------------------------------- the list and its API


def test_the_list_needs_both_projects(app: Flask, admin: Client, two: tuple[str, str]) -> None:
    home, other = two
    client, headers = admin
    url = f"/api/v1/projects/{home}/submodule-projects"
    answer = client.put(url, json={"projects": [other]}, headers=headers)
    assert answer.status_code == 200, answer.get_json()
    listed = answer.get_json()["data"]["submodule_projects"]
    assert listed == [{"id": other, "name": "Car Rent", "repository": "OdooTec/car_rent", "hidden": False}]
    entry = audit.latest(1)[0]
    assert entry["event"] == "project submodule projects changed" and f"+{other}" in entry["detail"]
    for bad in ({"projects": "car-rent"}, {"projects": [home]}, {"projects": ["Not An Id"]}, {}):
        assert client.put(url, json=bad, headers=headers).status_code == 400, bad
    assert client.put(url, json={"projects": ["no-such-project"]}, headers=headers).status_code == 404

    _account(VIEWER[0], "viewer", VIEWER[1])
    viewer, viewer_headers = sign_in(app, *VIEWER)
    assert viewer.put(url, json={"projects": []}, headers=viewer_headers).status_code == 403  # cannot manage A
    assert submodule_projects.allowed_ids(projects.get(home) or {}) == [other]

    _account(MAINTAINER[0], "maintainer", MAINTAINER[1])
    maintainer, m_headers = sign_in(app, *MAINTAINER)
    assert maintainer.put(url, json={"projects": []}, headers=m_headers).status_code == 200  # removing: A is enough
    # B shut to the maintainer: adding it is refused (404, as for any project they do not see)
    projects.change(other, lambda p: {**p, "access": {"mode": "restricted", "grants": [
        {"type": "user", "id": "admin1", "level": "admin"}]}})  # fmt: skip
    access.forget_restrictions()
    refused = maintainer.put(url, json={"projects": [other]}, headers=m_headers)
    assert refused.status_code == 404 and submodule_projects.allowed_ids(projects.get(home) or {}) == []
    assert audit.latest(1)[0]["event"].startswith("refused: allow")
    # the administrator adds it; the maintainer sees that something is listed, not which project
    assert client.put(url, json={"projects": [other]}, headers=headers).status_code == 200
    shown = maintainer.get(f"/api/v1/projects/{home}", headers=m_headers).get_json()["data"]
    assert shown["submodule_projects"] == [{"id": other, "name": None, "repository": None, "hidden": True}]
    # and keeping it while changing nothing else needs no access to it
    assert maintainer.put(url, json={"projects": [other]}, headers=m_headers).status_code == 200


def test_the_server_wide_setting_is_a_super_admins_security_setting(admin: Client) -> None:
    from sudoo import config
    from sudoo.web.v1.settings import SENSITIVE

    assert "submodules_of_other_projects" in config.EDITABLE and "submodules_of_other_projects" in SENSITIVE
    assert config.Settings.model_fields["submodules_of_other_projects"].default is False
    session, headers = admin
    stamped(session, "admin1")
    unconfirmed(session)
    refused = session.patch("/api/v1/settings", json={"submodules_of_other_projects": True}, headers=headers)
    assert refused.status_code == 403 and refused.get_json()["code"] == "confirm_required"
    grant_fresh(session, "admin1")
    answer = session.patch("/api/v1/settings", json={"submodules_of_other_projects": True}, headers=headers)
    assert answer.status_code == 200, answer.get_json()
    assert settings.submodules_of_other_projects is True
    entry = audit.latest(1)[0]
    assert entry["event"] == "settings changed" and "SUBMODULES_OF_OTHER_PROJECTS=False->True" in entry["detail"]
    live.change({"submodules_of_other_projects": None})
    assert settings.submodules_of_other_projects is False


# ---------------------------------------------------------------- modules of submodules


def test_submodule_paths_are_checked() -> None:
    assert parse_submodule_paths(" car_rent, vendor/oca-web/ ,car_rent") == ["car_rent", "vendor/oca-web"]
    for bad in ("../etc", "a b", "-x", "a/../b", "a/./b//c"):
        with pytest.raises(ValueError):
            parse_submodule_paths(bad)
    assert build_options.clean("submodule_modules", "chosen") == "chosen"
    with pytest.raises(ValueError):
        build_options.clean("submodule_modules", "some")
    assert build_options.clean("submodule_paths", ["a", "b/c"]) == "a,b/c"


def test_branch_over_project_over_panel_for_submodule_modules(two: tuple[str, str]) -> None:
    home, _ = two
    project = projects.get(home) or {}
    found = build_options.effective(project, "dev", "development")
    assert found["submodule_modules"] == "off" and found["sources"]["submodule_modules"] == "project"
    assert build_options.submodule_choice(found) is False
    projects.change(home, lambda p: {**p, "options": {"submodule_modules": "all"}})
    found = build_options.effective(projects.get(home) or {}, "dev", "development")
    assert build_options.submodule_choice(found) is None
    build_options.change(home, "dev", {"submodule_modules": "chosen", "submodule_paths": "car_rent"}, "t")
    found = build_options.effective(projects.get(home) or {}, "dev", "development")
    assert found["sources"]["submodule_modules"] == "branch" and build_options.submodule_choice(found) == ["car_rent"]
    build_options.change(home, "dev", {"submodule_paths": None}, "t")
    found = build_options.effective(projects.get(home) or {}, "dev", "development")
    assert found["submodule_modules"] == "off" and found["sources"]["submodule_modules"] == "empty_paths"
    assert build_options.problem({"submodule_modules": "chosen", "submodule_paths": ""})


def test_the_options_through_the_api(admin: Client, two: tuple[str, str]) -> None:
    home, _ = two
    client, headers = admin
    patch = client.patch(f"/api/v1/projects/{home}", json={"options": {"submodule_modules": "chosen",
                         "submodule_paths": "car_rent, oca/web"}}, headers=headers)  # fmt: skip
    assert patch.status_code == 200, patch.get_json()
    assert patch.get_json()["data"]["own_options"]["submodule_paths"] == "car_rent,oca/web"
    for bad in ({"submodule_modules": "some"}, {"submodule_paths": "../x"}):
        assert client.patch(f"/api/v1/projects/{home}", json={"options": bad}, headers=headers).status_code == 400
    assert client.patch(f"/api/v1/projects/{home}", json={"options": {"submodule_paths": None}},
                        headers=headers).status_code == 400  # chosen without paths  # fmt: skip
    url = f"/api/v1/projects/{home}/branches/dev/options"
    answer = client.put(url, json={"submodule_modules": "all"}, headers=headers)
    assert answer.status_code == 200, answer.get_json()
    data = answer.get_json()["data"]
    assert data["options"]["submodule_modules"] == "all" and data["project_defaults"]["submodule_modules"] == "chosen"
    assert (
        client.put(url, json={"submodule_modules": "chosen", "submodule_paths": ""}, headers=headers).status_code == 400
    )


def _repository(tmp_path: Path) -> Path:
    """A clone with its own module, a submodule car_rent (two modules) and a submodule oca/web (one module)."""
    addons = tmp_path / "addons"
    for folder in ("own_module", "car_rent/car_rent", "car_rent/car_rent_report", "oca/web/web_x"):
        (addons / folder).mkdir(parents=True)
        (addons / folder / "__manifest__.py").write_text("{}")
    _git(addons, "init", "-q")
    (addons / ".gitmodules").write_text(
        '[submodule "car_rent"]\n\tpath = car_rent\n\turl = https://github.com/OdooTec/car_rent\n'
        '[submodule "oca/web"]\n\tpath = oca/web\n\turl = https://github.com/OCA/web\n'
    )
    return addons


def test_the_modules_of_chosen_submodules(tmp_path: Path) -> None:
    addons = _repository(tmp_path)
    assert gitrepo.own_modules(addons) == ["own_module"]
    assert gitrepo.submodule_modules(addons) == ["car_rent", "car_rent_report", "web_x"]
    assert gitrepo.submodule_modules(addons, ["car_rent"]) == ["car_rent", "car_rent_report"]
    assert gitrepo.submodule_modules(addons, ["oca/web/"]) == ["web_x"]
    assert gitrepo.submodule_modules(addons, ["own_module", "nope"]) == []  # never the repository's own folders


def test_a_new_database_gets_them_by_the_options(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    addons = _repository(tmp_path)

    class Recorder:
        def __init__(self) -> None:
            self.notes: list[str] = []
            self.lines: list[str] = []

        def note(self, text: str, level: str = "info") -> None:
            self.notes.append(text)

        def write(self, text: str) -> None:
            self.lines.append(text)

    job: Any = Recorder()
    assert testing.repository_modules(job, addons, None) == ["own_module"]
    assert testing.repository_modules(job, addons, {"submodule_modules": "off"}) == ["own_module"]
    every = testing.repository_modules(job, addons, {"submodule_modules": "all"})
    assert every == ["own_module", "car_rent", "car_rent_report", "web_x"] and "web_x" in job.lines[-1]
    chosen = {"submodule_modules": "chosen", "submodule_paths": "oca/web"}
    assert testing.repository_modules(job, addons, chosen) == ["own_module", "web_x"]
    nothing = {"submodule_modules": "chosen", "submodule_paths": "elsewhere"}
    assert testing.repository_modules(job, addons, nothing) == ["own_module"] and job.notes

    # through modules_to_install: the branch's options of an instance in a project
    monkeypatch.setattr(testing.store, "addons_dir", lambda name: addons)
    monkeypatch.setattr(testing, "options_of", lambda name: {"stage": "production", "module_install": "repository",
                                                              "submodule_modules": "all", "submodule_paths": ""})  # fmt: skip
    assert testing.modules_to_install(job, "x", "x") == ["own_module", "car_rent", "car_rent_report", "web_x"]
    monkeypatch.setattr(testing, "options_of", lambda name: {"stage": "development", "module_install": "list",
                        "modules": "crm", "submodule_modules": "all", "submodule_paths": ""})  # fmt: skip
    assert testing.modules_to_install(job, "x", "x") == ["crm"]  # a list installs exactly the list
