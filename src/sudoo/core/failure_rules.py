"""Rules that name the cause of a failed step: an id, what was found in the log (a module, a file, a line, a package),
and a plain explanation with what to do. They add to core/hints.py, they do not replace it: hints.py keeps giving the
short sentence people already see; a rule only adds an id and the captured details on top.

Matching runs over the lines of the failed step after core.failure.clean() (secrets masked, server paths removed), so
what a rule captures is already safe to show. The first rule that matches wins, in the order of RULES.
The text is English; the panel shows the Arabic text of the same id from its own locale files (failure.rules.<id>).
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    id: str
    pattern: re.Pattern[str]
    title: str
    explanation: str
    fix: str
    # names of the groups of `pattern` to report: module, file, line, package, port, branch
    captures: tuple[str, ...] = ()


def _rule(id: str, pattern: str, title: str, explanation: str, fix: str, *captures: str) -> Rule:
    return Rule(id, re.compile(pattern, re.I), title, explanation, fix, captures)


DOCKER_POOL_EXHAUSTION = (
    r"\b(?:all predefined address pools have been fully subnetted|"
    r"all predefined address pools have been exhausted|"
    r"could not find an available, non-overlapping IPv4 address pool among the defaults to assign to the network)\b"
)


RULES: tuple[Rule, ...] = (
    _rule(
        "docker_network_pool_exhausted",
        DOCKER_POOL_EXHAUSTION,
        "This server has no room for more instance networks",
        "Docker could not find a free subnet for this instance's network.",
        "Ask the server administrator to run sudo sudoo-install docker defaults with an installer that supports it, "
        "then follow its maintenance instructions and retry.",
    ),
    _rule(
        "odoo_unmet_dependency",
        r"module (?P<module>[\w.]+): Unmet dependencies?: (?P<package>[\w., ]+)",
        "A module needs another module that is missing",
        "A module lists another module in its dependencies, but that module is not in the code the instance uses.",
        "Add the missing module to the repository (or to the instance's repositories), or remove it from the "
        "module's dependencies.",
        "module",
        "package",
    ),
    _rule(
        "odoo_xml_parse_error",
        r"ParseError: while parsing (?P<file>\S+?):(?P<line>\d+)",
        "A module has an error in an XML file",
        "Odoo stopped while reading a view or data file of a module. The file and line are shown.",
        "Open that file at that line and fix the XML (a field that does not exist, a bad inheritance, a missing tag).",
        "file",
        "line",
    ),
    _rule(
        "odoo_external_id_missing",
        r"External ID not found in the system: (?P<module>[\w]+)\.(?P<file>[\w.]+)",
        "A file refers to a record that does not exist",
        "A view, menu or data file refers to an external id that was not loaded before it.",
        "Check the module's dependencies, and that the file defining the record comes earlier in the manifest "
        "'data' list.",
        "module",
        "file",
    ),
    _rule(
        "python_syntax_error",
        r'File "(?P<file>[^"]+\.py)", line (?P<line>\d+)\n(?:[^\n]*\n){0,3}?\s*(?:Indentation|Tab|Syntax)Error',
        "A Python file has a syntax error",
        "Python could not read a file of a module.",
        "Open that file at that line and fix the syntax.",
        "file",
        "line",
    ),
    _rule(
        "pip_no_matching_distribution",
        r"No matching distribution found for (?P<package>[\w.\-]+)|Could not find a version that satisfies the "
        r"requirement (?P<package2>[\w.\-]+)",
        "A Python package could not be found",
        "pip could not find the package (or the version) in a module's requirements.",
        "Check the name and the version in requirements.txt, and that it supports the Python of this Odoo version.",
        "package",
    ),
    _rule(
        "pip_conflict",
        r"ResolutionImpossible|Cannot install (?P<package>[\w.\-]+).* conflict",
        "Two Python requirements conflict",
        "pip cannot find versions of the requirements that work together.",
        "Loosen or align the versions in requirements.txt files, then try again.",
        "package",
    ),
    _rule(
        "python_module_missing",
        r"ModuleNotFoundError: No module named '(?P<package>[\w.]+)'",
        "A Python library is missing",
        "Code imports a Python library that is not installed in this Odoo.",
        "Add the library to requirements.txt in the module's repository: the next build installs it for this "
        "instance. If builds do not install requirements here, install it from the instance's Terminal "
        "(pip install <library>).",
        "package",
    ),
    _rule(
        "port_in_use",
        r"port is already allocated|address already in use.*?(?P<port>\d{2,5})|Bind for \S*?:(?P<port2>\d+) failed",
        "A port is already in use",
        "Another program on the server already uses a port this step needs.",
        "Ask the administrator which program uses it, or choose another port.",
        "port",
    ),
    _rule(
        "access_csv_error",
        r"ir\.model\.access\.csv|ir_model_access",
        "The access rights file has a problem",
        "Odoo could not load the access rights of a module (ir.model.access.csv).",
        "Check the model names and the group ids in that file.",
    ),
    # git, while the code is downloaded from GitHub (after the rules of Odoo and pip: their lines never look like these)
    _rule(
        "git_empty",
        r"You appear to have cloned an empty repository|does not have any commits yet|src refspec \S+ does not match "
        r"any|Remote HEAD refers to nonexistent ref",
        "The repository or branch has no commit yet",
        "The repository is empty, or the branch has no commit yet, so there is no code to download.",
        "Push a first commit to the branch on GitHub, then try again.",
    ),
    _rule(
        "git_branch_not_found",
        r"Remote branch (?P<branch>\S+) not found|couldn't find remote ref (?:refs/heads/)?(?P<branch2>\S+)"
        r"|no longer exists on GitHub",
        "The branch was not found on GitHub",
        "GitHub has no branch with this name. A branch created a moment ago may not be ready yet, and a branch "
        "deleted after its pull request was merged is gone.",
        "Check the branch name on GitHub. If the branch was just created, try again in a minute; if it was "
        "deleted, choose the branch the instance should follow now.",
        "branch",
    ),
    _rule(
        "git_auth",
        r"Repository not found|Authentication failed|could not read Username|terminal prompts disabled"
        r"|Permission denied \(publickey\)|Write access to repository not granted|returned error: 40[134]\b",
        "GitHub refused access to the repository",
        "The repository does not exist, or the panel may not read it (a private repository without access for the "
        "panel's GitHub App or a deploy key).",
        "Check the repository address. For a private repository, give the panel's GitHub App access to it (the "
        "GitHub access page), or add a read-only deploy key on GitHub.",
    ),
    _rule(
        "git_rate_limited",
        r"API rate limit exceeded|secondary rate limit|(?:returned error|RPC failed; HTTP)[: ]+(?:429|5\d\d)\b",
        "GitHub refused for now",
        "GitHub answered with a temporary error: too many requests in a short time (a rate limit), or a problem on "
        "GitHub's side.",
        "Wait a few minutes and try again. If it keeps happening, check githubstatus.com.",
    ),
    _rule(
        "git_timeout",
        r"port \d+ after \d+ ms: (?:Connection|Operation) timed out|Operation timed out after|RPC failed; curl \d+"
        r"|early EOF|unexpected disconnect while reading sideband packet|SSL connection timeout",
        "The connection to GitHub timed out",
        "GitHub did not answer in time, or the download stopped half-way.",
        "Try again. If it keeps happening, ask your administrator to check the server's connection to GitHub.",
    ),
    _rule(
        "git_unreachable",
        r"Could not resolve host|Temporary failure in name resolution|Name or service not known|Network is "
        r"unreachable|Failed to connect to \S+ port \d+",
        "The server could not reach GitHub",
        "The server could not connect to GitHub: its address could not be looked up (DNS), or the network did not "
        "answer.",
        "Try again in a few minutes. If it keeps happening, ask your administrator to check the server's internet "
        "connection and DNS.",
    ),
)

BRANCH_NOT_READY = re.compile(
    r"Remote branch \S+ not found|couldn't find remote ref|You appear to have cloned an empty repository"
    r"|does not have any commits yet|Remote HEAD refers to nonexistent ref",
    re.I,
)
"""What git says when a branch is not on GitHub yet (or has no commit yet): a new branch's creation waits and tries
again (instances/operations.clone_branch)."""

_GROUP_ALIASES = {"package2": "package", "port2": "port", "branch2": "branch"}


def match(lines: list[str]) -> dict[str, object] | None:
    """{"id", "title", "explanation", "fix", "captured": {module/file/line/package/port/branch}} of the
    first rule that matches the lines of the failed step (already cleaned), else None. Rules see the lines joined,
    so one may span a few of them (a Python traceback). The panel never sends the whole log, so there is no line
    number to jump to: the file and line a rule captured are the ones named in the log itself."""
    text = "\n".join(lines)
    for rule in RULES:
        found = rule.pattern.search(text)
        if not found:
            continue
        captured: dict[str, str] = {}
        for name, value in found.groupdict().items():
            key = _GROUP_ALIASES.get(name, name)
            if value and key in rule.captures and key not in captured:
                captured[key] = value[:200]
        return {
            "id": rule.id,
            "title": rule.title,
            "explanation": rule.explanation,
            "fix": rule.fix,
            "captured": captured,
            "matched": found.group(0).splitlines()[0][:400],
        }
    return None
