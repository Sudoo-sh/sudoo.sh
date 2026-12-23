"""The logs of an instance whose framework is not the default one: several programs, each with lines of its own form."""

from __future__ import annotations

import asyncio
import json
import sys
from collections.abc import Iterator
from typing import Any

import pytest
from aiohttp.test_utils import TestClient, TestServer
from flask.testing import FlaskClient
from tests.test_framework_lifecycle import NAME, World
from tests.test_framework_lifecycle import world as world

from sudoo.instances import integrity, log_lines, logs
from sudoo.web.v1 import log_stream

Client = tuple[FlaskClient, dict[str, str]]
REQUEST = '10.0.0.9 - - [23/Dec/2026:10:00:05 +0000] "GET /update-password?key=abc123&page=2 HTTP/1.1" 502 157 "-" "x"'
LINES = [
    "Booting with 2 workers...",
    "[2026-12-23 10:00:01 +0000] [7] [INFO] Listening at: http://0.0.0.0:8000 (7)",
    "2026-12-23 10:00:02,123 ERROR shop.api Something failed",
    "Site: one",
    "10:00:03 default: shop.tasks.send(user='a') (3f)",
    "10:00:04 [Job 3f]: exception raised while executing (shop.tasks.send)",
    "Traceback (most recent call last):",
    '  File "x.py", line 1, in send',
    "ValueError: no address",
    REQUEST,
]


@pytest.mark.parametrize(
    ("line", "level", "logger", "message"),
    [
        (LINES[1], "INFO", "", "Listening at: http://0.0.0.0:8000 (7)"),
        (LINES[2], "ERROR", "shop.api", "Something failed"),
        (LINES[4], "", "", "default: shop.tasks.send(user='a') (3f)"),
        ("2026/12/23 10:00:00 [warn] 12#12: *1 a response is buffered", "WARNING", "", None),
        ("2026/12/23 10:00:00 [emerg] 1#1: host not found", "CRITICAL", "", None),
        ("2026-12-23 10:00:00 0 [Note] mariadbd: ready", "INFO", "", "mariadbd: ready"),
        ("2026-12-23  1:00:00 0 [ERROR] InnoDB: no", None, None, None),  # not a time: it goes on with the line before
        ("2026-12-23 10:00:00+00:00 [Warn] [Entrypoint]: slow", "WARNING", "", "[Entrypoint]: slow"),
        (REQUEST, "ERROR", "", REQUEST),
        (REQUEST.replace(" 502 ", " 404 "), "INFO", "", None),
        ("Site: one", None, None, None),
        ('  File "x.py", line 1, in send', None, None, None),
    ],
)
def test_the_parts_of_a_line(line: str, level: str | None, logger: str | None, message: str | None) -> None:
    found = log_lines.parse(line)
    if level is None:
        assert found is None
        return
    assert found is not None and (found["level"], found["logger"]) == (level, logger)
    assert message is None or found["message"] == message


def test_what_opens_something_in_an_address_is_masked() -> None:
    assert "?key=***&page=2 " in log_lines.hide(REQUEST) and "abc123" not in log_lines.hide(REQUEST)
    assert log_lines.hide("GET /x?a=1&reset_password_key=s3cret&api_token=t") == (
        "GET /x?a=1&reset_password_key=***&api_token=***"
    )
    assert log_lines.hide("GET /app/item?view=list the key=5") == "GET /app/item?view=list the key=5"


@pytest.fixture
def written(world: World, monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    lines = [f"2026-12-23T10:00:0{number}.5Z {line}" for number, line in enumerate(LINES)]
    asked: list[str] = []

    def command(name: str, service: str, *more: object, **options: object) -> list[str]:
        asked.append(service)
        return [sys.executable, "-c", "import sys; print(sys.argv[1])", "\n".join(lines)]

    monkeypatch.setattr(world.engine, "logs_cmd", command)
    monkeypatch.setattr(integrity, "record", lambda name: {"spec": {"services": {"web": {}}}})  # without a worker
    yield asked


def test_the_logs_there_are(admin: Client, written: list[str]) -> None:
    answer: Any = admin[0].get(f"/api/v1/instances/{NAME}/logs/files").json
    assert [log["name"] for log in answer["data"]] == ["web.log"]
    for path in ("entries", "download"):
        refused: Any = admin[0].get(f"/api/v1/instances/{NAME}/logs/{path}?log=odoo.log")
        assert refused.status_code == 400 and "web.log" in refused.json["detail"]
    assert written == []


def test_reading_a_log(admin: Client, written: list[str]) -> None:
    def read(query: str = "") -> list[dict[str, object]]:
        answer: Any = admin[0].get(f"/api/v1/instances/{NAME}/logs/entries?{query}").json
        return list(answer["data"])

    found = read("log=web.log")
    assert [entry["level"] for entry in found] == [None, "INFO", "ERROR", None, "ERROR", "ERROR"]
    assert found[2]["logger"] == "shop.api" and str(found[2]["text"]).endswith("\nSite: one")
    assert found[2]["message"] == "Something failed" and found[4]["traceback"]
    assert found == read()  # without a name: the first there is
    assert "abc123" not in json.dumps(found) and written[0] == "web"
    assert len(read("level=ERROR")) == 3 and len(read("tracebacks=1")) == 1
    assert len(read("since=2026-12-23T10:00:05Z")) == 2  # by the engine's time, on every line
    assert len(read("logger=shop")) == 1


def test_the_end_of_the_log_and_a_download(admin: Client, written: list[str]) -> None:
    for path in ("logs", "logs/download"):
        answer: Any = admin[0].get(f"/api/v1/instances/{NAME}/{path}")
        text = answer.json["data"]["text"] if path == "logs" else answer.text
        assert "ValueError: no address" in text and "abc123" not in text and "2026-12-23T" not in text


def test_following_a_log(admin: Client, written: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo.web.v1 import events

    user = {"name": "admin1", "role": "super_admin"}
    monkeypatch.setattr(events, "_caller", lambda request: (user, None, None))

    async def follow(query: str) -> tuple[int, str]:
        from aiohttp import web

        app = web.Application()
        log_stream.add_routes(app)
        async with TestClient(TestServer(app)) as client:
            answer = await client.get(log_stream.PATH.format(name=NAME) + query)
            return answer.status, await answer.text()

    status, text = asyncio.run(follow("?log=web.log&level=ERROR"))
    [frame] = [part for part in text.split("\n\n") if "event: lines" in part]
    data = json.loads(frame.split("data: ", 1)[1])
    assert status == 200 and "abc123" not in text
    assert data["lines"][0] == LINES[2] and data["heads"][0] == {
        "level": "ERROR", "logger": "shop.api", "message": "Something failed",
    }  # fmt: skip
    assert data["heads"][1] is None and len(data["heads"]) == len(data["lines"]) == len(data["ids"])
    assert asyncio.run(follow("?log=odoo.log"))[0] == 400


def test_the_names_of_the_default_framework_stay(world: World) -> None:
    assert logs.names("not-there") == logs.NAMES
