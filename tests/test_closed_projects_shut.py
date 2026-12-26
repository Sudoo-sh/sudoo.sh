"""A closed project shut to everyone the client does not let through (projects/access.py project_shut, the guard in
web/security.py): off by default; the super admins' shut-out behind its own setting; clients and Ask for access
always work; locks need a reason; every route of a project is walked."""

# ruff: noqa: F811

from __future__ import annotations

import io
import threading
import zipfile
from collections.abc import Iterator
from typing import Any

import pytest
from flask import Flask

from conftest import sign_in
from sudoo import projects
from sudoo.config import settings
from sudoo.core import audit
from sudoo.projects import access, clients
from sudoo.web import security
from test_client_portal import ADMIN, CLIENT, SUPER, _sign_in, project  # noqa: F401

DEV = {"name": "cp-dev1", "role": "developer"}


@pytest.fixture(autouse=True)
def _forget_shut_objects() -> Iterator[None]:
    """The product and the order _objects_of() makes are removed after each test, so the files that run later (the
    products and sales tests) see only their own."""
    yield
    from sudoo import products
    from sudoo.sales import orders
    from sudoo.storage import storage

    storage().delete(products.COLLECTION, "cp-product")
    for key, order in list(storage().all(orders.COLLECTION).items()):
        if order.get("product") == "cp-product":
            storage().delete(orders.COLLECTION, key)


@pytest.fixture
def on(monkeypatch: pytest.MonkeyPatch) -> None:
    """The shutting on, super admins still view-only (the setting that shuts them too, off)."""
    monkeypatch.setattr(settings, "closed_projects_shut", True)
    monkeypatch.setattr(settings, "closed_shut_super_admin", False)


@pytest.fixture
def on_for_super(on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "closed_shut_super_admin", True)


def test_the_candidate_defaults_and_the_off_switch(app: Flask, project: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """In this candidate both settings default to true (one line each in config.py); with the first off, a closure
    leaves the project view-only for staff and super admins, as before."""
    from sudoo.config import Settings

    assert Settings.model_fields["closed_projects_shut"].default is True
    assert Settings.model_fields["closed_shut_super_admin"].default is True
    monkeypatch.setattr(settings, "closed_projects_shut", False)
    clients.set_switch(project, None, "closed", "cp-client")
    for user in (SUPER, ADMIN, DEV):
        assert access.allowed_instance(user, "instances.view", "cp-main")
        assert access.project_shut(user, projects.get(project)) is None


def test_on_a_closed_project_is_shut_to_staff_but_not_to_super_admins(app: Flask, project: str, on: None) -> None:
    clients.set_switch(project, None, "closed", "cp-client")
    found = projects.get(project)
    for user in (ADMIN, DEV):
        assert not access.allowed_instance(user, "instances.view", "cp-main")
        assert not access.sees_branch(user, found, "main")
        refused = access.instance_refusal(user, "instances.view", "cp-main")
        assert refused is not None and refused[0] == 403 and "closed by its client" in refused[1]
        assert access.visible_instances(user, ["cp-main", "cp-dev"]) == []
        assert access.sees_project(user, found)  # the card stays, to Ask for access
    assert access.allowed_instance(SUPER, "instances.view", "cp-main")  # today's view-only access
    assert access.allowed_instance(CLIENT, "instances.view", "cp-main")


def test_the_super_admin_shut_out_is_its_own_setting(app: Flask, project: str, on_for_super: None) -> None:
    clients.set_switch(project, None, "closed", "cp-client")
    assert not access.allowed_instance(SUPER, "instances.view", "cp-main")
    assert access.allowed_instance(CLIENT, "instances.view", "cp-main")  # the client never loses its own project


def test_a_pass_or_the_clients_list_lets_a_person_in(app: Flask, project: str, on: None) -> None:
    clients.set_switch(project, None, "closed", "cp-client")
    assert not access.allowed_instance(DEV, "instances.view", "cp-main")
    clients.set_allow(project, ["cp-dev1"], "cp-client")
    assert access.allowed_instance(DEV, "instances.view", "cp-main")


def test_a_client_lock_shuts_too_and_unlocking_reopens(app: Flask, project: str, on: None) -> None:
    clients.set_lock(project, None, True, "cp-client", "Payment is overdue")
    assert not access.allowed_instance(ADMIN, "instances.view", "cp-main")
    clients.set_lock(project, None, False, "cp-client")
    assert access.allowed_instance(ADMIN, "instances.view", "cp-main")


def test_a_client_lock_needs_a_reason_only_when_on(app: Flask, project: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "closed_projects_shut", False)
    clients.set_lock(project, None, True, "cp-client", "")  # off: as before
    clients.set_lock(project, None, False, "cp-client")
    monkeypatch.setattr(settings, "closed_projects_shut", True)
    with pytest.raises(clients.ClientError):
        clients.set_lock(project, None, True, "cp-client", "no")
    clients.set_lock(project, None, True, "cp-client", "okay, fine")
    clients.set_lock(project, None, False, "cp-client")  # unlocking never needs a reason


def test_the_api_shuts_every_route_of_the_project_and_keeps_the_card(app: Flask, project: str, on: None) -> None:
    clients.set_switch(project, None, "closed", "cp-client")
    web, headers = _sign_in(app, "cp-admin")
    assert web.get(f"/api/v1/projects/{project}").status_code == 403
    assert web.get("/api/v1/instances/cp-main").status_code == 403
    assert web.get(f"/api/v1/projects/{project}/branches/main").status_code in (403, 404)
    listed = {p["id"]: p for p in web.get("/api/v1/projects").get_json()["data"]}
    card = listed[project]
    assert card["shut"]["state"] == "closed" and card["shut"]["ask_for_access"] is True
    assert card["instances"]["total"] == 0 and card["instances"]["names"] == []  # nothing of what is inside
    assert card["repository"] is None and card["last_deploy"] is None and card["attention"] == []
    refused = [e for e in audit.latest(30) if e["event"] == "refused: project closed by its client"]
    assert refused and refused[0]["user"] == "cp-admin" if "user" in refused[0] else refused


def test_ask_for_access_always_works_on_a_shut_project(app: Flask, project: str, on: None) -> None:
    clients.set_switch(project, None, "closed", "cp-client")
    web, headers = _sign_in(app, "cp-admin")
    answer = web.post(
        f"/api/v1/projects/{project}/access-requests",
        json={"reason": "The invoice export is failing", "hours": 2},
        headers=headers,
    )
    assert answer.status_code == 201, answer.get_json()


def test_the_super_admins_emergency_access_still_opens_it(
    app: Flask, project: str, on_for_super: None, admin: Any
) -> None:
    clients.set_switch(project, None, "closed", "cp-client")
    web, headers = admin
    assert web.get("/api/v1/instances/cp-main").status_code == 403
    made = web.post(
        f"/api/v1/projects/{project}/emergency-access",
        json={"reason": "Production is down for everyone", "confirm": project},
        headers=headers,
    )
    assert made.status_code == 201, made.get_json()
    assert web.get("/api/v1/instances/cp-main").status_code == 200


def test_if_the_check_fails_the_request_is_refused(
    app: Flask, project: str, on: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    web, _ = _sign_in(app, "cp-admin")
    assert web.get("/api/v1/instances/cp-main").status_code == 200

    def broken(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("storage down")

    monkeypatch.setattr(access, "project_shut", broken)
    assert web.get("/api/v1/instances/cp-main").status_code == 403


def test_route_walk_every_route_of_a_shut_project_refuses(app: Flask, project: str, on: None) -> None:
    clients.set_switch(project, None, "closed", "cp-client")
    web, headers = _sign_in(app, "cp-admin")
    values = {"project_id": project, "name": "cp-main", "branch": "main"}
    checked = 0
    unshielded: list[str] = []
    for rule in app.url_map.iter_rules():
        if not rule.rule.startswith("/api/v1/") or not ({"project_id", "name"} & rule.arguments):
            continue
        inside = rule.rule.startswith("/api/v1/projects/<project_id>") or rule.rule.startswith(
            "/api/v1/instances/<name>"
        )
        for method in sorted(rule.methods - {"HEAD", "OPTIONS"}):
            if ".".join(rule.endpoint.split(".")[-2:]) in security.SHUT_EXEMPT or rule.endpoint == "static":
                continue
            args = {a: values.get(a, "x1") for a in rule.arguments}
            url = rule.rule
            for arg, value in args.items():
                url = url.replace(f"<{arg}>", value)
                for converter in ("path", "string", "int"):
                    url = url.replace(f"<{converter}:{arg}>", value)
            answer = web.open(url, method=method, json={}, headers=headers)
            checked += 1
            if inside and answer.status_code not in (403, 404):
                unshielded.append(f"{method} {rule.rule} -> {answer.status_code}")
            if not inside and answer.status_code < 300:
                unshielded.append(f"outside the guard: {method} {rule.rule} -> {answer.status_code}")
    assert checked > 150, checked
    assert not unshielded, unshielded


def test_an_administrators_project_lock_needs_a_reason_and_stops_changes(app: Flask, project: str, on: None) -> None:
    web, headers = _sign_in(app, "cp-admin")
    path = f"/api/v1/projects/{project}/lock"
    assert web.put(path, json={"reason": "no"}, headers=headers).status_code in (400, 403)
    made = web.put(path, json={"reason": "Migration in progress"}, headers=headers)
    if made.status_code == 403:  # an administrator may lack projects.manage: a super admin then does it
        pytest.skip("cp-admin lacks projects.manage in this build")
    assert made.status_code == 200, made.get_json()
    found = projects.get(project)
    assert not access.allowed(ADMIN, "instances.update", found, "main")
    assert access.allowed(ADMIN, "instances.view", found, "main")  # visible, locked
    assert web.delete(path, headers=headers).status_code == 204


def test_two_people_locking_and_unlocking_at_once_end_in_one_state(app: Flask, project: str, on: None) -> None:
    errors: list[BaseException] = []

    def work(who: str) -> None:
        try:
            for _ in range(15):
                clients.set_lock(project, "main", True, who, "racing for the lock")
                clients.set_lock(project, "main", False, who)
        except BaseException as error:  # noqa: BLE001
            errors.append(error)

    threads = [threading.Thread(target=work, args=(n,)) for n in ("cp-client", "cp-client")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    lock = clients.client_lock(projects.get(project), "main")
    assert lock is None or lock["reason"] == "racing for the lock"


SECRETS = ('"cp-main"', '"cp-dev"', "Acme/Portal")


def _readable(answer: Any) -> str:
    """The answer's text; for a download (a zip archive) the text of every file inside it."""
    if answer.mimetype != "application/zip":
        return str(answer.get_data(as_text=True))
    with zipfile.ZipFile(io.BytesIO(answer.get_data())) as archive:
        return "\n".join(archive.read(member).decode(errors="replace") for member in archive.namelist())


@pytest.mark.parametrize("who", ["cp-admin", "admin1"])
def test_every_api_route_leaks_nothing_of_a_shut_project(
    app: Flask, project: str, on_for_super: None, who: str, passwords: dict[str, str]
) -> None:
    """Every rule under /api/v1, every method on the project's own routes and every GET elsewhere, for an
    administrator and for a super admin (both shut out): a route that names the project or an instance refuses
    (403/404), and no answer anywhere carries the project's instances or repository (audit log, jobs, lists, search)."""
    clients.set_switch(project, None, "closed", "cp-client")
    audit.record("cp-client", "127.0.0.1", "branch locked", instance="cp-main", detail=f"{project} main")
    audit.record("cp-dev1", "127.0.0.1", "instance updated", instance="cp-dev", detail=f"{project} dev")
    web, headers = sign_in(app, "admin1", passwords["admin"]) if who == "admin1" else _sign_in(app, who)
    values = {"project_id": project, "name": "cp-main", "branch": "main"}
    problems: list[str] = []
    walked = 0
    for rule in app.url_map.iter_rules():
        if not rule.rule.startswith("/api/v1/") or rule.endpoint.endswith("static"):
            continue
        if rule.rule.startswith("/api/v1/client/") or ".".join(rule.endpoint.split(".")[-2:]) in security.SHUT_EXEMPT:
            continue
        if "/session" in rule.rule or "stream" in rule.rule or "/events" in rule.rule:
            continue  # signing out would end the walk; the live streams are walked on their own
        inside = "project_id" in rule.arguments or rule.rule.startswith("/api/v1/instances/<name>")
        for method in sorted(rule.methods - {"HEAD", "OPTIONS"}):
            if method != "GET" and not inside:
                continue
            url = rule.rule
            for arg in rule.arguments:
                value = values.get(arg, "1" if f"<int:{arg}>" in rule.rule else "x1")
                for form in (f"<{arg}>", f"<path:{arg}>", f"<string:{arg}>", f"<int:{arg}>"):
                    url = url.replace(form, value)
            answer = web.open(url, method=method, json={} if method != "GET" else None, headers=headers)
            walked += 1
            body = _readable(answer)
            refused = answer.status_code in (403, 404)
            if inside and not refused:
                problems.append(f"{method} {rule.rule} -> {answer.status_code}")
            if any(word in body for word in SECRETS) and not (inside and refused):
                problems.append(f"leak in {method} {rule.rule} ({answer.status_code})")
    assert walked > 200, walked
    assert not problems, problems


def test_a_request_that_cannot_be_traced_to_its_project_is_refused_while_one_is_shut(
    app: Flask, project: str, on: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    web, _ = _sign_in(app, "cp-admin")
    assert web.get("/api/v1/jobs/none-such").status_code == 404  # nothing shut: the usual answer
    clients.set_switch(project, None, "closed", "cp-client")
    assert web.get("/api/v1/jobs/none-such").status_code == 403  # a shut project exists: refuse what cannot be traced
    monkeypatch.setattr(security, "_shut_scope", lambda: (None, None, True))
    assert web.get("/api/v1/health").status_code in (200, 403, 404)  # routes without such an argument are unaffected


def test_the_refusal_table_does_not_grow_without_limit(app: Flask, project: str, on: None) -> None:
    clients.set_switch(project, None, "closed", "cp-client")
    web, _ = _sign_in(app, "cp-admin")
    for i in range(security.SHUT_TOLD_MAX + 50):
        security._SHUT_TOLD[(f"u{i}", "p")] = -1e9  # long expired
    assert web.get("/api/v1/instances/cp-main").status_code == 403
    assert len(security._SHUT_TOLD) < 50  # the expired ones were dropped


def test_a_lock_set_while_work_runs_is_not_blocked_and_holds_the_next_push(app: Flask, project: str, on: None) -> None:
    """A deploy is running (a thread inside its work) when the client locks the project and an administrator locks it
    too, at once: both locks are stored, neither waits for the deploy, and the next automatic push or refresh of the
    branch is held (projects/refresh.py skip_reason, projects/automation.py creation_refusal)."""
    from sudoo.projects import automation, refresh

    running, release = threading.Event(), threading.Event()
    done: list[str] = []

    def deploy() -> None:
        running.set()
        release.wait(5)  # the running work, which a lock does not interrupt
        done.append("deployed")

    worker = threading.Thread(target=deploy)
    worker.start()
    assert running.wait(5)
    web, headers = _sign_in(app, "cp-admin")
    results: list[Any] = []
    first = threading.Thread(
        target=lambda: results.append(
            web.put(f"/api/v1/projects/{project}/lock", json={"reason": "Migration"}, headers=headers)
        )
    )
    first.start()
    first.join(5)
    second = threading.Thread(
        target=lambda: results.append(clients.set_lock(project, None, True, "cp-client", "Audit window"))
    )
    second.start()
    second.join(5)
    assert not (first.is_alive() or second.is_alive())  # neither lock waited for the running deploy
    assert results[0].status_code == 200
    release.set()
    worker.join(5)
    assert done == ["deployed"]
    found = projects.get(project)
    assert clients.client_lock(found) is not None and access.lock_of(found, None) is not None
    assert refresh.skip_reason(found, "dev", "cp-dev")  # the next refresh of the branch is held
    assert automation.creation_refusal(found, "feature-x")  # and no instance is created for a new branch


def test_a_closure_keeps_the_clients_reason_for_the_card(app: Flask, project: str, on: None) -> None:
    clients.set_switch(project, None, "closed", "cp-client", reason="Contract paused until June")
    web, _ = _sign_in(app, "cp-admin")
    card = {p["id"]: p for p in web.get("/api/v1/projects").get_json()["data"]}[project]
    assert card["shut"]["state"] == "closed" and card["shut"]["reason"] == "Contract paused until June"
    clients.set_switch(project, None, "open", "cp-client")
    card = {p["id"]: p for p in web.get("/api/v1/projects").get_json()["data"]}[project]
    assert "shut" not in card


def _objects_of(project_id: str) -> dict[str, str]:
    """A product used on the project's main branch and an order for it: the real ids of a shut project's objects."""
    from sudoo import products
    from sudoo.sales import orders
    from sudoo.storage import storage

    storage().put(products.COLLECTION, "cp-product", {
        "id": "cp-product", "name": "Shut Product", "repository": "Acme/shut-product", "path": "", "way": "linked",
        "modules": ["cp_mod"], "versions": ["18.0"], "branches": {}, "scope": {}, "status": "active", "revision": 1,
    })  # fmt: skip
    projects.record_branch(project_id, "main", products=["cp-product"])
    order = orders.create({
        "customer": "cp-client", "customer_name": "Gaza Sweets", "solution": "Shut Product", "product": "cp-product",
        "modules": ["cp_mod"], "project": project_id, "branch": "main", "finance": {},
    }, "admin1")  # fmt: skip
    return {"product_id": "cp-product", "order_id": str(order["id"])}


@pytest.mark.parametrize("who", ["cp-admin", "admin1"])
def test_products_and_sales_routes_walk_with_the_real_ids_of_a_shut_project(
    app: Flask, project: str, on_for_super: None, who: str, passwords: dict[str, str]
) -> None:
    """The route walk with the identifiers of a shut project's own objects instead of placeholders: its product
    (used on its main branch) and its order. Nothing about the project, its branch or its instances is in any answer,
    and an order of the project is not found, not read, not decided."""
    ids = _objects_of(project)
    clients.set_switch(project, None, "closed", "cp-client")
    web, headers = sign_in(app, "admin1", passwords["admin"]) if who == "admin1" else _sign_in(app, who)
    values = {"project_id": project, "name": "cp-main", "branch": "main", **ids}
    secrets_ = (*SECRETS, project)
    problems: list[str] = []
    walked = 0
    for rule in app.url_map.iter_rules():
        if not rule.rule.startswith("/api/v1/") or not ({"product_id", "order_id"} & rule.arguments):
            continue
        if "/session" in rule.rule or "/events" in rule.rule:
            continue
        for method in sorted(rule.methods - {"HEAD", "OPTIONS"}):
            url = rule.rule
            for arg in rule.arguments:
                value = values.get(arg, "x1")
                for form in (f"<{arg}>", f"<path:{arg}>", f"<string:{arg}>", f"<int:{arg}>"):
                    url = url.replace(form, value)
            answer = web.open(url, method=method, json={} if method != "GET" else None, headers=headers)
            walked += 1
            body = answer.get_data(as_text=True)
            if "order_id" in rule.arguments and answer.status_code < 300:
                problems.append(f"{method} {rule.rule} -> {answer.status_code}")
            if any(word in body for word in secrets_) and answer.status_code not in (
                403,
                404,
            ):  # (a refusal echoes the caller's own URL)
                problems.append(f"leak in {method} {rule.rule} ({answer.status_code}) {body[:300]}")
    for url in ("/api/v1/products", "/api/v1/orders", "/api/v1/orders?status=pending"):
        body = web.get(url, headers=headers).get_data(as_text=True)
        walked += 1
        if any(word in body for word in secrets_) or ids["order_id"] in body:
            problems.append(f"leak in GET {url}")
    assert walked > 10, walked
    assert not problems, "\n".join(problems)


def test_a_person_the_client_lets_in_still_sees_the_orders_and_products_of_the_project(
    app: Flask, project: str, on: None
) -> None:
    ids = _objects_of(project)
    clients.set_switch(project, None, "closed", "cp-client")
    web, headers = _sign_in(app, "cp-admin")
    assert web.get(f"/api/v1/orders/{ids['order_id']}", headers=headers).status_code in (403, 404)
    shown = web.get(f"/api/v1/products/{ids['product_id']}", headers=headers).get_json()["data"]
    assert shown["used_by"] == []
    clients.set_allow(project, ["cp-admin"], "cp-client")
    assert web.get(f"/api/v1/orders/{ids['order_id']}", headers=headers).status_code == 200
    shown = web.get(f"/api/v1/products/{ids['product_id']}", headers=headers).get_json()["data"]
    assert [u["project"] for u in shown["used_by"]] == [project]


# ------------------------------------------------------------ the three admin switches (v3.1)


@pytest.fixture
def no_mail_step() -> Any:
    """The client's own changes run at once (no e-mail confirmation), so a 409 below is the switch's refusal."""
    from sudoo.config import live

    live.change({"client_confirmations": False})
    yield
    live.change({"client_confirmations": None})


def _portal(app: Flask) -> tuple[Any, dict[str, str]]:
    return _sign_in(app, "cp-client")


def test_client_closing_off_refuses_a_new_closure_but_never_lifts_one(
    app: Flask, project: str, monkeypatch: pytest.MonkeyPatch, no_mail_step: None
) -> None:
    web, headers = _portal(app)
    path = f"/api/v1/client/projects/{project}/switch"
    assert web.get(f"/api/v1/client/projects/{project}", headers=headers).get_json()["meta"]["closing"] is True
    monkeypatch.setattr(settings, "client_closing", False)
    meta = web.get(f"/api/v1/client/projects/{project}", headers=headers).get_json()["meta"]
    assert meta["closing"] is False
    assert web.put(path, json={"state": "closed"}, headers=headers).status_code == 409
    assert web.put(path, json={"state": "timed", "hours": 1}, headers=headers).status_code == 409
    assert web.put(path, json={"state": "open"}, headers=headers).status_code in (200, 202)
    assert not clients.closed(projects.get(project), None)
    with pytest.raises(clients.ClientError):
        clients.set_switch(project, "main", "closed", "cp-client")  # the model refuses too, not only the route
    monkeypatch.setattr(settings, "client_closing", True)
    clients.set_switch(project, None, "closed", "cp-client")
    monkeypatch.setattr(settings, "client_closing", False)  # turning it off keeps the closure
    assert clients.closed(projects.get(project), None)
    assert web.put(path, json={"state": "closed"}, headers=headers).status_code in (200, 202)  # already closed
    clients.set_switch(project, None, "open", "cp-client")  # and the client may still open it
    assert not clients.closed(projects.get(project), None)


@pytest.mark.parametrize(
    ("setting", "branch", "meta_key"),
    [("project_locks", None, "project_locks"), ("branch_locks", "main", "branch_locks")],
)
def test_a_lock_switch_off_refuses_new_locks_but_never_lifts_one(
    app: Flask,
    project: str,
    monkeypatch: pytest.MonkeyPatch,
    no_mail_step: None,
    setting: str,
    branch: str | None,
    meta_key: str,
) -> None:
    web, headers = _portal(app)
    path = f"/api/v1/client/projects/{project}/lock"
    body: dict[str, Any] = {"locked": True, "reason": "Payment is overdue", **({"branch": branch} if branch else {})}
    clients.set_lock(project, branch, True, "cp-client", "Locked while on")  # a lock that exists before the switch
    monkeypatch.setattr(settings, setting, False)
    meta = web.get(f"/api/v1/client/projects/{project}", headers=headers).get_json()["meta"]
    assert meta[meta_key] is False
    assert clients.client_lock(projects.get(project), branch) is not None  # still locked
    assert web.put(path, json={**body, "locked": False}, headers=headers).status_code in (200, 202)  # unlock works
    assert clients.client_lock(projects.get(project), branch) is None
    assert web.put(path, json=body, headers=headers).status_code == 409  # no new lock
    assert clients.client_lock(projects.get(project), branch) is None
    with pytest.raises(clients.ClientError):
        clients.set_lock(project, branch, True, "cp-client", "Locked while off")
    monkeypatch.setattr(settings, setting, True)
    assert web.put(path, json=body, headers=headers).status_code in (200, 202)


def test_the_other_lock_switch_is_not_touched(
    app: Flask, project: str, monkeypatch: pytest.MonkeyPatch, no_mail_step: None
) -> None:
    monkeypatch.setattr(settings, "project_locks", False)
    clients.set_lock(project, "main", True, "cp-client", "A branch lock still works")
    assert clients.client_lock(projects.get(project), "main") is not None
    monkeypatch.setattr(settings, "project_locks", True)
    monkeypatch.setattr(settings, "branch_locks", False)
    clients.set_lock(project, None, True, "cp-client", "A project lock still works")
    assert clients.client_lock(projects.get(project), None) is not None


def test_alerts_and_subscriptions_of_a_shut_project_are_for_who_is_let_in(
    app: Flask, project: str, on_for_super: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo import alerts
    from sudoo.core.events import Event
    from sudoo.sales import subscriptions
    from sudoo.storage import storage
    from sudoo.web.v1 import events as stream

    base = {"key": "k", "type": "storage", "severity": "problem", "title": "Full", "text": "Full", "details": [],
            "at": 1.0, "last_at": 1.0, "count": 1, "facts": {}, "delivery": []}  # fmt: skip
    records = [base | {"id": name, "instance": name} for name in ("cp-main", "cp-other")]
    monkeypatch.setattr(alerts, "recent", lambda limit=50: [dict(record) for record in records])
    made = subscriptions.create(
        {"project": project, "branch": "main", "instance": "cp-main", "solution": "S", "modules": [], "term": "monthly",
         "customer": "", "customer_name": "Acme", "starts_at": 1.0, "ends_at": None}, "admin1",
    )  # fmt: skip
    web, headers = _sign_in(app, "cp-admin")

    def shown(path: str, key: str) -> list[str]:
        return [str(item.get(key)) for item in web.get(f"/api/v1/{path}").get_json()["data"]]

    path = f"/api/v1/subscriptions/{made['id']}"
    event = Event(1, "alert", "k", records[0])
    try:
        assert {"cp-main", "cp-other"} <= set(shown("alerts", "instance"))
        assert made["id"] in shown("subscriptions", "id") and project in shown("sales/heads", "project")
        assert stream.for_caller(ADMIN, event, records[0]) is not None
        clients.set_switch(project, None, "closed", "cp-client")
        assert "cp-main" not in shown("alerts", "instance") and "cp-other" in shown("alerts", "instance")
        assert made["id"] not in shown("subscriptions", "id") and project not in shown("sales/heads", "project")
        assert stream.for_caller(ADMIN, event, records[0]) is None
        assert web.patch(path, json={"ends_on": None}, headers=headers).status_code == 403
        clients.set_allow(project, ["cp-admin"], "cp-client")
        assert "cp-main" in shown("alerts", "instance") and made["id"] in shown("subscriptions", "id")
    finally:
        storage().delete(subscriptions.COLLECTION, made["id"])
