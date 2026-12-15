"""The interface layout (ui_layout.py): presentation rules a super admin sets for everyone or chosen roles, stored
with versions, exported and imported; never a change to what anyone may do. The API: test_ui_layout_api.py."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import pytest

from sudoo import roles, ui_layout
from sudoo.config import live
from sudoo.storage import storage


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    yield
    for collection in (ui_layout.COLLECTION, ui_layout.VERSIONS):
        for key in list(storage().all(collection)):
            storage().delete(collection, key)
    live.change(dict.fromkeys(live.overrides()))


def hide(target: str, who: Any = "everyone") -> dict[str, Any]:
    return {"target": target, "action": "hide", "roles": who}


# ---------------------------------------------------------------- the rules themselves


def test_a_good_rule_of_each_action_is_kept() -> None:
    rules = [
        hide("menu:/products"),
        {"target": "menu:/projects", "action": "rename", "value": {"en": "Clients", "ar": "العملاء"}, "roles": "everyone"},
        {"target": "area:overview", "action": "order", "value": ["overview:activity", "overview:summary"],
         "roles": ["viewer", "developer"]},
    ]  # fmt: skip
    kept, dropped = ui_layout.check_rules(rules)
    assert kept == rules and dropped == []


@pytest.mark.parametrize(
    "rule",
    [
        "menu:/products",
        {"target": "menu:/products", "action": "show", "roles": "everyone"},
        {"target": "Menu Products", "action": "hide", "roles": "everyone"},
        {"target": "menu:/products", "action": "hide", "roles": ["owner"]},
        {"target": "menu:/products", "action": "hide", "roles": []},
        {"target": "menu:/products", "action": "hide", "roles": "all"},
        {"target": "menu:/products", "action": "hide", "roles": "everyone", "extra": 1},
        {"target": "menu:/products", "action": "rename", "value": {"en": "<b>x</b>"}, "roles": "everyone"},
        {"target": "menu:/products", "action": "rename", "value": {"en": "x" * 61}, "roles": "everyone"},
        {"target": "menu:/products", "action": "rename", "value": {}, "roles": "everyone"},
        {"target": "menu:/products", "action": "rename", "value": {"fr": "x"}, "roles": "everyone"},
        {"target": "menu:/products", "action": "rename", "value": {"en": "  "}, "roles": "everyone"},
        {"target": "menu:/products", "action": "rename", "value": "Goods", "roles": "everyone"},
        {"target": "menu:/products", "action": "order", "value": ["menu:/projects"], "roles": "everyone"},
        {"target": "area:overview", "action": "hide", "roles": "everyone"},
        {"target": "area:overview", "action": "order", "value": "overview:summary", "roles": "everyone"},
        {"target": "area:overview", "action": "order", "value": ["not an id"], "roles": "everyone"},
        {"target": "menu:/products", "action": "hide", "value": "yes", "roles": "everyone"},
    ],
)
def test_a_bad_rule_is_refused(rule: Any) -> None:
    with pytest.raises(ui_layout.LayoutError):
        ui_layout.check_rules([rule])


def test_a_role_can_be_shown_what_everyone_else_has_hidden() -> None:
    shown = {"target": "menu:/products", "action": "hide", "value": False, "roles": ["admin"]}
    kept, _ = ui_layout.check_rules([hide("menu:/products"), shown])
    assert kept == [hide("menu:/products"), shown]
    assert ui_layout.effective(kept, "admin") == [shown]


def test_the_rules_must_be_a_list() -> None:
    with pytest.raises(ui_layout.LayoutError):
        ui_layout.check_rules({"rules": []})


def test_a_rename_is_plain_text_trimmed_and_limited_by_the_setting() -> None:
    rule = {"target": "menu:/products", "action": "rename", "value": {"en": "  Goods  "}, "roles": "everyone"}
    assert ui_layout.check_rules([rule])[0][0]["value"] == {"en": "Goods"}
    live.change({"ui_customisation_name_max": 4})
    with pytest.raises(ui_layout.LayoutError, match="4"):
        ui_layout.check_rules([rule])


@pytest.mark.parametrize("target", sorted(ui_layout.PROTECTED))
def test_protected_parts_cannot_be_hidden_or_renamed(target: str) -> None:
    rename = {"target": target, "action": "rename", "value": {"en": "Other"}, "roles": "everyone"}
    kept, dropped = ui_layout.check_rules([hide(target), rename])
    assert kept == [] and [d["rule"] for d in dropped] == [hide(target), rename]
    assert all("protected" in d["reason"] for d in dropped)


def test_a_group_holding_a_protected_item_can_be_renamed_but_not_hidden() -> None:
    rename = {"target": "menu-group:operations", "action": "rename", "value": {"en": "Ops"}, "roles": "everyone"}
    kept, dropped = ui_layout.check_rules([hide("menu-group:operations"), rename])
    assert kept == [rename] and len(dropped) == 1


def test_the_audit_log_the_customise_page_and_the_licence_are_protected() -> None:
    assert {"menu:/activity", "menu:/customise", "menu:/licence", "menu:/account"} <= ui_layout.PROTECTED


def test_the_same_target_action_and_roles_keeps_the_last_rule() -> None:
    first = {"target": "menu:/products", "action": "rename", "value": {"en": "A"}, "roles": ["viewer", "admin"]}
    last = {"target": "menu:/products", "action": "rename", "value": {"en": "B"}, "roles": ["admin", "viewer"]}
    other = {"target": "menu:/products", "action": "rename", "value": {"en": "C"}, "roles": ["viewer"]}
    assert ui_layout.check_rules([first, last, other])[0] == [last, other]
    # the repeated rule takes the place of the last one given
    assert ui_layout.check_rules([first, other, last])[0] == [other, last]


# ---------------------------------------------------------------- which rules apply to a role


def test_a_role_gets_the_rules_for_everyone_and_its_own() -> None:
    rules = [hide("menu:/products"), hide("menu:/help", ["viewer"]), hide("menu:/maintenance", ["admin"])]
    assert ui_layout.effective(rules, "viewer") == [hide("menu:/products"), hide("menu:/help", ["viewer"])]
    assert ui_layout.effective(rules, "admin") == [hide("menu:/products"), hide("menu:/maintenance", ["admin"])]


def test_a_rule_for_the_role_wins_over_one_for_everyone() -> None:
    everyone = {"target": "menu:/projects", "action": "rename", "value": {"en": "Work"}, "roles": "everyone"}
    viewers = {"target": "menu:/projects", "action": "rename", "value": {"en": "Sites"}, "roles": ["viewer"]}
    assert ui_layout.effective([viewers, everyone], "viewer") == [viewers]
    assert ui_layout.effective([viewers, everyone], "developer") == [everyone]


def test_clients_get_only_the_rules_aimed_at_clients_or_everyone() -> None:
    rules = [hide("portal:passes", ["client"]), hide("menu:/help", ["viewer"])]
    assert ui_layout.effective(rules, roles.CLIENT) == [hide("portal:passes", ["client"])]


# ---------------------------------------------------------------- storing, versions


def test_it_starts_with_no_rules_at_version_zero() -> None:
    assert ui_layout.current() == {"version": 0, "updated_by": None, "updated_at": None, "rules": []}


def test_each_save_is_a_new_version_with_who_and_when() -> None:
    saved, dropped = ui_layout.save([hide("menu:/products")], by="ada", expected=0)
    assert dropped == [] and saved["version"] == 1 and saved["updated_by"] == "ada" and saved["updated_at"]
    saved, _ = ui_layout.save([], by="bob", expected=1)
    assert saved["version"] == 2 and ui_layout.current()["rules"] == []
    history = ui_layout.versions()
    assert [(v["version"], v["updated_by"], v["change"], v["rules"]) for v in history] == [
        (2, "bob", "save", 0),
        (1, "ada", "save", 1),
    ]


def test_a_save_from_an_older_version_is_refused() -> None:
    ui_layout.save([hide("menu:/products")], by="ada", expected=0)
    with pytest.raises(ui_layout.Conflict):
        ui_layout.save([], by="bob", expected=0)


def test_reverting_brings_back_an_earlier_version_as_a_new_one() -> None:
    ui_layout.save([hide("menu:/products")], by="ada", expected=0)
    ui_layout.save([hide("menu:/help")], by="ada", expected=1)
    reverted = ui_layout.revert(1, by="bob")
    assert reverted["version"] == 3 and reverted["rules"] == [hide("menu:/products")]
    assert reverted["updated_by"] == "bob" and ui_layout.versions()[0]["updated_at"] == reverted["updated_at"]
    assert ui_layout.versions()[0]["change"] == "revert:1"
    with pytest.raises(LookupError, match="99"):
        ui_layout.revert(99, by="bob")


def test_reset_goes_back_to_the_default_as_a_new_version() -> None:
    ui_layout.save([hide("menu:/products")], by="ada", expected=0)
    reset = ui_layout.reset(by="bob")
    assert reset["rules"] == [] and reset["version"] == 2 and ui_layout.versions()[0]["change"] == "reset"
    assert reset["updated_by"] == "bob"


def test_only_the_configured_number_of_versions_is_kept() -> None:
    live.change({"ui_customisation_versions": 3})
    for n in range(5):
        ui_layout.save([hide(f"menu:/p{n}")], by="ada", expected=n)
    assert [v["version"] for v in ui_layout.versions()] == [5, 4, 3]


def test_a_layout_beyond_the_size_limit_is_refused() -> None:
    live.change({"ui_customisation_max_kb": 4})
    rules = [hide(f"menu:/page-number-{n}") for n in range(100)]
    with pytest.raises(ui_layout.TooLarge):
        ui_layout.save(rules, by="ada", expected=0)


def test_switched_off_no_rule_applies() -> None:
    ui_layout.save([hide("menu:/products")], by="ada", expected=0)
    assert ui_layout.for_role("viewer") == {"version": 1, "rules": [hide("menu:/products")], "enabled": True}
    live.change({"ui_customisation": False})
    assert ui_layout.for_role("viewer") == {"version": 1, "rules": [], "enabled": False}


# ---------------------------------------------------------------- export and import


def test_an_export_reads_back_as_the_same_rules() -> None:
    rules = [hide("menu:/products"), hide("overview:activity", ["viewer"])]
    ui_layout.save(rules, by="ada", expected=0)
    exported = ui_layout.export()
    assert exported["schema"] == ui_layout.SCHEMA and exported["kind"] == ui_layout.KIND
    assert exported["version"] == 1
    assert ui_layout.read_import(json.loads(json.dumps(exported))) == (rules, [])


@pytest.mark.parametrize(
    "document",
    [
        [],
        {"kind": "something-else", "schema": 1, "rules": []},
        {"kind": "sudoo-ui-layout", "schema": 99, "rules": []},
        {"kind": "sudoo-ui-layout", "schema": 1},
        {"kind": "sudoo-ui-layout", "schema": 1, "rules": [{"target": "menu:/x", "action": "grant", "roles": "everyone"}]},
        {"kind": "sudoo-ui-layout", "schema": 1, "rules": [
            {"target": "menu:/x", "action": "rename", "value": {"en": "<script>alert(1)</script>"}, "roles": "everyone"}]},
    ],
)  # fmt: skip
def test_a_bad_import_is_refused(document: Any) -> None:
    with pytest.raises(ui_layout.LayoutError):
        ui_layout.read_import(document)


def test_an_import_beyond_the_size_limit_is_refused() -> None:
    live.change({"ui_customisation_max_kb": 4})
    document = {"kind": ui_layout.KIND, "schema": 1, "rules": [hide(f"menu:/page-number-{n}") for n in range(100)]}
    with pytest.raises(ui_layout.TooLarge):
        ui_layout.read_import(document)


def test_a_file_of_another_schema_says_which() -> None:
    with pytest.raises(ui_layout.LayoutError, match="schema [(]99[)]"):
        ui_layout.read_import({"kind": ui_layout.KIND, "schema": 99, "rules": []})


def test_an_import_drops_rules_on_protected_parts_and_says_so() -> None:
    document = {"kind": ui_layout.KIND, "schema": 1, "rules": [hide("menu:/activity"), hide("menu:/products")]}
    rules, dropped = ui_layout.read_import(document)
    assert rules == [hide("menu:/products")] and dropped[0]["rule"] == hide("menu:/activity")


def test_an_import_applies_as_a_new_version_whatever_the_version_now() -> None:
    ui_layout.save([hide("menu:/help")], by="ada", expected=0)
    document = {"kind": ui_layout.KIND, "schema": 1, "rules": [hide("menu:/activity"), hide("menu:/products")]}
    saved, dropped = ui_layout.apply_import(document, by="bob")
    assert saved["version"] == 2 and saved["updated_by"] == "bob" and saved["rules"] == [hide("menu:/products")]
    assert len(dropped) == 1 and ui_layout.versions()[0]["change"] == "import"


# ---------------------------------------------------------------- who may change it


def test_only_super_admins_hold_the_right_by_default() -> None:
    assert ui_layout.PERMISSION in roles.permissions("super_admin")
    for role in ("admin", "maintainer", "developer", "viewer", "member", "client"):
        assert ui_layout.PERMISSION not in roles.permissions(role)


def test_the_setting_can_give_the_right_to_administrators_and_switching_off_takes_it_from_everyone() -> None:
    live.change({"ui_customisation_roles": "admins"})
    assert ui_layout.PERMISSION in roles.permissions("admin")
    assert ui_layout.PERMISSION not in roles.permissions("maintainer")
    live.change({"ui_customisation": False})
    assert ui_layout.PERMISSION not in roles.permissions("super_admin")
    assert ui_layout.PERMISSION not in roles.permissions("admin")
