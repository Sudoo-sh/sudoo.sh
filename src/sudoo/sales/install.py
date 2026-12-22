"""Installing and uninstalling sold modules in an instance, as jobs (core/jobs.py), always after a backup.

    install     after the last layer approved an order (orders.py): backup, the Product's code added to the
                branch when the order sold a Product (products/: linked or submodule, as the Product says), odoo -i
                <modules>, start Odoo; then the order is "installed" and its subscription starts (subscriptions.py)
    update      a paid update (an order of kind "update"): backup, the Product's code of the new version, odoo -i/-u
                <modules>, start Odoo; then the subscription has the new version. The instance must run that Odoo
                version already (a database upgrade is its own step: Database upgrades)
    end         when a subscription ends (subscriptions.py): backup, then uninstall the sold modules (an odoo shell
                that calls button_immediate_uninstall) and/or pause the instance (SUBSCRIPTION_END_ACTION)

The instance is the branch's (production first, else the first one). The functions that touch Docker are kept
small and named so the tests replace them.
"""

from __future__ import annotations

import json
import time
from collections.abc import Mapping
from typing import Any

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


def held_reason(project_id: object, branch: object, instance: str | None = None) -> str | None:
    """Why the instances of a branch may not be changed by the sales flow now, or None: a staff lock, or the client's
    lock or closure of the branch (projects/access.py held), or the lock of the instance's own branch. Installing,
    updating, ending and reactivating stop there, as every other automatic change does."""
    from sudoo import projects
    from sudoo.projects import access

    project = projects.get(str(project_id or ""))
    holding = access.held(project, str(branch or "")) or (access.instance_lock(instance) if instance else None)
    if holding is None:
        return None
    return f"The branch {branch} is locked or closed, so its instance is not changed now. It is done once it is open again."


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


def upgrade_modules(job: Job, name: str, modules: list[str]) -> None:
    """Bring the sold modules to the code now there: installed when missing, updated when present."""
    from sudoo import engines
    from sudoo.instances import odoo, operations

    job.step(f"Updating {', '.join(modules)}")
    operations.refresh_addons_path(job, name)
    engines.of(name).up(job, name, "db", timeout=300)
    engines.of(name).stop(job, name, "odoo")
    listed = ",".join(modules)
    for db in odoo.databases(name):
        job.run(odoo.run_cmd(name, "-d", db, "-i", listed, "-u", listed, "--stop-after-init", "--no-http"),
                timeout=3600)  # fmt: skip
    operations._start_odoo(job, name)  # noqa: SLF001 - the same start every operation of an instance ends with


def odoo_version(name: str) -> str:
    from sudoo.instances import store

    return str(store.read_env(name).get("ODOO_VERSION") or "")


def _runs_from_product(order: Mapping[str, Any]) -> bool:
    """A Workspace's project (store) runs from the Product's own repository: its branch already is the Product's
    code, so nothing is added to it."""
    from sudoo import projects

    project = projects.get(str(order.get("project") or ""))
    return project is not None and projects.is_workspace(project)


def add_product(order: Mapping[str, Any], by: str) -> None:
    """The order's Product on its branch (recorded in the project, like adding it on the branch's Products tab), so
    every instance of the branch and every new one gets it."""
    from sudoo import products

    product_id = str(order.get("product") or "")
    if not product_id or products.get(product_id) is None or _runs_from_product(order):
        return
    products.set_branch_products(str(order["project"]), str(order["branch"]),
                                 lambda now: now if product_id in now else [*now, product_id], by)  # fmt: skip


def product_code(job: Job, name: str, product_id: str) -> None:
    """The code of the Product in the instance (downloaded, or the submodule added), before its modules are installed;
    the instance's state then lists it, so "Apply products" finds nothing more to do for it."""
    from sudoo.core.state import STATE
    from sudoo.products import apply as product_apply

    if not product_id:
        return
    now, added, _ = product_apply.changes(name)
    entry = next((e for e in added if e["id"] == product_id), None)
    if entry is None:
        return  # there already, or not on the branch (deleted meanwhile)
    job.step(f"Adding the code of {entry['name']}")
    product_apply._add(job, name, entry)  # noqa: SLF001 - the same step "Apply products" takes
    STATE.update(name, products=[*[e for e in product_apply.applied(name) if e["id"] != product_id], entry])


def uninstall_modules(job: Job, name: str, modules: list[str]) -> None:
    from sudoo import engines
    from sudoo.instances import odoo, operations, sleeping

    job.step(f"Uninstalling {', '.join(modules)}")
    script = UNINSTALL_SCRIPT.format(names=json.dumps(modules))
    with sleeping.after_work(job, name, operations._paused(name)):
        engines.of(name).up(job, name, "db", timeout=300)
        for db in odoo.databases(name):
            command = odoo.run_cmd(name, "shell", "-d", db, "--no-http", "--log-level=warn")
            job.run(command, timeout=3600, input=script)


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
    if order.get("status") not in ("approved", "install_failed") or order.get("kind", "new") not in ("new", "update"):
        raise orders.OrderError("Only an approved order is installed, once.", 409)
    name = instance_of(str(order["project"]), str(order["branch"]))
    if name is None and order.get("kind", "new") == "new":
        from . import provision

        if provision.enabled():
            name = provision.start(order_id, by)  # the panel makes the instance; the timer installs when it is ready
            if name is not None or (orders.get(order_id) or {}).get("status") == provision.WAITING:
                return None
    if name is None:
        audit.record(by, None, "order not installed", ok=False,
                     detail=f"{order['project']} {order['branch']}: {order_id}: the branch has no instance")  # fmt: skip
        return None
    held = held_reason(order["project"], order["branch"], name)
    if held:
        raise orders.OrderError(held, 409)
    if jobs.unfinished(name):
        raise orders.OrderError("The instance is busy with another job. Try again when it is done.", 409)
    from sudoo.instances import capacity

    def begin() -> jobs.Job:
        # Odoo is started again at the end: the job holds the instance's running slot, checked under quotas.LOCK
        orders.claim_install(order_id, by)
        kept = order.get("install") or {}
        orders.mark(order_id, "installing", instance=name,
                    install={**kept, "started": time.time(), "tries": int(kept.get("tries") or 0) + 1})  # fmt: skip
        try:
            if order.get("kind") == "update":
                return jobs.start(name, f"Update {order['solution']}", "update", _update_job, order_id, name,
                                  user=by, details={"order": order_id}, holds_slot=True)  # fmt: skip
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
        orders.mark(order_id, "installing", install={**(order.get("install") or {}), "backup_at": time.time()})
        if order.get("product") and not _runs_from_product(order):
            add_product(order, job.user)
            product_code(job, name, str(order["product"]))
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
    from . import first_signin, notify

    result = first_signin.invite(job, orders.get(order_id) or order, name)
    if result != "skipped":
        first_signin.record(order_id, result)
    if notify.order_ready(orders.get(order_id) or order):
        orders.mark(order_id, "installed", ready_email_at=time.time())


def _update_job(job: Job, order_id: str, name: str) -> None:
    from . import orders, subscriptions

    order = orders.get(order_id) or {}
    modules = [str(m) for m in order.get("modules") or []]
    version = str(order.get("product_version") or "")
    try:
        running = odoo_version(name)
        if version and running and running != version:
            raise RuntimeError(f"{name} runs Odoo {running}, and this update is version {version}: upgrade the "
                               f"database to Odoo {version} first (Database upgrades), then install the order again")  # fmt: skip
        backup(job, name, f"Before updating {order.get('solution', '')}"[:120])
        orders.mark(order_id, "installing", install={**(order.get("install") or {}), "backup_at": time.time()})
        if order.get("product") and not _runs_from_product(order):
            add_product(order, job.user)
            product_code(job, name, str(order["product"]))
        upgrade_modules(job, name, modules)
    except Exception as error:
        orders.mark(order_id, "install_failed", install={**(order.get("install") or {}), "error": str(error)[:300]})
        audit.record("system", None, "order update failed", instance=name, ok=False,
                     detail=f"{order_id}: {error}"[:300])  # fmt: skip
        raise
    subscriptions.updated(str(order["renews"]), version, modules, job.user, order_id)
    orders.mark(order_id, "completed", completed_at=time.time(), installed_at=time.time())
    audit.record("system", None, "order installed", instance=name, detail=f"{order_id}: version {version}"[:300])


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
    held = held_reason(found.get("project"), found.get("branch"), name if name in store.names() else None)
    if held:
        raise subscriptions.SubscriptionError(held, 409)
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
