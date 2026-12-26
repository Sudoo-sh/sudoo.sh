"""The notification centre: the bell of the web app, with each person's own seen, unseen and deleted.

What the bell lists
    alerts          the panel's alerts (alerts/), for those who may read the audit log, as before
    activity        what happened to the branches a person may see, recorded here once for everyone:

                        push_received     new code was pushed to a branch (a GitHub webhook, the GitHub App,
                                          polling, a pull request's preview): triggers.request_update
                        build_started     a build of a branch started   } the live "build" event of
                        build_succeeded   a build succeeded             } projects/builds.py
                        build_failed      a build failed                }
                        build_warning     a build succeeded with warnings
                        deploy_waiting    a push waits for the branch's deploy window  } projects/
                        deploy_forced     an update was forced outside the window      } deploy_windows.py
                        deploy_succeeded  a scheduled update succeeded                 }
                        deploy_failed     a scheduled update failed                    }

    An activity notification is shown only to the people who may see its branch (projects/access.py, as the live
    "build" event), never to client accounts. Each one is published as the live event "inbox" (web/v1/events.py
    filters it per caller the same way); a person's own state changing (in another tab) is the live event
    "inbox.state", sent to that person only.

Storage
    collection "notification_feed"    one document per activity notification; the newest NOTIFICATIONS_KEEP_ITEMS
                                      are kept (and none older than NOTIFICATIONS_KEEP_DAYS, when it is not 0)
    collection "notification_state"   one document per account: {"seen_before": time, "seen": {id: time},
                                      "unseen": [ids], "deleted": {id: time}}

    A notification is seen when the person marked it seen after its last change, or marked everything seen after
    it; marking one unseen again overrides the second. Deleting one hides it for that person only. Ids that are no
    longer listed are forgotten at the next change, so a state stays small. Standing alerts (the default Odoo admin
    password, the country database) and alerts of the kind "info" are never counted as unseen, as before.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable, Iterable, Mapping
from typing import Any

from sudoo.config import settings
from sudoo.core import events
from sudoo.storage import Document, storage

FEED = "notification_feed"
STATE = "notification_state"
TOPIC = "inbox"
STATE_TOPIC = "inbox.state"
KINDS = ("push_received", "build_started", "build_succeeded", "build_failed", "build_warning", "deploy_waiting",
         "deploy_forced", "deploy_succeeded", "deploy_failed")  # fmt: skip
ALL_KINDS = ("alert", *KINDS)
SEVERITY = {
    "push_received": "info",
    "build_started": "info",
    "build_succeeded": "success",
    "build_failed": "problem",
    "build_warning": "warning",
    "deploy_waiting": "info",
    "deploy_forced": "warning",
    "deploy_succeeded": "success",
    "deploy_failed": "problem",
}
STANDING = frozenset({"default_admin_password", "country_database"})
PUSH_SECONDS = 60  # pushes to the same branch within this time are one notification (several instances follow it)
_BUILD_KINDS = {"building": "build_started", "success": "build_succeeded", "warning": "build_warning",
                "failed": "build_failed"}  # fmt: skip

_PUSHES: dict[str, float] = {}
_PUSHES_LOCK = threading.Lock()
_PRUNE_EVERY = 25
_recorded = 0
_recorded_lock = threading.Lock()


# ---------------------------------------------------------------- recording


def _keep_from(now: float | None = None) -> float:
    """The oldest time still listed (0: no age limit)."""
    days = int(settings.notifications_keep_days)
    return (now or time.time()) - days * 86400 if days > 0 else 0.0


def resource(item: Mapping[str, Any]) -> dict[str, Any]:
    """An activity notification as the API and the live event show it (without a person's own state)."""
    project_id = str(item.get("project") or "")
    instance = item.get("instance")
    job = item.get("job")
    link = f"/i/{instance}/activity?job={job}" if instance and job else f"/projects/{project_id}/builds"
    if instance and not job and not item.get("branch"):  # a project without branches has no page for builds
        link = f"/i/{instance}/activity"
    return {
        "id": item["id"],
        "source": "activity",
        "kind": item["kind"],
        "type": item["kind"],
        "severity": SEVERITY.get(str(item["kind"]), "info"),
        "title": item.get("title") or "",
        "text": item.get("text") or "",
        "project": project_id or None,
        "project_name": item.get("project_name") or None,
        "branch": item.get("branch") or None,
        "instance": instance or None,
        "commit": item.get("commit") or None,
        "by": item.get("by") or None,
        "build": item.get("build") or None,
        "link": link,
        "at": float(item["at"]),
        "last_at": float(item["at"]),
        "count": 1,
        "resolved_at": None,
        "standing": False,
    }


def _prune(now: float) -> None:
    feed = storage().all(FEED)
    oldest = _keep_from(now)
    ordered = sorted(feed.values(), key=lambda i: float(i.get("at") or 0), reverse=True)
    keep = max(1, int(settings.notifications_keep_items))
    for index, item in enumerate(ordered):
        if index >= keep or float(item.get("at") or 0) < oldest:
            storage().delete(FEED, str(item["id"]))


def _maybe_prune(now: float) -> None:
    global _recorded
    with _recorded_lock:
        _recorded += 1
        due = _recorded % _PRUNE_EVERY == 1
    if due:
        _prune(now)


def record(item_id: str, kind: str, project: Mapping[str, Any], branch: str, **values: Any) -> dict[str, Any] | None:
    """Add an activity notification once (an id already recorded is left as it is); publishes it when new."""
    now = time.time()
    item: dict[str, Any] = {
        "id": item_id,
        "kind": kind,
        "project": project["id"],
        "project_name": project.get("name") or project["id"],
        "branch": branch,
        "at": now,
        **{k: v for k, v in values.items() if v not in (None, "", [], {})},
    }
    added: list[bool] = []

    def apply(found: Document | None) -> Document:
        if found is not None:
            return found
        added.append(True)
        return item

    storage().change(FEED, item_id, apply)
    if not added:
        return None
    _maybe_prune(now)
    shown = resource(item)
    events.publish(TOPIC, item_id, shown)
    return shown


def _remove(item_id: str, project: str, branch: str) -> None:
    if storage().delete(FEED, item_id):
        events.publish(TOPIC, item_id, {"id": item_id, "project": project, "branch": branch, "removed": True})


def push_received(name: str, reason: str, pusher: Mapping[str, str] | None = None) -> dict[str, Any] | None:
    """triggers.request_update: new code for instance `name`. One notification per branch within PUSH_SECONDS."""
    from sudoo import projects

    project_id = projects.project_of(name)
    project = projects.get(project_id) if project_id else None
    branch = projects.branch_of(name) if project else ""
    if project is None or not branch:
        return None
    key = f"{project['id']}:{branch}"
    now = time.time()
    with _PUSHES_LOCK:
        if now - _PUSHES.get(key, 0.0) < PUSH_SECONDS:
            return None
        _PUSHES[key] = now
        for old in [k for k, at in _PUSHES.items() if now - at > PUSH_SECONDS]:
            _PUSHES.pop(old, None)
    by = str((pusher or {}).get("name") or "")
    return record(
        f"push-{uuid.uuid4().hex[:12]}",
        "push_received",
        project,
        branch,
        instance=name,
        title=f"Push received on {branch}",
        text=reason[:300],
        by=by[:100],
    )


def on_build(entry: Mapping[str, Any]) -> dict[str, Any] | None:
    """A branch's history changed: a build that started or ended is recorded once per status."""
    from sudoo import projects

    if entry.get("type") != "build":
        return None
    kind = _BUILD_KINDS.get(str(entry.get("status") or ""))
    project = projects.get(str(entry.get("project") or ""))
    branch = str(entry.get("branch") or "")
    if kind is None or project is None or not branch:
        return None
    commit = entry.get("commit") or {}
    shown_commit = {"sha": str(commit.get("sha") or "")[:12], "subject": str(commit.get("subject") or "")[:200]}
    titles = {
        "build_started": f"Build of {branch} started",
        "build_succeeded": f"Build of {branch} succeeded",
        "build_failed": f"Build of {branch} failed",
        "build_warning": f"Build of {branch} has warnings",
    }
    return record(
        f"{entry['id']}-{kind}",
        kind,
        project,
        branch,
        instance=entry.get("instance"),
        job=entry.get("job"),
        build=entry["id"],
        title=titles[kind],
        text=str(entry.get("result") or "")[:500],
        by=str(entry.get("by") or "")[:100],
        commit=shown_commit if shown_commit["sha"] else None,
    )


# ---------------------------------------------------------------- following the panel's events

_WORK: list[tuple[str, Any]] = []
_WORK_READY = threading.Condition()
_STARTED = threading.Event()


def _on_event(event: events.Event) -> None:
    with _WORK_READY:
        _WORK.append((event.key, event.data))
        _WORK_READY.notify()


def handle(key: str, data: Any) -> None:
    """One "build" event: a build added or changed, or an entry removed (an update that found nothing new)."""
    if isinstance(data, dict) and data.get("removed"):
        _remove(f"{key}-build_started", str(data.get("project") or ""), str(data.get("branch") or ""))
        return
    from sudoo.projects import builds

    entry = builds.find(key)
    if entry:
        on_build(entry)


def _follow_forever() -> None:
    while True:
        with _WORK_READY:
            while not _WORK:
                _WORK_READY.wait()
            key, data = _WORK.pop(0)
        try:
            handle(key, data)
        except Exception as exc:  # noqa: BLE001 - the next event must still be looked at
            print(f"notification centre {key}: {exc!r}", flush=True)


def start() -> None:
    """Follow the builds (called once when the panel starts)."""
    if _STARTED.is_set():
        return
    _STARTED.set()
    events.listen(frozenset({"build"}), _on_event)
    threading.Thread(target=_follow_forever, daemon=True, name="notification-centre").start()


# ---------------------------------------------------------------- what one person sees


def _alert_item(record: Mapping[str, Any], project_of: Any) -> dict[str, Any]:
    from sudoo import alerts

    shown = alerts.resource(dict(record))
    instance = record.get("instance")
    project = project_of(str(instance)) if instance else None
    return {
        **shown,
        "source": "alert",
        "kind": "alert",
        "type": record.get("type"),
        "project": project,
        "project_name": None,
        "branch": None,
        "commit": None,
        "by": None,
        "build": None,
        "standing": record.get("type") in STANDING,
    }


def activity_for(user: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The activity notifications `user` may see."""
    from sudoo import projects
    from sudoo.projects import access

    if access.is_client(user):
        return []
    everything = access.sees_everything(user)
    seen: dict[tuple[str, str], bool] = {}
    found: dict[str, Document | None] = {}
    shown = []
    for item in storage().all(FEED).values():
        project_id, branch = str(item.get("project") or ""), str(item.get("branch") or "")
        if not everything:
            if (project_id, branch) not in seen:
                if project_id not in found:
                    found[project_id] = projects.get(project_id)
                project = found[project_id]
                seen[(project_id, branch)] = project is not None and access.sees_branch(user, project, branch)
            if not seen[(project_id, branch)]:
                continue
        shown.append(resource(item))
    return shown


def alerts_for(user: Mapping[str, Any], standing: Iterable[Mapping[str, Any]] = ()) -> list[dict[str, Any]]:
    """The alerts `user` may read (audit.view), standing ones first."""
    from sudoo import alerts, projects
    from sudoo.projects import access

    if "audit.view" not in access.reach_permissions(user) or access.is_client(user):
        return []
    cache: dict[str, str | None] = {}

    def project_of(name: str) -> str | None:
        if name not in cache:
            try:
                cache[name] = projects.project_of(name)
            except Exception:  # noqa: BLE001 - an instance that is gone has no project
                cache[name] = None
        return cache[name]

    return [_alert_item(r, project_of) for r in [*standing, *alerts.recent(alerts.KEEP)]]


def state_of(name: str) -> dict[str, Any]:
    found = storage().get(STATE, name) or {}
    return {
        "seen_before": float(found.get("seen_before") or 0),
        "seen": dict(found.get("seen") or {}),
        "unseen": list(found.get("unseen") or []),
        "deleted": dict(found.get("deleted") or {}),
    }


def is_seen(item: Mapping[str, Any], state: Mapping[str, Any]) -> bool:
    if item.get("standing"):
        return True
    item_id = item["id"]
    if item_id in state["unseen"]:
        return False
    last = float(item.get("last_at") or item.get("at") or 0)
    return float(state["seen"].get(item_id, 0)) >= last or last <= float(state["seen_before"])


def counts(item: Mapping[str, Any]) -> bool:
    """Whether an unseen item counts on the bell (standing and "info" alerts never did)."""
    return not item.get("standing") and not (item.get("source") == "alert" and item.get("severity") == "info")


def listed(name: str, items: Iterable[dict[str, Any]], now: float | None = None) -> list[dict[str, Any]]:
    """`items` as `name` sees them: without the deleted and the too old, each with "seen", newest first."""
    state = state_of(name)
    oldest = _keep_from(now)
    shown = []
    for item in items:
        if item["id"] in state["deleted"] or (not item.get("standing") and float(item.get("last_at") or 0) < oldest):
            continue
        shown.append({**item, "seen": is_seen(item, state)})
    shown.sort(key=lambda i: (not i.get("standing"), -float(i.get("last_at") or 0)))
    return shown


def unseen_count(items: Iterable[Mapping[str, Any]]) -> int:
    return sum(1 for item in items if not item["seen"] and counts(item))


def _change_state(name: str, known: Iterable[str], fn: Callable[[dict[str, Any]], None]) -> None:
    """Change a person's state; ids no longer listed (`known`) are forgotten."""
    present = set(known)

    def apply(found: Document | None) -> Document | None:
        state: dict[str, Any] = {
            "seen_before": float((found or {}).get("seen_before") or 0),
            "seen": dict((found or {}).get("seen") or {}),
            "unseen": list((found or {}).get("unseen") or []),
            "deleted": dict((found or {}).get("deleted") or {}),
        }
        fn(state)
        state["seen"] = {k: v for k, v in state["seen"].items() if k in present}
        state["unseen"] = [k for k in dict.fromkeys(state["unseen"]) if k in present]
        state["deleted"] = {k: v for k, v in state["deleted"].items() if k in present}
        return state

    storage().change(STATE, name, apply)
    events.publish(STATE_TOPIC, name, {"changed": True})


def mark_seen(name: str, item: Mapping[str, Any], known: Iterable[str]) -> None:
    def apply(state: dict[str, Any]) -> None:
        state["seen"][item["id"]] = max(time.time(), float(item.get("last_at") or 0))
        state["unseen"] = [k for k in state["unseen"] if k != item["id"]]

    _change_state(name, known, apply)


def mark_unseen(name: str, item: Mapping[str, Any], known: Iterable[str]) -> None:
    def apply(state: dict[str, Any]) -> None:
        state["seen"].pop(item["id"], None)
        state["unseen"].append(item["id"])

    _change_state(name, known, apply)


def mark_all_seen(name: str, known: Iterable[str], before: float | None = None) -> None:
    """Everything listed until `before` (default: now) is seen."""
    until = time.time() if before is None else before

    def apply(state: dict[str, Any]) -> None:
        state["seen_before"] = max(state["seen_before"], until)
        if before is None:
            state["seen"], state["unseen"] = {}, []

    _change_state(name, known, apply)


def delete(name: str, item_ids: Iterable[str], known: Iterable[str]) -> None:
    gone = list(item_ids)

    def apply(state: dict[str, Any]) -> None:
        now = time.time()
        for item_id in gone:
            state["deleted"][item_id] = now
            state["seen"].pop(item_id, None)
        state["unseen"] = [k for k in state["unseen"] if k not in gone]

    _change_state(name, known, apply)


def forget(name: str) -> None:
    """The account is deleted: its state goes with it."""
    storage().delete(STATE, name)


def my_projects(name: str | None) -> list[str]:
    """The projects a person works in: pinned by them, made by them, or naming them (or one of their teams) in the
    project's or a branch's access."""
    from sudoo import projects, teams
    from sudoo.projects import listing

    if not name:
        return []
    member_of = teams.of_user(name)
    pins = listing.pinned(name)
    found = []
    for project in projects.all_projects():
        access = project.get("access") or {}
        grants = [*(access.get("grants") or [])]
        for branch in (access.get("branches") or {}).values():
            grants += list((branch or {}).get("grants") or [])
        named = any(
            (g.get("type") == "user" and g.get("id") == name) or (g.get("type") == "team" and g.get("id") in member_of)
            for g in grants
        )
        if project["id"] in pins or project.get("created_by") == name or named:
            found.append(str(project["id"]))
    return found
