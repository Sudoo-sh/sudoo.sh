"""/mcp: who gets in, what the plugin sees, and what is refused (web/mcp.py)."""

from __future__ import annotations

import json
import secrets
import time
from collections.abc import Iterator
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient

from instance_helpers import clear
from plugin_helpers import change_record, full_instance, plugin
from sudoo import accounts, api_tokens, plugin_settings, projects
from sudoo.config import live
from sudoo.core import audit, jobs
from sudoo.web import mcp, step_up

Client = tuple[FlaskClient, dict[str, str]]
PLUGIN = "com.example.mcp"
SOURCE = """
import json
import time
from sudoo_plugin_sdk import ServiceError, SudooPlugin
from sudoo_plugin_sdk.plugins import ApiResponse

SEEN = []
KEPT = []

class Plugin(SudooPlugin):
    def handle(self, request, caller):
        SEEN.append((request, caller))
        message = json.loads(request.body or b"{}")
        method = message.get("method")
        if method == "keep":
            KEPT.append(caller)
        if method == "boom":
            raise RuntimeError("secret-detail")
        if method == "headers":
            return ApiResponse(200, {}, {"Set-Cookie": "a=b", "Mcp-Session-Id": "s1", "Content-Type": "text/html"})
        if method == "stream":
            return iter([b"data: 1\\n\\n", b"data: 2\\n\\n"])
        if method == "forever":
            def wait():
                yield b"data: 1\\n\\n"
                time.sleep(30)
            return wait()
        if method == "tools/call":
            params = message["params"]
            args = params.get("arguments", {})
            if params["name"] == "list":
                return ApiResponse(200, [i["name"] for i in self.context.services.instances.list(caller)])
            return ApiResponse(200, self.context.services.instances.run(caller, args["name"], params["name"]))
        if method == "late":
            return ApiResponse(200, self.context.services.instances.list(KEPT[0]))
        return ApiResponse(200, {"ok": True})
"""


@pytest.fixture
def served(app: Flask, passwords: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> Iterator[Flask]:
    """MCP on, with the plugin installed and on for the project of shop-dev and shop-live, not of bank-dev."""
    made: list[str] = []
    one = projects.create(repository="Acme/Shop", odoo_version="18.0", edition="community", origin="linked", user="t")
    two = projects.create(repository="Acme/Bank", odoo_version="18.0", edition="community", origin="linked", user="t")
    full_instance(made, "shop-dev", "development", PROJECT=one["id"], GIT_BRANCH="dev")
    full_instance(made, "shop-live", "production", PROJECT=one["id"], GIT_BRANCH="main")
    full_instance(made, "bank-dev", "development", PROJECT=two["id"], GIT_BRANCH="dev")
    monkeypatch.setattr(jobs, "start", lambda name, action, kind, *a, user="", **k: jobs.Job(name, action, kind, user))
    accounts.THROTTLE.clear()
    live.change({"mcp_enabled": True})
    with plugin(
        monkeypatch,
        PLUGIN,
        group="sudoo.mcp",
        kind="mcp",
        source=SOURCE,
        permissions=["network.inbound", "instances.read", "instances.write"],
    ):
        mcp._load.cache_clear()
        plugin_settings.set_projects(PLUGIN, False, [one["id"]], "admin1", None)
        yield app
    mcp._load.cache_clear()
    clear(made)
    projects.remove(one["id"])
    projects.remove(two["id"])
    live.change(dict.fromkeys(live.overrides()))
    for token in api_tokens.all_tokens():
        if token["name"].startswith("mcp "):
            api_tokens.revoke(token["id"])
    accounts.THROTTLE.clear()


def _token(scope: str = "write", allowed: bool = True, owner: str = "admin1") -> tuple[str, str]:
    return api_tokens.create(f"mcp {secrets.token_hex(4)}", scope, owner, allowed)


def _send(app: Flask, token: str | None, method: str, headers: dict[str, str] | None = None, **params: Any) -> Any:
    sent = {**({"Authorization": f"Bearer {token}"} if token else {}), **(headers or {})}
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    return app.test_client().post("/mcp", json=body, headers=sent)


def _seen() -> list[Any]:
    import com_example_mcp  # type: ignore[import-not-found]

    return list(com_example_mcp.SEEN)


def test_the_protocols_own_headers_reach_the_plugin_and_no_others(served: Flask) -> None:
    token, _ = _token()
    given = {"Mcp-Method": "tools/call", "Mcp-Name": "list", "Cookie": "a=b", "X-Other": "1"}
    assert _send(served, token, "ping", given).status_code == 200
    headers = {key.lower(): value for key, value in _seen()[-1][0].headers.items()}
    assert headers["mcp-method"] == "tools/call" and headers["mcp-name"] == "list"
    assert not {"authorization", "cookie", "x-other"} & set(headers)
    assert _send(served, token, "ping", {"Mcp-Name": "x" * 301}).status_code == 400


# ---------------------------------------------------------------- off


def test_it_does_not_exist_until_it_is_turned_on(served: Flask) -> None:
    token, _ = _token()
    assert _send(served, token, "ping").status_code == 200
    live.change({"mcp_enabled": False})
    assert _send(served, token, "ping").status_code == 404
    live.change({"mcp_enabled": True})
    change_record(PLUGIN, enabled=False)
    assert _send(served, token, "ping").status_code == 404


def test_without_a_plugin_it_does_not_exist(app: Flask) -> None:
    live.change({"mcp_enabled": True})
    try:
        assert _send(app, None, "ping").status_code == 404
    finally:
        live.change(dict.fromkeys(live.overrides()))


def test_which_of_several_plugins_answers_is_a_setting(served: Flask, monkeypatch: pytest.MonkeyPatch) -> None:
    other = "com.example.another"  # by name before the one of `served`
    source = SOURCE.replace('{"ok": True}', '{"other": True}')
    with plugin(monkeypatch, other, group="sudoo.mcp", kind="mcp", source=source, permissions=["network.inbound"]):
        mcp._load.cache_clear()
        token, _ = _token()
        assert _send(served, token, "ping").get_json() == {"other": True}  # the default: the first by name
        live.change({"mcp_plugin": PLUGIN})
        assert _send(served, token, "ping").get_json() == {"ok": True}
        change_record(PLUGIN, enabled=False)
        assert _send(served, token, "ping").status_code == 404  # no other plugin takes its place
        live.change({"mcp_plugin": None})
        assert _send(served, token, "ping").get_json() == {"other": True}


@pytest.mark.parametrize("value", ["not an id", "../x", "x" * 300])
def test_the_chosen_plugin_must_be_an_id(served: Flask, value: str) -> None:
    with pytest.raises(ValueError):
        live.change({"mcp_plugin": value})


# ---------------------------------------------------------------- who gets in


def test_only_a_token_that_was_allowed_for_mcp(served: Flask) -> None:
    for refused in (None, "nonsense", "sudoo_000000000000_" + "a" * 43, _token(allowed=False)[0]):
        accounts.THROTTLE.clear()
        answer = _send(served, refused, "ping")
        assert answer.status_code == 401 and answer.headers["WWW-Authenticate"] == "Bearer"
    entry = audit.latest(1)[0]
    assert entry["event"] == "MCP request refused" and entry["ok"] is False


def test_a_token_allowed_for_mcp_still_needs_its_signature_at_the_api(served: Flask) -> None:
    token, _ = _token()
    answer = served.test_client().get("/api/v1/instances", headers={"Authorization": f"Bearer {token}"})
    assert answer.status_code == 401


def test_a_signed_request_works_with_any_token_once(served: Flask) -> None:
    token, signing = _token(allowed=False)
    body = json.dumps({"method": "ping"}).encode()
    stamp, nonce = str(int(time.time())), secrets.token_hex(16)
    headers = {
        "Authorization": f"Bearer {token}",
        "X-Sudoo-Timestamp": stamp,
        "X-Sudoo-Nonce": nonce,
        "X-Sudoo-Signature": api_tokens.sign(signing, api_tokens.string_to_sign(stamp, nonce, "POST", "/mcp", body)),
    }
    client = served.test_client()
    assert client.post("/mcp", data=body, content_type="application/json", headers=headers).status_code == 200
    assert client.post("/mcp", data=body, content_type="application/json", headers=headers).status_code == 401


def test_a_page_of_another_site_and_a_signed_in_browser_are_refused(served: Flask, admin: Client) -> None:
    token, _ = _token()
    assert _send(served, token, "ping", {"Origin": "https://evil.example"}).status_code == 403
    assert admin[0].post("/mcp", json={"method": "ping"}, headers=admin[1]).status_code == 401


def test_guessing_tokens_is_throttled(served: Flask) -> None:
    good, _ = _token()
    answers = [_send(served, "sudoo_000000000000_" + "a" * 43, "ping").status_code for _ in range(60)]
    assert answers[0] == 401 and answers[-1] == 429
    assert _send(served, good, "ping").status_code == 429


def test_the_rate_limit_is_a_setting(served: Flask) -> None:
    live.change({"mcp_requests_per_minute": 2})
    token, _ = _token()
    answers = [_send(served, token, "ping") for _ in range(3)]
    assert [a.status_code for a in answers] == [200, 200, 429] and answers[2].headers["Retry-After"]
    assert _send(served, _token()[0], "ping").status_code == 200  # counted for each token


def test_bad_bodies(served: Flask) -> None:
    client, headers = served.test_client(), {"Authorization": f"Bearer {_token()[0]}"}
    assert client.post("/mcp", data="{", content_type="application/json", headers=headers).status_code == 400
    assert client.post("/mcp", data="x=1", content_type="text/plain", headers=headers).status_code == 415
    big = json.dumps({"method": "x" * 70_000})
    assert client.post("/mcp", data=big, content_type="application/json", headers=headers).status_code == 413


# ---------------------------------------------------------------- what the plugin sees and does


def test_the_plugin_never_sees_the_credentials(served: Flask) -> None:
    token, _ = _token("read")
    _send(served, token, "ping", {"Cookie": "sudoo_session=abc", "Mcp-Protocol-Version": "2025-06-18"})
    request, caller = _seen()[-1]
    assert token not in repr(request) and "abc" not in repr(request)
    assert set(request.headers) == {"content-type", "mcp-protocol-version"}
    assert caller.via == "mcp" and caller.permissions == {"instances.view", "instances.logs"}


def test_calls_act_with_the_tokens_rights(served: Flask) -> None:
    write, read = _token("write")[0], _token("read")[0]
    assert _send(served, read, "tools/call", name="list").get_json() == ["shop-dev", "shop-live"]
    assert _send(served, read, "tools/call", name="restart", arguments={"name": "shop-dev"}).status_code == 403
    assert _send(served, write, "tools/call", name="restart", arguments={"name": "bank-dev"}).status_code == 403
    assert _send(served, write, "tools/call", name="restart", arguments={"name": "shop-dev"}).status_code == 200


def test_production_is_refused_since_a_token_cannot_confirm(served: Flask) -> None:
    answer = _send(served, _token()[0], "tools/call", name="restart", arguments={"name": "shop-live"})
    assert answer.status_code == 403 and "confirmation" in answer.get_json()["error"]


def test_every_call_is_audited_as_mcp_without_its_arguments(served: Flask) -> None:
    _send(served, _token()[0], "tools/call", name="restart", arguments={"name": "shop-dev", "note": "private-note"})
    entries = audit.latest(3)
    assert {e["event"] for e in entries} == {"MCP request", "plugin call: instances.run restart", "Restart"}
    assert all("MCP]" in e["detail"] and e["user"].startswith("api:mcp ") for e in entries)
    assert entries[0]["detail"].startswith("tools/call restart")
    assert "private-note" not in json.dumps(entries)


def test_a_caller_kept_after_the_request_is_refused(served: Flask) -> None:
    token, _ = _token()
    _send(served, token, "keep")
    assert _send(served, token, "late").status_code == 403


def test_the_plugins_answer_is_json_with_few_headers(served: Flask) -> None:
    answer = _send(served, _token()[0], "headers")
    assert answer.mimetype == "application/json" and answer.headers["Mcp-Session-Id"] == "s1"
    assert "Set-Cookie" not in answer.headers
    failed = _send(served, _token()[0], "boom")
    assert failed.status_code == 502 and "secret-detail" not in failed.get_data(as_text=True)


def test_a_stream_ends_at_its_limit_and_only_so_many_are_open(served: Flask) -> None:
    token, _ = _token()
    answer = _send(served, token, "stream")
    assert answer.mimetype == "text/event-stream" and answer.get_data() == b"data: 1\n\ndata: 2\n\n"
    answer.close()
    live.change({"mcp_stream_seconds": 1, "mcp_max_streams": 1})
    started = time.monotonic()
    first = _send(served, token, "forever")  # the test client reads it to its end
    assert time.monotonic() - started < 5 and first.get_data() == b"data: 1\n\n"
    first.close()
    mcp._STREAMS[0] += 1
    assert _send(served, token, "stream").status_code == 503
    mcp._STREAMS[0] -= 1
    assert mcp._STREAMS[0] == 0


# ---------------------------------------------------------------- the token's switch


def test_the_switch_is_off_unless_the_person_asks(admin: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(step_up, "fresh", lambda *args, **values: True)
    client, headers = admin
    plain = client.post("/api/v1/tokens", json={"name": "mcp plain", "scope": "read"}, headers=headers)
    asked = client.post("/api/v1/tokens", json={"name": "mcp asked", "scope": "read", "mcp": True}, headers=headers)
    assert plain.get_json()["data"]["mcp"] is False and asked.get_json()["data"]["mcp"] is True
    for made in (plain, asked):
        api_tokens.revoke(made.get_json()["data"]["id"])
