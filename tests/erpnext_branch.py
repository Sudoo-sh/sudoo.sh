"""A staging copy of a branch, on real ERPNext instances: production's data comes first, then the migration of the
branch's own code while the copy is still closed, then the check that everything is off. A migration that fails must
leave the copy off with its mark, whoever asks, and the next refresh must finish it.

Not a test file: started by hand, with an empty ODOO_ROOT and Docker:

    ODOO_ROOT=<empty folder> FRAPPE_ENABLED=true uv run python -m tests.erpnext_branch <image with the payments app>

The payments app plays the project's app. Its branch "staging" gets three made-up commits, each the given image with
patches added: one that changes data and switches things on, one that changes data and then fails, and one that repairs
it. Everything goes through the panel's own operations. Replaced are the build of the images, by these, and what GitHub
says the branch is at. The helpers are those of erpnext_refresh.py.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import tests.erpnext_refresh as real  # first: it says how the panel is set up
from tests.erpnext_refresh import COPY, DEV, LIVE, MARK, docker, expect, inside, note, notes, say, sql

from sudoo import projects
from sudoo.core import jobs
from sudoo.core.jobs import JobError
from sudoo.core.state import STATE
from sudoo.frameworks.frappe import code, images
from sudoo.instances import built_code, gateway, integrity, monitor, operations, store
from sudoo.projects import repository_app

BRANCH, APP = "staging", "payments"
real.APPS[APP] = "main"  # production runs the branch "main" of the project's app, at the commit in the image
COMMITS = {"start": "1978965f38b8a1f0ea30c5f5dfd1c37d4888afe3", "good": "a" * 40, "bad": "b" * 40, "repaired": "c" * 40}
at = {"main": "start", BRANCH: "good"}  # the commit each branch is at now

HELPERS = """
import socket, urllib.request
import frappe

def outside():
    for address in ("https://1.1.1.1", "https://github.com"):
        try:
            urllib.request.urlopen(address, timeout=8)
            return "reached"
        except urllib.error.HTTPError:
            return "reached"
        except OSError:
            pass
    return "closed"

def add(text):
    for name, held in frappe.get_all("ToDo", fields=["name", "description"], as_list=True):
        frappe.db.set_value("ToDo", name, "description", held + text)

def say(text):
    frappe.get_doc({"doctype": "ToDo", "description": text}).insert()
"""
GOOD = """
from payments.check_patches import *

def execute():
    add(" (branch)")
    before, way = frappe.db.count("Webhook", {"enabled": 1}), outside()
    frappe.db.sql("UPDATE `tabWebhook` SET enabled=1")
    frappe.db.sql("UPDATE `tabEmail Account` SET enable_outgoing=1, enable_incoming=1")
    from frappe.utils.password import set_encrypted_password
    set_encrypted_password("Email Account", "live", "of the branch", "password")
    after = frappe.db.count("Webhook", {"enabled": 1})
    say(f"patch: outside {way}, webhooks on {before} then {'some' if after else after}")
"""
BAD = """
from payments.check_patches import *

def execute():
    add(" (half)")
    frappe.db.sql_ddl("ALTER TABLE `tabToDo` ADD COLUMN half INT")
    frappe.db.commit()
    raise Exception("this patch was made to fail")
"""
REPAIRED = """
from payments.check_patches import *

def execute():
    add(" (repaired)")
"""
PATCHED = "patch: outside closed, webhooks on 0 then some"
GOOD_NOTES = [PATCHED, "production 1 (branch)", "production 2 (branch)"]
REPAIRED_NOTES = [f"{text} (repaired)" for text in GOOD_NOTES]


def image_of(commit: str) -> str:
    return f"sudoo-check-branch:{commit}"


def make_images(given: str) -> None:
    for commit, patches in {
        "good": {"first": GOOD},
        "bad": {"first": GOOD, "second": BAD},
        "repaired": {"first": GOOD, "second": REPAIRED},
    }.items():
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary) / "check_patches"
            folder.mkdir()
            (folder / "__init__.py").write_text(HELPERS)
            for name, text in patches.items():
                (folder / f"{name}.py").write_text(text)
            listed = "".join(f"payments.check_patches.{name}\n" for name in patches)
            (Path(temporary) / "patches.txt").write_text(f"[pre_model_sync]\n\n[post_model_sync]\n{listed}")
            (Path(temporary) / "Dockerfile").write_text(
                f"FROM {given}\nCOPY --chown=frappe:frappe check_patches apps/payments/payments/check_patches\n"
                "COPY --chown=frappe:frappe patches.txt apps/payments/payments/patches.txt\n"
            )
            subprocess.run(["docker", "build", "-q", "-t", image_of(commit), temporary], check=True)


def play_the_branch(given: str) -> None:
    """The branch is where `at` says, and the image of each of its commits is there."""
    of_commit = {value: name for name, value in COMMITS.items()}
    asked = code._commit_of

    def commit_of(app: Any, settings: Any) -> str:
        return COMMITS[at[app.ref]] if app.name == APP else asked(app, settings)

    def ensure(job: Any, recipe: Any, apps: Iterable[Any], *args: Any, **more: Any) -> str:
        commit = next(of_commit[app.commit] for app in apps if app.commit in of_commit)
        return given if commit == "start" else image_of(commit)

    code._commit_of = commit_of
    images.ensure = ensure  # type: ignore[assignment]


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


def do(title: str, action: Callable[..., Any], name: str, *args: Any) -> None:
    real.do(title, busy(action), name, *args)


migrated: list[tuple[str, set[str], str]] = []  # at each migration: the instance, its services that ran, its mark


def watch_migrations() -> None:
    run_once = built_code.run_once

    def watched(job: Any, name: str, service: str, step: Any, timeout: float) -> None:
        if "migrate" in step.command:
            migrated.append((name, real.services_of(name), store.read_env(name)["FRAPPE_COPYING"]))
        run_once(job, name, service, step, timeout)

    built_code.run_once = watched


@contextmanager
def visits() -> Iterator[list[str]]:
    """The instances a visit wanted to start."""
    woken: list[str] = []
    before = gateway._wake
    gateway._wake = lambda name: woken.append(name)  # type: ignore[assignment, func-returns-value, return-value]
    try:
        yield woken
    finally:
        gateway._wake = before


def listed(name: str) -> list[str]:
    found = inside(name, 'print("|".join(sorted(t.description for t in frappe.get_all("ToDo", ["description"]))))')
    return found.split("|")


def on_the_branch(name: str, commit: str, when: str) -> None:
    env = store.read_env(name)
    app = next(one for one in code.from_env(env) if one.name == APP)
    expect(f"{when}: it has the branch's code", (app.ref, app.commit) == (BRANCH, COMMITS[commit]), app)
    used = docker("inspect", "-f", "{{.Config.Image}}", real.web(name)).stdout.strip()
    expect(f"{when}: its application runs that image", used == image_of(commit), used)
    expect(f"{when}: it is that project's instance of the branch", env["GIT_BRANCH"] == BRANCH
           and repository_app.of_instance(name) is not None)  # fmt: skip


def plan(name: str, project: str) -> dict[str, Any]:
    """As the project page asks for an instance of a staging branch."""
    return real.plan_of(name, stage="staging", copy_of=LIVE, apps=[], project=project, branch=BRANCH, app=APP)


def fails(title: str, action: Any, name: str, *args: Any) -> None:
    job = real.job_on(name, title)
    began = time.time()
    try:
        busy(action)(job, *args)
    except JobError as error:
        say(f"== {title}: failed after {time.time() - began:.0f} s: {error} | {error.hint}")
        expect(f"{title}: says it was the branch's migration", "taken to the code of the branch" in str(error), error)
        expect(f"{title}: says that production is as it was", "Production was not changed" in str(error.hint))
        said = "".join(job.log)
        expect(f"{title}: the log says why", "this patch was made to fail" in said, said[-1500:])
    else:
        expect(f"{title}: it was made to fail", False, "it worked")


def stays_off(when: str) -> None:
    expect(f"{when}: nothing of it runs", not real.running(COPY), real.running(COPY))
    expect(f"{when}: it has its mark", store.read_env(COPY)["FRAPPE_COPYING"] == LIVE and integrity.unfinished(COPY))
    expect(f"{when}: it is not off because somebody switched it off", not STATE.get(COPY).get("switched_off"))
    with visits() as woken:
        answers = {gateway.wake_decision(COPY)[0] for _ in range(3)}
        expect(f"{when}: a visit is told that it is off and starts nothing", answers == {"off"} and not woken,
               (answers, woken))  # fmt: skip
        held = real.kept(COPY)
        expect(f"{when}: what it held before is kept", len(held) == 1, held)
        for what, action in (
            ("start", operations.wake), ("restart", operations.restart), ("backup", operations.backup),
            ("rollback", operations.rollback), ("restore", lambda job, name: operations.restore(job, name, held[0])),
        ):  # fmt: skip
            real.refused(what, action)
        began, seen = time.time(), set[str]()
        while time.time() - began < 70:  # the panel looks at every instance each 20 seconds
            seen |= real.services_of(COPY)
            time.sleep(2)
        expect(f"{when}: nothing was started in 70 seconds", not seen and not woken, (seen, woken))
    expect(f"{when}: it still has its mark", integrity.unfinished(COPY))


def check(given: str) -> None:
    make_images(given)
    play_the_branch(given)
    watch_migrations()
    threading.Thread(target=monitor.run_forever, daemon=True).start()

    do("create production", operations.create, LIVE, real.plan_of(LIVE))
    card = MARK + os.urandom(8).hex()
    saved = inside(
        LIVE,
        'd = frappe.get_doc({"doctype": "Stripe Settings", "gateway_name": "Check", '
        f'"publishable_key": "{MARK}public", "secret_key": "{card}"}})\n'
        'd.flags.ignore_mandatory = True; d.insert(); print("ok")',
    )
    expect("a payment gateway with a secret", saved == "ok", saved)
    note(LIVE, "production 1")
    note(LIVE, "production 2")
    key = real.encryption_key(LIVE)
    assert key
    # quiet first: nothing of production may act on what is switched on in it now
    services = docker("ps", "--filter", f"label=com.docker.compose.project={real.PROJECTS[LIVE]}", "--format",
                      "{{.Names}}").stdout.split()  # fmt: skip
    docker("stop", *[one for one in services if not one.endswith(("-db-1", "-cache-1", "-queue-1"))])
    real.find_database(LIVE)
    real.switch_everything_on(LIVE)
    before = real.left_on(LIVE)
    for step, counts in before.items():
        expect(f"production has it on: {step}", bool(counts) and all(counts), counts)
    hidden = {"the secret": card, "production's encryption key": key}
    do("pause production", operations.pause, LIVE, LIVE)
    data, files = real.dump_of_paused(LIVE), real.files_of(LIVE)

    others = [app for app in real.plan_of(LIVE)["apps"] if app["name"] != APP]
    project = projects.create(
        repository="acme/payments", origin="linked", user="check", framework="frappe",
        code={"app": APP, "supports": [], "version": "16", "apps": others},
    )  # fmt: skip
    store.update_env(LIVE, PROJECT=project["id"], GIT_BRANCH="main")

    say("---- a branch whose migration changes data")
    do("staging copy of the branch", operations.create, COPY, plan(COPY, project["id"]))
    expect("it has production's data, changed by the branch", listed(COPY) == GOOD_NOTES, listed(COPY))
    on_the_branch(COPY, "good", "a new copy")
    real.must_be_safe(before, hidden)
    real.reaches(COPY, False, "a new copy")
    expect("it answers", real.sign_in(COPY, store.admin_password(COPY)) == "200")
    note(COPY, "only in the copy")

    say("---- a branch whose migration fails")
    at[BRANCH] = "bad"
    fails("refresh with a migration that fails", built_code.refresh, COPY, COPY)
    stays_off("after the migration failed")

    say("---- the next try")
    at[BRANCH] = "repaired"
    do("refresh with the repaired branch", built_code.refresh, COPY, COPY)
    expect("it has production's data and nothing of the failed try", listed(COPY) == REPAIRED_NOTES, listed(COPY))
    real.find_database(COPY)
    expect("no column of the failed try is left", not sql(COPY, "SHOW COLUMNS FROM tabToDo LIKE 'half';"))
    on_the_branch(COPY, "repaired", "after the next try")
    real.must_be_safe(before, hidden)
    real.reaches(COPY, False, "after the next try")
    expect("after the next try: it answers", real.sign_in(COPY, store.admin_password(COPY)) == "200")

    do("go back to what the copy held before", operations.rollback, COPY, COPY)
    expect("its own record is back", "only in the copy" in listed(COPY) and set(GOOD_NOTES) < set(listed(COPY)),
           notes(COPY))  # fmt: skip
    on_the_branch(COPY, "good", "after going back")
    real.must_be_safe(before, hidden)

    say("---- a new copy whose migration fails")
    at[BRANCH] = "bad"
    fails("create with a migration that fails", operations.create, DEV, plan(DEV, project["id"]))
    expect("nothing of it is left", not store.exists(DEV) and not real.containers(DEV), real.containers(DEV))

    say("    migrations:", migrated)
    done = [name for name, _, _ in migrated]
    expect("the branch's migration ran each time", done == [COPY, COPY, COPY, DEV], done)
    expect("only what holds the data ran beside it, and the copy had its mark",
           all(ran and ran <= real.DATA and mark == LIVE for _, ran, mark in migrated), migrated)  # fmt: skip
    expect("production's data is the same to the byte", real.dump_of_paused(LIVE) == data)
    now = real.files_of(LIVE)
    expect("production's files are the same", now == files, real.changed(files, now))
    said = "".join("".join(log) for log in real.logs)
    passwords = (store.admin_password(LIVE), store.admin_password(COPY))
    expect("no secret in the logs of the jobs", not any(value in said for value in (*passwords, *hidden.values())))
    do("delete the copy", operations.delete, COPY, COPY, False, True)
    do("delete production", operations.delete, LIVE, LIVE, False, True)


if __name__ == "__main__":
    real.check = check
    code_ = real.main(sys.argv[1])
    sys.stdout.flush()
    os._exit(code_)  # the panel's threads run on
