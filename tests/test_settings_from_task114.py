"""Task 114, class A, first panel patch: rules that were fixed numbers are settings, with today's value as the default."""

from __future__ import annotations

import subprocess
from typing import Any

import pytest

from sudoo.addons.git import GitSource
from sudoo.config import Settings, live
from sudoo.sales import timeline


@pytest.mark.parametrize(
    ("key", "today", "low", "high"),
    [
        ("orders_report_attempts_max", 10, 1, 100),
        ("orders_step_detail_max_chars", 500, 50, 500),
        ("subscription_end_attempts_max", 3, 1, 20),
        ("enterprise_git_branch_cache_seconds", 600, 0, 3600),
    ],
)
def test_the_default_is_what_was_fixed_before_and_the_range_is_kept(key: str, today: int, low: int, high: int) -> None:
    assert getattr(Settings(), key) == today
    for bad in (low - 1, high + 1):
        with pytest.raises(ValueError):
            Settings(**{key: bad})
    assert getattr(Settings(**{key: low}), key) == low and getattr(Settings(**{key: high}), key) == high


def _failed(error: str) -> dict[str, Any]:
    return {
        "id": "o1",
        "kind": "new",
        "status": "install_failed",
        "layer": None,
        "created_at": 1.0,
        "store": True,
        "idempotency_key": "ord_1",
        "install": {"error": error, "tries": 1},
        "steps": [{"layer": "fin", "action": "submitted", "at": 1.0}],
    }


def test_the_detail_cut_follows_the_setting() -> None:
    long = "x" * 900
    details = [step["detail"] for step in timeline.for_hub(_failed(long)) if "detail" in step]
    assert details and max(len(d) for d in details) == 500  # today's cut
    live.change({"orders_step_detail_max_chars": 60})
    try:
        cut = [step["detail"] for step in timeline.for_hub(_failed("y" * 200)) if "detail" in step]
        assert cut and all(len(d) <= 60 for d in cut)
    finally:
        live.change({"orders_step_detail_max_chars": 500})


def test_the_git_branch_list_is_kept_for_the_setting_and_asked_again_at_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[int] = []

    def run(cmd: list[str], **kwargs: Any) -> Any:
        asked.append(1)
        return subprocess.CompletedProcess(cmd, 0, stdout="abc\trefs/heads/17.0\n", stderr="")

    monkeypatch.setattr(subprocess, "run", run)
    kept = GitSource(Settings(enterprise_git_url="git@example.com:x/y.git"))
    assert kept._remote_branches() == {"17.0"} and kept._remote_branches() == {"17.0"}  # noqa: SLF001
    assert len(asked) == 1  # the default keeps it
    asked.clear()
    always = GitSource(Settings(enterprise_git_url="git@example.com:x/y.git", enterprise_git_branch_cache_seconds=0))
    always._remote_branches()  # noqa: SLF001
    always._remote_branches()  # noqa: SLF001
    assert len(asked) == 2
