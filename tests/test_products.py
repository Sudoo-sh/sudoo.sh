"""Products (products/): defined by hand, their Odoo versions mapped to repository branches, limited to branches and
stages, added to branches (which rebuilds their instances: products/apply.py). Docker, Odoo and GitHub never run:
jobs are recorded, and the apply job's steps are stand-ins that record what they were asked to do."""

from __future__ import annotations

import base64
import shutil
import subprocess
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient

from conftest import sign_in
from sudoo import accounts, products, projects, starter_data
from sudoo.config import live, settings
from sudoo.core import jobs
from sudoo.core.jobs import Job, JobError
from sudoo.core.state import STATE
from sudoo.instances import monitor, planning, store
from sudoo.products import apply, catalog
from sudoo.products import status as status_module
from sudoo.storage import storage

Client = tuple[FlaskClient, dict[str, str]]
NAMES = ("pr-main", "pr-stage")
PNG = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\0" * 32).decode()
SVG = "data:image/svg+xml;base64," + base64.b64encode(b"<svg onload='alert(1)'/>").decode()


def _instance(name: str, stage: str, branch: str, project_id: str, version: str = "19.0") -> None:
    folder = store.folder(name)
    (folder / "addons").mkdir(parents=True, exist_ok=True)
    (folder / "docker-compose.yml").write_text("services: {}\n")
    subprocess.run(["git", "init", "-q", str(folder / "addons")], check=True)
    store.write_env(
        name,
        {
            "ODOO_VERSION": version,
            "EDITION": "community",
            "DB_NAME": name.replace("-", "_"),
            "GATEWAY_PORT": 39900 + 2 * NAMES.index(name),
            "ODOO_PORT": 39901 + 2 * NAMES.index(name),
            "GIT_BRANCH": branch,
            "AUTO_UPDATE": "true",
            "AUTO_UPGRADE": "true",
            "AUTO_PAUSE": "true",
            "DELETE_AFTER_DAYS": "30",
            "CREATED_AT": int(time.time() - 3600),
            "STAGE": stage,
            "PROJECT": project_id,
        },
    )


CHECKS: dict[str, str] = {}
"""The status each version gets when a product is read (catalog.read stands in for GitHub): passed unless said."""


@pytest.fixture(autouse=True)
def clean(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    CHECKS.clear()

    def read(product: dict[str, Any], known: list[str]) -> dict[str, Any]:
        return {"manifest": None, "read_at": 1, "checks": {
            v: {"status": CHECKS.get(v, "passed"), "checks": [], "branch": v, "commit": "c" * 40, "at": 1}
            for v in product.get("versions") or []}}  # fmt: skip

    monkeypatch.setattr(catalog, "read", read)
    yield
    for name in NAMES:
        shutil.rmtree(store.folder(name), ignore_errors=True)
        STATE.remove(name)
        monitor.STATUS.pop(name, None)
    for key in list(storage().all(projects.COLLECTION)):
        projects.remove(key)
    for key in list(storage().all(products.COLLECTION)):
        storage().delete(products.COLLECTION, key)
    live.change(dict.fromkeys(live.overrides()))


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str, Any, tuple[Any, ...]]]:
    calls: list[tuple[str, str, Any, tuple[Any, ...]]] = []

    def fake_start(instance: str, action: str, kind: str, fn: Any, *args: Any, user: str = "system",
                   **_: Any) -> Job:  # fmt: skip
        calls.append((instance, action, fn, args))
        return Job(instance, action, kind, user)

    monkeypatch.setattr(jobs, "start", fake_start)
    return calls


@pytest.fixture(scope="module")
def maintainer(app: Flask) -> Client:
    accounts.create("prodmaint", "maintainer", "granite-violet-ember-71")
    return sign_in(app, "prodmaint", "granite-violet-ember-71")


@pytest.fixture(scope="module")
def developer(app: Flask) -> Client:
    accounts.create("proddev", "developer", "willow-copper-dune-38")
    return sign_in(app, "proddev", "willow-copper-dune-38")


def _body(**values: Any) -> dict[str, Any]:
    return {"name": "CRM Plus", "repository": "Acme/crm-plus", "modules": ["crm_plus"], "versions": ["19.0"], **values}


def _create(admin: Client, active: bool = True, **values: Any) -> dict[str, Any]:
    client, headers = admin
    answer = client.post("/api/v1/products", json=_body(**values), headers=headers)
    assert answer.status_code == 201, answer.get_json()
    found: dict[str, Any] = answer.get_json()["data"]
    assert found["status"] == "draft" and found["sales_status"] == "not_for_sale"
    if active:
        made = client.put(f"/api/v1/products/{found['id']}/status", json={"status": "active"}, headers=headers)
        assert made.status_code == 200, made.get_json()
        found = made.get_json()["data"]
    return found


def _project() -> str:
    project = projects.create(repository="Acme/ERP", odoo_version="19.0", edition="community", origin="linked",
                              user="t")  # fmt: skip
    return str(project["id"])


# ---------------------------------------------------------------- defining products


def test_a_product_is_defined_by_hand_and_its_versions_map_to_branches(admin: Client) -> None:
    client, headers = admin
    product = _create(admin, versions=["19.0", "20.0"], branches={"20.0": "odoo-20", "19.0": "19.0"}, logo=PNG,
                      description="Better CRM", path="addons", scope={"stages": ["staging", "production"]})  # fmt: skip
    assert product["id"] == "crm-plus" and product["way"] == "linked"  # PRODUCTS_MODULE_WAY
    # 19.0 follows the pattern ({version}), so only the branch named differently is kept as the product's own
    assert product["branches"] == {"19.0": "19.0", "20.0": "odoo-20"} and product["own_branches"] == {"20.0": "odoo-20"}
    assert product["scope"] == {"stages": ["production", "staging"], "branches": []}
    assert product["repository"]["url"] == "https://github.com/Acme/crm-plus" and product["revision"] == 2
    live.change({"products_branch_pattern": "odoo-{major}"})
    found = client.get("/api/v1/products/crm-plus").get_json()["data"]
    assert found["branches"] == {"19.0": "odoo-19", "20.0": "odoo-20"}
    listed = client.get("/api/v1/products").get_json()
    assert [p["id"] for p in listed["data"]] == ["crm-plus"] and listed["meta"]["branch_pattern"] == "odoo-{major}"
    entries = [e for e in storage().logs(limit=20) if e["event"] == "product created"]
    assert entries and "crm-plus" in entries[0]["detail"]
    del headers


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"logo": SVG}, "SVG"),
        ({"logo": "data:image/png;base64," + base64.b64encode(b"GIF89a").decode()}, "kind of image"),
        ({"modules": ["Bad-Name"]}, "module"),
        ({"modules": []}, "modules"),
        ({"versions": ["latest"]}, "versions"),
        ({"repository": "not a repo"}, "repository"),
        ({"path": "../etc"}, "path"),
        ({"branches": {"19.0": "--upload-pack=x"}}, "branch"),
        ({"scope": {"stages": ["prod"]}}, "scope.stages"),
        ({"scope": {"branches": ["a b"]}}, "scope.branches"),
        ({"way": "copy"}, "way"),
        ({"price": 3}, "Unknown field"),
    ],
)
def test_wrong_values_are_refused(admin: Client, values: dict[str, Any], message: str) -> None:
    client, headers = admin
    answer = client.post("/api/v1/products", json=_body(**values), headers=headers)
    assert answer.status_code == 400 and message in answer.get_json()["detail"]
    assert not storage().all(products.COLLECTION)


def test_the_administrator_can_lock_how_modules_are_added(admin: Client) -> None:
    client, headers = admin
    live.change({"products_module_way": "submodule", "products_module_way_locked": True})
    product = _create(admin)
    assert product["way"] == "submodule"
    refused = client.patch("/api/v1/products/crm-plus", json={"way": "linked"}, headers=headers)
    assert refused.status_code == 409 and "PRODUCTS_MODULE_WAY_LOCKED" in refused.get_json()["detail"]
    other = client.post("/api/v1/products", json=_body(name="Other", way="linked"), headers=headers)
    assert other.status_code == 409
    live.change({"products_module_way_locked": False})
    assert client.patch("/api/v1/products/crm-plus", json={"way": "linked"}, headers=headers).status_code == 200


def test_only_products_managers_define_products(admin: Client, maintainer: Client, developer: Client) -> None:
    _create(admin)
    for client, headers in (maintainer, developer):
        assert client.get("/api/v1/products").status_code == 200  # everyone who sees instances reads them
        assert client.post("/api/v1/products", json=_body(name="X"), headers=headers).status_code == 403
        assert client.patch("/api/v1/products/crm-plus", json={"name": "Y"}, headers=headers).status_code == 403
        assert client.delete("/api/v1/products/crm-plus", headers=headers).status_code == 403
    refusals = [e for e in storage().logs(limit=30) if e["event"].startswith("refused:") and not e["ok"]]
    assert refusals


def test_names_are_unique_and_the_limit_holds(admin: Client) -> None:
    client, headers = admin
    _create(admin)
    assert client.post("/api/v1/products", json=_body(name="crm plus"), headers=headers).status_code == 409
    live.change({"products_max": 1})
    answer = client.post("/api/v1/products", json=_body(name="Other"), headers=headers)
    assert answer.status_code == 409 and "PRODUCTS_MAX" in answer.get_json()["detail"]


def test_a_change_made_from_an_old_revision_is_refused(admin: Client) -> None:
    client, headers = admin
    _create(admin)
    first = client.patch("/api/v1/products/crm-plus", json={"description": "A", "revision": 2}, headers=headers)
    assert first.status_code == 200 and first.get_json()["data"]["revision"] == 3
    stale = client.patch("/api/v1/products/crm-plus", json={"description": "B", "revision": 2}, headers=headers)
    assert stale.status_code == 409 and "meanwhile" in stale.get_json()["detail"]
    assert (products.get("crm-plus") or {})["description"] == "A"
    same = client.patch("/api/v1/products/crm-plus", json={"description": "A"}, headers=headers)
    assert same.get_json()["data"]["revision"] == 3  # nothing changed: no new revision


def test_two_changes_at_the_same_moment_both_stay(admin: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    """A change of the name reads the product; a change of the description lands meanwhile; neither is lost."""
    _create(admin)
    original = products.cleaned
    other: list[threading.Thread] = []

    def slow(data: Any, current: Any = None) -> dict[str, Any]:
        if "name" in data and not other:  # the first change: the second one starts while it holds the product
            thread = threading.Thread(target=lambda: products.change("crm-plus", {"description": "Meanwhile"}, "b"))
            other.append(thread)
            thread.start()
            time.sleep(0.2)
        return original(data, current)

    monkeypatch.setattr(products, "cleaned", slow)
    products.change("crm-plus", {"name": "CRM Pro"}, "a")
    other[0].join(10)
    found = products.get("crm-plus") or {}
    assert found["name"] == "CRM Pro" and found["description"] == "Meanwhile" and found["revision"] == 4


# ---------------------------------------------------------------- products of a branch


def test_adding_a_product_to_a_branch_rebuilds_its_instances(admin: Client, started: list[Any]) -> None:
    client, headers = admin
    pid = _project()
    projects.record_branch(pid, "main", stage="staging")
    _instance("pr-main", "staging", "main", pid)
    _create(admin, scope={"stages": ["staging", "production"]})
    answer = client.post(f"/api/v1/projects/{pid}/branches/main/products", json={"product": "crm-plus"},
                         headers=headers)  # fmt: skip
    assert answer.status_code == 202, answer.get_json()
    data = answer.get_json()["data"]
    assert [p["id"] for p in data["products"]] == ["crm-plus"] and data["products"][0]["repository_branch"] == "19.0"
    assert [(name, action, fn) for name, action, fn, _ in started] == [("pr-main", "Apply products", apply.apply)]
    project = projects.get(pid) or {}
    assert products.of_branch(project, "main") == ["crm-plus"]
    assert project["branches"]["main"]["products_changed_by"] == "admin1"
    assert any(e["event"] == "product added to a branch" for e in storage().logs(limit=10))
    # adding it again changes nothing and starts nothing
    again = client.post(f"/api/v1/projects/{pid}/branches/main/products", json={"product": "crm-plus"},
                        headers=headers)  # fmt: skip
    assert again.status_code == 200 and len(started) == 1
    # a product used by a branch cannot be deleted
    assert client.delete("/api/v1/products/crm-plus", headers=headers).status_code == 409
    removed = client.delete(f"/api/v1/projects/{pid}/branches/main/products/crm-plus", headers=headers)
    assert removed.status_code == 202 and removed.get_json()["data"]["products"] == [] and len(started) == 2
    assert client.delete(f"/api/v1/projects/{pid}/branches/main/products/crm-plus", headers=headers).status_code == 404
    assert client.delete("/api/v1/products/crm-plus", headers=headers).status_code == 204


def test_the_scope_and_the_versions_of_a_product_are_kept(admin: Client, started: list[Any]) -> None:
    client, headers = admin
    pid = _project()
    _create(admin, scope={"stages": ["production"], "branches": ["release/*"]})
    _create(admin, name="Old", versions=["17.0"])
    listed = client.get(f"/api/v1/projects/{pid}/branches/feature/products").get_json()["data"]
    reasons = {item["id"]: item["refusal"] for item in listed["available"]}
    assert "scope" in reasons["crm-plus"] and "19.0" in reasons["old"]
    for product_id in ("crm-plus", "old"):
        refused = client.post(f"/api/v1/projects/{pid}/branches/feature/products", json={"product": product_id},
                              headers=headers)  # fmt: skip
        assert refused.status_code == 409
    projects.record_branch(pid, "release/1", stage="production")
    fits = client.post(f"/api/v1/projects/{pid}/branches/release/1/products", json={"product": "crm-plus"},
                       headers=headers)  # fmt: skip
    assert fits.status_code == 200 and fits.get_json()["data"]["products"][0]["id"] == "crm-plus"  # no instance
    assert started == []


def test_only_the_project_s_leads_change_a_branch_s_products(
    admin: Client, maintainer: Client, developer: Client, started: list[Any]
) -> None:
    pid = _project()
    _create(admin)
    client, headers = developer
    assert client.get(f"/api/v1/projects/{pid}/branches/main/products").status_code == 200
    refused = client.post(f"/api/v1/projects/{pid}/branches/main/products", json={"product": "crm-plus"},
                          headers=headers)  # fmt: skip
    assert refused.status_code == 403
    client, headers = maintainer  # projects.manage: may add a product, may not define one
    allowed = client.post(f"/api/v1/projects/{pid}/branches/main/products", json={"product": "crm-plus"},
                          headers=headers)  # fmt: skip
    assert allowed.status_code == 200


def test_products_added_at_the_same_moment_are_all_kept(admin: Client, started: list[Any]) -> None:
    pid = _project()
    for name in ("One", "Two", "Three", "Four"):
        _create(admin, name=name)
    gate = threading.Barrier(4)

    def add(product_id: str) -> None:
        gate.wait()
        products.set_branch_products(pid, "main", lambda before: [*before, product_id], "t")

    threads = [threading.Thread(target=add, args=(p,)) for p in ("one", "two", "three", "four")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
    assert sorted(products.of_branch(projects.get(pid) or {}, "main")) == ["four", "one", "three", "two"]


def test_a_product_deleted_while_it_is_added_is_not_left_on_the_branch(admin: Client) -> None:
    pid = _project()
    _create(admin)
    with products.LOCK:  # the deletion holds the products while the addition waits
        done: list[Any] = []
        thread = threading.Thread(target=lambda: done.append(_try_add(pid)))
        thread.start()
        time.sleep(0.1)
        storage().delete(products.COLLECTION, "crm-plus")
    thread.join(10)
    assert isinstance(done[0], products.ProductError) and done[0].status == 404
    assert products.of_branch(projects.get(pid) or {}, "main") == []


def _try_add(pid: str) -> Any:
    try:
        return products.set_branch_products(pid, "main", lambda before: [*before, "crm-plus"], "t")
    except products.ProductError as error:
        return error


def test_products_turned_off(admin: Client) -> None:
    client, headers = admin
    live.change({"products_enabled": False})
    assert client.get("/api/v1/products").status_code == 404
    assert client.post("/api/v1/products", json=_body(), headers=headers).status_code == 404


# ---------------------------------------------------------------- what an instance gets


def test_a_new_instance_s_plan_has_its_branch_s_products(admin: Client) -> None:
    pid = _project()
    _create(admin, versions=["19.0"], branches={"19.0": "stable-19"})
    products.set_branch_products(pid, "main", ["crm-plus"], "t")
    plan = planning.build(repo="https://github.com/Acme/ERP", branch="main", version="19.0", edition="community",
                          stage="development", user="t", project=pid,
                          switches={"delete_after_days": 0, "auto_update": False, "auto_upgrade": False,
                                    "auto_pause": False})  # fmt: skip
    store.release_ports(plan["ports"])
    assert plan["products"] == [
        {"id": "crm-plus", "name": "CRM Plus", "way": "linked", "address": "https://github.com/Acme/crm-plus",
         "branch": "stable-19", "path": "", "modules": ["crm_plus"], "commit": ""}
    ]  # fmt: skip


def _module(folder: Path, name: str) -> None:
    (folder / name).mkdir(parents=True, exist_ok=True)
    (folder / name / "__manifest__.py").write_text("{'name': 'x'}\n")


def test_linked_products_are_added_to_the_addons_path(admin: Client) -> None:
    pid = _project()
    _instance("pr-main", "development", "main", pid)
    root = apply.linked_root("pr-main")
    _module(root / "crm-plus" / "addons", "crm_plus")
    STATE.update("pr-main", products=[{"id": "crm-plus", "way": "linked", "path": "addons", "name": "CRM Plus"},
                                      {"id": "sub", "way": "submodule", "path": "", "name": "Sub"}])  # fmt: skip
    assert apply.addon_paths("pr-main") == ["/mnt/extra-addons/.sudoo-products/crm-plus/addons"]
    apply._ignore(store.addons_dir("pr-main"))
    apply._ignore(store.addons_dir("pr-main"))
    exclude = (store.addons_dir("pr-main") / ".git" / "info" / "exclude").read_text()
    assert exclude.count("/.sudoo-products/") == 1


def test_the_uninstall_script_takes_names_as_data() -> None:
    script = apply.uninstall_script(["crm_plus", "b_mod"])
    assert '["b_mod", "crm_plus"]' in script and "button_immediate_uninstall" in script
    compile(script, "<uninstall>", "exec")


class _Steps:
    """What the apply job asked for, in order."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, fail_at: str = "") -> None:
        self.calls: list[str] = []
        self.fail_at = fail_at

        def record(what: str) -> Any:
            def step(*args: Any, **kwargs: Any) -> Any:
                self.calls.append(what)
                if what == self.fail_at:
                    raise JobError(f"{what} failed")
                return [Path("pr_main__before-update.zip")] if what == "backup" else None

            return step

        from sudoo.instances import backups, operations

        monkeypatch.setattr(backups, "create", record("backup"))
        monkeypatch.setattr(backups, "restore", record("restore"))
        monkeypatch.setattr(apply, "_add", lambda job, name, entry: self.calls.append(f"add {entry['id']}"))
        monkeypatch.setattr(apply, "_remove_code", lambda job, name, entry: self.calls.append(f"remove {entry['id']}"))
        monkeypatch.setattr(apply, "install", record("install"))
        monkeypatch.setattr(apply, "_uninstall", record("uninstall"))
        monkeypatch.setattr(operations, "refresh_addons_path", lambda job, name: None)
        monkeypatch.setattr(operations, "_start_odoo", record("start"))
        monkeypatch.setattr(operations, "_paused", lambda name: False)
        from sudoo import engines

        class Engine:
            def stop(self, *args: Any, **kwargs: Any) -> None:
                self_calls.append("stop")

        self_calls = self.calls
        monkeypatch.setattr(engines, "of", lambda name: Engine())


def test_the_apply_job_backs_up_first_then_changes_code_and_modules(
    admin: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    pid = _project()
    _instance("pr-main", "development", "main", pid)
    _create(admin)
    _create(admin, name="Old Thing", modules=["old_thing"])
    products.set_branch_products(pid, "main", ["crm-plus"], "t")
    STATE.update("pr-main", products=[products.plan_entry(products.get("old-thing") or {}, "19.0")])
    steps = _Steps(monkeypatch)
    job = Job("pr-main", "Apply products", "products", "t")
    apply.apply(job, "pr-main")
    assert steps.calls == ["stop", "backup", "add crm-plus", "uninstall", "remove old-thing", "install", "start"]
    assert [e["id"] for e in apply.applied("pr-main")] == ["crm-plus"]
    steps.calls.clear()
    apply.apply(job, "pr-main")  # nothing left to change: no backup, no restart
    assert steps.calls == []


@pytest.mark.parametrize(("stop_first", "fail_at"), [(True, ""), (True, "backup"), (False, "")])
def test_odoo_stops_before_the_backup_of_a_products_change(
    admin: Client, monkeypatch: pytest.MonkeyPatch, stop_first: bool, fail_at: str
) -> None:
    pid = _project()
    _instance("pr-main", "development", "main", pid)
    _create(admin)
    products.set_branch_products(pid, "main", ["crm-plus"], "t")
    monkeypatch.setattr(settings, "update_stop_before_backup", stop_first)
    steps = _Steps(monkeypatch, fail_at=fail_at)
    job = Job("pr-main", "Apply products", "products", "t")
    if fail_at:
        with pytest.raises(JobError, match="backup failed"):
            apply.apply(job, "pr-main")
        assert steps.calls == ["stop", "backup", "start"]  # nothing changed: it serves again
        return
    apply.apply(job, "pr-main")
    assert steps.calls == [*(["stop"] if stop_first else []), "backup", "add crm-plus", "install", "start"]


def test_products_without_modules_do_not_stop_odoo_for_the_backup(
    admin: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    pid = _project()
    _instance("pr-main", "development", "main", pid)
    _create(admin)
    entry = {**products.plan_entry(products.get("crm-plus") or {}, "19.0"), "modules": []}
    monkeypatch.setattr(apply, "changes", lambda name: ([entry], [entry], []))
    steps = _Steps(monkeypatch)
    apply.apply(Job("pr-main", "Apply products", "products", "t"), "pr-main")
    assert steps.calls == ["backup", "add crm-plus", "start"]


def test_a_failed_apply_puts_the_instance_back(admin: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    pid = _project()
    _instance("pr-main", "development", "main", pid)
    _create(admin)
    products.set_branch_products(pid, "main", ["crm-plus"], "t")
    steps = _Steps(monkeypatch, fail_at="install")
    job = Job("pr-main", "Apply products", "products", "t")
    with pytest.raises(JobError) as failed:
        apply.apply(job, "pr-main")
    assert "put back from the backup taken first" in str(failed.value)
    assert steps.calls[:4] == ["stop", "backup", "add crm-plus", "install"] and "restore" in steps.calls
    assert apply.applied("pr-main") == []  # the product counts as not applied: the next apply tries again
    assert any(e["event"] == "products not applied" for e in storage().logs(limit=10))


def test_what_was_written_after_a_failed_products_change_is_kept(
    admin: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo.instances import disk_use, restore_preview

    pid = _project()
    _instance("pr-main", "development", "main", pid)
    _create(admin)
    products.set_branch_products(pid, "main", ["crm-plus"], "t")
    monkeypatch.setattr(disk_use, "usage", lambda name: {"total_bytes": 1})
    monkeypatch.setattr(restore_preview, "free_disk", lambda: 100)
    steps = _Steps(monkeypatch, fail_at="start")  # Odoo runs with the products, but does not answer in time
    with pytest.raises(JobError) as failed:
        apply.apply(Job("pr-main", "Apply products", "products", "t"), "pr-main")
    assert steps.calls == [
        "stop", "backup", "add crm-plus", "install", "start", "stop", "backup", "restore", "start",
    ]  # fmt: skip
    assert "Records written after the change are in the backup" in str(failed.value)


# ---------------------------------------------------------------- checks and manifests


def test_a_version_that_failed_its_checks_is_kept_out_of_production(admin: Client, started: list[Any]) -> None:
    client, headers = admin
    pid = _project()
    projects.record_branch(pid, "main", stage="production")
    projects.record_branch(pid, "dev", stage="development")
    _create(admin)
    CHECKS["19.0"] = "failed"
    refused = client.post(f"/api/v1/projects/{pid}/branches/main/products", json={"product": "crm-plus"},
                          headers=headers)  # fmt: skip
    assert refused.status_code == 409 and "PRODUCTS_CHECKS_BLOCK_PRODUCTION" in refused.get_json()["detail"]
    warned = client.post(f"/api/v1/projects/{pid}/branches/dev/products", json={"product": "crm-plus"},
                         headers=headers)  # fmt: skip
    assert warned.status_code == 200 and "failed its checks" in warned.get_json()["data"]["warnings"][0]
    live.change({"products_checks_block_production": False})
    allowed = client.post(f"/api/v1/projects/{pid}/branches/main/products", json={"product": "crm-plus"},
                          headers=headers)  # fmt: skip
    assert allowed.status_code == 200
    found = client.get("/api/v1/products/crm-plus").get_json()["data"]
    assert found["checks"]["19.0"]["status"] == "failed" and found["checked"] == "failed"
    assert {u["branch"] for u in found["used_by"]} == {"main", "dev"}


def test_a_product_is_made_from_its_repository_s_manifest(
    admin: Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from test_product_manifest import _repository

    address = _repository(tmp_path)
    real_default, real_read = catalog.default_manifest, products_catalog_read
    monkeypatch.setattr(catalog, "default_manifest", lambda _address, branch="": real_default(address, branch))
    monkeypatch.setattr(catalog, "read", real_read)
    monkeypatch.setattr(products, "address", lambda product: address)
    client, headers = admin
    _create(admin, name="Arabic Reports")
    answer = client.post("/api/v1/products", json={"repository": "acme/crm-plus", "from_manifest": True,
                                                   "branch": "19.0"}, headers=headers)  # fmt: skip
    assert answer.status_code == 201, answer.get_json()
    data = answer.get_json()["data"]
    assert data["id"] == "crm-plus" and data["name_ar"] == "إدارة العملاء بلس" and data["from_manifest"]
    assert data["checked"] == "passed" and data["category"] == "crm" and data["author"]["name"] == "Acme Integrators"
    assert data["logo"] == "/api/v1/products/crm-plus/assets/logo" and len(data["screenshots"]) == 2
    image = client.get("/api/v1/products/crm-plus/assets/banner")
    assert image.status_code == 200 and image.mimetype == "image/png"
    assert image.headers["X-Content-Type-Options"] == "nosniff"
    assert client.get("/api/v1/products/crm-plus/assets/screenshot/9").status_code == 404
    assert "&lt;script&gt;" in data["changelog_html"]
    assert starter_data.get("crm-plus-crm-demo") is not None  # the template it offers
    # a field set by hand stays on top of the manifest until cleared
    changed = client.patch("/api/v1/products/crm-plus", json={"name": "CRM Plus Gold"}, headers=headers)
    assert changed.get_json()["data"]["overrides"] == ["name"]
    refreshed = client.post("/api/v1/products/crm-plus/refresh", headers=headers).get_json()["data"]
    assert refreshed["name"] == "CRM Plus Gold"
    cleared = client.patch("/api/v1/products/crm-plus", json={"name": None}, headers=headers).get_json()["data"]
    assert cleared["name"] == "CRM Plus" and cleared["overrides"] == []
    storage().delete(starter_data.COLLECTION, "crm-plus-crm-demo")


def test_a_repository_without_a_manifest_is_refused(admin: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    def missing(address: str, branch: str = "") -> dict[str, Any]:
        raise RuntimeError("The repository has no sudoo-product.yaml at the top of its default branch.")

    monkeypatch.setattr(catalog, "default_manifest", missing)
    client, headers = admin
    answer = client.post("/api/v1/products", json={"repository": "acme/x", "from_manifest": True}, headers=headers)
    assert answer.status_code == 422 and "sudoo-product.yaml" in answer.get_json()["detail"]


products_catalog_read = catalog.read


# ---------------------------------------------------------------- lifecycle and sales statuses


@pytest.fixture
def partner(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """A panel on the Partner plan; the store records what it is told and counts subscriptions as said."""
    from sudoo import entitlements
    from sudoo.products import store

    found = entitlements.current()
    values = {**found.values, "plan": "partner"}
    monkeypatch.setattr(entitlements, "current", lambda: entitlements.Current(values, "hub", linked=True))
    told: dict[str, Any] = {"published": [], "active": 0, "down": False}

    def publish(product: dict[str, Any], sales_status: str, reason: str) -> None:
        if told["down"]:
            raise store.StoreUnavailable("the hub cannot be reached")
        told["published"].append((product["id"], sales_status, reason))

    monkeypatch.setattr(store, "publish", publish)
    monkeypatch.setattr(store, "active_subscriptions", lambda product_id: told["active"])
    return told


def _status(client: FlaskClient, headers: dict[str, str], body: dict[str, Any], what: str = "status") -> Any:
    return client.put(f"/api/v1/products/crm-plus/{what}", json=body, headers=headers)


PRICE = {
    "currency": "USD",
    "terms": {"monthly": 49, "lifetime": 990},
    "update_policy": "follow",
    "options": [{"id": "support", "name": "Priority support", "kind": "percent", "value": 20}],
}


def test_a_draft_is_seen_only_by_its_editors_and_never_added(admin: Client, developer: Client) -> None:
    client, headers = admin
    pid = _project()
    _create(admin, active=False)
    dev_client, _ = developer
    assert dev_client.get("/api/v1/products/crm-plus").status_code == 404
    assert "crm-plus" not in [p["id"] for p in dev_client.get("/api/v1/products").get_json()["data"]]
    refused = client.post(f"/api/v1/projects/{pid}/branches/main/products", json={"product": "crm-plus"},
                          headers=headers)  # fmt: skip
    assert refused.status_code == 409 and "draft" in refused.get_json()["detail"]


def test_the_lifecycle_moves_and_why_each_is_refused(admin: Client, started: list[Any]) -> None:
    client, headers = admin
    pid = _project()
    _create(admin)
    assert _status(client, headers, {"status": "active"}).status_code == 409  # active already
    products.set_branch_products(pid, "main", ["crm-plus"], "t")
    to_draft = _status(client, headers, {"status": "draft"})
    assert to_draft.status_code == 409 and "on branches" in to_draft.get_json()["detail"]
    assert _status(client, headers, {"status": "archived"}).status_code == 400  # a reason is needed
    archived = _status(client, headers, {"status": "archived", "reason": "Replaced by CRM Plus 2"})
    assert archived.status_code == 200 and archived.get_json()["data"]["status"] == "archived"
    history = archived.get_json()["data"]["history"][-1]
    assert history["from"] == "active" and history["to"] == "archived" and history["by"] == "admin1"
    assert history["reason"] == "Replaced by CRM Plus 2"
    # the branch keeps it; nothing new gets it
    assert products.of_branch(projects.get(pid) or {}, "main") == ["crm-plus"]
    refused = client.post(f"/api/v1/projects/{pid}/branches/dev/products", json={"product": "crm-plus"},
                          headers=headers)  # fmt: skip
    assert refused.status_code == 409 and "archived" in refused.get_json()["detail"]
    entries = [e for e in storage().logs(limit=10) if e["event"] == "product status changed"]
    assert entries and "Replaced by CRM Plus 2" in entries[0]["detail"]


def test_sales_need_the_partner_plan_an_administrator_checks_and_a_price(
    admin: Client, maintainer: Client, partner: dict[str, Any]
) -> None:
    client, headers = admin
    _create(admin)
    m_client, m_headers = maintainer
    assert _status(m_client, m_headers, {"sales_status": "on_sale", "pricing": PRICE}, "sales").status_code == 403
    no_price = _status(client, headers, {"sales_status": "on_sale"}, "sales")
    assert no_price.status_code == 409 and "not yet: 19.0" in no_price.get_json()["detail"]  # never checked
    products.refresh("crm-plus", "t")  # checks pass (the stand-in of the repository)
    assert _status(client, headers, {"sales_status": "on_sale"}, "sales").status_code == 400  # no price
    on_sale = _status(client, headers, {"sales_status": "on_sale", "pricing": PRICE}, "sales")
    assert on_sale.status_code == 200, on_sale.get_json()
    data = on_sale.get_json()["data"]
    assert data["sales_status"] == "on_sale" and data["pricing"]["terms"] == {"monthly": 49.0, "lifetime": 990.0}
    assert partner["published"] == [("crm-plus", "on_sale", "")]
    # on sale: never archived, never back to draft, never straight off the store
    assert "pause" in _status(client, headers, {"status": "archived", "reason": "Old one"}).get_json()["detail"]
    assert _status(client, headers, {"sales_status": "not_for_sale"}, "sales").status_code == 409
    assert _status(client, headers, {"sales_status": "paused"}, "sales").status_code == 400  # a reason
    paused = _status(client, headers, {"sales_status": "paused", "reason": "Rewriting the reports"}, "sales")
    assert paused.status_code == 200 and partner["published"][-1] == ("crm-plus", "paused", "Rewriting the reports")
    partner["active"] = 3
    still = _status(client, headers, {"status": "archived", "reason": "Old one"})
    assert still.status_code == 409 and "3 active customer subscription" in still.get_json()["detail"]
    partner["active"] = 0
    assert _status(client, headers, {"sales_status": "not_for_sale"}, "sales").status_code == 200
    assert _status(client, headers, {"status": "archived", "reason": "Old one"}).status_code == 200
    assert _status(client, headers, {"sales_status": "on_sale"}, "sales").status_code == 409  # only active is sold


def test_sales_need_the_store_and_the_plan(
    admin: Client, partner: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, headers = admin
    _create(admin)
    products.refresh("crm-plus", "t")
    partner["down"] = True
    down = _status(client, headers, {"sales_status": "on_sale", "pricing": PRICE}, "sales")
    assert (
        down.status_code == 503
        and (products.get("crm-plus") or {}).get("sales_status", "not_for_sale") == "not_for_sale"
    )
    from sudoo import entitlements

    business = {**entitlements.current().values, "plan": "business"}
    monkeypatch.setattr(entitlements, "current", lambda: entitlements.Current(business, "hub", linked=True))
    partner["down"] = False
    refused = _status(client, headers, {"sales_status": "on_sale", "pricing": PRICE}, "sales")
    assert refused.status_code == 403 and "Partner plan" in refused.get_json()["detail"]


def test_two_administrators_changing_the_status_at_once_get_one_change_each(
    admin: Client, partner: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """One pauses the sales while the other archives: the archive is judged on what the pause left (paused, no
    subscriptions), so both land, in order, and the history has both."""
    from sudoo.products import status as product_status

    _create(admin)
    products.refresh("crm-plus", "t")
    product_status.change("crm-plus", "a", sales_status="on_sale", pricing=PRICE)
    original = product_status._check_sales
    gate = threading.Event()

    def slow(product: Any, to: str, price: Any) -> None:
        original(product, to, price)
        gate.set()
        time.sleep(0.3)  # the other administrator's archive arrives now

    monkeypatch.setattr(product_status, "_check_sales", slow)
    results: list[Any] = []

    def pause() -> None:
        results.append(product_status.change("crm-plus", "ada", sales_status="paused", reason="Pausing now")[1])

    def archive() -> None:
        gate.wait(5)
        try:
            results.append(product_status.change("crm-plus", "omar", status="archived", reason="Retire it")[1])
        except product_status.StatusError as error:
            results.append(error)

    threads = [threading.Thread(target=pause), threading.Thread(target=archive)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    found = products.get("crm-plus") or {}
    assert found["sales_status"] == "paused" and found["status"] == "archived", results
    assert [(h["field"], h["to"], h["by"]) for h in found["history"][-2:]] == [
        ("sales_status", "paused", "ada"),
        ("status", "archived", "omar"),
    ]


@pytest.mark.parametrize(
    ("pricing", "message"),
    [
        ({**PRICE, "terms": {}}, "pricing.terms"),
        ({**PRICE, "terms": {"weekly": 5}}, "pricing.terms"),
        ({**PRICE, "terms": {"monthly": -1}}, "pricing.terms.monthly"),
        ({**PRICE, "terms": {"monthly": 1.005}}, "two decimals"),
        ({**PRICE, "currency": "usd"}, "pricing.currency"),
        ({**PRICE, "update_policy": "sometimes"}, "update_policy"),
        ({**PRICE, "options": [{"id": "x", "name": "X", "kind": "share", "value": 5}]}, "kind"),
        ({**PRICE, "options": [{"id": "x", "name": "X", "kind": "percent", "value": 5000}]}, "percent"),
        ({**PRICE, "options": [{"id": "x", "name": "X", "kind": "fixed", "value": 5}] * 2}, "there already"),
    ],
)
def test_selling_options_are_checked(admin: Client, partner: dict[str, Any], pricing: Any, message: str) -> None:
    client, headers = admin
    _create(admin)
    answer = client.put("/api/v1/products/crm-plus/pricing", json={"pricing": pricing}, headers=headers)
    assert answer.status_code == 400 and message in answer.get_json()["detail"]


def test_selling_options_on_sale_are_sent_to_the_store(admin: Client, partner: dict[str, Any]) -> None:
    client, headers = admin
    _create(admin)
    set_before = client.put("/api/v1/products/crm-plus/pricing", json={"pricing": PRICE}, headers=headers)
    assert set_before.status_code == 200 and partner["published"] == []  # not on sale: the store is not told
    products.refresh("crm-plus", "t")
    assert _status(client, headers, {"sales_status": "on_sale"}, "sales").status_code == 200
    cheaper = {**PRICE, "terms": {"monthly": 39}, "update_policy": "current"}
    changed = client.put("/api/v1/products/crm-plus/pricing", json={"pricing": cheaper}, headers=headers)
    assert changed.status_code == 200 and changed.get_json()["data"]["pricing"]["update_policy"] == "current"
    assert partner["published"][-1] == ("crm-plus", "on_sale", "selling options changed")
    partner["down"] = True
    down = client.put("/api/v1/products/crm-plus/pricing", json={"pricing": PRICE}, headers=headers)
    assert down.status_code == 503 and (products.get("crm-plus") or {})["pricing"]["terms"] == {"monthly": 39.0}
    assert any(e["event"] == "product selling options changed" for e in storage().logs(limit=10))


# ---------------------------------------------------------------- new commits in a product's repository


def test_a_push_reads_the_product_again_and_tells_its_editors(admin: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo import alerts
    from sudoo.products import watch

    _create(admin, versions=["19.0", "20.0"], branches={"20.0": "odoo-20"})
    products.refresh("crm-plus", "t")
    sent: list[Any] = []
    monkeypatch.setattr(alerts, "send", lambda alert: sent.append(alert))
    commits = {"19.0": "d" * 40}

    def read(product: dict[str, Any], known: list[str]) -> dict[str, Any]:
        return {"manifest": None, "read_at": 2, "checks": {v: {"status": "passed", "checks": [], "branch": v,
                "commit": commits.get(v, "c" * 40), "at": 2} for v in product["versions"]}}  # fmt: skip

    monkeypatch.setattr(catalog, "read", read)
    threads: list[threading.Thread] = []
    real_thread = threading.Thread

    def recorded(*args: Any, **kwargs: Any) -> threading.Thread:
        thread = real_thread(*args, **kwargs)
        threads.append(thread)
        return thread

    monkeypatch.setattr(watch.threading, "Thread", recorded)
    assert watch.on_push("ACME/crm-plus", "feature-x") == []  # no version reads that branch
    assert watch.on_push("ACME/crm-plus", "19.0") == ["crm-plus"]
    for thread in threads:
        thread.join(10)
    assert (products.get("crm-plus") or {})["checks"]["19.0"]["commit"] == "d" * 40
    assert sent and "19.0: passed" in sent[0].text and sent[0].path == "/products/crm-plus"
    assert any(e["event"] == "product read again" for e in storage().logs(limit=10))


def test_polling_finds_moved_branches(admin: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo.products import watch
    from sudoo.repos import github

    _create(admin)
    products.refresh("crm-plus", "t")
    asked: list[str] = []
    monkeypatch.setattr(watch, "_read_later", lambda product_id, why: asked.append(product_id))
    monkeypatch.setattr(github, "heads", lambda address: ({"19.0": "c" * 40}, "19.0", None))
    assert watch.poll() == []
    monkeypatch.setattr(github, "heads", lambda address: ({"19.0": "e" * 40}, "19.0", None))
    assert watch.poll() == ["crm-plus"] and asked == ["crm-plus"]


def test_a_newer_version_is_shown_on_the_branch_and_never_applied_by_itself(admin: Client, started: list[Any]) -> None:
    client, headers = admin
    pid = _project()
    _instance("pr-main", "development", "main", pid)
    _create(admin)
    products.refresh("crm-plus", "t")
    products.set_branch_products(pid, "main", ["crm-plus"], "t")
    STATE.update("pr-main", products=[products.plan_entry(products.get("crm-plus") or {}, "19.0")])
    found = client.get(f"/api/v1/projects/{pid}/branches/main/products").get_json()["data"]["products"][0]
    assert found["update_available"] is False
    products.change("crm-plus", {}, "t")  # nothing; then a new commit is read:
    storage().change(products.COLLECTION, "crm-plus", lambda p: {**(p or {}), "checks": {"19.0": {
        "status": "passed", "commit": "f" * 40, "checks": []}}})  # fmt: skip
    found = client.get(f"/api/v1/projects/{pid}/branches/main/products").get_json()["data"]["products"][0]
    assert found["update_available"] is True and started == []
    now, added, removed = apply.changes("pr-main")
    assert [e["id"] for e in added] == ["crm-plus"]  # Apply again takes it


# ---------------------------------------------------------------- Odoo switched off for new instances


@pytest.fixture
def on_sale(admin: Client, partner: dict[str, Any], started: list[Any]) -> Iterator[Any]:
    """A product on sale, and the store as it was told; turns the switch of the Settings page."""
    client, headers = admin
    _create(admin)
    products.refresh("crm-plus", "t")
    answer = _status(client, headers, {"sales_status": "on_sale", "pricing": PRICE}, "sales")
    assert answer.status_code == 200, answer.get_json()
    partner["published"].clear()

    def turn(on: bool) -> Any:
        return client.patch("/api/v1/settings", json={"odoo_enabled": on, "frappe_enabled": True}, headers=headers)

    yield turn
    live.change({"odoo_enabled": None, "frappe_enabled": None})


def _told(partner: dict[str, Any]) -> list[str]:
    found = [status for _, status, _ in partner["published"]]
    partner["published"].clear()
    return found


def test_the_store_sells_nothing_while_odoo_is_off(admin: Client, partner: dict[str, Any], on_sale: Any) -> None:
    client, headers = admin
    hold = lambda: client.get("/api/v1/sales").get_json()["data"]["on_hold"]  # noqa: E731
    assert hold() is None
    assert on_sale(False).status_code == 200 and _told(partner) == ["paused"]
    assert hold() == {"store_told": True}
    found = client.get("/api/v1/products/crm-plus").get_json()["data"]
    assert found["sales_status"] == "on_sale"  # what the administrator chose
    pricing = client.put("/api/v1/products/crm-plus/pricing", json={"pricing": PRICE}, headers=headers)
    assert pricing.status_code == 200 and _told(partner) == ["paused"]  # a new price does not sell it again
    status_module.settle_sales()
    assert _told(partner) == []  # told once
    assert on_sale(True).status_code == 200 and _told(partner) == ["on_sale"] and hold() is None


def test_nothing_is_put_on_sale_while_odoo_is_off(admin: Client, partner: dict[str, Any], on_sale: Any) -> None:
    client, headers = admin
    assert on_sale(False).status_code == 200
    assert (
        _status(client, headers, {"sales_status": "paused", "reason": "New version soon"}, "sales").status_code == 200
    )
    refused = _status(client, headers, {"sales_status": "on_sale"}, "sales")
    assert refused.status_code == 409 and "does not offer Odoo" in refused.get_json()["detail"]
    partner["published"].clear()
    assert on_sale(True).status_code == 200 and _told(partner) == []  # paused by hand: it stays paused
    assert _status(client, headers, {"sales_status": "on_sale"}, "sales").status_code == 200


def test_odoo_stays_on_when_the_store_cannot_be_told(admin: Client, partner: dict[str, Any], on_sale: Any) -> None:
    partner["down"] = True
    refused = on_sale(False)
    assert refused.status_code == 503 and "CRM Plus" in refused.get_json()["detail"]
    assert settings.odoo_enabled and not products.get("crm-plus").get("store_held")
    # switched off in .env: the timer tells the store as soon as it can, and the selling pages say it is waiting
    live.change({"odoo_enabled": False, "frappe_enabled": True})
    assert status_module.settle_sales() == [products.get("crm-plus")["name"]]
    assert admin[0].get("/api/v1/sales").get_json()["data"]["on_hold"] == {"store_told": False}
    partner["down"] = False
    assert status_module.settle_sales() == [] and _told(partner) == ["paused"]
    partner["down"] = True
    assert on_sale(True).status_code == 200  # nothing can be sold by mistake: told later
    partner["down"] = False
    assert status_module.settle_sales() == [] and _told(partner) == ["on_sale"]


def test_the_selling_pages_go_only_when_nothing_was_ever_sold(admin: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo.sales import orders

    shown = lambda: admin[0].get("/api/v1/sales").get_json()["data"]["show_selling"]  # noqa: E731
    assert shown()
    live.change({"odoo_enabled": False, "frappe_enabled": True})
    try:
        for found, sold, there in (([], [], False), ([{"id": "a"}], [], True), ([], [{"id": "o"}], True)):
            monkeypatch.setattr(products, "all_products", lambda found=found: found)
            monkeypatch.setattr(orders, "all_orders", lambda sold=sold: sold)
            assert shown() is there
    finally:
        live.change({"odoo_enabled": None, "frappe_enabled": None})


# ---------------------------------------------------------------- the panel's own folder in the code


class _Quiet:
    def step(self, text: str) -> None: ...
    def run(self, command: Any, **kwargs: Any) -> None:
        raise AssertionError(f"nothing may run: {command}")


def test_a_link_in_place_of_the_products_folder_is_never_followed(admin: Client, tmp_path: Path) -> None:
    """A repository can commit a link with the name of the folder: the panel neither reads nor writes through it."""
    from sudoo.instances import seamless

    _instance("pr-main", "development", "main", _project())
    entry = {"id": "crm-plus", "way": "linked", "path": "", "name": "CRM Plus", "branch": "main", "address": "x"}
    STATE.update("pr-main", products=[entry])
    beside, new = tmp_path / "beside", tmp_path / "new"
    _module(beside / "crm-plus", "private")
    new.mkdir()
    root = apply.linked_root("pr-main")
    shutil.rmtree(root, ignore_errors=True)
    root.symlink_to(beside)
    try:
        with pytest.raises(jobs.JobError, match="has a file or link named"):
            seamless._carry_products("pr-main", new)
        assert not (new / ".sudoo-products").exists()
        with pytest.raises(jobs.JobError, match="has a file or link named"):
            apply._download(_Quiet(), "pr-main", entry)  # type: ignore[arg-type]
        apply._drop_linked("pr-main", entry)
        assert (beside / "crm-plus" / "private").is_dir()  # not removed through the link either
        root.unlink()
        _module(root / "crm-plus", "crm_plus")
        (new / ".sudoo-products").symlink_to(beside)  # the link comes with the new code
        with pytest.raises(jobs.JobError, match="has a file or link named"):
            seamless._carry_products("pr-main", new)
        assert not (beside / "crm-plus" / "crm_plus").exists()
        (new / ".sudoo-products").unlink()
        (new / ".sudoo-products").write_text("a file")
        with pytest.raises(jobs.JobError, match="has a file or link named"):
            seamless._carry_products("pr-main", new)
    finally:
        root.unlink() if root.is_symlink() else None


def test_the_new_code_gets_the_linked_products_and_nothing_else(admin: Client, tmp_path: Path) -> None:
    from sudoo.instances import seamless

    _instance("pr-main", "development", "main", _project())
    STATE.update("pr-main", products=[{"id": "crm-plus", "way": "linked", "path": "", "name": "CRM Plus"},
                                      {"id": "led", "way": "linked", "path": "", "name": "Led"}])  # fmt: skip
    root = apply.linked_root("pr-main")
    _module(root / "crm-plus", "crm_plus")
    _module(root / "stranger", "x")
    _module(tmp_path / "beside", "private")
    (root / "led").symlink_to(tmp_path / "beside")
    seamless._carry_products("pr-main", tmp_path)
    assert (tmp_path / ".sudoo-products" / "crm-plus" / "crm_plus" / "__manifest__.py").is_file()
    assert sorted(p.name for p in (tmp_path / ".sudoo-products").iterdir()) == ["crm-plus"]


def test_a_product_names_only_the_projects_the_caller_sees(app: Flask, admin: Client) -> None:
    from sudoo.projects import access

    client, headers = admin
    pid = _project()
    projects.record_branch(pid, "dev", stage="development")
    _create(admin)
    used = client.post(f"/api/v1/projects/{pid}/branches/dev/products", json={"product": "crm-plus"}, headers=headers)
    assert used.status_code == 200
    accounts.create("prod-keeper", "maintainer", "lantern-violet-harbor-91", must_change=False)
    try:
        keeper, own = sign_in(app, "prod-keeper", "lantern-violet-harbor-91")
        assert [u["project"] for u in keeper.get("/api/v1/products/crm-plus").get_json()["data"]["used_by"]] == [pid]
        projects.change(pid, lambda p: {**p, "access": {"mode": "restricted", "grants": []}})
        access.forget_restrictions()
        assert keeper.get("/api/v1/products/crm-plus").get_json()["data"]["used_by"] == []
        refused = keeper.delete("/api/v1/products/crm-plus", headers=own)
        assert refused.status_code == 409 and pid not in refused.get_json()["detail"]
    finally:
        accounts.delete("prod-keeper")
        access.forget_restrictions()
