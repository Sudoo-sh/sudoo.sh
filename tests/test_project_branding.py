"""Who may change a project's icon and banner (projects/branding.py, web/v1/projects.py): the permission
projects.branding for super admins, administrators and the Admin level of the project, the company heads of the
project's clients only while PROJECT_BRANDING_BY_CLIENTS is on (off by default), nobody else; every change and every
refusal is audit-logged."""

from __future__ import annotations

import secrets
import struct
import time
import zlib
from collections.abc import Iterator
from typing import Any

import pytest
from flask import Flask

from sales_support import client_of, person, project, signed_in, wipe
from sudoo import api_tokens, projects, roles
from sudoo.config import live, settings
from sudoo.core import audit
from sudoo.projects import access, branding, images, project_roles
from sudoo.sales import heads
from sudoo.storage import storage


def _png(width: int, height: int) -> bytes:
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"\0" * 8)) + chunk(b"IEND", b"")
    )


def _empty_stores() -> None:
    """The pictures, the company heads and the tokens a test leaves behind: the project "Acme/Branding" is the same
    project in every test, so a picture stored by one must not be seen by the next."""
    for collection in (images.COLLECTION, heads.COLLECTION, api_tokens.TOKENS):
        for key in list(storage().all(collection)):
            storage().delete(collection, key)


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    wipe()
    _empty_stores()
    live.change(dict.fromkeys(live.overrides()))
    yield
    live.change(dict.fromkeys(live.overrides()))
    _empty_stores()
    wipe()


def _url(project_id: str, kind: str = "icon", *, portal: bool = False) -> str:
    return f"/api/v1/{'client/' if portal else ''}projects/{project_id}/images/{kind}"


def _put(client: Any, headers: dict[str, str], project_id: str, kind: str = "icon", *, portal: bool = False) -> Any:
    size = (128, 128) if kind == "icon" else (1200, 300)
    return client.put(
        _url(project_id, kind, portal=portal),
        data=_png(*size),
        content_type="application/octet-stream",
        headers=headers,
    )


def test_only_super_admins_and_administrators_have_the_permission_by_role() -> None:
    assert branding.PERMISSION in roles.PERMISSIONS
    holders = {name for name, role in roles.ROLES.items() if branding.PERMISSION in role.permissions}
    assert holders == {"super_admin", "admin"}
    assert not any(branding.PERMISSION in role.permissions for role in roles.TOKEN_ROLES.values())


def test_administrators_change_and_remove_the_pictures_and_it_is_logged(app: Flask) -> None:
    project_id = project("Acme/Branding")
    client, headers = signed_in(app, person("brand-admin", "admin"))
    assert _put(client, headers, project_id).status_code == 200
    assert images.get(project_id, "icon") is not None
    changed = [e for e in audit.latest(20) if e["event"] == "project icon changed"]
    assert changed and "by role" in changed[0]["detail"]
    assert client.delete(_url(project_id), headers=headers).status_code == 204
    assert any(e["event"] == "project icon removed" for e in audit.latest(20))


@pytest.mark.parametrize("role", ["maintainer", "developer", "viewer"])
def test_other_staff_roles_may_not_even_if_they_see_the_project(app: Flask, role: str) -> None:
    project_id = project("Acme/Branding")
    client, headers = signed_in(app, person(f"brand-{role}", role))
    assert _put(client, headers, project_id).status_code == 403
    assert client.delete(_url(project_id), headers=headers).status_code == 403
    assert images.get(project_id, "icon") is None
    refused = [e for e in audit.latest(20) if e["event"] == "refused: projects.branding in project " + project_id]
    assert refused and refused[0]["ok"] is False


def test_a_company_head_may_only_while_the_setting_is_on_and_a_plain_client_never(app: Flask) -> None:
    project_id = project("Acme/Branding")
    head = client_of(project_id, "brand-head")
    other = client_of(project_id, "brand-other")
    heads.save(project_id, [head], "admin1")
    head_client, head_headers = signed_in(app, head)
    other_client, other_headers = signed_in(app, other)

    assert settings.project_branding_by_clients is False  # the default
    assert _put(head_client, head_headers, project_id, portal=True).status_code == 403
    assert images.get(project_id, "icon") is None

    live.change({"project_branding_by_clients": True})
    assert _put(other_client, other_headers, project_id, portal=True).status_code == 403
    assert _put(head_client, head_headers, project_id, "banner", portal=True).status_code == 200
    assert any("by company_head" in e["detail"] for e in audit.latest(20) if e["event"] == "project banner changed")

    live.change({"project_branding_by_clients": False})
    assert _put(head_client, head_headers, project_id, portal=True).status_code == 403
    deleted = head_client.delete(_url(project_id, "banner", portal=True), headers=head_headers)
    assert deleted.status_code == 403
    assert images.get(project_id, "banner") is not None and images.get(project_id, "icon") is None

    live.change({"project_branding_by_clients": True})
    assert head_client.delete(_url(project_id, "banner", portal=True), headers=head_headers).status_code == 204
    assert images.get(project_id, "banner") is None
    assert any("by company_head" in e["detail"] for e in audit.latest(20) if e["event"] == "project banner removed")


def test_a_company_head_reads_the_picture_through_the_portal_and_other_clients_do_not(app: Flask) -> None:
    project_id = project("Acme/Branding")
    head = client_of(project_id, "brand-head4")
    other = client_of(project("Acme/Other-branding"), "brand-other4")
    heads.save(project_id, [head], "admin1")
    live.change({"project_branding_by_clients": True})
    client, headers = signed_in(app, head)
    assert client.get(_url(project_id, portal=True)).status_code == 404  # none yet
    assert _put(client, headers, project_id, portal=True).status_code == 200
    shown = client.get(f"/api/v1/client/projects/{project_id}").get_json()["data"]["images"]
    assert shown["icon"].startswith(f"/api/v1/client/projects/{project_id}/images/icon?v=") and shown["banner"] is None
    answer = client.get(shown["icon"])
    assert answer.status_code == 200 and answer.mimetype == "image/png"
    assert answer.get_data() == images.get(project_id, "icon")[0]
    stranger, _ = signed_in(app, other)
    assert stranger.get(_url(project_id, portal=True)).status_code == 404
    assert client.get(_url(project_id, "favicon", portal=True)).status_code == 404


def test_a_client_cannot_use_the_staff_routes_and_the_portal_list_is_unchanged(app: Flask) -> None:
    project_id = project("Acme/Branding")
    head = client_of(project_id, "brand-head3")
    heads.save(project_id, [head], "admin1")
    client, headers = signed_in(app, head)
    assert _put(client, headers, project_id).status_code == 403  # security.CLIENT_ENDPOINTS is not widened
    assert client.delete(_url(project_id), headers=headers).status_code == 403
    assert images.get(project_id, "icon") is None


def _token_call(
    app: Flask, token: tuple[str, str], method: str, project_id: str, kind: str = "icon", *, portal: bool = True
) -> Any:
    """A signed API-token call to a picture route (the signing of docs/PANEL_API.md)."""
    path = _url(project_id, kind, portal=portal)
    body = _png(128, 128) if method == "PUT" else b""
    stamp, nonce = str(int(time.time())), secrets.token_urlsafe(24)
    signature = api_tokens.sign(token[1], api_tokens.string_to_sign(stamp, nonce, method, path, body))
    headers = {
        "Authorization": f"Bearer {token[0]}",
        "X-Sudoo-Timestamp": stamp,
        "X-Sudoo-Nonce": nonce,
        "X-Sudoo-Signature": signature,
    }
    return app.test_client().open(
        path, method=method, data=body, headers=headers, content_type="application/octet-stream" if body else None
    )


def test_a_token_owned_by_a_company_head_follows_its_scope_on_the_portal_routes(app: Flask) -> None:
    """Written from reading security.py, projects/clients.py and projects/branding.py, NOT RUN. A token call is
    checked by its scope only (CLIENT_ENDPOINTS applies to sessions); the portal route then judges the token by its
    owner: a staff-owned token is no client of any project (404, like an account that is none), a plain client's token
    reaches the route and is refused (403), a head's write token may while the setting is on, its read token only
    fetches."""
    project_id = project("Acme/Branding")
    head = client_of(project_id, "brand-tokenhead")
    plain = client_of(project_id, "brand-tokenplain")
    heads.save(project_id, [head], "admin1")
    live.change({"project_branding_by_clients": True})
    writer = api_tokens.create("branding writer", "write", head)
    reader = api_tokens.create("branding reader", "read", head)
    plain_writer = api_tokens.create("branding plain", "write", plain)
    staff_writer = api_tokens.create("branding staff", "write", "admin1")

    assert _token_call(app, reader, "PUT", project_id).status_code == 403  # a read token cannot change
    assert _token_call(app, reader, "DELETE", project_id).status_code == 403
    assert _token_call(app, plain_writer, "PUT", project_id).status_code == 403  # its owner is not a head
    assert _token_call(app, plain_writer, "DELETE", project_id).status_code == 403
    assert _token_call(app, staff_writer, "PUT", project_id).status_code == 404  # its owner is not a client
    assert _token_call(app, staff_writer, "GET", project_id).status_code == 404
    assert images.get(project_id, "icon") is None

    assert _token_call(app, writer, "PUT", project_id).status_code == 200
    assert images.get(project_id, "icon") is not None
    assert any("by company_head" in e["detail"] for e in audit.latest(20) if e["event"] == "project icon changed")
    assert _token_call(app, reader, "GET", project_id).status_code == 200
    assert _token_call(app, plain_writer, "GET", project_id).status_code == 200  # any client of the project may read

    live.change({"project_branding_by_clients": False})
    assert _token_call(app, writer, "DELETE", project_id).status_code == 403
    assert images.get(project_id, "icon") is not None
    live.change({"project_branding_by_clients": True})
    assert _token_call(app, writer, "DELETE", project_id).status_code == 204
    assert images.get(project_id, "icon") is None
    assert any(e["event"] == "project icon removed" for e in audit.latest(20))


def test_a_token_follows_its_owner_and_scope_on_the_staff_routes(app: Flask) -> None:
    """NOT RUN. A write token owned by an administrator has the administrator role's rights; a read token cannot
    change; a client-owned token is refused by the route itself (the staff routes refuse any client account, session
    or token: web/v1/projects.py), whatever its scope, the setting and its owner being a company head."""
    project_id = project("Acme/Branding")
    head = client_of(project_id, "brand-tokenhead2")
    heads.save(project_id, [head], "admin1")
    live.change({"project_branding_by_clients": True})
    person("brand-tokenadmin", "admin")
    staff_writer = api_tokens.create("branding staff w", "write", "brand-tokenadmin")
    staff_reader = api_tokens.create("branding staff r", "read", "brand-tokenadmin")
    head_writer = api_tokens.create("branding head w", "write", head)

    assert _token_call(app, staff_reader, "PUT", project_id, portal=False).status_code == 403
    assert _token_call(app, head_writer, "PUT", project_id, portal=False).status_code == 403
    assert _token_call(app, head_writer, "DELETE", project_id, portal=False).status_code == 403
    assert images.get(project_id, "icon") is None
    assert _token_call(app, staff_writer, "PUT", project_id, portal=False).status_code == 200
    assert any("by role" in e["detail"] for e in audit.latest(20) if e["event"] == "project icon changed")
    assert _token_call(app, staff_reader, "GET", project_id, portal=False).status_code == 200
    assert _token_call(app, staff_writer, "DELETE", project_id, portal=False).status_code == 204
    assert any(e["event"] == "project icon removed" for e in audit.latest(20))


def _give_access(project_id: str, model: str, mode: str, grants: list[dict[str, str]]) -> None:
    projects.change(project_id, lambda p: {**p, "access": {"model": model, "mode": mode, "grants": grants}})
    access.forget_restrictions()


def test_the_admin_level_of_the_project_may_and_the_maintainer_level_may_not(app: Flask) -> None:
    """NOT RUN. Under project roles the right projects.branding belongs to the Admin level of the project, whatever
    the person's panel role is; the maintainer level does not have it."""
    project_id = project("Acme/Branding")
    person("brand-padmin", "maintainer")
    person("brand-pmaint", "maintainer")
    grants = [
        {"type": "user", "id": "brand-padmin", "level": "admin"},
        {"type": "user", "id": "brand-pmaint", "level": "maintainer"},
    ]
    _give_access(project_id, "project_roles", "panel_roles", grants)
    try:
        admin_client, admin_headers = signed_in(app, "brand-padmin")
        maintainer_client, maintainer_headers = signed_in(app, "brand-pmaint")
        assert _put(maintainer_client, maintainer_headers, project_id).status_code == 403
        assert _put(admin_client, admin_headers, project_id).status_code == 200
        assert any("by role" in e["detail"] for e in audit.latest(20) if e["event"] == "project icon changed")
        assert maintainer_client.delete(_url(project_id), headers=maintainer_headers).status_code == 403
        assert admin_client.delete(_url(project_id), headers=admin_headers).status_code == 204
        assert any(e["event"] == "project icon removed" for e in audit.latest(20))
    finally:
        _give_access(project_id, "legacy", "panel_roles", [])


def test_a_restricted_project_stays_hidden_from_people_it_does_not_name(app: Flask) -> None:
    """NOT RUN. A restricted project answers 404, not 403, to a developer it does not name, on both routes."""
    project_id = project("Acme/Branding")
    client, headers = signed_in(app, person("brand-developer", "developer"))
    _give_access(project_id, "legacy", "restricted", [{"type": "user", "id": "admin1", "level": "admin"}])
    try:
        assert _put(client, headers, project_id).status_code == 404
        assert client.delete(_url(project_id), headers=headers).status_code == 404
        assert images.get(project_id, "icon") is None
    finally:
        _give_access(project_id, "legacy", "panel_roles", [])


def test_a_client_of_another_project_does_not_see_it_at_all(app: Flask) -> None:
    mine = project("Acme/Branding")
    theirs = project("Acme/Other-branding")
    stranger = client_of(theirs, "brand-stranger")
    heads.save(theirs, [stranger], "admin1")
    client, headers = signed_in(app, stranger)
    assert _put(client, headers, mine, portal=True).status_code == 404
    assert client.delete(_url(mine, portal=True), headers=headers).status_code == 404


def test_the_project_says_whether_the_caller_may_change_its_pictures(app: Flask) -> None:
    project_id = project("Acme/Branding")
    head = client_of(project_id, "brand-head2")
    heads.save(project_id, [head], "admin1")
    person("brand-admin2", "admin")
    person("brand-dev2", "developer")
    for name, may in (("brand-admin2", True), ("brand-dev2", False)):
        client, _ = signed_in(app, name)
        shown = client.get(f"/api/v1/projects/{project_id}").get_json()["data"]
        assert shown["can_change_pictures"] is may, name
    client, _ = signed_in(app, head)
    assert client.get(f"/api/v1/client/projects/{project_id}").get_json()["data"]["can_change_pictures"] is False
    live.change({"project_branding_by_clients": True})
    assert client.get(f"/api/v1/client/projects/{project_id}").get_json()["data"]["can_change_pictures"] is True
    live.change({"project_branding_by_clients": False})
    assert client.get(f"/api/v1/client/projects/{project_id}").get_json()["data"]["can_change_pictures"] is False


def test_the_matrix_cannot_give_the_right_to_a_level_below_admin() -> None:
    """NOT RUN. projects.branding is a right of the Admin level only: checked() refuses it for every editable level
    and rights() ignores a stored change for a level below admin."""
    assert "projects.branding" in project_roles.ADMIN_ONLY
    assert "projects.branding" in project_roles.rights(None, "admin", None)
    for level in project_roles.EDITABLE_LEVELS:
        with pytest.raises(ValueError, match="Admin level only"):
            project_roles.checked({level: {"project": ["projects.branding"]}})
        stored = {"access": {"matrix": {level: {"project": ["projects.branding"]}}}}
        assert "projects.branding" not in project_roles.rights(stored, level, "production")
    assert "projects.branding" not in project_roles.describe(None)["rights"]["project"]


def _riff(chunk: bytes, body: bytes) -> bytes:
    size = len(body).to_bytes(4, "little")
    return b"RIFF" + (4 + 8 + len(body)).to_bytes(4, "little") + b"WEBP" + chunk + size + body


def test_a_webp_icon_is_accepted_in_its_three_forms() -> None:
    extended = _riff(b"VP8X", b"\0" * 4 + (127).to_bytes(3, "little") + (127).to_bytes(3, "little"))
    lossless = _riff(b"VP8L", b"\x2f" + (127 | (127 << 14)).to_bytes(4, "little") + b"\0" * 8)
    lossy = _riff(b"VP8 ", b"\0" * 3 + b"\x9d\x01\x2a" + (128).to_bytes(2, "little") + (128).to_bytes(2, "little"))
    for data in (extended, lossless, lossy):
        assert images.check("icon", data) == ("webp", 128, 128)
