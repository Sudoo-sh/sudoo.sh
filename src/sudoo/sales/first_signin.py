"""How a store customer first signs in to the Workspace they ordered (ORDERS_FIRST_SIGNIN).

    none          nothing is done and the ready e-mail says nothing about an invitation (the default)
    seller_sends  nothing is done here; the seller invites the customer by hand, and the e-mail says it will follow
    odoo_invite   when the instance is ready, the customer's user is made inside the new Odoo and Odoo's own
                  invitation (set-password) e-mail goes from that Odoo. The customer sets the password there: it never
                  passes through the panel, a log or an e-mail of ours.

`odoo_invite` makes a user in the customer's database and has that Odoo send mail, so it is off by default. It sends
nothing unless the Odoo's own outgoing mail server works; the result is recorded on the order (`first_signin`:
mode, at, result) and the ready e-mail only says "check your inbox" when the invitation really went out.
ORDERS_FIRST_SIGNIN_ACCESS is what the user may do there: `user` (an internal user, the default) or `admin`
(an administrator of that Odoo).
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from typing import Any

from sudoo.config import settings
from sudoo.core import audit
from sudoo.core.jobs import Job

MODES = ("none", "seller_sends", "odoo_invite")
ACCESS = ("user", "admin")
EXISTS = 10  # the exit code of the script when the login is already a user there

_SCRIPT = """\
try:
    users = env['res.users'].with_context(active_test=False)
    if users.search([('login', '=', {login!r})], limit=1):
        raise SystemExit({exists})
    field = 'group_ids' if 'group_ids' in users._fields else 'groups_id'
    groups = env.ref('base.group_user') | (env.ref('base.group_system') if {admin!r} else env['res.groups'])
    user = users.with_context(no_reset_password=True).create(
        {{'name': {name!r}, 'login': {login!r}, 'email': {login!r}, field: [(6, 0, groups.ids)]}})
    user.with_context(create_user=True).action_reset_password()
    env.cr.commit()
except SystemExit:
    raise
except Exception:
    env.cr.rollback()
    raise SystemExit('The invitation could not be sent.') from None
"""


def address(order: Mapping[str, Any]) -> str:
    """Whom the invitation goes to: the e-mail the store sent with the order, else the customer account's."""
    from . import notify

    sent = str(order.get("customer_email") or "")
    if sent:
        return sent
    found = notify._customer(order)  # noqa: SLF001 - the same client account the e-mails go to
    return str(found[1].get("email") or "") if found else ""


def script(login: str, name: str, admin: bool) -> str:
    return _SCRIPT.format(login=login, name=name, admin=admin, exists=EXISTS)


def invite(job: Job, order: Mapping[str, Any], instance: str) -> str:
    """Make the customer's user and have their Odoo invite them. Returns what happened: invited, exists, failed, or
    skipped (the mode is not odoo_invite, or there is no address). Never raises: the order is ready either way."""
    from sudoo.instances import odoo

    if settings.orders_first_signin != "odoo_invite":
        return "skipped"
    login = address(order)
    if not login:
        return "skipped"
    name = str(order.get("customer_name") or login)[:120]
    body = script(login, name, settings.orders_first_signin_access == "admin")
    try:
        for db in odoo.databases(instance):
            code = job.run_unchecked(odoo.run_cmd(instance, "shell", "-d", db), timeout=600, input=body)
            result = "invited" if code == 0 else "exists" if code == EXISTS else "failed"
            break
        else:
            result = "failed"
    except Exception:  # noqa: BLE001 - a job error or a missing database: the order is ready all the same
        result = "failed"
    audit.record("system", None, "order first sign-in", instance=instance, ok=result != "failed",
                 detail=f"{order.get('id')}: {result}")  # fmt: skip
    return result


def record(order_id: str, result: str) -> None:
    from . import orders

    orders.mark(order_id, "installed", first_signin={"mode": settings.orders_first_signin, "at": time.time(),
                                                      "result": result})  # fmt: skip
