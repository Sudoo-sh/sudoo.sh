"""A refresh of a safe copy that fails, on real ERPNext instances: the copy must stay off whoever asks, the next refresh
must work and be as safe as a new copy, going back to what the copy held before must work, and production must stay as it
was, its data and its files.

Not a test file: started by hand (.github/workflows/erpnext.yml), with an empty ODOO_ROOT and Docker:

    ODOO_ROOT=<empty folder> FRAPPE_ENABLED=true uv run python tests/erpnext_refresh.py <image with the payments app>

Everything goes through the panel's own operations. Only two things are replaced: the build of the image, by the one
given, and the step that is made to fail. The secrets in it are invented on every run.
"""

from __future__ import annotations

import hashlib
import io
import json
import secrets
import subprocess
import sys
import tarfile
import time
from collections.abc import Callable
from dataclasses import replace
from functools import partial
from typing import Any
from unittest import mock

from sudoo import exposure, frameworks
from sudoo.config import settings
from sudoo.core.jobs import JOBS, Job
from sudoo.engines import compose
from sudoo.frameworks import frappe
from sudoo.frameworks.frappe import images, staging
from sudoo.frameworks.frappe.copying import written
from sudoo.instances import backups, built_code, gateway, integrity, operations, store

LIVE, COPY = "live", "trycopy"
PROJECTS = {LIVE: "sudoo-check-live", COPY: "sudoo-check-copy"}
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


def encryption_key(name: str) -> str:
    return json.loads(docker("exec", web(name), "cat", f"sites/{SITE}/site_config.json").stdout)["encryption_key"]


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


def refused(what: str, action: Callable[..., Any]) -> None:
    try:
        action(job_on(COPY, what), COPY)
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
        ran = docker("exec", web(name), "curl", "-sS", "-m", "15", "-o", "/dev/null", address)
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


def check() -> None:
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
    note(LIVE, "production 1")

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


def main(image: str) -> int:
    exposure.provider = lambda: Link()
    gateway.add = gateway.remove = lambda *args, **more: None
    operations.managed_names.wake = lambda: None
    store.project = lambda name: PROJECTS[name]
    images.ensure = lambda *args, **more: image  # the build has its own checks and takes much longer
    document = compose.document

    def without_restart(*args: Any, **more: Any) -> Any:
        spec = document(*args, **more)
        for service in spec["services"].values():
            service["restart"] = "no"
        return spec

    compose.document = without_restart
    try:
        check()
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
    sys.exit(main(sys.argv[1]))
