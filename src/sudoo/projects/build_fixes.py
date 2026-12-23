"""Fixes offered for a failed build: when a build failed for a known reason that has one obvious repair, the panel
shows that repair as a ready change (a diff), and can propose it as a pull request.

The failures that get a fix, each read from the cleaned lines of "Why it failed" (core/failure.py) and checked against
the repository's files at the build's commit:

    missing_dependency   a module's view or data refers to another module's record ("External ID not found in the
                         system: sale.view_order_form") while that module is not in its manifest's 'depends': the
                         module is added to 'depends'
    version_prefix       a manifest's version is of another Odoo series ("Invalid version '17.0.1.0.3'" on Odoo
                         18): the series part is replaced by this series
    missing_data_file    a manifest lists a file that is not in the repository ("File not found: shop/views/x.xml"):
                         the entry is removed from the manifest
    xml_syntax           an XML file listed by a manifest has a bare "&" (lxml's "xmlParseEntityRef: no name"): it is
                         written "&amp;", and the file must then be valid XML, else no fix
    python_requirement   code imports a Python library that is not installed ("No module named 'yaml'") and is not
                         in the repository's requirements.txt: it is added (the package's pip name), and the next
                         build installs it (instances/python_requirements.py); only offered where builds install
                         requirements (INSTALL_PYTHON_REQUIREMENTS, or the branch's build options)

Anything else, or a case where the repair is not certain (the module is listed already, the file exists, the XML is
still broken after the change, several manifests could be meant), gets no fix: "Why it failed" keeps its explanation.

The panel never writes to a branch people work on. A pull request (BUILD_FIX_PULL_REQUESTS, off by default) goes from
a branch of the panel's own, "sudoo/fix-<build>", made from the branch's newest commit; the fix is computed again on
that commit, so a branch that moved on is never given a stale change. It needs the GitHub App's Contents: write (the
panel's branch and its one commit) and Pull requests: write. Without them, the patch is shown to copy.
"""

from __future__ import annotations

import base64
import difflib
import re
import subprocess
import xml.etree.ElementTree as ET  # noqa: S405 - parses the repository's own files, never a network answer
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import quote

from sudoo.config import settings

MANIFEST = "__manifest__.py"
REQUIREMENTS = "requirements.txt"
MAX_XML_FILES = 400  # XML files of the manifests read when looking for the one with a bare "&"
MAX_FILE_BYTES = 2_000_000

# the pip name of libraries whose import name differs from it
PIP_NAMES = {
    "yaml": "PyYAML", "dateutil": "python-dateutil", "PIL": "Pillow", "cv2": "opencv-python",
    "bs4": "beautifulsoup4", "jwt": "PyJWT", "Crypto": "pycryptodome", "OpenSSL": "pyOpenSSL",
    "magic": "python-magic", "ldap": "python-ldap", "docx": "python-docx", "pptx": "python-pptx",
    "slugify": "python-slugify", "stdnum": "python-stdnum", "barcode": "python-barcode", "serial": "pyserial",
    "usb": "pyusb", "sklearn": "scikit-learn", "Levenshtein": "python-Levenshtein", "googleapiclient":
    "google-api-python-client", "jose": "python-jose", "dotenv": "python-dotenv", "zmq": "pyzmq",
}  # fmt: skip
NEVER_REQUIRED = ("odoo", "openerp")

TEXT: dict[str, tuple[str, str]] = {
    "missing_dependency": (
        "Add the missing module to the manifest's dependencies",
        "The module uses a record of another module that it does not depend on, so Odoo may load it first.",
    ),
    "version_prefix": (
        "Give the module a version of this Odoo series",
        "The manifest's version starts with another Odoo series, which this Odoo refuses.",
    ),
    "missing_data_file": (
        "Remove the file that does not exist from the manifest",
        "The manifest lists a file that is not in the repository.",
    ),
    "xml_syntax": (
        "Write the bare & of the XML file as &amp;",
        "An XML file has a bare &, which XML does not allow; written &amp; the file is valid again.",
    ),
    "python_requirement": (
        "Add the Python library to requirements.txt",
        "Code imports a Python library that is not installed. Once it is in requirements.txt, the next build installs "
        "it for this instance.",
    ),
}
KINDS = tuple(TEXT)


class Source(Protocol):
    """The repository's files at one commit."""

    def read(self, path: str) -> str | None: ...

    def paths(self) -> list[str]: ...


class MemorySource:
    """Files held in memory ({path: text})."""

    def __init__(self, files: Mapping[str, str]) -> None:
        self.files = dict(files)

    def read(self, path: str) -> str | None:
        return self.files.get(path)

    def paths(self) -> list[str]:
        return sorted(self.files)


class LocalSource:
    """The files of commit `sha` in a clone on the server (an instance's code), read with git."""

    def __init__(self, folder: Path, sha: str) -> None:
        self.folder, self.sha = folder, sha
        self._paths: list[str] | None = None

    def _git(self, *args: str) -> bytes | None:
        try:
            done = subprocess.run(  # noqa: S603 - an argument list, never a shell
                ["git", "-C", str(self.folder), *args], capture_output=True, timeout=30, check=False
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        return done.stdout if done.returncode == 0 else None

    def available(self) -> bool:
        return self.folder.is_dir() and self._git("cat-file", "-e", f"{self.sha}^{{commit}}") is not None

    def read(self, path: str) -> str | None:
        found = self._git("show", f"{self.sha}:{path}")
        if found is None or len(found) > MAX_FILE_BYTES:
            return None
        return found.decode("utf-8", errors="replace")

    def paths(self) -> list[str]:
        if self._paths is None:
            found = self._git("ls-tree", "-r", "--name-only", "-z", self.sha) or b""
            self._paths = [p for p in found.decode("utf-8", errors="replace").split("\0") if p]
        return self._paths


class GitHubSource:
    """The files of commit `sha` of `repository` ("owner/name") on GitHub, read with an installation token."""

    def __init__(self, repository: str, sha: str, bearer: str) -> None:
        self.repository, self.sha, self.bearer = repository, sha, bearer
        self._paths: list[str] | None = None

    def read(self, path: str) -> str | None:
        from sudoo.repos import github_app

        try:
            found = github_app.request(
                "GET", f"/repos/{self.repository}/contents/{quote(path)}?ref={self.sha}", bearer=self.bearer
            )
        except github_app.GitHubError as error:
            if error.status == 404:
                return None
            raise
        if not isinstance(found, dict) or found.get("type") != "file":
            return None
        return base64.b64decode(str(found.get("content") or "")).decode("utf-8", errors="replace")

    def paths(self) -> list[str]:
        from sudoo.repos import github_app

        if self._paths is None:
            found = github_app.request(
                "GET", f"/repos/{self.repository}/git/trees/{self.sha}?recursive=1", bearer=self.bearer
            )
            tree = (found or {}).get("tree") or []
            self._paths = [str(item["path"]) for item in tree if item.get("type") == "blob"]
        return self._paths


# ---------------------------------------------------------------- the diff


def _diff(path: str, before: str, after: str, created: bool) -> str:
    lines = difflib.unified_diff(
        before.splitlines(keepends=True),
        after.splitlines(keepends=True),
        fromfile="/dev/null" if created else f"a/{path}",
        tofile=f"b/{path}",
    )
    out = []
    for line in lines:
        out.append(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n")
    return "".join(out)


def _fix(kind: str, captured: dict[str, str], changes: list[tuple[str, str, str, bool]]) -> dict[str, Any]:
    files = [
        {"path": path, "before": before, "after": after, "diff": _diff(path, before, after, created)}
        for path, before, after, created in changes
    ]
    title, explanation = TEXT[kind]
    return {
        "id": kind,
        "title": title,
        "explanation": explanation,
        "captured": captured,
        "files": files,
        "patch": "".join(f["diff"] for f in files),
    }


# ---------------------------------------------------------------- the manifests


def _folder(path: str) -> str:
    return path.rpartition("/")[0]


def _manifest_of(source: Source, path: str) -> tuple[str, str] | None:
    """(manifest path, text) of the module a file of the repository belongs to: the nearest folder with one."""
    parts = path.split("/")[:-1]
    while parts:
        candidate = "/".join([*parts, MANIFEST])
        text = source.read(candidate)
        if text is not None:
            return candidate, text
        parts.pop()
    return None


def _manifests(source: Source) -> list[str]:
    return [p for p in source.paths() if p == MANIFEST or p.endswith("/" + MANIFEST)]


_DEPENDS = re.compile(r"""(['"])depends\1\s*:\s*\[(?P<items>[^\]]*)\]""", re.S)
_ITEM = re.compile(r"""(['"])([^'"]+)\1""")


def _add_dependency(text: str, module: str) -> str | None:
    found = _DEPENDS.search(text)
    if not found:
        return None
    items = found["items"]
    names = [m[2] for m in _ITEM.finditer(items)]
    if module in names:
        return None
    quote_char = next((m[1] for m in _ITEM.finditer(items)), "'")
    entry = f"{quote_char}{module}{quote_char}"
    if "\n" in items.strip(" \t") and names:
        lines = items.split("\n")
        last = max(i for i, line in enumerate(lines) if _ITEM.search(line))
        indent = re.match(r"[ \t]*", lines[last])[0]  # type: ignore[index]
        if not lines[last].rstrip().endswith(","):
            lines[last] = lines[last].rstrip() + ","
        lines.insert(last + 1, f"{indent}{entry},")
        new_items = "\n".join(lines)
    elif names:
        new_items = items.rstrip().rstrip(",") + f", {entry}"
    else:
        new_items = entry
    start, end = found.span("items")
    return text[:start] + new_items + text[end:]


# ---------------------------------------------------------------- the detectors

_EXTERNAL_ID = re.compile(r"External ID not found in the system: (\w+)\.[\w.]+")
_PARSING = re.compile(r"while parsing (?!<)(\S+?\.xml):(\d+)")


def _missing_dependency(text: str, source: Source, series: str) -> dict[str, Any] | None:
    wanted, parsing = _EXTERNAL_ID.search(text), _PARSING.search(text)
    if not wanted or not parsing:
        return None
    manifest = _manifest_of(source, parsing[1])
    if manifest is None:
        return None
    path, before = manifest
    module = _folder(path).rpartition("/")[2]
    dependency = wanted[1]
    if dependency == module:
        return None
    after = _add_dependency(before, dependency)
    if after is None:
        return None
    return _fix("missing_dependency", {"module": module, "dependency": dependency}, [(path, before, after, False)])


_INVALID_VERSION = re.compile(r"Invalid version '([^']+)'")
_SERIES_VERSION = re.compile(r"^(\d+\.\d+)\.(\d+\.\d+(?:\.\d+)?)$")


def _version_prefix(text: str, source: Source, series: str) -> dict[str, Any] | None:
    found = _INVALID_VERSION.search(text)
    parts = _SERIES_VERSION.match(found[1]) if found else None
    if not found or not parts or parts[1] == series:
        return None
    version = found[1]
    pattern = re.compile(r"""((['"])version\2\s*:\s*(['"]))""" + re.escape(version) + r"""(\3)""")
    changes, modules = [], []
    for path in _manifests(source):
        before = source.read(path) or ""
        if pattern.search(before):
            after = pattern.sub(lambda m: f"{m[1]}{series}.{parts[2]}{m[4]}", before)
            changes.append((path, before, after, False))
            modules.append(_folder(path).rpartition("/")[2])
    if not changes:
        return None
    captured = {"module": ", ".join(modules), "version": version, "series": series}
    return _fix("version_prefix", captured, changes)


_FILE_NOT_FOUND = re.compile(r"File not found: ([\w.-]+)/([^\s'\"]+)")


def _missing_data_file(text: str, source: Source, series: str) -> dict[str, Any] | None:
    found = _FILE_NOT_FOUND.search(text)
    if not found:
        return None
    module, file = found[1], found[2].rstrip(".,;:")
    for path in _manifests(source):
        folder = _folder(path)
        if folder.rpartition("/")[2] != module:
            continue
        if source.read(f"{folder}/{file}" if folder else file) is not None:
            return None
        before = source.read(path) or ""
        quoted = r"""(['"])""" + re.escape(file) + r"\1"
        after = re.sub(r"^[ \t]*" + quoted + r"[ \t]*,?[ \t]*\n", "", before, flags=re.M)
        if after == before:
            after = re.sub(r",\s*" + quoted, "", before, count=1)
        if after == before:
            after = re.sub(quoted + r"\s*,?\s*", "", before, count=1)
        if after == before:
            return None
        return _fix("missing_data_file", {"module": module, "file": file}, [(path, before, after, False)])
    return None


_XML_ENTITY = re.compile(r"XMLSyntaxError: xmlParseEntityRef: no name, line (\d+)")
_BARE_AMPERSAND = re.compile(r"&(?!(?:[A-Za-z_][\w.-]*|#\d+|#x[0-9A-Fa-f]+);)")
_LISTED_XML = re.compile(r"""(['"])([^'"]+\.xml)\1""")


def _xml_error_line(text: str) -> int | None:
    try:
        ET.fromstring(text)  # noqa: S314 - the repository's own file
    except ET.ParseError as error:
        return int(error.position[0])
    return None


def _xml_syntax(text: str, source: Source, series: str) -> dict[str, Any] | None:
    found = _XML_ENTITY.search(text)
    if not found:
        return None
    line = int(found[1])
    listed: list[str] = []
    for manifest in _manifests(source):
        folder = _folder(manifest)
        for item in _LISTED_XML.finditer(source.read(manifest) or ""):
            listed.append(f"{folder}/{item[2]}" if folder else item[2])
    for path in listed[:MAX_XML_FILES]:
        before = source.read(path)
        if before is None or _xml_error_line(before) != line:
            continue
        lines = before.split("\n")
        if line > len(lines) or not _BARE_AMPERSAND.search(lines[line - 1]):
            continue
        lines[line - 1] = _BARE_AMPERSAND.sub("&amp;", lines[line - 1])
        after = "\n".join(lines)
        if _xml_error_line(after) is not None:
            return None  # still broken: what was meant cannot be told
        return _fix("xml_syntax", {"file": path, "line": str(line)}, [(path, before, after, False)])
    return None


_NO_MODULE = re.compile(r"No module named '([\w.]+)'")


def _requirement_name(line: str) -> str:
    return re.split(r"[<>=!~;\[ @]", line.strip(), maxsplit=1)[0].lower().replace("_", "-")


def _python_requirement(text: str, source: Source, series: str) -> dict[str, Any] | None:
    found = _NO_MODULE.search(text)
    if not found:
        return None
    top = found[1].split(".")[0]
    if top in NEVER_REQUIRED:
        return None
    package = PIP_NAMES.get(top, top)
    existing = source.read(REQUIREMENTS)
    before = existing or ""
    wanted = package.lower().replace("_", "-")
    if any(_requirement_name(line) == wanted for line in before.splitlines() if not line.startswith("#")):
        return None
    after = (before if not before or before.endswith("\n") else before + "\n") + package + "\n"
    captured = {"package": package, "module": top}
    return _fix("python_requirement", captured, [(REQUIREMENTS, before, after, existing is None)])


DETECTORS = (_missing_dependency, _version_prefix, _missing_data_file, _xml_syntax, _python_requirement)


def suggest(lines: list[str], source: Source, series: str, requirements: bool = True) -> dict[str, Any] | None:
    """The fix for a failure whose cleaned lines are `lines`, on the repository files of `source`, for Odoo `series`
    ("18.0"): {"id", "title", "explanation", "captured", "files": [{"path", "before", "after", "diff"}], "patch"},
    or None when there is no certain fix. `requirements`: builds install requirements.txt (else adding a library to
    it would not help, and that fix is not offered)."""
    text = "\n".join(lines)
    for detect in DETECTORS:
        if detect is _python_requirement and not requirements:
            continue
        found = detect(text, source, series)
        if found is not None:
            return found
    return None


# ---------------------------------------------------------------- a build's fix, and its pull request


class FixError(Exception):
    """A pull request the panel will not open; the message is meant for people."""

    def __init__(self, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.status = status


PULL_PERMISSIONS = {"contents": "write", "pull_requests": "write"}
BRANCH_PREFIX = "sudoo/fix-"


def _series(project: Mapping[str, Any], entry: Mapping[str, Any]) -> str:
    from sudoo.instances import store

    instance = str(entry.get("instance") or "")
    if instance and store.exists(instance):
        version = store.read_env(instance).get("ODOO_VERSION")
        if version:
            return str(version)
    return str(project.get("odoo_version") or "")


def _lines(entry: Mapping[str, Any]) -> list[str]:
    return [str(line) for line in ((entry.get("failure") or {}).get("details") or [])]


def missing_permissions(project: Mapping[str, Any]) -> list[str]:
    """What the GitHub App's installation on the project's repository lacks to open a fix's pull request."""
    from sudoo.repo_guard import github as guard

    owner = str(project.get("repository") or "").partition("/")[0]
    have = guard.granted(owner) if owner else {}
    return [
        k for k, level in PULL_PERMISSIONS.items() if guard.LEVEL_RANK.get(have.get(k), 0) < guard.LEVEL_RANK[level]
    ]


def _pulls(project: Mapping[str, Any]) -> dict[str, Any]:
    from sudoo import projects
    from sudoo.repos import github_app

    enabled = bool(settings.build_fix_pull_requests)
    if not enabled or projects.no_repository(project) or not github_app.connected():
        return {"enabled": enabled, "allowed": False, "missing": []}
    missing = missing_permissions(project)
    return {"enabled": True, "allowed": not missing, "missing": missing}


def offer(project: Mapping[str, Any], entry: Mapping[str, Any]) -> dict[str, Any]:
    """What a failed build offers: {"fix" (suggest(), or None), "reason" (why there is none: off, not_failed,
    code_gone, none), "pull_requests" ({"enabled", "allowed", "missing"}), "pull" (the one opened, or None)}."""
    from sudoo.instances import store

    found: dict[str, Any] = {"fix": None, "reason": None, "pull_requests": _pulls(project),
                             "pull": entry.get("fix_pull") or None}  # fmt: skip
    if not settings.build_fix_suggestions:
        return found | {"reason": "off"}
    if entry.get("status") != "failed" or entry.get("type") != "build":
        return found | {"reason": "not_failed"}
    sha = str((entry.get("commit") or {}).get("full_sha") or "")
    instance = str(entry.get("instance") or "")
    source = LocalSource(store.addons_dir(instance), sha) if instance and re.fullmatch(r"[0-9a-f]{40}", sha) else None
    if source is None or not source.available():
        return found | {"reason": "code_gone"}
    fix = suggest(_lines(entry), source, _series(project, entry), _installs_requirements(project, entry))
    return found | {"fix": fix, "reason": None if fix else "none"}


def _installs_requirements(project: Mapping[str, Any], entry: Mapping[str, Any]) -> bool:
    """Whether builds of the entry's branch install requirements.txt (its build options, else the panel's
    INSTALL_PYTHON_REQUIREMENTS). Never on Kubernetes yet."""
    from sudoo import engines
    from sudoo.instances import store
    from sudoo.projects import build_options

    instance = str(entry.get("instance") or "")
    if store.exists(instance) and engines.kind_of(store.read_env(instance)) != engines.DOCKER:
        return False
    return bool(build_options.effective(project, str(entry.get("branch") or ""))["python_requirements"])


def _body(entry: Mapping[str, Any], fix: Mapping[str, Any]) -> str:
    commit = (entry.get("commit") or {}).get("sha") or ""
    found = ", ".join(f"{k}: `{v}`" for k, v in (fix.get("captured") or {}).items())
    return (
        f"The build of `{entry.get('branch')}` at {commit} failed: {fix['explanation']}\n\n"
        f"**{fix['title']}** ({found}).\n\n"
        "Proposed by Sudoo.sh from the build's error. Review the change before merging it; the branch it comes "
        "from is the panel's own and can be deleted after the merge."
    )


def open_pull(project: Mapping[str, Any], entry: Mapping[str, Any]) -> dict[str, Any]:
    """Open the fix of a failed build as a pull request into its branch, from the panel's own branch
    "sudoo/fix-<build>" made from the branch's newest commit (the fix computed again there). Returns {"number",
    "url", "branch"}. Raises FixError."""
    from sudoo import projects
    from sudoo.repo_guard import github as guard
    from sudoo.repos import github_app
    from sudoo.repos.github_app import GitHubError

    if not settings.build_fix_suggestions or not settings.build_fix_pull_requests:
        raise FixError("Opening fixes as pull requests is off on this panel (Settings, Projects): copy the patch.")
    if projects.no_repository(project) or not github_app.connected():
        raise FixError("This project's repository is not reached through the panel's app: copy the patch.")
    if entry.get("status") != "failed":
        raise FixError("This build did not fail: there is nothing to fix.")
    missing = missing_permissions(project)
    if missing:
        names = ", ".join(f"{k.replace('_', ' ').capitalize()}: write" for k in missing)
        raise FixError(f"The panel's app lacks {names} on this repository: copy the patch, or add the permissions.")
    repository, branch = str(project["repository"]), str(entry["branch"])
    owner = repository.partition("/")[0]
    head_branch = f"{BRANCH_PREFIX}{entry['id']}"
    try:
        token = guard.token(owner, PULL_PERMISSIONS, repository)
        head = guard.branch_head(repository, branch, token)
        if head is None:
            raise FixError(f"The branch {branch} no longer exists in the code repository.")
        fix = suggest(
            _lines(entry),
            GitHubSource(repository, head, token),
            _series(project, entry),
            _installs_requirements(project, entry),
        )
        if fix is None:
            raise FixError(
                f"The newest commit of {branch} no longer needs this fix, or it no longer applies there: build it "
                "again to see where it stands."
            )
        root = f"/repos/{repository}"
        base = github_app.request("GET", f"{root}/git/commits/{head}", bearer=token)
        tree = [{"path": f["path"], "mode": "100644", "type": "blob", "content": f["after"]} for f in fix["files"]]
        new_tree = github_app.request("POST", f"{root}/git/trees", bearer=token,
                                      body={"base_tree": base["tree"]["sha"], "tree": tree})  # fmt: skip
        commit = github_app.request("POST", f"{root}/git/commits", bearer=token, body={
            "message": f"{fix['title']}\n\nProposed by Sudoo.sh for the failed build {entry['id']}.",
            "tree": new_tree["sha"], "parents": [head],
        })  # fmt: skip
        if guard.branch_head(repository, head_branch, token) is None:
            github_app.request("POST", f"{root}/git/refs", bearer=token,
                               body={"ref": f"refs/heads/{head_branch}", "sha": commit["sha"]})  # fmt: skip
        else:  # the panel's own branch for this build: replaced by the newest proposal
            github_app.request("PATCH", f"{root}/git/refs/heads/{head_branch}", bearer=token,
                               body={"sha": commit["sha"], "force": True})  # fmt: skip
        try:
            found = github_app.request("POST", f"{root}/pulls", bearer=token, body={
                "title": fix["title"], "body": _body(entry, fix), "head": head_branch, "base": branch,
            })  # fmt: skip
        except GitHubError as error:
            if error.status != 422:
                raise
            listed = github_app.request(
                "GET", f"{root}/pulls?state=open&head={quote(owner)}:{quote(head_branch, safe='')}", bearer=token
            )
            if not listed:
                raise
            found = listed[0]
    except GitHubError as error:
        raise FixError(f"The code host refused the pull request: {error}", 502) from error
    pull = {"number": int(found["number"]), "url": str(found.get("html_url") or ""), "branch": head_branch}
    from sudoo.projects import builds

    builds.set_fix_pull(str(entry["project"]), branch, str(entry["id"]), pull)
    return pull
