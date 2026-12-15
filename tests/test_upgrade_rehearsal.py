"""Upgrade rehearsals (upgrades/rehearsal.py): the report (modules that fail or are missing, errors of the log,
timings, the database's size), the HTML to send to the client, and the API: one click starts a temporary instance
deleted after UPGRADE_REHEARSAL_KEEP_DAYS, production is never touched. Docker never runs."""

from __future__ import annotations

import shutil
import subprocess
import time
from collections.abc import Iterator
from typing import Any

import pytest

from sudoo import projects, upgrades
from sudoo.config import live
from sudoo.core import jobs
from sudoo.core.jobs import Job
from sudoo.core.state import STATE
from sudoo.instances import backups, store
from sudoo.limits import quotas
from sudoo.repos import github
from sudoo.storage import storage
from sudoo.upgrades import precheck, rehearsal

SOURCE = "rh-prod"

PRECHECK = {
    "target": "19.0",
    "modules": [
        {"name": "shop_sale", "version": "18.0.1.0.0", "target_version": "19.0.1.0.0", "status": "ready"},
        {"name": "shop_stock", "version": "18.0.2.0.0", "target_version": "18.0.2.0.0", "status": "not_ported"},
    ],
    "warnings": [],
    "blocking": [],
}


def test_the_report_names_failing_and_missing_modules() -> None:
    found = rehearsal.modules_report(
        installed_before={"base", "sale", "shop_sale", "shop_stock", "old_thing"},
        states_after={"base": "installed", "sale": "installed", "shop_sale": "to upgrade", "shop_stock": "installed",
                      "old_thing": "uninstallable"},  # fmt: skip
        precheck=PRECHECK,
    )
    by_name = {m["name"]: m["status"] for m in found["modules"]}
    assert by_name == {"shop_sale": "failed", "old_thing": "missing", "shop_stock": "not_ported"}
    assert found["counts"] == {"checked": 5, "ok": 2, "failed": 1, "missing": 1, "not_ported": 1}


def test_a_module_gone_from_the_new_database_is_missing() -> None:
    found = rehearsal.modules_report({"base", "gone"}, {"base": "installed"}, {"modules": []})
    assert found["modules"] == [{"name": "gone", "status": "missing"}]


def test_timings_come_from_the_steps() -> None:
    steps = [{"title": "Backing up", "started": 100.0}, {"title": "Upgrading", "started": 160.0},
             {"title": "Starting", "started": 400.0}]  # fmt: skip
    assert rehearsal.timings(steps, finished=430.0) == [
        {"step": "Backing up", "seconds": 60}, {"step": "Upgrading", "seconds": 240}, {"step": "Starting", "seconds": 30},
    ]  # fmt: skip
    assert rehearsal.timings([], finished=1.0) == []


def test_errors_of_the_log_are_kept_cleaned() -> None:
    log = (
        "2026-12-01 10:00:00,000 7 INFO db odoo.modules.loading: loading 40 modules\n"
        "2026-12-01 10:00:01,000 7 ERROR db odoo.modules.loading: shop_sale: KeyError at /opt/odoo/x.py\n"
        "2026-12-01 10:00:02,000 7 WARNING db odoo.models: a warning\n"
    )
    found = rehearsal.log_errors(log)
    assert found["errors"] == 1 and found["warnings"] == 1
    assert found["lines"] == ["ERROR odoo.modules.loading: shop_sale: KeyError at <server path>"]


def _report(**more: Any) -> dict[str, Any]:
    base = rehearsal.build_report(
        source=SOURCE, target="19.0", from_version="18.0", method="openupgrade", status="success", error=None,
        steps=[{"title": "Upgrading", "started": 0.0}], finished=90.0, log="",
        size_before=1_000_000, size_after=1_250_000,
        modules=rehearsal.modules_report({"base", "shop_sale"}, {"base": "installed", "shop_sale": "to upgrade"},
                                         PRECHECK),
        tests={"status": "success", "result": "12 tests passed.", "tests": 12, "failed": 0, "errors": 0},
        started=0.0,
    )  # fmt: skip
    return base | more


def test_the_report_has_the_size_change_and_a_verdict() -> None:
    report = _report()
    assert report["database"] == {"size_before": 1_000_000, "size_after": 1_250_000, "change_percent": 25.0}
    assert report["verdict"] == "problems"  # a module failed
    assert report["duration_seconds"] == 90
    assert report["screenshots"] == []  # the panel takes none (no browser on the server)
    clean = rehearsal.build_report(
        source=SOURCE, target="19.0", from_version="18.0", method="openupgrade", status="success", error=None,
        steps=[], finished=1.0, log="", size_before=None, size_after=None,
        modules=rehearsal.modules_report({"base"}, {"base": "installed"}, {"modules": []}), tests=None, started=0.0,
    )  # fmt: skip
    assert clean["verdict"] == "ready" and clean["database"]["change_percent"] is None
    failed = _report(status="failed", error="OpenUpgrade stopped")
    assert rehearsal.verdict(failed) == "failed"


def test_the_html_report_is_self_contained_and_escaped() -> None:
    report = _report(source="<script>x</script>")
    html = rehearsal.render_html(report, panel_name="Acme Panel")
    assert html.startswith("<!doctype html>")
    assert "&lt;script&gt;" in html and "<script>" not in html
    assert "shop_sale" in html and "Odoo 18.0" in html and "Odoo 19.0" in html
    assert "+25.0%" in html
    assert "Nothing in production was changed" in html
    assert "http://" not in html and "https://" not in html  # nothing loaded from elsewhere


# ---------------------------------------------------------------- the API


def _instance(name: str, **env: Any) -> None:
    folder = store.folder(name)
    (folder / "addons").mkdir(parents=True, exist_ok=True)
    (folder / "config").mkdir(exist_ok=True)
    (folder / "docker-compose.yml").write_text("services: {}\n")
    subprocess.run(["git", "init", "-q", str(folder / "addons")], check=True)
    subprocess.run(["git", "-C", str(folder / "addons"), "config", "remote.origin.url",
                    "https://github.com/Acme/Rh"], check=True)  # fmt: skip
    store.write_env(name, {
        "ODOO_VERSION": "18.0", "EDITION": "community", "DB_NAME": "rh_prod", "DB_PASSWORD": "db-pass-123",
        "GATEWAY_PORT": 39880, "ODOO_PORT": 39881, "GIT_BRANCH": "main", "AUTO_UPDATE": "false",
        "AUTO_UPGRADE": "true", "AUTO_PAUSE": "false", "DELETE_AFTER_DAYS": "0", "CREATED_AT": int(time.time() - 3600),
        "STAGE": "production", **env,
    })  # fmt: skip


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[tuple[str, str, Any, tuple[Any, ...]]]]:
    calls: list[tuple[str, str, Any, tuple[Any, ...]]] = []

    def fake_start(instance: str, action: str, kind: str, fn: Any, *args: Any, user: str = "system",
                   **_: Any) -> Job:  # fmt: skip
        calls.append((instance, kind, fn, args))
        return Job(instance, action, kind, user)

    monkeypatch.setattr(jobs, "start", fake_start)
    monkeypatch.setattr(quotas, "claim", lambda user: None)
    monkeypatch.setattr(github, "heads", lambda address: ({"main": "a" * 40, "19.0": "b" * 40}, "main", None))
    monkeypatch.setattr(precheck, "_branch_modules", lambda address, branch: ({}, None))
    monkeypatch.setattr(precheck, "modules_of", lambda addons: {})
    monkeypatch.setattr(precheck, "succeeds", lambda cmd, timeout=30: True)
    monkeypatch.setattr(backups, "installed_modules", lambda name, db: {"base"})
    yield calls
    shutil.rmtree(store.folder(SOURCE), ignore_errors=True)
    STATE.remove(SOURCE)
    for key in list(storage().all(rehearsal.COLLECTION)):
        storage().delete(rehearsal.COLLECTION, key)
    for key in list(storage().all(upgrades.COLLECTION)):
        upgrades.forget(key)
    for key in list(storage().all(projects.COLLECTION)):
        projects.remove(key)
    live.change(dict.fromkeys(live.overrides()))


def test_one_click_starts_a_temporary_instance_kept_n_days(admin: Any, started: list[Any]) -> None:
    project = projects.create(repository="Acme/Rh", odoo_version="18.0", edition="community", origin="linked",
                              user="t")  # fmt: skip
    _instance(SOURCE, PROJECT=project["id"])
    live.change({"upgrade_rehearsal_keep_days": 2})
    client, headers = admin
    answer = client.post(f"/api/v1/instances/{SOURCE}/upgrade/rehearsals", json={"target": "19.0"}, headers=headers)
    assert answer.status_code == 202, answer.get_json()
    name, kind, fn, args = started[-1]
    plan = args[0]
    store.release_ports(plan["ports"])
    assert fn is rehearsal.run and kind == "create"
    assert plan["stage"] == "staging" and plan["delete_after_days"] == 2 and plan["version"] == "19.0"
    assert plan["upgrade"]["source"] == SOURCE and plan["upgrade"]["rehearsal"]
    assert "rehearsal" in name
    listed = client.get(f"/api/v1/instances/{SOURCE}/upgrade/rehearsals").get_json()["data"]
    assert listed[0]["state"] == "running" and listed[0]["instance"] == name and listed[0]["target"] == "19.0"
    # production's own upgrade is not touched: no test, no state
    assert (upgrades.get(SOURCE) or {}).get("state") in (None, "checked")


def test_the_report_downloads_as_html(admin: Any, started: list[Any]) -> None:
    _instance(SOURCE)
    found = rehearsal.remember_start(SOURCE, "19.0", "openupgrade", f"{SOURCE}-rehearsal-19", "admin1", "job1")
    rehearsal.finish(found["id"], _report())
    client, _ = admin
    answer = client.get(f"/api/v1/instances/{SOURCE}/upgrade/rehearsals/{found['id']}/report")
    assert answer.status_code == 200
    assert answer.mimetype == "text/html" and "attachment" in answer.headers["Content-Disposition"]
    assert b"shop_sale" in answer.data
    as_json = client.get(f"/api/v1/instances/{SOURCE}/upgrade/rehearsals/{found['id']}").get_json()["data"]
    assert as_json["state"] == "done" and as_json["report"]["verdict"] == "problems"
    assert client.get(f"/api/v1/instances/{SOURCE}/upgrade/rehearsals/nope/report").status_code == 404


def test_only_those_who_upgrade_rehearse(app: Any, started: list[Any]) -> None:
    from conftest import sign_in
    from sudoo import accounts

    _instance(SOURCE)
    if accounts.get("rhmaint") is None:
        accounts.create("rhmaint", "maintainer", "garnet-willow-cipher-72")
    client, headers = sign_in(app, "rhmaint", "garnet-willow-cipher-72")
    answer = client.post(f"/api/v1/instances/{SOURCE}/upgrade/rehearsals", json={}, headers=headers)
    assert answer.status_code == 403 and started == []


def test_old_rehearsals_beyond_the_setting_are_forgotten(started: list[Any]) -> None:
    live.change({"upgrade_rehearsals_kept": 2})
    for i in range(3):
        rehearsal.remember_start(SOURCE, "19.0", "openupgrade", f"x{i}", "admin1", f"job{i}")
    assert [r["instance"] for r in rehearsal.listed(SOURCE)] == ["x2", "x1"]


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({}, "ready"),
        ({"modules": {"counts": {"missing": 1}}}, "problems"),
        ({"modules": {"counts": {"not_ported": 2}}}, "problems"),
        ({"tests": {"status": "failed"}}, "problems"),
        ({"tests": {"status": "error"}}, "problems"),
        ({"tests": {"status": "warning"}}, "ready"),
        ({"log": {"errors": 3}}, "problems"),
        ({"status": "failed"}, "failed"),
    ],
)
def test_the_verdict(changes: dict[str, Any], expected: str) -> None:
    base = {"status": "success", "modules": {"counts": {"failed": 0, "missing": 0, "not_ported": 0}},
            "tests": {"status": "success"}, "log": {"errors": 0}}  # fmt: skip
    assert rehearsal.verdict({**base, **changes}) == expected


def test_the_report_keeps_what_it_was_given() -> None:
    report = _report()
    assert (report["source"], report["target"], report["from_version"], report["method"]) == (
        SOURCE, "19.0", "18.0", "openupgrade")  # fmt: skip
    assert report["status"] == "success" and report["error"] is None
    assert report["started_at"] == 0.0 and report["finished_at"] == 90.0
    assert report["timings"] == [{"step": "Upgrading", "seconds": 90}]
    assert report["log"] == {"errors": 0, "warnings": 0, "lines": []}
    assert report["tests"]["tests"] == 12
    one = rehearsal.build_report(
        source=SOURCE, target="19.0", from_version="18.0", method="openupgrade", status="success", error=None,
        steps=[], finished=1.0, log="", size_before=3, size_after=None, modules={}, tests=None, started=0.0,
    )  # fmt: skip
    assert one["database"]["change_percent"] is None and one["tests"] is None
    assert rehearsal.build_report(
        source=SOURCE, target="19.0", from_version="18.0", method="openupgrade", status="success", error=None,
        steps=[], finished=1.0, log="", size_before=3000, size_after=3001, modules={}, tests=None, started=0.0,
    )["database"]["change_percent"] == 0.0  # fmt: skip


def test_many_errors_are_counted_and_fifty_lines_kept() -> None:
    line = "2026-12-01 10:00:01,000 7 ERROR db odoo.sql_db: bad query\n"
    warn = "2026-12-01 10:00:01,000 7 WARNING db odoo.x: careful\n"
    found = rehearsal.log_errors(warn * 3 + line * 60)
    assert found["errors"] == 60 and found["warnings"] == 3 and len(found["lines"]) == 50


def test_a_rehearsal_is_recorded_as_running(started: list[Any]) -> None:
    doc = rehearsal.remember_start(SOURCE, "19.0", "enterprise", "x1", "ada", "job9")
    kept = rehearsal.get(doc["id"])
    assert kept is not None
    assert {k: kept[k] for k in ("source", "target", "method", "instance", "by", "job", "state", "finished_at",
                                 "report")} == {  # fmt: skip
        "source": SOURCE, "target": "19.0", "method": "enterprise", "instance": "x1", "by": "ada", "job": "job9",
        "state": "running", "finished_at": None, "report": None,
    }
    # fmt: skip
    live.change({"upgrade_rehearsals_kept": 1})
    later = rehearsal.remember_start(SOURCE, "19.0", "enterprise", "x2", "ada", "job10")
    assert [r["id"] for r in rehearsal.listed(SOURCE)] == [later["id"]]
    assert later["started_at"] > kept["started_at"]
