"""GitHub access: the panel's GitHub App (github_app.py), read-only deploy keys, and one way to fetch each repository.

How git reaches a GitHub repository (configured once for every git command the panel runs):
    repository with a deploy key   over SSH, with that repository's key        (git_ssh.py picks the key)
    any other repository           over HTTPS; when GitHub asks for credentials, an installation token of the
                                   GitHub App installed on the repository's owner (git_credential.py); public
                                   repositories need none

The GitHub App is the normal way: one app per panel, installed on a personal account or an organisation, reads every
repository it was given, submodules included. Deploy keys are the fallback when no app is connected: a deploy key
works for exactly one repository, so the server keeps one key per repository, shared by all instances that use it.
Repository addresses may be written as https://github.com/... or git@github.com:...; both are mapped to the one way
above.
"""

from __future__ import annotations

import os
import posixpath
import re
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from sudoo.config import settings
from sudoo.core import vault
from sudoo.core.hints import friendly_hint
from sudoo.core.shell import capture
from sudoo.repos import git_ssh, github_app, key_files, readings
from sudoo.repos.gitrepo import git
from sudoo.storage import Document, storage

REPO_ID_RE = re.compile(r"^[a-z0-9_.-]+/[a-z0-9_.-]+$")
ADDRESS_RE = re.compile(r"^(https://github\.com/|git@github\.com:)[\w.-]+/[\w.-]+/?$")
BRANCH_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._/-]{0,99}$")  # never starts with "-", so never read as an option


SPELLINGS_KEPT = 10  # ways of writing one repository's name that git knows its deploy key for
_spelling_lock = threading.RLock()
READINGS = "repository_readings"  # repository -> {"ok", "at"}: whether git could read it, since when
_NO_ACCESS = re.compile(
    r"Permission denied|Repository not found|does not exist|not have access|could not read Username|"
    r"Authentication failed|returned error: 40[134]|SAML SSO|single sign-on",
    re.IGNORECASE,
)


def valid_branch(name: str) -> bool:
    """True for a branch name git accepts and that cannot be mistaken for a command option or a path trick."""
    return (
        bool(BRANCH_RE.match(name or ""))
        and ".." not in name
        and "//" not in name
        and not name.endswith(("/", ".", ".lock"))
    )


# what git refuses in the name of a branch (git help check-ref-format; a name that starts with "-" is refused by
# `git branch`)
_NOT_A_REF = re.compile(r"[\x00-\x20\x7f~^:?*\[\\]|\.\.|@\{|//|(?:^|/)\.|\.lock(?:/|$)|^-|^/|[/.]$|^$")


def git_branch(name: str) -> bool:
    """True for a branch name git itself allows ("fix#12", "50%", "é" too): the names a repository may list. What the
    panel builds from is narrower (valid_branch)."""
    return not _NOT_A_REF.search(name)


def repo_name(address: str) -> str | None:
    """'Owner/Repo' as written in a GitHub address or 'owner/repo' text, else None."""
    match = re.match(r"^(?:https://github\.com/|git@github\.com:)(.+?)(?:\.git)?/?$", address.strip()) or re.match(
        r"^([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)$", address.strip()
    )
    name = match.group(1) if match else ""
    return name if REPO_ID_RE.match(name.lower()) and ".." not in name else None


def repo_id(address: str) -> str | None:
    """'owner/repo' in lower case: GitHub repository names are not case-sensitive, keys are stored per id."""
    name = repo_name(address)
    return name.lower() if name else None


def best_spelling(*names: str | None) -> str:
    """The name to show for one repository written in several ways: the first with a capital letter (a name in lower
    case may only be our id of it), else the first."""
    written = [name for name in names if name]
    return next((name for name in written if name != name.lower()), written[0] if written else "")


# --------------------------------------------------------------------------- deploy keys


def key_file(rid: str, extension: str = ".key") -> Path:
    """Key files of a repository <owner>__<repo>: .key (private key, encrypted), .pub (public key), .name (its spellings)."""
    return settings.deploy_keys_dir / key_files.name(rid, extension)


def key_label(rid: str) -> str:
    """Vault label of a repository's private key; git_ssh.py decrypts it with the same label."""
    return key_files.label(rid)


def has_key(rid: str | None) -> bool:
    return bool(rid and key_file(rid, ".key").exists())


def create_key(address: str) -> tuple[str, str]:
    """Create the key pair of a repository (once) and return (repo id, public key).

    ssh-keygen writes the pair into a memory-backed temporary folder; the private key is stored encrypted with the
    vault key and the temporary copy is deleted, so it is never on disk in readable form. The spelling of the
    repository name is kept next to the key, because git's address mapping is case-sensitive (learn_spelling).
    """
    rid, spelling = repo_id(address), repo_name(address)
    assert rid is not None and spelling is not None  # callers pass a validated repository address
    write_key(rid, spelling, settings.deploy_keys_dir)
    learn_spelling(spelling)
    configure_git()
    return rid, public_key(rid)


def write_key(rid: str, spelling: str, folder: Path) -> None:
    """The files of a repository's key pair in `folder`, unless it has them (connecting.py keeps a key in another
    folder until GitHub accepts it)."""
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not (folder / key_files.name(rid, ".key")).exists():
        with tempfile.TemporaryDirectory(dir=settings.memory_dir) as tmp:
            plain = Path(tmp) / "key"
            subprocess.run(
                ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", f"sudoo-panel {rid}", "-f", str(plain)],
                check=True,
                timeout=60,
            )
            private = folder / key_files.name(rid, ".key")
            vault.write_private(private, vault.encrypt(plain.read_bytes(), key_label(rid)))
            private.with_suffix(".pub").write_text(plain.with_suffix(".pub").read_text())
    named = folder / key_files.name(rid, ".name")
    if not named.exists():
        named.write_text(spelling)


def spellings(rid: str) -> list[str]:
    """The ways the name of a repository with a deploy key was written, the oldest first."""
    named = key_file(rid, ".name")
    return named.read_text().split() if named.exists() else []


def spelling_of(rid: str) -> str | None:
    """The name to show for a repository with a deploy key, None without one."""
    return (best_spelling(*spellings(rid)) or rid) if has_key(rid) else None


def learn_spelling(address: str) -> None:
    """Make git use the deploy key also for the repository name as `address` writes it: its rules are case-sensitive,
    and a project, an instance or a .gitmodules may write the name otherwise than the key does."""
    name = repo_name(address)
    if name is None or name == name.lower() or not has_key(name.lower()):
        return  # configure_git always covers the name in lower case
    with _spelling_lock:
        known = spellings(name.lower())
        if name in known:
            return
        kept = [*known[:1], *known[1:][-(SPELLINGS_KEPT - 2) :], name]
        key_file(name.lower(), ".name").write_text("\n".join(kept))
        configure_git()


def delete_key(rid: str) -> None:
    for extension in (".key", ".pub", ".name"):
        key_file(rid, extension).unlink(missing_ok=True)
    storage().delete(READINGS, rid)
    configure_git()


def public_key(rid: str) -> str:
    return key_file(rid, ".pub").read_text().strip()


def add_key_url(name: str) -> str:
    """GitHub page where the key of the repository `name` is added."""
    return f"https://github.com/{name}/settings/keys/new"


def keys() -> list[dict[str, Any]]:
    """All deploy keys: [{"repo", "public_key", "created", "github_url"}]."""
    if not settings.deploy_keys_dir.exists():
        return []
    result: list[dict[str, Any]] = []
    for pub in sorted(settings.deploy_keys_dir.glob("*.pub")):
        rid = pub.name[: -len(".pub")].replace("__", "/")
        result.append(
            {
                "repo": rid,
                "spelling": best_spelling(*spellings(rid)) or rid,
                "public_key": pub.read_text().strip(),
                "created": pub.stat().st_mtime,
                "github_url": add_key_url(spelling_of(rid) or rid),
            }
        )
    return result


# --------------------------------------------------------------------------- git configuration


def configure_git() -> None:
    """Set the environment every git command inherits: identity, key selection and address mapping.

    git applies the longest matching `insteadOf` prefix, so the per-repository rules (with a deploy key) win over
    the general rule that sends every other GitHub repository to anonymous HTTPS.
    """
    os.environ["GIT_SSH_COMMAND"] = f"{sys.executable} -m sudoo.repos.git_ssh"
    os.environ["GIT_SSH_VARIANT"] = "ssh"
    # where git_ssh finds the keys, so that it need not load the settings for every connection
    os.environ[git_ssh.KEYS_ENV] = str(settings.keys_dir)
    os.environ[git_ssh.VAULT_ENV] = str(settings.vault_key_file)
    os.environ[git_ssh.MEMORY_ENV] = str(settings.memory_dir)
    os.environ["GIT_TERMINAL_PROMPT"] = "0"
    for var in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        os.environ[var] = "Sudoo"
    for var in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        os.environ[var] = "sudoo@localhost"

    rules = [
        ("url.https://github.com/.insteadOf", "git@github.com:"),
        # GitHub App tokens, handed to git by the credential helper only (never in addresses or .git/config)
        ("credential.helper", ""),  # an empty value drops helpers configured elsewhere, which could store tokens
        ("credential.https://github.com.helper", f"!{sys.executable} -m sudoo.repos.git_credential"),
        ("credential.https://github.com.useHttpPath", "true"),
    ]
    key: Any  # a key record in the first loop, a config key name in the last one
    in_use = _project_spellings() if (known := keys()) else {}
    for key in known:
        rid = key["repo"]
        for name in sorted({rid, *spellings(rid), in_use.get(rid, rid)}):
            ssh = f"git@github.com:{name}"
            rules += [(f"url.{ssh}.insteadOf", f"https://github.com/{name}"), (f"url.{ssh}.insteadOf", ssh)]
    for name in [k for k in os.environ if k.startswith("GIT_CONFIG_")]:
        del os.environ[name]
    os.environ["GIT_CONFIG_COUNT"] = str(len(rules))
    for i, (key, value) in enumerate(rules):
        os.environ[f"GIT_CONFIG_KEY_{i}"] = key
        os.environ[f"GIT_CONFIG_VALUE_{i}"] = value


def _project_spellings() -> dict[str, str]:
    from sudoo import projects  # projects read their repositories with this module

    return {str(p["repository_id"]): str(p["repository"]) for p in projects.all_projects() if p.get("repository_id")}


# --------------------------------------------------------------------------- repository checks


def access_via(rid: str | None) -> str:
    """How the server reads a repository: "deploy-key", "github-app" (an installation covers its owner) or "public"
    (also a fork read without the panel's access, mirror.public_only)."""
    if has_key(rid):
        return "deploy-key"
    if rid and _public_only(f"https://github.com/{rid}"):
        return "public"
    if rid and github_app.installation_for(rid.split("/")[0]) is not None:
        return "github-app"
    return "public"


def diagnose(address: str) -> dict[str, str] | None:
    """What keeps the GitHub App from reading a repository the server could not read, and what to do about it
    (github_app.explain), or None: no app connected, the repository has a deploy key, or GitHub cannot say. For a
    fork read without the panel's access it is that."""
    name = repo_name(address)
    if not name or has_key(name.lower()):
        return None
    if _public_only(address):
        return not_public(name)
    try:
        return github_app.explain(name)
    except github_app.GitHubError:
        return None


def not_public(name: str) -> dict[str, str]:
    """diagnose() for a repository that belongs to a fork's project and is not public."""
    return {
        "reason": "fork_not_public",
        "message": f"{name} is read as anyone can read it, because it belongs to the project of a fork, and it is not "
        "public. An administrator can let forks use the panel's access (Settings, Projects).",
        "url": "/settings?tab=instances&focus=project_pr_previews_forks_access",
        "label": "Open settings",
    }


def _public_only(address: str) -> bool:
    from sudoo.repos import mirror  # late: it reads repositories with this module

    return mirror.public_only(address)


def _run_git(
    address: str, *args: str, options: Sequence[str] = (), public: bool | None = None, timeout: float = 40
) -> subprocess.CompletedProcess[str]:
    """A git command that reads the repository at `address`. `public`: without the panel's access (None: as its project
    says, mirror.public_only)."""
    from sudoo.repos.gitrepo import NO_SSH, public_env

    public = _public_only(address) if public is None else public
    without: Any = {"env": {**os.environ, **public_env()}} if public else {}
    return subprocess.run(["git", *options, *(NO_SSH if public else ()), *args], capture_output=True, text=True,
                          timeout=timeout, **without)  # fmt: skip


def _problem(address: str, log: str) -> str:
    found = diagnose(address)
    return found["message"] if found else friendly_hint(log)


def readings_known() -> dict[str, Document]:
    """What the last readings of the repositories in use told (note_reading)."""
    return storage().all(READINGS)


def reading_of(rid: str) -> Document | None:
    return storage().get(READINGS, rid)


def note_reading(rid: str | None, ok: bool, log: str = "") -> None:
    """Remember that GitHub gave or refused the code of `rid`, a repository with a deploy key or a project. Written only
    when it changed; GitHub not answering says nothing about the access."""
    if rid is None or (not ok and not _NO_ACCESS.search(log)):
        return
    before = reading_of(rid)
    if (before is not None and before.get("ok") == ok) or not _in_use(rid):
        return
    storage().change(READINGS, rid, lambda _: {"ok": ok, "at": time.time()})


def _in_use(rid: str) -> bool:
    from sudoo import projects  # projects read their repositories with this module

    return has_key(rid) or projects.by_repository(rid) is not None


def branches(address: str) -> tuple[list[str], str | None, str | None]:
    """(branches, default branch, error) of a repository: through the GitHub App's API when it covers the
    repository, else with git (deploy key or anonymous)."""
    github_app.sync_if_stale()  # installations made on GitHub itself count at once
    name = repo_name(address)
    if name and access_via(name.lower()) == "github-app":
        try:
            found = github_app.branches(name)
        except github_app.GitHubError:
            found = None  # not among the installation's repositories, or GitHub not reachable: ask git
        if found:
            return [n for n in found[0] if git_branch(n)], found[1] if git_branch(found[1]) else None, None
    learn_spelling(address)
    result = _run_git(address, "ls-remote", "--symref", "--", address)
    if result.returncode != 0:
        return [], None, _problem(address, result.stderr)
    names: list[str] = []
    default: str | None = None
    for line in result.stdout.splitlines():
        if line.startswith("ref: refs/heads/") and line.endswith("\tHEAD"):
            default = line[len("ref: refs/heads/") :].split("\t")[0]
        elif "\trefs/heads/" in line:
            names.append(line.split("\trefs/heads/", 1)[1])
    return sorted(filter(git_branch, names)), default if default and git_branch(default) else None, None


def heads(address: str, options: Sequence[str] = ()) -> tuple[dict[str, str], str | None, str | None]:
    """({branch: commit sha}, default branch, error) of a repository, with git (`ls-remote`): it reads through the
    GitHub App's token, a deploy key or anonymously, whichever applies (configure_git). An empty repository has
    no branches and no default branch. Within one check of all repositories each is read once (readings.since).
    `options`: for git itself (guarded_git)."""
    return readings.read(repo_id(address) or address, address, lambda: _read_heads(address, *options))


def _read_heads(address: str, *options: str) -> tuple[dict[str, str], str | None, str | None]:
    github_app.sync_if_stale()
    learn_spelling(address)
    try:
        result = _run_git(address, "ls-remote", "--symref", "--", address, "HEAD", "refs/heads/*", options=options)
    except subprocess.TimeoutExpired:
        return {}, None, "GitHub did not answer in time."
    if not _public_only(address):  # else it says nothing about the access the panel has
        note_reading(repo_id(address), result.returncode == 0, result.stderr)
    if result.returncode != 0:
        return {}, None, _problem(address, result.stderr)
    found: dict[str, str] = {}
    default: str | None = None
    for line in result.stdout.splitlines():
        if line.startswith("ref: refs/heads/") and line.endswith("\tHEAD"):
            default = line[len("ref: refs/heads/") :].split("\t")[0]
        elif "\trefs/heads/" in line:
            sha, name = line.split("\trefs/heads/", 1)
            if git_branch(name):
                found[name] = sha.strip()
    return found, default if default and git_branch(default) else None, None


def _readable(address: str, public: bool | None = None) -> tuple[bool, str]:
    learn_spelling(address)
    result = _run_git(address, "ls-remote", "--heads", "--", address, public=public)
    if result.returncode == 0:
        return True, ""
    return False, not_public(repo_name(address) or address)["message"] if public else _problem(address, result.stderr)


def _absolute(parent: str, address: str) -> str:
    """Resolve a submodule address that is relative to its repository (e.g. ../other.git)."""
    if not address.startswith(("../", "./")):
        return address
    match = re.match(r"^(git@[^:]+:|https://[^/]+/)(.*)$", parent)
    assert match is not None
    prefix, path = match.groups()
    return prefix + posixpath.normpath(posixpath.join(path.rstrip("/"), address)).lstrip("/")


def _submodule_problem(url: str, parent: str, path: str, home: str | None) -> str:
    """Why the panel does not read a submodule's repository, by the rules it is downloaded with
    (submodule_guard.py), or ""."""
    from sudoo.repos import submodule_guard

    try:
        submodule_guard.check_from(url, parent, path)
        submodule_guard.check_scope(url, home, path, parent)
    except submodule_guard.SubmoduleRefused as refused:
        if refused.code == "other_project":  # which project that is, is for the people who see it
            return "It is the repository of another project, which this one is not allowed to use as a submodule."
        return str(refused)
    return ""


def access_report(address: str, branch: str = "") -> list[dict[str, Any]]:
    """Can the server read the repository and every submodule of `branch` (default branch when empty)?

    One entry per repository: {"url", "role", "ok", "problem", "repo", "has_key", "via", "github_url", "fix"}; "fix"
    is {"reason", "url", "label"} when the GitHub App explains a failure (github_app.explain), else None. A submodule the
    panel would not download (submodule_guard.py) is not read: its entry has "refused": true and says why.
    """
    from sudoo import projects
    from sudoo.repos import submodule_guard

    github_app.sync_if_stale()  # installations made on GitHub itself count at once
    fork: bool | None = None
    readable, problem = _readable(address)
    report: list[dict[str, Any]] = [{"url": address, "role": "main", "ok": readable, "problem": problem}]
    if readable:
        with tempfile.TemporaryDirectory() as tmp:
            _run_git(address, "clone", "-q", "--depth", "1", "--no-checkout", "--filter=blob:none",
                     *(["-b", branch] if branch else []), "--", address, tmp, timeout=120)  # fmt: skip
            listed = capture(
                git(tmp, "config", "-z", "--blob", "HEAD:.gitmodules", "--get-regexp", submodule_guard.FIELDS)
            )
        project = projects.by_repository(repo_name(address) or "")
        home = str(project["id"]) if project else None
        fork = True if projects.repository_read_as_public(repo_name(address) or "") else None  # its submodules as well
        for path, written in submodule_guard.parse_declared(listed):
            sub_address = submodule_guard.absolute(written, address)
            refused = _submodule_problem(written, address, path, home)
            ok, sub_problem = (False, refused) if refused else _readable(sub_address, fork)
            found_there: dict[str, Any] = {"url": sub_address, "role": "submodule", "ok": ok, "problem": sub_problem}
            report.append(found_there | ({"refused": True} if refused else {}))
    for entry in report:
        if entry.get("refused"):  # giving the panel access would not change it
            entry.update(repo=repo_id(entry["url"]), has_key=False, via="public", github_url=None, fix=None)
            continue
        rid = repo_id(entry["url"])
        if fork and entry["role"] == "submodule":
            fix = None if entry["ok"] else not_public(rid or "")
            entry.update(repo=rid, has_key=False, via="public", github_url=None,
                         fix=fix and {k: fix[k] for k in ("reason", "url", "label")})  # fmt: skip
            continue
        found = None if entry["ok"] else diagnose(entry["url"])
        entry.update(
            repo=rid,
            has_key=has_key(rid),
            via=access_via(rid),
            github_url=add_key_url(repo_name(entry["url"]) or rid) if rid else None,
            fix={k: found[k] for k in ("reason", "url", "label")} if found else None,
        )
    return report
