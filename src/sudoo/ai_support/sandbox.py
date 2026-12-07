"""The sandbox of AI support: a throwaway container per ticket that only runs the commands the model asks for.

The model never reaches the container. The panel-side loop asks `check_command()` for each command; a command that
passes is run with `docker exec` in a container started by `start_args()`:

    no network at all (not even the AI proxy), a read-only root, all capabilities dropped, no-new-privileges, a
    non-root user, memory, CPU, process and scratch limits, the code and the Odoo source mounted read-only, no Docker
    socket, no .env, no environment variable, no secret.

Commands are argument lists, never a shell string, and come from a fixed list (ALLOWED). Every path argument must
stay inside the mounted folders. What a command prints is cut to AI_SUPPORT_COMMAND_OUTPUT_BYTES and passed through
the secret scrubber (explain/scrub.py) before the model sees it. Nothing here changes anything: every command reads.

The container runs through the Docker engine only. The functions that build the arguments are pure: the exact
arguments are asserted in tests. `DockerSandbox` runs them with subprocess and is not run in the tests, because they
run without Docker; a test server or the owner's CI runs it.
"""

from __future__ import annotations

import re
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from sudoo.config import settings
from sudoo.explain.scrub import scrub

CODE = "/code"  # the branch's addons, read-only
SOURCE = "/odoo-src"  # the Odoo version's source, read-only
LOGS = "/logs"  # the instance's log lines, read-only
ROOTS = (CODE, SOURCE, LOGS)
USER = "65534:65534"
MAX_ARGS = 24
MAX_ARG = 512
NAME_RE = re.compile(r"^ai-support-[A-Za-z0-9_-]{6,40}$")


class SandboxRefused(Exception):
    """The command or the setup is not allowed; the text says why (for the model, so it can try something else)."""


# --- the commands -----------------------------------------------------------------------------------------------
# For each command: the flags it may carry (a flag not listed is refused; flags with a value are in VALUED), and
# whether it takes paths (checked to stay inside ROOTS) or free text (a pattern, a revision).
ALLOWED: dict[str, frozenset[str]] = {
    "ls": frozenset({"-1", "-l", "-a", "-h", "-R", "-S", "-t"}),
    "cat": frozenset({"-n"}),
    "head": frozenset({"-n", "-c"}),
    "tail": frozenset({"-n", "-c"}),
    "wc": frozenset({"-l", "-c", "-w"}),
    "grep": frozenset({"-n", "-i", "-r", "-l", "-c", "-w", "-F", "-E", "-H", "-h", "-v", "-A", "-B", "-C", "-m"}),
    "find": frozenset({"-name", "-iname", "-type", "-maxdepth", "-mindepth", "-path", "-size", "-newer"}),
}
VALUED = {
    "head": {"-n", "-c"},
    "tail": {"-n", "-c"},
    "grep": {"-A", "-B", "-C", "-m"},
    "find": {"-name", "-iname", "-type", "-maxdepth", "-mindepth", "-path", "-size", "-newer"},
}
GIT_ALLOWED = frozenset({"log", "show", "blame", "diff", "ls-files", "grep"})
GIT_FLAGS = frozenset({
    "-n", "--oneline", "--stat", "--name-only", "--no-color", "-p", "--format", "-L", "-i", "-w", "-F", "-E", "-l", "-c",
})  # fmt: skip
GIT_VALUED = frozenset({"-n", "--format", "-L"})
_FIND_TYPES = {"f", "d"}
_NUMBER = re.compile(r"^[0-9]{1,6}$")
_SIZE = re.compile(r"^[+-]?[0-9]{1,6}[ckMG]?$")


def _inside(arg: str) -> str:
    """`arg` as a path inside ROOTS (relative paths are inside CODE); raises SandboxRefused."""
    if "\x00" in arg or "\n" in arg:
        raise SandboxRefused("A path may not contain a control character.")
    path = PurePosixPath(arg if arg.startswith("/") else f"{CODE}/{arg}")
    if ".." in path.parts:
        raise SandboxRefused("A path may not contain '..'.")
    clean = str(path)
    if not any(clean == root or clean.startswith(root + "/") for root in ROOTS):
        raise SandboxRefused(f"Paths must be inside {', '.join(ROOTS)}.")
    return clean


def _text(arg: str) -> str:
    if "\x00" in arg or len(arg) > MAX_ARG:
        raise SandboxRefused("An argument is too long or has a control character.")
    return arg


def _check_flags(command: str, argv: Sequence[str]) -> tuple[list[str], int]:
    """Split the arguments of a simple command into checked flags, flag values and paths or patterns."""
    flags = ALLOWED[command]
    valued = VALUED.get(command, set())
    out: list[str] = []
    paths: list[str] = []  # find wants its paths before its tests
    positional = 0
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--":
            raise SandboxRefused("'--' is not allowed.")
        if arg.startswith("-") and len(arg) > 1:
            if arg not in flags:
                raise SandboxRefused(f"{command}: the option {arg[:20]} is not allowed.")
            out.append(arg)
            if arg in valued:
                i += 1
                if i >= len(argv):
                    raise SandboxRefused(f"{command}: {arg} needs a value.")
                value = argv[i]
                if command == "find" and arg == "-type":
                    if value not in _FIND_TYPES:
                        raise SandboxRefused("find: -type is f or d.")
                elif command == "find" and arg in ("-name", "-iname", "-path"):
                    value = _text(value)
                elif command == "find" and arg == "-newer":
                    value = _inside(value)
                elif command == "find" and arg == "-size":
                    if not _SIZE.match(value):
                        raise SandboxRefused("find: -size is a number with an optional c, k, M or G.")
                elif not _NUMBER.match(value.lstrip("+-") or "x"):
                    raise SandboxRefused(f"{command}: {arg} takes a number.")
                out.append(value)
        else:
            positional += 1
            if command == "grep" and positional == 1:
                out.append(_text(arg))  # the pattern
            elif command == "find":
                paths.append(_inside(arg))
            else:
                out.append(_inside(arg))
        i += 1
    if command == "grep" and positional < 1:
        raise SandboxRefused("grep needs a pattern.")
    return paths + out, positional


def _check_git(argv: Sequence[str]) -> list[str]:
    if not argv or argv[0] not in GIT_ALLOWED:
        raise SandboxRefused(f"git: only {', '.join(sorted(GIT_ALLOWED))} are allowed.")
    out = [argv[0]]
    i = 1
    paths = False
    while i < len(argv):
        arg = argv[i]
        if arg == "--":
            paths = True
            out.append(arg)
        elif paths:
            out.append(_inside(arg))
        elif arg.startswith("-"):
            name = arg.split("=", 1)[0]
            if name not in GIT_FLAGS:
                raise SandboxRefused(f"git: the option {arg[:20]} is not allowed.")
            if name in GIT_VALUED and "=" not in arg and name != "--format":
                i += 1
                if i >= len(argv):
                    raise SandboxRefused(f"git: {name} needs a value.")
                out.extend([arg, _text(argv[i])])
                i += 1
                continue
            out.append(_text(arg))
        else:
            out.append(_text(arg))  # a revision, or a pattern for git grep
        i += 1
    return out


def check_command(argv: Sequence[str]) -> list[str]:
    """The checked argument list to run in the sandbox (paths made absolute); raises SandboxRefused."""
    if not isinstance(argv, (list, tuple)) or not argv or not all(isinstance(a, str) for a in argv):
        raise SandboxRefused("A command is a list of strings.")
    if len(argv) > MAX_ARGS:
        raise SandboxRefused("Too many arguments.")
    command, rest = argv[0], list(argv[1:])
    if command == "git":
        # the -c options are ours: nothing in the checked-out folder may start a program through git
        return [
            "git",
            "--no-pager",
            "-c",
            "core.fsmonitor=false",
            "-c",
            f"safe.directory={CODE}",
            "-C",
            CODE,
            *_check_git(rest),
        ]
    if command not in ALLOWED:
        raise SandboxRefused(f"{command} is not an allowed command. Allowed: {', '.join([*sorted(ALLOWED), 'git'])}.")
    checked, positional = _check_flags(command, rest)
    if positional == 0 and command in ("ls", "find"):
        checked = [CODE, *checked] if command == "find" else [*checked, CODE]  # no path: the code root
    elif positional == 0 or (command == "grep" and positional == 1):
        if command == "grep" and "-r" in checked:
            checked.append(CODE)
        else:
            raise SandboxRefused(f"{command} needs a file (it would wait for input otherwise).")
    return [command, *checked]


# --- the container ----------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Mounts:
    """Host folders for one ticket: the checked-out branch, the Odoo source, the log lines."""

    code: str
    source: str
    logs: str
    base: str  # every folder must be inside this one (the panel's AI support work folder)

    def validate(self) -> None:
        base = Path(self.base).resolve()
        for label, folder in (("code", self.code), ("source", self.source), ("logs", self.logs)):
            if not folder or any(c in folder for c in ",:\n\x00 "):
                raise SandboxRefused(f"The {label} folder has a character a mount cannot carry.")
            real = Path(folder).resolve()
            if real != base and base not in real.parents:
                raise SandboxRefused(f"The {label} folder is not inside the AI support work folder.")


def container_name(ticket_id: str) -> str:
    name = f"ai-support-{ticket_id}"
    if not NAME_RE.match(name):
        raise SandboxRefused("The ticket id cannot name a container.")
    return name


def start_args(ticket_id: str, mounts: Mounts, seconds: int | None = None) -> list[str]:
    """The exact `docker run` arguments of the ticket's container. It sleeps; commands come in with `docker exec`."""
    mounts.validate()
    image = settings.ai_support_sandbox_image
    if not image or any(c in image for c in " \n\x00") or image.startswith("-"):
        raise SandboxRefused("No sandbox image is set (AI_SUPPORT_SANDBOX_IMAGE).")
    seconds = seconds or settings.ai_support_ticket_minutes * 60 + 60
    memory = f"{settings.ai_support_sandbox_memory_mb}m"
    return [
        "docker", "run", "--detach", "--rm", "--init",
        "--name", container_name(ticket_id),
        "--network", "none",
        "--read-only",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--user", USER,
        "--memory", memory, "--memory-swap", memory,
        "--cpus", str(settings.ai_support_sandbox_cpus),
        "--pids-limit", str(settings.ai_support_sandbox_pids),
        "--tmpfs", f"/tmp:rw,noexec,nosuid,nodev,size={settings.ai_support_sandbox_tmp_mb}m",
        "--mount", f"type=bind,source={mounts.code},target={CODE},readonly",
        "--mount", f"type=bind,source={mounts.source},target={SOURCE},readonly",
        "--mount", f"type=bind,source={mounts.logs},target={LOGS},readonly",
        "--workdir", CODE,
        "--label", "sudoo.ai-support=1",
        image, "sleep", str(int(seconds)),
    ]  # fmt: skip


def exec_args(ticket_id: str, argv: Sequence[str]) -> list[str]:
    """`docker exec` for a command that passed check_command (checked again here, so a caller cannot skip it)."""
    return ["docker", "exec", "--user", USER, "--workdir", CODE, container_name(ticket_id), *check_command(argv)]


def stop_args(ticket_id: str) -> list[str]:
    return ["docker", "rm", "--force", container_name(ticket_id)]


# --- running it -------------------------------------------------------------------------------------------------
@dataclass
class Result:
    output: str
    exit_code: int
    cut: bool = False
    hidden: int = 0  # places the scrubber changed
    refused: str = ""


Runner = Callable[[list[str], float], tuple[int, bytes]]


def _run(args: list[str], timeout: float) -> tuple[int, bytes]:  # pragma: no cover - needs Docker
    try:
        done = subprocess.run(args, capture_output=True, timeout=timeout, check=False)  # noqa: S603
    except subprocess.TimeoutExpired:
        return 124, b"The command took too long."
    return done.returncode, done.stdout + done.stderr


def run_command(ticket_id: str, argv: Sequence[str], runner: Runner | None = None, timeout: float = 20.0) -> Result:
    """Run one command for the model: a refused command is a Result with `refused` set (the model reads why); an
    output over the cap is cut; likely secrets are hidden."""
    try:
        args = exec_args(ticket_id, argv)
    except SandboxRefused as error:
        return Result("", 126, refused=str(error))
    code, raw = (runner or _run)(args, timeout)
    limit = settings.ai_support_command_output_bytes
    cut = len(raw) > limit
    text = raw[:limit].decode("utf-8", "replace")
    text, hidden = scrub(text)
    return Result(text, code, cut=cut, hidden=hidden)


@dataclass
class DockerSandbox:
    """The container of one ticket: start, run commands, stop. Not exercised without Docker."""

    ticket_id: str
    mounts: Mounts
    runner: Runner | None = None
    started: bool = field(default=False, init=False)

    def __enter__(self) -> DockerSandbox:
        code, out = (self.runner or _run)(start_args(self.ticket_id, self.mounts), 60.0)
        if code != 0:
            raise SandboxRefused("The sandbox could not start.")
        self.started = True
        return self

    def run(self, argv: Sequence[str]) -> Result:
        return run_command(self.ticket_id, argv, self.runner)

    def __exit__(self, *exc: Any) -> None:
        (self.runner or _run)(stop_args(self.ticket_id), 30.0)
        self.started = False


# --- the database tool -----------------------------------------------------------------------------------------
_SQL_DENIED = re.compile(
    r"\b(insert|update|delete|truncate|drop|alter|create|grant|revoke|copy|call|execute|into|vacuum)\b|"
    r"\b(pg_read_file|pg_read_binary_file|pg_ls_dir|pg_stat_file|lo_import|lo_export|lo_get|dblink|pg_sleep|"
    r"pg_terminate_backend|pg_cancel_backend|set_config|pg_reload_conf)\b",
    re.IGNORECASE,
)
MAX_SQL = 4000


def check_sql(query: str) -> str:
    """The query, if it is one read-only SELECT (or WITH ... SELECT); raises SandboxRefused. This is a first guard:
    the database role is read-only too (see sql_args), and the tool runs only against the sanitized copy."""
    if not isinstance(query, str) or not query.strip():
        raise SandboxRefused("The query is empty.")
    text = query.strip().rstrip(";").strip()
    if len(text) > MAX_SQL or "\x00" in text:
        raise SandboxRefused("The query is too long.")
    if ";" in text:
        raise SandboxRefused("One statement only.")
    stripped = re.sub(r"'(?:[^']|'')*'", "''", text)  # words inside string values are data
    if "--" in stripped or "/*" in stripped:
        raise SandboxRefused("Comments are not allowed.")
    if not re.match(r"^(select|with)\b", stripped, re.IGNORECASE):
        raise SandboxRefused("Only SELECT queries are allowed.")
    found = _SQL_DENIED.search(stripped)
    if found:
        raise SandboxRefused(f"'{found.group(0).lower()}' is not allowed in a query.")
    return text


def sql_args(database: str, query: str, rows: int = 200) -> list[str]:
    """The psql arguments for a checked query on the sanitized copy: read-only transaction, a statement timeout, a
    row cap. `database` is the copy's name (letters, digits, underscore, dash)."""
    if not re.match(r"^[A-Za-z0-9_-]{1,63}$", database):
        raise SandboxRefused("The database name is not valid.")
    checked = check_sql(query)
    wrapped = f"SELECT * FROM ({checked}) AS q LIMIT {int(max(1, min(rows, 1000)))}"
    return [
        "psql", "--no-psqlrc", "--set", "ON_ERROR_STOP=1", "--dbname", database,
        "--command", "SET default_transaction_read_only = on",
        "--command", "SET statement_timeout = '10s'",
        "--command", wrapped,
    ]  # fmt: skip
