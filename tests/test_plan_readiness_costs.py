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
