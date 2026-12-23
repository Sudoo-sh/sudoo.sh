"""Frappe as a framework of the panel: what it says about itself, and that nobody is offered it yet."""

from __future__ import annotations

import pytest

from sudoo import frameworks
from sudoo.config import FRAPPE_SERVICES, STAGES, Settings
from sudoo.frameworks import frappe
from sudoo.frameworks.frappe import FrappeFramework
from sudoo.frameworks.frappe.layout import CACHE_IMAGE, DB_IMAGE, IMAGE, PORT
from sudoo.instances import resources, store
from sudoo.web.v1 import resources as resources_api


def test_nobody_is_offered_it_yet(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(frameworks.UnknownFramework, match="ERPNext is not offered"):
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


def test_the_manifest_names_the_services_every_instance_has(monkeypatch: pytest.MonkeyPatch) -> None:
    named = FrappeFramework.manifest.services
    assert named[0] == "proxy"  # the one visitors reach
    every = []
    for stage in STAGES:
        monkeypatch.setattr(resources, "stage_of", lambda name, stage=stage: stage)
        for workers in ("one", "split"):
            framework = FrappeFramework(Settings(**{f"frappe_workers_{stage}": workers}))
            found = framework.services("shop", dict.fromkeys((IMAGE, DB_IMAGE, CACHE_IMAGE, PORT), "1")).services
            assert {one.name for one in found} <= set(FRAPPE_SERVICES)
            every.append({one.name for one in found if not one.once})
    assert set(named) == set.intersection(*every)


def test_only_images_that_can_be_downloaded_are_named() -> None:
    config = Settings(frappe_database_image="mariadb:12.3")
    assert [image.reference for image in FrappeFramework(config).images("16")] == [
        "mariadb:12.3", config.frappe_cache_image,
    ]  # fmt: skip


def test_an_instance_without_erpnext_is_called_frappe() -> None:
    framework = FrappeFramework(Settings())
    assert (framework.manifest.id, framework.manifest.name) == ("frappe", "ERPNext")
    assert framework.name_with(["frappe", "erpnext", "shop"]) == "ERPNext"
    assert framework.name_with(["frappe", "shop"]) == "Frappe"
    assert framework.name_of({"FRAPPE_VERSION": "16"}) == "Frappe"
    facts = resources_api.runtime("frappe", "16", None, None, ["frappe", "erpnext"])["runtime"]
    assert (facts["framework"], facts["name"]) == ("frappe", "ERPNext")
    assert resources_api.runtime("frappe", "16", None, None, ["frappe"])["runtime"]["name"] == "Frappe"


def test_a_project_is_called_after_its_instances(monkeypatch: pytest.MonkeyPatch) -> None:
    apps = {"books": ["frappe", "erpnext"], "shop": ["frappe", "shop"], "site": ["frappe"]}
    monkeypatch.setattr(store, "exists", lambda name: name in apps)
    monkeypatch.setattr(store, "read_env", lambda name: {"FRAMEWORK": "frappe", "NAME": name})
    monkeypatch.setattr(FrappeFramework, "apps_of", lambda self, env: [{"name": app} for app in apps[env["NAME"]]])
    said = {
        names: frameworks.title_among("frappe", names)
        for names in [("shop", "site"), ("books",), ("books", "shop"), (), ("being-created",)]
    }
    assert list(said.values()) == ["Frappe", "ERPNext", "ERPNext", "ERPNext", "ERPNext"]
    assert frameworks.title_among("odoo", ["books"]) == "Odoo"
