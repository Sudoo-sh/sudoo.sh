"""What the project lists add for the reader (projects/listing.py, web/v1/projects.py): each person's own pins
(PROJECT_PINS, PROJECT_PINS_MAX), the project's tags set by administrators (PROJECT_TAGS_MAX), the people with access
on the card (PROJECT_CARD_PEOPLE), the picture details for the picture window, and what the session tells the web app
(PROJECT_HEALTH_DOT, PROJECT_QUICK_ACTIONS)."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from flask import Flask

from sales_support import person, project, signed_in, wipe
from sudoo import accounts, projects
from sudoo.config import live, settings
from sudoo.core import audit
from sudoo.projects import images, listing

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    wipe()
    live.change(dict.fromkeys(live.overrides()))
    yield
    live.change(dict.fromkeys(live.overrides()))
    for name in ("pin-admin", "pin-dev"):
        if accounts.get(name):
            accounts.update(name, **{listing.PINS_FIELD: None})
    wipe()


def _listed(client: Any, project_id: str) -> dict[str, Any]:
    answer = client.get("/api/v1/projects")
    assert answer.status_code == 200
    return next(p for p in answer.get_json()["data"] if p["id"] == project_id)


def test_defaults_are_safe_and_live() -> None:
    assert settings.project_pins is True and settings.project_pins_max == 50
    assert settings.project_tags_max == 8 and settings.project_card_people == 4
    assert settings.project_health_dot is True and settings.project_quick_actions is True


def test_pins_are_each_persons_own_and_survive_a_reload(app: Flask) -> None:
    project_id = project("Acme/Pins")
    admin, admin_headers = signed_in(app, person("pin-admin", "admin"))
    dev, dev_headers = signed_in(app, person("pin-dev", "developer"))
    assert _listed(admin, project_id)["pinned"] is False
    assert admin.put(f"/api/v1/projects/{project_id}/pin", headers=admin_headers).status_code == 200
    assert _listed(admin, project_id)["pinned"] is True
    assert _listed(dev, project_id)["pinned"] is False  # another person's star is not theirs
    assert project_id in (accounts.get("pin-admin") or {})[listing.PINS_FIELD]
    assert admin.delete(f"/api/v1/projects/{project_id}/pin", headers=admin_headers).status_code == 204
    assert _listed(admin, project_id)["pinned"] is False
    assert dev_headers


def test_pins_have_a_limit_and_can_be_turned_off(app: Flask) -> None:
    first, second = project("Acme/PinOne"), project("Acme/PinTwo")
    client, headers = signed_in(app, person("pin-admin", "admin"))
    live.change({"project_pins_max": 1})
    assert client.put(f"/api/v1/projects/{first}/pin", headers=headers).status_code == 200
    assert client.put(f"/api/v1/projects/{second}/pin", headers=headers).status_code == 409
    # pinning the same one again does not count twice
    assert client.put(f"/api/v1/projects/{first}/pin", headers=headers).status_code == 200
    live.change({"project_pins": False})
    assert client.put(f"/api/v1/projects/{second}/pin", headers=headers).status_code == 403
    assert _listed(client, first)["pinned"] is False  # ignored while off
    live.change({"project_pins": None})
    assert _listed(client, first)["pinned"] is True  # kept for when it is on again


def test_a_deleted_project_leaves_the_pins() -> None:
    person("pin-admin", "admin")
    kept = project("Acme/PinKept")
    pins = listing.set_pin("pin-admin", kept, True, [kept, "gone-project"])
    accounts.update("pin-admin", **{listing.PINS_FIELD: [*pins, "gone-project"]})
    assert listing.set_pin("pin-admin", kept, True, [kept]) == [kept]


def test_pinning_a_hidden_or_unknown_project_is_404(app: Flask) -> None:
    client, headers = signed_in(app, person("pin-admin", "admin"))
    assert client.put("/api/v1/projects/no-such-project/pin", headers=headers).status_code == 404


def test_only_administrators_tag_and_everyone_sees_the_tags(app: Flask) -> None:
    project_id = project("Acme/Tags")
    admin, admin_headers = signed_in(app, person("pin-admin", "admin"))
    dev, dev_headers = signed_in(app, person("pin-dev", "developer"))
    url = f"/api/v1/projects/{project_id}/tags"
    answer = admin.put(url, json={"tags": ["Retail", " retail ", "Gaza  shops", ""]}, headers=admin_headers)
    assert answer.status_code == 200
    assert answer.get_json()["data"]["tags"] == ["Retail", "Gaza shops"]
    assert _listed(dev, project_id)["tags"] == ["Retail", "Gaza shops"]
    assert dev.put(url, json={"tags": ["Mine"]}, headers=dev_headers).status_code == 403
    assert (projects.get(project_id) or {})["tags"] == ["Retail", "Gaza shops"]
    events = [entry["event"] for entry in audit.latest(50)]
    assert "project tags changed" in events and "refused: tags of project " + project_id in events


@pytest.mark.parametrize("tags", [["x" * 25], ["<script>"], "Retail", [1], [f"t{n}" for n in range(9)]])
def test_bad_tags_are_refused(app: Flask, tags: Any) -> None:
    project_id = project("Acme/Tags")
    client, headers = signed_in(app, person("pin-admin", "admin"))
    assert client.put(f"/api/v1/projects/{project_id}/tags", json={"tags": tags}, headers=headers).status_code == 400


def test_tags_off_hides_them_and_refuses_new_ones(app: Flask) -> None:
    project_id = project("Acme/Tags")
    client, headers = signed_in(app, person("pin-admin", "admin"))
    client.put(f"/api/v1/projects/{project_id}/tags", json={"tags": ["Kept"]}, headers=headers)
    live.change({"project_tags_max": 0})
    assert _listed(client, project_id)["tags"] == []
    url = f"/api/v1/projects/{project_id}/tags"
    assert client.put(url, json={"tags": ["New"]}, headers=headers).status_code == 403
    live.change({"project_tags_max": None})
    assert _listed(client, project_id)["tags"] == ["Kept"]


def test_people_leave_out_administrators_and_follow_the_setting(app: Flask) -> None:
    project_id = project("Acme/People")
    person("pin-dev", "developer")
    client, _ = signed_in(app, person("pin-admin", "admin"))
    people = _listed(client, project_id)["people"]
    names = [p["name"] for p in people["shown"]]
    assert "pin-dev" in names or people["total"] > len(names)
    assert "pin-admin" not in names and len(names) <= 4
    assert all(set(p) == {"name", "display_name", "picture_url"} for p in people["shown"])
    live.change({"project_card_people": 0})
    assert _listed(client, project_id)["people"] is None


def test_picture_details_give_the_size_and_bytes(app: Flask) -> None:
    from test_project_branding import _png

    project_id = project("Acme/Pictures")
    data = _png(128, 128)
    images.save(project_id, "icon", data, "pin-admin")
    try:
        found = images.details(project_id)
        assert found["banner"] is None
        assert found["icon"] == {"width": 128, "height": 128, "bytes": len(data), "media_type": "image/png"}
        client, _ = signed_in(app, person("pin-admin", "admin"))
        assert _listed(client, project_id)["image_details"]["icon"]["bytes"] == len(data)
    finally:
        images.forget(project_id)


def test_the_session_tells_the_web_app_what_the_lists_show(app: Flask) -> None:
    client, _ = signed_in(app, person("pin-dev", "developer"))
    shown = client.get("/api/v1/session").get_json()["data"]["project_list"]
    assert shown == {"pins": True, "tags": True, "tags_max": 8, "people": 4, "health": True, "quick_actions": True}
    live.change({"project_health_dot": False, "project_quick_actions": False, "project_tags_max": 0})
    shown = client.get("/api/v1/session").get_json()["data"]["project_list"]
    assert shown["health"] is False and shown["quick_actions"] is False and shown["tags"] is False


def test_the_web_app_limits_match_the_server() -> None:
    """The picture window's limits (web/src/lib/project-art.ts) are the server's (projects/images.py)."""
    source = (ROOT / "web/src/lib/project-art.ts").read_text()
    found = re.search(r"PICTURE_LIMIT[^=]*=\s*\{\s*icon:\s*(\d+)\s*\*\s*1024,\s*banner:\s*(\d+)\s*\*\s*1024", source)
    assert found is not None
    assert (int(found[1]) * 1024, int(found[2]) * 1024) == (images.LIMITS["icon"], images.LIMITS["banner"])
    crop = (ROOT / "web/src/lib/picture-crop.ts").read_text()
    assert f"min: {{ width: {images.BANNER_MIN[0]}, height: {images.BANNER_MIN[1]} }}" in crop
