"""The names of a repository's deploy key files and the label its private key is encrypted with: shared by
github.py, which makes the keys, and git_ssh.py, which uses them and loads nothing it does not need."""

from __future__ import annotations


def name(rid: str, extension: str) -> str:
    """<owner>__<repo> and the extension: .key (private key, encrypted), .pub (public key), .name (spelling)."""
    return rid.replace("/", "__") + extension


def label(rid: str) -> str:
    """Vault label of a repository's private key."""
    return f"deploy-key:{rid}"
