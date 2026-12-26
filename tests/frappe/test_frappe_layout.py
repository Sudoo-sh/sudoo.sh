"""The services of a Frappe instance, and what the engine's Compose file makes of them."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from sudoo.config import STAGES, Settings, memory_bytes
from sudoo.engines import compose
from sudoo.frameworks.base import Service, ServiceSet
from sudoo.frameworks.copies import COPY_OF
from sudoo.frameworks.frappe.layout import (
    CACHE_IMAGE,
    DB_IMAGE,
    IMAGE,
    PORT,
    RULES,
    SECRETS,
    layout,
    write_secrets,
)  # fmt: skip
from sudoo.instances import store

VALUES = {IMAGE: "sudoo-frappe-apps:0123", DB_IMAGE: "mariadb@sha256:1", CACHE_IMAGE: "valkey@sha256:2", PORT: "20017"}
CONFIG = Path("/srv/instances/shop/config")
GB = 1024**3


def made(stage: str, outgoing: bool | None = None, **settings: Any) -> ServiceSet:
    return layout(Settings(**settings), stage, VALUES, CONFIG, outgoing=outgoing)


def services(stage: str, **settings: Any) -> dict[str, Service]:
    return {one.name: one for one in made(stage, **settings).services}


def document(stage: str, **settings: Any) -> dict[str, Any]:
    return compose.document("shop", made(stage, **settings), isolated_network=False)


def test_frappe_is_off() -> None:
    assert Settings().frappe_enabled is False


def test_the_services_of_each_stage() -> None:
    common = {"db", "cache", "queue", "setup", "web", "live", "proxy"}
    assert set(services("development")) == common | {"worker"}
    assert set(services("staging")) == common | {"worker"}
    assert set(services("production")) == common | {"worker-short", "worker-long", "scheduler"}


@pytest.mark.parametrize("stage", STAGES)
def test_timed_jobs_run_where_the_setting_says(stage: str) -> None:
    for on in (True, False):
        assert ("scheduler" in services(stage, **{f"frappe_scheduler_{stage}": on})) is on


@pytest.mark.parametrize("stage", STAGES)
def test_every_queue_has_a_worker(stage: str) -> None:
    for kind in ("one", "split"):
        found = made(stage, **{f"frappe_workers_{stage}": kind}).services
        queues = {queue for one in found if one.name.startswith("worker") for queue in one.command[-1].split(",")}
        assert queues == {"short", "default", "long"}


@pytest.mark.parametrize("stage", STAGES)
def test_a_service_starts_after_what_it_needs(stage: str) -> None:
    seen: set[str] = set()
    for service in made(stage).services:
        assert set(service.after) <= seen
        seen.add(service.name)
    assert [one.name for one in made(stage).services if one.once] == ["setup"]


@pytest.mark.parametrize(("stage", "most"), [("development", 1.5), ("staging", 2.5), ("production", 4)])
def test_the_memory_of_all_services_stays_within_the_stage(stage: str, most: float) -> None:
    limits = [memory_bytes(one.limits["mem_limit"]) for one in made(stage).services if not one.once]
    assert all(limits) and sum(limits) <= most * GB


def test_the_sizes_are_settings() -> None:
    found = services(
        "production", frappe_memory_production="web=2GB", frappe_web_workers_production=6, frappe_cpu_production=3,
        frappe_database_buffer_mb_production=512,
    )  # fmt: skip
    assert found["web"].limits == {"mem_limit": "2g", "cpus": 3}
    assert found["db"].limits["mem_limit"] == "1536m"  # not named: as before
    assert found["web"].environment["GUNICORN_WORKERS"] == "6"
    assert (
        found["web"].environment["FRAPPE_STREAM_LOGGING"] == found["worker-short"].environment["FRAPPE_STREAM_LOGGING"]
    )
    assert "--innodb-buffer-pool-size=512M" in found["db"].command


def test_the_images_and_the_port_are_the_instances() -> None:
    found = services("staging")
    assert (found["db"].image, found["queue"].image) == (VALUES[DB_IMAGE], VALUES[CACHE_IMAGE])
    assert {one.image for one in found.values()} == {VALUES[IMAGE], VALUES[DB_IMAGE], VALUES[CACHE_IMAGE]}


@pytest.mark.parametrize(
    "wrong",
    [{"frappe_memory_staging": "web"}, {"frappe_memory_staging": "odoo=1g"}, {"frappe_memory_staging": "web=0"},
     {"frappe_memory_staging": "web=1m"}, {"frappe_versions": "14"}, {"frappe_versions": ""},
     {"frappe_staging_keep": "everything"}, {"frappe_recipe_repository": "https://a:b@example.com/x"},
     {"frappe_offered_apps": "erpnext=https://example.com/erpnext"}, {"frappe_offered_apps": ""},
     {"frappe_offered_apps": "frappe=https://a:b@example.com/x"}, {"frappe_offered_apps": "frappe=x,frappe=y"}],
)  # fmt: skip
def test_wrong_settings_are_refused(wrong: dict[str, str]) -> None:
    with pytest.raises(ValidationError):
        Settings(**wrong)  # type: ignore[arg-type]


@pytest.mark.parametrize("stage", STAGES)
def test_only_the_proxy_is_published(stage: str) -> None:
    ports = {name: one["ports"] for name, one in document(stage)["services"].items() if "ports" in one}
    assert ports == {"proxy": ["127.0.0.1:20017:8080"]}


def test_the_database_password_is_a_file_that_must_be_there() -> None:
    found = services("production")
    assert found["db"].environment["MARIADB_ROOT_PASSWORD_FILE"] == "/run/secrets/db-root-password"
    [secret] = [mount for mount in found["db"].mounts if mount.must_exist]
    assert (secret.source, secret.read_only) == (str(CONFIG / "db-root-password"), True)
    assert [name for name, one in document("production")["services"].items() if "secrets" in str(one)] == ["db"]


def test_secrets_are_random_private_and_made_once(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    write_secrets(tmp_path / "a")
    write_secrets(tmp_path / "b")
    for name in SECRETS:
        first = tmp_path / "a" / name
        assert first.stat().st_mode & 0o777 == 0o600
        text = first.read_text()
        assert len(text) >= 40 and text != (tmp_path / "b" / name).read_text()
        write_secrets(tmp_path / "a")
        assert first.read_text() == text


def test_only_a_staging_copy_has_no_way_out() -> None:
    closed = document("staging")
    assert closed["networks"] == {"instance": {"internal": True}, "visitors": {}}
    # a published port needs a network that is not internal; only the proxy is on it
    assert [name for name, one in closed["services"].items() if "visitors" in one["networks"]] == ["proxy"]
    for result in (document("staging", frappe_staging_outgoing=True), document("production")):
        assert result["networks"] == {"instance": {}}
    assert made("staging", outgoing=False, frappe_staging_outgoing=True).networks[0].internal


def networks(stage: str, values: dict[str, str], **settings: Any) -> list[tuple[str, bool]]:
    return [(one.name, one.internal) for one in layout(Settings(**settings), stage, VALUES | values, CONFIG).networks]


def test_a_copy_of_production_has_no_way_out_whatever_its_stage() -> None:
    copy, closed, opened = {COPY_OF: "shop"}, [("instance", True), ("visitors", False)], [("instance", False)]
    assert networks("development", copy) == networks("staging", copy) == closed
    assert networks("development", copy, frappe_staging_outgoing=True) == opened
    assert networks("production", copy) == opened
    assert networks("development", {}) == networks("development", {COPY_OF: ""}) == networks("production", {}) == opened


def test_services_wait_for_health_or_for_the_end_of_the_setup() -> None:
    found = document("production")["services"]
    assert found["setup"]["depends_on"]["db"] == {"condition": "service_healthy"}
    assert found["web"]["depends_on"]["setup"] == {"condition": "service_completed_successfully"}
    assert found["proxy"]["depends_on"]["web"] == {"condition": "service_healthy"}


def test_a_running_job_gets_time_to_end() -> None:
    assert {one.stop_seconds for name, one in services("production").items() if name.startswith("worker")} == {300}


def test_an_unknown_stage_is_refused() -> None:
    with pytest.raises(ValueError):
        made("test")


@pytest.mark.parametrize("workers", ["one", "split"])
@pytest.mark.parametrize("scheduler", [True, False])
@pytest.mark.parametrize("stage", STAGES)
def test_the_engine_accepts_every_form_and_nothing_beside_it(stage: str, workers: str, scheduler: bool) -> None:
    settings = Settings(**{f"frappe_workers_{stage}": workers, f"frappe_scheduler_{stage}": scheduler})
    found = layout(settings, stage, VALUES, store.folder("shop") / "config")
    spec = compose.document("shop", found, isolated_network=True, start_interval=True)
    assert spec["services"]["db"]["healthcheck"]["start_interval"] == "1s"
    compose.check("shop", spec, RULES, lambda source, target: False)
    for service, key, value in (
        ("web", "command", ["bash", "-c", "true"]), ("web", "ports", ["127.0.0.1:1:8000"]),
        ("proxy", "entrypoint", ["bash"]), ("setup", "command", ["-ec", "true"]), ("live", "cap_add", ["CHOWN"]),
    ):  # fmt: skip
        with pytest.raises(compose.UnsafeCompose):
            changed = {**spec, "services": {**spec["services"], service: {**spec["services"][service], key: value}}}
            compose.check("shop", changed, RULES, lambda source, target: False)


@pytest.mark.parametrize("stage", STAGES)
def test_only_the_setup_touches_the_shared_link_to_the_pages_files(stage: str) -> None:
    """The image's own start script makes it anew in every service: two at once, and one of them ended."""
    services = [service for service in made(stage).services if service.image == VALUES[IMAGE]]
    assert {"web", "live", "proxy", "setup"} <= {service.name for service in services}
    for service in services:
        assert service.entrypoint, f"{service.name} runs the image's own start script"
        assert ("sites/assets" in " ".join((*service.entrypoint, *service.command))) == (service.name == "setup")
        assert service.name in ("setup", "proxy") or "setup" in service.after  # `proxy` waits for `web`


@pytest.mark.parametrize("before", ["nothing", "right", "wrong", "folder"])
def test_the_setup_makes_the_link(tmp_path: Path, before: str) -> None:
    for folder in ("assets", "sites", "apps", "bin"):
        (tmp_path / folder).mkdir()
    link = tmp_path / "sites" / "assets"
    if before == "folder":
        link.mkdir()
    elif before != "nothing":
        link.symlink_to(tmp_path / ("assets" if before == "right" else "elsewhere"))
    made_at = link.lstat().st_ino if before == "right" else None
    (tmp_path / "bin" / "bench").write_text("#!/bin/sh\n")
    (tmp_path / "bin" / "bench").chmod(0o755)
    setup = next(service for service in made("staging").services if service.name == "setup")
    path = f"{tmp_path / 'bin'}:{os.environ['PATH']}"
    subprocess.run([*setup.entrypoint, *setup.command], cwd=tmp_path, env={"PATH": path}, check=True)
    assert link.readlink() == tmp_path / "assets"
    assert made_at in (None, link.lstat().st_ino)  # left alone while other services use it


def test_every_service_that_others_wait_for_is_asked_as_often_as_the_setting_says() -> None:
    for more, every in (({}, 1), ({"frappe_ready_check_seconds": 0}, 0)):
        found = [one for one in made("production", **more).services if one.health]
        assert {"db", "cache", "queue", "web", "proxy"} <= {one.name for one in found}
        assert {one.health.starting_every for one in found if one.health} == {every}


@pytest.mark.parametrize("before", [None, {}, {"db_host": "elsewhere", "db_port": "3306", "own": [1]}])
def test_the_setup_writes_where_the_services_are(tmp_path: Path, before: dict[str, Any] | None) -> None:
    """The same values, as numbers where they are numbers, as `bench set-config` wrote; what others wrote stays."""
    for folder in ("assets", "sites", "apps"):
        (tmp_path / folder).mkdir()
    file = tmp_path / "sites" / "common_site_config.json"
    if before is not None:
        file.write_text(json.dumps(before))
    setup = next(service for service in made("staging").services if service.name == "setup")

    def run() -> int:
        subprocess.run([*setup.entrypoint, *setup.command], cwd=tmp_path, check=True)
        return file.stat().st_ino

    first = run()
    assert json.loads(file.read_text()) == {**({"own": [1]} if before else {}), **{
        "db_host": "db", "db_port": 3306, "redis_cache": "redis://cache:6379", "redis_queue": "redis://queue:6379",
        "redis_socketio": "redis://queue:6379", "socketio_port": 9000, "webserver_host": "web", "webserver_port": 8000,
        "chromium_path": "/usr/lib/chromium/chromium-headless-shell",
    }}  # fmt: skip
    assert run() == first and not (tmp_path / "sites" / "common_site_config.json.new").exists()  # written once


def test_the_setup_stops_the_start_when_the_configuration_is_broken(tmp_path: Path) -> None:
    for folder in ("assets", "sites", "apps"):
        (tmp_path / folder).mkdir()
    (tmp_path / "sites" / "common_site_config.json").write_text("{broken")
    setup = next(service for service in made("staging").services if service.name == "setup")
    ran = subprocess.run([*setup.entrypoint, *setup.command], cwd=tmp_path, capture_output=True)
    assert ran.returncode and (tmp_path / "sites" / "common_site_config.json").read_text() == "{broken"


def test_a_command_gets_its_words_as_they_are() -> None:
    web = next(service for service in made("staging").services if service.name == "web")
    ran = subprocess.run([*web.entrypoint, "printf", "%s|", "a b", "$HOME", ""], capture_output=True, text=True)
    assert ran.stdout == "a b|$HOME||"
