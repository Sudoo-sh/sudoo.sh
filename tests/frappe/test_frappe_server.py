"""What stops this server from making an instance is said before anything starts (frameworks/frappe/server.py)."""

from __future__ import annotations

import re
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
    ("missing", "value", "code_of", "said"),
    [
        ("docker", False, "server_version", "software is too old"), ("buildx", 1, "build_tool", "cannot build"),
        ("buildx", None, "build_tool", "cannot build"), ("memory", 4 * GB - 1, "memory", "4.0 GB are needed"),
        ("disk", 30 * GB - 1, "disk", "30.0 GB are needed"),
    ],
)  # fmt: skip
def test_what_is_missing_is_said_with_what_helps(
    able: dict[str, Any], caplog: pytest.LogCaptureFixture, missing: str, value: Any, code_of: str, said: str
) -> None:
    able[missing] = value
    found = server.problem(Settings())
    assert found is not None and found.code == code_of and said in found.text
    # people read what it means for them; the tools of the server are named in the log only
    assert not re.search(r"docker|buildx|container|github", found.text, re.IGNORECASE)
    assert ("ocker" in caplog.text) is (missing in ("docker", "buildx"))
    assert (found.needed > found.free > 0) is (missing in ("memory", "disk"))
    assert code(frappe_check_server=False) is None  # an administrator may let it start all the same


def update_code(**settings: Any) -> str | None:
    found = server.update_problem(Settings(**settings))
    return found and found.code


def test_an_update_needs_room_too(able: dict[str, Any]) -> None:
    assert update_code() is None
    able["memory"] = 4 * GB - 1
    found = server.update_problem(Settings(frappe_build_wait_hours=2))
    assert found is not None and found.code == "memory" and found.needed == 4 * GB and found.wait == 7200
    assert "to build the new code" in found.text and "instance:" not in found.text
    assert update_code(frappe_check_server=False) is None
    able.update(memory=None, disk=30 * GB - 1)
    assert update_code() == "disk"
    assert update_code(frappe_update_disk_gb=5) is None
    able["disk"] = 5 * GB - 1
    assert update_code(frappe_update_disk_gb=5) == "disk"
    assert able["asked"] == []  # asked every few seconds while an update waits: no command is run


@pytest.mark.parametrize(("missing", "setting"), [("memory", "FRAPPE_BUILD_MEMORY"), ("disk", "FRAPPE_BUILD_DISK_GB")])
def test_too_little_room_names_the_setting_that_lowers_it(able: dict[str, Any], missing: str, setting: str) -> None:
    able[missing] = GB
    found = server.problem(Settings())
    assert found is not None and "1.0 GB are free" in found.text
    assert f"An administrator can lower what is needed with the setting {setting}" in found.text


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
