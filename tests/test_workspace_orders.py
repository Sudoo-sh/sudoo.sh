"""The hub's Workspace project (item 5): found by the Workspace's immutable id, bound to the connection that made it
and to the client account named on its first order; any mismatch is refused (private candidate, no live effects)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from flask import Flask

from sales_support import person, project, wipe
from sudoo import accounts, projects
from sudoo.config import live
from sudoo.projects import clients
from sudoo.sales import orders
from sudoo.storage import storage
from test_sales_products import _product, _push, _store, _store_order, people  # noqa: F401

pytestmark = pytest.mark.usefixtures("people")
WS1 = "11111111-1111-4111-8111-111111111111"
WS2 = "22222222-2222-4222-8222-222222222222"


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    wipe()
    for key in [
        k
        for k, v in storage().all(projects.COLLECTION).items()
        if v.get("kind") == "workspace" or v.get("origin") == "adopted"
    ]:
        storage().delete(projects.COLLECTION, key)
    yield
    from sudoo import products  # the Product these tests define must not stay for test_products.py (same process)

    storage().delete(products.COLLECTION, "crm-plus")


@pytest.fixture
def steps(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    from sudoo.sales import install

    done: list[str] = []
    monkeypatch.setattr(install, "instance_of", lambda project_id, branch: "acme-main")
    monkeypatch.setattr(install, "backup", lambda job, name, comment: done.append(f"backup {name}"))
    monkeypatch.setattr(install, "install_modules", lambda job, name, modules: done.append(f"install {modules}"))
    monkeypatch.setattr(install, "upgrade_modules", lambda job, name, modules: done.append(f"upgrade {modules}"))
    monkeypatch.setattr(install, "product_code", lambda job, name, product_id: done.append(f"code {product_id}"))
    monkeypatch.setattr(install, "odoo_version", lambda name: "19.0")
    return done


def _body(ws: str = WS1, customer: str = "wsowner1", **extra: Any) -> dict[str, Any]:
    body = _store_order()
    body.pop("project")
    body.pop("branch")
    person(customer, "client", email=f"{customer}@customer.example") if customer else None
    return {**body, "workspace_id": ws, "create_project": True, "customer": customer, "version": "19.0", **extra}


def test_first_order_makes_one_project_and_replays_are_idempotent(app: Flask, admin: Any) -> None:
    _product()
    store = _store(app, admin)
    first = _push(store, _body(), "k1")
    assert first.status_code == 201, first.get_json()
    pid = first.get_json()["data"]["panel_project"]
    for key in ("k1", "k2"):  # same and different Idempotency-Key
        again = _push(store, _body(), key)
        assert again.status_code in (200, 201), again.get_json()
        assert again.get_json()["data"]["panel_project"] == pid
    made = projects.get(pid)
    assert made["kind"] == "workspace" and made["repository_id"] == ""
    assert made["bound_to"].startswith("api:")
    assert clients.entries(made) == []  # the order never makes a client: only the seller's staff add one
    assert projects.by_repository("Acme/crm-plus") is None  # kept out of the one-project-per-repo index


def test_with_odoo_off_what_the_store_took_goes_through_and_staff_enter_nothing_new(app: Flask, admin: Any) -> None:
    """Nobody pays and is refused after: the store takes no order while Odoo is off (tests/test_products.py), so one it
    pushes was placed there, a new customer's first Workspace included."""
    _product()
    store = _store(app, admin)
    client, headers = admin
    staff = {"customer_name": "Shop", "solution": "CRM Plus", "product": "crm-plus", "project": project(),
             "branch": "main", "finance": {"amount": "1", "currency": "USD", "term": "yearly"}}  # fmt: skip

    def enter(key: str) -> Any:
        return client.post("/api/v1/orders", json=staff, headers={**headers, "Idempotency-Key": key})

    assert enter("s1").status_code == 201
    live.change({"odoo_enabled": False, "frappe_enabled": True})
    try:
        first = _push(store, _body(WS2, "wsowner2"), "o2")
        assert first.status_code == 201, first.get_json()
        assert projects.by_workspace(WS2)["id"] == first.get_json()["data"]["panel_project"]
        before = len(orders.all_orders())
        refused = enter("s2")
        assert refused.status_code == 409 and "does not offer Odoo" in refused.get_json()["detail"]
        assert enter("s1").status_code == 200  # entered before: the same answer as ever
        assert len(orders.all_orders()) == before
    finally:
        live.change({"odoo_enabled": None, "frappe_enabled": None})


def test_two_workspaces_of_one_product_stay_separate(app: Flask, admin: Any) -> None:
    _product()
    store = _store(app, admin)
    a = _push(store, _body(WS1, "wsowner1", customer_name="Same Name"), "a").get_json()["data"]["panel_project"]
    b = _push(store, _body(WS2, "wsowner2", customer_name="Same Name"), "b").get_json()["data"]["panel_project"]
    assert a != b and projects.by_workspace(WS1)["id"] == a and projects.by_workspace(WS2)["id"] == b


def test_another_connection_is_refused_and_a_customer_field_grants_nothing(app: Flask, admin: Any) -> None:
    _product()
    store = _store(app, admin)
    assert _push(store, _body(), "k1").status_code == 201
    assert clients.entries(projects.by_workspace(WS1)) == []  # the order's customer did not become a client
    stranger = _store(app, admin)  # a different token: a different authenticated identity
    refused = _push(stranger, _body(), "k4")
    assert refused.status_code == 403, refused.get_json()
    assert clients.entries(projects.by_workspace(WS1)) == []


def test_a_client_sees_only_the_workspace_staff_gave_it(app: Flask, admin: Any) -> None:
    from sudoo.projects import access

    _product()
    store = _store(app, admin)
    one = _push(store, _body(WS1, "wsowner1"), "p1").get_json()["data"]["panel_project"]
    two = _push(store, _body(WS2, "wsowner2"), "p2").get_json()["data"]["panel_project"]
    clients.add_client(one, "wsowner1", "admin1")  # the seller's staff

    def seen(name: str) -> set[str]:
        return {str(p["id"]) for p in access.visible(accounts.get(name) | {"name": name}, projects.all_projects())}

    assert seen("wsowner1") == {one} and seen("wsowner2") == set()
    assert two not in seen("wsowner1")


def test_project_mismatch_and_missing_create_are_refused(app: Flask, admin: Any) -> None:
    _product()
    store = _store(app, admin)
    assert _push(store, _body(create_project=False), "m1").status_code == 400
    assert projects.by_workspace(WS1) is None
    assert _push(store, _body(), "m3").status_code == 201
    assert _push(store, _body(project=project()), "m4").status_code == 409  # a project that is not this Workspace's


def test_a_workspace_project_cannot_be_changed_into_another(app: Flask, admin: Any) -> None:
    _product()
    pid = _push(_store(app, admin), _body(), "i1").get_json()["data"]["panel_project"]
    for field, value in (("workspace_id", WS2), ("bound_to", "api:other"),
                         ("repository", "Evil/repo"), ("kind", "repository")):  # fmt: skip
        with pytest.raises(projects.ProjectError):
            projects.change(pid, lambda p, f=field, v=value: {**p, f: v})


def test_a_plain_project_cannot_be_changed_into_a_workspace(app: Flask, admin: Any) -> None:
    project = projects.create_plain(name="Plain one", odoo_version="17.0", user="admin1")
    assert project is not None
    with pytest.raises(projects.ProjectError):
        projects.change(project["id"], lambda p: {**p, "kind": projects.WORKSPACE, "workspace_id": WS2})


def test_the_github_functions_refuse_a_workspace_project_and_its_repository_is_not_reused(
    app: Flask, admin: Any
) -> None:
    from sudoo import repo_guard

    _product()
    pid = _push(_store(app, admin), _body(), "g1").get_json()["data"]["panel_project"]
    found = projects.get(pid)
    calls = (
        lambda: repo_guard.preview_checks(found, {}),
        lambda: repo_guard.sync_checks(found, {}, "admin1"),
        lambda: repo_guard.refresh_pull(found),
        lambda: repo_guard.results(found, ["a" * 40]),
        lambda: repo_guard.preview_rules(found, {}),
    )
    for call in calls:
        with pytest.raises(repo_guard.GuardError):
            call()
    other = projects.for_repository("Acme/crm-plus", "19.0", "community", "admin1")  # an instance's own code download
    assert other["id"] != pid and not projects.is_workspace(other)  # never the Workspace's project
    assert projects.get(pid)["branches"].keys() == found["branches"].keys()


def _count() -> int:
    return len([p for p in projects.all_projects() if projects.is_workspace(p)])


def test_a_failed_check_makes_no_project_and_no_audit(app: Flask, admin: Any) -> None:
    from sudoo.core import audit

    _product()
    store = _store(app, admin)
    before = len(audit.latest(500))
    for wrong in ({"finance": {"amount": "x"}}, {"modules": ["bad module"]}, {"version": "18.0"}):
        assert _push(store, _body(**wrong), "f1").status_code == 400
    assert _count() == 0
    assert len(audit.latest(500)) == before


def test_a_project_without_its_order_is_completed_by_the_retried_push(app: Flask, admin: Any) -> None:
    _product()
    store = _store(app, admin)
    first = _push(store, _body(), "r1").get_json()["data"]
    again = _push(store, _body(), "r1").get_json()["data"]
    assert again["id"] == first["id"] and _count() == 1  # replay: same order, still one project
    # a crash after the project and before the order: only the project exists, the new key makes the order on it
    pid = first["panel_project"]
    storage().delete(orders.COLLECTION, first["id"])
    retried = _push(store, _body(), "r2")
    assert retried.status_code == 201 and retried.get_json()["data"]["panel_project"] == pid and _count() == 1


def test_the_legacy_path_cannot_order_into_a_workspace_project(app: Flask, admin: Any) -> None:
    _product()
    store = _store(app, admin)
    pid = _push(store, _body(), "l1").get_json()["data"]["panel_project"]
    legacy = {**_store_order(), "project": pid, "branch": "main"}
    for who in (store, _store(app, admin)):
        refused = _push(who, legacy, "l2")
        assert refused.status_code == 409, refused.get_json()
    client, headers = admin  # the panel's own staff: the same refusal on the staff route
    assert client.post("/api/v1/orders", json=legacy, headers=headers).status_code == 409


def test_a_follow_up_for_a_workspace_subscription_is_the_bound_connection_s(app: Flask, admin: Any) -> None:
    from sudoo.sales import subscriptions

    _product()
    store = _store(app, admin)
    pid = _push(store, _body(), "u1").get_json()["data"]["panel_project"]
    sub = subscriptions.create(
        {"project": pid, "branch": next(iter(projects.get(pid)["branches"])), "instance": "ws-main",
         "solution": "CRM Plus", "product": "crm-plus", "product_version": "19.0", "modules": ["crm_plus"],
         "term": "yearly", "customer_name": "Gaza Sweets"}, "admin1")  # fmt: skip
    renew = {"kind": "renew", "subscription": sub["id"], "finance": _store_order()["finance"]}
    foreign = _push(_store(app, admin), renew, "u2")
    assert foreign.status_code == 403, foreign.get_json()
    assert _push(store, renew, "u3").status_code == 201


def test_a_foreign_token_learns_nothing_from_the_order_of_checks(app: Flask, admin: Any) -> None:
    _product()
    store = _store(app, admin)
    _push(store, _body(), "o1")
    stranger = _store(app, admin)
    for extra in ({"project": "whatever"}, {"product": "no-such"}, {"version": "18.0"}):
        assert _push(stranger, _body(**extra), "o2").status_code == 403


def test_a_staff_route_cannot_open_a_workspace_project(app: Flask, admin: Any) -> None:
    _product()
    client, headers = admin
    made = client.post("/api/v1/orders", json=_body(), headers=headers)
    assert made.status_code == 403 and _count() == 0


def test_a_new_token_with_a_revoked_token_s_name_is_another_connection(app: Flask, admin: Any) -> None:
    from flask import Flask as _F  # noqa: F401

    from test_api import Caller, _token

    _product()
    client, headers = admin
    token, secret, token_id = _token(admin, "store reuse name", "orders.write")
    first = Caller(app.test_client(), token, secret)
    pid = _push(first, _body(), "t1").get_json()["data"]["panel_project"]
    assert client.delete(f"/api/v1/tokens/{token_id}", headers=headers).status_code in (200, 204)
    token2, secret2, id2 = _token(admin, "store reuse name", "orders.write")
    assert id2 != token_id
    again = Caller(app.test_client(), token2, secret2)
    refused = _push(again, _body(), "t2")
    assert refused.status_code == 403, refused.get_json()  # same name, not the same token: fails closed, no re-bind
    assert projects.by_workspace(WS1)["id"] == pid and projects.by_workspace(WS1)["bound_to"] == "api:store reuse name"


def test_a_workspace_project_makes_no_github_contact_through_the_web_routes(
    app: Flask, admin: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    import socket
    import subprocess

    _product()
    pid = _push(_store(app, admin), _body(), "w1").get_json()["data"]["panel_project"]
    branch = next(iter(projects.get(pid)["branches"]))
    projects.record_branch(pid, "staging", stage="staging")  # the seller's staff add a staging branch
    hits: list[object] = []

    def blocked(*args: Any, **kwargs: Any) -> Any:
        hits.append(args[:1])
        raise OSError("no network in this test")

    monkeypatch.setattr(socket, "create_connection", blocked)
    monkeypatch.setattr(subprocess, "run", blocked)
    monkeypatch.setattr(subprocess, "Popen", blocked)
    client, headers = admin
    base = f"/api/v1/projects/{pid}"
    refused = (
        ("post", "/guard/checks/preview", 409), ("put", "/guard/checks", 409), ("post", "/guard/pull/refresh", 409),
        ("get", "/guard/results?sha=" + "a" * 40, 409), ("post", "/guard/rules/preview", 409),
        ("put", "/guard/rules", 409), ("delete", "/guard/rules", 409), ("post", "/github/check", 409),
        ("get", "/compare?base=main&head=staging", 502),
    )  # fmt: skip
    for method, path, status in refused:
        sent = getattr(client, method)(base + path, headers=headers, **({} if method == "get" else {"json": {}}))
        assert sent.status_code == status, (method, path, sent.status_code, sent.get_json())
    for path in ("", "/access", "/previews", "/builds", "/staging-refresh", "/branches/staging/promotion-check",
                 f"/branches/{branch}/promotion-check?mode=merge", f"/branches/{branch}/history"):  # fmt: skip
        assert client.get(base + path, headers=headers).status_code == 200, path
    assert hits == []  # nothing tried to reach GitHub, git or the network


def test_the_client_portal_lists_only_the_workspace_staff_gave_the_client(app: Flask, admin: Any) -> None:
    from sales_support import signed_in

    _product()
    store = _store(app, admin)
    one = _push(store, _body(WS1, "wsowner1"), "c1").get_json()["data"]["panel_project"]
    two = _push(store, _body(WS2, "wsowner2"), "c2").get_json()["data"]["panel_project"]
    clients.add_client(one, "wsowner1", "admin1")  # staff: the existing client flow
    clients.add_client(two, "wsowner2", "admin1")
    for name, mine, other in (("wsowner1", one, two), ("wsowner2", two, one)):
        client, headers = signed_in(app, name)
        listed = client.get("/api/v1/client/projects", headers=headers)
        assert listed.status_code == 200, listed.get_json()
        ids = {p["id"] for p in listed.get_json()["data"]}
        assert ids == {mine}, (name, ids)
        assert client.get(f"/api/v1/client/projects/{other}", headers=headers).status_code in (403, 404)


def test_an_idempotency_key_replays_only_for_the_token_that_made_the_order(app: Flask, admin: Any) -> None:
    _product()
    first, second = _store(app, admin), _store(app, admin)
    made = _push(first, _body(WS1, "wsowner1"), "same-key")
    assert made.status_code == 201
    again = _push(first, _body(WS1, "wsowner1"), "same-key")  # the owner's own retry still replays
    assert again.get_json()["data"]["id"] == made.get_json()["data"]["id"]
    foreign = _push(second, _body(WS2, "wsowner2"), "same-key")
    assert foreign.status_code == 409, foreign.get_json()
    assert made.get_json()["data"]["id"] not in str(foreign.get_json())  # nothing of the other order is returned
    assert projects.by_workspace(WS2) is None  # and nothing was made for it
    assert _push(second, _body(WS2, "wsowner2"), "other-key").status_code == 201


def test_installing_a_workspace_order_adds_no_product_code_and_keeps_the_project_unlinked(
    app: Flask, admin: Any, steps: list[str]
) -> None:
    from sales_support import wait_for
    from test_sales_products import _answer

    _product()
    pid = _push(_store(app, admin), _body(), "n1").get_json()
    order_id = pid["data"]["id"]
    project_id = pid["data"]["panel_project"]
    _answer(app, "spfin", order_id, "approve")
    _answer(app, "sptech", order_id, "approve")
    wait_for(lambda: orders.get(order_id)["status"] == "installed")
    assert steps == ["backup acme-main", "install ['crm_plus', 'crm_plus_reports']"]  # no "code crm-plus" step
    found = projects.get(project_id)
    assert projects.is_workspace(found) and found["repository_id"] == ""
    assert projects.by_repository("Acme/crm-plus") is None


def test_staff_can_set_a_staging_stage_on_a_workspace_branch(app: Flask, admin: Any) -> None:
    _product()
    pid = _push(_store(app, admin), _body(), "s1").get_json()["data"]["panel_project"]
    client, headers = admin
    projects.record_branch(pid, "staging", stage="development")
    moved = client.put(f"/api/v1/projects/{pid}/branches/staging/stage", json={"stage": "staging"}, headers=headers)
    assert moved.status_code == 200, moved.get_json()
    assert projects.branch_stage(projects.get(pid), "staging", []) == "staging"
    assert projects.is_workspace(projects.get(pid))


def _workspace_subscription(app: Flask, admin: Any, store: Any) -> tuple[str, str]:
    from sudoo.sales import subscriptions

    pid = _push(store, _body(), "sub1").get_json()["data"]["panel_project"]
    sub = subscriptions.create(
        {"project": pid, "branch": next(iter(projects.get(pid)["branches"])), "instance": "ws-main",
         "solution": "CRM Plus", "product": "crm-plus", "product_version": "19.0", "modules": ["crm_plus"],
         "term": "yearly", "customer_name": "Gaza Sweets"}, "admin1")  # fmt: skip
    return pid, sub["id"]


def test_a_renewal_without_an_owner_is_never_replayed_to_a_token(app: Flask, admin: Any) -> None:
    _product()
    store = _store(app, admin)
    pid, sub_id = _workspace_subscription(app, admin, store)
    renew = {"kind": "renew", "subscription": sub_id, "finance": _store_order()["finance"]}
    client, headers = admin
    staff = client.post("/api/v1/orders", json=renew, headers={**headers, "Idempotency-Key": "staff-renew"})
    assert staff.status_code == 201, staff.get_json()
    staff_id = staff.get_json()["data"]["id"]
    stranger = _store(app, admin)
    # another token's own valid first order, with the key of the staff renewal: the key is taken, nothing is shown
    own = _body(WS2, "wsowner2")
    for key, owner_id in (("staff-renew", staff_id),):
        replay = _push(stranger, own, key)
        assert replay.status_code == 409, replay.get_json()
        assert owner_id not in str(replay.get_json()) and pid not in str(replay.get_json())
    assert projects.by_workspace(WS2) is None
    # an order of the same shape from before the stamp existed (no created_token, no workspace_id)
    old = orders.create({**orders.check_new(renew, "admin1"), "idempotency_key": "old-renew"}, "admin1", "api")
    leaked = _push(stranger, own, "old-renew")
    assert leaked.status_code == 409 and old["id"] not in str(leaked.get_json())
    assert projects.by_workspace(WS2) is None


def test_no_other_github_reader_acts_for_a_workspace_project(
    app: Flask, admin: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo.projects import compare, previews
    from sudoo.repos import github_app

    _product()
    pid = _push(_store(app, admin), _body(), "gr1").get_json()["data"]["panel_project"]
    found = projects.get(pid)
    seen: list[str] = []
    monkeypatch.setattr(github_app, "connected", lambda: True)
    monkeypatch.setattr(github_app, "token_for", lambda owner: seen.append(owner) or "tok")
    monkeypatch.setattr(github_app, "open_pulls", lambda repo: seen.append(repo) or [])
    monkeypatch.setattr(github_app, "comment", lambda *a, **k: seen.append("comment") or 1)
    monkeypatch.setattr(github_app, "installation_for", lambda owner: seen.append(owner) or None)
    with pytest.raises(compare.CompareError):
        compare._from_github(found, "a" * 40, "b" * 40)
    projects.change(pid, lambda p: {**p, "options": {**(p.get("options") or {}), "pr_previews": True}})
    assert previews.poll(projects.get(pid)) == {"opened": [], "closed": []}
    previews._comment(projects.get(pid), 1)
    assert [x for x in seen if "crm-plus" in x.lower() or x == "Acme"] == []  # the Product's repository was not touched


def test_a_plain_order_replays_only_for_the_caller_that_made_it(app: Flask, admin: Any) -> None:
    """Every order is owned by the caller that made it (a token id, or none for a staff session); a legacy order
    with no recorded token answers only a caller with no token."""
    _product()
    client, headers = admin
    first, second = _store(app, admin), _store(app, admin)
    made = _push(first, _store_order(), "plain-1")
    assert made.status_code == 201, made.get_json()
    mine = _push(first, _store_order(), "plain-1")
    assert mine.status_code == 200 and mine.get_json()["data"]["id"] == made.get_json()["data"]["id"]
    other = _push(second, _store_order(), "plain-1")
    assert other.status_code == 409 and made.get_json()["data"]["id"] not in str(other.get_json())
    staff_replay = client.post("/api/v1/orders", json=_store_order(), headers={**headers, "Idempotency-Key": "plain-1"})
    assert staff_replay.status_code == 409  # a staff session is not the token that made it
    # a staff order: the same staff caller replays it, a token does not
    staff = client.post("/api/v1/orders", json=_store_order(), headers={**headers, "Idempotency-Key": "plain-2"})
    assert staff.status_code == 201, staff.get_json()
    again = client.post("/api/v1/orders", json=_store_order(), headers={**headers, "Idempotency-Key": "plain-2"})
    assert again.status_code == 200 and again.get_json()["data"]["id"] == staff.get_json()["data"]["id"]
    seen = _push(first, _store_order(), "plain-2")
    assert seen.status_code == 409 and staff.get_json()["data"]["id"] not in str(seen.get_json())
    # a legacy order from before the stamp existed: even its own connection is refused now (the compatibility cost)
    legacy = orders.create({**orders.check_new(_store_order(), "admin1"), "idempotency_key": "plain-3"}, "api:x", "api")
    gone = _push(first, _store_order(), "plain-3")
    assert gone.status_code == 409 and legacy["id"] not in str(gone.get_json())


def test_two_simultaneous_first_orders_from_one_token_make_one_order_and_one_project(app: Flask, admin: Any) -> None:
    """A smoke test, not proof of the lock: threads in one process, and it still passes with the order lock removed
    (checked on a copy), so something else serialises the threads here. Says nothing about several processes."""
    import threading

    _product()
    store = _store(app, admin)
    answers: list[tuple[int, str]] = []
    gate = threading.Barrier(6)
    body = _body(WS1, "wsowner1")

    def go() -> None:
        gate.wait()
        r = _push(store, body, "race-1")
        answers.append((r.status_code, str((r.get_json() or {}).get("data", {}).get("id", ""))))

    threads = [threading.Thread(target=go) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(code for code, _ in answers) == [200] * 5 + [201], answers
    assert len({i for _, i in answers}) == 1
    assert len([o for o in storage().all(orders.COLLECTION).values() if o.get("idempotency_key") == "race-1"]) == 1
    assert len([p for p in projects.all_projects() if projects.is_workspace(p)]) == 1


def test_a_workspace_version_and_edition_are_fixed_and_the_name_is_only_a_label(app: Flask, admin: Any) -> None:
    _product()
    pid = _push(_store(app, admin), _body(), "f1").get_json()["data"]["panel_project"]
    before = projects.get(pid)
    for field, value in (("odoo_version", "20.0"), ("edition", "enterprise")):
        with pytest.raises(projects.ProjectError):
            projects.change(pid, lambda p, f=field, v=value: {**p, f: v})
    client, headers = admin
    refused = client.patch(f"/api/v1/projects/{pid}", json={"odoo_version": "20.0"}, headers=headers)
    assert refused.status_code == 409, refused.get_json()
    same = client.patch(f"/api/v1/projects/{pid}", json={"odoo_version": before["odoo_version"]}, headers=headers)
    assert same.status_code == 200, same.get_json()  # the same value is not an edit
    renamed = client.patch(f"/api/v1/projects/{pid}", json={"name": "Shown name only"}, headers=headers)
    after = projects.get(pid)
    assert renamed.status_code == 200 and after["name"] == "Shown name only"
    assert (after["odoo_version"], after["edition"], after["workspace_id"]) == (
        before["odoo_version"], before["edition"], WS1)  # fmt: skip


def test_a_workspace_project_is_not_deleted_while_an_order_or_subscription_refers_to_it(app: Flask, admin: Any) -> None:
    from sudoo.sales import subscriptions

    _product()
    pid = _push(_store(app, admin), _body(), "d1").get_json()["data"]["panel_project"]
    client, headers = admin

    def delete() -> Any:
        return client.delete(f"/api/v1/projects/{pid}", json={"confirm": pid}, headers=headers)

    refused = delete()
    assert refused.status_code == 409 and "order" in refused.get_json()["detail"], refused.get_json()
    assert projects.get(pid) is not None and projects.by_workspace(WS1) is not None
    # a staff renewal carries the project but no workspace_id: the order is gone, the subscription still refers
    for order in orders.all_orders():
        storage().delete(orders.COLLECTION, order["id"])
    storage().put(subscriptions.COLLECTION, "sub-ws-1", {"id": "sub-ws-1", "project": pid, "status": "active"})
    refused = delete()
    assert refused.status_code == 409 and "subscription" in refused.get_json()["detail"]
    storage().delete(subscriptions.COLLECTION, "sub-ws-1")
    assert delete().status_code in (200, 204)
    assert projects.get(pid) is None and projects.by_workspace(WS1) is None


def test_staff_move_a_workspace_to_a_new_token_with_a_typed_confirmation(app: Flask, admin: Any) -> None:
    from test_api import Caller, _token

    _product()
    client, headers = admin
    old_t, old_s, old_id = _token(admin, "store old", "orders.write")
    new_t, new_s, new_id = _token(admin, "store new", "orders.write")
    old, new = Caller(app.test_client(), old_t, old_s), Caller(app.test_client(), new_t, new_s)
    one = _push(old, _body(WS1), "m1").get_json()["data"]["panel_project"]
    two = _push(old, _body(WS2, "wsowner2"), "m2").get_json()["data"]["panel_project"]
    url = f"/api/v1/projects/{one}/workspace-token"
    assert client.post(url, json={"token_id": new_id, "confirm": "nope"}, headers=headers).status_code == 400
    assert client.post(url, json={"token_id": "missing", "confirm": one}, headers=headers).status_code == 400
    assert _push(new, _body(WS1), "m3").status_code == 403  # not yet
    done = client.post(url, json={"token_id": new_id, "confirm": one}, headers=headers)
    assert done.status_code == 200 and done.get_json()["data"]["moved"] == [one], done.get_json()
    moved = projects.get(one)
    assert (moved["bound_token"], moved["bound_to"]) == (new_id, "api:store new")
    assert projects.get(two)["bound_token"] == old_id  # only the one chosen
    assert _push(old, _body(WS1), "m4").status_code == 403  # the old connection is out of it
    # labelled proposal: orders keep the token that made them, so the new token cannot replay the old key
    assert _push(new, _body(WS1), "m1").status_code == 409
    assert _push(old, _body(WS1), "m1").status_code == 403  # nor the old token's own replay: it is out of the Workspace
    assert client.delete(f"/api/v1/tokens/{old_id}", headers=headers).status_code in (200, 204)
    assert _push(old, _body(WS1), "m1").status_code in (401, 403)  # a revoked token never gets a replay
    every = client.post(
        f"/api/v1/projects/{two}/workspace-token", json={"token_id": new_id, "scope": "all", "confirm": "all"},
        headers=headers)  # fmt: skip
    assert every.status_code == 200 and every.get_json()["data"]["moved"] == [two]
    assert projects.get(two)["bound_token"] == new_id


def test_two_processes_with_the_same_first_order_make_one_workspace_project() -> None:
    """Processes, not threads: the lock is the panel's file lock and the store is the panel's own storage backend."""
    import json
    import uuid

    from test_workers import together

    ws = str(uuid.uuid4())
    code = f"""
import json, sys, time
from sudoo import projects
print("ready", flush=True)
sys.stdin.readline()
me = "tok" + str(__import__("os").getpid())
found, new = projects.create_workspace(workspace_id={ws!r}, name="Race", product="crm-plus", repository="Acme/crm-plus",
                                       branch="main", odoo_version="19.0", user="api:" + me, bound_token=me)
print(json.dumps([found["id"], new, found["bound_token"]]), flush=True)
"""
    try:
        results = [json.loads(out[-1]) for out in together(code, count=4)]
        assert len({r[0] for r in results}) == 1, results  # one project
        assert sum(1 for r in results if r[1]) == 1, results  # made by exactly one of them
        winner = next(r for r in results if r[1])
        assert all(r[2] == winner[2] for r in results)  # and everyone sees the one binding
        assert len([p for p in projects.all_projects() if p.get("workspace_id") == ws]) == 1
    finally:
        for p in projects.all_projects():
            if p.get("workspace_id") == ws:
                storage().delete(projects.COLLECTION, p["id"])


def test_staff_create_a_workspace_instance_from_the_product_without_asking_github(
    app: Flask, admin: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Patched job start (no Docker, no clone): the plan is plain Odoo at the ordered version, on the project's
    branch, naming the Product whose code is added after creation; nothing reaches GitHub or the network."""
    import socket
    import subprocess

    from sudoo.core import jobs
    from sudoo.core.jobs import Job
    from sudoo.instances import store as instance_store
    from sudoo.limits import quotas

    _product()
    pid = _push(_store(app, admin), _body(), "ci1").get_json()["data"]["panel_project"]
    branch = next(iter(projects.get(pid)["branches"]))
    plans: list[dict[str, Any]] = []

    def fake_start(instance: str, action: str, kind: str, fn: Any, *args: Any, user: str = "system", **_: Any) -> Job:
        plans.append(args[0])
        return Job(instance, action, kind, user)

    hits: list[object] = []

    def blocked(*args: Any, **kwargs: Any) -> Any:
        hits.append(args[:1])
        raise OSError("no network in this test")

    monkeypatch.setattr(jobs, "start", fake_start)
    monkeypatch.setattr(quotas, "claim", lambda user: None)
    monkeypatch.setattr(socket, "create_connection", blocked)
    monkeypatch.setattr(subprocess, "run", blocked)
    monkeypatch.setattr(subprocess, "Popen", blocked)
    client, headers = admin
    url = f"/api/v1/projects/{pid}/branches/{branch}/instances"
    assert client.post(f"/api/v1/projects/{pid}/branches/nope/instances", json={}, headers=headers).status_code == 404
    other = client.post(url, json={"odoo_version": "17.0"}, headers=headers)
    assert other.status_code == 409, other.get_json()  # the ordered version only
    made = client.post(url, json={}, headers=headers)
    assert made.status_code == 202, made.get_json()
    plan = plans[-1]
    instance_store.release_ports(plan["ports"])
    found = projects.get(pid)
    assert plan["repo"] == "" and plan["project"] == pid and plan["branch"] == branch and plan["workspace"] is True
    assert plan["version"] == found["odoo_version"] and plan["edition"] == found["edition"]
    assert plan["products"] == []  # the creation job's product step is not used for a Workspace
    assert plan["workspace_product"] == found["code_source"]["product"]  # added once the instance exists
    assert hits == []  # nothing tried to reach GitHub, git or the network


def test_a_workspace_instance_gets_its_product_code_the_way_the_order_install_does(
    app: Flask, admin: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """After the instance exists, operations._workspace_product_code calls sales.install.product_code (the order
    install's step, patched here: no clone). No Product, a Product the branch does not list, a submodule entry, or code
    not recorded afterwards each fail the job instead of finishing green."""
    from sudoo import products
    from sudoo.instances import operations
    from sudoo.products import apply as products_apply
    from sudoo.sales import install

    _product()
    pid = _push(_store(app, admin), _body(), "pp1").get_json()["data"]["panel_project"]
    found = projects.get(pid)
    branch = next(iter(found["branches"]))
    product_id = found["code_source"]["product"]
    entry = {"id": product_id, "name": "p", "way": "linked"}
    state = {"added": [entry], "applied": []}
    monkeypatch.setattr(products_apply, "changes", lambda name: ([], state["added"], []))
    monkeypatch.setattr(products_apply, "applied", lambda name: state["applied"])
    calls: list[tuple[str, str]] = []

    def fake_code(job: Any, name: str, given: str) -> None:
        calls.append((name, given))
        state["applied"] = [entry]

    monkeypatch.setattr(install, "product_code", fake_code)
    plan = {"workspace": True, "workspace_product": product_id, "branch": branch}
    with pytest.raises(RuntimeError, match="missing from the plan"):
        operations._workspace_product_code(object(), "ws-x", {**plan, "workspace_product": ""})  # type: ignore[arg-type]
    state["added"] = []
    with pytest.raises(RuntimeError, match="not listed"):
        operations._workspace_product_code(object(), "ws-x", plan)  # type: ignore[arg-type]
    state["added"] = [{**entry, "way": "submodule"}]
    with pytest.raises(RuntimeError, match="never added as a submodule"):
        operations._workspace_product_code(object(), "ws-x", plan)  # type: ignore[arg-type]
    assert calls == []  # none of the refusals reached the code step
    state["added"] = [entry]
    operations._workspace_product_code(object(), "ws-x", plan)  # type: ignore[arg-type]
    assert calls == [("ws-x", product_id)]
    monkeypatch.setattr(install, "product_code", lambda job, name, given: None)  # a silent no-op
    state["applied"] = []
    with pytest.raises(RuntimeError, match="not recorded"):
        operations._workspace_product_code(object(), "ws-x", plan)  # type: ignore[arg-type]
    assert products.get(product_id) is not None


def test_a_staff_created_workspace_instance_refuses_a_submodule_product(app: Flask, admin: Any) -> None:
    from sudoo import products

    _product()
    pid = _push(_store(app, admin), _body(), "sm1").get_json()["data"]["panel_project"]
    found = projects.get(pid)
    branch = next(iter(found["branches"]))
    product = products.get(found["code_source"]["product"])
    storage().put(products.COLLECTION, product["id"], {**product, "way": "submodule"})
    client, headers = admin
    try:
        refused = client.post(f"/api/v1/projects/{pid}/branches/{branch}/instances", json={}, headers=headers)
    finally:
        storage().put(products.COLLECTION, product["id"], product)  # the next test sees the Product as it was
    assert refused.status_code == 409 and "submodule" in refused.get_json()["detail"], refused.get_json()
    assert products.of_branch(projects.get(pid), branch) == []  # nothing recorded on the branch


def test_the_git_rebuild_path_is_never_reached_for_a_workspace_instance(
    app: Flask, admin: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A Workspace's instance is plain Odoo (SOURCE=plain, no origin): the staging rebuild, which pulls the branch from
    its origin, is refused before any job starts. No rebuild exists for one (decided: not built)."""
    from sudoo.instances import store as instance_store
    from sudoo.projects import staging

    _product()
    pid = _push(_store(app, admin), _body(), "rb1").get_json()["data"]["panel_project"]
    branch = next(iter(projects.get(pid)["branches"]))
    env = {"PROJECT": pid, "GIT_BRANCH": branch, "STAGE": "staging", "SOURCE": "plain", "ODOO_VERSION": "19.0"}
    monkeypatch.setattr(instance_store, "read_env", lambda name: env)
    refused = staging.rebuild_refusal("ws-x")
    assert refused is not None and "plain Odoo" in refused


def test_staff_look_up_a_tokenless_order_by_key_and_no_token_does(app: Flask, admin: Any) -> None:
    _product()
    client, headers = admin
    token = _store(app, admin)
    legacy = orders.create({**orders.check_new(_store_order(), "admin1"), "idempotency_key": "lk-1"}, "api:x", "api")
    found = client.get("/api/v1/orders/by-key?key=lk-1", headers=headers)
    assert found.status_code == 200 and found.get_json()["data"]["id"] == legacy["id"], found.get_json()
    assert client.get("/api/v1/orders/by-key?key=none-such", headers=headers).status_code == 404
    assert client.get("/api/v1/orders/by-key?key=", headers=headers).status_code == 400
    path = "/api/v1/orders/by-key?key=lk-1"
    refused = token.client.open(path, method="GET", headers=token.headers("GET", path, b""))
    assert refused.status_code == 403, refused.get_json()
    assert legacy["id"] not in str(refused.get_json())
    # a token that retries the key still gets only the refusal
    assert _push(token, _store_order(), "lk-1").status_code == 409
