"""Storage plugin "sqlite": one SQLite file, <ODOO_ROOT>/manager/sudoo.db (mode 600).

SQLite is part of Python, needs no server and no memory of its own, and gives transactions: two requests changing
the same account cannot overwrite each other's change. Write-ahead logging lets readers continue while a write
happens. Each thread gets its own connection.

Several processes may open the file at the same moment, the first time too (PANEL_WORKERS > 1, the command line).
Creating the file, switching it to write-ahead logging and creating or extending the tables is done by one process
at a time, under an flock of <manager dir>/locks/sqlite-open.lock: otherwise two processes starting on a new folder
both add the same column ("duplicate column name"), or one is refused at once while the other switches the journal
("database is locked"; SQLite does not wait for that lock).
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import sqlite3
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from sudoo.config import Settings
from sudoo.core import request_memo

from .base import Document

_SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    collection TEXT NOT NULL,
    key        TEXT NOT NULL,
    data       TEXT NOT NULL,
    PRIMARY KEY (collection, key)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS audit (
    id       INTEGER PRIMARY KEY,
    ts       INTEGER NOT NULL,
    user     TEXT NOT NULL,
    ip       TEXT,
    event    TEXT NOT NULL,
    instance TEXT,
    ok       INTEGER NOT NULL,
    detail   TEXT
);
CREATE INDEX IF NOT EXISTS audit_user ON audit (user, id);
CREATE INDEX IF NOT EXISTS audit_instance ON audit (instance, id);
CREATE INDEX IF NOT EXISTS audit_ts ON audit (ts);
"""
_AUDIT_SCOPE = (
    ("project", "TEXT"),  # added in 3.2: the project and branch an entry is about
    ("branch", "TEXT"),
    ("target", "TEXT"),  # added later: the account an entry is about (core/audit.py)
)
_AUDIT_SORT = {"ts": "ts", "user": "user", "event": "event", "instance": "instance", "ip": "ip", "ok": "ok"}
_AUDIT_KEEP = 200_000  # entries; older ones are removed now and then


class StaleRead(Exception):
    """A change checked against documents that have since changed (commit_line expect)."""


class SqliteStorage:
    def __init__(self, settings: Settings) -> None:
        settings.manager_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path: Path = settings.manager_dir / "sudoo.db"
        self._local = threading.local()
        with _opening(settings.manager_dir):  # one process at a time: see the module's description
            if not self.path.exists():
                os.close(os.open(self.path, os.O_WRONLY | os.O_CREAT, 0o600))
            with self._connection(write=True) as db:  # one transaction: all of it, or nothing
                for statement in _SCHEMA.split(";"):
                    if statement.strip():
                        db.execute(statement)
                known = {row[1] for row in db.execute("PRAGMA table_info(audit)")}
                for column, kind in _AUDIT_SCOPE:
                    if column not in known:
                        db.execute(f"ALTER TABLE audit ADD COLUMN {column} {kind}")
                db.execute("CREATE INDEX IF NOT EXISTS audit_project ON audit (project, id)")

    def _db(self) -> sqlite3.Connection:
        db: sqlite3.Connection | None = getattr(self._local, "db", None)
        if db is None:
            db = sqlite3.connect(self.path, timeout=10, isolation_level=None, check_same_thread=True)
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=NORMAL")
            db.execute("PRAGMA busy_timeout=10000")
            self._local.db = db
        return db

    @contextmanager
    def _connection(self, write: bool = False) -> Iterator[sqlite3.Connection]:
        db = self._db()
        if not write:
            yield db
            return
        db.execute("BEGIN IMMEDIATE")
        try:
            yield db
        except BaseException:
            db.execute("ROLLBACK")
            raise
        db.execute("COMMIT")

    # ------------------------------------------------------------ documents

    # Within a request that only reads, each document is read from the file once (core/request_memo.py): the access
    # checks of a list ask for the same project or team documents once per row. The text is kept, so every caller
    # still gets its own copy to change; a write of the same thread forgets what was kept of its collection.

    def _row(self, collection: str, key: str) -> str | None:
        row = (
            self._db()
            .execute("SELECT data FROM documents WHERE collection = ? AND key = ?", (collection, key))
            .fetchone()
        )
        return str(row[0]) if row else None

    def get(self, collection: str, key: str) -> Document | None:
        text = request_memo.remember(("storage", collection, key), lambda: self._row(collection, key))
        return json.loads(text) if text is not None else None

    def all(self, collection: str) -> dict[str, Document]:
        rows = request_memo.remember(
            ("storage", collection),
            lambda: (
                self._db().execute("SELECT key, data FROM documents WHERE collection = ?", (collection,)).fetchall()
            ),
        )
        return {key: json.loads(data) for key, data in rows}

    @staticmethod
    def _changed(collection: str) -> None:
        request_memo.forget(lambda key: isinstance(key, tuple) and key[:2] == ("storage", collection))

    def put(self, collection: str, key: str, document: Document) -> None:
        self._changed(collection)
        with self._connection(write=True) as db:
            self._pending_check(db, collection, key)
            db.execute(
                "INSERT OR REPLACE INTO documents (collection, key, data) VALUES (?, ?, ?)",
                (collection, key, json.dumps(document)),
            )
            self._pending_line(db, collection, key)

    def delete(self, collection: str, key: str) -> bool:
        self._changed(collection)
        with self._connection(write=True) as db:
            self._pending_check(db, collection, key)
            existed = (
                db.execute("DELETE FROM documents WHERE collection = ? AND key = ?", (collection, key)).rowcount > 0
            )
            if existed:
                self._pending_line(db, collection, key)
            return existed

    def change(self, collection: str, key: str, fn: Callable[[Document | None], Document | None]) -> Document | None:
        self._changed(collection)
        with self._connection(write=True) as db:
            self._pending_check(db, collection, key)
            row = db.execute(
                "SELECT data FROM documents WHERE collection = ? AND key = ?", (collection, key)
            ).fetchone()
            result = fn(json.loads(row[0]) if row else None)
            if result is None:
                db.execute("DELETE FROM documents WHERE collection = ? AND key = ?", (collection, key))
            else:
                db.execute(
                    "INSERT OR REPLACE INTO documents (collection, key, data) VALUES (?, ?, ?)",
                    (collection, key, json.dumps(result)),
                )
            self._pending_line(db, collection, key)
            return result

    def bounded_change(
        self, collection: str, key: str, fn: Callable[[Document | None], Document | None], wait_seconds: float
    ) -> Document | None:
        """change(), waiting at most `wait_seconds` for the write lock (the default wait is 10 seconds): for callers
        that refuse rather than queue behind a busy database (core/slots.py)."""
        db = self._db()
        db.execute(f"PRAGMA busy_timeout={max(1, int(wait_seconds * 1000))}")
        try:
            return self.change(collection, key, fn)
        finally:
            db.execute("PRAGMA busy_timeout=10000")

    # ------------------------------------------------------------ audit log

    @staticmethod
    def _insert_audit(db: sqlite3.Connection, entry: Document) -> None:
        cursor = db.execute(
            "INSERT INTO audit (ts, user, ip, event, instance, ok, detail, project, branch, target)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                entry["ts"],
                entry["user"],
                entry.get("ip"),
                entry["event"],
                entry.get("instance"),
                int(entry.get("ok", True)),
                entry.get("detail"),
                entry.get("project"),
                entry.get("branch"),
                entry.get("target"),
            ),
        )
        if cursor.lastrowid and cursor.lastrowid % 1000 == 0:
            db.execute("DELETE FROM audit WHERE id <= ?", (cursor.lastrowid - _AUDIT_KEEP,))

    def log(self, entry: Document) -> None:
        with self._connection(write=True) as db:
            self._insert_audit(db, entry)

    @contextmanager
    def commit_line(
        self,
        collection: str,
        key: str | None,
        entry: Document,
        expect: tuple[tuple[str, ...], str] | None = None,
    ) -> Iterator[dict[str, bool]]:
        """Inside the block, the first put, delete or change of `collection` (of `key`, when given) by this thread
        stores `entry` in the SAME transaction as the document: both are kept or neither (a failure to write the line
        undoes the change). `written` tells whether a write happened. Outside a write nothing is stored.
        `expect` is (collections, stamp) from stamp(): when given, the first matching write first re-reads those
        collections INSIDE its write transaction and raises StaleRead, writing nothing, when they are no longer the
        ones the caller decided on (compare-and-set on what a dry run read)."""
        state = {"written": False}
        self._local.pending = (collection, key, entry, state, expect)
        try:
            yield state
        finally:
            self._local.pending = None

    VOLATILE = {"api_tokens": ("last_used",), "users": ("last_login",)}
    """Fields a digest leaves out: written by use, not by a decision (a token's last-use time, an account's last
    sign-in time), so a busy token or a sign-in does not make every bound change fail. No permission is read from them."""

    @classmethod
    def _digest(cls, db: sqlite3.Connection, collections: tuple[str, ...]) -> str:
        marks = ",".join("?" for _ in collections)
        rows = db.execute(
            f"SELECT collection, key, data FROM documents WHERE collection IN ({marks}) ORDER BY collection, key",
            collections,
        ).fetchall()
        kept = []
        for collection, key, data in rows:
            if collection in cls.VOLATILE:
                try:
                    document = json.loads(data)
                    for field in cls.VOLATILE[collection]:
                        document.pop(field, None)
                    data = json.dumps(document, sort_keys=True)
                except (ValueError, AttributeError):
                    pass  # not a document we can read: it counts as it is
            kept.append((collection, key, data))
        return hashlib.sha256(json.dumps(kept).encode()).hexdigest()

    def stamp(self, collections: tuple[str, ...]) -> str:
        """A digest of every document of `collections` as stored now (for commit_line's expect)."""
        return self._digest(self._db(), collections)

    def _pending_check(self, db: sqlite3.Connection, collection: str, key: str) -> None:
        pending = getattr(self._local, "pending", None)
        if pending is None or pending[0] != collection or pending[1] not in (None, key) or pending[4] is None:
            return
        collections, digest = pending[4]
        if self._digest(db, collections) != digest:
            self._local.pending = None
            raise StaleRead("What this change was checked against has changed. Nothing was written: try again.")

    def _pending_line(self, db: sqlite3.Connection, collection: str, key: str) -> None:
        pending = getattr(self._local, "pending", None)
        if pending is None or pending[0] != collection or pending[1] not in (None, key):
            return
        self._local.pending = None  # one line per block, written with the first matching write
        self._insert_audit(db, pending[2])
        pending[3]["written"] = True

    def rewrite_audit_details(self, event: str, fn: Callable[[str], str]) -> int:
        """Replace the detail of every entry of `event` by fn(detail) (a schema change, migrate.py); returns how
        many entries changed."""
        changed = 0
        self._db().execute("PRAGMA secure_delete = ON")  # the old text is overwritten in the file, not just freed
        with self._connection(write=True) as db:
            rows = db.execute("SELECT id, detail FROM audit WHERE event = ? AND detail IS NOT NULL", (event,))
            for entry_id, detail in rows.fetchall():
                new = fn(detail)
                if new != detail:
                    db.execute("UPDATE audit SET detail = ? WHERE id = ?", (new, entry_id))
                    changed += 1
        return changed

    def logs(
        self, limit: int = 200, offset: int = 0, user: str | None = None, instance: str | None = None
    ) -> list[Document]:
        where, values = [], []
        if user is not None:
            where.append("user = ?")
            values.append(user)
        if instance is not None:
            where.append("instance = ?")
            values.append(instance)
        rows = self._db().execute(
            "SELECT ts, user, ip, event, instance, ok, detail, project, branch, target FROM audit"
            + (f" WHERE {' AND '.join(where)}" if where else "")
            + " ORDER BY id DESC LIMIT ? OFFSET ?",
            (*values, limit, offset),
        )
        return [_entry(row) for row in rows]

    def search_logs(
        self, filters: dict[str, Any], sort: str = "ts", descending: bool = True, limit: int = 200, offset: int = 0
    ) -> tuple[list[Document], int]:
        """Audit-log entries matching `filters` (core/audit.search describes them), sorted, one page of them, and
        how many match in all."""
        where, values = _audit_where(filters)
        clause = f" WHERE {' AND '.join(where)}" if where else ""
        column = _AUDIT_SORT.get(sort, "ts")
        order = f" ORDER BY {column} {'DESC' if descending else 'ASC'}, id {'DESC' if descending else 'ASC'}"
        db = self._db()
        total = int(db.execute("SELECT COUNT(*) FROM audit" + clause, values).fetchone()[0])
        rows = db.execute(
            "SELECT ts, user, ip, event, instance, ok, detail, project, branch, target FROM audit" + clause + order
            + " LIMIT ? OFFSET ?",
            (*values, limit, offset),
        )  # fmt: skip
        return [_entry(row) for row in rows], total

    def audit_facets(self) -> dict[str, list[str]]:
        """The users and events found in the audit log, for filters."""
        db = self._db()
        return {
            "users": [r[0] for r in db.execute("SELECT DISTINCT user FROM audit ORDER BY user LIMIT 2000")],
            "events": [r[0] for r in db.execute("SELECT DISTINCT event FROM audit ORDER BY event LIMIT 2000")],
        }


_OPENING = threading.Lock()


@contextmanager
def _opening(folder: Path) -> Iterator[None]:
    """An flock for every process of the host while the database is created, switched to write-ahead logging and
    its tables made or extended. A thread lock first: an flock belongs to the open file, not to the thread."""
    locks = folder / "locks"
    locks.mkdir(mode=0o700, parents=True, exist_ok=True)
    with _OPENING:
        fd = os.open(locks / "sqlite-open.lock", os.O_CREAT | os.O_RDWR | os.O_CLOEXEC, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)  # releases the flock


def _entry(row: tuple[Any, ...]) -> Document:
    ts, who, ip, event, inst, ok, detail, *scope = row
    entry: Document = {"ts": ts, "user": who, "ip": ip, "event": event, "ok": bool(ok)}
    if inst:
        entry["instance"] = inst
    if detail:
        entry["detail"] = detail
    if scope and scope[0]:
        entry["project"] = scope[0]
    if len(scope) > 1 and scope[1]:
        entry["branch"] = scope[1]
    if len(scope) > 2 and scope[2]:
        entry["target"] = scope[2]
    return entry


def _in(column: str, names: list[str]) -> tuple[str, list[Any]]:
    if not names:
        return "0", []
    return f"{column} IN ({', '.join('?' for _ in names)})", list(names)


def _audit_where(filters: dict[str, Any]) -> tuple[list[str], list[Any]]:
    where: list[str] = []
    values: list[Any] = []
    for key in ("user", "instance", "event", "ip", "target"):
        if filters.get(key):
            where.append(f"{key} = ?")
            values.append(filters[key])
    if filters.get("ok") is not None:
        where.append("ok = ?")
        values.append(int(bool(filters["ok"])))
    if filters.get("since") is not None:
        where.append("ts >= ?")
        values.append(int(filters["since"]))
    if filters.get("until") is not None:
        where.append("ts < ?")
        values.append(int(filters["until"]))
    for column in ("project", "branch"):
        if filters.get(column):  # recorded with the entry, or (older entries) one of its instances now
            known, known_values = _in("instance", list(filters.get(f"{column}_instances") or []))
            where.append(f"({column} = ? OR ({column} IS NULL AND {known}))")
            values += [filters[column], *known_values]
    if filters.get("text"):
        pattern = "%" + str(filters["text"]).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append(
            "(user LIKE ? ESCAPE '\\' OR event LIKE ? ESCAPE '\\' OR instance LIKE ? ESCAPE '\\'"
            " OR ip LIKE ? ESCAPE '\\' OR detail LIKE ? ESCAPE '\\' OR target LIKE ? ESCAPE '\\')"
        )
        values += [pattern] * 6
    return where, values
