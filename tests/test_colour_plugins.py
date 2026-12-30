"""Colour plugins (colour_plugins/): what the format refuses, that a package holds data only, installing without a
restart, which one shows, together with a visual effect, and each person's own choice."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from typing import Any

import pytest

from conftest import RESTARTS
from fake_hub import FakeHub, Listing, make_package
from sudoo import colour_plugins, plugin_manager, visual_effects
from sudoo.colour_plugins.format import ColoursRefused, parse
from sudoo.config import live
from sudoo.storage import storage
from test_marketplace import Client, hub, install  # noqa: F401 - hub is a fixture
from test_visual_effects import WINTER
from test_visual_effects import publish as publish_effect

PACK = Path(__file__).resolve().parent.parent / "web/src/demo/backend/colours/evening-glow.json"
EVENING, OCEAN = "com.sudoo.colours-evening-glow", "com.sudoo.colours-ocean"


def pack(**changes: Any) -> dict[str, Any]:
    return {**json.loads(PACK.read_text(encoding="utf-8")), **changes}


def package(plugin_id: str, colours: Any, *, version: str = "1.0.0", extra: Any = None, **manifest: Any) -> bytes:
    """A colour plugin's .sudoo package: a manifest without entry points, the description, and `extra` files."""
    about = {
        "id": plugin_id,
        "name": "Colours",
        "version": version,
        "sdk_version": ">=0.1.0",
        "min_sudoo_version": "0.1.0",
        "type": "colours",
        "description": "Colours made for the tests.",
        **manifest,
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("manifest.json", json.dumps(about))
        archive.writestr("README.md", "Colours")
        if colours is not None:
            archive.writestr("assets/colours.json", json.dumps(colours))
        for name, content in (extra or {}).items():
            archive.writestr(name, content)
    return buffer.getvalue()


def publish(fake: FakeHub, plugin_id: str = EVENING, **changes: Any) -> Listing:
    return fake.publish(Listing(plugin_id, "Colours", versions={"1.0.0": package(plugin_id, pack(**changes))}))


def session(client: Client) -> dict[str, Any]:
    found: dict[str, Any] = client[0].get("/api/v1/session").get_json()["data"]
    return found


def showing(client: Client) -> str | None:
    shown = session(client)["colours"]["showing"]
    return shown["id"] if shown else None


# ---------------------------------------------------------------- the format


def test_the_first_pack_is_accepted_as_it_is() -> None:
    raw = PACK.read_bytes()
    assert parse(raw) == json.loads(raw)


THEME = {"tint": 0.5, "glow": 0.5, "button": 0.5, "glass": 0.5}


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"format": 2}, "is not a format this panel reads"),
        ({"css": "body{}"}, "unknown fields: css"),
        ({"name": {"en": "Evening"}}, "lacks ar"),
        ({"name": {"en": "a\nb", "ar": "a"}}, "must be a text"),
        ({"accent": "red"}, "must be a colour such as"),
        ({"accent": "#12345"}, "must be a colour such as"),
        ({"accent": "var(--negative)"}, "must be a colour such as"),
        ({"accent": "#123456;}"}, "must be a colour such as"),
        ({"place": "left"}, "must be one of start, center, end"),
        ({"dark": {**THEME, "tint": 1.01}}, "dark.tint must be a number from 0 to 1"),
        ({"dark": {**THEME, "glow": -0.1}}, "from 0 to 1"),
        ({"dark": {**THEME, "glass": "0.5"}}, "from 0 to 1"),
        ({"light": {**THEME, "button": True}}, "from 0 to 1"),
        ({"light": {**THEME, "shadow": "url(x)"}}, "unknown fields: shadow"),
        ({"light": {"tint": 0.5}}, "lacks button, glass, glow"),
        ({"light": []}, "must be an object"),
    ],
)
def test_a_description_that_is_not_exactly_right_is_refused(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(ColoursRefused, match=message):
        parse(json.dumps(pack(**changes)).encode())


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"{", "not valid JSON"),
        (b"[]", "must be an object"),
        (b'{"format": 1, "format": 1}', "names a field twice"),
        (b" " * 5000, "larger than 4 KB"),
        (PACK.read_bytes().replace(b"0.6", b"NaN", 1), "NaN is not a number"),
        (b"[" * 4000, "not valid JSON"),
    ],
)
def test_broken_files_are_refused(data: bytes, message: str) -> None:
    with pytest.raises(ColoursRefused, match=message):
        parse(data)


# ---------------------------------------------------------------- the package


def refusal(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as archive, pytest.raises(plugin_manager.PluginRefused) as refused:
        plugin_manager.check_package(archive, EVENING, "1.0.0")
    return str(refused.value)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"extra": {"assets/style.css": "1"}}, "data only; the package also contains 'assets/style.css'"),
        ({"extra": {"assets/effect.json": "{}"}}, "assets/effect.json"),
        ({"extra": {"assets/a.png": "1"}}, "assets/a.png"),
        ({"extra": {"src/colours.py": "1"}}, "src/colours.py"),
        ({"extra": {"index.html": "1"}, "icon": "index.html"}, "index.html"),
        ({"entry_points": {"sudoo.mailers": {"a": "b:C"}}}, "must not have entry_points"),
        ({"permissions": ["docker"]}, "must not have permissions"),
    ],
)
def test_a_package_with_more_than_data_is_refused(hub: FakeHub, change: Any, message: str) -> None:  # noqa: F811
    assert message in refusal(package(EVENING, pack(), **change))


def test_a_package_without_a_good_description_is_refused(hub: FakeHub) -> None:  # noqa: F811
    assert "has no assets/colours.json" in refusal(package(EVENING, None))
    assert "cannot be used: colours.accent" in refusal(package(EVENING, pack(accent="red")))


# ---------------------------------------------------------------- installing and turning on


def test_turn_on_installs_shows_and_needs_no_restart(hub: FakeHub, admin: Client) -> None:  # noqa: F811
    publish(hub)
    assert session(admin)["colours"] == {"showing": None, "default": True}
    job = install(admin, EVENING, turn_on=True)
    assert job.status == "success", "".join(job.log)
    assert not plugin_manager.restart_pending() and not RESTARTS
    assert plugin_manager.allowed_ids() == set()
    assert session(admin)["colours"]["showing"] == {"id": EVENING, "colours": pack(), "dark": 100, "light": 100}
    listed = admin[0].get("/api/v1/plugins").get_json()["data"]
    assert [(p["id"], p["status"], p["restart_pending"]) for p in listed] == [(EVENING, "active", False)]


def test_installed_the_usual_way_it_stays_off(hub: FakeHub, admin: Client) -> None:  # noqa: F811
    web, headers = admin
    publish(hub)
    assert install(admin, EVENING).status == "success"
    assert showing(admin) is None
    assert web.post(f"/api/v1/plugins/{EVENING}/enable", json={}, headers=headers).status_code == 200
    assert showing(admin) == EVENING
    assert web.post(f"/api/v1/plugins/{EVENING}/disable", json={}, headers=headers).status_code == 200
    assert showing(admin) is None
    assert not plugin_manager.restart_pending()


def test_colours_and_an_effect_show_together(
    hub: FakeHub,  # noqa: F811
    admin: Client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(visual_effects, "today", lambda: "12-22")
    publish(hub)
    publish_effect(hub, WINTER, "winter")
    for plugin_id in (EVENING, WINTER):
        assert install(admin, plugin_id, turn_on=True).status == "success"
    assert showing(admin) == EVENING
    assert session(admin)["visual_effects"]["showing"]["id"] == WINTER


def test_a_plugin_with_code_cannot_be_turned_on_while_installing(hub: FakeHub, admin: Client) -> None:  # noqa: F811
    data = make_package("com.example.hello", "1.0.0", module="not_a_colour_plugin")
    hub.publish(Listing("com.example.hello", "Hello", versions={"1.0.0": data}))
    job = install(admin, "com.example.hello", turn_on=True)
    assert job.status == "failed" and "not a visual effect or a colour plugin" in "".join(job.log)


def test_the_last_one_turned_on_shows(hub: FakeHub, admin: Client) -> None:  # noqa: F811
    web, headers = admin
    for plugin_id in (EVENING, OCEAN):
        publish(hub, plugin_id)
        assert install(admin, plugin_id, turn_on=True).status == "success"

    def statuses() -> dict[str, str]:
        return {item["id"]: item["status"] for item in web.get("/api/v1/colours").get_json()["data"]}

    assert statuses() == {EVENING: "behind", OCEAN: "showing"}
    web.post(f"/api/v1/plugins/{OCEAN}/disable", json={}, headers=headers)
    assert statuses() == {EVENING: "showing", OCEAN: "off"}
    try:
        live.change({"colour_plugins": False})
        assert statuses() == {EVENING: "not_allowed", OCEAN: "off"}
        assert showing(admin) is None
    finally:
        live.change({"colour_plugins": None})


def test_strengths_are_apart_checked_and_survive_an_update(hub: FakeHub, admin: Client) -> None:  # noqa: F811
    web, headers = admin
    publish(hub)
    install(admin, EVENING, turn_on=True)
    path = f"/api/v1/colours/{EVENING}"
    for bad in ({}, {"dark": -1}, {"light": 151}, {"dark": True}, {"dark": "50"}, {"css": "x"}):
        assert web.patch(path, json=bad, headers=headers).status_code == 400, bad
    answer = web.patch(path, json={"light": 0}, headers=headers)
    assert (answer.get_json()["data"]["dark"], answer.get_json()["data"]["light"]) == (100, 0)
    assert install(admin, EVENING, turn_on=True).status == "success"
    shown = session(admin)["colours"]["showing"]
    assert (shown["dark"], shown["light"]) == (100, 0)
    assert web.patch(f"/api/v1/colours/{OCEAN}", json={"dark": 60}, headers=headers).status_code == 404
    try:
        live.change({"colour_plugins_dark": 40, "colour_plugins_light": 70})
        shown = session(admin)["colours"]["showing"]
        assert (shown["dark"], shown["light"]) == (40, 0)  # its own choice wins over the panel's usual one
    finally:
        live.change({"colour_plugins_dark": None, "colour_plugins_light": None})


def test_changed_files_stop_it(hub: FakeHub, admin: Client) -> None:  # noqa: F811
    publish(hub)
    install(admin, EVENING, turn_on=True)
    rec = colour_plugins.showing()
    assert rec is not None
    (plugin_manager.folder(rec) / "package/assets/colours.json").write_text("{}")
    plugin_manager.watch()
    assert (plugin_manager.record(EVENING) or {}).get("tampered") is True
    assert showing(admin) is None


def test_changing_needs_a_super_admin_and_everyone_sees_it(
    hub: FakeHub,  # noqa: F811
    admin: Client,
    operator: Client,
) -> None:
    publish(hub)
    install(admin, EVENING, turn_on=True)
    web, headers = operator
    assert web.patch(f"/api/v1/colours/{EVENING}", json={"dark": 50}, headers=headers).status_code == 403
    assert showing(operator) == EVENING


def test_the_catalogue_offers_colours_with_a_checked_preview(
    hub: FakeHub,  # noqa: F811
    admin: Client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from sudoo.hub import marketplace

    asked: list[dict[str, str]] = []
    items = [
        {"id": EVENING, "name": "Evening", "action": "install", "tier": "free", "colours": pack()},
        {"id": OCEAN, "name": "Ocean", "action": "buy", "tier": "paid", "colours": pack(css="x")},
        {"id": "../x", "name": "Bad", "action": "install"},
    ]

    def catalog(query: dict[str, str]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        asked.append(query)
        return items, {}

    monkeypatch.setattr(marketplace, "catalog", catalog)
    found = {item["id"]: item for item in admin[0].get("/api/v1/colours").get_json()["data"]}
    assert asked[0]["type"] == "colours"
    assert set(found) == {EVENING, OCEAN}
    assert found[EVENING]["colours"] == pack() and found[EVENING]["status"] == "available"
    assert found[OCEAN]["colours"] is None and found[OCEAN]["status"] == "marketplace"


# ---------------------------------------------------------------- each person's choice


def test_each_person_chooses_for_themselves(admin: Client, operator: Client) -> None:
    web, headers = operator
    try:
        for value in ("off", "on"):
            answer = web.put("/api/v1/account/preferences", json={"colours": value}, headers=headers)
            assert answer.get_json()["data"]["colours"] == value
        for bad in (True, "paused", "#ff0000"):
            assert web.put("/api/v1/account/preferences", json={"colours": bad}, headers=headers).status_code == 400
        assert "colours" not in admin[0].get("/api/v1/account/preferences").get_json()["data"]
    finally:
        for name in storage().all("account_preferences"):
            storage().delete("account_preferences", name)
