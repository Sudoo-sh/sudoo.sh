"""The e-mails about a change of an account's panel role (role_notices.py), added to catalog.MESSAGES:

role_raised       the account's role now allows more than before (for example Administrator -> Super admin)
role_lowered      the account's role now allows less than before (for example Super admin -> Administrator)
..._ar            the same in Arabic, for accounts that use Arabic

Sent while ROLE_CHANGE_EMAILS is on, whoever made the change (also one's own).
"""

from __future__ import annotations

import html

from markupsafe import Markup

from .catalog import BLOCK, LINK, Message, Placeholder, details_block
from .textformat import Block

_WHO = "The person whose panel role changed (ROLE_CHANGE_EMAILS)"


def list_block(heading: str, items: list[str]) -> Block:
    """A heading and a bulleted list in a quiet box (what the new role allows, or no longer allows)."""
    if not items:
        return Block(Markup(""), "")
    rows = "".join(
        f'<tr><td dir="auto" style="padding:2px 14px; color:#212529;">&bull;&nbsp;{html.escape(item)}</td></tr>'
        for item in items
    )
    box = (
        '<table role="presentation" border="0" cellpadding="0" cellspacing="0" width="100%" style="margin:0 0 16px 0; '
        'font-size:13px; color:#6C757D; background-color:#F8F9FA; border-radius:6px;">'
        '<tr><td style="padding:8px 0 0 0;"></td></tr>'
        f'<tr><td dir="auto" style="padding:0 14px 4px 14px; font-weight:bold; color:#454748;">{html.escape(heading)}'
        f'</td></tr>{rows}<tr><td style="padding:0 0 8px 0;"></td></tr></table>'
    )
    return Block(Markup(box), heading + "\n" + "\n".join(f"  - {item}" for item in items))


def _placeholders(arabic: bool) -> tuple[Placeholder, ...]:
    if arabic:
        details = details_block([("من", "مسؤول"), ("إلى", "مسؤول أعلى"), ("بواسطة", "سارة نصار"),
                                 ("الوقت", "الثلاثاء 18 نوفمبر 2026، 09:41 UTC")])  # fmt: skip
        changes = list_block("ما يمكنك فعله الآن", ["تغيير إعدادات اللوحة", "تحديث اللوحة"])
        note = "سيُطلب منك إعداد تطبيق المصادقة عند تسجيل الدخول التالي."
    else:
        details = details_block([("From", "Administrator"), ("To", "Super admin"), ("By", "Sara Nassar"),
                                 ("When", "Tuesday 18 November 2026, 09:41 UTC")])  # fmt: skip
        changes = list_block("What you can now do", ["Change the panel's settings", "Update the panel"])
        note = "You will be asked to set up an authenticator app when you next sign in."
    return (
        Placeholder("name", "The person's first name, or their user name", "Huda"),
        Placeholder("before", "The role before the change", "مسؤول" if arabic else "Administrator"),
        Placeholder("role", "The new role", "مسؤول أعلى" if arabic else "Super admin"),
        Placeholder("by", "Who made the change", "سارة نصار" if arabic else "Sara Nassar"),
        Placeholder("time", "When it changed", "Tuesday 18 November 2026, 09:41 UTC"),
        Placeholder("details", "The old and new role, who changed it and when, in a box", details, BLOCK),
        Placeholder("changes", "What the person can now do, or can no longer do, in a box", changes, BLOCK),
        Placeholder("next_step", "What happens at the next sign-in (empty when nothing more)", note),
        Placeholder("sign_in_link", "The panel's sign-in page", "https://panel.example.com/login", LINK),
    )


MESSAGES = (
    Message(
        key="role_raised",
        name="Panel role raised",
        description="Someone's role on the panel now allows more (for example Administrator to Super admin).",
        recipients=_WHO,
        kicker="Your account",
        preheader="{{ before }} -> {{ role }}",
        subject="You are now {{ role }} on Sudoo.sh",
        title="Your role was raised",
        body=(
            "Hello {{ name }},\n\n"
            "Your role on the panel changed from {{ before }} to **{{ role }}** ({{ by }}).\n\n"
            "{{ details }}\n\n"
            "{{ changes }}\n\n"
            "You were signed out so that the new role applies. Sign in again to use it. {{ next_step }}\n\n"
            "> Did not expect this change? Contact your administrator.\n\n"
            "[Sign in]({{ sign_in_link }})"
        ),
        placeholders=_placeholders(False),
        required=("role",),
    ),
    Message(
        key="role_raised_ar",
        name="Panel role raised (Arabic)",
        description="The same e-mail in Arabic.",
        recipients=_WHO,
        kicker="حسابك",
        preheader="{{ before }} ← {{ role }}",
        subject="أصبحت الآن {{ role }} في Sudoo.sh",
        title="رُفع دورك",
        body=(
            "مرحبًا {{ name }}،\n\n"
            "تغيّر دورك في اللوحة من {{ before }} إلى **{{ role }}** ({{ by }}).\n\n"
            "{{ details }}\n\n"
            "{{ changes }}\n\n"
            "سُجّل خروجك ليُطبَّق الدور الجديد، فسجّل الدخول من جديد لاستخدامه. {{ next_step }}\n\n"
            "> لم تتوقع هذا التغيير؟ تواصل مع المسؤول.\n\n"
            "[تسجيل الدخول]({{ sign_in_link }})"
        ),
        placeholders=_placeholders(True),
        required=("role",),
    ),
    Message(
        key="role_lowered",
        name="Panel role lowered",
        description="Someone's role on the panel now allows less (for example Super admin to Administrator).",
        recipients=_WHO,
        kicker="Your account",
        preheader="{{ before }} -> {{ role }}",
        subject="Your role on Sudoo.sh is now {{ role }}",
        title="Your role was changed",
        body=(
            "Hello {{ name }},\n\n"
            "Your role on the panel changed from {{ before }} to **{{ role }}** ({{ by }}).\n\n"
            "{{ details }}\n\n"
            "{{ changes }}\n\n"
            "You were signed out so that the new role applies. Sign in again to continue. {{ next_step }}\n\n"
            "> Did not expect this change? Contact your administrator.\n\n"
            "[Sign in]({{ sign_in_link }})"
        ),
        placeholders=_placeholders(False),
        required=("role",),
    ),
    Message(
        key="role_lowered_ar",
        name="Panel role lowered (Arabic)",
        description="The same e-mail in Arabic.",
        recipients=_WHO,
        kicker="حسابك",
        preheader="{{ before }} ← {{ role }}",
        subject="أصبح دورك في Sudoo.sh الآن {{ role }}",
        title="تغيّر دورك",
        body=(
            "مرحبًا {{ name }}،\n\n"
            "تغيّر دورك في اللوحة من {{ before }} إلى **{{ role }}** ({{ by }}).\n\n"
            "{{ details }}\n\n"
            "{{ changes }}\n\n"
            "سُجّل خروجك ليُطبَّق الدور الجديد، فسجّل الدخول من جديد للمتابعة. {{ next_step }}\n\n"
            "> لم تتوقع هذا التغيير؟ تواصل مع المسؤول.\n\n"
            "[تسجيل الدخول]({{ sign_in_link }})"
        ),
        placeholders=_placeholders(True),
        required=("role",),
    ),
)
