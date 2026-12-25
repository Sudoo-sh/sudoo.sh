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
from sudoo.frameworks.base import Health, Mount, Service, ServiceRules, ServiceSet
from sudoo.instances import built_code, integrity, operations, store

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


def test_docker_is_asked_what_it_can_do_only_for_a_service_that_wants_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """How often a service is asked while it starts reaches the file of an instance; one without it, as Odoo's
    services, keeps the file it had, and with it its containers."""
    asked, services = [], SampleFramework.services
    rules = SampleFramework.rules.fget(sample())  # type: ignore[attr-defined]
    monkeypatch.setattr(integrity, "start_intervals", lambda: not asked.append(NAME))
    before = _apply()
    assert not asked and "healthcheck" not in before["spec"]["services"]["web"]

    def with_health(self: SampleFramework, name: str, values: Any) -> ServiceSet:
        found = services(self, name, values)
        health = Health(("ask",), starting_every=1)
        return ServiceSet((dataclasses.replace(found.services[0], health=health),), found.networks)

    monkeypatch.setattr(SampleFramework, "services", with_health)
    monkeypatch.setattr(SampleFramework, "rules", (dataclasses.replace(rules[0], health=("ask",)),))
    found = _apply()
    assert asked and found["spec"]["services"]["web"]["healthcheck"]["start_interval"] == "1s"
    assert found["hash"] != before["hash"]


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


class ThreeServices(SampleFramework):
    """`web` talks to `app`, which keeps its data in `db`; `side` talks to nobody."""

    order = {"db": (), "app": ("db",), "web": ("app",), "side": ()}

    @property
    def rules(self) -> tuple[ServiceRules, ...]:
        published = super().rules[0]
        return tuple(dataclasses.replace(published, name=name, published=name == "web") for name in self.order)

    def services(self, name: str, values: Any) -> ServiceSet:
        web = super().services(name, values)
        others = (Service(n, web.services[0].image, ("default",), after=a) for n, a in self.order.items() if n != "web")
        return ServiceSet((*others, dataclasses.replace(web.services[0], after=self.order["web"])), web.networks)


@pytest.mark.parametrize(
    ("built", "changed", "again"),
    [
        ("", "app", ["app"]),
        ("SAMPLE_IMAGE_REF", "app", ["app", "web"]),  # web would keep the address app had
        ("SAMPLE_IMAGE_REF", "db", ["app", "db", "web"]),
        ("SAMPLE_IMAGE_REF", "side", ["side"]),
        ("SAMPLE_IMAGE_REF", "files", ["app", "db", "side", "web"]),
    ],
)
def test_a_repair_recreates_what_changed(
    monkeypatch: pytest.MonkeyPatch, built: str, changed: str, again: list[str]
) -> None:
    framework = ThreeServices(sample().settings)
    monkeypatch.setitem(frameworks._REGISTRY._made, "sample", framework)
    _apply()
    monkeypatch.setattr(ThreeServices, "built_image", built)
    found = [[integrity.Finding(changed, f"{changed} differs")], []]
    commands: list[list[str]] = []
    did: list[str] = []
    monkeypatch.setattr(integrity, "findings", lambda name: found.pop(0))
    monkeypatch.setattr(integrity, "stop_strangers", lambda job, name: [])
    monkeypatch.setattr(Job, "run", lambda self, command, **more: commands.append(command))
    monkeypatch.setattr(operations.backups, "create", lambda *args: did.append("backup") or [])
    monkeypatch.setattr(operations, "_wait_until_ready", lambda job, name: did.append("wait"))
    monkeypatch.setattr(built_code, "wait", lambda job, name: did.append("wait built"))
    operations.repair(Job(NAME, "Test", "test", "tests"), NAME)
    [command] = commands
    assert command[command.index("--remove-orphans") + 1 :] == again
    assert did == (["backup"] if changed == "db" else []) + ["wait built" if built else "wait"]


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
