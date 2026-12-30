# Changelog

All notable changes to this project are recorded in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- **Colour plugins.** A new kind of marketplace plugin gives the panel another colouring: tinted greys, a soft light at the
  top, a stronger main button and a glass top bar, made from the panel's own accent. A super admin turns one on under
  **Plugins**, **Colours**, without a restart, and sets how strong it is in dark and in light mode; each person can
  switch it off in **My account**. Text stays readable whatever the colours. The panel looks as before until one is turned
  on. New settings: `COLOUR_PLUGINS`, `COLOUR_PLUGINS_DEFAULT`, `COLOUR_PLUGINS_DARK` and `COLOUR_PLUGINS_LIGHT`.

## [3.21.2] - 2026-12-29

### Fixed

- **E-mails and alerts in Arabic.** Invitations, access requests, alerts, certificate and off-site copy alerts, the daily
  summary, plugin notices and the test e-mail now have an Arabic text. It goes to people whose panel is in Arabic; an
  address without an account and the chat channels follow **Default language**, and an invitation follows the person who
  invites. The Arabic e-mails about access name roles, rights and stages in Arabic. In the Arabic panel, the bell, the
  panel's own problems, the notes about a full server and the reasons of a refusal are in Arabic too. Signed webhooks and
  the API stay in English.
- **The audit log on a phone.** Each entry is a card: what happened across the full width, then the person, the instance,
  the time and the address. Long paths break after a slash, no longer letter by letter. Wider screens stay as they were.

## [3.21.1] - 2026-12-29

### Fixed

- **The status of a production instance that installs modules** started from Odoo itself is degraded, no longer down, and
  nobody is notified that it is down. An installation that hangs is still down.
- **English left in the Arabic panel and its e-mails.** The actions in the **Audit log**, **Why it failed** with what a failed
  update or build says, and what the **Status** tab found are now in Arabic. Names, versions and lines of a log stay as they
  are, and so do the API and the exports. The Arabic e-mail about a failed push gives its reason in Arabic, and the Arabic
  e-mails about a lifetime and an answered request write their dates in Arabic.

## [3.21.0] - 2026-12-29

### Added

- **The titles come in as on the sign-in page.** The title of every page, dialog and empty state comes in word by word, and
  the next step of a dialog with steps slides in from its side. **Interface effects** and the device's reduced motion turn
  it off, as before.

### Changed

- **New e-mails.** Every e-mail has a new design and new words, in English and Arabic. It reads as a short letter: the title
  says what happened, then come a few lines and one button. Colour comes in from the top and a landscape lies at the
  bottom: plum for ordinary messages, orange when something needs you, green when it went well. There is a night for dark
  mode. Titles are bold, in the modern font of the mail program or the device. Your company's name and logo, your accent colour, the texts you changed under **E-mail templates** and your own
  `layout.html` (`MAIL_TEMPLATES_DIR`) stay as they are.
- The e-mail about a failed push no longer shows the address of the repository, only its name.
- The e-mails about an instance whose time runs out show when it stops and when it will be deleted.

### Fixed

- The e-mail about a new sign-in left out its first sentence when it is sent at every sign-in.
- **The page of an instance on a window of middle width.** Its name and details keep their room, and the buttons take the next
  line when both do not fit. The details lay under **Open Odoo** and the name was cut to one letter.
- Why a shell cannot be opened, and the steps of a maintenance and how it ended, are in Arabic in the Arabic panel.
- **Arabic e-mails with a code.** The codes to sign in, to confirm an address and to confirm it is you, and the e-mail about
  a new sign-in, are written in Arabic for an account that uses the panel in Arabic. They always came in English, also when
  the Arabic text was there. Each has its own page under **E-mail templates**, so a text you changed in English stays
  for the accounts in English.

## [3.20.0] - 2026-12-27

**Instances on joined servers:** what a stuck instance offers, **Install modules** and stopping an installation work for instances on
the panel's own server. For an instance on a joined server they are refused until a newer Servers package is out.

### Added

- **Tells an instance that is busy from one that is stuck.** An instance that runs but answers nobody shows on its page
  what it does: the module it installs and how many there are, or that nothing moves in it any more and why, for example a
  document that does not get printed, a service outside that does not answer, or a lock in its database, with the place in the
  code when it can be found. The alert says the same. `STALL_WATCH`, `STALL_MINUTES`, `STALL_CPU_PERCENT`,
  `STALL_LONG_MINUTES` and `STALL_ASK_WHERE` steer it. The API has it as `not_answering`.
- **Get an instance that is stuck to answer again** from its page. It offers what fits the reason: end the program it waits
  for, end the open change in its database, or stop the installation and put back the modules that were not finished. An
  ordinary restart begins the same installation again. The panel looks again first and asks before it does anything.
  `STALL_END_PROGRAM_MINUTES` (0, off) ends such a program by itself. In the API: `ways` and the action `unblock`.
- **Install modules from the instance's page**, with the same choice of apps as for a new instance. Odoo's own Install button
  does it inside the Odoo that serves, which then answers nobody and can wait for itself. Here Odoo stops, a backup is taken,
  the modules are installed, and Odoo starts again; the job shows which module it is at, visitors see the page that says so,
  and it can be stopped. When it fails, the backup is put back. `INSTALL_MODULES_MAX_MINUTES` (60) says how long
  it may take, `INSTALL_MODULES_QUIET_MINUTES` (0, off) stops one that writes nothing new. In the API: the action
  `install-modules`, `stop-installing` and `installing`.
- **Visitors of an instance that installs apps see a page that says so**, with how far it is, instead of waiting until their
  browser gives up. It opens the instance by itself when it is ready. One that is stuck says that it does not answer.
  `STALL_PAGE_SECONDS` (20) says after how long; 0 turns it off.

## [3.19.0] - 2026-12-27

**Before you update a panel that has other servers joined to it:** the Servers package has to be 1.1.0 or newer (Plugins page), as for
3.18.1. Update the joined servers too: the new work with ERPNext and the new checks run on a joined server only when it runs
3.19.0 itself.

### Added

- **ERPNext projects can have a repository:** your own Frappe app, one app at its root. Make a new project of one, or
  connect one to an ERPNext project that has none. The panel reads which app it is and which versions it says it works with, and says why
  a repository cannot be used. The project keeps the version and the other apps its new instances get. Instances that run
  the app from a branch already become that branch's, without a restart and with the same address. Projects without a repository stay as they are.
- **ERPNext projects with a repository have branches.** The **Branches** tab shows them by stage with their newest commit,
  and each can run as an instance: ERPNext and the other apps as the project chose them, and your app at the branch's
  commit. A staging instance starts from a safe copy of production with the branch's code, and can be rebuilt from
  production. Locks, access, deploy windows, backup schedules and deleted branches work as for Odoo.
- **ERPNext changes go from development to staging to production** as Odoo's do. Comparing branches and the merge review
  say whether the data has to be migrated, and because of which files. The checklist before production looks at the last build, the
  backup, the versions, locks and capacity. **Use this branch for production** builds the branch's code first, makes
  a backup, and puts the code, the data and the branch back when something fails.
- **History and builds of an ERPNext branch:** which commit was built, by whom, how it went, the log and the reason of a
  failure, with a link to the commit. **Get latest code** updates the instance to the branch's newest commit. A push does not
  start anything for ERPNext yet, no new branch gets an instance by itself, and nothing starts after the panel's update.
- **Import an ERPNext site from another server** into an instance, with **Import a site** on its Backups card: the database, the
  public and private files and the configuration that `bench backup --with-files` makes. Everything is checked before anything is
  replaced, the apps and their versions too, and the uploaded SQL cannot act outside the instance's own database. What the
  instance holds is backed up first and put back when a step fails. The encryption key is taken over into production, so saved
  passwords stay readable; the dialog says so first when it is missing. Timed jobs are on there when they were on in the site. In staging and development the site is made safe as a
  copy of production. The limits are the new `FRAPPE_IMPORT_*` settings. In the API: `importable` and `import_unfinished` of an
  instance, and `uploads` and `accept_missing` for `POST .../imports/<id>/restore`.
- **The public demo shows ERPNext branches.** Orchard Foods has a made-up repository with four branches: production, staging and
  two in development, one of them with a build that failed and says why.
- **ERPNext images in two parts, off by default.** With `FRAPPE_BUILD_IN_PARTS` on, the apps at a release are built
  first and the apps that follow a branch are added on top, so a new commit of a branch does not build everything again.
- **ERPNext: the panel can tell which instances a push concerns, but updates none of them by itself yet.** What messages
  about a push, Instant updates and the regular check need for that is in place: one update for pushes that arrive
  together, the deploy windows of the stage and the project, locks, waiting for free memory and disk, and trying again
  after a failed download or backup. It stays switched off until a later version, no existing instance starts anything
  after the panel's update, and the API refuses to turn it on. Production will never be updated this way.
  `GET /deploy-queue` has two more reasons, `memory` and `disk`, and `can_restart`.
  Which apps of an instance a push will update can be chosen already (`follow` in `PATCH /instances/<name>`); the web app
  shows it once automatic updates can be turned on.
- **Choose which MCP plugin answers** when several are installed, in **Settings, Marketplace, MCP** (`MCP_PLUGIN`). Without a
  choice it is the first by name, as before.
- **The settings page shows five more settings**, with a text that says what each does: the check of the repository before a
  creation (two), the limit for wrong sign-in codes (two) and the largest file that the check of new code reads.
- **When an automatic repair is tried again is a setting** (`DRIFT_RESTORE_RETRY_MINUTES`, 30 minutes as before), also on the
  Settings page.
- **Bringing back a deleted instance with its data as it was.** When a new instance starts from the backup of a deleted
  one, with the same name and in the same project, the New instance form offers **Keep the data as it is**: e-mail and
  scheduled actions stay on (staging and development keep their own rule for e-mail). Without it the data is
  neutralised, as before, and the form says so. `RECREATE_KEEP_DATA` turns the choice off.

### Changed

- **Every title of the sign-in pages comes in word by word**, not only the first one: the code by e-mail, the second step, invitations,
  access requests, the licence and a new password. Choosing another way for the second step slides in as the other steps do.
  **Interface effects** and the device's reduced motion switch it off, as before.
- **The tabs of a project and of an instance or branch stay where they are.** The row no longer scrolls sideways: the tabs
  that do not fit are under **More**, and the open one is always in the row. So are the commands of a branch (Clone, Fork,
  Merge and the others) on a narrow screen.
- **The page that approves a plugin's address shows more:** the paths, which saved value is sent in which header, and, when
  it asks again after an update, what changed.
- **When an update changes how a plugin uses a saved secret, the panel asks for it again.**
- **Ask AI hides passwords in more kinds of files:** configuration (YAML, ini, `.env` style), shell and text files of the
  repository, also without quotes. Ordinary code stays readable.
- **ERPNext: new code is built only when there is room for it.** Before an update builds, the server's free memory
  (`FRAPPE_BUILD_MEMORY`) and disk (`FRAPPE_UPDATE_DISK_GB`, new; 0: as `FRAPPE_BUILD_DISK_GB`) are checked. Without room,
  the update stops with the reason and the instance runs on as it was. `FRAPPE_CHECK_SERVER=false` builds all the same.
- **ERPNext app code is read within the limits of other code.** A changed Python file that is a link, or larger than
  `CODE_CHECK_MAX_FILE_KB`, is not read and counts as one that needs a migration.
- **E-mails with a code show it alone on its line, large and once,** in English and Arabic and in the plain-text part, so it is
  easy to select and mail programs can offer to copy it. This now holds for the client portal's confirmations too. The
  subject says "verification code" and no longer holds the code. A text saved on the E-mail templates page stays as it is.
- The Arabic e-mail that confirms access rules has its hint about the code in Arabic.
- **The page of an Odoo instance whose copied data is not finished says why it is off** and what finishes it, with a button
  for a rebuild from production, on staging, and one for its backups.
- **The project of a fork is read as anyone can read it**, as its previews are, unless
  `PROJECT_PR_PREVIEWS_FORKS_ACCESS` is on: its module lists, branch lists and comparisons, and the check before an instance
  is created. A new instance of a private fork needs that setting, or a deploy key for the fork. Instances that exist
  update as before. The panel recognises the projects that previews made, earlier ones as long as their preview is still
  listed; `PROJECT_FORK_REPOSITORIES` names others, which are read so before they have a project too, and also when their
  app is downloaded for an ERPNext instance.

### Fixed

- **No "is down" alert while Odoo installs or updates modules.** Odoo answers nobody during an install started inside Odoo, so a
  large one was reported as an instance that is down. The minutes now count from the last sign of that work in the instance's log: an
  install that hangs is still alerted. `ALERT_WAIT_FOR_MODULES`, on by default, brings the earlier behaviour back when off.
- **Servers with different processors.** A panel whose other servers run on both amd64 and arm64 keeps the builds of the
  premium packages for each of them. It downloaded them again at every report of a server. Builds of older versions are
  still removed.
- Automatic restore tests (`RESTORE_TEST_EVERY_DAYS`) leave ERPNext instances out. Their checks are made for Odoo, so the test of an
  ERPNext production instance could only fail. The project's setting for it is hidden there.
- **Turning on automatic updates for an ERPNext instance through the API is refused in words that fit it.** The answer said
  that it runs plain Odoo.
- **ERPNext updates migrate only when they need to, also with an image that is there already.** When another instance had
  the same code before, the update did not look at what changed and always migrated the data. It now looks first. If the
  code cannot be downloaded for that, it migrates as before.
- **An address that names a tab an instance does not have opens its first tab** instead of an empty page.
- **The notice about a failed ERPNext update gives the reason in the reader's language**, as the build below it does. In
  the API, `update_failure` of an instance has `build` and `next_try`.
- **What a branch's new stage does is said in Arabic too**, in the branch's history.
- **A repository that cannot be read, or a branch that does not exist, is said when an instance is asked for**, or when
  a repository or a submodule is added to one, before anything is prepared. Until now the work started and then failed. A
  branch the panel knows is accepted when the repository does not answer. `CREATE_REPOSITORY_CHECK` turns the question
  off, and `CREATE_REPOSITORY_CHECK_SECONDS` (10) is the longest it may take.
- **What a person does not see is answered as something that does not exist**: the repository of a project or a branch, when
  its branches, access or modules are read, when an instance is created and when a repository or a submodule is added.
- **An administrator whose account has no password can give a role** with the second factor or passkey of the account. With
  neither, the message says whom to ask.
- **ERPNext: an unfinished copy of production that runs is stopped by the regular check**, with a note that says why and what
  to do. If it could not be stopped, it is tried again after `COPY_STOP_RETRY_SECONDS` (300). A finished copy is never touched.
- **ERPNext: the last state of an unfinished copy is kept more reliably.** It no longer expires after `ROLLBACK_HOURS`; it
  stays until the copy is refreshed or deleted. When the copy is deleted, a damaged backup is passed over for the one before
  it. When the state cannot be kept, only someone who may manage backups can delete the copy all the same.
- In the log of a copy's job, the copy's own name stays whole when production's name is part of it.
- **An instance whose import was not finished is treated in the same way:** the regular check stops it when it runs, and its
  last state is kept when it is deleted. The delete dialog says so. In the API: `import_last_state_at` of an instance.
- **The last state of an unfinished copy of an Odoo instance is kept too when it is deleted**, and stays as its deletion
  backup.
- **A link to one setting or place of a page keeps you there:** the page's short tour no longer starts by itself on such a
  visit. It starts at your next ordinary visit, and the small **?** beside the title still starts it at once.

## [3.18.1] - 2026-12-26

**Before you update a panel that has other servers joined to it:** update the Servers package to 1.1.0 first (Plugins page). With Servers
1.0.0, a joined server that still runs 3.18.0 cannot take the settings of a 3.18.1 panel. Update the joined servers too: some of
the new protections for copies, stages and the code of forks work on a joined server only when it runs 3.18.1 itself.

### Added

- **Do the limits fit?** An instance's **Resources** card says when its memory or processor limit is far above the
  highest use measured, or nearly reached, with that use, the period and a value that would fit. **Review the change**
  opens the usual question with the value filled in; nothing changes by itself. The first advice comes after a week of
  measurements with the same limits, two for production; until then the card says from which date. ERPNext instances and
  instances on Kubernetes have no advice yet. `RIGHT_SIZE_ADVICE` turns it off, and every limit of it is a
  setting (`RIGHT_SIZE_*`).
- **ERPNext: an optional limit for the disk space of the images** that updates leave behind (`FRAPPE_IMAGES_MAX_GB`, in
  GB; 0, the default, is no limit, as before). Above it the oldest images that nothing needs are removed after an update or
  a deletion. An image that an instance runs or that a kept backup needs is never removed.
- **A limit for wrong sign-in codes of one account**, whatever address they come from: 10 in 30 minutes
  (`SIGN_IN_CODE_MAX_FAILURES`, `SIGN_IN_CODE_WINDOW_MINUTES`). A finished sign-in starts the count again, and passkeys and
  open sessions are not affected.
- **A limit for the files that the check of new code reads** (`CODE_CHECK_MAX_FILE_KB`, 2048 KB). A change of a larger file
  counts as one that needs the upgrade.

### Changed

- **Changing an instance's stage needs the right to manage its project**, as changing the stage of its branch does
  (`projects.manage`; 403 with the code `stage_not_allowed` otherwise). The Settings tab says so. A new instance needs
  the right to create instances in the stage it gets.
- **Previews of pull requests from forks read what is public only.** `PROJECT_PR_PREVIEWS_FORKS_ACCESS` (off) lets them
  use the panel's own access to GitHub, for private forks. Previews that exist already go on as before.
- **ERPNext: when new code cannot be built, the panel says what was missing.** For example the app, its branch and the
  package or version that does not exist, that the instance still has the version from before, and what to do, in English
  and Arabic. Before, it said that the error was not recognised. What the build itself wrote stays in the log, for the
  people who may read it (`failure.build` in the API).
- **ERPNext instances start sooner**, so an update interrupts them for a shorter time. The panel asks every second whether a
  service that starts is ready (`FRAPPE_READY_CHECK_SECONDS`, with Docker 25 or newer; before, every 5 seconds), and the
  preparing step writes its settings at once. The services of an instance are made anew once, at its next start.
- **Giving somebody a role that manages accounts or the panel's settings asks to confirm it's you**, for example when a
  maintainer becomes an administrator. Without a second factor, your password confirms it.
- **Copies in backup storage are checked against the panel's own record** of their checksum and encryption, and an
  encrypted copy is tied to its name. Copies made before stay readable; one that the panel has no record of is restored
  and checked with a notice that says so. An earlier version of the panel cannot read encrypted copies made from now on.
- **On a phone, notices show at the top, below the header, and no longer cover the main button of a page or a dialog.** The
  newest is shown in full and the others are counted behind it; a swipe to either side or the close button removes it.
  Wider screens are unchanged.

### Fixed

- **Names in the web app's addresses are always written as one name**, whatever characters a branch, an instance or a
  file has in it, so a button acts on exactly what it shows. A check in the web app's tests keeps it so. Branch names
  that Git itself does not allow are no longer listed.
- **Moving from Odoo.sh over SSH works for branches with a slash** (`feature/x`).
- **Commands to copy** put a branch name with special characters in quotes.
- **Signing out, or a session that ended**, also clears what the browser kept of its pages, before anybody else signs in.
- **SVG pictures** opened by their own address are only pictures, and forms or frames in them are refused on upload.
- **The web service passes a request on once all of it has arrived**, so slow connections do not hold up other people. A
  file of the web app that is not there answers 404 and is not cached. The visitor's address comes from a proxy's or
  the gateway's header only while the web service listens where `EXPOSURE` needs it.
- **The nginx example** for the panel sets `Connection` itself. Servers with a copy of the earlier example should take
  the new `map` block and `Connection` line.
- **Pages the panel opens in a new tab** (an instance, GitHub, a payment page) are web addresses only, and have no
  connection back to the panel's tab.
- **Submodules follow the project's rules in every case.** The rule that a submodule from another project has to be allowed
  under **Projects allowed as submodules** now also covers relative addresses, submodules inside submodules and every way
  of writing an address. An update that brings one that is not allowed ends with the message that names it, and the
  instance goes on with the code it had.
- **The products of an instance are copied to its new code only from the panel's own folder.** A repository that has a link
  named `.sudoo-products` gets a message that says to remove it.
- **Backups of a deleted instance keep the rights of its stage** after its branch is deleted too: a backup of production is
  for those who may use production's backups. The stage is written into each new backup. An older backup whose branch no
  longer exists counts as one of production.
- **An API token ends with the account that made it.** A token of a deleted account is refused, as one of a disabled
  account already was. A token made on the server's command line belongs to no account and goes on working.
- **Open pages follow a change of rights at once.** Live updates and followed logs keep to the rules of every other
  request, look again every minute, and connect again when somebody's role changes. Client accounts read their logs in the
  client portal.
- **What belongs to a project is shown to the people who see that project**: its repository's branches, submodules and
  deploy keys, its instances' resources, its place in the list of a product's users, and the jobs of instances that were
  deleted since. A deploy key of a project is deleted by the people who manage the project.
- **Alerts and subscriptions of a project closed by its client** are shown to the people the client lets in, as the rest of
  the project is.
- **A notification channel sends the news of the branches that its creator sees.** A channel whose creator has no account any
  more sends the news of what everybody sees: make it again for a restricted branch.
- **The right to lock a whole project** is the one held in that project.
- **A request that waits in the capacity queue** also starts when its instance belongs to a project, for people whose role
  in the panel allows it. It keeps to the rights of the moment it starts, also for the backup or the production data it was
  asked for.
- **Access to production: "Back office only" knows the website's languages** (`/fr/web/login` is `/web/login`), and a change
  of the rules counts at once for browsers that are already connected.
- **A new branch starts at a commit of the repository's own branches.**
- **The hourly limits of access requests count the whole hour.**
- **Checks of an instance's health** ask the instance itself and end after a set time, also when it answers slowly.
- **The check whether new code needs an upgrade, and the reading of a Product**, use the repository's own files only: a
  link to somewhere else is not followed.
- **ERPNext: no image is removed while another job may be about to use it**, such as an instance that is being created or an
  update that may have to be put back. The images are looked at again after the next update.
- **A project without a repository speaks of no branches on its Access, Settings and Backups tabs either**: no empty Locked
  branches card, no right to create a branch, no steps for going back to Odoo.sh, and no branches in the texts of its
  resources, Open Odoo, backup schedule and handoff pack, or in its instances' settings. One right is "1 right", and
  staging has the same Arabic name everywhere.
- **An Odoo instance stays off until the data copied into it is ready.** When a rebuild from production, a restore of
  another instance's backup, an import or an upgrade test stops in the middle, no visit, restart or repair starts the
  instance. A new rebuild or restore finishes it.
- **Copied data is neutralised and masked before the copy's own code runs**, the migration of an upgrade test included.
- **A new instance with the name of a deleted one** neutralises the deleted one's backups, as those of any other instance.
- **Upgrade tests and rehearsals stay in the project of their instance** when there is no upgrade branch.
- **A preview that was moved to staging or production, or whose branch is locked, is kept** when its pull request is
  closed, and the comment on the pull request says so.
- **The temporary instance of a restore test follows production's rights.**
- **The panel's own names always open the panel.** With `EXPOSURE=direct`, the name of the panel (`PANEL_DOMAIN`) and of the
  client portal (`PORTAL_DOMAIN`) are answered by the panel from the moment they are set, and their certificates stay when
  a domain is removed. A name that is a domain of an instance cannot be set as one of them: the message says which instance.
- **Instances on another server follow the same rules for automatic updates** as those on the panel's own: a push waits for
  the branch's deploy window, a branch that does nothing on new commits stays as it is, and the activity log says when an
  update was skipped. The branch shows what waits.
- **What Sudoo.sh support does ends with its access.** Support can no longer add or change a project's notification
  channels, connect a repository, move a Workspace to another token, make an upload link for an Odoo.sh move or change the
  public status page.

## [3.18.0] - 2026-12-25

### Added

- **The public demo shows ERPNext.** It has one more made-up project, Orchard Foods, with a production and a staging instance
  on ERPNext 16 and an app of its own, and ERPNext can be chosen for new instances.
- **Refresh a safe copy of an ERPNext production instance** in its place, with **Refresh from production** in
  its menu (`refresh-copy` in the API): it gets production's
  data and code of now through the same steps as a new copy, and keeps its name, address, settings and administrator
  password. What it held before is kept in a backup that Rollback puts back (`COPY_REFRESH_BACKUP`, on by default). When a
  refresh fails, the copy stays off, so that it cannot act for production, and can be refreshed again.

### Changed

- **ERPNext: preparing an instance needs 4 GB of free memory and 30 GB of free disk by default** (before: 3 GB and 15 GB,
  too little for a full build when measured). The server needs 8 GB of memory and 50 GB of free disk; the setup page warns
  when it has too little. A server where `FRAPPE_BUILD_MEMORY` or `FRAPPE_BUILD_DISK_GB` is set keeps its value. A refusal
  for too little memory or disk names the setting that lowers it.

### Fixed

- **ERPNext: a copy of production that was not finished is not started by the automatic repair any more.** When the panel
  was stopped in the middle of making a copy, it took the services that were not there yet for a change made by hand
  after its next start, and would have started them. Such a copy now stays off until it is refreshed or deleted.
- **ERPNext: an unfinished copy of production can be deleted as any other instance.** Its deletion asked for a backup, which
  such a copy refuses. It is now deleted without one; the last state it had before is kept as its deletion backup, and the
  dialog says whether there is one. It can no longer be moved to production, where it would lose its warning.
- **ERPNext: the job of a copy no longer names the production instance** it was made of: everybody who sees the copy can
  read its steps and notes.
- **The Settings of an ERPNext project no longer show automatic Odoo updates.** They had no effect there. The API answers
  `odoo_updates: null` for such a project, to its client too, and refuses the choice with 409.
- **A project without a repository shows its instances first.** Its page used to ask for a first push to a repository it
  does not have. Its first tab is now **Instances**, with the stage, state, version and address of each, **New instance** for
  that project and, for Odoo, a small **Connect a repository**. The Branches and Builds tabs, and the settings about
  GitHub and branches, are there only with a repository; the Backups tab lists the backups by instance, and production's address is
  shown. Projects with a repository look as before.
- **Projects that do not run Odoo speak of what they run:** the rights on the Access tab, the backups, the tour and the
  messages no longer mention Odoo, and rights for something their instances cannot do are left out. The API has the
  `capabilities` of a project's framework.
- **The health score's card has its margin back**, and its chart stays inside.
- **`REPOSITORIES_WITHOUT_PROJECT` applies to the apps of a new ERPNext instance too**, except those the panel offers.
- **Ask AI about an instance follows the right to read that instance's logs**, not only its branch's.

## [3.17.1] - 2026-12-24

### Changed

- **ERPNext is not marked as beta any more** in the panel and its documentation. It stays off until an administrator turns it
  on in **Settings > Instances > ERPNext**. It runs on Docker only; what it needs and what it does not do today is in the
  [Admin guide](docs/ADMIN_GUIDE.md#43-erpnext-instances). `GET /frameworks` and the `runtime` of an instance have no `beta`
  field any more.

### Fixed

- **ERPNext: a development copy of production cannot reach other services any more**, as a staging copy could not
  before. What reaches out was already switched off in its data, but its network was open. It stays closed when the copy
  gets another stage, except production. `FRAPPE_STAGING_OUTGOING` opens it, as for staging. When the panel starts after
  the update, it starts running copies again, one after the other, to close their networks; one that is asleep gets it
  when it wakes. A copy that could not be started again gets a failed job that says why, and is tried again at the panel's
  next start. Other instances are not touched.

## [3.17.0] - 2026-12-24

### Added

- **Winter: play with the snow.** An effect's snow can now get deeper while it snows, and people can brush it with the
  pointer, roll and throw snowballs, and build a snowman. It takes hold only where there is snow and nothing else under
  the pointer: links, buttons, fields, text, right clicks and scrolling work as before. Snow, balls and snowmen stay off
  words and controls, and with reduced motion or a pause the snow only lies there. Everyone can switch off just the
  playing in **My account**, **Visual effects**. An effect asks for it with two new optional fields, `settle.deep` and
  `play` ([PLUGINS](docs/PLUGINS.md#10-visual-effects)); effects without them look and behave as before. New settings:
  `VISUAL_EFFECTS_PLAY`, `VISUAL_EFFECTS_MAX_SNOW`, `VISUAL_EFFECTS_MAX_BALLS` and `VISUAL_EFFECTS_MAX_GRAINS`.
- **Visual effects give way on slow computers sooner.** An effect now looks at how many frames a second the page really
  gets, not only at its own drawing time. Below `VISUAL_EFFECTS_MIN_FPS` (30, new, live; 0: off) twice in a row it draws
  one step less, and takes the step back when it did not help. Scrolling, typing, dialogs, hidden tabs and loading pages
  do not count.

## [3.16.0] - 2026-12-24

### Added

- **ERPNext instances (beta), off by default.** The panel can create and manage ERPNext next to Odoo: from releases of
  ERPNext and Frappe 15 and 16 and your own apps, with projects, stages, backups and restores, newer releases that are put
  back when they fail, logs, a terminal, and a safe copy of production. It is an early version, so an administrator turns it
  on: **Settings > Instances > ERPNext (beta)**, without a restart. The server needs Docker 28 or later, 3 GB of free memory
  while an instance is built and about 15 GB of free disk; the panel says so before a creation. Turned off again, nothing new
  is made and the instances that exist go on. What works and what does not yet:
  [Admin guide](docs/ADMIN_GUIDE.md#43-erpnext-instances).
- **Plugins, a button on every card:** Install, Buy, Update or Turn on, without opening the plugin first. The work stays
  where it was pressed: the button turns into a ring that fills, then a tick; press the ring for the steps. After the
  page is loaded again, or in someone else's browser, the card still shows it.
- **Visual effects from the Marketplace tab** are on as soon as they are installed, and the card then offers **Turn
  off**. When you do not see the effect, the card says why.
- **A server for ERPNext only.** Settings > Instances now has a switch for Odoo beside the one for ERPNext (`ODOO_ENABLED`, on
  by default, without a restart). With Odoo off, New instance starts with ERPNext, no new Odoo project or demo is made, and
  the pages and settings that are only for Odoo step back while nothing of it exists. Odoo instances and projects that exist
  go on in full. Meanwhile nothing new can be sold: the store shows the Products on sale as paused before anybody pays,
  and an order already placed is carried out. One of the two always stays on: the last switch is locked and says why. On a
  new server the installer asks what it will run (Odoo, ERPNext or both), and the setup page shows the answer in its
  Server step, to check or change.

### Changed

- **Odoo instances: nothing to do.** The panel's code was rearranged so that it can run more than Odoo. Existing instances
  keep their names, files, settings and containers, and none is restarted by the update. New for you: a right click on an
  instance's name, at the top of its page, opens its **...** menu.
- **The images of the code checks and of the profiler** are built with Docker's current build tool, which the panel's
  image now has. Nothing to do: images that exist are used as they are, and new ones have the same content.
- **Several plugins can be installed at once:** they wait for each other, and the panel restarts once, after the last.
  A second request for the same plugin is refused while the first one runs.
- **Recommended** no longer repeats the plugins listed right below it when the store has only a few
  (`MARKETPLACE_RECOMMENDED_ABOVE`, 6 by default; 0 always shows it).

### Fixed

- **Visual effects after a dialog:** an effect that was turned on, or a page that was loaded, while a dialog inside the
  page was open (such as a page tour) showed nothing, also after the dialog was closed. Dialogs that are hidden instead
  of removed are noticed too.
- Plugins show their icon again instead of a letter, also in the **Installed** tab.
- An installed plugin no longer says **Unknown publisher** when the store did not answer during its installation.
- No scrollbar under **Recommended** while pointing at a card, and a single recommendation has a normal card's width.
- **Winter on the Overview:** pointing at a part of the summary card no longer hides the frost behind it. The same holds
  for the other cards that carry a visual effect. Without an effect nothing looks different.
- **Health score of a project with hidden parts:** people who may see only some of its production instances saw the score
  of the whole project in the chart of its history. They now get the worst score of the instances they see. With several
  production instances on one branch, or without a branch (plain Odoo), the project list showed them the best score
  instead of the worst; each instance's score is kept on its own now. Points kept so far stay in the chart.
- **What to fix first, for an instance without a branch (plain Odoo):** the buttons led to a page that does not exist.
  They open the instance's own page, and its name is shown.

## [3.15.1] - 2026-12-24

### Fixed

- **Links to a page that does not exist:** the instances beside a project's name, the instance of a pull request preview,
  and the link to the whole audit log on the Overview opened "This page does not exist".

## [3.15.0] - 2026-12-23

### Added

- **Right-click menu:** a right click on a project, a branch, an instance, a backup, an account, a repository or a plugin
  opens the same actions as its **...** menu or its buttons, with **Open in new tab**, **Copy link** and **Copy address**
  where they apply. The Menu key and **Shift+F10** open it too. The browser's own menu stays on text fields, selected
  text, code, logs, the terminal and links, and always with **Shift** held. `PANEL_CONTEXT_MENU` (Settings > General, on
  by default) turns it off.
- **Kubernetes (beta): Python libraries of the code.** `requirements.txt` files are installed there too, with the same
  settings as on Docker, also after a move. pip runs in a pod of its own that sees neither the database nor the
  instance's files. It reaches public addresses on port 443 only; `KUBERNETES_REQUIREMENTS_INTERNET`,
  `KUBERNETES_REQUIREMENTS_PORTS` and `KUBERNETES_REQUIREMENTS_ADDRESSES` (Settings > Instances) change that.

## [3.14.0] - 2026-12-23

### Added

- **Stop Odoo before the backup of an update:** a new setting, `UPDATE_STOP_BEFORE_BACKUP` (Settings > Backups, on by
  default). An update that upgrades modules by stopping Odoo took its backup while Odoo still served, so what was written
  until Odoo stopped was lost when the update failed and was put back. Now the new code is prepared while Odoo serves,
  then Odoo stops and the backup is taken: nothing is lost. **The site is therefore also away while the backup is
  taken**, longer for a large database. Turn the setting off to keep the shorter stop of before. Updates without an
  upgrade do not stop for it. A change of an instance's products, and **Use this branch for production** without the
  maintenance page, follow it too.
- **Keep what was written after an update that is undone:** when Odoo ran on the new version but did not answer in time,
  the backup from before the update is put back, and what was written after the update was lost. Odoo now stops first,
  and with `UPDATE_KEEP_UNDONE_STATE` (Settings > Backups, on by default) what the instance holds is saved in a manual
  backup with a comment. The job names it; its records do not come back by themselves. The instance is also away while
  that backup is taken. With too little free disk, or when the backup fails, the job warns and the update is undone as
  before. A production branch switch, a change of products and a rehearsed upgrade do the same. **Restore the latest**
  and restore tests never use such a backup: only someone who chooses it restores it. It is deleted after 30 days
  (`UPDATE_KEEP_UNDONE_DAYS`; 0: only by hand), and the job says until when it is kept.
- **An automatic update whose backup failed is tried again,** three times with growing pauses, starting after 15 minutes
  (`UPDATE_BACKUP_RETRY_TIMES`, `UPDATE_BACKUP_RETRY_MINUTES`; Settings > Backups). The last failure says why and that
  nothing more is tried.

### Fixed

- **Kubernetes (beta): an update that upgrades modules used the old code for the upgrade.** The new code reached the
  cluster only when Odoo started, after the upgrade, so new fields and views were missing in the database although the
  update said it worked. Modules of a product or a repository connected later were not installed. Now the code and
  `odoo.conf` are in the cluster before Odoo runs, and when they cannot be copied, nothing runs. Only instances on
  Kubernetes are affected, in every version since 3.4.0; Docker is not. **What to do:** on each Kubernetes instance whose
  updates changed modules, choose **Upgrade modules** with their names, or `all`. Install the missing modules of a
  product or repository from Apps.
- **Suggested passwords** are always graded "very strong". About one in 80 had only letters and was graded lower.
- **New instance:** the Odoo version follows the branch's name (`19.0-sales` starts with Odoo 19.0) until another one is
  picked. It was always the newest version, whatever the branch.
- **Restore and rollback** stop Odoo before they save the current state. What was written while it was being saved used
  to be missing from it. When it cannot be saved, the instance goes on as it was; a rollback still goes on when that
  backup fails.
- An update whose download failed, for example because the connection was down for a moment, is tried again at the next
  check for new code, then with growing pauses, and Odoo is not restarted. It used to wait for a newer commit or a person.
- The backup of an update taken after the new code was downloaded (a paused instance, or new submodules) names the commit
  its data belongs to, not the new one.
- **Importing a database, cancelling an Odoo upgrade, and Use this branch for production** with the maintenance page stop
  Odoo before their backup, so nothing written meanwhile is missing from it. When that backup fails, Odoo starts again.
- **Use this branch for production** downloads the branch before it stops anything. A download that fails changes nothing.

## [3.13.1] - 2026-12-23

### Added

- **Failed package downloads on other servers:** three settings (Settings, Servers) for how a server's agent tries a
  failed download of its package again: how many times, the first pause and the longest pause. They take effect with a
  version of the servers package that tries again by itself.
- **When Odoo does not answer after a move between Docker and Kubernetes (beta)**, Settings > Instances decides
  (`ENGINE_MOVE_NO_ANSWER`): the instance stays there with a warning (the default, as before), or it is put back where it
  was, from the backup taken before the move. What visitors wrote since then is not in that backup, so the panel first
  keeps it in a second one.

### Fixed

- **Moving an instance between Docker and Kubernetes (beta):**
  - Odoo is stopped before the backup of the move. It used to go on until after it, and what its scheduled actions wrote
    in between was lost.
  - A move to a cluster the panel cannot reach is refused before anything is stopped, and one that loses the cluster on
    the way is put back. The instance used to be removed from Docker and stay removed; its backup was kept.
  - When Odoo cannot be stopped or the backup fails, the instance goes on where it was, without the mark of a switched-off
    one.
  - The Python libraries of the code are installed again when the instance arrives on Docker.

## [3.13.0] - 2026-12-23

### Added

- **Installer:** `sudoo-install agent update` updates a joined server (its agent, gateway and mail catcher) and keeps its
  identity, instances and data. When the new version does not work, the one from before runs again. `update` on a joined
  server does the same and never starts a panel there.
- **Every connected repository when choosing one:** New project, New instance, and connecting a project or an instance to a
  repository list the repositories connected with a deploy key too, also without a GitHub App. Each says how it is
  connected and which project uses it. One that is not finished opens **Finish setup**, and **Connect another repository**
  connects one without leaving the form and chooses it.
- The list does not wait for a slow GitHub longer than `REPOSITORY_LIST_WAIT_SECONDS` (2).
- **Who sees repositories that are in no project:** a new setting, `REPOSITORIES_WITHOUT_PROJECT`. As before, everyone who
  may create instances sees them. With `project_managers` only people whose panel role may manage projects see and use
  them; for everyone else, by name too, the panel answers as if the repository did not exist.

### Changed

- **Password rules are ticked while typing:** wherever a new password is chosen (first run, an invitation, changing a
  password, and an account's password typed by an administrator) the panel lists the server's rules and ticks each one as
  it is met. A rule that is not met says so once the field is left, not on the first letter. The rules have not changed.
- **One status for each repository on Code access:** Connected, Not finished, or Needs attention with the reason, also when
  GitHub no longer lets the panel read the code. The last push and the check interval are smaller, below it.
- **New secrets are hidden:** a secret, key, token or password the panel has just made is shown as dots, with a button to
  show it and one to copy it. Copying works while it is hidden, and it is hidden again when the dialog is closed.
- **The GitHub App is first on Code access,** in one short line; its accounts and settings open below it. Without an app
  the line says that it is optional. Each status of a repository has its own icon, with a green tick for Connected.
- The list for choosing a repository no longer has the repositories of projects the person cannot see.

### Fixed

- **Installer, Kubernetes engine:** the setup waits for the cluster's certificate instead of stopping when it is not
  there yet.
- The page counted an emoji in a new password as two characters, and did not know the user name of an account that does
  not exist yet, so it could accept a password the server then refused.
- The new password fields have their label for screen readers.

## [3.12.1] - 2026-12-22

### Fixed

- **Deploy keys of repositories with capital letters in their name:** a key made in "Connect a repository" was kept under
  the name in lower case, so git did not use it for a project that writes the name with capitals: the dialog said that
  the code can be read, and the project could not read it. The key now works however an address or a submodule writes the
  name, and keys made by 3.12.0 repair themselves when the panel starts or reads the repository.
- **The repository's name stays as you wrote it:** Code access, the dialog and the pages it opens on GitHub showed
  "company/repository" in lower case as soon as the setup had begun.

## [3.12.0] - 2026-12-22

### Added

- **Visual effects:** a super admin can turn on seasonal decoration for the whole panel from **Plugins**, **Visual
  effects**, such as snow that settles on the cards and leaves frost in their corners. Effects come from the marketplace
  as signed packages that hold only a description, never code, and need no panel update or restart. Nothing shows until
  one is turned on. Everyone can pause it or turn it off for themselves in the account menu and in **My account**; with
  reduced motion it stays still. It never covers text, buttons, logs or dialogs, stops in a hidden tab, and slows down by
  itself on a slow computer. New settings: `VISUAL_EFFECTS` and `VISUAL_EFFECTS_*`.
- **Plugins that are coming soon:** the Marketplace page shows a plugin the marketplace has announced with a "Coming
  soon" badge and a sentence saying it is not available yet, without a price or an install button. Panels before this
  version are not shown those plugins.
- **Plugins can use the panel's own operations:** a marketplace plugin can list, read and change instances, jobs and
  backups for the person or API token a request came from, never with more rights than theirs or than the permissions
  the plugin was installed with. Each call is in the audit log with the plugin's name. A plugin cannot confirm a change to
  production, read passwords or open a shell.
- **Settings for plugins:** the panel keeps the settings a plugin declares, stores its secrets encrypted and write-only,
  turns it on for chosen projects (it is off everywhere at first), and asks an administrator to approve each address the
  plugin may reach. Each installed plugin has its settings page on the Plugins page, in English and Arabic.
- **Ask AI:** where a build, a check or an instance failed, people can ask an installed AI plugin what went wrong. The
  answer names the cause, a suggested fix, and the files and log lines it is about; the panel changes nothing by itself.
  Off by default: an administrator turns it on, after being told that log and code excerpts are sent to the plugin's
  provider, and approves the provider's address. There are limits for each question and person, and a monthly budget at
  which it stops.
- **MCP:** with an MCP plugin installed and MCP turned on in the settings, a person's own assistant program can use the
  panel at `/mcp`, with an API token that was allowed for it and only with that person's rights. Off by default, with a
  rate limit, and every request is in the audit log. Changes to production that need a confirmation are refused there.
- **Connect a repository, step by step:** one dialog on Code access, and wherever the panel says that it cannot read a
  repository. Paste the address and choose one way. **Connect with GitHub** opens GitHub, and you come back to
  "Everything is ready": code and instant pushes, with nothing to copy. **Use a deploy key** is two short steps, each with
  copy buttons and the page of GitHub to open, and the panel notices by itself when a step is done
  (`REPOSITORY_SETUP_CHECK_SECONDS`, `REPOSITORY_SETUP_CHECK_MINUTES`). A closed page is resumed with **Finish setup**, and
  the steps can be sent to a colleague (without the secret).
- **Change how it's connected**, in the menu of each repository on Code access: the present way keeps working until
  the new one does. Repositories connected earlier go on as they are.
- **Connect with GitHub for whoever manages a repository:** a GitHub App created by **Connect a repository** can be added
  to any repository by its admin on GitHub, without owning the organisation (unless the organisation does not allow it). It
  belongs to the account of the person who creates it. The panel uses only what was connected here: others who add the app
  to their own repositories are ignored, with their events.
- When the browser blocks the new tab for GitHub, the dialog shows a link to the page.

**If a GitHub App is connected already, there is nothing to do:** it keeps working, with its repositories. An app from
before is private, so it can be added only to the account that owns it. To use it for repositories of other accounts too,
change it on GitHub: **Advanced**, **Make public**; and, so that people who manage only a repository can add it, set
**Members** and **Administration** to **No access** under **Permissions and events**. Without Members, sign-in by
organisation membership and access by GitHub team stop working; without Administration, creating repositories and the
repository guard do. Code access shows these steps under **GitHub App**.

### Changed

- Code access lists every repository once, with how it is connected and whether its pushes arrive, instead of separate
  lists of deploy keys and instant updates.
- **Much less processor time while nothing happens:** the panel reads the containers it knows by name instead of
  listing every container on the server every 5 seconds. Stops, crashes and starts are noticed as fast as before, new
  containers at once. `CONTAINER_LIST_SECONDS` (60; 0: as before) sets how often everything is still listed.

### Fixed

- Error details of a failed job are prepared quickly also when a log line is very long.

## [3.11.7] - 2026-12-22

### Added

- `FORGOTTEN_PAUSE_MINUTES` (60; 0: never), in Settings › Instances: an instance whose Odoo was stopped without an error
  while only its database keeps running is marked as paused after this time, and its database is stopped. Never
  production, a crashed Odoo, an instance a job works on, or one that was stopped a moment ago.

### Fixed

- **A paused or switched-off instance keeps its state after work on it:** an Odoo update started a paused instance to
  check it and stopped it again, but left it shown as "Stopped", so its database could keep running for days. Every
  such work (Odoo and code updates, backups, products, a new address, copies for staging and upgrade tests) now puts
  the instance back exactly as it was, also when the work fails or the panel is restarted in the middle.
- **Limits on log search patterns and on hiding secrets:** a search pattern has a limit on its repetitions, and hiding
  secrets in the lines of a failed step has a time limit; past it the whole text is hidden.
- **The last push of a large burst is not missed:** when a repository sends more push messages than
  `PUSH_MESSAGES_PER_MINUTE` accepts, a signed push over the limit makes the panel look at that repository once,
  `PUSH_LOOK_AGAIN_SECONDS` (60) later. `PUSH_LOOK_AGAIN_CEILING` (10 times the limit) bounds what is examined in a
  flood.

## [3.11.6] - 2026-12-22

### Added

- **Who may open psql:** two new settings in Settings › Sign-in and security › Web shell. `SHELL_PSQL_ROLES` can let
  maintainers, or maintainers and developers, open `psql` in staging and development instances, and
  `SHELL_PSQL_PRODUCTION_ROLES` does the same for production. Both are administrators only by default, as before, and
  never let in more people than the shell settings do. The second factor is still asked for.
- **Which e-mails super admins get:** a switch for each kind of notice (`SUPER_ADMIN_MAIL_*`) in Settings › Alerts:
  new versions, plugins, account requests, shared inboxes, access rules, maintenance, project notices and demo
  requests. All are on by default, as before.
- **Pushes that arrive together become one update:** a push waits 20 seconds for more (`PUSH_SETTLE_SECONDS`, at most
  `PUSH_SETTLE_MAX_SECONDS`, for the stages of `PUSH_SETTLE_STAGES`), and one update then takes the newest code. Its
  build says "3 pushes in one run" and lists the commits (`PUSH_COMMITS_SHOWN`); the branch's history shows an update
  that waits. The wait survives a restart, and **Get latest code** never waits and takes the waiting pushes with it.
- **A newer push replaces a running update that has changed nothing yet** (`PUSH_SUPERSEDE_RUNNING`, development by
  default). Later than that the update finishes, and exactly one more follows.
- **Instant updates for each repository:** on the Code access page, a repository gets its own webhook address and
  its own secret (shown once, kept encrypted, with a new one or removal at any time), with the steps to enter them on
  GitHub, which can be copied and sent to whoever has admin rights on that one repository. It works at once, without a restart, also for repositories read with deploy keys. The page says whether
  messages arrive, when the last push came, and why the last message was refused. The shared `/hooks/github` keeps
  working.
- **Fewer checks for repositories whose pushes arrive:** `POLL_WITH_PUSHES_MINUTES` checks a repository less often
  while its push messages (Instant updates, the GitHub App or the shared webhook) are proven to arrive, and as often as
  before once a check finds a change no message announced. Off by default (0). `PUSH_MESSAGE_MAX_KB` and
  `PUSH_MESSAGES_PER_MINUTE` limit the messages.
- **Deleted branches are visible, with a way to keep a backup:** a branch deleted from the repository is marked
  "Deleted" in the project's branch list (with its icon, its name muted, last in its stage) and shows "Deleted from
  the repository" on its instance's page, with Back up and download, Switch off and Delete instance (production is
  never offered Delete). An instance the project archived says "Backed up and switched off" and links the backup it
  made, or its Backups tab when it is not certain which backup that was.

### Changed

- **Code checks of older builds are replaced by a newer build's** (`CHECKS_REPLACE_OLDER`): those that wait are dropped
  and one that runs is stopped, shown as "Replaced by a newer push". Five quick pushes no longer make five check runs
  one after another.
- **A burst of pushes costs the panel next to nothing:** at most one waiting update, one waiting check run and one
  background thread per instance, however many pushes arrive.
- A push that a running limit holds back now waits in the deploy queue and starts when an instance may run again.
- **Error messages in plain words:** failure reasons, their explanations and what to do (Why it failed, the checks
  before a build or a creation, failure e-mails, the GitHub link check, the server network notice) no longer name the
  tools behind them (Docker, GitHub, git, deploy keys, containers…): they speak of the server, the code repository and
  code access, and their links say **Open code access**. A failure no rule recognises says which step stopped instead
  of quoting the raw error line. Commands such as the installer's network command are no longer shown in these
  messages; they point to the administrator's guide instead. Raw log lines someone opens on purpose (error details,
  last lines of a step, job logs) are unchanged. New setting `ERRORS_TECHNICAL_DETAILS` (off): when on,
  administrators also see the original technical reason in a folded **Technical details** line.
- **Job and step titles in plain words:** "Downloading the code", "Checking for new code", "Saving the change to the
  repository" and the other titles that named GitHub no longer do, in English and Arabic; jobs kept from before show
  their old titles in the same plain words. The refusals of the branch, compare, repository guard, build fix and
  restore requests speak of the code repository and the panel's app too.
- **The GitHub access page is now called Code access** (الوصول إلى الشيفرة); its address stays /github and a search
  for "GitHub" still finds it. Connecting GitHub on that page still says GitHub.
- **The code access check before creating** (`GET /api/v1/repositories/access-check`) needs the right to create
  instances, and for a project's repository the right to create in that branch: a person without it gets the same
  "no such branch" answer whether the repository or branch exists or not.
- **The panel uses far less processor while nothing happens:** the check for new commits reads each repository once per
  round for all the instances that follow it and for its project's branches, instead of two or more connections per
  instance, and downloads a commit only once. The helper that connects with a deploy key starts about ten times
  faster; the key is still encrypted on disk, readable only during the connection, and deleted after it. The mail
  catcher's health check no longer loads the whole panel (servers get this with the release's `compose.yaml`), and the
  regular comparison of the instances with the panel's configuration lists the containers once instead of four times.
  New commits are noticed as quickly as before. `perf/idle_cost.py` measures it.

### Fixed

- **A deleted branch without an instance leaves the branch list:** a branch deleted from the repository is listed
  only while an instance still follows it. A look at the repository that cannot read it, or that lists no branch at
  all where branches were seen before, never archives or deletes anything.
- **Code access problems show in the create form, before Create:** the New instance page and a branch's Create
  instance dialog now check, as soon as a repository and branch are chosen, that the panel can read the repository,
  that the branch exists and that every submodule's repository (private ones included) can be read with the access the
  panel has. A problem is shown in the form with a link to the Code access page and **Check again**, and Create stays
  disabled until it is solved. Before, the New instance page showed the access report only when it happened to arrive
  before Create was pressed (it never held Create back, and the branch dialog did not check at all), so a creation
  could start and then fail on a private submodule. The creation itself also runs the same check first (while
  `BUILD_PREFLIGHT` is on), so creations through the API or the command line fail at once with the same plain message,
  before anything is prepared. New settings: `CREATE_ACCESS_CHECK` (on) and `CREATE_ACCESS_CHECK_CACHE_SECONDS` (60).
- **A sleeping instance's database no longer keeps running:** when a backup, a copy for staging or a new address
  started the database of a paused or switched-off instance and was cut off, failed or did not stop it again, it ran
  until the instance was next opened and paused. The panel now stops it within a few minutes, never while anything
  works on the instance.
- A check for new commits that fails for one instance no longer keeps the others from being checked, and a repository
  that answers without any branch no longer marks its instances' branches as deleted.

## [3.11.5] - 2026-12-21

### Added

- **Docker network checks:** setup and Settings › Servers warn about built-in Docker address pools and disabled
  live restore when Docker reports them. Docker reporting no pools counts as its built-in ones; a Docker that does not
  report the field at all is shown as unconfirmed. Instance jobs now explain address-pool exhaustion and point to
  the installer command.

### Fixed

- **The sun rises again on the "Starting up" page:** it now comes up from behind the horizon and fades in, its rays
  appear once it is up, and it then glows gently while the page waits. Before, a paused instance that started waking
  showed the sun already in place, without any movement, because the page's own reload kept it still; now it stays
  still only when a reload shows the same picture again.
- **"Open Odoo" signs in after waking an instance:** on a paused or stopped instance it now ends signed in as the
  default user instead of on Odoo's login page. The new tab opens at once and wakes the instance; once the panel sees
  it running, the same tab is sent on to the sign-in link (with the same confirmation as usual for production). The
  button says "Waking up…" meanwhile. If the browser holds the tab back, the address opens as before and the sign-in
  link is offered once the instance runs.

## [3.11.4] - 2026-12-20

### Fixed

- **No grey bar at the top of a page while it loads:** the banners a premium feature adds (support access, for one)
  no longer show a placeholder bar while their file loads; usually there is no banner, and the bar showed and went.
- **Plan page:** a panel on an extended trial of a higher plan (a privilege from Sudoo.sh) is shown under that plan's
  name, the one whose limits apply (Partner plan, say), instead of its own plan underneath; the trial line names the
  plan with its capital (Partner, not partner).

## [3.11.3] - 2026-12-20

### Changed

- **The "+" to create something:** a round "+" at the bottom of the page's end side (the left in Arabic) opens into
  New project and New instance on the Overview and on a project's pages. It opens under the mouse after a short pause
  and closes a moment after the mouse leaves it (a press, a tap or the keyboard open and close it too), its choices
  open upwards and the space between them is part of the menu, so the page under it never reacts. The page keeps room
  for it at its end, Back to top and the toasts stand above it, and the Overview's header keeps only its tour button.

### Fixed

- **Job progress and toasts:** the running step's title on a job's progress card is always shown whole (its moving
  shine had left the start or the end of the words without colour), and a toast over an open drawer or dialog can be
  closed and its button (Open the log) used again, without closing the drawer.
- **Tabs with a sliding highlight** (Accounts and others): the highlight follows the chosen tab when the tabs change
  size after the page shows (a reload without the cache, counts filled in later); it was left behind, half over the
  next tab.

## [3.11.2] - 2026-12-18

### Fixed

- **More after a row of tabs:** an instance's tabs (and a project's) no longer show More underlined as if it were the
  open tab while that tab is in the row, and the row no longer moves after the page opens. More's room is taken
  before the open tab is scrolled into sight and before the tabs out of sight are listed, all before the row is
  first drawn; a tab More lists is not drawn cut at the row's edge. Resizing the window keeps the open tab in sight
  and fades More in when it appears.

### Tests

- The temporary panel folder of a test run (`/tmp/sudoo-test-*`) is also removed when the run's processes leave without their exit handlers: mutation testing's forked workers end with `os._exit` or are stopped, and each left a folder behind. A small watcher removes the folder once the process that made it and every process forked from it have ended, and never touches another run's folder. `SUDOO_KEEP_TEST_ROOT=1` still keeps it.

## [3.11.1] - 2026-12-18

### Fixed

- **Release files:** the release check of `compose.yaml` accepts the mail catcher's container name written as a
  setting (`${MAIL_CONTAINER:-sudoo-mail}`), so the 3.11.0 release files are made again in 3.11.1.

## [3.11.0] - 2026-12-18

### Added

- **Python requirements installed on builds:** creating an instance, Get latest code, automatic updates, branch switches and new submodules install the Python libraries of the code's `requirements.txt` files (the repository's root, each module folder and submodules) for that instance, before Odoo starts and before modules are installed or upgraded, as Odoo.sh does. They go into the instance's own volume with `pip install --user`; a build whose files and Odoo image did not change downloads nothing. A failure fails the build with pip's lines under **Why it failed** and the running instance keeps what it had. `INSTALL_PYTHON_REQUIREMENTS` (on; each project and branch can change it in **Build options**), `INSTALL_PYTHON_REQUIREMENTS_TIMEOUT_SECONDS` (600), `INSTALL_PYTHON_REQUIREMENTS_MAX_MB` (500), `REQUIREMENTS_PINNED_ONLY`, `REQUIREMENTS_REQUIRE_HASHES`, `REQUIREMENTS_ALLOW`, `REQUIREMENTS_DENY` and `REQUIREMENTS_PROTECT_SYSTEM` (on: pip never replaces a library the Odoo image has). Not on the Kubernetes engine yet (the build says so). The build fix "Add the Python library to requirements.txt" is only offered where builds install requirements. API: the build option `python_requirements`.
- **pip in the Terminal without flags:** `pip install <library>` and `pip install -r requirements.txt` work as they are in an instance's Terminal and install for that instance only, kept across restarts and updates. `SHELL_PIP_PROTECT_SYSTEM` (on) keeps the Odoo image's libraries as they are. New libraries can be imported without a restart; after a pip command the Terminal offers **Restart now** for a library Odoo had loaded already.
- **Seamless updates (code only):** on the Docker engine, an update that needs no module upgrade no longer shows a restart page. The panel starts the new code beside the running Odoo (its own Compose project, no cron threads), checks it (login page of every database, version, WebSocket with workers, its log, every stored field has its column, assets built), switches visitors to it through the gateway (confirmed by the gateway service, old WebSockets closed with 1012 so browsers reconnect, running requests drained), then restarts the instance's own Odoo on the new code and switches back. A new code that fails its checks fails the build before any visitor reaches it; the new code's Python requirements (`requirements.txt`) are installed before the candidate starts, used by the candidate alone until the instance's own Odoo restarts on the new code, and a pip failure fails the build before the switch; an update that needs an upgrade (manifest, data, security, migrations, model fields, judged by `SEAMLESS_UPGRADE_DETECTION`) falls back to the usual restart and the build says why. The previous code is kept `SEAMLESS_KEEP_PREVIOUS_HOURS` (24) for **Roll back the code**, itself seamless. A relay cut off by a panel stop is finished or undone when the panel starts. Settings `SEAMLESS_UPDATES_PRODUCTION`/`_STAGING` (`seamless`), `SEAMLESS_UPDATES_DEVELOPMENT` (`restart`), `SEAMLESS_HEALTH_TIMEOUT_SECONDS`, `SEAMLESS_DRAIN_SECONDS`, `SEAMLESS_SCHEMA_CHECK`, `SEAMLESS_BACKUP_CODE_ONLY`, `PROJECT_UPDATE_MODE`; each project and branch can choose (build option `update_mode`). Builds and jobs carry `switch` (mode, phases, downtime, fallback reason); the job page and the branch's history show the steps. API: `GET /instances/<name>/deploy`, action `rollback-code`, live event `deploy`. See [Seamless updates](docs/manual/16-seamless-updates.md).
- **Upgrades with minimal downtime (rehearse, then hold):** on the Docker engine, an update that needs a module upgrade is first rehearsed: each database is copied while Odoo keeps serving (pg_dump, files hard-linked), neutralised like a staging copy, and upgraded with the new code in a one-off container of the candidate; the time is measured and the copy removed. A failing rehearsal fails the build with **Why it failed** and changes nothing. A rehearsal longer than `SEAMLESS_LONG_UPGRADE_MINUTES` (5) waits in production for **Apply now** or **Apply at** (inside the branch's deploy window), shown as **Ready to apply (~N min)**; staging and development go on. Applying it, the gateway holds new visits up to `SEAMLESS_HOLD_SECONDS` (20) and then shows an **Updating, back in about N minutes** page (English or Arabic, 503 with `Retry-After`, opens Odoo by itself) instead of errors; running requests drain, Odoo stops, a fast snapshot is taken (`SEAMLESS_FAST_SNAPSHOT`: template copy and hard-linked files, else the usual backup), the live databases are upgraded, Odoo starts and is checked, and the hold ends. A failure puts the snapshot, the previous code and the old Odoo back. Decisions and who applied them are in the audit log. Settings `SEAMLESS_UPGRADE_MODE_PRODUCTION`/`_STAGING` (`rehearse_then_hold`), `_DEVELOPMENT` (`restart`), `SEAMLESS_LONG_UPGRADE_ACTION_PRODUCTION` (`ask`), `_STAGING`/`_DEVELOPMENT` (`proceed`), `PROJECT_UPGRADE_MODE`, `PROJECT_LONG_UPGRADE_ACTION`; build options `upgrade_mode` and `long_upgrade_action`. The Kubernetes engine keeps restarting. API: `GET /instances/<name>/deploy` (`pending_upgrade`, `upgrade_mode`), `POST /instances/<name>/deploy/apply`. See [Seamless updates](docs/manual/16-seamless-updates.md#part-4-updates-that-upgrade-modules).
- **Deploy queue for seamless updates:** a seamless update (a code-only relay, or an upgrade's rehearsal) starts its second copy of Odoo only when the server has room for it: the copy's expected memory (the instance's Odoo as measured, else what its limits reserve) must fit in the free memory beyond `SEAMLESS_MEMORY_HEADROOM_PERCENT` (20) of the server's memory and the copies already starting, with at most `SEAMLESS_MAX_PARALLEL` (1) at a time. Otherwise the update waits in the deploy queue: production first, then staging, then development, then by arrival; several pushes while it waits become one update of the newest commit, and the branch's history shows the commits in between as **Included in the later update**. The instance shows **Waiting for room on the server** with its place and the memory needed and free, with **Update now with a restart** (production confirms; audit-logged) and **Cancel**; the Maintenance page lists the queue for administrators. When the server stays full: `SEAMLESS_WHEN_FULL_PRODUCTION` (`wait`: production never restarts by itself), `SEAMLESS_WHEN_FULL_STAGING` (`wait_then_restart`, after `SEAMLESS_QUEUE_MAX_WAIT_MINUTES`, 60), `SEAMLESS_WHEN_FULL_DEVELOPMENT` (`restart`); each project and branch can choose (build option `when_full`, default for new projects `PROJECT_WHEN_FULL`). Waiting deploys wait for their deploy window again (`DEPLOY_WINDOWS_APPLY_TO`: `all` or `production`). The second copy's memory now counts in the server's capacity figures. The Kubernetes engine keeps restarting. API: `GET /deploy-queue`, `POST /instances/<name>/deploy/restart-now`, `DELETE /instances/<name>/deploy/queue`, `queue` in `GET /instances/<name>/deploy`. See [Seamless updates](docs/manual/16-seamless-updates.md#part-6-when-the-server-is-full).
- **Sub-addressed e-mail addresses:** `SUB_ADDRESS_POLICY` decides what happens when an account gets an address such as `name+tag@example.com`, which reaches the inbox of `name@example.com`: `allow` (the default, as before), `flag` (accepted; the account is marked on the Accounts page, audit-logged and the super admins are e-mailed) or `refuse` (refused with a clear message, as is an address that shares an inbox with an existing account; audit-logged). It covers invitations, the Clients tab, access requests, e-mail changes and GitHub sign-ups. `SUB_ADDRESS_DOMAINS` limits it to some domains, `SUB_ADDRESS_SEPARATORS` adds other tag characters such as `-`. Existing accounts are not changed; the Accounts page has a **Sub-addresses** tab to review them. API: accounts carry `sub_address_of` and `sub_address`; refusals are 422 with `code` `sub_address_tag` or `sub_address_shared`.
- **Verified recovery:** production's latest backup (and its latest off-site copy, when the off-site package can fetch it) can be restored into a temporary instance on a schedule, checked (the database opens, the administrator can sign in, the number of installed modules matches the backup) and deleted again. **Last verified restore** and the latest results are on a production instance's Backups tab, with **Test a restore now**. Off by default: `RESTORE_TEST_EVERY_DAYS=0`, and each project can change it (project Settings > Lifetimes). Also `RESTORE_TEST_OFFSITE`, `RESTORE_TEST_RESULTS_KEPT`. Backups now record their installed modules in `manifest.json`. API: `GET`/`POST /instances/<name>/restore-tests`.
- **Restore preview and capacity check:** before a restore, the dialog shows what the backup holds and what it replaces (when it was taken, the Odoo version then and now, database and file sizes, installed modules then and now, modules that come back or go). The panel checks free disk (the state saved first plus the backup's data and `RESTORE_SPACE_MARGIN_PERCENT`, default 10) and free memory (`RESTORE_MIN_FREE_MEMORY_MB`, default 256) and refuses the restore with the reason when there is not enough (`RESTORE_PREFLIGHT`, default on). API: `GET /instances/<name>/restore-preview?file=`.
- **Cutover checklist:** a production instance's Upgrade tab has a checklist for an upgrade or a move (downtime estimate, freezing writes, final backup, checks afterwards, the way back), ticked and saved in the activity log. `CUTOVER_CHECKLIST` `offer` (the default) holds nothing back, `require` makes the production upgrade, the engine move and a project move wait for a complete checklist saved within `CUTOVER_CHECKLIST_VALID_HOURS`; the steps are `CUTOVER_CHECKLIST_STEPS`. API: `GET`/`PUT /instances/<name>/cutover`.
- **One result per deploy:** a build keeps what happened to the modules it upgraded next to its code (upgraded, failed, skipped; view errors and schema warnings from Odoo's log), shown on the branch's history, so a green build never hides a failed module upgrade. `BUILD_FAILED_MODULES_STATUS` makes such a build a `warning` (the default, as before) or `failed`. Builds carry `modules`.
- **Owner and lifetime:** staging and development instances show their exact end date with the time zone and their owner (who made it, until changed), with the warning days and extension limits. The owner gets the expiry warnings. `INSTANCE_OWNER_CHANGE` (default: the owner and the project's administrators) says who may change the owner. API: `GET /instances/<name>/ownership`, `PUT /instances/<name>/owner`; instances carry `owner`.
- **Handoff:** a project's Settings tab downloads a handoff pack (`PROJECT_HANDOFF_EXPORT`, default on): repository and branches with their stages, options, people and roles, the latest backups with SHA-256 checksums, off-site locations and recovery steps, signed with the panel's installation key, never passwords or keys. The project can be handed to another account that already manages it, after typing its name (`PROJECT_TRANSFER`, default on). API: `GET /projects/<id>/handoff`, `GET`/`PUT /projects/<id>/owner`.
- **Staging refresh preview:** the Staging refresh card says what a refresh replaces, what stays and what is neutralised, that staging is not backed up first, and that promote moves code while refresh moves data. API: `GET /projects/<id>/staging-refresh/preview`.
- **Test inbound e-mail:** with `MAIL_INBOUND_TEST` on (off by default) a staging or development instance's Mail tab delivers a test e-mail into that instance only, through Odoo's incoming mail, to test aliases and ticket routing; its test address is `<instance>@MAIL_INBOUND_DOMAIN`. Never production. API: `GET`/`POST /instances/<name>/inbound-mail`.
- **Production mail status:** a production instance's overview shows sent, failed and waiting e-mails of the last `MAIL_STATUS_DAYS` days, those sent today against `MAIL_DAILY_LIMIT`, and the last error with addresses removed (`MAIL_STATUS_PRODUCTION`, default on). API: `GET /instances/<name>/mail-status`.
- **Repository check before a build:** an automatic build first checks that the repository can be read, the branch exists and every submodule's address is allowed, and fails at once with the reason, without taking a running slot (`BUILD_PREFLIGHT`, default on; `BUILD_PREFLIGHT_PINNED`, off, also checks the pinned submodule commits; `BUILD_PREFLIGHT_TIMEOUT_SECONDS`).
- **Who is responsible:** every instance's overview names its owner, the project's administrators and the support contact (`SUPPORT_CONTACT`). With `SUPPORT_BUNDLE_EMAIL` set, **Send to support** builds a bundle (versions, recent changes, recent log lines with addresses removed), shows it, and sends it after the person confirms. API: `GET /instances/<name>/responsibility`, `POST /instances/<name>/support-bundle/preview`, `POST /instances/<name>/support-bundle`.
- **Before your plan ends:** from `PLAN_END_NOTICE_DAYS` (14) before a trial or plan ends, Settings > Plan shows what stops on the Free plan and offers a full export of every project's handoff pack (`FULL_EXPORT`, default on). API: `GET /plan/readiness`, `GET /export`.
- **Cost view:** with `SERVER_MONTHLY_COST` set (0 by default: hidden), Settings > Plan shows the server's cost shared between the projects by their instances, in `COST_CURRENCY`, and against `COST_PER_ENVIRONMENT` elsewhere. API: `GET /server/costs`.
- **Fix suggested for a failed build** (Task 142): when a build fails for a known reason with one certain repair, its
  **Why it failed** shows the change that fixes it, as a diff with **Copy the patch**: a module missing from a
  manifest's `depends`, a manifest version of another Odoo series, a data file the manifest lists that does not exist,
  a bare `&` in an XML file, or a Python library missing from `requirements.txt`. The files are read from the build's
  commit; only people who may read the branch's logs see it. With `BUILD_FIX_PULL_REQUESTS` (off by default) and the
  GitHub App's Contents and Pull requests write access, **Open a pull request with this fix** proposes it from the
  panel's own branch `sudoo/fix-<build>` (never a push to the branch itself), audit-logged. Settings
  `BUILD_FIX_SUGGESTIONS` (on) and `BUILD_FIX_PULL_REQUESTS` (off); `GET /projects/<id>/builds/<build>/fix`,
  `POST .../fix/pull-request`.

- **Project health score** (Task 143): one score from 0 to 100 and a colour per project and per production branch,
  from the last backup, the last restore test (a staging rebuild from production), the latest build and its tests,
  the error rate and response time, disk and database growth, certificate expiry, Odoo version support, pending
  updates and failed scheduled actions. What cannot be measured is left out and the coverage is shown. The project's
  card (Projects and Overview) shows the score; its **Status** tab adds the three things to fix first with a button to
  each, every production branch's signals and the score's history. Weights, thresholds, colours and history are
  settings (`HEALTH_*`, Settings > Instances > Project health score). `GET /projects/<id>/health`; `GET /projects`
  adds `health`.

- **Upgrade rehearsal** (Task 144): **Rehearse the upgrade** on an instance's Upgrade tab runs, in one click, the
  pre-check, a copy of the instance into a temporary instance upgraded to the next Odoo version with the existing
  upgrade flow, the tests of its modules, and a report: the verdict, the modules that fail, are missing or are not
  ported, Odoo's errors, the timings and the database's size change. Nothing in production changes. The temporary
  instance is deleted after `UPGRADE_REHEARSAL_KEEP_DAYS` (3); the report downloads as one HTML page to send to the
  client (print to PDF from the browser). The panel takes no screenshots (no browser on the server). Settings
  `UPGRADE_REHEARSAL_KEEP_DAYS`, `UPGRADE_REHEARSAL_RUN_TESTS` (on), `UPGRADE_REHEARSALS_KEPT` (10);
  `POST/GET /instances/<name>/upgrade/rehearsals`, `GET .../rehearsals/<id>`, `GET .../rehearsals/<id>/report`.

- **Data-safe staging** (Task 145): when production's data is copied into a staging or development instance, its
  personal data can be masked inside the copy before anyone can open it: names, e-mails, phones, addresses, bank
  accounts, VAT numbers and notes, with the same fake value for the same person in every table (a fixed function of
  the value and a random salt per copy, never stored). Standard rules for Odoo's contacts, bank accounts, employees,
  leads and e-mails; each project adds its own or keeps a standard field (**Settings** > **Personal data in
  copies**). A failed mask fails the job before Odoo starts. The instance's Overview reports what was masked.
  Settings `STAGING_MASK_PERSONAL_DATA` (off) with a per-project override, and `STAGING_MASK_RULES_MAX` (100);
  `GET/PUT /projects/<id>/masking`, `GET /instances/<name>/masking`.
- Web app: nineteen small interface effects on top of the motion system, each where it answers something real: plugin cards that tilt towards the pointer, figures whose digits roll to their new value, **Restart** and **Get latest code** that say "Restarting…" then "Restarted" with a check, a "+" on the Overview that opens into New project and New instance, avatars that spread apart with their names, a stack of a branch's newest backups, cleared searches that dissolve, content revealed out of its skeleton, sign-in and first-run titles that come in word by word, a light sweeping across a running job's words, menus that grow out of their button, toasts that pile up, a burst when starring a project, "Learn more" links whose arrow slides on, and checkboxes whose check draws in (docs/DESIGN.md, Extra effects). The setting `PANEL_EFFECTS` (on by default) turns them all off. People whose device asks for reduced motion never get them.
- Projects: the merge review. Drop a branch onto another (or **Merge into…** in its menu) to see what merging it brings: commits ahead and behind, changed files and modules, whether it merges cleanly, the target's latest build, and for production the pre-promotion checklist; then GitHub's pre-filled pull request page and the git commands. The panel may also open the pull request (`BRANCH_MERGE_PR_BY_PANEL`, Pull requests: write) or merge the reviewed commit (`BRANCH_MERGE_BY_PANEL`, Contents: write), both off by default, never into production unless `BRANCH_MERGE_PRODUCTION_ALLOWED`. Audit-logged.
- Projects: **Fork…** creates a development branch on GitHub from a branch with a suggested name (`BRANCH_FORK_SUFFIX`), through the New branch flow.
- Projects: **Use this branch for production** next to moving a branch into production: production keeps its database, files and address and takes the branch's code (backup first, maintenance page by default with `BRANCH_PRODUCTION_SWITCH_MAINTENANCE`, upgrade, rollback on failure, typed project name and "Confirm it's you"), with a reminder to set the GitHub default branch (`BRANCH_PRODUCTION_SWITCH`).
- Projects: change the production address from the project's settings where the exposure lets the panel choose names (`EXPOSURE=cloudflare-tunnel`): name, DNS, routing and certificate checked before saving, the old address redirecting for `OLD_ADDRESS_REDIRECT_DAYS` (30), `web.base.url` updated (`PROJECT_ADDRESS_RENAME`, `ADDRESS_CHECK_TIMEOUT_SECONDS`).
- Deploy windows: a project, a stage or a branch can say when pushes are applied (windows such as every day
  22:00-23:59, freezes between two dates with a reason, in the server's or the project's time zone; a lock keeps the
  levels below on it). A push outside a window waits with its commits listed and the newest code is applied when the
  window opens (backup first, put back on failure). "Apply at" schedules an update and tells the result; "Apply now"
  while closed needs the new right `deploys.force` (administrators and project Admins; `DEPLOY_FORCE_ROLES`), a reason
  and, in production, "Confirm it's you". Builds are marked "Applied in window", "Scheduled" or "Forced". Settings
  `DEPLOY_WINDOWS_ENABLED`, `DEPLOY_WINDOW_TIMEZONE`, `DEPLOY_FORCE_REQUIRES_REASON`, `DEPLOY_FORCE_ROLES`,
  `DEPLOY_WINDOW_CHECK_SECONDS`.
- Code checks on every branch (Task 139): after each build, formatting (black with the series' target version, isort), lint (ruff, pylint-odoo), Odoo module checks (manifest, version, license, data files, dependencies, XML, translations), front-end (prettier, eslint on `static/`), Odoo tests on a throwaway database with demo data (a failing test or an ERROR/CRITICAL line is a warning) and security basics (secret scanner, debug leftovers), plus the repository's own `.pre-commit-config.yaml` (off by default) and custom checks of the server and of each project. Each runs in a fresh container with no network, no Docker socket, a read-only root, no capabilities, an unprivileged user and CPU, memory, process, scratch and time limits; the tests use their own internal network and an in-memory database, removed afterwards. Results (pass, warning, timed out, not run, unavailable; time, summary, output cut and scrubbed) show on the build, as a badge in the branch list and through `GET /projects/<id>/builds/<build>/checks`. They only report: no promotion gate and no GitHub status yet. Server settings `CHECKS_*` (19, on by default) with `CHECKS_LOCKED`; a **Checks** card in the project's Settings for its admins (maintainers with `CHECKS_FOR_MAINTAINERS`), per project and per stage.
- Customise the interface (Task 134): super admins hide, rename and reorder menu items and groups, choose the Projects list's default columns and their order, and hide or reorder the sections of the Overview, a project's Settings tab, an instance's tabs and the client portal's optional sections, for everyone or chosen roles. Customise mode works in place (eye buttons, drag handles that the arrow keys move too, Rename in English and Arabic) with Save, Discard and Reset to default; the Customise page lists every part, the history with going back, and export and import as JSON (previewed, then "Confirm it's you"). A rename changes the menu label, the top bar and the browser tab, and Search lists the page by both names. Presentation only: no permission changes and the server checks everything; the sign-in steps, My account, the audit log, the Customise page and the licence can never be hidden or renamed, and anything new shows by default. Stored server-side with versions and the audit log (`GET/PUT/DELETE /api/v1/ui-layout`, `/ui-layout/versions`, `/ui-layout/export`, `/ui-layout/import`). New right `ui.customise` and settings `UI_CUSTOMISATION` (on), `UI_CUSTOMISATION_ROLES` (`super_admins`), `UI_CUSTOMISATION_MAX_KB` (64), `UI_CUSTOMISATION_VERSIONS` (50), `UI_CUSTOMISATION_NAME_MAX` (60) and `UI_CUSTOMISATION_IMPORT_CONFIRM` (on); changing the first, second or last asks to confirm it's you. Each person can still pick their own columns (the new `columns` preference).
- **Longer instance charts that survive restarts.** The chart on an instance's Overview offers 6 hours, 24 hours, 2 days, 7 days and 30 days next to 15 minutes, 30 minutes and 1 hour. The figures are kept on disk in their own file, `manager/metrics.db`, apart from the panel's data: every measurement for 2 hours (`METRICS_RAW_HOURS`), 5-minute points for 48 hours (`METRICS_FIVE_MINUTE_HOURS`), hourly points up to 7 days (`METRICS_HISTORY_DAYS`, 1 to 90). Measurements are written together every 60 seconds (`METRICS_WRITE_SECONDS`), so a restart loses at most that much, and the last hour is back in memory when the panel starts. A range longer than the days kept is greyed out with the reason; a time the panel did not measure breaks the line. Deleting an instance deletes its figures. All four settings are on the Settings page. New API: `GET /api/v1/instances/<name>/metrics/history?range=7d` and `GET /api/v1/metrics/ranges`.
- `perf/metrics_history_cost.py` measures the file's size and the processor time and disk writes of keeping the figures.
- Backup schedule (Task 140): each stage is backed up daily at a time of its own (`BACKUP_TIME_PRODUCTION`, `_STAGING`, `_DEVELOPMENT`; empty: `DAILY_BACKUP_TIME`) or every 12, 8, 6, 4, 3, 2 or 1 hours (`BACKUP_SCHEDULE_PRODUCTION`, `_STAGING`, `_DEVELOPMENT`; default `daily`, as before). Every N hours adds `hourly` backups of an instance used since its last backup, the daily backup is still taken, and each instance keeps its newest `BACKUP_KEEP_HOURLY` (24) hourly backups. A project and a branch can choose to back up more often, never less, on their Settings tab (`GET`/`PUT /projects/<id>/backup-schedule` and `/projects/<id>/branches/<branch>/backup-schedule`, audit-logged). An instance's Backups tab says its schedule in one sentence. A backup already running is never started twice, and a slot is never caught up twice after a restart.
- Backup storage (Task 140): copies of backups on other storage through destination plugins (the SDK's `BackupDestination`, entry-point group `sudoo.backups`), with a built-in destination for a mounted folder such as a NAS share (`BACKUP_STORAGE=local`, `BACKUP_STORAGE_LOCAL_PATH`). The panel encrypts every copy before it leaves the server (AES-256-GCM, the key kept in the vault; `BACKUP_STORAGE_ENCRYPT`), keeps a SHA-256 beside it and checks it when the copy is read back, limits each transfer to `BACKUP_STORAGE_BANDWIDTH_KBPS`, copies the kinds in `BACKUP_STORAGE_KINDS` after each backup and removes copies older than `BACKUP_STORAGE_KEEP_DAYS` (0: never, the newest of each instance always stays). A full or unreachable destination is reported in plain words. The Backups page lists each destination with its last copy, a **Test**, and its copies (**Check**, **Delete**); an instance's Backups tab has **Restore from backup storage**, which fetches and checks the copy, then runs the usual restore. Needs the plan's off-site backups; the settings need `offsite.configure`, restoring `offsite.restore`, deleting `offsite.delete`.
- Production outgoing mail switch (Task 129): a production instance's Settings tab shows an **Outgoing mail** card with a status line (Allowed / Blocked, active outgoing mail servers in Odoo, e-mails waiting in the queue, failed in the last 24 hours, and "scheduled actions are off" when its cron workers are off) and the switch. **Blocked** switches off the active mail servers and remembers exactly which; **Allowed** turns back on only those still off and lists servers changed by hand, and can first discard waiting e-mails older than `PRODUCTION_MAIL_STALE_HOURS` (24, a choice, never automatic). **Send the queue now** (refused while blocked) and **Show failed e-mails** are there too. Each press needs the new permission `instances.mail_switch` (super admins and administrators) with `projects.manage`, the typed name, a reason and Confirm it's you, and is audit-logged with the figures. A restore forgets the block; a block left on longer than `PRODUCTION_MAIL_BLOCK_ALERT_HOURS` (4) raises an alert and a note, and is never lifted automatically. `PRODUCTION_MAIL_SWITCH` (on) shows it. API: `GET`/`POST /api/v1/instances/<name>/production-mail`, `POST .../production-mail/send-queue`.

### Changed

- **Settings lists read aloud properly:** on Settings, a project's and an instance's Settings tab and My account, every switch, field and list is named after its row's title and described by the sentence under it, so screen readers no longer announce a bare "switch" or "edit text".
- **Each page has its own browser tab title,** taken from the breadcrumb and in the panel's language, such as "Projects · Sudoo.sh" or "acme-retail-main · Acme Retail · Sudoo.sh".
- **Toasts wait for you:** a toast stops closing while the pointer is on it or the keyboard is in it, and a toast with a button stays until you close it. **How long toasts stay** on My account > Notifications keeps today's times by default (4 seconds, 7 for errors) or makes them twice or three times as long, or until closed.
- **Restart on a production instance asks first** (`CONFIRM_PRODUCTION_RESTART`, on by default), as Pause and Switch off do, and the API needs `"confirm_production": true` for it. Administrators can turn it off in Settings > Instances > Confirmations; development and staging restart with one press as before. `GET /session` carries `confirm_production_restart`.
- **Page tours no longer take the keyboard focus:** a tour still opens on the first visit to a page, but focus stays where it was. Screen readers announce it, Tab reaches its buttons, and F6 moves into it and back. Closing another dialog while a tour is open returns focus to the button that opened that dialog.
- Web app: the Instance page (`pages/Instance.tsx`, 2,167 lines) is split into one file per tab and its dialogs under `pages/instance/` (the page is now 641 lines). Behaviour-preserving: the code is moved unchanged, every recording of the page is identical, and the existing imports from `pages/Instance` still work. The credential tests now check every file of the page.
- Web app: the Settings page's definitions (its tabs, the groups of settings in each and which settings a tab shows) move from `pages/Settings.tsx` to `pages/settings/definitions.ts`; the page goes from 1,631 to 903 lines. Behaviour-preserving: moved unchanged, every recording of the page identical.

### Tests

- A test run removes its temporary panel folder (`/tmp/sudoo-test-*`) when it ends; each run left one behind before, which filled a small `/tmp` during mutation runs. `SUDOO_KEEP_TEST_ROOT=1` keeps it to look at.
- The Settings page is recorded before its definitions move out (Task 153): every tab as a super admin with the demo's settings, the administrator's view, and three tabs in Arabic (`web/src/pages/Settings.baseline.test.tsx`, 23 recordings). The way pages are rendered with the demo for these recordings is shared in `web/src/test/demo-page.tsx` (the Instance page recordings use it too, unchanged).
- The Instance page is recorded before it is split (Task 153): every tab of a production instance, three more roles, a development and a staging instance, the page inside a project branch with its extra tabs, and Arabic, 26 recordings rendered with the demo's own data (`web/src/pages/Instance.baseline.test.tsx`). A move that changes nothing on screen leaves them all unchanged. `jsdom` is added for tests only.
- The premium tests wait until the premium job has fully ended (its thread lets go of the job only after its end listeners, a moment after it is marked finished) and wait for a sync started through the API before the next test: `test_the_heartbeat_reports_premium_packages_and_public_addresses` failed now and then because the sync started by the test before it was still running.

### Fixed

- **A push while the instance is busy is no longer lost:** a push (or a poll that found new code) that arrived while another job ran on the instance, or while one was queued for it, was skipped, and the new code waited for the next push. It now waits in the deploy queue and is applied when that job ends.
- **Queued updates check the repository again when they start:** an update that waited in the deploy queue started without the repository check a fresh push goes through (`BUILD_PREFLIGHT`: access, branch, submodules). It now runs the same check when it starts, against the branch's newest commit, the one it deploys; a problem fails that update with its reason under **Why it failed**, with the lines of the failed step, and nothing is deployed.
- **Ready to apply card:** the card of a rehearsed upgrade waiting for **Apply now** or **Apply at** had no inner padding; it now has the same padding as the other cards (and the deploy queue's waiting card), in light and dark and in Arabic.
- **New project name check:** after **Create project**, the name field no longer says for a moment that the new
  project's own name is already taken. The check keeps its last answer from the moment the form is sent until the
  page moves on, and checks again if creating fails.

- **A failed build keeps its reason:** a failed job now keeps the last lines of the failed step (`FAILURE_LOG_LINES`, 40 by default, 0: off) with secrets hidden, in its record and its build, so **Why it failed** can show them after a restart or an upgrade, folded away, to people who may read the branch's logs (the API too: `failure.lines`; others get an empty list). A failure no rule recognises is summed up by its last error line ("The download from GitHub stopped: ...") instead of pointing at the server's log, and known git problems have their own cause and next step (branch not found, GitHub unreachable, timeout, rate limit or GitHub error, access refused, no commit yet). The failure alert and the e-mail to who pushed carry the last line. An instance created by itself for a new branch takes the Odoo version from the branch's name when the modules do not settle it (`PROJECT_VERSION_FROM_BRANCH_NAME`: `v20_car_rent` is 20.0, not the project's 19.0), says so in the build when it uses the project's version because the branch's commit was not known yet, and waits for a branch GitHub does not show yet (`PROJECT_NEW_BRANCH_COMMIT_TRIES`, 3; `PROJECT_NEW_BRANCH_COMMIT_WAIT_SECONDS`, 20).
- **Before-update backups are kept:** an update no longer deletes the previous before-update backup. Each instance
  keeps the newest `BACKUPS_KEEP_BEFORE_UPDATE` (3; 0: no limit) of each database; an older one is deleted only once
  it is older than `BACKUP_DELETE_PROTECT_HOURS` and is not the instance's newest backup. Every backup the panel
  deletes on its own (before-update, hourly, and the kinds of which only the latest is kept) is now in the audit log
  with the reason.
- **Production switch checks the branch first:** switching production to a branch (the production switch, or
  switching a production instance's branch) checks before anything changes that the branch exists on GitHub, the
  repository can be read, its submodules are allowed and its modules are for production's Odoo version. Otherwise it
  is refused with 422: no backup, no maintenance, no stop.
- **A build whose modules failed blocks promotion:** a build that "succeeded with warnings" because modules could not
  be installed or upgraded (a module with a syntax error, say) is now a red item of the pre-promotion checklist, so the
  move to production needs "promote anyway", which is audit-logged.
- **Drift restore one instance at a time:** after a change made outside the panel to many instances, the panel puts
  them back one at a time (`DRIFT_RESTORE_PARALLEL`, 1), within the running limits, and waits while the server's
  memory is at or above `CAPACITY_WARNING_PERCENT`.
- **One mail catcher per panel:** a second panel on the same server no longer connects the first panel's `sudoo-mail`
  container to its instances. A panel with its own `COMPOSE_PROJECT_NAME` uses the catcher of its own Compose
  project (`MAIL_CONTAINER` names it); a single panel keeps `sudoo-mail`.
- **Security:** approving an access request no longer invites the person as a **Viewer** whatever role was chosen. The role list of the approval dialog showed no roles, so every approval, also one meant for a client, made an account that saw every project. The list now shows every role, **Client** included, and nothing is chosen until the administrator picks a role. An invitation that names a client's projects with any role other than **Client**, or no known role, is now refused when it is opened or accepted, with the link or with GitHub (it never becomes an account; revoke it and invite again), and an account whose stored role is unknown is treated as a **Member** (no rights by itself) instead of a **Viewer**. Check the accounts made from approved access requests and change the role of any that should have been a client (or delete it and invite it again as a client).
- The audit log names the account each account change was made to (**Account:** under the action, `target` in the API, a last **account** column in exports): new and changed accounts (a role change shows the old and new role), disabling, enabling, new passwords, removed second factors, unlinked GitHub accounts, deletions, invitations, access requests and clients added to or removed from projects. Click the account to see only its entries, or filter by **Account**. Never a password, link or code.
- Inviting from the Accounts page keeps the GitHub user name typed in the invitation; it was dropped, so the person could not accept by signing in with that GitHub account.
- Logs tab: when Odoo is not running (the instance is paused, switched off or stopped), the Odoo server log no longer looks live. It shows **Not running · last lines** instead of **Live**, hides **Pause** and **Refresh every**, and keeps the last lines with search, filters and download. It follows the log again by itself when the instance starts. The notice "Odoo is not running" no longer disappears and comes back every few seconds. The demo's paused instances now show the last lines Odoo wrote before it stopped.
- **Branch list:** each branch's mark now has its own shape and colour per state (running, being created or building, paused, switched off, waiting for deletion, being checked, last build failed or not reachable, no instance yet), with its name on hover and for screen readers in English and Arabic, and **What the dots mean** under the list. A branch whose instance reached the end of its lifetime no longer shows as having no instance, an instance not checked yet after the panel starts is no longer shown as failed, a failed build that was put back is shown, and the mark's name now matches its look when a branch has several instances.
- An instance's own HTTP workers are now bound by the same maximum as a project's (`RESOURCES_MAX_ODOO_WORKERS`, 8 by default; 0: no maximum). Before, 50 workers on a 2-core server were saved and applied with only a warning.
- Creating an instance is refused when the memory it reserves would take the instances' total above what the server can spare for them, as a change of resources already was (`RESOURCES_RESERVATION_CHECK`, on by default; nothing is refused before the first measurement).
- An instance's **Resources** section checks the values as they are typed, as a project's does: the field in error is marked, the server's own refusal is shown, and **Apply** stays off until the values can be applied. API: `PUT /instances/<name>/resources` with `"preview": true`.
- A refused change of resources closes the **Apply** question (instance and project) and says why, instead of leaving it open.
- Memory limits read `GB`, `MB`, `GiB`, `MiB` and the other common units in any case (`2GB` is kept as `2g`), in the panel and through the API.
- **Security:** switching a production instance to another branch now asks what **Use this branch for production** asks, because the chosen branch becomes a production branch: the right to manage the project in the new branch and the earlier one, the right to create instances in the new branch as a production branch, `"confirm_production": true`, and **Confirm it's you**. Before, the right to operate the production instance was enough, without any confirmation. Development and staging instances switch branches as before. The Switch branch dialog says so on a production instance.
- **Security:** adding or removing a submodule now waits for the deploy window like **Get latest code** and **Update submodules**: while the window is closed it is refused (409 `deploy_window_closed`); **Apply now** or **Apply at** on the branch are the ways.
- **Security:** people kept out of a restricted branch or instance no longer see it in four places: choosing a maintenance window answers with only the instances they may see (and 404 for an item that works only on hidden ones), the handoff pack and the full export leave out hidden branches, their instances and their backups, a project's deletion plan does not name hidden instances (and deleting it with its instances is refused while some are hidden), the health score in the project list is that of the production branches they see, and the plan names only the production branches they see (it still counts all of them).
- **Security:** GitHub sign-in no longer skips an account's second factor when an administrator had typed the person's GitHub user name for it: the GitHub account is linked only after the whole sign-in, second factor included, succeeded, as was already the case for a match by e-mail address. `GITHUB_SIGN_IN_SKIPS_SECOND_FACTOR` still applies only to a GitHub account linked before that sign-in.
- CI: the pre-commit job installs the web app's packages first, so prettier comes from the lock file instead of a download on every run, which sometimes arrived incomplete and failed the job.
- **Security:** copies in backup storage are decided as backups kept on the panel are: a copy is an instance's own only when it was taken from that instance (its instance id), and any other copy, also one of a deleted instance whose name a new instance now has, follows the project and branch it was taken in. Before, the name in the copy's file name was enough, so whoever managed a new instance with a deleted instance's name could list, check, delete and restore that instance's copies, even when shut out of its project. Copies made before this change that say nothing about where they were taken are, unless they are newer than the instance of their name, only for those from whom nothing is hidden. Restoring from backup storage checks the fetched backup again before using it.
- **Security:** deleting an off-site backup copy needs the right to delete off-site copies in the copy's own project. Before, the right in any project was enough, so an administrator of one project who was only a maintainer of another could delete the other project's copies.
- Failed jobs and builds: the recognised cause of a failure (for example a missing Python package) now reaches the web app, so the cause card shows in the job's details and in the Builds list. `failure.rule` is part of `GET /jobs/<id>`, the job list, the build resources and their live events; people who may not read a branch's logs see the cause without the values it took from the log.
- Tabs that did not fit could not be reached: an instance's tabs (also inside a project branch, with History and Branch settings) were cut off at the edge, with no way to scroll to them. Now every row of tab links (an instance's and a project's) scrolls sideways, with the mouse wheel too, and a **More** button after it lists the tabs out of sight at that moment, at either end: scroll on and the first tabs move into More. The open tab is scrolled into view. Every other row of tabs (Plugins, Settings, Demos) scrolls sideways with the mouse wheel when it is too long, in English and Arabic.
- E-mails in Outlook on Windows: buttons keep their shape (Outlook ignores a link's padding, so the coloured cell shrank to the text; it now gets a rounded button of its own, same link, label and colour, and other mail programs keep the usual one), and a company logo keeps its proportions at the header's height (Outlook ignores a CSS size and stretched it to its own width; the width is now read from the picture, at most 140 pixels).
- Web tests run in UTC whatever the machine's time zone (set in `vite.config.ts` before any worker starts). The Instance page recordings set it inside the test, which a worker thread ignores, so `npm run mutation` (Stryker runs tests in threads) stopped at its first run on a machine outside UTC.
- Web app (development only): `qs`, which Stryker brings in through `typed-rest-client`, is held at 6.16.1 or later (an `overrides` entry), closing two moderate advisories (crashes of `qs.stringify` in comma-format arrays). Nothing in the built web app uses it.
- Arabic: the hint for choosing submodules no longer ends on the file name `.gitmodules` right before the full stop, which read oddly from right to left.
- Web app, keyboard focus: every focused control now shows a ring in the brand colour at full strength (a new `--focus-ring` token), in light and dark; before, Overview tiles and lists, people pickers, sortable table headers and other places showed a faint ring that was hard to see. In the log viewer, which is dark in both themes, the ring is light plum. A control reached with the keyboard now scrolls into view below the sticky top bar instead of under it.
- Web app, readable colours: green used for text (health scores, "Passed", positive badges) is a darker green (`--positive-ink`) so it reads on white and grey surfaces; dots and fills keep `--positive`. The faintest grey text (`--text-3`) is a little darker in light and a little lighter in dark, so it reads on raised surfaces too.
- Web app, screen readers: the choices on New instance (code source, Odoo version, stage, engine) are announced as radio buttons that are checked or not, and the arrow keys (and Home, End) move between them; progress bars are named after their job; a branch's status dot without a build is no longer announced as an empty image; the reason list for reading the master password has a name; table columns of row buttons are called "Actions" (Arabic "الإجراءات"); the Not found page has a main heading.
- Web app, reduced motion: the ring that breathes out of a running status dot stands still when the device asks for reduced motion and when the panel's extra effects are off.
- Web app: links inside running text are underlined, so they are told apart by more than their colour.
- Web app, Arabic: a size or a percentage keeps its unit beside its number ("1.7 GB من 6.0 GB" read as "GB 6.0 من GB 1.7" before).
- Web app: the banner that asks to link the panel to a Sudoo.sh account reads "...account: 5 days left." (a colon instead of a dash), in English and Arabic.
- Web app, log viewer: the level and logger buttons on each line are at least 24 pixels tall, easier to hit.
- API: an address under `/api` that does not exist now answers 404 in the API's problem format. Before, `/api` itself was answered by the web app's page (200), and other unknown addresses outside `/api/v1` sent a signed-out visitor to the sign-in page or answered a plain error.
- Project names (and the other text fields, such as people's names) refuse control characters and invisible or direction-changing ones, such as the right-to-left override (U+202E), zero-width spaces and direction marks, so a name cannot read differently from what it is. The reason is given in English or Arabic, and the name field says it while you type. Arabic letters are accepted as before.
- A branch's history (`GET /projects/<id>/branches/<branch>/history`) answers 404 for a branch the project never had, instead of an empty list. A branch deleted since keeps the history it had.
- **Settings with a wrong value in `.env`:** one wrong value in `.env` (such as `ODOO_IMAGE_CHECK_HOURS=0`) no longer
  blocks saving every other setting. The Settings page now names each setting whose `.env` value was not taken, with
  the value `.env` holds and why (secrets are named but never shown), and links to it. That setting keeps using its
  default until it is fixed; the panel never rewrites `.env`. API: settings carry `problem` and `invalid_value`.
- **Time filters out of range:** `GET /audit`, `GET /audit/export` and `GET /notifications` answered 500 for a huge
  `since` or `until` (such as `99999999999999999999`). A time filter must now be a real date and time, or a Unix time,
  between 1970 and 9999; anything else answers 422 with what to send (a wrong date was 400 before).
- **Browser tab titles:** every page now names itself in the tab ("Page · Sudoo.sh", in Arabic when the panel is):
  the licence, "Page not found", the sign-in, request access, invitation and public status pages, the setup steps,
  every page of the client portal, each tab of an instance ("Logs · acme-main · Sudoo.sh"), a branch's page (with
  the branch's name) and **My account > Preferences** (`/account/preferences`, which opens My account at its
  preferences).

### Tests

- Mutation testing with mutmut (`uv run mutmut run`, described in CONTRIBUTING.md), starting with the new-branch version module: 128 of its 130 mutants are caught; the two left make no difference to behaviour. New tests for the shortened module list, the quiet answers and how the repository copy is read.
- Mutation testing of the web app with Stryker (`npm run mutation`, `mutation:incremental`, `mutation:diff`), starting with the search ranking (`lib/fuzzy.ts`) and the naming helpers (`lib/naming.ts`): from 98 of 149 mutants caught to 142; the seven left make no difference to behaviour. New tests pin the ranking rules (place, word starts, letters next to each other, skipped letters, labels over keywords, limit, ties) and the strict address and series parsing.

### Security

- **Request bodies that are not JSON are refused:** a body sent as JSON that is not valid JSON (such as `{bad`) was
  read as an empty object, so the action ran with its defaults (a backup started). It now answers 400 on every API
  call. Text holding half of a character pair (a lone surrogate such as `\ud800`, in a name or anywhere in the body)
  answers 422.
- **The server's details are for those who manage it:** `GET /server` (the server's processor, memory and disk, the
  panel's addresses and plugins) now needs `settings.manage` or `servers.manage`, and `GET /servers` and
  `GET /servers/<id>` (every server's figures and how many instances it runs, across all projects) need
  `servers.manage`; others get 403. Super admins and administrators keep both. The Servers menu item shows only to
  those who may open it.
- **Access changes name the people:** a change of a project's access was logged with counts only ("3 grants"). The
  audit log now has one `project access grant changed` entry per account or team added, removed or given another
  level, with the old and the new level, for the project and for each branch; for an account its `target` is that
  account, so the audit log's filter by account finds it.
- **No git fetch storm:** with a git server that does not support partial clones (filters switched off, or plain
  HTTP), the panel's copies of repositories could fetch every missing file with its own `git fetch`, many a second,
  until the server ran out of memory. The panel now asks the server first and makes a complete copy when it cannot
  filter (a light copy of such a server is made complete once), reads module manifests in one request, never lets
  git fetch a missing file on its own, and runs at most `GIT_MAX_PARALLEL` (4) git processes at once to read
  repositories.
- **Shell recordings no longer hold what is typed.** A recording now keeps only what the terminal showed (as asciinema
  does by default), so a password typed at a prompt that hides it (`read -s`, `\password` in `psql`, `sudo`) is never
  recorded. Recordings made by 3.10.3 and earlier also held the keystrokes: if any may hold a typed password, delete
  them (Shell tab, **Shells in this instance**, or the `<id>.cast` files in `/opt/odoo/manager/shell-recordings/`). The
  panel does not delete them for you. A recording that reaches `SHELL_RECORDING_MAX_MB` now closes its shell. The
  recording format loses its `"i"` events (`GET /shells/<id>/recording`).
- **Shells follow `SHELL_ROLES` in every project.** In a project that uses project roles, its role matrix gave the
  Odoo terminal and `psql` to Developers of development instances even when `SHELL_ROLES` was `admins`. `SHELL_ROLES`
  is now the outer limit there too, and the matrix can only narrow it; `psql` stays with super admins and
  administrators. Opening a shell also needs a second factor and a fresh **Confirm it's you** check, as Connect as
  does: new setting `SHELL_REQUIRES_2FA` (on by default).
- **Backups are protected from deletion by hand.** The newest backup of each instance can no longer be deleted by hand
  (409 `backup_newest`), backups younger than the new setting `BACKUP_DELETE_PROTECT_HOURS` (24 by default, 0 turns it
  off) are refused (409 `backup_too_new`), and deleting a production instance's backup asks for the production
  confirmation and a fresh **Confirm it's you** check. Off-site copies follow the same rules. The panel's own
  retention is not concerned and still never deletes the newest backup.

## [3.10.3] - 2026-12-14

### Fixed

- Project > Branches: with the pointer over the list of branches (Production, Staging, Development), the mouse wheel scrolls the page again; before, the page only scrolled with the pointer over the branch beside it.

### Added

- **Projects allowed as submodules:** a project can list other projects of the panel whose repository its code may use as a submodule (project Settings > Projects allowed as submodules, `PUT /projects/<id>/submodule-projects`). Adding a project needs the right to manage this project and access to the whole other project, both checked on the server, and every change is in the activity log. Without it a submodule that is another project's repository is still not downloaded, as before.
- **Modules of submodules:** a new database can also get the modules of the repository's submodules: off (the default, as before), all submodules, or only the submodules listed by path. It is a build option of each project and branch (Development branches defaults, Branch settings), with the panel's default in `PROJECT_SUBMODULE_MODULES` and `PROJECT_SUBMODULE_PATHS`.
- **Delete a project with its instances:** a new security setting `PROJECT_DELETE_WITH_INSTANCES` (default off, as before: a project must be empty) lets the roles in `PROJECT_DELETE_WITH_INSTANCES_ROLE` (default `admins`: administrators and super admins) delete a project together with all its instances. The dialog lists each instance with production marked, says each gets its usual deletion backup, asks for the project's name (and `production` for production instances) and **Confirm it's you**; an account without a second factor also types a code sent by e-mail. One job deletes the instances one by one, then the project, and stops at the first instance that fails, keeping the project and naming the instance and the reason. Each step is in the audit log. API: `DELETE /projects/<id>` with `"with_instances": true` (202, a job), `GET /projects/<id>/deletion`, `POST /projects/<id>/deletion/code`.
- Projects: the instance a new branch gets by itself now uses the Odoo version its modules are written for (read from their `__manifest__.py`, for example `20.0.1.0.0` is Odoo 20.0), not always the project's version. When the modules name different versions, none, or a version the panel does not offer, the project's version is used and the creation's log says why. New setting **Odoo version for new branches** (`PROJECT_NEW_BRANCH_VERSION`, default `modules`); each project can change it, and `project` keeps the earlier behaviour.

### Changed

- `SUBMODULES_OF_OTHER_PROJECTS` can now be changed in the panel (Settings > Security > Submodules of other projects), by a super admin after "Confirm it's you", like the other security settings. The default stays off.
- A submodule that is not downloaded is reported in plain words, in English and Arabic: which submodule (its path and repository), which project it belongs to and what to do, with a button to Projects allowed as submodules. A submodule on a private address, a host that cannot be found, an address that is not https or ssh and submodules nested too deeply also name the submodule and the next step. Jobs and builds carry the details as `failure.submodule`.

## [3.10.2] - 2026-12-14

### Fixed

- Sign-in: when the second step offers a choice (for example authenticator app or e-mail code), the e-mail code is sent only once the e-mail code is chosen, not as soon as the password is accepted. With the e-mail code as the only way it is still sent at once.

## [3.10.1] - 2026-12-14

### Fixed

- Instance > Code: Recent commits keeps the card's padding, so the dots no longer touch the edge and the first commit has space under the header.

### Added

- **Search history settings:** administrators choose whether Search's history is on for people who have not chosen in My account (`SEARCH_HISTORY_DEFAULT`, default on, as before) and can turn it off for everyone (`SEARCH_HISTORY_ENABLED`, default on; off hides it and stores nothing). Both apply at once from Settings > Alerts > Notification centre; a person's own choice still wins. `GET /session` gains `search_history: {enabled, default}`, and the `search_history` preference accepts `enabled: null` (follow the default).

## [3.10.0] - 2026-12-14

### Tests

- Pin project build and branch history response contracts, links and request IDs. No behavior changes.

### Changed

- Move the project build and branch history handlers into their own module without changing their routes or responses.

- Sign-in: the second-step choice shows only the main ways (authenticator app, e-mail code, passkey). The recovery code is under "Other ways to sign in", with the note to ask an administrator when every way is lost; "Back" returns to the main ways.

### Fixed

- An explicit starter data check confirms success with a short notification. Problems and the load preview still appear in the editor.

- The warning triangle in the round status badge looks centred (lifted 1.5 px), and on the GitHub access page the organisation or user icon sits on the same line as the account name.

### Added

- **Search history and suggestions:** Search (the command palette) lists the pages and projects you opened from it, kept on the server for your account (up to 50, for 90 days; never the search text) instead of in the browser. On by default; each entry can be removed, the history can be cleared, and My account > Search history switches it off (which clears it). Entries you can no longer see are not shown. New preference key `search_history`.
- **Open Odoo signs in:** for those who may connect, **Open Odoo** now opens Odoo signed in as the default Odoo user (`OPEN_ODOO_DEFAULT_USER`, default `admin`) through the one-time Connect as link (once, one minute, in the activity log with the Odoo user's name). When that user is missing or inactive, the Connect as picker opens with a note. The arrow keeps **Connect as another user…** and adds **Open without signing in**. Development and staging ask nothing more than the right to connect (`OPEN_ODOO_CONFIRM_NON_PRODUCTION`, default off); production asks for "Confirm it's you" by default (`OPEN_PRODUCTION_CONFIRMATION`: `any_second_factor`, `passkey_only` or `off`; `OPEN_PRODUCTION_CONFIRMATION_LOCKED` lets projects and branches only choose a stricter value). Projects and branches get an **Open Odoo** card on their Settings tab (default user, production confirmation with where it comes from, and a project lock for its branches); new routes `GET/PUT /projects/<id>/open-odoo`, `GET/PUT /projects/<id>/branches/<branch>/open-odoo` and `GET /instances/<name>/open-odoo`. The server settings are security settings (super admin and a confirmation to change). A shared helper for settings layered on the server, project and branch with locks (`layered.py`) is described in the architecture notes.
- **Connect as:** the chosen Odoo account stays named under the list while a search hides it, the arrow keys move through the list, "no matches" is told apart from "no accounts", and the production field says to type the word exactly. Sign-in checks are unchanged.
- **Notification centre:** the bell lists alerts (as before, for those who may read the audit log) and, for everyone, the pushes received and builds started, succeeded, failed or with warnings of the branches they may see. Each person marks notifications seen or unseen, marks all seen, deletes one or every seen one, and searches them by text, kind, project and dates; the number on the bell counts the unseen ones and follows the live events (new events `inbox` and `inbox.state`). API: `GET /notifications`, `PUT`/`DELETE /notifications/<id>/seen`, `POST /notifications/seen`, `DELETE /notifications/<id>`, `DELETE /notifications?state=seen`. Settings `NOTIFICATIONS_KEEP_DAYS` (default 0: no age limit, as before) and `NOTIFICATIONS_KEEP_ITEMS` (default 500). The bell's "seen" kept in the browser by earlier versions is carried over once.
- **Sounds and notifications for pushes and builds:** a sound, a toast (branch, commit, result, a link to the log; a success closes by itself, a failure stays) and, while the tab is in the background and once allowed on My account, a desktop notification instead of the sound. My account > Notifications chooses sound, toast and desktop for each event, the volume, which projects (those you work in, or everything you can see), quiet hours and Mute all sounds (also in the bell). Defaults: sounds for success, failure and warning; toasts on; desktop off. At most one sound per second, the most serious one. The success sound is a CC0 recording (THIRD_PARTY_NOTICES.md); the others are made by the web app.
- **Personal preferences** kept on the server for each account (`GET`/`PUT`/`DELETE /account/preferences`, at most `PREFERENCES_MAX_KB`, default 16): the Projects view, sort and filters, the Activity page's sort and page size, the Overview's charts, a project's last tab, an instance chart's figure and its new time range (15 min, 30 min, 1 hour), and the sidebar's folded groups and Favourites (a star on each menu item). **Reset my preferences** on My account.
- Approval layers and company branding have dedicated settings pages linked from Orders. Existing order and company API permissions are unchanged.
- Sign-in shows a choice of second-step methods when more than one is offered. After choosing a method, use **Use another way** to return to the choices. Verification and timeout behavior are unchanged.

- Six-digit and recovery-code fields mark the result of a check: green with a gentle bounce when accepted, red with one shake when refused. Reduced-motion settings keep the colour change without the movement.
- The header labels the command palette Search in English and Arabic. The Connect as dialog uses the shared search input styling. Permissions, action confirmation and searchable results are unchanged.

- `SIGN_IN_PENDING_SECONDS` (60 to 1800, default 300): how long a sign-in may wait at the second step. The answers of `POST /session` (when a code is needed) and `POST /session/second-factor/email` carry `expires_in`, the seconds left. When they are over, the sign-in page goes back to the start by itself, keeps the e-mail or user name, and says "Signing in took too long. Enter your password again." (English and Arabic); a "took too long" refusal from the panel does the same. On the Settings page under Sign-in, a security setting (super admin and a confirmation to change). 300 keeps today's behaviour.
- **Resource sizes:** `RESOURCE_SIZES` (default Small 1 core / 1 GiB, Medium 2 / 2 GiB, Large 4 / 4 GiB) adds one-click sizes to an instance's Resources card. A size only fills the Odoo cores and memory fields; applying restarts Odoo as before.
- **Backups:** `BACKUP_KEEP_BEFORE_UPGRADE_DAYS` (default 0, unchanged behaviour) sets how long the backups before an Odoo upgrade are kept; a project's Backups tab has a Show automatic backups switch.
- **Selling:** `SALES_ENABLED` (default on, unchanged behaviour) shows or hides the Selling group. A plan that states `selling: false` hides it too; a plan that does not mention selling keeps today's navigation. API access and sales permissions are unchanged. The Plan page describes selling (English and Arabic).
- Project tabs that do not fit move into a More menu. Wider project pages still show the full tab row.
- Choosing a branch keeps the project layout mounted instead of reopening the project page. Branch links and browser history still work.
- Refresh the panel mail layout and add three Arabic template previews. Runtime template selection is unchanged.
- On the Demos page, Home and End go to the first and last tabs instead of toggling between them.
- **Project builds:** search by branch, commit hash or message, narrow by stage and result, and open a short summary of a build's errors and warnings.
- **Project list:** count tabs (All, Ready, Building, Needs attention) from the data the list already has.
- **Project status:** `STATUS_MIN_COVERAGE_PERCENT` (default 0, unchanged behaviour) hides an uptime figure until enough checks cover its window and shows the coverage instead.
- **Worker resources:** explicitly turn scheduled actions off or set how many requests a worker handles before recycling. Existing defaults are unchanged.
- **Development build options:** choose a base installation without automatically installing additional modules.

## [3.9.9] - 2026-12-10

### Added

- **Panel role e-mails** (`ROLE_CHANGE_EMAILS`, on by default): when an account's panel role is raised or lowered
  (for example Administrator to Super admin, or back), the person gets an e-mail in their language with the old and
  new role, who changed it, what they can now do or can no longer do, and that they must sign in again; a new super
  admin is told the authenticator app will be asked for. Editable texts `role_raised` and `role_lowered` (and `_ar`).

## [3.9.8] - 2026-12-09

### Security

- **GitHub sign-in:** a GitHub account that only matched the account's e-mail address no longer skips the account's second factor, and is linked only after the whole sign-in (second factor included) succeeded; `GITHUB_SIGN_IN_SKIPS_SECOND_FACTOR` applies only to a GitHub account linked before that sign-in.
- **Accounts a closure lets through:** an administrator a client's closure shuts out can no longer reset, change or delete an account the closure lets through (409).
- **Changing the own password** counts wrong current passwords in the sign-in limit, like every other password check.
- **Odoo.sh move:** making a branch production through the move needs the production rights (`instances.restore` in production, `projects.manage`, the production limits), checked again before the import.
- **Locked and closed branches:** order installs, subscription ends and reactivations leave a held branch alone; a hand-made subscription must name an instance of its own branch.
- **Switching an instance's branch** needs `instances.create` in the target branch.
- **Temporary access** is not approved by an administrator a restricted branch leaves out, and opens nothing in a branch that leaves the person out.
- **Orders:** a technical approver sees and decides an order only when they see its branch.
- **Production access rules:** a request path Odoo may read differently from the gateway (encoded dot segments, backslashes, NUL, a path that decodes again) is never judged public or an exception path.
- **Gateway folder:** the panel reads ACME answers, `visits.json` and the certificates it serves from the gateway's writable folder without following links or waiting on a FIFO.
- **Moved certificates:** the key must match the certificate, the remaining lifetime is capped (`MOVED_CERTIFICATE_MAX_DAYS`, 100) and the chain must be trusted (`MOVED_CERTIFICATE_CHECK_CHAIN`).
- **Live events:** notification and job-output events, and any unnamed topic, no longer fall through to "allow" for a person a shut project is shut to.
- **Maintenance:** the list and the e-mails to clients name only the instances the reader may see.
- **Submodules:** another project's repository is refused as a submodule unless `SUBMODULES_OF_OTHER_PROJECTS` is on.
- **Demo calendar files:** a bare CR in a note and an unquoted `CN=` name can no longer add or change calendar lines.

### Added

- **Odoo.sh over SSH, screens:** the project's Settings tab has a card for the SSH route (first-use notice, public key, panel address, one SSH address per branch with a connection test, the fixed command list), shown only when `ODOOSH_SSH_ENABLED` is on; a guided-move step shows "Pull over SSH" for a branch with an address. English and Arabic, light and dark.
- **Odoo.sh move:** `POST /projects/from-odoosh` makes a project and plans the move for its branches before any instance exists; a branch's file can be uploaded under the move and follows the branch to its instance.
- **Guided move: upload link for a client.** A member with `projects.move` makes a link for one branch of a move and sends it to the client, who uploads the Odoo.sh backup without an account. The link is for one move, one branch and one file, expires (`ODOOSH_CLIENT_LINK_DAYS`, 7), can be revoked, is used once, is rate limited per address, is never indexed, keeps only a hash of its code, and never starts an import. `ODOOSH_CLIENT_LINK_ENABLED` switches it off.
- **Guided move: Check my file.** Reads a branch's uploaded backup without importing it (manifest and the list of installed modules only), says the Odoo version, the Enterprise modules found, the custom modules and which of them the repository lacks. `ODOOSH_MISSING_MODULES_POLICY` (`warn` by default) can also keep production from being imported while one is missing.
- **`projects.move`**, the right to run the guided move (administrators, project admins and, while `PROJECTS_MOVE_FOR_MAINTAINERS` is on (default), maintainers). A list of moves across projects (`GET /odoosh-moves`, CSV and XLSX) shows who each branch waits for.

## [3.9.6] - 2026-12-07

### Added

- Starter data: modules only, and an edition. A template has a "content" (`records_and_modules`, as today, or `modules_only`: it installs its modules and creates no records, so it needs modules and no records) and an "edition" (empty: Community, which fits Community and Enterprise instances; or `enterprise`: Enterprise instances only). A Community template cannot name Enterprise modules. Applying a template to a Community instance refuses an Enterprise one ("needs an Enterprise instance") and the offer leaves it out. Today's templates stay records and modules, Community.
- `GET /odoo-apps` takes several versions (`version=17.0&version=18.0` or `version=17.0,18.0`): each app says in `missing_in` the versions that lack it, and an app no chosen version has is left out. `APPS_MAX_VERSIONS` (1 to 50, default 10) limits how many versions one call may name; `meta.max_versions` says it. Creating a Community instance with an Enterprise module is refused (400) with the module named. Backend only: the starter data form and the New instance page follow in the interface change.
- Starter data form and New instance page follow the change above. The starter data form has a Content switch (records and modules, or modules only, which hides the records section and asks before dropping records), an Edition switch (Enterprise is disabled, with the reason, when a chosen version has none) and Odoo versions as chips (none chosen: every version). The module picker lists Enterprise apps for an Enterprise template and tags an app with "Not in" the versions that lack it. The New instance edition choice is now a switch with a short explanation. English and Arabic.
- Server pins for store orders. A project (Settings tab) and a Product (its page) may each name the servers their orders' instances may go on, with a "Tick all in <region>" shortcut and "Any server"; with both, only a server in both is offered, and an order with none left waits for capacity saying why. A pin also binds the usual pick when nobody chooses. New calls `PUT /projects/<id>/servers`, `PUT /products/<id>/servers` and `GET /placement/servers`. English and Arabic.
- `TOTP_CLOCK_WINDOW_STEPS` (0 to 2, default 1): how many 30-second steps before and after the current one an authenticator app code may come from, for a phone whose clock is a little off. 1 keeps today's behaviour; 0 accepts only the current code. On the Settings page under Sign-in, a security setting (super admin and a confirmation to change). Each code still works only once.
- Order e-mails to the customer. The panel e-mails the order's customer (the client account of the order, in its language, with the selling company's name and logo) when the Workspace is ready (the address to open; no password is ever sent), when an approval layer returns an order the store sent, and when the seller cancels one. Each has its own switch (`ORDERS_EMAIL_READY`, `ORDERS_EMAIL_RETURNED`, `ORDERS_EMAIL_DECLINED`, default on) and its English and Arabic template on the E-mail templates page, editable like the others. The seller's reason is left out unless `ORDERS_EMAIL_SHARE_REASON` is on (default off). The ready e-mail is sent once and joins the order's timeline as the step `ready_email`. The receipt and the payment-failed e-mails are the hub's. Not run: a real mail server.
- Order timeline. An order shows its steps with their state, times and retries: order received, payment confirmed, each approval layer, address, capacity and server, code, instance and database, first build and install, DNS and HTTPS, access link. A step running longer than `ORDERS_STEP_STUCK_MINUTES` (default 30) is flagged stuck. Steps the panel has no event for (address, code, DNS and HTTPS, access link) are marked as inferred and have no times. `timeline` and `poll_seconds` are on the order resource; the order page asks again every `ORDERS_POLL_SECONDS` (default 10) while the order is not finished. The report to the hub carries the same steps (`schema: 2`). Polling only, no events stream. English and Arabic. Not run: Docker, a real instance, a live hub.
- **Restore to a new instance.** Next to Restore on an instance's Backups tab and a project's Backups tab: the backup goes into a new instance of the same branch, or of another branch of the project whose stage `RESTORE_TO_NEW_STAGES` names (development and staging by default); the instance it comes from is not touched. It uses the usual creation (permissions, limits, capacity checks, production limits, audit log, neutralising), production only with the right to restore there and a confirmation, and names the new instance `RESTORE_TO_NEW_NAME` (`<instance>-restored-<YYMMDD>`, `RESTORE_TO_NEW_DATE_FORMAT`). An instance made from a backup says which one on its page (`from_backup` in the API). New calls `GET` and `POST /instances/<name>/restore-to-new`; switch: `RESTORE_TO_NEW_INSTANCE`.
- **Type the name to confirm, everywhere it applies.** Deleting an instance, upgrading its database (and cancelling the upgrade), and restoring, rolling back, rebuilding or importing over it share one field asking for the instance's name. `CONFIRM_BY_TYPING` (on) and `CONFIRM_BY_TYPING_ACTIONS` choose where; off, a plain confirmation is asked and `DELETE /instances/<name>` takes `"confirm": true` (and `"confirm_production": true` for production).
- **Live logs: filter, pause and refresh.** The Logs tab shows **Show: All / Errors and warnings**, **Pause** and **Resume**, a Live or Paused status, a refresh interval of 5 s, 30 s or 1 min remembered per browser (`LOG_VIEW_REFRESH_SECONDS`), and "Up to N recent lines" (`LOG_VIEW_LINES`, 500, also the default of `GET /instances/<name>/logs`).
- **Backup keep policy.** With `BACKUP_RETENTION` on, daily backups follow one policy: the newest of each of the `BACKUP_KEEP_DAILY` (7) most recent days, `BACKUP_KEEP_WEEKLY` (4) weeks starting on `BACKUP_KEEP_WEEK_START` (Monday) and `BACKUP_KEEP_MONTHLY` (3) months that have one. The Backups pages say it in words ("Kept: 7 daily, 4 weekly, 3 monthly"); manual, pre-update and final backups follow their existing rules. A set `BACKUP_KEEP_DAYS_PRODUCTION` or `_OTHER` still gives the daily number until `BACKUP_KEEP_DAILY` is set. New call `GET /backups/keep-policy`.

### Changed

- With `BACKUP_RETENTION` on, a new daily backup no longer replaces the instance's previous one: the keep policy decides which stay. With it off (the default) nothing changes.

### Security

- **GitHub sign-in:** a GitHub account that only matched the account's e-mail address no longer skips the account's second factor, and is linked only after the whole sign-in (second factor included) succeeded; `GITHUB_SIGN_IN_SKIPS_SECOND_FACTOR` applies only to a GitHub account linked before that sign-in.
- **Accounts a closure lets through:** an administrator a client's closure shuts out can no longer reset, change or delete an account the closure lets through (409).
- **Changing the own password** counts wrong current passwords in the sign-in limit, like every other password check.
- **Odoo.sh move:** making a branch production through the move needs the production rights (`instances.restore` in production, `projects.manage`, the production limits), checked again before the import.
- **Locked and closed branches:** order installs, subscription ends and reactivations leave a held branch alone; a hand-made subscription must name an instance of its own branch.
- **Switching an instance's branch** needs `instances.create` in the target branch.
- **Temporary access** is not approved by an administrator a restricted branch leaves out, and opens nothing in a branch that leaves the person out.
- **Orders:** a technical approver sees and decides an order only when they see its branch.
- **Production access rules:** a request path Odoo may read differently from the gateway (encoded dot segments, backslashes, NUL, a path that decodes again) is never judged public or an exception path.
- **Gateway folder:** the panel reads ACME answers, `visits.json` and the certificates it serves from the gateway's writable folder without following links or waiting on a FIFO.
- **Moved certificates:** the key must match the certificate, the remaining lifetime is capped (`MOVED_CERTIFICATE_MAX_DAYS`, 100) and the chain must be trusted (`MOVED_CERTIFICATE_CHECK_CHAIN`).
- **Live events:** notification and job-output events, and any unnamed topic, no longer fall through to "allow" for a person a shut project is shut to.
- **Maintenance:** the list and the e-mails to clients name only the instances the reader may see.
- **Submodules:** another project's repository is refused as a submodule unless `SUBMODULES_OF_OTHER_PROJECTS` is on.
- **Demo calendar files:** a bare CR in a note and an unquoted `CN=` name can no longer add or change calendar lines.
- The Release workflow signs the installer with the release key as well: `sudoo-install.sh.sig` (a detached Ed25519 signature, listed in SHA256SUMS) is attached to each release, so a server without cosign can check who published the installer of another release before running it. The installer is now built from the Sudoo-sh/sudoo-installer commit that pins that key. The private key is the repository secret `SUDOO_RELEASE_SIGNING_KEY`; the workflow stops if the installer pins a key and the secret is missing, and verifies the signature before attaching it.

## [3.9.7] - 2026-12-07
- Orders make their own production instance. After the last approval layer of a new order the panel creates the Workspace's production instance (the Product's Odoo version and edition, the usual server rules), installs the sold modules after a backup and reports ready. When the server is full or an instance limit is reached the order waits in the new status `waiting_capacity` with the reason, is tried again every `ORDERS_CAPACITY_RETRY_MINUTES` (default 10) and has **Try again now** (`POST /orders/<id>/retry`). A creation that vanished (no job, no instance) is made again; after `ORDERS_CREATE_FAILURES_MAX` (default 3) losses the order shows "needs a person" with the reason and an audit record. New settings `ORDERS_CREATE_INSTANCE` (default on), `ORDERS_CAPACITY_RETRY_MINUTES` and `ORDERS_CREATE_FAILURES_MAX`. English and Arabic. Not run: Docker, Postgres, Odoo, a real instance creation.

## [3.9.7] - 2026-12-07
## [3.9.5] - 2026-12-07
## [3.9.6] - 2026-12-07
### Added
- AI support, step 2 (off by default, no price set): the AI proxy (the one place a model call leaves the panel: the key is added there and nowhere else, the model is the panel's setting, `max_tokens` is cut to what the ticket may still spend, only listed destinations are reached, tokens are counted and a cap stops the ticket with its partial findings); the sandbox control (the exact arguments of a throwaway container with no network, a read-only root and code, all capabilities dropped, a non-root user and memory, CPU, process and scratch limits; a fixed list of read-only commands whose paths stay inside the mounts; a read-only SQL guard; output cut and scrubbed); and the signed `ticket.finished` webhook with retries for a day. New settings `AI_SUPPORT_ALLOWED_DESTINATIONS`, `AI_SUPPORT_WEBHOOK_URL`, `AI_SUPPORT_WEBHOOK_SECRET`, `AI_SUPPORT_SANDBOX_*` and `AI_SUPPORT_COMMAND_OUTPUT_BYTES`. The agent loop and the sanitized database copy are not part of this step, so tickets still do not run an investigation.
- **Moving back to Odoo.sh.** The move card and a project's Backups tab show four steps for going back: make a fresh backup of the branch, download it, import it in your own Odoo.sh Backups tab, and point the Odoo.sh branch at the same GitHub branch. In English and Arabic, with a link to Odoo's documentation and a note that Odoo.sh may change its screens. Sudoo never asks for an Odoo.sh login, token or key. New page: `docs/ODOO_SH.md`, for both directions.

### Changed

- AI support: the provider's API version is one setting, `AI_SUPPORT_API_VERSION` (default `2026-10-21`). The model proxy sends it; the hard-coded `2023-06-01` is gone.
- **Confirm it's you once, not on every change:** sensitive actions (instance passwords, second factors, recovery codes, passkeys, GitHub unlink, API tokens, the security settings, changes of other accounts and access) now share one check that lasts `CONFIRM_WINDOW_MINUTES` (15 minutes by default, 5 to 60) in that browser session. They no longer take a password in the body; without the check they answer 403 with the code `confirm_required`. New calls: `GET`, `POST` and `DELETE /session/confirm`, `POST /session/confirm/email` and `POST /session/confirm/passkey/options`. `CREDENTIAL_FRESH_FACTOR_SECONDS` is replaced and still read from an older `.env`.
- **E-mail second factor:** codes go to the account's own e-mail address unless another one is given; the form starts with that address filled in.
- **One "Confirm it's you" dialog in the web app:** the sensitive forms (instance passwords, second factors, recovery codes, passkeys, tokens, accounts, security settings) no longer have password fields. When a change needs it, one dialog opens with the ways your account has (passkey, authenticator app, code by e-mail, recovery code; the password only for an account without a second factor), takes the code in six boxes, then finishes the change. It never shows a timer: it simply asks again once the check has ended.
- **Signing in counts as confirming:** a sign-in that finished opens the same check in the new session (`SIGN_IN_CONFIRMS`, on by default): with a second factor or a passkey always; with the password, an e-mail sign-in code or GitHub alone only for an account that has nothing stronger. A session that must still set something up gets nothing.
- **Being away ends it:** after `CONFIRM_IDLE_MINUTES` (5 by default, 1 to 30) without an action in the web app, with the tab hidden that long, or after the computer slept, the check ends quietly and the next sensitive change asks again. Background refreshes do not count as activity (the web app marks real actions with the header `X-Sudoo-Activity: 1`).
- **Super admins need the authenticator app:** with `SUPER_ADMIN_REQUIRES_AUTHENTICATOR` (on by default), a super admin without the app, even with a passkey or the e-mail code, is led straight to setting it up after signing in, and cannot remove it. Passkeys and the e-mail code stay optional extras. The four settings are on the Settings page (Security).

### Security

- The check accepts only what the account has set up: its passkey, authenticator app, e-mailed code or a recovery code. The password counts only for an account with no second factor and no passkey; a check made with the password stops counting once one is added. Using the check never extends it, and signing out, changing the password, ending the other sessions or being away ends it; a check from a weaker sign-in (password, e-mail code, GitHub) stops counting once the account has a second factor. Wrong tries are limited like wrong sign-ins and every check is in the audit log.

## [3.9.5] - 2026-12-07
- The panel's pages show their grey placeholder shapes again while a section loads (the shape of what is coming, as before 3.9.3); the Sudoo.sh mark stays the indicator for everything else that waits: buttons, the Building badge, the name check, refreshing.
### Fixed
- Waiting pages: the sun rises when someone opens the page (also on their own refresh); only when the page reloads itself because its state changed does it come back still.
- E-mails: the Sudoo.sh mark in the header is a picture served by the panel (/mail/mark.png) instead of shapes drawn with boxes and borders, which came apart in some mail programs, worst in dark mode.

## [3.9.4] - 2026-12-07

### Changed

- **The invitation e-mail in Sudoo.sh's own look:** a plum banner where the mark draws itself over the branch lines (an animated picture; mail programs that show only a still, such as Outlook on Windows, show the finished mark), the facts as a card (invited by, role, panel, link valid until) and a large button. Every e-mail's button is now larger and shows as a button in Outlook too. Any e-mail can now have its own picture and facts card.

### Added

- **Move from Odoo.sh, branch by branch.** A project's Settings tab has a guided move: one backup file per Odoo.sh branch (downloaded by you from your own Odoo.sh, with on-screen steps in English and Arabic), each branch mapped to development, staging or production, imported in that order with production last and confirmed by typing "production". An Enterprise check runs first, every import is followed by a health check, and a cut-over checklist must be ticked before the move is finished. Sudoo never asks for an Odoo.sh login, token or key.
- AI support, the panel's side of the data (off by default, no price set): the rights `support.ask`, `support.read` and `support.manage`, the API scopes `support.ask` and `support.read`, tickets with their timeline and a leads-first report, idempotency by external reference, limits per token, panel, group and person with a 429 and `Retry-After`, a monthly token cap (a ticket waits when it is not set), and the settings `AI_SUPPORT_*` with the provider's key stored encrypted. Nothing runs an investigation yet: tickets wait until the next parts (the AI proxy, the sandbox) arrive.

### Fixed

- Starter data: the summary card beside the editor stays below the top bar while the page scrolls, instead of sliding under it; the other cards that stay in place while a page scrolls also leave room for the demo's top line.

## [3.9.3] - 2026-12-06

### Changed

- The waiting pages of an instance (Starting up and the others) show the Sudoo.sh mark drawing itself next to the step, the same loader as the panel, in place of the thin progress line; the picture above stays, and the share is still written next to "Step n of t".
- **Sign-in e-mail only for a new device:** `SIGN_IN_EMAIL_WHEN` (`new_device` by default, `every` for the earlier behaviour). A browser is known by its own cookie `sudoo_device` (`DEVICE_COOKIE_DAYS`) plus browser family and system; the panel keeps a keyed digest per account, at most `SIGN_IN_KNOWN_DEVICES`. The first device is recorded without an e-mail. **Known devices** on My account (and for staff on Accounts) with Forget and Forget all, audited. Fewer alert e-mails than before: an owner confirms this at merge. English and Arabic, light and dark.
- Every loading indicator in the panel is the Sudoo.sh mark: sections that are loading show one mark in the space they will fill, instead of grey placeholder bars, and working badges show the small mark instead of a spinning icon.

## [3.9.2] - 2026-12-06

### Security

- An SVG picture, icon or product logo with a long run of spaces after `href=` or `url(` no longer keeps the panel busy for minutes: the safety check is now linear in the size of the file.
- Webhook and notification deliveries refuse anything older than TLS 1.2, whatever the system's OpenSSL allows.

## [3.9.1] - 2026-12-05

### Changed

- Demo: the sample Products are industry solutions (Retail & POS, Fund Management, Property Management, Clinic Management, School Management), each with its own drawn logo and banner.
- The waiting pages of an instance (Starting up and the others) show the progress without a card: the step, a thin progress line and "Step n of t" sit centred under the picture.

### Fixed

- Projects and Overview: a project closed or locked by its client (shut to the person) is listed last, whatever the sort and even when pinned, instead of sometimes at the top.
- Demo site: the first screen's stylesheet and start script carry a version in their address, so a browser never pairs a new page with an old cached copy (the new loader showed as plain black shapes until the cache expired).

## [3.9.0] - 2026-12-05

### Changed

- **A new loading indicator: the Sudoo.sh mark drawing itself.** Every spinner in the panel is now the logo (ring, dot, bar): the ring traces, the dot pops in, the bar fills. The page-loading line at the top shows commits running across it, and the demo's first screen is the large mark with the name under it instead of a card. With reduced motion the mark stays whole and breathes gently.

### Fixed

- A project card closed or locked by its client: **Ask for access** works again (the card-wide link layer of other cards lay over it and took every click); the card shows its banner like any other, a large dark red ribbon, and the button at its foot.

## [3.8.9] - 2026-12-04

### Added

- **Odoo.sh over SSH (off by default):** a key per project, each branch's SSH address, a test of the connection and a pull of the database and filestore into a backup zip with a manifest, using only `psql`, `pg_dump` and `tar` over the SSH channel, with a pinned host key, limits and audit events. `ODOOSH_SSH_*` settings. See docs/ODOO_SH_SSH.md.

- **A demo needs only a name and an e-mail, and its Odoo can come from a Product, a branch or plain Odoo.** The Solution is optional: a request without one reads "Odoo" (or the Product's or branch's name) in the queue, the booking dialog, refusals, the audit log, the e-mails and the calendar file, in English and Arabic; earlier requests are unchanged. When booking, **Demo instance** is a choice of source: **From the Product**, **From a branch** (a project the booker may see, a branch and a version; the same rules as any new instance, so the create right, development stage, `DEMO_INSTANCE_DAYS`, the instance limits and capacity; a project shut to the booker, closed or locked by its client, is not offered and a booking from it is refused, and so is a locked or closed branch) or **Plain Odoo** (a version and an edition, in a new plain project). Setting `DEMO_SOURCES` (`product,branch,plain` by default) turns each on or off; the older `demo_instance` flag still means the Product. A refused choice books nothing.
- **Connect a repository** on a plain project's page (`POST /api/v1/projects/<id>/connect-repository`): the project becomes the repository's project; its instances keep running plain Odoo, as they are (listed apart from the branches, untouched by the branch automation, the build history and the commit statuses); new instances and branches of the project come from the repository; nothing is deleted. A repository whose branches are named after other Odoo versions than the project's (and none after its own) is refused. A repository another project has is refused and that project is named; a Workspace's project is never converted. Audit entry, help text and a guided-tour step.

### Fixed

- Starter data: the template editor is part of the page again, so the mouse wheel scrolls it to its end on wide screens (it had its own scroll area that ended below the window and did not pass the scroll on to the page).
- Saving a new tunnel token in Settings now replaces the running Cloudflare connector, so the new token is used at once (every address drops for a few seconds). Before, the connector kept the old token and the tunnel would stop working at its next restart once the old token was rotated.
- Plugins: an empty marketplace says so ("No plugins in the marketplace yet") instead of "Try another word or category" before anything was searched.
- Settings: a list whose options are long (such as how people reach this server) stays inside its column and cuts the text with "…" instead of running past the card.

## [3.8.8] - 2026-12-04

### Added

- **Closed projects, shut: more of it covered.** A branch locked or closed by its client shows a text badge ("Locked by client" / "Closed by client", English and Arabic, light and dark) in the branch list and the branch header, with the client's reason on hover and keyboard focus. A client can give an optional reason when closing or locking a project in the client portal; it is shown on the card and the badge (`reason` on the access object). New tests: the live stream sends no event of a shut project (instance, job, build) to who it is shut to, also after a reconnect with `Last-Event-ID`, and still sends them to the client and the people it lets in; a route walk with the real ids of a shut project's product and order.

- **Three switches for what a client may do.** `CLIENT_CLOSING`, `PROJECT_LOCKS` and `BRANCH_LOCKS` (live settings, all on by default, English and Arabic labels and help in Settings > Clients). Off hides the control in the client portal and the API refuses a new closure or lock (409); an existing closure or lock stays, and opening and unlocking always work.

### Security

- A shut project's **orders** (read, list, answer) and the **products** that are used on its branches no longer show it to people it is shut to: the order routes are refused, order lists leave the order out, and a product's `used_by` and the "used by" line of its delete refusal leave the shut branch out.

## [3.8.7] - 2026-12-03

### Added

- **Closed projects are shut (on by default).** With `CLOSED_PROJECTS_SHUT` on (the default), a project a client closed or locked is shut to everyone the client does not let through: they see none of its instances and open none of its pages (any role, any token), and the project stays in the list as a card with a "Closed by client" or "Locked by client" ribbon, the client's reason and **Ask for access**. The client, the people it names and people with a pass are never shut out, Ask for access and a super admin's emergency access keep working, and if the check itself fails the request is refused. Shutting the project to super admins too is its own setting, `CLOSED_SHUT_SUPER_ADMIN` (on by default). A lock needs a reason of at least `LOCK_REASON_MIN` characters (default 5). An administrator can lock a whole project (`PUT /api/v1/projects/<id>/lock`, `projects.manage`). Refusals are audit-logged.
- **Profile pictures for people.** Each person can set one picture (PNG, JPEG, WebP or an SVG without scripts or outside links) with **Change picture** in the account menu: crop to a square, with the size hint. It shows wherever the initials were (sidebar, Accounts, people pickers, project cards, activity, comments, suggestions) and falls back to the initials. API: `PUT/DELETE /api/v1/accounts/me/picture`, `GET /api/v1/accounts/<name>/picture`; an administrator may remove someone else's picture (audit-logged) but never set it; every answer that lists people carries `picture_url`. Live settings `ACCOUNT_PICTURES` (on), `ACCOUNT_PICTURE_MAX_KB` (512), `ACCOUNT_PICTURE_MIN_PX` (64) and `ACCOUNT_PICTURE_MAX_PX` (1024). The demo's people have original illustrated avatars.

### Changed

- A project's page shows its logo beside its name; the banner is shown on the project cards only.
- The demo's four sample projects have their own logos and banners.

### Security

- After signing in, the panel goes back only to a page on the panel itself; an address that leads elsewhere (`//host`, `/\host`) is ignored.

### Fixed

- A Save, Create or Delete pressed twice sends one request; a page restored with the Back button after signing out reloads its data; a dropped connection is retried; the Overview shows a loading state instead of 0 instances; the Overview no longer gets wider than a tablet screen.

## [3.8.6] - 2026-12-03

### Changed

- The demo's top bar links to the pricing page ("See pricing"), in English and Arabic.

### Security

- A pass link from the panel now works once across every worker process and the gateway service, not once per process. The number of used passes kept is an admin setting (ACCESS_RULES_MAX_USED_PASSES, default 100,000).

### Fixed

- The "Your demo is ready" e-mail is no longer counted as sent when it could not be sent: it is tried again (three times), and the activity log says "not sent". Nothing is marked while e-mail is not set up.
- The check for changes made outside the panel failed every minute on servers using their own domain (one shared connection); it runs again.

## [3.8.5] - 2026-12-02

### Security

- **Limits across workers**: the e-mail sign-in codes, invitation resends and access-rule codes are counted in the
  panel's storage, so every worker shares one count; a wrong access-rule code takes its try before it is checked, and
  the limits refuse when the storage cannot be read. New live settings `ACCESS_RULE_WRONG_CODES` (5) and
  `ACCESS_RULE_WRONG_CODES_MINUTES` (10).
- **Repository mirror**: the first download and the refresh of a repository copy are shared across workers.
- Sales leads cannot be changed while the panel is read-only, and a project cannot be changed into a Workspace.

### Changed

- **Capacity reserve**: the memory kept free is 1 GB plus 10 % of the server's memory, added together, everywhere
  (`CAPACITY_RESERVE_MB` + `CAPACITY_RESERVE_PERCENT`), so the capacity estimate, the apply check and the worker
  suggestion agree. On an 8 GB server the comfortable instance count goes from 9 to 8.

## [3.8.4] - 2026-12-02

### Security

- **Several worker processes**: decisions that must be shared now hold across every worker of the panel. Ending or
  refusing temporary access takes effect in every worker within a second; two instances can no longer be given the
  same address under your own domain; a project has one active move at a time and a cancel cannot be lost; GitHub App
  installations recorded at the same time are all kept; the topology's pseudonym key is renewed for every worker; a
  changed GitHub access level reaches every worker within a second.

## [3.8.3] - 2026-12-02

### Changed

- **Forgot your password**: the sign-in page (the panel's and the client portal's) now reads "Forgot your password?
  Contact the administrator." and no longer shows the administrator's phone and e-mail in that line. "The
  administrator" opens a small contact card with the name, e-mail and phone that are set (`ADMIN_CONTACT_*`), each
  with **Send an e-mail** or **Call** and a **Copy** button, and a reminder to ask for a new password from the
  Accounts page; with nothing set it says to ask the person who manages the panel.

## [3.8.2] - 2026-12-02

### Fixed

- **Pausing an instance**: the job's progress bar no longer sweeps for ever after the job has finished (every
  progress bar now shows its real share, and a finished job a full, still bar). Pausing and switching off no longer
  open the job panel: a message says the job started, the instance's header shows it while it runs, and the panel
  opens only if it fails, to show why.
- **"Starting up" page**: it no longer reloads itself over and over while Odoo starts. The gateway now says Odoo is
  ready only once Odoo answers HTTP (Docker accepts connections a few seconds earlier, which sent the page into a
  loop of reloads), a failed status check keeps the page as it is, and the sun rises once instead of moving up and
  down; a reload in the same tab shows it still. The progress bar shows its first width at once (the page's security
  policy refused it before). API clients still get `503` with `Retry-After: 4`.
- **Project page banner**: the banner at the top of a project's page is shown whole at its 4:1 shape (the 1600x400
  size people are asked to upload) instead of a short strip that cut its top and bottom off. On a very wide screen
  its height stops at 260px; the picture stays whole in the middle and a blurred copy of it fills the sides.
### Added

- **Automatic Odoo updates**: when a newer Odoo of an instance's version is on the server, the panel can update the
  instance by itself in the default maintenance window, one instance at a time (production last), never while a job,
  planned maintenance or a project move runs, nor on a locked or closed branch, with a backup first and the previous
  Odoo put back when Odoo does not answer. New live settings `ODOO_AUTO_UPDATE` (`off`, `automatic`, `per_project`;
  default `per_project`), `ODOO_AUTO_UPDATE_PRODUCTION` (off) and `PROJECT_ODOO_AUTO_UPDATE` (`server`); each project
  chooses "Keep Odoo up to date automatically" (use the server's setting, on, off) in its Settings tab, and clients
  given the new right "Choose automatic Odoo updates" choose it in the client portal. The instance's notice says when
  Odoo will be updated, with **Update now**.

### Changed

- **Update Odoo** (formerly "Update Odoo and PostgreSQL images") takes a backup first and puts the previous Odoo back
  when Odoo does not answer afterwards. Texts people read (the panel in English and Arabic, job titles, notices,
  e-mails, Settings labels and help, the user manual and the administrator guide) no longer speak of images,
  containers, Docker or pulls.

## [3.8.1] - 2026-12-02

### Added

- **Passkeys**: people add passkeys (a fingerprint, the face or a PIN on their device or password manager) on the
  Account page, then sign in with one alone, use one as the second step after a password, and confirm sensitive
  actions with one (a fresh passkey check counts as a fresh second-factor check). User verification is required,
  challenges are kept on the server for 5 minutes and work once, the origin and RP id (the panel's public address)
  are checked exactly, sign counts that go backwards are refused and logged, and the account is e-mailed (English or
  Arabic) when one is added or removed. New live settings `PASSKEYS` (off by default; off stops only new passkeys)
  and `PASSKEYS_MAX_PER_ACCOUNT` (10). A passkey counts as a second factor but is not a backup method.

### Fixed

- **Move to your own domain**: Settings, Addresses and domains now shows the two fields it asks for, **Your domain**
  and **Tunnel token**; 3.8.0 had the card but not the fields.

### Changed

- **Clearer pages**: every page names itself in the top bar (Products, Starter data, Maintenance, Updates, Orders,
  Demos, Subscriptions and Suggestions showed "Sudoo.sh"); a page your role may not open says so where you landed
  instead of moving you to the Overview; **Recently deleted**, **Maintenance** and **Updates** say when their list
  could not be loaded and offer **Try again** instead of showing an empty list or a bare message. The **Updates**
  page is laid out like the Maintenance cards: the versions as facts, the update planned with a segmented choice, the
  default window's days in words, and the history with each item's date and status in your language. Errors without
  a reason say what failed and where the details are. The Overview is titled Overview, the drawn project banners are
  a flat tint, labels are in sentence case, the Overview has no greeting, the sign-in background stands still, a queued job's mark no longer
  breathes, and the sparkle icons gave way to icons that name the action.

## [3.8.0] - 2026-12-02

### Changed

- **Projects, round 2**: bigger project cards with the facts in a grid (production address, last deploy, branches,
  running instances, Odoo version), a health dot (green, amber or red from production's state and checks, with the
  reasons in its tooltip), each person's own star to pin projects first, tags set by administrators with a **Tag**
  filter, the people with access (at most four and +N), and quick actions (open Odoo, deploy, logs, settings) shown
  only to those whose role allows them; friendlier empty states. New live settings `PROJECT_PINS`,
  `PROJECT_PINS_MAX`, `PROJECT_TAGS_MAX`, `PROJECT_CARD_PEOPLE`, `PROJECT_HEALTH_DOT` and `PROJECT_QUICK_ACTIONS`.
  Instances in the trash (stopped at the end of their lifetime) and the deleted ones left the Overview, Projects and
  a project's branches for a **Recently deleted** page. The Demos page shows the demo instances and the booking
  requests in two tabs. The icon and banner window has a tab for each, drag and drop, paste, a crop moved by dragging
  and zoomed with the wheel, a preview of the card, upload progress and clearer errors; the icon and banner show
  their size hint on hover and focus.
- **Your demo is ready**: when the demo instance of a booked demo is ready, the customer gets one branded e-mail (EN
  or AR) with its address, when it ends, a note that outgoing e-mail is off inside the demo and an **Open my demos**
  button; sent once per demo. New live setting `DEMO_READY_EMAIL` (on by default); templates `demo_ready` and
  `demo_ready_ar`.

- **Upgrade note, credential protection is on by default**: `PROTECT_INSTANCE_CREDENTIALS` now defaults to on for new
  and existing installs. The old `GET /instances/<name>/credentials` never returns a password, API tokens cannot
  read passwords, and changes to project access, teams and tokens that can read passwords need the caller's own
  password and a fresh second-factor check. Sensitive account, user and settings routes need the same proof (see
  the breaking-change note in `docs/PANEL_API.md`). An administrator can turn the setting off in Settings.
  Taking people out of a team, deleting a team, and project changes that are proven not to widen access (lowering a
  level, dropping a team entry of a restricted project, a role matrix that opens no more) need no proof. Other project
  changes (a branch rule, the mode, removing a person's own grant, the GitHub read role, the access model) always need it.
  On the four project access routes a malformed body now answers 400 before the request for the password (403).
- **Overview, the first page**: a greeting with the panel in four figures (projects, instances running and paused,
  what needs attention), the projects as cards (name, repository, production state, branches, last deploy, a button to
  the production Odoo), **Needs attention** (failed updates, unreachable instances, changes made outside the panel,
  orders and demo requests waiting, the capacity queue, Expiring soon), then the server's figures, its charts on
  request, and the recent activity. **All instances** left the menu: instances are reached inside their project and
  branch, plain Odoo ones in a plain project, and the stopped and deleted ones on **Recently deleted**;
  old links (`/?filter=…`, `/instances`) open Projects. The page tour and the help follow.
- **Projects list**: cards made for scanning (the name with its production's state, the production address, the
  last deploy with its commit, hash, time and author, then the repository, or the customer company for a store
  Workspace project, branches, instances and the Odoo version) or a list with the same facts in sortable columns;
  the choice is remembered in the browser. Sort by last deploy (the default), name, or needs attention first; filter
  by production state and Odoo version. The search matches names, repositories, branches, addresses, the company and
  the Odoo version in any case, ignoring accents, Arabic diacritics and the tatweel, highlights what matched, keeps the
  query in the address (`?q=`), and `/` goes to it; the command palette finds projects by the same fields. The project
  lists give each project's `last_deploy` (the newest build of a branch the caller sees).
- **Project names are unique**: no two projects may have the same name, compared in any case, with spaces collapsed
  and after Unicode NFKC. Creating or renaming checks under the projects' lock and answers 409 in the person's
  language; the name field checks while you type (`GET /api/v1/projects/name-check`). A new project's name defaults
  to its repository's name in words ("daet-kall" becomes "Daet Kall"; a default another project has gets the owner or
  a number). Projects that already share a name keep working until one is renamed.
- **Sign-in page**: a soft plum background that drifts slowly; the form on a frosted card (solid on a phone) with a
  button to show the password, a step that slides to the second factor and back, and a tick when signed in; the
  language and theme in its corner. Beside it, a short story of how a change goes live (push to a branch, a test copy
  is built, review on staging, live after a backup) as a deck of cards that comes forward in turn, leans a little
  toward a mouse, and shows its progress; drawn in the page without pictures to download. It waits while the pointer
  is on it, everything stands still with reduced motion, and the story is a strip under the form on a phone. It shows the company's
  own name and logo from the Selling settings when the panel has them (also at the client portal's address);
  `GET /api/v1/portal` gives them (`company`).

### Fixed

- **Workers per instance**: workers set on one instance or as a stage default now get computed Odoo container limits (the layer name tested was "own", which instances never carry). The reservation check counts an Odoo container with workers and no memory limit at its base memory plus (workers + cron threads) × the hard limit per worker; the suggestion counts the cron threads the same way (a worker count an admin set is never replaced by it: it only fills the fields when copied, and nothing is applied). The workers suggestion subtracts the Odoo container's base memory and its **Copy into the fields** button is on; nothing is applied by it.
### Added

- **Updates page** (super admins): the installed version, the latest release and whether it is a major, minor or patch
  update. Plan an update now, in the default maintenance window or at another time; it then runs like maintenance. A
  major update waits for a super admin's confirmation (`UPDATE_AUTO_MAJOR`), and `UPDATE_AUTO_RULE=window` plans the
  others by itself. Reading GitHub releases is off by default (`UPDATE_RELEASE_SOURCE=off`); when on, the panel looks
  at most every 6 hours and e-mails each super admin once per new version (`panel_update_available`, EN or AR).
  Settings, Maintenance, **Panel updates**; permission `updates.manage`.
- **Backup retention**: with `BACKUP_RETENTION` on (off by default), an hourly job deletes local backups older than
  `BACKUP_KEEP_DAYS_PRODUCTION` (14), `BACKUP_KEEP_DAYS_OTHER` (7) or `BACKUP_KEEP_MANUAL_DAYS` (30). The newest good
  backup of each instance and the safety copies are always kept; each deletion is in the audit log.
- **Cloudflare named tunnel with your own domain** (`EXPOSURE=cloudflare-tunnel`, `TUNNEL_TOKEN`, `TUNNEL_DOMAIN`):
  stable addresses (`panel.<domain>`, `<branch>-<project>.<domain>`), one connector for the server, no open port. The
  token's shape is checked before it is saved or used. On a quick-tunnel server, **Move to your own domain** (Settings,
  Addresses and domains) switches step by step: start the new connector next to the old ones, check the new
  addresses, then confirm or cancel; no instance restarts.
- **Plain projects**: every instance is now in a project. Plain Odoo goes into a plain project (a name and an Odoo
  version, no repository), chosen or named on **New instance**. At the upgrade each loose plain instance gets a project
  of its own; administrators may gather them once in a **Sandbox** project. **Without a project** is gone.
- **Project icons and banners** may be changed by super admins, administrators and the project's admins
  (`projects.branding`), and by company heads with `PROJECT_BRANDING_BY_CLIENTS` (off by default); audit-logged.
- **Resource figures for administrators only** (`SHOW_RESOURCE_FIGURES`, on): processor, memory, requests, disk and
  the server charts are shown to administrators and super admins only, enforced in the API and the live stream. Off:
  nobody sees them.
- **Text selection** (`PANEL_TEXT_SELECTION`, off by default): page text cannot be selected, except code, addresses,
  tokens, form fields, logs and tables of names. **Recent activity on the Overview** (`OVERVIEW_RECENT_ACTIVITY`, off
  by default): the last audit events for those who may read the audit log.
- **Off-site copies to more storage**: besides S3-compatible storage, off-site copies can go to an SFTP server (the
  system's `sftp` client, password or private key, pinned host key), a WebDAV folder or Google Drive (a service
  account's JSON key or an OAuth refresh token). Choose it with `OFFSITE_PROVIDER` (default `s3`: earlier settings keep
  working) and change it at any time; copies made before stay listed with their storage. The Backups page adds **Copy
  now**, **Download** of a copy's file (checked against its recorded checksum first, audit-logged) and **Test
  connection**. Every new secret is stored encrypted and never shown again (docs/ADMIN_GUIDE.md, Off-site copies).
- **Projects for store Workspaces**: a project kind bound to the store's Workspace (its `workspace_id`), whose code
  source is the Product's repository and whose Odoo version and edition are fixed. The store's `orders.write` token
  creates it on the first order; staff may move a Workspace (or all of a seller's) to a new token with a typed
  confirmation, create its instance from the project page with the Product's code at the ordered version, and delete
  it only while no order or subscription refers to it. Every step is in the audit log.
- **Additional servers per plan**: the plan's licence may state `max_additional_servers` (the main server is never counted). The plan page shows "Additional servers: 3 of 5". A server joining over the allowance is refused with 402 and the add-on or upgrade offer (`POST /api/v1/servers`); servers already joined keep working and nothing is switched off. A hub that states no allowance refuses nothing. The joined-server check is in the core; the servers package must call the same function on its own join path (not shown in this repository).
- **Products**: sets of Odoo modules from your company's own repositories, defined by hand, shown like an app store
  (the **Products** page: search, filters by category, Odoo version, status, sales and project, and where each is
  installed) with a page per product (banner, description, screenshots, modules, versions, dependencies, changelog,
  the branches it is on). A product is described by `sudoo-product.yaml` in each version branch of its repository
  ([Product manifest](docs/PRODUCT_MANIFEST.md); JSON Schema in `src/sudoo/products/schema/` and `docs/schemas/`);
  fields set by hand stay on top of the manifest. Each version branch is checked (`products/manifest_check.py`, also
  a command line); a version that failed its checks is kept out of production (`PRODUCTS_CHECKS_BLOCK_PRODUCTION`).
  Odoo versions map to branches by name (`PRODUCTS_BRANCH_PATTERN`); modules are linked by the panel or added as git
  submodules (`PRODUCTS_MODULE_WAY`, `PRODUCTS_MODULE_WAY_LOCKED`); a product can be limited to stages and branches.
  Adding or removing one on a branch rebuilds its instances after a backup ("Apply products"), and puts them back
  when a step fails.
- **Selling options** of a product on sale (Partner plan): a price per term (monthly, yearly, 2 years, lifetime, any
  of them), the update policy (customers stay on their version, or follow new ones) and options priced as a percent
  of the base price or a fixed amount; shown on the product's Sales card and sent to the store.
- **New commits in a product's repository** (a push, or polling) make the panel read and check it again and tell its
  editors; branches keep their version and show "new version available" until someone applies it.
- **Products defined by hand** are checked against what was entered (modules in the branch, versions, dependencies);
  a missing manifest is only a warning.
- **Product statuses**: draft, active and archived, and on the Partner plan the sales status (not for sale, on sale,
  paused), each change with who, when and why; the store is told of every sales change, and a product with running
  customer subscriptions is not archived (`PRODUCTS_ARCHIVE_NEEDS_NO_SUBSCRIPTIONS`). New permissions
  `products.manage` and `products.sell` (administrators).
- **Starter data**: templates of what a new instance's database starts with (Odoo's sample data, a language, the
  company, modules and records), made, checked and previewed on the **Starter data** page with no file to edit, in a
  two-pane editor. Each project's leads choose per stage and per branch whether people pick a template, must pick
  one, or always get one (mandatory and locked); the new instance dialog offers what the rule allows. Templates never
  write Odoo's system models. New permission `starter_data.manage` (administrators); settings `STARTER_DATA_*`.
- **Order approval chain**: a customer's order passes every finance layer (payment, terms), then every technical
  layer (team lead, tech lead); each layer approves or returns it with a reason, and the sold modules are installed,
  after a backup, only once the last layer approved. The layers and their members are set on the new Orders page.
  Members see only their own layers' orders, cut by the server to their part (finance never reads the modules,
  technical never reads the payment, and only for projects they can see). Two answers at the same moment decide once.
  Every step is in the order's history and the audit log.
- **Book a demo**: customers ask for a demo of a Solution in the client portal (or the store); the new Demos page
  books a free specialist within their working hours, in the panel's time zone, never twice at the same time. The
  customer gets a confirmation with the company's own name and logo, the booked time and a calendar file (.ics), and
  reminders; the specialist is told. A demo instance made from a Product waits for the Products feature behind one
  named hook.
- **Subscriptions**: each customer's subscription ends at the end of its last day in the panel's time zone. Its head
  gets reminders a week and half a week before, then every day; at the end the panel backs up first, then uninstalls
  the sold modules and/or pauses the instance. A timer that fires twice sends and ends once, and a retry never backs
  up twice. In the client portal the head sees a "subscription ended" page; the others a short notice.
- **Suggestions board** for the company's own people: submit ideas, vote, comment; leads set the status with a reply.
  Client accounts never see it.
- Selling needs the hub lease: without it, orders, bookings and subscriptions stay usable for
  `SALES_LEASE_GRACE_HOURS` (72), then read-only. Running instances are never affected.
- New settings (Settings, **Selling**): `SALES_LEASE_GRACE_HOURS`, `ORDERS_SEPARATE_APPROVERS`,
  `ORDERS_INSTALL_ON_APPROVAL`, `DEMO_MINUTES`, `DEMO_SLOT_MINUTES`, `DEMO_DAYS_AHEAD`, `DEMO_REMINDER_HOURS`,
  `DEMO_WORKING_HOURS`, `SUBSCRIPTION_REMINDER_DAYS`, `SUBSCRIPTION_DAILY_REMINDERS`, `SUBSCRIPTION_END_ACTION`,
  `SUBSCRIPTION_CHECK_MINUTES`, `SUGGESTIONS_ENABLED`; new permissions `orders.manage`, `demos.manage`,
  `subscriptions.manage`, `suggestions.manage` (super admins and administrators).
- New API under `/api/v1/sales`, `/orders`, `/demo-requests`, `/subscriptions`, `/suggestions`, `/company/brand`,
  and the client portal's `/client/subscriptions` and `/client/demo-requests` ([Panel API, Selling](docs/PANEL_API.md#16-selling)).
- E-mails `order_waiting`, `order_returned`, `demo_requested`, `demo_booked`, `demo_assigned`, `demo_reminder`,
  `demo_cancelled`, `subscription_ending`, `subscription_ended`, each in English and Arabic; a mailer may now send
  attachments.
- **Company heads** per project (at most `SALES_COMPANY_HEADS_MAX`, 2): they get the subscription e-mails and the
  "subscription ended" page; without one, the order's client account leads.
- **Renew and reactivate subscriptions**: renewing adds a term from the old end with no gap; reactivating within
  `SUBSCRIPTION_RETENTION_DAYS` (30) backs up first, then installs the sold modules again and starts the instance;
  later it is refused with the reason. Paid ones go through the approval layers as orders; staff can do them directly
  with a reason.
- **The store's orders**: a new API token scope `orders.write` that only enters orders, and `Idempotency-Key` on
  `POST /api/v1/orders` so a retried push never makes two orders.
- Dates in Arabic e-mails (selling and maintenance) use Arabic day and month names; `MAIL_ARABIC_DIGITS` writes
  Arabic-Indic digits (default: Western digits).
- People are chosen with a searchable picker (approval layers, demo specialists, suggestion leads, company heads).
- Guided tours and help for the new pages, in English and Arabic; the workflow guide
  [Selling](docs/manual/15-selling.md).
- **Selling and Products together**: an order can name a Product instead of listing modules (its modules for the
  branch's Odoo version are sold, and installing adds the Product to the branch first, then installs them after the
  backup); the new order form offers the company's active Products. Booking a demo can prepare a **demo instance**
  from the request's Product: a development instance of its newest version this panel runs, in the project of its
  repository (never an orphan), with its modules and its own starter data (else the sample data), deleted after
  `DEMO_INSTANCE_DAYS` (7); the Demos page links to it.
- **The hub's store** (contract v2): `POST /api/v1/orders` takes free trials (`finance.payment: "trial"`: no finance
  layer, straight to the technical ones, ending at the end of the last trial day, `finance.trial_days` or
  `SALES_TRIAL_DAYS`, 14), the priced options chosen (`finance.options`, kept with the subscription) and paid updates
  to a newer Product version (`kind: "update"`: finance, technical, then a backup, the newer code and the modules
  updated; the instance must run that Odoo version already). `project` may be the project's name. Every answer to a
  push has `panel_subscription` (and `subscription`), and the panel reports each pushed order's progress to the hub
  (`/api/v1/store/panel/orders/<id>/progress`, approved, installing, ready, cancelled), always with
  `panel_subscription`; a report the hub could not take is sent again by the selling timer.
- One menu for both: **Workspace** (Overview, Projects, Products, Starter data, New instance, Maintenance,
  Updates, Suggestions, Help) and **Selling** (Orders, Demos, Subscriptions). The selling workflow guide is now chapter 15 and
  the Administrator guide's sections are 35 Products, 36 Starter data, 37 Selling.

### Security

- **Customer repositories**: git may use only https and ssh, and every submodule address in `.gitmodules` (down to 8
  levels) is checked before it is fetched: a relative one stays on the parent's host, any other must resolve to
  public addresses only.
- **Client portal activity**: clients no longer see the audit detail of a project's entries, and other people's names
  show as "Team".
- **Odoo system parameters**: their keys are quoted in the SQL the panel writes, like their values.
- **Alert webhooks**: `https://` only (`http://` only for `localhost`), no user name or password in the address, and
  the host must resolve to public addresses unless listed in `NOTIFICATION_ALLOWED_HOSTS`.
- **Repository guard**: an XML data file over 20 MB fails the check without being read, and one that declares XML
  entities is not parsed (a warning).

### Upgrade notes

- **PyYAML** (`>=6.0,<7`) is now a dependency of the panel: it reads product manifests, with `safe_load` only
  ([Security](docs/SECURITY.md#6-checking-every-input)).

## [3.7.2] - 2026-11-28

### Fixed

- **Several backend processes starting on a new server** (`PANEL_WORKERS` > 1): when two of them used the panel's
  storage for the first time at the same moment, one could stop with "The panel's storage cannot be opened"
  (both added the same new column, or one was refused while the other switched the database to write-ahead
  logging). Creating, preparing and bringing the storage up to date is now done by one process at a time, so every
  shared decision (sign-in limits, jobs, one-time codes, nonces, port reservations, settings, invitations) holds
  from the first request.
- **The request limit with several backend processes**: a request whose time was read before it waited for the
  storage could bring back a minute another process had already left and start the count again from nothing,
  letting through more requests than the limit. The time is now read inside the one write that checks and counts.

## [3.7.1] - 2026-11-28

### Upgrade notes

- **At most 8 requests are worked on at once** (`MAX_CONCURRENT_REQUESTS`, 0 turns it off): the next ones wait up to
  `REQUEST_QUEUE_SECONDS` (10) and are then answered `503` "The panel is busy. Try again in a few seconds." with
  `Retry-After: 5`, nothing done. API clients should retry such answers after `Retry-After`.

### Added

- Load tests at scale: `perf/seed.py --users --projects`, and `perf/k6/scale.js` (baseline, spike and soak).
- **Several backend processes** (`PANEL_WORKERS`, `.env`, 1 by default): what decides correctness is shared by all
  of them (the panel's storage and lock files of the host): sign-in limits, jobs (a job started by one is seen,
  counted and serialised by all; the same request sent to two of them is one job), one-time codes, shell tickets,
  Connect-as links, GitHub sign-in flows, API nonces, port reservations, instance state, settings (a change in one
  is seen by the others within a second) and the locks around every check-then-change. One process at a time runs
  the background work, the gateway link and the live events, and another takes over when it stops; the others hand
  their live events to it.

### Fixed

- **The installer** (`sudoo-install.sh`, now built from the installer's latest commit): installing, uninstalling or
  changing the engine never runs at the same moment as the automatic update timer.
- **1,000 projects or instances**: the project list took 196 s and, for anyone but a super admin, the instance list
  never finished: each project and each access check looked at every instance again. Now one look per answer
  (0.4 s and 0.6 s). The status checks did the same every minute and kept an idle panel at 110 % processor (now
  15-25 %). Documents read again and again within one answer are read once.
- **A rush of requests no longer leaves the panel unusable**: it answers "busy, try again" and is back to normal
  seconds after the rush, instead of working for minutes on requests nobody waited for.
- **More than 500 instances**: the dashboard showed only the first 500; it now reads every page.
- **An instance or project page that fails to load** (busy, a server error, offline) says so with **Try again**,
  instead of "This page does not exist".
- **Requests at the same moment** (two tabs, a double click, a client that retries, a webhook sent twice, a
  background loop beside a request) no longer overwrite each other or do the work twice:
  - an instance's `.env` is written whole and moved into place (a request never reads it half written), and two
    changes to it at once (a lifetime and a job's branch, say) both stay, also with the CLI (a lock on its folder);
  - the same instance action or creation sent twice while the first one is waiting or running answers with that
    job instead of starting a second one (a second backup, a second instance named "-2");
  - the same GitHub delivery, or the same push sent by the GitHub App and a webhook, updates once; an update asked
    for twice at once (a push and polling) starts one job; a deleted branch reported twice archives once; a
    delivery that failed is handled when GitHub sends it again;
  - polling never fetches into an instance's checkout while a job works on it (the update job no longer fails on
    git's locks);
  - rebuilding staging, testing, starting or cancelling an upgrade checks for a running job where jobs are
    registered, so a request sent twice is refused instead of starting the work twice;
  - deleting a project while an instance of it is being created either waits for the creation (then refuses) or
    refuses the creation; no instance is left in a deleted project;
  - a plugin disabled while it is being updated stays disabled, and the watchdog no longer reports an update that is
    replacing a plugin's or a premium feature's files as files changed by hand;
  - a maintenance window someone chose while the default window was being applied is kept, and the hub's "failed"
    never ends an item that has just started running; two panel updates in a row no longer remove each other's
    request for the host's updater, which is now written whole;
  - a webhook's new signing secret is not put back by a change saved at the same moment, and a deleted notification
    channel does not come back;
  - a client action confirmed by its e-mail is never recorded as cancelled; the client limit of a project holds for
    clients added at the same moment; an access request's link confirms once, and one address gets one request;
  - a pusher gets one e-mail when two instances of the branch fail on the same commit; a commit is recorded once in
    a branch's history; an instance's kept state (paused, rolled back, ...) keeps every change and never comes back
    after the instance is deleted; a plugin switched on again while it was being switched off for failing stays on;
    one delivery thread sends alerts, in order; the GitHub App's webhook address and a new installation recorded at
    the same moment are both kept.
- **The command line and the panel never send a heartbeat at the same moment** (`sudoo.sh marketplace heartbeat`):
  a lock both take; what a heartbeat from the command line would start as a job (a hub command, the premium
  features' sync) is left to the panel's next heartbeat, so it never ends with the command.
- **Invitations at the same moment**: two administrators inviting one address make one invitation (the second
  answer is that invitation, `meta.existing`); two invitations whose addresses give the same user name, accepted at
  the same moment, both make an account (the second gets a free name, given in `meta.username`); an acceptance that
  cannot make the account keeps its invitation, so its link works again.
- **A re-enabled plugin, an accepted licence agreement and alerts** are the same in every worker process (no copy
  kept in memory for longer than a few seconds).

### Security

- **A session ended by an administrator stays ended**: a request of that session that was already running (sign out
  everywhere else, a second factor set up or removed, a new e-mail address, a password change) no longer gives it a
  fresh valid session, and a password change in flight no longer replaces a password an administrator has just reset:
  it answers 401.
- **Sign-in limits hold for guesses sent together**: a try is counted when it starts, not when its answer is known,
  so many wrong passwords or codes sent at the same moment are limited to the same 5 per 15 minutes as tries sent one
  by one (before, all of them were checked), also across worker processes. One-time codes and API nonces are used
  once whichever worker process gets them.
- **A second factor an administrator removed stays removed**, and a used authenticator code stays used, when the
  person changes their second factors at the same moment; two removals at once never leave an account that must
  have a second factor without one.
- **A sign-in with an old password no longer undoes a reset made at the same moment** (accounts with a hash of an
  earlier kind), and two accounts can no longer get the same e-mail address by being created or changed at once.

## [3.7.0] - 2026-11-28

### Upgrade notes

- **A wrong value in `.env` no longer stops the panel**: the setting takes its default and administrators see a
  banner naming it (never its value). Scripts that relied on the container failing to start must read
  `GET /api/v1/health` or `/healthz` (`degraded`) instead.
- **A plugin that cannot be loaded no longer stops the panel**: the built-in default of its group is used, and the
  plugin is shown as failed. A plugin that fails `PLUGIN_FAILURE_LIMIT` times in a row (5) is switched off until an
  administrator switches it on again.
- **`/healthz` tells more**: `ok`, `degraded` (the panel works around a problem), or `unavailable` with HTTP 503 when
  the panel's own storage cannot be read; Docker then marks `sudoo-panel` unhealthy.

### Added

- **The panel stays up when something fails** (docs/ADMIN_GUIDE.md, "When something fails"): every plugin load and
  every call into a plugin from outside the panel is guarded; a failing plugin is shown with its error (without
  secrets), written to the audit log, and replaced by its group's built-in default (the panel's own sign-in and
  storage, the default mailer, rate limiter and exposure), or just that feature is turned off (an Enterprise add-on
  source, one update trigger). A second factor whose plugin failed is still asked for, so nobody gets in without it.
- **Banner "Something is wrong with the panel"** for administrators (EN and AR), with **Switch on again** for
  plugins switched off after failing, and `GET /api/v1/health`, `POST /api/v1/health/plugins/<group>/<name>/enable`.
- **Error screen in the web app** (EN and AR) instead of a blank page when a page fails to draw.
- **Settings** `PLUGIN_FAILURE_LIMIT` (5), `BACKGROUND_RESTART_SECONDS` (5), `BACKGROUND_RESTART_MAX_SECONDS` (300),
  `BACKGROUND_QUEUE_MAX` (10000) and `JOB_COMMAND_MAX_HOURS` (24), changeable on the Settings page (Advanced).

### Changed

- **Start-up never fails on one part**: each start-up step (exposure, session key, update-trigger webhooks, the
  premium packages, background work, live events) is guarded; Docker, the database, the mail server or the hub being
  down at start only delays the work that needs them.
- **Background loops run under supervision**: one that raises is started again after a pause that doubles up to
  `BACKGROUND_RESTART_MAX_SECONDS`; the others never notice. A failing settings listener no longer breaks saving
  settings.
- **Bounded**: a job's command without its own time limit stops after `JOB_COMMAND_MAX_HOURS`; alerts and
  notifications waiting for delivery are capped by `BACKGROUND_QUEUE_MAX`; the list of problems is capped.
- **Unexpected errors in a request** answer with a `request_id` outside the API too, and the server's log carries it.

### Fixed

- **A list that cannot be loaded says so**: when the panel cannot be reached or answers with an error, the instances,
  projects, accounts, backups and audit log pages show "This could not be loaded" with **Try again**, instead of an
  empty list ("No projects yet") that looked as if the data were gone. A failed session check no longer sends a
  signed-in person to the sign-in page.
- **One press, one request**: a double click on a button (for example **Create** on the new instance page or in a new
  account) sends its request once; a button that shows it is busy can no longer be pressed meanwhile (before, a second
  click on **Create** could start a second instance with a "-2" name).
- **Phone width**: the segmented filters (instance views, account tabs) scroll inside their rail instead of widening the
  whole page past the screen at 375 px.
- **Avatars** keep an emoji or another character outside the Basic Multilingual Plane whole instead of showing a broken
  character.
- **Server figures before the first measurement** show "Measuring" instead of "NaN B free" and "— of —".
- **Names with < or >** are refused with a message that says so, instead of "at most 60 characters"; the name fields
  stop at 60 characters as the server does.
- **A deletion asked for while the instance's creation was running** ends as done when that creation failed and was
  cleaned up, instead of failing with a backup error that suggested the instance was still there.
- **Plugins built with the plugin SDK load**: they are created with the `PluginContext` the SDK defines (settings
  from the manifest, storage, secrets and mail by permission, a data folder) and their `on_enable` hook runs, instead
  of failing with "'Settings' object has no attribute 'settings'". Built-in and earlier plugins still get the settings.
  The panel also starts when the SDK itself cannot be imported.

## [3.6.0] - 2026-11-27

### Upgrade notes

- **Disabling or enabling an account needs a reason** (up to 300 characters): scripts calling
  `POST /users/<name>/disable` or `POST /users/<name>/enable` must send `reason`. The reason is kept in the audit log.
- **Disabled accounts are new**: a disabled account cannot sign in, its sessions end at once and its API tokens are
  refused; its data stays and **Enable** brings it back. A push from a disabled person's linked GitHub account creates no
  instance.
- **Capacity limits are checked again when a queued creation runs, and when a paused instance is restarted.** A
  restart or a queued creation that used to get through above the total or per-person limit is now refused with the
  usual limit message.
- **Super admin checks ignore disabled accounts**: a disabled super admin no longer counts as "the last super admin",
  and password sign-in rules count only active ones.
- **Log scrubbing hides more**: `scheme://user:pass@host` and `key=value` / `key: value` forms are masked, and the rest
  of a line is masked when a value cannot be bounded. Logs may show more `***` than before.
- **Access requests are off by default** (`ACCESS_REQUEST_DOMAINS` empty). Nothing changes until you set it.
- **The AI explanation of failed builds is off by default** and needs an administrator's settings plus a per-project
  opt-in.
- **Tours** start for each person once; `TOURS_ENABLED=false` turns them off for everyone.
- **GitHub commit statuses** for failed builds now name the recognised cause ("Modules: ...") when there is one.

### Added

- A short first-visit tour of the panel's sidebar (Projects, New instance, Backups, Help), in English and Arabic. Each
  step links to its manual page in this panel's Help. What a person has seen is kept on their account on the server
  (`tours` in `GET /session` and `PATCH /account`), so it follows them to every browser. The Account page has a tips
  switch and "Restart all tours"; Help has "Show the tour again" (on a narrow screen it explains why it cannot start).
  The new `TOURS_ENABLED` setting (live) turns the tours off for everyone. Skip, Back and Esc work.
- Page tours for Projects and Backups, in English and Arabic: each starts by itself only after the first-visit tour has
  been seen, outlines the item it points at in plum, and never clicks anything. A "?" button (Take the tour) in the page
  header plays it again and is hidden when `TOURS_ENABLED` is off; on a page with nothing to show it says so. Progress
  is kept by tour id on the server, like the first-visit tour.
- A page tour for the Audit log (filters, export, the rows), in English and Arabic, with the same "?" button. A tour's
  pointer outline now also shows on buttons that hide their own outline.
- Page tours for All instances (New instance, the first instance card) and Settings (the tabs, the first group of
  settings), in English and Arabic. The Audit log tour now links to the audit log section of the User Manual. Only pages
  the person can use have a tour.
- Page tours for Plugins (the tabs, a plugin card) and Accounts (the invite button, the first account row), in English
  and Arabic, with the same "?" button. Only people who can use the page get the tour.
- Page tours for API tokens (the New token button, the first token), E-mail templates (the list, the text), GitHub
  access (the App, the deploy keys) and Maintenance (the first planned change), in English and Arabic, with the same "?"
  button. The Accounts tour no longer says a row can be opened to change it; it points at the row's menu.
- A page tour for New instance (where the code comes from, the stage, the Create button), in English and Arabic, with
  the same "?" button. It never presses Create.
- A page tour for an instance's own page (its name and status, the more-actions menu, the tabs), in English and Arabic,
  with the same "?" button in the header. It is not shown when the instance is embedded in another page.
- All instances remembers the status filter and the stage you chose, in this browser, and shows them as you left them. A
  value the page no longer offers is ignored, and a browser that refuses storage just starts from "All". The choice is
  kept per browser, not per account, so people who share a browser share it; it is only one of a fixed set of words (for
  example `paused`, `staging`), never a name or other personal data, and signing out does not clear it.

### Documentation

- Step by step workflow guides in English and Arabic (`docs/manual/`), with screenshots from the demo.
- User manual: the first-run setup page has eight steps, not two; the certificate "Expires soon" window follows `ALERT_CERTIFICATE_DAYS`; production updates are always backed up first; maintenance backs up first only for Odoo image updates; the client portal is a Business plan feature.
- **The panel's own question dialog:** `useConfirm()` (`web/src/components/app/confirm.tsx`) replaces the browser's
  `confirm()` everywhere (deleting or disabling an account, revoking an invitation, token, backup or GitHub link,
  removing a submodule, changing your own role). It is the panel's dialog, so it follows the theme and the language and
  takes keyboard focus. A test (`web/src/no-native-dialogs.test.ts`) fails when a file in `web/src` calls the browser's
  `confirm`, `alert` or `prompt`.
- **Reason for disabling and enabling an account (Task 53, cross-cut 34):** both calls now need a short reason (up to 300
  characters), kept in the audit log and shown as `disabled_reason`. The access-request list also reports how many
  requests still wait for e-mail confirmation (`meta.awaiting_confirmation`, a count only).
- **Optional AI explanation of failed builds (Task 18c):** off by default. With an administrator's settings (a
  separate `EXPLAIN_ALLOWED_DESTINATIONS` list of public `host:port` entries, a model and a vaulted key) and a
  per-project opt-in, a person who can read the branch's logs can press "Explain with AI" on a failed build, see the
  exact scrubbed excerpt and fixed instruction that would be sent, and confirm (single use, five minutes, rechecked
  at confirm). One request at a time, hourly per-person and per-project request limits (not a cost cap), a total
  deadline and size cap, no redirects, the checked address pinned. The answer is plain text, labelled as model-written,
  and not stored. Scrubbing is best effort and cannot guarantee that no secret is included; a model can be wrong or
  misled by log text. Servers on a private network are not supported. The notification sender now shares one tested
  exchange function with it.
- **The failed-build commit status names the cause (Task 18b):** when a failed build's cause was recognised, the
  commit status on GitHub reads "<step category>: <cause title>" (a fixed word such as Modules or Database, never the step's own title, which can hold names; cut at 140 characters) and still links to the
  branch in the panel; otherwise it keeps the build's result text. It uses the Commit statuses permission the panel
  already asks for; nothing new is requested from GitHub. Check-run annotations are not part of this change.
- **Failed builds name a recognised cause (Task 18a):** `core/failure_rules.py` adds nine rules (module with unmet
  dependencies, XML parse error, missing external id, Python syntax error, pip package not found, pip conflict,
  missing Python library, port in use, access rights file) on top of the existing hints. "Why it failed" gets a
  `rule` (id, title, explanation, fix and what the log named: module, file, line, package or port) when one
  matches, shown as a card in English and Arabic with the matching line of the error details marked (its number is a
  line of the shown excerpt, not of the file or the log); the e-mail to the person who pushed and the
  build-failed notification (every channel) carry the title and fix (the e-mail in English only). Entries without a rule, and logs no rule matches, show exactly what they showed before.
  Matching reads only the cleaned lines of the failed step, so what a rule captures was already masked. Nothing
  leaves the server and nothing is sent to GitHub: the commit status and any AI step are later, separate changes.
- **Second factor column and warning (Task 34d):** `GET /users` shows `second_factor_required` per account
  (`REQUIRE_SECOND_FACTOR`, which already applies to super admins and administrators by default). The Accounts page marks an
  active account that must have a second factor and has none ("Required, not set up") and says how many there are. The
  setting's text now says it applies to super admins and administrators. The Second factor and Last sign-in columns and
  invite/revoke in the lists were already there.

- **Disabled accounts (Task 34c):** an administrator can disable an account (Accounts, the account's menu, **Disable**;
  `POST /users/<name>/disable`, `POST /users/<name>/enable`, permission `accounts.manage`). A disabled account cannot sign
  in (password, e-mail code or GitHub), its sessions end at once, and the API tokens it owns are refused. Its data, role
  and projects stay, and **Enable** brings it back. Nobody disables their own account, and the last active super admin
  cannot be disabled. A disabled account is also skipped when a waiting capacity request or a charged action would run
  as it. Every change is in the audit log. The Accounts page now has tabs: Pending approval, Active, Invited, Disabled.
- **Access requests (Task 34c):** with `ACCESS_REQUEST_DOMAINS` set (comma separated; empty, the default, is off), a person
  with an address in those domains can ask for an account at `/request-access`. They confirm the address from an e-mailed
  link, then the request waits under Accounts, Pending approval, and administrators with an e-mail address are told.
  An administrator approves it with a role (the person receives a normal invitation and chooses their own password;
  only a super admin approves super admin) or rejects it with a reason that stays in the list. The form answers the same
  way for every address, so it does not reveal which domains are allowed or which accounts exist; no e-mail is sent for
  a domain that is not allowed, an address that has an account, an invitation or an open request, or after 3 requests
  for one address (10 for one client address) in an hour. New routes: `POST /access-requests`,
  `POST /access-requests/confirm` (public), `GET /access-requests`, `POST /access-requests/<id>/approve`, `.../reject`
  (`accounts.manage`).

## [3.5.0] - 2026-11-25

### Upgrade notes

- **Instances already past their delete date are stopped, not deleted.** The first expiry pass after the upgrade
  (about 10 minutes after the panel starts) stops every development and staging instance whose lifetime
  (`DELETE_AFTER_DAYS`, `STAGING_DELETE_AFTER_DAYS` or the project's lifetime) is over, keeps all its data, and e-mails
  the people who look after it. It is deleted, backup first, `EXPIRY_GRACE_DAYS` later (7 days by default; Settings,
  **Instance lifetime**; 0 keeps the earlier behaviour of deleting at once). The grace period starts at the upgrade,
  not at the old delete date. Production instances are never affected.
- **To keep a stopped instance**, extend it: **Extend** on the home page's Expiring soon card, the instance list's
  quick actions (Stopped tab) or the instance's Settings tab, or `PATCH /instances/<name>` with a later
  `delete_after_days`. Only people with the new permission `instances.extend_unlimited` (the Admin role and super
  admins) can extend a stopped instance; extending it starts it again. Others may extend a running instance by at most
  `EXPIRY_EXTEND_MAX_DAYS` (30) days, `EXPIRY_EXTEND_MAX_COUNT` (1) times, and never to "keep".
- **Warning e-mails**: people who look after an instance now get an e-mail `EXPIRY_WARNING_DAYS` (3) days before its
  end date and one when it is stopped. Each person can turn them off on the account page.
- **API tokens no longer get the production access pass** (`POST /instances/<name>/open-link` answers 403 for a
  token): scripts that opened production through the pass must use a signed-in session.
- **GitHub read permission gives Viewer in new projects** (`GITHUB_READ_ROLE`, `viewer`); existing projects keep
  Tester until a project Admin switches them.
- **Repository guard rules** written earlier show as changed in the next preview and are tightened when applied
  (`sudoo-checks` must come from GitHub Actions).
- **Kubernetes join tokens** live at most 24 hours: a larger `KUBERNETES_JOIN_TOKEN_MINUTES` is clamped to 1440.
- **Start-up migration**: documents left in the old `access_requests` collection are moved to `role_requests` and
  `client_access_requests` (a copy stays in `access_requests_backup` until the next start-up).
- **Sign-in codes by e-mail** are capped per account (`EMAIL_CODE_SENDS_PER_HOUR_PER_ACCOUNT`, 10 per hour).

### Added

- **Running instances per person (Task 34a):** `MAX_RUNNING_NON_PRODUCTION_PER_USER` (0: off) limits the non-production
  instances one person runs or starts at once; an administrator can set another number for a person (`running_limit`
  on the account). Production instances are never refused by it or by `MAX_RUNNING_INSTANCES`, and the home page says
  "including N production". `GET /instance-quota` reports the running figures and New instance shows "n of m".
- **Capacity queue (Task 34b):** with `CAPACITY_QUEUE` on (off by default), a creation or start that a running-instances
  limit would refuse waits in a line and starts by itself, in queue order, when there is room (answer 202 and
  `/capacity-queue/<id>`). A person sees and cancels their own waiting requests; the new permission `capacity.manage`
  (administrators) sees all, cancels any and moves one to the front. Production is never queued; memory and disk refusals
  and upgrade tests are refused at once as before. A waiting item whose person is at their own limit does not hold up
  the others. A request is checked again when it starts: a deleted or disabled account, or one whose rights no longer allow
  it, is dropped. The home page has a "Waiting for capacity" card (your own requests, everyone's with `capacity.manage`)
  with Cancel and Move to front.
- **Home page: Expiring soon (Task 33, step 2):** three figures (expiring soon, stopped and waiting for deletion,
  failed), a card of the instances that end soonest with an Extend menu (the extensions the administrator offers, or
  any number of days; the API applies the same limits), a **With end date** filter on the instance list (nearest end first), and a Recent
  activity list. New settings `EXPIRY_CARD_DAYS` and `EXPIRY_CARD_ROWS`. The instance now reports `expired_at` and
  `deletes_at`. The account language text no longer says e-mails are English only.
- **Instance list tabs and quick actions (Task 33, step 3):** tabs Current, Failed, Stopped, Deleted and All; the
  Deleted tab remembers who deleted an instance (or that its lifetime ended) and when, for the new setting
  `DELETED_HISTORY_DAYS` (90; 0 keeps nothing), from the new `GET /deleted-instances`. Each card shows how long the
  build took (`built_seconds` on the instance) and the actions the person may do: Errors, Extend and Delete.
- **Engine counts in the marketplace heartbeat:** `engine_available` (`docker` or `docker+kubernetes`),
  `instances_docker`, `instances_kubernetes` and `nodes_kubernetes`. Numbers only: no names, addresses or anything
  personal. Panels that do not send them keep working; the hub accepts older panels. See the marketplace guide.
- **Server fingerprint in the marketplace registration and heartbeat:** `server_fingerprint`, a SHA-256 over the machine
  id and the primary MAC address without the installation key, so the hub can recognize a server after a reinstall.
  Left out when neither can be read; `hardware_fingerprint` is unchanged. See the marketplace guide.
- **"Changes to `.github/` need review"** (`PROJECT_GUARD_PROTECT_GITHUB_DIR`, on by default for production, optional
  per project): the checks' pull request adds a CODEOWNERS entry for `.github/` (the project's GitHub teams or people,
  or the owner of a personal repository) and the production rule asks for a code-owner review. The remaining risk is
  described in the security notes.
- **A per-account limit on sign-in codes by e-mail** (security review finding F-06): `EMAIL_CODE_SENDS_PER_HOUR_PER_ACCOUNT`
  (10 by default, an admin setting) caps the codes one account is sent per hour from all addresses together; over it
  nothing is sent and the page answers the same. Rate limits for sign-in failures and codes now count an IPv6 address
  as its /64. Wrong tries per account are not capped (as decided); the per-code and per-address limits stay.
- **A standing alert while the country database is missing or old** (security review finding F-05): with the access rules
  on, administrators see it in the panel's alerts until a database newer than `ACCESS_RULES_GEO_MAX_AGE_DAYS` days
  (new setting, 45 by default) is in place. The default of `ACCESS_RULES_GEO_MISSING` (`open`) is unchanged.
- **Instance lifetime, step 1 (Task 33):** an instance whose lifetime ends is stopped first and deleted
  `EXPIRY_GRACE_DAYS` later (default 7; 0 keeps the old immediate deletion). People who look after it get a warning
  e-mail `EXPIRY_WARNING_DAYS` before (once for each expiry date) and an e-mail when it is stopped, in English or
  Arabic; each person can turn them off on the account page (not an administrator who made the instance). New
  permission `instances.extend_unlimited` (Admin role and super admins): without it an extension adds at most
  `EXPIRY_EXTEND_MAX_DAYS` days, `EXPIRY_EXTEND_MAX_COUNT` times, never "keep", and never to a stopped instance;
  extending a stopped instance starts it again when the server can run one more. Settings: new "Instance lifetime"
  group; the lifetime settings are now called "default lifetime".

### Fixed

- **Menu buttons announce their menu**: `aria-haspopup` and `aria-expanded` are on the button a menu opens from, not on
  the `<span>` around it (which may not carry them).
- **Demo (demo.sudoo.sh): a robots.txt and readable faint text in callouts**: the demo build now ships `robots.txt`
  (the SPA fallback used to answer `/robots.txt` with the app's page), and faint text inside a callout uses the muted
  grey, as the faint one is under 4.5:1 on the callout's background.
- **A join token never lives longer than 24 hours** (security review finding F-08, panel side): the panel clamps
  `KUBERNETES_JOIN_TOKEN_MINUTES` to 1440 minutes when it makes the token. The installer caps it too, with a
  sweep that deletes longer-lived tokens (sudoo-installer).
- **Topology sharing is withdrawn when the marketplace is switched off** (security review finding F-09): the pseudonym key
  is forgotten at once, whatever `MARKETPLACE` says, so ids sent later cannot be matched with the earlier snapshot. The
  hub is not contacted while the marketplace is off; the delete request is sent the next time it is on.
- **Temporary access and client access requests no longer share storage**: both features wrote to the collection
  `access_requests`, so a client request's cleanup could delete approved temporary-access grants, and temporary access
  failed with an error while any client request existed. Temporary access now uses `role_requests` and the client
  portal `client_access_requests`. At start-up the panel moves what is left in the old collection to the right one by the
  shape of each document (safe to repeat, logged, nothing is overwritten, a document that fits neither stays in
  `access_requests`), and keeps a copy of the old collection in `access_requests_backup` until the next start-up.
- **The required check now comes from GitHub Actions only** (security review finding F-02): the repository guard's
  branch rules ask for `sudoo-checks` from GitHub Actions (`integration_id` 15368; classic protection: `app_id`), so a
  status posted under that name by another app or by anyone with write access no longer satisfies them. The panel's
  result reader ignores a `sudoo-checks` run or status that does not come from GitHub Actions. Rules written earlier
  show as changed in the next preview and are updated when applied (this only tightens them).

### Changed

- **Demo (demo.sudoo.sh) loads fast on phones**: its page draws a first screen of its own at once (EN/AR, light/dark)
  and starts the app behind it (`web/demo/start.js`); the app's stylesheet no longer holds up the first paint, the
  frame's banners are answered before the first render (no page jump), the demo's e-mail templates load on first use,
  and the first render is time-sliced. Lighthouse mobile 39 to about 85.
- **Charts are created when they come near the viewport** (`web/src/lib/seen.ts`), and the dashboard draws new
  figures at low priority: less work while a page loads, in the panel and the demo.
- **The repository guard's GitHub tokens are limited to the project's repository** (security review finding F-07): each
  installation token the guard asks for names the one repository it is used on, so it cannot touch the installation's
  other repositories. No setting; nothing changes for the person using the panel.
- **GitHub's read permission gives Viewer, not Tester, in new projects** (security review finding F-04): read is what
  everyone has on a public repository, and Tester can open Odoo on staging and development with Connect. The new setting
  `GITHUB_READ_ROLE` (`viewer` by default, or `tester`) sets it for projects made from now on. Projects made earlier
  keep Tester until a project Admin switches them in **Access from GitHub** on the project's Access tab, so nobody
  gains or loses access by the upgrade. Triage still gives Tester.
- **An API token can no longer get the production access pass** (security review finding F-03): `POST /instances/<name>/open-link`
  answers 403 for a token, and a token never gets a pass in Connect as either. A pass lets its holder past the country and
  address rules, which are there to limit stolen credentials. Scripts that used a token to open a production instance
  through the pass must use a signed-in session for it.
- **Formatting setup for the web app:** Prettier for `web/` (`.prettierrc.json`, `npm run format`, `npm run format:check`), a
  pre-commit hook, and the two-space rule for TypeScript and SCSS in `.editorconfig`. No behaviour change.

## [3.4.1] - 2026-11-24

### Added

- **E-mail from Kubernetes (beta) instances, as an admin setting**: `KUBERNETES_MAIL_EGRESS` (off, production or all;
  off by default, changed in the panel and audited) lets the Odoo pods of an instance connect to the panel's
  outgoing mail server, on its SMTP port only. Everything else stays blocked by the default-deny policies. The
  server's addresses are looked up each time the instance is applied. See the Kubernetes engine guide.
- **A warning in the log while `ODOO_ADMIN_PASSWORD` is still `admin`**: at startup the panel warns that new
  instances would get the well-known Odoo login. The installer already sets a random password, so this concerns
  setups made by hand (Compose or source). Nothing else changes.
- **The same warning inside the panel**: while `ODOO_ADMIN_PASSWORD` is still `admin`, admins see a standing alert
  in the bell (with a link to the setting for those who may change it), and the Settings page shows a notice with a
  link to the field. The alert goes away by itself once the password is changed. Only that the password is the
  default is sent to the browser, never the password itself.

- **Arabic names for every step the panel shows in a job**: the job drawer, the page of an instance being created,
  the page visitors see while an instance updates (and the address it polls, when the visitor prefers Arabic) and the
  demo now show Arabic for the steps and jobs that were still English (importing a database,
  running the tests, moving to another engine, premium features, maintenance, automatic builds and more). Names,
  branches and versions stay left to right. The jobs and the English pages are unchanged. A test reads the server's
  source and fails when a step or job title has no Arabic.

### Fixed

- **Cancelling an Odoo upgrade no longer restores over changes it could not save.** If the backup of the current
  state fails, the cancel stops and leaves the instance as it is (audited; admins get the usual "job failed" alert),
  instead of putting the earlier copy back and losing what was written since the upgrade. The automatic rollback
  after a promoted upgrade tries again at most every 15 minutes.

### Installer

- **Planned panel updates install themselves**: when a maintenance window asks for a new panel version, the server's
  installer picks the request up and updates the panel in the chosen window (checked every 5 minutes, with retries).
  Turn it off with `--no-auto-update`.
- **`--require-signatures`**: stop unless every installer and image has a checked signature (opt-in).
- **k3s is checked before it is installed**: the k3s binary is compared with its published SHA-256, downloads use
  HTTPS from an allow-list of hosts only, and a failed check changes nothing on the server.

## [3.4.0] - 2026-11-23

### Added (beta)

- **Kubernetes engine (beta)**: instances can run on k3s, even on a single server, next to Docker (still the
  default). Each instance gets its own namespace with Pod Security `restricted`, network policies that let Odoo reach
  only its own database, quotas, its own volumes and Secrets; the panel reaches the cluster with a ServiceAccount
  limited to its own namespaces (checked by an admission policy) instead of the Docker socket. Backups, restores,
  the Shell and Logs tabs, pausing and waking work as with Docker, and **Move to another engine** moves an instance
  between Docker and Kubernetes with a backup and a restore. Settings, **Kubernetes (beta)** lists the cluster's nodes
  and, with several servers, **Add a node** shows the `k3s agent` command with a join token, once.
  `sudo sudoo-install engine kubernetes` installs a hardened k3s and the panel's access (the installer carries the
  k3s preparation script, `k3s-prepare.sh`). Off until `KUBERNETES_ENGINE_BETA=true`;
  see [Kubernetes engine](docs/KUBERNETES_ENGINE.md).

### Upgrading

- **Projects keep their access.** Projects made before this version keep the earlier access model (the panel role
  limited by the project's grant, the same in every stage) until an admin switches them on their Access tab, so
  nobody gains or loses access by the upgrade. **Switch to project roles** first shows, person by person, the role
  each gets and the rights that change, and keeps everyone's role with a grant on the project where the default would
  differ. Projects made after the upgrade use project roles (`PROJECT_ACCESS_MODEL`).
- Connecting to an instance's Odoo (connect-as) now needs its own permission, `instances.connect`; the panel roles
  that could see Odoo passwords keep it. Accounts made for members of `GITHUB_SIGN_IN_ORGS` now get the new panel role
  **Member** by default (`GITHUB_SIGN_IN_ROLE`).

### Fixed

- **The Terminal always says it is Sudoo.sh**: a terminal narrower than the banner shows "SUDOO.SH" on one line
  above the welcome, and a terminal whose size is not known yet (the browser has not sent it) gets the full banner
  instead of none.

### Added

- **A build opens its commit on GitHub**: press a build's card on a project's **Builds** tab, or in a branch's
  **History**, and the commit it was built from opens on GitHub in a new tab
  (`https://github.com/<owner>/<repository>/commit/<hash>`). Pointing at the card underlines its subject and shows an
  external-link mark. The buttons on the card keep doing only what they say: the short hash copies the whole hash,
  **Open Odoo** opens the instance, the reason a build failed opens the branch's history, **View steps** its job. A
  repository that is not on GitHub gets no commit link (the Builds card then opens the branch's history, as before).

- **The commit an instance runs, in its header**: next to the branch, the short hash (seven characters) of the commit
  its current build runs. Press it to copy the whole hash; its arrow opens the commit on GitHub in a new tab.
- **Sign in with GitHub, or with a code by e-mail.** The sign-in page offers **Continue with GitHub** (through the
  panel's own GitHub App: web flow with `state` and PKCE, the person's token revoked at once and never stored) and
  **Send me a code** (a 6-digit code by e-mail, no password), next to the password. Who may sign in with GitHub:
  people with an account or invitation that names their GitHub user name or their verified primary GitHub address
  (linked at the first sign-in), and optionally members of the organisations in `GITHUB_SIGN_IN_ORGS`, with the
  role `GITHUB_SIGN_IN_ROLE`. Administrators choose each account's ways to sign in (Password, E-mail code, GitHub)
  on the **Accounts** page; the defaults are `SIGN_IN_METHODS` (`password,github`) and, for client accounts,
  `CLIENT_SIGN_IN_METHODS` (`email_code`). At least one super admin always keeps a password. `REQUIRE_SECOND_FACTOR`
  still applies after GitHub; `GITHUB_SIGN_IN_SKIPS_SECOND_FACTOR` (off) may accept GitHub's own 2FA instead. People
  link and unlink GitHub on **My account**; every sign-in, link and unlink is audited and the sign-in e-mail names
  the way used. New Apps get the `/login/github` callback URL and **Email addresses** and **Members** read access
  from the manifest; an App connected before needs the callback URL added once on GitHub (Admin guide).
- **Project access from GitHub repository permissions** (`GITHUB_ACCESS_FROM_REPOSITORIES`, on with GitHub sign-in):
  for a linked person, admin on the repository gives admin in the project, maintain maintainer, write developer,
  triage or read view, none hides it. Read with the App's installation token at each sign-in and every
  `GITHUB_ACCESS_CHECK_MINUTES` (15); a grant to the person still wins; administrators are not limited. The
  project's **Access** tab lists each linked person's GitHub permission and level.
- **A setup wizard on the first-run page**: eight steps with the progress at the top, Back and Next: welcome and the
  licence agreement, the server check (memory, processors, disk, system, virtualisation, ports 80 and 443, measured
  again on demand) with the engine, the address (Direct, Proxy or Tunnel; the server's address, your own name or a
  sudoo.cloud name), e-mail with a test (optional), GitHub (optional), your Sudoo.sh account (optional), the first
  super admin, and a summary with **Open the panel**. Each step is kept as a draft on the server, so the setup can be
  left and resumed from any browser with the setup code; nothing is applied before the final confirm. English and
  Arabic, light and dark, with a step slide and check marks. The installer prints a setup link that carries the code.
- **The engine, chosen by need**: Docker or Kubernetes (k3s, beta: easier to grow to more servers, stronger isolation
  between clients and teams; neither is high availability, which needs three servers and replicated storage). The
  server's figures are only a minimum check (k3s's own 2 cores and 2 GB plus room for Odoo, shown as to be measured
  until real figures replace them); three questions decide (more servers later, stronger separation between clients
  or teams, one person or a team), and Docker stays pre-selected while Kubernetes is beta. The engine is changed on the
  server (`sudo sudoo-install engine kubernetes`); the setup page shows that command instead of doing it. New
  settings `ENGINE`, `ENGINE_WANTED` and `ENGINE_K8S_DEFAULT`.
- **Install codes**: a one-time code from your Sudoo.sh account (`--code`) pre-fills the link to the account, the
  company label, the engine, the time zone and the language; the setup page shows them to check and uses the link
  code once at the confirm.
- **Windows servers**: an assessment and a proposed approach (a Hyper-V Ubuntu VM or WSL 2, then the normal
  installer inside); planned, not supported yet ([docs/WINDOWS.md](docs/WINDOWS.md)).
- **Share the topology with Sudoo.sh (opt-in)**: with `SHARE_TOPOLOGY_WITH_SUDOO` on (off by default, needs
  `MARKETPLACE`), the panel sends a signed snapshot every `TOPOLOGY_INTERVAL_SECONDS` (30) for Sudoo.sh staff's live
  infrastructure diagram: servers, the panel's parts, each instance's gateway, Odoo and PostgreSQL with replicas,
  health, CPU and memory, and the request and error rates between them (contract `sudoo.topology/v1`, at most
  256 KiB). Ids are pseudonyms; real names only with `TOPOLOGY_INCLUDE_NAMES`; no customer data. Switching it off
  deletes what the hub kept. The figures come from an engine interface, so the Kubernetes engine can report
  namespaces, nodes and replicas in the same contract. The mail catcher now counts in the panel's own footprint.
  Settings page, **Support**; see docs/MARKETPLACE.md and docs/SECURITY.md.
- **Production access rules (beta)**, off until `ACCESS_RULES_BETA` is switched on: a production instance can let
  only visitors from chosen countries, from chosen IPv4/IPv6 addresses and ranges, or either, open its back office
  (the default; the public website and shop stay open) or its whole site, with exceptions for payment and webhook
  callbacks and paths or addresses of your own. The gateway applies them with the visitor address it already trusts
  in each exposure mode. Opening the instance from the panel (Open Odoo, Connect as) goes through a short signed
  pass that works from anywhere. A change is previewed first (does your own address still get in?), then confirmed
  with the instance's name and a one-time code by e-mail or authenticator app; it is audited and the other people
  who may change the rules are e-mailed. Visitors turned away get a calm 403 page in English or Arabic. Countries
  come from the DB-IP Lite database (CC BY 4.0), downloaded monthly; while it is missing, country rules fail open by
  default (`ACCESS_RULES_GEO_MISSING`). New settings: `ACCESS_RULES_*`. API:
  `/api/v1/instances/<name>/access-rules` (with `/preview` and `/code`) and `/api/v1/instances/<name>/open-link`.
- **Status pages redesigned**: "Starting up", "Update in progress", "Upgrading", "Switched off" and the others have an
  animated illustration each, follow the visitor's language (English or Arabic) and light or dark setting, and show
  the running job's current step, progress and an estimated time left, from a small public status address
  (`/__sudoo/status`: state and step only, rate-limited). API clients get the same 503 with `Retry-After` as before.
- The job drawer and an instance's header show a job under way more clearly: the current step highlighted, which step
  of how many, the progress bar and text, and the time it has run. Jobs carry `expected_steps`.
- **Maintenance windows**: when Sudoo.sh plans work that needs a restart or a short downtime (an update to a new panel
  version, new Odoo images, a restart, other work on the server), the panel shows a banner and a **Maintenance** page
  with the reason and the duration, and super admins and admins choose when it runs: tonight, this weekend, the
  default window or another time before its deadline. Nobody chose: the default maintenance window applies
  (`MAINTENANCE_DEFAULT_WINDOW`, 01:00-05:00 every day). Reminders by e-mail (24 and 1 hours before), a
  **Scheduled maintenance** page for visitors during it, and upcoming maintenance on public status pages. It runs
  through the usual jobs, one instance at a time, production last, after a backup, and checks that Odoo answers.
  Clients see the maintenance of their projects in the portal; a closed or locked project is skipped unless its client
  lets it run, and clients may choose the time when you allow it (`MAINTENANCE_CLIENT_CHOICE`). Items arrive only
  signed from the hub and must pass an allow-list; results go back to the hub, signed. New permission
  `maintenance.manage`, settings `MAINTENANCE_*`, e-mails `maintenance_planned`, `maintenance_reminder` and
  `maintenance_result` (English and Arabic).
- **Project roles per stage: Viewer, Tester, Developer, Maintainer, Admin.** Inside a project, a person's project role
  decides what they may do in production, staging and development: a Developer works freely in development, tests
  staging without its data and sees only production's status; a Maintainer also reads production's logs, connects to
  it, downloads its backups and restarts it, never its shell, database, restores or deletion; Admin does everything.
  Each project's Access tab shows the matrix, and its admins can change any cell. Panel roles keep the panel-wide
  rights; administrators have every right in every project; a new panel role, **Member**, has none by itself.
- **GitHub teams and repository permissions give project roles**: admin gives Admin, maintain Maintainer, write
  Developer, triage or read Tester; a GitHub team (`org/team`) can be given a role on the Access tab, its members read
  from GitHub with the App's token (Members: read). A role given to the person wins; otherwise the highest of GitHub,
  panel teams and GitHub teams.
- **Temporary access**: ask a project's admins for a higher role in one stage for a few hours, with a reason; they
  approve or refuse it by e-mail notice and on the Access tab; it ends by itself (`ACCESS_REQUESTS`,
  `ACCESS_REQUEST_MAX_HOURS`).
- **Access e-mails** when someone gets access to a project, when their role changes and when it ends, once per change
  and in the person's language (`ACCESS_EMAILS`); a regular **access review** to each project's admins
  (`ACCESS_REVIEW`, `ACCESS_REVIEW_DAYS`); a **Who can do what** list on the Access tab; refusals that say which role
  cannot do what, and where, and how to ask for temporary access.

- **Repository guard** (a project's Settings tab), off until a project Admin turns it on. **CI checks**: the panel
  opens a pull request (from its own branch `sudoo/repository-guard`, never a push to a branch people use) adding a
  GitHub Actions workflow (ruff or flake8, pylint-odoo, manifest, XML and CSV checks, and optionally the modules'
  tests in Odoo's official image with PostgreSQL; one run per Odoo series of the branch; every action pinned by
  commit), a pre-commit configuration with the same hooks, and `docs/CHECKS.md`; choose the checks and a strictness,
  preview the files, and turning a check off opens a pull request that updates or removes them. The pull request's
  link and state are shown. **Results**: each build in Builds and History gets a **Checks** badge, and the
  pre-promotion checklist a **CI checks** item that can stop a promotion while checks fail (off by default).
  **Branch rules**: rulesets (classic branch protection as the fallback) for production and staging: a pull request
  with N approvals, the checks passing, no force-push or deletion, optionally a linear history and signed commits,
  and who may push or merge to production (GitHub's Admin and Maintain roles, or named teams and people), shown as
  current against new before they are applied, with the repository's name typed for production; **Turn off** removes
  only the rules the panel made. GitHub's plan limits are explained. The extra GitHub App permissions are listed
  with links to grant them, and **Connect GitHub** can ask for them up front (**Also allow the repository guard**).
  API: `/api/v1/projects/<id>/guard`. Its defaults are panel settings, each overridable per project:
  `PROJECT_GUARD_CHECKS`, `PROJECT_GUARD_STRICTNESS`, `PROJECT_GUARD_PRODUCTION_APPROVALS`,
  `PROJECT_GUARD_STAGING_APPROVALS`, `PROJECT_GUARD_LINEAR_HISTORY`, `PROJECT_GUARD_SIGNED_COMMITS`,
  `PROJECT_GUARD_PUSHERS` and `PROJECT_GUARD_BLOCKS_PROMOTION`.
- **Client portal, with a switch the client owns**: a new **Client** role for your clients, invited by e-mail to one
  or more projects. A client sees only its projects (branches, each instance's status and **Open Odoo**, its backups
  when given, its activity log), at the panel's address or at a portal address of its own (`PORTAL_DOMAIN`, served
  with its certificate like the panel's name, with your company's name, `PORTAL_NAME`); sessions never cross between
  the two addresses. The client opens or closes each project and branch, or opens it for a time; closed, nobody of
  your team can open, change, back up, restore, open a shell or read logs and passwords, super admins included, and
  nobody but the client can lift it, while backups, monitoring, certificates and production go on. Your team asks
  with **Request access** (the client gets an e-mail, in English or Arabic, and approves for chosen people and hours,
  or refuses); a super admin can use **Emergency access** for an hour by writing a reason, unless the client turned
  it off, and the client is told at once. Everything is in the client's activity log, with CSV export. Every
  duration and default is a setting. Adding clients is part of the Business plan. The switch is a control inside
  the panel; the docs say plainly what server administrators can still reach.
- **Client locks and confirmation by e-mail**: a client can lock a branch or the whole project from the portal; a
  lock is as strong as closing (nobody of your team lifts it, super admins included), lets only the client and
  emergency access through, and stops automatic deploys. Every major change a client makes (opening or closing,
  locks, emergency access, approvals, the people it lets in) waits for a one-time link or 6-digit code sent to its
  e-mail, valid 15 minutes (`CLIENT_CONFIRM_MINUTES`) in the same browser session; the portal shows **Waiting for
  your e-mail confirmation**. New editable e-mail texts in English and Arabic; `CLIENT_CONFIRMATIONS` turns it off.
- **Module installs and Module updates in the Logs tab** (`install.log`, `update.log`): what Odoo wrote while it
  installed or updated modules in the instance's latest creations, rebuilds, updates and module upgrades. Only Odoo's
  own lines and their tracebacks are kept, redacted; the panel's commands, paths and steps never appear.
- **Reading a log in pages**: `GET /api/v1/instances/<name>/logs/entries` gives entries (a line with its traceback)
  with their parts (time, level, pid, database, logger), backwards or forwards from an entry, or around one. The
  pages, the stream and the download share new filters: levels, a logger and those under it, tracebacks only, a time
  range, and a regular expression (`regex=1`), run with time limits; a pattern that could take very long is refused.
- In the Logs tab: a chart of errors and warnings per minute (click a minute to go to it), copying a line or its
  traceback, a link to a line that opens the lines around it, a time range (last 15 minutes, hour, 24 hours or a
  custom range), clicking a logger or a level to show only it, downloading what is shown or the whole log, the text
  size, and keyboard shortcuts (`/`, `F`, `E`, `W`, Alt+R, Esc; `?` lists them).

### Changed

- **The Logs tab is redesigned** and reads Odoo's log as entries: each line taken apart into time, process, level
  badge, database, logger and message; `werkzeug`'s requests with their method, path, status (coloured by class) and
  time; tracebacks as one tinted block that folds. The search highlights and counts its matches (Enter and
  Shift+Enter step through them) and can be a regular expression; **Only matching lines** filters the whole log on
  the server. Level chips switch each level on or off, beside **Warnings and errors**, **Errors** and **Tracebacks**;
  the filters in use stay listed above the log. Following pauses when you scroll up, with **Jump to latest**; earlier
  lines load as you scroll to the top. Only the lines in view are drawn, so 100,000 lines stay smooth.
- The log stream (`.../logs/stream`) filters whole entries, sends each line's id (`ids`) and only follows `odoo.log`.
- **Motion throughout the panel**, short and only where it explains something: menus and lists to choose from grow
  from their button on a spring; dialogs pop in gently over a fading backdrop and leave quicker; toasts slide in from
  the right (the left in Arabic) and the others glide aside; the tabs' underline slides to the chosen tab; an
  instance card's name moves into the instance page's title; cards lift a little under the pointer; lists and the
  dashboard's figures come in one after the other on first load (at most eight steps) and the figures count up;
  copy buttons and the theme button turn their icon into the next one; a field that turns invalid shakes once;
  loading skeletons get a lighter shimmer; only something running has a pulsing status dot. With reduced motion
  everything shows at once or fades. The motion tokens, wrappers and rules are in the design guide.
- **A project's pages keep their layout and read more calmly**: the stage groups of the branch list (**Production**,
  **Staging**, **Development**) are in sentence case and stand out a little more, so the branches can be scanned at a
  glance. A build's status reads **Passed** instead of "Test: Success", an older build **Replaced** instead of
  "Dropped", and the branch search field **Search branches**.


## [3.3.4] - 2026-11-23

### Added

- **Choose Odoo's apps for a new instance**, as on Odoo.sh: **New instance** and a branch's **Create instance** have
  a searchable picker of the standard **Odoo apps** of the chosen version (Sales, Invoicing, CRM, Inventory,
  Website...; Enterprise apps only for Enterprise) and an **Other modules** field for any technical name (a module of
  an OCA submodule, a standard module not listed). The chosen ones show as chips with an × to remove them, and
  **No Odoo apps** clears them; Odoo installs the dependencies itself. They are installed in the same run as the
  repository's modules, which still follow **Install the repository's modules** (on by default). The API takes
  `"modules": [...]` on both creation endpoints beside `install_modules`, lists the apps with
  `GET /api/v1/odoo-apps` and a branch's modules with `GET /api/v1/repositories/modules`. A new setting,
  `MAX_INITIAL_MODULES` (200), limits how many may be chosen. The project option that decides the modules of new
  development databases is now called **Modules to install in new instances**.

## [3.3.3] - 2026-11-23

### Added

- **A welcome in the web shell's Terminal**: a Sudoo.sh banner, which instance and stage you are in (with its Odoo
  version, project and branch), a plain warning on production, and the useful commands that work there: `odoo-shell`,
  `odoo-update <modules>`, `odoo-install <modules>` (production asks for the instance's name first), `psql` already
  signed in to the instance's database, `cd` back to the code and `sudoo-help`. The prompt reads
  `<instance> [<stage>/<version>]:~$` in bold, red for production, amber for staging and green for development; it
  never shows the container's id or the server's paths, and the code's folder is `~`. Your own `~/.bashrc` still
  works, `NO_COLOR` turns colours off, and existing instances get it without being recreated. The Shell tab's bar
  shows the stage in the same colour and no longer names the container's user, and the terminal is dark in both
  themes with a plum cursor and selection.

## [3.3.2] - 2026-11-23

### Changed

- **A project's chosen branch is in the project's header**: its name (with a copy button), tags and menu under the
  project's details, and its commands (Clone, Fork, Merge, SSH, SQL, Submodule, Delete) as a compact toolbar under
  **Open on GitHub**, instead of a separate block above the instance. Choosing another branch in the list cross-fades
  them in place without moving the page; on a phone they follow one another across the whole width.

## [3.3.1] - 2026-11-23

### Fixed

- **The server's figures on a server that is itself a container** (LXC and similar, as some providers and company
  networks offer): the Instances page showed the provider's host instead of the server (for example 16 GB of memory
  instead of 3 GB, so "Running 2 of about 29" instead of about 3; the processor use of all the host's processors;
  the host's uptime). `compose.yaml` now mounts the server's own `/proc/meminfo`, `/proc/stat` and `/proc/1/stat`
  read-only at `/host/proc`, and the monitor reads them; on an ordinary server the figures do not change.

- **The demo offers Odoo 16.0 to 20.0**, as a panel does with `ODOO_VERSIONS=auto`, in every version list (new instance,
  Create instance, database upgrades), and has a sample Odoo 20 branch, `odoo-20` of Zahra Clinic.

## [3.3.0] - 2026-11-23

### Added

- **Each branch can have its own Odoo version**, as on Odoo.sh. The **Create instance** dialog of a project's
  branch has an **Odoo version** list (the versions the panel offers), starting on the branch's own version, else
  the project's; another choice is kept on the branch, and its later instances (made by hand, for new branches, for
  pull requests) get it too. A staging branch given a version of another series than production's starts with an
  empty database, and the dialog warns about it. The branch's **Branch settings** tab shows the Odoo version its
  instance runs, with a link to the **Upgrade** tab. API: `POST .../branches/<branch>/instances` takes
  `"odoo_version"`; a project's `branches_list` gives each branch's `odoo_version`.
- Text fields that suggest a name (an instance's name on **New instance** and in **Create instance**, a new
  project's name, a submodule's folder) are filled in with the name the server would give, and have a small **x**
  that clears them.
- **Why it failed**: a failed job or build shows the step that failed, the reason in plain words and **Error
  details**, only the lines that explain the failure (the Odoo error and the end of its traceback, the git or
  submodule message, the failing tests, the Python package that could not be installed), cleaned of server paths,
  addresses and secrets, with a copy button; in the job panel, the branch's History and the Builds tab. API: `failure`
  on jobs and builds. When the panel cannot read a repository (a new private submodule), the fix is next to it: give
  the panel's GitHub App access (recommended) or create a read-only deploy key, **Check again**, then **Retry the
  update**.
- **E-mail to the person who pushed** when the deployment of their push fails: the project, branch, commit, what
  failed, the error details and what to do; once per branch and commit, never to a GitHub noreply address, audited
  without its text. New e-mail templates "Deployment of a push failed" (English and Arabic) and the project option
  **E-mail the pusher when a deployment fails** (`PROJECT_EMAIL_PUSHER`, on by default).
- **Background check for newer Odoo images** every `ODOO_IMAGE_CHECK_HOURS` (24 by default, 1 to 168): the Odoo image
  of every version in use and of the default version is pulled quietly; an instance's page says when a newer image
  of its version is on the server, with **Update Odoo and PostgreSQL images**.

### Changed

- **Open Odoo** is one joined control everywhere (one outer radius, a thin divider, its menu narrow, also in Arabic):
  the instance's header, a branch's history and the project's builds. Its menu holds **Connect as…** and, in the
  history and the builds, **Access details**; the separate **Connect** button is gone. On a phone the instance's
  header puts its actions on a line of their own, and **Restart** and **Get latest code** move into the **More
  actions** menu.
- Opening a menu, a list or a dialog no longer moves the page sideways: the scrollbar's room is kept all the time.
- A branch without an instance no longer shows its settings (build options, tests, resources), only its latest
  commit, **Create instance** and its history when it has one; a quiet line says the settings appear once it has an
  instance.
- **Jobs' technical logs are server logs**: no user of the panel sees them any more, whatever their role. They go to
  the backend's log (`docker logs sudoo-panel`), each line prefixed with the job id and the instance. Removed:
  `GET /api/v1/jobs/<id>/log`, `?include=log` on `GET /jobs/<id>`, the `job.output` live event, the job logs
  (`install.log`, `update.log`, `upgrade.log`) of the Logs tab and the job panel's technical log. Long steps show
  their progress instead, in plain words (`progress` and `progress_percent` on each step: "Downloading Odoo 19.0: 2
  of 5 parts", the module Odoo is setting up) with the time they have run. A failure without a specific explanation
  says "Something went wrong in this step. The server's log has the details; your administrator can read it."
- **Creating an instance uses the Odoo image already on the server** instead of checking Docker Hub every time; a
  missing image is downloaded as a step of its own ("Downloading Odoo 19.0, first time on this server").
  **Update Odoo and PostgreSQL images** moves an instance to the newest image on the server, downloading only a
  missing one.

### Fixed

- A new branch could get two instances: the one the panel creates for a new branch, and a second one when someone
  clicked **Create instance** before the page showed the first. Creating an instance of a branch that has one, or
  while one is being created for it, is now refused (409), under the same lock as the panel's own creation; the
  branch's page shows the creation as soon as it starts, and the **Create instance** dialog says so if it happens
  while the dialog is open. `"another": true` creates one more on purpose.
- A long instance name made from the repository and the branch is shortened at a whole word
  (`odootec-demos-v19-car-rent`, not `odootec-demos-v19-car-rent-d`); the suggested name in the forms follows it.

## [3.2.0] - 2026-11-22

### Added

- **Pre-promotion checklist**: moving a branch into production (drag and drop or **Move to**), and **Promotion
  check** in a staging branch's menu, list green, amber and red items with the reason: the branch's latest build and
  tests, production's newest backup (**Back up now** when older than `PROJECT_PROMOTION_BACKUP_HOURS`), the modules
  added, removed and with a new version between production and the branch (read from each `__manifest__.py` at both
  commits), the migration scripts those versions run, the Odoo version, locks and capacity. Red items stop the move
  (`PROJECT_PROMOTION_BLOCKS`) unless someone who manages the project ticks **Promote anyway** (audit-logged). API:
  `GET /api/v1/projects/<id>/branches/<branch>/promotion-check`; `PUT .../stage` takes `"promote_anyway"`.
- **Compare branches**: **Compare** in a branch's menu shows commits ahead and behind, the commits, changed files,
  module version changes and pending migrations between any two branches, with a link to GitHub's compare page
  (`GET /api/v1/projects/<id>/compare?base=&head=`). The panel keeps its own bare, contents-on-demand copy of each
  repository for it (`<ODOO_ROOT>/manager/mirrors/`); GitHub's compare API answers when git cannot.
- **Scheduled staging refresh**: a project's Settings can rebuild its staging branches from a new copy of production
  every day or every week at a chosen time (all staging branches or chosen ones), skipping locked or busy instances,
  with a **refresh** entry in each branch's history and **Refresh now**
  (`GET/PUT /api/v1/projects/<id>/staging-refresh`, `POST .../staging-refresh/run`).
- **Pull-request previews** (off by default, `PROJECT_PR_PREVIEWS`): an open pull request gets a development
  instance of its branch, one comment on the pull request with its link (updated after each build), and the instance
  is deleted without a backup when the pull request is closed or merged. At most `PROJECT_PR_PREVIEW_LIMIT` per project
  (3); pull requests from forks only with `PROJECT_PR_PREVIEWS_FORKS`. Heard from the GitHub App's webhook, with a look
  at open pull requests every `POLL_MINUTES` as a fallback (`GET /api/v1/projects/<id>/previews`). New GitHub Apps ask
  for **Pull requests: write**, **Issues: write** and the **Pull request** event; apps connected earlier keep working
  without previews' comments until they are added (Admin Guide, The GitHub App).
- **Project status page**, as Odoo.sh's: a **Status** tab on every project with a banner (all systems operational,
  degraded, down), the uptime of the past day, week and month and a bar per day for 30 days for each production
  instance (checked through its gateway every `STATUS_CHECK_INTERVAL_SECONDS`), the server (its heartbeat) and the
  backups (late against the daily schedule; off-site copies when they are on), the response time per day, and the
  incidents with their start, end and duration. Results are kept per minute for 48 hours and per hour for 90 days
  (`STATUS_*`). An optional public, read-only status page per project (off by default; a link with a secret token
  that can be replaced). API: `GET /api/v1/projects/<id>/status`, `PUT .../status/public`,
  `GET /api/v1/public-status/<token>`.
- **Notifications** per project: Slack, Discord, Telegram, Microsoft Teams, a signed webhook (HMAC-SHA256, its secret
  shown once) and e-mail, each with the events it wants (build failed, with warnings, working again, stage change,
  promotion to production, production down and up, backup failed, backup restored, storage over its quota).
  Addresses and tokens are encrypted and never shown again (only their last 4 characters); requests reach public
  addresses only (`NOTIFICATION_ALLOWED_HOSTS` for your own network), are retried with growing waits, and each
  channel shows its last delivery and has **Send test** (`NOTIFICATION_*`). API: `/api/v1/projects/<id>/notifications`.
- **Command palette**: Ctrl+K (⌘K on a Mac) opens a search over projects, branches, instances, their tabs and the
  panel's pages, and runs Get latest code and Restart with the same confirmations; recent items first, keyboard only,
  only what your role may open. `/` focuses the branch filter of a project.
- **Code profiler (Tools tab), as on Odoo.sh:** record what an instance's Odoo workers spend their time on for 1 to
  `PROFILER_MAX_MINUTES` minutes (py-spy in a one-off sidecar that joins the Odoo container's processes with only
  `SYS_PTRACE`, no network), stop it early, then read an interactive flame graph (zoom, search, threads, the
  functions with the most time) or download it as a speedscope file. The last `PROFILER_KEEP` recordings are kept
  per instance; production asks for a confirmation every time; everything is in the audit log. New permission
  `instances.profile` (super admins, administrators and, by `PROFILER_ROLES`, maintainers); new settings
  `PROFILER_ENABLED`, `PROFILER_ROLES`, `PROFILER_PRODUCTION`, `PROFILER_MAX_MINUTES`, `PROFILER_KEEP`,
  `PROFILER_RATE`, `PROFILER_IMAGE`. API: `/api/v1/instances/<name>/profiler` and `/profiles/<id>`.
- **Audit log per project, with exports:** entries now name their project and branch; the audit log filters by
  project, branch, instance, user, action, result and dates, sorts by any column and pages on the server, and exports
  what it shows as CSV or XLSX (a year and `AUDIT_EXPORT_MAX_ROWS` entries at most; each export is audit-logged).
  A project's page links to its own entries. API: `GET /api/v1/audit` (new filters, `sort`, `offset`, `meta.total`),
  `GET /api/v1/audit/facets`, `GET /api/v1/audit/export`.
- **GitHub connection check**, like Verify Deploy Key and Verify Webhook on Odoo.sh: a project's Settings tab checks
  that the repository can be read, the GitHub App covers it with the permissions and events it needs, its webhook
  reaches the panel and its latest deliveries arrived, and every submodule can be read, with what to fix where. API:
  `POST /api/v1/projects/<id>/github/check`.
- **Project resources**, as Odoo.sh's database workers, workers settings and production database size: a
  **Resources** section on a project's Settings tab (one card per stage with steppers for workers and cron workers,
  the HTTP and scheduled actions timeouts, more limits, the computed Odoo container memory and cores, and the line
  "This server: X of Y GB reserved after this change"), a branch's own values under **Override for this branch** on
  its Branch settings tab, and new permission `projects.resources` (administrators; a project's admin level).
  Values stay within administrator maxima (`RESOURCES_MAX_*`, a column of Settings, Resources). Applying restarts the
  instances it changes through a job; production is backed up first and gets its previous values back if Odoo does
  not answer. A change the server cannot hold is refused (`RESOURCES_RESERVATION_CHECK`, `CAPACITY_OVERCOMMIT`).
  New knobs for every layer: `limit_time_real_cron` (`<STAGE>_ODOO_LIMIT_TIME_REAL_CRON`) and the database's
  `max_connections` with Odoo's `db_maxconn` shared out (`<STAGE>_DB_MAX_CONNECTIONS`); with workers set by a project or
  a branch, the Odoo container's limits are computed from them unless set (`RESOURCES_COMPUTED_LIMITS`, `RESOURCES_BASE_MEMORY_MB`).
  Every default stays off, so existing instances do not change. API: `GET/PUT /api/v1/projects/<id>/resources` and
  `/branches/<branch>/resources`.
- **Storage of each instance**: its database and filestore measured every hour (`STORAGE_MEASURE_MINUTES`) and
  kept while it is paused, shown on its Settings tab and per project, against a soft quota per stage
  (`STORAGE_QUOTA_GB_*`, `STORAGE_WARNING_PERCENT`) with alerts at the warning and over the quota (`ALERT_STORAGE`;
  production every day). Nothing is refused.
- With workers, the gateway also sends the long-polling bus of Odoo 15 and earlier to Odoo's gevent server.

- **Branch settings and build options in the web app**, as on Odoo.sh: a **Branch settings** tab on each branch
  (Behaviour upon new commits; New build options with **Use the project's defaults**, module installation, test suite
  with a link to Odoo's test tags, demo data), each value saying whether it comes from the branch, the project or the
  panel; a **Development branches defaults** card on the project's Settings (with tests on staging and commit
  statuses, which explains when the GitHub App may not write them); the eight `PROJECT_*` build settings on the
  Settings page. The branch history shows commits a branch did not build (**Commit received**, Do nothing) and each
  build's tests ("Tests: 132 passed", or the failing module); the history API gives each build's `tests`.
- **Connect as** is next to **Open Odoo** at the top of an instance's page, as on Odoo.sh (it was on the Access tab).
  `LOG_DOWNLOAD_MAX_LINES` and `IMPORT_MAX_GB` are on the Settings page.
- **Build options and tests**, as on Odoo.sh: each project, and each branch for itself, chooses what a new commit does
  (update in place, a new build from scratch, or nothing but a line in the history), which modules a new development
  database gets (the repository's, all, or a list) and which tests run (off, the repository's modules, or custom
  `--test-tags`). Tests run before the instance is served (staging on a throw-away copy of its database) and their
  result feeds the build: "At least one test failed when loading the modules (module_x)". API:
  `GET/PUT /api/v1/projects/<id>/branches/<branch>/options`; new settings `PROJECT_DEVELOPMENT_ON_NEW_COMMIT`,
  `PROJECT_MODULE_INSTALL`, `PROJECT_MODULES`, `PROJECT_TEST_SUITE`, `PROJECT_TEST_TAGS`, `PROJECT_STAGING_TESTS`,
  `PROJECT_TEST_TIMEOUT_MINUTES`. Defaults keep today's behaviour (updates in place, no tests).
- **Commit statuses:** builds are reported on GitHub as commit statuses (`sudoo/<stage>`: pending, success,
  failure, error), linked to the branch's history in the panel, when the GitHub App has **Commit statuses: Read and
  write** (new apps ask for it; add it to an existing app on GitHub) and `PROJECT_COMMIT_STATUSES` is on. GitHub
  refusing never fails a build.
- **Build history per branch:** every branch of a project keeps a history, as on Odoo.sh: one build per commit an
  instance was built from (created, updated by a push or by hand, staging rebuilt), with its commit, who started it,
  times and duration, the instance and job, and a status (building, success, warning when Odoo's log has warnings or
  errors while loading the modules, failed, dropped once the instance moved on), plus the branch's stage changes and
  restores. Read it with `GET /api/v1/projects/<id>/builds`, `GET /api/v1/projects/<id>/branches/<branch>/history`
  and `GET /api/v1/projects/<id>/builds/<build_id>`; the `build` live event carries every change.
  `PROJECT_BUILDS_KEPT` (200) sets how many builds each branch keeps.
- **Live logs, as on Odoo.sh:** the instance's **Logs** tab follows `odoo.log` as Odoo writes it, and also shows the
  logs of its latest creation, update and module upgrade (`install.log`, `update.log`, `upgrade.log`). Pause keeps new
  lines aside and counts them, the search filters on the server (plain text, any case) and highlights its matches,
  levels are coloured (werkzeug's request lines dimmed), long lines wrap or scroll, and **Download** saves the log as
  text (`LOG_DOWNLOAD_MAX_LINES`, 100,000). `GET /api/v1/instances/<name>/logs/files`, `.../logs/stream` (Server-Sent
  Events, resumed with Last-Event-ID) and `.../logs/download`.
- **Connect as:** open an instance's Odoo signed in as any active internal user, without their password, from the
  **Access** tab. The panel gives a single-use link valid for 60 seconds; the instance's gateway has the panel write a
  session for that user through Odoo's own session API and sets the session cookie. No password is read or changed.
  Needs `instances.credentials`; production asks for "production" to be typed; giving and using a link are both
  audit-logged. `GET /api/v1/instances/<name>/odoo-users`, `POST /api/v1/instances/<name>/connect`.
- **Import database:** upload a dump from Odoo.sh, another server or Odoo's database manager (`.zip` with the
  filestore, `.dump`, `.sql`, `.sql.gz`) into an instance from its **Backups** card. The upload goes in resumable
  pieces up to `IMPORT_MAX_GB` (20); a zip is checked for paths that would leave it, and a dump of another major Odoo
  version is refused with what to do instead. The import backs up the current state first (Rollback is offered),
  neutralises the data unless unticked (the default outside production) and keeps users' passwords. Production asks
  for "production" to be typed. `POST /api/v1/instances/<name>/imports` and what follows it.
- **Backups show their revision and a comment:** every backup records the commit the instance's code was at, and
  **Back up now** takes an optional comment; both show in the instance's list of backups and in `GET /api/v1/backups`.
- **History and Builds in the web app:** a branch opens on its **History**, a timeline of its builds grouped by day
  (author, commit with a hash to copy and a link to GitHub, status, **Connect** on the live build, the reason and
  Odoo's messages for a failed or warned build, **View log**), stage changes and restores, with **Show older**. A
  project's new **Builds** tab shows the last four builds of every branch side by side, by stage, with **GitHub**,
  **Rebuild** and **Connect**. **Builds kept per branch** is in **Settings**. The demo shows both.
- **Branch commands, as on Odoo.sh:** the branch pane's toolbar has Clone, Fork, Merge, SSH, SQL, Submodule and
  Delete, each with its command for the branch (and **Open the web shell**, **Add submodule**, **Delete instance**
  where you may). `GET /api/v1/instances/<name>` names the instance's containers and database user (`containers`) for
  those who may open a shell or see its credentials; never a password.

### Changed

- **A project is one workspace, as on Odoo.sh:** its branches in a sidebar grouped by Production, Staging and
  Development (with a filter, the Odoo version and a status dot), and the chosen branch beside them with commands to
  copy (clone, merge) and its instance's tabs, at `/projects/<project>/branches/<branch>/<tab>`. Dragging a branch onto
  another stage (mouse, long press, or the keyboard) asks for the same confirmation as **Move to**. The **+** of
  Staging and Development shows how to push a new branch. Instance pages at `/i/<name>` are unchanged.

### Fixed

- **Demo data on Odoo 17 and 18:** a new development database with demo data failed there (those versions have no
  `--with-demo`), and one without demo data still got it. Each version now gets the flag it knows.
- **Build tests, checked against real Odoo 17, 18 and 19:** a failing test's line keeps its exception, the failing
  module is also read from Odoo's per-module summary, repeated warnings count once, theme modules are left out of
  "every module", and the staging test copy first ends other sessions on the source database.
- **Workers of a new instance:** an instance created in a project stage with workers (production with 2, say)
  started in threaded mode until its first restart, while the gateway already sent WebSockets to Odoo's gevent port,
  so live updates in Odoo did not connect. Its `odoo.conf` now gets the stage's workers and limits when it is created.
- **Branch resources after a stage change:** a branch's **Resources of this branch** still named its former stage
  after it was moved (drag and drop or **Move to**) until the page was reloaded.
- **Audit log of a new instance:** the **Create instance** entry of a project's branch had no project or branch (they
  were read from the instance's files, which do not exist yet), so the CSV and XLSX exports left them empty. They come
  from the creation's plan now.
- **Scheduled staging refresh:** saving the schedule showed "Last refresh just now" although nothing was refreshed.
  The last refresh is now the last run that started a rebuild (on schedule or with **Refresh now**), and saving the
  schedule again keeps it.
- **Pre-promotion checklist:** a production backup taken minutes ago read "backed up 0 hours ago"; it now reads "less
  than an hour ago" (and "1 hour ago").
- **Deleting an instance:** the web app no longer reads the deleted instance again when its deletion ends (requests
  that could only answer 404).
- **Panel on a new ODOO_ROOT:** the panel did not start when `<ODOO_ROOT>/manager` did not exist yet. It now creates
  that folder (readable by root only) when it starts.
- **Gateway under a long ODOO_ROOT:** the gateway's control sockets did not open when their path was longer than a Unix
  socket allows ("AF_UNIX path too long"). They then move to a short private folder in `/tmp` named after the
  gateway folder, which the panel, the gateway service and its health check all find.
- **Stopping the backend:** it no longer reports "Unclosed client session": the gateway's connections to Odoo are
  closed when the process ends, and when the gateway service fails to start.
- **Activity filters:** the labels of the filter fields were not linked to their fields (screen readers did not read
  them, a click on a label did not focus its field). Every field label now names the input or list inside it.
- **New project:** an error message no longer covers the **Create project** button: the page leaves room under it.

## [3.1.1] - 2026-11-21

### Fixed

- **Managed subdomains follow a new company label:** when Sudoo.sh changes the account's company label, the next check
  asks for each name again under the new label (the hub has it ready), gets its certificate and releases the old name.
  Before, the instances kept the old names until those were removed.

## [3.1.0] - 2026-11-21

### Added

- **Three ways to reach a server, Direct by default:** `EXPOSURE` takes `direct`, `proxy` or `tunnel`. **Direct**, the
  default of new installations, has the gateway answer ports 80 and 443 of the server itself, with certificates from
  the ACME authority (Let's Encrypt): the panel at its own name, each instance at its primary custom domain or managed
  name, else `https://<server address>:<gateway port>`. **Proxy** fits behind your own reverse proxy or load balancer:
  the panel and the gateways listen on `PROXY_LISTEN` (`127.0.0.1`) and trust the visitor's address in
  `PROXY_CLIENT_IP_HEADER` (`X-Real-IP`). **Tunnel** is the earlier quick-tunnel behaviour, for servers that cannot
  open ports. The earlier names `cloudflare-quick` (= `tunnel`) and `host-ports` keep working.
- **The panel's own address with Direct:** `PANEL_DOMAIN` (else `PUBLIC_HOST` when it is a name) is served on port 443
  with a certificate the panel gets and renews itself; until then, or without a name, the panel answers on the
  server's own address with a certificate it makes itself. The gateway forwards the panel's visits to the web
  service, which listens on `127.0.0.1` only, with the visitor's address in `X-Sudoo-Client-IP`.
- **The panel's own managed name with Direct:** a panel linked to a Sudoo.sh account that offers managed subdomains
  gets `panel.<company>.<base>` (for example `panel.acme.sudoo.cloud`) for itself. Sudoo.sh keeps its DNS records,
  the gateway serves it on port 443 and the panel gets and renews its certificate (ACME), like its other names. It is
  the panel's address when no name of your own is set (`PANEL_DOMAIN`, else `PUBLIC_HOST` when it is a name); it is
  released, and the panel goes back to the previous address, when you set a name, turn off `PANEL_MANAGED_NAME`
  (new, on by default) or `MANAGED_SUBDOMAINS`, log out of the account, or Sudoo.sh stops offering it. Checked with
  the managed subdomains. Settings, Addresses and domains shows the name and its state (`public_address.source` and
  `public_address.managed_name` in `GET /api/v1/server`). Needs a hub with panel names; earlier hubs are not asked.
- **Settings, Addresses and domains, How people reach this server:** shows the mode and the panel's address, and
  explains what a change does (ports, addresses, keeping the page open) before it is saved; the change applies when
  the panel restarts. A change that would move the web service (from or to `host-ports`, or proxy on another
  address) is refused there and is made in `.env`. `GET /api/v1/server` returns `public_address`.
- New settings `PANEL_DOMAIN`, `PROXY_LISTEN` and `PROXY_CLIENT_IP_HEADER`.

### Changed

- **Existing installations keep how they are reached:** a `.env` without `EXPOSURE` keeps `tunnel`, the behaviour of
  earlier releases, and an update keeps the value in `.env`; only new installations (and `.env.example`) use
  `direct`.
- `CUSTOM_DOMAINS` and `PUBLIC_SCHEME` left empty follow the mode: `acme` with direct, `external` and `https` with
  proxy, `off` and `http` otherwise. Values set in `.env` are kept.
- With Direct, an instance's gateway port speaks https with the panel's own certificate, and creating an instance no
  longer waits for a tunnel address.
- The documentation treats Direct as the normal path; the concept page "Public links" is now
  [Public addresses](docs/concepts/PUBLIC_ADDRESSES.md), with the tunnel as the option for servers without open ports.

### Fixed

## [3.0.1] - 2026-11-21

### Fixed

- **Linking a new panel to hub.sudoo.sh:** this release ships the hub's public key (`8a23a52cbd0d2e51`) as its root key,
  so a new panel trusts the hub from the start instead of relying on the first key list it sees.
- **Dashboard, "By instance":** each value is written inside its bar when it fits there, otherwise just past the bar's
  end with a gap, so it no longer overlaps the bar; the text inside takes the colour that reads best on the bar (light
  and dark themes). On Arabic pages the chart is mirrored (names on the right, bars growing to the left) and values
  such as "1.7 GB" keep their order. Long instance names are shortened with an ellipsis to fit instead of being cut
  off at the edge.

## [3.0.0] - 2026-11-20

### Added

- **The demo shows every plan:** a **Plan** menu in the demo's banner switches the sample panel between Free, Pro and
  Business (**Show Business features** goes straight to Business); the choice is kept in the browser. The in-browser
  backend then answers as a panel with that plan: what the plan allows (**Settings, Plan**), which premium features run,
  and `402` with the plans that include a feature for the calls of those that do not, so each page shows its plan card.
  With Business the demo has three servers (Frankfurt, Dubai, Virginia) with instances on each, the server of each
  instance, adding and approving a server, choosing the server of a new instance and moving an instance; teams with
  grants and a locked branch, custom domains in several certificate states, off-site copies and a support access grant.
  Each premium page and section is marked with the plans that include it. The premium features' compiled web files are
  added to a demo build from a folder outside the repository (`SUDOO_DEMO_PREMIUM`, or the git-ignored
  `web/demo-premium/`); without them, as in this repository's own builds, every premium feature shows its plan card.
  Tests of the demo's backend run with `npm test` in `web/`.
- **Custom domains follow a moved instance (several servers):** the core keeps what a move needs: a certificate a
  domain was served with can be installed on its new server (`custom_domains.install_certificate`, for any domain,
  not only managed names), and a domain that moved there is marked (`moved`, `dns_pending`) until its DNS points at
  the new server. The domain worker checks such a domain first (the DNS check with the domains package, else the http
  probe), keeps serving the certificate it came with, and says where its DNS points now and where to point it
  ("still points at the old server ... Update its DNS to ..."). `GET /instances/<name>/domains` shows `moved_from`
  and `dns_pending` for each domain, and the **Domains** tab shows a note for each moved domain.
- **Several servers, the panel's side:** the extension points the premium package for several servers (Business
  plans) uses: a server's agent (`sudoo.sh agent [join <code>|status|leave]`, which fetches the panel's premium packages
  with the join code and runs them only when they are signed with the premium key and bound to that panel), the
  instances of every server in lists, counts and access checks, the choice of server for a new instance (`"server"`;
  a project's `default_server`), automatic updates reaching other servers, and the agents' channels. Every instance
  shows its server (`server` in the API; `SERVER_NAME`, `SERVER_REGION`). Without the package, another server answers
  `402` with the plans that include it. New settings `SERVER_NAME`, `SERVER_REGION`, `SERVERS_PANEL_URL`,
  `SERVERS_JOIN_CODE_MINUTES`, `SERVERS_HEARTBEAT_SECONDS`, `SERVERS_OFFLINE_SECONDS`, `SERVERS_REQUEST_SECONDS`,
  `SERVERS_WAIT_MINUTES`, `MOVE_MAX_BACKUP_GB`, `MOVE_CHUNK_MB`, `MOVE_AT_ONCE`, `MOVE_HEALTH_SECONDS`; new permissions
  `servers.manage` and `instances.move`. The web app shares more of its design system with premium pages (lists to
  choose from, text fields, tables, check boxes).
- **Managed subdomains (every plan):** while the panel is linked to a Sudoo.sh account that offers them, each instance
  gets a name under Sudoo.sh's domain, `<branch>.<stage>.<company>.<base>` (for example
  `main.production.acme.sudoo.cloud`). Sudoo.sh keeps the DNS records from the server's public addresses; the gateway
  answers the name on ports 80 and 443 and the panel gets and renews its certificate itself, whatever
  `CUSTOM_DOMAINS` says. Once served it is the instance's address (a primary custom domain still comes first) and the
  instance's **Overview** shows it; the name follows a branch or stage change and is released when the instance is
  deleted (a release Sudoo.sh could not do at once is tried again). **Settings, Custom domains, Managed subdomains**
  shows whether Sudoo.sh offers them, the end of the names, the company label, use, limit and the addresses sent, with
  **Check now**. New settings `MANAGED_SUBDOMAINS` (on), `MANAGED_SUBDOMAIN_COMPANY`,
  `MANAGED_SUBDOMAINS_CHECK_MINUTES`; API `GET /api/v1/server/managed-subdomains`,
  `POST /api/v1/server/managed-subdomains/sync`, and `managed_name` on every instance. Requests for premium packages
  and managed names no longer wait for the account's daily API quota.
- **Managed subdomains for instances on other servers:** with several servers, instances on the other servers get
  their managed name too. Only the main panel asks Sudoo.sh for names, for every server: for an instance of another
  server it sends that server's public addresses (`ipv4`, `ipv6` in the request), which its agent reports from its own
  `PUBLIC_IPV4` / `PUBLIC_IPV6` (no longer taken from the main panel), and Sudoo.sh points the name there. Agents
  never talk to the hub and no server holds a DNS token. The panel tells each agent the names its server serves;
  that server's gateway answers them on ports 80 and 443 and its agent gets and renews their certificates (ACME,
  HTTP-01). A name follows its instance: a move points it at the new server with its certificate (served there at
  once) and the old server stops serving it, a branch or stage change gives the new name, a deletion releases it,
  and a change of a server's addresses moves its names. A name is never released while its instance is being moved.
  `GET /api/v1/server/managed-subdomains` has `other_servers`.

- **A project's backups:** a project's page has a **Backups** tab with the backups of all its branches, grouped by
  branch with its stage, newest first, each with **Download**, **Restore** (into the instance it was taken from) and
  **Delete**, for those who manage backups (the project's access and branch locks apply). On the **Branches** tab an
  instance with backups shows how many, linking to the instance's new **Backups** tab. API: `GET /api/v1/backups`
  takes `?instance=<name>` and `?project=<id>`.

- **Premium features install automatically:** teams and access per project and branch, custom domains, off-site
  copies of backups, support access and several servers are premium features that install automatically from
  Sudoo.sh when your plan includes them (after each signed lease; **Check now** in Settings › Plan › Premium features,
  which also shows what is installed, waiting, failed or switched off). Each package is checked with a key used only
  for premium packages, tied to your server (installation and hardware fingerprint, renewed before it ends) and
  checked again every few minutes; a copy on another machine does not load. When a plan no longer includes a
  feature, the panel backs up its data, switches it off and keeps everything; restrictions and locks stay enforced and
  can always be removed, and custom domains set up before keep serving and renewing their certificates (the panel
  does that itself; adding new domains comes with the package). Without the package, its pages show the
  plans that include it and its API answers `402`. New settings `PREMIUM_AUTO_INSTALL`, `PREMIUM_CHECK_HOURS`,
  `PREMIUM_RETRY_MINUTES`, `PREMIUM_WATCH_MINUTES`, `PREMIUM_BINDING_RENEW_DAYS`, `PREMIUM_MAX_PACKAGE_MB`,
  `PREMIUM_PUBLIC_KEYS` (`.env` only), `PUBLIC_IPV4` and `PUBLIC_IPV6`; API `GET /api/v1/premium`,
  `POST /api/v1/premium/sync`. The heartbeat reports the installed premium features and the server's public
  addresses. See [Premium features](docs/PREMIUM.md).

- **Support access:** super admins and administrators let Sudoo.sh support into the panel for a while (Settings ›
  Support access, or Support access in the side bar; permission `support_access.manage`): view, panel admin, or panel
  admin with shells; 1 hour, 1 day or 3 days (`SUPPORT_ACCESS_MAX_HOURS`); all projects and instances or chosen ones
  (restricted projects and branches stay closed unless chosen; locked branches always stay locked); an optional ticket.
  Support reaches the panel only through its own signed connection to the Sudoo.sh hub (no inbound port): while a
  grant is active the panel asks the hub for work and runs each request against its own API as
  "Sudoo.sh support (staff name)" with exactly the grant's level and scope, never accounts, tokens, teams, access,
  settings, plugins or support access itself. Every page shows "Sudoo.sh support is connected" with **End now**;
  withdrawing takes effect at once. Everything support does is in the activity log, marked **Support**; support shells
  are always recorded. Settings `SUPPORT_ACCESS` and `SUPPORT_ACCESS_MAX_HOURS`. Needs a hub with support access
  (sudoo-hub migration 0019).
- **Instances by stage in the heartbeat:** the `usage` the panel reports to Sudoo.sh now carries
  `instances_by_stage` (production, staging and development counts, as Settings › Plan shows them). Needs a hub that
  takes it (sudoo-hub with migration 0018): update the hub first.
- **Database upgrades to a newer Odoo version (Odoo.sh-like):** a new **Upgrade** tab on instances (permission
  `instances.upgrade`, administrators and super admins) offers **Upgrade to Odoo <next>**. The pre-check lists the
  installed modules and flags the repository's modules whose manifest version is not of the target series, or that
  are missing from the upgrade branch (named after the target, such as `19.0`). **Test the upgrade** backs up the
  instance and loads the upgraded copy into a new, neutralised staging instance on the target version (the upgrade
  branch's code, or plain Odoo with standard modules when there is none); **Run the test again** repeats it from a
  fresh backup, also on each push to the upgrade branch (project option `upgrade_test_on_push`, OpenUpgrade). **Upgrade
  production** (confirmed) puts Odoo into maintenance (the gateway shows **Upgrading**), takes a `before-upgrade`
  backup, upgrades the latest data, switches the instance to the target version and branch and starts Odoo; any
  failure puts everything back. For `UPGRADE_ROLLBACK_MINUTES` the upgrade can be cancelled, and is rolled back by
  itself if Odoo stops answering. Enterprise databases use Odoo S.A.'s upgrade service through Odoo's own upgrade
  script, downloaded when the upgrade runs, with the customer's subscription code (never stored, masked in logs) and
  Odoo's terms accepted each time; Community databases use OCA OpenUpgrade (AGPL-3.0), downloaded unmodified at a
  pinned commit by a temporary container. Nothing third-party is bundled. New settings `UPGRADE_METHODS`,
  `UPGRADE_SERVICE_URL` (`.env` only), `OPENUPGRADE_REPOSITORY`, `OPENUPGRADE_REFS`, `OPENUPGRADE_LIB`,
  `UPGRADE_ROLLBACK_MINUTES`, `UPGRADE_MAX_HOURS`, `PROJECT_UPGRADE_TEST_ON_PUSH`; API under
  `/api/v1/instances/<name>/upgrade`; the demo simulates the whole flow.
- **Developer API tokens:** a new `developer` scope for developers' tools and CI. Such a token lists and reads the
  projects, branches and instances it may see, their logs, jobs and caught e-mails; starts, pauses, restarts, gets the
  latest code and updates submodules; creates development instances (also for a project's development branch) and
  deletes them. It never changes settings, accounts, teams, access, locks or stages, never touches production,
  restores, backups, domains, off-site copies or shells; every other call is refused with 403 and audit-logged. As
  every token, its rights are the scope's ∩ its creator's role, and the creator's teams, project access and locked
  branches apply. New **Developer** choice on the API tokens page; English and Arabic.
- **Link the panel within 7 days:** a panel is linked to a Sudoo.sh account within `LINK_DEADLINE_DAYS` (default 7,
  **Settings, About**) of its first run, recorded once and never reset. Until then super admins and administrators
  see a banner on every page that cannot be closed (**Link this panel to your Sudoo.sh account**, with the days left
  and, for super admins, the button to the link flow); other roles see nothing. After the deadline, while unlinked,
  new instances, stage changes into production and updates or deploys (also automatic updates on push and instances
  for new branches) are refused until it is linked; instances keep serving and backups keep running. Linking lifts
  it at once. `GET /plan` has `link_deadline`; the demo shows the banner. English and Arabic.
- **The plan from the hub's signed licence:** the panel reads the entitlements of the lease each heartbeat brings
  (production branches with extra branches and privileges, servers, projects, teams, `per_project_access`,
  `custom_domains`, `offsite_backups`, support level, withheld production, ban) and enforces them: one more production
  branch beyond the plan (counted on the whole panel, with plain production instances), while production is withheld
  or once the licence expired is refused with how to get more; teams, access per project, adding custom domains and
  turning off-site backups on need a plan that has them (what was set up keeps working; locks are on every plan).
  When the hub cannot be reached the last entitlements apply until their `valid_until`, then only new production
  waits; nothing that runs ever stops. Unlinked panels have the Free plan of the licence (one production branch),
  with a banner saying how to link. After a downgrade, the licence's `production_keep` is applied: the other
  production branches become development branches (never deleted), with an alert (kind `plan`) and an audit entry.
  The heartbeat reports `usage` as the hub expects it (`servers`, `projects`, `production_branches`,
  `production_branch_names`). The hub's 429 `api_quota_exceeded` is respected: counted calls wait until its
  `Retry-After` (heartbeats and licence calls never count), with a clear message. New **Settings, Plan** tab (plan,
  entitlements, usage, withheld state, branches leaving production, **Manage the plan**, **Compare plans**) and
  upsell notes on the Teams page, the Access tab and the Domains tab. New settings `PLAN_PRICING_URL` and
  `PLAN_ACCOUNT_URL`; API `GET /plan`. English and Arabic; the demo has a Pro plan.
- **Teams, per-project and per-branch access, locked branches:** administrators make **Teams** (named groups of
  accounts; new page in the sidebar) and give a team or a person a level in a project or one of its branches on the
  project's new **Access** tab: no access, view, developer, maintainer or admin. What someone may do in a project is
  their role ∩ their level there (a grant never adds to a role); their own grant comes first, else their teams'
  highest. A project is open to everyone with their role (every existing project: nobody is locked out by the
  upgrade) or **restricted** to those granted; a branch can have its own levels or be restricted (production for the
  leads). A branch can be **locked**: nobody but the people and teams the lock allows may open (credentials, logs,
  caught e-mails, the shell), change, update, deploy, back up, restore or delete its instances, change its stage or
  copy its production data into staging; super admins must unlock first (always allowed). Automatic updates,
  staging rebuilds, expiry, deleted-branch handling and new-branch instances skip locked branches, and a visit does
  not start a paused one; a locked production branch keeps serving and keeps its daily backups. Locks show as a
  **Locked** tag on branches and instances and a banner on the instance's page. Everything is enforced on the server
  (`projects/access.py`) for the API, jobs, backups, off-site copies, shell tickets and WebSockets, the gateway and
  the live events, with hidden projects, branches and instances left out of every list (404 when asked for), and
  audited. New permissions `teams.manage` and `projects.access` (administrators and super admins). API:
  `GET`/`POST /teams`, `GET`/`PATCH`/`DELETE /teams/<id>`, `GET`/`PUT /projects/<id>/access`,
  `PUT`/`DELETE /projects/<id>/branches/<branch>/lock`; `lock` on instances and branches, `permissions` on branches
  and in `meta` of `GET /instances/<name>` and `GET /projects/<id>`. English and Arabic; the demo has teams, an
  access setup and a locked production branch. Docs: User manual (Teams, Project access and locked branches), Admin
  guide, Security, Panel API.

- **Projects in the web app:** **Projects** is the first entry of the sidebar (the Instances page is now **All
  instances**). The Projects page shows one card per project (repository, Odoo version and edition, branches per
  stage, instances running, paused or working, a needs-attention mark) and the plain Odoo instances **Without a
  project**. A project's page lists every branch of its repository grouped by stage, with its latest commit,
  instance and status, and per branch: **Create instance**, **Open**, **Details**, **Logs**, **Move to** another
  stage (with the production confirmations), **Rebuild from production** (staging) and **Delete instance**; a warning
  when the server runs as many instances as it takes comfortably; and a **Settings** tab (name, Odoo version and
  edition, what happens on new, pushed and deleted branches, lifetimes, delete). **New project** links a repository
  or creates a new, empty one, and says what to grant on GitHub when the app may not. **Connect GitHub** can ask
  for repository creation; the Settings page has a **Projects** group; instances link to their project; every text
  in English and Arabic; the demo has projects too. Docs: User manual section 2 (Projects); the sections after it are
  renumbered.
- **New projects with a new, empty repository:** creating a project can make a new, totally empty repository (no
  README, no branch; private by default) in an organisation the GitHub App is installed on, instead of linking an
  existing one. It needs the app's **Administration: write** permission: **Connect GitHub** can ask for it ("Also
  allow creating repositories"), and for an app connected earlier the panel detects that it is missing and says how
  to grant it on GitHub (and that an organisation owner must accept it). The permission is used only through a
  separate one-hour token for that one call; git's tokens stay read-only. API: `GET /projects/repository-owners`,
  `POST /projects` with `create`, `POST /github/app/manifest` with `create_repositories`; installations record their
  permissions.
- **Projects (the Odoo.sh model):** a project is one GitHub repository, and each of its branches has a stage:
  production, staging or development. Every instance of a repository now belongs to its project; existing instances
  join theirs when the panel starts (one project per repository; only `PROJECT=<id>` is added to their `.env`, so
  names, stages, addresses and backups stay and nothing restarts); plain Odoo instances stay standalone. A branch's
  stage decides how its instances are made: development from a fresh database (with demo data by default), staging
  from a **neutralised copy of the project's production instance** (new backup kind `staging-copy`; mail to the mail
  catcher, scheduled actions, payment providers and IAP off, new database identity, its own address), production
  with the production rules. A push to a staging branch rebuilds it from a new copy of production, then the branch's
  code (or only takes the code). A new branch pushed to GitHub gets a development instance by itself, up to a limit
  per project; a branch deleted on GitHub archives (backup, switched off) or deletes its development instance;
  production is never touched. Changing a branch's stage moves its instances, with confirmations for production and
  one production branch per project by default. New settings (**Settings, Instances, Projects**):
  `PROJECT_PRODUCTION_BRANCHES` (1), `PROJECT_AUTO_DEVELOPMENT` (on), `PROJECT_MAX_AUTO_DEVELOPMENT` (3),
  `PROJECT_DEVELOPMENT_DEMO_DATA` (on), `PROJECT_STAGING_ON_PUSH` (`rebuild`), `PROJECT_BRANCH_DELETED`
  (`archive`); each project can change all but the first, and its own lifetimes. New permission `projects.manage`
  (maintainers and up). API: `GET`/`POST /projects`, `GET`/`PATCH`/`DELETE /projects/<id>`,
  `PUT /projects/<id>/branches/<branch>/stage`, `POST /projects/<id>/branches/<branch>/instances` and `/rebuild`;
  instances gained `project`; live event `project`. The SQL neutralisation used before Odoo 16 now also switches off
  payment providers.
- **Mail catcher for staging and development:** like Odoo.sh, staging and development instances never send real
  e-mail. A new service in `compose.yaml`, `sudoo-mail` (`sudoo.sh mailcatcher`: the panel's own image, a small
  built-in SMTP server; no Docker socket, no `.env`, no published port, read-only, no capabilities, its own internal
  network), catches it. The panel connects it to each staging and development instance's Odoo network (never the
  database network) and disconnects it from production; writes `smtp_server = sudoo-mail`, port 2525 and a password
  of the instance's own into their `odoo.conf` (production keeps none); and switches off the instances' own outgoing
  mail servers (`ir.mail_server`) when they start, leave production, and every 5 minutes. Each e-mail is filed in
  the mailbox of the instance that authenticated, so no instance can read or fill another's. New **Mail** tab on
  staging and development instances: list with search, viewer with the HTML (served on its own address with a
  strict Content-Security-Policy and shown in a sandboxed frame: no scripts, forms or remote images; inline `cid:`
  images shown), the text, every header and the attachments, **Download .eml**, **Delete**, **Delete all** and
  **Release** (a copy, with its attachments, from the panel's own address to one typed address; audit-logged).
  New permissions `caught_mail.view` (developers and up) and `caught_mail.manage` (administrators and super
  admins). Settings (**Settings, E-mail, Mail catcher**): `MAIL_CATCHER_RETENTION_DAYS` (7),
  `MAIL_CATCHER_MAX_MESSAGES` (500 per instance), `MAIL_CATCHER_MAX_MB` (200 per instance),
  `MAIL_CATCHER_MAX_MESSAGE_MB` (25) and `MAIL_CATCHER_RELEASE` (on). API: `GET /instances/<name>/mail` and
  `/mail/<id>` (`/html`, `/raw`, `/attachments/<n>`), `DELETE` and `POST /mail/<id>/release`. The mail plugin
  `smtp` gained `send_message` for an already composed message.
- **Help button:** a **?** button in the top bar of every page (or the **?** key, not while typing; **Esc**
  closes) opens a help panel at the side: a short text about the page shown (every page and instance tab, English
  and Arabic), links to its documentation in the panel and on docs.sudoo.sh, the keyboard shortcuts, **Contact
  support** (the Sudoo.sh help desk when the panel is linked to an account, otherwise `SUPPORT_URL` or an e-mail to
  `ADMIN_CONTACT_EMAIL`), the panel's version and **Copy diagnostics** (version, browser, page, time and the
  request id of the last error; nothing secret). New settings `DOCS_URL`, `SUPPORT_URL` and `HUB_SUPPORT_URL`
  (**Settings, General, Help**) and `GET /api/v1/help`. Side panels now take the focus when they open and give it
  back when they close.
- **Licence acceptance:** the panel asks for the Sudoo.sh Licence Agreement to be accepted. First-run setup starts
  with a **Licence agreement** step: the agreement's summary (in Arabic, its Annex A), the full text of the copy this
  release bundles (identical to `LICENSE.md`, a test checks it), a link to the published version, the declared use
  (**Personal projects**, **My company**, **Service provider**) and, for a company, "I accept it on behalf of my
  company, and I am authorised to bind it". On a server set up before 3.0, the first super admin to sign in sees
  **Accept the licence agreement** before anything else; other people, API tokens and the instances carry on, and
  instances keep running and serving. A new setting `LICENCE_REQUIRED_VERSION` (default `1.0`, never newer than the
  bundled version) asks again when a new version is required. Each acceptance is recorded append-only (version,
  SHA-256 of the text, time, address, browser, user, declared use, statements, language) and audit-logged. **Settings,
  About** shows the bundled and required versions, who accepted and when, every acceptance (the installer's from
  `/opt/odoo/manager/licence-acceptance.log` too) and the full text, with **Review and accept again**. A panel linked
  to a Sudoo.sh account sends its acceptances to the hub, and keeps them for later while the hub does not take them
  yet. API: `GET /licence/text` (public), `GET /licence`, `POST /licence/acceptances`; `POST /setup` takes
  `licence`. The demo shows the setup step at `/setup` and the step for super admins.
- **Resources per instance, production first under load:** instances have no processor or memory limit by
  default. Each instance's Odoo and database containers carry its stage's weights, which only act when the server is
  busy: processor weight (`cpu_shares` 4096 production, 2048 staging, 1024 development), a memory reservation for
  production (1 GB Odoo, 512 MB database: the kernel takes memory back from the others first) and an out-of-memory
  score (0, 300, 600: development is stopped first, production last; `-1000` is refused). All are settings
  (`PRIORITY_*`, **Settings, Resources**). Optional limits per stage and per instance, all off by default: Odoo
  workers and cron workers, `limit_memory_soft`/`_hard`, `limit_time_cpu`/`_real`, and the memory and processors of
  the Odoo and database containers (`<STAGE>_ODOO_WORKERS`...). The instance's **Settings** tab has a
  **Resources** section: its priority, usage against limits, the limits with the stage's defaults, warnings (memory
  reserved beyond the server's, workers too many for the processor or the memory limit; never refused), and
  **Apply**, a job that rewrites `odoo.conf` and the compose file and restarts Odoo (production: confirmation, a
  backup first, the previous limits put back if Odoo does not answer). With workers, Odoo's WebSocket port is
  published on `127.0.0.1` and the gateway sends WebSockets there. New permission `instances.resources`
  (administrators and super admins). API: `GET`/`PUT /instances/<name>/resources`. The integrity check compares
  the weights too.
- **Off-site copies of backups:** backups can be copied to S3-compatible storage (Cloudflare R2, AWS S3, Backblaze
  B2, MinIO), set up by a super admin under **Settings, Backups** (address, region, bucket, folder, access key; the
  secret stored encrypted and never shown again) with **Test connection**. Every backup of a production instance is
  copied (manual, daily and deletion by default, `OFFSITE_KINDS`), the others with `OFFSITE_OTHER_STAGES`. Each copy
  has a `manifest.json` (instance, stage, kind, time, each file's size and SHA-256) and an Ed25519 signature made
  with the panel's own key (made when the feature is first switched on, encrypted with the vault key); the public
  key and its fingerprint are shown with a download button, to keep a copy off the server. The **Backups** page
  lists local backups and off-site copies per instance with a location badge and the copy's status (uploading,
  stored, verifying, verified, failed with the reason), with **Verify now**, **Copy again**, **Restore** (download,
  check signature and checksums, fail closed, then the usual restore with Rollback; a public key kept off the server
  can be given for the check) and **Delete**. Retention per instance: the newest copy of each of the last 30 days
  and 12 months for production, 7 days for the others (all settings), never the newest verified copy; every
  removal is audit-logged. New alerts and e-mails "Off-site copy failed" and "No recent off-site copy" (a production
  instance without a copy for `ALERT_OFFSITE_MISSING_HOURS`, 26). New permissions `offsite.configure` (super
  admins), `offsite.restore` and `offsite.delete` (administrators and super admins). Requests are signed with AWS
  Signature Version 4 by the panel itself (no new dependency). API: `/offsite`, `/offsite/test`, `/offsite/scan`,
  `/offsite/public-key`, `/offsite/copies` with `verify`, `retry`, `restore` and `DELETE`.

- **Web shell (3.0.0):** a **Shell** tab on an instance's page opens a terminal in the browser (xterm.js, served by
  the panel, no CDN) inside the instance's own containers: bash in the Odoo container as its user `odoo`, an
  **odoo shell** on the instance's database, or **psql** in its database container. Copy and paste
  (Ctrl+Shift+C/V, ⌘C/V), clear, full screen, reconnect, light and dark terminal colours, the panel's monospace font,
  always left to right; a notice on phones. Security first: new permissions `instances.shell` and
  `instances.database_shell` (super admins and administrators; `SHELL_ROLES` can add maintainers or developers for
  the Odoo container, never viewers) and `shells.supervise` (super admins); production shells confirmed every time
  and by default for super admins only (`SHELL_PRODUCTION`); root only for super admins when `SHELL_ROOT` is on
  (off by default). The WebSocket opens only with a one-time ticket (`POST /instances/<name>/shell/tickets`, an
  authenticated change with the CSRF token), valid `SHELL_TICKET_SECONDS` (15), bound to the person, the panel
  session and the instance, offered as a subprotocol, and only from the panel's own Origin; rules are checked again
  when it opens and every 15 seconds. Shells reach only the instance's labelled containers (never the panel or the
  server; containers changed to be privileged or to reach the host are refused). Idle and longest time
  (`SHELL_IDLE_MINUTES` 15, `SHELL_MAX_MINUTES` 60), shells per person and per instance (`SHELL_MAX_PER_USER` 2,
  `SHELL_MAX_PER_INSTANCE` 3); programs run within the container's limits at a lower priority, and **every process
  of a shell is ended when it closes**, background ones included (also after a panel crash). Audit entries `shell
  opened`, `shell closed` (duration, reason), `shell refused`; recordings of what is shown and typed
  (`SHELL_RECORDING`: production instances and root shells by default), encrypted with the vault key, capped
  (`SHELL_RECORDING_MAX_MB`, `SHELL_RECORDINGS_TOTAL_MB`) and kept `SHELL_RECORDING_DAYS`; super admins see the
  shells of an instance, end open ones and play or download recordings (asciicast). API: `GET /instances/<name>/shell`,
  `POST /instances/<name>/shell/tickets`, the socket `/instances/<name>/shell/socket`, `GET /shells`,
  `DELETE /shells/<id>`, `GET /shells/<id>/recording`. The demo has a simulated shell. Fonts are no longer inlined
  into the stylesheet as `data:` addresses, which the Content-Security-Policy refused.

- **Invitations:** new people are invited by e-mail instead of being given a password. **Accounts, Invite** takes
  the e-mail address and role (name optional) and e-mails a link (new e-mail "Invitation" on the E-mail templates
  page) that works once and for `INVITATION_HOURS` (72 by default); only a hash of it is stored. The invitee chooses
  a password and name on `/invite` (English and Arabic), is signed in and offered a second factor (required first
  when `REQUIRE_SECOND_FACTOR` applies). The list shows **Invited, expires in ...** with **Send again** (the old link
  stops working) and **Revoke**; everything is in the audit log. New settings: `INVITATION_HOURS`,
  `INVITATION_PASSWORD_FALLBACK` (when a password may still be set directly: `no_mail` by default, only while e-mail
  is not set up; `always`, `never`) and `INVITATIONS_PER_HOUR` (20). Wrong links are throttled like wrong passwords.
  API: `GET/POST /invitations`, `POST /invitations/<id>/resend`, `DELETE /invitations/<id>`, `POST /invitation`,
  `POST /invitation/accept`; `POST /users` follows `INVITATION_PASSWORD_FALLBACK`.

- **Log viewer:** the Odoo log, job logs (job drawer, instance creation) colour each line by level (errors red,
  warnings amber, steps done and other success green, debug muted), read from the standard Odoo log format and the
  jobs' markers; tracebacks keep their error's colour. A level filter with counts, search with highlighted matches and
  next/previous (Enter, Shift+Enter), follow new lines (pauses when you scroll up), copy, and a full-screen view (Esc
  leaves it, phones too). Logs stay left to right in Arabic; only the last 2,000 lines are drawn at first.

- **Arabic in the web app (3.0.0):** the panel can be used in Arabic, right to left, as well as English. Each person
  chooses on **My account** or with the switch at the bottom of the sidebar; the choice is kept on the account
  (`PATCH /api/v1/account` `language`: `en`, `ar` or `null`; `GET /session` and `GET /account` return it), so it
  follows them to every browser. New setting `DEFAULT_LANGUAGE` (`en` by default, **Settings, General**) for accounts
  that have not chosen; `GET /setup` and `GET /contact` return it. Before signing in, the browser's language (or a
  `sudoo_lang` cookie) decides, and the sign-in and setup pages have the switch too. The page's language and
  direction are set before it is drawn (`boot.js`, no inline script), Arabic letters use IBM Plex Sans Arabic served
  by the panel itself, digits stay 0-9, and code, branches, addresses, logs and e-mail addresses stay left to right.
  Messages written by the server and the e-mails stay in English for now. The demo has the switch too.

- **Custom domains with certificates (3.0.0):** an instance can answer on your own domains, such as
  `erp.client.com`, over https (`CUSTOM_DOMAINS`, off by default). With `acme` the gateway answers them on ports 80
  and 443, routes each by its name, redirects http to https and gets a certificate for each from Let's Encrypt
  (`ACME_DIRECTORY`: production, staging or another ACME authority; `ACME_EMAIL`) by HTTP-01, renewed
  `CERTIFICATE_RENEW_DAYS` before it expires; with `external` your own Cloudflare tunnel or proxy handles https and
  the panel records and checks the domains. Before asking for a certificate the panel checks the domain's DNS from
  the server (`DOMAIN_DNS_TARGET`, `DOMAIN_DNS_TIMEOUT_SECONDS`) and, with `DOMAIN_HTTP_PROBE`, that it reaches the
  server over http. Failures are retried with growing waits (`CERTIFICATE_RETRY_MAX_HOURS`) and alerted (new alert
  type certificate, `ALERT_CERTIFICATE`, `ALERT_CERTIFICATE_DAYS`, e-mails "Certificate not issued" and "Certificate
  expires soon" on the E-mail templates page). The primary domain becomes the instance's address and Odoo's
  `web.base.url`. Administrators manage domains (new permission `domains.manage`, `DOMAINS_PER_INSTANCE`), production
  instances ask for a confirmation, and every change is audited. API: `/api/v1/instances/<name>/domains`; live event
  `domains`. The `sudoo-gateway` service gets the `NET_BIND_SERVICE` capability (update `compose.yaml`). In the
  web app, an instance's new **Domains** tab adds a domain, shows the DNS record to create, follows its state live
  (waiting for DNS, getting a certificate, active, renewing, expires soon, failed with the reason), its certificate's
  expiry, **Check now**, **Make primary** and **Remove**; Settings has a **Custom domains** tab. The demo shows sample
  domains in each state.

- **Recovery codes for the authenticator app:** setting up the app now shows 10 single-use recovery codes
  (`RECOVERY_CODES_COUNT`) to copy or download; each signs in once in place of the app's code ("Lost your phone?"
  on the sign-in page). They are stored only as keyed hashes, count like wrong passwords when wrong, are audited,
  and can be made again with the password (the old ones stop working). My account shows how many are left; accounts
  that used the app before are asked to make them. Removing the app, or an administrator removing an account's
  second factors, removes them.
- **Sign-in e-mail:** every successful sign-in e-mails the account when, from which address, browser and system,
  and how it signed in, with a link to change the password or sign out everywhere. Sent in the background, only when
  e-mail is set up. `SIGN_IN_EMAIL` (on) and `SIGN_IN_EMAIL_OPT_OUT` (on) decide who gets it and whether people may
  turn it off on My account, which also has **Sign out others** (`DELETE /api/v1/account/sessions`).
- **E-mail templates page:** super admins (new permission `mail.manage`) change the subject, title and text of every
  e-mail the panel sends (sign-in code, address confirmation, new sign-in, alert, daily summary, plugin notice, test
  e-mail) in a plain format with placeholders, bold, lists, notes and buttons, with a live preview, **Send me a
  test** and **Reset to default**. Unknown placeholders and unsafe links are refused, values are always escaped, and
  no template code is run; changes are audited. API: `/api/v1/mail-templates`.

- **Demo build:** `npm run build:demo` builds the web app as a static, fully client-side demo with sample data (an
  integrator's client projects, live metrics, simulated jobs, backups, accounts, audit log and alerts) and a banner
  to view it as a super admin, admin, developer or viewer; ready for Cloudflare Pages (README, Demo build). The
  normal build contains none of it. Buttons and other pressable controls no longer wait for a double tap on touch
  screens.
- **Instances keep serving without the panel:** a separate `sudoo-gateway` container now owns every instance's
  gateway port, so visitors keep reaching running instances while the panel restarts or is down (a paused instance
  shows "Starting soon" until the panel is back). It has no Docker socket and no `.env`; while it is not running the
  panel serves the instances itself and hands the ports back when it returns, so no connector is restarted.
  `GATEWAY_MODE=embedded` restores the old behaviour.
- **Instance stages:** every instance is Production, Staging or Development (existing ones are Development and
  behave as before). Production never pauses or expires, is backed up every day and always updated safely, and
  pausing, switching off, restoring or deleting it asks for an extra confirmation; `MAX_PRODUCTION_INSTANCES`
  (default 1) limits how many there are. Staging keeps a longer lifetime (`STAGING_DELETE_AFTER_DAYS`).
- **Alerts:** e-mail and webhooks (signed JSON, Slack, Discord, Teams) when a job, an update or a backup fails, an
  instance is down, the disk is nearly full, memory stays high, a public link is missing or an instance was changed
  outside the panel, with recovery notices, a quiet period and an optional daily digest; a bell lists recent alerts.
  Every alert and threshold is a setting (Settings, Alerts), with a "Send a test alert" button.
- **Safe updates:** before an update changes an instance's code (a push, Get latest code, Update submodules), the
  panel takes a `before-update` backup and records the commits; if the pull, the submodules, the module upgrade or
  the restart fails, it puts the code back, restores the backup when an upgrade ran, restarts Odoo and says "The
  update to <sha> failed at <step>; the instance was put back to <sha>." Automatic updates do not retry a commit
  that was rolled back. `SAFE_UPDATES` (on by default) turns it off.
- **Server capacity:** the dashboard shows what the panel itself uses, and how many instances the server can run
  comfortably (from measured memory and processor use); creating or starting one more beyond that shows a warning,
  and the dashboard warns above 85% memory. `GET /api/v1/server/capacity`; settings `CAPACITY_*` and an optional
  hard limit `MAX_RUNNING_INSTANCES` (off by default).
- **Odoo apps on the tokens page:** the API tokens page lists the free Sudoo.sh apps on the Odoo Apps store and has a
  **Token for Odoo** button that opens the new-token dialog with the Instances scope.
- **Sudoo.sh apps for Odoo:** the README and the Panel API link the free apps on the Odoo Apps store (Instance
  Manager, CRM Demos, Project Tests, Helpdesk Tests), which use a token of the instances scope.
- **API tokens for connected apps:** a third token scope, `instances`, for connected apps such as the Sudoo.sh
  module for Odoo: list, create, start, pause, restart, back up, extend and delete instances, and nothing else (no
  passwords, logs, restores, backups, GitHub, accounts, tokens or settings). The API tokens page offers it next to
  Read only and Read and write ([Panel API](docs/PANEL_API.md#the-instances-scope)).
- **Acting for someone:** API calls may send `X-Sudoo-Acting-For` with the person in the calling system who asked
  for them. The value is signed as a sixth line (requests without it keep the five-line signature), and the caller
  becomes `api:<token name> for <person>` in the audit log, as `created_by` of new instances and in the per-user
  instance limits ([Panel API](docs/PANEL_API.md#acting-for-someone)).
- **Connect a repository to plain Odoo:** an instance created without a repository gets one later through
  **⋯ → Connect a repository…** (API action `connect-repository`, `instances.operate`): the panel clones the branch
  into its add-ons folder, installs the repository's modules if asked and restarts it. Its database and files are
  kept, and from then on it works like an instance created from that repository.
- **Repository access from the picker:** under the New instance page's repository list, a link opens the GitHub
  App installation's page on GitHub to choose which repositories the app may read (one link per account it is
  installed on). `GET /api/v1/github/repositories` lists them in `meta.installations`.
- **Plain Odoo instances:** the New instance page asks first **From a repository** or **Plain Odoo (no
  repository)**. A plain instance runs the official Odoo only (Community or Enterprise, any version offered): nothing
  is cloned, it gets no update triggers, and the update, branch and submodule actions, the Code tab and the automatic
  update settings are hidden; the API refuses them with 409. Without a name it is called
  `odoo-<version>-<edition>-<random>`. Pausing, backups, restore, lifetime, links, metrics and the integrity
  watchdog work as for any instance. API: `repo` is optional in `POST /api/v1/instances`, instances show `source`
  (`repository` or `plain`), and `GET /api/v1/instance-plan` takes `version` and `edition`
  ([Panel API](docs/PANEL_API.md)).
- **GitHub App:** "Connect GitHub" on the GitHub access page (super admins) registers one private, read-only GitHub
  App for the panel through GitHub's App Manifest flow, for a personal account or an organisation, and "Install on
  GitHub" gives it all or selected repositories of the account that owns it (the app is private). The panel reads private
  repositories and their submodules with one-hour installation tokens handed to git by a credential helper (never in
  addresses, `.git/config` or logs). The New instance page lists the app's repositories as you type, branches come
  from GitHub's API, and the new update trigger `github-app` (default `UPDATE_TRIGGERS=polling,github-app`) updates
  instances seconds after a push through the app's webhook, whose address the panel updates itself when the panel's
  public link changes. Existing deploy keys keep working and remain the fallback. API: `/api/v1/github/app`,
  `/api/v1/github/app/manifest`, `/api/v1/github/app/installations`, `/api/v1/github/repositories`.
- **Plugin store:** a new **Plugins** page (super admins install and buy; administrators can look) with the
  Sudoo.sh marketplace's catalogue (search, categories, a **Recommended** row with the reason for each suggestion,
  plugin icons, countries and a "Made for your country" badge, Official and Verified publishers, plan prices with
  their monthly equivalent and saving, one-time licences), the installed plugins (versions, updates, licence dates,
  switch off and on, uninstall after a backup) and the receipts and purchases of this server, each with a CSV
  export. A free plugin installs with one click: the package is downloaded with a signed request, its SHA-256 and
  the hub's Ed25519 signature are checked, it is unpacked into a private folder and the backend restarts by itself.
  **The panel never charges anything:** buying opens a checkout session whose page on app.sudoo.sh opens in a new
  tab, where the account owner pays; the Plugins page follows it (waiting, declined card, cancelled, expired) and
  installs the plugin once paid. Licences are followed offline (reminder 7 days before, grace period, `run_until`
  from each lease, backup and switch-off keeping the data, switch-on after a renewal). The panel registers with the
  hub, sends a signed heartbeat every 15 minutes (with its hardware fingerprint and coarse server figures), keeps
  the 72-hour signed lease, and **verifies the hub's signature on every answer** with keys it trusts (root keys,
  rotations followed through endorsements, revoked keys dropped). **Log out of the account** (Settings,
  Marketplace) unlinks the server: the hub's signed command makes the panel back up and remove its paid plugins,
  while the panel, free plugins and instances keep running. A server flagged as a copy shows its paid plugins as
  withheld; a revoked key makes the panel register again with a new identity. Everything keeps working when the hub
  cannot be reached. New settings `MARKETPLACE`, `HUB_URL` and `HUB_PUBLIC_KEYS`, a read-only mount of the host's
  `/etc/machine-id` in `compose.yaml`, permission `plugins.view`, command `sudoo.sh marketplace`, and
  [Marketplace](docs/MARKETPLACE.md).
- **Limits on what each server's agent reports (several servers):** new settings `SERVERS_INSTANCES_KEPT` (instances
  the panel keeps of one agent's report, default `2000`), `SERVERS_REPORT_KB` (largest description of one instance
  or job, default `64` KB) and `SERVERS_LOG_ENTRIES_PER_DAY` (log entries taken from one agent per day, default `5000`;
  beyond that the log says once that some were left out). All three are on the Settings page, **Servers**.

### Changed

- **Docs: install commands from PyPI:** the plugin pages show `pip install sudoo-plugin-sdk`, and the Panel API page
  and the documentation index show `pipx install sudoo-cli`, with links to both packages on PyPI and to the command
  line guide.

- **The web app's controls are shadcn/ui components** (Radix, Tailwind CSS), with the panel's look kept: buttons,
  fields, switches, tags, notes, tables, menus, dialogs and side panels. Every list to choose from opens a designed
  list (rounded, with a check mark, right to left in Arabic) instead of the browser's own; on a phone a dialog comes
  up from the bottom edge and the sidebar is a sheet. Keyboard use is kept. The design token `--accent` is now
  `--brand` (shadcn uses `--accent` for hover fills), and `BRAND_COLOR` now colours the web app as documented.

- The code of teams, adding custom domains, off-site copies and support access is no longer part of this
  repository: it comes with the premium packages. Serving and renewing the custom domains that exist stays in the
  panel. Their data stays where it was (nothing is migrated or lost), and the panel itself
  keeps serving existing custom domains, enforcing existing restrictions and locks, and removing them.

- **Panels not linked to a Sudoo.sh account have the Free plan:** one production branch on the whole panel (on top
  of `PROJECT_PRODUCTION_BRANCHES` and `MAX_PRODUCTION_INSTANCES`), and no new teams, access rules, custom domains or
  off-site backups. Nothing that exists stops: production branches above the limit keep serving, domains keep
  renewing, off-site copies already made stay. Link the panel (Settings, Marketplace) to get its plan.
- **API tokens act for their owner:** a token's permissions are now its scope's role ∩ the role of the account that
  created it, and that account's teams, project access and locked branches apply to it. Tokens created with
  `sudoo.sh create-token`, or whose creator was deleted, keep their scope's role but are kept out of restricted
  projects and branches and cannot act on locked branches. Nothing changes while no project has access rules.
- **Licence:** the panel is now licensed under the Sudoo.sh Licence Agreement 1.0 (LICENSE.md, also at
  https://sudoo.sh/legal/license) instead of the PolyForm Noncommercial License 1.0.0. Use is limited to the plans at
  https://sudoo.sh/pricing; contributions are licensed to the author as described in CONTRIBUTING.md.
- **No container limits by default:** `ODOO_MEMORY_LIMIT`, `ODOO_CPU_LIMIT`, `DB_MEMORY_LIMIT` and `DB_CPU_LIMIT`
  (2 GB, 2 cores, 1 GB, 2 cores for every instance) are replaced by the per-stage defaults, all off. A value changed
  on the Settings page becomes the default of every stage; a value in `.env` is no longer read. Instances get the
  change at their next start or restart.
- `MAIL_TEMPLATES_DIR` now replaces only the frame of the e-mails (`layout.html`); the per-e-mail template files
  (`code.html`, `alert.html`, ...) are gone, and their texts are changed on the E-mail templates page instead.
- **Settings page in tabs:** General, Instances, Odoo, Backups, Sign-in and security, E-mail, GitHub and updates,
  Marketplace and Advanced; the tab is kept in the address (`?tab=`), and tabs with unsaved or restart-pending
  changes are marked.
- The sign-in page, the package details and the examples in the documentation name the project, not a person;
  support and conduct reports go to support@sudoo.sh.
- **Moving between pages** is smoother in browsers with the View Transitions API: the sidebar and the top bar stay
  still while the page fades out (120 ms) and the new one then fades in (190 ms, rising 4 px); between an
  instance's tabs only the tab's content does. With reduced motion the fades are shorter and nothing moves, and
  other browsers change the page at once. A new page starts at its top and going back returns
  to where you were. Loading placeholders appear only after 150 ms, so quick pages never flash a skeleton or
  spinner, and a thin bar shows while a page's code is still loading. On a phone, an instance's backup buttons and
  submodules table no longer widen the page.
- **Performance** (figures, method and targets in [Performance](docs/PERFORMANCE.md); a repeatable load test in
  `perf/`):
  - The gateway passes request bodies on to Odoo as they arrive instead of reading them whole first, and answers as
    they come: four 50 MB uploads at once no longer make the panel hold 200 MB, and an upload of several gigabytes
    never sits in memory. It reads an instance's `.env` only when the file changed, reads and writes sockets in
    larger steps, and adds less time to every visit.
  - The API reads instances' `.env` files, the backup list, repository addresses and recent commits only when they
    changed (by file signature, or after a job on the instance), so the instance list, an instance's page and
    GitHub webhook deliveries no longer start git or read every file on every call.
  - The dashboard's metrics history and an instance's figures are built once per measurement for every viewer,
    and each live event is serialised once for all open tabs; documentation pages are rendered once.
  - API tokens: "last used" is written at most once a minute per token (to the minute), and replayed-request
    checks no longer slow down as calls add up.
  - The web app loads less before the sign-in page appears (no charts, no panel frame), keeps libraries in files
    of their own that browsers reuse across releases, and is served precompressed (Brotli, gzip) by Caddy; the
    frame no longer redraws on every live event.
  - The backend starts faster (the dummy password hash is made in the background), and gunicorn keeps its
    heartbeat file in memory.
- **Answers of another server's agent are never pages of the panel:** a response the servers package marks as
  passed on from another server (`X-Sudoo-Forwarded`, removed before it is sent) gets a sandboxed
  `Content-Security-Policy` with no script (`default-src 'none'; ...; sandbox`), whatever its content type.
- **Codes are typed in boxes built on shadcn's `input-otp`** (the second factor at sign-in, and confirming the
  authenticator app or the e-mail code in Account). Six boxes grouped 3 + 3, now one field underneath with one label
  (`autocomplete="one-time-code"`, numeric keyboard), so code suggestions, password managers and pasting the whole
  code work as with a plain field; digits run left to right in Arabic. A typed digit pops in, a wrong code empties and
  shakes the boxes (now in Account too), no motion when less is asked for.

### Fixed

- **Restoring into a new instance right after its database starts:** on a new database volume, PostgreSQL's image
  first runs a temporary server that answers on its socket and then stops, so loading a backup into a new instance
  (an instance made from a backup, a move to another server) could fail with "No such file or directory" at random.
  The panel now waits until the database answers over TCP inside its container (the real server).
- **Several servers:** a move that fails and is rolled back says so in the job's error ("runs on <server> again")
  instead of the general hint; `GET /api/v1/backups?instance=<name>` lists the backups of an instance of another
  server from that server.
- **Web app dependencies:** `minimatch`, used only by the shadcn command line tool, is held at 11.0.1 or later
  (GHSA-g3hv-75wg-m249, a denial of service through crafted patterns).

- **Panel polish:** recent commits show when they were made in the reader's language ("3 hours ago", in Arabic too),
  with the full date and time on hover, the short hash linked to the commit (or copied) and the author
  (`recent_commits[].when` is now an ISO time in UTC, with `full_sha`). Switching e-mail templates no longer flashes
  "Unknown placeholders" from the previous one. One thin scrollbar everywhere, as on the websites. Moving between
  Settings tabs keeps the title and the tabs still, with a "Settings › tab" breadcrumb. A back-to-top button on long
  pages, and a "Back to website" link in the demo's banner.

- **Page transitions:** moving between pages no longer shows both pages' titles and introductions on top of each other
  for a moment (they were cross-faded in place): the old page now fades out completely before the new one fades in,
  and between an instance's tabs only the tab's content fades ([Design](docs/DESIGN.md#6-motion)).
- **A new instance showed "This page does not exist"** after **Create**, for as long as its files did not exist
  (minutes when the Odoo image had to be downloaded first), and the page did not recover. An instance now answers
  from the moment its creation is accepted, with status `creating` (listed too, with the creation job as
  `current_job` and its steps); its page shows the creation live (status, steps, progress and technical log, or
  "Waiting to start" while another job on the name finishes) and becomes the instance's page when it succeeds. A
  failed creation shows its error, the step where it stopped and a way back, and the API answers 404 again while the
  job stays readable ([Panel API](docs/PANEL_API.md#instances-jobs-and-actions-in-detail)). Creating an instance now
  starts by downloading the Odoo and PostgreSQL images, in a step of its own ("Downloading Odoo 19.0 image", or
  "Checking for a newer ..." when the image is already on the server), and the log says how far the download is
  every 10 seconds while Docker writes nothing; when the check fails but the image is on the server, that copy is
  used. The new setting `PREPULL_IMAGES` (off by default) downloads the images of every offered version in the
  background, so the first instance of a version does not wait for it ([Configuration](docs/CONFIGURATION.md)).

- **GitHub App and organisations:** a private GitHub App can be installed only on the account that owns it, so an app
  created on a personal account could never read a company organisation's private repositories, and creating an
  instance from one failed with advice about deploy keys. **Connect GitHub** now asks whose repositories the instances
  use and explains this, recommending an app created under the organisation (by one of its owners). The panel reads
  the app's installations from GitHub by itself (at most once a minute, when the GitHub access page opens and before
  a repository check), so installations made on GitHub are found without **Refresh**. When a repository cannot be
  read, the New instance page and the failed job say what applies, with a button to fix it: the app belongs to
  another account, is not installed on the owner, is suspended, or the repository is not among its selected ones;
  the deploy-key advice is given only when no app is connected. The access report gains `fix`
  ([Panel API](docs/PANEL_API.md)); the recommended setup is in the
  [Administrator guide](docs/ADMIN_GUIDE.md#which-account-should-own-the-app).
- **No border around the Instances ring on the dashboard.** Its box was named `ring`, which is also a Tailwind
  utility (a 1px shadow in the text colour), so a dark frame was drawn around the chart, in light and dark mode and in
  the demo. The box is now `donut`.

### Security

- **Several servers:** a backup of an instance on another server is deleted, downloaded or restored (also into
  another instance) only by those who may manage backups in that instance's project and branch, as on one server;
  the panel checks it before passing the request on, and the other server refuses a backup of a project's instance
  the panel did not check. An instance moved to another server keeps the identity the panel has on record for it
  (its `INSTANCE_ID` and project), never what a backup's manifest or the other server says; the panel names it when
  it plans the instance. Another server gets GitHub App tokens only for the repositories of the instances the panel
  itself placed or moved there. A server's agent loads only premium packages bound to the panel it joined, as that
  panel states over its signed channel, and checks bindings against its clock but never earlier than the latest time
  the panel signed.
- **Project and branch access:** creating or rebuilding a staging instance from production needs the right to
  restore production's instance, so a restricted production branch keeps its data from people it does not name; a
  push rebuilds staging from production only when everyone who may open the staging instance may also do so in
  production (otherwise it only brings the new code). Backups record their instance's project and branch, which keep
  applying once the instance is deleted (list, download, delete, restore); such a backup taken by an earlier version
  is only for those from whom no project is hidden.
- **Database upgrades:** an upgrade's test instance is the very instance its test made (its creation time and
  project are recorded); deleting it forgets it, so a later instance given the same name is never treated as the
  test instance and never receives a copy of production on a re-run.
- **Stages:** moving an instance or a branch out of production needs `instances.delete`, and a lifetime sent with
  the stage change is weighed with the new stage. Switching a production instance to another branch (the new branch takes
  the earlier one's place in production unless another production instance stays on it), promoting an upgrade onto
  its upgrade branch and connecting a repository to a plain production instance keep to the project's and the
  plan's production-branch limits (409).
- **Instance files:** `.env` lines end only at line feeds, and values with C1 control characters or the Unicode line
  and paragraph separators are refused, so an Odoo administrator login read from a database cannot add keys.
- **Signed installer:** the release workflow now builds `sudoo-install.sh` from a pinned commit of the installer's
  repository and signs it keylessly with Sigstore (`sudoo-install.sh.sigstore.json`), as it already did for
  `compose.yaml`; no maintainer login signs anything. `sudoo-install update` verifies a newer release's installer
  against exactly `https://github.com/Sudoo-sh/sudoo.sh/.github/workflows/release.yml@refs/tags/v<version>` when
  `cosign` is installed and stops on a missing or failing signature. Every GitHub Action in the workflows is pinned
  by commit.
- **No default Odoo admin password after an update:** when `/opt/odoo/manager/.env` still has
  `ODOO_ADMIN_PASSWORD=admin`, the update replaces it with a random value (the old `.env` is in the update's backup).
  Existing instances keep their password until it is changed in the panel.
- **Least privilege for connected apps:** an `instances` token acts as the new role Connected app, which only a
  token can have (`instances.view`, `instances.create`, `instances.update`, `instances.operate`,
  `instances.delete`), and may call only the endpoints a connected app needs; other actions, `from_backup`,
  `without_backup` and a shorter lifetime are refused with 403 and audit-logged. Such a token no longer needs the
  `write` scope, which acts as an Administrator.
- Requests per minute are counted per API token, whoever it acts for, so `X-Sudoo-Acting-For` cannot multiply a
  token's limit.
- **Instance files:** `.env` holds one line per key: values with control characters are refused, and an Odoo
  administrator login read from a database that is not a single plain line is not recorded. The Enterprise mount of
  a hardened instance comes from the panel's record only, and only the instance's own folder and the Enterprise
  source's folders may be mounted. The filestore restore script takes its folder as an argument.
- **Backups belong to an instance, not a name:** new instances get an `INSTANCE_ID`, written into every backup.
  A backup of an earlier instance with the same name counts as another instance's (needs `backups.manage`, is
  neutralised, is not "the latest backup").
- **Lifetime and deletion:** making an instance expire sooner needs `instances.delete`. With `instances.delete` and
  `backups.manage`, an instance can be deleted even when its backup fails; after three failed automatic deletions
  it is switched off instead. Creations in progress count toward the instance limits.
- **Sessions and accounts:** session versions are random, so an account re-created under the same name never
  accepts an old cookie; signing out ends the session on the server; replacing a second factor needs the password
  and ends other sessions, as does changing the sign-in e-mail; an e-mail another account uses is refused.
- **Audit log:** secret settings are recorded as `KEY=(set)`; values written by earlier versions are removed on
  upgrade. Rotate the SMTP password and the GitHub webhook secret if administrators or write tokens could read the
  log.
- **Live events:** at most 8 streams per account or token (429); streams end when their token is revoked or their
  session ends; the web app reconnects with backoff.
- **Jobs:** a step's timeout holds even for a command that prints nothing; the command's process group and its
  `docker compose run` container are stopped.
- **Credentials in logs:** user names and passwords in addresses are masked in job logs; `ENTERPRISE_GIT_URL` with a
  password is refused.
- **Plugins:** packages with Python metadata or `.pth` files are refused, and a plugin cannot provide another
  plugin's entry points.
- **Gateway:** request headers must arrive within `GATEWAY_HEADER_TIMEOUT_SECONDS` (30), with connection caps per
  instance and overall (`GATEWAY_MAX_CONNECTIONS`, `GATEWAY_MAX_CONNECTIONS_TOTAL`). Backups copy filestore files in
  pieces instead of reading them whole.
- Gateway: headers named in `Connection` (and `Proxy-Connection`) are removed both ways, like the other hop-by-hop
  headers; repeated request headers are passed on instead of only the last one; the panel's cookie is removed from
  every `Cookie` header a browser sends (HTTP/2 splits them), not only from one.
- Gateway: `X-Forwarded-For` ends with the address the gateway can vouch for (Cloudflare's `CF-Connecting-IP`, or
  the connecting address with `host-ports`), and `X-Forwarded-Proto` and `X-Forwarded-Host` are always set by it.
  Before, with `host-ports`, a visitor could send their own `X-Forwarded-For` and Odoo (in proxy mode) believed it,
  for example to get around Odoo's sign-in limits per address.
- Gateway: new settings `GATEWAY_MAX_UPLOAD_MB` (2048), `GATEWAY_IDLE_TIMEOUT_SECONDS` (120) and
  `GATEWAY_WEBSOCKET_MAX_MESSAGE_MB` (16), also on the Settings page. WebSocket messages had no size limit, so one
  visitor could make the panel process hold a message of any size; a request body that stops arriving now frees
  the connection; the gateway no longer asks Odoo for gzip on behalf of visitors that did not ask for it.
- Web service: Caddy gives a request 10 s for its headers and 30 s for its body, closes idle connections after 2
  minutes, and refuses bodies over 1 MB for the backend before they reach it.
- Sign-in throttling keeps only failures: a flood of sign-ins or API calls under made-up names or from many
  addresses can no longer fill the panel's memory.
- **Folders shared with the gateway and the mail catcher:** the panel no longer follows a link placed in
  `GATEWAY_DIR` or `MAIL_CATCHER_DIR`. Files there (routes, certificates, challenges, the catcher's settings) are
  written to a temporary file with a random name, created only when nothing is at that name, and moved into place;
  modes are set on the folder or socket itself; caught e-mails are read, pruned and removed only inside their own
  mailbox, and only plain files are read. Private files elsewhere are written the same way.
- **Releasing a caught e-mail** sends it only to the address typed: `Resent-*` headers written by the instance are
  removed, and the SMTP envelope is set by the panel (its own address to the typed one) instead of being taken from
  the message's headers.
- **Managed subdomains:** a name Sudoo.sh answers with must end in its announced base domain, and it never replaces
  a domain the server already has (an instance's custom domain); such an answer is shown as a problem instead.
- **Premium keys:** a revoked premium key stays revoked when the keys a release ships change. Bindings and packages
  are signed with separate keys: a package is accepted only with a premium signing key's signature, a binding only
  with a binding key's (one the release ships, `PREMIUM_BINDING_PUBLIC_KEYS` on a test panel, or one a premium
  signing key endorsed in Sudoo.sh's list with `"role": "binding"`), so a binding key cannot sign a package.
  A server's agent that joins a panel learns the same way: the panel's list of packages for agents carries Sudoo.sh's
  premium keys (`"keys"`), which the agent applies before installing, so a binding key Sudoo.sh rotated is trusted
  when a premium signing key the agent already trusts endorsed it, and never on the panel's word alone.
- **Teams:** adding members to a team needs, except for super admins, the right to change the access of every
  project and branch whose grants name the team, and to be allowed by every branch lock that lets it through. A
  team shows only the projects the person reading it may see.
- **Alert webhooks:** in Slack, Discord and Teams the alert's words (which can come from a failed job's output) are
  shown as written: they no longer mention a channel (`<!channel>`, `@everyone`) or form a link with another label.
- **Sudoo.sh support stays within its scope:** a support grant limited to chosen projects or instances no longer opens
  instances outside every project (credentials, logs, actions, shells), and does not create projects or instances
  outside one; a grant for everything, or one that names the instance, still does.
- **Restricted branches stay restricted:** changing the access of a project (`PUT /projects/<id>/access`) refuses
  (403) to add, change or remove the rule of a branch the caller does not manage (`projects.access` in that branch).
- **New instances in a branch need access there in every way:** connecting a repository to a plain Odoo instance
  needs `instances.create` in the branch of the project it joins, and a database upgrade test needs it in the upgrade
  branch; running an upgrade test again needs `instances.restore` on its test instance, so a locked branch stays
  locked.
- **Live job logs:** `job.output` events carry the job's instance, and a job event whose instance the panel cannot
  tell (another server's) goes only to callers from whom nothing is hidden.
- **Automatic copies of a restricted production** into staging also count API tokens (those whose owner is gone too)
  and active support grants (the support package's `active_users` hook) as people who could open the copy.
- **Second factors:** adding a second factor next to one already set up needs the password, as replacing one does.
- **API tokens created by a token** belong to the same account (they follow its role and access); a token whose
  account was deleted cannot create tokens.
- **Premium and hub keys:** a key list never trusts an expired key again, never makes a retiring key active again or
  extends its end, and a key endorses another only while it is usable itself.
- **Plugins:** the module-name check also covers `src/<name>.py` and folders without `__init__.py`, and premium
  packages go on the module path before plugins.
- **Shared folders:** certificates in the gateway's folder (also those of managed names that go with a move) and the
  mail catcher's `catcher.json` are read, written and removed without following a link, and are read only as regular
  files of bounded size (a FIFO planted there no longer blocks instance starts).
- **Premium keys shipped:** the panel now trusts Sudoo.sh's premium release key (`4f4f3c18cd19ac11`) and the hub's
  binding key (`20aded7fa2a24bd4`) out of the box (`SHIPPED_PREMIUM_KEYS`, `SHIPPED_PREMIUM_BINDING_KEYS`), so premium
  packages install on a new panel without any key setting.

## [1.0.0] - 2026-11-14

### Added

- **Prebuilt, signed images:** every version tag publishes `ghcr.io/sudoo-sh/sudoo-panel` and
  `ghcr.io/sudoo-sh/sudoo-web` for linux/amd64 and linux/arm64 (tags `1.2.3`, `1.2`, `1`, `latest`), with an SBOM and
  provenance attestation, signed with Sigstore (cosign, keyless). The documentation is inside the panel image. The
  release carries `compose.yaml` with the images pinned by digest, `env.example` and `SHA256SUMS`. Every commit on
  `main` publishes `edge` and `sha-<commit>` images.
- **One-file installer:** `curl -fsSL https://github.com/Sudoo-sh/sudoo.sh/releases/latest/download/sudoo-install.sh | sudo bash`.
  It checks the server first (each problem with its fix), installs Docker and other missing programs only after
  asking ([y]es / [n]o / [a]ll, `--yes` for scripts), and runs the release's images. It stays on the server as
  `sudoo-install` with `check`, `update`, `update --rollback`, `update --version edge`, `status` and `uninstall`
  (`--purge`). An update replaces only `sudoo-panel` and `sudoo-web`; instances and connectors are never touched.
- **Manual installation** with the release's `compose.yaml` (docs/ADMIN_GUIDE.md), and **from source** with
  `docker compose build` (README).
- **Hardened instance containers:** each instance's `odoo` and `db` run with `no-new-privileges`, every Linux
  capability dropped except the few PostgreSQL's entry point needs (Odoo gets none), read-only system files (only
  the data volumes and in-memory `/tmp` are writable; `config/` and the add-ons are mounted read-only), an init
  process, rotated logs, process, memory and processor limits (`ODOO_MEMORY_LIMIT`, `ODOO_CPU_LIMIT`,
  `DB_MEMORY_LIMIT`, `DB_CPU_LIMIT`, `CONTAINER_PIDS_LIMIT`, `CONTAINER_LOG_MAX_SIZE`, `CONTAINER_LOG_MAX_FILES`;
  Settings, Instance containers), and the database on an internal network only (no port, no way out, not
  reachable from other instances or, on Docker 28+, from the server). Images are pinned by digest at creation;
  **Update Odoo and PostgreSQL images** (action `update-images`) refreshes them. The compose file is rendered from
  a fixed list of keys, refuses anything else (extra keys, more capabilities, ports off `127.0.0.1`, the Docker
  socket, writable folders from the server), holds its values literally and is run without `.env`. Instance folders
  are mode 700, `.env` and the compose file 600, `odoo.conf` 600 and owned by the Odoo image's user. Existing
  instances get all this the next time they start or restart through the panel; running ones are not restarted for
  it. New Cloudflare connectors are hardened too; existing ones are left as they are (their links would change).
- **Changes made by hand are found and undone:** every 20 seconds the panel compares each instance's files and
  containers (`docker inspect`: image, capabilities, privileges, mounts, networks, ports, environment, labels,
  limits, restart policy) with what it applied, and looks for containers that pretend to belong to an instance. A
  difference goes to the audit log, shows as a **Changed outside the panel** banner and is e-mailed to super admins.
  With `DRIFT_ACTION=restore` (default) the panel then backs up the database (new backup kind `before-repair`) when
  its container is affected, writes its own files back, stops strange containers and recreates the affected ones;
  `warn` only reports, with a **Restore the panel's configuration** button (action `repair`). Connectors and `.env`
  are only ever reported. See [Security](docs/SECURITY.md#10-instance-containers).

- **Daily backups:** once a day (`DAILY_BACKUP_TIME`, default 00:00, in `TIMEZONE`), every instance that was used
  since its last daily backup is backed up. Each instance keeps only its latest daily backup; they go when the
  instance is deleted. Settings: `DAILY_BACKUPS`, `DAILY_BACKUP_TIME`, `TIMEZONE` (Settings, Backups).
- **Restore from the instance's page:** a Backups card with "Back up now", "Restore the latest" (with its date) and
  every backup of the instance. A restore saves the current state first ("before a restore"), then replaces the
  database and the filestore and starts Odoo. New permission `instances.restore` (maintainers and up) and action
  `POST /api/v1/instances/<name>/actions/restore`.
- **Backups anywhere:** "Restore another backup…" on an instance's Backups card puts any instance's backup of the
  same Odoo version into it (picker grouped by instance, other versions greyed out with the reason), loaded under the
  instance's database name and neutralised (Odoo's `neutralize` on 16+, otherwise mail servers and scheduled actions
  off). "Start from a backup" on the New instance page (`from_backup` in `POST /api/v1/instances`) starts a new
  instance with a backup's data, installing only the repository's modules it lacks. In both, the copied
  administrator gets the instance's admin password and the Access tab shows its login. Both need
  `instances.restore` and `backups.manage`. `GET /api/v1/backups` now shows each backup's Odoo version and edition.
- **Rollback after a restore:** the state before a restore is kept for `ROLLBACK_HOURS` (default 24, Settings,
  Backups), with a "Rollback to before the restore" banner on the instance's page and action
  `POST /api/v1/instances/<name>/actions/rollback`. A rollback saves the current state as a new kind,
  `before-rollback`, and never replaces the snapshot it restores; expired snapshots are removed automatically.
- **Dashboard charts:** a one-hour line inside every figure card, and charts for what the cards do not show:
  requests and errors of all instances, instances by state, response time, and the instances using the most
  processor, memory or disk.
- **Passwords typed by an administrator:** new accounts and password resets can generate a password or take one typed
  by the administrator, checked live with a strength meter; optionally without asking the person to change it.
- **A new logo,** the same everywhere: Odoo's round "o" followed by a text cursor.

- **One-command install:** `curl -fsSL https://raw.githubusercontent.com/Sudoo-sh/sudoo.sh/main/get.sh | sudo bash`
  installs Docker if needed, downloads the latest release and runs the installer.
- **Account profiles** (first and last name, e-mail, phone), editable on My account and by administrators.
- **New endpoints:**
  - `GET/POST /api/v1/setup`, `GET /api/v1/roles`, `PATCH /api/v1/users/<name>`, `PATCH /api/v1/account`;
  - `GET /api/v1/docs` and `GET /api/v1/docs/<path>`;
  - `POST /api/v1/server/restart` and `POST /api/v1/settings/test-email`;
  - `sudoo.sh setup-code`.
- **Sign-in codes in e-mails** can be selected with one tap.
- **A design guide** (`docs/DESIGN.md`) explaining the tokens, type, materials and motion, and how to restyle
  Sudoo.sh.

- **A new web app** (`web/`): React, TypeScript and SCSS, built with Vite and served by Caddy as its own container
  (`sudoo-web`) on the panel's port, using only `/api/v1`. Every page is new:
  - sign-in with the second step (six-box code entry, e-mail resend);
  - instances with live status, resource figures, sparklines and job progress;
  - each instance with live charts for the last hour, activity with a live log, code, Odoo log, settings and
    credentials;
  - a guided **New instance** with repository checks, branch list, name preview and quota warnings;
  - **Settings** with save and reset, accounts, API tokens, backups, GitHub access, audit log, and **My account**
    with authenticator-app setup by QR code.

  It has light and dark themes, page transitions, and an accent colour from `BRAND_COLOR`. The backend moves to
  `127.0.0.1:API_PORT` (9002); the panel's link does not change.
- E-mails in HTML, in the style of Odoo's own (white card, title and product name, code box, button, footer), with
  a plain-text version. Sign-in codes say when, from which address and browser they were asked for. Templates can
  be replaced with `MAIL_TEMPLATES_DIR`; `BRAND_COLOR` sets the accent colour (also on the Settings page).
- `sudoo.sh test-email ADDRESS` checks the mail settings; Gmail setup in docs/CONFIGURATION.md.
- The pages, documentation and installer say **Sudoo.sh**; the command is `sudoo.sh` (`sudoo` still works).
- The panel's own data (accounts, API tokens, audit log, instance state) is kept in SQLite
  (`/opt/odoo/manager/sudoo.db`) through a storage plugin (`STORAGE`); the JSON files of earlier versions are moved
  in on the first start and kept as `*.migrated`.
- Second factors at sign-in: authenticator apps (`totp`) and e-mail codes sent from your own mailbox over SMTP
  (`email`, `SMTP_*`, `MAIL_FROM`). `REQUIRE_SECOND_FACTOR` (`none`, `admins` by default, `everyone`, also on the
  Settings page) makes one compulsory. New API: two-step `POST /api/v1/session`, `/api/v1/account` and its second
  factors, and `DELETE /api/v1/users/<name>/second-factors` for a lost phone.
- Plugin interfaces for sign-in (`sudoo.auth`, e.g. LDAP), second factors (`sudoo.second_factors`, e.g. SMS),
  e-mail (`sudoo.mailers`), storage (`sudoo.storage`) and rate limiting (`sudoo.rate_limiters`).
- Request limits per user, token or address (`RATE_LIMIT_READS_PER_MINUTE`, `RATE_LIMIT_CHANGES_PER_MINUTE`) with
  IETF `RateLimit-*` headers and `Retry-After`.
- Instance limits: `MAX_INSTANCES`, `MAX_INSTANCES_PER_USER` and `CREATE_COOLDOWN_MINUTES`, also on the Settings
  page; `GET /api/v1/instance-quota`; instances record who created them (`CREATED_BY`).
- `LICENSE.md` carries the copyright holder's Required Notice; the README explains commercial licences.
- Metrics for the server and every instance, with one hour of history: CPU and memory (as a share of the limit),
  requests per minute, error rate and response times (average and 95th percentile) measured by the gateway,
  uptime and disk use; `GET /api/v1/metrics`, `/metrics/history` and `/instances/<name>/metrics`, and in every
  `metrics` live event. Instances show them under `usage`.
- Jobs show their progress as a percentage (`progress_percent`) when the number of steps is known (creating,
  deleting, restarting and starting instances).
- One API for everything: every function of the panel is now in `/api/v1` (sessions, accounts, API tokens, backups,
  deploy keys, repository checks, job logs, instance credentials, server figures). The panel's web app can use it
  with its session cookie and CSRF token; other systems keep using tokens and signatures.
- Live events: `GET /api/v1/events` pushes every change (job progress and log, instance status, resource figures,
  settings) as Server-Sent Events, and resumes after a lost connection with what was missed.
- Settings page support: administrators change behaviour settings (pause, lifetime, polling, sessions, contact,
  versions) while the panel runs, through `GET/PATCH /api/v1/settings`; changes take effect at once and are kept on
  top of `.env`, and a reset brings back the `.env` value.
- `AUTO_PAUSE`, `AUTO_UPDATE` and `AUTO_UPGRADE` set the automation switches of new instances (all on, as before);
  the create request can set each one.
- `EVENTS_PORT` (9001): local port of the live event stream.
- The example client follows live events (`api.events()`).

- API answers follow common conventions: `{"data", "meta"}` envelopes, RFC 9457 problem details for errors
  (`application/problem+json`), `202 Accepted` with `Location` for background jobs, ISO 8601 times, pagination
  (`limit`, `offset`), `X-Request-ID` on every answer, and `links` on every resource.

- Plugins for what differs between servers, loaded through Python entry points and chosen in `.env`
  ([docs/PLUGINS.md](docs/PLUGINS.md)):
  - exposure: `cloudflare-quick` (as before) or `host-ports` (open ports, fixed addresses), set by `EXPOSURE`;
  - Enterprise add-on source: `folder` with any naming (`ENTERPRISE_PATH=/data/ent-{major}`), `git` with one branch
    per version, or `none`, set by `ENTERPRISE_SOURCE`.
- Any Odoo version: `ODOO_VERSIONS=auto` offers every published version from `ODOO_MIN_VERSION`.
- New settings for the Odoo and PostgreSQL images and all ports; full reference in
  [docs/CONFIGURATION.md](docs/CONFIGURATION.md).
- `sudoo` command (replaces `manage.py`), with `config` to show the effective settings and plugins.
- Update triggers as plugins (`UPDATE_TRIGGERS`, several at once): `polling` (as before) and `github-webhook`
  (updates within seconds of a push, verified with GitHub's signature).
- API for other systems at `/api/v1`: list, read, create, change, run actions on and delete instances, follow jobs.
  Each request needs an API token and an HMAC-SHA256 signature (timestamp, nonce, method, path, body); read and
  write scopes; tokens managed under **API tokens** or with `sudoo create-token`
  ([docs/PANEL_API.md](docs/PANEL_API.md)). A reference client is in `examples/`.
- Test suite (pytest), pre-commit hooks (black, ruff, mypy, shellcheck, uv.lock) and CI running them on every pull
  request.

### Changed

- **Servers no longer build the images or keep the source code.** `get.sh`, `install.sh` and `check-server.sh` are
  gone; servers installed with them move to the images with `sudoo-install update` (same containers, folders and
  `.env`; the source files and `/opt/sudoo.sh-kit` are removed afterwards and kept in the backup).
- `compose.yaml` has health checks for both services; settings in `.env` that the template does not know are kept.

- **The logo follows the theme:** the favicon and the status pages' icon switch to the graphite tile in dark
  mode, and the README shows the dark animated mark there.
- **TRADEMARKS.md:** what you may do with the name, logo and badges; the licence covers the code only.
- **The logo is redrawn:** a plum ring with a dot and a text cursor on a white tile (light plum on graphite in dark
  mode), in the app, favicon, status pages, e-mails and README; the README shows it with a blinking cursor. The
  repository moved to the Sudoo-sh organization and every link points there.
- **Sign in with the e-mail address.** Every account has a unique e-mail address; the user name is made from it and
  still works. First-run setup no longer asks for a user name.
- **Super admins can be edited,** including your own account; the last super admin stays one.
- **Stronger password rules** (NIST SP 800-63B): sequences such as 12345 or qwerty, repeated characters and the
  person's own name or address are refused, in the browser and on the server.
- **Menus open above the page,** so a list never cuts them off, and upwards near the bottom of the window.
- **The unsaved-changes bar on the Settings page follows the theme.**
- **The web app builds with Node.js 26, the current LTS release** (image, CI and `engines`). Dependabot proposes
  only LTS (even-numbered) Node majors.
- **A redesigned interface** ([docs/DESIGN.md](docs/DESIGN.md)):
  - the system font with size-specific tracking;
  - graphite neutrals with Odoo's plum as the single accent;
  - a translucent sidebar and top bar;
  - presses that answer at once; menus that grow from their trigger; dialogs that materialize in the centre;
  - a job drawer and toasts that leave the way they came; a sliding segmented control; quick cross-fades
    between pages;
  - themes that fade instead of flashing;
  - support for reduced motion, reduced transparency and higher contrast.
- **The live charts use Chart.js,** updated in place as each sample arrives.
- **Faster measurements:** every 5 seconds (`METRICS_INTERVAL_SECONDS`), from a continuous `docker stats` stream.
  Git details are read at most once a minute and right after a job.
- **No status badge:** a small "Reconnecting" notice appears only when the connection is lost.
- **Five roles** replace administrator and sync operator: super admin, administrator, maintainer, developer and
  viewer, each a set of named permissions checked on every request. Existing accounts are renamed automatically
  (administrator to super admin, sync operator to developer).
- **No default accounts:** the installer prints a one-time setup code, and the first visit creates your own
  account (name, e-mail, phone, password).
- **Generated passwords** (new accounts, resets) must be replaced at the first sign-in.
- **Almost every setting can be changed on the Settings page,** including the e-mail account:
  - secrets are stored encrypted;
  - settings that choose plugins apply after **Restart the panel**;
  - folders, ports, the exposure and the storage stay in `.env`.
- **The documentation is shown on the web app's Help pages,** from the same files as on GitHub.
- **The previous pages and the internal `/api/*` are removed;** everything uses `/api/v1`.

- Dependencies are installed with uv from `uv.lock` instead of Alpine packages; the image is based on
  `python:3.12-alpine`.
- Settings are typed and checked at start-up (pydantic-settings): a wrong value stops the panel with a clear message.
- Code moved to a `src/` layout with subpackages (`core`, `instances`, `repos`, `exposure`, `addons`, `web`), type
  hints on every function, formatted with black.
- `ADMIN_CONTACT_NAME` defaults to "the administrator".

### Renamed

- The project is now **Sudoo** (`sudo` + `Odoo`), the self-hosted counterpart of Odoo.sh: repository
  `sudoo.sh`, Python package and command `sudoo`, containers `sudoo-panel` and `sudoo-connector-<name>`,
  API tokens `sudoo_...`, signature headers `X-Sudoo-*`.
- New sudoo.sh logo (light and dark) and social preview in `docs/images/brand/`, shown at the top of the
  README; the remaining `odoo-sudoo` folder names in the README, CONTRIBUTING and the Administrator guide now say
  `sudoo.sh`.

### Fixed

- **Live container figures work with Docker 29:** the `docker stats` stream ends its lines with a terminal code
  that stopped the reader, so per-instance processor and memory figures were missing. A line it cannot read is now
  skipped instead of restarting the stream.

### Upgrading

Run `install.sh` as usual. It replaces the old `manager/` files, adds the new settings to `.env` with their
defaults and keeps your values. `ODOO_VERSIONS` keeps its current value; set it to `auto` to offer every version.
Use `sudoo` instead of `python3 manage.py` in commands.

## [0.1.0] - 2026-11-11

### Added

- Web panel that runs many independent Odoo 18, 19 and 20 instances (Community and Enterprise) on one Docker server.
- Instance creation from a GitHub repository and branch, with generated names, databases, ports and passwords.
- One public https link per instance, with no open incoming port.
- GitHub sync every 2 minutes, upgrading only changed modules; submodule update, add and remove.
- Read-only deploy keys per private repository, stored encrypted with AES-256-GCM.
- Auto-pause after 6 hours without visits, and wake-up on the next visit.
- Instance lifetime with automatic Odoo-format backups before any deletion.
- Administrator and sync operator roles, sign-in throttling and an audit log.
- Server and per-instance resource monitoring.
- Documentation in `docs/`, also shown inside the panel.
- Contributor files: contributing guide, security policy, code of conduct, issue and pull request templates, continuous integration and Dependabot.

[Unreleased]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.21.2...HEAD
[3.21.2]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.21.1...v3.21.2
[3.21.1]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.21.0...v3.21.1
[3.21.0]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.20.0...v3.21.0
[3.20.0]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.19.0...v3.20.0
[3.19.0]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.18.1...v3.19.0
[3.18.1]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.18.0...v3.18.1
[3.18.0]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.17.1...v3.18.0
[3.17.1]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.17.0...v3.17.1
[3.17.0]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.16.0...v3.17.0
[3.16.0]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.15.1...v3.16.0
[3.15.1]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.15.0...v3.15.1
[3.15.0]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.14.0...v3.15.0
[3.14.0]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.13.1...v3.14.0
[3.13.1]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.13.0...v3.13.1
[3.13.0]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.12.1...v3.13.0
[3.12.1]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.12.0...v3.12.1
[3.12.0]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.11.7...v3.12.0
[3.11.7]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.11.6...v3.11.7
[3.11.6]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.11.5...v3.11.6
[3.11.5]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.11.4...v3.11.5
[3.11.4]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.11.3...v3.11.4
[3.11.3]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.11.2...v3.11.3
[3.11.2]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.11.1...v3.11.2
[3.11.1]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.11.0...v3.11.1
[3.11.0]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.10.3...v3.11.0
[3.10.3]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.10.2...v3.10.3
[3.10.2]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.10.1...v3.10.2
[3.10.1]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.10.0...v3.10.1
[3.10.0]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.9.9...v3.10.0
[3.9.9]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.9.8...v3.9.9
[3.9.8]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.9.7...v3.9.8
[3.9.7]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.9.6...v3.9.7
[3.9.6]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.9.5...v3.9.6
[3.9.5]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.9.4...v3.9.5
[3.9.4]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.9.3...v3.9.4
[3.9.3]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.9.2...v3.9.3
[3.9.2]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.9.1...v3.9.2
[3.9.1]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.9.0...v3.9.1
[3.9.0]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.8.9...v3.9.0
[3.8.9]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.8.8...v3.8.9
[3.8.8]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.8.7...v3.8.8
[3.8.7]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.8.6...v3.8.7
[3.8.6]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.8.5...v3.8.6
[3.8.5]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.8.4...v3.8.5
[3.8.4]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.8.3...v3.8.4
[3.8.3]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.8.2...v3.8.3
[3.8.2]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.8.1...v3.8.2
[3.8.1]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.8.0...v3.8.1
[3.8.0]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.7.2...v3.8.0
[3.7.2]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.7.1...v3.7.2
[3.7.1]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.7.0...v3.7.1
[3.7.0]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.6.0...v3.7.0
[3.6.0]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.5.0...v3.6.0
[3.5.0]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.4.1...v3.5.0
[3.4.1]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.4.0...v3.4.1
[3.4.0]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.3.4...v3.4.0
[3.3.4]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.3.3...v3.3.4
[3.3.3]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.3.2...v3.3.3
[3.3.2]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.3.1...v3.3.2
[3.3.1]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.3.0...v3.3.1
[3.3.0]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.2.0...v3.3.0
[3.2.0]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.1.1...v3.2.0
[3.1.1]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.1.0...v3.1.1
[3.1.0]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.0.1...v3.1.0
[3.0.1]: https://github.com/Sudoo-sh/sudoo.sh/compare/v3.0.0...v3.0.1
[3.0.0]: https://github.com/Sudoo-sh/sudoo.sh/compare/v1.0.0...v3.0.0
[1.0.0]: https://github.com/Sudoo-sh/sudoo.sh/compare/v0.1.0...v1.0.0
[0.1.0]: https://github.com/Sudoo-sh/sudoo.sh/releases/tag/v0.1.0
