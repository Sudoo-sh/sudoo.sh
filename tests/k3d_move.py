"""One instance with data moved from Docker to Kubernetes and back (operations.change_engine), for real.

Not a test file: it makes its own panel folder and settings, and .github/workflows/kubernetes.yml runs it.

    export ODOO_ROOT=<empty folder> KUBERNETES_KUBECONFIG=<the panel's kubeconfig.json>
    uv run python tests/k3d_move.py move       # needs Docker, and a cluster whose node is this machine
    uv run python tests/k3d_move.py put-back   # a move that fails on the way: needs Docker only

The panel reaches Odoo on its Service's cluster address, which only a node of the cluster can do (as on a server): with
k3d, `k3d cluster create --network host`. Each move must bring every row, sequence and stored file unchanged, and visitors
must find them through the panel's gateway at the same address with the same password. While it is on Kubernetes, updates
that fail, a restore and a rollback run with someone writing all the time: every record Odoo confirmed must be in the
instance afterwards, or in the backup that says so. Its code then gets Python libraries, which must follow the code. The instance, its containers and its namespace are removed at the end.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import http.cookiejar
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

NAME, VERSION = "k3dmove", os.environ.get("ODOO_VERSIONS", "18.0")
MODULE = "k3dmove_code"
MODULE_FILE = f"{MODULE}/static/marker.txt"
CONTENT = hashlib.sha256(b"k3dmove").digest() * 10_000  # 320 kB, so Odoo keeps it in its file storage

os.environ.update(  # read when sudoo is imported: nothing public, no connector, nobody reached
    ODOO_VERSIONS=VERSION, ENTERPRISE_SOURCE="none", EXPOSURE="proxy", PROXY_LISTEN="127.0.0.1", PUBLIC_HOST="127.0.0.1",
    PUBLIC_SCHEME="http", GATEWAY_MODE="embedded", ODOO_ADMIN_PASSWORD="admin", ODOO_ADMIN_PASSWORD_PER_INSTANCE="false",
    HUB_URL="http://localhost:9", PREMIUM_AUTO_INSTALL="false", REQUIRE_SECOND_FACTOR="none", BUILD_PREFLIGHT="false",
    KUBERNETES_ENGINE_BETA="true",
)  # fmt: skip
Path(os.environ["ODOO_ROOT"], "manager").mkdir(parents=True, exist_ok=True)

from sudoo import background, engines  # noqa: E402
from sudoo.config import live, settings  # noqa: E402
from sudoo.core import jobs  # noqa: E402
from sudoo.core.state import STATE  # noqa: E402
from sudoo.engines.kubernetes import engine, manifests  # noqa: E402
from sudoo.instances import backups, gateway, odoo, operations, planning, store  # noqa: E402


def job(title: str, function: Callable[..., Any], *args: Any) -> jobs.Job:
    work = jobs.Job(NAME, title, "test", "test")
    print(f"- {title}", flush=True)
    begun = time.monotonic()
    try:
        function(work, *args)
    except BaseException:
        print("".join(list(work.log)[-150:]), flush=True)
        raise
    print(f"  {time.monotonic() - begun:.0f} s: {json.dumps([step['title'] for step in work.steps])}", flush=True)
    return work


# ---------------------------------------------------------------- what the instance holds


def psql(sql: str) -> list[list[str]]:
    command = engines.of(NAME).exec_cmd(NAME, "db", "psql", "-qAtX", "-F", "\t", "-v", "ON_ERROR_STOP=1", "-U", "odoo",
                                        "-d", odoo.databases(NAME)[0], stdin=True)  # fmt: skip
    found = subprocess.run(command, input=sql, capture_output=True, text=True, timeout=300)
    assert found.returncode == 0, found.stderr[-800:]
    return [line.split("\t") for line in found.stdout.splitlines()]


def held() -> dict[str, str]:
    """A checksum of every table's rows and of every stored file, and where every sequence is."""
    tables = [row[0] for row in psql("SELECT tablename FROM pg_tables WHERE schemaname = 'public';")]
    assert len(tables) > 50, tables
    rows = " UNION ALL ".join(
        f"SELECT '{table}', count(*) || ':' || coalesce(md5(string_agg(t::text, '|' ORDER BY t::text COLLATE \"C\")), '')"
        f' FROM "{table}" t'
        for table in tables
    )
    found = {f"table {table}": value for table, value in psql(rows + ";")}
    found |= {f"sequence {name}": value for name, value in
              psql("SELECT sequencename, coalesce(last_value::text, '') FROM pg_sequences;")}  # fmt: skip
    folder = f"/var/lib/odoo/filestore/{odoo.databases(NAME)[0]}"
    script = 'cd "$1" && find . -type f -exec sha256sum {} +'  # in a container of its own: Odoo's may not exist yet
    listed = subprocess.run(odoo.filestore_cmd(NAME, script, folder), capture_output=True, text=True,
                            timeout=300)  # fmt: skip
    assert listed.returncode == 0, listed.stderr[-800:]
    found |= {f"file {line[66:]}": line[:64] for line in listed.stdout.splitlines()}
    assert sum(key.startswith("file ") for key in found) > 5, "no stored files"
    return found


@contextlib.contextmanager
def watched() -> Iterator[list[dict[str, str]]]:
    """What the instance holds at the backup, when nothing may write any more, and after each restore, before Odoo
    starts and writes again."""
    seen: list[dict[str, str]] = []
    create, finish = backups.create, operations._finish_restore

    def backup(work: jobs.Job, name: str, *args: Any, **options: Any) -> Any:
        assert not odoo.responds(
            store.read_env(name)["ODOO_PORT"], **odoo.host_option(store.read_env(name))
        ), "Odoo still runs while the backup is taken: what it writes from now on would be lost"
        saved = create(work, name, *args, **options)
        seen.append(held())
        return saved

    def restored(work: jobs.Job, name: str, **options: Any) -> None:
        seen.append(held())
        finish(work, name, **options)

    backups.create, operations._finish_restore = backup, restored  # type: ignore[assignment]
    try:
        yield seen
    finally:
        backups.create, operations._finish_restore = create, finish


def same(before: dict[str, str], after: dict[str, str]) -> None:
    changed = {key: (before.get(key), after.get(key)) for key in before.keys() | after.keys()
               if before.get(key) != after.get(key)}  # fmt: skip
    assert not changed, f"changed by the move: {json.dumps(changed, indent=2)[:3000]}"
    print(f"  the same {len(after)} tables, sequences and files", flush=True)


# ---------------------------------------------------------------- a visitor


class Visitor:
    """Someone signed in through the panel's gateway."""

    def __init__(self) -> None:
        self.base = f"http://127.0.0.1:{store.read_env(NAME)['GATEWAY_PORT']}"
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        signed = self.rpc("/web/session/authenticate",
                          {"db": odoo.databases(NAME)[0], "login": "admin", "password": "admin"})  # fmt: skip
        assert signed.get("uid") == 2, signed

    def rpc(self, path: str, params: dict[str, Any]) -> Any:
        body = json.dumps({"jsonrpc": "2.0", "method": "call", "params": params}).encode()
        answer = json.loads(self.get(path, body))
        assert "result" in answer, answer
        return answer["result"]

    def get(self, path: str, body: bytes | None = None) -> bytes:
        request = urllib.request.Request(self.base + path, body, {"Content-Type": "application/json"} if body else {})
        with self.opener.open(request, timeout=60) as answer:
            found: bytes = answer.read()
            return found

    def call(self, model: str, method: str, *args: Any, **options: Any) -> Any:
        return self.rpc("/web/dataset/call_kw", {"model": model, "method": method, "args": args, "kwargs": options})

    def add(self, name: str) -> None:
        partner = self.call("res.partner", "create", {"name": name})
        self.call("ir.attachment", "create", {"name": name, "res_model": "res.partner", "res_id": partner,
                                              "datas": base64.b64encode(CONTENT + name.encode()).decode()})  # fmt: skip

    def finds(self, *names: str) -> None:
        for name in names:
            assert self.call("res.partner", "search_count", [["name", "=", name]]) == 1, name
            [attachment] = self.call("ir.attachment", "search", [["name", "=", name]])
            assert self.get(f"/web/content/{attachment}") == CONTENT + name.encode(), name
        assert self.get(f"/{MODULE_FILE}") == b"the instance's own code\n"
        address = self.call("ir.config_parameter", "get_param", "web.base.url")
        assert address == self.base, address
        print(f"  a visitor finds {', '.join(names)}, the files and the code", flush=True)


# ---------------------------------------------------------------- the instance


def docker_objects() -> list[str]:
    label = f"label=com.docker.compose.project=odoo-{NAME}"
    return [
        line
        for kind in (["ps", "-aq"], ["network", "ls", "-q"], ["volume", "ls", "-q"])
        for line in subprocess.run(["docker", *kind, "--filter", label], capture_output=True, text=True,
                                   check=True).stdout.split()
    ]  # fmt: skip


def runs_on(kind: str) -> None:
    folder = store.folder(NAME)
    assert engines.kind_of(store.read_env(NAME)) == kind
    assert (folder / "docker-compose.yml").exists() == (kind == engines.DOCKER) == bool(docker_objects())
    assert (folder / "kubernetes.json").exists() == (kind == engines.KUBERNETES)
    assert not STATE.get(NAME).get("switched_off")
    if kind == engines.DOCKER:  # in the new volume, before Odoo started: Python looks for it only then
        site = "import os, site; assert os.path.isdir(site.getusersitepackages())"
        subprocess.run(engines.of(NAME).exec_cmd(NAME, "odoo", "python3", "-c", site), check=True, timeout=60)


def create() -> None:
    switches = {"auto_update": False, "auto_upgrade": False, "auto_pause": False, "delete_after_days": 0}
    job("Create the instance on Docker", operations.create, planning.build(
        repo="", branch="", version=VERSION, edition="community", stage="production", user="test", switches=switches,
        custom_name=NAME, starter_data=None,
    ))  # fmt: skip
    marker = store.addons_dir(NAME) / MODULE_FILE
    marker.parent.mkdir(parents=True)
    marker.write_text("the instance's own code\n")
    (marker.parents[1] / "__init__.py").touch()
    (marker.parents[1] / "__manifest__.py").write_text("{'name': 'Moved code', 'depends': ['base']}\n")
    job("Restart with a module in its code", operations.restart, NAME)
    runs_on(engines.DOCKER)
    Visitor().add("Made on Docker")
    Visitor().finds("Made on Docker")


def move() -> None:
    client, namespace = engine.api(), manifests.namespace_of(NAME)
    create()
    with watched() as seen:
        job("Move it to Kubernetes", operations.change_engine, NAME, engines.KUBERNETES)
        same(*seen)
        runs_on(engines.KUBERNETES)
        Visitor().finds("Made on Docker")
        Visitor().add("Made on Kubernetes")
        code = Code()
        nothing_lost(code)
        libraries(code)
        Visitor().finds("Made on Docker", "Made on Kubernetes")
        seen.clear()
        job("Move it back to Docker", operations.change_engine, NAME, engines.DOCKER)
        same(*seen)
    runs_on(engines.DOCKER)
    assert client.get("Namespace", namespace) is None
    Visitor().finds("Made on Docker", "Made on Kubernetes")
    undone()


# ---------------------------------------------------------------- failed updates, a restore and a rollback


class Busy:
    """Someone who creates contacts without a pause: `confirmed` are the names Odoo answered for."""

    def __init__(self, tag: str) -> None:
        self.tag, self.confirmed, self.stopped = tag, set[str](), False
        self.thread = threading.Thread(target=self.write, daemon=True)

    def write(self) -> None:
        visitor, number = None, 0
        while not self.stopped:
            number += 1
            try:
                visitor = visitor or Visitor()
                visitor.call("res.partner", "create", {"name": f"{self.tag}-{number}-"})
                self.confirmed.add(f"{self.tag}-{number}-")
            except Exception:  # noqa: BLE001 - Odoo is away: not confirmed, and signed in again when it is back
                visitor = None
                time.sleep(0.2)

    def wait_for_more(self) -> None:
        more, until = len(self.confirmed) + 10, time.monotonic() + 120
        while len(self.confirmed) < more:
            assert time.monotonic() < until, f"{self.tag}: Odoo confirms nothing any more"
            time.sleep(0.2)

    def __enter__(self) -> Busy:
        self.thread.start()
        self.wait_for_more()
        return self

    def __exit__(self, failed: object, *_: object) -> None:
        try:
            if failed is None:
                self.wait_for_more()  # Odoo serves again
        finally:
            self.stopped = True
            self.thread.join(90)


def written(tag: str) -> set[str]:
    return {row[0] for row in psql(f"SELECT name FROM res_partner WHERE name LIKE '{tag}-%-';")}


def saved_in(tag: str, kind: str) -> tuple[str, set[str]]:
    """The newest backup of that kind, and which of the names are in it."""
    file: str = backups.own_backups(NAME, (kind,))[0]["file"]
    with zipfile.ZipFile(settings.backups_dir / file) as archive:
        return file, set(re.findall(rf"\b{tag}-\d+-", archive.read("dump.sql").decode()))


def git(folder: Path, *args: str) -> str:
    identity = ("-c", "user.name=Test", "-c", "user.email=test@example.com")
    return subprocess.run(["git", "-C", str(folder), *identity, *args], check=True, capture_output=True,
                          text=True).stdout.strip()  # fmt: skip


class Code:
    """The instance's code in a repository of its own, with its module installed."""

    def __init__(self) -> None:
        self.addons, self.work, self.number = store.addons_dir(NAME), settings.odoo_root / "work", 0
        origin = settings.odoo_root / "origin.git"
        git(self.addons, "init", "-q", "-b", "main")
        git(self.addons, "add", "-A")
        git(self.addons, "commit", "-q", "-m", "The code")
        subprocess.run(["git", "clone", "-q", "--bare", str(self.addons), str(origin)], check=True)
        git(self.addons, "remote", "add", "origin", str(origin))
        git(self.addons, "fetch", "-q", "origin")
        git(self.addons, "branch", "-q", "--set-upstream-to=origin/main")
        subprocess.run(["git", "clone", "-q", str(origin), str(self.work)], check=True)
        store.update_env(NAME, GIT_BRANCH="main", AUTO_UPGRADE="true")
        visitor = Visitor()
        visitor.call("ir.module.module", "update_list")
        found = visitor.call("ir.module.module", "search", [["name", "=", MODULE]])
        visitor.call("ir.module.module", "button_immediate_install", found)
        assert MODULE in backups.installed_modules(NAME, odoo.databases(NAME)[0])

    def push(self, works: bool = True, library: str = "") -> None:
        self.number += 1
        if library:
            (self.work / "requirements.txt").write_text(f"{library}\n")
        manifest = {"name": "Moved code", "depends": ["base"], "version": f"{VERSION}.{self.number}.0.0",
                    "data": ["data.xml"]}  # fmt: skip
        record = '<record id="x" model="no.such.model"><field name="name">x</field></record>'
        (self.work / MODULE / "__manifest__.py").write_text(f"{manifest}\n")
        (self.work / MODULE / "data.xml").write_text(f"<odoo>{'' if works else record}</odoo>\n")
        git(self.work, "add", "-A")
        git(self.work, "commit", "-q", "-m", f"Version {self.number}")
        git(self.work, "push", "-q", "origin", "main")

    def runs(self) -> tuple[str, str]:
        """The commit in the instance's folder, and the version of its module in the database."""
        [[version]] = psql(f"SELECT latest_version FROM ir_module_module WHERE name = '{MODULE}';")
        return git(self.addons, "rev-parse", "HEAD"), version


def update_fails(title: str, at: str) -> str:
    try:
        job(title, operations.update_code, NAME)
    except jobs.JobError as error:
        assert f"failed at {at}" in str(error) and "the instance was put back" in str(error), error
        return str(error)
    raise AssertionError("the update did not fail")


def nothing_lost(code: Code) -> None:
    """On Kubernetes, as on Docker: what Odoo confirmed is never lost without a word. watched() checks at every backup
    that Odoo is stopped."""
    before = code.runs()

    code.push(works=False)
    with Busy("upgrade") as busy:
        update_fails("Update, the upgrade fails", "upgrading modules")
    assert busy.confirmed <= written("upgrade") and code.runs() == before
    print(f"  {len(busy.confirmed)} records confirmed, none lost", flush=True)

    code.push()
    create = backups.create

    def full(*_: Any, **__: Any) -> Any:
        raise jobs.JobError("no space left")

    backups.create = full
    try:
        with Busy("backup") as busy:
            update_fails("Update, the backup fails after Odoo stopped", "backing up the database")
    finally:
        backups.create = create
    assert busy.confirmed <= written("backup") and code.runs() == before
    print(f"  {len(busy.confirmed)} records confirmed, none lost", flush=True)

    answers, silent = odoo.wait_until_ready, [True]

    def wait(*args: Any, **options: Any) -> bool:
        answered = answers(*args, **options)
        if silent and silent.pop():
            busy.wait_for_more()  # Odoo runs on the new version and takes records, but the panel gets no answer
            return False
        return answered

    odoo.wait_until_ready = wait
    try:
        with Busy("silent") as busy:
            message = update_fails("Update, Odoo runs but does not answer", "starting Odoo")
    finally:
        odoo.wait_until_ready = answers
    file, kept = saved_in("silent", "manual")
    assert f"are in the backup {file}, kept until " in message and backups.undone(file), message
    here = written("silent")
    assert busy.confirmed <= here | kept and busy.confirmed - here and code.runs() == before
    assert (backups.latest(NAME) or {}).get("file") != file
    print(f"  {len(busy.confirmed)} records confirmed, {len(busy.confirmed - here)} of them only in {file}", flush=True)

    assert used() == ""
    code.push(library="inflection==0.5.0")  # libraries() goes on from here
    job("Update that works, with a library (0.5.0)", operations.update_code, NAME)
    assert code.runs() == (git(code.work, "rev-parse", "HEAD"), f"{VERSION}.{code.number}.0.0") and used() == "0.5.0"

    saved = backups.own_backups(NAME, ("before-update",))[0]["file"]
    with Busy("restore") as busy:
        job("Restore", operations.restore, NAME, saved)
    _, kept = saved_in("restore", "before-restore")
    here = written("restore")
    assert busy.confirmed <= here | kept and kept and not kept & here
    with Busy("rollback") as later:
        job("Roll back", operations.rollback, NAME)
    assert kept <= written("restore")
    _, kept_later = saved_in("rollback", "before-rollback")
    assert later.confirmed <= written("rollback") | kept_later and kept_later
    print(f"  {len(kept)} records written before the restore came back with the rollback", flush=True)


def used() -> str:
    """The version of the library the running Odoo has, "" without it."""
    found = subprocess.run(
        engines.of(NAME).exec_cmd(NAME, "odoo", "python3", "-c", "import importlib.metadata as m; print(m.version('inflection'))"),
        capture_output=True, text=True, timeout=60)  # fmt: skip
    return found.stdout.strip()


def libraries(code: Code) -> None:
    """requirements.txt on Kubernetes: installed, updated, and put back with downloads closed. The code keeps one, so the
    next moves must bring it along."""

    code.push(library="inflection==0.5.1")  # 0.5.0 came in nothing_lost(), and is kept
    job("Update that needs a library (0.5.1)", operations.update_code, NAME)
    assert used() == "0.5.1", used()

    before = code.runs()
    live.change({"kubernetes_requirements_internet": False})
    try:
        code.push(works=False, library="inflection==0.5.0")  # kept from the update before
        update_fails("Update to kept libraries, the upgrade fails, downloads closed", "upgrading modules")
        assert used() == "0.5.1" and code.runs() == before
        code.push(library="inflection==0.4.0")
        update_fails("Update, the library cannot be downloaded", "installing the Python requirements")
        assert used() == "0.5.1" and code.runs() == before
    finally:
        live.change({"kubernetes_requirements_internet": None})

    reach = """import socket, sys
for target in sys.argv[1:]:
    host, port = target.rsplit(":", 1)
    try:
        socket.create_connection((host, int(port)), 5).close()
        print("yes")
    except OSError:
        print("no")"""
    targets = ("pypi.org:443", "db:5432", f"{store.read_env(NAME)['ODOO_HOST']}:{store.read_env(NAME)['ODOO_PORT']}")
    script = ('sleep 5; exec python3 -c "$0" "$@"', reach, *targets)  # the rules of a new pod take a moment
    live.change({"kubernetes_requirements_ports": "443,5432,8069"})  # so that only the addresses decide
    try:
        for command, expected in ((engines.of(NAME).pip_cmd, ["yes", "no", "no"]),
                                  (engines.of(NAME).script_cmd, ["no", "yes", "no"])):  # fmt: skip
            found = subprocess.run(
                command(NAME, "odoo", *script), input="", capture_output=True, text=True, timeout=300
            )
            assert found.stdout.split() == expected, (command, found.stdout, found.stderr[-800:])
    finally:
        live.change({"kubernetes_requirements_ports": None})
    print("  pip reaches the package index, not the database or Odoo", flush=True)


def undone() -> None:
    """ENGINE_MOVE_NO_ANSWER=undo: Odoo lets a visitor write on Kubernetes, but the panel gets no answer in time."""
    late, answers = "Made while the panel waited", odoo.wait_until_ready

    def wait(*args: Any, **options: Any) -> bool:
        assert answers(*args, **options)
        if engines.kind_of(store.read_env(NAME)) == engines.DOCKER:
            return True
        Visitor().add(late)
        return False

    live.change({"engine_move_no_answer": "undo"})
    odoo.wait_until_ready = wait
    with watched() as seen:
        fails("Move it to Kubernetes, where it does not answer")
    odoo.wait_until_ready = answers
    before, arrived, _, back = seen
    same(before, arrived)
    same(before, back)
    runs_on(engines.DOCKER)
    visitor = Visitor()
    visitor.finds("Made on Docker", "Made on Kubernetes")
    assert visitor.call("res.partner", "search_count", [["name", "=", late]]) == 0
    kept = []
    for backup in settings.backups_dir.glob(f"{NAME}__*.zip"):
        with zipfile.ZipFile(backup) as archive:
            if json.loads(archive.read("manifest.json")).get("comment", "").startswith("On kubernetes"):
                kept.append(late.encode() in archive.read("dump.sql"))
    assert kept == [True], kept
    print("  what the visitor wrote there is in a backup of its own", flush=True)


def fails(title: str) -> None:
    """The move to Kubernetes fails, and the instance runs on Docker again."""
    try:
        job(title, operations.change_engine, NAME, engines.KUBERNETES)
    except jobs.JobError as error:
        assert "runs on docker again" in str(error), error
    else:
        raise AssertionError("the move did not fail")


def put_back() -> None:
    """The cluster takes the instance and fails to start it: it runs on Docker again with all its data."""

    class Broken(engine.KubernetesEngine):
        def check_access(self) -> None: ...

        def apply(self, job: jobs.Job, name: str, pull: bool = False) -> None:
            raise jobs.JobError("this cluster takes no instance")

        def stop(
            self, job: jobs.Job, name: str, *services: str, timeout: float = 300, checked: bool = True
        ) -> None: ...

        def remove(self, job: jobs.Job, name: str, timeout: float = 600, checked: bool = True) -> None: ...

    create()
    named = engines.named
    engines.named = lambda kind: Broken() if kind == engines.KUBERNETES else named(kind)  # type: ignore[assignment]
    with watched() as seen:
        try:
            fails("Move it to a cluster that fails")
        finally:
            engines.named = named
        same(*seen)
    runs_on(engines.DOCKER)
    Visitor().finds("Made on Docker")


def clean() -> None:
    label = f"label=com.docker.compose.project=odoo-{NAME}"
    for listing, removing in (("ps -aq", "rm -f"), ("network ls -q", "network rm"), ("volume ls -q", "volume rm -f")):
        left = subprocess.run(["docker", *listing.split(), "--filter", label], capture_output=True, text=True).stdout
        if left.split():
            subprocess.run(["docker", *removing.split(), *left.split()], capture_output=True)
    if sys.argv[1] == "move":
        engines.named(engines.KUBERNETES).remove(jobs.Job(NAME, "Clean", "test", "test"), NAME, checked=False)


if __name__ == "__main__":
    if docker_objects():
        sys.exit(f"There is an instance {NAME} on this machine already: nothing was done.")
    gateway.start(background.start_wake_job)
    try:
        {"move": move, "put-back": put_back}[sys.argv[1]]()
        job("Delete the instance", operations.delete, NAME)
        assert not docker_objects() and not store.folder(NAME).exists()
    finally:
        clean()
    print(f"{sys.argv[1]}: passed", flush=True)
    os._exit(0)  # the gateway's thread has no end
