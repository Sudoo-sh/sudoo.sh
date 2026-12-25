"""A copy of a production instance that cannot act for it (Framework.safe_copy, run by instances/built_code.py).

The data of production holds its e-mail accounts, its keys and its people's addresses. So nothing of the application runs
with them as a service: only the services that hold the data do, on a network without a way out, and what reaches out is
switched off in the database itself. The instance has a mark in its .env (Framework.copying_key) from before the data
is there until everything was checked. With the mark it cannot be started, whoever asks and whatever happened to the
job that made it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .data import Restore
from .update import Step

COPY_OF = "COPY_OF"
"""The key of the .env of a copy with the name of the production instance it is a copy of. It stays when the copy is
finished, whatever stage it gets."""

Ask = Callable[[str, tuple[str, ...], str], str]
"""Runs a command in one of `Framework.data_services` with a text on its standard input and returns what it wrote.
Raises JobError when it fails; the command and its text never contain a secret."""


@dataclass(frozen=True, slots=True)
class SafeCopy:
    """In this order. The steps run in containers of their own, never in a service."""

    configure: tuple[tuple[str, Step], ...]  # before the data is there
    restore: Restore
    clean: Callable[[Ask], list[str]]  # in the database, before any code of the application sees it; what it did
    check: Callable[[Ask], None]  # after the administrator got a password; raises JobError when anything is still on
    notes: tuple[str, ...] = ()  # for people: what the panel does not know about
    settle: Callable[[Ask], None] | None = None
    """For data of an older version, which has to be migrated by the application first: switches off what `clean` would
    and the older data has. `clean` runs once the data is migrated, on the version it knows."""
    cleans: bool = True  # False: `clean` switches nothing off, as for data that goes on as production
