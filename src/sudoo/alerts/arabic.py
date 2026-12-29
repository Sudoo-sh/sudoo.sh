"""An alert, or a notification shaped as one, in Arabic: its title, text, hint and facts (core/reasons_ar.py), for the
e-mails and the chat channels. What is stored, the API and the signed JSON stay English."""

from __future__ import annotations

from typing import Any

from sudoo.config import settings
from sudoo.core.reasons_ar import in_arabic, notice_in_arabic

MARKS = {"recovered": "Resolved", "info": "Notice"}
MARKS_AR = {"recovered": "انتهت المشكلة", "info": "إشعار"}
OPEN, OPEN_AR = "Open Sudoo.sh", "افتح Sudoo.sh"


def mark(record: dict[str, Any], arabic: bool) -> str:
    """The word before the title."""
    severity = str(record.get("severity"))
    return MARKS_AR.get(severity, "تنبيه") if arabic else MARKS.get(severity, "Alert")


def channel() -> bool:
    """Whether a chat channel is written in Arabic: nobody's own language fits it, so the panel's decides."""
    return settings.default_language == "ar"


def translated(record: dict[str, Any]) -> dict[str, Any]:
    return {
        **record,
        "title": notice_in_arabic(str(record.get("title") or "")),
        "text": in_arabic(str(record.get("text") or "")),
        "hint": in_arabic(str(record["hint"])) if record.get("hint") else None,
        "details": [notice_in_arabic(str(item)) for item in record.get("details") or []],
    }
