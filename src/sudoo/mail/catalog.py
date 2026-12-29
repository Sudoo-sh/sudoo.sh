"""Every e-mail the panel sends, with its built-in text and the placeholders it may use.

The E-mail templates page (web/v1/mail_templates.py) lists these and lets a super admin change the subject, the
title and the text of each one; the changes are kept in the panel's storage (overrides.py) and the built-in texts
below stay as they are, so "Reset to default" only forgets the change. Texts are in the plain format of textformat.py.

    sign_in_code         the 6-digit code that finishes a sign-in (second factor "email")
    email_sign_in_code   the 6-digit code that signs in without a password (sign-in method "email_code")
    step_up_code         the 6-digit code that confirms it is the account holder before a sensitive change
    email_confirmation   the code that confirms an address for e-mail codes
                         (all four codes: _ar in Arabic, in the language of the account)
    sign_in_notice       "new sign-in to your account", after each sign-in (SIGN_IN_EMAIL); _ar in Arabic
    invitation           an invitation to the panel, with a link to choose a password (invitations.py)
                         (invitation_ar: in the inviter's language)
    access_request_confirm, access_request_admin
                         someone asks for an account: to the person, then to the administrators; _ar in Arabic
    sub_address_flagged  an account uses a sub-addressed e-mail address (SUB_ADDRESS_POLICY=flag): to the super
                         admins (sub_address.py)
    alert                one alert: a failed job, an instance down, a full disk, ... or that it is over
    alert_digest         the daily summary of alerts (ALERT_DIGEST)
    certificate_failed   a custom domain's certificate could not be issued or renewed (an alert of type certificate)
    certificate_expiring a custom domain's certificate expires soon and was not renewed yet
    offsite_failed       a backup could not be copied off-site, or an off-site copy failed its check (an alert)
    offsite_missing      a production instance has had no successful off-site copy for too long (an alert)
    plugin_notice        a notice for the super admins about a plugin (licence ending, switched off, ...)
    push_failed          a deployment triggered by someone's push failed: to the person who pushed
                         (projects/push_failed.py); push_failed_ar is the same in Arabic
    deploy_result        a scheduled update ("Apply at") ended: to who scheduled it and the project's admins
                         (projects/deploy_windows.py); deploy_result_ar in Arabic
    deploy_forced        an update was forced outside the deploy window (or scheduled outside it): to the project's
                         admins; deploy_forced_ar in Arabic
    instance_expiry_warning  an instance expires in a few days; instance_stopped: it expired and was stopped
                         (instances/expiry.py); _ar in Arabic
    access_granted       project access given, changed or removed: to the person (projects/notices.py); also
    access_changed       access_*_ar in Arabic
    access_removed
    access_request       temporary access asked: to the project's admins; access_request_decided: the answer
    access_review        who has access to a project, every ACCESS_REVIEW_DAYS, to its admins
    client_access_request    someone of the panel's owner asks a client to open a closed project or branch
                         (projects/clients.py); client_access_request_ar in Arabic
    client_action_confirm    the link and code that confirm a client's major change in the portal
                         (projects/client_confirm.py); client_action_confirm_ar in Arabic
    client_emergency_access  a super admin forced access to a client's closed project or branch, at once;
                         client_emergency_access_ar in Arabic
    panel_update_available  a newer panel release exists: to the super admins, once per version
                         (panel_updates.py); _ar in Arabic
    maintenance_planned  Sudoo.sh planned maintenance on the panel: to administrators (and the clients of affected
                         projects), with a link to choose its time (maintenance.py); _ar in Arabic
    maintenance_reminder its time comes soon (MAINTENANCE_REMINDER_HOURS), or the default window was chosen; _ar
    maintenance_result   it is done, failed or was cancelled; _ar in Arabic
    passkey_added        a passkey was added to the account; passkey_removed: one was removed (auth/passkeys.py);
                         _ar in Arabic
    support_bundle       an instance's support bundle, to SUPPORT_BUNDLE_EMAIL (instances/support.py)
                         (alerts, certificates, off-site copies, plugin notices, sub-addresses and the test
                         e-mail: _ar in Arabic, catalog_notices_ar.py, in the language of the account with the
                         address, else DEFAULT_LANGUAGE)
    test                 the test e-mail of Settings, E-mail and `sudoo.sh test-email`

Block placeholders (the code box, the details of a request, the list of alerts) are drawn by the functions at the
end of this file, from values the panel made; they are HTML-escaped like everything else.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field, replace
from typing import Any

from markupsafe import Markup

from .dates import in_arabic
from .textformat import BLOCK, LINK, Block, Placeholder

MOODS = ("calm", "trouble", "done")
"""What the colours of an e-mail say: calm (plum and pink), trouble (orange) or done (green). Each has its pictures in
web/public/mail/: top-<mood>.png behind the title and land-<mood>.png at the bottom."""


@dataclass(frozen=True, slots=True)
class Message:
    key: str
    name: str
    description: str
    recipients: str
    kicker: str  # what it is about, in a word or two, for a layout that shows it; may use placeholders (not editable)
    preheader: str  # the line mail programs show after the subject; may use placeholders (not editable)
    subject: str
    title: str
    body: str
    placeholders: tuple[Placeholder, ...]
    required: tuple[str, ...] = ()  # at least one of these must stay in the text (the code of a code e-mail)
    branded: bool = False  # sent to the company's customers: its own name and logo in the header (sales/brand.py)
    # a picture of its own (a file of web/public/mail/, served at <panel>/mail/<hero>) for a layout that shows it (your
    # own, in MAIL_TEMPLATES_DIR); the built-in one has its landscape instead
    hero: str = ""
    # facts above the button: (label, value with placeholders); a fact whose value comes out empty is left out
    facts: tuple[tuple[str, str], ...] = ()
    mood: str = "calm"  # one of MOODS, unless the sender knows better (mail.send(..., mood=...))
    # what happened or will happen, and when, above the button: (when, what, whether it is the one that matters). Only
    # for times the e-mail has; a line whose time comes out empty is left out
    timeline: tuple[tuple[str, str, bool], ...] = ()
    spec: dict[str, Placeholder] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "spec", {p.name: p for p in (*self.placeholders, *COMMON)})

    def samples(self) -> dict[str, Any]:
        """Values for the preview and the test e-mail."""
        return {name: placeholder.sample for name, placeholder in self.spec.items()}


# ---------------------------------------------------------------- blocks


MONO = "Menlo, Consolas, 'Courier New', monospace"
_TABLE = '<table role="presentation" border="0" cellpadding="0" cellspacing="0" width="100%"'


_ARABIC = re.compile("[\u0600-\u06ff]")


def _value(text: str) -> str:
    """A value in its own direction, whatever the language of the e-mail around it; its cell keeps its side."""
    side = ' dir="rtl"' if _ARABIC.search(text) else ""
    return f"<bdi{side}>{html.escape(text)}</bdi>"


def _rows_table(rows: list[tuple[str, str]], heading: str = "") -> Markup:
    cells = "".join(
        '<tr><td class="mail-muted mail-line" width="32%" style="padding:9px 0; border-top:1px solid #E9E3E7; '
        f'color:#6F646B; width:32%; vertical-align:top; overflow-wrap:anywhere;">{html.escape(label)}</td>'
        '<td class="mail-line" style="padding:9px 0; border-top:1px solid #E9E3E7; color:#1F1A1D; '
        f'vertical-align:top; overflow-wrap:anywhere;">{_value(value)}</td></tr>'
        for label, value in rows
        if value
    )
    head = (
        f'<p style="margin:0 0 8px 0; font-size:15px; font-weight:600;">{html.escape(heading)}</p>' if heading else ""
    )
    return Markup(
        f'{head}{_TABLE} class="mail-box" style="table-layout:fixed; margin:6px 0 24px 0; font-size:15px; '
        f'line-height:22px; color:#1F1A1D;">{cells}</table>'
    )


def details_block(rows: list[tuple[str, str]], heading: str = "") -> Block:
    """Labelled facts, one a line: when, from where, which device."""
    shown = [(label, value) for label, value in rows if value]
    if not shown:
        return Block(Markup(""), "")
    text = (f"{heading}\n" if heading else "") + "\n".join(f"{label}: {value}" for label, value in shown)
    return Block(_rows_table(shown, heading), text)


def minutes_ar(count: int) -> str:
    """'10 دقائق' but '15 دقيقة': after 3 to 10 the counted word is plural."""
    return f"{count} {'دقائق' if 3 <= count <= 10 else 'دقيقة'}"


def code_block(code: str, minutes: int, *, arabic: bool = False) -> Block:
    """The one-time code, alone in its element and on its line of the text part, so a mail program finds it and offers
    to copy it; large and selectable with one tap (mail programs run no scripts, so no copy button of our own)."""
    html_hint = (
        f"اضغط على الرمز لتحديده ثم انسخه &middot; صالح لمدة {minutes_ar(int(minutes))} &middot; يُستخدم مرة واحدة"
        if arabic
        else f"Tap the code to select it, then copy &middot; valid for {int(minutes)} minutes &middot; works once"
    )
    text_hint = (
        f"صالح لمدة {minutes_ar(int(minutes))} ويُستخدم مرة واحدة."
        if arabic
        else f"Valid for {int(minutes)} minutes, works once."
    )
    box = (
        f'{_TABLE} style="margin:6px 0 24px 0;"><tr><td style="padding:0;"><div class="mail-code" dir="ltr" '
        'style="display:inline-block; direction:ltr; font-size:40px; line-height:48px; font-weight:600; '
        "letter-spacing:.04em; white-space:nowrap; color:#1F1A1D; -webkit-user-select:all; user-select:all; "
        f'cursor:text;">{html.escape(code)}</div></td></tr>'
        '<tr><td class="mail-muted" style="padding:4px 0 0 0; font-size:14px; line-height:22px; color:#6F646B;">'
        f"{html_hint}</td></tr></table>"
    )
    return Block(Markup(box), f"{code}\n\n{text_hint}")


def lines_block(lines: list[str], *, arabic: bool = False) -> Block:
    """Technical lines (an alert's details) in a monospace box; `arabic`: facts in words, read from the right."""
    if not lines:
        return Block(Markup(""), "")
    font = "font-size:15px; line-height:24px;" if arabic else f"font-family:{MONO}; font-size:13px; line-height:20px;"
    side = ("rtl", "right") if arabic else ("ltr", "left")
    rows = "".join(
        f'<tr><td style="padding:{"12px" if i == 0 else "2px"} 16px {"12px" if i == len(lines) - 1 else "2px"} 16px; '
        f'color:#1F1A1D; {font}">{html.escape(str(line))}</td></tr>'
        for i, line in enumerate(lines)
    )
    box = (
        f'{_TABLE} dir="{side[0]}" class="mail-box mail-lines" style="margin:6px 0 24px 0; direction:{side[0]}; '
        f"text-align:{side[1]}; "
        "table-layout:fixed; overflow-wrap:anywhere; background-color:#F7F2F5; border-collapse:separate; "
        f'border-radius:10px;">{rows}</table>'
    )
    return Block(Markup(box), "\n".join(f"  - {line}" for line in lines))


def alerts_block(items: list[dict[str, Any]], *, arabic: bool = False) -> Block:
    """The alerts of a daily summary: title (a link to it), how often, and the text."""
    rows, text = [], []
    for item in items:
        resolved = "تم الحل: " if arabic else "Resolved: "
        title = (resolved if item.get("severity") == "recovered" else "") + str(item.get("title", ""))
        count = int(item.get("count") or 1)
        link = str(item.get("link") or "")
        safe_link = link if link.startswith(("https://", "http://")) else ""
        shown = (
            f'<a href="{html.escape(safe_link, quote=True)}" style="color:#1F1A1D;">{html.escape(title)}</a>'
            if safe_link
            else html.escape(title)
        )
        repeats = (f" (التكرار: {count})" if arabic else f" ({count} times)") if count > 1 else ""
        times = (
            f' <span class="mail-muted" style="color:#6F646B;">{html.escape(repeats.strip())}</span>' if repeats else ""
        )
        rows.append(
            '<tr><td class="mail-line" style="padding:12px 0; border-top:1px solid #E9E3E7; color:#1F1A1D;">'
            f'<b>{shown}</b>{times}<br><span class="mail-muted" style="color:#6F646B;">{html.escape(str(item.get("text", "")))}</span>'
            "</td></tr>"
        )
        text.append(f"- {title}{repeats}\n  {item.get('text', '')}" + (f"\n  {safe_link}" if safe_link else ""))
    box = (
        f'{_TABLE} class="mail-digest" style="margin:6px 0 24px 0; font-size:15px; line-height:22px;">'
        f"{''.join(rows)}</table>"
    )
    return Block(Markup(box), "\n\n".join(text))


# ---------------------------------------------------------------- placeholders and samples

COMMON = (Placeholder("panel_link", "The address of the panel", "https://panel.example.com", LINK),)

_SAMPLE_REQUEST = details_block(
    [("When", "Tuesday 18 November 2026, 09:41 UTC"), ("From", "203.0.113.9"), ("Device", "Firefox on macOS")],
    "Requested",
)
_SAMPLE_ALERTS = [
    {
        "title": "Instance shop-main is down",
        "text": "It did not answer for 5 minutes.",
        "count": 3,
        "link": "https://panel.example.com/i/shop-main",
        "severity": "problem",
    },
    {
        "title": "Backup of crm-demo failed",
        "text": "The disk is full.",
        "count": 1,
        "link": "https://panel.example.com/i/crm-demo/activity",
        "severity": "problem",
    },
]


_CLIENT_PLACEHOLDERS = (
    Placeholder("name", "The client's name", "Lina Haddad"),
    Placeholder("person", "Who asked, or who forced access", "Omar Saleh"),
    Placeholder("project", "The project", "Nile Logistics"),
    Placeholder("where", "The branch, or the project as a whole", "main"),
    Placeholder("reason", "Why, in their own words", "The invoice report fails since this morning's update."),
    Placeholder("link", "The client portal's page of the project", "https://portal.example.com/p/nile-logistics", LINK),
)
_REQUEST_PLACEHOLDERS = (*_CLIENT_PLACEHOLDERS, Placeholder("hours", "How many hours they ask for", 4))
_EMERGENCY_PLACEHOLDERS = (*_CLIENT_PLACEHOLDERS, Placeholder("minutes", "How many minutes the access lasts", 60))

_CONFIRM_PLACEHOLDERS = (
    Placeholder("name", "The client's name", "Lina Haddad"),
    Placeholder("project", "The project", "Nile Logistics"),
    Placeholder("action", "The change asked for", "Close the branch main"),
    Placeholder("code", "The 6-digit code (works once)", "482913"),
    Placeholder("code_box", "The code, large and easy to copy", code_block("482913", 15), BLOCK),
    Placeholder("minutes", "How many minutes the link and the code work", 15),
    Placeholder(
        "link",
        "The confirmation link (works once, in the same browser)",
        "https://portal.example.com/confirm#sample",
        LINK,
    ),
)

_CONFIRM_PLACEHOLDERS_AR = tuple(
    replace(one, sample=code_block("482913", 15, arabic=True)) if one.name == "code_box" else one
    for one in _CONFIRM_PLACEHOLDERS
)

_DEPLOY_RESULT_PLACEHOLDERS = (
    Placeholder("name", "The first name of the person told", "Ada"),
    Placeholder("project", "The project", "Acme ERP"),
    Placeholder("branch", "The branch", "main"),
    Placeholder("instance", "The instance updated", "acme-main"),
    Placeholder("result", "How it went", "succeeded"),
    Placeholder("by", "Who scheduled it", "omar"),
    Placeholder("link", "The branch in the panel", "https://panel.example.com/projects/acme/branches/main", LINK),
)
_DEPLOY_FORCED_PLACEHOLDERS = (
    Placeholder("name", "The first name of the admin told", "Ada"),
    Placeholder("project", "The project", "Acme ERP"),
    Placeholder("branch", "The branch", "main"),
    Placeholder("by", "Who forced it", "omar"),
    Placeholder("reason", "The reason given", "A customer is blocked by the invoice bug"),
    Placeholder("link", "The branch in the panel", "https://panel.example.com/projects/acme/branches/main", LINK),
)
_PUSH_PLACEHOLDERS = (
    Placeholder("name", "The name of who pushed", "Huda"),
    Placeholder("project", "The project", "Acme ERP"),
    Placeholder("branch", "The branch pushed to", "feature-invoices"),
    Placeholder("commit", "The commit: short SHA and message", "3f2a91c Add the invoice report"),
    Placeholder("step", "The step that failed", "Downloading the code"),
    Placeholder(
        "reason",
        "What failed, in plain words",
        "This code repository was not found, or it is private and the panel has no access to it yet.",
    ),
    Placeholder(
        "facts",
        "Project, branch, commit and step, in a box",
        details_block(
            [
                ("Project", "Acme ERP"),
                ("Branch", "feature-invoices"),
                ("Commit", "3f2a91c Add the invoice report"),
                ("Step", "Downloading the code"),
            ]
        ),
        BLOCK,
    ),
    Placeholder(
        "details",
        "Only the lines that explain the failure (never the whole log), in a monospace box",
        lines_block(
            [
                "ERROR: Repository not found.",
                "fatal: Could not read from remote repository.",
                "fatal: clone of 'acme/payments' into submodule path 'payments' failed",
            ]
        ),
        BLOCK,
    ),
    Placeholder(
        "what_to_do",
        "What to do, for this kind of failure",
        "The panel cannot read the repository acme/payments. Give the panel access to it: the panel's app on the "
        "repository's account, or a read-only access key for it. Then retry the update from the branch page.",
    ),
    Placeholder(
        "link",
        "The branch's page in the panel",
        "https://panel.example.com/projects/acme/branches/feature-invoices/history",
        LINK,
    ),
)

_PUSH_SAMPLES_AR: dict[str, Any] = {  # the reason stays as the panel writes it: in English
    "step": "تنزيل الشيفرة",
    "facts": details_block(
        [
            ("المشروع", "Acme ERP"),
            ("الفرع", "feature-invoices"),
            ("الإيداع", "3f2a91c Add the invoice report"),
            ("الخطوة", "تنزيل الشيفرة"),
        ]
    ),
    "what_to_do": "لا تستطيع اللوحة قراءة المستودع acme/payments. امنح اللوحة صلاحية الوصول إليه: تطبيق اللوحة على حساب "
    "المستودع، أو مفتاح وصول للقراءة فقط له. ثم أعد محاولة التحديث من صفحة الفرع.",
}
_PUSH_PLACEHOLDERS_AR = tuple(
    replace(one, sample=_PUSH_SAMPLES_AR.get(one.name, one.sample)) for one in _PUSH_PLACEHOLDERS
)


_MAINTENANCE_PLACEHOLDERS = (
    Placeholder("name", "The person's name", "Sara Nassar"),
    Placeholder("what", "What is done", "Update Odoo"),
    Placeholder("reason", "Why, in Sudoo.sh's words", "A security fix in Odoo 18.0."),
    Placeholder("where", "The instances it works on, or the panel", "shop-main, shop-staging"),
    Placeholder("window", "When it runs, in the panel's time zone", "2026-11-29 02:00 (Africa/Cairo)"),
    Placeholder("duration", "How many minutes it takes, about", 30),
    Placeholder("deadline", "The latest it may start", "2026-12-05 23:00 (Africa/Cairo)"),
    Placeholder("hours", "How many hours until it starts", 24),
    Placeholder("chosen", "Who chose the time, in a sentence", "Chosen by Sara Nassar."),
    Placeholder("result", "done, failed or cancelled", "done"),
    Placeholder("detail", "What happened, in a sentence", "2 done, 1 skipped."),
    Placeholder(
        "link", "The page where the time is chosen and the work is shown", "https://panel.example.com/maintenance", LINK
    ),
)


_UPDATE_PLACEHOLDERS = (
    Placeholder("name", "The person's name", "Sara Nassar"),
    Placeholder("version", "The new version", "3.5.0"),
    Placeholder("current", "The version this panel runs", "3.4.1"),
    Placeholder("kind", "major, minor or patch, in words", "minor"),
    Placeholder("approval", "What happens next, in a sentence", "A super admin starts it from the Updates page."),
    Placeholder("link", "The Updates page", "https://panel.example.com/updates", LINK),
)


# the code is not in the subject: mail programs look for it in the text, and a locked phone shows subjects
CODE_SUBJECT = "Your Sudoo.sh verification code"


def _code_placeholders(purpose: str) -> tuple[Placeholder, ...]:
    return (
        Placeholder("name", "The account's user name", "sam"),
        Placeholder("code", f"The 6-digit code that {purpose}", "482913"),
        Placeholder("minutes", "How many minutes the code is valid", 10),
        Placeholder("code_box", "The code, large and easy to copy", code_block("482913", 10), BLOCK),
        Placeholder("time", "When it was asked for", "Tuesday 18 November 2026, 09:41 UTC"),
        Placeholder("ip", "The address it was asked from", "203.0.113.9"),
        Placeholder("device", "Browser and system, from the browser's description", "Firefox on macOS"),
        Placeholder("request", "When, from where and from which device, in a box", _SAMPLE_REQUEST, BLOCK),
    )


_ACCESS_RIGHTS = details_block(
    [("Production", "See it, its history and status"), ("Staging", "See and test in Odoo"),
     ("Development", "Everything: code, logs, shell, backups")],
    "What you can do",
)  # fmt: skip
_ACCESS_PLACEHOLDERS = (
    Placeholder("name", "The person's first name, or their user name", "Huda"),
    Placeholder("project", "The project", "Acme Retail"),
    Placeholder("role", "The project role (Viewer, Tester, Developer, Maintainer, Admin)", "Developer"),
    Placeholder("before", "The role before the change", "Tester"),
    Placeholder("by", "Who or what made the change: a person, GitHub, a team", "Sara Nassar"),
    Placeholder("rights", "What the role allows in each stage, in a box", _ACCESS_RIGHTS, BLOCK),
    Placeholder("how", "How the person signs in (GitHub, a code by e-mail, a password)", "Continue with GitHub"),
    Placeholder("link", "The project's page", "https://panel.example.com/projects/acme-retail", LINK),
)
_ACCESS_RIGHTS_AR = details_block(
    [("الإنتاج", "رؤية الفروع والحالة والسجل وعمليات البناء"), ("التجهيز", "رؤية الفروع والحالة والسجل وعمليات البناء؛ قراءة السجلات والمراقبة"),
     ("التطوير", "قراءة السجلات والمراقبة؛ إنشاء البيئات؛ عرض النسخ الاحتياطية وتنزيلها")],
    "ما يمكنك فعله",
)  # fmt: skip
_ACCESS_SAMPLES_AR = {"role": "مطوّر", "before": "مختبِر", "rights": _ACCESS_RIGHTS_AR, "how": "المتابعة بحساب GitHub"}
_ACCESS_PLACEHOLDERS_AR = tuple(
    replace(p, sample=_ACCESS_SAMPLES_AR.get(p.name, p.sample)) for p in _ACCESS_PLACEHOLDERS
)
_ELEVATION_PLACEHOLDERS = (
    Placeholder("name", "The person the e-mail is for", "Sara"),
    Placeholder("who", "The person who asked", "Karim Saleh"),
    Placeholder("project", "The project", "Acme Retail"),
    Placeholder("role", "The role asked for", "Maintainer"),
    Placeholder("stage", "The stage asked for", "production"),
    Placeholder("hours", "For how many hours", 2),
    Placeholder("reason", "Why, in the person's words", "Read the production logs of the failed import"),
    Placeholder("decision", "approved or refused (decided e-mail only)", "approved"),
    Placeholder("until", "When the access ends (decided e-mail only)", "Tuesday 18 November 2026, 11:41 UTC"),
    Placeholder("decided_by", "Who decided (decided e-mail only)", "Sara Nassar"),
    Placeholder("link", "The project's Access tab", "https://panel.example.com/projects/acme-retail/access", LINK),
)
_ELEVATION_SAMPLES_AR = {"decision": "تمت الموافقة", "role": "مشرف صيانة", "stage": "الإنتاج"}
_ELEVATION_PLACEHOLDERS_AR = (
    *(replace(p, sample=_ELEVATION_SAMPLES_AR.get(p.name, p.sample)) for p in _ELEVATION_PLACEHOLDERS),
    Placeholder("duration", "For how long, in words", "ساعتين"),
)
_REVIEW_PLACEHOLDERS = (
    Placeholder("name", "The admin the review is for", "Sara"),
    Placeholder("project", "The project", "Acme Retail"),
    Placeholder(
        "people",
        "Who has access, their role and where it comes from",
        lines_block(["Karim Saleh: Developer (GitHub: write)", "Lena Brandt: Maintainer (grant)"]),
        BLOCK,
    ),
    Placeholder("count", "How many people have access", 2),
    Placeholder("link", "The project's Access tab", "https://panel.example.com/projects/acme-retail/access", LINK),
)
_REVIEW_PLACEHOLDERS_AR = tuple(
    replace(p, sample=lines_block(["\u2066Karim Saleh\u2069: مطوّر (GitHub: write)", "\u2066Lena Brandt\u2069: مشرف صيانة (ممنوح على هذا المشروع)"], arabic=True))
    if p.name == "people" else p for p in _REVIEW_PLACEHOLDERS
)  # fmt: skip


def _access(key: str, name: str, description: str, recipients: str, kicker: str, preheader: str, subject: str,
            title: str, body: str, placeholders: tuple[Placeholder, ...], mood: str = "calm") -> Message:  # fmt: skip
    return Message(key=key, name=name, description=description, recipients=recipients, kicker=kicker,
                   preheader=preheader, subject=subject, title=title, body=body, placeholders=placeholders,
                   mood=mood)  # fmt: skip


ACCESS_MESSAGES = (
    _access(
        "access_granted",
        "Project access given",
        "Someone can now work in a project, and as what.",
        "The person given the access (ACCESS_EMAILS)",
        "{{ project }}",
        "{{ role }} in {{ project }}",
        "You can now work in {{ project }}",
        "Welcome to {{ project }}.",
        (
            "Hi {{ name }},\n\n"
            "You are in. You now work in **{{ project }}** as **{{ role }}** (by {{ by }}).\n\n"
            "{{ rights }}\n\n"
            "[Open {{ project }}]({{ link }})\n\n"
            "Sign in with: {{ how }}."
        ),
        _ACCESS_PLACEHOLDERS,
        mood="done",
    ),
    _access(
        "access_granted_ar",
        "Project access given (Arabic)",
        "The same e-mail in Arabic.",
        "The person given the access (ACCESS_EMAILS)",
        "{{ project }}",
        "{{ role }} في {{ project }}",
        "يمكنك الآن العمل في {{ project }}",
        "أهلًا بك في {{ project }}.",
        (
            "أهلًا {{ name }}،\n\n"
            "صرت معنا. تعمل الآن في **{{ project }}** بدور **{{ role }}** (بواسطة {{ by }}).\n\n"
            "{{ rights }}\n\n"
            "[افتح {{ project }}]({{ link }})\n\n"
            "تسجّل الدخول بـ: {{ how }}."
        ),
        _ACCESS_PLACEHOLDERS_AR,
        mood="done",
    ),
    _access(
        "access_changed",
        "Project role changed",
        "Someone's role in a project changed.",
        "The person whose role changed (ACCESS_EMAILS)",
        "{{ project }}",
        "{{ before }} -> {{ role }}",
        "Your role in {{ project }} is now {{ role }}",
        "You are now {{ role }} in {{ project }}.",
        (
            "Hi {{ name }},\n\n"
            "Your role in **{{ project }}** changed from {{ before }} to **{{ role }}** (by {{ by }}).\n\n"
            "{{ rights }}\n\n"
            "[Open {{ project }}]({{ link }})"
        ),
        _ACCESS_PLACEHOLDERS,
    ),
    _access(
        "access_changed_ar",
        "Project role changed (Arabic)",
        "The same e-mail in Arabic.",
        "The person whose role changed (ACCESS_EMAILS)",
        "{{ project }}",
        "{{ before }} -> {{ role }}",
        "دورك في {{ project }} أصبح {{ role }}",
        "دورك في {{ project }} الآن {{ role }}.",
        (
            "أهلًا {{ name }}،\n\n"
            "تغيّر دورك في **{{ project }}** من {{ before }} إلى **{{ role }}** (بواسطة {{ by }}).\n\n"
            "{{ rights }}\n\n"
            "[افتح {{ project }}]({{ link }})"
        ),
        _ACCESS_PLACEHOLDERS_AR,
    ),
    _access(
        "access_removed",
        "Project access removed",
        "Someone can no longer see a project.",
        "The person whose access ended (ACCESS_EMAILS)",
        "{{ project }}",
        "No more access to {{ project }}",
        "Your access to {{ project }} was removed",
        "Your access to {{ project }} has ended.",
        (
            "Hi {{ name }},\n\n"
            "You no longer have access to **{{ project }}** (by {{ by }}). Your role there was {{ before }}.\n\n"
            "> Not expected? Ask an admin of the project."
        ),
        _ACCESS_PLACEHOLDERS,
    ),
    _access(
        "access_removed_ar",
        "Project access removed (Arabic)",
        "The same e-mail in Arabic.",
        "The person whose access ended (ACCESS_EMAILS)",
        "{{ project }}",
        "لم يعد لك وصول إلى {{ project }}",
        "أُزيل وصولك إلى {{ project }}",
        "انتهى وصولك إلى {{ project }}.",
        (
            "أهلًا {{ name }}،\n\n"
            "لم يعد لك وصول إلى **{{ project }}** (بواسطة {{ by }}). كان دورك فيه {{ before }}.\n\n"
            "> لم تتوقع ذلك؟ تواصل مع أحد مديري المشروع."
        ),
        _ACCESS_PLACEHOLDERS_AR,
    ),
    _access(
        "access_request",
        "Temporary access asked",
        "Someone asks for a higher role for a few hours.",
        "The admins of the project",
        "{{ project }}",
        "{{ who }}: {{ role }} in {{ stage }} for {{ hours }} h",
        "{{ who }} asks for temporary access to {{ project }}",
        "{{ who }} asks for more access, for a while.",
        (
            "Hi {{ name }},\n\n"
            "**{{ who }}** would like the role **{{ role }}** in **{{ stage }}** of **{{ project }}** for"
            " {{ hours }} hours.\n\n"
            "**Why:** {{ reason }}\n\n"
            "[Approve or refuse]({{ link }})\n\n"
            "If you approve, it ends by itself when the time is over."
        ),
        _ELEVATION_PLACEHOLDERS,
    ),
    _access(
        "access_request_ar",
        "Temporary access asked (Arabic)",
        "The same e-mail in Arabic.",
        "The admins of the project",
        "{{ project }}",
        "{{ who }}: {{ role }} في {{ stage }} لمدة {{ duration }}",
        "{{ who }} يطلب وصولًا مؤقتًا إلى {{ project }}",
        "يطلب {{ who }} وصولًا أوسع لبعض الوقت.",
        (
            "أهلًا {{ name }}،\n\n"
            "يريد **{{ who }}** الدور **{{ role }}** في **{{ stage }}** من **{{ project }}** لمدة {{ "
            "duration }}.\n\n"
            "**السبب:** {{ reason }}\n\n"
            "[وافق أو ارفض]({{ link }})\n\n"
            "إن وافقت فهو ينتهي من تلقاء نفسه حين تنقضي المدة."
        ),
        _ELEVATION_PLACEHOLDERS_AR,
    ),
    _access(
        "access_request_decided",
        "Temporary access decided",
        "The answer to a request for temporary access.",
        "The person who asked",
        "{{ project }}",
        "{{ decision }}",
        "Your request for {{ project }} was {{ decision }}",
        "Your request was {{ decision }}.",
        (
            "Hi {{ name }},\n\n"
            "{{ decided_by }} {{ decision }} your request for the role **{{ role }}** in **{{ stage }}** "
            "of **{{ project }}**.\n\n"
            "When approved, it ends by itself on {{ until }}.\n\n"
            "[Open {{ project }}]({{ link }})"
        ),
        _ELEVATION_PLACEHOLDERS,
        mood="done",
    ),
    _access(
        "access_request_decided_ar",
        "Temporary access decided (Arabic)",
        "The same e-mail in Arabic.",
        "The person who asked",
        "{{ project }}",
        "{{ decision }}",
        "طلبك في {{ project }}: {{ decision }}",
        "وصل الرد على طلبك.",
        (
            "أهلًا {{ name }}،\n\n"
            "ردّ {{ decided_by }} على طلبك للدور **{{ role }}** في **{{ stage }}** من **{{ project }}**: "
            "{{ decision }}.\n\n"
            "إن وُوفق عليه فهو ينتهي من تلقاء نفسه في {{ until }}.\n\n"
            "[افتح {{ project }}]({{ link }})"
        ),
        _ELEVATION_PLACEHOLDERS_AR,
        mood="done",
    ),
    _access(
        "access_review",
        "Access review",
        "Who has access to a project, sent to its admins every ACCESS_REVIEW_DAYS.",
        "The admins of the project (ACCESS_REVIEW)",
        "{{ project }}",
        "{{ count }} people have access",
        "Access review: {{ project }}",
        "Who still needs {{ project }}?",
        (
            "Hi {{ name }},\n\n"
            "These people can work in **{{ project }}** today ({{ count }}):\n\n"
            "{{ people }}\n\n"
            "Remove anyone who no longer needs it.\n\n"
            "[Review the access]({{ link }})"
        ),
        _REVIEW_PLACEHOLDERS,
    ),
    _access(
        "access_review_ar",
        "Access review (Arabic)",
        "The same e-mail in Arabic.",
        "The admins of the project (ACCESS_REVIEW)",
        "{{ project }}",
        "{{ count }} لهم وصول",
        "مراجعة الوصول: {{ project }}",
        "من ما زال يحتاج إلى {{ project }}؟",
        (
            "أهلًا {{ name }}،\n\n"
            "يستطيع هؤلاء العمل في **{{ project }}** اليوم ({{ count }}):\n\n"
            "{{ people }}\n\n"
            "أزل من لم يعد بحاجة إليه.\n\n"
            "[راجع الوصول]({{ link }})"
        ),
        _REVIEW_PLACEHOLDERS_AR,
    ),
)


MESSAGES: dict[str, Message] = {
    message.key: message
    for message in (
        Message(
            key="sign_in_code",
            name="Sign-in code",
            description="The code that finishes signing in, for accounts that use e-mail codes.",
            recipients="The person signing in",
            kicker="Sign in",
            preheader="Works once, for {{ minutes }} minutes",
            subject=CODE_SUBJECT,
            title="Come on in.",
            body=(
                "Hi {{ name }},\n\n"
                "Type this code on the page you left open to finish signing in.\n\n"
                "{{ code_box }}\n\n"
                "[Open Sudoo.sh]({{ panel_link }})\n\n"
                "{{ request }}\n\n"
                "> **Not you?** Then someone knows your password. Do not share this code, and change your "
                "password in Sudoo.sh."
            ),
            placeholders=_code_placeholders("finishes signing in"),
            required=("code", "code_box"),
        ),
        Message(
            key="email_sign_in_code",
            name="Sign-in code (no password)",
            description="The code that signs in without a password, for accounts that sign in with an e-mail code.",
            recipients="The person signing in",
            kicker="Sign in",
            preheader="Works once, for {{ minutes }} minutes",
            subject=CODE_SUBJECT,
            title="Come on in.",
            body=(
                "Hi {{ name }},\n\n"
                "Type this code on the page you left open and you are signed in. You do not need a password.\n\n"
                "{{ code_box }}\n\n"
                "[Open Sudoo.sh]({{ panel_link }})\n\n"
                "{{ request }}\n\n"
                "> **Not you?** You can leave this e-mail. Nobody gets in without the code, so keep it to "
                "yourself."
            ),
            placeholders=_code_placeholders("signs in"),
            required=("code", "code_box"),
        ),
        Message(
            key="step_up_code",
            name="Confirm it's you (code)",
            description="The code asked for before a sensitive change, such as seeing an instance password.",
            recipients="The account holder, at the address of their e-mail factor",
            kicker="Confirm it's you",
            preheader="Works once, for {{ minutes }} minutes",
            subject=CODE_SUBJECT,
            title="Just checking it's you.",
            body=(
                "Hi {{ name }},\n\n"
                "Sudoo.sh asks for this code before a sensitive change, or before it shows an instance "
                "password. It does not sign anyone in.\n\n"
                "{{ code_box }}\n\n"
                "{{ request }}\n\n"
                "> **Did not ask for this?** Someone may know your password. Do not share this code, and "
                "change your password in Sudoo.sh."
            ),
            placeholders=_code_placeholders("confirms it is you"),
            required=("code", "code_box"),
        ),
        Message(
            key="email_confirmation",
            name="E-mail address confirmation",
            description="The code that confirms an address when someone sets up e-mail codes.",
            recipients="The address being set up",
            kicker="Confirm your address",
            preheader="Works once, for {{ minutes }} minutes",
            subject=CODE_SUBJECT,
            title="Is this address yours?",
            body=(
                "Hi {{ name }},\n\n"
                "Type this code in Sudoo.sh, and your sign-in codes will come to this address.\n\n"
                "{{ code_box }}\n\n"
                "[Open Sudoo.sh]({{ panel_link }})\n\n"
                "{{ request }}\n\n"
                "> **Did not ask for this?** Then someone is signed in to your account. Change your password "
                "in Sudoo.sh."
            ),
            placeholders=_code_placeholders("confirms the address"),
            required=("code", "code_box"),
        ),
        Message(
            key="sign_in_notice",
            name="New sign-in",
            description="Sent when an account signs in from a device it has not used before (or at every sign-in when SIGN_IN_EMAIL_WHEN says so), so people notice one that was not theirs.",
            recipients="The account that signed in (Sign-in e-mail settings, and each person's own choice)",
            kicker="Security",
            preheader="{{ device }} from {{ ip }}, {{ time }}",
            subject="New sign-in to your Sudoo.sh account",
            title="A new sign-in to your account.",
            body=(
                "Hi {{ name }},\n\n"
                "Your account just signed in to Sudoo.sh.\n\n"
                "{{ reason }}\n\n"
                "{{ sign_in }}\n\n"
                "If this was you, there is nothing to do.\n\n"
                "> **Not you?** Change your password now: it signs out every other session. You can also sign"
                " out everywhere from your account page.\n\n"
                "[Open your account]({{ account_link }})\n\n"
                "{{ opt_out }}"
            ),
            placeholders=(
                Placeholder("name", "The account's user name", "sam"),
                Placeholder(
                    "reason",
                    "Why this e-mail was sent, when it is only for a device not seen before (empty otherwise)",
                    "This was a sign-in from a device we have not seen before.",
                ),
                Placeholder("time", "When it signed in", "Tuesday 18 November 2026, 09:41 UTC"),
                Placeholder("ip", "The address it signed in from", "203.0.113.9"),
                Placeholder("device", "Browser and system, from the browser's description", "Firefox on macOS"),
                Placeholder(
                    "method",
                    "How: password, authenticator app, e-mail code or recovery code",
                    "Password and authenticator app",
                ),
                Placeholder(
                    "sign_in",
                    "When, from where, which device and how, in a box",
                    details_block(
                        [
                            ("When", "Tuesday 18 November 2026, 09:41 UTC"),
                            ("From", "203.0.113.9"),
                            ("Device", "Firefox on macOS"),
                            ("How", "Password and authenticator app"),
                        ]
                    ),
                    BLOCK,
                ),
                Placeholder(
                    "account_link",
                    "The account page, to change the password or sign out everywhere",
                    "https://panel.example.com/account",
                    LINK,
                ),
                Placeholder(
                    "opt_out",
                    "How to turn these e-mails off; empty when people may not",
                    "You receive this e-mail at each sign-in. You can turn it off on your account page.",
                ),
            ),
        ),
        Message(
            key="invitation",
            name="Invitation",
            description="Invites a new person: they open the link, choose their password and sign in.",
            recipients="The person invited (Accounts, Invite)",
            kicker="Invitation",
            preheader="Choose your password and you are in",
            subject="{{ inviter }} invited you to Sudoo.sh",
            title="{{ inviter }} would like you on the team.",
            body=(
                "Hi {{ name }},\n\n"
                "{{ inviter }} invites you to their Sudoo.sh panel. It is where your team's Odoo instances "
                "are built, tested and released. Choose your password and you are in.\n\n"
                "[Accept the invitation]({{ link }})\n\n"
                "The link works once. If it has expired, ask {{ inviter }} for a new one.\n\n"
                "> Not expecting this? You can leave this e-mail. Nothing happens unless the link is opened."
            ),
            hero="invitation.gif",
            facts=(
                ("Invited by", "{{ inviter }}"),
                ("Your role", "{{ role }}"),
                ("Panel", "{{ panel_host }}"),
                ("Link works until", "{{ expires }}"),
            ),
            placeholders=(
                Placeholder("name", "The person's first name, or their e-mail address", "Huda"),
                Placeholder("inviter", "Who sent the invitation", "Sara Nassar"),
                Placeholder("role", "The role the person will have", "Developer"),
                Placeholder("expires", "When the link stops working", "Friday 21 November 2026, 09:41 UTC"),
                Placeholder("hours", "How many hours the link works", 72),
                Placeholder(
                    "link",
                    "The link that accepts the invitation (works once)",
                    "https://panel.example.com/invite#sample-link",
                    LINK,
                ),
            ),
            required=("link",),
        ),
        Message(
            key="access_request_confirm",
            name="Access request: confirm your address",
            description="Sent to a person who asks for an account from the sign-in page: the link confirms the address.",
            recipients="The person who asked (the Request access page)",
            kicker="Access request",
            preheader="Confirm your address and your request goes to an administrator",
            subject="Confirm your request for a Sudoo.sh account",
            title="One step left: confirm your address.",
            body=(
                "Hi {{ name }},\n\n"
                "Someone asked for an account on this Sudoo.sh panel with this address. If it was you, "
                "confirm it here. An administrator then decides.\n\n"
                "[Confirm my address]({{ link }})\n\n"
                "The link works once, until {{ expires }}.\n\n"
                "> **Not you?** You can leave this e-mail. Nothing happens unless you press the button."
            ),
            placeholders=(
                Placeholder("name", "The person's first name, or their e-mail address", "Huda"),
                Placeholder("expires", "When the link stops working", "Friday 21 November 2026, 09:41 UTC"),
                Placeholder(
                    "link",
                    "The link that confirms the address (works once)",
                    "https://panel.example.com/request-access#sample-link",
                    LINK,
                ),
            ),
            required=("link",),
        ),
        Message(
            key="access_request_admin",
            name="Access request: waiting for approval",
            description="Tells administrators that a person confirmed an access request and waits for a decision.",
            recipients="Administrators with an e-mail address (Accounts, Pending approval)",
            kicker="Access request",
            preheader="They confirmed their address and wait for your answer",
            subject="{{ requester }} asked for a Sudoo.sh account",
            title="Someone would like to join.",
            body=(
                "{{ requester }} confirmed their address and asks for an account.\n\n"
                "[Review the request]({{ link }})\n\n"
                "If you approve, they get an invitation with the role you choose. If you reject, your reason "
                "stays in the list."
            ),
            placeholders=(
                Placeholder("requester", "The person's name and address", "Huda Saleh (huda@example.com)"),
                Placeholder("link", "The Accounts page, Pending approval", "https://panel.example.com/accounts", LINK),
            ),
            required=("link",),
        ),
        Message(
            key="sub_address_flagged",
            name="Sub-address flagged",
            description="Tells super admins that an account was made with (or changed to) a sub-addressed e-mail "
            "address while SUB_ADDRESS_POLICY is flag.",
            recipients="Super admins with an e-mail address",
            kicker="Accounts",
            preheader="{{ account }} shares an inbox with {{ base }}",
            subject="Sub-address flagged: {{ account }}",
            title="Two addresses, one inbox.",
            body=(
                "{{ account }} uses a sub-addressed e-mail address. Its mail arrives in the same inbox as "
                "**{{ base }}**.\n\n"
                "The account works as usual. You find it on the Accounts page, under Sub-addresses.\n\n"
                "[Review the accounts]({{ link }})"
            ),
            placeholders=(
                Placeholder("account", "The account's name and address", "Huda Saleh (huda+test@example.com)"),
                Placeholder("base", "The address whose inbox it shares", "huda@example.com"),
                Placeholder("link", "The Accounts page", "https://panel.example.com/accounts", LINK),
            ),
            required=("link",),
        ),
        Message(
            key="alert",
            name="Alert",
            description="One alert as it happens: a failed job, an instance down, a full disk... and when it is over.",
            recipients="Alert recipients (Settings, Alerts)",
            kicker="{{ kind }}",
            preheader="{{ alert_text }}",
            subject="Sudoo.sh {{ kind }}: {{ alert_title }}",
            title="{{ alert_title }}",
            body=(
                "{{ alert_text }}\n\n"
                "{{ hint }}\n\n"
                "{{ details }}\n\n"
                "Seen {{ repeats }} times.\n\n"
                "[Open Sudoo.sh]({{ link }})\n\n"
                "> You receive this because alerts are sent to you (Settings, Alerts)."
            ),
            placeholders=(
                Placeholder("kind", "Alert, Resolved or Notice", "Alert"),
                Placeholder("alert_title", "What happened, in a few words", "Instance shop-main is down"),
                Placeholder(
                    "alert_text", "What happened, in a sentence", "Instance shop-main did not answer for 5 minutes."
                ),
                Placeholder("hint", "What to do about it, when the panel knows", "Restart it from its page."),
                Placeholder(
                    "details",
                    "Technical details, in a monospace box",
                    lines_block(["Last answer: 09:36 UTC", "Instance: shop-main"]),
                    BLOCK,
                ),
                Placeholder("repeats", "How many times it was seen; empty when once", "3"),
                Placeholder("link", "The page about it", "https://panel.example.com/i/shop-main", LINK),
            ),
            mood="trouble",
        ),
        Message(
            key="alert_digest",
            name="Daily summary of alerts",
            description="With one e-mail a day (Settings, Alerts), every alert not e-mailed one by one.",
            recipients="Alert recipients (Settings, Alerts)",
            kicker="Daily summary",
            preheader="What needed attention since the last summary",
            subject="Sudoo.sh: {{ count }} in the last day",
            title="{{ count }} since the last summary.",
            body=(
                "Here is what needed attention, all in one e-mail.\n\n" "{{ alerts }}\n\n" "[Open Sudoo.sh]({{ link }})"
            ),
            placeholders=(
                Placeholder("count", 'How many alerts, as words: "3 alerts"', "2 alerts"),
                Placeholder(
                    "alerts", "The alerts, each with its title, link and text", alerts_block(_SAMPLE_ALERTS), BLOCK
                ),
                Placeholder("link", "The panel", "https://panel.example.com", LINK),
            ),
            required=("alerts",),
        ),
        Message(
            key="certificate_failed",
            name="Certificate not issued",
            description="A custom domain's certificate could not be issued or renewed (an alert).",
            recipients="Alert recipients (Settings, Alerts)",
            kicker="Custom domains",
            preheader="{{ reason }}",
            subject="Sudoo.sh alert: no certificate for {{ domain }}",
            title="{{ domain }} did not get its certificate.",
            body=(
                "The certificate of **{{ domain }}** (instance {{ instance }}) could not be issued or "
                "renewed:\n\n"
                "{{ reason }}\n\n"
                "The panel tries again by itself and waits longer each time. To help it along, check the "
                "domain's DNS record and that ports 80 and 443 of the server are open. Then choose Check now "
                "on the instance's Domains tab.\n\n"
                "[Open the domains]({{ link }})\n\n"
                "> You receive this because alerts are sent to you (Settings, Alerts)."
            ),
            placeholders=(
                Placeholder("domain", "The custom domain", "erp.client.com"),
                Placeholder("instance", "The instance it belongs to", "shop-main"),
                Placeholder(
                    "reason",
                    "Why, in a sentence",
                    "The ACME authority could not reach erp.client.com over http: connection refused.",
                ),
                Placeholder(
                    "link", "The instance's Domains tab", "https://panel.example.com/i/shop-main/domains", LINK
                ),
            ),
            required=("domain",),
            mood="trouble",
        ),
        Message(
            key="certificate_expiring",
            name="Certificate expires soon",
            description="A custom domain's certificate expires soon and could not be renewed yet (an alert).",
            recipients="Alert recipients (Settings, Alerts)",
            kicker="Custom domains",
            preheader="It expires on {{ expires }}",
            subject="Sudoo.sh alert: the certificate of {{ domain }} expires on {{ expires }}",
            title="The certificate of {{ domain }} runs out soon.",
            body=(
                "The certificate of **{{ domain }}** (instance {{ instance }}) expires on **{{ expires }}** "
                "and was not renewed yet:\n\n"
                "{{ reason }}\n\n"
                "After that day browsers warn visitors and refuse to open the instance through this domain. "
                "The panel keeps trying. Fix what the reason says, then choose Check now on the instance's "
                "Domains tab.\n\n"
                "[Open the domains]({{ link }})\n\n"
                "> You receive this because alerts are sent to you (Settings, Alerts)."
            ),
            placeholders=(
                Placeholder("domain", "The custom domain", "erp.client.com"),
                Placeholder("instance", "The instance it belongs to", "shop-main"),
                Placeholder("expires", "The day the certificate expires", "02 December 2026"),
                Placeholder(
                    "reason", "Why it was not renewed", "It was not renewed yet: erp.client.com has no DNS record yet."
                ),
                Placeholder(
                    "link", "The instance's Domains tab", "https://panel.example.com/i/shop-main/domains", LINK
                ),
            ),
            required=("domain",),
            mood="trouble",
        ),
        Message(
            key="offsite_failed",
            name="Off-site copy failed",
            description="A backup could not be copied off-site, or an off-site copy failed its check (an alert).",
            recipients="Alert recipients (Settings, Alerts)",
            kicker="Off-site copies",
            preheader="{{ reason }}",
            subject="Sudoo.sh alert: off-site copy of {{ instance }} failed",
            title="An off-site copy of {{ instance }} failed.",
            body=(
                "Your backup on the server is fine. Its copy off-site is not: **{{ instance }}** ({{ copy "
                "}}).\n\n"
                "{{ reason }}\n\n"
                "If the storage refused the copy, check the off-site settings and choose Test connection "
                "(Settings, Backups).\n\n"
                "If a copy failed its check, it was changed or removed in the bucket ({{ storage }}). Do not "
                "restore it, and look at who can write to the bucket.\n\n"
                "[Open the backups]({{ link }})\n\n"
                "> You receive this because alerts are sent to you (Settings, Alerts)."
            ),
            placeholders=(
                Placeholder("instance", "The instance the backup is of", "shop-main"),
                Placeholder("copy", "The copy, as the Backups page names it", "shop-main__20261118-000000__daily"),
                Placeholder(
                    "reason",
                    "What went wrong, in a sentence",
                    "The storage refused PUT shop-main/20261118-000000__daily/manifest.json: the access key may not "
                    "do this in this bucket (AccessDenied).",
                ),
                Placeholder("storage", "The bucket and folder of the copies", "acme-backups/sudoo"),
                Placeholder("link", "The Backups page", "https://panel.example.com/backups?view=offsite", LINK),
            ),
            required=("instance",),
            mood="trouble",
        ),
        Message(
            key="offsite_missing",
            name="No recent off-site copy",
            description="A production instance has had no successful off-site copy for too long (an alert).",
            recipients="Alert recipients (Settings, Alerts)",
            kicker="Off-site copies",
            preheader="Last copy: {{ last_copy }}",
            subject="Sudoo.sh alert: no off-site copy of {{ instance }} for {{ hours }} hours",
            title="{{ instance }} has no recent copy off-site.",
            body=(
                "The production instance **{{ instance }}** has had no successful off-site copy for {{ hours "
                "}} hours. The last one: {{ last_copy }}.\n\n"
                "If the server were lost now, its newest backups would be lost with it. Check that the daily "
                "backup works and that the storage accepts copies (Settings, Backups, Test connection).\n\n"
                "[Open the backups]({{ link }})\n\n"
                "> You receive this because alerts are sent to you (Settings, Alerts)."
            ),
            placeholders=(
                Placeholder("instance", "The production instance", "shop-main"),
                Placeholder("hours", "Hours without a copy that start the alert", "26"),
                Placeholder("last_copy", "When the last successful copy was made, or never", "2026-11-16 00:04"),
                Placeholder("link", "The Backups page", "https://panel.example.com/backups?view=offsite", LINK),
            ),
            required=("instance",),
            mood="trouble",
        ),
        Message(
            key="plugin_notice",
            name="Plugin notice",
            description="A plugin's licence ends soon or ended, or a plugin was switched off.",
            recipients="Every super admin with an e-mail address",
            kicker="Plugins",
            preheader="{{ notice_text }}",
            subject="{{ notice_title }}",
            title="{{ notice_title }}",
            body=("{{ notice_text }}\n\n" "[Open Plugins]({{ plugins_link }})"),
            placeholders=(
                Placeholder("notice_title", "What it is about, in a few words", "Backup to S3 ends soon"),
                Placeholder(
                    "notice_text",
                    "What happens and what to do",
                    "The licence of Backup to S3 ends on 25 "
                    "November 2026. Renew it on app.sudoo.sh to keep it working.",
                ),
                Placeholder("plugins_link", "The Plugins page", "https://panel.example.com/plugins", LINK),
            ),
            required=("notice_text",),
        ),
        Message(
            key="push_failed",
            name="Deployment of a push failed",
            description="A build triggered by a push failed (an automatic update, a rebuild on push): sent to the "
            "person who pushed, once per branch and commit (each project can turn it off).",
            recipients="The person who pushed (GitHub's push, or the commit's author); never a noreply address",
            kicker="{{ project }}",
            preheader="{{ reason }}",
            subject="Your push to {{ branch }} in {{ project }} could not be deployed",
            title="Your push was not deployed.",
            body=(
                "Hi {{ name }},\n\n"
                "Your push to **{{ branch }}** in **{{ project }}** could not be deployed. Here is why:\n\n"
                "{{ reason }}\n\n"
                "{{ details }}\n\n"
                "**What helps:** {{ what_to_do }}\n\n"
                "{{ facts }}\n\n"
                "[Open the branch]({{ link }})\n\n"
                "> You receive this because you pushed this commit. The project's managers can turn these "
                "e-mails off."
            ),
            placeholders=_PUSH_PLACEHOLDERS,
            required=("reason",),
            mood="trouble",
        ),
        Message(
            key="push_failed_ar",
            name="Deployment of a push failed (Arabic)",
            description="The same e-mail in Arabic, for people whose panel account (or the panel) uses Arabic.",
            recipients="The person who pushed (GitHub's push, or the commit's author); never a noreply address",
            kicker="{{ project }}",
            preheader="{{ reason }}",
            subject="تعذّر نشر دفعك إلى {{ branch }} في {{ project }}",
            title="لم يُنشر ما دفعته.",
            body=(
                "أهلًا {{ name }}،\n\n"
                "تعذّر نشر دفعك إلى **{{ branch }}** في **{{ project }}**. إليك السبب:\n\n"
                "{{ reason }}\n\n"
                "{{ details }}\n\n"
                "**ما الذي يفيد:** {{ what_to_do }}\n\n"
                "{{ facts }}\n\n"
                "[افتح الفرع]({{ link }})\n\n"
                "> تصلك هذه الرسالة لأنك دفعت هذا الإيداع. يستطيع مديرو المشروع إيقاف هذه الرسائل."
            ),
            placeholders=_PUSH_PLACEHOLDERS_AR,
            required=("reason",),
            mood="trouble",
        ),
        Message(
            key="deploy_result",
            name="Scheduled update result",
            description='A scheduled update ("Apply at") ended: sent to the person who scheduled it and the '
            "project's admins.",
            recipients="Who scheduled the update, and the project's admins",
            kicker="{{ project }}",
            preheader="The scheduled update of {{ instance }} {{ result }}",
            subject="Scheduled update of {{ branch }} in {{ project }}: {{ result }}",
            title="The scheduled update {{ result }}.",
            body=(
                "Hi {{ name }},\n\n"
                "The update of **{{ branch }}** ({{ instance }}) in **{{ project }}**, scheduled by {{ by }},"
                " **{{ result }}**.\n\n"
                "A backup was taken first. When an update or its tests fail, the instance is put back as it "
                "was.\n\n"
                "[Open the branch]({{ link }})"
            ),
            placeholders=_DEPLOY_RESULT_PLACEHOLDERS,
            required=("result",),
            mood="done",
        ),
        Message(
            key="deploy_result_ar",
            name="Scheduled update result (Arabic)",
            description="The same e-mail in Arabic, for people whose panel account (or the panel) uses Arabic.",
            recipients="Who scheduled the update, and the project's admins",
            kicker="{{ project }}",
            preheader="نتيجة التحديث المجدول لـ {{ instance }}: {{ result }}",
            subject="التحديث المجدول لـ {{ branch }} في {{ project }}: {{ result }}",
            title="التحديث المجدول: {{ result }}",
            body=(
                "أهلًا {{ name }}،\n\n"
                "انتهى تحديث **{{ branch }}** ({{ instance }}) في **{{ project }}**، الذي جدوله {{ by }}. "
                "النتيجة: **{{ result }}**.\n\n"
                "أُخذت نسخة احتياطية أولًا. وإن فشل التحديث أو اختباراته يعود المثيل كما كان.\n\n"
                "[افتح الفرع]({{ link }})"
            ),
            placeholders=_DEPLOY_RESULT_PLACEHOLDERS,
            required=("result",),
            mood="done",
        ),
        Message(
            key="deploy_forced",
            name="Update forced outside the deploy window",
            description="Someone applied (or scheduled) an update while the branch's deploy window was closed: sent "
            "to the project's admins.",
            recipients="The project's admins",
            kicker="{{ project }}",
            preheader="{{ by }}: {{ reason }}",
            subject="{{ by }} forced an update of {{ branch }} in {{ project }}",
            title="An update did not wait for its window.",
            body=(
                "Hi {{ name }},\n\n"
                "**{{ by }}** applied an update of **{{ branch }}** in **{{ project }}** while its deploy "
                "window was closed.\n\n"
                "**Their reason:** {{ reason }}\n\n"
                "[Open the branch]({{ link }})"
            ),
            placeholders=_DEPLOY_FORCED_PLACEHOLDERS,
            required=("by",),
            mood="trouble",
        ),
        Message(
            key="deploy_forced_ar",
            name="Update forced outside the deploy window (Arabic)",
            description="The same e-mail in Arabic, for people whose panel account (or the panel) uses Arabic.",
            recipients="The project's admins",
            kicker="{{ project }}",
            preheader="{{ by }}: {{ reason }}",
            subject="فرض {{ by }} تحديث {{ branch }} في {{ project }}",
            title="تحديث لم ينتظر نافذته.",
            body=(
                "أهلًا {{ name }}،\n\n"
                "طبّق **{{ by }}** تحديثًا على **{{ branch }}** في **{{ project }}** بينما كانت نافذة النشر "
                "مغلقة.\n\n"
                "**السبب المذكور:** {{ reason }}\n\n"
                "[افتح الفرع]({{ link }})"
            ),
            placeholders=_DEPLOY_FORCED_PLACEHOLDERS,
            required=("by",),
            mood="trouble",
        ),
        Message(
            key="client_access_request",
            name="Access request (client portal)",
            description="Someone of your team asks a client to open a project or branch the client closed: sent to "
            "each client of the project, who answers in the client portal.",
            recipients="The clients of the project (client portal)",
            kicker="{{ project }}",
            preheader="{{ person }} asks to open {{ where }} for {{ hours }} hours",
            subject="{{ person }} asks for access to {{ where }} ({{ project }})",
            title="{{ person }} would like to come in.",
            body=(
                "Hi {{ name }},\n\n"
                "You closed **{{ where }}** in **{{ project }}**. **{{ person }}** asks you to open it for "
                "**{{ hours }} hours**.\n\n"
                "**Why:** {{ reason }}\n\n"
                "Approve it in the client portal, for these people and this time or less, or refuse it. "
                "Nothing opens until you answer.\n\n"
                "[Answer the request]({{ link }})"
            ),
            placeholders=_REQUEST_PLACEHOLDERS,
            required=("link",),
        ),
        Message(
            key="client_access_request_ar",
            name="Access request (client portal, Arabic)",
            description="The same e-mail in Arabic, for clients whose account (or the panel) uses Arabic.",
            recipients="The clients of the project (client portal)",
            kicker="{{ project }}",
            preheader="يطلب {{ person }} فتح {{ where }} لمدة {{ hours }} ساعات",
            subject="يطلب {{ person }} الوصول إلى {{ where }} ({{ project }})",
            title="يطلب {{ person }} الدخول.",
            body=(
                "أهلًا {{ name }}،\n\n"
                "أغلقت **{{ where }}** في **{{ project }}**، ويطلب منك **{{ person }}** فتحه لمدة **{{ hours "
                "}} ساعات**.\n\n"
                "**السبب:** {{ reason }}\n\n"
                "وافق في بوابة العملاء، لهؤلاء الأشخاص ولهذه المدة أو أقل، أو ارفض. لا يُفتح شيء حتى تجيب.\n\n"
                "[أجب عن الطلب]({{ link }})"
            ),
            placeholders=_REQUEST_PLACEHOLDERS,
            required=("link",),
        ),
        Message(
            key="client_emergency_access",
            name="Emergency access (client portal)",
            description="A super admin forced access to a project or branch a client closed (emergency access, "
            "which the client allows): sent at once to each client of the project.",
            recipients="The clients of the project (client portal)",
            kicker="{{ project }}",
            preheader="{{ person }} opened {{ where }} for {{ minutes }} minutes",
            subject="Emergency access to {{ where }} ({{ project }})",
            title="{{ person }} used emergency access.",
            body=(
                "Hi {{ name }},\n\n"
                "You closed **{{ where }}** in **{{ project }}**. **{{ person }}** just opened it with "
                "emergency access. It lasts **{{ minutes }} minutes**, then it closes again by itself.\n\n"
                "**Why:** {{ reason }}\n\n"
                "Everything they do is in your activity log. In the client portal you can end this access "
                "now, and turn emergency access off for this project.\n\n"
                "[Open the project]({{ link }})"
            ),
            placeholders=_EMERGENCY_PLACEHOLDERS,
            required=("reason",),
            mood="trouble",
        ),
        Message(
            key="client_emergency_access_ar",
            name="Emergency access (client portal, Arabic)",
            description="The same e-mail in Arabic, for clients whose account (or the panel) uses Arabic.",
            recipients="The clients of the project (client portal)",
            kicker="{{ project }}",
            preheader="فتح {{ person }} {{ where }} لمدة {{ minutes }} دقيقة",
            subject="وصول طارئ إلى {{ where }} ({{ project }})",
            title="استخدم {{ person }} الوصول الطارئ.",
            body=(
                "أهلًا {{ name }}،\n\n"
                "أغلقت **{{ where }}** في **{{ project }}**، وفتحه **{{ person }}** للتو بالوصول الطارئ. "
                "يستمر **{{ minutes }} دقيقة**، ثم يُغلق من تلقاء نفسه.\n\n"
                "**السبب:** {{ reason }}\n\n"
                "كل ما يفعلونه مسجّل في سجل نشاطك. ومن بوابة العملاء يمكنك إنهاء هذا الوصول الآن، وإيقاف "
                "الوصول الطارئ لهذا المشروع.\n\n"
                "[افتح المشروع]({{ link }})"
            ),
            placeholders=_EMERGENCY_PLACEHOLDERS,
            required=("reason",),
            mood="trouble",
        ),
        Message(
            key="client_action_confirm",
            name="Confirm a change (client portal)",
            description="A client asked for a major change in the portal (opening or closing, a lock, emergency access, "
            "an approval, the people it lets in): it waits until the client confirms it with this link or code.",
            recipients="The client who asked (client portal)",
            kicker="{{ project }}",
            preheader="Confirm: {{ action }}",
            subject="Confirm in {{ project }}: {{ action }}",
            title="Is this change yours?",
            body=(
                "Hi {{ name }},\n\n"
                "You asked for this in **{{ project }}**:\n\n"
                "**{{ action }}**\n\n"
                "It happens only once you confirm it, in the browser where you asked, within {{ minutes }} "
                "minutes. Open the link, or type the code in the portal.\n\n"
                "[Confirm the change]({{ link }})\n\n"
                "{{ code_box }}\n\n"
                "> **Did not ask for this?** Do nothing. Nothing changes, and the link stops working by "
                "itself."
            ),
            placeholders=_CONFIRM_PLACEHOLDERS,
            required=("code", "code_box"),
        ),
        Message(
            key="client_action_confirm_ar",
            name="Confirm a change (client portal, Arabic)",
            description="The same e-mail in Arabic, for clients whose account (or the panel) uses Arabic.",
            recipients="The client who asked (client portal)",
            kicker="{{ project }}",
            preheader="أكّد: {{ action }}",
            subject="أكّد في {{ project }}: {{ action }}",
            title="هل هذا التغيير منك؟",
            body=(
                "أهلًا {{ name }}،\n\n"
                "طلبت هذا في **{{ project }}**:\n\n"
                "**{{ action }}**\n\n"
                "لا يحدث إلا بعد أن تؤكّده، في المتصفح الذي طلبته منه، خلال {{ minutes }} دقيقة. افتح الرابط،"
                " أو اكتب الرمز في البوابة.\n\n"
                "[أكّد التغيير]({{ link }})\n\n"
                "{{ code_box }}\n\n"
                "> **لم تطلب هذا؟** لا تفعل شيئًا. لن يتغيّر شيء، ويتوقف الرابط عن العمل من تلقاء نفسه."
            ),
            placeholders=_CONFIRM_PLACEHOLDERS_AR,
            required=("code", "code_box"),
        ),
        Message(
            key="panel_update_available",
            name="Panel update available",
            description="A newer release of the panel exists. Sent once per version, only while UPDATE_RELEASE_SOURCE is on. Nothing is installed by this e-mail.",
            recipients="Super admins",
            kicker="Updates",
            preheader="Version {{ version }} is available",
            subject="Panel update available: {{ version }}",
            title="Version {{ version }} is here.",
            body=(
                "Hi {{ name }},\n\n"
                "A new version of the panel is ready for you: **{{ version }}**, a {{ kind }} update. Yours "
                "runs **{{ current }}**.\n\n"
                "{{ approval }}\n\n"
                "[Open the Updates page]({{ link }})"
            ),
            placeholders=_UPDATE_PLACEHOLDERS,
        ),
        Message(
            key="panel_update_available_ar",
            name="Panel update available (Arabic)",
            description="The same e-mail in Arabic, for people whose account (or the panel) uses Arabic.",
            recipients="Super admins",
            kicker="التحديثات",
            preheader="الإصدار {{ version }} متاح",
            subject="تحديث متاح للوحة: {{ version }}",
            title="وصل الإصدار {{ version }}.",
            body=(
                "أهلًا {{ name }}،\n\n"
                "إصدار جديد من اللوحة جاهز لك: **{{ version }}**، وهو تحديث {{ kind }}. تعمل لوحتك الآن "
                "بالإصدار **{{ current }}**.\n\n"
                "{{ approval }}\n\n"
                "[افتح صفحة التحديثات]({{ link }})"
            ),
            placeholders=_UPDATE_PLACEHOLDERS,
        ),
        Message(
            key="maintenance_planned",
            name="Maintenance planned",
            description="Sudoo.sh planned maintenance on this panel (an update, a newer Odoo, a restart): choose when it runs before the deadline, or the default window applies.",
            recipients="Super admins and admins; clients of the affected projects (MAINTENANCE_REMIND_CLIENTS)",
            kicker="Maintenance",
            preheader="{{ what }}, by {{ deadline }}",
            subject="Planned maintenance: {{ what }}",
            title="Maintenance is planned. When suits you?",
            body=(
                "Hi {{ name }},\n\n"
                "Sudoo.sh planned some maintenance: **{{ what }}**.\n\n"
                "**Why:** {{ reason }}\n\n"
                "It works on {{ where }}, takes about {{ duration }} minutes and starts by {{ deadline }} at "
                "the latest.\n\n"
                "Choose when it runs, tonight or at the weekend for example. If nobody chooses, the panel "
                "picks its default maintenance window.\n\n"
                "[Choose a time]({{ link }})"
            ),
            placeholders=_MAINTENANCE_PLACEHOLDERS,
        ),
        Message(
            key="maintenance_planned_ar",
            name="Maintenance planned (Arabic)",
            description="The same e-mail in Arabic, for people whose account (or the panel) uses Arabic.",
            recipients="Super admins and admins; clients of the affected projects (MAINTENANCE_REMIND_CLIENTS)",
            kicker="الصيانة",
            preheader="{{ what }}، قبل {{ deadline }}",
            subject="صيانة مخطّطة: {{ what }}",
            title="صيانة مخطّطة. متى تناسبك؟",
            body=(
                "أهلًا {{ name }}،\n\n"
                "خطّطت Sudoo.sh لصيانة: **{{ what }}**.\n\n"
                "**السبب:** {{ reason }}\n\n"
                "تشمل {{ where }}، وتستغرق نحو {{ duration }} دقيقة، وتبدأ في موعد أقصاه {{ deadline }}.\n\n"
                "اختر موعدها، الليلة مثلًا أو في عطلة نهاية الأسبوع. إن لم يختر أحد، تختار اللوحة نافذة "
                "الصيانة الافتراضية.\n\n"
                "[اختر موعدًا]({{ link }})"
            ),
            placeholders=_MAINTENANCE_PLACEHOLDERS,
        ),
        Message(
            key="maintenance_reminder",
            name="Maintenance reminder",
            description="Planned maintenance starts soon (MAINTENANCE_REMINDER_HOURS), or the panel chose the default window because nobody chose a time.",
            recipients="Super admins and admins; clients of the affected projects (MAINTENANCE_REMIND_CLIENTS)",
            kicker="Maintenance",
            preheader="{{ what }} at {{ window }}",
            subject="Maintenance at {{ window }}: {{ what }}",
            title="Maintenance starts soon.",
            body=(
                "Hi {{ name }},\n\n"
                "**{{ what }}** starts at **{{ window }}**, in about {{ hours }} hours. It takes about {{ "
                "duration }} minutes.\n\n"
                "{{ chosen }}\n\n"
                "**Why:** {{ reason }}\n\n"
                "It works on {{ where }}. Instances may restart and be away for a few minutes.\n\n"
                "[See the maintenance]({{ link }})"
            ),
            placeholders=_MAINTENANCE_PLACEHOLDERS,
        ),
        Message(
            key="maintenance_reminder_ar",
            name="Maintenance reminder (Arabic)",
            description="The same e-mail in Arabic, for people whose account (or the panel) uses Arabic.",
            recipients="Super admins and admins; clients of the affected projects (MAINTENANCE_REMIND_CLIENTS)",
            kicker="الصيانة",
            preheader="{{ what }} في {{ window }}",
            subject="صيانة في {{ window }}: {{ what }}",
            title="تبدأ الصيانة قريبًا.",
            body=(
                "أهلًا {{ name }}،\n\n"
                "تبدأ **{{ what }}** في **{{ window }}**، بعد نحو {{ hours }} ساعة، وتستغرق نحو {{ duration "
                "}} دقيقة.\n\n"
                "{{ chosen }}\n\n"
                "**السبب:** {{ reason }}\n\n"
                "تشمل {{ where }}. قد يُعاد تشغيل البيئات وتتوقف بضع دقائق.\n\n"
                "[اعرض الصيانة]({{ link }})"
            ),
            placeholders=_MAINTENANCE_PLACEHOLDERS,
        ),
        Message(
            key="maintenance_result",
            name="Maintenance result",
            description="Planned maintenance is done, failed, or was cancelled.",
            recipients="Super admins and admins; clients of the affected projects (MAINTENANCE_REMIND_CLIENTS)",
            kicker="Maintenance",
            preheader="{{ result }}: {{ what }}",
            subject="Maintenance {{ result }}: {{ what }}",
            title="Maintenance {{ result }}.",
            body=(
                "Hi {{ name }},\n\n"
                "**{{ what }}** ({{ where }}): **{{ result }}**.\n\n"
                "{{ detail }}\n\n"
                "[See what was done]({{ link }})"
            ),
            placeholders=_MAINTENANCE_PLACEHOLDERS,
            mood="done",
        ),
        Message(
            key="maintenance_result_ar",
            name="Maintenance result (Arabic)",
            description="The same e-mail in Arabic, for people whose account (or the panel) uses Arabic.",
            recipients="Super admins and admins; clients of the affected projects (MAINTENANCE_REMIND_CLIENTS)",
            kicker="الصيانة",
            preheader="{{ result }}: {{ what }}",
            subject="الصيانة {{ result }}: {{ what }}",
            title="الصيانة {{ result }}.",
            body=(
                "أهلًا {{ name }}،\n\n"
                "**{{ what }}** ({{ where }}): **{{ result }}**.\n\n"
                "{{ detail }}\n\n"
                "[اعرض ما تمّ]({{ link }})"
            ),
            placeholders=_MAINTENANCE_PLACEHOLDERS,
            mood="done",
        ),
        Message(
            key="support_bundle",
            name="Support bundle",
            description="An instance's support bundle, sent to the support team after the person checked what it "
            "includes (Who is responsible > Send to support; instances/support.py).",
            recipients="The support team's address (SUPPORT_BUNDLE_EMAIL)",
            kicker="Support",
            preheader="It is attached as a text file",
            subject="Support bundle: {{ instance }}",
            title="A support bundle for you.",
            body=(
                "**{{ sender }}** sends you the support bundle of **{{ instance }}** ({{ stage }}). It is "
                "attached as a text file.\n\n"
                "In it: {{ parts }}.\n\n"
                "[Open Sudoo.sh]({{ panel_link }})"
            ),
            placeholders=(
                Placeholder("sender", "Who sent it", "Ada Lovelace"),
                Placeholder("instance", "The instance", "acme-prod"),
                Placeholder("stage", "Its stage", "production"),
                Placeholder("parts", "What the bundle includes", "versions, recent changes, recent log lines"),
            ),
        ),
        Message(
            key="test",
            name="Test e-mail",
            description="Proves the mail settings work (Settings, E-mail, Send a test; sudoo.sh test-email).",
            recipients="The address typed by whoever sends the test",
            kicker="E-mail settings",
            preheader="Your mail settings are right",
            subject="Sudoo.sh e-mail works",
            title="It works.",
            body=(
                "You are reading a test from your Sudoo.sh panel, so your mail settings are right. Sign-in "
                "codes and all other e-mails will arrive like this one.\n\n"
                "Sent through **{{ server }}**.\n\n"
                "[Open Sudoo.sh]({{ panel_link }})"
            ),
            placeholders=(
                Placeholder("server", "The mail server and its encryption", "smtp.example.com:587 (starttls)"),
            ),
            mood="done",
        ),
    )
}
MESSAGES.update({message.key: message for message in ACCESS_MESSAGES})

# Localized catalog entries are previewable without changing which mail any caller selects or sends.
_REQUEST_AR: Block = details_block(
    [("الوقت", "18 نوفمبر 2026، 09:41 UTC"), ("العنوان", "203.0.113.9"), ("الجهاز", "Firefox على macOS")],
    "تفاصيل الطلب",
)
_CODE_SAMPLES_AR = {
    "time": "18 نوفمبر 2026، 09:41 UTC",
    "device": "Firefox على macOS",
    "request": _REQUEST_AR,
    "code_box": code_block("482913", 10, arabic=True),
}
_CODE_PREHEADER_AR = "يُستخدم مرة واحدة. مدة الصلاحية بالدقائق: {{ minutes }}"
_SAMPLE_ALERTS_AR: list[dict[str, Any]] = [
    {**_SAMPLE_ALERTS[0], "title": "البيئة shop-main لا تستجيب", "text": "لم تستجب لمدة 5 دقائق."},
    {**_SAMPLE_ALERTS[1], "title": "فشل نسخ crm-demo احتياطيًا", "text": "القرص ممتلئ."},
]


def _arabic(
    key: str,
    *,
    samples: dict[str, Any],
    kicker: str,
    preheader: str,
    subject: str,
    title: str,
    body: str,
    facts: tuple[tuple[str, str], ...] = (),
) -> Message:
    original = MESSAGES[key]
    return replace(
        original,
        key=f"{key}_ar",
        name=f"{original.name} (Arabic)",
        placeholders=tuple(replace(p, sample=samples.get(p.name, p.sample)) for p in original.placeholders),
        kicker=kicker,
        preheader=preheader,
        subject=subject,
        title=title,
        body=body,
        facts=facts,
    )


for _message in (
    _arabic(
        "sign_in_code",
        kicker="تسجيل الدخول",
        preheader="يعمل مرة واحدة. مدة الصلاحية بالدقائق: {{ minutes }}",
        subject="رمز التحقق الخاص بك على Sudoo.sh",
        title="تفضّل بالدخول.",
        body=(
            "أهلًا {{ name }}،\n\n"
            "اكتب هذا الرمز في الصفحة التي تركتها مفتوحة لإكمال تسجيل الدخول.\n\n"
            "{{ code_box }}\n\n"
            "[افتح Sudoo.sh]({{ panel_link }})\n\n"
            "{{ request }}\n\n"
            "> **لست أنت؟** إذن هناك من يعرف كلمة مرورك. لا تشارك هذا الرمز، وغيّر كلمة مرورك في "
            "Sudoo.sh."
        ),
        samples=_CODE_SAMPLES_AR,
    ),
    _arabic(
        "email_sign_in_code",
        kicker="تسجيل الدخول",
        preheader="يعمل مرة واحدة. مدة الصلاحية بالدقائق: {{ minutes }}",
        subject="رمز التحقق الخاص بك على Sudoo.sh",
        title="تفضّل بالدخول.",
        body=(
            "أهلًا {{ name }}،\n\n"
            "اكتب هذا الرمز في الصفحة التي تركتها مفتوحة وتكون قد دخلت. لا تحتاج إلى كلمة مرور.\n\n"
            "{{ code_box }}\n\n"
            "[افتح Sudoo.sh]({{ panel_link }})\n\n"
            "{{ request }}\n\n"
            "> **لم تطلبه؟** اترك هذه الرسالة. لا يدخل أحد من دون الرمز، فاحتفظ به لنفسك."
        ),
        samples=_CODE_SAMPLES_AR,
    ),
    _arabic(
        "step_up_code",
        kicker="تأكيد هويتك",
        preheader="يعمل مرة واحدة. مدة الصلاحية بالدقائق: {{ minutes }}",
        subject="رمز التحقق الخاص بك على Sudoo.sh",
        title="نتأكد فقط أنه أنت.",
        body=(
            "أهلًا {{ name }}،\n\n"
            "يطلب Sudoo.sh هذا الرمز قبل تغيير حساس، أو قبل عرض كلمة مرور بيئة. لا يسجّل هذا الرمز دخول "
            "أحد.\n\n"
            "{{ code_box }}\n\n"
            "{{ request }}\n\n"
            "> **لم تطلب هذا؟** ربما هناك من يعرف كلمة مرورك. لا تشارك هذا الرمز، وغيّر كلمة مرورك في "
            "Sudoo.sh."
        ),
        samples=_CODE_SAMPLES_AR,
    ),
    _arabic(
        "email_confirmation",
        kicker="تأكيد عنوانك",
        preheader="يعمل مرة واحدة. مدة الصلاحية بالدقائق: {{ minutes }}",
        subject="رمز التحقق الخاص بك على Sudoo.sh",
        title="هل هذا عنوانك؟",
        body=(
            "أهلًا {{ name }}،\n\n"
            "اكتب هذا الرمز في Sudoo.sh، وستصل رموز تسجيل الدخول إلى هذا العنوان.\n\n"
            "{{ code_box }}\n\n"
            "[افتح Sudoo.sh]({{ panel_link }})\n\n"
            "{{ request }}\n\n"
            "> **لم تطلب هذا؟** إذن هناك من سجّل الدخول إلى حسابك. غيّر كلمة مرورك في Sudoo.sh."
        ),
        samples=_CODE_SAMPLES_AR,
    ),
    _arabic(
        "sign_in_notice",
        kicker="أمان الحساب",
        preheader="{{ device }} من {{ ip }}، {{ time }}",
        subject="تسجيل دخول جديد إلى حسابك في Sudoo.sh",
        title="تسجيل دخول جديد إلى حسابك.",
        body=(
            "أهلًا {{ name }}،\n\n"
            "سُجّل الدخول إلى حسابك في Sudoo.sh للتو.\n\n"
            "{{ reason }}\n\n"
            "{{ sign_in }}\n\n"
            "إن كنت أنت، فلا يلزمك فعل شيء.\n\n"
            "> **لست أنت؟** غيّر كلمة مرورك الآن، فتنتهي كل الجلسات الأخرى. ويمكنك أيضًا إنهاؤها من صفحة "
            "حسابك.\n\n"
            "[افتح حسابك]({{ account_link }})\n\n"
            "{{ opt_out }}"
        ),
        samples={
            "reason": "سُجّل الدخول من جهاز لم نره من قبل.",
            "time": "18 نوفمبر 2026، 09:41 UTC",
            "device": "Firefox على macOS",
            "sign_in": details_block(
                [
                    ("الوقت", "18 نوفمبر 2026، 09:41 UTC"),
                    ("العنوان", "203.0.113.9"),
                    ("الجهاز", "Firefox على macOS"),
                    ("الطريقة", "كلمة المرور وتطبيق المصادقة"),
                ]
            ),
            "opt_out": "يصلك هذا البريد عند كل تسجيل دخول. يمكنك إيقافه من صفحة حسابك.",
        },
    ),
    _arabic(
        "alert_digest",
        kicker="الملخص اليومي",
        preheader="ما احتاج إلى انتباه منذ الملخص السابق",
        subject="Sudoo.sh: {{ count }} خلال اليوم الماضي",
        title="{{ count }} منذ الملخص السابق.",
        body=("هذا ما احتاج إلى انتباه، في رسالة واحدة.\n\n" "{{ alerts }}\n\n" "[افتح Sudoo.sh]({{ link }})"),
        samples={"count": "تنبيهان", "alerts": alerts_block(_SAMPLE_ALERTS_AR, arabic=True)},
    ),
):
    MESSAGES[_message.key] = _message


# the e-mails of production access rules live in their own module (catalog_access.py)
from .catalog_access import MESSAGES as _ACCESS_MESSAGES  # noqa: E402

MESSAGES.update({message.key: message for message in _ACCESS_MESSAGES})

# the e-mails about the end of an instance's lifetime live in their own module (catalog_expiry.py)
from .catalog_expiry import MESSAGES as _EXPIRY_MESSAGES  # noqa: E402

MESSAGES.update({message.key: message for message in _EXPIRY_MESSAGES})

# the e-mails of selling (orders, demo bookings, subscriptions) live in their own module (catalog_sales.py)
from .catalog_sales import MESSAGES as _SALES_MESSAGES  # noqa: E402

MESSAGES.update({message.key: message for message in _SALES_MESSAGES})

# the e-mails about an account's passkeys live in their own module (catalog_passkeys.py)
from .catalog_passkeys import MESSAGES as _PASSKEY_MESSAGES  # noqa: E402

MESSAGES.update({message.key: message for message in _PASSKEY_MESSAGES})

# the e-mails about a change of an account's panel role live in their own module (catalog_roles.py)
from .catalog_roles import MESSAGES as _ROLE_MESSAGES  # noqa: E402

MESSAGES.update({message.key: message for message in _ROLE_MESSAGES})

# the Arabic of the alerts, invitations and notices above lives in its own module (catalog_notices_ar.py)
from .catalog_notices_ar import MESSAGES as _NOTICES_AR  # noqa: E402

MESSAGES.update({message.key: message for message in _NOTICES_AR})

# the previews of the Arabic e-mails show Arabic dates, as the e-mails themselves do
for _key in [key for key in MESSAGES if key.endswith("_ar")]:
    MESSAGES[_key] = replace(
        MESSAGES[_key],
        placeholders=tuple(
            replace(p, sample=in_arabic(p.sample)) if isinstance(p.sample, str) else p
            for p in MESSAGES[_key].placeholders
        ),
    )
