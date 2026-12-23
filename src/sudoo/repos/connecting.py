"""The guided "Connect a repository": what a person pasted, the way they chose, and what is left to do
(web/v1/repository_setup.py; the page's dialog, web/src/components/ConnectRepository.tsx).

Two ways, one at a time for a repository:
    github   the panel's GitHub App reads the code and tells about pushes (github_app.py)
    key      a deploy key for the code (github.py), then the repository's own webhook (triggers/push_messages.py)

The choice is remembered per repository (collection "repository_setups"), so a setup can be resumed after the page was
closed and Code access can say "Finish setup". It holds no secret.

What works now keeps working until the new way does. A new key waits in its own folder (keys/setup), where git does not
use it, and becomes the repository's deploy key at the moment GitHub accepts it. The deploy key and webhook of a
repository that changes to the GitHub App are dropped once the app can read it.

`look` asks GitHub now, for a page that asks again every REPOSITORY_SETUP_CHECK_SECONDS: one look at a time per
repository, and pages that ask together share its answer.
"""

from __future__ import annotations

import os
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from sudoo.config import settings
from sudoo.repos import access_check, git_ssh, github, github_app, key_files
from sudoo.storage import Document, storage

COLLECTION = "repository_setups"
GITHUB, KEY = WAYS = ("github", "key")
_ACTIONS = {"not_selected": "choose", "not_installed": "install", "suspended": "resume",
            "app_owned_elsewhere": "elsewhere", "not_found": "missing"}  # fmt: skip
LEAST_SECONDS = 3  # a page never asks more often, whatever the setting says
_TIMEOUT = 40
_KEEP = 256  # repositories whose last reading is remembered

_last: dict[str, tuple[float, dict[str, Any]]] = {}
_locks: dict[str, threading.Lock] = {}
_guard = threading.Lock()

_PASTED = re.compile(
    r"^(?:(?:https?://|ssh://)?(?:[^/@\s]+@)?(?:www\.)?github\.com(?::\d+)?[/:]+([\w-]+)/([\w.-]+)(?:[/?#].*)?"
    r"|([\w-]+)/([\w.-]+))$",
    re.IGNORECASE,
)

# what GitHub's refusal means, by the words git passes on; the first that matches
_WITH_KEY = (
    (r"SAML SSO|single sign-on", "sso"),
    (r"Permission denied", "key_missing"),
    (r"Repository not found|does not exist|not have access", "key_elsewhere"),
)
_WITHOUT_KEY = (
    (r"SAML SSO|single sign-on", "sso"),
    (r"could not read Username|Repository not found|Authentication failed|returned error: 40[134]", "private"),
)
_NETWORK = (
    r"Could not resolve host|name resolution|unreachable|timed out|Connection (?:refused|reset|closed)|"
    r"Failed to connect|returned error: (?:429|5\d\d)"
)
_ASKED_AT_ONCE = 3  # repositories of one account GitHub is asked about when the app is installed there
_APP_SECONDS = 10  # while somebody waits for the app, its installations are read this often at most


def pasted(text: str) -> str | None:
    """'Owner/Repo' from what a person pasted: the address of any page of the repository, the address git uses, or
    owner/repository. None for anything else. A user name or password in the address is dropped."""
    match = _PASTED.match(text.strip().strip("<>\"'"))
    if match is None:
        return None
    owner, name = match.group(1) or match.group(3), match.group(2) or match.group(4)
    return github.repo_name(f"{owner}/{name.removesuffix('.git')}")


# ---------------------------------------------------------------- the remembered setups


def get(rid: str) -> Document | None:
    return storage().get(COLLECTION, rid)


def everything() -> dict[str, Document]:
    return storage().all(COLLECTION)


def _change(rid: str, **facts: Any) -> None:
    storage().change(COLLECTION, rid, lambda doc: {**doc, **facts} if doc else doc)


def choose(rid: str, name: str, way: str, user: str) -> None:
    """Begin (or begin again) to connect `rid` this way."""
    if way != KEY:
        _drop_waiting(rid)
    doc = {"repository": name, "way": way, "started": time.time(), "started_by": user, "read_at": None}
    storage().change(COLLECTION, rid, lambda _: doc)
    _forget_look(rid)


def stop(rid: str) -> bool:
    """End the setup of `rid`: what works stays, a key GitHub never accepted goes."""
    _drop_waiting(rid)
    _forget_look(rid)
    return storage().delete(COLLECTION, rid)


def _forget_look(rid: str) -> None:
    with _guard:
        _last.pop(rid, None)


# ---------------------------------------------------------------- a key that waits to be accepted


def _waiting_folder() -> Path:
    return settings.keys_dir / "setup" / "deploy"


def _waiting_file(rid: str, extension: str) -> Path:
    return _waiting_folder() / key_files.name(rid, extension)


def key_waits(rid: str) -> bool:
    return _waiting_file(rid, ".key").exists()


def _drop_waiting(rid: str) -> None:
    for extension in (".key", ".pub", ".name"):
        _waiting_file(rid, extension).unlink(missing_ok=True)


def make_key(rid: str, name: str, another: bool = False) -> None:
    """A key pair for `rid` that waits until GitHub accepts it: the one that waits already, or `another`."""
    if another:
        _drop_waiting(rid)
    github.write_key(rid, name, _waiting_folder())
    known_hosts = _waiting_folder().parent / "known_hosts"
    if not known_hosts.is_symlink():  # the same trust in GitHub's host key as every other connection
        known_hosts.symlink_to(settings.keys_dir / "known_hosts")
    _forget_look(rid)


def public_key(rid: str) -> str | None:
    """The key to add on GitHub: the one that waits, else the repository's deploy key."""
    if key_waits(rid):
        return _waiting_file(rid, ".pub").read_text().strip()
    return github.public_key(rid) if github.has_key(rid) else None


def _accept(rid: str) -> None:
    """GitHub knows the key that waited: it becomes the repository's deploy key."""
    settings.deploy_keys_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    for extension in (".key", ".name", ".pub"):  # the .pub makes git use it (github.keys): last
        _waiting_file(rid, extension).replace(github.key_file(rid, extension))
    github.configure_git()


# ---------------------------------------------------------------- looking


def _git_reads(address: str, **env: str) -> tuple[bool, str]:
    """Whether git can read `address`; with `env`, without the panel's own rules about keys and tokens."""
    try:
        result = subprocess.run(
            ["git", "ls-remote", "--heads", "--", address],
            capture_output=True,
            text=True,
            timeout=_TIMEOUT,
            env=(
                {
                    **os.environ,
                    "GIT_CONFIG_COUNT": "0",
                    "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_CONFIG_GLOBAL": os.devnull,
                    **env,
                }
                if env
                else None
            ),
        )
    except subprocess.TimeoutExpired:
        return False, "timed out"
    return result.returncode == 0, result.stderr


def is_public(name: str) -> bool:
    """Whether anyone can read the repository."""
    return _git_reads(f"https://github.com/{name}", GIT_TERMINAL_PROMPT="0")[0]


def _refusal(log: str, keyed: bool) -> str:
    if re.search(_NETWORK, log, re.IGNORECASE):
        return "unreachable"
    return next((c for pattern, c in (_WITH_KEY if keyed else _WITHOUT_KEY) if re.search(pattern, log, re.I)), "other")


def _look(rid: str, name: str) -> dict[str, Any]:
    way = (get(rid) or {}).get("way")
    if way == GITHUB:
        return _look_through_app(rid, name)
    github.learn_spelling(name)
    if way == KEY and key_waits(rid):
        ok, log = _git_reads(f"git@github.com:{name}.git", **{git_ssh.KEYS_ENV: str(_waiting_folder().parent)})
        if ok:
            _accept(rid)
            github.learn_spelling(name)
        return {"ok": ok, "reason": None if ok else _refusal(log, keyed=True)}
    github_app.sync_if_stale()  # an installation made on GitHub itself counts at once
    ok, log = _git_reads(f"https://github.com/{name}")
    return {"ok": ok, "reason": None if ok else _refusal(log, keyed=github.has_key(rid))}


def arrived(payload: dict[str, Any]) -> bool:
    """The app was installed somewhere (its webhook says so): accept it when it brings a repository somebody here is
    connecting this way, so an owner's approval counts also after the page was closed. GitHub is asked only when such a
    repository belongs to that account."""
    account = str(((payload.get("installation") or {}).get("account") or {}).get("login") or "").lower()
    waiting = [
        doc for rid, doc in everything().items()
        if account and rid.split("/")[0] == account and doc.get("way") == GITHUB and not doc.get("read_at")
    ]  # fmt: skip
    for doc in waiting[:_ASKED_AT_ONCE]:
        try:
            if github_app.accept_for(str(doc["repository"]), str(doc.get("started_by") or "")):
                access_check.forget()
                return True
        except github_app.GitHubError:
            return False  # the open page, or the next one, asks again
    return False


def _look_through_app(rid: str, name: str) -> dict[str, Any]:
    github_app.sync_if_stale(_APP_SECONDS)
    doc = get(rid) or {}
    try:
        covered = github_app.covers(name)
        if not covered and doc.get("way") == GITHUB and github_app.installation_for(name.split("/")[0]) is None:
            covered = github_app.accept_for(name, str(doc.get("started_by") or "")) is not None
        if covered:
            if github.has_key(rid) and not (get(rid) or {}).get("read_at"):
                github.delete_key(rid)  # git would go on using it
            return {"ok": True, "reason": None}
    except github_app.GitHubError:
        return {"ok": False, "reason": "unreachable"}
    return {"ok": False, "reason": "app_waiting"}


def look(rid: str, name: str, fresh: bool = False) -> dict[str, Any]:
    """{"ok", "reason"}: can the panel read the repository now, the way that was chosen for it (any way, before one is
    chosen)? The answer of the last few seconds is used again, unless `fresh`. reason: key_missing (GitHub does not know
    the key), key_elsewhere (it knows the key, but not for this repository), app_waiting, private (private, or no such
    repository), sso, unreachable or other."""
    with _guard:
        lock = _locks.setdefault(rid, threading.Lock())
    with lock:
        kept = _last.get(rid)
        if kept and not fresh and time.monotonic() - kept[0] < LEAST_SECONDS - 1:
            return kept[1]
        answer = _look(rid, name)
        with _guard:
            _last.pop(rid, None)
            _last[rid] = (time.monotonic(), answer)
            for old in list(_last)[:-_KEEP]:
                del _last[old]
                if old in _locks and not _locks[old].locked():
                    del _locks[old]
    if answer["ok"]:
        github.note_reading(rid, True)
    if answer["ok"] and not (get(rid) or {}).get("read_at"):
        _change(rid, read_at=time.time())
        access_check.forget()  # the create forms ask anew
    return answer


# ---------------------------------------------------------------- the GitHub App for one repository


def through_github(name: str, may_connect: bool) -> dict[str, Any]:
    """What the way "github" needs for the repository `name`: {"action", "url", "possible", "app_owner",
    "owner_type", "public"}. action: ready; choose (the repository, on GitHub), install or resume, at `url`; create (no app yet)
    or ask (the same, for someone who may not connect one); elsewhere (the app can only be added to `app_owner`),
    missing (the app reads this account's repositories, and this is none of them) or unknown (GitHub cannot say)."""
    answer = {"action": "", "url": "", "app_owner": None, "owner_type": None, "public": False}
    app = github_app.describe()
    if app is None:
        answer["action"] = "create" if may_connect else "ask"
        if may_connect:
            answer["owner_type"] = github_app.owner_type(name.split("/")[0])
    else:
        answer.update(app_owner=app["owner"].get("login"), public=bool(app.get("public")))
        github_app.sync_if_stale()
        try:
            found = None if github_app.covers(name) else github_app.explain(name)
        except github_app.GitHubError:
            answer["action"] = "unknown"
        else:
            answer["action"] = _ACTIONS[found["reason"]] if found else "ready"
            answer["url"] = found["url"] if found and answer["action"] in ("choose", "install", "resume") else ""
    return {**answer, "possible": answer["action"] in ("ready", "choose", "install", "resume", "create")}


def check_seconds() -> int:
    """How often an open page asks (0: only its button does)."""
    wanted = int(settings.repository_setup_check_seconds)
    return max(LEAST_SECONDS, wanted) if wanted else 0
