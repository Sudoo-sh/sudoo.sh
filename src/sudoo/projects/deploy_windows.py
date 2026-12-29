"""Deploy windows: when pushes are applied to a branch's instances, so production (or any branch) only changes at
agreed times (projects/deploy_policy.py does the maths).

The policy ({"timezone", "windows", "freezes"}) is set on four levels, the lower winning unless a higher one locked it
(layered.py, the pattern of Open Odoo's settings):

    server      nothing restricted (every push applies at once, as before)
    project     project["deploy_windows"] = {"policy", "locked", "stages": {stage: {"policy", "locked"}},
                "changed_by", "changed_at"}
    stage       the project's value for one stage (production, staging, development)
    branch      project["branches"][branch]["deploy_windows"] = {"policy", "changed_by", "changed_at"}

A policy of None inherits. A lock (on the project, or on a stage for its branches) keeps every level below on its
policy; their own value is ignored and refused when written.

What happens to a push (triggers.request_update): while DEPLOY_WINDOWS_ENABLED is on and the branch's policy is closed
now (outside every window, or in a freeze), the push is received but not applied: the instance gets a "waiting"
document (collection "deploy_waiting", one per instance: the pushes, the commits between what runs and what was pushed,
read from GitHub in the background without touching the running code, the newest head, who pushed), an audit entry and
a bell notification. tick() (every DEPLOY_WINDOW_CHECK_SECONDS, watch_forever) applies the newest code of each waiting
instance the usual way (operations.update_code: backup first, update, put back on failure) once the window opens;
several pushes become one update with all their commits listed. A locked branch, an unlinked panel past its deadline,
or a busy instance keeps waiting until the next check. An instance of another server waits the same way; its agent is
asked for the update when the window opens (while that server is offline, it goes on waiting).

An instance whose code is a set of apps (instances/app_updates.py) has no branch: the window of its stage applies, else the
project's, to updates nobody asked for. Its waiting document has the branch "", and no commits are read for it.

    "Apply at"   schedule(): an update at a chosen time, on a waiting update or on any branch (instances.update). A time
                 outside the windows needs deploys.force and a reason (web/v1/deploy_windows.py). At its time it runs
                 whatever the windows say then (it was checked when it was chosen); the person who scheduled it and the
                 project's admins get the result by e-mail and in the bell (job_ended).
    "Apply now"  apply(): at once. Inside a window instances.update is enough; while it is closed it needs deploys.force,
                 a reason (DEPLOY_FORCE_REQUIRES_REASON) and, for production, "Confirm it's you"; it is audit-logged and
                 the project's admins are told (notify_forced).

Every update applied through here is kept in the project's deploy log (collection "deploy_log", the last LOG_KEPT) and
marked on its build (projects/builds.py: "deploy" = {"kind", "by", "reason"}; kinds window, scheduled, forced, now).
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sudoo import layered, projects
from sudoo.config import settings
from sudoo.core import audit, jobs
from sudoo.core.coalesce import Coalesced
from sudoo.core.jobs import Job
from sudoo.instances import app_updates, stages, store
from sudoo.projects import app_instances, deploy_policy
from sudoo.storage import Document, storage

KEY = "deploy_windows"
WAITING = "deploy_waiting"
LOG = "deploy_log"
LOG_KEPT = 50
PUSHES_KEPT = 50
COMMITS_SHOWN = 50
STAGES = (stages.PRODUCTION, stages.STAGING, stages.DEVELOPMENT)
KINDS = ("window", "scheduled", "forced", "now")
EMPTY: deploy_policy.Policy = {"timezone": None, "windows": [], "freezes": []}
TITLES = {
    "window": "Update in the deploy window",
    "scheduled": "Scheduled update",
    "forced": "Update forced outside the deploy window",
    "now": "Apply now",
}


def now() -> datetime:
    """The current moment (UTC); tests set it."""
    return datetime.now(UTC)


def later(fn: Callable[[], object]) -> None:
    """Run `fn` in the background (reading the waiting commits never holds up a webhook); tests run it at once."""
    threading.Thread(target=fn, daemon=True, name="deploy-window-commits").start()


_READING = Coalesced(lambda fn: later(fn))  # one reader per instance, however many pushes wait


def iso(value: datetime | float | None) -> str | None:
    if value is None:
        return None
    moment = value if isinstance(value, datetime) else datetime.fromtimestamp(float(value), UTC)
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------- the levels


def zone_for(policy: Mapping[str, Any]) -> ZoneInfo:
    """The policy's own time zone, else DEPLOY_WINDOW_TIMEZONE, else TIMEZONE."""
    return ZoneInfo(str(policy.get("timezone") or settings.deploy_window_timezone or settings.timezone))


def project_own(project: Mapping[str, Any]) -> dict[str, Any]:
    found = project.get(KEY) or {}
    own_stages = found.get("stages") or {}
    return {
        "policy": found.get("policy"),
        "locked": bool(found.get("locked")),
        "stages": {
            stage: {
                "policy": (own_stages.get(stage) or {}).get("policy"),
                "locked": bool((own_stages.get(stage) or {}).get("locked")),
            }
            for stage in STAGES
        },
    }


def branch_own(project: Mapping[str, Any], branch: str) -> dict[str, Any]:
    found = (((project.get("branches") or {}).get(branch) or {}).get(KEY)) or {}
    return {"policy": found.get("policy")}


def _text(policy: Mapping[str, Any] | None) -> str | None:
    return None if policy is None else json.dumps(policy, sort_keys=True)


@dataclass(frozen=True, slots=True)
class Resolved:
    """The policy that applies, the level it comes from, the level whose lock binds the levels below, and the levels
    whose own policy a lock above did not allow."""

    policy: deploy_policy.Policy
    source: str
    locked_by: str | None = None
    ignored: tuple[str, ...] = field(default_factory=tuple)


def _resolve(project: Mapping[str, Any] | None, stage: str | None, branch: str | None) -> Resolved:
    levels: list[tuple[str, str | None]] = [("server", _text(EMPTY))]
    locks: dict[str, bool] = {}
    if project is not None:
        own = project_own(project)
        levels.append(("project", _text(own["policy"])))
        locks["project"] = own["locked"]
        if stage in STAGES:
            levels.append(("stage", _text(own["stages"][stage]["policy"])))
            locks["stage"] = own["stages"][stage]["locked"]
            if branch:
                levels.append(("branch", _text(branch_own(project, branch)["policy"])))
    found = layered.resolve(levels, locks)
    return Resolved(json.loads(found.value), found.source, found.locked_by, found.ignored)


def resolved(project: Mapping[str, Any] | None, branch: str | None) -> Resolved:
    """The policy of `branch` (through its stage and the project)."""
    if project is None or not branch:
        return _resolve(project, None, None)
    return _resolve(project, projects.branch_stage(project, branch), branch)


def bound(project: Mapping[str, Any], level: str, stage: str | None = None) -> Resolved:
    """The levels above `level` ("project", "stage" or "branch" of `stage`): its locked_by says whether it may have its
    own policy (None: free)."""
    if level == "project":
        return _resolve(None, None, None)
    if level == "stage":
        return _resolve(project, None, None)
    return _resolve(project, stage, None)


# ---------------------------------------------------------------- changing the levels


def _stamped(values: Mapping[str, Any], user: str) -> dict[str, Any]:
    kept = {k: v for k, v in values.items() if v not in (None, False)}
    if kept.get("policy") is not None:
        kept["policy"] = deploy_policy.clean(kept["policy"])
    return {**kept, "changed_by": user, "changed_at": int(time.time())}


def change_project(project_id: str, values: Mapping[str, Any], user: str) -> dict[str, Any]:
    """Set the project's own {"policy"?, "locked"?} (keys left out are kept; a policy of None inherits). Values must
    be cleaned already."""

    def update(project: dict[str, Any]) -> dict[str, Any]:
        found = dict(project.get(KEY) or {})
        own = {k: found.get(k) for k in ("policy", "locked")} | {
            k: values[k] for k in ("policy", "locked") if k in values
        }
        project[KEY] = {**_stamped(own, user), "stages": found.get("stages") or {}}
        return project

    projects.change(project_id, update)
    return project_own(projects.get(project_id) or {})


def change_stage(project_id: str, stage: str, values: Mapping[str, Any], user: str) -> dict[str, Any]:
    """Set one stage's {"policy"?, "locked"?} in the project."""

    def update(project: dict[str, Any]) -> dict[str, Any]:
        found = dict(project.get(KEY) or {})
        own_stages = dict(found.get("stages") or {})
        before = own_stages.get(stage) or {}
        own = {k: before.get(k) for k in ("policy", "locked")} | {
            k: values[k] for k in ("policy", "locked") if k in values
        }
        own_stages[stage] = _stamped(own, user)
        project[KEY] = {**found, "stages": own_stages}
        return project

    projects.change(project_id, update)
    return project_own(projects.get(project_id) or {})


def change_branch(project_id: str, branch: str, values: Mapping[str, Any], user: str) -> dict[str, Any]:
    """Set the branch's own {"policy"} (None inherits)."""

    def update(project: dict[str, Any]) -> dict[str, Any]:
        found = dict(project.get("branches") or {})
        entry = dict(found.get(branch) or {})
        entry[KEY] = _stamped({"policy": values.get("policy")}, user)
        found[branch] = entry
        project["branches"] = found
        return project

    projects.change(project_id, update)
    return branch_own(projects.get(project_id) or {}, branch)


def changed(project: Mapping[str, Any], branch: str | None = None) -> tuple[str | None, int | None]:
    found = (((project.get("branches") or {}).get(branch) or {}).get(KEY) or {}) if branch else (project.get(KEY) or {})
    return found.get("changed_by"), found.get("changed_at")


# ---------------------------------------------------------------- what applies now


def _describe(policy: Mapping[str, Any], at: datetime | None = None) -> dict[str, Any]:
    found = deploy_policy.describe(policy, zone_for(policy), at or now())
    if not settings.deploy_windows_enabled:  # the feature is off: nothing is restricted
        found |= {"open": True, "status": "open", "freeze": None, "next_opening": at or now()}
    return found | {"next_opening": iso(found["next_opening"]), "enabled": bool(settings.deploy_windows_enabled)}


def _applying(name: str) -> tuple[Mapping[str, Any], str, deploy_policy.Policy] | None:
    """(project, branch, policy) for new code of instance `name`; None when no window can restrict it. An instance whose
    code is a set of apps has no branch: its stage's policy applies, or the project's."""
    from sudoo.projects import access

    project, branch = access.scope_of_instance(name)
    if project is None:
        return None
    if branch:
        return project, branch, resolved(project, branch).policy
    if app_updates.has_apps(name):
        return project, "", _resolve(project, stages.of(store.read_env(name)), None).policy
    return None


def closed_now(name: str) -> dict[str, Any] | None:
    """What the policy of instance `name` says when it is closed now (status, next opening, freeze); None when pushes
    may be applied (no policy, an open window, the feature off)."""
    if not settings.deploy_windows_enabled:
        return None
    applying = _applying(name)
    if applying is None:
        return None
    policy = applying[2]
    if not deploy_policy.restricted(policy):
        return None
    found = _describe(policy)
    return None if found["open"] else found


def _summary(doc: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if not doc:
        return None
    commits = list(doc.get("commits") or [])[:COMMITS_SHOWN]
    pushes = list(doc.get("pushes") or [])
    scheduled = doc.get("scheduled")
    return {
        "instance": doc.get("instance"),
        "since": iso(doc.get("since")),
        "head": doc.get("head"),
        "pushes": _held(doc),
        "count": len(doc.get("commits") or []) or len(pushes),
        "commits": commits,
        "scheduled": (
            {
                "at": iso(scheduled["at"]),
                "by": scheduled.get("by"),
                "reason": scheduled.get("reason") or "",
                "forced": bool(scheduled.get("forced")),
            }
            if scheduled
            else None
        ),
    }


def branch_instances(project: Mapping[str, Any], branch: str) -> list[str]:
    return sorted(n for n in projects.by_branch(str(project["id"])).get(branch, []) if store.exists(n))


def waiting_of(project: Mapping[str, Any], branch: str) -> dict[str, Any] | None:
    """What waits on the branch (its first instance that has something waiting)."""
    for name in sorted(projects.by_branch(str(project["id"])).get(branch, [])):  # of every server
        doc = storage().get(WAITING, name)
        if doc:
            return _summary(doc)
    return None


def branch_state(project: Mapping[str, Any], branch: str, at: datetime | None = None) -> dict[str, Any]:
    """The branch's policy, where it comes from, what it means now and what waits."""
    found = resolved(project, branch)
    return {
        **_describe(found.policy, at),
        "policy": found.policy,
        "source": found.source,
        "locked_by": found.locked_by,
        "ignored": list(found.ignored),
        "waiting": waiting_of(project, branch),
    }


def waiting_in(project: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Every instance of the project with something waiting, as {"branch", ...summary}."""
    found = []
    members = set(projects.instances(str(project["id"])))
    for name, doc in sorted(storage().all(WAITING).items()):
        if name in members:
            found.append({"branch": doc.get("branch"), **(_summary(doc) or {})})
    return found


# ---------------------------------------------------------------- holding a push


def read_commits(name: str) -> list[dict[str, str]]:
    """The commits on GitHub that instance `name` does not run yet (newest first, at most COMMITS_SHOWN): a fetch into
    its clone, which leaves the running code as it is."""
    from sudoo.core.shell import capture
    from sudoo.repos.gitrepo import git

    addons = store.addons_dir(name)
    if (elsewhere := app_instances.waiting(name)) is not None:  # no clone of its own: the panel's copy
        addons, waiting = elsewhere
    else:
        if not (addons / ".git").exists():
            return []
        capture(git(addons, "fetch", "origin"), timeout=300)
        waiting = "HEAD..@{upstream}"
    out = capture(git(addons, "log", f"-{COMMITS_SHOWN}", "--format=%H%x1f%s%x1f%an%x1f%aI", waiting, "--"))
    found = []
    for line in out.splitlines():
        sha, subject, author, when = (line.split("\x1f") + ["", "", "", ""])[:4]
        if sha:
            found.append({"sha": sha[:7], "full_sha": sha, "subject": subject[:200], "author": author[:100],
                          "when": when})  # fmt: skip
    return found


def _head(project: Mapping[str, Any], branch: str) -> str | None:
    from sudoo.projects import branches

    try:
        found, _, error = branches.heads(project, refresh=True)
    except Exception:  # noqa: BLE001 - the head is only shown; the update fetches it again
        return None
    return None if error else found.get(branch)


def hold(name: str, reason: str, pusher: Mapping[str, str] | None = None) -> bool:
    """triggers.request_update: keep the push for instance `name` until its deploy window opens. True when it was held
    (nothing is started now), False when it may be applied now."""
    if not settings.deploy_windows_enabled:
        return False
    from sudoo.instances import deploy_queue

    applying = _applying(name)
    if applying is None:
        return False
    project, branch, policy = applying
    if not deploy_policy.restricted(policy) or deploy_policy.state_at(policy, zone_for(policy), now())["open"]:
        return False
    at = now().timestamp()
    started: list[float] = []

    def update(found: Document | None) -> Document:
        doc = dict(found or {"instance": name, "project": project["id"], "branch": branch, "since": at, "pushes": [],
                             "commits": [], "head": None, "scheduled": None})  # fmt: skip
        if found is None:
            started.append(at)
        if reason != deploy_queue.FOUND or not doc.get("pushes"):  # a regular check is not one more push
            doc["pushes"] = [*doc.get("pushes", []), {"at": at, "reason": reason[:200]}][-PUSHES_KEPT:]
            doc["count"] = _held(found) + 1
        if pusher:
            doc["pusher"] = dict(pusher)
        return doc

    storage().change(WAITING, name, update)
    if branch:
        _READING.ask(name, lambda: _record_commits(name, project, branch))
    shown = _describe(policy)
    audit.record("system", None, "automatic update waiting for the deploy window", name,
                 detail=f"{reason[:120]}; opens {shown['next_opening'] or 'not within a year'}")  # fmt: skip
    if started:
        _tell("deploy_waiting", f"deploy-wait-{name}-{int(at)}", project, branch, name,
              f"Waiting for the deploy window on {branch}" if branch else f"Waiting for the deploy window of {name}",
              f"Opens {shown['next_opening']} ({shown['timezone']})." if shown["next_opening"] else
              "No deploy window opens within a year.", "system")  # fmt: skip
    return True


def _held(doc: Mapping[str, Any] | None) -> int:
    """How many pushes a waiting document covers; only the newest PUSHES_KEPT are listed in it."""
    return max(int((doc or {}).get("count") or 0), len((doc or {}).get("pushes") or []))


def _record_commits(name: str, project: Mapping[str, Any], branch: str) -> None:
    head = _head(project, branch)
    if head:
        storage().change(WAITING, name, lambda doc: None if doc is None else {**doc, "head": head})
    try:
        found = read_commits(name)
    except Exception as error:  # noqa: BLE001 - only the list shown; the update reads GitHub again
        print(f"deploy windows: commits of {name} not read: {error!r}", flush=True)
        return

    def update(doc: Document | None) -> Document | None:
        return None if doc is None else {**doc, "commits": found}

    storage().change(WAITING, name, update)


def forget(name: str) -> None:
    """The instance was updated another way (a push inside the window): nothing waits for it any more."""
    storage().delete(WAITING, name)


# ---------------------------------------------------------------- applying


def _log(project_id: str, entry: Mapping[str, Any]) -> None:
    def update(found: Document | None) -> Document:
        entries = [dict(entry), *((found or {}).get("entries") or [])][:LOG_KEPT]
        return {"entries": entries}

    storage().change(LOG, project_id, update)


def log_of(project_id: str) -> list[dict[str, Any]]:
    """The project's updates applied through deploy windows, newest first."""
    return list((storage().get(LOG, project_id) or {}).get("entries") or [])


def apply(name: str, kind: str, by: str = "system", reason: str = "") -> tuple[Job | None, str | None]:
    """Start the update of instance `name` now (`kind`: window, scheduled, forced or now): the job, or (None, why it
    did not start: None when the instance is busy). What waited for it is dropped once the job started."""
    from sudoo import triggers

    doc = storage().get(WAITING, name) or {}
    details: dict[str, Any] = {
        "build": "push" if doc.get("pushes") else "manual",
        "deploy": {"kind": kind, "by": by, "reason": reason},
    }
    if doc.get("pusher"):
        details["pusher"] = doc["pusher"]
    pushes = _held(doc)
    if pushes > 1:
        details["held_pushes"] = pushes  # its build says how many pushes it covers
    why = f"{pushes} push(es) waited" if pushes else "no push waited"
    job, refused = triggers.start_update(name, why, details, user=by, action=TITLES[kind], queue=False)
    if job is None:
        from sudoo.instances import deploy_queue

        if refused is None and deploy_queue.item_of(name) is not None:  # it waits for room on the server now
            forget(name)
            return None, "waiting for room on the server"
        return None, refused
    forget(name)
    project_id = str(store.read_env(name).get("PROJECT", ""))
    if project_id:
        _log(project_id, {"at": time.time(), "branch": projects.branch_of(name), "instance": name, "kind": kind,
                          "by": by, "reason": reason, "commits": len(doc.get("commits") or []) or pushes,
                          "head": doc.get("head"), "job": job.id})  # fmt: skip
    return job, None


def _blocked(name: str) -> bool:
    from sudoo import link_deadline
    from sudoo.projects import access

    return access.instance_lock(name) is not None or link_deadline.restricted()


def _ask_its_server(name: str) -> bool:
    """The update of an instance of another server, whose agent runs it. False while that server cannot be reached:
    the update goes on waiting."""
    from sudoo.premium import servers

    if not servers.reference(servers.server_of(name)).get("online"):
        return False
    servers.request_update(name, "the deploy window opened")
    audit.record("system", None, "waiting update passed to its server", name)
    forget(name)
    return True


def tick() -> list[str]:
    """Apply what may be applied now: scheduled updates whose time came, and waiting pushes whose window opened (or
    every waiting push while DEPLOY_WINDOWS_ENABLED is off). Returns the instances started."""
    from sudoo.premium import servers

    started = []
    at = now()
    for name, doc in sorted(storage().all(WAITING).items()):
        if not servers.exists(name):
            forget(name)
            continue
        scheduled = doc.get("scheduled")
        if scheduled:
            if float(scheduled["at"]) > at.timestamp():
                continue
            kind, by, reason = "scheduled", str(scheduled.get("by") or "system"), str(scheduled.get("reason") or "")
        else:
            if servers.env(name).get("AUTO_UPDATE") != "true" or app_updates.refused(name):
                forget(name)  # automatic updates were switched off since: the push is not applied by itself
                continue
            if settings.deploy_windows_enabled:
                applying = _applying(name)
                policy = applying[2] if applying else EMPTY
                if not deploy_policy.state_at(policy, zone_for(policy), at)["open"]:
                    continue
            kind, by, reason = "window", "system", ""
        if _blocked(name):
            continue
        if not store.exists(name):
            if _ask_its_server(name):
                started.append(name)
            continue
        job, _ = apply(name, kind, by, reason)
        if job is not None:
            started.append(name)
    return started


def watch_forever() -> None:
    """Background loop (background.py): tick() every DEPLOY_WINDOW_CHECK_SECONDS."""
    while True:
        time.sleep(max(15, int(settings.deploy_window_check_seconds)))
        try:
            tick()
        except Exception as error:  # noqa: BLE001 - one bad document never stops the next check
            print(f"deploy windows: check failed: {error!r}", flush=True)


# ---------------------------------------------------------------- scheduling


def schedule(project: Mapping[str, Any], branch: str, at: datetime, by: str, reason: str, forced: bool) -> list[str]:
    """Schedule the update of the branch's instances at `at` (checked by the caller). Returns the instances."""
    names = branch_instances(project, branch)
    if not names:
        raise ValueError(f"{branch} has no instance to update.")
    wanted = {"at": at.timestamp(), "by": by, "reason": reason, "forced": forced, "set_at": time.time()}
    for name in names:

        def update(found: Document | None, name: str = name) -> Document:
            doc = dict(found or {"instance": name, "project": project["id"], "branch": branch, "since": time.time(),
                                 "pushes": [], "commits": [], "head": None})  # fmt: skip
            doc["scheduled"] = wanted
            return doc

        storage().change(WAITING, name, update)
    return names


def cancel_schedule(project: Mapping[str, Any], branch: str) -> list[str]:
    """Drop the branch's scheduled update; a waiting push stays waiting for its window."""
    names = []
    for name in branch_instances(project, branch):

        def update(found: Document | None) -> Document | None:
            if found is None:
                return None
            doc = {**found, "scheduled": None}
            return doc if doc.get("pushes") else None

        if (storage().get(WAITING, name) or {}).get("scheduled"):
            names.append(name)
        storage().change(WAITING, name, update)
    return names


# ---------------------------------------------------------------- telling people


def _tell(kind: str, item_id: str, project: Mapping[str, Any], branch: str, name: str, title: str, text: str,
          by: str) -> None:  # fmt: skip
    try:
        from sudoo.notifications import centre

        centre.record(item_id, kind, project, branch, instance=name, title=title, text=text[:500], by=by[:100])
    except Exception as error:  # noqa: BLE001 - a notification never changes the update
        print(f"deploy windows: notification {kind} of {name}: {error!r}", flush=True)


def _mail(address: str, key: str, account: Mapping[str, Any], **values: Any) -> bool:
    from sudoo.projects import notices

    return notices._send(address, key, account, **values)


def _recipients(project: Mapping[str, Any], also: str | None = None) -> list[tuple[str, dict[str, Any]]]:
    """The project's admins with an e-mail address, and `also` (an account name) when it has one; each once."""
    from sudoo import accounts
    from sudoo.projects import notices

    found = dict(notices.mailed_admins(project))
    if also and also not in found:
        account = accounts.get(also) or {}
        if account.get("email"):
            found[also] = account
    return list(found.items())


def _link(project_id: str, branch: str) -> str:
    from sudoo.projects.push_failed import branch_link

    return branch_link(project_id, branch)


def notify_forced(project: Mapping[str, Any], branch: str, names: list[str], by: str, reason: str) -> int:
    """An update forced outside the deploy window: the bell, and an e-mail to each admin of the project."""
    _tell("deploy_forced", f"deploy-forced-{names[0]}-{int(time.time() * 1000)}", project, branch, names[0],
          f"Update forced on {branch}", f"{by}: {reason}" if reason else by, by)  # fmt: skip
    sent = 0
    for name, account in _recipients(project):
        if name != by and _mail(str(account["email"]), "deploy_forced", account,
                                name=account.get("first_name") or name, project=project.get("name") or project["id"],
                                branch=branch, by=by, reason=reason or "-", link=_link(str(project["id"]), branch)):  # fmt: skip
            sent += 1
    return sent


def job_ended(job: Job) -> None:
    """jobs.on_end: a scheduled update ended; tell who scheduled it and the project's admins how it went."""
    deploy = job.details.get("deploy") or {}
    if deploy.get("kind") != "scheduled":
        return
    from sudoo import accounts
    from sudoo.projects import access

    project, branch = access.scope_of_instance(job.instance)
    if project is None or not branch:
        return
    succeeded = job.status == "success"
    result = "succeeded" if succeeded else "failed (the instance was put back)"
    text = f"The scheduled update of {job.instance} {result}."
    _tell("deploy_succeeded" if succeeded else "deploy_failed", f"deploy-result-{job.id}", project, branch,
          job.instance, f"Scheduled update of {branch} {'succeeded' if succeeded else 'failed'}", text,
          str(deploy.get("by") or ""))  # fmt: skip
    result_ar = "نجح" if succeeded else "فشل (أُعيدت البيئة كما كانت)"
    for name, account in _recipients(project, str(deploy.get("by") or "")):
        said = result_ar if accounts.language(account) == "ar" else result
        _mail(str(account["email"]), "deploy_result", account, name=account.get("first_name") or name,
              project=project.get("name") or project["id"], branch=branch, instance=job.instance,
              result=said, by=str(deploy.get("by") or ""), link=_link(str(project["id"]), branch),
              mood="done" if succeeded else "trouble")  # fmt: skip


def listen() -> None:
    """Started with the panel (background.py): the result of scheduled updates."""
    jobs.on_end(job_ended)
