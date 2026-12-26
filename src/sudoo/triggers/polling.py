"""Update trigger "polling": every POLL_MINUTES the panel asks GitHub whether each instance's branch has new commits.

Needs nothing from GitHub and nothing reachable from outside, so it works behind tunnels whose address changes. The
cost is a delay of up to POLL_MINUTES after a push. Each repository is read once per round, however many instances
follow it (repos/readings.py), and an instance downloads only a commit it does not have yet. A repository
whose push messages are proven to arrive may be read less often (arrivals.py). When a branch has been deleted on GitHub, the instance is marked
(a warning on its page) instead of being polled.

An instance whose code is a set of apps (instances/app_updates.py) has one branch for each app it follows. It is updated
when one of them has a new commit, and nothing is downloaded for the look.
"""

from __future__ import annotations

import logging
import subprocess
import threading
import time
from pathlib import Path

from flask import Blueprint

from sudoo.config import Settings
from sudoo.core import jobs
from sudoo.core.shell import capture
from sudoo.core.state import STATE
from sudoo.instances import app_updates, store, update_retries
from sudoo.repos import mirror, readings
from sudoo.repos.gitrepo import git, head, origin_url, public_only
from sudoo.triggers import arrivals
from sudoo.triggers.base import RequestUpdate


class Polling:
    """Checks every instance's branch for new commits at a fixed interval."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def start(self, request_update: RequestUpdate) -> None:
        threading.Thread(target=self._run, args=(request_update,), daemon=True, name="polling").start()

    def blueprint(self) -> Blueprint | None:
        return None

    def _run(self, request_update: RequestUpdate) -> None:
        while True:
            interval = self.settings.poll_minutes * 60
            time.sleep(readings.pause(interval))
            with readings.since(readings.began(interval)):
                self.poll_instances(request_update)
                self.poll_products()

    def poll_instances(self, request_update: RequestUpdate) -> None:
        for name in store.names():
            try:
                if self.idle_and_new(name):
                    request_update(name, "new code on GitHub")
            except Exception:  # noqa: BLE001 - one instance's trouble never stops the others' updates
                logging.getLogger(__name__).exception("polling %s failed", name)

    @staticmethod
    def poll_products() -> None:
        """Products whose repository has new commits are read and checked again (products/watch.py); never applied."""
        from sudoo.products import watch  # late: products/ imports the instances package

        try:
            watch.poll()
        except Exception:  # noqa: BLE001 - the next round tries again; one product's trouble never stops instances'
            logging.getLogger(__name__).exception("polling products failed")

    def idle_and_new(self, name: str) -> bool:
        """has_new_commits(), only while no job works on the instance, and holding its lock while git fetches: a
        fetch never runs in a checkout a job is fetching, resetting or removing. A busy instance is polled next time."""
        lock = jobs.INSTANCE_LOCKS[name]
        if jobs.unfinished(name) or not lock.acquire(blocking=False):
            return False
        try:
            return self.has_new_commits(name)
        finally:
            lock.release()  # before the update is asked for: it runs as a job that takes this lock

    @staticmethod
    def has_new_commits(name: str) -> bool:
        """True when the instance's branch on GitHub is ahead of its code. Marks branches deleted on GitHub. A
        repository that could not be read, or that lists no branch at all, changes nothing."""
        if app_updates.has_apps(name):  # no code of its own here: only the branches of its apps are looked at
            return app_updates.waiting_target(name, arrivals.heads) is not None
        env, addons = store.read_env(name), store.addons_dir(name)
        address = origin_url(addons) if env["AUTO_UPDATE"] == "true" else ""
        if not address:
            return False
        branch = env["GIT_BRANCH"]
        if mirror.public_only(address) and not public_only(
            addons
        ):  # of a fork's project, from before: as it always read
            own = _own_head(addons, branch)
            if own is None:
                return False
            latest = own or None
        else:
            found, _, error = arrivals.heads(address)
            if error or not found:
                return False
            latest = found.get(branch)
        if STATE.get(name).get("branch_missing") != (latest is None):
            STATE.update(name, branch_missing=latest is None)  # shown as a warning on the instance's page
        # an update to this commit failed and was rolled back (operations.update_code): not again every few minutes
        if latest is None or latest == head(addons) or update_retries.settled(name, latest):
            return False
        if capture(git(addons, "rev-parse", "-q", "--verify", f"refs/remotes/origin/{branch}")) == latest:
            return True  # downloaded by an earlier round, and still waiting to be applied
        try:
            fetched = subprocess.run(git(addons, "fetch", "-q", "origin", branch), capture_output=True, timeout=120)
        except subprocess.TimeoutExpired:
            return False
        found_now = capture(git(addons, "rev-parse", "FETCH_HEAD"))
        return fetched.returncode == 0 and found_now != head(addons) and not update_retries.settled(name, found_now)


def _own_head(addons: Path, branch: str) -> str | None:
    """The latest commit of `branch`, asked with the access the instance's code has; "" when the branch is gone, None
    when the repository could not be read."""
    try:
        asked = subprocess.run(git(addons, "ls-remote", "--heads", "origin", f"refs/heads/{branch}"),
                               capture_output=True, text=True, timeout=60)  # fmt: skip
    except subprocess.TimeoutExpired:
        return None
    return None if asked.returncode else (asked.stdout.split() or [""])[0]
