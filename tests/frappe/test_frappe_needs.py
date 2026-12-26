"""What a commit of a Frappe app needs. commits.json holds 40 real commits of Frappe and ERPNext (version-16) with
what each one needs, judged by hand from its diff."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from sudoo.frameworks.frappe.needs import migration_hooks, needs
from sudoo.frameworks.update import Answer, Needs, Read
from sudoo.repos.change_kind import NotRead

COMMITS = json.loads((Path(__file__).parent / "commits.json").read_text())

FILES = {  # as in the real apps, reduced to what leads from a migration to the code it runs
    "frappe": {
        "frappe/hooks.py": 'after_migrate = ["frappe.desk.doctype.notification_type.notification_type.install",\n'
        '"frappe.flow.assistant.sync_builtin_assistant"]\n',
        "frappe/desk/doctype/notification_type/notification_type.py": "import frappe\n",
        "frappe/flow/assistant/__init__.py": "from frappe.flow.assistant.assistant import sync_builtin_assistant\n",
        "frappe/flow/assistant/assistant.py": "def sync():\n    from frappe.flow.tools.builtins import TOOLS\n",
        "frappe/flow/tools/builtins.py": "TOOLS = []\n",
    },
    "erpnext": {
        "erpnext/hooks.py": 'after_migrate = "erpnext.setup.doctype.territory.territory.restrict"\n',
        "erpnext/setup/doctype/territory/territory.py": "import frappe\n",
    },
}


def reader(files: dict[str, str]) -> Read:
    return files.get


def of(*paths: str, app: str = "shop", files: dict[str, str] | None = None, called: tuple[str, ...] = ()) -> Needs:
    return needs(app, paths, reader({"shop/hooks.py": "", **(files or {})}), called)


@pytest.mark.parametrize("row", COMMITS, ids=lambda row: f"{row['app']}-{row['commit']}")
def test_real_commits_get_everything_they_need(row: dict[str, Any]) -> None:
    result = needs(row["app"], row["paths"], reader(FILES[row["app"]]))
    assert result.migration.value == row["answer"]
    given = {"migration": result.migration.migrate, "assets": result.assets, "packages": result.packages,
             "restart": result.restart}  # fmt: skip
    missed = [name for name, needed in row["needs"].items() if needed and not given[name]]
    assert not missed


def test_a_no_is_right_for_every_real_commit() -> None:
    assert len(COMMITS) >= 20
    assert not [row["commit"] for row in COMMITS if row["answer"] == "no" and row["needs"]["migration"]]


@pytest.mark.parametrize(
    "path",
    [
        "shop/patches.txt",
        "shop/modules.txt",
        "shop/sales/doctype/order/order.json",
        "shop/sales/doctype/test_order/test_order.json",  # a DocType whose name begins with test_
        "shop/sales/report/orders/orders.json",
        "shop/sales/workspace/sales/sales.json",
        "shop/sales/sales_dashboard/sales/sales.json",
        "shop/sales/custom/customer.json",
        "shop/sales/doctype/order/list_filter/mine.json",
        "shop/fixtures/role.json",
        "shop/desktop_icon/shop.json",
        "skills/selling/SKILL.md",
    ],
)
def test_migrations(path: str) -> None:
    assert of(path).migration is Answer.YES


@pytest.mark.parametrize(
    "path",
    [
        "shop/hooks.py",
        "shop/__init__.py",
        "pyproject.toml",
        "shop/patches/v1/fix.py",
        "shop/data/rates.json",
        "shop/sales/unknown_kind/thing/thing.json",
        "shop/data/rates.csv",
        "shop/data/rates.parquet",
        "studio/portal/portal.json",
    ],
)
def test_when_unsure_it_migrates_and_says_why(path: str) -> None:
    result = of(path)
    assert result.migration is Answer.UNSURE
    assert result.migration.migrate
    assert [reason.path for reason in result.reasons] == [path]


@pytest.mark.parametrize(
    "path",
    ["README.md", ".github/workflows/ci.yml", "shop/tests/test_order.py", "shop/sales/doctype/order/test_order.py",
     "shop/sales/doctype/order/test_records.json", "shop/locale/main.pot", "cypress/integration/order.js"],
)  # fmt: skip
def test_documents_and_tests_need_nothing(path: str) -> None:
    assert of(path) == Needs()


@pytest.mark.parametrize(
    "path",
    ["shop/public/js/order.js", "shop/public/scss/order.bundle.scss", "shop/locale/ar.po", "shop/translations/ar.csv",
     "islands/src/Order.vue", "frontend/src/main.ts", "shop/sales/page/board/board.island.js",
     "shop/sales/page/board/parts.js"],
)  # fmt: skip
def test_assets(path: str) -> None:
    assert of(path) == Needs(assets=True, restart=True)


@pytest.mark.parametrize(
    "path", ["shop/sales/doctype/order/order.py", "shop/sales/doctype/order/order.js", "shop/www/order.html"]
)
def test_code_read_at_run_time_needs_a_restart_only(path: str) -> None:
    assert of(path) == Needs(restart=True)


def test_packages() -> None:
    assert of("pyproject.toml").packages
    assert of("yarn.lock") == Needs(assets=True, packages=True, restart=True)


def test_code_a_migration_calls_is_found_through_imports() -> None:
    files = {
        "shop/hooks.py": 'after_migrate = ["shop.install.after_migrate"]\n',
        "shop/install.py": "from .setup import fields\n",
        "shop/setup/__init__.py": "",
        "shop/setup/fields.py": "def make():\n    from shop.sales.names import NAMES\n",
        "shop/sales/names.py": "NAMES = ()\n",
        "shop/sales/other.py": "",
    }
    for path in ("shop/install.py", "shop/setup/fields.py", "shop/sales/names.py"):
        assert of(path, files=files).migration is Answer.UNSURE, path
    assert of("shop/sales/other.py", files=files).migration is Answer.NO


def test_code_another_app_names_for_its_migration_counts() -> None:
    hooks = migration_hooks("till", reader({"till/hooks.py": 'after_migrate = "shop.sales.sync.run"'}))
    assert hooks == ("shop.sales.sync.run",)
    files = {"shop/sales/sync.py": ""}
    assert of("shop/sales/sync.py", files=files, called=hooks).migration is Answer.UNSURE
    assert of("shop/sales/sync.py", files=files).migration is Answer.NO


def test_hooks_that_cannot_be_read_make_every_python_file_unsure() -> None:
    broken = {"shop/hooks.py": "after_migrate = ["}
    assert migration_hooks("shop", reader(broken)) is None
    assert of("shop/sales/other.py", files=broken).migration is Answer.UNSURE


def test_files_with_conflict_marks_are_named() -> None:
    files = {"shop/a.py": "<<<<<<< HEAD\nx = 1\n=======\nx = 2\n>>>>>>> 1234567 (fix)\n", "shop/b.py": "x = 1\n"}
    assert of("shop/a.py", "shop/b.py", files=files).unresolved == ("shop/a.py",)


def test_the_strongest_answer_wins_when_changes_are_combined() -> None:
    both = of("shop/patches.txt") | of("shop/public/a.js")
    assert (both.migration, both.assets, both.restart) == (Answer.YES, True, True)
    assert (of("shop/hooks.py") | of("shop/patches.txt")).migration is Answer.YES
    assert of("shop/hooks.py", "shop/patches.txt").migration is Answer.YES
    assert of() == Needs()


@pytest.mark.parametrize("unread", ["shop/sales/other.py", "shop/install.py", "shop/hooks.py"])
def test_python_that_is_not_read_counts_as_needing_a_migration(unread: str) -> None:
    files = {"shop/hooks.py": 'after_migrate = "shop.install.run"\n', "shop/install.py": "", "shop/sales/other.py": ""}

    def read(path: str) -> str | None:
        if path == unread:
            raise NotRead
        return files.get(path)

    assert needs("shop", ["shop/sales/other.py"], read).migration is Answer.UNSURE
    assert needs("shop", ["shop/public/js/large.js"], read) == Needs(assets=True, restart=True)


def test_python_nested_too_deeply_counts_as_needing_a_migration() -> None:
    files = {"shop/hooks.py": 'after_migrate = "shop.install.run"\n', "shop/install.py": "x = " + "-" * 100_000 + "1\n"}
    assert of("shop/sales/other.py", files=files).migration is Answer.UNSURE
