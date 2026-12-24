"""How long the image of an ERPNext instance takes, first and again after one small commit in one app that follows a
branch, how much disk it adds and how much memory the builder needs.

Not a test file: started by hand (.github/workflows/erpnext-build.yml), with an empty ODOO_ROOT and Docker:

    ODOO_ROOT=<empty folder> uv run python tests/erpnext_build.py one-part|two-parts

It is the panel's own build. The network filter is off: it needs the panel's image, and does not change what is built.
The builder gets 4 GB instead of the default 3, with Node's share as with 3: a first full build needed 3053 of 3072 MB,
so with 3 it is chance whether it ends. Each way needs a server of its own, because they would share the builder's cache.

In two parts, the first part must still be in the cache for the next build. So that way starts with room for all of it,
goes on with the default FRAPPE_BUILD_CACHE_GB, and at the end builds the same apps in one part and compares the images.
"""

from __future__ import annotations

import contextlib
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


def compare(parts: str, whole: str) -> None:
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


def main(way: str) -> None:
    def settings(cache_gb: int = 10, parts: bool = way == "two-parts") -> Settings:
        return Settings(
            frappe_build_network="open",
            frappe_build_memory="4g",
            frappe_build_node_memory_mb=1228,
            frappe_build_cache_gb=cache_gb,
            frappe_build_in_parts=parts,
        )

    if way == "one-part":
        build(settings(), "first", COMMITS[0])
        build(settings(), "one commit later", COMMITS[1])
    else:
        build(settings(60), "first", COMMITS[0])
        build(settings(60), "one commit later", COMMITS[1])
        build(settings(), "one more, then the cache is cut to 10 GB", COMMITS[2])
        reference = build(settings(), "one more after the cut", COMMITS[3])
        docker("tag", reference, "check:parts")
        docker("image", "rm", reference)  # it has the same name, whichever way it was built
        compare("check:parts", build(settings(parts=False), "the same in one part", COMMITS[3]))
    print(docker("system", "df", "-v"), flush=True)


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("one-part", "two-parts"):
        raise SystemExit(__doc__)
    main(sys.argv[1])
