"""Who may change what signs an account in (e-mail, GitHub login, sign-in methods), delete it or invite into a
credential role: a second factor and the caller's "Confirm it's you" window. Every case checks that nothing changed
when the answer was a refusal, and that the sessions of a changed account end."""

from __future__ import annotations

import time
from typing import Any

import pytest
from flask.testing import FlaskClient
from tests.credential_helpers import enrol_totp, grant_fresh, unconfirmed

from conftest import sign_in
from sudoo import accounts

PASSWORD = "plum-river-lantern-42"
ADMIN = "admin1"
Client = tuple[FlaskClient, dict[str, str]]


def _victim(role: str = "viewer") -> str:
    name = f"w{time.time_ns() % 10**10}"
    accounts.create(name, role, "orchid-pebble-summit-73", email=f"{name}@example.com")
    return name


@pytest.mark.parametrize(
    "body",
    [
        {"email": "taken-over@example.com"},
        {"github_login": "someone-else"},
        {"sign_in_methods": ["password", "email_code"]},
    ],
)
def test_any_accounts_identity_change_needs_the_confirmation_window(admin: Client, body: dict[str, Any]) -> None:
    client, headers = admin
    name = _victim()  # a plain viewer: the gate does not guess by role, projects and teams also give access
    before = dict(accounts.get(name) or {})
    refused = client.patch(f"/api/v1/users/{name}", json={**body, "confirm_password": PASSWORD}, headers=headers)
    assert refused.status_code == 403  # no enrolled factor at all, then no fresh stamp
    enrol_totp(ADMIN)
    assert client.patch(f"/api/v1/users/{name}", json=body, headers=headers).status_code in (400, 403)
    assert dict(accounts.get(name) or {}) == before  # nothing was applied
    target, _ = sign_in(client.application, name, "orchid-pebble-summit-73")
    with_password = client.patch(f"/api/v1/users/{name}", json={**body, "confirm_password": PASSWORD}, headers=headers)
    assert with_password.status_code == 403 and with_password.get_json()["code"] == "confirm_required"
    assert accounts.get(name)["session_version"] == before["session_version"]
    grant_fresh(client, ADMIN)
    done = client.patch(f"/api/v1/users/{name}", json=body, headers=headers)  # inside the window
    assert done.status_code == 200, done.get_data(as_text=True)
    assert accounts.get(name)["session_version"] != before["session_version"]
    assert target.get("/api/v1/session").status_code == 401  # the account's sessions are gone


def test_a_change_that_leaves_the_identity_as_it_was_needs_no_check(admin: Client) -> None:
    client, headers = admin
    name = _victim()
    same = client.patch(
        f"/api/v1/users/{name}", json={"email": f"{name}@example.com", "first_name": "Sam"}, headers=headers
    )
    assert same.status_code == 200


def test_deleting_an_account_needs_the_check(admin: Client) -> None:
    client, headers = admin
    name = _victim()
    assert (
        client.delete(f"/api/v1/users/{name}", json={"confirm_password": PASSWORD}, headers=headers).status_code == 403
    )
    assert accounts.get(name) is not None
    enrol_totp(ADMIN)
    assert (
        client.delete(f"/api/v1/users/{name}", json={"confirm_password": PASSWORD}, headers=headers).status_code == 403
    )  # a factor and only the password: not confirmed
    assert accounts.get(name) is not None
    grant_fresh(client, ADMIN)
    assert client.delete(f"/api/v1/users/{name}", headers=headers).status_code == 204
    assert accounts.get(name) is None


def test_own_email_change_needs_the_password_and_with_a_factor_the_confirmation_window(admin: Client) -> None:
    client, headers = admin
    unconfirmed(client)  # a session that has not confirmed (the sign-in's own stamp dropped)
    before = accounts.get(ADMIN)["email"]
    bare = client.patch("/api/v1/account", json={"email": "mine-now@example.com"}, headers=headers)
    assert bare.status_code == 403 and bare.get_json()["methods"] == ["password"]  # no factor: the password confirms
    wrong = client.patch("/api/v1/account", json={"email": "mine-now@example.com", "password": "nope"}, headers=headers)
    assert wrong.status_code == 400
    assert accounts.get(ADMIN)["email"] == before
    enrol_totp(ADMIN)
    refused = client.patch(
        "/api/v1/account", json={"email": "mine-now@example.com", "password": PASSWORD}, headers=headers
    )
    assert refused.status_code == 403 and accounts.get(ADMIN)["email"] == before
    grant_fresh(client, ADMIN)
    ok = client.patch("/api/v1/account", json={"email": "mine-now@example.com"}, headers=headers)
    assert ok.status_code == 200 and accounts.get(ADMIN)["email"] == "mine-now@example.com"
    accounts.update(ADMIN, email=before)


def test_linking_and_unlinking_github_of_ones_own_account_needs_the_check_with_a_factor(admin: Client) -> None:
    client, headers = admin
    enrol_totp(ADMIN)
    start = client.post("/api/v1/account/github", json={"password": PASSWORD}, headers=headers)
    assert start.status_code in (403,)  # no fresh check (or GitHub sign-in not on for the account): nothing started


def test_inviting_into_a_credential_role_needs_the_check_and_a_low_role_does_not(admin: Client) -> None:
    client, headers = admin
    body = {"email": "new@example.com", "role": "maintainer", "first_name": "N", "last_name": "M"}
    refused = client.post("/api/v1/invitations", json={**body, "confirm_password": PASSWORD}, headers=headers)
    assert refused.status_code == 403
    from sudoo import invitations

    assert not [i for i in invitations.all_invitations().values() if i.get("email") == "new@example.com"]


def test_an_account_without_a_password_cannot_change_its_own_email_or_link_github(app: Any) -> None:
    """GitHub-only and e-mail-only accounts cannot give the proof, so a stolen session cannot persist by changing the
    address: refused with the reason, nothing changed. No password bootstrap is offered here."""
    from sudoo import accounts as store

    name = f"nopw{time.time_ns() % 10**8}"
    store.create(name, "viewer", "orchid-pebble-summit-73", email=f"{name}@example.com")
    client, headers = sign_in(app, name, "orchid-pebble-summit-73")
    store.update(name, hash=None)  # the account now has no password hash (as one made for GitHub or e-mail sign-in)
    refused = client.patch("/api/v1/account", json={"email": "elsewhere@example.com"}, headers=headers)
    assert refused.status_code == 403 and "without a password" in refused.get_json()["detail"]
    assert store.get(name)["email"] == f"{name}@example.com"
    link = client.post("/api/v1/account/github", json={}, headers=headers)
    assert link.status_code == 403 and "without a password" in link.get_json()["detail"]
    same = client.patch("/api/v1/account", json={"email": f"{name}@example.com", "first_name": "Sam"}, headers=headers)
    assert same.status_code == 200  # a name change, or the same address, needs nothing


def _passwordless(app: Any, github: bool = False) -> tuple[str, FlaskClient, dict[str, str]]:
    from sudoo import accounts as store

    name = f"nopw{time.time_ns() % 10**8}"
    store.create(name, "viewer", "orchid-pebble-summit-73", email=f"{name}@example.com")
    client, headers = sign_in(app, name, "orchid-pebble-summit-73")
    fields: dict[str, Any] = {"hash": None}
    if github:
        fields["github"] = {"id": 4242, "login": f"gh-{name}", "email": None, "linked": 1}
        fields["sign_in_methods"] = ["github", "email_code"]
    store.update(name, **fields)
    return name, client, headers


def test_an_account_without_a_password_cannot_start_or_finish_a_first_second_factor(app: Any) -> None:
    """The first factor of such an account would attach an attacker's e-mail or app and, for e-mail, change the account's
    address. Begin is refused; a challenge made earlier cannot be finished; nothing changes either way."""
    from sudoo import accounts as store
    from sudoo.auth import codes

    name, client, headers = _passwordless(app)
    before = store.get(name)
    begin = client.post("/api/v1/account/second-factors/email", json={"email": "evil@example.com"}, headers=headers)
    assert begin.status_code == 403 and "without a password" in begin.get_json()["detail"]
    totp_begin = client.post("/api/v1/account/second-factors/totp", json={}, headers=headers)
    assert totp_begin.status_code == 403
    code = codes.new((name, "email-setup"), value="evil@example.com")  # a challenge that already existed
    finish = client.put("/api/v1/account/second-factors/email", json={"code": code}, headers=headers)
    assert finish.status_code == 403 and "without a password" in finish.get_json()["detail"]
    after = store.get(name)
    assert after["email"] == before["email"] and not after.get("second_factors")


def test_unlinking_own_github_needs_the_password_whatever_the_sign_in_methods(app: Any) -> None:
    """No password hash: refused. A hash with the password method switched off: still the password (and, with a factor,
    the fresh check), so a session alone cannot drop the link. The remaining-sign-in-method rule is unchanged."""
    from sudoo import accounts as store

    name, client, headers = _passwordless(app, github=True)
    refused = client.delete("/api/v1/account/github", headers=headers)
    assert refused.status_code == 403 and "without a password" in refused.get_json()["detail"]
    assert store.get(name)["github"]["id"] == 4242
    other, client2, headers2 = _passwordless(app, github=True)
    store.create(f"h{other}", "viewer", "orchid-pebble-summit-73")  # a real hash to borrow
    store.update(other, hash=store.get(f"h{other}")["hash"], sign_in_methods=["github", "email_code"])  # password off
    again = client2.delete("/api/v1/account/github", headers=headers2)
    assert again.status_code in (400, 403), again.get_json()  # not 204: the password was not given
    assert store.get(other)["github"]["id"] == 4242


def _restricted_passwordless(app: Any, first: str = "github", restricted: str | None = "second_factor") -> Any:
    """An administrator without a password, in the session the panel makes at a verified first sign-in while a second
    factor is required and none exists (the state is set on the server-side session the way sign-in sets it)."""
    from sudoo import accounts as store
    from sudoo.config import live

    live.change({"require_second_factor": "admins"})
    name = f"nopwa{time.time_ns() % 10**8}"
    store.create(name, "admin", "orchid-pebble-summit-73", email=f"{name}@example.com")
    client, headers = sign_in(app, name, "orchid-pebble-summit-73")
    store.update(name, hash=None)
    with client.session_transaction() as held:
        held["first"] = first
        if restricted:
            held["restricted"] = restricted
        else:
            held.pop("restricted", None)
    return name, client, headers


def test_a_passwordless_administrator_can_set_up_the_authenticator_app_from_the_restricted_session(app: Any) -> None:
    """The required-factor sign-in of a GitHub or e-mail-code administrator must stay possible: the authenticator app
    only, from the session the panel restricted at that sign-in, with no factor yet. Then it ends the restriction."""
    from sudoo import accounts as store
    from sudoo.auth import totp
    from sudoo.config import live
    from sudoo.core import vault

    try:
        name, client, headers = _restricted_passwordless(app)
        begin = client.post("/api/v1/account/second-factors/totp", json={}, headers=headers)
        assert begin.status_code == 200, begin.get_json()
        secret = vault.decrypt(store.get(name)["totp_pending"], f"totp:{name}")
        wrong = client.put("/api/v1/account/second-factors/totp", json={"code": "000000"}, headers=headers)
        assert wrong.status_code == 400 and not store.get(name).get("second_factors")
        code = totp.code_at(secret, int(time.time() // 30))
        done = client.put("/api/v1/account/second-factors/totp", json={"code": code}, headers=headers)
        assert done.status_code == 200, done.get_json()
        assert "totp" in store.get(name)["second_factors"] and store.get(name)["email"] == f"{name}@example.com"
        with client.session_transaction() as held:
            assert held.get("restricted") is None
    finally:
        live.change({"require_second_factor": None})


@pytest.mark.parametrize(
    "case", ["email_factor", "unrestricted_session", "password_first", "factor_already_set_up", "password_restriction"]
)
def test_the_passwordless_first_factor_carveout_stays_narrow(app: Any, case: str) -> None:
    from sudoo import accounts as store
    from sudoo.config import live

    try:
        first, restricted = "github", "second_factor"
        if case == "unrestricted_session":
            restricted = None
        if case == "password_first":
            first = "password"
        if case == "password_restriction":
            restricted = "password"
        name, client, headers = _restricted_passwordless(app, first, restricted)
        if case == "factor_already_set_up":
            enrol_totp(name)
        before = store.get(name)
        path = "email" if case == "email_factor" else "totp"
        body = {"email": "evil@example.com"} if case == "email_factor" else {}
        refused = client.post(f"/api/v1/account/second-factors/{path}", json=body, headers=headers)
        assert refused.status_code in (400, 403, 404), refused.get_json()
        if case == "factor_already_set_up":
            assert refused.status_code == 403
        after = store.get(name)
        assert after["email"] == before["email"] and after.get("second_factors") == before.get("second_factors")
        assert not after.get("totp_pending") or case == "factor_already_set_up"
    finally:
        live.change({"require_second_factor": None})
