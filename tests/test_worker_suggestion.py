# ruff: noqa: F811
"""The workers suggestion (instances/worker_suggestion.py): the settled formula, no suggestion without a fresh
measurement or enough room, nothing applied by it, and its figures consistent with the capacity model the apply
check uses (resources.plan, resources.warnings), on a synthetic server."""

from __future__ import annotations

import time
from typing import Any

import pytest

from sudoo.instances import capacity, metrics, resources
from sudoo.instances.worker_suggestion import GB, MB, suggest
from test_resources import NAME, instance  # noqa: F401  (the fixture instance of test_resources)

NOW = 1_000_000.0


def _s(**kw: Any) -> dict[str, Any]:
    total = kw.pop("total_bytes", 16 * GB)
    base: dict[str, Any] = {
        "cores": 4, "total_bytes": total, "panel_bytes": 0,
        "others_reserved_bytes": 0, "fixed_bytes": 0, "measured_at": NOW - 30, "now": NOW,
    }  # fmt: skip
    return suggest(**{**base, **kw})


def test_a_big_server_gets_twice_the_cores_in_workers_at_the_settled_sizes() -> None:
    found = _s(cores=4, total_bytes=64 * GB)
    assert found["suggestion"] == {
        "odoo_workers": 8, "odoo_cron_threads": 2, "odoo_limit_memory_soft_mb": 2048,
        "odoo_limit_memory_hard_mb": 2560, "odoo_limit_time_cpu": 600, "odoo_limit_time_real": 1200,
    }  # fmt: skip
    assert found["inputs"]["reserve_bytes"] == GB + 64 * GB // 10 and found["inputs"]["room_bytes"] > 50 * GB


def test_memory_can_be_the_bound_and_cron_threads_follow_the_worker_count() -> None:
    # room 16 - 2.6 = 13.4 GB: 5 slots of 2.5 GB. 4 workers would bring 2 cron threads (6 slots), so 3 workers + 1 cron
    s = _s(cores=16, total_bytes=16 * GB)["suggestion"]
    assert s["odoo_workers"] == 3 and s["odoo_cron_threads"] == 1
    s = _s(cores=16, total_bytes=20 * GB)["suggestion"]  # room 17 GB: 6 slots: 4 workers + 2 cron threads
    assert s["odoo_workers"] == 4 and s["odoo_cron_threads"] == 2
    s = _s(cores=16, total_bytes=8 * GB, others_reserved_bytes=2 * GB)["suggestion"]  # 8 - 1.8 - 2 = 4.2 GB: 1 worker
    assert s["odoo_workers"] == 1 and s["odoo_cron_threads"] == 1


def test_the_fixed_part_of_the_instance_is_taken_off_the_room() -> None:
    without = _s(total_bytes=8 * GB, cores=16)["inputs"]["room_bytes"]
    with_db = _s(total_bytes=8 * GB, cores=16, fixed_bytes=GB)["inputs"]["room_bytes"]
    assert without - with_db == GB


def test_a_small_room_scales_the_limits_down_but_never_below_the_floor() -> None:
    # room 4 GB - 1.4 GB - 0.5 GB: a worker and a cron thread share it, so the hard limit is half of it
    s = _s(total_bytes=4 * GB, others_reserved_bytes=GB // 2)["suggestion"]
    room_mb = _s(total_bytes=4 * GB, others_reserved_bytes=GB // 2)["inputs"]["room_bytes"] // MB
    assert (s["odoo_workers"], s["odoo_cron_threads"]) == (1, 1)
    assert (
        s["odoo_limit_memory_hard_mb"] == room_mb // 2 and s["odoo_limit_memory_soft_mb"] == room_mb // 2 * 2048 // 2560
    )
    others = 3 * GB - GB - 3 * GB // 10 - 1560 * MB  # leaves a room of exactly 1560 MB: hard 780
    barely = _s(total_bytes=3 * GB, others_reserved_bytes=others)["suggestion"]
    assert (barely["odoo_limit_memory_hard_mb"], barely["odoo_limit_memory_soft_mb"]) == (780, 640)  # the soft floor
    floor = _s(total_bytes=3 * GB, others_reserved_bytes=3 * GB - GB - 3 * GB // 10 - 1500 * MB)  # hard 750 < 768
    assert floor["suggestion"] is None and floor["reason"] == "room_too_small"


def test_workers_times_the_hard_limit_never_exceeds_the_room() -> None:
    for total in (2, 3, 4, 6, 8, 16, 32, 96):
        for others in (0, 1, 2, 5):
            for cores in (1, 2, 8, 64):
                found = _s(total_bytes=total * GB, others_reserved_bytes=others * GB, cores=cores)
                if found["suggestion"] is None:
                    continue
                k = found["suggestion"]
                slots = k["odoo_workers"] + k["odoo_cron_threads"]  # cron threads count like workers
                assert slots * k["odoo_limit_memory_hard_mb"] * MB <= found["inputs"]["room_bytes"]
                assert k["odoo_limit_memory_soft_mb"] <= k["odoo_limit_memory_hard_mb"]


def test_no_suggestion_without_a_fresh_measurement() -> None:
    assert _s(measured_at=None)["reason"] == "no_measurement"
    assert _s(total_bytes=0)["reason"] == "no_measurement"
    assert _s(measured_at=NOW + 100)["reason"] == "no_measurement"  # a time in the future is not a fresh one
    assert _s(measured_at=NOW - 15 * 60)["suggestion"] is not None  # exactly 15 minutes is still fresh
    old = _s(measured_at=NOW - 15 * 60 - 1)
    assert old["suggestion"] is None and old["reason"] == "measurement_too_old"
    assert old["inputs"]["measurement_age_seconds"] == 15 * 60 + 1
    assert _s(others_reserved_bytes=20 * GB)["reason"] == "room_too_small"  # others above the total: no negative room


@pytest.fixture
def synthetic_server(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """One coherent synthetic server: the panel's own estimate (capacity.estimate) of 16 GB and a 512 MB panel, used
    by the suggestion, the page and the reservation check alike."""
    server = {
        "memory_total_bytes": 16 * GB,
        "cores": 4,
        "panel_memory_bytes": 512 * MB,
        "panel_memory_peak_bytes": 512 * MB,
    }
    estimate = capacity.estimate(server, [], 0, [], capacity.Rules.current())
    monkeypatch.setattr(metrics, "SERVER", server)
    monkeypatch.setattr(metrics, "snapshot", lambda: {"at": time.time() - 30})
    monkeypatch.setattr(capacity, "current", lambda: estimate)
    monkeypatch.setattr(resources, "_server_memory", lambda: (16 * GB, int(estimate["memory"]["usable_bytes"])))
    return estimate


def test_the_suggestion_fits_the_same_capacity_model_the_apply_check_uses(synthetic_server: dict[str, Any]) -> None:
    page = resources.resource(NAME)
    found = page["suggestion"]
    assert found["suggestion"] is not None, found
    k, inputs = found["suggestion"], found["inputs"]
    usable = int(synthetic_server["memory"]["usable_bytes"])  # the check's figure: total - (1 GB + 10%) - panel
    assert usable == 16 * GB - (GB + 16 * GB // 10) - 512 * MB
    assert inputs["reserve_bytes"] == GB + 16 * GB // 10 and inputs["panel_bytes"] == 512 * MB
    assert (
        inputs["room_bytes"]
        == 16 * GB - inputs["reserve_bytes"] - 512 * MB - inputs["others_reserved_bytes"] - inputs["fixed_bytes"]
    )
    # exactly the room the apply check has: the same reserve
    assert inputs["room_bytes"] == usable - inputs["others_reserved_bytes"] - inputs["fixed_bytes"]
    changed = {**resources.effective(NAME), **k}
    assert resources.plan({NAME: (resources.stage_of(NAME), changed)})["refusal"] is None
    assert not [w for w in found["warnings"] if w["code"] in ("reserved_over_total", "reserved_over_usable")]
    assert k["odoo_workers"] * k["odoo_limit_memory_hard_mb"] * MB <= inputs["room_bytes"]


def test_a_server_with_no_room_gets_no_suggestion_and_the_apply_check_agrees(
    synthetic_server: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    small = capacity.estimate(
        {"memory_total_bytes": 2 * GB, "cores": 2, "panel_memory_bytes": 512 * MB, "panel_memory_peak_bytes": 512 * MB},
        [], 0, [], capacity.Rules.current(),
    )  # fmt: skip
    monkeypatch.setattr(capacity, "current", lambda: small)
    monkeypatch.setattr(resources, "_server_memory", lambda: (2 * GB, int(small["memory"]["usable_bytes"])))
    found = resources.resource(NAME)["suggestion"]
    assert found["suggestion"] is None and found["reason"] == "room_too_small"
    assert found["inputs"]["room_bytes"] < 768 * MB


def test_reading_the_page_applies_nothing(synthetic_server: dict[str, Any]) -> None:
    before = resources.stored(NAME)
    own_before = resources.overrides(NAME)
    resources.resource(NAME)
    resources.resource(NAME)
    assert resources.stored(NAME) == before and resources.overrides(NAME) == own_before


def test_the_apply_check_counts_workers_times_the_hard_limit_when_no_container_limit_is_set() -> None:
    from sudoo.config import settings

    base = resources.reserved_bytes("production", {})
    threaded = resources.reserved_bytes("production", {"odoo_workers": 0})
    assert threaded == base
    cron = resources.ODOO_DEFAULTS["odoo_cron_threads"]
    with_workers = resources.reserved_bytes("production", {"odoo_workers": 6, "odoo_limit_memory_hard_mb": 2560})
    assert with_workers >= (settings.resources_base_memory_mb + (6 + cron) * 2560) * MB > base
    one_cron = resources.reserved_bytes(
        "production", {"odoo_workers": 6, "odoo_cron_threads": 1, "odoo_limit_memory_hard_mb": 2560}
    )
    assert with_workers - one_cron == (cron - 1) * 2560 * MB  # the cron threads are counted
    default_hard = resources.reserved_bytes("production", {"odoo_workers": 6})  # Odoo's default hard limit, 2560 MB
    assert default_hard == with_workers
    capped = resources.reserved_bytes("production", {"odoo_workers": 6, "odoo_memory_limit": "4g"})
    assert capped < with_workers  # a container limit caps what the workers can use: it is what counts
    staging = resources.reserved_bytes("staging", {"odoo_workers": 6})
    assert (
        int((settings.resources_base_memory_mb + (6 + cron) * 2560) * MB * settings.capacity_overcommit)
        <= staging
        < with_workers
    )


def test_a_populated_server_counts_the_other_instances_workers_and_the_suggestion_still_passes_the_check(
    synthetic_server: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Synthetic: two other production instances run 1 worker each with no container limit (the case the layer-name
    bug and the missing workers x hard-limit count hid). Their share is counted, the room shrinks by it, and what is
    suggested for this instance still passes the apply check."""
    from sudoo.config import settings
    from sudoo.instances import store

    empty = resources.resource(NAME)["suggestion"]["inputs"]
    real_effective, real_stage = resources.effective, resources.stage_of
    one = {"odoo_workers": 1, "odoo_cron_threads": 1, "odoo_limit_memory_hard_mb": 1024}
    others = {"pop-a": dict(one), "pop-b": dict(one)}
    monkeypatch.setattr(store, "names", lambda: [NAME, *others])
    monkeypatch.setattr(resources, "stage_of", lambda n: "production" if n in others else real_stage(n))
    monkeypatch.setattr(resources, "effective", lambda n, s=None: others[n] if n in others else real_effective(n, s))
    found = resources.resource(NAME)["suggestion"]
    inputs = found["inputs"]
    each = resources.reserved_bytes("production", one)
    # base + (workers + cron threads) x the hard limit, not the small reservation
    assert each >= (settings.resources_base_memory_mb + 2 * 1024) * MB
    assert inputs["others_reserved_bytes"] - empty["others_reserved_bytes"] == 2 * each
    assert inputs["room_bytes"] == empty["room_bytes"] - 2 * each
    assert found["suggestion"] is not None, found
    changed = {**real_effective(NAME), **found["suggestion"]}
    assert resources.plan({NAME: (real_stage(NAME), changed)})["refusal"] is None


def test_the_suggestion_never_overwrites_an_admin_value(synthetic_server: dict[str, Any]) -> None:
    """An admin-set value (workers, container limits) stays what applies, whatever the suggestion says; the computed
    container limits fill only the knobs nobody set; reading the page, with or without a suggestion, writes nothing."""
    found = resources.layers(NAME, resources.stage_of(NAME))
    mine = {"odoo_workers": 3, "odoo_cron_threads": 1, "odoo_memory_limit": "6g", "odoo_cpu_limit": 2.0}
    layered = {**found, "instance": {**found["instance"], **mine}}
    limits = resources.resolve(layered)
    for knob, value in mine.items():
        assert limits[knob] == value, knob
    assert resources.computed_for(layered) == {}  # nothing left to compute: every container limit is set
    partial = {**found, "instance": {**found["instance"], "odoo_workers": 3}}
    done = resources.resolve(partial)
    assert done["odoo_workers"] == 3  # the computed part never touches the workers
    assert set(resources.computed_for(partial)) <= {"odoo_memory_limit", "odoo_cpu_limit"}
    before = resources.stored(NAME), resources.overrides(NAME)
    page = resources.resource(NAME)
    assert (resources.stored(NAME), resources.overrides(NAME)) == before
    assert page["limits"]["odoo_workers"] == resources.effective(NAME)["odoo_workers"]


def test_the_reserve_is_the_sum_of_the_two_settings() -> None:
    assert _s(total_bytes=4 * GB)["inputs"]["reserve_bytes"] == GB + 4 * GB // 10
    assert _s(total_bytes=16 * GB, reserve_mb=2048)["inputs"]["reserve_bytes"] == 2 * GB + 16 * GB // 10
    assert _s(total_bytes=16 * GB, reserve_percent=25)["inputs"]["reserve_bytes"] == GB + 4 * GB
