"""A failed job keeps its evidence: the last lines of the failed step, with secrets hidden, in the ended job's record
and the build's failure (FAILURE_LOG_LINES), shown only to people who may read the branch's logs. A failure that no
rule recognises is summed up by its last error line. A new branch's instance takes its Odoo version from the
branch's name when the modules do not settle it, and waits for a branch GitHub does not show yet. Docker and git
never run."""

from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from flask.testing import FlaskClient

from sudoo import projects
from sudoo.config import live
from sudoo.core import failure, hints, jobs
from sudoo.core.jobs import Job, JobError
from sudoo.instances import odoo, operations
from sudoo.projects import access, builds, module_versions
from sudoo.storage import storage

Client = tuple[FlaskClient, dict[str, str]]
TOKEN_URL = "https://x-access-token:ghs_abcdefghijklmnopqrstuvwxyz0123@github.com/acme/erp.git"


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    yield
    live.change(dict.fromkeys(live.overrides()))


def _wait(job: Job) -> None:
    deadline = time.time() + 5
    while job.status in ("queued", "running") or (job.status == "failed" and job.failure is None):
        assert time.time() < deadline, job.status
        time.sleep(0.01)


def _failing(lines: str, step: str = "Downloading the code") -> Any:
    def work(job: Job) -> None:
        job.step(step)
        job.write(lines)
        raise JobError("command failed: git clone")

    return work


SECRET_LINES = (
    f"$ git clone -b v20_car_rent_demo -- {TOKEN_URL} /opt/odoo/instances/erp-dev/addons\n"
    "Cloning into '/opt/odoo/instances/erp-dev/addons'...\n"
    "password=hunter2-very-secret\n"
    "Authorization: Bearer abcdefghijklmnop0123456789\n"
    "fatal: something unusual went wrong while talking to GitHub\n"
)


# ---------------------------------------------------------------- 1. the record keeps the redacted lines


def test_the_ended_record_keeps_the_last_lines_without_secrets() -> None:
    job = jobs.start("evidence-box", "Create instance", "create", _failing(SECRET_LINES), user="system")
    _wait(job)
    lines = job.failure["lines"]
    text = "\n".join(lines)
    assert "something unusual went wrong" in text
    assert "ghs_" not in text and "hunter2" not in text and "abcdefghijklmnop0123456789" not in text
    assert "/opt/odoo" not in text and "== Downloading" not in text
    # it survives a restart: the ended record in the panel's storage has it
    time.sleep(0.05)
    record = storage().get(jobs.ENDED, job.id)
    assert record is not None and record["job"]["failure"]["lines"] == lines
    assert jobs._from_record(record["job"]).failure["lines"] == lines


def test_only_the_last_lines_are_kept_and_zero_keeps_none() -> None:
    live.change({"failure_log_lines": 2})
    many = "".join(f"line {i}\n" for i in range(10)) + "fatal: the end\n"
    job = jobs.start("evidence-box", "Update", "update", _failing(many), user="admin1")
    _wait(job)
    assert job.failure["lines"][-1] == "fatal: the end" and len(job.failure["lines"]) == 2
    live.change({"failure_log_lines": 0})
    job = jobs.start("evidence-box", "Update", "update", _failing(many), user="admin1")
    _wait(job)
    assert "lines" not in job.failure


def test_an_error_raised_before_any_output_is_kept_too() -> None:
    def work(job: Job) -> None:
        job.step("Downloading the code")
        raise RuntimeError("the GitHub App's token could not be made")

    job = jobs.start("evidence-box", "Create instance", "create", work, user="system")
    _wait(job)
    assert any("token could not be made" in line for line in job.failure["lines"])
    assert "token could not be made" in job.failure["technical"]


def test_the_build_failure_keeps_the_lines() -> None:
    job = Job("evidence-box", "Create instance", "create", "system")
    job.status = "failed"
    job.failure = {"step": "x", "reason": "r", "kind": "other", "details": [], "repository": None, "lines": ["a"]}
    assert builds.build_failure(job, "failed", "r")["lines"] == ["a"]


# ---------------------------------------------------------------- 2. shown only with the logs permission


def test_the_job_api_shows_the_lines_only_with_the_logs_permission(
    admin: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _ = admin
    job = jobs.start("evidence-box", "Create instance", "create", _failing(SECRET_LINES), user="system")
    _wait(job)
    found = client.get(f"/api/v1/jobs/{job.id}").get_json()["data"]
    assert any("something unusual" in line for line in found["failure"]["lines"])
    assert "ghs_" not in str(found)
    real = access.allowed
    monkeypatch.setattr(access, "allowed", lambda user, right, *a, **k: right != "instances.logs" and real(user, right,
                                                                                                          *a, **k))  # fmt: skip
    hidden = client.get(f"/api/v1/jobs/{job.id}").get_json()["data"]
    assert hidden["failure"]["lines"] == [] and hidden["failure"]["details"] == []
    assert hidden["failure"]["reason"] == found["failure"]["reason"]  # the summary stays
    listed = client.get("/api/v1/jobs?instance=evidence-box").get_json()["data"]
    assert next(j for j in listed if j["id"] == job.id)["failure"]["lines"] == []


def test_the_build_history_shows_the_lines_only_with_the_logs_permission(
    admin: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    session, _ = admin
    made = projects.create(repository=f"Acme/evidence-{time.time_ns()}", odoo_version="19.0", edition="community",
                           origin="linked", user="admin1")  # fmt: skip
    try:
        builds.add_entry({"type": "build", "project": made["id"], "branch": "dev", "instance": "ev-x",
                          "status": "failed", "trigger": "create", "job": "j1", "result": "stopped",
                          "failure": {"step": "s", "reason": "stopped", "kind": "other", "details": [],
                                      "repository": None, "lines": ["fatal: kept line"]}})  # fmt: skip
        url = f"/api/v1/projects/{made['id']}/branches/dev/history"
        shown = session.get(url).get_json()["data"][0]["failure"]
        assert shown["lines"] == ["fatal: kept line"]
        real = access.allowed
        monkeypatch.setattr(access, "allowed", lambda user, right, *a, **k: right != "instances.logs" and real(
            user, right, *a, **k))  # fmt: skip
        hidden = session.get(url).get_json()["data"][0]["failure"]
        assert hidden["lines"] == [] and hidden["reason"] == "stopped"
    finally:
        builds.forget_project(made["id"])
        projects.remove(made["id"])


def test_the_failure_alert_gets_one_short_last_line(monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo.alerts import watch

    sent: list[Any] = []
    monkeypatch.setattr(watch, "send", lambda alert, *a: sent.append(alert))
    job = Job("evidence-box", "Create instance", "create", "system")
    job.status = "failed"
    job.hint = "Something"
    job.steps = [{"title": "Downloading the code", "status": "failed"}]
    job.failure = {"step": "s", "reason": "r", "kind": "other", "details": [], "repository": None,
                   "lines": ["one", "fatal: the last line " + "x" * 400]}  # fmt: skip
    watch.on_job_end(job)
    last = [d for d in sent[0].details if d.startswith("Last line: ")]
    assert len(last) == 1 and "fatal: the last line" in last[0] and len(last[0]) <= 220


# ---------------------------------------------------------------- 3. a summary without a rule


def test_the_general_hint_never_sends_people_to_the_servers_log() -> None:
    assert "server's log" not in hints.GENERAL_HINT
    assert all("server's log" not in hint for _pattern, hint in hints._HINTS)


def test_an_unknown_error_is_said_plainly_and_its_last_error_line_kept_apart() -> None:
    log = "\n== Downloading the code\n$ git clone x\nCloning into 'addons'...\nfatal: weird thing happened\n"
    described = failure.describe("Downloading the code", hints.GENERAL_HINT, log)
    assert described["reason"].startswith("Downloading the code stopped because of an error")
    assert "GitHub" not in described["reason"] and "fatal" not in described["reason"]
    assert described["technical"] == "fatal: weird thing happened"
    other = failure.describe("Starting Odoo", hints.GENERAL_HINT, "\n== Starting Odoo\nsomething odd\nerror: boom\n")
    assert other["reason"].startswith('The step "Starting Odoo" stopped') and "boom" not in other["reason"]
    assert other["technical"] == "error: boom"
    nothing = failure.describe("Starting Odoo", hints.GENERAL_HINT, "\n== Starting Odoo\n")
    assert nothing["reason"] == hints.GENERAL_HINT


def test_the_job_hint_is_the_summary_too() -> None:
    job = jobs.start("evidence-box", "Create instance", "create", _failing(SECRET_LINES), user="system")
    _wait(job)
    assert job.hint == job.failure["reason"]
    assert job.hint.startswith("Downloading the code stopped") and "GitHub" not in job.hint
    assert str(job.failure["technical"]).startswith("fatal: something unusual")


# ---------------------------------------------------------------- 5. the version of a new branch


@pytest.fixture
def offered(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(odoo, "versions", lambda: ["17.0", "18.0", "19.0", "20.0"])
    monkeypatch.setattr(module_versions, "_read", lambda repository, sha: {})


def _project() -> dict[str, Any]:
    return {"id": "erp", "repository": "Acme/ERP", "odoo_version": "19.0", "edition": "community",
            "branches": {}, "options": {}}  # fmt: skip


@pytest.mark.parametrize(
    ("branch", "version"),
    [("v20_car_rent_demo", "20.0"), ("20.0-fix", "20.0"), ("feature/v20.0-x", "20.0"), ("V18-demo", "18.0"),
     ("17.0", "17.0")],
)  # fmt: skip
def test_a_version_in_the_branch_name_is_used(offered: None, branch: str, version: str) -> None:
    chosen = module_versions.choose(_project(), branch, "a" * 40)
    assert chosen["version"] == version and chosen["from"] == "name"
    assert "name" in chosen["reason"] and "19.0" in chosen["reason"]


@pytest.mark.parametrize("branch", ["feature", "issue-1234", "v21_new", "release-2024", "v2-fix"])
def test_names_without_an_offered_version_keep_the_projects(offered: None, branch: str) -> None:
    assert module_versions.choose(_project(), branch, "a" * 40)["version"] == "19.0"


def test_the_name_rule_can_be_turned_off(offered: None) -> None:
    live.change({"project_version_from_branch_name": False})
    assert module_versions.choose(_project(), "v20_car_rent_demo", "a" * 40)["version"] == "19.0"


def test_without_the_branchs_commit_the_build_says_which_version_and_why(
    offered: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo.projects import automation, branches

    monkeypatch.setattr(branches, "heads", lambda project, refresh=False: ({}, None, None))
    project = {**_project(), "options": {"auto_development": True}}
    named = automation._version_for(project, "v20_car_rent_demo")
    assert named["version"] == "20.0" and named["from"] == "name"
    assert "not known yet" in named["reason"]
    plain = automation._version_for(project, "feature")
    assert plain["version"] == "19.0" and plain["from"] == "project"
    assert "not known yet" in plain["reason"] and "project's version 19.0" in plain["reason"]


# ---------------------------------------------------------------- 6. waiting for a new branch


def _record_waits(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """The seconds operations.py waits for, without waiting. Only its own `time` is replaced: time.sleep itself is
    shared by the whole process, so replacing that also records what background threads sleep."""
    waits: list[float] = []

    class Clock:
        sleep = staticmethod(waits.append)

        def __getattr__(self, name: str) -> Any:
            return getattr(time, name)

    monkeypatch.setattr(operations, "time", Clock())
    return waits


def test_a_new_branch_not_on_github_yet_is_tried_again(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[int] = []

    def clone(job: Job, repo: str, branch: str, target: Path, public: bool | None = None) -> None:
        calls.append(1)
        if len(calls) < 3:
            job.write(f"fatal: Remote branch {branch} not found in upstream origin\n")
            raise JobError("command failed: git clone")

    monkeypatch.setattr(operations.submodule_guard, "clone", clone)
    waits = _record_waits(monkeypatch)
    job = Job("evidence-box", "Create instance", "create", "system")
    job.step("Downloading the code")
    operations.clone_branch(job, {"repo": "https://github.com/acme/erp", "branch": "v20_x", "new_branch": True},
                            tmp_path / "addons")  # fmt: skip
    assert len(calls) == 3 and waits == [20, 40]


def test_a_new_branch_that_never_appears_says_so(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def clone(job: Job, repo: str, branch: str, target: Path, public: bool | None = None) -> None:
        job.write(f"fatal: Remote branch {branch} not found in upstream origin\n")
        raise JobError("command failed: git clone")

    monkeypatch.setattr(operations.submodule_guard, "clone", clone)
    waits = _record_waits(monkeypatch)
    live.change({"project_new_branch_commit_tries": 2, "project_new_branch_commit_wait_seconds": 5})
    job = Job("evidence-box", "Create instance", "create", "system")
    with pytest.raises(JobError) as raised:
        operations.clone_branch(job, {"repo": "https://github.com/acme/erp", "branch": "v20_x", "new_branch": True},
                                tmp_path / "addons")  # fmt: skip
    assert waits == [5]
    assert (
        raised.value.hint
        and "was not available in the code repository yet" in raised.value.hint
        and "2 tries" in raised.value.hint
    )


def test_other_failures_and_other_creations_are_not_tried_again(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls: list[int] = []

    def clone(job: Job, repo: str, branch: str, target: Path, public: bool | None = None) -> None:
        calls.append(1)
        job.write("fatal: Remote branch x not found in upstream origin\n" if len(calls) == 1 else "fatal: other\n")
        raise JobError("command failed: git clone")

    monkeypatch.setattr(operations.submodule_guard, "clone", clone)
    _record_waits(monkeypatch)
    job = Job("evidence-box", "Create instance", "create", "admin1")
    with pytest.raises(JobError):  # a person's creation: once
        operations.clone_branch(job, {"repo": "r", "branch": "x"}, tmp_path / "a")
    assert len(calls) == 1
    calls.clear()
    with pytest.raises(JobError):  # a new branch, then an error that waiting does not fix: stops there
        operations.clone_branch(job, {"repo": "r", "branch": "x", "new_branch": True}, tmp_path / "b")
    assert len(calls) == 2


def test_titles_that_named_a_tool_are_shown_in_plain_words_and_still_in_arabic() -> None:
    from sudoo.core.plain_titles import plain
    from sudoo.instances.job_titles_ar import translate

    job = Job("plain-titles", "Delete (branch deleted on GitHub)", "delete", "system")
    job.step("Downloading the code of Acme/shop (main) from GitHub")
    assert (
        job.action == "Delete (branch deleted)" and job.steps[0]["title"] == "Downloading the code of Acme/shop (main)"
    )
    assert plain("Checking GitHub for new code") == "Checking for new code" and plain("Restart") == "Restart"
    # a job kept from before still shows its title in plain words, translated
    assert translate("Downloading the code from GitHub") == translate("Downloading the code") == "تنزيل الشيفرة"
    assert "GitHub" not in failure.summary("Downloading the code from GitHub")
