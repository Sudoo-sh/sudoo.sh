"""Visual effects (visual_effects/): what the format refuses, that a package holds data only, installing without a
restart, who may turn one on, which one shows, and each person's own choice."""

from __future__ import annotations

import copy
import json
import struct
import zipfile
import zlib
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from conftest import RESTARTS
from fake_hub import FakeHub, Listing, make_package
from sudoo import plugin_manager, visual_effects
from sudoo.config import live
from sudoo.core import jobs
from sudoo.storage import storage
from sudoo.visual_effects import format as effect_format
from sudoo.visual_effects.format import EffectRefused, Limits, check, check_png, in_season, parse
from test_marketplace import Client, hub, install  # noqa: F401 - hub is a fixture

PACKS = Path(__file__).resolve().parent.parent / "web/src/demo/backend/effects"
OLD_WINTER = PACKS.parents[2] / "test/effects/winter-1.0.0.json"  # before snow could get deeper or be played with
WINTER, AUTUMN = "com.sudoo.effects-winter", "com.sudoo.effects-autumn"


def pack(name: str) -> dict[str, Any]:
    found: dict[str, Any] = json.loads((PACKS / f"{name}.json").read_text(encoding="utf-8"))
    return found


def chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def png(width: int = 8, height: int = 8, *extra: bytes) -> bytes:
    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    rows = b"".join(b"\0" + b"\xff\xff\xff\x80" * width for _ in range(height))
    parts = [chunk(b"IHDR", header), *extra, chunk(b"IDAT", zlib.compress(rows)), chunk(b"IEND", b"")]
    return b"\x89PNG\r\n\x1a\n" + b"".join(parts)


def package(plugin_id: str, effect: Any, version: str = "1.0.0", **files: Any) -> bytes:
    """An effect's .sudoo package: a manifest without entry points, the description, and `files`."""
    import io

    manifest = {
        "id": plugin_id,
        "name": "An effect",
        "version": version,
        "sdk_version": ">=0.1.0",
        "min_sudoo_version": "0.1.0",
        "type": "effect",
        "description": "An effect made for the tests.",
        **files.pop("manifest", {}),
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
        archive.writestr("README.md", "An effect")
        if effect is not None:
            archive.writestr("assets/effect.json", json.dumps(effect))
        for name, content in files.get("extra", {}).items():
            archive.writestr(name, content)
    return buffer.getvalue()


def publish(fake: FakeHub, plugin_id: str, name: str, **kwargs: Any) -> Listing:
    return fake.publish(Listing(plugin_id, name, versions={"1.0.0": package(plugin_id, pack(name), **kwargs)}))


def refusal(plugin_id: str, data: bytes) -> str:
    import io

    with zipfile.ZipFile(io.BytesIO(data)) as archive, pytest.raises(plugin_manager.PluginRefused) as refused:
        plugin_manager.check_package(archive, plugin_id, "1.0.0")
    return str(refused.value)


@pytest.fixture
def midwinter(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[str], None]]:
    """The day the panel thinks it is: 22 December, until the test sets another."""
    day = ["12-22"]
    monkeypatch.setattr(visual_effects, "today", lambda: day[0])
    yield lambda value: day.__setitem__(0, value)


# ---------------------------------------------------------------- the format


@pytest.mark.parametrize("path", [PACKS / "winter.json", PACKS / "autumn.json", OLD_WINTER], ids=lambda p: p.name)
def test_the_official_packs_are_accepted_as_they_are(path: Path) -> None:
    raw = path.read_bytes()
    assert parse(raw, Limits()) == json.loads(raw)


def _set(path: str, value: Any) -> Callable[[dict[str, Any]], None]:
    def change(effect: dict[str, Any]) -> None:
        target: Any = effect
        *way, last = [int(p) if p.isdigit() else p for p in path.split(".")]
        for step in way:
            target = target[step]
        target[last] = value

    return change


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (_set("format", 2), "is not a format this panel reads"),
        (_set("format", True), "is not a format this panel reads"),
        (_set("script", "alert(1)"), "unknown fields: script"),
        (_set("particles.0.css", "x"), "unknown fields: css"),
        (_set("growth.sheen.light.url", "x"), "unknown fields: url"),
        (_set("name", {"en": "Winter"}), "lacks ar"),
        (_set("name.en", "a\nb"), "must be a text"),
        (_set("name.en", "x" * 61), "must be a text"),
        (_set("particles", []), "1 to 4 kinds"),
        (_set("particles.0.shape", "confetti"), "must be one of"),
        (_set("particles.0.size", [2, 49]), "from 0.5 to 48"),
        (_set("particles.0.size", [9, 2]), "lower number"),
        (_set("particles.0.size", 4), r"\[lowest, highest\]"),
        (_set("particles.0.speed", [18, 5000]), "from 2 to 1200"),
        (_set("particles.0.speed", ["18", 20]), "must be a number"),
        (_set("particles.0.density", True), "must be a number"),
        (_set("particles.0.density", 161), "Too many particles"),
        (_set("particles.0.image", "a.png"), 'goes with the shape "image"'),
        (_set("particles.0.colours.dark", ["red"]), "colour such as"),
        (_set("particles.0.colours.dark", ["url(//x)"]), "colour such as"),
        (_set("particles.0.colours.dark", []), "1 to 6 colours"),
        (_set("settle.on", 1), "true or false"),
        (_set("settle.height", 40), "from 1 to 12"),
        (_set("settle.deep", {"height": 24}), "effect.settle.deep lacks minutes"),
        (_set("settle.deep.height", 41), "from 4 to 40"),
        (_set("settle.deep.height", True), "must be a number"),
        (_set("settle.deep.minutes", 0), "from 1 to 240"),
        (_set("settle.deep.minutes", 241), "from 1 to 240"),
        (_set("settle.deep.speed", 2), "unknown fields: speed"),
        (_set("settle.deep.height", 4), "must not be lower than effect.settle.height"),
        (_set("settle.look", "pieces"), 'goes with the look "layer"'),
        (_set("settle.on", False), "effect.play needs effect.settle.deep"),
        (_set("play.brush", 1), "true or false"),
        (_set("play.fight", True), "unknown fields: fight"),
        (_set("play", True), "must be an object"),
        (_set("play.balls", False), "effect.play.snowman needs effect.play.balls"),
        (_set("growth.corners", ["top-end", "top-end"]), "repeat a corner"),
        (_set("growth.corners", ["middle"]), "must be one of"),
        (_set("growth.corners", [["top-end"]]), "1 or 2 corners"),
        (_set("growth.rim.dark.strength", 1.1), "from 0 to 1"),
        (_set("dates.from", "02-30"), "MM-DD"),
        (_set("dates.from", "2026-12-01"), "MM-DD"),
    ],
)
def test_the_format_refuses(change: Callable[[dict[str, Any]], None], message: str) -> None:
    effect = pack("winter")
    change(effect)
    with pytest.raises(EffectRefused, match=message):
        check(effect, Limits())


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (b"{", "not valid JSON"),
        (b"\xff\xfe", "not valid JSON"),
        (b"[" * 9000, "not valid JSON"),
        (b"[]", "must be an object"),
        (b'{"format": 1, "format": 1}', "names a field twice"),
        (b'{"format": NaN}', "not a number the format allows"),
        (b" " * (effect_format.MAX_BYTES + 1), "larger than 16 KB"),
    ],
)
def test_text_that_is_not_a_plain_description_is_refused(raw: bytes, message: str) -> None:
    with pytest.raises(EffectRefused, match=message):
        parse(raw, Limits())


def test_particles_of_every_layer_count_together() -> None:
    effect = pack("winter")
    effect["particles"] = [{**effect["particles"][0], "density": 60} for _ in range(3)]
    with pytest.raises(EffectRefused, match="Too many particles: 180"):
        check(effect, Limits(density=160))
    assert check(effect, Limits(density=180))


def test_play_needs_deep_snow_and_both_are_optional() -> None:
    effect = pack("winter")
    del effect["settle"]["deep"]
    with pytest.raises(EffectRefused, match="effect.play needs effect.settle.deep"):
        check(effect, Limits())
    effect["play"] = {"brush": False}  # nothing is allowed: nothing is needed
    assert check(effect, Limits())
    del effect["play"]
    assert check(effect, Limits())
    effect = pack("winter")
    effect["play"] = {"brush": True}
    assert check(effect, Limits())["play"] == {"brush": True}


def test_a_layer_needs_colours_and_a_growth_needs_something_to_draw() -> None:
    effect = pack("winter")
    del effect["settle"]["colours"]
    with pytest.raises(EffectRefused, match="needed for a layer"):
        check(effect, Limits())
    effect = pack("winter")
    effect["growth"] = {"on": True}
    with pytest.raises(EffectRefused, match="has no sheen"):
        check(effect, Limits())


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"<svg xmlns='http://www.w3.org/2000/svg'/>", "not a PNG picture"),
        (b"GIF89a", "not a PNG picture"),
        (png(257, 8), "257 x 8 pixels"),
        (png(0, 8), "0 x 8 pixels"),
        (png()[:-6], "cut short"),
        (png() + b"<script>", "not one complete PNG"),
        (png().replace(b"IDAT", b"IDAX"), "does not need"),
        (png(8, 8, chunk(b"acTL", b"\0" * 8)), "does not need"),
        (png(8, 8, chunk(b"tEXt", b"a\0b")), "does not need"),
        (png()[:-13] + b"\0" + png()[-12:], "cut short|damaged|does not need"),
        (b"\x89PNG\r\n\x1a\n", "not one complete PNG"),
        (png(8, 8, chunk(b"IHDR", b"\0" * 13)), "not a PNG picture"),
        (png() + b"\0" * 70000, "larger than 64 KB"),
    ],
)
def test_files_that_are_not_one_small_still_picture_are_refused(data: bytes, message: str) -> None:
    with pytest.raises(EffectRefused, match=message):
        check_png("a.png", data, Limits())


def test_a_small_picture_is_accepted() -> None:
    check_png("a.png", png(256, 256), Limits())


@pytest.mark.parametrize(
    ("day", "shown"),
    [("11-30", False), ("12-01", True), ("12-31", True), ("01-01", True), ("02-28", True), ("03-01", False)],
)
def test_dates_may_pass_the_new_year(day: str, shown: bool) -> None:
    assert in_season({"from": "12-01", "to": "02-28"}, day) is shown


def test_dates_within_a_year_and_no_dates() -> None:
    assert in_season({"from": "09-22", "to": "11-30"}, "10-05")
    assert not in_season({"from": "09-22", "to": "11-30"}, "12-05")
    assert in_season(None, "07-01")


# ---------------------------------------------------------------- the package


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"extra": {"assets/effect.js": "1"}}, "data only; the package also contains 'assets/effect.js'"),
        ({"extra": {"assets/style.css": "1"}}, "assets/style.css"),
        ({"extra": {"src/effect.py": "1"}}, "src/effect.py"),
        ({"extra": {"pyproject.toml": "1"}}, "pyproject.toml"),
        ({"extra": {"assets/unused.png": png()}}, "assets/unused.png"),
        ({"extra": {"index.html": "1"}, "manifest": {"icon": "index.html"}}, "index.html"),
        ({"manifest": {"entry_points": {"sudoo.mailers": {"a": "b:C"}}}}, "must not have entry_points"),
        ({"manifest": {"permissions": ["docker"]}}, "must not have permissions"),
    ],
)
def test_a_package_with_more_than_data_is_refused(
    hub: FakeHub,  # noqa: F811
    change: dict[str, Any],
    message: str,
) -> None:
    assert message in refusal(WINTER, package(WINTER, pack("winter"), **change))


def test_a_package_without_a_description_or_a_named_picture_is_refused(hub: FakeHub) -> None:  # noqa: F811
    assert "has no assets/effect.json" in refusal(WINTER, package(WINTER, None))
    effect = pack("winter")
    layer = {k: v for k, v in effect["particles"][0].items() if k != "colours"}
    effect["particles"] = [{**layer, "shape": "image", "image": "a.png"}]
    assert "a.png is not in the package" in refusal(WINTER, package(WINTER, effect))
    assert "not a PNG picture" in refusal(WINTER, package(WINTER, effect, extra={"assets/a.png": b"<svg/>"}))


def test_code_plugins_still_need_entry_points(hub: FakeHub) -> None:  # noqa: F811
    assert "declares no entry points" in refusal(
        "com.example.hello", make_package("com.example.hello", "1.0.0", manifest={"entry_points": {}})
    )


# ---------------------------------------------------------------- installing and turning on


def test_turn_on_installs_shows_and_needs_no_restart(
    hub: FakeHub, admin: Client, midwinter: Callable[[str], None]  # noqa: F811
) -> None:
    web, _ = admin
    publish(hub, WINTER, "winter")
    assert web.get("/api/v1/session").get_json()["data"]["visual_effects"] == {"showing": None, "default": True}
    assert web.get("/api/v1/visual-effects/current").status_code == 404
    job = install(admin, WINTER, turn_on=True)
    assert job.status == "success", "".join(job.log)
    assert not plugin_manager.restart_pending() and not RESTARTS
    assert plugin_manager.allowed_ids() == set()
    shown = web.get("/api/v1/session").get_json()["data"]["visual_effects"]["showing"]
    assert shown == {"id": WINTER, "revision": "1.0.0-100", "play": True}
    now = web.get("/api/v1/visual-effects/current").get_json()["data"]
    assert now["effect"]["name"]["ar"] == "الشتاء"
    assert now["limits"] == {"particles": 220, "frame_ms": 4, "min_fps": 30, "snow": 34, "balls": 14, "grains": 700}
    listed = web.get("/api/v1/plugins").get_json()["data"]
    assert [(p["id"], p["status"], p["restart_pending"]) for p in listed] == [(WINTER, "active", False)]


def test_an_effect_installed_the_usual_way_stays_off(
    hub: FakeHub, admin: Client, midwinter: Callable[[str], None]  # noqa: F811
) -> None:
    web, headers = admin
    publish(hub, WINTER, "winter")
    assert install(admin, WINTER).status == "success"
    assert visual_effects.showing() is None
    assert web.post(f"/api/v1/plugins/{WINTER}/enable", json={}, headers=headers).status_code == 200
    assert (visual_effects.showing() or {}).get("id") == WINTER
    assert web.post(f"/api/v1/plugins/{WINTER}/disable", json={}, headers=headers).status_code == 200
    assert visual_effects.showing() is None
    assert not plugin_manager.restart_pending()


def test_only_an_effect_can_be_installed_with_turn_on(hub: FakeHub, admin: Client) -> None:  # noqa: F811
    hub.publish(
        Listing(
            "com.example.hello",
            "Hello",
            versions={"1.0.0": make_package("com.example.hello", "1.0.0", module="not_an_effect_plugin")},
        )
    )
    job = install(admin, "com.example.hello", turn_on=True)
    assert job.status == "failed" and "not a visual effect" in "".join(job.log)
    assert plugin_manager.record("com.example.hello") is None


def test_dates_always_and_the_last_one_turned_on(
    hub: FakeHub, admin: Client, midwinter: Callable[[str], None]  # noqa: F811
) -> None:
    web, headers = admin
    for plugin_id, name in ((WINTER, "winter"), (AUTUMN, "autumn")):
        publish(hub, plugin_id, name)
        assert install(admin, plugin_id, turn_on=True).status == "success"

    def statuses() -> dict[str, str]:
        listed = web.get("/api/v1/visual-effects").get_json()["data"]
        return {item["id"]: item["status"] for item in listed}

    assert statuses() == {WINTER: "showing", AUTUMN: "out_of_season"}
    midwinter("10-10")
    assert statuses() == {WINTER: "out_of_season", AUTUMN: "showing"}
    midwinter("12-22")
    answer = web.patch(f"/api/v1/visual-effects/{AUTUMN}", json={"show": "always"}, headers=headers)
    assert answer.get_json()["data"]["status"] == "showing"
    assert statuses() == {WINTER: "behind", AUTUMN: "showing"}
    try:
        live.change({"visual_effects": False})
        assert visual_effects.showing() is None
        assert statuses() == {WINTER: "not_allowed", AUTUMN: "not_allowed"}
    finally:
        live.change({"visual_effects": None})


def test_strength_is_kept_checked_and_survives_an_update(
    hub: FakeHub, admin: Client, midwinter: Callable[[str], None]  # noqa: F811
) -> None:
    web, headers = admin
    publish(hub, WINTER, "winter")
    install(admin, WINTER, turn_on=True)
    path = f"/api/v1/visual-effects/{WINTER}"
    for bad in ({}, {"strength": 9}, {"strength": 151}, {"strength": True}, {"show": "now"}, {"css": "x"}):
        assert web.patch(path, json=bad, headers=headers).status_code == 400, bad
    assert web.patch(path, json={"strength": 60}, headers=headers).status_code == 200
    assert install(admin, WINTER, turn_on=True).status == "success"
    assert web.get("/api/v1/visual-effects/current").get_json()["data"]["strength"] == 60
    assert web.patch(f"/api/v1/visual-effects/{AUTUMN}", json={"strength": 60}, headers=headers).status_code == 404


def test_lower_limits_and_changed_files_stop_an_installed_effect(
    hub: FakeHub, admin: Client, midwinter: Callable[[str], None]  # noqa: F811
) -> None:
    publish(hub, WINTER, "winter")
    install(admin, WINTER, turn_on=True)
    try:
        live.change({"visual_effects_max_density": 50})
        assert visual_effects.showing() is None
    finally:
        live.change({"visual_effects_max_density": None})
    rec = visual_effects.showing()
    assert rec is not None
    (plugin_manager.folder(rec) / "package/assets/effect.json").write_text("{}")
    plugin_manager.watch()
    assert (plugin_manager.record(WINTER) or {}).get("tampered") is True
    assert visual_effects.showing() is None


def test_pictures_are_served_only_from_an_installed_effect(
    hub: FakeHub, admin: Client, midwinter: Callable[[str], None]  # noqa: F811
) -> None:
    web, _ = admin
    effect = pack("winter")
    layer = {k: v for k, v in effect["particles"][0].items() if k != "colours"}
    effect["particles"] = [{**layer, "shape": "image", "image": "a.png"}]
    data = package(WINTER, effect, extra={"assets/a.png": png()})
    hub.publish(Listing(WINTER, "Pictures", versions={"1.0.0": data}))
    assert install(admin, WINTER, turn_on=True).status == "success"
    address = web.get("/api/v1/visual-effects/current").get_json()["data"]["images"]["a.png"]
    answer = web.get(address)
    assert (answer.status_code, answer.mimetype, answer.data) == (200, "image/png", png())
    assert answer.headers["X-Content-Type-Options"] == "nosniff"
    for wrong in ("effect.json", "..%2Fmanifest.json", "b.png"):
        assert web.get(f"/api/v1/visual-effects/{WINTER}/images/{wrong}").status_code == 404


def test_installing_and_changing_need_a_super_admin(
    hub: FakeHub, admin: Client, operator: Client, midwinter: Callable[[str], None]  # noqa: F811
) -> None:
    publish(hub, WINTER, "winter")
    install(admin, WINTER, turn_on=True)
    web, headers = operator
    assert web.post("/api/v1/plugins", json={"id": WINTER, "turn_on": True}, headers=headers).status_code == 403
    assert web.post(f"/api/v1/plugins/{WINTER}/disable", json={}, headers=headers).status_code == 403
    assert web.patch(f"/api/v1/visual-effects/{WINTER}", json={"strength": 50}, headers=headers).status_code == 403
    assert web.get("/api/v1/visual-effects/current").status_code == 200  # everyone signed in sees it


def test_an_effect_installs_while_jobs_run(
    hub: FakeHub, admin: Client, midwinter: Callable[[str], None], monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:
    publish(hub, WINTER, "winter")
    monkeypatch.setattr(jobs, "any_unfinished", lambda: True)
    assert install(admin, WINTER, turn_on=True).status == "success"


def test_the_catalogue_offers_effects_with_a_checked_preview(
    hub: FakeHub,  # noqa: F811
    admin: Client,
    monkeypatch: Any,
) -> None:
    from sudoo.hub import marketplace

    broken = copy.deepcopy(pack("autumn")) | {"script": "x"}
    items = [
        {"id": WINTER, "name": "Winter", "action": "install", "tier": "free", "effect": pack("winter")},
        {"id": AUTUMN, "name": "Autumn", "action": "install", "tier": "free", "effect": broken},
        {"id": "../x", "name": "Bad", "action": "install"},
    ]
    monkeypatch.setattr(marketplace, "catalog", lambda query: (items, {}))
    found = {item["id"]: item for item in admin[0].get("/api/v1/visual-effects").get_json()["data"]}
    assert set(found) == {WINTER, AUTUMN}
    assert found[WINTER]["effect"] == pack("winter") and found[WINTER]["status"] == "available"
    assert found[AUTUMN]["effect"] is None


def test_playing_is_the_panels_and_the_effects_to_allow(
    hub: FakeHub, admin: Client, midwinter: Callable[[str], None]  # noqa: F811
) -> None:
    web, _ = admin

    def playable() -> bool:
        found: bool = web.get("/api/v1/session").get_json()["data"]["visual_effects"]["showing"]["play"]
        return found

    publish(hub, WINTER, "winter")
    install(admin, WINTER, turn_on=True)
    assert playable()
    changes = {
        "visual_effects_play": False,
        "visual_effects_max_snow": 12,
        "visual_effects_max_balls": 0,
        "visual_effects_max_grains": 50,
        "visual_effects_min_fps": 0,
    }
    try:
        live.change(changes)  # at once, without a restart
        assert not playable()
        limits = web.get("/api/v1/visual-effects/current").get_json()["data"]["limits"]
        assert (limits["snow"], limits["balls"], limits["grains"], limits["min_fps"]) == (12, 0, 50, 0)
    finally:
        live.change(dict.fromkeys(changes))


def test_an_effect_without_play_offers_none(
    hub: FakeHub, admin: Client, midwinter: Callable[[str], None]  # noqa: F811
) -> None:
    old = json.loads(OLD_WINTER.read_text(encoding="utf-8"))
    hub.publish(Listing(WINTER, "winter", versions={"1.0.0": package(WINTER, old)}))
    assert install(admin, WINTER, turn_on=True).status == "success"
    web, _ = admin
    assert web.get("/api/v1/session").get_json()["data"]["visual_effects"]["showing"]["play"] is False
    assert web.get("/api/v1/visual-effects/current").get_json()["data"]["effect"] == old


# ---------------------------------------------------------------- each person's choice


def test_each_person_chooses_for_themselves(admin: Client, operator: Client) -> None:
    web, headers = operator
    try:
        for value in ("off", "paused", "on"):
            answer = web.put("/api/v1/account/preferences", json={"visual_effects": value}, headers=headers)
            assert answer.get_json()["data"]["visual_effects"] == value
        assert web.put("/api/v1/account/preferences", json={"visual_effects": True}, headers=headers).status_code == 400
        for play in (False, True):
            answer = web.put("/api/v1/account/preferences", json={"visual_effects_play": play}, headers=headers)
            assert answer.get_json()["data"]["visual_effects_play"] is play
        answer = web.put("/api/v1/account/preferences", json={"visual_effects_play": "no"}, headers=headers)
        assert answer.status_code == 400
        assert "visual_effects" not in admin[0].get("/api/v1/account/preferences").get_json()["data"]
    finally:
        for name in storage().all("account_preferences"):
            storage().delete("account_preferences", name)
