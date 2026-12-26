"""A person's profile picture (account_pictures.py, web/v1/account_pictures.py): the bytes decide what is accepted, the
limits are settings, an SVG that could run or load anything is refused, an administrator may remove another person's
picture but never set it, and while ACCOUNT_PICTURES is off nothing is shown, sent or accepted."""

from __future__ import annotations

import struct
import uuid
import zlib
from collections.abc import Iterator
from typing import Any

import pytest
from flask.testing import FlaskClient

from sudoo import account_pictures as pictures
from sudoo import accounts
from sudoo.config import live, settings
from sudoo.core import audit

Client = tuple[FlaskClient, dict[str, str]]
OCTETS = "application/octet-stream"
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10" fill="#7a3"/></svg>'


def _png(width: int, height: int, extra: int = 0) -> bytes:
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(b"\0" * 8))
        + (chunk(b"tEXt", b"x" * extra) if extra else b"")
        + chunk(b"IEND", b"")
    )


@pytest.fixture(autouse=True)
def defaults() -> Iterator[None]:
    reset = dict.fromkeys(
        ("account_pictures", "account_picture_max_kb", "account_picture_min_px", "account_picture_max_px")
    )
    live.change(reset)
    yield
    live.change(reset)
    for name in ("admin1", "sync1"):
        pictures.forget(name)


def test_the_settings_have_their_defaults_and_are_live() -> None:
    assert settings.account_pictures is True
    assert (settings.account_picture_max_kb, settings.account_picture_min_px, settings.account_picture_max_px) == (
        512,
        64,
        1024,
    )
    live.change({"account_picture_max_kb": 100})
    assert settings.account_picture_max_kb == 100


def test_a_picture_must_be_square_between_the_pixel_limits_and_a_real_png_or_svg() -> None:
    assert pictures.check(_png(128, 128)) == ("png", 128, 128)
    assert pictures.check(SVG)[0] == "svg"
    for data, why in [
        (_png(128, 64), "square"),
        (_png(32, 32), "at least 64"),
        (_png(2000, 2000), "at most 1024"),
        (_png(128, 128, extra=600 * 1024), "at most 512 KB"),
        (b"GIF89a" + b"\0" * 40, "PNG, JPEG, WebP or SVG"),
        (b"<html><script>alert(1)</script></html>", "PNG, JPEG, WebP or SVG"),
        (b"", "Choose a picture"),
    ]:
        with pytest.raises(ValueError, match=why):
            pictures.check(data)


def test_the_pixel_and_size_limits_follow_the_settings() -> None:
    live.change({"account_picture_min_px": 200, "account_picture_max_px": 300, "account_picture_max_kb": 16})
    with pytest.raises(ValueError, match="at least 200"):
        pictures.check(_png(128, 128))
    with pytest.raises(ValueError, match="at most 300"):
        pictures.check(_png(400, 400))
    with pytest.raises(ValueError, match="at most 16 KB"):
        pictures.check(_png(250, 250, extra=20 * 1024))
    assert pictures.check(_png(250, 250))[0] == "png"


@pytest.mark.parametrize(
    "body",
    [
        b"<script>alert(1)</script>",
        b'<rect onclick="x()"/>',
        b'<a href="https://evil.example/"><rect/></a>',
        b"<foreignObject><div/></foreignObject>",
        b'<image href="javascript:alert(1)"/>',
        b"<!DOCTYPE svg [<!ENTITY a 'b'>]>",
        b"<text>&#106;avascript:</text>",
        b'<rect style="fill:url(https://evil.example/p.svg#a)"/>',
    ],
)
def test_an_svg_with_anything_that_could_run_or_load_is_refused(body: bytes) -> None:
    with pytest.raises(ValueError):
        pictures.check(b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">' + body + b"</svg>")


def test_upload_serve_replace_and_remove_over_the_api(admin: Client) -> None:
    client, headers = admin
    put = client.put("/api/v1/accounts/me/picture", data=_png(128, 128), content_type=OCTETS, headers=headers)
    assert put.status_code == 200, put.get_json()
    url = put.get_json()["data"]["picture_url"]
    assert url.startswith("/api/v1/accounts/admin1/picture?v=")
    served = client.get(url)
    assert served.status_code == 200 and served.mimetype == "image/png"
    assert served.headers["X-Content-Type-Options"] == "nosniff"
    assert "default-src" in served.headers["Content-Security-Policy"]
    # the same picture under "me"
    assert client.get("/api/v1/accounts/me/picture").data == served.data
    # every answer that lists people carries it
    assert client.get("/api/v1/account").get_json()["data"]["picture_url"] == url
    assert client.get("/api/v1/session").get_json()["data"]["picture_url"] == url
    users = {u["name"]: u for u in client.get("/api/v1/users").get_json()["data"]}
    assert users["admin1"]["picture_url"] == url and users["sync1"]["picture_url"] is None
    # a new picture has a new address
    again = client.put("/api/v1/accounts/me/picture", data=SVG, content_type=OCTETS, headers=headers)
    assert again.get_json()["data"]["picture_url"] != url
    assert client.get(again.get_json()["data"]["picture_url"]).mimetype == "image/svg+xml"
    assert client.delete("/api/v1/accounts/me/picture", headers=headers).status_code == 204
    assert client.get("/api/v1/accounts/admin1/picture").status_code == 404
    assert client.get("/api/v1/account").get_json()["data"]["picture_url"] is None
    assert client.delete("/api/v1/accounts/me/picture", headers=headers).status_code == 404


def test_bad_uploads_are_refused(admin: Client) -> None:
    client, headers = admin
    url = "/api/v1/accounts/me/picture"
    assert client.put(url, data=_png(128, 128), content_type="image/png", headers=headers).status_code == 415
    assert client.put(url, data=b"GIF89a" + b"\0" * 40, content_type=OCTETS, headers=headers).status_code == 400
    assert client.put(url, data=_png(32, 32), content_type=OCTETS, headers=headers).status_code == 400
    assert client.put(url, data=b"", content_type=OCTETS, headers=headers).status_code == 400
    assert client.get(url).status_code == 404
    assert client.put(url, data=b"x" * (3 * 2**20), content_type=OCTETS, headers=headers).status_code == 413


def test_an_svg_is_served_with_a_policy_that_runs_and_loads_nothing(admin: Client) -> None:
    from sudoo.web.security import SVG_POLICY

    client, headers = admin
    client.put("/api/v1/accounts/me/picture", data=SVG, content_type=OCTETS, headers=headers)
    served = client.get("/api/v1/accounts/admin1/picture")
    assert served.mimetype == "image/svg+xml"
    assert served.headers["Content-Security-Policy"] == SVG_POLICY


def test_nobody_sets_another_persons_picture_and_the_route_is_signed_in_only(admin: Client, app: Any) -> None:
    client, headers = admin
    assert client.put(
        "/api/v1/accounts/sync1/picture", data=_png(128, 128), content_type=OCTETS, headers=headers
    ).status_code in (404, 405, 415)
    assert app.test_client().get("/api/v1/accounts/admin1/picture").status_code == 401


def test_an_administrator_removes_another_persons_picture_and_it_is_logged(admin: Client, operator: Client) -> None:
    other, other_headers = operator
    assert (
        other.put(
            "/api/v1/accounts/me/picture", data=_png(128, 128), content_type=OCTETS, headers=other_headers
        ).status_code
        == 200
    )
    # a developer cannot remove an administrator's, or anyone else's
    client, headers = admin
    client.put("/api/v1/accounts/me/picture", data=_png(128, 128), content_type=OCTETS, headers=headers)
    refused = other.delete("/api/v1/accounts/admin1/picture", headers=other_headers)
    assert refused.status_code == 403
    assert client.get("/api/v1/accounts/admin1/picture").status_code == 200
    # an administrator removes the developer's
    assert client.delete("/api/v1/accounts/sync1/picture", headers=headers).status_code == 204
    assert other.get("/api/v1/accounts/sync1/picture").status_code == 404
    found, _ = audit.search({"event": "profile picture removed"}, "ts", True, 5, 0)
    assert any("sync1" in str(entry.get("detail")) and entry["user"] == "admin1" for entry in found)
    assert client.delete("/api/v1/accounts/nobody-here/picture", headers=headers).status_code == 404


def test_nothing_is_shown_sent_or_accepted_while_the_setting_is_off(admin: Client) -> None:
    client, headers = admin
    client.put("/api/v1/accounts/me/picture", data=_png(128, 128), content_type=OCTETS, headers=headers)
    live.change({"account_pictures": False})
    assert client.get("/api/v1/account").get_json()["data"]["picture_url"] is None
    users = {u["name"]: u for u in client.get("/api/v1/users").get_json()["data"]}
    assert users["admin1"]["picture_url"] is None
    assert client.get("/api/v1/accounts/admin1/picture").status_code == 404
    assert (
        client.put("/api/v1/accounts/me/picture", data=_png(128, 128), content_type=OCTETS, headers=headers).status_code
        == 404
    )
    assert client.get("/api/v1/accounts/me/picture/limits").get_json()["data"]["enabled"] is False
    # the picture stays stored: it is back when the setting is
    live.change({"account_pictures": True})
    assert client.get("/api/v1/accounts/admin1/picture").status_code == 200


def test_a_deleted_accounts_picture_goes_with_it() -> None:
    name = f"gone{uuid.uuid4().hex[:6]}"
    accounts.create(name, "developer", "plum-river-lantern-42-x")
    pictures.save(name, _png(128, 128), name)
    assert pictures.get(name) is not None
    accounts.delete(name)
    assert pictures.get(name) is None


def test_the_limits_are_told_to_the_picture_window(admin: Client) -> None:
    client, _ = admin
    data = client.get("/api/v1/accounts/me/picture/limits").get_json()["data"]
    assert data["enabled"] is True and data["max_kb"] == 512 and data["min_px"] == 64 and data["max_px"] == 1024
