"""The one place a demo booking asks for a demo Odoo instance made from a Product.

Products (a company's own sets of modules) are another part of the panel. When they are there, the products module
offers

    sudoo.products.create_demo_instance(product_id: str, *, request_id: str, user: str) -> str

which creates (as a job) an instance of the Product's project for the demo and returns its name; it raises
ValueError with a sentence for people when it cannot. Every instance belongs to a project: the Product decides which.

Until then demo_instance_maker() answers None, the API says demo instances are not available, and a booking is
made without one. Nothing else in sales/ knows about Products.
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
