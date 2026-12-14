"""A new branch's Odoo version read from its modules (projects/module_versions.py). git never runs: the modules come
from a stand-in for the panel's copy of the repository."""

from __future__ import annotations

from typing import Any

import pytest

from sudoo import projects
from sudoo.config import live
from sudoo.instances import odoo
from sudoo.projects import module_versions
from sudoo.repos import mirror

SHA = "a" * 40


def _project(**options: Any) -> dict[str, Any]:
    return {"id": "erp", "repository": "Acme/ERP", "odoo_version": "19.0", "edition": "community",
            "branches": {}, "options": options}  # fmt: skip


@pytest.fixture
def modules(monkeypatch: pytest.MonkeyPatch) -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    monkeypatch.setattr(module_versions, "_read", lambda repository, sha: dict(found))
    monkeypatch.setattr(odoo, "versions", lambda: ["17.0", "18.0", "19.0", "20.0"])
    return found


def _modules(found: dict[str, dict[str, Any]], **versions: str) -> None:
    found.clear()
    found.update({name: {"path": name, "version": version, "name": name} for name, version in versions.items()})


def test_series_of() -> None:
    assert module_versions.series_of("20.0.1.0.0") == "20.0"
    assert module_versions.series_of(" 17.0.2.3.11 ") == "17.0"
    for version in ("1.0.0", "1.0", "", "20.0", "saas~17.2.1.0.0", "20.0.1.0.0.0", "v20.0.1.0.0"):
        assert module_versions.series_of(version) is None


def test_the_modules_version_is_used(modules: dict[str, dict[str, Any]]) -> None:
    _modules(modules, car_rent="20.0.1.0.0", car_naql="20.0.1.2.0", helper="1.0")
    chosen = module_versions.choose(_project(), "feature", SHA)
    assert chosen["version"] == "20.0" and chosen["from"] == "modules"
    assert "car_naql, car_rent" in chosen["reason"] and "19.0" in chosen["reason"]
    _modules(modules, car_rent="19.0.1.0.0")  # the same as the project's: nothing to say
    assert module_versions.choose(_project(), "feature", SHA) == {"version": "19.0", "from": "modules", "reason": ""}


def test_the_project_version_when_the_modules_do_not_settle_it(modules: dict[str, dict[str, Any]]) -> None:
    _modules(modules, a="20.0.1.0.0", b="18.0.1.0.0")
    chosen = module_versions.choose(_project(), "feature", SHA)
    assert chosen["version"] == "19.0" and chosen["from"] == "project"
    assert "different Odoo versions" in chosen["reason"] and "18.0: b" in chosen["reason"]
    _modules(modules, a="1.0.0")
    assert "No module of the branch names" in module_versions.choose(_project(), "feature", SHA)["reason"]
    _modules(modules, a="21.0.1.0.0")
    assert "does not offer" in module_versions.choose(_project(), "feature", SHA)["reason"]
    _modules(modules)  # no modules at all (a new, empty repository): quietly the project's
    assert module_versions.choose(_project(), "feature", SHA) == {"version": "19.0", "from": "project", "reason": ""}


def test_git_failing_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(repository: str, sha: str) -> dict[str, Any]:
        raise mirror.GitError("GitHub did not answer in time.")

    monkeypatch.setattr(module_versions, "_read", broken)
    chosen = module_versions.choose(_project(), "feature", SHA)
    assert chosen["version"] == "19.0" and "could not be read (GitHub did not answer in time.)" in chosen["reason"]


def test_the_option_and_a_branchs_own_version_win(modules: dict[str, dict[str, Any]]) -> None:
    _modules(modules, a="20.0.1.0.0")
    assert module_versions.choose(_project(new_branch_version="project"), "f", SHA)["version"] == "19.0"
    live.change({"project_new_branch_version": "project"})
    try:
        assert module_versions.choose(_project(), "f", SHA)["version"] == "19.0"
    finally:
        live.change({"project_new_branch_version": "modules"})
    own = {**_project(), "branches": {"f": {"odoo_version": "18.0"}}}
    assert module_versions.choose(own, "f", SHA) == {"version": "18.0", "from": "project", "reason": ""}
    assert module_versions.choose(_project(), "f", None)["from"] == "project"
    assert projects.OPTIONS["new_branch_version"] == "project_new_branch_version"


def test_many_modules_are_shortened(modules: dict[str, dict[str, Any]]) -> None:
    _modules(modules, **{f"m{i}": "20.0.1.0.0" for i in range(7)})
    reason = module_versions.choose(_project(), "feature", SHA)["reason"]
    assert "(m0, m1, m2, m3, m4 and 2 more)" in reason
    _modules(modules, **{f"m{i}": "20.0.1.0.0" for i in range(5)})  # exactly as many as are shown: all named
    reason = module_versions.choose(_project(), "feature", SHA)["reason"]
    assert "(m0, m1, m2, m3, m4);" in reason and "more" not in reason


def test_quiet_answers_say_nothing(modules: dict[str, dict[str, Any]]) -> None:
    _modules(modules, a="20.0.1.0.0")
    quiet = {"version": "19.0", "from": "project", "reason": ""}
    assert module_versions.choose(_project(new_branch_version="project"), "f", SHA) == quiet
    assert module_versions.choose(_project(), "f", None) == quiet
    assert module_versions.choose({**_project(), "kind": "workspace"}, "f", SHA)["from"] == "project"
    _modules(modules, a="1.0")
    assert module_versions.choose(_project(), "f", SHA)["reason"].endswith("the project's version 19.0 was used.")


def test_the_modules_are_read_from_the_repository_copy(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    calls: list[tuple[Any, ...]] = []
    monkeypatch.setattr(mirror, "refresh", lambda address: calls.append(("refresh", address)) or tmp_path)
    monkeypatch.setattr(mirror, "manifests", lambda path, sha: calls.append(("manifests", path, sha)) or {})
    assert module_versions.choose(_project(), "feature", SHA)["from"] == "project"
    assert calls == [("refresh", "https://github.com/Acme/ERP"), ("manifests", tmp_path, SHA)]
