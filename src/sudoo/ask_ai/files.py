"""The files of a branch a failure helper may read: the project's own repository at one commit, read from the panel's
copy of it (repos/mirror.py), never from an instance's folder.

Files that usually hold secrets are left out as if they did not exist (hidden). In every other file, text that looks
like a key or a password is hidden before the plugin gets it (mask): a quoted value everywhere, an unquoted one in
configuration, shell and text files, where it cannot be a piece of code. Submodules and Odoo's own source are other
repositories: not included. Nothing here writes, runs or checks out anything.
"""

from __future__ import annotations

import fnmatch
import threading
import time
from pathlib import Path
from typing import Any

from sudoo_plugin_sdk import ServiceError
from sudoo_plugin_sdk.plugins import FileEntry, FileMatch, FileText

from sudoo.explain import scrub
from sudoo.instances import logs
from sudoo.repos import mirror

LIST_MAX, READ_MAX, SEARCH_MAX = 500, 400, 100
LINE_MAX = 500
FILE_MAX = 1_000_000  # characters: a larger file (data, a minified library) is not read
SEARCH_FILES = 3000
MASK_SEARCH_SECONDS = 10.0
"""Longest time one search may take to hide the secrets of the files it reads for the first time; one file has
scrub.SECONDS. The matching itself has logs.PATTERN_ENTRY_SECONDS a line and logs.PATTERN_REQUEST_SECONDS a search."""
_SECRET_NAMES = (
    ".env*", "*.env", "*.pem", "*.key", "*.p12", "*.pfx", "*.jks", "*.keystore", "id_rsa*", "id_dsa*", "id_ecdsa*",
    "id_ed25519*", "*credential*", "*secret*", ".netrc", "_netrc", ".pgpass", ".htpasswd", ".npmrc", ".pypirc",
    "odoo.conf", ".odoorc", ".git", ".git-credentials", ".ssh", ".aws",
)  # fmt: skip
_BINARY = (
    ".png", ".jpg", ".jpeg", ".gif", ".ico", ".webp", ".pdf", ".zip", ".gz", ".tar", ".woff", ".woff2", ".ttf", ".eot",
    ".otf", ".mp3", ".mp4", ".xlsx", ".docx", ".pyc", ".so", ".mo", ".min.js", ".min.css",
)  # fmt: skip
_NAMED = scrub._Bounded(
    r"(?i)((?:pass(?:word|wd|phrase)?|pwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key)[\w.-]*"
    r"[\"']?\s*[:=]\s*)([\"'])(?=[^\"'\n]{4})[^\"'\n]*\2"
)

_WORD = (
    r"(?:pass(?:word|wd|phrase)|(?<!by|com)pass(?![a-z])|pwd|secret|token(?!iz)|credential|api[_-]?key|"
    r"access[_-]?key|private[_-]?key)[\w.-]*[\"']?"
)
_REST = (  # the rest of a line, unless it only says where the value is kept, or that there is none
    r"(?![\"']?(?:\$\{\{[^\n]*\}\}|\$\{\w+\}|(?-i:\$[A-Z_][A-Z0-9_]*)|\{\{[^\n]*\}\}|<[\w -]+>|\*[\w-]+|true|false|"
    r"null|none|yes|no|enabled|disabled|[|>][-+0-9]*|[#;](?:[ \t][^\n]*)?)[\"']?[ \t]*(?:[,}\]#;][^\n]*)?$)"
    r"(?=\S)[^\n]{4,}"
)
_WORD_ALONE = r"(?![\"'`$(\[{<])[^\s;|&()]{4,}+(?!\()"  # one word that is no variable, call or quoted text
_IN_CONFIG = tuple(
    scrub._Bounded(rf"(?im)({before}){_REST}")
    for before in (
        rf"{_WORD}(?:[ \t]*=[ \t]*|[ \t]*:[ \t]+)",
        rf"^[ \t]*(?:-[ \t]+)?[\w.-]*{_WORD}:",
        rf"^[ \t]*(?:-[ \t]+)?name:[ \t]*[\"']?[\w.-]*{_WORD}[ \t]*\n[ \t]*value:[ \t]*",  # a container's variables
    )
)
_IN_TEXT = (
    scrub._Bounded(rf"(?i)(?<![(,][ \t]*[\w.-]*)({_WORD}=){_WORD_ALONE}"),
    scrub._Bounded(
        rf"(?im)^([ \t>*$-]*(?:(?:export|env|arg|set)[ \t]+)?[\w.-]*{_WORD}[ \t]*[:=][ \t]*){_WORD_ALONE}(?=[ \t]*$)"
    ),
)
_BLOCK = scrub._Bounded(rf"(?i)([ \t]*(?:-[ \t]+)*)[\"']?[\w.-]*{_WORD}[ \t]*:[ \t]*[|>][-+0-9]*[ \t]*(?:#.*)?$")
_SAMPLES = (".example", ".sample", ".template", ".tmpl", ".dist", ".default", ".j2", ".in", ".bak", ".local")
_CONFIG_FILES = (
    ".yaml",
    ".yml",
    ".ini",
    ".cfg",
    ".conf",
    ".cnf",
    ".env",
    ".properties",
    ".toml",
    ".tfvars",
    ".service",
)
_TEXT_FILES = (".md", ".rst", ".txt", ".sh", ".bash", ".zsh", ".fish", ".mk")


def _kind(path: str) -> str:
    """How a file writes an unquoted value: "config", "text" (shell, documentation), or "" (code: not at all)."""
    name = path.rsplit("/", 1)[-1].lower()
    while name.endswith(_SAMPLES):
        name = name.rsplit(".", 1)[0]
    if name == "env" or name.endswith(_CONFIG_FILES):
        return "config"
    return "text" if name and ("." not in name or name.endswith(_TEXT_FILES) or name.startswith("dockerfile.")) else ""


def _hide_blocks(text: str) -> str:
    """`text` with the lines below `password: |` hidden: a YAML text block, which ends where the indentation does."""
    lines, inside = text.split("\n"), None
    for number, line in enumerate(lines):
        depth = len(line) - len(line.lstrip())
        if inside is not None and (not line.strip() or depth > inside):
            lines[number] = line[:depth] + (scrub.HIDDEN if line.strip() else "")
            continue
        found = _BLOCK.match(line) if "|" in line or ">" in line else None
        inside = None if found is None else len(found.group(1))
    return "\n".join(lines)


def hidden(path: str) -> bool:
    """Whether a file may hold secrets: its own name or a folder's matches one of the patterns."""
    return any(fnmatch.fnmatchcase(part.lower(), name) for part in path.split("/") for name in _SECRET_NAMES)


def mask(text: str, path: str = "") -> str:
    """`text` with keys and passwords hidden, and every line in its place. `path`: the file it is, whose kind says
    whether a value without quotes is hidden too. Call it inside scrub.bounded."""
    text = scrub._PEM.sub(lambda m: scrub.HIDDEN + "\n" * m.group(0).count("\n"), text)
    text = scrub._JWT.sub(scrub.HIDDEN, text)
    text = scrub._KNOWN.sub(scrub.HIDDEN, text)
    text = scrub._USERINFO.sub(lambda m: f"{m.group(1)}{scrub.HIDDEN}@", text)
    text = _NAMED.sub(lambda m: f"{m.group(1)}{m.group(2)}{scrub.HIDDEN}{m.group(2)}", text)
    kind = _kind(path)
    if kind == "config":
        text = _hide_blocks(text)
    for pattern in {"config": _IN_CONFIG, "text": _IN_TEXT}.get(kind, ()):
        text = pattern.sub(lambda m: f"{m.group(1)}{scrub.HIDDEN}", text)
    return text


def _refused(detail: str, status: int = 404) -> ServiceError:
    return ServiceError(status, {400: "Not valid", 403: "Not allowed"}.get(status, "Not found"), detail)


class Files:
    """The files at commit `sha` of the copy at `copy`. The limits on the number of calls are the run's (run.py)."""

    def __init__(self, copy: Path, sha: str) -> None:
        self._copy, self._sha = copy, sha
        self._lock = threading.Lock()
        self._paths: list[str] | None = None
        self._texts: dict[str, list[str] | None] = {}  # None: not a text file, or too large

    def paths(self) -> list[str]:
        """Every file that may be read."""
        with self._lock:
            if self._paths is None:
                try:
                    found = mirror.files_at(self._copy, self._sha)
                except mirror.GitError:
                    raise _refused("The files of this branch cannot be read now.", 503) from None
                self._paths = [path for path in found if not hidden(path)]
            return self._paths

    @staticmethod
    def _clean(path: Any) -> str:
        if not isinstance(path, str) or len(path) > 1000 or "\\" in path or "\0" in path:
            raise _refused("This path is not valid.", 400)
        parts = [part for part in path.split("/") if part not in ("", ".")]
        if path.startswith("/") or ".." in parts:
            raise _refused("This path is outside the repository.", 403)
        return "/".join(parts)

    def _load(self, paths: list[str], seconds: float = scrub.SECONDS) -> None:
        """Read `paths`, with their secrets hidden. A file that cannot be masked in time is not shown at all."""
        with self._lock:
            missing = [path for path in paths if path not in self._texts]
            if not missing:
                return
            try:
                oids = mirror._object_ids(self._copy, self._sha, missing)
                wanted = list(dict.fromkeys(oids.values()))
                mirror.prefetch(self._copy, wanted)
                texts = mirror.contents(self._copy, wanted)
            except mirror.GitError:
                raise _refused("The files of this branch cannot be read now.", 503) from None
            until = time.monotonic() + seconds
            for path in missing:
                if time.monotonic() > until:  # what was read is kept: the same search again goes on from here
                    raise _refused("Reading these files takes too long: search in one folder.", 400)
                text = texts.get(oids.get(path, ""))
                self._texts[path] = None
                if text is None or "\0" in text or len(text) > FILE_MAX:
                    continue
                try:
                    with scrub.bounded(scrub.SECONDS):
                        self._texts[path] = [line[:LINE_MAX] for line in mask(text, path).splitlines()]
                except TimeoutError:
                    continue

    def list(self, path: str = "") -> list[FileEntry]:
        folder = self._clean(path)
        start = f"{folder}/" if folder else ""
        found: dict[str, FileEntry] = {}
        for file in self.paths():
            if file.startswith(start):
                name, _, below = file[len(start) :].partition("/")
                found.setdefault(name, FileEntry(start + name, "folder" if below else "file"))
        if folder and not found:
            raise _refused("There is no such folder.")
        return [found[name] for name in sorted(found)][:LIST_MAX]

    def read(self, path: str, start: int = 1, lines: int = 200) -> FileText:
        file = self._clean(path)
        if not isinstance(start, int) or not isinstance(lines, int):
            raise _refused("Give whole numbers of lines.", 400)
        if file not in self.paths():
            raise _refused("There is no such file.")
        self._load([file])
        text = self._texts[file]
        if text is None:
            raise _refused("This file is not text, or is too large to read.", 400)
        first = max(1, start)
        return FileText(file, first, tuple(text[first - 1 : first - 1 + max(1, min(lines, READ_MAX))]), len(text))

    def search(self, text: str, path: str = "", regex: bool = False, max_results: int = 50) -> tuple[FileMatch, ...]:
        where = self._clean(path)
        if not isinstance(text, str) or not text.strip() or len(text) > logs.MAX_QUERY:
            raise _refused(f"Search for 1 to {logs.MAX_QUERY} characters.", 400)
        try:
            pattern = logs.compile_pattern(text) if regex else None
        except ValueError as error:
            raise _refused(str(error), 400) from None
        files = [
            file
            for file in self.paths()
            if (not where or file == where or file.startswith(where + "/")) and not file.lower().endswith(_BINARY)
        ]
        if len(files) > SEARCH_FILES:
            raise _refused(f"More than {SEARCH_FILES} files: search in one folder.", 400)
        self._load(files, MASK_SEARCH_SECONDS)
        most = max(1, min(int(max_results), SEARCH_MAX))
        found: list[FileMatch] = []
        needle = text.lower()
        until = time.monotonic() + logs.PATTERN_REQUEST_SECONDS
        for file in files:
            for number, line in enumerate(self._texts[file] or [], 1):
                try:
                    if time.monotonic() > until:
                        raise TimeoutError
                    hit = (
                        pattern.search(line, timeout=logs.PATTERN_ENTRY_SECONDS, concurrent=True)
                        if pattern
                        else needle in line.lower()
                    )
                except TimeoutError:
                    raise _refused("This search takes too long. Simplify it, or search in one folder.", 400) from None
                if hit:
                    found.append(FileMatch(file, number, line))
                    if len(found) >= most:
                        return tuple(found)
        return tuple(found)
