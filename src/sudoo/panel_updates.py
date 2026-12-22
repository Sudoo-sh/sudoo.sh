"""Updating the panel from the panel (Task 104).

Built on the maintenance module (maintenance.py): an update is a maintenance item of the kind "panel_update", so it
has the same windows (tonight, the weekend, the default window or a chosen time), reminders, e-mails, history and
the same way to run (the request file the host's `sudoo-install update` reads; the installer checks the release's
checksums and, when cosign is installed, its signature). This module adds what was missing:

    - the version classes: major, minor or patch, from the numbers only;
    - the latest release known (version, notes, link), read from the release source in UPDATE_RELEASE_SOURCE
      ("off" by default: no request leaves the panel until a super admin chooses a source);
    - proposing an update (now, at a time, or in the next default window), by a super admin or by the standing
      rule UPDATE_AUTO_RULE;
    - the major gate: a major update never runs by itself. It waits until a super admin confirms it (the confirmation
      is pressing Update now or Schedule on the Updates page), unless UPDATE_AUTO_MAJOR is on.

A hub-planned major update is held the same way: the gate reads the item, not where it came from.
"""

from __future__ import annotations

import json
import logging
import re
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Mapping
from typing import Any

from sudoo import maintenance
from sudoo.config import settings
from sudoo.core import audit
from sudoo.storage import Document, storage

log = logging.getLogger(__name__)

COLLECTION = "panel_release"
LATEST = "latest"
RULE_WHO = "update rule"
ESTIMATED_MINUTES = 30
DEADLINE_DAYS = 30
NOTES_MAX = 20000
ANSWER_MAX = 1_000_000
TIMEOUT_SECONDS = 10
NUMBERS = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(.*)$")
CLASSES = ("major", "minor", "patch")
KIND_AR = {"major": "رئيسي", "minor": "فرعي", "patch": "إصلاحي"}


class UpdateError(Exception):
    """A refused update step; `status` is the HTTP status the API answers with."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def numbers(version: str) -> tuple[int, int, int] | None:
    found = NUMBERS.match(str(version).strip())
    return None if found is None else (int(found.group(1)), int(found.group(2)), int(found.group(3)))


def classify(current: str, latest: str) -> str | None:
    """major, minor or patch for an update from `current` to `latest`; None when `latest` is not newer or either
    version is not a number triple. A pre-release suffix is ignored for the class (the numbers decide)."""
    have, want = numbers(current), numbers(latest)
    if have is None or want is None or want <= have:
        return None
    if want[0] != have[0]:
        return "major"
    if want[1] != have[1]:
        return "minor"
    return "patch"


def current_version() -> str:
    from sudoo.hub import client

    return client.sudoo_version()


def needs_confirmation(item: Mapping[str, Any], current: str | None = None) -> bool:
    """True for a major panel update nobody confirmed, while UPDATE_AUTO_MAJOR is off: it never runs by itself."""
    if item.get("kind") != "panel_update" or settings.update_auto_major or item.get("confirmed_by"):
        return False
    try:
        return classify(current if current is not None else current_version(), str(item.get("version"))) == "major"
    except Exception:  # noqa: BLE001 - an unreadable version is held, never run
        return True


# ---------------------------------------------------------------- the latest release


def latest() -> Document | None:
    return storage().get(COLLECTION, LATEST)


def record_release(version: str, notes: str, url: str | None, source: str, now: float | None = None) -> Document:
    """Remember the latest release the source named. Raises UpdateError for a version that is not a number triple."""
    version = str(version).strip().lstrip("v")
    if not maintenance.VERSION_RE.match(version) or len(version) > 32:
        raise UpdateError("The release has no valid version.", 502)
    now = time.time() if now is None else now
    doc: Document = {
        "id": LATEST,
        "version": version,
        "notes": str(notes or "")[:NOTES_MAX],
        "url": url if isinstance(url, str) and url.startswith("https://") and len(url) <= 300 else None,
        "source": source,
        "checked_at": now,
    }
    storage().put(COLLECTION, LATEST, doc)
    return doc


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None  # a 3xx ends as an HTTPError: the check asks api.github.com and nothing it points to


_OPENER = urllib.request.build_opener(_NoRedirect)


def fetch_release() -> tuple[str, str, str | None]:
    """(version, notes, url) of the latest release at the source in UPDATE_RELEASE_SOURCE. Only github is known:
    the public releases/latest of one repository over HTTPS, read-only, no credentials, no redirects followed."""
    if settings.update_release_source != "github":
        raise UpdateError("Looking for releases is off. A super admin turns it on with UPDATE_RELEASE_SOURCE.", 409)
    request = urllib.request.Request(  # noqa: S310 - the scheme and host are fixed below
        f"https://api.github.com/repos/{settings.update_release_repo}/releases/latest",
        headers={"Accept": "application/vnd.github+json", "User-Agent": "sudoo-panel-updates"},
    )
    try:
        with _OPENER.open(request, timeout=TIMEOUT_SECONDS) as answer:  # noqa: S310
            raw = answer.read(ANSWER_MAX + 1)
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise UpdateError(f"The release source did not answer ({type(error).__name__}).", 502) from None
    if len(raw) > ANSWER_MAX:
        raise UpdateError("The release source sent too much.", 502)
    try:
        data = json.loads(raw)
    except ValueError:
        raise UpdateError("The release source sent something unreadable.", 502) from None
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        raise UpdateError("The release source named no final release.", 502)
    tag = data.get("tag_name")
    if not isinstance(tag, str):
        raise UpdateError("The release has no version.", 502)
    return tag, str(data.get("body") or ""), data.get("html_url") if isinstance(data.get("html_url"), str) else None


def check_now(now: float | None = None) -> Document:
    """The Check now button: ask the source, remember the answer, tell the super admins when it is new."""
    tag, notes, url = fetch_release()
    found = record_release(tag, notes, url, str(settings.update_release_source), now)
    announce(now)
    return found


STATE = "state"
CHECK_EVERY_SECONDS = 6 * 3600


def refresh(now: float | None = None) -> None:
    """One round of the background loop: while the release source is on, ask it at most every CHECK_EVERY_SECONDS
    (a failed answer is not asked again sooner), and announce a new release. Never raises."""
    if settings.update_release_source != "github":
        return
    now = time.time() if now is None else now
    state = storage().get(COLLECTION, STATE) or {"id": STATE}
    if now - float(state.get("attempted_at") or 0) < CHECK_EVERY_SECONDS:
        return
    storage().put(COLLECTION, STATE, {**state, "attempted_at": now})
    try:
        tag, notes, url = fetch_release()
        record_release(tag, notes, url, str(settings.update_release_source), now)
        announce(now)
    except UpdateError as error:
        log.info("panel updates: the release check failed: %s", error)
    except Exception:  # noqa: BLE001 - a failed check never stops the loop
        log.exception("panel updates: the release check")


def approval_words(kind: str, arabic: bool) -> str:
    """What happens to a newer release next, in a sentence (the same rules the Updates page shows)."""
    if kind == "major" and not settings.update_auto_major:
        return (
            "هذا تحديث رئيسي: لا يبدأ حتى يؤكّده مسؤول أعلى في صفحة التحديثات."
            if arabic
            else "This is a major update. It does not run until a super admin confirms it on the Updates page."
        )
    if settings.update_auto_rule == "window":
        return (
            "ستخطّطه اللوحة تلقائيًا لأقرب نافذة صيانة افتراضية."
            if arabic
            else "The panel will plan it for the next default maintenance window by itself."
        )
    return "يبدأه مسؤول أعلى من صفحة التحديثات." if arabic else "A super admin starts it from the Updates page."


def announce(now: float | None = None) -> int:
    """E-mail the super admins once per version when the latest release known is newer than this panel; returns how
    many e-mails went out. Nothing is marked while e-mail is not set up or SUPER_ADMIN_MAIL_UPDATES is off, so it is
    tried again later; a version is marked after one round, whatever the individual sends did."""
    found = latest()
    if found is None:
        return 0
    version = str(found["version"])
    kind = classify(current_version(), version)
    if kind is None:
        return 0
    state = storage().get(COLLECTION, STATE) or {"id": STATE}
    if state.get("announced_version") == version:
        return 0
    from sudoo import accounts, super_admin_mail
    from sudoo.mail import MailError, mailer, send
    from sudoo.mail.render import panel_url

    if not mailer().ready or not super_admin_mail.wanted("updates"):
        return 0
    base = panel_url() or ""
    sent = 0
    for name, account in sorted(accounts.all_users().items()):
        if account.get("role") != "super_admin" or not account.get("email"):
            continue
        arabic = accounts.language(account) == "ar"
        try:
            send(
                str(account["email"]),
                "panel_update_available_ar" if arabic else "panel_update_available",
                name=accounts.display_name(name, account),
                version=version,
                current=current_version(),
                kind=KIND_AR[kind] if arabic else kind,
                approval=approval_words(kind, arabic),
                link=f"{base}/updates" if base else "",
            )
            sent += 1
        except (MailError, KeyError, ValueError) as error:
            audit.record(RULE_WHO, None, "update e-mail not sent", ok=False, detail=f"{version}: {name}: {error}")
    storage().put(COLLECTION, STATE, {**(storage().get(COLLECTION, STATE) or state), "announced_version": version})
    return sent


# ---------------------------------------------------------------- proposing an update


def open_item(version: str) -> Document | None:
    """The item for this version that has not ended, if there is one."""
    for item in storage().all(maintenance.COLLECTION).values():
        if (
            item.get("kind") == "panel_update"
            and item.get("version") == version
            and item.get("status") in maintenance.OPEN
        ):
            return item
    return None


def propose(version: str, by: str, mode: str, start: float | None = None, now: float | None = None) -> Document:
    """Plan an update to `version`. mode: "now" (the soonest start), "at" (at `start`), or "window" (the next
    default window). `by` is a super admin pressing the button, or RULE_WHO for the standing rule; a super admin's
    press is the confirmation of a major update, the rule's is not. Raises UpdateError."""
    now = time.time() if now is None else now
    version = str(version).strip().lstrip("v")
    kind = classify(current_version(), version)
    if kind is None:
        raise UpdateError("That version is not newer than the one this panel runs.", 409)
    existing = open_item(version)
    if mode not in ("now", "at", "window"):
        raise UpdateError("mode: now, at or window.", 400)
    if existing is not None and by != RULE_WHO:
        if existing.get("status") == "running":
            raise UpdateError("This update is running already.", 409)
        item = existing
    elif existing is not None:
        return existing
    else:
        try:
            definition = maintenance.clean(
                {
                    "id": str(uuid.uuid4()),
                    "kind": "panel_update",
                    "scope": "panel",
                    "targets": [],
                    "version": version,
                    "reason": {
                        "en": f"Update the panel to version {version} ({kind} update).",
                        "ar": f"تحديث اللوحة إلى الإصدار {version} (تحديث {KIND_AR[kind]}).",
                    },
                    "estimated_minutes": ESTIMATED_MINUTES,
                    "earliest_start": int(now),
                    "deadline": int(now) + DEADLINE_DAYS * 86400,
                    "required": False,
                }
            )
        except maintenance.Refused as error:
            raise UpdateError(str(error), 422) from None
        item, new = maintenance._record(definition, None, now)  # noqa: SLF001 - the one writer of items
        if new:
            audit.record(by, None, "panel update planned", detail=f"{version} ({kind}) by {by}")
            maintenance._announced(item)  # noqa: SLF001
    confirmed = by != RULE_WHO
    if confirmed and item.get("confirmed_by") != by:
        item = (
            maintenance._change(  # noqa: SLF001
                item["id"], lambda doc: None if doc is None else {**doc, "confirmed_by": by, "confirmed_at": now}
            )
            or item
        )
        audit.record(by, None, "panel update confirmed", detail=f"{version} ({kind})")
    if by == RULE_WHO and needs_confirmation(item):
        return item  # a major update stays "proposed": it waits for a super admin
    try:
        if mode == "window":
            first = maintenance.default_start(item, now)
            if first is None:
                raise UpdateError("No maintenance window opens before this update's deadline.", 409)
            return maintenance._set_window(
                item["id"], first, "default", None if by == RULE_WHO else by, now
            )  # noqa: SLF001
        lo, _ = maintenance.bounds(item, now)
        chosen = lo if mode == "now" else float(start or 0)
        return maintenance.choose(item["id"], chosen, by, now=now)
    except maintenance.MaintenanceError as error:
        raise UpdateError(str(error), error.status) from None


def auto_rule(now: float | None = None) -> Document | None:
    """The standing rule, one round: when the latest release known is newer, not a major one (unless
    UPDATE_AUTO_MAJOR), and not planned yet, plan it for the next default window. A major update is planned as
    "proposed" only, so administrators are told and a super admin confirms it."""
    if settings.update_auto_rule != "window":
        return None
    found = latest()
    if found is None or open_item(str(found["version"])) is not None:
        return None
    if classify(current_version(), str(found["version"])) is None:
        return None
    return propose(str(found["version"]), RULE_WHO, "window", now=now)


# ---------------------------------------------------------------- what the Updates page shows


def view(now: float | None = None) -> dict[str, Any]:
    """The Updates page: this panel's version, the latest release known and its class, the update planned for it, the
    rules in force, and the history (updates planned or run in the last days kept by the maintenance module)."""
    now = time.time() if now is None else now
    have = current_version()
    found = latest()
    kind = classify(have, str(found["version"])) if found else None
    planned = open_item(str(found["version"])) if found else None
    history = [
        maintenance.resource(item, now) for item in maintenance.items(now=now) if item.get("kind") == "panel_update"
    ]
    return {
        "current": have,
        "latest": (
            None
            if found is None
            else {
                "version": found["version"],
                "class": kind,
                "newer": kind is not None,
                "notes": found["notes"],
                "url": found["url"],
                "checked_at": maintenance.iso(found["checked_at"]),
                "source": found["source"],
            }
        ),
        "planned": None if planned is None else maintenance.resource(planned, now),
        "needs_confirmation": bool(planned is not None and needs_confirmation(planned, have)),
        "history": history,
        "rules": {
            "release_source": settings.update_release_source,
            "auto_rule": settings.update_auto_rule,
            "auto_major": bool(settings.update_auto_major),
            "default_window": settings.maintenance_default_window,
            "default_days": settings.maintenance_default_days,
            "timezone": settings.timezone,
        },
    }
