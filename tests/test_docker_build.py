"""A build that only waits is ended (engines/docker_build.py), and one that works, however slowly, is not."""

from __future__ import annotations

import subprocess
import threading
import time
from collections.abc import Callable, Iterator

import pytest

from sudoo.core.jobs import CommandFailed, Job, JobError, TimedOut
from sudoo.engines import docker_build
from sudoo.engines.docker_build import Work

NET = "Inter-|   Receive  |  Transmit\n face |bytes packets\n    lo: 900 1 0 0 0 0 0 0 900 1\n  eth0: {} 1 0 0 0 0 0 0 {} 1\n"


class Builder:
    """Docker with a build that runs until its builder is stopped, or `ends_after` seconds."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, work: Iterator[Work | None], ends_after: float = 5) -> None:
        self.stopped, self.says = threading.Event(), ""
        monkeypatch.setattr(docker_build, "CHECK_SECONDS", 0.01)
        monkeypatch.setattr(docker_build, "work_done", lambda: next(work))
        monkeypatch.setattr(docker_build, "docker", self.docker)
        monkeypatch.setattr(Job, "run_unchecked", lambda *args, **more: 0)
        self.ends_after = ends_after
        monkeypatch.setattr(Job, "run", self.run_of())

    def run_of(self) -> Callable[..., None]:
        def run(job: Job, cmd: list[str], timeout: float | None = None, input: str | None = None) -> None:
            if "bake" in cmd:
                job.write(self.says)
                if self.stopped.wait(self.ends_after) or self.says:
                    raise CommandFailed("command failed: docker buildx bake ...")

        return run

    def docker(self, *args: str, timeout: float = 60) -> subprocess.CompletedProcess[str]:
        assert args == ("kill", "buildx_buildkit_sudoo-builder0")
        self.stopped.set()
        return subprocess.CompletedProcess(args, 0, "", "")


def build(stall: float, explain: Callable[[str], JobError | None] | None = None) -> None:
    docker_build.build(
        Job("shop", "Build", "build", "x"),
        {},
        [],
        memory="3g",
        memory_setting="THE_LIMIT",
        cache_gb=1,
        timeout=60,
        timeout_setting="THE_TIME",
        stall=stall,
        explain=explain,
    )


def repeat(work: Work | None) -> Iterator[Work | None]:
    while True:
        yield work


def slowly() -> Iterator[Work]:
    moved = 0
    while True:
        moved += docker_build.STILL_BYTES
        yield Work(moved, 1.0)


def test_a_build_that_only_waits_is_stopped_with_the_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    builder = Builder(monkeypatch, repeat(Work(5, 1.0)))
    started = time.monotonic()
    with pytest.raises(JobError, match="nothing was downloaded or computed for") as raised:
        build(stall=0.1)
    assert builder.stopped.is_set() and time.monotonic() - started < 4
    assert "internet connection" in str(raised.value.hint)


@pytest.mark.parametrize("work", [slowly(), repeat(None)], ids=["slow download", "cannot be told"])
def test_a_slow_build_goes_on(monkeypatch: pytest.MonkeyPatch, work: Iterator[Work | None]) -> None:
    builder = Builder(monkeypatch, work, ends_after=0.4)
    build(stall=0.1)
    assert not builder.stopped.is_set()


def test_it_can_be_turned_off(monkeypatch: pytest.MonkeyPatch) -> None:
    builder = Builder(monkeypatch, repeat(Work(5, 1.0)), ends_after=0.3)
    build(stall=0)
    assert not builder.stopped.is_set()


@pytest.mark.parametrize(
    "says",
    [
        # what a real build said, with a download that was tried again before it
        "warning: network timeout, trying again\n  status: 137,\nERROR: target image: failed to solve: "
        "ResourceExhausted: process ... did not complete successfully: cannot allocate memory\n",
        "FATAL ERROR: Reached heap limit Allocation failed - JavaScript heap out of memory\n",
    ],
)
def test_a_build_that_needs_more_memory_says_which_setting(monkeypatch: pytest.MonkeyPatch, says: str) -> None:
    builder = Builder(monkeypatch, slowly(), ends_after=0)
    builder.says = says
    with pytest.raises(JobError, match=r"needed more memory than it may take \(3g\)") as raised:
        build(stall=60)
    shown = f"{raised.value} {raised.value.hint}".lower()
    assert "the_limit" in shown and not any(word in shown for word in ("docker", "buildx", "container"))


def test_a_build_that_takes_too_long_says_why_it_may_be_and_which_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    Builder(monkeypatch, slowly())

    def run(job: Job, cmd: list[str], timeout: float | None = None, input: str | None = None) -> None:
        if "bake" in cmd:
            raise TimedOut("this step took too long and was stopped")

    monkeypatch.setattr(Job, "run", run)
    with pytest.raises(JobError, match="stopped after 1 minutes, the most it may take") as raised:
        build(stall=60)
    shown = f"{raised.value} {raised.value.hint}".lower()
    assert "slow internet connection" in shown and "the_time" in shown
    assert not any(word in shown for word in ("docker", "buildx", "container"))


def test_a_failed_download_is_said_plainly(monkeypatch: pytest.MonkeyPatch) -> None:
    builder = Builder(monkeypatch, slowly(), ends_after=0)
    builder.says = "error: Failed to download `pandas==2.3.3`\n"
    with pytest.raises(JobError, match="could not download everything"):
        build(stall=60)
    builder.says = "SyntaxError: invalid syntax\n"
    with pytest.raises(CommandFailed):
        build(stall=60)


def test_the_caller_can_explain_what_was_built(monkeypatch: pytest.MonkeyPatch) -> None:
    builder = Builder(monkeypatch, slowly(), ends_after=0)
    heard: list[str] = []

    def explain(log: str) -> JobError | None:
        heard.append(log)
        return JobError("a package is missing") if "no such package" in log else None

    # a download that was tried again before it is not the reason
    builder.says = "warning: network timeout, trying again\nno such package\n"
    with pytest.raises(JobError, match="a package is missing"):
        build(60, explain)
    builder.says = "no such package\ncannot allocate memory\n"
    with pytest.raises(JobError, match="needed more memory"):
        build(60, explain)
    builder.says = "SyntaxError: invalid syntax\n"
    with pytest.raises(CommandFailed):
        build(60, explain)
    assert len(heard) == 2


def test_the_reasons_of_a_build_that_stopped_are_there_as_data(monkeypatch: pytest.MonkeyPatch) -> None:
    builder = Builder(monkeypatch, slowly(), ends_after=0)
    for says, code in (("cannot allocate memory", "memory"), ("Failed to download `x`", "download")):
        builder.says = says
        with pytest.raises(JobError) as raised:
            build(60)
        assert [one["code"] for one in (raised.value.info or {})["reasons"]] == [code]


def test_what_the_builder_did_is_read_from_its_container(monkeypatch: pytest.MonkeyPatch) -> None:
    def answer(text: str, code: int = 0) -> None:
        monkeypatch.setattr(docker_build, "docker", lambda *a, **k: subprocess.CompletedProcess(a, code, text, ""))

    answer(NET.format(1000, 24) + "usage_usec 2500000\nuser_usec 1\n")
    assert docker_build.work_done() == Work(1024, 2.5)
    answer(NET.format(1000, 24))  # an older kernel without these numbers
    assert docker_build.work_done() is None
    answer("", 1)
    assert docker_build.work_done() is None
