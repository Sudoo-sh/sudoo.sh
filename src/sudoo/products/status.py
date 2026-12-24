"""The two statuses of a product, apart from each other: where it is in its life, and whether it is sold.

Lifecycle ("status"; products.manage changes it)
    draft       being prepared: only the people who define products see it, and it cannot be added to a branch
    active      usable inside the company: it can be added to branches
    archived    hidden from the catalog unless asked for, never added to a branch again; the branches that have it
                keep it, and their instances keep working (they show it as archived)

Sales ("sales_status"; only an active product of a panel on the Partner plan, with a valid hub lease; products.sell,
which only administrators have)
    not_for_sale  the default
    on_sale       published to the store: needs every version checked (passed, or passed with warnings) and its
                  selling options (set_pricing: a price per term, the update policy, priced options); the product
                  shows a "For sale" badge
    paused        no new sales or trials; existing customers keep what they have and keep receiving updates per their
                  terms

Moves between them, and why one is refused:

    draft -> active, archived -> active                     always
    active -> draft, archived -> draft                      only while no branch has the product
    any -> archived                                         a reason; never while it is on sale; while sales are
                                                            paused, only when no customer subscription is active
                                                            (PRODUCTS_ARCHIVE_NEEDS_NO_SUBSCRIPTIONS, asked of the hub)
    not_for_sale | paused -> on_sale                        active, checked, priced, Partner plan
    on_sale -> paused                                       a reason
    paused -> not_for_sale                                  no active customer subscription (the same setting)
    on_sale -> not_for_sale                                 never: pause the sales first

While new instances of what the products are made for are switched off (frameworks.not_offered), nothing new can be sold:
the store is told that every product on sale is paused, so nobody can pay for it, and told again once they are offered
(settle_sales; "store_held" on the product says what the store was told). The product stays "on_sale" here, and an order
the store took before is carried out like any other.

Every change of the sales status is sent to the hub first (store.publish: the store learns "on_sale", "paused" or
"not_for_sale"); when the hub cannot be reached, nothing changes. Changes of one product are made one at a time (a
lock per product, held from the check to the write, the hub call included): two administrators changing the status
at the same moment get one change each, the second judged on what the first left. Each change is kept in the
product's history (who, when, from, to, why) and in the audit log.
"""

from __future__ import annotations

import re
import time
from collections.abc import Mapping
from typing import Any

from sudoo import frameworks
from sudoo.config import settings
from sudoo.core import audit
from sudoo.core.shared import SharedLock
from sudoo.storage import Document, storage

LIFECYCLE = ("draft", "active", "archived")
SALES = ("not_for_sale", "on_sale", "paused")
TERMS = ("monthly", "yearly", "two_years", "lifetime")
UPDATE_POLICIES = ("current", "follow")
OPTIONS_MAX = 20
REASON_MAX = 300
HISTORY_KEPT = 100


class StatusError(Exception):
    def __init__(self, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.status = status


def lifecycle(product: Mapping[str, Any]) -> str:
    """A product's lifecycle status (one made before statuses were kept is active)."""
    found = product.get("status")
    return str(found) if found in LIFECYCLE else "active"


def sales(product: Mapping[str, Any]) -> str:
    found = product.get("sales_status")
    return str(found) if found in SALES else "not_for_sale"


def _for_the_store(product: Mapping[str, Any]) -> str:
    """The sales status the store is told: paused while nothing new can be made with what the product is for."""
    found = sales(product)
    return "paused" if found == "on_sale" and frameworks.not_offered() else found


def _told(product: Mapping[str, Any]) -> bool:
    return bool(product.get("store_held")) == (_for_the_store(product) == "paused")


def untold() -> list[Document]:
    """The products on sale the store has to be told about (settle_sales); none on a panel that cannot sell: the store
    sells nothing of it."""
    from sudoo import products

    found = [p for p in products.all_products() if sales(p) == "on_sale" and not _told(p)]
    return found if found and not plan_refusal() else []


def settle_sales() -> list[str]:
    """Tells the store about every product on sale that it does not have right after the switch of new instances was
    turned; the names of those it could not be told about (tried again by the timer of sales/)."""
    from sudoo import products

    from . import store

    waiting = []
    for product_id in [str(p["id"]) for p in untold()]:
        with _lock(product_id):
            product = products.get(product_id)
            if product is None or sales(product) != "on_sale" or _told(product):
                continue
            to = _for_the_store(product)
            reason = (
                "Nothing new is made with it on this panel now" if to == "paused" else "Offered again on this panel"
            )
            try:
                store.publish(product, to, reason)
            except store.StoreUnavailable:
                waiting.append(str(product["name"]))
                continue
            with products.LOCK:
                stored = products.get(product_id)
                if stored is not None:
                    storage().put(products.COLLECTION, product_id, {**stored, "store_held": to == "paused"})
            audit.record("system", None, "product sales told to the store", detail=f"{product_id}: {to}")
    return waiting


def _lock(product_id: str) -> SharedLock:
    return SharedLock(f"product-status-{product_id}")


def _reason(value: Any, needed: bool, what: str) -> str:
    reason = value.strip() if isinstance(value, str) else ""
    if needed and len(reason) < 5:
        raise StatusError(f"Say why {what} (a reason of at least 5 characters).", 400)
    if len(reason) > REASON_MAX or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", reason):
        raise StatusError(f"reason: at most {REASON_MAX} characters of text.", 400)
    return reason


def clean_pricing(raw: Any) -> dict[str, Any]:
    """Selling options: {"currency" (ISO code), "terms": {term: price} for any of monthly, yearly, two_years and
    lifetime (one at least, each its own price), "update_policy": "current" (customers stay on the version they
    bought) or "follow" (they follow new versions), "options": [{"id", "name", "kind": "percent" (of the term's price)
    or "fixed", "value"}]}. Raises StatusError."""
    if not isinstance(raw, dict) or set(raw) - {"currency", "terms", "update_policy", "options"}:
        raise StatusError('pricing: {"currency", "terms", "update_policy", "options"}.', 400)
    currency = raw.get("currency")
    if not isinstance(currency, str) or not re.fullmatch(r"[A-Z]{3}", currency):
        raise StatusError("pricing.currency: a three-letter code such as USD.", 400)
    terms = raw.get("terms")
    if not isinstance(terms, dict) or not terms or set(terms) - set(TERMS):
        raise StatusError(f"pricing.terms: a price for one or more of {', '.join(TERMS)}.", 400)
    prices = {term: _amount(terms[term], f"pricing.terms.{term}") for term in TERMS if term in terms}
    policy = raw.get("update_policy", "follow")
    if policy not in UPDATE_POLICIES:
        raise StatusError(f"pricing.update_policy: {' or '.join(UPDATE_POLICIES)}.", 400)
    options = raw.get("options") or []
    if not isinstance(options, list) or len(options) > OPTIONS_MAX:
        raise StatusError(f"pricing.options: at most {OPTIONS_MAX}.", 400)
    cleaned: list[dict[str, Any]] = []
    for index, option in enumerate(options):
        where = f"pricing.options[{index + 1}]"
        if not isinstance(option, dict) or set(option) - {"id", "name", "kind", "value"}:
            raise StatusError(f'{where}: {{"id", "name", "kind", "value"}}.', 400)
        option_id, name = option.get("id"), option.get("name")
        if not isinstance(option_id, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}", option_id):
            raise StatusError(f"{where}.id: lower-case letters, digits and hyphens.", 400)
        if option_id in {o["id"] for o in cleaned}:
            raise StatusError(f"{where}.id: {option_id} is there already.", 400)
        if not isinstance(name, str) or not 0 < len(name.strip()) <= 60:
            raise StatusError(f"{where}.name: text of at most 60 characters.", 400)
        if option.get("kind") not in ("percent", "fixed"):
            raise StatusError(f"{where}.kind: percent (of the base price) or fixed.", 400)
        value = _amount(option.get("value"), f"{where}.value")
        if option["kind"] == "percent" and value > 1000:
            raise StatusError(f"{where}.value: a percent of at most 1000.", 400)
        cleaned.append({"id": option_id, "name": name.strip(), "kind": option["kind"], "value": value})
    return {"currency": currency, "terms": prices, "update_policy": policy, "options": cleaned}


def _amount(value: Any, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not 0 < value <= 10**7:
        raise StatusError(f"{where}: a number above 0.", 400)
    if round(float(value), 2) != float(value):
        raise StatusError(f"{where}: at most two decimals.", 400)
    return float(value)


def plan_refusal() -> str | None:
    """Why this panel cannot sell (only the Partner plan, with a valid lease from the hub), or None."""
    from sudoo import entitlements

    found = entitlements.current()
    if found.plan != "partner":
        return "Only panels on the Partner plan sell products. " + entitlements.upsell("")
    if not found.linked or found.source not in ("hub", "grace"):
        return "Selling needs a valid link to your Sudoo.sh account (the hub's lease); the panel has none now."
    return None


def _subscriptions_refusal(product: Mapping[str, Any], what: str) -> str | None:
    if not settings.products_archive_needs_no_subscriptions:
        return None
    from . import store

    try:
        active = store.active_subscriptions(str(product["id"]))
    except store.StoreUnavailable as error:
        return f"Cannot {what} now: the panel could not ask the store about customer subscriptions ({error})."
    if active:
        return (
            f"{product['name']} still has {active} active customer subscription(s); {what} is possible once they "
            "have ended (PRODUCTS_ARCHIVE_NEEDS_NO_SUBSCRIPTIONS)."
        )
    return None


def _check_lifecycle(product: Mapping[str, Any], to: str, reason: str) -> None:
    from sudoo import products

    before = lifecycle(product)
    if to == before:
        raise StatusError(f"{product['name']} is {to} already.")
    if to == "draft" and products.users_of(str(product["id"])):
        raise StatusError(f"{product['name']} is on branches: remove it from them before it goes back to draft.")
    if to in ("draft", "archived"):
        if sales(product) == "on_sale":
            raise StatusError(f"{product['name']} is on sale: pause its sales first.")
        if sales(product) == "paused":
            refused = _subscriptions_refusal(product, "archiving it" if to == "archived" else "moving it to draft")
            if refused:
                raise StatusError(refused)


def _check_sales(product: Mapping[str, Any], to: str, pricing: dict[str, Any] | None) -> None:
    before = sales(product)
    if to == before:
        raise StatusError(f"{product['name']} is {to.replace('_', ' ')} already.")
    if lifecycle(product) != "active":
        raise StatusError(f"Only an active product is sold; {product['name']} is {lifecycle(product)}.")
    refused = plan_refusal()
    if refused:
        raise StatusError(refused, 403)
    if to == "on_sale":
        not_offered = frameworks.not_offered()
        if not_offered:
            raise StatusError(not_offered)
        checks = product.get("checks") or {}
        bad = [
            v for v in product.get("versions") or [] if (checks.get(v) or {}).get("status") not in ("passed", "warning")
        ]
        if bad:
            raise StatusError(f"Every version must pass its checks before it is sold; not yet: {', '.join(bad)}. "
                              "Update it from its repository.")  # fmt: skip
        if not (pricing or product.get("pricing")):
            raise StatusError("A product on sale needs its selling options: a price for one term at least.", 400)
    if to == "not_for_sale":
        if before == "on_sale":
            raise StatusError("Pause the sales first; existing customers keep what they have.")
        refused = _subscriptions_refusal(product, "taking it off the store")
        if refused:
            raise StatusError(refused)


def change(
    product_id: str, user: str, *, status: str | None = None, sales_status: str | None = None, reason: Any = None,
    pricing: Any = None, revision: Any = None,
) -> tuple[Document, dict[str, Any]]:  # fmt: skip
    """Move a product to another lifecycle `status` or `sales_status` (one at a time). Returns the product and the
    history entry. Raises StatusError."""
    from sudoo import products

    if (status is None) == (sales_status is None):
        raise StatusError('Send "status" or "sales_status".', 400)
    if status is not None and status not in LIFECYCLE:
        raise StatusError(f"status: {', '.join(LIFECYCLE)}.", 400)
    if sales_status is not None and sales_status not in SALES:
        raise StatusError(f"sales_status: {', '.join(SALES)}.", 400)
    new_pricing = clean_pricing(pricing) if pricing is not None else None
    with _lock(product_id):  # the check, the hub and the write: one change of this product at a time
        product = products.get(product_id)
        if product is None:
            raise StatusError("This product does not exist.", 404)
        if revision is not None and revision != product.get("revision"):
            raise StatusError(f"{product['name']} was changed by {product.get('changed_by') or 'someone'} meanwhile. "
                              "Reload it and try again.")  # fmt: skip
        if status is not None:
            text = _reason(reason, status == "archived", "it is archived")
            _check_lifecycle(product, status, text)
            entry: dict[str, Any] = {"field": "status", "from": lifecycle(product), "to": status}
        else:
            assert sales_status is not None
            text = _reason(reason, sales_status == "paused", "its sales are paused")
            _check_sales(product, sales_status, new_pricing)
            entry = {"field": "sales_status", "from": sales(product), "to": sales_status}
            from . import store

            try:
                store.publish({**product, **({"pricing": new_pricing} if new_pricing else {})}, sales_status, text)
            except store.StoreUnavailable as error:
                raise StatusError(f"The store could not be told ({error}); nothing changed.", 503) from None
        entry |= {"by": user, "at": round(time.time()), "reason": text}

        def update(found: Document | None) -> Document:
            if found is None:
                raise StatusError("This product was deleted meanwhile.", 404)
            if status == "draft" and products.users_of(product_id):  # added to a branch since the check above
                raise StatusError(f"{found['name']} is on branches: remove it from them before it goes back to draft.")
            values: dict[str, Any] = (
                {"status": status} if status is not None else {"sales_status": sales_status, "store_held": False}
            )
            if new_pricing:
                values["pricing"] = new_pricing
            return {
                **found,
                **values,
                "history": [*(found.get("history") or []), entry][-HISTORY_KEPT:],
                "revision": int(found.get("revision") or 0) + 1,
                "changed_at": entry["at"],
                "changed_by": user,
            }

        with products.LOCK:
            stored = storage().change(products.COLLECTION, product_id, update)
    assert stored is not None
    return stored, entry


def set_pricing(product_id: str, user: str, pricing: Any, revision: Any = None) -> tuple[Document, dict[str, Any]]:
    """Change the selling options (clean_pricing). On sale, the store is told first (503 and nothing changed when it
    cannot be); kept in the history. Raises StatusError."""
    from sudoo import products

    cleaned = clean_pricing(pricing)
    with _lock(product_id):
        product = products.get(product_id)
        if product is None:
            raise StatusError("This product does not exist.", 404)
        if revision is not None and revision != product.get("revision"):
            raise StatusError(f"{product['name']} was changed by {product.get('changed_by') or 'someone'} meanwhile. "
                              "Reload it and try again.")  # fmt: skip
        refused = plan_refusal()
        if refused:
            raise StatusError(refused, 403)
        held: dict[str, Any] = {}
        if sales(product) == "on_sale":
            from . import store

            try:
                told = _for_the_store(product)
                store.publish({**product, "pricing": cleaned}, told, "selling options changed")
                held = {"store_held": told == "paused"}
            except store.StoreUnavailable as error:
                raise StatusError(f"The store could not be told ({error}); nothing changed.", 503) from None
        entry: dict[str, Any] = {"field": "pricing", "from": "", "to": "", "by": user, "at": round(time.time()),
                                 "reason": "selling options changed"}  # fmt: skip

        def update(found: Document | None) -> Document:
            if found is None:
                raise StatusError("This product was deleted meanwhile.", 404)
            return {**found, **held, "pricing": cleaned, "history": [*(found.get("history") or []), entry][-HISTORY_KEPT:],
                    "revision": int(found.get("revision") or 0) + 1, "changed_at": entry["at"],
                    "changed_by": user}  # fmt: skip

        with products.LOCK:
            stored = storage().change(products.COLLECTION, product_id, update)
    assert stored is not None
    return stored, entry
