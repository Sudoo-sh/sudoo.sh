"""What a change to an app needs before an instance can run it: a migration, new assets, new packages, a restart.

Frappe has no command that answers this. The rules here follow what `bench migrate` and `bench build` read, and were
checked by hand against real commits of Frappe and ERPNext (tests/frappe/commits.json).

A migration that is needed and not run leaves an instance with the wrong tables, so the answer has three values: `no`
is given only where the reason is known, and anything else is `unsure`, which callers treat as `yes`.

`read` gives the text of a file of the app as it is after the change, by its path in the repository; None when there
is no such file.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import PurePosixPath

Read = Callable[[str], str | None]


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


# ------------------------------------------------------------------ what migrate reads

RECORD_FOLDERS = frozenset(
    {
        "client_script", "custom_field", "dashboard", "dashboard_chart", "dashboard_chart_source", "dock", "doctype",
        "form_tour", "module_onboarding", "notification", "number_card", "onboarding_step", "page",
        "permission_type", "print_format", "print_style", "property_setter", "report", "server_script", "sidebar",
        "sidebar_item_type", "web_form", "web_page", "web_template", "website_theme", "workspace",
        "workspace_sidebar",
    }
)  # fmt: skip
"""Folders of standard records: <folder>/<name>/<name>.json is imported by every migration."""

FLAT_RECORD_FOLDERS = frozenset(
    {"custom", "desktop_icon", "doctype_settings_map", "fixtures", "kanban_board", "list_filter", "workspace_sidebar"}
)
"""Folders whose *.json files are imported directly."""

MIGRATE_HOOKS = frozenset({"after_migrate", "before_migrate", "flow_agents", "flow_tools", "flow_triggers"})
"""Entries of hooks.py that name functions a migration calls."""

MIGRATE_MODULES = (
    "frappe.core.doctype.installed_applications.installed_applications",
    "frappe.core.doctype.language.language",
    "frappe.core.doctype.navbar_settings.navbar_settings",
    "frappe.core.doctype.scheduled_job_type.scheduled_job_type",
    "frappe.installer",
    "frappe.migrate",
    "frappe.model.sync",
    "frappe.modules.import_file",
    "frappe.modules.patch_handler",
    "frappe.modules.utils",
    "frappe.utils.dashboard",
    "frappe.utils.fixtures",
)
"""The parts of Frappe a migration itself is made of."""

LARGE_APPS = frozenset({"frappe", "erpnext"})
"""Apps in which the search for code a migration calls stays inside the package it starts in: their shared helpers
import most of the app. In every other app all imports are followed."""

# ------------------------------------------------------------------ what a build reads

PACKAGE_FILES = frozenset({"pyproject.toml", "requirements.txt", "setup.cfg", "setup.py"})
NODE_PACKAGE_FILES = frozenset({".npmrc", "package-lock.json", "package.json", "pnpm-lock.yaml", "yarn.lock"})
FRONT_END = frozenset({".css", ".cjs", ".jsx", ".less", ".mjs", ".sass", ".scss", ".styl", ".ts", ".tsx", ".vue"})

# ------------------------------------------------------------------ what neither reads

IGNORED_FOLDERS = frozenset({".github", ".greptile", ".guard", "cypress", "playwright", "semgrep"})
TEST_FOLDERS = frozenset({"__tests__", "test", "tests"})
TEST_FILE = re.compile(r"^(test_.*\.(py|json|js)|.*\.(test|spec|cy|story)\.[a-z]+)$")
ROOT_TOOL_FILE = re.compile(r"^(\..*|[A-Z_]+(\.md)?|.*\.(md|txt|ya?ml|csv)|commitlint\.config\.js|jsconfig\.json)$")
SERVED_AT_RUN_TIME = frozenset({".html", ".jinja", ".js", ".xml"})  # templates and form scripts, outside public/

CONFLICT = re.compile(r"^(<{7}|>{7}) ", re.MULTILINE)


def needs(app: str, paths: Iterable[str], read: Read, called: Sequence[str] = ()) -> Needs:
    """What changing `paths` of `app` needs: every path added, changed or deleted, and both names of a renamed file.
    `called`: functions of this app that the hooks of other apps name for their migration (migration_hooks)."""
    result = Needs()
    reached: frozenset[str] | None = None
    for path in sorted(set(paths)):
        one = _of_path(app, path)
        if path.endswith(".py") and one.restart and one.migration is Answer.NO:
            if reached is None:
                reached = _migration_code(app, read, called)
            if path in reached:
                one |= _migrate(path, Answer.UNSURE, "a migration runs this code")
        if one.restart and CONFLICT.search(read(path) or ""):
            one |= Needs(unresolved=(path,))
        result |= one
    return result


def _migrate(path: str, answer: Answer, why: str, *, assets: bool = False, packages: bool = False) -> Needs:
    return Needs(answer, assets, packages, True, (Reason(path, answer, why),))


def _of_path(app: str, path: str) -> Needs:
    parts = PurePosixPath(path).parts
    name = parts[-1]
    if parts[0] in IGNORED_FOLDERS:
        return Needs()
    if len(parts) == 1 and name in PACKAGE_FILES:
        return _migrate(path, Answer.UNSURE, "packages or the versions this app works with", packages=True)
    if name in NODE_PACKAGE_FILES:
        return Needs(assets=True, packages=True, restart=True)
    if parts[0] == app and len(parts) > 1:
        return _in_package(path, parts[1:])
    return _beside_package(path, parts)


def _beside_package(path: str, parts: tuple[str, ...]) -> Needs:
    """A file of the repository outside the app's Python package."""
    name, suffix = parts[-1], PurePosixPath(path).suffix
    if parts[0] == "skills" and len(parts) > 2:
        return _migrate(path, Answer.YES, "skills an app ships are written to the database")
    if len(parts) == 1 and ROOT_TOOL_FILE.match(name):
        return Needs()
    if _is_test(parts):
        return Needs()
    if parts[0] == "studio" and suffix in {".json", ".js", ".ts"} and "frontend" not in parts:
        return _migrate(path, Answer.UNSURE, "may be an exported Studio app", assets=True)
    if suffix == ".md":
        return Needs()
    return Needs(assets=True, restart=True)  # sources of a front end, the realtime server, build tools


def _in_package(path: str, parts: tuple[str, ...]) -> Needs:
    """A file of the app's Python package; `parts` is its path in there."""
    name, stem, suffix = parts[-1], PurePosixPath(path).stem, PurePosixPath(path).suffix
    folders = parts[:-1]
    own_folder = bool(folders) and folders[-1] == stem  # <kind>/<name>/<name>.*, even when <name> begins with test_
    if len(parts) == 1:
        if name in {"patches.txt", "modules.txt"}:
            return _migrate(path, Answer.YES, "patches and modules are applied by a migration")
        if name == "hooks.py":
            return _migrate(path, Answer.UNSURE, "timed jobs, menu entries and migration steps are read from here")
        if name == "__init__.py":
            return _migrate(path, Answer.UNSURE, "the version of the app is recorded in the database")
    if "public" in folders:
        return Needs() if _is_test(parts) and not own_folder else Needs(assets=True, restart=True)
    if suffix == ".json":
        return _json(path, folders, stem)
    if _is_test(parts) and not own_folder:
        return Needs()
    if suffix == ".py":
        if folders and folders[0] == "patches":
            return _migrate(path, Answer.UNSURE, "a patch changed")
        return Needs(restart=True)
    if suffix == ".po" or (suffix == ".csv" and "translations" in folders):
        return Needs(assets=True, restart=True)
    if suffix == ".pot" or name == "README.md":
        return Needs()
    if parts == ("geo", "languages.csv"):
        return _migrate(path, Answer.YES, "new languages are added by a migration")
    if name.endswith(".island.js") or suffix in FRONT_END:
        return Needs(assets=True, restart=True)
    if suffix == ".js" and "page" in folders and not own_folder:
        return Needs(assets=True, restart=True)  # a part of a page may be built into it
    if suffix in SERVED_AT_RUN_TIME or suffix == ".md":
        return Needs(restart=True)
    return _migrate(path, Answer.UNSURE, "no rule for this kind of file", assets=True)


def _json(path: str, folders: tuple[str, ...], stem: str) -> Needs:
    if len(folders) >= 2 and folders[-1] == stem:
        kind = folders[-2]
        if kind in RECORD_FOLDERS or kind.endswith("_dashboard") or kind in {"dashboard chart", "number card"}:
            return _migrate(path, Answer.YES, "a standard record", assets=kind == "page")
        return _migrate(path, Answer.UNSURE, "a record another app may import")
    if _is_test((*folders, f"{stem}.json")):
        return Needs()
    if folders and folders[-1] in FLAT_RECORD_FOLDERS:
        return _migrate(path, Answer.YES, "records imported by a migration")
    return _migrate(path, Answer.UNSURE, "may be data a migration reads", assets=True)


def _is_test(parts: tuple[str, ...]) -> bool:
    return bool(TEST_FOLDERS.intersection(parts[:-1])) or bool(TEST_FILE.match(parts[-1]))


# ------------------------------------------------------------------ the code a migration calls


def migration_hooks(app: str, read: Read) -> tuple[str, ...] | None:
    """The functions (dotted names) an app's hooks.py names for a migration, of any app. None when hooks.py cannot be
    read as Python."""
    tree = _parse(read(f"{app}/hooks.py"))
    if tree is None:
        return None
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            targets: list[ast.expr] = node.targets
        elif isinstance(node, ast.AnnAssign | ast.AugAssign):
            targets = [node.target]
        else:
            continue
        if node.value and any(isinstance(t, ast.Name) and t.id in MIGRATE_HOOKS for t in targets):
            found += [n.value for n in ast.walk(node.value) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    return tuple(found)


class _Everything(frozenset[str]):
    """Every file: the answer when it cannot be known which code a migration calls."""

    def __contains__(self, item: object) -> bool:
        return True


def _migration_code(app: str, read: Read, called: Sequence[str]) -> frozenset[str]:
    """The Python files of `app` that a migration may run, by following imports from the functions it calls. Code
    reached by a name built while it runs is not found."""
    hooks = migration_hooks(app, read)
    if hooks is None:
        return _Everything()
    found: set[str] = set()
    waiting: list[tuple[str, str]] = []  # a file, and the package the search from it stays in

    def visit(dotted: str, within: str | None) -> None:
        path = _file_of(dotted, read) if dotted.split(".")[0] == app else None
        if path is None or path in found:
            return
        if within is None:
            within = "/".join(path.split("/")[:2]) if app in LARGE_APPS else app
        if path == within or path.startswith(f"{within}/"):
            found.add(path)
            waiting.append((path, within))

    for name in (*hooks, *called):
        visit(name, None)
    while waiting:
        path, within = waiting.pop()
        tree = _parse(read(path))
        if tree is None:
            return _Everything()
        for name in _imports(path, tree):
            visit(name, within)
    return frozenset(found | {p for p in (_file_of(m, read) for m in MIGRATE_MODULES if m.startswith(f"{app}.")) if p})


def _file_of(dotted: str, read: Read) -> str | None:
    """The file a dotted name is in: a module, a package, or a name inside one."""
    parts = dotted.split(".")
    for length in (len(parts), len(parts) - 1):
        base = "/".join(parts[:length])
        if length > 1:
            for path in (f"{base}.py", f"{base}/__init__.py"):
                if read(path) is not None:
                    return path
    return None


def _imports(path: str, tree: ast.Module) -> Iterable[str]:
    package = path.split("/")[:-1]
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - node.level + 1] if node.level else []
            start = ".".join([*base, *(node.module.split(".") if node.module else [])])
            yield start
            yield from (f"{start}.{alias.name}" for alias in node.names)


def _parse(text: str | None) -> ast.Module | None:
    """None when it is not Python this interpreter reads. An app without the file has none of its code."""
    try:
        return ast.parse(text or "")
    except (SyntaxError, ValueError):
        return None
