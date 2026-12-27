"""An installation that hangs, on a real Odoo 17 made the way the panel makes one, measured by the monitor and served by
the gateway (instances/stall.py): visitors get the page, the reason and its place are found, and once the installation
goes on by itself everything is as before, the request that started it included.

Skipped unless SUDOO_DOCKER_TESTS=1, like test_seamless_docker.py, whose instance it uses.

    SUDOO_DOCKER_TESTS=1 uv run pytest tests/test_stall_docker.py
"""

from __future__ import annotations

import contextlib
import json
import os
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from typing import Any

import pytest

from sudoo import frameworks
from sudoo.config import live
from sudoo.core import jobs
from sudoo.instances import monitor, stall, store
from sudoo.web.v1 import resources
from test_seamless_docker import NAME, Visitor, instance  # noqa: F401 - the fixture

pytestmark = pytest.mark.skipif(
    os.environ.get("SUDOO_DOCKER_TESTS") != "1", reason="needs Docker (SUDOO_DOCKER_TESTS=1)"
)

HANGS_SECONDS = 110
HOOK = f"""import time


def hang(env):
    time.sleep({HANGS_SECONDS})
"""
PRINTS = """import subprocess


def hang(env):
    subprocess.run(["sh", "-c", "sleep 3600 & wait"], capture_output=True)
"""


@pytest.fixture(autouse=True)
def settings_as_they_were() -> Iterator[None]:
    yield
    live.change({"stall_minutes": None, "stall_page_seconds": None})


def _module(name: str, code: str) -> None:
    folder = store.addons_dir(NAME) / name
    folder.mkdir()
    (folder / "__init__.py").write_text(code)
    (folder / "__manifest__.py").write_text(repr({"name": name, "depends": ["base"], "post_init_hook": "hang"}))


def _get(port: int, path: str) -> tuple[int, str]:
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers={"Accept": "text/html"})
    try:
        with urllib.request.urlopen(request, timeout=20) as answer:
            return answer.status, answer.read().decode()
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode()


def test_an_installation_that_hangs_and_goes_on(instance: dict[str, Any]) -> None:  # noqa: F811
    _module("stall_probe", HOOK)
    live.change({"stall_minutes": 1, "stall_page_seconds": 5})
    port = instance["gateway_port"]
    admin = Visitor(port)
    admin.sign_in()

    def call(method: str, *args: Any) -> Any:
        params = {"model": "ir.module.module", "method": method, "args": list(args), "kwargs": {}}
        return admin.rpc("/web/dataset/call_kw", params)["result"]

    call("update_list")
    [module] = call("search", [["name", "=", "stall_probe"]])
    monitor.collect()
    stall.check()
    assert monitor.status(NAME) == "online" and resources.not_answering(NAME) is None

    ended: dict[str, Any] = {}

    def install() -> None:
        body = {"model": "ir.module.module", "method": "button_immediate_install", "args": [[module]], "kwargs": {}}
        data = json.dumps({"jsonrpc": "2.0", "method": "call", "params": body}).encode()
        request = urllib.request.Request(
            admin.base + "/web/dataset/call_button", data, {"Content-Type": "application/json"}
        )
        with admin.opener.open(request, timeout=300) as answer:
            ended["answer"] = json.loads(answer.read())

    thread = threading.Thread(target=install, daemon=True)
    thread.start()
    started, states, pages, last = time.time(), [], [], None
    while time.time() - started < HANGS_SECONDS + 90:
        monitor.collect()
        stall.check()
        found = resources.not_answering(NAME)
        state = found["state"] if found else "answers"
        if state != (states[-1][0] if states else None):
            states.append((state, round(time.time() - started)))
        if found and found["state"] == "stuck":
            last = found
        if stall.quiet(NAME):
            status, text = _get(port, "/odoo")
            assert status == 503
            title = text.partition("<h1>")[2].partition("</h1>")[0]
            if title not in pages:
                pages.append(title)
        if ended and state == "answers":
            break
        time.sleep(3)
    print("states", states, "pages", pages, "found", last)
    assert last is not None, states
    assert last["progress"]["module"] == "stall_probe"
    assert (last["cause"]["kind"], last["cause"]["module"], last["cause"]["line"]) == ("sleep", "stall_probe", 5)
    assert pages == ["Installing apps", "Not answering"]
    # it went on by itself: the request that installed got its answer through the gateway, and visitors reach it again
    assert "error" not in ended["answer"], ended
    assert states[-1][0] == "answers"
    assert _get(port, "/web/login")[0] == 200
    assert call("search_count", [["name", "=", "stall_probe"], ["state", "=", "installed"]]) == 1


def test_the_ways_out(instance: dict[str, Any]) -> None:  # noqa: F811
    """Ending the program an installation waits for lets it finish; stopping the installation leaves an instance that
    answers, with the module as it was before, where a plain restart would hang again."""
    _module("stall_print", PRINTS)
    _module("stall_sleep", HOOK.replace(str(HANGS_SECONDS), "3600"))
    live.change({"stall_minutes": 1})
    admin = Visitor(instance["gateway_port"])
    admin.sign_in()

    def call(method: str, *args: Any) -> Any:
        params = {"model": "ir.module.module", "method": method, "args": list(args), "kwargs": {}}
        return admin.rpc("/web/dataset/call_kw", params)["result"]

    def install_until_stuck(name: str) -> dict[str, Any]:
        [module] = call("search", [["name", "=", name]])
        threading.Thread(target=lambda: _quietly(call, "button_immediate_install", [module]), daemon=True).start()
        until = time.time() + 150
        while time.time() < until:
            monitor.collect()
            stall.check()
            found = resources.not_answering(NAME)
            if found and found["state"] == "stuck":
                return found
            time.sleep(3)
        raise AssertionError("it was never stuck")

    def out(way: str) -> jobs.Job:
        job = jobs.start(NAME, stall.UNBLOCK, "restart", frameworks.of(NAME).unblock, NAME, way)
        until = time.time() + 200
        while job.status in ("queued", "running") and time.time() < until:
            time.sleep(1)
        print(way, job.status, [s["title"] for s in job.steps], [n["text"] for n in job.notes])
        assert job.status == "success", "".join(job.log)[-3000:]
        monitor.collect()
        stall.check()
        assert resources.not_answering(NAME) is None and _get(instance["gateway_port"], "/web/login")[0] == 200
        return job

    def state(name: str) -> str:
        return str(call("search_read", [["name", "=", name]], ["state"])[0]["state"])

    call("update_list")
    found = install_until_stuck("stall_print")
    print(found)
    assert found["ways"] == ["end_program", "start_clean"] and found["cause"]["program"] == "sh"
    out("end_program")
    assert state("stall_print") == "installed"
    found = install_until_stuck("stall_sleep")
    assert found["ways"] == ["start_clean"]
    job = out("start_clean")
    assert any("stall_sleep" in note["text"] for note in job.notes)
    assert state("stall_sleep") == "uninstalled" and state("stall_print") == "installed"


def _quietly(work: Any, *args: Any) -> None:
    with contextlib.suppress(Exception):  # the request ends with the Odoo that is stopped
        work(*args)
