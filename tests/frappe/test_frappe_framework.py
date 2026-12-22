"""Frappe as a framework of the panel: what it says about itself, and that nobody is offered it yet."""

from __future__ import annotations

import pytest

from sudoo import frameworks
from sudoo.config import FRAPPE_SERVICES, STAGES, Settings
from sudoo.frameworks import frappe
from sudoo.frameworks.frappe import FrappeFramework
from sudoo.frameworks.frappe.layout import layout


def test_nobody_is_offered_it_yet(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(frameworks.UnknownFramework, match="Frappe is not offered"):
        frameworks.for_new("frappe")
    assert frameworks.for_new("odoo").manifest.id == "odoo"
    assert not FrappeFramework(Settings(frappe_enabled=True)).offered()
    # once an instance can be made, the setting decides
    monkeypatch.setattr(frappe, "CREATABLE", True)
    assert FrappeFramework(Settings(frappe_enabled=True)).offered()
    assert not FrappeFramework(Settings()).offered()


def test_its_versions_are_a_setting() -> None:
    assert FrappeFramework(Settings()).versions() == ["15", "16"]
    assert FrappeFramework(Settings(frappe_versions="16")).versions() == ["16"]
    assert FrappeFramework(Settings()).version_of({"FRAPPE_VERSION": "16"}) == "16"
    assert FrappeFramework(Settings()).edition_of({"FRAPPE_VERSION": "16"}) is None


def test_the_manifest_names_the_services_every_instance_has() -> None:
    named = FrappeFramework.manifest.services
    assert named[0] == "proxy"  # the one visitors reach
    assert set(named) <= set(FRAPPE_SERVICES)
    every = [
        {one.name for one in layout(Settings(**{f"frappe_workers_{stage}": workers}), stage, "image").services if not one.once}
        for stage in STAGES for workers in ("one", "split")
    ]  # fmt: skip
    assert set(named) == set.intersection(*every)


def test_only_images_that_can_be_downloaded_are_named() -> None:
    config = Settings(frappe_database_image="mariadb:12.3")
    assert [image.reference for image in FrappeFramework(config).images("16")] == [
        "mariadb:12.3", config.frappe_cache_image,
    ]  # fmt: skip
