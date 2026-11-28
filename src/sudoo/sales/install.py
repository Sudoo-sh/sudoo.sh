"""Installing and uninstalling sold modules in an instance, as jobs (core/jobs.py), always after a backup.

    install     after the last layer approved an order (orders.py): backup, odoo -i <modules>, start Odoo; then
                the order is "installed" and its subscription starts (subscriptions.py)
    end         when a subscription ends (subscriptions.py): backup, then uninstall the sold modules (an odoo shell
                that calls button_immediate_uninstall) and/or pause the instance (SUBSCRIPTION_END_ACTION)

The instance is the branch's (production first, else the first one). The functions that touch Docker are kept
small and named so the tests replace them.
"""

from __future__ import annotations

import json
import time

from sudoo.core import audit, jobs
from sudoo.core.jobs import Job

UNINSTALL_SCRIPT = """
import json
names = json.loads({names!r})
found = env["ir.module.module"].search([("name", "in", names), ("state", "in", ("installed", "to upgrade"))])
if found:
    found.button_immediate_uninstall()
env.cr.commit()
print("SUDOO_UNINSTALLED=" + ",".join(found.mapped("name")))
"""


def instance_of(project_id: str, branch: str) -> str | None:
    """The instance that runs `branch` of the project: its production one when there are several."""
    from sudoo import projects

    names = projects.by_branch(project_id).get(branch) or []
    for name in names:
        if projects.stage_of_instance(name) == "production":
            return name
    return names[0] if names else None


def backup(job: Job, name: str, comment: str) -> None:
    from sudoo.instances import operations

    operations.backup(job, name, "manual", comment)


def install_modules(job: Job, name: str, modules: list[str]) -> None:
    from sudoo import engines
    from sudoo.instances import odoo, operations

    job.step(f"Installing {', '.join(modules)}")
    operations.refresh_addons_path(job, name)
    engines.of(name).up(job, name, "db", timeout=300)
    engines.of(name).stop(job, name, "odoo")
    for db in odoo.databases(name):
        job.run(odoo.run_cmd(name, "-d", db, "-i", ",".join(modules), "--stop-after-init", "--no-http"), timeout=3600)
    operations._start_odoo(job, name)  # noqa: SLF001 - the same start every operation of an instance ends with


def uninstall_modules(job: Job, name: str, modules: list[str]) -> None:
    from sudoo import engines
    from sudoo.instances import odoo

    job.step(f"Uninstalling {', '.join(modules)}")
    engines.of(name).up(job, name, "db", timeout=300)
    script = UNINSTALL_SCRIPT.format(names=json.dumps(modules))
    for db in odoo.databases(name):
        job.run(odoo.run_cmd(name, "shell", "-d", db, "--no-http", "--log-level=warn"), timeout=3600, input=script)


def pause(job: Job, name: str) -> None:
    from sudoo.instances import operations

    operations.pause(job, name)


# ---------------------------------------------------------------- an order's installation


def start_install(order_id: str, by: str) -> jobs.Job | None:
    """Start installing an approved order (claimed once: orders.claim_install). None when its branch has no
    instance yet: the order stays approved and is installed when someone starts it again."""
    from . import orders

    order = orders.get(order_id)
    if order is None:
        return None
    if order.get("status") not in ("approved", "install_failed") or order.get("kind", "new") != "new":
        raise orders.OrderError("Only an approved order is installed, once.", 409)
    name = instance_of(str(order["project"]), str(order["branch"]))
    if name is None:
        audit.record(by, None, "order not installed", ok=False,
                     detail=f"{order['project']} {order['branch']}: {order_id}: the branch has no instance")  # fmt: skip
        return None
    if jobs.unfinished(name):
        raise orders.OrderError("The instance is busy with another job. Try again when it is done.", 409)
    from sudoo.instances import capacity

    def begin() -> jobs.Job:
        # Odoo is started again at the end: the job holds the instance's running slot, checked under quotas.LOCK
        orders.claim_install(order_id, by)
        orders.mark(order_id, "installing", instance=name)
        try:
            return jobs.start(name, f"Install {order['solution']}", "update", _install_job, order_id, name, user=by,
                              details={"order": order_id}, holds_slot=True)  # fmt: skip
        except BaseException:
            orders.mark(order_id, "approved")
            raise

    job, why = capacity.start_admitted(name, begin)
    if job is None:
        raise orders.OrderError(f"The installation waits: {why}", 409)
    return job


def _install_job(job: Job, order_id: str, name: str) -> None:
    from . import orders, subscriptions

    order = orders.get(order_id) or {}
    modules = [str(m) for m in order.get("modules") or []]
    try:
        backup(job, name, f"Before installing {order.get('solution', '')}"[:120])
        install_modules(job, name, modules)
    except Exception as error:
        orders.mark(order_id, "install_failed", install={**(order.get("install") or {}), "error": str(error)[:300]})
        audit.record("system", None, "order installation failed", instance=name, ok=False,
                     detail=f"{order_id}: {error}"[:300])  # fmt: skip
        raise
    subscription = subscriptions.start_for_order(orders.get(order_id) or order, name)
    orders.mark(order_id, "installed", installed_at=time.time(), subscription=subscription["id"] if subscription
                else None)  # fmt: skip
    audit.record("system", None, "order installed", instance=name, detail=f"{order_id}: {', '.join(modules)}"[:300])


# ---------------------------------------------------------------- reactivating an ended subscription


def start_reactivate(subscription_id: str, by: str, reason: str, order: str | None = None) -> jobs.Job | None:
    """Claim the reactivation (subscriptions.claim_reactivate, refused after the retention window), then back up and
    put back what the end took: the sold modules installed again when they were uninstalled, the instance started
    again. None when the subscription has no instance left: it is active again at once."""
    from sudoo.instances import capacity, store

    from . import orders, subscriptions

    found = subscriptions.get(subscription_id)
    if found is None:
        raise subscriptions.SubscriptionError("There is no such subscription.", 404)
    name = str(found.get("instance") or "")
    if name and name in store.names() and jobs.unfinished(name):
        raise subscriptions.SubscriptionError("The instance is busy with another job. Try again when it is done.")
    subscriptions.claim_reactivate(subscription_id, by, reason)
    if not name or name not in store.names():
        subscriptions.finish_reactivate(subscription_id, order)
        if order:
            orders.mark(order, "completed", completed_at=time.time())
        return None

    def begin() -> jobs.Job:
        return jobs.start(name, f"Reactivate {found.get('solution', '')}", "update", _reactivate_job, subscription_id,
                          name, order, user=by, details={"subscription": subscription_id}, holds_slot=True)  # fmt: skip

    job, why = capacity.start_admitted(name, begin)
    if job is None:
        subscriptions.fail_reactivate(subscription_id, f"the running limits refused it: {why}")
        raise subscriptions.SubscriptionError(f"The reactivation waits: {why}")
    return job


def _reactivate_job(job: Job, subscription_id: str, name: str, order: str | None) -> None:
    from sudoo.instances import operations

    from . import orders, subscriptions

    found = subscriptions.get(subscription_id) or {}
    done = (found.get("end") or {}).get("done") or []
    modules = [str(m) for m in found.get("modules") or []]
    try:
        backup(job, name, f"Before reactivating {found.get('solution', '')}"[:120])
        if "uninstall" in done and modules:
            install_modules(job, name, modules)  # ends with Odoo started
        else:
            job.step("Starting Odoo")
            operations._start_odoo(job, name)  # noqa: SLF001 - the same start every operation ends with
    except Exception as error:
        subscriptions.fail_reactivate(subscription_id, str(error))
        if order:
            orders.mark(order, "install_failed")
        raise
    subscriptions.finish_reactivate(subscription_id, order)
    if order:
        orders.mark(order, "completed", completed_at=time.time())


def end_steps(action: str) -> list[str]:
    """What the end of a subscription does after its backup, by SUBSCRIPTION_END_ACTION."""
    return {"uninstall": ["uninstall"], "pause": ["pause"], "both": ["uninstall", "pause"]}.get(action, ["uninstall"])
