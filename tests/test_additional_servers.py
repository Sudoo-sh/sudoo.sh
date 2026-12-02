"""The plan's additional servers (entitlements.server_join_refusal, web/v1/premium.py): the main server is never
counted, a join over the allowance is refused with the add-on or upgrade offer, servers already joined keep working,
an older hub that states no allowance refuses nothing, and the plan page shows "x of y". Synthetic: the servers
package is not in this repository, so the joined count is patched; whether the package calls this check on its own
join path is not shown here."""

from __future__ import annotations

from typing import Any

import pytest

from conftest import sign_in  # noqa: F401
from sudoo import entitlements
from sudoo.premium import servers

PLAN = {"plan": "pro", "max_servers": 2, "max_projects": None, "max_production_branches": 2, "features": {}}


def _plan(monkeypatch: pytest.MonkeyPatch, joined: int, **values: Any) -> None:
    found = entitlements.Current(values={**PLAN, **values}, source="hub", linked=True)
    monkeypatch.setattr(entitlements, "current", lambda: found)
    monkeypatch.setattr(servers, "counted", lambda: 1 + joined)  # the main server plus the joined ones


def test_the_main_server_is_never_counted(monkeypatch: pytest.MonkeyPatch) -> None:
    _plan(monkeypatch, 0, max_additional_servers=1)
    assert entitlements.additional_servers() == 0 and entitlements.usage()["additional_servers"] == 0
    assert entitlements.server_join_refusal() is None  # none joined, one allowed


def test_a_join_over_the_allowance_is_refused_with_the_add_on_or_upgrade(monkeypatch: pytest.MonkeyPatch) -> None:
    _plan(monkeypatch, 1, max_additional_servers=1)
    refused = entitlements.server_join_refusal()
    assert refused is not None and "includes 1 additional server" in refused and "add-on" in refused
    assert "upgrade" in refused and "keep working" in refused
    _plan(monkeypatch, 4, max_additional_servers=5)
    assert entitlements.server_join_refusal() is None  # 4 of 5
    _plan(monkeypatch, 5, max_additional_servers=5)
    assert entitlements.server_join_refusal() is not None  # 5 of 5


def test_free_gets_an_upgrade_offer_and_no_add_on(monkeypatch: pytest.MonkeyPatch) -> None:
    _plan(monkeypatch, 0, plan="free", max_servers=1, max_additional_servers=0)
    refused = entitlements.server_join_refusal()
    assert refused is not None and "no additional servers" in refused and "Upgrade the plan" in refused
    assert "add-on" not in refused


def test_servers_already_joined_over_the_allowance_are_not_switched_off(monkeypatch: pytest.MonkeyPatch) -> None:
    _plan(monkeypatch, 7, max_additional_servers=5)  # a downgrade left 7 joined, 5 allowed
    assert entitlements.additional_servers() == 7
    assert entitlements.server_join_refusal() is not None  # only a new join is refused; nothing here stops a server


def test_an_older_hub_that_states_no_allowance_refuses_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    _plan(monkeypatch, 9)
    assert not entitlements.current().additional_servers_known and entitlements.server_join_refusal() is None
    _plan(monkeypatch, 9, max_additional_servers=None)  # stated, no limit
    assert entitlements.current().additional_servers_known and entitlements.server_join_refusal() is None


def test_the_claim_is_kept_only_when_the_hub_says_it() -> None:
    assert "max_additional_servers" not in entitlements.normalize({"plan": "pro"})
    assert entitlements.normalize({"plan": "pro", "max_additional_servers": 5})["max_additional_servers"] == 5
    with pytest.raises(ValueError):
        entitlements.normalize({"plan": "pro", "max_additional_servers": "many"})


def test_the_plan_status_shows_the_allowance_and_the_count(monkeypatch: pytest.MonkeyPatch) -> None:
    _plan(monkeypatch, 3, max_additional_servers=5)
    shown = entitlements.status()
    assert shown["entitlements"]["max_additional_servers"] == 5 and shown["usage"]["additional_servers"] == 3


def test_the_join_route_answers_402_over_the_allowance_and_other_calls_pass(
    app: Any, admin: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, headers = admin
    _plan(monkeypatch, 5, max_additional_servers=5)
    refused = client.post("/api/v1/servers", json={}, headers=headers)
    assert refused.status_code == 402 and "additional" in refused.get_json()["detail"]
    other = client.get("/api/v1/servers", headers=headers)
    assert other.status_code != 402 or "additional" not in other.get_json().get(
        "detail", ""
    )  # a read is not refused here
    _plan(monkeypatch, 4, max_additional_servers=5)
    allowed = client.post("/api/v1/servers", json={}, headers=headers)
    assert "additional server" not in str(allowed.get_json().get("detail", ""))  # under the allowance: not this check


def test_the_usage_report_carries_additional_servers_only_once_the_hub_states_an_allowance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _plan(monkeypatch, 2, max_additional_servers=5)
    assert entitlements.usage_report()["additional_servers"] == 2
    _plan(monkeypatch, 2)  # an older hub: no claim, so the hub (which rejects unknown fields) is not sent the field
    assert "additional_servers" not in entitlements.usage_report()


def test_joined_servers_over_a_lowered_allowance_keep_working_and_new_joins_are_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _plan(monkeypatch, 3, max_additional_servers=1)  # downgraded: three joined, one allowed
    assert entitlements.additional_servers() == 3  # nothing is removed or switched off
    assert entitlements.server_join_refusal() is not None  # no new join until the count is under the allowance
    _plan(monkeypatch, 1, max_additional_servers=1)
    assert entitlements.server_join_refusal() is not None  # at the allowance: still no new join
