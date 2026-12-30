"""The API: /api/v1, used by the panel's web app and by other systems alike.

Who may call (security.py): the web app with its session cookie (and X-CSRF-Token for changes), or another system
with an API token and a signature on every request (api_tokens.py, docs/PANEL_API.md). Either way the caller is an
role (roles.py), and the same permission checks apply.

    access_rules.py  production access rules (beta) and the links that open an instance through a pass
    production_mail.py  a production instance's outgoing mail: its status, Allowed / Blocked, send the queue now
    alerts.py      the alerts of the bell, test alerts
    notification_centre.py  the bell: alerts, pushes and builds, with each person's seen, unseen and deleted
    preferences.py the signed-in person's own preferences (views, filters, favourites, notification choices)
    ui_layout.py   the interface layout: menus, columns, sections and tabs shown, renamed or ordered per role
    confirm.py     "Confirm it's you": the confirmation window of a session for sensitive actions
    session.py     sign in (password, then a second factor when needed) and out, own password, contact
    setup_wizard.py  the first-run setup wizard's server check, draft and test e-mail
    account.py     own account and second factors
    instances.py   instances, jobs, versions
    logs.py        an instance's logs: which there are, downloading one (log_stream.py follows one live)
    connect.py     Connect as: open an instance's Odoo signed in as one of its users
    imports.py     Import database: upload an Odoo dump in pieces and put it into an instance
    restore_copy.py  Restore to a new instance: a backup into a new instance, the one it was taken from untouched
    odoosh_link.py  Upload links for a client's Odoo.sh backup (no account)
    odoosh_move.py  Guided move from Odoo.sh: the stored move of a project, branch by branch
    profiler.py    the code profiler of an instance (the Tools tab): record, stop, read, download, delete
    projects.py    projects (one GitHub repository each), their branches and stages, access and locked branches
    project_resources.py  a project's and a branch's resources: workers, timeouts, memory per stage; storage
    promotion.py   the pre-promotion checklist, comparing branches, the scheduled staging refresh, PR previews
    project_apps.py  projects whose repository is one app (ERPNext): connecting one, version and apps of new instances
    branch_flows.py  the merge review, the production branch switch and a project's production address
    project_status.py  a project's Status tab (uptime, incidents) and its public status page
    repo_guard.py  a project's repository guard: CI checks through a pull request, their results, branch rules
    explain.py         optional "Explain with AI" for a failed build (off by default, preview then confirm)
    ask_ai.py          ask an AI plugin about a failed build, check or instance (off by default)
    notifications.py   a project's notification channels (Slack, Discord, Telegram, Teams, webhooks, e-mail)
    upgrades.py    database upgrades of instances to a newer Odoo version: pre-check, test, production, rollback
    support_ai.py  AI support tickets (ai_support/): asking, the timeline, the report, cancelling
    sales.py, orders.py, demo_requests.py, subscriptions.py, suggestions.py
                   selling (sales/): approval layers and the company's brand, orders and their approval chain,
                   demo bookings, subscriptions and their end, the Suggestions board
    clients.py     the client portal: a project's clients, access requests, emergency access (staff), and the
                   client's own side (its projects, the switch, answers, its activity log)
    products.py    products (sets of Odoo modules from the company's repositories) and the products of a branch
    starter_data.py  starter data templates, and the rules of a project's stages and branches about them
    teams.py       teams: named groups of accounts that project access is given to (reading, removing; the rest
                   comes with the premium teams package)
    domains.py     instances' custom domains as the core serves them (reading, removing)
    premium.py     premium features: what the plan includes and what is installed, their web files, and 402 stubs
                   for the API of absent packages (each loaded package adds its own blueprint)
    caught_mail.py the e-mails of staging and development instances, caught by the mail catcher
    help_panel.py  what the help panel needs: version, documentation and support addresses
    settings.py    the panel's settings, changed while it runs
    licence.py     the Sudoo.sh Licence Agreement: its text, acceptances
    mail_templates.py  the texts of the e-mails the panel sends
    maintenance.py the maintenance Sudoo.sh plans on the panel, and choosing its time (staff and clients)
    updates.py     updating the panel from the panel (super admins): the latest release, planning, the major gate
    server.py      the server's resource use, the panel's address and plugins
    kubernetes.py  the Kubernetes engine (beta): the cluster's nodes, the command that adds one
    users.py       roles, accounts and the audit log
    invitations.py invitations of new people by e-mail, and accepting one
    tokens.py      API tokens
    backups.py     backups
    github.py      deploy keys and repository checks
    repository_setup.py  the guided "Connect a repository": the way chosen, its key, its address and secret
    docs.py        the documentation, for the web app's Help pages
    plan.py        the panel's Sudoo.sh plan: entitlements, usage, where to manage it
    plugins.py     installed plugins and the marketplace (catalogue, purchases, linking)
    visual_effects.py  snow and leaves: the effect that shows, and what an administrator chooses
    colours.py     colour plugins: which there are, and how strong one is
    health.py      what is wrong with the panel right now, for the administrators; switching failed plugins on
    shell.py       the web shell: tickets, open and past shells, recordings
    events.py      the live event stream (Server-Sent Events), served on the asyncio loop
    shell_socket.py  the web shell's WebSocket, served on the same loop
    log_stream.py  following a log (Server-Sent Events), served on the same loop
Answers follow the conventions in responses.py.
"""

from __future__ import annotations

from flask import Blueprint, Flask

from sudoo.config import live
from sudoo.core import events as bus
from sudoo.core import jobs, resilience

from . import (  # selling (sales/)
    access_requests,
    access_rules,
    account,
    account_pictures,
    alerts,
    ask_ai,
    backup_schedule,
    backup_storage,
    backups,
    branch_flows,
    capacity_queue,
    caught_mail,
    checks,
    clients,
    colours,
    confirm,
    connect,
    cutover,
    demo_requests,
    deploy_windows,
    docs,
    domains,
    explain,
    github,
    health,
    help_panel,
    imports,
    instances,
    invitations,
    kubernetes,
    licence,
    logs,
    mail_checks,
    mail_templates,
    maintenance,
    notification_centre,
    notifications,
    odoosh_link,
    odoosh_move,
    odoosh_ssh,
    open_odoo,
    orders,
    ownership,
    plan,
    plugins,
    preferences,
    premium,
    production_mail,
    products,
    profiler,
    project_apps,
    project_resources,
    project_status,
    projects,
    promotion,
    recovery,
    repo_guard,
    repository_setup,
    restore_copy,
    sales,
    server,
    session,
    settings,
    setup_wizard,
    shell,
    starter_data,
    subscriptions,
    suggestions,
    support_ai,
    teams,
    tokens,
    ui_layout,
    updates,
    upgrades,
    users,
    visual_effects,
)
from . import events as stream
from . import masking as masking_api
from .resources import instance_resource, job_resource
from .responses import PREFIX, add_request_id, problem


def _project_event(project_id: str) -> dict[str, object]:
    """A project's live event: its list resource, or {"id", "deleted": true} once it is gone."""
    from sudoo import projects as model

    found = model.get(project_id)
    return projects.project_resource(found) if found else {"id": project_id, "deleted": True}


__all__ = ["PREFIX", "add_request_id", "problem", "register", "stream"]


def register(app: Flask) -> None:
    """Add the API to the Flask app, and tell the live events how to show instances and jobs."""
    api = Blueprint("api_v1", __name__, url_prefix=PREFIX)
    for module in (
        session,
        confirm,
        setup_wizard,
        account,
        account_pictures,
        instances,
        logs,
        connect,
        access_rules,
        production_mail,
        access_requests,
        imports,
        restore_copy,
        recovery,
        mail_checks,
        ownership,
        cutover,
        odoosh_link,
        odoosh_move,
        odoosh_ssh,
        profiler,
        projects,
        project_apps,
        project_resources,
        open_odoo,
        backup_schedule,
        deploy_windows,
        checks,
        promotion,
        branch_flows,
        project_status,
        repo_guard,
        notifications,
        explain,
        ask_ai,
        domains,
        caught_mail,
        settings,
        licence,
        mail_templates,
        maintenance,
        alerts,
        notification_centre,
        preferences,
        ui_layout,
        server,
        kubernetes,
        users,
        invitations,
        tokens,
        capacity_queue,
        backups,
        backup_storage,
        plan,
        github,
        repository_setup,
        docs,
        help_panel,
        plugins,
        health,
        shell,
        teams,
        clients,
        upgrades,
        masking_api,
        updates,
        products,
        starter_data,
        sales,
        orders,
        demo_requests,
        subscriptions,
        suggestions,
        support_ai,
        visual_effects,
        colours,
        premium,
    ):
        api.register_blueprint(module.blueprint)
    resilience.attempt("premium packages' pages", premium.register_packages, api, app)
    app.register_blueprint(api)
    app.register_blueprint(premium.files)
    bus.present("instance", instance_resource)
    bus.present("job", lambda job_id: job_resource(jobs.find(job_id) or jobs.JOBS[job_id]))
    bus.present("domains", domains.domains_resource)
    bus.present("project", _project_event)
    bus.present("build", projects.build_event)
    live.on_change(settings.publish_changes)
