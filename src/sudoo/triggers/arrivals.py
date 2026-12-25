"""Which repositories' push messages are proven to arrive, and how often such a repository is still read.

Every push message that was accepted (Instant updates, push_messages.py; the GitHub App; the shared webhook) is noted
with the commit it announced. A repository with such a message is "working", and the checks for new commits then read
it only every POLL_WITH_PUSHES_MINUTES, as a safety net (0, the default: every POLL_MINUTES, as any other). Between two
readings the checks go on with the commits known, so an update that could not start is still tried every POLL_MINUTES.

When a reading finds a commit or a branch that no message announced, messages are missing: the repository is read every
POLL_MINUTES again, and the GitHub access page says so, until the next message arrives. A reading that failed or lists
no branch changes nothing. After a start of the panel every repository is read once, so nothing pushed meanwhile waits.
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from typing import Any

from sudoo.config import settings
from sudoo.repos import github, github_app, readings
from sudoo.storage import Document, storage

COLLECTION = "push_arrivals"
REPOSITORY, APP, SHARED = "repository", "app", "shared"  # how a message came
KEEP_COMMITS = 20  # announced commits remembered per branch
KEEP_BRANCHES = 500  # branches with remembered announcements per repository
_EARLY = 1.0  # seconds a round may begin before its time (rounding)

_read_at: dict[str, float] = {}  # repository -> the round it was last read in (readings.moment)


def get(rid: str) -> Document | None:
    return storage().get(COLLECTION, rid)


def everything() -> dict[str, Document]:
    return storage().all(COLLECTION)


def forget(rid: str) -> None:
    """Forget what is known about the messages of `rid`: they must be proven again."""
    storage().delete(COLLECTION, rid)


def note(rid: str, branch: str, commit: str, via: str) -> None:
    """A push message of `rid` was accepted: `branch` is at `commit` now ("" when it was deleted)."""

    def apply(doc: Document | None) -> Document:
        doc = dict(doc or {})
        now = time.time()
        announced = dict(doc.get("announced") or {})
        earlier = [c for c in (announced.pop(branch, None) or {}).get("commits") or [] if c != commit]
        announced[branch] = {"at": now, "commits": [*earlier, commit][-KEEP_COMMITS:]}  # the newest branch is last
        for old in list(announced)[:-KEEP_BRANCHES]:
            del announced[old]
        heads = dict(doc.get("heads") or {})
        if commit:
            heads[branch] = commit
        else:
            heads.pop(branch, None)
        doc.update(announced=announced, heads=heads, at=now, branch=branch, via=via, working=True, missed=None)
        return doc

    storage().change(COLLECTION, rid, apply)


def doubt(rid: str, via: str) -> None:
    """Messages that come `via` this way are refused now: `rid` is read every POLL_MINUTES until one is accepted."""

    def apply(doc: Document | None) -> Document | None:
        return {**doc, "working": False} if doc and doc.get("via") == via else doc

    storage().change(COLLECTION, rid, apply)


def working(rid: str, doc: Document | None) -> bool:
    """Whether the messages of `rid` arrive: the latest news is a message, and its way in still exists."""
    if not doc or not doc.get("working"):
        return False
    return doc.get("via") != APP or github_app.installation_for(rid.split("/")[0]) is not None


def check_minutes(rid: str, doc: Document | None) -> float:
    """How often `rid` is read now."""
    often, seldom = float(settings.poll_minutes), float(settings.poll_with_pushes_minutes)
    return seldom if seldom > often and working(rid, doc) else often


def _known(rid: str) -> dict[str, str] | None:
    """The branches of `rid` as known, when it need not be read in this round of the checks; else None."""
    moment = readings.moment()
    seldom = float(settings.poll_with_pushes_minutes) * 60
    last = _read_at.get(rid)
    if moment is None or last is None or last >= moment or seldom <= float(settings.poll_minutes) * 60:
        return None
    if moment - last >= seldom - _EARLY:
        return None
    doc = get(rid)
    if doc is None or not doc.get("complete") or not working(rid, doc):
        return None
    return dict(doc.get("heads") or {})


def read_next(rid: str) -> None:
    """The next check reads `rid`, whatever its messages said."""
    _read_at.pop(rid, None)


def resting(rid: str) -> bool:
    """Whether `rid` need not be read in this round of the checks."""
    return _known(rid) is not None


def heads(address: str, options: Sequence[str] = ()) -> readings.Heads:
    """github.heads for the checks for new commits: read, or as known while the repository's messages arrive. `options`:
    for git, where somebody typed the address (guarded_git)."""
    rid = github.repo_id(address)
    known = _known(rid) if rid else None
    if known is not None:
        return known, None, None
    found = github.heads(address, options) if options else github.heads(address)
    if rid and not found[2]:
        seen(rid, found[0])
    return found


def seen(rid: str, found: dict[str, str]) -> None:
    """`rid` was read and has the branches `found`: compare them with what the messages announced."""
    if not found:
        return
    moment = readings.moment()
    if moment is not None:
        if _read_at.get(rid) == moment:
            return  # compared in this round already
        _read_at[rid] = moment
    doc = get(rid)
    if doc is None:
        return  # no message ever came: nothing to compare with
    began = time.time() - readings.age(rid)
    merged, missing = _compare(doc, found, began)
    if doc.get("complete") and not missing and merged == doc.get("heads"):
        return

    def apply(current: Document | None) -> Document | None:
        if current is None:
            return None
        heads, unannounced = _compare(current, found, began)
        current = {**current, "heads": heads, "complete": True}
        if unannounced:
            current.update(working=False, missed={"branch": unannounced[0], "at": time.time()})
        return current

    storage().change(COLLECTION, rid, apply)


def _compare(doc: dict[str, Any], found: dict[str, str], began: float) -> tuple[dict[str, str], list[str]]:
    """(the branches known now, those whose change no message announced). A branch a message told about after the
    reading `began` stays as the message said."""
    heads, announced = dict(doc.get("heads") or {}), doc.get("announced") or {}
    unannounced = []
    for branch in sorted(set(heads) | set(found)):
        news = announced.get(branch) or {}
        commit = found.get(branch, "")
        if heads.get(branch, "") == commit or float(news.get("at") or 0) >= began:
            continue
        if doc.get("complete") and commit not in (news.get("commits") or []):
            unannounced.append(branch)
        if commit:
            heads[branch] = commit
        else:
            heads.pop(branch)
    return heads, unannounced
