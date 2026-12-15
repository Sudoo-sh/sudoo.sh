"""Production mail status: what a production instance's Odoo sent, failed to send and still has to send.

Read from the instance's own database (MAIL_STATUS_PRODUCTION, on by default), never the messages themselves:

    sent, failed  e-mail notifications of the last MAIL_STATUS_DAYS days by their state (mail_notification:
                  sent; exception or bounce), which Odoo keeps after sending
    queued        e-mails waiting in Odoo's outgoing queue now (mail_mail "outgoing")
    sent_today    notifications sent since midnight, next to MAIL_DAILY_LIMIT (the provider's limit the owner enters)
    last_error    the newest failure reason of the queue (mail_mail "exception"), with every e-mail address in it
                  replaced by "(address)"

The database container must be running; otherwise nothing is measured and the answer says so.
"""

from __future__ import annotations

import re
from typing import Any

from sudoo.config import settings

EMAIL_RE = re.compile(r"[^\s<>\"'(),;:]+@[^\s<>\"'(),;:]+")
ERROR_MAX = 300
SEPARATOR = "|"


def scrub(text: str) -> str:
    """The text without e-mail addresses, on one line, shortened."""
    return " ".join(EMAIL_RE.sub("(address)", text or "").split())[:ERROR_MAX]


def counts_sql(days: int) -> str:
    return (
        "SELECT 'n_' || notification_status, count(*) FROM mail_notification WHERE notification_type = 'email' "
        f"AND create_date > now() - interval '{int(days)} days' GROUP BY notification_status "
        "UNION ALL SELECT 'today', count(*) FROM mail_notification WHERE notification_type = 'email' "
        "AND notification_status = 'sent' AND create_date >= date_trunc('day', now()) "
        "UNION ALL SELECT 'queued', count(*) FROM mail_mail WHERE state = 'outgoing'"
    )


LAST_ERROR_SQL = (
    "SELECT extract(epoch FROM write_date)::bigint, replace(replace(coalesce(failure_reason, ''), chr(10), ' '), "
    "'|', '/') FROM mail_mail WHERE state = 'exception' ORDER BY write_date DESC LIMIT 1"
)


def parse_counts(out: str) -> dict[str, int]:
    """{"sent", "failed", "queued", "sent_today"} from psql -tA output of counts_sql."""
    found = {"sent": 0, "failed": 0, "queued": 0, "sent_today": 0}
    for line in (out or "").splitlines():
        key, _, value = line.strip().partition(SEPARATOR)
        if not value.isdigit():
            continue
        number = int(value)
        if key == "n_sent":
            found["sent"] += number
        elif key in ("n_exception", "n_bounce"):
            found["failed"] += number
        elif key in ("n_ready", "n_process", "n_pending"):
            found["queued"] += number
        elif key == "queued":
            found["queued"] += number
        elif key == "today":
            found["sent_today"] = number
    return found


def parse_last_error(out: str) -> dict[str, Any] | None:
    line = (out or "").strip().splitlines()
    if not line:
        return None
    at, _, text = line[0].partition(SEPARATOR)
    if not at.strip().isdigit():
        return None
    return {"at": int(at), "text": scrub(text) or None}


def status(name: str) -> dict[str, Any]:
    """The instance's mail status for the API."""
    from sudoo import engines
    from sudoo.core.shell import capture
    from sudoo.instances import monitor, odoo

    days = settings.mail_status_days
    answer: dict[str, Any] = {
        "days": days,
        "daily_limit": settings.mail_daily_limit or None,
        "measured": False,
        "sent": None,
        "failed": None,
        "queued": None,
        "sent_today": None,
        "last_error": None,
    }
    if not (monitor.STATUS.get(name) or {}).get("db_running"):
        return answer
    db = odoo.databases(name)[0]

    def ask(sql: str) -> str:
        return capture(engines.of(name).exec_cmd(name, "db", "psql", "-U", "odoo", "-d", db, "-tA", "-F", SEPARATOR,
                                                 "-c", sql))  # fmt: skip

    out = ask(counts_sql(days))
    if not out:
        return answer
    return answer | parse_counts(out) | {"measured": True, "last_error": parse_last_error(ask(LAST_ERROR_SQL))}
