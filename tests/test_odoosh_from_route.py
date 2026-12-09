"""POST /projects/from-odoosh (web/v1/projects.py): a project made for the move from Odoo.sh, its branches recorded
with their stages and planned before any instance exists, the file of such a branch uploaded under the move and bound
to the instance made later. GitHub is a stub and nothing is run."""

from __future__ import annotations

import io
import json
import shutil
import zipfile
from collections.abc import Iterator
from typing import Any

import pytest
from flask.testing import FlaskClient

from sudoo import projects
from sudoo.instances import imports, stages, store
from sudoo.projects import odoosh_move as om
from sudoo.repos import github
from sudoo.storage import storage

Client = tuple[FlaskClient, dict[str, str]]
HEADS = {"main": "a" * 40, "staging": "b" * 40, "dev": "c" * 40}


def _clean() -> None:
    for key in list(storage().all(om.COLLECTION)):
        storage().delete(om.COLLECTION, key)
    for key in list(storage().all(projects.COLLECTION)):
        projects.remove(key)
    shutil.rmtree(store.folder("fo-main"), ignore_errors=True)


@pytest.fixture(autouse=True)
def clean(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    _clean()
    monkeypatch.setattr(github, "heads", lambda address: (dict(HEADS), "main", None))
    yield
    _clean()


def _body(**more: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "repository": "https://github.com/Acme/Shop",
        "odoo_version": "18.0",
        "edition": "community",
        "branches": [{"name": "main", "stage": "production"}, {"name": "dev", "stage": "development"}],
    }
    return body | more


def _make(client: FlaskClient, headers: dict[str, str], body: dict[str, Any] | None = None) -> Any:
    return client.post("/api/v1/projects/from-odoosh", json=body or _body(), headers=headers)


def test_the_project_and_its_move_are_made_before_any_instance(admin: Client) -> None:
    client, headers = admin
    answer = _make(client, headers)
    assert answer.status_code == 201, answer.get_json()
    data = answer.get_json()["data"]
    found = projects.get(data["project"]["id"]) or {}
    assert found["origin"] == "odoosh" and found["repository"] == "Acme/Shop"
    assert {b: v["stage"] for b, v in found["branches"].items()} == {"main": "production", "dev": "development"}
    move = client.get(f"/api/v1/projects/{found['id']}/odoosh-move/{data['move']['id']}").get_json()["data"]
    assert [(s["branch"], s["stage"], s["instance"]) for s in move["steps"]] == [
        ("dev", "development", None),
        ("main", "production", None),
    ]  # production last, no instance yet


@pytest.mark.parametrize(
    ("change", "status"),
    [
        ({"branches": []}, 400),
        ({"branches": [{"name": "nope", "stage": "staging"}]}, 400),  # not in the repository
        ({"branches": [{"name": "main", "stage": "live"}]}, 400),
        ({"branches": [{"name": "main", "stage": "production"}, {"name": "dev", "stage": "production"}]}, 400),
        ({"branches": [{"name": "main", "stage": "staging"}, {"name": "main", "stage": "staging"}]}, 400),
        ({"branches": [{"name": "-x", "stage": "staging"}]}, 400),
        ({"repository": "not a repository"}, 400),
    ],
)
def test_a_wrong_request_makes_nothing(admin: Client, change: dict[str, Any], status: int) -> None:
    client, headers = admin
    assert _make(client, headers, _body(**change)).status_code == status
    assert projects.all_projects() == []


def test_a_repository_that_has_a_project_is_refused_and_a_signed_out_caller_too(admin: Client, app: Any) -> None:
    client, headers = admin
    assert _make(client, headers).status_code == 201
    assert _make(client, headers).status_code == 409
    assert len(projects.all_projects()) == 1
    assert app.test_client().post("/api/v1/projects/from-odoosh", json=_body()).status_code in (401, 403)


def test_a_file_uploaded_before_the_instance_follows_the_branch_to_its_instance(admin: Client) -> None:
    client, headers = admin
    data = _make(client, headers).get_json()["data"]
    pid, mid = data["project"]["id"], data["move"]["id"]
    base = f"/api/v1/projects/{pid}/odoosh-move/{mid}"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("dump.sql", "-- empty\n")
        archive.writestr("manifest.json", json.dumps({"version": "18.0", "major_version": "18.0"}))
    raw = buffer.getvalue()
    started = client.post(
        f"{base}/uploads", json={"branch": "main", "file_name": "main.zip", "size": len(raw)}, headers=headers
    )
    assert started.status_code == 201, started.get_json()
    upload = started.get_json()["data"]["id"]
    piece = client.put(
        f"{base}/uploads/{upload}?offset=0",
        data=raw,
        content_type="application/octet-stream",
        headers=headers,
    )
    assert piece.status_code == 200, piece.get_json()
    assert (
        client.post(
            f"{base}/uploads", json={"branch": "nope", "file_name": "x.zip", "size": 4}, headers=headers
        ).status_code
        == 404
    )
    done = client.post(f"{base}/step", json={"branch": "main", "action": "file", "upload": upload}, headers=headers)
    assert done.status_code == 200, done.get_json()
    # the instance of the branch is made afterwards: the step takes it and the file moves under its name
    folder = store.folder("fo-main")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "docker-compose.yml").write_text("services: {}\n")
    store.write_env(
        "fo-main",
        {"ODOO_VERSION": "18.0", "EDITION": "community", "DB_NAME": "fo_main", "GATEWAY_PORT": 39950, "ODOO_PORT": 39951,
         "GIT_BRANCH": "main", "STAGE": stages.PRODUCTION, "PROJECT": pid},
    )  # fmt: skip
    seen = client.get(f"/api/v1/projects/{pid}/odoosh-move/{mid}").get_json()["data"]
    step = next(s for s in seen["steps"] if s["branch"] == "main")
    assert step["instance"] == "fo-main" and step["file"]["upload"] == upload
    assert imports.get(upload, "fo-main", "admin1") is not None
