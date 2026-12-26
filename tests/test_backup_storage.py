"""Backup storage (backup_storage/, web/v1/backup_storage.py): copies of backups kept on other storage through
destination plugins (group sudoo.backups; built in: a mounted folder), encrypted by the panel before they leave it
(the key in the vault), checked by SHA-256, sent within a bandwidth limit, with plain errors when the destination is
full or cannot be reached, and restored through the usual restore. Every destination here is a local double: a
folder, or a fake plugin in memory; no real S3, SFTP or cloud service is reached."""

from __future__ import annotations

import errno
import hashlib
import io
import json
import os
import shutil
import struct
import time
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient
from sudoo_plugin_sdk.plugins import BackupDestination, StoredBackup
from tests.test_project_roles import PASSWORD, _grant, _person

from sudoo import backup_storage, entitlements, projects
from sudoo.backup_storage import base, local, sealed
from sudoo.config import live, settings
from sudoo.core import audit, jobs
from sudoo.core.jobs import Job, JobError
from sudoo.instances import backups, operations, store
from sudoo.projects import access, elevation
from sudoo.storage import storage

Client = tuple[FlaskClient, dict[str, str]]
FILE = "bst-shop__bst_shop__20261116-000000__daily.zip"


def _zip(folder: Path, name: str = FILE, size: int = 3000) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("dump.sql", os.urandom(size).hex())
        archive.writestr("manifest.json", '{"version": "18.0", "instance": "bst-shop"}')
    return path


class Memory:
    """A destination plugin as the SDK describes it (BackupDestination), keeping its files in memory; `fail` makes
    every call raise that error."""

    name = "memory"
    label = "Memory"

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.fail: BaseException | None = None
        self.bandwidth_limit = 0

    def _check(self) -> None:
        if self.fail is not None:
            raise self.fail

    def upload(self, local: Path, name: str) -> None:
        self._check()
        self.files[name] = local.read_bytes()

    def list(self, prefix: str = "") -> list[StoredBackup]:
        self._check()
        return [StoredBackup(n, len(d), time.time()) for n, d in self.files.items() if n.startswith(prefix)]

    def download(self, name: str, local: Path) -> None:
        self._check()
        if name not in self.files:
            raise FileNotFoundError(name)
        local.write_bytes(self.files[name])

    def delete(self, name: str) -> bool:
        self._check()
        return self.files.pop(name, None) is not None


@pytest.fixture
def memory(monkeypatch: pytest.MonkeyPatch) -> Memory:
    made = Memory()
    real = backup_storage.destination
    monkeypatch.setattr(backup_storage, "destination", lambda name: made if name == "memory" else real(name))
    return made


@pytest.fixture
def nas(tmp_path: Path) -> Iterator[Path]:
    folder = tmp_path / "nas"
    folder.mkdir()
    live.change({"backup_storage": "local", "backup_storage_local_path": str(folder)})
    yield folder


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    yield
    shutil.rmtree(settings.backups_dir, ignore_errors=True)
    shutil.rmtree(store.folder("bst-shop"), ignore_errors=True)
    live.change(dict.fromkeys(live.overrides()))


# ---------------------------------------------------------------- encryption


def test_sealing_round_trips_and_needs_the_key() -> None:
    key = os.urandom(32)
    plain = os.urandom(10_000)
    out = io.BytesIO()
    sealed.seal(io.BytesIO(plain), out, key, FILE, chunk=4096)
    assert plain not in out.getvalue() and out.getvalue().startswith(sealed.MAGIC)
    back = io.BytesIO()
    sealed.unseal(io.BytesIO(out.getvalue()), back, key, FILE)
    assert back.getvalue() == plain
    with pytest.raises(sealed.SealError):
        sealed.unseal(io.BytesIO(out.getvalue()), io.BytesIO(), os.urandom(32), FILE)


def test_a_changed_or_cut_sealed_file_is_refused() -> None:
    key = os.urandom(32)
    out = io.BytesIO()
    sealed.seal(io.BytesIO(os.urandom(9000)), out, key, FILE, chunk=4096)
    data = out.getvalue()
    changed = bytearray(data)
    changed[len(data) // 2] ^= 1
    for broken in (bytes(changed), data[: len(data) - 100], data[:-4200], data + b"more", b"not sealed at all"):
        with pytest.raises(sealed.SealError):
            sealed.unseal(io.BytesIO(broken), io.BytesIO(), key, FILE)
    for wrong in (b"x" * 16 + data[16:], data[:10]):
        with pytest.raises(sealed.SealError, match="not an encrypted copy"):
            sealed.unseal(io.BytesIO(wrong), io.BytesIO(), key, FILE)
    with pytest.raises(sealed.SealError, match="incomplete"):
        sealed.unseal(io.BytesIO(data[:16]), io.BytesIO(), key, FILE)
    with pytest.raises(sealed.SealError, match="damaged"):
        sealed.unseal(io.BytesIO(data[:16] + b"\x00\x00\x00\x05\x01" + b"x" * 5), io.BytesIO(), key, FILE)
    with pytest.raises(sealed.SealError, match="damaged"):
        sealed.unseal(io.BytesIO(data[:16] + b"\x00\x00\x00\x40\x07" + b"x" * 64), io.BytesIO(), key, FILE)
    with pytest.raises(sealed.SealError, match="after its end"):
        sealed.unseal(io.BytesIO(data + b"x"), io.BytesIO(), key, FILE)
    with pytest.raises(sealed.SealError, match="changed"):
        sealed.unseal(io.BytesIO(bytes(changed)), io.BytesIO(), key, FILE)


def test_an_encrypted_copy_opens_only_under_the_name_of_its_backup() -> None:
    key, out = os.urandom(32), io.BytesIO()
    sealed.seal(io.BytesIO(b"monday"), out, key, FILE)
    with pytest.raises(sealed.SealError, match="another file"):
        sealed.unseal(io.BytesIO(out.getvalue()), io.BytesIO(), key, FILE.replace("20261116", "20261117"))


def test_an_empty_file_seals_too() -> None:
    key = os.urandom(32)
    out, back = io.BytesIO(), io.BytesIO()
    sealed.seal(io.BytesIO(b""), out, key, FILE)
    sealed.unseal(io.BytesIO(out.getvalue()), back, key, FILE)
    assert back.getvalue() == b""


def test_the_key_is_kept_in_the_vault_and_stays_the_same() -> None:
    first = backup_storage.key()
    assert len(first) == 32 and backup_storage.key() == first
    stored = backup_storage.storage().get(backup_storage.COLLECTION, "key") or {}
    assert stored["key"].startswith("enc:v1:")


# ---------------------------------------------------------------- the bandwidth limit


def test_copying_within_a_bandwidth_limit_waits_between_pieces() -> None:
    clock = [0.0]
    waited: list[float] = []

    def sleep(seconds: float) -> None:
        waited.append(seconds)
        clock[0] += seconds

    out = io.BytesIO()
    base.throttled_copy(io.BytesIO(b"x" * 4000), out, 1000, chunk=1000, clock=lambda: clock[0], sleep=sleep)
    assert out.getvalue() == b"x" * 4000
    assert sum(waited) == pytest.approx(4.0)
    waited.clear()
    base.throttled_copy(io.BytesIO(b"x" * 4000), io.BytesIO(), 0, chunk=1000, clock=lambda: clock[0], sleep=sleep)
    assert waited == []  # no limit


# ---------------------------------------------------------------- the mounted folder


def test_a_mounted_folder_stores_lists_fetches_and_deletes(tmp_path: Path) -> None:
    folder = tmp_path / "nas"
    folder.mkdir()
    made = local.LocalFolder(folder)
    assert isinstance(made, BackupDestination)
    source = _zip(tmp_path / "src")
    made.upload(source, FILE)
    assert [(c.name, c.size) for c in made.list()] == [(FILE, source.stat().st_size)]
    assert made.list("other") == []
    made.download(FILE, tmp_path / "back.zip")
    assert (tmp_path / "back.zip").read_bytes() == source.read_bytes()
    assert made.delete(FILE) and not made.delete(FILE)
    assert made.list() == []


def test_a_missing_folder_is_unreachable_and_a_full_one_says_so(tmp_path: Path, monkeypatch: Any) -> None:
    source = _zip(tmp_path / "src")
    with pytest.raises(base.DestinationUnreachable, match="mounted"):
        local.LocalFolder(tmp_path / "gone").upload(source, FILE)
    with pytest.raises(base.DestinationUnreachable, match="BACKUP_STORAGE_LOCAL_PATH"):
        local.LocalFolder(None).list()
    folder = tmp_path / "nas"
    folder.mkdir()

    def full(*_: Any, **__: Any) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(base, "throttled_copy", full)
    with pytest.raises(base.DestinationFull, match="full"):
        local.LocalFolder(folder).upload(source, FILE)
    assert list(folder.iterdir()) == []  # no half-written file left


def test_a_folder_refuses_names_that_leave_it(tmp_path: Path) -> None:
    made = local.LocalFolder(tmp_path)
    for name in ("../x.zip", "a/b.zip", "", ".hidden"):
        with pytest.raises(base.DestinationError):
            made.delete(name)


# ---------------------------------------------------------------- errors in plain words


def test_errors_of_any_destination_are_told_plainly() -> None:
    message = str(base.plain_error(ConnectionRefusedError(), "S3"))
    assert "S3 could not be reached: ConnectionRefusedError" in message and "this server can connect" in message
    assert str(base.plain_error(KeyError("k" * 300), "S3")).startswith("S3: KeyError: ")
    assert len(str(base.plain_error(ValueError("v" * 300), "S3"))) == len("S3: ValueError: ") + 200
    assert isinstance(base.plain_error(OSError(errno.ENOSPC, "x"), "S3"), base.DestinationFull)
    assert isinstance(base.plain_error(OSError(errno.EDQUOT, "x"), "S3"), base.DestinationFull)
    assert isinstance(base.plain_error(ConnectionRefusedError(), "S3"), base.DestinationUnreachable)
    assert isinstance(base.plain_error(TimeoutError(), "S3"), base.DestinationUnreachable)
    unreachable = base.DestinationUnreachable("down")
    assert base.plain_error(unreachable, "S3") is unreachable
    other = base.plain_error(ValueError("odd"), "S3")
    assert type(other) is base.DestinationError and "S3" in str(other) and "odd" in str(other)


# ---------------------------------------------------------------- copies, checksums, fetching


def test_a_copy_is_encrypted_with_a_checksum_beside_it(nas: Path) -> None:
    source = _zip(settings.backups_dir)
    result = backup_storage.put("local", source)
    assert result["stored"] == FILE + ".sealed" and result["encrypted"] is True
    stored = (nas / (FILE + ".sealed")).read_bytes()
    assert not stored.startswith(b"PK") and source.read_bytes() not in stored
    assert (nas / (FILE + ".sealed.sha256")).read_text().split()[0] == result["sha256"]
    found = backup_storage.copies("local")
    assert [(c["file"], c["instance"], c["kind"], c["encrypted"]) for c in found] == [(FILE, "bst-shop", "daily", True)]
    assert backup_storage.verify("local", FILE)["sha256"] == result["sha256"]
    back = settings.backups_dir / "back.zip"
    backup_storage.fetch("local", FILE, back)
    assert back.read_bytes() == source.read_bytes()


def test_without_encryption_the_copy_is_the_backup_itself(nas: Path) -> None:
    live.change({"backup_storage_encrypt": False})
    source = _zip(settings.backups_dir)
    result = backup_storage.put("local", source)
    assert result["stored"] == FILE and (nas / FILE).read_bytes() == source.read_bytes()
    assert backup_storage.copies("local")[0]["encrypted"] is False
    back = settings.backups_dir / "back.zip"
    backup_storage.fetch("local", FILE, back)
    assert back.read_bytes() == source.read_bytes()


def test_a_copy_changed_at_the_destination_fails_its_checksum(nas: Path) -> None:
    source = _zip(settings.backups_dir)
    backup_storage.put("local", source)
    target = nas / (FILE + ".sealed")
    data = bytearray(target.read_bytes())
    data[100] ^= 1
    target.write_bytes(bytes(data))
    with pytest.raises(base.DestinationError, match="checksum"):
        backup_storage.verify("local", FILE)
    back = settings.backups_dir / "back.zip"
    with pytest.raises(base.DestinationError, match="checksum"):
        backup_storage.fetch("local", FILE, back)
    assert not back.exists() and not list(settings.backups_dir.glob("*.part"))


def _checksum(path: Path) -> None:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    path.with_name(path.name + ".sha256").write_text(f"{digest}  {path.name}\n")


def test_a_copy_is_checked_against_what_the_panel_recorded(nas: Path) -> None:
    source = _zip(settings.backups_dir)
    backup_storage.put("local", source)
    stored = nas / (FILE + ".sealed")
    kept = stored.read_bytes()
    # another file, with a checksum beside it that fits
    stored.write_bytes(kept + b"more")
    _checksum(stored)
    with pytest.raises(base.DestinationError, match="does not match its checksum"):
        backup_storage.verify("local", FILE)
    # the same backup, not encrypted
    stored.unlink()
    shutil.copyfile(source, nas / FILE)
    _checksum(nas / FILE)
    with pytest.raises(base.DestinationError, match="not the one the panel stored"):
        backup_storage.verify("local", FILE)
    # what the panel stored is used, whatever lies beside it
    stored.write_bytes(kept)
    (nas / (FILE + ".sealed.sha256")).unlink()
    assert backup_storage.verify("local", FILE)["ok"] is True


def test_a_copy_from_before_the_record_is_restored_with_a_notice(
    nas: Path, admin: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Copies encrypted before their name was part of it, or not encrypted, with only the checksum beside them."""
    _instance()
    source = _zip(settings.backups_dir)
    content = source.read_bytes()
    with monkeypatch.context() as earlier:
        earlier.setattr(sealed, "MAGIC", sealed.MAGIC_UNNAMED)
        earlier.setattr(sealed, "_aad", lambda magic, name, index, last: magic + struct.pack(">IB", index, int(last)))
        result = backup_storage.put("local", source)
    assert (nas / result["stored"]).read_bytes().startswith(b"SUDOOBK1")
    storage().change(
        backup_storage.COLLECTION,
        f"origin:local:{FILE}",
        lambda doc: {k: v for k, v in (doc or {}).items() if k not in ("sha256", "encrypted")},
    )
    client, headers = admin
    checked = client.post(f"/api/v1/backup-storage/local/copies/{FILE}/verify", headers=headers).get_json()["data"]
    assert checked["ok"] is True and "before the panel kept its own record" in checked["notice"]
    source.unlink()
    seen: list[bytes] = []
    monkeypatch.setattr(
        operations, "restore", lambda job, name, file: seen.append((settings.backups_dir / file).read_bytes())
    )
    job = Job("bst-shop", "Restore", "restore", "t")
    backup_storage.restore_from(job, "bst-shop", "local", FILE)
    assert seen == [content]
    assert [note["level"] for note in job.notes] == ["warning"]


def test_a_missing_copy_is_told(nas: Path) -> None:
    with pytest.raises(base.DestinationError, match="no copy"):
        backup_storage.verify("local", FILE)


def test_deleting_a_copy_removes_its_checksum_too(nas: Path) -> None:
    backup_storage.put("local", _zip(settings.backups_dir))
    assert backup_storage.delete("local", FILE)
    assert list(nas.iterdir()) == [] and not backup_storage.delete("local", FILE)


def test_testing_a_destination_writes_reads_and_removes_a_small_file(nas: Path) -> None:
    steps = backup_storage.test("local")
    assert steps == ["write", "list", "read", "delete"] and list(nas.iterdir()) == []
    shutil.rmtree(nas)
    with pytest.raises(base.DestinationUnreachable):
        backup_storage.test("local")


def test_a_plugin_destination_gets_the_bandwidth_limit_and_its_errors_are_plain(memory: Memory) -> None:
    live.change({"backup_storage": "memory", "backup_storage_bandwidth_kbps": 256})
    source = _zip(settings.backups_dir)
    backup_storage.put("memory", source)
    assert memory.bandwidth_limit == 256 * 1024
    assert set(memory.files) == {FILE + ".sealed", FILE + ".sealed.sha256"}
    memory.fail = OSError(errno.ENOSPC, "quota")
    with pytest.raises(base.DestinationFull):
        backup_storage.put("memory", source)
    memory.fail = ConnectionError("refused")
    with pytest.raises(base.DestinationUnreachable):
        backup_storage.copies("memory")


def test_an_unknown_destination_is_refused() -> None:
    with pytest.raises(base.DestinationError, match="nowhere"):
        backup_storage.destination("nowhere")


# ---------------------------------------------------------------- copying new backups


def test_new_backups_of_the_chosen_kinds_are_copied_and_recorded(nas: Path) -> None:
    source = _zip(settings.backups_dir)
    assert backup_storage.copy_now("bst-shop", "before-update", [source]) == []  # not a kind that is copied
    done = backup_storage.copy_now("bst-shop", "daily", [source])
    assert [(d["destination"], d["ok"]) for d in done] == [("local", True)]
    last = backup_storage.last("local") or {}
    assert {k: last.get(k) for k in ("ok", "file", "instance", "error", "reason")} == {
        "ok": True, "file": FILE, "instance": "bst-shop", "error": None, "reason": None}  # fmt: skip
    assert abs(float(last["at"]) - time.time()) < 60
    entry = next(e for e in audit.latest(10) if e.get("event") == "backup copied")
    assert (entry["user"], entry.get("instance"), entry["ok"]) == ("system", "bst-shop", True)
    assert entry["detail"] == f"local: {FILE}" and not entry.get("ip")


def test_a_failed_copy_is_recorded_with_its_reason(nas: Path) -> None:
    source = _zip(settings.backups_dir)
    shutil.rmtree(nas)
    done = backup_storage.copy_now("bst-shop", "daily", [source])
    assert done[0]["ok"] is False and "mounted" in done[0]["error"]
    assert backup_storage.last("local")["reason"] == "unreachable"
    entry = next(e for e in audit.latest(10) if e.get("event") == "backup copy failed")
    assert (entry["user"], entry.get("instance"), entry["ok"]) == ("system", "bst-shop", False)
    assert entry["detail"].startswith(f"local: {FILE}: ") and "mounted" in entry["detail"]


def test_copies_go_to_every_destination_and_old_ones_expire_after(nas: Path, memory: Memory) -> None:
    live.change({"backup_storage": "local, memory", "backup_storage_keep_days": 10})
    assert backup_storage.configured() == ["local", "memory"]
    older = _zip(settings.backups_dir, "bst-shop__bst_shop__20260901-000000__daily.zip")
    backup_storage.put("local", older)
    for path in nas.iterdir():
        os.utime(path, (time.time() - 40 * 86400,) * 2)
    done = backup_storage.copy_now("bst-shop", "daily", [_zip(settings.backups_dir)])
    assert [d["destination"] for d in done] == ["local", "memory"]
    assert [c["file"] for c in backup_storage.copies("local")] == [FILE]  # the old copy expired after the new one
    assert backup_storage.label("local") == "A mounted folder (NAS)" and backup_storage.label("nowhere") == "nowhere"


def test_the_verify_answer_and_the_reasons() -> None:
    assert backup_storage.reason(base.DestinationFull("x")) == "full"
    assert backup_storage.reason(base.DestinationUnreachable("x")) == "unreachable"
    assert backup_storage.reason(base.DestinationError("x")) == "error"


def test_verify_says_what_it_checked(nas: Path) -> None:
    source = _zip(settings.backups_dir)
    stored = backup_storage.put("local", source)
    assert backup_storage.verify("local", FILE) == {"ok": True, "file": FILE, "size": source.stat().st_size,
                                                    "sha256": stored["sha256"]}  # fmt: skip


def test_a_destination_that_loses_or_changes_the_test_file_fails_its_test(memory: Memory, monkeypatch: Any) -> None:
    live.change({"backup_storage": "memory"})
    listing = memory.list
    memory.list = lambda prefix="": []  # type: ignore[method-assign]
    with pytest.raises(base.DestinationError, match="does not list it"):
        backup_storage.test("memory")
    memory.list = listing  # type: ignore[method-assign]
    real = memory.download
    monkeypatch.setattr(memory, "download", lambda name, local: (real(name, local), local.write_bytes(b"other")))
    with pytest.raises(base.DestinationError, match="another file"):
        backup_storage.test("memory")


def test_nothing_is_copied_without_the_plan_feature(nas: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    current = entitlements.current()
    plain = entitlements.Current({**current.values, "features": {}}, "hub", linked=True, account_name="t")
    monkeypatch.setattr(entitlements, "current", lambda: plain)
    assert backup_storage.copy_now("bst-shop", "daily", [_zip(settings.backups_dir)]) == []
    assert list(nas.iterdir()) == []


def test_old_copies_go_after_the_days_kept_but_never_the_newest_of_an_instance(nas: Path) -> None:
    live.change({"backup_storage_keep_days": 10})
    old = _zip(settings.backups_dir, "bst-shop__bst_shop__20261001-000000__daily.zip")
    older = _zip(settings.backups_dir, "bst-shop__bst_shop__20260901-000000__daily.zip")
    for path in (old, older):
        backup_storage.put("local", path)
    for path in nas.iterdir():
        os.utime(path, (time.time() - 40 * 86400,) * 2)
    os.utime(nas / (old.name + ".sealed"), (time.time() - 20 * 86400,) * 2)
    assert backup_storage.expire("local") == [older.name]  # the newest stays, however old
    assert [c["file"] for c in backup_storage.copies("local")] == [old.name]
    live.change({"backup_storage_keep_days": 0})
    assert backup_storage.expire("local") == []


# ---------------------------------------------------------------- restoring from a destination


def test_restoring_fetches_the_copy_then_runs_the_usual_restore(nas: Path, monkeypatch: Any) -> None:
    _instance()
    source = _zip(settings.backups_dir)
    content = source.read_bytes()
    backup_storage.put("local", source)
    source.unlink()
    seen: list[tuple[str, str | None, bytes]] = []

    def usual(job: Job, name: str, file_name: str | None = None) -> None:
        seen.append((name, file_name, (settings.backups_dir / str(file_name)).read_bytes()))

    monkeypatch.setattr(operations, "restore", usual)
    backup_storage.restore_from(Job("bst-shop", "Restore", "restore", "t"), "bst-shop", "local", FILE)
    assert seen == [("bst-shop", FILE, content)]
    assert not (settings.backups_dir / FILE).exists()  # the fetched file was only for the restore


def test_a_backup_still_here_is_restored_without_fetching(nas: Path, monkeypatch: Any) -> None:
    _instance()
    source = _zip(settings.backups_dir)
    monkeypatch.setattr(operations, "restore", lambda job, name, file_name=None: None)
    monkeypatch.setattr(backup_storage, "fetch", lambda *a: pytest.fail("fetched"))
    backup_storage.restore_from(Job("bst-shop", "Restore", "restore", "t"), "bst-shop", "local", FILE)
    assert source.exists()


def test_a_copy_that_fails_its_check_is_never_restored(nas: Path, monkeypatch: Any) -> None:
    backup_storage.put("local", _zip(settings.backups_dir))
    (settings.backups_dir / FILE).unlink()
    target = nas / (FILE + ".sealed")
    target.write_bytes(target.read_bytes()[:-10])
    monkeypatch.setattr(operations, "restore", lambda *a, **k: pytest.fail("restored"))
    with pytest.raises(JobError, match="checksum"):
        backup_storage.restore_from(Job("bst-shop", "Restore", "restore", "t"), "bst-shop", "local", FILE)


# ---------------------------------------------------------------- the API


def _instance(name: str = "bst-shop") -> None:
    folder = store.folder(name)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "docker-compose.yml").write_text("services: {}\n")
    store.write_env(
        name,
        {"ODOO_VERSION": "18.0", "EDITION": "community", "DB_NAME": "bst_shop", "STAGE": "development",
         "GIT_BRANCH": "main", "GATEWAY_PORT": 39500, "ODOO_PORT": 39501, "AUTO_UPDATE": "true",
         "AUTO_UPGRADE": "true", "AUTO_PAUSE": "false", "DELETE_AFTER_DAYS": "30",
         "CREATED_AT": int(time.time() - 86400)},
    )  # fmt: skip


def test_the_api_lists_tests_verifies_and_deletes_copies(admin: Client, nas: Path) -> None:
    client, headers = admin
    _instance()
    backup_storage.put("local", _zip(settings.backups_dir))
    data = client.get("/api/v1/backup-storage", headers=headers).get_json()["data"]
    assert data["entitled"] is True and data["encrypt"] is True
    assert [d["name"] for d in data["destinations"]] == ["local"] and "local" in data["available"]
    answer = client.post("/api/v1/backup-storage/local/test", headers=headers)
    assert answer.status_code == 200 and answer.get_json()["data"]["ok"] is True
    copies = client.get("/api/v1/backup-storage/local/copies?instance=bst-shop", headers=headers).get_json()["data"]
    assert [c["file"] for c in copies] == [FILE]
    answer = client.post(f"/api/v1/backup-storage/local/copies/{FILE}/verify", headers=headers)
    assert answer.status_code == 200 and answer.get_json()["data"]["ok"] is True
    answer = client.delete(f"/api/v1/backup-storage/local/copies/{FILE}", headers=headers)
    assert answer.status_code == 409 and answer.get_json()["code"] == "backup_newest"  # the only copy of bst-shop
    newer = _zip(settings.backups_dir, FILE.replace("20261116", "20261117"))
    os.utime(settings.backups_dir / FILE, (time.time() - 3 * 86400,) * 2)
    backup_storage.delete("local", FILE)
    backup_storage.put("local", settings.backups_dir / FILE)  # taken three days ago
    backup_storage.put("local", newer)
    answer = client.delete(f"/api/v1/backup-storage/local/copies/{FILE}", headers=headers)
    assert answer.status_code == 204, answer.get_json()
    assert any(e.get("event") == "backup copy deleted" for e in audit.latest(10))
    assert client.get("/api/v1/backup-storage/other/copies", headers=headers).status_code == 404


def test_copies_follow_the_same_deletion_rules_as_backups(admin: Client, nas: Path) -> None:
    """The newest copy of an instance is kept, a copy younger than BACKUP_DELETE_PROTECT_HOURS is refused, and a
    production instance's copy needs "confirm_production" and a fresh "Confirm it's you" check."""
    from tests.credential_helpers import grant_fresh, unconfirmed

    client, headers = admin
    _instance()
    store.update_env("bst-shop", STAGE="production")
    names = [FILE.replace("20261116", day) for day in ("20261110", "20261111", "20261112")]
    for name, age_hours in zip(names, (72, 2, 1), strict=True):
        path = _zip(settings.backups_dir, name)
        os.utime(path, (time.time() - age_hours * 3600,) * 2)
        backup_storage.put("local", path)
    old, fresh, newest = names

    def delete(name: str, **body: Any) -> Any:
        return client.delete(f"/api/v1/backup-storage/local/copies/{name}", json=body or None, headers=headers)

    assert delete(newest, confirm_production=True).get_json()["code"] == "backup_newest"
    too_new = delete(fresh, confirm_production=True).get_json()
    assert too_new["code"] == "backup_too_new" and too_new["hours"] == 24
    assert delete(old).status_code == 400  # production: confirm it
    unconfirmed(client)
    assert delete(old, confirm_production=True).get_json()["code"] == "confirm_required"
    grant_fresh(client, "admin1")
    assert delete(old, confirm_production=True).status_code == 204
    assert [c["file"] for c in backup_storage.copies("local")] == [newest, fresh]
    listed = {c["file"]: c for c in client.get("/api/v1/backup-storage/local/copies").get_json()["data"]}
    assert listed[newest]["delete_refusal"]["code"] == "backup_newest" and listed[newest]["production"] is True


def test_a_failing_test_says_why(admin: Client, nas: Path) -> None:
    client, headers = admin
    shutil.rmtree(nas)
    data = client.post("/api/v1/backup-storage/local/test", headers=headers).get_json()["data"]
    assert data["ok"] is False and data["reason"] == "unreachable" and "mounted" in data["error"]


def test_the_api_needs_the_plan_feature(admin: Client, nas: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client, headers = admin
    current = entitlements.current()
    plain = entitlements.Current({**current.values, "features": {}}, "hub", linked=True, account_name="t")
    monkeypatch.setattr(entitlements, "current", lambda: plain)
    assert client.get("/api/v1/backup-storage", headers=headers).get_json()["data"]["entitled"] is False
    assert client.post("/api/v1/backup-storage/local/test", headers=headers).status_code == 403
    assert client.get("/api/v1/backup-storage/local/copies", headers=headers).status_code == 403


def test_restore_from_storage_is_an_instance_action(admin: Client, nas: Path, monkeypatch: Any) -> None:
    client, headers = admin
    _instance()
    backup_storage.put("local", _zip(settings.backups_dir))
    (settings.backups_dir / FILE).unlink()
    started: list[tuple[Any, tuple[Any, ...]]] = []

    def fake_start(instance: str, action: str, kind: str, fn: Any, *args: Any, **_: Any) -> jobs.Job:
        started.append((fn, args))
        return jobs.Job(instance, action, kind, "admin1")

    monkeypatch.setattr(jobs, "start", fake_start)
    url = "/api/v1/instances/bst-shop/actions/restore-from-storage"
    answer = client.post(url, json={"destination": "local", "file": FILE}, headers=headers)
    assert answer.status_code == 202, answer.get_json()
    assert started == [(backup_storage.restore_from, ("bst-shop", "local", FILE, False))]
    assert client.post(url, json={"destination": "other", "file": FILE}, headers=headers).status_code == 400
    assert client.post(url, json={"destination": "local", "file": "../x"}, headers=headers).status_code == 400


def test_storage_settings_need_the_offsite_right(admin: Client) -> None:
    from sudoo import config

    assert "backup_storage_local_path" in config.OFFSITE_SETTINGS or "backup_storage_local_path" in (
        config.BACKUP_STORAGE_SETTINGS
    )
    assert set(config.BACKUP_STORAGE_SETTINGS) <= set(config.EDITABLE)
    assert backups.FILE_RE.match(FILE)


# ---------------------------------------------------------------- the copy's own project


def _project(name: str) -> dict[str, Any]:
    made = projects.create(repository=f"Acme/{name}-{time.time_ns()}", odoo_version="18.0", edition="community",
                           origin="linked", user="admin1")  # fmt: skip
    return projects.change(made["id"], lambda p: {**p, "access": {**p["access"], "model": "project_roles"},
                                                  "branches": {"main": {"stage": "production"}}}) or made  # fmt: skip


@pytest.fixture
def two_projects() -> Iterator[tuple[dict[str, Any], dict[str, Any]]]:
    access.forget_restrictions()
    made = _project("scope-a"), _project("scope-b")
    yield made
    for project in made:
        projects.remove(project["id"])
    live.change(dict.fromkeys(live.overrides()))
    elevation.forget_cache()
    access.forget_restrictions()


def _instance_in(project: dict[str, Any], name: str = "bst-shop") -> None:
    folder = store.folder(name)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "docker-compose.yml").write_text("services: {}\n")
    store.write_env(name, {"ODOO_VERSION": "18.0", "EDITION": "community", "DB_NAME": "bst_shop",
                           "STAGE": "production", "GIT_BRANCH": "main", "PROJECT": project["id"],
                           "CREATED_AT": int(time.time() - 86400)})  # fmt: skip


def test_a_copy_is_deleted_only_with_the_right_in_its_own_project(
    app: Flask, nas: Path, two_projects: tuple[dict[str, Any], dict[str, Any]]
) -> None:
    from conftest import sign_in

    mine, theirs = two_projects
    _instance_in(theirs)
    store.update_env("bst-shop", CREATED_AT=int(time.time() - 10 * 86400))
    old = _zip(settings.backups_dir)
    os.utime(old, (time.time() - 3 * 86400,) * 2)  # not its newest, nor too new: the deletion rules allow it
    backup_storage.put("local", old)
    backup_storage.put("local", _zip(settings.backups_dir, FILE.replace("20261116", "20261117")))
    user = _person("member")
    _grant(mine, user["name"], "admin")
    _grant(theirs, user["name"], "maintainer")
    client, headers = sign_in(app, user["name"], PASSWORD)
    url = f"/api/v1/backup-storage/local/copies/{FILE}"
    assert client.delete(url, headers=headers).status_code in (403, 404)
    assert FILE in [c["file"] for c in backup_storage.copies("local", "bst-shop")]
    _grant(theirs, user["name"], "admin")
    answer = client.delete(url, json={"confirm_production": True}, headers=headers)  # a production instance's copy
    assert answer.status_code == 204, answer.get_json()


# ---------------------------------------------------------------- a deleted instance's copies


OLD = "bst-shop__bst_shop__20260101-000000__daily.zip"


@pytest.fixture
def deleted_in_restricted_project() -> Iterator[tuple[dict[str, Any], dict[str, Any]]]:
    """A copy taken from an instance of a project restricted to admin1 (its manifest records the instance id, the
    project and the branch); that instance and its local backup are gone since, and a new instance of the same name
    exists in another, open project."""
    secret = projects.create(repository=f"Acme/Secret-{time.time_ns()}", odoo_version="18.0", edition="community",
                             origin="linked", user="t")  # fmt: skip
    open_ = projects.create(repository=f"Acme/Open-{time.time_ns()}", odoo_version="18.0", edition="community",
                            origin="linked", user="t")  # fmt: skip
    path = settings.backups_dir / OLD
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("dump.sql", "-- the restricted project's data\n")
        archive.writestr("manifest.json", f'{{"version": "18.0", "instance": "bst-shop", "instance_id": "id-old", '
                                          f'"project": "{secret["id"]}", "branch": "main"}}')  # fmt: skip
    os.utime(path, (time.time() - 30 * 86400,) * 2)
    backup_storage.put("local", path)
    path.unlink()
    projects.change(secret["id"], lambda p: {**p, "access": {"mode": "restricted",
                    "grants": [{"type": "user", "id": "admin1", "level": "admin"}]}})  # fmt: skip
    access.forget_restrictions()
    _instance("bst-shop")
    store.update_env("bst-shop", PROJECT=open_["id"], INSTANCE_ID="id-new")
    yield secret, open_
    for project in (secret, open_):
        projects.remove(project["id"])
    access.forget_restrictions()


def _outsider(app: Flask) -> Client:
    """An administrator shut out of the restricted project, who manages the open one."""
    from conftest import sign_in

    user = _person("admin")
    return sign_in(app, user["name"], PASSWORD)


def test_a_new_instance_of_the_same_name_does_not_show_a_deleted_instances_copies(
    app: Flask, admin: Client, nas: Path, deleted_in_restricted_project: Any
) -> None:
    client, headers = _outsider(app)
    listed = client.get("/api/v1/backup-storage/local/copies", headers=headers).get_json()["data"]
    assert OLD not in [c["file"] for c in listed]
    assert client.post(f"/api/v1/backup-storage/local/copies/{OLD}/verify", headers=headers).status_code == 404
    # those the restricted project lets in still see it
    client, headers = admin
    listed = client.get("/api/v1/backup-storage/local/copies", headers=headers).get_json()["data"]
    assert OLD in [c["file"] for c in listed]


def test_a_new_instance_of_the_same_name_cannot_delete_a_deleted_instances_copies(
    app: Flask, nas: Path, deleted_in_restricted_project: Any
) -> None:
    client, headers = _outsider(app)
    assert client.delete(f"/api/v1/backup-storage/local/copies/{OLD}", headers=headers).status_code == 404
    assert OLD in [c["file"] for c in backup_storage.copies("local")]


def test_a_new_instance_of_the_same_name_cannot_restore_a_deleted_instances_copy(
    app: Flask, nas: Path, deleted_in_restricted_project: Any, monkeypatch: Any
) -> None:
    client, headers = _outsider(app)
    started: list[tuple[Any, tuple[Any, ...]]] = []

    def fake_start(instance: str, action: str, kind: str, fn: Any, *args: Any, **_: Any) -> jobs.Job:
        started.append((fn, args))
        return jobs.Job(instance, action, kind, "t")

    monkeypatch.setattr(jobs, "start", fake_start)
    url = "/api/v1/instances/bst-shop/actions/restore-from-storage"
    answer = client.post(url, json={"destination": "local", "file": OLD, "confirm": True}, headers=headers)
    assert answer.status_code == 404, answer.get_json()
    assert started == []


def test_restoring_never_loads_another_instances_copy_unless_it_was_allowed_as_one(
    nas: Path, deleted_in_restricted_project: Any, monkeypatch: Any
) -> None:
    monkeypatch.setattr(operations, "restore", lambda *a, **k: pytest.fail("restored"))
    with pytest.raises(JobError, match="no such copy"):
        backup_storage.restore_from(Job("bst-shop", "Restore", "restore", "t"), "bst-shop", "local", OLD)
    assert not (settings.backups_dir / OLD).exists()


def test_a_deleted_production_instances_copy_stays_productions(
    app: Flask, nas: Path, two_projects: tuple[dict[str, Any], dict[str, Any]]
) -> None:
    """Its branch is deleted too: a developer, who may use backups of development, does not get production's data."""
    from conftest import sign_in

    project, _ = two_projects
    settings.backups_dir.mkdir(parents=True, exist_ok=True)
    names = {}
    for day, stage in enumerate(("production", "development", None), start=1):
        name = names[stage] = f"bst-gone__bst_gone__2026010{day}-000000__deletion.zip"
        about = {"version": "18.0", "instance": "bst-gone", "instance_id": "id-gone", "project": project["id"],
                 "branch": "gone", **({"stage": stage} if stage else {})}  # fmt: skip
        with zipfile.ZipFile(settings.backups_dir / name, "w") as archive:
            archive.writestr("dump.sql", "-- data\n")
            archive.writestr("manifest.json", json.dumps(about))
        backup_storage.put("local", settings.backups_dir / name)
        assert backup_storage.origin("local", name)["stage"] == stage
    user = _person("member")
    _grant(project, user["name"], "developer")
    _instance_in(project, "bst-dev")
    store.update_env("bst-dev", STAGE="development", GIT_BRANCH="dev")
    projects.change(project["id"], lambda p: {**p, "branches": {**p["branches"], "dev": {"stage": "development"}}})
    client, headers = sign_in(app, user["name"], PASSWORD)

    def shown(url: str) -> set[str]:
        return {b["file"] for b in client.get(url).get_json()["data"] if b["instance"] == "bst-gone"}

    def usable() -> tuple[set[str], set[str]]:
        return shown("/api/v1/backups"), shown("/api/v1/backup-storage/local/copies")

    try:
        assert usable() == ({names["development"]}, {names["development"]})
        for stage in ("production", None):  # nobody knows what an older backup of a deleted branch holds
            file = names[stage]
            copy = f"/api/v1/backup-storage/local/copies/{file}"
            answers = {
                "download": client.get(f"/api/v1/backups/{file}"),
                "delete": client.delete(f"/api/v1/backups/{file}", json={}, headers=headers),
                "delete copy": client.delete(copy, json={}, headers=headers),
                "verify copy": client.post(f"{copy}/verify", headers=headers),
                "restore": client.post("/api/v1/instances/bst-dev/actions/restore", json={"backup": file, "file": file},
                                       headers=headers),
                "restore copy": client.post("/api/v1/instances/bst-dev/actions/restore-from-storage",
                                            json={"destination": "local", "file": file}, headers=headers),
            }  # fmt: skip
            assert {k: a.status_code for k, a in answers.items() if a.status_code not in (403, 404)} == {}
            assert (settings.backups_dir / file).exists() and file in {
                c["file"] for c in backup_storage.copies("local", "bst-gone")
            }
        _grant(project, user["name"], "admin")
        assert usable() == (set(names.values()), set(names.values()))
    finally:
        shutil.rmtree(store.folder("bst-dev"), ignore_errors=True)
        for name in names.values():
            (settings.backups_dir / name).unlink(missing_ok=True)
