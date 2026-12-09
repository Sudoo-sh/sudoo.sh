"""Subscriptions: what a customer may use until when, and what happens at the end.

A subscription starts when an order is installed (install.py), or is entered by hand (subscriptions.manage) for a
customer who bought before. Storage "sales_subscriptions", one document each:

    id, order, created_at, created_by
    customer        the client account of the customer company's head; customer_name: the company
    project, branch, instance, solution, modules, term
    product, product_version  the Product sold and its version (Odoo version), when the order named one; a paid update
                    (an order of kind "update") moves it to a newer version
    trial           a free trial of the store: it ends at the end of its last trial day (order.trial_ends_at)
    starts_at, ends_at   Unix times; ends_at is always the last second of a day in the panel's time zone (TIMEZONE),
                    so a subscription "ends on 30 November" for everyone in the company; None: lifetime
    status          active, ending (its end is being carried out), ended, reactivating, cancelled
    history         [{"action": "renewed" | "reactivated" | ..., "by", "at", "reason", "order"}]
    reminders       the reminders sent, by name ("7", "3.5", "3", "2", "1": days before the end)
    end             {"claimed_at", "attempts", "done": ["backup", "uninstall", "pause"], "job", "error",
                    "finished_at"}
    version

The timer (sweep, every SUBSCRIPTION_CHECK_MINUTES, in the panel's leader process: sales/__init__.py)
    reminders       one e-mail to the head when the end is SUBSCRIPTION_REMINDER_DAYS away (7 and 3.5 by default:
                    a week and half a week), then every day when SUBSCRIPTION_DAILY_REMINDERS is on. A reminder is
                    claimed in the storage before it is sent, so a timer that fires twice (or two processes) sends
                    it once; a panel that was down sends only the latest one that is due, never a burst
    the end         claimed once (active -> ending); then a job takes a backup first and only then uninstalls the
                    sold modules and/or pauses the instance (SUBSCRIPTION_END_ACTION). Each finished step is
                    recorded, so a retry after a failure or a restart never backs up or uninstalls twice; three
                    failed attempts leave it for an administrator. The head gets the "subscription ended" e-mail.
    the hub lease   nothing runs while selling is read-only or off (gate.py): no instance is touched because the
                    panel lost its lease

Who sees what
    subscriptions.manage    every subscription
    the head (customer)     its subscriptions in the client portal, and the "subscription ended" page
    other client accounts   of the same project: a short notice that a subscription ended, nothing more
"""

from __future__ import annotations

import calendar
import math
import re
import secrets
import threading
import time
from collections.abc import Mapping
from datetime import date, datetime, timedelta
from typing import Any

from sudoo.config import settings
from sudoo.core import audit, jobs
from sudoo.core.jobs import Job
from sudoo.storage import Document, storage

from . import gate, install
from . import hours as working

COLLECTION = "sales_subscriptions"
STATUSES = ("active", "ending", "ended", "reactivating", "cancelled")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,40}$")
STALE_SECONDS = 6 * 3600
"""An end claimed this long ago whose job is gone (the panel restarted during it) is carried on."""
WHO = "subscriptions"


class SubscriptionError(Exception):
    def __init__(self, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.status = status


# ---------------------------------------------------------------- dates


def _add_months(day: date, months: int) -> date:
    month = day.month - 1 + months
    year = day.year + month // 12
    month = month % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def end_for(start: float, term: str) -> float | None:
    """When a subscription of `term` that starts at `start` ends: the end of the same day a month, a year or two
    years later, in the panel's time zone; None for lifetime."""
    if term == "lifetime":
        return None
    zone = settings.zone
    day = datetime.fromtimestamp(start, zone).date()
    months = {"monthly": 1, "yearly": 12, "2y": 24}[term]
    return working.end_of_day(working.day_start(_add_months(day, months), zone), zone)


def trial_end(start: float, days: int) -> float:
    """The end of a trial of `days` days that starts at `start`: the last second of its last day (the day before the
    first paid one), in the panel's time zone."""
    zone = settings.zone
    day = datetime.fromtimestamp(start, zone).date()
    return working.end_of_day(working.day_start(day + timedelta(days=max(int(days), 1) - 1), zone), zone)


def round_end(at: float) -> float:
    """`at` moved to the end of its day in the panel's time zone."""
    return working.end_of_day(at, settings.zone)


def end_of_date(text: str) -> float:
    """The end of the day `text` (YYYY-MM-DD) in the panel's time zone."""
    try:
        day = date.fromisoformat(text)
    except ValueError:
        raise SubscriptionError("Give the last day as YYYY-MM-DD.", 400) from None
    return working.end_of_day(working.day_start(day, settings.zone), settings.zone)


# ---------------------------------------------------------------- reading and writing


def get(subscription_id: str) -> Document | None:
    if not ID_RE.match(subscription_id or ""):
        return None
    return storage().get(COLLECTION, subscription_id)


def all_subscriptions() -> list[Document]:
    return sorted(storage().all(COLLECTION).values(), key=lambda s: float(s.get("ends_at") or math.inf))


def _change(subscription_id: str, fn: Any) -> Document | None:
    """Apply fn atomically; fn returns None to leave the document as it is (then None is returned)."""
    result: list[Document] = []

    def apply(current: Document | None) -> Document | None:
        if current is None:
            return None
        changed = fn(dict(current))
        if changed is None:
            return current
        changed["version"] = int(current.get("version", 1)) + 1
        result.append(changed)
        return changed

    storage().change(COLLECTION, subscription_id, apply)
    return result[0] if result else None


def create(fields: Mapping[str, Any], by: str) -> Document:
    subscription_id = secrets.token_urlsafe(9)
    now = time.time()
    starts = float(fields.get("starts_at") or now)
    ends = fields.get("ends_at", end_for(starts, str(fields.get("term", "monthly"))))
    found: Document = {
        "order": None,
        "customer": "",
        "customer_name": "",
        "instance": None,
        "modules": [],
        "term": "monthly",
        **fields,
        "id": subscription_id,
        "starts_at": starts,
        "ends_at": round_end(float(ends)) if ends is not None else None,
        "status": "active",
        "reminders": [],
        "end": {},
        "created_at": now,
        "created_by": by,
        "version": 1,
    }
    storage().put(COLLECTION, subscription_id, found)
    audit.record(by, None, "subscription started", instance=found.get("instance"),
                 detail=f"{found['project']} {found['branch']}: {subscription_id} {found['solution']}")  # fmt: skip
    return found


def start_for_order(order: Mapping[str, Any], instance: str) -> Document | None:
    """The subscription of an order that was just installed."""
    if not order.get("id"):
        return None
    finance = order.get("finance") or {}
    fields: dict[str, Any] = {
        "order": order["id"],
        "customer": order.get("customer") or "",
        "customer_name": order.get("customer_name") or "",
        "project": order["project"],
        "branch": order["branch"],
        "instance": instance,
        "solution": order.get("solution") or "",
        "product": order.get("product") or "",
        "product_version": order.get("product_version") or "",
        "modules": list(order.get("modules") or []),
        "term": finance.get("term", "monthly"),
        "options": list(finance.get("options") or []),
    }
    if finance.get("payment") == "trial":
        fields["trial"] = True
        fields["ends_at"] = order.get("trial_ends_at") or trial_end(time.time(), int(settings.sales_trial_days))
    return create(fields, "system")


def updated(subscription_id: str, version: str, modules: list[str], by: str, order: str | None = None) -> Document:
    """A paid update was installed: the subscription now has `version` of its Product (and its modules)."""

    def apply(found: Document) -> Document:
        found["product_version"] = version
        if modules:
            found["modules"] = list(modules)
        _history(found, "updated", by, f"Version {version}", order)
        return found

    changed = _change(subscription_id, apply)
    if changed is None:
        raise SubscriptionError("There is no such subscription.", 404)
    audit.record(by, None, "subscription updated", instance=changed.get("instance"),
                 detail=f"{changed['project']} {changed['branch']}: {subscription_id} to version {version}")  # fmt: skip
    return changed


def change_end(subscription_id: str, ends_at: float | None, by: str) -> Document:
    """A new end (rounded to the end of its day); reminders start again for it. Not once it ended."""

    def apply(found: Document) -> Document:
        if found.get("status") != "active":
            raise SubscriptionError("Only an active subscription can get a new end.")
        found["ends_at"] = round_end(ends_at) if ends_at is not None else None
        found["reminders"] = []
        return found

    changed = _change(subscription_id, apply)
    if changed is None:
        raise SubscriptionError("There is no such subscription.", 404)
    audit.record(by, None, "subscription end changed", instance=changed.get("instance"),
                 detail=f"{changed['project']} {changed['branch']}: {subscription_id}")  # fmt: skip
    return changed


def cancel(subscription_id: str, by: str) -> Document:
    """Stop following a subscription (nothing is uninstalled): it was ended another way."""

    def apply(found: Document) -> Document:
        if found.get("status") != "active":
            raise SubscriptionError("Only an active subscription can be cancelled.")
        found["status"] = "cancelled"
        return found

    changed = _change(subscription_id, apply)
    if changed is None:
        raise SubscriptionError("There is no such subscription.", 404)
    audit.record(by, None, "subscription cancelled", instance=changed.get("instance"),
                 detail=f"{changed['project']} {changed['branch']}: {subscription_id}")  # fmt: skip
    return changed


# ---------------------------------------------------------------- renewing and reactivating


def _history(found: Document, action: str, by: str, reason: str, order: str | None) -> None:
    found["history"] = [*(found.get("history") or []), {"action": action, "by": by, "at": time.time(),
                        "reason": reason.strip()[:500], "order": order}]  # fmt: skip


def renew(subscription_id: str, by: str, reason: str, term: str | None = None, order: str | None = None) -> Document:
    """Before the end: a new term from the old end, with no gap (a month, a year or two years after the old last
    day; lifetime: no end any more). Reminders start again for the new end."""
    if not reason.strip():
        raise SubscriptionError("Say why: an order, a payment received, a gesture.", 400)

    def apply(found: Document) -> Document:
        if found.get("status") != "active":
            raise SubscriptionError("Only an active subscription is renewed; reactivate one that ended.")
        old = found.get("ends_at")
        if old is None:
            raise SubscriptionError("A lifetime subscription has no end to renew.")
        chosen = term or str(found.get("term") or "monthly")
        if chosen not in ("monthly", "yearly", "2y", "lifetime"):
            raise SubscriptionError("The term is monthly, yearly, 2y or lifetime.", 400)
        found["ends_at"] = end_for(float(old), chosen)
        found["term"] = chosen
        found["reminders"] = []
        _history(found, "renewed", by, reason, order)
        return found

    changed = _change(subscription_id, apply)
    if changed is None:
        raise SubscriptionError("There is no such subscription.", 404)
    audit.record(by, None, "subscription renewed", instance=changed.get("instance"),
                 detail=f"{changed['project']} {changed['branch']}: {subscription_id}: {reason}"[:300])  # fmt: skip
    return changed


def reactivate_until(found: Mapping[str, Any]) -> float | None:
    """Until when an ended subscription can be reactivated (SUBSCRIPTION_RETENTION_DAYS after its end)."""
    if found.get("status") != "ended":
        return None
    ended = (found.get("end") or {}).get("finished_at") or found.get("ends_at")
    return float(ended) + int(settings.subscription_retention_days) * 86400 if ended else None


def claim_reactivate(subscription_id: str, by: str, reason: str, now: float | None = None) -> Document:
    """ended (within the retention window) -> reactivating, once. Refused after the window, with the reason."""
    if not reason.strip():
        raise SubscriptionError("Say why: an order, a payment received, a gesture.", 400)
    moment = time.time() if now is None else now

    def apply(found: Document) -> Document:
        if found.get("status") != "ended":
            raise SubscriptionError("Only a subscription that ended can be reactivated.")
        until = reactivate_until(found)
        if until is not None and moment > until:
            day = working.end_of_day(until, settings.zone)
            from datetime import datetime as _dt

            raise SubscriptionError(
                f"The retention window ended on {_dt.fromtimestamp(day, settings.zone):%d %B %Y} "
                f"({settings.subscription_retention_days} days after the end): this subscription can no longer be "
                "reactivated. Enter a new order instead.",
                409,
            )
        found["status"] = "reactivating"
        found["reactivation"] = {"by": by, "at": moment, "reason": reason.strip()[:500], "error": ""}
        return found

    changed = _change(subscription_id, apply)
    if changed is None:
        raise SubscriptionError("There is no such subscription.", 404)
    return changed


def finish_reactivate(subscription_id: str, order: str | None = None, now: float | None = None) -> Document | None:
    moment = time.time() if now is None else now

    def apply(found: Document) -> Document | None:
        if found.get("status") != "reactivating":
            return None
        claim = dict(found.get("reactivation") or {})
        found["status"] = "active"
        found["starts_at"] = moment
        found["ends_at"] = end_for(moment, str(found.get("term") or "monthly"))
        found["reminders"] = []
        found["end"] = {}
        _history(found, "reactivated", str(claim.get("by") or WHO), str(claim.get("reason") or ""), order)
        return found

    changed = _change(subscription_id, apply)
    if changed is not None:
        audit.record(str((changed.get("reactivation") or {}).get("by") or WHO), None, "subscription reactivated",
                     instance=changed.get("instance"),
                     detail=f"{changed['project']} {changed['branch']}: {subscription_id}")  # fmt: skip
    return changed


def fail_reactivate(subscription_id: str, error: str) -> None:
    def apply(found: Document) -> Document | None:
        if found.get("status") != "reactivating":
            return None
        found["status"] = "ended"
        found["reactivation"] = {**(found.get("reactivation") or {}), "error": error[:300]}
        return found

    _change(subscription_id, apply)
    audit.record(WHO, None, "subscription not reactivated", ok=False, detail=f"{subscription_id}: {error}"[:300])


# ---------------------------------------------------------------- reminders


def thresholds() -> list[float]:
    """Days before the end at which a reminder goes, largest first: SUBSCRIPTION_REMINDER_DAYS, then each whole day
    below the smallest of them (daily reminders)."""
    found = [float(part) for part in str(settings.subscription_reminder_days).split(",") if part.strip()]
    if settings.subscription_daily_reminders:
        below = min(found) if found else 8.0
        found += [float(day) for day in range(math.ceil(below) - 1, 0, -1)]
    return sorted(set(found), reverse=True)


def _key(days: float) -> str:
    return f"{days:g}"


def due_reminder(found: Mapping[str, Any], now: float) -> tuple[str, list[str]] | None:
    """(the reminder to send now, every reminder that counts as sent with it), or None."""
    ends = found.get("ends_at")
    if found.get("status") != "active" or not ends or now >= float(ends):
        return None
    left = (float(ends) - now) / 86400
    sent = set(found.get("reminders") or [])
    passed = [days for days in thresholds() if days >= left]
    if not passed:
        return None
    latest = _key(min(passed))
    if latest in sent:
        return None
    return latest, [_key(days) for days in passed]


def _claim_reminder(subscription_id: str, now: float) -> tuple[Document, str] | None:
    chosen: list[str] = []

    def apply(found: Document) -> Document | None:
        due = due_reminder(found, now)
        if due is None:
            return None
        key, covered = due
        found["reminders"] = sorted(set(found.get("reminders") or []) | set(covered), key=float, reverse=True)
        chosen.append(key)
        return found

    changed = _change(subscription_id, apply)
    return (changed, chosen[0]) if changed is not None and chosen else None


# ---------------------------------------------------------------- the end


def _claim_end(subscription_id: str, now: float) -> Document | None:
    """active and over -> ending (once); or an ending one whose job is gone and may try again."""

    def apply(found: Document) -> Document | None:
        ends = found.get("ends_at")
        end = dict(found.get("end") or {})
        if found.get("status") == "active" and ends and now >= float(ends):
            found["status"] = "ending"
            found["end"] = {"claimed_at": now, "attempts": 1, "done": [], "run": secrets.token_hex(6)}
            return found
        if found.get("status") == "ending" and int(end.get("attempts", 0)) < int(
            settings.subscription_end_attempts_max
        ):
            job = jobs.find(str(end.get("job") or ""))
            running = job is not None and job.status in ("queued", "running")
            failed = bool(end.get("error"))
            if not running and (failed or now - float(end.get("claimed_at", now)) > STALE_SECONDS):
                found["end"] = {**end, "claimed_at": now, "attempts": int(end.get("attempts", 0)) + 1, "error": "",
                                "run": secrets.token_hex(6)}  # fmt: skip
                return found
        return None

    return _change(subscription_id, apply)


def _step_done(subscription_id: str, step: str, **values: Any) -> None:
    def apply(found: Document) -> Document:
        end = dict(found.get("end") or {})
        end["done"] = [*end.get("done", []), step] if step not in end.get("done", []) else end.get("done", [])
        end.update(values)
        found["end"] = end
        return found

    _change(subscription_id, apply)


def _finish(subscription_id: str, now: float | None = None) -> Document | None:
    def apply(found: Document) -> Document | None:
        if found.get("status") != "ending":
            return None
        found["status"] = "ended"
        found["end"] = {**(found.get("end") or {}), "finished_at": time.time() if now is None else now, "error": ""}
        return found

    return _change(subscription_id, apply)


def _failed(subscription_id: str, error: str) -> None:
    def apply(found: Document) -> Document:
        found["end"] = {**(found.get("end") or {}), "error": error[:300]}
        return found

    _change(subscription_id, apply)


def end_job(job: Job, subscription_id: str) -> None:
    """Back up, then uninstall and/or pause: each step once, even when the job runs again after a failure."""
    found = get(subscription_id) or {}
    name = str(found.get("instance") or "")
    modules = [str(m) for m in found.get("modules") or []]
    done = list((found.get("end") or {}).get("done") or [])
    try:
        if "backup" not in done:
            install.backup(job, name, f"Before the end of the subscription {found.get('solution', '')}"[:120])
            _step_done(subscription_id, "backup")
        for step in install.end_steps(settings.subscription_end_action):
            if step in done:
                continue
            if step == "uninstall" and modules:
                install.uninstall_modules(job, name, modules)
            elif step == "pause":
                install.pause(job, name)
            _step_done(subscription_id, step)
    except Exception as error:
        _failed(subscription_id, str(error))
        audit.record(WHO, None, "subscription end failed", instance=name or None, ok=False,
                     detail=f"{subscription_id}: {error}"[:300])  # fmt: skip
        raise
    ended = _finish(subscription_id)
    if ended is not None:
        _ended(ended)


def _start_end(found: Document) -> str:
    """Carry out a claimed end: a job when there is an instance, at once otherwise. Returns what happened."""
    name = found.get("instance")
    from sudoo.instances import store

    if not name or name not in store.names():
        _step_done(str(found["id"]), "backup", note="no instance")
        ended = _finish(str(found["id"]))
        if ended is not None:
            _ended(ended)
        return "ended"
    if jobs.busy(str(name)):
        _failed(str(found["id"]), "the instance was busy")
        return "busy"
    job = jobs.start(str(name), f"End of subscription: {found.get('solution', '')}", "update", end_job,
                     str(found["id"]), user=WHO, details={"subscription": found["id"]})  # fmt: skip
    _step_done(str(found["id"]), "started", job=job.id)
    return "job"


def _ended(found: Mapping[str, Any]) -> None:
    audit.record(WHO, None, "subscription ended", instance=found.get("instance"),
                 detail=f"{found['project']} {found['branch']}: {found['id']} {found.get('solution', '')}")  # fmt: skip
    from . import notify

    notify.subscription_ended(found)


# ---------------------------------------------------------------- the timer

_SWEEP = threading.Lock()


def sweep(now: float | None = None) -> dict[str, list[str]]:
    """One round: reminders that are due, ends that are due. Safe to call twice at once and to call again."""
    moment = time.time() if now is None else now
    report: dict[str, list[str]] = {"reminded": [], "ended": []}
    if not gate.writable(moment):
        return report
    from . import notify

    with _SWEEP:
        for found in all_subscriptions():
            subscription_id = str(found["id"])
            claimed = _claim_reminder(subscription_id, moment)
            if claimed is not None:
                changed, key = claimed
                notify.subscription_reminder(changed, key, moment)
                report["reminded"].append(f"{subscription_id}:{key}")
            instance = found.get("instance")
            if instance and jobs.busy(str(instance)):  # another job first: the end waits for the next round
                continue
            from . import install

            if install.held_reason(found.get("project"), found.get("branch"), str(instance) if instance else None):
                continue  # a locked or closed branch: the end waits, and is claimed again once it is open
            ending = _claim_end(subscription_id, moment)
            if ending is not None:
                _start_end(ending)
                report["ended"].append(subscription_id)
    return report


# ---------------------------------------------------------------- who sees what


def client_view(found: Mapping[str, Any], name: str) -> dict[str, Any]:
    """What a client account reads of a subscription of one of its projects: everything for a company head (heads.py),
    a short notice for the others."""
    from . import heads

    ended = found.get("status") == "ended"
    if name in heads.of_subscription(found):
        end = found.get("end") or {}
        return {
            "id": found["id"],
            "head": True,
            "solution": found.get("solution"),
            "customer_name": found.get("customer_name"),
            "project": found.get("project"),
            "branch": found.get("branch"),
            "term": found.get("term"),
            "status": found.get("status"),
            "starts_at": found.get("starts_at"),
            "ends_at": found.get("ends_at"),
            "ended": ended,
            "ended_at": end.get("finished_at"),
            "reactivate_until": reactivate_until(found),
        }
    return {"id": found["id"], "head": False, "solution": found.get("solution"), "status": found.get("status"),
            "ended": ended}  # fmt: skip


def for_client(name: str) -> list[dict[str, Any]]:
    from sudoo.projects import clients

    projects = {str(p["id"]) for p in clients.projects_of(name)}
    return [
        client_view(found, name)
        for found in all_subscriptions()
        if found.get("project") in projects and found.get("status") in ("active", "ending", "ended", "reactivating")
    ]
