"""Which files of a bench changed: this runs in the build of an image (images.py), with nothing of the panel there.

    python3 difference.py <before> <after> <out>

`out` gets `files`, a copy of what is new or changed, and `removed`, the paths that are gone, each ended by a NUL. The
image adds these to the one it starts from, so it holds only what its apps on a branch add, and the rest is shared.
"""

from __future__ import annotations

import filecmp
import os
import shutil
import stat
import sys


def _kind(path: str) -> int | None:
    """The kind of an entry; None when it is not there."""
    try:
        return stat.S_IFMT(os.lstat(path).st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return None


def _same(before: str, after: str) -> bool:
    """Whether two entries of the same kind are the same; folders are looked into instead."""
    old, new = os.lstat(before), os.lstat(after)
    if stat.S_ISLNK(new.st_mode):
        return os.readlink(before) == os.readlink(after)
    if stat.S_IMODE(old.st_mode) != stat.S_IMODE(new.st_mode) or old.st_size != new.st_size:
        return False
    return old.st_mtime_ns == new.st_mtime_ns or filecmp.cmp(before, after, shallow=False)


def write(before: str, after: str, out: str) -> None:
    files = os.path.join(out, "files")
    removed: list[str] = []
    os.makedirs(files)

    def compare(path: str) -> None:
        old, new = os.path.join(before, path), os.path.join(after, path)
        there = set(os.listdir(old)) if _kind(old) == stat.S_IFDIR else set()
        here = set(os.listdir(new))
        removed.extend(os.path.join(path, name) for name in there - here)
        for name in here:
            inner = os.path.join(path, name)
            was, now = _kind(os.path.join(old, name)), _kind(os.path.join(new, name))
            if was is not None and was != now:
                removed.append(inner)  # a folder does not take the place of a file by itself
            target = os.path.join(files, inner)
            if now == stat.S_IFDIR:
                if was != now:
                    os.makedirs(target, exist_ok=True)
                    shutil.copystat(os.path.join(new, name), target)
                compare(inner)
            elif now in (stat.S_IFREG, stat.S_IFLNK) and (
                was != now or not _same(os.path.join(old, name), os.path.join(new, name))
            ):
                os.makedirs(os.path.dirname(target), exist_ok=True)
                shutil.copy2(os.path.join(new, name), target, follow_symlinks=False)

    compare("")
    with open(os.path.join(out, "removed"), "wb") as listed:
        listed.write(b"".join(os.fsencode(path) + b"\0" for path in sorted(removed)))


if __name__ == "__main__":
    write(*sys.argv[1:4])
