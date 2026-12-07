"""Test helpers for the credential step-up: an enrolled authenticator app and the signed stamp a passed check leaves in
the session. The stamp is written into the test client's own cookie with the app's secret (what the panel itself does
after POST /credential-step-up); tests of the route itself pass the real check."""

from __future__ import annotations

import contextlib
import time
from collections.abc import Iterator
from typing import Any

from flask.testing import FlaskClient

from sudoo import accounts
from sudoo.core import vault

SECRET = "JBSWY3DPEHPK3PXP"


def enrol_totp(name: str) -> None:
    factors = dict(accounts.get(name).get("second_factors") or {})  # type: ignore[union-attr]
    factors["totp"] = {"secret": vault.encrypt(SECRET, f"totp:{name}"), "last_step": 0, "added": 1}
    accounts.update(name, second_factors=factors)


def grant_fresh(client: FlaskClient, name: str, *, age: float = 0.0) -> None:
    """A fresh second-factor stamp in this client's session (`age` seconds old)."""
    version = accounts.get(name)["session_version"]  # type: ignore[index]
    with client.session_transaction() as held:
        held["step_up"] = {
            "purpose": "sensitive",
            "user": name,
            "sid": held["sid"],
            "version": version,
            "method": "totp",
            "at": time.time() - age,
        }


def unconfirmed(client: FlaskClient) -> FlaskClient:
    """A session that has not confirmed: drop the stamp a finished sign-in leaves (web/signin.py), for tests of what a
    session without a fresh check may do."""
    with client.session_transaction() as held:
        held.pop("step_up", None)
    return client


def stamped(client: FlaskClient, name: str) -> Any:
    enrol_totp(name)
    grant_fresh(client, name)
    return client


ADMIN_PASSWORD = "plum-river-lantern-42"  # the shared super admin of tests/conftest.py


def authorized(client: FlaskClient, user: str, password: str, /, **body: Any) -> dict[str, Any]:
    """The proof the protection asks for on a grant or credential change: an enrolled authenticator, a fresh check in the
    session, and the account's own password in the body. Use it for the changes a test means to be allowed."""
    stamped(client, user)
    return {**body, "confirm_password": password}


@contextlib.contextmanager
def protection_off(reason: str) -> Iterator[None]:
    """For a test of other behaviour that is only reachable with PROTECT_INSTANCE_CREDENTIALS off (it is on by default).
    The reason is the point: say what this test is about that the protection would otherwise refuse."""
    from sudoo.config import live

    assert reason
    live.change({"protect_instance_credentials": False})
    try:
        yield
    finally:
        live.change({"protect_instance_credentials": None})
