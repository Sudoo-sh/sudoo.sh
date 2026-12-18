"""The gateway's hold while an upgrade is applied (instances/seamless_upgrade.py): new visits wait up to
SEAMLESS_HOLD_SECONDS from the start of the hold and reach Odoo as soon as it is released; after that they get the
"Updating, back in about N minutes" page (503 with Retry-After) instead of an error (instances/gateway.py,
status_pages.py, gateway_link.py, gateway_service.py)."""

from __future__ import annotations

import asyncio
import json
import shutil
import time
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from sudoo.core.state import STATE
from sudoo.instances import gateway, gateway_link, gateway_service, status_pages, store

NAME = "gw-hold"


def _instance(**env: Any) -> None:
    folder = store.folder(NAME)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "docker-compose.yml").write_text("services: {}\n")
    store.write_env(NAME, {"GATEWAY_PORT": 1, "ODOO_PORT": 2, **env})


@pytest.fixture
def instance() -> Any:
    _instance(ODOO_PORT=28101)
    yield
    shutil.rmtree(store.folder(NAME), ignore_errors=True)
    STATE.remove(NAME)


def _hold(since: float | None = None, seconds: int = 20, minutes: int = 3) -> dict[str, Any]:
    return {"since": time.time() if since is None else since, "seconds": seconds, "minutes": minutes}


def test_the_route_carries_the_hold(instance: None) -> None:
    host = gateway.PanelHost()
    assert host.route(NAME) == gateway.Route(28101)
    hold = _hold(since=100.0)
    STATE.update(NAME, deploy={"phase": "holding", "serving": "normal", "generation": 2, "hold": hold})
    assert host.route(NAME) == gateway.Route(28101, generation=2, hold=gateway.Hold(100.0, 20, 3))


def test_routes_json_carries_the_hold(instance: None) -> None:
    STATE.update(NAME, deploy={"serving": "normal", "generation": 5, "hold": _hold(since=50.0, seconds=7, minutes=1)})
    routes = gateway_service.parse_routes(json.loads(gateway_link.build_routes("service")))
    assert routes.instances[NAME][1].hold == gateway.Hold(50.0, 7, 1)
    STATE.update(NAME, deploy=None)
    routes = gateway_service.parse_routes(json.loads(gateway_link.build_routes("service")))
    assert routes.instances[NAME][1].hold is None


def test_a_bad_hold_in_routes_json_is_refused() -> None:
    edge = gateway_service.Edge()
    text = gateway_service.routes_document("service", edge, {}, {NAME: {"gateway_port": 1, "odoo_port": 2}})
    bad = json.loads(text)
    bad["instances"][NAME]["hold"] = {"since": "soon", "seconds": 20, "minutes": 1}
    with pytest.raises(ValueError):
        gateway_service.parse_routes(bad)


def test_the_updating_page_in_english_and_arabic() -> None:
    from aiohttp.test_utils import make_mocked_request

    hold = gateway.Hold(time.time(), 20, 4)
    browser = make_mocked_request("GET", "/web", headers={"Accept": "text/html", "Accept-Language": "en"})
    answer = status_pages.render_updating(browser, NAME, hold)
    assert answer.status == 503 and answer.headers["Retry-After"].isdigit()
    assert 5 <= int(answer.headers["Retry-After"]) <= 240
    text = answer.text or ""
    assert "Updating" in text and "back in about 4 minutes" in text and 'data-kind="updating"' in text
    arabic = make_mocked_request("GET", "/web", headers={"Accept": "text/html", "Accept-Language": "ar"})
    text = status_pages.render_updating(arabic, NAME, hold).text or ""
    assert 'dir="rtl"' in text and "جارٍ التحديث" in text and "4" in text
    client = make_mocked_request("POST", "/jsonrpc", headers={"Accept": "application/json"})
    plain = status_pages.render_updating(client, NAME, hold)
    assert plain.status == 503 and "Updating" in (plain.text or "") and plain.headers["Retry-After"].isdigit()
    assert status_pages.status_json(status_pages.Situation("updating", hold.since))["state"] == "updating"


def _odoo() -> web.Application:
    async def page(request: web.Request) -> web.Response:
        return web.json_response({"served": True})

    app = web.Application()
    app.router.add_route("*", "/{tail:.*}", page)
    return app


def _run(scenario: Any) -> None:
    async def main() -> None:
        odoo = TestServer(_odoo())
        await odoo.start_server()
        _instance(ODOO_PORT=odoo.port)
        await gateway._create_session()
        app = web.Application()
        app[gateway.INSTANCE] = NAME
        app.router.add_route("*", "/{tail:.*}", gateway._handle)
        client = TestClient(TestServer(app))
        await client.start_server()
        try:
            await scenario(client)
        finally:
            await client.close()
            assert gateway._SESSION is not None
            await gateway._SESSION.close()
            await odoo.close()
            shutil.rmtree(store.folder(NAME), ignore_errors=True)
            STATE.remove(NAME)

    asyncio.run(main())


def test_a_held_visit_reaches_odoo_once_the_hold_is_released() -> None:
    async def scenario(client: TestClient) -> None:
        STATE.update(NAME, deploy={"phase": "holding", "serving": "normal", "generation": 1, "hold": _hold(seconds=10)})
        visit = asyncio.ensure_future(client.get("/web"))
        await asyncio.sleep(0.6)
        assert not visit.done()  # held, not refused
        STATE.update(NAME, deploy={"phase": "upgrading", "serving": "normal", "generation": 2, "hold": None})
        answer = await asyncio.wait_for(visit, 5)
        assert answer.status == 200 and (await answer.json())["served"] is True

    _run(scenario)


def test_after_the_hold_time_visitors_get_the_updating_page_never_an_error() -> None:
    async def scenario(client: TestClient) -> None:
        STATE.update(NAME, deploy={"serving": "normal", "generation": 1, "hold": _hold(time.time() - 1, 1, 2)})
        began = time.monotonic()
        answer = await client.get("/web", headers={"Accept": "text/html"})
        assert time.monotonic() - began < 1  # the hold time is over: the page at once
        assert answer.status == 503 and answer.headers["Retry-After"].isdigit()
        assert "back in about 2 minutes" in await answer.text()
        status = await client.get(status_pages.STATUS_PATH)
        assert (await status.json())["state"] == "updating"
        STATE.update(NAME, deploy=None)
        assert (await client.get("/web")).status == 200

    _run(scenario)
