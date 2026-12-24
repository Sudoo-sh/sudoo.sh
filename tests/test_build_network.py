"""A build is shut in, or it does not start (engines/build_network.py). Docker is replaced by one that remembers."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from sudoo.core.jobs import CommandFailed, Job, JobError
from sudoo.engines import build_network, docker_build
from sudoo.engines.build_network import EXIT, INSIDE, OUTSIDE, Filter

FILTER = Filter("443,80", "", "", "", "THE_SETTING")
HEAD = "Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\t\tMTU\tWindow\tIRTT\n"
LOCAL = "eth0\t000014AC\t00000000\t0001\t0\t0\t0\t0000FFFF\t0\t0\t0\n"
DEFAULT = "eth0\t00000000\t010014AC\t0003\t0\t0\t0\t00000000\t0\t0\t0\n"


class Server:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.calls: list[tuple[str, ...]] = []
        self.definition: dict[str, Any] = {}
        self.networks, self.shut, self.routes = f"{INSIDE} ", "true isolated\n", HEAD + LOCAL
        self.answer, self.image, self.build_fails = "HTTP/1.1 403 Forbidden\r\n", "sha256:abc\n", False
        self.exit = "echo ready 172.20.0.2:3128; cat"
        self.processes: list[subprocess.Popen[str]] = []
        monkeypatch.setattr(docker_build, "docker", self.docker)
        monkeypatch.setattr(build_network, "_start", self.start)
        monkeypatch.setattr(Job, "run", lambda job, cmd, timeout=None, input=None: self.run(cmd, input))
        monkeypatch.setattr(Job, "run_unchecked", lambda job, cmd, timeout=None, input=None: self.run(cmd, input))

    def start(self, image: str, wanted: Filter, seconds: float) -> subprocess.Popen[str]:
        self.calls.append(("start", image))
        pipe = subprocess.PIPE
        self.processes.append(subprocess.Popen(["sh", "-c", self.exit], stdin=pipe, stdout=pipe, text=True))
        return self.processes[-1]

    def run(self, cmd: list[str], text: str | None) -> int:
        self.calls.append(tuple(cmd[1:]))
        if "bake" in cmd:
            assert self.processes[-1].poll() is None if self.processes else True
            self.definition = json.loads(text or "")
            if self.build_fails:
                raise CommandFailed("command failed: docker buildx bake")
        return 0

    def docker(self, *args: str, timeout: float = 60) -> subprocess.CompletedProcess[str]:
        self.calls.append(args)
        out, code = "", 0
        if args[:3] == ("inspect", "--type", "container"):
            out, code = self.image, 0 if self.image else 1
        elif args[0] == "inspect":
            out = self.networks
        elif args[:2] == ("network", "inspect"):
            out = self.shut
        elif args[0] == "exec":
            out = self.routes if "cat" in args else self.answer
        return subprocess.CompletedProcess(args, code, out, "")

    def built(self) -> bool:
        return any("bake" in call for call in self.calls)


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Server:
    return Server(monkeypatch)


def build(network: Filter | None = FILTER) -> Job:
    job = Job("shop", "Build", "build", "x")
    docker_build.build(
        job,
        {"target": {"a": {"args": {"X": "1"}}, "b": {}}},
        [],
        memory="3g",
        memory_setting="THE_LIMIT",
        cache_gb=1,
        timeout=60,
        timeout_setting="THE_TIME",
        network=network,
    )
    return job


def test_everything_a_build_asks_for_goes_through_its_exit(server: Server) -> None:
    build()
    url = "http://172.20.0.2:3128"
    ways = {"HTTP_PROXY": url, "HTTPS_PROXY": url, "NO_PROXY": "localhost,127.0.0.1"}
    assert server.definition["target"] == {"a": {"args": {"X": "1", **ways}}, "b": {"args": ways}}
    create = next(call for call in server.calls if call[:2] == ("buildx", "create"))
    assert {f"network={INSIDE}", f"env.HTTPS_PROXY={url}"} <= set(create)
    made = [call for call in server.calls if call[:2] == ("network", "create")]
    assert "--internal" in made[0] and f"{build_network.ISOLATED}=isolated" in made[0] and made[0][-1] == INSIDE
    assert "--internal" not in made[1] and made[1][-1] == OUTSIDE
    # the exit alone gets the way to the internet
    assert [call for call in server.calls if call[:2] == ("network", "connect")] == [
        ("network", "connect", OUTSIDE, EXIT)
    ]


def test_nothing_is_left_after_a_build(server: Server) -> None:
    server.build_fails = True
    with pytest.raises(CommandFailed):
        build()
    assert server.processes[0].poll() is not None
    assert server.calls[-3:] == [("rm", "--force", EXIT), ("network", "rm", INSIDE), ("network", "rm", OUTSIDE)]
    # what an earlier panel left is removed before anything is made
    assert server.calls.index(("rm", "--force", EXIT)) < server.calls.index(("start", "sha256:abc"))


@pytest.mark.parametrize(
    ("what", "value"),
    [
        ("networks", f"bridge {INSIDE} "), ("networks", "bridge "), ("networks", ""), ("shut", "false isolated\n"),
        ("shut", "true \n"), ("routes", HEAD + DEFAULT + LOCAL), ("routes", ""), ("answer", "HTTP/1.1 200 OK\r\n"),
        ("answer", ""), ("image", ""), ("exit", "echo no such module; exit 1"),
    ],
)  # fmt: skip
def test_a_build_that_is_not_shut_in_does_not_start(server: Server, what: str, value: str) -> None:
    setattr(server, what, value)
    with pytest.raises(JobError) as raised:
        build()
    said = f"{raised.value} {raised.value.hint}"
    assert "was not started" in said and "THE_SETTING" in said
    assert not any(word in said.lower() for word in ("docker", "container"))
    assert not server.built()


def test_a_network_that_cannot_be_made(server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    def docker(*args: str, timeout: float = 60) -> subprocess.CompletedProcess[str]:
        found = server.docker(*args)
        return subprocess.CompletedProcess(args, 1, "", "no") if args[:2] == ("network", "create") else found

    monkeypatch.setattr(docker_build, "docker", docker)
    with pytest.raises(JobError, match="was not started"):
        build()
    assert not server.built() and not server.processes


def test_what_was_refused_is_said(server: Server) -> None:
    server.exit = "echo refused 127.0.0.2:443; echo refused 10.0.0.5:443; echo ready 172.20.0.2:3128; cat"
    assert build().log.count("The build asked for 10.0.0.5:443, which it may not reach.\n") == 1
    server.build_fails = True
    with pytest.raises(JobError, match=r"may not reach: 10\.0\.0\.5:443$"):
        build()


def test_an_open_build_has_no_exit(server: Server) -> None:
    build(None)
    assert server.built() and not server.processes
    assert "args" not in server.definition["target"]["b"]


def test_an_image_that_was_named_is_used(server: Server) -> None:
    server.image = ""
    build(Filter("443", "", "", "our/panel:1", "THE_SETTING"))
    assert ("start", "our/panel:1") in server.calls


def test_the_panel_finds_the_image_it_runs_from(server: Server, tmp_path: Path) -> None:
    mounts = tmp_path / "mountinfo"
    mounts.write_text(f"1 2 8:1 /var/lib/docker/containers/{'a' * 64}/hosts /etc/hosts rw\n")
    assert build_network._own_image(server.docker, mounts) == "sha256:abc"
    assert server.calls[-1][-1] == "a" * 64
    mounts.write_text("1 2 8:1 / / rw\n")
    build_network._own_image(server.docker, mounts)
    assert server.calls[-1][-1] == "sudoo-panel"


def test_the_servers_own_public_addresses(tmp_path: Path) -> None:
    assert build_network.own_addresses(tmp_path) == []
    (tmp_path / "fib_trie").write_text(
        "Main:\n  +-- 0.0.0.0/0 3 0 5\n     |-- 0.0.0.0\n        /0 universe UNICAST\n"
        "     |-- 8.8.4.4\n        /32 host LOCAL\n     |-- 8.8.4.0\n        /24 link UNICAST\n"
        "     |-- 172.17.0.1\n        /32 host LOCAL\n"
    )
    (tmp_path / "if_inet6").write_text(
        "2a014f8000000000000000000000beef 02 40 00 80 eth0\nfe800000000000000000000000000001 02 40 20 80 eth0\n"
    )
    assert build_network.own_addresses(tmp_path) == ["2a01:4f80::beef", "8.8.4.4"]
