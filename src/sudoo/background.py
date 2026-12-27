"""Work that runs on its own inside the panel process: monitor, automatic pause, automatic deletion, daily backups,
downloading images ahead of time (PREPULL_IMAGES) and checking for newer Odoo images, removal of expired rollback snapshots, GitHub polling, the GitHub
App's webhook address, gateway, connectors, alerts, the marketplace heartbeat, the plugin watchdog (files,
licences), the renewal of custom domains' certificates, the premium features' integrity pass and background work (premium/) and the mail
catcher (its settings, network connections and retention), and the watch over production upgrades in their
rollback window.

Each loop runs under supervision (core/resilience.py): an exception in one round is logged, shown to the
administrators, and the loop starts again after a growing pause; it never stops the other loops. Work that runs
once at start (exposing the panel and the instances, adopting instances) is tried again the same way until it
succeeds, so Docker, the database or the network being down at start only delays it."""

from __future__ import annotations

import subprocess
import threading
import time

from sudoo import accounts, alerts, engines, exposure, frameworks, plugin_manager, premium, triggers
from sudoo.config import live, settings
from sudoo.core import audit, jobs, resilience
from sudoo.core.shell import redact, succeeds
from sudoo.core.state import STATE
from sudoo.hub import marketplace
from sudoo.instances import (
    backup_retention,
    backup_schedule,
    backups,
    custom_domains,
    domain_worker,
    gateway,
    integrity,
    managed_names,
    monitor,
    odoo,
    operations,
    sleeping,
    stages,
    stall,
    store,
)
from sudoo.mailcatcher import panel as mail_catcher
from sudoo.premium import loader as premium_loader
from sudoo.repos import github, github_app
from sudoo.topology import share as topology_share


def start_every_process() -> None:
    """What every worker process of the panel runs, the leader or not: writing the visits it recorded, and handing
    its live events to the leader (core/event_bridge.py)."""
    from sudoo.core import event_bridge

    event_bridge.install()
    resilience.start_thread("save-visits", STATE.save_visits_forever)


def start() -> None:
    """Start everything. Called once when the web panel starts, in the worker process that holds the leadership
    (core/shared.py; in a server's agent: start_agent)."""
    from sudoo.premium import servers

    if servers.is_agent():
        start_agent()
        return
    resilience.attempt("git", github.configure_git)
    resilience.start_thread("dummy-hash", accounts.dummy_hash)
    for loop in (
        monitor.run_forever,
        stall.run_forever,
        _pause_idle_instances,
        _delete_expired_instances,
        _daily_backups,
        _prepull_images,
        _remove_expired_snapshots,
        backup_retention.run_forever,
        _keep_github_webhook_current,
        marketplace.heartbeat_forever,
        topology_share.share_forever,
        plugin_manager.watch_forever,
        premium_loader.watch_forever,
        domain_worker.run_forever,
        managed_names.run_forever,
        mail_catcher.maintain_forever,
        _watch_upgrades,
        _github_access,
        _access_reviews,
        _capacity_queue,
    ):
        resilience.start_thread(loop.__name__, loop)
    resilience.attempt("alerts", alerts.start)
    from sudoo import backup_storage

    resilience.attempt("backup storage", backup_storage.start)  # copies of new backups to BACKUP_STORAGE
    from sudoo.projects import builds  # late: projects/ imports the instances package, as this module does

    resilience.attempt("build history", builds.listen)
    from sudoo.projects import deploy_windows

    resilience.attempt("deploy windows", deploy_windows.listen)  # the result of scheduled updates
    resilience.start_thread("deploy-windows", deploy_windows.watch_forever)  # waiting pushes, scheduled updates
    from sudoo.instances import deploy_queue

    resilience.attempt("deploy queue", deploy_queue.listen)  # a job's end starts what waits for its instance
    resilience.start_thread("deploy-queue", deploy_queue.run_forever)  # deploys waiting for room or a busy instance
    from sudoo.projects import previews, refresh

    resilience.attempt("pull request previews", previews.listen)
    resilience.start_thread("staging-refresh", refresh.run_forever)
    from sudoo.projects import clients

    resilience.start_thread("client-portal", clients.run_forever)
    from sudoo.projects import move as project_move

    resilience.start_thread("project-moves", project_move.run_forever)
    from sudoo import maintenance

    resilience.start_thread("maintenance", maintenance.run_forever)
    from sudoo.ai_support import webhook as ai_support_webhook

    resilience.start_thread("ai-support-webhook", ai_support_webhook.run_forever)
    from sudoo.instances import odoo_updates

    resilience.start_thread("odoo-updates", odoo_updates.run_forever)  # automatic Odoo updates, in the window
    from sudoo.instances import restore_test

    resilience.start_thread("restore-tests", restore_test.run_forever)  # RESTORE_TEST_EVERY_DAYS (0: none)
    from sudoo import sales

    resilience.attempt("demo ready e-mails", sales.listen)  # "Your demo is ready" when a demo's creation ends
    resilience.start_thread("sales", sales.run_forever)  # demo reminders, subscription reminders and ends

    from sudoo import notifications
    from sudoo.status import checks as status_checks

    resilience.attempt("notifications", notifications.start)
    from sudoo.notifications import centre

    resilience.attempt("notification centre", centre.start)  # the bell's pushes and builds
    resilience.start_thread("status-checks", status_checks.run_forever)
    from sudoo.projects import health

    resilience.start_thread("project-health", health.record_forever)  # the health score's history
    resilience.attempt("premium background work", _start_premium_jobs)
    resilience.attempt("gateway", gateway.start, start_wake_job)
    resilience.attempt("seamless updates", _recover_seamless)  # finish or undo a relay a stop cut off
    resilience.attempt("installations", _recover_installations)
    resilience.start_thread("scheduled-upgrades", _apply_scheduled_upgrades)  # Apply at of rehearsed upgrades
    live.on_change(_domain_settings_changed)
    resilience.attempt("access rules", _start_access_rules)
    resilience.start_thread("connectors", exposure.ensure_all)
    resilience.start_thread("copies", _close_copies)
    from sudoo.projects import previews

    resilience.attempt("projects of forks", previews.mark_earlier)
    resilience.attempt("update triggers", triggers.start_all)
    resilience.start_thread("projects", _adopt_instances)
    resilience.start_thread("project-branches", _check_project_branches)


def _capacity_queue() -> None:
    """Every few seconds, when something waits for room: start what the limits now allow (limits/queue.py)."""
    from sudoo.limits import queue

    queue.run_forever()


def _start_access_rules() -> None:
    """Production access rules (beta): the monthly country database, and the gateway told at once when a setting
    they use changes."""
    from sudoo.instances import access_rules, geoip

    resilience.start_thread("country-database", geoip.update_forever)
    live.on_change(
        lambda changed: access_rules.apply() if any(k.startswith("access_rules_") for k in changed) else None
    )


def start_agent() -> None:
    """In a server's agent (premium/agent.py): the work its own instances need, which keeps going while the main
    panel is away: monitor, automatic pause and deletion, daily backups, images ahead of time, expired snapshots,
    custom domains and their certificates, the mail catcher, the gateway (waking paused instances) and the
    connectors. The panel's own work (marketplace, plugins, premium installs, update triggers, projects, alerts,
    the premium packages' background work) stays with the main panel."""
    resilience.attempt("git", github.configure_git)
    for loop in (
        monitor.run_forever,
        stall.run_forever,
        STATE.save_visits_forever,
        _pause_idle_instances,
        _delete_expired_instances,
        _daily_backups,
        _prepull_images,
        _remove_expired_snapshots,
        domain_worker.run_forever,
        mail_catcher.maintain_forever,
        _watch_upgrades,
    ):
        resilience.start_thread(loop.__name__, loop)
    resilience.attempt("gateway", gateway.start, start_wake_job)
    resilience.attempt("seamless updates", _recover_seamless)  # finish or undo a relay a stop cut off
    resilience.attempt("installations", _recover_installations)
    live.on_change(_domain_settings_changed)
    resilience.attempt("access rules", _start_access_rules)
    resilience.start_thread("connectors", exposure.ensure_all)


def _apply_scheduled_upgrades() -> None:
    """Rehearsed upgrades whose Apply at time came (instances/seamless_upgrade.py)."""
    from sudoo.instances import seamless_upgrade  # late: it imports the operations

    seamless_upgrade.watch_forever()


def _recover_seamless() -> None:
    from sudoo.instances import seamless  # late: it imports the operations

    seamless.recover()


def _recover_installations() -> None:
    """Put back each instance whose installation of modules the panel's end cut off."""
    for framework in frameworks.installed():
        frameworks.named(framework).recover_installations()


def _start_premium_jobs() -> None:
    """The background work of the premium features that run (premium/: custom domains' certificates, off-site
    copies, the support channel, other servers): each package's sudoo.premium.jobs entry points, started once."""
    try:
        started = premium.hooks(premium.JOBS)
    except Exception as error:  # noqa: BLE001 - the panel runs without them
        print(f"premium: background work not started: {error!r}", flush=True)
        return
    for name, start_job in started:
        try:
            start_job()
        except Exception as error:  # noqa: BLE001 - one package never stops the others
            print(f"premium: {name} not started: {error!r}", flush=True)


def _github_access() -> None:
    """Every minute: read again the repository permissions that are due (auth/github_access.py)."""
    from sudoo.auth import github_access

    github_access.run_forever()


def _access_reviews() -> None:
    """Every hour: the access reviews that are due (projects/notices.py)."""
    from sudoo.projects import notices

    notices.review_forever()


def _watch_upgrades() -> None:
    """Every 30 seconds: a production upgrade still in its rollback window is put back when Odoo stops answering
    (upgrades/run.py)."""
    from sudoo.upgrades import run as upgrade_run

    upgrade_run.watch_forever()


def _check_project_branches() -> None:
    """Every POLL_MINUTES: new and deleted branches of every project (projects/automation.py)."""
    from sudoo.projects import automation

    automation.sync_forever()


def _close_copies() -> None:
    """Copies of production that still run on an open network get a closed one (instances/built_code.py)."""
    from sudoo.instances import built_code

    built_code.close_copies()


def _adopt_instances() -> None:
    """Existing instances join their repository's project (projects/adopt.py), once at start."""
    from sudoo.projects import adopt

    try:
        report = adopt.adopt()
    except Exception as error:  # noqa: BLE001 - the panel works without it; it is tried again on the next start
        print(f"projects: existing instances not adopted: {error!r}", flush=True)
        return
    if report["joined"]:
        print(f"projects: {len(report['joined'])} instances joined {len(report['created'])} new projects", flush=True)


_DOMAIN_SETTINGS = {
    "custom_domains", "domain_http_probe", "acme_directory", "domain_dns_target", "panel_domain", "public_host",
    "managed_subdomains", "panel_managed_name", "portal_domain",
}  # fmt: skip
_PANEL_NAME_SETTINGS = {"panel_domain", "public_host", "managed_subdomains", "panel_managed_name"}


def _domain_settings_changed(changed: dict[str, object]) -> None:
    """Custom domains turned on or off, or their checks changed: serve accordingly, look at every domain now."""
    if _PANEL_NAME_SETTINGS & set(changed):
        managed_names.wake()  # the panel's own managed name: asked for or released (panel_name.py)
    if _DOMAIN_SETTINGS & set(changed):
        custom_domains.WAKE.set()
        try:
            gateway.refresh_domains()
        except Exception as error:  # noqa: BLE001 - the gateway catches up at its next round
            print(f"domains: gateway not refreshed: {error!r}", flush=True)


def start_wake_job(name: str) -> jobs.Job:
    """Start an instance because someone opened it (called by the gateway)."""
    return jobs.start(name, "Start (someone opened it)", "wake", operations.wake, name, user="visitor")


def _pause_idle_instances() -> None:
    """Every few minutes: pause running instances that nobody opened for IDLE_HOURS (0 turns this off), and stop
    the databases left running of instances that sleep, or should (instances/sleeping.py)."""
    while True:
        time.sleep(settings.pause_check_interval_seconds)
        pause_idle_instances()
        finish_interrupted_work()
        sleeping.mark_forgotten()
        stop_left_databases()


def finish_interrupted_work() -> list[str]:
    """Put each sleeping instance that a job had started for its work back to sleep, when the panel was stopped before
    the job ended; return their names."""
    names = sleeping.interrupted()
    for name in names:
        jobs.start(name, "Pause after interrupted work", "pause", sleeping.sleep_again, name)
    return names


def stop_left_databases() -> list[str]:
    """Stop the database of each paused or switched-off instance that still runs without Odoo; return their names.
    Pausing stops both, but work on a sleeping instance starts its database for a while (a backup, a copy of its
    data for staging, a new address), and when that work fails, is cut off by a restart of the panel or belongs to
    another instance's job, nothing stopped it again. It holds the instance's lock, which every such work holds, so
    a database in use is never stopped, and a visitor's start waits the moment it takes."""
    stopped: list[str] = []
    for name in store.names():
        measured, lock = monitor.STATUS.get(name, {}), jobs.INSTANCE_LOCKS[name]
        if measured.get("running") or not measured.get("db_running") or jobs.unfinished(name):
            continue
        if not lock.acquire(blocking=False):
            continue
        try:
            state = STATE.get(name)  # read under the lock: a start that just ended is seen
            if not (state.get("paused") or state.get("switched_off")):
                continue
            if engines.kind_of(store.read_env(name)) != engines.DOCKER:
                continue
            if succeeds(store.compose(name, "stop", "db"), timeout=300):
                measured["db_running"] = False
                stopped.append(name)
                print(f"{name} sleeps: its database, left running, was stopped", flush=True)
        finally:
            lock.release()
    return stopped


def pause_idle_instances(now: float | None = None) -> list[str]:
    """Start the pause of each running instance idle for IDLE_HOURS whose automatic pause is on; return their names.
    A production instance is never paused automatically (stages.pauses_when_idle)."""
    started: list[str] = []
    if settings.idle_hours <= 0:
        return started
    for name in store.names():
        if (
            not stages.pauses_when_idle(store.read_env(name))
            or jobs.busy(name)
            or not monitor.STATUS.get(name, {}).get("running")
        ):
            continue
        last_visit = STATE.get(name).get("last_visit")
        if not last_visit:  # no visit recorded yet: start counting now
            STATE.record_visit(name)
        elif (time.time() if now is None else now) - last_visit > settings.idle_hours * 3600:
            jobs.start(name, f"Paused (no visits for {settings.idle_hours:g} hours)", "pause", operations.pause, name)
            started.append(name)
    return started


def _delete_expired_instances() -> None:
    """Every few minutes: stop instances whose lifetime (DELETE_AFTER_DAYS) is over, delete them EXPIRY_GRACE_DAYS
    later, and warn the people of those about to expire (instances/expiry.py). The deletion backs up first; an
    instance whose deletion failed operations.EXPIRY_ATTEMPTS times is switched off and left alone (expire)."""
    while True:
        time.sleep(settings.expiry_check_interval_seconds)
        delete_expired_instances()
        from sudoo.instances import expiry

        expiry.warn_expiring()


def _locked(name: str) -> bool:
    from sudoo.projects import access  # late: projects/ imports the instances package

    return access.instance_lock(name) is not None


def delete_expired_instances(now: float | None = None) -> list[str]:
    """The end of an instance's lifetime, in two steps: the first pass after it stops the instance (it is not
    deleted) and records when; once EXPIRY_GRACE_DAYS have passed it is deleted, with its backup. Return the names
    of the instances a job was started for. Safe to run again: what it does follows from what is recorded (the
    expiry date, STATE "expired_at"), so a restart in between loses nothing. Never production (expires_at), never a
    locked branch's instance, and not one whose deletion failed too often (expire)."""
    started = []
    moment = time.time() if now is None else now
    grace = settings.expiry_grace_days * 86400
    for name in store.names():
        env = store.read_env(name)
        expires = operations.expires_at(env)
        if not expires or moment <= expires or jobs.busy(name):
            continue
        state = STATE.get(name)
        if state.get("expiry_stopped"):
            continue
        if _locked(name):  # a locked branch's instance is never deleted automatically (projects/access.py)
            continue
        stopped_at = state.get("expired_at")
        if stopped_at and stopped_at < expires:
            # recorded for an earlier end date (the lifetime changed since, e.g. through production and back): this
            # end starts again with the stop step and its full grace period
            STATE.update(name, expired_at=None)
            stopped_at = None
        if not stopped_at and grace > 0:
            jobs.start(name, "Stopped at the end of its lifetime", "pause", operations.stop_expired, name, moment)
            started.append(name)
        elif not stopped_at or moment >= stopped_at + grace:
            jobs.start(
                name, f"Deleted automatically ({env['DELETE_AFTER_DAYS']} days after creation)", "delete",
                operations.expire, name,
            )  # fmt: skip
            started.append(name)
    return started


def _daily_backups() -> None:
    """Every minute: once its stage's daily time has passed, back up each instance that is due (daily_backups); then
    the hourly backups of the instances backed up every N hours (hourly_backups)."""
    tried: dict[str, float] = {}
    tried_hourly: dict[str, float] = {}
    while True:
        time.sleep(60)
        daily_backups(tried)
        hourly_backups(tried_hourly)


def daily_backups(tried: dict[str, float], now: float | None = None) -> list[str]:
    """Start the daily backup of each instance due for the current slot (its stage's daily time,
    backup_schedule.daily_time; stages.daily_backup_due: production every day, the others when DAILY_BACKUPS is on
    and they were used since their last one); return their names. `tried` remembers the slot each instance was tried
    for: one that is busy is tried again a minute later, one whose backup failed waits for the next day."""
    started: list[str] = []
    for name in store.names():
        env = store.read_env(name)
        slot = backup_schedule.slot("daily", backup_schedule.daily_time(stages.of(env)), now)
        if tried.get(name) == slot or jobs.busy(name):
            continue
        if stages.daily_backup_due(name, env, STATE.get(name).get("used_since"), slot):
            tried[name] = slot
            jobs.start(name, "Daily backup", "backup", operations.daily_backup, name)
            started.append(name)
    return started


def hourly_backups(tried: dict[str, float], now: float | None = None) -> list[str]:
    """Start the hourly backup of each instance due for its current slot (backup_schedule.hourly_slot_due); return
    their names. `tried` remembers the slot each instance was tried for (once per slot); a busy instance (a backup
    already running, or any other job) is tried again a minute later, never started twice."""
    started: list[str] = []
    for name in store.names():
        if jobs.busy(name):
            continue
        slot = backup_schedule.hourly_slot_due(name, store.read_env(name), now)
        if slot is None or tried.get(name) == slot:
            continue
        tried[name] = slot
        jobs.start(name, "Hourly backup", "backup", operations.hourly_backup, name)
        started.append(name)
    return started


PREPULL_CHECK_SECONDS = 1800
_PREPULL_NOW = threading.Event()
_PREPULL_INPUTS = {"odoo_enabled", "prepull_images", "odoo_versions", "odoo_min_version", "odoo_image", "postgres_image",
                   "odoo_image_check_hours"}  # fmt: skip


def _prepull_images() -> None:
    """Every half hour, and as soon as one of its settings changes: when PREPULL_IMAGES is on, download the images a
    new instance needs that are not on this server yet (the Odoo image of every offered version, the PostgreSQL
    image), so creating one does not wait for them (not while new ones are switched off); and every ODOO_IMAGE_CHECK_HOURS, look for newer Odoo images
    (refresh_odoo_images). Creating an instance uses the copy on this server and never waits for Docker Hub."""
    live.on_change(lambda changed: _PREPULL_NOW.set() if _PREPULL_INPUTS & set(changed) else None)
    _PREPULL_NOW.wait(60)  # let the panel start first
    while True:
        _PREPULL_NOW.clear()
        if settings.prepull_images and not frameworks.not_offered():
            prepull_images()
        refresh_odoo_images()
        _PREPULL_NOW.wait(PREPULL_CHECK_SECONDS)


_IMAGE_REFRESH: dict[str, float] = {"at": 0.0}  # when the Odoo images were last checked for newer versions


def odoo_images_in_use() -> list[str]:
    """The configured Odoo image of every version an instance of this server runs, and of the version new instances
    get by default (the newest offered), each once."""
    found = []
    for name in store.names():
        try:
            version = store.read_env(name).get("ODOO_VERSION")
        except (OSError, KeyError, ValueError):
            continue
        if version:
            found.append(version)
    offered = odoo.versions()
    if offered and not frameworks.not_offered():
        found.append(offered[-1])
    return [f"{settings.odoo_image}:{version}" for version in sorted(set(found), key=odoo.version_key)]


def refresh_odoo_images(now: float | None = None) -> list[str]:
    """Every ODOO_IMAGE_CHECK_HOURS, quietly: `docker pull` the Odoo image of every version in use
    (odoo_images_in_use). An image that did not change costs one manifest check; a newer one is downloaded, and new
    instances get it while existing ones stay on the image they are pinned to until "Update Odoo"
    (instances/odoo_updates.py: by hand, or automatically in the maintenance window). No job is shown; the output goes to the server's log. Waits while a job downloads an image. Returns the
    images that changed."""
    now = time.time() if now is None else now
    if now - _IMAGE_REFRESH["at"] < settings.odoo_image_check_hours * 3600 or integrity.pulling():
        return []
    changed: list[str] = []
    for image in odoo_images_in_use():
        if integrity.pulling():  # a job started a download: continue at the next round
            return changed
        before = integrity.local_pinned(image)
        try:
            result = subprocess.run(["docker", "pull", image], capture_output=True, text=True, timeout=3600)
        except (subprocess.TimeoutExpired, OSError) as error:
            print(f"Odoo image check: could not check {image}: {error!r}", flush=True)
            continue
        integrity.forget_local_digests()
        if result.returncode != 0:
            last = (result.stderr or result.stdout).strip().splitlines()[-1:] or [""]
            print(f"Odoo image check: could not check {image}: {redact(last[0])}", flush=True)
            continue
        after = integrity.local_pinned(image)
        if after != before:
            changed.append(image)
            print(f"Odoo image check: a newer {image} is on this server ({after})", flush=True)
        else:
            print(f"Odoo image check: {image} is up to date", flush=True)
    _IMAGE_REFRESH["at"] = now
    return changed


def prepull_images() -> list[str]:
    """Download the missing images (one after the other); return those that were downloaded."""
    wanted = [f"{settings.odoo_image}:{version}" for version in odoo.versions()] + [settings.postgres_image]
    pulled = []
    for image in wanted:
        if not settings.prepull_images or integrity.present(image):
            continue
        started = time.monotonic()
        if succeeds(["docker", "pull", "--quiet", image], timeout=3600):
            pulled.append(image)
            print(f"Downloaded {image} ahead of time in {time.monotonic() - started:.0f} s", flush=True)
        else:
            print(f"Could not download {image} ahead of time; trying again later", flush=True)
    return pulled


SNAPSHOT_CHECK_SECONDS = 300


def _remove_expired_snapshots() -> None:
    """Every five minutes: remove the before-restore and before-rollback backups older than ROLLBACK_HOURS, which
    ends the instance's Rollback offer. Nothing is removed while any job runs: a restore, rollback or creation may be
    about to read a snapshot (of its own instance or of another one); they are removed in a later round."""
    from sudoo.ask_ai import service as ask_ai
    from sudoo.instances import seamless

    while True:
        time.sleep(SNAPSHOT_CHECK_SECONDS)
        remove_expired_snapshots()
        seamless.prune()  # the previous code of seamless updates, after SEAMLESS_KEEP_PREVIOUS_HOURS
        ask_ai.prune()  # questions and answers, after ASK_AI_KEEP_DAYS


def remove_expired_snapshots(now: float | None = None) -> list[str]:
    """Remove expired safety backups, unless a job is running; return the removed file names."""
    removed: list[str] = []
    for backup in backups.expired_snapshots(now):
        if jobs.any_unfinished() or any(jobs.busy(name) for name in store.names()):
            break
        (settings.backups_dir / backup["file"]).unlink(missing_ok=True)
        removed.append(backup["file"])
    return removed


WEBHOOK_CHECK_SECONDS = 120
_webhook_problem: list[str] = [""]  # the last failure, audit-logged once rather than every two minutes


def _keep_github_webhook_current() -> None:
    """Every two minutes: when the panel's public address changed (a Cloudflare quick tunnel gets a new one when its
    connector restarts), point the GitHub App's webhook at the new address."""
    while True:
        time.sleep(WEBHOOK_CHECK_SECONDS)
        keep_github_webhook_current()


def keep_github_webhook_current() -> str | None:
    """Update the GitHub App's webhook address if needed; the new address, or None when nothing changed."""
    if not github_app.connected():
        return None
    address = exposure.address(exposure.PANEL)
    if not address:
        return None
    try:
        changed = github_app.update_hook_url(address)
    except github_app.GitHubError as error:
        if str(error) != _webhook_problem[0]:
            _webhook_problem[0] = str(error)
            audit.record("panel", None, "GitHub App webhook address not updated", ok=False, detail=str(error))
        return None
    _webhook_problem[0] = ""
    if not changed:
        return None
    url = address.rstrip("/") + github_app.HOOK_PATH
    audit.record("panel", None, "GitHub App webhook address updated", detail=url)
    return url
