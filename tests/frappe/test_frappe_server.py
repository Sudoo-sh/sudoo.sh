"""What stops this server from making an instance is said before anything starts (frameworks/frappe/server.py)."""

from __future__ import annotations

import subprocess
from typing import Any

import pytest

from sudoo.config import Settings
from sudoo.core.jobs import Job, JobError
from sudoo.engines import docker_build
from sudoo.frameworks.frappe import FrappeFramework, server
from sudoo.instances import built_code, integrity, restore_preview

GB = 1024**3


@pytest.fixture
def able(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """A server that can: what each test takes away from it."""
    has: dict[str, Any] = {"docker": True, "buildx": 0, "memory": 8 * GB, "disk": 100 * GB}
    asked: list[tuple[str, ...]] = has.setdefault("asked", [])

    def docker(*args: str, timeout: float = 60) -> subprocess.CompletedProcess[str]:
        asked.append(args)
        if has["buildx"] is None:
            raise FileNotFoundError("docker")
        return subprocess.CompletedProcess(args, has["buildx"], "", "unknown command: docker buildx")

    monkeypatch.setattr(integrity, "isolated_networks", lambda: has["docker"])
    monkeypatch.setattr(docker_build, "docker", docker)
    monkeypatch.setattr(restore_preview, "free_memory", lambda: has["memory"])
    monkeypatch.setattr(restore_preview, "free_disk", lambda: has["disk"])
    return has


def code(**settings: Any) -> str | None:
    found = server.problem(Settings(**settings))
    return found and found.code


def test_a_server_that_can(able: dict[str, Any]) -> None:
    assert code() is None and able["asked"] == [("buildx", "version")]
    able["memory"] = None  # it cannot be read: not a reason to refuse
    assert code() is None


@pytest.mark.parametrize(
    ("missing", "value", "said"),
    [
        ("docker", False, "28 or later"), ("buildx", 1, "buildx"), ("buildx", None, "buildx"),
        ("memory", 3 * GB - 1, "3.0 GB are needed"), ("disk", 15 * GB - 1, "15.0 GB are needed"),
    ],
)  # fmt: skip
def test_what_is_missing_is_said_with_what_helps(able: dict[str, Any], missing: str, value: Any, said: str) -> None:
    able[missing] = value
    found = server.problem(Settings())
    assert found is not None and found.code == missing and said in found.text
    assert (found.needed > found.free > 0) is (missing in ("memory", "disk"))
    assert code(frappe_check_server=False) is None  # an administrator may let it start all the same


def test_the_settings_decide_how_much(able: dict[str, Any]) -> None:
    able.update(memory=2 * GB, disk=5 * GB, docker=False)
    assert code(frappe_build_network="open") == "memory"
    assert code(frappe_build_network="open", frappe_build_memory="2g") == "disk"
    assert code(frappe_build_network="open", frappe_build_memory="2g", frappe_build_disk_gb=0) is None


def test_a_creation_that_waited_asks_again(able: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    able["disk"] = GB
    framework = FrappeFramework(Settings(frappe_enabled=True))
    monkeypatch.setattr(framework, "first_code", lambda *_: pytest.fail("it went on"))
    plan = {"name": "books", "apps": [{"name": "frappe"}], "version": "16"}
    with pytest.raises(JobError, match="cannot make the instance now") as refused:
        built_code.create_instance(Job("books", "Test", "test", "admin1"), plan, framework, None)  # type: ignore[arg-type]
    assert "too little free disk" in str(refused.value.hint)
