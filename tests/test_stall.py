"""An instance that runs and answers nobody: working or stuck, on which module, and why (instances/stall.py and
odoo_stall.py). The reports in data/odoo_threads were written by an Odoo 20 whose module hung on purpose."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from sudoo import engines, frameworks
from sudoo.config import live
from sudoo.core.jobs import JobError
from sudoo.instances import logs, monitor, odoo, odoo_stall, stall, store
from sudoo.web.v1 import resources

NAME = "shop"
CHECK = stall.check
START = 1_000_000.0
REPORTS = Path(__file__).parent / "data" / "odoo_threads"


class App:
    """What the instance's framework says of it."""

    def __init__(self) -> None:
        self.at: float | None = None
        self.query = False
        self.why: dict[str, Any] | None = None
        self.asked = 0
        self.done: list[str] = []

    def progress(self, name: str) -> dict[str, Any] | None:
        if self.at is None:
            return None
        return {"module": "accountant", "number": 147, "of": 199, "since": START, "at": self.at}

    def database_works(self, name: str) -> bool:
        return self.query

    def stall_cause(self, name: str) -> dict[str, Any] | None:
        self.asked += 1
        return self.why

    def stall_ways(self, cause: dict[str, Any] | None) -> tuple[str, ...]:
        return odoo_stall.ways(cause)

    def unblock(self, job: Any, name: str, way: str) -> None:
        self.done.append(way)


@pytest.fixture(autouse=True)
def settings_as_they_were() -> Iterator[None]:
    yield
    live.change({"stall_watch": None, "stall_ask_where": None, "stall_end_program_minutes": None})


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch) -> Iterator[App]:
    found = App()
    # the panel's own loop may run already, started by another test: its rounds would count here too
    monkeypatch.setattr(stall, "check", lambda now=None: None)
    stall._CASES.clear()
    monkeypatch.setattr(frameworks, "of", lambda name: found)
    monkeypatch.setattr(monitor, "status", lambda name: "starting")
    # this instance alone: those that other tests leave behind would be looked at too
    monkeypatch.setattr(monitor, "STATUS", {NAME: {"load": 0.02}})
    yield found
    stall._CASES.clear()


def _state(at: float) -> str:
    CHECK(START + at)
    found = stall.of(NAME)
    assert found is not None
    return found["state"]


def test_one_that_does_nothing_is_stuck_after_its_minutes(app: App) -> None:
    app.why = {"kind": "print", "program": "wkhtmltopdf", "seconds": 200}
    assert _state(0) == "looking"
    assert _state(90) == "working"  # not known to hang yet
    assert app.asked == 0
    assert _state(180) == "stuck"
    assert stall.of(NAME)["cause"]["kind"] == "print"  # type: ignore[index]
    assert _state(200) == "stuck" and app.asked == 1  # the reason is not looked for in every round
    assert _state(500) == "stuck" and app.asked == 2
    assert _state(900) == "stuck" and app.asked == 2  # and less and less often
    assert _state(1100) == "stuck" and app.asked == 3


def test_a_reason_that_is_not_found_is_said_to_be_unknown(app: App) -> None:
    _state(0)
    assert _state(180) == "stuck"
    assert stall.of(NAME)["cause"] == {"kind": "unknown"}  # type: ignore[index]


def test_quiet_work_is_not_stuck(app: App) -> None:
    """A module whose data takes minutes writes nothing into the log, but uses the processor."""
    app.at = START
    monitor.STATUS[NAME]["load"] = 45.0
    assert [_state(at) for at in range(0, 900, 60)][1:] == ["working"] * 14
    assert app.asked == 0


def test_a_long_query_is_work_though_the_processor_rests(app: App) -> None:
    app.query = True
    assert [_state(at) for at in range(0, 900, 60)][1:] == ["working"] * 14


def test_a_moment_of_tidying_up_does_not_hide_that_it_hangs(app: App) -> None:
    for at in range(0, 180, 10):
        monitor.STATUS[NAME]["load"] = 30.0 if at == 60 else 0.1
        _state(at)
    monitor.STATUS[NAME]["load"] = 0.1
    assert _state(190) in ("working", "stuck")
    for at in range(200, 420, 10):
        last = _state(at)
    assert last == "stuck"


def test_what_was_not_measured_is_not_said_to_hang(app: App) -> None:
    monitor.STATUS[NAME]["load"] = None
    assert [_state(at) for at in range(0, 900, 60)][1:] == ["working"] * 14


def test_the_log_is_read_seldom_for_one_that_only_does_not_start(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    read: list[float] = []
    monkeypatch.setattr(app, "progress", lambda name: read.append(1))
    for at in range(0, 1200, 5):
        _state(at)
    assert len(read) <= 18 + 18


def test_a_loop_is_reported_after_a_long_time(app: App) -> None:
    monitor.STATUS[NAME]["load"] = 100.0
    app.at = START
    states = {at: _state(at) for at in range(0, 1900, 60)}
    assert states[1740] == "working" and states[1800] == "long"
    app.at = START + 1810  # its log says something again
    assert _state(1920) == "working" and stall.of(NAME)["cause"] is None  # type: ignore[index]


def test_one_that_answers_again_or_has_a_job_is_forgotten(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    _state(0)
    monkeypatch.setattr(monitor, "status", lambda name: "busy")
    CHECK(START + 10)
    assert stall.of(NAME) is None and stall.seen(NAME) == ()


def test_it_can_be_switched_off(app: App) -> None:
    _state(0)
    live.change({"stall_watch": False})
    CHECK(START + 10)
    assert stall.of(NAME) is None


def test_one_that_cannot_be_looked_at_does_not_end_the_round(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(monitor.STATUS, "another", {"load": 0.0})

    def progress(name: str) -> None:
        if name == NAME:
            raise OSError("no answer")

    monkeypatch.setattr(app, "progress", progress)
    for at in (0, 180):
        CHECK(START + at)
    assert stall.of("another")["state"] == "stuck"  # type: ignore[index]


@pytest.mark.parametrize(
    ("report", "kind", "line", "function"),
    [
        ("sleep", "sleep", 3, "by_sleep"),
        ("print", "helper", 5, "by_print"),
        ("outside", "outside", 7, "by_outside"),
        ("lock", "database", 11, "by_lock"),
    ],
)
def test_the_place_is_read_from_a_real_report(report: str, kind: str, line: int, function: str) -> None:
    found = odoo_stall.place_cause(odoo_stall.threads((REPORTS / f"{report}.txt").read_text().splitlines()))
    assert found == {
        "kind": kind, "module": "stall_probe", "file": "__init__.py", "line": line, "function": function,
    }  # fmt: skip


def test_a_report_without_a_place_says_nothing() -> None:
    assert odoo_stall.place_cause(odoo_stall.threads(["no report", 'File: "/a.py", line 1, in x'])) is None


def _process(pid: int, parent: int, name: str, age: int, odoo: bool = False, state: str = "S") -> dict[str, Any]:
    return {"pid": pid, "parent": parent, "name": name, "state": state, "age": age, "odoo": odoo}


def test_a_program_counts_only_when_it_is_old_and_the_applications_own() -> None:
    main = _process(7, 1, "python3", 5000, odoo=True)
    helper = odoo_stall.helper_cause
    assert helper([main, _process(9, 7, "wkhtmltopdf", 400)]) == {
        "kind": "print", "program": "wkhtmltopdf", "seconds": 400,
    }  # fmt: skip
    assert helper([main, _process(9, 7, "node", 400)])["kind"] == "helper"  # type: ignore[index]
    assert helper([main, _process(9, 7, "wkhtmltopdf", 20)]) is None  # it prints
    assert helper([main, _process(9, 1, "sh", 400)]) is None  # somebody's terminal
    assert helper([main, _process(9, 7, "wkhtmltopdf", 400, state="Z")]) is None  # ended


def test_a_query_that_waits_for_a_lock_is_no_work() -> None:
    waits = {"pid": 1, "state": "active", "waits": "Lock", "seconds": 40, "blocked_by": [2]}
    holds = {"pid": 2, "state": "idle in transaction", "waits": "Client", "seconds": 50, "blocked_by": []}
    assert not odoo_stall.works([waits, holds])
    assert odoo_stall.works([waits, {**holds, "state": "active", "waits": "IO"}])
    assert odoo_stall.lock_cause([waits, holds]) == {"kind": "database_lock", "waiting": 1, "seconds": 40}
    assert odoo_stall.lock_cause([holds]) is None


def test_memory_is_the_reason_only_when_there_is_none_left() -> None:
    assert odoo_stall.memory_cause(["960", "1000"]) == {"kind": "memory", "limit": 1000}
    assert odoo_stall.memory_cause(["900", "1000"]) is None
    assert odoo_stall.memory_cause(["900", "max"]) is None
    assert odoo_stall.memory_cause(["", ""]) is None


LOADING = "INFO logistic odoo.modules.loading: Loading module accountant (147/199)"


@pytest.mark.parametrize(
    ("lines", "found"),
    [
        ([LOADING], ("accountant", 147, 199, 1.0)),
        ([LOADING, "INFO logistic odoo.modules.loading: loading accountant/views/partner_views.xml", "INFO x: y"],
         ("accountant", 147, 199, 2.0)),
        ([LOADING, "INFO logistic odoo.modules.loading: Module accountant loaded in 3.85s, 854 queries"],
         ("accountant", 147, 199, 2.0)),
        # it ended, or the application started again since
        ([LOADING, "INFO logistic odoo.modules.loading: Modules loaded."], None),
        ([LOADING, "INFO ? odoo.service.server: HTTP service (werkzeug) running on x:8069"], None),
        ([LOADING, "INFO ? odoo.service.server: HTTP service running on 0.0.0.0:8069"], None),
        # an ordinary start
        (["INFO logistic odoo.modules.loading: loading 22 modules..."], None),
        # goes on after an install that died
        (["WARNING logistic odoo.addons.base.models.ir_cron: Skipping database logistic because of modules to "
          "install/upgrade/remove."], None),
    ],
)  # fmt: skip
def test_the_log_tells_the_module_an_install_is_at(
    monkeypatch: pytest.MonkeyPatch, lines: list[str], found: tuple[str, int, int, float] | None
) -> None:
    text = "".join(f"1970-01-01T00:00:0{i}.0Z 2026-12-27 08:58:55,569 7 {line}\n" for i, line in enumerate(lines, 1))
    # the log arrives on the standard error of the command
    monkeypatch.setattr(
        logs,
        "odoo_log_command",
        lambda name, tail, since=None: ["python3", "-c", "import sys; sys.stderr.write(sys.argv[1])", text],
    )
    at = odoo_stall.progress(NAME)
    assert (at and (at["module"], at["number"], at["of"], at["at"])) == found
    monkeypatch.setattr(logs, "odoo_log_command", lambda name, tail, since=None: ["false"])
    assert odoo_stall.progress(NAME) is None


class Asked:
    """An engine whose commands answer with what the test says."""

    def __init__(self, processes: str, sessions: str = "[]") -> None:
        self.answers = {"odoo": processes, "db": sessions}
        self.commands: list[tuple[str, ...]] = []

    def exec_cmd(self, name: str, service: str, *args: str, stdin: bool = False) -> list[str]:
        self.commands.append((service, *args))
        return ["printf", "%s", self.answers[service]]


def _asked(monkeypatch: pytest.MonkeyPatch, engine: Asked, report: str | None) -> None:
    monkeypatch.setattr(engines, "of", lambda name: engine)
    monkeypatch.setattr(odoo_stall.time, "sleep", lambda seconds: None)
    lines = (REPORTS / f"{report}.txt").read_text().splitlines() if report else []
    monkeypatch.setattr(odoo_stall, "_log", lambda name, lines_=0, since=None: [(1.0, line) for line in lines])


HANGS_ON_A_PRINT = (
    '{"processes": [{"pid": 7, "parent": 1, "name": "python3", "state": "S", "age": 900, "odoo": true},'
    ' {"pid": 9, "parent": 7, "name": "wkhtmltopdf", "state": "S", "age": 400, "odoo": false}], "memory": ["", ""]}'
)
A_LOCK = '[{"pid": 1, "state": "active", "waits": "Lock", "seconds": 40, "blocked_by": [2]}]'


def test_the_reason_and_the_place_together(monkeypatch: pytest.MonkeyPatch) -> None:
    # others wait for what the installation locked: that is not why it hangs
    _asked(monkeypatch, engine := Asked(HANGS_ON_A_PRINT, A_LOCK), "print")
    assert odoo_stall.cause(NAME) == {
        "kind": "print", "program": "wkhtmltopdf", "seconds": 400,
        "module": "stall_probe", "file": "__init__.py", "line": 5, "function": "by_print",
    }  # fmt: skip
    assert engine.commands[0][-1] == "dump"
    _asked(monkeypatch, Asked('{"processes": [], "memory": ["", ""]}', A_LOCK), "lock")
    found = odoo_stall.cause(NAME)
    assert found is not None and (found["kind"], found["line"]) == ("database_lock", 11)


def test_without_asking_the_application_nothing_is_sent_to_it(monkeypatch: pytest.MonkeyPatch) -> None:
    live.change({"stall_ask_where": False})
    _asked(monkeypatch, engine := Asked(HANGS_ON_A_PRINT), "print")
    assert odoo_stall.cause(NAME) == {"kind": "print", "program": "wkhtmltopdf", "seconds": 400}
    assert all("dump" not in command for command in engine.commands)


def test_an_instance_that_answers_no_question_has_no_known_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    _asked(monkeypatch, Asked("", ""), None)
    assert odoo_stall.cause(NAME) is None and odoo_stall.database_works(NAME) is False


def test_the_api_says_what_it_does(app: App) -> None:
    app.at = START
    app.why = {"kind": "sleep"}
    assert resources.not_answering(NAME) is None
    _state(0)
    _state(180)
    found = resources.not_answering(NAME)
    assert found is not None and found["state"] == "stuck" and found["cause"] == {"kind": "sleep"}
    assert found["since"] == "1970-01-12T13:46:40Z"
    assert found["progress"] == {"module": "accountant", "number": 147, "of": 199, "since": found["since"]}


# ---------------------------------------------------------------- ways out


@pytest.mark.parametrize(
    ("cause", "ways"),
    [
        ({"kind": "print", "program": "wkhtmltopdf"}, ("end_program", "start_clean")),
        ({"kind": "database_lock", "waits": True}, ("end_change", "start_clean")),
        ({"kind": "database_lock"}, ("start_clean",)),  # others wait for what the installation itself holds
        ({"kind": "unknown"}, ("start_clean",)),
        (None, ("start_clean",)),
    ],
)
def test_what_can_be_done_fits_the_reason(cause: dict[str, Any] | None, ways: tuple[str, ...]) -> None:
    assert odoo_stall.ways(cause) == ways


def test_nothing_is_offered_before_it_is_stuck(app: App) -> None:
    app.why = {"kind": "print", "program": "wkhtmltopdf"}
    _state(0)
    _state(90)
    assert stall.ways(NAME) == () and stall.ways("other") == ()
    _state(180)
    assert stall.ways(NAME) == ("end_program", "start_clean")


def test_a_program_is_ended_by_itself_only_when_that_is_set(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo.core import jobs

    started: list[Any] = []
    monkeypatch.setattr(jobs, "start", lambda name, title, kind, fn, *args, **more: started.append((title, args)))
    app.why = {"kind": "print", "program": "wkhtmltopdf"}
    _state(0)
    _state(3600)
    assert not started
    live.change({"stall_end_program_minutes": 10})
    _state(3660)
    _state(3720)  # a try that did not help is not repeated: a person decides
    assert started == [("Get it answering again (automatic)", (NAME, "end_program"))]


def test_nothing_else_is_done_by_itself(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo.core import jobs

    monkeypatch.setattr(jobs, "start", lambda *args, **more: pytest.fail("started by itself"))
    live.change({"stall_end_program_minutes": 1})
    for why in ({"kind": "sleep"}, {"kind": "database_lock", "waits": True}, None):
        stall._CASES.clear()
        app.why = why
        _state(0)
        _state(3600)


def _run_end(pid: int, started: str) -> int:
    return subprocess.run([sys.executable, "-I", "-c", odoo_stall._END, str(pid), started]).returncode


def _started(pid: int) -> str:
    return Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()[19]


@pytest.mark.skipif(not Path("/proc/self/stat").exists(), reason="reads /proc")
def test_a_program_ends_with_all_it_started_and_no_other() -> None:
    other = subprocess.Popen(["sleep", "60"])
    program = subprocess.Popen(["sh", "-c", "sleep 60 & echo $!; wait"], stdout=subprocess.PIPE, text=True)
    try:
        assert program.stdout is not None
        inner = int(program.stdout.readline())
        assert _run_end(program.pid, "1") == 3 and program.poll() is None  # another process has that number now
        assert _run_end(program.pid, _started(program.pid)) == 0
        assert program.wait(5) != 0
        assert program.stdout.read() == ""  # nobody holds its output any more, which Odoo waits for
        state = Path(f"/proc/{inner}/stat")
        assert not state.exists() or state.read_text().rpartition(")")[2].split()[0] == "Z"
        assert other.poll() is None
    finally:
        other.kill()
        other.wait()
        program.kill()


class Job:
    def __init__(self) -> None:
        self.steps: list[str] = []
        self.notes: list[str] = []

    def step(self, title: str) -> None:
        self.steps.append(title)

    def note(self, text: str, level: str = "info") -> None:
        self.notes.append(text)

    def write(self, text: str) -> None: ...

    def run_unchecked(self, command: list[str], timeout: float | None = None) -> int:
        pytest.fail("ran something")


def test_one_that_answers_again_is_left_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(store, "read_env", lambda name: {"ODOO_PORT": "1"})
    monkeypatch.setattr(odoo, "wait_until_ready", lambda *args, **more: True)
    job = Job()
    odoo_stall.unblock(job, NAME, "start_clean")  # type: ignore[arg-type]
    assert job.steps == [] and "Nothing was changed" in job.notes[0]


@pytest.mark.parametrize("way", ["end_program", "end_change"])
def test_what_is_not_there_any_more_is_not_ended(way: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(store, "read_env", lambda name: {"ODOO_PORT": "1"})
    monkeypatch.setattr(odoo, "wait_until_ready", lambda *args, **more: False)
    monkeypatch.setattr(odoo_stall, "_look", lambda name, *ask: {"processes": [], "memory": ["", ""]})
    monkeypatch.setattr(odoo_stall, "cause", lambda name: {"kind": "database_lock"})
    monkeypatch.setattr(odoo_stall, "_sql", lambda *args: pytest.fail("changed something"))
    with pytest.raises(JobError, match="Nothing was changed"):
        odoo_stall.unblock(Job(), NAME, way)  # type: ignore[arg-type]
