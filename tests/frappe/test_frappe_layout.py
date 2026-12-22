"""The services of a Frappe instance and the Compose file made from them."""

from __future__ import annotations

from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from sudoo.config import STAGES, Settings
from sudoo.frameworks.frappe.layout import SECRET_KEYS, Layout, compose, layout, project

IMAGE = "sudoo-frappe-apps:0123"
GB = 1024**3


def made(stage: str, outgoing: bool | None = None, **settings: Any) -> Layout:
    return layout(Settings(**settings), stage, IMAGE, outgoing=outgoing)


def document(stage: str, **settings: Any) -> dict[str, Any]:
    config = Settings(**settings)
    result: dict[str, Any] = yaml.safe_load(compose("shop", layout(config, stage, IMAGE), config))
    return result


def test_frappe_is_off() -> None:
    assert Settings().frappe_enabled is False


def test_the_services_of_each_stage() -> None:
    common = {"db", "cache", "queue", "setup", "web", "live", "proxy"}
    assert set(made("development").names) == common | {"worker"}
    assert set(made("staging").names) == common | {"worker"}
    assert set(made("production").names) == common | {"worker-short", "worker-long", "scheduler"}


@pytest.mark.parametrize("stage", STAGES)
def test_timed_jobs_run_where_the_setting_says(stage: str) -> None:
    for on in (True, False):
        assert ("scheduler" in made(stage, **{f"frappe_scheduler_{stage}": on}).names) is on


@pytest.mark.parametrize("stage", STAGES)
def test_every_queue_has_a_worker(stage: str) -> None:
    for kind in ("one", "split"):
        services = made(stage, **{f"frappe_workers_{stage}": kind}).services
        queues = {queue for one in services if one.name.startswith("worker") for queue in one.command[-1].split(",")}
        assert queues == {"short", "default", "long"}


@pytest.mark.parametrize("stage", STAGES)
def test_a_service_starts_after_what_it_needs(stage: str) -> None:
    seen: set[str] = set()
    for service in made(stage).services:
        assert set(service.after) <= seen
        seen.add(service.name)
    assert [one.name for one in made(stage).services if one.role == "web"] == ["proxy"]


@pytest.mark.parametrize(("stage", "most"), [("development", 1.5), ("staging", 2.5), ("production", 4)])
def test_the_memory_of_all_services_stays_within_the_stage(stage: str, most: float) -> None:
    assert made(stage).memory <= most * GB
    for service in made(stage).services:
        assert service.memory != "0"


def test_the_sizes_are_settings() -> None:
    services = made(
        "production", frappe_memory_production="web=2GB", frappe_web_workers_production=6, frappe_cpu_production=3,
        frappe_database_buffer_mb_production=512, frappe_database_image="mariadb:12.3",
    )  # fmt: skip
    assert services["web"].memory == "2g"
    assert services["db"].memory == "1536m"  # not named: as before
    assert services["web"].environment["GUNICORN_WORKERS"] == "6"
    assert "--innodb-buffer-pool-size=512M" in services["db"].command
    assert (services["db"].image, services["db"].cpu) == ("mariadb:12.3", 3)


@pytest.mark.parametrize(
    "wrong",
    [{"frappe_memory_staging": "web"}, {"frappe_memory_staging": "odoo=1g"}, {"frappe_memory_staging": "web=0"},
     {"frappe_memory_staging": "web=1m"}, {"frappe_versions": "14"}, {"frappe_versions": ""},
     {"frappe_staging_keep": "everything"}, {"frappe_recipe_repository": "https://a:b@example.com/x"}],
)  # fmt: skip
def test_wrong_settings_are_refused(wrong: dict[str, str]) -> None:
    with pytest.raises(ValidationError):
        Settings(**wrong)  # type: ignore[arg-type]


@pytest.mark.parametrize("stage", STAGES)
def test_nothing_is_published_and_every_container_is_limited(stage: str) -> None:
    result = document(stage)
    assert result["name"] == project("shop") == "frappe-shop"
    for name, service in result["services"].items():
        assert "ports" not in service, name
        assert "privileged" not in service, name
        assert service["mem_limit"] and service["cpus"] and service["pids_limit"], name
        assert service["cap_drop"] == ["ALL"], name
        assert service["security_opt"] == ["no-new-privileges:true"], name
        assert service["networks"] == ["instance"], name
        assert not any(volume.startswith(("/", ".")) for volume in service.get("volumes", [])), name
    assert result["services"]["setup"]["restart"] == "no"


def test_no_password_is_written_and_a_missing_one_stops_the_start() -> None:
    environment = document("production")["services"]["db"]["environment"]
    assert environment["MARIADB_ROOT_PASSWORD"].startswith("${FRAPPE_DB_ROOT_PASSWORD:?")
    assert SECRET_KEYS == ("FRAPPE_DB_ROOT_PASSWORD",)


def test_only_a_staging_copy_has_no_way_out() -> None:
    assert document("staging")["networks"]["instance"]["internal"] is True
    assert document("staging", frappe_staging_outgoing=True)["networks"]["instance"]["internal"] is False
    assert document("production")["networks"]["instance"]["internal"] is False
    assert made("staging", outgoing=False, frappe_staging_outgoing=True).outgoing is False


def test_compose_does_not_read_a_dollar_in_a_command_as_a_variable() -> None:
    config = Settings(frappe_cache_image="valkey/valkey:8.1-alpine")
    text = compose("shop", layout(config, "production", IMAGE), config)
    assert text.count("${") == 1  # the password of the database


def test_services_wait_for_health_or_for_the_end_of_the_setup() -> None:
    services = document("production")["services"]
    assert services["setup"]["depends_on"]["db"] == {"condition": "service_healthy"}
    assert services["web"]["depends_on"]["setup"] == {"condition": "service_completed_successfully"}
    assert services["proxy"]["depends_on"]["web"] == {"condition": "service_healthy"}


def test_an_unknown_stage_is_refused() -> None:
    with pytest.raises(ValueError):
        made("test")
