"""Deleting a project together with its instances (PROJECT_DELETE_WITH_INSTANCES, off by default).

With the setting off, a project can only be deleted once it has no instances (web/v1/projects.py). With it on, the
roles PROJECT_DELETE_WITH_INSTANCES_ROLE names ("admins": administrators and super admins, the default;
"super_admins": super admins only) may delete a project and all its instances in one job. The request itself is
checked in web/v1/projects.py: the project's name typed, production confirmed as an instance deletion asks for it, a
fresh "Confirm it's you" window (web/credential_gate.py) and, for an account without a second factor, a code sent by
e-mail as well.

The job (run) deletes the instances one by one, each with the panel's usual instance deletion (an instance job of its
own running instances/operations.delete, so each gets its deletion backup and appears in its history), then the
project. The first instance that cannot be deleted stops it: the project and the instances not reached yet are kept,
and the job's error names that instance and why. Each instance deleted, the stop and the project deleted are in the
audit log, with the person who asked.
"""

from __future__ import annotations

import time
from typing import Any

from sudoo import projects, roles
from sudoo.config import settings
from sudoo.core import audit, events, jobs
from sudoo.core.jobs import Job, JobError
from sudoo.instances import integrity, operations, stages, store
from sudoo.limits import quotas

ROLES = {"admins": roles.ADMINISTRATORS, "super_admins": frozenset({"super_admin"})}
"""Who may delete a project with its instances, by PROJECT_DELETE_WITH_INSTANCES_ROLE."""
POLL_SECONDS = 1.0


def job_key(project_id: str) -> str:
    """The job's "instance": a panel job (core/jobs.is_panel_job), one at a time per project."""
    return f"project:{project_id}"


def enabled() -> bool:
    return bool(settings.project_delete_with_instances)


def role_may(role: str) -> bool:
    """Whether `role` may delete a project with its instances (an unknown setting value: super admins only)."""
    return role in ROLES.get(str(settings.project_delete_with_instances_role), ROLES["super_admins"])


def rows(project_id: str) -> list[dict[str, Any]]:
    """The project's instances as the confirmation lists them: name, stage, branch, production, and what would keep
    one from being deleted now (`blocked`: None, "creating", "elsewhere" or "busy")."""
    found = []
    for name in projects.instances(project_id):
        creating = jobs.creating(name) is not None
        local = store.exists(name)
        env = store.read_env(name) if local else {}
        blocked = "creating" if creating else "elsewhere" if not local else "busy" if jobs.unfinished(name) else None
        found.append(
            {
                "name": name,
                "stage": stages.of(env) if local else None,
                "production": stages.is_production(env) if local else False,
                "branch": env.get("GIT_BRANCH") or "",
                "blocked": blocked,
                "unfinished": local and integrity.unfinished(name),  # a copy: no backup of what it holds now
            }
        )
    return found


BLOCKED = {
    "creating": "{name} is still being created",
    "elsewhere": "{name} runs on another server (delete it there first)",
    "busy": "{name} is busy with another job",
}


def blockers(found: list[dict[str, Any]]) -> list[str]:
    """What keeps the deletion from starting, in words (empty: nothing)."""
    return [BLOCKED[row["blocked"]].format(name=row["name"]) for row in found if row["blocked"]]


def forget(project_id: str) -> None:
    """After the project is removed: its build history and explanations go, and the lists hear of it."""
    from sudoo.explain import service as explain
    from sudoo.projects import builds

    builds.forget_project(project_id)
    from sudoo.projects import health

    health.forget(project_id)
    explain.forget_project(project_id)
    events.publish("project", project_id)


def run(job: Job, project_id: str, names: list[str], label: str) -> None:
    """Delete `names` one by one (each its own instance deletion job, waited for), then the project. `label`: the
    project's name and repository, for the messages."""
    job.expect(len(names) + 1)
    done: list[str] = []
    for name in names:
        job.step(f"Deleting {name}")
        child = jobs.start(name, "Delete instance (project deleted)", "delete", operations.delete, name, user=job.user)
        job.note(f"{name}: deletion job {child.id}")
        while child.finished is None:
            time.sleep(POLL_SECONDS)
        if child.status != "success":
            reason = (child.hint or "its deletion job failed").strip()
            kept = [n for n in names if n not in done]
            audit.record(job.user, None, "project deletion stopped", name, ok=False, detail=f"{project_id}: {reason}")
            raise JobError(
                f"{name} could not be deleted: {reason} (job {child.id}). The deletion stopped there: the project "
                f"{label} is kept, with {', '.join(kept)}." + (f" Already deleted: {', '.join(done)}." if done else "")
            )
        done.append(name)
        audit.record(job.user, None, "instance deleted with its project", name, detail=project_id)
    job.step("Deleting the project")
    with quotas.LOCK, projects.LOCK:  # the locks of a creation: a new instance is either seen here or refused after
        left = projects.instances(project_id)
        if left:
            audit.record(job.user, None, "project deletion stopped", None, ok=False, detail=f"{project_id}: new {left}")
            raise JobError(
                f"New instances joined the project while it was being deleted ({', '.join(left)}), so the project "
                f"{label} is kept. Delete it again to remove them too."
            )
        projects.remove(project_id)
    forget(project_id)
    audit.record(job.user, None, "project deleted", None, detail=f"{label}, with {len(done)} instances")
    job.note(f"Project {label} deleted" + (f", with {', '.join(done)}." if done else "."))
