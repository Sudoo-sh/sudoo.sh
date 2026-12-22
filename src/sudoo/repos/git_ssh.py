"""SSH command for git (GIT_SSH_COMMAND): connects with the deploy key of the repository being fetched.

git runs:  python -m sudoo.repos.git_ssh [options] git@github.com "git-upload-pack 'owner/repo.git'"
The repository is read from the last argument. Only repositories with a deploy key are fetched over SSH (see
github.configure_git), so a missing key is an error, reported in the job log.

The private key is stored encrypted (core/vault.py). For the length of one SSH connection it is decrypted into a
memory-backed temporary file readable by root only, then deleted.

git starts this once per connection, so it loads only what it uses: the folders come from the environment
(github.configure_git puts them there), and the panel's settings are read only when they are missing.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

from sudoo.core import sealed
from sudoo.repos import key_files

KEYS_ENV, VAULT_ENV, MEMORY_ENV = "SUDOO_GIT_KEYS_DIR", "SUDOO_GIT_VAULT_KEY_FILE", "SUDOO_GIT_MEMORY_DIR"


class Places(NamedTuple):
    """Where the keys are: the folder with known_hosts and deploy/, the vault key, the memory-backed folder."""

    keys: Path
    vault_key: Path
    memory: Path


def places() -> Places:
    given = [os.environ.get(name) for name in (KEYS_ENV, VAULT_ENV, MEMORY_ENV)]
    if all(given):
        return Places(*(Path(str(value)) for value in given))
    from sudoo.config import settings

    return Places(settings.keys_dir, settings.vault_key_file, settings.memory_dir)


def repository(remote_command: str) -> str:
    """'owner/repo' (lower case) from git's remote command."""
    match = re.search(r"'/?([^']+?)(?:\.git)?/?'", remote_command)
    return match.group(1).lower() if match else "(unknown)"


def private_key(where: Places, rid: str) -> bytes:
    stored = where.keys / "deploy" / key_files.name(rid, ".key")
    if not stored.exists():
        sys.exit(f"no deploy key for {rid}")
    try:
        key = where.vault_key.read_bytes()
    except OSError as error:
        sys.exit(f"the vault key cannot be read ({error.__class__.__name__})")
    if len(key) != sealed.KEY_BYTES:
        sys.exit(f"{where.vault_key} is not a valid vault key")
    try:
        return sealed.open_sealed(key, stored.read_text(), key_files.label(rid))
    except sealed.VaultError as error:
        sys.exit(str(error))


def main(args: list[str]) -> int:
    where = places()
    plain = private_key(where, repository(args[-1]))
    with tempfile.NamedTemporaryFile(dir=where.memory) as key:  # created with mode 600
        key.write(plain)
        key.flush()
        return subprocess.call(
            [
                "ssh",
                "-i",
                key.name,
                "-o",
                "IdentitiesOnly=yes",
                "-o",
                f"UserKnownHostsFile={where.keys / 'known_hosts'}",
                "-o",
                "StrictHostKeyChecking=accept-new",
                "-o",
                "ConnectTimeout=15",
                *args,
            ]
        )


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
