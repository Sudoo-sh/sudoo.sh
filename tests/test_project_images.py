"""A project's icon and banner (projects/images.py, web/v1/projects.py): what is accepted is decided by the first bytes
and the size, never by the name or the type the browser says; an SVG that could run or load anything is refused, and
every SVG is served with a policy that runs and loads nothing."""

from __future__ import annotations

import struct
import uuid
import zlib
from collections.abc import Iterator
from typing import Any

import pytest
from flask.testing import FlaskClient

from sudoo import projects
from sudoo.projects import images
from sudoo.storage import storage

Client = tuple[FlaskClient, dict[str, str]]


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


SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10" fill="#7a3"/></svg>'


@pytest.fixture
def project() -> Iterator[dict[str, Any]]:
    before = set(storage().all(projects.COLLECTION))
    made = projects.create(
        repository=f"Acme/img-{uuid.uuid4().hex[:8]}",
        odoo_version="18.0",
        edition="community",
        origin="linked",
        user="t",
    )
    yield made
    images.forget(made["id"])
    for project_id in set(storage().all(projects.COLLECTION)) - before:
        storage().delete(projects.COLLECTION, project_id)


def test_an_icon_must_be_square_small_and_a_real_png_jpeg_or_svg() -> None:
    assert images.check("icon", _png(128, 128)) == ("png", 128, 128)
    assert images.check("icon", SVG)[0] == "svg"
    for data, why in [
        (_png(128, 64), "square"),
        (_png(32, 32), "square"),
        (_png(128, 128, extra=300 * 1024), "256 KB"),
        (b"", "Choose a picture"),
        (b"GIF89a" + b"\0" * 40, "PNG, JPEG, WEBP or SVG"),
        (b"<html><script>alert(1)</script></html>", "PNG, JPEG, WEBP or SVG"),
    ]:
        with pytest.raises(ValueError, match=why):
            images.check("icon", data)
    with pytest.raises(ValueError):
        images.check("favicon", _png(128, 128))


def test_a_banner_must_be_wide_and_at_most_a_megabyte_and_never_an_svg() -> None:
    assert images.check("banner", _png(1200, 300)) == ("png", 1200, 300)
    for data, why in [
        (_png(1000, 300), "at least 1200 x 300"),
        (_png(1200, 250), "at least 1200 x 300"),
        (_png(1200, 700), "at least 1200 x 300"),  # not wide enough for its height
        (_png(1200, 300, extra=1100 * 1024), "1024 KB"),
        (SVG, "PNG, JPEG or WEBP"),
    ]:
        with pytest.raises(ValueError, match=why):
            images.check("banner", data)


@pytest.mark.parametrize(
    "body",
    [
        b"<script>alert(1)</script>",
        b'<rect onload="x()"/>',
        b'<a href="javascript:alert(1)"><rect/></a>',
        b'<image href="https://evil.example/x.png"/>',
        b'<image xlink:href="http://evil.example/x.png"/>',
        b"<foreignObject><div/></foreignObject>",
        b"<svg:foreignObject><div/></svg:foreignObject>",
        b'<x:script xmlns:x="http://www.w3.org/2000/svg">alert(1)</x:script>',
        b'<h:form xmlns:h="http://www.w3.org/1999/xhtml" action="/x"><h:input name="password"/></h:form>',
        b"<h:iframe/>",
        b"<!DOCTYPE svg [<!ENTITY a 'b'>]>",
        b'<!ENTITY a SYSTEM "file:///etc/passwd">',
        b'<a href="&#106;avascript:alert(1)"><rect/></a>',  # a character reference spells the scheme
        b'<a href="java&#x09;script:alert(1)"><rect/></a>',
        b"<style>@import url(http://evil.example/x.css);</style>",
        b'<rect style="fill:url(https://evil.example/p.svg#a)"/>',
        b'<image href=  "  https://evil.example/x.png"/>',  # spaces on both sides of the quote
        b'<rect style="fill:url( \'  https://evil.example/p.svg#a)"/>',
    ],
)
def test_an_svg_with_anything_that_could_run_or_load_is_refused(body: bytes) -> None:
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">' + body + b"</svg>"
    with pytest.raises(ValueError):
        images.check("icon", svg)


def test_an_svg_with_local_references_and_plain_styles_is_still_accepted() -> None:
    body = (
        b'<defs><linearGradient id="g"/></defs><rect fill="url(#g)" style="stroke:#333;fill:url(#g)"/><use href="#g"/>'
    )
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">' + body + b"</svg>"
    assert images.check("icon", svg)[0] == "svg"


def test_an_svg_with_prefixed_drawing_is_still_accepted() -> None:
    """Drawing programs write prefixes: <svg:g>, <sodipodi:namedview>, <inkscape:grid>."""
    body = b'<svg:g><svg:rect id="formula"/></svg:g><sodipodi:namedview id="base"/><title>Script and form</title>'
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">' + body + b"</svg>"
    assert images.check("icon", svg)[0] == "svg"


def test_an_svg_opened_by_its_address_acts_on_nothing() -> None:
    from sudoo.web.security import SVG_POLICY

    rules = {rule.strip() for rule in SVG_POLICY.split(";")}
    assert {"default-src 'none'", "base-uri 'none'", "form-action 'none'", "frame-ancestors 'none'", "sandbox"} <= rules


def test_the_svg_check_stays_fast_on_long_runs_of_spaces() -> None:
    """A long run of spaces after href= or url( once made the check take minutes for one upload."""
    import time

    from sudoo.products.manifest_check import SVG_UNSAFE

    for start in (b"href=", b"url(", b"<"):
        started = time.monotonic()
        SVG_UNSAFE.search(b"<svg>" + start + b"\t" * 200_000)
        assert time.monotonic() - started < 1


def test_the_type_is_decided_by_the_bytes_not_by_the_name_or_the_claimed_type(
    admin: Client, project: dict[str, Any]
) -> None:
    client, headers = admin
    url = f"/api/v1/projects/{project['id']}/images/icon"
    html = client.put(
        url, data=b"<html><script>1</script></html>", content_type="application/octet-stream", headers=headers
    )
    assert html.status_code == 400
    wrong = client.put(url, data=_png(128, 128), content_type="image/svg+xml", headers=headers)
    assert wrong.status_code == 415
    assert images.get(project["id"], "icon") is None


def test_upload_serve_replace_and_remove_over_the_api(admin: Client, project: dict[str, Any]) -> None:
    client, headers = admin
    base = f"/api/v1/projects/{project['id']}/images"
    assert client.get(f"{base}/icon", headers=headers).status_code == 404
    first = _png(128, 128)
    put = client.put(f"{base}/icon", data=first, content_type="application/octet-stream", headers=headers)
    assert put.status_code == 200
    shown = put.get_json()["data"]
    assert shown["icon"].startswith(f"{base}/icon?v=") and shown["banner"] is None
    served = client.get(f"{base}/icon", headers=headers)
    assert served.status_code == 200 and served.data == first and served.mimetype == "image/png"
    assert served.headers["X-Content-Type-Options"] == "nosniff"
    detail = client.get(f"/api/v1/projects/{project['id']}", headers=headers).get_json()["data"]
    assert detail["images"]["icon"] == shown["icon"]
    second = _png(256, 256)
    changed = client.put(f"{base}/icon", data=second, content_type="application/octet-stream", headers=headers)
    assert changed.get_json()["data"]["icon"] != shown["icon"]  # a new digest: browsers fetch the new picture
    assert client.delete(f"{base}/icon", headers=headers).status_code == 204
    assert client.get(f"{base}/icon", headers=headers).status_code == 404
    assert client.put(
        f"{base}/other", data=first, content_type="application/octet-stream", headers=headers
    ).status_code in (404, 415)


def test_an_svg_is_served_with_a_policy_that_runs_and_loads_nothing(admin: Client, project: dict[str, Any]) -> None:
    from sudoo.web.security import SVG_POLICY

    client, headers = admin
    url = f"/api/v1/projects/{project['id']}/images/icon"
    assert client.put(url, data=SVG, content_type="application/octet-stream", headers=headers).status_code == 200
    served = client.get(url, headers=headers)
    assert served.mimetype == "image/svg+xml"
    assert served.headers["Content-Security-Policy"] == SVG_POLICY


def test_a_picture_over_a_megabyte_is_refused_before_it_is_read(admin: Client, project: dict[str, Any]) -> None:
    client, headers = admin
    big = client.put(
        f"/api/v1/projects/{project['id']}/images/banner",
        data=b"\0" * (2**20 + 4096),
        content_type="application/octet-stream",
        headers=headers,
    )
    assert big.status_code in (400, 413)
    assert images.get(project["id"], "banner") is None


def test_someone_who_cannot_manage_the_project_cannot_change_its_pictures(
    operator: Client, project: dict[str, Any]
) -> None:
    client, headers = operator
    url = f"/api/v1/projects/{project['id']}/images/icon"
    put = client.put(url, data=_png(128, 128), content_type="application/octet-stream", headers=headers)
    assert put.status_code in (403, 404)
    assert images.get(project["id"], "icon") is None


def test_a_deleted_projects_pictures_go_with_it(project: dict[str, Any]) -> None:
    images.save(project["id"], "icon", _png(128, 128), "t")
    images.save(project["id"], "banner", _png(1200, 300), "t")
    images.forget(project["id"])
    assert images.addresses(project["id"]) == {"icon": None, "banner": None}
