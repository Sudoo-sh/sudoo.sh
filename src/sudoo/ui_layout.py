"""The interface layout: how the web app presents itself, shaped by those with the ui.customise right.

Presentation only. A rule never grants, removes or changes a permission, a plan entitlement or a route's check; the
server keeps checking everything, and a hidden page still answers by its own rules when opened by link or by Search.
A person's own choices (preferences.py, the "columns" preference) sit on top: the layout is the default they start
from.

One versioned document, stored server-side:

    {"version", "updated_by", "updated_at", "rules": [rule, ...]}

A rule is {"target", "action", "value"?, "roles"}:

    target   the id of a part the web app declares (web/src/lib/ui-layout.ts): "menu:/projects" (a menu item, by its
             path), "menu-group:selling", "overview:activity", "instance-tab:logs", "project-settings:resources",
             "column:projects.status", "portal:passes"; or, for "order", the area holding parts: "area:menu-group",
             "area:menu.workspace", "area:overview", "area:instance-tab", "area:column.projects", ...
    action   "hide" (no value; false: shown to these roles although hidden for everyone), "rename" ({"en", "ar"}: plain text, at most UI_CUSTOMISATION_NAME_MAX characters; the
             menu label and the page's title, the original name still finds it in Search) or "order" (the ids of the
             area's parts, first to last; parts not named follow in their own order, so a new part always shows)
    roles    "everyone", or a list of panel roles (roles.ROLES, the client portal's "client" included)

Hidden is a list of what is hidden, never of what is shown: anything new appears after an update. Ids the web app does
not know (a part removed by an update) are ignored by it and listed on the Customise page.

PROTECTED parts can never be hidden or renamed (the sign-in and second-factor steps, My account with its security,
the audit log, the Customise page itself, the licence); UNHIDEABLE ones (the menu groups that hold a protected item)
can be renamed and moved but not hidden. Such rules are dropped when saved or imported, and the answer lists them.

Which rules apply to a person (effective): those for everyone and those naming their role; for the same target and
action, the one naming the role wins.

Storage: collection "ui_layout", key "current"; every version in "ui_layout_versions" (key: the version number, zero
padded), the last UI_CUSTOMISATION_VERSIONS kept. Each change is one new version (a save, a reset to the default, a
revert to an earlier version, an import) and one audit-log line (web/v1/ui_layout.py).
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Iterable
from typing import Any

from sudoo import roles
from sudoo.config import settings
from sudoo.storage import Document, storage

COLLECTION = "ui_layout"
VERSIONS = "ui_layout_versions"
KEY = "current"
PERMISSION = roles.UI_CUSTOMISE
ACTIONS = ("hide", "rename", "order")
LANGUAGES = ("en", "ar")
EVERYONE = "everyone"
KIND = "sudoo-ui-layout"
SCHEMA = 1
MOST_IN_ORDER = 300

PROTECTED = frozenset(
    {
        "menu:/login",
        "menu:/setup-second-factor",
        "menu:/change-password",
        "menu:/account",
        "menu:/activity",
        "menu:/customise",
        "menu:/licence",
    }
)
"""Never hidden, never renamed: signing in and its second factor, My account (its security), the audit log, the
Customise page itself, the licence."""

UNHIDEABLE = frozenset({"menu-group:operations", "menu-group:administration"})
"""Never hidden (they hold a protected item: the audit log, the Customise page); renaming and moving them is fine."""

_TARGET = re.compile(r"^[a-z][a-z0-9.-]{0,39}:[A-Za-z0-9/_.-]{0,120}$")
_UNSAFE = re.compile(r"[<>\x00-\x1f\x7f]")
_RULE_FIELDS = frozenset({"target", "action", "value", "roles"})


class LayoutError(ValueError):
    """Rules or a file that cannot be kept; the text says which and why."""


class TooLarge(LayoutError):
    """The layout would take more than UI_CUSTOMISATION_MAX_KB."""


class Conflict(LayoutError):
    """Someone saved a newer version meanwhile."""


# ---------------------------------------------------------------- checking


def _target(value: Any, where: str) -> str:
    if not isinstance(value, str) or not _TARGET.match(value):
        raise LayoutError(f"{where}: the target must be a part's id such as menu:/projects.")
    return value


def _roles(value: Any, where: str) -> str | list[str]:
    if value == EVERYONE:
        return EVERYONE
    if not isinstance(value, list) or not value or any(r not in roles.ROLES for r in value):
        known = ", ".join(roles.ROLES)
        raise LayoutError(f'{where}: roles must be "everyone" or a list of roles ({known}).')
    return list(dict.fromkeys(value))


def _names(value: Any, where: str) -> dict[str, str]:
    if not isinstance(value, dict) or not value or set(value) - set(LANGUAGES):
        raise LayoutError(f"{where}: a new name is an object with en and/or ar.")
    most = int(settings.ui_customisation_name_max)
    names: dict[str, str] = {}
    for language, text in value.items():
        if not isinstance(text, str) or not text.strip():
            raise LayoutError(f"{where}: the {language} name is empty.")
        text = text.strip()
        if len(text) > most:
            raise LayoutError(f"{where}: a new name has at most {most} characters.")
        if _UNSAFE.search(text):
            raise LayoutError(f"{where}: a new name is plain text (no < or >, no control characters).")
        names[language] = text
    return names


def _rule(rule: Any, where: str) -> dict[str, Any]:
    if not isinstance(rule, dict) or set(rule) - _RULE_FIELDS or not {"target", "action", "roles"} <= set(rule):
        raise LayoutError(f"{where}: a rule is an object with target, action, roles and, for some, value.")
    target = _target(rule["target"], where)
    action = rule["action"]
    if action not in ACTIONS:
        raise LayoutError(f"{where}: the action must be one of {', '.join(ACTIONS)}.")
    area = target.startswith("area:")
    if area != (action == "order"):
        raise LayoutError(f"{where}: only an area (area:...) is ordered, and an area is only ordered.")
    checked: dict[str, Any] = {"target": target, "action": action}
    value = rule.get("value")
    if action == "hide":
        if value is not None and not isinstance(value, bool):
            raise LayoutError(f"{where}: hiding takes no value, or false to show it to these roles after all.")
        if value is False:
            checked["value"] = False
    elif action == "rename":
        checked["value"] = _names(value, where)
    else:
        if not isinstance(value, list) or len(value) > MOST_IN_ORDER:
            raise LayoutError(f"{where}: an order is a list of at most {MOST_IN_ORDER} parts' ids.")
        checked["value"] = list(dict.fromkeys(_target(item, where) for item in value))
    checked["roles"] = _roles(rule["roles"], where)
    return checked


def _refusal(rule: dict[str, Any]) -> str | None:
    """Why a well-formed rule cannot be kept (a protected part), or None."""
    if rule["action"] in ("hide", "rename") and rule["target"] in PROTECTED:
        return f"{rule['target']} is protected: it cannot be hidden or renamed."
    if rule["action"] == "hide" and rule["target"] in UNHIDEABLE:
        return f"{rule['target']} is protected: it holds an item that is always shown, so it cannot be hidden."
    return None


def _scope(rule: dict[str, Any]) -> tuple[str, str, tuple[str, ...]]:
    who = rule["roles"]
    return rule["target"], rule["action"], (EVERYONE,) if who == EVERYONE else tuple(sorted(who))


def check_rules(rules: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The rules to keep, each checked (LayoutError for a bad one), and those dropped as {"rule", "reason"} (protected
    parts). Of rules with the same target, action and roles, the last is kept."""
    if not isinstance(rules, list):
        raise LayoutError("The rules must be a list.")
    kept: dict[tuple[str, str, tuple[str, ...]], dict[str, Any]] = {}
    dropped: list[dict[str, Any]] = []
    for number, given in enumerate(rules, 1):
        rule = _rule(given, f"Rule {number}")
        reason = _refusal(rule)
        if reason:
            dropped.append({"rule": rule, "reason": reason})
            continue
        scope = _scope(rule)
        kept.pop(scope, None)  # the last one, in its own place
        kept[scope] = rule
    return list(kept.values()), dropped


def effective(rules: Iterable[dict[str, Any]], role: str) -> list[dict[str, Any]]:
    """The rules that apply to `role`: for each target and action, the one naming the role, else the one for
    everyone."""
    chosen: dict[tuple[str, str], dict[str, Any]] = {}
    for rule in rules:
        mine = rule["roles"] != EVERYONE and role in rule["roles"]
        if not mine and rule["roles"] != EVERYONE:
            continue
        key = (rule["target"], rule["action"])
        if mine or chosen.get(key, {}).get("roles", EVERYONE) == EVERYONE:
            chosen[key] = rule
    return list(chosen.values())


# ---------------------------------------------------------------- storing


def _empty() -> dict[str, Any]:
    return {"version": 0, "updated_by": None, "updated_at": None, "rules": []}


def current() -> dict[str, Any]:
    """The layout now (version 0 and no rules until someone changes it)."""
    found = storage().get(COLLECTION, KEY)
    return {**_empty(), **found} if found else _empty()


def max_bytes() -> int:
    return int(settings.ui_customisation_max_kb) * 1024


def _size(value: Any) -> int:
    return len(json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode())


def _keep(rules: list[dict[str, Any]], by: str, change: str, expected: int | None) -> dict[str, Any]:
    if _size(rules) > max_bytes():
        raise TooLarge(f"The interface layout may take at most {settings.ui_customisation_max_kb} KB.")
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    def apply(found: Document | None) -> Document:
        version = int((found or {}).get("version") or 0)
        if expected is not None and expected != version:
            raise Conflict("Someone changed the layout meanwhile. Reload it and make your changes again.")
        return {"version": version + 1, "updated_by": by, "updated_at": stamp, "rules": rules}

    stored = storage().change(COLLECTION, KEY, apply)
    assert stored is not None
    number = int(stored["version"])
    storage().put(VERSIONS, f"{number:09d}", {**stored, "change": change})
    keep = int(settings.ui_customisation_versions)
    for key in sorted(storage().all(VERSIONS))[:-keep]:
        storage().delete(VERSIONS, key)
    return {**_empty(), **stored}


def save(rules: Any, *, by: str, expected: int | None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Keep `rules` as a new version, refused (Conflict) unless the layout is still at `expected`. Returns the layout
    and the rules dropped (protected parts)."""
    kept, dropped = check_rules(rules)
    return _keep(kept, by, "save", expected), dropped


def reset(*, by: str) -> dict[str, Any]:
    """Back to the default (no rules), as a new version."""
    return _keep([], by, "reset", None)


def revert(version: int, *, by: str) -> dict[str, Any]:
    """An earlier version's rules as a new version (LookupError when it is no longer kept)."""
    found = storage().get(VERSIONS, f"{int(version):09d}")
    if not found:
        raise LookupError(f"Version {version} is not kept any more.")
    kept, _ = check_rules(found.get("rules") or [])  # today's protected parts stay protected
    return _keep(kept, by, f"revert:{int(version)}", None)


def versions() -> list[dict[str, Any]]:
    """The versions kept, newest first: who, when, what kind of change and how many rules."""
    found = storage().all(VERSIONS)
    return [
        {
            "version": doc["version"],
            "updated_by": doc.get("updated_by"),
            "updated_at": doc.get("updated_at"),
            "change": doc.get("change", "save"),
            "rules": len(doc.get("rules") or []),
        }
        for _, doc in sorted(found.items(), reverse=True)
    ]


def for_role(role: str) -> dict[str, Any]:
    """What the web app of a person with `role` needs: the version and the rules that apply to them (none while
    UI_CUSTOMISATION is off)."""
    layout = current()
    on = bool(settings.ui_customisation)
    return {"version": layout["version"], "rules": effective(layout["rules"], role) if on else [], "enabled": on}


# ---------------------------------------------------------------- export and import


def export() -> dict[str, Any]:
    """The layout as a file another panel can import."""
    layout = current()
    return {"kind": KIND, "schema": SCHEMA, "version": layout["version"], "rules": layout["rules"]}


def read_import(document: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The rules of an exported file, checked like a save (LayoutError for a file of another kind or schema, an
    unknown action, a name with markup, a layout too large), and those dropped (protected parts)."""
    if not isinstance(document, dict) or document.get("kind") != KIND:
        raise LayoutError("This is not an interface layout exported from Sudoo.sh.")
    if document.get("schema") != SCHEMA:
        raise LayoutError(f"This file's schema ({document.get('schema')}) is not one this panel reads ({SCHEMA}).")
    if "rules" not in document:
        raise LayoutError("This file has no rules.")
    if _size(document["rules"]) > max_bytes():
        raise TooLarge(f"The interface layout may take at most {settings.ui_customisation_max_kb} KB.")
    return check_rules(document["rules"])


def apply_import(document: Any, *, by: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Import a file as a new version."""
    rules, dropped = read_import(document)
    return _keep(rules, by, "import", None), dropped
