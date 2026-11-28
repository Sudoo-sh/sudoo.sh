"""What the hub's store learns about a product the company sells, through the panel's signed hub calls
(hub/client.py). The store itself (the hub and the marketplace site) is built apart; this is the panel's side of the
contract, documented in docs/PANEL_API.md ("Products and the store"):

    PUT /api/v1/store/products/<id>/sales-status
        {"product": <id>, "sales_status": "on_sale" | "paused" | "not_for_sale", "reason", "pricing": {"currency",
         "terms": {"monthly" | "yearly" | "two_years" | "lifetime": price}, "update_policy": "current" | "follow",
         "options": [{"id", "name", "kind": "percent" | "fixed", "value"}]} | null, "name", "name_ar", "summary", "summary_ar", "versions", "checks": {version:
         status}, "repository", "changed_at"}
        the hub answers 200 once it has recorded the status; any other answer leaves the panel's status unchanged
    GET /api/v1/store/products/<id>/subscriptions
        {"active": <the customer subscriptions still running>}

Both need the panel to be linked to its account (its installation's identity signs every call). When the hub cannot
be reached, or refuses, StoreUnavailable says why, and the panel changes nothing.
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from typing import Any


class StoreUnavailable(Exception):
    """The store could not be told or asked; the message is meant for people."""


def _call(method: str, path: str, body: Any = None) -> Any:
    from sudoo.hub import client

    try:
        return client.request(method, path, body).data
    except client.HubRefused as error:
        raise StoreUnavailable(str(error)) from None
    except client.HubUnavailable as error:
        raise StoreUnavailable(str(error) or "the hub cannot be reached") from None


def publish(product: Mapping[str, Any], sales_status: str, reason: str) -> None:
    """Tell the store the product's new sales status (with what a store page shows). Raises StoreUnavailable."""
    checks = {version: (found or {}).get("status", "unchecked") for version, found in (product.get("checks") or
                                                                                       {}).items()}  # fmt: skip
    _call(
        "PUT",
        f"/api/v1/store/products/{product['id']}/sales-status",
        {
            "product": product["id"],
            "sales_status": sales_status,
            "reason": reason,
            "pricing": product.get("pricing"),
            "name": product.get("name"),
            "name_ar": product.get("name_ar") or "",
            "summary": product.get("description") or "",
            "summary_ar": product.get("summary_ar") or "",
            "versions": list(product.get("versions") or []),
            "checks": checks,
            "repository": product.get("repository"),
            "changed_at": round(time.time()),
        },
    )


def active_subscriptions(product_id: str) -> int:
    """How many customer subscriptions of the product are still running, as the store counts them. Raises
    StoreUnavailable."""
    found = _call("GET", f"/api/v1/store/products/{product_id}/subscriptions")
    active = (found or {}).get("active") if isinstance(found, dict) else None
    if isinstance(active, bool) or not isinstance(active, int) or active < 0:
        raise StoreUnavailable("the store's answer about subscriptions could not be read")
    return active
