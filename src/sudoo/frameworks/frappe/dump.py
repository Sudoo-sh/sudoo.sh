"""An uploaded database file, read as what it is: SQL somebody else wrote, that will run in this server's database.

How it is kept from acting outside the instance's own database:

1. **Nothing of the file is passed on that was not recognised.** `clean` reads it line by line and knows only what
   `bench backup` writes: tables, sequences and rows of plain values. For the tables it also knows every word. So a
   view, a trigger, a routine, an event, a user or a right (and with them every DEFINER), `USE`, a name in another
   database (`a`.`b`), a query, `LOAD DATA`, `INTO OUTFILE`, `LOAD_FILE`, `DATA DIRECTORY` and an engine that reads files
   or other servers are refused, because they are not among it; there is no list of bad words to get past. Every
   setting the file makes for its session is left out, and the panel writes its own.
2. **Everybody downstream reads it the same way.** A string ends where this module says it does: the session's character
   set and SQL mode are the panel's, a line break or a zero byte in a string is refused, and `/*` in a string is written
   `/\\*`, which is the same text. That matters because `bench restore` deletes lines that look like certain comments
   before the client sees them: a deleted line could otherwise turn text into commands.
3. **The client runs no commands of its own.** The first line puts it into its sandbox mode, where `\\!`, `system`,
   `source`, `tee` and the like are errors. `bench restore` removes that line in the wording of MariaDB's own dump
   program, so it has another wording here. A client that does not know the mode stops at it.
4. **The rows are written by the site's own database user** (`bench restore` does that), who has rights in the site's
   database only and not the FILE right. That would hold if 1 failed.
"""

from __future__ import annotations

import gzip
import json
import re
import zlib
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, cast

from sudoo.frameworks.importing import ImportProblem

SANDBOX = rb"/*M!999999\- the client runs no commands of its own from here on */ "

_HEADER = (
    SANDBOX,
    b"SET NAMES utf8mb4;",
    b"SET TIME_ZONE='+00:00';",
    b"SET SQL_MODE='NO_AUTO_VALUE_ON_ZERO';",
    b"SET UNIQUE_CHECKS=0, FOREIGN_KEY_CHECKS=0;",
    b"SET AUTOCOMMIT=0;",
)

_NAME = rb"`((?:[^`\\\n\r\x00]|``){1,128})`"
_TEXT = rb"'(?:[^'\\\n\r\x00]++|\\[^\n\r\x00]|'')*+'"
_VALUE = rb"(?:NULL|(?:_binary )?" + _TEXT + rb"|0x[0-9A-Fa-f]++|-?[0-9]++(?:\.[0-9]++)?(?:[eE][-+]?[0-9]++)?)"
_ROW = rb"\(" + _VALUE + rb"(?:," + _VALUE + rb")*+\)"

_ROWS = re.compile(_ROW + rb"(?:, ?" + _ROW + rb")*+([,;])\n")
_INSERT = re.compile(rb"INSERT INTO " + _NAME + rb"(?: \((`[^`\n]++`(?:, ?`[^`\n]++`)*+)\))? VALUES[ \n]")
_CREATE = re.compile(rb"CREATE TABLE " + _NAME + rb" \(\n")
_SEQUENCE = re.compile(
    rb"CREATE SEQUENCE " + _NAME + rb" start with -?\d+ minvalue -?\d+ maxvalue -?\d+ increment by -?\d+"
    rb" (?:nocache|cache \d+) (?:nocycle|cycle)(?: ENGINE=(?:InnoDB|Aria|MyISAM))?;\n"
)
_SETVAL = re.compile(rb"(?:DO|SELECT) SETVAL\(" + _NAME + rb", -?\d+, [01]\);\n")

_NAMES = re.compile(rb"/\*!40101 SET NAMES (\w+) \*/;\n")
_LEFT_OUT = re.compile(
    rb"/\*M?!\d+ SET [A-Za-z0-9_@=:+'\", ]+\*/;\n"  # what the session is like: _HEADER says that here
    rb"|SET @OLD_AUTOCOMMIT=@@AUTOCOMMIT, @@AUTOCOMMIT=0;\n|SET AUTOCOMMIT=@OLD_AUTOCOMMIT;\n|set autocommit=0;\n"
    rb"|(?i:COMMIT);\n"
    rb"|/\*M!999999\\- enable the sandbox mode \*/ ?\n"
    rb"|/\*!40000 ALTER TABLE `[^`\n]+` (?:DIS|EN)ABLE KEYS \*/;\n"
    rb"|LOCK TABLES `[^`\n]+` WRITE;\n|UNLOCK TABLES;\n"
    rb"|DROP (?:TABLE|SEQUENCE) IF EXISTS `[^`\n]+`;\n"  # the database is new
)

_TOKEN = re.compile(
    rb"(?P<space>[ \n]+)|(?P<name>" + _NAME.replace(b"(", b"(?:", 1) + rb")|(?P<text>" + _TEXT + rb")"
    rb"|(?P<number>-?\d+(?:\.\d+)?)|(?P<word>[A-Za-z_][A-Za-z0-9_]*)|(?P<sign>[(),=<>+])|(?P<end>;)"
)
_WORDS = frozenset(
    # columns
    b"varchar char text tinytext mediumtext longtext int tinyint smallint mediumint bigint decimal double float bit date "
    b"datetime time timestamp year json uuid inet6 blob tinyblob mediumblob longblob varbinary binary enum set unsigned "
    b"zerofill not null default auto_increment on update current_timestamp comment character collate compressed "
    # what a column is made of from others
    b"generated always as virtual persistent stored check json_valid case when then else end is in and or concat "
    b"concat_ws coalesce ifnull if lower upper cast "
    # keys and the table's own options
    b"primary unique fulltext key using btree hash engine charset row_format key_block_size avg_row_length max_rows "
    b"min_rows checksum delay_key_write page_checksum transactional stats_persistent page_compressed".split()
)
_AFTER = {
    b"engine": frozenset((b"innodb", b"myisam", b"aria")),
    b"row_format": frozenset((b"dynamic", b"compact", b"compressed", b"redundant", b"fixed", b"page")),
}
_FREE = (b"charset", b"collate")  # after these comes a name of the server's own

_OTHERS = (
    (re.compile(rb"\bTRIGGER\b", re.I), "a trigger"),
    (re.compile(rb"\b(?:FUNCTION|PROCEDURE|PACKAGE)\b", re.I), "a stored function or procedure"),
    (re.compile(rb"\bEVENT\b", re.I), "a timed event"),
    (re.compile(rb"\bVIEW\b", re.I), "a view"),
)

APPS, DEFAULTS = "tabInstalled Application", "tabDefaultValue"
NEEDED = ("tabDocType", "tabSingles", "__Auth", DEFAULTS, APPS)
"""Without these tables it is not the database of a site."""

_ESCAPED = {b"0": b"\0", b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"Z": b"\x1a"}


@dataclass(slots=True)
class Site:
    """What the database says about itself."""

    versions: dict[str, str | None] = field(default_factory=dict)
    """Its apps, each with its version, None when it does not say one."""
    unpacked: int = 0
    tables: int = 0
    encrypted: bool = False  # whether it has saved passwords that need the encryption key


def clean(source: Path, target: Path, *, most_bytes: int, most_line: int) -> Site:
    """Write the database file `source` to `target` with nothing in it but the tables and rows of a site, compressed as
    it was. Raises ImportProblem for anything else, and then `target` is worth nothing. `most_bytes`: unpacked;
    `most_line`: of one line, which is what is held in memory."""
    reader = _Reader(most_bytes, most_line)
    try:
        with gzip.open(source, "rb") as given, gzip.open(target, "wb", compresslevel=1) as into:
            reader.read(cast(IO[bytes], given), cast(IO[bytes], into))
    except (OSError, EOFError, zlib.error) as error:
        if isinstance(error, OSError) and error.errno is not None:  # the disk, not the file
            raise
        raise ImportProblem(
            "The database file is damaged or not complete. Copy it from the old server again, or make a new backup there."
        ) from error
    return reader.site


class _Reader:
    def __init__(self, most_bytes: int, most_line: int) -> None:
        self.most_bytes, self.most_line = most_bytes, most_line
        self.site = Site()
        self.columns: dict[str, list[str]] = {}
        self.sequences: set[bytes] = set()
        self.number, self.complete = 0, False

    def _lines(self, given: IO[bytes]) -> Iterator[bytes]:
        while line := given.readline(self.most_line + 1):
            self.number += 1
            self.site.unpacked += len(line)
            if self.site.unpacked > self.most_bytes:
                raise ImportProblem(
                    f"The database is larger than the {self.most_bytes / 2**30:g} GB this panel accepts unpacked. An "
                    "administrator can raise FRAPPE_IMPORT_DATABASE_MAX_GB."
                )
            if len(line) > self.most_line:
                raise ImportProblem(
                    f"Line {self.number} of the database file is longer than the {self.most_line // 2**20} MB this panel "
                    "accepts. An administrator can raise FRAPPE_IMPORT_LINE_MAX_MB."
                )
            yield line

    def read(self, given: IO[bytes], into: IO[bytes]) -> None:
        into.write(b"\n".join(_HEADER) + b"\n")
        lines = self._lines(given)
        for line in lines:
            if line == b"\n":
                continue
            if line.startswith(b"--"):
                self._comment(line)
            elif found := _INSERT.match(line):
                self._rows(found, line, lines, into)
            elif found := _CREATE.fullmatch(line):
                self._table(_unquoted(found[1]), line, lines, into)
            elif found := _SEQUENCE.fullmatch(line):
                self.sequences.add(found[1])
                into.write(line)
            elif (found := _SETVAL.fullmatch(line)) and found[1] in self.sequences:
                into.write(line)
            elif found := _NAMES.fullmatch(line):
                if found[1] not in (b"utf8", b"utf8mb3", b"utf8mb4"):
                    raise ImportProblem("The database file is not written in UTF-8, as bench backup writes it.")
            elif not _LEFT_OUT.fullmatch(line):
                self._refuse(line)
        into.write(b"COMMIT;\n")
        if not self.complete:
            raise ImportProblem(
                "The database file ends before its end: the backup was not finished. Make a new one on the old server."
            )
        if missing := [table for table in NEEDED if table not in self.columns]:
            raise ImportProblem(
                f"This is not the database of an ERPNext or Frappe site: it has no table {missing[0]}. Choose the file "
                "that ends in -database.sql.gz."
            )
        if not self.site.versions:
            raise ImportProblem("The database does not say which apps are installed, so it cannot be checked.")

    def _comment(self, line: bytes) -> None:
        if b"Partial Backup" in line:
            raise ImportProblem(
                "This is a partial backup: some tables were left out. Make a full one with bench backup --with-files."
            )
        if b"PostgreSQL database dump" in line:
            raise ImportProblem("This database was made with PostgreSQL. Only MariaDB databases can be imported.")
        self.complete = self.complete or line.startswith(b"-- Dump completed")

    def _rows(self, insert: re.Match[bytes], line: bytes, lines: Iterator[bytes], into: IO[bytes]) -> None:
        table = _unquoted(insert[1])
        columns = self.columns.get(table)
        if columns is None:
            self._refuse(line)
            return
        if insert[2]:
            columns = [_unquoted(one) for one in re.findall(_NAME, insert[2])]
        into.write(insert[0])
        rest = line[insert.end() :] or next(lines, b"")
        while True:
            found = _ROWS.fullmatch(rest)
            if found is None:
                raise ImportProblem(
                    f"Line {self.number} of the database file is not a list of plain values, as bench backup writes it "
                    f"(table {_shown(table)}). Nothing was imported."
                )
            if table in (DEFAULTS, APPS, "__Auth"):
                self._look(table, columns, rest)
            into.write(rest.replace(b"/*", b"/\\*"))
            if found[1] == b";":
                return
            rest = next(lines, b"")

    def _table(self, name: str, line: bytes, lines: Iterator[bytes], into: IO[bytes]) -> None:
        if name in self.columns:
            self._refuse(line)
        parts, size = [line], len(line)
        while not line.endswith(b";\n"):
            line = next(lines, b"")
            size += len(line)
            if not line or size > self.most_line:
                raise ImportProblem(f"The table {_shown(name)} in the database file has no end.")
            parts.append(line)
        text = b"".join(parts)
        columns: list[str] = []
        before = b""
        at, depth = text.index(b"("), 0
        while at < len(text):
            token = _TOKEN.match(text, at)
            if token is None:
                self._refuse_table(name, text[at : at + 20])
                return
            kind, value, at = token.lastgroup, token[0], token.end()
            if kind == "space":
                continue
            low = value.lower()
            if kind == "word":
                allowed = _AFTER.get(before)
                if allowed is not None:
                    fine = low in allowed
                else:
                    fine = before in _FREE or low in _WORDS or before == b"character set"
                if not fine:
                    self._refuse_table(name, value)
            if kind == "end" and at != len(text) - 1:
                self._refuse_table(name, value)
            if kind == "name" and depth == 1 and before in (b"(", b","):
                columns.append(_unquoted(value[1:-1]))
            depth += {b"(": 1, b")": -1}.get(value, 0)
            if value == b"=":
                continue  # ENGINE=InnoDB: what comes next belongs to the word before
            before = b"character set" if before == b"character" and low == b"set" else low
        self.columns[name] = columns
        self.site.tables += 1
        into.write(text.replace(b"/*", b"/\\*"))

    def _look(self, table: str, columns: list[str], rows: bytes) -> None:
        for row in re.finditer(_ROW, rows):
            values = dict(zip(columns, (_value(one) for one in re.findall(_VALUE, row[0])), strict=False))
            if table == "__Auth":
                self.site.encrypted = self.site.encrypted or values.get("encrypted") == "1"
            elif table == APPS:
                if name := values.get("app_name"):
                    self.site.versions[name] = values.get("app_version") or None
            elif values.get("parent") == "__global" and values.get("defkey") == "installed_apps":
                try:
                    names = json.loads(values.get("defvalue") or "")
                except ValueError:
                    names = None
                if not isinstance(names, list) or not all(isinstance(one, str) for one in names):
                    raise ImportProblem("The list of installed apps in the database cannot be read.")
                for one in names:
                    self.site.versions.setdefault(one, None)

    def _refuse(self, line: bytes) -> None:
        for pattern, what in _OTHERS:
            if pattern.search(line):
                raise ImportProblem(
                    f"The database has {what} (line {self.number} of the file). The panel imports tables only, because "
                    "such a thing runs with rights of its own. Remove it on the old server, then make a new backup."
                )
        raise ImportProblem(
            f"Line {self.number} of the database file is nothing that bench backup writes, so it is refused: "
            f"{_shown(line[:60].decode(errors='replace'))}. Use the file as bench backup made it."
        )

    def _refuse_table(self, name: str, what: bytes) -> None:
        raise ImportProblem(
            f"The table {_shown(name)} in the database file has something the panel does not import: "
            f"{_shown(what.decode(errors='replace'))}. Remove it on the old server, then make a new backup."
        )


def _shown(text: str) -> str:
    """Text of the file for a message: short, and only what can be printed."""
    return "".join(one if one.isprintable() else " " for one in text).strip()[:60]


def _unquoted(name: bytes) -> str:
    return name.replace(b"``", b"`").decode(errors="replace")


def _value(written: bytes) -> str | None:
    if written == b"NULL":
        return None
    written = written.removeprefix(b"_binary ")
    if not written.startswith(b"'"):
        return written.decode()
    text = re.sub(
        rb"\\(.)|''", lambda found: b"'" if found[1] is None else _ESCAPED.get(found[1], found[1]), written[1:-1]
    )
    return text.decode(errors="replace")
