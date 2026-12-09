"""An upload link for a client's Odoo.sh backup (part of the guided move, projects/odoosh_move.py).

A member with projects.move makes the link for ONE move and ONE branch and sends it to the client themselves; the panel
never e-mails it. The client needs no account. What the link can do:

    open      say which project, branch and Odoo version the file is for, and what the link allows
    upload    one file, in the usual resumable pieces (instances/imports.py), bound to the link and not to a person
    finish    check the file (format, size, Odoo version) and close the link: it is single use

It cannot read anything else: no project data, no other branch, no file, no list, and it never starts an import. The
member who made the link sees "file received", looks at the check and attaches the file to the move.

Only a SHA-256 hash of the code is stored (the code has 256 bits and is shown once, when the link is made). A link ends
when it is used, revoked, expired (ODOOSH_CLIENT_LINK_DAYS), when its move or branch is over, or when
ODOOSH_CLIENT_LINK_ENABLED is off. Every make, open, upload, finish, revoke and refusal is audited. Wrong codes are
counted per address (ODOOSH_CLIENT_LINK_FAILURES_PER_MINUTE); the answer to any wrong, ended or unknown code is the
same, so a code cannot be told from one that never existed.

Collection "odoosh_links": {id, hash, move, project, branch, instance, by, created, expires, state, upload, file}
with state "open" -> "received" (finished) | "revoked".
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
import uuid
from typing import Any

from sudoo.config import settings
from sudoo.core import audit
from sudoo.core.shared import SharedLock
from sudoo.instances import imports
from sudoo.projects import odoosh_move as move
from sudoo.storage import storage

COLLECTION = "odoosh_links"
USER_PREFIX = "link:"
_LOCK = SharedLock("odoosh-links")
CODE_RE = r"^[A-Za-z0-9_-]{43}$"


class LinkError(Exception):
    """(HTTP status, sentence for people). Every refusal of a code is the same 404."""

    def __init__(self, message: str, status: int = 404) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


GONE = "This link does not work (any more). Ask the person who sent it for a new one."


def _hash(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def _audit(doc: dict[str, Any] | None, event: str, who: str, ok: bool = True, detail: str = "") -> None:
    by = f" (made by {doc['by']})" if doc else ""
    audit.record(who, None, f"odoo.sh upload link: {event}{by}", instance=None, ok=ok, detail=detail[:280])


def get(link_id: str) -> dict[str, Any] | None:
    found = storage().get(COLLECTION, link_id)
    return dict(found) if found else None


def of_move(move_id: str) -> list[dict[str, Any]]:
    found = [dict(d) for d in storage().all(COLLECTION).values() if d.get("move") == move_id]
    return sorted(found, key=lambda d: float(d.get("created") or 0), reverse=True)


def _save(doc: dict[str, Any]) -> None:
    storage().put(COLLECTION, str(doc["id"]), doc)


def public(doc: dict[str, Any]) -> dict[str, Any]:
    """A link as the member who made it sees it (never the code, which is not kept)."""
    return {
        key: doc.get(key)
        for key in ("id", "move", "project", "branch", "by", "created", "expires", "state", "file", "revoked_by")
    }


def _step_open(doc: dict[str, Any]) -> dict[str, Any] | None:
    """The move step the link is for, while the move and the branch can still take a file."""
    found = move.get(str(doc["move"]))
    if found is None or found.get("state") not in move.ACTIVE:
        return None
    step = next((s for s in found["steps"] if s["branch"] == doc["branch"]), None)
    if step is None or step["state"] in ("importing", "imported", "healthy", "skipped"):
        return None
    return step


def make(move_id: str, branch: str, actor: str, *, now: float | None = None) -> tuple[dict[str, Any], str]:
    """Make a link for one branch of an active move; returns (the link, the code, shown once). An earlier open link of
    that branch is revoked. Raises LinkError (409 or 403)."""
    now = time.time() if now is None else now
    if not settings.odoosh_client_link_enabled:
        raise LinkError("Upload links are switched off on this panel.", 403)
    doc = move.get(move_id)
    if doc is None or doc.get("state") not in move.ACTIVE:
        raise LinkError("This move is over or does not exist.", 409)
    step = next((s for s in doc["steps"] if s["branch"] == branch), None)
    if step is None or not step.get("instance"):
        raise LinkError("This move has no such branch.", 404)
    if step["state"] not in ("waiting", "file_ready", "failed"):
        raise LinkError("This branch has its database already.", 409)
    code = secrets.token_urlsafe(32)
    link = {
        "id": uuid.uuid4().hex[:12], "hash": _hash(code), "move": move_id, "project": doc["project"],
        "branch": branch, "instance": step["instance"], "by": actor, "created": now,
        "expires": now + settings.odoosh_client_link_days * 86400, "state": "open", "upload": None, "file": None,
    }  # fmt: skip
    with _LOCK:
        for older in of_move(move_id):
            if older["branch"] == branch and older["state"] == "open":
                older.update(state="revoked", revoked_by=actor)
                _save(older)
        _save(link)
    _audit(link, "made", actor, detail=f"{doc['project']} {branch}")
    return link, code


def revoke(link_id: str, actor: str) -> dict[str, Any]:
    with _LOCK:
        doc = get(link_id)
        if doc is None:
            raise LinkError("There is no such link.", 404)
        if doc["state"] != "open":
            raise LinkError("This link is not open any more.", 409)
        doc.update(state="revoked", revoked_by=actor)
        _save(doc)
    _audit(doc, "revoked", actor)
    return doc


def resolve(code: str, who: str) -> dict[str, Any]:
    """The open link of `code` (`who`: the caller's address, for the audit); LinkError(GONE) for anything else."""
    import re

    doc: dict[str, Any] | None = None
    if re.match(CODE_RE, code or ""):
        digest = _hash(code)
        doc = next(
            (d for d in storage().all(COLLECTION).values() if hmac.compare_digest(str(d.get("hash")), digest)), None
        )
    reason = ""
    if doc is None:
        reason = "unknown"
    elif not settings.odoosh_client_link_enabled:
        reason = "switched off"
    elif doc["state"] != "open":
        reason = doc["state"]
    elif float(doc["expires"]) < time.time():
        reason = "expired"
    elif _step_open(doc) is None:
        reason = "move or branch over"
    if reason:
        _audit(doc, "refused", f"address {who}", ok=False, detail=reason)
        raise LinkError(GONE)
    assert doc is not None
    return dict(doc)


def info(doc: dict[str, Any]) -> dict[str, Any]:
    """What the client's page may show: the branch name, the Odoo version, the limits and the file once it is received."""
    step = _step_open(doc) or {}
    return {
        "branch": doc["branch"],
        "version": step.get("version"),
        "expires": doc["expires"],
        "max_bytes": imports.max_bytes(),
        "formats": list(imports.FORMATS),
    }


def start_upload(doc: dict[str, Any], file_name: str, size: int, who: str) -> dict[str, Any]:
    """The one upload of the link. A second start while one is under way replaces it (a lost page can begin again)."""
    with _LOCK:
        doc = get(doc["id"]) or doc
        if doc["state"] != "open":
            raise LinkError(GONE)
        if doc.get("upload"):
            imports.remove(str(doc["upload"]))
        meta = imports.start(doc["instance"], USER_PREFIX + doc["id"], file_name, size)
        doc["upload"] = meta["id"]
        _save(doc)
    _audit(doc, "upload started", f"address {who}", detail=f"{size} bytes")
    return meta


def upload_of(doc: dict[str, Any], upload_id: str) -> dict[str, Any]:
    """The upload of this link; LinkError(GONE) for any other id (another link's, another instance's)."""
    fresh = get(doc["id"]) or doc
    if not fresh.get("upload") or fresh["upload"] != upload_id:
        raise LinkError(GONE)
    meta = imports.get(upload_id, fresh["instance"], USER_PREFIX + fresh["id"])
    if meta is None:
        raise LinkError(GONE)
    return meta


def finish(doc: dict[str, Any], who: str) -> dict[str, Any]:
    """Check the finished upload and close the link (single use). Raises imports.ImportProblem for a bad file; the link
    stays open then, so the client can send a corrected file."""
    with _LOCK:
        doc = get(doc["id"]) or doc
        if doc["state"] != "open" or not doc.get("upload"):
            raise LinkError(GONE)
        meta = upload_of(doc, str(doc["upload"]))
        if meta["received"] != meta["size"]:
            raise imports.ImportProblem("The file has not arrived completely yet.")
        step = _step_open(doc)
        if step is None:
            raise LinkError(GONE)
        found = imports.check_file(meta, step["version"])
        doc.update(
            state="received",
            file={"name": meta["file_name"], "size": meta["size"], "version": found.get("version"), "at": time.time()},
        )
        _save(doc)
    _audit(doc, "file received", f"address {who}", detail=f"{doc['branch']} {meta['size']} bytes")
    return doc


def attach(link_id: str, actor: str) -> dict[str, Any]:
    """The member attaches the received file to the move's branch (as an upload they made would be)."""
    doc = get(link_id)
    if doc is None:
        raise LinkError("There is no such link.", 404)
    if doc["state"] != "received" or not doc.get("upload"):
        raise LinkError("No file was received through this link.", 409)
    try:
        moved = move.attach_file(
            doc["move"], doc["branch"], str(doc["upload"]), actor, uploader=USER_PREFIX + doc["id"]
        )
    except move.MoveError as error:
        raise LinkError(error.message, error.status) from error
    _audit(doc, "file attached to the move", actor, detail=doc["branch"])
    return moved
