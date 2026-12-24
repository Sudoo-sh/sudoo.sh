"""The containers the panel looks at, read at little cost.

Listing every container is the dearest question there is: on a server with 38 of them it took over a second of
processor time, and it was asked every 5 seconds. Reading the same containers by name takes a twentieth of that. So
look() reads by name, every time it is asked: a container that stopped, crashed, ran out of memory or started again
is seen at once. The names are

    expected   the instances' own containers, the second copy of a seamless update and the connectors: their names
               follow from the instances, so they are read whether anyone listed them or not
    known      what the last listing found that carries the panel's or a Compose project's label, or a connector's name

and `known` is kept current by a stream of the containers created and renamed (_Watch), which costs nothing while
nothing happens. A listing every CONTAINER_LIST_SECONDS catches whatever the stream missed. While there is no stream
(it could not start, or it ended because Docker restarted), every look lists, as it always did.

Each process has its own `known`: the one that runs the monitor also runs the stream; a remote server's agent has its
own. Any other process asks with full=True, which lists.
"""

from __future__ import annotations

import json
import subprocess
import threading
import time
from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any

from sudoo.config import settings

Container = dict[str, Any]  # what `docker container inspect` says about one container
LISTING = "{{.Names}}\t{{.Labels}}"
COMPOSE_PROJECT = "com.docker.compose.project"

_LOCK = threading.Lock()
_known: set[str] = set()
_new: set[str] = set()  # told by the stream since the last listing began
_listed_at: float | None = None  # time.monotonic(); None: list at the next look


def _run(cmd: list[str], timeout: float) -> tuple[int, str]:
    """(exit code, standard output); -1 when it could not run or took too long."""
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (subprocess.TimeoutExpired, OSError):
        return -1, ""
    return done.returncode, done.stdout


def _ours(name: str, labels: Iterable[str]) -> bool:
    from sudoo.engines import compose

    prefix = getattr(settings, "connector_prefix", "")
    ours = {compose.LABEL_MANAGED, compose.LABEL_INSTANCE, COMPOSE_PROJECT}
    return not ours.isdisjoint(labels) or bool(prefix and name.startswith(prefix))


def _expected() -> set[str]:
    """The containers the instances of this server have, or have at times."""
    from sudoo import engines, frameworks
    from sudoo.instances import integrity, store

    names: set[str] = set()
    for name in store.names():
        try:
            if engines.kind_of(store.read_env(name)) != engines.DOCKER:
                continue
            services = frameworks.services_of(name)  # reads its .env again
            connector = integrity._connector_name(name)
        except OSError:  # deleted meanwhile
            continue
        names |= {store.container(name, service) for service in services}
        names |= {f"{store.candidate_project(name)}-{service}-1" for service in services[:1]}
        if connector:
            names.add(connector)
    return names


def _list() -> bool:
    """Ask for every container and keep the names of ours; False when there was no answer."""
    global _known, _listed_at
    with _LOCK:
        _new.clear()
    code, text = _run(["docker", "ps", "-a", "--format", LISTING], 30)
    if code != 0:
        return False
    found = set()
    for line in text.splitlines():
        names, _, labels = line.partition("\t")
        keys = [label.partition("=")[0] for label in labels.split(",")]
        found |= {name for name in names.split(",") if "/" not in name and _ours(name, keys)}
    with _LOCK:
        _known = found | _new  # one created while the listing ran may be missing from it
        _listed_at = time.monotonic()
    return True


def _due() -> bool:
    every = settings.container_list_seconds
    if every <= settings.metrics_interval_seconds or not WATCH.running:
        return True
    with _LOCK:
        return _listed_at is None or time.monotonic() - _listed_at >= every


def look(full: bool = False) -> dict[str, Container]:
    """The containers there are now, by name, each as it is now. `full`: list them first in any case (for a process
    without the stream, and for whoever needs certainty about unknown ones)."""
    global _known
    if full or _due():
        _list()
    with _LOCK:
        known = set(_known)
    names = sorted(known | _expected())
    if not names:
        return {}
    # a name that is gone is left out of the answer (and makes the exit code 1): the others are read all the same
    _code, text = _run(["docker", "container", "inspect", *names], 60)
    try:
        found = {str(c["Name"]).lstrip("/"): c for c in json.loads(text)} if text.strip() else {}
    except (ValueError, KeyError, TypeError):
        return {}
    if found:  # no answer at all says nothing about any of them
        with _LOCK:
            _known -= known - found.keys() - _new
    return found


# ---------------------------------------------------------------- containers created and renamed, as it happens


class _Watch:
    """Reads the stream of containers created and renamed on this server."""

    def __init__(self) -> None:
        self.running = False
        self._started = False

    def start(self) -> None:
        if not self._started:
            self._started = True
            threading.Thread(target=self._run_forever, daemon=True, name="containers-watch").start()

    def _run_forever(self) -> None:
        while True:
            try:
                self.follow()
            except (OSError, ValueError) as exc:
                print("container watch:", repr(exc), flush=True)
            time.sleep(5)  # Docker restarted or is not reachable yet

    def follow(self) -> None:
        """One stream, until it ends."""
        global _listed_at
        # from a second ago, also what happens before the stream is ready; earlier ones are in the listing that follows
        command = ["docker", "events", "--since", f"{time.time() - 1:.3f}", "--filter", "type=container",
                   "--filter", "event=create", "--filter", "event=rename", "--format", "{{json .Actor.Attributes}}"]  # fmt: skip
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) as stream:
            assert stream.stdout is not None
            with _LOCK:
                _listed_at = None
            self.running = True
            try:
                for line in stream.stdout:
                    self.note(line)
            finally:
                self.running = False
                stream.terminate()

    @staticmethod
    def note(line: str) -> None:
        """One event: the container's name and labels. One of ours is read from the next look on."""
        try:
            told = json.loads(line)
            name = str(told["name"]).lstrip("/")
        except (ValueError, KeyError, TypeError):
            return
        if _ours(name, told):
            with _LOCK:
                _known.add(name)
                _new.add(name)


WATCH = _Watch()


# ---------------------------------------------------------------- what a container's state says


def status(container: Mapping[str, Any] | None) -> str:
    """ "running", "exited", "restarting", "paused", "created", "dead"...; "" without a container."""
    return str(((container or {}).get("State") or {}).get("Status") or "")


def project(container: Mapping[str, Any]) -> str:
    """The Compose project the container belongs to, or ""."""
    return str(((container.get("Config") or {}).get("Labels") or {}).get(COMPOSE_PROJECT) or "")


def moment(text: Any) -> float | None:
    """Docker's time (nanoseconds, UTC) as Unix time; None for no time ("0001-01-01...": never)."""
    try:
        found = datetime.fromisoformat(str(text)[:26].rstrip("Z") + "+00:00").timestamp()
    except ValueError:
        return None
    return found if found > 0 else None


def started_at(container: Mapping[str, Any]) -> float | None:
    return moment((container.get("State") or {}).get("StartedAt"))


def uptime(container: Mapping[str, Any] | None, now: float | None = None) -> str:
    """The state in words, as a listing says it: "Up 3 hours (healthy)", "Exited (1) 5 minutes ago"."""
    state = (container or {}).get("State") or {}
    if not state:
        return ""
    now = time.time() if now is None else now
    started, finished = moment(state.get("StartedAt")), moment(state.get("FinishedAt"))
    if state.get("Restarting"):
        return f"Restarting ({state.get('ExitCode', 0)}) {_ago(finished, now)} ago"
    if state.get("Running"):
        health = str((state.get("Health") or {}).get("Status") or "none")
        note = "Paused" if state.get("Paused") else "health: starting" if health == "starting" else health
        return f"Up {_ago(started, now)}" + (f" ({note})" if note != "none" else "")
    if state.get("Dead"):
        return "Dead"
    if started is None:
        return "Created"
    return f"Exited ({state.get('ExitCode', 0)}) {_ago(finished, now)} ago" if finished else ""


def _ago(since: float | None, now: float) -> str:
    seconds = int(max(0.0, now - (since or now)))
    hours = int(seconds / 3600 + 0.5)
    if seconds < 1:
        return "Less than a second"
    if seconds < 60:
        return "1 second" if seconds == 1 else f"{seconds} seconds"
    if seconds < 3600:
        return "About a minute" if seconds < 120 else f"{seconds // 60} minutes"
    if hours < 48:
        return "About an hour" if hours == 1 else f"{hours} hours"
    if hours < 24 * 14:
        return f"{hours // 24} days"
    if hours < 24 * 60:
        return f"{hours // 24 // 7} weeks"
    if hours < 24 * 365 * 2:
        return f"{hours // 24 // 30} months"
    return f"{seconds // 3600 // 24 // 365} years"
