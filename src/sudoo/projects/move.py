"""Move a whole project to another server (Task 100, part 2; private proposal, not an enabled feature).

One move document per request (collection "project_moves"). It names the project, the server it runs on and the server
it goes to, when it starts (now, or at the next default maintenance window, or at a chosen time) and the steps: one per
instance, development and staging first, production last. A move starts only when every instance is on the same
server and no other move of the project is active (one at a time: a second request answers 409).

Each instance is moved with the servers package's instance move (premium/servers.py move_instance: backup, restore,
start check, switch; the old copy is deleted after the switch and only the usual deletion backup stays; there is no
extra keep period). Nothing here backs up, restores or routes by itself.

    planned -> running -> done
                       -> rolled_back     an instance failed: the ones moved so far were moved back, in reverse order
                       -> needs_attention an instance failed and moving one back failed too: the steps say where each is
    planned -> cancelled                  before it starts
    done    -> a "move back" is a new move to the earlier server

The state is stored before every step, so a restart of the panel finds a step that was "moving" and asks where the
instance is now (premium/servers.server_of): there, the step is finished; still on the source, it is tried again.
No step is hidden in a job that only lives in memory.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable
from typing import Any

from sudoo import projects
from sudoo.config import settings
from sudoo.core import audit
from sudoo.core.shared import SharedLock
from sudoo.instances import stages
from sudoo.premium import servers
from sudoo.storage import storage

log = logging.getLogger(__name__)

COLLECTION = "project_moves"
ACTIVE = ("planned", "running")
_LOCK = SharedLock("project-moves")  # every worker process: requests and cancels come to any of them
_ORDER = {stages.DEVELOPMENT: 0, stages.STAGING: 1, stages.PRODUCTION: 2}


class MoveError(Exception):
    """The move cannot be requested or changed now: (HTTP status, sentence for people)."""

    def __init__(self, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


class Driver:
    """What the move asks of the servers package; tests replace it."""

    def server_of(self, name: str) -> str:
        return servers.server_of(name)

    def blockers(self, names: list[str], server_id: str) -> list[str]:
        return servers.move_blockers(names, server_id)

    def move(self, name: str, server_id: str, confirm_production: bool, user: str) -> None:
        servers.move_instance(name, server_id, confirm_production, user)


driver: Driver = Driver()
_sleep: Callable[[float], None] = time.sleep


# ------------------------------------------------------------------------------------------------ the documents


def get(move_id: str) -> dict[str, Any] | None:
    found = storage().get(COLLECTION, move_id)
    return dict(found) if found else None


def of_project(project_id: str) -> list[dict[str, Any]]:
    """The moves of a project, newest first."""
    found = [dict(d) for d in storage().all(COLLECTION).values() if d.get("project") == project_id]
    return sorted(found, key=lambda d: float(d.get("created") or 0), reverse=True)


def active(project_id: str) -> dict[str, Any] | None:
    return next((d for d in of_project(project_id) if d.get("state") in ACTIVE), None)


def _save(doc: dict[str, Any]) -> None:
    doc["updated"] = int(time.time())
    storage().put(COLLECTION, str(doc["id"]), doc)


def _audit(doc: dict[str, Any], event: str, ok: bool = True, detail: str = "", instance: str | None = None) -> None:
    audit.record(str(doc.get("actor") or "panel"), None, event, instance=instance, ok=ok, detail=detail[:280])


# ------------------------------------------------------------------------------------------------ requesting


def _starts(when: Any, now: float) -> float:
    """The start time: "now" (or nothing), "window" (the next default maintenance window), or a Unix time."""
    if when in (None, "", "now"):
        return now
    if when == "window":
        from sudoo import maintenance

        at, _length = maintenance.default_window()
        found = maintenance.next_at(at, now, now + 8 * 86400)
        if found is None:
            raise MoveError("No maintenance window was found in the next 8 days. Choose a time.", 409)
        return float(found)
    if isinstance(when, bool) or not isinstance(when, int | float):
        raise MoveError('"when" is "now", "window" or a time.', 400)
    if float(when) < now - 60:
        raise MoveError("That time has passed.", 400)
    return float(when)


def request(
    project_id: str,
    server_id: str,
    actor: str,
    when: Any = None,
    confirm_production: bool = False,
    *,
    now: float | None = None,
) -> dict[str, Any]:
    """Plan the move of every instance of the project to `server_id`. Raises MoveError."""
    now = time.time() if now is None else now
    if not settings.project_move:
        raise MoveError(
            "Moving projects is switched off. An administrator turns it on in Settings (PROJECT_MOVE).", 403
        )
    project = projects.get(project_id)
    if project is None:
        raise MoveError("This project does not exist.", 404)
    names = sorted(projects.instances(project_id))
    if not names:
        raise MoveError("This project has no instances to move.", 409)
    limit = int(settings.project_move_max_instances)
    if limit and len(names) > limit:
        raise MoveError(f"This project has {len(names)} instances; one move takes at most {limit}.", 409)
    where = {name: driver.server_of(name) for name in names}
    sources = set(where.values())
    if len(sources) != 1:
        raise MoveError("The instances of this project are not all on one server. Put them on one server first.")
    source = next(iter(sources))
    if source == server_id:
        raise MoveError("The project is on that server already.")
    production = [n for n in names if projects.stage_of_instance(n) == stages.PRODUCTION]
    if production and not confirm_production:
        raise MoveError(
            "This project has a production instance, which is switched off for a short time while it moves. "
            'Send {"confirm_production": true} to go on.',
            409,
        )
    reasons = driver.blockers(names, server_id)
    if reasons:
        raise MoveError("The project cannot go there now: " + " ".join(reasons), 409)
    start = _starts(when, now)
    ordered = sorted(names, key=lambda n: (_ORDER.get(projects.stage_of_instance(n), 0), n))
    with _LOCK:  # one active move per project
        if active(project_id) is not None:
            raise MoveError("This project is being moved already.")
        busy = sum(1 for d in storage().all(COLLECTION).values() if d.get("state") in ACTIVE)
        if busy >= int(settings.project_move_max_active):
            raise MoveError("Other projects are being moved. Try again when one of them is done.")
        doc: dict[str, Any] = {
            "id": uuid.uuid4().hex[:12],
            "project": project_id,
            "source": source,
            "target": server_id,
            "state": "planned",
            "start_at": start,
            "confirm_production": bool(confirm_production),
            "actor": actor,
            "created": now,
            "error": None,
            "steps": [
                {"instance": n, "stage": projects.stage_of_instance(n), "state": "pending", "error": None}
                for n in ordered
            ],
        }
        _save(doc)
    _audit(doc, "project move planned", detail=f"{project_id}: {source} to {server_id}, {len(ordered)} instances")
    return doc


def cancel(move_id: str, actor: str) -> dict[str, Any]:
    with _LOCK:
        doc = get(move_id)
        if doc is None:
            raise MoveError("There is no such move.", 404)
        if doc["state"] != "planned":
            raise MoveError("Only a move that has not started can be cancelled.")
        doc.update(state="cancelled", actor=actor)
        _save(doc)
    _audit(doc, "project move cancelled")
    return doc


def move_back(move_id: str, actor: str, now: float | None = None) -> dict[str, Any]:
    """A new move of the project to the server the finished move came from."""
    doc = get(move_id)
    if doc is None:
        raise MoveError("There is no such move.", 404)
    if doc["state"] != "done":
        raise MoveError("Only a finished move can be moved back.")
    if of_project(doc["project"])[0]["id"] != move_id:
        raise MoveError("A later move of this project exists; move back from the latest one.")
    return request(doc["project"], doc["source"], actor, "now", bool(doc.get("confirm_production")), now=now)


# ------------------------------------------------------------------------------------------------ running


def _move(doc: dict[str, Any], step: dict[str, Any], to: str) -> None:
    driver.move(step["instance"], to, bool(doc.get("confirm_production")), str(doc.get("actor") or ""))


def run(move_id: str, now: float | None = None) -> dict[str, Any]:
    """Run a planned or interrupted move to its end. Safe to call again: it continues where the stored state is."""
    now = time.time() if now is None else now
    with _LOCK:
        doc = get(move_id)
        if doc is None:
            raise MoveError("There is no such move.", 404)
        if doc["state"] not in ACTIVE:
            return doc
        if doc["state"] == "planned" and (not settings.project_move or float(doc["start_at"]) > now):
            return doc  # not yet, or switched off since it was planned
        if doc["state"] == "planned":
            names = sorted(projects.instances(doc["project"]))
            if names != sorted(step["instance"] for step in doc["steps"]) or any(
                driver.server_of(n) != doc["source"] for n in names
            ):
                doc.update(state="cancelled", error="The project changed after the move was planned. Plan it again.")
                _save(doc)
                _audit(doc, "project move cancelled", ok=False, detail=doc["error"])
                return doc
        doc["state"] = "running"
        _save(doc)
    _audit(doc, "project move started", detail=f"{doc['project']}: {doc['source']} to {doc['target']}")
    for step in doc["steps"]:
        if step["state"] == "moved":
            continue
        # a step that was "moving" when the panel stopped: ask where the instance is
        if step["state"] == "moving" and driver.server_of(step["instance"]) == doc["target"]:
            step["state"] = "moved"
            _save(doc)
            continue
        step["state"] = "moving"
        _save(doc)
        try:
            _move(doc, step, doc["target"])
        except Exception as error:  # noqa: BLE001 - any failure of a step rolls the project back
            step.update(state="failed", error=str(error)[:300])
            _save(doc)
            _audit(doc, "project move step failed", ok=False, detail=str(error), instance=step["instance"])
            return _roll_back(doc, str(error)[:300])
        step["state"] = "moved"
        _save(doc)
        _audit(doc, "project move step done", instance=step["instance"])
    doc["state"] = "done"
    _save(doc)
    _audit(doc, "project move done", detail=f"{doc['project']} is on {doc['target']}")
    return doc


def _roll_back(doc: dict[str, Any], reason: str) -> dict[str, Any]:
    """Move the instances already switched back to the source, the last one first. The failed instance never
    switched (the package leaves it where it was)."""
    stuck = False
    for step in reversed(doc["steps"]):
        if step["state"] != "moved":
            continue
        step["state"] = "moving_back"
        _save(doc)
        try:
            driver.move(
                step["instance"], doc["source"], bool(doc.get("confirm_production")), str(doc.get("actor") or "")
            )
        except Exception as error:  # noqa: BLE001 - say where it is; an administrator decides
            step.update(state="moved", error="moving back failed: " + str(error)[:260])
            stuck = True
            _audit(doc, "project move back failed", ok=False, detail=str(error), instance=step["instance"])
            continue
        step["state"] = "back"
        _save(doc)
    doc["state"] = "needs_attention" if stuck else "rolled_back"
    doc["error"] = reason
    _save(doc)
    _audit(doc, f"project move {doc['state'].replace('_', ' ')}", ok=False, detail=reason)
    return doc


def tick(now: float | None = None) -> list[str]:
    """Start the planned moves whose time has come and continue the interrupted ones; the ids it ran."""
    ran = []
    for doc in list(storage().all(COLLECTION).values()):
        if doc.get("state") in ACTIVE:
            try:
                result = run(str(doc["id"]), now)
            except Exception:  # noqa: BLE001 - one move never stops the others
                log.exception("project move %s", doc.get("id"))
                continue
            if result["state"] != "planned":
                ran.append(str(doc["id"]))
    return ran


def run_forever() -> None:  # pragma: no cover - the loop around tick()
    while True:
        tick()
        _sleep(int(settings.project_move_poll_seconds))


def moving(project_id: str | None) -> bool:
    """Whether the project's move is running: the instance and project routes refuse changes then. (A planned move
    locks nothing; it checks at its start that the project is still as planned.)"""
    return bool(project_id) and any(d.get("state") == "running" for d in of_project(str(project_id)))


def any_running() -> bool:
    return any(d.get("state") == "running" for d in storage().all(COLLECTION).values())
