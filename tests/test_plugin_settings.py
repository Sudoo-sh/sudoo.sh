"""A plugin's settings page: values against the manifest, write-only secrets, projects and approved addresses."""

from __future__ import annotations

import io
import json
import zipfile
from collections.abc import Iterator
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient
from tests.credential_helpers import unconfirmed

from plugin_helpers import plugin
from sudoo import plugin_manager, plugin_settings, plugins, projects
from sudoo.config import Settings
from sudoo.core import audit
from sudoo.core.jobs import Job
from sudoo.storage import storage
from sudoo.web import step_up

Client = tuple[FlaskClient, dict[str, str]]
HELPER = "com.example.helper"
PATH = f"/api/v1/plugins/{HELPER}"
KEY = "sk-test-0123456789abcdef0123456789"
SETTINGS = [
    {"key": "model", "type": "string", "label": "Model", "label_ar": "النموذج", "required": True, "max_length": 20},
    {"key": "turns", "type": "integer", "label": "Turns", "default": 5, "minimum": 1, "maximum": 10},
    {"key": "heat", "type": "number", "label": "Heat", "default": 0.5, "minimum": 0, "maximum": 1},
    {"key": "short", "type": "boolean", "label": "Short", "default": False},
    {"key": "tone", "type": "choice", "label": "Tone", "default": "plain", "choices": ["plain", "detailed"]},
    {"key": "fixed", "type": "string", "label": "Fixed", "default": "x", "editable": False},
    {"key": "api_key", "type": "secret", "label": "Key", "required": True},
    {"key": "salt", "type": "secret", "label": "Salt"},
]
OUTBOUND = {"name": "model", "host": "api.example.com", "paths": ["/v1/messages"], "secret": "api_key", "purpose": "p"}
SOURCE = """
from sudoo_plugin_sdk import SudooPlugin

class Plugin(SudooPlugin):
    ready = True
    def send(self, to, subject, text, html=None):
        pass
"""


@pytest.fixture
def helper(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, Any]]:
    with plugin(
        monkeypatch,
        HELPER,
        group=plugins.MAILER_GROUP,
        kind="mailer",
        source=SOURCE,
        permissions=["network.outbound", "secrets"],
        settings=SETTINGS,
        outbound=[OUTBOUND],
    ) as record:
        yield record


@pytest.fixture
def sure(monkeypatch: pytest.MonkeyPatch) -> None:
    """The person confirmed it is them a moment ago."""
    monkeypatch.setattr(step_up, "fresh", lambda *args, **values: True)


def _patch(client: Client, **values: Any) -> Any:
    return client[0].patch(f"{PATH}/settings", json={"settings": values}, headers=client[1])


def test_the_page_shows_every_setting_with_its_limits(admin: Client, helper: dict[str, Any]) -> None:
    found = admin[0].get(f"{PATH}/settings").get_json()["data"]
    items = {item["key"]: item for item in found["settings"]}
    assert items["model"]["label_ar"] == "النموذج" and items["model"]["max_length"] == 20
    assert items["turns"]["value"] == 5 and items["turns"]["maximum"] == 10
    assert items["fixed"]["editable"] is False
    assert found["missing"] == ["model", "api_key"] and found["ready"] is False
    assert found["projects"] == {"all": False, "projects": []}
    assert found["hosts"][0]["host"] == "api.example.com" and found["hosts"][0]["approved"] is False


def test_values_are_saved_and_read_live_by_the_plugin(admin: Client, helper: dict[str, Any], sure: None) -> None:
    made = plugins.load(plugins.MAILER_GROUP, "helper", Settings())
    assert made.settings.integer("turns") == 5
    assert _patch(admin, model="large", turns=7, short=True, tone="detailed", heat=0.2).status_code == 200
    assert made.settings.integer("turns") == 7 and made.settings.string("model") == "large"
    assert dict(made.settings)["short"] is True
    assert _patch(admin, turns=None).status_code == 200
    assert made.settings.integer("turns") == 5
    assert audit.latest(1)[0]["detail"] == f"{HELPER}: turns"


@pytest.mark.parametrize(
    ("key", "value"),
    [("turns", 0), ("turns", 11), ("turns", 2.5), ("turns", "3"), ("turns", True), ("heat", 1.1), ("short", "yes"),
     ("tone", "loud"), ("model", "x" * 21), ("model", 5), ("model", "a\x00b"), ("fixed", "y"), ("other", 1),
     ("api_key", "a\r\nx-other: 1"), ("api_key", "  "), ("api_key", 5)],
)  # fmt: skip
def test_a_value_outside_the_manifest_is_refused(
    admin: Client, helper: dict[str, Any], sure: None, key: str, value: Any
) -> None:
    assert _patch(admin, **{"short": True, key: value}).status_code == 400
    assert plugin_settings.values(helper)["short"] is False  # nothing of the request was saved


def test_a_secret_is_never_shown_logged_or_kept_in_clear(admin: Client, helper: dict[str, Any], sure: None) -> None:
    answer = _patch(admin, api_key=KEY)
    assert answer.status_code == 200 and KEY not in answer.get_data(as_text=True)
    page = admin[0].get(f"{PATH}/settings").get_data(as_text=True)
    item = next(i for i in json.loads(page)["data"]["settings"] if i["key"] == "api_key")
    assert KEY not in page and item["is_set"] is True and item["value"] is None
    assert KEY not in admin[0].get("/api/v1/plugins").get_data(as_text=True)
    assert KEY not in json.dumps(storage().all(f"{plugin_settings.SECRETS_PREFIX}:{HELPER}"))
    assert KEY not in json.dumps(audit.latest(20))
    assert plugin_settings.secret(HELPER, "api_key") == KEY
    _patch(admin, api_key=None)
    assert not plugin_settings.secret_is_set(HELPER, "api_key")


def test_the_plugin_never_gets_the_secret_of_a_destination(admin: Client, helper: dict[str, Any], sure: None) -> None:
    _patch(admin, api_key=KEY, salt="pepper")
    made = plugins.load(plugins.MAILER_GROUP, "helper", Settings())
    assert made.settings.get("api_key") is None and made.settings.string("salt") == "pepper"
    assert made.context.secrets.get("api_key") is None  # nor through its own secrets
    assert KEY not in repr(made.settings) and "pepper" not in repr(made.settings)


def test_a_secret_needs_a_fresh_confirmation(admin: Client, helper: dict[str, Any]) -> None:
    unconfirmed(admin[0])
    answer = _patch(admin, api_key=KEY)
    assert answer.status_code == 403 and answer.get_json()["code"] == "confirm_required"
    assert not plugin_settings.secret_is_set(HELPER, "api_key")


def test_only_those_who_manage_settings(operator: Client, app: Flask, helper: dict[str, Any]) -> None:
    client, headers = operator
    assert client.get(f"{PATH}/settings").status_code == 403
    assert _patch(operator, short=True).status_code == 403
    assert client.put(f"{PATH}/projects", json={"all": True}, headers=headers).status_code == 403
    assert client.put(f"{PATH}/hosts/model", json={"approved": True}, headers=headers).status_code == 403
    assert app.test_client().get(f"{PATH}/settings").status_code == 401


def test_projects_are_chosen_one_by_one_or_all(admin: Client, helper: dict[str, Any]) -> None:
    client, headers = admin
    made = projects.create(repository="Acme/One", odoo_version="18.0", edition="community", origin="linked", user="t")
    try:
        assert not plugin_settings.on_for(HELPER, made["id"])
        assert client.put(f"{PATH}/projects", json={"projects": ["nope"]}, headers=headers).status_code == 400
        assert client.put(f"{PATH}/projects", json={"projects": [made["id"]]}, headers=headers).status_code == 200
        assert plugin_settings.on_for(HELPER, made["id"]) and not plugin_settings.on_for(HELPER, "other")
        assert not plugin_settings.on_for(HELPER, None)
        client.put(f"{PATH}/projects", json={"all": True, "projects": []}, headers=headers)
        assert plugin_settings.on_for(HELPER, "other") and plugin_settings.on_for(HELPER, None)
    finally:
        projects.remove(made["id"])


def test_an_address_is_approved_as_it_was_shown(admin: Client, helper: dict[str, Any], sure: None) -> None:
    client, headers = admin
    host = client.get(f"{PATH}/settings").get_json()["data"]["hosts"][0]

    def approve(**body: Any) -> int:
        return int(client.put(f"{PATH}/hosts/model", json=body, headers=headers).status_code)

    assert approve(approved=True, fingerprint="0" * 64) == 409
    assert approve(approved=True, fingerprint=host["fingerprint"]) == 200
    assert plugin_settings.approved(HELPER, plugin_settings.destinations(helper)[0])
    # an update that sends the same key elsewhere asks again
    path = plugin_manager.folder(helper) / "package" / "manifest.json"
    changed = {**json.loads(path.read_text()), "outbound": [{**OUTBOUND, "host": "elsewhere.example.com"}]}
    path.write_text(json.dumps(changed, indent=1))
    plugin_settings._parsed.cache_clear()
    assert not plugin_settings.approved(HELPER, plugin_settings.destinations(helper)[0])
    assert approve(approved=False) == 200


def test_approving_an_address_needs_a_fresh_confirmation(admin: Client, helper: dict[str, Any]) -> None:
    client, headers = admin
    shown = client.get(f"{PATH}/settings").get_json()["data"]["hosts"][0]["fingerprint"]
    unconfirmed(client)
    answer = client.put(f"{PATH}/hosts/model", json={"approved": True, "fingerprint": shown}, headers=headers)
    assert answer.status_code == 403 and answer.get_json()["code"] == "confirm_required"


def test_uninstalling_removes_the_secrets(admin: Client, helper: dict[str, Any], sure: None) -> None:
    _patch(admin, api_key=KEY, short=True)
    plugin_settings.forget(HELPER)
    assert storage().all(f"{plugin_settings.SECRETS_PREFIX}:{HELPER}") == {}
    assert plugin_settings.values(helper)["short"] is False


# ---------------------------------------------------------------- what an update changes


def _update(helper: dict[str, Any], *outbound: dict[str, Any]) -> None:
    """Install a new version of the plugin with these destinations in place of the one that is there."""
    old = json.loads((plugin_manager.folder(helper) / "package" / "manifest.json").read_text())
    document = {**old, "outbound": list(outbound)}
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as archive:
        archive.writestr("manifest.json", json.dumps(document))
        archive.writestr("com_example_helper.py", SOURCE)
    with zipfile.ZipFile(packed) as archive:
        plugin_manager._unpack(Job("test", "Install", "plugin", "admin1"), archive, document, {}, "admin1")
    plugin_settings._parsed.cache_clear()


def _key(admin: Client) -> dict[str, Any]:
    page = admin[0].get(f"{PATH}/settings").get_json()["data"]
    return {**next(item for item in page["settings"] if item["key"] == "api_key"), "missing": page["missing"]}


@pytest.mark.parametrize("before", [False, True])
def test_a_secret_that_was_kept_back_is_not_given_after_an_update(
    admin: Client, helper: dict[str, Any], sure: None, before: bool
) -> None:
    _patch(admin, api_key=KEY, model="large", salt="pepper")
    if before:  # saved by a panel that did not write down that it was kept back
        sealed = storage().get(f"{plugin_settings.SECRETS_PREFIX}:{HELPER}", "api_key") or {}
        storage().put(f"{plugin_settings.SECRETS_PREFIX}:{HELPER}", "api_key", {"value": sealed["value"]})
    assert _key(admin)["missing"] == []
    _update(helper)
    assert plugin_settings.values(helper)["api_key"] is None
    assert plugin_settings.values(helper)["salt"] == "pepper"  # was the plugin's own all along
    assert _key(admin)["ask_again"] is True and _key(admin)["missing"] == ["api_key"]
    assert not plugin_settings.ready(helper)
    _update(helper)  # one more update does not change that
    assert plugin_settings.values(helper)["api_key"] is None
    assert _patch(admin, api_key="typed-again").status_code == 200
    assert plugin_settings.values(helper)["api_key"] == "typed-again"
    assert _key(admin)["ask_again"] is False and _key(admin)["missing"] == []


def test_a_secret_that_is_linked_again_is_used_after_its_approval(
    admin: Client, helper: dict[str, Any], sure: None
) -> None:
    _patch(admin, api_key=KEY, model="large")
    _update(helper)
    _update(helper, OUTBOUND)
    assert _key(admin)["ask_again"] is False and _key(admin)["missing"] == []
    assert plugin_settings.values(helper)["api_key"] is None
    assert plugin_settings.secret(HELPER, "api_key") == KEY


def _host(admin: Client) -> dict[str, Any]:
    found: dict[str, Any] = admin[0].get(f"{PATH}/settings").get_json()["data"]["hosts"][0]
    return found


@pytest.mark.parametrize("before", [False, True])
def test_a_changed_address_shows_what_was_approved(
    admin: Client, helper: dict[str, Any], sure: None, before: bool
) -> None:
    client, headers = admin
    assert _host(admin)["was"] is None  # never approved: nothing to compare with
    body = {"approved": True, "fingerprint": _host(admin)["fingerprint"]}
    assert client.put(f"{PATH}/hosts/model", json=body, headers=headers).status_code == 200
    if before:  # approved with a panel that kept only the fingerprint
        storage().change(
            plugin_settings.COLLECTION, HELPER, lambda doc: {**(doc or {}), "hosts": {"model": body["fingerprint"]}}
        )
    shown = _host(admin)
    assert shown["approved"] is True and shown["was"] is None
    _update(helper, {**OUTBOUND, "paths": ["/v1/messages", "/v1/files"], "header": "X-Api-Key"})
    shown = _host(admin)
    assert shown["approved"] is False and shown["header"] == "x-api-key"
    assert shown["was"] == {
        "host": "api.example.com",
        "port": 443,
        "paths": ["/v1/messages"],
        "secret": "api_key",
        "header": "authorization",
        "prefix": "",
    }
    body = {"approved": True, "fingerprint": shown["fingerprint"]}
    client.put(f"{PATH}/hosts/model", json=body, headers=headers)
    assert _host(admin)["approved"] is True and _host(admin)["was"] is None
