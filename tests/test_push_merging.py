"""Pushes that arrive together become one update (instances/deploy_queue.py): the wait for more pushes
(PUSH_SETTLE_SECONDS), a newer push that replaces an update which has changed nothing yet (PUSH_SUPERSEDE_RUNNING,
jobs.Job.safe_point), and ten thousand pushes at once. The clock is set by the tests; Docker, Odoo and GitHub never
run, and nothing is fetched."""

from __future__ import annotations

import shutil
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from flask.testing import FlaskClient

from sudoo import projects, triggers
from sudoo.config import live, settings
from sudoo.core import audit, jobs
from sudoo.core.coalesce import Coalesced
from sudoo.core.jobs import Job
from sudoo.core.state import STATE
from sudoo.instances import deploy_queue, operations, store
from sudoo.projects import builds, deploy_windows, testing
from sudoo.repos import preflight
from sudoo.storage import storage
from sudoo.triggers import polling

Client = tuple[FlaskClient, dict[str, str]]
NAMES = ("pm-dev", "pm-stage", "pm-prod", "pm-dev2", "pm-dev3")
STAGE = {"pm-stage": "staging", "pm-prod": "production"}


def _instance(name: str, project: str = "") -> None:
    folder = store.folder(name)
    (folder / "addons").mkdir(parents=True, exist_ok=True)
    (folder / "docker-compose.yml").write_text("services: {}\n")
    store.write_env(
        name,
        {"ODOO_VERSION": "19.0", "EDITION": "community", "DB_NAME": name.replace("-", "_"), "GIT_BRANCH": "main",
         "STAGE": STAGE.get(name, "development"), "AUTO_UPDATE": "true", "AUTO_UPGRADE": "true", "PROJECT": project,
         "AUTO_PAUSE": "false", "DELETE_AFTER_DAYS": "0", "GATEWAY_PORT": 39700 + 2 * NAMES.index(name),
         "ODOO_PORT": 39701 + 2 * NAMES.index(name), "CREATED_AT": 1},
    )  # fmt: skip


class Clock:
    def __init__(self) -> None:
        self.at = time.time()

    def __call__(self) -> float:
        return self.at


class World:
    """The clock and the jobs that were started (a started job runs until end() is called)."""

    def __init__(self) -> None:
        self.clock = Clock()
        self.started: list[Job] = []

    def after(self, seconds: float) -> list[str]:
        self.clock.at += seconds
        return deploy_queue.dispatch()

    def unfinished(self, name: str) -> bool:
        return any(j.instance == name and j.status in ("queued", "running") for j in self.started)

    def end(self, job: Job, superseded: bool = False) -> None:
        job.status = "success"
        if superseded:
            job.details["superseded"] = True
        deploy_queue.job_ended(job)


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> Iterator[World]:
    found = World()

    def start(instance: str, action: str, kind: str, fn: Any, *args: Any, user: str = "system",
              details: dict[str, Any] | None = None, **_: Any) -> Job:  # fmt: skip
        job = Job(instance, action, kind, user)
        job.details = dict(details or {})
        job.status = "running"
        job.started = found.clock.at
        found.started.append(job)
        return job

    monkeypatch.setattr(deploy_queue, "now", found.clock)
    monkeypatch.setattr(deploy_queue, "later", lambda fn: fn())
    monkeypatch.setattr(triggers, "later", lambda fn: fn())
    monkeypatch.setattr(jobs, "start", start)
    monkeypatch.setattr(jobs, "unfinished", found.unfinished)
    monkeypatch.setattr(jobs, "live", lambda: [j for j in found.started if j.status in ("queued", "running")])
    for name in NAMES:
        _instance(name)
    live.change({"push_settle_seconds": 20})
    yield found
    for name in NAMES:
        shutil.rmtree(store.folder(name), ignore_errors=True)
        STATE.remove(name)
    for collection in (deploy_queue.COLLECTION, deploy_windows.WAITING):
        for key in list(storage().all(collection)):
            storage().delete(collection, key)
    live.change(dict.fromkeys(live.overrides()))


def _item(name: str) -> dict[str, Any]:
    found = deploy_queue.item_of(name)
    assert found is not None
    return found


# ---------------------------------------------------------------- the settings


def test_the_defaults() -> None:
    from sudoo.config import Settings

    fields = Settings.model_fields
    assert fields["push_settle_seconds"].default == 20 and settings.push_settle_max_seconds == 120
    assert settings.push_settle_stages == "development,staging,production"
    assert settings.push_supersede_running == "development"
    assert settings.push_commits_shown == 50 and settings.checks_replace_older is True


def test_a_stage_that_does_not_exist_is_refused() -> None:
    with pytest.raises(ValueError):
        live.change({"push_supersede_running": "development,test"})


# ---------------------------------------------------------------- the wait for more pushes


def test_a_push_waits_and_each_further_push_restarts_the_wait(world: World) -> None:
    triggers.request_update("pm-dev", "push 1")
    shown = deploy_queue.resource(_item("pm-dev"))
    assert shown["reason"] == "settling" and shown["status"] == "Waiting for more pushes"
    assert shown["settles_at"] == deploy_queue.iso(world.clock.at + 20)
    assert world.after(15) == []
    triggers.request_update("pm-dev", "push 2")
    assert world.after(15) == []  # 30 s after the first, 15 s after the second
    triggers.request_update("pm-dev", "push 3")
    assert world.after(19) == [] and world.after(1) == ["pm-dev"]
    assert len(world.started) == 1 and world.started[0].details["queued"]["pushes"] == 3
    assert deploy_queue.item_of("pm-dev") is None
    world.end(world.started[0])
    assert world.after(600) == []  # nothing follows


def test_a_constant_stream_is_built_after_the_longest_wait(world: World) -> None:
    begun = world.clock.at
    while not world.started:
        triggers.request_update("pm-prod", "push")
        world.after(10)
        assert world.clock.at - begun <= 120
    assert world.clock.at - begun == 120
    assert world.started[0].details["queued"]["pushes"] == 12


def test_without_a_wait_a_push_starts_at_once(world: World) -> None:
    live.change({"push_settle_seconds": 0})
    triggers.request_update("pm-dev", "push")
    assert [j.instance for j in world.started] == ["pm-dev"]


def test_only_the_chosen_stages_wait(world: World) -> None:
    live.change({"push_settle_stages": "production"})
    triggers.request_update("pm-dev", "push")
    triggers.request_update("pm-prod", "push")
    assert [j.instance for j in world.started] == ["pm-dev"]


def test_the_wait_survives_a_restart(world: World) -> None:
    triggers.request_update("pm-dev", "push 1")
    triggers.request_update("pm-dev", "push 2")
    # nothing of it is in memory: a new process has the storage only
    kept = storage().get(deploy_queue.COLLECTION, "pm-dev")
    assert kept is not None and kept["settle_until"] == world.clock.at + 20
    assert deploy_queue.next_look() == deploy_queue.CHECK_SECONDS
    world.clock.at += 17
    assert deploy_queue.next_look() == pytest.approx(3)  # the new dispatcher looks when the wait ends
    assert world.after(3) == ["pm-dev"]
    assert world.started[0].details["queued"]["pushes"] == 2


def test_get_latest_code_never_waits_and_takes_the_waiting_pushes(world: World, admin: Client) -> None:
    client, headers = admin
    addons = str(store.addons_dir("pm-dev"))  # only an instance with a repository has code to update
    subprocess.run(["git", "init", "-q", addons], check=True)
    subprocess.run(["git", "-C", addons, "config", "remote.origin.url", "https://github.com/Acme/Merge"], check=True)
    triggers.request_update("pm-dev", "push 1")
    triggers.request_update("pm-dev", "push 2")
    answer = client.post("/api/v1/instances/pm-dev/actions/update", json={}, headers=headers)
    assert answer.status_code == 202, answer.get_json()
    assert len(world.started) == 1 and world.started[0].user != "system"
    assert world.started[0].details["build"] == "manual" and world.started[0].details["queued"]["pushes"] == 2
    assert deploy_queue.item_of("pm-dev") is None
    world.end(world.started[0])
    assert world.after(600) == [] and len(world.started) == 1


def _regular_check(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    """One round of the regular check for new commits, which finds new code for `name`."""
    rounds = iter([None])

    def sleep(seconds: float) -> None:
        if next(rounds, "over") == "over":
            raise EOFError

    monkeypatch.setattr(polling.time, "sleep", sleep)
    monkeypatch.setattr(polling.Polling, "poll_products", staticmethod(lambda: None))
    monkeypatch.setattr(polling.Polling, "idle_and_new", lambda self, found: found == name)
    with pytest.raises(EOFError):
        polling.Polling(settings)._run(triggers.request_update)


def test_a_regular_check_never_adds_to_an_update_that_waits(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    triggers.request_update("pm-dev", "push 1")
    before = deploy_queue.item_of("pm-dev")
    world.clock.at += 10
    _regular_check(monkeypatch, "pm-dev")
    assert deploy_queue.item_of("pm-dev") == before  # not one more push, and no longer wait
    deploy_queue.enqueue("pm-dev", deploy_queue.FOUND, {}, "settling")  # one that passed a moment before the push
    after = _item("pm-dev")
    assert before is not None and after["settle_until"] == before["settle_until"]
    assert after["count"] == 1 and len(after["pushes"]) == 1
    assert world.after(10) == ["pm-dev"] and world.started[0].details["queued"]["pushes"] == 1


def test_a_regular_check_alone_still_starts_one_update(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    _regular_check(monkeypatch, "pm-dev")
    assert deploy_queue.pushes_of(_item("pm-dev")) == 1
    assert world.after(20) == ["pm-dev"] and len(world.started) == 1


def test_a_start_that_fails_leaves_the_pushes_waiting(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    triggers.request_update("pm-dev", "push 1")
    before = _item("pm-dev")

    def refuse(*args: Any, **kwargs: Any) -> Job:
        raise RuntimeError("no thread")

    monkeypatch.setattr(jobs, "start", refuse)
    with pytest.raises(RuntimeError):
        world.after(20)
    assert _item("pm-dev")["pushes"] == before["pushes"]


def test_a_running_limit_keeps_the_push_and_is_said_once(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo.instances import capacity

    why: list[str | None] = ["3 instances run already."]
    monkeypatch.setattr(capacity, "admission_refusal", lambda name: why[0])
    said = "automatic update skipped (running limit)"
    count = lambda: sum(e["event"] == said for e in audit.latest(limit=200, instance="pm-dev3"))  # noqa: E731
    triggers.request_update("pm-dev3", "push")
    for _ in range(4):
        assert world.after(20) == []
    assert _item("pm-dev3")["reason"] == "limit" and count() == 1
    why[0] = None
    assert world.after(10) == ["pm-dev3"]


# ---------------------------------------------------------------- a newer push and the update that runs


def test_a_push_during_an_update_makes_exactly_one_more(world: World) -> None:
    live.change({"push_supersede_running": ""})
    triggers.request_update("pm-dev", "push 1")
    world.after(20)
    running = world.started[0]
    for number in range(5):
        triggers.request_update("pm-dev", f"push {number + 2}")
    running.safe_point()  # nobody asked it to stop
    assert _item("pm-dev")["reason"] == "busy" and world.after(60) == []
    world.end(running)
    assert len(world.started) == 2 and world.started[1].details["queued"]["pushes"] == 5
    world.end(world.started[1])
    assert world.after(600) == [] and len(world.started) == 2


def test_a_newer_push_replaces_an_update_that_changed_nothing_yet(world: World) -> None:
    triggers.request_update("pm-dev", "push 1")
    triggers.request_update("pm-dev", "push 2")
    world.after(20)
    running = world.started[0]
    triggers.request_update("pm-dev", "push 3")
    with pytest.raises(jobs.Superseded):
        running.safe_point()
    world.end(running, superseded=True)
    item = _item("pm-dev")
    assert deploy_queue.pushes_of(item) == 3 and [p["reason"] for p in item["pushes"]] == ["push 1", "push 2", "push 3"]
    assert "superseded" not in item["details"]
    assert world.after(20) == ["pm-dev"]
    assert len(world.started) == 2 and world.started[1].details["queued"]["pushes"] == 3


def test_past_its_last_safe_point_an_update_is_never_stopped(world: World) -> None:
    triggers.request_update("pm-dev", "push 1")
    world.after(20)
    running = world.started[0]
    running.safe_point(last=True)
    triggers.request_update("pm-dev", "push 2")
    running.safe_point()
    running.safe_point(last=True)
    assert running.ask_to_stop() is False
    world.end(running)
    assert world.after(20) == ["pm-dev"] and len(world.started) == 2


@pytest.mark.parametrize("name", ["pm-stage", "pm-prod"])
def test_other_stages_are_left_alone_by_default(world: World, name: str) -> None:
    triggers.request_update(name, "push 1")
    world.after(20)
    triggers.request_update(name, "push 2")
    world.started[0].safe_point()


def test_a_persons_update_is_never_replaced(world: World) -> None:
    jobs.start("pm-dev", "Get latest code", "update", operations.update_code, "pm-dev", user="ada",
               details={"build": "manual"})  # fmt: skip
    triggers.request_update("pm-dev", "push")
    world.started[0].safe_point()


def test_a_constant_stream_cannot_replace_every_update(world: World) -> None:
    triggers.request_update("pm-dev", "push")
    world.after(20)
    replaced = 0
    for _ in range(100):
        triggers.request_update("pm-dev", "push")
        try:
            if world.unfinished("pm-dev"):
                world.started[-1].safe_point()
        except jobs.Superseded:
            replaced += 1
            world.end(world.started[-1], superseded=True)
        if not world.unfinished("pm-dev"):
            world.after(5)
        else:
            world.clock.at += 5
    running = world.started[-1]
    assert running.status == "running" and replaced <= 7
    assert world.clock.at - running.started > 300  # it was let run although pushes kept coming


def test_cancelling_the_newer_push_keeps_the_replaced_one(world: World) -> None:
    triggers.request_update("pm-dev", "push 1")
    world.after(20)
    triggers.request_update("pm-dev", "push 2")
    assert deploy_queue.cancel("pm-dev", "ada")
    world.end(world.started[0], superseded=True)
    assert [j.details["queued"]["pushes"] for j in world.started[1:]] == [1]


# ---------------------------------------------------------------- the operations' safe points


def _asked(name: str = "pm-dev") -> Job:
    job = Job(name, "Automatic update", "update", "system")
    job.status = "running"
    return job


@pytest.fixture
def code(world: World, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """update_code with every command recorded instead of run."""
    ran: list[str] = []
    addons = store.addons_dir("pm-dev")
    subprocess.run(["git", "init", "-q", str(addons)], check=True)
    monkeypatch.setattr(operations, "capture", lambda *a, **k: "f" * 40)
    monkeypatch.setattr(operations, "snapshot", lambda addons: {".": "a" * 40})
    monkeypatch.setattr(operations, "_require_branch", lambda *a: ran.append("looked up"))
    monkeypatch.setattr(operations, "_back_up_before_update", lambda *a: ran.append("backup"))
    monkeypatch.setattr(operations, "_pull", lambda *a: ran.append("pull"))
    monkeypatch.setattr(testing, "options_of", lambda name: {"stage": "development", "demo_data": False})
    return ran


@pytest.mark.parametrize("safe", [True, False])
def test_an_update_stops_after_the_look_up_and_before_the_backup_or_the_code(
    code: list[str], monkeypatch: pytest.MonkeyPatch, safe: bool
) -> None:
    monkeypatch.setattr(operations.stages, "safe_updates", lambda env: safe)
    job = _asked()
    # the push arrives while the new code is looked up
    monkeypatch.setattr(operations, "_require_branch", lambda *a: code.append("looked up") or job.ask_to_stop())
    monkeypatch.setattr(job, "run", lambda *a, **k: None)
    with pytest.raises(jobs.Superseded):
        operations.update_code(job, "pm-dev")
    assert code == ["looked up"]


@pytest.mark.parametrize(("safe", "stop_first"), [(True, True), (True, False), (False, True)])
def test_an_update_does_not_stop_once_the_backup_or_the_code_began(
    code: list[str], monkeypatch: pytest.MonkeyPatch, safe: bool, stop_first: bool
) -> None:
    monkeypatch.setattr(operations.settings, "update_stop_before_backup", stop_first)
    monkeypatch.setattr(operations.stages, "safe_updates", lambda env: safe)
    job = _asked()
    answers: list[bool] = []
    first = "_back_up_before_update" if safe and not stop_first else "_pull"
    monkeypatch.setattr(operations, first, lambda *a: answers.append(job.ask_to_stop()))
    monkeypatch.setattr(job, "run", lambda *a, **k: None)
    operations.update_code(job, "pm-dev")
    assert answers == [False]


def test_a_new_build_does_not_stop_once_the_code_changes(code: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    job = _asked()
    job.ask_to_stop()
    with pytest.raises(jobs.Superseded):
        testing.new_build(job, "pm-dev")
    assert code == ["looked up"]
    job = _asked()

    class Reached(Exception):
        pass

    def pull(*args: Any) -> None:
        assert job.ask_to_stop() is False
        raise Reached

    monkeypatch.setattr(operations, "_pull", pull)
    with pytest.raises(Reached):
        testing.new_build(job, "pm-dev")


def test_a_replaced_job_is_no_failure() -> None:
    def work(job: Job) -> None:
        job.step("Checking")
        job.ask_to_stop()
        job.safe_point()

    job = Job("pm-none", "Automatic update", "update", "system")
    jobs._run(job, work, ())
    assert job.status == "success" and job.superseded and job.failure is None
    assert job.steps[0]["status"] == "done" and job.notes[0]["text"] == jobs.REPLACED
    assert job.ask_to_stop() is False


# ---------------------------------------------------------------- the build history


@pytest.fixture
def repository(world: World, tmp_path: Any) -> Iterator[Callable[..., str]]:
    """A project whose development instance has a clone; commit() adds a commit to it and returns its hash."""
    project = projects.create(repository="Acme/Merged", odoo_version="19.0", edition="community", origin="linked",
                              user="t")  # fmt: skip
    _instance("pm-dev", project["id"])
    addons = store.addons_dir("pm-dev")
    git = ["git", "-C", str(addons), "-c", "user.name=Ada", "-c", "user.email=ada@example.com"]
    subprocess.run(["git", "init", "-q", "-b", "main", str(addons)], check=True)

    def commit(subject: str) -> str:
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", subject], check=True)
        return subprocess.run([*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()

    commit.project = project["id"]  # type: ignore[attr-defined]
    commit("first")
    yield commit
    for key in list(storage().all(builds.COLLECTION)):
        storage().delete(builds.COLLECTION, key)
    projects.remove(project["id"])


def _built(job: Job, during: Callable[[], object]) -> None:
    builds.job_started(job)
    during()
    job.status = "success"
    builds.job_ended(job)


def test_the_build_says_how_many_pushes_and_which_commits_it_covers(
    world: World, repository: Any, admin: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(builds, "_report_start", lambda *a: None)
    live.change({"checks_enabled": False, "push_commits_shown": 2})
    for number in range(4):
        triggers.request_update("pm-dev", f"push {number}")
    world.after(20)
    _built(world.started[0], lambda: [repository(f"change {n}") for n in range(4)])
    client, headers = admin
    page = client.get(f"/api/v1/projects/{repository.project}/branches/main/history", headers=headers).get_json()
    entries = page["data"]["entries"] if isinstance(page["data"], dict) else page["data"]
    build = next(e for e in entries if e["type"] == "build")
    assert build["merged"]["pushes"] == 4 and build["merged"]["total"] == 4
    assert [c["subject"] for c in build["merged"]["commits"]] == ["change 1", "change 2", "change 3"]
    assert build["commit"]["subject"] == "change 3"


def test_a_replaced_update_leaves_no_build_and_its_commit_is_reported_by_the_next(
    world: World, repository: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo.projects import commit_status

    reported: list[list[str]] = []
    monkeypatch.setattr(builds, "_report_start", lambda *a: None)
    monkeypatch.setattr(commit_status, "finished", lambda p, b, s, status, r, shas, **k: reported.append(shas))
    live.change({"checks_enabled": False})
    triggers.request_update("pm-dev", "push")
    world.after(20)
    replaced = world.started[0]
    builds.job_started(replaced)
    builds._pending[replaced.id] = ["a" * 40]
    replaced.details["superseded"] = True
    replaced.status = "success"
    builds.job_ended(replaced)
    assert not builds.history(repository.project, "main") and reported == []
    deploy_queue.job_ended(replaced)
    _built(world.started[1], lambda: repository("change"))
    assert len(builds.history(repository.project, "main")) == 1
    assert len(reported) == 1 and "a" * 40 in reported[0] and len(reported[0]) == 2


# ---------------------------------------------------------------- very many pushes


def test_ten_thousand_pushes_are_one_run_per_instance(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    live.change({"build_preflight": True})
    read_all: list[str] = []
    original = type(storage()).all

    def watched(self: Any, collection: str) -> dict[str, Any]:
        read_all.append(collection)
        return original(self, collection)

    created: list[threading.Thread] = []
    begin = threading.Thread.start
    monkeypatch.setattr(threading.Thread, "start", lambda self: (created.append(self), begin(self))[1])
    monkeypatch.setattr(type(storage()), "all", watched)
    before = threading.active_count()
    for number in range(10_000):
        triggers.request_update(NAMES[number % len(NAMES)], f"push {number}")
        world.clock.at += 0.001
    assert created == [] and threading.active_count() <= before
    assert deploy_queue.COLLECTION not in read_all  # the cost of a push does not grow with what waits
    documents = original(storage(), deploy_queue.COLLECTION)
    assert sorted(documents) == sorted(NAMES)
    assert all(d["count"] == 2000 and len(d["pushes"]) == deploy_queue.PUSHES_KEPT for d in documents.values())
    assert sorted(world.after(20)) == sorted(NAMES)
    assert len(world.started) == len(NAMES)
    assert {j.details["queued"]["pushes"] for j in world.started} == {2000}
    for job in list(world.started):
        world.end(job)
    assert world.after(600) == [] and len(world.started) == len(NAMES)


def test_without_a_wait_one_thread_checks_the_repository_for_a_burst(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    live.change({"push_settle_seconds": 0, "build_preflight": True})
    go, checks = threading.Event(), []

    def check(name: str) -> list[Any]:
        checks.append(name)
        go.wait(10)
        return []

    monkeypatch.setattr(preflight, "project_check", check)
    before = threading.active_count()
    for number in range(200):
        triggers.request_update("pm-dev", f"push {number}")
    assert threading.active_count() <= before + 1
    assert deploy_queue.pushes_of(_item("pm-dev")) == 199
    go.set()
    deadline = time.monotonic() + 10
    while triggers._CHECKING and time.monotonic() < deadline:
        time.sleep(0.01)
    assert checks == ["pm-dev"] and len(world.started) == 1
    assert world.started[0].details["queued"]["pushes"] == 200 and deploy_queue.item_of("pm-dev") is None


def test_the_order_of_arrival_is_kept(world: World) -> None:
    for name in ("pm-dev3", "pm-dev", "pm-dev2"):
        triggers.request_update(name, "push")
    assert [i["instance"] for i in deploy_queue.items()] == ["pm-dev3", "pm-dev", "pm-dev2"]


def test_work_asked_for_again_runs_once_more_in_the_same_thread() -> None:
    waiting: list[Callable[[], object]] = []
    ran: list[int] = []
    work = Coalesced(waiting.append)
    assert work.ask("a", lambda: [ran.append(0), *[work.ask("a", lambda n=n: ran.append(n)) for n in range(1, 50)]])
    assert work.working() == 1 and len(waiting) == 1
    waiting[0]()
    assert ran == [0, 49] and work.working() == 0


def test_a_failure_does_not_stop_the_work_asked_for_next() -> None:
    ran: list[int] = []
    work = Coalesced(lambda fn: fn())

    def fails() -> None:
        work.ask("a", lambda: ran.append(1))
        raise RuntimeError

    work.ask("a", fails)
    assert ran == [1] and work.working() == 0
