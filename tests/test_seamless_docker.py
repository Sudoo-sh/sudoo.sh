"""Seamless updates against a real Odoo 17 Community instance in Docker (instances/seamless.py), end to end: the
instance is made the way the panel makes one (hardened compose file, pinned images, its own database), served by the
panel's gateway, and updated with Get latest code (operations.update_code) while a visitor keeps loading pages.

- a code-only commit switches without one failed request, the visitor stays signed in, the candidate runs no
  scheduled actions, and the instance ends on the new commit with its own Odoo and no candidate left;
- a commit whose code does not load fails before anyone is switched: the instance keeps serving the old code;
- a commit with a new stored field falls back to the usual update, and says why, when upgrades restart;
- with upgrades rehearsed then held (instances/seamless_upgrade.py), a new stored field is rehearsed on a copy, then
  applied while the gateway holds visitors: they get a held request or the Updating page, never a 502, and the
  column exists afterwards;
- an upgrade that fails is caught by its rehearsal (nothing changes), and one that fails on the live database is
  put back from the fast snapshot: the old code runs again on the old data.

Skipped unless SUDOO_DOCKER_TESTS=1 (it needs a Docker daemon and the images odoo:17.0 and the panel's PostgreSQL).
One instance at a time (the rehearsal adds the candidate's one-off Odoo for a short time); every container gets --memory 1g --memory-swap 1500m and no restart policy, and all of
them, their networks and their volume are removed afterwards.

    SUDOO_DOCKER_TESTS=1 uv run pytest tests/test_seamless_docker.py
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from http.cookiejar import CookieJar
from pathlib import Path
from typing import Any

import pytest

from sudoo import exposure
from sudoo.config import live
from sudoo.core import jobs
from sudoo.core.jobs import JobError
from sudoo.core.state import STATE
from sudoo.engines.docker import DockerEngine
from sudoo.instances import (
    gateway,
    gateway_link,
    integrity,
    odoo,
    operations,
    resources,
    seamless,
    seamless_upgrade,
    store,
)

pytestmark = pytest.mark.skipif(
    os.environ.get("SUDOO_DOCKER_TESTS") != "1", reason="needs Docker (SUDOO_DOCKER_TESTS=1)"
)

NAME = "seamdock"
DB = "seamdock"
MODULE = "seam_mod"
PROJECT = f"odoo-{NAME}"
LIMITS = ["--memory", "1g", "--memory-swap", "1500m", "--restart", "no"]

MANIFEST = {"name": "Seam", "version": "17.0.1.0.0", "depends": ["base"], "data": ["security/ir.model.access.csv"]}
ACCESS = "id,name,model_id:id,group_id:id,perm_read,perm_write,perm_create,perm_unlink\n" \
    "access_seam_thing,seam.thing,model_seam_thing,base.group_user,1,1,1,1\n"  # fmt: skip
MODEL = """from odoo import fields, models


class SeamThing(models.Model):
    _name = "seam.thing"
    _description = "Seam thing"

    name = fields.Char()

    def greet(self):
        return "{greeting}"
"""


def _git(folder: Path, *args: str) -> str:
    command = ["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@t", *args]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()


def _commit(work: Path, message: str, files: dict[str, str]) -> str:
    for relative, text in files.items():
        path = work / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    _git(work, "add", "-A")
    _git(work, "commit", "-q", "-m", message)
    _git(work, "push", "-q", "origin", "HEAD:main")
    return _git(work, "rev-parse", "HEAD")


def _ours() -> list[str]:
    """Every container of the instance and of its candidate, and nothing else."""
    found = set()
    for project in (PROJECT, odoo.candidate_project(NAME)):
        label = f"label=com.docker.compose.project={project}"
        found |= set(
            subprocess.run(["docker", "ps", "-aq", "--filter", label], capture_output=True, text=True).stdout.split()
        )
    return sorted(found)


def _limit_ours() -> None:
    """The memory and restart limits of this test on every container it made (Compose sets its own policy)."""
    for container in _ours():
        subprocess.run(["docker", "update", *LIMITS, container], capture_output=True)


def _remove_everything() -> None:
    containers = _ours()
    if containers:
        subprocess.run(["docker", "rm", "-f", *containers], capture_output=True)
    for network in ("backend", "default"):
        subprocess.run(["docker", "network", "rm", f"{PROJECT}_{network}"], capture_output=True)
    subprocess.run(["docker", "volume", "rm", "-f", f"{PROJECT}_odoo-data", f"{PROJECT}_db-data"], capture_output=True)


class Visitor:
    """Loads pages through the gateway the whole time, signed in, and keeps every answer that was not 2xx/3xx."""

    def __init__(self, port: int) -> None:
        self.base = f"http://127.0.0.1:{port}"
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
        self.bad: list[str] = []
        self.answers = 0
        self.uids: set[Any] = set()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def rpc(self, path: str, params: dict[str, Any]) -> Any:
        body = json.dumps({"jsonrpc": "2.0", "method": "call", "params": params}).encode()
        request = urllib.request.Request(self.base + path, body, {"Content-Type": "application/json"})
        with self.opener.open(request, timeout=30) as answer:
            return json.loads(answer.read())

    def sign_in(self) -> None:
        answer = self.rpc("/web/session/authenticate", {"db": DB, "login": "admin", "password": "admin"})
        assert answer.get("result", {}).get("uid") == 2, answer

    def _visit(self, path: str) -> None:
        try:
            if path == "info":
                self.uids.add(self.rpc("/web/session/get_session_info", {}).get("result", {}).get("uid"))
            elif path == "version":  # a JSON route: POST only
                assert "server_version" in self.rpc("/web/webclient/version_info", {}).get("result", {})
            else:
                with self.opener.open(self.base + path, timeout=30) as answer:
                    answer.read()
            self.answers += 1
        except urllib.error.HTTPError as error:
            if error.code >= 400:
                self.bad.append(f"{path}: {error.code}")
        except (OSError, AssertionError, ValueError) as error:
            self.bad.append(f"{path}: {error!r}")

    def _run(self) -> None:
        while not self._stop.is_set():
            for path in ("/web/login", "info", "version"):
                self._visit(path)
            time.sleep(0.2)

    def __enter__(self) -> Visitor:
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._stop.set()
        self._thread.join(60)


@pytest.fixture(scope="module")
def instance(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    _remove_everything()
    root = tmp_path_factory.mktemp("seamdock")
    origin, work = root / "origin.git", root / "work"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    subprocess.run(["git", "clone", "-q", str(origin), str(work)], check=True, capture_output=True)
    _commit(work, "the module", {
        f"{MODULE}/__init__.py": "from . import models\n",
        f"{MODULE}/__manifest__.py": repr(MANIFEST) + "\n",
        f"{MODULE}/security/ir.model.access.csv": ACCESS,
        f"{MODULE}/models/__init__.py": "from . import seam\n",
        f"{MODULE}/models/seam.py": MODEL.format(greeting="v1"),
    })  # fmt: skip
    live.change(
        {
            "production_odoo_memory_limit": "1g",
            "production_db_memory_limit": "1g",
            "seamless_health_timeout_seconds": 150,
        }
    )
    folder = store.folder(NAME)
    (folder / "config").mkdir(parents=True)
    subprocess.run(["git", "clone", "-q", "-b", "main", str(origin), str(store.addons_dir(NAME))], check=True)
    ports = store.reserve_ports({})
    # the image's odoo user, found with this test's limits (else applying the configuration asks Docker without them)
    who = subprocess.run(["docker", "run", "--rm", *LIMITS, "--network", "none", "--cap-drop", "ALL", "--entrypoint",
                          "id", "odoo:17.0"], check=True, capture_output=True, text=True).stdout  # fmt: skip
    uid, gid = (part.split("=")[1].split("(")[0] for part in who.split()[:2])
    store.write_env(NAME, {
        "ODOO_VERSION": "17.0", "EDITION": "community", **{k: str(v) for k, v in ports.items()}, "DB_NAME": DB,
        "DB_PASSWORD": "seamdock-db-password", "GIT_BRANCH": "main", "ODOO_ADMIN_PASSWORD": "admin",
        "AUTO_UPDATE": "false", "AUTO_UPGRADE": "true", "AUTO_PAUSE": "false", "DELETE_AFTER_DAYS": "0",
        "CREATED_AT": str(int(time.time())), "INSTANCE_ID": "0" * 32, "ENTERPRISE_FOLDER": "", "STAGE": "production",
        "ODOO_USER": f"{uid}:{gid}",
    })  # fmt: skip
    store.release_ports(ports)
    odoo.write_config(NAME, DB, "seamdock-db-password", "seamdock-master")
    resources.write_conf(NAME)
    job = jobs.Job(NAME, "Create instance", "create", "admin1")
    exposure_ensure = exposure.ensure
    exposure.ensure = lambda name: None  # no public link (the test reaches the gateway on 127.0.0.1)
    try:
        operations.refresh_addons_path(job, NAME)
        integrity.apply(job, NAME)
        DockerEngine().up(job, NAME, "db", timeout=300)
        _limit_ours()
        job.run(odoo.run_cmd(NAME, "-d", DB, "-i", f"base,{MODULE}", "--stop-after-init", "--no-http"), timeout=1800)
        operations._start_odoo(job, NAME, strict=True)
        _limit_ours()
        gateway_link.prepare_dir()  # as the panel's start does: routes.json and the sockets live there
        if not gateway.loop().is_running():
            threading.Thread(target=gateway._run_loop, daemon=True, name="gateway").start()
            time.sleep(0.5)
        gateway.run(gateway._listen(NAME, "127.0.0.1", ports["GATEWAY_PORT"]))
        yield {"work": work, "gateway_port": ports["GATEWAY_PORT"]}
    finally:
        exposure.ensure = exposure_ensure
        gateway.run(gateway._unlisten(NAME))
        _remove_everything()
        shutil.rmtree(folder, ignore_errors=True)
        STATE.remove(NAME)
        integrity.forget(NAME)
        live.change(dict.fromkeys(live.overrides()))


@pytest.fixture
def watched(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The limits on the candidate and the recreated Odoo as soon as they exist, and the candidate's odoo.conf."""
    seen: dict[str, Any] = {}
    start, finish, check = DockerEngine.start_candidate, operations._start_odoo, seamless.check_candidate

    def start_candidate(self: DockerEngine, job: jobs.Job, name: str, ports: Any, environment: Any = None) -> None:
        start(self, job, name, ports, environment)
        _limit_ours()

    def start_odoo(job: jobs.Job, name: str, restart: bool = False, strict: bool = False) -> None:
        finish(job, name, restart, strict)
        _limit_ours()

    def check_candidate(job: jobs.Job, name: str, *args: Any) -> Any:
        seen["conf"] = seamless.next_config(name).joinpath("odoo.conf").read_text()
        seen["containers"] = _ours()
        try:
            return check(job, name, *args)
        except Exception:
            print(_diagnose(), flush=True)  # what the candidate did, in the test's output
            raise

    monkeypatch.setattr(DockerEngine, "start_candidate", start_candidate)
    monkeypatch.setattr(operations, "_start_odoo", start_odoo)
    monkeypatch.setattr(seamless, "check_candidate", check_candidate)
    monkeypatch.setattr(exposure, "ensure", lambda name: None)
    return seen


def _diagnose() -> str:
    """The candidate's state, ports and log, for a failed check."""
    name = f"{odoo.candidate_project(NAME)}-odoo-1"
    out = []
    for command in (["docker", "ps", "-a", "--filter", f"name={NAME}"],
                    ["docker", "inspect", "-f", "{{json .State}} {{json .HostConfig.PortBindings}}", name],
                    ["docker", "logs", "--tail", "60", name]):  # fmt: skip
        found = subprocess.run(command, capture_output=True, text=True)
        out.append(f"$ {' '.join(command)}\n{found.stdout}{found.stderr}")
    return "\n".join(out)


def _greeting() -> str:
    script = "print('GREETING=' + env['seam.thing'].greet())\n"
    command = ["docker", "exec", "-i", f"{PROJECT}-odoo-1", "odoo", "shell", "-c", "/etc/odoo/odoo.conf", "-d", DB,
               "--no-http", "--log-level=warn"]  # fmt: skip
    found = subprocess.run(command, input=script, capture_output=True, text=True, timeout=300).stdout
    return next((line.split("=", 1)[1] for line in found.splitlines() if line.startswith("GREETING=")), "")


def test_a_code_only_commit_switches_with_no_failed_request(instance: dict[str, Any], watched: dict[str, Any]) -> None:
    target = _commit(instance["work"], "a new greeting", {f"{MODULE}/models/seam.py": MODEL.format(greeting="v2")})
    job = jobs.Job(NAME, "Get latest code", "update", "admin1")
    visitor = Visitor(instance["gateway_port"])
    visitor.sign_in()
    with visitor:
        time.sleep(2)
        operations.update_code(job, NAME)
        time.sleep(2)
    record = job.details["switch"]
    assert record["mode"] == "seamless" and record["downtime_seconds"] == 0.0, record
    assert [p["status"] for p in record["phases"]] == ["done"] * 5
    assert not visitor.bad, visitor.bad[:10]
    assert visitor.answers > 20 and visitor.uids == {2}  # still signed in, on both versions
    assert "max_cron_threads = 0" in watched["conf"]  # one cron runner: the instance's own Odoo
    assert len(watched["containers"]) == 3 and _git(store.addons_dir(NAME), "rev-parse", "HEAD") == target
    running = subprocess.run(["docker", "ps", "--format", "{{.Names}}", "--filter", f"label=com.docker.compose.project={odoo.candidate_project(NAME)}"], capture_output=True, text=True).stdout  # fmt: skip
    assert not running.strip() and STATE.get(NAME).get("deploy") is None
    assert _greeting() == "v2"
    assert seamless.previous(NAME) is not None


def test_a_commit_that_does_not_load_fails_before_the_switch(instance: dict[str, Any], watched: dict[str, Any]) -> None:
    before = _git(store.addons_dir(NAME), "rev-parse", "HEAD")
    _commit(instance["work"], "a broken import", {
        f"{MODULE}/__init__.py": "from . import models, broken\n",
        f"{MODULE}/broken.py": "import a_module_nobody_has  # noqa\n",
    })  # fmt: skip
    live.change({"seamless_health_timeout_seconds": 120})
    job = jobs.Job(NAME, "Get latest code", "update", "admin1")
    visitor = Visitor(instance["gateway_port"])
    visitor.sign_in()
    with visitor, pytest.raises(JobError, match="visitors stayed on"):
        operations.update_code(job, NAME)
    assert not visitor.bad, visitor.bad[:10]
    assert job.details["switch"]["mode"] == "seamless"
    assert "failed" in [p["status"] for p in job.details["switch"]["phases"]]
    assert _git(store.addons_dir(NAME), "rev-parse", "HEAD") == before
    assert STATE.get(NAME)["update_failed"]["rolled_back"] is True and STATE.get(NAME).get("deploy") is None
    assert not [c for c in _ours() if "_next" in subprocess.run(["docker", "inspect", "-f", "{{.Name}}", c], capture_output=True, text=True).stdout]  # fmt: skip
    assert _greeting() == "v2"


def test_a_new_stored_field_falls_back_to_the_usual_update(instance: dict[str, Any], watched: dict[str, Any]) -> None:
    _commit(instance["work"], "a new field", {
        f"{MODULE}/__init__.py": "from . import models\n",
        f"{MODULE}/models/seam.py": MODEL.format(greeting="v3").replace("name = fields.Char()", "name = fields.Char()\n    colour = fields.Char()"),
    })  # fmt: skip
    live.change({"seamless_upgrade_mode_production": "restart"})
    job = jobs.Job(NAME, "Get latest code", "update", "admin1")
    assert seamless.attempt(job, NAME) is False
    live.change({"seamless_upgrade_mode_production": None})
    record = job.details["switch"]
    assert record["mode"] == "restart" and "module upgrade" in record["fallback_reason"], record
    assert STATE.get(NAME).get("deploy") is None
    assert "conf" not in watched  # the candidate never started


def _columns() -> set[str]:
    command = ["docker", "exec", f"{PROJECT}-db-1", "psql", "-U", "odoo", "-d", DB, "-Atc",
               "SELECT column_name FROM information_schema.columns WHERE table_name = 'seam_thing'"]  # fmt: skip
    return set(subprocess.run(command, capture_output=True, text=True, check=True).stdout.split())


def _databases() -> set[str]:
    command = ["docker", "exec", f"{PROJECT}-db-1", "psql", "-U", "odoo", "-d", "postgres", "-Atc",
               "SELECT datname FROM pg_database"]  # fmt: skip
    return set(subprocess.run(command, capture_output=True, text=True, check=True).stdout.split())


def _only_held(visitor: Visitor) -> list[str]:
    """What the visitor got that was neither a page nor the Updating page (503): must be nothing, never a 502."""
    return [entry for entry in visitor.bad if not entry.endswith(": 503")]


def test_a_new_stored_field_is_rehearsed_then_applied_with_a_hold(
    instance: dict[str, Any], watched: dict[str, Any]
) -> None:
    live.change({"seamless_long_upgrade_action_production": "proceed", "seamless_hold_seconds": 20})
    # the previous test left the field's commit in the clone's remote: update to it now
    target = _commit(instance["work"], "a stored field and a greeting", {
        f"{MODULE}/models/seam.py": MODEL.format(greeting="v4").replace("name = fields.Char()", "name = fields.Char()\n    colour = fields.Char()"),
    })  # fmt: skip
    assert "colour" not in _columns()
    job = jobs.Job(NAME, "Get latest code", "update", "admin1")
    visitor = Visitor(instance["gateway_port"])
    visitor.sign_in()
    with visitor:
        time.sleep(2)
        operations.update_code(job, NAME)
        time.sleep(3)
    record = job.details["switch"]
    assert record["mode"] == "rehearse_then_hold", record
    statuses = {p["id"]: p["status"] for p in record["phases"]}
    assert statuses["rehearsing"] == "done" and statuses["approval"] == "skipped", statuses
    assert statuses["holding"] == "done" and statuses["upgrading"] == "done" and statuses["done"] == "done"
    assert record["estimate_seconds"] is not None and record["downtime_seconds"] is not None
    assert not [entry for entry in visitor.bad if "502" in entry], visitor.bad[:10]
    assert not _only_held(visitor), visitor.bad[:10]
    assert visitor.answers > 20 and visitor.uids <= {2, None}
    assert "colour" in _columns()
    assert _git(store.addons_dir(NAME), "rev-parse", "HEAD") == target and _greeting() == "v4"
    assert STATE.get(NAME).get("deploy") is None and STATE.get(NAME).get("pending_upgrade") is None
    assert not {seamless_upgrade.rehearsal_name(DB), seamless_upgrade.snapshot_name(DB)} & _databases()
    live.change({"seamless_long_upgrade_action_production": None, "seamless_hold_seconds": None})


def test_a_failing_upgrade_changes_nothing_or_is_put_back(
    instance: dict[str, Any], watched: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    live.change({"seamless_long_upgrade_action_production": "proceed"})
    before = _git(store.addons_dir(NAME), "rev-parse", "HEAD")
    broken = dict(MANIFEST, data=[*MANIFEST["data"], "data/broken.xml"])
    _commit(instance["work"], "a field and a broken data file", {
        f"{MODULE}/__manifest__.py": repr(broken) + "\n",
        f"{MODULE}/data/broken.xml": '<odoo><record id="x" model="seam.nothing"><field name="name">x</field></record></odoo>\n',
        f"{MODULE}/models/seam.py": MODEL.format(greeting="v5").replace("name = fields.Char()", "name = fields.Char()\n    shade = fields.Char()"),
    })  # fmt: skip
    # 1. the rehearsal catches it: nothing changes, visitors never notice
    job = jobs.Job(NAME, "Get latest code", "update", "admin1")
    visitor = Visitor(instance["gateway_port"])
    visitor.sign_in()
    with visitor, pytest.raises(JobError, match="nothing was changed"):
        operations.update_code(job, NAME)
    assert not visitor.bad, visitor.bad[:10]
    assert job.failure_log(), "the failed rehearsal keeps its log lines"
    assert _git(store.addons_dir(NAME), "rev-parse", "HEAD") == before and "shade" not in _columns()
    assert seamless_upgrade.rehearsal_name(DB) not in _databases()
    # 2. a rehearsal that passed (as if the live data differed): the live upgrade fails and is put back
    monkeypatch.setattr(seamless_upgrade, "rehearse", lambda job, name, modules: 1.0)
    STATE.update(NAME, update_failed=None)
    job = jobs.Job(NAME, "Get latest code", "update", "admin1")
    visitor = Visitor(instance["gateway_port"])
    visitor.sign_in()
    with visitor, pytest.raises(JobError, match="put back"):
        operations.update_code(job, NAME)
        time.sleep(1)
    assert not [entry for entry in visitor.bad if "502" in entry], visitor.bad[:10]
    assert _git(store.addons_dir(NAME), "rev-parse", "HEAD") == before
    assert "shade" not in _columns() and "colour" in _columns()
    assert STATE.get(NAME)["update_failed"]["rolled_back"] is True and STATE.get(NAME).get("deploy") is None
    assert seamless_upgrade.snapshot_name(DB) not in _databases()
    assert _greeting() == "v4"
    live.change({"seamless_long_upgrade_action_production": None})
