"""The containers the panel looks at (instances/containers.py) are read by name at every look and listed rarely: a
crash, a stop, a start or a lack of memory shows at once, a new or renamed container as soon as it is told, anything
missed at the next listing. Without the stream, every look lists."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from typing import Any

import pytest
from tests.instance_helpers import clear, make_instance

from sudoo.config import live, settings
from sudoo.instances import containers, integrity, monitor, odoo, store

NAME = "shop"
ODOO, DB, NEXT = "odoo-shop-odoo-1", "odoo-shop-db-1", "odoo-shop_next-odoo-1"
CONNECTOR = f"{settings.connector_prefix}shop"
NOW = 1_800_000_000.0


class Server:
    """What runs on the server; the stand-in for the program that is asked."""

    def __init__(self) -> None:
        self.there: dict[str, dict[str, Any]] = {}
        self.asked: list[str] = []
        self.down = False

    def add(self, name: str, project: str = "", status: str = "running", **labels: str) -> None:
        if project:
            labels[containers.COMPOSE_PROJECT] = project
        self.there[name] = {"Name": f"/{name}", "Config": {"Labels": labels},
                            "State": {"Status": status, "Running": status == "running"}}  # fmt: skip

    def set(self, name: str, **state: Any) -> None:
        self.there[name]["State"].update(state)

    def run(self, cmd: list[str], timeout: float) -> tuple[int, str]:
        self.asked.append("list" if cmd[1] == "ps" else "read")
        if self.down:
            return 1, ""
        if cmd[1] == "ps":
            rows = [(n, ",".join(f"{k}={v}" for k, v in c["Config"]["Labels"].items())) for n, c in self.there.items()]
            return 0, "\n".join("\t".join(row) for row in rows)
        assert cmd[:3] == ["docker", "container", "inspect"]  # never an image or a network of the same name
        found = [self.there[name] for name in cmd[3:] if name in self.there]
        return int(len(found) < len(cmd[3:])), json.dumps(found)

    def tell(self, name: str) -> None:
        containers.WATCH.note(json.dumps({"name": name, **self.there[name]["Config"]["Labels"]}))


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Iterator[Server]:
    made: list[str] = []
    make_instance(made, NAME, "development")
    found = Server()
    found.add(ODOO, "odoo-shop")
    found.add(DB, "odoo-shop")
    monkeypatch.setattr(containers, "_run", found.run)
    monkeypatch.setattr(store, "names", lambda: [NAME])
    monkeypatch.setattr(integrity, "_connector_name", lambda name: CONNECTOR)
    monkeypatch.setattr(containers, "_known", set())
    monkeypatch.setattr(containers, "_new", set())
    monkeypatch.setattr(containers, "_listed_at", None)
    monkeypatch.setattr(containers.WATCH, "running", True)
    yield found
    live.change({"container_list_seconds": None})
    clear(made)


def test_everything_is_listed_once_a_minute_and_read_every_time(
    server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert settings.container_list_seconds == 60
    clock = [1000.0]
    monkeypatch.setattr(containers.time, "monotonic", lambda: clock[0])
    for _ in range(24):  # two minutes of measurements
        assert set(containers.look()) == {ODOO, DB}
        clock[0] += 5
    assert server.asked.count("list") == 2 and server.asked.count("read") == 24


@pytest.mark.parametrize("seconds", [0, 5])
def test_0_or_the_measurements_own_interval_lists_every_time(server: Server, seconds: int) -> None:
    live.change({"container_list_seconds": seconds})
    for _ in range(3):
        containers.look()
    assert server.asked.count("list") == 3


def test_what_happens_to_a_known_container_shows_at_the_next_look(server: Server) -> None:
    containers.look()
    server.asked.clear()
    for state in (
        {"Status": "exited", "Running": False, "ExitCode": 1},  # crashed
        {"Status": "running", "Running": True},  # started again
        {"Status": "exited", "Running": False, "ExitCode": 137, "OOMKilled": True},  # out of memory
        {"Status": "restarting", "Running": True, "Restarting": True},
        {"Status": "paused", "Running": True, "Restarting": False, "Paused": True},
    ):
        server.set(ODOO, **state)
        assert containers.status(containers.look()[ODOO]) == state["Status"]
    assert "list" not in server.asked


def test_a_name_that_is_gone_is_missing_alone(server: Server) -> None:
    server.add("odoo-shop-extra", "odoo-shop")
    assert set(containers.look()) == {ODOO, DB, "odoo-shop-extra"}
    del server.there["odoo-shop-extra"], server.there[DB]
    assert set(containers.look()) == {ODOO}
    server.add(DB, "odoo-shop")  # made again by a job: its name is always read
    assert set(containers.look()) == {ODOO, DB}
    assert server.asked.count("list") == 1


def test_an_updates_second_copy_and_the_connector_are_read_without_being_told(server: Server) -> None:
    containers.look()
    server.add(NEXT, "odoo-shop_next")
    server.add(CONNECTOR)
    found = containers.look()
    assert {NEXT, CONNECTOR} <= set(found) and server.asked.count("list") == 1
    assert monitor._candidate_containers(found) == {NAME: [NEXT]}
    server.set(NEXT, Status="exited", Running=False)
    assert monitor._candidate_containers(containers.look()) == {}


def test_a_container_made_or_renamed_is_read_once_told(server: Server) -> None:
    containers.look()
    server.add("odoo-shop_next-odoo-run-1a2b", "odoo-shop_next")  # a job's one-off container
    server.add("pretender", **{odoo.LABEL_INSTANCE: NAME})
    server.add("someones-database", maintainer="x")
    for name in ("odoo-shop_next-odoo-run-1a2b", "pretender", "someones-database"):
        server.tell(name)
    assert set(containers.look()) == {ODOO, DB, "odoo-shop_next-odoo-run-1a2b", "pretender"}
    assert integrity._strangers(NAME, containers.look(), CONNECTOR) == ["pretender"]
    server.there["renamed"] = {**server.there.pop("pretender"), "Name": "/renamed"}
    server.tell("renamed")
    assert {"renamed"} == set(containers.look()) - {ODOO, DB, "odoo-shop_next-odoo-run-1a2b"}
    assert server.asked.count("list") == 1


def test_one_told_while_the_listing_ran_is_kept(server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    def run(cmd: list[str], timeout: float) -> tuple[int, str]:
        answer = server.run(cmd, timeout)
        if cmd[1] == "ps":  # made just after the listing was put together
            server.add("late", "odoo-shop")
            server.tell("late")
        return answer

    monkeypatch.setattr(containers, "_run", run)
    assert "late" in containers.look()


def test_what_nobody_told_is_found_by_the_next_listing(server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    containers.look()
    server.add("pretender", **{odoo.LABEL_INSTANCE: NAME})
    assert "pretender" not in containers.look()
    assert "pretender" in containers.look(full=True)  # a job or another worker process, which needs to be certain
    del server.there["pretender"]
    containers.look()
    server.add("pretender", **{odoo.LABEL_INSTANCE: NAME})
    later = time.monotonic() + settings.container_list_seconds
    monkeypatch.setattr(containers.time, "monotonic", lambda: later)
    assert "pretender" in containers.look()


def test_without_the_stream_every_look_lists(server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(containers.WATCH, "running", False)  # another process, or one that could not start it
    containers.look()
    server.add("pretender", **{odoo.LABEL_INSTANCE: NAME})
    assert "pretender" in containers.look() and server.asked.count("list") == 2


def test_no_answer_forgets_nothing_and_is_asked_again(server: Server) -> None:
    server.add("extra", "odoo-shop")
    containers.look()
    server.down = True
    assert containers.look() == {}  # as before: nothing is known to run
    server.down = False
    assert set(containers.look()) == {ODOO, DB, "extra"} and server.asked.count("list") == 1


def test_the_stream_lists_again_when_it_starts_and_when_it_ended(
    server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Docker restarted: the stream ends, every look lists until it is back, and once more then."""
    containers.WATCH.running = False
    release, connected = threading.Event(), threading.Event()
    server.add("fresh", "odoo-shop")
    told = json.dumps({"name": "fresh", containers.COMPOSE_PROJECT: "odoo-shop"})

    class Stream:
        def __init__(self, cmd: list[str], **_: Any) -> None:
            assert cmd[:3] == ["docker", "events", "--since"] and float(cmd[3]) <= time.time()
            self.stdout = self.lines()

        def lines(self) -> Iterator[str]:
            yield "not json\n"
            yield told + "\n"
            connected.set()
            release.wait(10)

        def __enter__(self) -> Stream:
            return self

        def __exit__(self, *_: object) -> None: ...

        def terminate(self) -> None: ...

    monkeypatch.setattr(containers.subprocess, "Popen", Stream)
    containers._listed_at = time.monotonic()
    follower = threading.Thread(target=containers.WATCH.follow, daemon=True)
    follower.start()
    try:
        assert connected.wait(10) and containers.WATCH.running and "fresh" in containers._known
        containers.look()
        containers.look()
        assert server.asked.count("list") == 1
    finally:
        release.set()
        follower.join(10)
    assert not containers.WATCH.running
    containers.look()
    containers.look()
    assert server.asked.count("list") == 3


def test_instances_of_another_engine_are_not_asked_about(server: Server) -> None:
    from sudoo import engines

    store.update_env(NAME, **{engines.ENV_KEY: engines.KUBERNETES})
    assert containers._expected() == set()


# ---------------------------------------------------------------- the state in words


def stamp(seconds_ago: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(NOW - seconds_ago)) + ".123456789Z"


NEVER = "0001-01-01T00:00:00Z"


@pytest.mark.parametrize(
    ("state", "words"),
    [
        ({"Running": True, "StartedAt": stamp(3 * 3600)}, "Up 3 hours"),
        ({"Running": True, "StartedAt": stamp(75), "Health": {"Status": "healthy"}}, "Up About a minute (healthy)"),
        ({"Running": True, "StartedAt": stamp(20), "Health": {"Status": "starting"}}, "Up 19 seconds (health: starting)"),
        ({"Running": True, "Paused": True, "StartedAt": stamp(86400 * 3)}, "Up 3 days (Paused)"),
        ({"Running": True, "Restarting": True, "ExitCode": 1, "StartedAt": stamp(9), "FinishedAt": stamp(6)},
         "Restarting (1) 5 seconds ago"),
        ({"ExitCode": 137, "StartedAt": stamp(9000), "FinishedAt": stamp(3700)}, "Exited (137) About an hour ago"),
        ({"StartedAt": NEVER, "FinishedAt": NEVER}, "Created"),
        ({"Dead": True, "StartedAt": stamp(9)}, "Dead"),
        ({}, ""),
    ],
)  # fmt: skip
def test_the_state_reads_as_a_listing_says_it(state: dict[str, Any], words: str) -> None:
    assert containers.uptime({"State": state}, NOW) == words


def test_the_start_is_read_anew_after_a_restart() -> None:
    assert containers.started_at({"State": {"StartedAt": stamp(0)}}) == pytest.approx(NOW, abs=1)
    assert containers.started_at({"State": {"StartedAt": NEVER}}) is None
    assert containers.moment("2027-01-15T08:00:00Z") == NOW


def test_an_instance_deleted_while_the_list_is_made_is_left_out(
    server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo import frameworks

    before = containers._expected()
    assert before
    services_of = frameworks.services_of

    def gone(name: str) -> tuple[str, ...]:
        raise FileNotFoundError(name)  # its .env was there a moment ago

    monkeypatch.setattr(frameworks, "services_of", gone)
    assert containers._expected() == set()
    monkeypatch.setattr(frameworks, "services_of", services_of)
    assert containers._expected() == before
