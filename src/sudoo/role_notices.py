"""Tell people when their panel role changes: an e-mail when it is raised (role_raised) or lowered (role_lowered),
saying the old and new role, who changed it, what they can now do or can no longer do, and that they were signed out.

Nothing is sent while ROLE_CHANGE_EMAILS is off, e-mail is not set up, or the person has no address. The e-mail goes
out in the background: a slow or failing mail server never stops or undoes the change. Every e-mail sent, and every
one that failed, is in the audit log. Project roles have their own e-mails (projects/notices.py).
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Mapping
from typing import Any

from sudoo import accounts, roles
from sudoo.config import settings
from sudoo.core import audit

log = logging.getLogger(__name__)

# short names of the permissions for the e-mail (roles.PERMISSIONS holds the long descriptions); a permission missing
# here is shown with its long description, so a new permission never breaks the e-mail (a test keeps them complete)
LABELS: dict[str, tuple[str, str]] = {
    "instances.view": ("See instances and their activity", "رؤية البيئات ونشاطها"),
    "instances.logs": ("Read Odoo's log", "قراءة سجل أودو"),
    "instances.update": ("Get new code and restart instances", "جلب الكود الجديد وإعادة تشغيل البيئات"),
    "instances.operate": (
        "Pause, back up and change instances' automation",
        "إيقاف البيئات مؤقتًا ونسخها احتياطيًا وتغيير أتمتتها",
    ),
    "instances.create": ("Create instances", "إنشاء البيئات"),
    "capacity.manage": ("Manage the capacity queue", "إدارة طابور السعة"),
    "projects.manage": ("Create projects and change their settings", "إنشاء المشاريع وتغيير إعداداتها"),
    "branches.create": ("Create branches on GitHub", "إنشاء فروع على GitHub"),
    "projects.move": ("Move projects from Odoo.sh", "نقل المشاريع من Odoo.sh"),
    "projects.branding": ("Change projects' icon and banner", "تغيير أيقونة المشاريع وشعارها"),
    "projects.access": ("Choose who may work in each project", "اختيار من يعمل في كل مشروع"),
    "teams.manage": ("Manage teams", "إدارة الفرق"),
    "products.manage": ("Manage products", "إدارة المنتجات"),
    "products.sell": ("Sell products in the store", "بيع المنتجات في المتجر"),
    "starter_data.manage": ("Manage starter data", "إدارة البيانات الأولية"),
    "instances.restore": ("Restore instances from backups", "استعادة البيئات من النسخ الاحتياطية"),
    "instances.upgrade": ("Upgrade instances to a newer Odoo", "ترقية البيئات إلى إصدار أحدث من أودو"),
    "instances.delete": ("Delete instances", "حذف البيئات"),
    "instances.extend_unlimited": ("Extend instances' lifetime without limits", "تمديد عمر البيئات بلا حدود"),
    "instances.credentials": ("See Odoo passwords and ports", "رؤية كلمات مرور أودو والمنافذ"),
    "instances.connect": ("Open Odoo signed in (Connect)", "فتح أودو مسجّل الدخول (Connect)"),
    "instances.resources": ("Set instances' resources", "ضبط موارد البيئات"),
    "projects.resources": ("Set projects' resources", "ضبط موارد المشاريع"),
    "caught_mail.view": ("Read caught e-mails", "قراءة الرسائل الملتقطة"),
    "caught_mail.manage": ("Delete and release caught e-mails", "حذف الرسائل الملتقطة وإطلاقها"),
    "instances.mail_switch": (
        "Block and allow production outgoing mail",
        "إيقاف البريد الصادر للإنتاج والسماح به",
    ),
    "backups.manage": ("Download and delete backups", "تنزيل النسخ الاحتياطية وحذفها"),
    "offsite.configure": ("Set up off-site copies", "إعداد النسخ الخارجية"),
    "offsite.restore": ("Restore from off-site copies", "الاستعادة من النسخ الخارجية"),
    "offsite.delete": ("Delete off-site copies", "حذف النسخ الخارجية"),
    "domains.manage": ("Manage custom domains", "إدارة النطاقات المخصصة"),
    "github.manage": ("Manage deploy keys and the GitHub App", "إدارة مفاتيح النشر وتطبيق GitHub"),
    "accounts.manage": ("Create, change and delete accounts", "إنشاء الحسابات وتغييرها وحذفها"),
    "tokens.manage": ("Create and revoke API tokens", "إنشاء رموز API وإلغاؤها"),
    "audit.view": ("Read the audit log", "قراءة سجل التدقيق"),
    "plugins.view": ("See plugins and the marketplace", "رؤية الإضافات والمتجر"),
    "settings.manage": ("Change the panel's settings and restart it", "تغيير إعدادات اللوحة وإعادة تشغيلها"),
    "mail.manage": ("Change the texts of the panel's e-mails", "تغيير نصوص رسائل اللوحة"),
    "instances.shell": ("Open a terminal in instances", "فتح طرفية في البيئات"),
    "instances.database_shell": ("Open instances' databases (SQL)", "فتح قواعد بيانات البيئات (SQL)"),
    "instances.profile": ("Use the code profiler", "استخدام محلّل أداء الكود"),
    "deploys.force": ("Apply updates while the deploy window is closed", "تطبيق التحديثات ونافذة النشر مغلقة"),
    "shells.supervise": ("Watch and end other people's shells", "مراقبة طرفيات الآخرين وإنهاؤها"),
    "servers.manage": ("Manage servers", "إدارة الخوادم"),
    "instances.move": ("Move instances to another server", "نقل البيئات إلى خادم آخر"),
    "support_access.manage": ("Grant Sudoo.sh support access", "منح دعم Sudoo.sh وصولًا مؤقتًا"),
    "clients.manage": ("Invite clients to projects", "دعوة العملاء إلى المشاريع"),
    "maintenance.manage": ("Choose when maintenance runs", "اختيار موعد الصيانة"),
    "updates.manage": ("Update the panel", "تحديث اللوحة"),
    "orders.manage": ("Manage orders and their approvals", "إدارة الطلبات وموافقاتها"),
    "orders.create": ("Enter new orders", "إدخال طلبات جديدة"),
    "demos.manage": ("Manage demo bookings", "إدارة حجوزات العروض التجريبية"),
    "subscriptions.manage": ("Manage customers' subscriptions", "إدارة اشتراكات العملاء"),
    "support.ask": ("Ask AI support about a branch", "سؤال الدعم الذكي عن فرع"),
    "support.read": ("Read AI support tickets", "قراءة تذاكر الدعم الذكي"),
    "support.manage": ("Manage every AI support ticket", "إدارة كل تذاكر الدعم الذكي"),
    "suggestions.manage": ("Answer suggestions", "الرد على الاقتراحات"),
    "ui.customise": ("Customise the interface", "تخصيص الواجهة"),
}

# the panel roles' names in Arabic (the web app's own, web/src/i18n/common.ts)
ROLE_LABELS_AR = {
    "super_admin": "مسؤول أعلى",
    "admin": "مسؤول",
    "maintainer": "مشرف صيانة",
    "developer": "مطوّر",
    "viewer": "مشاهد",
    "member": "عضو",
    "client": "عميل",
}


def role_label(role: str, arabic: bool) -> str:
    role = roles.normalize(role)
    return ROLE_LABELS_AR.get(role, roles.label(role)) if arabic else roles.label(role)


def permission_label(permission: str, arabic: bool) -> str:
    short = LABELS.get(permission)
    if short:
        return short[1] if arabic else short[0]
    return roles.PERMISSIONS.get(permission, permission)


def raised(before: str, after: str) -> bool:
    """Whether the new role allows more than the old one: compared by the permissions, not by the names."""
    old, new = roles.permissions(roles.normalize(before)), roles.permissions(roles.normalize(after))
    if old <= new:
        return True
    if new <= old:
        return False
    return len(new) >= len(old)


def _ordered(permissions: frozenset[str] | set[str], arabic: bool) -> list[str]:
    order = list(roles.PERMISSIONS)
    return [
        permission_label(p, arabic) for p in sorted(permissions, key=lambda p: (order.index(p) if p in order else 999))
    ]


def _next_step(name: str, after: str, arabic: bool) -> str:
    """What the next sign-in asks for: the authenticator app of a new super admin (SUPER_ADMIN_REQUIRES_AUTHENTICATOR)."""
    from sudoo import auth

    account = accounts.get(name) or {}
    try:
        needed = roles.normalize(after) == "super_admin" and auth.needs_authenticator(account)
    except Exception:  # noqa: BLE001 - only the sentence is left out
        needed = False
    if not needed:
        return ""
    if arabic:
        return "سيُطلب منك إعداد تطبيق المصادقة عند تسجيل الدخول التالي."
    return "You will be asked to set up an authenticator app when you next sign in."


def notify(name: str, before: str, after: str, by: str) -> bool:
    """E-mail `name` that their panel role went from `before` to `after`, in their language, in the background.
    True when the e-mail was started."""
    from sudoo.mail import mailer

    before, after = roles.normalize(before), roles.normalize(after)
    if before == after or not settings.role_change_emails:
        return False
    account: Mapping[str, Any] = accounts.get(name) or {}
    address = str(account.get("email") or "")
    try:
        if not address or not mailer().ready:
            return False
    except Exception:  # noqa: BLE001 - the e-mail never stops the change
        return False
    arabic = accounts.language(dict(account)) == "ar"
    up = raised(before, after)
    old, new = roles.permissions(before), roles.permissions(after)
    gained, lost = new - old, old - new
    when = time.time()

    def run() -> None:
        from sudoo.mail import send
        from sudoo.mail.catalog import details_block
        from sudoo.mail.catalog_roles import list_block
        from sudoo.mail.dates import long_date
        from sudoo.mail.render import panel_url

        at = f"{long_date(when, settings.zone, arabic, settings.mail_arabic_digits)} {settings.timezone}"
        old_label, new_label = role_label(before, arabic), role_label(after, arabic)
        rows = (
            [("من", old_label), ("إلى", new_label), ("بواسطة", by), ("الوقت", at)]
            if arabic
            else [("From", old_label), ("To", new_label), ("By", by), ("When", at)]
        )
        boxes = []
        if gained:
            boxes.append(
                list_block("ما يمكنك فعله الآن" if arabic else "What you can now do", _ordered(gained, arabic))
            )
        if lost:
            boxes.append(
                list_block("ما لم يعد بإمكانك فعله" if arabic else "What you can no longer do", _ordered(lost, arabic))
            )
        changes = boxes[0] if len(boxes) == 1 else _joined(boxes)
        panel = (panel_url() or "").rstrip("/")
        key = ("role_raised" if up else "role_lowered") + ("_ar" if arabic else "")
        try:
            send(
                address,
                key,
                name=account.get("first_name") or name,
                before=old_label,
                role=new_label,
                by=by,
                time=at,
                details=details_block(rows),
                changes=changes,
                next_step=_next_step(name, after, arabic),
                sign_in_link=f"{panel}/login" if panel else "",
            )
        except Exception as error:  # noqa: BLE001 - a mail server that fails is written down, nothing else
            log.warning("role e-mail to %s not sent: %r", address, error)
            audit.record(name, "", "role e-mail not sent", ok=False, detail=f"{before} -> {after}: {str(error)[:200]}")
            return
        audit.record(name, "", "role e-mail sent", detail=f"{key} ({before} -> {after})")

    threading.Thread(target=run, daemon=True, name="role-notice").start()
    return True


def _joined(boxes: list[Any]) -> Any:
    from markupsafe import Markup

    from sudoo.mail.textformat import Block

    if not boxes:
        return Block(Markup(""), "")
    return Block(Markup("").join(b.html for b in boxes), "\n\n".join(b.text for b in boxes))
