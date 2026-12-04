"""The guided switch from the quick tunnel to the named Cloudflare Tunnel (exposure/tunnel_switch.py, Task 101): the
steps, that the old connectors stay until the admin confirms, the refusals, and that the token is never in an
answer or a log line. No Cloudflare, no Docker (a table of containers stands in for it)."""

from __future__ import annotations

import base64
import json
import subprocess
from collections.abc import Iterator
from typing import Any

import pytest

from sudoo import exposure
from sudoo.config import live
from sudoo.exposure import named_tunnel, tunnel_switch
from sudoo.instances import store
from sudoo.storage import storage

SECRET = base64.b64encode(json.dumps({"a": "acct", "t": "tunnel-id", "s": "sekrit-value"}).encode()).decode()
OLD = ["sudoo-connector-acme-main", "sudoo-connector-panel"]
ENVS = {"acme-main": {"GIT_BRANCH": "main", "PROJECT": "acme", "STAGE": "production"}}


class Docker:
    """The containers by name and state; what the switch asks Docker is answered from here."""

    def __init__(self) -> None:
        self.state = dict.fromkeys(OLD, "running")
        self.calls: list[list[str]] = []
        self.refuse_start = False

    def capture(self, cmd: list[str], timeout: float = 30) -> str:
        if cmd[:2] == ["docker", "ps"]:
            return "\n".join(self.state)
        if cmd[:2] == ["docker", "inspect"]:
            return self.state.get(cmd[-1], "")
        return ""

    def run(self, cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append(cmd)
        if cmd[:2] == ["docker", "run"] and not self.refuse_start:
            self.state[cmd[cmd.index("--name") + 1]] = "running"
        if cmd[:3] == ["docker", "rm", "-f"]:
            self.state.pop(cmd[-1], None)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    def succeeds(self, cmd: list[str], timeout: float = 30) -> bool:
        self.run(cmd)
        return True


@pytest.fixture
def docker(monkeypatch: pytest.MonkeyPatch) -> Iterator[Docker]:
    fake = Docker()
    for module in (tunnel_switch, named_tunnel):
        monkeypatch.setattr(module, "capture", fake.capture)
    monkeypatch.setattr(subprocess, "run", fake.run)
    monkeypatch.setattr(tunnel_switch, "succeeds", fake.succeeds)
    monkeypatch.setattr(tunnel_switch, "current_exposure", lambda: "tunnel")
    monkeypatch.setattr(store, "names", lambda: list(ENVS))
    monkeypatch.setattr(store, "read_env", lambda name: dict(ENVS[name]))
    monkeypatch.setattr(exposure, "default_address", lambda name: f"https://random-{name}.trycloudflare.com")
    live.change({"tunnel_token": SECRET, "tunnel_domain": "sudoo.cloud"})
    yield fake
    live.change({"tunnel_token": None, "tunnel_domain": None, "exposure": None})
    for collection in (named_tunnel.COLLECTION, tunnel_switch.STATE):
        for key in list(storage().all(collection)):
            storage().delete(collection, key)


def test_the_overview_shows_both_addresses_and_never_the_token(docker: Docker) -> None:
    view = tunnel_switch.overview()
    assert view["step"] == "idle" and view["can_start"] and not view["can_confirm"]
    assert view["panel"] == {
        "current_address": "https://random-panel.trycloudflare.com",
        "new_address": "https://panel.sudoo.cloud",
    }
    assert view["instances"] == [
        {
            "name": "acme-main",
            "current_address": "https://random-acme-main.trycloudflare.com",
            "new_address": "https://main-acme.sudoo.cloud",
        }
    ]
    assert view["old_connectors"] == OLD and "sekrit-value" not in json.dumps(view) and SECRET not in json.dumps(view)
    assert storage().all(named_tunnel.COLLECTION) == {}  # looking writes nothing


def test_start_runs_the_new_connector_next_to_the_old_ones_and_cancel_backs_out(docker: Docker) -> None:
    view = tunnel_switch.start()
    assert view["step"] == "started" and view["connector_running"] and view["can_confirm"]
    assert docker.state["sudoo-connector-server"] == "running"
    assert all(docker.state[name] == "running" for name in OLD)  # the old addresses still work
    assert storage().get(named_tunnel.COLLECTION, "acme-main")["label"] == "main-acme"
    assert not [c for c in docker.calls if c[:3] == ["docker", "rm", "-f"]]
    back = tunnel_switch.cancel()
    assert back["step"] == "idle" and "sudoo-connector-server" not in docker.state
    assert all(docker.state[name] == "running" for name in OLD)
    assert storage().all(named_tunnel.COLLECTION) == {}


def test_confirm_saves_the_exposure_then_removes_only_the_old_connectors(docker: Docker) -> None:
    tunnel_switch.start()
    done = tunnel_switch.confirm()
    assert done["step"] == "confirmed" and live.overrides()["exposure"] == "cloudflare-tunnel"
    assert live.pending_restart("exposure")  # it applies when the panel restarts
    assert set(docker.state) == {"sudoo-connector-server"}


def test_confirm_does_nothing_when_the_new_connector_is_not_running(docker: Docker) -> None:
    tunnel_switch.start()
    docker.state["sudoo-connector-server"] = "exited"
    with pytest.raises(tunnel_switch.SwitchError):
        tunnel_switch.confirm()
    assert all(docker.state[name] == "running" for name in OLD)
    assert tunnel_switch.step() == "started"


def test_start_is_refused_without_a_usable_token_or_domain_or_off_the_quick_tunnel(
    docker: Docker, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(tunnel_switch.SwitchError, match="Start the switch"):
        tunnel_switch.confirm()  # nothing started
    live.change({"tunnel_token": None})
    with pytest.raises(tunnel_switch.SwitchError, match="token"):
        tunnel_switch.start()
    live.change({"tunnel_token": SECRET, "tunnel_domain": "not a domain"})
    with pytest.raises(tunnel_switch.SwitchError, match="domain"):
        tunnel_switch.start()
    live.change({"tunnel_domain": "sudoo.cloud"})
    monkeypatch.setattr(tunnel_switch, "current_exposure", lambda: "direct")
    with pytest.raises(tunnel_switch.SwitchError, match="quick tunnel"):
        tunnel_switch.start()
    assert tunnel_switch.step() == "idle" and set(docker.state) == set(OLD)


def test_a_connector_that_does_not_start_leaves_everything_as_it_was(docker: Docker) -> None:
    docker.refuse_start = True
    with pytest.raises(tunnel_switch.SwitchError, match="did not start"):
        tunnel_switch.start()
    assert tunnel_switch.step() == "idle" and storage().all(named_tunnel.COLLECTION) == {}
    assert set(docker.state) == set(OLD)


def test_the_routes_need_an_explicit_confirm_and_never_echo_the_token(
    admin: Any, docker: Docker, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from sudoo.web.v1 import settings as route

    monkeypatch.setattr(route, "check_exposure", lambda value: None)
    client, headers = admin
    base = "/api/v1/settings/tunnel-switch"
    assert client.get(base).get_json()["data"]["step"] == "idle"
    assert client.post(f"{base}/confirm", json={"confirm": True}, headers=headers).status_code == 409  # not started
    started = client.post(f"{base}/start", json={}, headers=headers)
    assert started.status_code == 200 and started.get_json()["data"]["step"] == "started"
    assert client.post(f"{base}/confirm", json={}, headers=headers).status_code == 400  # needs {"confirm": true}
    assert set(docker.state) >= set(OLD)
    done = client.post(f"{base}/confirm", json={"confirm": True}, headers=headers)
    assert done.status_code == 200 and done.get_json()["data"]["step"] == "confirmed"
    assert set(docker.state) == {"sudoo-connector-server"}
    seen = capsys.readouterr()
    assert "sekrit-value" not in started.get_data(as_text=True) + done.get_data(as_text=True) + seen.out + seen.err


def test_saving_a_new_token_replaces_the_running_connector(
    admin: Any, docker: Docker, monkeypatch: pytest.MonkeyPatch, passwords: dict[str, str]
) -> None:
    """The connector keeps the token it was started with: a new one is only used once it is replaced."""
    monkeypatch.setattr(exposure, "provider", lambda: named_tunnel.NamedTunnel(exposure.settings))
    docker.state["sudoo-connector-server"] = "running"
    newer = base64.b64encode(json.dumps({"a": "acct", "t": "tunnel-id", "s": "rotated-value"}).encode()).decode()
    client, headers = admin
    answer = client.patch(
        "/api/v1/settings", json={"tunnel_token": newer, "confirm_password": passwords["admin"]}, headers=headers
    )
    assert answer.status_code == 200, answer.get_json()
    assert ["docker", "rm", "-f", "sudoo-connector-server"] in docker.calls
    assert docker.calls.index(["docker", "rm", "-f", "sudoo-connector-server"]) < max(
        i for i, cmd in enumerate(docker.calls) if cmd[:2] == ["docker", "run"]
    )
    assert docker.state["sudoo-connector-server"] == "running" and "rotated-value" not in answer.get_data(as_text=True)


def test_a_user_without_the_settings_permission_cannot_use_the_routes(operator: Any, docker: Docker) -> None:
    client, headers = operator
    assert client.get("/api/v1/settings/tunnel-switch").status_code == 403
    assert client.post("/api/v1/settings/tunnel-switch/start", json={}, headers=headers).status_code == 403
