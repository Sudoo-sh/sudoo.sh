"""The gateway's part in a seamless update: the pointer that sends visitors to the candidate, the generation the
gateway service confirms, the requests still running on the old Odoo, and its WebSockets closed with 1012 so the
browser reconnects to the new one (instances/gateway.py, gateway_service.py, gateway_link.py)."""

from __future__ import annotations

import asyncio
import json
import shutil
from typing import Any

import pytest
from aiohttp import WSMsgType, web
from aiohttp.test_utils import TestClient, TestServer

from sudoo.core.state import STATE
from sudoo.instances import gateway, gateway_link, gateway_service, store

NAME = "gw-seam"
WHO = web.AppKey("who", str)


def _instance(**env: Any) -> None:
    folder = store.folder(NAME)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "docker-compose.yml").write_text("services: {}\n")
    store.write_env(NAME, {"GATEWAY_PORT": 1, "ODOO_PORT": 2, **env})


def _remove() -> None:
    shutil.rmtree(store.folder(NAME), ignore_errors=True)
    STATE.remove(NAME)


@pytest.fixture
def instance() -> Any:
    _instance(ODOO_PORT=28001, ODOO_NEXT_PORT=28002, ODOO_GEVENT_PORT=28003, ODOO_NEXT_GEVENT_PORT=28004,
              ODOO_WORKERS=2)  # fmt: skip
    yield
    _remove()


def test_the_route_follows_the_deploy_pointer(instance: None) -> None:
    host = gateway.PanelHost()
    assert host.route(NAME) == gateway.Route(28001, False, 28003)
    STATE.update(NAME, deploy={"serving": "candidate", "generation": 3, "phase": "switched"})
    assert host.route(NAME) == gateway.Route(28002, False, 28004, generation=3)
    STATE.update(NAME, deploy={"serving": "normal", "generation": 4, "phase": "finishing"})
    assert host.route(NAME) == gateway.Route(28001, False, 28003, generation=4)


def test_the_candidate_pointer_needs_its_ports(instance: None) -> None:
    store.update_env(NAME, ODOO_NEXT_PORT="")
    STATE.update(NAME, deploy={"serving": "candidate", "generation": 1})
    assert gateway.PanelHost().route(NAME) == gateway.Route(28001, False, 28003, generation=1)


def test_routes_json_carries_the_pointer_and_its_generation(instance: None) -> None:
    STATE.update(NAME, deploy={"serving": "candidate", "generation": 7})
    routes = gateway_service.parse_routes(json.loads(gateway_link.build_routes("service")))
    assert routes.instances[NAME] == (1, gateway.Route(28002, False, 28004, generation=7))


def test_a_file_without_generations_still_reads() -> None:
    edge = gateway_service.Edge()
    text = gateway_service.routes_document("service", edge, {}, {NAME: {"gateway_port": 1, "odoo_port": 2}})
    assert gateway_service.parse_routes(json.loads(text)).instances[NAME][1].generation == 0
    bad = json.loads(text)
    bad["instances"][NAME]["generation"] = -1
    with pytest.raises(ValueError):
        gateway_service.parse_routes(bad)


def test_the_service_reports_generations_and_retires_old_websockets(monkeypatch: pytest.MonkeyPatch) -> None:
    retired: list[tuple[str, set[int]]] = []

    async def retire(name: str, keep: set[int]) -> int:
        retired.append((name, keep))
        return 0

    monkeypatch.setattr(gateway, "retire", retire)
    monkeypatch.setattr(gateway, "reconcile", lambda *a, **k: asyncio.sleep(0))
    service = gateway_service.Service()
    old = gateway_service.Routes(instances={NAME: (1, gateway.Route(28001, False, 28003, generation=1))})
    new = gateway_service.Routes(instances={NAME: (1, gateway.Route(28002, False, 28004, generation=2))})
    service.host.routes = old

    def read(force: bool = False) -> None:
        service.host.routes = new

    monkeypatch.setattr(service.host, "read_routes", read)
    asyncio.run(service.refresh())
    assert retired == [(NAME, {28002, 28004})]
    assert service.host.status(drain=False)["generations"] == {NAME: 2}


def test_confirm_waits_for_the_gateway_services_generation(monkeypatch: pytest.MonkeyPatch, instance: None) -> None:
    answers = iter([{"generations": {NAME: 1}}, {"generations": {NAME: 2}}])
    monkeypatch.setattr(gateway_link, "sync", lambda: setattr(gateway_link.LINK, "answer", next(answers)))
    monkeypatch.setattr(gateway_link.settings, "gateway_mode", "service", raising=False)
    assert gateway_link.confirm(NAME, 2, timeout=5, every=0.01)


def test_confirm_gives_up_when_the_service_never_confirms(monkeypatch: pytest.MonkeyPatch, instance: None) -> None:
    monkeypatch.setattr(gateway_link, "sync", lambda: setattr(gateway_link.LINK, "answer", {"listening": {}}))
    monkeypatch.setattr(gateway_link.settings, "gateway_mode", "service", raising=False)
    assert not gateway_link.confirm(NAME, 2, timeout=0.05, every=0.01)


def test_confirm_survives_routes_that_cannot_be_written(monkeypatch: pytest.MonkeyPatch, instance: None) -> None:
    def broken() -> None:
        gateway_link.LINK.answer = {"listening": {}}
        raise FileNotFoundError("the gateway folder is gone")

    monkeypatch.setattr(gateway_link, "sync", broken)
    monkeypatch.setattr(gateway_link.settings, "gateway_mode", "service", raising=False)
    assert not gateway_link.confirm(NAME, 2, timeout=0.05, every=0.01)  # not confirmed: the update falls back


def test_embedded_mode_confirms_at_once(monkeypatch: pytest.MonkeyPatch, instance: None) -> None:
    monkeypatch.setattr(gateway_link.settings, "gateway_mode", "embedded", raising=False)
    assert gateway_link.confirm(NAME, 9, timeout=0.01)


# ---------------------------------------------------------------- old websockets and running requests


def _server(who: str, slow: asyncio.Event | None = None) -> web.Application:
    async def socket(request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        async for message in ws:
            if message.type == WSMsgType.TEXT:
                await ws.send_str(f"{request.app[WHO]}:{message.data}")
        return ws

    async def page(request: web.Request) -> web.Response:
        if slow is not None and request.path == "/slow":
            await slow.wait()
        return web.json_response({"server": request.app[WHO]})

    app = web.Application()
    app[WHO] = who
    app.router.add_get("/websocket", socket)
    app.router.add_route("*", "/{tail:.*}", page)
    return app


def test_switching_closes_old_websockets_with_1012_and_counts_running_requests() -> None:
    async def main() -> None:
        release = asyncio.Event()
        old, new = TestServer(_server("old", release)), TestServer(_server("new"))
        await old.start_server()
        await new.start_server()
        _instance(ODOO_PORT=old.port, ODOO_NEXT_PORT=new.port)
        await gateway._create_session()
        app = web.Application()
        app[gateway.INSTANCE] = NAME
        app.router.add_route("*", "/{tail:.*}", gateway._handle)
        client = TestClient(TestServer(app))
        await client.start_server()
        try:
            ws = await client.ws_connect("/websocket")
            await ws.send_str("hi")
            assert (await ws.receive(timeout=5)).data == "old:hi"
            slow = asyncio.ensure_future(client.get("/slow"))
            for _ in range(100):
                if gateway.in_flight(NAME, old.port):
                    break
                await asyncio.sleep(0.01)
            assert gateway.in_flight(NAME, old.port) == 1
            STATE.update(NAME, deploy={"serving": "candidate", "generation": 1})
            assert (await (await client.get("/web/login")).json())["server"] == "new"
            assert await gateway.retire(NAME, {new.port}) == 1
            closed = await ws.receive(timeout=5)
            assert closed.type == WSMsgType.CLOSE and closed.data == 1012
            release.set()
            assert (await (await slow).json())["server"] == "old"  # the running request finished on the old Odoo
            assert gateway.in_flight(NAME, old.port) == 0
            again = await client.ws_connect("/websocket")
            await again.send_str("hi")
            assert (await again.receive(timeout=5)).data == "new:hi"
            await again.close()
            await ws.close()
        finally:
            await client.close()
            assert gateway._SESSION is not None
            await gateway._SESSION.close()
            await old.close()
            await new.close()
            _remove()

    asyncio.run(main())
