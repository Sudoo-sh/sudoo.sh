"""The production outgoing mail switch: a production instance's own mail servers (ir.mail_server) switched off and
back on from the panel, with the figures of its mail queue.

Staging and development instances never send real e-mail (panel.py switches their servers off for good). Production
sends through its own servers; this switch stops that for a while (a data migration, a test of an import) and starts
it again, nothing else:

    status      Allowed or Blocked, the active outgoing mail servers of every database, the e-mails waiting in the
                queue (and the oldest), those failed in the last 24 hours, and whether scheduled actions (Odoo's cron
                workers) are off, which stops the queue too. Read in read-only transactions.
    block       switches off the servers that are active now and remembers exactly which (per database). The only
                write is the "active" flag of those servers.
    allow       switches back on only the remembered servers that are still off; a server switched on by hand
                meanwhile, one that is gone, and one turned on while blocked are reported, never overwritten. Before
                that, and only when chosen, waiting e-mails older than PRODUCTION_MAIL_STALE_HOURS are cancelled
                (never deleted), so a late burst of stale reminders does not go out.
    send_queue  asks Odoo's mail queue job to run now (its next call set to now); refused while blocked or while
                scheduled actions are off.

The record of a block is the panel's (storage collection "production_mail"); a restore of the instance's database
clears it (instances/backups.recreate_database), as does deleting the instance. A block left on longer than
PRODUCTION_MAIL_BLOCK_ALERT_HOURS raises an alert (alerts/watch.py) and a note on the instance's page; it is never
lifted automatically. The checks of who may press (the right instances.mail_switch, projects.manage in production,
"Confirm it's you", the typed name and a reason) are the API's: web/v1/production_mail.py. Every press is audit-logged
with the figures of that moment.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Protocol

from sudoo.config import settings
from sudoo.core import audit
from sudoo.core.shared import SharedLock
from sudoo.core.shell import capture
from sudoo.instances import stages, store
from sudoo.storage import storage

COLLECTION = "production_mail"
FAILED_HOURS = 24  # the window of "failed in the last 24 hours"

_LOCK = SharedLock("production-mail")


class SwitchError(RuntimeError):
    """A press that cannot be done now; `status` is the HTTP status, the message is meant for people."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Snapshot:
    """One database's outgoing mail now."""

    active_ids: list[int]
    waiting: int
    failed_24h: int
    oldest_waiting: float | None  # when the oldest waiting e-mail was made (seconds since the epoch)
    stale_waiting: int  # waiting e-mails older than the stale hours


class Database(Protocol):
    """Where the figures are read and the flags written: Odoo's own database (Psql), a fake in the tests."""

    def snapshot(self, name: str, db: str, stale_hours: float) -> Snapshot | None: ...

    def set_active(self, name: str, db: str, ids: list[int], active: bool) -> list[int]: ...

    def discard_older(self, name: str, db: str, hours: float) -> int: ...

    def run_queue(self, name: str, db: str) -> bool: ...


# --------------------------------------------------------------------------- Odoo's database

READ_ONLY = "SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY"
TABLES_SQL = "SELECT to_regclass('ir_mail_server') IS NOT NULL, to_regclass('mail_mail') IS NOT NULL"
SERVERS_SQL = "SELECT coalesce(string_agg(id::text, ',' ORDER BY id), '') FROM ir_mail_server WHERE active"
_UTC_NOW = "(now() AT TIME ZONE 'utc')"  # Odoo keeps its dates in UTC, without a time zone


def _queue_sql(stale_hours: float) -> str:
    return (
        "SELECT count(*) FILTER (WHERE state = 'outgoing'), "
        f"count(*) FILTER (WHERE state = 'exception' AND write_date > {_UTC_NOW} - interval '{FAILED_HOURS} hours'), "
        "coalesce(extract(epoch FROM min(create_date) FILTER (WHERE state = 'outgoing'))::bigint::text, ''), "
        f"count(*) FILTER (WHERE state = 'outgoing' AND create_date < {_UTC_NOW} - interval '{float(stale_hours)} hours') "
        "FROM mail_mail"
    )


def _ids(text: str) -> list[int]:
    return [int(part) for part in text.replace("\n", ",").split(",") if part.strip().isdigit()]


class Psql:
    """psql in the instance's database container (either engine). Reads run in read-only transactions; the writes are
    single UPDATE statements on the rows named."""

    def _psql(self, name: str, db: str) -> list[str]:
        from sudoo import engines

        return engines.of(name).exec_cmd(name, "db", "psql", "-q", "-X", "-U", "odoo", "-d", db, "-tA")

    def _read(self, name: str, db: str, sql: str) -> str:
        return capture([*self._psql(name, db), "-c", READ_ONLY, "-c", sql], timeout=30).strip()

    def _write(self, name: str, db: str, sql: str) -> str:
        return capture([*self._psql(name, db), "-c", sql], timeout=60).strip()

    def snapshot(self, name: str, db: str, stale_hours: float) -> Snapshot | None:
        tables = self._read(name, db, TABLES_SQL)
        if not tables.startswith("t|"):
            return None  # not answering, or no Odoo database
        if tables != "t|t":
            return Snapshot(_ids(self._read(name, db, SERVERS_SQL)), 0, 0, None, 0)
        lines = self._read(name, db, f"{SERVERS_SQL}; {_queue_sql(stale_hours)}").split("\n")
        waiting, failed, oldest, stale = (lines[-1].split("|") + ["", "", "", ""])[:4]
        return Snapshot(
            _ids(lines[0]) if len(lines) > 1 else [],
            int(waiting or 0),
            int(failed or 0),
            float(oldest) if oldest.isdigit() else None,
            int(stale or 0),
        )

    def set_active(self, name: str, db: str, ids: list[int], active: bool) -> list[int]:
        if not ids:
            return []
        wanted = ",".join(str(int(i)) for i in ids)
        flag, now = ("true", "NOT active") if active else ("false", "active")
        sql = f"UPDATE ir_mail_server SET active = {flag} WHERE id IN ({wanted}) AND {now} RETURNING id"
        return _ids(self._write(name, db, sql))

    def discard_older(self, name: str, db: str, hours: float) -> int:
        sql = (
            "UPDATE mail_mail SET state = 'cancel' WHERE state = 'outgoing' "
            f"AND create_date < {_UTC_NOW} - interval '{float(hours)} hours' RETURNING id"
        )
        return len(_ids(self._write(name, db, sql)))

    def run_queue(self, name: str, db: str) -> bool:
        sql = (
            f"UPDATE ir_cron SET nextcall = {_UTC_NOW} WHERE active AND id = (SELECT res_id FROM ir_model_data "
            "WHERE module = 'mail' AND name = 'ir_cron_mail_scheduler_action' AND model = 'ir.cron') RETURNING id"
        )
        return bool(_ids(self._write(name, db, sql)))


DATABASE: Database = Psql()


# --------------------------------------------------------------------------- the record


def record(name: str) -> dict[str, Any] | None:
    """The block of the instance: when, by whom, why, and the servers it switched off ({database: [ids]})."""
    return storage().get(COLLECTION, name)


def blocks() -> dict[str, dict[str, Any]]:
    """Every block on the panel, by instance."""
    return storage().all(COLLECTION)


def forget(name: str) -> None:
    """The instance's database was replaced (a restore) or the instance deleted: the remembered ids mean nothing
    any more."""
    storage().delete(COLLECTION, name)


# --------------------------------------------------------------------------- reading


def available() -> bool:
    return bool(settings.production_mail_switch)


def is_production(name: str) -> bool:
    return stages.is_production(store.read_env(name))


def cron_off(name: str) -> bool:
    """Whether Odoo's scheduled actions are off for the instance (no cron workers): the mail queue stops too."""
    from sudoo.instances import resources

    return resources.cron_workers(resources.effective(name)) == 0


def _databases(name: str) -> list[str]:
    from sudoo.instances import odoo

    return odoo.databases(name)


def _snapshots(name: str) -> dict[str, Snapshot] | None:
    found: dict[str, Snapshot] = {}
    for db in _databases(name):
        snapshot = DATABASE.snapshot(name, db, settings.production_mail_stale_hours)
        if snapshot is None:
            return None
        found[db] = snapshot
    return found


def _figures(snapshots: dict[str, Snapshot] | None) -> dict[str, Any]:
    if snapshots is None:
        return dict.fromkeys(("active_servers", "waiting", "failed_24h", "oldest_waiting", "stale_waiting"))
    oldest = [s.oldest_waiting for s in snapshots.values() if s.oldest_waiting is not None]
    return {
        "active_servers": sum(len(s.active_ids) for s in snapshots.values()),
        "waiting": sum(s.waiting for s in snapshots.values()),
        "failed_24h": sum(s.failed_24h for s in snapshots.values()),
        "oldest_waiting": min(oldest) if oldest else None,
        "stale_waiting": sum(s.stale_waiting for s in snapshots.values()),
    }


def overdue(block: dict[str, Any] | None, now: float | None = None) -> bool:
    """Whether a block has lasted PRODUCTION_MAIL_BLOCK_ALERT_HOURS (0: never)."""
    hours = float(settings.production_mail_block_alert_hours)
    if block is None or hours <= 0:
        return False
    now = time.time() if now is None else now
    return now - float(block.get("at") or now) >= hours * 3600


def status(name: str, now: float | None = None) -> dict[str, Any]:
    """The status line of the instance's outgoing mail."""
    block = record(name)
    snapshots = _snapshots(name)
    return {
        "blocked": block is not None,
        "blocked_at": block.get("at") if block else None,
        "blocked_by": block.get("by") if block else None,
        "reason": block.get("reason") if block else None,
        "alert": overdue(block, now),
        "readable": snapshots is not None,
        **_figures(snapshots),
        "cron_off": cron_off(name),
        "stale_hours": settings.production_mail_stale_hours,
        "alert_hours": settings.production_mail_block_alert_hours,
    }


# --------------------------------------------------------------------------- pressing


def _production(name: str) -> None:
    if not is_production(name):
        raise SwitchError(409, "The outgoing mail switch is for production instances.")


def _readable(name: str) -> dict[str, Snapshot]:
    snapshots = _snapshots(name)
    if snapshots is None:
        raise SwitchError(409, "The instance's database does not answer. Start the instance, then try again.")
    return snapshots


def _servers_text(servers: dict[str, list[int]]) -> str:
    return " ".join(f"{db}:{','.join(map(str, ids))}" for db, ids in servers.items() if ids) or "none"


def _figures_text(figures: dict[str, Any]) -> str:
    return (
        f"{figures['active_servers']} active servers, {figures['waiting']} waiting, "
        f"{figures['failed_24h']} failed in 24 hours"
    )


def block(name: str, by: str, ip: str | None, reason: str) -> dict[str, Any]:
    """Switch off the instance's active outgoing mail servers and remember which. Returns what was switched off."""
    _production(name)
    with _LOCK:
        if record(name) is not None:
            raise SwitchError(409, "Outgoing mail is blocked already.")
        snapshots = _readable(name)
        if not any(s.active_ids for s in snapshots.values()):
            raise SwitchError(409, "The instance has no active outgoing mail server: there is nothing to block.")
        switched: dict[str, list[int]] = {}
        for db, snapshot in snapshots.items():
            if snapshot.active_ids:
                switched[db] = DATABASE.set_active(name, db, snapshot.active_ids, False)
        storage().put(COLLECTION, name, {"at": time.time(), "by": by, "reason": reason, "servers": switched})
    figures = _figures(snapshots)
    audit.record(by, ip, "production outgoing mail blocked", instance=name,
                 detail=f"{reason} | {_figures_text(figures)} | switched off {_servers_text(switched)}")  # fmt: skip
    return {"switched_off": {db: ids for db, ids in switched.items() if ids}, **figures}


def allow(name: str, by: str, ip: str | None, reason: str, discard_stale: bool = False) -> dict[str, Any]:
    """Switch back on the servers the block switched off that are still off; report what changed meanwhile.
    `discard_stale`: cancel waiting e-mails older than PRODUCTION_MAIL_STALE_HOURS first."""
    _production(name)
    with _LOCK:
        found = record(name)
        if found is None:
            raise SwitchError(409, "Outgoing mail is not blocked.")
        snapshots = _readable(name)
        remembered: dict[str, list[int]] = {
            db: [int(i) for i in ids] for db, ids in (found.get("servers") or {}).items()
        }
        discarded = 0
        if discard_stale:
            hours = float(settings.production_mail_stale_hours)
            for db in snapshots:
                discarded += DATABASE.discard_older(name, db, hours)
        switched: dict[str, list[int]] = {}
        mismatches: list[dict[str, Any]] = []
        for db, snapshot in snapshots.items():
            ids = remembered.get(db, [])
            changed = DATABASE.set_active(name, db, ids, True) if ids else []
            if changed:
                switched[db] = changed
            for server in ids:
                if server not in changed:
                    state = "already on" if server in snapshot.active_ids else "gone"
                    mismatches.append({"database": db, "server": server, "found": state})
            for server in snapshot.active_ids:
                if server not in ids:
                    mismatches.append({"database": db, "server": server, "found": "turned on while blocked"})
        forget(name)
    figures = _figures(snapshots)
    lines = [reason, _figures_text(figures), f"switched on {_servers_text(switched)}"]
    if discard_stale:
        lines.append(f"discarded {discarded} waiting e-mails older than {settings.production_mail_stale_hours:g} hours")
    if mismatches:
        lines.append(
            "not as remembered: " + ", ".join(f"{m['database']}:{m['server']} {m['found']}" for m in mismatches)
        )
    audit.record(by, ip, "production outgoing mail allowed", instance=name, detail=" | ".join(lines))
    return {"switched_on": switched, "mismatches": mismatches, "discarded": discarded, **figures}


def send_queue(name: str, by: str, ip: str | None, reason: str) -> dict[str, Any]:
    """Ask Odoo's mail queue job of every database to run now. Refused while blocked or with scheduled actions off."""
    _production(name)
    if record(name) is not None:
        raise SwitchError(409, "Outgoing mail is blocked: allow it before sending the queue.")
    if cron_off(name):
        raise SwitchError(409, "Scheduled actions are off for this instance (no cron workers): the queue cannot run.")
    snapshots = _readable(name)
    started = [db for db in snapshots if DATABASE.run_queue(name, db)]
    figures = _figures(snapshots)
    audit.record(by, ip, "production mail queue sent now", instance=name,
                 detail=f"{reason} | {_figures_text(figures)} | databases {', '.join(started) or 'none'}")  # fmt: skip
    return {"databases": started, **figures}
