"""A refresh of a safe copy that fails, on real ERPNext instances: the copy must stay off whoever asks, the next refresh
must work and be as safe as a new copy, going back to what the copy held before must work, and production must stay as it
was, its data and its files.

Not a test file: started by hand (.github/workflows/erpnext.yml), with an empty ODOO_ROOT and Docker:

    ODOO_ROOT=<empty folder> FRAPPE_ENABLED=true uv run python tests/erpnext_refresh.py <image with the payments app>

Then what customers meet first, with a development copy: a refresh asked for through the API while production runs and is
written to, a damaged dump, a panel that is killed in the middle, and sign-ins of production tried on the copy.

Everything goes through the panel's own operations. Only two things are replaced: the build of the image, by the one
given, and what is made to fail. The secrets in it are invented on every run.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import os
import secrets
import signal
import subprocess
import sys
import tarfile
import threading
import time
import zipfile
from collections.abc import Callable
from dataclasses import replace
from functools import partial
from typing import Any
from unittest import mock

os.environ |= {  # before the panel reads its settings: an account that signs in with its password alone
    "REQUIRE_SECOND_FACTOR": "none",
    "SUPER_ADMIN_REQUIRES_AUTHENTICATOR": "false",
    "PREMIUM_AUTO_INSTALL": "false",
}

from sudoo import accounts, background, exposure, frameworks, licence
from sudoo.config import settings
from sudoo.core import event_bridge, jobs, resilience
from sudoo.core.jobs import JOBS, Job
from sudoo.engines import compose
from sudoo.frameworks import frappe
from sudoo.frameworks.data import MANIFEST, unseal
from sudoo.frameworks.frappe import images, staging
from sudoo.frameworks.frappe.copying import written
from sudoo.instances import backups, built_code, gateway, integrity, monitor, operations, store
from sudoo.projects import staging as projects_staging

LIVE, COPY, DEV = "live", "trycopy", "trydev"
PROJECTS = {LIVE: "sudoo-check-live", COPY: "sudoo-check-copy", DEV: "sudoo-check-dev"}
MARK = "LEAKxq7z"  # in every secret and switch production gets: nowhere in a safe copy
APPS = {"frappe": "v16.68.0", "erpnext": "v16.64.0", "payments": "v16.0.1"}
SITE, BENCH = "site.internal", "/home/frappe/frappe-bench/sites"

databases: dict[str, str] = {}
logs: list[list[str]] = []
failed: list[str] = []


class Link:
    """No gateway: the instances are asked on their own ports, on this machine."""

    listen_host, https, client_ip_header = "127.0.0.1", False, None

    def panel_env(self) -> dict[str, str]:
        return {}

    def instance_ports(self) -> dict[str, str]:
        return {}

    def ensure(self, target: Any) -> None: ...

    def remove(self, target: Any) -> None: ...

    def address(self, target: Any) -> str:
        return "https://check.example.com"


def docker(*args: str, **more: Any) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["docker", *args], capture_output=True, text=True, errors="replace", **more)


def say(*words: Any) -> None:
    print(time.strftime("%T"), *words, flush=True)


def expect(what: str, ok: bool, more: Any = "") -> None:
    say("OK  " if ok else "FAIL", what, "" if ok else more)
    if not ok:
        failed.append(what)


def job_on(name: str, title: str) -> Job:
    job = Job(name, title, title, "check")
    logs.append(job.log)
    return job


def do(title: str, action: Callable[..., Any], name: str, *args: Any) -> Job:
    job, began = job_on(name, title), time.time()
    try:
        action(job, *args)
    except BaseException as error:
        # no log of the instances here: nothing of theirs is secret, but it is long; see `finally` below
        say("FAILED", title, repr(error), getattr(error, "hint", ""))
        raise
    say(f"== {title}: {time.time() - began:.0f} s")
    return job


def busy(action: Callable[..., Any]) -> Callable[..., Any]:
    """`action` as the panel runs it: whoever looks at the instances meanwhile leaves this one alone."""

    def run(job: Any, *args: Any) -> None:
        with jobs.INSTANCE_LOCKS[job.instance]:
            jobs.ACTIVE_JOB[job.instance] = job
            try:
                action(job, *args)
            finally:
                jobs.ACTIVE_JOB.pop(job.instance, None)

    return run


def web(name: str) -> str:
    return f"{PROJECTS[name]}-web-1"


def sign_in(name: str, password: str) -> str:
    """The HTTP status of the administrator's sign-in with `password`."""
    port = store.read_env(name)["FRAPPE_PORT"]
    return subprocess.run(
        ["curl", "-sS", "-m", "20", "-o", "/dev/null", "-w", "%{http_code}",
         "--data-urlencode", "usr=Administrator", "--data-urlencode", "pwd@-",
         f"http://127.0.0.1:{port}/api/method/login"],
        input=password, capture_output=True, text=True,
    ).stdout  # fmt: skip


def inside(name: str, code: str) -> str:
    """What `code` prints, run by the application itself."""
    text = (
        f'import frappe\nfrappe.init(site="{SITE}"); frappe.connect(); frappe.set_user("Administrator")\n'
        f"{code}\nfrappe.db.commit()\n"
    )
    ran = docker("exec", "-i", "-w", BENCH, web(name), "../env/bin/python", "-", input=text)
    return ran.stdout.strip() or "ERR " + ran.stderr[-600:]


ROOT = 'MYSQL_PWD="$(cat /run/secrets/*root*)" exec '


def sql(name: str, text: str) -> list[list[str]]:
    database = [databases[name]] if name in databases else []
    client = ROOT + 'mariadb -uroot --batch --skip-column-names "$@"'
    ran = docker("exec", "-i", f"{PROJECTS[name]}-db-1", "sh", "-c", client, "-", *database, input=text)
    if ran.returncode:
        raise RuntimeError(ran.stderr[-800:])
    return [line.split("\t") for line in ran.stdout.splitlines()]


def find_database(name: str) -> None:
    databases.pop(name, None)
    databases[name] = sql(name, "SELECT table_schema FROM information_schema.tables WHERE table_name='tabDocType'")[0][
        0
    ]


def dump(name: str) -> str:
    command = ROOT + 'mariadb-dump -uroot --skip-extended-insert --skip-dump-date --single-transaction "$1"'
    ran = docker("exec", f"{PROJECTS[name]}-db-1", "sh", "-c", command, "-", databases[name])
    if ran.returncode or len(ran.stdout) < 10**6:
        raise RuntimeError(ran.stderr[-500:])
    return ran.stdout


def dump_of_paused(name: str) -> str:
    """The data of a paused instance: only its database is started for it."""
    database = f"{PROJECTS[name]}-db-1"
    docker("start", database)
    for _ in range(90):
        if docker("inspect", "-f", "{{.State.Health.Status}}", database).stdout.strip() == "healthy":
            break
        time.sleep(2)
    try:
        return dump(name)
    finally:
        docker("stop", database)


def files_of(name: str) -> dict[str, str]:
    """The files of the site of an instance, running or not, and a checksum of each; not its logs and locks."""
    found = subprocess.run(["docker", "cp", f"{web(name)}:{BENCH}/{SITE}", "-"], capture_output=True, check=True).stdout
    sums = {}
    with tarfile.open(fileobj=io.BytesIO(found)) as archive:
        for member in archive:
            content = archive.extractfile(member) if member.isfile() else None
            if content and not member.name.startswith((f"{SITE}/logs/", f"{SITE}/locks/")):
                sums[member.name] = hashlib.sha256(content.read()).hexdigest()
    return sums


def switch_everything_on(name: str) -> None:
    """For every action of the product's list of what is switched off in a copy: a record that is on, or a secret."""
    have: dict[str, set[str]] = {}
    for doctype, field in sql(name, staging.FIELDS_QUERY):
        have.setdefault(doctype, set()).add(field)
    script = ["SET sql_mode='';"]
    for action in [action for step in staging.plan(settings) for action in step.actions]:
        kind = type(action).__name__
        if kind == "Forget":
            script.append(
                "INSERT INTO `__Auth` (doctype,name,fieldname,password,encrypted) "
                f"VALUES ('Email Account','live','password','{MARK}',1);"
            )
        elif kind == "SignOut":
            script.append(
                f"INSERT INTO `tabSessions` (user,sid,sessiondata) VALUES ('Administrator','{MARK}sid','{MARK}');"
            )
        elif action.doctype not in have:
            continue
        elif kind == "Empty":
            script.append(f"INSERT INTO `tab{action.doctype}` (name) VALUES ('{MARK}row');")
        else:
            on = {field: 1 - off if isinstance(off, int) else MARK + field for field, off in action.values.items()}
            if action.single:
                for field, value in on.items():
                    script += [
                        f"DELETE FROM tabSingles WHERE doctype='{action.doctype}' AND field='{field}';",
                        f"INSERT INTO tabSingles (doctype,field,value) VALUES ('{action.doctype}','{field}','{value}');",
                    ]
            else:
                fields = ",".join(f"`{field}`" for field in on)
                values = ",".join(str(value) if isinstance(value, int) else f"'{value}'" for value in on.values())
                script.append(f"INSERT INTO `tab{action.doctype}` (name,{fields}) VALUES ('live',{values});")
    sql(name, "\n".join(script))


def left_on(name: str) -> dict[str, list[int]]:
    """Each step of that list: the counts that must be 0 in a safe copy."""
    cleaning = staging.Cleaning((row[0], row[1]) for row in sql(name, staging.FIELDS_QUERY))
    steps = [step for step in staging.plan(settings) if step.actions]
    return {s.id: [int(sql(name, written(query) + ";")[0][0]) for query in cleaning.checks(s)] for s in steps}


def running(name: str) -> list[str]:
    return docker("ps", "-q", "--filter", f"label=com.docker.compose.project={PROJECTS[name]}").stdout.split()


def note(name: str, text: str) -> None:
    inside(name, f'frappe.get_doc({{"doctype":"ToDo","description":"{text}"}}).insert(); print("ok")')


def notes(name: str) -> str:
    return inside(name, 'print(sorted(t.description for t in frappe.get_all("ToDo", ["description"])))')


def releases(name: str) -> dict[str, str]:
    return {app["name"]: app["ref"] for app in json.loads(store.read_env(name)["FRAPPE_APPS"])}


def kept(name: str) -> list[str]:
    return [backup["file"] for backup in backups.of_instance(name) if backup["kind"] == "before-restore"]


READ_SECRET = (
    "from frappe.utils.password import get_decrypted_password\n"
    'print(get_decrypted_password("Stripe Settings", "Check", "secret_key", raise_exception=False))'
)


def encryption_key(name: str) -> str | None:
    """The site's key; it has none until it first keeps a secret."""
    return json.loads(docker("exec", web(name), "cat", f"sites/{SITE}/site_config.json").stdout).get("encryption_key")


def must_be_safe(before: dict[str, list[int]], hidden: dict[str, str]) -> None:
    find_database(COPY)
    data = dump(COPY)
    for step, counts in left_on(COPY).items():
        if step != "sign_ins":  # the copy's own administrator has signed in
            expect(f"the copy has it off: {step}", len(counts) == len(before[step]) and not any(counts), counts)
    for what, value in {"the marker": MARK, **hidden}.items():
        files = docker("exec", web(COPY), "grep", "-rlF", "--", value, "sites", "logs").stdout.strip()
        own = subprocess.run(["grep", "-rlF", "--", value, str(store.folder(COPY))], capture_output=True, text=True)
        expect(f"not in the copy: {what}", value not in data and not files and not own.stdout.strip())
    expect("its payment gateway has no secret", inside(COPY, READ_SECRET) == "None")
    out = docker("exec", web(COPY), "curl", "-sS", "-m", "8", "https://1.1.1.1")
    expect("nothing leaves its network", out.returncode != 0)
    changes = [finding.text for finding in integrity.findings(COPY)]
    expect("it has no mark and nothing was changed by hand", not store.read_env(COPY)["FRAPPE_COPYING"] and not changes)


def plan_of(name: str, **more: Any) -> dict[str, Any]:
    ports = store.reserve_ports({}, port=frameworks.port_key({"FRAMEWORK": "frappe"}))
    apps = [{"name": app, "url": f"https://github.com/frappe/{app}", "ref": ref} for app, ref in APPS.items()]
    return {
        "name": name, "framework": "frappe", "version": "16", "stage": "production", "ports": ports, "repo": "",
        "branch": "", "auto_update": False, "auto_upgrade": False, "auto_pause": False, "delete_after_days": 0,
        "created_by": "check", "apps": apps, **more,
    }  # fmt: skip


def changed(before: dict[str, str], now: dict[str, str]) -> list[str]:
    return sorted(path for path in {*before, *now} if before.get(path) != now.get(path))


def refused(what: str, action: Callable[..., Any], name: str = COPY) -> None:
    try:
        action(job_on(name, what), name)
    except built_code.JobError as error:
        expect(f"the unfinished copy: no {what}", "not finished" in str(error), error)
    else:
        expect(f"the unfinished copy: no {what}", False, "it was done")


def fail_a_refresh() -> None:
    kind = type(frameworks.of(COPY))
    real = kind.safe_copy

    def broken(*args: Any, **more: Any) -> Any:
        def clean(ask: Any) -> Any:
            raise built_code.JobError("made to fail by the check")

        return replace(real(*args, **more), clean=clean)

    kind.safe_copy = broken
    try:
        built_code.refresh(job_on(COPY, "refresh that fails"), COPY)
    except built_code.JobError as error:
        hint = str(getattr(error, "hint", ""))
        expect("a failed refresh says what to do", "made to fail" in str(error) and "Refresh it again" in hint, error)
    else:
        expect("the refresh was made to fail", False)
    finally:
        kind.safe_copy = real


def networks(name: str) -> list[str]:
    label = f"label=com.docker.compose.project={PROJECTS[name]}"
    form = "{{.Name}} {{.ID}} internal={{.Internal}}"
    return sorted(docker("network", "ls", "--no-trunc", "--filter", label, "--format", form).stdout.splitlines())


def containers(name: str) -> list[str]:
    label = f"label=com.docker.compose.project={PROJECTS[name]}"
    form = "{{.Names}} {{.ID}} {{.CreatedAt}}"
    return sorted(docker("ps", "-a", "--no-trunc", "--filter", label, "--format", form).stdout.splitlines())


def reaches(name: str, wanted: bool, when: str) -> None:
    for how, address in (("by name", "https://github.com"), ("by IP", "https://1.1.1.1")):
        ran = docker("exec", web(name), "curl", "-ksS", "-m", "15", "-o", "/dev/null", address)
        what = f"{when}: {name} {'reaches' if wanted else 'does not reach'} outside {how}"
        expect(what, (ran.returncode == 0) is wanted, ran.stderr.strip())


def close_an_open_copy() -> None:
    """A copy that runs on an open network, as development copies made before 3.17.1 do, is closed when the panel
    starts. Production, which is no copy, keeps its containers and its network."""
    with mock.patch.object(frappe, "layout", partial(frappe.layout, outgoing=True)):
        do("open the copy", operations.restart, COPY, COPY)
    reaches(COPY, True, "opened")
    before, theirs, held = containers(LIVE), networks(LIVE), notes(COPY)
    built_code.close_copies()
    done = [(job.instance, job.status) for job in JOBS.values() if job.action == built_code.CLOSE_COPY]
    expect("one job closed the copy", done == [(COPY, "success")], done)
    reaches(COPY, False, "after the panel's start")
    expect("its data is still there", notes(COPY) == held and "ERR" not in held, notes(COPY))
    expect("it answers on its own address", sign_in(COPY, store.admin_password(COPY)) == "200")
    expect("production keeps its containers and its network", (containers(LIVE), networks(LIVE)) == (before, theirs))
    reaches(LIVE, True, "after the panel's start")


# ---------------------------------------------------------------- what customers meet first


class Panel:
    """The panel's API, asked as its page asks: signed in, with the CSRF token of the session."""

    origin = {"Origin": "http://localhost"}

    def __init__(self) -> None:
        from sudoo.web import create_app
        from sudoo.web.v1 import stream

        # what the panel does in the background calls other services; the monitor is started by the check itself
        background.start = lambda *args, **more: None
        stream.start = lambda *args, **more: None
        event_bridge.run_as_leader = lambda *args, **more: None
        background.start_every_process = event_bridge.install
        password = secrets.token_urlsafe(20)
        name = f"check{secrets.token_hex(3)}"
        accounts.create(name, "super_admin", password, first_name="Check", email=f"{name}@example.com")
        if not licence.history():
            licence.record(
                user=name, account=accounts.get(name) or {}, role="super_admin", ip="127.0.0.1", user_agent="check",
                use="company", on_behalf=True, surface="panel_setup",
            )  # fmt: skip
        app = create_app()
        app.config.update(SESSION_COOKIE_SECURE=False)
        self.client = app.test_client()
        answer = self.client.post("/api/v1/session", json={"username": name, "password": password}, headers=self.origin)
        if answer.status_code != 201:
            raise RuntimeError(f"no sign-in to the panel: {answer.get_json()}")
        self.headers = {**self.origin, "X-CSRF-Token": answer.get_json()["data"]["csrf_token"]}

    def instance(self, name: str) -> dict[str, Any]:
        return self.client.get(f"/api/v1/instances/{name}").get_json()["data"]

    def run(self, name: str, action: str) -> dict[str, Any]:
        """The job of an action, when it has ended."""
        began = time.time()
        answer = self.client.post(f"/api/v1/instances/{name}/actions/{action}", json={}, headers=self.headers)
        if answer.status_code != 202:
            raise RuntimeError(f"{action} was not accepted: {answer.status_code} {answer.get_json()}")
        job = answer.get_json()["data"]
        while job.get("finished_at") is None:
            time.sleep(1)
            job = self.client.get(f"/api/v1/jobs/{job['id']}").get_json()["data"]
        said = JOBS[job["id"]]
        logs.append(said.log)
        say(f"== {action} of {name} through the API: {job['status']}, {time.time() - began:.0f} s")
        return {**job, "said": "".join(said.log), "hint": job["error"] or ""}


def ask(name: str, *options: str) -> tuple[str, str]:
    """The HTTP status and the answer when `name` is asked who is signed in."""
    port = store.read_env(name)["FRAPPE_PORT"]
    address = f"http://127.0.0.1:{port}/api/method/frappe.auth.get_logged_user"
    ran = subprocess.run(
        ["curl", "-sS", "-m", "20", "-w", "\n%{http_code}", *options, address], capture_output=True, text=True
    )
    said, _, status = ran.stdout.rpartition("\n")
    return status, said


def session_of(name: str) -> str:
    """The cookie of a new session of the administrator."""
    port = store.read_env(name)["FRAPPE_PORT"]
    ran = subprocess.run(
        ["curl", "-sS", "-m", "20", "-o", "/dev/null", "-c", "-",
         "--data-urlencode", "usr=Administrator", "--data-urlencode", "pwd@-",
         f"http://127.0.0.1:{port}/api/method/login"],
        input=store.admin_password(name), capture_output=True, text=True,
    ).stdout  # fmt: skip
    return next(line.split("\t")[6] for line in ran.splitlines() if "\tsid\t" in line)


def no_sign_in_of_production(session: str, token: str, when: str) -> None:
    """Asked before anybody signs in to the copy."""
    find_database(DEV)
    rows = sql(DEV, "SELECT COUNT(*) FROM `tabSessions` WHERE user <> 'Guest';")
    expect(f"{when}: the copy knows no session", rows == [["0"]], rows)
    for what, header in (("session", f"Cookie: sid={session}"), ("API key", f"Authorization: token {token}")):
        status, said = ask(LIVE, "-H", header)
        expect(
            f"{when}: a {what} works on production", status == "200" and "Administrator" in said, (status, said[:200])
        )
        status, said = ask(DEV, "-H", header)
        expect(
            f"{when}: the same {what} does not on the copy",
            status in ("401", "403") and "Administrator" not in said,
            (status, said[:200]),
        )


WRITER = """
import os
for number in range(1, 100000):
    if os.path.exists("/tmp/enough"): break
    frappe.get_doc({"doctype": "Note", "title": f"w{number:05}", "content": "x"}).insert()
    frappe.db.commit()
    time.sleep(0.1)
print("wrote", number - 1)
"""


def written_notes(name: str) -> list[int]:
    query = 'frappe.get_all("Note", {"title": ("like", "w0%")}, order_by="title", pluck="title")'
    return [int(title[1:]) for title in inside(name, f"print(*{query})").split()]


class Busy:
    """Production while it is used: a program writes a record ten times a second, and somebody asks for a page."""

    def __enter__(self) -> Busy:
        self.before, self.answers = containers(LIVE), list[str]()
        self.wrote = ""
        docker("exec", web(LIVE), "rm", "-f", "/tmp/enough")
        sql(LIVE, "DELETE FROM `tabNote` WHERE title LIKE 'w0%';")
        self.over = threading.Event()
        self.threads = [threading.Thread(target=self.write), threading.Thread(target=self.visit)]
        for thread in self.threads:
            thread.start()
        time.sleep(5)
        return self

    def write(self) -> None:
        self.wrote = inside(LIVE, "import time" + WRITER)

    def visit(self) -> None:
        port = store.read_env(LIVE)["FRAPPE_PORT"]
        while not self.over.wait(0.5):
            address = f"http://127.0.0.1:{port}/api/method/ping"
            ran = subprocess.run(["curl", "-sS", "-m", "20", "-o", "/dev/null", "-w", "%{http_code}", address],
                                 capture_output=True, text=True)  # fmt: skip
            self.answers.append(ran.stdout)

    def __exit__(self, *error: Any) -> None:
        docker("exec", web(LIVE), "touch", "/tmp/enough")
        self.over.set()
        for thread in self.threads:
            thread.join()

    def unhurt(self) -> int:
        """Checks production after the work; returns how many records were written."""
        wrong = [answer for answer in self.answers if answer != "200"]
        expect("production answered every visit", not wrong and len(self.answers) > 20, (len(self.answers), wrong[:5]))
        count = int(self.wrote.removeprefix("wrote ")) if self.wrote.startswith("wrote ") else 0
        expect(
            "production took every write", count > 100 and written_notes(LIVE) == list(range(1, count + 1)), self.wrote
        )
        expect("production's containers are the same", containers(LIVE) == self.before, containers(LIVE))
        say("    visits:", len(self.answers), "records written:", count)
        return count


def damage(file: str) -> None:
    """A backup whose dump breaks after two thirds: a whole file, as the panel packed it, with what is not SQL in it."""
    path = backups.path_of(file)
    assert path is not None
    with zipfile.ZipFile(path) as archive:
        held = {name: archive.read(name) for name in archive.namelist()}
    lines = gzip.decompress(held["database.sql.gz"]).splitlines(keepends=True)
    held["database.sql.gz"] = gzip.compress(b"".join(lines[: len(lines) * 2 // 3]) + b"\nTHIS IS NOT SQL;\n")
    about = json.loads(held[MANIFEST])
    dump = held["database.sql.gz"]
    about["files"]["database.sql.gz"] = {"sha256": hashlib.sha256(dump).hexdigest(), "size": len(dump)}
    held[MANIFEST] = json.dumps(about).encode()
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in held.items():
            archive.writestr(name, content)


def services_of(name: str) -> set[str]:
    """The services of `name` that run, without the commands that run once in a container of their own."""
    return {service for service, once, _ in running_of(name) if once != "True"}


def running_of(name: str) -> list[list[str]]:
    """What runs of `name`: the service, whether it is a command that runs once, and the command."""
    form = '{{.Label "com.docker.compose.service"}}\t{{.Label "com.docker.compose.oneoff"}}\t{{.Command}}'
    label = f"label=com.docker.compose.project={PROJECTS[name]}"
    found = docker("ps", "--no-trunc", "--filter", label, "--format", form).stdout
    return [line.split("\t", 2) for line in found.splitlines()]


DATA = {"db", "cache", "queue"}


def cut_off(name: str) -> list[str]:
    """The containers of commands that run once, still running."""
    label = f"label=com.docker.compose.project={PROJECTS[name]}"
    once = "label=com.docker.compose.oneoff=True"
    return docker("ps", "-q", "--no-trunc", "--filter", label, "--filter", once).stdout.split()


OUTSIDE = (("by name", "https://github.com"), ("by IP", "https://1.1.1.1"))
BLOCKED = {6, 7, 28}  # curl: no such name, no connection, no answer in time


def try_outside(container: str, image: str = "") -> dict[str, int]:
    """curl's exit code for each way out: run in the container itself, or with `image` in the network of one that has
    no curl."""
    beside = ("run", "--rm", "--network", f"container:{container}", "--entrypoint", "curl", image)
    start = beside if image else ("exec", container, "curl")
    return {how: docker(*start, "-sS", "-m", "8", "-o", "/dev/null", address).returncode for how, address in OUTSIDE}


def nothing_reaches_outside(image: str, when: str, once_too: bool) -> None:
    """A real connection from every container of the unfinished copy, the command that was cut off first: it may end."""
    if once_too:
        tried = [try_outside(container) for container in cut_off(DEV)]
        expect(f"{when}: the restore that was cut off still ran and could be tried", bool(tried))
        expect(f"{when}: it does not reach outside by name or by IP",
               all(set(codes.values()) <= BLOCKED for codes in tried), tried)  # fmt: skip
        say("    curl said:", tried)
    label = f"label=com.docker.compose.project={PROJECTS[DEV]}"
    single = "label=com.docker.compose.oneoff=False"
    form = '{{.ID}} {{.Label "com.docker.compose.service"}}'
    found = docker("ps", "--filter", label, "--filter", single, "--format", form).stdout.splitlines()
    codes = {line.split()[1]: try_outside(line.split()[0], image) for line in found}
    expect(f"{when}: what holds its data does not reach outside by name or by IP",
           bool(codes) and all(set(code.values()) <= BLOCKED for code in codes.values()), codes)  # fmt: skip
    say("    curl said:", codes)
    same = {how: (try_outside(web(LIVE))[how], try_outside(web(LIVE), image)[how]) for how, _ in OUTSIDE}
    expect(
        f"{when}: the same two ways of trying do reach outside from production", set(same.values()) == {(0, 0)}, same
    )


def left_alone(when: str) -> None:
    """The panel looks at every instance each 20 seconds and repairs what it finds changed twice: three such rounds."""
    seen: set[str] = set()
    began, once = time.time(), dict[str, float]()
    while time.time() - began < 130:
        now = running_of(DEV)
        seen |= {service for service, single, _ in now if single != "True"}
        once |= {command: time.time() - began for _, single, command in now if single == "True"}
        time.sleep(2)
    for command, last in once.items():
        say(f"    a command that was cut off ran on for {last:.0f} s: {command[:150]}")
    others = [command for command in once if " restore " not in command]
    expect(f"{when}: no command ran but the restore that was cut off", not others, others)
    expect(f"{when}: it has ended", not once or max(once.values()) < 120, once)
    expect(f"{when}: in 130 seconds nothing of the application was started", not seen - DATA, seen)
    begun = [(job.action, job.status) for job in JOBS.values() if job.instance == DEV and job.kind == "repair"]
    expect(f"{when}: no repair was begun", not begun, begun)


def stays_off(panel: Panel, when: str, held: list[str]) -> None:
    services = services_of(DEV)
    expect(f"{when}: nothing of the application runs", not services - DATA, services)
    say("    what holds data and runs:", services)
    expect(f"{when}: it is marked", store.read_env(DEV)["FRAPPE_COPYING"] == LIVE)
    started = panel.run(DEV, "start")
    expect(f"{when}: a start is refused and says to refresh again",
           started["status"] == "failed" and "Refresh it" in started["hint"], (started["status"], started["hint"]))  # fmt: skip
    for what, action in (
        ("restart", operations.restart),
        ("backup", operations.backup),
        ("rollback", operations.rollback),
        ("restore", lambda job, name: operations.restore(job, name, held[0])),
    ):
        refused(what, action, DEV)
    shown = panel.instance(DEV)
    if "safe_copy" in shown:
        expect(
            f"{when}: the page is told that it is unfinished",
            shown["safe_copy"]["unfinished"] is True,
            shown["safe_copy"],
        )
    expect(f"{when}: still nothing of the application runs", not services_of(DEV) - DATA, services_of(DEV))


def repaired(key: str, card: str, when: str) -> None:
    expect(
        f"{when}: it has production's record, none of its own",
        "production 1" in notes(DEV) and "development" not in notes(DEV),
        notes(DEV),
    )
    signed_in = sign_in(DEV, store.admin_password(DEV))
    expect(f"{when}: its own password works", signed_in == "200", signed_in)
    expect(f"{when}: production's is refused", sign_in(DEV, store.admin_password(LIVE)) == "401")
    find_database(DEV)
    left = {step: counts for step, counts in left_on(DEV).items() if step != "sign_ins" and any(counts)}
    expect(f"{when}: everything that reaches out is off", not left, left)
    expect(
        f"{when}: production's key and secret are not there",
        encryption_key(DEV) != key and inside(DEV, READ_SECRET) == "None" and card not in dump(DEV),
    )
    reaches(DEV, False, when)
    expect(f"{when}: it has no mark", not store.read_env(DEV)["FRAPPE_COPYING"])


def refresh_from_a_damaged_dump(panel: Panel) -> dict[str, Any]:
    real = projects_staging.copy_of_production

    def damaged(*args: Any, **more: Any) -> dict[str, Any]:
        found = real(*args, **more)
        damage(found["file"])
        return found

    projects_staging.copy_of_production = damaged
    try:
        return panel.run(DEV, "refresh-copy")
    finally:
        projects_staging.copy_of_production = real


def killed_in_the_middle(image: str, key: str, card: str) -> None:
    say("---- the panel is killed in the middle of a refresh")
    # one panel at a time: this one no longer looks at the instances, the one that is killed and the next one do
    with mock.patch.object(integrity, "check_all", lambda *args, **more: None), Busy() as busy:
        for at_once in ("at-once", ""):
            say("---- the next refresh is asked for", "at once" if at_once else "two minutes later")
            there = set(settings.backups_dir.iterdir())
            killed = subprocess.Popen([sys.executable, __file__, image, "refresh-until-killed"], start_new_session=True)
            killed.wait(900)
            expect("the panel was killed while it restored", killed.returncode == -signal.SIGKILL, killed.returncode)
            left = [path for path in settings.backups_dir.iterdir() if path not in there and path.is_dir()]
            say("    unpacked files left on the server:", [[file.name for file in path.iterdir()] for path in left])
            again = [sys.executable, __file__, image, "start-again", key, card, *([at_once] if at_once else [])]
            after = subprocess.run(again, timeout=1200)
            expect("the panel that started afterwards: every check passed", after.returncode == 0, after.returncode)
    busy.unhurt()
    answers = sign_in(DEV, store.admin_password(DEV))
    expect("the copy answers", answers == "200", answers)


def deleted_unfinished(panel: Panel) -> None:
    """The copy is deleted while it is unfinished: the last state it had stays, whole and with its secrets."""
    say("---- an unfinished copy is deleted")
    do("a daily backup", operations.backup, DEV, DEV, "daily")
    done = refresh_from_a_damaged_dump(panel)
    expect("the copy is unfinished", done["status"] == "failed" and store.read_env(DEV)["FRAPPE_COPYING"] == LIVE)
    last = backups.last_state(DEV)
    assert last and last["kind"] == "before-restore", last
    content = hashlib.sha256((settings.backups_dir / last["file"]).read_bytes()).hexdigest()
    folder = built_code.secrets_folder()
    held = unseal(last["file"], folder)
    expect("the last state has secrets", bool(held))
    by_hand = {found["file"] for found in backups.of_instance(DEV, ("manual", "deletion"))}
    job = do("delete the development copy", operations.delete, DEV, DEV)
    left = [found for found in backups.of_instance(DEV) if found["file"] not in by_hand]
    names = [found["file"] for found in left]
    expect("one backup is left, as its deletion backup", [found["kind"] for found in left] == ["deletion"], names)
    file = names[0]
    same = hashlib.sha256((settings.backups_dir / file).read_bytes()).hexdigest() == content
    expect("it is the last state, to the byte", same and left[0]["created"] == last["created"], names)
    expect("its secrets can be read", unseal(file, folder) == held and not unseal(last["file"], folder))
    expect("the job names it", file in str(job.notes), job.notes)
    expect("nothing of the copy runs", not containers(DEV), containers(DEV))


def what_customers_meet_first(image: str, key: str, card: str) -> None:
    """Production runs and has one record ("production 1"); the instances of the check before are not touched."""
    threading.Thread(target=monitor.run_forever, daemon=True).start()
    panel = Panel()
    find_database(LIVE)
    session = session_of(LIVE)
    given = inside(
        LIVE,
        'from frappe.core.doctype.user.user import generate_keys\nprint(generate_keys("Administrator")["api_secret"])',
    )
    token = inside(LIVE, 'print(frappe.db.get_value("User", "Administrator", "api_key"))') + ":" + given
    logs_must_not_have = [session, given]

    apps = frameworks.of(LIVE).apps_of(store.read_env(LIVE))
    with Busy() as busy:
        do(
            "development copy of a running production",
            operations.create,
            DEV,
            plan_of(DEV, stage="development", copy_of=LIVE, apps=apps),
        )
    busy.unhurt()
    no_sign_in_of_production(session, token, "a new copy")
    note(DEV, "only in development")

    killed_in_the_middle(image, key, card)
    note(DEV, "only in development")

    say("---- a refresh through the API while production is written to")
    with Busy() as busy:
        done = panel.run(DEV, "refresh-copy")
    count = busy.unhurt()
    expect("the refresh through the API worked", done["status"] == "success", done["said"][-1500:])
    no_sign_in_of_production(session, token, "a refreshed copy")
    got = written_notes(DEV)
    expect(
        "the copy has production's records up to one moment, without a hole",
        0 < len(got) < count and got == list(range(1, len(got) + 1)),
        (len(got), count),
    )
    repaired(key, card, "a refresh through the API")
    note(DEV, "only in development")

    say("---- a damaged dump")
    do("pause production", operations.pause, LIVE, LIVE)
    data_before, files = dump_of_paused(LIVE), files_of(LIVE)
    earlier = [backup["file"] for backup in backups.of_instance(DEV)]
    done = refresh_from_a_damaged_dump(panel)
    expect("the restore of a damaged dump fails", done["status"] == "failed", done["said"][-1500:])
    expect(
        "it failed at the restore",
        "== Restoring the data" in done["said"] or "Restoring the data" in str(done.get("steps")),
        done.get("steps"),
    )
    expect(
        "it was not taken for restored",
        "Switching off what reaches out" not in str(done.get("steps")),
        done.get("steps"),
    )
    expect("it says to refresh again", "Refresh it again" in done["hint"], done["hint"])
    held = [
        backup["file"]
        for backup in backups.of_instance(DEV)
        if backup["file"] not in earlier and backup["kind"] == "before-restore"
    ]
    expect("what the copy held before is kept", len(held) == 1, held)
    expect("production's data is the same to the byte", dump_of_paused(LIVE) == data_before)
    expect("production's files are the same", files_of(LIVE) == files, changed(files, files_of(LIVE)))
    left_alone("after a damaged dump")
    stays_off(panel, "after a damaged dump", held)
    done = panel.run(DEV, "refresh-copy")
    expect("the next refresh works", done["status"] == "success", done["said"][-1500:])
    do("start production", operations.wake, LIVE, LIVE)
    no_sign_in_of_production(session_of(LIVE), token, "after a damaged dump")
    repaired(key, card, "after a damaged dump")
    done = panel.run(DEV, "rollback")
    expect(
        "going back to what the copy held works",
        done["status"] == "success" and "only in development" in notes(DEV),
        (done["said"][-800:], notes(DEV)),
    )
    find_database(DEV)
    left = {step: counts for step, counts in left_on(DEV).items() if step != "sign_ins" and any(counts)}
    expect("after going back everything that reaches out is off", not left, left)
    reaches(DEV, False, "after going back")

    deleted_unfinished(panel)
    said = "".join("".join(log) for log in logs)
    expect("no session or key in the logs of the jobs", not any(value in said for value in logs_must_not_have))
    sql(LIVE, "DELETE FROM `tabNote` WHERE title LIKE 'w0%';")


def refresh_until_killed() -> None:
    """In a process of its own: as when the panel's service is stopped at once, with the commands it runs."""

    def end() -> None:
        while True:
            time.sleep(0.5)
            if (
                not store.read_env(DEV).get("FRAPPE_COPYING")
                or job.steps[-1:] == []
                or job.steps[-1]["title"] != "Restoring the data"
            ):
                continue
            busy = docker("ps", "--filter", f"label=com.docker.compose.project={PROJECTS[DEV]}", "--filter",
                          "label=com.docker.compose.oneoff=True", "--no-trunc", "--format", "{{.Command}}").stdout  # fmt: skip
            if " restore " in busy:  # the command itself; the path of its files has the word too
                time.sleep(1)
                say("    killed while this ran:", busy.strip())
                os.killpg(os.getpid(), signal.SIGKILL)

    job = Job(DEV, "Refresh from production", "restore", "check")
    threading.Thread(target=end, daemon=True).start()
    built_code.refresh(job, DEV)


def start_again(image: str, key: str, card: str, at_once: str = "") -> None:
    """In a process of its own: the panel's start, with the threads that look at instances, not those that call other
    services."""
    real, wanted = resilience.start_thread, {monitor.run_forever, background._pause_idle_instances}
    resilience.start_thread = lambda name, fn: real(name, fn) if name == "copies" or fn in wanted else None
    resilience.attempt = lambda *args, **more: None
    background.start()
    resilience.attempt = REAL_ATTEMPT
    if at_once:
        refresh_at_once(key, card)
        return
    nothing_reaches_outside(image, "right after the panel was killed", once_too=True)
    left_alone("after the panel was killed")
    nothing_reaches_outside(image, "two minutes after the panel was killed", once_too=False)
    say("    what runs of the copy:", docker("ps", "-a", "--filter", f"label=com.docker.compose.project={PROJECTS[DEV]}",
                                            "--format", "{{.Names}} {{.Status}}").stdout.split("\n"))  # fmt: skip
    panel = Panel()
    held = kept_of_dev()
    stays_off(panel, "after the panel was killed", held)
    done = panel.run(DEV, "refresh-copy")
    expect("the refresh after the start works", done["status"] == "success", done["said"][-1500:])
    find_database(DEV)
    rows = sql(DEV, "SELECT COUNT(*) FROM `tabSessions` WHERE user <> 'Guest';")
    expect("after the start: the copy knows no session", rows == [["0"]], rows)
    repaired(key, card, "after the start")
    left = docker("ps", "-aq", "--filter", f"label=com.docker.compose.project={PROJECTS[DEV]}", "--filter",
                  "label=com.docker.compose.oneoff=True").stdout.split()  # fmt: skip
    expect("nothing is left of what was cut off", not left, left)


def refresh_at_once(key: str, card: str) -> None:
    """Somebody asks for the next refresh while the restore that was cut off still runs."""
    panel, before = Panel(), cut_off(DEV)
    for _ in range(20):  # the panel measures the server first
        try:
            done = panel.run(DEV, "refresh-copy")
            break
        except RuntimeError as error:
            say("    not accepted yet:", error)
            before = cut_off(DEV)
            time.sleep(1)
    else:
        raise RuntimeError("the refresh was never accepted")
    expect("the restore that was cut off still ran when the refresh was asked for", bool(before), before)
    expect("the refresh beside it works", done["status"] == "success", done["said"][-1500:])
    still = docker("ps", "-aq", "--no-trunc").stdout.split()
    expect("the restore that was cut off is gone", not set(before) & set(still), before)
    repaired(key, card, "a refresh beside a restore that was cut off")


def kept_of_dev() -> list[str]:
    return [backup["file"] for backup in backups.of_instance(DEV) if backup["kind"] == "before-restore"]


REAL_ATTEMPT = resilience.attempt


def check(image: str) -> None:
    do("create production", operations.create, LIVE, plan_of(LIVE))
    password = store.admin_password(LIVE)
    expect("production answers", sign_in(LIVE, password) == "200")
    card = MARK + secrets.token_hex(8)
    saved = inside(
        LIVE,
        'd = frappe.get_doc({"doctype": "Stripe Settings", "gateway_name": "Check", '
        f'"publishable_key": "{MARK}public", "secret_key": "{card}"}})\n'
        'd.flags.ignore_mandatory = True; d.insert(); print("ok")',
    )
    expect("a payment gateway with a secret", saved == "ok", saved)
    key = encryption_key(LIVE)
    assert key
    note(LIVE, "production 1")
    what_customers_meet_first(image, key, card)

    apps = frameworks.of(LIVE).apps_of(store.read_env(LIVE))
    do("safe copy", operations.create, COPY, plan_of(COPY, stage="staging", copy_of=LIVE, apps=apps))
    copy_password, copy_port = store.admin_password(COPY), store.read_env(COPY)["FRAPPE_PORT"]
    note(COPY, "only in the copy")
    close_an_open_copy()
    note(LIVE, "production 2")

    # quiet first: nothing of production may act on what is switched on in it now
    services = docker("ps", "--filter", f"label=com.docker.compose.project={PROJECTS[LIVE]}", "--format", "{{.Names}}")
    docker("stop", *[n for n in services.stdout.split() if not n.endswith(("-db-1", "-cache-1", "-queue-1"))])
    find_database(LIVE)
    switch_everything_on(LIVE)
    before = left_on(LIVE)
    for step, counts in before.items():
        expect(f"production has it on: {step}", bool(counts) and all(counts), counts)
    stored = "SELECT password FROM `__Auth` WHERE doctype='Stripe Settings' AND name='Check'"
    hidden = {"the secret": card, "its stored form": sql(LIVE, stored)[0][0], "production's encryption key": key}
    do("pause production", operations.pause, LIVE, LIVE)
    data, files = dump_of_paused(LIVE), files_of(LIVE)
    expect("production has files to compare", f"{SITE}/site_config.json" in files, sorted(files))

    fail_a_refresh()
    expect("after the failure production's data is the same to the byte", dump_of_paused(LIVE) == data)
    expect("after the failure production's files are the same", files_of(LIVE) == files, changed(files, files_of(LIVE)))
    expect("nothing of the unfinished copy runs", not running(COPY), running(COPY))
    expect("it is marked", store.read_env(COPY)["FRAPPE_COPYING"] == LIVE)
    held = kept(COPY)
    expect("what it held before is kept", len(held) == 1, held)
    for what, action in (
        ("start", operations.wake),
        ("restart", operations.restart),
        ("backup", operations.backup),
        ("rollback", operations.rollback),
        ("restore", lambda job, name: operations.restore(job, name, held[0])),
    ):
        refused(what, action)
    expect("still nothing of it runs", not running(COPY), running(COPY))

    do("refresh after the failure", built_code.refresh, COPY, COPY)
    expect(
        "it has production's records, none of its own", notes(COPY) == "['production 1', 'production 2']", notes(COPY)
    )
    expect("it has production's releases", releases(COPY) == releases(LIVE), releases(COPY))
    same = store.admin_password(COPY) == copy_password and store.read_env(COPY)["FRAPPE_PORT"] == copy_port
    expect("its own password and port stay", same and sign_in(COPY, copy_password) == "200")
    expect("production's password is refused", sign_in(COPY, password) == "401")
    must_be_safe(before, hidden)
    expect("the first kept state is still the only one", kept(COPY) == held, kept(COPY))

    do("go back to what the copy held before the failure", operations.rollback, COPY, COPY)
    expect("its own records are back", notes(COPY) == "['only in the copy', 'production 1']", notes(COPY))
    same = store.admin_password(COPY) == copy_password and store.read_env(COPY)["FRAPPE_PORT"] == copy_port
    expect("its password and port stay after going back", same and sign_in(COPY, copy_password) == "200")
    must_be_safe(before, hidden)

    expect("at the end production's data is the same to the byte", dump_of_paused(LIVE) == data)
    expect("at the end production's files are the same", files_of(LIVE) == files, changed(files, files_of(LIVE)))

    do("delete the copy", operations.delete, COPY, COPY, False, True)
    do("start production", operations.wake, LIVE, LIVE)
    expect("production still reads its secret", encryption_key(LIVE) == key and inside(LIVE, READ_SECRET) == card)
    written_down = "".join("".join(log) for log in logs)
    found = any(value in written_down for value in (password, copy_password, *hidden.values()))
    expect("no secret in the logs of the jobs", not found)
    do("delete production", operations.delete, LIVE, LIVE, False, True)


def main(image: str, part: str = "", *facts: str) -> int:
    exposure.provider = lambda *args, **more: Link()
    gateway.add = gateway.remove = lambda *args, **more: None
    operations.managed_names.wake = lambda *args, **more: None
    store.project = lambda name: PROJECTS[name]
    images.ensure = lambda *args, **more: image  # the build has its own checks and takes much longer
    document = compose.document

    def without_restart(*args: Any, **more: Any) -> Any:
        spec = document(*args, **more)
        for service in spec["services"].values():
            service["restart"] = "no"
        return spec

    compose.document = without_restart
    if part == "refresh-until-killed":
        refresh_until_killed()
        return 0
    if part == "start-again":
        start_again(image, *facts)
        return 1 if failed else 0
    try:
        check(image)
    except BaseException as error:  # noqa: BLE001 - said below, after everything is removed
        failed.append(repr(error))
    finally:
        for project in PROJECTS.values():
            label = f"label=com.docker.compose.project={project}"
            for name in docker("ps", "-a", "--filter", label, "--format", "{{.Names}}").stdout.split():
                if failed:
                    said = docker("logs", "--tail", "40", name)
                    print(f"---- {name}\n{(said.stdout + said.stderr)[-3000:]}", flush=True)
                docker("rm", "-f", name)
            for kind in ("volume", "network"):
                for one in docker(kind, "ls", "-q", "--filter", label).stdout.split():
                    docker(kind, "rm", one)
    say("RESULT", f"failed: {failed}" if failed else "all passed")
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) == 2:  # this branch only: another check in the place of this one
        # without the payments app; the older one is v15.129.5
        older = "frappe/erpnext@sha256:d620348e8af0ea589de443f7a23cc2db14bb82d20693a0b234b97e48dd121fb7"
        given = os.environ["ERPNEXT_IMAGE"]
        for image in (given, older):
            subprocess.run(["docker", "pull", "-q", image], check=True)
        sys.exit(subprocess.run([sys.executable, "-m", "tests.erpnext_import", given, older]).returncode)
    code = main(*sys.argv[1:])
    sys.stdout.flush()
    os._exit(code)  # the panel's threads run on
