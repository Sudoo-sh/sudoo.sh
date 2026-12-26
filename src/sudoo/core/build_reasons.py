"""Why code could not be built, in words for people: what was missing, that nothing was changed, and what to do.

Whoever finds the cause raises a JobError with info(reason(...)); whoever asked for the build knows what is in use now
and passes the error through explained(). The job's failure then has "build": {"kept", "reasons": [{"code", ...}]}, so
the web app can say the same in the reader's language: web/src/i18n/build-reasons.ts has these sentences, word for word
(tests/test_build_reasons.py). No sentence names a tool the panel builds with, or the address of a repository; what the
build itself wrote stays in the job's log.

An app's repository can be another project's, which not everyone who sees the instance may see. Then nothing is said about
the app, to nobody: the sentence also goes to e-mails and channels, where the reader is not known."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from sudoo.core.jobs import CommandFailed, JobError, TimedOut

KEY = "build"

TEXT: dict[str, tuple[str, str]] = {
    "package_missing": (
        "The app {app} needs the package {package}, which does not exist.",
        "Correct the list of packages in the app, or ask its developer to.",
    ),
    "package_version": (
        "The app {app} needs the package {package}, and that version does not exist.",
        "Correct the version in the app's list of packages, or ask its developer to.",
    ),
    "package_conflict": (
        "The packages the app {app} needs do not work together: {package} does not fit the others.",
        "Correct the versions in the app's list of packages, or ask its developer to.",
    ),
    "python_version": (
        "The app {app} needs Python {needed}, and this instance has Python {found}.",
        "Use a branch or release of the app that was made for this version.",
    ),
    "app_failed": (
        "The app {app} could not be installed.",
        "People who may read the log see the app's own error there. Correct the app, or ask its developer to.",
    ),
    "app_needed": (
        "The app {app} needs the app {other}, which this instance does not have.",
        "Use a version of the app that does not need it, or create an instance with both apps.",
    ),
    "app_version": (
        "The app {app} needs {other} {needed}, and this instance has {other} {found}.",
        "Use a branch or release of the app that was made for this version.",
    ),
    "not_an_app": (
        "The code of {app} is not an app that can be installed: the file {file} is missing.",
        "Check that its repository and its branch are the right ones.",
    ),
    "branch_missing": (
        "The app {app} follows the branch {branch}, which does not exist any more.",
        "Bring the branch back, or create an instance that follows another branch.",
    ),
    "release_missing": (
        "The app {app} has no release {release}.",
        "Choose a release that exists.",
    ),
    "no_access": (
        "The code of the app {app} could not be read: its repository does not exist, or the panel has no access to it.",
        "Give the panel access to the repository on the Code access page.",
    ),
    "app_download": (
        "The code of the app {app} could not be downloaded.",
        "Check the server's internet connection, and the panel's access to the repository.",
    ),
    "conflicts": (
        "The new code has merge conflicts that were not resolved: {files}.",
        "Resolve them and push again.",
    ),
    "disk": (
        "The server's disk has no room for the new code.",
        "Delete instances or backups that are no longer needed.",
    ),
    "memory_short": (
        "The server has too little free memory for the new code: {needed} are needed, {free} are free.",
        "Pause instances nobody uses. An administrator can ask for less with the setting {setting}.",
    ),
    "disk_short": (
        "The server has too little free disk for the new code: {needed} are needed, {free} are free.",
        "Delete instances or backups that are no longer needed. An administrator can ask for less with the setting {setting}.",
    ),
    "download": (
        "Not everything the apps need could be downloaded.",
        "Check the server's internet connection. What was downloaded so far is kept where possible.",
    ),
    "stalled": (
        "It was stopped, because nothing was downloaded or computed for {minutes} minutes.",
        "Check the server's internet connection.",
    ),
    "time": (
        "It was stopped after {minutes} minutes, the most it may take.",
        "A slow internet connection can be the reason. An administrator can allow more time with the setting {setting}.",
    ),
    "memory": (
        "It needed more memory than it may take ({limit}).",
        "An administrator can allow more with the setting {setting}, if the server has it to spare.",
    ),
    "blocked": (
        "An app asked for an address it may not reach while it is prepared.",
        "An administrator finds the address in the server's log, and can allow it when it is needed.",
    ),
    "address": (
        "The address of the app {app}'s repository cannot be used.",
        "Use a repository on a public host, and check its address for typing mistakes.",
    ),
    "not_a_release": (
        "The app {app} is at {release}, which is not a release.",
        "Choose one of its releases.",
    ),
    "app_unreadable": (
        "The app {app} does not say clearly which versions it is for.",
        "Correct that in the app, or ask its developer to.",
    ),
    "other_app": (
        "An app that belongs to another project of this panel could not be prepared.",
        "Ask someone who looks after that project, or an administrator.",
    ),
    "unknown": (
        "The new code could not be prepared, and the panel did not recognise the reason.",
        "People who may read the log see the last lines there.",
    ),
}
"""What happened and what to do, by code."""

KEPT = {
    "version": "The instance was not changed: it still has the version from before.",
    "nothing": "No instance was created.",
}
AGAIN = "Then try again."

_FIELD = re.compile(r"\{(\w+)\}")
_UNSAFE = re.compile(r"[^\w .,()<>=!~*+/:@-]")  # the code of an app chooses some of these values
_LONGEST = 200


URLS = "urls"  # in a reason: the repositories of the apps it is about, for explained() only


def reason(code: str, **values: object) -> dict[str, str]:
    return {"code": code} | {key: _UNSAFE.sub("", str(value))[:_LONGEST] for key, value in values.items()}


def info(*reasons: dict[str, str]) -> dict[str, Any]:
    """For JobError(info=...)."""
    return {"key": KEY, "reasons": list(reasons)}


CONNECTION = frozenset({"app_download", "download", "stalled"})
"""The codes that say nothing about the code itself: the same may work the next time."""


def connection(error: JobError) -> bool:
    """Whether an error (before explained()) is only about downloading."""
    codes = {one.get("code") for one in (error.info or {}).get("reasons") or []}
    return bool(codes) and codes <= CONNECTION


def known(found: object) -> list[dict[str, str]]:
    """The reasons in a failure's data that can be said, each with the values its sentences name and no others."""
    listed = found.get("reasons") if isinstance(found, dict) else None
    shown = []
    for one in listed if isinstance(listed, list) else []:
        code = str(one.get("code")) if isinstance(one, dict) else ""
        fields = _FIELD.findall(" ".join(TEXT.get(code, ())))
        if code in TEXT and all(one.get(field) for field in fields):
            shown.append({"code": code} | {field: str(one[field]) for field in fields})
    return shown


def explained(error: JobError, kept: str, elsewhere: Callable[[str], bool] = lambda url: False) -> JobError:
    """`error` for the people who asked for the build. `kept`: what they have now, a key of KEPT. `elsewhere`: whether a
    repository is another project's; then the lines of the log are kept from the failure too ("apart")."""
    raw = (error.info or {}).get("reasons") or []
    hidden = [any(map(elsewhere, one.get(URLS, "").split())) for one in raw]
    said = [reason("other_app") if hide else one for one, hide in zip(raw, hidden, strict=True)]
    reasons = known({"reasons": said})
    if not reasons and isinstance(error, CommandFailed | TimedOut):
        reasons = [reason("unknown")]
    if reasons:
        what = [TEXT[one["code"]][0].format_map(one) for one in reasons]
        advice = [TEXT[one["code"]][1].format_map(one) for one in reasons]
        words = [*dict.fromkeys(what), KEPT[kept], *dict.fromkeys(advice), AGAIN]
        found = {"key": KEY, "kept": kept, "reasons": reasons} | ({"apart": True} if any(hidden) else {})
        return JobError(str(error), hint=" ".join(words), info=found)
    message = str(error).rstrip(".")
    words = [f"{message[:1].upper()}{message[1:]}.", KEPT[kept], error.hint or ""]
    return JobError(str(error), hint=" ".join(" ".join(words).split()), info=error.info)
