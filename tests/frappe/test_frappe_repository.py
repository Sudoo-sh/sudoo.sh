"""What a repository has to be so that a project can be of it (frameworks/frappe/repository.py): one app at its root,
with a name that can be used and the versions it says it works with."""

from __future__ import annotations

from typing import Any

import pytest

from sudoo.core.jobs import JobError
from sudoo.frameworks.frappe.manifest import supported
from sudoo.frameworks.frappe.repository import app_of, branch_problem
from sudoo.repos.change_kind import NotRead

TOML = '[project]\nname = "packing"\n[tool.bench.frappe-dependencies]\nfrappe = ">=16.0.0,<17.0.0"\n'
APP = {
    "packing/__init__.py": "",
    "packing/hooks.py": 'app_name = "packing"\nrequired_apps = ["frappe/erpnext"]\n',
    "pyproject.toml": TOML,
}


def found(files: dict[str, str], **more: Any) -> Any:
    return app_of(list(files), files.get, **more)


def test_an_app_at_the_root() -> None:
    app = found({**APP, "README.md": "", "packing/packing/doctype/box/box.json": "{}"})
    assert (app.name, app.supports, app.requires) == ("packing", ("16",), ("erpnext",))


def test_an_older_app_that_says_nothing_about_versions() -> None:
    files = {"packing/__init__.py": "", "packing/hooks.py": "app_title = 'Packing'", "setup.py": "import os"}
    assert found(files).supports == ()


@pytest.mark.parametrize(
    ("change", "says"),
    [
        ({"packing/hooks.py": None}, "not a Frappe app"),
        ({"packing/__init__.py": None}, "not a Frappe app"),
        ({"pyproject.toml": None}, "not a Frappe app"),
        ({"other/hooks.py": "", "other/__init__.py": ""}, "holds 2 apps"),
        ({"packing/hooks.py": "app_name = 'boxes'"}, "two names"),
        ({"pyproject.toml": '[project]\nname = "boxes"'}, "two names"),
        ({"pyproject.toml": "[project"}, "pyproject.toml of this app cannot be read"),
        ({"pyproject.toml": "a = " + "[" * 5000}, "pyproject.toml of this app cannot be read"),
        ({"pyproject.toml": TOML.replace(">=16.0.0,<17.0.0", "; rm -rf /")}, "versions this app works with"),
        ({"pyproject.toml": TOML.replace(">=16.0.0,<17.0.0", ">=17.0.0")}, "no version of Frappe"),
    ],
)
def test_what_is_refused(change: dict[str, str | None], says: str) -> None:
    files = {path: text for path, text in {**APP, **change}.items() if text is not None}
    with pytest.raises(JobError, match=says) as error:
        found(files)
    assert "rm -rf" not in f"{error.value} {error.value.hint}"  # nothing of the repository's text is repeated


def test_an_app_further_down_is_said_to_be_there() -> None:
    with pytest.raises(JobError) as error:
        found({f"apps/{path}": text for path, text in APP.items()})
    assert "in a folder further down" in str(error.value.hint)


@pytest.mark.parametrize("name", ["Packing", "9lives", "a-b", "../x", "$(id)", "a" * 61])
def test_a_name_that_is_not_one_is_refused_and_not_repeated(name: str) -> None:
    files = {f"{name}/__init__.py": "", f"{name}/hooks.py": "", "setup.py": ""}
    with pytest.raises(JobError) as error:
        found(files)
    assert name not in f"{error.value} {error.value.hint}"


def test_the_official_apps_are_no_projects_own_app() -> None:
    files = {"erpnext/__init__.py": "", "erpnext/hooks.py": "", "pyproject.toml": ""}
    with pytest.raises(JobError, match="is erpnext itself"):
        found(files)
    with pytest.raises(JobError, match="is packing itself"):
        found(APP, reserved={"packing": "https://github.com/acme/packing"})


@pytest.mark.parametrize(("path", "says"), [("pyproject.toml", "cannot be read"), ("packing/hooks.py", "")])
def test_a_file_that_is_a_link_or_too_large(path: str, says: str) -> None:
    def read(file: str) -> str | None:
        if file == path:
            raise NotRead
        return APP.get(file)

    if says:
        with pytest.raises(JobError, match=says):
            app_of(list(APP), read)
    else:
        assert app_of(list(APP), read).name == "packing"


def test_an_empty_repository() -> None:
    with pytest.raises(JobError, match="empty"):
        found({})


@pytest.mark.parametrize(
    ("condition", "versions"),
    [
        (">=16.0.0,<17.0.0", ("16",)),
        (">=15.0.0,<17.0.0", ("15", "16")),
        (">=15", ("15", "16")),
        ("<16.0.0", ("15",)),
        (">16.4.0", ("16",)),
        ("~=16.2", ("16",)),
        ("==15.3.1", ("15",)),
        (">=17.0.0", ()),
    ],
)
def test_the_versions_of_a_range(condition: str, versions: tuple[str, ...]) -> None:
    assert supported(condition) == versions


@pytest.mark.parametrize("branch", ["main", "feature/pallet-labels", "version-16", "release-1.2"])
def test_branches_that_can_run(branch: str) -> None:
    assert branch_problem(branch) is None


@pytest.mark.parametrize("branch", ["v16.1.0", "-x", "a..b", "a b", "a;b", "$(id)", "a" * 201, "فرع"])
def test_branches_that_cannot(branch: str) -> None:
    assert branch_problem(branch)
