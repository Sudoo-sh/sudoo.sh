#!/usr/bin/env python3
"""What the panel's idle checks cost: programs started and processor seconds per minute, on fakes.

    uv run python perf/idle_cost.py                          this copy of the code
    uv run python perf/idle_cost.py --src ../other/src       another copy (before/after)

10 instances follow 3 repositories with deploy keys (3 projects). A stand-in `ssh` serves local repositories, and a
stand-in `docker` answers nothing, so no server and no network is used; `ssh-keygen` and `git` are the real ones.
One round of the checks for new commits and for new branches runs, as every POLL_MINUTES (2 by default); the mail
catcher's health check runs as every 30 seconds, and the comparison with the containers as every 20 seconds.
"""

from __future__ import annotations

import argparse
import json
import os
import resource
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Callable
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
INSTANCES, REPOSITORIES, POLL_MINUTES = 10, 3, 2
SSH = """#!/bin/sh
echo ssh >> "$IDLE_LOG"
for last; do :; done
path=${last#*\\'}; path=${path%\\'}
exec git-upload-pack "$IDLE_REPOS/${path%.git}.git"
"""
DOCKER = '#!/bin/sh\necho "docker $1" >> "$IDLE_LOG"\n'


def program(path: Path, text: str) -> None:
    path.write_text(text)
    path.chmod(0o755)


def cost(fn: Callable[[], object]) -> tuple[float, Counter[str]]:
    """(processor seconds of this process and the programs it started, the programs the stand-ins saw)."""
    log = Path(os.environ["IDLE_LOG"])
    log.write_text("")
    before = [resource.getrusage(who) for who in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)]
    fn()
    after = [resource.getrusage(who) for who in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)]
    used = sum(a.ru_utime + a.ru_stime - b.ru_utime - b.ru_stime for a, b in zip(after, before, strict=True))
    return used, Counter(log.read_text().split("\n")[:-1])


def one_round(loop: Callable[[], object]) -> None:
    """Run a background loop for one round: its first pause returns at once, the second ends it."""
    import time

    real, calls = time.sleep, iter([None])

    def pause(seconds: float) -> None:
        if next(calls, "over") == "over":
            raise SystemExit

    time.sleep = pause
    try:
        loop()
    except SystemExit:
        pass
    finally:
        time.sleep = real


def prepare(root: Path) -> None:
    """The stand-ins, the repositories, their keys, projects and instances."""
    from sudoo import projects
    from sudoo.instances import store
    from sudoo.repos import github

    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    settings_dir = github.settings.keys_dir
    settings_dir.mkdir(parents=True, exist_ok=True)
    for number in range(REPOSITORIES):
        repository = f"Acme/shop-{number}"
        bare = root / "repos" / f"{repository}.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
        work = root / "work" / str(number)
        subprocess.run(["git", "clone", "-q", str(bare), str(work)], check=True, stderr=subprocess.DEVNULL)
        subprocess.run(["git", "-C", str(work), *identity, "commit", "-q", "--allow-empty", "-m", "one"], check=True)
        subprocess.run(["git", "-C", str(work), "push", "-q", "origin", "HEAD:main"], check=True)
        github.create_key(f"https://github.com/{repository}")
    for number in range(INSTANCES):
        name, repository = f"idle-{number}", f"Acme/shop-{number % REPOSITORIES}"
        project = projects.for_repository(repository, "18.0", "community", "bench")
        folder = store.folder(name)
        folder.mkdir(parents=True)
        (folder / "docker-compose.yml").write_text("services: {}\n")
        store.write_env(name, {"ODOO_VERSION": "18.0", "EDITION": "community", "DB_NAME": name, "GIT_BRANCH": "main",
                               "AUTO_UPDATE": "true", "AUTO_PAUSE": "true", "GATEWAY_PORT": 39000 + 2 * number,
                               "ODOO_PORT": 39001 + 2 * number, "CREATED_AT": 1_800_000_000,
                               "PROJECT": project["id"]})  # fmt: skip
        subprocess.run(["git", "clone", "-q", f"https://github.com/{repository}", str(folder / "addons")], check=True)


def measure(root: Path) -> dict[str, object]:
    from sudoo.config import Settings
    from sudoo.instances import integrity
    from sudoo.projects import automation
    from sudoo.triggers.polling import Polling

    prepare(root)
    one_round(automation.sync_forever)  # the first look only records the branches there are
    if (Path(sys.path[0]) / "sudoo" / "repos" / "readings.py").exists():
        from sudoo.repos import readings

        readings.forget()  # the round measured is a later one

    def checks() -> None:
        one_round(lambda: Polling(Settings())._run(lambda name, reason: print("update asked for", name)))
        one_round(automation.sync_forever)

    def mail_check() -> None:
        light = Path(sys.path[0]) / "sudoo" / "mailcatcher" / "health.py"
        command = (
            ["-m", "sudoo.mailcatcher.health"] if light.exists() else ["-m", "sudoo.cli", "mailcatcher", "--check"]
        )
        subprocess.run([sys.executable, *command], check=False)

    git_cpu, git_starts = cost(checks)
    mail_cpu, _ = cost(mail_check)
    if (Path(sys.path[0]) / "sudoo" / "instances" / "containers.py").exists():
        from sudoo.instances import containers

        containers.WATCH.running = True  # its stream is connected, and the containers were listed a moment ago
        containers._list()
        compare_cpu, compare_starts = cost(lambda: integrity._inspect_all(full=False))
    else:
        compare_cpu, compare_starts = cost(integrity._inspect_all)
    return {
        "ssh connections per minute": git_starts["ssh"] / POLL_MINUTES,
        "new commits and branches, processor seconds per minute": round(git_cpu / POLL_MINUTES, 2),
        "mail catcher check, processor seconds per minute": round(mail_cpu * 2, 2),
        "container listings per minute (comparison)": compare_starts["docker ps"] * 3,
        "comparison, processor seconds per minute (stand-in docker)": round(compare_cpu * 3, 2),
        "total, processor seconds per minute": round(git_cpu / POLL_MINUTES + mail_cpu * 2 + compare_cpu * 3, 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--src", type=Path, default=REPO / "src", help="the src folder to measure")
    source = parser.parse_args().src.resolve()
    root = Path(tempfile.mkdtemp(prefix="sudoo-idle-"))
    try:
        (root / "bin").mkdir()
        (root / "odoo" / "manager").mkdir(parents=True)
        program(root / "bin" / "ssh", SSH)
        program(root / "bin" / "docker", DOCKER)
        os.environ.update(ODOO_ROOT=str(root / "odoo"), IDLE_LOG=str(root / "log"), IDLE_REPOS=str(root / "repos"),
                          PATH=f"{root / 'bin'}:{os.environ['PATH']}", PYTHONPATH=str(source),
                          POLL_MINUTES=str(POLL_MINUTES), ENTERPRISE_SOURCE="none")  # fmt: skip
        sys.path.insert(0, str(source))
        print(json.dumps(measure(root), indent=2))
    finally:
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    main()
