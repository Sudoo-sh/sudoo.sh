"""What the project lists add to each project for the person reading them: their own pins, the project's tags and the
people who have access to it.

Pins are each person's own: a list of project ids on their account (field "pinned_projects"), at most
PROJECT_PINS_MAX, the newest last. A deleted project's id is dropped the next time the list is read or changed. Off
(PROJECT_PINS): the lists ignore pins and nobody can pin; the pins stay on the accounts.

Tags are the project's own (field "tags" of the project): at most PROJECT_TAGS_MAX, each 1 to 24 letters, digits,
spaces, "-" or "_", unique in any case. Only administrators set them; everyone who sees the project sees them and can
filter by them. PROJECT_TAGS_MAX 0: none are shown or set; those given stay stored.

People: the accounts that see the project (projects/access.py), not counting panel administrators (they see every
project) and disabled accounts; the first PROJECT_CARD_PEOPLE of them by name, and how many there are. 0: none.

No new storage: pins live on the account and tags on the project, both documents that already exist, so nothing has
to be migrated (an account or project without the field has no pins or tags).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from typing import Any

from sudoo import account_pictures, accounts, roles
from sudoo.config import settings
from sudoo.storage import storage

from . import access

PINS_FIELD = "pinned_projects"
TAGS_FIELD = "tags"
TAG_MAX_LENGTH = 24
TAG_RE = re.compile(r"^[\w][\w \-]{0,23}$", re.UNICODE)


class ListingError(Exception):
    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


# ---------------------------------------------------------------- pins


def pins_of(account: Mapping[str, Any] | None) -> list[str]:
    raw = (account or {}).get(PINS_FIELD)
    return [str(item) for item in raw if isinstance(item, str)] if isinstance(raw, list) else []


def pinned(username: str | None) -> set[str]:
    """The ids pinned by `username` (none while PROJECT_PINS is off, or for no account)."""
    if not settings.project_pins or not username:
        return set()
    return set(pins_of(accounts.get(username)))


def set_pin(username: str, project_id: str, on: bool, known: Iterable[str]) -> list[str]:
    """Pin or unpin a project for `username` in one stored change; ids of projects that no longer exist (not in
    `known`) are dropped. Raises ListingError when pins are off (403) or the person has the most allowed (409)."""
    if not settings.project_pins:
        raise ListingError("Pinning projects is turned off on this panel.", 403)
    existing = set(known)
    limit = settings.project_pins_max

    def apply(user: dict[str, Any] | None) -> dict[str, Any]:
        if user is None:
            raise ListingError("No such account.", 404)
        now = [item for item in pins_of(user) if item in existing and item != project_id]
        if on:
            if len(now) >= limit:
                raise ListingError(f"You can pin at most {limit} projects. Unpin one first.", 409)
            now.append(project_id)
        return {**user, PINS_FIELD: now}

    stored = storage().change(accounts.USERS, username, apply) or {}
    return pins_of(stored)


# ---------------------------------------------------------------- tags


def tags_of(project: Mapping[str, Any]) -> list[str]:
    """The project's tags as shown (none while PROJECT_TAGS_MAX is 0)."""
    if settings.project_tags_max <= 0:
        return []
    raw = project.get(TAGS_FIELD)
    return [str(tag) for tag in raw if isinstance(tag, str)] if isinstance(raw, list) else []


def _key(tag: str) -> str:
    return tag.casefold()


def clean_tags(raw: Any) -> list[str]:
    """The tags to store, checked: a list of short names, duplicates (in any case) once. ListingError otherwise."""
    limit = settings.project_tags_max
    if limit <= 0:
        raise ListingError("Project tags are turned off on this panel.", 403)
    if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
        raise ListingError("Send the tags as a list of names.")
    found: list[str] = []
    seen: set[str] = set()
    for item in raw:
        tag = " ".join(unicodedata.normalize("NFKC", item).split())
        if not tag:
            continue
        if not TAG_RE.match(tag):
            raise ListingError(
                f"A tag is 1 to {TAG_MAX_LENGTH} letters, digits, spaces, - or _; {tag[:40]!r} is not one."
            )
        if _key(tag) not in seen:
            seen.add(_key(tag))
            found.append(tag)
    if len(found) > limit:
        raise ListingError(f"A project can have at most {limit} tags.")
    return found


def may_tag(user: Mapping[str, Any]) -> bool:
    """Only administrators (or a token of one) set tags; never a client or Sudoo.sh support."""
    return access.full_access(user) and not access.is_client(user)


# ---------------------------------------------------------------- people


def staff_accounts() -> list[tuple[str, dict[str, Any]]]:
    """The accounts that may be shown on cards: not administrators (they see everything), not disabled."""
    found = []
    for name, account in accounts.all_users().items():
        role = roles.normalize(str(account.get("role")))
        if role in roles.ADMINISTRATORS or accounts.is_disabled(account):
            continue
        found.append((name, {**account, "role": role}))
    return sorted(found, key=lambda item: accounts.display_name(item[0], item[1]).casefold())


def people_of(project: Mapping[str, Any], candidates: list[tuple[str, dict[str, Any]]] | None = None) -> Any:
    """{"shown": [{"name", "display_name"}], "total"} of the people who see the project, or None while
    PROJECT_CARD_PEOPLE is 0. `candidates`: staff_accounts(), once for a whole list."""
    limit = settings.project_card_people
    if limit <= 0:
        return None
    found = []
    for name, account in candidates if candidates is not None else staff_accounts():
        if access.sees_project({"name": name, "role": account["role"]}, project):
            found.append(
                {
                    "name": name,
                    "display_name": accounts.display_name(name, account),
                    "picture_url": account_pictures.address(name),
                }
            )
    return {"shown": found[:limit], "total": len(found)}
