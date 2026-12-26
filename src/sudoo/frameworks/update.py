"""What a change to the code needs before an instance can run it, whatever the framework (Framework.needs).

A migration that is needed and not run leaves an instance with the wrong tables. So the answer has three values: `no` is
given only where the reason is known, and anything else is `unsure`, which callers treat as `yes`.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import Enum

Read = Callable[[str], str | None]
"""The text of a file as it is after the change, by its path in the repository; None when there is no such file. Raises
NotRead for one that is there and not read (repos/change_kind.py read_file): a link, or larger than CODE_CHECK_MAX_FILE_KB."""


class Answer(Enum):
    NO = "no"
    UNSURE = "unsure"
    YES = "yes"

    @property
    def migrate(self) -> bool:
        """Whether to migrate: when unsure, yes."""
        return self is not Answer.NO


@dataclass(frozen=True, slots=True)
class Reason:
    path: str
    migration: Answer
    why: str


@dataclass(frozen=True, slots=True)
class Needs:
    migration: Answer = Answer.NO
    assets: bool = False  # files served to browsers get new names
    packages: bool = False  # Python or Node.js packages are installed again
    restart: bool = False  # the running code changes; False only for documents, tests and the like
    reasons: tuple[Reason, ...] = ()  # why a migration is needed or may be
    unresolved: tuple[str, ...] = ()  # files with merge conflict marks left in them: do not build this commit

    def __or__(self, other: Needs) -> Needs:
        """What two changes need together (several commits, several apps)."""
        order = list(Answer)
        return Needs(
            max(self.migration, other.migration, key=order.index),
            self.assets or other.assets,
            self.packages or other.packages,
            self.restart or other.restart,
            self.reasons + other.reasons,
            self.unresolved + other.unresolved,
        )


@dataclass(frozen=True, slots=True)
class NewCode:
    """Newer code of an instance, in an image that is built already (Framework.new_code)."""

    image: str
    needs: Needs
    target: str  # which code it is; the same text for the same code
    summary: str  # for people: what changed
    values: Mapping[str, str] = field(default_factory=dict)  # the other keys of its .env that change with it


@dataclass(frozen=True, slots=True)
class Step:
    """A command in a running service. `stdin`: what it reads, never written to the log; `secret`: a file in the
    instance's config folder whose text it reads first, as a line."""

    command: tuple[str, ...]
    stdin: str = ""
    secret: str = ""


@dataclass(frozen=True, slots=True)
class Installation:
    """How the data of a new instance is made (Framework.installation). Each step runs once in a new container of its
    service, before the instance is started; no command: the service's own."""

    start: tuple[str, ...]  # the services the steps need; they are ready before the first one
    steps: tuple[tuple[str, Step], ...]
    login: str  # who signs in with the password the panel made
