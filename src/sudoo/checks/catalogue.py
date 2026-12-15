"""What the code checks are, the commands they run in the checks image, and how their settings read.

Pure: nothing here runs anything or reads the settings (config.py validates the settings with these functions).

The built-in checks (BUILTIN), each a few commands in the checks image, run on a read-only copy of the branch's code
(the working folder):

    formatting   black (its --target-version from CHECKS_BLACK_TARGETS for the branch's Odoo series) and isort
    lint         ruff and pylint with the OCA's pylint-odoo plugin (--enable=CHECKS_PYLINT_ENABLE)
    module       Odoo module checks (inimage.py module): manifest, version, license, data files, dependencies, XML,
                 translations
    frontend     prettier and eslint on the static/ folders (JavaScript, SCSS, XML), only when there is one
    tests        Odoo's tests on a throwaway database (checks/runner.py runs them in the instance's own Odoo image)
    security     a secret scanner (detect-secrets, through inimage.py secrets) and debug leftovers (inimage.py debug)
    repository   the repository's own .pre-commit-config.yaml, only when there is one (off unless switched on)

Custom checks (CHECKS_CUSTOM for the server, a project's own on its Checks card) are a name, a command and minutes;
the command runs in the same image, on the same copy, with the same limits.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import shlex
import unicodedata
from pathlib import Path
from typing import Any

BUILTIN = ("formatting", "lint", "module", "frontend", "tests", "security", "repository")
DEFAULT_ON = "formatting,lint,module,frontend,tests,security"
"""The checks on by default: all but the repository's own (offered when the repository has a configuration)."""
PIP_TOOLS = ("black", "isort", "ruff", "pylint-odoo", "detect-secrets", "pre-commit")
NPM_TOOLS = ("prettier", "@prettier/plugin-xml", "eslint", "@eslint/js", "globals")
TOOLS = PIP_TOOLS + NPM_TOOLS
DEFAULT_VERSIONS = (
    "black=24.10.0,isort=5.13.2,ruff=0.8.4,pylint-odoo=9.3.0,detect-secrets=1.5.0,pre-commit=4.0.1,"
    "prettier=3.4.2,@prettier/plugin-xml=3.4.1,eslint=9.17.0,@eslint/js=9.17.0,globals=15.14.0"
)
DEFAULT_TARGETS = "14.0=py36,15.0=py37,16.0=py37,17.0=py310,18.0=py310,19.0=py310"
BASE_IMAGE = "python:3.12-slim"
HOME = "/opt/sudoo-checks"
INIMAGE = f"{HOME}/inimage.py"
NODE = f"{HOME}/node"
ESLINT_CONFIG = f"{NODE}/eslint.config.mjs"
XML_PLUGIN = f"{NODE}/node_modules/@prettier/plugin-xml/src/plugin.js"
KNOWN_MODULES = "/input/modules.txt"  # Odoo's module names, when the panel could read them
CUSTOM_MAX = 20
COMMAND_MAX = 2000
NAME_MAX = 60
_ID = re.compile(r"^[a-z0-9][a-z0-9:_-]{0,80}$")
_VERSION = re.compile(r"^[0-9][0-9A-Za-z.+-]{0,30}$")
_SERIES = re.compile(r"^\d{1,2}\.\d$")
_TARGET = re.compile(r"^py3\d{1,2}$")

ESLINT_RULES = """\
import js from "@eslint/js";
import globals from "globals";

export default [
  { ignores: ["**/lib/**", "**/*.min.js"] },
  {
    ...js.configs.recommended,
    files: ["**/static/**/*.js"],
    languageOptions: {
      ecmaVersion: "latest",
      sourceType: "module",
      globals: { ...globals.browser, odoo: "readonly", owl: "readonly", luxon: "readonly", $: "readonly" },
    },
  },
];
"""


def _entries(text: str) -> list[str]:
    return [part.strip() for part in str(text).split(",") if part.strip()]


def parse_ids(text: str, allowed: tuple[str, ...]) -> list[str]:
    """A list of checks ("lint,tests") as the known ids it names, in `allowed`'s order; ValueError for another."""
    chosen = _entries(text)
    unknown = [c for c in chosen if c not in allowed]
    if unknown:
        raise ValueError(f"unknown check: {unknown[0][:40]} (known: {', '.join(allowed)})")
    return [c for c in allowed if c in chosen]


def _pairs(text: str, what: str) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for entry in _entries(text):
        key, sep, value = entry.partition("=")
        if not sep or not key.strip() or not value.strip():
            raise ValueError(f"{what}: each entry is name=value, such as {entry[:20]}=1.0")
        found.append((key.strip(), value.strip()))
    keys = [k for k, _ in found]
    if len(set(keys)) != len(keys):
        raise ValueError(f"{what}: a name is given twice")
    return found


def parse_versions(text: str) -> dict[str, str]:
    """CHECKS_TOOL_VERSIONS: {tool: pinned version}, the tools of TOOLS only (every one of them must be given)."""
    found = dict(_pairs(text, "tool versions"))
    for tool, version in found.items():
        if tool not in TOOLS:
            raise ValueError(f"tool versions: unknown tool {tool[:40]} (known: {', '.join(TOOLS)})")
        if not _VERSION.match(version):
            raise ValueError(f"tool versions: {tool} needs an exact version such as 1.2.3")
    return found


def versions(text: str) -> dict[str, str]:
    """The version of every tool: those CHECKS_TOOL_VERSIONS names, the built-in defaults for the others."""
    return parse_versions(DEFAULT_VERSIONS) | parse_versions(text)


def parse_targets(text: str) -> dict[str, str]:
    """CHECKS_BLACK_TARGETS: {Odoo series: black's target version}."""
    found = dict(_pairs(text, "black targets"))
    for series, target in found.items():
        if not _SERIES.match(series) or not _TARGET.match(target):
            raise ValueError("black targets: entries such as 19.0=py310")
    return found


def black_target(series: str, targets: dict[str, str]) -> str | None:
    return targets.get(series)


def slug(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:40]


def parse_custom(text: str | list[Any], limit_minutes: int, prefix: str = "custom") -> list[dict[str, Any]]:
    """Custom checks: a JSON list (CHECKS_CUSTOM) or the list a project sends, of {"name", "command", "minutes"?}.
    Returns [{"id": "<prefix>:<slug>", "name", "command" (an argument list), "minutes"}]; minutes default to and never
    exceed `limit_minutes`. ValueError with a sentence for people."""
    if isinstance(text, str):
        if not text.strip():
            return []
        try:
            items = json.loads(text)
        except ValueError:
            raise ValueError('custom checks: a JSON list such as [{"name": ..., "command": ...}]') from None
    else:
        items = text
    if not isinstance(items, list):
        raise ValueError("custom checks: a list of checks")
    if len(items) > CUSTOM_MAX:
        raise ValueError(f"custom checks: at most {CUSTOM_MAX}")
    found: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict) or set(item) - {"name", "command", "minutes"}:
            raise ValueError('custom checks: each one is {"name", "command", "minutes"}')
        name, command, minutes = item.get("name"), item.get("command"), item.get("minutes", limit_minutes)
        if not isinstance(name, str) or not name.strip() or len(name) > NAME_MAX or not slug(name):
            raise ValueError(f"custom checks: a name of 1 to {NAME_MAX} characters with a letter or digit")
        if not isinstance(command, str) or not command.strip() or len(command) > COMMAND_MAX:
            raise ValueError(f"custom checks: {name[:40]} needs a command of at most {COMMAND_MAX} characters")
        if any(ord(c) < 32 for c in command):
            raise ValueError(f"custom checks: the command of {name[:40]} has a control character")
        try:
            argv = shlex.split(command)
        except ValueError:
            raise ValueError(f"custom checks: the command of {name[:40]} has an unclosed quote") from None
        if not isinstance(minutes, int) or isinstance(minutes, bool) or minutes < 1:
            raise ValueError(f"custom checks: the minutes of {name[:40]} are a whole number from 1")
        found.append({"id": f"{prefix}:{slug(name)}", "name": name.strip(), "command": argv,
                      "minutes": min(minutes, limit_minutes)})  # fmt: skip
    ids = [c["id"] for c in found]
    if len(set(ids)) != len(ids):
        raise ValueError("custom checks: two checks have the same name")
    return found


def commands(check: str, series: str, targets: dict[str, str], pylint_enable: str) -> list[tuple[str, list[str]]]:
    """[(tool, argv)] of a built-in check, run in the checks image from the copy of the code (the working folder)."""
    if check == "formatting":
        target = black_target(series, targets)
        black = ["black", "--check", "--diff", "--quiet", *(["--target-version", target] if target else []), "."]
        return [("black", black), ("isort", ["isort", "--check-only", "--diff", "--profile", "black", "."])]
    if check == "lint":
        pylint = ["pylint", "--load-plugins=pylint_odoo", "--disable=all", f"--enable={pylint_enable}",
                  f"--valid-odoo-versions={series}", "--score=n", "--recursive=y", "."]  # fmt: skip
        return [("ruff", ["ruff", "check", "--no-cache", "--output-format", "concise", "."]), ("pylint-odoo", pylint)]
    if check == "module":
        return [("module", ["python3", INIMAGE, "module", "--code", ".", "--series", series, "--known", KNOWN_MODULES])]
    if check == "frontend":
        prettier = ["prettier", "--check", "--no-error-on-unmatched-pattern", f"--plugin={XML_PLUGIN}",
                    "**/static/**/*.{js,scss,xml}"]  # fmt: skip
        eslint = ["eslint", "--no-error-on-unmatched-pattern", "--no-warn-ignored", "-c", ESLINT_CONFIG,
                  "**/static/**/*.js"]  # fmt: skip
        return [("prettier", prettier), ("eslint", eslint)]
    if check == "security":
        return [("secrets", ["python3", INIMAGE, "secrets", "--code", "."]),
                ("debug", ["python3", INIMAGE, "debug", "--code", "."])]  # fmt: skip
    if check == "repository":
        return [("pre-commit", ["pre-commit", "run", "--all-files", "--show-diff-on-failure", "--color", "never"])]
    raise ValueError(f"{check} has no command in the checks image")


def _embedded(path: str, text: str) -> str:
    encoded = base64.b64encode(text.encode()).decode()
    return f"echo {encoded} | base64 -d > {path}"


def dockerfile(versions: dict[str, str]) -> str:
    """The recipe of the checks image with every tool at its pinned version (CHECKS_TOOL_VERSIONS), the scripts
    built in, and an unprivileged user. Built once per set of versions (image_tag); the network is used only here."""
    pip = " ".join(f"{tool}=={versions[tool]}" for tool in PIP_TOOLS)
    npm = " ".join(f"{tool}@{versions[tool]}" for tool in NPM_TOOLS)
    script = (Path(__file__).with_name("inimage.py")).read_text()
    return f"""\
FROM {BASE_IMAGE}
RUN apt-get update && apt-get install -y --no-install-recommends nodejs npm git \\
 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir {pip}
RUN mkdir -p {NODE} && cd {NODE} && npm install --no-audit --no-fund --omit=dev {npm} && npm cache clean --force
RUN {_embedded(INIMAGE, script)} && {_embedded(ESLINT_CONFIG, ESLINT_RULES)}
ENV PATH={NODE}/node_modules/.bin:$PATH HOME=/tmp PYTHONDONTWRITEBYTECODE=1
USER 65534:65534
WORKDIR /code
LABEL org.opencontainers.image.title="Sudoo.sh code checks" org.opencontainers.image.description="{pip} {npm}"
"""


def image_tag(versions: dict[str, str]) -> str:
    """The local name of the image built for `versions` (a new set of versions is a new image)."""
    digest = hashlib.sha256(dockerfile(versions).encode()).hexdigest()[:12]
    return f"sudoo-checks:{digest}"


def valid_id(value: str) -> bool:
    return bool(_ID.match(value))
