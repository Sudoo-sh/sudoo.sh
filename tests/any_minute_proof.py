"""Whether an instance's database can be put back to any minute with the tools of its own image, and whether keeping
its journal can ever stop the database.

Not a test file: started by hand (.github/workflows/any-minute-proof.yml), with an empty ODOO_ROOT and Docker:

    ODOO_ROOT=<empty folder> uv run python tests/any_minute_proof.py postgres|mariadb <image> <empty folder>

Nothing of the panel does this yet. Its engine describes the containers, so they have the reduced rights and the
read-only system of a real instance. The words used here:

    journal     every change the database makes: the write-ahead log (PostgreSQL), the binary log (MariaDB)
    piece       one file of the journal; pieces are numbered without holes
    recorder    a container beside the database that receives the journal and writes it to the archive
    backlog     journal the database keeps on its own disk for a recorder that does not follow
    base copy   a copy of the whole database server, which a restore starts from

Each check names what is expected. One that fails is a statement of the plan that is wrong; all are listed at the end,
and the job fails. The data is made up and the limits are small, to be reached within minutes: the figures show the
order of size, not what a customer's instance needs.
"""

from __future__ import annotations

import gzip
import os
import re
import secrets
import subprocess
import sys
import tarfile
import time
import traceback
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import IO, Any

from sudoo.config import settings
from sudoo.engines import compose
from sudoo.frameworks.base import Mount, Network, Service, ServiceSet
from sudoo.frameworks.frappe.layout import CACHE_IMAGE, DB_IMAGE, IMAGE, PORT, write_secrets
from sudoo.frameworks.frappe.layout import layout as frappe_layout
from sudoo.instances import odoo

MB = 1024 * 1024
PREFIX = "minute-proof"
NETWORK = f"{PREFIX}-inside"
ROWS = 20_000  # of one batch: about 7 MB of text
SEED, LOAD, OUTAGE = 12, 12, 60  # batches
PAIRS = 10_000  # an insert and an update, each a transaction of its own
KEPT = 64 * MB  # the most backlog the database is told to keep
SLACK = 2.0  # seconds: a change arrives at the recorder a moment after it was made
RECORDER_PASSWORD, DATABASE_PASSWORD = secrets.token_hex(16), secrets.token_hex(16)

checked = 0
failed: list[str] = []
figures: list[str] = []


# ---------------------------------------------------------------- what is printed


def say(*words: Any) -> None:
    print(time.strftime("%T"), *words, flush=True)


def expect(what: str, ok: bool, more: Any = "") -> None:
    global checked
    checked += 1
    say("OK  " if ok else "FAIL", what, "" if ok else more)
    if not ok:
        failed.append(f"{what} ({more})" if more != "" else what)


def figure(what: str, value: str) -> None:
    say("    ", f"{what}: {value}")
    figures.append(f"{what}: {value}")


@contextmanager
def part(title: str) -> Iterator[None]:
    """One part of the proof. When it breaks, the others still run: there is one run for all answers."""
    say(f"== {title}")
    began = time.time()
    try:
        yield
    except Exception as error:  # noqa: BLE001 - any of them is a result
        traceback.print_exc()
        failed.append(f"the part '{title}' could not be finished: {error}")
    say(f"== {time.time() - began:.0f} s")


def size(count: float) -> str:
    return f"{count / MB:.1f} MB"


def finish(title: str) -> int:
    lines = [f"## {title}", "", *(f"- {line}" for line in figures), ""]
    if failed:
        lines += [f"**Wrong in the plan, or not proven ({len(failed)}):**", "", *(f"- {line}" for line in failed)]
    else:
        lines.append(f"All {checked} checks passed.")
    print("\n" + "\n".join(lines), flush=True)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a") as file:
            file.write("\n".join(lines) + "\n")
    return 1 if failed else 0


# ---------------------------------------------------------------- containers as the panel's engine describes them


def docker(*args: str, check: bool = True, **more: Any) -> subprocess.CompletedProcess[str]:
    done = subprocess.run(["docker", *args], capture_output=True, text=True, errors="replace", **more)
    if check and done.returncode:
        raise RuntimeError(f"docker {args[0]} ended with {done.returncode}: {done.stderr.strip()[-600:]}")
    return done


def flags(service: Service, network: str) -> list[str]:
    """`docker run` with what the panel's Compose file would say about the service. Left out: the restart
    policy, as a container that ends has to stay ended here, and the rotation of its log."""
    rendered = ServiceSet((replace(service, networks=("inside",)),), (Network("inside", internal=True),))
    spec = compose.document(PREFIX, rendered, isolated_network=True)["services"][service.name]
    if not spec["init"] or not spec["read_only"]:
        raise RuntimeError("the engine does not describe a hardened container any more")
    found = ["--init", "--read-only", "--network", network, "--pids-limit", str(spec["pids_limit"])]
    if network != "none":
        found += ["--network-alias", service.name]
    for flag, values in (
        ("--security-opt", spec["security_opt"]),
        ("--cap-drop", spec["cap_drop"]),
        ("--cap-add", spec.get("cap_add", [])),
        ("--tmpfs", spec["tmpfs"]),
        ("--env", [f"{key}={value}" for key, value in spec["environment"].items()]),
    ):
        found += [word for value in values for word in (flag, value)]
    for source, target, read_only in compose.mounts(spec):
        found += ["--volume", f"{source}:{target}{':ro' if read_only else ''}"]
    for key, flag in (("mem_limit", "--memory"), ("cpus", "--cpus")):
        if key in spec:
            found += [flag, str(spec[key])]
    return found


def command_line(service: Service) -> tuple[list[str], list[str]]:
    """(the flag for the entry point, the words after the image)"""
    entry = ["--entrypoint", service.entrypoint[0]] if service.entrypoint else []
    return entry, [service.image, *service.entrypoint[1:], *service.command]


def start(name: str, service: Service, network: str = NETWORK) -> str:
    """Start `service` in the background, in the place of an earlier container of this name."""
    container = f"{PREFIX}-{name}"
    docker("rm", "--force", "--volumes", container, check=False)
    entry, words = command_line(service)
    docker("run", "--detach", "--name", container, *flags(service, network), *entry, *words)
    return container


def once(
    service: Service,
    *command: str,
    network: str = "none",
    user: str | None = None,
    stdin: IO[bytes] | None = None,
    stdout: IO[bytes] | None = None,
    allowed: tuple[int, ...] = (0,),
) -> str:
    """Run a command in a container of its own, beside the service and with its rights; what it printed."""
    entry, words = command_line(replace(service, entrypoint=(command[0],), command=command[1:]))
    who = ["--user", user] if user else []
    done = subprocess.run(
        ["docker", "run", "--rm", "--interactive", *flags(service, network), *who, *entry, *words],
        stdin=stdin or subprocess.DEVNULL, stdout=stdout or subprocess.PIPE, stderr=subprocess.PIPE,
    )  # fmt: skip
    if done.returncode not in allowed:
        raise RuntimeError(f"{command[0]} ended with {done.returncode}: {done.stderr.decode(errors='replace')[-900:]}")
    return (done.stdout or b"").decode(errors="replace")


def kill(container: str) -> None:
    docker("kill", container)


def running(container: str) -> bool:
    return docker("inspect", "--format", "{{.State.Running}}", container, check=False).stdout.strip() == "true"


def logs(container: str, lines: int = 25) -> str:
    done = docker("logs", "--tail", str(lines), container, check=False)
    return (done.stdout + done.stderr).strip()


def wait(what: str, ready: Callable[[], bool], seconds: float = 90, container: str = "") -> None:
    until = time.time() + seconds
    while time.time() < until:
        if ready():
            return
        if container and not running(container):
            break
        time.sleep(0.5)
    if container:
        print(logs(container), flush=True)
    raise RuntimeError(f"waited in vain: {what}")


def memory(what: str, container: str) -> None:
    """The most memory the container ever used, and what it holds now without cached files."""
    folder = "/sys/fs/cgroup"
    asked = docker("exec", container, "cat", f"{folder}/memory.peak", f"{folder}/memory.stat", check=False).stdout
    peak, own = re.match(r"\d+", asked), re.search(r"^anon (\d+)", asked, re.M)
    if peak and own:
        figure(f"memory of {what}", f"{size(int(own[1]))} now, {size(int(peak[0]))} at most with cached files")
    else:
        figure(f"memory of {what}", "could not be read")


def small_disk(name: str, megabytes: int, holder: Service) -> str:
    """A volume that is full after `megabytes`. It is in memory and gone once nothing uses it, so a container that
    does nothing holds it."""
    volume = f"{PREFIX}-{name}"
    options = ("type=tmpfs", "device=tmpfs", f"o=size={megabytes}m,mode=0755")
    docker("volume", "create", "--driver", "local", *(w for o in options for w in ("--opt", o)), volume)
    start(f"{name}-holder", replace(holder, name="holder", mounts=(Mount(volume, "/held"),), entrypoint=("sleep",),
                                    command=("infinity",)), "none")  # fmt: skip
    return volume


def secret_file(name: str, file: str, text: str, like: Service) -> str:
    """A volume with one file that only the recorder's user can read."""
    volume = f"{PREFIX}-{name}"
    ours, theirs = os.pipe()  # so the text is in no file of the runner; a pipe holds far more than these few lines
    with open(theirs, "wb") as into:
        into.write(text.encode())
    with open(ours, "rb") as content:
        once(replace(like, mounts=(Mount(volume, "/secret"),)),
             "sh", "-c", 'umask 077; cat > "/secret/$0"', file, stdin=content)  # fmt: skip
    return volume


def remove_everything() -> None:
    for kind, remove in (("container", ("rm", "--force", "--volumes")), ("volume", ("volume", "rm")),
                         ("network", ("network", "rm"))):  # fmt: skip
        found = docker(kind, "ls", *(("--all",) if kind == "container" else ()), "--quiet", "--filter",
                       f"name={PREFIX}-", check=False).stdout.split()  # fmt: skip
        if found:
            docker(*remove, *found, check=False)


# ---------------------------------------------------------------- the archive


@dataclass(frozen=True)
class Piece:
    number: int
    name: str  # as the database named it
    path: Path
    end: float  # when something was last written to it


@dataclass(frozen=True)
class Base:
    path: Path
    first: int  # the first piece a restore from it needs
    end: float  # when it was complete: the earliest minute it can give
    position: str = ""  # where in the first piece the replay starts (MariaDB)


def fetch(volume: str, into: str, like: Service, number: Callable[[str], int | None]) -> list[Piece]:
    """The pieces in the archive, copied out while the recorder goes on writing."""
    target, archive = folder / into, folder / f"{into}.tar"
    target.mkdir(exist_ok=True)
    with archive.open("wb") as out:  # tar ends with 1 when a file grew while it was read
        once(replace(like, mounts=(Mount(volume, "/journal", read_only=True),)),
             "tar", "-C", "/journal", "-cf", "-", ".", stdout=out, allowed=(0, 1))  # fmt: skip
    with tarfile.open(archive) as opened:
        opened.extractall(target, filter="data")
    archive.unlink()
    found: dict[int, Piece] = {}
    for path in sorted(target.iterdir()):  # an unfinished piece comes after a finished one of the same name
        count = number(path.name)
        if count is not None:
            found.setdefault(count, Piece(count, path.name.removesuffix(".partial"), path, path.stat().st_mtime))
    return sorted(found.values(), key=lambda piece: piece.number)


def missing(pieces: Iterable[Piece]) -> list[int]:
    have = {piece.number for piece in pieces}
    return [number for number in range(min(have), max(have) + 1) if number not in have] if have else []


def offered(bases: Iterable[Base], pieces: Iterable[Piece]) -> list[tuple[float, float]]:
    """From when to when each base copy can be brought: as far as the pieces follow each other without a hole."""
    have, found = {piece.number: piece for piece in pieces}, []
    for base in bases:
        number, last = base.first, None
        while number in have:
            last, number = have[number], number + 1
        if last and last.end - SLACK > base.end:
            found.append((base.end, last.end - SLACK))
    return found


def is_offered(minute: float, ranges: Iterable[tuple[float, float]]) -> bool:
    return any(begin <= minute <= end for begin, end in ranges)


def put_pieces(volume: str, pieces: Iterable[Piece], like: Service) -> None:
    """Write the pieces into a new volume, readable for the database's user."""

    def readable(entry: tarfile.TarInfo) -> tarfile.TarInfo:
        entry.mode, entry.uid, entry.gid = 0o644, 0, 0
        return entry

    archive = folder / "pieces.tar"
    with tarfile.open(archive, "w") as written:
        for piece in pieces:
            written.add(piece.path, piece.name, filter=readable)
    with archive.open("rb") as content:
        once(replace(like, mounts=(Mount(volume, "/journal"),), capabilities=()),
             "tar", "-C", "/journal", "--no-same-owner", "-xf", "-", stdin=content)  # fmt: skip
    archive.unlink()


def shrunk(paths: Iterable[Path]) -> float:
    """What gzip leaves of the files, as a share of their size."""
    before = after = 0
    packed = folder / "packed.gz"
    for path in paths:
        with path.open("rb") as source, gzip.open(packed, "wb", compresslevel=6) as target:
            while data := source.read(MB):
                target.write(data)
        before, after = before + path.stat().st_size, after + packed.stat().st_size
    packed.unlink(missing_ok=True)
    return after / before if before else 0.0


def utc(moment: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(moment))


# ---------------------------------------------------------------- what is written, the same for both databases


def text_of(row: str) -> str:
    """About 350 characters, as an application's text: some of it differs in every row, some repeats."""
    return (
        f"concat('Order ', {row}, ' for customer ', {row} % 997, ', to street ', {row} % 89, '. ', md5(concat({row})), "
        f"md5(concat({row}, 'b')), repeat(' Thank you for your order, we write to you when it leaves.', 4))"
    )


TABLES = """
create table orders (id integer primary key, note text, amount integer not null default 0);
create table filler (id integer primary key, note text);
create table marks (label varchar(80));
"""


@dataclass
class Outage:
    written: int = 0  # journal
    peak: int = 0  # the most backlog, on the disk
    longest: float = 0.0  # seconds one batch took
    lost: int = 0  # batches that were refused or are not complete


class Database:
    """What the two proofs share. `sql` runs statements in a container's database and returns what they answered."""

    service: Service
    container: str

    def sql(self, text: str, container: str = "", check: bool = True) -> str:
        done = docker("exec", "-i", *self.client(container or self.container), check=check, input=text)
        return done.stdout.strip()

    def series(self, count: int) -> str:
        """A table with the numbers 1 to `count`, as "n"."""
        raise NotImplementedError

    def client(self, container: str) -> list[str]:
        raise NotImplementedError

    def written(self) -> int:
        """Bytes of journal written since the server was made."""
        raise NotImplementedError

    def backlog(self) -> int:
        """Bytes of journal on the database's own disk."""
        raise NotImplementedError

    def batch(self, table: str, number: int) -> str:
        columns = "id, note" if table == "filler" else "id, note, amount"
        amount = "" if table == "filler" else ", 0"
        row = f"(n + {number * ROWS})"
        return f"insert into {table} ({columns}) select {row}, {text_of(row)}{amount} from {self.series(ROWS)};"

    def mark(self, label: str) -> None:
        self.sql(f"insert into marks values ('{label}');")

    def marks(self, container: str) -> set[str]:
        return set(self.sql("select label from marks;", container).splitlines())

    def state(self, container: str = "") -> str:
        """All of the application's rows in a few figures."""
        return self.sql("select count(*), sum(amount), sum(length(note)), max(id) from orders;", container)

    def note_minute(self) -> tuple[float, str]:
        """A minute with a pause on both sides, and the state at it."""
        time.sleep(2.5)
        minute, state = float(int(time.time())), self.state()
        time.sleep(2.5)
        return minute, state

    def measure_writing(self) -> None:
        text = f"select sum(length(note)) from orders where id > {SEED * ROWS};"
        before, began = self.written(), time.time()
        for number in range(SEED, SEED + LOAD):
            self.sql(self.batch("orders", number))
        stored, journal = int(self.sql(text)), self.written() - before
        figure(
            "journal per MB of new text", f"{journal / stored:.2f} MB ({size(stored)} in {time.time() - began:.0f} s)"
        )
        before, began = self.written(), time.time()
        self.sql(f"update orders set amount = amount + 1 where id <= {LOAD * ROWS // 2};")
        journal, touched = self.written() - before, LOAD * ROWS // 2
        figure("journal per changed row of 350 bytes, all at once", f"{journal / touched:.0f} bytes")

    def small_writes(self, first: int) -> Path:
        path = folder / f"small-{first}.sql"
        path.write_text(
            "".join(
                f"insert into orders (id, note) values ({first + n}, {text_of(str(first + n))});\n"
                f"update orders set amount = amount + 1 where id = {1 + n * 37 % ROWS};\n"
                for n in range(PAIRS)
            )
        )
        return path

    def write_while(self, first: int, meanwhile: Callable[[], None]) -> bool:
        """Small transactions, and `meanwhile` in the middle of them; whether every one of them succeeded."""
        before, began = self.written(), time.time()
        with self.small_writes(first).open("rb") as statements:
            writer = subprocess.Popen(["docker", "exec", "-i", *self.client(self.container)], stdin=statements,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)  # fmt: skip
            time.sleep(1)
            in_time = writer.poll() is None
            meanwhile()
            _out, error = writer.communicate(timeout=300)
        seconds, journal = time.time() - began, self.written() - before
        figure(
            "journal per small transaction", f"{journal / (2 * PAIRS):.0f} bytes ({2 * PAIRS / seconds:.0f} a second)"
        )
        arrived = int(self.sql(f"select count(*) from orders where id >= {first} and id < {first + PAIRS};"))
        if not in_time:
            say("the writes were over before it happened")
        if writer.returncode:
            say(error.decode(errors="replace")[-300:])
        return writer.returncode == 0 and arrived == PAIRS and in_time

    def write_through(self, batches: int) -> Outage:
        """Write batch after batch, each looked at and removed again, and watch the backlog."""
        found, before = Outage(), self.written()
        for number in range(batches):
            began = time.time()
            self.sql(self.batch("filler", number), check=False)
            found.longest = max(found.longest, time.time() - began)
            found.lost += self.sql("select count(*) from filler;", check=False) != str(ROWS)
            found.peak = max(found.peak, self.backlog())
            self.sql("truncate table filler;", check=False)
        found.written = self.written() - before
        say(f"{size(found.written)} of journal written, backlog at most {size(found.peak)}, "
            f"longest batch {found.longest:.1f} s")  # fmt: skip
        return found


# ---------------------------------------------------------------- PostgreSQL

SEGMENT = 16 * MB
WAL_SIZE = 128 * MB  # max_wal_size while the backlog is measured; the default, 1 GB, would hide it
PG_DATA = "/var/lib/postgresql/data"


class Postgres(Database):
    def __init__(self, image: str) -> None:
        described = odoo.services(PREFIX, odoo_image="odoo", db_image=image, odoo_port=1,
                                  db_password=DATABASE_PASSWORD, enterprise_folder=None)  # fmt: skip
        self.service = next(service for service in described.services if service.name == "db")
        self.plain = replace(self.service, capabilities=(), environment={})
        self.keep = PREFIX + "-db-data"

    def series(self, count: int) -> str:
        return f"generate_series(1, {count}) as n"

    def client(self, container: str) -> list[str]:
        return [container, "psql", "-U", "odoo", "-d", "proof", "-v", "ON_ERROR_STOP=1", "-qtAX"]

    def written(self) -> int:
        return int(self.sql("select pg_current_wal_insert_lsn() - '0/0'::pg_lsn;"))

    def backlog(self) -> int:
        return int(self.sql("select sum(size) from pg_ls_waldir();"))

    @staticmethod
    def number(name: str) -> int | None:
        """The place of a piece in the journal, from its name: 8 digits each for the timeline, the part and the piece."""
        found = re.fullmatch(r"[0-9A-F]{8}([0-9A-F]{8})([0-9A-F]{8})(\.partial)?", name)
        return int(found[1], 16) * (0x1_0000_0000 // SEGMENT) + int(found[2], 16) if found else None

    def up(self) -> None:
        self.container = start("db", replace(self.service, mounts=(Mount(self.keep, PG_DATA),)))
        ready = ("exec", self.container, "pg_isready", "-qh", "127.0.0.1")
        wait("PostgreSQL starts", lambda: not docker(*ready, check=False).returncode, container=self.container)
        docker("exec", self.container, "createdb", "-U", "odoo", "proof")

    def switch_on(self) -> None:
        started = "select pg_postmaster_start_time();"
        before = self.sql(started)
        self.sql(f"create role recorder login replication password '{RECORDER_PASSWORD}';")
        self.sql(f"alter system set max_slot_wal_keep_size = '{KEPT // MB}MB';")
        rule = f"echo 'host replication recorder samenet scram-sha-256' >> {PG_DATA}/pg_hba.conf"
        docker("exec", "--user", "postgres", self.container, "sh", "-c", rule)
        self.sql("select pg_reload_conf();")
        time.sleep(1)
        now = self.sql("select setting from pg_settings where name = 'max_slot_wal_keep_size';")
        waiting = self.sql("select count(*) from pg_settings where pending_restart;")
        expect("PostgreSQL needs no restart for the journal, only a reload",
               self.sql(started) == before and now == str(KEPT // MB) and waiting == "0", (now, waiting))  # fmt: skip
        self.secret = secret_file("pg-secret", "pgpass", f"*:*:*:recorder:{RECORDER_PASSWORD}\n", self.plain)

    def recorder(self, volume: str) -> Service:
        """Root without a single capability: nothing of the image has to be prepared for it."""
        return replace(
            self.plain, name="recorder", memory_folders=("/tmp",), environment={"PGPASSFILE": "/recorder/pgpass"},
            mounts=(Mount(volume, "/journal"), Mount(self.secret, "/recorder", read_only=True)),
        )  # fmt: skip

    def record(self, name: str, volume: str, slot: str, new: bool = True) -> str:
        who = ("-h", "db", "-U", "recorder", "-w")
        service = self.recorder(volume)
        if new:
            once(service, "pg_receivewal", *who, f"--slot={slot}", "--create-slot", network=NETWORK)
        command = (*who, "-D", "/journal", f"--slot={slot}", "--status-interval=1", "--verbose")
        return start(name, replace(service, entrypoint=("pg_receivewal",), command=command))

    def caught_up(self, recorder: str) -> None:
        now = self.sql("select pg_current_wal_flush_lsn();")
        there = f"select count(*) from pg_stat_replication where usename = 'recorder' and write_lsn >= '{now}';"
        wait("the recorder has everything", lambda: self.sql(there) != "0", container=recorder)

    def base(self, name: str) -> Base:
        path, began = folder / f"{name}.tar", time.time()
        command = ("pg_basebackup", "-h", "db", "-U", "recorder", "-w", "-D", "-", "-Ft", "-X", "none", "-c", "fast")
        with path.open("wb") as out:
            once(self.recorder(f"{PREFIX}-unused"), *command, network=NETWORK, stdout=out)
        seconds = time.time() - began
        with tarfile.open(path) as copied:
            label = copied.extractfile("backup_label")
            first = re.search(r"\(file ([0-9A-F]{24})\)", label.read().decode() if label else "")
        if not first:
            raise RuntimeError("the base copy does not say where it starts")
        figure(f"{name}", f"{size(path.stat().st_size)} in {seconds:.1f} s")
        return Base(path, self.number(first[1]) or 0, time.time())

    def restore(self, name: str, base: Base, pieces: list[Piece], minute: float | None) -> str | None:
        """A new server on new volumes, without a network, brought to `minute` (None: as far as the journal goes);
        its container, or None when PostgreSQL refused, with the reason in `self.refused`."""
        data, journal = f"{PREFIX}-{name}-data", f"{PREFIX}-{name}-journal"
        put_pieces(journal, [piece for piece in pieces if piece.number >= base.first], self.plain)
        lines = ['restore_command = \'cp "/journal/%f" "%p"\'', "recovery_target_action = 'promote'"]
        if minute is not None:
            lines.append(f"recovery_target_time = '{utc(minute)}+00'")
        script = (
            f'cd {PG_DATA} && tar -xf - && chmod 700 . && echo "$0" >> postgresql.auto.conf && touch recovery.signal'
        )
        mounts, began = (Mount(data, PG_DATA), Mount(journal, "/journal", read_only=True)), time.time()
        with base.path.open("rb") as content:
            once(
                replace(self.plain, mounts=mounts[:1]),
                "sh",
                "-c",
                script,
                "\n".join(lines),
                user="postgres",
                stdin=content,
            )
        container = start(name, replace(self.service, mounts=mounts), "none")
        asked = ("exec", container, "psql", "-U", "odoo", "-d", "postgres", "-tAc", "select pg_is_in_recovery()")
        until = time.time() + 240
        while docker(*asked, check=False).stdout.strip() != "f":
            if not running(container) or time.time() > until:
                self.refused = logs(container, 40)
                return None
            time.sleep(0.5)
        said = logs(container, 400)
        begin, end = re.search(r"redo starts at (\w+)/(\w+)", said), re.search(
            r"redo done at (\w+)/(\w+).*elapsed: ([\d.]+) s", said)  # fmt: skip
        if begin and end:
            replayed = (int(end[1], 16) - int(begin[1], 16)) * 2**32 + int(end[2], 16) - int(begin[2], 16)
            speed = replayed / max(float(end[3]), 0.01)
            figure(f"replay for '{name}'", f"{size(replayed)} at {size(speed)} a second")
        figure(f"whole restore for '{name}'", f"{time.time() - began:.0f} s")
        return container

    def kept_for(self, slot: str) -> tuple[str, int]:
        """The state of the recorder's place in the journal, and how much is kept for it."""
        status, _, kept = self.sql(
            "select wal_status, coalesce(pg_current_wal_lsn() - restart_lsn, 0) from pg_replication_slots "
            f"where slot_name = '{slot}';"
        ).partition("|")
        return status, int(kept or 0)

    def prove(self) -> None:
        bound = KEPT + 2 * WAL_SIZE
        first, second = f"{PREFIX}-journal-one", f"{PREFIX}-journal-two"
        self.up()
        self.sql(TABLES)
        for number in range(SEED):
            self.sql(self.batch("orders", number))
        self.switch_on()
        recorder = self.record("recorder", first, "one")
        base = self.base("base copy")
        with part("What is written"):
            figure("base copy after gzip", f"{shrunk([base.path]):.0%} (the plan assumes 25%)")
            self.measure_writing()

        with part("To the minute"):
            self.mark("A")
            late = subprocess.Popen(
                ["docker", "exec", "-i", *self.client(self.container)], stdin=subprocess.PIPE, text=True
            )
            assert late.stdin
            late.stdin.write("begin; insert into marks values ('late'); select pg_sleep(6); commit;")
            late.stdin.close()
            minute, state = self.note_minute()
            late.wait(60)
            self.mark("B")
            self.caught_up(recorder)  # without closing the piece: the newest one is used as it is
            pieces = fetch(first, "one", self.plain, self.number)
            figure("journal after gzip", f"{shrunk([p.path for p in pieces[:-1]][:12]):.0%} (the plan assumes 40%)")
            memory("the database", self.container)
            memory("the recorder", recorder)
            expect("the minute is offered", is_offered(minute, offered([base], pieces)))
            back = self.restore("to-the-minute", base, pieces, minute)
            expect("PostgreSQL goes back to the minute, on a new volume without a network", back is not None)
            if back:
                marks = self.marks(back)
                expect("row A is there", "A" in marks, marks)
                expect("row B is not", "B" not in marks, marks)
                expect("a change that began before the minute and was confirmed after it is not", "late" not in marks)
                expect(
                    "every other row is as it was at the minute", self.state(back) == state, (self.state(back), state)
                )
                memory("the database after a restore", back)
            docker("rm", "--force", "--volumes", f"{PREFIX}-to-the-minute", check=False)

        with part("A minute after the last change"):
            after = self.restore("after-the-last", base, pieces, time.time() + 3600)
            expect("PostgreSQL stops with an error for a minute after the last change",
                   after is None and "recovery ended before configured recovery target was reached" in self.refused,
                   "it started" if after else self.refused[-300:])  # fmt: skip
            end = self.restore("to-the-end", base, pieces, None)
            expect("without a minute it goes to the end of the journal", end is not None)
            if end:
                expect("the last change is there", {"A", "B", "late"} <= self.marks(end), self.marks(end))

        with part("The recorder is killed for a moment"):
            ok = self.write_while(10_000_000, lambda: kill(recorder))
            expect("every small transaction succeeds while the recorder is killed", ok)
            recorder = self.record("recorder", first, "one", new=False)
            self.caught_up(recorder)
            pieces = fetch(first, "one", self.plain, self.number)
            expect("it goes on where it was, without a gap", not missing(pieces), missing(pieces))

        # a small max_wal_size, so that what is kept for the recorder shows
        self.sql(f"alter system set max_wal_size = '{WAL_SIZE // MB}MB';")
        self.sql("alter system set min_wal_size = '32MB';")
        self.sql("select pg_reload_conf();")

        with part("The recorder is gone for long: a gap"):
            docker("kill", recorder)
            outage = self.write_through(OUTAGE)
            self.mark("in the gap")
            lost_minute, _state = self.note_minute()
            self.sql("checkpoint;")
            status, kept = self.kept_for("one")
            expect("every write succeeds without a recorder", outage.lost == 0, f"{outage.lost} batches lost")
            expect("the backlog stays within its limit", outage.peak <= bound, f"{size(outage.peak)} of {size(bound)}")
            expect("PostgreSQL gives the recorder's place up", (status, kept) == ("lost", 0), (status, size(kept)))
            figure("backlog without a recorder", f"{size(outage.peak)} at most, for {size(outage.written)} written, with "
                   f"a limit of {size(KEPT)} and max_wal_size {size(WAL_SIZE)}")  # fmt: skip
            recorder = self.record("recorder", first, "one", new=False)
            time.sleep(8)
            say("the old recorder says:", logs(recorder, 3))
            streaming = self.sql("select count(*) from pg_stat_replication where usename = 'recorder';")
            expect("the old recorder cannot go on by itself", streaming == "0", streaming)
            recorder = self.record("recorder", second, "two")
            self.caught_up(recorder)
            pieces += fetch(second, "two", self.plain, self.number)
            hole = missing(pieces)
            expect("the gap is noticed", bool(hole))
            ranges = offered([base], pieces)
            expect("a minute in the gap is not offered", not is_offered(lost_minute, ranges), ranges)
            expect("the minute before the gap still is", is_offered(minute, ranges), ranges)
            wrong = self.restore("in-the-gap", base, pieces, lost_minute)
            expect("PostgreSQL itself refuses a minute in the gap", wrong is None, "it started")
            new = self.base("new base copy")
            self.mark("C")
            minute, _state = self.note_minute()
            self.mark("D")
            self.caught_up(recorder)
            again = fetch(second, "two", self.plain, self.number)
            pieces = [p for p in pieces if p.number < again[0].number] + again
            expect("after a new base copy minutes are offered again", is_offered(minute, offered([base, new], pieces)))
            back = self.restore("after-the-gap", new, pieces, minute)
            marks = self.marks(back) if back else set()
            expect("and such a minute can be restored", "C" in marks and "D" not in marks, marks or self.refused[-300:])

        with part("The archive's disk is full"):
            docker("rm", "--force", "--volumes", recorder)
            self.sql("select pg_drop_replication_slot('two');")
            full = small_disk("full", 40, self.plain)
            recorder = self.record("full-recorder", full, "three")
            outage = self.write_through(OUTAGE)
            say("the recorder says:", logs(recorder, 3), "| it runs:", running(recorder))
            expect("its disk is full", "No space left on device" in logs(recorder, 400))
            expect("every write succeeds with a full archive", outage.lost == 0, f"{outage.lost} batches lost")
            expect("the backlog stays within its limit then too", outage.peak <= bound, size(outage.peak))
            figure("backlog with a full archive", f"{size(outage.peak)} at most, for {size(outage.written)} written")
            docker("rm", "--force", "--volumes", recorder)

        with part("The same without the limit"):
            self.sql("alter system set max_slot_wal_keep_size = -1;")
            self.sql("select pg_reload_conf();")
            once(self.recorder(f"{PREFIX}-unused"), "pg_receivewal", "-h", "db", "-U", "recorder", "-w", "--slot=four",
                 "--create-slot", network=NETWORK)  # fmt: skip
            outage = self.write_through(OUTAGE)
            expect("without the limit the backlog grows with every write", outage.peak > bound, size(outage.peak))
            self.sql(f"alter system set max_slot_wal_keep_size = '{KEPT // MB}MB';")
            self.sql("select pg_reload_conf();")
            self.sql("checkpoint;")
            expect("setting the limit frees the disk without a restart", self.backlog() <= bound, size(self.backlog()))


# ---------------------------------------------------------------- MariaDB

FILE_SIZE = 16 * MB
MARIA_DATA = "/var/lib/mysql"
JOURNAL = (
    "--log-bin=journal",
    "--server-id=1",
    "--binlog-format=ROW",
    f"--max-binlog-size={FILE_SIZE}",
    f"--max-binlog-total-size={KEPT}",
    "--slave-connections-needed-for-purge=0",
)


class MariaDB(Database):
    def __init__(self, image: str) -> None:
        config = folder / "config"
        config.mkdir()
        write_secrets(config)
        self.password = (config / "db-root-password").read_text()
        values = {IMAGE: "erpnext", DB_IMAGE: image, CACHE_IMAGE: "redis", PORT: "1"}
        described = frappe_layout(settings, "production", values, config)
        self.service = next(service for service in described.services if service.name == "db")
        self.secrets = tuple(mount for mount in self.service.mounts if mount.is_folder)
        self.plain = replace(self.service, capabilities=(), environment={}, limits={})
        self.keep = PREFIX + "-db-data"

    def series(self, count: int) -> str:
        return f"(select seq as n from seq_1_to_{count}) as numbers"

    def client(self, container: str) -> list[str]:
        return ["-e", f"MYSQL_PWD={self.password}", container, "mariadb", "-uroot", "-N", "-B", "-D", "proof"]

    def written(self) -> int:
        return int(self.sql("show global status like 'Binlog_bytes_written';").split()[-1])

    def files(self) -> dict[str, int]:
        rows = (line.split() for line in self.sql("show binary logs;").splitlines())
        return {row[0]: int(row[1]) for row in rows}

    def backlog(self) -> int:
        return sum(self.files().values())

    @staticmethod
    def number(name: str) -> int | None:
        found = re.fullmatch(r"journal\.(\d{6,})", name)
        return int(found[1]) if found else None

    def ready(self, container: str) -> bool:
        """Over TCP: while the image prepares the database, only its socket answers."""
        asked = docker("exec", "-e", f"MYSQL_PWD={self.password}", container, "mariadb", "-uroot", "-h127.0.0.1",
                       "-Ne", "select 1", check=False)  # fmt: skip
        return asked.stdout.strip() == "1"

    def up(self, *options: str) -> None:
        mounts = (Mount(self.keep, MARIA_DATA), *self.secrets)
        service = replace(self.service, mounts=mounts, command=(*self.service.command, *options))
        self.container = start("db", service)
        wait("MariaDB starts", lambda: self.ready(self.container), 150, self.container)

    def switch_on(self) -> None:
        began = time.time()
        docker("stop", "--time", "60", self.container)
        self.up(*JOURNAL)
        figure("MariaDB is away while the journal is switched on", f"{time.time() - began:.0f} s")
        asked = "select @@log_bin, @@binlog_format, @@max_binlog_total_size, @@slave_connections_needed_for_purge;"
        found = self.sql(asked).split()
        expect("MariaDB keeps a journal with the limits it was given", found == ["1", "ROW", str(KEPT), "0"], found)
        self.sql(
            f"create user recorder identified by '{RECORDER_PASSWORD}'; grant replication slave on *.* to recorder;"
        )
        text = f"[client]\nuser=recorder\npassword={RECORDER_PASSWORD}\n"
        self.secret = secret_file("maria-secret", "recorder.cnf", text, self.plain)

    def record(self, name: str, volume: str, first: str) -> str:
        """Receive the journal from the file `first` on. Root without a single capability, as for PostgreSQL."""
        return start(
            name,
            replace(
                self.plain, name="recorder", memory_folders=("/tmp",),
                mounts=(Mount(volume, "/journal"), Mount(self.secret, "/recorder", read_only=True)),
                entrypoint=("mariadb-binlog",),
                command=("--defaults-extra-file=/recorder/recorder.cnf", "--read-from-remote-server", "--host=db", "--raw",
                         "--stop-never", "--stop-never-slave-server-id=900", "--result-file=/journal/", first),
            ),
        )  # fmt: skip

    def caught_up(self, recorder: str) -> None:
        """The newest file is in the archive and has stopped growing: nobody writes now."""
        newest, seen = list(self.files())[-1], ""

        def quiet() -> bool:
            nonlocal seen
            before = seen
            seen = docker("exec", recorder, "stat", "-c", "%s", f"/journal/{newest}", check=False).stdout.strip()
            time.sleep(0.5)
            return bool(seen) and seen == before

        wait("the recorder has everything", quiet, container=recorder)

    def base(self, name: str, user: str) -> Base:
        """mariadb-backup in the running database container, with the rights that one has."""
        path, login_file, began = folder / f"{name}.stream", f"/tmp/login-{user}.cnf", time.time()
        login = f"[client]\nuser=root\npassword={self.password}\n"
        docker("exec", "-i", "--user", user, self.container, "sh", "-c", f"umask 077; cat > {login_file}",
               input=login)  # fmt: skip
        command = ("mariadb-backup", f"--defaults-extra-file={login_file}", "--backup", "--stream=xbstream",
                   f"--target-dir=/tmp/copy-{user}")  # fmt: skip
        with path.open("wb") as out:
            done = subprocess.run(["docker", "exec", "--user", user, self.container, *command], stdout=out,
                                  stderr=subprocess.PIPE)  # fmt: skip
        docker("exec", "--user", user, self.container, "rm", "-rf", login_file, f"/tmp/copy-{user}")
        said = done.stderr.decode(errors="replace")
        if done.returncode or "completed OK!" not in said:
            raise RuntimeError(f"mariadb-backup as {user} ended with {done.returncode}: {said[-900:]}")
        figure(f"{name} (as {user})", f"{size(path.stat().st_size)} in {time.time() - began:.1f} s")
        # where the journal has to be replayed from is in the copy itself: unpack it once to read it
        with path.open("rb") as content:
            place = once(self.plain_on(f"{PREFIX}-look-{user}-{int(began)}"), "sh", "-c",
                         f"cd {MARIA_DATA} && mbstream -x && cat mariadb_backup_binlog_info 2>/dev/null || "
                         "cat xtrabackup_binlog_info", user="mysql", stdin=content).split()  # fmt: skip
        return Base(path, self.number(place[0]) or 0, time.time(), place[1])

    def plain_on(self, volume: str) -> Service:
        return replace(self.plain, mounts=(Mount(volume, MARIA_DATA),))

    def restore(self, name: str, base: Base, pieces: list[Piece], minute: float | None) -> str:
        """A new server on new volumes, without a network, brought to `minute` (None: to the end); its container."""
        data, journal, began = f"{PREFIX}-{name}-data", f"{PREFIX}-{name}-journal", time.time()
        needed = [piece for piece in pieces if piece.number >= base.first]
        put_pieces(journal, needed, self.plain)
        with base.path.open("rb") as content:
            once(self.plain_on(data), "mbstream", "-x", "-C", MARIA_DATA, user="mysql", stdin=content)
        once(self.plain_on(data), "mariadb-backup", "--prepare", f"--target-dir={MARIA_DATA}", user="mysql")
        mounts = (Mount(data, MARIA_DATA), *self.secrets, Mount(journal, "/journal", read_only=True))
        container = start(name, replace(self.service, mounts=mounts), "none")
        wait("the restored MariaDB starts", lambda: self.ready(container), 150, container)
        replaying = time.time()
        done = self.replay(container, base, needed, minute)
        if done.returncode:
            raise RuntimeError(f"the replay ended with {done.returncode}: {done.stderr[-600:]}")
        length, seconds = sum(p.path.stat().st_size for p in needed), time.time() - replaying
        figure(f"replay for '{name}'", f"{size(length)} at {size(length / max(seconds, 0.01))} a second")
        figure(f"whole restore for '{name}'", f"{time.time() - began:.0f} s")
        return container

    def replay(
        self, container: str, base: Base, pieces: list[Piece], minute: float | None, into: str = "", zone: str = "UTC"
    ) -> subprocess.CompletedProcess[str]:
        """Read the pieces up to the minute, into the database or, with `into`, into another command."""
        stop = [f"--stop-datetime={utc(minute)}"] if minute is not None else []
        script = f'mariadb-binlog "$@" | {into or "mariadb -uroot --binary-mode"}'
        names = [f"/journal/{piece.name}" for piece in pieces]
        return docker(
            "exec", "-e", f"MYSQL_PWD={self.password}", "-e", f"TZ={zone}", container, "bash", "-o", "pipefail", "-c",
            script, "replay", f"--start-position={base.position}", *stop, *names, check=False,
        )  # fmt: skip

    def newest(self) -> str:
        return list(self.files())[-1]

    def prove(self) -> None:
        bound = KEPT + 2 * FILE_SIZE  # the file being written is never removed, and one is only closed when it is full
        first, second = f"{PREFIX}-journal-one", f"{PREFIX}-journal-two"
        self.up()
        docker(
            "exec",
            "-e",
            f"MYSQL_PWD={self.password}",
            self.container,
            "mariadb",
            "-uroot",
            "-e",
            "create database proof",
        )
        self.sql(TABLES)
        for number in range(SEED):
            self.sql(self.batch("orders", number))
        self.switch_on()
        recorder = self.record("recorder", first, self.newest())
        base = None
        for user in ("mysql", "root"):
            try:
                base = self.base("base copy", user)
                break
            except RuntimeError as error:
                say(error)
        expect("mariadb-backup works with the reduced rights of the database's container", base is not None)
        if base is None:
            raise RuntimeError("there is no base copy to go on with")
        with part("What is written"):
            figure("base copy after gzip", f"{shrunk([base.path]):.0%} (the plan assumes 25%)")
            self.measure_writing()

        with part("To the minute"):
            self.mark("A")
            late = subprocess.Popen(
                ["docker", "exec", "-i", *self.client(self.container)], stdin=subprocess.PIPE, text=True
            )
            assert late.stdin
            late.stdin.write("begin; insert into marks values ('late'); do sleep(6); commit;")
            late.stdin.close()
            minute, state = self.note_minute()
            late.wait(60)
            self.mark("B")
            self.caught_up(recorder)  # without closing the file: the newest one is used as it is
            pieces = fetch(first, "one", self.plain, self.number)
            figure("journal after gzip", f"{shrunk([p.path for p in pieces[:-1]][:12]):.0%} (the plan assumes 40%)")
            memory("the database", self.container)
            memory("the recorder", recorder)
            expect("the minute is offered", is_offered(minute, offered([base], pieces)))
            back = self.restore("to-the-minute", base, pieces, minute)
            marks = self.marks(back)
            expect(
                "MariaDB goes back to the minute, on a new volume without a network: row A is there",
                "A" in marks,
                marks,
            )
            expect("row B is not", "B" not in marks, marks)
            expect("a change that began before the minute and was confirmed after it is not", "late" not in marks)
            expect("every other row is as it was at the minute", self.state(back) == state, (self.state(back), state))
            memory("the database after a restore", back)
            health = self.service.health
            if health:
                asked = docker("exec", back, *health.command, check=False)
                say("the panel's health check of the restored database:", "passes" if not asked.returncode else "FAILS")
            needed = [piece for piece in pieces if piece.number >= base.first]
            here = self.replay(back, base, needed, minute, "wc -c").stdout.strip()
            there = self.replay(back, base, needed, minute, "wc -c", "EAST-3").stdout.strip()
            expect("mariadb-binlog reads the minute as local time", here != there, (here, there))
            docker("rm", "--force", "--volumes", back)

        with part("A minute after the last change"):
            back = self.restore("after-the-last", base, pieces, time.time() + 3600)
            marks = self.marks(back)
            expect(
                "a minute after the last change gives everything, without an error", {"A", "B", "late"} <= marks, marks
            )
            docker("rm", "--force", "--volumes", back)

        with part("The recorder is killed for a moment"):
            ok = self.write_while(10_000_000, lambda: kill(recorder))
            expect("every small transaction succeeds while the recorder is killed", ok)
            pieces = fetch(first, "one", self.plain, self.number)
            recorder = self.record("recorder", first, pieces[-1].name)
            self.caught_up(recorder)
            pieces = fetch(first, "one", self.plain, self.number)
            expect("it goes on where it was, without a gap", not missing(pieces), missing(pieces))

        with part("The recorder is gone for long: a gap"):
            docker("kill", recorder)
            self.sql("set global slave_connections_needed_for_purge = 1;")
            outage = self.write_through(OUTAGE // 2)
            lost = outage.lost
            expect("with slave_connections_needed_for_purge=1, its default, nothing is removed without a recorder",
                   outage.peak > bound, f"{size(outage.peak)} of {size(bound)}")  # fmt: skip
            figure("backlog with the default of 1", f"{size(outage.peak)} at most, for {size(outage.written)} written")
            self.sql("set global slave_connections_needed_for_purge = 0;")
            self.sql("flush binary logs;")
            expect("with 0 it is removed at once, without a restart", self.backlog() <= bound, size(self.backlog()))
            outage = self.write_through(OUTAGE // 2)
            lost += outage.lost
            self.mark("in the gap")
            lost_minute, _state = self.note_minute()
            expect("every write succeeds without a recorder", lost == 0, f"{lost} batches lost")
            expect("max_binlog_total_size keeps the backlog within its limit", outage.peak <= bound, size(outage.peak))
            figure("backlog without a recorder", f"{size(outage.peak)} at most, for {size(outage.written)} written, with "
                   f"a limit of {size(KEPT)} and files of {size(FILE_SIZE)}")  # fmt: skip
            recorder = self.record("recorder", first, pieces[-1].name)
            time.sleep(5)
            say("the old recorder says:", logs(recorder, 3))
            expect("the old recorder cannot go on by itself", not running(recorder))
            self.sql("flush binary logs;")
            recorder = self.record("recorder", second, self.newest())
            self.caught_up(recorder)
            pieces += fetch(second, "two", self.plain, self.number)
            hole = missing(pieces)
            expect("the gap is noticed", bool(hole))
            ranges = offered([base], pieces)
            expect("a minute in the gap is not offered", not is_offered(lost_minute, ranges), ranges)
            expect("the minute before the gap still is", is_offered(minute, ranges), ranges)
            new = self.base("new base copy", "root")
            self.mark("C")
            minute, _state = self.note_minute()
            self.mark("D")
            self.caught_up(recorder)
            again = fetch(second, "two", self.plain, self.number)
            pieces = [p for p in pieces if p.number < again[0].number] + again
            expect("after a new base copy minutes are offered again", is_offered(minute, offered([base, new], pieces)))
            back = self.restore("after-the-gap", new, pieces, minute)
            marks = self.marks(back)
            expect("and such a minute can be restored", "C" in marks and "D" not in marks, marks)
            # only read, not into the database: whether MariaDB's own tool would notice the hole
            put_pieces(f"{PREFIX}-hole", pieces, self.plain)
            reader = replace(self.plain, mounts=(Mount(f"{PREFIX}-hole", "/journal", read_only=True),))
            script = 'mariadb-binlog "$@" 2>&1 >/dev/null; echo "ended with $?"'
            names = [f"/journal/{p.name}" for p in pieces if p.number >= base.first]
            told = once(reader, "bash", "-c", script, "read", *names).strip()[-300:]
            figure("mariadb-binlog reading across the gap", told.replace("\n", " / "))
            docker("rm", "--force", "--volumes", recorder, back)

        with part("The archive's disk is full"):
            full = small_disk("full", 40, self.plain)
            recorder = self.record("full-recorder", full, self.newest())
            outage = self.write_through(OUTAGE)
            alive = running(recorder)
            say("the recorder says:", logs(recorder, 3), "| it runs:", alive)
            held = f"{PREFIX}-full-holder"
            left = docker("exec", held, "df", "--output=avail", "/held").stdout.split()[-1]
            expect("its disk is full", int(left) < 1024, f"{left} KB left")
            expect("every write succeeds with a full archive", outage.lost == 0, f"{outage.lost} batches lost")
            expect("the backlog stays within its limit then too", outage.peak <= bound, size(outage.peak))
            figure("backlog with a full archive", f"{size(outage.peak)} at most, for {size(outage.written)} written; the "
                   f"recorder {'still runs' if alive else 'ended by itself'}")  # fmt: skip
            script = 'for f in /held/journal.*; do mariadb-binlog "$f" >/dev/null 2>&1 || echo "${f##*/}"; done'
            broken = docker("exec", held, "bash", "-c", script).stdout.split()
            figure("pieces that cannot be read after the disk was full", ", ".join(broken) or "none")


def main() -> int:
    global folder
    kinds: dict[str, tuple[str, type[Postgres] | type[MariaDB], str]] = {
        "postgres": ("PostgreSQL", Postgres, settings.postgres_image),
        "mariadb": ("MariaDB", MariaDB, settings.frappe_database_image),
    }
    if len(sys.argv) != 4 or sys.argv[1] not in kinds:
        print(__doc__)
        return 2
    title, proof, usual = kinds[sys.argv[1]]
    image, folder = sys.argv[2], Path(sys.argv[3]).resolve()
    expect(f"the image is the one the panel uses, {usual}, pinned", image.startswith(f"{usual}@sha256:"), image)
    folder.mkdir(parents=True, exist_ok=True)
    docker("pull", "--quiet", image)
    remove_everything()
    docker("network", "create", "--internal", NETWORK)
    began = time.time()
    try:
        with part(title):
            proof(image).prove()
    finally:
        if failed:
            say("the database's last words:\n" + logs(f"{PREFIX}-db"))
        remove_everything()
    figure("the whole proof", f"{time.time() - began:.0f} s")
    return finish(title)


folder = Path()

if __name__ == "__main__":
    raise SystemExit(main())
