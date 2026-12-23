"""Products: sets of Odoo modules from the company's repositories, defined by hand, and the products of each branch
(products/).

    GET    /api/v1/products                      every product; meta: the way new products get, whether it is locked,
                                                 the branch pattern and the Odoo versions offered
    POST   /api/v1/products                      {"name", "repository", "modules", "versions", "description"?,
                                                 "logo"?, "path"?, "branches"?, "way"?, "scope"?} -> 201
    GET    /api/v1/products/<id>                 one product, with the branches that use it
    PATCH  /api/v1/products/<id>                 any of the fields above, and "revision" (the one the change was
                                                 made from: 409 when someone changed the product meanwhile)
    DELETE /api/v1/products/<id>                 -> 204; 409 while a branch uses it
    GET    /api/v1/projects/<id>/branches/<branch>/products
                                                 the branch's products (with what each instance has), and the
                                                 products that can be added, or why not
    POST   /api/v1/projects/<id>/branches/<branch>/products
                                                 {"product"}: add one -> 202, the branch's products and the "Apply
                                                 products" job started on each of its instances (200 when the
                                                 branch has no instance)
    DELETE /api/v1/projects/<id>/branches/<branch>/products/<product>
                                                 remove one -> 202, the same
    POST   /api/v1/projects/<id>/branches/<branch>/products/apply
                                                 apply the branch's products again (after a failed job) -> 202

Reading needs instances.view (in the project, for a branch's products); creating, changing and deleting products
needs products.manage; adding and removing them on a branch needs projects.manage in the project and the branch (its
leads). Adding and removing start a rebuild of every instance of the branch: a backup first, then the code, the
modules and a restart (products/apply.py). PRODUCTS_ENABLED off: 404 for all but reading a branch's products. Every
change is audit-logged.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from flask import Blueprint, Response, abort, g

from sudoo import products, projects
from sudoo.config import settings
from sudoo.core import events, jobs
from sudoo.instances import capacity, odoo, store
from sudoo.premium import servers as premium_servers
from sudoo.products import apply as products_apply
from sudoo.products import catalog
from sudoo.products import status as product_status
from sudoo.projects import access
from sudoo.repos import github
from sudoo.sales import placement

from .. import validation as check
from ..security import can, log, refuse_repository, require
from . import instances as instances_api
from . import projects as projects_api
from .resources import job_resource
from .responses import PREFIX, created, iso, no_content, ok

blueprint = Blueprint("products", __name__)


def _enabled() -> None:
    if not settings.products_enabled:
        abort(404, "Products are turned off on this panel (PRODUCTS_ENABLED).")


def _hidden_use(used: Mapping[str, str]) -> bool:
    """Whether the branch that uses a product is shut to the caller (closed by its client)."""
    user = g.get("user")
    project = projects.get(used["project"])
    return bool(user and project and access.project_shut(user, project, used["branch"]))


def _installed(product_id: str) -> list[dict[str, Any]]:
    """Where the product is: every branch that has it, with the branch's project and instances (of every server)."""
    found = []
    index = projects.index()
    user = g.get("user")
    for used in products.users_of(product_id):
        project = projects.get(used["project"]) or {}
        if user and project and access.project_shut(user, project, used["branch"]):
            continue  # a branch shut to the caller (closed by its client) is not shown as using the product
        found.append({
            **used,
            "project_name": project.get("name") or used["project"],
            "stage": projects.branch_stage(project, used["branch"]) if project else "development",
            "instances": projects.by_branch(used["project"], index).get(used["branch"], []),
        })  # fmt: skip
    return found


def product_resource(product: Mapping[str, Any], detail: bool = False) -> dict[str, Any]:
    found = products.resource_fields(product)
    found["created_at"], found["changed_at"] = iso(found["created_at"]), iso(found["changed_at"])
    found["read_at"] = iso(found["read_at"])
    for version in found["checks"].values():
        version["at"] = iso(version["at"])
    found["used_by"] = _installed(str(product["id"]))
    if g.get("user") and access.repository_refusal(g.user, str(product["repository"])) is not None:
        found["repository"] = None  # REPOSITORIES_WITHOUT_PROJECT: the product, without telling where it comes from
    if detail:
        found["description_html"] = catalog.safe_markdown(found["long_description"])[: catalog.DESCRIPTION_HTML_MAX]
        found["description_html_ar"] = catalog.safe_markdown(found["long_description_ar"])[
            : catalog.DESCRIPTION_HTML_MAX
        ]
        found["changelog_html"] = catalog.changelog_html(dict(product))
    return {**found, "links": {"self": f"{PREFIX}/products/{product['id']}"}}


def _meta() -> dict[str, Any]:
    return {
        "way": settings.products_module_way,
        "way_locked": settings.products_module_way_locked,
        "branch_pattern": settings.products_branch_pattern,
        "versions": odoo.versions(),
        "max": settings.products_max,
        "checks_block_production": settings.products_checks_block_production,
        "may_sell": can("products.sell") and product_status.plan_refusal() is None,
    }


def _product(product_id: str) -> dict[str, Any]:
    """The product, when the caller may see it: a draft only for those who define products (404 for the others)."""
    found = products.get(product_id)
    if found is None or not _visible(found):
        abort(404, "This product does not exist.")
    return found


def _visible(product: Mapping[str, Any]) -> bool:
    return product_status.lifecycle(product) != "draft" or can("products.manage")


@blueprint.get("/products")
@require("instances.view")
def list_products() -> Response:
    _enabled()
    return ok([product_resource(p) for p in products.all_products() if _visible(p)], meta=_meta())


@blueprint.post("/products")
@require("products.manage")
def create_product() -> Response:
    _enabled()
    data = check.body()
    _refuse_its_repository(data)
    read = None
    try:
        if data.get("from_manifest") is True:
            read = _read_repository(data)
        product = products.create({k: v for k, v in data.items() if k not in ("from_manifest", "branch")},
                                  g.user["name"], read)  # fmt: skip
    except products.ProductError as error:
        log("product not created", ok=False, detail=str(error)[:300])
        abort(error.status, str(error))
    if read is not None:
        catalog.import_starter_data(product, g.user["name"])
    log("product created", detail=f"{product['id']}: {product['name']}, {product['repository']}, "
        f"{', '.join(product['versions'])}, {product['way']}"[:300])  # fmt: skip
    return created(product_resource(product, detail=True), f"{PREFIX}/products/{product['id']}")


def _refuse_its_repository(data: Mapping[str, Any]) -> None:
    """The repository a product is made from is the caller's to use (one that is no address is refused later)."""
    if github.repo_name(str(data.get("repository") or "")):
        refuse_repository(str(data["repository"]))


def _read_repository(data: Mapping[str, Any]) -> dict[str, Any]:
    """What a product made from its repository starts with: the manifest of its default branch (or "branch"), then
    every version branch it names, downloaded and checked. Raises ProductError."""
    repository = products._repository(data.get("repository"))
    branch = check.branch(check.text(data, "branch", max_length=100), required=False)
    address = f"https://github.com/{repository}"
    try:
        manifest = catalog.default_manifest(address, branch)
    except RuntimeError as error:
        raise products.ProductError(str(error), 422) from None
    fields = catalog.fields_of(manifest)
    draft = {"id": fields["slug"], "repository": repository, **fields}
    found = catalog.read(draft, [str(p["id"]) for p in products.all_products()] + [fields["slug"]])
    return {**found, "manifest": found["manifest"] or fields}


@blueprint.get("/products/<product_id>")
@require("instances.view")
def read_product(product_id: str) -> Response:
    _enabled()
    return ok(product_resource(_product(product_id), detail=True), meta=_meta())


@blueprint.post("/products/<product_id>/refresh")
@require("products.manage")
def refresh_product(product_id: str) -> Response:
    """Read the product's repository again: every version branch's manifest and checks (the "Checked" status)."""
    _enabled()
    _refuse_its_repository(_product(product_id))
    try:
        product, warnings = products.refresh(product_id, g.user["name"])
    except products.ProductError as error:
        abort(error.status, str(error))
    statuses = ", ".join(f"{v} {c['status']}" for v, c in sorted((product.get("checks") or {}).items()))
    log("product read from its repository", detail=f"{product_id}: {statuses or 'no versions'}"[:300])
    return ok(product_resource(product, detail=True), meta={**_meta(), "warnings": warnings})


@blueprint.put("/products/<product_id>/status")
@require("products.manage")
def change_status(product_id: str) -> Response:
    """{"status": "draft" | "active" | "archived", "reason"? (needed to archive), "revision"?}"""
    _enabled()
    _product(product_id)
    data = check.body()
    return _status_change(product_id, data, status=check.text(data, "status", max_length=20) or None)


@blueprint.put("/products/<product_id>/sales")
@require("products.sell")
def change_sales(product_id: str) -> Response:
    """{"sales_status": "not_for_sale" | "on_sale" | "paused", "reason"? (needed to pause), "pricing"?, "revision"?}"""
    _enabled()
    _product(product_id)
    data = check.body()
    return _status_change(product_id, data, sales_status=check.text(data, "sales_status", max_length=20) or None)


def _status_change(product_id: str, data: Mapping[str, Any], **wanted: Any) -> Response:
    try:
        product, entry = product_status.change(product_id, g.user["name"], reason=data.get("reason"),
                                               pricing=data.get("pricing"), revision=data.get("revision"),
                                               **wanted)  # fmt: skip
    except product_status.StatusError as error:
        what = "sales status" if "sales_status" in wanted else "status"
        log(f"product {what} not changed", ok=False, detail=f"{product_id}: {error}"[:300])
        abort(error.status, str(error))
    field = "sales status" if entry["field"] == "sales_status" else "status"
    reason = f" ({entry['reason']})" if entry["reason"] else ""
    log(f"product {field} changed", detail=f"{product_id}: {entry['from']} -> {entry['to']}{reason}"[:300])
    return ok(product_resource(product, detail=True), meta=_meta())


@blueprint.put("/products/<product_id>/pricing")
@require("products.sell")
def change_pricing(product_id: str) -> Response:
    """The selling options: {"pricing": {"currency", "terms", "update_policy", "options"}, "revision"?}."""
    _enabled()
    _product(product_id)
    data = check.body()
    try:
        product, _ = product_status.set_pricing(product_id, g.user["name"], data.get("pricing"), data.get("revision"))
    except product_status.StatusError as error:
        log("product selling options not changed", ok=False, detail=f"{product_id}: {error}"[:300])
        abort(error.status, str(error))
    pricing = product["pricing"]
    terms = ", ".join(f"{t} {v}" for t, v in pricing["terms"].items())
    log("product selling options changed", detail=f"{product_id}: {pricing['currency']} {terms}, "
        f"{pricing['update_policy']}, {len(pricing['options'])} option(s)"[:300])  # fmt: skip
    return ok(product_resource(product, detail=True), meta=_meta())


@blueprint.put("/products/<product_id>/servers")
@require("products.manage")
def pin_product_servers(product_id: str) -> Response:
    """The servers this Product's instances may go on: {"servers": [ids], "revision"?}; [] = any server. With a
    project pin too, only a server in both is offered (sales/placement.py)."""
    _enabled()
    _product(product_id)
    data = check.body()
    try:
        servers = placement.clean_pin(data.get("servers"), [item["id"] for item in premium_servers.choices()])
        product = products.set_pinned_servers(product_id, g.user["name"], servers, data.get("revision"))
    except placement.PlacementError as error:
        abort(error.status, str(error))
    except products.ProductError as error:
        log("product servers not changed", ok=False, detail=f"{product_id}: {error}"[:300])
        abort(error.status, str(error))
    log("product servers changed", detail=f"{product_id}: {', '.join(servers) or '(any)'}"[:300])
    return ok(product_resource(product, detail=True), meta=_meta())


@blueprint.get("/products/<product_id>/assets/<kind>")
@blueprint.get("/products/<product_id>/assets/<kind>/<int:index>")
@require("instances.view")
def product_asset(product_id: str, kind: str, index: int = 0) -> Response:
    """An image the product's manifest names (logo, banner, screenshot n), only when it is what it claims to be."""
    _enabled()
    found = catalog.asset(_product(product_id), kind, index)
    if found is None:
        abort(404, "The product has no such image.")
    data, mimetype = found
    # security.py adds the headers: nosniff, and for SVG a policy that runs no script and loads nothing
    return Response(data, mimetype=mimetype)


@blueprint.patch("/products/<product_id>")
@require("products.manage")
def change_product(product_id: str) -> Response:
    _enabled()
    _product(product_id)
    data = check.body()
    if not data:
        abort(400, f"Send one or more of: {', '.join(products.FIELDS)}.")
    _refuse_its_repository(data)
    try:
        product, changed = products.change(product_id, data, g.user["name"])
    except products.ProductError as error:
        log("product not changed", ok=False, detail=f"{product_id}: {error}"[:300])
        abort(error.status, str(error))
    if changed:
        log("product changed", detail=f"{product_id}: {', '.join(changed)}"[:300])
    return ok(product_resource(product, detail=True), meta=_meta())


@blueprint.delete("/products/<product_id>")
@require("products.manage")
def delete_product(product_id: str) -> Response:
    _enabled()
    try:
        products.remove(product_id, hide=_hidden_use)
    except products.ProductError as error:
        log("product not deleted", ok=False, detail=f"{product_id}: {error}"[:300])
        abort(error.status, str(error))
    log("product deleted", detail=product_id)
    return no_content()


# ---------------------------------------------------------------- a branch's products


def _instances(project_id: str, branch: str) -> list[str]:
    """The branch's instances on this server (the others get their products from their own server's agent)."""
    return [name for name in projects.by_branch(project_id).get(branch, []) if store.exists(name)]


def branch_products_resource(project: Mapping[str, Any], branch: str) -> dict[str, Any]:
    stage = projects.branch_stage(project, branch)
    version = projects.branch_version(project, branch)
    entry = (project.get("branches") or {}).get(branch) or {}
    on_branch = products.of_branch(project, branch)
    instances = {name: {e["id"] for e in products_apply.applied(name)} for name in _instances(project["id"], branch)}
    chosen = []
    for product_id in on_branch:
        product = products.get(product_id)
        if product is None:
            continue
        chosen.append(
            {
                **product_resource(product),  # its status too: an archived product stays, shown as archived
                "repository_branch": products.repository_branch(product, version),
                "instances": {name: product_id in ids for name, ids in instances.items()},
                # a newer version was read from its repository: "Apply again" takes it (never by itself)
                "update_available": any(
                    products_apply.update_available(name, product_id, products.plan_entry(product, version)["commit"])
                    for name in instances
                ),
            }
        )
    available = [
        {
            "id": product["id"],
            "name": product["name"],
            "refusal": products.refusal(product, branch, stage, version),
        }
        for product in products.all_products()
        if product["id"] not in on_branch and _visible(product)
    ]
    return {
        "project": project["id"],
        "branch": branch,
        "stage": stage,
        "odoo_version": version,
        "products": chosen,
        "available": available,
        "changed_by": entry.get("products_changed_by"),
        "changed_at": iso(entry.get("products_changed_at")),
        "links": {"self": f"{PREFIX}/projects/{project['id']}/branches/{branch}/products"},
    }


def _apply(project_id: str, branch: str) -> list[dict[str, Any]]:
    """Start "Apply products" on every instance of the branch (each runs after the jobs already queued on it, and
    brings the instance to what the branch asks for when it runs). It restarts the instance: it holds its running slot
    and is admitted by the running limits like a restart; an instance a limit keeps waiting gets its products from
    "Apply again" later."""
    started = []
    for name in _instances(project_id, branch):

        def apply_now(name: str = name) -> Any:
            return jobs.start(name, "Apply products", "products", products_apply.apply, name, user=g.user["name"],
                              holds_slot=True)  # fmt: skip

        job, _ = capacity.start_admitted(name, apply_now)
        if job is not None:
            started.append(job_resource(job))
    return started


def _branch_project(project_id: str, branch: str, permission: str) -> tuple[dict[str, Any], str]:
    project = projects_api._project(project_id)
    branch = projects_api._branch(branch)
    projects_api._refuse_unless(permission, project, f"{permission} products of {project_id} {branch}", branch)
    if permission != "instances.view":  # a change rebuilds the branch's instances
        instances_api.refuse_unlinked("changing a branch's products",
                                      f"products of {project_id} {branch} not changed (panel not linked)")  # fmt: skip
    return project, branch


@blueprint.get("/projects/<project_id>/branches/<path:branch>/products")
def read_branch_products(project_id: str, branch: str) -> Response:
    project, branch = _branch_project(project_id, branch, "instances.view")
    return ok(branch_products_resource(project, branch), meta={"enabled": settings.products_enabled})


def _changed(project_id: str, branch: str, what: str, detail: str, warnings: list[str] | None = None) -> Response:
    started = _apply(project_id, branch)
    log(what, detail=f"{project_id} {branch}: {detail}"[:300])
    events.publish("project", project_id)
    found = projects.get(project_id)
    if found is None:
        abort(404, "This project was deleted.")
    body = {**branch_products_resource(found, branch), "jobs": started, "warnings": warnings or []}
    return ok(body, 202 if started else 200)


@blueprint.post("/projects/<project_id>/branches/<path:branch>/products")
def add_branch_product(project_id: str, branch: str) -> Response:
    _enabled()
    project, branch = _branch_project(project_id, branch, "projects.manage")
    product_id = check.text(check.body(), "product", max_length=40)
    first = products.get(product_id)
    if first is None or not _visible(first):
        abort(404, "This product does not exist.")
    if product_status.lifecycle(first) != "active":
        abort(
            409, f"{first['name']} is {product_status.lifecycle(first)}: only an active product is added to branches."
        )
    try:  # the panel reads the product's repository when it is added: its manifest and "Checked" status now
        product, _ = products.refresh(product_id, g.user["name"])
    except products.ProductError as error:
        abort(error.status, str(error))
    warnings: list[str] = []

    def allowed(current: Mapping[str, Any], added: list[str]) -> None:
        if not added:
            return
        stage, version = projects.branch_stage(current, branch), projects.branch_version(current, branch)
        refused = (
            products.refusal(product, branch, stage, version) or products.check_refusal(product, version, stage)[0]
        )
        if refused:
            raise products.ProductError(refused, 409)
        warning = products.check_refusal(product, version, stage)[1]
        missing = [p for p in (product.get("depends") or {}).get("products") or []
                   if p not in products.of_branch(current, branch)]  # fmt: skip
        warnings[:] = [w for w in (warning,) if w] + (
            [f"{product['name']} needs the products {', '.join(missing)} on this branch too."] if missing else []
        )

    try:
        _, added, _ = products.set_branch_products(
            project_id, branch, lambda before: [*before, product_id], g.user["name"], allowed
        )
    except (products.ProductError, projects.ProjectError) as error:
        log("product not added to a branch", ok=False, detail=f"{project_id} {branch}: {error}"[:300])
        abort(error.status, str(error))
    if not added:
        return ok({**branch_products_resource(projects.get(project_id) or project, branch), "jobs": []})
    return _changed(project_id, branch, "product added to a branch", f"{product['name']} ({product_id})", warnings)


@blueprint.delete("/projects/<project_id>/branches/<path:branch>/products/<product_id>")
def remove_branch_product(project_id: str, branch: str, product_id: str) -> Response:
    _enabled()
    project, branch = _branch_project(project_id, branch, "projects.manage")
    try:
        _, _, removed = products.set_branch_products(
            project_id, branch, lambda before: [p for p in before if p != product_id], g.user["name"]
        )
    except (products.ProductError, projects.ProjectError) as error:
        abort(error.status, str(error))
    if not removed:
        abort(404, "This product is not on the branch.")
    return _changed(project_id, branch, "product removed from a branch", product_id)


@blueprint.post("/projects/<project_id>/branches/<path:branch>/products/apply")
def apply_branch_products(project_id: str, branch: str) -> Response:
    _enabled()
    _branch_project(project_id, branch, "projects.manage")
    if not _instances(project_id, branch):
        abort(404, f"{branch} has no instance to apply products to.")
    return _changed(project_id, branch, "products applied again", "every instance of the branch")
