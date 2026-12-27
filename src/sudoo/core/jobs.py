"""Background actions ("jobs") such as creating, restarting or updating an instance.

Every action runs in its own thread. Actions on the same instance run one after another (a lock per instance);
actions on different instances run in parallel. A job records user-facing steps (each with an optional progress line
such as "Downloading Odoo 19.0: 2 of 5 parts"), notes, its result and, when it fails, a plain-language hint; the
panel shows those while it runs and afterwards (the last 300 jobs are kept in memory).

The technical log of a job (the commands it runs and everything they print) is a server log: it is never sent to
the panel's users, whatever their role. Every line goes to the panel's own process log (`docker logs sudoo-panel`),
prefixed with the job id and the instance, with addresses' passwords and every masked secret replaced. The job also
keeps it in memory for the panel's own use (the failure hint, a build's Odoo warnings, test results). When a job fails,
the last FAILURE_LOG_LINES lines of the failed step, cleaned and with secrets hidden (core/failure.kept_lines), are
kept with its failure ("lines"), in its record and its build, so they outlive the process; the API shows them only to
people who may read the instance's logs.

Every change of a job is published as a live event (core/events.py), "job": when it starts, moves to another step,
reports progress, adds a note or ends.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import queue
import re
import signal
import subprocess
import sys
import threading
import time
import uuid
from collections import OrderedDict, defaultdict
from collections.abc import Callable
from functools import partial
from typing import Any

from sudoo.config import settings
from sudoo.core import events, failure, shared, slots
from sudoo.core.hints import GENERAL_HINT, friendly_hint, panel_hint
from sudoo.core.plain_titles import plain as plain_title
from sudoo.core.shell import redact
from sudoo.storage import storage

JOBS: OrderedDict[str, Job] = OrderedDict()
_HELD: dict[str, Job] = {}  # jobs whose instance still counts as running (see starting())
_JOBS_LOCK = threading.Lock()
log = logging.getLogger("sudoo.jobs")
# one job at a time per instance, in every worker process of the panel (core/shared.py: a thread lock and an flock)
INSTANCE_LOCKS = shared.KeyedLocks("instance-")
ACTIVE_JOB: dict[str, Job] = {}  # instance name -> the job currently running on it
_GENERATIONS: defaultdict[str, int] = defaultdict(int)  # instance name -> jobs started or ended on it
_KEEP = 300
_END_LISTENERS: list[Callable[[Job], None]] = []
_START_LISTENERS: list[Callable[[Job], None]] = []
_PROGRESS_EVERY_SECONDS = 1.0  # a step's progress line is published at most this often


# Odoo's log while it installs or upgrades a module: "... INFO db odoo.modules.loading: loading sale/views/x.xml"
_ODOO_LOADING = re.compile(r"\bodoo\.modules\.loading: loading ([A-Za-z0-9_]+)/")


def _server_log() -> logging.Logger:
    """The logger of jobs' technical logs: the panel's standard error (docker logs sudoo-panel), one line each."""
    logger = logging.getLogger("sudoo.jobs")
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger


SERVER_LOG = _server_log()


class JobError(Exception):
    """A step failed; the message is shown to the user.

    `hint`: the plain-language explanation (what happened and what to do) that becomes the job's hint, as a step's
    own panel_hint does; `info`: structured details of the cause added to the job's failure under `info["key"]` (for
    example "submodule", repos/submodule_guard.py), so the web app can show them in the reader's language."""

    def __init__(self, message: str = "", *, hint: str | None = None, info: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.hint = hint
        self.info = info


class Superseded(Exception):
    """The job was asked to stop (Job.ask_to_stop) and reached a safe point (Job.safe_point) before it changed
    anything: it ends there, without a failure, and a newer request does its work."""


REPLACED = "Replaced by a newer push: it stopped before anything was changed, and the next update includes it."


class CommandFailed(JobError):
    """A command run by Job.run ended with an error: its message is technical, for the server's log only."""


class TimedOut(JobError):
    """A command was stopped because its time was over."""


def _without(name: str, found: re.Match[str]) -> str:
    """What stands in the log for a name that was found: `name` is hidden, the job's own instance is not."""
    return "********" if found[0] == name else found[0]


class Job:
    def __init__(self, instance: str, action: str, kind: str, user: str) -> None:
        self.id = uuid.uuid4().hex[:12]
        self.instance = instance
        self.action = plain_title(action)  # title shown to the user, e.g. "Restart" (in plain words)
        self.kind = kind  # machine name, e.g. "restart"
        self.user = user  # account name, or "visitor" / "system" for automatic jobs
        self.status = "queued"
        self.steps: list[dict[str, Any]] = []
        self.notes: list[dict[str, str]] = []
        self.log: list[str] = []
        self.result: dict[str, Any] = {}
        self.hint: str | None = None
        self.failure: dict[str, Any] | None = None  # "Why it failed" (core/failure.py): step, reason, error details
        self._failed_at: tuple[str | None, int, int] | None = None  # (step, log from, log to) of the failure
        self.started = time.time()
        self.finished: float | None = None
        self.holds_slot = False  # counted as running while it runs and until its instance is observed after it ended
        self.finished_mono: float | None = None  # time.monotonic() when it ended (in this process only)
        self.end_seq: int | None = None  # core/slots.py number of its end; None until recorded (the hold stays)
        self._progress_at = 0.0  # when the progress of a step was last published
        self.expected_steps: int | None = None  # set by operations that know how many steps they take
        self.details: dict[str, Any] = {}  # what the caller knows in advance (a creation's plan, without secrets)
        self.scope: list[str] | None = None  # [project id, branch] of the instance when the job started (_scope)
        self._masked: list[str] = []  # secrets never written to the log (mask)
        self._names: list[tuple[str, re.Pattern[str]]] = []  # instances its readers are not told of (mask_name)
        self._request_key: str | None = None
        self.remote = False  # a job of another worker process, read from the shared record (_from_record)
        self.shared = False  # registered by start(): its record is kept for every worker process
        self._share_lock = threading.Lock()  # its record is written one change at a time, each with its latest state
        self._stop_lock = threading.Lock()
        self._stop_asked = False  # a newer request asked it to stop at its next safe point (ask_to_stop)
        self._stop_closed = False  # its last safe point has passed: it always runs to its end

    @property
    def request_key(self) -> str | None:
        """The API request that started it (same_request: a request sent twice answers with this job)."""
        return self._request_key

    @request_key.setter
    def request_key(self, key: str | None) -> None:
        self._request_key = key
        if key and self.shared and not self.remote:
            _claim_request(key, self)
        _share(self)

    def ask_to_stop(self) -> bool:
        """Ask the job to stop at its next safe point. False when its last safe point has passed (or it ended): it
        runs to its end. Nothing is ever interrupted: a command that runs now finishes first."""
        with self._stop_lock:
            if self._stop_closed or self.remote or self.status not in ("queued", "running"):
                return False
            self._stop_asked = True
            return True

    def safe_point(self, last: bool = False) -> None:
        """Called by an operation where ending is safe: nothing of the instance has changed yet. Raises Superseded
        when the job was asked to stop. `last`: what follows changes the instance (its code, its database, a backup, a
        second copy of Odoo), so from here on the job can no longer be stopped."""
        with self._stop_lock:
            if self._stop_asked and not self._stop_closed:
                raise Superseded
            if last:
                self._stop_closed = True

    @property
    def superseded(self) -> bool:
        """Whether it stopped at a safe point for a newer request."""
        return bool(self.details.get("superseded"))

    def expect(self, steps: int) -> None:
        """Announce how many steps this job will take, so its progress can be shown as a percentage."""
        self.expected_steps = steps

    def progress_percent(self) -> int | None:
        """Finished steps out of the expected ones (a running job stays below 100); None when unknown."""
        if self.status == "success":
            return 100
        if self.status == "queued":
            return 0
        if not self.expected_steps:
            return None
        done = sum(1 for step in self.steps if step["status"] == "done")
        return min(99, round(100 * done / max(self.expected_steps, len(self.steps))))

    def changed(self) -> None:
        """Tell connected clients that this job changed (and every worker process: the shared record)."""
        _share(self)
        events.publish("job", self.id)

    def mask(self, secret: str) -> None:
        """Never write `secret` into the log (a subscription code a command might print): it shows as ********."""
        if secret and secret not in self._masked:
            self._masked.append(secret)

    def mask_name(self, name: str) -> None:
        """Never write the instance name `name` into the log, where it stands alone (NAME-db-1, NAME__data.zip):
        whoever may read this job's log is not told of that instance. The name of the job's own instance stays whole
        where it contains the other one: what is left of it would tell the rest."""
        longest_first = sorted({name, self.instance}, key=len, reverse=True)
        either = "|".join(re.escape(one) for one in longest_first)
        self._names.append((name, re.compile(rf"(?<![A-Za-z0-9])(?:{either})(?![A-Za-z0-9])")))

    def hidden(self, text: str) -> str:
        """`text` without what mask() and mask_name() were given."""
        for secret in self._masked:
            text = text.replace(secret, "********")
        for name, either in self._names:
            text = either.sub(partial(_without, name), text)
        return text

    def write(self, text: str) -> None:
        """Add `text` to the technical log, with the user name and password of any address in it masked, and every
        secret and name given to mask() and mask_name(); each line also goes to the server's log (never to the panel's users).
        """
        text = redact(self.hidden(text))
        self.log.append(text)
        for line in text.splitlines():
            if line.strip():
                SERVER_LOG.info("job %s %s: %s", self.id, self.instance, line.rstrip())

    def step(self, title: str) -> None:
        """Start a new user-facing step; the previous one is marked done."""
        title = plain_title(title)
        for step in self.steps:
            if step["status"] == "running":
                step["status"] = "done"
        self.steps.append({"title": title, "status": "running", "started": time.time(), "log_from": len(self.log)})
        self.write(f"\n== {title}\n")
        self.changed()

    def mark_failure(self) -> None:
        """Remember the step running now and the part of the technical log it wrote as where the job failed (a step
        that puts things back afterwards writes more; it is not the failure). The first call counts."""
        if self._failed_at is not None:
            return
        running = next((step for step in reversed(self.steps) if step["status"] == "running"), None)
        start = int(running.get("log_from", 0)) if running else 0
        self._failed_at = (running["title"] if running else None, start, len(self.log))

    def failure_log(self) -> str:
        """The part of the technical log written by the failed step (all of it before mark_failure)."""
        if self._failed_at is None:
            return "".join(self.log)
        return "".join(self.log[self._failed_at[1] : self._failed_at[2]])

    def failed_step(self) -> str | None:
        if self._failed_at is not None and self._failed_at[0]:
            return self._failed_at[0]
        return next((step["title"] for step in self.steps if step["status"] == "failed"), None)

    def progress(self, text: str, percent: int | None = None) -> None:
        """Show how far the running step is, in plain words ("Downloading Odoo 19.0: 2 of 5 parts") and optionally as
        a percentage. Published as a "job" event when it changed, at most once a second (a change in between shows
        with the next one, or when the step ends)."""
        text = plain_title(text)
        running = next((step for step in reversed(self.steps) if step["status"] == "running"), None)
        if running is None:
            return
        percent = None if percent is None else max(0, min(100, int(percent)))
        if running.get("progress") == text and running.get("percent") == percent:
            return
        running["progress"] = text
        running["percent"] = percent
        now = time.monotonic()
        if now - self._progress_at >= _PROGRESS_EVERY_SECONDS:
            self._progress_at = now
            self.changed()

    def note(self, text: str, level: str = "info") -> None:
        """A message for the user that does not stop the job ("info" or "warning")."""
        self.notes.append({"text": text, "level": level})
        self.write(f"[{level}] {text}\n")
        self.changed()

    def run(self, cmd: list[str], timeout: float | None = None, input: str | None = None) -> None:
        """Run a command, stream its output into the log, raise JobError when it fails."""
        if self.run_unchecked(cmd, timeout, input) != 0:
            raise CommandFailed(f"command failed: {' '.join(redact(a) for a in cmd[:4])} ...")

    def run_unchecked(self, cmd: list[str], timeout: float | None = None, input: str | None = None) -> int:
        """Run a command, stream its output into the log, return its exit code.

        The timeout holds whether or not the command writes anything: when it passes, the command and everything it
        started are stopped (with the container of a `docker compose run`) and JobError is raised."""
        return self._execute(cmd, timeout, input)

    def run_watched(
        self,
        cmd: list[str],
        timeout: float,
        on_line: Callable[[str], None],
        on_silence: Callable[[], None],
        silence_seconds: float = 10,
    ) -> int:
        """Like run_unchecked, also calling on_line(line) for every line and on_silence() whenever the command has
        written nothing for `silence_seconds` (a download that is still going), so the log keeps moving. Either may
        raise, which ends the command."""
        return self._execute(cmd, timeout, None, on_line, on_silence, silence_seconds)

    def _execute(
        self,
        cmd: list[str],
        timeout: float | None,
        input: str | None,
        on_line: Callable[[str], None] | None = None,
        on_silence: Callable[[], None] | None = None,
        silence_seconds: float = 10,
    ) -> int:
        """Run `cmd` in its own process group; a thread reads its output, so the deadline is checked on time."""
        cmd, container = _named_compose_run(cmd, self.id)
        self.write(f"$ {' '.join(cmd)}\n")
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE if input else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            start_new_session=True,  # its own process group: a timeout stops what it started too
        )
        lines: queue.Queue[str | None] = queue.Queue()

        def read() -> None:
            assert proc.stdout is not None
            for line in proc.stdout:
                lines.put(line)
            lines.put(None)

        def feed(text: str) -> None:
            assert proc.stdin is not None
            try:
                proc.stdin.write(text)
                proc.stdin.close()
            except OSError:  # the command ended, or closed its input before reading everything
                pass

        if input:  # written by a thread: a command that never reads its input cannot hold the step past the deadline
            threading.Thread(target=feed, args=(input,), daemon=True, name=f"job-{self.id}-input").start()
        threading.Thread(target=read, daemon=True, name=f"job-{self.id}-output").start()
        if not timeout and settings.job_command_max_hours > 0:  # a command without a limit of its own: never forever
            timeout = float(settings.job_command_max_hours) * 3600
        deadline = time.monotonic() + timeout if timeout else None
        while True:
            left = None if deadline is None else deadline - time.monotonic()
            if left is not None and left <= 0:
                _stop(proc, container)
                raise TimedOut("this step took too long and was stopped")
            wait = left if on_silence is None else min(silence_seconds, silence_seconds if left is None else left)
            try:
                line = lines.get(timeout=None if wait is None else max(0.05, wait))
            except queue.Empty:
                if on_silence is not None and (deadline is None or time.monotonic() < deadline):
                    _or_stop(proc, container, on_silence)
                continue
            if line is None:
                break
            self.write(line)
            if on_line is not None:
                _or_stop(proc, container, on_line, line)
            else:
                self._odoo_progress(line)
        try:  # the output is closed; the command itself may still be running
            return proc.wait(timeout=None if deadline is None else max(0.05, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            _stop(proc, container)
            raise TimedOut("this step took too long and was stopped") from None

    def _odoo_progress(self, line: str) -> None:
        """While Odoo installs or upgrades modules, the module it is working on, as the step's progress."""
        found = _ODOO_LOADING.search(line)
        if found:
            self.progress(f"Setting up the module {found[1]}")

    def summary(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "instance": self.instance,
            "action": self.action,
            "kind": self.kind,
            "user": self.user,
            "status": self.status,
            "started": self.started,
            "finished": self.finished,
            "steps": self.steps,
        }


# options of `docker compose` itself that take a value, to find the command after them (store.compose)
_COMPOSE_VALUE_OPTIONS = {"--project-directory", "-f", "--file", "-p", "--project-name", "--env-file", "--profile",
                          "--ansi", "--progress", "--parallel"}  # fmt: skip


def _named_compose_run(cmd: list[str], job_id: str) -> tuple[list[str], str | None]:
    """For `docker compose ... run ...` without --name: the command with a container name chosen here, and that name
    (stopping the command does not stop its container; the name lets the job remove it). Others are unchanged."""
    if cmd[:2] != ["docker", "compose"]:
        return cmd, None
    index = 2
    while index < len(cmd) and cmd[index].startswith("-"):
        index += 2 if cmd[index] in _COMPOSE_VALUE_OPTIONS else 1
    if index >= len(cmd) or cmd[index] != "run" or "--name" in cmd[index:]:
        return cmd, None
    name = f"sudoo-run-{job_id}-{uuid.uuid4().hex[:8]}"
    return [*cmd[: index + 1], "--name", name, *cmd[index + 1 :]], name


def _stop(proc: subprocess.Popen[str], container: str | None) -> None:
    """Stop a command that took too long: its whole process group, then the container it started, if any."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        proc.kill()
    with contextlib.suppress(subprocess.TimeoutExpired):
        proc.wait(timeout=10)
    if container:  # Docker missing or stuck: there is nothing more the job can do
        with contextlib.suppress(OSError, subprocess.TimeoutExpired):
            subprocess.run(["docker", "rm", "-f", container], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=60, check=False)  # fmt: skip


def _or_stop(proc: subprocess.Popen[str], container: str | None, callback: Callable[..., None], *args: Any) -> None:
    """Call it; when it raises, the command ends too, so that what follows never runs beside it."""
    try:
        callback(*args)
    except BaseException:
        _stop(proc, container)
        raise


def end_left_commands(job_id: str) -> None:
    """End what the job `job_id` had started in containers of their own, which go on when the panel is stopped."""
    from sudoo.core.shell import capture

    left = capture(["docker", "ps", "-q", "--filter", f"name=^sudoo-run-{job_id}-"]).split()
    if left:
        subprocess.run(["docker", "rm", "-f", *left], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=120, check=False)  # fmt: skip


def is_panel_job(instance: str) -> bool:
    """Jobs of the panel itself (plugins) use an "instance" with a colon, which no instance name can have."""
    return ":" in instance


def _scope(instance: str, details: dict[str, Any]) -> list[str] | None:
    """[project id, branch] of `instance` now ("" for none), kept with its job: who may see the job of an instance
    that is gone goes by it (last_scope). None when it cannot be told."""
    from sudoo.instances import store

    if is_panel_job(instance):
        return None
    try:
        if store.exists(instance):
            env = store.read_env(instance)
            return [str(env.get("PROJECT") or ""), str(env.get("GIT_BRANCH") or "")]
    except (OSError, ValueError, KeyError):
        return None
    if "project" in details:  # a creation: its plan
        return [str(details.get("project") or ""), str(details.get("branch") or "")]
    return None


_SCOPES_SECONDS = 5.0
_scopes: tuple[float, dict[str, list[str]]] = (0.0, {})


def last_scope(instance: str) -> list[str] | None:
    """[project id, branch] that the newest job of `instance` kept, or None: where an instance that is gone was. What
    the other worker processes recorded is read at most every few seconds."""
    global _scopes
    with _JOBS_LOCK:
        own = [j for j in JOBS.values() if j.instance == instance and j.scope is not None]
    if own:
        return max(own, key=lambda j: j.started).scope
    read_at, found = _scopes
    if time.monotonic() - read_at > _SCOPES_SECONDS or not read_at:
        found = {}
        for job in all_jobs():  # newest first
            if job.scope is not None:
                found.setdefault(job.instance, job.scope)
        _scopes = (time.monotonic(), found)
    return found.get(instance)


def start(
    instance: str,
    action: str,
    kind: str,
    fn: Callable[..., object],
    *args: Any,
    user: str = "system",
    details: dict[str, Any] | None = None,
    holds_slot: bool | None = None,
    prepare: Callable[[], None] | None = None,
    request_key: str | None = None,
) -> Job:
    """Run fn(job, *args) in the background for `instance` and return the Job.

    `holds_slot`: the job stops or starts the instance, so the instance counts as running (capacity.py) while the job
    runs and until the monitor has observed the instance after the job ended, whatever state it was in when the job
    was asked for. The caller has passed the running-limit check under quotas.LOCK. Default: creations and wakes.

    `prepare` runs once the slot is held and before the job's thread begins (what the job reads and must not see
    before it is certain to run: nothing is saved when the hold is refused). When it raises, nothing starts.

    `details` are facts known before the job runs, shown while it does: a creation's plan is what the instance
    looks like until its files exist (web/v1/resources.py)."""
    job = Job(instance, action, kind, user)
    job.details = dict(details or {})
    job.scope = _scope(instance, job.details)
    job.holds_slot = (kind in ("create", "wake")) if holds_slot is None else holds_slot
    holds = job.holds_slot and not is_panel_job(instance)
    if holds:
        slots.record_hold(job.id, instance, user)  # before the job exists: Unavailable means nothing was started
    try:
        if prepare is not None:
            prepare()
        job.shared = True  # from now on every worker process sees it (_share)
        if request_key:  # claimed before the job starts (the caller holds quotas.LOCK): same_request finds it
            job.request_key = request_key
        with _JOBS_LOCK:
            JOBS[job.id] = job
            if holds:
                _HELD[job.id] = job  # outside JOBS: the list's size limit never forgets a slot still held
            while len(JOBS) > _KEEP:
                JOBS.popitem(last=False)
        job.changed()
        if kind == "create" and not is_panel_job(instance):
            events.publish("instance", instance)  # the new instance appears at once, as being created
        threading.Thread(target=_run, args=(job, fn, args), daemon=True).start()
    except BaseException:
        if holds:
            _abandon(job)
        raise
    return job


def _abandon(job: Job) -> None:
    """The job's hold was recorded but its thread never began: nothing ran, so the hold goes. When the record cannot
    be removed the job counts as ended instead, and the usual rule (an observation after its end) releases it."""
    if slots.drop([job.id]):
        with _JOBS_LOCK:
            _HELD.pop(job.id, None)
            JOBS.pop(job.id, None)
        return
    job.status = "failed"
    job.finished = time.time()
    job.finished_mono = time.monotonic()
    _publish_end(job)
    job.changed()  # clients stop showing it as waiting to run


def _run(job: Job, fn: Callable[..., object], args: tuple[Any, ...]) -> None:
    try:
        _run_locked(job, fn, args)
    finally:
        # only now is the instance free: whoever reads it because of these events must not be told that it is busy
        job.changed()
        ended = job.kind == "delete" and job.status == "success"  # announced already, before its name is free again
        nothing_left = job.kind == "create" and job.status == "failed"  # operations.create announces the removal
        if not ended and not nothing_left and not is_panel_job(job.instance):
            events.publish("instance", job.instance)


def _run_locked(job: Job, fn: Callable[..., object], args: tuple[Any, ...]) -> None:
    with INSTANCE_LOCKS[job.instance]:
        ACTIVE_JOB[job.instance] = job
        _GENERATIONS[job.instance] += 1
        job.status = "running"
        job.changed()
        if not is_panel_job(job.instance):
            events.publish("instance", job.instance)
        _tell(_START_LISTENERS, job)
        try:
            fn(job, *args)
            for step in job.steps:
                step["status"] = "done"
            job.status = "success"
        except Superseded:  # nothing was changed: no failure (the newer request does the work)
            for step in job.steps:
                step["status"] = "done"
            job.details["superseded"] = True
            job.note(REPLACED)
            job.status = "success"
        except Exception as exc:  # noqa: BLE001 - every failure is reported to the user in the job
            job.mark_failure()
            for step in job.steps:
                if step["status"] == "running":
                    step["status"] = "failed"
            job.status = "failed"
            job.write(f"\nERROR: {exc}\n")
            if isinstance(exc, JobError) and exc.hint:  # its own explanation wins over every pattern (core/hints.py)
                job.write(panel_hint(exc.hint))
            # a panel job (plugins) refuses in plain words already: show them rather than a general hint (never the
            # technical message of a command that failed)
            plain = (
                isinstance(exc, JobError) and not isinstance(exc, CommandFailed) and is_panel_job(job.instance)
            ) and str(exc)
            hint = plain or friendly_hint("".join(job.log))
            try:
                found = failure.describe(job.failed_step(), hint, job.failure_log(), job.details.get("tests"))
            except Exception as error:  # noqa: BLE001 - the reason is shown anyway, without details
                job.write(f"Could not pick the error details: {error!r}\n")
                found = {"step": job.failed_step(), "reason": hint, "kind": "other", "details": [],
                         "repository": None}  # fmt: skip
            if isinstance(exc, JobError) and exc.info and isinstance(exc.info.get("key"), str):
                extra = {k: v for k, v in exc.info.items() if k != "key"}
                found = {**found, exc.info["key"]: extra}
            # set together, once complete: whoever sees the failure sees its reason and its lines
            job.hint, job.failure = _with_evidence(
                job, hint, found, f"{job.failure_log()}\nERROR: {job.hidden(str(exc))}\n"
            )
            if isinstance(exc, JobError) and exc.info and exc.info.get("apart"):  # core/build_reasons.py: the log only
                job.failure = {k: v for k, v in job.failure.items() if k not in ("technical", "lines")} | {
                    "kind": "other", "details": [], "repository": None,
                }  # fmt: skip
        finally:
            job.finished = time.time()
            job.finished_mono = time.monotonic()
            _publish_end(job)
            ACTIVE_JOB.pop(job.instance, None)
            _GENERATIONS[job.instance] += 1  # before the events (_run): clients that reload see the new state
            if job.kind == "delete" and job.status == "success":
                events.publish("instance.deleted", job.instance, {"name": job.instance})
            _tell(_END_LISTENERS, job)


def _with_evidence(job: Job, hint: str, found: dict[str, Any], log: str) -> tuple[str, dict[str, Any]]:
    """(hint, failure) with the last lines of the failed step (FAILURE_LOG_LINES; secrets hidden) kept in the failure,
    so they outlive the process, and, when nothing explained the failure, the failure summed up by its last error line
    (core/failure.py) rather than a general sentence. `log`: the failed step's part of the log and the error that
    stopped it."""
    try:
        if hint == GENERAL_HINT:
            if found.get("reason") in (None, "", GENERAL_HINT):
                line = failure.last_error_line(log)
                if line:
                    found = {**found, "reason": failure.summary(job.failed_step(), line), "technical": line}
            hint = str(found.get("reason") or hint)  # the summary made from the error line, when there is one
        lines = failure.kept_lines(log, int(settings.failure_log_lines))
        if lines:
            found = {**found, "lines": lines}
    except Exception as error:  # noqa: BLE001 - the failure is shown anyway, without its lines
        job.write(f"Could not keep the failed step's lines: {error!r}\n")
    return hint, found


def _tell(listeners: list[Callable[[Job], None]], job: Job) -> None:
    for listener in list(listeners):
        try:
            listener(job)
        except Exception as exc:  # noqa: BLE001 - a listener (alerts, builds) never changes how the job runs
            print(f"job {job.id} listener: {exc!r}", flush=True)


def on_start(listener: Callable[[Job], None]) -> None:
    """Call `listener(job)` in the job's thread when a job starts running (it holds the instance's lock): the
    build history (projects/builds.py) uses it."""
    if listener not in _START_LISTENERS:
        _START_LISTENERS.append(listener)


def on_end(listener: Callable[[Job], None]) -> None:
    """Call `listener(job)` in the job's thread after every job ends (succeeded or failed): alerts/ uses it."""
    if listener not in _END_LISTENERS:
        _END_LISTENERS.append(listener)


def _live_jobs() -> list[Job]:
    """The queued and running jobs of this process and of every other worker process."""
    with _JOBS_LOCK:
        local = [j for j in [*JOBS.values(), *_HELD.values()] if j.status in ("queued", "running")]
    seen = {j.id for j in local}
    return [*local, *(j for j in _others_live() if j.id not in seen)]


def live() -> list[Job]:
    """The queued and running jobs, in every worker process."""
    return _live_jobs()


def creating(instance: str) -> Job | None:
    """The job creating `instance` while it is queued or running (in any worker process); None otherwise."""
    found = [j for j in _live_jobs() if j.instance == instance and j.kind == "create"]
    return max(found, key=lambda j: j.started) if found else None


def being_created() -> list[str]:
    """Names of the instances whose creation is queued or running (in any worker process)."""
    return sorted({j.instance for j in _live_jobs() if j.kind == "create" and not is_panel_job(j.instance)})


def pending_creations() -> list[tuple[str, str]]:
    """(instance, user) of each creation that is queued or running (in any worker process)."""
    found = {j.id: j for j in _live_jobs() if j.kind == "create" and not is_panel_job(j.instance)}
    return [(j.instance, j.user) for j in found.values()]


def _publish_end(job: Job) -> None:
    """Record the end of a job that holds a slot (core/slots.py). When that fails the hold stays, here and for the
    other processes, and the write is tried again at the next count (`starting`)."""
    if job.id not in _HELD or job.end_seq is not None:
        return
    try:
        job.end_seq = slots.record_end(job.id)
    except slots.Unavailable as exc:
        log.warning("job %s ended but its end could not be recorded yet (%s): its slot stays held", job.id, exc)


def _holding(job: Job, present: set[str], observed: dict[str, int]) -> bool:
    """Whether the instance of this job still counts as running because of it: the job has not ended, or its end is
    not recorded yet, or it ended and no read of the instance that began after the end exists (a read that began
    before the end may show the state from before it). An instance that does not exist any more is not held. An
    instance the monitor cannot see (a cluster that did not answer) stays held: unknown is not stopped.
    `observed`: the numbers this process's monitor took, and those other processes published."""
    if job.finished_mono is None or job.end_seq is None:
        return True
    if job.instance not in present:  # `present`: the instances that exist, read once by the caller
        return False
    return observed.get(job.instance, 0) <= job.end_seq


def _counted(
    held: list[Job], strict: bool = False, snap: slots.Snapshot | None = None
) -> tuple[set[str], set[str], list[str]]:
    """(instances held, those held only for want of a read after the end, ids of released holds), from this process's
    jobs and those the other processes recorded. The instances are read once per call (`snap`: the caller's read).
    `strict`: a limit check is being made, so the shared record must be readable (slots.Unavailable otherwise): a
    count made from this process alone is only for display."""
    from sudoo.instances import metrics, store

    if snap is None:
        snap = slots.snapshot()
    if snap is None and strict:
        raise slots.Unavailable("The panel could not read which instances are running or starting.")
    if not held and (snap is None or not snap.others):
        return set(), set(), []
    present = set(store.names())
    observed = dict(metrics.OBSERVED)
    if snap is not None:
        for name, seen in snap.observed.items():
            observed[name] = max(observed.get(name, 0), int(seen.get("seq", 0)))
    names: set[str] = set()
    waiting: set[str] = set()
    released: list[str] = []
    for job in held:
        if job.finished_mono is not None and job.end_seq is None:
            _publish_end(job)
        if _holding(job, present, observed):
            names.add(job.instance)
            if job.finished_mono is not None:
                waiting.add(job.instance)
        else:
            released.append(job.id)
    if snap is not None:
        for job_id, hold in snap.others.items():
            if hold["instance"] not in present or snap.released(hold):
                if hold.get("end_seq") is not None:
                    released.append(job_id)
                continue
            names.add(hold["instance"])
            if hold.get("end_seq") is not None or hold.get("owner") in snap.unknown_owners:
                waiting.add(hold["instance"])
    return names, waiting, released


def _forget(released: list[str]) -> None:
    if released:
        with _JOBS_LOCK:
            for job_id in released:
                _HELD.pop(job_id, None)
        slots.drop(released)


def starting(strict: bool = False, snap: slots.Snapshot | None = None) -> set[str]:
    """Instances a job holds as running or starting, in this process or another one: a job that holds a slot
    (creations, wakes and every job that stops or starts an instance) while it runs and until the instance is
    observed after it ended, success or failure. `strict`, `snap`: see _counted."""
    with _JOBS_LOCK:
        held = list(_HELD.values())
    names, _, released = _counted(held, strict, snap)
    _forget(released)
    return names


def unsettled() -> list[str]:
    """Instances of jobs that have ended but wait for a read of the instance that began after the end (operators: the
    monitor is behind, stopped or cannot see the instance), or whose owner's lock cannot be tried."""
    with _JOBS_LOCK:
        held = list(_HELD.values())
    _, waiting, _ = _counted(held)
    return sorted(waiting)


def busy(instance: str) -> bool:
    """A job runs on `instance` now, in this or another worker process (it holds the instance's lock)."""
    return INSTANCE_LOCKS[instance].locked()


def unfinished(instance: str) -> bool:
    """A job for `instance` that is queued or running, in any worker process, or that holds the instance's lock: it
    may read the instance's settings while it runs."""
    return INSTANCE_LOCKS[instance].locked() or any(j.instance == instance for j in _live_jobs())


def any_unfinished() -> bool:
    """Whether any job is queued or running, in any worker process (a restart waits for them)."""
    return bool(ACTIVE_JOB) or bool(_live_jobs())


_REQUESTS = shared.SharedMap("job_requests")  # request key -> {"job": id}: claimed when the job is registered
REQUEST_SECONDS = 7 * 86400  # a claim outlives any job; it counts only while its job is queued or running


def _claim_request(key: str, job: Job) -> None:
    """Record that `job` is the job of request `key`, in the panel's storage (every worker process sees it)."""
    _REQUESTS.put(key, {"job": job.id, "expires": time.time() + REQUEST_SECONDS})


def same_request(key: str) -> Job | None:
    """The job started by the same request (web/v1/instances.py request_key) that is queued or running, in any worker
    process: a request sent twice (two tabs, a double click, a client that retries) answers with that job. The claim
    is written when the job is registered, under quotas.LOCK like this check, so two requests at once find it."""
    claim = _REQUESTS.get(key)
    if claim is not None:
        job_id = str(claim.get("job") or "")
        with _JOBS_LOCK:
            local = JOBS.get(job_id) or _HELD.get(job_id)
        if local is not None:
            if local.status in ("queued", "running"):
                return local
        else:
            record = storage().get(LIVE, job_id)
            if record is not None and _alive(record.get("owner")):
                return _from_record(record["job"])
    return next((j for j in _live_jobs() if j.request_key == key), None)


def find(job_id: str) -> Job | None:
    """The job `job_id` of this process, or as another worker process recorded it; None when unknown or too old."""
    with _JOBS_LOCK:
        local = JOBS.get(job_id) or _HELD.get(job_id)
    if local is not None:
        return local
    record = storage().get(LIVE, job_id) or storage().get(ENDED, job_id)
    return _from_record(record["job"]) if record else None


def all_jobs(instance: str | None = None) -> list[Job]:
    """Every job kept, of this process and the others, newest first; optionally of one instance."""
    with _JOBS_LOCK:
        found = {j.id: j for j in JOBS.values()}
    for collection in (ENDED, LIVE):
        for job_id, record in storage().all(collection).items():
            if job_id not in found and record.get("owner") != _me():
                found[job_id] = _from_record(record["job"])
    jobs = sorted(found.values(), key=lambda j: j.started, reverse=True)
    return [j for j in jobs if instance is None or j.instance == instance]


def generation(instance: str) -> int:
    """Changes whenever a job starts or ends on the instance: what is cached about an instance's code (its commits,
    its submodules) is valid only for one generation (web/v1/resources.py)."""
    return _GENERATIONS[instance]


def recent(instance: str | None = None, limit: int = 30) -> list[dict[str, Any]]:
    """Summaries of the most recent jobs (of every worker process), optionally for one instance only."""
    return [j.summary() for j in all_jobs(instance)[:limit]]


# ---------------------------------------------------------------- the jobs of every worker process

LIVE = "jobs_live"  # queued and running jobs, by id: {"owner": slots owner id, "job": {...}}
ENDED = "jobs_ended"  # ended jobs, by id; the newest KEEP_SHARED are kept
KEEP_SHARED = 600
_FIELDS = ("id", "instance", "action", "kind", "user", "status", "steps", "notes", "hint", "failure", "started",
           "finished", "expected_steps", "scope")  # fmt: skip
_ENDS = [0]


def _me() -> str | None:
    try:
        return slots.owner()
    except slots.Unavailable:
        return None


def _json_safe(value: Any) -> Any:
    try:
        return json.loads(json.dumps(value, default=str))
    except (TypeError, ValueError):
        return None


def _share(job: Job) -> None:
    """Keep the job's record for the other worker processes (what the API shows, and what they check: a job queued
    or running on an instance, a creation, the same request sent twice). Never fails the job."""
    if not job.shared or job.remote:
        return
    with job._share_lock:  # one write at a time, each with the job as it is then: an older copy never wins
        _write_record(job)


def _write_record(job: Job) -> None:
    try:
        record = {name: getattr(job, name) for name in _FIELDS}
        record["details"] = _json_safe(job.details) or {}
        record["request_key"] = job.request_key
        doc = _json_safe({"owner": _me(), "job": record})
        if job.status in ("queued", "running"):
            storage().put(LIVE, job.id, doc)
            return
        storage().put(ENDED, job.id, doc)
        storage().delete(LIVE, job.id)
        _ENDS[0] += 1
        if _ENDS[0] % 50 == 0:
            _prune_ended()
    except Exception as exc:  # noqa: BLE001 - the job runs whether or not its record could be kept
        log.warning("job %s: its shared record could not be written (%r)", job.id, exc)


def _prune_ended() -> None:
    ended = storage().all(ENDED)
    if len(ended) <= KEEP_SHARED:
        return
    oldest = sorted(ended, key=lambda k: float(ended[k]["job"].get("finished") or 0))
    for job_id in oldest[: len(ended) - KEEP_SHARED]:
        storage().delete(ENDED, job_id)


def _from_record(record: dict[str, Any]) -> Job:
    job = Job(str(record["instance"]), str(record["action"]), str(record["kind"]), str(record["user"]))
    for name in _FIELDS:
        if name in record:
            setattr(job, name, record[name])
    job.details = dict(record.get("details") or {})
    job._request_key = record.get("request_key")
    job.remote = True
    return job


def _alive(owner_id: str | None) -> bool:
    """Whether the process that recorded a job still runs (it keeps an flock on its owner file, core/slots.py)."""
    if not owner_id:
        return False
    with slots._dead(owner_id) as dead:
        return dead is False


def _others_live() -> list[Job]:
    """The queued and running jobs other worker processes recorded. A job of a process that ended (a restart, a
    crash) is recorded as failed and left out."""
    me = _me()
    found = []
    for job_id, record in storage().all(LIVE).items():
        owner = record.get("owner")
        if me is not None and owner == me:
            continue  # this process's own: JOBS has them
        if _alive(owner):
            found.append(_from_record(record["job"]))
            continue
        ended = {**record["job"], "status": "failed", "finished": record["job"].get("finished") or time.time(),
                 "hint": "The panel process that ran this job stopped (a restart or a crash)."}  # fmt: skip
        storage().put(ENDED, job_id, {**record, "job": ended})
        storage().delete(LIVE, job_id)
    return found


def _forget_in_child() -> None:
    """A forked child has none of the parent's threads: the parent's held jobs are not its own, and a lock copied
    while another thread held it would never be released."""
    global _JOBS_LOCK
    _HELD.clear()
    _JOBS_LOCK = threading.Lock()


os.register_at_fork(after_in_child=_forget_in_child)
