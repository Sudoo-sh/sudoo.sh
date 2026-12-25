"""Building an image on this server, for a framework whose instances run an image of their own.

The build runs in a BuildKit container with a memory limit: a plain `docker build` has none, and a build that takes the
server's memory takes the instances with it. The container exists only while something is built. Its cache is a volume
that stays, so the next build is faster, up to the size the caller gives.

A build that only waits, for a download that stopped, is ended (`Watch`): it would hold its memory, and every other build,
until the time limit. A slow download is not one: anything received, computed or written to the log counts as work.

What to build is a bake definition (docs.docker.com/build/bake), given to Docker on its standard input.
"""

from __future__ import annotations

import json
import re
import subprocess
import threading
import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from sudoo.core import build_reasons
from sudoo.core.jobs import CommandFailed, JobError, TimedOut
from sudoo.core.shared import SharedLock

from . import build_network

if TYPE_CHECKING:
    from sudoo.core.jobs import Job

BUILDER = "sudoo-builder"
CONTAINER = f"buildx_buildkit_{BUILDER}0"  # as buildx names it
LABEL_FRAMEWORK = "sh.sudoo.framework"  # on every image built here: which framework's it is

CHECK_SECONDS = 15.0
STILL_BYTES = 4096  # a connection that is only kept open moves less than this between two checks
STILL_CPU = 0.05  # the builder takes less than this part of a processor when it has nothing to do

_DOWNLOAD_FAILED = re.compile(
    r"failed to (download|fetch)|error sending request|network timeout|operation timed out|connection timed out|"
    r"timed out while|ETIMEDOUT|ECONNRESET|ENOTFOUND|EAI_AGAIN|connection reset|name resolution|i/o timeout",
    re.IGNORECASE,
)

_OUT_OF_MEMORY = re.compile(
    r"ResourceExhausted|cannot allocate memory|heap out of memory|exit code: 137|status: 137", re.IGNORECASE
)

_ONE_AT_A_TIME = SharedLock("image-build")


@dataclass(frozen=True, slots=True)
class BuiltImage:
    reference: str
    created: float  # Unix time


def docker(*args: str, timeout: float = 60) -> subprocess.CompletedProcess[str]:
    """Run the docker command line (replaced by the tests)."""
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout)


def present(reference: str) -> bool:
    return docker("image", "inspect", "--format", "{{.Id}}", reference).returncode == 0


@dataclass(frozen=True, slots=True)
class Work:
    """What the builder has done since it was started."""

    moved: int  # bytes received and sent
    computed: float  # seconds of processor time


def work_done() -> Work | None:
    """None when it cannot be read."""
    try:
        found = docker("exec", CONTAINER, "cat", "/proc/net/dev", "/sys/fs/cgroup/cpu.stat", timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    interfaces = [line.split(":", 1) for line in found.stdout.splitlines() if ":" in line]
    fields = [numbers.split() for name, numbers in interfaces if name.strip() != "lo"]
    used = re.search(r"^usage_usec (\d+)$", found.stdout, re.MULTILINE)
    if found.returncode != 0 or not fields or not used:
        return None
    return Work(sum(int(one[0]) + int(one[8]) for one in fields), int(used[1]) / 1_000_000)


class Watch:
    """Ends a build that has done nothing for `seconds` (0: never), by stopping its builder. When that cannot be told, the
    build goes on: its time limit still holds."""

    def __init__(self, job: Job, seconds: float) -> None:
        self.job, self.seconds, self.stalled = job, seconds, False
        self._ended = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name=f"job-{job.id}-build-watch")

    def __enter__(self) -> Watch:
        if self.seconds:
            self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._ended.set()

    def _run(self) -> None:
        last, lines, since = work_done(), len(self.job.log), time.monotonic()
        while not self._ended.wait(CHECK_SECONDS):
            now = work_done()
            if now is None or last is None or len(self.job.log) != lines or not _still(last, now):
                since = time.monotonic()
            elif time.monotonic() - since >= self.seconds and not self._ended.is_set():
                self.stalled = True
                docker("kill", CONTAINER)
                return
            last, lines = now, len(self.job.log)


def _still(before: Work, after: Work) -> bool:
    return after.moved - before.moved < STILL_BYTES and after.computed - before.computed < STILL_CPU * CHECK_SECONDS


@contextmanager
def _turn(job: Job) -> Iterator[None]:
    if not _ONE_AT_A_TIME.acquire(blocking=False):
        job.write("This server builds for another instance now; this build starts when that one has ended.\n")
        _ONE_AT_A_TIME.acquire()
    try:
        yield
    finally:
        _ONE_AT_A_TIME.release()


def build(
    job: Job,
    definition: Mapping[str, Any],
    folders: Iterable[Path],
    *,
    memory: str,
    memory_setting: str,
    cache_gb: int,
    timeout: float,
    timeout_setting: str,
    stall: float = 0,
    network: build_network.Filter | None = None,
    ready: Callable[[], None] | None = None,
    explain: Callable[[str], JobError | None] | None = None,
) -> None:
    """Build what `definition` describes and load it into this server's Docker. `folders`: those the build may read,
    and nothing else of the server. `memory`: the most it may take, `memory_setting`: the setting that says so. `timeout`:
    the seconds it may take, `timeout_setting`: likewise. `stall`:
    seconds without any work after which it is ended. `network`: what it may reach (engines/build_network.py); None:
    whatever this server can. `ready`: called when it is this build's turn; what it raises stops it. `explain`: what the
    end of the log of a failed build says about the code that was built, or None. One build at a time: two would need
    twice the memory.
    """
    with _turn(job):
        if ready is not None:
            ready()
        # an earlier builder may be left from a panel that was stopped, or have another limit; its cache is kept
        job.run_unchecked(["docker", "buildx", "rm", "--keep-state", "--force", BUILDER], timeout=120)
        with build_network.shut_in(job, network, timeout + 1800, docker) if network else nullcontext() as way:
            try:
                job.run(
                    ["docker", "buildx", "create", "--name", BUILDER, "--driver", "docker-container",
                     "--driver-opt", f"memory={memory}", "--driver-opt", f"memory-swap={memory}",
                     "--driver-opt", "restart-policy=no", *(way.builder_options() if way else ())],
                    timeout=120,
                )  # fmt: skip
                if way:
                    job.run(["docker", "buildx", "inspect", "--bootstrap", BUILDER], timeout=600)
                    way.verify(CONTAINER, docker)
                allowed = [part for folder in folders for part in ("--allow", f"fs.read={folder}")]
                start = len(job.log)
                with Watch(job, stall) as watch:
                    try:
                        job.run(
                            ["docker", "buildx", "bake", "--builder", BUILDER, "--file", "-", "--load",
                             "--progress", "plain", *allowed],
                            timeout=timeout,
                            input=json.dumps(way.through(definition) if way else definition),
                        )  # fmt: skip
                    except JobError as error:
                        log = "".join(job.log[start:][-200:])
                        if not watch.stalled and isinstance(error, CommandFailed) and _OUT_OF_MEMORY.search(log):
                            raise JobError(
                                f"the build needed more memory than it may take ({memory})",
                                hint=f"An administrator can allow more with the setting {memory_setting}, if the server has it "
                                "to spare.",
                                info=build_reasons.info(
                                    build_reasons.reason("memory", limit=memory, setting=memory_setting)
                                ),
                            ) from error
                        if not watch.stalled and isinstance(error, TimedOut):
                            raise JobError(
                                f"the build was stopped after {round(timeout / 60)} minutes, the most it may take",
                                hint="It was still working. A slow internet connection can be the reason: a build downloads "
                                f"a lot. An administrator can allow more time with the setting {timeout_setting}.",
                                info=build_reasons.info(
                                    build_reasons.reason("time", minutes=round(timeout / 60), setting=timeout_setting)
                                ),
                            ) from error
                        raise _plain(error, watch.stalled, stall, log, way.refused if way else (), explain) from error
            finally:
                job.run_unchecked(
                    ["docker", "buildx", "prune", "--builder", BUILDER, "--force", "--max-used-space", f"{cache_gb}gb"],
                    timeout=600,
                )
                job.run_unchecked(["docker", "buildx", "rm", "--keep-state", "--force", BUILDER], timeout=120)


def _plain(
    error: JobError,
    stalled: bool,
    seconds: float,
    log: str,
    refused: Iterable[str] = (),
    explain: Callable[[str], JobError | None] | None = None,
) -> JobError:
    """A failed build in words that say what to do."""
    again = "Check the server's internet connection and try again; what was built so far is kept where possible."
    if stalled:
        return JobError(
            f"the build was stopped: nothing was downloaded or computed for {round(seconds / 60)} minutes",
            hint=again,
            info=build_reasons.info(build_reasons.reason("stalled", minutes=round(seconds / 60))),
        )
    if isinstance(error, CommandFailed) and (asked := ", ".join(list(refused)[:5])):
        return JobError(
            f"the build failed after it asked for addresses it may not reach: {asked}",
            hint="An app may not use this server's own network while it is built. An administrator can allow a host "
            "that is needed.",
            info=build_reasons.info(build_reasons.reason("blocked")),
        )
    # before the downloads: one that was tried again and worked is in the log too
    if isinstance(error, CommandFailed) and explain and (known := explain(log)):
        return known
    if isinstance(error, CommandFailed) and _DOWNLOAD_FAILED.search(log):
        return JobError("the build could not download everything it needs", hint=again,
                        info=build_reasons.info(build_reasons.reason("download")))  # fmt: skip
    return error


def built(framework_id: str) -> list[BuiltImage]:
    """The images built for a framework that are on this server."""
    listed = docker(
        "image", "ls", "--no-trunc", "--filter", f"label={LABEL_FRAMEWORK}={framework_id}",
        "--format", "{{.Repository}}:{{.Tag}}",
    )  # fmt: skip
    found = []
    for reference in dict.fromkeys(listed.stdout.split()):
        created = docker("image", "inspect", "--format", "{{.Metadata.LastTagTime.Unix}}", reference)
        text = created.stdout.strip()
        if created.returncode == 0 and text.lstrip("-").isdigit():
            found.append(BuiltImage(reference, float(text)))
    return found


def layers(reference: str) -> tuple[tuple[str, int], ...] | None:
    """What an image is made of, the lowest layer first: how each was made, and its size in bytes. None when Docker does
    not say."""
    listed = docker("history", "--no-trunc", "--human=false", "--format", "{{json .}}", reference)
    try:
        rows = [json.loads(line) for line in listed.stdout.splitlines()]
        found = tuple((f"{row['CreatedAt']} {row['CreatedBy']}", int(row["Size"])) for row in reversed(rows))
    except (ValueError, KeyError, TypeError):
        return None
    return found if listed.returncode == 0 and found else None


def disk_space(images: Iterable[tuple[tuple[str, int], ...]]) -> int:
    """The bytes that images (their `layers`) take together: what several start with is on the disk once."""
    sizes: dict[tuple[tuple[str, int], ...], int] = {}
    for image in images:
        for end in range(1, len(image) + 1):
            sizes[image[:end]] = image[end - 1][1]
    return sum(sizes.values())


def remove(reference: str) -> bool:
    """Remove an image. Never forced: Docker refuses while a container, running or stopped, still uses it."""
    return docker("image", "rm", reference, timeout=300).returncode == 0
