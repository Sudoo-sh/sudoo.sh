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
from sudoo.instances import odoo, store
from sudoo.products import apply as products_apply

from .. import validation as check
from ..security import log, require
from . import instances as instances_api
from . import projects as projects_api
from .resources import job_resource
from .responses import PREFIX, created, iso, no_content, ok

blueprint = Blueprint("products", __name__)


def _enabled() -> None:
    if not settings.products_enabled:
        abort(404, "Products are turned off on this panel (PRODUCTS_ENABLED).")


def product_resource(product: Mapping[str, Any], used: bool = False) -> dict[str, Any]:
    found = products.resource_fields(product)
    found["created_at"], found["changed_at"] = iso(found["created_at"]), iso(found["changed_at"])
    if used:
        found["used_by"] = products.users_of(str(product["id"]))
    return {**found, "links": {"self": f"{PREFIX}/products/{product['id']}"}}


def _meta() -> dict[str, Any]:
    return {
        "way": settings.products_module_way,
        "way_locked": settings.products_module_way_locked,
        "branch_pattern": settings.products_branch_pattern,
        "versions": odoo.versions(),
        "max": settings.products_max,
    }


def _product(product_id: str) -> dict[str, Any]:
    found = products.get(product_id)
    if found is None:
        abort(404, "This product does not exist.")
    return found


@blueprint.get("/products")
@require("instances.view")
def list_products() -> Response:
    _enabled()
    return ok([product_resource(p) for p in products.all_products()], meta=_meta())


@blueprint.post("/products")
@require("products.manage")
def create_product() -> Response:
    _enabled()
    try:
        product = products.create(check.body(), g.user["name"])
    except products.ProductError as error:
        log("product not created", ok=False, detail=str(error)[:300])
        abort(error.status, str(error))
    log("product created", detail=f"{product['id']}: {product['name']}, {product['repository']}, "
        f"{', '.join(product['versions'])}, {product['way']}"[:300])  # fmt: skip
    return created(product_resource(product, used=True), f"{PREFIX}/products/{product['id']}")


@blueprint.get("/products/<product_id>")
@require("instances.view")
def read_product(product_id: str) -> Response:
    _enabled()
    return ok(product_resource(_product(product_id), used=True), meta=_meta())


@blueprint.patch("/products/<product_id>")
@require("products.manage")
def change_product(product_id: str) -> Response:
    _enabled()
    _product(product_id)
    data = check.body()
    if not data:
        abort(400, f"Send one or more of: {', '.join(products.FIELDS)}.")
    try:
        product, changed = products.change(product_id, data, g.user["name"])
    except products.ProductError as error:
        log("product not changed", ok=False, detail=f"{product_id}: {error}"[:300])
        abort(error.status, str(error))
    if changed:
        log("product changed", detail=f"{product_id}: {', '.join(changed)}"[:300])
    return ok(product_resource(product, used=True), meta=_meta())


@blueprint.delete("/products/<product_id>")
@require("products.manage")
def delete_product(product_id: str) -> Response:
    _enabled()
    try:
        products.remove(product_id)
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
                **product_resource(product),
                "repository_branch": products.repository_branch(product, version),
                "instances": {name: product_id in ids for name, ids in instances.items()},
            }
        )
    available = [
        {
            "id": product["id"],
            "name": product["name"],
            "refusal": products.refusal(product, branch, stage, version),
        }
        for product in products.all_products()
        if product["id"] not in on_branch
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
    brings the instance to what the branch asks for when it runs)."""
    started = []
    for name in _instances(project_id, branch):
        job = jobs.start(name, "Apply products", "products", products_apply.apply, name, user=g.user["name"])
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


def _changed(project_id: str, branch: str, what: str, detail: str) -> Response:
    started = _apply(project_id, branch)
    log(what, detail=f"{project_id} {branch}: {detail}"[:300])
    events.publish("project", project_id)
    found = projects.get(project_id)
    if found is None:
        abort(404, "This project was deleted.")
    return ok({**branch_products_resource(found, branch), "jobs": started}, 202 if started else 200)


@blueprint.post("/projects/<project_id>/branches/<path:branch>/products")
def add_branch_product(project_id: str, branch: str) -> Response:
    _enabled()
    project, branch = _branch_project(project_id, branch, "projects.manage")
    product_id = check.text(check.body(), "product", max_length=40)
    product = products.get(product_id)
    if product is None:
        abort(404, "This product does not exist.")

    def allowed(current: Mapping[str, Any], added: list[str]) -> None:
        if not added:
            return
        refused = products.refusal(product, branch, projects.branch_stage(current, branch),
                                   projects.branch_version(current, branch))  # fmt: skip
        if refused:
            raise products.ProductError(refused, 409)

    try:
        _, added, _ = products.set_branch_products(
            project_id, branch, lambda before: [*before, product_id], g.user["name"], allowed
        )
    except (products.ProductError, projects.ProjectError) as error:
        log("product not added to a branch", ok=False, detail=f"{project_id} {branch}: {error}"[:300])
        abort(error.status, str(error))
    if not added:
        return ok({**branch_products_resource(projects.get(project_id) or project, branch), "jobs": []})
    return _changed(project_id, branch, "product added to a branch", f"{product['name']} ({product_id})")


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
