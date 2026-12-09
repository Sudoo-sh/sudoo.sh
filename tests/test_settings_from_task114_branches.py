"""Task 114, class A, Task 111 branch caches: two fixed times are settings with today's values as the defaults."""

from __future__ import annotations

from typing import Any

import pytest

from sudoo.config import Settings, settings
from sudoo.projects import branches


@pytest.mark.parametrize(
    ("key", "today", "high"), [("branch_create_access_cache_seconds", 180, 3600), ("branches_cache_seconds", 30, 600)]
)
def test_default_is_today_and_range_is_kept(key: str, today: int, high: int) -> None:
    assert getattr(Settings(), key) == today
    for bad in (-1, high + 1):
        with pytest.raises(ValueError):
            Settings(**{key: bad})


def test_branch_list_cache_follows_the_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    reads: list[int] = []

    def heads(address: Any) -> tuple[dict[str, str], str, None]:
        reads.append(1)
        return {"main": "a" * 40}, "main", None

    monkeypatch.setattr(branches.github, "heads", heads)
    monkeypatch.setattr(branches, "address", lambda project: "org/repo")
    monkeypatch.setattr(branches.projects, "no_repository", lambda project: False)
    branches._heads.clear()  # noqa: SLF001
    project = {"id": "p-cache-test"}
    branches.heads(project)
    branches.heads(project)
    assert len(reads) == 1  # today's 30 seconds keeps it
    monkeypatch.setattr(settings, "branches_cache_seconds", 0)
    branches.heads(project)
    assert len(reads) == 2
