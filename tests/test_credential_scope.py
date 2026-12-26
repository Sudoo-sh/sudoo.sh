"""The account, role and settings paths that go around the credential check: each needs an enrolled second factor and
a valid "Confirm it's you" window of this session (the caller's password alone is never enough), and a refused request
changes nothing. A secret
read needs an enrolled second factor (no password-only read). Private proposal for review: not an enabled policy."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from typing import Any

import pytest
from flask.testing import FlaskClient
from tests import test_credential_step_up as base
from tests.credential_helpers import enrol_totp, grant_fresh, stamped, unconfirmed

from sudoo import accounts, roles
from sudoo.config import live, settings
from sudoo.core import audit
from sudoo.web import credential_gate, step_up

Client = tuple[FlaskClient, dict[str, str]]
PASSWORD = "plum-river-lantern-42"
ADMIN = "admin1"
NO_FACTOR = "Set up an authenticator to view instance passwords."


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    yield
    live.change(dict.fromkeys(live.overrides()))
    accounts.THROTTLE.clear()
    accounts.update(ADMIN, second_factors={}, recovery_codes=None)


def _victim(role: str = "developer") -> str:
    name = f"v{time.time_ns() % 10**10}"
    accounts.create(name, role, "orchid-pebble-summit-73", email=f"{name}@example.com")
    return name


# ---------------------------------------------------------------- B: a secret read needs an enrolled factor


@pytest.mark.parametrize("route", ["admin-password/reveal", "master-password/reveal", "admin-password/rotate"])
def test_a_read_or_rotation_without_an_enrolled_factor_is_refused_with_the_setup_message(
    admin: Client, route: str
) -> None:
    client, headers = admin
    base._make("own-a")
    base._seal("own-a", "the-own-value")
    answer = client.post(
        f"/api/v1/instances/own-a/{route}", json={"password": PASSWORD, "reason": "restore"}, headers=headers
    )
    assert answer.status_code == 403 and answer.get_json()["detail"] == NO_FACTOR
    assert "the-own-value" not in answer.get_data(as_text=True)
    assert credential_gate.FACTOR_NEEDED == NO_FACTOR


def test_the_check_is_open_to_any_person_with_a_factor_not_only_the_credentials_permission(app: Any) -> None:
    from conftest import sign_in

    name = _victim("viewer")
    assert "instances.credentials" not in roles.permissions("viewer")
    accounts.update(name, must_change_password=False)
    client, headers = sign_in(app, name, "orchid-pebble-summit-73")
    enrol_totp(name)  # set up after the sign-in: the session is already open
    import time

    from tests.credential_helpers import SECRET

    from sudoo.auth import totp

    code = totp.code_at(SECRET, int(time.time() // 30))
    answer = client.post(
        "/api/v1/credential-step-up",
        json={"method": "totp", "code": code, "password": "orchid-pebble-summit-73"},
        headers=headers,
    )
    assert answer.status_code == 200, answer.get_json()


# ---------------------------------------------------------------- A: other accounts


def test_resetting_another_accounts_password_needs_a_factor_and_the_confirmation_window(admin: Client) -> None:
    client, headers = admin
    target = _victim()
    url = f"/api/v1/users/{target}/password"
    before = accounts.get(target)["hash"]  # type: ignore[index]
    no_factor = client.post(url, json={"confirm_password": PASSWORD}, headers=headers)
    assert no_factor.status_code == 403 and no_factor.get_json()["code"] == "second_factor_required"
    enrol_totp(ADMIN)
    refused = client.post(url, json={"confirm_password": PASSWORD}, headers=headers)  # the password is not enough
    assert refused.status_code == 403 and refused.get_json()["code"] == "confirm_required"
    assert accounts.get(target)["hash"] == before  # type: ignore[index]
    grant_fresh(client, ADMIN)
    # "password" is still the NEW password of the other account: it is not read as the caller's
    assert client.post(url, json={"password": "x"}, headers=headers).status_code == 400
    assert accounts.get(target)["hash"] == before  # type: ignore[index]
    done = client.post(url, json={}, headers=headers)  # inside the window: nothing more is asked
    assert done.status_code == 200 and accounts.get(target)["hash"] != before  # type: ignore[index]
    text = json.dumps(audit.latest(40), default=str)
    assert PASSWORD not in text and "confirm_password" not in text


def test_resetting_another_accounts_factors_is_guarded_and_a_refusal_changes_nothing(admin: Client) -> None:
    client, headers = admin
    target = _victim()
    enrol_totp(target)
    url = f"/api/v1/users/{target}/second-factors"
    assert client.delete(url, json={"confirm_password": PASSWORD}, headers=headers).status_code == 403
    enrol_totp(ADMIN)
    refused = client.delete(url, json={"confirm_password": PASSWORD}, headers=headers)
    assert refused.status_code == 403 and refused.get_json()["code"] == "confirm_required"
    assert "totp" in accounts.get(target)["second_factors"]  # type: ignore[index]
    grant_fresh(client, ADMIN)
    assert client.delete(url, headers=headers).status_code == 204
    assert not accounts.get(target).get("second_factors")  # type: ignore[union-attr]


def test_a_stamp_from_another_session_or_too_old_does_not_pass(admin: Client) -> None:
    client, headers = admin
    target = _victim()
    enrol_totp(ADMIN)
    grant_fresh(client, ADMIN, age=step_up.window() + 30)
    url = f"/api/v1/users/{target}/password"
    assert client.post(url, json={"confirm_password": PASSWORD}, headers=headers).status_code == 403


def test_creating_an_account_whose_role_carries_the_credentials_permission_is_guarded(admin: Client) -> None:
    client, headers = admin
    body = {
        "role": "maintainer",
        "email": "new-maint@example.com",
        "name": "new-maint",
        "password": "orchid-pebble-summit-73",
    }
    assert client.post("/api/v1/users", json=body, headers=headers).status_code == 403
    assert accounts.get("new-maint") is None
    enrol_totp(ADMIN)
    refused = client.post("/api/v1/users", json={**body, "confirm_password": PASSWORD}, headers=headers)
    assert refused.status_code == 403 and refused.get_json()["code"] == "confirm_required"
    assert accounts.get("new-maint") is None
    grant_fresh(client, ADMIN)
    ok = client.post("/api/v1/users", json=body, headers=headers)
    assert ok.status_code == 201, ok.get_json()
    assert PASSWORD not in json.dumps(audit.latest(40), default=str)


def test_an_account_without_the_credentials_permission_needs_no_extra_check(admin: Client) -> None:
    client, headers = admin
    body = {
        "role": "developer",
        "email": "new-dev@example.com",
        "name": "new-dev",
        "password": "orchid-pebble-summit-73",
    }
    assert "instances.credentials" not in roles.permissions("developer")
    assert client.post("/api/v1/users", json=body, headers=headers).status_code == 201


def test_a_role_change_is_guarded_only_when_it_gains_the_permission_by_comparing_permissions(admin: Client) -> None:
    client, headers = admin
    target = _victim("developer")
    url = f"/api/v1/users/{target}"
    assert client.patch(url, json={"role": "viewer"}, headers=headers).status_code == 200  # loses nothing it had
    assert client.patch(url, json={"role": "maintainer"}, headers=headers).status_code == 403  # gains it
    assert accounts.get(target)["role"] == "viewer"  # type: ignore[index]
    enrol_totp(ADMIN)
    with_password = client.patch(url, json={"role": "maintainer", "confirm_password": PASSWORD}, headers=headers)
    assert with_password.status_code == 403  # a password is no confirmation for an account with a factor
    assert accounts.get(target)["role"] == "viewer"  # type: ignore[index]
    grant_fresh(client, ADMIN)
    assert client.patch(url, json={"role": "maintainer"}, headers=headers).status_code == 200
    assert accounts.get(target)["role"] == "maintainer"  # type: ignore[index]
    # already holding it: moving between roles that both carry it needs nothing more (fresh stamp not asked)
    assert "instances.credentials" in roles.permissions("admin")
    assert client.patch(url, json={"role": "developer"}, headers=headers).status_code == 200  # loses it


def test_a_profile_change_needs_no_check_and_the_confirmation_is_never_saved(admin: Client) -> None:
    client, headers = admin
    target = _victim()
    changed = client.patch(f"/api/v1/users/{target}", json={"first_name": "Sam"}, headers=headers)
    assert changed.status_code == 200
    assert "confirm_password" not in json.dumps(accounts.get(target))


# ---------------------------------------------------------------- C: the settings that weaken the protection

GUARDED = {
    "odoo_admin_password_per_instance": True,
    "require_second_factor": "none",
    "second_factors": "totp",
    "sign_in_methods": "password",
    "client_sign_in_methods": "password",
    "email_code_sign_in": False,
    "sign_in_email": False,
    "sign_in_email_opt_out": True,
    "sign_in_email_when": "every",
    "github_sign_in": False,
    "github_sign_in_orgs": "someorg",
    "github_sign_in_role": "viewer",
    "github_sign_in_skips_second_factor": True,
    "session_idle_minutes": 600,
    "session_max_hours": 100,
    "passkeys": True,
    "passkeys_max_per_account": 3,
    "api_clock_skew_seconds": 120,
    "hub_answer_skew_seconds": 120,
    "premium_max_unpacked_mb": 300,
    "plugin_max_package_mb": 20,
    "plugin_max_unpacked_mb": 150,
    "addon_xml_max_mb": 10,
    "webshell_input_max_kb": 32,
    "open_odoo_default_user": "odoo",
    "open_odoo_confirm_non_production": True,
    "open_production_confirmation": "passkey_only",
    "open_production_confirmation_locked": True,
    "submodules_of_other_projects": True,
    "project_delete_with_instances": True,
    "project_delete_with_instances_role": "super_admins",
    "checks_image": "ghcr.io/acme/checks:1",
    "checks_custom": '[{"name": "Notes", "command": "true"}]',
    "checks_fetch_network": True,
    "ui_customisation": False,
    "ui_customisation_roles": "admins",
    "ui_customisation_import_confirm": False,
}


def test_every_listed_setting_is_in_the_guarded_set() -> None:
    from sudoo.web.v1.settings import SENSITIVE

    confirmation = {
        "protect_instance_credentials",
        "confirm_window_minutes",
        "confirm_idle_minutes",
        "sign_in_pending_seconds",
        "sign_in_code_max_failures",
        "sign_in_code_window_minutes",
        "sign_in_confirms",
        "super_admin_requires_authenticator",
        "totp_clock_window_steps",
    }
    assert set(GUARDED) | confirmation == set(SENSITIVE)


@pytest.mark.parametrize("key", sorted(GUARDED))
def test_a_guarded_setting_changes_nothing_without_a_factor_and_the_confirmation(admin: Client, key: str) -> None:
    client, headers = admin
    before = getattr(settings, key)
    refused = client.patch("/api/v1/settings", json={key: GUARDED[key], "confirm_password": PASSWORD}, headers=headers)
    assert refused.status_code == 403 and getattr(settings, key) == before  # no factor: fail closed
    reset = client.delete(f"/api/v1/settings/{key}", json={"confirm_password": PASSWORD}, headers=headers)
    assert reset.status_code == 403
    enrol_totp(ADMIN)
    assert client.patch("/api/v1/settings", json={key: GUARDED[key]}, headers=headers).status_code == 403  # no stamp
    with_password = client.patch(
        "/api/v1/settings", json={key: GUARDED[key], "confirm_password": PASSWORD}, headers=headers
    )  # a password is no confirmation for an account with a factor
    assert with_password.status_code == 403 and with_password.get_json()["code"] == "confirm_required"
    assert getattr(settings, key) == before


def test_a_guarded_setting_changes_with_the_check_and_the_audit_has_plain_values_only(admin: Client) -> None:
    client, headers = admin
    stamped(client, ADMIN)
    done = client.patch(
        "/api/v1/settings",
        json={"github_sign_in_skips_second_factor": True, "session_max_hours": 10, "confirm_password": PASSWORD},
        headers=headers,
    )
    assert done.status_code == 200, done.get_json()
    text = json.dumps(audit.latest(40), default=str)
    assert "GITHUB_SIGN_IN_SKIPS_SECOND_FACTOR=False->True" in text and "SESSION_MAX_HOURS=12.0->10.0" in text
    assert PASSWORD not in text and "confirm_password" not in text


def test_a_guarded_setting_is_refused_for_an_account_that_is_not_a_super_admin(app: Any) -> None:
    from conftest import sign_in

    name = _victim("admin")
    accounts.update(name, must_change_password=False)
    client, headers = sign_in(app, name, "orchid-pebble-summit-73")
    enrol_totp(name)
    grant_fresh(client, name)
    before = settings.require_second_factor
    answer = client.patch(
        "/api/v1/settings",
        json={"require_second_factor": "none", "confirm_password": "orchid-pebble-summit-73"},
        headers=headers,
    )
    assert answer.status_code == 403 and settings.require_second_factor == before


# ---------------------------------------------------------------- tokens


def test_an_api_token_read_is_unchanged_while_off_and_refused_naming_the_scope_when_on(app: Any, admin: Client) -> None:
    from tests.test_api import Caller, _token

    live.change({"protect_instance_credentials": False})  # a token with this scope is made while off
    token, secret, _ = _token(admin, "credential writer", "write")
    caller = Caller(app.test_client(), token, secret)
    base._make("legacy-x", ODOO_ADMIN_PASSWORD="admin")
    url = "/api/v1/instances/legacy-x/credentials"
    live.change({"protect_instance_credentials": False})  # the default is on; this test is about the off state
    off = caller.call("GET", url)
    assert (
        off.status_code == 200 and off.get_json()["data"]["admin_password"] == "admin"
    )  # the legacy answer, as before
    live.change({"protect_instance_credentials": True})
    on = caller.call("GET", url)
    assert on.status_code == 403 and "instances.credentials" in on.get_json()["detail"]
    assert on.get_json().get("data", {}).get("admin_password") != "admin"
    # no token reads through the POST routes either: they are for a person
    post = caller.call("POST", "/api/v1/instances/legacy-x/admin-password/reveal", {"password": PASSWORD})
    assert post.status_code in (403, 404) and "admin_password" not in (post.get_json() or {}).get(
        "data", {}
    )  # 404: not offered to a token


def test_no_token_scope_for_reading_a_password_exists_yet() -> None:
    from sudoo import api_tokens

    assert "instances.credentials" not in api_tokens.SCOPES  # not built: the choices are in the review notes


# ---------------------------------------------------------------- what ends a fresh check


def test_a_factor_change_or_reset_ends_the_freshness_it_was_made_with(admin: Client, app: Any) -> None:
    """The stamp carries the account's session version; removing or replacing a factor (and a reset or role change of
    another account) bumps it, so an older stamp no longer passes."""
    from conftest import sign_in

    client, headers = admin
    stamped(client, ADMIN)
    removed = client.delete("/api/v1/account/second-factors/totp", json={"password": PASSWORD}, headers=headers)
    assert removed.status_code == 204
    with client.session_transaction() as held:
        assert held["step_up"]["version"] != held["version"]  # the stamp is from before the change
    enrol_totp(ADMIN)  # a new factor, the old stamp still in the cookie
    base._make("own-a")
    base._seal("own-a", "the-own-value")
    answer = client.post("/api/v1/instances/own-a/admin-password/reveal", json={"password": PASSWORD}, headers=headers)
    assert answer.status_code == 403 and "the-own-value" not in answer.get_data(as_text=True)

    target = _victim()
    other, other_headers = sign_in(app, target, "orchid-pebble-summit-73")
    enrol_totp(target)
    grant_fresh(other, target)
    stamped(client, ADMIN)
    assert (
        client.delete(
            f"/api/v1/users/{target}/second-factors", json={"confirm_password": PASSWORD}, headers=headers
        ).status_code
        == 204
    )
    assert other.get("/api/v1/session").status_code == 401  # its whole session, stamp included, is gone


def test_a_role_that_manages_accounts_or_settings_is_given_with_the_confirmation(admin: Client) -> None:
    client, headers = admin
    accounts.create("rights-up", "maintainer", "velvet-anchor-morning-58", must_change=False)
    try:
        url = "/api/v1/users/rights-up"
        refused = unconfirmed(client).patch(url, json={"role": "admin"}, headers=headers)
        assert refused.status_code == 403 and refused.get_json()["code"] == "confirm_required"
        assert (accounts.get("rights-up") or {})["role"] == "maintainer"
        enrol_totp("admin1")
        grant_fresh(client, "admin1")
        assert client.patch(url, json={"role": "admin"}, headers=headers).status_code == 200
        assert (accounts.get("rights-up") or {})["role"] == "admin"
        unconfirmed(client)
        assert client.patch(url, json={"role": "developer"}, headers=headers).status_code == 200  # fewer rights
    finally:
        accounts.delete("rights-up")


def test_without_a_second_factor_the_password_confirms_a_new_super_admin(admin: Client) -> None:
    client, headers = admin
    accounts.create("super-up", "admin", "velvet-anchor-morning-58", must_change=False)
    try:
        url = "/api/v1/users/super-up"
        refused = unconfirmed(client).patch(url, json={"role": "super_admin"}, headers=headers)
        assert refused.status_code == 403
        assert (refused.get_json()["code"], refused.get_json()["methods"]) == ("confirm_required", ["password"])
        assert (accounts.get("super-up") or {})["role"] == "admin"
        proof = {"method": "password", "password": PASSWORD}
        assert client.post("/api/v1/session/confirm", json=proof, headers=headers).status_code == 200
        assert client.patch(url, json={"role": "super_admin"}, headers=headers).status_code == 200
        accounts.update("super-up", role="admin")
        enrol_totp("admin1")  # with a second factor, the password is not enough
        body = {"role": "super_admin", "confirm_password": PASSWORD}
        refused = unconfirmed(client).patch(url, json=body, headers=headers)
        assert refused.status_code == 403 and "password" not in refused.get_json()["methods"]
    finally:
        accounts.update("super-up", role="viewer")
        accounts.delete("super-up")
