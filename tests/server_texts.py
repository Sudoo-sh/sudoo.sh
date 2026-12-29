"""Reads the panel's source for every text that can reach a function's argument: constants, f-strings (a value in them
is {}), choices (a if b else c), names given a text above, and parameters, followed to their callers. For the tests that
compare what the panel writes in English with the Arabic it is shown in (test_reasons_ar.py, test_audit_names_ar.py)."""

from __future__ import annotations

import ast
import gc
import itertools
import re
from collections import defaultdict
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path

SOURCE = Path(__file__).resolve().parent.parent / "src" / "sudoo"
Function = ast.FunctionDef | ast.AsyncFunctionDef
VALUE = "{}"


def clean(text: str) -> str:
    return re.sub(r"(\{\})+", VALUE, " ".join(text.split()))  # two values side by side are one


def _constant(tree: ast.Module, name: str) -> ast.expr | None:
    for node in tree.body:
        if isinstance(node, ast.Assign | ast.AnnAssign) and node.value:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(isinstance(target, ast.Name) and target.id == name for target in targets):
                return node.value
    return None


def _given(function: Function, name: str) -> Iterator[ast.expr]:
    """What `name` is set to inside `function`."""
    for node in ast.walk(function):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == name:
                    yield node.value
                elif isinstance(target, ast.Tuple) and isinstance(node.value, ast.Tuple):
                    pairs = zip(target.elts, node.value.elts, strict=False)
                    yield from (value for one, value in pairs if isinstance(one, ast.Name) and one.id == name)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == name:
            if node.value:
                yield node.value
        elif isinstance(node, ast.For):
            target, given = node.target, node.iter
            if isinstance(given, ast.Tuple | ast.List) and isinstance(target, ast.Name) and target.id == name:
                yield from given.elts


def _argument(call: ast.Call, function: Function, name: str) -> ast.expr | None:
    """What a call gives the parameter `name`, or its default."""
    for keyword in call.keywords:
        if keyword.arg == name:
            return keyword.value
    places = [arg.arg for arg in function.args.posonlyargs + function.args.args]
    defaults = dict(zip(places[::-1], function.args.defaults[::-1], strict=False))
    defaults |= {
        arg.arg: value
        for arg, value in zip(function.args.kwonlyargs, function.args.kw_defaults, strict=True)
        if value is not None
    }
    places = places[1:] if places[:1] == ["self"] else places
    if name in places and places.index(name) < len(call.args):
        return call.args[places.index(name)]
    return defaults.get(name)


class Reader:
    def __init__(self) -> None:
        self.trees: dict[str, ast.Module] = {}
        self.files: dict[str, str] = {}
        self.inside: dict[ast.AST, ast.AST] = {}
        self.functions: dict[str, dict[str, Function]] = defaultdict(dict)
        for path in sorted(SOURCE.rglob("*.py")):
            module = ".".join(("sudoo", *path.relative_to(SOURCE).with_suffix("").parts)).removesuffix(".__init__")
            tree = self.trees[module] = ast.parse(path.read_text(encoding="utf-8"))
            self.files[module] = str(path.relative_to(SOURCE))
            for node in ast.walk(tree):
                self.inside |= dict.fromkeys(ast.iter_child_nodes(node), node)
                if isinstance(node, Function):
                    self.functions[module].setdefault(node.name, node)
        self.imports = {module: self._imports(module) for module in self.trees}
        self.calls: dict[tuple[str, str], list[tuple[str, ast.Call]]] = defaultdict(list)
        for module, tree in self.trees.items():
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and (called := self._called(module, node)):
                    self.calls[called].append((module, node))

    def _imports(self, module: str) -> dict[str, tuple[str, str]]:
        """{name: (module, "")} of an imported module, {name: (module, its name there)} of anything else."""
        found = {}
        for node in ast.walk(self.trees[module]):
            if not isinstance(node, ast.ImportFrom) or not (node.level or (node.module or "").startswith("sudoo")):
                continue
            base = node.module or ""
            if node.level:
                package = module.split(".")
                package = package if self.files[module].endswith("__init__.py") else package[:-1]
                package = package[: len(package) - node.level + 1]
                base = ".".join([*package, *([node.module] if node.module else [])])
            for name in node.names:
                whole = f"{base}.{name.name}"
                found[name.asname or name.name] = (whole, "") if whole in self.trees else (base, name.name)
        return found

    def _called(self, module: str, call: ast.Call) -> tuple[str, str] | None:
        target = call.func
        if isinstance(target, ast.Name):
            if target.id in self.functions[module]:
                return module, target.id
            where, name = self.imports[module].get(target.id, ("", ""))
        elif isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name):
            if target.value.id == "self" and target.attr in self.functions[module]:
                return module, target.attr
            where, name = self.imports[module].get(target.value.id, ("", ""))
            if name:
                return None  # an object, not a module
            name = target.attr
        else:
            return None
        if not where or not name:
            return None
        if name not in self.functions.get(where, {}):  # a package that passes it on
            where, name = self.imports.get(where, {}).get(name) or (where, name)
        return where, name

    def around(self, node: ast.AST) -> Function | None:
        while node in self.inside:
            node = self.inside[node]
            if isinstance(node, Function):
                return node
        return None

    def texts(self, node: ast.AST | None, module: str, seen: tuple[object, ...] = ()) -> set[str]:
        """Every text the expression can be; {} for a value the source does not say."""
        if isinstance(node, ast.Constant):
            return {node.value if isinstance(node.value, str) else "" if node.value is None else VALUE}
        if isinstance(node, ast.JoinedStr):
            parts = [
                self.texts(part.value if isinstance(part, ast.FormattedValue) else part, module, seen)
                for part in node.values
            ]
            return {"".join(chosen) for chosen in itertools.product(*parts)}
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            return {a + b for a in self.texts(node.left, module, seen) for b in self.texts(node.right, module, seen)}
        if isinstance(node, ast.IfExp):
            return self.texts(node.body, module, seen) | self.texts(node.orelse, module, seen)
        if isinstance(node, ast.BoolOp):
            return set().union(*(self.texts(value, module, seen) for value in node.values))
        if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Slice):
            return self.texts(node.value, module, seen)
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name):
            chosen = _constant(self.trees[module], node.value.id)
            if isinstance(chosen, ast.Dict) and all(
                isinstance(value, ast.Constant) and isinstance(value.value, str) for value in chosen.values
            ):
                return set().union(*(self.texts(value, module) for value in chosen.values))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr in ("strip", "removeprefix", "format"):
                return self.texts(node.func.value, module, seen)
            if node.func.attr == "lower":
                return {text.lower() for text in self.texts(node.func.value, module, seen)}
        return self._named(node, module, seen) if isinstance(node, ast.Name) else {VALUE}

    def _named(self, node: ast.Name, module: str, seen: tuple[object, ...]) -> set[str]:
        function = self.around(node)
        key = (module, function.name if function else "", node.id)
        if key in seen:
            return set()
        seen = (*seen, key)
        while function:
            arguments = function.args.posonlyargs + function.args.args + function.args.kwonlyargs
            found = [self.texts(value, module, seen) for value in _given(function, node.id)]
            if node.id in (arg.arg for arg in arguments):
                for caller, call in self.calls.get((module, function.name), []):
                    given = _argument(call, function, node.id)
                    found.append(self.texts(given, caller, seen) if given is not None else {VALUE})
                return set().union(*found) if found else {VALUE}
            if found:
                return set().union(*found)
            function = self.around(function)
        where, name = self.imports[module].get(node.id, (module, node.id))
        value = _constant(self.trees[where], name) if where in self.trees and name else None
        return self.texts(value, where, seen) if value is not None else {VALUE}


@lru_cache(maxsize=1)
def reader() -> Reader:
    return Reader()


def given_to(module: str, *functions: str, parameter: str) -> dict[str, str]:
    """{text: file:line} of everything given to `parameter` of functions of `module`, outside that module."""
    read = reader()
    found: dict[str, str] = {}
    for function in functions:
        for caller, call in read.calls[(module, function)]:
            if caller == module:
                continue
            value = _argument(call, read.functions[module][function], parameter)
            for text in read.texts(value, caller):
                found.setdefault(clean(text), f"{read.files[caller]}:{call.lineno}")
    return dict(sorted(found.items()))


def let_go() -> Iterator[None]:
    """For a fixture of a test file (scope="module", autouse): give the source's trees back when its tests are over.
    They are more than a million objects; while they stay, Python looks for garbage so rarely that the connections the
    later tests leave open pile up past 1024."""
    yield
    reader.cache_clear()
    gc.collect()
