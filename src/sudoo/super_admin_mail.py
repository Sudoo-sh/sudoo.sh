"""Which notices super admins get by e-mail (the SUPER_ADMIN_MAIL_* settings, one per kind).

Alerts have their own switches (alerts/, ALERT_*). E-mails about a person's own account (a sign-in, a code, their
role) always go to that person and are not concerned. Administrators, project admins and clients who get the same
notice still get it: these settings are about super admins alone.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from sudoo import roles
from sudoo.config import settings

Kind = Literal[
    "updates",
    "plugins",
    "account_requests",
    "sub_addresses",
    "access_rules",
    "maintenance",
    "projects",
    "demo_requests",
]


def wanted(kind: Kind) -> bool:
    """Whether super admins are e-mailed about `kind`."""
    return bool(getattr(settings, f"super_admin_mail_{kind}"))


def skips(account: Mapping[str, Any], kind: Kind) -> bool:
    """Whether `account` is a super admin's and super admins are not e-mailed about `kind`."""
    return roles.normalize(str(account.get("role"))) == "super_admin" and not wanted(kind)
