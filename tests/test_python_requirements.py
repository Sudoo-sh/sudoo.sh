"""Python requirements of an instance's code (instances/python_requirements.py): which requirements.txt files are
read, the panel's rules for their lines, the one-off container that installs them (recorded, never run here), the
build's failure when pip fails, the per-project switch, and the user site made before Odoo starts."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from sudoo import engines, projects
from sudoo.config import live
from sudoo.core import failure, jobs
from sudoo.core.hints import specific_hint
from sudoo.core.state import STATE
from sudoo.instances import operations, python_requirements, store
from sudoo.projects import build_options, builds

NAME = "reqs"


def _write(root: Path, files: dict[str, str]) -> Path:
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return root


@pytest.fixture(autouse=True)
def _settings() -> Iterator[None]:
    yield
    live.change(dict.fromkeys(live.overrides()))


# ---------------------------------------------------------------- which files


def test_the_root_every_module_and_every_folder_of_modules_including_submodules(tmp_path: Path) -> None:
    code = _write(
        tmp_path,
        {
            "requirements.txt": "hijridate\n",
            "shop/__manifest__.py": "{}",
            "shop/requirements.txt": "qrcode\n",
            "plain/__manifest__.py": "{}",
            "third_party/requirements.txt": "phonenumbers\n",  # a submodule's root, a folder of modules
            "third_party/partner_x/__manifest__.py": "{}",
            "third_party/partner_x/requirements.txt": "pycountry\n",
            "docs/requirements.txt": "sphinx\n",  # not a folder of modules: not read
            "node_modules/x/requirements.txt": "no\n",
            "shop/tests/requirements.txt": "inside a module: not read\n",
        },
    )
    assert python_requirements.collect(code) == [
        "requirements.txt",
        "shop/requirements.txt",
        "third_party/requirements.txt",
        "third_party/partner_x/requirements.txt",
    ]


def test_a_link_out_of_the_repository_is_not_read(tmp_path: Path) -> None:
    outside = _write(tmp_path / "outside", {"requirements.txt": "secret\n"})
    code = _write(tmp_path / "code", {"shop/__manifest__.py": "{}"})
    (code / "requirements.txt").symlink_to(outside / "requirements.txt")
    assert python_requirements.collect(code) == []


# ---------------------------------------------------------------- the rules


def test_the_files_become_one_text_with_each_file_named_and_includes_read(tmp_path: Path) -> None:
    code = _write(
        tmp_path,
        {
            "requirements.txt": "# the base\nhijridate==2.5.0  # dates\n-r more/base.txt\n",
            "more/base.txt": "--extra-index-url https://pypi.example.com/simple\nqrcode>=7 \\\n  ; python_version>'3'\n",
            "shop/__manifest__.py": "{}",
            "shop/requirements.txt": "hijridate==2.5.0\n",
        },
    )
    text = python_requirements.check(code, python_requirements.collect(code))
    assert text.splitlines() == [
        "# requirements.txt",
        "hijridate==2.5.0",
        "# more/base.txt",
        "--extra-index-url https://pypi.example.com/simple",
        "qrcode>=7    ; python_version>'3'",
        "# shop/requirements.txt",  # its line was given already
    ]


@pytest.mark.parametrize(
    ("line", "said"),
    [
        ("-e git+https://github.com/x/y#egg=y", "the option -e is not accepted"),
        ("-c constraints.txt", "the option -c is not accepted"),
        ("./vendor/lib", "a local path"),
        ("file:///tmp/x.whl", "a local path"),
        ("-r ../../etc/passwd", "not in the repository"),
    ],
)
def test_lines_that_would_install_from_outside_the_panels_control_are_refused(
    tmp_path: Path, line: str, said: str
) -> None:
    code = _write(tmp_path, {"requirements.txt": f"hijridate\n{line}\n"})
    with pytest.raises(python_requirements.Refused, match=said):
        python_requirements.check(code, ["requirements.txt"])


def test_pinned_only_hashes_allow_and_deny_are_the_admins_rules(tmp_path: Path) -> None:
    code = _write(tmp_path, {"requirements.txt": "hijridate>=2\n"})
    python_requirements.check(code, ["requirements.txt"])  # nothing set: accepted
    live.change({"requirements_pinned_only": True})
    with pytest.raises(python_requirements.Refused, match=r"requirements.txt \(line 1\): hijridate needs an exact"):
        python_requirements.check(code, ["requirements.txt"])
    _write(code, {"requirements.txt": "Hijri_Date[x]==2.5.0 ; python_version >= '3.8'\n"})
    python_requirements.check(code, ["requirements.txt"])
    live.change({"requirements_require_hashes": True})
    with pytest.raises(python_requirements.Refused, match="--hash=sha256"):
        python_requirements.check(code, ["requirements.txt"])
    _write(code, {"requirements.txt": "hijridate==2.5.0 --hash=sha256:abc\n"})
    python_requirements.check(code, ["requirements.txt"])
    live.change({"requirements_deny": "HijriDate, other"})  # pip's names compare as pip compares them
    with pytest.raises(python_requirements.Refused, match="REQUIREMENTS_DENY"):
        python_requirements.check(code, ["requirements.txt"])
    live.change({"requirements_deny": "", "requirements_allow": "qrcode"})
    with pytest.raises(python_requirements.Refused, match="REQUIREMENTS_ALLOW"):
        python_requirements.check(code, ["requirements.txt"])
    live.change({"requirements_allow": "qrcode,HijriDate"})
    python_requirements.check(code, ["requirements.txt"])


def test_allow_and_deny_take_package_names_only() -> None:
    with pytest.raises(ValueError):
        live.change({"requirements_deny": "rm -rf /"})


def test_the_key_follows_the_files_the_image_and_the_protection() -> None:
    first = python_requirements.key_of("hijridate\n", "odoo:18.0@sha256:a")
    assert first == python_requirements.key_of("hijridate\n", "odoo:18.0@sha256:a")
    assert first != python_requirements.key_of("hijridate==2\n", "odoo:18.0@sha256:a")
    assert first != python_requirements.key_of("hijridate\n", "odoo:18.0@sha256:b")
    live.change({"requirements_protect_system": False})
    assert first != python_requirements.key_of("hijridate\n", "odoo:18.0@sha256:a")


# ---------------------------------------------------------------- the instance


class Ran:
    def __init__(self) -> None:
        self.commands: list[tuple[list[str], str | None, float | None]] = []
        self.fail_with = ""
        self.says = ""  # what a command that works prints

    def modes(self) -> list[str]:
        return [cmd[cmd.index("sudoo-requirements") + 1] for cmd, _, _ in self.commands]


@pytest.fixture
def instance(monkeypatch: pytest.MonkeyPatch) -> Iterator[Ran]:
    ran = Ran()
    store.folder(NAME).mkdir(parents=True, exist_ok=True)
    store.addons_dir(NAME).mkdir(exist_ok=True)
    store.write_env(
        NAME,
        {"ODOO_VERSION": "18.0", "EDITION": "community", "DB_NAME": NAME, "GIT_BRANCH": "main",
         "ODOO_IMAGE_REF": "odoo:18.0@sha256:feed"},
    )  # fmt: skip

    def run(self: jobs.Job, cmd: list[str], timeout: float | None = None, input: str | None = None) -> None:
        ran.commands.append((cmd, input, timeout))
        if ran.fail_with:
            self.write(ran.fail_with)
            raise jobs.JobError("command failed: docker compose run ...")
        self.write(ran.says)

    monkeypatch.setattr(jobs.Job, "run", run)
    yield ran
    shutil.rmtree(store.folder(NAME), ignore_errors=True)
    STATE.remove(NAME)


def _job() -> jobs.Job:
    return jobs.Job(NAME, "Get latest code", "update", "admin1")


def _done(job: jobs.Job) -> jobs.Job:
    job.status = "success"
    return job


def test_a_build_installs_the_code_requirements_in_one_container_and_records_them(instance: Ran) -> None:
    _write(store.addons_dir(NAME), {"requirements.txt": "hijridate==2.5.0\n", "shop/__manifest__.py": "{}"})
    live.change({"install_python_requirements_timeout_seconds": 90, "install_python_requirements_max_mb": 50})
    job = _job()
    prepared = python_requirements.apply(job, NAME)
    assert prepared is not None and prepared.files == ("requirements.txt",)
    assert job.steps[-1]["title"] == "Installing Python requirements"
    (cmd, given, timeout), = instance.commands  # fmt: skip
    assert cmd[cmd.index("--entrypoint") + 1] == "sh" and "run" in cmd and "--rm" in cmd and "--no-deps" in cmd
    assert cmd[-5:] == ["both", prepared.key, "1", "50", "0"]
    assert timeout == 90
    assert given == "# requirements.txt\nhijridate==2.5.0\n"  # on stdin, never on the command line
    assert not any("hijridate" in arg for arg in cmd if arg != python_requirements.SCRIPT)
    assert prepared.folder == f"{python_requirements.STORE}/{prepared.key}"
    assert STATE.get(NAME)["python_requirements"]["key"] == prepared.key
    assert STATE.get(NAME)["python_site"] == "odoo:18.0@sha256:feed"


def test_the_docker_command_is_the_same_as_ever(instance: Ran) -> None:
    _write(store.addons_dir(NAME), {"requirements.txt": "hijridate\n"})
    live.change({"install_python_requirements_max_mb": 50})
    prepared = python_requirements.apply(_job(), NAME)
    assert prepared is not None
    script = ["-c", python_requirements.SCRIPT, "sudoo-requirements"]
    run = [*store.compose(NAME), "run", "--rm", "--no-deps", "-T", "--entrypoint", "sh", "odoo", *script]
    (store.addons_dir(NAME) / "requirements.txt").unlink()
    python_requirements.apply(_job(), NAME)
    STATE.update(NAME, python_site=None)
    python_requirements.ensure_site(_job(), NAME)
    assert [cmd for cmd, _, _ in instance.commands] == [
        [*run, "both", prepared.key, "1", "50", "0"],
        [*run, "both", "none", "1", "50", "0"],
        [*run, "site", "none", "1", "50", "0"],
    ]
    assert prepared.key == python_requirements.key_of(prepared.text, "odoo:18.0@sha256:feed")


def test_the_image_is_the_one_that_runs(instance: Ran) -> None:
    env = store.read_env(NAME)
    assert engines.named("docker").odoo_image(env) == "odoo:18.0@sha256:feed"
    assert engines.named("kubernetes").odoo_image(env) == "odoo:18.0"  # the digest is Docker's


def test_code_without_requirements_runs_nothing_until_it_had_some(instance: Ran) -> None:
    assert python_requirements.apply(_job(), NAME) is None and instance.commands == []
    STATE.update(NAME, python_requirements={"key": "abc", "files": ["requirements.txt"]})
    job = _job()
    prepared = python_requirements.apply(job, NAME)
    assert prepared is not None and prepared.empty and instance.modes() == ["both"]
    assert instance.commands[0][0][-4] == "none" and instance.commands[0][1] is None
    assert STATE.get(NAME)["python_requirements"]["key"] == "none"


def test_prepare_installs_without_changing_what_odoo_uses_and_activate_switches(instance: Ran, tmp_path: Path) -> None:
    """The step another kind of start (a candidate container) calls with its own checkout."""
    checkout = _write(tmp_path / "next", {"requirements.txt": "qrcode==7.4.2\n"})
    prepared = python_requirements.prepare(_job(), NAME, checkout)
    assert instance.modes() == ["install"] and "python_requirements" not in STATE.get(NAME)
    python_requirements.activate(_job(), NAME, prepared)
    assert instance.modes() == ["install", "activate"]
    assert STATE.get(NAME)["python_requirements"]["key"] == prepared.key


def test_a_pip_failure_fails_the_step_as_a_requirements_failure_and_keeps_the_running_set(instance: Ran) -> None:
    _write(store.addons_dir(NAME), {"requirements.txt": "hijridatex==9\n"})
    STATE.update(NAME, python_requirements={"key": "before", "files": []})
    instance.fail_with = (
        "Collecting hijridatex==9\nERROR: Could not find a version that satisfies the requirement hijridatex==9\n"
        "ERROR: No matching distribution found for hijridatex==9\n"
    )
    job = _job()
    with pytest.raises(jobs.JobError):
        python_requirements.apply(job, NAME)
    log = "".join(job.log)
    assert failure.extract(log)["kind"] == "requirements"
    assert "running instance was not changed" in (specific_hint(log) or "")
    assert STATE.get(NAME)["python_requirements"]["key"] == "before"


def test_a_version_the_odoo_image_keeps_says_so(instance: Ran) -> None:
    _write(store.addons_dir(NAME), {"requirements.txt": "requests==2.32.3\n"})
    instance.fail_with = (
        "    The user requested requests==2.32.3\n    The user requested (constraint) requests==2.25.1\n"
        "ERROR: ResolutionImpossible: for help visit https://pip.pypa.io/\n"
    )
    job = _job()
    with pytest.raises(jobs.JobError):
        python_requirements.apply(job, NAME)
    assert "REQUIREMENTS_PROTECT_SYSTEM" in (specific_hint("".join(job.log)) or "")


def test_a_refused_line_fails_before_any_container(instance: Ran) -> None:
    _write(store.addons_dir(NAME), {"requirements.txt": "-e ./local\n"})
    job = _job()
    with pytest.raises(jobs.JobError, match="not accepted"):
        python_requirements.apply(job, NAME)
    assert instance.commands == [] and failure.extract("".join(job.log))["kind"] == "requirements"


def test_too_long_says_which_setting(instance: Ran, monkeypatch: pytest.MonkeyPatch) -> None:
    _write(store.addons_dir(NAME), {"requirements.txt": "hijridate\n"})

    def slow(self: jobs.Job, cmd: list[str], timeout: float | None = None, input: str | None = None) -> None:
        raise jobs.JobError("this step took too long and was stopped")

    monkeypatch.setattr(jobs.Job, "run", slow)
    job = _job()
    with pytest.raises(jobs.JobError):
        python_requirements.apply(job, NAME)
    assert "INSTALL_PYTHON_REQUIREMENTS_TIMEOUT_SECONDS" in (specific_hint("".join(job.log)) or "")


def test_switched_off_on_the_panel_or_for_a_projects_branch(instance: Ran) -> None:
    _write(store.addons_dir(NAME), {"requirements.txt": "hijridate\n"})
    live.change({"install_python_requirements": False})
    job = _job()
    assert python_requirements.apply(job, NAME) is None and instance.commands == []
    assert any("switched off" in note["text"] for note in job.notes)
    live.change({"install_python_requirements": None})
    project = projects.create(
        repository="Acme/reqs", odoo_version="18.0", edition="community", origin="linked", user="admin1"
    )
    try:
        store.update_env(NAME, PROJECT=project["id"])
        build_options.change(project["id"], "main", {"python_requirements": False}, "admin1")
        assert not python_requirements.enabled(NAME)
        build_options.change(project["id"], "main", {"python_requirements": None}, "admin1")
        assert python_requirements.enabled(NAME)
    finally:
        projects.remove(project["id"])


def test_kubernetes_names_the_libraries_that_are_missing(instance: Ran) -> None:
    _write(store.addons_dir(NAME), {"requirements.txt": "hijridate\nrequests\n"})
    store.update_env(NAME, ENGINE="kubernetes")
    instance.says = "Missing library: hijridate\nMissing library: lxml (the code asks for >=99, 5.2.1 is there)\n"
    job = _job()
    assert python_requirements.apply(job, NAME) is None
    ((cmd, given, _),) = instance.commands
    assert cmd[cmd.index("run") : cmd.index("run") + 5] == ["run", NAME, "--", "sh", "-c"]
    assert given == "# requirements.txt\nhijridate\nrequests\n"
    ((note),) = [n for n in job.notes if n["level"] == "warning"]
    assert "hijridate, lxml (the code asks for >=99, 5.2.1 is there)" in note["text"]
    assert builds.outcome(_done(job), "update")[:2] == ("warning", note["text"])


def test_missing_libraries_come_before_the_count_of_odoos_warnings(instance: Ran) -> None:
    job = _done(_job())
    job.write("2026-12-23 11:37:37,642 7 WARNING db odoo.modules.module: Missing `license` key in manifest\n")
    assert "in Odoo's log" in builds.outcome(job, "update")[1]
    python_requirements.say_missing(job, ["hijridate"])
    assert "hijridate" in builds.outcome(job, "update")[1]


def test_kubernetes_says_nothing_when_every_library_is_there(instance: Ran) -> None:
    store.update_env(NAME, ENGINE="kubernetes")
    assert python_requirements.apply(_job(), NAME) is None and instance.commands == []  # no requirements at all
    _write(store.addons_dir(NAME), {"requirements.txt": "requests\n"})
    job = _job()
    assert python_requirements.apply(job, NAME) is None and len(instance.commands) == 1 and job.notes == []


def test_a_check_that_fails_does_not_fail_the_update_and_says_so(instance: Ran) -> None:
    _write(store.addons_dir(NAME), {"requirements.txt": "hijridate\n"})
    store.update_env(NAME, ENGINE="kubernetes")
    instance.fail_with = "no runner\n"
    job = _job()
    python_requirements.apply(job, NAME)
    ((note),) = job.notes
    assert note["level"] == "warning" and "could not be checked" in note["text"]


def test_a_move_that_would_lose_libraries_is_refused_unless_allowed(instance: Ran) -> None:
    python_requirements.refuse_move(_job(), NAME)
    assert instance.commands == []  # no requirements: nothing to check
    _write(store.addons_dir(NAME), {"requirements.txt": "hijridate\n"})
    python_requirements.refuse_move(_job(), NAME)
    ((cmd, _, _),) = instance.commands
    assert "--entrypoint" in cmd and cmd[-1] == "image"  # what the volume holds stays behind: not counted
    instance.says = "Missing library: hijridate\n"
    with pytest.raises(jobs.JobError, match="hijridate") as refused:
        python_requirements.refuse_move(_job(), NAME)
    assert not re.search(r"docker|git|/", str(refused.value), re.I)
    live.change({"engine_move_without_libraries": True})
    python_requirements.refuse_move(_job(), NAME)


def test_the_check_names_what_is_not_there() -> None:
    asked = """# requirements.txt
pytest
Py.Test-Missing>=1
flask>=1 --hash=sha256:00
flask>=999
nothere ; python_version < "3"
https://example.com/x.tar.gz#egg=from-address
https://example.com/no-name.tar.gz
--no-binary :all:
"""
    ran = subprocess.run(
        [sys.executable, "-c", python_requirements.MISSING_PY], input=asked, capture_output=True, text=True
    )
    found = python_requirements.MISSING_LINE.findall(ran.stdout)
    assert ran.returncode == 0 and [line.split(" ")[0] for line in found] == [
        "Py.Test-Missing",
        "flask",
        "from-address",
    ]
    assert "asks for >=999" in found[1]


def test_the_user_site_is_made_once_per_odoo_image_before_odoo_starts(instance: Ran) -> None:
    python_requirements.ensure_site(_job(), NAME)
    python_requirements.ensure_site(_job(), NAME)
    assert instance.modes() == ["site"]
    store.update_env(NAME, ODOO_IMAGE_REF="odoo:18.0@sha256:newer")
    python_requirements.ensure_site(_job(), NAME)
    assert instance.modes() == ["site", "site"]


def test_a_failed_user_site_never_stops_the_start(instance: Ran) -> None:
    instance.fail_with = "no space left\n"
    job = _job()
    python_requirements.ensure_site(job, NAME)
    assert job.notes and "python_site" not in STATE.get(NAME)


def test_the_branch_option_is_a_build_option() -> None:
    assert "python_requirements" in build_options.KEYS
    assert build_options.clean("python_requirements", True) is True
    with pytest.raises(ValueError):
        build_options.clean("python_requirements", "yes")


# ---------------------------------------------------------------- the scripts


def test_the_install_script_is_valid_sh_and_the_constraints_list_runs() -> None:
    sh = shutil.which("sh")
    assert sh is not None
    assert subprocess.run([sh, "-n", "-c", python_requirements.SCRIPT], capture_output=True).returncode == 0
    listed = subprocess.run(["python3", "-c", python_requirements.CONSTRAINTS_PY], capture_output=True, text=True)
    assert listed.returncode == 0
    assert all("==" in line for line in listed.stdout.splitlines() if line)
    assert not any(line.lower().startswith("pip==") for line in listed.stdout.splitlines())


def test_operations_install_before_modules_and_upgrades() -> None:
    """Where the builds call it: creation, code updates (and putting one back), branch switches, other code changes;
    and the user site before every start."""
    import inspect

    source = inspect.getsource(operations)
    create = inspect.getsource(operations._create)
    assert create.index("python_requirements.apply") < create.index("Installing")
    update = inspect.getsource(operations.update_code)
    assert update.index("python_requirements.apply") < update.index("_upgrade(job, name, modules)")
    assert "python_requirements.apply" in inspect.getsource(operations._put_back)
    assert "python_requirements.apply" in inspect.getsource(operations.switch_branch)
    assert "python_requirements.apply" in inspect.getsource(operations._apply_code_change)
    start = inspect.getsource(operations._start_odoo)
    assert start.index("ensure_site") < start.index(".up(")
    assert source.count("python_requirements.") >= 6


def _ended(job: jobs.Job) -> None:
    import time

    deadline = time.time() + 5
    while job.status in ("queued", "running") or (job.status == "failed" and job.failure is None):
        assert time.time() < deadline, job.status
        time.sleep(0.01)


def test_a_failed_requirements_step_keeps_its_last_lines(instance: Ran) -> None:
    """The failed job keeps pip's lines and the panel's explanation (FAILURE_LOG_LINES), also when an update puts the
    instance back afterwards: what the rollback writes is not the failure."""
    _write(store.addons_dir(NAME), {"requirements.txt": "hijridatex==9\n"})
    instance.fail_with = (
        "Collecting hijridatex==9\nERROR: No matching distribution found for hijridatex==9\n"
        "Looking in indexes: https://user:s3cret-pass@pypi.example.com/simple\n"
    )

    def update(job: jobs.Job) -> None:
        try:
            python_requirements.apply(job, NAME)
        except jobs.JobError:
            job.mark_failure()  # as operations.update_code does before its rollback
            job.step("Putting the instance back")
            job.write("rollback output\n")
            raise

    job = jobs.start(NAME, "Get latest code", "update", update, user="admin1")
    _ended(job)
    assert job.failure is not None and job.failure["step"] == "Installing Python requirements"
    lines = job.failure["lines"]
    assert any("No matching distribution found for hijridatex==9" in line for line in lines)
    assert any("running instance was not changed" in line for line in lines)  # the panel's own explanation
    assert "s3cret-pass" not in "\n".join(lines) and not any("rollback output" in line for line in lines)
