"""The safe copy of a Frappe site (frameworks/frappe/copying.py): its SQL runs here on SQLite, on the tables of
test_frappe_staging.py."""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

import pytest
from tests.frappe.test_frappe_staging import copy as copy

from sudoo.config import Settings
from sudoo.core.jobs import JobError
from sudoo.frameworks.copies import SafeCopy
from sudoo.frameworks.frappe import FrappeFramework
from sudoo.frameworks.frappe.copying import safe_copy, written
from sudoo.frameworks.frappe.layout import COPYING, layout

SECRETS = {"site_config.json": json.dumps({"encryption_key": "K", "db_password": "P", "max_file_size": 5})}


class Database:
    """Answers as the copy's services do."""

    def __init__(self, db: sqlite3.Connection) -> None:
        self.db, self.sites, self.redis = db, "_abc\n", "OK\n"
        self.emptied: list[str] = []
        db.isolation_level = None

    def ask(self, service: str, command: tuple[str, ...], text: str) -> str:
        if service != "db":
            assert command == ("redis-cli", "flushall")
            self.emptied.append(service)
            return self.redis
        if "information_schema" in text:
            return self.sites
        assert command[-1] == "_abc"
        assert "MYSQL_PWD" in command[2] and "--password" not in command[2]
        rows: list[Any] = []
        for one in re.split(r";\n", text):
            one = one.replace("START TRANSACTION", "BEGIN")
            rows += self.db.execute(one).fetchall()
        return "".join("\t".join(map(str, row)) + "\n" for row in rows)


@pytest.fixture
def database(copy: sqlite3.Connection) -> Database:
    return Database(copy)


def made(stage: str = "staging", apps: tuple[str, ...] = ("frappe", "erpnext"), **settings: Any) -> SafeCopy:
    return safe_copy(apps, stage, "20270101-120000", SECRETS, Settings(**settings))


@pytest.mark.parametrize("stage", ["staging", "development"])
def test_a_copy_is_cleaned_and_checked(database: Database, stage: str) -> None:
    copied = made(stage)
    done = copied.clean(database.ask)
    assert "Switch off webhooks" in done and "Switch off server scripts" in done
    one = lambda text: database.db.execute(text).fetchone()[0]  # noqa: E731
    assert one("SELECT SUM(enabled) FROM tabWebhook") == 0
    assert one("SELECT SUM(enable_outgoing) FROM `tabEmail Account`") == 0
    assert one("SELECT COUNT(*) FROM __Auth WHERE encrypted = 1") == 0
    assert one("SELECT MIN(disabled) FROM `tabServer Script`") == 1
    copied.check(database.ask)
    assert database.emptied == ["queue", "cache"]


def test_one_thing_that_is_on_again_stops_the_copy(database: Database) -> None:
    copied = made()
    copied.clean(database.ask)
    database.db.execute("UPDATE tabWebhook SET enabled = 1 WHERE name = 'one'")
    with pytest.raises(JobError) as raised:
        copied.check(database.ask)
    assert raised.value.hint == "This is still on: Switch off webhooks."


def test_a_queue_that_is_not_emptied_stops_the_copy(database: Database) -> None:
    copied = made()
    copied.clean(database.ask)
    database.redis = "ERR\n"
    with pytest.raises(JobError, match="could not be made safe"):
        copied.check(database.ask)


@pytest.mark.parametrize("sites", ["", "_abc\n_def\n", "a b\n"])
def test_a_database_that_is_not_clear_stops_the_copy(database: Database, sites: str) -> None:
    database.sites = sites
    with pytest.raises(JobError, match="could not be made safe"):
        made().clean(database.ask)


def test_an_unknown_version_of_an_app_stops_the_copy_before_anything_is_cleaned(database: Database) -> None:
    database.db.execute("DELETE FROM tabDocField WHERE parent = 'Webhook' AND fieldname = 'enabled'")
    with pytest.raises(JobError, match="does not know this version of an app"):
        made().clean(database.ask)
    assert database.db.execute("SELECT COUNT(*) FROM __Auth WHERE encrypted = 1").fetchone() == (1,)


def test_productions_configuration_and_key_stay_with_it() -> None:
    copied = made()
    [(service, step)] = copied.configure
    assert service == "web" and json.loads(step.stdin) == {"max_file_size": 5, "mute_emails": 1, "pause_scheduler": 1}
    assert len(copied.restore.steps) == 1 and "K" not in copied.restore.steps[0].stdin
    kept = made(frappe_staging_keep="secrets")
    assert "encryption_key" in kept.configure[0][1].stdin and len(kept.restore.steps) == 3
    # a timed job runs in a development copy only when the settings of that stage say so
    assert (
        json.loads(made("development", frappe_scheduler_development=True).configure[0][1].stdin)["pause_scheduler"] == 0
    )


def test_apps_the_panel_does_not_know_are_said() -> None:
    assert made().notes == ()
    [note] = made(apps=("frappe", "shop", "hrms")).notes
    assert "hrms, shop" in note
    [note] = made(frappe_staging_keep="webhooks,email").notes
    assert note == "Left as in production (FRAPPE_STAGING_KEEP): email, webhooks."


def test_the_values_are_written_into_the_sql() -> None:
    assert written(("SET a = %s, b = %s, c = %s", ("it's \\", 1, None))) == "SET a = 'it''s \\\\', b = 1, c = NULL"
    with pytest.raises(ValueError, match="values are missing"):
        written(("a = %s", ()))


@pytest.mark.parametrize("stage", ["development", "staging", "production"])
def test_a_copy_that_is_not_safe_has_no_way_out(tmp_path: Any, stage: str) -> None:
    settings = Settings(frappe_staging_outgoing=True)
    values = dict.fromkeys(FrappeFramework(settings).inputs, "1")
    networks = {network.name: network.internal for network in layout(settings, stage, values, tmp_path).networks}
    assert networks == {"instance": True, "visitors": False}
    values[COPYING] = ""
    networks = {network.name: network.internal for network in layout(settings, stage, values, tmp_path).networks}
    assert networks == {"instance": False}


def test_a_copy_has_the_code_of_production() -> None:
    env = {
        "FRAPPE_VERSION": "16", "FRAPPE_IMAGE": "image:1",
        "FRAPPE_APPS": json.dumps([{"name": "frappe", "url": "https://github.com/frappe/frappe", "ref": "v16.68.0",
                                    "commit": "a" * 40}]),
    }  # fmt: skip
    framework = FrappeFramework(Settings())
    code = framework.same_code(env)
    assert code.image == "image:1" and code.values == {k: env[k] for k in ("FRAPPE_VERSION", "FRAPPE_APPS")}
    # a new site without apps: the data brings them
    assert "--install-app" not in str(framework.installation({**env, COPYING: "shop"}, "p").steps)
