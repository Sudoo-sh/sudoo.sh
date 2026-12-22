"""Running the code checks of a build (checks/runner.py) and keeping their results (checks/results.py). Docker never
runs: a stand-in records each command and answers with an exit code and an output, the way the other build tests
stand in for jobs."""

from __future__ import annotations

import shutil
import sys
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from sudoo import projects
from sudoo.checks import catalogue, results, runner
from sudoo.config import settings
from sudoo.core.jobs import Job
from sudoo.instances import store
from sudoo.projects import builds
from sudoo.storage import storage

NAME = "ck-dev"
Answer = Callable[[list[str]], tuple[int, bytes]]


class Docker:
    """Records docker commands; `answer` decides the exit code and output of each."""

    def __init__(self) -> None:
        self.commands: list[list[str]] = []
        self.stdin: list[bytes | None] = []
        self.answer: Answer = lambda args: (0, b"")

    def __call__(self, args: list[str], timeout: float, stdin: bytes | None = None,
                 stop: threading.Event | None = None) -> tuple[int, bytes]:  # fmt: skip
        self.commands.append(args)
        self.stdin.append(stdin)
        return self.answer(args)

    def runs(self, step: str) -> list[list[str]]:
        return [c for c in self.commands if c[:2] == ["docker", "run"] and any(a.endswith(f"-{step}") for a in c)]


def _instance(project_id: str, stage: str = "development", edition: str = "community") -> Path:
    folder = store.folder(NAME)
    addons = folder / "addons"
    (addons / "sale_custom" / "views").mkdir(parents=True, exist_ok=True)
    (addons / "sale_custom" / "__manifest__.py").write_text('{"name": "S", "version": "19.0.1.0.0"}')
    (addons / ".git").mkdir(exist_ok=True)
    (addons / ".git" / "config").write_text("[secret]\n")
    (folder / "docker-compose.yml").write_text("services: {}\n")
    store.write_env(NAME, {"ODOO_VERSION": "19.0", "EDITION": edition, "DB_NAME": "ck_dev", "GIT_BRANCH": "dev",
                           "STAGE": stage, "PROJECT": project_id, "GATEWAY_PORT": 39880, "ODOO_PORT": 39881,
                           "ODOO_IMAGE_REF": "odoo:19.0@sha256:" + "a" * 64,
                           "DB_IMAGE_REF": "postgres:16@sha256:" + "b" * 64})  # fmt: skip
    return addons


@pytest.fixture()
def docker(monkeypatch: pytest.MonkeyPatch) -> Iterator[Docker]:
    fake = Docker()
    monkeypatch.setattr(runner, "_run", fake)
    monkeypatch.setattr(runner, "_spawn", lambda fn: fn())  # at once, in the test's thread
    monkeypatch.setattr(runner, "_known_modules", lambda name: ["base", "sale", "web"])
    monkeypatch.setattr(runner, "_wait_seconds", 0)
    yield fake


@pytest.fixture()
def project() -> Iterator[dict[str, Any]]:
    found = projects.create(repository="Acme/Checked", odoo_version="19.0", edition="community", origin="linked",
                            user="t")  # fmt: skip
    yield found
    shutil.rmtree(store.folder(NAME), ignore_errors=True)
    shutil.rmtree(settings.odoo_root / "checks", ignore_errors=True)
    for key in list(storage().all(builds.COLLECTION)):
        storage().delete(builds.COLLECTION, key)
    for key in list(storage().all(results.COLLECTION)):
        storage().delete(results.COLLECTION, key)
    projects.remove(found["id"])


def _build(project_id: str) -> str:
    entry = builds.add_entry({"type": "build", "project": project_id, "branch": "dev", "instance": NAME,
                              "status": "success", "trigger": "push", "job": "j1"})  # fmt: skip
    return str(entry["id"])


def _only(monkeypatch: pytest.MonkeyPatch, checks: str) -> None:
    monkeypatch.setattr(settings, "checks_default", checks)


def _entry(project_id: str, build_id: str) -> dict[str, Any]:
    return next(e for e in builds.history(project_id, "dev") if e["id"] == build_id)


def test_every_default_check_runs_isolated_on_a_copy_without_git(
    docker: Docker, project: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    _instance(project["id"])
    build = _build(project["id"])
    copies: list[list[str]] = []

    def answer(args: list[str]) -> tuple[int, bytes]:
        if args[:3] == ["docker", "image", "inspect"]:
            return 1, b"No such image"
        mount = next((a for a in args if "target=/code" in a), "")
        if mount:
            code = Path(mount.split("source=")[1].split(",")[0])
            copies.append(sorted(p.relative_to(code).as_posix() for p in code.rglob("*")))
        return 0, b"All done.\n"

    docker.answer = answer
    runner.schedule(NAME, project["id"], "dev", build)
    found = results.read(build)
    assert found is not None and found["status"] == "done"
    ids = [r["id"] for r in found["results"]]
    assert ids == ["formatting", "lint", "module", "frontend", "tests", "security"]
    by_id = {r["id"]: r for r in found["results"]}
    assert by_id["formatting"]["status"] == "pass" and by_id["formatting"]["summary"] == "No problem found."
    assert by_id["frontend"]["status"] == "not_run"  # no static/ folder
    assert all(isinstance(r["seconds"], (int, float)) for r in found["results"])
    # the image is built once, from the recipe with the pinned tools, before any check
    build_cmd = next(i for i, c in enumerate(docker.commands) if c[:3] == ["docker", "build", "--quiet"])
    assert docker.stdin[build_cmd] == catalogue.dockerfile(catalogue.versions("")).encode()
    image = catalogue.image_tag(catalogue.versions(""))
    assert all(image in c for c in docker.runs("formatting-black") + docker.runs("lint-ruff"))
    # the copy never holds the repository's .git (its remote, its credentials)
    assert copies and all(not any(p.startswith(".git") for p in paths) for paths in copies)
    assert "sale_custom/__manifest__.py" in copies[0]
    # every check container is isolated
    for command in docker.runs("lint-ruff") + docker.runs("security-secrets"):
        assert command[command.index("--network") + 1] == "none" and "--read-only" in command
    # the work folder is gone afterwards
    assert not any((settings.odoo_root / "checks").glob("*/code"))
    assert _entry(project["id"], build)["checks"] == {"status": "pass", "total": 5, "passed": 5, "warnings": 0,
                                                       "not_run": 1, "unavailable": 0}  # fmt: skip


def test_a_failing_tool_is_a_warning_with_its_summary_and_its_output_is_scrubbed_and_cut(
    docker: Docker, project: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    _only(monkeypatch, "lint")
    monkeypatch.setattr(settings, "checks_output_kb", 4)
    _instance(project["id"])
    build = _build(project["id"])
    noisy = "sale_custom/models/x.py:1:1: F401 unused import\n" * 200 + "password=hunter2secret\nFound 201 errors.\n"

    def answer(args: list[str]) -> tuple[int, bytes]:
        if args[-1] == "." and "ruff" in args:
            return 1, noisy.encode()
        return 0, b""

    docker.answer = answer
    runner.schedule(NAME, project["id"], "dev", build)
    lint = (results.read(build) or {})["results"][0]
    assert lint["status"] == "warning"
    assert lint["summary"] == "ruff: Found 201 errors."
    assert lint["cut"] is True and len(lint["output"].encode()) <= 4 * 1024 + 200
    assert "hunter2secret" not in lint["output"]
    assert _entry(project["id"], build)["checks"]["status"] == "warning"
    assert _entry(project["id"], build)["status"] == "success"  # the build itself is unchanged: report only


def test_a_check_that_takes_too_long_is_stopped_and_removed(
    docker: Docker, project: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    _only(monkeypatch, "formatting")
    _instance(project["id"])
    build = _build(project["id"])
    docker.answer = lambda args: (runner.TIMED_OUT, b"") if "black" in args else (0, b"")
    runner.schedule(NAME, project["id"], "dev", build)
    formatting = (results.read(build) or {})["results"][0]
    assert formatting["status"] == "timed_out" and "10 minutes" in formatting["summary"]
    run_id = next(c for c in docker.runs("formatting-black"))
    name = run_id[run_id.index("--name") + 1]
    assert ["docker", "rm", "--force", name] in docker.commands


def test_a_container_that_cannot_start_is_unavailable_not_a_warning(
    docker: Docker, project: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    _only(monkeypatch, "module")
    _instance(project["id"])
    build = _build(project["id"])
    docker.answer = lambda args: (
        (125, b"docker: Error response from daemon") if args[:2] == ["docker", "run"] else (0, b"")
    )
    runner.schedule(NAME, project["id"], "dev", build)
    module = (results.read(build) or {})["results"][0]
    assert module["status"] == "unavailable"
    assert _entry(project["id"], build)["checks"]["status"] == "unavailable"


def test_without_the_image_every_check_is_unavailable(
    docker: Docker, project: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    _only(monkeypatch, "lint,module")
    monkeypatch.setattr(settings, "checks_image", "ghcr.io/acme/checks:1")
    _instance(project["id"])
    build = _build(project["id"])
    docker.answer = lambda args: (1, b"denied") if args[1] in ("image", "pull") else (0, b"")
    runner.schedule(NAME, project["id"], "dev", build)
    assert ["docker", "pull", "--", "ghcr.io/acme/checks:1"] in docker.commands
    found = (results.read(build) or {})["results"]
    assert {r["status"] for r in found} == {"unavailable"} and "could not be downloaded" in found[0]["summary"]
    assert not docker.runs("lint-ruff")


def test_the_module_check_gets_odoos_module_names(
    docker: Docker, project: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    _only(monkeypatch, "module")
    _instance(project["id"])
    build = _build(project["id"])
    seen: list[str] = []

    def answer(args: list[str]) -> tuple[int, bytes]:
        mount = next((a for a in args if "target=/input" in a), "")
        if mount:
            seen.append((Path(mount.split("source=")[1].split(",")[0]) / "modules.txt").read_text())
        return 0, b""

    docker.answer = answer
    runner.schedule(NAME, project["id"], "dev", build)
    assert seen == ["base\nsale\nweb\n"]


def test_frontend_and_repository_checks_run_only_when_the_repository_has_them(
    docker: Docker, project: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    _only(monkeypatch, "frontend,repository")
    addons = _instance(project["id"])
    (addons / "sale_custom" / "static" / "src").mkdir(parents=True)
    (addons / ".pre-commit-config.yaml").write_text("repos: []\n")
    build = _build(project["id"])
    runner.schedule(NAME, project["id"], "dev", build)
    assert docker.runs("frontend-prettier") and docker.runs("frontend-eslint")
    repository = docker.runs("repository-pre-commit")[0]
    assert "type=volume,source=sudoo-checks-hooks-" + project["id"] in " ".join(repository)
    assert not docker.runs("fetch")  # no network for checks unless the server allows the fetch step
    monkeypatch.setattr(settings, "checks_fetch_network", True)
    build = _build(project["id"])
    runner.schedule(NAME, project["id"], "dev", build)
    fetch = docker.runs("fetch")[0]
    assert fetch[fetch.index("--network") + 1] == "bridge"


def test_the_repository_hooks_without_a_network_say_so(
    docker: Docker, project: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    _only(monkeypatch, "repository")
    addons = _instance(project["id"])
    (addons / ".pre-commit-config.yaml").write_text("repos: []\n")
    build = _build(project["id"])
    docker.answer = lambda args: (3, b"fatal: unable to access 'https://github.com/x/y/'") if "sh" in args else (0, b"")
    runner.schedule(NAME, project["id"], "dev", build)
    found = (results.read(build) or {})["results"][0]
    assert found["status"] == "not_run" and "CHECKS_FETCH_NETWORK" in found["summary"]


def test_the_odoo_tests_run_on_a_throwaway_database_and_everything_goes(
    docker: Docker, project: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    _only(monkeypatch, "tests")
    _instance(project["id"])
    build = _build(project["id"])
    log = (
        "2026-12-15 10:00:00,000 1 INFO checks odoo.modules.loading: loading 1 modules...\n"
        "2026-12-15 10:00:01,000 1 INFO checks odoo.tests.result: 0 failed, 0 error(s) of 12 tests when loading "
        "database 'checks'\n"
    )
    docker.answer = lambda args: (0, log.encode()) if any(a.endswith("-odoo") for a in args) else (0, b"")
    runner.schedule(NAME, project["id"], "dev", build)
    tests = (results.read(build) or {})["results"][0]
    assert tests["status"] == "pass" and tests["summary"] == "12 tests passed."
    text = [" ".join(c) for c in docker.commands]
    network = next(i for i, c in enumerate(text) if "network create --internal" in c)
    database = next(i for i, c in enumerate(text) if c.startswith("docker run --detach") and "-db" in c)
    odoo = next(i for i, c in enumerate(docker.commands) if docker.commands[i] in docker.runs("odoo"))
    removed = next(i for i, c in enumerate(text) if c.startswith("docker rm --force") and "-odoo" in c)
    network_gone = next(i for i, c in enumerate(text) if c.startswith("docker network rm"))
    assert network < database < odoo < removed < network_gone
    command = docker.commands[odoo]
    assert "odoo:19.0@sha256:" + "a" * 64 in command
    assert command[command.index("-i") + 1] == "sale_custom" and "--test-enable" in command
    assert "--with-demo" in command and "--stop-after-init" in command
    assert "--addons-path=/mnt/checked-addons" in command
    assert "postgres:16@sha256:" + "b" * 64 in docker.commands[database]


def test_an_error_in_odoos_log_is_a_warning_and_a_timeout_still_cleans_up(
    docker: Docker, project: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    _only(monkeypatch, "tests")
    _instance(project["id"], edition="enterprise")
    enterprise = settings.odoo_root / "enterprise-test" / "19.0"
    enterprise.mkdir(parents=True, exist_ok=True)
    store.write_env(NAME, {**store.read_env(NAME), "ENTERPRISE_FOLDER": str(enterprise)})
    build = _build(project["id"])
    log = "2026-12-15 10:00:00,000 1 ERROR checks odoo.addons.mail.models.mail_mail: cannot send\n"
    docker.answer = lambda args: (0, log.encode()) if any(a.endswith("-odoo") for a in args) else (0, b"")
    runner.schedule(NAME, project["id"], "dev", build)
    tests = (results.read(build) or {})["results"][0]
    assert tests["status"] == "warning" and "ERROR" in tests["summary"]
    odoo = docker.runs("odoo")[0]
    assert any("target=/mnt/enterprise-addons,readonly" in a for a in odoo)
    assert any(a.startswith("--addons-path=") and a.endswith(",/mnt/enterprise-addons") for a in odoo)
    # a timeout: the containers and the network still go
    build = _build(project["id"])
    docker.commands.clear()
    docker.answer = lambda args: (runner.TIMED_OUT, b"") if any(a.endswith("-odoo") for a in args) else (0, b"")
    runner.schedule(NAME, project["id"], "dev", build)
    tests = (results.read(build) or {})["results"][0]
    assert tests["status"] == "timed_out" and "60 minutes" in tests["summary"]
    assert any(c[:3] == ["docker", "network", "rm"] for c in docker.commands)
    shutil.rmtree(settings.odoo_root / "enterprise-test", ignore_errors=True)


def test_a_repository_without_modules_has_no_tests_to_run(
    docker: Docker, project: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    _only(monkeypatch, "tests")
    addons = _instance(project["id"])
    shutil.rmtree(addons / "sale_custom")
    build = _build(project["id"])
    runner.schedule(NAME, project["id"], "dev", build)
    assert (results.read(build) or {})["results"][0]["status"] == "not_run"
    assert not docker.runs("odoo")


def test_custom_checks_run_their_command_with_their_own_minutes(
    docker: Docker, project: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    _only(monkeypatch, "")
    monkeypatch.setattr(
        settings, "checks_custom", '[{"name": "Notes", "command": "python3 -m notes --x", "minutes": 2}]'
    )
    _instance(project["id"])
    build = _build(project["id"])
    timeouts: list[float] = []

    def call(args: list[str], timeout: float, stdin: bytes | None = None, stop: object = None) -> tuple[int, bytes]:
        if args[:2] == ["docker", "run"]:
            timeouts.append(timeout)
        return docker(args, timeout, stdin)

    monkeypatch.setattr(runner, "_run", call)
    runner.schedule(NAME, project["id"], "dev", build)
    run = docker.runs("custom-notes")[0]
    assert run[-3:] == ["python3", "-m", "notes", "--x"][-3:] and run[run.index("--network") + 1] == "none"
    assert timeouts == [120]
    assert (results.read(build) or {})["results"][0]["name"] == "Notes"


def test_nothing_runs_when_no_check_applies_or_checks_are_off(
    docker: Docker, project: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    _instance(project["id"])
    monkeypatch.setattr(settings, "checks_enabled", False)
    build = _build(project["id"])
    runner.schedule(NAME, project["id"], "dev", build)
    assert docker.commands == [] and results.read(build) is None
    assert "checks" not in _entry(project["id"], build)


def test_a_restart_marks_unfinished_checks_unavailable(project: dict[str, Any]) -> None:
    build = _build(project["id"])
    results.start(build, {"project": project["id"], "branch": "dev", "instance": NAME, "stage": "development"},
                  [{"id": "lint", "name": "lint", "kind": "builtin"}])  # fmt: skip
    assert _entry(project["id"], build)["checks"]["status"] == "running"
    results.cut_off()
    found = results.read(build) or {}
    assert found["status"] == "done" and found["results"][0]["status"] == "unavailable"
    assert _entry(project["id"], build)["checks"]["status"] == "unavailable"


def test_results_of_builds_no_longer_kept_are_removed(project: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "project_builds_kept", 1)
    old = _build(project["id"])
    results.start(old, {"project": project["id"], "branch": "dev", "instance": NAME, "stage": "development"}, [])
    time.sleep(0.01)
    new = _build(project["id"])  # the old build is trimmed from the branch's history
    results.start(new, {"project": project["id"], "branch": "dev", "instance": NAME, "stage": "development"}, [])
    results.finish(new)
    assert results.read(old) is None and results.read(new) is not None


def test_a_finished_build_job_schedules_its_checks(project: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    _instance(project["id"])
    scheduled: list[tuple[str, str, str, str]] = []
    monkeypatch.setattr(runner, "schedule", lambda *args: scheduled.append(args))
    monkeypatch.setattr(builds, "_report_start", lambda *args: None)
    monkeypatch.setattr(builds.gitrepo, "commit", lambda addons, ref: {"sha": "abc1234", "full_sha": "abc1234"})
    for status in ("success", "failed"):
        job = Job(NAME, "Automatic update: push", "update", "system")
        job.details = {"build": "manual"}
        monkeypatch.setattr(builds, "_code", lambda name: {".": "before"})
        builds.job_started(job)
        monkeypatch.setattr(builds, "_code", lambda name: {".": "after"})  # new code was built
        job.status, job.finished = status, time.time()
        builds.job_ended(job)
    assert len(scheduled) == 1 and scheduled[0][:3] == (NAME, project["id"], "dev")


# ---------------------------------------------------------------- a newer build replaces the checks of the older ones


@pytest.fixture()
def threads(monkeypatch: pytest.MonkeyPatch, docker: Docker) -> list[Callable[[], None]]:
    """The threads the runner would start, for the test to run when it wants."""
    asked: list[Callable[[], None]] = []
    monkeypatch.setattr(runner, "_spawn", asked.append)
    return asked


def _statuses(build: str) -> list[str]:
    return [r["status"] for r in (results.read(build) or {})["results"]]


def test_five_quick_builds_leave_one_waiting_run(
    docker: Docker, threads: list[Callable[[], None]], project: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    _only(monkeypatch, "lint,module")
    _instance(project["id"])
    made = [_build(project["id"]) for _ in range(5)]
    for build in made:
        runner.schedule(NAME, project["id"], "dev", build)
    assert len(threads) == 1 and [run.build_id for run in runner._waiting] == [made[-1]]
    assert len(list((settings.odoo_root / "checks").glob("*/code"))) == 1  # the dropped runs' copies are gone
    threads[0]()
    assert [_statuses(build) for build in made] == [["replaced"] * 2] * 4 + [["pass"] * 2]
    assert len(docker.runs("lint-ruff")) == 1
    old = _entry(project["id"], made[0])["checks"]
    assert old["status"] == "replaced" and old["warnings"] == old["unavailable"] == old["total"] == 0
    first = (results.read(made[0]) or {})["results"][0]
    assert first["summary"] == "Replaced by a newer push"
    assert runner._workers == 0 and not runner._waiting and not runner._running


def test_a_running_check_is_stopped_and_its_container_removed(
    docker: Docker, threads: list[Callable[[], None]], project: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    _only(monkeypatch, "formatting,tests,security")
    _instance(project["id"])
    old, new = _build(project["id"]), _build(project["id"])

    def answer(args: list[str]) -> tuple[int, bytes]:
        if any(a.endswith("-odoo") for a in args) and args[1] == "run" and not runner._waiting:
            runner.schedule(NAME, project["id"], "dev", new)  # the newer build ends while the old one's tests run
            return runner.STOPPED, b""
        return 0, b""

    docker.answer = answer
    runner.schedule(NAME, project["id"], "dev", old)
    monkeypatch.setattr(runner, "execute", _only_first(runner.execute))
    threads[0]()
    assert _statuses(old) == ["pass", "replaced", "replaced"]
    text = [" ".join(c) for c in docker.commands]
    assert any(c.startswith("docker rm --force") and "-odoo" in c for c in text)
    assert any(c.startswith("docker network rm") for c in text)
    assert not docker.runs("security-secrets")  # nothing more of it ran
    assert len(threads) == 1  # the same thread went on with the newer build


def _only_first(execute: Callable[[Any], None]) -> Callable[[Any], None]:
    ran: list[Any] = []

    def once(run: Any) -> None:
        ran.append(run)
        if len(ran) == 1:
            execute(run)

    return once


def test_with_the_setting_off_every_build_is_checked(
    docker: Docker, threads: list[Callable[[], None]], project: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    _only(monkeypatch, "module")
    monkeypatch.setattr(settings, "checks_replace_older", False)
    _instance(project["id"])
    made = [_build(project["id"]) for _ in range(3)]
    for build in made:
        runner.schedule(NAME, project["id"], "dev", build)
    assert len(threads) == 1
    threads[0]()
    assert [_statuses(build) for build in made] == [["pass"]] * 3


def test_a_result_that_arrives_late_does_not_undo_replaced(project: dict[str, Any]) -> None:
    build = _build(project["id"])
    where = {"project": project["id"], "branch": "dev", "instance": NAME, "stage": "development"}
    results.start(build, where, [{"id": "lint", "name": "lint", "kind": "builtin"}])
    assert results.replace_older(NAME, "newer") == [build] and results.replaced(build)
    results.record(build, "lint", status="warning", summary="late")
    results.finish(build)
    assert _statuses(build) == ["replaced"]


def test_a_command_is_ended_when_the_run_is_replaced_or_too_slow(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runner, "STOP_LOOK_SECONDS", 0.05)
    stop = threading.Event()
    threading.Timer(0.2, stop.set).start()
    begun = time.monotonic()
    assert runner._run([sys.executable, "-c", "import time; time.sleep(30)"], 60, stop=stop) == (runner.STOPPED, b"")
    assert runner._run([sys.executable, "-c", "import time; time.sleep(30)"], 0.2) == (runner.TIMED_OUT, b"")
    assert time.monotonic() - begun < 10
    echo = "import sys; sys.stdout.write(sys.stdin.read()); sys.stderr.write('!'); sys.exit(3)"
    big = b"x" * 300_000
    assert runner._run([sys.executable, "-c", echo], 30, big, threading.Event()) == (3, big + b"!")
