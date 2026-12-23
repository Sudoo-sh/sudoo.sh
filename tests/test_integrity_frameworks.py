"""The integrity check knows no application (instances/integrity.py): an instance of the sample framework
(tests/sample_framework.py) is hardened, recorded and checked like an Odoo one, a record of an earlier release is read as
it is, and no framework can be given more than its rules and the panel's own ceiling allow."""

from __future__ import annotations

import dataclasses
import json
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from tests.sample_framework import SampleFramework, sample

from sudoo import frameworks
from sudoo.core.jobs import Job, JobError
from sudoo.engines import compose
from sudoo.frameworks.base import Mount, ServiceSet
from sudoo.instances import integrity, store

NAME = "plainweb"
RECORD = Path(__file__).parent / "golden" / "engines" / "record.json"  # written by the release before frameworks
IMAGE = "sha256:" + "c" * 64
DIGEST = "sample@sha256:" + "d" * 64


@pytest.fixture(autouse=True)
def instance(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setitem(frameworks._REGISTRY._made, "sample", sample())
    monkeypatch.setattr(integrity, "isolated_networks", lambda: True)
    monkeypatch.setattr(integrity, "_image", lambda reference: {"Id": IMAGE, "RepoDigests": [DIGEST]})
    monkeypatch.setattr(integrity, "_container_image", lambda container: "")
    monkeypatch.setattr(integrity, "_connector_name", lambda name: None)
    (store.folder(NAME) / "settings").mkdir(parents=True)
    store.write_env(NAME, {"FRAMEWORK": "sample", "SAMPLE_VERSION": "1.0", "SAMPLE_PORT": 28800, "GATEWAY_PORT": 8800})
    _settings().write_text("{}")
    yield
    shutil.rmtree(store.folder(NAME), ignore_errors=True)
    integrity.forget(NAME)


def _settings() -> Path:
    return store.folder(NAME) / "settings" / "sample.json"


def _apply() -> dict[str, Any]:
    integrity.apply(Job(NAME, "Test", "test", "tests"), NAME)
    found = integrity.record(NAME)
    assert found is not None
    return found


def test_an_instance_of_another_framework_is_hardened_and_recorded() -> None:
    found = _apply()
    pinned = f"sample:1.0@{DIGEST.split('@')[1]}"
    assert found["inputs"] == {"SAMPLE_IMAGE_REF": pinned, "SAMPLE_PORT": "28800", "SAMPLE_OWNER": ""}
    assert store.read_env(NAME)["SAMPLE_IMAGE_REF"] == pinned and found["images"] == {"web": IMAGE}
    assert set(found["files"]) == {"docker-compose.yml", "settings/sample.json", ".env"} and found["conf"] == "{}"
    web = found["spec"]["services"]["web"]
    assert web["read_only"] is True and web["cap_drop"] == ["ALL"] and web["ports"] == ["127.0.0.1:28800:80"]
    assert not {key for key in store.read_env(NAME) if key.startswith(("ODOO", "DB_", "ENTERPRISE", "EDITION"))}


def test_its_own_files_and_containers_are_checked() -> None:
    kept = _apply()
    _settings().write_text('{"open": true}')
    texts = [(finding.part, finding.text) for finding in integrity.findings(NAME, {})]
    assert texts == [("files", "settings/sample.json was changed outside the panel"), ("web", "the sample was removed")]
    assert all(finding.restorable for finding in integrity.findings(NAME, {}))
    assert integrity.rewrite_if_changed(NAME) == ["settings/sample.json"] and _settings().read_text() == kept["conf"]


def test_a_changed_env_moves_neither_port_nor_image() -> None:
    before = _apply()
    store.update_env(NAME, SAMPLE_PORT="1", SAMPLE_IMAGE_REF="evil:latest")
    assert _apply()["hash"] == before["hash"] and store.read_env(NAME)["SAMPLE_PORT"] == "28800"


def test_a_framework_this_panel_lost_does_not_stop_the_checks(monkeypatch: pytest.MonkeyPatch) -> None:
    _apply()
    monkeypatch.delitem(frameworks._REGISTRY._made, "sample")
    with pytest.raises(frameworks.UnknownFramework):
        frameworks.of(NAME)
    assert [finding.text for finding in integrity.findings(NAME, {})] == ["web was removed"]


@pytest.mark.parametrize(
    "more",
    [
        {"capabilities": ("SYS_ADMIN",)},
        {"capabilities": ("CHOWN",)},
        {"mounts": (Mount("/srv/other", "/x", read_only=True),)},
        {"mounts": (Mount("/var/run/docker.sock", "/x", read_only=True),)},
        {"limits": {"command": ["sh"]}},
        {"name": "shell"},
    ],
)
def test_a_framework_cannot_ask_for_more_than_its_rules(monkeypatch: pytest.MonkeyPatch, more: dict[str, Any]) -> None:
    asked = SampleFramework.services

    def services(self: SampleFramework, name: str, values: Any) -> ServiceSet:
        found = asked(self, name, values)
        return ServiceSet((dataclasses.replace(found.services[0], **more),), found.networks)

    monkeypatch.setattr(SampleFramework, "services", services)
    with pytest.raises(compose.UnsafeCompose):
        _apply()
    assert integrity.record(NAME) is None and not (store.folder(NAME) / "docker-compose.yml").exists()


def test_rules_cannot_allow_what_reaches_beyond_the_container() -> None:
    values = {"SAMPLE_IMAGE_REF": "sample:1.0", "SAMPLE_PORT": "28800"}
    wanted = sample().services(NAME, values)
    greedy = ServiceSet((dataclasses.replace(wanted.services[0], capabilities=("SYS_ADMIN",)),), wanted.networks)
    rules = (dataclasses.replace(sample().rules[0], capabilities=("SYS_ADMIN",)),)
    spec = compose.document(NAME, greedy, isolated_network=True)
    with pytest.raises(compose.UnsafeCompose, match="capabilities"):
        compose.check(NAME, spec, rules, lambda source, target: False)


def test_a_framework_without_rules_gets_no_file() -> None:
    spec = compose.document(NAME, ServiceSet((), ()), isolated_network=True)
    with pytest.raises(compose.UnsafeCompose):
        compose.check(NAME, spec, (), lambda source, target: True)


def test_a_record_of_an_earlier_release_is_read_as_it_is() -> None:
    """The panel is updated while instances run: their records stay until each is started again."""
    old = json.loads(RECORD.read_text().replace("goldie", NAME))
    folder = store.folder(NAME)
    store.write_env(NAME, {"ODOO_VERSION": "18.0", "GATEWAY_PORT": 8800})  # no FRAMEWORK: Odoo
    (folder / "config").mkdir()
    for relative, text in (("docker-compose.yml", old["compose"]), ("config/odoo.conf", old["conf"])):
        (folder / relative).write_text(text)
    old["files"] = {relative: integrity._sha(folder / relative) for relative in old["files"]}
    integrity.storage().put(integrity.COLLECTION, NAME, old)
    integrity.protect(NAME, old["inputs"]["ODOO_USER"])
    found = {(finding.part, finding.text) for finding in integrity.findings(NAME, {})}
    assert found == {("odoo", "Odoo was removed"), ("db", "the database server was removed")}
    assert integrity.inputs(NAME) == old["inputs"]
    (folder / "config" / "odoo.conf").write_text("changed")
    assert integrity.rewrite_if_changed(NAME) == ["config/odoo.conf"]
    assert (folder / "config" / "odoo.conf").read_text() == old["conf"]


def test_an_image_built_here_is_neither_downloaded_nor_replaced(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(SampleFramework, "built_image", "SAMPLE_IMAGE_REF")
    monkeypatch.setattr(SampleFramework, "images", lambda self, version: ())
    monkeypatch.setattr(integrity, "ensure_image", lambda *args: pytest.fail("downloaded"))
    store.update_env(NAME, SAMPLE_IMAGE_REF="built-here:1")
    job = Job(NAME, "Test", "test", "tests")
    assert integrity.pin_images(job, NAME, pull=True) == {"SAMPLE_IMAGE_REF": "built-here:1"}
    _apply()
    store.update_env(NAME, SAMPLE_IMAGE_REF="evil:latest")  # by hand
    assert integrity.pin_images(job, NAME, pull=True) == {"SAMPLE_IMAGE_REF": "built-here:1"}
    monkeypatch.setattr(integrity, "_image", lambda reference: None)
    with pytest.raises(JobError, match="not on this server"):
        integrity.pin_images(job, NAME, pull=False)


def test_without_a_record_the_instance_s_own_containers_are_no_strangers(monkeypatch: pytest.MonkeyPatch) -> None:
    """The panel stops strangers, so an instance from before the record must never be one to itself."""
    there = {
        name: {"Config": {"Labels": {"sh.sudoo.instance": "bare"}}, "State": {"Running": True}}
        for name in ("odoo-bare-odoo-1", "odoo-bare-db-1", "pretender")
    }
    monkeypatch.setattr(integrity, "record", lambda name: None)
    assert integrity._strangers("bare", there, None) == ["pretender"]
    monkeypatch.setattr(integrity, "_framework", lambda name: None)  # nor can anyone tell what it runs
    assert integrity._strangers("bare", there, None) == []
