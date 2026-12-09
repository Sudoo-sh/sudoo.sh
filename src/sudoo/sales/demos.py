"""Book a demo: a customer asks for a demo of a Solution, the seller's people book a free specialist for it.

Storage "sales_demo_requests", one document per request:

    id, created_at, source ("client": the client portal, "panel": entered by staff, "api": another system)
    requested_by    who entered it; customer: the client account when a client asked, else ""
    name, email, company, language ("en" | "ar")   who the demo is for, and the language of their e-mails
    solution, product, note, preferred             what they want to see, and when they would like it; only the name
                                                    and the e-mail are required (label() reads well without a solution)
    status          new (in the queue), scheduled, done, cancelled
    assignees, start, minutes                       the booked specialists (one or several) and time (scheduled);
                                                    assignee: the first of them, for earlier readers
    reminders       the reminders sent for this booking ("24", "1": hours before)
    instance        the demo instance, when one was made (products_hook.py, demo_sources.py); instance_source: where
                    its Odoo came from ("product", "branch" or "plain"), instance_project: its project
    ready_mailed    when the "Your demo is ready" e-mail was claimed (DEMO_READY_EMAIL): sent once per demo
    ready_failed    how many times that e-mail could not be sent (it is tried again, at most READY_TRIES times)
    history         [{"action", "by", "at", "reason"}]
    version

A specialist is free for a time [start, end) when it lies inside their working hours (team.py; DEMO_WORKING_HOURS when
they have none of their own, in the panel's time zone) and does not overlap any other of their scheduled demos: any
overlap at all, while one ending at 11:00 and the next starting at 11:00 is fine. Booking and moving check this again
under a lock, so two bookings at once never give one person two demos at the same time; a refusal names the
specialist and the booking it clashes with.

Who sees what: demos.manage sees the queue and every booking; a specialist sees the demos booked for them; a client
sees the requests it made. E-mails (notify.py): the customer gets the confirmation with the company's logo, the
booked time and an .ics file, and reminders (DEMO_REMINDER_HOURS); the specialist is told and reminded too.
"""

from __future__ import annotations

import contextlib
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
        "solution": _text(data, "solution", 120),
        "product": _text(data, "product", 64),
        "note": _text(data, "note", 1000),
        "preferred": _text(data, "preferred", 200),
    }


SOURCES = ("none", "product", "branch", "plain")


def label(found: Mapping[str, Any], arabic: bool = False) -> str:
    """What the demo is of, in words: the solution, else the Product's name, else the branch, else "Odoo" (the mails
    and the queue say "the demo of ...", which reads well with it). Every place that names the solution (the queue,
    e-mails, the calendar file, refusals, the audit log) reads this, so a request without a solution still reads
    well. Requests made before the fields were optional are unchanged."""
    solution = str(found.get("solution") or "").strip()
    if solution:
        return solution
    product = str(found.get("product") or "").strip()
    if product:
        try:
            from sudoo import products

            return str((products.get(product) or {}).get("name") or product)
        except ImportError:
            return product
    branch = str(found.get("branch") or "").strip()
    if branch:
        return branch
    return "أودو" if arabic else "Odoo"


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
        "assignees": [],
        "start": None,
        "minutes": None,
        "reminders": [],
        "instance": None,
        "history": [{"action": "asked", "by": by, "at": now, "reason": ""}],
        "version": 1,
    }
    storage().put(COLLECTION, request_id, found)
    audit.record(by, None, "demo requested", detail=f"{request_id}: {label(fields)} for {fields['email']}")
    return found


# ---------------------------------------------------------------- availability


def hours_of(name: str) -> working.Hours:
    for specialist in team.specialists():
        if specialist["name"] == name:
            return working.parse(specialist.get("hours") or settings.demo_working_hours)
    return {}


def assignees_of(found: Mapping[str, Any]) -> list[str]:
    """The specialists of a booking (one written before several could be chosen has only `assignee`)."""
    names = found.get("assignees")
    if isinstance(names, list) and names:
        return [str(n) for n in names]
    return [str(found["assignee"])] if found.get("assignee") else []


def clash(name: str, start: float, end: float, other_than: str | None = None) -> Document | None:
    """The scheduled booking of `name` that overlaps [start, end), if any (touching edges do not overlap)."""
    for found in storage().all(COLLECTION).values():
        if found.get("status") != "scheduled" or found.get("id") == other_than or name not in assignees_of(found):
            continue
        their_start = float(found["start"])
        their_end = their_start + int(found["minutes"]) * 60
        if start < their_end and their_start < end:
            return found
    return None


def _overlaps(name: str, start: float, minutes: int, other_than: str | None = None) -> bool:
    return clash(name, start, start + minutes * 60, other_than) is not None


def refusal(name: str, start: float, end: float, other_than: str | None = None) -> str | None:
    """Why `name` cannot give a demo in [start, end), in a sentence that names them; None when they can."""
    from sudoo import accounts

    shown = accounts.display_name(name, accounts.get(name) or {})
    if not team.is_specialist(name):
        return f"{shown} is not one of the specialists."
    found = clash(name, start, end, other_than)
    if found is not None:
        their_start = float(found["start"])
        their_end = their_start + int(found["minutes"]) * 60
        return (f"{shown} is busy {_clock(their_start)}-{_clock(their_end)}: the demo of {label(found)} "
                f"for {found.get('name', '')}.")  # fmt: skip
    if not working.within(hours_of(name), start, int((end - start) // 60), settings.zone):
        return f"{shown} does not work then (outside their working hours)."
    return None


def _clock(at: float) -> str:
    return datetime.fromtimestamp(at, settings.zone).strftime("%H:%M")


def free(name: str, start: float, minutes: int, other_than: str | None = None) -> bool:
    return refusal(name, start, start + minutes * 60, other_than) is None


def availability(start: float, end: float, other_than: str | None = None) -> list[dict[str, Any]]:
    """Every specialist and whether they are free for [start, end): {"name", "free", "reason", "busy": [start, end]}."""
    found = []
    for specialist in team.specialists():
        name = str(specialist["name"])
        reason = refusal(name, start, end, other_than)
        other = clash(name, start, end, other_than)
        busy = None
        if other is not None:
            busy = [float(other["start"]), float(other["start"]) + int(other["minutes"]) * 60]
        found.append({"name": name, "free": reason is None, "reason": reason, "busy": busy,
                      "hours": reason is not None and other is None})  # fmt: skip
    return found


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


def schedule(request_id: str, assignees: list[str] | str, start: float, minutes: int, by: str,
             now: float | None = None) -> Document:  # fmt: skip
    """Book the specialists for the request from `start` for `minutes` (a new or a scheduled one: moving it).
    DemoError 409 naming the specialist and the clashing booking when one of them is not free then, or saying they do
    not work then (checked again under the lock)."""
    names = [assignees] if isinstance(assignees, str) else list(dict.fromkeys(assignees))
    if not names:
        raise DemoError("Choose at least one specialist.", 400)
    for name in names:
        if not team.is_specialist(name):
            raise DemoError("Choose among the specialists.", 400)
    if not 15 <= minutes <= 480:
        raise DemoError("A demo lasts between 15 and 480 minutes.", 400)
    if not within_reach(start, now):
        raise DemoError(f"Choose a time in the next {settings.demo_days_ahead} days.", 400)
    end = start + minutes * 60
    with _BOOK:
        for name in names:
            why = refusal(name, start, end, other_than=request_id)
            if why is not None:
                raise DemoError(why, 409)

        def apply(found: Document) -> Document:
            if found.get("status") not in ("new", "scheduled"):
                raise DemoError("This request is done or cancelled.", 409)
            action = "rescheduled" if found.get("status") == "scheduled" else "scheduled"
            found.update(status="scheduled", assignees=names, assignee=names[0], start=float(start),
                         minutes=int(minutes), reminders=[])  # fmt: skip
            found["history"] = [*(found.get("history") or []), {"action": action, "by": by, "at": time.time(),
                                "reason": f"{', '.join(names)} {iso(start)}"}]  # fmt: skip
            return found

        changed = _change(request_id, apply)
    audit.record(by, None, f"demo {changed['history'][-1]['action']}",
                 detail=f"{request_id}: {label(changed)} with {', '.join(names)} at {iso(start)}")  # fmt: skip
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
    audit.record(by, None, f"demo {status}", detail=f"{request_id}: {label(changed)}" +
                 (f": {reason}" if reason else ""))  # fmt: skip
    return changed


def set_instance(request_id: str, name: str, source: str = "product", project: str = "") -> Document:
    """Remember the demo instance made for the request, where it came from (a Product, a branch, plain Odoo) and
    the project it belongs to."""

    def apply(found: Document) -> Document:
        found["instance"] = name
        found["instance_source"] = source
        if project:
            found["instance_project"] = project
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


# ---------------------------------------------------------------- the demo is ready


READY_STATUSES = ("online", "paused")
"""An instance in one of these states is ready to use (a paused one wakes on the first visit)."""


def instance_ready(name: str) -> bool:
    """Whether the demo instance `name` exists, is not being created and is running or asleep."""
    from sudoo.core import jobs
    from sudoo.instances import monitor, store

    return store.exists(name) and jobs.creating(name) is None and monitor.status(name) in READY_STATUSES


def _claim_ready(request_id: str, now: float) -> Document | None:
    """Mark the ready e-mail of a request as sent, in one stored change; the request when this call claimed it, None
    when it was claimed before (or the demo is no longer booked)."""
    claimed: list[bool] = []

    def apply(found: Document) -> Document:
        if found.get("ready_mailed") or found.get("status") != "scheduled" or not found.get("instance"):
            return found
        found["ready_mailed"] = now
        claimed.append(True)
        return found

    try:
        changed = _change(request_id, apply)
    except DemoError:
        return None
    return changed if claimed else None


READY_TRIES = 3
"""How many times the ready e-mail of one demo is tried when it cannot be sent (e-mail down, no address)."""


def _unclaim_ready(request_id: str) -> None:
    """The ready e-mail was not sent: give the claim back so the minute timer tries again, up to READY_TRIES times
    (after that the request stays marked and nothing more is tried)."""

    def apply(found: Document) -> Document:
        failed = int(found.get("ready_failed") or 0) + 1
        found["ready_failed"] = failed
        if failed < READY_TRIES:
            found.pop("ready_mailed", None)
        return found

    with contextlib.suppress(DemoError):
        _change(request_id, apply)


def mail_ready(now: float | None = None, only: str | None = None) -> list[str]:
    """Send "Your demo is ready" for every booked demo whose instance is ready and was not told yet (`only`: the
    requests of that instance); each once, whoever calls this at the same time. Nothing while DEMO_READY_EMAIL is
    off, or while e-mail is not set up (the requests are not marked, so turning it on later still tells the demos
    booked now). An e-mail that cannot be sent is not counted as sent: it is tried again (READY_TRIES)."""
    from sudoo.mail import mailer

    from . import notify

    if not settings.demo_ready_email or not mailer().ready:
        return []
    moment = time.time() if now is None else now
    sent = []
    for found in all_requests():
        name = str(found.get("instance") or "")
        if not name or found.get("ready_mailed") or found.get("status") != "scheduled":
            continue
        if (only is not None and name != only) or not instance_ready(name):
            continue
        claimed = _claim_ready(str(found["id"]), moment)
        if claimed is not None:
            if notify.demo_ready(claimed):
                audit.record(notify.WHO, None, "demo ready e-mail sent", instance=name, detail=str(found["id"]))
                sent.append(str(found["id"]))
            else:
                _unclaim_ready(str(found["id"]))
                audit.record(notify.WHO, None, "demo ready e-mail not sent", instance=name, ok=False,
                             detail=str(found["id"]))  # fmt: skip
    return sent


def job_ended(job: Any) -> None:
    """A demo instance's creation ended: tell its customer at once (the minute timer would, a little later)."""
    if job.kind != "create" or job.status != "success":
        return
    try:
        mail_ready(only=str(job.instance))
    except Exception as error:  # noqa: BLE001 - a listener never changes how a job ends; the timer tries again
        print(f"demo ready e-mail: {job.instance}: {error!r}", flush=True)


# ---------------------------------------------------------------- who sees what and the calendar file


def visible(user: Mapping[str, Any]) -> list[Document]:
    from sudoo.projects import access

    if "demos.manage" in access.role_permissions(user):
        return all_requests()
    name = str(user.get("name"))
    return [found for found in all_requests() if name in assignees_of(found) and team.is_specialist(name)]


def iso(at: float | None) -> str:
    return datetime.fromtimestamp(float(at or 0), UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ics_text(value: str) -> str:
    """Text escaped for an iCalendar value (RFC 5545 3.3.11)."""
    value = value.replace("\r\n", "\n").replace("\r", "\n")  # a bare CR is a line end for some parsers too
    value = "".join(c for c in value if c == "\n" or ord(c) >= 32 and ord(c) != 127)  # no other control character
    return value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _ics_param(value: str) -> str:
    """A parameter value (CN=...) as RFC 5545 3.2 writes it: in double quotes, which hold ':' ';' and ',', with no
    double quote or control character inside (a parameter value has no escape)."""
    clean = "".join(c for c in value if c != '"' and ord(c) >= 32 and ord(c) != 127)
    return f'"{clean}"'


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


def _specialist_attendees(found: Mapping[str, Any]) -> list[str]:
    from sudoo import accounts

    lines = []
    for name in assignees_of(found):
        account = accounts.get(name) or {}
        if account.get("email"):
            lines.append(f"ATTENDEE;CN={_ics_param(accounts.display_name(name, account))};ROLE=REQ-PARTICIPANT:"
                         f"mailto:{account['email']}")  # fmt: skip
    return lines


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
        f"SUMMARY:{_ics_text('Demo: ' + label(found, found.get('language') == 'ar'))}",
        f"DESCRIPTION:{_ics_text(str(found.get('note') or ''))}",
        f"ORGANIZER;CN={_ics_param(organizer)}:mailto:{organizer_email}" if organizer_email else "",
        f"ATTENDEE;CN={_ics_param(str(found.get('name', '')))};ROLE=REQ-PARTICIPANT:mailto:{found.get('email', '')}",
        *_specialist_attendees(found),
        f"STATUS:{'CANCELLED' if cancel else 'CONFIRMED'}",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return ("\r\n".join(_fold(line) for line in lines if line) + "\r\n").encode()
