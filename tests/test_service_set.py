"""An instance's services as data (frameworks/base.py ServiceSet) and the Compose document made from them
(engines/compose.py): every service is hardened, whatever a framework says. Odoo's own file is compared character by
character in test_engine_golden.py."""

from __future__ import annotations

from typing import Any

import pytest

from sudoo.config import settings
from sudoo.engines import compose
from sudoo.frameworks.base import Mount, Network, Port, Service, ServiceSet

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
