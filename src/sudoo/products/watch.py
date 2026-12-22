"""New commits in a product's repository: the product is read and checked again by itself, and the people who define
products are told; nothing is applied to any branch (that stays a person's action: the branch's Products card shows
"new version available" and "Apply again" takes it).

Two ways in, the same as instances' updates (triggers/): a push GitHub sends (the webhook and the GitHub App's,
on_push), and the polling loop (poll: every product's version branches against the commits it was checked at). A read
runs in the background, one at a time per product (products.refresh holds its lock), and a failure only waits for the
next push or poll.
"""

from __future__ import annotations

import logging
import threading
from typing import Any

from sudoo.core.shared import SharedLock

from . import all_products, repository_branch

log = logging.getLogger(__name__)
_RUNNING: set[str] = set()
_RUNNING_LOCK = threading.Lock()
POLL_LOCK = SharedLock("products-poll")


def products_of(repository: str, branch: str | None = None) -> list[dict[str, Any]]:
    """The products of `repository` (owner/name, any case), and with `branch` only those that read it for a
    version."""
    wanted = repository.lower()
    found = []
    for product in all_products():
        if str(product.get("repository") or "").lower() != wanted:
            continue
        if branch is None or branch in {repository_branch(product, v) for v in product.get("versions") or []}:
            found.append(product)
    return found


def on_push(repository: str, branch: str) -> list[str]:
    """A push to `repository` `branch`: read again, in the background, every product that has a version there.
    Returns their ids."""
    found = products_of(repository, branch)
    for product in found:
        _read_later(str(product["id"]), f"a push to {branch}")
    return [str(p["id"]) for p in found]


def poll() -> list[str]:
    """Read again every product whose version branches moved on GitHub since they were checked (polling)."""
    from sudoo.triggers import arrivals  # late: triggers/ imports the instances package

    moved: list[str] = []
    with POLL_LOCK:
        for product in all_products():
            if not product.get("checks"):
                continue
            heads, _, error = arrivals.heads(f"https://github.com/{product['repository']}")
            if error:
                continue
            for version in product.get("versions") or []:
                checked = ((product.get("checks") or {}).get(version) or {}).get("commit") or ""
                head = heads.get(repository_branch(product, version), "")
                if head and checked and head != checked:
                    moved.append(str(product["id"]))
                    _read_later(str(product["id"]), "new commits on GitHub")
                    break
    return moved


def _read_later(product_id: str, why: str) -> None:
    with _RUNNING_LOCK:
        if product_id in _RUNNING:
            return
        _RUNNING.add(product_id)
    threading.Thread(target=_read, args=(product_id, why), daemon=True, name=f"product-{product_id}").start()


def _read(product_id: str, why: str) -> None:
    from sudoo import products

    try:
        before = products.get(product_id) or {}
        product, _ = products.refresh(product_id, "system")
        changed = sorted(
            version
            for version, found in (product.get("checks") or {}).items()
            if found.get("commit") != ((before.get("checks") or {}).get(version) or {}).get("commit")
        )
        if changed:
            tell(product, changed, why)
    except Exception:  # noqa: BLE001 - the next push or poll tries again; the server's log says why
        log.exception("reading product %s again failed", product_id)
    finally:
        with _RUNNING_LOCK:
            _RUNNING.discard(product_id)


def tell(product: dict[str, Any], versions: list[str], why: str) -> None:
    """Tell the people who define products (the bell and the alert e-mails of the administrators), and the audit log,
    that a product has a new version and how its checks went; nothing is applied."""
    from sudoo import alerts
    from sudoo.core import audit

    statuses = ", ".join(
        f"{v}: {(product.get('checks') or {}).get(v, {}).get('status', 'unchecked')}" for v in versions
    )
    audit.record("system", None, "product read again", detail=f"{product['id']}: {why}; {statuses}"[:300])
    alerts.send(
        alerts.Alert(
            type="product_update",
            title=f"New version of {product['name']}",
            text=f"{product['name']} has new commits ({why}) and was checked again: {statuses}. Branches that have "
            "it keep their version until someone applies the new one (Apply again on the branch's Products card).",
            path=f"/products/{product['id']}",
            severity="info",
            key=f"product_update:{product['id']}",
        )
    )
