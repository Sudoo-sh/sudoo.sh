"""Roles and what each may do.

Every check in the panel asks for a permission, never for a role (security.require, security.can), so a role is
only a named set of permissions:

    super_admin   Super admin     everything, including the panel's settings, the e-mail texts, where off-site copies
                                  go, and the other super admins
    admin         Administrator   everything except the panel's settings, the e-mail texts and where off-site copies
                                  go (sees plugins, cannot install them); adds and removes instances' custom domains;
                                  restores from and deletes off-site copies; manages teams, project access and
                                  locked branches; upgrades databases to newer Odoo versions; defines products and
                                  starter data templates (products.manage, starter_data.manage)
                                  (instances.upgrade); grants and withdraws Sudoo.sh support access
    maintainer    Maintainer      creates projects and instances and does everything on them except deleting
                                  and database upgrades (restoring backups too); GitHub access
    developer     Developer       follows instances: gets new code, restarts, starts, adds submodules; reads the
                                  e-mails caught from staging and development instances (deleting and releasing
                                  them is for administrators)
    viewer        Viewer          sees instances, their activity and logs
    client        Client          a client of the panel's owner (projects/clients.py): sees only the projects it is
                                  a client of (their branches, instances, links and its activity log), opens and
                                  closes access to them and answers access requests; downloads backups and opens a
                                  shell only where it was given them; nothing of the panel itself

Shells (webshell/): super admins and administrators open terminals in instances' containers (instances.shell,
instances.database_shell); the SHELL_ROLES setting adds maintainers, or maintainers and developers, for the Odoo
container, and SHELL_PSQL_ROLES (SHELL_PSQL_PRODUCTION_ROLES in production) for psql, never more than SHELL_ROLES
(shell_permissions()); viewers never. Only super admins supervise shells (shells.supervise).
Only super admins customise the interface (ui.customise, ui_layout.py); UI_CUSTOMISATION_ROLES "admins" adds
administrators, and UI_CUSTOMISATION off takes it from everyone.
SHELL_ENABLED off takes the shell permissions from everyone. The code profiler (instances.profile) follows the same
pattern: super admins and administrators always, the PROFILER_ROLES setting adds maintainers, or maintainers and
developers; PROFILER_ENABLED off takes it from everyone.

Inside a project, a role's permissions are limited by the level the person has there (teams and grants, locked
branches): projects/access.py. A role is the most anyone can do; a grant never adds to it.

Accounts of earlier versions are renamed once when the panel starts (storage/migrate.py): "admin" becomes a super
admin, "operator" (the sync operator) a developer. API tokens act as an administrator (write scope), a viewer
(read scope), a connected app (instances scope) or a developer token (developer scope).

Sudoo.sh support (support/) acts as a synthetic user with the viewer or admin role, narrowed by its grant
(support.permissions): never accounts, tokens, teams, access, settings or support access itself.

TOKEN_ROLES are roles only an API token can have, never an account (users cannot be given them, and an account's
stored role is checked against ROLES alone):

    connected_app Connected app   lists, creates, starts, pauses, restarts, backs up, extends and deletes
                                  instances; nothing else (no passwords, logs, restores, backups, GitHub, accounts,
                                  tokens or settings). The API narrows it further: security.CONNECTED_APP_ENDPOINTS
                                  and web/v1/instances.CONNECTED_APP_ACTIONS.
    developer_token Developer (API) lists and reads projects, branches and instances, their logs, jobs and caught
                                  e-mails; starts, pauses, restarts, gets new code, updates submodules; creates
                                  and deletes development instances. Never settings, accounts, teams, access,
                                  stages, production, restores, domains, off-site copies or shells. The API
                                  narrows it: security.DEVELOPER_ENDPOINTS and web/v1/instances.DEVELOPER_ACTIONS.
"""

from __future__ import annotations

from dataclasses import dataclass

from sudoo.config import settings

PERMISSIONS: dict[str, str] = {
    "instances.view": "See instances, their figures and activity",
    "instances.logs": "Read Odoo's log",
    "instances.update": "Get new code, restart, start, add submodules",
    "instances.operate": "Pause, switch off, upgrade, switch branch, back up, change automation",
    "instances.create": "Create instances",
    "capacity.manage": "See every request waiting in the capacity queue, move one to the front and cancel any",
    "projects.manage": "Create and link projects (one GitHub repository each), change their settings and the stages "
    "of their branches",
    "branches.create": "Create a branch on GitHub from the panel (a staging or development branch, from an existing "
    "branch of the project; needs the GitHub App to have Contents: write)",
    "projects.move": "Run a project's guided move from Odoo.sh and make upload links for a client's backup (maintainers "
    "hold it while PROJECTS_MOVE_FOR_MAINTAINERS is on)",
    "projects.branding": "Change a project's icon and banner (super admins and administrators; the company heads of "
    "the project's clients when PROJECT_BRANDING_BY_CLIENTS is on, off by default)",
    "projects.access": "Choose who may see and work in a project and its branches (grants, restricted projects and "
    "branches) and lock or unlock branches",
    "teams.manage": "Create, change and delete teams (named groups of accounts that project access is given to)",
    "products.manage": "Create, change and delete products (sets of Odoo modules from the company's repositories); "
    "adding one to a branch needs projects.manage there",
    "products.sell": "Put products on sale in the store, pause and stop their sales (Partner plan); only "
    "administrators",
    "starter_data.manage": "Create, change and delete starter data templates (the data new databases start with); "
    "the rules of a project's stages and branches need projects.manage there",
    "instances.restore": "Restore an instance from a backup (replaces its database and files)",
    "instances.upgrade": "Upgrade an instance's database to a newer Odoo version: test it on a new staging instance, "
    "then upgrade production (with its backup and rollback)",
    "instances.delete": "Delete instances",
    "instances.extend_unlimited": "Extend an instance's lifetime beyond the panel's extension limits, and extend one "
    "that was stopped at the end of its lifetime (which starts it again)",
    "instances.credentials": "See Odoo passwords and ports",
    "instances.connect": "Open an instance's Odoo signed in as one of its users (Connect), and its login link",
    "deploys.force": "Apply an update while its deploy window is closed, or schedule one outside the windows (with a "
    "reason; production also asks to confirm it's you)",
    "instances.resources": "Set an instance's resources: Odoo workers, time and memory limits, Odoo and database limits",
    "projects.resources": "Set a project's and its branches' resources (workers, timeouts, memory) within the "
    "administrator's maxima, and apply them",
    "caught_mail.view": "Read the e-mails caught from staging and development instances (the Mail tab)",
    "caught_mail.manage": "Delete caught e-mails and release them (send a copy to an address)",
    "instances.mail_switch": "Block and allow a production instance's outgoing mail, and send its mail queue now "
    "(super admins and administrators; production also needs projects.manage)",
    "backups.manage": "Download and delete backups; see, check and copy again off-site copies",
    "offsite.configure": "Set up where off-site copies go, and test it",
    "offsite.restore": "Restore an instance from an off-site copy (it is downloaded and verified first)",
    "offsite.delete": "Delete off-site copies",
    "domains.manage": "Add and remove instances' custom domains (seeing them needs instances.view)",
    "github.manage": "Manage deploy keys; see the GitHub App's state",
    "accounts.manage": "Create, change and delete accounts",
    "tokens.manage": "Create and revoke API tokens",
    "audit.view": "Read the audit log",
    "plugins.view": "See installed plugins, the marketplace and purchases",
    "settings.manage": "Change the panel's settings, install and buy plugins, and restart it",
    "mail.manage": "Change the texts of the e-mails the panel sends",
    "instances.shell": "Open a terminal in instances' Odoo (odoo shell too)",
    "instances.database_shell": "Open psql in instances' databases",
    "instances.profile": "Record what an instance's Odoo workers spend their time on (code profiler), and read, "
    "download and delete its recordings",
    "shells.supervise": "See open and past shells, end them and play their recordings",
    "servers.manage": "Add, approve, revoke and remove servers; change their name, region and room",
    "instances.move": "Move instances to another server",
    "support_access.manage": "Grant Sudoo.sh support temporary access to the panel, see it and withdraw it",
    "clients.manage": "Invite clients to projects and take them out (the client portal); only clients open and "
    "close access to their projects",
    "maintenance.manage": "Choose when maintenance Sudoo.sh planned on the panel runs (an update, a newer Odoo, a restart)",
    "updates.manage": "See the panel's updates, check for a new release, and update the panel now, at a chosen time or in "
    "the maintenance window; confirm a major update",
    "orders.manage": "Set the approval layers of orders and who is in each, enter orders, send a returned order "
    "again, cancel one and see every order (members of a layer see only their own layer's orders without it)",
    "orders.create": "Enter new orders, nothing else (the store's API token, scope orders.write)",
    "demos.manage": "See the demo requests, book a free specialist for one, reschedule and cancel bookings, and set "
    "the specialists' working hours",
    "subscriptions.manage": "See and change the subscriptions of customers (their end date, what happens at the end)",
    "support.ask": "Ask AI support to investigate a ticket on a branch and cancel the tickets you asked (people and "
    "API tokens with the support.ask scope); the project's own access still decides which branches",
    "support.read": "Read AI support tickets, their timeline and report on the branches you may see",
    "support.manage": "See every AI support ticket on the panel and cancel any (the settings themselves need "
    "settings.manage)",
    "suggestions.manage": "Set the status of a suggestion (new, planned, done, declined) with a reply, and choose the "
    "other people who may",
    "ui.customise": "Customise the interface for everyone or chosen roles: hide, rename and reorder menu items, list "
    "columns, page sections and tabs (presentation only), export and import the layout (super admins; administrators "
    "too when UI_CUSTOMISATION_ROLES is admins; nobody while UI_CUSTOMISATION is off)",
}


@dataclass(frozen=True, slots=True)
class Role:
    label: str
    description: str
    permissions: frozenset[str]


_VIEW = frozenset({"instances.view", "instances.logs"})
_DEVELOP = _VIEW | {"instances.update", "caught_mail.view", "support.ask", "support.read"}
_MAINTAIN = _DEVELOP | {
    "instances.operate",
    "instances.restore",
    "instances.create",
    "branches.create",
    "instances.credentials",
    "instances.connect",
    "github.manage",
    "projects.manage",
    "projects.move",  # taken away again by permissions() when PROJECTS_MOVE_FOR_MAINTAINERS is off
    "support.ask",
    "support.read",
}
_ADMIN = frozenset(PERMISSIONS) - {
    "settings.manage",
    "mail.manage",
    "offsite.configure",
    "shells.supervise",
    "updates.manage",
    "ui.customise",  # given back by permissions() when UI_CUSTOMISATION_ROLES is "admins"
}
CLIENT = "client"
_CLIENT = frozenset({"instances.view", "instances.logs", "backups.manage", "instances.shell"})
"""The most a client may do, and only in the projects it is a client of: its level there (projects/access.py) gives
backups and the shell only when it was given them."""

ROLES: dict[str, Role] = {
    "super_admin": Role("Super admin", "Everything, including the panel's settings.", frozenset(PERMISSIONS)),
    "admin": Role("Administrator", "Everything except the panel's settings and e-mail texts.", _ADMIN),
    "maintainer": Role("Maintainer", "Creates instances and runs every action on them except deleting.", _MAINTAIN),
    "developer": Role("Developer", "Gets new code, restarts and starts instances, adds submodules.", _DEVELOP),
    "viewer": Role("Viewer", "Sees instances, their activity and logs.", _VIEW),
    "member": Role(
        "Member",
        "No rights by itself: each project's role (from its Access tab, a team or GitHub) decides what they do there.",
        frozenset(),
    ),
    CLIENT: Role("Client", "Sees only its own projects, in the client portal, and opens or closes access to them.",
                 _CLIENT),  # fmt: skip
}
CONNECTED_APP = "connected_app"
_CONNECTED_APP = frozenset(
    {"instances.view", "instances.create", "instances.update", "instances.operate", "instances.delete"}
)
DEVELOPER_TOKEN = "developer_token"
_DEVELOPER_TOKEN = frozenset(
    {
        "instances.view",
        "instances.logs",
        "instances.update",
        "instances.operate",  # only for pause (web/v1/instances.DEVELOPER_ACTIONS)
        "instances.create",  # only development instances
        "instances.delete",  # only development instances
        "caught_mail.view",
    }
)
ORDERS_APP = "orders_app"
SUPPORT_ASK_APP = "support_ask_app"
SUPPORT_READ_APP = "support_read_app"
TOKEN_ROLES: dict[str, Role] = {
    SUPPORT_ASK_APP: Role(
        "AI support (ask)",
        "Asks AI support to investigate a ticket, cancels its own tickets and reads what it asked; nothing else.",
        frozenset({"support.ask", "support.read"}),
    ),
    SUPPORT_READ_APP: Role(
        "AI support (read)",
        "Reads AI support tickets, their timeline and report; asks and changes nothing.",
        frozenset({"support.read"}),
    ),
    ORDERS_APP: Role(
        "Store (orders)",
        "Enters new orders, which then wait for the approval layers; reads and changes nothing else.",
        frozenset({"orders.create"}),
    ),
    CONNECTED_APP: Role(
        "Connected app",
        "Lists, creates, starts, pauses, restarts, backs up, extends and deletes instances; nothing else.",
        _CONNECTED_APP,
    ),
    DEVELOPER_TOKEN: Role(
        "Developer (API)",
        "Reads projects, branches, instances, logs, jobs and caught e-mails; starts, pauses, restarts and updates "
        "instances; creates and deletes development instances. No settings, access, production or restores.",
        _DEVELOPER_TOKEN,
    ),
}
LABELS = {name: role.label for name, role in ROLES.items()}
ADMINISTRATORS = frozenset({"super_admin", "admin"})  # "admins" in REQUIRE_SECOND_FACTOR
STAFF = frozenset(ROLES) - {CLIENT}
"""The panel owner's people: every role but clients."""


NO_RIGHTS = "member"


def normalize(role: str) -> str:
    """A known role, or the role with the fewest permissions ("member": no rights by itself). Never one that sees
    every project: an unknown or missing role must not widen anyone's access."""
    return role if role in ROLES else NO_RIGHTS


DEPLOY_FORCE = "deploys.force"
"""Applying an update while its deploy window is closed (projects/deploy_windows.py): administrators always, maintainers
too when DEPLOY_FORCE_ROLES is "maintainers"; inside a project its Admins, and the levels its roles give it to."""
UI_CUSTOMISE = "ui.customise"
SHELL_PERMISSIONS = frozenset({"instances.shell", "instances.database_shell"})
PROFILE = "instances.profile"
SHELL_ROLES = {"admins": (), "maintainers": ("maintainer",), "developers": ("maintainer", "developer")}
"""Who else may open a shell in an Odoo container, by the SHELL_ROLES setting (super admins and administrators
always may; viewers never)."""


def shell_permissions(role: str, production: bool = False) -> frozenset[str]:
    """The shell permissions the settings add for `role` ("maintainer" or "developer"): the Odoo container's terminal
    by SHELL_ROLES, psql by SHELL_PSQL_ROLES within SHELL_ROLES, and in production by SHELL_PSQL_PRODUCTION_ROLES too.
    Whether production allows shells at all is SHELL_PRODUCTION's (webshell/policy.py)."""
    if role not in SHELL_ROLES.get(settings.shell_roles, ()):
        return frozenset()
    choices = [settings.shell_psql_roles]
    if production:
        choices.append(settings.shell_psql_production_roles)
    if all(role in SHELL_ROLES.get(choice, ()) for choice in choices):
        return SHELL_PERMISSIONS
    return frozenset({"instances.shell"})


def permissions(role: str) -> frozenset[str]:
    if role in TOKEN_ROLES:
        return TOKEN_ROLES[role].permissions
    role = normalize(role)
    found = ROLES[role].permissions
    if role == "maintainer" and not settings.projects_move_for_maintainers:
        found = found - {"projects.move"}
    if role == "maintainer" and settings.deploy_force_roles == "maintainers":
        found = found | {DEPLOY_FORCE}
    if not settings.ui_customisation:  # the interface layout switched off: nobody changes it
        found = found - {UI_CUSTOMISE}
    elif role == "admin" and settings.ui_customisation_roles == "admins":
        found = found | {UI_CUSTOMISE}
    if role == CLIENT:  # a shell only while shells are on; never the profiler
        return found if settings.shell_enabled else found - SHELL_PERMISSIONS
    if not settings.profiler_enabled:  # the profiler switched off: nobody has it (the Tools tab disappears)
        found = found - {PROFILE}
    elif role in SHELL_ROLES.get(settings.profiler_roles, ()):
        found = found | {PROFILE}
    if not settings.shell_enabled:  # shells switched off: nobody has them (the Shell tab disappears)
        return found - SHELL_PERMISSIONS
    return found | shell_permissions(role)


def label(role: str) -> str:
    """The role's name as people read it (also for a token's role)."""
    return TOKEN_ROLES[role].label if role in TOKEN_ROLES else ROLES[normalize(role)].label
