"""The API's request rules, input checks, roles, first-run setup and the documentation."""

from __future__ import annotations

import posixpath
import re

import pytest
from flask import Flask
from flask.testing import FlaskClient

from conftest import ORIGIN, sign_in

Client = tuple[FlaskClient, dict[str, str]]


def test_changes_must_be_json(app: Flask) -> None:
    response = app.test_client().post("/api/v1/session", data={"username": "a", "password": "b"}, headers=ORIGIN)
    assert response.status_code == 415


def test_changes_from_another_site_are_refused(app: Flask) -> None:
    response = app.test_client().post("/api/v1/session", json={}, headers={"Origin": "https://evil.example"})
    assert response.status_code == 403


def test_csrf_token_is_required(admin: Client) -> None:
    client, _ = admin
    assert client.post("/api/v1/users", json={"name": "bob", "role": "viewer"}, headers=ORIGIN).status_code == 403


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ({"branch": "--upload-pack=x"}, "branch name is not valid"),
        ({"repo": "https://evil.example/a/b"}, "not a repository address the panel can use"),
        ({"version": "99.0"}, "Odoo version"),
        ({"demo": "yes"}, "true or false"),
        ({"name": "x\u0000y"}, "invisible or control characters"),
        ({"delete_after_days": "30"}, "whole number of days"),
    ],
)
def test_create_refuses_bad_input(admin: Client, body: dict[str, object], message: str) -> None:
    client, headers = admin
    valid = {"name": "x", "version": "20.0", "edition": "community", "delete_after_days": 30}
    response = client.post("/api/v1/instances", json={**valid, **body}, headers=headers)
    assert response.status_code == 400 and message in response.get_json()["detail"]


def test_versions_and_editions(admin: Client) -> None:
    client, _ = admin
    assert client.get("/api/v1/versions").get_json()["data"] == [
        {"version": v, "enterprise": False} for v in ("18.0", "19.0", "20.0")  # ENTERPRISE_SOURCE=none
    ]


def test_roles_limit_what_each_account_can_do(operator: Client) -> None:
    """sync1 is a developer: sees and updates instances, nothing more."""
    client, headers = operator
    assert client.get("/api/v1/versions").status_code == 200
    assert client.get("/api/v1/backups").status_code == 403
    assert client.get("/api/v1/settings").status_code == 403
    assert client.post("/api/v1/users", json={"name": "bob", "role": "admin"}, headers=headers).status_code == 403
    me = client.get("/api/v1/session").get_json()["data"]
    assert me["role"] == "developer" and "instances.update" in me["permissions"]
    assert "instances.delete" not in me["permissions"]


def test_only_a_super_admin_manages_super_admins(app: Flask, admin: Client) -> None:
    from sudoo import accounts

    accounts.create("plainadmin", "admin", "maple-harbor-quartz-88")
    client, headers = sign_in(app, "plainadmin", "maple-harbor-quartz-88")
    made = client.post("/api/v1/users", json={"name": "sneaky", "role": "super_admin"}, headers=headers)
    assert made.status_code == 403
    assert client.delete("/api/v1/users/admin1", headers=headers).status_code == 403
    assert client.get("/api/v1/settings").status_code == 403  # settings are for super admins
    roles = client.get("/api/v1/roles").get_json()["data"]["roles"]
    assert [r["name"] for r in roles] == [
        "super_admin",
        "admin",
        "maintainer",
        "developer",
        "viewer",
        "member",
        "client",
    ]


def test_generated_passwords_must_be_replaced(app: Flask, admin: Client) -> None:
    client, headers = admin
    made = client.post(
        "/api/v1/users",
        json={"name": "newbie", "role": "viewer", "first_name": "Noor", "email": "noor@example.com"},
        headers=headers,
    )
    assert made.status_code == 201
    password = made.get_json()["data"]["password"]
    newbie, newbie_headers = sign_in(app, "newbie", password)
    assert newbie.get("/api/v1/session").get_json()["data"]["restricted"] == "password"
    assert newbie.get("/api/v1/instances").status_code == 403
    changed = newbie.put(
        "/api/v1/session/password", json={"current": password, "new": "harbor-violet-candle-59"}, headers=newbie_headers
    )
    assert changed.status_code == 204
    after = newbie.get("/api/v1/instances")
    assert after.status_code == 200, after.get_json()


def test_accounts_sign_in_with_their_e_mail_address(app: Flask, admin: Client) -> None:
    client, headers = admin
    body = {"email": "Huda.Ali@Example.com", "role": "developer", "password": "copper-meadow-lantern-62"}
    made = client.post("/api/v1/users", json=body | {"must_change_password": False}, headers=headers)
    assert made.status_code == 201, made.get_json()
    assert made.get_json()["data"]["name"] == "huda.ali"
    again = client.post("/api/v1/users", json=body | {"email": "huda.ali@example.com"}, headers=headers)
    assert again.status_code == 400 and "already uses" in again.get_json()["detail"]
    weak = client.post(
        "/api/v1/users", json={**body, "email": "x@example.com", "password": "abcdefgh-1234"}, headers=headers
    )
    assert weak.status_code == 400
    huda, _ = sign_in(app, "huda.ali@example.com", "copper-meadow-lantern-62")
    me = huda.get("/api/v1/session").get_json()["data"]
    assert me["user"] == "huda.ali" and me["restricted"] is None
    wrong = app.test_client().post(
        "/api/v1/session", json={"username": "nobody@example.com", "password": "x" * 12}, headers=ORIGIN
    )
    assert wrong.status_code == 401


def test_a_super_admin_can_edit_their_own_account(admin: Client) -> None:
    client, headers = admin
    changed = client.patch("/api/v1/users/admin1", json={"first_name": "Jane", "role": "admin"}, headers=headers)
    assert changed.status_code == 400  # the last super admin stays one
    changed = client.patch("/api/v1/users/admin1", json={"first_name": "Jane"}, headers=headers)
    assert changed.status_code == 200 and changed.get_json()["data"]["display_name"].startswith("Jane")


def test_security_headers(admin: Client) -> None:
    client, _ = admin
    headers = client.get("/api/v1/session").headers
    assert headers["Cache-Control"] == "no-store"
    assert headers["X-Frame-Options"] == "DENY"


def test_documentation_requires_sign_in(app: Flask) -> None:
    assert app.test_client().get("/api/v1/docs/README.md").status_code == 401
    assert app.test_client().get("/docs/docs/images/architecture.svg").status_code == 302


def test_every_documentation_link_and_image_works(admin: Client) -> None:
    from sudoo.web import docs

    client, _ = admin
    contents = client.get("/api/v1/docs").get_json()["data"]
    assert contents["index"] in docs.PAGES and contents["sections"]
    broken = []
    for path in docs.PAGES:
        page = client.get(f"/api/v1/docs/{path}").get_json()["data"]
        for kind, href in re.findall(r'(?:href|src)="/(help|docs)/([^"]+)"', page["html"]):
            target, _, anchor = href.partition("#")
            if kind == "docs":
                ok = client.get(f"/docs/{target}").status_code == 200
            else:
                linked = client.get(f"/api/v1/docs/{target}")
                ok = linked.status_code == 200 and (not anchor or f'id="{anchor}"' in linked.get_json()["data"]["html"])
            if not ok:
                broken.append(f"{path} -> /{kind}/{href}")
    assert not broken
    assert client.get("/api/v1/docs/../README.md").status_code == 404


def test_documentation_serves_only_listed_images(admin: Client) -> None:
    from sudoo.web import docs

    client, _ = admin
    shot = "docs/images/manual/install-1-setup-en.png"
    assert shot in docs.IMAGES
    served = client.get(f"/docs/{shot}")
    assert served.status_code == 200 and served.mimetype == "image/png"
    assert served.data.startswith(b"\x89PNG\r\n\x1a\n")
    diagram = client.get("/docs/docs/images/architecture.svg")
    assert diagram.status_code == 200 and diagram.mimetype == "image/svg+xml"
    # only the extensions in IMAGE_TYPES, and only files found at start-up, are images
    assert {posixpath.splitext(path)[1] for path in docs.IMAGES} <= set(docs.IMAGE_TYPES)
    for path in (
        "docs/images/manual/../../../pyproject.toml",  # a path out of the documentation
        "docs/images/manual/..%2f..%2f..%2fpyproject.toml",
        "docs/images/manual/missing.png",  # not found at start-up
        "docs/images/manual/install-1-setup-en.jpg",  # not an allowed extension
        "src/sudoo/instances/mark.svg",  # an image outside the documentation
    ):
        assert client.get(f"/docs/{path}").status_code == 404, path
    # a page is never served as a file: its old address goes to the Help page
    moved = client.get("/docs/docs/manual/README.md")
    assert moved.status_code == 302 and moved.headers["Location"] == "/help/docs/manual/README.md"
    # the workflow guides are in the sidebar, and their screenshots are linked from the rendered page
    sections = client.get("/api/v1/docs").get_json()["data"]["sections"]
    workflows = next(section for section in sections if section["title"] == "Workflows")
    assert len(workflows["pages"]) == 33  # the index, and 16 workflows in English and in Arabic
    page = client.get("/api/v1/docs/docs/manual/01-install-sudoo.md").get_json()["data"]
    assert 'src="/docs/docs/images/manual/install-1-setup-en.png"' in page["html"]
    arabic = client.get("/api/v1/docs/docs/manual/01-install-sudoo.ar.md").get_json()["data"]
    assert 'src="/docs/docs/images/manual/install-1-setup-ar.png"' in arabic["html"]
    assert arabic["html"].startswith('<div dir="rtl" lang="ar">') and arabic["headings"]
    assert not page["html"].startswith("<div dir")


# ---------------------------------------------------------------- first run


def test_first_run_needs_the_setup_code(app: Flask, monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo import accounts
    from test_licence import licence_acceptance

    monkeypatch.setattr(accounts, "setup_needed", lambda: True)
    monkeypatch.setattr(accounts, "_setup_file", lambda: accounts.settings.manager_dir / "setup_code_test")
    code = accounts.setup_code()
    assert code and re.fullmatch(r"[A-Z2-9]{4}-[A-Z2-9]{4}-[A-Z2-9]{4}", code)
    client = app.test_client()
    assert client.get("/api/v1/setup").get_json()["data"]["needed"] is True
    body = {
        "username": "owner",
        "password": "lantern-orchard-river-31",
        "first_name": "Jane",
        "email": "y@example.com",
        "licence": licence_acceptance(),
    }
    wrong = client.post("/api/v1/setup", json={**body, "setup_code": "AAAA-BBBB-CCCC"}, headers=ORIGIN)
    assert wrong.status_code == 403
    done = client.post("/api/v1/setup", json={**body, "setup_code": code.lower()}, headers=ORIGIN)
    assert done.status_code == 201
    me = done.get_json()["data"]
    assert me["role"] == "super_admin" and me["display_name"] == "Jane" and me["restricted"] is None
    assert not (accounts.settings.manager_dir / "setup_code_test").exists()


def test_visitor_address_behind_the_web_service(monkeypatch: pytest.MonkeyPatch) -> None:
    """X-Forwarded-For is trusted only from the web service on 127.0.0.1; CF-Connecting-IP only with Cloudflare."""
    from sudoo.exposure.ports import HostPorts
    from sudoo.web.security import client_ip_of

    forwarded = {"X-Forwarded-For": "203.0.113.7", "CF-Connecting-IP": "198.51.100.1"}
    assert client_ip_of(forwarded, "127.0.0.1") == "198.51.100.1"  # default exposure: Cloudflare
    assert client_ip_of({"X-Forwarded-For": "203.0.113.7"}, "127.0.0.1") == "203.0.113.7"
    assert client_ip_of({"X-Forwarded-For": "203.0.113.7"}, "192.0.2.50") == "192.0.2.50"  # not from the web service
    monkeypatch.setattr("sudoo.exposure.provider", lambda: HostPorts.__new__(HostPorts))
    assert client_ip_of(forwarded, "127.0.0.1") == "203.0.113.7"  # a visitor cannot pretend to be Cloudflare


def test_the_mark_is_the_same_everywhere() -> None:
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    favicon = (root / "web" / "public" / "favicon.svg").read_text()
    assert (root / "src" / "sudoo" / "instances" / "mark.svg").read_text() == favicon
    assert (root / "docs" / "images" / "brand" / "icon.svg").read_text().split(">", 1)[1] == favicon.split(">", 1)[1]


def test_the_log_warns_while_new_instances_get_the_well_known_admin_password(monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo.config import settings
    from sudoo.web import default_password_warning

    monkeypatch.setattr(settings, "odoo_admin_password", "admin")
    assert "ODOO_ADMIN_PASSWORD" in (default_password_warning() or "")
    monkeypatch.setattr(settings, "odoo_admin_password", "a-long-random-password")
    assert default_password_warning() is None
