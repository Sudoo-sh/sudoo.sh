"""Cloudflare Tunnel with the owner's domain (exposure/named_tunnel.py, Task 101): the names, the collision rule, the
one connector and its secret token, the gateway's tunnel listener and its routes. No Cloudflare, no Docker."""

from __future__ import annotations

import asyncio
import base64
import json
import subprocess
from collections.abc import Iterator
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from sudoo.config import Settings, live
from sudoo.exposure import named_tunnel
from sudoo.exposure.base import Target
from sudoo.exposure.named_tunnel import NamedTunnel
from sudoo.instances import gateway
from sudoo.instances import gateway_service as service
from sudoo.storage import storage

SECRET = base64.b64encode(json.dumps({"a": "acct", "t": "tunnel-id", "s": "sekrit"}).encode()).decode()


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    def wipe() -> None:
        for key in list(storage().all(named_tunnel.COLLECTION)):
            storage().delete(named_tunnel.COLLECTION, key)

    wipe()
    yield
    wipe()
    live.change({"tunnel_token": None, "tunnel_domain": None})


def tunnel(**values: Any) -> NamedTunnel:
    return NamedTunnel(Settings(_env_file=None, tunnel_domain="sudoo.cloud", tunnel_token=SECRET, **values))


def test_names_are_one_label_of_branch_and_project() -> None:
    env = {"GIT_BRANCH": "feature/New Login", "PROJECT": "Acme Retail"}
    assert named_tunnel.wanted_label(env, "development") == "feature-new-login-acme-retail"
    assert named_tunnel.dns_label("a" * 80) == "a" * 63
    assert named_tunnel.dns_label("xn--bad") == "xn-bad"  # never an "xn--" look-alike
    assert "." not in named_tunnel.wanted_label(env, "development")


def test_a_taken_name_is_never_taken_again_and_names_stay_the_same() -> None:
    env = {"GIT_BRANCH": "main", "PROJECT": "acme"}
    first = named_tunnel.assign("acme-main", env, "production")
    second = named_tunnel.assign("acme-main-2", env, "staging")
    third = named_tunnel.assign("acme-main-3", env, "staging")
    assert first == "main-acme" and second == "main-acme-staging" and third == "main-acme-2"
    assert named_tunnel.assign("acme-main", env, "production") == first  # stable
    named_tunnel.forget("acme-main")
    assert named_tunnel.assign("acme-main-4", env, "production") == "main-acme"  # freed with its instance
    # a branch switch gives a new name
    assert named_tunnel.assign("acme-main-2", {"GIT_BRANCH": "dev", "PROJECT": "acme"}, "staging") == "dev-acme"


def test_the_panel_and_a_name_called_panel_do_not_clash() -> None:
    label = named_tunnel.assign("x", {"GIT_BRANCH": "panel", "PROJECT": ""}, "development")
    assert label != "panel"
    assert tunnel().address(Target("panel", 9000)) == "https://panel.sudoo.cloud"


def test_addresses_follow_the_domain_and_wait_for_it() -> None:
    plugin = tunnel()
    named_tunnel.assign("acme-main", {"GIT_BRANCH": "main", "PROJECT": "acme"}, "production")
    assert plugin.address(Target("acme-main", 1)) == "https://main-acme.sudoo.cloud"
    assert plugin.tunnel_hosts() == {"main-acme.sudoo.cloud": "acme-main"}
    bad = NamedTunnel(Settings(_env_file=None, tunnel_domain="not a domain"))
    assert bad.address(Target("panel", 9000)) is None and bad.tunnel_hosts() == {}


def test_one_connector_with_the_token_in_the_environment_only(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    runs: list[tuple[list[str], dict[str, str]]] = []

    def run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        runs.append((cmd, kwargs.get("env") or {}))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(named_tunnel.subprocess, "run", run)
    monkeypatch.setattr(named_tunnel, "capture", lambda cmd, timeout=30: "")  # no container yet
    plugin = tunnel()
    plugin.ensure(Target("panel", 9000))
    plugin.ensure(Target("acme-main", 1, {"GIT_BRANCH": "main", "PROJECT": "acme"}))
    created = [cmd for cmd, _ in runs if cmd[:2] == ["docker", "run"]]
    assert len(created) == 2 and all(cmd.count("--name") == 1 for cmd in created)  # the same one, asked twice
    assert {cmd[cmd.index("--name") + 1] for cmd in created} == {"sudoo-connector-server"}
    for cmd, env in runs:
        assert SECRET not in " ".join(cmd) and env.get("TUNNEL_TOKEN") == SECRET
        assert "-e" in cmd and cmd[cmd.index("-e") + 1] == "TUNNEL_TOKEN"
    out = capsys.readouterr()
    assert SECRET not in out.out + out.err


def test_a_running_connector_is_left_alone_and_nothing_starts_without_a_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runs: list[list[str]] = []
    monkeypatch.setattr(
        named_tunnel.subprocess, "run", lambda cmd, **kw: runs.append(cmd) or subprocess.CompletedProcess(cmd, 0)
    )
    monkeypatch.setattr(named_tunnel, "capture", lambda cmd, timeout=30: "running")
    tunnel().ensure(Target("panel", 9000))
    assert runs == []
    monkeypatch.setattr(named_tunnel, "capture", lambda cmd, timeout=30: "")
    NamedTunnel(Settings(_env_file=None, tunnel_domain="sudoo.cloud")).ensure(Target("panel", 9000))
    assert runs == []


def test_a_new_token_replaces_a_connector_that_exists_and_nothing_without_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runs: list[tuple[list[str], dict[str, str]]] = []

    def run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        runs.append((cmd, kwargs.get("env") or {}))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(named_tunnel.subprocess, "run", run)
    states = iter(["running", ""])  # it runs; after the removal there is none, so it is created again
    monkeypatch.setattr(named_tunnel, "capture", lambda cmd, timeout=30: next(states))
    assert tunnel().renew(Target("panel", 9000)) is True
    assert [cmd[:3] for cmd, _ in runs] == [["docker", "rm", "-f"], ["docker", "run", "-d"]]
    assert runs[1][1].get("TUNNEL_TOKEN") == SECRET and SECRET not in " ".join(runs[1][0])

    runs.clear()
    monkeypatch.setattr(named_tunnel, "capture", lambda cmd, timeout=30: "")  # no connector: nothing to replace
    assert tunnel().renew(Target("panel", 9000)) is False and runs == []
    no_token = NamedTunnel(Settings(_env_file=None, tunnel_domain="sudoo.cloud"))
    assert no_token.renew(Target("panel", 9000)) is False and runs == []


def test_the_token_is_a_secret_setting() -> None:
    from sudoo import config

    assert "tunnel_token" in config.SECRET and "tunnel_token" in config.EDITABLE
    assert "cloudflare-tunnel" in config.EXPOSURE_MODES


def test_routes_carry_the_names_to_the_gateway_service() -> None:
    routes = gateway.DomainRoutes(tunnel_port=20380, tunnel_hosts={"main-acme.sudoo.cloud": "acme-main"})
    assert routes.wanted() == {gateway.TUNNEL_LISTENER: ("127.0.0.1", 20380)}  # loopback only
    document = service.routes_document(
        "service",
        service.Edge(),
        {},
        {"acme-main": {"gateway_port": 20100, "odoo_port": 20101, "switched_off": False}},
        routes,
    )
    parsed = service.parse_routes(json.loads(document))
    assert parsed.domains.tunnel_port == 20380 and parsed.domains.tunnel_hosts == routes.tunnel_hosts
    broken = json.loads(document)
    broken["domains"]["tunnel_hosts"]["evil.sudoo.cloud"] = "no-such-instance"
    with pytest.raises(ValueError):
        service.parse_routes(broken)
    clash = json.loads(document)
    clash["domains"]["tunnel_port"] = 20100  # an instance's gateway port
    with pytest.raises(ValueError):
        service.parse_routes(clash)


def test_the_tunnel_listener_answers_only_the_names_the_panel_gave(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[str, Any]] = []

    async def to_instance(request: web.Request, name: str, edge: Any) -> web.Response:
        seen.append((name, edge))
        return web.Response(text=name)

    monkeypatch.setattr(gateway, "_to_instance", to_instance)

    async def main() -> list[tuple[int, str]]:
        before = gateway.DOMAINS
        gateway.DOMAINS = gateway.DomainRoutes(tunnel_port=1, tunnel_hosts={"main-acme.sudoo.cloud": "acme-main"})
        app = web.Application()
        app.router.add_route("*", "/{tail:.*}", gateway._handle_tunnel)
        client = TestClient(TestServer(app))
        await client.start_server()
        try:
            found = []
            for host in ("main-acme.sudoo.cloud", "other.sudoo.cloud", "panel.sudoo.cloud"):
                answer = await client.get("/", headers={"Host": host})
                found.append((answer.status, await answer.text()))
            return found
        finally:
            gateway.DOMAINS = before
            await client.close()

    found = asyncio.run(main())
    assert found[0] == (200, "acme-main") and found[1][0] == 404 and found[2][0] == 404
    assert seen[0][1].https and seen[0][1].client_ip_header == "CF-Connecting-IP"


def test_only_the_shape_of_a_tunnel_token_is_checked_and_the_message_never_holds_it() -> None:
    assert named_tunnel.token_problem("") is None and named_tunnel.token_problem(SECRET) is None
    urlsafe = base64.urlsafe_b64encode(json.dumps({"a": "x", "t": "y", "s": "z?>"}).encode()).decode().rstrip("=")
    assert named_tunnel.token_problem(urlsafe) is None  # url-safe, no padding
    for bad in (
        "not a token",
        "cloudflared service install " + SECRET,
        base64.b64encode(b"[]").decode(),
        base64.b64encode(json.dumps({"a": "x", "t": "y"}).encode()).decode(),
        base64.b64encode(json.dumps({"a": "x", "t": "y", "s": 1}).encode()).decode(),
        "A" * 5000,
    ):
        problem = named_tunnel.token_problem(bad)
        assert problem and "not a tunnel token" in problem and bad[:20] not in problem


def test_a_connector_is_not_started_for_a_malformed_token(monkeypatch: pytest.MonkeyPatch) -> None:
    assert tunnel().ready()
    broken = NamedTunnel(Settings(_env_file=None, tunnel_domain="sudoo.cloud", tunnel_token="eyJhIjoiYWJjIn0"))
    assert not broken.ready()


def test_the_settings_page_refuses_a_malformed_token_without_echoing_it(admin: Any) -> None:
    client, headers = admin
    bad = "cloudflared service install notatoken-SECRETPART"
    refused = client.patch("/api/v1/settings", json={"tunnel_token": bad}, headers=headers)
    assert refused.status_code == 400, refused.get_json()
    text = refused.get_data(as_text=True)
    assert "TUNNEL_TOKEN" in text and "not a tunnel token" in text and "SECRETPART" not in text
