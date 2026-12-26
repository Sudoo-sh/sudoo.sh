"""What an administrator decides about an installed plugin: its settings, where it is on, and the hosts it may reach
(docs/PLUGINS.md "Settings of a plugin").

Settings     the values of the settings the manifest declares, checked against their type and limits. A plugin reads
             them live (LiveSettings): what was saved, else the manifest's default.
Secrets      a setting of type secret is encrypted with the panel's vault in a collection of its own, which the
             plugin's own `secrets` capability cannot read. It is write-only: the API says whether one is set, nothing
             more. A secret that an outbound destination uses is not given to the plugin at all: the panel adds it to
             the request (plugin_transport.py). It stays that way after an update that no longer sends it anywhere:
             the plugin gets nothing until an administrator enters the value again.
Projects     a plugin is off for every project until an administrator turns it on, for chosen projects or for all.
Hosts        a destination the manifest declares is reached only after an administrator approved it. The approval is
             of its exact host, port, paths and credential header, so an update that changes one asks again, and
             the page shows what was approved before.

One document per plugin in the storage collection "plugin_settings"; removed when the plugin is uninstalled.
"""

from __future__ import annotations

import functools
import hashlib
import json
import math
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from sudoo_plugin_sdk import PluginSettings

from sudoo import plugin_manager
from sudoo.core import audit, events, vault
from sudoo.storage import storage

COLLECTION = "plugin_settings"
SECRETS_PREFIX = "plugin-setting-secrets"
STRING_MAX = 500
SECRET_MAX = 4000


class SettingRefused(ValueError):
    """A value or a choice that cannot be saved; the message is for the administrator."""


# ---------------------------------------------------------------- the manifest


@functools.lru_cache(maxsize=64)
def _parsed(path: str, _changed: int) -> str:
    return Path(path).read_text(encoding="utf-8")


def manifest(rec: Mapping[str, Any]) -> dict[str, Any]:
    """The plugin's verified manifest. Raises PluginError when it cannot be read: its files may have changed, so the
    plugin is refused rather than given defaults."""
    from sudoo.plugins import PluginError

    path = plugin_manager.folder(dict(rec)) / "package" / "manifest.json"
    try:
        found = json.loads(_parsed(str(path), path.stat().st_mtime_ns))
    except (OSError, ValueError) as error:
        raise PluginError(
            f"The manifest of the plugin {rec['id']} cannot be read; its files may have changed."
        ) from error
    return found if isinstance(found, dict) else {}


def declared(rec: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The settings the manifest declares."""
    found = manifest(rec).get("settings") or []
    return [item for item in found if isinstance(item, dict) and isinstance(item.get("key"), str)]


def destinations(rec: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The outbound destinations the manifest declares, with the defaults of the optional fields filled in."""
    return [
        {
            "name": str(item["name"]),
            "host": str(item["host"]).lower(),
            "port": int(item.get("port") or 443),
            "paths": [str(path) for path in item.get("paths") or []],
            "secret": str(item["secret"]) if item.get("secret") else None,
            "header": str(item.get("header") or "authorization").lower(),
            "prefix": str(item.get("prefix") or ""),
            "purpose": str(item.get("purpose") or ""),
            "purpose_ar": str(item.get("purpose_ar") or ""),
        }
        for item in manifest(rec).get("outbound") or []
        if isinstance(item, dict) and item.get("name") and item.get("host")
    ]


# ---------------------------------------------------------------- what is saved


def _document(plugin_id: str) -> dict[str, Any]:
    return storage().get(COLLECTION, plugin_id) or {}


def _change(plugin_id: str, **values: Any) -> None:
    storage().change(COLLECTION, plugin_id, lambda current: {**(current or {}), **values})
    events.publish("plugins", plugin_id, {"changed": True})


def _secrets(plugin_id: str) -> str:
    return f"{SECRETS_PREFIX}:{plugin_id}"


def secret(plugin_id: str, key: str) -> str | None:
    """The value of a secret setting, for the panel's own use; None when it is not set."""
    found = storage().get(_secrets(plugin_id), key)
    return None if found is None else vault.decrypt(str(found["value"]), _secrets(plugin_id))


def secret_is_set(plugin_id: str, key: str) -> bool:
    return storage().get(_secrets(plugin_id), key) is not None


def _linked(rec: Mapping[str, Any]) -> set[str]:
    """The secret settings that the panel adds to requests, which the plugin itself never gets."""
    return {found["secret"] for found in destinations(rec) if found["secret"]}


def asked_again(rec: Mapping[str, Any]) -> set[str]:
    """The secrets that were saved to be sent to an address and that this version wants for itself: the plugin gets
    none of them until an administrator enters the value again."""
    kept = {key for key, found in storage().all(_secrets(str(rec["id"]))).items() if found.get("kept_back")}
    return kept - _linked(rec) if kept else kept


def before_update(rec: Mapping[str, Any]) -> None:
    """Write down what the installed version `rec` was given, while its manifest is still there: which secrets were
    kept back from it, and the details of the approved addresses. When the manifest cannot be read, every saved
    secret counts as kept back."""
    from sudoo.plugins import PluginError

    plugin_id = str(rec["id"])
    saved = storage().all(_secrets(plugin_id))
    try:
        found = destinations(rec)
        kept = _linked(rec)
    except PluginError:
        found, kept = [], set(saved)
    for key in kept & set(saved):
        storage().change(_secrets(plugin_id), key, lambda current: current and {**current, "kept_back": True})
    known = {one["name"]: _approval(one) for one in found if approved(plugin_id, one)}
    if known:

        def update(current: dict[str, Any] | None) -> dict[str, Any]:
            return {**(current or {}), "hosts": {**((current or {}).get("hosts") or {}), **known}}

        storage().change(COLLECTION, plugin_id, update)


def _fits(item: Mapping[str, Any], value: Any) -> bool:
    try:
        _checked(item, value)
    except SettingRefused:
        return False
    return True


def values(rec: Mapping[str, Any]) -> dict[str, Any]:
    """What the plugin reads: each declared setting's saved value while it still fits the manifest, else its default.
    A secret that a destination uses, or that one used when it was saved, is None: the plugin never gets it."""
    saved = _document(str(rec["id"])).get("values") or {}
    kept_back = _linked(rec) | asked_again(rec)
    result: dict[str, Any] = {}
    for item in declared(rec):
        key = item["key"]
        if item.get("type") == "secret":
            result[key] = None if key in kept_back else secret(str(rec["id"]), key)
        else:
            result[key] = saved[key] if key in saved and _fits(item, saved[key]) else item.get("default")
    return result


class LiveSettings(PluginSettings):
    """`context.settings`: read again on every access, so a change needs no restart."""

    def __init__(self, plugin_id: str) -> None:  # the base class keeps a copy; this one keeps none
        self._id = plugin_id

    @property
    def _values(self) -> dict[str, Any]:  # type: ignore[override]
        rec = plugin_manager.record(self._id)
        return values(rec) if rec is not None else {}


# ---------------------------------------------------------------- saving


def _number(item: Mapping[str, Any], value: Any) -> int | float:
    whole = item["type"] == "integer"
    if isinstance(value, bool) or not isinstance(value, int if whole else int | float) or not math.isfinite(value):
        raise SettingRefused(f"{item['label']}: enter a {'whole ' if whole else ''}number.")
    low, high = item.get("minimum"), item.get("maximum")
    if low is not None and value < low:
        raise SettingRefused(f"{item['label']}: the lowest value is {low}.")
    if high is not None and value > high:
        raise SettingRefused(f"{item['label']}: the highest value is {high}.")
    return value


def _checked(item: Mapping[str, Any], value: Any) -> Any:
    """`value` when it fits the setting's type and limits; raises SettingRefused."""
    kind = item.get("type")
    if kind in ("integer", "number"):
        return _number(item, value)
    if kind == "boolean":
        if not isinstance(value, bool):
            raise SettingRefused(f"{item['label']}: choose on or off.")
        return value
    if not isinstance(value, str):
        raise SettingRefused(f"{item['label']}: enter text.")
    if kind == "choice" and value not in (item.get("choices") or []):
        raise SettingRefused(f"{item['label']}: choose one of the listed values.")
    longest = int(item.get("max_length") or (SECRET_MAX if kind == "secret" else STRING_MAX))
    if len(value) > longest:
        raise SettingRefused(f"{item['label']}: at most {longest} characters.")
    if any(ord(c) < 32 and c not in "\n\t" for c in value) or (kind == "secret" and any(c in "\r\n" for c in value)):
        raise SettingRefused(f"{item['label']}: it contains a character that cannot be used.")
    return value


def save(rec: Mapping[str, Any], changes: Mapping[str, Any], user: str, ip: str | None) -> list[str]:
    """Save the settings in `changes` (None: back to the default, or remove the secret); returns the keys that were
    sent. Everything is checked before anything is written. The audit entry names the keys, never a value."""
    items = {item["key"]: item for item in declared(rec)}
    plugin_id = str(rec["id"])
    checked: dict[str, Any] = {}
    for key, value in changes.items():
        item = items.get(key)
        if item is None:
            raise SettingRefused("This plugin has no such setting.")
        if item.get("editable") is False:
            raise SettingRefused(f"{item['label']}: this setting cannot be changed.")
        checked[key] = None if value is None else _checked(item, value)
        if item["type"] == "secret" and checked[key] is not None and not checked[key].strip():
            raise SettingRefused(f"{item['label']}: enter a value, or remove the one that is set.")
    linked = _linked(rec)
    plain = {key: value for key, value in checked.items() if items[key]["type"] != "secret"}
    for key in set(checked) - set(plain):
        if checked[key] is None:
            storage().delete(_secrets(plugin_id), key)
        else:
            sealed = vault.encrypt(checked[key].strip(), _secrets(plugin_id))
            storage().put(_secrets(plugin_id), key, {"value": sealed, "kept_back": key in linked})

    def update(current: dict[str, Any] | None) -> dict[str, Any]:
        merged = {**((current or {}).get("values") or {}), **plain}
        return {**(current or {}), "values": {key: value for key, value in merged.items() if value is not None}}

    storage().change(COLLECTION, plugin_id, update)
    events.publish("plugins", plugin_id, {"changed": True})
    if checked:
        audit.record(user, ip, "plugin settings changed", detail=f"{plugin_id}: {', '.join(sorted(checked))}")
    return sorted(checked)


# ---------------------------------------------------------------- projects


def projects_of(plugin_id: str) -> dict[str, Any]:
    """{"all": bool, "projects": [ids]}: where the plugin is on. Nowhere until an administrator says so."""
    found = _document(plugin_id).get("projects") or {}
    return {"all": found.get("all") is True, "projects": [str(p) for p in found.get("projects") or []]}


def on_for(plugin_id: str, project_id: str | None) -> bool:
    """Whether the plugin is on for the project; for what belongs to no project (None): only while it is on for all."""
    found = projects_of(plugin_id)
    return bool(found["all"] or (project_id and project_id in found["projects"]))


def set_projects(plugin_id: str, everywhere: bool, project_ids: list[str], user: str, ip: str | None) -> None:
    from sudoo import projects

    chosen = sorted(set(project_ids))
    if any(projects.get(project_id) is None for project_id in chosen):
        raise SettingRefused("One of these projects does not exist any more. Reload the page.")
    _change(plugin_id, projects={"all": everywhere, "projects": chosen})
    where = "every project" if everywhere else ", ".join(chosen) or "no project"
    audit.record(user, ip, "plugin projects changed", detail=f"{plugin_id}: {where}")


# ---------------------------------------------------------------- hosts


APPROVED_PARTS = ("host", "port", "paths", "secret", "header", "prefix")


def fingerprint(destination: Mapping[str, Any]) -> str:
    """What an approval is for: where requests go and with which credential, not the text beside it."""
    kept = {key: destination[key] for key in ("name", *APPROVED_PARTS)}
    return hashlib.sha256(json.dumps(kept, sort_keys=True).encode()).hexdigest()


def _approval(destination: Mapping[str, Any]) -> dict[str, Any]:
    """What is saved of an approval: its fingerprint, and the details to compare a later version with."""
    return {"fingerprint": fingerprint(destination), "was": {key: destination[key] for key in APPROVED_PARTS}}


def _saved_approval(plugin_id: str, name: str) -> dict[str, Any] | None:
    found = (_document(plugin_id).get("hosts") or {}).get(name)
    return {"fingerprint": found} if isinstance(found, str) else found  # saved by an older panel


def approved(plugin_id: str, destination: Mapping[str, Any]) -> bool:
    found = _saved_approval(plugin_id, destination["name"])
    return found is not None and found["fingerprint"] == fingerprint(destination)


def _shown(plugin_id: str, destination: Mapping[str, Any]) -> dict[str, Any]:
    """A destination on the settings page. `changed`: it was approved, but not as it is now; `was`: what was approved,
    None when that is not known."""
    found = _saved_approval(plugin_id, destination["name"])
    now = approved(plugin_id, destination)
    return {
        **destination,
        "approved": now,
        "changed": found is not None and not now,
        "was": None if now or found is None else found.get("was"),
        "fingerprint": fingerprint(destination),
    }


def approve(rec: Mapping[str, Any], name: str, print_seen: str, value: bool, user: str, ip: str | None) -> None:
    """Approve or withdraw a destination. `print_seen`: the fingerprint the administrator was shown, so an update of
    the plugin in between is not approved unseen."""
    destination = next((found for found in destinations(rec) if found["name"] == name), None)
    if destination is None:
        raise SettingRefused("This plugin does not declare this address.")
    if value and print_seen != fingerprint(destination):
        raise SettingRefused("The plugin changed meanwhile. Reload the page and look at the address again.")

    def update(current: dict[str, Any] | None) -> dict[str, Any]:
        hosts = {**((current or {}).get("hosts") or {})}
        hosts.pop(name, None)
        if value:
            hosts[name] = _approval(destination)
        return {**(current or {}), "hosts": hosts}

    storage().change(COLLECTION, str(rec["id"]), update)
    events.publish("plugins", str(rec["id"]), {"changed": True})
    what = "plugin address approved" if value else "plugin address approval withdrawn"
    audit.record(user, ip, what, detail=f"{rec['id']}: {destination['host']}:{destination['port']}")


# ---------------------------------------------------------------- the whole picture


def missing(rec: Mapping[str, Any]) -> list[str]:
    """The keys of the required settings without a value: the plugin is not ready until there are none."""
    current = values(rec)
    again = asked_again(rec)
    return [
        item["key"]
        for item in declared(rec)
        if item.get("required")
        and (
            item["key"] in again or not secret_is_set(str(rec["id"]), item["key"])
            if item["type"] == "secret"
            else current[item["key"]] in (None, "")
        )
    ]


def ready(rec: Mapping[str, Any]) -> bool:
    """Whether everything the plugin needs was given: its required settings, and approval of its addresses."""
    return not missing(rec) and all(approved(str(rec["id"]), found) for found in destinations(rec))


def describe(rec: Mapping[str, Any]) -> dict[str, Any]:
    """The plugin's settings page: never the value of a secret, only whether it is set."""
    plugin_id = str(rec["id"])
    again = asked_again(rec)
    current = values(rec)
    return {
        "settings": [
            {
                "key": item["key"],
                "type": item["type"],
                "label": item.get("label") or item["key"],
                "label_ar": item.get("label_ar"),
                "description": item.get("description") or "",
                "description_ar": item.get("description_ar"),
                "choices": item.get("choices") or [],
                "minimum": item.get("minimum"),
                "maximum": item.get("maximum"),
                "max_length": item.get("max_length") or (SECRET_MAX if item["type"] == "secret" else STRING_MAX),
                "required": bool(item.get("required")),
                "editable": item.get("editable") is not False,
                "default": None if item["type"] == "secret" else item.get("default"),
                "value": None if item["type"] == "secret" else current[item["key"]],
                "is_set": secret_is_set(plugin_id, item["key"]) if item["type"] == "secret" else None,
                "ask_again": item["key"] in again,
            }
            for item in declared(rec)
        ],
        "projects": projects_of(plugin_id),
        "hosts": [_shown(plugin_id, found) for found in destinations(rec)],
        "missing": missing(rec),
        "ready": ready(rec),
    }


def forget(plugin_id: str) -> None:
    """The plugin was uninstalled: its settings, secrets, projects and approvals go with it."""
    storage().delete(COLLECTION, plugin_id)
    for key in storage().all(_secrets(plugin_id)):
        storage().delete(_secrets(plugin_id), key)
