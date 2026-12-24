"""What the engine keeps of services that failed to start (engines/docker.py last_words)."""

from __future__ import annotations

from pathlib import Path

import pytest

from sudoo.engines.docker import DockerEngine

DOCKER = """#!/bin/sh
case "$1" in
  ps) echo "one two three four" | tr " " "\\n" ;;
  inspect) printf 'web one exited 1 \\ndb two running 0 healthy\\nproxy three running 0 unhealthy\\nsetup four exited 0 \\n' ;;
  logs) echo "$4 said $3"; echo "$4 failed" >&2 ;;
esac
"""


def test_only_the_services_that_failed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "docker").write_text(DOCKER)
    (tmp_path / "docker").chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path), prepend=":")
    assert DockerEngine().last_words("books", 7) == {
        "web": "one said 7\none failed\n",
        "proxy": "three said 7\nthree failed\n",
    }


def test_nothing_there(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "docker").write_text("#!/bin/sh\nexit 1\n")
    (tmp_path / "docker").chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path), prepend=":")
    assert DockerEngine().last_words("books", 7) == {}
