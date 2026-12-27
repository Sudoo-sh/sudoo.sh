"""Visitors of an instance that installs modules or hangs get a page at once (instances/stall.py quiet, gateway.py,
gateway_link.py, gateway_service.py, status_pages.py), and the instance itself is not asked meanwhile."""

from __future__ import annotations

import asyncio
import json
import shutil
import time
from collections.abc import Iterator
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from sudoo.config import live
from sudoo.core.state import STATE
from sudoo.instances import gateway, gateway_link, gateway_service, stall, store

NAME = "gw-quiet"
PROGRESS = {"module": "secret_module", "number": 100, "of": 200, "since": 0.0, "at": 0.0}


def _instance(port: int) -> None:
    folder = store.folder(NAME)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "docker-compose.yml").write_text("services: {}\n")
    store.write_env(NAME, {"GATEWAY_PORT": 1, "ODOO_PORT": port})


@pytest.fixture(autouse=True)
def instance(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    # the panel's own loop may run already, started by another test: it would forget what these tests put there
    monkeypatch.setattr(stall, "check", lambda now=None: None)
    stall._CASES.clear()
    _instance(28111)
    yield
    stall._CASES.clear()
    live.change({"stall_page_seconds": None})
    shutil.rmtree(store.folder(NAME), ignore_errors=True)
    STATE.remove(NAME)


def _case(age: float = 60, state: str = stall.WORKING, progress: dict[str, Any] | None = PROGRESS) -> None:
    now = time.time()
    stall._CASES[NAME] = stall.Case(since=now - age, state=state, moved=now, progress=progress, checked=now)


def _served() -> gateway.Quiet | None:
    """As the gateway service reads it."""
    routes = gateway_service.parse_routes(json.loads(gateway_link.build_routes("service")))
    return routes.instances[NAME][1].quiet


def test_one_that_installs_has_a_page_and_both_gateways_know_it() -> None:
    assert _served() is None and gateway.PanelHost().route(NAME).quiet is None  # type: ignore[union-attr]
    _case()
    found = _served()
    assert found is not None and (found.page, found.number, found.of) == ("installing", 100, 200)
    assert 60 <= found.until - time.time() <= 180
    assert gateway.PanelHost().route(NAME).quiet == found  # type: ignore[union-attr]


def test_a_short_wait_and_an_ordinary_start_have_none() -> None:
    _case(age=5)
    assert _served() is None  # a small app takes seconds: the visit waits for it
    _case(progress=None)
    assert _served() is None  # it starts, or works on something nobody can name
    _case(progress=None, state=stall.STUCK)
    assert _served().page == "unanswered"  # type: ignore[union-attr]
    live.change({"stall_page_seconds": 0})
    assert _served() is None


@pytest.mark.parametrize("bad", [{"page": "gone"}, {"until": "later"}, {"number": -1}, {"of": True}])
def test_a_bad_entry_in_routes_json_is_refused(bad: dict[str, Any]) -> None:
    entry = {"page": "installing", "since": 1.0, "until": 2.0, "number": 1, "of": 2, **bad}
    routes = {NAME: {"gateway_port": 1, "odoo_port": 2, "quiet": entry}}
    text = gateway_service.routes_document("service", gateway_service.Edge(), {}, routes)
    with pytest.raises(ValueError):
        gateway_service.parse_routes(json.loads(text))


def test_visits_get_the_page_and_the_instance_is_not_asked() -> None:
    asked: list[str] = []

    async def page(request: web.Request) -> web.Response:
        asked.append(request.path)
        return web.json_response({"served": True})

    async def scenario() -> None:
        app = web.Application()
        app.router.add_route("*", "/{tail:.*}", page)
        odoo = TestServer(app)
        await odoo.start_server()
        _instance(odoo.port or 0)
        await gateway._create_session()
        front = web.Application()
        front[gateway.INSTANCE] = NAME
        front.router.add_route("*", "/{tail:.*}", gateway._handle)
        client = TestClient(TestServer(front))
        await client.start_server()
        try:
            _case()
            answer = await client.get("/odoo", headers={"Accept": "text/html"})
            text = await answer.text()
            assert answer.status == 503 and "Installing apps" in text and "100 of 200" in text
            assert "secret_module" not in text  # what is installed is not the visitors' business
            status = await (await client.get("/__sudoo/status")).json()
            assert status["state"] == "installing" and status["overall"] == 49
            assert "secret_module" not in json.dumps(status)
            _case(state=stall.STUCK)
            assert "Not answering" in await (await client.get("/odoo", headers={"Accept": "text/html"})).text()
            assert asked == []
            # the panel is gone, or the round that looks at it stopped: visitors go to the instance again
            stall._CASES[NAME].checked -= 600
            assert (await (await client.get("/odoo")).json())["served"] is True
            _case()
            stall._CASES.clear()  # it answers again
            assert (await (await client.get("/__sudoo/status")).json())["state"] == "ready"
        finally:
            await client.close()
            assert gateway._SESSION is not None
            await gateway._SESSION.close()
            await odoo.close()

    asyncio.run(scenario())
