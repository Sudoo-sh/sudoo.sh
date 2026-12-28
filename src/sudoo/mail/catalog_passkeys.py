"""The e-mails about an account's passkeys (auth/passkeys.py), added to catalog.MESSAGES:

passkey_added      a passkey was added to the account
passkey_removed    a passkey was removed from the account
..._ar             the same in Arabic, for accounts that use Arabic

They are sent whatever the sign-in e-mail choice is: they are about the account's security.
"""

from __future__ import annotations

from .catalog import BLOCK, LINK, Message, Placeholder, details_block

_WHO = "The account whose passkeys changed"


def _placeholders(arabic: bool) -> tuple[Placeholder, ...]:
    rows = (
        [("الوقت", "الثلاثاء 18 نوفمبر 2026، 09:41 UTC"), ("العنوان", "203.0.113.9"),
         ("الجهاز", "Firefox on macOS"), ("مفتاح المرور", "MacBook")]
        if arabic
        else [("When", "Tuesday 18 November 2026, 09:41 UTC"), ("From", "203.0.113.9"),
              ("Device", "Firefox on macOS"), ("Passkey", "MacBook")]
    )  # fmt: skip
    return (
        Placeholder("name", "The person's first name, or their user name", "Huda"),
        Placeholder("passkey", "The passkey's name", "MacBook"),
        Placeholder("time", "When it changed", "Tuesday 18 November 2026, 09:41 UTC"),
        Placeholder("ip", "The address the change came from", "203.0.113.9"),
        Placeholder("device", "Browser and system, from the browser's description", "Firefox on macOS"),
        Placeholder(
            "details", "When, from where, which device and which passkey, in a box", details_block(rows), BLOCK
        ),
        Placeholder("account_link", "The account page", "https://panel.example.com/account", LINK),
    )


MESSAGES = (
    Message(
        key="passkey_added",
        name="Passkey added",
        description="A passkey was added to the account, so people notice one that was not theirs.",
        recipients=_WHO,
        kicker="Security",
        preheader="{{ passkey }}, {{ time }}",
        subject="A passkey was added to your Sudoo.sh account",
        title="A new passkey opens your account.",
        body=(
            "Hi {{ name }},\n\n"
            "The passkey **{{ passkey }}** was added to your account. It can now sign in to Sudoo.sh.\n\n"
            "{{ details }}\n\n"
            "If this was you, there is nothing to do.\n\n"
            "> **Not you?** Remove the passkey and change your password now from your account page, or "
            "ask an administrator.\n\n"
            "[Open your account]({{ account_link }})"
        ),
        placeholders=_placeholders(False),
        required=("passkey",),
    ),
    Message(
        key="passkey_added_ar",
        name="Passkey added (Arabic)",
        description="The same e-mail in Arabic.",
        recipients=_WHO,
        kicker="الأمان",
        preheader="{{ passkey }}، {{ time }}",
        subject="أُضيف مفتاح مرور إلى حسابك في Sudoo.sh",
        title="مفتاح مرور جديد يفتح حسابك.",
        body=(
            "أهلًا {{ name }}،\n\n"
            "أُضيف مفتاح المرور **{{ passkey }}** إلى حسابك، ويمكنه الآن تسجيل الدخول إلى Sudoo.sh.\n\n"
            "{{ details }}\n\n"
            "إن كنت أنت من أضافه، فلا يلزمك فعل شيء.\n\n"
            "> **لست أنت؟** احذف مفتاح المرور وغيّر كلمة المرور الآن من صفحة حسابك، أو اطلب ذلك من "
            "المسؤول.\n\n"
            "[افتح حسابك]({{ account_link }})"
        ),
        placeholders=_placeholders(True),
        required=("passkey",),
    ),
    Message(
        key="passkey_removed",
        name="Passkey removed",
        description="A passkey was removed from the account.",
        recipients=_WHO,
        kicker="Security",
        preheader="{{ passkey }}, {{ time }}",
        subject="A passkey was removed from your Sudoo.sh account",
        title="A passkey was removed.",
        body=(
            "Hi {{ name }},\n\n"
            "The passkey **{{ passkey }}** no longer belongs to your account. It can no longer sign in to"
            " Sudoo.sh.\n\n"
            "{{ details }}\n\n"
            "If this was you, there is nothing to do.\n\n"
            "> **Not you?** Change your password now from your account page, or ask an administrator.\n\n"
            "[Open your account]({{ account_link }})"
        ),
        placeholders=_placeholders(False),
        required=("passkey",),
    ),
    Message(
        key="passkey_removed_ar",
        name="Passkey removed (Arabic)",
        description="The same e-mail in Arabic.",
        recipients=_WHO,
        kicker="الأمان",
        preheader="{{ passkey }}، {{ time }}",
        subject="حُذف مفتاح مرور من حسابك في Sudoo.sh",
        title="حُذف مفتاح مرور.",
        body=(
            "أهلًا {{ name }}،\n\n"
            "لم يعد مفتاح المرور **{{ passkey }}** تابعًا لحسابك، ولا يستطيع تسجيل الدخول إلى Sudoo.sh.\n\n"
            "{{ details }}\n\n"
            "إن كنت أنت من حذفه، فلا يلزمك فعل شيء.\n\n"
            "> **لست أنت؟** غيّر كلمة المرور الآن من صفحة حسابك، أو اطلب ذلك من المسؤول.\n\n"
            "[افتح حسابك]({{ account_link }})"
        ),
        placeholders=_placeholders(True),
        required=("passkey",),
    ),
)
