"""How long the image of an ERPNext instance takes, first and again after one small commit in one app that follows a
branch, how much disk it adds and how much memory the builder needs.

Not a test file: started by hand (.github/workflows/erpnext-build.yml), with an empty ODOO_ROOT and Docker:

    ODOO_ROOT=<empty folder> uv run python tests/erpnext_build.py one-part|two-parts

It is the panel's own build, with its own limits. The network filter is off: it needs the panel's image, and does not
change what is built. Each way needs a server of its own, because they would share the builder's cache.
"""

from __future__ import annotations

import contextlib
import hashlib
import re
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from typing import Any

from sudoo.config import Settings
from sudoo.core.jobs import Job
from sudoo.engines import docker_build
from sudoo.frameworks.frappe import code, images
from sudoo.frameworks.frappe.apps import App

RELEASES = (
    App("frappe", "https://github.com/frappe/frappe", "v16.68.0", "1e59ebb8121933131de8bea83d58e8e6c80ac43b"),
    App("erpnext", "https://github.com/frappe/erpnext", "v16.64.0", "d22758970c61af330a666f1e2720eb8ed78750c4"),
)
COMMITS = {
    "first": "1978965f38b8a1f0ea30c5f5dfd1c37d4888afe3",
    "one commit later": "bdaeec602904408828552d946087ae87de9dbd79",
}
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
    """What the image has, in a few words that are the same for both ways."""
    say("apps:", inside(reference, "cat", f"{BENCH}/sites/apps.txt").split())
    packages = inside(
        reference, "sh", "-c", f"ls -d {BENCH}/env/lib/python*/site-packages/*.dist-info | xargs -n1 basename"
    )
    say("packages:", len(packages.split()), hashlib.sha256(packages.encode()).hexdigest()[:12])
    listed = inside(reference, "sh", "-c", f"cd {BENCH} && find . ! -path '*/__pycache__*' ! -path './logs/*' | sort")
    # the names of built files hold a hash of their content
    names = re.sub(r"\.[A-Z0-9]{8}\.", ".HASH.", listed)
    say("files:", len(names.splitlines()), hashlib.sha256(names.encode()).hexdigest()[:12])
    for folder, count in sorted(_folders(names).items()):
        say(f"  {folder}: {count}")
    inside(reference, f"{BENCH}/env/bin/python", "-c", "import frappe, erpnext, payments")
    assets = inside(reference, "cat", f"{BENCH}/assets/assets.json")
    say("pages of the app are there:", "payments" in assets, "of the others:", "erpnext" in assets, "frappe" in assets)
    inside(reference, "test", "-e", f"{BENCH}/assets/payments")
    writable = inside(reference, "sh", "-c", f"find {BENCH}/apps/payments ! -group 0 | wc -l")
    say("files of the app outside the image's group:", writable.strip())


def _folders(names: str) -> dict[str, int]:
    found: dict[str, int] = {}
    for line in names.splitlines():
        folder = "/".join(line.split("/")[1:3])
        found[folder] = found.get(folder, 0) + 1
    return found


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
    print(docker("history", "--format", "{{.Size}}\t{{.CreatedBy}}", reference), flush=True)
    check(reference)
    return reference


def main(way: str) -> None:
    settings = Settings(frappe_build_network="open", frappe_build_in_parts=way == "two-parts")
    say(way, f"memory {settings.frappe_build_memory}, threads {settings.frappe_build_threads}, "
             f"cache {settings.frappe_build_cache_gb} GB")  # fmt: skip
    for what, commit in COMMITS.items():
        build(settings, what, commit)
    print(docker("system", "df", "-v"), flush=True)


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("one-part", "two-parts"):
        raise SystemExit(__doc__)
    main(sys.argv[1])
