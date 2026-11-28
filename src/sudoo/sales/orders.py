"""Orders of a customer and their approval chain (least privilege).

An order is what a customer bought: a Solution (its sold modules) for one branch of one of the company's projects,
with its commercial terms. It passes the approval layers of team.py in order: every finance layer (payment, terms)
first, then every technical layer (team lead, tech lead). Each layer approves, or returns the order with a reason;
nothing is installed before the last layer approved. Every step is in the order's history and in the audit log.

Storage "sales_orders", one document per order:

    id, created_at, created_by, source ("panel" | "api")
    customer        the client account of the customer company's head (projects/clients.py), or ""
    customer_name   the customer company, as people read it
    solution        what was sold, as people read it; product: the Product's id when there is one
    modules         the technical names of the sold modules
    project, branch where they are installed
    finance         {"amount", "currency", "term": monthly | yearly | 2y | lifetime, "payment", "reference",
                    "updates": "stay" | "follow"}
    kind            new (install the sold modules), renew (extend the subscription `renews`: a new term from its
                    old end) or reactivate (reinstall what an ended subscription `renews` had, within its retention)
    status          pending (waits for layer `layer`), returned (back to whoever entered it), approved (every layer
                    approved), installing, installed, install_failed, completed (a renewal or reactivation was
                    applied), cancelled
    idempotency_key the store's order id when the hub pushed it: the same key never makes a second order
    layer           the index of the layer it waits for (pending only)
    steps           [{"layer", "layer_name", "kind", "action", "by", "at", "reason"}], oldest first
    subscription    the subscription made when it was installed (subscriptions.py)
    version         raised by every change: an answer names the version it decided on, so two answers at once
                    decide once (the second is told the order changed)

Who sees what (enforced here, the API only passes it on)
    orders.manage   every order, every field
    a layer member  the orders that wait for one of their layers or that one of their layers decided; a technical
                    member only for projects they can see (projects/access.py). Finance layers see the commercial
                    terms and not the technical part (modules, project, branch, installation); technical layers the
                    technical part and not the terms. Reasons written by the other kind of layer are left out too.
    anyone else     nothing (404, as for an order that does not exist)
"""

from __future__ import annotations

import re
import secrets
import time
from collections.abc import Mapping
from typing import Any

from sudoo.config import settings
from sudoo.core import audit
from sudoo.core.shared import SharedLock
from sudoo.storage import Document, storage

from . import team

COLLECTION = "sales_orders"
STATUSES = ("pending", "returned", "approved", "installing", "installed", "install_failed", "completed", "cancelled")
KINDS = ("new", "renew", "reactivate")
IDEMPOTENCY_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,100}$")
TERMS = ("monthly", "yearly", "2y", "lifetime")
UPDATES = ("stay", "follow")
MODULE_RE = re.compile(r"^[a-z0-9_]{1,64}$")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,40}$")
MAX_MODULES = 100
FINANCE_FIELDS = ("finance",)
TECHNICAL_FIELDS = ("modules", "project", "branch", "product", "instance", "install")


class OrderError(Exception):
    """A refused change; `status` is the HTTP status the API answers with."""

    def __init__(self, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.status = status


def get(order_id: str) -> Document | None:
    if not ID_RE.match(order_id or ""):
        return None
    return storage().get(COLLECTION, order_id)


def all_orders() -> list[Document]:
    return sorted(storage().all(COLLECTION).values(), key=lambda o: -float(o.get("created_at", 0)))


def _text(data: Mapping[str, Any], key: str, limit: int, required: bool = False) -> str:
    value = data.get(key)
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise OrderError(f"{key} must be text.", 400)
    value = value.strip()[:limit]
    if required and not value:
        raise OrderError(f"{key} is required.", 400)
    return value


def _finance(data: Mapping[str, Any], default_term: str = "monthly") -> dict[str, Any]:
    finance = data.get("finance") or {}
    if not isinstance(finance, Mapping):
        raise OrderError("finance must be an object.", 400)
    term = finance.get("term", default_term)
    if term not in TERMS:
        raise OrderError("The term is monthly, yearly, 2y or lifetime.", 400)
    updates = finance.get("updates", "stay")
    if updates not in UPDATES:
        raise OrderError('Updates are "stay" (this version) or "follow" (new versions).', 400)
    amount = _text(finance, "amount", 20)
    if amount and not re.fullmatch(r"\d{1,12}(\.\d{1,4})?", amount):
        raise OrderError("The amount is a number such as 1200 or 99.50.", 400)
    return {
        "amount": amount,
        "currency": _text(finance, "currency", 3).upper(),
        "term": term,
        "updates": updates,
        "payment": _text(finance, "payment", 200),
        "reference": _text(finance, "reference", 120),
    }


def _check_follow_up(data: Mapping[str, Any], kind: str) -> dict[str, Any]:
    """A renewal or reactivation of an existing subscription: what is sold comes from it, the payment from `data`."""
    from . import subscriptions

    found = subscriptions.get(_text(data, "subscription", 40, required=True))
    if found is None:
        raise OrderError("There is no such subscription.", 400)
    if kind == "renew" and found.get("status") != "active":
        raise OrderError("Only an active subscription is renewed; reactivate one that ended.", 400)
    if kind == "reactivate" and found.get("status") != "ended":
        raise OrderError("Only a subscription that ended can be reactivated.", 400)
    return {
        "kind": kind,
        "renews": found["id"],
        "customer": found.get("customer") or "",
        "customer_name": _text(data, "customer_name", 120) or str(found.get("customer_name") or ""),
        "solution": str(found.get("solution") or ""),
        "product": "",
        "modules": list(found.get("modules") or []),
        "project": found["project"],
        "branch": found["branch"],
        "finance": _finance(data, str(found.get("term") or "monthly")),
    }


def check_new(data: Mapping[str, Any]) -> dict[str, Any]:
    """The fields of a new order, checked (OrderError 400 says what is wrong)."""
    from sudoo import accounts, projects, roles

    kind = data.get("kind") or "new"
    if kind not in KINDS:
        raise OrderError('The kind is "new", "renew" or "reactivate".', 400)
    if kind != "new":
        return _check_follow_up(data, kind)
    project_id = _text(data, "project", 40, required=True)
    project = projects.get(project_id)
    if project is None:
        raise OrderError("There is no such project.", 400)
    branch = _text(data, "branch", 200, required=True)
    known = {*projects.by_branch(project_id), *(project.get("branches") or {}), *(project.get("seen") or [])}
    if branch not in known:
        raise OrderError("The project has no such branch.", 400)
    modules = data.get("modules")
    if not isinstance(modules, list) or not modules or len(modules) > MAX_MODULES:
        raise OrderError(f"Give the sold modules: 1 to {MAX_MODULES} technical names.", 400)
    names: list[str] = []
    for module in modules:
        if not isinstance(module, str) or not MODULE_RE.match(module):
            raise OrderError("A module is its technical name, such as sale_custom.", 400)
        if module not in names:
            names.append(module)
    customer = _text(data, "customer", 64)
    if customer:
        account = accounts.get(customer)
        if account is None or str(account.get("role")) != roles.CLIENT:
            raise OrderError("The customer is the client account of the customer company's head.", 400)
    finance = _finance(data)
    return {
        "kind": "new",
        "customer": customer,
        "customer_name": _text(data, "customer_name", 120, required=True),
        "solution": _text(data, "solution", 120, required=True),
        "product": _text(data, "product", 64),
        "modules": names,
        "project": project_id,
        "branch": branch,
        "finance": finance,
    }


_CREATE = SharedLock("sales-orders-create")


def by_idempotency_key(key: str) -> Document | None:
    return next((o for o in storage().all(COLLECTION).values() if o.get("idempotency_key") == key), None)


def create_once(fields: Mapping[str, Any], by: str, source: str, key: str | None) -> tuple[Document, bool]:
    """(the order, True) when made now; (the order made earlier with the same Idempotency-Key, False) for a retried
    push. The check and the creation hold one lock, so two pushes at once make one order."""
    if not key:
        return create(fields, by, source), True
    if not IDEMPOTENCY_RE.match(key):
        raise OrderError("The Idempotency-Key is 1 to 100 letters, digits, dots, colons, hyphens or underscores.", 400)
    with _CREATE:
        earlier = by_idempotency_key(key)
        if earlier is not None:
            return earlier, False
        return create({**fields, "idempotency_key": key}, by, source), True


def create(fields: Mapping[str, Any], by: str, source: str = "panel") -> Document:
    """A new order waiting for the first layer."""
    order_id = secrets.token_urlsafe(9)
    now = time.time()
    first = team.layers()[0]
    order: Document = {
        **fields,
        "id": order_id,
        "created_at": now,
        "created_by": by,
        "source": source,
        "status": "pending",
        "layer": 0,
        "steps": [{"layer": first["id"], "layer_name": first["name"], "kind": first["kind"], "action": "submitted",
                   "by": by, "at": now, "reason": ""}],  # fmt: skip
        "version": 1,
    }
    storage().put(COLLECTION, order_id, order)
    audit.record(by, None, "order entered", detail=f"{fields['project']} {fields['branch']}: {order_id} "
                 f"{fields['solution']} for {fields['customer_name']}")  # fmt: skip
    return order


# ---------------------------------------------------------------- who sees what


def _kinds_seen(user: Mapping[str, Any], order: Mapping[str, Any]) -> set[str]:
    """The kinds of layer through which `user` sees `order` ("finance", "technical"), or {"all"}."""
    from sudoo.projects import access

    if "orders.manage" in access.role_permissions(user):
        return {"all"}
    mine = team.layers_of(str(user.get("name")))
    if not mine:
        return set()
    current = order.get("layer") if order.get("status") == "pending" else None
    chain = team.layers()
    current_id = chain[current]["id"] if isinstance(current, int) and 0 <= current < len(chain) else None
    decided = {step["layer"] for step in order.get("steps") or [] if step.get("action") in ("approved", "returned")}
    kinds: set[str] = set()
    for layer in mine:
        if layer["id"] != current_id and layer["id"] not in decided:
            continue
        if layer["kind"] == "technical":
            from sudoo import projects

            project = projects.get(str(order.get("project")))
            if project is None or not access.sees_project(user, project):
                continue
        kinds.add(layer["kind"])
    return kinds


def view(user: Mapping[str, Any], order: Mapping[str, Any]) -> dict[str, Any] | None:
    """What `user` may read of `order`, or None when they may not see it at all."""
    kinds = _kinds_seen(user, order)
    if not kinds:
        return None
    shown = {key: value for key, value in order.items() if key != "version"}
    shown["version"] = order.get("version", 1)
    if "all" in kinds:
        shown["view"] = "all"
        return shown
    if "technical" not in kinds:
        for key in TECHNICAL_FIELDS:
            shown.pop(key, None)
    if "finance" not in kinds:
        shown.pop("finance", None)
    shown["steps"] = [
        step if step.get("kind") in kinds else {**step, "reason": ""} for step in order.get("steps") or []
    ]
    shown["view"] = "finance" if kinds == {"finance"} else "technical" if kinds == {"technical"} else "all"
    return shown


def visible(user: Mapping[str, Any], status: str | None = None) -> list[dict[str, Any]]:
    found = []
    for order in all_orders():
        if status and order.get("status") != status:
            continue
        shown = view(user, order)
        if shown is not None:
            found.append(shown)
    return found


def waiting_for(user: Mapping[str, Any], order: Mapping[str, Any]) -> dict[str, Any] | None:
    """The layer the order waits for when `user` may answer for it now, else None."""
    if order.get("status") != "pending":
        return None
    chain = team.layers()
    index = order.get("layer")
    if not isinstance(index, int) or not 0 <= index < len(chain):
        return None
    layer = chain[index]
    name = str(user.get("name"))
    if layer not in team.layers_of(name):
        return None
    if layer["kind"] == "technical" and _kinds_seen(user, order) & {"technical", "all"} == set():
        return None
    return layer


# ---------------------------------------------------------------- decisions

_DECIDE = SharedLock("sales-orders-decide")


def _change(order_id: str, fn: Any) -> Document:
    result: list[Document] = []

    def apply(current: Document | None) -> Document | None:
        if current is None:
            raise OrderError("There is no such order.", 404)
        changed = fn(dict(current))
        changed["version"] = int(current.get("version", 1)) + 1
        result.append(changed)
        return changed

    with _DECIDE:
        storage().change(COLLECTION, order_id, apply)
    return result[0]


def decide(order_id: str, user: Mapping[str, Any], action: str, reason: str, version: int | None) -> Document:
    """Approve or return the order at the layer it waits for, as `user`. Raises OrderError: 404 when the user may
    not see it, 403 when it does not wait for one of their layers, 409 when it changed in the meantime (another
    answer came first: `version` is the one the person saw)."""
    if action not in ("approve", "return"):
        raise OrderError("Approve or return.", 400)
    if action == "return" and not reason.strip():
        raise OrderError("Say why the order goes back: the reason stays in its history.", 400)
    name = str(user.get("name"))
    chain = team.layers()

    def apply(order: Document) -> Document:
        if view(user, order) is None:
            raise OrderError("There is no such order.", 404)
        if version is not None and int(order.get("version", 1)) != version:
            raise OrderError("Someone else answered this order a moment ago. Look at it again.", 409)
        layer = waiting_for(user, order)
        if layer is None:
            if order.get("status") != "pending":
                raise OrderError("This order is not waiting for an approval.", 409)
            raise OrderError("This order waits for another layer.", 403)
        approved_before = any(s.get("action") == "approved" and s.get("by") == name for s in order.get("steps") or [])
        if action == "approve" and settings.orders_separate_approvers and approved_before:
            raise OrderError("You approved another layer of this order already: someone else approves this one.", 403)
        step = {"layer": layer["id"], "layer_name": layer["name"], "kind": layer["kind"],
                "action": "approved" if action == "approve" else "returned", "by": name, "at": time.time(),
                "reason": reason.strip()[:500]}  # fmt: skip
        order["steps"] = [*(order.get("steps") or []), step]
        if action == "return":
            order["status"] = "returned"
            order["layer"] = None
        elif int(order["layer"]) + 1 >= len(chain):
            order["status"] = "approved"
            order["layer"] = None
            order["approved_at"] = time.time()
        else:
            order["layer"] = int(order["layer"]) + 1
        return order

    changed = _change(order_id, apply)
    last = changed["steps"][-1]
    audit.record(name, None, f"order {last['action']}", detail=f"{changed['project']} {changed['branch']}: "
                 f"{order_id} at {last['layer_name']}" + (f": {last['reason']}" if last["reason"] else ""))  # fmt: skip
    return changed


def resubmit(order_id: str, by: str, note: str = "") -> Document:
    """A returned order goes back to the first layer (orders.manage)."""
    first = team.layers()[0]

    def apply(order: Document) -> Document:
        if order.get("status") != "returned":
            raise OrderError("Only a returned order can be sent again.", 409)
        order["status"] = "pending"
        order["layer"] = 0
        order["steps"] = [*(order.get("steps") or []), {"layer": first["id"], "layer_name": first["name"],
                          "kind": first["kind"], "action": "resubmitted", "by": by, "at": time.time(),
                          "reason": note.strip()[:500]}]  # fmt: skip
        return order

    changed = _change(order_id, apply)
    audit.record(by, None, "order sent again", detail=f"{changed['project']} {changed['branch']}: {order_id}")
    return changed


def cancel(order_id: str, by: str, reason: str) -> Document:
    if not reason.strip():
        raise OrderError("Say why the order is cancelled.", 400)

    def apply(order: Document) -> Document:
        if order.get("status") in ("installing", "installed", "completed", "cancelled"):
            raise OrderError("This order cannot be cancelled any more.", 409)
        order["status"] = "cancelled"
        order["layer"] = None
        order["steps"] = [*(order.get("steps") or []), {"layer": "", "layer_name": "", "kind": "", "action":
                          "cancelled", "by": by, "at": time.time(), "reason": reason.strip()[:500]}]  # fmt: skip
        return order

    changed = _change(order_id, apply)
    audit.record(by, None, "order cancelled", detail=f"{changed['project']} {changed['branch']}: {order_id}: {reason}")
    return changed


def mark(order_id: str, status: str, **values: Any) -> Document:
    """Record the installation's progress (install.py)."""

    def apply(order: Document) -> Document:
        order["status"] = status
        order.update(values)
        return order

    return _change(order_id, apply)


def claim_install(order_id: str, by: str) -> Document:
    """approved (or install_failed) -> installing, once: two starts at once start one installation."""

    def apply(order: Document) -> Document:
        if order.get("status") not in ("approved", "install_failed"):
            raise OrderError("Only an approved order is installed, once.", 409)
        order["status"] = "installing"
        order["install"] = {"by": by, "at": time.time()}
        return order

    return _change(order_id, apply)
