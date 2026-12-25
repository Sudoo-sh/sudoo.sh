"""Which apps of a Frappe instance a push updates, and the code it brings."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

import pytest

from sudoo import frameworks
from sudoo.config import Settings
from sudoo.core.jobs import Job, JobError
from sudoo.frameworks.frappe import FrappeFramework, code, follow
from sudoo.frameworks.frappe.apps import App
from sudoo.repos import github, guarded_git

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


ENV = {code.APPS: code.to_env(APPS), "FRAPPE_VERSION": "16"}


class Repositories:
    """What the repositories' branches are at, for a look that builds nothing."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.at = {SHOP.url: {"main": SHOP.commit}, PAYMENTS.url: {"version-16": "9" * 40}}
        self.asked: list[tuple[str, Sequence[str]]] = []
        monkeypatch.setattr(guarded_git, "options", lambda url, listed="": ("guarded", listed))

    def heads(self, url: str, options: Sequence[str]) -> tuple[dict[str, str], str | None, str | None]:
        self.asked.append((url, options))
        return (self.at[url], None, None) if url in self.at else ({}, None, "not reached")

    def target(self, env: dict[str, str] | None = None) -> str | None:
        return FrappeFramework(Settings(frappe_app_allowed_hosts="git.lan")).pushed_target(
            {**ENV, **(env or {})}, self.heads
        )


def test_a_look_says_which_code_a_push_brings_without_building(monkeypatch: pytest.MonkeyPatch) -> None:
    found = Repositories(monkeypatch)
    assert found.target() is None  # what it runs already; payments, which is not followed, has a new commit
    assert found.asked == [(SHOP.url, ("guarded", "git.lan"))]  # never without the rules for addresses people typed
    found.at[SHOP.url] = {"main": "f" * 40}
    first = found.target()
    assert first and first == found.target()
    found.at[SHOP.url] = {"main": "8" * 40}
    assert found.target() not in (None, first)


def test_nothing_is_brought_while_a_followed_branch_cannot_be_read(monkeypatch: pytest.MonkeyPatch) -> None:
    """Else the check would start an update every few minutes that has to fail."""
    found = Repositories(monkeypatch)
    marks = {follow.FOLLOW: "payments=on"}
    assert found.target(marks)
    found.at[SHOP.url] = {"other": "f" * 40}
    assert found.target(marks) is None
    del found.at[SHOP.url]
    assert found.target(marks) is None

    def refused(url: str, listed: str = "") -> tuple[str, ...]:
        raise JobError("the address may not be asked")

    monkeypatch.setattr(guarded_git, "options", refused)
    assert found.target(marks) is None


def test_the_look_and_the_update_name_the_same_code(monkeypatch: pytest.MonkeyPatch) -> None:
    found = Repositories(monkeypatch)
    found.at[SHOP.url] = {"main": "f" * 40}
    monkeypatch.setattr(code, "_commit_of", lambda app, settings: "f" * 40)
    monkeypatch.setattr(code.images, "ensure", lambda *args: "image:1")
    named: list[str] = []

    def wanted(target: str, go: bool = True) -> bool:
        named.append(target)
        return go

    framework, job = FrappeFramework(Settings()), Job("t", "t", "t", "t")
    new = framework.pushed_code(job, "one", ENV, wanted)
    assert new is not None and [new.target] == named == [found.target()]
    # a code that is not wanted is never built
    monkeypatch.setattr(code.images, "ensure", lambda *args: pytest.fail("built"))
    assert framework.pushed_code(job, "one", ENV, lambda target: wanted(target, go=False)) is None
    monkeypatch.setattr(code, "_commit_of", lambda app, settings: SHOP.commit)
    assert framework.pushed_code(job, "one", ENV, lambda target: pytest.fail("nothing is new")) is None


def test_somebody_chooses_which_apps_are_followed() -> None:
    framework = FrappeFramework(Settings())
    assert framework.followable(ENV) == ["payments", "shop"]  # not Frappe, ERPNext or one at a release
    chosen = framework.choose_followed({**ENV, follow.FOLLOW: "shop=off"}, {"payments": True})
    assert chosen == {follow.FOLLOW: "payments=on,shop=off"}
    assert names(framework.choose_followed(ENV, {"shop": False})) == []
    for app, why in (("erpnext", "never"), ("tax", "release"), ("gone", "no app gone")):
        with pytest.raises(JobError, match=why):
            framework.choose_followed(ENV, {app: True})


def test_a_copy_keeps_the_marks() -> None:
    env = {code.APPS: code.to_env(APPS), "FRAPPE_VERSION": "16", "FRAPPE_IMAGE": "x:1"}
    framework = FrappeFramework(Settings())
    assert framework.same_code({**env, follow.FOLLOW: "shop=off"}).values[follow.FOLLOW] == "shop=off"
    assert follow.FOLLOW not in framework.same_code(env).values


def test_only_frappe_says_what_a_push_updates() -> None:
    assert frameworks.named("frappe").supports("push_updates")
    assert not frameworks.named("odoo").supports("push_updates")
    assert frameworks.named("odoo").followed({}) == []
