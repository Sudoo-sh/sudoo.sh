"""The services of a Frappe instance and the Compose file made from them."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from sudoo.config import STAGES, Settings
from sudoo.frameworks.frappe.layout import PORT, SECRETS, Layout, compose, container, layout, project, write_secrets
from sudoo.instances import store

ENV = {PORT: "20017"}
IMAGE = "sudoo-frappe-apps:0123"
GB = 1024**3


def made(stage: str, outgoing: bool | None = None, **settings: Any) -> Layout:
    return layout(Settings(**settings), stage, IMAGE, outgoing=outgoing)


def document(stage: str, **settings: Any) -> dict[str, Any]:
    config = Settings(**settings)
    result: dict[str, Any] = yaml.safe_load(compose("shop", layout(config, stage, IMAGE), config, ENV))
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
def test_only_the_proxy_is_published_and_every_container_is_limited(stage: str) -> None:
    result = document(stage)
    assert result["services"]["proxy"].pop("ports") == ["127.0.0.1:20017:8080"]
    for name, service in result["services"].items():
        assert "ports" not in service, name
        assert "privileged" not in service, name
        assert service["mem_limit"] and service["cpus"] and service["pids_limit"], name
        assert service["cap_drop"] == ["ALL"], name
        assert service["security_opt"] == ["no-new-privileges:true"], name
        for volume in service.get("volumes", []):
            assert isinstance(volume, dict) or not volume.startswith(("/", ".")), name
    assert result["services"]["setup"]["restart"] == "no"


def test_the_names_are_the_engines() -> None:
    assert container("shop", "web") == store.container("shop", "web")
    assert container("shop", "web") == f"{project('shop')}-web-1"  # what Compose makes of the project's name
    result = document("production")
    assert result["name"] == project("shop")
    assert not [name for name, service in result["services"].items() if "container_name" in service]


def test_the_database_password_is_a_file_that_must_be_there() -> None:
    services = document("production")["services"]
    assert services["db"]["environment"]["MARIADB_ROOT_PASSWORD_FILE"] == "/run/secrets/db-root-password"
    assert services["db"]["volumes"][-1] == {
        "type": "bind", "source": "./config/db-root-password", "target": "/run/secrets/db-root-password",
        "read_only": True, "bind": {"create_host_path": False},
    }  # fmt: skip
    assert [name for name, one in services.items() if "secrets" in str(one)] == ["db"]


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
        assert result["networks"] == {"instance": {"internal": False}}
    assert made("staging", outgoing=False, frappe_staging_outgoing=True).outgoing is False


def test_compose_reads_nothing_from_the_env_file() -> None:
    config = Settings()
    assert "$" not in compose("shop", layout(config, "production", IMAGE), config, ENV)


def test_services_wait_for_health_or_for_the_end_of_the_setup() -> None:
    services = document("production")["services"]
    assert services["setup"]["depends_on"]["db"] == {"condition": "service_healthy"}
    assert services["web"]["depends_on"]["setup"] == {"condition": "service_completed_successfully"}
    assert services["proxy"]["depends_on"]["web"] == {"condition": "service_healthy"}


def test_an_unknown_stage_is_refused() -> None:
    with pytest.raises(ValueError):
        made("test")
