"""The project health score (projects/health.py): each signal's points from its facts, the weighted score with only
what was measured, the colour, the three things to fix first, the history kept, and the API."""

from __future__ import annotations

import time
from collections.abc import Iterator
from typing import Any

import pytest

from sudoo import frameworks, projects
from sudoo.config import live
from sudoo.instances import store
from sudoo.projects import health
from sudoo.storage import storage

HEALTHY: dict[str, Any] = {
    "backup_age_hours": 3.0,
    "restore_age_days": 2.0,
    "build_status": "success",
    "error_percent": 0.0,
    "response_ms": 200.0,
    "disk_level": "ok",
    "growth_percent": 1.0,
    "certificate_days": 60.0,
    "odoo_major": 19,
    "latest_major": 20,
    "update_failed": False,
    "newer_odoo": False,
    "failed_crons": 0,
}


def _signals(**facts: Any) -> dict[str, dict[str, Any]]:
    return {s["key"]: s for s in health.signals({**HEALTHY, **facts})}


@pytest.fixture(autouse=True)
def _defaults() -> Iterator[None]:
    yield
    live.change(dict.fromkeys(live.overrides()))


def test_a_healthy_instance_scores_full_points_everywhere() -> None:
    found = health.signals(HEALTHY)
    assert [s["key"] for s in found] == list(health.SIGNALS)
    assert all(s["score"] == 100 for s in found)
    assert health.score(found) == 100


def test_backup_age_loses_points_after_the_set_hours() -> None:
    assert _signals(backup_age_hours=26)["backups"]["score"] == 100
    assert _signals(backup_age_hours=26 * 2.5)["backups"]["score"] == 50  # half-way to four times the hours
    assert _signals(backup_age_hours=26 * 4)["backups"]["score"] == 0
    assert _signals(backup_age_hours=1000)["backups"]["score"] == 0
    assert _signals(backup_age_hours=None)["backups"]["score"] == 0  # never backed up
    live.change({"health_backup_hours": 10})
    assert _signals(backup_age_hours=25)["backups"]["score"] == 50


def test_a_restore_never_proven_scores_nothing() -> None:
    assert _signals(restore_age_days=None)["restore_test"]["score"] == 0
    assert _signals(restore_age_days=30)["restore_test"]["score"] == 100
    assert _signals(restore_age_days=60)["restore_test"]["score"] == 50
    assert _signals(restore_age_days=90)["restore_test"]["score"] == 0


def test_code_checks_follow_the_latest_build() -> None:
    assert _signals(build_status="warning")["code_checks"]["score"] == 60
    assert _signals(build_status="failed")["code_checks"]["score"] == 0
    assert _signals(build_status=None)["code_checks"]["score"] is None  # not measured


def test_errors_and_response_time() -> None:
    assert _signals(error_percent=2.5)["errors"]["score"] == 50
    assert _signals(error_percent=5)["errors"]["score"] == 0
    assert _signals(error_percent=None)["errors"]["score"] is None
    assert _signals(response_ms=800)["response_time"]["score"] == 100
    assert _signals(response_ms=2000)["response_time"]["score"] == 50
    assert _signals(response_ms=3200)["response_time"]["score"] == 0
    assert _signals(response_ms=None)["response_time"]["score"] is None


def test_disk_counts_the_quota_and_the_growth() -> None:
    assert _signals(disk_level="over")["growth"]["score"] == 0
    assert _signals(disk_level="warning")["growth"]["score"] == 50
    assert _signals(growth_percent=30)["growth"]["score"] == 50
    assert _signals(growth_percent=50)["growth"]["score"] == 0
    assert _signals(disk_level="warning", growth_percent=50)["growth"]["score"] == 0  # the worse of the two
    assert _signals(disk_level="none", growth_percent=None)["growth"]["score"] is None


def test_certificate_odoo_version_updates_and_scheduled_actions() -> None:
    assert _signals(certificate_days=21)["certificate"]["score"] == 100
    assert _signals(certificate_days=10.5)["certificate"]["score"] == 50
    assert _signals(certificate_days=-1)["certificate"]["score"] == 0
    assert _signals(certificate_days=None)["certificate"]["score"] is None
    assert _signals(odoo_major=20)["odoo_version"]["score"] == 100
    assert _signals(odoo_major=18)["odoo_version"]["score"] == 60  # the oldest still supported
    assert _signals(odoo_major=17)["odoo_version"]["score"] == 0
    assert _signals(newer_odoo=True)["updates"]["score"] == 70
    assert _signals(update_failed=True)["updates"]["score"] == 0
    assert _signals(failed_crons=2)["scheduled_actions"]["score"] == 50
    assert _signals(failed_crons=9)["scheduled_actions"]["score"] == 0
    assert _signals(failed_crons=None)["scheduled_actions"]["score"] is None


def test_the_score_is_weighted_over_what_was_measured() -> None:
    found = health.signals({**HEALTHY, "backup_age_hours": None, "error_percent": None})
    # backups 0 (weight 20), errors not measured; everything else 100
    total = sum(health.weight(k) for k in health.SIGNALS if k != "errors")
    assert health.score(found) == round(100 * (total - health.weight("backups")) / total)
    live.change({"health_weight_backups": 0})
    assert health.score(found) == 100  # a weight of 0 leaves the signal out
    assert health.score([{"key": "errors", "score": None}]) is None  # nothing measured: no score


def test_the_colour_follows_the_thresholds() -> None:
    assert health.colour(None) == "grey"
    assert health.colour(80) == "green"
    assert health.colour(79) == "amber"
    assert health.colour(50) == "amber"
    assert health.colour(49) == "red"
    live.change({"health_green": 90, "health_amber": 70})
    assert health.colour(85) == "amber" and health.colour(69) == "red"


def test_the_three_things_to_fix_first_lose_the_most_points() -> None:
    branches = [
        {"branch": "main", "instance": "a", "signals": health.signals(
            {**HEALTHY, "backup_age_hours": None, "failed_crons": 1, "newer_odoo": True})},
        {"branch": "eu", "instance": "b", "signals": health.signals({**HEALTHY, "error_percent": 4})},
    ]  # fmt: skip
    fixes = health.top_fixes(branches)
    assert [(f["branch"], f["key"]) for f in fixes] == [("main", "backups"), ("eu", "errors"), ("main", "updates")]
    assert fixes[0]["action"] == "backups" and fixes[0]["instance"] == "a"
    assert health.top_fixes([{"branch": "x", "instance": "c", "signals": health.signals(HEALTHY)}]) == []


# ---------------------------------------------------------------- history and the API


@pytest.fixture
def project(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, Any]]:
    folder = store.folder("health-prod")
    folder.mkdir(parents=True, exist_ok=True)
    found = projects.create(repository="Acme/health", odoo_version="19.0", edition="community", origin="linked",
                            user="t")  # fmt: skip
    (folder / ".env").write_text(f"PROJECT={found['id']}\nODOO_VERSION=19.0\nGIT_BRANCH=main\nSTAGE=production\n")
    monkeypatch.setattr(health, "production_instances", lambda project_id: [("health-prod", "main")])
    monkeypatch.setattr(health, "facts", lambda name, now=None: {**HEALTHY, "backup_age_hours": None})
    yield found
    storage().delete(health.COLLECTION, found["id"])
    for key in list(storage().all(projects.COLLECTION)):
        projects.remove(key)
    import shutil

    shutil.rmtree(folder, ignore_errors=True)


def test_history_keeps_one_point_per_interval_and_drops_old_ones(project: dict[str, Any]) -> None:
    health.record(project, now=1_000_000.0)
    health.record(project, now=1_000_000.0 + 60)  # within HEALTH_RECORD_MINUTES: not again
    assert len(health.history(project["id"])) == 1
    health.record(project, now=1_000_000.0 + 3600)
    assert len(health.history(project["id"])) == 2
    live.change({"health_history_days": 1})
    health.record(project, now=1_000_000.0 + 2 * 86400)
    points = health.history(project["id"])
    assert [p["at"] for p in points] == [1_000_000.0 + 2 * 86400]
    assert health.latest(project["id"])["score"] == points[-1]["score"]


def test_the_api_shows_the_score_branches_fixes_and_history(admin: Any, project: dict[str, Any]) -> None:
    client, _ = admin
    answer = client.get(f"/api/v1/projects/{project['id']}/health")
    assert answer.status_code == 200, answer.get_json()
    data = answer.get_json()["data"]
    assert data["colour"] in ("green", "amber") and isinstance(data["score"], int)
    (branch,) = data["branches"]
    assert branch["branch"] == "main" and branch["instance"] == "health-prod"
    assert data["fixes"][0]["key"] == "backups"
    assert len(data["history"]) == 1 and data["history"][0]["score"] == data["score"]
    assert set(data["weights"]) == set(health.SIGNALS)
    listed = client.get("/api/v1/projects").get_json()["data"]
    mine = next(p for p in listed if p["id"] == project["id"])
    assert mine["health"] == {"score": data["score"], "colour": data["colour"]}


def test_a_project_without_production_has_no_score(admin: Any, project: dict[str, Any],
                                                    monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr(health, "production_instances", lambda project_id: [])
    data = admin[0].get(f"/api/v1/projects/{project['id']}/health").get_json()["data"]
    assert data["score"] is None and data["colour"] == "grey" and data["branches"] == [] and data["fixes"] == []


def test_the_setting_hides_the_score(admin: Any, project: dict[str, Any]) -> None:
    live.change({"health_score": False})
    assert admin[0].get(f"/api/v1/projects/{project['id']}/health").status_code == 404
    listed = admin[0].get("/api/v1/projects").get_json()["data"]
    assert next(p for p in listed if p["id"] == project["id"])["health"] is None


def test_facts_of_a_new_instance_measure_only_what_there_is(project: dict[str, Any],
                                                            monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    from sudoo.core.state import STATE

    monkeypatch.undo()  # the real facts
    (store.folder("health-stage")).mkdir(parents=True, exist_ok=True)
    (store.folder("health-stage") / ".env").write_text(f"PROJECT={project['id']}\nODOO_VERSION=19.0\n")
    (store.folder("health-stage") / "docker-compose.yml").write_text("services: {}\n")
    STATE.update("health-stage", rebuilt_from="health-prod", rebuilt_at=1_000_000.0 - 2 * 86400)
    try:
        found = health.facts("health-prod", now=1_000_000.0)
    finally:
        STATE.remove("health-stage")
        import shutil

        shutil.rmtree(store.folder("health-stage"), ignore_errors=True)
    assert found["backup_age_hours"] is None and found["restore_age_days"] == 2.0
    assert found["error_percent"] is None and found["response_ms"] is None and found["certificate_days"] is None
    assert found["odoo_major"] == 19 and found["latest_major"] == 20
    assert found["update_failed"] is False and found["failed_crons"] is None


def test_growth_is_read_from_the_history_over_a_week(project: dict[str, Any]) -> None:
    now = 2_000_000.0
    storage().put(health.COLLECTION, project["id"], {"project": project["id"], "points": [
        {"at": now - 7 * 86400, "score": 90, "branches": {}, "disk": {"health-prod": 1000}},
        {"at": now - 3600, "score": 90, "branches": {}, "disk": {"health-prod": 1190}},
    ]})  # fmt: skip
    assert health._growth(project["id"], "health-prod", 1200, now) == 20.0
    assert health._growth(project["id"], "health-prod", None, now) is None
    assert health._growth(project["id"], "other", 1200, now) is None  # no history of that instance
    storage().put(health.COLLECTION, project["id"], {"project": project["id"], "points": [
        {"at": now - 2 * 86400, "score": 90, "branches": {}, "disk": {"health-prod": 1000}}]})  # fmt: skip
    assert health._growth(project["id"], "health-prod", 1100, now) == 35.0  # 10 % in two days, as a week
    storage().put(health.COLLECTION, project["id"], {"project": project["id"], "points": [
        {"at": now - 3600, "score": 90, "branches": {}, "disk": {"health-prod": 1000}}]})  # fmt: skip
    assert health._growth(project["id"], "health-prod", 1100, now) is None  # less than a day of history


def test_the_list_scores_only_the_production_branches_the_caller_sees(
    app: Any, admin: Any, project: dict[str, Any], passwords: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from conftest import sign_in
    from sudoo.projects import access

    pid = str(project["id"])
    monkeypatch.setattr(health, "production_instances",
                        lambda project_id: [("health-prod", "main"), ("health-eu", "eu")])  # fmt: skip
    monkeypatch.setattr(health, "facts", lambda name, now=None: {**HEALTHY, "build_status": "failed",
                                                                  "update_failed": True} if name == "health-prod"
                        else dict(HEALTHY))  # fmt: skip
    found = health.record(project)
    scores = {b["branch"]: b["score"] for b in found["branches"]}
    assert scores["main"] < scores["eu"] and found["score"] == scores["main"]
    restricted = {"branches": {"main": {"restricted": True, "grants": [{"type": "user", "id": "admin1",
                                                                         "level": "admin"}]}}}  # fmt: skip
    projects.change(pid, lambda p: {**p, "access": restricted})
    access.forget_restrictions()
    try:
        client, _ = sign_in(app, "sync1", passwords["operator"])
        mine = next(p for p in client.get("/api/v1/projects").get_json()["data"] if p["id"] == pid)
        assert mine["health"] == {"score": scores["eu"], "colour": health.colour(scores["eu"])}
        everything = next(p for p in admin[0].get("/api/v1/projects").get_json()["data"] if p["id"] == pid)
        assert everything["health"] == {"score": scores["main"], "colour": health.colour(scores["main"])}
    finally:
        projects.change(pid, lambda p: {**p, "access": {}})
        access.forget_restrictions()


# ---------------------------------------------------------------- an application other than Odoo

ERPNEXT = ("backups", "restore_test", "errors", "response_time", "growth", "certificate", "updates")


def test_odoo_has_every_signal_and_the_others_those_they_can_have() -> None:
    assert health.signals_of("odoo") == health.SIGNALS and len(health.SIGNALS) == 10
    assert health.signals_of("frappe") == ERPNEXT
    assert health.signals_of("not here") == ()  # nothing can be said about it
    for one in ("odoo", "frappe"):
        assert frameworks.named(one).health_signals <= set(health.SIGNALS)


@pytest.fixture
def erpnext(project: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The project and its production instance run ERPNext, whose facts lack what only Odoo has."""
    projects.change(project["id"], lambda p: {**p, "framework": "frappe"})
    store.update_env("health-prod", FRAMEWORK="frappe", GIT_BRANCH="")
    monkeypatch.setattr(health, "production_instances", lambda project_id: [("health-prod", "")])
    lacks = {"build_status": None, "odoo_major": None, "failed_crons": None}
    monkeypatch.setattr(health, "facts", lambda name, now=None: {**HEALTHY, **lacks, "restore_age_days": None})
    return projects.get(project["id"]) or {}


def test_what_an_application_cannot_have_is_nowhere_in_its_health(admin: Any, erpnext: dict[str, Any]) -> None:
    data = admin[0].get(f"/api/v1/projects/{erpnext['id']}/health").get_json()["data"]
    (branch,) = data["branches"]
    assert tuple(s["key"] for s in branch["signals"]) == ERPNEXT == tuple(data["weights"])
    assert branch["coverage"] == data["coverage"] == 100  # all it can have was measured
    total = sum(health.weight(key) for key in ERPNEXT)
    assert data["score"] == round(100 * (total - health.weight("restore_test")) / total)
    assert [fix["key"] for fix in data["fixes"]] == ["restore_test"]
    assert data["history"][-1]["score"] == data["score"] == health.latest(erpnext["id"])["score"]
    listed = admin[0].get("/api/v1/projects").get_json()["data"]
    assert next(p for p in listed if p["id"] == erpnext["id"])["health"]["score"] == data["score"]


def test_the_database_of_another_application_is_not_asked_for_odoos_actions(
    project: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.undo()  # the real facts
    asked: list[str] = []
    monkeypatch.setattr(health, "_failed_crons", lambda name, now: asked.append(name))
    health.facts("health-prod", now=1_000_000.0)
    store.update_env("health-prod", FRAMEWORK="frappe")
    assert health.facts("health-prod", now=1_000_000.0)["failed_crons"] is None
    assert asked == ["health-prod"]  # once: for Odoo


# ---------------------------------------------------------------- who sees which score


def test_several_instances_without_a_branch_keep_a_score_each(
    admin: Any, project: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    pid = str(project["id"])
    monkeypatch.setattr(health, "production_instances", lambda project_id: [("plain-good", ""), ("plain-bad", "")])
    monkeypatch.setattr(
        health, "facts",
        lambda name, now=None: {**HEALTHY, "update_failed": True, "build_status": "failed"} if name == "plain-bad"
        else dict(HEALTHY),
    )  # fmt: skip
    found = health.record(project)
    point = health.latest(pid)
    assert point is not None and point["instances"]["plain-good"] == {"branch": "", "score": 100}
    worst = point["instances"]["plain-bad"]["score"]
    assert worst < 100 and point["branches"] == {"": worst} and found["score"] == worst
    assert health.seen(point) == (True, worst)
    assert health.seen(point, lambda name, branch: name == "plain-good") == (True, 100)
    assert health.seen(point, lambda name, branch: False) == (False, None)
    assert health.summary(pid, lambda name, branch: name == "plain-good") == {"score": 100, "colour": "green"}
    data = admin[0].get(f"/api/v1/projects/{pid}/health").get_json()["data"]
    assert [(b["instance"], b["score"]) for b in data["branches"]] == [("plain-bad", worst), ("plain-good", 100)]


def test_points_from_before_the_instances_were_kept_stay_readable() -> None:
    old = {"at": 1.0, "score": 40, "branches": {"main": 40, "eu": 90}, "disk": {}}
    asked: list[object] = []
    assert health.seen(old) == (True, 40)
    assert health.seen(old, lambda name, branch: bool(asked.append(name)) or branch == "eu") == (True, 90)
    assert asked == [None, None]  # it does not say which instance
    assert health.seen({"at": 1.0, "score": None, "branches": {}, "disk": {}}, lambda *_: False) == (True, None)


def test_the_history_never_shows_the_score_of_something_hidden(
    app: Any, project: dict[str, Any], passwords: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from conftest import sign_in
    from sudoo.projects import access

    pid = str(project["id"])
    monkeypatch.setattr(health, "production_instances",
                        lambda project_id: [("health-prod", "main"), ("health-eu", "eu")])  # fmt: skip
    monkeypatch.setattr(health, "facts", lambda name, now=None: {**HEALTHY, "update_failed": name == "health-prod"})
    now = time.time()
    storage().put(health.COLLECTION, pid, {"project": pid, "points": [
        {"at": now - 7200, "score": 11, "branches": {"main": 11, "eu": 88}, "disk": {}},
        {"at": now - 3600, "score": 12, "branches": {"main": 12}, "disk": {}}]})  # fmt: skip
    restricted = {"branches": {"main": {"restricted": True, "grants": [{"type": "user", "id": "admin1",
                                                                         "level": "admin"}]}}}  # fmt: skip
    projects.change(pid, lambda p: {**p, "access": restricted})
    access.forget_restrictions()
    try:
        client, _ = sign_in(app, "sync1", passwords["operator"])
        data = client.get(f"/api/v1/projects/{pid}/health").get_json()["data"]
        assert [b["branch"] for b in data["branches"]] == ["eu"] and data["score"] == 100
        assert [point["score"] for point in data["history"]] == [88, 100]  # nothing of `main`, in old points or new
    finally:
        projects.change(pid, lambda p: {**p, "access": {}})
        access.forget_restrictions()


def test_an_instance_hidden_on_its_own_and_one_that_is_gone(
    project: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo.projects import access

    (store.folder("health-prod") / "docker-compose.yml").write_text("services: {}\n")
    monkeypatch.setattr(access, "sees_branch", lambda user, project, branch: branch != "secret")
    monkeypatch.setattr(access, "sees_instance", lambda user, name: user["name"] == "in")
    inside, outside = (health.shown_to({"name": name}, project) for name in ("in", "out"))
    support = health.shown_to({"name": "in", "support": {"id": "x"}}, project)
    assert inside("health-prod", "") and not outside("health-prod", "")
    assert not inside("health-prod", "secret")
    assert inside("gone", "") and not inside("gone", "secret")  # nobody can be asked about it: its branch decides
    assert support("health-prod", "") and not support("gone", "") and not support(None, "")


def test_a_person_sees_the_score_of_their_instances_with_what_the_application_can_have(
    admin: Any, erpnext: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Both together: ERPNext's signals only, and nothing of the instance that is hidden, in the history either."""
    from sudoo.projects import access

    pid = str(erpnext["id"])
    facts = health.facts
    monkeypatch.setattr(health, "production_instances", lambda project_id: [("health-prod", ""), ("books-two", "")])
    monkeypatch.setattr(
        health, "facts", lambda name, now=None: {**facts(name), "update_failed": name == "books-two"}
    )  # fmt: skip
    monkeypatch.setattr(health, "shown_to", lambda user, project: lambda name, branch: name == "health-prod")
    monkeypatch.setattr(access, "sees_everything", lambda user: False)
    data = admin[0].get(f"/api/v1/projects/{pid}/health").get_json()["data"]
    point = health.latest(pid)
    assert point is not None and point["score"] == point["instances"]["books-two"]["score"] < data["score"]
    (seen,) = data["branches"]
    assert seen["instance"] == "health-prod" and tuple(s["key"] for s in seen["signals"]) == ERPNEXT
    assert [p["score"] for p in data["history"]] == [data["score"]] == [point["instances"]["health-prod"]["score"]]
    assert [fix["instance"] for fix in data["fixes"]] == ["health-prod"] and tuple(data["weights"]) == ERPNEXT
    listed = admin[0].get("/api/v1/projects").get_json()["data"]
    assert next(p for p in listed if p["id"] == pid)["health"]["score"] == data["score"]
