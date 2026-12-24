"""Which apps of a Frappe instance a push updates, and the code it brings."""

from __future__ import annotations

from dataclasses import replace

import pytest

from sudoo import frameworks
from sudoo.config import Settings
from sudoo.core.jobs import Job
from sudoo.frameworks.frappe import FrappeFramework, code, follow
from sudoo.frameworks.frappe.apps import App
from sudoo.repos import github

FRAPPE = App("frappe", "https://github.com/frappe/frappe", "version-16", "a" * 40)
ERPNEXT = App("erpnext", "https://github.com/frappe/erpnext", "version-16", "b" * 40)
SHOP = App("shop", "https://github.com/Team/shop", "main", "c" * 40)
TAX = App("tax", "https://github.com/team/tax", "v1.2.0", "d" * 40)  # at a release
PAYMENTS = App("payments", "https://github.com/frappe/payments", "version-16", "e" * 40)
APPS = (FRAPPE, ERPNEXT, PAYMENTS, SHOP, TAX)


@pytest.fixture(autouse=True)
def access(monkeypatch: pytest.MonkeyPatch) -> None:
    """The panel has a key of its own for everything of Team, and for Frappe's repositories too."""
    own = {"team/shop", "team/tax", "frappe/frappe", "frappe/erpnext"}
    monkeypatch.setattr(github, "access_via", lambda rid: "deploy-key" if rid in own else "public")


def names(env: dict[str, str] | None = None, **settings: str) -> list[str]:
    framework = FrappeFramework(Settings(**settings))
    return [app["name"] for app in framework.followed({code.APPS: code.to_env(APPS), **(env or {})})]


def test_apps_the_panel_has_its_own_access_to_are_followed() -> None:
    assert names() == ["shop"]


def test_the_default_can_be_changed() -> None:
    assert names(frappe_follow_default="branches") == ["payments", "shop"]
    assert names(frappe_follow_default="none") == []


def test_the_mark_of_an_app_goes_before_the_default() -> None:
    assert names({follow.FOLLOW: "payments=on"}) == ["payments", "shop"]
    assert names({follow.FOLLOW: "shop=off"}) == []
    assert names({follow.FOLLOW: "shop=on"}, frappe_follow_default="none") == ["shop"]
    assert names({follow.FOLLOW: "shop=maybe,,=on,gone=on"}) == ["shop"]  # what cannot be read is no mark


def test_frappe_erpnext_and_releases_are_never_followed() -> None:
    marks = {follow.FOLLOW: "frappe=on,erpnext=on,tax=on"}
    assert names(marks) == ["shop"]
    assert names(marks, frappe_follow_default="branches") == ["payments", "shop"]


def test_an_address_that_is_not_on_github_is_not_the_panels_own() -> None:
    env = {code.APPS: code.to_env([FRAPPE, replace(SHOP, url="https://git.example.com/team/shop")])}
    assert FrappeFramework(Settings()).followed(env) == []


def test_a_push_moves_the_followed_apps_only(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[App, ...]] = []
    monkeypatch.setattr(code, "_commit_of", lambda app, settings: "f" * 40)
    monkeypatch.setattr(code, "_between", lambda job, old, new, version, settings: seen.append(new))
    env = {code.APPS: code.to_env(APPS), "FRAPPE_VERSION": "16"}
    framework = FrappeFramework(Settings())
    framework.pushed_code(Job("t", "t", "t", "t"), "one", env)
    framework.new_code(Job("t", "t", "t", "t"), "one", env)
    pushed, by_hand = ({app.name for app in new if app.commit == "f" * 40} for new in seen)
    assert pushed == {"shop"}
    assert by_hand == {"frappe", "erpnext", "payments", "shop"}  # as before


def test_a_push_brings_nothing_when_no_app_is_followed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(code, "_commit_of", lambda app, settings: pytest.fail("asked for"))
    env = {code.APPS: code.to_env(APPS), follow.FOLLOW: "shop=off", "FRAPPE_VERSION": "16"}
    assert FrappeFramework(Settings()).pushed_code(Job("t", "t", "t", "t"), "one", env) is None


def test_a_copy_keeps_the_marks() -> None:
    env = {code.APPS: code.to_env(APPS), "FRAPPE_VERSION": "16", "FRAPPE_IMAGE": "x:1"}
    framework = FrappeFramework(Settings())
    assert framework.same_code({**env, follow.FOLLOW: "shop=off"}).values[follow.FOLLOW] == "shop=off"
    assert follow.FOLLOW not in framework.same_code(env).values


def test_only_frappe_says_what_a_push_updates() -> None:
    assert frameworks.named("frappe").supports("push_updates")
    assert not frameworks.named("odoo").supports("push_updates")
    assert frameworks.named("odoo").followed({}) == []
