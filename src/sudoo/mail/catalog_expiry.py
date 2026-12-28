"""The e-mails about the end of an instance's lifetime (instances/expiry.py), added to catalog.MESSAGES:

instance_expiry_warning   an instance expires in a few days (EXPIRY_WARNING_DAYS)
instance_stopped          an instance expired and was stopped; it is deleted after EXPIRY_GRACE_DAYS
..._ar                    the same in Arabic, for accounts that use Arabic
"""

from __future__ import annotations

from .catalog import LINK, Message, Placeholder

_BASE = (
    Placeholder("name", "The person's first name, or their user name", "Huda"),
    Placeholder("instance", "The instance", "acme-dev-3"),
    Placeholder("project", "Its project (empty for an instance without one)", "Acme Retail"),
    Placeholder("expires", "When its lifetime ends", "Tuesday 02 December 2026, 09:41 UTC"),
    Placeholder("link", "The instance in the panel", "https://panel.example.com/i/acme-dev-3", LINK),
)
_WARNING = (*_BASE, Placeholder("days", "Days left, rounded", 3))
_STOPPED = (
    *_BASE,
    Placeholder("delete_on", "When it is deleted unless it is extended", "Tuesday 09 December 2026, 09:41 UTC"),
)
_WHO = "The person who made the instance, and the project's administrators (each may turn it off on their account page)"

MESSAGES = (
    Message(
        key="instance_expiry_warning",
        name="Instance expires soon",
        description="An instance's lifetime ends in a few days (EXPIRY_WARNING_DAYS). Sent once for each expiry date.",
        recipients=_WHO,
        kicker="{{ instance }}",
        preheader="Expires {{ expires }}",
        subject="{{ instance }} expires in {{ days }} days",
        title="{{ instance }} is about to stop.",
        body=(
            "Hi {{ name }},\n\n"
            "The time of **{{ instance }}** runs out on {{ expires }}. It is then stopped, and deleted a "
            "few days later, with a backup.\n\n"
            "Still need it? Open it and choose Extend.\n\n"
            "[Open {{ instance }}]({{ link }})"
        ),
        placeholders=_WARNING,
        required=("instance",),
        mood="trouble",
        timeline=(
            ("{{ expires }}", "It will be stopped", True),
            ("A few days later", "It will be deleted, with a backup", False),
        ),
    ),
    Message(
        key="instance_expiry_warning_ar",
        name="Instance expires soon (Arabic)",
        description="The same e-mail in Arabic.",
        recipients=_WHO,
        kicker="{{ instance }}",
        preheader="ينتهي في {{ expires }}",
        subject="تنتهي مدة {{ instance }} بعد {{ days }} أيام",
        title="ستتوقف {{ instance }} قريبًا.",
        body=(
            "أهلًا {{ name }}،\n\n"
            "تنتهي مدة البيئة **{{ instance }}** في {{ expires }}. بعدها تُوقَف، ثم تُحذف بعد بضعة أيام "
            "مع نسخة احتياطية.\n\n"
            "ما زلت تحتاجها؟ افتحها واختر تمديد.\n\n"
            "[افتح {{ instance }}]({{ link }})"
        ),
        placeholders=_WARNING,
        required=("instance",),
        mood="trouble",
        timeline=(("{{ expires }}", "ستتوقف", True), ("بعد بضعة أيام", "ستُحذف مع نسخة احتياطية", False)),
    ),
    Message(
        key="instance_stopped",
        name="Instance stopped, will be deleted",
        description="An instance's lifetime ended: it was stopped and will be deleted after EXPIRY_GRACE_DAYS.",
        recipients=_WHO,
        kicker="{{ instance }}",
        preheader="Will be deleted on {{ delete_on }}",
        subject="{{ instance }} was stopped and will be deleted on {{ delete_on }}",
        title="{{ instance }} was stopped.",
        body=(
            "Hi {{ name }},\n\n"
            "The time of **{{ instance }}** ran out on {{ expires }}, so it was stopped. Nothing was "
            "deleted yet.\n\n"
            "Still need it? An administrator can extend it, and it starts again. Otherwise it will be "
            "deleted, with a backup.\n\n"
            "[Open {{ instance }}]({{ link }})"
        ),
        placeholders=_STOPPED,
        required=("instance",),
        mood="trouble",
        timeline=(
            ("{{ expires }}", "It was stopped", False),
            ("{{ delete_on }}", "It will be deleted, with a backup", True),
        ),
    ),
    Message(
        key="instance_stopped_ar",
        name="Instance stopped, will be deleted (Arabic)",
        description="The same e-mail in Arabic.",
        recipients=_WHO,
        kicker="{{ instance }}",
        preheader="ستُحذف في {{ delete_on }}",
        subject="أُوقفت {{ instance }} وستُحذف في {{ delete_on }}",
        title="أُوقفت {{ instance }}.",
        body=(
            "أهلًا {{ name }}،\n\n"
            "انتهت مدة البيئة **{{ instance }}** في {{ expires }} فأُوقفت. لم يُحذف شيء بعد.\n\n"
            "ما زلت تحتاجها؟ يستطيع مدير تمديدها فتعمل من جديد. وإلا فستُحذف مع نسخة "
            "احتياطية.\n\n"
            "[افتح {{ instance }}]({{ link }})"
        ),
        placeholders=_STOPPED,
        required=("instance",),
        mood="trouble",
        timeline=(("{{ expires }}", "أُوقفت", False), ("{{ delete_on }}", "ستُحذف مع نسخة احتياطية", True)),
    ),
)
