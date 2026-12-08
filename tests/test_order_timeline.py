"""The timed steps of an order (sales/timeline.py): read from what the order record holds, the stuck flag, the staff
detail, the hub's schema 2 body, and the order resource."""

from __future__ import annotations

import re
from typing import Any

import pytest

from sudoo.config import settings
from sudoo.sales import store_report, team, timeline

NOW = 1_800_000_000.0
LAYERS = [
    {"id": "fin", "name": "Finance", "kind": "finance", "members": ["f"]},
    {"id": "tech", "name": "Technical", "kind": "technical", "members": ["t"]},
]
ID = re.compile(r"^[a-z][a-z0-9_]{0,39}$")


@pytest.fixture(autouse=True)
def layers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(team, "layers", lambda: LAYERS)


def _order(**values: Any) -> dict[str, Any]:
    return {
        "id": "o1",
        "kind": "new",
        "status": "pending",
        "layer": 0,
        "created_at": NOW - 7200,
        "store": True,
        "idempotency_key": "ord_1",
        "finance": {"payment": "paddle"},
        "steps": [{"layer": "fin", "action": "submitted", "at": NOW - 7200}],
        **values,
    }


def _by(steps: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {step["id"]: step for step in steps}


def _states(order: dict[str, Any]) -> dict[str, str]:
    return {sid: step["state"] for sid, step in _by(timeline.build(order, NOW)).items()}


def test_a_new_order_waits_at_its_first_layer() -> None:
    states = _states(_order())
    assert states["order_received"] == "done" and states["payment_confirmed"] == "done"
    assert states["approval_fin"] == "running" and states["approval_tech"] == "pending"
    assert states["instance_created"] == states["build_install"] == "pending"
    running = _by(timeline.build(_order(), NOW))["approval_fin"]
    assert running["running_for"] == 7200 and running["stuck"] is True  # past the 30 minute limit


def test_a_trial_has_no_payment_step_and_a_skipped_layer_is_left_out() -> None:
    order = _order(
        finance={"payment": "trial"},
        layer=1,
        steps=[{"layer": "", "action": "skipped", "at": NOW}, {"layer": "fin", "action": "skipped", "at": NOW}],
    )
    states = _states(order)
    assert "payment_confirmed" not in states and "approval_fin" not in states and states["approval_tech"] == "running"


def test_an_approved_layer_is_done_with_its_time_and_a_return_fails_with_the_reason_for_staff() -> None:
    done = _order(
        layer=1,
        steps=[
            {"layer": "fin", "action": "submitted", "at": NOW - 7200},
            {"layer": "fin", "action": "approved", "at": NOW - 3600},
        ],
    )
    fin = _by(timeline.build(done, NOW))["approval_fin"]
    assert fin["state"] == "done" and fin["ended_at"] == NOW - 3600 and fin["started_at"] == NOW - 7200
    sent_back = _order(
        status="returned",
        layer=None,
        steps=[{"layer": "fin", "action": "returned", "at": NOW - 60, "reason": "Transfer missing"}],
    )
    step = _by(timeline.build(sent_back, NOW))["approval_fin"]
    assert step["state"] == "failed" and step["detail"] == "Transfer missing"


def test_waiting_for_capacity_shows_its_reason_tries_and_since() -> None:
    order = _order(
        status="waiting_capacity",
        layer=None,
        provision={"since": NOW - 1200, "tries": 3, "reason": "The server has its maximum of 12 instances."},
    )
    step = _by(timeline.build(order, NOW))["capacity_server"]
    assert (step["state"], step["retries"], step["running_for"], step["stuck"]) == ("running", 3, 1200, False)
    assert "maximum of 12" in step["detail"]


def test_the_instance_and_the_install_run_fail_and_finish() -> None:
    base = {"layer": None, "provision": {"instance": "ws-1", "started": NOW - 900, "failures": 1}}
    making = _states(_order(status="approved", **base))
    assert making["capacity_server"] == "done" and making["instance_created"] == "running"
    needs_person = _by(
        timeline.build(
            _order(
                status="approved",
                layer=None,
                provision={
                    "instance": "ws-1",
                    "started": NOW - 900,
                    "failures": 3,
                    "attention": True,
                    "reason": "Creation failed 3 times",
                },
            ),
            NOW,
        )
    )
    assert needs_person["instance_created"]["state"] == "failed" and needs_person["instance_created"]["retries"] == 3
    installing = _by(
        timeline.build(
            _order(status="installing", instance="ws-1", install={"started": NOW - 2400, "tries": 2}, **base), NOW
        )
    )
    assert installing["build_install"]["state"] == "running" and installing["build_install"]["retries"] == 1
    assert installing["build_install"]["stuck"] is True and installing["instance_created"]["state"] == "done"
    failed = _by(
        timeline.build(
            _order(
                status="install_failed",
                instance="ws-1",
                install={"started": NOW - 60, "tries": 1, "error": "odoo exit 1"},
                **base,
            ),
            NOW,
        )
    )
    assert failed["build_install"]["state"] == "failed" and failed["build_install"]["detail"] == "odoo exit 1"
    approvals = [
        {"layer": "fin", "action": "approved", "at": NOW - 5000},
        {"layer": "tech", "action": "approved", "at": NOW - 4000},
    ]
    ready = _order(
        steps=approvals,
        status="installed",
        instance="ws-1",
        installed_at=NOW - 30,
        install={"started": NOW - 600, "tries": 1},
        **base,
    )
    states = _states(ready)
    assert set(states.values()) == {"done"} and _by(timeline.build(ready, NOW))["dns_https"]["observed"] is False


def test_the_stuck_limit_is_a_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "orders_step_stuck_minutes", 1000)
    assert _by(timeline.build(_order(), NOW))["approval_fin"]["stuck"] is False


def test_the_hubs_body_is_schema_2_with_valid_ids_and_the_old_fields_too(monkeypatch: pytest.MonkeyPatch) -> None:
    order = _order(status="approved", layer=None, provision={"instance": "ws-1", "started": NOW - 900})
    sent = store_report.body(order)
    assert sent is not None and sent["schema"] == 2 and sent["status"] == "provisioning" and sent["step"] == "apps"
    assert all(ID.match(step["id"]) for step in sent["steps"]) and len({s["id"] for s in sent["steps"]}) == len(
        sent["steps"]
    )
    assert {s["state"] for s in sent["steps"]} <= {"pending", "running", "done", "failed"}
    assert all("running_for" not in step and "name" not in step for step in sent["steps"])
    # an odd layer id still gives a valid, unique step id
    odd = [
        {"id": "Fin-Team 1", "name": "A", "kind": "finance", "members": []},
        {"id": "fin_team_1", "name": "B", "kind": "technical", "members": []},
    ]
    monkeypatch.setattr(team, "layers", lambda: odd)
    ids = [step["id"] for step in timeline.for_hub(_order(layer=None))]
    assert all(ID.match(i) for i in ids) and len(set(ids)) == len(ids)
