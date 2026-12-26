"""The panel's own names (instances/panel_address.py): the gateway answers them with the panel, whatever else is
stored under the same name, and they cannot be set to a name an instance has."""

from __future__ import annotations

import shutil
import time
from collections.abc import Iterator

import pytest
from flask.testing import FlaskClient

from sudoo import exposure
from sudoo.config import live, settings
from sudoo.exposure.direct import Direct
from sudoo.hub import marketplace
from sudoo.instances import custom_domains, gateway, gateway_link, panel_address, store
from sudoo.storage import storage

NAME = "address-test"
PANEL, PORTAL, SHOP = "panel.client-three.com", "portal.client-three.com", "shop.client-three.com"

Client = tuple[FlaskClient, dict[str, str]]


@pytest.fixture(autouse=True)
def setup(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(marketplace, "public_addresses", lambda: {"public_ipv4": "203.0.113.10"})
    monkeypatch.setattr(gateway, "refresh_domains", lambda: None)
    live.change({"exposure": "direct", "panel_domain": PANEL, "portal_domain": PORTAL, "custom_domains": "acme"})
    served = Direct(settings)
    monkeypatch.setattr(exposure, "provider", lambda: served)
    folder = store.folder(NAME)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "docker-compose.yml").write_text("services: {}\n")
    store.write_env(NAME, {"GATEWAY_PORT": 1, "ODOO_PORT": 2, "STAGE": "development"})
    yield
    custom_domains.forget_instance(NAME)
    for name in (PANEL, PORTAL, SHOP):
        custom_domains.cert_file(name).unlink(missing_ok=True)
    live.change(dict.fromkeys(("exposure", "panel_domain", "portal_domain", "custom_domains")))
    shutil.rmtree(folder, ignore_errors=True)


def _instance_domain(domain: str) -> None:
    now = time.time()
    storage().put(
        custom_domains.COLLECTION,
        domain,
        {"domain": domain, "instance": NAME, "primary": True, "tls": "acme", "status": "active", "reason": None,
         "added_at": now, "added_by": "admin1", "checked_at": now, "addresses": [], "attempts": 0,
         "next_attempt_at": None, "certificate": None, "renew_at": None},
    )  # fmt: skip
    custom_domains.forget_cache()
    custom_domains.certs_dir()
    custom_domains.cert_file(domain).write_text("certificate")


def test_the_panels_names_are_always_the_panels() -> None:
    for name in (PANEL, PORTAL, SHOP):
        _instance_domain(name)
    hosts = gateway_link.domain_routes().hosts
    assert hosts[PANEL].panel and hosts[PORTAL].panel
    assert not hosts[SHOP].panel and hosts[SHOP].instance == NAME


@pytest.mark.parametrize("whole_instance", [False, True])
def test_removing_a_domain_keeps_a_certificate_the_panel_uses(whole_instance: bool) -> None:
    for name in (PANEL, PORTAL, SHOP):
        _instance_domain(name)
    if whole_instance:
        custom_domains.forget_instance(NAME)
    else:
        for name in (PANEL, PORTAL, SHOP):
            custom_domains.remove(name)
    assert custom_domains.for_instance(NAME) == []
    assert custom_domains.cert_file(PANEL).exists() and custom_domains.cert_file(PORTAL).exists()
    assert not custom_domains.cert_file(SHOP).exists()


def test_reserved_names_are_known_before_they_have_a_certificate() -> None:
    assert not panel_address.certificate_ready()
    assert {PANEL, PORTAL} <= panel_address.reserved_names()
    live.change({"panel_domain": None, "portal_domain": None})
    assert not {PANEL, PORTAL, ""} & panel_address.reserved_names()


@pytest.mark.parametrize("key", ["panel_domain", "portal_domain"])
def test_the_panel_cannot_be_given_a_name_an_instance_has(admin: Client, key: str) -> None:
    client, headers = admin
    _instance_domain(SHOP)
    refused = client.patch("/api/v1/settings", json={key: SHOP.upper()}, headers=headers)
    assert refused.status_code == 409 and NAME in refused.get_json()["detail"]
    assert getattr(settings, key) != SHOP
    custom_domains.remove(SHOP)
    assert client.patch("/api/v1/settings", json={key: SHOP}, headers=headers).status_code == 200


def test_the_name_the_panel_has_already_can_be_saved_again(admin: Client) -> None:
    client, headers = admin
    _instance_domain(PANEL)
    assert client.patch("/api/v1/settings", json={"panel_domain": PANEL}, headers=headers).status_code == 200
