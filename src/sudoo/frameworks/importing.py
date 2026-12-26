"""Data that was made elsewhere and is brought into an instance as the files its application's own backup writes
(Framework.import_part, Framework.incoming; run by instances/site_import.py).

The files come from outside: nothing in them is trusted. The framework reads them on the panel's side, refuses what it
does not know, and writes files of its own from what is left. Only those reach the instance.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from .copies import SafeCopy

IMPORTED = "@import"
"""Stands where the name of a production instance stands for a copy (copies.COPY_OF, Framework.copying_key), for data
that was imported. No instance can have this name."""


class ImportProblem(ValueError):
    """The files cannot be imported; the message says why, for the person importing."""


@dataclass(frozen=True, slots=True)
class Missing:
    """Something a backup is without, though it can be imported. People are told before the import begins."""

    code: str  # the web app has its own words for it
    text: str


@dataclass(frozen=True, slots=True)
class Incoming:
    """Files that were checked and written anew, in the folder the framework was given."""

    copy: SafeCopy  # how they get into the instance; for production, one that leaves everything on
    unpacked: int  # the bytes they take once they are in the instance, about
    masked: tuple[str, ...] = ()  # secrets among them: never in a log
    notes: tuple[str, ...] = ()  # for people
    warnings: tuple[str, ...] = field(default=())


Versions = Mapping[str, str | None]
"""The apps of an instance with the version their code has; None when it does not say one."""
