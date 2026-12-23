"""The list of apps and the image it is built into."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from sudoo.frameworks.frappe.apps import (
    App,
    Recipe,
    app_list,
    apps_json,
    build_args,
    image_key,
    image_ref,
    newest_release,
)

FRAPPE = App("frappe", "https://github.com/frappe/frappe", "v16.68.0", "a" * 40)
ERPNEXT = App("erpnext", "https://github.com/frappe/erpnext", "v16.64.0", "b" * 40)
SHOP = App("shop", "https://git.example.com/team/shop", "main", "c" * 40)
RECIPE = Recipe("v5.0.0+f16")


def test_frappe_comes_first_and_the_others_keep_their_order() -> None:
    assert [app.name for app in app_list([SHOP, FRAPPE, ERPNEXT])] == ["frappe", "shop", "erpnext"]


def test_a_list_without_frappe_or_with_an_app_twice_is_refused() -> None:
    with pytest.raises(ValueError, match="no frappe"):
        app_list([ERPNEXT])
    with pytest.raises(ValueError, match="more than once: erpnext"):
        app_list([FRAPPE, ERPNEXT, ERPNEXT])


def test_the_key_is_the_same_for_the_same_code() -> None:
    key = image_key(RECIPE, [FRAPPE, ERPNEXT, SHOP])
    assert key == image_key(RECIPE, [SHOP, ERPNEXT, FRAPPE])
    assert key == image_key(RECIPE, [FRAPPE, ERPNEXT, replace(SHOP, ref="staging")])


def test_the_key_changes_with_any_commit_the_recipe_and_its_base() -> None:
    apps = [FRAPPE, ERPNEXT, SHOP]
    keys = {
        image_key(RECIPE, apps),
        image_key(Recipe("v5.0.1+f16"), apps),
        image_key(Recipe("v5.0.0+f16", base="sha256:1"), apps),
        image_key(RECIPE, apps[:2]),
        *(image_key(RECIPE, [*apps[:n], replace(apps[n], commit="d" * 40), *apps[n + 1 :]]) for n in range(3)),
    }
    assert len(keys) == 7


def test_the_build_gets_a_new_cache_bust_for_new_code() -> None:
    before = build_args(RECIPE, [FRAPPE, SHOP])
    after = build_args(RECIPE, [FRAPPE, replace(SHOP, commit="d" * 40)])
    assert before["CACHE_BUST"] != after["CACHE_BUST"]
    assert before["FRAPPE_BRANCH"] == "v16.68.0"
    assert image_ref(RECIPE, [FRAPPE, SHOP]).split(":")[1] in before["CACHE_BUST"]


def test_the_build_reads_the_apps_from_the_panels_copies() -> None:
    assert json.loads(apps_json([FRAPPE, ERPNEXT, SHOP], "/copies")) == [
        {"url": "/copies/erpnext", "branch": "v16.64.0"},
        {"url": "/copies/shop", "branch": "main"},
    ]


def test_the_newest_release_is_found_by_number() -> None:
    tags = ["v16.9.0", "v16.10.1", "v16.10.0", "v17.0.0", "v16.11.0-beta.1", "version-16", "v15.200.0"]
    assert newest_release(tags, "16") == "v16.10.1"
    assert newest_release(tags, "14") is None


@pytest.mark.parametrize(
    "change",
    [{"commit": "abc123"}, {"commit": "main"}, {"url": "http://git.example.com/shop"},
     {"url": "https://user:pass@git.example.com/shop"}, {"url": "git@github.com:a/b"}, {"ref": "--upload-pack=x"},
     {"ref": ""}, {"ref": "a..b"}, {"name": "../shop"}],
)  # fmt: skip
def test_an_app_must_name_an_exact_commit_and_a_plain_address(change: dict[str, str]) -> None:
    with pytest.raises(ValueError):
        replace(SHOP, **change)
