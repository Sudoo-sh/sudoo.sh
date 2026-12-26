"""Personal data masked in copies (instances/masking.py): which copies are masked (the setting, the project's choice,
the stage), the rules (standard Odoo, project additions, a project removing one), the SQL (consistent fake values,
only existing text columns, identifiers checked), the report, the failure that leaves the copy unopened, and the
API. PostgreSQL never runs: the psql calls are replaced."""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from typing import Any

import pytest

from sudoo import projects
from sudoo.config import live
from sudoo.core.jobs import Job, JobError
from sudoo.instances import masking, store
from sudoo.storage import storage

SALT = "0123456789abcdef"


@pytest.fixture(autouse=True)
def _clean() -> Iterator[None]:
    yield
    live.change(dict.fromkeys(live.overrides()))
    for key in list(storage().all(projects.COLLECTION)):
        projects.remove(key)
    for key in list(storage().all(masking.COLLECTION)):
        storage().delete(masking.COLLECTION, key)
    for name in ("mask-stage", "mask-prod", "mask-dev"):
        shutil.rmtree(store.folder(name), ignore_errors=True)


def _instance(name: str, stage: str, project: str = "") -> None:
    folder = store.folder(name)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "docker-compose.yml").write_text("services: {}\n")
    store.write_env(name, {"STAGE": stage, "PROJECT": project, "ODOO_VERSION": "18.0", "DB_NAME": "db1"})


def _project(**options: Any) -> dict[str, Any]:
    found = projects.create(repository="Acme/Mask", odoo_version="18.0", edition="community", origin="linked",
                            user="t")  # fmt: skip
    if options:
        projects.change(found["id"], lambda p: {**p, "options": options})
    return projects.get(found["id"]) or found


# ---------------------------------------------------------------- which copies


def test_off_by_default_and_never_for_production() -> None:
    _instance("mask-stage", "staging")
    _instance("mask-prod", "production")
    assert masking.applies("mask-stage") is False
    live.change({"staging_mask_personal_data": True})
    assert masking.applies("mask-stage") is True
    assert masking.applies("mask-prod") is False  # data copied into production is never changed


def test_development_copies_are_masked_too_and_the_project_decides() -> None:
    project = _project(mask_personal_data=True)
    _instance("mask-dev", "development", project["id"])
    assert masking.applies("mask-dev") is True  # the server's setting is off; the project's choice wins
    projects.change(project["id"], lambda p: {**p, "options": {"mask_personal_data": False}})
    live.change({"staging_mask_personal_data": True})
    assert masking.applies("mask-dev") is False


# ---------------------------------------------------------------- the rules


def test_standard_rules_cover_people_and_projects_add_and_remove() -> None:
    found = {(r["model"], r["field"]): r["kind"] for r in masking.rules_for(None)}
    assert found[("res.partner", "email")] == "email"
    assert found[("res.partner", "name")] == "name"
    assert found[("res.partner.bank", "acc_number")] == "bank_account"
    assert found[("res.partner", "vat")] == "vat"
    assert found[("res.partner", "comment")] == "note"
    assert ("res.users", "login") not in found  # people still sign in to the copy
    project = _project()
    masking.save_rules(project["id"], [
        {"model": "x_loyalty.card", "field": "x_holder", "kind": "name"},
        {"model": "res.partner", "field": "comment", "kind": "keep"},
    ])  # fmt: skip
    mine = {(r["model"], r["field"]): r["kind"] for r in masking.rules_for(projects.get(project["id"]))}
    assert mine[("x_loyalty.card", "x_holder")] == "name"
    assert ("res.partner", "comment") not in mine


def test_rules_are_checked() -> None:
    project = _project()
    for bad in (
        {"model": "res.partner; DROP TABLE x", "field": "name", "kind": "name"},
        {"model": "res.partner", "field": "na-me", "kind": "name"},
        {"model": "res.partner", "field": "name", "kind": "shout"},
    ):
        with pytest.raises(masking.MaskingError):
            masking.save_rules(project["id"], [bad])
    live.change({"staging_mask_rules_max": 1})
    with pytest.raises(masking.MaskingError):
        masking.save_rules(project["id"], [{"model": "a.b", "field": "c", "kind": "name"}] * 2)


# ---------------------------------------------------------------- the SQL


def test_the_sql_masks_existing_text_columns_with_consistent_values() -> None:
    rules = [
        {"model": "res.partner", "field": "email", "kind": "email"},
        {"model": "crm.lead", "field": "email_from", "kind": "email"},
        {"model": "res.partner", "field": "name", "kind": "name"},
        {"model": "product.template", "field": "name", "kind": "name"},
        {"model": "gone.model", "field": "x", "kind": "name"},
    ]
    columns = {
        ("res_partner", "email"): "character varying",
        ("crm_lead", "email_from"): "character varying",
        ("res_partner", "name"): "character varying",
        ("product_template", "name"): "jsonb",
    }
    planned, skipped = masking.plan(rules, columns, SALT)
    assert [p["field"] for p in planned] == ["email", "email_from", "name"]
    email, lead, name = (p["sql"] for p in planned)
    # the same function of the same value in both tables: one person, one fake address
    assert "md5('0123456789abcdef' || lower(btrim(\"email\")))" in email
    assert "md5('0123456789abcdef' || lower(btrim(\"email_from\")))" in lead
    assert "'@example.invalid'" in email and email.startswith('WITH masked AS (UPDATE "res_partner" SET "email"')
    assert "RETURNING 1) SELECT count(*) FROM masked" in email
    assert "NOT IN (SELECT partner_id FROM res_company" in name  # the companies' own partners keep their name
    assert {(s["model"], s["reason"]) for s in skipped} == {("product.template", "not_text"), ("gone.model", "missing")}


def test_a_salt_that_is_not_hex_is_refused() -> None:
    with pytest.raises(ValueError):
        masking.plan([], {}, "x' OR 1=1")


def test_the_script_runs_in_one_transaction() -> None:
    planned, _ = masking.plan([{"model": "res.partner", "field": "phone", "kind": "phone"}],
                              {("res_partner", "phone"): "character varying"}, SALT)  # fmt: skip
    script = masking.script(planned)
    assert script.startswith("BEGIN;") and script.rstrip().endswith("COMMIT;")


# ---------------------------------------------------------------- applying it


class FakePsql:
    def __init__(self, fail: bool = False) -> None:
        self.calls: list[str] = []
        self.fail = fail

    def __call__(self, name: str, db: str, sql: str) -> str:
        self.calls.append(sql)
        if "information_schema.columns" in sql:
            return "res_partner|email|character varying\nres_partner|name|character varying\n"
        if self.fail:
            raise JobError("psql: ERROR: deadlock")
        return "\n".join(str(3 + i) for i in range(sql.count("RETURNING 1")))


def test_applying_masks_records_a_report_and_tells_the_job(monkeypatch: pytest.MonkeyPatch) -> None:
    _instance("mask-stage", "staging")
    live.change({"staging_mask_personal_data": True})
    fake = FakePsql()
    monkeypatch.setattr(masking, "_psql", fake)
    job = Job("mask-stage", "Rebuild", "rebuild", "ada")
    report = masking.apply(job, "mask-stage", "db1")
    assert report is not None and report["masked_rows"] == 7 and report["masked_columns"] == 2
    assert sorted(r["rows"] for r in report["rules"]) == [3, 4]
    assert {r["field"] for r in report["rules"]} == {"email", "name"}
    assert SALT not in fake.calls[1]  # a fresh random salt for each copy
    assert masking.report("mask-stage")["masked_rows"] == 7
    assert any("masked" in n["text"] for n in job.notes)
    assert "salt" not in masking.report("mask-stage")  # never kept


def test_a_failed_mask_fails_the_job(monkeypatch: pytest.MonkeyPatch) -> None:
    _instance("mask-stage", "staging")
    live.change({"staging_mask_personal_data": True})
    monkeypatch.setattr(masking, "_psql", FakePsql(fail=True))
    with pytest.raises(JobError) as failed:
        masking.apply(Job("mask-stage", "Rebuild", "rebuild", "ada"), "mask-stage", "db1")
    assert "not opened" in str(failed.value)


def test_nothing_happens_when_it_does_not_apply(monkeypatch: pytest.MonkeyPatch) -> None:
    _instance("mask-stage", "staging")
    fake = FakePsql()
    monkeypatch.setattr(masking, "_psql", fake)
    assert masking.apply(Job("mask-stage", "Rebuild", "rebuild", "ada"), "mask-stage", "db1") is None
    assert fake.calls == []


def test_neutralising_a_copy_masks_it(monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo.instances import backups

    _instance("mask-stage", "staging")
    seen: list[str] = []
    monkeypatch.setattr(masking, "apply", lambda job, name, db, quiet=False: seen.append(name) or None)
    job = Job("mask-stage", "Rebuild", "rebuild", "ada")
    monkeypatch.setattr(job, "run", lambda cmd, **kw: None)
    monkeypatch.setattr(job, "run_unchecked", lambda cmd, **kw: 0)
    backups.neutralize(job, "mask-stage", "db1")
    assert seen == ["mask-stage"]


# ---------------------------------------------------------------- the API


def test_the_api_reads_and_changes_a_projects_rules(admin: Any) -> None:
    project = _project()
    client, headers = admin
    found = client.get(f"/api/v1/projects/{project['id']}/masking").get_json()["data"]
    assert found["enabled"] is False and found["own"] is None and found["rules"] == []
    assert any(r["model"] == "res.partner" for r in found["defaults"])
    answer = client.put(f"/api/v1/projects/{project['id']}/masking", headers=headers, json={
        "mask": True, "rules": [{"model": "x_club.member", "field": "x_phone", "kind": "phone"}]})  # fmt: skip
    assert answer.status_code == 200, answer.get_json()
    data = answer.get_json()["data"]
    assert data["enabled"] is True and data["own"] is True and data["rules"][0]["field"] == "x_phone"
    bad = client.put(f"/api/v1/projects/{project['id']}/masking", headers=headers,
                     json={"rules": [{"model": "x", "field": "y z", "kind": "name"}]})  # fmt: skip
    assert bad.status_code == 400


def test_the_instance_report_in_the_api(admin: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    _instance("mask-stage", "staging")
    live.change({"staging_mask_personal_data": True})
    monkeypatch.setattr(masking, "_psql", FakePsql())
    masking.apply(Job("mask-stage", "Rebuild", "rebuild", "ada"), "mask-stage", "db1")
    data = admin[0].get("/api/v1/instances/mask-stage/masking").get_json()["data"]
    assert data["masked_rows"] == 7 and data["at"]
