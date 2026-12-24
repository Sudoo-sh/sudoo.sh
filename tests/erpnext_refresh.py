"""Copies of production made by 3.17.0 with an open network, after the panel's start with the code of this branch, on
real ERPNext instances. For the branch check/erpnext-copy-network only.

Started by .github/workflows/erpnext.yml with an empty ODOO_ROOT and Docker. The instances are made by the panel of
3.17.0 itself (its source, in a process of its own); then this branch's panel starts.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import sudoo
from sudoo import exposure, frameworks
from sudoo.core.jobs import JOBS, Job
from sudoo.engines import compose
from sudoo.frameworks.frappe import images
from sudoo.instances import gateway, integrity, operations, store

RELEASE = "000328b1e53ec3336a169c6f2cba77fbaaa15bf2"  # 3.17.0
LIVE, AWAKE, ASLEEP = "live", "awake", "asleep"
PROJECTS = {name: f"sudoo-check-{name}" for name in (LIVE, AWAKE, ASLEEP)}
APPS = {"frappe": "v16.68.0", "erpnext": "v16.64.0", "payments": "v16.0.1"}
SITE, BENCH = "site.internal", "/home/frappe/frappe-bench/sites"
KEPT = f"{BENCH}/{SITE}/private/files/check.txt"
BY_NAME, BY_ADDRESS = "https://github.com", "https://1.1.1.1"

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
    say("OK  " if ok else "FAIL", what, more)
    if not ok:
        failed.append(what)


def do(title: str, action: Callable[..., Any], name: str, *args: Any) -> None:
    job, began = Job(name, title, title, "check"), time.time()
    try:
        action(job, *args)
    except BaseException as error:
        say("FAILED", title, repr(error), getattr(error, "hint", ""))
        raise
    say(f"== {title}: {time.time() - began:.0f} s")


def web(name: str) -> str:
    return f"{PROJECTS[name]}-web-1"


def inside(name: str, code: str) -> str:
    """What `code` prints, run by the application itself."""
    text = (
        f'import frappe, time\nfrappe.init(site="{SITE}"); frappe.connect(); frappe.set_user("Administrator")\n'
        f"{code}\nfrappe.db.commit()\n"
    )
    ran = docker("exec", "-i", "-w", BENCH, web(name), "../env/bin/python", "-", input=text)
    return ran.stdout.strip() or "ERR " + ran.stderr[-600:]


def note(name: str, text: str) -> None:
    inside(name, f'frappe.get_doc({{"doctype":"ToDo","description":"{text}"}}).insert(); print("ok")')


def content(name: str) -> str:
    """The records, the number of all rows that count, and a file."""
    records = inside(
        name,
        'print(sorted(t.description for t in frappe.get_all("ToDo", ["description"])), '
        '[frappe.db.count(d) for d in ("DocType", "User", "Item", "Account", "Custom Field", "Property Setter")])',
    )
    return records + " " + docker("exec", web(name), "cat", KEPT).stdout.strip()


def request(name: str, address: str) -> tuple[bool, str]:
    """Whether the application's container gets an answer from `address`, and what curl says."""
    ran = docker("exec", web(name), "curl", "-sS", "-m", "15", "-o", "/dev/null", "-w", "HTTP %{http_code}", address)
    return ran.returncode == 0, (ran.stdout + " " + ran.stderr).strip()


def reaches(name: str, wanted: bool, when: str) -> None:
    for how, address in (("by name", BY_NAME), ("by IP", BY_ADDRESS)):
        answered, said = request(name, address)
        expect(f"{when}: {name} {'reaches' if wanted else 'does not reach'} outside {how}", answered is wanted, said)


def works(name: str) -> None:
    port, password = store.read_env(name)["FRAPPE_PORT"], store.admin_password(name)
    status = subprocess.run(
        ["curl", "-sS", "-m", "30", "-o", "/dev/null", "-w", "%{http_code}",
         "--data-urlencode", "usr=Administrator", "--data-urlencode", "pwd@-",
         f"http://127.0.0.1:{port}/api/method/login"],
        input=password, capture_output=True, text=True,
    ).stdout  # fmt: skip
    expect(f"{name} answers on its own address and signs its administrator in", status == "200", status)
    cache = inside(name, 'frappe.cache().set_value("check", "7"); print(frappe.cache().get_value("check"))')
    expect(f"{name}: the cache works", cache == "7", cache)
    queue = inside(
        name,
        'job = frappe.enqueue("frappe.ping", queue="short")\n'
        "for _ in range(60):\n"
        "    status = str(getattr(job.get_status(), 'value', job.get_status()))\n"
        "    if status in ('finished', 'failed'): break\n"
        "    time.sleep(1)\n"
        "print(status)",
    )
    expect(f"{name}: a job from the queue was run by a worker", queue == "finished", queue)


def containers(name: str) -> list[str]:
    """Id, start and network ids of every container of the instance."""
    ids = docker("ps", "-aq", "--no-trunc", "--filter", f"label=com.docker.compose.project={PROJECTS[name]}").stdout
    form = "{{.Name}} {{.Id}} {{.State.StartedAt}} {{range .NetworkSettings.Networks}}{{.NetworkID}} {{end}}"
    return sorted(docker("inspect", "--format", form, *ids.split()).stdout.split("\n"))


def networks(name: str) -> list[str]:
    form = "{{.Name}} {{.ID}} internal={{.Internal}}"
    label = f"label=com.docker.compose.project={PROJECTS[name]}"
    return sorted(docker("network", "ls", "--no-trunc", "--filter", label, "--format", form).stdout.splitlines())


def is_open(name: str) -> bool:
    return any("_instance " in one and one.endswith("internal=false") for one in networks(name))


def plan_of(name: str, **more: Any) -> dict[str, Any]:
    ports = store.reserve_ports({}, port=frameworks.port_key({"FRAMEWORK": "frappe"}))
    apps = [{"name": app, "url": f"https://github.com/frappe/{app}", "ref": ref} for app, ref in APPS.items()]
    return {
        "name": name, "framework": "frappe", "version": "16", "stage": "production", "ports": ports, "repo": "",
        "branch": "", "auto_update": False, "auto_upgrade": False, "auto_pause": False, "delete_after_days": 0,
        "created_by": "check", "apps": apps, **more,
    }  # fmt: skip


def as_the_release(facts: Path) -> None:
    """In the process with the code of 3.17.0: production, two development copies, one of them asleep."""
    do("create production", operations.create, LIVE, plan_of(LIVE))
    note(LIVE, "from production")
    apps = frameworks.of(LIVE).apps_of(store.read_env(LIVE))
    known = {}
    for name in (AWAKE, ASLEEP):
        do(f"copy {name}", operations.create, name, plan_of(name, stage="development", copy_of=LIVE, apps=apps))
        note(name, f"only in {name}")
        docker("exec", web(name), "sh", "-c", f"echo file of {name} > {KEPT}")
        known[name] = content(name)
        expect(f"{name} has production's record, its own and its file",
               all(part in known[name] for part in ("from production", f"only in {name}", f"file of {name}")),
               known[name])  # fmt: skip
        expect(f"3.17.0 gave {name} an open network", is_open(name), networks(name))
        reaches(name, True, "3.17.0")
    do("pause a copy", operations.pause, ASLEEP, ASLEEP)
    # the source is an instance that is no copy; as a development one it differs from the copies in that alone
    store.update_env(LIVE, STAGE="development")
    do("restart what was production, as development", operations.restart, LIVE, LIVE)
    facts.write_text(json.dumps(known))


def as_this_branch(known: dict[str, str]) -> None:
    from sudoo import background
    from sudoo.core import resilience
    from sudoo.instances import built_code, monitor

    before = {name: containers(name) for name in PROJECTS}
    their_networks = {name: networks(name) for name in PROJECTS}
    expect(
        "no copy: nothing counts as changed under the new code",
        integrity.findings(LIVE) == [],
        integrity.findings(LIVE),
    )
    reaches(AWAKE, True, "before the panel's start")

    # the panel's own start, with two of its threads: the monitor, and what closes the copies. The others (updates,
    # marketplace, backups, addresses) would call other services from here
    started, real = [], resilience.start_thread

    def start_thread(name: str, fn: Callable[[], object]) -> Any:
        if name == "copies" or fn is monitor.run_forever:
            started.append(name)
            return real(name, fn)
        return None

    resilience.start_thread = start_thread
    resilience.attempt = lambda *args, **more: None
    say("== the panel starts, with", sudoo.__file__)
    background.start()
    expect("the panel's start looks at the copies", "copies" in started, started)

    def closing() -> list[Job]:
        return [job for job in JOBS.values() if job.action == built_code.CLOSE_COPY]

    until = time.time() + 900
    while time.time() < until and not (closing() and all(job.finished for job in closing())):
        time.sleep(2)
    time.sleep(15)  # nothing else may follow
    done = [(job.instance, job.status) for job in closing()]
    expect("one job, for the copy that ran, and it worked", done == [(AWAKE, "success")], done)
    for job in closing():
        if job.status != "success":
            print("".join(job.log), flush=True)

    expect("its network is closed", not is_open(AWAKE), networks(AWAKE))
    reaches(AWAKE, False, "after the panel's start")
    works(AWAKE)
    expect("its data is still there", content(AWAKE) == known[AWAKE], content(AWAKE))
    expect("nothing of it counts as changed", integrity.findings(AWAKE) == [], integrity.findings(AWAKE))

    expect("no copy: the same containers, never started again", containers(LIVE) == before[LIVE], before[LIVE])
    expect("no copy: the same network", networks(LIVE) == their_networks[LIVE], networks(LIVE))
    reaches(LIVE, True, "after the panel's start")

    expect("the sleeping copy was left asleep", containers(ASLEEP) == before[ASLEEP], networks(ASLEEP))
    do("wake the sleeping copy", operations.wake, ASLEEP, ASLEEP)
    expect("awake, its network is closed", not is_open(ASLEEP), networks(ASLEEP))
    reaches(ASLEEP, False, "after waking")
    works(ASLEEP)
    expect("the data of the woken copy is still there", content(ASLEEP) == known[ASLEEP], content(ASLEEP))

    do("restart what is no copy", operations.restart, LIVE, LIVE)
    expect("no copy: a restart keeps its network", networks(LIVE) == their_networks[LIVE], networks(LIVE))
    same = [one.split()[1] for one in containers(LIVE) if one] == [one.split()[1] for one in before[LIVE] if one]
    expect("no copy: a restart keeps its containers", same, containers(LIVE))


def prepare(image: str) -> None:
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


def main(image: str, facts: str = "") -> int:
    prepare(image)
    if facts:
        say("the panel of 3.17.0:", sudoo.__file__)
        expect("this is the code of 3.17.0", not Path(sudoo.__file__).with_name("frameworks").joinpath("copies.py")
               .read_text().count("COPY_OF"))  # fmt: skip
        as_the_release(Path(facts))
        return 1 if failed else 0
    try:
        with tempfile.TemporaryDirectory() as folder:
            source, facts_file = Path(folder) / "release", Path(folder) / "facts.json"
            for command in (
                ["fetch", "-q", "--depth", "1", "origin", RELEASE],
                ["worktree", "add", "-q", str(source), RELEASE],
            ):
                subprocess.run(["git", *command], check=True)
            made = subprocess.run(
                [sys.executable, __file__, image, str(facts_file)],
                env=os.environ | {"PYTHONPATH": str(source / "src")},
            )
            expect("the instances of 3.17.0 were made", made.returncode == 0, made.returncode)
            as_this_branch(json.loads(facts_file.read_text()))
    except BaseException as error:  # noqa: BLE001 - said below
        failed.append(repr(error))
    if failed:
        for project in PROJECTS.values():
            names = docker(
                "ps", "-a", "--filter", f"label=com.docker.compose.project={project}", "--format", "{{.Names}}"
            )
            for name in names.stdout.split():
                said = docker("logs", "--tail", "25", name)
                print(f"---- {name}\n{(said.stdout + said.stderr)[-2000:]}", flush=True)
    say("RESULT", f"failed: {failed}" if failed else "all passed")
    return 1 if failed else 0


if __name__ == "__main__":
    code = main(*sys.argv[1:])
    sys.stdout.flush()
    os._exit(code)  # the panel's threads run on
