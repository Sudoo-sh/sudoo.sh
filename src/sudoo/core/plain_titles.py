"""Job and step titles in plain words: people read them ("Failed at: ..."), so they never name the tools behind the
work (GitHub, Docker, git, containers). The server writes the plain titles; plain() also rewords the older ones, so a
title still written by older code, or kept with a job from before, is shown the same way. The web app has the same
table (web/src/i18n/jobs.ts plainTitle), and both keep the Arabic of the older titles too (instances/job_titles_ar.py).
"""

from __future__ import annotations

import re

RENAMED: dict[str, str] = {
    "Checking GitHub for new code": "Checking for new code",
    "Downloading the code from GitHub": "Downloading the code",
    "Downloading the latest code from GitHub": "Downloading the latest code",
    "Saving the change to GitHub": "Saving the change to the repository",
    "Archive (branch deleted on GitHub)": "Archive (branch deleted)",
    "Delete (branch deleted on GitHub)": "Delete (branch deleted)",
    "Automatic update: new code on GitHub": "Automatic update: new code",
}

PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^Downloading the code of (.+) \((.+)\) from GitHub$"), r"Downloading the code of \1 (\2)"),
    (
        re.compile(r"^The branch is not on GitHub yet: trying again in (.+) seconds \((.+) of (.+)\)$"),
        r"The branch is not in the repository yet: trying again in \1 seconds (\2 of \3)",
    ),
]


def plain(text: str) -> str:
    """`text` with an older title that names a tool reworded; any other text as it is."""
    if not text:
        return text
    if text in RENAMED:
        return RENAMED[text]
    for pattern, replacement in PATTERNS:
        if pattern.match(text):
            return pattern.sub(replacement, text)
    return text
