"""Orders of a customer and their approval chain (least privilege).

An order is what a customer bought: a Solution (its sold modules) for one branch of one of the company's projects,
with its commercial terms. It passes the approval layers of team.py in order: every finance layer (payment, terms)
first, then every technical layer (team lead, tech lead). Each layer approves, or returns the order with a reason;
nothing is installed before the last layer approved. Every step is in the order's history and in the audit log.

Storage "sales_orders", one document per order:

    id, created_at, created_by, source ("panel" | "api")
    customer        the client account of the customer company's head (projects/clients.py), or ""
    customer_name   the customer company, as people read it
    customer_email  the buyer's e-mail from the store, for staff to search by (the whole view only)
    solution        what was sold, as people read it; product: the Product's id when there is one
    modules         the technical names of the sold modules
    project, branch where they are installed
    finance         {"amount", "currency", "term": monthly | yearly | 2y | lifetime, "payment", "reference",
                    "updates": "stay" | "follow", "options": [the ids of the priced options chosen]}
                    payment "trial": a free trial of the store. It has nothing for finance to approve, so it starts
                    at the first technical layer; trial_ends_at is the end of its last day (finance.trial_days, else
                    SALES_TRIAL_DAYS), and its subscription ends then
    product, product_version  the Product sold (products/) and its version (an Odoo version); when `modules` is not given
                    the sold modules are the Product's, and installing adds the Product's code to the branch first
    kind            new (install the sold modules), renew (extend the subscription `renews`: a new term from its
                    old end), reactivate (reinstall what an ended subscription `renews` had, within its retention) or
                    update (a paid move of the subscription `renews` to a newer `product_version` of its Product)
    status          pending (waits for layer `layer`), returned (back to whoever entered it), approved (every layer
                    approved), installing, installed, install_failed, completed (a renewal or reactivation was
                    applied), cancelled
    ready_email_at  when the "Workspace ready" e-mail went to the customer (sales/notify.py), once
    idempotency_key the store's order id when the hub pushed it: the same key never makes a second order
    layer           the index of the layer it waits for (pending only)
    steps           [{"layer", "layer_name", "kind", "action", "by", "at", "reason"}], oldest first
    subscription    the subscription made when it was installed (subscriptions.py); panel_subscription() is the
                    one the hub's store knows the order by (this, or the one `renews` names)
    store_report    the last progress report sent to the hub's store for an order it pushed (store_report.py)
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
import threading
import time
from collections.abc import Mapping
from typing import Any

from sudoo import frameworks
from sudoo.config import settings
from sudoo.core import audit
from sudoo.core.shared import SharedLock
from sudoo.storage import Document, storage

from . import team

COLLECTION = "sales_orders"
STATUSES = (
    "pending",
    "returned",
    "approved",
    "waiting_capacity",
    "installing",
    "installed",
    "install_failed",
    "completed",
    "cancelled",
)
KINDS = ("new", "renew", "reactivate", "update")
FOLLOW_UPS = ("renew", "reactivate", "update")
TRIAL = "trial"
OPTION_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
MAX_OPTIONS = 20
VERSION_RE = re.compile(r"^(saas-)?\d{1,3}\.\d{1,2}$")
IDEMPOTENCY_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,100}$")
TERMS = ("monthly", "yearly", "2y", "lifetime")
UPDATES = ("stay", "follow")
MODULE_RE = re.compile(r"^[a-z0-9_]{1,64}$")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,40}$")
MAX_MODULES = 100
FINANCE_FIELDS = ("finance",)
TECHNICAL_FIELDS = ("modules", "project", "branch", "product", "instance", "install", "provision")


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


def _email(data: Mapping[str, Any]) -> str:
    """The customer's e-mail as the store sent it (lower case, one address), or "" when there is none."""
    value = _text(data, "customer_email", 254).lower()
    if value and (
        value.count("@") != 1 or any(c.isspace() for c in value) or value.startswith("@") or value.endswith("@")
    ):
        raise OrderError("customer_email must be one e-mail address.", 400)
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
    options = finance.get("options", [])
    if not isinstance(options, list) or len(options) > MAX_OPTIONS:
        raise OrderError(f"finance.options is a list of at most {MAX_OPTIONS} option ids.", 400)
    if not all(isinstance(option, str) and OPTION_RE.match(option) for option in options):
        raise OrderError("An option is its id: letters, digits, dots, colons, hyphens or underscores.", 400)
    payment = _text(finance, "payment", 200)
    found = {
        "amount": amount,
        "currency": _text(finance, "currency", 3).upper(),
        "term": term,
        "updates": updates,
        "payment": payment,
        "reference": _text(finance, "reference", 120),
        "options": list(dict.fromkeys(options)),
    }
    if payment == TRIAL:
        days = finance.get("trial_days", settings.sales_trial_days)
        if not isinstance(days, int) or isinstance(days, bool) or not 1 <= days <= 365:
            raise OrderError("finance.trial_days is a whole number of days, 1 to 365.", 400)
        found["trial_days"] = days
    return found


def is_trial(order: Mapping[str, Any]) -> bool:
    return (order.get("finance") or {}).get("payment") == TRIAL


def panel_subscription(order: Mapping[str, Any]) -> str | None:
    """The panel's subscription of the order, as the hub's store keeps it: the one made when it was installed, or
    the one a renewal, reactivation or update is for. None until there is one."""
    found = order.get("subscription") or (order.get("renews") if order.get("kind") in FOLLOW_UPS else None)
    return str(found) if found else None


def _project(value: str) -> Document | None:
    """A project by its id, else by its name (the store sends the customer's Workspace name)."""
    from sudoo import projects

    found = projects.get(value)
    if found is not None:
        return found
    wanted = projects.normal_name(value)  # names are unique, compared as projects.claim_name compares them
    matches = [p for p in projects.all_projects() if projects.normal_name(str(p.get("name") or "")) == wanted]
    return matches[0] if len(matches) == 1 else None


def _workspace_access(project: Mapping[str, Any], by: str, token_id: str = "") -> None:
    """Fail closed: a Workspace's project takes orders only from the connection that made it (an API token); the
    panel's own staff may still enter a renewal, reactivation or update for it. Checked before anything else is said
    about the project, so another connection learns nothing from the order of its checks."""
    from sudoo import projects

    if projects.is_workspace(project) and str(by).startswith("api:") and not _bound(project, token_id):
        raise OrderError("This Workspace belongs to another connection.", 403)


def _bound(project: Mapping[str, Any], token_id: str) -> bool:
    """The Workspace was made by this API token (its id, not its name: a new token with a revoked one's name is not it)."""
    return bool(token_id) and str(project.get("bound_token") or "") == token_id


def _workspace_target(
    data: Mapping[str, Any], by: str, token_id: str = ""
) -> tuple[Document | None, dict[str, Any], str]:
    """(the Workspace's project or None, what the first order will make, the order's Odoo version) for an order of
    the hub's store that names a `workspace_id` (the Workspace's immutable id). It makes nothing: the project is made
    by `materialize`, in the order's own creation, once every other check has passed. The project is found by that id
    only, never by a name; the first order (`create_project: true`) is from the Product's repository (the panel reads
    it from the Product; a `repository` the hub sends must be the same). OrderError 400/403/409 says what is wrong."""
    import uuid

    from sudoo import products, projects

    if not str(by).startswith("api:") or not token_id:
        raise OrderError("A Workspace's order comes from the store's connection (an API token).", 403)
    raw = _text(data, "workspace_id", 64)
    try:
        workspace_id = str(uuid.UUID(raw))
    except ValueError:
        raise OrderError("workspace_id is the Workspace's id (a UUID).", 400) from None
    found = projects.by_workspace(workspace_id)
    if found is not None and not _bound(found, token_id):
        raise OrderError("This Workspace belongs to another connection.", 403)
    given = _text(data, "project", 120)
    if found is not None and given and given != found["id"]:
        raise OrderError("That project is not this Workspace's project.", 409)
    if found is None and given:
        raise OrderError("This Workspace has no project here yet; the first order asks for one (create_project).", 409)
    product_id = _text(data, "product", 64, required=True)
    product = products.get(product_id)
    if product is None:
        raise OrderError(f"There is no Product {product_id!r}.", 400)
    offered = [str(v) for v in product.get("versions") or []]
    version = _text(data, "version", 20)
    if not version:
        if found is not None:
            version = str(found.get("odoo_version") or "")
        elif len(offered) == 1:
            version = offered[0]
        else:
            raise OrderError(
                f"Give the Product version of the order (it supports {', '.join(offered) or 'none'}).", 400
            )
    if version not in offered:
        raise OrderError(
            f"{product['name']} has no version {version} (it supports {', '.join(offered) or 'none'}).", 400
        )
    repository = str(product.get("repository") or "")
    if not repository:
        raise OrderError(f"{product['name']} has no repository: nothing to run a Workspace from.", 400)
    sent = _text(data, "repository", 200)
    if sent and sent.lower() != repository.lower():
        raise OrderError("The repository sent is not the Product's repository.", 409)
    if found is not None:
        code = found.get("code_source") or {}
        if str(code.get("product") or "") != product_id:
            raise OrderError("This Workspace runs another Product.", 409)
        return found, {}, version
    if data.get("create_project") is not True:
        raise OrderError("This Workspace has no project here: the first order sets create_project to true.", 400)
    name = _text(data, "project_name", 120) or _text(data, "customer_name", 120) or "workspace"
    spec = {"workspace_id": workspace_id, "name": name, "product": product_id, "repository": repository,
            "branch": products.repository_branch(product, version), "odoo_version": version,
            "customer_name": _text(data, "customer_name", 120)}  # fmt: skip
    return None, spec, version


def materialize(fields: dict[str, Any], by: str, token_id: str = "") -> None:
    """Make the Workspace's project a checked first order asks for (once; under the orders lock, with the order's
    creation) and name it in `fields`. A crash between the two leaves a project without an order, and the retried push
    finds it (same connection) and makes the order."""
    from sudoo import projects

    spec = fields.pop("workspace_new", None)
    if not spec:
        return
    made, new = projects.create_workspace(user=by, bound_token=token_id, **spec)
    if not _bound(made, token_id):
        raise OrderError("This Workspace belongs to another connection.", 403)  # lost a first-order race to another
    fields["project"] = str(made["id"])
    if new:
        audit.record(by, None, "workspace project created", detail=f"{made['id']}: Workspace {spec['workspace_id']}, "
                     f"{spec['product']} {spec['odoo_version']} from {spec['repository']} {spec['branch']}")  # fmt: skip


def product_modules(product_id: str, version: str) -> list[str]:
    """The sold modules of a Product for `version` (Odoo version), checked: OrderError 400 says what is wrong."""
    from sudoo import products

    product = products.get(product_id)
    if product is None:
        raise OrderError(f"There is no Product {product_id!r}.", 400)
    if version and version not in (product.get("versions") or []):
        supported = ", ".join(product.get("versions") or []) or "none"
        raise OrderError(f"{product['name']} has no version {version} (it supports {supported}).", 400)
    modules = [str(m) for m in product.get("modules") or [] if isinstance(m, str) and MODULE_RE.match(m)]
    if not modules:
        raise OrderError(f"{product['name']} lists no modules to install.", 400)
    return modules[:MAX_MODULES]


def _check_follow_up(data: Mapping[str, Any], kind: str, by: str = "api", token_id: str = "") -> dict[str, Any]:
    """A renewal or reactivation of an existing subscription: what is sold comes from it, the payment from `data`."""
    from . import subscriptions

    found = subscriptions.get(_text(data, "subscription", 40, required=True))
    if found is None:
        raise OrderError("There is no such subscription.", 400)
    from sudoo import projects

    owner = projects.get(str(found.get("project") or ""))
    if owner is not None:
        _workspace_access(
            owner, by, token_id
        )  # another connection's token never renews or updates a Workspace's subscription
    if kind == "renew" and found.get("status") != "active":
        raise OrderError("Only an active subscription is renewed; reactivate one that ended.", 400)
    if kind == "reactivate" and found.get("status") != "ended":
        raise OrderError("Only a subscription that ended can be reactivated.", 400)
    fields: dict[str, Any] = {
        "kind": kind,
        "renews": found["id"],
        "customer": found.get("customer") or "",
        "customer_name": _text(data, "customer_name", 120) or str(found.get("customer_name") or ""),
        "solution": str(found.get("solution") or ""),
        "product": str(found.get("product") or ""),
        "modules": list(found.get("modules") or []),
        "project": found["project"],
        "branch": found["branch"],
        "finance": _finance(data, str(found.get("term") or "monthly")),
    }
    if kind == "update":
        if found.get("status") != "active":
            raise OrderError("Only an active subscription is updated to a newer version.", 400)
        version = _text(data, "version", 20, required=True)
        if not VERSION_RE.match(version):
            raise OrderError("The version is a Product version such as 20.0.", 400)
        current = str(found.get("product_version") or "")
        if current and _version_key(version) <= _version_key(current):
            raise OrderError(f"The subscription has version {current} already; an update goes to a newer one.", 400)
        if fields["product"]:
            fields["modules"] = product_modules(fields["product"], version)
        fields["product_version"] = version
    if is_trial(fields):
        raise OrderError("A trial is a new order; a renewal, reactivation or update is paid.", 400)
    return fields


def _version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", version))


def check_new(data: Mapping[str, Any], by: str = "api", token_id: str = "") -> dict[str, Any]:
    """The fields of a new order, checked (OrderError 400 says what is wrong). `by`: who enters it."""
    from sudoo import accounts, projects, roles

    kind = data.get("kind") or "new"
    if kind not in KINDS:
        raise OrderError('The kind is "new", "renew", "reactivate" or "update".', 400)
    if kind not in ("new",):
        return _check_follow_up(data, kind, by, token_id)
    workspace_id = ""
    workspace_new: dict[str, Any] = {}
    if data.get("workspace_id") not in (None, ""):  # the hub's store: its Workspace's own project, by its id
        project, workspace_new, workspace_version = _workspace_target(data, by, token_id)
        if project is not None:
            workspace_id = str(project["workspace_id"])
            project_id, branch = str(project["id"]), next(iter(project.get("branches") or {}))
        else:  # the first order: the project is made with the order (materialize), nothing is made while checking
            workspace_id = workspace_new["workspace_id"]
            project, project_id, branch = {}, "", workspace_new["branch"]
    else:
        project = _project(_text(data, "project", 120, required=True))
        if project is None:
            raise OrderError("There is no such project.", 400)
        if projects.is_workspace(project):  # a Workspace's project is ordered into by its workspace_id only
            raise OrderError("That is a Workspace's project: an order for it names its workspace_id.", 409)
        project_id = str(project["id"])
        branch = _text(data, "branch", 200, required=True)
        workspace_version = ""
    if project:
        known = {*projects.by_branch(project_id), *(project.get("branches") or {}), *(project.get("seen") or [])}
        if branch not in known:
            raise OrderError("The project has no such branch.", 400)
    product = _text(data, "product", 64)
    version = workspace_version or _text(data, "version", 20) or projects.branch_version(project, branch)
    modules = data.get("modules")
    if not modules and product:  # the store sends the Product: its modules are the sold ones
        modules = product_modules(product, version)
    elif product:
        product_modules(product, version)  # it exists and has this version
    if not isinstance(modules, list) or not modules or len(modules) > MAX_MODULES:
        raise OrderError(f"Give the sold modules (1 to {MAX_MODULES} technical names) or the Product.", 400)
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
        **({"customer_email": email} if (email := _email(data)) else {}),
        "solution": _text(data, "solution", 120, required=True),
        "product": product,
        **({"product_version": version} if product else {}),
        "modules": names,
        "project": project_id,
        "branch": branch,
        **({"workspace_id": workspace_id} if workspace_id else {}),
        **({"workspace_new": workspace_new} if workspace_new else {}),
        "finance": finance,
    }


_CREATE = SharedLock("sales-orders-create")


def by_idempotency_key(key: str) -> Document | None:
    return next((o for o in storage().all(COLLECTION).values() if o.get("idempotency_key") == key), None)


def create_once(
    fields: Mapping[str, Any], by: str, source: str, key: str | None, token_id: str = "", staff: bool = False
) -> tuple[Document, bool]:
    """(the order, True) when made now; (the order made earlier with the same Idempotency-Key, False) for a retried
    push. The check and the creation hold one lock, so two pushes at once make one order."""

    if key and not IDEMPOTENCY_RE.match(key):
        raise OrderError("The Idempotency-Key is 1 to 100 letters, digits, dots, colons, hyphens or underscores.", 400)
    with _CREATE:
        if key:
            earlier = by_idempotency_key(key)
            if earlier is not None:
                # a replay answers only the caller that made the order: another connection's key collision gets
                # nothing of it (no id, no project), and its own order is not made either (the key is taken). An
                # a staff caller only (no token id, may manage orders); staff find such an order by its key with the
                # route GET /orders/by-key.
                owner = str(earlier.get("created_token") or "")
                if owner != token_id or (not owner and not staff):
                    raise OrderError("This Idempotency-Key is already used by another connection.", 409)
                return earlier, False
        # nobody pays first and is refused after: an order the store pushes was placed there, and the store takes none
        # while nothing new is offered (products/status.py settle_sales); one entered here is not paid yet
        not_offered = None if fields.get("store") or fields.get("kind", "new") != "new" else frameworks.not_offered()
        if not_offered:
            raise OrderError(not_offered, 409)
        made = dict(fields)
        materialize(made, by, token_id)  # the Workspace's first project, only now that the order is checked and new
        stamp = {"created_token": token_id} if token_id else {}
        return create({**made, **stamp, **({"idempotency_key": key} if key else {})}, by, source), True


def create(fields: Mapping[str, Any], by: str, source: str = "panel") -> Document:
    """A new order waiting for the first layer; a trial skips the finance layers (nothing to pay) and waits for the
    first technical one."""
    order_id = secrets.token_urlsafe(9)
    now = time.time()
    chain = team.layers()
    start = 0
    if is_trial(fields):
        start = next((i for i, layer in enumerate(chain) if layer["kind"] == "technical"), 0)
    first = chain[start]
    steps = [{"layer": first["id"], "layer_name": first["name"], "kind": first["kind"], "action": "submitted",
              "by": by, "at": now, "reason": ""}]  # fmt: skip
    extra: dict[str, Any] = {}
    if is_trial(fields):
        steps.append({"layer": "", "layer_name": "", "kind": "finance", "action": "skipped", "by": "system", "at": now,
                      "reason": "A free trial: nothing for finance to approve."})  # fmt: skip
        from . import subscriptions

        days = int((fields.get("finance") or {}).get("trial_days") or settings.sales_trial_days)
        extra["trial_ends_at"] = subscriptions.trial_end(now, days)
    order: Document = {
        **fields,
        **extra,
        "id": order_id,
        "created_at": now,
        "created_by": by,
        "source": source,
        "status": "pending",
        "layer": start,
        "steps": steps,
        "version": 1,
    }
    storage().put(COLLECTION, order_id, order)
    audit.record(by, None, "order entered", detail=f"{fields['project']} {fields['branch']}: {order_id} "
                 f"{fields['solution']} for {fields['customer_name']}")  # fmt: skip
    return order


# ---------------------------------------------------------------- who sees what


def _kinds_seen(user: Mapping[str, Any], order: Mapping[str, Any]) -> set[str]:
    """The kinds of layer through which `user` sees `order` ("finance", "technical"), or {"all"}."""
    from sudoo import projects
    from sudoo.projects import access

    if order.get("project"):  # an order of a project shut to the person is not theirs to see (closed by its client)
        shut_project = projects.get(str(order["project"]))
        if shut_project is not None and access.project_shut(user, shut_project, str(order.get("branch") or "") or None):
            return set()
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
            branch = str(order.get("branch") or "")
            seen = project is not None and (
                access.sees_branch(user, project, branch) if branch else access.sees_project(user, project)
            )
            if not seen:  # a restricted branch is seen only by the people its own rule names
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
    shown.pop("customer_email", None)  # a person's address: staff with the whole view only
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


def decide(
    order_id: str,
    user: Mapping[str, Any],
    action: str,
    reason: str,
    version: int | None,
    server: str = "",
    override: bool = False,
) -> Document:
    """Approve or return the order at the layer it waits for, as `user`. Raises OrderError: 404 when the user may
    not see it, 403 when it does not wait for one of their layers, 409 when it changed in the meantime (another
    answer came first: `version` is the one the person saw). `server` (and `override`, the "place it anyway" tick):
    where the instance goes, kept on the order when the person may choose (sales/placement.py)."""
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
        if action == "approve" and server:  # where the instance goes (sales/placement.py), checked before it counts
            from . import placement

            try:
                order["placement"] = placement.choose(order, user, layer, server, override)
            except placement.PlacementError as error:
                raise OrderError(str(error), error.status) from None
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
    if action == "approve" and server:
        from . import placement

        placement.audit_override(order_id, changed.get("placement") or {})
    if changed["status"] in ("approved", "returned"):
        tell_store(changed)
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
    tell_store(changed)
    audit.record(by, None, "order cancelled", detail=f"{changed['project']} {changed['branch']}: {order_id}: {reason}")
    return changed


def mark(order_id: str, status: str, **values: Any) -> Document:
    """Record the installation's progress (install.py); the store hears of it (store_report.py)."""

    def apply(order: Document) -> Document:
        order["status"] = status
        order.update(values)
        return order

    changed = _change(order_id, apply)
    tell_store(changed)
    return changed


def tell_store(order: Mapping[str, Any]) -> None:
    """Report an order the store pushed to the hub, in the background (a slow hub never holds a request or a job)."""
    from . import store_report

    if store_report.is_store_order(order):
        threading.Thread(target=store_report.report, args=(str(order["id"]),), daemon=True,
                         name=f"store-report-{order['id']}").start()  # fmt: skip


def claim_install(order_id: str, by: str) -> Document:
    """approved (or install_failed) -> installing, once: two starts at once start one installation."""

    def apply(order: Document) -> Document:
        if order.get("status") not in ("approved", "install_failed"):
            raise OrderError("Only an approved order is installed, once.", 409)
        order["status"] = "installing"
        order["install"] = {"by": by, "at": time.time()}
        return order

    return _change(order_id, apply)
