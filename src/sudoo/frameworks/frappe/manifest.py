"""What the panel knows about Frappe before it runs any of it: the versions it offers, which version a branch or an
app's code is for, and whether a set of apps fits together."""

from __future__ import annotations

import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field

from sudoo.core.build_reasons import reason

ID = "frappe"
NAME = "ERPNext"
"""What people choose and read. An instance without the erpnext app is called after the framework (RUNS_ON)."""
RUNS_ON = "Frappe"
SITE = "site.internal"
"""The name of the one site of an instance. It never changes, so a new address does not rename the site; the proxy
sends it with every request (layout.py)."""

VERSIONS = ("15", "16")
"""The versions this package was written for, oldest first. FRAPPE_VERSIONS chooses among them."""

CAPABILITIES = frozenset(
    {"import", "mail_catcher", "push_updates", "repository_app", "seamless_relay", "staging_neutralise", "tests"}
)
"""What Frappe can support (docs/FRAMEWORKS.md, section 6). Not among them: editions and Enterprise sources (Frappe
has none), upgrades between major versions, starter data, the profiler, the hosting tools, and signing in as another
user, which Frappe allows in developer mode only."""

_BRANCH_VERSION = re.compile(r"(?:^|[/_-])(?:version-|v)(\d{1,3})(?=$|[._/-])")
_CODE_VERSION = re.compile(r"""^__version__\s*(?::\s*\w+\s*)?=\s*["']([^"']+)["']""", re.MULTILINE)
_NUMBER = re.compile(r"v?(\d+(?:\.\d+)*)(.*)")
_CONDITION = re.compile(r"(>=|<=|==|!=|~=|>|<)\s*(\S+)")


def version_of_branch(branch: str) -> str | None:
    """The major version a branch or tag is named after: version-16, version-16-hotfix, feature/v15-tax, v16.68.0.
    None when the name gives none, or more than one."""
    found = set(_BRANCH_VERSION.findall(branch))
    return found.pop() if len(found) == 1 else None


def version_of_code(init: str) -> str | None:
    """The version an app gives itself, from the text of its <app>/__init__.py."""
    found = _CODE_VERSION.search(init)
    return found[1] if found else None


@dataclass(frozen=True, slots=True)
class AppInfo:
    """An app as its code describes it. `requires`: other apps with the versions it works with (">=16.60.0,<17.0.0"),
    or None when its pyproject.toml cannot be read."""

    name: str
    version: str | None
    requires: Mapping[str, str] | None = field(default_factory=dict)


def app_info(name: str, init: str | None, pyproject: str | None) -> AppInfo:
    """An app from the text of its <app>/__init__.py and pyproject.toml, None for a file it does not have."""
    requires: dict[str, str] | None = {}
    if pyproject is not None:
        try:
            found = tomllib.loads(pyproject).get("tool", {}).get("bench", {}).get("frappe-dependencies", {})
            requires = {str(app): str(condition) for app, condition in found.items()}
        except (tomllib.TOMLDecodeError, AttributeError, RecursionError):
            requires = None
    return AppInfo(name, version_of_code(init or ""), requires)


def _number(version: str) -> tuple[tuple[int, ...], bool]:
    """A version to compare: its numbers without zeros at the end, then False for a version before the release."""
    found = _NUMBER.fullmatch(version.strip())
    if found is None:
        raise ValueError(f"not a version: {version}")
    numbers = [int(part) for part in found[1].split(".")]
    while len(numbers) > 1 and numbers[-1] == 0:
        numbers.pop()
    return tuple(numbers), found[2] == ""


def compared(one: str, other: str) -> int | None:
    """Whether version `one` is older (-1), the same (0) or newer (1) than `other`; None when one cannot be read. One
    before the release (16.0.0-beta) is older than the release."""
    try:
        first, second = _number(one), _number(other)
    except ValueError:
        return None
    return (first > second) - (first < second)


def satisfies(version: str, condition: str) -> bool:
    """Whether a version is in a range such as ">=16.60.0,<17.0.0". Raises ValueError for a range it cannot read."""
    ours = _number(version)
    for part in condition.split(","):
        found = _CONDITION.fullmatch(part.strip())
        if found is None:
            raise ValueError(f"not a range of versions: {condition}")
        sign, text = found.groups()
        theirs = _number(text)
        if sign == "<" and ours[0] == theirs[0]:
            return False  # 17.0.0-dev comes before 17.0.0, but is not a version 16
        if sign == "~=":
            series = [int(p) for p in text.lstrip("v").split(".")[:-1]]
            padded = [*ours[0], *([0] * len(series))]
            if not series:
                raise ValueError(f"not a range of versions: {condition}")
            if ours < theirs or padded[: len(series)] != series:
                return False
        elif not {
            ">=": ours >= theirs, "<=": ours <= theirs, ">": ours > theirs, "<": ours < theirs,
            "==": ours == theirs, "!=": ours != theirs,
        }[sign]:  # fmt: skip
            return False
    return True


def supported(condition: str) -> tuple[str, ...]:
    """Those of VERSIONS that have a release in a range such as ">=16.0.0,<17.0.0". Raises ValueError for a range it
    cannot read."""
    named = [text for _, text in _CONDITION.findall(condition.replace(",", " , "))]

    def fits(version: str) -> bool:
        edges = [text.lstrip("v") for text in named if str(_number(text)[0][0]) == version]
        # just after an edge too, for ">16.4.0"
        tried = [f"{version}.0.0", f"{version}.9999.0", *edges, *(f"{edge}.1" for edge in edges)]
        return any(satisfies(one, condition) for one in tried)

    return tuple(version for version in VERSIONS if fits(version))


def problems(apps: Mapping[str, AppInfo]) -> list[str]:
    """Why these apps cannot be built together, as sentences for people; empty when they fit. To be asked before a
    build: Frappe and ERPNext have version numbers of their own, and an app names the range it works with."""
    return [text for text, _ in findings(apps)]


def findings(apps: Mapping[str, AppInfo]) -> list[tuple[str, dict[str, str]]]:
    """What problems() says, each with the same as data (core/build_reasons.py)."""
    found: list[tuple[str, dict[str, str]]] = []

    def add(text: str, code: str, **values: object) -> None:
        found.append((text, reason(code, **values)))

    frappe = apps.get("frappe")
    if frappe is None:
        add("The list of apps has no Frappe.", "app_unreadable", app="frappe")
    elif frappe.version is None:
        add("The version of Frappe cannot be read from its code.", "app_unreadable", app="frappe")
    elif str(_major(frappe.version)) not in VERSIONS:
        add(f"Frappe {frappe.version} is not supported; the supported versions are {', '.join(VERSIONS)}.",
            "app_unreadable", app="frappe")  # fmt: skip
    for name, app in apps.items():
        if app.requires is None:
            add(f"The pyproject.toml of {name} cannot be read.", "app_unreadable", app=name)
            continue
        for other, condition in app.requires.items():
            needed = apps.get(other)
            if needed is None:
                add(
                    f"{name} needs {other} ({condition}), which is not in the list of apps.",
                    "app_needed", app=name, other=f"{other} {condition}",
                )  # fmt: skip
                continue
            if needed.version is None:
                if other != "frappe":
                    add(f"{name} needs {other} {condition}, and the version of {other} cannot be read.",
                        "app_unreadable", app=other)  # fmt: skip
                continue
            try:
                fits = satisfies(needed.version, condition)
            except ValueError:
                add(f"{name} names versions of {other} that cannot be read: {condition}.", "app_unreadable", app=name)
                continue
            if not fits:
                add(
                    f"{name} needs {other} {condition}, but {other} is {needed.version}.",
                    "app_version", app=name, other=other, needed=condition, found=needed.version,
                )  # fmt: skip
    return found


def _major(version: str) -> int | None:
    try:
        return _number(version)[0][0]
    except ValueError:
        return None
