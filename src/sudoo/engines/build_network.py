"""A network for a build that leads nowhere but to its own exit (engines/build_exit.py).

A build runs code other people wrote. Here it cannot reach this server, the instances, or anything in the server's
network:

    INSIDE    an internal network on which the server has no address: the builder and its exit are on it, nothing else
    OUTSIDE   the way to the internet: the exit alone is on it, and does not answer there

Both and the exit exist for one build. The exit ends by itself when the panel stops, however it stops (its standard
input ends), and a build that is still there then has no way out left. Before a build starts, `Exit.verify` asks the
builder itself whether it is shut in; when that cannot be shown, nothing is built.
"""

from __future__ import annotations

import ipaddress
import logging
import re
import subprocess
import threading
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager, suppress
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from sudoo.core.jobs import JobError
from sudoo.notifications import guard

if TYPE_CHECKING:
    from sudoo.core.jobs import Job

log = logging.getLogger(__name__)

INSIDE, OUTSIDE, EXIT = "sudoo-build-inside", "sudoo-build-outside", "sudoo-build-exit"
ISOLATED = "com.docker.network.bridge.gateway_mode_ipv4"
PANEL = "sudoo-panel"  # compose.yaml's name of the panel, for when it cannot tell which one it is
PROBE = "127.0.0.2"  # asked for by the check before a build, and refused
READY_SECONDS = 60.0

Docker = Callable[..., "subprocess.CompletedProcess[str]"]


@dataclass(frozen=True, slots=True)
class Filter:
    """What a build may reach."""

    ports: str
    allowed: str  # host names and networks that may be private
    only: str  # the only hosts, empty: every public one
    image: str  # where the exit runs from, empty: the panel's own
    setting: str  # the setting that turns all of this off, for messages


class Exit:
    """The running exit: where it is, and what it refused."""

    def __init__(self, job: Job, wanted: Filter, process: subprocess.Popen[str]) -> None:
        self.job, self.wanted, self.process = job, wanted, process
        self.address = ""
        self.refused: list[str] = []
        self._ready = threading.Event()
        threading.Thread(target=self._listen, daemon=True, name=f"job-{job.id}-build-exit").start()

    def _listen(self) -> None:
        for line in self.process.stdout or ():
            if found := re.fullmatch(r"ready ([0-9.]+:\d+)", line.strip()):
                self.address = found[1]
                self._ready.set()
            elif found := re.fullmatch(r"refused (\S+)", line.strip()):
                if not found[1].startswith(f"{PROBE}:"):
                    self.refused.append(found[1])
                    self.job.write(f"The build asked for {found[1]}, which it may not reach.\n")
            else:
                log.warning("the exit of a build: %s", line.strip()[:500])
        self._ready.set()  # it is over: whoever waits need not wait longer

    def wait(self) -> None:
        self._ready.wait(READY_SECONDS)
        if not self.address:
            raise _not_shut_in(self.wanted, "the exit did not start")

    @property
    def url(self) -> str:
        return f"http://{self.address}"

    def builder_options(self) -> list[str]:
        """For the builder, which downloads the images a build starts from."""
        ways = {"HTTP_PROXY": self.url, "HTTPS_PROXY": self.url}
        given = [f"network={INSIDE}", *(f"env.{key}={value}" for key, value in ways.items())]
        return [part for one in given for part in ("--driver-opt", one)]

    def through(self, definition: Mapping[str, Any]) -> dict[str, Any]:
        """`definition` with the exit for every step: arguments every build knows, kept out of the image and its cache."""
        ways = {"HTTP_PROXY": self.url, "HTTPS_PROXY": self.url, "NO_PROXY": "localhost,127.0.0.1"}
        found = deepcopy(dict(definition))
        for target in found.get("target", {}).values():
            target["args"] = {**target.get("args", {}), **ways}
        return found

    def verify(self, builder: str, docker: Docker) -> None:
        """Whether the started `builder` is on INSIDE only, without any way out, and the exit refuses what it must.
        Raises JobError when it is not, or when that cannot be told."""
        networks = docker(
            "inspect", "--format", "{{range $name, $_ := .NetworkSettings.Networks}}{{$name}} {{end}}", builder
        )
        if networks.returncode or networks.stdout.split() != [INSIDE]:
            raise _not_shut_in(self.wanted, f"the builder is on other networks: {networks.stdout.strip()}")
        inside = docker(
            "network", "inspect", "--format", f'{{{{.Internal}}}} {{{{index .Options "{ISOLATED}"}}}}', INSIDE
        )
        if inside.returncode or inside.stdout.split() != ["true", "isolated"]:
            raise _not_shut_in(self.wanted, f"the network is not shut: {inside.stdout.strip()}")
        routes = docker("exec", builder, "cat", "/proc/net/route")
        if routes.returncode or not routes.stdout.startswith("Iface") or _leads_out(routes.stdout):
            raise _not_shut_in(self.wanted, f"the builder has a way out: {routes.stdout.strip()}")
        host, port = self.address.split(":")
        ask = f"CONNECT {PROBE}:{self.wanted.ports.split(',')[0]} HTTP/1.1\\r\\n\\r\\n"
        answer = docker("exec", builder, "sh", "-c", f"printf '{ask}' | nc -w 10 {host} {port}")
        if not answer.stdout.startswith("HTTP/1.1 403"):
            raise _not_shut_in(self.wanted, f"the exit answered: {answer.stdout[:200]} {answer.stderr[:200]}")


def _leads_out(routes: str) -> bool:
    """Whether a table of routes (/proc/net/route) has one to everywhere."""
    lines = [line.split() for line in routes.splitlines()[1:]]
    return any(len(line) > 7 and line[1] == line[7] == "00000000" for line in lines)


@contextmanager
def shut_in(job: Job, wanted: Filter, seconds: float, docker: Docker) -> Iterator[Exit]:
    """The networks and the exit for one build of at most `seconds`. Raises JobError when they cannot be made."""
    image = wanted.image or _own_image(docker)
    if not image:
        raise _not_shut_in(wanted, "the panel's own image was not found")
    _remove(docker)  # left by a panel that was stopped
    process = None
    try:
        for network, options in ((INSIDE, ["--internal", "--opt", f"{ISOLATED}=isolated"]), (OUTSIDE, [])):
            made = docker("network", "create", "--label", "sh.sudoo.build=1", *options, network)
            if made.returncode:
                raise _not_shut_in(wanted, made.stderr.strip())
        process = _start(image, wanted, seconds)
        found = Exit(job, wanted, process)
        found.wait()
        joined = docker("network", "connect", OUTSIDE, EXIT)
        if joined.returncode:
            raise _not_shut_in(wanted, joined.stderr.strip())
        yield found
    finally:
        if process is not None and process.stdin:
            process.stdin.close()
        _remove(docker)
        if process is not None:
            with suppress(subprocess.TimeoutExpired):
                process.wait(timeout=30)


def _start(image: str, wanted: Filter, seconds: float) -> subprocess.Popen[str]:
    """Attached, so that its standard input ends with this process (replaced by the tests)."""
    command = [
        "docker", "run", "--rm", "--interactive", "--name", EXIT, "--network", INSIDE, "--pull", "missing",
        "--read-only", "--user", "65534:65534", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--memory", "256m", "--pids-limit", "128", "--entrypoint", "python", image,
        "-m", "sudoo.engines.build_exit", "--ports", wanted.ports, f"--allowed={wanted.allowed}",
        f"--only={wanted.only}", f"--own={','.join(own_addresses())}", "--seconds", str(round(seconds)),
    ]  # fmt: skip
    return subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def _remove(docker: Docker) -> None:
    docker("rm", "--force", EXIT)
    for network in (INSIDE, OUTSIDE):
        docker("network", "rm", network)


def _own_image(docker: Docker, mounts: Path = Path("/proc/self/mountinfo")) -> str:
    """The image this panel runs from, "" when that cannot be told."""
    try:
        own = re.search(r"/containers/([0-9a-f]{64})/", mounts.read_text())
    except OSError:
        own = None
    found = docker("inspect", "--type", "container", "--format", "{{.Image}}", own[1] if own else PANEL)
    return found.stdout.strip() if found.returncode == 0 else ""


def own_addresses(proc: Path = Path("/proc/net")) -> list[str]:
    """The public addresses this server has itself: from outside they are anybody's, from here they are the server."""
    found: set[str] = set()
    try:
        # the address is on the line above the one that calls it local
        table = (proc / "fib_trie").read_text()
        found |= set(re.findall(r"\|-- ([0-9.]+)\n\s+/32 host LOCAL", table))
        for line in (proc / "if_inet6").read_text().splitlines():
            digits = line.split()[0]
            found.add(":".join(digits[at : at + 4] for at in range(0, 32, 4)))
    except OSError:
        pass  # no IPv6, or a system that does not say
    addresses = {str(ip) for ip in map(ipaddress.ip_address, found) if guard.public(ip)}
    return sorted(addresses)


def _not_shut_in(wanted: Filter, why: str) -> JobError:
    log.warning("a build was not started, because it could not be shut in: %s", why)
    return JobError(
        "the build was not started: it could not be kept away from this server's own network",
        hint=f"Try again. If it happens again, the server's log says why, and the admin guide what to do ({wanted.setting}).",
    )
