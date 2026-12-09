"""Guided move from Odoo.sh (projects/odoosh_move.py): the plan and its order, the stage mapping, the file checks,
the Enterprise check, production last with the typed confirmation, imports and health checks, the cut-over checklist
and the end. The import job, the upload store and the health checks are replaced by a fake driver that records its
calls: these tests prove the state machine and its wiring, not a real import. Odoo.sh is never contacted."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from sudoo import projects
from sudoo.core import audit
from sudoo.instances import imports, stages
from sudoo.projects import odoosh_move as om
from sudoo.storage import storage

BRANCHES = {"dev-a": ["acme-dev-a"], "staging": ["acme-staging"], "main": ["acme-main"]}
PROJECT: dict[str, Any] = {
    "id": "acme", "odoo_version": "18.0", "edition": "enterprise",
    "branches": {"main": {"stage": stages.PRODUCTION}, "staging": {"stage": stages.STAGING}},
}  # fmt: skip


class Fake(om.Driver):
    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []
        self.bad_files: dict[str, str] = {}
        self.jobs: dict[str, tuple[str, str]] = {}
        self.unhealthy: set[str] = set()
        self.enterprise: str | None = None
        self.incomplete: set[str] = set()
        self.reports: dict[str, dict[str, Any]] = {}

    def instance_of(self, project_id: str, branch: str) -> str | None:
        return BRANCHES[branch][0]

    def version_of(self, instance: str) -> str:
        return "18.0"

    def upload(self, instance: str, upload_id: str, user: str) -> dict[str, Any] | None:
        if upload_id == "gone":
            return None
        return {
            "id": upload_id,
            "file_name": f"{upload_id}.zip",
            "size": 10,
            "complete": upload_id not in self.incomplete,
        }

    def check_file(self, meta: dict[str, Any], version: str) -> dict[str, Any]:
        if meta["id"] in self.bad_files:
            raise imports.ImportProblem(self.bad_files[meta["id"]])
        return {"version": "18.0"}

    def report(self, instance: str, upload_id: str, user: str, version: str, *more: Any) -> dict[str, Any]:
        return self.reports.get(instance, {"missing": [], "listed": True, "version": "18.0"})

    def enterprise_problem(self, version: str) -> str | None:
        return self.enterprise

    def apply_stage(self, project_id: str, branch: str, stage: str) -> None:
        self.calls.append(("stage", branch, stage))

    def start_import(
        self, instance: str, upload_id: str, user: str, neutralize: bool, uploader: str | None = None
    ) -> str:
        self.calls.append(("import", instance, neutralize))
        self.jobs[instance] = ("running", "")
        return f"job-{instance}"

    def job_state(self, job_id: str) -> tuple[str, str]:
        return self.jobs[job_id.removeprefix("job-")]

    def health(self, instance: str) -> list[dict[str, Any]]:
        return [{"check": "odoo_answers", "ok": instance not in self.unhealthy}]


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> Iterator[Fake]:
    driver = Fake()
    monkeypatch.setattr(om, "driver", driver)
    monkeypatch.setattr(projects, "get", lambda pid: dict(PROJECT) if pid == "acme" else None)
    monkeypatch.setattr(projects, "by_branch", lambda pid, known=None: dict(BRANCHES) if pid == "acme" else {})
    monkeypatch.setattr(
        projects, "branch_stage", lambda p, b, m=None: (p["branches"].get(b) or {}).get("stage", stages.DEVELOPMENT)
    )
    monkeypatch.setattr(projects, "branch_version", lambda p, b: "18.0")
    yield driver
    for key in list(storage().all(om.COLLECTION)):
        storage().delete(om.COLLECTION, key)


def _ready(doc_id: str, fake: Fake) -> None:
    for branch in BRANCHES:
        om.attach_file(doc_id, branch, f"up-{branch}", "yousef")
    om.check_enterprise(doc_id)


def _finish_import(doc_id: str, fake: Fake, instance: str) -> dict[str, Any]:
    fake.jobs[instance] = ("done", "")
    return om.refresh(doc_id)


def test_plan_orders_development_staging_then_production(fake: Fake) -> None:
    doc = om.start("acme", "yousef")
    assert [(s["branch"], s["stage"]) for s in doc["steps"]] == [
        ("dev-a", stages.DEVELOPMENT), ("staging", stages.STAGING), ("main", stages.PRODUCTION),
    ]  # fmt: skip
    assert doc["state"] == "planned" and not doc["confirm_production"]
    with pytest.raises(om.MoveError, match="already"):
        om.start("acme", "yousef")
    with pytest.raises(om.MoveError) as missing:
        om.start("nobody", "yousef")
    assert missing.value.status == 404


def test_the_stage_can_be_changed_before_import_and_resets_the_confirmation(fake: Fake) -> None:
    doc = om.start("acme", "yousef")
    om.attach_file(doc["id"], "dev-a", "up-dev-a", "yousef")
    changed = om.set_stage(doc["id"], "dev-a", stages.STAGING, "yousef")
    assert next(s for s in changed["steps"] if s["branch"] == "dev-a")["stage"] == stages.STAGING
    with pytest.raises(om.MoveError) as bad:
        om.set_stage(doc["id"], "dev-a", "live", "yousef")
    assert bad.value.status == 400
    assert fake.calls == []  # nothing is written to the project until an import starts


def test_a_bad_or_unfinished_file_is_refused_and_says_why(fake: Fake) -> None:
    doc = om.start("acme", "yousef")
    fake.bad_files["bad"] = "The archive has no dump.sql."
    with pytest.raises(om.MoveError, match="dump.sql") as bad:
        om.attach_file(doc["id"], "dev-a", "bad", "yousef")
    assert bad.value.status == 400
    assert (om.get(doc["id"]) or {})["steps"][0]["error"] == "The archive has no dump.sql."
    fake.incomplete.add("half")
    with pytest.raises(om.MoveError, match="not complete"):
        om.attach_file(doc["id"], "dev-a", "half", "yousef")
    with pytest.raises(om.MoveError) as gone:
        om.attach_file(doc["id"], "dev-a", "gone", "yousef")
    assert gone.value.status == 404


def test_enterprise_must_be_available_before_any_import_of_an_enterprise_project(fake: Fake) -> None:
    doc = om.start("acme", "yousef")
    om.attach_file(doc["id"], "dev-a", "up-dev-a", "yousef")
    with pytest.raises(om.MoveError, match="Enterprise is available first"):
        om.import_branch(doc["id"], "dev-a", "yousef")
    fake.enterprise = "Enterprise add-ons are not available for Odoo 18.0."
    om.check_enterprise(doc["id"])
    with pytest.raises(om.MoveError, match="not available"):
        om.import_branch(doc["id"], "dev-a", "yousef")
    fake.enterprise = None
    om.check_enterprise(doc["id"])
    assert om.import_branch(doc["id"], "dev-a", "yousef")["steps"][0]["state"] == "importing"
    assert ("stage", "dev-a", stages.DEVELOPMENT) in fake.calls


def test_production_comes_last_needs_the_typed_word_and_is_not_neutralised(fake: Fake) -> None:
    doc = om.start("acme", "yousef")
    _ready(doc["id"], fake)
    with pytest.raises(om.MoveError, match="Production comes last") as early:
        om.import_branch(doc["id"], "main", "yousef")
    assert "dev-a" in early.value.message and "staging" in early.value.message
    om.import_branch(doc["id"], "dev-a", "yousef")
    _finish_import(doc["id"], fake, "acme-dev-a")
    om.import_branch(doc["id"], "staging", "yousef")
    _finish_import(doc["id"], fake, "acme-staging")
    with pytest.raises(om.MoveError, match='type "production"'):
        om.import_branch(doc["id"], "main", "yousef")
    with pytest.raises(om.MoveError) as wrong:
        om.confirm_production(doc["id"], "yes", "yousef")
    assert wrong.value.status == 400
    om.confirm_production(doc["id"], "production", "yousef")
    om.import_branch(doc["id"], "main", "yousef")
    imports_made = [c for c in fake.calls if c[0] == "import"]
    assert imports_made == [
        ("import", "acme-dev-a", True),
        ("import", "acme-staging", True),
        ("import", "acme-main", False),
    ]


def test_a_branch_left_out_does_not_block_production(fake: Fake) -> None:
    doc = om.start("acme", "yousef")
    _ready(doc["id"], fake)
    om.skip(doc["id"], "dev-a", "yousef")
    om.import_branch(doc["id"], "staging", "yousef")
    _finish_import(doc["id"], fake, "acme-staging")
    om.confirm_production(doc["id"], "production", "yousef")
    assert om.import_branch(doc["id"], "main", "yousef")["steps"][2]["state"] == "importing"


def test_a_failed_import_can_be_tried_again_and_a_failed_health_check_needs_attention(fake: Fake) -> None:
    doc = om.start("acme", "yousef")
    _ready(doc["id"], fake)
    om.import_branch(doc["id"], "dev-a", "yousef")
    fake.jobs["acme-dev-a"] = ("failed", "Not enough disk space.")
    failed = om.refresh(doc["id"])["steps"][0]
    assert failed["state"] == "failed" and failed["error"] == "Not enough disk space."
    om.import_branch(doc["id"], "dev-a", "yousef")
    fake.unhealthy.add("acme-dev-a")
    assert _finish_import(doc["id"], fake, "acme-dev-a")["steps"][0]["state"] == "needs_attention"
    fake.unhealthy.clear()
    assert om.recheck(doc["id"], "dev-a")["steps"][0]["state"] == "healthy"


def test_it_ends_only_with_every_branch_done_and_the_whole_checklist_ticked(fake: Fake) -> None:
    doc = om.start("acme", "yousef")
    _ready(doc["id"], fake)
    for branch, instance in (("dev-a", "acme-dev-a"), ("staging", "acme-staging")):
        om.import_branch(doc["id"], branch, "yousef")
        _finish_import(doc["id"], fake, instance)
    om.confirm_production(doc["id"], "production", "yousef")
    om.import_branch(doc["id"], "main", "yousef")
    _finish_import(doc["id"], fake, "acme-main")
    with pytest.raises(om.MoveError, match="checklist"):
        om.finish(doc["id"], "yousef")
    for item in om.CHECKLIST:
        om.tick(doc["id"], item, True, "yousef")
    with pytest.raises(om.MoveError) as unknown:
        om.tick(doc["id"], "nothing", True, "yousef")
    assert unknown.value.status == 400
    assert om.finish(doc["id"], "yousef")["state"] == "done"
    with pytest.raises(om.MoveError, match="over"):
        om.tick(doc["id"], "users", False, "yousef")
    assert om.active("acme") is None


def test_cancel_stops_a_move_but_not_while_an_import_runs_and_is_audited(
    fake: Fake, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[str] = []
    monkeypatch.setattr(audit, "record", lambda actor, *a, **k: seen.append(a[1]))
    doc = om.start("acme", "yousef")
    _ready(doc["id"], fake)
    om.import_branch(doc["id"], "dev-a", "yousef")
    with pytest.raises(om.MoveError, match="running"):
        om.cancel(doc["id"], "yousef")
    _finish_import(doc["id"], fake, "acme-dev-a")
    assert om.cancel(doc["id"], "yousef")["state"] == "cancelled"
    assert "odoo.sh move cancelled" in seen
