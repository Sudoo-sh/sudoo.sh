"""The results of a build's code checks, kept with the build.

Storage: collection "build_checks", one document per build (key: the build's id): {"build", "project", "branch",
"instance", "stage", "status" (running, done), "started_at", "finished_at", "results": [{"id", "name", "kind",
"status", "seconds", "summary", "output", "cut"}]}. A result's status:

    queued, running   not finished yet
    pass              the check found nothing
    warning           the check found something (in this version every check only reports: warning level)
    timed_out         stopped after its minutes
    not_run           nothing to check (no static/ folder, no .pre-commit-config.yaml, no module to test), or the
                      repository's hooks need a network checks do not get
    unavailable       the check could not run (no image, its container could not start, the panel restarted)
    replaced          a newer build of the instance exists, so it was not finished (CHECKS_REPLACE_OLDER): neither a
                      failure nor a warning

Output is plain text, cut to CHECKS_OUTPUT_KB and passed through the secret scrubber before it is stored. The build
keeps a summary of the checks (builds.set_checks) for its card and the branch list's badge; the results of builds
a branch no longer keeps (PROJECT_BUILDS_KEPT) are removed.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Mapping, Sequence
from typing import Any

from sudoo.projects import builds
from sudoo.storage import Document, storage

COLLECTION = "build_checks"
FINISHED = ("pass", "warning", "timed_out", "not_run", "unavailable", "replaced")
CUT_OFF = "The panel restarted before this check finished."
REPLACED = "Replaced by a newer push"
_lock = threading.Lock()


def read(build_id: str) -> Document | None:
    found = storage().get(COLLECTION, build_id)
    return dict(found) if found else None


def summary(doc: Mapping[str, Any]) -> dict[str, Any]:
    """What a build shows of its checks: the overall status (running, pass, warning, unavailable, or replaced when a
    newer build came before they ended) and the counts."""
    found = list(doc.get("results") or [])
    count = {s: sum(1 for r in found if r.get("status") == s) for s in FINISHED}
    if doc.get("status") == "running":
        status = "running"
    elif count["replaced"]:
        status = "replaced"
    elif count["warning"] or count["timed_out"]:
        status = "warning"
    elif count["unavailable"]:
        status = "unavailable"
    else:
        status = "pass"
    return {
        "status": status,
        "total": len(found) - count["not_run"] - count["replaced"],
        "passed": count["pass"],
        "warnings": count["warning"] + count["timed_out"],
        "not_run": count["not_run"],
        "unavailable": count["unavailable"],
    }


def _publish(doc: Mapping[str, Any]) -> None:
    builds.set_checks(str(doc["project"]), str(doc["branch"]), str(doc["build"]), summary(doc))


def _change(build_id: str, fn: Any) -> Document | None:
    changed: list[Document] = []

    def apply(found: Document | None) -> Document | None:
        if found is None:
            return None
        doc = fn(dict(found))
        changed.append(doc)
        return doc

    with _lock:
        storage().change(COLLECTION, build_id, apply)
    if changed:
        _publish(changed[0])
        return changed[0]
    return None


def start(build_id: str, where: Mapping[str, Any], checks: Sequence[Mapping[str, Any]]) -> Document:
    """A build's checks start: every one queued."""
    doc: Document = {
        "build": build_id,
        "project": where["project"],
        "branch": where["branch"],
        "instance": where["instance"],
        "stage": where["stage"],
        "status": "running",
        "started_at": time.time(),
        "finished_at": None,
        "results": [
            {"id": c["id"], "name": c["name"], "kind": c["kind"], "status": "queued", "seconds": None,
             "summary": "", "output": "", "cut": False}  # fmt: skip
            for c in checks
        ],
    }
    with _lock:
        storage().put(COLLECTION, build_id, doc)
    _publish(doc)
    return doc


def record(build_id: str, check_id: str, **values: Any) -> None:
    """Set a check's result (status, seconds, summary, output, cut)."""

    def apply(doc: Document) -> Document:
        doc["results"] = [
            {**r, **values} if r["id"] == check_id and r["status"] != "replaced" else r for r in doc["results"]
        ]
        return doc

    _change(build_id, apply)


def replaced(build_id: str) -> bool:
    """Whether a newer build replaced the checks of this one (or its results are gone)."""
    found = read(build_id)
    return found is None or any(r.get("status") == "replaced" for r in found.get("results") or [])


def replace_older(instance: str, build_id: str) -> list[str]:
    """Build `build_id` of `instance` is newer: the checks of its other builds that did not finish are "replaced".
    Returns those builds."""

    def apply(doc: Document) -> Document:
        doc["results"] = [
            r if r["status"] in FINISHED else {**r, "status": "replaced", "summary": REPLACED} for r in doc["results"]
        ]
        return {**doc, "status": "done", "finished_at": time.time()}

    older = [key for key, doc in storage().all(COLLECTION).items()
             if key != build_id and doc.get("instance") == instance and doc.get("status") == "running"]  # fmt: skip
    for key in older:
        _change(key, apply)
    return older


def finish(build_id: str) -> None:
    def apply(doc: Document) -> Document:
        doc["results"] = [
            r if r["status"] in FINISHED else {**r, "status": "unavailable", "summary": r.get("summary") or CUT_OFF}
            for r in doc["results"]
        ]
        return {**doc, "status": "done", "finished_at": time.time()}

    doc = _change(build_id, apply)
    if doc is not None:
        prune(str(doc["project"]), str(doc["branch"]))


def prune(project_id: str, branch: str) -> None:
    """Remove the results of the branch's builds its history no longer keeps."""
    kept = {e["id"] for e in builds.history(project_id, branch) if e.get("type") == "build"}
    for key, doc in storage().all(COLLECTION).items():
        if doc.get("project") == project_id and doc.get("branch") == branch and key not in kept:
            storage().delete(COLLECTION, key)


def forget_project(project_id: str) -> None:
    for key, doc in storage().all(COLLECTION).items():
        if doc.get("project") == project_id:
            storage().delete(COLLECTION, key)


def cut_off() -> None:
    """When the panel starts: checks left running by a restart are unavailable."""
    for key, doc in storage().all(COLLECTION).items():
        if doc.get("status") == "running":
            finish(key)
