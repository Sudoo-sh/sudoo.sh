"""A staging copy of production is made harmless before anything of it runs. The SQL runs here on SQLite, on tables
shaped like Frappe's."""

from __future__ import annotations

import sqlite3
from typing import Any

import pytest

from sudoo.config import Settings
from sudoo.frameworks.frappe.staging import (
    FIELDS_QUERY,
    KEEPABLE,
    CannotClean,
    Cleaning,
    Phase,
    Step,
    Turn,
    plan,
    site_config,
)  # fmt: skip


def steps(**settings: Any) -> list[Step]:
    return list(plan(Settings(**settings)))


def ids(**settings: Any) -> list[str]:
    return [step.id for step in steps(**settings)]


def test_the_order() -> None:
    order = [list(Phase).index(step.phase) for step in steps()]
    assert order == sorted(order)
    names = ids()
    for earlier, later in [("stop", "restore"), ("close_network", "restore"), ("empty_queue", "restore"),
                           ("site_config", "restore"), ("restore", "secrets"), ("sign_ins", "check"),
                           ("password", "check"), ("check", "start")]:  # fmt: skip
        assert names.index(earlier) < names.index(later)
    assert names[-1] == "start"


def test_everything_that_reaches_out_is_off_by_default() -> None:
    assert {"secrets", "email", "notifications", "webhooks", "automations", "payments", "integrations",
            "sign_ins"} <= set(ids())  # fmt: skip
    assert "open_network" not in ids()
    assert "personal_data" not in ids()
    # nothing leaves the network, so scripts can be tested
    assert "scripts" not in ids()


def test_an_open_network_switches_scripts_off_and_opens_only_after_the_check() -> None:
    names = ids(frappe_staging_outgoing=True)
    assert "scripts" in names
    assert names.index("close_network") < names.index("check") < names.index("open_network") < names.index("start")


@pytest.mark.parametrize("name", KEEPABLE)
def test_each_part_can_be_left_on(name: str) -> None:
    assert name in ids(frappe_staging_outgoing=True)
    assert set(ids(frappe_staging_outgoing=True)) - set(
        ids(frappe_staging_outgoing=True, frappe_staging_keep=name)
    ) == {name}


def test_the_configuration_leaves_production_behind() -> None:
    production = {"encryption_key": "K", "mail_server": "smtp.example.com", "db_password": "P", "s3_secret": "S",
                  "max_file_size": 5}  # fmt: skip
    assert site_config(production, Settings()) == {"max_file_size": 5, "mute_emails": 1, "pause_scheduler": 1}
    kept = site_config(production, Settings(frappe_staging_keep="secrets,email", frappe_scheduler_staging=True))
    assert kept == {"max_file_size": 5, "mute_emails": 0, "pause_scheduler": 0, "encryption_key": "K"}


# ------------------------------------------------------------------ on a database


@pytest.fixture
def copy() -> sqlite3.Connection:
    """A restored copy in which everything the plan knows is on and has a secret."""
    db = sqlite3.connect(":memory:")
    everything = plan(Settings(frappe_staging_outgoing=True, frappe_staging_mask_personal_data=True))
    db.execute("CREATE TABLE tabDocType (name)")
    db.execute("CREATE TABLE tabDocField (parent, parenttype, fieldname)")
    db.execute("CREATE TABLE tabSingles (doctype, field, value)")
    db.execute("CREATE TABLE tabSessions (sid)")
    db.execute("INSERT INTO tabSessions VALUES ('s')")
    db.execute("CREATE TABLE __Auth (doctype, name, fieldname, password, encrypted)")
    db.execute("INSERT INTO __Auth VALUES ('User', 'a', 'password', 'hash', 0), ('Any App', 'x', 'token', 'T', 1)")
    fields: dict[str, set[str]] = {}
    single: set[str] = set()
    for step in everything:
        for action in step.actions:
            if isinstance(action, Turn):
                fields.setdefault(action.doctype, set()).update(action.values)
                single |= {action.doctype} if action.single else set()
            elif doctype := getattr(action, "doctype", None):
                fields.setdefault(doctype, set())
    for doctype, names in fields.items():
        db.execute("INSERT INTO tabDocType VALUES (?)", (doctype,))
        db.executemany("INSERT INTO tabDocField VALUES (?, 'DocType', ?)", [(doctype, name) for name in names])
        if doctype in single:
            db.executemany("INSERT INTO tabSingles VALUES (?, ?, 'live')", [(doctype, name) for name in names])
        else:
            columns = ", ".join(f"`{name}`" for name in ["name", *sorted(names)])
            db.execute(f"CREATE TABLE `tab{doctype}` ({columns})")
            for record in ("one", "two"):
                values = [record, *[f"live {record}"] * len(names)]
                db.execute(f"INSERT INTO `tab{doctype}` VALUES ({', '.join('?' * len(values))})", values)
    for name in ("api_key", "mobile_no"):  # as in Frappe
        db.execute(f"CREATE UNIQUE INDEX {name} ON tabUser ({name})")
    return db


def run(db: sqlite3.Connection, statement: tuple[str, tuple[Any, ...]]) -> list[Any]:
    sql, values = statement
    return db.execute(sql.replace("%s", "?"), values).fetchall()


def cleaning(db: sqlite3.Connection) -> Cleaning:
    return Cleaning(db.execute(FIELDS_QUERY).fetchall())


def left_on(db: sqlite3.Connection, todo: list[Step]) -> set[str]:
    clean = cleaning(db)
    return {step.id for step in todo for check in clean.checks(step) if run(db, check) != [(0,)]}


def test_the_checks_fail_before_the_cleaning_and_pass_after_it(copy: sqlite3.Connection) -> None:
    todo = [
        step for step in steps(frappe_staging_outgoing=True, frappe_staging_mask_personal_data=True) if step.actions
    ]
    assert left_on(copy, todo) == {step.id for step in todo}
    for step in todo:
        for statement in cleaning(copy).statements(step):
            run(copy, statement)
    assert left_on(copy, todo) == set()


def test_what_matters_most_is_off_in_the_database(copy: sqlite3.Connection) -> None:
    for step in steps():
        for statement in cleaning(copy).statements(step):
            run(copy, statement)
    assert copy.execute("SELECT enabled FROM tabWebhook").fetchall() == [(0,), (0,)]
    assert copy.execute("SELECT COUNT(*) FROM `tabEmail Queue`").fetchone() == (0,)
    assert copy.execute("SELECT enable_outgoing, enable_incoming FROM `tabEmail Account`").fetchall() == [
        (0, 0),
        (0, 0),
    ]
    assert copy.execute("SELECT doctype, fieldname FROM __Auth").fetchall() == [("User", "password")]
    assert copy.execute("SELECT value FROM tabSingles WHERE doctype = 'PayPal Settings' AND field = 'paypal_sandbox'")\
        .fetchall() == [("1",)]  # fmt: skip
    assert copy.execute("SELECT mobile_no FROM tabCustomer").fetchall() == [
        ("live one",),
        ("live two",),
    ]  # masking is off


def test_one_thing_switched_on_again_fails_the_check(copy: sqlite3.Connection) -> None:
    todo = [step for step in steps() if step.actions]
    for step in todo:
        for statement in cleaning(copy).statements(step):
            run(copy, statement)
    copy.execute("INSERT INTO tabWebhook (name, enabled) VALUES ('new', 1)")
    copy.execute("DELETE FROM tabSingles WHERE doctype = 'LDAP Settings'")
    assert left_on(copy, todo) == {"webhooks", "sign_ins"}


def test_apps_that_are_not_installed_are_skipped(copy: sqlite3.Connection) -> None:
    copy.execute("DELETE FROM tabDocType WHERE name = 'Stripe Settings'")
    copy.execute("DELETE FROM tabDocField WHERE parent = 'Stripe Settings'")
    payments = next(step for step in steps() if step.id == "payments")
    clean = cleaning(copy)
    assert not [sql for sql, _ in (*clean.statements(payments), *clean.checks(payments)) if "Stripe" in sql]


def test_a_field_that_has_gone_stops_the_copy(copy: sqlite3.Connection) -> None:
    copy.execute("DELETE FROM tabDocField WHERE parent = 'Webhook' AND fieldname = 'enabled'")
    webhooks = next(step for step in steps() if step.id == "webhooks")
    with pytest.raises(CannotClean, match="Webhook has no enabled"):
        cleaning(copy).statements(webhooks)


def test_an_empty_database_is_not_a_clean_copy() -> None:
    with pytest.raises(CannotClean):
        Cleaning([])
