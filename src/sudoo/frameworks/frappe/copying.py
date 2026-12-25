"""A safe copy of a production site: staging.py says what is switched off, this runs it (Framework.safe_copy).

The SQL runs in the database's own service, as its root user, whose password is a file there. It is checked in two
steps: `clean` before Frappe sees the data, `check` after the administrator got a new password, because that step does run
Frappe. A type of record the panel knows, but without a field it switches off, stops the copy: that version of the app
is not known, and nothing can be said about it.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import replace

from sudoo.config import Settings
from sudoo.core.jobs import JobError
from sudoo.frameworks.copies import Ask, SafeCopy
from sudoo.frameworks.data import Restore
from sudoo.frameworks.update import Step

from .backup import CONFIG, SET_KEYS, restore
from .layout import BENCH, ROOT_PASSWORD
from .manifest import SITE
from .staging import FIELDS_QUERY, CannotClean, Cleaning, Statement, Value, plan, site_config

KNOWN = frozenset({"frappe", "erpnext", "payments"})
"""The apps whose ways out staging.py lists."""

_SQL = (
    "sh", "-c",
    f'MYSQL_PWD="$(cat /run/secrets/{ROOT_PASSWORD})" exec mariadb --user=root --default-character-set=utf8mb4 '
    '--batch --skip-column-names "$@"',
    "-",
)  # fmt: skip
_SITES = "SELECT table_schema FROM information_schema.tables WHERE table_name = 'tabDocType'"
_DATABASE = re.compile(r"[A-Za-z0-9_]{1,64}")


def safe_copy(apps: Iterable[str], stage: str, stamp: str, secrets: Mapping[str, str], settings: Settings) -> SafeCopy:
    production = json.loads(secrets.get(CONFIG) or "{}")
    config = f"{BENCH}/sites/{SITE}/site_config.json"
    write = Step(
        (f"{BENCH}/env/bin/python", "-c", SET_KEYS, config), stdin=json.dumps(site_config(production, settings, stage))
    )
    steps = [step for step in plan(settings) if step.actions]

    def sql(ask: Ask, text: str, *database: str) -> list[list[str]]:
        return [line.split("\t") for line in ask("db", (*_SQL, *database), text).splitlines()]

    def cleaning(ask: Ask, older: bool = False) -> tuple[str, Cleaning]:
        found = [row[0] for row in sql(ask, _SITES)]
        if len(found) != 1 or not _DATABASE.fullmatch(found[0]):
            raise JobError("the data could not be made safe", hint="Its database was not found.")
        try:
            return found[0], Cleaning(((row[0], row[1]) for row in sql(ask, FIELDS_QUERY, found[0])), older)
        except (CannotClean, IndexError) as error:
            raise _unknown(error) from error

    def clean(ask: Ask, older: bool = False) -> list[str]:
        database, found = cleaning(ask, older)
        try:
            statements = [one for step in steps for one in found.statements(step)]
        except CannotClean as error:
            raise _unknown(error) from error
        sql(ask, "START TRANSACTION;\n" + "".join(f"{written(one)};\n" for one in statements) + "COMMIT;\n", database)
        _verify(ask, database, found)
        return [step.title for step in steps]

    def _verify(ask: Ask, database: str, found: Cleaning) -> None:
        for step in steps:
            counts = found.checks(step)
            if not counts:
                continue
            rows = sql(ask, "".join(f"{written(one)};\n" for one in counts), database)
            if rows != [["0"]] * len(counts):
                raise JobError("the data could not be made safe", hint=f"This is still on: {step.title}.")

    def check(ask: Ask) -> None:
        database, found = cleaning(ask)
        _verify(ask, database, found)
        _empty_queue(ask)

    def settle(ask: Ask) -> None:
        clean(ask, older=True)

    notes = []
    if settings.frappe_staging_kept:
        notes.append(f"Left as in production (FRAPPE_STAGING_KEEP): {', '.join(sorted(settings.frappe_staging_kept))}.")
    others = sorted(set(apps) - KNOWN)
    if others:
        notes.append(
            f"The panel does not know what these apps can send or call: {', '.join(others)}. Their saved passwords and keys "
            "are deleted; check their other settings before you use the copy."
        )
    key = secrets if "secrets" in settings.frappe_staging_kept else {}
    return SafeCopy((("web", write),), restore(stamp, key), clean, check, tuple(notes), settle=settle)


def _empty_queue(ask: Ask) -> None:
    """What the steps before put into the queue would run as soon as the workers start, and so would the jobs of the
    data that was there before."""
    for service in ("queue", "cache"):
        if ask(service, ("redis-cli", "flushall"), "").strip() != "OK":
            raise JobError("the data could not be made safe", hint="Its queue of background jobs is not empty.")


# ------------------------------------------------------------------ data in the place of what an instance has

_EMPTY = 'cd "$1" && rm -rf -- public/files private/files && mkdir -p public/files private/files'

RESET_KEYS = """\
import json, os, sys
path, saved = sys.argv[1], json.load(sys.stdin)
with open(path) as file:
    found = json.load(file)
new = {key: value for key, value in saved.items() if not key.startswith("db_")}
new.update({key: value for key, value in found.items() if key.startswith("db_")})
with open(path + ".new", "w") as file:
    json.dump(new, file, indent=1, sort_keys=True)
os.replace(path + ".new", path)
"""
"""The configuration as it was, but for the database's name and password, which are those the site has now."""


_SCHEDULER = """\
if gzip -cd "$1" | grep -aqF "('System Settings','enable_scheduler','1')"; then set -- enable; else set -- disable; fi
exec bench --site "$0" "$1-scheduler"
"""
"""`bench restore` leaves the timed jobs on or off as they were in the instance, whatever the data says, and a new
instance has them off. A text in the data cannot look like this row: its quotes are escaped."""


def with_its_scheduler(back: Restore) -> Restore:
    """`back` with the timed jobs on or off as they were where the data is from."""
    database, *others = back.steps
    step = Step(("sh", "-c", _SCHEDULER, SITE, back.files[0].path))
    return replace(back, steps=(database, step, *others))


def in_place(copy: SafeCopy) -> SafeCopy:
    """`copy` for an instance that has files already: `bench restore` replaces the database, but adds to the files."""
    empty = Step(("sh", "-c", _EMPTY, "-", f"{BENCH}/sites/{SITE}"))
    return replace(copy, configure=(("web", empty), *copy.configure))


def site_import(
    apps: Iterable[str], stage: str, stamp: str, secrets: Mapping[str, str], settings: Settings
) -> SafeCopy:
    """A site that goes on here as production, from another server: nothing in it is switched off, and it keeps the key
    its saved passwords are read with. Only the jobs that were waiting in the instance are forgotten."""
    config = f"{BENCH}/sites/{SITE}/site_config.json"
    kept = {key: value for key, value in json.loads(secrets[CONFIG]).items() if key != "encryption_key"}
    write = Step((f"{BENCH}/env/bin/python", "-c", SET_KEYS, config), stdin=json.dumps(kept))
    return SafeCopy(
        (("web", write),), with_its_scheduler(restore(stamp, secrets)), lambda ask: [], _empty_queue, cleans=False
    )


def put_back(stamp: str, secrets: Mapping[str, str]) -> SafeCopy:
    """The instance's own backup, with the whole configuration it had: an import changes more of it than the key."""
    back = with_its_scheduler(restore(stamp, secrets))
    if CONFIG in secrets:
        back = replace(back, steps=(*back.steps, *reset(secrets)))
    return in_place(SafeCopy((), back, lambda ask: [], _empty_queue, cleans=False))


def reset(secrets: Mapping[str, str]) -> tuple[Step, ...]:
    config = f"{BENCH}/sites/{SITE}/site_config.json"
    return (
        Step((f"{BENCH}/env/bin/python", "-c", RESET_KEYS, config), stdin=secrets[CONFIG]),
        Step(("bench", "--site", SITE, "clear-cache")),
    )


def _unknown(error: Exception) -> JobError:
    return JobError(
        "the data could not be made safe: the panel does not know this version of an app",
        hint=f"{error} Update the panel, or create a new, empty instance instead.",
    )


def written(statement: Statement) -> str:
    """The SQL with its values in it. They are the panel's own (staging.py), never something from the copy."""
    text, values = statement
    parts = text.split("%s")
    if len(parts) != len(values) + 1:
        raise ValueError(f"values are missing: {text}")
    return parts[0] + "".join(_literal(value) + part for value, part in zip(values, parts[1:], strict=True))


def _literal(value: Value) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, int):
        return str(value)
    return "'" + value.replace("\\", "\\\\").replace("'", "''") + "'"
