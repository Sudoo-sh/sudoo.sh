"""Who does what in selling: the approval layers of orders and their members, the specialists who give demos and
their working hours, and the leads of the Suggestions board. One document (storage "sales_team", key "config"),
changed by people with orders.manage (layers), demos.manage (specialists) or suggestions.manage (leads).

    layers        [{"id", "name", "kind": "finance" | "technical", "members": [account]}], in the order an order
                  passes them: every finance layer before every technical one, at least one of each
    specialists   [{"name": account, "hours": "mon-fri 09:00-17:00" | ""}]: "" uses DEMO_WORKING_HOURS
    leads         [account]: besides suggestions.manage, who sets a suggestion's status

Members are the panel owner's people (never client accounts); an account that is deleted or disabled simply stops
counting. Every change is audit-logged by the API.
"""

from __future__ import annotations

import re
import time
from collections.abc import Iterable, Mapping
from typing import Any

from sudoo import accounts, roles
from sudoo.storage import Document, storage

from . import hours as working

COLLECTION = "sales_team"
KEY = "config"
KINDS = ("finance", "technical")
LAYER_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
MAX_LAYERS = 6
MAX_MEMBERS = 50
DEFAULT_LAYERS: list[dict[str, Any]] = [
    {"id": "finance", "name": "Finance", "kind": "finance", "members": []},
    {"id": "technical", "name": "Technical", "kind": "technical", "members": []},
]


def config() -> dict[str, Any]:
    found = storage().get(COLLECTION, KEY) or {}
    return {
        "layers": [dict(layer) for layer in found.get("layers") or DEFAULT_LAYERS],
        "specialists": [dict(s) for s in found.get("specialists") or []],
        "leads": list(found.get("leads") or []),
        "changed_by": found.get("changed_by"),
        "changed_at": found.get("changed_at"),
    }


def _active(name: str) -> bool:
    account = accounts.get(name)
    if account is None:
        return False
    return not accounts.is_disabled(account) and str(account.get("role")) != roles.CLIENT


def _people(names: Iterable[Any], what: str) -> list[str]:
    found: list[str] = []
    for name in names:
        if not isinstance(name, str) or not name:
            raise ValueError(f"{what}: give account names.")
        account = accounts.get(name)
        if account is None:
            raise ValueError(f"{what}: there is no account {name}.")
        if str(account.get("role")) == roles.CLIENT:
            raise ValueError(f"{what}: {name} is a client account; only the panel's own people can be chosen.")
        if name not in found:
            found.append(name)
    if len(found) > MAX_MEMBERS:
        raise ValueError(f"{what}: at most {MAX_MEMBERS} people.")
    return found


def check_layers(value: Any) -> list[dict[str, Any]]:
    """The layers as given, checked (ValueError says what is wrong)."""
    if not isinstance(value, list) or not 2 <= len(value) <= MAX_LAYERS:
        raise ValueError(f"Give between 2 and {MAX_LAYERS} layers.")
    layers: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, Mapping):
            raise ValueError("Each layer is an object with id, name, kind and members.")
        layer_id = str(item.get("id") or "")
        if not LAYER_ID.match(layer_id) or any(layer["id"] == layer_id for layer in layers):
            raise ValueError("Each layer needs its own id: lower-case letters, digits and hyphens.")
        name = str(item.get("name") or "").strip()[:60]
        if not name:
            raise ValueError("Each layer needs a name.")
        kind = item.get("kind")
        if kind not in KINDS:
            raise ValueError('A layer\'s kind is "finance" or "technical".')
        members = _people(item.get("members") or [], name)
        layers.append({"id": layer_id, "name": name, "kind": kind, "members": members})
    kinds = [layer["kind"] for layer in layers]
    if "finance" not in kinds or "technical" not in kinds:
        raise ValueError("Orders need at least one finance layer and one technical layer.")
    if kinds.index("technical") < len(kinds) - 1 - kinds[::-1].index("finance"):
        raise ValueError("Every finance layer comes before every technical layer: payment first, then installation.")
    return layers


def check_specialists(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise ValueError("Give a list of specialists.")
    found: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, Mapping):
            raise ValueError("Each specialist is an object with name and hours.")
        names = _people([item.get("name")], "Specialists")
        text = str(item.get("hours") or "").strip()[:300]
        if text:
            working.parse(text)
        if any(s["name"] == names[0] for s in found):
            raise ValueError(f"{names[0]} is listed twice.")
        found.append({"name": names[0], "hours": text})
    if len(found) > MAX_MEMBERS:
        raise ValueError(f"At most {MAX_MEMBERS} specialists.")
    return found


def save(by: str, **changes: Any) -> Document:
    """Change some of layers, specialists and leads (already checked)."""

    def apply(current: Document | None) -> Document:
        found = dict(current or {})
        found.update(changes)
        found["changed_by"] = by
        found["changed_at"] = time.time()
        return found

    stored = storage().change(COLLECTION, KEY, apply)
    assert stored is not None
    return stored


def layers() -> list[dict[str, Any]]:
    return config()["layers"]


def layers_of(name: str) -> list[dict[str, Any]]:
    """The layers `name` is a member of (none for a disabled or deleted account)."""
    if not _active(name):
        return []
    return [layer for layer in layers() if name in layer["members"]]


def specialists() -> list[dict[str, Any]]:
    return [s for s in config()["specialists"] if _active(str(s["name"]))]


def is_specialist(name: str) -> bool:
    return any(s["name"] == name for s in specialists())


def is_lead(name: str) -> bool:
    return _active(name) and name in config()["leads"]


def check_leads(value: Any) -> list[str]:
    if not isinstance(value, list):
        raise ValueError("Give a list of account names.")
    return _people(value, "Leads")
