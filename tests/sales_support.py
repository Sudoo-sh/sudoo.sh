"""Shared setup of the selling tests (test_sales_*.py): people, a project with a branch, a client, a fake mailer."""

from __future__ import annotations

import time
from typing import Any

from flask import Flask
from flask.testing import FlaskClient

from conftest import sign_in
from sudoo import accounts, projects
from sudoo.storage import storage

PASSWORD = "plum-river-lantern-42-sales"
COLLECTIONS = ("sales_orders", "sales_team", "sales_demo_requests", "sales_subscriptions", "sales_suggestions",
               "sales_brand")  # fmt: skip

Client = tuple[FlaskClient, dict[str, str]]


class FakeMailer:
    ready = True

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    def send(self, to: str, subject: str, text: str, html: str | None = None, attachments: Any = None) -> None:
        self.sent.append({"to": to, "subject": subject, "text": text, "html": html, "attachments": attachments or []})


def wipe() -> None:
    for collection in COLLECTIONS:
        for key in list(storage().all(collection)):
            storage().delete(collection, key)


def person(name: str, role: str, email: str | None = None, **values: Any) -> str:
    """An account (made once per test session) with a known password."""
    if accounts.get(name) is None:
        accounts.create(name, role, PASSWORD, first_name=name.capitalize(), email=email or f"{name}@seller.example",
                        **values)  # fmt: skip
    return name


def signed_in(app: Flask, name: str) -> Client:
    """Signed in with the password; a client account too (clients sign in with an e-mailed code by default)."""
    from sudoo.config import live

    if (accounts.get(name) or {}).get("role") != "client":
        return sign_in(app, name, PASSWORD)
    before = live.overrides().get("client_sign_in_methods")
    live.change({"client_sign_in_methods": "password"})
    try:
        return sign_in(app, name, PASSWORD)
    finally:
        live.change({"client_sign_in_methods": before})


def project(repository: str = "Acme/Retail", branch: str = "main") -> str:
    found = projects.by_repository(repository)
    if found is None:
        found = projects.create(repository=repository, odoo_version="19.0", edition="community", origin="linked",
                                user="admin1")  # fmt: skip
    projects.record_branch(str(found["id"]), branch, stage="production")
    return str(found["id"])


def client_of(project_id: str, name: str) -> str:
    from sudoo.projects import clients

    person(name, "client", email=f"{name}@customer.example")
    clients.add_client(project_id, name, "admin1")
    return name


def wait_for(check: Any, seconds: float = 10) -> None:
    deadline = time.time() + seconds
    while time.time() < deadline:
        if check():
            return
        time.sleep(0.02)
    raise AssertionError("waited in vain")
