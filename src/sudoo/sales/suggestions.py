"""The Suggestions board: the company's own people (never client accounts) submit ideas (a feature, a Product, a
starter data idea, anything else), vote for them and comment; leads set the status with a reply.

Storage "sales_suggestions", one document per suggestion:

    id, title, body, kind ("feature" | "product" | "starter_data" | "other"), by, at
    status      new, planned, done, declined; reply: {"text", "by", "at"} with the last status change
    votes       [account]: one vote per person, given and taken back
    comments    [{"id", "by", "at", "text"}]

Leads: people with suggestions.manage and the leads named in team.py. Only the author changes or deletes their own
suggestion, and only while it is new; a lead may delete any. Everything is audit-logged.
"""

from __future__ import annotations

import re
import secrets
import time
from collections.abc import Mapping
from typing import Any

from sudoo.core import audit
from sudoo.storage import Document, storage

from . import team

COLLECTION = "sales_suggestions"
KINDS = ("feature", "product", "starter_data", "other")
STATUSES = ("new", "planned", "done", "declined")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,40}$")
MAX_COMMENTS = 200


class SuggestionError(Exception):
    def __init__(self, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.status = status


def is_lead(user: Mapping[str, Any]) -> bool:
    from sudoo.projects import access

    return "suggestions.manage" in access.role_permissions(user) or team.is_lead(str(user.get("name")))


def get(suggestion_id: str) -> Document | None:
    if not ID_RE.match(suggestion_id or ""):
        return None
    return storage().get(COLLECTION, suggestion_id)


def all_suggestions() -> list[Document]:
    return sorted(
        storage().all(COLLECTION).values(), key=lambda s: (-len(s.get("votes") or []), -float(s.get("at", 0)))
    )


def _text(data: Mapping[str, Any], key: str, limit: int, required: bool = True) -> str:
    value = data.get(key)
    if value is None and not required:
        return ""
    if not isinstance(value, str) or (required and not value.strip()):
        raise SuggestionError(f"{key} is required.", 400)
    return value.strip()[:limit]


def submit(data: Mapping[str, Any], by: str) -> Document:
    kind = data.get("kind") or "feature"
    if kind not in KINDS:
        raise SuggestionError("The kind is feature, product, starter_data or other.", 400)
    suggestion_id = secrets.token_urlsafe(9)
    found: Document = {
        "id": suggestion_id,
        "title": _text(data, "title", 140),
        "body": _text(data, "body", 4000, required=False),
        "kind": kind,
        "by": by,
        "at": time.time(),
        "status": "new",
        "reply": None,
        "votes": [by],
        "comments": [],
    }
    storage().put(COLLECTION, suggestion_id, found)
    audit.record(by, None, "suggestion submitted", detail=f"{suggestion_id}: {found['title']}")
    return found


def _change(suggestion_id: str, fn: Any) -> Document:
    result: list[Document] = []

    def apply(current: Document | None) -> Document | None:
        if current is None:
            raise SuggestionError("There is no such suggestion.", 404)
        changed = fn(dict(current))
        result.append(changed)
        return changed

    storage().change(COLLECTION, suggestion_id, apply)
    return result[0]


def vote(suggestion_id: str, by: str, on: bool) -> Document:
    def apply(found: Document) -> Document:
        votes = [name for name in found.get("votes") or [] if name != by]
        found["votes"] = [*votes, by] if on else votes
        return found

    return _change(suggestion_id, apply)


def comment(suggestion_id: str, by: str, text: str) -> Document:
    text = text.strip()[:2000]
    if not text:
        raise SuggestionError("Write a comment first.", 400)

    def apply(found: Document) -> Document:
        if len(found.get("comments") or []) >= MAX_COMMENTS:
            raise SuggestionError("This suggestion has as many comments as it can hold.", 409)
        found["comments"] = [*(found.get("comments") or []),
                             {"id": secrets.token_urlsafe(6), "by": by, "at": time.time(), "text": text}]  # fmt: skip
        return found

    changed = _change(suggestion_id, apply)
    audit.record(by, None, "suggestion commented", detail=f"{suggestion_id}: {changed['title']}")
    return changed


def set_status(suggestion_id: str, user: Mapping[str, Any], status: str, reply: str) -> Document:
    if not is_lead(user):
        raise SuggestionError("Only leads set the status of a suggestion.", 403)
    if status not in STATUSES:
        raise SuggestionError("The status is new, planned, done or declined.", 400)
    reply = reply.strip()[:2000]
    if status != "new" and not reply:
        raise SuggestionError("Write a reply: it tells everyone why.", 400)
    by = str(user.get("name"))

    def apply(found: Document) -> Document:
        found["status"] = status
        found["reply"] = {"text": reply, "by": by, "at": time.time()} if reply else None
        return found

    changed = _change(suggestion_id, apply)
    audit.record(by, None, f"suggestion {status}", detail=f"{suggestion_id}: {changed['title']}")
    return changed


def edit(suggestion_id: str, by: str, data: Mapping[str, Any]) -> Document:
    def apply(found: Document) -> Document:
        if found.get("by") != by:
            raise SuggestionError("Only the author changes a suggestion.", 403)
        if found.get("status") != "new":
            raise SuggestionError("A suggestion a lead answered cannot be changed.", 409)
        if "title" in data:
            found["title"] = _text(data, "title", 140)
        if "body" in data:
            found["body"] = _text(data, "body", 4000, required=False)
        return found

    return _change(suggestion_id, apply)


def delete(suggestion_id: str, user: Mapping[str, Any]) -> None:
    found = get(suggestion_id)
    if found is None:
        raise SuggestionError("There is no such suggestion.", 404)
    by = str(user.get("name"))
    if not is_lead(user) and (found.get("by") != by or found.get("status") != "new"):
        raise SuggestionError("Only the author (while it is new) or a lead deletes a suggestion.", 403)
    storage().delete(COLLECTION, suggestion_id)
    audit.record(by, None, "suggestion deleted", detail=f"{suggestion_id}: {found['title']}")
