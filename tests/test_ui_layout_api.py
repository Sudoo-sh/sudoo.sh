"""The interface layout's API (web/v1/ui_layout.py): who reads and changes it, versions, export and import, and
that hiding a page never changes what its own API allows. The rules themselves: test_ui_layout.py."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient

from conftest import sign_in
from sudoo import accounts, ui_layout
from sudoo.config import live
from sudoo.storage import storage

URL = "/api/v1/ui-layout"


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    yield
    for collection in (ui_layout.COLLECTION, ui_layout.VERSIONS):
        for key in list(storage().all(collection)):
            storage().delete(collection, key)
    live.change(dict.fromkeys(live.overrides()))


def _person(app: Flask, name: str, role: str) -> tuple[FlaskClient, dict[str, str]]:
    if accounts.get(name) is None:
        accounts.create(name, role, "harbour-tulip-quartz-58")
    return sign_in(app, name, "harbour-tulip-quartz-58")


def hide(target: str, who: Any = "everyone") -> dict[str, Any]:
    return {"target": target, "action": "hide", "roles": who}


def test_everyone_signed_in_reads_the_rules_for_their_role(
    app: Flask, admin: tuple[FlaskClient, dict[str, str]]
) -> None:
    client, headers = admin
    rules = [hide("menu:/products"), hide("menu:/help", ["viewer"]), hide("menu:/maintenance", ["admin"])]
    answer = client.put(URL, json={"version": 0, "rules": rules}, headers=headers)
    assert answer.status_code == 200, answer.get_json()
    viewer, _ = _person(app, "layoutviewer", "viewer")
    read = viewer.get(URL)
    assert read.status_code == 200
    assert read.get_json()["data"] == {"version": 1, "rules": rules[:2], "enabled": True}
    # unchanged: the browser keeps its copy
    assert viewer.get(URL, headers={"If-None-Match": read.headers["ETag"]}).status_code == 304


def test_only_the_right_may_read_the_whole_layout_and_change_it(app: Flask) -> None:
    viewer, headers = _person(app, "layoutviewer2", "viewer")
    assert viewer.get(f"{URL}/document").status_code == 403
    assert viewer.put(URL, json={"version": 0, "rules": []}, headers=headers).status_code == 403
    assert viewer.delete(URL, headers=headers).status_code == 403
    assert viewer.get(f"{URL}/versions").status_code == 403
    assert viewer.get(f"{URL}/export").status_code == 403
    assert viewer.post(f"{URL}/import", json={"document": {}, "dry_run": True}, headers=headers).status_code == 403
    admin_client, admin_headers = _person(app, "layoutadmin", "admin")
    assert admin_client.put(URL, json={"version": 0, "rules": []}, headers=admin_headers).status_code == 403


def test_saving_drops_protected_rules_and_logs_the_change(admin: tuple[FlaskClient, dict[str, str]]) -> None:
    client, headers = admin
    answer = client.put(URL, json={"version": 0, "rules": [hide("menu:/activity"), hide("menu:/products")]},
                        headers=headers)  # fmt: skip
    body = answer.get_json()
    assert body["data"]["rules"] == [hide("menu:/products")]
    assert body["meta"]["dropped"][0]["rule"] == hide("menu:/activity")
    entries = storage().logs(limit=20)
    entry = next(e for e in entries if e["event"] == "interface layout saved")
    assert "menu:/products" in entry["detail"] and entry["user"] == "admin1"


def test_the_document_tells_the_editor_what_may_be_changed(admin: tuple[FlaskClient, dict[str, str]]) -> None:
    client, _ = admin
    body = client.get(f"{URL}/document").get_json()
    assert body["data"]["version"] == 0
    meta = body["meta"]
    assert set(meta["protected"]) == ui_layout.PROTECTED and set(meta["unhideable"]) == ui_layout.UNHIDEABLE
    assert meta["actions"] == list(ui_layout.ACTIONS) and "client" in meta["roles"]
    assert meta["name_max"] == 60 and meta["max_bytes"] == 64 * 1024


def test_a_stale_save_answers_409(admin: tuple[FlaskClient, dict[str, str]]) -> None:
    client, headers = admin
    assert client.put(URL, json={"version": 0, "rules": []}, headers=headers).status_code == 200
    assert client.put(URL, json={"version": 0, "rules": []}, headers=headers).status_code == 409


def test_a_bad_rule_answers_400(admin: tuple[FlaskClient, dict[str, str]]) -> None:
    client, headers = admin
    answer = client.put(URL, json={"version": 0, "rules": [{"target": "x", "action": "hide"}]}, headers=headers)
    assert answer.status_code == 400


def test_versions_revert_and_reset_through_the_api(admin: tuple[FlaskClient, dict[str, str]]) -> None:
    client, headers = admin
    client.put(URL, json={"version": 0, "rules": [hide("menu:/products")]}, headers=headers)
    assert client.delete(URL, headers=headers).status_code == 200
    listed = client.get(f"{URL}/versions").get_json()["data"]
    assert [v["change"] for v in listed] == ["reset", "save"]
    answer = client.post(f"{URL}/versions/1/revert", headers=headers)
    assert answer.status_code == 200 and answer.get_json()["data"]["rules"] == [hide("menu:/products")]
    assert client.post(f"{URL}/versions/42/revert", headers=headers).status_code == 404


def test_export_is_a_json_file(admin: tuple[FlaskClient, dict[str, str]]) -> None:
    client, headers = admin
    client.put(URL, json={"version": 0, "rules": [hide("menu:/products")]}, headers=headers)
    answer = client.get(f"{URL}/export")
    assert answer.status_code == 200 and "attachment" in answer.headers["Content-Disposition"]
    assert json.loads(answer.data)["rules"] == [hide("menu:/products")]


def test_import_previews_first_and_needs_a_confirmation_to_apply(
    admin: tuple[FlaskClient, dict[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, headers = admin
    document = {"kind": ui_layout.KIND, "schema": 1, "rules": [hide("menu:/activity"), hide("menu:/products")]}
    preview = client.post(f"{URL}/import", json={"document": document, "dry_run": True}, headers=headers)
    assert preview.status_code == 200
    assert preview.get_json()["data"]["rules"] == [hide("menu:/products")]
    assert len(preview.get_json()["data"]["dropped"]) == 1
    assert ui_layout.current()["version"] == 0  # nothing applied
    from sudoo.web import credential_gate, step_up

    monkeypatch.setattr(step_up, "fresh", lambda *args, **kwargs: False)  # the window has ended
    refused = client.post(f"{URL}/import", json={"document": document}, headers=headers)
    assert refused.status_code == 403 and refused.get_json()["code"] == "confirm_required"
    assert ui_layout.current()["version"] == 0
    monkeypatch.setattr(credential_gate, "require_fresh", lambda *args, **kwargs: None)
    applied = client.post(f"{URL}/import", json={"document": document}, headers=headers)
    assert applied.status_code == 200 and applied.get_json()["data"]["rules"] == [hide("menu:/products")]
    assert ui_layout.versions()[0]["change"] == "import"


def test_without_the_confirmation_setting_an_import_applies_at_once(admin: tuple[FlaskClient, dict[str, str]]) -> None:
    client, headers = admin
    live.change({"ui_customisation_import_confirm": False})
    document = {"kind": ui_layout.KIND, "schema": 1, "rules": [hide("menu:/products")]}
    assert client.post(f"{URL}/import", json={"document": document}, headers=headers).status_code == 200


def test_a_bad_import_answers_400(admin: tuple[FlaskClient, dict[str, str]]) -> None:
    client, headers = admin
    document = {"kind": ui_layout.KIND, "schema": 2, "rules": []}
    assert (
        client.post(f"{URL}/import", json={"document": document, "dry_run": True}, headers=headers).status_code == 400
    )


def test_hiding_a_page_never_changes_what_its_api_allows(app: Flask, admin: tuple[FlaskClient, dict[str, str]]) -> None:
    client, headers = admin
    rules = [hide("menu:/accounts"), hide("menu:/accounts", ["viewer"])]
    client.put(URL, json={"version": 0, "rules": rules}, headers=headers)
    # still answered for whoever may, hidden or not
    assert client.get("/api/v1/users").status_code == 200
    # still refused to whoever may not
    viewer, _ = _person(app, "layoutviewer3", "viewer")
    assert viewer.get("/api/v1/users").status_code == 403


def test_switched_off_the_editor_endpoints_refuse(admin: tuple[FlaskClient, dict[str, str]]) -> None:
    client, headers = admin
    live.change({"ui_customisation": False})
    assert client.get(f"{URL}/document").status_code == 403
    assert client.get(URL).get_json()["data"]["enabled"] is False
