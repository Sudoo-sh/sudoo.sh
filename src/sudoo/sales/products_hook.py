"""The one place a demo booking asks for a demo Odoo instance made from a Product.

Products (a company's own sets of modules, products/) offer

    sudoo.products.create_demo_instance(product_id: str, *, request_id: str, user: str) -> str

which starts creating (as a job) a development instance of the Product's newest usable version, in the project of
its repository and on that version's branch, with the Product's modules and its starter data (else the sample data),
deleted after DEMO_INSTANCE_DAYS (products/demo.py has the rules), and returns its name; it raises ValueError with a
sentence for people when it cannot (the booking is then kept without an instance). Every instance belongs to a
project: the Product decides which.

A panel without the products module answers None here, and the API says demo instances are not available. Nothing
else in sales/ knows about Products.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable
from typing import Protocol


class DemoInstanceMaker(Protocol):
    def __call__(self, product_id: str, *, request_id: str, user: str) -> str: ...


def demo_instance_maker() -> DemoInstanceMaker | Callable[..., str] | None:
    """The Products feature's maker of demo instances, or None while the panel has none."""
    try:
        products = importlib.import_module("sudoo.products")
    except ImportError:
        return None
    maker = getattr(products, "create_demo_instance", None)
    return maker if callable(maker) else None


def available() -> bool:
    return demo_instance_maker() is not None
