"""Check my file (projects/odoosh_check.py) and the missing-modules policy of the move: an uploaded Odoo.sh backup is
read without importing, and the modules it needs that the repository lacks are listed before production."""

# ruff: noqa: F811

from __future__ import annotations

import io
import json
import zipfile
from collections.abc import Iterator
from typing import Any

import pytest

from sudoo.config import settings
from sudoo.instances import imports, stages
from sudoo.projects import odoosh_check as check
from sudoo.projects import odoosh_move as om
from test_odoosh_move import Fake, _finish_import, fake  # noqa: F401

DUMP = (
    "SET x = 1;\n"
    "COPY public.ir_module_module (id, name, state, latest_version) FROM stdin;\n"
    "1\tbase\tinstalled\t18.0.1.3\n"
    "2\tsale\tinstalled\t18.0.1.0\n"
    "3\tweb_studio\tinstalled\t18.0.1.0\n"
    "4\tacme_fees\tinstalled\t18.0.1.0\n"
    "5\tacme_old\tuninstalled\t18.0.1.0\n"
    "6\tacme_extra\tinstalled\t18.0.1.0\n"
    "\\.\n"
    "COPY public.res_partner (id, name) FROM stdin;\n"
    "1\tsecret customer\n"
    "\\.\n"
)


class Known(check.Lists):
    def __init__(self, listed: bool = True) -> None:
        self.listed = listed

    def odoo(self, version: str) -> tuple[set[str] | None, set[str] | None]:
        return ({"base", "sale"}, {"web_studio"}) if self.listed else (None, None)

    def repository(self, instance: str, repository: str | None = None, branch: str | None = None) -> set[str] | None:
        return {"acme_fees"}


def _upload(content: bytes, name: str = "qa.zip") -> dict[str, Any]:
    meta = imports.start("check-inst", "tester", name, len(content))
    return imports.append(meta, 0, content)


def _zip(dump: str = DUMP, manifest: dict[str, Any] | None = None) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("dump.sql", dump)
        archive.writestr("manifest.json", json.dumps(manifest or {"version": "18.0", "major_version": "18.0"}))
    return out.getvalue()


@pytest.fixture
def known(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(check, "lists", Known())
    yield


def test_the_installed_modules_are_read_from_the_dump_and_no_table_data() -> None:
    names = check.installed_modules(iter(DUMP.splitlines(keepends=True)))
    assert names == ["base", "sale", "web_studio", "acme_fees", "acme_extra"]  # not the uninstalled one


def test_a_file_is_read_without_import_and_the_missing_modules_are_named(known: None) -> None:
    meta = _upload(_zip())
    try:
        report = check.check(meta, "check-inst", "18.0")
    finally:
        imports.remove(meta["id"])
    assert report["version"] == "18.0" and report["installed"] == 5 and report["listed"] is True
    assert report["enterprise_found"] == ["web_studio"]
    assert report["custom"] == ["acme_extra", "acme_fees"]
    assert report["missing"] == ["acme_extra"]  # acme_fees is in the repository
    assert "secret" not in json.dumps(report)  # names and counts only, never rows


def test_without_the_lists_of_odoos_modules_nothing_is_declared_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(check, "lists", Known(listed=False))
    meta = _upload(_zip())
    try:
        report = check.check(meta, "check-inst", "18.0")
    finally:
        imports.remove(meta["id"])
    assert report["missing"] is None and report["custom"] is None and report["listed"] is False
    assert "not known" in report["note"]


def test_a_file_the_import_would_refuse_is_refused_here(known: None) -> None:
    meta = _upload(_zip(manifest={"version": "17.0"}))
    try:
        with pytest.raises(imports.ImportProblem, match="Odoo 17"):
            check.check(meta, "check-inst", "18.0")
    finally:
        imports.remove(meta["id"])
    bad = _upload(b"not a zip")
    try:
        with pytest.raises(imports.ImportProblem):
            check.check(bad, "check-inst", "18.0")
    finally:
        imports.remove(bad["id"])


def _plan(fake: Fake) -> str:
    doc = om.start("acme", "yousef")
    for branch in ("dev-a", "staging", "main"):
        om.attach_file(doc["id"], branch, f"up-{branch}", "yousef")
    om.check_enterprise(doc["id"])
    return str(doc["id"])


def _until_production(fake: Fake, doc_id: str) -> None:
    for branch, instance in (("dev-a", "acme-dev-a"), ("staging", "acme-staging")):
        om.import_branch(doc_id, branch, "yousef")
        _finish_import(doc_id, fake, instance)
    om.confirm_production(doc_id, stages.PRODUCTION, "yousef")


def test_missing_modules_only_warn_by_default(fake: Fake) -> None:
    doc_id = _plan(fake)
    fake.reports["acme-main"] = {"missing": ["acme_extra"], "listed": True, "version": "18.0"}
    om.check_file_report(doc_id, "main", "yousef")
    found = om.missing_modules(om.get(doc_id) or {})
    assert found["missing"] == {"main": ["acme_extra"]} and found["policy"] == "warn"
    _until_production(fake, doc_id)
    started = om.import_branch(doc_id, "main", "yousef")  # a warning, not a stop
    assert next(s for s in started["steps"] if s["branch"] == "main")["state"] == "importing"


def test_missing_modules_block_production_when_the_policy_says_so(fake: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "odoosh_missing_modules_policy", "block")
    doc_id = _plan(fake)
    _until_production(fake, doc_id)
    with pytest.raises(om.MoveError, match="Read the files first"):
        om.import_branch(doc_id, "main", "yousef")  # the files must be read first
    fake.reports["acme-main"] = {"missing": ["acme_extra"], "listed": True, "version": "18.0"}
    om.check_file_report(doc_id, "main", "yousef")
    with pytest.raises(om.MoveError, match="acme_extra"):
        om.import_branch(doc_id, "main", "yousef")
    fake.reports["acme-main"] = {"missing": [], "listed": True, "version": "18.0"}
    om.check_file_report(doc_id, "main", "yousef")
    assert om.import_branch(doc_id, "main", "yousef")  # nothing missing any more


def test_a_file_must_be_attached_before_it_can_be_read(fake: Fake) -> None:
    doc = om.start("acme", "yousef")
    with pytest.raises(om.MoveError, match="Attach"):
        om.check_file_report(doc["id"], "main", "yousef")
