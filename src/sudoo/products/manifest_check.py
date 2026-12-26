"""Checks of a product's version branch: its manifest (sudoo-product.yaml), its images, its modules and its
dependencies. A "Checked" status comes from here, on the panel (products/catalog.py) and in the product checker's
command line alike.

This module stands alone on purpose: the Python standard library, PyYAML, the JSON Schema next to it
(schema/sudoo-product.schema.json) and the lists of standard Odoo apps (odoo_apps/<version>.txt, copied from the
sudoo-cli command line, which makes them from the official odoo:<version> images), nothing of the panel. A tool can
copy them, or run this one directly:

    python manifest_check.py <folder of a checked-out version branch> [--branch 19.0] [--version 19.0] [--json]

check_branch() returns {"status": "passed" | "warning" | "failed", "checks": [{"id", "level", "message"}],
"manifest": {...} | None}: an "error" check fails the branch, a "warning" only warns. The manifest is validated
against the JSON Schema by a small interpreter of the keywords the schema uses (validate), so the schema stays the
one description of the format.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import struct
import sys
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

MANIFEST = "sudoo-product.yaml"
SCHEMA_PATH = Path(__file__).resolve().parent / "schema" / "sudoo-product.schema.json"
LOGO_MIN = 128
BANNER_MIN = (1600, 400)
IMAGE_MAX = 5 * 2**20
TEXT_MAX = 512 * 1024

Check = dict[str, str]


def schema() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(SCHEMA_PATH.read_text())
    return loaded


# ---------------------------------------------------------------- the JSON Schema, as far as the manifest uses it

_TYPES: dict[str, tuple[type, ...]] = {
    "object": (dict,),
    "array": (list,),
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
}


def _resolve(node: Mapping[str, Any], root: Mapping[str, Any]) -> Mapping[str, Any]:
    ref = node.get("$ref")
    if not ref:
        return node
    found: Any = root
    for part in str(ref).removeprefix("#/").split("/"):
        found = found[part]
    return {**found, **{k: v for k, v in node.items() if k != "$ref"}}


def validate(value: Any, node: Mapping[str, Any] | None = None, where: str = "", root: Any = None) -> list[str]:
    """The ways `value` breaks the schema (the manifest's, by default): ["<where>: <what>"], empty when it fits."""
    root = root if root is not None else schema()
    node = _resolve(node if node is not None else root, root)
    at = where or "manifest"
    problems: list[str] = []
    kind = node.get("type")
    if kind:
        wanted = _TYPES[kind]
        if not isinstance(value, wanted) or (kind in ("integer", "number") and isinstance(value, bool)):
            return [f"{at}: must be {'an' if kind[0] in 'aeiou' else 'a'} {kind}"]
    if "const" in node and value != node["const"]:
        problems.append(f"{at}: must be {json.dumps(node['const'])}")
    if "enum" in node and value not in node["enum"]:
        problems.append(f"{at}: must be one of {', '.join(map(str, node['enum']))}")
    if isinstance(value, str):
        if len(value) < node.get("minLength", 0):
            problems.append(f"{at}: must not be empty" if node.get("minLength") == 1 else f"{at}: too short")
        if "maxLength" in node and len(value) > node["maxLength"]:
            problems.append(f"{at}: at most {node['maxLength']} characters")
        if "pattern" in node and not re.search(node["pattern"], value):
            problems.append(f"{at}: {value[:60]!r} is not in the expected form")
    if isinstance(value, list):
        if len(value) < node.get("minItems", 0):
            problems.append(f"{at}: needs at least {node['minItems']} item(s)")
        if "maxItems" in node and len(value) > node["maxItems"]:
            problems.append(f"{at}: at most {node['maxItems']} items")
        if node.get("uniqueItems") and len({json.dumps(v, sort_keys=True) for v in value}) != len(value):
            problems.append(f"{at}: items must not repeat")
        if "items" in node:
            for index, item in enumerate(value):
                problems += validate(item, node["items"], f"{at}[{index}]", root)
    if isinstance(value, dict):
        for key in node.get("required", []):
            if key not in value:
                problems.append(f"{at}: {key} is required")
        if len(value) < node.get("minProperties", 0):
            problems.append(f"{at}: needs at least {node['minProperties']} entry(ies)")
        properties = node.get("properties", {})
        extra = node.get("additionalProperties", True)
        for key, item in value.items():
            here = f"{where}.{key}" if where else str(key)
            if "propertyNames" in node:
                problems += [p.replace(f"{here}:", f"{here} (name):") for p in validate(key, node["propertyNames"],
                                                                                         here, root)]  # fmt: skip
            if key in properties:
                problems += validate(item, properties[key], here, root)
            elif extra is False:
                problems.append(f"{here}: unknown field")
            elif isinstance(extra, dict):
                problems += validate(item, extra, here, root)
    return problems


# ---------------------------------------------------------------- images


def image_size(data: bytes) -> tuple[str, int, int] | None:
    """(kind, width, height) of a PNG, JPEG or WebP image, ("svg", 0, 0) for SVG, or None for anything else."""
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
        width, height = struct.unpack(">II", data[16:24])
        return "png", width, height
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP" and len(data) >= 30:
        chunk = data[12:16]
        if chunk == b"VP8X":
            return "webp", 1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little")
        if chunk == b"VP8L":
            bits = int.from_bytes(data[21:25], "little")
            return "webp", (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
        if chunk == b"VP8 ":
            width, height = struct.unpack("<HH", data[26:30])
            return "webp", width & 0x3FFF, height & 0x3FFF
    if data.startswith(b"\xff\xd8"):
        index = 2
        while index + 9 < len(data):
            if data[index] != 0xFF:
                index += 1
                continue
            marker = data[index + 1]
            length = int.from_bytes(data[index + 2 : index + 4], "big")
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                height, width = struct.unpack(">HH", data[index + 5 : index + 9])
                return "jpeg", width, height
            index += 2 + length
        return "jpeg", 0, 0
    head = data[:512].lstrip().lower()
    if head.startswith((b"<svg", b"<?xml")) and b"<svg" in data[:4096].lower():
        return "svg", 0, 0
    return None


SVG_UNSAFE = re.compile(
    rb"<\s*(?:[^\s<>/:]{1,100}:)?(?:script|foreignobject|form|input|button|iframe|object|embed)\b"
    rb"|\son[a-z]+\s*=|javascript:|href\s*=\s*(?:[\"']\s*)?(?!#)[a-z]+:"
    rb"|&#|@import|url\(\s*(?:[\"']\s*)?(?!#)[a-z]+:",
    re.I,
)
"""What an SVG must not hold: a script, a foreignObject, a form or a frame (also under a namespace's prefix, as
<svg:script>), an event handler, a link or a url() to another place, a
numeric character reference (it can spell "javascript:" or hide a scheme from the checks above) or an @import."""


def _image(root: Path, path: str, what: str, kinds: Iterable[str], checks: list[Check],
           minimum: tuple[int, int] = (0, 0), square: bool = False) -> None:  # fmt: skip
    found = _inside(root, path)
    if found is None or not found.is_file():
        checks.append(_check(f"{what}", "error", f"The {what} {path} is not in the branch."))
        return
    data = found.read_bytes()[: IMAGE_MAX + 1]
    if len(data) > IMAGE_MAX:
        checks.append(_check(what, "error", f"The {what} {path} is larger than {IMAGE_MAX // 2**20} MB."))
        return
    size = image_size(data)
    allowed = list(kinds)
    if size is None or size[0] not in allowed:
        checks.append(
            _check(what, "error", f"The {what} {path} is not a {' or '.join(k.upper() for k in allowed)} image.")
        )
        return
    kind, width, height = size
    if kind == "svg":
        if SVG_UNSAFE.search(data):
            checks.append(
                _check(what, "error", f"The {what} {path} has scripts or outside links; they are not allowed.")
            )
            return
    elif width < minimum[0] or height < minimum[1]:
        checks.append(_check(what, "error", f"The {what} {path} is {width} x {height}; at least {minimum[0]} x "
                             f"{minimum[1]} is needed."))  # fmt: skip
        return
    elif square and width != height:
        checks.append(_check(what, "warning", f"The {what} {path} is {width} x {height}; a square image looks best."))
        return
    checks.append(_check(what, "ok", f"The {what} {path} is a {kind.upper()} image" +
                         (f" of {width} x {height}." if width else ".")))  # fmt: skip


# ---------------------------------------------------------------- the branch


def _check(check_id: str, level: str, message: str) -> Check:
    return {"id": check_id, "level": level, "message": message}


def _inside(root: Path, path: str) -> Path | None:
    """`path` of the branch, never outside it (no "..", no links leaving it)."""
    try:
        found = (root / path).resolve()
        return found if found.is_relative_to(root.resolve()) else None
    except (OSError, ValueError):
        return None


def text_of(root: Path, path: str) -> str | None:
    """The first TEXT_MAX characters of a file of the branch; None when it has no such file (a link that leaves the
    branch is none)."""
    found = _inside(root, path)
    if found is None or not found.is_file():
        return None
    with found.open(encoding="utf-8") as file:
        return file.read(TEXT_MAX)


def load(text: str) -> Any:
    """The manifest's content (YAML, of which JSON is a part). Raises ValueError with a sentence."""
    import yaml  # only here: reading the manifest is the one use of YAML

    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise ValueError(f"{MANIFEST} is not valid YAML: {str(error).splitlines()[0]}") from None


def module_manifest(folder: Path) -> dict[str, Any] | None:
    """An Odoo module's __manifest__.py, read as data (never run), or None."""
    try:
        found = ast.literal_eval(text_of(folder, "__manifest__.py") or "")
    except (OSError, ValueError, SyntaxError, MemoryError, RecursionError):
        return None
    return found if isinstance(found, dict) else None


def check_branch(
    root: Path,
    branch: str = "",
    version: str = "",
    known_products: Iterable[str] | None = None,
    slug: str = "",
    described: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Check the checked-out branch at `root`: the manifest (and that it names this `branch` for `version`, when
    given), the images, the modules, the changelog and starter data files, and the dependencies (other products
    among `known_products`, when given; Odoo apps against the modules' own manifests).

    `described`: what someone entered for a product defined by hand ({"modules", "path", "depends"}). A branch
    without a manifest is then only a warning, and the same checks run on what was entered (the command line has no
    such product: there a missing manifest fails)."""
    checks: list[Check] = []
    found = _inside(root, MANIFEST)
    there = found is not None and found.is_file()
    if not there and described is not None:
        checks.append(_check("manifest", "warning", f"The branch has no {MANIFEST}; the product was defined by hand, "
                             "so what was entered is checked instead."))  # fmt: skip
        entered = {
            "schema": 1,
            "slug": slug,
            "modules": list(described.get("modules") or []),
            "path": described.get("path") or "",
            "versions": {version: branch} if version else {},
            "depends": dict(described.get("depends") or {}),
        }
        return _result(checks + _branch_checks(root, entered, branch, version, known_products), None)
    if not there:
        checks.append(_check("manifest", "error", f"The branch has no {MANIFEST} at its top level."))
        return _result(checks, None)
    try:
        manifest = load(text_of(root, MANIFEST) or "")
    except (ValueError, UnicodeDecodeError) as error:
        checks.append(_check("manifest", "error", str(error)))
        return _result(checks, None)
    problems = validate(manifest)
    if problems:
        for problem in problems[:20]:
            checks.append(_check("manifest", "error", problem))
        return _result(checks, manifest if isinstance(manifest, dict) else None)
    checks.append(_check("manifest", "ok", f"{MANIFEST} follows the format (schema {manifest['schema']})."))
    if slug and manifest["slug"] != slug:
        checks.append(_check("slug", "error", f"The manifest's slug is {manifest['slug']}, the product's is {slug}."))

    checks += _branch_checks(root, manifest, branch, version, known_products, images=True)
    return _result(checks, manifest)


def _branch_checks(
    root: Path, manifest: dict[str, Any], branch: str, version: str, known_products: Iterable[str] | None,
    images: bool = False,
) -> list[Check]:  # fmt: skip
    """The checks of a branch against a manifest that follows the format (or what was entered by hand)."""
    checks: list[Check] = []
    versions: dict[str, str] = manifest["versions"]
    if version:
        if version not in versions:
            checks.append(_check("versions", "error", f"The manifest does not list Odoo {version}."))
        elif branch and versions[version] != branch:
            checks.append(_check("versions", "error", f"The manifest maps Odoo {version} to branch "
                                 f"{versions[version]}, but this is branch {branch}."))  # fmt: skip
        else:
            checks.append(_check("versions", "ok", f"Odoo {version} is this branch ({versions[version]})."))
    elif branch and branch not in versions.values():
        checks.append(_check("versions", "warning", f"No Odoo version of the manifest names branch {branch}."))

    if images and manifest.get("logo"):
        _image(root, manifest["logo"], "logo", ("png", "svg"), checks, (LOGO_MIN, LOGO_MIN), square=True)
    elif images:
        checks.append(_check("logo", "warning", "The manifest names no logo."))
    if images and manifest.get("banner"):
        _image(root, manifest["banner"], "banner", ("png", "jpeg", "webp"), checks, BANNER_MIN)
    elif images:
        checks.append(_check("banner", "warning", "The manifest names no banner."))
    for index, path in enumerate(manifest.get("screenshots") or []):
        _image(root, path, f"screenshot {index + 1}", ("png", "jpeg", "webp"), checks)

    folder = _inside(root, manifest.get("path") or ".")
    found: dict[str, dict[str, Any]] = {}
    missing: list[str] = []
    for module in manifest["modules"]:
        data = module_manifest(folder / module) if folder is not None else None
        if data is None:
            missing.append(module)
        else:
            found[module] = data
    if missing:
        where = f" in {manifest['path']}" if manifest.get("path") else ""
        checks.append(_check("modules", "error", f"Modules missing from the branch{where}: {', '.join(missing)}."))
    else:
        checks.append(_check("modules", "ok", f"All {len(found)} module(s) are in the branch."))
    if version:
        wrong = [m for m, data in found.items() if data.get("version") and not str(data["version"]).startswith(
            f"{version}.")]  # fmt: skip
        if wrong:
            checks.append(_check("module_versions", "error", f"Modules whose version is not {version}.x: "
                                 f"{', '.join(sorted(wrong))}."))  # fmt: skip
    uninstallable = [m for m, data in found.items() if data.get("installable") is False]
    if uninstallable:
        checks.append(_check("installable", "error", f"Modules marked not installable: {', '.join(uninstallable)}."))

    depends = manifest.get("depends") or {}
    others = list(depends.get("products") or [])
    dependency_problems = _dependencies(folder, manifest, found, version, others, checks)
    if others:
        if known_products is None:
            checks.append(_check("product_dependencies", "warning", f"Needs the products {', '.join(others)}; "
                                 "not checked here."))  # fmt: skip
        else:
            unknown = sorted(set(others) - set(known_products))
            checks.append(
                _check(
                    "product_dependencies", "error", f"Needs products this company does not have: {', '.join(unknown)}."
                )
                if unknown
                else _check("product_dependencies", "ok", f"Needs the products {', '.join(others)}: all known.")
            )
    if not dependency_problems:
        checks.append(_check("dependencies", "ok", "Every dependency can be found."))

    for what, path in [("changelog", manifest.get("changelog"))] + [
        (f"starter data {item['id']}", item["path"]) for item in manifest.get("starter_data") or []
    ]:
        if not path:
            continue
        target = _inside(root, path)
        if target is None or not target.is_file():
            checks.append(_check(what.split()[0] if what == "changelog" else "starter_data", "error",
                                 f"The {what} file {path} is not in the branch."))  # fmt: skip
    return checks


def standard_apps(version: str) -> frozenset[str] | None:
    """The standard Odoo Community apps of `version` (odoo_apps/<version>.txt, the same lists as the product
    checker's command line, made from the official odoo:<version> images), or None when there is no list."""
    file = SCHEMA_PATH.parent.parent / "odoo_apps" / f"{version}.txt"
    if not version or not file.is_file():
        return None
    return frozenset(
        line.strip() for line in file.read_text().splitlines() if line.strip() and not line.startswith("#")
    )


def _dependencies(
    folder: Path | None, manifest: dict[str, Any], found: dict[str, dict[str, Any]], version: str, others: list[str],
    checks: list[Check],
) -> int:  # fmt: skip
    """Every module's depends must be one of the product's modules, a declared Odoo app (depends.odoo) or a standard
    Odoo Community app of the version; a depend in the branch but not in the product's modules is an error; one found
    nowhere is an error, or a warning when the product needs other products (it may come from them). Returns the
    number of problems found (the rules of the command line's `sudoo product check`)."""
    apps = standard_apps(version)
    listed = set(manifest["modules"])
    declared = set((manifest.get("depends") or {}).get("odoo") or [])
    problems = 0
    unchecked: set[str] = set()
    for module, data in sorted(found.items()):
        for dep in data.get("depends") or []:
            if not isinstance(dep, str) or dep in listed or dep in declared or (apps is not None and dep in apps):
                continue
            if folder is not None and module_manifest(folder / dep) is not None:
                checks.append(_check("dependencies", "error", f"{module} depends on {dep}, which is in the branch "
                                     "but not in the product's modules."))  # fmt: skip
            elif apps is None:
                unchecked.add(dep)
                continue
            elif others:
                checks.append(_check("dependencies", "warning", f"{module} depends on {dep}, which is not a standard "
                                     f"Odoo {version} app; it is taken to come from {', '.join(others)}."))  # fmt: skip
            else:
                checks.append(_check("dependencies", "error", f"{module} depends on {dep}, which is neither a "
                                     f"standard Odoo {version} Community app nor one of the product's modules."))  # fmt: skip
            problems += 1
    if unchecked:
        problems += 1
        checks.append(_check("dependencies", "warning", f"No list of standard apps for Odoo {version or '(no version)'}"
                             f"; not checked: {', '.join(sorted(unchecked))}."))  # fmt: skip
    return problems


def _result(checks: list[Check], manifest: dict[str, Any] | None) -> dict[str, Any]:
    levels = {c["level"] for c in checks}
    status = "failed" if "error" in levels else "warning" if "warning" in levels else "passed"
    return {"status": status, "checks": checks, "manifest": manifest}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=f"Check a product's version branch ({MANIFEST}).")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--branch", default="")
    parser.add_argument("--version", default="")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    args = parser.parse_args(argv)
    result = check_branch(args.folder, args.branch, args.version)
    if args.json:
        print(json.dumps({k: v for k, v in result.items() if k != "manifest"}, indent=2))
    else:
        for check in result["checks"]:
            print(f"{check['level'].upper():8} {check['id']}: {check['message']}")
        print(f"\n{result['status'].upper()}")
    return 1 if result["status"] == "failed" else 0


if __name__ == "__main__":
    sys.exit(main())
