"""Moving from Odoo.sh over SSH (projects/odoosh_ssh.py): the key, the branch address, the test, the pull into a backup
zip and its limits. The SSH connection is a fake runner that plays the build: no network, no Odoo.sh."""

from __future__ import annotations

import io
import json
import tarfile
import time
import zipfile
from collections.abc import Iterator
from typing import Any, BinaryIO

import pytest

from sudoo.config import live
from sudoo.core import audit
from sudoo.instances import imports
from sudoo.projects import odoosh_ssh as ssh
from sudoo.storage import storage

ADDRESS = "12345678@acme-shop-staging-12345678.dev.odoo.com"
HOSTS = "[host]:22 ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFakeFakeFakeFakeFakeFakeFakeFakeFakeFakeFake\n"


def _tar(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
        link = tarfile.TarInfo("shop_db/link")
        link.type = tarfile.SYMTYPE
        link.linkname = "/etc/passwd"
        archive.addfile(link)
    return buffer.getvalue()


class Build(ssh.Runner):
    """Plays a build: answers the fixed commands, records them, can drop the connection or refuse."""

    def __init__(self) -> None:
        self.commands: list[str] = []
        self.drops = 0
        self.refuse = False
        self.dump = b"-- dump\nCREATE TABLE t();\n"
        self.files = {
            "shop_db/ab/abcdef": b"one",
            "shop_db/cd/cdef01": b"two",
            "other_db/x": b"no",
            "shop_db/../evil": b"x",
        }

    def run(self, target: ssh.Target, command: str, sink: BinaryIO, deadline: float, max_bytes: int) -> ssh.Result:
        self.commands.append(command)
        if self.refuse:
            return ssh.Result(255, "Permission denied", "")
        if command == ssh.COMMANDS["dump"] and self.drops:
            self.drops -= 1
            sink.write(b"-- half")
            return ssh.Result(255, "connection closed", HOSTS)
        if command == ssh.COMMANDS["database"]:
            out = b"shop_db\n"
        elif command == ssh.COMMANDS["version"]:
            out = b"18.0.1.3\n"
        elif command == ssh.COMMANDS["dump"]:
            out = self.dump
        else:
            out = _tar(self.files)
        if len(out) > max_bytes:
            raise ssh.LimitExceeded("The data is larger than the limit set for this move.")
        sink.write(out)
        return ssh.Result(0, "", HOSTS)


@pytest.fixture
def on(app: Any) -> Iterator[str]:
    live.change(
        {"odoosh_ssh_enabled": True, "odoosh_ssh_min_seconds_between_pulls": 0, "odoosh_ssh_retry_pause_seconds": 1}
    )
    yield "p-ssh"
    live.change(
        {"odoosh_ssh_enabled": False, "odoosh_ssh_min_seconds_between_pulls": 60, "odoosh_ssh_retry_pause_seconds": 15,
         "odoosh_ssh_max_gb": 20, "odoosh_ssh_retries": 2}
    )  # fmt: skip
    storage().delete(ssh.COLLECTION, "p-ssh")


def _ready(project: str) -> None:
    ssh.accept_notice(project, "admin1")
    ssh.make_key(project, "admin1")
    ssh.set_address(project, "staging", ADDRESS, "admin1")


def test_it_is_off_by_default_and_nothing_works_until_it_is_turned_on(app: Any) -> None:
    assert ssh.enabled() is False
    with pytest.raises(ssh.SshError, match="is off") as off:
        ssh.make_key("p-ssh", "admin1")
    assert off.value.status == 403


def test_the_key_is_made_once_and_the_private_half_is_never_shown(on: str) -> None:
    ssh.accept_notice(on, "admin1")
    first = ssh.make_key(on, "admin1")
    assert first["public"].startswith("ssh-ed25519 ") and first["public"].endswith(f" {on}")
    assert ssh.make_key(on, "admin1")["public"] == first["public"]
    shown = json.dumps(ssh.public_view(on))
    assert "PRIVATE" not in shown and first["key"] not in shown and '"key"' not in shown
    assert "PRIVATE KEY" not in json.dumps(storage().get(ssh.COLLECTION, on))  # stored encrypted


@pytest.mark.parametrize(
    "bad",
    ["", "root@evil.example.com", "12345678@x.dev.odoo.com; rm -rf /", "12345678@x.dev.odoo.com -o ProxyCommand=id",
     "-oProxyCommand=id@x.odoo.com", "1234@x.odoo.com.evil.com", "abc@x.dev.odoo.com"],
)  # fmt: skip
def test_only_an_odoo_sh_address_is_taken(on: str, bad: str) -> None:
    with pytest.raises(ssh.SshError) as refused:
        ssh.set_address(on, "staging", bad, "admin1")
    assert refused.value.status == 400


def test_the_address_may_be_pasted_with_ssh_in_front_and_a_new_one_forgets_the_pinned_host_key(on: str) -> None:
    ssh.set_address(on, "staging", f"ssh {ADDRESS}", "admin1")
    assert ssh.state(on)["branches"]["staging"]["address"] == ADDRESS
    ssh._change(
        on, lambda doc: doc["branches"]["staging"].update(known_hosts=HOSTS, fingerprint="SHA256:abc")
    )  # noqa: SLF001
    ssh.set_address(on, "staging", ADDRESS, "admin1")
    assert ssh.state(on)["branches"]["staging"]["known_hosts"] == HOSTS  # the same address keeps it
    ssh.set_address(on, "staging", "12345679@acme-shop-staging-12345679.dev.odoo.com", "admin1")
    assert "known_hosts" not in ssh.state(on)["branches"]["staging"]  # a rebuild: new build, new pin


def test_the_notice_the_key_and_the_address_come_first(on: str) -> None:
    with pytest.raises(ssh.SshError, match="notice"):
        ssh.test_connection(on, "staging", "admin1", Build())
    ssh.accept_notice(on, "admin1")
    with pytest.raises(ssh.SshError, match="key"):
        ssh.test_connection(on, "staging", "admin1", Build())
    ssh.make_key(on, "admin1")
    with pytest.raises(ssh.SshError, match="address"):
        ssh.test_connection(on, "staging", "admin1", Build())


def test_the_test_runs_only_the_two_read_commands_and_shows_the_database_and_version(on: str) -> None:
    _ready(on)
    build = Build()
    answer = ssh.test_connection(on, "staging", "admin1", build)
    assert answer["ok"] and answer["database"] == "shop_db" and answer["version"] == "18.0.1.3"
    assert build.commands == [ssh.COMMANDS["database"], ssh.COMMANDS["version"]]
    assert (
        ssh.state(on)["branches"]["staging"]["known_hosts"] == HOSTS and ssh.state(on)["branches"]["staging"]["tested"]
    )
    assert audit.search({"event": "odoo.sh ssh: connection tested"})[0]


def test_a_refusal_is_explained_without_guessing_the_cause(on: str) -> None:
    _ready(on)
    build = Build()
    build.refuse = True
    answer = ssh.test_connection(on, "staging", "admin1", build)
    assert answer["ok"] is False and "allowed yet" in answer["detail"] and "rebuilt" in answer["detail"]


def test_a_pull_makes_an_odoo_backup_zip_with_a_manifest_and_stores_it_as_an_upload(on: str) -> None:
    _ready(on)
    build = Build()
    lines: list[str] = []
    done = ssh.pull(on, "staging", "holder-1", "admin1", build, lines.append)
    assert done["complete"] and done["file_name"] == "shop_db.zip"
    assert build.commands[-2:] == [ssh.COMMANDS["dump"], "tar -C ~/data/filestore -cf - shop_db"]
    meta = imports.get(done["id"], "holder-1", "admin1")
    assert meta is not None
    with zipfile.ZipFile(imports.data_path(done["id"])) as archive:
        names = sorted(archive.namelist())
        assert names == ["dump.sql", "filestore/ab/abcdef", "filestore/cd/cdef01", "manifest.json"]  # no links, no ..
        assert archive.read("dump.sql") == build.dump
        manifest = json.loads(archive.read("manifest.json"))
    assert manifest["version"] == "18.0.1.3" and manifest["db_name"] == "shop_db" and manifest["filestore_files"] == 2
    assert "Taking the database dump" in lines
    assert audit.search({"event": "odoo.sh ssh: pull finished"})[0]
    imports.remove(done["id"])


def test_a_dropped_connection_starts_the_dump_again_and_gives_up_after_the_retries(on: str) -> None:
    _ready(on)
    build = Build()
    build.drops = 1
    done = ssh.pull(on, "staging", "holder-1", "admin1", build)
    assert build.commands.count(ssh.COMMANDS["dump"]) == 2 and done["complete"]
    imports.remove(done["id"])
    always = Build()
    always.drops = 99
    live.change({"odoosh_ssh_retries": 1})
    with pytest.raises(ssh.SshError, match="refused or timed out"):
        ssh.pull(on, "staging", "holder-1", "admin1", always)
    assert always.commands.count(ssh.COMMANDS["dump"]) == 2


def test_a_pull_over_the_size_limit_is_refused_and_leaves_no_upload(on: str) -> None:
    _ready(on)
    build = Build()
    build.dump = b"x" * 5000
    live.change({"odoosh_ssh_max_gb": 0.000001})  # about 1 KB
    before = len(list(imports.folder().iterdir()))
    with pytest.raises(ssh.SshError, match="larger than the limit") as refused:
        ssh.pull(on, "staging", "holder-1", "admin1", build)
    assert refused.value.status == 413 and len(list(imports.folder().iterdir())) == before


def test_pulls_of_one_project_keep_a_pause_between_them(on: str) -> None:
    _ready(on)
    live.change({"odoosh_ssh_min_seconds_between_pulls": 600})
    ssh._LAST.pop(on, None)  # noqa: SLF001
    first = ssh.pull(on, "staging", "holder-1", "admin1", Build())
    imports.remove(first["id"])
    with pytest.raises(ssh.SshError, match="Wait") as early:
        ssh.pull(on, "staging", "holder-1", "admin1", Build())
    assert early.value.status == 429


def test_the_real_runner_builds_a_locked_down_ssh_command(on: str, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[list[str]] = []

    class Proc:
        stdout = io.BytesIO(b"out")
        stderr = io.BytesIO(b"")

        def poll(self) -> int:
            return 0

        def wait(self) -> int:
            return 0

        def kill(self) -> None:
            return None

    def popen(argv: list[str], **kwargs: Any) -> Proc:
        seen.append(argv)
        return Proc()

    monkeypatch.setattr(ssh.subprocess, "Popen", popen)
    sink = io.BytesIO()
    ssh.Runner().run(ssh.Target(ADDRESS, "KEY", ""), ssh.COMMANDS["database"], sink, time.time() + 30, 1000)
    argv = " ".join(seen[0])
    assert sink.getvalue() == b"out"
    for needed in (
        "BatchMode=yes",
        "StrictHostKeyChecking=accept-new",
        "ForwardAgent=no",
        "ClearAllForwardings=yes",
        "IdentitiesOnly=yes",
    ):
        assert needed in argv
    assert seen[0][-3:] == ["--", ADDRESS, ssh.COMMANDS["database"]]
    with_pin = ssh.Target(ADDRESS, "KEY", HOSTS)
    ssh.Runner().run(with_pin, ssh.COMMANDS["database"], io.BytesIO(), time.time() + 30, 1000)
    assert "StrictHostKeyChecking=yes" in " ".join(seen[1])


# ---------------------------------------------------------------- the API


def test_the_routes_are_off_until_the_setting_is_on_and_never_show_the_private_key(admin: Any, app: Any) -> None:
    from sudoo import projects

    client, headers = admin
    created = projects.create(
        repository="Acme/Ssh2", odoo_version="18.0", edition="community", origin="linked", user="t"
    )
    base = f"/api/v1/projects/{created['id']}/odoosh-ssh"
    try:
        assert client.get(base, headers=headers).get_json()["data"]["enabled"] is False
        assert client.post(base + "/key", json={}, headers=headers).status_code == 403
        live.change({"odoosh_ssh_enabled": True})
        assert client.post(base + "/notice", json={}, headers=headers).status_code == 200
        made = client.post(base + "/key", json={}, headers=headers)
        assert made.status_code == 201 and made.get_json()["data"]["public_key"].startswith("ssh-ed25519 ")
        assert "PRIVATE" not in made.get_data(as_text=True)
        bad = client.put(base + "/branches/main", json={"address": "root@evil.example.com"}, headers=headers)
        assert bad.status_code == 400
        good = client.put(base + "/branches/main", json={"address": ADDRESS}, headers=headers)
        assert good.status_code == 200 and good.get_json()["data"]["branches"]["main"]["address"] == ADDRESS
        assert client.put(base + "/branches/-bad", json={"address": ADDRESS}, headers=headers).status_code == 404
        no_instance = client.post(base + "/branches/main/pull", json={"instance": "nope"}, headers=headers)
        assert no_instance.status_code == 400
        assert client.get(base + "/branches/main/pull", headers=headers).status_code == 404
        assert "commands" in client.get(base, headers=headers).get_json()["data"]
    finally:
        live.change({"odoosh_ssh_enabled": False})
        storage().delete(ssh.COLLECTION, str(created["id"]))
        projects.remove(str(created["id"]))


def test_a_signed_out_caller_is_refused(app: Any) -> None:
    assert app.test_client().get("/api/v1/projects/anything/odoosh-ssh").status_code in (401, 403)


def test_a_pull_in_the_background_reports_its_progress_and_its_upload(on: str) -> None:
    _ready(on)
    started = ssh.start_pull(on, "staging", "holder-1", "admin1", Build())
    assert started["state"] == "running"
    for _ in range(100):
        found = ssh.pull_status(on, "staging") or {}
        if found.get("state") != "running":
            break
        time.sleep(0.1)
    assert found["state"] == "done" and found["upload"]["complete"] and "Taking the database dump" in found["lines"]
    imports.remove(found["upload"]["id"])
    storage().delete(ssh.PULLS, f"{on}/staging")
