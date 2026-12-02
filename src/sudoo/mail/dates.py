"""Dates and times written into e-mails, in the e-mail's language: "Tuesday 02 December 2026, 10:00" in English,
"الثلاثاء 2 ديسمبر 2026، 10:00" in Arabic (Western digits, or Arabic-Indic ones with MAIL_ARABIC_DIGITS).
"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

DAYS_AR = ("الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد")
MONTHS_AR = ("يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر",
             "ديسمبر")  # fmt: skip
_INDIC = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


def digits(text: str, indic: bool) -> str:
    return text.translate(_INDIC) if indic else text


def long_date(at: float, zone: ZoneInfo, arabic: bool, indic: bool = False, with_time: bool = True) -> str:
    """The day, date and (with_time) the clock time of `at` in `zone`; no zone name."""
    moment = datetime.fromtimestamp(float(at), zone)
    if not arabic:
        return moment.strftime("%A %d %B %Y, %H:%M" if with_time else "%A %d %B %Y")
    text = f"{DAYS_AR[moment.weekday()]} {moment.day} {MONTHS_AR[moment.month - 1]} {moment.year}"
    if with_time:
        text += f"، {moment:%H:%M}"
    return digits(text, indic)


def short_date(at: float, zone: ZoneInfo, arabic: bool, indic: bool = False) -> str:
    """2026-11-29 02:00 in English; "29 نوفمبر 2026، 02:00" in Arabic."""
    moment = datetime.fromtimestamp(float(at), zone)
    if not arabic:
        return f"{moment:%Y-%m-%d %H:%M}"
    return digits(f"{moment.day} {MONTHS_AR[moment.month - 1]} {moment.year}، {moment:%H:%M}", indic)
