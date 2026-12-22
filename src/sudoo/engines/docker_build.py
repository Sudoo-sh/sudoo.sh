"""Building an image on this server, for a framework whose instances run an image of their own.

The build runs in a BuildKit container with a memory limit: a plain `docker build` has none, and a build that takes the
server's memory takes the instances with it. The container exists only while something is built. Its cache is a volume
that stays, so the next build is faster, up to the size the caller gives.

What to build is a bake definition (docs.docker.com/build/bake), given to Docker on its standard input.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from sudoo.core.shared import SharedLock

if TYPE_CHECKING:
    from sudoo.core.jobs import Job

BUILDER = "sudoo-builder"
LABEL_FRAMEWORK = "sh.sudoo.framework"  # on every image built here: which framework's it is

_ONE_AT_A_TIME = SharedLock("image-build")


@dataclass(frozen=True, slots=True)
class BuiltImage:
    reference: str
    created: float  # Unix time


def docker(*args: str, timeout: float = 60) -> subprocess.CompletedProcess[str]:
    """Run the docker command line (replaced by the tests)."""
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout)


def present(reference: str) -> bool:
    return docker("image", "inspect", "--format", "{{.Id}}", reference).returncode == 0


def build(
    job: Job, definition: Mapping[str, Any], folders: Iterable[Path], *, memory: str, cache_gb: int, timeout: float
) -> None:
    """Build what `definition` describes and load it into this server's Docker. `folders`: those the build may read,
    and nothing else of the server. One build at a time: two would need twice the memory."""
    with _ONE_AT_A_TIME:
        # an earlier builder may be left from a panel that was stopped, or have another limit; its cache is kept
        job.run_unchecked(["docker", "buildx", "rm", "--keep-state", "--force", BUILDER], timeout=120)
        try:
            job.run(
                ["docker", "buildx", "create", "--name", BUILDER, "--driver", "docker-container",
                 "--driver-opt", f"memory={memory}", "--driver-opt", f"memory-swap={memory}",
                 "--driver-opt", "restart-policy=no"],
                timeout=120,
            )  # fmt: skip
            allowed = [part for folder in folders for part in ("--allow", f"fs.read={folder}")]
            job.run(
                ["docker", "buildx", "bake", "--builder", BUILDER, "--file", "-", "--load", "--progress", "plain",
                 *allowed],
                timeout=timeout,
                input=json.dumps(definition),
            )  # fmt: skip
        finally:
            job.run_unchecked(
                ["docker", "buildx", "prune", "--builder", BUILDER, "--force", "--max-used-space", f"{cache_gb}gb"],
                timeout=600,
            )
            job.run_unchecked(["docker", "buildx", "rm", "--keep-state", "--force", BUILDER], timeout=120)


def built(framework_id: str) -> list[BuiltImage]:
    """The images built for a framework that are on this server."""
    listed = docker(
        "image", "ls", "--no-trunc", "--filter", f"label={LABEL_FRAMEWORK}={framework_id}",
        "--format", "{{.Repository}}:{{.Tag}}",
    )  # fmt: skip
    found = []
    for reference in dict.fromkeys(listed.stdout.split()):
        created = docker("image", "inspect", "--format", "{{.Metadata.LastTagTime.Unix}}", reference)
        text = created.stdout.strip()
        if created.returncode == 0 and text.lstrip("-").isdigit():
            found.append(BuiltImage(reference, float(text)))
    return found


def remove(reference: str) -> bool:
    """Remove an image. Never forced: Docker refuses while a container, running or stopped, still uses it."""
    return docker("image", "rm", reference, timeout=300).returncode == 0
