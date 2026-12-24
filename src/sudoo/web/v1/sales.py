"""Selling's own settings in the panel (sales/): who is in each approval layer, the demo specialists and their working
hours, the leads of the Suggestions board, and the company's name and logo on customers' e-mails.

    GET  /api/v1/sales                  what the caller does in selling (their layers, specialist, lead), whether
                                        selling works now (the hub lease: on, grace, read_only, off) and, for
                                        those who manage them, the layers, specialists and leads (signed in)
    PUT  /api/v1/sales/layers           {"layers": [{"id", "name", "kind", "members"}]} (orders.manage)
    PUT  /api/v1/sales/specialists      {"specialists": [{"name", "hours"}]} (demos.manage)
    PUT  /api/v1/sales/leads            {"leads": [account]} (suggestions.manage)
    GET  /api/v1/company/brand          the company's name and whether it has a logo (orders.manage or demos.manage)
    PUT  /api/v1/company/brand          {"name", "logo": base64 PNG or JPEG, "remove_logo"} (orders.manage)
    GET  /api/v1/company/logo           the logo itself, without signing in (mail programs fetch it)

Every change is audit-logged.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, Response, abort, g

from sudoo import entitlements, frameworks, products
from sudoo.config import settings
from sudoo.products import status as product_status
from sudoo.projects import access
from sudoo.sales import brand, gate, orders, products_hook, team

from .. import validation as check
from ..security import log, refuse_unless, require
from .responses import iso, ok

blueprint = Blueprint("sales", __name__)


def refuse_while_read_only() -> None:
    """403 with the reason while selling cannot change anything (gate.py)."""
    refused = gate.refusal()
    if refused:
        abort(403, refused)


def _has(permission: str) -> bool:
    return permission in access.role_permissions(g.user)


@blueprint.get("/sales")
def overview() -> Response:
    name = str(g.user["name"])
    found = team.config()
    state = gate.state()
    data: dict[str, Any] = {
        "gate": {"state": state["state"], "until": iso(state["until"])},
        "show_selling": settings.sales_enabled and entitlements.current().selling is not False
        # nothing new can be sold, and nothing was: the pages would only be in the way
        and (frameworks.not_offered() is None or bool(products.all_products() or orders.all_orders())),
        # nothing new can be sold while new instances are switched off; whether the store knows it already
        "on_hold": {"store_told": not product_status.untold()} if frameworks.not_offered() else None,
        "me": {
            "layers": [
                {"id": layer["id"], "name": layer["name"], "kind": layer["kind"]} for layer in team.layers_of(name)
            ],
            "specialist": team.is_specialist(name),
            "lead": team.is_lead(name) or _has("suggestions.manage"),
        },
        "timezone": settings.timezone,
        "demo_instances": products_hook.available(),
        "suggestions": bool(settings.suggestions_enabled),
    }
    if _has("orders.manage"):
        data["layers"] = found["layers"]
    if _has("demos.manage"):
        data["specialists"] = found["specialists"]
        data["default_hours"] = settings.demo_working_hours
    if _has("suggestions.manage"):
        data["leads"] = found["leads"]
    return ok(data)


@blueprint.get("/sales/people")
def people() -> Response:
    """The company's own active accounts (never clients), for choosing layer members, specialists and leads."""
    if not any(_has(p) for p in ("orders.manage", "demos.manage", "suggestions.manage")):
        refuse_unless("orders.manage", "people of selling")
    from sudoo import account_pictures, accounts, roles

    found = [
        {
            "name": name,
            "display_name": accounts.display_name(name, account),
            "picture_url": account_pictures.address(name),
            "role": account.get("role"),
        }
        for name, account in sorted(accounts.all_users().items())
        if str(account.get("role")) != roles.CLIENT and not accounts.is_disabled(account)
    ]
    return ok(found)


@blueprint.put("/sales/layers")
@require("orders.manage")
def put_layers() -> Response:
    refuse_while_read_only()
    try:
        layers = team.check_layers(check.body().get("layers"))
    except ValueError as error:
        abort(400, str(error))
    team.save(g.user["name"], layers=layers)
    summary = "; ".join(f"{layer['name']} ({layer['kind']}): {', '.join(layer['members']) or '-'}" for layer in layers)
    log("order layers changed", detail=summary[:300])
    return ok(team.config()["layers"])


@blueprint.put("/sales/specialists")
@require("demos.manage")
def put_specialists() -> Response:
    refuse_while_read_only()
    try:
        specialists = team.check_specialists(check.body().get("specialists"))
    except ValueError as error:
        abort(400, str(error))
    team.save(g.user["name"], specialists=specialists)
    log("demo specialists changed", detail=", ".join(s["name"] for s in specialists)[:300] or "-")
    return ok(team.config()["specialists"])


@blueprint.put("/sales/leads")
@require("suggestions.manage")
def put_leads() -> Response:
    refuse_while_read_only()
    try:
        leads = team.check_leads(check.body().get("leads"))
    except ValueError as error:
        abort(400, str(error))
    team.save(g.user["name"], leads=leads)
    log("suggestion leads changed", detail=", ".join(leads)[:300] or "-")
    return ok(team.config()["leads"])


def _brand_resource() -> dict[str, Any]:
    found = brand.get()
    return {
        "name": found.get("name") or "",
        "logo": bool(found.get("logo")),
        "logo_url": f"{brand.LOGO_PATH}?v={found.get('digest')}" if found.get("logo") else None,
        "changed_by": found.get("changed_by"),
        "changed_at": iso(found.get("changed_at")),
    }


@blueprint.get("/company/brand")
def get_brand() -> Response:
    if not (_has("orders.manage") or _has("demos.manage")):
        refuse_unless("orders.manage", "company brand")
    return ok(_brand_resource())


@blueprint.put("/company/brand")
@require("orders.manage")
def put_brand() -> Response:
    data = check.body()
    company = check.text(data, "name", max_length=120) if "name" in data else None
    picture = data.get("logo")
    if picture is not None and not isinstance(picture, str):
        abort(400, "The logo is sent as base64 text.")
    if picture and len(picture) > brand.LOGO_MAX_BYTES * 4 // 3 + 8:
        abort(400, f"The logo may be at most {brand.LOGO_MAX_BYTES // 1024} KB.")
    try:
        brand.save(g.user["name"], company, picture or None, check.flag(data, "remove_logo"))
    except ValueError as error:
        abort(400, str(error))
    log("company brand changed", detail=("new logo" if picture else "logo removed" if data.get("remove_logo") else
                                         f"name: {company}")[:300])  # fmt: skip
    return ok(_brand_resource())


@blueprint.get("/company/logo")
def logo() -> Response:
    found = brand.logo()
    if found is None:
        abort(404, "The company has no logo.")
    data, media_type, _ = found
    response = Response(data, mimetype=media_type)
    response.headers["Cache-Control"] = "public, max-age=86400"
    response.headers["Content-Security-Policy"] = "default-src 'none'"
    return response
