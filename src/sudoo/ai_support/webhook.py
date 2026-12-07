"""The ticket.finished webhook of AI support.

One address and one key for the company (AI_SUPPORT_WEBHOOK_URL and AI_SUPPORT_WEBHOOK_SECRET: secrets, kept
encrypted, never shown back). When a ticket ends (found, not_found or stopped) a message is queued on the ticket; the
body holds ids, the outcome, a one-line summary and the link, never the report: the receiver fetches the report with
its token.

    X-Sudoo-Signature: sha256=<hex HMAC-SHA256 of the raw body>   (as the alert webhooks sign)
    X-Sudoo-Event: ticket.finished

The body carries sent_at so a receiver can reject a replay, and "attempt". https only, no redirect is followed, the
address must resolve to public addresses and is checked again before each send (notifications/guard.py), and the body
is capped. A failed send is tried again with a growing wait for a day; every attempt is a line in the ticket's
timeline. The retry loop is `run_forever()`, started with the panel's other background work.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable, Mapping
from typing import Any

from sudoo.alerts.webhooks import SIGNATURE_HEADER, signature
from sudoo.config import settings
from sudoo.notifications import guard
from sudoo.storage import Document, storage

from . import tickets

log = logging.getLogger(__name__)
EVENT = "ticket.finished"
MAX_BODY = 8 * 1024
WAITS = (60, 300, 1800, 7200, 21600, 43200)  # seconds before attempt 2, 3, ...; about 20 hours in all
GIVE_UP = 24 * 3600
TIMEOUT = 10.0
Poster = Callable[[str, bytes, dict[str, str], float], int]


def configured() -> bool:
    return bool(settings.ai_support_webhook_url and settings.ai_support_webhook_secret)


def _link(ticket_id: str) -> str | None:
    try:
        from sudoo import exposure

        base = exposure.address(exposure.PANEL)
    except Exception:  # noqa: BLE001 - no public address yet: the message goes without a link
        base = None
    return f"{str(base).rstrip('/')}/support/{ticket_id}" if base else None


def body(ticket: Mapping[str, Any], attempt: int, now: float | None = None) -> bytes:
    """The message: ids, outcome, one line, link. Never the report."""
    report = ticket.get("report") or {}
    sent = time.time() if now is None else now
    payload = {
        "event": EVENT,
        "ticket": ticket["id"],
        "project": ticket["project"],
        "branch": ticket["branch"],
        "external_reference": ticket.get("external_reference"),
        "outcome": ticket["status"],
        "reason": ticket.get("reason") or None,
        "summary": str(report.get("summary") or "")[:300],
        "link": _link(str(ticket["id"])),
        "attempt": attempt,
        "sent_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(sent)),
    }
    data = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
    return data[:MAX_BODY]


def queue(ticket_id: str, now: float | None = None) -> None:
    """Mark the ended ticket for a webhook message (nothing when no webhook is set)."""
    if not configured():
        return
    at = time.time() if now is None else now

    def apply(t: Document) -> Document:
        if t.get("webhook"):
            return t
        t["webhook"] = {"state": "pending", "attempts": 0, "next": at, "first": at}
        return t

    tickets._change(ticket_id, apply)  # noqa: SLF001 - the same package, the same lock rules


def _record(ticket_id: str, outcome: str, state: str, attempts: int, next_at: float | None) -> None:
    def apply(t: Document) -> Document:
        hook = dict(t.get("webhook") or {})
        hook.update(state=state, attempts=attempts, next=next_at)
        t["webhook"] = hook
        tickets._note(t, "webhook", outcome)  # noqa: SLF001
        return t

    tickets._change(ticket_id, apply)  # noqa: SLF001


def deliver(ticket: Mapping[str, Any], poster: Poster | None = None, now: float | None = None) -> str:
    """One attempt for a ticket whose message is due; the new state ("sent", "pending", "failed")."""
    now = time.time() if now is None else now
    hook = ticket.get("webhook") or {}
    attempt = int(hook.get("attempts", 0)) + 1
    ticket_id = str(ticket["id"])
    if not configured():
        _record(ticket_id, "Webhook not sent: it is no longer set.", "failed", attempt - 1, None)
        return "failed"
    data = body(ticket, attempt, now)
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "Sudoo.sh-ai-support",
        "X-Sudoo-Event": EVENT,
        SIGNATURE_HEADER: signature(settings.ai_support_webhook_secret, data),
    }
    send = poster or guard.post
    retry = True
    try:
        status = send(settings.ai_support_webhook_url, data, headers, TIMEOUT)
        _record(ticket_id, f"Webhook sent (attempt {attempt}, HTTP {status}).", "sent", attempt, None)
        return "sent"
    except guard.Refused as error:
        retry, why = False, str(error)  # never worth retrying: the address is not allowed
    except guard.DeliveryError as error:
        retry, why = error.retry, str(error)
    except Exception:  # noqa: BLE001 - one ticket never stops the others
        why = "could not be sent"
    first = float(hook.get("first", now))
    wait = WAITS[min(attempt - 1, len(WAITS) - 1)]
    if retry and now + wait - first <= GIVE_UP:
        _record(
            ticket_id, f"Webhook attempt {attempt} failed ({why}). Trying again later.", "pending", attempt, now + wait
        )
        return "pending"
    _record(ticket_id, f"Webhook not delivered ({why}). No more attempts.", "failed", attempt, None)
    return "failed"


def tick(poster: Poster | None = None, now: float | None = None) -> list[str]:
    """Send every message that is due; the ids of the tickets tried."""
    now = time.time() if now is None else now
    tried = []
    for doc in list(storage().all(tickets.COLLECTION).values()):
        hook = doc.get("webhook") or {}
        if hook.get("state") == "pending" and float(hook.get("next") or 0) <= now:
            try:
                deliver(doc, poster, now)
            except Exception:  # noqa: BLE001
                log.exception("AI support webhook %s", doc.get("id"))
                continue
            tried.append(str(doc["id"]))
    return tried


def run_forever() -> None:  # pragma: no cover - the loop around tick()
    while True:
        if settings.ai_support_enabled:
            tick()
        time.sleep(30)
