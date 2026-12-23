"""Use this branch for production (projects/production_switch.py, GET/POST .../branches/<branch>/production-switch):
the production instance keeps its database, files and address and only takes another branch's code. A backup comes
first and its failure stops everything; production is in maintenance meanwhile (by default); a failure puts the old
code back, and the backup too when the database may have changed; only a success changes the production branch
record. Nothing runs for real: git, Docker, backups and Odoo are replaced by fakes."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from flask.testing import FlaskClient

from sudoo import projects
from sudoo.config import Settings, live, settings
from sudoo.core import jobs
from sudoo.core.jobs import Job, JobError
from sudoo.instances import backups, disk_use, operations, restore_preview, stages, store
from sudoo.projects import production_switch, promotion, staging
from sudoo.storage import storage

Client = tuple[FlaskClient, dict[str, str]]
OLD, NEW = "1" * 40, "2" * 40


class World:
    def __init__(self) -> None:
        self.env = {"GIT_BRANCH": "main", "PROJECT": "", "STAGE": "production", "ODOO_VERSION": "18.0"}
        self.commands: list[list[str]] = []
        self.events: list[str] = []
        self.head = OLD
        self.changed: list[str] = ["acme_sale"]
        self.fail_backup = False
        self.fail_stop = False
        self.revisions: list[str | None] = []
        self.fail_start_once = False
        self.maintenance_seen: list[bool] = []
        self.restored: list[dict[str, Any]] = []


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[World]:
    w = World()
    found = projects.create(repository="Acme/erp", odoo_version="18.0", edition="community", origin="linked", user="t")
    projects.record_branch(found["id"], "main", stage=stages.PRODUCTION)
    projects.record_branch(found["id"], "release", stage=stages.STAGING)
    w.env["PROJECT"] = found["id"]
    w.project_id = found["id"]  # type: ignore[attr-defined]

    class Engine:
        def stop(self, job: Any, name: str, service: str | None = None, **kw: Any) -> None:
            w.events.append(f"stop {service or 'all'}")
            if w.fail_stop:
                raise JobError("Docker does not answer")

    def create(
        job: Any, name: str, kind: str, comment: str = "", revision: str | None = None, undone: bool = False
    ) -> list[Path]:  # fmt: skip
        w.revisions.append(revision)
        if w.fail_backup:
            raise JobError("disk full")
        w.events.append(f"backup {kind}")
        return [tmp_path / f"{name}__prod__20261215-101500__{kind}.zip"]

    def start(job: Any, name: str, restart: bool = False, strict: bool = False) -> None:
        w.maintenance_seen.append(production_switch.in_maintenance(name))
        if w.fail_start_once:
            w.fail_start_once = False
            raise JobError("Odoo did not start")
        w.events.append("start")

    def run(cmd: list[str], timeout: float | None = None, input: str | None = None) -> None:
        w.commands.append(cmd)
        if "fetch" in cmd:
            w.events.append("fetch")
        if "checkout" in cmd and "-B" in cmd:
            w.head = NEW if "origin/release" in cmd else OLD

    w.run = run  # type: ignore[attr-defined]
    monkeypatch.setattr(store, "read_env", lambda name: dict(w.env))
    monkeypatch.setattr(store, "update_env", lambda name, **values: w.env.update(values))
    monkeypatch.setattr(store, "addons_dir", lambda name: tmp_path)
    monkeypatch.setattr(store, "exists", lambda name: True)
    monkeypatch.setattr(production_switch.engines, "of", lambda name: Engine())
    monkeypatch.setattr(backups, "create", create)
    monkeypatch.setattr(backups, "restore", lambda job, name, chosen, db=None: w.events.append("restore")
                        or w.restored.append(chosen))  # fmt: skip
    monkeypatch.setattr(production_switch, "snapshot", lambda addons: {".": w.head})
    monkeypatch.setattr(production_switch, "changed_modules", lambda addons, before, after: list(w.changed))
    monkeypatch.setattr(
        operations, "_upgrade", lambda job, name, modules: w.events.append("upgrade " + ",".join(modules))
    )
    monkeypatch.setattr(operations, "refresh_addons_path", lambda job, name: w.events.append("addons path"))
    monkeypatch.setattr(operations, "_start_odoo", start)
    monkeypatch.setattr(operations, "_reset_code", lambda job, addons, before: w.events.append("reset code"))
    monkeypatch.setattr(production_switch.submodule_guard, "check_folder", lambda addons: None)
    monkeypatch.setattr(production_switch.managed_names, "wake", lambda: None)
    monkeypatch.setattr(production_switch.exposure, "address", lambda name: "https://erp.example.com")
    yield w
    for key in list(storage().all(projects.COLLECTION)):
        projects.remove(key)
    live.change(dict.fromkeys(live.overrides()))
    production_switch.MAINTENANCE.clear()


def _job(w: World) -> Job:
    job = Job("prod-1", "Use release for production", "production-switch", "ada")
    job.run = w.run  # type: ignore[method-assign]
    return job


def _run(w: World, maintenance: bool = True) -> None:
    production_switch.run(_job(w), w.project_id, "prod-1", "release", "ada", maintenance)  # type: ignore[attr-defined]


def _stage(w: World, branch: str) -> str | None:
    found = projects.get(w.project_id) or {}  # type: ignore[attr-defined]
    return ((found.get("branches") or {}).get(branch) or {}).get("stage")


# --------------------------------------------------------------------------------------------- the defaults


def test_on_and_in_maintenance_by_default() -> None:
    assert Settings().branch_production_switch is True and Settings().branch_production_switch_maintenance is True


# --------------------------------------------------------------------------------------------- the job


def test_a_switch_stops_and_backs_up_first_then_takes_the_new_code(world: World) -> None:
    _run(world)
    assert world.events == ["fetch", "stop odoo", "backup before-update", "upgrade acme_sale", "start"]
    assert ["git", "-C", str(store.addons_dir("x")), "checkout", "-B", "release", "origin/release"] in world.commands
    assert world.env["GIT_BRANCH"] == "release"
    assert world.maintenance_seen == [True] and not production_switch.in_maintenance("prod-1")
    assert _stage(world, "release") == stages.PRODUCTION and _stage(world, "main") is None


@pytest.mark.parametrize("maintenance", [True, False])
def test_a_download_that_fails_changes_nothing(
    world: World, monkeypatch: pytest.MonkeyPatch, maintenance: bool
) -> None:
    def run(cmd: list[str], timeout: float | None = None, input: str | None = None) -> None:
        raise JobError("Could not resolve host")

    monkeypatch.setattr(world, "run", run)
    with pytest.raises(JobError, match="resolve host"):
        _run(world, maintenance=maintenance)
    assert world.events == [] and not production_switch.in_maintenance("prod-1")  # production serves all the time


def test_without_maintenance_the_backup_can_be_taken_while_production_serves(world: World) -> None:
    live.change({"update_stop_before_backup": False})
    _run(world, maintenance=False)
    assert world.events == ["fetch", "backup before-update", "upgrade acme_sale", "start"]
    assert world.maintenance_seen == [False]


def test_without_maintenance_odoo_stops_before_the_backup_of_an_upgrade(world: World) -> None:
    _run(world, maintenance=False)
    assert world.events == ["fetch", "stop odoo", "backup before-update", "upgrade acme_sale", "start"]
    assert world.revisions == [OLD]  # the commit the data belongs to
    world.events.clear()
    world.changed = []  # nothing to upgrade: production serves until the restart
    _run(world, maintenance=False)
    assert world.events == ["fetch", "backup before-update", "addons path", "start"]


@pytest.mark.parametrize("what", ["fail_stop", "fail_backup"])
def test_a_failure_before_a_late_backup_puts_the_code_back(world: World, what: str) -> None:
    setattr(world, what, True)
    with pytest.raises(JobError, match="put back on main"):
        _run(world, maintenance=False)
    assert world.env["GIT_BRANCH"] == "main" and world.events[-2:] == ["reset code", "start"]
    assert "restore" not in world.events and "upgrade acme_sale" not in world.events


def test_no_changed_module_runs_no_upgrade(world: World) -> None:
    world.changed = []
    _run(world)
    assert world.events == ["fetch", "stop odoo", "backup before-update", "addons path", "start"]


@pytest.mark.parametrize("what", ["fail_stop", "fail_backup"])
def test_a_failed_backup_changes_nothing(world: World, what: str) -> None:
    setattr(world, what, True)
    with pytest.raises(JobError) as failed:
        _run(world)
    assert "backup" in str(failed.value) and "nothing was changed" in str(failed.value).lower()
    assert (
        [cmd for cmd in world.commands if "fetch" not in cmd] == []
        and world.events[:2] == ["fetch", "stop odoo"]
        and world.events[-1] == "start"
    )  # it serves again
    assert world.env["GIT_BRANCH"] == "main"
    assert _stage(world, "release") == stages.STAGING and not production_switch.in_maintenance("prod-1")


@pytest.fixture
def room(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(disk_use, "usage", lambda name: {"total_bytes": 1})
    monkeypatch.setattr(restore_preview, "free_disk", lambda: 100)


def test_an_upgrade_that_fails_needs_no_second_backup(
    world: World, room: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(job: Any, name: str, modules: list[str]) -> None:
        raise JobError("the upgrade failed")

    monkeypatch.setattr(operations, "_upgrade", fail)
    with pytest.raises(JobError) as failed:
        _run(world)
    assert "backup manual" not in world.events and "Records" not in str(failed.value)


def test_a_failure_after_the_upgrade_restores_the_backup(world: World, room: None) -> None:
    world.fail_start_once = True
    with pytest.raises(JobError) as failed:
        _run(world)
    assert world.events == [
        "fetch", "stop odoo", "backup before-update", "upgrade acme_sale",
        "stop odoo", "backup manual", "reset code", "restore", "start",
    ]  # fmt: skip
    kept = "prod-1__prod__20261215-101500__manual.zip"
    assert f"Records written after the switch are in the backup {kept}. They do not come" in str(failed.value)
    assert ["git", "-C", str(store.addons_dir("x")), "checkout", "-B", "main", OLD] in world.commands
    assert [
        "git",
        "-C",
        str(store.addons_dir("x")),
        "branch",
        "--set-upstream-to=origin/main",
        "main",
    ] in world.commands
    assert world.restored == [{"file": "prod-1__prod__20261215-101500__before-update.zip", "db": "prod"}]
    assert world.env["GIT_BRANCH"] == "main" and "put back" in str(failed.value)
    assert _stage(world, "release") == stages.STAGING and _stage(world, "main") == stages.PRODUCTION
    assert not production_switch.in_maintenance("prod-1")


def test_a_failure_before_any_upgrade_keeps_the_database(world: World) -> None:
    world.changed = []
    world.fail_start_once = True
    with pytest.raises(JobError):
        _run(world)
    assert "restore" not in world.events and world.env["GIT_BRANCH"] == "main"


def test_the_reminder_names_the_github_default_branch(world: World) -> None:
    job = _job(world)
    production_switch.run(job, world.project_id, "prod-1", "release", "ada", True)  # type: ignore[attr-defined]
    notes = " ".join(str(n["text"]) for n in job.notes)
    steps = production_switch.default_branch_steps({"repository": "Acme/erp"}, "release")
    assert steps["url"] == "https://github.com/Acme/erp/settings" and "release" in " ".join(steps["steps"])
    assert "default branch" in notes and "release" in notes


# --------------------------------------------------------------------------------------------- what is offered


def _offer(w: World, branch: str = "release", **kw: Any) -> dict[str, Any]:
    project = projects.get(w.project_id)  # type: ignore[attr-defined]
    assert project is not None
    return production_switch.offer(project, branch, None, **kw)


def test_the_offer_explains_both_options(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(staging, "production_instance", lambda project: "prod-1")
    monkeypatch.setattr(promotion, "check", lambda *a, **k: {"items": [], "blocked": [], "blocking": False})
    found = _offer(world)
    assert found["available"] is True and found["production"]["instance"] == "prod-1"
    assert found["production"]["branch"] == "main" and found["maintenance"] is True
    assert "restoring the backup" in found["warning"]


def test_the_offer_is_refused_where_it_cannot_run(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(promotion, "check", lambda *a, **k: {"items": [], "blocked": [], "blocking": False})
    monkeypatch.setattr(staging, "production_instance", lambda project: None)
    assert _offer(world)["available"] is False and _offer(world)["reason"] == "no_production"
    monkeypatch.setattr(staging, "production_instance", lambda project: "prod-1")
    assert _offer(world, "main")["reason"] == "production_already"
    monkeypatch.setattr(jobs, "busy", lambda name: True)
    assert _offer(world)["reason"] == "busy"
    monkeypatch.setattr(settings, "branch_production_switch", False)
    assert _offer(world)["reason"] == "off"


# --------------------------------------------------------------------------------------------- the routes


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, ...]]:
    found: list[tuple[Any, ...]] = []

    def start(instance: str, action: str, kind: str, fn: Any, *args: Any, **kw: Any) -> Any:
        found.append((instance, kind, args))
        return Job(instance, action, kind, "ada")

    monkeypatch.setattr(jobs, "start", start)
    monkeypatch.setattr(staging, "production_instance", lambda project: "prod-1")
    monkeypatch.setattr(promotion, "check", lambda *a, **k: {"items": [], "blocked": [], "blocking": False})
    # the branch exists on GitHub and its modules are of production's Odoo version (nothing is asked of GitHub)
    monkeypatch.setattr(production_switch.preflight, "check", lambda address, branch, home=None: [])
    monkeypatch.setattr(production_switch, "foreign_modules", lambda address, branch, series: [])
    return found


def test_the_route_asks_for_the_typed_name_and_confirm_its_you(
    world: World, started: list[tuple[Any, ...]], admin: Client
) -> None:
    client, headers = admin
    url = f"/api/v1/projects/{world.project_id}/branches/release/production-switch"  # type: ignore[attr-defined]
    assert client.get(url).get_json()["data"]["available"] is True
    name = (projects.get(world.project_id) or {})["name"]  # type: ignore[attr-defined]
    untyped = client.post(url, json={"confirm_production": True}, headers=headers)
    assert untyped.status_code == 400 and "name" in untyped.get_json()["detail"]
    unconfirmed = client.post(url, json={"confirm": name}, headers=headers)
    assert unconfirmed.status_code == 400 and "confirm_production" in unconfirmed.get_json()["detail"]
    assert client.delete("/api/v1/session/confirm", headers=headers).status_code in (204, 404)
    not_you = client.post(url, json={"confirm": name, "confirm_production": True}, headers=headers)
    assert not_you.status_code == 403 and not_you.get_json()["code"] == "confirm_required" and started == []


def test_the_route_starts_the_job(
    world: World, started: list[tuple[Any, ...]], admin: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo.web import credential_gate

    monkeypatch.setattr(credential_gate, "confirmed", lambda *a, **k: {})
    client, headers = admin
    url = f"/api/v1/projects/{world.project_id}/branches/release/production-switch"  # type: ignore[attr-defined]
    name = (projects.get(world.project_id) or {})["name"]  # type: ignore[attr-defined]
    answer = client.post(url, json={"confirm": name, "confirm_production": True}, headers=headers)
    assert answer.status_code == 202
    assert started == [("prod-1", "production-switch", (world.project_id, "prod-1", "release", "admin1", True))]  # type: ignore[attr-defined]


def test_red_items_block_unless_promoted_anyway(
    world: World, started: list[tuple[Any, ...]], admin: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo.web import credential_gate

    monkeypatch.setattr(credential_gate, "confirmed", lambda *a, **k: {})
    red = {
        "items": [{"key": "odoo", "status": "blocked", "text": "Other Odoo."}],
        "blocked": ["odoo"],
        "blocking": True,
    }
    monkeypatch.setattr(promotion, "check", lambda *a, **k: red)
    client, headers = admin
    url = f"/api/v1/projects/{world.project_id}/branches/release/production-switch"  # type: ignore[attr-defined]
    name = (projects.get(world.project_id) or {})["name"]  # type: ignore[attr-defined]
    body = {"confirm": name, "confirm_production": True}
    assert client.post(url, json=body, headers=headers).status_code == 409 and started == []
    assert client.post(url, json={**body, "promote_anyway": True}, headers=headers).status_code == 202
    from sudoo.core import audit

    overridden = [e for e in audit.latest(20) if e["event"] == "promotion checklist overridden"]
    assert overridden and "Other Odoo." in overridden[0]["detail"]  # the override is audit-logged


def test_the_route_switched_off(world: World, started: list[tuple[Any, ...]], admin: Client,
                                monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr(settings, "branch_production_switch", False)
    client, headers = admin
    url = f"/api/v1/projects/{world.project_id}/branches/release/production-switch"  # type: ignore[attr-defined]
    name = (projects.get(world.project_id) or {})["name"]  # type: ignore[attr-defined]
    answer = client.post(url, json={"confirm": name, "confirm_production": True}, headers=headers)
    assert answer.status_code == 409 and started == []


def test_the_gateway_shows_the_maintenance_page_meanwhile() -> None:
    import asyncio

    from sudoo.instances import gateway

    production_switch.MAINTENANCE.add("prod-9")
    try:
        found = asyncio.run(gateway.PanelHost().situation("prod-9"))
    finally:
        production_switch.MAINTENANCE.discard("prod-9")
    assert found.page == "maintenance"


# --------------------------------------------------------------------------------------------- checked first (ED-4)


def _post_switch(world: World, admin: Client, monkeypatch: pytest.MonkeyPatch, branch: str = "release") -> Any:
    from sudoo.web import credential_gate

    monkeypatch.setattr(credential_gate, "confirmed", lambda *a, **k: {})
    client, headers = admin
    url = f"/api/v1/projects/{world.project_id}/branches/{branch}/production-switch"  # type: ignore[attr-defined]
    name = (projects.get(world.project_id) or {})["name"]  # type: ignore[attr-defined]
    return client.post(url, json={"confirm": name, "confirm_production": True}, headers=headers)


def test_a_branch_missing_on_github_is_refused_before_any_backup_or_maintenance(
    world: World, started: list[tuple[Any, ...]], admin: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo.repos import preflight

    asked: list[tuple[str, str]] = []

    def missing(address: str, branch: str, home: str | None = None) -> list[dict[str, str]]:
        asked.append((address, branch))
        return [preflight.problem("branch", f"The branch {branch} does not exist on GitHub any more.")]

    monkeypatch.setattr(production_switch.preflight, "check", missing)
    answer = _post_switch(world, admin, monkeypatch)
    assert answer.status_code == 422, answer.get_json()
    assert "does not exist on GitHub" in answer.get_json()["detail"]
    assert started == [] and world.events == [] and not production_switch.in_maintenance("prod-1")
    assert asked == [("https://github.com/Acme/erp", "release")]


def test_a_branch_of_another_odoo_version_is_refused_before_anything(
    world: World, started: list[tuple[Any, ...]], admin: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[str] = []
    monkeypatch.setattr(production_switch, "foreign_modules",
                        lambda address, branch, series: seen.append(series) or ["acme_sale"])  # fmt: skip
    answer = _post_switch(world, admin, monkeypatch)
    assert answer.status_code == 422 and "acme_sale" in answer.get_json()["detail"], answer.get_json()
    assert seen == ["18.0"] and started == [] and world.events == []


def test_foreign_modules_are_those_written_for_another_odoo_series(monkeypatch: pytest.MonkeyPatch) -> None:
    found = {
        "acme_sale": {"path": "acme_sale", "version": "17.0.1.0.0", "name": "Sale"},
        "acme_ok": {"path": "acme_ok", "version": "18.0.2.0.0", "name": "OK"},
        "acme_short": {"path": "acme_short", "version": "1.0", "name": "Short"},
    }
    monkeypatch.setattr(production_switch.mirror, "refresh", lambda address: Path("/nowhere"))
    monkeypatch.setattr(production_switch.repository_modules, "branch_commit", lambda path, branch: OLD)
    monkeypatch.setattr(production_switch.mirror, "manifests", lambda path, sha: found)
    assert production_switch.foreign_modules("https://github.com/Acme/erp", "release", "18.0") == ["acme_sale"]
