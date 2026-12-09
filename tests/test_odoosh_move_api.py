"""The API of the guided move from Odoo.sh (web/v1/odoosh_move.py): the route, the permissions, the production gate
and the link to the panel's import job. The move's driver is a fake that records its calls and the import job is
recorded instead of run; Odoo.sh is never contacted. Tests of the rules themselves: test_odoosh_move.py."""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from typing import Any

import pytest
from flask.testing import FlaskClient

from sudoo import projects
from sudoo.core import audit
from sudoo.instances import stages, store
from sudoo.projects import odoosh_move as om
from sudoo.storage import storage
from test_odoosh_move import Fake

Client = tuple[FlaskClient, dict[str, str]]
NAMES = ("om-main", "om-qa")


class ApiFake(Fake):
    def instance_of(self, project_id: str, branch: str) -> str | None:
        return om.Driver.instance_of(self, project_id, branch)


def _instance(name: str, stage: str, branch: str, project_id: str, port: int) -> None:
    folder = store.folder(name)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "docker-compose.yml").write_text("services: {}\n")
    store.write_env(
        name,
        {
            "ODOO_VERSION": "18.0", "EDITION": "community", "DB_NAME": name.replace("-", "_"), "GATEWAY_PORT": port,
            "ODOO_PORT": port + 1, "GIT_BRANCH": branch, "STAGE": stage, "PROJECT": project_id,
        },
    )  # fmt: skip


@pytest.fixture
def project(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    driver = ApiFake()
    monkeypatch.setattr(om, "driver", driver)
    created = projects.create(repository="Acme/Move", odoo_version="18.0", edition="community", origin="linked",
                              user="t")  # fmt: skip
    pid = str(created["id"])
    projects.change(pid, lambda p: {**p, "seen": ["main", "qa"]})
    _instance("om-main", stages.PRODUCTION, "main", pid, 39930)
    _instance("om-qa", stages.STAGING, "qa", pid, 39934)
    yield pid
    for name in NAMES:
        shutil.rmtree(store.folder(name), ignore_errors=True)
    for key in list(storage().all(om.COLLECTION)):
        storage().delete(om.COLLECTION, key)
    for key in list(storage().all(projects.COLLECTION)):
        projects.remove(key)


def _post(client: FlaskClient, headers: dict[str, str], url: str, body: dict[str, Any] | None = None) -> Any:
    return client.post(url, json=body or {}, headers=headers)


def test_the_move_is_planned_read_and_run_in_order_through_the_api(admin: Client, project: str) -> None:
    client, headers = admin
    base = f"/api/v1/projects/{project}/odoosh-move"
    planned = _post(client, headers, base)
    assert planned.status_code == 201, planned.get_json()
    doc = planned.get_json()["data"]
    assert [(s["branch"], s["stage"]) for s in doc["steps"]] == [("qa", "staging"), ("main", "production")]
    assert [s["instance"] for s in doc["steps"]] == ["om-qa", "om-main"]  # where each branch's file is uploaded
    assert _post(client, headers, base).status_code == 409  # one active move per project
    url = f"{base}/{doc['id']}"
    listed = client.get(base).get_json()
    assert listed["meta"]["checklist"] == list(om.CHECKLIST) and listed["data"][0]["id"] == doc["id"]
    for branch in ("qa", "main"):
        done = _post(client, headers, f"{url}/step", {"branch": branch, "action": "file", "upload": f"up-{branch}"})
        assert done.status_code == 200, done.get_json()
    early = _post(client, headers, f"{url}/step", {"branch": "main", "action": "import"})
    assert early.status_code == 409 and "Production comes last" in early.get_json()["detail"]
    assert _post(client, headers, f"{url}/step", {"branch": "qa", "action": "nothing"}).status_code == 400
    assert _post(client, headers, f"{url}/step", {"branch": "nope", "action": "skip"}).status_code == 404


def test_production_needs_the_typed_word_and_is_imported_without_neutralising(
    admin: Client, project: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, headers = admin
    driver = om.driver
    assert isinstance(driver, ApiFake)
    seen: list[str] = []
    from sudoo.web.v1 import odoosh_move as api

    monkeypatch.setattr(api, "admit_start", lambda name, what: seen.append(name))
    base = f"/api/v1/projects/{project}/odoosh-move"
    doc_id = _post(client, headers, base).get_json()["data"]["id"]
    url = f"{base}/{doc_id}"
    for branch in ("qa", "main"):
        _post(client, headers, f"{url}/step", {"branch": branch, "action": "file", "upload": f"up-{branch}"})
    qa = _post(client, headers, f"{url}/step", {"branch": "qa", "action": "import"})
    assert qa.status_code == 200 and qa.get_json()["data"]["steps"][0]["state"] == "importing"
    driver.jobs["om-qa"] = ("done", "")
    read = client.get(url).get_json()["data"]
    assert read["steps"][0]["state"] == "healthy"
    typed = _post(client, headers, f"{url}/confirm-production", {"confirm_stage": "yes"})
    assert typed.status_code == 400
    assert _post(client, headers, f"{url}/confirm-production", {"confirm_stage": "production"}).status_code == 200
    prod = _post(client, headers, f"{url}/step", {"branch": "main", "action": "import"})
    assert prod.status_code == 200, prod.get_json()
    assert [c for c in driver.calls if c[0] == "import"] == [("import", "om-qa", True), ("import", "om-main", False)]
    assert seen == ["om-qa", "om-main"]  # the running-limit check ran before each import
    events = [e["event"] for e in audit.latest(50)]
    assert "odoo.sh move: import (production)" in events


def test_checklist_finish_and_cancel_through_the_api(admin: Client, project: str) -> None:
    client, headers = admin
    driver = om.driver
    assert isinstance(driver, ApiFake)
    base = f"/api/v1/projects/{project}/odoosh-move"
    doc_id = _post(client, headers, base).get_json()["data"]["id"]
    url = f"{base}/{doc_id}"
    assert _post(client, headers, f"{url}/finish").status_code == 409
    assert _post(client, headers, f"{url}/checklist", {"item": "nothing", "done": True}).status_code == 400
    ticked = _post(client, headers, f"{url}/checklist", {"item": "users", "done": True})
    assert ticked.get_json()["data"]["checklist"]["users"] is True
    assert _post(client, headers, f"{url}/cancel").get_json()["data"]["state"] == "cancelled"
    assert _post(client, headers, f"{url}/cancel").status_code == 409  # over
    other = client.get(f"/api/v1/projects/{project}/odoosh-move/ffffffffffff")
    assert other.status_code == 404


def test_a_signed_out_caller_and_a_move_of_another_project_are_refused(admin: Client, project: str, app: Any) -> None:
    client, headers = admin
    base = f"/api/v1/projects/{project}/odoosh-move"
    doc_id = _post(client, headers, base).get_json()["data"]["id"]
    assert app.test_client().get(base).status_code in (401, 403)
    assert client.get(f"/api/v1/projects/no-such-project/odoosh-move/{doc_id}").status_code == 404


def test_a_developer_cannot_make_a_development_branch_production_through_the_move(
    admin: Client, project: str, app: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo import accounts
    from sudoo.config import settings
    from sudoo.projects import access, project_roles

    monkeypatch.setattr(settings, "closed_projects_shut", False)
    # the move needs projects.move: a developer has it only when the project gives it to them
    monkeypatch.setitem(
        project_roles.DEFAULTS,
        "developer",
        {**project_roles.DEFAULTS["developer"], "project": frozenset({"projects.move"})},
    )
    env = store.read_env("om-qa")
    store.write_env("om-qa", {**env, "STAGE": stages.DEVELOPMENT})
    projects.change(project, lambda p: {**p, "access": {**p["access"], "model": "project_roles", "grants": [
        {"type": "user", "id": "om-dev", "level": "developer"}]}, "branches": {
        "main": {"stage": "production"}, "qa": {"stage": "development"}}})  # fmt: skip
    access.forget_restrictions()
    admin_client, admin_headers = admin
    base = f"/api/v1/projects/{project}/odoosh-move"
    doc_id = _post(admin_client, admin_headers, base).get_json()["data"]["id"]
    accounts.create("om-dev", "developer", "harbour-violet-compass-om", must_change=False, email="omdev@example.com")
    from conftest import sign_in

    client, headers = sign_in(app, "om-dev", "harbour-violet-compass-om")
    own = _post(client, headers, f"{base}/{doc_id}/step", {"branch": "qa", "action": "recheck"})
    assert own.status_code != 403  # the right in a development branch is theirs, so the refusal below is the gate
    refused = _post(
        client, headers, f"{base}/{doc_id}/step", {"branch": "qa", "action": "stage", "stage": "production"}
    )
    assert refused.status_code in (403, 404), refused.get_json()
    steps = admin_client.get(f"{base}/{doc_id}").get_json()["data"]["steps"]
    assert next(s for s in steps if s["branch"] == "qa")["stage"] == "development"  # the plan did not change
