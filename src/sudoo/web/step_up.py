"""The confirmation window ("Confirm it's you"): one fresh check of the person, kept in the signed-in session for every
sensitive action (reading or changing instance passwords, second factors, recovery codes, passkeys, GitHub unlink, API
tokens, the security settings, the administrator's changes of other accounts and of access). web/v1/confirm.py grants
it, and so does a sign-in that finishes fully (web/signin.py: the same rules as a confirmation); web/credential_gate.py
relies on it. The window is never shown to the person (no timer, no minutes): it simply asks again when it has ended.

The session is the browser's signed cookie (Flask's SECRET_KEY, accounts.session_secret): its content cannot be made
or changed without the key, so a stamp here was written by this panel. A stamp is only accepted when ALL of these hold,
each checked on the request that relies on it: it has the expected shape; its purpose is "sensitive"; it names the
signed-in user; it carries this session's id (a sign-out, which ends the id, ends it) and this session's version (a
password change or ending the other sessions, which change the version, end it); it is not from the future and not
older than CONFIRM_WINDOW_MINUTES; the person was not away: the gap since the last request that carried
`X-Sudoo-Activity: 1` (a real action in the web app, never a background poll) is not longer than CONFIRM_IDLE_MINUTES
(sleep, a closed laptop, a tab left alone); and, when the account has a second factor or a passkey now, it was not
made with a weaker method (the password alone, an e-mail sign-in code, GitHub). Anything else is dropped from the
session and refused. A request that relies on a stamp never renews it: only a new check does; an activity request only
moves the last-activity time, never the window's end. DELETE /session/confirm drops it (the web app calls it quietly
when the person is away).

Limit: the stamp proves that someone holding this session passed a check within the window. A copy of the whole cookie
made inside that window carries it as well, as it carries the session itself."""

from __future__ import annotations

import math
import time
from typing import Any

from flask import session

from sudoo.config import settings

PURPOSE = "sensitive"
KEY = "step_up"
PASSWORD = "password"  # the method of a stamp made with the password alone (an account with no second factor)
WEAK = frozenset({PASSWORD, "email_code", "github"})  # methods that count only while the account has nothing stronger
ACTIVITY_HEADER = "X-Sudoo-Activity"
FUTURE_SLACK = 2.0  # seconds a stamp may be ahead of this clock before it is refused
MIN_MINUTES, MAX_MINUTES, DEFAULT_MINUTES = 5, 60, 15
IDLE_MIN, IDLE_MAX, IDLE_DEFAULT = 1, 30, 5


def mail_key(user: str) -> tuple[str, str]:
    """Where the e-mailed code of this check is kept: its own purpose, never the sign-in code's, and tied to this
    session (a code asked for in one session does not work in another)."""
    return (user, f"{PURPOSE}:{session.get('sid') or ''}")


def window() -> int:
    """Seconds a check stays fresh: CONFIRM_WINDOW_MINUTES, kept between 5 and 60 minutes whatever was configured."""
    try:
        minutes = int(settings.confirm_window_minutes)
    except (TypeError, ValueError):
        minutes = DEFAULT_MINUTES
    return 60 * min(MAX_MINUTES, max(MIN_MINUTES, minutes))


def idle() -> int:
    """Seconds without an activity request after which the window ends: CONFIRM_IDLE_MINUTES, kept between 1 and 30."""
    try:
        minutes = int(settings.confirm_idle_minutes)
    except (TypeError, ValueError):
        minutes = IDLE_DEFAULT
    return 60 * min(IDLE_MAX, max(IDLE_MIN, minutes))


def grant(user: str, method: str, version: object) -> float:
    """Record a check that just passed, for this session and user. Returns when it ends."""
    now = time.time()
    session[KEY] = {
        "purpose": PURPOSE,
        "user": user,
        "sid": session.get("sid"),
        "version": version,
        "method": method,
        "at": now,
        "active": now,
    }
    return now + window()


def touch(activity: bool) -> None:
    """Every request of a browser session, before its route: a stamp whose last activity is older than idle() is
    dropped (the person was away); otherwise a request marked as a real action (`activity`) moves the last activity to
    now. The window's own end (`at` + window()) never moves."""
    stamp: Any = session.get(KEY)
    if stamp is None:
        return
    active = stamp.get("active", stamp.get("at")) if isinstance(stamp, dict) else None
    now = time.time()
    if (
        isinstance(active, bool)
        or not isinstance(active, (int, float))
        or not math.isfinite(active)
        or now - active > idle()
    ):
        session.pop(KEY, None)
    elif activity and now > active:
        session[KEY] = {**stamp, "active": now}


def fresh(user: str, version: object, purpose: str = PURPOSE, *, enrolled: bool = False) -> bool:
    """Whether this session holds a valid stamp for `purpose`, made by `user`. An invalid one is removed. `enrolled`:
    the account has a second factor or a passkey now, so a stamp made with a weaker method (WEAK) no longer counts."""
    if KEY not in session:
        return False
    stamp: Any = session.get(KEY)
    ok = _valid(stamp, user, version, purpose) and not (enrolled and stamp.get("method") in WEAK)
    if not ok:
        session.pop(KEY, None)
    return ok


def lock() -> bool:
    """End the window now. Whether there was a stamp."""
    return session.pop(KEY, None) is not None


def _valid(stamp: Any, user: str, version: object, purpose: str) -> bool:
    if not isinstance(stamp, dict):
        return False
    at, sid = stamp.get("at"), stamp.get("sid")
    if isinstance(at, bool) or not isinstance(at, (int, float)) or not math.isfinite(at):
        return False
    if not isinstance(sid, str) or not sid or sid != session.get("sid"):
        return False
    if stamp.get("purpose") != purpose or stamp.get("user") != user:
        return False
    if isinstance(version, bool) or stamp.get("version") != version or version != session.get("version"):
        return False
    active = stamp.get("active", at)
    if isinstance(active, bool) or not isinstance(active, (int, float)) or not math.isfinite(active):
        return False
    now = time.time()
    return -FUTURE_SLACK <= now - at <= window() and now - active <= idle()
