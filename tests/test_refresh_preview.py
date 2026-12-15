"""Before staging is refreshed from production (projects/refresh_preview.py): what is replaced, what stays, and promote
(code) against refresh (data), in plain words."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from flask.testing import FlaskClient

from sudoo import projects
from sudoo.projects import refresh_preview
from tests.instance_helpers import clear, make_instance

Client = tuple[FlaskClient, dict[str, str]]
MADE: list[str] = []


@pytest.fixture
def project() -> Iterator[dict[str, object]]:
    found = projects.create(repository="Acme/Refresh", odoo_version="18.0", edition="community", origin="linked",
                            user="admin1")  # fmt: skip
    pid = str(found["id"])
    projects.change(pid, lambda p: {**p, "branches": {"main": {"stage": "production"}, "qa": {"stage": "staging"}}})
    make_instance(MADE, "rf-prod", "production", PROJECT=pid, GIT_BRANCH="main")
    make_instance(MADE, "rf-qa", "staging", PROJECT=pid, GIT_BRANCH="qa")
    yield projects.get(pid) or found
    clear(MADE)
    projects.change(pid, lambda p: None)


def test_the_preview_names_source_targets_and_what_changes(project: dict[str, object]) -> None:
    found = refresh_preview.preview(project, "qa")
    assert found["source"] == "rf-prod" and found["source_branch"] == "main"
    assert [t["name"] for t in found["targets"]] == ["rf-qa"]
    assert found["replaced"] == refresh_preview.REPLACED and found["kept"] == refresh_preview.KEPT
    assert "not backed up first" in found["lost"]
    assert "code only" in found["promote"] and "data only" in found["refresh"]


def test_a_branch_without_staging_instances_has_no_targets(project: dict[str, object]) -> None:
    assert refresh_preview.preview(project, "main")["targets"] == []


def test_the_api_answers_for_each_staging_branch(admin: Client, project: dict[str, object]) -> None:
    client, _ = admin
    answer = client.get(f"/api/v1/projects/{project['id']}/staging-refresh/preview?branch=qa")
    assert answer.status_code == 200
    (one,) = answer.get_json()["data"]
    assert one["branch"] == "qa" and one["targets"][0]["name"] == "rf-qa"
    every = client.get(f"/api/v1/projects/{project['id']}/staging-refresh/preview").get_json()["data"]
    assert [b["branch"] for b in every] == ["qa"]
