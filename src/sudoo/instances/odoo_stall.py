"""What an Odoo that answers nobody does, and why it hangs (instances/stall.py asks).

Everything is read inside the instance's own services, the same way on every engine:

    progress      its log: the module it installs or updates, and how many there are
    works         its database: whether a query runs that does not wait for a lock
    cause         memory, locks in the database, programs it started and waits for, and the place in the code: Odoo
                  writes where each of its threads stands into its log when it gets the signal QUIT, and goes on. The
                  signal is sent only to a process that handles it: any other would end.

And what gets it out of there, when somebody asks for it (`unblock`). Each looks again first and touches only what it
found:

    end_program   ends the one program it waits for, with what that started. An installation that takes this for a
                  failure ends, and Odoo puts all of its modules back.
    end_change    ends the open change in the database that Odoo waits for and that does nothing itself.
    start_clean   stops Odoo, puts back the modules that were being installed, updated or removed, and starts it. A plain
                  restart would begin the same work again and stop at the same place.
"""

from __future__ import annotations

import json
import re
import subprocess
import time
from collections.abc import Iterable
from typing import TYPE_CHECKING, Any

from sudoo.config import settings
from sudoo.core.jobs import JobError

if TYPE_CHECKING:
    from sudoo.core.jobs import Job

_TIMEOUT = 15  # seconds each question may take
_ANSWER_SECONDS = 6  # how long the report of the threads is waited for
LOADING = re.compile(r"\bodoo\.modules\.loading: Loading module (\w+) \((\d+)/(\d+)\)")

# Processes of the service, with python, which Odoo's image has: id, parent, name, age in seconds, whether it
# handles the signal QUIT, and memory of the service. Given "dump", the signal goes to those that handle it.
_LOOK = r"""
import json, os, signal, sys
tick, up, found = os.sysconf("SC_CLK_TCK"), float(open("/proc/uptime").read().split()[0]), []
def read(path):
    try:
        return open(path).read().strip()
    except OSError:
        return ""
for pid in filter(str.isdigit, os.listdir("/proc")):
    if int(pid) == os.getpid():
        continue
    stat = read(f"/proc/{pid}/stat")
    if not stat:
        continue
    name, rest = stat[stat.index("(") + 1:stat.rindex(")")], stat[stat.rindex(")") + 2:].split()
    caught = [l.split()[1] for l in read(f"/proc/{pid}/status").splitlines() if l.startswith("SigCgt")]
    quits = bool(caught and int(caught[0], 16) >> (signal.SIGQUIT - 1) & 1)
    # "/usr/bin/python3 /usr/bin/odoo ..." is named after either; its workers may name themselves "odoo: ..."
    odoo = name.startswith(("python", "odoo")) and "odoo" in read(f"/proc/{pid}/cmdline")
    found.append({"pid": int(pid), "parent": int(rest[1]), "name": name, "state": rest[0],
                  "started": rest[19], "age": int(up - int(rest[19]) / tick), "odoo": odoo})
    if sys.argv[1:] == ["dump"] and odoo and quits:
        os.kill(int(pid), signal.SIGQUIT)
# what programs hold; files kept in memory do not count, they make room by themselves
held = [l.split()[1] for l in read("/sys/fs/cgroup/memory.stat").splitlines() if l.startswith("anon ")]
memory = [held[0] if held else "", read("/sys/fs/cgroup/memory.max")]
print(json.dumps({"processes": found, "memory": memory}))
"""

# One line for each connection of the instance's databases: state, what it waits for, seconds since that began, and
# how many others wait for it
_SESSIONS = """
SELECT json_agg(s) FROM (
  SELECT pid, state, coalesce(wait_event_type, '') AS waits,
         extract(epoch FROM now() - state_change)::int AS seconds, pg_blocking_pids(pid) AS blocked_by
  FROM pg_stat_activity WHERE backend_type = 'client backend' AND pid <> pg_backend_pid()
) s"""


def _asked(command: list[str]) -> str:
    """The standard output of `command`, or "" when it fails or takes too long."""
    try:
        done = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=_TIMEOUT)
    except (subprocess.TimeoutExpired, OSError):
        return ""
    return done.stdout if done.returncode == 0 else ""


def _log(name: str, lines: int = 2000, since: str | None = None) -> list[tuple[float, str]]:
    """The last lines of Odoo's log, each with its time."""
    from sudoo.instances import logs

    try:
        done = subprocess.run(
            logs.odoo_log_command(name, lines, since=since),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", timeout=_TIMEOUT,
        )  # fmt: skip
    except (subprocess.TimeoutExpired, OSError):
        return []
    found = []
    for line in done.stdout.splitlines() if done.returncode == 0 else ():
        stamp, text = logs.split_stamp(line)
        at = logs.parse_time(stamp) if stamp else None
        if at:
            found.append((at.timestamp(), text))
    return found


def progress(name: str) -> dict[str, Any] | None:
    """The module Odoo installs or updates: {"module", "number", "of", "since", "at" (the last sign of it in the log)};
    None when its log does not say so, or says that it ended."""
    from sudoo.instances import odoo

    last = None
    for at, text in reversed(_log(name)):
        if "odoo.modules.loading: Modules loaded." in text or "odoo.service.server: HTTP service" in text:
            return None
        if last is None and odoo.MODULE_WORK.search(text):
            last = at
        found = LOADING.search(text)
        if found:
            module, number, of = found.groups()
            return {"module": module, "number": int(number), "of": int(of), "since": at, "at": last or at}
    return None


def _sessions(name: str) -> list[dict[str, Any]] | None:
    from sudoo import engines

    text = _asked(
        engines.of(name).exec_cmd(name, "db", "psql", "-U", "odoo", "-d", "postgres", "-X", "-A", "-t", "-c", _SESSIONS)
    )
    try:
        return json.loads(text) or []
    except ValueError:
        return None


def works(sessions: Iterable[dict[str, Any]]) -> bool:
    return any(one["state"] == "active" and one["waits"] != "Lock" for one in sessions)


def database_works(name: str) -> bool:
    """Whether a query of the instance runs in its database now, and does not wait for a lock."""
    return works(_sessions(name) or [])


def lock_cause(sessions: list[dict[str, Any]]) -> dict[str, Any] | None:
    """A lock others wait for in the database: how many wait, and since when; who holds it does not wait itself."""
    waiting = [one for one in sessions if one["blocked_by"]]
    if not waiting:
        return None
    return {"kind": "database_lock", "waiting": len(waiting), "seconds": max(one["seconds"] for one in waiting)}


def _program(processes: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The oldest program Odoo started and did not end, when it runs for STALL_MINUTES at least."""
    own = {one["pid"] for one in processes if one["odoo"]}
    old = [
        one for one in processes
        if one["parent"] in own and not one["odoo"] and one["state"] != "Z" and one["age"] >= settings.stall_minutes * 60
    ]  # fmt: skip
    return max(old, key=lambda one: one["age"], default=None)


def helper_cause(processes: list[dict[str, Any]]) -> dict[str, Any] | None:
    oldest = _program(processes)
    if oldest is None:
        return None
    kind = "print" if oldest["name"].startswith(("wkhtmlto", "paper-muncher")) else "helper"
    return {"kind": kind, "program": oldest["name"], "seconds": oldest["age"]}


def memory_cause(memory: list[str]) -> dict[str, Any] | None:
    used, limit = memory
    if used.isdigit() and limit.isdigit() and int(used) >= 0.95 * int(limit):
        return {"kind": "memory", "limit": int(limit)}
    return None


_FRAME = re.compile(r'^File: "(?P<path>[^"]+)", line (?P<line>\d+), in (?P<function>\S+)')
_ADDON = re.compile(
    r"/(?:addons|extra-addons|enterprise-addons|addons/\d+\.\d+)/(?P<module>[a-z0-9_]+)/(?P<file>.+\.py)$"
)
# what a thread that waits stands in, from the innermost frame outwards
_WAITS = (
    ("helper", re.compile(r"/subprocess\.py$")),
    (
        "outside",
        re.compile(
            r"/(?:ssl|socket|smtplib|imaplib|poplib|ftplib)\.py$|/http/client\.py$|/(?:urllib3|requests|paramiko)/"
        ),
    ),
    ("database", re.compile(r"/odoo/sql_db\.py$|/psycopg2?/")),
)


# the last line of code, when it calls something that has no place of its own
_ENDS = (
    ("sleep", re.compile(r"\bsleep\(")),
    ("outside", re.compile(r"\.(?:recv|recv_into|recvfrom|accept|connect|sendall)\(")),
)


def threads(lines: Iterable[str]) -> list[list[dict[str, Any]]]:
    """The threads of a report of Odoo's (dumpstacks), each its frames from the outermost to the innermost."""
    found: list[list[dict[str, Any]]] = []
    for line in lines:
        text = line.strip()
        if text.startswith("# Thread:") or "# Thread:" in text:
            found.append([])
            continue
        frame = _FRAME.match(text)
        if frame and found:
            found[-1].append({**frame.groupdict(), "line": int(frame["line"]), "text": ""})
        elif found and found[-1] and not found[-1][-1]["text"]:
            found[-1][-1]["text"] = text  # the line of code itself comes after its place
    return found


def place_cause(found: list[list[dict[str, Any]]]) -> dict[str, Any] | None:
    """Where the thread stands that the others wait for: the one that installs modules, else the one deepest in a
    module's code. {"kind": what it waits for, "module", "file", "line", "function"}."""

    def installs(frames: list[dict[str, Any]]) -> bool:
        return any(f["path"].endswith("/odoo/modules/loading.py") for f in frames)

    def of_module(frames: list[dict[str, Any]]) -> list[dict[str, Any]]:
        # Odoo's own addons "base" and "web" are in every request's way: the module that was called says more
        return [f for f in frames if (m := _ADDON.search(f["path"])) and m["module"] not in ("base", "web", "bus")]

    busy = [frames for frames in found if frames and not any(f["function"] == "dumpstacks" for f in frames)]
    chosen = max(busy, key=lambda frames: (installs(frames), len(of_module(frames)), len(frames)), default=None)
    if chosen is None or not (installs(chosen) or of_module(chosen)):
        return None
    kind = next(
        (kind for kind, where in _WAITS if any(where.search(f["path"]) for f in chosen[-12:])),
        next((kind for kind, code in _ENDS if code.search(chosen[-1]["text"])), "code"),
    )
    own = [f for f in of_module(chosen) if "/usr/lib/" not in f["path"]] or of_module(chosen)
    if not own:
        return {"kind": kind}
    at = _ADDON.search(own[-1]["path"])
    assert at is not None
    return {
        "kind": kind,
        "module": at["module"],
        "file": at["file"],
        "line": own[-1]["line"],
        "function": own[-1]["function"],
    }


def _look(name: str, *ask: str) -> dict[str, Any]:
    from sudoo import engines

    try:
        return json.loads(_asked(engines.of(name).exec_cmd(name, "odoo", "python3", "-I", "-c", _LOOK, *ask)))
    except ValueError:
        return {"processes": [], "memory": ["", ""]}


def cause(name: str) -> dict[str, Any] | None:
    """Why the instance's Odoo hangs, as well as can be told: {"kind", ...}, or None. "waits": the place itself waits
    for the lock, rather than others for what an installation locked."""
    started = time.time()
    ask = ["dump"] if settings.stall_ask_where else []
    seen = _look(name, *ask)
    place = None
    if ask:
        since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(started - 1))
        for _ in range(_ANSWER_SECONDS):  # it answers between two steps of its code
            time.sleep(1)
            if place := place_cause(threads(text for _, text in _log(name, since=since))):
                break
    helper = helper_cause(seen["processes"])
    if found := memory_cause(seen["memory"]):
        return {**(place or {}), **found}
    if place and place["kind"] == "helper":
        return {**place, **(helper or {})}  # "print" when that program prints
    # Others wait for what an install locked, whatever it hangs on: a lock is the reason only when the place is not
    # known, or when it is that place that waits for the database
    if place is None or place["kind"] in ("database", "code"):
        found = lock_cause(_sessions(name) or [])
        if found and place and place["kind"] == "database":
            found["waits"] = True
        return {**(place or {}), **found} if found else place or helper
    return place


# ---------------------------------------------------------------- ways out


def ways(found: dict[str, Any] | None) -> tuple[str, ...]:
    """What `unblock` can do about this cause, the least first."""
    found = found or {}
    least = ("end_program",) if found.get("program") else ("end_change",) if found.get("waits") else ()
    return (*least, "start_clean")


# Ends one process and all it started (a program behind a shell keeps its output open, which Odoo waits for). The
# process is named by its id and its start: a number that was given to another one since is left alone.
_END = r"""
import os, signal, sys, time
def stat(pid):
    try:
        rest = open(f"/proc/{pid}/stat").read().rpartition(")")[2].split()
    except OSError:
        return None
    return None if rest[0] == "Z" else (int(rest[1]), rest[19])
first = int(sys.argv[1])
if (stat(first) or (0, ""))[1] != sys.argv[2]:
    sys.exit(3)
seen = {int(p): s for p in os.listdir("/proc") if p.isdigit() and (s := stat(p))}
ours = {first}
while more := {p for p, (parent, _) in seen.items() if parent in ours} - ours:
    ours |= more
def left():
    return [p for p in ours if p in seen and (stat(p) or (0, ""))[1] == seen[p][1]]
for number, seconds in ((signal.SIGTERM, 5), (signal.SIGKILL, 5)):
    for pid in left():
        try:
            os.kill(pid, number)
        except ProcessLookupError:
            pass
    until = time.time() + seconds
    while left() and time.time() < until:
        time.sleep(0.1)
sys.exit(4 if left() else 0)
"""

# The changes others wait for, that wait for nothing themselves and are not at work
_END_CHANGE = """
SELECT count(*) FILTER (WHERE pg_terminate_backend(a.pid)) FROM pg_stat_activity a
WHERE a.backend_type = 'client backend' AND a.state LIKE 'idle in transaction%' AND cardinality(pg_blocking_pids(a.pid)) = 0
  AND a.pid IN (SELECT unnest(pg_blocking_pids(b.pid)) FROM pg_stat_activity b)"""

CHANGED = "It does something else now than when you were asked. Nothing was changed: look at its page again."


def unblock(job: Job, name: str, way: str) -> None:
    from sudoo.instances import odoo, store

    env = store.read_env(name)
    if odoo.wait_until_ready(env["ODOO_PORT"], 1, **odoo.host_option(env)):
        job.note("It answers again by itself. Nothing was changed.")
        return
    {"end_program": _end_program, "end_change": _end_change, "start_clean": _start_clean}[way](job, name)
    if way == "start_clean":
        return  # it waited already
    job.step("Waiting for the answer")
    if odoo.wait_until_ready(env["ODOO_PORT"], 60, **odoo.host_option(env)):
        job.note("It answers again. If it was installing apps, look in Apps which of them are installed now.")
    else:
        job.note("It does not answer yet: it may go on with its work, or stop at the next place. Its page says which.",
                 "warning")  # fmt: skip


def _end_program(job: Job, name: str) -> None:
    from sudoo import engines

    job.step("Ending the program it waits for")
    found = _program(_look(name)["processes"])
    if found is None:
        raise JobError(CHANGED)
    command = engines.of(name).exec_cmd(name, "odoo", "python3", "-I", "-c", _END, str(found["pid"]), found["started"])
    code = job.run_unchecked(command, timeout=30)
    if code == 3:
        raise JobError(CHANGED)
    if code:
        raise JobError("The program could not be ended.")
    job.write(f"Ended {found['name']}, which ran for {found['age']} seconds.\n")


def _end_change(job: Job, name: str) -> None:
    job.step("Ending the change its database waits for")
    if not (cause(name) or {}).get("waits"):
        raise JobError(CHANGED)
    ended = _sql(name, "postgres", _END_CHANGE)
    if not ended.isdigit() or ended == "0":
        raise JobError(CHANGED)
    job.write(f"Ended {ended} open change(s); what they had not saved is undone.\n")


def _sql(name: str, database: str, statement: str) -> str:
    from sudoo import engines

    options = ("-U", "odoo", "-d", database, "-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1")
    return _asked(engines.of(name).exec_cmd(name, "db", "psql", *options, "-c", statement)).strip()


_CLOSE = """SELECT count(pg_terminate_backend(pid)) FROM pg_stat_activity
WHERE datname = current_database() AND backend_type = 'client backend' AND pid <> pg_backend_pid()"""
_PUT_BACK = """SET lock_timeout = '10s';
WITH pending AS (SELECT id, name, state FROM ir_module_module WHERE state IN ('to install', 'to upgrade', 'to remove')),
done AS (UPDATE ir_module_module m SET state = CASE p.state WHEN 'to install' THEN 'uninstalled' ELSE 'installed' END
         FROM pending p WHERE m.id = p.id RETURNING m.name)
SELECT 'back:' || coalesce(string_agg(name, ', ' ORDER BY name), '') FROM done"""


def put_back(name: str, database: str) -> list[str]:
    """What Odoo itself does with the modules an installation did not finish; which those were. Odoo must be stopped."""
    _sql(name, database, _CLOSE)  # what the stopped Odoo left open would hold the list of modules
    answer = _sql(name, database, _PUT_BACK)
    if not answer.startswith("back:"):
        raise JobError(
            "The modules that were not finished could not be put back, so Odoo may stop at the same place again."
        )
    return [one for one in answer.removeprefix("back:").split(", ") if one]


def _start_clean(job: Job, name: str) -> None:
    """What Odoo itself does after an installation that failed, which one that hangs never gets to."""
    from sudoo import engines
    from sudoo.instances import odoo, operations

    job.step("Stopping Odoo")
    engines.of(name).stop(job, name, "odoo")
    try:
        job.step("Putting back the modules that were not finished")
        back = []
        for database in odoo.databases(name):
            back += put_back(name, database)
    finally:
        job.step("Starting Odoo")
        operations._start_odoo(job, name)
    if back:
        shown = ", ".join(back[:20]) + (f" and {len(back) - 20} more" if len(back) > 20 else "")
        job.note(f"Not finished, and put back as they were before: {shown}. What was finished stays installed.")
