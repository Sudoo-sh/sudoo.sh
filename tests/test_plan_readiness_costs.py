"""Plan and export readiness (plan_readiness.py) and the cost view (costs.py), with their API (web/v1/plan.py)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from flask.testing import FlaskClient

from sudoo import costs, entitlements, plan_readiness
from sudoo.config import live, settings

Client = tuple[FlaskClient, dict[str, str]]
DAY = 86400
NOW = 2_000_000_000.0


@pytest.fixture(autouse=True)
def defaults() -> Iterator[None]:
    yield
    for key in ("plan_end_notice_days", "server_monthly_cost", "cost_per_environment", "cost_currency", "full_export"):
        live.change({key: None})


def _status(ends: object, plan: str = "pro", **more: object) -> dict[str, object]:
    return {"plan": plan, "valid_until": None, "entitlements": {"renews_at": ends, "features": {}, **more},
            "usage": {"production_branches": 1, "servers": 1}}  # fmt: skip


def test_end_of_reads_numbers_dates_or_valid_until() -> None:
    assert plan_readiness.end_of({"renews_at": 5}, None) == 5.0
    assert plan_readiness.end_of({"renews_at": "2033-05-18T03:33:20Z"}, None) == NOW
    assert plan_readiness.end_of({"renews_at": "soon"}, 7.0) == 7.0
    assert plan_readiness.end_of({}, None) is None
    assert plan_readiness.end_of({"renews_at": True}, 9.0) == 9.0


def test_the_notice_starts_n_days_before_the_end() -> None:
    assert settings.plan_end_notice_days == 14
    far = plan_readiness.readiness(_status(NOW + 30 * DAY), entitlements.FREE, NOW)
    assert not far["notice"] and far["days_left"] == 30
    near = plan_readiness.readiness(_status(NOW + 13 * DAY), entitlements.FREE, NOW)
    assert near["notice"] and near["days_left"] == 13
    edge = plan_readiness.readiness(_status(NOW + 14 * DAY), entitlements.FREE, NOW)
    assert not edge["notice"]
    over = plan_readiness.readiness(_status(NOW - DAY), entitlements.FREE, NOW)
    assert over["ended"] and over["notice"] and over["days_left"] == 0
    live.change({"plan_end_notice_days": 0})
    assert not plan_readiness.readiness(_status(NOW + DAY), entitlements.FREE, NOW)["notice"]


def test_the_free_plan_has_nothing_to_lose() -> None:
    found = plan_readiness.readiness(_status(NOW - DAY, plan="free"), entitlements.FREE, NOW)
    assert not found["notice"] and found["stops"] == []


def test_stops_lists_features_branches_and_servers() -> None:
    found = plan_readiness.stops(
        {"features": {"custom_domains": True, "client_portal": False}, "teams": True},
        {"production_branches": 3, "servers": 2},
        entitlements.FREE,
    )
    assert found == [
        {"kind": "feature", "feature": "custom_domains"},
        {"kind": "feature", "feature": "teams"},
        {"kind": "production_branches", "over": 2, "allowed": 1},
        {"kind": "servers", "over": 1, "allowed": 1},
    ]


def test_the_cost_view_is_off_without_a_price() -> None:
    assert costs.view({"p": 2}, {"p": "Shop"}) == {"enabled": False}


def test_the_cost_is_shared_by_instances() -> None:
    live.change({"server_monthly_cost": 40, "cost_currency": "eur"})
    found = costs.view({"p": 3, "q": 1, costs.OUTSIDE: 0}, {"p": "Shop", "q": "Blog"})
    assert found["currency"] == "EUR" and found["instances"] == 4 and found["per_instance"] == 10.0
    assert found["projects"] == [
        {"project": "p", "name": "Shop", "instances": 3, "monthly_cost": 30.0},
        {"project": "q", "name": "Blog", "instances": 1, "monthly_cost": 10.0},
    ]
    assert found["comparison"] is None
    live.change({"cost_per_environment": 15})
    assert costs.view({"p": 4}, {})["comparison"] == {"per_environment": 15.0, "monthly_elsewhere": 60.0,
                                                      "difference": 20.0}  # fmt: skip


def test_no_instances_has_no_share() -> None:
    live.change({"server_monthly_cost": 40})
    found = costs.view({}, {})
    assert found["per_instance"] is None and found["projects"] == []


def test_wrong_currency_is_refused() -> None:
    with pytest.raises(ValueError):
        live.change({"cost_currency": "dollars"})


def test_the_api_is_for_administrators(admin: Client, operator: Client) -> None:
    client, _ = admin
    assert client.get("/api/v1/plan/readiness").status_code == 200
    live.change({"server_monthly_cost": 50})
    data = client.get("/api/v1/server/costs").get_json()["data"]
    assert data["enabled"] and data["monthly_cost"] == 50.0
    other, _ = operator
    assert other.get("/api/v1/server/costs").status_code == 403
    assert other.get("/api/v1/plan/readiness").status_code == 403


def test_readiness_gives_the_whole_answer() -> None:
    status = _status(NOW + 3 * DAY, trial_plan=True, features={"custom_domains": True})
    assert plan_readiness.readiness(status, entitlements.FREE, NOW) == {
        "plan": "pro",
        "trial": True,
        "ends_at": NOW + 3 * DAY,
        "days_left": 3,
        "ended": False,
        "notice": True,
        "notice_days": 14,
        "stops": [{"kind": "feature", "feature": "custom_domains"}],
        "export": {"enabled": True},
    }
    live.change({"full_export": False})
    unknown = plan_readiness.readiness({"plan": "pro"}, entitlements.FREE, NOW)
    assert unknown["ends_at"] is None and unknown["days_left"] is None and not unknown["ended"]
    assert not unknown["notice"] and not unknown["trial"] and unknown["export"] == {"enabled": False}
    assert plan_readiness.readiness({"plan": None}, entitlements.FREE, NOW)["stops"] == []
    # the end itself counts as ended; a part of a day left counts as no whole day
    at_end = plan_readiness.readiness(_status(NOW), entitlements.FREE, NOW)
    assert at_end["ended"] and at_end["days_left"] == 0
    assert plan_readiness.readiness(_status(NOW + DAY - 1), entitlements.FREE, NOW)["days_left"] == 0
    assert plan_readiness.readiness(_status(NOW + DAY), entitlements.FREE, NOW)["days_left"] == 1


def test_valid_until_is_the_end_without_renews_at() -> None:
    assert plan_readiness.end_of({"renews_at": ""}, 12) == 12.0
    assert plan_readiness.end_of({"renews_at": None}, 0) is None
    assert plan_readiness.end_of({"renews_at": "2033-05-18T03:33:20+00:00"}, None) == NOW


def test_stops_within_the_free_plan_is_nothing() -> None:
    free = {"features": {"custom_domains": True}, "teams": True, "max_production_branches": 2, "max_servers": 2}
    assert (
        plan_readiness.stops(
            {"features": {"custom_domains": True}, "teams": True}, {"production_branches": 2, "servers": 2}, free
        )
        == []
    )
    assert plan_readiness.stops({}, {}, {}) == []  # no servers recorded counts as this one, within one allowed
    assert plan_readiness.stops({"features": {"x": 1}}, {}, {}) == []  # only a feature switched on (True) stops


def test_the_cost_rounds_to_cents_and_lists_the_bigger_projects_first() -> None:
    live.change({"server_monthly_cost": 10})
    found = costs.view({"b": 1, "a": 1, "c": 1, costs.OUTSIDE: 3}, {"a": "A", "b": "B"})
    assert found["per_instance"] == 1.67 and found["monthly_cost"] == 10.0 and found["enabled"] is True
    assert found["projects"] == [
        {"project": None, "name": None, "instances": 3, "monthly_cost": 5.0},
        {"project": "a", "name": "A", "instances": 1, "monthly_cost": 1.67},
        {"project": "b", "name": "B", "instances": 1, "monthly_cost": 1.67},
        {"project": "c", "name": None, "instances": 1, "monthly_cost": 1.67},
    ]
    live.change({"cost_per_environment": 1.004})
    assert costs.view({"a": 3}, {})["comparison"] == {"per_environment": 1.004, "monthly_elsewhere": 3.01,
                                                      "difference": -6.99}  # fmt: skip


def test_current_counts_the_instances_of_each_project(monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo import projects
    from sudoo.instances import store

    envs = {"a1": {"PROJECT": "p"}, "a2": {"PROJECT": "p"}, "b1": {"PROJECT": ""}, "c1": {}}
    monkeypatch.setattr(store, "names", lambda: list(envs))
    monkeypatch.setattr(store, "read_env", lambda name: envs[name])
    monkeypatch.setattr(projects, "all_projects", lambda: [{"id": "p", "name": "Shop"}, {"id": "q"}])
    seen: list[tuple[object, object]] = []
    monkeypatch.setattr(costs, "view", lambda counts, names: seen.append((counts, names)) or {})
    costs.current()
    assert seen == [({"p": 2, costs.OUTSIDE: 2}, {"p": "Shop", "q": "q"})]


def test_readiness_reads_valid_until_the_usage_and_the_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    import time

    status = {"plan": "pro", "valid_until": NOW + 2 * DAY + DAY // 2, "entitlements": {"teams": True},
              "usage": {"production_branches": 4}}  # fmt: skip
    found = plan_readiness.readiness(status, entitlements.FREE, NOW)
    assert found["ends_at"] == NOW + 2 * DAY + DAY // 2 and found["days_left"] == 2
    assert {"kind": "production_branches", "over": 3, "allowed": 1} in found["stops"]
    monkeypatch.setattr(time, "time", lambda: NOW + 3 * DAY)
    assert plan_readiness.readiness(status, entitlements.FREE)["ended"]
