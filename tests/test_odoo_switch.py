"""ODOO_ENABLED: whether new instances can be made with Odoo. On, as every panel is, nothing changes. Off, nothing new
is made with it where a person asks, and what exists goes on in full. Odoo or ERPNext always stays on."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from typing import Any

import pytest
from flask.testing import FlaskClient

from sudoo import background, frameworks, projects
from sudoo.config import NOTHING_OFFERED, LiveSettings, Settings, live, settings
from sudoo.core import jobs
from sudoo.core.jobs import Job
from sudoo.frameworks.odoo import OdooFramework
from sudoo.instances import operations, store
from sudoo.sales import demo_instance

Client = tuple[FlaskClient, dict[str, str]]
OFF = {"odoo_enabled": False, "frappe_enabled": True}
BACK = {"odoo_enabled": None, "frappe_enabled": None}
NEW = {"version": "18.0", "edition": "community", "name": "shop"}


@pytest.fixture(autouse=True)
def both_as_they_were() -> Iterator[None]:
    yield
    live.change(BACK)


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[dict[str, Any]]]:
    found: list[dict[str, Any]] = []

    def start(name: str, action: str, kind: str, fn: Any, plan: dict[str, Any], **more: Any) -> Job:
        store.release_ports(plan["ports"])
        found.append(plan)
        return Job(name, action, kind, more["user"])

    monkeypatch.setattr(jobs, "start", start)
    before = {one["id"] for one in projects.all_projects()}
    yield found
    for one in projects.all_projects():
        if one["id"] not in before:
            projects.remove(one["id"])


@pytest.fixture
def nothing_of_odoo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(OdooFramework, "needed", lambda self: False)
    monkeypatch.setattr(store, "names", lambda: [])


def shown(client: Client) -> dict[str, Any]:
    return {one["key"]: one for one in client[0].get("/api/v1/settings").json["data"]}


def patch(client: Client, **values: Any) -> Any:
    return client[0].patch("/api/v1/settings", json=values, headers=client[1])


def test_it_is_on_and_every_panel_stays_as_it_is(admin: Client) -> None:
    assert Settings().odoo_enabled is True and frameworks.for_new("odoo").offered()
    assert frameworks.not_offered() is None and frameworks.has_use()
    assert admin[0].get("/api/v1/session").json["data"]["odoo"] == {"offered": True, "shown": True}


def test_odoo_or_erpnext_stays_on(admin: Client) -> None:
    refused = patch(admin, odoo_enabled=False)
    assert (refused.status_code, refused.json["detail"]) == (400, NOTHING_OFFERED)
    assert patch(admin, **OFF).status_code == 200
    assert patch(admin, frappe_enabled=False).status_code == 400
    reset = admin[0].delete("/api/v1/settings/frappe_enabled", headers=admin[1])  # .env has it off
    assert reset.status_code == 400
    assert (settings.odoo_enabled, settings.frappe_enabled) == (False, True)
    assert patch(admin, odoo_enabled=True, frappe_enabled=False).status_code == 200
    assert (settings.odoo_enabled, settings.frappe_enabled) == (True, False)


def test_both_off_in_env_counts_odoo_as_on_and_says_so(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    monkeypatch.setenv("ODOO_ENABLED", "false")
    monkeypatch.setenv("FRAPPE_ENABLED", "false")
    monkeypatch.setenv("MANAGER_DIR", str(tmp_path))
    panel = LiveSettings()
    assert panel.odoo_enabled is True and panel.problems()["odoo_enabled"] == NOTHING_OFFERED
    panel.change({"frappe_enabled": True})  # turning ERPNext on does not turn off the Odoo that was shown as on
    assert (panel.odoo_enabled, panel.frappe_enabled) == (True, True)
    monkeypatch.setenv("FRAPPE_ENABLED", "true")
    assert LiveSettings().env.odoo_enabled is False  # what an install for ERPNext only writes


def test_switched_off_nothing_new_is_made_with_it(admin: Client, started: list[Any]) -> None:
    client, headers = admin
    live.change(OFF)
    before = len(projects.all_projects())
    asked = (
        ("/instances", NEW),
        ("/instances", {**NEW, "repo": "https://github.com/acme/never-seen"}),
        ("/projects", {"kind": "plain", "name": "Shop", "odoo_version": "18.0"}),
        ("/projects", {"repository": "acme/never-seen", "odoo_version": "18.0"}),
        ("/projects/from-odoosh", {"repository": "acme/never-seen", "odoo_version": "18.0"}),
    )
    for path, body in asked:
        answer = client.post(f"/api/v1{path}", json=body, headers=headers)
        assert (answer.status_code, answer.json["detail"]) == (409, frameworks.not_offered()), path
    assert not started and len(projects.all_projects()) == before
    for source in ("plain", "product"):
        with pytest.raises(demo_instance.DemoSourceError, match="does not offer Odoo"):
            demo_instance.check(source, {}, {"name": "admin1", "role": "admin"})
    assert not {"plain", "product"} & set(demo_instance.options_for({"name": "admin1", "role": "admin"})["sources"])
    listed = client.get("/api/v1/frameworks").json["data"]
    assert [one["id"] for one in listed if one["offered"]] == ["frappe"]


def test_what_exists_goes_on_in_full(admin: Client, started: list[Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """A project that is there gets its instances, and a creation does not ask again: it may be a branch's, a preview's,
    a restore test's or an upgrade's."""
    ours = projects.create_plain(name="Ours", odoo_version="18.0", user="admin1")
    live.change(OFF)
    answer = admin[0].post("/api/v1/instances", json={**NEW, "project": ours["id"]}, headers=admin[1])
    assert answer.status_code == 202, answer.json
    assert [plan["project"] for plan in started] == [ours["id"]]
    assert frameworks.has_use()  # its pages and settings stay

    class Reached(Exception):
        pass

    def reached(*_: Any) -> None:
        raise Reached

    monkeypatch.setattr(operations, "_own_admin_password", reached)
    with pytest.raises(Reached):
        operations._create(Job("shop", "Create", "create", "admin1"), started[0])


def test_where_nothing_of_odoo_exists_its_settings_step_back(admin: Client, nothing_of_odoo: None) -> None:
    everything = set(shown(admin))
    assert set(OdooFramework.own_settings) <= everything  # offered: all of them, as before
    live.change(OFF)
    left = shown(admin)
    assert not set(OdooFramework.own_settings) & set(left) and left["odoo_enabled"]["value"] is False
    assert {"idle_hours", "odoo_root", "daily_backups"} <= set(left)
    assert admin[0].get("/api/v1/session").json["data"]["odoo"] == {"offered": False, "shown": False}
    assert "odoo" not in [one["id"] for one in admin[0].get("/api/v1/frameworks").json["data"]]


def test_no_image_is_downloaded_ahead_for_new_instances(nothing_of_odoo: None, monkeypatch: pytest.MonkeyPatch) -> None:
    assert len(background.odoo_images_in_use()) == 1  # the newest version offered
    pulled: list[str] = []

    class Once(threading.Event):
        def wait(self, timeout: float | None = None) -> bool:
            if timeout == background.PREPULL_CHECK_SECONDS:
                raise StopIteration
            return True

    monkeypatch.setattr(background, "_PREPULL_NOW", Once())
    monkeypatch.setattr(background, "prepull_images", lambda: pulled.append("pulled"))
    monkeypatch.setattr(background, "refresh_odoo_images", lambda: None)
    try:
        live.change({"prepull_images": True})
        for values, times in ((BACK, 1), (OFF, 1), (BACK, 2)):
            live.change(values)
            with pytest.raises(StopIteration):
                background._prepull_images()
            assert len(pulled) == times
        live.change(OFF)
        assert background.odoo_images_in_use() == []
    finally:
        live.change({"prepull_images": None})
