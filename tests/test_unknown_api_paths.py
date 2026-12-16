"""Addresses under /api that the panel does not have: a 404 in the API's problem format, signed in or not; the web
app keeps every other address for its own pages."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from flask import Flask
from flask.testing import FlaskClient

ROOT = Path(__file__).resolve().parents[1]
UNKNOWN = ["/api", "/api/", "/api/nope", "/api/v2/projects", "/api/v1", "/api/v1/", "/api/v1/nope", "/api/x/y/z"]


def _is_problem_404(answer: object, path: str) -> None:
    assert answer.status_code == 404, (path, answer.status_code)  # type: ignore[attr-defined]
    assert answer.mimetype == "application/problem+json", (path, answer.mimetype)  # type: ignore[attr-defined]
    body = answer.get_json()  # type: ignore[attr-defined]
    assert body["status"] == 404 and body["title"] == "Not Found" and body["instance"] == path
    assert answer.headers.get("X-Request-ID")  # type: ignore[attr-defined]


@pytest.mark.parametrize("path", UNKNOWN)
def test_unknown_api_paths_answer_404_when_signed_in(admin: tuple[FlaskClient, dict[str, str]], path: str) -> None:
    client, headers = admin
    _is_problem_404(client.get(path, headers=headers), path)
    _is_problem_404(client.post(path, headers=headers, json={}), path)


@pytest.mark.parametrize("path", [p for p in UNKNOWN if not p.startswith("/api/v1")])
def test_unknown_api_paths_never_send_a_visitor_to_the_sign_in_page(app: Flask, path: str) -> None:
    answer = app.test_client().get(path)
    assert answer.status_code != 302 and "Location" not in answer.headers
    _is_problem_404(answer, path)


def test_the_web_service_sends_every_api_address_to_the_backend() -> None:
    """/api itself too: otherwise the web app's own page answers it with 200."""
    caddyfile = (ROOT / "web" / "Caddyfile").read_text()
    [backend] = re.findall(r"^\s*@backend path (.+)$", caddyfile, re.MULTILINE)
    assert {"/api", "/api/*"} <= set(backend.split())
