"""One result per deploy: what happened to the modules a build upgraded, read from Odoo's log of its job, kept with
the build next to its code (projects/builds.py), so a green build never hides a failed module upgrade.

    state           not_run (no module was upgraded), upgraded (Odoo finished loading and no module failed),
                    failed (a module failed or was skipped, or the registry did not load), unknown (the log does not
                    say how it ended)
    requested       the modules the job asked Odoo to upgrade (job.details["modules_upgrade"], instances/operations.py)
    upgraded        those of them Odoo finished with, neither failed nor skipped
    failed          modules named by an error: a view or data file that does not parse (from the file's path), an
                    error of the module's own code (an "odoo.addons.<module>" logger); every requested module when the
                    registry failed to load
    skipped         modules Odoo did not load (missing dependencies or manifest, not installable)
    view_errors     the lines that name the failing view or data file
    schema_errors   Odoo's schema warnings (a column it could not change)

Only Odoo's own log lines are read; nothing is run.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterable
from typing import Any

KEPT = 10  # lines of each kind kept with a build

_LINE = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d+ \d+ (\w+) \S+ (\S+): (.*)$")
_DONE = re.compile(r"^(\d+ modules loaded in |Modules loaded\.)")
_MISSING = re.compile(r"Some modules are not loaded, some dependencies or manifest may be missing: (\[.*\])")
_NOT_INSTALLABLE = re.compile(r"module ([\w.]+): not installable, skipped")
_PARSING = re.compile(r"while parsing (\S*?/([\w.]+)/(?:views|data|security|report|wizard|demo|static)/\S+)")
_ADDON_LOGGER = re.compile(r"^odoo\.addons\.([\w]+)(?:\.|$)")
_SCHEMA = ("odoo.schema", "odoo.models.schema")


def _names(text: str) -> list[str]:
    try:
        found = ast.literal_eval(text)
    except (ValueError, SyntaxError):
        return []
    return [str(n) for n in found if isinstance(n, str)] if isinstance(found, list | tuple | set) else []


def summarise(log: str, requested: Iterable[str] | None) -> dict[str, Any]:
    wanted = sorted(set(requested or ()))
    failed: set[str] = set()
    skipped: set[str] = set()
    views: list[str] = []
    schema: list[str] = []
    done = registry_failed = False
    for raw in log.splitlines():
        text = raw.strip()
        parsing = _PARSING.search(text)
        if parsing:
            failed.add(parsing[2])
            views.append(text[parsing.start() :][:300])
            continue
        match = _LINE.match(text)
        if not match:
            continue
        level, logger, message = match[1], match[2], match[3]
        if logger == "odoo.modules.loading" and _DONE.match(message):
            done = True
        elif missing := _MISSING.search(message):
            skipped.update(_names(missing[1]))
        elif not_installable := _NOT_INSTALLABLE.search(message):
            skipped.add(not_installable[1])
        elif logger == "odoo.modules.registry" and "Failed to load registry" in message:
            registry_failed = True
        elif logger in _SCHEMA and level in ("WARNING", "ERROR"):
            schema.append(message[:300])
        elif level in ("ERROR", "CRITICAL") and (addon := _ADDON_LOGGER.match(logger)) and addon[1] != "base":
            failed.add(addon[1])
    if registry_failed:
        failed.update(wanted)
    if not wanted:
        state = "not_run"
    elif failed or skipped:
        state = "failed"
    else:
        state = "upgraded" if done else "unknown"
    upgraded = [m for m in wanted if m not in failed and m not in skipped] if done else []
    return {
        "state": state,
        "requested": wanted,
        "upgraded": upgraded,
        "failed": sorted(failed),
        "skipped": sorted(skipped),
        "view_errors": views[:KEPT],
        "schema_errors": schema[:KEPT],
    }


def not_upgraded(found: dict[str, Any]) -> list[str]:
    """The modules that failed or were skipped, in order, each once."""
    return sorted(set(found["failed"]) | set(found["skipped"]))
