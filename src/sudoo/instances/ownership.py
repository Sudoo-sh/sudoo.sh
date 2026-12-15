"""Who owns a staging or development instance.

The owner is the person who made it (CREATED_BY) until someone changes it (OWNER in its .env). The owner gets the
expiry warnings (instances/expiry.py) with the project's administrators, and is shown with the exact expiry date on
the instance's page. INSTANCE_OWNER_CHANGE decides who may change it: "owner_and_admins" (the default: its owner and
the project's administrators), "admins" (the project's administrators only) or "off". CREATED_BY itself never
changes: it is the history, and the running limits per person keep counting it.
"""

from __future__ import annotations

from collections.abc import Mapping

from sudoo.config import settings

ENV_KEY = "OWNER"


def owner(env: Mapping[str, str]) -> str:
    return env.get(ENV_KEY) or env.get("CREATED_BY") or ""


def may_change(is_owner: bool, is_admin: bool) -> bool:
    mode = settings.instance_owner_change
    if mode == "off":
        return False
    return is_admin or (mode == "owner_and_admins" and is_owner)
