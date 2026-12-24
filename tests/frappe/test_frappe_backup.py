"""What a backup of a Frappe instance is made of."""

from __future__ import annotations

import pytest

from sudoo.config import Settings
from sudoo.frameworks.frappe import FrappeFramework
from sudoo.frameworks.frappe.backup import restored_keys
from sudoo.frameworks.update import Answer

FOLDER = "/home/frappe/frappe-bench/sites/site.internal/private/backups/panel-20261222-101500"


def test_only_the_configuration_is_secret() -> None:
    made = FrappeFramework(Settings()).backup("shop", "20261222-101500")
    assert [file.name for file in made.files if file.secret] == ["site_config.json"]
    assert [file.name for file in made.files if not file.secret] == [
        "database.sql.gz",
        "files.tar",
        "private-files.tar",
    ]


def test_every_file_is_written_where_it_is_fetched_and_removed_from() -> None:
    made = FrappeFramework(Settings()).backup("shop", "20261222-101500")
    assert {file.path for file in made.files} <= set(made.command)
    assert all(file.path == f"{FOLDER}/{file.name}" for file in made.files)
    assert made.clean_up == ("rm", "-rf", "--", FOLDER)


@pytest.mark.parametrize("stamp", ["", "../../x", "20261222-101500/.."])
def test_the_time_cannot_be_another_path(stamp: str) -> None:
    with pytest.raises(ValueError):
        FrappeFramework(Settings()).backup("shop", stamp)


def test_a_restore_takes_the_encryption_key_only() -> None:
    assert restored_keys('{"encryption_key": "K", "db_password": "P", "db_name": "d"}') == {"encryption_key": "K"}
    assert restored_keys('{"db_password": "P"}') == {} == restored_keys("[]")


def test_what_a_change_needs_is_asked_through_the_framework() -> None:
    found = FrappeFramework(Settings()).needs("shop", ["shop/patches.txt"], {"shop/hooks.py": ""}.get)
    assert found.migration is Answer.YES
