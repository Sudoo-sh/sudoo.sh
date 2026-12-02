"""A fresh check of the second factor, kept in the signed-in session for one purpose.

The session is the browser's signed cookie (Flask's SECRET_KEY, accounts.session_secret): its content cannot be made
or changed without the key, so a stamp here was written by this panel. A stamp is only accepted when ALL of these hold,
each checked on the request that relies on it: it has the expected shape; its purpose is the one asked for; it names
the signed-in user; it carries this session's id (a sign-out, which ends the id, ends it) and this session's version (a
password change, which changes the version, ends it); and it is not from the future and not older than
CREDENTIAL_FRESH_FACTOR_SECONDS. Anything else is dropped from the session and refused. A request that relies on a stamp
never renews it: only a new check does.

Limit: the stamp proves that someone holding this session passed a second-factor check within the window. A copy of the
whole cookie made inside that window carries it as well, as it carries the session itself."""

from __future__ import annotations

import math
import time
from typing import Any

from flask import session

from sudoo.config import settings

PURPOSE = "instance-credentials"
KEY = "step_up"
FUTURE_SLACK = 2.0  # seconds a stamp may be ahead of this clock before it is refused


def mail_key(user: str) -> tuple[str, str]:
    """Where the e-mailed code of this check is kept: its own purpose, never the sign-in code's, and tied to this
    session (a code asked for in one session does not work in another)."""
    return (user, f"{PURPOSE}:{session.get('sid') or ''}")


def window() -> int:
    """Seconds a check stays fresh: the setting, kept between 60 and 900 whatever was configured."""
    try:
        seconds = int(settings.credential_fresh_factor_seconds)
    except (TypeError, ValueError):
        return 300
    return min(900, max(60, seconds))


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
    }
    return now + window()


def fresh(user: str, version: object, purpose: str = PURPOSE) -> bool:
    """Whether this session holds a valid stamp for `purpose`, made by `user`. An invalid one is removed."""
    if KEY not in session:
        return False
    stamp: Any = session.get(KEY)
    ok = _valid(stamp, user, version, purpose)
    if not ok:
        session.pop(KEY, None)
    return ok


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
    age = time.time() - at
    return -FUTURE_SLACK <= age <= window()
