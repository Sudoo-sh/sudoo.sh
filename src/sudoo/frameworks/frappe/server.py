"""Whether this server can make an instance: its image is built here, which needs a new enough Docker, buildx, memory and
disk. Asked before a creation starts, so that nobody waits for a build that has to fail (FRAPPE_CHECK_SERVER). Memory and
disk are asked for again before every build, also one for an instance that exists."""

from __future__ import annotations

import logging
import subprocess
from dataclasses import replace

from sudoo.config import Settings, memory_bytes
from sudoo.engines import docker_build

from ..base import ServerProblem

log = logging.getLogger(__name__)

GB = 1024**3


def _size(value: int) -> str:
    return f"{value / GB:.1f} GB"


def _lower(setting: str) -> str:
    return (
        f"An administrator can lower what is needed with the setting {setting}; with too little, preparing it can fail."
    )


def problem(settings: Settings) -> ServerProblem | None:
    """The first reason this server cannot build an image now; None when nothing speaks against it."""
    from sudoo.instances import integrity  # late: it uses the frameworks

    if not settings.frappe_check_server:
        return None
    # what people read names no tool of the server; the log and the admin guide do
    if settings.frappe_build_network == "filtered" and not integrity.isolated_networks():
        log.warning("new Frappe instances are refused: FRAPPE_BUILD_NETWORK=filtered needs Docker 28 or later")
        return ServerProblem(
            "server_version",
            "This server's software is too old to keep the building of an instance away from the server's own network. An "
            "administrator can update it (the admin guide says to which version).",
        )
    if not _can_build():
        return ServerProblem(
            "build_tool",
            "This server cannot build instances now. An administrator finds the reason in the panel's log.",
        )
    return _room(settings, settings.frappe_build_disk_gb, "make this instance")


def update_problem(settings: Settings) -> ServerProblem | None:
    """Why this server has no room now to build new code for an instance that exists; None when it has."""
    if not settings.frappe_check_server:
        return None
    disk = settings.frappe_update_disk_gb or settings.frappe_build_disk_gb
    setting = "FRAPPE_UPDATE_DISK_GB" if settings.frappe_update_disk_gb else "FRAPPE_BUILD_DISK_GB"
    found = _room(settings, disk, "build the new code", setting)
    return found and replace(found, wait=settings.frappe_build_wait_hours * 3600)


def _room(
    settings: Settings, disk_gb: int, doing: str, disk_setting: str = "FRAPPE_BUILD_DISK_GB"
) -> ServerProblem | None:
    from sudoo.instances import restore_preview  # late: it uses the frameworks

    memory, free = memory_bytes(settings.frappe_build_memory), restore_preview.free_memory()
    if free is not None and free < memory:
        return ServerProblem(
            "memory",
            f"This server has too little free memory to {doing}: {_size(memory)} are needed, "
            f"{_size(free)} are free. Pause instances nobody uses, or try again later. {_lower('FRAPPE_BUILD_MEMORY')}",
            memory,
            free,
            setting="FRAPPE_BUILD_MEMORY",
        )
    disk, left = disk_gb * GB, restore_preview.free_disk()
    if left < disk:
        return ServerProblem(
            "disk",
            f"This server has too little free disk to {doing}: {_size(disk)} are needed, "
            f"{_size(left)} are free. Delete instances or backups that are no longer needed, or give the server more disk. "
            f"{_lower(disk_setting)}",
            disk,
            left,
            setting=disk_setting,
        )
    return None


def _can_build() -> bool:
    try:
        answer = docker_build.docker("buildx", "version")
    except (OSError, subprocess.TimeoutExpired) as error:
        log.warning("docker buildx does not answer: %r", error)
        return False
    if answer.returncode:
        log.warning("docker buildx does not answer: %s", answer.stderr.strip()[-300:])
    return answer.returncode == 0
