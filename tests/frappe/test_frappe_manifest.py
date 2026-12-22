"""The versions of Frappe and its apps, and whether a set of apps fits together."""

from __future__ import annotations

import pytest

from sudoo.config import FRAPPE_KEEPABLE
from sudoo.frameworks.frappe import staging
from sudoo.frameworks.frappe.manifest import AppInfo, app_info, problems, satisfies, version_of_branch, version_of_code

ERPNEXT = '[project]\nname = "erpnext"\n[tool.bench.frappe-dependencies]\nfrappe = ">=16.60.0,<17.0.0"\n'


@pytest.mark.parametrize(
    ("branch", "version"),
    [
        ("version-16", "16"), ("version-15-hotfix", "15"), ("v16.68.0", "16"), ("feature/v15-tax", "15"),
        ("develop", None), ("fix-16-items", None), ("main", None), ("version-15-to-version-16", None), ("dev16", None),
    ],
)  # fmt: skip
def test_the_version_in_a_branch_name(branch: str, version: str | None) -> None:
    assert version_of_branch(branch) == version


def test_the_version_in_the_code() -> None:
    assert version_of_code('import frappe\n\n__version__ = "16.64.0"\n') == "16.64.0"
    assert version_of_code("__version__: str = '17.0.0-dev'") == "17.0.0-dev"
    assert version_of_code("") is None


@pytest.mark.parametrize(
    ("version", "condition", "fits"),
    [
        ("16.60.0", ">=16.60.0,<17.0.0", True), ("16.68.0", ">=16.60.0,<17.0.0", True),
        ("16.59.9", ">=16.60.0,<17.0.0", False), ("17.0.0", ">=16.60.0,<17.0.0", False),
        ("17.0.0-dev", ">=16.60.0,<17.0.0", False), ("16.60.0-beta", ">=16.60.0", False),
        ("16.9.0", ">=16.10.0", False), ("16", "==16.0.0", True), ("16.1", "!=16.1.0", False),
        ("16.2.5", "~=16.2.1", True), ("16.3.0", "~=16.2.1", False), ("16.3.0", "~=16.2", True),
    ],
)  # fmt: skip
def test_ranges_of_versions(version: str, condition: str, fits: bool) -> None:
    assert satisfies(version, condition) is fits


def test_a_range_that_cannot_be_read_is_an_error() -> None:
    for wrong in ("", "sixteen", ">=16.0.0 <17", "~=16"):
        with pytest.raises(ValueError):
            satisfies("16.0.0", wrong)


def test_apps_that_fit() -> None:
    apps = {"frappe": AppInfo("frappe", "16.68.0"), "erpnext": app_info("erpnext", '__version__ = "16.64.0"', ERPNEXT)}
    assert problems(apps) == []


def test_every_reason_apps_do_not_fit_is_named() -> None:
    erpnext = app_info("erpnext", '__version__ = "16.64.0"', ERPNEXT)
    assert (
        "needs frappe >=16.60.0,<17.0.0, but frappe is 16.2.0"
        in problems({"frappe": AppInfo("frappe", "16.2.0"), "erpnext": erpnext})[0]
    )
    assert len(problems({"erpnext": erpnext})) == 2  # no Frappe, and ERPNext needs it
    assert "not supported" in problems({"frappe": AppInfo("frappe", "14.1.0")})[0]
    assert "cannot be read" in problems({"frappe": AppInfo("frappe", None)})[0]
    good = AppInfo("frappe", "16.68.0")
    assert "pyproject.toml of shop" in problems({"frappe": good, "shop": app_info("shop", None, "[")})[0]
    assert "cannot be read: soon" in problems({"frappe": good, "shop": AppInfo("shop", "1", {"frappe": "soon"})})[0]
    assert "hrms needs erpnext" in problems({"frappe": good, "hrms": AppInfo("hrms", "16.1", {"erpnext": ">=16"})})[0]


def test_the_settings_name_the_parts_of_the_cleaning() -> None:
    assert staging.KEEPABLE == FRAPPE_KEEPABLE
