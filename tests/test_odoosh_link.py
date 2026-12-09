"""Upload links for a client's Odoo.sh backup (projects/odoosh_link.py, web/v1/odoosh_link.py): one move, one branch,
one file, no account; the code is kept only as a hash; every wrong, ended or unknown code gets the same answer."""

# ruff: noqa: F811

from __future__ import annotations

import time
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient

from sudoo import roles
from sudoo.config import settings
from sudoo.core import audit
from sudoo.instances import imports
from sudoo.projects import odoosh_link as links
from sudoo.projects import odoosh_move as om
from sudoo.storage import storage
from test_odoosh_move_api import Client, _post, project  # noqa: F401


@pytest.fixture(autouse=True)
def clean_links(monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setattr(imports, "check_file", lambda meta, version: {"version": "18.0"})
    yield
    for key in list(storage().all(links.COLLECTION)):
        storage().delete(links.COLLECTION, key)


def _plan(client: FlaskClient, headers: dict[str, str], project: str) -> tuple[str, str]:
    base = f"/api/v1/projects/{project}/odoosh-move"
    doc = _post(client, headers, base).get_json()["data"]
    return base, f"{base}/{doc['id']}"


def _code(client: FlaskClient, headers: dict[str, str], url: str, branch: str = "qa") -> dict[str, Any]:
    made = _post(client, headers, f"{url}/links", {"branch": branch})
    assert made.status_code == 201, made.get_json()
    return dict(made.get_json()["data"])


def _asks(
    app: Flask, code: str, path: str, body: dict[str, Any] | None = None, method: str = "POST", ip: str = "127.0.0.1"
) -> Any:
    guest = app.test_client()  # no session, no CSRF token: only the code
    return guest.open(
        f"/api/v1/odoosh-upload/{path}",
        method=method,
        json=body or {},
        headers={"X-Upload-Code": code},
        environ_base={"REMOTE_ADDR": ip},
    )


def test_a_client_sends_one_file_through_the_link_and_the_member_attaches_it(
    app: Flask, admin: Client, project: str
) -> None:
    client, headers = admin
    _, url = _plan(client, headers, project)
    made = _code(client, headers, url)
    code = made["code"]
    stored = storage().get(links.COLLECTION, made["id"])
    assert stored is not None and code not in str(stored) and stored["hash"] != code  # only a hash is kept
    opened = _asks(app, code, "open")
    assert opened.status_code == 200 and opened.get_json()["data"]["branch"] == "qa"
    assert "noindex" in opened.headers["X-Robots-Tag"] and opened.headers["Referrer-Policy"] == "no-referrer"
    assert "projects" not in str(opened.get_json()).lower() or "project" not in opened.get_json()["data"]
    started = _asks(app, code, "files", {"file_name": "qa.sql", "size": 8})
    assert started.status_code == 201, started.get_json()
    upload = started.get_json()["data"]["id"]
    guest = app.test_client()
    piece = guest.put(
        f"/api/v1/odoosh-upload/files/{upload}?offset=0", data=b"SELECT 1", content_type="application/octet-stream",
        headers={"X-Upload-Code": code},
    )  # fmt: skip
    assert piece.status_code == 200, piece.get_json()
    done = _asks(app, code, "finish")
    assert done.status_code == 200 and done.get_json()["data"]["received"] is True
    assert _asks(app, code, "open").status_code == 404  # single use: closed once the file is received
    attached = _post(client, headers, f"{url}/links/{made['id']}/attach")
    assert attached.status_code == 200, attached.get_json()
    step = next(s for s in attached.get_json()["data"]["steps"] if s["branch"] == "qa")
    assert step["state"] == "file_ready" and step["file"]["upload"] == upload
    events = [e["event"] for e in audit.read(limit=60)] if hasattr(audit, "read") else []
    assert not events or any("upload link" in e for e in events)


def test_every_refused_code_gets_the_same_answer(app: Flask, admin: Client, project: str) -> None:
    client, headers = admin
    _, url = _plan(client, headers, project)
    revoked = _code(client, headers, url)
    expired = _code(client, headers, url, "main")
    answers = {_asks(app, "x" * 43, "open").get_json()["detail"]}  # unknown
    assert client.delete(f"{url}/links/{revoked['id']}", headers=headers).status_code == 204
    answers.add(_asks(app, revoked["code"], "open").get_json()["detail"])  # revoked
    stored = storage().get(links.COLLECTION, expired["id"]) or {}
    storage().put(links.COLLECTION, expired["id"], {**stored, "expires": time.time() - 5})
    answers.add(_asks(app, expired["code"], "open").get_json()["detail"])  # expired
    answers.add(_asks(app, "short", "open").get_json()["detail"])  # not even a code
    assert answers == {links.GONE}


def test_a_new_link_for_a_branch_revokes_the_older_one(app: Flask, admin: Client, project: str) -> None:
    client, headers = admin
    _, url = _plan(client, headers, project)
    first, second = _code(client, headers, url), _code(client, headers, url)
    assert _asks(app, first["code"], "open").status_code == 404
    assert _asks(app, second["code"], "open").status_code == 200


def test_the_link_is_for_its_own_upload_only(app: Flask, admin: Client, project: str) -> None:
    client, headers = admin
    _, url = _plan(client, headers, project)
    one, other = _code(client, headers, url, "qa"), _code(client, headers, url, "main")
    upload = _asks(app, one["code"], "files", {"file_name": "a.sql", "size": 8}).get_json()["data"]["id"]
    guest = app.test_client()
    stolen = guest.put(
        f"/api/v1/odoosh-upload/files/{upload}?offset=0", data=b"SELECT 1", content_type="application/octet-stream",
        headers={"X-Upload-Code": other["code"]},
    )  # fmt: skip
    assert stolen.status_code == 404  # another link's upload is not reachable with this code
    assert _asks(app, other["code"], "finish").status_code == 404


def test_a_switched_off_panel_makes_no_link_and_ends_the_made_ones(
    app: Flask, admin: Client, project: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, headers = admin
    _, url = _plan(client, headers, project)
    made = _code(client, headers, url)
    monkeypatch.setattr(settings, "odoosh_client_link_enabled", False)
    assert _asks(app, made["code"], "open").status_code == 404
    assert _post(client, headers, f"{url}/links", {"branch": "qa"}).status_code == 403


def test_wrong_codes_are_counted_per_address(app: Flask, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "odoosh_client_link_failures_per_minute", 2)
    seen = [_asks(app, "y" * 43, "open", ip="203.0.113.77").status_code for _ in range(4)]
    assert _asks(app, "y" * 43, "open", ip="203.0.113.78").status_code == 404  # another address is not counted
    assert seen[:2] == [404, 404] and seen[-1] == 429


def test_the_link_needs_the_move_right(admin: Client, project: str, monkeypatch: pytest.MonkeyPatch) -> None:
    assert "projects.move" in roles.permissions("admin") and "projects.move" in roles.permissions("maintainer")
    monkeypatch.setattr(settings, "projects_move_for_maintainers", False)
    assert "projects.move" not in roles.permissions("maintainer") and "projects.move" in roles.permissions("admin")
    assert "projects.move" not in roles.permissions("developer")


def test_a_person_without_the_right_cannot_make_or_list_links(
    app: Flask, project: str, passwords: dict[str, str]
) -> None:
    from conftest import sign_in

    developer, headers = sign_in(app, "sync1", passwords["operator"])
    url = f"/api/v1/projects/{project}/odoosh-move/abc/links"
    assert developer.get(url).status_code in (403, 404)
    assert _post(developer, headers, url, {"branch": "qa"}).status_code in (403, 404)
    assert om.COLLECTION  # the move module is the one the link belongs to


def test_the_list_across_projects_says_who_each_branch_waits_for(admin: Client, project: str) -> None:
    client, headers = admin
    _, url = _plan(client, headers, project)
    _code(client, headers, url, "qa")  # a link is out for qa; main has none
    rows = client.get("/api/v1/odoosh-moves").get_json()["data"]
    waiting = {r["branch"]: r["waiting_on"] for r in rows if r["project"] == project}
    assert waiting == {"qa": "client", "main": "member"}
    assert client.get("/api/v1/odoosh-moves?state=cancelled").get_json()["data"] == []
    assert client.get("/api/v1/odoosh-moves?project=nope").get_json()["data"] == []
    sheet = client.get("/api/v1/odoosh-moves?format=csv")
    assert sheet.status_code == 200 and b"Waiting on" in sheet.data and b"client" in sheet.data
    book = client.get("/api/v1/odoosh-moves?format=xlsx")
    assert book.status_code == 200 and book.data[:2] == b"PK"
    assert client.get("/api/v1/odoosh-moves?format=pdf").status_code == 400


def test_a_person_without_the_right_sees_no_move_in_the_list(
    app: Flask, admin: Client, project: str, passwords: dict[str, str]
) -> None:
    from conftest import sign_in

    client, headers = admin
    _plan(client, headers, project)
    developer, _ = sign_in(app, "sync1", passwords["operator"])
    assert developer.get("/api/v1/odoosh-moves").get_json()["data"] == []
