"""Who may use a backup once its instance and branch are gone (web/v1/backups.py, projects/access.py): the stage the
instance had is recorded in the backup, so production's stays production's."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from sudoo import projects
from sudoo.instances import backups, stages
from sudoo.projects import access


@pytest.fixture
def project() -> Iterator[projects.Document]:
    made = projects.create(repository="Acme/Stages", odoo_version="18.0", edition="community", origin="linked",
                           user="t")  # fmt: skip
    projects.change(made["id"], lambda p: {**p, "branches": {
        "main": {"stage": "production"}, "test": {"stage": "staging"}, "dev": {"stage": "development"}}})  # fmt: skip
    yield projects.get(made["id"]) or made
    projects.remove(made["id"])


@pytest.mark.parametrize(
    ("branch", "then", "expected"),
    [
        ("gone", stages.PRODUCTION, stages.PRODUCTION),
        ("gone", stages.STAGING, stages.STAGING),
        ("gone", stages.DEVELOPMENT, stages.DEVELOPMENT),
        ("gone", None, stages.PRODUCTION),  # nobody knows what it holds
        ("dev", None, stages.DEVELOPMENT),
        ("test", None, stages.STAGING),
        ("dev", stages.PRODUCTION, stages.PRODUCTION),  # the branch was production when it was taken
        ("main", stages.DEVELOPMENT, stages.PRODUCTION),
    ],
)
def test_the_stage_a_backup_counts_as(project: projects.Document, branch: str, then: str | None, expected: str) -> None:
    assert access.stage_of_backup(project, branch, then) == expected


def test_a_backup_says_its_stage_only_when_it_is_one(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(backups, "_manifest", lambda file: {"stage": stages.STAGING})
    assert backups.stage("x") == stages.STAGING
    monkeypatch.undo()
    assert backups.stage("missing__db__20260101-000000.zip") is None
