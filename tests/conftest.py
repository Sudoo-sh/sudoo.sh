"""Test setup: every test session gets its own empty ODOO_ROOT and documentation folder, so nothing touches a real
server, and the panel's background work (Docker, monitor, connectors) is never started."""

from __future__ import annotations

import atexit
import contextlib
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
ROOT = Path(tempfile.mkdtemp(prefix="sudoo-test-"))

# A small watcher removes ROOT once this process and every process forked from it have ended, however they end:
# mutmut's workers import this file in forked children that leave with os._exit (no atexit) or are killed, and
# mutmut runs several sessions on the folder in one process, so it cannot go at session end. The watcher waits for
# the end of a pipe that only this process and its forks hold (os.pipe ends are not passed to started programs), and
# removes this ROOT only. SUDOO_KEEP_TEST_ROOT=1 keeps it to look at after a run.
_REMOVE_WHEN_DONE = "import shutil, sys\nsys.stdin.buffer.read()\nshutil.rmtree(sys.argv[1], ignore_errors=True)\n"


def _remove_root_when_done(root: Path) -> None:
    held, release = os.pipe()
    watcher = subprocess.Popen(  # noqa: S603 - this interpreter, a fixed script, the folder made above
        [sys.executable, "-I", "-c", _REMOVE_WHEN_DONE, str(root)],
        stdin=held,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,  # a Ctrl-C of the run does not stop it before it has removed the folder
    )
    os.close(held)
    creator = os.getpid()

    def at_exit() -> None:
        if os.getpid() != creator:  # a forked child leaving normally: the folder is still its parent's
            return
        os.close(release)
        with contextlib.suppress(subprocess.TimeoutExpired):
            watcher.wait(10)  # gone when the run ends, unless a forked child still holds the pipe

    atexit.register(at_exit)


if not os.environ.get("SUDOO_KEEP_TEST_ROOT"):
    _remove_root_when_done(ROOT)
(ROOT / "manager").mkdir()
DOCS = ROOT / "documentation"
DOCS.mkdir()
shutil.copy(REPO / "README.md", DOCS)
shutil.copytree(REPO / "docs", DOCS / "docs")

# settings are read when sudoo.config is first imported, so the environment is set before that
os.environ.update(
    ODOO_ROOT=str(ROOT),
    DOCS_DIR=str(DOCS),
    ODOO_VERSIONS="18.0,19.0,20.0",
    ENTERPRISE_SOURCE="none",
    REQUIRE_SECOND_FACTOR="none",  # test_auth.py turns it on where it is tested
    # the shared super admin has no authenticator app; test_super_admin_authenticator.py turns the rule on
    SUPER_ADMIN_REQUIRES_AUTHENTICATOR="false",
    # the whole suite makes many changes from one address within a minute; test_auth.py tests the limits itself
    RATE_LIMIT_CHANGES_PER_MINUTE="100000",
    RATE_LIMIT_READS_PER_MINUTE="100000",  # test_web.py reads every documentation page and image in one minute
    PREMIUM_AUTO_INSTALL="false",  # test_premium.py turns it on where it is tested
    # the earlier access model in the tests made before project roles; test_project_roles.py tests project roles
    PROJECT_ACCESS_MODEL="legacy",
    # the repository check before a build asks GitHub; test_preflight.py tests it with git answers given
    BUILD_PREFLIGHT="false",
    # a push starts its update at once in the other tests; test_push_merging.py tests the wait for more pushes
    PUSH_SETTLE_SECONDS="0",
)

from flask import Flask  # noqa: E402
from flask.testing import FlaskClient  # noqa: E402

from sudoo import accounts, background, plugin_manager  # noqa: E402

RESTARTS: list[float] = []
# the backend is never really stopped in tests: a plugin change only records that it would restart
plugin_manager.stop_backend = lambda: RESTARTS.append(1.0)

ORIGIN = {"Origin": "http://localhost"}


@pytest.fixture(scope="session")
def app() -> Flask:
    background.start = lambda: None  # no Docker, monitor or connectors in tests
    from sudoo.core import event_bridge
    from sudoo.web import create_app
    from sudoo.web.v1 import stream

    stream.start = lambda app: None  # the live event stream is tested on its own (test_events.py)
    # no thread that sleeps between its rounds: it would call the time.sleep that a test replaced
    event_bridge.run_as_leader = lambda: None
    background.start_every_process = event_bridge.install  # without the thread that writes the visits

    application = create_app()
    application.config.update(TESTING=True, SESSION_COOKIE_SECURE=False)
    return application


@pytest.fixture(scope="session")
def passwords() -> dict[str, str]:
    """One super admin and one developer, created once with passwords they chose (so no change is asked for)."""
    chosen = {"admin": "plum-river-lantern-42", "operator": "copper-meadow-violin-17"}
    if accounts.get("admin1") is None:  # a second session in the same process (the mutation check) finds them
        accounts.create("admin1", "super_admin", chosen["admin"], first_name="Ada", email="ada@example.com")
    if accounts.get("sync1") is None:
        accounts.create("sync1", "developer", chosen["operator"])
    # the panel's licence agreement is accepted, as after first-run setup (test_licence.py tests the step itself)
    from sudoo import licence

    if not licence.history():
        licence.record(
            user="admin1",
            account=accounts.get("admin1") or {},
            role="super_admin",
            ip="127.0.0.1",
            user_agent="pytest",
            use="company",
            on_behalf=True,
            surface="panel_setup",
        )
    return chosen


def sign_in(app: Flask, name: str, password: str) -> tuple[FlaskClient, dict[str, str]]:
    """A client signed in through the API, and the headers a change needs (Origin, CSRF token)."""
    client = app.test_client()
    answer = client.post("/api/v1/session", json={"username": name, "password": password}, headers=ORIGIN)
    assert answer.status_code == 201, answer.get_json()
    return client, {**ORIGIN, "X-CSRF-Token": answer.get_json()["data"]["csrf_token"]}


def _signed_in(app: Flask, name: str, password: str) -> Iterator[tuple[FlaskClient, dict[str, str]]]:
    yield sign_in(app, name, password)


@pytest.fixture
def admin(app: Flask, passwords: dict[str, str]) -> Iterator[tuple[FlaskClient, dict[str, str]]]:
    """A client signed in as administrator, and the headers a change needs (Origin, CSRF token)."""
    yield from _signed_in(app, "admin1", passwords["admin"])


@pytest.fixture
def operator(app: Flask, passwords: dict[str, str]) -> Iterator[tuple[FlaskClient, dict[str, str]]]:
    yield from _signed_in(app, "sync1", passwords["operator"])


@pytest.fixture(autouse=True)
def no_second_factor_left_behind() -> Iterator[None]:
    """A test that gives the shared administrator a second factor (tests/credential_helpers.py) leaves none behind."""
    yield
    admin = accounts.get("admin1")
    if admin is not None and admin.get("second_factors"):
        accounts.update("admin1", second_factors=None, totp_pending=None, recovery_codes=None)


@pytest.fixture(autouse=True)
def credential_tests_leave_no_instances(request: pytest.FixtureRequest) -> Iterator[None]:
    """The credential tests make instance folders by hand; they remove them again, so no other file finds one."""
    if not request.module.__name__.startswith(("test_credential", "test_admin_credential", "test_grant")):
        yield
        return
    import shutil

    from sudoo.instances import store

    root = store.folder("x").parent
    before = {path.name for path in root.iterdir()} if root.exists() else set()
    yield
    if root.exists():
        for path in root.iterdir():
            if path.name not in before and path.is_dir():
                shutil.rmtree(path, ignore_errors=True)


@pytest.fixture(autouse=True)
def unlimited_plan(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """The tests run without a hub, which would mean the Free plan (entitlements.py): every test but those of the
    plan itself runs as a panel whose plan allows everything, so the panel's own limits are what they test."""
    if request.module.__name__ in ("test_entitlements", "test_premium", "test_servers_hooks"):
        return
    from sudoo import entitlements

    unlimited = {
        **entitlements.FREE,
        "plan": "business",
        "max_servers": None,
        "max_production_branches": 1000,
        "teams": True,
        "features": dict.fromkeys(entitlements.FEATURES, True),
    }
    monkeypatch.setattr(
        entitlements, "current", lambda: entitlements.Current(dict(unlimited), "hub", linked=True, account_name="t")
    )


@pytest.fixture(autouse=True)
def readable_repositories(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """A creation first asks GitHub whether its repository and branch can be read (repos/access_check.unreachable):
    every test but those of that check sees one that can."""
    if request.module.__name__.rpartition(".")[2] not in ("test_preflight", "test_access_check"):
        from sudoo.repos import preflight

        monkeypatch.setattr(preflight, "unreachable", lambda address, branch: None)


@pytest.fixture(autouse=True)
def no_repository_copies(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """A new branch's modules are read from the panel's copy of the repository (projects/module_versions.py), which
    git would clone from GitHub: every test but that module's own sees a branch without modules."""
    if request.module.__name__ == "test_module_versions":
        return
    from sudoo.projects import module_versions

    monkeypatch.setattr(module_versions, "_read", lambda repository, sha: {})


@pytest.fixture(autouse=True)
def no_code_checks(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """A finished build starts its code checks (checks/runner.py), which would copy the code and call Docker in a
    thread: every test but the code checks' own sees builds without them."""
    if request.module.__name__.startswith("test_checks_"):
        return
    from sudoo.checks import runner

    monkeypatch.setattr(runner, "schedule", lambda *args: None)
