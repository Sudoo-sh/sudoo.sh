"""AI support tickets: storage "ai_support_tickets", one document per ticket.

    id, project, branch, title, text, language ("en" | "ar"), source ("web" | "api")
    by           who asked: the account, or "api:<token name>"; owner: the account behind it; token_id (API only)
    external_reference, external_group     the other system's own ids (optional); content_hash
    status       queued, waiting, running, found, not_found, stopped; reason: why it waits or stopped
    estimate     what a ticket is allowed to use (the caps) and the rough size of its text; no money: price not set
    usage        {"input_tokens", "output_tokens", "tool_calls"}, filled while it runs
    timeline     [{"at", "kind", "text"}], appended only
    report       None, or {"summary", "details"}; created_at, finished_at

Who sees what: a person or token needs support.read (or support.ask for their own) and must see the branch. The
project's leads (projects.access there, or support.manage) and the asker see the full report only when the asker is a
lead or AI_SUPPORT_FULL_REPORT_TO_ASKER is on; everyone else reads the summary line. Nothing here runs an
investigation: a new ticket is queued, or waits when the monthly cap says so.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import time
from collections.abc import Mapping
from typing import Any

from sudoo import accounts, projects, roles
from sudoo.config import settings
from sudoo.core import audit
from sudoo.core.shared import SharedLock
from sudoo.projects import access
from sudoo.storage import Document, storage

from . import limits

COLLECTION = "ai_support_tickets"
LANGUAGES = ("en", "ar")
FINISHED = ("found", "not_found", "stopped")
REFERENCE_RE = re.compile(r"^[\x21-\x7e]{1,120}$")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,40}$")
MAX_TITLE = 200
MAX_TEXT = 20000
MAX_TIMELINE = 500
_LOCK = SharedLock("ai-support-tickets")  # the limit check and the new ticket together, for every process


class TicketError(Exception):
    def __init__(
        self, message: str, status: int = 409, refusal: limits.Refusal | None = None, ticket: str = ""
    ) -> None:
        super().__init__(message)
        self.status = status
        self.refusal = refusal
        self.ticket = ticket


def not_ready() -> str:
    """Why AI support cannot take a ticket (a sentence), or "" when it can."""
    if not settings.ai_support_enabled:
        return "AI support is off on this panel."
    if not settings.ai_support_model:
        return "AI support has no model yet: an administrator sets the provider's model name in the settings."
    if not settings.ai_support_api_key:
        return "AI support has no key yet: an administrator adds the key of the provider in the settings."
    return ""


def get(ticket_id: str) -> Document | None:
    return storage().get(COLLECTION, ticket_id) if ID_RE.match(ticket_id or "") else None


def all_tickets() -> list[Document]:
    return sorted(storage().all(COLLECTION).values(), key=lambda t: -float(t.get("created_at", 0)))


def _person(user: Mapping[str, Any]) -> dict[str, Any] | None:
    """The account behind `user` as a user of its own (a token acts for its owner), or None."""
    name = access.person(user)
    account = accounts.get(name) if name else None
    return {"name": name, "role": account["role"]} if account else None


def _perms(user: Mapping[str, Any]) -> frozenset[str]:
    return access.role_permissions(user)


def is_lead(user: Mapping[str, Any], project: Mapping[str, Any], branch: str) -> bool:
    """A lead of the project: the account (a token's owner) manages its access there, or may manage every ticket."""
    person = _person(user)
    if person is None:
        return False
    return "support.manage" in access.role_permissions(person) or access.manages(person, project, branch)


def _estimate(text: str) -> dict[str, Any]:
    return {
        "max_minutes": settings.ai_support_ticket_minutes,
        "max_input_tokens": settings.ai_support_ticket_input_tokens,
        "max_output_tokens": settings.ai_support_ticket_output_tokens,
        "max_tool_calls": settings.ai_support_ticket_tool_calls,
        "text_tokens": max(1, -(-len(text) // 4)),  # about four characters a token: the size of the text alone
        "price": None,  # price not set
    }


def content_hash(project: str, branch: str, title: str, text: str) -> str:
    return hashlib.sha256(json.dumps([project, branch, title, text]).encode()).hexdigest()


def _text(data: Mapping[str, Any], key: str, limit: int) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise TicketError(f"{key} is required.", 400)
    if len(value.strip()) > limit:
        raise TicketError(f"{key} is too long (at most {limit} characters).", 400)
    return value.strip()


def _may_reach(user: Mapping[str, Any], project: Mapping[str, Any], branch: str) -> None:
    if "support.ask" not in _perms(user):
        raise TicketError("Your role, or this token, cannot ask AI support (support.ask).", 403)
    person = _person(user)  # a token reaches what its owner reaches: its scope only narrows the rights
    if person is None:
        raise TicketError("This token has no account behind it any more.", 403)
    shut = access.project_shut(person, project, branch)
    if shut:
        raise TicketError(shut[1], shut[0])
    if not access.sees_branch(person, project, branch):
        raise TicketError("There is no such branch.", 404)


def create(user: Mapping[str, Any], data: Mapping[str, Any], source: str) -> tuple[Document, bool]:
    """(ticket, created). The same external reference with the same content gives the existing ticket (created is
    False); with different content it is a 409 naming that ticket."""
    problem = not_ready()
    if problem:
        raise TicketError(problem, 409)
    project_id = _text(data, "project", 80)
    branch = _text(data, "branch", 120)
    title = _text(data, "title", MAX_TITLE)
    text = _text(data, "text", MAX_TEXT)
    language = data.get("language") or "en"
    if language not in LANGUAGES:
        raise TicketError("language is en or ar.", 400)
    reference = data.get("external_reference")
    if reference is not None and (not isinstance(reference, str) or not REFERENCE_RE.match(reference)):
        raise TicketError("external_reference is 1 to 120 characters without spaces.", 400)
    group = data.get("external_group")
    if group is not None and (not isinstance(group, str) or not REFERENCE_RE.match(group)):
        raise TicketError("external_group is 1 to 120 characters without spaces.", 400)
    project = projects.get(project_id)
    if project is None:
        raise TicketError("There is no such project.", 404)
    if branch not in (project.get("branches") or {}):
        raise TicketError("There is no such branch.", 404)
    _may_reach(user, project, branch)
    owner = access.person(user)
    if owner is None:
        raise TicketError("This token has no account behind it any more.", 403)
    digest = content_hash(project_id, branch, title, text)
    new: Document = {
        "project": project_id, "branch": branch, "title": title, "text": text, "language": language,
        "source": source, "by": str(user["name"]), "owner": owner, "token_id": user.get("token_id"),
        "external_reference": reference, "external_group": group, "content_hash": digest,
        "created_at": time.time(),
    }  # fmt: skip
    with _LOCK:
        existing = all_tickets()
        if reference:
            same = next(
                (t for t in existing if t.get("external_reference") == reference and t["owner"] == owner
                 and t["project"] == project_id), None)  # fmt: skip
            if same is not None:
                if same["content_hash"] == digest:
                    return same, False
                raise TicketError(f"This reference belongs to ticket {same['id']} with other content.", 409,
                                  ticket=str(same["id"]))  # fmt: skip
        refusal = limits.check(new, existing)
        if refusal is not None:
            audit.record(str(user["name"]), None, "AI support ticket refused", ok=False, detail=refusal.code)
            raise TicketError(refusal.message, 429, refusal)
        month = limits.monthly_state(existing)
        ticket_id = secrets.token_urlsafe(9)
        status, reason = ("waiting", month["why"]) if month["waits"] else ("queued", "")
        found: Document = {
            **new, "id": ticket_id, "status": status, "reason": reason, "estimate": _estimate(text),
            "usage": {"input_tokens": 0, "output_tokens": 0, "tool_calls": 0}, "report": None,
            "finished_at": None, "timeline": [],
        }  # fmt: skip
        _note(found, "created", f"Asked by {user['name']} ({source}).")
        if status == "waiting":
            _note(found, "waiting", _WAITING[reason])
        storage().put(COLLECTION, ticket_id, found)
    audit.record(str(user["name"]), None, "AI support ticket asked", detail=f"{ticket_id}: {project_id}/{branch}")
    return found, True


_WAITING = {
    "cap_not_set": "Waiting: no monthly cap is set yet. An administrator sets one in the settings.",
    "cap_reached": "Waiting: this month's cap is used up. It continues when an administrator raises the cap or next month.",
}


def _note(ticket: Document, kind: str, text: str) -> None:
    timeline = list(ticket.get("timeline") or [])
    if len(timeline) < MAX_TIMELINE:
        timeline.append({"at": time.time(), "kind": kind, "text": text[:500]})
    ticket["timeline"] = timeline


def note(ticket_id: str, kind: str, text: str) -> Document:
    """Append to the timeline (for the code that runs the investigation)."""

    def apply(t: Document) -> Document:
        _note(t, kind, text)
        return t

    return _change(ticket_id, apply)


def _change(ticket_id: str, fn: Any) -> Document:
    result: list[Document] = []

    def apply(current: Document | None) -> Document | None:
        if current is None:
            raise TicketError("There is no such ticket.", 404)
        changed = fn(dict(current))
        result.append(changed)
        return changed

    storage().change(COLLECTION, ticket_id, apply)
    return result[0]


def cancel(ticket_id: str, user: Mapping[str, Any]) -> Document:
    """Stop a ticket that has not finished. The asker (the same token, or the same person), or someone with
    support.manage."""
    found = get(ticket_id)
    if found is None or not can_see(user, found):
        raise TicketError("There is no such ticket.", 404)
    if not (asked_by(user, found) or "support.manage" in _perms(user)):
        raise TicketError("Only the one who asked, or a person with support.manage, cancels a ticket.", 403)

    def apply(t: Document) -> Document:
        if t.get("status") in FINISHED:
            raise TicketError("This ticket has finished.", 409)
        t.update(status="stopped", reason="cancelled", finished_at=time.time())
        _note(t, "stopped", f"Cancelled by {user['name']}.")
        return t

    changed = _change(ticket_id, apply)
    audit.record(str(user["name"]), None, "AI support ticket cancelled", detail=ticket_id)
    _announce(ticket_id)
    return changed


def finish(ticket_id: str, status: str, reason: str, summary: str, details: str) -> Document:
    """Record the end of an investigation (found, not_found, stopped) with its report."""
    if status not in FINISHED:
        raise ValueError("status must be found, not_found or stopped")

    def apply(t: Document) -> Document:
        if t.get("status") in FINISHED:
            return t
        t.update(status=status, reason=reason, finished_at=time.time(),
                 report={"summary": summary[:1000], "details": details[:100000]})  # fmt: skip
        _note(t, status, summary[:300])
        return t

    changed = _change(ticket_id, apply)
    _announce(ticket_id)
    return changed


def _announce(ticket_id: str) -> None:
    """Queue the ticket.finished webhook message, when a webhook is set (once per ticket)."""
    from . import webhook  # late: webhook.py imports this module

    webhook.queue(ticket_id)


def start(ticket_id: str) -> Document:
    """queued -> running, once: the moment the investigation begins. Any other state is a 409."""

    def apply(t: Document) -> Document:
        if t.get("status") != "queued":
            raise TicketError("This ticket is not waiting to start.", 409)
        t.update(status="running", reason="", started_at=time.time())
        _note(t, "started", "The investigation started.")
        return t

    return _change(ticket_id, apply)


def add_usage(ticket_id: str, input_tokens: int = 0, output_tokens: int = 0, tool_calls: int = 0) -> Document:
    """Add what a model call or a tool call used (never negative), for the caps and the monthly count."""

    def apply(t: Document) -> Document:
        usage = dict(t.get("usage") or {})
        usage["input_tokens"] = int(usage.get("input_tokens", 0)) + max(0, int(input_tokens))
        usage["output_tokens"] = int(usage.get("output_tokens", 0)) + max(0, int(output_tokens))
        usage["tool_calls"] = int(usage.get("tool_calls", 0)) + max(0, int(tool_calls))
        t["usage"] = usage
        return t

    return _change(ticket_id, apply)


def asked_by(user: Mapping[str, Any], ticket: Mapping[str, Any]) -> bool:
    if user.get("token_id"):
        return ticket.get("token_id") == user.get("token_id")
    return ticket.get("by") == user.get("name") and ticket.get("source") == "web"


def can_see(user: Mapping[str, Any], ticket: Mapping[str, Any]) -> bool:
    """Whether `user` may read the ticket: support.read (or the support.ask scope, for its own tickets), and the
    branch visible to them. A token with the support.ask scope reads only the tickets it asked."""
    perms = _perms(user)
    if "support.read" not in perms:
        return False
    if user.get("role") == roles.SUPPORT_ASK_APP and not asked_by(user, ticket):
        return False
    project = projects.get(str(ticket.get("project")))
    if project is None:
        return False
    person = _person(user)
    if person is None or access.project_shut(person, project, str(ticket.get("branch"))):
        return False
    if "support.manage" in perms:
        return True
    return access.sees_branch(person, project, str(ticket.get("branch")))


def sees_full_report(user: Mapping[str, Any], ticket: Mapping[str, Any]) -> bool:
    project = projects.get(str(ticket.get("project")))
    if project is None:
        return False
    if is_lead(user, project, str(ticket.get("branch"))):
        return True
    return bool(settings.ai_support_full_report_to_asker) and asked_by(user, ticket)


def visible_to(user: Mapping[str, Any]) -> list[Document]:
    return [t for t in all_tickets() if can_see(user, t)]


def report_for(user: Mapping[str, Any], ticket: Mapping[str, Any]) -> dict[str, Any] | None:
    """The report as `user` may read it: the summary and details for a lead (or the asker when the setting says so),
    the summary alone otherwise; None while there is none."""
    report = ticket.get("report")
    if not report:
        return None
    if sees_full_report(user, ticket):
        return {"summary": report["summary"], "details": report["details"], "full": True}
    return {"summary": report["summary"], "details": None, "full": False}
