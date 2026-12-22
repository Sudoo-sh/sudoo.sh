"""Frappe as a framework of the panel: what it says about itself, and that nobody is offered it yet."""

from __future__ import annotations

from sudoo import frameworks
from sudoo.config import FRAPPE_SERVICES, STAGES, Settings
from sudoo.frameworks.frappe import FrappeFramework
from sudoo.frameworks.frappe.layout import layout


def test_the_panel_does_not_offer_it() -> None:
    assert "frappe" not in frameworks.installed()


def test_its_versions_are_a_setting() -> None:
    assert FrappeFramework(Settings()).versions() == ["15", "16"]
    assert FrappeFramework(Settings(frappe_versions="16")).versions() == ["16"]
    assert FrappeFramework(Settings()).version_of({"FRAPPE_VERSION": "16"}) == "16"
    assert FrappeFramework(Settings()).edition_of({"FRAPPE_VERSION": "16"}) is None


def test_the_manifest_names_every_service_that_stays() -> None:
    named = FrappeFramework.manifest.services
    assert named[0] == "proxy"  # the one visitors reach
    assert set(named) == set(FRAPPE_SERVICES) - {"setup"}  # the setup ends by itself
    for stage in STAGES:
        assert set(layout(Settings(), stage, "image").names) - {"setup"} <= set(named)
