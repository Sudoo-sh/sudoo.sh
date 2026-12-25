"""An instance's services as data (frameworks/base.py ServiceSet) and the Compose document made from them
(engines/compose.py): every service is hardened, whatever a framework says. Odoo's own file is compared character by
character in test_engine_golden.py."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest
import yaml

from sudoo.config import settings
from sudoo.engines import compose
from sudoo.frameworks.base import Health, Mount, Network, Port, Service, ServiceRules, ServiceSet
from sudoo.instances import integrity, store

WEB = Service(
    "web", "sample:1.0@sha256:1", networks=("inside", "outside"), environment={"MODE": "live"},
    mounts=(Mount("files", "/srv/data"), Mount("/srv/instances/one/config", "/etc/sample", read_only=True)),
    ports=(Port(28001, 80), Port(28002, 81)), memory_folders=("/tmp",), after=("cache",), limits={"mem_limit": "1g"},
)  # fmt: skip
CACHE = Service("cache", "cache:8@sha256:2", networks=("inside",), capabilities=("SETUID",))
SET = ServiceSet((CACHE, WEB), (Network("inside", internal=True), Network("outside")))


def test_the_document_says_what_the_set_says() -> None:
    found = compose.document("one", SET, isolated_network=False)
    assert found["name"] == "odoo-one" and list(found["services"]) == ["cache", "web"]
    web = found["services"]["web"]
    assert web["volumes"] == ["files:/srv/data", "/srv/instances/one/config:/etc/sample:ro"]
    assert web["ports"] == ["127.0.0.1:28001:80", "127.0.0.1:28002:81"]
    assert (web["networks"], web["depends_on"]) == (["inside", "outside"], ["cache"])
    assert (web["environment"], web["tmpfs"], web["mem_limit"]) == ({"MODE": "live"}, ["/tmp"], "1g")
    assert found["networks"] == {"inside": {"internal": True}, "outside": {}}
    assert found["volumes"] == {"files": {}}  # a folder of the server is not a volume
    assert "ports" not in found["services"]["cache"] and "depends_on" not in found["services"]["cache"]


def test_an_internal_network_keeps_the_server_off_when_docker_can() -> None:
    networks = compose.document("one", SET, isolated_network=True)["networks"]
    assert networks["inside"]["driver_opts"] == {"com.docker.network.bridge.gateway_mode_ipv4": "isolated"}
    assert networks["outside"] == {}


def test_every_service_is_hardened() -> None:
    for name, service in compose.document("one", SET, isolated_network=True)["services"].items():
        assert service["read_only"] is True and service["init"] is True
        assert service["security_opt"] == ["no-new-privileges:true"] and service["cap_drop"] == ["ALL"]
        assert service["pids_limit"] == settings.container_pids_limit
        assert service["logging"]["options"]["max-size"] == settings.container_log_max_size
        assert service["labels"]["sh.sudoo.managed"] == "true" and service["labels"]["sh.sudoo.service"] == name
    assert service.get("cap_add") is None  # the last one, web, asked for none


@pytest.mark.parametrize("key", ["read_only", "cap_drop", "cap_add", "security_opt", "privileged", "volumes"])
def test_a_limit_cannot_take_the_hardening_away(key: str) -> None:
    limits: dict[str, Any] = {key: False}
    loose = ServiceSet((Service("web", "sample:1.0", networks=("inside",), limits=limits),), SET.networks)
    with pytest.raises(compose.UnsafeCompose, match=key):
        compose.document("one", loose, isolated_network=True)


def test_the_limits_are_those_the_panel_sets() -> None:
    from sudoo.instances import resources

    assert set(resources.COMPOSE_KEYS) == compose.LIMIT_KEYS


def test_the_hash_is_a_label_and_not_part_of_itself() -> None:
    plain = compose.document("one", SET, isolated_network=True)
    before = compose.config_hash(plain)
    stamped = compose.stamp(plain)
    assert {s["labels"][compose.LABEL_HASH] for s in stamped["services"].values()} == {before}
    assert compose.config_hash(stamped) == before


# ------------------------------------------------------------------ what only some services ask for


def rendered(*services: Service) -> dict[str, Any]:
    found: dict[str, Any] = compose.document("one", ServiceSet(services, SET.networks), isolated_network=True)[
        "services"
    ]
    return found


def test_a_service_that_asks_for_nothing_more_gets_nothing_more() -> None:
    """A new key would change the hash of every existing instance and restart it."""
    for service in rendered(CACHE, WEB).values():
        assert not {"entrypoint", "command", "healthcheck", "stop_grace_period", "stop_signal"} & set(service)
        assert service["restart"] == "unless-stopped"


def test_a_service_that_starts_is_asked_as_often_as_wanted_when_docker_can() -> None:
    for every, can, found in ((2, True, "2s"), (2, False, None), (0, True, None)):
        cache = replace(CACHE, health=Health(("ping",), starting_every=every))
        spec = compose.document("one", ServiceSet((cache,), SET.networks), isolated_network=True, start_interval=can)
        assert spec["services"]["cache"]["healthcheck"].get("start_interval") == found
        assert spec["services"]["cache"]["healthcheck"]["interval"] == "15s"  # once it is ready


def test_a_service_waits_for_what_the_others_need() -> None:
    cache = replace(CACHE, health=Health(("ping",), start_seconds=5))
    setup = Service("setup", "sample:1.0", networks=("inside",), after=("cache",), once=True)
    live = Service("live", "sample:1.0", networks=("inside",), after=("setup",))
    found = rendered(cache, setup, live, replace(WEB, after=("cache", "setup", "live")))
    assert found["cache"]["healthcheck"]["test"] == ["CMD", "ping"]
    assert found["cache"]["healthcheck"]["start_period"] == "5s"
    assert (found["setup"]["restart"], found["live"]["restart"]) == ("no", "unless-stopped")
    assert found["web"]["depends_on"] == {
        "cache": {"condition": "service_healthy"},
        "setup": {"condition": "service_completed_successfully"},
        "live": {"condition": "service_started"},
    }


def test_the_command_and_the_time_to_stop() -> None:
    found = rendered(
        replace(WEB, after=(), entrypoint=("sh",), command=("-c", "run"), stop_seconds=300, stop_signal="SIGQUIT")
    )
    web = found["web"]
    assert (web["entrypoint"], web["command"]) == (["sh"], ["-c", "run"])
    assert (web["stop_grace_period"], web["stop_signal"]) == ("300s", "SIGQUIT")


def test_a_file_that_must_exist_is_never_made_by_docker() -> None:
    secret = Mount("/srv/instances/one/config/password", "/run/secrets/password", read_only=True, must_exist=True)
    found = rendered(replace(CACHE, mounts=(secret,)))
    assert found["cache"]["volumes"] == [{
        "type": "bind", "source": secret.source, "target": secret.target, "read_only": True,
        "bind": {"create_host_path": False},
    }]  # fmt: skip
    assert ServiceSet((replace(CACHE, mounts=(secret,)),), ()).volumes == ()


RULES = (
    ServiceRules("cache", "the cache", "CACHE_IMAGE", health=("ping",)),
    ServiceRules("setup", "the setup", "IMAGE", entrypoint=("sh",), command=("-c", "[a-z]+")),
    ServiceRules("web", "the site", "IMAGE", published=True, optional=True),
)
SECRET = Mount(
    str(store.folder("one") / "config" / "password"), "/run/secrets/password", read_only=True, must_exist=True
)


def checked(*services: Service) -> None:
    spec = compose.document("one", ServiceSet(services, SET.networks), isolated_network=True)
    compose.check("one", spec, RULES, lambda source, target: False)


def test_the_rules_allow_what_a_service_may_ask_for() -> None:
    cache = replace(CACHE, health=Health(("ping",)), mounts=(SECRET,), limits={}, capabilities=())
    setup = Service("setup", "sample:1.0", networks=("inside",), entrypoint=("sh",), command=("-c", "run"), once=True)
    checked(cache, setup)  # web is optional
    for wrong in (
        (cache,),
        (replace(cache, health=Health(("rm",))), setup),
        (replace(cache, entrypoint=("sh",)), setup),
        (cache, replace(setup, entrypoint=("bash",))),
        (cache, replace(setup, command=("-c", "run; more"))),
        (replace(cache, mounts=(replace(SECRET, read_only=False),)), setup),
        (replace(cache, mounts=(replace(SECRET, source="/srv/other/password"),)), setup),
        (replace(cache, mounts=(replace(SECRET, source="/var/run/docker.sock"),)), setup),
    ):
        with pytest.raises(compose.UnsafeCompose):
            checked(*wrong)


def test_a_long_mount_cannot_carry_more_than_a_short_one() -> None:
    spec = compose.document("one", ServiceSet((replace(CACHE, mounts=(SECRET,)),), SET.networks), isolated_network=True)
    [volume] = spec["services"]["cache"]["volumes"]
    assert compose.mounts(spec["services"]["cache"]) == [(SECRET.source, SECRET.target, True)]
    volume["bind"]["propagation"] = "rshared"
    with pytest.raises(compose.UnsafeCompose, match="a mount that may not be set"):
        compose.mounts(spec["services"]["cache"])


def test_the_file_is_the_same_document() -> None:
    """to_yaml writes every form the document has."""
    spec = compose.document("one", ServiceSet((
        replace(CACHE, health=Health(("ping", "$x")), mounts=(Mount("/srv/a", "/a", must_exist=True),)),
        replace(WEB, command=("--save", "")),
    ), SET.networks), isolated_network=True)  # fmt: skip
    assert yaml.safe_load(compose.compose_text(spec).replace("$$", "$")) == spec


@pytest.mark.parametrize(("version", "isolated", "often"), [(24, False, False), (25, False, True), (28, True, True)])
def test_what_docker_can_do_follows_from_its_version(
    monkeypatch: pytest.MonkeyPatch, version: int, isolated: bool, often: bool
) -> None:
    monkeypatch.setattr(integrity, "_DOCKER_VERSION", [version, 0])
    assert (integrity.isolated_networks(), integrity.start_intervals()) == (isolated, often)
