"""Renaming a project's production address (projects/address.py, exposure/named_tunnel.py, GET/POST/PUT
/api/v1/projects/<id>/address...): only where the exposure plugin lets the panel choose names; the name, DNS, routing
and the certificate are checked before anything is saved; the old address redirects for OLD_ADDRESS_REDIRECT_DAYS; the
instance's web.base.url follows. DNS and the probe of the new address are replaced by fakes: nothing leaves this
machine."""

from __future__ import annotations

import ssl
from collections.abc import Iterator
from typing import Any

import pytest
from flask.testing import FlaskClient

from sudoo import exposure, projects
from sudoo.config import Settings, live, settings
from sudoo.core import jobs
from sudoo.core.jobs import Job
from sudoo.exposure import named_tunnel
from sudoo.instances import gateway_link, stages, store
from sudoo.projects import address, staging
from sudoo.storage import storage

Client = tuple[FlaskClient, dict[str, str]]
DOMAIN = "example.com"


class Net:
    def __init__(self) -> None:
        self.addresses: dict[str, list[str]] = {f"panel.{DOMAIN}": ["104.16.1.1"], f"acme.{DOMAIN}": ["104.16.1.1"]}
        self.probe_error: Exception | None = None
        self.probe_answer: dict[str, Any] | None = None
        self.probed: list[str] = []
        self.refreshed = 0

    def resolve(self, host: str, timeout: float) -> list[str]:
        if host not in self.addresses:
            raise OSError("no such name")
        return self.addresses[host]

    def probe(self, url: str, timeout: float) -> dict[str, Any]:
        self.probed.append(url)
        if self.probe_error:
            raise self.probe_error
        host = url.split("/")[2]
        found = {host: name for name, r in storage().all(named_tunnel.COLLECTION).items()
                 for host in [f"{r.get('pending') or r.get('label')}.{DOMAIN}"]}  # fmt: skip
        return self.probe_answer or {"host": host, "instance": found.get(host, "")}


@pytest.fixture
def net(monkeypatch: pytest.MonkeyPatch) -> Iterator[Net]:
    n = Net()
    plugin = named_tunnel.NamedTunnel(settings)
    monkeypatch.setattr(settings, "tunnel_domain", DOMAIN)
    monkeypatch.setattr(exposure, "provider", lambda: plugin)
    monkeypatch.setattr(address, "resolve", n.resolve)
    monkeypatch.setattr(address, "probe", n.probe)
    monkeypatch.setattr(gateway_link, "refresh_domains", lambda: setattr(n, "refreshed", n.refreshed + 1))
    found = projects.create(repository="Acme/erp", odoo_version="18.0", edition="community", origin="linked", user="t")
    projects.record_branch(found["id"], "main", stage=stages.PRODUCTION)
    n.project_id = found["id"]  # type: ignore[attr-defined]
    monkeypatch.setattr(staging, "production_instance", lambda project: "prod-1")
    env = {"GIT_BRANCH": "main", "PROJECT": found["id"], "STAGE": "production", "GATEWAY_PORT": "8100"}
    monkeypatch.setattr(store, "read_env", lambda name: dict(env))
    monkeypatch.setattr(store, "exists", lambda name: True)
    storage().put(named_tunnel.COLLECTION, "prod-1", {"label": "main-erp", "base": "main-erp"})
    yield n
    for key in list(storage().all(named_tunnel.COLLECTION)):
        storage().delete(named_tunnel.COLLECTION, key)
    for key in list(storage().all(projects.COLLECTION)):
        projects.remove(key)
    live.change(dict.fromkeys(live.overrides()))


def _project(n: Net) -> dict[str, Any]:
    found = projects.get(n.project_id)  # type: ignore[attr-defined]
    assert found is not None
    return found


def _statuses(result: dict[str, Any]) -> dict[str, str]:
    return {c["key"]: c["status"] for c in result["checks"]}


# --------------------------------------------------------------------------------------------- the defaults


def test_on_with_thirty_days_of_redirect() -> None:
    assert Settings().project_address_rename is True and Settings().old_address_redirect_days == 30
    with pytest.raises(ValueError):
        Settings(old_address_redirect_days=-1)


# --------------------------------------------------------------------------------------------- the offer


def test_the_offer_shows_the_address_and_the_risks(net: Net) -> None:
    found = address.offer(_project(net))
    assert found["supported"] is True and found["instance"] == "prod-1"
    assert found["address"] == f"https://main-erp.{DOMAIN}" and found["label"] == "main-erp"
    assert found["domain"] == DOMAIN and found["suggested"] == "erp" and found["redirect_days"] == 30
    assert len(found["risks"]) >= 3


def test_an_exposure_without_names_is_not_supported(net: Net, monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo.exposure.direct import Direct

    monkeypatch.setattr(exposure, "provider", lambda: Direct(settings))
    found = address.offer(_project(net))
    assert found["supported"] is False and found["reason"] == "exposure"


def test_no_production_and_switched_off(net: Net, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(staging, "production_instance", lambda project: None)
    assert address.offer(_project(net))["reason"] == "no_production"
    monkeypatch.setattr(settings, "project_address_rename", False)
    assert address.offer(_project(net))["reason"] == "off"


# --------------------------------------------------------------------------------------------- the checks


def test_every_check_passes_for_a_good_name(net: Net) -> None:
    result = address.check(_project(net), "acme")
    assert result["ok"] is True and result["url"] == f"https://acme.{DOMAIN}"
    assert _statuses(result) == {"name": "ok", "dns": "ok", "routing": "ok", "certificate": "ok"}
    assert net.probed == [f"https://acme.{DOMAIN}{address.CHECK_PATH}"] and net.refreshed >= 1
    assert storage().get(named_tunnel.COLLECTION, "prod-1")["label"] == "main-erp"  # nothing saved by a check


def test_a_bad_or_taken_name_is_refused_before_anything_else(net: Net) -> None:
    storage().put(named_tunnel.COLLECTION, "other", {"label": "taken", "base": "x"})
    for label in ("Not A Label", "panel", "taken", "a.b", "-x", ""):
        result = address.check(_project(net), label)
        assert result["ok"] is False and _statuses(result)["name"] == "blocked", label
    assert net.probed == []


def test_dns_that_does_not_answer_is_red(net: Net) -> None:
    result = address.check(_project(net), "nowhere")
    assert result["ok"] is False and _statuses(result)["dns"] == "blocked"


def test_dns_pointing_elsewhere_is_amber(net: Net) -> None:
    net.addresses[f"acme.{DOMAIN}"] = ["203.0.113.9"]
    result = address.check(_project(net), "acme")
    assert _statuses(result)["dns"] == "warning" and result["ok"] is True  # routing proved it reaches this server


def test_a_certificate_error_is_red(net: Net) -> None:
    net.probe_error = ssl.SSLCertVerificationError("certificate verify failed")
    result = address.check(_project(net), "acme")
    assert result["ok"] is False and _statuses(result)["certificate"] == "blocked"


def test_routing_to_another_server_is_red(net: Net) -> None:
    net.probe_answer = {"host": f"acme.{DOMAIN}", "instance": "someone-else"}
    result = address.check(_project(net), "acme")
    assert result["ok"] is False and _statuses(result)["routing"] == "blocked"
    net.probe_answer, net.probe_error = None, OSError("connection refused")
    assert _statuses(address.check(_project(net), "acme"))["routing"] == "blocked"


# --------------------------------------------------------------------------------------------- saving


def test_saving_renames_keeps_the_old_address_redirecting_and_updates_odoo(
    net: Net, monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[tuple[Any, ...]] = []
    monkeypatch.setattr(jobs, "start", lambda instance, action, kind, fn, *a, **k: started.append((instance, kind, a))
                        or Job(instance, action, kind, "ada"))  # fmt: skip
    result = address.rename(_project(net), "acme", "ada", now=1000.0)
    record = storage().get(named_tunnel.COLLECTION, "prod-1")
    assert record["label"] == "acme" and record["base"] == "main-erp" and not record.get("pending")
    assert record["previous"] == [{"label": "main-erp", "until": 1000.0 + 30 * 86400}]
    assert result["address"] == f"https://acme.{DOMAIN}" and result["old_address"] == f"https://main-erp.{DOMAIN}"
    assert result["redirect_until"] == 1000.0 + 30 * 86400
    assert started == [("prod-1", "address-update", (f"https://acme.{DOMAIN}",))]
    assert named_tunnel.redirects(DOMAIN, now=1001.0) == {f"main-erp.{DOMAIN}": f"acme.{DOMAIN}"}
    assert named_tunnel.redirects(DOMAIN, now=1000.0 + 31 * 86400) == {}
    assert named_tunnel.hosts(DOMAIN)[f"acme.{DOMAIN}"] == "prod-1"
    # the plugin keeps the chosen name: a restart does not give it back its earlier one
    assert named_tunnel.assign("prod-1", {"GIT_BRANCH": "main", "PROJECT": "erp"}, "production") == "acme"


def test_no_redirect_when_the_days_are_zero(net: Net, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "old_address_redirect_days", 0)
    monkeypatch.setattr(jobs, "start", lambda *a, **k: Job("prod-1", "x", "address-update", "ada"))
    result = address.rename(_project(net), "acme", "ada", now=1000.0)
    assert storage().get(named_tunnel.COLLECTION, "prod-1").get("previous") in (None, [])
    assert result["redirect_until"] is None


def test_a_failing_check_saves_nothing(net: Net, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(jobs, "start", lambda *a, **k: pytest.fail("no job"))
    with pytest.raises(address.AddressError) as refused:
        address.rename(_project(net), "nowhere", "ada")
    assert refused.value.status == 409 and refused.value.checks
    assert storage().get(named_tunnel.COLLECTION, "prod-1")["label"] == "main-erp"


def test_an_old_name_still_redirecting_cannot_be_taken_by_another(net: Net) -> None:
    storage().put(named_tunnel.COLLECTION, "other", {"label": "x", "base": "x",
                                                     "previous": [{"label": "acme", "until": 9e12}]})  # fmt: skip
    assert _statuses(address.check(_project(net), "acme"))["name"] == "blocked"


def test_the_web_base_url_job(monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo.instances import odoo

    ran: list[list[str]] = []
    monkeypatch.setattr(odoo, "public_address_cmds", lambda name, url: [["psql", url]])
    started: list[tuple[Any, ...]] = []
    engine = type("E", (), {"up": lambda self, job, name, service, timeout=None: started.append((service, timeout))})
    monkeypatch.setattr(address.engines, "of", lambda name: engine())
    job = Job("prod-1", "Update the public address", "address-update", "ada")
    job.run = lambda cmd, timeout=None, input=None: ran.append(cmd)  # type: ignore[method-assign]
    address.apply(job, "prod-1", "https://acme.example.com")
    assert ran == [["psql", "https://acme.example.com"]] and started == [("db", 300)]
    assert [step["title"] for step in job.steps] == ["Telling Odoo its new address"]


# --------------------------------------------------------------------------------------------- the gateway


def test_the_gateway_redirects_the_old_address_and_answers_the_check() -> None:
    import asyncio

    from aiohttp.test_utils import make_mocked_request

    from sudoo.instances import gateway

    routes = gateway.DomainRoutes(
        tunnel_port=9500, tunnel_hosts={f"acme.{DOMAIN}": "prod-1"},
        tunnel_redirects={f"main-erp.{DOMAIN}": f"acme.{DOMAIN}"},
    )  # fmt: skip
    before = gateway.DOMAINS
    gateway.DOMAINS = routes
    try:
        old = make_mocked_request("GET", "/web?x=1", headers={"Host": f"main-erp.{DOMAIN}"})
        moved = asyncio.run(gateway._handle_tunnel(old))
        assert moved.status == 308 and moved.headers["Location"] == f"https://acme.{DOMAIN}/web?x=1"
        checked = make_mocked_request("GET", address.CHECK_PATH, headers={"Host": f"acme.{DOMAIN}"})
        answer = asyncio.run(gateway._handle_tunnel(checked))
        assert answer.status == 200 and b'"instance": "prod-1"' in answer.body
    finally:
        gateway.DOMAINS = before


def test_the_routes_file_carries_the_redirects() -> None:
    import json

    from sudoo.instances import gateway, gateway_service

    routes = gateway.DomainRoutes(
        tunnel_port=9500, tunnel_hosts={f"acme.{DOMAIN}": "prod-1"},
        tunnel_redirects={f"main-erp.{DOMAIN}": f"acme.{DOMAIN}"},
    )  # fmt: skip
    edge = type("E", (), {"listen_host": "127.0.0.1", "https": True, "client_ip_header": None, "gateway_tls": False})()
    text = gateway_service.routes_document("service", edge, {}, {"prod-1": {}}, routes)  # type: ignore[arg-type]
    raw = json.loads(text)["domains"]
    assert raw["tunnel_redirects"] == {f"main-erp.{DOMAIN}": f"acme.{DOMAIN}"}
    parsed = gateway_service._parse_domains(raw, {"prod-1": (8100, gateway.Route(8069))}, set())
    assert parsed.tunnel_redirects == {f"main-erp.{DOMAIN}": f"acme.{DOMAIN}"}


# --------------------------------------------------------------------------------------------- the routes


def test_the_routes(net: Net, admin: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo.web import credential_gate

    client, headers = admin
    monkeypatch.setattr(jobs, "start", lambda *a, **k: Job("prod-1", "x", "address-update", "ada"))
    url = f"/api/v1/projects/{net.project_id}/address"  # type: ignore[attr-defined]
    assert client.get(url).get_json()["data"]["supported"] is True
    checked = client.post(url + "/check", json={"label": "acme"}, headers=headers)
    assert checked.status_code == 200 and checked.get_json()["data"]["ok"] is True
    unconfirmed = client.put(url, json={"label": "acme"}, headers=headers)
    assert unconfirmed.status_code == 400 and "confirm_production" in unconfirmed.get_json()["detail"]
    assert client.delete("/api/v1/session/confirm", headers=headers).status_code in (204, 404)
    not_you = client.put(url, json={"label": "acme", "confirm_production": True}, headers=headers)
    assert not_you.status_code == 403
    monkeypatch.setattr(credential_gate, "confirmed", lambda *a, **k: {})
    saved = client.put(url, json={"label": "acme", "confirm_production": True}, headers=headers)
    assert saved.status_code == 200 and saved.get_json()["data"]["address"] == f"https://acme.{DOMAIN}"
    failing = client.put(url, json={"label": "nowhere", "confirm_production": True}, headers=headers)
    assert failing.status_code == 409 and failing.get_json()["checks"]


def test_a_developer_cannot_rename(net: Net, operator: Client) -> None:
    client, headers = operator
    url = f"/api/v1/projects/{net.project_id}/address"  # type: ignore[attr-defined]
    assert client.post(url + "/check", json={"label": "acme"}, headers=headers).status_code in (403, 404)
