"""The cutover checklist of a production upgrade or move: what to agree on before production goes down.

The steps are CUTOVER_CHECKLIST_STEPS, in order:

    downtime      the downtime is estimated (downtime_minutes) and agreed with the people who use it
    freeze        writes are frozen: users are told to stop working, integrations are paused
    final_backup  a final backup is taken right before (the panel takes one too; this one is the person's check)
    notify        the users are told when it starts and ends
    verify        the checks after it are written down: sign in, open the main documents, send a test e-mail
    backout       the way back is agreed: what happens, and who decides, if the checks fail

The person ticks them and saves; each save is kept (collection "cutover_checklists", one per production instance)
and written to the activity log with what was ticked. CUTOVER_CHECKLIST "offer" (the default) shows it and holds
nothing back; "require" holds the production upgrade (web/v1/upgrades.py) and moves of production (the engine move,
web/v1/instances.py, and a project move, web/v1/promotion.py) until a complete checklist for that operation was saved
within CUTOVER_CHECKLIST_VALID_HOURS; "off" hides it.
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from typing import Any

from sudoo.config import settings
from sudoo.storage import storage

COLLECTION = "cutover_checklists"
OPERATIONS = ("upgrade", "move")
NOTES_MAX = 1000


def steps() -> list[str]:
    return [part for part in settings.cutover_checklist_steps.split(",") if part]


def missing(doc: Mapping[str, Any]) -> list[str]:
    """The steps not ticked yet; "downtime" also needs an estimate."""
    ticked = doc.get("ticked") or {}
    found = [step for step in steps() if not ticked.get(step)]
    if "downtime" in steps() and "downtime" not in found and doc.get("downtime_minutes") is None:
        found.insert(0, "downtime")
    return found


def get(name: str) -> dict[str, Any] | None:
    return storage().get(COLLECTION, name)


def save(name: str, operation: str, ticked: Mapping[str, Any], downtime: int | None, notes: str,
         user: str) -> dict[str, Any]:  # fmt: skip
    """Keep the person's checklist for `operation` on production instance `name`."""
    doc: dict[str, Any] = {
        "operation": operation,
        "ticked": {step: ticked.get(step) is True for step in steps()},
        "downtime_minutes": downtime,
        "notes": notes.strip()[:NOTES_MAX],
        "saved_by": user,
        "saved_at": time.time(),
    }
    doc["complete"] = not missing(doc)
    storage().put(COLLECTION, name, doc)
    return doc


def ready(doc: Mapping[str, Any] | None, operation: str, now: float) -> bool:
    """Whether a saved checklist counts for `operation` now: complete, for it, and fresh."""
    if not doc or doc.get("operation") != operation or not doc.get("complete"):
        return False
    return now - float(doc.get("saved_at") or 0) < settings.cutover_checklist_valid_hours * 3600


def refusal(name: str, operation: str, now: float | None = None) -> str | None:
    """Why `operation` of production instance `name` must wait (CUTOVER_CHECKLIST "require"), or None."""
    if settings.cutover_checklist != "require":
        return None
    if ready(get(name), operation, time.time() if now is None else now):
        return None
    hours = settings.cutover_checklist_valid_hours
    return (
        f"Complete and save the cutover checklist of {name} for this {operation} first (downtime, freeze, final "
        f"backup, checks and the way back; it counts for {hours} hours)."
    )
