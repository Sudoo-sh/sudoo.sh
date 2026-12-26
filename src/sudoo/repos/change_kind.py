"""Which code updates are "code only": the new code runs on the database as it is, without `odoo -u`.

A seamless update (instances/seamless.py) starts the new code beside the old one and switches visitors over, so the
database must suit both versions at once. That holds when no change needs an upgrade. An update needs one when any
module it changes has a change in:

    the manifest            __manifest__.py (or __openerp__.py): dependencies, data files, version
    data files              any .xml, .csv, .yml or .sql file outside static/ (views, data, reports, security)
    security/, data/        any file in them
    migrations/, upgrades/  migration scripts run by -u only
    the models' schema      the "schema signature" of a Python file changed (schema_signature): the model classes,
                            their fields, _name, _inherit, _inherits, _table, _auto, _sql_constraints and other
                            attributes that shape tables, constraints and indexes (models.Constraint, models.Index),
                            and the init() and _auto_init() methods

Files that never need an upgrade: static/ (assets), tests/, i18n/ and i18n_extra/ (translations), documentation
(doc/, docs/, .md, .rst, .txt) and every file outside a module. Any other file in a module counts as needing an
upgrade with the detection "safe" (the default, SEAMLESS_UPGRADE_DETECTION); "strict" also counts every Python
change, whatever its signature. A link in place of a Python file, or a Python file larger than CODE_CHECK_MAX_FILE_KB,
is not read and counts as needing an upgrade. With AUTO_UPGRADE=false the panel never upgrades, so every update is code only.

A missed case is caught later: the candidate's schema check (every stored field has its column) fails the switch
and the panel falls back to the usual update.
"""

from __future__ import annotations

import ast
import os
import stat
import subprocess
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from sudoo.config import settings

Detection = Literal["safe", "strict"]

MAX_REASONS = 8
MANIFESTS = ("__manifest__.py", "__openerp__.py")
NEVER = ("static", "tests", "i18n", "i18n_extra", "doc", "docs")  # first folder inside the module
DOC_SUFFIXES = (".md", ".rst", ".txt")
DATA_SUFFIXES = (".xml", ".csv", ".yml", ".yaml", ".sql")
DATA_FOLDERS = ("security", "data")
MIGRATION_FOLDERS = ("migrations", "upgrades")
MODEL_ATTRIBUTES = frozenset(
    {
        "_name", "_inherit", "_inherits", "_table", "_auto", "_sql_constraints", "_parent_store", "_parent_name",
        "_log_access", "_abstract", "_transient", "_register", "_table_query", "_depends",
    }
)  # fmt: skip
"""Class attributes of a model that shape its table, its constraints or its indexes."""
SCHEMA_CALLS = frozenset({"Constraint", "Index", "UniqueIndex"})  # models.Constraint(...) (Odoo 18 and later)
SCHEMA_METHODS = frozenset({"init", "_auto_init", "_table_query"})
MODEL_BASES = frozenset({"Model", "TransientModel", "AbstractModel", "BaseModel"})


@dataclass(frozen=True)
class Verdict:
    """Whether an update is code only, and if not, why (at most MAX_REASONS short sentences)."""

    code_only: bool
    reasons: tuple[str, ...] = ()


# ---------------------------------------------------------------- the schema signature of a Python file


def _call_name(node: ast.AST) -> str:
    if isinstance(node, ast.Call):
        func = node.func
        if isinstance(func, ast.Attribute):
            return func.attr
        if isinstance(func, ast.Name):
            return func.id
    return ""


def _is_field(node: ast.AST) -> bool:
    """fields.Char(...), fields.Many2one(...): a call of an attribute of `fields` (or a name imported from it)."""
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id == "fields":
        return True
    return isinstance(func, ast.Name) and func.id[:1].isupper() and func.id in _FIELD_TYPES


_FIELD_TYPES = frozenset(
    {
        "Boolean", "Integer", "Float", "Monetary", "Char", "Text", "Html", "Date", "Datetime", "Binary", "Image",
        "Selection", "Reference", "Many2one", "One2many", "Many2many", "Json", "Properties", "PropertiesDefinition",
        "Many2oneReference", "Id",
    }
)  # fmt: skip


def _is_model(node: ast.ClassDef) -> bool:
    for base in node.bases:
        name = base.attr if isinstance(base, ast.Attribute) else base.id if isinstance(base, ast.Name) else ""
        if name in MODEL_BASES:
            return True
    return any(
        isinstance(item, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id in ("_name", "_inherit") for t in item.targets)
        for item in node.body
    )


def _class_signature(node: ast.ClassDef) -> tuple[str, tuple[tuple[str, str], ...]]:
    parts: list[tuple[str, str]] = []
    for item in node.body:
        targets: list[str] = []
        value: ast.AST | None = None
        if isinstance(item, ast.Assign):
            targets = [t.id for t in item.targets if isinstance(t, ast.Name)]
            value = item.value
        elif isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name) and item.value is not None:
            targets, value = [item.target.id], item.value
        elif isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef) and item.name in SCHEMA_METHODS:
            parts.append((f"def {item.name}", ast.dump(item)))
            continue
        if value is None:
            continue
        for target in targets:
            if target in MODEL_ATTRIBUTES or _is_field(value) or _call_name(value) in SCHEMA_CALLS:
                parts.append((target, ast.dump(value)))
    return node.name, tuple(sorted(parts))


def schema_signature(source: str) -> tuple[tuple[str, tuple[tuple[str, str], ...]], ...] | None:
    """What in a Python file shapes the database: every model class with its fields and schema attributes, in a form
    that compares equal when nothing of that changed (formatting and other methods do not count). () for a file
    without models; None when the file does not parse."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return None
    classes = [_class_signature(node) for node in ast.walk(tree) if isinstance(node, ast.ClassDef) and _is_model(node)]
    return tuple(sorted(classes))


# ---------------------------------------------------------------- files


def _module_of(root: Path, relative: str) -> Path | None:
    """The module folder (with a manifest) that holds `relative` under `root`, or None."""
    folder = (root / relative).parent
    while folder != root and root in folder.parents:
        if any((folder / manifest).is_file() for manifest in MANIFESTS):
            return folder
        folder = folder.parent
    return None


class NotRead(Exception):
    """A file of the code that is there and is not read: a link, no regular file, or larger than the limit."""


def read_file(root: Path, relative: str) -> str | None:
    """The text of `relative` in the code at `root`; None when it does not exist. Only a regular file of the code itself
    is read: NotRead for a link (or a file behind one), anything else that is not a file, and a file larger than
    CODE_CHECK_MAX_FILE_KB."""
    path = root / relative
    folder = path.parent
    while folder != root and root in folder.parents:
        if folder.is_symlink():
            raise NotRead
        folder = folder.parent
    limit = settings.code_check_max_file_kb * 1024
    try:
        handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as error:  # a link (ELOOP), a socket, no right to read it
        raise NotRead from error
    with open(handle, "rb") as file:
        found = os.fstat(handle).st_mode
        if stat.S_ISDIR(found):
            return None
        if not stat.S_ISREG(found):
            raise NotRead
        data = file.read(limit + 1)
    if len(data) > limit:
        raise NotRead
    return data.decode("utf-8", "replace")


def file_reason(inside: str, old: str | None, new: str | None, detection: Detection = "safe") -> str | None:
    """Why a changed file of a module (`inside`: its path inside the module) needs an upgrade, or None. `old`/`new`:
    its text before and after (None: it did not exist)."""
    parts = inside.split("/")
    name = parts[-1]
    if len(parts) == 1 and name in MANIFESTS:
        return "its manifest changed"
    if parts[0] in NEVER or (len(parts) == 1 and name.lower().endswith(DOC_SUFFIXES)):
        return None
    if parts[0] in MIGRATION_FOLDERS:
        return f"{inside}: a migration script"
    if parts[0] in DATA_FOLDERS:
        return f"{inside}: data or security"
    if name.lower().endswith(DATA_SUFFIXES):
        return f"{inside}: a data file"
    if name.endswith(".py"):
        if detection == "strict":
            return f"{inside}: Python changed"
        before = schema_signature(old) if old is not None else ()
        after = schema_signature(new) if new is not None else ()
        if before is None or after is None:
            return f"{inside}: does not parse"
        return f"{inside}: models or fields changed" if before != after else None
    if name.lower().endswith(DOC_SUFFIXES):
        return None
    return f"{inside}: a file the panel cannot judge"


def classify(
    old_root: Path,
    new_root: Path,
    changed: Iterable[str],
    *,
    detection: Detection = "safe",
    upgrade: bool = True,
    problems: Iterable[str] = (),
) -> Verdict:
    """Whether the change from `old_root` (the code running now) to `new_root` (the new code) is code only.
    `changed`: the changed files, relative to both roots (changed_files); `problems`: changes that could not be read
    (each needs an upgrade); `upgrade`: AUTO_UPGRADE (off: every update is code only, as the panel never upgrades)."""
    if not upgrade:
        return Verdict(True)
    reasons: list[str] = [f"{problem}" for problem in problems]
    for relative in sorted(set(changed)):
        module = _module_of(new_root, relative)
        root = new_root
        if module is None:
            module, root = _module_of(old_root, relative), old_root
            if module is not None and not any(
                (new_root / module.relative_to(old_root) / m).is_file() for m in MANIFESTS
            ):
                reasons.append(f"{module.name}: the module was removed")
                continue
        if module is None:
            continue  # outside every module: README, requirements, CI files
        inside = str((root / relative).relative_to(module))
        old = new = None
        try:
            if relative.endswith(".py"):  # the only files whose text counts
                old, new = read_file(old_root, relative), read_file(new_root, relative)
            reason = file_reason(inside, old, new, detection)
        except NotRead:
            if reason := file_reason(inside, None, None, "strict"):
                reason = f"{inside}: a link or a very large file, which the panel does not read"
        if reason:
            reasons.append(f"{module.name}: {reason}")
    unique = list(dict.fromkeys(reasons))
    return Verdict(not unique, tuple(unique[:MAX_REASONS]))


# ---------------------------------------------------------------- what changed, from git


def _git_lines(repo: Path, *args: str) -> list[str] | None:
    try:
        result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode:
        return None
    return [line for line in result.stdout.splitlines() if line]


def changed_files(root: Path, before: Mapping[str, str], after: Mapping[str, str]) -> tuple[list[str], list[str]]:
    """The files changed between two snapshots (gitrepo.snapshot: {path: commit} of the repository and its
    submodules), read in `root` (the new code's clone), relative to it; and the changes that could not be read (a
    submodule whose earlier commit is not in its new clone, say)."""
    files: list[str] = []
    problems: list[str] = []
    submodules = {path for path in set(before) | set(after) if path != "."}
    for path in sorted(set(before) | set(after)):
        old, new = before.get(path), after.get(path)
        if old == new:
            continue
        where = "the repository" if path == "." else f"submodule {path}"
        if not old or not new:
            problems.append(f"{where}: added or removed")
            continue
        lines = _git_lines(root / path, "diff", "--name-only", "--no-renames", old, new, "--")
        if lines is None:
            problems.append(f"{where}: its changes could not be read")
            continue
        prefix = "" if path == "." else f"{path}/"
        files += [prefix + line for line in lines if prefix + line not in submodules]
    return sorted(set(files)), problems
