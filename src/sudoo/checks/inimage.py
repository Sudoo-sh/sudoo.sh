"""The checks that need no tool: copied into the checks image (checks/image/Dockerfile) and run there, on a read-only
copy of the branch's code, never in the panel. Standard library only, so the image needs nothing else for them.

    python3 inimage.py module --code /code --series 19.0 [--known /input/modules.txt]
    python3 inimage.py debug --code /code
    python3 inimage.py secrets --code /code

"module": every Odoo module of the repository (a folder with __manifest__.py, or __openerp__.py in old versions):
the manifest is a dictionary of plain values, its version starts with the branch's series ("19.0" or "19.0.x"),
a license is set, the data and demo files it lists exist inside the module, each dependency is a module of the
repository or of Odoo (`--known`: Odoo's module names, one per line; without it dependencies are not checked), every
XML file is well-formed and every translation file (.po, .pot) parses.

"debug": debugger leftovers in any Python file (import pdb / ipdb / pudb, set_trace(), breakpoint()) and print()
in the models (models/ folders; scripts may print).

"secrets": what detect-secrets finds (the file, the line and the kind of secret; never the value).

Each problem is one line "path[:line]: sentence"; the last line counts them. Exit code 0 without a problem, 1 with.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ElementTree
from collections.abc import Iterator, Sequence
from pathlib import Path

MANIFESTS = ("__manifest__.py", "__openerp__.py")
SKIPPED = ("node_modules", "__pycache__")
DEBUGGERS = ("pdb", "ipdb", "pudb")
_PO_KEYWORD = re.compile(r'^(msgctxt|msgid|msgid_plural|msgstr|msgstr\[\d+\])\s+(".*)$')


def _folders(code: Path) -> Iterator[tuple[Path, list[str]]]:
    """Every folder under `code` with its file names, hidden folders and SKIPPED left out; symbolic links are never
    followed."""
    for root, dirs, files in os.walk(code):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in SKIPPED)
        yield Path(root), sorted(files)


def _relative(path: Path, code: Path) -> str:
    return path.relative_to(code).as_posix()


# ---------------------------------------------------------------- modules


def modules(code: Path) -> dict[str, tuple[Path, str]]:
    """{module name: (its folder, its manifest's file name)}."""
    found: dict[str, tuple[Path, str]] = {}
    for folder, files in _folders(code):
        manifest = next((m for m in MANIFESTS if m in files), None)
        if manifest and folder != code:
            found[folder.name] = (folder, manifest)
    return found


def _manifest(path: Path) -> dict[str, object] | None:
    try:
        value = ast.literal_eval(path.read_text(encoding="utf-8", errors="replace"))
    except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
        return None
    return value if isinstance(value, dict) else None


def _inside(folder: Path, listed: str) -> bool:
    return ".." not in Path(listed).parts and not listed.startswith("/")


def _manifest_findings(
    code: Path, folder: Path, manifest: str, series: str, repository: set[str], known: set[str] | None
) -> list[str]:
    where = f"{_relative(folder / manifest, code)}: "
    values = _manifest(folder / manifest)
    if values is None:
        return [where + "the manifest is not a Python dictionary of plain values."]
    found: list[str] = []
    version = values.get("version")
    if not version:
        found.append(where + "no version is set.")
    elif str(version) != series and not str(version).startswith(series + "."):
        found.append(where + f"the version {version} does not start with {series}.")
    if not values.get("license"):
        found.append(where + "no license is set.")
    for key in ("data", "demo"):
        listed = values.get(key) or []
        for item in listed if isinstance(listed, list) else []:
            item = str(item)
            if not _inside(folder, item):
                found.append(where + f"the {key} file {item} is outside the module.")
            elif not (folder / item).is_file():
                found.append(where + f"the {key} file {item} does not exist.")
    if known is not None:
        depends = values.get("depends") or []
        for dependency in depends if isinstance(depends, list) else []:
            if str(dependency) not in repository and str(dependency) not in known:
                found.append(where + f"the dependency {dependency} is neither in the repository nor in Odoo.")
    return found


def po_problems(text: str) -> list[str]:
    """The problems of a translation file (.po, .pot) as "line: sentence"."""
    found: list[str] = []
    current = ""  # the keyword of the entry being read
    open_msgid = 0  # the line of a msgid still waiting for its msgstr

    def quoted(value: str) -> bool:
        if not (len(value) >= 2 and value.startswith('"') and value.endswith('"')):
            return False
        body = value[1:-1]
        return re.fullmatch(r'(?:[^"\\]|\\.)*', body) is not None

    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = _PO_KEYWORD.match(line)
        if match:
            keyword, value = match[1], match[2].strip()
            if not quoted(value):
                found.append(f"{number}: a quoted text is not closed.")
            if keyword == "msgid":
                if open_msgid:
                    found.append(f"{open_msgid}: the msgid has no msgstr.")
                open_msgid = number
            elif keyword.startswith("msgstr"):
                open_msgid = 0
            current = keyword
        elif line.startswith('"'):
            if not current:
                found.append(f"{number}: a quoted text follows no msgid or msgstr.")
            elif not quoted(line):
                found.append(f"{number}: a quoted text is not closed.")
        else:
            found.append(f"{number}: this line is not part of a translation file.")
    if open_msgid:
        found.append(f"{open_msgid}: the msgid has no msgstr.")
    return found


def _file_findings(code: Path, folder: Path) -> list[str]:
    found: list[str] = []
    for inner, files in _folders(folder):
        for name in files:
            path = inner / name
            if name.endswith(".xml"):
                try:
                    ElementTree.parse(path)  # noqa: S314 - the checks container only, never the panel
                except ElementTree.ParseError as error:
                    found.append(f"{_relative(path, code)}: the XML is not well-formed ({error}).")
            elif name.endswith((".po", ".pot")):
                text = path.read_text(encoding="utf-8", errors="replace")
                found += [f"{_relative(path, code)}:{problem}" for problem in po_problems(text)]
    return found


def module_findings(code: Path, series: str, known: set[str] | None) -> list[str]:
    """Every module problem of the repository at `code` (see the module's text)."""
    found_modules = modules(code)
    repository = set(found_modules)
    found: list[str] = []
    for _, (folder, manifest) in sorted(found_modules.items(), key=lambda item: str(item[1][0])):
        found += _manifest_findings(code, folder, manifest, series, repository, known)
        found += _file_findings(code, folder)
    return found


# ---------------------------------------------------------------- debug leftovers


def _debug_in(tree: ast.AST, in_models: bool) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found += [(node.lineno, f"import {a.name} (a debugger).") for a in node.names if a.name in DEBUGGERS]
        elif isinstance(node, ast.ImportFrom) and node.module in DEBUGGERS:
            found.append((node.lineno, f"from {node.module} import (a debugger)."))
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id == "breakpoint":
                found.append((node.lineno, "breakpoint() (a debugger)."))
            elif isinstance(func, ast.Name) and func.id == "print" and in_models:
                found.append((node.lineno, "print() in a model (use the logger)."))
            elif (
                isinstance(func, ast.Attribute)
                and func.attr == "set_trace"
                and isinstance(func.value, ast.Name)
                and func.value.id in DEBUGGERS
            ):
                found.append((node.lineno, f"{func.value.id}.set_trace() (a debugger)."))
    return sorted(found)


def debug_findings(code: Path) -> list[str]:
    """Debugger leftovers and print() in models (see the module's text)."""
    found: list[str] = []
    for folder, files in _folders(code):
        in_models = "models" in folder.relative_to(code).parts
        for name in files:
            if not name.endswith(".py"):
                continue
            path = folder / name
            try:
                tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
            except (SyntaxError, ValueError, RecursionError, MemoryError):
                continue  # the lint check reports files that do not parse
            found += [f"{_relative(path, code)}:{line}: {text}" for line, text in _debug_in(tree, in_models)]
    return found


# ---------------------------------------------------------------- secrets


# named for what it reports (where a credential is exposed: file, line, kind), never the value itself
def exposure_findings(code: Path) -> list[str]:
    """Secrets committed to the repository, as detect-secrets finds them: the file, the line and the kind, never the
    value."""
    done = subprocess.run(  # noqa: S603 - a fixed command in the checks container
        ["detect-secrets", "scan", "--all-files", "."], cwd=code, capture_output=True, text=True, check=False
    )
    try:
        results = json.loads(done.stdout)["results"] if done.returncode == 0 else None
    except (ValueError, KeyError, TypeError):
        results = None
    if not isinstance(results, dict):
        last = (done.stderr or done.stdout or "no message").strip().splitlines()[-1:] or ["no message"]
        return [f"The secret scanner could not run: {last[0][:200]}"]
    found: list[tuple[str, int, str]] = []
    for path, items in results.items():
        for item in items if isinstance(items, list) else []:
            found.append((str(path), int(item.get("line_number") or 0), str(item.get("type") or "A secret")))
    return [f"{path}:{line}: {kind} (a secret committed to the repository)." for path, line, kind in sorted(found)]


# ---------------------------------------------------------------- the command line


def _known(path: str | None) -> set[str] | None:
    if not path:
        return None
    try:
        return {line.strip() for line in Path(path).read_text().splitlines() if line.strip()}
    except OSError:
        return None


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="inimage.py")
    parser.add_argument("check", choices=("module", "debug", "secrets"))
    parser.add_argument("--code", default="/code")
    parser.add_argument("--series", default="")
    parser.add_argument("--known", default=None)
    args = parser.parse_args(argv)
    code = Path(args.code)
    if args.check == "module":
        found = module_findings(code, args.series, _known(args.known))
    elif args.check == "secrets":
        found = exposure_findings(code)
    else:
        found = debug_findings(code)
    for line in found:
        print(line)
    count = len(found)
    print(f"{count} problem{'' if count == 1 else 's'} found." if count else "No problem found.")
    return 1 if found else 0


if __name__ == "__main__":  # pragma: no cover - the image's entry
    sys.exit(main())
