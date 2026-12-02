"""repos/mirror.py across worker processes: two processes making the first clone of one repository at once both
succeed (one clones, the other finds it), and the fetch throttle is shared, so a second process does not fetch again
inside FETCH_SECONDS."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path

from sudoo.repos import mirror

CHILD = textwrap.dedent(
    """
    import sys, time
    from sudoo.repos import mirror
    start = float(sys.argv[2])
    while time.time() < start:
        time.sleep(0.001)
    print(mirror.refresh(sys.argv[1]))
    """
)


def _origin(tmp_path: Path) -> str:
    work = tmp_path / "work"
    work.mkdir()
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t"}  # fmt: skip
    for args in (["init", "-q", "-b", "main"], ["commit", "-q", "--allow-empty", "-m", "one"]):
        subprocess.run(["git", *args], cwd=work, check=True, env=env)
    return str(work)


def test_two_processes_make_the_first_clone_together(tmp_path: Path) -> None:
    import time

    (tmp_path / "o").mkdir()
    address = _origin(tmp_path / "o")
    start = str(time.time() + 1.5)
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}
    procs = [subprocess.Popen([sys.executable, "-c", CHILD, address, start], env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True) for _ in range(2)]  # fmt: skip
    results = [p.communicate(timeout=60) + (p.returncode,) for p in procs]
    assert [r[2] for r in results] == [0, 0], results
    path = mirror.folder(address)
    assert (path / "HEAD").exists()
    first = (path / mirror.STAMP).stat().st_mtime
    mirror.refresh(address)  # inside FETCH_SECONDS: another process fetched, this one does not
    assert (path / mirror.STAMP).stat().st_mtime == first
