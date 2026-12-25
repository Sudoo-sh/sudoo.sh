"""Running a build's code checks, beside the build: they never hold the instance, its job or its deployment.

When a build's job succeeds (projects/builds.py), schedule():

    1. reads which checks apply (policy.plan for the instance's stage); none: nothing happens;
    2. copies the build's code at once, without .git (no remote address, no credential), into a work folder of its
       own under <ODOO_ROOT>/checks/<run>/code, with Odoo's module names (read from the instance's database) in
       input/modules.txt and the repository's .pre-commit-config.yaml alone in config/;
    3. records every check "queued" (results.py) and runs them in a background thread, at most CHECKS_PARALLEL
       builds at a time on this server; the work folder is removed when they end, whatever happened.

With CHECKS_REPLACE_OLDER, a newer build of the instance replaces the checks of its older ones (_replace_older): those
that wait are dropped, one that runs is stopped (checks only read a copy of the code), and their results say so
("replaced"). So at most one run waits per instance. The waiting runs are kept in a queue (_waiting) that at most
CHECKS_PARALLEL threads work through: a waiting run has no thread of its own.

The checks image is made ready first (CHECKS_IMAGE pulled, or sudoo-checks built from catalogue.dockerfile with
CHECKS_TOOL_VERSIONS): the only moment the server fetches tools. Without it every check but the Odoo tests is
"unavailable". Each check is then one container per tool (isolation.py), stopped and removed after its minutes.

The Odoo tests check installs the repository's modules with demo data on a fresh database (a throwaway PostgreSQL on
an internal network of the run only), runs their tests (post_install included) and reads Odoo's log with
projects/testing.parse_log: a failing test, or any ERROR or CRITICAL line, is a warning; the whole log is the check's
output. The containers and the network are removed afterwards, also after a timeout or an error.

Commands go through _run (subprocess; replaced by the tests, which never run Docker).
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sudoo import frameworks, projects
from sudoo.checks import catalogue, isolation, policy, results
from sudoo.checks.isolation import CheckRefused, Workspace
from sudoo.config import settings
from sudoo.core.odoo_args import demo_args
from sudoo.explain.scrub import scrub
from sudoo.instances import odoo as instance_odoo
from sudoo.instances import stages, store
from sudoo.projects import testing
from sudoo.repos.gitrepo import module_folders, own_modules

TIMED_OUT = 124
STOPPED = -1  # the run was replaced by a newer build's while the command ran
STOP_LOOK_SECONDS = 1.0  # how often a running check looks whether it was replaced
UNSTARTED = (125, 126, 127)  # docker's own: the container could not start, or the command does not exist in it
NO_NETWORK = ("unable to access", "Could not resolve host", "Temporary failure in name resolution", "Network is "
              "unreachable")  # fmt: skip
REPOSITORY_SCRIPT = (
    "set -eu; cp -r /code /tmp/w && cd /tmp/w && git init -q && git add -A && "
    "pre-commit run --all-files --show-diff-on-failure --color never"
)
DB_NAME = "checks"
_ERROR_LINE = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d+ \d+ (ERROR|CRITICAL) \S+ (\S+): ?(.*)$")
_wait_seconds = 60  # how long the throwaway database may take to accept connections
_image_lock = threading.Lock()
_queue_lock = threading.Lock()
_waiting: list[Run] = []  # the runs that wait for a thread, oldest first
_running: list[Run] = []
_workers = 0  # the threads that work through _waiting

LOG = logging.getLogger(__name__)
Runner = Callable[..., tuple[int, bytes]]


class Replaced(Exception):
    """The run was replaced by a newer build's: nothing more of it runs."""


def _run(args: list[str], timeout: float, stdin: bytes | None = None,
         stop: threading.Event | None = None) -> tuple[int, bytes]:  # fmt: skip
    """Run a command: (its exit code, its output). TIMED_OUT after `timeout` seconds, STOPPED soon after `stop` is
    set; the command is ended in both cases."""
    deadline = time.monotonic() + timeout
    with subprocess.Popen(args, stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:  # noqa: S603  # fmt: skip
        while True:
            left = deadline - time.monotonic()
            ended = STOPPED if stop is not None and stop.is_set() else TIMED_OUT if left <= 0 else None
            if ended is not None:
                process.kill()
                process.communicate()
                return ended, b""
            try:
                out, err = process.communicate(stdin, timeout=left if stop is None else min(left, STOP_LOOK_SECONDS))
            except subprocess.TimeoutExpired:
                continue
            return process.returncode, out + err


def _spawn(fn: Callable[[], None]) -> None:  # pragma: no cover - replaced by the tests
    threading.Thread(target=fn, name="code-checks", daemon=True).start()


@dataclass
class Run:
    run_id: str
    build_id: str
    name: str
    project_id: str
    stage: str
    series: str
    folder: Path
    workspace: Workspace
    checks: list[dict[str, Any]]
    odoo_image: str
    db_image: str
    enterprise: str | None
    static: bool
    precommit: bool
    hooks: str
    extra: dict[str, Any] = field(default_factory=dict)
    stop: threading.Event = field(default_factory=threading.Event)  # set when a newer build replaced it


def _known_modules(name: str) -> list[str]:  # pragma: no cover - reads the instance's database (Docker)
    """Odoo's module names, from the instance's database; [] when they cannot be read."""
    from sudoo.core.shell import capture

    db = (store.read_env(name).get("DB_NAME") or "").split(",")[0]
    try:
        listed = capture(["docker", "exec", store.container(name, "db"), "psql", "-U", "odoo", "-d", db, "-tAc",
                          "SELECT name FROM ir_module_module ORDER BY name"])  # fmt: skip
    except Exception:  # noqa: BLE001 - the module check then skips dependencies
        return []
    return [line.strip() for line in listed.splitlines() if re.fullmatch(r"[a-z0-9_]+", line.strip())]


def _hooks_volume(project_id: str) -> str:
    return "sudoo-checks-hooks-" + (re.sub(r"[^a-z0-9-]+", "-", project_id.lower()).strip("-")[:60] or "project")


def _has_static(code: Path) -> bool:
    for _root, dirs, _ in os.walk(code):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d != "node_modules"]
        if "static" in dirs:
            return True
    return False


def prepare(name: str, project_id: str, build_id: str, checks: list[dict[str, Any]]) -> Run:
    """The run's work folder: the copy of the code, the inputs, the repository's pre-commit configuration."""
    env = store.read_env(name)
    run_id = uuid.uuid4().hex[:12]
    base = settings.odoo_root / "checks"
    folder = base / run_id
    code, inputs, config = folder / "code", folder / "input", folder / "config"
    folder.mkdir(parents=True, mode=0o755)
    shutil.copytree(store.addons_dir(name), code, symlinks=True, ignore=shutil.ignore_patterns(".git"))
    inputs.mkdir(mode=0o755)
    config.mkdir(mode=0o755)
    for path in (folder, code, inputs, config):
        path.chmod(0o755)  # the checks run as an unprivileged user that only reads
    known = _known_modules(name) if any(c["id"] == "module" for c in checks) else []
    if known:
        (inputs / "modules.txt").write_text("".join(f"{m}\n" for m in known))
    precommit = (code / ".pre-commit-config.yaml").is_file() and not (code / ".pre-commit-config.yaml").is_symlink()
    if precommit:
        shutil.copyfile(code / ".pre-commit-config.yaml", config / ".pre-commit-config.yaml")
    version = env.get("ODOO_VERSION", "")
    enterprise = env.get("ENTERPRISE_FOLDER") if env.get("EDITION") == "enterprise" else None
    return Run(
        run_id=run_id,
        build_id=build_id,
        name=name,
        project_id=project_id,
        stage=stages.of(env),
        series=version,
        folder=folder,
        workspace=Workspace(base=str(base), code=str(code), inputs=str(inputs), config=str(config)),
        checks=checks,
        odoo_image=env.get("ODOO_IMAGE_REF") or f"{settings.odoo_image}:{version}",
        db_image=env.get("DB_IMAGE_REF") or settings.postgres_image,
        enterprise=enterprise or None,
        static=_has_static(code),
        precommit=precommit,
        hooks=_hooks_volume(project_id),
    )


def schedule(name: str, project_id: str, branch: str, build_id: str) -> None:
    """Start the checks of build `build_id` of instance `name` (see the module's text)."""
    project = projects.get(project_id)
    if project is None or not store.exists(name) or not frameworks.of(name).supports("modules"):
        return  # the checks look at modules
    if settings.checks_replace_older:
        _replace_older(name, build_id)
    chosen = policy.plan(project, stages.of(store.read_env(name)))
    if not chosen:
        return
    run = prepare(name, project_id, build_id, chosen)
    results.start(build_id, {"project": project_id, "branch": branch, "instance": name, "stage": run.stage}, chosen)
    global _workers
    with _queue_lock:
        _waiting.append(run)
        if _workers >= int(settings.checks_parallel):
            return
        _workers += 1
    try:
        _spawn(_work)
    except BaseException:
        with _queue_lock:
            _workers -= 1
        raise


def _replace_older(name: str, build_id: str) -> None:
    """A newer build of instance `name` exists: drop the older runs that wait and stop the one that runs, and say so
    in their results (also of runs of another worker process, which look at them between two checks)."""
    with _queue_lock:
        dropped = [run for run in _waiting if run.name == name and run.build_id != build_id]
        for run in dropped:
            _waiting.remove(run)
        for run in (*dropped, *_running):
            if run.name == name and run.build_id != build_id:
                run.stop.set()
    for run in dropped:
        shutil.rmtree(run.folder, ignore_errors=True)
    results.replace_older(name, build_id)


def _work() -> None:
    """One of the CHECKS_PARALLEL threads: the waiting runs in turn, until none waits."""
    global _workers
    while True:
        with _queue_lock:
            if not _waiting or _workers > int(settings.checks_parallel):  # none left, or the setting was lowered
                _workers -= 1
                return
            run = _waiting.pop(0)
            _running.append(run)
        try:
            execute(run)
        except Replaced:
            pass
        except Exception:  # noqa: BLE001 - one run's failure never stops the next
            LOG.exception("the code checks of build %s failed", run.build_id)
        finally:
            with _queue_lock:
                _running.remove(run)
            try:
                results.finish(run.build_id)
            except Exception:  # noqa: BLE001 - as above
                LOG.exception("the code checks of build %s could not be closed", run.build_id)
            shutil.rmtree(run.folder, ignore_errors=True)


# ---------------------------------------------------------------- running them


def ensure_image() -> tuple[str, str | None]:
    """(the checks image, why it is not ready or None): pulled (CHECKS_IMAGE) or built (the default)."""
    versions = catalogue.versions(settings.checks_tool_versions)
    wanted = settings.checks_image or catalogue.image_tag(versions)
    with _image_lock:
        code, _ = _run(["docker", "image", "inspect", "--format", "{{.Id}}", wanted], 60)
        if code == 0:
            return wanted, None
        if settings.checks_image:
            code, out = _run(["docker", "pull", "--", wanted], 900)
            what = f"The checks image {wanted} could not be downloaded"
        else:
            code, out = _run(["docker", "build", "--quiet", "--tag", wanted, "-"], 1800,
                             catalogue.dockerfile(versions).encode())  # fmt: skip
            what = "The checks image could not be prepared (it needs python:3.12-slim and the pinned tools)"
    if code != 0:
        return wanted, f"{what}: {_last_line(out)}"
    return wanted, None


def _last_line(raw: bytes) -> str:
    lines = [line.strip() for line in raw.decode("utf-8", "replace").splitlines() if line.strip()]
    text, _ = scrub((lines[-1] if lines else "no message")[:300])
    return text


def _text(raw: bytes) -> tuple[str, bool]:
    limit = int(settings.checks_output_kb) * 1024
    cut = len(raw) > limit
    text, _ = scrub(raw[:limit].decode("utf-8", "replace"))
    return text, cut


def _result(status: str, summary: str, raw: bytes = b"") -> dict[str, Any]:
    output, cut = _text(raw)
    return {"status": status, "summary": summary[:300], "output": output, "cut": cut}


def _container(run: Run, args: list[str], seconds: float) -> tuple[int, bytes]:
    """Run one of the run's containers. Raises Replaced when a newer build replaced the run, its container removed."""
    if run.stop.is_set():
        raise Replaced
    code, out = _run(args, seconds, stop=run.stop)
    if code in (TIMED_OUT, STOPPED):  # the docker command was stopped; its container is still running: remove it
        _run(["docker", "rm", "--force", args[args.index("--name") + 1]], 60)
    if run.stop.is_set():
        raise Replaced
    return code, out


def execute(run: Run) -> None:
    """Every check of the run in turn. Raises Replaced as soon as a newer build replaced it."""
    image, problem = ensure_image() if any(c["id"] != "tests" for c in run.checks) else ("", None)
    for check in run.checks:
        if run.stop.is_set() or results.replaced(run.build_id):
            raise Replaced
        results.record(run.build_id, check["id"], status="running")
        started = time.monotonic()
        try:
            if problem and check["id"] != "tests":
                found = _result("unavailable", problem)
            else:
                found = run_check(run, check, image)
        except Replaced:
            raise
        except CheckRefused as error:
            found = _result("unavailable", f"The check was not started: {error}")
        except Exception as error:  # noqa: BLE001 - one check's failure never stops the others
            found = _result("unavailable", f"The check could not run: {type(error).__name__}")
        results.record(run.build_id, check["id"], seconds=round(time.monotonic() - started, 1), **found)


def _step(check_id: str, tool: str | None = None) -> str:
    base = re.sub(r"[^a-z0-9_-]+", "-", check_id.lower()).strip("-")
    return f"{base}-{tool}" if tool else base


def run_check(run: Run, check: Mapping[str, Any], image: str) -> dict[str, Any]:
    check_id = str(check["id"])
    seconds = int(check["minutes"]) * 60
    if check_id == "tests":
        return run_tests(run)
    if check_id == "frontend" and not run.static:
        return _result("not_run", "No static/ folder: nothing for the front-end checks.")
    if check_id == "repository" and not run.precommit:
        return _result("not_run", "The repository has no .pre-commit-config.yaml.")
    if check["kind"] == "custom":
        steps: list[tuple[str | None, list[str]]] = [(None, list(check["command"]))]
    else:
        steps = [(tool, argv) for tool, argv in catalogue.commands(check_id, run.series, _targets(),
                                                                   settings.checks_pylint_enable)]  # fmt: skip
    env, cache = None, None
    if check_id == "repository":
        env, cache = {"PRE_COMMIT_HOME": isolation.CACHE}, run.hooks
        steps = [("pre-commit", ["sh", "-c", REPOSITORY_SCRIPT])]
        if settings.checks_fetch_network:
            code, out = _container(run, isolation.fetch_args(run.run_id, image, run.workspace, run.hooks), seconds)
            if code:
                return _result("unavailable", f"The repository's hooks could not be downloaded: {_last_line(out)}", out)
    output = b""
    failing: list[str] = []
    timed_out = unstarted = False
    for tool, argv in steps:
        args = isolation.run_args(run.run_id, _step(check_id, tool), image, argv, run.workspace, env=env, cache=cache)
        code, out = _container(run, args, seconds)
        output += (f"$ {tool or check['name']}\n").encode() + out + b"\n"
        if code == TIMED_OUT:
            timed_out = True
        elif code in UNSTARTED:
            unstarted = True
        elif code:
            failing.append(f"{tool}: {_last_line(out)}" if tool else _last_line(out))
    if timed_out:
        return _result("timed_out", f"Stopped after {check['minutes']} minutes.", output)
    if check_id == "repository" and failing and any(word in output.decode("utf-8", "replace") for word in NO_NETWORK):
        return _result(
            "not_run",
            "The repository's hooks need downloading, and checks have no network (CHECKS_FETCH_NETWORK is off).",
            output,
        )
    if unstarted:
        return _result("unavailable", "The check's container could not start.", output)
    if failing:
        return _result("warning", "; ".join(failing), output)
    return _result("pass", "No problem found.", output)


def _targets() -> dict[str, str]:
    try:
        return catalogue.parse_targets(settings.checks_black_targets)
    except ValueError:
        return {}


# ---------------------------------------------------------------- the Odoo tests


def _addons_path(run: Run) -> str:
    code = Path(run.workspace.code)
    paths = [
        isolation.ODOO_ADDONS if folder == code else f"{isolation.ODOO_ADDONS}/{folder.relative_to(code).as_posix()}"
        for folder in module_folders(code)
    ]
    if run.enterprise:
        paths.append(instance_odoo.ENTERPRISE_ADDONS_MOUNT)
    return ",".join(paths)


def _wait_for_database(run: Run) -> None:
    name = f"sudoo-check-{run.run_id}-db"
    deadline = time.monotonic() + _wait_seconds
    while True:
        code, _ = _run(["docker", "exec", name, "pg_isready", "-q", "-h", "127.0.0.1", "-U", "odoo"], 15)
        if code == 0 or time.monotonic() >= deadline or run.stop.is_set():
            return
        time.sleep(1)


def run_tests(run: Run) -> dict[str, Any]:
    """Odoo's tests of the repository's modules on a throwaway database with demo data (see the module's text)."""
    modules = own_modules(Path(run.workspace.code))
    if not modules:
        return _result("not_run", "The repository has no Odoo module to test.")
    minutes = int(settings.checks_tests_timeout_minutes)
    odoo = [
        "--db_host", "db", "--db_port", "5432", "--db_user", "odoo", "--db_password", "odoo", "-d", DB_NAME,
        "-i", ",".join(modules), "--test-enable", "--stop-after-init", "--no-http",
        f"--addons-path={_addons_path(run)}", *demo_args(run.series, True),
    ]  # fmt: skip
    args = isolation.odoo_args(run.run_id, run.odoo_image, run.workspace, run.enterprise, odoo)
    code, out = 0, b""
    try:
        network, _ = _run(isolation.network_args(run.run_id), 60)
        started, started_out = _run(isolation.db_args(run.run_id, run.db_image), 300)
        if network or started:
            return _result("unavailable", f"The test database could not start: {_last_line(started_out)}", started_out)
        _wait_for_database(run)
        code, out = _container(run, args, minutes * 60)
    finally:
        for cleanup in isolation.cleanup_args(run.run_id):
            _run(cleanup, 120)
    if code == TIMED_OUT:
        return _result("timed_out", f"The Odoo tests took longer than {minutes} minutes and were stopped.", out)
    if code in UNSTARTED:
        return _result("unavailable", "Odoo's container could not start.", out)
    text = out.decode("utf-8", "replace")
    report = testing.parse_log(text, code)
    errors = [m for m in (_ERROR_LINE.match(line.strip()) for line in text.splitlines()) if m]
    if errors:
        first = errors[0]
        count = len(errors)
        return _result(
            "warning",
            f"Odoo logged {count} ERROR or CRITICAL line{'' if count == 1 else 's'}: {first[1]} {first[2]}: {first[3]}",
            out,
        )
    if report["status"] == "failed":
        return _result("warning", str(report["result"]), out)
    return _result("pass", str(report["result"]), out)
