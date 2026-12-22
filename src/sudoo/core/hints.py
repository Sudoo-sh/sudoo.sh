"""Plain-language explanations of technical errors, shown next to a failed job."""

from __future__ import annotations

import re

_HINTS: list[tuple[str, str]] = [
    (
        r"Permission denied \(publickey\)|no deploy key for",
        "The panel cannot read this code repository. Give it access on the Code access page (an access key for the "
        "repository, or the panel's app on the repository's account), then try again.",
    ),
    (
        r"could not read Username|terminal prompts disabled|Repository not found|does not appear to be a git repository",
        "This code repository was not found, or it is private and the panel has no access to it yet. Check the "
        "address, and for a private repository give the panel access on the Code access page.",
    ),
    (
        r"no longer exists on GitHub|no such ref was fetched",
        "The branch this instance follows was deleted from the code repository, often after its pull request was "
        "merged. Open the "
        "instance, then Actions, Switch branch, and choose the branch it should follow now (for example main).",
    ),
    (
        r"Remote branch .* not found|couldn't find remote ref",
        "That branch does not exist in the code repository. Pick another branch.",
    ),
    (
        r"manifest unknown|manifest for odoo:.* not found|pull access denied for odoo"
        r'|failed to resolve reference "[^"]*/odoo:[^"]*": .*not found',
        "This Odoo version is not published for download yet. Choose another version.",
    ),
    (
        r"Not possible to fast-forward|diverging branches|have diverged|would be overwritten by merge",
        "The code on the server and the code in the repository went in different directions (something was changed "
        "directly on the server). A developer needs to sort this out before updates can continue.",
    ),
    (r"No space left on device", "The server's disk is full. Delete instances that are no longer needed."),
    (
        r"Cannot connect to the Docker daemon",
        "The panel cannot reach the service that runs the instances on the server. It may not be running.",
    ),
    (
        r"ParseError|odoo\.tools\.convert",
        "One of the modules has an error in its XML files (views or data). A developer needs to fix the module; the "
        "error details show which file.",
    ),
    (
        r"ModuleNotFoundError|No module named",
        "A module needs a Python library that is not installed in Odoo. A developer needs to add it.",
    ),
    (
        r"Could not resolve host|Temporary failure in name resolution|Network is unreachable",
        "The server could not reach the internet (the code repository or the site Odoo is downloaded from).",
    ),
    (
        r"You appear to have cloned an empty repository|does not have any commits yet|src refspec \S+ does not match any",
        "The repository or the branch has no commit yet, so there is no code to download. Push a first commit, then "
        "try again.",
    ),
    (
        r"API rate limit exceeded|secondary rate limit|(?:returned error|RPC failed; HTTP)[: ]+(?:429|5\d\d)\b",
        "The code host refused for now: too many requests in a short time, or a problem on its side. Wait a few "
        "minutes and try again.",
    ),
    (
        r"port \d+ after \d+ ms: (?:Connection|Operation) timed out|Operation timed out after|RPC failed; curl \d+"
        r"|early EOF",
        "The connection to the code repository timed out, or the download stopped half-way. Try again.",
    ),
    (
        r"took too long",
        "This step took much longer than expected and was stopped. Try again; if it keeps happening, the last lines "
        "kept with this failure show where it stopped.",
    ),
]


PANEL_HINT = "Sudoo.sh: "  # a step that knows better writes "Sudoo.sh: <explanation>" into the log (panel_hint)
_PANEL_HINT_RE = re.compile(r"^Sudoo\.sh: (.+)$", re.MULTILINE)
_APP_NOT_FOUND = (
    "This code repository was not found, or the panel may not read it. Check the address, and on the Code access "
    "page which accounts and repositories the panel may read."
)


def panel_hint(text: str) -> str:
    """The log line that makes `text` the hint of a failed job (it wins over the patterns below)."""
    return f"\n{PANEL_HINT}{text}\n"


def _app_connected() -> bool:
    from sudoo.repos import github_app  # late: repos/github.py imports this module

    return github_app.connected()


def friendly_hint(log: str) -> str:
    """The panel's own explanation written into the log (panel_hint), else the first explanation whose pattern
    appears in the end of `log`, else a general one. The deploy-key advice is given only when no GitHub App is
    connected."""
    return specific_hint(log) or GENERAL_HINT


GENERAL_HINT = (
    "Something went wrong in this step, and the panel did not recognise the error. Try again; if it fails again, "
    "someone who may read this branch's logs can see the last lines kept with this failure."
)


def specific_hint(log: str) -> str | None:
    """friendly_hint without the general fallback: None when nothing in `log` has an explanation of its own."""
    tail = log[-20000:]
    own = _PANEL_HINT_RE.findall(tail)
    if own:
        return str(own[-1]).strip()
    for pattern, hint in _HINTS:
        if pattern.startswith("could not read Username") and re.search(pattern, tail, re.IGNORECASE):
            return _APP_NOT_FOUND if _app_connected() else hint
        if re.search(pattern, tail, re.IGNORECASE):
            return hint
    return None


def has_panel_hint(log: str) -> bool:
    """Whether a step wrote its own explanation into the log (panel_hint): it wins over every pattern."""
    return bool(_PANEL_HINT_RE.search(log[-20000:]))


def is_pattern_hint(text: str) -> bool:
    """Whether `text` is one of the general pattern hints (or the fallback), as friendly_hint answers them. A rule of
    core/failure_rules.py replaces such a sentence, so one failure never shows two different causes."""
    return text in {hint for _pattern, hint in _HINTS} or text in (GENERAL_HINT, _APP_NOT_FOUND)
