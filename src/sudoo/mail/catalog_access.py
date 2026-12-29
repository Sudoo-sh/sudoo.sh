"""The e-mails of production access rules (instances/access_rules.py), added to catalog.MESSAGES:

access_rules_code       the one-time code that confirms a change of an instance's access rules (by e-mail)
access_rules_changed    an instance's access rules were changed: to the other people who may change them
                        and to the project's clients
..._ar                  the same in Arabic, for accounts that use Arabic
"""

from __future__ import annotations

from dataclasses import replace

from .catalog import _REQUEST_AR, BLOCK, LINK, Message, Placeholder, code_block, details_block

_REQUEST = details_block(
    [("When", "Tuesday 18 November 2026, 09:41 UTC"), ("From", "203.0.113.9"), ("Device", "Firefox on macOS")],
    "Requested",
)

_CODE = (
    Placeholder("name", "The account's name", "Sam"),
    Placeholder("instance", "The production instance", "acme-main"),
    Placeholder("code", "The 6-digit code that confirms the change", "482913"),
    Placeholder("minutes", "How many minutes the code is valid", 10),
    Placeholder("code_box", "The code, large and easy to copy", code_block("482913", 10), BLOCK),
    Placeholder("request", "When, from where and from which device it was asked for, in a box", _REQUEST, BLOCK),
)

_SAMPLES_AR = {"code_box": code_block("482913", 10, arabic=True), "request": _REQUEST_AR}
_CODE_AR = tuple(replace(one, sample=_SAMPLES_AR.get(one.name, one.sample)) for one in _CODE)

_CHANGED = (
    Placeholder("name", "The name of the person told", "Huda"),
    Placeholder("instance", "The production instance", "acme-main"),
    Placeholder("by", "Who changed the rules", "omar"),
    Placeholder("time", "When", "2026-11-23 09:41 UTC"),
    Placeholder(
        "rules",
        "The new rules, in a few plain sentences (English)",
        "Only visitors from JO, PS may open the back office. Always open: payments, webhooks.",
    ),
    Placeholder("link", "The instance's settings in the panel", "https://panel.example.com/i/acme-main/settings", LINK),
)

MESSAGES = (
    Message(
        key="access_rules_code",
        name="Access rules: confirmation code",
        description="The code that confirms a change of a production instance's access rules (beta).",
        recipients="The person changing the rules",
        kicker="Access rules",
        preheader="Works once, for {{ minutes }} minutes",
        subject="Your verification code for the access rules of {{ instance }}",
        title="Confirm who may come in.",
        body=(
            "Hi {{ name }},\n\n"
            "You are changing who can open **{{ instance }}**. Type this code in Sudoo.sh to confirm the "
            "new access rules.\n\n"
            "{{ code_box }}\n\n"
            "{{ request }}\n\n"
            "> **Did not ask for this?** Someone with your password is trying to change who can open a "
            "production instance. Do not share this code, and change your password."
        ),
        placeholders=_CODE,
        required=("code", "code_box"),
    ),
    Message(
        key="access_rules_code_ar",
        name="Access rules: confirmation code (Arabic)",
        description="The same e-mail in Arabic, for people whose panel account (or the panel) uses Arabic.",
        recipients="The person changing the rules",
        kicker="قواعد الوصول",
        preheader="يعمل مرة واحدة. مدة الصلاحية بالدقائق: {{ minutes }}",
        subject="رمز التحقق الخاص بقواعد الوصول إلى {{ instance }}",
        title="أكّد من يمكنه الدخول.",
        body=(
            "أهلًا {{ name }}،\n\n"
            "أنت تغيّر من يمكنه فتح **{{ instance }}**. اكتب هذا الرمز في Sudoo.sh لتأكيد قواعد الوصول "
            "الجديدة.\n\n"
            "{{ code_box }}\n\n"
            "{{ request }}\n\n"
            "> **لم تطلب ذلك؟** هناك من يعرف كلمة مرورك ويحاول تغيير من يمكنه فتح بيئة إنتاج. لا تشارك "
            "هذا الرمز، وغيّر كلمة مرورك."
        ),
        placeholders=_CODE_AR,
        required=("code", "code_box"),
    ),
    Message(
        key="access_rules_changed",
        name="Access rules changed",
        description="A production instance's access rules (beta) were changed.",
        recipients="The other people who may change them (super admins, the project's administrators) and the "
        "project's clients",
        kicker="{{ instance }}",
        preheader="{{ rules }}",
        subject="The access rules of {{ instance }} were changed",
        title="{{ instance }} has new access rules.",
        body=(
            "Hi {{ name }},\n\n"
            "**{{ by }}** changed who can open the production instance **{{ instance }}** ({{ time }}). "
            "From now on:\n\n"
            "{{ rules }}\n\n"
            "[Open the instance's settings]({{ link }})\n\n"
            "> You receive this because you may change these rules too. If you did not expect this "
            "change, check it now."
        ),
        placeholders=_CHANGED,
        required=("instance",),
    ),
    Message(
        key="access_rules_changed_ar",
        name="Access rules changed (Arabic)",
        description="The same e-mail in Arabic, for people whose panel account (or the panel) uses Arabic.",
        recipients="The other people who may change them (super admins, the project's administrators) and the "
        "project's clients",
        kicker="{{ instance }}",
        preheader="{{ rules }}",
        subject="تغيّرت قواعد الوصول إلى {{ instance }}",
        title="قواعد وصول جديدة إلى {{ instance }}.",
        body=(
            "أهلًا {{ name }}،\n\n"
            "غيّر **{{ by }}** من يمكنه فتح بيئة الإنتاج **{{ instance }}** ({{ time }}). من الآن:\n\n"
            "{{ rules }}\n\n"
            "[افتح إعدادات البيئة]({{ link }})\n\n"
            "> تصلك هذه الرسالة لأنك تستطيع تغيير هذه القواعد أيضًا. إن لم تتوقع هذا التغيير، فراجعه "
            "الآن."
        ),
        placeholders=_CHANGED,
        required=("instance",),
    ),
)
