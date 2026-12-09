"""The real SSH path of projects/odoosh_ssh.py against a fake Odoo.sh build in a container (tests/docker/odoosh_ssh):
the host key is pinned on first use and checked after, a pull makes a usable backup zip, a wrong key and a changed
host key are refused. Needs Docker; skipped unless ODOOSH_SSH_CONTAINER=1. Run: ODOOSH_SSH_CONTAINER=1 pytest
tests/test_odoosh_ssh_container.py. Nothing here touches Odoo.sh."""

from __future__ import annotations

import os
import shutil
import subprocess
import time
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from sudoo.config import live
from sudoo.instances import imports
from sudoo.projects import odoosh_ssh as ssh
from sudoo.storage import storage

pytestmark = pytest.mark.skipif(
    os.environ.get("ODOOSH_SSH_CONTAINER") != "1" or shutil.which("docker") is None,
    reason="needs Docker and ODOOSH_SSH_CONTAINER=1",
)
PROJECT = "p-ssh-container"
ADDRESS = "12345678@acme-shop-staging-12345678.dev.odoo.com"
PORT = "22722"


def _docker(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", *args], capture_output=True, text=True, timeout=600, check=False
    )  # noqa: S603, S607


def _runner() -> ssh.Runner:
    return ssh.Runner(options=("HostName=127.0.0.1", f"Port={PORT}"))


@pytest.fixture(scope="module")
def build() -> Iterator[None]:
    here = Path(__file__).parent / "docker" / "odoosh_ssh"
    assert _docker("build", "-t", "sudoo-fake-odoosh-build", str(here)).returncode == 0
    yield
    _docker("rm", "-f", "sudoo-fake-odoosh-build-run")


def _start(public_key: str) -> None:
    _docker("rm", "-f", "sudoo-fake-odoosh-build-run")
    done = _docker("run", "-d", "--name", "sudoo-fake-odoosh-build-run", "-p", f"127.0.0.1:{PORT}:22",
                   "-e", f"PUBKEY={public_key}", "sudoo-fake-odoosh-build")  # fmt: skip
    assert done.returncode == 0, done.stderr
    for _ in range(90):  # postgres and sshd take a moment
        if _docker("exec", "sudoo-fake-odoosh-build-run", "pgrep", "sshd").returncode == 0:
            time.sleep(1)
            return
        time.sleep(1)
    raise AssertionError("the fake build did not start")


@pytest.fixture
def project(app: Any, build: None) -> Iterator[str]:
    live.change({"odoosh_ssh_enabled": True, "odoosh_ssh_min_seconds_between_pulls": 0})
    ssh.accept_notice(PROJECT, "admin1")
    key = ssh.make_key(PROJECT, "admin1")
    ssh.set_address(PROJECT, "staging", ADDRESS, "admin1")
    _start(key["public"])
    yield PROJECT
    live.change({"odoosh_ssh_enabled": False, "odoosh_ssh_min_seconds_between_pulls": 60})
    storage().delete(ssh.COLLECTION, PROJECT)


def test_connect_pins_the_host_key_and_pull_makes_a_usable_backup(project: str) -> None:
    answer = ssh.test_connection(project, "staging", "admin1", _runner())
    assert answer["ok"], answer
    assert answer["database"] == "shop_db" and answer["version"] == "18.0.1.3"
    assert (answer["fingerprint"] or "").startswith("SHA256:")
    done = ssh.pull(project, "staging", "holder-c", "admin1", _runner())
    with zipfile.ZipFile(imports.data_path(done["id"])) as archive:
        assert {"dump.sql", "manifest.json", "filestore/ab/abcdef0123"} <= set(archive.namelist())
        dump = archive.read("dump.sql").decode()
    assert "CREATE TABLE public.note" in dump and "OWNER TO" not in dump  # plain SQL, no owner
    imports.remove(done["id"])


def test_a_changed_host_key_and_a_wrong_key_are_refused(project: str) -> None:
    assert ssh.test_connection(project, "staging", "admin1", _runner())["ok"]
    _start(ssh.state(project)["public"])  # a new container: a new host key, the pinned one no longer matches
    refused = ssh.test_connection(project, "staging", "admin1", _runner())
    assert refused["ok"] is False and "refused or timed out" in refused["detail"]
    other = ssh.state(project)
    ssh._change(
        project, lambda doc: doc.update(known_hosts="") or doc["branches"]["staging"].pop("known_hosts", None)
    )  # noqa: SLF001
    ssh._change(project, lambda doc: doc.update(public=other["public"]))  # noqa: SLF001
    _start("ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOtherOtherOtherOtherOtherOtherOtherOtherOther x")
    assert ssh.test_connection(project, "staging", "admin1", _runner())["ok"] is False
