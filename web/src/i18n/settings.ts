/**
 * The Settings page: tabs, groups, the name of every setting, its choices, and its explanation. The server sends each
 * setting's explanation in English (`description`); the English page shows the server's, the Arabic page these
 * (`descriptions`), and the server's for a setting this page does not know yet. Setting names (`SMTP_HOST`) and values
 * ("auto", "acme") stay as they are written in `.env`.
 */
import type { ReactNode } from "react";

const webhookTitles = (address: string, format: string, secret: string) =>
  Object.fromEntries(
    [1, 2, 3].flatMap((n) => [
      [`alert_webhook_${n}_url`, address],
      [`alert_webhook_${n}_format`, format],
      [`alert_webhook_${n}_secret`, secret],
    ]),
  ) as Record<string, string>;

const webhookChoices = (json: string) =>
  Object.fromEntries(
    [1, 2, 3].map((n) => [
      `alert_webhook_${n}_format`,
      { json, slack: "Slack", discord: "Discord", teams: "Microsoft Teams" },
    ]),
  ) as Record<string, Record<string, string>>;

const en = {
  title: "Settings",
  lead: (env: ReactNode) => [
    "Changes apply at once and are kept on top of the server's ",
    env,
    ". Use .env brings back its value. Passwords are stored encrypted and never shown.",
  ],
  tabsLabel: "Settings",
  tabs: {
    general: "General",
    instances: "Instances",
    resources: "Resources",
    odoo: "Odoo",
    backups: "Backups",
    security: "Sign-in and security",
    domains: "Addresses and domains",
    email: "E-mail",
    servers: "Servers",
    alerts: "Alerts",
    github: "GitHub and updates",
    marketplace: "Marketplace",
    plan: "Plan",
    support: "Support access",
    clients: "Client portal",
    maintenance: "Maintenance",
    sales: "Selling",
    advanced: "Advanced",
    about: "About",
  },
  groups: {
    visualEffects: {
      title: "Visual effects",
      text: "Seasonal decoration such as snow or leaves over the panel's pages: whether it is allowed, and how much it may draw",
    },
    colourPlugins: {
      title: "Colours",
      text: "Another colouring of the panel from a plugin: whether it is allowed, who sees it and how strong it is",
    },
    supportBundle: {
      title: "Support ownership",
      text: "Who supports this panel's users, and where Send to support sends an instance's support bundle",
    },
    deploys: {
      title: "Builds and cutovers",
      text: "The repository check before a build, a build whose modules failed, and the checklist before production is upgraded or moved",
    },
    restoreChecks: {
      title: "Restore checks",
      text: "Scheduled restore tests of production's backups, and the free disk and memory checked before a restore",
    },
    handoff: {
      title: "Handoff and export",
      text: "Handoff packs of projects, handing a project over, the full export, and the notice before a plan ends",
    },
    mailChecks: {
      title: "Mail checks",
      text: "Test inbound e-mails for staging and development, and production's outgoing mail status",
    },
    costs: { title: "Cost view", text: "What the server costs, shared between the projects by their instances" },
    interface: {
      title: "Customise the interface",
      text: "Who may hide, rename and reorder menus, list columns, page sections and tabs for everyone or chosen roles, and the limits of the layout",
    },
    contact: {
      title: "Contact and appearance",
      text: "Who people are told to contact, the accent colour of the panel and its e-mails, and the panel's language for accounts that have not chosen one",
    },
    newInstances: { title: "New instances", text: "What a new instance starts with; each instance can change its own" },
    stages: {
      title: "Stages",
      text: "Production instances are never paused or deleted automatically, are backed up every day and always updated safely. Staging instances get a longer lifetime. 0 turns the production limit off",
    },
    expiry: {
      title: "Instance lifetime",
      text: "What happens when an instance expires: the warning e-mail, the days it stays stopped before deletion, and how far people may extend it themselves",
    },
    projects: {
      title: "Projects",
      text: "Each project is one GitHub repository. These are the defaults of every project; a project can change all but the first on its Settings tab",
    },
    howMany: {
      title: "How many instances",
      text: "How many instances, and how often a new one can be created. 0 turns a limit off",
    },
    capacity: {
      title: "Capacity",
      text: "How many instances this server runs comfortably at once, and when the panel warns. 0 turns the hard limit off: the panel then only warns",
    },
    resourceRules: {
      title: "Computed limits and the reservation check",
      text: "How the limits of Odoo and its database follow the workers, and whether a change the server cannot hold is refused",
    },
    rightSize: {
      title: "Do the limits fit?",
      text: "When an instance's Resources card says that a limit is far above its highest measured use or nearly reached. Advice only, and only for Odoo: ERPNext instances and instances on Kubernetes have none yet",
    },
    storageQuotas: {
      title: "Storage",
      text: "Database and files of each instance, measured every hour, against a soft quota per stage. Alerts only: nothing is refused or stopped",
    },
    containers: {
      title: "Instance processes and logs",
      text: "Process limit and logs of each instance's Odoo and database, applied when an instance next starts, and what happens when someone changes them by hand. Processor and memory: the Resources tab",
    },
    gateway: {
      title: "Gateway",
      text: "What visitors may send to an instance through the gateway, which every instance shares",
    },
    odooOffer: { title: "Odoo", text: "Whether new instances can be made with Odoo" },
    erpnext: {
      title: "ERPNext",
      text: "Business software other than Odoo that this panel can run too",
    },
    accessRules: {
      title: "Production access rules (beta)",
      text: "Let production instances limit who may open them, by country and by address; the rules themselves are in each instance's Settings tab",
    },
    versions: {
      title: "Odoo versions and downloads",
      text: "Which versions are offered and where Odoo and PostgreSQL come from",
    },
    enterprise: { title: "Enterprise add-ons", text: "Where the Enterprise add-ons of each version are" },
    health: {
      title: "Project health score",
      text: "One score from 0 to 100 per project and production branch: what counts, how much, and its colours",
    },
    upgrades: {
      title: "Database upgrades",
      text: "How databases move to a newer Odoo version: Odoo's upgrade service for Enterprise, OpenUpgrade for Community",
    },
    backups: {
      title: "Backups",
      text: "Each instance used during the day is backed up once, at this time (production instances every day, whatever these say); it keeps only its latest daily backup",
    },
    openOdoo: {
      title: "Open Odoo",
      text: "Who Open Odoo signs in as, and what it asks first. Projects and branches can choose their own values on their Settings tab",
    },
    codeChecks: {
      title: "Code checks",
      text: "Checks after every build, each in an isolated container, that only report. Projects and their stages switch each one on their Settings tab, within what the server locks",
    },
    submodules: {
      title: "Submodules of other projects",
      text: "Whether a submodule may be the repository of another project of this panel. Each project can allow chosen projects on its Settings tab",
    },
    signIn: {
      title: "Sign-in",
      text: "Second factors, how people sign in, and how long a session lasts before signing in again",
    },
    signInEmail: {
      title: "Sign-in e-mail and recovery codes",
      text: "Tell people about every sign-in to their account, and how many recovery codes an authenticator app comes with",
    },
    signInWays: {
      title: "Ways to sign in",
      text: "Password, a code by e-mail or GitHub, chosen per account on the Accounts page. At least one super admin always keeps a password",
    },
    projectRoles: {
      title: "Project roles and access",
      text: "Roles per stage in each project, the e-mails people get when their access changes, temporary access and the regular access review",
    },
    invitations: {
      title: "Invitations",
      text: "New people are invited by e-mail and choose their own password. How long a link works, and when a password may still be set for them",
    },
    requests: { title: "Requests per minute", text: "How many requests one person may send. 0 turns a limit off" },
    premium: {
      title: "Premium features",
      text: "How premium features install and stay tied to this server, and the public addresses Sudoo.sh points managed subdomains at",
    },
    askAi: {
      title: "Ask AI",
      text: "A button where a build, a check or an instance failed: an installed plugin explains what went wrong. Set the plugin up on the Plugins page first.",
    },
    pluginRequests: {
      title: "Plugins' outbound requests",
      text: "Limits of a plugin's requests to the addresses you approved",
    },
    mcp: {
      title: "MCP: assistant programs",
      text: "Let a person's own assistant program use the panel through an installed MCP plugin, with that person's rights. It connects to this panel's address followed by /mcp, with an API token that was allowed for MCP. An assistant that runs on the internet needs this address to be reachable from the internet.",
    },
    pluginServices: {
      title: "Plugins",
      text: "Limits of what a plugin can ask of the panel for a person",
    },
    supportAccess: {
      title: "Support access",
      text: "Whether administrators may let Sudoo.sh support into the panel for a while, and for how long at most",
    },
    topologyShare: {
      title: "Topology shared with Sudoo.sh",
      text: "Whether Sudoo.sh staff may follow this panel's servers, instances and traffic live: coarse figures and pseudonymous ids, no customer data",
    },
    portalAddress: { title: "The portal's address", text: "Where your clients sign in, and the company name they see" },
    clientSwitch: {
      title: "Clients' switch",
      text: "How long clients may open their projects for, access requests, and emergency access",
    },
    maintenanceWindows: {
      title: "Maintenance windows",
      text: "When maintenance Sudoo.sh plans on this panel runs: the quick choices, and the default window that applies when nobody chooses. Times are in the panel's time zone",
    },
    maintenanceRuns: {
      title: "Reminders and running",
      text: "Who is told and when, whether clients choose, and how the work runs",
    },
    panelUpdates: {
      title: "Panel updates",
      text: "Where the Updates page looks for new panel releases, and the standing rule for minor and patch updates. A major update always waits for a super admin unless you allow it here",
    },
    salesOrders: {
      title: "Orders and selling",
      text: "How long selling keeps working without the hub's lease, who approves, and when sold modules are installed. The approval layers and their members are on the Orders page",
    },
    salesDemos: {
      title: "Demo bookings",
      text: "Default length, the grid of times, how far ahead, reminders and the default working hours. Specialists are on the Demos page",
    },
    salesSubscriptions: {
      title: "Subscriptions",
      text: "Reminders before the end, what the end does (always after a backup) and how often the panel looks",
    },
    salesSuggestions: { title: "Suggestions board", text: "Ideas, votes and comments of the company's own people" },
    webShell: {
      title: "Web shell",
      text: "Who may open a terminal in an instance's Odoo or database from the panel, where, for how long, and how many at once. Viewers never can",
    },
    shellRecordings: {
      title: "Shell recordings",
      text: "Recordings of what is typed and shown in shells, encrypted; only super admins can play them. How long they are kept and how much space they take",
    },
    profiler: {
      title: "Code profiler and audit exports",
      text: "Who may record what an instance's Odoo workers spend their time on (the Tools tab), for how long, how many recordings are kept; and how many entries an export of the audit log holds",
    },
    mailCatcher: {
      title: "Mail catcher",
      text: "Staging and development instances never send real e-mail: it is caught and shown on their Mail tab. How long it is kept, how much, and whether administrators may release a copy",
    },
    productionMail: {
      title: "Production outgoing mail",
      text: "Whether a production instance's Settings tab shows its outgoing mail and the switch Allowed / Blocked, which waiting e-mails may be discarded before allowing again, and when a block left on is alerted",
    },
    servers: {
      title: "Servers",
      text: "This server's name and region, and how the agents of the other servers reach the panel, report and wait for it",
    },
    moves: {
      title: "Moving instances",
      text: "Limits of moving an instance to another server: the instance is offline while it moves",
    },
    help: {
      title: "Help",
      text: "Where the help panel (the ? button) sends people: the documentation site and Contact support",
    },
    publicAddress: {
      title: "How people reach this server",
      text: "Direct: this server answers on ports 80 and 443 itself and gets certificates from the certificate authority (recommended). Proxy: your own reverse proxy or load balancer in front handles https. Tunnel: an outgoing tunnel, for a server that cannot open ports. A change applies when the panel restarts",
    },
    ownDomain: {
      title: "Your own domain (Cloudflare Tunnel)",
      text: "The domain whose DNS is on Cloudflare and the token of your named tunnel. Save both, then use Move to your own domain below",
    },
    customDomains: {
      title: "Custom domains",
      text: "Instances answering on your clients' own domains over https. acme: ports 80 and 443 of this server must be open, and choosing it agrees to the certificate authority's terms. external: your own proxy handles https",
    },
    certificates: {
      title: "Certificates",
      text: "Where certificates come from and when they are renewed. staging gives certificates browsers do not trust, for trying things out",
    },
    managedSubdomains: {
      title: "Managed subdomains",
      text: "A name under Sudoo.sh's domain for every instance, on every plan: <branch>.<stage>.<company>.<base>. Sudoo.sh keeps its DNS; this panel gets its certificate (ports 80 and 443 must reach this server)",
    },
    checks: { title: "Checks", text: "How a domain is checked before its certificate is asked for" },
    email: {
      title: "E-mail",
      text: "The mailbox that sends sign-in codes, for example a Gmail account with an app password",
    },
    recipients: {
      title: "Who receives alerts",
      text: "Alerts by e-mail, through the mail settings of the E-mail tab. The bell at the top lists them for everyone who may read the audit log",
    },
    superAdminMail: {
      title: "Other e-mails to super admins",
      text: "Notices super admins get besides alerts, one switch per kind. Only super admins are concerned: others who get the same e-mail still do. E-mails about a person's own sign-in, second factor or password are not here and always go to that person as set in Sign-in and security",
    },
    jobs: {
      title: "Jobs and backups",
      text: "Alerted as soon as they happen, with the plain explanation and a link to the job",
    },
    instancesServer: {
      title: "Instances and server",
      text: "Problems that last are alerted after their minutes, and a notice follows when they are over",
    },
    certificateAlerts: {
      title: "Certificates",
      text: "A custom domain's certificate could not be issued or renewed, or expires soon",
    },
    keepPolicy: {
      title: "Keep policy",
      text: "How many daily, weekly and monthly backups each instance keeps, and how long the other kinds are kept",
    },
    restoreToNew: {
      title: "Restore to a new instance",
      text: "A backup goes into a new instance; the instance it was taken from is not touched",
    },
    projectDeletion: {
      title: "Deleting projects",
      text: "Whether a project can be deleted together with its instances, and who may do it",
    },
    pushes: {
      title: "Pushes that arrive together",
      text: "How long a push waits for more, so that several become one update",
    },
    deployWindows: {
      title: "Deploy windows",
      text: "When pushes are applied: projects, stages and branches set their windows and freezes",
    },
    confirmations: {
      title: "Confirmations",
      text: "Which dangerous actions on an instance ask for its name before they run, and whether restarting production asks first",
    },
    seamless: {
      title: "Seamless updates",
      text: "Updates on the Docker engine: code-only ones switch visitors over without a restart page; upgrades are rehearsed on a copy, then applied while visitors are held for a moment",
    },
    backupSchedule: {
      title: "Backup schedule",
      text: "How often each stage is backed up automatically, and when its daily backup runs. Projects and branches can back up more often in their settings",
    },
    backupStorage: {
      title: "Backup storage",
      text: "Copies of backups on other storage through destination plugins: a mounted folder (NAS), or S3, SFTP and others from the marketplace. Each copy is encrypted before it leaves this server and checked by its checksum",
    },
    offsiteStorage: {
      title: "Off-site copies",
      text: "Backups copied to storage away from this server: S3-compatible storage, an SFTP server, a WebDAV folder or Google Drive. Every backup of a production instance is copied while this is on. You can change the storage at any time: copies made before stay where they are, listed with their storage. Secrets are stored encrypted and never shown",
    },
    offsiteS3: {
      title: "S3-compatible storage",
      text: "Cloudflare R2, AWS S3, Backblaze B2, MinIO or any storage with the S3 API",
    },
    offsiteSftp: {
      title: "SFTP server",
      text: "A server you reach over SSH. Sign in with a password or a private key; the server's host key is pinned, so a server that shows another key is refused",
    },
    offsiteWebdav: {
      title: "WebDAV folder",
      text: "A folder on Nextcloud, ownCloud or any WebDAV server. Use an app password where the server offers one",
    },
    offsiteGdrive: {
      title: "Google Drive",
      text: "A folder in Google Drive, reached with a service account's JSON key or with an OAuth refresh token",
    },
    offsiteRules: {
      title: "What is copied and checked",
      text: "Which backups go off-site, and how often the newest copy of each instance is downloaded again and checked",
    },
    offsiteRetention: {
      title: "Off-site retention",
      text: "Per instance, the newest copy of each of the most recent days and months is kept. The newest verified copy is never removed",
    },
    offsiteAlerts: {
      title: "Off-site copies",
      text: "A backup could not be copied off-site or a copy failed its check, or a production instance has had no successful copy for too long",
    },
    howOften: {
      title: "How often",
      text: "The same alert is sent once per quiet period; repeats only count up in the bell",
    },
    notificationCentre: {
      title: "Notification centre",
      text: "How long the bell keeps pushes, builds and alerts, and how much each person's preferences may take",
    },
    codeUpdates: {
      title: "Code updates",
      text: "How new code reaches the instances: how often GitHub is checked, and what else starts an update",
    },
    branchFlows: {
      title: "Branch flows",
      text: "Merging one branch into another, forking a branch, switching production to another branch's code, and renaming the production address",
    },
    monitoring: {
      title: "Monitoring",
      text: "How often figures are measured, how long they are kept, and where the Cloudflare connector is downloaded from",
    },
    stayingUp: {
      title: "When something fails",
      text: "When a failing plugin is switched off, how soon background work that failed starts again, and the limits that keep a stuck job or a full queue from holding the panel",
    },
  },
  webhook: (n: number) => `Webhook ${n}`,
  webhookFirst:
    "Alerts posted to Slack, Discord, Teams (their incoming webhook address) or your own system (signed JSON). https only",
  webhookOther: "Another place alerts are posted to",
  titles: {
    restore_test_every_days: "Test a restore of production every (days)",
    restore_test_offsite: "Test the off-site copy too",
    restore_test_results_kept: "Restore test results kept",
    restore_preflight: "Check room before a restore",
    restore_space_margin_percent: "Extra free disk for a restore (%)",
    restore_min_free_memory_mb: "Free memory needed for a restore (MB)",
    cutover_checklist: "Cutover checklist",
    cutover_checklist_steps: "Cutover checklist steps",
    cutover_checklist_valid_hours: "A saved checklist counts for (hours)",
    engine_move_no_answer: "When Odoo does not answer after a move",
    frappe_enabled: "Offer ERPNext for new instances",
    odoo_enabled: "Offer Odoo for new instances",
    build_failed_modules_status: "A build whose modules failed to upgrade",
    failure_log_lines: "Lines kept with a failure",
    install_python_requirements: "Install Python requirements on builds",
    install_python_requirements_timeout_seconds: "Time for installing them (seconds)",
    install_python_requirements_max_mb: "Most space for one instance's libraries (MB)",
    requirements_pinned_only: "Only exact versions",
    requirements_require_hashes: "Require hashes",
    requirements_allow: "Allowed packages",
    requirements_deny: "Refused packages",
    requirements_protect_system: "Protect Odoo's own libraries",
    kubernetes_requirements_internet: "Kubernetes: download Python libraries",
    kubernetes_requirements_ports: "Kubernetes: ports for Python libraries",
    kubernetes_requirements_addresses: "Kubernetes: address ranges for Python libraries",
    build_preflight: "Check the repository before a build",
    build_preflight_pinned: "Also check pinned submodule commits",
    build_preflight_timeout_seconds: "Time for each check (seconds)",
    create_access_check: "Check code access before creating",
    create_access_check_cache_seconds: "Remember the code access check (seconds)",
    create_repository_check: "Ask the repository first",
    create_repository_check_seconds: "Longest wait for that answer (seconds)",
    errors_technical_details: "Technical details under error messages",
    git_max_parallel: "Git processes at once",
    instance_owner_change: "Who may change an instance's owner",
    project_handoff_export: "Handoff packs",
    project_transfer: "Hand projects over",
    full_export: "Full export",
    plan_end_notice_days: "Notice before a plan ends (days)",
    mail_inbound_test: "Test inbound e-mails",
    mail_inbound_domain: "Domain of the test inbound addresses",
    mail_status_production: "Production mail status",
    mail_status_days: "Days the mail status counts",
    mail_daily_limit: "E-mails a production instance may send a day",
    support_contact: "Support contact",
    support_bundle_email: "Support team's address for bundles",
    support_bundle_log_lines: "Log lines a support bundle may include",
    server_monthly_cost: "What the server costs a month",
    cost_currency: "Currency of the cost view",
    cost_per_environment: "One environment a month elsewhere",
    licence_required_version: "Required licence version",
    link_deadline_days: "Days to link to Sudoo.sh",
    require_second_factor: "Second factor required for",
    session_idle_minutes: "Sign out after inactivity, minutes",
    session_max_hours: "Longest session, hours",
    super_admin_requires_authenticator: "Super admins must use the authenticator app",
    totp_clock_window_steps: "Authenticator code clock tolerance",
    confirm_window_minutes: "Confirm it's you lasts, minutes",
    open_odoo_default_user: "Default Odoo user",
    open_odoo_confirm_non_production: "Confirm it's you in development and staging",
    open_production_confirmation: "Confirmation in production",
    open_production_confirmation_locked: "Lock the production confirmation",
    submodules_of_other_projects: "Allow every project's repository as a submodule",
    confirm_idle_minutes: "Confirm it's you ends when away, minutes",
    sign_in_pending_seconds: "Second step of sign-in waits, seconds",
    sign_in_code_max_failures: "Wrong sign-in codes before a wait",
    sign_in_code_window_minutes: "Wrong sign-in codes count for, minutes",
    sign_in_confirms: "Signing in counts as Confirm it's you",
    mail_from: "Sender",
    smtp_host: "Mail server",
    smtp_port: "Port",
    smtp_security: "Encryption",
    smtp_username: "User name",
    smtp_password: "Password",
    mail_templates_dir: "Own e-mail frame (layout.html) folder",
    sign_in_email: "E-mail people at each sign-in",
    sign_in_email_opt_out: "People may turn it off for themselves",
    sign_in_email_when: "When the sign-in e-mail goes",
    sign_in_known_devices: "Devices remembered per account",
    device_cookie_days: "Days a browser keeps its device cookie",
    sign_in_methods: "How accounts sign in",
    client_sign_in_methods: "How client accounts sign in",
    email_code_sign_in: "Offer a code by e-mail",
    email_code_sends_per_hour: "Codes one address may ask for per hour",
    email_code_sends_per_hour_per_account: "Codes one account is sent per hour",
    github_sign_in: "Offer Continue with GitHub",
    github_sign_in_orgs: "GitHub organisations that may sign in",
    github_sign_in_role: "Role of a new account from those organisations",
    github_sign_in_skips_second_factor: "Accept GitHub's two-factor authentication",
    github_access_from_repositories: "Project access follows repository permissions",
    github_access_check_minutes: "Read repository permissions again every (minutes)",
    github_read_role: "Role GitHub's read permission gives in new projects",
    project_access_model: "Access model of new projects",
    access_emails: "E-mail people about their project access",
    role_change_emails: "E-mail people when their panel role changes",
    access_requests: "Allow temporary access requests",
    access_request_max_hours: "Longest temporary access (hours)",
    access_review: "Send access reviews to project admins",
    access_review_days: "Days between access reviews",
    recovery_codes_count: "Recovery codes per account",
    passkeys: "Passkeys",
    passkeys_max_per_account: "Passkeys per account",
    invitation_hours: "Invitation link works for, hours",
    invitation_password_fallback: "Setting a password instead of inviting",
    invitations_per_hour: "Invitations per administrator per hour",
    access_request_domains: "Domains that may ask for an account",
    sub_address_policy: "Sub-addressed e-mail addresses",
    sub_address_domains: "Domains the sub-address rule applies to",
    sub_address_separators: "Characters that start a tag",
    rate_limit_reads_per_minute: "Reading requests per minute",
    rate_limit_changes_per_minute: "Changing requests per minute",
    max_concurrent_requests: "Requests worked on at once",
    request_queue_seconds: "Seconds a request waits for its turn",
    ask_ai_enabled: "Offer Ask AI",
    ask_ai_who: "Who may ask",
    ask_ai_questions_per_month: "Questions per month",
    ask_ai_tokens_per_month: "Monthly budget (tokens)",
    ask_ai_tokens_per_question: "Tokens per question",
    ask_ai_seconds: "Longest question (seconds)",
    ask_ai_requests: "Provider requests per question",
    ask_ai_file_calls: "File look-ups per question",
    ask_ai_per_person_hour: "Questions per person per hour",
    ask_ai_running: "Questions at once",
    ask_ai_log_lines: "Log lines sent",
    ask_ai_keep_days: "Keep answers (days)",
    plugin_http_timeout_seconds: "Longest outbound request (seconds)",
    plugin_http_request_kb: "Largest outbound request (KB)",
    plugin_http_answer_kb: "Largest answer (KB)",
    mcp_enabled: "Allow MCP",
    mcp_plugin: "Plugin that answers",
    mcp_requests_per_minute: "Requests per minute, per token",
    mcp_stream_seconds: "Longest streamed answer (seconds)",
    mcp_max_streams: "Streamed answers open at once",
    plugin_log_lines: "Log lines per request",
    plugin_wait_seconds: "Longest wait for a job (seconds)",
    support_access: "Support access",
    support_access_max_hours: "Longest support access (hours)",
    share_topology_with_sudoo: "Share the topology with Sudoo.sh",
    topology_include_names: "Include real names",
    topology_interval_seconds: "Seconds between snapshots",
    portal_domain: "Client portal's address",
    portal_name: "Your company's name in the portal",
    client_open_hours: '"Open for a time" choices (hours)',
    client_open_max_hours: "Longest opening by a client (hours)",
    client_closing: "Clients may close a project or a branch",
    project_locks: "Clients may lock a whole project",
    branch_locks: "Clients may lock a branch",
    closed_projects_shut: "A closed project is shut to people the client does not let through",
    closed_shut_super_admin: "Shut closed projects to super admins too",
    lock_reason_min: "Fewest characters of a lock's reason",
    client_request_hours: "Hours an access request asks for",
    client_request_max_hours: "Longest access request (hours)",
    client_request_expire_hours: "Unanswered requests lapse after (hours)",
    client_emergency_access: "Emergency access allowed for new clients",
    client_emergency_minutes: "Emergency access lasts (minutes)",
    client_confirmations: "Clients confirm changes by e-mail",
    client_confirm_minutes: "Confirmation link and code work for (minutes)",
    maintenance_default_window: "Default maintenance window",
    maintenance_default_days: "Days of the default window",
    maintenance_tonight_time: '"Tonight" starts at',
    maintenance_weekend_day: '"This weekend" falls on',
    maintenance_choose_hours: "Time to choose (hours)",
    maintenance_cutoff_hours: "Default applies before the deadline (hours)",
    maintenance_lead_minutes: "Soonest start (minutes from now)",
    maintenance_reminder_hours: "Reminders before the start (hours)",
    maintenance_remind_clients: "E-mail the clients of affected projects",
    maintenance_client_choice: "Clients may choose the time",
    maintenance_backup_first: "Back up before updating Odoo",
    maintenance_update_wait_hours: "A panel update waits for the new version (hours)",
    update_release_source: "Look for new panel releases",
    update_release_repo: "Releases of the repository",
    update_auto_rule: "Standing rule for minor and patch updates",
    update_auto_major: "Major updates run without a super admin",
    sales_lease_grace_hours: "Selling keeps working without the lease (hours)",
    sales_company_heads_max: "Company heads per project (at most)",
    subscription_retention_days: "Reactivation possible for (days after the end)",
    mail_arabic_digits: "Arabic-Indic digits in Arabic e-mails",
    orders_separate_approvers: "One person approves one layer only",
    orders_install_on_approval: "Install as soon as the last layer approves",
    demo_minutes: "Length of a demo (minutes)",
    demo_slot_minutes: "Grid of demo times (minutes)",
    demo_days_ahead: "Book up to (days ahead)",
    demo_reminder_hours: "Reminders before a demo (hours)",
    demo_working_hours: "Default working hours",
    demo_instance_days: "Delete a demo instance after (days)",
    demo_sources: "Where a demo's Odoo can come from",
    demo_ready_email: "“Your demo is ready” e-mail",
    sales_trial_days: "Length of a free trial (days)",
    subscription_reminder_days: "Reminders before the end (days)",
    subscription_daily_reminders: "Then one reminder every day",
    subscription_end_action: "At the end",
    subscription_check_minutes: "Look for reminders and ends every (minutes)",
    suggestions_enabled: "Suggestions board",
    shell_enabled: "Shells in the panel",
    profiler_enabled: "Code profiler",
    profiler_roles: "Who may record profiles",
    profiler_production: "Profiles of production instances",
    profiler_max_minutes: "Longest recording, minutes",
    profiler_keep: "Recordings kept per instance",
    profiler_rate: "Samples per second",
    profiler_image: "Profiler package",
    audit_export_max_rows: "Most entries in an audit export",
    shell_roles: "Who may open a shell",
    shell_production: "Shells in production instances",
    shell_psql_roles: "Who may open psql",
    shell_psql_production_roles: "Who may open psql in production",
    shell_root: "Root shells for super admins",
    shell_pip_protect_system: "pip in the Terminal: protect Odoo's own libraries",
    shell_requires_2fa: "Shells need a second factor",
    shell_idle_minutes: "Close after minutes without typing",
    shell_max_minutes: "Longest shell, minutes",
    shell_max_per_user: "Open shells per person",
    shell_max_per_instance: "Open shells per instance",
    shell_ticket_seconds: "Connection ticket valid for, seconds",
    shell_recording: "Record shells",
    shell_recording_days: "Keep recordings and the list of shells, days",
    shell_recording_max_mb: "Largest recording of one shell, MB",
    shell_recordings_total_mb: "Space for all recordings, MB",
    mail_catcher_retention_days: "Keep caught e-mail, days",
    mail_catcher_max_messages: "E-mails kept per instance",
    mail_catcher_max_mb: "Space per instance, MB",
    mail_catcher_max_message_mb: "Largest e-mail, MB",
    mail_catcher_release: "Administrators may release a copy",
    production_mail_switch: "Show the production outgoing mail switch",
    production_mail_stale_hours: "Stale waiting e-mails, hours",
    production_mail_block_alert_hours: "Alert after a block of, hours",
    kubernetes_mail_egress: "E-mail from Kubernetes instances",
    server_name: "Name of this server",
    server_region: "Region of this server",
    servers_panel_url: "Address for other servers",
    servers_join_code_minutes: "Join code valid for (minutes)",
    servers_heartbeat_seconds: "Report every (seconds)",
    servers_offline_seconds: "Offline after (seconds)",
    servers_request_seconds: "Wait for an answer (seconds)",
    servers_wait_minutes: "Jobs wait for the panel (minutes)",
    servers_package_retry_times: "New tries of a failed package download",
    servers_package_retry_seconds: "First pause before a new try (seconds)",
    servers_package_retry_max_minutes: "Longest pause between tries (minutes)",
    servers_instances_kept: "Instances kept per server",
    servers_report_kb: "Largest instance or job report (KB)",
    servers_log_entries_per_day: "Log entries per server a day",
    move_max_backup_gb: "Largest backup to move (GB)",
    move_chunk_mb: "Copy in pieces of (MB)",
    move_at_once: "Moves at the same time",
    move_health_seconds: "Time to answer after a move (seconds)",
    docs_url: "Documentation site",
    support_url: "Support address",
    hub_support_url: "Sudoo.sh help desk",
    plan_pricing_url: "Plans and prices page",
    plan_account_url: "Sudoo.sh account site",
    max_instances: "Instances on this server",
    max_instances_per_user: "Instances per person",
    create_cooldown_minutes: "Minutes between two creations",
    max_initial_modules: "Modules chosen for a new instance, at most",
    capacity_reserve_mb: "Memory kept for the system, MB",
    capacity_reserve_percent: "Memory kept for the system, %",
    capacity_instance_memory_mb: "Memory per instance until measured, MB",
    capacity_warning_percent: "Warn from server memory use, %",
    resources_max_odoo_workers: "Workers, at most",
    resources_max_odoo_cron_threads: "Cron workers, at most",
    resources_max_odoo_limit_request: "Requests per worker, at most",
    resources_max_odoo_limit_memory_soft_mb: "Memory per worker before recycling, at most, MB",
    resources_max_odoo_limit_memory_hard_mb: "Memory per worker, at most, MB",
    resources_max_odoo_limit_time_cpu: "Processor time per request, at most, seconds",
    resources_max_odoo_limit_time_real: "HTTP timeout, at most, seconds",
    resources_max_odoo_limit_time_real_cron: "Scheduled actions timeout, at most, seconds",
    resources_max_odoo_memory_limit: "Odoo memory, at most",
    resources_max_odoo_cpu_limit: "Odoo cores, at most",
    resources_max_db_memory_limit: "Database memory, at most",
    resources_max_db_cpu_limit: "Database cores, at most",
    resources_max_db_max_connections: "Database connections, at most",
    resources_computed_limits: "Compute Odoo's limits from the workers",
    resources_base_memory_mb: "Odoo memory beside its workers, MB",
    resource_sizes: "Resource sizes",
    resources_reservation_check: "Refuse changes the server cannot hold",
    capacity_overcommit: "Share of staging and development memory counted",
    right_size_advice: "Say when limits do not fit",
    right_size_period_days: "Look back over, days",
    right_size_min_days: "Measure before advising, days",
    right_size_min_days_production: "Measure production before advising, days",
    right_size_measured_percent: "Measured share of that time, %",
    right_size_margin_percent: "Room above the peak, %",
    right_size_margin_percent_production: "Room above the peak in production, %",
    right_size_nearly_full_percent: "Nearly reached from, %",
    right_size_saving_percent: "Advise lower from a saving of, %",
    right_size_min_db_memory_mb: "Database memory, at least, MB",
    right_size_min_odoo_cores: "Odoo cores, at least",
    right_size_min_db_cores: "Database cores, at least",
    storage_measure_minutes: "Measure storage every, minutes",
    storage_quota_gb_production: "Production storage quota, GB",
    storage_quota_gb_staging: "Staging storage quota, GB",
    storage_quota_gb_development: "Development storage quota, GB",
    storage_warning_percent: "Near the quota from, %",
    alert_storage: "Storage near or over its quota",
    max_running_instances: "Running instances at most",
    max_running_non_production_per_user: "Running instances per person at most (not production)",
    slot_store_wait_seconds: "Seconds to wait when recording a starting instance",
    capacity_queue: "Wait for capacity instead of being refused",
    gateway_max_upload_mb: "Largest upload, MB",
    gateway_idle_timeout_seconds: "Give up on a silent upload after, seconds",
    gateway_websocket_max_message_mb: "Largest WebSocket message, MB",
    access_rules_beta: "Production access rules (beta)",
    access_rules_geo_missing: "Without the country database",
    access_rules_geo_download: "Download the country database every month",
    access_rules_geo_url: "Country database address",
    access_rules_geo_max_age_days: "Country database counts as old after (days)",
    access_rules_pass_hours: "Pass from the panel lasts, hours",
    access_rules_max_used_passes: "Used passes remembered, at most",
    access_rules_show_ip: "Show visitors their address when blocked",
    access_rules_contact: "Contact line of the blocked page",
    premium_auto_install: "Install premium features automatically",
    premium_check_hours: "Look for newer versions every, hours",
    premium_retry_minutes: "Ask again after a failed check, minutes",
    premium_watch_minutes: "Integrity pass every, minutes",
    premium_binding_renew_days: "Renew the binding this many days before it ends",
    premium_max_package_mb: "Largest premium package, MB",
    public_ipv4: "Public IPv4 address",
    public_ipv6: "Public IPv6 address",
    auto_pause: "Pause when idle",
    idle_hours: "Pause after, hours without visits",
    forgotten_pause_minutes: "Pause a stopped instance after, minutes",
    auto_update: "Get new code automatically",
    auto_upgrade: "Upgrade changed modules",
    delete_after_days: "Default lifetime, days",
    max_production_instances: "Production instances at most",
    production_auto_update: "Production gets new code automatically",
    staging_mask_rules_max: "Masking rules per project, at most",
    staging_mask_personal_data: "Mask personal data in staging and development copies",
    staging_delete_after_days: "Staging default lifetime, days",
    expiry_extend_max_days: "Longest extension, days",
    expiry_extend_max_count: "Extensions allowed",
    expiry_extend_presets: "Extend menu, days",
    deleted_history_days: "Deleted instances remembered, days",
    expiry_card_days: "Expiring soon card, window in days",
    expiry_card_rows: "Expiring soon card, rows",
    expiry_warning_days: "Warn before expiry, days",
    expiry_grace_days: "Days stopped before deletion",
    project_production_branches: "Production branches per project",
    project_builds_kept: "Builds kept per branch",
    project_auto_development: "New branches get a development instance",
    project_max_auto_development: "Development instances created this way, per project",
    project_new_branch_version: "Odoo version for new branches",
    project_version_from_branch_name: "Use a version in the branch's name",
    project_new_branch_commit_tries: "Tries while a new branch is not on GitHub yet",
    project_new_branch_commit_wait_seconds: "First wait between those tries (seconds)",
    project_development_demo_data: "Development instances start with demo data",
    project_staging_on_push: "A push to a staging branch",
    project_odoo_auto_update: "New projects: keep Odoo up to date automatically",
    project_branch_deleted: "A branch deleted on GitHub",
    project_upgrade_test_on_push: "A push to the upgrade branch runs the upgrade test again",
    project_development_on_new_commit: "A new commit on a development branch",
    project_module_install: "Modules of a new development database",
    project_modules: "Modules to install (for a list)",
    project_submodule_modules: "Modules of submodules in a new database",
    project_submodule_paths: "Submodule folders (for chosen submodules)",
    project_test_suite: "Tests of development builds",
    project_test_tags: "Test tags (for custom tests)",
    project_staging_tests: "Staging builds run the tests too",
    project_test_timeout_minutes: "Longest test run, minutes",
    build_fix_pull_requests: "Open fixes as pull requests",
    build_fix_suggestions: "Offer the fix of a failed build",
    checks_enabled: "Run code checks after every build",
    checks_default: "Checks on by default",
    checks_locked: "Checks projects cannot switch off",
    checks_stages: "Stages that run the checks",
    checks_for_maintainers: "Maintainers may change a project's checks",
    checks_image: "Checks image",
    checks_tool_versions: "Tool versions",
    checks_black_targets: "Black target version per Odoo series",
    checks_pylint_enable: "Pylint messages enabled",
    checks_custom: "The server's own checks",
    checks_cpus: "CPUs of one check",
    checks_memory_mb: "Memory of one check, MB",
    checks_pids: "Processes of one check",
    checks_tmp_mb: "Scratch space of one check, MB",
    check_timeout_minutes: "Longest check, minutes",
    checks_tests_timeout_minutes: "Longest Odoo tests check, minutes",
    checks_output_kb: "Output kept per check, KB",
    checks_parallel: "Builds checked at the same time",
    checks_replace_older: "A newer build replaces the checks of older ones",
    checks_fetch_network: "Let the repository's own checks download their hooks",
    project_commit_statuses: "Report builds on GitHub as commit statuses",
    project_email_pusher: "E-mail the pusher when a deployment fails",
    project_promotion_backup_hours: "Freshest production backup before promotion, hours",
    project_promotion_blocks: "Red checklist items stop a promotion",
    project_pr_previews: "Pull request previews",
    project_pr_preview_limit: "Pull request previews per project",
    project_pr_previews_forks: "Previews for pull requests from forks",
    project_pr_previews_forks_access: "Previews of forks use the panel's access",
    project_fork_repositories: "More repositories of forks",
    project_guard_checks: "Repository guard: CI checks on by default",
    project_guard_strictness: "Repository guard: strictness of the checks",
    project_guard_production_approvals: "Repository guard: approvals for production",
    project_guard_staging_approvals: "Repository guard: approvals for staging",
    project_guard_linear_history: "Repository guard: linear history on production",
    project_guard_signed_commits: "Repository guard: signed commits on production",
    project_guard_protect_github_dir: "Repository guard: changes to .github/ need review on production",
    project_guard_pushers: "Repository guard: who may merge to production",
    project_guard_blocks_promotion: "Repository guard: failing checks stop a promotion",
    upgrade_methods: "Upgrade methods allowed",
    project_branding_by_clients: "Company heads change the project icon and banner",
    upgrade_service_url: "Odoo's upgrade service",
    openupgrade_repository: "OpenUpgrade repository",
    openupgrade_refs: "OpenUpgrade commits",
    openupgrade_lib: "openupgradelib package",
    upgrade_rollback_minutes: "Cancelling offered for, minutes",
    upgrade_rehearsals_kept: "Rehearsals kept per instance",
    upgrade_rehearsal_run_tests: "Rehearsals run the modules' tests",
    upgrade_rehearsal_keep_days: "Rehearsal instances deleted after, days",
    upgrade_max_hours: "Longest upgrade, hours",
    staging_daily_backups: "Daily backups of staging instances",
    odoo_admin_password: "Odoo admin password",
    odoo_versions: "Versions offered",
    odoo_min_version: "Oldest version offered",
    prepull_images: "Download Odoo ahead of time",
    odoo_image_check_hours: "Check for a newer Odoo every, hours",
    odoo_auto_update: "Automatic Odoo updates",
    odoo_auto_update_production: "Production follows the server too",
    odoo_image: "Where Odoo is downloaded from",
    postgres_image: "Where PostgreSQL is downloaded from",
    container_pids_limit: "Processes of Odoo or its database, at most",
    container_log_max_size: "Log file size before rotation",
    container_log_max_files: "Rotated log files kept",
    drift_action: "When changed outside the panel",
    drift_restore_parallel: "Restores at the same time",
    drift_restore_retry_minutes: "Try a restore again after (minutes)",
    enterprise_path: "Folder",
    enterprise_git_url: "Git repository",
    enterprise_git_branch: "Branch of a version",
    enterprise_marker: "Module that proves the add-ons are there",
    daily_backups: "Daily backups",
    daily_backup_time: "Daily backup time",
    backup_schedule_production: "Production backed up",
    backup_schedule_staging: "Staging backed up",
    backup_schedule_development: "Development backed up",
    backup_time_production: "Production daily backup time",
    backup_time_staging: "Staging daily backup time",
    backup_time_development: "Development daily backup time",
    backup_keep_hourly: "Hourly backups kept",
    backup_delete_protect_hours: "Protect new backups from deletion, hours",
    backups_keep_before_update: "Before-update backups kept",
    backup_storage: "Destinations",
    backup_storage_local_path: "Mounted folder",
    backup_storage_encrypt: "Encrypt copies",
    backup_storage_bandwidth_kbps: "Speed limit, KB/s",
    backup_storage_kinds: "Backups copied",
    backup_storage_keep_days: "Copies kept for, days",
    timezone: "Time zone",
    rollback_hours: "Rollback offered for, hours",
    import_max_gb: "Largest database import, GB",
    log_download_max_lines: "Lines in a log download, at most",
    log_view_lines: "Recent lines in the live log view",
    log_view_refresh_seconds: "Live log refresh choices, seconds",
    project_delete_with_instances: "Delete a project with its instances",
    project_delete_with_instances_role: "Who may delete a project with its instances",
    deploy_windows_enabled: "Deploy windows",
    deploy_window_timezone: "Time zone of deploy windows",
    deploy_force_requires_reason: "A reason to apply while the window is closed",
    deploy_force_roles: "Who may apply while the window is closed",
    deploy_window_check_seconds: "Look for waiting updates every (seconds)",
    deploy_windows_apply_to: "Updates that waited in the deploy queue",
    push_settle_seconds: "Wait for more pushes (seconds)",
    push_settle_max_seconds: "Wait for more pushes at most (seconds)",
    push_settle_stages: "Stages whose pushes wait",
    push_supersede_running: "Stages where a newer push replaces a running update",
    push_commits_shown: "Commits listed for one update",
    confirm_by_typing: "Type the name to confirm",
    confirm_by_typing_actions: "Actions that ask for the name",
    confirm_production_restart: "Ask before restarting production",
    restore_to_new_instance: "Offer Restore to a new instance",
    recreate_keep_data: "Offer to keep a deleted instance's data as it is",
    restore_to_new_stages: "Other branches it may go to, by stage",
    restore_to_new_name: "Name of a restored instance",
    restore_to_new_date_format: "Date in that name",
    backup_retention: "Delete old backups by the keep policy",
    backup_keep_daily: "Daily backups kept",
    backup_keep_weekly: "Weekly backups kept",
    backup_keep_monthly: "Monthly backups kept",
    backup_keep_week_start: "A week starts on",
    backup_keep_days_production: "Safety backups of production kept, days",
    backup_keep_days_other: "Safety backups of the others kept, days",
    backup_keep_manual_days: "Manual and final backups kept, days",
    backup_keep_before_upgrade_days: "Backups before an Odoo upgrade kept, days",
    safe_updates: "Back up before updates, put back failed ones",
    update_stop_before_backup: "Stop Odoo before the backup of an update",
    update_keep_undone_state: "Keep what was written after an update that is undone",
    update_keep_undone_days: "Days the backup of an undone update is kept",
    update_backup_retry_times: "Tries again after a failed backup of an update",
    update_backup_retry_minutes: "Minutes before the first new try of an update",
    seamless_updates_production: "Code-only updates, production",
    seamless_updates_staging: "Code-only updates, staging",
    seamless_updates_development: "Code-only updates, development",
    seamless_health_timeout_seconds: "Time for the new code to start, in seconds",
    seamless_drain_seconds: "Time for running requests to finish, in seconds",
    seamless_schema_check: "Check the database columns before switching",
    seamless_upgrade_detection: "How changes are judged",
    code_check_max_file_kb: "Largest Python file read, KB",
    seamless_backup_code_only: "Back up before seamless updates",
    seamless_keep_previous_hours: "Keep the previous code for a rollback, in hours",
    project_update_mode: "New projects: apply code updates",
    seamless_upgrade_mode_production: "Upgrades, production",
    seamless_upgrade_mode_staging: "Upgrades, staging",
    seamless_upgrade_mode_development: "Upgrades, development",
    seamless_hold_seconds: "Hold visitors for up to, in seconds",
    seamless_long_upgrade_minutes: "Long upgrade after, in minutes",
    seamless_long_upgrade_action_production: "Long upgrades, production",
    seamless_long_upgrade_action_staging: "Long upgrades, staging",
    seamless_long_upgrade_action_development: "Long upgrades, development",
    seamless_fast_snapshot: "Fast snapshot before an upgrade",
    project_upgrade_mode: "New projects: apply upgrades",
    project_long_upgrade_action: "New projects: long upgrades",
    seamless_max_parallel: "Seamless updates at the same time",
    seamless_memory_headroom_percent: "Memory kept free, in percent",
    seamless_when_full_production: "When the server is full, production",
    seamless_when_full_staging: "When the server is full, staging",
    seamless_when_full_development: "When the server is full, development",
    seamless_queue_max_wait_minutes: "Wait for room at most, in minutes",
    project_when_full: "New projects: when the server is full",
    poll_minutes: "Check GitHub every, minutes",
    poll_with_pushes_minutes: "Check repositories with instant updates every, minutes",
    push_message_max_kb: "Largest push message, KB",
    push_messages_per_minute: "Push messages a minute, per repository",
    push_look_again_seconds: "After too many pushes, look again after (seconds)",
    push_look_again_ceiling: "Pushes over the limit: examine at most (times the limit)",
    repository_setup_check_seconds: "Connecting a repository: look at GitHub every (seconds)",
    repository_setup_check_minutes: "Connecting a repository: stop looking after (minutes)",
    repository_list_wait_seconds: "Choosing a repository: wait for GitHub at most (seconds)",
    repositories_without_project: "Who sees repositories that are in no project",
    branch_merge_review: "Merge review",
    branch_merge_pr_by_panel: "The panel opens pull requests",
    branch_merge_by_panel: "The panel merges",
    branch_merge_production_allowed: "The panel may merge into production",
    branch_fork_suffix: "Suggested name of a fork ends with",
    branch_production_switch: 'Offer "Use this branch for production"',
    branch_production_switch_maintenance: "Maintenance page during a production switch",
    project_address_rename: "Offer to change the production address",
    old_address_redirect_days: "Old address redirects for, days",
    address_check_timeout_seconds: "Each address check may take, seconds",
    github_webhook_secret: "GitHub webhook secret",
    metrics_interval_seconds: "Measure every, seconds",
    container_list_seconds: "Look for unknown containers every, seconds",
    metrics_history_days: "Keep instance figures, days",
    metrics_raw_hours: "Keep every measurement, hours",
    metrics_five_minute_hours: "Keep 5-minute points, hours",
    metrics_write_seconds: "Write to disk every, seconds",
    plugin_failure_limit: "Switch a plugin off after failures in a row",
    background_restart_seconds: "First pause before restarting background work, seconds",
    background_restart_max_seconds: "Longest pause before restarting background work, seconds",
    background_queue_max: "Alerts and notifications waiting, at most",
    job_command_max_hours: "Longest command of a job, hours",
    cloudflared_image: "Where the Cloudflare connector is downloaded from",
    admin_contact_name: "Contact name",
    admin_contact_email: "Contact e-mail",
    admin_contact_phone: "Contact phone",
    brand_color: "Accent colour",
    default_language: "Default language",
    tours_enabled: "Guided tours",
    ui_customisation: "Customise the interface",
    ui_customisation_roles: "Who may customise the interface",
    ui_customisation_max_kb: "Largest layout, KB",
    ui_customisation_versions: "Earlier versions kept",
    ui_customisation_name_max: "Longest new name, characters",
    ui_customisation_import_confirm: "Confirm it's you before an import",
    panel_text_selection: "Selecting and copying page text",
    panel_context_menu: "Right-click menu",
    visual_effects: "Visual effects",
    visual_effects_default: "On for people who have not chosen",
    visual_effects_strength: "Usual strength, percent",
    visual_effects_max_particles: "Most particles in one window",
    visual_effects_frame_ms: "Time for one frame, milliseconds",
    visual_effects_min_fps: "Fewest frames a second",
    visual_effects_max_density: "Most particles an effect may ask for",
    visual_effects_max_images: "Most pictures in an effect",
    visual_effects_max_image_kb: "Largest picture, KB",
    visual_effects_max_image_px: "Largest picture side, px",
    visual_effects_play: "Playing with the snow",
    visual_effects_max_snow: "Deepest snow, px",
    visual_effects_max_balls: "Most snowballs in one window",
    visual_effects_max_grains: "Most grains of loose snow",
    colour_plugins: "Colour plugins",
    colour_plugins_default: "On for people who have not chosen",
    colour_plugins_dark: "Strength in dark mode (percent)",
    colour_plugins_light: "Strength in light mode (percent)",
    panel_effects: "Interface effects",
    account_pictures: "Profile pictures",
    account_picture_max_kb: "Profile picture size (KB)",
    account_picture_min_px: "Profile picture smallest side (px)",
    account_picture_max_px: "Profile picture largest side (px)",
    overview_recent_activity: "Recent activity on the Overview",
    show_resource_figures: "Resource figures for administrators",
    project_pins: "Pinning projects",
    project_pins_max: "Pins per person",
    project_tags_max: "Tags per project",
    project_card_people: "People on a project card",
    project_health_dot: "Health dot on projects",
    health_cache_minutes: "Read scheduled actions again after, minutes",
    health_history_days: "Score history kept, days",
    health_record_minutes: "Record the score every, minutes",
    health_amber: "Amber from",
    health_green: "Green from",
    health_supported_odoo_versions: "Supported Odoo versions",
    health_certificate_days: "Certificate days with full points",
    health_growth_percent: "Weekly growth with full points, %",
    health_response_ms: "Response time with full points, ms",
    health_error_percent: "Error rate with no points, %",
    health_restore_test_days: "Restore test with full points, days",
    health_backup_hours: "Backup age with full points, hours",
    health_weight_scheduled_actions: "Weight: Failed scheduled actions",
    health_weight_updates: "Weight: Pending updates",
    health_weight_odoo_version: "Weight: Odoo version support",
    health_weight_certificate: "Weight: Certificate expiry",
    health_weight_growth: "Weight: Disk and database growth",
    health_weight_response_time: "Weight: Response time",
    health_weight_errors: "Weight: Error rate",
    health_weight_code_checks: "Weight: Code checks",
    health_weight_restore_test: "Weight: Last restore test",
    health_weight_backups: "Weight: Last backup",
    health_score: "Show the project health score",
    project_quick_actions: "Quick actions on project cards",
    marketplace: "Use the marketplace",
    marketplace_recommended_above: "Recommended: show with more plugins than",
    mailer: "Mailer",
    second_factors: "Second factors offered",
    update_triggers: "Update triggers",
    enterprise_source: "Enterprise source",
    auth: "Authenticator",
    rate_limiter: "Rate limiter",
    alerts: "Send alerts",
    alert_super_admins: "E-mail every super admin",
    super_admin_mail_updates: "A new version of the panel",
    super_admin_mail_plugins: "Plugins and premium features",
    super_admin_mail_account_requests: "Someone asks for an account",
    super_admin_mail_sub_addresses: "Two accounts share an inbox (security)",
    super_admin_mail_access_rules: "Access rules changed (security)",
    super_admin_mail_maintenance: "Planned maintenance",
    super_admin_mail_projects: "What project admins get",
    super_admin_mail_demo_requests: "Someone asks for a demo",
    alert_emails: "Also e-mail these addresses",
    alert_job_failed: "A job failed",
    alert_update_failed: "An update failed and was rolled back",
    alert_backup_failed: "A backup failed",
    alert_drift: "Changed outside the panel",
    alert_instance_down: "An instance is down",
    alert_instance_down_minutes: "Down for, minutes",
    alert_wait_for_modules: "Wait while Odoo installs modules",
    stall_watch: "Tell busy from stuck",
    stall_minutes: "Stuck after, minutes",
    stall_cpu_percent: "Working above, % of a core",
    stall_long_minutes: "Working for very long after, minutes",
    stall_page_seconds: "Page for visitors after, seconds",
    stall_ask_where: "Find the place in the code",
    stall_end_program_minutes: "End a stuck program by itself after, minutes",
    install_modules_max_minutes: "Longest installation of modules, minutes",
    install_modules_quiet_minutes: "End a quiet installation after, minutes",
    alert_public_link: "No public link",
    alert_public_link_minutes: "Without a link for, minutes",
    alert_memory: "Memory high (from the capacity warning)",
    alert_memory_minutes: "Memory high for, minutes",
    alert_disk: "Disk almost full",
    alert_disk_free_percent: "Alert below, % free",
    alert_recovery: "Say when a problem is over",
    alert_certificate: "A certificate could not be issued or renewed",
    alert_certificate_days: "Expires soon from, days before",
    offsite_backups: "Copy backups off-site",
    offsite_endpoint: "Storage address (S3 API)",
    offsite_region: "Region",
    offsite_bucket: "Bucket",
    offsite_prefix: "Folder in the bucket",
    offsite_addressing: "Bucket addressing",
    offsite_access_key_id: "Access key ID",
    offsite_secret_access_key: "Secret access key",
    offsite_provider: "Storage",
    offsite_sftp_host: "Server",
    offsite_sftp_port: "SSH port",
    offsite_sftp_user: "User name",
    offsite_sftp_password: "Password",
    offsite_sftp_private_key: "Private key",
    offsite_sftp_host_key: "Host key of the server",
    offsite_sftp_path: "Folder",
    offsite_webdav_url: "Folder address",
    offsite_webdav_user: "User name",
    offsite_webdav_password: "Password",
    offsite_gdrive_folder_id: "Folder ID",
    offsite_gdrive_service_account: "Service account key (JSON)",
    offsite_gdrive_client_id: "OAuth client ID",
    offsite_gdrive_client_secret: "OAuth client secret",
    offsite_gdrive_refresh_token: "OAuth refresh token",
    offsite_other_stages: "Also staging and development instances",
    offsite_kinds: "Kinds of backup copied",
    offsite_verify_days: "Check the newest copy every, days",
    offsite_timeout_seconds: "Request timeout, seconds",
    offsite_keep_daily_production: "Production: days kept",
    offsite_keep_monthly_production: "Production: months kept",
    offsite_keep_daily_other: "Staging and development: days kept",
    offsite_keep_monthly_other: "Staging and development: months kept",
    alert_offsite_failed: "An off-site copy or its check failed",
    alert_offsite_missing: "Production without a recent off-site copy",
    alert_offsite_missing_hours: "Without a copy for, hours",
    exposure: "How people reach this server",
    panel_domain: "Panel's name",
    public_host: "Server's public name or address",
    panel_managed_name: "Panel name from Sudoo.sh",
    tunnel_domain: "Your domain",
    tunnel_token: "Tunnel token",
    custom_domains: "Custom domains",
    domain_dns_target: "Server's public name (DNS target)",
    domains_per_instance: "Domains per instance",
    acme_directory: "Certificate authority",
    acme_email: "Contact e-mail for the authority",
    certificate_renew_days: "Renew before expiry, days",
    certificate_retry_max_hours: "Longest wait between attempts, hours",
    domain_dns_timeout_seconds: "DNS lookup timeout, seconds",
    domain_http_probe: "Check over http first",
    managed_subdomains: "Managed subdomains",
    managed_subdomain_company: "Company label",
    managed_subdomains_check_minutes: "Check every (minutes)",
    domain_http_port: "http port",
    domain_https_port: "https port",
    alert_quiet_minutes: "Same alert at most every, minutes",
    alert_digest: "One e-mail a day instead",
    alert_digest_time: "Daily e-mail at (HH:MM)",
    alert_webhook_timeout_seconds: "Webhook timeout, seconds",
    notifications_keep_days: "Keep notifications, days",
    notifications_keep_items: "Push and build notifications kept",
    preferences_max_kb: "Preferences per person, KB",
    search_history_enabled: "Search history",
    search_history_default: "Search history on by default",
    ...webhookTitles("Address", "Format", "Signing secret (json)"),
  } as Record<string, string>,
  choices: {
    cutover_checklist: {
      off: "Off",
      offer: "Offer it, nothing waits",
      require: "Require it before production changes",
    },
    build_failed_modules_status: { warning: "A warning", failed: "A failed build" },
    instance_owner_change: {
      off: "Nobody",
      owner_and_admins: "Its owner and the project's administrators",
      admins: "The project's administrators",
    },
    subscription_end_action: { uninstall: "Uninstall the sold modules", pause: "Pause the instance", both: "Both" },
    default_language: { en: "English", ar: "العربية" },
    require_second_factor: { none: "Nobody", admins: "Super admins and administrators", everyone: "Everyone" },
    invitation_password_fallback: {
      no_mail: "Only while e-mail is not set up",
      always: "Always allowed",
      never: "Never: invitations only",
    },
    smtp_security: { starttls: "STARTTLS (port 587)", ssl: "SSL (port 465)", none: "None" },
    engine_move_no_answer: {
      keep: "Leave it there, with a warning",
      undo: "Put it back where it was",
    },
    kubernetes_mail_egress: {
      off: "Off: no e-mail leaves",
      production: "Production instances only",
      all: "All instances",
    },
    maintenance_weekend_day: {
      mon: "Monday",
      tue: "Tuesday",
      wed: "Wednesday",
      thu: "Thursday",
      fri: "Friday",
      sat: "Saturday",
      sun: "Sunday",
    },
    update_release_source: { off: "Off", github: "GitHub (public releases)" },
    update_auto_rule: { off: "Off: a super admin starts each update", window: "Plan it for the next default window" },
    mailer: { smtp: "SMTP", none: "No e-mail" },
    custom_domains: {
      off: "Off",
      acme: "On: this server gets certificates (ports 80 and 443)",
      external: "On: https handled by my own proxy",
    },
    exposure: {
      direct: "Direct: this server answers on ports 80 and 443 (recommended)",
      proxy: "Proxy: behind my own reverse proxy or load balancer",
      tunnel: "Tunnel: for a server that cannot open ports",
      "cloudflare-quick": "Tunnel (earlier name)",
      "host-ports": "Server ports (earlier option, .env only)",
    },
    drift_action: { restore: "Report it and restore the panel's configuration", warn: "Only report it" },
    backup_keep_week_start: {
      monday: "Monday",
      tuesday: "Tuesday",
      wednesday: "Wednesday",
      thursday: "Thursday",
      friday: "Friday",
      saturday: "Saturday",
      sunday: "Sunday",
    },
    backup_schedule_production: {
      daily: "Daily",
      "12h": "Every 12 hours",
      "8h": "Every 8 hours",
      "6h": "Every 6 hours",
      "4h": "Every 4 hours",
      "3h": "Every 3 hours",
      "2h": "Every 2 hours",
      "1h": "Every hour",
    },
    backup_schedule_staging: {
      daily: "Daily",
      "12h": "Every 12 hours",
      "8h": "Every 8 hours",
      "6h": "Every 6 hours",
      "4h": "Every 4 hours",
      "3h": "Every 3 hours",
      "2h": "Every 2 hours",
      "1h": "Every hour",
    },
    backup_schedule_development: {
      daily: "Daily",
      "12h": "Every 12 hours",
      "8h": "Every 8 hours",
      "6h": "Every 6 hours",
      "4h": "Every 4 hours",
      "3h": "Every 3 hours",
      "2h": "Every 2 hours",
      "1h": "Every hour",
    },
    sign_in_email_when: { new_device: "Only from a device the account has not used", every: "At every sign-in" },
    sub_address_policy: {
      allow: "Allow, as any address",
      flag: "Allow and mark the account",
      refuse: "Refuse",
    },
    open_production_confirmation: {
      any_second_factor: "Confirm it's you, any method",
      passkey_only: "Confirm it's you with a passkey",
      off: "Not asked",
    },
    access_rules_geo_missing: {
      open: "Let country rules pass (fail open)",
      closed: "Let nobody in by country (fail closed)",
    },
    project_staging_on_push: { rebuild: "Rebuild it from production", keep_data: "Keep its data, take the new code" },
    project_new_branch_version: {
      modules: "The version the branch's modules are written for",
      project: "The project's version",
    },
    project_odoo_auto_update: { server: "Use the server's setting", on: "On", off: "Off" },
    seamless_updates_production: { seamless: "Seamless: no restart page", restart: "Restart" },
    seamless_updates_staging: { seamless: "Seamless: no restart page", restart: "Restart" },
    seamless_updates_development: { seamless: "Seamless: no restart page", restart: "Restart" },
    seamless_schema_check: { on: "On", off: "Off" },
    seamless_upgrade_detection: {
      safe: "Safe: only changes to models and fields need an upgrade",
      strict: "Strict: every Python change needs an upgrade",
    },
    seamless_backup_code_only: { on: "On", off: "Off" },
    project_update_mode: { server: "Use the server's setting", seamless: "Seamless", restart: "Restart" },
    seamless_upgrade_mode_production: { rehearse_then_hold: "Rehearse, then hold visitors", restart: "Restart" },
    seamless_upgrade_mode_staging: { rehearse_then_hold: "Rehearse, then hold visitors", restart: "Restart" },
    seamless_upgrade_mode_development: { rehearse_then_hold: "Rehearse, then hold visitors", restart: "Restart" },
    seamless_long_upgrade_action_production: { ask: "Ask: Ready to apply", proceed: "Proceed" },
    seamless_long_upgrade_action_staging: { ask: "Ask: Ready to apply", proceed: "Proceed" },
    seamless_long_upgrade_action_development: { ask: "Ask: Ready to apply", proceed: "Proceed" },
    seamless_fast_snapshot: { on: "On", off: "Off: the usual backup" },
    project_upgrade_mode: {
      server: "Use the server's setting",
      rehearse_then_hold: "Rehearse, then hold visitors",
      restart: "Restart",
    },
    project_long_upgrade_action: { server: "Use the server's setting", ask: "Ask", proceed: "Proceed" },
    seamless_when_full_production: {
      wait: "Wait for room",
      wait_then_restart: "Wait, then restart",
      restart: "Restart at once",
    },
    seamless_when_full_staging: {
      wait: "Wait for room",
      wait_then_restart: "Wait, then restart",
      restart: "Restart at once",
    },
    seamless_when_full_development: {
      wait: "Wait for room",
      wait_then_restart: "Wait, then restart",
      restart: "Restart at once",
    },
    project_when_full: {
      server: "Use the server's setting",
      wait: "Wait for room",
      wait_then_restart: "Wait, then restart",
      restart: "Restart at once",
    },
    deploy_windows_apply_to: {
      all: "Wait for the deploy window: every stage",
      production: "Wait for the deploy window: production only",
    },
    odoo_auto_update: {
      off: "Off: update by hand",
      automatic: "Automatic: every instance",
      per_project: "Each project chooses",
    },
    project_branch_deleted: {
      keep: "Keep the instance",
      archive: "Back up and switch it off",
      delete: "Back up and delete it",
    },
    project_development_on_new_commit: {
      update: "Update: the new code in the same database",
      new_build: "New build: a new database from scratch",
      nothing: "Do nothing: only note the commit",
    },
    project_module_install: {
      repository: "Every module of the repository",
      all: "Every Odoo module and the repository's (no tests)",
      list: "Only the modules listed",
      none: "Base installation only",
    },
    project_submodule_modules: {
      off: "Not installed (the repository's own modules only)",
      all: "The modules of every submodule",
      chosen: "The modules of the submodules listed",
    },
    project_guard_strictness: { relaxed: "Relaxed", standard: "Standard", strict: "Strict" },
    project_guard_pushers: { roles: "Admins and Maintainers (GitHub roles)", anyone: "Anyone with write access" },
    project_test_suite: {
      off: "No tests",
      selection: "The tests of the installed modules",
      custom: "Custom test tags",
    },
    offsite_addressing: {
      path: "Path: address/bucket/file (R2, B2, MinIO, S3)",
      virtual: "Virtual host: bucket.address/file",
    },
    offsite_provider: {
      s3: "S3-compatible storage",
      sftp: "SFTP server",
      webdav: "WebDAV folder",
      gdrive: "Google Drive",
    },
    enterprise_source: { folder: "Folder", git: "Git repository", none: "None (Community only)" },
    ask_ai_who: {
      developers: "Developers and above",
      maintainers: "Maintainers and above",
      admins: "Project admins",
    },
    shell_roles: {
      admins: "Super admins and administrators",
      maintainers: "And maintainers",
      developers: "And maintainers and developers",
    },
    shell_psql_roles: {
      admins: "Super admins and administrators",
      maintainers: "And maintainers",
      developers: "And maintainers and developers",
    },
    shell_psql_production_roles: {
      admins: "Super admins and administrators",
      maintainers: "And maintainers",
      developers: "And maintainers and developers",
    },
    project_delete_with_instances_role: {
      admins: "Administrators and super admins",
      super_admins: "Super admins only",
    },
    repositories_without_project: {
      creators: "Everyone who may create instances",
      project_managers: "Only people who may manage projects",
    },
    deploy_force_roles: {
      admins: "Administrators and project Admins",
      maintainers: "And maintainers",
    },
    ui_customisation_roles: {
      super_admins: "Super admins only",
      admins: "Super admins and administrators",
    },
    github_sign_in_role: {
      member: "Member",
      viewer: "Viewer",
      developer: "Developer",
      maintainer: "Maintainer",
      admin: "Administrator",
    },
    project_access_model: { project_roles: "Project roles, per stage", legacy: "Earlier model (panel role ∩ grant)" },
    github_read_role: { viewer: "Viewer", tester: "Tester" },
    profiler_roles: {
      admins: "Super admins and administrators",
      maintainers: "And maintainers",
      developers: "And maintainers and developers",
    },
    shell_production: { off: "Nobody", super_admins: "Super admins only", allowed: "Like other instances" },
    shell_recording: { off: "Off", production: "Production instances and root shells", all: "Every shell" },
    ...webhookChoices("JSON, signed (your own system)"),
  } as Record<string, Record<string, string>>,
  /** the server's explanations, in English (the English page shows the server's own) */
  descriptions: {
    restore_test_every_days:
      "Production's latest backup is restored into a temporary instance, checked (the database opens, the administrator can sign in, the modules match) and deleted again; 0: never. Each project can change it.",
    restore_test_offsite: "A restore test also tests the latest off-site copy, when off-site copies are set up.",
    restore_test_results_kept: "How many restore test results each instance keeps (the newest ones).",
    restore_preflight:
      "Before a restore, check the free disk and memory, and refuse the restore with the reason when there is not enough. Off: the restore starts without the check.",
    restore_space_margin_percent: "Extra free disk a restore needs, as a percentage of the backup's data.",
    restore_min_free_memory_mb: "Free memory the server needs before a restore starts; 0: memory is not checked.",
    cutover_checklist:
      "Offer: shown and saved in the activity log, nothing waits for it. Require: the upgrade or move of production waits for a complete, recent checklist.",
    cutover_checklist_steps:
      "The steps, comma-separated, in order: downtime, freeze, final_backup, notify, verify, backout.",
    cutover_checklist_valid_hours: "How long a saved checklist counts for the upgrade or move.",
    frappe_enabled:
      "New instance then asks first what the instance runs. ERPNext instances run on this server only and need more memory than other instances. Off: nothing new can be made with it, and the ERPNext instances that exist go on. Its other settings are in .env.",
    odoo_enabled:
      "Off: New instance offers ERPNext only, no new Odoo project or demo is made, and nothing new is sold. The Odoo instances and projects that exist go on as before, with their updates, new branches, backups, restores and upgrades. Odoo or ERPNext stays on: turn the other one on first.",
    engine_move_no_answer:
      "For moves between Docker and Kubernetes (beta), when Odoo does not answer within four minutes: leave the instance there, with a warning (keep), or put it back where it was, from the backup taken before the move (undo). What visitors wrote after the move is then not in the instance: the panel keeps it in a second backup first, and does not undo the move without one.",
    build_failed_modules_status:
      "The code was deployed but some modules failed to upgrade. Either way the build shows the module result next to the code.",
    failure_log_lines:
      "The last lines of the failed step kept with a failed job and its build (secrets hidden), shown under Why it failed to people who may read the branch's logs, also after a restart. 0: none kept.",
    install_python_requirements:
      "Builds and code updates install the Python libraries of the code's requirements.txt files (the repository's root, each module folder and submodules) for that instance, before Odoo starts. Each project and branch can change it.",
    install_python_requirements_timeout_seconds:
      "Longest the installation of an instance's Python requirements may take.",
    install_python_requirements_max_mb: "More than this fails the build; the running instance is not changed.",
    requirements_pinned_only: "A line without an exact version (such as hijridate==2.5.0) fails the build.",
    requirements_require_hashes:
      "Every requirement must carry its --hash=sha256:..., and pip checks each download against it.",
    requirements_allow:
      "When set, only these packages may be installed, comma-separated (their pip names); empty: any package.",
    requirements_deny: "Packages that may never be installed, comma-separated (their pip names).",
    requirements_protect_system:
      "pip may add libraries but not replace one the Odoo image has already, so Odoo keeps the libraries it was tested with.",
    kubernetes_requirements_internet:
      "Let Kubernetes instances download the Python libraries their code asks for (requirements.txt) from public addresses. Only the pod that installs them may, never the instance itself, and never private addresses or the cluster's. Off: such a build fails and says so, unless the libraries come from the address ranges below.",
    kubernetes_requirements_ports: "The ports that pod may connect to, separated by commas.",
    kubernetes_requirements_addresses:
      "More address ranges that pod may connect to, separated by commas, such as 10.20.0.0/24 for a package index of your own.",
    build_preflight:
      "Before a build takes a place, check the repository can be read, the branch exists and every submodule's address is allowed; stop at once with the reason.",
    build_preflight_pinned:
      "Also check that each submodule's pinned commit can be fetched (one more request per submodule).",
    build_preflight_timeout_seconds: "How long each check before a build may take.",
    create_access_check:
      "The create forms check, before Create, that the repository, the branch and every submodule's repository can be read; a problem is shown with its fix and Create waits.",
    create_access_check_cache_seconds:
      "How long the result is reused for the same repository and branch while the form is filled in; Check again always asks anew (0: never reused).",
    create_repository_check:
      "Before an instance is created from a repository, connected to one or given a submodule, ask once whether the repository and the branch are there, and say so at once when not. When the repository does not answer, a branch the panel knows is accepted. Off: the work starts and fails later.",
    create_repository_check_seconds:
      "How long that question may take at most, waiting for other work included (1 to 60).",
    errors_technical_details:
      "Messages are in plain words without tool names. On: administrators also see the original technical reason, folded under the message.",
    git_max_parallel: "Most git processes the panel runs at once to read repositories; the others wait their turn.",
    instance_owner_change: "The owner of a staging or development instance gets its expiry warnings.",
    project_handoff_export:
      "Project administrators can download a signed archive with everything another team needs to take a project over (never passwords or keys).",
    project_transfer:
      "The owner, or someone who manages the project's access, can hand a project to another account that already manages it.",
    full_export: "Administrators can download every project's handoff pack in one archive.",
    plan_end_notice_days:
      "Days before a trial or plan ends that the Plan page shows what stops and offers the full export; 0: once it has ended.",
    mail_inbound_test:
      "Staging and development instances get a test inbound address; the panel's form delivers test e-mails into one instance only. Never production.",
    mail_inbound_domain: "Empty: only the panel's form delivers test e-mails.",
    mail_status_production:
      "Production instances show sent, failed and waiting e-mails and the last error, read from Odoo's mail queue (never the messages).",
    mail_status_days: "How many days of outgoing mail the status counts.",
    mail_daily_limit: "Your mail provider's daily limit, shown next to what was sent today; 0: none shown.",
    support_contact:
      "A name, an e-mail address or a link shown on every instance's Who is responsible card. Empty: the help panel's support address.",
    support_bundle_email: "Empty: no Send to support button.",
    support_bundle_log_lines: "The most recent log lines a support bundle may include.",
    server_monthly_cost: "Shared between the projects by the instances they run; 0: no cost view.",
    cost_currency: "A three-letter code, for example USD.",
    cost_per_environment: "For the comparison in the cost view; 0: no comparison.",
    licence_required_version:
      "Oldest version of the Sudoo.sh Licence Agreement that counts. While no super admin has accepted it (or a later one), the next super admin to sign in must accept it before anything else. Instances keep running. It cannot be newer than the version this release bundles.",
    link_deadline_days:
      "Days after the panel's first run to link it to a Sudoo.sh account (Settings, Marketplace). Until then super admins and administrators see a banner; after that, while it is not linked, no new instances, no stage changes into production and no updates or deploys. Instances keep serving and backups keep running. The first run is recorded once and never changes.",
    odoo_root: "Folder that holds instances, backups and panel data.",
    odoo_image:
      "Where Odoo is downloaded from: the package name in the public registry (odoo: Odoo's official one), followed by the Odoo version as its tag.",
    odoo_versions:
      'Versions offered: "auto" (every version Odoo publishes in its official package, from odoo_min_version) or a comma-separated list such as 17.0,18.0,saas-18.2.',
    odoo_min_version: 'Oldest version offered when odoo_versions is "auto".',
    prepull_images:
      "Download Odoo for every offered version, and PostgreSQL, in the background, so the first instance of a version does not wait for the download (each Odoo version takes 1-3 GB of disk).",
    odoo_image_check_hours:
      "How often, in hours, the panel checks where Odoo is downloaded from, in the background, for a newer Odoo of every version in use (and of the default version for new instances). New instances use the newest Odoo on this server at once; existing instances keep theirs until Update Odoo.",
    odoo_auto_update:
      "Automatic Odoo updates, when a newer Odoo of an instance's version is on this server: off (each instance is updated by hand with Update Odoo), automatic (every instance is updated in the next default maintenance window), or per_project (each project chooses; a project that follows the server updates its development and staging instances, and its production instances only with ODOO_AUTO_UPDATE_PRODUCTION). Updates run only inside the default maintenance window, one instance at a time, never while a job or a project move runs, with a backup first and the previous Odoo put back when Odoo does not answer afterwards.",
    odoo_auto_update_production:
      "With ODOO_AUTO_UPDATE=per_project: projects that follow the server also have their production instances updated automatically in the maintenance window. Off: production waits until someone clicks Update Odoo (or the project turns automatic updates on).",
    postgres_image:
      "The PostgreSQL package each instance's database runs, as the public registry names it, with its version (postgres:16).",
    odoo_admin_password: 'Password of the Odoo user "admin" in new instances.',
    container_pids_limit:
      "Processes and threads each part of an instance (Odoo, its database) may run at the same time.",
    container_log_max_size: "Size of an instance's log file (Odoo or its database) before it is rotated (10m).",
    container_log_max_files: "Rotated log files kept for Odoo and for the database of each instance.",
    drift_action:
      'What happens when an instance\'s Odoo, database server or files were changed outside the panel: "warn" (report it) or "restore" (report it, then recreate Odoo and its database from the panel\'s own configuration). Connectors are only ever reported.',
    drift_restore_parallel:
      "How many instances a restore recreates at once; the others wait their turn, also while the server's memory is short.",
    drift_restore_retry_minutes:
      "An instance is put back once for the same differences. When they are still there, it is tried again after this many minutes.",
    enterprise_source: 'Where Enterprise add-ons come from: "folder", "git" or "none".',
    enterprise_path:
      "folder source: where the add-ons of a version are; {version} (19.0) and {major} (19) are replaced.",
    enterprise_git_url: "git source: repository holding one branch per Odoo version.",
    enterprise_git_branch: "git source: branch name of a version, e.g. {version}.",
    enterprise_marker: "Module whose presence proves the add-ons are there.",
    exposure:
      'How people reach the panel and the instances: "direct" (this server answers on ports 80 and 443 itself), "proxy" (your own reverse proxy or load balancer in front) or "tunnel" (an outgoing tunnel, for servers that cannot open ports).',
    panel_domain:
      "direct and proxy: the name people open the panel with (its DNS points at this server, or at your proxy). Empty with direct: the server's public name or address.",
    cloudflared_image: "tunnel: where the connector is downloaded from.",
    connector_prefix: "tunnel: prefix of each connector's name on the server.",
    connector_status_port_start: "tunnel: first status port of a connector.",
    panel_connector_status_port: "tunnel: status port of the panel connector.",
    public_host:
      "The server's public name or address, for addresses without a name of their own. Empty with direct: the server's public address.",
    panel_managed_name:
      "direct: when the panel has no name of its own (Panel's name, or a public name of the server), use panel.<company>.<base> from the linked Sudoo.sh account, with its own certificate. Needs managed subdomains. Off: the panel goes back to the server's address.",
    tunnel_domain:
      "The domain whose DNS is on Cloudflare, for example sudoo.cloud. The panel becomes panel.<domain> and an instance <branch>-<project>.<domain>.",
    tunnel_token:
      "The token of your named Cloudflare Tunnel (Cloudflare: Networking, Tunnels, your tunnel, Tunnel token). A secret: stored encrypted and never shown again.",
    public_scheme:
      "proxy and host-ports: scheme of the public addresses; empty: https with proxy, http with host-ports.",
    proxy_listen: "proxy: the address the panel and the gateways listen on.",
    proxy_client_ip_header: "proxy: the header in which your proxy sends the visitor's address.",
    update_triggers:
      'What starts code updates, comma-separated: "polling", "github-app" (the GitHub App\'s webhook), "github-webhook" (one webhook per repository).',
    github_webhook_secret: "github-webhook: the secret entered on GitHub (20 or more random characters).",
    storage: 'Where the panel keeps its own data: "sqlite".',
    auth: 'How user names and passwords are checked: "local" (the panel\'s accounts).',
    second_factors: 'Second factors offered at sign-in, comma-separated: "email", "totp" or both.',
    require_second_factor:
      'Who must use a second factor: "none", "admins" (super admins and administrators) or "everyone". An account in that group without one can only set one up after signing in.',
    mailer: 'How the panel sends e-mail: "smtp" or "none".',
    mail_from: "Sender of the panel's e-mails, e.g. Sudoo.sh <no-reply@example.com>.",
    smtp_host: "smtp: the mail server; empty: no e-mail (and no e-mail codes).",
    smtp_port: "smtp: port (587 for STARTTLS, 465 for SSL).",
    smtp_security: "smtp: encryption.",
    smtp_username: "smtp: user name, usually the full e-mail address.",
    smtp_password: "smtp: password or app password.",
    mail_templates_dir: "Folder with a layout.html that replaces the built-in frame of every e-mail.",
    recovery_codes_count: "Recovery codes made for an account that uses an authenticator app.",
    passkeys:
      "Let people add passkeys (a fingerprint, face or PIN on their device or password manager) to sign in and as a second factor. Off: no new passkey can be added; passkeys already added keep working.",
    passkeys_max_per_account: "Passkeys one account may have at most (1 to 10).",
    invitation_hours: "Hours an invitation link works before it expires (it works once).",
    invitation_password_fallback:
      'When administrators may set a new account\'s password instead of inviting the person by e-mail: "no_mail" (only while e-mail is not set up), "always" or "never".',
    invitations_per_hour: "Invitations one administrator may send (new or again) per hour.",
    access_request_domains:
      "E-mail domains, comma-separated (such as example.com), whose people may ask for an account at /request-access: they confirm their address, then an administrator approves or rejects. Empty: off.",
    sub_address_policy:
      "What happens when an account gets an address such as name+tag@example.com, which reaches the inbox of name@example.com: allow it, allow it and mark the account (audit-logged, super admins e-mailed), or refuse it (and any address that shares an inbox with an existing account). Existing accounts are not changed.",
    sub_address_domains: "E-mail domains, comma-separated, the rule applies to. Empty: every domain.",
    sub_address_separators:
      'The characters a tag starts with: "+" by default. Add "-" for providers that use it (then jane-doe@ counts as jane@).',
    sign_in_email:
      "E-mail people each time their account signs in (when e-mail is set up). A security notice, best left on: off, nobody is told of a sign-in they did not make.",
    sign_in_email_opt_out: "People may turn the sign-in e-mail off for their own account.",
    sign_in_email_when:
      'When the sign-in e-mail goes: "new_device" (only from a browser the account has not signed in from before; the first device of an account is recorded without an e-mail) or "every" (at each sign-in).',
    sign_in_known_devices: "Devices remembered per account for the sign-in e-mail (1 to 200); the oldest go first.",
    device_cookie_days: "Days the browser keeps its device cookie (1 to 3650), renewed at each sign-in.",
    sign_in_methods:
      'How accounts sign in unless an administrator chose otherwise for one, comma-separated: "password", "email_code" (a code sent by e-mail, no password) and "github" (Continue with GitHub).',
    client_sign_in_methods:
      "The same for client accounts (people invited to follow their projects): by default a code sent by e-mail.",
    email_code_sign_in:
      "Offer Send me a code on the sign-in page (when e-mail is set up), for the accounts that may use it.",
    email_code_sends_per_hour: "Sign-in codes by e-mail one address (IP) may ask for per hour.",
    email_code_sends_per_hour_per_account:
      "Sign-in codes by e-mail one account is sent per hour, from all addresses together. Over it no code is sent and the sign-in page answers the same.",
    github_sign_in:
      "Offer Continue with GitHub on the sign-in page. Needs the panel's GitHub App (GitHub page) with the panel's /login/github address as a callback URL.",
    github_sign_in_orgs:
      "GitHub organisations, comma-separated, whose members may sign in with GitHub without an invitation; their account is created at the first sign-in. Empty: only people with an account or invitation.",
    project_delete_with_instances:
      "A project that still has instances can be deleted together with all of them: one job deletes the instances one by one, each with its usual deletion backup, then the project, and stops at the first that fails, keeping the project. The person types the project's name, confirms production, and confirms it's them (without a second factor, also a code sent by e-mail). Off: a project must be empty before it is deleted.",
    project_delete_with_instances_role:
      "Who may delete a project with its instances while it is switched on. Maintainers never may.",
    deploy_windows_enabled:
      "Projects, stages and branches can say when pushes are applied. A push outside a window waits and the newest code is applied when the window opens. Nothing waits until a project sets a window. Off: every push is applied at once.",
    deploy_window_timezone:
      "The time zone of windows that do not name their own, such as Africa/Cairo. Empty: the server's time zone.",
    deploy_force_requires_reason:
      "Apply now while a window is closed, and a scheduled update outside the windows, ask for a reason. It is kept in the activity log and sent to the project's admins.",
    deploy_force_roles:
      "Who has the right deploys.force: administrators, super admins and each project's Admins, or maintainers too. A project's roles can give it to other levels.",
    push_settle_seconds:
      "A push waits this long before its update starts; each further push restarts the wait, and they become one update. 0: it starts at once. An update a person asks for never waits.",
    push_settle_max_seconds: "The longest wait in total, so a constant stream of pushes is still built.",
    push_settle_stages: "development, staging, production. Pushes on the other stages start at once.",
    push_supersede_running:
      "Only while the update has changed nothing yet; later, it finishes and one more follows. Empty: never.",
    push_commits_shown: "The most commits a build lists when it covers several pushes. 1 to 500.",
    deploy_window_check_seconds:
      "How often the panel looks for windows that opened and scheduled times that came. 15 to 600.",
    deploy_windows_apply_to:
      "Whether updates that waited in the deploy queue (for room on the server, or for a busy instance) wait for their branch's deploy window again before they start: every stage, or production only.",
    github_sign_in_role:
      "The panel role of an account created for a member of GITHUB_SIGN_IN_ORGS. Member: no rights by itself; each project's role comes from GitHub or from its Access tab.",
    github_sign_in_skips_second_factor:
      "Accept GitHub's own two-factor authentication in place of the panel's second factor, for people whose GitHub account has it on.",
    github_access_from_repositories:
      "For accounts linked to GitHub (except administrators), a project's role follows their permission on its repository: admin gives Admin, maintain Maintainer, write Developer, triage or read Tester, none nothing. Only with GITHUB_SIGN_IN.",
    github_access_check_minutes: "How often repository permissions and GitHub team members are read again.",
    github_read_role:
      "Viewer can see a project; Tester can also open Odoo on staging and development with Connect. Projects made earlier keep Tester until a project Admin changes it on the Access tab.",
    project_access_model:
      'The access model of new projects: "project_roles" (Viewer, Tester, Developer, Maintainer, Admin, per stage) or "legacy" (the panel role limited by the project\'s grant, the same in every stage).',
    access_emails: "E-mail people when they get access to a project, when their role changes, and when it ends.",
    role_change_emails:
      "E-mail people when their panel role is raised or lowered: the old and new role, who changed it, what they can now do or can no longer do, and that they must sign in again.",
    access_requests: "People may ask a project's admins for temporary access (a higher role in one stage).",
    access_request_max_hours: "The longest temporary access that can be asked for, in hours.",
    access_review: "E-mail each project's admins, every ACCESS_REVIEW_DAYS, who has access to it.",
    access_review_days: "Days between two access reviews of a project.",
    brand_color: "Accent colour of e-mails, as #RRGGBB.",
    default_language:
      'Language for accounts that have not chosen one, e-mails to an address without an account and chat channels: "en" or "ar".',
    tours_enabled: "Show the guided tours in the web app; off: no tour starts by itself or from Help, for everyone.",
    visual_effects:
      "Allow visual effects (snow, leaves) on this panel. Nothing shows until a super admin installs an effect on the Plugins page and turns it on, and each person can turn it off for themselves. Off: no effect shows for anyone.",
    visual_effects_default:
      "Show the effect that is turned on to people who have not chosen in My account. Off: only those who turn effects on for themselves see it.",
    visual_effects_strength:
      "How strong an effect is until its own strength is set on the Plugins page. 100: as its author made it.",
    marketplace_recommended_above:
      "With only a few plugins in the marketplace, Recommended would repeat the list right below it on the Plugins page. It shows when there are more than this. 0: always.",
    visual_effects_max_particles:
      "Most particles an effect draws at once in one browser window, however large. Small windows get fewer.",
    visual_effects_frame_ms:
      "When a browser needs longer than this to draw a frame, the effect draws fewer particles, then stops moving.",
    visual_effects_min_fps:
      "When a page keeps getting fewer than this while the effect moves, the effect draws less, step by step. A step that does not help is taken back. 0: off.",
    visual_effects_max_density: "Particles per million pixels. An effect that asks for more is refused.",
    visual_effects_max_images: "0: only effects without pictures.",
    visual_effects_max_image_kb: "Only still PNG pictures are accepted.",
    visual_effects_max_image_px: "Widest and tallest a picture of an effect may be.",
    visual_effects_play:
      "Where the effect allows it, people can brush its snow, roll and throw snowballs and build a snowman. Links, buttons and text always come first, and each person can switch it off in My account. Off: the snow only lies there.",
    visual_effects_max_snow: "Whatever the effect asks for. Snow never reaches words or controls above the card.",
    visual_effects_max_balls: "A new one takes the place of the oldest. 0: no snowballs.",
    visual_effects_max_grains: "In the air at once, from brushing and bursting snowballs. A slow browser gets fewer.",
    colour_plugins:
      "Allow colour plugins (another colouring of the panel). Nothing changes until a super admin installs one on the Plugins page and turns it on, and each person can turn it off for themselves. Off: everyone sees the panel's own colours.",
    colour_plugins_default:
      "Show the colours that are turned on to people who have not chosen in My account. Off: only those who turn them on for themselves see them.",
    colour_plugins_dark:
      "Until a colour plugin has its own strength on the Plugins page. 100: as its author made it. 0: the panel's own colours in dark mode.",
    colour_plugins_light:
      "Until a colour plugin has its own strength on the Plugins page. 100: as its author made it. 0: the panel's own colours in light mode.",
    panel_effects:
      "On: small extra effects (cards tilting, figures rolling, labels changing state, menus growing out of their button, a burst on a star). Off: the plain motion only. Reduced motion on a device always turns them off.",
    ui_customisation:
      "Let those allowed hide, rename and reorder the menu, list columns, page sections and tabs for everyone or chosen roles (the Customise page). It only changes what is shown: every permission stays as it is. Off: no layout rule applies and nobody can change it; the rules are kept.",
    ui_customisation_roles:
      "Super admins always may. Administrators too when chosen. Changing it asks you to confirm it's you.",
    ui_customisation_max_kb: "Largest size of the interface layout and of a layout file imported.",
    ui_customisation_versions: "How many earlier versions of the layout are kept for going back; the oldest go first.",
    ui_customisation_name_max: "Longest new name of a menu item, group or tab.",
    ui_customisation_import_confirm:
      "Importing a layout from a file asks to confirm it's you first. Changing it asks you to confirm it's you too.",
    panel_text_selection:
      "On: people can select and copy any text of the web app. Off: page text cannot be selected, except code, addresses, tokens, form fields, logs and tables of identifiers.",
    panel_context_menu:
      "On: a right click on a project, a branch, an instance, a backup or another row with actions opens those actions. The browser's own menu stays on text fields, code, logs, links and selected text, and with Shift held. Off: always the browser's menu.",
    account_pictures:
      "On: people can set a profile picture from the account menu, shown beside their name. Off: none is shown or accepted; those set are kept.",
    account_picture_max_kb: "Largest profile picture file, in KB.",
    account_picture_min_px: "Smallest side of a profile picture, in pixels (SVG is not measured).",
    account_picture_max_px: "Largest side of a profile picture, in pixels (SVG is not measured).",
    overview_recent_activity:
      "On: the Overview lists the last audit events, for those who may read the audit log. Off: it shows none, and the panel does not send them for it. The Audit log page is not affected.",
    project_pins:
      "On: each person pins projects with a star, and pinned projects come first in their lists. Off: no stars; the pins are kept for later.",
    project_pins_max: "Projects one person may pin at most.",
    project_tags_max:
      "Tags an administrator may give one project, to group the list and filter it. 0: no tags (those given are kept).",
    project_card_people:
      "People with access shown on a project card, with +N for the others. Administrators are not counted. 0: none, and the panel does not send them.",
    project_health_dot:
      "A green, amber or red dot on each project, from its production instance's state and checks, with the reasons in its tooltip.",
    health_cache_minutes: "The failed scheduled actions of a production database are read at most this often.",
    health_history_days: "Days of history the chart of each project's score shows.",
    health_record_minutes: "Each project's score is recorded this often for its history.",
    health_amber: "Scores from this value up and below green are amber; lower ones are red.",
    health_green: "Scores from this value up are green.",
    health_supported_odoo_versions:
      "The newest versions keep full points, the oldest supported one 60, older versions none.",
    health_certificate_days: "Fewer days left lose points, down to none when it expires.",
    health_growth_percent: "Faster growth loses points; over the storage quota leaves none.",
    health_response_ms: "Slower answers lose points, down to none at four times as long.",
    health_error_percent: "0 % keeps full points; this rate or more leaves none.",
    health_restore_test_days:
      "A staging rebuild from production proves production's data restores; older ones lose points.",
    health_backup_hours: "Older backups lose points, down to none at four times as old.",
    health_weight_scheduled_actions:
      "How much scheduled actions that failed in Odoo counts in the score; 0 leaves it out.",
    health_weight_updates: "How much a newer Odoo waiting or a failed update counts in the score; 0 leaves it out.",
    health_weight_odoo_version:
      "How much whether the instance's Odoo version is still supported counts in the score; 0 leaves it out.",
    health_weight_certificate:
      "How much the days left on the certificates of the instance's own domains counts in the score; 0 leaves it out.",
    health_weight_growth:
      "How much disk use against the storage quota and the growth of the database and files counts in the score; 0 leaves it out.",
    health_weight_response_time:
      "How much the average response time over the last hour counts in the score; 0 leaves it out.",
    health_weight_errors:
      "How much the share of requests answered with an error over the last hour counts in the score; 0 leaves it out.",
    health_weight_code_checks:
      "How much the result of the production branch's latest build and its tests counts in the score; 0 leaves it out.",
    health_weight_restore_test:
      "How much the last successful restore of production's data (a staging rebuild from production) counts in the score; 0 leaves it out.",
    health_weight_backups: "How much the age of the last backup counts in the score; 0 leaves it out.",
    health_score:
      "A score from 0 to 100 and a colour per project and per production branch, with the three things to fix first.",
    project_quick_actions:
      "Open Odoo, deploy, logs and settings on each project card, each only for those whose role allows it. Off: the card only opens the project.",
    show_resource_figures:
      "Show administrators the resource figures (processor, memory, requests, disk, response time and the server charts) on project, branch and instance cards, the Overview and an instance page. Only administrators see them; off: nobody does, administrators included, and the API and live stream leave them out too.",
    rate_limiter: 'Where request counts are kept: "memory".',
    rate_limit_reads_per_minute: "Requests that read, per minute, per signed-in user or address; 0: no limit.",
    rate_limit_changes_per_minute: "Requests that change something, per minute, per user or address; 0: no limit.",
    max_concurrent_requests:
      "Requests the panel works on at once; the next ones wait their turn. 0: no limit. The panel is one process: more at once only makes each slower.",
    request_queue_seconds:
      'Seconds a request waits for its turn before it is answered 503 "busy, try again" with Retry-After, nothing done.',
    ask_ai_enabled:
      "Turning this on sends the failure, excerpts of its log and excerpts of the branch's code to the provider the plugin uses, each time a person asks. Likely secrets are hidden first, but this cannot be guaranteed.",
    ask_ai_who:
      "The lowest level in the project. It must also be allowed to read the branch's logs; viewers never ask.",
    ask_ai_questions_per_month: "For each plugin. 0: none.",
    ask_ai_tokens_per_month:
      "Input and output together, for each plugin. A question stops when it is used up. 0: none.",
    ask_ai_tokens_per_question: "Input and output together (1000 to 10000000).",
    ask_ai_seconds: "From 10 to 1800.",
    ask_ai_requests: "From 1 to 200.",
    ask_ai_file_calls: "Listing, reading or searching the branch's files (0 to 1000).",
    ask_ai_per_person_hour: "From 1 to 1000.",
    ask_ai_running: "On the whole panel (1 to 20).",
    ask_ai_log_lines: "The most lines of the failed step, secrets hidden (1 to 2000).",
    ask_ai_keep_days: "Questions and their answers are removed after this (1 to 3650).",
    plugin_http_timeout_seconds: "One request of a plugin to an approved address (1 to 600).",
    plugin_http_request_kb: "From 1 to 16384.",
    plugin_http_answer_kb: "From 1 to 16384.",
    mcp_enabled:
      "Answers at /mcp once an MCP plugin is installed and on. Off: the address does not exist. Changes to production that need a confirmation are always refused there.",
    mcp_plugin:
      "For when several MCP plugins are installed. While the chosen one does not run, no other takes its place and /mcp does not exist.",
    mcp_requests_per_minute: "More than this is refused until the minute passes (1 to 10000).",
    mcp_stream_seconds: "The panel closes a streamed answer after this time (1 to 600).",
    mcp_max_streams: "In each of the panel's processes (1 to 64).",
    plugin_log_lines: "The most log lines a plugin gets with one request, secrets hidden (1 to 5000).",
    plugin_wait_seconds: "How long a plugin's request may wait for a job to finish (1 to 120).",
    support_access:
      "Super admins and administrators may grant Sudoo.sh support temporary access to the panel; off: none can be granted and every grant ends.",
    support_access_max_hours:
      "The longest support access can be granted for: 1 hour, 1 day and 3 days are offered up to this (1 to 72).",
    share_topology_with_sudoo:
      "Sends servers, instances and their parts (statuses, replicas, CPU, memory, request and error rates) with pseudonymous ids, for Sudoo.sh staff's live infrastructure view. Needs the marketplace. Off: nothing is sent and what was shared is deleted.",
    topology_include_names: "Also sends the real names of servers, projects and instances. Off: short pseudonyms only.",
    topology_interval_seconds: "How often a snapshot is sent while sharing is on (30 to 300 seconds).",
    portal_domain:
      "A second name of the panel for your clients, such as portal.example.com, pointed at this server: there only clients sign in and they see the client portal. Empty: clients use the panel's address.",
    portal_name: "Your company's name, shown to clients at the top of the portal and on its sign-in page; empty: none.",
    client_open_hours:
      'The durations offered to clients for "Open for a time", in hours, comma-separated; they may also type their own.',
    client_open_max_hours: "The longest a client can open a project or branch for at once, in hours.",
    client_closing:
      "Off: the closing switch is hidden in the client portal and the API refuses to close. A closure that already exists stays until the client opens it; opening always works.",
    project_locks:
      "Off: clients cannot lock a whole project. A lock that already exists stays until the client unlocks it; unlocking always works.",
    branch_locks:
      "Off: clients cannot lock a single branch. A lock that already exists stays until the client unlocks it; unlocking always works.",
    closed_projects_shut:
      "On: people the client does not let through see none of a closed or locked project's instances and open none of its pages; the project stays in the list as a card with Ask for access. Off: a closure only takes away what changes the project.",
    closed_shut_super_admin:
      "Needs the setting above. On: super admins are shut out too and need the client's emergency access or a pass. Turn it on only on purpose: it takes access away from the people who can fix a panel.",
    lock_reason_min: "Needs the closed-project setting. The fewest characters a reason for a lock must have.",
    client_request_hours: "The duration an access request asks for unless the person changes it, in hours.",
    client_request_max_hours: "The longest an access request may ask for, and a client may give, in hours.",
    client_request_expire_hours: "Hours after which a request the client did not answer lapses.",
    client_emergency_access:
      "New clients' projects allow emergency access: a super admin may get into a closed project for a short time by giving a reason, and the client is told at once. Each client can turn it off.",
    client_emergency_minutes: "How long emergency access lasts, in minutes (5 to 1440).",
    client_confirmations:
      "Clients confirm every major change in the portal with a one-time link or a 6-digit code sent to their e-mail; the change waits until then. Needs e-mail to be set up.",
    client_confirm_minutes: "Minutes a confirmation link or code works (5 to 60).",
    maintenance_default_window:
      "HH:MM-HH:MM in the panel's time zone (it may cross midnight). Maintenance nobody chose a time for runs at the start of the first one that fits before its deadline.",
    maintenance_default_days: "The days the default window opens, comma-separated: mon,tue,wed,thu,fri,sat,sun.",
    maintenance_tonight_time: 'When the "Tonight" and "This weekend" choices start (HH:MM).',
    maintenance_weekend_day: 'The day the "This weekend" choice falls on.',
    maintenance_choose_hours:
      "Hours after maintenance arrives during which someone may choose its time; then the default window applies.",
    maintenance_cutoff_hours:
      "The default window also applies this many hours before the deadline, when nobody chose earlier.",
    maintenance_lead_minutes: "The soonest a chosen window may start, in minutes from now.",
    maintenance_reminder_hours:
      "Reminder e-mails before maintenance starts, in hours, comma-separated (at most 6); empty: none.",
    maintenance_remind_clients:
      "Clients of the projects a maintenance works on get its e-mails too: planned, reminders, result.",
    maintenance_client_choice:
      "Clients may choose the time in the client portal (confirmed by e-mail when confirmations are on).",
    maintenance_backup_first:
      "Back up production and staging instances before maintenance updates their Odoo and PostgreSQL.",
    maintenance_update_wait_hours:
      "How long a planned panel update waits for the new version (sudoo-install update) before it counts as failed.",
    update_release_source:
      "Off: nothing leaves the panel. GitHub: the panel reads the public release list of the repository below, read-only, to tell super admins when a new version exists.",
    update_release_repo: "The repository, as owner/name, whose public releases are read.",
    update_auto_rule:
      "Off: a super admin starts each update. Window: plan each minor and patch update for the next default maintenance window.",
    update_auto_major:
      "Off: a major update always waits until a super admin confirms it, whatever the rule says. On: it runs in the default window without confirmation.",
    sales_lease_grace_hours:
      "After the hub lease expired, orders, bookings and subscriptions keep working this long, then become read-only. Running instances always keep running.",
    sales_company_heads_max:
      "Client accounts of a project that lead the customer company: they get the subscription e-mails and the ended page.",
    subscription_retention_days:
      "An ended subscription can be reactivated this long after its end; later it is refused. Nothing new is deleted.",
    mail_arabic_digits: "Write the dates of Arabic e-mails with Arabic-Indic digits; off: Western digits.",
    orders_separate_approvers: "Someone in both a finance and a technical layer approves only one of them.",
    orders_install_on_approval:
      "Install the sold modules (with a backup first) as soon as the last layer approves; off: an administrator starts it.",
    demo_minutes: "How long a booked demo lasts unless the booking says otherwise.",
    demo_slot_minutes: "Demo times are offered every this many minutes: 30 gives 09:00, 09:30...",
    demo_days_ahead: "How far ahead a demo can be booked.",
    demo_reminder_hours:
      "Reminders to the customer and the specialist, in hours, comma-separated (at most 6); empty: none.",
    demo_working_hours:
      "For specialists without their own: like mon-fri 09:00-17:00, in the panel's time zone; several ranges comma-separated.",
    demo_ready_email:
      "On: once a demo instance is ready, the customer who asked (else the person who booked it) gets one e-mail with its address, when it ends and a link to the Demos page.",
    demo_instance_days:
      "A demo instance made from a Product is deleted this many days after it is created; 0 keeps it.",
    demo_sources:
      "Comma-separated: product (a Product's code), branch (a branch of a project's repository) and plain (plain Odoo in a new plain project). Empty: no demo instances.",
    sales_trial_days:
      "When the order does not say (the store sends its own); the trial ends at the end of its last day.",
    subscription_reminder_days:
      "E-mails to the customer's head before the end, in days, comma-separated (3.5 is half a week); empty: none.",
    subscription_daily_reminders: "After the last of those, one more e-mail every day until the end.",
    subscription_end_action: "Always after a backup: uninstall the sold modules, pause the instance, or both.",
    subscription_check_minutes: "How often the panel sends due reminders and carries out ends.",
    suggestions_enabled: "The board where the company's people submit ideas, vote and comment.",
    shell_enabled:
      "People whose role allows it can open a terminal in an instance's Odoo or database from the panel (the Shell tab); off: nobody can, and open shells close.",
    profiler_enabled:
      "People whose role allows it can record what an instance's Odoo workers spend their time on (the Tools tab); off: nobody can.",
    profiler_roles:
      'Who may record a profile: "admins" (super admins and administrators), "maintainers" (and maintainers) or "developers" (and developers). Viewers never can.',
    profiler_production:
      "Profiles of production instances may be recorded (each one is confirmed when it starts); off: only staging and development instances.",
    profiler_max_minutes: "Longest recording, in minutes; people choose from 1 minute up to this.",
    profiler_keep: "Recordings kept per instance; the oldest is deleted when a new one is made.",
    profiler_rate: "Samples per second taken of each Odoo process while recording.",
    profiler_image:
      "Package with py-spy that records profiles, as the public registry names it. Empty: the panel builds one from python:3.12-slim and a pinned, hash-checked py-spy the first time it is needed.",
    audit_export_max_rows:
      "Most entries one export of the audit log (CSV or XLSX) contains; an export covers a year at most.",
    shell_roles:
      'Who may open a shell in an instance\'s Odoo: "admins" (super admins and administrators), "maintainers" (and maintainers) or "developers" (and developers). Viewers never can; psql has its own setting below. A project\'s role matrix can only narrow this.',
    shell_production:
      'Shells in production instances: "off" (nobody), "super_admins" (super admins only) or "allowed" (whoever may open shells in other instances). Each one is confirmed when it is opened.',
    shell_psql_roles:
      "Who may open psql (SQL on the whole database) in staging and development instances. Never more people than Who may open a shell lets in: to give it to developers, choose developers in both. Never viewers.",
    shell_psql_production_roles:
      "Who may open psql in production instances. Never more people than the three settings above let in: while production shells are for super admins only, so is psql.",
    shell_root:
      "Super admins may open Odoo's shell as root (its extra system rights stay removed); off: every shell runs as Odoo's own user.",
    shell_pip_protect_system:
      "In the Odoo Terminal, pip install works without flags and installs for that instance only. On: pip adds libraries but does not replace one the Odoo image has.",
    shell_requires_2fa:
      'Opening a shell needs an account with a second factor and a fresh "Confirm it\'s you" check, as Connect as does; off: the role and the project decide alone.',
    shell_idle_minutes: "A shell nobody types in for this long closes.",
    shell_max_minutes: "Longest a shell stays open; it then closes (a new one can be opened).",
    shell_max_per_user: "Shells one person may have open at the same time.",
    shell_max_per_instance: "Shells open in one instance at the same time.",
    shell_ticket_seconds: "Seconds the one-time ticket that connects a new shell stays valid.",
    shell_recording:
      'Record what shells show (never what is typed): "off", "production" (shells in production instances and root shells) or "all". Recordings are encrypted; only super admins can play them.',
    shell_recording_days: "Days recordings, and the list of past shells, are kept.",
    shell_recording_max_mb:
      "Largest recording of one shell, in MB; the shell closes when its recording reaches this size.",
    shell_recordings_total_mb: "Space all shell recordings may take together, in MB; the oldest go first.",
    mail_catcher_retention_days: "Days the e-mails caught from staging and development instances are kept.",
    mail_catcher_max_messages: "E-mails kept per instance in the mail catcher; the oldest go first.",
    mail_catcher_max_mb: "Space the caught e-mails of one instance may take, in MB; the oldest go first.",
    mail_catcher_max_message_mb: "Largest e-mail the mail catcher accepts, in MB; a larger one is refused.",
    mail_catcher_release:
      "Administrators may release a caught e-mail: send a copy of it, from the panel's own address, to an address they type (audit-logged); off: nobody can.",
    production_mail_switch:
      "A production instance's Settings tab shows its outgoing mail and the switch Allowed / Blocked (for super admins and administrators); nothing changes until someone uses it. Off: neither is shown.",
    production_mail_stale_hours:
      "Before outgoing mail is allowed again, waiting e-mails older than this many hours may be discarded (a choice offered, never automatic).",
    production_mail_block_alert_hours:
      "Hours a production instance's outgoing mail may stay blocked before an alert is sent and its page shows a note; 0: no alert. It is never allowed again automatically.",
    kubernetes_mail_egress:
      "Lets the Odoo of a Kubernetes (beta) instance connect to the outgoing mail server above (its host and port) and nowhere else. Off by default. A change reaches an instance the next time it is started or updated.",
    server_name: "The main server's name on the Servers page and on its instances.",
    server_region: "The main server's region, for example Frankfurt or eu-central.",
    servers_panel_url:
      "Where the agents of other servers reach this panel (https://...). Empty: the panel's own public address. Written into every new join code.",
    servers_join_code_minutes: "How long a join code for a new server works; it works once.",
    servers_heartbeat_seconds: "How often each agent reports its instances, jobs, figures and room.",
    servers_offline_seconds: "A server whose agent has not reported for this long shows as offline.",
    servers_request_seconds: "How long the panel waits for an agent to answer a request.",
    servers_wait_minutes:
      "How long a job on another server waits for the main panel when it needs it (a GitHub token for private code), before it fails.",
    servers_package_retry_times:
      "How often a server's agent tries a failed download of its package again, before it waits for its next connection. A package refused for its signature, hash or version is not tried again.",
    servers_package_retry_seconds:
      "How long the agent waits before the first new try; each pause is twice the one before.",
    servers_package_retry_max_minutes: "The longest the agent waits between two tries.",
    servers_instances_kept:
      "How many instances the panel keeps of what one server reports; the rest of a larger report is not taken.",
    servers_report_kb: "The largest description of one instance or job a server may report; a larger one is not kept.",
    servers_log_entries_per_day:
      "Log entries the panel takes from one server a day; beyond that they are left out until the next day, and the log says so once.",
    move_max_backup_gb: "An instance whose backup is larger is not moved.",
    move_chunk_mb: "Size of each piece of a backup copied between servers.",
    move_at_once: "Moves between servers that may run at the same time.",
    move_health_seconds: "How long a moved instance has to answer on its new server before the move is rolled back.",
    docs_url: "Where the documentation links of the help panel go (https).",
    support_url:
      "Where Contact support goes when the panel is not linked to a Sudoo.sh account: an https:// address or a mailto: address; empty: an e-mail to the contact e-mail above.",
    hub_support_url: "The help desk Contact support opens when the panel is linked to a Sudoo.sh account (https).",
    plan_pricing_url:
      "Where the panel sends people to compare the Sudoo.sh plans: Settings, Plan, and every message about a plan's limit (https).",
    plan_account_url:
      "The account site where the plan of the linked account is managed and, after a downgrade, the production branches to keep are chosen (https).",
    max_instances: "Instances on this server at most; 0: no limit.",
    max_instances_per_user: "Instances one user (or API token) may own; 0: no limit.",
    create_cooldown_minutes: "Minutes a user must wait between two creations; 0: no wait.",
    max_initial_modules:
      "How many modules people may choose to install in a new instance's database (New instance and Create instance). Odoo installs their dependencies as well.",
    capacity_reserve_mb:
      "Memory kept free for the operating system and the server's own services, in MB (added to capacity_reserve_percent of the server's memory).",
    capacity_reserve_percent:
      "Memory kept free for the operating system and the server's own services, in % of the server's.",
    capacity_instance_memory_mb: "Memory one running instance is counted with while none has been measured yet, in MB.",
    capacity_warning_percent: "Server memory use, in %, from which the dashboard warns that instances may slow down.",
    resources_max_odoo_workers:
      "The most a project owner may set per project or per branch, and an administrator for one instance; 0: no maximum. Stage defaults are not bound by it.",
    resources_max_odoo_cron_threads:
      "The most a project owner may set per project or per branch; 0: no maximum. Stage defaults and an instance's own limits are not bound by it.",
    resources_max_odoo_limit_memory_soft_mb:
      "The most a project owner may set per project or per branch; 0: no maximum. Stage defaults and an instance's own limits are not bound by it.",
    resources_max_odoo_limit_memory_hard_mb:
      "The most a project owner may set per project or per branch; 0: no maximum. Stage defaults and an instance's own limits are not bound by it.",
    resources_max_odoo_limit_time_cpu:
      "The most a project owner may set per project or per branch; 0: no maximum. Stage defaults and an instance's own limits are not bound by it.",
    resources_max_odoo_limit_time_real:
      "The most a project owner may set per project or per branch; 0: no maximum. Stage defaults and an instance's own limits are not bound by it.",
    resources_max_odoo_limit_time_real_cron:
      "The most a project owner may set per project or per branch; 0: no maximum. Stage defaults and an instance's own limits are not bound by it.",
    resources_max_odoo_memory_limit:
      "The most a project owner may set per project or per branch; 0: no maximum. Stage defaults and an instance's own limits are not bound by it.",
    resources_max_odoo_cpu_limit:
      "The most a project owner may set per project or per branch; 0: no maximum. Stage defaults and an instance's own limits are not bound by it.",
    resources_max_db_memory_limit:
      "The most a project owner may set per project or per branch; 0: no maximum. Stage defaults and an instance's own limits are not bound by it.",
    resources_max_db_cpu_limit:
      "The most a project owner may set per project or per branch; 0: no maximum. Stage defaults and an instance's own limits are not bound by it.",
    resources_max_db_max_connections:
      "The most a project owner may set per project or per branch; 0: no maximum. Stage defaults and an instance's own limits are not bound by it.",
    resources_computed_limits:
      "With workers set by a project or a branch and no Odoo limit set anywhere, give Odoo memory base + (workers + cron workers) × memory per worker before recycling, and max(1, workers) cores.",
    resources_base_memory_mb: "Odoo's memory beside its workers, in the computed limit.",
    resource_sizes:
      "Named sizes shown as a shortcut in an instance's Resources card: name=cores:memory, separated by commas (for example Small=1:1g, Medium=2:2g). A size only fills the Odoo cores and memory fields.",
    resources_reservation_check:
      "Refuse a change of resources, or a new instance, that raises the memory reserved by all instances above what the server can spare for them. Lowering is always allowed.",
    capacity_overcommit:
      "Staging and development pause when unused, so only this share (0 to 1) of their memory counts as reserved; production counts fully.",
    right_size_advice:
      "An instance's Resources card says when a memory or processor limit is far above its measured peak or nearly reached, and which value would fit. Nothing is changed until a person applies it. Off: nothing is said and no peaks are kept.",
    right_size_period_days:
      "How many days of hourly peaks are kept and looked at (1 to 90); older ones are removed. The advice never needs more days than these.",
    right_size_min_days:
      "Days a staging or development instance is measured with the same limits first. A change of its limits starts them again.",
    right_size_min_days_production: "The same for a production instance, which is advised more carefully.",
    right_size_measured_percent: "An instance that slept or was off for more than the rest of the time gets no advice.",
    right_size_margin_percent: "Added to the measured peak in the value advised for staging and development.",
    right_size_margin_percent_production: "Added to the measured peak in the value advised for production.",
    right_size_nearly_full_percent:
      "The share of its limit at which a peak counts as nearly reached, and a higher limit is advised.",
    right_size_saving_percent: "A lower limit is advised only when it is at least this much below the one set.",
    right_size_min_db_memory_mb: "The least memory ever advised for an instance's database.",
    right_size_min_odoo_cores: "The fewest processor cores ever advised for an instance's Odoo.",
    right_size_min_db_cores: "The fewest processor cores ever advised for an instance's database.",
    storage_measure_minutes: "Minutes between two measurements of an instance's database and files (while it runs).",
    storage_quota_gb_production:
      "Soft quota of a production instance (database + files); 0: none. Alerts only: nothing is refused.",
    storage_quota_gb_staging: "Soft quota of a staging instance; 0: none.",
    storage_quota_gb_development: "Soft quota of a development instance; 0: none.",
    storage_warning_percent: "Share of its quota from which an instance is shown and alerted as almost full.",
    alert_storage:
      "Alert when an instance reaches storage_warning_percent of its storage quota, and when it is over it (production: every day).",
    max_running_instances:
      "Instances running at once at most: creating or starting one more is refused; 0: never refused, only warned. Production instances are never refused by it.",
    max_running_non_production_per_user:
      "Non-production instances one person may have running or starting at once (the ones they created); one more is refused. 0: no limit. An administrator can set another number for a person on their page. Production instances are never counted or refused.",
    slot_store_wait_seconds:
      "Seconds a start waits to check the running limit and record that it holds a slot, or a job waits to record that it ended, before the start is refused (try again) or the record is retried. Raise it only if the database is slow.",
    capacity_queue:
      "When a running-instances limit is reached, a new non-production instance or a start waits in line and starts by itself when there is room, instead of being refused. Production is never queued.",
    gateway_mode:
      'Where the gateways run: "service" (a service of their own, sudoo-gateway: instances keep answering while the panel restarts; the panel serves them itself while that service is not running) or "embedded" (inside the panel process, as before 3.0).',
    gateway_takeover_seconds:
      "service mode: seconds the gateway service may not answer the panel before the panel serves the instances itself (at once when the service stopped normally).",
    gateway_max_upload_mb: "Largest request body a visitor may send to an instance (uploads, imports), in MB.",
    gateway_idle_timeout_seconds:
      "Seconds a visitor may send nothing while sending a request body before the gateway gives up.",
    gateway_websocket_max_message_mb: "Largest single WebSocket message passed to or from an instance, in MB.",
    access_rules_beta:
      "Production access rules (beta): let production instances limit who may open them, by country and by address. Off: the feature is hidden and no rule applies (rules already set are kept).",
    access_rules_geo_missing:
      'When the country database is missing: "open" lets the country part of a rule pass (a warning shows in the panel), "closed" lets nobody in by country (address rules and passes still work).',
    access_rules_geo_download:
      "Download the DB-IP Lite country database once a month while the access rules are switched on. Off: nothing is downloaded; a table already there keeps being used.",
    access_rules_geo_url:
      "Where the monthly country database is downloaded from ({year} and {month} are filled in); an https:// address of a DB-IP country CSV file, gzip-compressed or not.",
    access_rules_geo_max_age_days:
      "The country database is out of date when it was built more than this many days ago. While the access rules are on and it is missing or out of date, administrators see a standing alert.",
    access_rules_pass_hours:
      "How long the pass given when someone opens a production instance from the panel lets their browser through its access rules, in hours.",
    access_rules_max_used_passes:
      "How many used passes the gateway remembers at once, until each expires. When this many are remembered, no new pass is accepted until some expire.",
    access_rules_show_ip: "Show visitors their full address on the blocked page (their country is always shown).",
    access_rules_contact:
      "The line on the blocked page that says whom to contact; empty: built from the contact name, phone and e-mail.",
    gateway_header_timeout_seconds:
      "Seconds a visitor's connection has to send a request's headers (and is kept open while idle).",
    gateway_max_connections: "Visitors' connections open at once to one instance's gateway; more are answered 503.",
    gateway_max_connections_total:
      "Visitors' connections open at once to all gateways together; more are answered 503.",
    custom_domains:
      'Custom domains for instances: "off", "acme" (the gateway answers on ports 80 and 443 and gets a certificate for each domain from an ACME authority such as Let\'s Encrypt) or "external" (something in front, such as your own Cloudflare tunnel or proxy, handles https; the panel only records the domains).',
    acme_directory:
      'The ACME authority: "production" (Let\'s Encrypt), "staging" (Let\'s Encrypt\'s test authority: certificates browsers do not trust, for trying things out) or the https address of another ACME directory.',
    acme_email: "Contact e-mail given to the ACME authority; empty: ADMIN_CONTACT_EMAIL, or none.",
    certificate_renew_days: "Renew a certificate this many days before it expires.",
    certificate_retry_max_hours: "Longest wait between two attempts after a certificate could not be issued.",
    domains_per_instance: "Custom domains one instance may have; 0: none.",
    domain_dns_target:
      "The name (or address) custom domains point to; empty: PUBLIC_HOST. A name is shown as a CNAME record, an address as an A or AAAA record.",
    domain_dns_timeout_seconds: "Seconds a DNS lookup of a custom domain may take.",
    domain_http_probe:
      "Before asking for a certificate, check that the domain reaches this server over http (port 80), as the ACME authority will.",
    managed_subdomains:
      "Give each instance a name under Sudoo.sh's domain when your Sudoo.sh account offers them. Off: no name is asked for and none is served; names held are released with their instance.",
    managed_subdomain_company:
      "The company part of the names, asked for with the account's first name; empty: Sudoo.sh makes it from your company's name. It cannot change afterwards.",
    managed_subdomains_check_minutes:
      "How often the panel compares the instances with their names (new instances and branch changes are handled at once).",
    domain_http_port: "Port the gateway answers custom domains on over http.",
    domain_https_port: "Port the gateway answers custom domains on over https.",
    panel_port: "Port of the panel: the web service (sudoo-web) listens here.",
    api_port: "Port of the backend (127.0.0.1 only); the web service forwards to it.",
    events_port: "Port of the live event stream (127.0.0.1 only).",
    gateway_port_start: "First gateway port (one per instance).",
    odoo_port_start: "First Odoo port (one per instance, 127.0.0.1 only).",
    idle_hours: "Pause an instance after this many hours without visits; 0: never.",
    forgotten_pause_minutes:
      "Pause an instance (never production) whose Odoo was stopped without an error while only its database keeps running, once both have been so for this many minutes; 0: never.",
    premium_auto_install:
      "Premium features your plan includes install and update after each signed lease. Off: only when you press Check now.",
    premium_check_hours: "How often the panel asks Sudoo.sh for newer versions of the premium features it has.",
    premium_retry_minutes:
      "After a check failed or a feature was not ready yet, the panel waits this long before asking again.",
    premium_watch_minutes: "How often the files, signature and binding of each premium feature are checked again.",
    premium_binding_renew_days:
      "A premium feature is tied to this server for a while; the panel asks for a new binding this many days before it ends.",
    premium_max_package_mb: "The panel refuses a premium package larger than this.",
    public_ipv4:
      "Sent to Sudoo.sh so managed subdomains point at this server. Empty: the address it sends from, when public.",
    public_ipv6: "The same for IPv6. Empty: the address it sends from, when public.",
    auto_pause: "New instances pause when idle (each instance can change it).",
    auto_update: "New instances get new code automatically.",
    auto_upgrade: "New instances upgrade changed modules after an update.",
    delete_after_days:
      "Default lifetime of a new instance, in days; 0: keep. The end date counts from creation, and each person can choose another lifetime when creating.",
    max_production_instances: "Instances that may be in the production stage at the same time; 0: no limit.",
    production_auto_update:
      "New production instances get new code automatically (off: updates only when someone asks, or once switched on for the instance).",
    staging_mask_rules_max: "How many rules (model, field, kind) a project may add to the standard ones.",
    staging_mask_personal_data:
      "Names, e-mails, phones, addresses, bank accounts, VAT numbers and notes get consistent fake values in the copy, before anyone can open it. Each project can change it.",
    staging_delete_after_days: "Default lifetime of a new staging instance, in days; 0: keep.",
    expiry_extend_max_days:
      "The most days someone without the right to extend without limits (instances.extend_unlimited) may add in one extension; 0: no limit.",
    expiry_extend_max_count: "How many times someone without that right may extend one instance; 0: no limit.",
    expiry_extend_presets: "The extensions the Extend menu offers, in days, comma-separated (a custom number too).",
    deleted_history_days:
      "How long the Deleted tab remembers a deleted instance (who deleted it, or that its lifetime ended); 0: not kept.",
    expiry_card_days: "The home page lists instances that expire within this many days.",
    expiry_card_rows: "The most instances the home page lists as expiring soon.",
    expiry_warning_days: "E-mail the people who look after an instance this many days before it expires; 0: no e-mail.",
    expiry_grace_days:
      "An expired instance is stopped, not deleted: it is deleted this many days later (0: at once). While it is stopped only someone with instances.extend_unlimited can extend it, which starts it again.",
    project_builds_kept:
      "Builds kept in the history of each branch (the oldest are removed first), with the stage changes and restores since the oldest of them.",
    project_production_branches:
      "Production branches one project may have; 0: no limit (Production instances at most still limits the whole server).",
    project_auto_development:
      "A new branch pushed to a project's repository gets a development instance by itself (each project can change it).",
    project_max_auto_development:
      "Development instances a project creates by itself for new branches, at most at the same time; 0: no limit.",
    project_new_branch_version:
      "The Odoo version of the instance a new branch gets by itself: the version all the branch's modules are written for (read from their __manifest__.py, 20.0.1.0.0 is Odoo 20.0) when the panel offers it, otherwise the project's; or always the project's. Each project can change it.",
    project_version_from_branch_name:
      "When the modules do not settle the version (or cannot be read yet), a version in the branch's name is used when the panel offers it: v20_car_rent, v20.0-x and 20.0-fix are Odoo 20.0. Off: the project's version.",
    project_new_branch_commit_tries:
      "An instance created by itself for a new branch downloads the branch this many times at most while GitHub does not show it yet, then fails saying so. 1: no second try.",
    project_new_branch_commit_wait_seconds:
      "Seconds before the second try; each later wait is twice as long (3 tries: 20 s, then 40 s).",
    project_development_demo_data:
      "Development instances of projects start with Odoo's demo data; staging and production never do.",
    project_staging_on_push:
      "Rebuild: a new neutralised copy of production, then the new code. Keep data: only the new code.",
    project_odoo_auto_update:
      "What new projects choose for automatic Odoo updates when ODOO_AUTO_UPDATE is per_project: server (follow the server: development and staging yes, production as ODOO_AUTO_UPDATE_PRODUCTION says), on, or off. Each project can change it.",
    project_branch_deleted:
      "What happens to the development instance of a branch deleted on GitHub. Staging is archived at most; production is only marked.",
    project_upgrade_test_on_push:
      "A push to a project's upgrade branch (named after the next version, such as 19.0) runs its upgrade test again with OpenUpgrade; with Odoo's service it only brings the new code (each project can change it).",
    project_development_on_new_commit:
      "Update: the new code in the same database, upgrading what changed. New build: a new database built from scratch. Do nothing: the commit is only noted in the branch's history. Each project and branch can change it.",
    project_module_install:
      "Every module of the repository, every module Odoo has with the repository's (localisations, test modules and hardware drivers left out; tests are off), only the modules listed below, or the base installation only. Each project and branch can change it.",
    project_modules:
      "The modules a new development database gets when the choice above is a list, comma-separated (each project and branch can change it).",
    project_submodule_modules:
      "Whether a new database also gets the modules of the repository's submodules: not at all (as before), every submodule's, or those of the submodules listed below. A list of modules or the base installation installs exactly what it says. Each project and branch can change it.",
    project_submodule_paths:
      "The folders of the submodules whose modules are installed when the choice above is the submodules listed, comma-separated, such as car_rent, oca/web (each project and branch can change it).",
    project_test_suite:
      "No tests, the tests of the repository's installed modules, or the custom test tags below. Each project and branch can change it.",
    project_test_tags:
      "Odoo's --test-tags syntax, such as /sale_custom,-slow, for custom tests (each project and branch can change it).",
    project_staging_tests:
      "Staging builds run the project's tests too, on a throw-away copy of the staging database (each project can change it).",
    project_test_timeout_minutes: "Tests of a build that take longer are stopped and the build fails.",
    build_fix_pull_requests:
      "The fix can be proposed as a pull request from a branch of the panel's own; the panel never pushes to the branch itself. Needs the GitHub App's Contents: write and Pull requests: write; otherwise the patch is shown to copy.",
    build_fix_suggestions:
      "When a build failed for a known reason with one certain repair (a missing dependency in a manifest, a wrong version prefix, a data file that does not exist, a bare & in XML, a missing Python requirement), the build shows the change that fixes it.",
    checks_enabled:
      "Formatting, lint, Odoo module checks, front-end, Odoo tests and security basics, each in an isolated container. They only report: they never stop a build, a promotion or a deployment.",
    checks_default:
      "formatting, lint, module, frontend, tests, security, repository. Projects and their stages can switch each one.",
    checks_locked:
      "Names of checks (custom:<name> for the server's custom checks) that projects can switch on but never off. Empty: projects decide.",
    checks_stages: "development, staging, production. A project can switch checks per stage.",
    checks_for_maintainers: "Off: only the project's admins change its checks.",
    checks_image:
      "As its registry names it. Empty: the panel builds sudoo-checks from python:3.12-slim with the tool versions below, the first time it is needed.",
    checks_tool_versions:
      "Exact versions such as black=24.10.0,ruff=0.8.4. A tool left out keeps the panel's tested version; a new set builds a new image.",
    checks_black_targets: "Such as 19.0=py310. A series not listed lets black decide.",
    checks_pylint_enable: "Messages or groups of pylint-odoo, separated by commas (odoolint: all of them).",
    checks_custom:
      'A JSON list: [{"name": "Upgrade notes", "command": "python3 -m tool", "minutes": 5}]. Each command runs in the checks image on the branch\'s code, with the same limits.',
    checks_cpus: "CPUs one check's container may use.",
    checks_memory_mb: "Memory of one check's container, without swap. The test database gets as much.",
    checks_pids: "Processes one check's container may have.",
    checks_tmp_mb: "The in-memory /tmp of one check's container.",
    check_timeout_minutes: "A check that takes longer is stopped. Custom checks never take longer.",
    checks_tests_timeout_minutes: "The Odoo tests check is stopped after this.",
    checks_output_kb: "The rest of a check's output is cut.",
    checks_parallel: "The checks of other builds wait their turn.",
    checks_replace_older:
      "Checks of older builds that wait are dropped and one that runs is stopped. Off: every build is checked, one after another.",
    checks_fetch_network:
      "A separate step with network access, given only the .pre-commit-config.yaml, never the code. Off: no check ever has a network.",
    project_commit_statuses:
      "Each build's result appears on GitHub next to its commit (sudoo/development, sudoo/staging), when the GitHub App may write commit statuses (each project can change it).",
    project_email_pusher:
      "When a deployment triggered by a push fails, the person who pushed gets an e-mail: what failed, the error details and what to do; at most once per branch and commit, never to a GitHub noreply address (each project can change it).",
    project_promotion_backup_hours:
      "Before a branch goes into production, production's newest backup should be younger than this; an older one shows in amber on the pre-promotion checklist. 0: not checked.",
    project_promotion_blocks:
      "A failed build, another Odoo version or a lock stops a branch from moving into production, unless someone who manages the project chooses Promote anyway (audit-logged).",
    project_pr_previews:
      "Each open pull request gets a development instance of its branch, linked from a comment on the pull request and deleted when it is closed (each project can change it).",
    project_pr_preview_limit:
      "Previews one project may have at the same time; 0: no limit (the server's limits still apply). Each project can change it.",
    project_pr_previews_forks:
      "A fork's code is written by people outside the repository and runs on this server: keep this off unless you trust them (each project can change it).",
    project_pr_previews_forks_access:
      "Previews of forks read their code and submodules with the panel's own access to GitHub. When off, they read what is public only, so a private fork gets no preview.",
    project_fork_repositories:
      "Repositories (Owner/Repo, separated by commas) whose projects are read as the project of a fork's preview is: only what is public, while the setting above is off. The panel recognises the projects it makes for previews by itself; name here an older one that it could not.",
    project_guard_checks:
      "What a project that has not chosen yet starts with; nothing reaches GitHub until a project Admin saves (each project can change it).",
    project_guard_strictness:
      "Relaxed: errors that break things. Standard: and the usual Odoo conventions. Strict: every rule (each project can change it).",
    project_guard_production_approvals:
      "Approvals a pull request into production needs in the branch rules on GitHub, 0 to 10 (each project can change it).",
    project_guard_staging_approvals:
      "Approvals a pull request into staging needs in the branch rules on GitHub, 0 to 10 (each project can change it).",
    project_guard_linear_history: "Production's branch rules refuse merge commits (each project can change it).",
    project_guard_signed_commits: "Production's branch rules accept only signed commits (each project can change it).",
    project_guard_protect_github_dir:
      "Production's branch rules ask for a review by the owners of .github/, so the workflow that makes the required check cannot change unreviewed. Turn it off for a team of one (each project can change it).",
    project_guard_pushers:
      "GitHub's Admin and Maintain roles, or anyone with write access; a project can also name teams or people.",
    project_guard_blocks_promotion:
      "Off: failing checks are shown as worth reading in the pre-promotion checklist (each project can change it).",
    project_branding_by_clients:
      "On: the company heads of a project (client accounts) can change its icon and banner too. Off (the default): administrators and the project's admins only. Every change is in the audit log.",
    upgrade_methods:
      "Comma-separated: enterprise (Odoo S.A.'s upgrade service, with the customer's own Enterprise subscription code) and openupgrade (OCA OpenUpgrade, Community). Empty: no upgrades.",
    upgrade_service_url:
      "Where Odoo's upgrade script is downloaded from when an upgrade runs. Only in .env: the subscription code is sent there.",
    openupgrade_repository:
      "GitHub repository of OpenUpgrade (AGPL-3.0); its sources are downloaded unmodified by the temporary process that runs an upgrade.",
    openupgrade_refs:
      "The commit used to reach each version, as version=commit pairs, comma-separated (full 40-character commits).",
    openupgrade_lib: "The pip requirement installed for the temporary upgrade run, such as openupgradelib==3.13.7.",
    upgrade_rollback_minutes:
      "After production was upgraded: how long Cancel the upgrade is offered and Odoo is watched (put back by itself when it stops answering); 0: neither.",
    upgrade_rehearsals_kept: "Older rehearsals and their reports are forgotten beyond this number.",
    upgrade_rehearsal_run_tests:
      "The tests of the repository's installed modules run on the upgraded copy; the result is in the report.",
    upgrade_rehearsal_keep_days:
      "The temporary instance of an upgrade rehearsal is deleted after this many days; its report is kept.",
    upgrade_max_hours: "Longest time one upgrade may take before it is stopped.",
    staging_daily_backups: "Staging instances get the daily backup too (when daily_backups is on).",
    poll_minutes: "polling: check GitHub for new commits this often.",
    poll_with_pushes_minutes:
      "A repository whose push messages are proven to arrive (Instant updates, or the GitHub App) is checked only this often, as a safety net. When a check finds a commit no message announced, it goes back to the usual interval until a message arrives again. 0: as often as every other repository.",
    push_message_max_kb:
      "Instant updates: the largest push message accepted, in kilobytes (a push of many commits makes a large one).",
    push_look_again_seconds:
      "A push over the limit makes the panel look at its repository once, this long after, so the last push of a burst is not missed. 10 to 3600.",
    push_look_again_ceiling:
      "How many times the limit is examined a minute to find such a push, and never more than 5000 messages. 1 to 20; 1: none, so the push waits for the regular check.",
    repository_setup_check_seconds:
      "While the dialog waits for a step on GitHub it looks this often by itself, at least 3 seconds apart and never while the page is hidden. 0: only when Check now is pressed.",
    repository_setup_check_minutes: "Check now starts it again.",
    repository_list_wait_seconds:
      "Repositories with a deploy key are in the list at once; those GitHub tells about later are added when it answers.",
    repositories_without_project:
      "For everyone else such a repository does not exist until it is in a project they may open.",
    push_messages_per_minute:
      "Instant updates: messages a minute accepted from one sender for one repository. 0: no limit.",
    branch_merge_review:
      "Dropping a branch onto another (or Merge into in its menu) shows what merging it brings, with the git commands and a pre-filled pull request page on GitHub. It only reads.",
    branch_merge_pr_by_panel:
      "The panel opens the pull request on GitHub itself, only where its GitHub App has Pull requests: write. GitHub's reviews and branch protection then decide.",
    branch_merge_by_panel:
      "The panel merges the reviewed commit on GitHub itself, only where its GitHub App has Contents: write. Branch protection can still refuse it.",
    branch_merge_production_allowed:
      "Off: production changes only through a pull request or the panel's production flow, never through the panel's Merge.",
    branch_fork_suffix:
      "Added to the branch's name to suggest the fork's name (then -2, -3 when taken). It can always be changed.",
    branch_production_switch:
      "Production keeps its database, files and address and takes another branch's code: backup first, update, rollback on failure.",
    branch_production_switch_maintenance:
      "Production is stopped and shows the maintenance page until the new code runs. Off: it serves the old code until the restart.",
    project_address_rename:
      "Only where the exposure lets the panel choose names (a named Cloudflare Tunnel). DNS, routing and the certificate are checked before saving.",
    old_address_redirect_days: "The old address redirects to the new one this long. 0: it stops answering at once.",
    address_check_timeout_seconds: "The longest wait for DNS, routing and the certificate of a new address.",
    session_idle_minutes: "Panel sign-out after this long without activity.",
    session_max_hours: "Longest panel session.",
    super_admin_requires_authenticator:
      "A super admin must have the authenticator app, not only a passkey or the e-mail code: without it, signing in leads straight to setting it up, and it cannot be removed. Off: super admins follow the rule above like everyone else.",
    totp_clock_window_steps:
      "Codes from this many 30-second steps before and after the current one are also accepted, for a phone whose clock is a little off (0 to 2). 0 is the strictest. Each code still works only once.",
    confirm_window_minutes:
      "After one Confirm it's you, sensitive changes do not ask again for this long (5 to 60). People never see a timer: they are simply asked again.",
    open_odoo_default_user:
      "The login of the Odoo user Open Odoo signs in as, with a link that works once, for one minute. Projects and branches can name another one. When the user is missing, the person chooses one.",
    open_odoo_confirm_non_production:
      "Off: in development and staging, the right to connect is enough. On: Open Odoo asks for Confirm it's you there too.",
    open_production_confirmation:
      "What Open Odoo asks before it signs in to production. Projects and branches can choose their own value; this one is their default.",
    open_production_confirmation_locked:
      "On: projects and branches can only choose the same or a stricter confirmation, never a weaker one.",
    submodules_of_other_projects:
      "Off (recommended): a submodule that is the repository of another project is not downloaded unless the project lists that one under Projects allowed as submodules, because the GitHub App reads every repository it is installed on. On: allowed everywhere. Only a super admin can change it, after Confirm it's you.",
    confirm_idle_minutes:
      "Being away this long ends it early (1 to 30): no action in the panel, the tab hidden, or the computer asleep. Background refreshes do not count.",
    sign_in_pending_seconds:
      "How long a sign-in may wait at the second step (60 to 1800). After that the page goes back to the start and the password is asked again.",
    sign_in_code_max_failures:
      "How many wrong codes of the second step one account may have, from all addresses together, before its codes have to wait (3 to 1000). A finished sign-in starts the count again; passkeys and open sessions go on working.",
    sign_in_code_window_minutes: "How long a wrong code counts toward that number (1 to 1440).",
    sign_in_confirms:
      "A finished sign-in counts as Confirm it's you: with a second factor or a passkey, or with the password alone for an account that has nothing stronger. Off: the first sensitive change after signing in always asks.",
    admin_contact_name: "Who users are told to contact.",
    admin_contact_phone: "Phone number of the contact.",
    admin_contact_email: "E-mail address of the contact.",
    metrics_interval_seconds: "Seconds between two measurements of the server and the instances.",
    container_list_seconds:
      "How often every container on the server is listed, in seconds, to find ones the panel does not know. The instances' own are read at every measurement (METRICS_INTERVAL_SECONDS) in any case, and new ones are noticed at once; 0: list at every measurement, which costs far more processor time.",
    metrics_history_days:
      "Days of instance figures kept on disk for the longer chart ranges; a range longer than this is shown as unavailable.",
    metrics_raw_hours: "Hours every measurement is kept on disk; older figures are kept as 5-minute points.",
    metrics_five_minute_hours:
      "Hours 5-minute points are kept on disk; older figures are kept as hourly points, up to the days kept.",
    metrics_write_seconds:
      "Seconds measurements wait in memory before they are written to disk together; a restart loses at most this much.",
    plugin_failure_limit:
      "Failures in a row after which a plugin is switched off and the panel uses its built-in default instead, until an administrator switches the plugin on again (the banner shown to administrators); 0: never switched off.",
    background_restart_seconds:
      "Seconds before a background job that failed is started again; the pause doubles after each failure in a row.",
    background_restart_max_seconds: "Longest pause before a background job that keeps failing is started again.",
    background_queue_max:
      "Alerts and notifications waiting to be delivered, at most; beyond that the oldest waiting one is dropped (and logged), so a mail server or webhook that is down never fills the memory.",
    job_command_max_hours:
      "Hours a command of a job (starting Odoo, git, a backup) may run when it has no time limit of its own; then it is stopped and the job fails, so a stuck job never holds its instance for good. 0: no limit.",
    daily_backups:
      "Back up every instance that was used since its last daily backup, once a day; each keeps only its latest daily backup, or, while backup retention is on, those its keep policy keeps.",
    daily_backup_time: "When the daily backups run (HH:MM, 24 hours).",
    backup_schedule_production:
      "Daily at its time, or every N hours counted from that time (the daily backup is still taken). Projects and branches may choose more often, never less.",
    backup_schedule_staging: "Daily at its time, or every N hours. Projects and branches may choose more often.",
    backup_schedule_development: "Daily at its time, or every N hours. Projects and branches may choose more often.",
    backup_time_production: "HH:MM, 24 hours; empty: the daily backup time.",
    backup_time_staging: "HH:MM, 24 hours; empty: the daily backup time.",
    backup_time_development: "HH:MM, 24 hours; empty: the daily backup time.",
    backup_keep_hourly: "The newest this many hourly backups of each instance are kept.",
    backup_delete_protect_hours:
      "Backups and off-site copies younger than this cannot be deleted by hand; 0: no age protection. The newest backup of each instance can never be deleted by hand.",
    backups_keep_before_update:
      "The newest this many before-update backups of each instance are kept; 0: no limit. An older one is deleted only after the protection above, and the audit log says so.",
    backup_storage:
      "Comma-separated: local (a mounted folder) or a destination plugin from the marketplace. Empty: nowhere.",
    backup_storage_local_path:
      "The folder as the panel's container sees it (a NAS share or a second disk). It must exist.",
    backup_storage_encrypt: "Encrypt every copy before it leaves this server; the key stays in the vault.",
    backup_storage_bandwidth_kbps: "Upload and download speed limit per copy; 0: no limit.",
    backup_storage_kinds: "Comma-separated kinds, for example manual,daily,hourly,deletion.",
    backup_storage_keep_days: "Older copies are deleted, never an instance's newest; 0: never.",
    timezone: "Time zone of the daily backup time, for example Africa/Cairo.",
    rollback_hours: "How long the state before a restore is kept, and Rollback offered, after a restore (hours).",
    import_max_gb: "Largest database dump that can be uploaded with Import database (GB).",
    log_download_max_lines: "Lines a log download holds at most (the last ones).",
    log_view_lines:
      "Lines the live view of an instance's Logs tab opens with and keeps while it follows the log (100 to 5000).",
    log_view_refresh_seconds:
      "The refresh intervals the live log view offers, in seconds, comma-separated; the first is the default.",
    confirm_by_typing:
      "Deleting, upgrading the database of, and restoring, rolling back, rebuilding or importing over an instance ask for its name, typed. Off: a plain confirmation.",
    confirm_by_typing_actions:
      "Which of them ask for the name, comma-separated: delete, upgrade, restore, rollback, rebuild, import.",
    confirm_production_restart:
      "Restart on a production instance asks first, since its users lose access for a minute. Off: one press restarts it.",
    recreate_keep_data:
      "When a new instance brings back a deleted one from its own backup, the person may keep the data as it is, with e-mail and scheduled actions on. Off: the data is always neutralised.",
    restore_to_new_instance:
      "Offer Restore to a new instance next to Restore: the instance the backup comes from is not touched.",
    restore_to_new_stages:
      "The stages of the project's other branches a backup may go to as a new instance, comma-separated (development, staging, production); its own branch is always offered.",
    restore_to_new_name:
      "{instance} and {date}, with lower-case letters, digits and dashes; -2, -3... is added when the name is taken.",
    restore_to_new_date_format: "How {date} is written: %Y, %y, %m, %d, %H, %M and dashes.",
    backup_retention:
      "Delete local backups by the keep policy and by age. Off: nothing is deleted, and each instance keeps only its latest daily backup.",
    backup_keep_daily: "The newest daily backup of each of this many most recent days that have one.",
    backup_keep_weekly: "Also the newest of each of this many most recent weeks; 0: none.",
    backup_keep_monthly: "Also the newest of each of this many most recent months; 0: none.",
    backup_keep_week_start: "The day a week starts on, for the weekly backups.",
    backup_keep_days_production:
      "Days backups taken before an update, a repair or an upgrade, and copies for staging, are kept for production.",
    backup_keep_days_other: "The same for staging and development.",
    backup_keep_manual_days: "Days manual backups and backups taken before a deletion are kept.",
    backup_keep_before_upgrade_days:
      "Days the backups taken before an Odoo upgrade are kept. 0: the days of production or the other stages, as before.",
    safe_updates:
      "Back up an instance before an update changes its code, and put it back (code, and the database when it may have changed) when the update fails.",
    update_stop_before_backup:
      "When an update stops Odoo to upgrade modules, stop it before the backup (on), not after it (off). The same for a change of an instance's products, and for a production branch switch without the maintenance page. Off: what visitors write from the start of the backup until Odoo stops is lost when the update fails and the backup is put back. On: nothing is lost, and the instance is also away while the backup is taken. Updates without an upgrade do not stop for it.",
    update_keep_undone_state:
      "When a change is undone after Odoo ran on the new version and the backup from before it is put back, first keep what the instance holds in a backup of its own: what was written after the change is in it. For updates that upgrade modules, production branch switches and changes of products. The instance is also away while that backup is taken. Too little free disk or a failed backup: a warning, and the change is undone without it. Off: what was written after the change is lost.",
    update_keep_undone_days:
      "Days such a backup is kept, also while the keep policy is off; the newest backup of an instance stays longer. Copies in a backup storage follow that storage's own days. 0: until someone deletes it.",
    update_backup_retry_times:
      "Times an automatic update is tried again after its backup failed; each try stops Odoo for a moment. After the last one the update waits for a newer commit or a person. 0: it is not tried again.",
    update_backup_retry_minutes:
      "Minutes before an automatic update whose backup failed is tried again; each pause is twice the one before, at most a day.",
    seamless_updates_production:
      "How a code-only update of a production instance is applied on the Docker engine. Seamless: the new code starts beside the old one, is checked, and visitors switch over without a restart page. Updates that upgrade modules always restart.",
    seamless_updates_staging: "The same for staging instances.",
    seamless_updates_development: "The same for development instances.",
    seamless_health_timeout_seconds:
      "How long the new code may take to start and pass its checks (30 to 3600). Visitors stay on the old code meanwhile.",
    seamless_drain_seconds:
      "After the switch, how long requests still running on the old code may take to finish before it stops (0 to 900).",
    seamless_schema_check:
      "Before switching, check that every stored field of the new code has its column. A missing column means a module upgrade is needed: the update restarts instead.",
    seamless_upgrade_detection:
      "Safe: a change to a manifest, a data, security or migration file, or to models and fields needs an upgrade; static files, tests, translations and documentation never do. Strict: every Python change needs one too.",
    code_check_max_file_kb:
      "The largest Python file the panel reads to judge a change (64 to 65536). A larger one that changed counts as needing an upgrade.",
    seamless_backup_code_only:
      "Take the before-update backup for seamless updates too. Off: the database does not change, and the previous code is kept for a rollback.",
    seamless_keep_previous_hours:
      "How long the previous code is kept so Roll back the code can switch back to it seamlessly (0 to 720; 0: removed at once).",
    project_update_mode:
      "What new projects choose for code-only updates: the server's setting for the stage, seamless or restart. Each project and branch can change it.",
    seamless_upgrade_mode_production:
      "How an update that upgrades modules reaches a production instance on the Docker engine. Rehearse, then hold: the upgrade is tried on an online copy first (a failure changes nothing), then applied while the gateway holds visitors for a moment. Restart: Odoo stops, upgrades and starts, as before.",
    seamless_upgrade_mode_staging: "The same for staging instances.",
    seamless_upgrade_mode_development: "The same for development instances.",
    seamless_hold_seconds:
      "While an upgrade is applied, how long new visits wait for it (0 to 300). After that visitors see the Updating page, which opens Odoo by itself when it is back.",
    seamless_long_upgrade_minutes:
      "An upgrade whose rehearsal took longer than this is a long one: it waits for approval where the stage says Ask (0 to 1440).",
    seamless_long_upgrade_action_production:
      "What a long upgrade of production does after its rehearsal. Ask: the instance shows Ready to apply with Apply now and Apply at. Proceed: applied at once.",
    seamless_long_upgrade_action_staging: "The same for staging instances.",
    seamless_long_upgrade_action_development: "The same for development instances.",
    seamless_fast_snapshot:
      "Before an upgrade, copy each database inside PostgreSQL and link its files, to put back at once when the upgrade fails. Off, or when it cannot be taken: the usual before-update backup.",
    project_upgrade_mode:
      "What new projects choose for upgrades: the server's setting for the stage, rehearse then hold, or restart. Each project and branch can change it.",
    project_long_upgrade_action:
      "What new projects choose for long upgrades: the server's setting for the stage, ask or proceed. Each project and branch can change it.",
    seamless_max_parallel:
      "How many seamless updates may run at once on this server, each with a second copy of Odoo (1 to 20). More wait in the deploy queue.",
    seamless_memory_headroom_percent:
      "Memory kept free when a seamless update starts its second copy of Odoo (0 to 90 percent of the server's memory). The update starts only when the copy fits in what is free beyond it; otherwise it waits in the deploy queue.",
    seamless_when_full_production:
      "What a seamless update of production does while the server has no room for its second copy. Wait: it waits in the deploy queue (production never restarts by itself; an admin can choose Update now with a restart). Wait, then restart: it waits up to the time below, then updates with a restart. Restart at once: it updates with a restart now.",
    seamless_when_full_staging: "The same for staging instances.",
    seamless_when_full_development: "The same for development instances.",
    seamless_queue_max_wait_minutes:
      "How long an update whose stage says Wait, then restart waits for room before it updates with a restart (1 to 10080).",
    project_when_full:
      "What new projects choose when the server is full: the server's setting for the stage, wait, wait then restart, or restart. Each project and branch can change it.",
    alerts:
      "Tell people when something needs attention (a failed job, an instance down, a full disk), by e-mail and webhooks; off: no alert is sent or listed.",
    alert_super_admins: "Send alert e-mails to every super admin with an address.",
    super_admin_mail_updates: "Once per version, when a newer version of the panel is available.",
    super_admin_mail_plugins:
      "A licence that ends, a plugin or premium feature switched off, back on or removed. Careful: this includes the security warning that a plugin's files were changed. Off, that warning is only in the audit log.",
    super_admin_mail_account_requests:
      "Administrators are still e-mailed. Off, a super admin finds the request on the Accounts page.",
    super_admin_mail_sub_addresses:
      "An account got an address that shares its inbox with another one (when the rule for such addresses is to mark the account). A security notice, best left on. Off, it is only in the audit log.",
    super_admin_mail_access_rules:
      "Someone changed who may reach an instance. A security notice, best left on. Off, a super admin finds the change only in the audit log; the project's admins and clients are still e-mailed.",
    super_admin_mail_maintenance:
      "Maintenance planned, its reminders and its result. Administrators and clients are not affected.",
    super_admin_mail_projects:
      "Requests for temporary access, access reviews, and forced or scheduled updates. Off, only the project's other admins are e-mailed: in a project without one, a request waits until someone opens the project.",
    super_admin_mail_demo_requests: "Others who manage demos are still e-mailed.",
    alert_emails: "More addresses that receive alert e-mails, comma-separated (an on-call mailbox, say).",
    alert_job_failed: "Alert when a job fails (with its plain hint and a link).",
    alert_update_failed: "Alert when an update failed and was rolled back, or its rollback failed too.",
    alert_backup_failed: "Alert when a backup fails (manual, daily or before a change).",
    alert_instance_down: "Alert when an instance that should run does not answer for alert_instance_down_minutes.",
    alert_instance_down_minutes: "Minutes an instance must stay down before the alert.",
    alert_wait_for_modules:
      "Do not count an instance as down while the application installs or updates modules: it answers nobody then. The minutes count from the last sign of that work in its log.",
    stall_watch:
      "Look at an instance that runs but does not answer: whether it works, for example on modules, or hangs, and why.",
    stall_minutes: "Minutes in which nothing moves in an instance that does not answer until it counts as stuck.",
    stall_cpu_percent:
      "Percent of one processor core, on average, above which an instance that does not answer counts as working.",
    stall_long_minutes:
      "Minutes after which an instance that works, answers nobody and writes nothing new into its log is reported too.",
    stall_page_seconds:
      "Seconds an instance must not answer, while it installs modules or hangs, until its visitors get a page that says so instead of waiting. 0: never.",
    stall_ask_where:
      "Ask an application that hangs where in its code it stands. It writes the answer into its own log and goes on.",
    stall_end_program_minutes:
      "Minutes an instance must be stuck until a program it started and waits for (such as one that prints a document) is ended by itself. An installation that needs it may end with it. 0: never, somebody decides on the instance's page.",
    install_modules_max_minutes:
      "Minutes installing modules from an instance's page may take. After that it is stopped and the instance put back.",
    install_modules_quiet_minutes:
      "Minutes an installation from an instance's page may write nothing new until it is stopped by itself and the instance put back. 0: never, somebody decides on the instance's page.",
    alert_disk: "Alert when the free disk falls below alert_disk_free_percent.",
    alert_disk_free_percent: "Free disk, in % of the disk holding ODOO_ROOT, below which the alert is sent.",
    alert_memory: "Alert when server memory stays above capacity_warning_percent for alert_memory_minutes.",
    alert_memory_minutes: "Minutes memory must stay above the warning before the alert.",
    alert_drift: "Alert when an instance was changed outside the panel (drift).",
    alert_public_link: "Alert when the panel or a running instance has no public link for alert_public_link_minutes.",
    alert_public_link_minutes: "Minutes without a public link before the alert.",
    alert_certificate:
      "Alert when a custom domain's certificate cannot be issued or renewed, or expires within alert_certificate_days.",
    alert_certificate_days: "Days before a certificate expires from which it is shown and alerted as expiring.",
    offsite_backups:
      "Copy backups off this server, to the storage OFFSITE_PROVIDER chooses (S3-compatible storage, an SFTP server, a WebDAV folder or Google Drive), each copy with a manifest of SHA-256 checksums signed with the panel's Ed25519 key.",
    offsite_endpoint:
      "Address of the storage's S3 API, e.g. https://<account>.r2.cloudflarestorage.com or https://s3.eu-central-1.amazonaws.com (https; http only for localhost).",
    offsite_region: 'Region of the bucket ("auto" for Cloudflare R2; us-east-1, eu-central-1, ... otherwise).',
    offsite_bucket: "The bucket the copies go to (create it first; keep it private).",
    offsite_prefix: "Folder inside the bucket for this panel's copies (several panels can share a bucket).",
    offsite_addressing:
      'How the bucket is addressed: "path" (endpoint/bucket/file: R2, MinIO, B2, S3) or "virtual" (bucket.endpoint/file).',
    offsite_access_key_id: "Access key ID of a key that may read and write the bucket.",
    offsite_secret_access_key: "The secret of that access key (stored encrypted).",
    offsite_provider:
      "Where new off-site copies go. Copies made before a change stay where they are and stay listed, with their storage.",
    offsite_sftp_host: "SFTP: the server's host name or IP address.",
    offsite_sftp_port: "SFTP: the server's SSH port.",
    offsite_sftp_user: "SFTP: the user name to sign in with.",
    offsite_sftp_password: "SFTP: the password (stored encrypted); leave it empty when a private key is used.",
    offsite_sftp_private_key:
      "SFTP: a private key without a passphrase, in OpenSSH or PEM format (stored encrypted); used instead of the password when set.",
    offsite_sftp_host_key:
      "SFTP: the server's public host key, as ssh-keyscan prints it (ssh-ed25519 AAAA...). Required: a server that shows another key is refused.",
    offsite_sftp_path: "SFTP: the folder copies go to (in the user's home folder, or absolute); made when missing.",
    offsite_webdav_url:
      "WebDAV: the address of the folder copies go to, e.g. https://cloud.example.com/remote.php/dav/files/backup/sudoo (https; http only for localhost).",
    offsite_webdav_user: "WebDAV: the user name.",
    offsite_webdav_password: "WebDAV: the password or app password (stored encrypted).",
    offsite_gdrive_folder_id:
      "Google Drive: the ID of the folder copies go to (the last part of its address). A service account needs a folder in a shared drive it is a member of.",
    offsite_gdrive_service_account:
      "Google Drive: the JSON key of a service account (stored encrypted). Leave it empty to use an OAuth refresh token instead.",
    offsite_gdrive_client_id: "Google Drive, OAuth: the client ID of your OAuth client.",
    offsite_gdrive_client_secret: "Google Drive, OAuth: the client secret of that client (stored encrypted).",
    offsite_gdrive_refresh_token: "Google Drive, OAuth: a refresh token with the Drive scope (stored encrypted).",
    offsite_other_stages:
      "Copy the backups of staging and development instances off-site too (production instances' backups are always copied while off-site copies are on).",
    offsite_kinds:
      "Which backups are copied, comma-separated: manual, daily, deletion, before-update, before-restore, before-rollback, before-repair, staging-copy, before-upgrade.",
    offsite_keep_daily_production: "Production: keep the newest copy of each of this many most recent days.",
    offsite_keep_monthly_production: "Production: keep the newest copy of each of this many most recent months too.",
    offsite_keep_daily_other: "Staging and development: keep the newest copy of each of this many days.",
    offsite_keep_monthly_other: "Staging and development: keep the newest copy of each of this many months too.",
    offsite_verify_days:
      "Download and check the newest copy of each instance again when none was verified for this many days (signature and every checksum); 0: only when someone asks.",
    offsite_timeout_seconds: "Seconds one request to the storage may wait for an answer.",
    alert_offsite_failed: "Alert when a backup could not be copied off-site, or a copy failed its check.",
    alert_offsite_missing:
      "Alert when a production instance has had no successful off-site copy for alert_offsite_missing_hours (while off-site copies are on).",
    alert_offsite_missing_hours: "Hours without a successful off-site copy of a production instance before the alert.",
    alert_recovery: "Send a notice when a problem that was alerted is over (back online, disk freed).",
    alert_quiet_minutes: "The same alert is sent at most once in this many minutes; 0: every time.",
    alert_digest:
      "E-mail one summary a day instead of each alert as it happens (webhooks and the bell still get each alert at once).",
    alert_digest_time: "When the daily summary is sent (HH:MM, TIMEZONE).",
    alert_webhook_timeout_seconds: "Seconds a webhook may take to answer before the delivery counts as failed.",
    notifications_keep_days: "Days the bell lists a notification; older ones are no longer listed. 0: no age limit.",
    notifications_keep_items: "Push and build notifications kept for the bell; the oldest are removed first.",
    preferences_max_kb: "Largest size of one person's saved views, filters, favourites and notification choices.",
    search_history_enabled:
      "Search keeps the pages and projects each person opens from it and suggests them again. Off: hidden for everyone and nothing is kept.",
    search_history_default:
      "Whether the search history is on for people who have not chosen in My account. A person's own choice still wins.",
    alert_webhook_1_url: "Webhook 1: address alerts are posted to (https).",
    alert_webhook_1_secret: "Webhook 1: key of the X-Sudoo-Signature HMAC-SHA256.",
    alert_webhook_1_format: 'Webhook 1: "json" (signed JSON), "slack", "discord" or "teams" (incoming webhooks).',
    alert_webhook_2_url: "Webhook 2: address alerts are posted to (https).",
    alert_webhook_2_secret: "Webhook 2: key of the X-Sudoo-Signature HMAC-SHA256.",
    alert_webhook_2_format: 'Webhook 2: "json", "slack", "discord" or "teams".',
    alert_webhook_3_url: "Webhook 3: address alerts are posted to (https).",
    alert_webhook_3_secret: "Webhook 3: key of the X-Sudoo-Signature HMAC-SHA256.",
    alert_webhook_3_format: 'Webhook 3: "json", "slack", "discord" or "teams".',
    marketplace:
      "Use the Sudoo.sh marketplace: register with the hub, send a signed heartbeat every 15 minutes, install plugins. Off: the panel never contacts the hub; installed free plugins keep working.",
    hub_url: "Address of the Sudoo.sh hub (https; http only for localhost while testing).",
    hub_public_keys:
      "The hub's root public keys (Ed25519, base64url, comma-separated); empty: the keys this release ships for hub.sudoo.sh, or the hub's keys as first seen for another hub.",
  } as Record<string, string>,
  editor: {
    secretSet: "Set. Type to replace it",
    secretNotSet: "Not set",
    pickColour: "Pick a colour",
    firstByName: "First by name",
    notInstalled: (id: string) => `${id} (not installed)`,
  },
  /** the switch of what new instances can be made with, while it is the only one that is on */
  lastOffer: {
    odoo_enabled: "Locked: nothing else is offered for new instances. Turn on ERPNext first.",
    frappe_enabled: "Locked: nothing else is offered for new instances. Turn on Odoo first.",
  } as Record<string, string>,
  defaultPassword: {
    notice: "New instances still get the well-known Odoo login admin / admin. Change the Odoo admin password.",
    goToField: "Go to the field",
  },
  tags: {
    set: "set",
    notSet: "not set",
    afterRestart: "applies after a restart",
    plugin: "plugin, needs a restart",
  },
  env: {
    empty: "empty",
    useEnv: "Use .env",
    backToEnv: (title: string) => `${title} is back to .env`,
  },
  invalid: {
    notice: (n: number) =>
      n === 1
        ? "One setting has a wrong value in .env, so its default is used. Other settings can still be saved. Fix it here or in .env:"
        : `${n} settings have a wrong value in .env, so their defaults are used. Other settings can still be saved. Fix them here or in .env:`,
    row: (value: ReactNode | null, why: string): ReactNode[] =>
      value === null
        ? [`The value in .env is wrong (${why}), so the default is used. Set a value here, or fix .env.`]
        : ["The value in .env, ", value, `, is wrong (${why}), so the default is used. Set a value here, or fix .env.`],
  },
  testEmail: {
    title: "Send a test e-mail",
    text: "Uses the saved mail settings",
    sent: "Test e-mail sent",
    check: (to: string) => `Check ${to}, and its spam folder the first time`,
    notSent: "Not sent",
    open: "Send a test",
    texts: "E-mail texts",
  },
  testAlert: {
    send: "Send a test alert",
    to: (addresses: string) => `To ${addresses}`,
    answered: (n: number, status: string) => `Webhook ${n} answered ${status}`,
    unsaved: ". Unsaved changes were not used",
    sent: "Test alert sent",
    notSent: "Test alert not sent",
  },
  tabState: {
    unsaved: (n: number) => `${n} unsaved ${n === 1 ? "change" : "changes"}`,
    restart: "waits for a restart",
  },
  saved: "Settings saved",
  notSaved: "Not saved",
  restarting: "Restarting",
  restartingText: "The panel is back in a few seconds",
  restarted: "The panel restarted",
  notRestarted: "Not restarted",
  pending: "Some changes wait for a restart. Instances, links and the web app keep running while the panel restarts.",
  exposure: {
    now: (mode: string, url: ReactNode): ReactNode[] => ["Now: ", mode, ". The panel's address: ", url],
    noAddress: "not known yet",
    certificate: {
      waiting: "The certificate of the panel's name is being requested.",
      active: "The certificate of the panel's name is valid.",
      failed: "The certificate of the panel's name could not be issued yet:",
    } as Record<string, string>,
    managedName: {
      serving: (name: ReactNode): ReactNode[] => [
        "The panel's name from Sudoo.sh: ",
        name,
        ". A name of your own (Panel's name) takes its place.",
      ],
      waiting: "The panel's name is being asked for from Sudoo.sh.",
      notOffered: "Sudoo.sh does not give the panel a name of its own now: the panel stays at the server's address.",
      failed: "Sudoo.sh could not give the panel its name yet:",
    },
    change: "After the restart:",
    keepOpen:
      "Keep this page open at the current address until the new one works. If the panel cannot be reached afterwards, set EXPOSURE back in /opt/odoo/manager/.env and run: docker compose up -d.",
    to: {
      direct:
        "the gateway answers ports 80 and 443 of this server. Open both to the internet (the certificate authority checks port 80). The panel moves to its name (Panel's name, or the server's public name) once its certificate is issued, and until then to https://<the server's address> with the panel's own certificate, which browsers warn about once. Instances move to their managed names and custom domains; their links change. Custom domains follow (acme) unless CUSTOM_DOMAINS is set in .env.",
      proxy:
        "the panel and the gateways listen on 127.0.0.1 only. Your proxy must forward the panel's name to the panel's port and each instance's address to its gateway port, and send the visitor's address in X-Real-IP. Links change to the addresses your proxy serves.",
      tunnel:
        "each instance and the panel get a tunnel address that changes when its connector restarts. Ports 80 and 443 are no longer needed for the panel; managed names and custom domains still need them.",
    } as Record<string, string>,
  },
  restart: "Restart the panel",
  resources: {
    priorityTitle: "Priority under load",
    priorityText:
      "When the server is busy, production gets the processor and memory first, then staging, then development. These weights only act under contention: on a quiet server every instance gets all it asks for",
    defaultsTitle: "Default limits of each stage",
    defaultsText:
      "All off by default: instances may use the whole server. 0 means not set: no limit, or Odoo's own default. A project can set its own per stage and each branch its own (within the last column), and an administrator any of them for one instance on its Settings tab. Changes apply when an instance next starts",
    knob: "Setting",
    maximum: "Project owners, at most",
    maximumText:
      "The last column is the most a project owner (Project resources permission) may set for a project or a branch; 0: no maximum. Administrators are not bound by it, here or on an instance's Settings tab",
    cell: (row: string, stage: string) => `${row}, ${stage}`,
    rows: {
      priority_cpu_weight: {
        label: "Processor weight",
        hint: "Share of the processor under load; the default is 1024",
      },
      priority_memory_reservation: {
        label: "Odoo memory kept under pressure",
        hint: "Soft limit (512m, 1g); memory is taken back from the others first. 0: none",
      },
      priority_db_memory_reservation: {
        label: "Database memory kept under pressure",
        hint: "The same for the database",
      },
      priority_oom_score: {
        label: "Out-of-memory score",
        hint: "When memory runs out, the highest score is stopped first (-999 to 1000)",
      },
      odoo_workers: { label: "HTTP workers", hint: "0: threaded mode" },
      odoo_cron_threads: { label: "Cron workers", hint: "0: Odoo's default (2); -1: off" },
      odoo_limit_request: { label: "Requests per worker", hint: "0: Odoo's default" },
      odoo_limit_memory_soft_mb: { label: "Memory per worker before recycling, MB", hint: "0: Odoo's default (2048)" },
      odoo_limit_memory_hard_mb: { label: "Memory per worker at most, MB", hint: "0: Odoo's default (2560)" },
      odoo_limit_time_cpu: { label: "Processor time per request, seconds", hint: "0: Odoo's default (60)" },
      odoo_limit_time_real: { label: "Total time per request, seconds", hint: "0: Odoo's default (120)" },
      odoo_memory_limit: { label: "Odoo memory", hint: "512m, 4g; 0: no limit" },
      odoo_cpu_limit: { label: "Odoo processors", hint: "Cores; 0: no limit" },
      db_memory_limit: { label: "Database memory", hint: "512m, 4g; 0: no limit" },
      db_cpu_limit: { label: "Database processors", hint: "Cores; 0: no limit" },
      odoo_limit_time_real_cron: {
        label: "Scheduled actions timeout, seconds",
        hint: "0: Odoo's default (the HTTP timeout)",
      },
      db_max_connections: { label: "Database connections", hint: "PostgreSQL max_connections; 0: its default (100)" },
    },
    reserved: (reserved: string, usable: string) =>
      `Reserved by all instances now: ${reserved} of the ${usable} this server can spare for instances`,
    overReserved:
      "More memory is reserved than the server can spare: under pressure not every reservation can be kept. Lower the reservations or add memory",
  },
  marketplace: {
    title: "Marketplace",
    text: "Plugins from Sudoo.sh: the connection to the hub, and linking this panel to an account on app.sudoo.sh",
    open: "Open Plugins",
  },
  other: { title: "Other", text: "Settings this page does not group yet" },
  managed: {
    status: "Status",
    active: "Active",
    off: "Off on this panel",
    notOffered: "Not offered by Sudoo.sh yet",
    notLinked: "This panel is not linked to a Sudoo.sh account",
    base: "Names end with",
    company: "Company label",
    companyLater: "chosen with the first name",
    used: "Names used",
    usedOf: (used: number, limit: number | null) => (limit == null ? `${used}` : `${used} of ${limit}`),
    addresses: "Public addresses sent",
    noAddress: "none found: set PUBLIC_IPV4 or PUBLIC_IPV6 (Settings, Plan)",
    lastChecked: "Last checked",
    never: "never",
    pending: (n: number) => `${n} name${n === 1 ? "" : "s"} waiting to be released`,
    checkNow: "Check now",
    checked: "Managed subdomains checked",
    notChecked: "Not checked",
  },
  restartSection:
    "Settings marked as a plugin choose which plugin does a job; a change applies when the panel restarts. It is refused while jobs run",
  server: {
    title: "Server",
    text: (path: ReactNode) => ["Folders, ports and how the panel is reached. Change these in ", path],
  },
  saveBar: {
    unsaved: (n: number) => `${n} unsaved ${n === 1 ? "change" : "changes"}`,
    in: (tabs: string) => ` in ${tabs}`,
    discard: "Discard",
    separator: ", ",
  },
};

const ar: typeof en = {
  title: "الإعدادات",
  lead: (env) => [
    "تُطبَّق التغييرات فورًا وتُحفظ فوق ملف ",
    env,
    " على الخادم. يعيد زر «استخدم ‎.env» قيمته. تُخزَّن كلمات المرور مشفّرة ولا تُعرض أبدًا.",
  ],
  tabsLabel: "الإعدادات",
  tabs: {
    general: "عام",
    instances: "البيئات",
    resources: "الموارد",
    odoo: "Odoo",
    backups: "النسخ الاحتياطية",
    security: "تسجيل الدخول والأمان",
    domains: "العناوين والنطاقات",
    email: "البريد الإلكتروني",
    servers: "الخوادم",
    alerts: "التنبيهات",
    github: "GitHub والتحديثات",
    marketplace: "متجر الإضافات",
    plan: "الخطة",
    support: "وصول الدعم",
    clients: "بوابة العملاء",
    maintenance: "الصيانة",
    sales: "البيع",
    advanced: "متقدّم",
    about: "حول",
  },
  groups: {
    visualEffects: {
      title: "المؤثرات المرئية",
      text: "زينة موسمية مثل الثلج أو أوراق الشجر فوق صفحات اللوحة: هل يُسمح بها، وكم يمكن أن ترسم",
    },
    colourPlugins: {
      title: "الألوان",
      text: "تلوين آخر للوحة من إضافة: هل يُسمح به، ومن يراه، وما قوته",
    },
    supportBundle: {
      title: "مسؤولية الدعم",
      text: "من يدعم مستخدمي هذه اللوحة، وإلى أين يُرسل زر الإرسال إلى الدعم حزمة دعم النسخة",
    },
    deploys: {
      title: "عمليات البناء والانتقال",
      text: "فحص المستودع قبل البناء، والبناء الذي فشلت وحداته، والقائمة التي تسبق ترقية الإنتاج أو نقله",
    },
    restoreChecks: {
      title: "فحوص الاستعادة",
      text: "اختبارات استعادة مجدولة لنسخ الإنتاج الاحتياطية، والمساحة والذاكرة المتاحتان اللتان تُفحصان قبل الاستعادة",
    },
    handoff: {
      title: "التسليم والتصدير",
      text: "حزم تسليم المشاريع، وتسليم مشروع لشخص آخر، والتصدير الكامل، والتنبيه قبل انتهاء الخطة",
    },
    mailChecks: {
      title: "فحوص البريد",
      text: "رسائل واردة تجريبية للتجهيز والتطوير، وحالة البريد الصادر للإنتاج",
    },
    costs: { title: "عرض التكلفة", text: "ما يكلّفه الخادم، موزّعًا على المشاريع بحسب نسخها" },
    interface: {
      title: "تخصيص الواجهة",
      text: "من يمكنه إخفاء القوائم وأعمدة القوائم وأقسام الصفحات والتبويبات وإعادة تسميتها وترتيبها للجميع أو لأدوار مختارة، وحدود التخطيط",
    },
    contact: {
      title: "التواصل والمظهر",
      text: "من يُطلب من الناس التواصل معه، ولون التمييز في اللوحة ورسائلها، ولغة اللوحة للحسابات التي لم تختر لغة",
    },
    newInstances: { title: "البيئات الجديدة", text: "ما تبدأ به البيئة الجديدة؛ ويمكن لكل بيئة تغيير إعداداتها" },
    stages: {
      title: "المراحل",
      text: "بيئات الإنتاج لا تتوقف مؤقتًا ولا تُحذف تلقائيًا أبدًا، وتُنسخ احتياطيًا كل يوم وتُحدَّث دائمًا بأمان. وبيئات التجهيز تبقى مدة أطول. القيمة 0 تلغي حدّ الإنتاج",
    },
    expiry: {
      title: "مدة بقاء البيئات",
      text: "ما يحدث عند انتهاء مدة البيئة: بريد التنبيه، وأيام التوقف قبل الحذف، ومقدار ما يمكن للناس تمديده بأنفسهم",
    },
    projects: {
      title: "المشاريع",
      text: "كل مشروع مستودع واحد على GitHub. هذه هي القيم الافتراضية لكل مشروع؛ ويمكن للمشروع تغييرها كلها عدا الأولى من تبويب إعداداته",
    },
    howMany: { title: "عدد البيئات", text: "كم بيئة، وكم مرة يمكن إنشاء بيئة جديدة. القيمة 0 تلغي الحد" },
    capacity: {
      title: "السعة",
      text: "كم بيئة يشغّلها هذا الخادم براحة في وقت واحد، ومتى تنبّه اللوحة. القيمة 0 تلغي الحد الصارم: فتكتفي اللوحة بالتنبيه",
    },
    resourceRules: {
      title: "الحدود المحسوبة وفحص الحجز",
      text: "كيف تتبع حدود Odoo وقاعدة بياناته عدد العمّال، وهل يُرفض تغيير لا يتحمله الخادم",
    },
    rightSize: {
      title: "هل الحدود مناسبة؟",
      text: "متى تقول بطاقة موارد البيئة إن حدًا أعلى بكثير من أعلى استخدام مقيس أو يكاد يُبلغ. نصيحة فقط، ولـ Odoo وحده: لا نصيحة بعد لبيئات ERPNext ولا للبيئات على Kubernetes",
    },
    storageQuotas: {
      title: "التخزين",
      text: "قاعدة بيانات كل بيئة وملفاتها، تُقاس كل ساعة، مقابل حصة مرنة لكل مرحلة. تنبيهات فقط: لا يُرفض شيء ولا يتوقف",
    },
    containers: {
      title: "عمليات البيئات وسجلاتها",
      text: "حد العمليات والسجلات لـ Odoo وقاعدة البيانات في كل بيئة، تُطبَّق عند تشغيل البيئة في المرة التالية، وما يحدث حين يغيّرها أحد يدويًا. المعالج والذاكرة: تبويب الموارد",
    },
    gateway: { title: "البوابة", text: "ما يمكن للزوار إرساله إلى بيئة عبر البوابة التي تتشاركها كل البيئات" },
    odooOffer: { title: "Odoo", text: "إمكان إنشاء بيئات جديدة بـ Odoo" },
    erpnext: { title: "ERPNext", text: "برنامج أعمال غير Odoo تستطيع هذه اللوحة تشغيله أيضًا" },
    accessRules: {
      title: "قواعد الوصول إلى الإنتاج (تجريبي)",
      text: "تتيح لبيئات الإنتاج تحديد من يمكنه فتحها حسب الدولة والعنوان؛ والقواعد نفسها في تبويب الإعدادات لكل بيئة",
    },
    versions: { title: "إصدارات Odoo ومصادر تنزيلها", text: "الإصدارات المعروضة، ومن أين يأتي Odoo وPostgreSQL" },
    enterprise: { title: "إضافات Enterprise", text: "مكان إضافات Enterprise لكل إصدار" },
    health: {
      title: "درجة صحة المشروع",
      text: "درجة واحدة من 0 إلى 100 لكل مشروع وفرع إنتاج: ما يُحتسب فيها، ومقداره، وألوانها",
    },
    upgrades: {
      title: "ترقيات قواعد البيانات",
      text: "كيف تنتقل قواعد البيانات إلى إصدار أحدث من Odoo: خدمة الترقية من Odoo لـ Enterprise، وOpenUpgrade لـ Community",
    },
    backups: {
      title: "النسخ الاحتياطية",
      text: "تُنسخ كل بيئة استُخدمت خلال اليوم احتياطيًا مرة واحدة في هذا الوقت (وبيئات الإنتاج كل يوم أيًّا كانت هذه الإعدادات)؛ وتحتفظ كل بيئة بآخر نسخة يومية فقط",
    },
    openOdoo: {
      title: "افتح أودو",
      text: "المستخدم الذي يدخل «افتح أودو» باسمه، وما يطلبه أولًا. يمكن للمشاريع والفروع اختيار قيمها من لسان الإعدادات فيها",
    },
    codeChecks: {
      title: "فحوص الشيفرة",
      text: "فحوص بعد كل بناء، كل منها في حاوية معزولة، للإبلاغ فقط. وتفعّلها المشاريع ومراحلها أو توقفها من لسان الإعدادات فيها، ضمن ما يقفله الخادم",
    },
    submodules: {
      title: "الوحدات الفرعية من مشاريع أخرى",
      text: "هل يجوز أن تكون الوحدة الفرعية مستودع مشروع آخر في هذه اللوحة. ويستطيع كل مشروع السماح بمشاريع يختارها من لسان الإعدادات فيه",
    },
    signIn: {
      title: "تسجيل الدخول",
      text: "عوامل التحقق الثانية، وطريقة تسجيل الدخول، ومدة الجلسة قبل طلب تسجيل الدخول مجددًا",
    },
    signInEmail: {
      title: "بريد تسجيل الدخول ورموز الاسترداد",
      text: "إبلاغ الناس بكل تسجيل دخول إلى حساباتهم، وعدد رموز الاسترداد التي تأتي مع تطبيق المصادقة",
    },
    signInWays: {
      title: "طرق تسجيل الدخول",
      text: "كلمة مرور أو رمز بالبريد الإلكتروني أو GitHub، تُختار لكل حساب في صفحة الحسابات. يحتفظ مسؤول أعلى واحد على الأقل دائمًا بكلمة مرور",
    },
    projectRoles: {
      title: "أدوار المشاريع والوصول",
      text: "الأدوار لكل مرحلة في كل مشروع، والرسائل التي تصل الناس حين يتغيّر وصولهم، والوصول المؤقت، والمراجعة الدورية للوصول",
    },
    invitations: {
      title: "الدعوات",
      text: "يُدعى الأشخاص الجدد بالبريد الإلكتروني ويختارون كلمات مرورهم بأنفسهم. مدة عمل الرابط، ومتى يمكن تحديد كلمة مرور لهم",
    },
    requests: { title: "الطلبات في الدقيقة", text: "عدد الطلبات التي يمكن لشخص واحد إرسالها. القيمة 0 تلغي الحد" },
    premium: {
      title: "الميزات المتقدمة",
      text: "كيف تُثبَّت الميزات المتقدمة وتبقى مربوطة بهذا الخادم، والعناوين العامة التي يوجّه إليها Sudoo.sh النطاقات الفرعية المُدارة",
    },
    askAi: {
      title: "اسأل الذكاء الاصطناعي",
      text: "زر يظهر حيث يفشل بناء أو فحص أو بيئة: تشرح إضافة مثبّتة سبب الفشل. اضبط الإضافة أولًا في صفحة الإضافات.",
    },
    pluginRequests: { title: "طلبات الإضافات الخارجية", text: "حدود طلبات الإضافة إلى العناوين التي وافقت عليها" },
    mcp: {
      title: "MCP: برامج المساعدة",
      text: "اسمح لبرنامج المساعد الخاص بكل شخص باستخدام اللوحة عبر إضافة MCP مثبّتة، بصلاحيات ذلك الشخص. يتصل البرنامج بعنوان هذه اللوحة متبوعًا بـ ‎/mcp، برمز API سُمح به لـ MCP. والمساعد الذي يعمل على الإنترنت يحتاج إلى أن يكون هذا العنوان متاحًا من الإنترنت.",
    },
    pluginServices: {
      title: "الإضافات",
      text: "حدود ما تطلبه الإضافة من اللوحة نيابةً عن شخص",
    },
    supportAccess: {
      title: "وصول الدعم",
      text: "هل يمكن للمسؤولين السماح لدعم Sudoo.sh بالدخول إلى اللوحة لفترة محدودة، وأقصى مدة لذلك",
    },
    topologyShare: {
      title: "مشاركة البنية مع Sudoo.sh",
      text: "هل يمكن لفريق Sudoo.sh متابعة خوادم هذه اللوحة ونسخها وحركة الطلبات فيها مباشرة: أرقام عامة ومعرّفات مستعارة، دون بيانات العملاء",
    },
    portalAddress: { title: "عنوان البوابة", text: "أين يسجّل عملاؤك الدخول، واسم الشركة الذي يرونه" },
    clientSwitch: {
      title: "مفتاح وصول العملاء",
      text: "المدة التي يمكن للعملاء فتح مشاريعهم لها، وطلبات الوصول، والوصول الطارئ",
    },
    maintenanceWindows: {
      title: "نوافذ الصيانة",
      text: "موعد تنفيذ الصيانة التي تخطّط لها Sudoo.sh على هذه اللوحة: الخيارات السريعة، والنافذة الافتراضية التي تُطبَّق حين لا يختار أحد. الأوقات بتوقيت اللوحة",
    },
    maintenanceRuns: { title: "التذكيرات والتنفيذ", text: "من يُبلَّغ ومتى، وهل يختار العملاء، وطريقة تنفيذ العمل" },
    panelUpdates: {
      title: "تحديثات اللوحة",
      text: "أين تبحث صفحة التحديثات عن إصدارات جديدة للوحة، والقاعدة الدائمة للتحديثات الفرعية والإصلاحية. التحديث الرئيسي ينتظر مسؤولًا أعلى دائمًا ما لم تسمح به هنا",
    },
    salesOrders: {
      title: "الطلبات والبيع",
      text: "كم يستمر البيع دون عقد Sudoo.sh، ومن يوافق، ومتى تُثبَّت الوحدات المبيعة. مراحل الموافقة وأعضاؤها في صفحة الطلبات",
    },
    salesDemos: {
      title: "حجز العروض",
      text: "المدة الافتراضية، وشبكة الأوقات، وأقصى مدة مسبقة، والتذكيرات، وساعات العمل الافتراضية. المختصون في صفحة العروض",
    },
    salesSubscriptions: {
      title: "الاشتراكات",
      text: "التذكيرات قبل النهاية، وما يحدث عند النهاية (دائمًا بعد نسخة احتياطية)، وكم مرة تفحص اللوحة",
    },
    salesSuggestions: { title: "لوحة الاقتراحات", text: "أفكار موظفي الشركة وتصويتهم وتعليقاتهم" },
    webShell: {
      title: "الطرفية في المتصفح",
      text: "من يمكنه فتح طرفية داخل Odoo أو قاعدة البيانات في البيئات من اللوحة، وأين، ولأي مدة، وكم طرفية في وقت واحد. لا يستطيع المشاهدون ذلك أبدًا",
    },
    shellRecordings: {
      title: "تسجيلات الطرفية",
      text: "تسجيلات مشفّرة لما يُكتب ويظهر في الطرفيات، ولا يشغّلها إلا المسؤولون الأعلون. مدة الاحتفاظ بها والمساحة التي تشغلها",
    },
    profiler: {
      title: "محلل الأداء وتصدير السجل",
      text: "من يمكنه تسجيل ما تقضي فيه عمليات Odoo في البيئة وقتها (تبويب الأدوات)، ولأي مدة، وكم تسجيلًا يُحتفظ به؛ وكم إدخالًا يحمله تصدير سجل التدقيق",
    },
    mailCatcher: {
      title: "ملتقط البريد",
      text: "لا ترسل بيئات التجهيز والتطوير بريدًا حقيقيًا أبدًا: يُلتقط ويظهر في تبويب البريد الخاص بها. مدة الاحتفاظ به وكميته، وهل يمكن للمسؤولين إطلاق نسخة منه",
    },
    productionMail: {
      title: "البريد الصادر للإنتاج",
      text: "هل يظهر في تبويب الإعدادات لبيئة الإنتاج بريدها الصادر ومفتاح مسموح / موقوف، وأي الرسائل المنتظرة يمكن إسقاطها قبل السماح من جديد، ومتى يُنبَّه إلى إيقاف تُرك قائمًا",
    },
    servers: {
      title: "الخوادم",
      text: "اسم هذا الخادم ومنطقته، وكيف تصل وكلاء الخوادم الأخرى إلى اللوحة وترسل تقاريرها وتنتظرها",
    },
    moves: { title: "نقل البيئات", text: "حدود نقل بيئة إلى خادم آخر: تكون البيئة غير متاحة أثناء النقل" },
    help: { title: "المساعدة", text: "إلى أين تأخذ لوحة المساعدة (زر ?) المستخدمين: موقع التوثيق والتواصل مع الدعم" },
    publicAddress: {
      title: "كيف يصل الناس إلى هذا الخادم",
      text: "مباشر: يجيب هذا الخادم بنفسه على المنفذين 80 و443 ويحصل على الشهادات من جهة إصدار الشهادات (موصى به). وكيل: يتولى https وكيلٌ عكسي أو موزّع أحمال خاص بك أمامه. نفق: نفق صادر لخادم لا يمكنه فتح منافذ. يُطبَّق التغيير حين تُعاد تشغيل اللوحة",
    },
    ownDomain: {
      title: "نطاقك الخاص (نفق Cloudflare)",
      text: "النطاق الذي يدار DNS الخاص به في Cloudflare ورمز النفق المسمّى. احفظهما، ثم استخدم «الانتقال إلى نطاقك الخاص» أدناه",
    },
    customDomains: {
      title: "النطاقات المخصصة",
      text: "بيئات تجيب على نطاقات عملائك الخاصة عبر https. ‏acme: يجب أن يكون المنفذان 80 و443 مفتوحين على هذا الخادم، واختياره موافقة على شروط جهة إصدار الشهادات. ‏external: يتولى https الوكيل الخاص بك",
    },
    certificates: {
      title: "الشهادات",
      text: "مصدر الشهادات وموعد تجديدها. ‏staging يعطي شهادات لا تثق بها المتصفحات، للتجربة",
    },
    managedSubdomains: {
      title: "النطاقات الفرعية المُدارة",
      text: "اسم تحت نطاق Sudoo.sh لكل بيئة، في كل الخطط: <branch>.<stage>.<company>.<base>. يتولى Sudoo.sh سجلات DNS الخاصة به، وتحصل هذه اللوحة على شهادته (يجب أن يصل المنفذان 80 و443 إلى هذا الخادم)",
    },
    checks: { title: "الفحوص", text: "كيف يُفحص النطاق قبل طلب شهادته" },
    email: {
      title: "البريد الإلكتروني",
      text: "صندوق البريد الذي يرسل رموز تسجيل الدخول، مثل حساب Gmail بكلمة مرور تطبيق",
    },
    recipients: {
      title: "من يستقبل التنبيهات",
      text: "التنبيهات بالبريد الإلكتروني، عبر إعدادات البريد في تبويب البريد الإلكتروني. ويعرضها الجرس في الأعلى لكل من يُسمح له بقراءة سجل التدقيق",
    },
    superAdminMail: {
      title: "رسائل أخرى للمسؤولين الأعلين",
      text: "إشعارات تصل المسؤولين الأعلين غير التنبيهات، ومفتاح لكل نوع. تخص المسؤولين الأعلين وحدهم: من يستقبل الرسالة نفسها من غيرهم تبقى تصله. أما رسائل تسجيل دخول الشخص نفسه أو عامله الثاني أو كلمة مروره فليست هنا، وتصل صاحبها كما ضُبط في تسجيل الدخول والأمان",
    },
    jobs: { title: "المهام والنسخ الاحتياطية", text: "يُنبَّه بها فور حدوثها، مع الشرح المبسّط ورابط إلى المهمة" },
    instancesServer: {
      title: "البيئات والخادم",
      text: "يُنبَّه بالمشكلات المستمرة بعد عدد دقائقها، ويتبعها إشعار حين تنتهي",
    },
    certificateAlerts: { title: "الشهادات", text: "تعذّر إصدار شهادة نطاق مخصص أو تجديدها، أو ستنتهي قريبًا" },
    keepPolicy: {
      title: "سياسة الاحتفاظ",
      text: "عدد النسخ اليومية والأسبوعية والشهرية التي تحتفظ بها كل بيئة، ومدة حفظ الأنواع الأخرى",
    },
    restoreToNew: {
      title: "الاستعادة إلى بيئة جديدة",
      text: "تذهب النسخة الاحتياطية إلى بيئة جديدة؛ ولا تُمس البيئة التي أُخذت منها",
    },
    projectDeletion: {
      title: "حذف المشاريع",
      text: "هل يمكن حذف مشروع مع بيئاته، ومن يستطيع ذلك",
    },
    pushes: {
      title: "الدفعات التي تصل معًا",
      text: "كم تنتظر الدفعة غيرها، لتصبح عدة دفعات تحديثًا واحدًا",
    },
    deployWindows: {
      title: "نوافذ النشر",
      text: "متى تُطبَّق الدفعات: تحدد المشاريع والمراحل والفروع نوافذها وفترات تجميدها",
    },
    confirmations: {
      title: "التأكيدات",
      text: "الإجراءات الخطرة على البيئة التي تطلب اسمها قبل أن تعمل، وهل تسأل إعادة تشغيل الإنتاج أولًا",
    },
    seamless: {
      title: "التحديثات السلسة",
      text: "التحديثات على محرك Docker: تحديثات الشيفرة فقط تنقل الزوار دون صفحة إعادة تشغيل، والترقيات تُجرَّب على نسخة ثم تُطبَّق بينما يُمهل الزوار لحظة",
    },
    backupSchedule: {
      title: "جدول النسخ الاحتياطي",
      text: "عدد مرات النسخ الاحتياطي التلقائي لكل مرحلة، ووقت نسختها اليومية. يمكن للمشاريع والفروع النسخ أكثر من إعداداتها",
    },
    backupStorage: {
      title: "تخزين النسخ الاحتياطية",
      text: "نسخ من النسخ الاحتياطية على تخزين آخر عبر إضافات الوجهات: مجلد مركّب (NAS)، أو S3 وSFTP وغيرها من السوق. تُشفَّر كل نسخة قبل أن تغادر هذا الخادم ويُتحقق منها بمجموعها الاختباري",
    },
    offsiteStorage: {
      title: "النسخ خارج الخادم",
      text: "تُنسخ النسخ الاحتياطية إلى تخزين بعيد عن هذا الخادم: تخزين متوافق مع S3، أو خادم SFTP، أو مجلد WebDAV، أو Google Drive. تُنسخ كل نسخة احتياطية لبيئة إنتاج ما دام هذا مفعّلًا. يمكنك تغيير التخزين في أي وقت: تبقى النسخ السابقة في مكانها، ومعروضة مع تخزينها. تُخزَّن الأسرار مشفّرة ولا تُعرض أبدًا",
    },
    offsiteS3: {
      title: "تخزين متوافق مع S3",
      text: "Cloudflare R2 أو AWS S3 أو Backblaze B2 أو MinIO أو أي تخزين يدعم واجهة S3",
    },
    offsiteSftp: {
      title: "خادم SFTP",
      text: "خادم تصل إليه عبر SSH. سجّل الدخول بكلمة مرور أو بمفتاح خاص؛ ومفتاح المضيف للخادم مثبّت، فيُرفض الخادم الذي يعرض مفتاحًا آخر",
    },
    offsiteWebdav: {
      title: "مجلد WebDAV",
      text: "مجلد على Nextcloud أو ownCloud أو أي خادم WebDAV. استخدم كلمة مرور تطبيق حين يتيحها الخادم",
    },
    offsiteGdrive: {
      title: "Google Drive",
      text: "مجلد في Google Drive، يُوصل إليه بمفتاح JSON لحساب خدمة أو برمز تحديث OAuth",
    },
    offsiteRules: {
      title: "ما يُنسخ ويُفحص",
      text: "أي النسخ الاحتياطية تُنسخ خارج الخادم، وكم مرة تُنزَّل أحدث نسخة لكل بيئة من جديد وتُفحص",
    },
    offsiteRetention: {
      title: "الاحتفاظ بالنسخ خارج الخادم",
      text: "لكل بيئة، يُحتفظ بأحدث نسخة من كل يوم وكل شهر من الأيام والأشهر الأخيرة. ولا تُحذف أبدًا أحدث نسخة مُتحقَّق منها",
    },
    offsiteAlerts: {
      title: "النسخ خارج الخادم",
      text: "تعذّر نسخ نسخة احتياطية خارج الخادم أو فشل فحص نسخة، أو بقيت بيئة إنتاج دون نسخة ناجحة مدة طويلة",
    },
    howOften: { title: "عدد المرات", text: "يُرسل التنبيه نفسه مرة واحدة في كل فترة هدوء؛ والتكرارات تُعدّ فقط في الجرس" },
    notificationCentre: {
      title: "مركز الإشعارات",
      text: "المدة التي يحتفظ فيها الجرس بعمليات الدفع والبناء والتنبيهات، والحجم الذي قد تأخذه تفضيلات كل شخص",
    },
    codeUpdates: {
      title: "تحديثات الشيفرة",
      text: "كيف تصل الشيفرة الجديدة إلى البيئات: كم مرة يُفحص GitHub، وما الذي يبدأ التحديث أيضًا",
    },
    branchFlows: {
      title: "مسارات الفروع",
      text: "دمج فرع في آخر، وتفريع فرع، وتحويل الإنتاج إلى شيفرة فرع آخر، وتغيير عنوان الإنتاج",
    },
    monitoring: { title: "المراقبة", text: "كم مرة تُقاس الأرقام، وكم تُحفظ، ومن أين يُنزَّل موصل Cloudflare" },
    stayingUp: {
      title: "عند حدوث عطل",
      text: "متى تُوقَف الإضافة التي تتعطل، ومتى يُعاد تشغيل عمل الخلفية الذي فشل، والحدود التي تمنع مهمة عالقة أو قائمة انتظار ممتلئة من تعطيل اللوحة",
    },
  },
  webhook: (n) => `Webhook ${n}`,
  webhookFirst:
    "تنبيهات تُرسل إلى Slack أو Discord أو Teams (عنوان incoming webhook الخاص بها) أو إلى نظامك الخاص (JSON موقّع). عبر https فقط",
  webhookOther: "مكان آخر تُرسل إليه التنبيهات",
  titles: {
    restore_test_every_days: "اختبار استعادة الإنتاج كل (أيام)",
    restore_test_offsite: "اختبار النسخة خارج الخادم أيضًا",
    restore_test_results_kept: "نتائج اختبار الاستعادة المحفوظة",
    restore_preflight: "فحص المساحة قبل الاستعادة",
    restore_space_margin_percent: "مساحة إضافية للاستعادة (%)",
    restore_min_free_memory_mb: "الذاكرة المتاحة اللازمة للاستعادة (ميغابايت)",
    cutover_checklist: "قائمة الانتقال",
    cutover_checklist_steps: "خطوات قائمة الانتقال",
    cutover_checklist_valid_hours: "مدة صلاحية القائمة المحفوظة (ساعات)",
    engine_move_no_answer: "عندما لا يستجيب Odoo بعد النقل",
    frappe_enabled: "عرض ERPNext للبيئات الجديدة",
    odoo_enabled: "عرض Odoo للبيئات الجديدة",
    build_failed_modules_status: "بناء فشلت ترقية بعض وحداته",
    failure_log_lines: "الأسطر المحفوظة مع الفشل",
    install_python_requirements: "تثبيت متطلبات Python عند البناء",
    install_python_requirements_timeout_seconds: "مهلة تثبيتها (ثوانٍ)",
    install_python_requirements_max_mb: "أقصى مساحة لمكتبات البيئة الواحدة (ميغابايت)",
    requirements_pinned_only: "إصدارات محددة فقط",
    requirements_require_hashes: "اشتراط البصمات",
    requirements_allow: "الحزم المسموح بها",
    requirements_deny: "الحزم المرفوضة",
    requirements_protect_system: "حماية مكتبات Odoo نفسها",
    kubernetes_requirements_internet: "Kubernetes: تنزيل مكتبات Python",
    kubernetes_requirements_ports: "Kubernetes: منافذ مكتبات Python",
    kubernetes_requirements_addresses: "Kubernetes: نطاقات عناوين مكتبات Python",
    build_preflight: "فحص المستودع قبل البناء",
    build_preflight_pinned: "فحص إيداعات الوحدات الفرعية المثبّتة أيضًا",
    build_preflight_timeout_seconds: "مهلة كل فحص (ثوانٍ)",
    create_access_check: "التحقق من الوصول إلى الشيفرة قبل الإنشاء",
    create_access_check_cache_seconds: "مدة تذكّر نتيجة التحقق من الوصول إلى الشيفرة (ثوانٍ)",
    create_repository_check: "سؤال المستودع أولًا",
    create_repository_check_seconds: "أطول انتظار لهذه الإجابة (ثوانٍ)",
    errors_technical_details: "التفاصيل التقنية تحت رسائل الخطأ",
    git_max_parallel: "عمليات git في الوقت نفسه",
    instance_owner_change: "من يمكنه تغيير مالك النسخة",
    project_handoff_export: "حزم التسليم",
    project_transfer: "تسليم المشاريع",
    full_export: "التصدير الكامل",
    plan_end_notice_days: "التنبيه قبل انتهاء الخطة (أيام)",
    mail_inbound_test: "رسائل واردة تجريبية",
    mail_inbound_domain: "نطاق العناوين الواردة التجريبية",
    mail_status_production: "حالة بريد الإنتاج",
    mail_status_days: "الأيام التي تحسبها حالة البريد",
    mail_daily_limit: "عدد الرسائل التي يمكن للإنتاج إرسالها يوميًا",
    support_contact: "جهة الدعم",
    support_bundle_email: "عنوان فريق الدعم للحزم",
    support_bundle_log_lines: "أسطر السجل التي قد تتضمنها حزمة الدعم",
    server_monthly_cost: "تكلفة الخادم شهريًا",
    cost_currency: "عملة عرض التكلفة",
    cost_per_environment: "تكلفة البيئة الواحدة شهريًا في مكان آخر",
    licence_required_version: "إصدار الترخيص المطلوب",
    link_deadline_days: "أيام الربط بـ Sudoo.sh",
    require_second_factor: "عامل التحقق الثاني مطلوب من",
    session_idle_minutes: "تسجيل الخروج بعد عدم النشاط، بالدقائق",
    session_max_hours: "أطول جلسة، بالساعات",
    super_admin_requires_authenticator: "على المسؤولين الأعلين استخدام تطبيق المصادقة",
    totp_clock_window_steps: "تسامح ساعة رمز تطبيق المصادقة",
    confirm_window_minutes: "مدة صلاحية تأكيد الهوية، بالدقائق",
    open_odoo_default_user: "مستخدم أودو الافتراضي",
    open_odoo_confirm_non_production: "تأكيد الهوية في التطوير والتجهيز",
    open_production_confirmation: "التأكيد في الإنتاج",
    open_production_confirmation_locked: "اقفل تأكيد الإنتاج",
    submodules_of_other_projects: "السماح بمستودع أي مشروع كوحدة فرعية",
    confirm_idle_minutes: "ينتهي تأكيد الهوية عند الغياب، بالدقائق",
    sign_in_pending_seconds: "مدة انتظار الخطوة الثانية من تسجيل الدخول، بالثواني",
    sign_in_code_max_failures: "رموز الدخول الخاطئة قبل الانتظار",
    sign_in_code_window_minutes: "مدة احتساب رموز الدخول الخاطئة، بالدقائق",
    sign_in_confirms: "تسجيل الدخول يُحتسب تأكيدًا للهوية",
    mail_from: "المرسل",
    smtp_host: "خادم البريد",
    smtp_port: "المنفذ",
    smtp_security: "التشفير",
    smtp_username: "اسم المستخدم",
    smtp_password: "كلمة المرور",
    mail_templates_dir: "مجلد إطار البريد الخاص (layout.html)",
    sign_in_email: "راسل الناس عند كل تسجيل دخول",
    sign_in_email_opt_out: "يمكن للناس إيقافه لأنفسهم",
    sign_in_email_when: "متى يُرسل بريد تسجيل الدخول",
    sign_in_known_devices: "الأجهزة المحفوظة لكل حساب",
    device_cookie_days: "أيام احتفاظ المتصفح بكوكي الجهاز",
    sign_in_methods: "طرق تسجيل دخول الحسابات",
    client_sign_in_methods: "طرق تسجيل دخول حسابات العملاء",
    email_code_sign_in: "اعرض رمزًا بالبريد الإلكتروني",
    email_code_sends_per_hour: "الرموز التي يطلبها عنوان واحد في الساعة",
    email_code_sends_per_hour_per_account: "الرموز التي يُرسَل منها لحساب واحد في الساعة",
    github_sign_in: "اعرض المتابعة باستخدام GitHub",
    github_sign_in_orgs: "مؤسسات GitHub المسموح لها بتسجيل الدخول",
    github_sign_in_role: "دور الحساب الجديد من تلك المؤسسات",
    github_sign_in_skips_second_factor: "اقبل المصادقة الثنائية في GitHub",
    github_access_from_repositories: "الوصول إلى المشروع يتبع صلاحيات المستودع",
    github_access_check_minutes: "أعد قراءة صلاحيات المستودعات كل (دقيقة)",
    github_read_role: "الدور الذي تمنحه صلاحية القراءة من GitHub في المشاريع الجديدة",
    project_access_model: "نموذج الوصول للمشاريع الجديدة",
    access_emails: "راسل الناس بشأن وصولهم إلى المشاريع",
    role_change_emails: "راسل الناس حين يتغيّر دورهم في اللوحة",
    access_requests: "اسمح بطلبات الوصول المؤقت",
    access_request_max_hours: "أطول وصول مؤقت (ساعات)",
    access_review: "أرسل مراجعات الوصول إلى مديري المشاريع",
    access_review_days: "الأيام بين مراجعتين للوصول",
    recovery_codes_count: "رموز الاسترداد لكل حساب",
    passkeys: "مفاتيح المرور",
    passkeys_max_per_account: "مفاتيح المرور لكل حساب",
    invitation_hours: "مدة عمل رابط الدعوة بالساعات",
    invitation_password_fallback: "تحديد كلمة مرور بدل الدعوة",
    invitations_per_hour: "الدعوات لكل مسؤول في الساعة",
    access_request_domains: "النطاقات التي يحق لها طلب حساب",
    sub_address_policy: "العناوين الفرعية للبريد الإلكتروني",
    sub_address_domains: "النطاقات التي تسري عليها قاعدة العناوين الفرعية",
    sub_address_separators: "الأحرف التي يبدأ بها الوسم",
    rate_limit_reads_per_minute: "طلبات القراءة في الدقيقة",
    rate_limit_changes_per_minute: "طلبات التغيير في الدقيقة",
    max_concurrent_requests: "الطلبات التي تُعالَج في وقت واحد",
    request_queue_seconds: "الثواني التي ينتظر فيها الطلب دوره",
    ask_ai_enabled: "تفعيل «اسأل الذكاء الاصطناعي»",
    ask_ai_who: "من يمكنه السؤال",
    ask_ai_questions_per_month: "الأسئلة في الشهر",
    ask_ai_tokens_per_month: "الميزانية الشهرية (بالرموز)",
    ask_ai_tokens_per_question: "الرموز لكل سؤال",
    ask_ai_seconds: "أطول سؤال (بالثواني)",
    ask_ai_requests: "الطلبات إلى المزوّد لكل سؤال",
    ask_ai_file_calls: "مرات قراءة الملفات لكل سؤال",
    ask_ai_per_person_hour: "الأسئلة لكل شخص في الساعة",
    ask_ai_running: "الأسئلة في وقت واحد",
    ask_ai_log_lines: "أسطر السجل المرسلة",
    ask_ai_keep_days: "الاحتفاظ بالإجابات (بالأيام)",
    plugin_http_timeout_seconds: "أطول طلب خارجي (بالثواني)",
    plugin_http_request_kb: "أكبر طلب خارجي (كيلوبايت)",
    plugin_http_answer_kb: "أكبر إجابة (كيلوبايت)",
    mcp_enabled: "السماح بـ MCP",
    mcp_plugin: "الإضافة التي تجيب",
    mcp_requests_per_minute: "الطلبات في الدقيقة لكل رمز",
    mcp_stream_seconds: "أطول إجابة متدفقة (بالثواني)",
    mcp_max_streams: "الإجابات المتدفقة المفتوحة معًا",
    plugin_log_lines: "أسطر السجل لكل طلب",
    plugin_wait_seconds: "أطول انتظار لمهمة (بالثواني)",
    support_access: "وصول الدعم",
    support_access_max_hours: "أطول مدة لوصول الدعم (بالساعات)",
    share_topology_with_sudoo: "شارك البنية مع Sudoo.sh",
    topology_include_names: "أرسل الأسماء الحقيقية",
    topology_interval_seconds: "الثواني بين لقطتين",
    portal_domain: "عنوان بوابة العملاء",
    portal_name: "اسم شركتك في البوابة",
    client_open_hours: 'خيارات "افتح لمدة" (بالساعات)',
    client_open_max_hours: "أطول مدة فتح للعميل (بالساعات)",
    client_closing: "يجوز للعميل إغلاق مشروع أو فرع",
    project_locks: "يجوز للعميل قفل مشروع كامل",
    branch_locks: "يجوز للعميل قفل فرع",
    closed_projects_shut: "المشروع المغلق مُغلق على من لم يسمح له العميل",
    closed_shut_super_admin: "أغلق المشاريع المغلقة على المشرفين الأعلى أيضًا",
    lock_reason_min: "أقل عدد أحرف لسبب القفل",
    client_request_hours: "الساعات التي يطلبها طلب الوصول",
    client_request_max_hours: "أطول طلب وصول (بالساعات)",
    client_request_expire_hours: "تنتهي مهلة الطلبات غير المجاب عنها بعد (ساعات)",
    client_emergency_access: "الوصول الطارئ مسموح للعملاء الجدد",
    client_emergency_minutes: "مدة الوصول الطارئ (بالدقائق)",
    client_confirmations: "يؤكّد العملاء التغييرات بالبريد",
    client_confirm_minutes: "مدة صلاحية رابط التأكيد ورمزه (بالدقائق)",
    maintenance_default_window: "نافذة الصيانة الافتراضية",
    maintenance_default_days: "أيام النافذة الافتراضية",
    maintenance_tonight_time: 'يبدأ خيار "الليلة" في',
    maintenance_weekend_day: 'يوم خيار "عطلة نهاية الأسبوع"',
    maintenance_choose_hours: "مهلة اختيار الموعد (بالساعات)",
    maintenance_cutoff_hours: "تُطبَّق النافذة الافتراضية قبل الموعد الأقصى بـ (ساعات)",
    maintenance_lead_minutes: "أقرب بداية (بالدقائق من الآن)",
    maintenance_reminder_hours: "التذكيرات قبل البداية (بالساعات)",
    maintenance_remind_clients: "راسل عملاء المشاريع المعنية",
    maintenance_client_choice: "يمكن للعملاء اختيار الموعد",
    maintenance_backup_first: "انسخ احتياطيًا قبل تحديث Odoo",
    maintenance_update_wait_hours: "مدة انتظار تحديث اللوحة للإصدار الجديد (بالساعات)",
    update_release_source: "البحث عن إصدارات جديدة للوحة",
    update_release_repo: "إصدارات المستودع",
    update_auto_rule: "القاعدة الدائمة للتحديثات الفرعية والإصلاحية",
    update_auto_major: "تشغيل التحديثات الرئيسية دون مسؤول أعلى",
    sales_lease_grace_hours: "يستمر البيع دون العقد (ساعات)",
    sales_company_heads_max: "رؤساء الشركة لكل مشروع (على الأكثر)",
    subscription_retention_days: "إعادة التفعيل ممكنة لمدة (أيام بعد النهاية)",
    mail_arabic_digits: "أرقام هندية في الرسائل العربية",
    orders_separate_approvers: "يوافق الشخص الواحد على مرحلة واحدة فقط",
    orders_install_on_approval: "التثبيت فور موافقة المرحلة الأخيرة",
    demo_minutes: "مدة العرض (دقائق)",
    demo_slot_minutes: "شبكة أوقات العروض (دقائق)",
    demo_days_ahead: "الحجز حتى (أيام مقدمًا)",
    demo_reminder_hours: "التذكيرات قبل العرض (ساعات)",
    demo_working_hours: "ساعات العمل الافتراضية",
    demo_instance_days: "حذف بيئة العرض بعد (أيام)",
    demo_sources: "مصدر أودو لبيئة العرض",
    demo_ready_email: "بريد «عرضك جاهز»",
    sales_trial_days: "مدة التجربة المجانية (أيام)",
    subscription_reminder_days: "التذكيرات قبل النهاية (أيام)",
    subscription_daily_reminders: "ثم تذكير كل يوم",
    subscription_end_action: "عند النهاية",
    subscription_check_minutes: "البحث عن التذكيرات والنهايات كل (دقائق)",
    suggestions_enabled: "لوحة الاقتراحات",
    shell_enabled: "الطرفيات في اللوحة",
    profiler_enabled: "محلل أداء الشيفرة",
    profiler_roles: "من يمكنه تسجيل تحليل الأداء",
    profiler_production: "تحليل أداء بيئات الإنتاج",
    profiler_max_minutes: "أطول تسجيل بالدقائق",
    profiler_keep: "التسجيلات المحفوظة لكل بيئة",
    profiler_rate: "العيّنات في الثانية",
    profiler_image: "حزمة محلل الأداء",
    audit_export_max_rows: "أقصى عدد إدخالات في تصدير السجل",
    shell_roles: "من يمكنه فتح طرفية",
    shell_production: "الطرفيات في بيئات الإنتاج",
    shell_psql_roles: "من يمكنه فتح psql",
    shell_psql_production_roles: "من يمكنه فتح psql في الإنتاج",
    shell_root: "طرفيات root للمسؤولين الأعلين",
    shell_pip_protect_system: "pip في الطرفية: حماية مكتبات Odoo نفسها",
    shell_requires_2fa: "الطرفيات تتطلب عاملًا ثانيًا",
    shell_idle_minutes: "الإغلاق بعد دقائق دون كتابة",
    shell_max_minutes: "أطول مدة للطرفية، بالدقائق",
    shell_max_per_user: "الطرفيات المفتوحة لكل شخص",
    shell_max_per_instance: "الطرفيات المفتوحة لكل بيئة",
    shell_ticket_seconds: "صلاحية تذكرة الاتصال، بالثواني",
    shell_recording: "تسجيل الطرفيات",
    shell_recording_days: "مدة الاحتفاظ بالتسجيلات وقائمة الطرفيات، بالأيام",
    shell_recording_max_mb: "أكبر حجم لتسجيل طرفية واحدة، بالميغابايت",
    shell_recordings_total_mb: "المساحة لكل التسجيلات، بالميغابايت",
    mail_catcher_retention_days: "مدة حفظ البريد الملتقط، بالأيام",
    mail_catcher_max_messages: "عدد الرسائل المحفوظة لكل بيئة",
    mail_catcher_max_mb: "المساحة لكل بيئة، بالميغابايت",
    mail_catcher_max_message_mb: "أكبر رسالة، بالميغابايت",
    mail_catcher_release: "يمكن للمسؤولين إطلاق نسخة",
    production_mail_switch: "إظهار مفتاح البريد الصادر للإنتاج",
    production_mail_stale_hours: "الرسائل المنتظرة القديمة، بالساعات",
    production_mail_block_alert_hours: "التنبيه بعد إيقاف مدته، بالساعات",
    kubernetes_mail_egress: "البريد من بيئات Kubernetes",
    server_name: "اسم هذا الخادم",
    server_region: "منطقة هذا الخادم",
    servers_panel_url: "العنوان للخوادم الأخرى",
    servers_join_code_minutes: "صلاحية رمز الانضمام (دقائق)",
    servers_heartbeat_seconds: "التقرير كل (ثوانٍ)",
    servers_offline_seconds: "غير متصل بعد (ثوانٍ)",
    servers_request_seconds: "انتظار الرد (ثوانٍ)",
    servers_wait_minutes: "انتظار المهام للوحة (دقائق)",
    servers_package_retry_times: "إعادة محاولات تنزيل الحزمة بعد الفشل",
    servers_package_retry_seconds: "المهلة الأولى قبل إعادة المحاولة (ثوانٍ)",
    servers_package_retry_max_minutes: "أطول مهلة بين المحاولات (دقائق)",
    servers_instances_kept: "البيئات المحفوظة لكل خادم",
    servers_report_kb: "أكبر تقرير لبيئة أو مهمة (كيلوبايت)",
    servers_log_entries_per_day: "إدخالات السجل لكل خادم في اليوم",
    move_max_backup_gb: "أكبر نسخة احتياطية تُنقل (غيغابايت)",
    move_chunk_mb: "النسخ على أجزاء بحجم (ميغابايت)",
    move_at_once: "عمليات النقل في وقت واحد",
    move_health_seconds: "مهلة الاستجابة بعد النقل (ثوانٍ)",
    docs_url: "موقع التوثيق",
    support_url: "عنوان الدعم",
    hub_support_url: "مكتب مساعدة Sudoo.sh",
    plan_pricing_url: "صفحة الخطط والأسعار",
    plan_account_url: "موقع حساب Sudoo.sh",
    max_instances: "البيئات على هذا الخادم",
    max_instances_per_user: "البيئات لكل شخص",
    create_cooldown_minutes: "الدقائق بين عمليتي إنشاء",
    max_initial_modules: "أقصى عدد من الوحدات يُختار لبيئة جديدة",
    capacity_reserve_mb: "الذاكرة المحجوزة للنظام، MB",
    capacity_reserve_percent: "الذاكرة المحجوزة للنظام، %",
    capacity_instance_memory_mb: "ذاكرة البيئة إلى أن تُقاس، MB",
    capacity_warning_percent: "التنبيه ابتداءً من استخدام ذاكرة الخادم، %",
    resources_max_odoo_workers: "العمّال، حد أقصى",
    resources_max_odoo_cron_threads: "عمّال المهام المجدولة، حد أقصى",
    resources_max_odoo_limit_request: "الحد الأقصى للطلبات لكل عامل",
    resources_max_odoo_limit_memory_soft_mb: "ذاكرة العامل قبل استبداله، حد أقصى، MB",
    resources_max_odoo_limit_memory_hard_mb: "ذاكرة العامل، حد أقصى، MB",
    resources_max_odoo_limit_time_cpu: "وقت المعالج لكل طلب، حد أقصى، ثوانٍ",
    resources_max_odoo_limit_time_real: "مهلة HTTP، حد أقصى، ثوانٍ",
    resources_max_odoo_limit_time_real_cron: "مهلة الإجراءات المجدولة، حد أقصى، ثوانٍ",
    resources_max_odoo_memory_limit: "ذاكرة Odoo، حد أقصى",
    resources_max_odoo_cpu_limit: "أنوية Odoo، حد أقصى",
    resources_max_db_memory_limit: "ذاكرة قاعدة البيانات، حد أقصى",
    resources_max_db_cpu_limit: "أنوية قاعدة البيانات، حد أقصى",
    resources_max_db_max_connections: "اتصالات قاعدة البيانات، حد أقصى",
    resources_computed_limits: "حساب حدود Odoo من العمّال",
    resources_base_memory_mb: "ذاكرة Odoo إلى جانب عمّاله، MB",
    resource_sizes: "أحجام الموارد",
    resources_reservation_check: "رفض التغييرات التي لا يتحملها الخادم",
    capacity_overcommit: "نسبة ذاكرة التجهيز والتطوير المحتسبة",
    right_size_advice: "القول حين لا تناسب الحدود",
    right_size_period_days: "النظر إلى الوراء، بالأيام",
    right_size_min_days: "القياس قبل النصيحة، بالأيام",
    right_size_min_days_production: "قياس الإنتاج قبل النصيحة، بالأيام",
    right_size_measured_percent: "النسبة المقيسة من تلك المدة، %",
    right_size_margin_percent: "متسع فوق الذروة، %",
    right_size_margin_percent_production: "متسع فوق الذروة في الإنتاج، %",
    right_size_nearly_full_percent: "يكاد يُبلغ ابتداءً من، %",
    right_size_saving_percent: "النصح بالخفض ابتداءً من توفير، %",
    right_size_min_db_memory_mb: "ذاكرة قاعدة البيانات، حد أدنى، MB",
    right_size_min_odoo_cores: "أنوية Odoo، حد أدنى",
    right_size_min_db_cores: "أنوية قاعدة البيانات، حد أدنى",
    storage_measure_minutes: "قياس التخزين كل، دقائق",
    storage_quota_gb_production: "حصة تخزين الإنتاج، GB",
    storage_quota_gb_staging: "حصة تخزين التجهيز، GB",
    storage_quota_gb_development: "حصة تخزين التطوير، GB",
    storage_warning_percent: "قريبة من الحصة ابتداءً من، %",
    alert_storage: "تخزين قريب من حصته أو متجاوز لها",
    max_running_instances: "أقصى عدد للبيئات العاملة",
    max_running_non_production_per_user: "أقصى عدد للبيئات العاملة لكل شخص (دون الإنتاج)",
    slot_store_wait_seconds: "ثواني الانتظار عند تسجيل بيئة قيد التشغيل",
    capacity_queue: "الانتظار عند امتلاء السعة بدل الرفض",
    gateway_max_upload_mb: "أكبر رفع، MB",
    gateway_idle_timeout_seconds: "التخلي عن رفع صامت بعد، بالثواني",
    gateway_websocket_max_message_mb: "أكبر رسالة WebSocket، MB",
    access_rules_beta: "قواعد الوصول إلى الإنتاج (تجريبي)",
    access_rules_geo_missing: "بلا قاعدة بيانات الدول",
    access_rules_geo_download: "نزّل قاعدة بيانات الدول كل شهر",
    access_rules_geo_url: "عنوان قاعدة بيانات الدول",
    access_rules_geo_max_age_days: "تُعدّ قاعدة بيانات الدول قديمة بعد (يومًا)",
    access_rules_pass_hours: "مدة تصريح اللوحة، بالساعات",
    access_rules_max_used_passes: "أقصى عدد للتصاريح المستعملة المحفوظة",
    access_rules_show_ip: "اعرض للزوار عناوينهم عند الحجب",
    access_rules_contact: "سطر التواصل في صفحة الحجب",
    premium_auto_install: "ثبّت الميزات المتقدمة تلقائيًا",
    premium_check_hours: "ابحث عن إصدارات أحدث كل، بالساعات",
    premium_retry_minutes: "اسأل مجددًا بعد فحص فاشل، بالدقائق",
    premium_watch_minutes: "فحص السلامة كل، بالدقائق",
    premium_binding_renew_days: "جدّد الربط قبل انتهائه بهذا العدد من الأيام",
    premium_max_package_mb: "أكبر حزمة متقدمة، بالميغابايت",
    public_ipv4: "عنوان IPv4 العام",
    public_ipv6: "عنوان IPv6 العام",
    auto_pause: "الإيقاف المؤقت عند الخمول",
    idle_hours: "الإيقاف المؤقت بعد ساعات دون زيارات",
    forgotten_pause_minutes: "إيقاف البيئة المتوقفة مؤقتًا بعد، بالدقائق",
    auto_update: "جلب الشيفرة الجديدة تلقائيًا",
    auto_upgrade: "ترقية الوحدات المتغيّرة",
    delete_after_days: "مدة البقاء الافتراضية، بالأيام",
    max_production_instances: "أقصى عدد لبيئات الإنتاج",
    production_auto_update: "الإنتاج يجلب الشيفرة الجديدة تلقائيًا",
    staging_mask_rules_max: "الحد الأقصى لقواعد الإخفاء لكل مشروع",
    staging_mask_personal_data: "إخفاء البيانات الشخصية في نسخ التجهيز والتطوير",
    staging_delete_after_days: "مدة بقاء التجهيز الافتراضية، بالأيام",
    expiry_extend_max_days: "أطول تمديد، بالأيام",
    expiry_extend_max_count: "عدد التمديدات المسموحة",
    expiry_extend_presets: "قائمة التمديد، بالأيام",
    deleted_history_days: "مدة تذكّر البيئات المحذوفة، بالأيام",
    expiry_card_days: "بطاقة «تنتهي قريباً»، المدة بالأيام",
    expiry_card_rows: "بطاقة «تنتهي قريباً»، عدد الصفوف",
    expiry_warning_days: "التنبيه قبل الانتهاء، بالأيام",
    expiry_grace_days: "أيام التوقف قبل الحذف",
    project_production_branches: "فروع الإنتاج لكل مشروع",
    project_builds_kept: "الأبنية المحفوظة لكل فرع",
    project_auto_development: "تحصل الفروع الجديدة على بيئة تطوير",
    project_max_auto_development: "بيئات التطوير المنشأة بهذه الطريقة، لكل مشروع",
    project_new_branch_version: "إصدار Odoo للفروع الجديدة",
    project_version_from_branch_name: "استخدام الإصدار الوارد في اسم الفرع",
    project_new_branch_commit_tries: "المحاولات ما دام الفرع الجديد غير ظاهر في GitHub",
    project_new_branch_commit_wait_seconds: "أول انتظار بين هذه المحاولات (ثوانٍ)",
    project_development_demo_data: "تبدأ بيئات التطوير ببيانات تجريبية",
    project_staging_on_push: "الدفع إلى فرع تجهيز",
    project_odoo_auto_update: "المشاريع الجديدة: إبقاء Odoo محدّثًا تلقائيًا",
    project_branch_deleted: "فرع حُذف في GitHub",
    project_upgrade_test_on_push: "الدفع إلى فرع الترقية يعيد اختبار الترقية",
    project_development_on_new_commit: "إيداع جديد في فرع تطوير",
    project_module_install: "وحدات قاعدة بيانات التطوير الجديدة",
    project_modules: "الوحدات المراد تثبيتها (للقائمة)",
    project_submodule_modules: "وحدات الوحدات الفرعية في قاعدة بيانات جديدة",
    project_submodule_paths: "مجلدات الوحدات الفرعية (للوحدات الفرعية المختارة)",
    project_test_suite: "اختبارات أبنية التطوير",
    project_test_tags: "وسوم الاختبار (للاختبارات المخصّصة)",
    project_staging_tests: "تشغّل أبنية التجهيز الاختبارات أيضًا",
    project_test_timeout_minutes: "أطول مدة لتشغيل الاختبارات، بالدقائق",
    build_fix_pull_requests: "فتح الإصلاحات كطلبات سحب",
    build_fix_suggestions: "اقتراح إصلاح البناء الفاشل",
    checks_enabled: "تشغيل فحوص الشيفرة بعد كل بناء",
    checks_default: "الفحوص المفعّلة افتراضيًا",
    checks_locked: "فحوص لا يمكن للمشاريع إيقافها",
    checks_stages: "المراحل التي تشغّل الفحوص",
    checks_for_maintainers: "يمكن للمشرفين تغيير فحوص المشروع",
    checks_image: "صورة الفحوص",
    checks_tool_versions: "إصدارات الأدوات",
    checks_black_targets: "إصدار Black المستهدف لكل سلسلة أودو",
    checks_pylint_enable: "رسائل pylint المفعّلة",
    checks_custom: "فحوص الخادم الخاصة",
    checks_cpus: "المعالجات لكل فحص",
    checks_memory_mb: "ذاكرة كل فحص، بالميغابايت",
    checks_pids: "العمليات لكل فحص",
    checks_tmp_mb: "المساحة المؤقتة لكل فحص، بالميغابايت",
    check_timeout_minutes: "أطول مدة للفحص، بالدقائق",
    checks_tests_timeout_minutes: "أطول مدة لفحص اختبارات أودو، بالدقائق",
    checks_output_kb: "المخرجات المحفوظة لكل فحص، بالكيلوبايت",
    checks_parallel: "الأبنية التي تُفحص في الوقت نفسه",
    checks_replace_older: "بناء أحدث يحل محل فحوص الأبنية الأقدم",
    checks_fetch_network: "السماح لفحوص المستودع بتنزيل خطافاتها",
    project_commit_statuses: "عرض نتائج الأبنية في GitHub كحالات للإيداعات",
    project_email_pusher: "مراسلة من دفع الإيداع بالبريد حين يفشل النشر",
    project_promotion_backup_hours: "أحدث نسخة احتياطية للإنتاج قبل الترقية، بالساعات",
    project_promotion_blocks: "توقف بنود القائمة الحمراء الترقية",
    project_pr_previews: "معاينات طلبات الدمج",
    project_pr_preview_limit: "معاينات طلبات الدمج لكل مشروع",
    project_pr_previews_forks: "معاينات طلبات الدمج القادمة من النسخ المتفرعة",
    project_pr_previews_forks_access: "معاينات النسخ المتفرعة تستخدم صلاحية اللوحة",
    project_fork_repositories: "مستودعات أخرى لنسخ متفرعة",
    project_guard_checks: "حارس المستودع: فحوصات CI مفعّلة افتراضيًا",
    project_guard_strictness: "حارس المستودع: صرامة الفحوصات",
    project_guard_production_approvals: "حارس المستودع: الموافقات للإنتاج",
    project_guard_staging_approvals: "حارس المستودع: الموافقات للتجهيز",
    project_guard_linear_history: "حارس المستودع: سجل خطي في الإنتاج",
    project_guard_signed_commits: "حارس المستودع: إيداعات موقّعة في الإنتاج",
    project_guard_protect_github_dir: "حارس المستودع: تغييرات المجلد .github/ تحتاج مراجعة في الإنتاج",
    project_guard_pushers: "حارس المستودع: من يدمج في الإنتاج",
    project_guard_blocks_promotion: "حارس المستودع: الفحوصات الفاشلة توقف الترقية",
    upgrade_methods: "طرق الترقية المسموح بها",
    project_branding_by_clients: "رؤساء الشركة يغيّرون صورة المشروع وغلافه",
    upgrade_service_url: "خدمة الترقية من Odoo",
    openupgrade_repository: "مستودع OpenUpgrade",
    openupgrade_refs: "إيداعات OpenUpgrade",
    openupgrade_lib: "حزمة openupgradelib",
    upgrade_rollback_minutes: "إتاحة الإلغاء لمدة، بالدقائق",
    upgrade_rehearsals_kept: "عدد تجارب الترقية المحفوظة لكل بيئة",
    upgrade_rehearsal_run_tests: "تشغيل اختبارات الوحدات في تجارب الترقية",
    upgrade_rehearsal_keep_days: "حذف بيئات تجربة الترقية بعد، بالأيام",
    upgrade_max_hours: "أطول مدة للترقية، بالساعات",
    staging_daily_backups: "نسخ احتياطية يومية لبيئات التجهيز",
    odoo_admin_password: "كلمة مرور admin في Odoo",
    odoo_versions: "الإصدارات المعروضة",
    odoo_min_version: "أقدم إصدار معروض",
    prepull_images: "تنزيل Odoo مسبقًا",
    odoo_image_check_hours: "البحث عن Odoo أحدث كل، ساعات",
    odoo_auto_update: "تحديثات Odoo التلقائية",
    odoo_auto_update_production: "الإنتاج يتبع الخادم أيضًا",
    odoo_image: "مصدر تنزيل Odoo",
    postgres_image: "مصدر تنزيل PostgreSQL",
    container_pids_limit: "أقصى عدد للعمليات في Odoo أو قاعدة بياناته",
    container_log_max_size: "حجم ملف السجل قبل تدويره",
    container_log_max_files: "ملفات السجل المدوَّرة المحفوظة",
    drift_action: "عند التغيير خارج اللوحة",
    drift_restore_parallel: "الاستعادات في الوقت نفسه",
    drift_restore_retry_minutes: "إعادة محاولة الاستعادة بعد (دقائق)",
    enterprise_path: "المجلد",
    enterprise_git_url: "مستودع Git",
    enterprise_git_branch: "فرع الإصدار",
    enterprise_marker: "الوحدة التي تثبت وجود الإضافات",
    daily_backups: "النسخ الاحتياطية اليومية",
    daily_backup_time: "وقت النسخ الاحتياطي اليومي",
    backup_schedule_production: "النسخ الاحتياطي للإنتاج",
    backup_schedule_staging: "النسخ الاحتياطي للتجهيز",
    backup_schedule_development: "النسخ الاحتياطي للتطوير",
    backup_time_production: "وقت النسخة اليومية للإنتاج",
    backup_time_staging: "وقت النسخة اليومية للتجهيز",
    backup_time_development: "وقت النسخة اليومية للتطوير",
    backup_keep_hourly: "النسخ كل ساعة المحتفظ بها",
    backup_delete_protect_hours: "حماية النسخ الجديدة من الحذف، بالساعات",
    backups_keep_before_update: "نسخ ما قبل التحديث المحتفظ بها",
    backup_storage: "الوجهات",
    backup_storage_local_path: "المجلد المركّب",
    backup_storage_encrypt: "شفّر النسخ",
    backup_storage_bandwidth_kbps: "حد السرعة، كيلوبايت/ث",
    backup_storage_kinds: "النسخ التي تُنسخ",
    backup_storage_keep_days: "مدة حفظ النسخ، بالأيام",
    timezone: "المنطقة الزمنية",
    rollback_hours: "إتاحة التراجع لمدة، بالساعات",
    import_max_gb: "أكبر استيراد لقاعدة بيانات، بالغيغابايت",
    log_download_max_lines: "أقصى عدد للأسطر في تنزيل السجل",
    log_view_lines: "أحدث الأسطر في عرض السجل المباشر",
    log_view_refresh_seconds: "خيارات تحديث السجل المباشر، بالثواني",
    project_delete_with_instances: "حذف مشروع مع بيئاته",
    project_delete_with_instances_role: "من يستطيع حذف مشروع مع بيئاته",
    deploy_windows_enabled: "نوافذ النشر",
    deploy_window_timezone: "المنطقة الزمنية لنوافذ النشر",
    deploy_force_requires_reason: "سبب للتطبيق والنافذة مغلقة",
    deploy_force_roles: "من يستطيع التطبيق والنافذة مغلقة",
    deploy_window_check_seconds: "البحث عن التحديثات المنتظرة كل (ثانية)",
    deploy_windows_apply_to: "التحديثات التي انتظرت في طابور النشر",
    push_settle_seconds: "انتظار دفعات أخرى (ثانية)",
    push_settle_max_seconds: "أقصى انتظار لدفعات أخرى (ثانية)",
    push_settle_stages: "المراحل التي تنتظر دفعاتها",
    push_supersede_running: "المراحل التي تحل فيها دفعة أحدث محل تحديث يعمل",
    push_commits_shown: "الإيداعات المعروضة للتحديث الواحد",
    confirm_by_typing: "اكتب الاسم للتأكيد",
    confirm_by_typing_actions: "الإجراءات التي تطلب الاسم",
    confirm_production_restart: "اسأل قبل إعادة تشغيل الإنتاج",
    restore_to_new_instance: "إتاحة الاستعادة إلى بيئة جديدة",
    recreate_keep_data: "إتاحة إبقاء بيانات بيئة محذوفة كما هي",
    restore_to_new_stages: "الفروع الأخرى المسموح بها، حسب المرحلة",
    restore_to_new_name: "اسم البيئة المستعادة",
    restore_to_new_date_format: "التاريخ في ذلك الاسم",
    backup_retention: "احذف النسخ القديمة حسب سياسة الاحتفاظ",
    backup_keep_daily: "النسخ اليومية المحتفظ بها",
    backup_keep_weekly: "النسخ الأسبوعية المحتفظ بها",
    backup_keep_monthly: "النسخ الشهرية المحتفظ بها",
    backup_keep_week_start: "يبدأ الأسبوع يوم",
    backup_keep_days_production: "مدة حفظ نسخ الأمان للإنتاج، بالأيام",
    backup_keep_days_other: "مدة حفظ نسخ الأمان للبقية، بالأيام",
    backup_keep_manual_days: "مدة حفظ النسخ اليدوية والأخيرة، بالأيام",
    backup_keep_before_upgrade_days: "مدة حفظ النسخ قبل ترقية Odoo، بالأيام",
    safe_updates: "نسخ احتياطي قبل التحديثات، وإرجاع الفاشلة منها",
    update_stop_before_backup: "إيقاف Odoo قبل النسخة الاحتياطية للتحديث",
    update_keep_undone_state: "حفظ ما كُتب بعد تحديث جرى التراجع عنه",
    update_keep_undone_days: "أيام حفظ نسخة التحديث الذي جرى التراجع عنه",
    update_backup_retry_times: "مرات إعادة المحاولة بعد فشل نسخة التحديث",
    update_backup_retry_minutes: "الدقائق قبل أول إعادة محاولة للتحديث",
    seamless_updates_production: "تحديثات الشيفرة فقط، الإنتاج",
    seamless_updates_staging: "تحديثات الشيفرة فقط، التجهيز",
    seamless_updates_development: "تحديثات الشيفرة فقط، التطوير",
    seamless_health_timeout_seconds: "مهلة بدء الشيفرة الجديدة، بالثواني",
    seamless_drain_seconds: "مهلة إكمال الطلبات الجارية، بالثواني",
    seamless_schema_check: "فحص أعمدة قاعدة البيانات قبل التبديل",
    seamless_upgrade_detection: "طريقة الحكم على التغييرات",
    code_check_max_file_kb: "أكبر ملف Python يُقرأ، بالكيلوبايت",
    seamless_backup_code_only: "نسخ احتياطي قبل التحديثات السلسة",
    seamless_keep_previous_hours: "حفظ الشيفرة السابقة للإرجاع، بالساعات",
    project_update_mode: "المشاريع الجديدة: تطبيق تحديثات الشيفرة",
    seamless_upgrade_mode_production: "الترقيات، الإنتاج",
    seamless_upgrade_mode_staging: "الترقيات، التجهيز",
    seamless_upgrade_mode_development: "الترقيات، التطوير",
    seamless_hold_seconds: "إمهال الزوار حتى، بالثواني",
    seamless_long_upgrade_minutes: "الترقية طويلة بعد، بالدقائق",
    seamless_long_upgrade_action_production: "الترقيات الطويلة، الإنتاج",
    seamless_long_upgrade_action_staging: "الترقيات الطويلة، التجهيز",
    seamless_long_upgrade_action_development: "الترقيات الطويلة، التطوير",
    seamless_fast_snapshot: "لقطة سريعة قبل الترقية",
    project_upgrade_mode: "المشاريع الجديدة: تطبيق الترقيات",
    project_long_upgrade_action: "المشاريع الجديدة: الترقيات الطويلة",
    seamless_max_parallel: "التحديثات السلسة في الوقت نفسه",
    seamless_memory_headroom_percent: "الذاكرة التي تبقى حرة، بالنسبة المئوية",
    seamless_when_full_production: "حين يمتلئ الخادم، الإنتاج",
    seamless_when_full_staging: "حين يمتلئ الخادم، التجهيز",
    seamless_when_full_development: "حين يمتلئ الخادم، التطوير",
    seamless_queue_max_wait_minutes: "انتظار المتّسع حتى، بالدقائق",
    project_when_full: "المشاريع الجديدة: حين يمتلئ الخادم",
    poll_minutes: "فحص GitHub كل، بالدقائق",
    poll_with_pushes_minutes: "فحص المستودعات ذات التحديثات الفورية كل، بالدقائق",
    push_message_max_kb: "أكبر رسالة دفع، بالكيلوبايت",
    push_messages_per_minute: "رسائل الدفع في الدقيقة، لكل مستودع",
    push_look_again_seconds: "بعد دفعات كثيرة، انظر من جديد بعد (ثانية)",
    push_look_again_ceiling: "الدفعات فوق الحد: يُفحص منها بحد أقصى (أضعاف الحد)",
    repository_setup_check_seconds: "عند ربط مستودع: انظر في GitHub كل (ثانية)",
    repository_setup_check_minutes: "عند ربط مستودع: توقّف عن النظر بعد (دقيقة)",
    repository_list_wait_seconds: "عند اختيار مستودع: انتظر GitHub حتى (ثانية)",
    repositories_without_project: "من يرى المستودعات التي ليست في أي مشروع",
    branch_merge_review: "مراجعة الدمج",
    branch_merge_pr_by_panel: "اللوحة تفتح طلبات الدمج",
    branch_merge_by_panel: "اللوحة تدمج",
    branch_merge_production_allowed: "يجوز للوحة الدمج في الإنتاج",
    branch_fork_suffix: "ينتهي الاسم المقترح للتفريع بـ",
    branch_production_switch: 'اعرض "استخدم هذا الفرع للإنتاج"',
    branch_production_switch_maintenance: "صفحة الصيانة أثناء تحويل الإنتاج",
    project_address_rename: "اعرض تغيير عنوان الإنتاج",
    old_address_redirect_days: "العنوان القديم يحوّل لمدة، بالأيام",
    address_check_timeout_seconds: "أقصى مدة لكل فحص للعنوان، بالثواني",
    github_webhook_secret: "سرّ webhook في GitHub",
    metrics_interval_seconds: "القياس كل، بالثواني",
    container_list_seconds: "البحث عن حاويات غير معروفة كل، بالثواني",
    metrics_history_days: "حفظ أرقام البيئات، بالأيام",
    metrics_raw_hours: "حفظ كل قياس، بالساعات",
    metrics_five_minute_hours: "حفظ نقاط الدقائق الخمس، بالساعات",
    metrics_write_seconds: "الكتابة على القرص كل، بالثواني",
    plugin_failure_limit: "إيقاف الإضافة بعد عدد من الأعطال المتتالية",
    background_restart_seconds: "أول مهلة قبل إعادة تشغيل عمل الخلفية، بالثواني",
    background_restart_max_seconds: "أطول مهلة قبل إعادة تشغيل عمل الخلفية، بالثواني",
    background_queue_max: "أقصى عدد للتنبيهات والإشعارات المنتظرة",
    job_command_max_hours: "أطول مدة لأمر في مهمة، بالساعات",
    cloudflared_image: "مصدر تنزيل موصل Cloudflare",
    admin_contact_name: "اسم جهة التواصل",
    admin_contact_email: "بريد جهة التواصل",
    admin_contact_phone: "هاتف جهة التواصل",
    brand_color: "لون التمييز",
    default_language: "اللغة الافتراضية",
    tours_enabled: "الجولات الإرشادية",
    ui_customisation: "تخصيص الواجهة",
    ui_customisation_roles: "من يمكنه تخصيص الواجهة",
    ui_customisation_max_kb: "أكبر حجم للتخطيط، بالكيلوبايت",
    ui_customisation_versions: "الإصدارات السابقة المحفوظة",
    ui_customisation_name_max: "أطول اسم جديد، بالأحرف",
    ui_customisation_import_confirm: "تأكيد الهوية قبل الاستيراد",
    panel_text_selection: "تحديد نص الصفحات ونسخه",
    panel_context_menu: "قائمة الزر الأيمن",
    visual_effects: "المؤثرات المرئية",
    visual_effects_default: "تعمل لمن لم يختر",
    visual_effects_strength: "القوة المعتادة بالنسبة المئوية",
    visual_effects_max_particles: "أكثر عدد للجسيمات في النافذة",
    visual_effects_frame_ms: "وقت رسم الإطار الواحد بالمللي ثانية",
    visual_effects_min_fps: "أقل عدد للإطارات في الثانية",
    visual_effects_max_density: "أكثر عدد جسيمات يطلبه المؤثر",
    visual_effects_max_images: "أكثر عدد صور في المؤثر",
    visual_effects_max_image_kb: "أكبر حجم للصورة (كيلوبايت)",
    visual_effects_max_image_px: "أكبر ضلع للصورة (بكسل)",
    visual_effects_play: "اللعب بالثلج",
    visual_effects_max_snow: "أكبر عمق للثلج (بكسل)",
    visual_effects_max_balls: "أكثر عدد لكرات الثلج في النافذة",
    visual_effects_max_grains: "أكثر عدد لحبيبات الثلج المتطايرة",
    colour_plugins: "إضافات الألوان",
    colour_plugins_default: "تعمل لمن لم يختر",
    colour_plugins_dark: "القوة في الوضع الداكن (بالمئة)",
    colour_plugins_light: "القوة في الوضع الفاتح (بالمئة)",
    panel_effects: "مؤثرات الواجهة",
    account_pictures: "صور الملفات الشخصية",
    account_picture_max_kb: "حجم صورة الملف الشخصي (كيلوبايت)",
    account_picture_min_px: "أصغر ضلع لصورة الملف الشخصي (بكسل)",
    account_picture_max_px: "أكبر ضلع لصورة الملف الشخصي (بكسل)",
    overview_recent_activity: "النشاط الأخير في النظرة العامة",
    show_resource_figures: "أرقام استهلاك الموارد للمسؤولين",
    project_pins: "تثبيت المشاريع",
    project_pins_max: "عدد التثبيتات لكل شخص",
    project_tags_max: "عدد الوسوم لكل مشروع",
    project_card_people: "الأشخاص على بطاقة المشروع",
    project_health_dot: "نقطة الحالة الصحية للمشاريع",
    health_cache_minutes: "إعادة قراءة الإجراءات المجدولة بعد، بالدقائق",
    health_history_days: "مدة حفظ سجل الدرجة، بالأيام",
    health_record_minutes: "تسجيل الدرجة كل، بالدقائق",
    health_amber: "الكهرماني من",
    health_green: "الأخضر من",
    health_supported_odoo_versions: "إصدارات Odoo المدعومة",
    health_certificate_days: "أيام الشهادة بالدرجة الكاملة",
    health_growth_percent: "النمو الأسبوعي بالدرجة الكاملة، %",
    health_response_ms: "زمن الاستجابة بالدرجة الكاملة، بالمللي ثانية",
    health_error_percent: "نسبة الأخطاء التي لا تبقى عندها نقاط، %",
    health_restore_test_days: "اختبار الاستعادة بالدرجة الكاملة، بالأيام",
    health_backup_hours: "عمر النسخة الاحتياطية بالدرجة الكاملة، بالساعات",
    health_weight_scheduled_actions: "الوزن: الإجراءات المجدولة الفاشلة",
    health_weight_updates: "الوزن: التحديثات المعلقة",
    health_weight_odoo_version: "الوزن: دعم إصدار Odoo",
    health_weight_certificate: "الوزن: انتهاء الشهادة",
    health_weight_growth: "الوزن: نمو القرص وقاعدة البيانات",
    health_weight_response_time: "الوزن: زمن الاستجابة",
    health_weight_errors: "الوزن: نسبة الأخطاء",
    health_weight_code_checks: "الوزن: فحوص الشيفرة",
    health_weight_restore_test: "الوزن: آخر اختبار استعادة",
    health_weight_backups: "الوزن: آخر نسخة احتياطية",
    health_score: "إظهار درجة صحة المشروع",
    project_quick_actions: "الإجراءات السريعة على بطاقات المشاريع",
    marketplace: "استخدام متجر الإضافات",
    marketplace_recommended_above: "الموصى بها: تظهر عندما يزيد عدد الإضافات على",
    mailer: "مرسل البريد",
    second_factors: "عوامل التحقق الثانية المعروضة",
    update_triggers: "مشغّلات التحديث",
    enterprise_source: "مصدر Enterprise",
    auth: "طريقة المصادقة",
    rate_limiter: "محدّد معدل الطلبات",
    alerts: "إرسال التنبيهات",
    alert_super_admins: "راسل كل مسؤول أعلى",
    super_admin_mail_updates: "إصدار جديد من اللوحة",
    super_admin_mail_plugins: "الإضافات والميزات المدفوعة",
    super_admin_mail_account_requests: "طلب أحدهم حسابًا",
    super_admin_mail_sub_addresses: "حسابان يتشاركان صندوق بريد (أمان)",
    super_admin_mail_access_rules: "تغيّرت قواعد الوصول (أمان)",
    super_admin_mail_maintenance: "الصيانة المخططة",
    super_admin_mail_projects: "ما يصل مسؤولي المشاريع",
    super_admin_mail_demo_requests: "طلب أحدهم عرضًا تجريبيًا",
    alert_emails: "راسل هذه العناوين أيضًا",
    alert_job_failed: "فشلت مهمة",
    alert_update_failed: "فشل تحديث وأُرجع",
    alert_backup_failed: "فشلت نسخة احتياطية",
    alert_drift: "تغيير خارج اللوحة",
    alert_instance_down: "بيئة متوقفة عن العمل",
    alert_instance_down_minutes: "متوقفة لمدة، بالدقائق",
    alert_wait_for_modules: "انتظر ما دام أودو يثبّت الوحدات",
    stall_watch: "التمييز بين المشغول والعالق",
    stall_minutes: "تُعدّ عالقة بعد، بالدقائق",
    stall_cpu_percent: "تُعدّ عاملة فوق، % من النواة",
    stall_long_minutes: "عمل طويل جدًا بعد، بالدقائق",
    stall_page_seconds: "صفحة للزوار بعد، بالثواني",
    stall_ask_where: "البحث عن الموضع في الشيفرة",
    stall_end_program_minutes: "إنهاء برنامج عالق تلقائيًا بعد، بالدقائق",
    install_modules_max_minutes: "أطول تثبيت للوحدات، بالدقائق",
    install_modules_quiet_minutes: "إنهاء تثبيت ساكن بعد، بالدقائق",
    alert_public_link: "لا يوجد رابط عام",
    alert_public_link_minutes: "دون رابط لمدة، بالدقائق",
    alert_memory: "ذاكرة مرتفعة (حسب تنبيه السعة)",
    alert_memory_minutes: "ذاكرة مرتفعة لمدة، بالدقائق",
    alert_disk: "القرص ممتلئ تقريبًا",
    alert_disk_free_percent: "التنبيه تحت، % مساحة حرة",
    alert_recovery: "الإبلاغ حين تنتهي المشكلة",
    alert_certificate: "تعذّر إصدار شهادة أو تجديدها",
    alert_certificate_days: "تنتهي قريبًا ابتداءً من، أيام قبلها",
    offsite_backups: "انسخ النسخ الاحتياطية خارج الخادم",
    offsite_endpoint: "عنوان التخزين (واجهة S3)",
    offsite_region: "المنطقة",
    offsite_bucket: "الحاوية (Bucket)",
    offsite_prefix: "المجلد داخل الحاوية",
    offsite_addressing: "طريقة عنونة الحاوية",
    offsite_access_key_id: "معرّف مفتاح الوصول",
    offsite_secret_access_key: "مفتاح الوصول السري",
    offsite_provider: "التخزين",
    offsite_sftp_host: "الخادم",
    offsite_sftp_port: "منفذ SSH",
    offsite_sftp_user: "اسم المستخدم",
    offsite_sftp_password: "كلمة المرور",
    offsite_sftp_private_key: "المفتاح الخاص",
    offsite_sftp_host_key: "مفتاح المضيف للخادم",
    offsite_sftp_path: "المجلد",
    offsite_webdav_url: "عنوان المجلد",
    offsite_webdav_user: "اسم المستخدم",
    offsite_webdav_password: "كلمة المرور",
    offsite_gdrive_folder_id: "معرّف المجلد",
    offsite_gdrive_service_account: "مفتاح حساب الخدمة (JSON)",
    offsite_gdrive_client_id: "معرّف عميل OAuth",
    offsite_gdrive_client_secret: "سرّ عميل OAuth",
    offsite_gdrive_refresh_token: "رمز تحديث OAuth",
    offsite_other_stages: "بيئات التجهيز والتطوير أيضًا",
    offsite_kinds: "أنواع النسخ التي تُنسخ",
    offsite_verify_days: "افحص أحدث نسخة كل، أيام",
    offsite_timeout_seconds: "مهلة الطلب، ثوانٍ",
    offsite_keep_daily_production: "الإنتاج: الأيام المحتفظ بها",
    offsite_keep_monthly_production: "الإنتاج: الأشهر المحتفظ بها",
    offsite_keep_daily_other: "التجهيز والتطوير: الأيام المحتفظ بها",
    offsite_keep_monthly_other: "التجهيز والتطوير: الأشهر المحتفظ بها",
    alert_offsite_failed: "فشلت نسخة خارج الخادم أو فحصها",
    alert_offsite_missing: "إنتاج دون نسخة حديثة خارج الخادم",
    alert_offsite_missing_hours: "دون نسخة مدة، ساعات",
    exposure: "كيف يصل الناس إلى هذا الخادم",
    panel_domain: "اسم اللوحة",
    public_host: "الاسم العام للخادم أو عنوانه",
    panel_managed_name: "اسم اللوحة من Sudoo.sh",
    tunnel_domain: "نطاقك",
    tunnel_token: "رمز النفق",
    custom_domains: "النطاقات المخصصة",
    domain_dns_target: "الاسم العام للخادم (هدف DNS)",
    domains_per_instance: "النطاقات لكل بيئة",
    acme_directory: "جهة إصدار الشهادات",
    acme_email: "بريد التواصل لدى الجهة",
    certificate_renew_days: "التجديد قبل الانتهاء، بالأيام",
    certificate_retry_max_hours: "أطول انتظار بين المحاولات، بالساعات",
    domain_dns_timeout_seconds: "مهلة استعلام DNS، بالثواني",
    domain_http_probe: "الفحص عبر http أولًا",
    managed_subdomains: "النطاقات الفرعية المُدارة",
    managed_subdomain_company: "تسمية الشركة",
    managed_subdomains_check_minutes: "الفحص كل (بالدقائق)",
    domain_http_port: "منفذ http",
    domain_https_port: "منفذ https",
    alert_quiet_minutes: "التنبيه نفسه مرة كل، بالدقائق على الأكثر",
    alert_digest: "رسالة واحدة في اليوم بدلًا من ذلك",
    alert_digest_time: "وقت الرسالة اليومية (HH:MM)",
    alert_webhook_timeout_seconds: "مهلة webhook، بالثواني",
    notifications_keep_days: "الاحتفاظ بالإشعارات، بالأيام",
    notifications_keep_items: "إشعارات الدفع والبناء المحفوظة",
    preferences_max_kb: "تفضيلات كل شخص، بالكيلوبايت",
    search_history_enabled: "سجل البحث",
    search_history_default: "تشغيل سجل البحث افتراضيًا",
    ...webhookTitles("العنوان", "الصيغة", "سرّ التوقيع (json)"),
  },
  choices: {
    cutover_checklist: { off: "متوقفة", offer: "تُعرض ولا شيء ينتظرها", require: "مطلوبة قبل تغيير الإنتاج" },
    build_failed_modules_status: { warning: "تحذير", failed: "بناء فاشل" },
    instance_owner_change: { off: "لا أحد", owner_and_admins: "مالكها ومسؤولو المشروع", admins: "مسؤولو المشروع" },
    subscription_end_action: { uninstall: "إزالة الوحدات المبيعة", pause: "إيقاف البيئة مؤقتًا", both: "كلاهما" },
    default_language: { en: "English", ar: "العربية" },
    require_second_factor: { none: "لا أحد", admins: "المسؤولون الأعلون والمسؤولون", everyone: "الجميع" },
    invitation_password_fallback: {
      no_mail: "فقط ما دام البريد غير مُعدّ",
      always: "مسموح دائمًا",
      never: "أبدًا: بالدعوات فقط",
    },
    smtp_security: { starttls: "STARTTLS (المنفذ 587)", ssl: "SSL (المنفذ 465)", none: "بلا تشفير" },
    engine_move_no_answer: { keep: "تبقى حيث نُقلت، مع تنبيه", undo: "تُعاد إلى حيث كانت" },
    kubernetes_mail_egress: { off: "متوقف: لا يخرج أي بريد", production: "بيئات الإنتاج فقط", all: "كل البيئات" },
    maintenance_weekend_day: {
      mon: "الاثنين",
      tue: "الثلاثاء",
      wed: "الأربعاء",
      thu: "الخميس",
      fri: "الجمعة",
      sat: "السبت",
      sun: "الأحد",
    },
    update_release_source: { off: "متوقف", github: "GitHub (الإصدارات العامة)" },
    update_auto_rule: { off: "متوقف: يبدأ مسؤول أعلى كل تحديث", window: "خطّطه لأقرب نافذة افتراضية" },
    mailer: { smtp: "SMTP", none: "دون بريد" },
    custom_domains: {
      off: "متوقف",
      acme: "مفعّل: هذا الخادم يحصل على الشهادات (المنفذان 80 و443)",
      external: "مفعّل: يتولى https الوكيل الخاص بي",
    },
    exposure: {
      direct: "مباشر: يجيب هذا الخادم على المنفذين 80 و443 (موصى به)",
      proxy: "وكيل: خلف وكيل عكسي أو موزّع أحمال خاص بي",
      tunnel: "نفق: لخادم لا يمكنه فتح منافذ",
      "cloudflare-quick": "نفق (الاسم السابق)",
      "host-ports": "منافذ الخادم (خيار سابق، في ‎.env فقط)",
    },
    drift_action: { restore: "أبلغ عنه واستعد إعدادات اللوحة", warn: "أبلغ عنه فقط" },
    backup_keep_week_start: {
      monday: "الإثنين",
      tuesday: "الثلاثاء",
      wednesday: "الأربعاء",
      thursday: "الخميس",
      friday: "الجمعة",
      saturday: "السبت",
      sunday: "الأحد",
    },
    backup_schedule_production: {
      daily: "يوميًا",
      "12h": "كل 12 ساعة",
      "8h": "كل 8 ساعات",
      "6h": "كل 6 ساعات",
      "4h": "كل 4 ساعات",
      "3h": "كل 3 ساعات",
      "2h": "كل ساعتين",
      "1h": "كل ساعة",
    },
    backup_schedule_staging: {
      daily: "يوميًا",
      "12h": "كل 12 ساعة",
      "8h": "كل 8 ساعات",
      "6h": "كل 6 ساعات",
      "4h": "كل 4 ساعات",
      "3h": "كل 3 ساعات",
      "2h": "كل ساعتين",
      "1h": "كل ساعة",
    },
    backup_schedule_development: {
      daily: "يوميًا",
      "12h": "كل 12 ساعة",
      "8h": "كل 8 ساعات",
      "6h": "كل 6 ساعات",
      "4h": "كل 4 ساعات",
      "3h": "كل 3 ساعات",
      "2h": "كل ساعتين",
      "1h": "كل ساعة",
    },
    sign_in_email_when: { new_device: "فقط من جهاز لم يستخدمه الحساب", every: "عند كل تسجيل دخول" },
    sub_address_policy: {
      allow: "السماح، كأي عنوان",
      flag: "السماح مع تمييز الحساب",
      refuse: "الرفض",
    },
    open_production_confirmation: {
      any_second_factor: "تأكيد الهوية بأي طريقة",
      passkey_only: "تأكيد الهوية بمفتاح المرور",
      off: "لا يُطلب شيء",
    },
    access_rules_geo_missing: {
      open: "اسمح بمرور قواعد الدول (فتح عند الإخفاق)",
      closed: "لا تُدخل أحدًا عبر الدولة (إغلاق عند الإخفاق)",
    },
    project_staging_on_push: { rebuild: "إعادة بنائه من الإنتاج", keep_data: "إبقاء بياناته وأخذ الشيفرة الجديدة" },
    project_new_branch_version: { modules: "الإصدار الذي كُتبت له وحدات الفرع", project: "إصدار المشروع" },
    project_odoo_auto_update: { server: "استخدم إعداد الخادم", on: "تشغيل", off: "إيقاف" },
    seamless_updates_production: { seamless: "سلس: دون صفحة إعادة تشغيل", restart: "إعادة تشغيل" },
    seamless_updates_staging: { seamless: "سلس: دون صفحة إعادة تشغيل", restart: "إعادة تشغيل" },
    seamless_updates_development: { seamless: "سلس: دون صفحة إعادة تشغيل", restart: "إعادة تشغيل" },
    seamless_schema_check: { on: "تشغيل", off: "إيقاف" },
    seamless_upgrade_detection: {
      safe: "آمن: تغييرات النماذج والحقول فقط تحتاج إلى ترقية",
      strict: "صارم: كل تغيير في Python يحتاج إلى ترقية",
    },
    seamless_backup_code_only: { on: "تشغيل", off: "إيقاف" },
    project_update_mode: { server: "استخدم إعداد الخادم", seamless: "سلس", restart: "إعادة تشغيل" },
    seamless_upgrade_mode_production: { rehearse_then_hold: "جرّب ثم أمهِل الزوار", restart: "إعادة تشغيل" },
    seamless_upgrade_mode_staging: { rehearse_then_hold: "جرّب ثم أمهِل الزوار", restart: "إعادة تشغيل" },
    seamless_upgrade_mode_development: { rehearse_then_hold: "جرّب ثم أمهِل الزوار", restart: "إعادة تشغيل" },
    seamless_long_upgrade_action_production: { ask: "اسأل: جاهز للتطبيق", proceed: "تابِع" },
    seamless_long_upgrade_action_staging: { ask: "اسأل: جاهز للتطبيق", proceed: "تابِع" },
    seamless_long_upgrade_action_development: { ask: "اسأل: جاهز للتطبيق", proceed: "تابِع" },
    seamless_fast_snapshot: { on: "تشغيل", off: "إيقاف: النسخة الاحتياطية المعتادة" },
    project_upgrade_mode: {
      server: "استخدم إعداد الخادم",
      rehearse_then_hold: "جرّب ثم أمهِل الزوار",
      restart: "إعادة تشغيل",
    },
    project_long_upgrade_action: { server: "استخدم إعداد الخادم", ask: "اسأل", proceed: "تابِع" },
    seamless_when_full_production: {
      wait: "انتظر المتّسع",
      wait_then_restart: "انتظر ثم أعد التشغيل",
      restart: "أعد التشغيل فورًا",
    },
    seamless_when_full_staging: {
      wait: "انتظر المتّسع",
      wait_then_restart: "انتظر ثم أعد التشغيل",
      restart: "أعد التشغيل فورًا",
    },
    seamless_when_full_development: {
      wait: "انتظر المتّسع",
      wait_then_restart: "انتظر ثم أعد التشغيل",
      restart: "أعد التشغيل فورًا",
    },
    project_when_full: {
      server: "استخدم إعداد الخادم",
      wait: "انتظر المتّسع",
      wait_then_restart: "انتظر ثم أعد التشغيل",
      restart: "أعد التشغيل فورًا",
    },
    deploy_windows_apply_to: { all: "تنتظر نافذة النشر: كل المراحل", production: "تنتظر نافذة النشر: الإنتاج فقط" },
    odoo_auto_update: { off: "إيقاف: التحديث يدويًا", automatic: "تلقائي: كل البيئات", per_project: "يختار كل مشروع" },
    project_branch_deleted: {
      keep: "إبقاء البيئة",
      archive: "نسخها احتياطيًا وإيقاف تشغيلها",
      delete: "نسخها احتياطيًا وحذفها",
    },
    project_development_on_new_commit: {
      update: "تحديث: الشيفرة الجديدة في قاعدة البيانات نفسها",
      new_build: "بناء جديد: قاعدة بيانات جديدة من الصفر",
      nothing: "لا شيء: تسجيل الإيداع فقط",
    },
    project_module_install: {
      repository: "كل وحدات المستودع",
      all: "كل وحدات Odoo ووحدات المستودع (دون اختبارات)",
      list: "الوحدات المذكورة فقط",
      none: "التثبيت الأساسي فقط",
    },
    project_submodule_modules: {
      off: "لا تُثبَّت (وحدات المستودع نفسه فقط)",
      all: "وحدات كل الوحدات الفرعية",
      chosen: "وحدات الوحدات الفرعية المذكورة",
    },
    project_guard_strictness: { relaxed: "متساهلة", standard: "عادية", strict: "صارمة" },
    project_guard_pushers: { roles: "المسؤولون والمشرفون (أدوار GitHub)", anyone: "كل من له صلاحية الكتابة" },
    project_test_suite: { off: "دون اختبارات", selection: "اختبارات الوحدات المثبّتة", custom: "وسوم اختبار مخصّصة" },
    offsite_addressing: {
      path: "مسار: العنوان/الحاوية/الملف (R2 وB2 وMinIO وS3)",
      virtual: "مضيف افتراضي: الحاوية.العنوان/الملف",
    },
    offsite_provider: {
      s3: "تخزين متوافق مع S3",
      sftp: "خادم SFTP",
      webdav: "مجلد WebDAV",
      gdrive: "Google Drive",
    },
    enterprise_source: { folder: "مجلد", git: "مستودع Git", none: "لا شيء (Community فقط)" },
    ask_ai_who: {
      developers: "المطوّرون ومن فوقهم",
      maintainers: "مشرفو الصيانة ومن فوقهم",
      admins: "مسؤولو المشروع",
    },
    shell_roles: {
      admins: "المسؤولون الأعلون والمسؤولون",
      maintainers: "ومعهم مشرفو الصيانة",
      developers: "ومعهم مشرفو الصيانة والمطوّرون",
    },
    shell_psql_roles: {
      admins: "المسؤولون الأعلون والمسؤولون",
      maintainers: "ومعهم مشرفو الصيانة",
      developers: "ومعهم مشرفو الصيانة والمطوّرون",
    },
    shell_psql_production_roles: {
      admins: "المسؤولون الأعلون والمسؤولون",
      maintainers: "ومعهم مشرفو الصيانة",
      developers: "ومعهم مشرفو الصيانة والمطوّرون",
    },
    project_delete_with_instances_role: {
      admins: "المسؤولون والمسؤولون الأعلى",
      super_admins: "المسؤولون الأعلى فقط",
    },
    repositories_without_project: {
      creators: "كل من يمكنه إنشاء بيئات",
      project_managers: "من يمكنهم إدارة المشاريع فقط",
    },
    deploy_force_roles: {
      admins: "المسؤولون ومديرو المشاريع",
      maintainers: "ومعهم مشرفو الصيانة",
    },
    ui_customisation_roles: {
      super_admins: "المسؤولون الأعلى فقط",
      admins: "المسؤولون الأعلى والمسؤولون",
    },
    github_sign_in_role: {
      member: "عضو",
      viewer: "مشاهد",
      developer: "مطوّر",
      maintainer: "مشرف صيانة",
      admin: "مسؤول",
    },
    github_read_role: { viewer: "مشاهد", tester: "مختبِر" },
    project_access_model: {
      project_roles: "أدوار المشروع لكل مرحلة",
      legacy: "النموذج السابق (دور اللوحة ∩ الصلاحية)",
    },
    profiler_roles: {
      admins: "المسؤولون الأعلون والمسؤولون",
      maintainers: "ومعهم مشرفو الصيانة",
      developers: "ومعهم مشرفو الصيانة والمطوّرون",
    },
    shell_production: { off: "لا أحد", super_admins: "المسؤولون الأعلون فقط", allowed: "كما في البيئات الأخرى" },
    shell_recording: { off: "متوقف", production: "بيئات الإنتاج وطرفيات root", all: "كل الطرفيات" },
    ...webhookChoices("JSON موقّع (نظامك الخاص)"),
  },
  descriptions: {
    restore_test_every_days:
      "تُستعاد أحدث نسخة احتياطية للإنتاج في نسخة مؤقتة، وتُفحص (تُفتح قاعدة البيانات، ويستطيع المسؤول الدخول، وتتطابق الوحدات) ثم تُحذف؛ 0: أبدًا. ويمكن لكل مشروع تغييره.",
    restore_test_offsite: "يختبر اختبار الاستعادة أيضًا أحدث نسخة خارج الخادم، حين تكون هذه النسخ مُعدّة.",
    restore_test_results_kept: "عدد نتائج اختبار الاستعادة التي تحفظها كل نسخة (الأحدث منها).",
    restore_preflight:
      "قبل الاستعادة، تُفحص المساحة والذاكرة المتاحتان، وتُرفض الاستعادة مع السبب إن لم تكفيا. عند الإيقاف: تبدأ الاستعادة دون فحص.",
    restore_space_margin_percent: "المساحة الإضافية التي تحتاجها الاستعادة، نسبةً من بيانات النسخة.",
    restore_min_free_memory_mb: "الذاكرة المتاحة التي يحتاجها الخادم قبل بدء الاستعادة؛ 0: لا تُفحص الذاكرة.",
    cutover_checklist:
      "العرض: تظهر وتُحفظ في سجل النشاط ولا شيء ينتظرها. الطلب: تنتظر ترقية الإنتاج أو نقله قائمة مكتملة وحديثة.",
    cutover_checklist_steps:
      "الخطوات مفصولة بفواصل وبالترتيب: downtime و freeze و final_backup و notify و verify و backout.",
    cutover_checklist_valid_hours: "مدة احتساب القائمة المحفوظة للترقية أو النقل.",
    frappe_enabled:
      "تسأل صفحة البيئة الجديدة عندئذ أولًا عمّا تشغّله البيئة. تعمل بيئات ERPNext على هذا الخادم فقط، وتحتاج إلى ذاكرة أكثر من البيئات الأخرى. عند الإيقاف: لا يمكن إنشاء بيئات جديدة به، وتستمر بيئات ERPNext الموجودة. وبقية إعداداته في ملف ‎.env.",
    odoo_enabled:
      "عند الإيقاف: تعرض صفحة البيئة الجديدة ERPNext فقط، ولا يُنشأ مشروع Odoo جديد ولا عرض تجريبي جديد، ولا يُباع شيء جديد. وتستمر بيئات Odoo ومشاريعه الموجودة كما كانت، بتحديثاتها وفروعها الجديدة ونسخها الاحتياطية واستعادتها وترقياتها. يبقى Odoo أو ERPNext مشغّلًا: شغّل الآخر أولًا.",
    engine_move_no_answer:
      "للنقل بين Docker وKubernetes (تجريبي)، عندما لا يستجيب Odoo خلال أربع دقائق. إعادة البيئة تعتمد على النسخة الاحتياطية المأخوذة قبل النقل: ما كتبه الزوار بعد النقل لن يكون في البيئة. لذلك تحفظه اللوحة أولًا في نسخة احتياطية ثانية، ولا تتراجع عن النقل من دونها.",
    build_failed_modules_status:
      "نُشرت الشيفرة لكن فشلت ترقية بعض الوحدات. وفي الحالتين يعرض البناء نتيجة الوحدات بجانب الشيفرة.",
    failure_log_lines:
      "آخر أسطر الخطوة الفاشلة تُحفظ مع المهمة الفاشلة وبنائها (مع إخفاء الأسرار)، وتظهر تحت «سبب الفشل» لمن يحق له قراءة سجلات الفرع، حتى بعد إعادة التشغيل. 0: لا يُحفظ شيء.",
    install_python_requirements:
      "تثبّت البناءات وتحديثات الشيفرة مكتبات Python المذكورة في ملفات requirements.txt (جذر المستودع وكل مجلد وحدة والوحدات الفرعية) لتلك البيئة قبل تشغيل Odoo. ويمكن لكل مشروع وفرع تغيير ذلك.",
    install_python_requirements_timeout_seconds: "أطول مدة قد يستغرقها تثبيت متطلبات Python لبيئة.",
    install_python_requirements_max_mb: "ما يزيد على ذلك يُفشل البناء، ولا تتغير البيئة العاملة.",
    requirements_pinned_only: "السطر الذي لا يحدد إصدارًا بعينه (مثل hijridate==2.5.0) يُفشل البناء.",
    requirements_require_hashes: "يجب أن يحمل كل متطلب بصمته ‎--hash=sha256:...‎، ويتحقق pip من كل تنزيل بها.",
    requirements_allow: "عند تحديدها لا تُثبَّت إلا هذه الحزم، مفصولة بفواصل (بأسمائها في pip)؛ فارغة: أي حزمة.",
    requirements_deny: "حزم لا تُثبَّت أبدًا، مفصولة بفواصل (بأسمائها في pip).",
    requirements_protect_system:
      "يستطيع pip إضافة مكتبات لكنه لا يستبدل مكتبة موجودة في صورة Odoo، فيبقى Odoo على المكتبات التي اختُبر بها.",
    kubernetes_requirements_internet:
      "السماح لبيئات Kubernetes بتنزيل مكتبات Python التي تطلبها شيفرتها (requirements.txt) من العناوين العامة. يُسمح بذلك للحاوية التي تثبّتها فقط، لا للبيئة نفسها، ولا يشمل العناوين الخاصة أو عناوين العنقود. متوقف: يفشل البناء ويذكر السبب، إلا إذا جاءت المكتبات من نطاقات العناوين أدناه.",
    kubernetes_requirements_ports: "المنافذ التي يُسمح لتلك الحاوية بالاتصال بها، مفصولة بفواصل.",
    kubernetes_requirements_addresses:
      "نطاقات عناوين إضافية يُسمح لتلك الحاوية بالاتصال بها، مفصولة بفواصل، مثل 10.20.0.0/24 لفهرس حزم خاص بكم.",
    build_preflight:
      "قبل أن يأخذ البناء مكانًا، يُفحص أن المستودع مقروء وأن الفرع موجود وأن عنوان كل وحدة فرعية مسموح به؛ ويتوقف فورًا مع السبب.",
    build_preflight_pinned: "يُفحص أيضًا أن إيداع كل وحدة فرعية المثبّت يمكن جلبه (طلب إضافي لكل وحدة فرعية).",
    build_preflight_timeout_seconds: "المدة التي قد يستغرقها كل فحص قبل البناء.",
    create_access_check:
      "تتحقق نماذج الإنشاء، قبل زر الإنشاء، من أن المستودع والفرع ومستودع كل وحدة فرعية مقروءة؛ وتُعرض المشكلة مع طريقة حلها وينتظر زر الإنشاء.",
    create_access_check_cache_seconds:
      "المدة التي تُستعمل فيها النتيجة نفسها للمستودع والفرع نفسيهما أثناء تعبئة النموذج؛ و«تحقّق من جديد» يسأل دائمًا من جديد (0: لا تُستعمل مرة أخرى).",
    create_repository_check:
      "قبل إنشاء بيئة من مستودع أو ربطها به أو إضافة وحدة فرعية إليها، تسأل اللوحة مرة واحدة هل المستودع والفرع موجودان، وتخبركم فورًا إن لم يكونا كذلك. وإذا لم يُجب المستودع، يُقبل الفرع الذي تعرفه اللوحة. عند الإيقاف: يبدأ العمل ثم يفشل لاحقًا.",
    create_repository_check_seconds: "أقصى مدة قد يستغرقها هذا السؤال، ومنها انتظار الأعمال الأخرى (من 1 إلى 60).",
    errors_technical_details:
      "الرسائل بكلمات بسيطة دون أسماء الأدوات. عند التفعيل: يرى المسؤولون أيضًا السبب التقني الأصلي مطويًا تحت الرسالة.",
    git_max_parallel: "أكبر عدد من عمليات git تشغّلها اللوحة في الوقت نفسه لقراءة المستودعات؛ وتنتظر البقية دورها.",
    instance_owner_change: "يتلقى مالك نسخة التجهيز أو التطوير تنبيهات انتهائها.",
    project_handoff_export:
      "يستطيع مسؤولو المشروع تنزيل أرشيف موقّع فيه كل ما يحتاجه فريق آخر لتسلّم المشروع (بلا كلمات مرور أو مفاتيح).",
    project_transfer: "يستطيع المالك، أو من يدير الوصول إلى المشروع، تسليمه لحساب آخر يديره من قبل.",
    full_export: "يستطيع المسؤولون تنزيل حزم تسليم كل المشاريع في أرشيف واحد.",
    plan_end_notice_days:
      "عدد الأيام قبل انتهاء الفترة التجريبية أو الخطة التي تعرض فيها صفحة الخطة ما يتوقف وتقترح التصدير الكامل؛ 0: بعد انتهائها.",
    mail_inbound_test:
      "تحصل نسخ التجهيز والتطوير على عنوان وارد تجريبي، ويوصل نموذج اللوحة رسائل تجريبية إلى نسخة واحدة فقط. ولا يحدث ذلك للإنتاج أبدًا.",
    mail_inbound_domain: "إن تُرك فارغًا: لا يوصل الرسائل التجريبية إلا نموذج اللوحة.",
    mail_status_production:
      "تعرض نسخ الإنتاج الرسائل المرسلة والفاشلة والمنتظرة وآخر خطأ، من طابور البريد في Odoo (دون محتوى الرسائل).",
    mail_status_days: "عدد أيام البريد الصادر التي تحسبها الحالة.",
    mail_daily_limit: "الحد اليومي لمزوّد بريدك، يظهر بجانب ما أُرسل اليوم؛ 0: لا يظهر حد.",
    support_contact:
      "اسم أو عنوان بريد أو رابط يظهر في بطاقة من المسؤول لكل نسخة. إن تُرك فارغًا: عنوان الدعم في لوحة المساعدة.",
    support_bundle_email: "إن تُرك فارغًا: لا يظهر زر الإرسال إلى الدعم.",
    support_bundle_log_lines: "أحدث أسطر السجل التي قد تتضمنها حزمة الدعم.",
    server_monthly_cost: "تُوزَّع على المشاريع بحسب النسخ التي تشغّلها؛ 0: لا عرض للتكلفة.",
    cost_currency: "رمز من ثلاثة أحرف، مثل USD.",
    cost_per_environment: "للمقارنة في عرض التكلفة؛ 0: لا مقارنة.",
    licence_required_version:
      "أقدم إصدار من اتفاقية ترخيص Sudoo.sh يُعتدّ به. ما دام لم يقبله مسؤول أعلى (أو إصداراً أحدث)، يجب على أول مسؤول أعلى يسجّل الدخول أن يقبله قبل أي شيء آخر. تبقى النسخ تعمل. لا يمكن أن يكون أحدث من الإصدار المرفق مع هذا الإصدار من اللوحة.",
    link_deadline_days:
      "عدد الأيام بعد أول تشغيل للوحة لربطها بحساب Sudoo.sh (الإعدادات، متجر الإضافات). حتى ذلك الحين يرى المسؤولون الأعلون والمسؤولون شريطًا تنبيهيًا؛ وبعده، ما دامت غير مرتبطة، لا بيئات جديدة ولا نقل إلى الإنتاج ولا تحديثات أو نشر. تستمر البيئات في الخدمة ويستمر النسخ الاحتياطي. يُسجَّل أول تشغيل مرة واحدة ولا يتغير أبدًا.",
    odoo_root: "المجلد الذي يضم البيئات والنسخ الاحتياطية وبيانات اللوحة.",
    odoo_image: "مصدر تنزيل Odoo: اسم الحزمة في السجل العام (odoo: حزمة Odoo الرسمية)، يليه إصدار Odoo وسمًا (tag).",
    odoo_versions:
      'الإصدارات المعروضة: "auto" (كل إصدار ينشره Odoo في حزمته الرسمية ابتداءً من odoo_min_version) أو قائمة مفصولة بفواصل مثل 17.0,18.0,saas-18.2.',
    odoo_min_version: 'أقدم إصدار يُعرض حين تكون odoo_versions بالقيمة "auto".',
    prepull_images:
      "نزّل Odoo لكل إصدار معروض، وPostgreSQL، في الخلفية، كي لا تنتظر أول بيئة من إصدار ما التنزيل (يأخذ كل إصدار من Odoo من 1 إلى 3 GB من القرص).",
    odoo_image_check_hours:
      "كل كم ساعة تبحث اللوحة في الخلفية، في مصدر تنزيل Odoo، عن Odoo أحدث لكل إصدار مستخدم (وللإصدار الافتراضي للبيئات الجديدة). تستخدم البيئات الجديدة أحدث Odoo على هذا الخادم فورًا؛ وتبقى البيئات الحالية على ما لديها حتى «تحديث Odoo».",
    odoo_auto_update:
      "تحديثات Odoo التلقائية، حين يتوفر على هذا الخادم Odoo أحدث لإصدار البيئة: off (تُحدَّث كل بيئة يدويًا بزر «تحديث Odoo»)، أو automatic (تُحدَّث كل بيئة في نافذة الصيانة الافتراضية التالية)، أو per_project (يختار كل مشروع؛ والمشروع الذي يتبع الخادم تُحدَّث فيه بيئات التطوير والتجهيز، ولا تُحدَّث بيئات الإنتاج إلا مع ODOO_AUTO_UPDATE_PRODUCTION). لا تجري التحديثات إلا داخل نافذة الصيانة الافتراضية، بيئة واحدة في كل مرة، ولا تجري أبدًا أثناء مهمة أو نقل مشروع، مع نسخة احتياطية أولًا، ويُعاد Odoo السابق إن لم يستجب Odoo بعد التحديث.",
    odoo_auto_update_production:
      "مع ODOO_AUTO_UPDATE=per_project: المشاريع التي تتبع الخادم تُحدَّث بيئات الإنتاج فيها تلقائيًا أيضًا في نافذة الصيانة. عند الإيقاف ينتظر الإنتاج حتى يضغط أحد «تحديث Odoo» (أو يشغّل المشروع التحديثات التلقائية).",
    postgres_image: "حزمة PostgreSQL التي تشغّلها قاعدة بيانات كل بيئة، باسمها في السجل العام مع إصدارها (postgres:16).",
    odoo_admin_password: 'كلمة مرور مستخدم Odoo ‏"admin" في البيئات الجديدة.',
    container_pids_limit:
      "العمليات والخيوط التي يمكن أن يشغّلها كل جزء من البيئة (Odoo أو قاعدة بياناته) في الوقت نفسه.",
    container_log_max_size: "حجم ملف سجل البيئة (Odoo أو قاعدة بياناته) قبل تدويره (10m).",
    container_log_max_files: "ملفات السجل المدوَّرة المحفوظة لـ Odoo ولقاعدة بيانات كل بيئة.",
    drift_action:
      'ما يحدث حين يُغيَّر Odoo أو خادم قاعدة البيانات أو ملفات بيئة خارج اللوحة: "warn" (أبلغ عنه) أو "restore" (أبلغ عنه، ثم أعد إنشاء Odoo وقاعدة بياناته من إعدادات اللوحة نفسها). أما الموصلات فيُبلَّغ عنها فقط.',
    drift_restore_parallel:
      "عدد البيئات التي تعيد الاستعادة إنشاءها في الوقت نفسه؛ وتنتظر البقية دورها، وكذلك حين تكون ذاكرة الخادم قليلة.",
    drift_restore_retry_minutes:
      "تُستعاد البيئة مرة واحدة للاختلافات نفسها. وإن بقيت، تُعاد المحاولة بعد هذا العدد من الدقائق.",
    enterprise_source: 'مصدر إضافات Enterprise: "folder" أو "git" أو "none".',
    enterprise_path: "مصدر folder: مكان إضافات الإصدار؛ ويُستبدل {version} ‏(19.0) و{major} ‏(19).",
    enterprise_git_url: "مصدر git: المستودع الذي يضم فرعًا لكل إصدار من Odoo.",
    enterprise_git_branch: "مصدر git: اسم فرع الإصدار، مثل {version}.",
    enterprise_marker: "الوحدة التي يثبت وجودها أن الإضافات موجودة.",
    exposure:
      'طريقة وصول الناس إلى اللوحة والبيئات: "direct" ‏(يجيب هذا الخادم بنفسه على المنفذين 80 و443)، أو "proxy" ‏(وكيل عكسي أو موزّع أحمال خاص بك أمامه)، أو "tunnel" ‏(نفق صادر لخادم لا يمكنه فتح منافذ).',
    panel_domain:
      "direct وproxy: الاسم الذي تُفتح به اللوحة (يشير DNS الخاص به إلى هذا الخادم أو إلى وكيلك). فارغ مع direct: الاسم العام للخادم أو عنوانه.",
    cloudflared_image: "tunnel: مصدر تنزيل الموصل.",
    connector_prefix: "tunnel: بادئة اسم كل موصل على الخادم.",
    connector_status_port_start: "tunnel: أول منفذ حالة للموصل.",
    panel_connector_status_port: "tunnel: منفذ حالة موصل اللوحة.",
    public_host: "الاسم العام للخادم أو عنوانه، للعناوين التي ليس لها اسم خاص. فارغ مع direct: العنوان العام للخادم.",
    panel_managed_name:
      "direct: حين لا يكون للوحة اسم خاص بها (اسم اللوحة، أو اسم عام للخادم)، تُستخدم panel.<company>.<base> من حساب Sudoo.sh المرتبط، بشهادتها الخاصة. يتطلب النطاقات الفرعية المُدارة. عند الإيقاف: تعود اللوحة إلى عنوان الخادم.",
    tunnel_domain:
      "النطاق الذي يدار DNS الخاص به في Cloudflare، مثل sudoo.cloud. تصبح اللوحة panel.<domain> والبيئة <branch>-<project>.<domain>.",
    tunnel_token:
      "رمز نفق Cloudflare المسمّى (في Cloudflare: الشبكات، الأنفاق، نفقك، رمز النفق). رمز سري: يُحفظ مشفرًا ولا يُعرض مرة أخرى.",
    public_scheme: "proxy وhost-ports: بروتوكول العناوين العامة؛ فارغ: https مع proxy وhttp مع host-ports.",
    proxy_listen: "proxy: العنوان الذي تستمع عليه اللوحة والبوابات.",
    proxy_client_ip_header: "proxy: الترويسة التي يرسل فيها وكيلك عنوان الزائر.",
    update_triggers:
      'ما يبدأ تحديثات الشيفرة، مفصولًا بفواصل: "polling" ‏(الفحص الدوري)، "github-app" ‏(webhook تطبيق GitHub)، "github-webhook" ‏(webhook لكل مستودع).',
    github_webhook_secret: "github-webhook: السرّ المُدخل في GitHub ‏(20 حرفًا عشوائيًا أو أكثر).",
    storage: 'مكان حفظ اللوحة لبياناتها: "sqlite".',
    auth: 'طريقة التحقق من أسماء المستخدمين وكلمات المرور: "local" ‏(حسابات اللوحة).',
    second_factors: 'عوامل التحقق الثانية المعروضة عند تسجيل الدخول، مفصولة بفواصل: "email" أو "totp" أو كلاهما.',
    require_second_factor:
      'من يجب أن يستخدم عامل تحقق ثانيًا: "none" أو "admins" (المسؤولون الأعلون والمسؤولون) أو "everyone". من في هذه المجموعة ولا يملك عاملًا لا يستطيع سوى إعداده بعد تسجيل الدخول.',
    mailer: 'طريقة إرسال اللوحة للبريد: "smtp" أو "none".',
    mail_from: "مرسل رسائل اللوحة، مثل Sudoo.sh <no-reply@example.com>.",
    smtp_host: "smtp: خادم البريد؛ فارغ: لا بريد (ولا رموز بالبريد).",
    smtp_port: "smtp: المنفذ (587 لـ STARTTLS، و465 لـ SSL).",
    smtp_security: "smtp: التشفير.",
    smtp_username: "smtp: اسم المستخدم، وعادةً عنوان البريد الكامل.",
    smtp_password: "smtp: كلمة المرور أو كلمة مرور التطبيق.",
    mail_templates_dir: "مجلد فيه layout.html يحل محل الإطار المدمج لكل رسالة.",
    recovery_codes_count: "رموز الاسترداد التي تُنشأ للحساب الذي يستخدم تطبيق المصادقة.",
    passkeys:
      "السماح بإضافة مفاتيح المرور (بصمة أو وجه أو رمز على الجهاز أو في مدير كلمات المرور) لتسجيل الدخول وعاملَ تحقق ثانيًا. عند الإيقاف لا يُضاف مفتاح جديد، وتبقى المفاتيح المضافة تعمل.",
    passkeys_max_per_account: "أكبر عدد من مفاتيح المرور للحساب الواحد (من 1 إلى 10).",
    invitation_hours: "عدد الساعات التي يعمل فيها رابط الدعوة قبل انتهاء صلاحيته (يعمل مرة واحدة).",
    invitation_password_fallback:
      'متى يمكن للمسؤولين تحديد كلمة مرور حساب جديد بدل دعوة الشخص بالبريد: "no_mail" (فقط ما دام البريد غير مُعدّ) أو "always" أو "never".',
    invitations_per_hour: "الدعوات التي يمكن لمسؤول واحد إرسالها (جديدة أو مكررة) في الساعة.",
    access_request_domains:
      "نطاقات البريد، مفصولة بفواصل (مثل example.com)، التي يحق لأصحابها طلب حساب في /request-access: يؤكدون عنوانهم ثم يوافق مسؤول أو يرفض. فارغ: متوقف.",
    sub_address_policy:
      "ما يحدث حين يحصل حساب على عنوان مثل name+tag@example.com، الذي يصل إلى صندوق name@example.com: السماح به، أو السماح به مع تمييز الحساب (يُسجَّل في سجل التدقيق ويُراسَل المسؤولون الأعلى)، أو رفضه (مع أي عنوان يشارك صندوق بريد حسابٍ موجود). لا تتغير الحسابات الموجودة.",
    sub_address_domains: "نطاقات البريد، مفصولة بفواصل، التي تسري عليها القاعدة. فارغ: كل النطاقات.",
    sub_address_separators:
      'الأحرف التي يبدأ بها الوسم: "+" افتراضيًا. أضف "-" لمزوّدي البريد الذين يستخدمونه (فيُعدّ jane-doe@ مثل jane@).',
    sign_in_email:
      "راسل الناس كلما سجّل أحد الدخول إلى حسابهم (حين يكون البريد معدًّا). إشعار أمني يُفضَّل إبقاؤه: عند الإيقاف لا يعلم أحد بتسجيل دخول لم يقم به.",
    sign_in_email_opt_out: "يمكن للناس إيقاف بريد تسجيل الدخول لحساباتهم.",
    sign_in_email_when:
      'متى يُرسل بريد تسجيل الدخول: "new_device" (فقط من متصفح لم يسجّل منه الحساب الدخول من قبل؛ ويُسجَّل أول جهاز للحساب دون بريد) أو "every" (عند كل تسجيل دخول).',
    sign_in_known_devices: "الأجهزة التي يتذكرها النظام لكل حساب لبريد تسجيل الدخول (من 1 إلى 200)؛ يُحذف الأقدم أولًا.",
    device_cookie_days: "أيام احتفاظ المتصفح بكوكي الجهاز (من 1 إلى 3650)، وتتجدد عند كل تسجيل دخول.",
    sign_in_methods:
      'طرق تسجيل الدخول للحسابات ما لم يختر مسؤول غير ذلك لحساب ما، مفصولة بفواصل: "password" و"email_code" (رمز يُرسل بالبريد الإلكتروني بلا كلمة مرور) و"github" (المتابعة باستخدام GitHub).',
    client_sign_in_methods:
      "الشيء نفسه لحسابات العملاء (من دُعوا لمتابعة مشاريعهم): افتراضيًا رمز يُرسل بالبريد الإلكتروني.",
    email_code_sign_in:
      'اعرض "أرسل لي رمزًا" في صفحة تسجيل الدخول (حين يكون البريد الإلكتروني مُعدًّا)، للحسابات المسموح لها بذلك.',
    email_code_sends_per_hour: "عدد رموز تسجيل الدخول بالبريد التي يطلبها عنوان IP واحد في الساعة.",
    email_code_sends_per_hour_per_account:
      "عدد رموز تسجيل الدخول بالبريد التي تُرسَل لحساب واحد في الساعة من كل العناوين معًا. وبعده لا يُرسَل رمز وتجيب صفحة الدخول بالجواب نفسه.",
    github_sign_in:
      'اعرض "المتابعة باستخدام GitHub" في صفحة تسجيل الدخول. يحتاج إلى تطبيق GitHub الخاص باللوحة (صفحة GitHub) مع عنوان اللوحة /login/github عنوانًا للرجوع.',
    github_sign_in_orgs:
      "مؤسسات GitHub، مفصولة بفواصل، يستطيع أعضاؤها تسجيل الدخول باستخدام GitHub دون دعوة؛ ويُنشأ حسابهم عند أول تسجيل دخول. فارغ: من لديه حساب أو دعوة فقط.",
    project_delete_with_instances:
      "يمكن حذف مشروع ما زالت فيه بيئات مع كل بيئاته: تحذف مهمة واحدة البيئات واحدة تلو الأخرى، لكل منها نسخة الحذف الاحتياطية المعتادة، ثم المشروع، وتتوقف عند أول بيئة يتعذر حذفها فيبقى المشروع. يكتب الشخص اسم المشروع ويؤكد الإنتاج ويؤكد هويته (ومن لا عامل تحقق ثانيًا له يكتب أيضًا رمزًا يُرسل بالبريد). عند الإيقاف: يجب أن يكون المشروع فارغًا قبل حذفه.",
    project_delete_with_instances_role:
      "من يستطيع حذف مشروع مع بيئاته ما دام ذلك مفعّلًا. ولا يستطيعه مشرفو الصيانة أبدًا.",
    deploy_windows_enabled:
      "تستطيع المشاريع والمراحل والفروع تحديد متى تُطبَّق الدفعات. الدفع خارج النافذة ينتظر وتُطبَّق أحدث شيفرة عند فتح النافذة. لا شيء ينتظر حتى يحدد مشروع نافذة. عند الإيقاف: كل دفع يُطبَّق فورًا.",
    deploy_window_timezone:
      "المنطقة الزمنية للنوافذ التي لا تحدد منطقتها، مثل Africa/Cairo. فارغة: منطقة الخادم الزمنية.",
    deploy_force_requires_reason:
      "يطلب «تطبيق الآن» والنافذة مغلقة، والتحديث المجدول خارج النوافذ، سببًا يُحفظ في سجل النشاط ويُرسل إلى مديري المشروع.",
    deploy_force_roles:
      "من يملك صلاحية deploys.force: المسؤولون والمسؤولون الأعلى ومدير كل مشروع، أو مشرفو الصيانة أيضًا. ويمكن لأدوار المشروع منحها لمستويات أخرى.",
    push_settle_seconds:
      "تنتظر الدفعة هذه المدة قبل أن يبدأ تحديثها، وكل دفعة أخرى تعيد الانتظار من أوله، فتصبح كلها تحديثًا واحدًا. 0: يبدأ التحديث فورًا. والتحديث الذي يطلبه شخص لا ينتظر أبدًا.",
    push_settle_max_seconds: "أطول انتظار في المجموع، فتُبنى الدفعات وإن لم تتوقف.",
    push_settle_stages: "‏development وstaging وproduction. وتبدأ دفعات المراحل الأخرى فورًا.",
    push_supersede_running: "فقط ما دام التحديث لم يغيّر شيئًا بعد، وإلا أكمل عمله وتبعه تحديث واحد. فارغ: أبدًا.",
    push_commits_shown: "أكثر عدد من الإيداعات يعرضه البناء حين يشمل عدة دفعات. من 1 إلى 500.",
    deploy_window_check_seconds: "كم مرة تبحث اللوحة عن نوافذ فُتحت وأوقات مجدولة حانت. من 15 إلى 600.",
    deploy_windows_apply_to:
      "هل تنتظر التحديثات التي انتظرت في طابور النشر (متّسعًا على الخادم، أو بيئة مشغولة) نافذة النشر لفرعها من جديد قبل أن تبدأ: كل المراحل، أو الإنتاج فقط.",
    github_sign_in_role:
      "دور اللوحة للحساب الذي يُنشأ لعضو في GITHUB_SIGN_IN_ORGS. العضو: بلا صلاحيات بذاته؛ يأتي دوره في كل مشروع من GitHub أو من تبويب الوصول.",
    github_sign_in_skips_second_factor:
      "اقبل المصادقة الثنائية الخاصة بـ GitHub بدل عامل التحقق الثاني في اللوحة، لمن فعّلها في حسابه على GitHub.",
    github_access_from_repositories:
      "للحسابات المرتبطة بـ GitHub (عدا المسؤولين)، يتبع الوصول إلى المشروع صلاحية الشخص في مستودعه: admin تعطي مسؤولًا، وmaintain مشرف صيانة، وwrite مطوّرًا، وtriage أو read مختبِرًا، وnone لا شيء. فقط مع GITHUB_SIGN_IN.",
    github_access_check_minutes: "كل كم دقيقة تُقرأ صلاحيات المستودعات وأعضاء فرق GitHub مجددًا.",
    github_read_role:
      "المشاهد يرى المشروع؛ والمختبِر يفتح أودو أيضًا في التجهيز والتطوير عبر «اتصل». تبقى المشاريع القديمة على مختبِر حتى يغيّره مسؤول المشروع في تبويب الوصول.",
    project_access_model:
      'نموذج الوصول للمشاريع الجديدة: "project_roles" (مشاهد، مختبِر، مطوّر، مشرف صيانة، مسؤول، لكل مرحلة) أو "legacy" (دور اللوحة محدودًا بصلاحية المشروع، والأمر نفسه في كل مرحلة).',
    access_emails: "راسل الناس حين يحصلون على وصول إلى مشروع، وحين يتغيّر دورهم فيه، وحين ينتهي.",
    role_change_emails:
      "راسل الناس حين يُرفع دورهم في اللوحة أو يُخفَّض: الدور القديم والجديد، ومن غيّره، وما صار بإمكانهم فعله أو لم يعد، وأن عليهم تسجيل الدخول من جديد.",
    access_requests: "يستطيع الناس أن يطلبوا من مديري المشروع وصولًا مؤقتًا (دورًا أعلى في مرحلة واحدة).",
    access_request_max_hours: "أطول وصول مؤقت يمكن طلبه، بالساعات.",
    access_review: "راسل مديري كل مشروع، كل ACCESS_REVIEW_DAYS، بقائمة من له وصول إليه.",
    access_review_days: "عدد الأيام بين مراجعتين للوصول إلى المشروع.",
    brand_color: "لون التمييز في الرسائل، بالصيغة #RRGGBB.",
    default_language: 'لغة الحسابات التي لم تختر لغة، والرسائل إلى عنوان بلا حساب، وقنوات الدردشة: "en" أو "ar".',
    tours_enabled:
      "إظهار الجولات الإرشادية في اللوحة. عند الإيقاف لا تبدأ أي جولة، لا من تلقاء نفسها ولا من المساعدة، لأي شخص.",
    visual_effects:
      "السماح بالمؤثرات المرئية (الثلج وأوراق الشجر) في هذه اللوحة. لا يظهر شيء حتى يثبّت مسؤول أعلى مؤثرًا من صفحة الإضافات ويشغّله، ويستطيع كل شخص إيقافه لنفسه. عند الإيقاف لا يظهر أي مؤثر لأحد.",
    visual_effects_default: "يظهر المؤثر المشغّل لمن لم يختر في صفحة حسابي. عند الإيقاف يراه فقط من شغّل المؤثرات لنفسه.",
    visual_effects_strength: "قوة المؤثر حتى تُحدَّد قوته الخاصة في صفحة الإضافات. 100: كما صممه صاحبه.",
    marketplace_recommended_above:
      "عندما تكون الإضافات في المتجر قليلة، تكرر «الموصى بها» القائمة التي تحتها في صفحة الإضافات. تظهر عندما يزيد عددها على هذا. 0: دائمًا.",
    visual_effects_max_particles:
      "أكثر عدد من الجسيمات يرسمه المؤثر معًا في نافذة متصفح واحدة مهما كبرت. النوافذ الصغيرة تحصل على عدد أقل.",
    visual_effects_frame_ms: "إذا احتاج المتصفح إلى وقت أطول لرسم الإطار، يرسم المؤثر جسيمات أقل، ثم يتوقف عن الحركة.",
    visual_effects_min_fps:
      "إذا ظلت الصفحة تعرض عددًا أقل أثناء حركة المؤثر، يخفف المؤثر ما يرسمه خطوة بعد خطوة، ويتراجع عن الخطوة التي لا تفيد. 0: بلا فحص.",
    visual_effects_max_density: "عدد الجسيمات لكل مليون بكسل. يُرفض المؤثر الذي يطلب أكثر.",
    visual_effects_max_images: "0: المؤثرات التي لا تستخدم صورًا فقط.",
    visual_effects_max_image_kb: "تُقبل صور PNG الثابتة فقط.",
    visual_effects_max_image_px: "أكبر عرض وارتفاع لصورة المؤثر.",
    visual_effects_play:
      "حيث يسمح المؤثر بذلك، يستطيع المستخدمون دفع الثلج ودحرجة كرات الثلج ورميها وبناء رجل ثلج. الأولوية دائمًا للروابط والأزرار والنصوص، ويستطيع كل شخص إيقاف اللعب لنفسه في صفحة حسابي. عند الإيقاف يبقى الثلج في مكانه فقط.",
    visual_effects_max_snow: "مهما طلب المؤثر. لا يصل الثلج أبدًا إلى النصوص أو عناصر التحكم فوق البطاقة.",
    visual_effects_max_balls: "تحل الكرة الجديدة محل الأقدم. 0: بلا كرات ثلج.",
    visual_effects_max_grains: "في الهواء معًا، من دفع الثلج وتفتت الكرات. المتصفح البطيء يحصل على عدد أقل.",
    colour_plugins:
      "السماح بإضافات الألوان (تلوين آخر للوحة). لا يتغير شيء حتى يثبّت مسؤول أعلى إضافة ألوان من صفحة الإضافات ويشغّلها، ويستطيع كل شخص إيقافها لنفسه. عند الإيقاف يرى الجميع ألوان اللوحة نفسها.",
    colour_plugins_default: "تظهر الألوان المشغّلة لمن لم يختر في صفحة حسابي. عند الإيقاف يراها فقط من شغّلها لنفسه.",
    colour_plugins_dark:
      "حتى تُحدَّد القوة الخاصة بإضافة الألوان في صفحة الإضافات. 100: كما صممها صاحبها. 0: ألوان اللوحة نفسها في الوضع الداكن.",
    colour_plugins_light:
      "حتى تُحدَّد القوة الخاصة بإضافة الألوان في صفحة الإضافات. 100: كما صممها صاحبها. 0: ألوان اللوحة نفسها في الوضع الفاتح.",
    panel_effects:
      "عند التشغيل: مؤثرات إضافية صغيرة (بطاقات تميل، وأرقام تتدحرج، وتسميات تتغير مع الحالة، وقوائم تنمو من زرها، وانفجار صغير عند النجمة). عند الإيقاف: الحركة الأساسية فقط. تقليل الحركة على الجهاز يوقفها دائمًا.",
    ui_customisation:
      "يتيح لمن يُسمح لهم إخفاء القائمة وأعمدة القوائم وأقسام الصفحات والتبويبات وإعادة تسميتها وترتيبها للجميع أو لأدوار مختارة (صفحة التخصيص). يغيّر ما يُعرض فقط: تبقى كل الصلاحيات كما هي. عند الإيقاف لا تنطبق أي قاعدة ولا يمكن لأحد تغييرها؛ وتبقى القواعد محفوظة.",
    ui_customisation_roles: "يستطيع المسؤولون الأعلى ذلك دائمًا، والمسؤولون أيضًا عند اختيارهم. يطلب تغييره تأكيد هويتك.",
    ui_customisation_max_kb: "أكبر حجم لتخطيط الواجهة ولملف تخطيط مستورد.",
    ui_customisation_versions: "عدد الإصدارات السابقة من التخطيط المحفوظة للعودة إليها؛ يُحذف الأقدم أولًا.",
    ui_customisation_name_max: "أطول اسم جديد لعنصر في القائمة أو مجموعة أو تبويب.",
    ui_customisation_import_confirm:
      "يطلب استيراد تخطيط من ملف تأكيد هويتك أولًا. ويطلب تغيير هذا الخيار تأكيد هويتك أيضًا.",
    panel_text_selection:
      "عند التشغيل: يمكن تحديد أي نص في اللوحة ونسخه. عند الإيقاف: لا يمكن تحديد نص الصفحات، إلا الشيفرة والعناوين والرموز وحقول النماذج والسجلات وجداول المعرّفات.",
    panel_context_menu:
      "عند التشغيل: يفتح النقر بالزر الأيمن على مشروع أو فرع أو بيئة أو نسخة احتياطية أو أي صف له إجراءات قائمةَ إجراءاته. وتبقى قائمة المتصفح في حقول النص والشيفرة والسجلات والروابط والنص المحدد، ومع الضغط على Shift. عند الإيقاف: قائمة المتصفح دائمًا.",
    account_pictures:
      "عند التشغيل: يضع كل شخص صورة لملفه الشخصي من قائمة الحساب وتظهر بجانب اسمه. عند الإيقاف: لا تُعرض صورة ولا تُقبل؛ وتبقى المحفوظة.",
    account_picture_max_kb: "أكبر حجم لملف صورة الملف الشخصي بالكيلوبايت.",
    account_picture_min_px: "أصغر ضلع لصورة الملف الشخصي بالبكسل (لا يُقاس SVG).",
    account_picture_max_px: "أكبر ضلع لصورة الملف الشخصي بالبكسل (لا يُقاس SVG).",
    overview_recent_activity:
      "عند التشغيل: تعرض النظرة العامة آخر أحداث سجل التدقيق لمن يحق له قراءته. عند الإيقاف: لا تعرض شيئًا ولا ترسل اللوحة لها أي بيانات. صفحة سجل التدقيق لا تتأثر.",
    project_pins:
      "عند التشغيل: يثبّت كل شخص المشاريع بنجمة، وتظهر المثبّتة أولًا في قوائمه. عند الإيقاف: لا نجوم، وتبقى التثبيتات محفوظة لوقت لاحق.",
    project_pins_max: "أقصى عدد من المشاريع يثبّته الشخص الواحد.",
    project_tags_max:
      "عدد الوسوم التي يضيفها المسؤول إلى مشروع واحد، لتجميع القائمة وتصفيتها. 0: بلا وسوم (وتبقى المضافة محفوظة).",
    project_card_people:
      "عدد من لديهم وصول ممن يظهرون على بطاقة المشروع، مع +N للباقين. لا يُحسب المسؤولون. 0: لا أحد، ولا ترسلهم اللوحة.",
    project_health_dot:
      "نقطة خضراء أو كهرمانية أو حمراء على كل مشروع، من حالة بيئة الإنتاج وفحوصها، مع الأسباب في تلميحها.",
    health_cache_minutes:
      "تُقرأ الإجراءات المجدولة الفاشلة في قاعدة بيانات الإنتاج مرة واحدة على الأكثر خلال هذه المدة.",
    health_history_days: "أيام السجل التي يعرضها مخطط درجة كل مشروع.",
    health_record_minutes: "تُسجَّل درجة كل مشروع بهذا التواتر لسجلها.",
    health_amber: "الدرجات من هذه القيمة وحتى ما دون الأخضر كهرمانية، والأدنى حمراء.",
    health_green: "الدرجات من هذه القيمة فما فوق خضراء.",
    health_supported_odoo_versions: "تبقي الإصدارات الأحدث الدرجة كاملة، وأقدم إصدار مدعوم 60، والأقدم منه لا شيء.",
    health_certificate_days: "تفقد الأيام الأقل نقاطًا حتى لا يبقى منها شيء عند انتهاء الشهادة.",
    health_growth_percent: "يفقد النمو الأسرع نقاطًا، وتجاوز حصة التخزين لا يبقي شيئًا.",
    health_response_ms: "تفقد الإجابات الأبطأ نقاطًا حتى لا يبقى منها شيء عند أربعة أضعاف هذا الزمن.",
    health_error_percent: "النسبة 0 % تبقي الدرجة كاملة، وهذه النسبة أو أكثر لا تبقي شيئًا.",
    health_restore_test_days: "إعادة بناء بيئة التجهيز من الإنتاج تثبت أن بيانات الإنتاج تُستعاد، وتفقد الأقدم نقاطًا.",
    health_backup_hours: "تفقد النسخ الأقدم نقاطًا حتى لا يبقى منها شيء عند أربعة أضعاف هذا العمر.",
    health_weight_scheduled_actions: "مقدار ما يُحتسب في الدرجة من الإجراءات المجدولة التي فشلت في Odoo، و0 يستبعده.",
    health_weight_updates: "مقدار ما يُحتسب في الدرجة من إصدار أحدث من Odoo بانتظار التحديث أو تحديث فاشل، و0 يستبعده.",
    health_weight_odoo_version: "مقدار ما يُحتسب في الدرجة من هل ما زال إصدار Odoo في البيئة مدعومًا، و0 يستبعده.",
    health_weight_certificate:
      "مقدار ما يُحتسب في الدرجة من الأيام المتبقية في شهادات النطاقات الخاصة بالبيئة، و0 يستبعده.",
    health_weight_growth:
      "مقدار ما يُحتسب في الدرجة من استخدام القرص مقارنة بحصة التخزين ونمو قاعدة البيانات والملفات، و0 يستبعده.",
    health_weight_response_time: "مقدار ما يُحتسب في الدرجة من متوسط زمن الاستجابة خلال الساعة الأخيرة، و0 يستبعده.",
    health_weight_errors: "مقدار ما يُحتسب في الدرجة من نسبة الطلبات التي أجيبت بخطأ خلال الساعة الأخيرة، و0 يستبعده.",
    health_weight_code_checks: "مقدار ما يُحتسب في الدرجة من نتيجة آخر بناء لفرع الإنتاج واختباراته، و0 يستبعده.",
    health_weight_restore_test:
      "مقدار ما يُحتسب في الدرجة من آخر استعادة ناجحة لبيانات الإنتاج (إعادة بناء بيئة التجهيز من الإنتاج)، و0 يستبعده.",
    health_weight_backups: "مقدار ما يُحتسب في الدرجة من عمر آخر نسخة احتياطية، و0 يستبعده.",
    health_score: "درجة من 0 إلى 100 ولون لكل مشروع ولكل فرع إنتاج، مع أهم ثلاثة أمور يجب إصلاحها أولًا.",
    project_quick_actions:
      "فتح Odoo والنشر والسجلات والإعدادات على كل بطاقة مشروع، كلٌّ لمن يسمح له دوره فقط. عند الإيقاف: البطاقة تفتح المشروع فقط.",
    show_resource_figures:
      "إظهار أرقام استهلاك الموارد للمسؤولين (المعالج والذاكرة والطلبات والقرص وزمن الاستجابة ومخططات الخادم) في بطاقات المشاريع والفروع والبيئات وفي النظرة العامة وصفحة البيئة. يراها المسؤولون فقط. عند الإيقاف لا يراها أحد، ولا حتى المسؤولون، وتخلو منها واجهة البرمجة والبث المباشر أيضًا.",
    rate_limiter: 'مكان حفظ عدد الطلبات: "memory".',
    rate_limit_reads_per_minute: "طلبات القراءة في الدقيقة، لكل مستخدم مسجّل الدخول أو عنوان؛ 0: دون حد.",
    rate_limit_changes_per_minute: "الطلبات التي تغيّر شيئًا في الدقيقة، لكل مستخدم أو عنوان؛ 0: دون حد.",
    max_concurrent_requests:
      "الطلبات التي تعالجها اللوحة في وقت واحد؛ ينتظر ما بعدها دوره. 0: دون حد. اللوحة عملية واحدة: معالجة المزيد معًا تبطئ كل طلب فقط.",
    request_queue_seconds:
      'الثواني التي ينتظر فيها الطلب دوره قبل أن يُجاب 503 "مشغول، حاول مجددًا" مع Retry-After دون تنفيذ أي شيء.',
    ask_ai_enabled:
      "عند التفعيل يُرسل سبب الفشل ومقتطفات من السجل ومن كود الفرع إلى المزوّد الذي تستخدمه الإضافة، كلما سأل شخص. تُخفى الأسرار المحتملة أولًا، لكن لا يمكن ضمان ذلك.",
    ask_ai_who: "أدنى مستوى في المشروع. ويجب أن يُسمح له أيضًا بقراءة سجلات الفرع؛ ولا يسأل المشاهدون أبدًا.",
    ask_ai_questions_per_month: "لكل إضافة. 0: لا شيء.",
    ask_ai_tokens_per_month: "المدخلات والمخرجات معًا، لكل إضافة. يتوقف السؤال عند نفادها. 0: لا شيء.",
    ask_ai_tokens_per_question: "المدخلات والمخرجات معًا (من 1000 إلى 10000000).",
    ask_ai_seconds: "من 10 إلى 1800.",
    ask_ai_requests: "من 1 إلى 200.",
    ask_ai_file_calls: "عرض ملفات الفرع أو قراءتها أو البحث فيها (من 0 إلى 1000).",
    ask_ai_per_person_hour: "من 1 إلى 1000.",
    ask_ai_running: "في اللوحة كلها (من 1 إلى 20).",
    ask_ai_log_lines: "أقصى عدد من أسطر الخطوة الفاشلة، مع إخفاء الأسرار (من 1 إلى 2000).",
    ask_ai_keep_days: "تُحذف الأسئلة وإجاباتها بعد هذه المدة (من 1 إلى 3650).",
    plugin_http_timeout_seconds: "طلب واحد من إضافة إلى عنوان تمت الموافقة عليه (من 1 إلى 600).",
    plugin_http_request_kb: "من 1 إلى 16384.",
    plugin_http_answer_kb: "من 1 إلى 16384.",
    mcp_enabled:
      "تجيب اللوحة على ‎/mcp متى كانت إضافة MCP مثبّتة وتعمل. عند الإيقاف: لا وجود لهذا العنوان. وتُرفض هناك دائمًا تغييرات الإنتاج التي تحتاج إلى تأكيد.",
    mcp_plugin:
      "عندما تكون عدة إضافات MCP مثبّتة. وما دامت الإضافة المختارة لا تعمل، لا تحل أخرى محلها ولا وجود لـ ‎/mcp.",
    mcp_requests_per_minute: "يُرفض ما يزيد على ذلك حتى تنتهي الدقيقة (من 1 إلى 10000).",
    mcp_stream_seconds: "تغلق اللوحة الإجابة المتدفقة بعد هذه المدة (من 1 إلى 600).",
    mcp_max_streams: "في كل عملية من عمليات اللوحة (من 1 إلى 64).",
    plugin_log_lines: "أقصى عدد من أسطر السجل تحصل عليه الإضافة في الطلب الواحد، مع إخفاء الأسرار (من 1 إلى 5000).",
    plugin_wait_seconds: "كم يمكن أن ينتظر طلب الإضافة انتهاء مهمة (من 1 إلى 120).",
    support_access:
      "يستطيع المسؤولون الأعلون والمسؤولون منح دعم Sudoo.sh وصولًا مؤقتًا إلى اللوحة؛ عند الإيقاف لا يمكن منحه وينتهي كل وصول قائم.",
    support_access_max_hours: "أطول مدة يمكن منح وصول الدعم لها: تُعرض ساعة ويوم و3 أيام حتى هذا الحد (من 1 إلى 72).",
    share_topology_with_sudoo:
      "يُرسل الخوادم والنسخ وأجزاءها (الحالة والنسخ المتماثلة والمعالج والذاكرة ومعدلات الطلبات والأخطاء) بمعرّفات مستعارة، ليتابعها فريق Sudoo.sh مباشرة. يتطلب تفعيل المتجر. عند الإيقاف: لا يُرسل شيء ويُحذف ما شورك.",
    topology_include_names:
      "يُرسل أيضًا الأسماء الحقيقية للخوادم والمشاريع والنسخ. عند الإيقاف: معرّفات مستعارة قصيرة فقط.",
    topology_interval_seconds: "كم مرة تُرسل لقطة أثناء تفعيل المشاركة (من 30 إلى 300 ثانية).",
    portal_domain:
      "اسم ثانٍ للوحة لعملائك، مثل portal.example.com، موجّه إلى هذا الخادم: هناك لا يسجّل الدخول إلا العملاء ويرون بوابة العملاء. فارغ: يستخدم العملاء عنوان اللوحة.",
    portal_name: "اسم شركتك، يظهر للعملاء أعلى البوابة وفي صفحة تسجيل الدخول إليها؛ فارغ: لا شيء.",
    client_open_hours:
      'المدد المعروضة على العملاء لخيار "افتح لمدة"، بالساعات ومفصولة بفواصل؛ ويمكنهم كتابة مدتهم الخاصة.',
    client_open_max_hours: "أطول مدة يمكن للعميل فتح مشروع أو فرع لها دفعة واحدة، بالساعات.",
    client_closing:
      "إيقاف: يختفي مفتاح الإغلاق من بوابة العميل ويرفض الـAPI الإغلاق. الإغلاق الموجود يبقى حتى يفتحه العميل، والفتح يعمل دائمًا.",
    project_locks:
      "إيقاف: لا يستطيع العميل قفل مشروع كامل. القفل الموجود يبقى حتى يرفعه العميل، ورفع القفل يعمل دائمًا.",
    branch_locks: "إيقاف: لا يستطيع العميل قفل فرع واحد. القفل الموجود يبقى حتى يرفعه العميل، ورفع القفل يعمل دائمًا.",
    closed_projects_shut:
      "تشغيل: من لم يسمح له العميل لا يرى أي مثيل في المشروع المغلق أو المقفل ولا يفتح أي صفحة منه، ويبقى المشروع في القائمة كبطاقة مع زر طلب الوصول. إيقاف: الإغلاق يمنع فقط ما يغيّر المشروع.",
    closed_shut_super_admin:
      "يحتاج الإعداد أعلاه. تشغيل: يُغلق المشروع على المشرفين الأعلى أيضًا ويحتاجون وصول الطوارئ من العميل أو تصريحًا. شغّله عن قصد فقط: فهو يسحب الوصول ممّن يُصلحون اللوحة.",
    lock_reason_min: "يحتاج إعداد المشروع المغلق. أقل عدد أحرف لسبب القفل.",
    client_request_hours: "المدة التي يطلبها طلب الوصول ما لم يغيّرها صاحبه، بالساعات.",
    client_request_max_hours: "أطول مدة يمكن أن يطلبها طلب الوصول ويمنحها العميل، بالساعات.",
    client_request_expire_hours: "الساعات التي تنتهي بعدها مهلة الطلب الذي لم يجب عنه العميل.",
    client_emergency_access:
      "تسمح مشاريع العملاء الجدد بالوصول الطارئ: يمكن لمسؤول أعلى دخول مشروع مغلق لفترة قصيرة بعد ذكر السبب، ويُبلَّغ العميل فورًا. ويمكن لكل عميل إيقافه.",
    client_emergency_minutes: "مدة الوصول الطارئ بالدقائق (من 5 إلى 1440).",
    client_confirmations:
      "يؤكّد العملاء كل تغيير مهم في البوابة برابط لمرة واحدة أو رمز من 6 أرقام يصل إلى بريدهم؛ وينتظر التغيير حتى ذلك. يحتاج إلى إعداد البريد.",
    client_confirm_minutes: "عدد الدقائق التي يعمل فيها رابط التأكيد أو رمزه (من 5 إلى 60).",
    maintenance_default_window:
      "HH:MM-HH:MM بتوقيت اللوحة (يمكن أن تتجاوز منتصف الليل). تبدأ الصيانة التي لم يختر لها أحد موعدًا في بداية أول نافذة مناسبة قبل موعدها الأقصى.",
    maintenance_default_days: "الأيام التي تُفتح فيها النافذة الافتراضية، مفصولة بفواصل: mon,tue,wed,thu,fri,sat,sun.",
    maintenance_tonight_time: 'موعد بداية خيارَي "الليلة" و"عطلة نهاية الأسبوع" (HH:MM).',
    maintenance_weekend_day: 'اليوم الذي يقع فيه خيار "عطلة نهاية الأسبوع".',
    maintenance_choose_hours:
      "عدد الساعات بعد وصول الصيانة التي يمكن خلالها اختيار موعدها؛ ثم تُطبَّق النافذة الافتراضية.",
    maintenance_cutoff_hours:
      "تُطبَّق النافذة الافتراضية أيضًا قبل الموعد الأقصى بهذا العدد من الساعات، إن لم يختر أحد قبل ذلك.",
    maintenance_lead_minutes: "أقرب موعد يمكن أن تبدأ فيه النافذة المختارة، بالدقائق من الآن.",
    maintenance_reminder_hours:
      "رسائل التذكير قبل بدء الصيانة، بالساعات ومفصولة بفواصل (6 على الأكثر)؛ فارغ: بلا تذكير.",
    maintenance_remind_clients: "يتلقى عملاء المشاريع التي تشملها الصيانة رسائلها أيضًا: التخطيط والتذكيرات والنتيجة.",
    maintenance_client_choice: "يمكن للعملاء اختيار الموعد من بوابة العملاء (مع تأكيد بالبريد حين يكون التأكيد مفعّلًا).",
    maintenance_backup_first: "انسخ بيئات الإنتاج والتجهيز احتياطيًا قبل أن تحدّث الصيانة Odoo وPostgreSQL فيها.",
    maintenance_update_wait_hours:
      "المدة التي ينتظر فيها تحديث اللوحة المخطّط الإصدارَ الجديد (sudoo-install update) قبل أن يُعدّ فاشلًا.",
    update_release_source:
      "متوقف: لا يخرج شيء من اللوحة. GitHub: تقرأ اللوحة قائمة الإصدارات العامة للمستودع أدناه، للقراءة فقط، لتخبر المسؤولين الأعلى بوجود إصدار جديد.",
    update_release_repo: "المستودع، بصيغة المالك/الاسم، الذي تُقرأ إصداراته العامة.",
    update_auto_rule:
      "متوقف: يبدأ مسؤول أعلى كل تحديث. نافذة: يُخطَّط كل تحديث فرعي أو إصلاحي لأقرب نافذة صيانة افتراضية.",
    update_auto_major:
      "متوقف: ينتظر التحديث الرئيسي دائمًا تأكيد مسؤول أعلى مهما كانت القاعدة. مفعّل: يعمل في النافذة الافتراضية دون تأكيد.",
    sales_lease_grace_hours:
      "بعد انتهاء عقد Sudoo.sh، تستمر الطلبات والحجوزات والاشتراكات هذه المدة، ثم تصبح للقراءة فقط. البيئات العاملة تستمر دائمًا.",
    sales_company_heads_max: "حسابات العملاء في المشروع التي تقود شركة العميل: تصلها رسائل الاشتراك وصفحة الانتهاء.",
    subscription_retention_days:
      "يمكن إعادة تفعيل الاشتراك المنتهي خلال هذه المدة بعد نهايته؛ وبعدها يُرفض. لا يُحذف شيء جديد.",
    mail_arabic_digits: "كتابة تواريخ الرسائل العربية بالأرقام الهندية؛ عند الإيقاف: الأرقام الغربية.",
    orders_separate_approvers: "من كان في مرحلة مالية وأخرى تقنية يوافق على إحداهما فقط.",
    orders_install_on_approval:
      "تثبيت الوحدات المبيعة (بعد نسخة احتياطية) فور موافقة المرحلة الأخيرة؛ عند الإيقاف يبدأه أحد المسؤولين.",
    demo_minutes: "مدة العرض المحجوز ما لم يحدد الحجز غيرها.",
    demo_slot_minutes: "تُعرض أوقات العروض كل هذا العدد من الدقائق: 30 تعطي 09:00 و09:30...",
    demo_days_ahead: "أقصى مدة مسبقة لحجز عرض.",
    demo_reminder_hours: "تذكيرات للعميل والمختص، بالساعات، مفصولة بفواصل (6 على الأكثر)؛ الفراغ: لا شيء.",
    demo_working_hours: "للمختصين الذين لا ساعات لهم: مثل mon-fri 09:00-17:00 بتوقيت اللوحة؛ عدة فترات مفصولة بفواصل.",
    demo_ready_email:
      "عند التشغيل: حين تجهز بيئة العرض، يتلقى العميل الذي طلبها (أو من حجزها) رسالة واحدة فيها عنوانها وموعد انتهائها ورابط صفحة العروض.",
    demo_instance_days: "تُحذف بيئة العرض المنشأة من منتج بعد هذا العدد من الأيام من إنشائها؛ 0 يُبقيها.",
    demo_sources:
      "مفصولة بفواصل: product (كود منتج) وbranch (فرع من مستودع مشروع) وplain (أودو عادي في مشروع عادي جديد). فارغة: بلا بيئات عرض.",
    sales_trial_days: "حين لا يذكرها الطلب (يرسل المتجر مدته)؛ تنتهي التجربة بنهاية يومها الأخير.",
    subscription_reminder_days:
      "رسائل إلى رئيس شركة العميل قبل النهاية، بالأيام، مفصولة بفواصل (3.5 نصف أسبوع)؛ الفراغ: لا شيء.",
    subscription_daily_reminders: "بعد آخرها، رسالة أخرى كل يوم حتى النهاية.",
    subscription_end_action: "دائمًا بعد نسخة احتياطية: إزالة الوحدات المبيعة، أو إيقاف البيئة مؤقتًا، أو كلاهما.",
    subscription_check_minutes: "كم مرة ترسل اللوحة التذكيرات المستحقة وتنفّذ النهايات.",
    suggestions_enabled: "اللوحة التي يقترح فيها موظفو الشركة الأفكار ويصوّتون ويعلّقون.",
    shell_enabled:
      "يستطيع من يسمح له دوره فتح طرفية داخل Odoo أو قاعدة البيانات في البيئة من اللوحة (تبويب الطرفية)؛ عند الإيقاف لا يستطيع أحد ذلك، وتُغلق الطرفيات المفتوحة.",
    profiler_enabled:
      "يستطيع من يسمح له دوره تسجيل ما تقضي فيه عمليات Odoo في البيئة وقتها (تبويب الأدوات)؛ عند الإيقاف لا يستطيع أحد ذلك.",
    profiler_roles:
      'من يمكنه تسجيل تحليل الأداء: "admins" (المسؤولون الأعلون والمسؤولون)، أو "maintainers" (ومعهم مشرفو الصيانة)، أو "developers" (ومعهم المطوّرون). لا يستطيع المشاهدون ذلك أبدًا.',
    profiler_production:
      "يمكن تسجيل تحليل أداء بيئات الإنتاج (ويُؤكَّد كل تسجيل عند بدئه)؛ عند الإيقاف: بيئات التجهيز والتطوير فقط.",
    profiler_max_minutes: "أطول تسجيل بالدقائق؛ يختار المستخدمون من دقيقة واحدة حتى هذا الحد.",
    profiler_keep: "عدد التسجيلات المحفوظة لكل بيئة؛ يُحذف الأقدم عند حفظ تسجيل جديد.",
    profiler_rate: "عدد العيّنات المأخوذة في الثانية من كل عملية Odoo أثناء التسجيل.",
    profiler_image:
      "حزمة فيها py-spy تسجّل تحليل الأداء، باسمها في السجل العام. إن تُركت فارغة تبني اللوحة حزمة من python:3.12-slim ونسخة مثبّتة من py-spy يُتحقق من بصمتها، عند أول حاجة إليها.",
    audit_export_max_rows: "أقصى عدد إدخالات في تصدير واحد لسجل التدقيق (CSV أو XLSX)؛ ويغطي التصدير سنة على الأكثر.",
    shell_roles:
      'من يمكنه فتح طرفية في Odoo الخاص بالبيئة: "admins" (المسؤولون الأعلون والمسؤولون) أو "maintainers" (ومعهم مشرفو الصيانة) أو "developers" (ومعهم المطوّرون). لا يستطيع المشاهدون ذلك أبدًا، ولـ psql إعداده الخاص أدناه. ولا تستطيع مصفوفة أدوار المشروع إلا تضييق ذلك.',
    shell_production:
      'الطرفيات في بيئات الإنتاج: "off" (لا أحد) أو "super_admins" (المسؤولون الأعلون فقط) أو "allowed" (من يمكنه فتح الطرفيات في البيئات الأخرى). ويُطلب تأكيد كل طرفية عند فتحها.',
    shell_psql_roles:
      "من يمكنه فتح psql (أوامر SQL على قاعدة البيانات كلها) في بيئات التجهيز والتطوير. لا يشمل أبدًا أحدًا لا يسمح له «من يمكنه فتح طرفية»: لإعطائه للمطوّرين اختر المطوّرين في الإعدادين. ولا يشمل المشاهدين أبدًا.",
    shell_psql_production_roles:
      "من يمكنه فتح psql في بيئات الإنتاج. لا يشمل أبدًا أحدًا لا تسمح له الإعدادات الثلاثة أعلاه: ما دامت طرفيات الإنتاج للمسؤولين الأعلين فقط فكذلك psql.",
    shell_root:
      "يستطيع المسؤولون الأعلون فتح طرفية Odoo بصلاحيات root (وتبقى صلاحيات النظام الإضافية منزوعة)؛ عند الإيقاف تعمل كل طرفية باسم مستخدم Odoo نفسه.",
    shell_pip_protect_system:
      "في طرفية Odoo يعمل pip install دون خيارات ويثبّت لتلك البيئة وحدها. عند التشغيل: يضيف pip مكتبات لكنه لا يستبدل مكتبة موجودة في صورة Odoo.",
    shell_requires_2fa:
      "يتطلب فتح طرفية حسابًا فيه عامل ثانٍ وتأكيدًا حديثًا للهوية، كما في الدخول باسم مستخدم؛ عند الإيقاف يقرر الدور والمشروع وحدهما.",
    shell_idle_minutes: "تُغلق الطرفية إذا لم يكتب فيها أحد طوال هذه المدة.",
    shell_max_minutes: "أطول مدة تبقى فيها الطرفية مفتوحة، ثم تُغلق (ويمكن فتح طرفية جديدة).",
    shell_max_per_user: "عدد الطرفيات التي يمكن لشخص واحد فتحها في وقت واحد.",
    shell_max_per_instance: "عدد الطرفيات المفتوحة في بيئة واحدة في وقت واحد.",
    shell_ticket_seconds: "عدد الثواني التي تبقى فيها تذكرة الاتصال ذات الاستخدام الواحد صالحة لفتح طرفية جديدة.",
    shell_recording:
      'تسجيل ما يظهر في الطرفيات (ولا يُسجَّل ما يُكتب أبدًا): "off" أو "production" (طرفيات بيئات الإنتاج وطرفيات root) أو "all". التسجيلات مشفّرة، ولا يشغّلها إلا المسؤولون الأعلون.',
    shell_recording_days: "عدد الأيام التي تُحفظ فيها التسجيلات وقائمة الطرفيات السابقة.",
    shell_recording_max_mb: "أكبر حجم لتسجيل طرفية واحدة بالميغابايت؛ وتُغلق الطرفية حين يبلغ تسجيلها هذا الحجم.",
    shell_recordings_total_mb: "المساحة التي يمكن أن تشغلها كل تسجيلات الطرفيات معًا بالميغابايت؛ ويُحذف الأقدم أولًا.",
    mail_catcher_retention_days: "عدد الأيام التي يُحفظ فيها البريد الملتقط من بيئات التجهيز والتطوير.",
    mail_catcher_max_messages: "عدد الرسائل المحفوظة لكل بيئة في ملتقط البريد؛ ويُحذف الأقدم أولًا.",
    mail_catcher_max_mb: "المساحة التي يمكن أن يشغلها البريد الملتقط لبيئة واحدة بالميغابايت؛ ويُحذف الأقدم أولًا.",
    mail_catcher_max_message_mb: "أكبر رسالة يقبلها ملتقط البريد بالميغابايت؛ وتُرفض الأكبر منها.",
    mail_catcher_release:
      "يمكن للمسؤولين إطلاق رسالة ملتقطة: إرسال نسخة منها من عنوان اللوحة نفسها إلى عنوان يكتبونه (مع تسجيل ذلك في سجل التدقيق)؛ وعند التعطيل لا يستطيع ذلك أحد.",
    production_mail_switch:
      "يُظهر تبويب الإعدادات لبيئة الإنتاج بريدها الصادر ومفتاح مسموح / موقوف (للمشرفين العامين والمسؤولين)؛ ولا يتغير شيء حتى يستخدمه أحد. عند التعطيل لا يظهر أيٌّ منهما.",
    production_mail_stale_hours:
      "قبل السماح بالبريد الصادر من جديد، يمكن إسقاط الرسائل المنتظرة الأقدم من هذا العدد من الساعات (خيار يُعرض، لا يحدث تلقائيًا أبدًا).",
    production_mail_block_alert_hours:
      "عدد الساعات التي يمكن أن يبقى فيها البريد الصادر لبيئة إنتاج موقوفًا قبل إرسال تنبيه وظهور ملاحظة في صفحتها؛ 0: بلا تنبيه. لا يُسمح به من جديد تلقائيًا أبدًا.",
    kubernetes_mail_egress:
      "يسمح لـ Odoo في بيئة على Kubernetes (تجريبي) بالاتصال بخادم البريد الصادر أعلاه (عنوانه ومنفذه) دون أي عنوان آخر. متوقف افتراضيًا. يصل التغيير إلى البيئة في المرة التالية التي تُشغَّل فيها أو تُحدَّث.",
    server_name: "اسم الخادم الرئيسي في صفحة الخوادم وعلى بيئاته.",
    server_region: "منطقة الخادم الرئيسي، مثل Frankfurt أو eu-central.",
    servers_panel_url:
      "العنوان الذي تصل منه وكلاء الخوادم الأخرى إلى هذه اللوحة (https://...). فارغ: عنوان اللوحة العام نفسه. يُكتب في كل رمز انضمام جديد.",
    servers_join_code_minutes: "مدة عمل رمز الانضمام لخادم جديد؛ ويعمل مرة واحدة.",
    servers_heartbeat_seconds: "كم مرة يرسل كل وكيل تقريرًا ببيئاته ومهامه وأرقامه وسعته.",
    servers_offline_seconds: "يظهر الخادم غير متصل إذا لم يرسل وكيله تقريرًا طوال هذه المدة.",
    servers_request_seconds: "مدة انتظار اللوحة لرد الوكيل على طلب.",
    servers_wait_minutes:
      "مدة انتظار مهمة على خادم آخر للوحة الرئيسية حين تحتاجها (رمز GitHub لشيفرة خاصة) قبل أن تفشل.",
    servers_package_retry_times:
      "كم مرة يعيد وكيل الخادم محاولة تنزيل حزمته بعد الفشل، قبل أن ينتظر اتصاله التالي باللوحة. ولا تُعاد المحاولة لحزمة رُفضت بسبب توقيعها أو بصمتها أو إصدارها.",
    servers_package_retry_seconds: "مدة انتظار الوكيل قبل أول إعادة محاولة؛ وكل مهلة ضعف التي قبلها.",
    servers_package_retry_max_minutes: "أطول مدة ينتظرها الوكيل بين محاولتين.",
    servers_instances_kept: "عدد البيئات التي تحفظها اللوحة مما يرسله خادم واحد؛ ولا يؤخذ باقي التقرير الأكبر من ذلك.",
    servers_report_kb: "أكبر وصف لبيئة أو مهمة واحدة يرسله خادم؛ ولا يُحفظ ما هو أكبر.",
    servers_log_entries_per_day:
      "إدخالات السجل التي تأخذها اللوحة من خادم واحد في اليوم؛ وما زاد يُترك حتى اليوم التالي، ويذكر السجل ذلك مرة واحدة.",
    move_max_backup_gb: "لا تُنقل بيئة نسختها الاحتياطية أكبر من ذلك.",
    move_chunk_mb: "حجم كل جزء من النسخة الاحتياطية المنسوخة بين الخوادم.",
    move_at_once: "عدد عمليات النقل بين الخوادم التي يمكن تشغيلها في وقت واحد.",
    move_health_seconds: "مهلة استجابة البيئة المنقولة على خادمها الجديد قبل التراجع عن النقل.",
    docs_url: "إلى أين تذهب روابط التوثيق في لوحة المساعدة (https).",
    support_url:
      "إلى أين يأخذ زر التواصل مع الدعم عندما لا تكون اللوحة مرتبطة بحساب Sudoo.sh: عنوان https:// أو عنوان mailto:؛ وإن كان فارغًا فرسالة بريد إلى عنوان التواصل أعلاه.",
    hub_support_url: "مكتب المساعدة الذي يفتحه زر التواصل مع الدعم عندما تكون اللوحة مرتبطة بحساب Sudoo.sh (https).",
    plan_pricing_url: "حيث ترسل اللوحة الناس لمقارنة خطط Sudoo.sh: الإعدادات، الخطة، وكل رسالة عن حدّ الخطة (https).",
    plan_account_url:
      "موقع الحساب حيث تُدار خطة الحساب المرتبط، وحيث تُختار فروع الإنتاج التي تبقى بعد تخفيض الخطة (https).",
    max_instances: "أقصى عدد للبيئات على هذا الخادم؛ 0: دون حد.",
    max_instances_per_user: "البيئات التي يمكن أن يملكها مستخدم واحد (أو رمز API)؛ 0: دون حد.",
    create_cooldown_minutes: "الدقائق التي يجب أن ينتظرها المستخدم بين عمليتي إنشاء؛ 0: دون انتظار.",
    max_initial_modules:
      "كم وحدة يمكن اختيارها لتثبيتها في قاعدة بيانات البيئة الجديدة (بيئة جديدة وإنشاء بيئة). ويثبّت Odoo اعتمادياتها أيضًا.",
    capacity_reserve_mb:
      "الذاكرة المتروكة حرة لنظام التشغيل وخدمات الخادم نفسه، بالـ MB ‏(تُضاف إليها نسبة capacity_reserve_percent من ذاكرة الخادم).",
    capacity_reserve_percent: "الذاكرة المتروكة حرة لنظام التشغيل وخدمات الخادم نفسه، نسبةً مئوية من ذاكرة الخادم.",
    capacity_instance_memory_mb: "الذاكرة التي تُحسب لبيئة عاملة ما دامت لم تُقس أي بيئة بعد، بالـ MB.",
    capacity_warning_percent: "نسبة استخدام ذاكرة الخادم التي تنبّه لوحة المعلومات ابتداءً منها إلى أن البيئات قد تبطؤ.",
    resources_max_odoo_workers:
      "أقصى ما يضبطه مالك المشروع لكل مشروع أو فرع، والمسؤول لبيئة واحدة؛ 0: دون حد أقصى. لا تتقيد به القيم الافتراضية للمراحل.",
    resources_max_odoo_cron_threads:
      "أقصى ما يضبطه مالك المشروع لكل مشروع أو فرع؛ 0: دون حد أقصى. لا تتقيد به القيم الافتراضية للمراحل ولا حدود البيئة الخاصة.",
    resources_max_odoo_limit_memory_soft_mb:
      "أقصى ما يضبطه مالك المشروع لكل مشروع أو فرع؛ 0: دون حد أقصى. لا تتقيد به القيم الافتراضية للمراحل ولا حدود البيئة الخاصة.",
    resources_max_odoo_limit_memory_hard_mb:
      "أقصى ما يضبطه مالك المشروع لكل مشروع أو فرع؛ 0: دون حد أقصى. لا تتقيد به القيم الافتراضية للمراحل ولا حدود البيئة الخاصة.",
    resources_max_odoo_limit_time_cpu:
      "أقصى ما يضبطه مالك المشروع لكل مشروع أو فرع؛ 0: دون حد أقصى. لا تتقيد به القيم الافتراضية للمراحل ولا حدود البيئة الخاصة.",
    resources_max_odoo_limit_time_real:
      "أقصى ما يضبطه مالك المشروع لكل مشروع أو فرع؛ 0: دون حد أقصى. لا تتقيد به القيم الافتراضية للمراحل ولا حدود البيئة الخاصة.",
    resources_max_odoo_limit_time_real_cron:
      "أقصى ما يضبطه مالك المشروع لكل مشروع أو فرع؛ 0: دون حد أقصى. لا تتقيد به القيم الافتراضية للمراحل ولا حدود البيئة الخاصة.",
    resources_max_odoo_memory_limit:
      "أقصى ما يضبطه مالك المشروع لكل مشروع أو فرع؛ 0: دون حد أقصى. لا تتقيد به القيم الافتراضية للمراحل ولا حدود البيئة الخاصة.",
    resources_max_odoo_cpu_limit:
      "أقصى ما يضبطه مالك المشروع لكل مشروع أو فرع؛ 0: دون حد أقصى. لا تتقيد به القيم الافتراضية للمراحل ولا حدود البيئة الخاصة.",
    resources_max_db_memory_limit:
      "أقصى ما يضبطه مالك المشروع لكل مشروع أو فرع؛ 0: دون حد أقصى. لا تتقيد به القيم الافتراضية للمراحل ولا حدود البيئة الخاصة.",
    resources_max_db_cpu_limit:
      "أقصى ما يضبطه مالك المشروع لكل مشروع أو فرع؛ 0: دون حد أقصى. لا تتقيد به القيم الافتراضية للمراحل ولا حدود البيئة الخاصة.",
    resources_max_db_max_connections:
      "أقصى ما يضبطه مالك المشروع لكل مشروع أو فرع؛ 0: دون حد أقصى. لا تتقيد به القيم الافتراضية للمراحل ولا حدود البيئة الخاصة.",
    resources_computed_limits:
      "مع عمّال يضبطهم مشروع أو فرع ودون حد مضبوط لـ Odoo، يُعطى Odoo ذاكرة = الأساس + (العمّال + عمّال المهام المجدولة) × ذاكرة العامل قبل استبداله، وأنوية = الأكبر من 1 وعدد العمّال.",
    resources_base_memory_mb: "ذاكرة Odoo إلى جانب عمّاله، في الحد المحسوب.",
    resource_sizes:
      "أحجام مسمّاة تظهر كاختصار في بطاقة الموارد: الاسم=أنوية:ذاكرة، مفصولة بفواصل (مثل Small=1:1g, Medium=2:2g). الحجم يملأ حقلي أنوية Odoo وذاكرته فقط.",
    resources_reservation_check:
      "رفض تغيير الموارد، أو بيئة جديدة، يرفع الذاكرة المحجوزة لكل البيئات فوق ما يستطيع الخادم توفيره لها. الإنقاص مسموح دائمًا.",
    capacity_overcommit:
      "تتوقف بيئات التجهيز والتطوير مؤقتًا حين لا تُستخدم، فلا تُحتسب من ذاكرتها محجوزةً إلا هذه النسبة (من 0 إلى 1)؛ ويُحتسب الإنتاج كاملًا.",
    right_size_advice:
      "تقول بطاقة موارد البيئة متى يكون حد الذاكرة أو المعالج أعلى بكثير من الذروة المقيسة أو يكاد يُبلغ، وأي قيمة تناسب. لا يتغير شيء حتى يطبّقه شخص. عند الإيقاف: لا يُقال شيء ولا تُحفظ الذروات.",
    right_size_period_days:
      "عدد أيام الذروات المحفوظة لكل ساعة والمنظور إليها (من 1 إلى 90)؛ يُحذف الأقدم. ولا تحتاج النصيحة أبدًا إلى أيام أكثر منها.",
    right_size_min_days:
      "الأيام التي تُقاس فيها بيئة التجهيز أو التطوير بالحدود نفسها أولًا. تغيير حدودها يبدؤها من جديد.",
    right_size_min_days_production: "الأمر نفسه لبيئة الإنتاج، والنصح فيها أكثر حذرًا.",
    right_size_measured_percent: "البيئة التي نامت أو توقفت أكثر من باقي المدة لا تُعطى نصيحة.",
    right_size_margin_percent: "يُضاف إلى الذروة المقيسة في القيمة المنصوح بها للتجهيز والتطوير.",
    right_size_margin_percent_production: "يُضاف إلى الذروة المقيسة في القيمة المنصوح بها للإنتاج.",
    right_size_nearly_full_percent: "النسبة من الحد التي تُعد الذروة عندها على وشك بلوغه، فيُنصح بحد أعلى.",
    right_size_saving_percent: "لا يُنصح بحد أدنى إلا حين يقل عن الحد المضبوط بهذه النسبة على الأقل.",
    right_size_min_db_memory_mb: "أقل ذاكرة يُنصح بها لقاعدة بيانات بيئة.",
    right_size_min_odoo_cores: "أقل عدد من أنوية المعالج يُنصح به لـ Odoo في بيئة.",
    right_size_min_db_cores: "أقل عدد من أنوية المعالج يُنصح به لقاعدة بيانات بيئة.",
    storage_measure_minutes: "الدقائق بين قياسين لقاعدة بيانات البيئة وملفاتها (أثناء عملها).",
    storage_quota_gb_production:
      "حصة مرنة لبيئة الإنتاج (قاعدة البيانات + الملفات)؛ 0: دون حصة. تنبيهات فقط: لا يُرفض شيء.",
    storage_quota_gb_staging: "حصة مرنة لبيئة التجهيز؛ 0: دون حصة.",
    storage_quota_gb_development: "حصة مرنة لبيئة التطوير؛ 0: دون حصة.",
    storage_warning_percent: "النسبة من الحصة التي تُعرض البيئة ابتداءً منها قريبةً من الامتلاء ويُنبَّه عنها.",
    alert_storage: "نبّه حين تبلغ البيئة storage_warning_percent من حصة تخزينها، وحين تتجاوزها (الإنتاج: كل يوم).",
    max_running_instances:
      "أقصى عدد للبيئات العاملة في وقت واحد: يُرفض إنشاء بيئة أخرى أو تشغيلها؛ 0: لا رفض أبدًا، تنبيه فقط. لا ترفض بيئات الإنتاج بهذا الحد أبدًا.",
    max_running_non_production_per_user:
      "عدد البيئات غير الإنتاجية التي يجوز لشخص واحد تشغيلها أو بدؤها في وقت واحد (التي أنشأها)؛ تُرفض الزيادة. 0: بلا حد. يستطيع المسؤول تحديد رقم آخر لشخص في صفحته. لا تُحسب بيئات الإنتاج ولا تُرفض أبدًا.",
    slot_store_wait_seconds:
      "الثواني التي ينتظرها تشغيل بيئة ليتحقق من حد البيئات العاملة ويسجّل أنه يحجز موضعًا، أو تنتظرها مهمة لتسجّل أنها انتهت، قبل أن يُرفض التشغيل (حاول مجددًا) أو يُعاد التسجيل. ارفعها فقط إذا كانت قاعدة البيانات بطيئة.",
    capacity_queue:
      "عند بلوغ حد البيئات العاملة تنتظر البيئة غير الإنتاجية الجديدة أو تشغيلها في طابور وتبدأ تلقائيًا عند توفر مكان بدل أن تُرفض. لا يدخل الإنتاج الطابور أبدًا.",
    gateway_mode:
      'مكان عمل البوابات: "service" ‏(خدمتها الخاصة sudoo-gateway: تبقى البيئات تجيب أثناء إعادة تشغيل اللوحة؛ وتخدمها اللوحة بنفسها ما دامت تلك الخدمة لا تعمل) أو "embedded" ‏(داخل عملية اللوحة، كما قبل 3.0).',
    gateway_takeover_seconds:
      "وضع service: الثواني التي يمكن ألا تجيب فيها خدمة البوابة اللوحةَ قبل أن تخدم اللوحة البيئات بنفسها (فورًا إن توقفت الخدمة توقفًا عاديًا).",
    gateway_max_upload_mb: "أكبر محتوى طلب يمكن أن يرسله زائر إلى بيئة (عمليات الرفع والاستيراد)، بالـ MB.",
    gateway_idle_timeout_seconds:
      "الثواني التي يمكن ألا يرسل فيها الزائر شيئًا أثناء إرسال محتوى طلب قبل أن تتخلى البوابة.",
    gateway_websocket_max_message_mb: "أكبر رسالة WebSocket واحدة تمر إلى بيئة أو منها، بالـ MB.",
    access_rules_beta:
      "قواعد الوصول إلى الإنتاج (تجريبي): تتيح لبيئات الإنتاج تحديد من يمكنه فتحها حسب الدولة والعنوان. عند الإيقاف تُخفى الميزة ولا تُطبَّق أي قاعدة (وتُحفظ القواعد الموجودة).",
    access_rules_geo_missing:
      "عند غياب قاعدة بيانات الدول: `open` يسمح بمرور جزء الدولة من القاعدة (مع تحذير في اللوحة)، و`closed` لا يُدخل أحدًا عبر الدولة (وتبقى قواعد العناوين والتصاريح تعمل).",
    access_rules_geo_download:
      "نزّل قاعدة بيانات الدول DB-IP Lite مرة كل شهر ما دامت قواعد الوصول مفعّلة. عند الإيقاف لا يُنزَّل شيء، ويبقى الجدول الموجود مستخدمًا.",
    access_rules_geo_url:
      "العنوان الذي تُنزَّل منه قاعدة بيانات الدول الشهرية (يُملأ `{year}` و`{month}`)؛ عنوان https:// لملف CSV للدول من DB-IP، مضغوط بـ `gzip` أو غير مضغوط.",
    access_rules_geo_max_age_days:
      "تكون قاعدة بيانات الدول قديمة إذا مضى على بنائها أكثر من هذا العدد من الأيام. وما دامت قواعد الوصول مفعّلة وهي مفقودة أو قديمة يرى المسؤولون تنبيهًا دائمًا.",
    access_rules_pass_hours:
      "المدة التي يسمح فيها التصريح الممنوح عند فتح بيئة إنتاج من اللوحة بمرور المتصفح عبر قواعد الوصول، بالساعات.",
    access_rules_max_used_passes:
      "عدد التصاريح المستعملة التي تحفظها البوابة في وقت واحد حتى ينتهي كل منها. عند بلوغه لا يُقبل تصريح جديد حتى ينتهي بعضها.",
    access_rules_show_ip: "اعرض للزوار عنوانهم الكامل في صفحة الحجب (تُعرض دولتهم دائمًا).",
    access_rules_contact: "السطر الذي يقول في صفحة الحجب بمن يُتواصل؛ فارغ: يُبنى من اسم جهة التواصل وهاتفها وبريدها.",
    gateway_header_timeout_seconds: "الثواني المتاحة لاتصال الزائر لإرسال ترويسات الطلب (ويبقى مفتوحًا خلال الخمول).",
    gateway_max_connections: "اتصالات الزوار المفتوحة في وقت واحد إلى بوابة بيئة واحدة؛ وما زاد يُجاب بـ 503.",
    gateway_max_connections_total: "اتصالات الزوار المفتوحة في وقت واحد إلى كل البوابات معًا؛ وما زاد يُجاب بـ 503.",
    custom_domains:
      'النطاقات المخصصة للبيئات: "off" أو "acme" ‏(تجيب البوابة على المنفذين 80 و443 وتحصل على شهادة لكل نطاق من جهة ACME مثل Let\'s Encrypt) أو "external" ‏(شيء أمامها، مثل نفق Cloudflare أو وكيل خاص بك، يتولى https؛ واللوحة تسجّل النطاقات فقط).',
    acme_directory:
      'جهة ACME: "production" ‏(Let\'s Encrypt) أو "staging" ‏(جهة الاختبار لدى Let\'s Encrypt: شهادات لا تثق بها المتصفحات، للتجربة) أو عنوان https لدليل ACME آخر.',
    acme_email: "بريد التواصل المعطى لجهة ACME؛ فارغ: ADMIN_CONTACT_EMAIL، أو لا شيء.",
    certificate_renew_days: "جدّد الشهادة قبل انتهائها بهذا العدد من الأيام.",
    certificate_retry_max_hours: "أطول انتظار بين محاولتين بعد تعذّر إصدار شهادة.",
    domains_per_instance: "النطاقات المخصصة التي يمكن أن تكون لبيئة واحدة؛ 0: لا شيء.",
    domain_dns_target:
      "الاسم (أو العنوان) الذي تشير إليه النطاقات المخصصة؛ فارغ: PUBLIC_HOST. يُعرض الاسم سجلَّ CNAME، والعنوان سجلَّ A أو AAAA.",
    domain_dns_timeout_seconds: "الثواني التي قد يستغرقها استعلام DNS عن نطاق مخصص.",
    domain_http_probe: "قبل طلب شهادة، تحقق من أن النطاق يصل إلى هذا الخادم عبر http ‏(المنفذ 80)، كما ستفعل جهة ACME.",
    managed_subdomains:
      "امنح كل بيئة اسمًا تحت نطاق Sudoo.sh حين يتيحه حسابك في Sudoo.sh. عند التعطيل: لا يُطلب اسم ولا يُخدم أي اسم، وتُحرَّر الأسماء المحجوزة مع بيئاتها.",
    managed_subdomain_company:
      "جزء الشركة في الأسماء، يُطلب مع أول اسم للحساب؛ وإن كان فارغًا يصنعه Sudoo.sh من اسم شركتك. ولا يتغير بعد ذلك.",
    managed_subdomains_check_minutes:
      "كم مرة تقارن اللوحة البيئات بأسمائها (تُعالج البيئات الجديدة وتغييرات الفروع فورًا).",
    domain_http_port: "المنفذ الذي تجيب عليه البوابة للنطاقات المخصصة عبر http.",
    domain_https_port: "المنفذ الذي تجيب عليه البوابة للنطاقات المخصصة عبر https.",
    panel_port: "منفذ اللوحة: تستمع عليه خدمة الويب (sudoo-web).",
    api_port: "منفذ الواجهة الخلفية (127.0.0.1 فقط)؛ تحوّل إليه خدمة الويب.",
    events_port: "منفذ بث الأحداث المباشرة (127.0.0.1 فقط).",
    gateway_port_start: "أول منفذ للبوابات (واحد لكل بيئة).",
    odoo_port_start: "أول منفذ لـ Odoo ‏(واحد لكل بيئة، 127.0.0.1 فقط).",
    idle_hours: "أوقف البيئة مؤقتًا بعد هذا العدد من الساعات دون زيارات؛ 0: أبدًا.",
    forgotten_pause_minutes:
      "أوقف البيئة مؤقتًا (عدا الإنتاج) إذا توقف Odoo فيها دون خطأ وبقيت قاعدة بياناتها وحدها تعمل، بعد مرور هذا العدد من الدقائق على الحالتين؛ 0: أبدًا.",
    premium_auto_install:
      "تُثبَّت الميزات المتقدمة التي تشملها خطتك وتُحدَّث بعد كل ترخيص موقّع. عند الإيقاف: فقط حين تضغط «افحص الآن».",
    premium_check_hours: "كم مرة تسأل اللوحة Sudoo.sh عن إصدارات أحدث من الميزات المتقدمة لديها.",
    premium_retry_minutes: "بعد فشل فحص أو عدم جاهزية ميزة، تنتظر اللوحة هذه المدة قبل أن تسأل مجددًا.",
    premium_watch_minutes: "كم مرة تُفحص ملفات كل ميزة متقدمة وتوقيعها وربطها من جديد.",
    premium_binding_renew_days:
      "ترتبط الميزة المتقدمة بهذا الخادم لمدة؛ وتطلب اللوحة ربطًا جديدًا قبل انتهائه بهذا العدد من الأيام.",
    premium_max_package_mb: "ترفض اللوحة أي حزمة متقدمة أكبر من هذا.",
    public_ipv4:
      "يُرسَل إلى Sudoo.sh لتشير النطاقات الفرعية المُدارة إلى هذا الخادم. فارغ: العنوان الذي يرسل منه الخادم، إن كان عامًا.",
    public_ipv6: "الشيء نفسه لـ IPv6. فارغ: العنوان الذي يرسل منه الخادم، إن كان عامًا.",
    auto_pause: "تتوقف البيئات الجديدة مؤقتًا عند الخمول (ويمكن لكل بيئة تغيير ذلك).",
    auto_update: "تجلب البيئات الجديدة الشيفرة الجديدة تلقائيًا.",
    auto_upgrade: "تُرقّي البيئات الجديدة الوحدات المتغيّرة بعد التحديث.",
    delete_after_days:
      "مدة البقاء الافتراضية للبيئة الجديدة، بالأيام؛ 0: إبقاء. هي بداية المدة: يُحسب تاريخ الانتهاء من لحظة الإنشاء، ويمكن لكل شخص اختيار مدة أخرى عند الإنشاء.",
    max_production_instances: "البيئات التي يمكن أن تكون في مرحلة الإنتاج في الوقت نفسه؛ 0: دون حد.",
    production_auto_update:
      "تجلب بيئات الإنتاج الجديدة الشيفرة الجديدة تلقائيًا (متوقف: تحديثات فقط حين يطلبها أحد، أو بعد تفعيلها للبيئة).",
    staging_mask_rules_max: "عدد القواعد (النموذج والحقل والنوع) التي يمكن لمشروع إضافتها إلى القواعد المعتادة.",
    staging_mask_personal_data:
      "تأخذ الأسماء والعناوين البريدية والهواتف والعناوين والحسابات المصرفية والأرقام الضريبية والملاحظات قيمًا وهمية ثابتة في النسخة، قبل أن يتمكن أحد من فتحها. ويمكن لكل مشروع تغيير ذلك.",
    staging_delete_after_days: "مدة البقاء الافتراضية لبيئة التجهيز الجديدة، بالأيام؛ 0: إبقاء.",
    expiry_extend_max_days:
      "أكثر عدد أيام يمكن لمن ليس لديه صلاحية التمديد دون حدود (instances.extend_unlimited) إضافته في تمديد واحد؛ 0: دون حد.",
    expiry_extend_max_count: "عدد المرات التي يمكن لمن ليس لديه هذه الصلاحية تمديد بيئة واحدة فيها؛ 0: دون حد.",
    expiry_extend_presets: "التمديدات التي تعرضها قائمة التمديد، بالأيام، مفصولة بفواصل (ويمكن إدخال رقم آخر).",
    deleted_history_days:
      "المدة التي يتذكر فيها تبويب «المحذوفة» بيئة محذوفة (من حذفها، أو أن مدتها انتهت)؛ 0: لا يُحفظ شيء.",
    expiry_card_days: "تعرض الصفحة الرئيسية البيئات التي تنتهي مدتها خلال هذا العدد من الأيام.",
    expiry_card_rows: "أكبر عدد من البيئات تعرضه الصفحة الرئيسية بوصفها تنتهي قريباً.",
    expiry_warning_days: "إرسال بريد إلى من يرعون البيئة قبل انتهاء مدتها بهذا العدد من الأيام؛ 0: دون بريد.",
    expiry_grace_days:
      "البيئة المنتهية تُوقَف ولا تُحذف: تُحذف بعد هذا العدد من الأيام (0: فورًا). وما دامت متوقفة لا يمدّدها إلا من لديه instances.extend_unlimited، وهذا يشغّلها من جديد.",
    project_builds_kept:
      "الأبنية المحفوظة في سجل كل فرع (يُحذف الأقدم أولًا)، مع تغييرات المرحلة وعمليات الاستعادة منذ أقدمها.",
    project_production_branches:
      "فروع الإنتاج التي يمكن أن تكون لمشروع واحد؛ 0: دون حد (ويبقى أقصى عدد لبيئات الإنتاج حدًّا للخادم كله).",
    project_auto_development:
      "يحصل الفرع الجديد المدفوع إلى مستودع مشروع على بيئة تطوير من تلقاء نفسه (ويمكن لكل مشروع تغيير ذلك).",
    project_max_auto_development:
      "أقصى عدد لبيئات التطوير التي ينشئها المشروع بنفسه للفروع الجديدة في الوقت نفسه؛ 0: دون حد.",
    project_new_branch_version:
      "إصدار Odoo للبيئة التي يحصل عليها الفرع الجديد تلقائيًا: الإصدار الذي كُتبت له كل وحدات الفرع (يُقرأ من ‎__manifest__.py‎، و20.0.1.0.0 يعني Odoo 20.0) إن كانت اللوحة تقدّمه، وإلا فإصدار المشروع؛ أو إصدار المشروع دائمًا. ويمكن لكل مشروع تغييره.",
    project_version_from_branch_name:
      "إن لم تحسم الوحدات الإصدار (أو لم تُقرأ بعد)، يُستخدم الإصدار الوارد في اسم الفرع إن كانت اللوحة تقدّمه: ‎v20_car_rent‎ و‎v20.0-x‎ و‎20.0-fix‎ تعني Odoo 20.0. عند الإيقاف: إصدار المشروع.",
    project_new_branch_commit_tries:
      "البيئة التي تُنشأ تلقائيًا لفرع جديد تحاول تنزيل الفرع هذا العدد من المرات على الأكثر ما دام GitHub لا يُظهره بعد، ثم تفشل وتقول ذلك. 1: دون محاولة ثانية.",
    project_new_branch_commit_wait_seconds:
      "الثواني قبل المحاولة الثانية؛ وكل انتظار بعدها ضعف الذي قبله (3 محاولات: 20 ثانية ثم 40 ثانية).",
    project_development_demo_data:
      "تبدأ بيئات التطوير في المشاريع ببيانات Odoo التجريبية؛ ولا يحدث ذلك للتجهيز والإنتاج أبدًا.",
    project_staging_on_push:
      "إعادة البناء: نسخة جديدة محيّدة من الإنتاج ثم الشيفرة الجديدة. إبقاء البيانات: الشيفرة الجديدة فقط.",
    project_odoo_auto_update:
      "ما تختاره المشاريع الجديدة للتحديثات التلقائية لـ Odoo حين تكون قيمة ODOO_AUTO_UPDATE هي per_project: server (اتباع الخادم: التطوير والتجهيز نعم، والإنتاج كما يقول ODOO_AUTO_UPDATE_PRODUCTION)، أو on، أو off. ويمكن لكل مشروع تغييره.",
    project_branch_deleted:
      "ما يحدث لبيئة التطوير لفرع حُذف في GitHub. ويُؤرشف التجهيز على الأكثر، ولا يُعلَّم الإنتاج إلا بعلامة.",
    project_upgrade_test_on_push:
      "الدفع إلى فرع الترقية في مشروع (المسمّى باسم الإصدار التالي مثل 19.0) يعيد اختبار الترقية باستخدام OpenUpgrade؛ ومع خدمة Odoo يجلب الشيفرة الجديدة فقط (ويمكن لكل مشروع تغييره).",
    project_development_on_new_commit:
      "تحديث: الشيفرة الجديدة في قاعدة البيانات نفسها مع ترقية ما تغيّر. بناء جديد: قاعدة بيانات جديدة من الصفر. لا شيء: يُسجَّل الإيداع في سجل الفرع فقط. ويمكن لكل مشروع وفرع تغييره.",
    project_module_install:
      "كل وحدات المستودع، أو كل وحدات Odoo مع وحدات المستودع (دون الحزم المحلية ووحدات الاختبار وبرامج تشغيل الأجهزة، ودون اختبارات)، أو الوحدات المذكورة أدناه فقط، أو التثبيت الأساسي فقط. ويمكن لكل مشروع وفرع تغييره.",
    project_modules:
      "الوحدات التي تحصل عليها قاعدة بيانات التطوير الجديدة حين يكون الخيار أعلاه قائمة، مفصولة بفواصل (ويمكن لكل مشروع وفرع تغييرها).",
    project_submodule_modules:
      "هل تحصل قاعدة البيانات الجديدة أيضًا على وحدات الوحدات الفرعية في المستودع: لا (كما كان)، أو وحدات كل وحدة فرعية، أو وحدات الوحدات الفرعية المذكورة أدناه. وقائمة الوحدات أو التثبيت الأساسي يثبّتان ما يذكرانه بالضبط. ويمكن لكل مشروع وفرع تغييره.",
    project_submodule_paths:
      "مجلدات الوحدات الفرعية التي تُثبَّت وحداتها حين يكون الخيار أعلاه الوحدات الفرعية المذكورة، مفصولة بفواصل، مثل ⁦car_rent, oca/web⁩ (ويمكن لكل مشروع وفرع تغييرها).",
    project_test_suite:
      "دون اختبارات، أو اختبارات وحدات المستودع المثبّتة، أو وسوم الاختبار المخصّصة أدناه. ويمكن لكل مشروع وفرع تغييره.",
    project_test_tags:
      "صيغة ⁦--test-tags⁩ في Odoo، مثل ⁦/sale_custom,-slow⁩، للاختبارات المخصّصة (ويمكن لكل مشروع وفرع تغييرها).",
    project_staging_tests:
      "تشغّل أبنية التجهيز اختبارات المشروع أيضًا، على نسخة مؤقتة من قاعدة بيانات التجهيز (ويمكن لكل مشروع تغييره).",
    project_test_timeout_minutes: "تُوقَف اختبارات البناء التي تستغرق أطول من ذلك ويفشل البناء.",
    build_fix_pull_requests:
      "يمكن اقتراح الإصلاح كطلب سحب من فرع خاص باللوحة، ولا تدفع اللوحة أبدًا إلى الفرع نفسه. يحتاج إلى صلاحيتي Contents: write وPull requests: write لتطبيق GitHub، وإلا يُعرض التعديل للنسخ.",
    build_fix_suggestions:
      "حين يفشل بناء لسبب معروف له إصلاح واحد مؤكد (اعتماد ناقص في ملف البيان، أو بادئة إصدار خاطئة، أو ملف بيانات غير موجود، أو علامة & مكشوفة في XML، أو مكتبة Python ناقصة)، يعرض البناء التغيير الذي يصلحه.",
    checks_enabled:
      "التنسيق والتدقيق وفحوص وحدات أودو والواجهة واختبارات أودو وأساسيات الأمان، كل منها في حاوية معزولة. وهي للإبلاغ فقط: لا توقف بناءً ولا ترقية ولا نشرًا.",
    checks_default:
      "‏formatting وlint وmodule وfrontend وtests وsecurity وrepository. ويمكن للمشاريع ومراحلها تفعيل كل منها أو إيقافه.",
    checks_locked:
      "أسماء فحوص (custom:<name> لفحوص الخادم المخصصة) يمكن للمشاريع تفعيلها ولا يمكنها إيقافها. فارغ: تقرر المشاريع.",
    checks_stages: "‏development وstaging وproduction. ويمكن للمشروع تغيير الفحوص لكل مرحلة.",
    checks_for_maintainers: "عند الإيقاف: لا يغيّر فحوص المشروع إلا مسؤولوه.",
    checks_image:
      "كما يسمّيها سجلّها. فارغ: تبني اللوحة صورة sudoo-checks من python:3.12-slim بإصدارات الأدوات أدناه عند أول حاجة.",
    checks_tool_versions:
      "إصدارات محددة مثل black=24.10.0,ruff=0.8.4. والأداة غير المذكورة تبقى على الإصدار الذي اختبرته اللوحة؛ وكل مجموعة جديدة تبني صورة جديدة.",
    checks_black_targets: "مثل 19.0=py310. وفي السلسلة غير المذكورة تقرر أداة Black.",
    checks_pylint_enable: "رسائل أو مجموعات pylint-odoo مفصولة بفواصل (odoolint: كلها).",
    checks_custom:
      'قائمة JSON: [{"name": "Upgrade notes", "command": "python3 -m tool", "minutes": 5}]. يُشغَّل كل أمر في صورة الفحوص على شيفرة الفرع، بالحدود نفسها.',
    checks_cpus: "المعالجات التي تستخدمها حاوية الفحص الواحد.",
    checks_memory_mb: "ذاكرة حاوية الفحص الواحد، بلا ذاكرة تبديل. وتحصل قاعدة بيانات الاختبار على مثلها.",
    checks_pids: "العمليات التي يمكن أن تملكها حاوية الفحص الواحد.",
    checks_tmp_mb: "مجلد ‎/tmp في الذاكرة لحاوية الفحص الواحد.",
    check_timeout_minutes: "يُوقَف الفحص الذي يستغرق أطول من ذلك. ولا تستغرق الفحوص المخصصة أطول منه أبدًا.",
    checks_tests_timeout_minutes: "يُوقَف فحص اختبارات أودو بعد هذه المدة.",
    checks_output_kb: "يُقَصّ باقي مخرجات الفحص.",
    checks_parallel: "تنتظر فحوص الأبنية الأخرى دورها.",
    checks_replace_older:
      "تُلغى فحوص الأبنية الأقدم المنتظرة ويوقف ما يعمل منها. عند الإيقاف: يُفحص كل بناء، واحدًا بعد آخر.",
    checks_fetch_network:
      "خطوة منفصلة لها وصول إلى الشبكة، لا تُعطى إلا ملف ‎.pre-commit-config.yaml وليس الشيفرة أبدًا. عند الإيقاف: لا يصل أي فحص إلى الشبكة.",
    project_commit_statuses:
      "تظهر نتيجة كل بناء في GitHub بجانب إيداعه (⁦sudoo/development⁩ و⁦sudoo/staging⁩) حين يملك تطبيق GitHub إذن كتابة حالات الإيداع (ويمكن لكل مشروع تغييره).",
    project_email_pusher:
      "حين يفشل نشر بدأه دفع، تصل إلى من دفع رسالة بريد: ما الذي فشل، وتفاصيل الخطأ، وما العمل؛ مرة واحدة على الأكثر لكل فرع وإيداع، وأبدًا إلى عنوان noreply من GitHub (ويمكن لكل مشروع تغييره).",
    project_promotion_backup_hours:
      "قبل أن ينتقل فرع إلى الإنتاج، ينبغي أن تكون أحدث نسخة احتياطية للإنتاج أحدث من هذه المدة؛ وتظهر الأقدم بالكهرماني في قائمة التحقق قبل الترقية. 0: لا يُتحقق منها.",
    project_promotion_blocks:
      "يمنع بناء فاشل أو إصدار Odoo مختلف أو قفل انتقال الفرع إلى الإنتاج، إلا إذا اختار من يدير المشروع «الترقية على أي حال» (ويُسجَّل ذلك في سجل التدقيق).",
    project_pr_previews:
      "يحصل كل طلب دمج مفتوح على بيئة تطوير لفرعه، برابط في تعليق على طلب الدمج، وتُحذف حين يُغلق (ويمكن لكل مشروع تغييره).",
    project_pr_preview_limit:
      "عدد المعاينات التي يمكن أن يملكها مشروع واحد في الوقت نفسه؛ 0: بلا حد (وتبقى حدود الخادم سارية). ويمكن لكل مشروع تغييره.",
    project_pr_previews_forks:
      "يكتب شيفرة النسخة المتفرعة أشخاص من خارج المستودع، وتعمل على هذا الخادم: أبقِ هذا معطلًا إلا إذا كنت تثق بهم (ويمكن لكل مشروع تغييره).",
    project_pr_previews_forks_access:
      "تقرأ معاينات النسخ المتفرعة شيفرتها ووحداتها الفرعية بصلاحية اللوحة على GitHub. عند تعطيله تقرأ ما هو عام فقط، ولذلك لا تُنشأ معاينة لنسخة متفرعة خاصة.",
    project_fork_repositories:
      "مستودعات (Owner/Repo، تفصل بينها فواصل) تُقرأ مشاريعها كما يُقرأ مشروع معاينة نسخة متفرعة: ما هو عام فقط، ما دام الإعداد السابق معطلًا. تتعرّف اللوحة بنفسها على المشاريع التي تنشئها للمعاينات؛ اذكر هنا مشروعًا أقدم لم تتعرّف عليه.",
    project_guard_checks:
      "ما يبدأ به مشروع لم يختر بعد؛ لا يصل شيء إلى GitHub حتى يحفظ مسؤول المشروع (ويمكن لكل مشروع تغييره).",
    project_guard_strictness:
      "متساهلة: الأخطاء التي تعطّل العمل. عادية: ومعها أعراف Odoo المعتادة. صارمة: كل القواعد (ويمكن لكل مشروع تغييرها).",
    project_guard_production_approvals:
      "عدد الموافقات التي يحتاجها طلب دمج إلى الإنتاج في قواعد الفروع على GitHub، من 0 إلى 10 (ويمكن لكل مشروع تغييره).",
    project_guard_staging_approvals:
      "عدد الموافقات التي يحتاجها طلب دمج إلى التجهيز في قواعد الفروع على GitHub، من 0 إلى 10 (ويمكن لكل مشروع تغييره).",
    project_guard_linear_history: "ترفض قواعد فرع الإنتاج إيداعات الدمج (ويمكن لكل مشروع تغييره).",
    project_guard_signed_commits: "لا تقبل قواعد فرع الإنتاج إلا الإيداعات الموقّعة (ويمكن لكل مشروع تغييره).",
    project_guard_protect_github_dir:
      "تطلب قواعد فرع الإنتاج مراجعة من مالكي المجلد .github/، فلا يتغيّر سير العمل الذي ينتج الفحص المطلوب دون مراجعة. أوقفها لفريق من شخص واحد (ويمكن لكل مشروع تغييره).",
    project_guard_pushers:
      "دورا Admin وMaintain في GitHub، أو كل من له صلاحية الكتابة؛ ويمكن للمشروع أيضًا تسمية فرق أو أشخاص.",
    project_guard_blocks_promotion:
      "عند الإيقاف: تظهر الفحوصات الفاشلة في قائمة ما قبل الترقية كبند يستحق القراءة (ويمكن لكل مشروع تغييره).",
    project_branding_by_clients:
      "عند التشغيل: يمكن لرؤساء شركة المشروع (حسابات العملاء) تغيير أيقونته وغلافه أيضًا. عند الإيقاف (الوضع الافتراضي): المسؤولون ومسؤولو المشروع فقط. كل تغيير يُسجَّل في سجل التدقيق.",
    upgrade_methods:
      "مفصولة بفواصل: enterprise (خدمة الترقية من Odoo S.A. برمز اشتراك Enterprise الخاص بالعميل) وopenupgrade (OpenUpgrade من OCA لـ Community). فارغ: لا ترقيات.",
    upgrade_service_url:
      "المكان الذي يُنزَّل منه سكربت الترقية من Odoo عند تشغيل الترقية. في ملف ‎.env فقط: يُرسل إليه رمز الاشتراك.",
    openupgrade_repository:
      "مستودع OpenUpgrade في GitHub (رخصة AGPL-3.0)؛ تنزّل العملية المؤقتة التي تشغّل الترقية مصادره دون تعديل.",
    openupgrade_refs:
      "الإيداع المستخدم للوصول إلى كل إصدار، على شكل أزواج version=commit مفصولة بفواصل (إيداعات كاملة من 40 محرفًا).",
    openupgrade_lib: "متطلب pip الذي يُثبَّت لتشغيل الترقية المؤقت، مثل openupgradelib==3.13.7.",
    upgrade_rollback_minutes:
      "بعد ترقية الإنتاج: مدة إتاحة إلغاء الترقية ومراقبة Odoo (يُعاد تلقائيًا إن توقف عن الاستجابة)؛ 0: لا هذا ولا ذاك.",
    upgrade_rehearsals_kept: "تُنسى التجارب الأقدم وتقاريرها بعد هذا العدد.",
    upgrade_rehearsal_run_tests: "تعمل اختبارات وحدات المستودع المثبتة على النسخة المرقّاة، وتظهر النتيجة في التقرير.",
    upgrade_rehearsal_keep_days: "تُحذف البيئة المؤقتة لتجربة الترقية بعد هذا العدد من الأيام، ويبقى تقريرها.",
    upgrade_max_hours: "أطول مدة قد تستغرقها ترقية واحدة قبل إيقافها.",
    staging_daily_backups: "تحصل بيئات التجهيز على النسخة الاحتياطية اليومية أيضًا (حين تكون daily_backups مفعّلة).",
    poll_minutes: "polling: افحص GitHub بحثًا عن إيداعات جديدة بهذا التواتر.",
    poll_with_pushes_minutes:
      "المستودع الذي ثبت وصول رسائل الدفع منه (التحديثات الفورية أو تطبيق GitHub) لا يُفحص إلا بهذا التواتر، احتياطًا. وإذا وجد الفحص إيداعًا لم تعلنه أي رسالة عاد إلى التواتر المعتاد حتى تصل رسالة من جديد. 0: بتواتر سائر المستودعات.",
    push_message_max_kb:
      "التحديثات الفورية: أكبر رسالة دفع تُقبل، بالكيلوبايت (الدفع الذي يضم إيداعات كثيرة رسالته كبيرة).",
    push_look_again_seconds:
      "الدفعة التي تتجاوز الحد تجعل اللوحة تنظر في مستودعها مرة واحدة بعد هذه المدة، فلا تفوت آخر دفعة من دفعات متلاحقة. من 10 إلى 3600.",
    push_look_again_ceiling:
      "كم ضعفًا من الحد يُفحص في الدقيقة للعثور على دفعة كهذه، وبما لا يزيد أبدًا على 5000 رسالة. من 1 إلى 20، و1: لا شيء، فتنتظر الدفعة الفحص المعتاد.",
    repository_setup_check_seconds:
      "بينما تنتظر النافذة خطوة على GitHub تنظر وحدها بهذه الوتيرة، بفاصل 3 ثوانٍ على الأقل، ولا تنظر والصفحة مخفية. 0: عند الضغط على «تحقّق الآن» فقط.",
    repository_setup_check_minutes: "يبدؤه «تحقّق الآن» من جديد.",
    repository_list_wait_seconds:
      "تظهر المستودعات ذات مفتاح النشر في القائمة فورًا، وتُضاف التي يتأخر GitHub في ذكرها حين يجيب.",
    repositories_without_project: "أما غيرهم فلا وجود للمستودع عندهم إلى أن يصبح في مشروع يمكنهم فتحه.",
    push_messages_per_minute:
      "التحديثات الفورية: عدد الرسائل المقبولة في الدقيقة من مرسل واحد لمستودع واحد. 0: بلا حد.",
    branch_merge_review:
      'سحب فرع وإفلاته على آخر (أو "دمج في" من قائمته) يعرض ما يجلبه الدمج، مع أوامر git وصفحة طلب دمج معبأة مسبقًا على GitHub. يقرأ فقط.',
    branch_merge_pr_by_panel:
      "تفتح اللوحة طلب الدمج على GitHub بنفسها، فقط حيث يملك تطبيق GitHub صلاحية Pull requests: write. ثم تقرر مراجعات GitHub وحماية الفرع.",
    branch_merge_by_panel:
      "تدمج اللوحة الإيداع الذي رُوجع على GitHub بنفسها، فقط حيث يملك تطبيق GitHub صلاحية Contents: write. قد ترفضه حماية الفرع.",
    branch_merge_production_allowed:
      "إيقاف: لا يتغير الإنتاج إلا بطلب دمج أو بمسار الإنتاج في اللوحة، وليس أبدًا بزر الدمج في اللوحة.",
    branch_fork_suffix: "يُضاف إلى اسم الفرع لاقتراح اسم التفريع (ثم ‎-2 و‎-3 إن كان مأخوذًا). يمكن تغييره دائمًا.",
    branch_production_switch:
      "يحتفظ الإنتاج بقاعدة بياناته وملفاته وعنوانه ويأخذ شيفرة فرع آخر: نسخة احتياطية أولًا، ثم التحديث، والتراجع عند الفشل.",
    branch_production_switch_maintenance:
      "يتوقف الإنتاج ويعرض صفحة الصيانة حتى تعمل الشيفرة الجديدة. إيقاف: يخدم الشيفرة القديمة حتى إعادة التشغيل.",
    project_address_rename:
      "فقط حيث تسمح طريقة النشر للوحة باختيار الأسماء (نفق Cloudflare مسمّى). يُفحص DNS والتوجيه والشهادة قبل الحفظ.",
    old_address_redirect_days: "يحوّل العنوان القديم إلى الجديد هذه المدة. 0: يتوقف عن الرد فورًا.",
    address_check_timeout_seconds: "أطول انتظار لفحص DNS والتوجيه والشهادة لعنوان جديد.",
    session_idle_minutes: "تسجيل الخروج من اللوحة بعد هذه المدة دون نشاط.",
    session_max_hours: "أطول جلسة في اللوحة.",
    super_admin_requires_authenticator:
      "يجب أن يكون لدى المسؤول الأعلى تطبيق المصادقة، لا مفتاح مرور أو رمز البريد وحده: من دونه يقود تسجيل الدخول مباشرة إلى إعداده، ولا يمكن إزالته. عند الإيقاف: يتبع المسؤولون الأعلون القاعدة أعلاه مثل الجميع.",
    totp_clock_window_steps:
      "تُقبل أيضًا رموز هذا العدد من فترات الثلاثين ثانية قبل الفترة الحالية وبعدها، لهاتف ساعته غير مضبوطة تمامًا (من 0 إلى 2). القيمة 0 هي الأشد. يبقى كل رمز صالحًا مرة واحدة فقط.",
    open_odoo_default_user:
      "اسم الدخول لمستخدم أودو الذي يدخل «افتح أودو» باسمه، برابط يعمل مرة واحدة لمدة دقيقة. يمكن للمشاريع والفروع تسمية مستخدم آخر. إذا لم يوجد المستخدم، يختار الشخص مستخدمًا.",
    open_odoo_confirm_non_production:
      "معطل: تكفي صلاحية الدخول في التطوير والتجهيز. مفعّل: يطلب «افتح أودو» تأكيد الهوية هناك أيضًا.",
    open_production_confirmation:
      "ما يطلبه «افتح أودو» قبل الدخول إلى الإنتاج. يمكن للمشاريع والفروع اختيار قيمتها؛ وهذه القيمة هي الافتراضية لها.",
    open_production_confirmation_locked:
      "مفعّل: لا يمكن للمشاريع والفروع إلا اختيار التأكيد نفسه أو تأكيد أقوى، ولا تختار تأكيدًا أضعف أبدًا.",
    submodules_of_other_projects:
      "متوقف (موصى به): لا تُنزَّل الوحدة الفرعية التي تكون مستودع مشروع آخر إلا إذا ذكره المشروع في المشاريع المسموح بها كوحدات فرعية، لأن تطبيق GitHub يقرأ كل مستودع ثُبِّت عليه. مفعّل: مسموح في كل مكان. ولا يغيّره إلا مدير أعلى بعد تأكيد هويته.",
    confirm_window_minutes:
      "بعد تأكيد الهوية مرة، لا تطلب التغييرات الحساسة التأكيد مجددًا طوال هذه المدة (من 5 إلى 60). لا يرى أحد مؤقتًا: يُطلب منهم التأكيد مجددًا فحسب.",
    confirm_idle_minutes:
      "الغياب هذه المدة ينهيه مبكرًا (من 1 إلى 30): لا إجراء في اللوحة، أو التبويب مخفي، أو الحاسوب في وضع السكون. التحديثات في الخلفية لا تُحتسب.",
    sign_in_pending_seconds:
      "المدة التي يمكن أن ينتظرها تسجيل الدخول عند الخطوة الثانية (من 60 إلى 1800). بعدها تعود الصفحة إلى البداية ويُطلب إدخال كلمة المرور مجددًا.",
    sign_in_code_max_failures:
      "عدد الرموز الخاطئة في الخطوة الثانية المسموح بها للحساب الواحد، من كل العناوين معًا، قبل أن تنتظر رموزه (من 3 إلى 1000). تسجيل الدخول المكتمل يبدأ العدّ من جديد؛ وتبقى مفاتيح المرور والجلسات المفتوحة تعمل.",
    sign_in_code_window_minutes: "المدة التي يبقى فيها الرمز الخاطئ محسوبًا ضمن هذا العدد (من 1 إلى 1440).",
    sign_in_confirms:
      "تسجيل الدخول المكتمل يُحتسب تأكيدًا للهوية: بعامل تحقق ثانٍ أو مفتاح مرور، أو بكلمة المرور وحدها لحساب لا يملك ما هو أقوى. عند الإيقاف: يطلب أول تغيير حساس بعد تسجيل الدخول التأكيد دائمًا.",
    admin_contact_name: "من يُطلب من المستخدمين التواصل معه.",
    admin_contact_phone: "هاتف جهة التواصل.",
    admin_contact_email: "بريد جهة التواصل.",
    metrics_interval_seconds: "الثواني بين قياسين للخادم والبيئات.",
    container_list_seconds:
      "كل كم ثانية تُسرد كل الحاويات على الخادم للعثور على ما لا تعرفه اللوحة. حاويات البيئات نفسها تُقرأ عند كل قياس (METRICS_INTERVAL_SECONDS) في كل الأحوال، والجديدة تُلاحظ فورًا؛ 0: السرد عند كل قياس، وهو يستهلك وقت معالج أكثر بكثير.",
    metrics_history_days:
      "الأيام التي تُحفظ فيها أرقام البيئات على القرص لمدد الرسم الأطول؛ وتظهر المدة الأطول من ذلك غير متاحة.",
    metrics_raw_hours: "الساعات التي يُحفظ فيها كل قياس على القرص؛ وتُحفظ الأرقام الأقدم نقاطاً لكل 5 دقائق.",
    metrics_five_minute_hours:
      "الساعات التي تُحفظ فيها نقاط الدقائق الخمس على القرص؛ وتُحفظ الأرقام الأقدم نقاطاً لكل ساعة حتى نهاية أيام الحفظ.",
    metrics_write_seconds:
      "الثواني التي تنتظرها القياسات في الذاكرة قبل كتابتها معاً على القرص؛ ولا تفقد إعادة التشغيل أكثر من ذلك.",
    plugin_failure_limit:
      "عدد الأعطال المتتالية التي تُوقَف بعدها الإضافة وتستخدم اللوحة بدلاً منها الإضافة المدمجة، حتى يعيد مسؤول تشغيلها؛ 0: لا تُوقَف أبداً.",
    background_restart_seconds: "الثواني قبل إعادة تشغيل عمل خلفية فشل؛ وتتضاعف المهلة بعد كل فشل متتالٍ.",
    background_restart_max_seconds: "أطول مهلة قبل إعادة تشغيل عمل خلفية يستمر في الفشل.",
    background_queue_max:
      "أقصى عدد للتنبيهات والإشعارات التي تنتظر الإرسال؛ وما زاد عليه يُحذف أقدمها (ويُسجَّل ذلك)، كي لا يملأ خادم بريد أو Webhook متوقف الذاكرة.",
    job_command_max_hours:
      "الساعات التي يُسمح بها لأمر في مهمة (تشغيل Odoo أو git أو نسخة احتياطية) ليس له حد زمني خاص؛ ثم يُوقَف وتفشل المهمة، كي لا تحجز مهمة عالقة بيئتها إلى الأبد. 0: بلا حد.",
    daily_backups:
      "انسخ احتياطيًا مرة في اليوم كل بيئة استُخدمت منذ آخر نسخة يومية لها؛ وتحتفظ كل بيئة بآخر نسخة يومية فقط.",
    daily_backup_time: "وقت تشغيل النسخ الاحتياطية اليومية (HH:MM، بنظام 24 ساعة).",
    backup_schedule_production:
      "يوميًا في وقتها، أو كل N ساعات بدءًا من ذلك الوقت (وتبقى النسخة اليومية). يمكن للمشاريع والفروع اختيار نسخ أكثر، لا أقل.",
    backup_schedule_staging: "يوميًا في وقتها، أو كل N ساعات. يمكن للمشاريع والفروع اختيار نسخ أكثر.",
    backup_schedule_development: "يوميًا في وقتها، أو كل N ساعات. يمكن للمشاريع والفروع اختيار نسخ أكثر.",
    backup_time_production: "HH:MM بنظام 24 ساعة؛ فارغ: وقت النسخ اليومي.",
    backup_time_staging: "HH:MM بنظام 24 ساعة؛ فارغ: وقت النسخ اليومي.",
    backup_time_development: "HH:MM بنظام 24 ساعة؛ فارغ: وقت النسخ اليومي.",
    backup_keep_hourly: "يُحتفظ بأحدث هذا العدد من النسخ كل ساعة لكل بيئة.",
    backup_delete_protect_hours:
      "لا يمكن حذف النسخ الاحتياطية والنسخ الخارجية الأحدث من هذه المدة يدويًا؛ 0 يلغي هذه الحماية. ولا يمكن أبدًا حذف أحدث نسخة احتياطية لكل بيئة يدويًا.",
    backups_keep_before_update:
      "يُحتفظ بأحدث هذا العدد من نسخ ما قبل التحديث لكل بيئة؛ 0: بلا حد. ولا تُحذف نسخة أقدم إلا بعد الحماية أعلاه، ويُسجَّل ذلك في سجل التدقيق.",
    backup_storage: "مفصولة بفواصل: local (مجلد مركّب) أو إضافة وجهة من السوق. فارغ: لا مكان.",
    backup_storage_local_path: "المجلد كما تراه حاوية اللوحة (مشاركة NAS أو قرص ثانٍ). يجب أن يكون موجودًا.",
    backup_storage_encrypt: "شفّر كل نسخة قبل أن تغادر هذا الخادم؛ ويبقى المفتاح في الخزنة.",
    backup_storage_bandwidth_kbps: "حد سرعة الرفع والتنزيل لكل نسخة؛ 0: بلا حد.",
    backup_storage_kinds: "أنواع مفصولة بفواصل، مثل manual,daily,hourly,deletion.",
    backup_storage_keep_days: "تُحذف النسخ الأقدم، ولا تُحذف أحدث نسخة لأي بيئة؛ 0: أبدًا.",
    timezone: "المنطقة الزمنية لوقت النسخ الاحتياطي اليومي، مثل Africa/Cairo.",
    rollback_hours: "مدة حفظ الحالة السابقة للاستعادة، وإتاحة التراجع، بعد الاستعادة (بالساعات).",
    import_max_gb: "أكبر نسخة قاعدة بيانات يمكن رفعها عبر «استورد قاعدة بيانات» (بالغيغابايت).",
    log_download_max_lines: "أقصى عدد للأسطر في تنزيل السجل (آخرها).",
    log_view_lines: "الأسطر التي يفتح بها عرض السجل المباشر ويحتفظ بها ما دام يتابع السجل (من 100 إلى 5000).",
    log_view_refresh_seconds:
      "فترات التحديث التي يتيحها عرض السجل المباشر، بالثواني، مفصولة بفواصل؛ الأولى هي الافتراضية.",
    confirm_by_typing:
      "حذف البيئة وترقية قاعدة بياناتها والاستعادة أو التراجع أو إعادة البناء أو الاستيراد فوقها تطلب كتابة اسمها. عند الإيقاف: تأكيد عادي.",
    confirm_by_typing_actions: "أيها يطلب الاسم، مفصولة بفواصل: delete وupgrade وrestore وrollback وrebuild وimport.",
    confirm_production_restart:
      "تسأل «إعادة التشغيل» في بيئة الإنتاج أولًا، لأن مستخدميها يفقدون الوصول نحو دقيقة. عند الإيقاف: ضغطة واحدة تعيد تشغيلها.",
    recreate_keep_data:
      "حين تعيد بيئة جديدة بيئةً محذوفة من نسختها الاحتياطية، يمكن إبقاء البيانات كما هي مع البريد والإجراءات المجدولة. وعند الإيقاف تُحيَّد البيانات دائمًا.",
    restore_to_new_instance: "أتح «استعادة إلى بيئة جديدة» بجانب «استعادة»: لا تُمس البيئة التي أُخذت منها النسخة.",
    restore_to_new_stages:
      "مراحل فروع المشروع الأخرى التي يمكن أن تذهب إليها النسخة كبيئة جديدة، مفصولة بفواصل (development وstaging وproduction)؛ وفرعها نفسه متاح دائمًا.",
    restore_to_new_name:
      "{instance} و{date}، مع حروف لاتينية صغيرة وأرقام وشرطات؛ ويُضاف -2 و-3... إن كان الاسم مأخوذًا.",
    restore_to_new_date_format: "طريقة كتابة {date}: %Y و%y و%m و%d و%H و%M والشرطات.",
    backup_retention:
      "احذف النسخ المحلية حسب سياسة الاحتفاظ وحسب العمر. عند الإيقاف: لا يُحذف شيء، وتحتفظ كل بيئة بأحدث نسخة يومية فقط.",
    backup_keep_daily: "أحدث نسخة يومية من كل يوم من هذا العدد من أحدث الأيام التي فيها نسخة.",
    backup_keep_weekly: "وأيضًا أحدث نسخة من كل أسبوع من هذا العدد من أحدث الأسابيع؛ 0: لا شيء.",
    backup_keep_monthly: "وأيضًا أحدث نسخة من كل شهر من هذا العدد من أحدث الأشهر؛ 0: لا شيء.",
    backup_keep_week_start: "اليوم الذي يبدأ به الأسبوع، للنسخ الأسبوعية.",
    backup_keep_days_production: "أيام حفظ النسخ المأخوذة قبل تحديث أو إصلاح أو ترقية، ونسخ التجهيز، للإنتاج.",
    backup_keep_days_other: "الأمر نفسه للتجهيز والتطوير.",
    backup_keep_manual_days: "أيام حفظ النسخ اليدوية والنسخ المأخوذة قبل الحذف.",
    backup_keep_before_upgrade_days:
      "أيام حفظ النسخ المأخوذة قبل ترقية Odoo. 0: أيام الإنتاج أو المراحل الأخرى كما كان.",
    safe_updates:
      "انسخ البيئة احتياطيًا قبل أن يغيّر التحديث شيفرتها، وأرجعها (الشيفرة، وقاعدة البيانات إن احتمل تغيّرها) إن فشل التحديث.",
    update_stop_before_backup:
      "عندما يوقف التحديث Odoo لترقية الوحدات، أوقفه قبل النسخة الاحتياطية (مفعّل) لا بعدها (متوقف). وكذلك عند تغيير منتجات البيئة، وعند تحويل فرع الإنتاج دون صفحة الصيانة. متوقف: ما يكتبه الزوار من بدء النسخة حتى توقف Odoo يضيع إن فشل التحديث وأُعيدت النسخة. مفعّل: لا يضيع شيء، وتكون البيئة غير متاحة أيضًا أثناء أخذ النسخة. التحديثات التي لا ترقّي الوحدات لا تتوقف لأجلها.",
    update_keep_undone_state:
      "عند التراجع عن تغيير بعد أن عمل Odoo على الإصدار الجديد وإرجاع النسخة المأخوذة قبله، احفظ أولًا ما تحتويه البيئة في نسخة احتياطية مستقلة: فيها ما كُتب بعد التغيير. يشمل ذلك التحديثات التي ترقّي الوحدات، وتحويل فرع الإنتاج، وتغيير المنتجات. تكون البيئة غير متاحة أيضًا أثناء أخذ هذه النسخة. إن لم تكفِ مساحة القرص أو فشلت النسخة: يظهر تحذير ويتم التراجع دونها. متوقف: يضيع ما كُتب بعد التغيير.",
    update_keep_undone_days:
      "عدد أيام حفظ هذه النسخة، حتى عندما تكون سياسة الحفظ متوقفة؛ وتبقى أحدث نسخة احتياطية للبيئة مدة أطول. النسخ الموجودة في مخزن النسخ الاحتياطية تتبع أيام ذلك المخزن. 0: حتى يحذفها شخص.",
    update_backup_retry_times:
      "عدد مرات إعادة محاولة التحديث التلقائي بعد فشل نسخته الاحتياطية؛ كل محاولة توقف Odoo للحظات. بعد المحاولة الأخيرة ينتظر التحديث إيداعًا أحدث أو تدخّل شخص. 0: لا تُعاد المحاولة.",
    update_backup_retry_minutes:
      "الدقائق قبل إعادة محاولة تحديث تلقائي فشلت نسخته الاحتياطية؛ كل مدة انتظار ضعف ما قبلها، وأقصاها يوم.",
    seamless_updates_production:
      "كيف يُطبّق تحديث الشيفرة فقط لبيئة إنتاج على محرك Docker. سلس: تبدأ الشيفرة الجديدة بجانب القديمة، وتُفحص، ويُنقل الزوار إليها دون صفحة إعادة تشغيل. التحديثات التي ترقّي الوحدات تعيد التشغيل دائمًا.",
    seamless_updates_staging: "الأمر نفسه لبيئات التجهيز.",
    seamless_updates_development: "الأمر نفسه لبيئات التطوير.",
    seamless_health_timeout_seconds:
      "المدة المسموحة لبدء الشيفرة الجديدة واجتياز فحوصها (30 إلى 3600). يبقى الزوار على الشيفرة القديمة أثناءها.",
    seamless_drain_seconds:
      "بعد التبديل، المدة المسموحة للطلبات الجارية على الشيفرة القديمة لتكتمل قبل إيقافها (0 إلى 900).",
    seamless_schema_check:
      "قبل التبديل، تحقق من أن لكل حقل مخزّن في الشيفرة الجديدة عمودًا. العمود المفقود يعني أن ترقية وحدات مطلوبة: فيعيد التحديث التشغيل بدلًا من ذلك.",
    seamless_upgrade_detection:
      "آمن: تغيير ملف التعريف أو ملف بيانات أو أمان أو ترحيل، أو النماذج والحقول، يحتاج إلى ترقية؛ والملفات الثابتة والاختبارات والترجمات والتوثيق لا تحتاج أبدًا. صارم: كل تغيير في Python يحتاج إليها أيضًا.",
    code_check_max_file_kb:
      "أكبر ملف Python تقرؤه اللوحة للحكم على التغيير (من 64 إلى 65536). وإذا تغيّر ملف أكبر منه، يُعد محتاجًا إلى ترقية.",
    seamless_backup_code_only:
      "خذ النسخة الاحتياطية قبل التحديث للتحديثات السلسة أيضًا. إيقاف: قاعدة البيانات لا تتغير، والشيفرة السابقة محفوظة للإرجاع.",
    seamless_keep_previous_hours:
      "مدة حفظ الشيفرة السابقة ليتمكن إرجاع الشيفرة من العودة إليها بسلاسة (0 إلى 720؛ 0: تُزال فورًا).",
    project_update_mode:
      "ما تختاره المشاريع الجديدة لتحديثات الشيفرة فقط: إعداد الخادم للمرحلة، أو سلس، أو إعادة تشغيل. ويمكن لكل مشروع وفرع تغييره.",
    seamless_upgrade_mode_production:
      "كيف يصل تحديث يرقّي الوحدات إلى بيئة إنتاج على محرك Docker. جرّب ثم أمهِل: تُجرَّب الترقية أولًا على نسخة مباشرة (والفشل لا يغيّر شيئًا)، ثم تُطبَّق بينما تُمهل البوابة الزوار لحظة. إعادة تشغيل: يتوقف Odoo ويترقّى ويبدأ كما كان.",
    seamless_upgrade_mode_staging: "الأمر نفسه لبيئات التجهيز.",
    seamless_upgrade_mode_development: "الأمر نفسه لبيئات التطوير.",
    seamless_hold_seconds:
      "أثناء تطبيق الترقية، المدة التي تنتظر فيها الزيارات الجديدة (0 إلى 300). بعدها يرى الزوار صفحة جارٍ التحديث، وهي تفتح Odoo وحدها حين يعود.",
    seamless_long_upgrade_minutes:
      "الترقية التي استغرقت تجربتها أكثر من هذا طويلة: تنتظر الموافقة حيث تقول المرحلة اسأل (0 إلى 1440).",
    seamless_long_upgrade_action_production:
      "ما تفعله ترقية طويلة للإنتاج بعد تجربتها. اسأل: تعرض البيئة جاهز للتطبيق مع طبّق الآن وطبّق في. تابِع: تُطبَّق فورًا.",
    seamless_long_upgrade_action_staging: "الأمر نفسه لبيئات التجهيز.",
    seamless_long_upgrade_action_development: "الأمر نفسه لبيئات التطوير.",
    seamless_fast_snapshot:
      "قبل الترقية، انسخ كل قاعدة بيانات داخل PostgreSQL واربط ملفاتها، لإعادتها فورًا إن فشلت الترقية. إيقاف، أو حين يتعذّر أخذها: النسخة الاحتياطية المعتادة قبل التحديث.",
    project_upgrade_mode:
      "ما تختاره المشاريع الجديدة للترقيات: إعداد الخادم للمرحلة، أو جرّب ثم أمهِل، أو إعادة تشغيل. ويمكن لكل مشروع وفرع تغييره.",
    project_long_upgrade_action:
      "ما تختاره المشاريع الجديدة للترقيات الطويلة: إعداد الخادم للمرحلة، أو اسأل، أو تابِع. ويمكن لكل مشروع وفرع تغييره.",
    seamless_max_parallel:
      "كم تحديثًا سلسًا يعمل في الوقت نفسه على هذا الخادم، لكل منها نسخة ثانية من Odoo (من 1 إلى 20). وما زاد ينتظر في طابور النشر.",
    seamless_memory_headroom_percent:
      "الذاكرة التي تبقى حرة حين يبدأ تحديث سلس نسخته الثانية من Odoo (من 0 إلى 90 بالمئة من ذاكرة الخادم). لا يبدأ التحديث إلا إذا اتسعت النسخة فيما يتبقى بعدها، وإلا انتظر في طابور النشر.",
    seamless_when_full_production:
      "ما يفعله التحديث السلس للإنتاج حين لا يتسع الخادم لنسخته الثانية. انتظر المتّسع: ينتظر في طابور النشر (لا يعيد الإنتاج التشغيل من تلقاء نفسه أبدًا، ويمكن للمسؤول اختيار حدّث الآن بإعادة تشغيل). انتظر ثم أعد التشغيل: ينتظر حتى المدة أدناه ثم يُحدَّث بإعادة تشغيل. أعد التشغيل فورًا: يُحدَّث بإعادة تشغيل الآن.",
    seamless_when_full_staging: "الأمر نفسه لبيئات التجهيز.",
    seamless_when_full_development: "الأمر نفسه لبيئات التطوير.",
    seamless_queue_max_wait_minutes:
      "كم ينتظر التحديث الذي تقول مرحلته انتظر ثم أعد التشغيل قبل أن يُحدَّث بإعادة تشغيل (من 1 إلى 10080).",
    project_when_full:
      "ما تختاره المشاريع الجديدة حين يمتلئ الخادم: إعداد الخادم للمرحلة، أو الانتظار، أو الانتظار ثم إعادة التشغيل، أو إعادة التشغيل. ويمكن لكل مشروع وفرع تغييره.",
    alerts:
      "أبلغ الناس حين يحتاج شيء إلى انتباه (مهمة فاشلة، بيئة متوقفة، قرص ممتلئ)، بالبريد وwebhooks؛ متوقف: لا يُرسل أي تنبيه ولا يُعرض.",
    alert_super_admins: "أرسل رسائل التنبيه إلى كل مسؤول أعلى له عنوان بريد.",
    super_admin_mail_updates: "مرة واحدة لكل إصدار، حين يتوفر إصدار أحدث من اللوحة.",
    super_admin_mail_plugins:
      "ترخيص يوشك على الانتهاء، أو إضافة أو ميزة مدفوعة أُوقفت أو عادت أو أُزيلت. انتبه: يشمل هذا التحذير الأمني من أن ملفات إضافة قد تغيّرت. عند الإيقاف يبقى ذلك التحذير في سجل التدقيق فقط.",
    super_admin_mail_account_requests:
      "تبقى الرسالة تصل المسؤولين. عند الإيقاف يجد المسؤول الأعلى الطلب في صفحة الحسابات.",
    super_admin_mail_sub_addresses:
      "حصل حساب على عنوان يشارك صندوق بريده مع حساب آخر (حين تكون قاعدة هذه العناوين تمييز الحساب). إشعار أمني يُفضَّل إبقاؤه. عند الإيقاف يبقى في سجل التدقيق فقط.",
    super_admin_mail_access_rules:
      "غيّر أحدهم من يمكنه الوصول إلى بيئة. إشعار أمني يُفضَّل إبقاؤه. عند الإيقاف لا يجد المسؤول الأعلى التغيير إلا في سجل التدقيق، وتبقى الرسالة تصل مسؤولي المشروع وعملاءه.",
    super_admin_mail_maintenance: "الصيانة حين تُخطَّط، وتذكيراتها، ونتيجتها. لا يتأثر المسؤولون ولا العملاء.",
    super_admin_mail_projects:
      "طلبات الوصول المؤقت، ومراجعات الوصول، والتحديثات المفروضة أو المجدولة. عند الإيقاف تصل الرسالة مسؤولي المشروع الآخرين فقط: وفي مشروع بلا مسؤول آخر ينتظر الطلب حتى يفتح أحدهم المشروع.",
    super_admin_mail_demo_requests: "تبقى الرسالة تصل غيرهم ممن يديرون العروض التجريبية.",
    alert_emails: "عناوين إضافية تستقبل رسائل التنبيه، مفصولة بفواصل (صندوق المناوبة مثلًا).",
    alert_job_failed: "نبّه حين تفشل مهمة (مع الشرح المبسّط ورابط).",
    alert_update_failed: "نبّه حين يفشل تحديث ويُرجع، أو يفشل إرجاعه أيضًا.",
    alert_backup_failed: "نبّه حين تفشل نسخة احتياطية (يدوية أو يومية أو قبل تغيير).",
    alert_instance_down: "نبّه حين لا تجيب بيئة يُفترض أنها تعمل لمدة alert_instance_down_minutes.",
    alert_instance_down_minutes: "الدقائق التي يجب أن تبقى فيها البيئة متوقفة قبل التنبيه.",
    alert_wait_for_modules:
      "لا تُعدّ البيئة متوقفة ما دام أودو فيها يثبّت وحدات أو يحدّثها، فهو لا يجيب أحدًا أثناء ذلك. وتُحسب الدقائق من آخر أثر لهذا العمل في سجلها.",
    stall_watch: "انظر إلى البيئة التي تعمل ولا تجيب: هل تعمل فعلًا، على الوحدات مثلًا، أم أنها عالقة، ولماذا.",
    stall_minutes: "الدقائق التي لا يتحرك فيها شيء في بيئة لا تجيب قبل أن تُعدّ عالقة.",
    stall_cpu_percent: "النسبة المئوية من نواة معالج واحدة، في المتوسط، التي تُعدّ فوقها البيئة التي لا تجيب عاملةً.",
    stall_long_minutes: "الدقائق التي يُبلَّغ بعدها أيضًا عن بيئة تعمل ولا تجيب أحدًا ولا تكتب جديدًا في سجلها.",
    stall_page_seconds:
      "الثواني التي لا تجيب فيها البيئة، وهي تثبّت وحدات أو عالقة، قبل أن يرى زوارها صفحة تقول ذلك بدل الانتظار. 0: أبدًا.",
    stall_ask_where: "اسأل التطبيق العالق أين يقف في شيفرته. يكتب الجواب في سجله الخاص ويتابع.",
    stall_end_program_minutes:
      "الدقائق التي تبقى فيها البيئة عالقة قبل أن يُنهى تلقائيًا برنامج بدأته وتنتظره (كبرنامج يطبع مستندًا). وقد ينتهي معه تثبيت يحتاج إليه. 0: أبدًا، ويقرر أحدهم من صفحة البيئة.",
    install_modules_max_minutes:
      "الدقائق التي قد يستغرقها تثبيت الوحدات من صفحة البيئة. بعدها يُوقف وتُعاد البيئة إلى ما كانت عليه.",
    install_modules_quiet_minutes:
      "الدقائق التي قد يمر فيها تثبيت من صفحة البيئة دون أن يكتب جديدًا قبل أن يُوقف تلقائيًا وتُعاد البيئة إلى ما كانت عليه. 0: أبدًا، ويقرر أحدهم من صفحة البيئة.",
    alert_disk: "نبّه حين تنخفض المساحة الحرة على القرص تحت alert_disk_free_percent.",
    alert_disk_free_percent: "المساحة الحرة، نسبةً مئوية من القرص الذي يضم ODOO_ROOT، التي يُرسل التنبيه تحتها.",
    alert_memory: "نبّه حين تبقى ذاكرة الخادم فوق capacity_warning_percent لمدة alert_memory_minutes.",
    alert_memory_minutes: "الدقائق التي يجب أن تبقى فيها الذاكرة فوق حد التنبيه قبل التنبيه.",
    alert_drift: "نبّه حين تُغيَّر بيئة خارج اللوحة (انحراف).",
    alert_public_link: "نبّه حين لا يكون للوحة أو لبيئة عاملة رابط عام لمدة alert_public_link_minutes.",
    alert_public_link_minutes: "الدقائق دون رابط عام قبل التنبيه.",
    alert_certificate: "نبّه حين يتعذّر إصدار شهادة نطاق مخصص أو تجديدها، أو تنتهي خلال alert_certificate_days.",
    alert_certificate_days: "الأيام قبل انتهاء الشهادة التي تُعرض ابتداءً منها ويُنبَّه بها على أنها قاربت الانتهاء.",
    offsite_backups:
      "انسخ النسخ الاحتياطية خارج هذا الخادم، إلى التخزين الذي يختاره OFFSITE_PROVIDER (تخزين متوافق مع S3، أو خادم SFTP، أو مجلد WebDAV، أو Google Drive)، ومع كل نسخة بيان بمجاميع SHA-256 موقّع بمفتاح Ed25519 الخاص باللوحة.",
    offsite_endpoint:
      "عنوان واجهة S3 للتخزين، مثل https://<account>.r2.cloudflarestorage.com أو https://s3.eu-central-1.amazonaws.com (https؛ وhttp لـ localhost فقط).",
    offsite_region: "منطقة الحاوية (auto لـ Cloudflare R2، وإلا us-east-1 أو eu-central-1 أو غيرها).",
    offsite_bucket: "الحاوية التي تذهب إليها النسخ (أنشئها أولًا واجعلها خاصة).",
    offsite_prefix: "مجلد داخل الحاوية لنسخ هذه اللوحة (يمكن لعدة لوحات مشاركة حاوية واحدة).",
    offsite_addressing:
      "طريقة عنونة الحاوية: path (العنوان/الحاوية/الملف: R2 وMinIO وB2 وS3) أو virtual (الحاوية.العنوان/الملف).",
    offsite_access_key_id: "معرّف مفتاح وصول يُسمح له بالقراءة والكتابة في الحاوية.",
    offsite_secret_access_key: "المفتاح السري لمفتاح الوصول هذا (يُخزَّن مشفّرًا).",
    offsite_provider: "أين تذهب النسخ الجديدة خارج الخادم. تبقى النسخ السابقة لأي تغيير في مكانها، ومعروضة مع تخزينها.",
    offsite_sftp_host: "SFTP: اسم مضيف الخادم أو عنوان IP الخاص به.",
    offsite_sftp_port: "SFTP: منفذ SSH للخادم.",
    offsite_sftp_user: "SFTP: اسم المستخدم لتسجيل الدخول.",
    offsite_sftp_password: "SFTP: كلمة المرور (تُخزَّن مشفّرة)؛ اتركها فارغة حين يُستخدم مفتاح خاص.",
    offsite_sftp_private_key:
      "SFTP: مفتاح خاص دون عبارة مرور، بصيغة OpenSSH أو PEM (يُخزَّن مشفّرًا)؛ يُستخدم بدل كلمة المرور حين يُضبط.",
    offsite_sftp_host_key:
      "SFTP: مفتاح المضيف العام للخادم كما يطبعه ssh-keyscan (ssh-ed25519 AAAA...). مطلوب: يُرفض الخادم الذي يعرض مفتاحًا آخر.",
    offsite_sftp_path: "SFTP: المجلد الذي تذهب إليه النسخ (في مجلد المستخدم، أو مسار مطلق)؛ يُنشأ إن لم يوجد.",
    offsite_webdav_url:
      "WebDAV: عنوان المجلد الذي تذهب إليه النسخ، مثل https://cloud.example.com/remote.php/dav/files/backup/sudoo (https؛ وhttp لـ localhost فقط).",
    offsite_webdav_user: "WebDAV: اسم المستخدم.",
    offsite_webdav_password: "WebDAV: كلمة المرور أو كلمة مرور التطبيق (تُخزَّن مشفّرة).",
    offsite_gdrive_folder_id:
      "Google Drive: معرّف المجلد الذي تذهب إليه النسخ (الجزء الأخير من عنوانه). يحتاج حساب الخدمة إلى مجلد في محرك مشترك هو عضو فيه.",
    offsite_gdrive_service_account:
      "Google Drive: مفتاح JSON لحساب خدمة (يُخزَّن مشفّرًا). اتركه فارغًا لاستخدام رمز تحديث OAuth بدلًا منه.",
    offsite_gdrive_client_id: "Google Drive، OAuth: معرّف عميل OAuth الخاص بك.",
    offsite_gdrive_client_secret: "Google Drive، OAuth: سرّ ذلك العميل (يُخزَّن مشفّرًا).",
    offsite_gdrive_refresh_token: "Google Drive، OAuth: رمز تحديث بصلاحية Drive (يُخزَّن مشفّرًا).",
    offsite_other_stages:
      "انسخ النسخ الاحتياطية لبيئات التجهيز والتطوير خارج الخادم أيضًا (تُنسخ نسخ بيئات الإنتاج دائمًا ما دامت النسخ خارج الخادم مفعّلة).",
    offsite_kinds:
      "أي النسخ الاحتياطية تُنسخ، مفصولة بفواصل: manual وdaily وdeletion وbefore-update وbefore-restore وbefore-rollback وbefore-repair وstaging-copy وbefore-upgrade.",
    offsite_keep_daily_production: "الإنتاج: احتفظ بأحدث نسخة من كل يوم من هذا العدد من الأيام الأخيرة.",
    offsite_keep_monthly_production: "الإنتاج: واحتفظ أيضًا بأحدث نسخة من كل شهر من هذا العدد من الأشهر الأخيرة.",
    offsite_keep_daily_other: "التجهيز والتطوير: احتفظ بأحدث نسخة من كل يوم من هذا العدد من الأيام.",
    offsite_keep_monthly_other: "التجهيز والتطوير: واحتفظ أيضًا بأحدث نسخة من كل شهر من هذا العدد من الأشهر.",
    offsite_verify_days:
      "نزّل أحدث نسخة لكل بيئة وافحصها من جديد (التوقيع وكل مجموع تحقق) حين لا تكون أي نسخة قد فُحصت منذ هذا العدد من الأيام؛ 0: فقط عند الطلب.",
    offsite_timeout_seconds: "الثواني التي ينتظر فيها طلب واحد إلى التخزين ردًا.",
    alert_offsite_failed: "نبّه حين يتعذّر نسخ نسخة احتياطية خارج الخادم، أو تفشل نسخة في الفحص.",
    alert_offsite_missing:
      "نبّه حين تبقى بيئة إنتاج دون نسخة ناجحة خارج الخادم مدة alert_offsite_missing_hours (ما دامت النسخ خارج الخادم مفعّلة).",
    alert_offsite_missing_hours: "الساعات دون نسخة ناجحة خارج الخادم لبيئة إنتاج قبل التنبيه.",
    alert_recovery: "أرسل إشعارًا حين تنتهي مشكلة نُبّه بها (عادت إلى العمل، تحررت مساحة القرص).",
    alert_quiet_minutes: "يُرسل التنبيه نفسه مرة واحدة على الأكثر في هذا العدد من الدقائق؛ 0: في كل مرة.",
    alert_digest:
      "أرسل ملخصًا واحدًا في اليوم بالبريد بدلًا من كل تنبيه عند حدوثه (وتبقى webhooks والجرس تستقبل كل تنبيه فورًا).",
    alert_digest_time: "وقت إرسال الملخص اليومي (HH:MM، بتوقيت TIMEZONE).",
    alert_webhook_timeout_seconds: "الثواني التي قد يستغرقها webhook في الرد قبل أن يُعدّ الإرسال فاشلًا.",
    notifications_keep_days: "عدد الأيام التي يعرض فيها الجرس الإشعار؛ ولا يُعرض الأقدم. 0: بلا حد للعمر.",
    notifications_keep_items: "إشعارات الدفع والبناء المحفوظة للجرس؛ ويُحذف الأقدم أولًا.",
    preferences_max_kb: "أكبر حجم لطرق العرض وعوامل التصفية والمفضلة وخيارات الإشعارات المحفوظة لشخص واحد.",
    search_history_enabled:
      "يحفظ البحث الصفحات والمشاريع التي يفتحها كل شخص منه ويقترحها عليه مجددًا. عند الإيقاف: يُخفى عن الجميع ولا يُحفظ شيء.",
    search_history_default: "هل يكون سجل البحث مفعّلًا لمن لم يختر بنفسه في «حسابي». يبقى اختيار الشخص نفسه هو المعتمد.",
    alert_webhook_1_url: "Webhook 1: العنوان الذي تُرسل إليه التنبيهات (https).",
    alert_webhook_1_secret: "Webhook 1: مفتاح توقيع X-Sudoo-Signature ‏(HMAC-SHA256).",
    alert_webhook_1_format: 'Webhook 1: "json" ‏(JSON موقّع) أو "slack" أو "discord" أو "teams" ‏(incoming webhooks).',
    alert_webhook_2_url: "Webhook 2: العنوان الذي تُرسل إليه التنبيهات (https).",
    alert_webhook_2_secret: "Webhook 2: مفتاح توقيع X-Sudoo-Signature ‏(HMAC-SHA256).",
    alert_webhook_2_format: 'Webhook 2: "json" أو "slack" أو "discord" أو "teams".',
    alert_webhook_3_url: "Webhook 3: العنوان الذي تُرسل إليه التنبيهات (https).",
    alert_webhook_3_secret: "Webhook 3: مفتاح توقيع X-Sudoo-Signature ‏(HMAC-SHA256).",
    alert_webhook_3_format: 'Webhook 3: "json" أو "slack" أو "discord" أو "teams".',
    marketplace:
      "استخدم متجر إضافات Sudoo.sh: سجّل لدى الخادم المركزي (Hub)، وأرسل نبضة موقّعة كل 15 دقيقة، وثبّت الإضافات. متوقف: لا تتصل اللوحة بالخادم المركزي أبدًا؛ وتبقى الإضافات المجانية المثبتة تعمل.",
    hub_url: "عنوان مركز Sudoo.sh ‏(https؛ وhttp فقط لـ localhost أثناء الاختبار).",
    hub_public_keys:
      "المفاتيح العامة الجذرية للخادم المركزي (Ed25519، base64url، مفصولة بفواصل)؛ فارغ: المفاتيح التي يأتي بها هذا الإصدار لـ hub.sudoo.sh، أو مفاتيح الخادم المركزي كما رُئيت أول مرة لخادم مركزي آخر.",
  },
  editor: {
    secretSet: "معيّن. اكتب لاستبداله",
    secretNotSet: "غير معيّن",
    pickColour: "اختر لونًا",
    firstByName: "الأولى حسب الاسم",
    notInstalled: (id) => `${id} (غير مثبّتة)`,
  },
  lastOffer: {
    odoo_enabled: "مقفل: لا شيء آخر معروض للبيئات الجديدة. شغّل ERPNext أولًا.",
    frappe_enabled: "مقفل: لا شيء آخر معروض للبيئات الجديدة. شغّل Odoo أولًا.",
  },
  defaultPassword: {
    notice: "ما زالت البيئات الجديدة تحصل على تسجيل الدخول المعروف admin / admin في Odoo. غيّر كلمة مرور admin في Odoo.",
    goToField: "اذهب إلى الحقل",
  },
  tags: {
    set: "معيّن",
    notSet: "غير معيّن",
    afterRestart: "يُطبَّق بعد إعادة التشغيل",
    plugin: "إضافة، تحتاج إلى إعادة تشغيل",
  },
  env: {
    empty: "فارغ",
    useEnv: "استخدم ‎.env",
    backToEnv: (title) => `عاد «${title}» إلى قيمة ‎.env`,
  },
  invalid: {
    notice: (n) =>
      n === 1
        ? "لإعداد واحد قيمة خاطئة في ‎.env، لذا تُستخدم قيمته الافتراضية. ما زال بالإمكان حفظ الإعدادات الأخرى. صحّحه هنا أو في ‎.env:"
        : `لـ ${n} إعدادات قيم خاطئة في ‎.env، لذا تُستخدم قيمها الافتراضية. ما زال بالإمكان حفظ الإعدادات الأخرى. صحّحها هنا أو في ‎.env:`,
    row: (value, why) =>
      value === null
        ? [`القيمة في ‎.env خاطئة (${why})، لذا تُستخدم القيمة الافتراضية. عيّن قيمة هنا، أو صحّح ‎.env.`]
        : ["القيمة في ‎.env، ", value, `، خاطئة (${why})، لذا تُستخدم القيمة الافتراضية. عيّن قيمة هنا، أو صحّح ‎.env.`],
  },
  testEmail: {
    title: "أرسل رسالة تجريبية",
    text: "تستخدم إعدادات البريد المحفوظة",
    sent: "أُرسلت الرسالة التجريبية",
    check: (to) => `تحقّق من ${to}، ومن مجلد الرسائل غير المرغوب فيها في المرة الأولى`,
    notSent: "لم تُرسل",
    open: "أرسل تجربة",
    texts: "نصوص الرسائل",
  },
  testAlert: {
    send: "أرسل تنبيهًا تجريبيًا",
    to: (addresses) => `إلى ${addresses}`,
    answered: (n, status) => `ردّ Webhook ${n} بالحالة ${status}`,
    unsaved: ". لم تُستخدم التغييرات غير المحفوظة",
    sent: "أُرسل التنبيه التجريبي",
    notSent: "لم يُرسل التنبيه التجريبي",
  },
  tabState: {
    unsaved: (n) =>
      n === 1
        ? "تغيير واحد غير محفوظ"
        : n === 2
          ? "تغييران غير محفوظين"
          : n <= 10
            ? `${n} تغييرات غير محفوظة`
            : `${n} تغييرًا غير محفوظ`,
    restart: "ينتظر إعادة التشغيل",
  },
  saved: "حُفظت الإعدادات",
  notSaved: "لم تُحفظ",
  restarting: "جارٍ إعادة التشغيل",
  restartingText: "تعود اللوحة خلال ثوانٍ",
  restarted: "أُعيد تشغيل اللوحة",
  notRestarted: "لم يُعد التشغيل",
  pending: "بعض التغييرات تنتظر إعادة التشغيل. تبقى البيئات والروابط وتطبيق الويب تعمل أثناء إعادة تشغيل اللوحة.",
  exposure: {
    now: (mode, url) => ["الآن: ", mode, ". عنوان اللوحة: ", url],
    noAddress: "غير معروف بعد",
    certificate: {
      waiting: "يُطلب الآن شهادة اسم اللوحة.",
      active: "شهادة اسم اللوحة صالحة.",
      failed: "تعذّر إصدار شهادة اسم اللوحة حتى الآن:",
    },
    managedName: {
      serving: (name) => ["اسم اللوحة من Sudoo.sh: ", name, ". ويحل محله أي اسم خاص بك (اسم اللوحة)."],
      waiting: "يُطلب الآن اسم اللوحة من Sudoo.sh.",
      notOffered: "لا يمنح Sudoo.sh اللوحة اسمًا خاصًا بها الآن: تبقى اللوحة على عنوان الخادم.",
      failed: "تعذّر على Sudoo.sh منح اللوحة اسمها حتى الآن:",
    },
    change: "بعد إعادة التشغيل:",
    keepOpen:
      "أبقِ هذه الصفحة مفتوحة على العنوان الحالي إلى أن يعمل العنوان الجديد. وإن تعذّر الوصول إلى اللوحة بعد ذلك فأعد EXPOSURE إلى قيمته في /opt/odoo/manager/.env ثم شغّل: docker compose up -d.",
    to: {
      direct:
        "تجيب البوابة على المنفذين 80 و443 لهذا الخادم. افتحهما للإنترنت (تتحقق جهة إصدار الشهادات من المنفذ 80). تنتقل اللوحة إلى اسمها (اسم اللوحة، أو الاسم العام للخادم) بعد إصدار شهادته، وحتى ذلك الحين إلى https://<عنوان الخادم> بشهادة اللوحة الخاصة التي تحذّر منها المتصفحات مرة واحدة. تنتقل البيئات إلى أسمائها المُدارة ونطاقاتها المخصصة وتتغير روابطها. وتُفعَّل النطاقات المخصصة (acme) ما لم يُضبط CUSTOM_DOMAINS في ‎.env.",
      proxy:
        "تستمع اللوحة والبوابات على 127.0.0.1 فقط. يجب أن يوجّه وكيلك اسم اللوحة إلى منفذ اللوحة وعنوان كل بيئة إلى منفذ بوابتها، وأن يرسل عنوان الزائر في X-Real-IP. تتغير الروابط إلى العناوين التي يقدّمها وكيلك.",
      tunnel:
        "تحصل كل بيئة واللوحة على عنوان نفق يتغير حين يُعاد تشغيل الموصل. لم تعد اللوحة تحتاج إلى المنفذين 80 و443، لكن الأسماء المُدارة والنطاقات المخصصة ما زالت تحتاج إليهما.",
    },
  },
  restart: "أعد تشغيل اللوحة",
  resources: {
    priorityTitle: "الأولوية تحت الضغط",
    priorityText:
      "حين يكون الخادم مشغولًا، يحصل الإنتاج على المعالج والذاكرة أولًا، ثم التجهيز، ثم التطوير. لا تعمل هذه الأوزان إلا عند التنافس: على خادم هادئ تحصل كل بيئة على كل ما تطلبه",
    defaultsTitle: "الحدود الافتراضية لكل مرحلة",
    defaultsText:
      "كلها متوقفة افتراضيًا: يمكن للبيئات استخدام الخادم كله. 0 تعني غير محدد: دون حد، أو القيمة الافتراضية لـ Odoo نفسه. ولكل مشروع أن يضبط قيمه لكل مرحلة ولكل فرع قيمه (ضمن العمود الأخير)، وللمسؤول أن يتجاوز أيًّا منها لبيئة واحدة من تبويب إعداداتها. تُطبَّق التغييرات عند تشغيل البيئة في المرة التالية",
    knob: "الإعداد",
    maximum: "مالكو المشاريع، حد أقصى",
    maximumText:
      "العمود الأخير هو أقصى ما يضبطه مالك المشروع (صلاحية موارد المشاريع) لمشروع أو فرع؛ 0: دون حد أقصى. ولا يتقيد به المسؤولون، هنا أو في تبويب إعدادات البيئة",
    cell: (row: string, stage: string) => `${row}، ${stage}`,
    rows: {
      priority_cpu_weight: { label: "وزن المعالج", hint: "حصة المعالج تحت الضغط؛ القيمة الافتراضية هي 1024" },
      priority_memory_reservation: {
        label: "ذاكرة Odoo المحفوظة تحت الضغط",
        hint: "حد مرن (512m، 1g)؛ تُستعاد الذاكرة من غيرها أولًا. 0: لا شيء",
      },
      priority_db_memory_reservation: {
        label: "ذاكرة قاعدة البيانات المحفوظة تحت الضغط",
        hint: "الأمر نفسه لقاعدة البيانات",
      },
      priority_oom_score: {
        label: "درجة نفاد الذاكرة",
        hint: "حين تنفد الذاكرة، يُوقَف صاحب الدرجة الأعلى أولًا (-999 إلى 1000)",
      },
      odoo_workers: { label: "عمّال HTTP", hint: "0: الوضع متعدد الخيوط" },
      odoo_cron_threads: { label: "عمّال المهام المجدولة", hint: "0: القيمة الافتراضية لـ Odoo ‏(2)؛ ‎-1: إيقاف" },
      odoo_limit_request: { label: "الطلبات لكل عامل", hint: "0: القيمة الافتراضية لـ Odoo" },
      odoo_limit_memory_soft_mb: {
        label: "ذاكرة العامل قبل إعادة تشغيله، MB",
        hint: "0: القيمة الافتراضية لـ Odoo ‏(2048)",
      },
      odoo_limit_memory_hard_mb: { label: "أقصى ذاكرة للعامل، MB", hint: "0: القيمة الافتراضية لـ Odoo ‏(2560)" },
      odoo_limit_time_cpu: { label: "وقت المعالج لكل طلب، بالثواني", hint: "0: القيمة الافتراضية لـ Odoo ‏(60)" },
      odoo_limit_time_real: { label: "الوقت الكلي لكل طلب، بالثواني", hint: "0: القيمة الافتراضية لـ Odoo ‏(120)" },
      odoo_memory_limit: { label: "ذاكرة Odoo", hint: "512m، 4g؛ 0: دون حد" },
      odoo_cpu_limit: { label: "معالجات Odoo", hint: "أنوية؛ 0: دون حد" },
      db_memory_limit: { label: "ذاكرة قاعدة البيانات", hint: "512m، 4g؛ 0: دون حد" },
      db_cpu_limit: { label: "معالجات قاعدة البيانات", hint: "أنوية؛ 0: دون حد" },
      odoo_limit_time_real_cron: { label: "مهلة الإجراءات المجدولة، ثوانٍ", hint: "0: الافتراضي في Odoo (مهلة HTTP)" },
      db_max_connections: {
        label: "اتصالات قاعدة البيانات",
        hint: "max_connections في PostgreSQL؛ 0: الافتراضي (100)",
      },
    },
    reserved: (reserved: string, usable: string) =>
      `المحجوز لكل البيئات الآن: ${reserved} من ${usable} يستطيع هذا الخادم توفيرها للبيئات`,
    overReserved:
      "الذاكرة المحجوزة أكثر مما يستطيع الخادم توفيره: تحت الضغط لا يمكن الوفاء بكل حجز. خفّض الحجوزات أو أضف ذاكرة",
  },
  marketplace: {
    title: "متجر الإضافات",
    text: "إضافات من Sudoo.sh: الاتصال بالخادم المركزي، وربط هذه اللوحة بحساب على app.sudoo.sh",
    open: "افتح الإضافات",
  },
  other: { title: "أخرى", text: "إعدادات لا تجمعها هذه الصفحة في مجموعة بعد" },
  managed: {
    status: "الحالة",
    active: "تعمل",
    off: "معطّلة في هذه اللوحة",
    notOffered: "لا يتيحها Sudoo.sh بعد",
    notLinked: "هذه اللوحة غير مرتبطة بحساب Sudoo.sh",
    base: "تنتهي الأسماء بـ",
    company: "تسمية الشركة",
    companyLater: "تُختار مع أول اسم",
    used: "الأسماء المستخدمة",
    usedOf: (used, limit) => (limit == null ? `${used}` : `${used} من ${limit}`),
    addresses: "العناوين العامة المُرسلة",
    noAddress: "لم يُعثر على أي عنوان: اضبط PUBLIC_IPV4 أو PUBLIC_IPV6 (الإعدادات، الخطة)",
    lastChecked: "آخر فحص",
    never: "أبدًا",
    pending: (n) =>
      n === 1 ? "اسم واحد بانتظار التحرير" : n === 2 ? "اسمان بانتظار التحرير" : `${n} أسماء بانتظار التحرير`,
    checkNow: "افحص الآن",
    checked: "فُحصت النطاقات الفرعية المُدارة",
    notChecked: "لم يتم الفحص",
  },
  restartSection:
    "الإعدادات الموسومة بأنها إضافة تختار الإضافة التي تؤدي مهمة ما؛ ويُطبَّق التغيير حين تُعاد تشغيل اللوحة. ويُرفض ذلك أثناء عمل المهام",
  server: { title: "الخادم", text: (path) => ["المجلدات والمنافذ وطريقة الوصول إلى اللوحة. غيّرها في ", path] },
  saveBar: {
    unsaved: (n) =>
      n === 1
        ? "تغيير واحد غير محفوظ"
        : n === 2
          ? "تغييران غير محفوظين"
          : n <= 10
            ? `${n} تغييرات غير محفوظة`
            : `${n} تغييرًا غير محفوظ`,
    in: (tabs) => ` في ${tabs}`,
    discard: "تجاهل",
    separator: "، ",
  },
};

export default { en, ar };
