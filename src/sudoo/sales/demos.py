"""Book a demo: a customer asks for a demo of a Solution, the seller's people book a free specialist for it.

Storage "sales_demo_requests", one document per request:

    id, created_at, source ("client": the client portal, "panel": entered by staff, "api": another system)
    requested_by    who entered it; customer: the client account when a client asked, else ""
    name, email, company, language ("en" | "ar")   who the demo is for, and the language of their e-mails
    solution, product, note, preferred             what they want to see, and when they would like it
    status          new (in the queue), scheduled, done, cancelled
    assignee, start, minutes                        the booked specialist and time (scheduled)
    reminders       the reminders sent for this booking ("24", "1": hours before)
    instance        the demo instance, when one was made from the Product (products_hook.py)
    history         [{"action", "by", "at", "reason"}]
    version

A specialist is free for a time when it lies inside their working hours (team.py; DEMO_WORKING_HOURS when they have
none of their own, in the panel's time zone) and does not overlap another of their scheduled demos. Booking checks
this again under a lock, so two bookings at once never give one person two demos at the same time.

Who sees what: demos.manage sees the queue and every booking; a specialist sees the demos booked for them; a client
sees the requests it made. E-mails (notify.py): the customer gets the confirmation with the company's logo, the
booked time and an .ics file, and reminders (DEMO_REMINDER_HOURS); the specialist is told and reminded too.
"""

from __future__ import annotations

import re
import secrets
import time
from collections.abc import Mapping
from datetime import UTC, date, datetime
from typing import Any

from sudoo.config import settings
from sudoo.core import audit
from sudoo.core.shared import SharedLock
from sudoo.storage import Document, storage

from . import hours as working
from . import team

COLLECTION = "sales_demo_requests"
STATUSES = ("new", "scheduled", "done", "cancelled")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,40}$")
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,}$")
_BOOK = SharedLock("sales-demos-book")


def clock() -> float:
    """Now (the tests move it)."""
    return time.time()


class DemoError(Exception):
    def __init__(self, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.status = status


def get(request_id: str) -> Document | None:
    if not ID_RE.match(request_id or ""):
        return None
    return storage().get(COLLECTION, request_id)


def all_requests() -> list[Document]:
    return sorted(storage().all(COLLECTION).values(), key=lambda r: -float(r.get("created_at", 0)))


def _text(data: Mapping[str, Any], key: str, limit: int, required: bool = False) -> str:
    value = data.get(key)
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise DemoError(f"{key} must be text.", 400)
    value = value.strip()[:limit]
    if required and not value:
        raise DemoError(f"{key} is required.", 400)
    return value


def check_new(data: Mapping[str, Any]) -> dict[str, Any]:
    email = _text(data, "email", 254, required=True).lower()
    if not EMAIL_RE.match(email):
        raise DemoError("Give a valid e-mail address.", 400)
    language = data.get("language") or "en"
    if language not in ("en", "ar"):
        raise DemoError('The language is "en" or "ar".', 400)
    return {
        "name": _text(data, "name", 120, required=True),
        "email": email,
        "company": _text(data, "company", 120),
        "language": language,
        "solution": _text(data, "solution", 120, required=True),
        "product": _text(data, "product", 64),
        "note": _text(data, "note", 1000),
        "preferred": _text(data, "preferred", 200),
    }


def create(fields: Mapping[str, Any], by: str, source: str, customer: str = "") -> Document:
    request_id = secrets.token_urlsafe(9)
    now = time.time()
    found: Document = {
        **fields,
        "id": request_id,
        "created_at": now,
        "source": source,
        "requested_by": by,
        "customer": customer,
        "status": "new",
        "assignee": None,
        "start": None,
        "minutes": None,
        "reminders": [],
        "instance": None,
        "history": [{"action": "asked", "by": by, "at": now, "reason": ""}],
        "version": 1,
    }
    storage().put(COLLECTION, request_id, found)
    audit.record(by, None, "demo requested", detail=f"{request_id}: {fields['solution']} for {fields['email']}")
    return found


# ---------------------------------------------------------------- availability


def hours_of(name: str) -> working.Hours:
    for specialist in team.specialists():
        if specialist["name"] == name:
            return working.parse(specialist.get("hours") or settings.demo_working_hours)
    return {}


def _overlaps(name: str, start: float, minutes: int, other_than: str | None = None) -> bool:
    end = start + minutes * 60
    for found in storage().all(COLLECTION).values():
        if found.get("status") != "scheduled" or found.get("assignee") != name or found.get("id") == other_than:
            continue
        their_start = float(found["start"])
        their_end = their_start + int(found["minutes"]) * 60
        if start < their_end and their_start < end:
            return True
    return False


def free(name: str, start: float, minutes: int, other_than: str | None = None) -> bool:
    return working.within(hours_of(name), start, minutes, settings.zone) and not _overlaps(
        name, start, minutes, other_than
    )


def free_specialists(start: float, minutes: int, other_than: str | None = None) -> list[str]:
    return [str(s["name"]) for s in team.specialists() if free(str(s["name"]), start, minutes, other_than)]


def slots(day: date, minutes: int, now: float | None = None) -> list[dict[str, Any]]:
    """Every time of `day` (panel time zone) on the DEMO_SLOT_MINUTES grid when at least one specialist is free."""
    moment = clock() if now is None else now
    found: dict[float, list[str]] = {}
    for specialist in team.specialists():
        name = str(specialist["name"])
        for start in working.slots(hours_of(name), day, minutes, int(settings.demo_slot_minutes), settings.zone):
            if start > moment and not _overlaps(name, start, minutes):
                found.setdefault(start, []).append(name)
    return [{"start": start, "free": names} for start, names in sorted(found.items())]


def within_reach(start: float, now: float | None = None) -> bool:
    moment = clock() if now is None else now
    return moment < start <= moment + int(settings.demo_days_ahead) * 86400


# ---------------------------------------------------------------- changes


def _change(request_id: str, fn: Any) -> Document:
    result: list[Document] = []

    def apply(current: Document | None) -> Document | None:
        if current is None:
            raise DemoError("There is no such request.", 404)
        changed = fn(dict(current))
        changed["version"] = int(current.get("version", 1)) + 1
        result.append(changed)
        return changed

    storage().change(COLLECTION, request_id, apply)
    return result[0]


def schedule(request_id: str, assignee: str, start: float, minutes: int, by: str, now: float | None = None) -> Document:
    """Book `assignee` for the request at `start` (a new or a scheduled one: rescheduling). DemoError 409 when they
    are not free then (checked again under the lock)."""
    if not team.is_specialist(assignee):
        raise DemoError("Choose one of the specialists.", 400)
    if not 15 <= minutes <= 480:
        raise DemoError("A demo lasts between 15 and 480 minutes.", 400)
    if not within_reach(start, now):
        raise DemoError(f"Choose a time in the next {settings.demo_days_ahead} days.", 400)
    with _BOOK:
        if not free(assignee, start, minutes, other_than=request_id):
            raise DemoError("This person is not free then: choose another time or another person.", 409)

        def apply(found: Document) -> Document:
            if found.get("status") not in ("new", "scheduled"):
                raise DemoError("This request is done or cancelled.", 409)
            action = "rescheduled" if found.get("status") == "scheduled" else "scheduled"
            found.update(status="scheduled", assignee=assignee, start=float(start), minutes=int(minutes),
                         reminders=[])  # fmt: skip
            found["history"] = [*(found.get("history") or []), {"action": action, "by": by, "at": time.time(),
                                "reason": f"{assignee} {iso(start)}"}]  # fmt: skip
            return found

        changed = _change(request_id, apply)
    audit.record(by, None, f"demo {changed['history'][-1]['action']}",
                 detail=f"{request_id}: {changed['solution']} with {assignee} at {iso(start)}")  # fmt: skip
    return changed


def finish(request_id: str, by: str, status: str, reason: str = "") -> Document:
    """done or cancelled."""
    if status == "cancelled" and not reason.strip():
        raise DemoError("Say why the demo is cancelled: the customer is told.", 400)

    def apply(found: Document) -> Document:
        if found.get("status") not in ("new", "scheduled"):
            raise DemoError("This request is done or cancelled already.", 409)
        found["status"] = status
        found["history"] = [*(found.get("history") or []), {"action": status, "by": by, "at": time.time(),
                            "reason": reason.strip()[:500]}]  # fmt: skip
        return found

    changed = _change(request_id, apply)
    audit.record(by, None, f"demo {status}", detail=f"{request_id}: {changed['solution']}" +
                 (f": {reason}" if reason else ""))  # fmt: skip
    return changed


def set_instance(request_id: str, name: str) -> Document:
    def apply(found: Document) -> Document:
        found["instance"] = name
        return found

    return _change(request_id, apply)


# ---------------------------------------------------------------- reminders


def reminder_hours() -> list[float]:
    return [float(part) for part in str(settings.demo_reminder_hours).split(",") if part.strip()]


def _claim_reminder(request_id: str, now: float) -> tuple[Document, str] | None:
    chosen: list[str] = []

    def apply(found: Document) -> Document:
        if found.get("status") != "scheduled" or not found.get("start") or now >= float(found["start"]):
            return found
        left = (float(found["start"]) - now) / 3600
        passed = [hours for hours in reminder_hours() if hours >= left]
        if not passed:
            return found
        key = f"{min(passed):g}"
        if key in (found.get("reminders") or []):
            return found
        found["reminders"] = sorted({*(found.get("reminders") or []), *(f"{h:g}" for h in passed)}, key=float,
                                    reverse=True)  # fmt: skip
        chosen.append(key)
        return found

    try:
        changed = _change(request_id, apply)
    except DemoError:
        return None
    return (changed, chosen[0]) if chosen else None


def remind(now: float | None = None) -> list[str]:
    """Send the reminders that are due (each once, whoever calls this at the same time)."""
    from . import gate, notify

    moment = time.time() if now is None else now
    if not gate.writable(moment):
        return []
    sent = []
    for found in all_requests():
        if found.get("status") != "scheduled":
            continue
        claimed = _claim_reminder(str(found["id"]), moment)
        if claimed is not None:
            notify.demo_reminder(*claimed, moment)
            sent.append(f"{found['id']}:{claimed[1]}")
    return sent


# ---------------------------------------------------------------- who sees what and the calendar file


def visible(user: Mapping[str, Any]) -> list[Document]:
    from sudoo.projects import access

    if "demos.manage" in access.role_permissions(user):
        return all_requests()
    name = str(user.get("name"))
    return [found for found in all_requests() if found.get("assignee") == name and team.is_specialist(name)]


def iso(at: float | None) -> str:
    return datetime.fromtimestamp(float(at or 0), UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ics_text(value: str) -> str:
    """Text escaped for an iCalendar value (RFC 5545 3.3.11)."""
    return value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> str:
    """RFC 5545 lines are at most 75 octets: longer ones continue on the next line after a space."""
    raw = line.encode()
    if len(raw) <= 75:
        return line
    parts: list[str] = []
    current = b""
    for char in line:
        encoded = char.encode()
        if len(current) + len(encoded) > (75 if not parts else 74):
            parts.append(current.decode())
            current = b""
        current += encoded
    parts.append(current.decode())
    return "\r\n ".join(parts)


def ics(
    found: Mapping[str, Any], organizer: str, organizer_email: str, sequence: int = 0, cancel: bool = False
) -> bytes:
    """The booking as an iCalendar file (one VEVENT, times in UTC), for the customer's and the specialist's
    calendars. `sequence` grows with every reschedule so calendars replace the earlier one."""
    start = float(found["start"])
    end = start + int(found["minutes"]) * 60
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")

    def utc(at: float) -> str:
        return datetime.fromtimestamp(at, UTC).strftime("%Y%m%dT%H%M%SZ")

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Sudoo.sh//Demo booking//EN",
        "CALSCALE:GREGORIAN",
        f"METHOD:{'CANCEL' if cancel else 'REQUEST'}",
        "BEGIN:VEVENT",
        f"UID:demo-{found['id']}@sudoo.sh",
        f"SEQUENCE:{int(sequence)}",
        f"DTSTAMP:{stamp}",
        f"DTSTART:{utc(start)}",
        f"DTEND:{utc(end)}",
        f"SUMMARY:{_ics_text('Demo: ' + str(found.get('solution', '')))}",
        f"DESCRIPTION:{_ics_text(str(found.get('note') or ''))}",
        f"ORGANIZER;CN={_ics_text(organizer)}:mailto:{organizer_email}" if organizer_email else "",
        f"ATTENDEE;CN={_ics_text(str(found.get('name', '')))};ROLE=REQ-PARTICIPANT:mailto:{found.get('email', '')}",
        f"STATUS:{'CANCELLED' if cancel else 'CONFIRMED'}",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return ("\r\n".join(_fold(line) for line in lines if line) + "\r\n").encode()
