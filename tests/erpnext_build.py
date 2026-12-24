"""A real ERPNext instance, made from an image in two parts and updated by pushes, and whether such an image has the
rights of one built in one part. For a side branch only, never merged: the workflow is the one of `main`, unchanged.

    ODOO_ROOT=<empty folder> uv run python tests/erpnext_build.py one-part|two-parts

two-parts: the instance. Its own app is in a repository on this machine, served over https with a certificate made here.
Everything goes through the panel's own code, from the start of an update after a push on: the update queue, the build,
the backup, the migration, the start. Not the panel's: how it hears of a push (that part is not written yet), the public
address, and the network filter of the build, which needs the panel's image.
one-part: the same apps built in two parts and in one, then every file compared.
"""

from __future__ import annotations

import contextlib
import http.server
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

os.environ |= {  # before the panel reads its settings
    "FRAPPE_ENABLED": "true",
    "FRAPPE_BUILD_NETWORK": "open",
    "FRAPPE_BUILD_IN_PARTS": "true",
    "FRAPPE_APP_ALLOWED_HOSTS": "127.0.0.1",
}

from sudoo import exposure, frameworks, triggers
from sudoo.config import Settings, settings
from sudoo.core import jobs
from sudoo.core.jobs import Job
from sudoo.engines import docker_build
from sudoo.frameworks.frappe import code, images
from sudoo.frameworks.frappe.apps import App
from sudoo.instances import backups, deploy_queue, gateway, operations, store

RELEASES = (
    App("frappe", "https://github.com/frappe/frappe", "v16.68.0", "1e59ebb8121933131de8bea83d58e8e6c80ac43b"),
    App("erpnext", "https://github.com/frappe/erpnext", "v16.64.0", "d22758970c61af330a666f1e2720eb8ed78750c4"),
)
COMMITS = (  # of payments, each a little newer than the one before
    "1978965f38b8a1f0ea30c5f5dfd1c37d4888afe3",
    "bdaeec602904408828552d946087ae87de9dbd79",
    "0d072d31e9e82ea9e42a8df02feebdf2c86cce45",
    "b51f7a9887e1182d114598f0b8ab3ff06150ca0e",
)
BENCH = "/home/frappe/frappe-bench"
MB = 1024**2


def docker(*args: str) -> str:
    done = subprocess.run(["docker", *args], capture_output=True, text=True, errors="replace")
    if done.returncode:
        raise SystemExit(f"docker {' '.join(args)}: {done.stderr[-1500:]}")
    return done.stdout


def say(*words: Any) -> None:
    print(time.strftime("%T"), *words, flush=True)


class Memory:
    """The most the builder took: `peak` with file cache, `needed` without what can be given back."""

    peak = needed = 0

    def look(self) -> None:
        found = docker_build.docker(
            "exec",
            docker_build.CONTAINER,
            "sh",
            "-c",
            "cd /sys/fs/cgroup && cat memory.peak memory.current memory.stat",
        )
        lines = found.stdout.split("\n")
        if found.returncode or not lines[0].isdigit():
            return  # no builder at this moment
        stat = dict(line.split(" ") for line in lines[2:] if line)
        self.peak = max(self.peak, int(lines[0]))
        self.needed = max(self.needed, int(lines[1]) - int(stat["inactive_file"]) - int(stat["active_file"]))


@contextlib.contextmanager
def watched() -> Iterator[Memory]:
    memory, ended = Memory(), threading.Event()

    def run() -> None:
        while not ended.wait(2):
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                memory.look()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    try:
        yield memory
    finally:
        ended.set()
        thread.join()


def inside(reference: str, *command: str) -> str:
    return docker("run", "--rm", "--network", "none", "--entrypoint", command[0], reference, *command[1:])


def check(reference: str) -> None:
    """That the image can be used."""
    say("apps:", inside(reference, "cat", f"{BENCH}/sites/apps.txt").split())
    inside(reference, f"{BENCH}/env/bin/python", "-c", "import frappe, erpnext, payments")
    assets = inside(reference, "cat", f"{BENCH}/assets/assets.json")
    say("pages of ERPNext and Frappe are there:", "erpnext" in assets and "frappe" in assets)
    inside(reference, "test", "-e", f"{BENCH}/assets/payments")


_LIST = """
import hashlib, os, stat, sys
for folder, _, names in os.walk("."):
    if "__pycache__" in folder or folder.startswith("./logs"):
        continue
    for path in sorted(os.path.join(folder, name) for name in names):
        found = os.lstat(path)
        if stat.S_ISLNK(found.st_mode):
            content = os.readlink(path)
        else:
            content = hashlib.sha256(open(path, "rb").read()).hexdigest()
        sys.stdout.write(f"{path}\\0{stat.filemode(found.st_mode)} {found.st_uid}:{found.st_gid} {content}\\n")
"""


def files(reference: str) -> dict[str, str]:
    """Every file of the bench with its rights, owner and content, except logs and what Python writes for itself."""
    listed = inside(reference, "sh", "-c", f"cd {BENCH} && python3 -c '{_LIST}'")
    return dict(line.split("\0", 1) for line in listed.splitlines())


def compare(parts: str, whole: str) -> dict[str, list[str]]:
    one, two = files(whole), files(parts)
    groups = {
        "only in one part": sorted(one.keys() - two.keys()),
        "only in two parts": sorted(two.keys() - one.keys()),
        "different content": sorted(p for p in one.keys() & two.keys() if one[p].split()[2:] != two[p].split()[2:]),
        "different rights or owner": sorted(
            p for p in one.keys() & two.keys() if one[p].split()[:2] != two[p].split()[:2]
        ),
    }
    say(f"COMPARED {len(one)} files in one part, {len(two)} in two")
    for what, paths in groups.items():
        say(f"COMPARED {what}: {len(paths)}")
        for path in paths[:60]:
            say("   ", path, one.get(path, "-")[:60], "|", two.get(path, "-")[:60])
    return groups


def build(settings: Settings, what: str, commit: str) -> str:
    apps = (*RELEASES, App("payments", "https://github.com/frappe/payments", "version-16", commit))
    job = Job("measure", "Build", "build", "system")
    before, started = shutil.disk_usage("/").free, time.monotonic()
    with watched() as memory:
        try:
            reference = images.ensure(job, code.recipe("16", settings), apps, settings)
        except BaseException:
            print("".join(job.log)[-20000:], flush=True)
            raise
    took, used = time.monotonic() - started, before - shutil.disk_usage("/").free
    log = "".join(job.log)
    print(log[-3000:], flush=True)
    say(
        f"RESULT {what}: {took:.0f} s; disk added {used / MB:.0f} MB; memory at most {memory.peak / MB:.0f} MB, "
        f"{memory.needed / MB:.0f} MB of it needed; steps from the cache {len(re.findall(r' CACHED', log))}"
    )
    listed = docker("system", "df", "-v", "--format", "{{range .Volumes}}{{.Name}} {{.Size}}{{println}}{{end}}")
    say("cache kept:", " ".join(line for line in listed.splitlines() if docker_build.BUILDER in line))
    print(docker("history", "--format", "{{.Size}}\t{{.CreatedBy}}", reference), flush=True)
    check(reference)
    return reference


def rights() -> None:
    def with_parts(parts: bool) -> Settings:
        return Settings(frappe_build_in_parts=parts, frappe_build_disk_gb=0)

    reference = build(with_parts(True), "in two parts", COMMITS[0])
    docker("tag", reference, "check:parts")
    docker("image", "rm", reference)  # it has the same name, whichever way it was built
    groups = compare("check:parts", build(with_parts(False), "in one part", COMMITS[0]))
    expect("no file has other rights or another owner", not groups["different rights or owner"])


# ------------------------------------------------------------------ an instance that is updated by pushes

NAME, PROJECT, SITE = "pushed", "sudoo-check-pushed", "site.internal"
failed: list[str] = []


def expect(what: str, ok: bool, more: Any = "") -> None:
    say("OK  " if ok else "FAIL", what, "" if ok else more)
    if not ok:
        failed.append(what)


class Link:
    """No gateway: the instance is asked on its own port, on this machine."""

    listen_host, https, client_ip_header = "127.0.0.1", False, None

    def panel_env(self) -> dict[str, str]:
        return {}

    def instance_ports(self) -> dict[str, str]:
        return {}

    def ensure(self, target: Any) -> None: ...

    def remove(self, target: Any) -> None: ...

    def address(self, target: Any) -> str:
        return "https://check.example.com"


class Repository(http.server.BaseHTTPRequestHandler):
    """git's own server program, behind https."""

    protocol_version = "HTTP/1.1"
    root = Path()

    def log_message(self, *args: Any) -> None: ...

    def _body(self) -> bytes:
        if self.headers.get("Transfer-Encoding", "") != "chunked":
            return self.rfile.read(int(self.headers.get("Content-Length") or 0))
        parts = []
        while size := int(self.rfile.readline().split(b";")[0], 16):
            parts.append(self.rfile.read(size))
            self.rfile.readline()
        self.rfile.readline()
        return b"".join(parts)

    def do_GET(self) -> None:
        path, _, query = self.path.partition("?")
        body = self._body()
        env = os.environ | {
            "GIT_PROJECT_ROOT": str(self.root), "GIT_HTTP_EXPORT_ALL": "1", "PATH_INFO": path, "QUERY_STRING": query,
            "REQUEST_METHOD": self.command, "CONTENT_TYPE": self.headers.get("Content-Type", ""),
            "CONTENT_LENGTH": str(len(body)), "HTTP_CONTENT_ENCODING": self.headers.get("Content-Encoding", ""),
            "GIT_PROTOCOL": self.headers.get("Git-Protocol", ""),
        }  # fmt: skip
        said = subprocess.run(["git", "http-backend"], input=body, capture_output=True, env=env).stdout
        head, _, content = said.partition(b"\r\n\r\n")
        headers = dict(line.split(": ", 1) for line in head.decode().split("\r\n") if ": " in line)
        self.send_response(int(headers.pop("Status", "200").split()[0]))
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    do_POST = do_GET


class Code:
    """The repository of the instance's own app: ERPNext's payments app, with commits of our own on top."""

    def __init__(self, folder: Path) -> None:
        self.work, bare = folder / "work", folder / "served" / "payments"
        self._git(folder, "clone", "-q", "https://github.com/frappe/payments", "work")
        self._git(self.work, "checkout", "-q", "-B", "main", COMMITS[0])
        self._git(folder, "init", "-q", "--bare", "-b", "main", str(bare))
        self._git(bare, "config", "uploadpack.allowAnySHA1InWant", "true")
        self._git(self.work, "remote", "set-url", "origin", str(bare))
        key, certificate, bundle = folder / "key.pem", folder / "certificate.pem", folder / "bundle.pem"
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=127.0.0.1",
             "-addext", "subjectAltName=IP:127.0.0.1", "-keyout", str(key), "-out", str(certificate)],
            check=True, capture_output=True,
        )  # fmt: skip
        bundle.write_bytes(Path("/etc/ssl/certs/ca-certificates.crt").read_bytes() + certificate.read_bytes())
        os.environ["GIT_SSL_CAINFO"] = str(bundle)
        Repository.root = bare.parent
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Repository)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(certificate, key)
        server.socket = context.wrap_socket(server.socket, server_side=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.url = f"https://127.0.0.1:{server.server_port}/payments"

    @staticmethod
    def _git(folder: Path, *words: str) -> str:
        identity = ("-c", "user.name=check", "-c", "user.email=check@example.com")
        done = subprocess.run(["git", "-C", str(folder), *identity, *words], capture_output=True, text=True)
        if done.returncode:
            raise SystemExit(f"git {' '.join(words)}: {done.stderr[-1500:]}")
        return done.stdout.strip()

    def push(self, message: str, change: Callable[[Path], None]) -> str:
        change(self.work)
        self._git(self.work, "add", "-A")
        self._git(self.work, "commit", "-q", "-m", message)
        self._git(self.work, "push", "-q", "origin", "main")
        return self._git(self.work, "rev-parse", "HEAD")


VERSION = """import frappe


@frappe.whitelist(allow_guest=True)
def version():
    return "VERSION"
"""
CHECK = """import json

import frappe


def after_migrate():
    from frappe.modules import patch_handler

    order = {
        "installed": frappe.get_installed_apps(),
        "file": frappe.get_all_apps(with_internal_apps=False),
        "hooks": frappe.get_hooks("app_name"),
        "patches": list(dict.fromkeys(
            line.split(".")[0] for line in patch_handler.get_all_patches()
            if line.startswith(("frappe.", "erpnext.", "payments."))
        )),
    }
    frappe.db.set_global("sudoo_check_order", json.dumps(order))
"""


def version(text: str) -> Callable[[Path], None]:
    def change(folder: Path) -> None:
        (folder / "payments/sudoo_version.py").write_text(VERSION.replace("VERSION", text))

    return change


def first(folder: Path) -> None:
    version("one")(folder)
    (folder / "payments/sudoo_check.py").write_text(CHECK)
    with (folder / "payments/hooks.py").open("a") as hooks:
        hooks.write('\nafter_migrate = ["payments.sudoo_check.after_migrate"]\n')


def patch(name: str, line: str) -> Callable[[Path], None]:
    def change(folder: Path) -> None:
        patches = folder / "payments/patches"
        patches.mkdir(exist_ok=True)
        (patches / "__init__.py").touch()
        (patches / f"{name}.py").write_text(f"import frappe\n\n\ndef execute():\n    {line}\n")
        with (folder / "payments/patches.txt").open("a") as listed:
            listed.write(f"\npayments.patches.{name}\n")

    return change


NOTE = 'frappe.get_doc({"doctype": "ToDo", "description": "%s"}).insert(ignore_permissions=True)'


def web() -> str:
    return f"{PROJECT}-web-1"


def curl(*words: str, text: str | None = None) -> str:
    port = store.read_env(NAME)["FRAPPE_PORT"]
    return subprocess.run(
        ["curl", "-sS", "-m", "5", *(one.replace("PORT", port) for one in words)],
        input=text, capture_output=True, text=True,
    ).stdout  # fmt: skip


def served() -> str:
    """The version visitors get; empty when nothing answers as it should."""
    found = re.search(r'"message":\s*"(\w+)"', curl("http://127.0.0.1:PORT/api/method/payments.sudoo_version.version"))
    return found[1] if found else ""


def sign_in(password: str, *more: str) -> str:
    return curl(*more, "-m", "30", "-o", "/dev/null", "-w", "%{http_code}", "--data-urlencode", "usr=Administrator",
                "--data-urlencode", "pwd@-", "http://127.0.0.1:PORT/api/method/login", text=password)  # fmt: skip


def signed_in(jar: str) -> bool:
    return "Administrator" in curl("-b", jar, "http://127.0.0.1:PORT/api/method/frappe.auth.get_logged_user")


def ask(code_: str) -> str:
    """What `code_` prints, run by the application itself."""
    text = f'import frappe, json\nfrappe.init(site="{SITE}"); frappe.connect(); frappe.set_user("Administrator")\n'
    ran = subprocess.run(
        ["docker", "exec", "-i", "-w", f"{BENCH}/sites", web(), "../env/bin/python", "-"],
        input=f"{text}{code_}\nfrappe.db.commit()\n", capture_output=True, text=True,
    )  # fmt: skip
    return ran.stdout.strip() or "ERR " + ran.stderr[-900:]


def data() -> dict[str, str]:
    """What people put into the instance, and what is the instance's own."""
    names = docker("exec", web(), "sh", "-c", f"cd sites/{SITE} && find . -name 'kept*' -type f | xargs sha256sum")
    config = json.loads(docker("exec", web(), "cat", f"sites/{SITE}/site_config.json"))
    return {
        "notes": ask('print(sorted(t.description for t in frappe.get_all("ToDo", ["description"])))'),
        "scheduler": ask('print(frappe.db.get_single_value("System Settings", "enable_scheduler"))'),
        "counts": ask('print(frappe.db.count("DocType"), frappe.db.count("User"), frappe.db.count("File"))'),
        "files": names,
        "key and database": f"{hash(config.get('encryption_key'))} {config.get('db_name')}",
    }


def containers() -> dict[str, str]:
    """Each running container of the instance: which it is, since when, from which image."""
    label = f"label=com.docker.compose.project={PROJECT}"
    names = docker("ps", "--filter", label, "--format", "{{.Names}}").split()
    return {one: docker("inspect", "-f", "{{.Id}} {{.State.StartedAt}} {{.Image}}", one).strip() for one in names}


class Visitor:
    """Asks for the version all the time: when the new one is there, and how long nothing answered."""

    def __init__(self) -> None:
        self.seen: list[tuple[float, str]] = []
        self.least = float("inf")
        self.ended = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self) -> None:
        while not self.ended.wait(0.5):
            self.seen.append((time.monotonic(), served()))
            found = re.search(r"MemAvailable:\s+(\d+)", Path("/proc/meminfo").read_text())
            self.least = min(self.least, int(found[1]) / 1024) if found else self.least

    def stop(self) -> None:
        self.ended.set()
        self.thread.join()

    def silent(self) -> float:
        """Seconds without an answer, from the last good one to the next."""
        total, since = 0.0, None
        good = self.seen[0][0]
        for at, answer in self.seen:
            if answer:
                total, since = total + (at - good if since else 0), None
                good = at
            else:
                since = since or at
        return total + (self.seen[-1][0] - good if since else 0)


def pushed(what: str, code_: Code, change: Callable[[Path], None], wait: bool = False) -> tuple[Job, Visitor, float]:
    """A push, and the update it starts, until it has ended. `wait`: there is no room for the build at first."""
    say(f"--- {what}")
    visitor, before = Visitor(), containers()
    commit = code_.push(what, change)
    began = time.monotonic()
    if wait:
        settings.frappe_update_disk_gb = 1000
    job, why = triggers.start_update(NAME, "push", {"build": "push", "commit": commit})
    if wait:
        shown = deploy_queue.queue_status(NAME) or {}
        say("waits:", shown.get("status"), shown.get("needed_bytes"), shown.get("free_bytes"))
        expect(
            "without room the update waits and says why", job is None and shown.get("reason") == "disk", (why, shown)
        )
        expect("it goes on waiting", deploy_queue.dispatch() == [], deploy_queue.queue_status(NAME))
        asked = Job(NAME, "Get latest code", "update", "check")
        try:
            operations.update_code(asked, NAME)
        except jobs.JobError as error:
            say("asked for by hand:", error, "|", error.hint)
            expect("asked for by hand it stops with the reason", "cannot be built now" in str(error), error)
        else:
            expect("asked for by hand it stops with the reason", False, "it was built")
        expect("nothing of the instance was touched", containers() == before)
        settings.frappe_update_disk_gb = 0
        began = time.monotonic()
        while not deploy_queue.dispatch() and time.monotonic() - began < 120:
            time.sleep(2)
        job = next((one for one in reversed(jobs.JOBS.values()) if one.instance == NAME), None)
    if job is None:
        raise SystemExit(f"the update did not start: {why} {deploy_queue.queue_status(NAME)}")
    while job.status in ("queued", "running"):
        time.sleep(0.5)
    time.sleep(3)
    visitor.stop()
    log = "".join(job.log)
    ends = [step["started"] for step in job.steps[1:]] + [time.time() - 3]
    for step, end in zip(job.steps, ends, strict=True):
        say(f"    {end - step['started']:.0f} s  {step['title']}")
    print(re.sub(r"(?m)^#\d+ .*\n", "", log)[-6000:], flush=True)
    if job.status == "failed":
        say("PEOPLE READ:", job.hint, "|", json.dumps(job.failure, default=str)[:3000])
    lasted = time.monotonic() - began - 3
    say(
        f"RESULT {what}: job {job.status} after {lasted:.0f} s; nothing answered for {visitor.silent():.0f} s; free "
        f"memory at least {visitor.least:.0f} MB; steps from the cache {len(re.findall(r' CACHED', log))}; "
        f"free disk {shutil.disk_usage('/').free / 1024**3:.0f} GB"
    )
    return job, visitor, began


def ready(what: str, visitor: Visitor, began: float, wanted: str) -> None:
    at = next((at for at, answer in visitor.seen if answer == wanted), None)
    expect(f"{what}: visitors get the new code", at is not None, visitor.seen[-1])
    if at is not None:
        say(f"RESULT {what}: from push to ready {at - began:.0f} s")


def updated(code_: Code) -> None:
    code_.push("first", first)
    settings.frappe_follow_default = "branches"
    apps = [{"name": app.name, "url": app.url, "ref": app.ref} for app in RELEASES]
    plan = {
        "name": NAME, "framework": "frappe", "version": "16", "stage": "staging", "repo": "", "branch": "",
        "ports": store.reserve_ports({}, port=frameworks.port_key({"FRAMEWORK": "frappe"})), "auto_update": True,
        "auto_upgrade": False, "auto_pause": False, "delete_after_days": 0, "created_by": "check",
        "apps": [*apps, {"name": "payments", "url": code_.url, "ref": "main"}],
    }  # fmt: skip
    job, began = Job(NAME, "Create", "create", "check"), time.monotonic()
    try:
        operations.create(job, plan)
    except BaseException:
        print("".join(job.log)[-15000:], flush=True)
        raise
    say(f"RESULT create, with the first build: {time.monotonic() - began:.0f} s")
    expect("it is updated by a push", store.read_env(NAME).get("AUTO_UPDATE") == "true")
    followed = [app["name"] for app in frameworks.of(NAME).followed(store.read_env(NAME))]
    expect("a push updates its own app only", followed == ["payments"], followed)
    password = store.admin_password(NAME)
    expect("it answers with the first version", served() == "one", served())
    expect("the administrator can sign in", sign_in(password) == "200")
    say("a note and a file:", ask(
        f"{NOTE % 'written before'}\n"
        'frappe.get_doc({"doctype": "File", "file_name": "kept.txt", "content": "kept", "is_private": 1}).insert()\n'
        'from frappe.utils.password import get_encryption_key; get_encryption_key(); print("ok")'
    ))  # fmt: skip
    # signed in before the first update, and still after each; without the second line only the newest two stay
    ask('frappe.db.set_single_value("System Settings", "enable_scheduler", 1)')
    ask('frappe.db.set_value("User", "Administrator", "simultaneous_sessions", 90)')
    jar = str(code_.work.parent / "cookies")
    sign_in(password, "-c", jar)
    expect("somebody is signed in", signed_in(jar), jar)
    services = set(containers())
    before = data()
    say(before)
    expect("the scheduler is on", before["scheduler"] == "1", before)
    expect("the note and the file are there", "written before" in before["notes"] and "kept" in before["files"])

    def as_before(what: str, now: dict[str, str] | None = None) -> None:
        now = now or data()
        expect(f"{what}: the data is kept", now == before, (before, now))
        expect(f"{what}: the same password signs in", sign_in(password) == "200")
        expect(f"{what}: who was signed in still is", signed_in(jar))
        expect(f"{what}: every part of it runs", set(containers()) == services, (services, set(containers())))

    image = store.read_env(NAME)["FRAPPE_IMAGE"]
    was = containers()
    job, visitor, began = pushed("code only, after waiting for room", code_, version("two"), wait=True)
    expect("it was updated", job.status == "success", job.status)
    ready("code only", visitor, began, "two")
    expect("no migration was needed", "Migrating the data to the new code" not in [step["title"] for step in job.steps])
    expect("another image runs", store.read_env(NAME)["FRAPPE_IMAGE"] != image and containers()[web()] != was[web()])
    as_before("code only")

    def migrating(folder: Path) -> None:
        version("three")(folder)
        patch("sudoo_note", NOTE % "written by the migration")(folder)

    kept = {one["file"] for one in backups.of_instance(NAME)}
    job, visitor, began = pushed("with a migration", code_, migrating)
    expect("it was updated and migrated", job.status == "success", job.status)
    ready("with a migration", visitor, began, "three")
    new = [one["kind"] for one in backups.of_instance(NAME) if one["file"] not in kept]
    expect("a backup was made first", "before-update" in new, new)
    now = data()
    expect("the migration ran once", now["notes"].count("written by the migration") == 1, now["notes"])
    before["notes"] = now["notes"]
    expect("what was written before is still there", "written before" in now["notes"])
    as_before("with a migration", now)
    site, turned = ["frappe", "erpnext", "payments"], ["payments", "erpnext", "frappe"]
    listed = docker("run", "--rm", "--entrypoint", "cat", store.read_env(NAME)["FRAPPE_IMAGE"], "sites/apps.txt")
    running = docker("exec", web(), "cat", "sites/apps.txt")
    say("ORDER of apps.txt: in the image", listed.split(), "| in the instance", running.split())
    say("ORDER while the update migrated:", ask('print(frappe.db.get_global("sudoo_check_order"))'))
    # apps.txt the other way round, and a migration: what would follow it is turned round too
    write = 'printf "%s\\n" "$@" > sites/apps.txt'
    docker("exec", web(), "sh", "-c", write, "-", *turned)
    docker("exec", web(), "bench", "--site", SITE, "migrate")
    order = json.loads(ask('print(frappe.db.get_global("sudoo_check_order"))'))
    docker("exec", web(), "sh", "-c", write, "-", *running.split())
    say("ORDER while it migrated with apps.txt turned round:", order)
    expect("the migration saw apps.txt turned round", order["file"] == ["frappe", "payments", "erpnext"], order["file"])
    for what in ("installed", "hooks", "patches"):
        expect(f"{what}: the order of the site's own list", order[what] == site, order[what])

    def broken(folder: Path) -> None:
        version("broken")(folder)
        project = folder / "pyproject.toml"
        text = project.read_text()
        assert "dependencies = [" in text
        project.write_text(text.replace("dependencies = [", 'dependencies = [\n    "sudoo-no-such-package==9.9",', 1))

    env, was = store.read_env(NAME), containers()
    job, visitor, _ = pushed("a push that fails to build", code_, broken)
    expect("the job failed", job.status == "failed", job.status)
    expect("the instance's containers ran on, none was started again", containers() == was, (was, containers()))
    expect("its settings and its image are the same", store.read_env(NAME) == env)
    answers = {answer for _, answer in visitor.seen}
    expect("visitors got the version from before all the time", answers == {"three"}, answers)
    as_before("a failed build")

    def bad_migration(folder: Path) -> None:
        code_._git(folder, "checkout", "-q", "HEAD~1", "--", "pyproject.toml")
        version("bad")(folder)
        patch("sudoo_bad", f'{NOTE % "half done"}; frappe.db.commit(); raise ValueError("made to fail")')(folder)

    job, visitor, _ = pushed("a push whose migration fails", code_, bad_migration)
    expect("the job failed", job.status == "failed", job.status)
    expect("the version from before is back", served() == "three" and store.read_env(NAME) == env, served())
    as_before("a failed migration")

    def fixed(folder: Path) -> None:
        version("four")(folder)
        (folder / "payments/patches/sudoo_bad.py").write_text("def execute():\n    pass\n")

    job, visitor, began = pushed("the push that repairs it", code_, fixed)
    expect("it was updated", job.status == "success", job.status)
    ready("the repair", visitor, began, "four")
    as_before("the repair")
    print(docker("images", "--format", "{{.Repository}}:{{.Tag}} {{.Size}} {{.CreatedSince}}"), flush=True)
    print(docker("ps", "-a", "--format", "{{.Names}} {{.Status}}"), flush=True)


def instance() -> None:
    exposure.provider = lambda: Link()
    gateway.add = gateway.remove = lambda *args, **more: None
    operations.managed_names.wake = lambda: None
    store.project = lambda name: PROJECT
    kind = type(frameworks.named("frappe"))
    kind.new_code = kind.pushed_code  # what the part that hears of a push will ask for: the followed apps only
    folder = Path(tempfile.mkdtemp(prefix="check-"))
    try:
        updated(Code(folder))
    except BaseException as error:  # noqa: BLE001 - said below, with what the containers wrote
        failed.append(repr(error))
        for name in containers():
            said = subprocess.run(["docker", "logs", "--tail", "40", name], capture_output=True, text=True)
            print(f"---- {name}\n{(said.stdout + said.stderr)[-3000:]}", flush=True)


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("one-part", "two-parts"):
        raise SystemExit(__doc__)
    if sys.argv[1] == "one-part":
        rights()
    else:
        instance()
    print(docker("system", "df"), flush=True)
    say("RESULT", f"failed: {failed}" if failed else "all passed")
    sys.exit(1 if failed else 0)
