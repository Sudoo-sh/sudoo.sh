# Configuration

**Audience:** administrators of the server.
**Covers:** every setting of the panel, with its type, default, meaning, and where and when it can be changed.

The defaults are environment variables, kept in `/opt/odoo/manager/.env` on the server
([.env.example](../.env.example) is the template). **Almost every setting can also be changed on the panel's
Settings page** by a super admin (or with `PATCH /api/v1/settings`, see [Panel API](PANEL_API.md#7-settings)). Such
a change is kept in `/opt/odoo/manager/settings.json` on top of `.env`; **Use .env** on the page brings back the
`.env` value.

The **Applies** column of each table says how a change takes effect:

| Applies | Changed where | Takes effect |
| :--- | :--- | :--- |
| **live** | Settings page or `.env` | On the Settings page: at once, without a restart. |
| **restart** | Settings page or `.env` | These settings choose plugins. On the Settings page: after **Restart the panel** (Settings, Advanced), which stops only the backend for a few seconds and is refused while jobs run. |
| `.env` only | `.env` only | Folders, ports, the proxy's address and the storage, which the web service and the containers read too. The Settings page lists them, read-only, under **Advanced**, **Server**. |

A change made in `.env` itself (any class) applies when the containers are recreated:
`cd /opt/odoo/manager && docker compose up -d`. A value changed on the Settings page wins over `.env` until it is
reset with **Use .env**.

* Names are not case sensitive. A wrong value in `.env` (for example `IDLE_HOURS=soon`) does not stop the panel: that
  setting takes its default, and the administrators see a banner naming the setting and why (never the value). On the
  Settings page a wrong value is refused with the same message.
* See what the panel actually uses: `docker exec sudoo-panel sudoo.sh config`.
* The settings are defined in `src/sudoo/config.py` (the lists `EDITABLE`, `RESTART` and `SECRET`); a test fails when
  one of them is missing here.
* Secret settings (`SMTP_PASSWORD`, `ODOO_ADMIN_PASSWORD`, `GITHUB_WEBHOOK_SECRET`, the alert webhooks' addresses
  and secrets) are write-only on the Settings
  page: it only shows whether they are set. Changed there, they are stored encrypted with the vault key
  ([Security](SECURITY.md#4-stored-secrets-the-vault)).

---

## Contents

1. [Contact](#contact)
2. [Odoo](#odoo)
3. [Instance containers](#instance-containers)
4. [Enterprise add-ons (plugin)](#enterprise-add-ons-plugin)
5. [Engine](#engine)
6. [Public addresses (plugin: exposure)](#public-addresses-plugin-exposure)
7. [Code updates (plugins)](#code-updates-plugins)
8. [Storage, sign-in and e-mail (plugins)](#storage-sign-in-and-e-mail-plugins)
9. [Limits](#limits)
10. [Gateway](#gateway)
11. [Custom domains](#custom-domains)
12. [Ports](#ports)
13. [Behaviour](#behaviour)
14. [Products and starter data](#products-and-starter-data)
15. [Database upgrades](#database-upgrades)
16. [Off-site copies](#off-site-copies)
17. [Alerts](#alerts)
18. [Project status and notifications](#project-status-and-notifications)
19. [Web shell](#web-shell)
20. [Code profiler](#code-profiler)
21. [Audit log](#audit-log)
22. [Servers](#servers)
23. [Mail catcher](#mail-catcher)
24. [Help panel](#help-panel)
25. [Marketplace](#marketplace)
26. [Premium features](#premium-features)
27. [Support access](#support-access)
28. [Client portal](#client-portal)
29. [Maintenance windows](#maintenance-windows)
30. [Selling](#selling)
31. [Kubernetes engine (beta)](#kubernetes-engine-beta)
32. [Locations](#locations)
33. [Code checks](#code-checks)
34. [ERPNext and Frappe](#erpnext-and-frappe)

---

## Contact

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `ADMIN_CONTACT_NAME` | str | `the administrator` | **live** | Who users are told to contact. Shown on the sign-in page's contact card (**Contact the administrator**) unless it is the default. |
| `ADMIN_CONTACT_PHONE` | str | empty | **live** | Phone number added to that message. On the sign-in page it is shown only inside the contact card, with **Call** and **Copy**. |
| `ADMIN_CONTACT_EMAIL` | str | empty | **live** | E-mail address added to that message. On the sign-in page it is shown only inside the contact card, with **Send an e-mail** and **Copy**. |
| `BRAND_COLOR` | str | `#714B67` | **live** | Accent colour of the web app and of e-mails (title mark, buttons), as `#RRGGBB`. |
| `DEFAULT_LANGUAGE` | str | `en` | **live** | Language of the web app for accounts that have not chosen one: `en` (English) or `ar` (Arabic, right to left). Each person can choose their own on the Account page; before signing in, the browser's language decides. It is also the language of e-mails to an address without an account and of the messages in chat channels (Slack, Discord, Teams, Telegram). |
| `TOURS_ENABLED` | bool | `true` | **live** | Show the guided tours of the web app. Off: no tour starts by itself or from Help, for everyone; what each person has seen stays on their account. |
| `UI_CUSTOMISATION` | bool | `true` | **live** | Those with the `ui.customise` right may hide, rename and reorder menu items, list columns, page sections and tabs, for everyone or chosen roles ([Admin guide, Customise the interface](ADMIN_GUIDE.md#39-customise-the-interface)). Presentation only: no permission changes and the server checks every request. Off: no layout rule applies and nobody may change them; the rules are kept for when it is on again. Changing it asks to confirm it's you. |
| `UI_CUSTOMISATION_ROLES` | str | `super_admins` | **live** | Who holds the `ui.customise` right: `super_admins` (super admins only) or `admins` (super admins and administrators). Changing it asks to confirm it's you. |
| `UI_CUSTOMISATION_MAX_KB` | int | `64` | **live** | Largest size of the interface layout, and of a layout file imported, in KB. 4 to 1024. |
| `UI_CUSTOMISATION_VERSIONS` | int | `50` | **live** | Earlier versions of the interface layout kept for going back; the oldest are removed first. 1 to 1000. |
| `UI_CUSTOMISATION_NAME_MAX` | int | `60` | **live** | Longest new name of a menu item, group or tab, in characters (plain text only). 1 to 200. |
| `UI_CUSTOMISATION_IMPORT_CONFIRM` | bool | `true` | **live** | Importing a layout from a file asks "Confirm it's you" first. Off: the right alone is enough. Changing it asks to confirm it's you. |
| `PANEL_TEXT_SELECTION` | bool | `false` | **live** | Let people select and copy the text of the web app. Off: page text cannot be selected, except code, addresses, tokens and other text in form fields, logs, and tables of identifiers (instance names, branches, commits, digests). It is a display setting of the web app: screen readers, keyboard use and the browser's own reader are not affected, and the data is not hidden from anyone who can read the page. |
| `PANEL_CONTEXT_MENU` | bool | `true` | **live** | A right click on a project, a branch, an instance, a backup or another row with actions opens a menu with the same actions as the row's own menu or buttons, and **Open in new tab**, **Copy link** and **Copy address** where they apply. The browser's own menu stays on text fields, selected text, code, logs, the terminal, links, pictures and empty space, always with **Shift** held, and after a long press on a touch screen. Off: the browser's own menu everywhere. |
| `PANEL_EFFECTS` | bool | `true` | **live** | The extra interface effects of the web app: a plugin card tilting towards the pointer, figures rolling to their new value, button labels changing state (**Restart**, **Restarting…**, **Restarted**), menus growing out of their button, stacked toasts, a burst on a project's star, avatars spreading apart, checks drawing in. Off: the panel keeps only its plain motion (presses, menus, dialogs, toasts, page changes). People whose device asks for reduced motion never get these effects. |
| `VISUAL_EFFECTS` | bool | `true` | **live** | Allow visual effects on this panel: seasonal decoration such as falling snow or leaves, drawn over the empty parts of the pages ([PLUGINS](PLUGINS.md#10-visual-effects)). Nothing shows until a super admin installs an effect (**Plugins**, **Visual effects**) and turns it on; each person can pause it or turn it off for themselves. Off: no effect shows for anyone and none is loaded. |
| `VISUAL_EFFECTS_DEFAULT` | bool | `true` | **live** | People who have not chosen in **My account** see the effect that is turned on. Off: only those who turn effects on for themselves see it. |
| `VISUAL_EFFECTS_STRENGTH` | int | `100` | **live** | How strong an effect is, in percent of what its author made, until a super admin sets that effect's own strength under its **Options**. 10 to 150. |
| `VISUAL_EFFECTS_MAX_PARTICLES` | int | `220` | **live** | Most particles an effect draws at once in one browser window, however large the window. 10 to 600. |
| `VISUAL_EFFECTS_FRAME_MS` | int | `4` | **live** | Longest time an effect may take to draw one frame, in milliseconds. A browser that keeps needing longer draws fewer particles, then stops the movement. 1 to 12. |
| `VISUAL_EFFECTS_MIN_FPS` | int | `30` | **live** | Fewest frames a second a page should get while an effect moves. Counted over five seconds, without those in which somebody scrolls or types, a dialog is open, the tab is hidden or the page loads. Fewer twice in a row: the effect draws one step less (loose snow and playing first, when somebody just played; then fewer particles; then nothing that moves). A step that does not bring 15% more frames is taken back, and nothing is tried for five minutes. 0: off. 0 to 60. |
| `VISUAL_EFFECTS_MAX_DENSITY` | int | `160` | **live** | Most particles per million pixels an effect may ask for. An effect that asks for more is refused, also one installed before the limit was lowered. 10 to 400. |
| `VISUAL_EFFECTS_MAX_IMAGES` | int | `4` | **live** | Most pictures an effect may use. 0: only effects without pictures. 0 to 16. |
| `VISUAL_EFFECTS_MAX_IMAGE_KB` | int | `64` | **live** | Largest picture an effect may use, in KB (still PNG only). 4 to 512. |
| `VISUAL_EFFECTS_MAX_IMAGE_PX` | int | `256` | **live** | Widest and tallest a picture of an effect may be, in pixels. 16 to 1024. |
| `VISUAL_EFFECTS_PLAY` | bool | `true` | **live** | Let people play with an effect's snow, where the effect allows it: brush it with the pointer, roll and throw snowballs, build a snowman. Links, buttons, fields and text always come first, and each person can switch it off in **My account**. Off: the snow only lies there. |
| `VISUAL_EFFECTS_MAX_SNOW` | int | `34` | **live** | Deepest the snow on a card may lie, in pixels, whatever the effect asks for. It never reaches words or controls above the card. 4 to 60. |
| `VISUAL_EFFECTS_MAX_BALLS` | int | `14` | **live** | Most snowballs in one browser window; a new one then takes the place of the oldest. 0: no snowballs. 0 to 40. |
| `VISUAL_EFFECTS_MAX_GRAINS` | int | `700` | **live** | Most grains of loose snow in the air at once in one browser window, from brushing and bursting snowballs. A slow browser gets fewer. 0 to 2000. |
| `COLOUR_PLUGINS` | bool | `true` | **live** | Allow colour plugins on this panel: another colouring of the web app, from the marketplace ([PLUGINS](PLUGINS.md#11-colour-plugins)). Nothing changes until a super admin installs one (**Plugins**, **Colours**) and turns it on; each person can turn it off for themselves. Off: everyone sees the panel's own colours. |
| `COLOUR_PLUGINS_DEFAULT` | bool | `true` | **live** | People who have not chosen in **My account** see the colours that are turned on. Off: only those who turn them on for themselves see them. |
| `COLOUR_PLUGINS_DARK` | int | `100` | **live** | How strong a colour plugin is in dark mode, in percent of what its author made, until a super admin sets its own strength under its **Options**. 0: the panel's own colours in dark mode. 0 to 150. |
| `COLOUR_PLUGINS_LIGHT` | int | `100` | **live** | The same for light mode. 0 to 150. |
| `OVERVIEW_RECENT_ACTIVITY` | bool | `false` | **live** | Show the last audit events on the Overview (`GET /api/v1/overview/activity`, for those who may see the audit log). Off: the Overview shows none and that endpoint answers `enabled: false` with no entries. The Audit log page and `GET /api/v1/audit` are not affected. |
| `ACCOUNT_PICTURES` | bool | `true` | **live** | Profile pictures for people: each person may set one (PNG, JPEG, WebP or SVG) and the panel shows it wherever their initials were. Off: the panel shows and sends none and accepts none (`picture_url` is null everywhere); the stored pictures stay. |
| `ACCOUNT_PICTURE_MAX_KB` | int | `512` | **live** | The largest profile picture, in kilobytes as uploaded. 16 to 2048. |
| `ACCOUNT_PICTURE_MIN_PX` | int | `64` | **live** | The smallest profile picture, in pixels on a side (PNG, JPEG or WebP; it must be square). 16 to 512. |
| `ACCOUNT_PICTURE_MAX_PX` | int | `1024` | **live** | The largest profile picture, in pixels on a side. 64 to 4096. |
| `SHOW_RESOURCE_FIGURES` | bool | `true` | **live** | Show administrators the resource figures (processor, memory, requests, disk, response time and the server charts) on project, branch and instance cards, the Overview and an instance page. Only administrators and super admins ever see them; developers, viewers, clients and support never do. Off: nobody does, administrators included. Enforced in the API (`/metrics/history` and `/instances/<name>/metrics` answer 403; `/metrics` answers with `figures: false` and no server or instance figures; `usage` and the server `metrics` are `null`) and in the live stream, not only on screen. |
| `PROJECT_PINS` | bool | `true` | **live** | Let each person pin projects with a star (`PUT`/`DELETE /api/v1/projects/<id>/pin`); pinned projects come first in their project lists. Pins are kept on each account. Off: no stars, the lists ignore pins and pinning answers 403; the pins already made are kept for when it is on again. |
| `PROJECT_PINS_MAX` | int | `50` | **live** | Projects one person may pin at most; one more answers 409. 1 to 500. |
| `PROJECT_TAGS_MAX` | int | `8` | **live** | Tags an administrator may give one project (`PUT /api/v1/projects/<id>/tags`); everyone who sees the project can filter the list by them. Each tag is 1 to 24 letters, digits, spaces, `-` or `_`. 0: no tags (the API sends none and refuses new ones; tags already given are kept). 0 to 30. |
| `PROJECT_CARD_PEOPLE` | int | `4` | **live** | People with access shown on a project's card, as initials with a `+N` for the others. Panel administrators (who see every project) and Sudoo.sh support are not counted. 0: none shown, and the API sends none. 0 to 12. |
| `PROJECT_HEALTH_DOT` | bool | `true` | **live** | Show a health dot on each project in the lists: green (production running, no problem found), amber (paused, switched off, updating, changes made by hand, expiring soon, needs attention) or red (a failed update, unreachable, a gateway error). Its tooltip says what it is based on. Off: no dot (the production state badge stays). |
| `PROJECT_QUICK_ACTIONS` | bool | `true` | **live** | Show quick actions on each project card: open Odoo, deploy (get the newest code on production), logs and settings. Each one only shows to people whose role allows it, and the server checks again. Off: the card only opens the project. |
| `HEALTH_SCORE` | bool | `true` | **live** | Show each project's health score (0 to 100, green, amber or red) on the project list, the Overview and the project's **Status** tab, with the three things to fix first and its history. See [Project health score](ADMIN_GUIDE.md#project-health-score). |
| `HEALTH_WEIGHT_BACKUPS` | int | `20` | **live** | Weight in the health score of the age of the last backup (0 to 100; 0 leaves it out). The score is the weighted average of the signals measured. |
| `HEALTH_WEIGHT_RESTORE_TEST` | int | `10` | **live** | Weight in the health score of the last successful restore of production's data (a staging rebuild from production) (0 to 100; 0 leaves it out). The score is the weighted average of the signals measured. |
| `HEALTH_WEIGHT_CODE_CHECKS` | int | `10` | **live** | Weight in the health score of the result of the production branch's latest build and its tests (0 to 100; 0 leaves it out). The score is the weighted average of the signals measured. |
| `HEALTH_WEIGHT_ERRORS` | int | `15` | **live** | Weight in the health score of the share of requests answered with an error over the last hour (0 to 100; 0 leaves it out). The score is the weighted average of the signals measured. |
| `HEALTH_WEIGHT_RESPONSE_TIME` | int | `10` | **live** | Weight in the health score of the average response time over the last hour (0 to 100; 0 leaves it out). The score is the weighted average of the signals measured. |
| `HEALTH_WEIGHT_GROWTH` | int | `5` | **live** | Weight in the health score of disk use against the storage quota and the growth of the database and files (0 to 100; 0 leaves it out). The score is the weighted average of the signals measured. |
| `HEALTH_WEIGHT_CERTIFICATE` | int | `10` | **live** | Weight in the health score of the days left on the certificates of the instance's own domains (0 to 100; 0 leaves it out). The score is the weighted average of the signals measured. |
| `HEALTH_WEIGHT_ODOO_VERSION` | int | `10` | **live** | Weight in the health score of whether the instance's Odoo version is still supported (0 to 100; 0 leaves it out). The score is the weighted average of the signals measured. |
| `HEALTH_WEIGHT_UPDATES` | int | `5` | **live** | Weight in the health score of a newer Odoo waiting or a failed update (0 to 100; 0 leaves it out). The score is the weighted average of the signals measured. |
| `HEALTH_WEIGHT_SCHEDULED_ACTIONS` | int | `5` | **live** | Weight in the health score of scheduled actions that failed in Odoo (0 to 100; 0 leaves it out). The score is the weighted average of the signals measured. |
| `HEALTH_BACKUP_HOURS` | float | `26.0` | **live** | A production backup up to this many hours old keeps full points; the points fall to none at four times as old (and with no backup). |
| `HEALTH_RESTORE_TEST_DAYS` | int | `30` | **live** | A successful restore of production's data (a staging instance rebuilt from production) up to this many days old keeps full points; none at three times as old, or when there was none. |
| `HEALTH_ERROR_PERCENT` | float | `5.0` | **live** | The error rate over the last hour (share of requests answered with a 5xx error) at which the signal has no points left; 0 % keeps full points. |
| `HEALTH_RESPONSE_MS` | int | `800` | **live** | An average response time over the last hour up to this many milliseconds keeps full points; none at four times as long. |
| `HEALTH_GROWTH_PERCENT` | float | `10.0` | **live** | Growth of the production database and files over a week (read from the score's history) up to this percentage keeps full points; none at five times as much. Over the storage quota: no points; at its warning: half. |
| `HEALTH_CERTIFICATE_DAYS` | int | `21` | **live** | A certificate of the instance's own domains with at least this many days left keeps full points; none when it has expired. |
| `HEALTH_SUPPORTED_ODOO_VERSIONS` | int | `3` | **live** | How many of the newest Odoo versions (of `ODOO_VERSIONS`) count as supported, as Odoo supports the last three: the newer ones keep full points, the oldest supported one 60, older versions none. |
| `HEALTH_GREEN` | int | `80` | **live** | A score from this value up is green. |
| `HEALTH_AMBER` | int | `50` | **live** | A score from this value up (and below `HEALTH_GREEN`) is amber; lower is red. |
| `HEALTH_RECORD_MINUTES` | int | `60` | **live** | How often each project's score is recorded for its history (and for the project list). |
| `HEALTH_HISTORY_DAYS` | int | `90` | **live** | Days of each project's score history kept (the chart on its **Status** tab). |
| `HEALTH_CACHE_MINUTES` | int | `15` | **live** | How long the count of failed scheduled actions read from a production database (a small query) is reused before it is read again. |
| `LICENCE_REQUIRED_VERSION` | str | `1.0` | **live** | Oldest version of the Sudoo.sh Licence Agreement that counts. While no super admin has accepted that version (or a later one), the next super admin to sign in sees the acceptance step before anything else; other people, API tokens and the instances are not affected. It cannot be newer than the version this release bundles (**Settings, About**). |
| `LINK_DEADLINE_DAYS` | int | `7` | **live** | Days after the panel's first run to link it to a Sudoo.sh account (**Settings, Marketplace**). Until then super admins and administrators see a banner with the days left; after that, while the panel is not linked, no new instances, no stage changes into production and no updates or deploys. Instances keep serving and backups keep running; linking lifts the limits at once. The first run is recorded once and never changes (**Settings, About**). |

---

## Odoo

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `ODOO_VERSIONS` | str | `auto` | **live** | Versions offered: "auto" (every published version of the official image from odoo_min_version) or a comma-separated list such as 17.0,18.0,saas-18.2. |
| `ODOO_MIN_VERSION` | str | `16.0` | **live** | Oldest version offered when odoo_versions is "auto". |
| `PREPULL_IMAGES` | bool | `false` | **live** | Download the Odoo image of every offered version, and the PostgreSQL image, in the background (checked every 30 minutes), so the first instance of a version does not wait for the download. Only missing images are downloaded; each Odoo image takes 1-3 GB of disk. |
| `ODOO_IMAGE_CHECK_HOURS` | int | `24` | **live** | How often, in hours (1 to 168), the panel checks Docker Hub in the background for a newer Odoo image of every version in use, and of the default version for new instances. A check that finds nothing new costs one manifest request; it waits while a job downloads an image and shows no job. New instances use the newest image on this server at once; existing instances keep the image they are pinned to until **Update Odoo**. |
| `ODOO_AUTO_UPDATE` | text | `per_project` | **live** | Automatic Odoo updates, when a newer Odoo of an instance's version is on this server: `off` (each instance is updated by hand with **Update Odoo**), `automatic` (every instance is updated in the next default maintenance window), or `per_project` (each project chooses; a project that follows the server updates its development and staging instances, and its production instances only with `ODOO_AUTO_UPDATE_PRODUCTION`). Updates run only inside the default maintenance window, one instance at a time, never while a job or a project move runs, with a backup first and the previous Odoo put back when Odoo does not answer afterwards. |
| `ODOO_AUTO_UPDATE_PRODUCTION` | bool | `false` | **live** | With `ODOO_AUTO_UPDATE=per_project`: projects that follow the server also have their production instances updated automatically in the maintenance window. Off: production waits until someone clicks **Update Odoo** (or the project turns automatic updates on). |
| `ODOO_IMAGE` | str | `odoo` | **live** | Docker image of Odoo; the tag is the Odoo version. Used for instances created after the change. |
| `POSTGRES_IMAGE` | str | `postgres:16` | **live** | Docker image of each instance's database. Used for instances created after the change. |
| `ODOO_ADMIN_PASSWORD` | str | `admin` | **live** | Password of the Odoo user "admin" in new instances. Secret: write-only on the Settings page. |
| `ODOO_ADMIN_PASSWORD_PER_INSTANCE` | bool | `false` | **live** | Off: new instances use the password above. On: each new instance gets its own generated password, kept encrypted and shown only to a person who confirms their own password. Existing instances never change. |
| `PROTECT_INSTANCE_CREDENTIALS` | bool | `true` | **live** | On: no password is in the answer of `GET /instances/<name>/credentials` (its `admin_password` and `master_password` are `null`); they are read with `POST .../admin-password/reveal` and `POST .../master-password/reveal`, which need a second factor and a valid "Confirm it's you" window of the session (`POST /session/confirm`). Only a super admin can read the master password, and must give a reason (kept in the audit log). On is the default for new and existing installs; an administrator can turn it off here. Off: the answer is as before and the grant routes are not gated. Changing or resetting it (and `CONFIRM_WINDOW_MINUTES`, `CONFIRM_IDLE_MINUTES`, `SIGN_IN_CONFIRMS`, `ODOO_ADMIN_PASSWORD_PER_INSTANCE`, `SECOND_FACTORS`, `REQUIRE_SECOND_FACTOR`, `SUPER_ADMIN_REQUIRES_AUTHENTICATOR`, `TOTP_CLOCK_WINDOW_STEPS`, the sign-in method, e-mail and GitHub sign-in settings and the two session lengths) needs a super admin with a second factor set up and a valid confirmation window (see PANEL_API, proposed contract). |
| `OPEN_ODOO_DEFAULT_USER` | str | `admin` | **live** | The Odoo user (its login) that **Open Odoo** signs in as, through the same one-time link as **Connect as** (it works once, for one minute, and is in the activity log with the Odoo user's name). A project or a branch can name another one on its Settings tab (empty: it follows this setting). When the user does not exist in the instance or is not an active internal user, the panel opens **Connect as** to choose one. Changing it needs a super admin and "Confirm it's you". |
| `OPEN_ODOO_CONFIRM_NON_PRODUCTION` | bool | `false` | **live** | Off: **Open Odoo** in development and staging asks nothing more than the right to connect (`instances.connect`) and the project's access rules. On: it asks for "Confirm it's you" there too. Changing it needs a super admin and "Confirm it's you". |
| `OPEN_PRODUCTION_CONFIRMATION` | text | `any_second_factor` | **live** | What **Open Odoo** asks before it signs in to a production instance: `any_second_factor` ("Confirm it's you" with any of the account's methods; with `PROTECT_INSTANCE_CREDENTIALS` on, a second factor is needed), `passkey_only` ("Confirm it's you" made with a passkey; **Connect as** in production then needs it too) or `off` (nothing more than the right to connect). A project and a branch can choose their own value; without a lock this value is their default. Changing it needs a super admin and "Confirm it's you". |
| `SUBMODULES_OF_OTHER_PROJECTS` | bool | `false` | **live** | A submodule of any instance may be the repository of any other project of this panel. Off: it is refused, because the GitHub App's token reads every repository of its installation, unless the project lists the other one under **Settings > Projects allowed as submodules** (someone who may manage the project and has access to the other one adds it; see [Administrator Guide, Projects allowed as submodules](ADMIN_GUIDE.md#projects-allowed-as-submodules)). On: allowed everywhere, as before. Changing it needs a super admin and "Confirm it's you". |
| `OPEN_PRODUCTION_CONFIRMATION_LOCKED` | bool | `false` | **live** | Lock `OPEN_PRODUCTION_CONFIRMATION`: projects and branches can then choose only the same or a stricter value (`off` < `any_second_factor` < `passkey_only`); a weaker value is refused, and one saved before the lock does not apply. A project can lock its own value for its branches in the same way. Changing it needs a super admin and "Confirm it's you". |
| `CONFIRM_WINDOW_MINUTES` | int | `15` | **live** | How long one "Confirm it's you" check lasts in a browser session (5 to 60 minutes). During it, sensitive actions (instance passwords, own second factors, recovery codes, passkeys, GitHub unlink, API tokens, the security settings, an administrator's changes of other accounts and access) do not ask again. A finished sign-in also opens it (`SIGN_IN_CONFIRMS`; with a second factor or a passkey; with the password, an e-mail code or GitHub alone only when the account has neither), a restricted one does not. It is never shown to the person: the panel simply asks again when it has ended. Using it never extends it; signing out, changing the password, ending the other sessions or being away (`CONFIRM_IDLE_MINUTES`) ends it. |
| `CONFIRM_IDLE_MINUTES` | int | `5` | **live** | Ends a "Confirm it's you" check early when the person is away this long (1 to 30 minutes): no action in the web app, the tab hidden, or the computer asleep. Background refreshes do not count as activity. |
| `SIGN_IN_PENDING_SECONDS` | int | `300` | **live** | How long someone has to finish a sign-in after the password (or the other first step) was right: the second-factor screen waits this many seconds (60 to 1800) and then returns to the start of the sign-in by itself, with the user name kept. The answers that ask for a second factor, and the one that sends an e-mail code, carry `expires_in`, the seconds left. A longer time gives a stolen password more time to be used with a phone that is at hand, so changing it asks the person to confirm it's them. |
| `SIGN_IN_CODE_MAX_FAILURES` | int | `10` | **live** | How many wrong codes of the second step (authenticator app, e-mail code, recovery code) one account may have within `SIGN_IN_CODE_WINDOW_MINUTES`, from all addresses together, before codes for it wait (3 to 1000). They are counted only after the first step was right, so somebody who does not know the password cannot make an account wait. Passkeys and sessions that are open go on working, and a sign-in that finishes forgets the wrong codes. The limit per address (5 in 15 minutes) applies as well. |
| `SIGN_IN_CODE_WINDOW_MINUTES` | int | `30` | **live** | For how many minutes a wrong code counts toward `SIGN_IN_CODE_MAX_FAILURES` (1 to 1440). |
| `SIGN_IN_CONFIRMS` | bool | `true` | **live** | A sign-in that finished also counts as "Confirm it's you" in that new session, under the same rules as a confirmation: with a second factor or a passkey always; with the password, an e-mail sign-in code or GitHub alone only when the account has no second factor and no passkey. A session that still has to set up a password or a second factor gets nothing. Off: the first sensitive action after signing in always asks. |
| `CREDENTIAL_FRESH_FACTOR_SECONDS` | int | `300` | env | Replaced by `CONFIRM_WINDOW_MINUTES`. An older `.env` that sets only this keeps working: the seconds are rounded up to whole minutes and kept between 5 and 60 (300 gives 5 minutes). A value saved in the panel is carried over the same way. |

An instance keeps the images it was created with, pinned by digest; **Update Odoo** on its
page refreshes them (same names and tags). See [Administrator guide](ADMIN_GUIDE.md#hardened-instances-and-changes-made-by-hand).

---

## Instance containers

Process limit and log rotation of each instance's `odoo` and `db` containers, and what happens when they are changed
outside the panel. Processor and memory limits and the priority under load are under
[Resources and priority](#resources-and-priority). Changed settings reach an instance the next time it starts or
restarts through the panel; running instances are not restarted for them. What the containers are allowed to do: [Security](SECURITY.md#10-instance-containers).

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `CONTAINER_PIDS_LIMIT` | int | `1024` | **live** | Processes and threads one instance container may run at the same time (at least 64). |
| `CONTAINER_LOG_MAX_SIZE` | str | `10m` | **live** | Size of a container's log file before it is rotated (`k`, `m` or `g`). |
| `CONTAINER_LOG_MAX_FILES` | int | `3` | **live** | Rotated log files kept per container (1 to 20). |
| `DRIFT_ACTION` | str | `restore` | **live** | When an instance's containers or files were changed outside the panel: `warn` reports it (audit log, banner, e-mail to super admins); `restore` reports it and then recreates Odoo and its database from the panel's own configuration, backing the database up first when its container is affected. Connectors and `.env` are only ever reported. |
| `DRIFT_RESTORE_PARALLEL` | int | `1` | **live** | How many instances `DRIFT_ACTION=restore` recreates at the same time (1 to 50); the others wait for a later check. A restore also waits while the server's memory is at or above `CAPACITY_WARNING_PERCENT`, and keeps to the running limits. |
| `DRIFT_RESTORE_RETRY_MINUTES` | int | `30` | **live** | `DRIFT_ACTION=restore` puts an instance back once for the same differences. When they are still there, it is tried again after this many minutes (1 to 1440); other differences are handled at once. |

The memory of an in-memory `/tmp` counts towards the container's memory limit; very large uploads to Odoo need room
there.

### Resources and priority

Instances have **no processor or memory limit by default**. When the server is busy, production comes first, then
staging, then development: each instance's two containers get its stage's weights. The weights only act under
contention; on a quiet server every instance gets all the processor and memory it asks for. How it works:
[Administrator guide](ADMIN_GUIDE.md#resources-and-priority).

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `PRIORITY_CPU_WEIGHT_PRODUCTION` | int | `4096` | **live** | Processor weight of production instances (Docker `cpu_shares`, 2 to 262144; Docker's default is 1024). |
| `PRIORITY_CPU_WEIGHT_STAGING` | int | `2048` | **live** | Processor weight of staging instances (Docker `cpu_shares`, 2 to 262144; Docker's default is 1024). |
| `PRIORITY_CPU_WEIGHT_DEVELOPMENT` | int | `1024` | **live** | Processor weight of development instances (Docker `cpu_shares`, 2 to 262144; Docker's default is 1024). |
| `PRIORITY_OOM_SCORE_PRODUCTION` | int | `0` | **live** | Out-of-memory score adjustment of production instances (`oom_score_adj`, -999 to 1000). |
| `PRIORITY_OOM_SCORE_STAGING` | int | `300` | **live** | Out-of-memory score adjustment of staging instances (`oom_score_adj`, -999 to 1000). |
| `PRIORITY_OOM_SCORE_DEVELOPMENT` | int | `600` | **live** | Out-of-memory score adjustment of development instances (`oom_score_adj`, -999 to 1000). |
| `PRIORITY_MEMORY_RESERVATION_PRODUCTION` | str | `1g` | **live** | Memory reservation (soft limit) of the Odoo container of production instances, Docker units; `0`: none. |
| `PRIORITY_DB_MEMORY_RESERVATION_PRODUCTION` | str | `512m` | **live** | The same for their database container. |
| `PRIORITY_MEMORY_RESERVATION_STAGING` | str | `0` | **live** | Memory reservation (soft limit) of the Odoo container of staging instances, Docker units; `0`: none. |
| `PRIORITY_DB_MEMORY_RESERVATION_STAGING` | str | `0` | **live** | The same for their database container. |
| `PRIORITY_MEMORY_RESERVATION_DEVELOPMENT` | str | `0` | **live** | Memory reservation (soft limit) of the Odoo container of development instances, Docker units; `0`: none. |
| `PRIORITY_DB_MEMORY_RESERVATION_DEVELOPMENT` | str | `0` | **live** | The same for their database container. |

Default limits of each stage. `0` means "not set": no container limit, and Odoo's own default in `odoo.conf`. A
project can set its own values per stage and each branch its own (**Settings, Resources** of the project and
**Branch settings** of the branch, permission `projects.resources`, within the maxima below), and an admin can set
any of them for one instance on its **Settings** tab, which wins over everything else. With workers, Odoo serves
WebSockets (and the long-polling bus of Odoo 15 and earlier) on its own port; the panel publishes it on `127.0.0.1`
and the gateway sends them there.

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `PRODUCTION_ODOO_WORKERS`, `STAGING_ODOO_WORKERS`, `DEVELOPMENT_ODOO_WORKERS` | int | `0` | **live** | Odoo HTTP workers (`workers`); `0`: threaded mode, Odoo's default. |
| `PRODUCTION_ODOO_CRON_THREADS`, `STAGING_ODOO_CRON_THREADS`, `DEVELOPMENT_ODOO_CRON_THREADS` | int | `0` | **live** | Odoo cron workers (`max_cron_threads`); `0`: Odoo's default (2); `-1`: turn off scheduled actions. |
| `PRODUCTION_ODOO_LIMIT_REQUEST`, `STAGING_ODOO_LIMIT_REQUEST`, `DEVELOPMENT_ODOO_LIMIT_REQUEST` | int | `0` | **live** | Requests an Odoo worker handles before recycling (`limit_request`); `0`: leave the Odoo default in effect. |
| `PRODUCTION_ODOO_LIMIT_MEMORY_SOFT_MB`, `STAGING_ODOO_LIMIT_MEMORY_SOFT_MB`, `DEVELOPMENT_ODOO_LIMIT_MEMORY_SOFT_MB` | int | `0` | **live** | Memory per worker before Odoo recycles it, MB (`limit_memory_soft`); `0`: Odoo's default (2048). |
| `PRODUCTION_ODOO_LIMIT_MEMORY_HARD_MB`, `STAGING_ODOO_LIMIT_MEMORY_HARD_MB`, `DEVELOPMENT_ODOO_LIMIT_MEMORY_HARD_MB` | int | `0` | **live** | Memory per worker before Odoo stops the request, MB (`limit_memory_hard`); `0`: Odoo's default (2560). |
| `PRODUCTION_ODOO_LIMIT_TIME_CPU`, `STAGING_ODOO_LIMIT_TIME_CPU`, `DEVELOPMENT_ODOO_LIMIT_TIME_CPU` | int | `0` | **live** | Processor seconds per request (`limit_time_cpu`); `0`: Odoo's default (60). |
| `PRODUCTION_ODOO_LIMIT_TIME_REAL`, `STAGING_ODOO_LIMIT_TIME_REAL`, `DEVELOPMENT_ODOO_LIMIT_TIME_REAL` | int | `0` | **live** | Seconds per request, the HTTP timeout (`limit_time_real`); `0`: Odoo's default (120). |
| `PRODUCTION_ODOO_LIMIT_TIME_REAL_CRON`, `STAGING_ODOO_LIMIT_TIME_REAL_CRON`, `DEVELOPMENT_ODOO_LIMIT_TIME_REAL_CRON` | int | `0` | **live** | Seconds one scheduled action may run (`limit_time_real_cron`); `0`: Odoo's default (the same as `limit_time_real`). |
| `PRODUCTION_DB_MAX_CONNECTIONS`, `STAGING_DB_MAX_CONNECTIONS`, `DEVELOPMENT_DB_MAX_CONNECTIONS` | int | `0` | **live** | Connections the database accepts (PostgreSQL `max_connections`); Odoo's `db_maxconn` is then (connections - 8) / its processes (workers + cron workers + 1 with workers, else 1), at least 2. `0`: the defaults (100 and 64). |
| `PRODUCTION_ODOO_MEMORY_LIMIT`, `STAGING_ODOO_MEMORY_LIMIT`, `DEVELOPMENT_ODOO_MEMORY_LIMIT` | str | `0` | **live** | Memory of the Odoo container, Docker units (`512m`, `2g`, at least `128m`); `0`: no limit. |
| `PRODUCTION_ODOO_CPU_LIMIT`, `STAGING_ODOO_CPU_LIMIT`, `DEVELOPMENT_ODOO_CPU_LIMIT` | float | `0` | **live** | Processor cores of the Odoo container; `0`: no limit. |
| `PRODUCTION_DB_MEMORY_LIMIT`, `STAGING_DB_MEMORY_LIMIT`, `DEVELOPMENT_DB_MEMORY_LIMIT` | str | `0` | **live** | Memory of the database container, Docker units; `0`: no limit. |
| `PRODUCTION_DB_CPU_LIMIT`, `STAGING_DB_CPU_LIMIT`, `DEVELOPMENT_DB_CPU_LIMIT` | float | `0` | **live** | Processor cores of the database container; `0`: no limit. |

The most a project owner may set, per project or per branch (`projects.resources`). A value above its maximum is
refused when it is set, and lowered to it when the maximum later falls. Administrators' stage defaults and an
instance's own limits are not bound by them, except the workers: `RESOURCES_MAX_ODOO_WORKERS` binds an instance's own
workers too. `0`: no maximum.

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `RESOURCES_MAX_ODOO_WORKERS` | int | `8` | **live** | Odoo HTTP workers. This one also binds an instance's own workers (Settings tab, Resources): a value above it is refused there too. |
| `RESOURCES_MAX_ODOO_CRON_THREADS` | int | `4` | **live** | Cron workers. |
| `RESOURCES_MAX_ODOO_LIMIT_REQUEST` | int | `0` | **live** | Maximum request limit per worker that projects or branches may set; `0`: no panel ceiling. |
| `RESOURCES_MAX_ODOO_LIMIT_MEMORY_SOFT_MB` | int | `2048` | **live** | Memory per worker before recycling, MB. |
| `RESOURCES_MAX_ODOO_LIMIT_MEMORY_HARD_MB` | int | `2560` | **live** | Memory per worker, MB. |
| `RESOURCES_MAX_ODOO_LIMIT_TIME_CPU` | int | `600` | **live** | Processor seconds per request. |
| `RESOURCES_MAX_ODOO_LIMIT_TIME_REAL` | int | `600` | **live** | HTTP timeout, seconds. |
| `RESOURCES_MAX_ODOO_LIMIT_TIME_REAL_CRON` | int | `3600` | **live** | Scheduled actions timeout, seconds. |
| `RESOURCES_MAX_ODOO_MEMORY_LIMIT` | str | `16g` | **live** | Memory of the Odoo container; "no limit" is above it. |
| `RESOURCES_MAX_ODOO_CPU_LIMIT` | float | `8` | **live** | Cores of the Odoo container; "no limit" is above it. |
| `RESOURCES_MAX_DB_MEMORY_LIMIT` | str | `8g` | **live** | Memory of the database container; "no limit" is above it. |
| `RESOURCES_MAX_DB_CPU_LIMIT` | float | `4` | **live** | Cores of the database container; "no limit" is above it. |
| `RESOURCES_MAX_DB_MAX_CONNECTIONS` | int | `200` | **live** | Database connections. |

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `RESOURCES_COMPUTED_LIMITS` | bool | `true` | **live** | With workers set anywhere (stage default, project, branch or instance) and no Odoo container limit set anywhere, give the container limits computed from them: memory `RESOURCES_BASE_MEMORY_MB` + (workers + cron workers) x memory per worker before recycling, and max(1, workers) cores. A value set anywhere wins. |
| `RESOURCE_SIZES` | text | `Small=1:1g, Medium=2:2g, Large=4:4g` | **live** | Named sizes offered as one click in an instance's **Resources** card, as `name=cores:memory` separated by commas (memory in Docker units: `512m`, `2g`). A size only fills `ODOO_CPU_LIMIT` and `ODOO_MEMORY_LIMIT` in the form; nothing is applied, and Odoo does not restart, until the form is applied. **Custom** shows when the values match no size. An entry that does not read is left out. |
| `RESOURCES_BASE_MEMORY_MB` | int | `512` | **live** | The Odoo container's memory beside its workers in the computed limit, MB. |
| `RESOURCES_RESERVATION_CHECK` | bool | `true` | **live** | Refuse a change of resources, or a new instance, that raises the memory reserved by all instances above what the server can spare for them (the capacity's usable memory). Lowering is always allowed. |
| `CAPACITY_OVERCOMMIT` | float | `0.5` | **live** | Share of the memory of staging and development instances counted as reserved (0 to 1); production counts fully. An instance reserves, for each container, its memory limit, else its stage's memory reservation. |

### Right-size advice

An instance's **Resources** card says when one of its memory or processor limits is far above its measured peak or
nearly reached, and which value would fit
([how it is worked out](ADMIN_GUIDE.md#right-size-advice)). It is advice only: nothing changes until a person applies it.

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `RIGHT_SIZE_ADVICE` | bool | `true` | **live** | The advice as a whole. Off: nothing is said, no peaks are kept and those there are get removed, so turning it on again starts measuring from then. |
| `RIGHT_SIZE_PERIOD_DAYS` | int | `30` | **live** | Days of hourly peaks kept and looked at (1 to 90); older ones are removed. With fewer days here than one of the two settings below asks for, these count. |
| `RIGHT_SIZE_MIN_DAYS` | int | `7` | **live** | Days a staging or development instance is measured with the same limits before anything is advised (1 to 90). A change of any of its limits starts them again. |
| `RIGHT_SIZE_MIN_DAYS_PRODUCTION` | int | `14` | **live** | The same for a production instance (1 to 90). |
| `RIGHT_SIZE_MEASURED_PERCENT` | float | `80` | **live** | Share of that time the instance must have run and been measured (1 to 95). One that sleeps, or was off, for more than the rest gets no advice. |
| `RIGHT_SIZE_MARGIN_PERCENT` | float | `25` | **live** | Room added above the measured peak in the value advised for staging and development (0 to 400). |
| `RIGHT_SIZE_MARGIN_PERCENT_PRODUCTION` | float | `50` | **live** | The same for production (0 to 400). |
| `RIGHT_SIZE_NEARLY_FULL_PERCENT` | float | `90` | **live** | Share of a limit at which its peak counts as nearly reached and a higher limit is advised (50 to 100). |
| `RIGHT_SIZE_SAVING_PERCENT` | float | `30` | **live** | A lower limit is advised only when it is at least this much below the one set (1 to 95). |
| `RIGHT_SIZE_MIN_DB_MEMORY_MB` | int | `256` | **live** | The least memory ever advised for the database, MB (128 to 65536). For Odoo it is `RESOURCES_BASE_MEMORY_MB`, or half of what its workers may take when that is more. |
| `RIGHT_SIZE_MIN_ODOO_CORES` | float | `1` | **live** | The fewest cores ever advised for Odoo (0.1 to 64). |
| `RIGHT_SIZE_MIN_DB_CORES` | float | `0.5` | **live** | The fewest cores ever advised for the database (0.1 to 64). |

### Storage

The database (`pg_database_size`) and files (the filestore) of each instance, measured every hour while it runs and
kept while it is paused, against a soft quota per stage. Nothing is refused or stopped: from
`STORAGE_WARNING_PERCENT` of its quota an instance is shown as almost full and alerted (`ALERT_STORAGE`), above it
as over its quota (production: alerted again every day).

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `STORAGE_MEASURE_MINUTES` | int | `60` | **live** | Minutes between two measurements of an instance (5 to 1440). |
| `STORAGE_QUOTA_GB_PRODUCTION` | float | `20` | **live** | Soft quota of a production instance, GB; `0`: none. |
| `STORAGE_QUOTA_GB_STAGING` | float | `10` | **live** | Soft quota of a staging instance, GB; `0`: none. |
| `STORAGE_QUOTA_GB_DEVELOPMENT` | float | `5` | **live** | Soft quota of a development instance, GB; `0`: none. |
| `STORAGE_WARNING_PERCENT` | float | `80` | **live** | Share of its quota from which an instance is shown and alerted as almost full. |

`ODOO_MEMORY_LIMIT`, `ODOO_CPU_LIMIT`, `DB_MEMORY_LIMIT` and `DB_CPU_LIMIT` (one limit for every instance, before
3.0) are no longer read: a value changed in the panel became the default of every stage; a value in `.env` is
ignored.

---

## Enterprise add-ons (plugin)

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `ENTERPRISE_SOURCE` | str | `folder` | **restart** | Where Enterprise add-ons come from: "folder", "git" or "none". |
| `ENTERPRISE_PATH` | str | `/opt/odoo/enterprise/{version}` | **live** | folder source: where the add-ons of a version are; {version} (19.0) and {major} (19) are replaced. |
| `ENTERPRISE_GIT_URL` | str | empty | **live** | git source: repository holding one branch per Odoo version. An address with a user name or password in it (`https://user:token@...`) is refused: use an SSH address such as `git@github.com:my-company/odoo-enterprise.git` with a deploy key under **Code access**. |
| `ENTERPRISE_GIT_BRANCH_CACHE_SECONDS` | int | `600` | **live** | git source: how long the list of branches is kept before the repository is asked again, in seconds (0 to 3600; 0 asks every time). |
| `ENTERPRISE_GIT_BRANCH` | str | `{version}` | **live** | git source: branch name of a version, e.g. {version}. |
| `ENTERPRISE_MARKER` | str | `web_enterprise` | **live** | Module whose presence proves the add-ons are there. |

---

## Engine

What runs the instances: **Docker**, or **Kubernetes** (k3s, beta), which makes it easier to grow to more servers and
isolates clients and teams more strongly. Neither is high availability: that needs three servers and replicated
storage, a later phase. The engine is chosen by need: the server's figures are only a minimum check (k3s's own 2 cores
and 2 GB, plus room for Odoo; the figures are in `src/sudoo/engine_figures.json`, with k3s's own use measured locally
([Kubernetes engine, section 14](KUBERNETES_ENGINE.md#14-resources-it-costs)); not a container; Ubuntu 22.04+ or Debian 12+), and three questions decide (more
servers later, stronger separation between clients or teams, one person or a team). Docker is recommended unless the
answers point to Kubernetes, and stays pre-selected while it is beta. The installer asks them; the setup page asks them
again (Server step); the engine itself is changed on the server with `sudo sudoo-install engine docker|kubernetes`,
never from the browser ([Administrator guide](ADMIN_GUIDE.md#2-installing)).

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `ENGINE` | str | `docker` | .env only | `docker` or `kubernetes` (k3s, beta). Written by the installer once the engine is prepared. This release runs the instances on Docker until a Kubernetes engine package is installed. |
| `ENGINE_WANTED` | str | empty | .env only | `kubernetes` while Kubernetes was chosen but not prepared yet (a release without the k3s script): `sudo sudoo-install engine kubernetes` prepares it once a release brings it. |
| `ENGINE_K8S_DEFAULT` | bool | `false` | **live** | Pre-select Kubernetes on the setup page where the answers recommend it. Off while the engine is beta. |

## Public addresses (plugin: exposure)

How people reach the panel and the instances ([Public addresses](concepts/PUBLIC_ADDRESSES.md)). New installations
get `EXPOSURE=direct` (the installer asks, with direct pre-selected; `.env.example` has it too). A `.env` without
`EXPOSURE` keeps `tunnel`, the behaviour of earlier releases, so an update never changes how a running panel is
reached.

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `EXPOSURE` | str | `direct` in new installations; `tunnel` when missing from `.env` | restart | `direct`: the server answers on ports 80 and 443 itself; the gateway serves the panel's name, managed names and custom domains with certificates from the ACME authority. `proxy`: your own reverse proxy or load balancer in front handles https and forwards to the local ports. `tunnel`: an outgoing tunnel per instance, for servers that cannot open ports. The earlier names `cloudflare-quick` (= `tunnel`) and `host-ports` still work in `.env`. The Settings page (Domains) offers the three modes; it refuses a change that would move the web service to another address (from or to `host-ports`, or `proxy` with `PROXY_LISTEN` other than `127.0.0.1`): change `.env` then and recreate the services. |
| `PANEL_DOMAIN` | str | empty | **live** | direct and proxy: the name people open the panel with; its DNS points at this server (direct) or at your proxy. direct serves it on port 443 with a certificate from the ACME authority. Empty with direct: `PUBLIC_HOST` when it is a name, else the panel's managed name from Sudoo.sh (`panel.<company>.<base>`, a linked panel; `PANEL_MANAGED_NAME`), else `https://<the server's public address>` with the panel's own certificate (browsers warn once). |
| `PUBLIC_HOST` | str | empty | **live** | The server's public name or address, for addresses that have no name of their own: with direct an instance without a managed name or custom domain (`https://<PUBLIC_HOST>:<gateway port>`), with proxy and host-ports every address. Empty with direct: the server's public address (`PUBLIC_IPV4`, `PUBLIC_IPV6`, or the one it sends from). |
| `PUBLIC_SCHEME` | empty, `http` or `https` | empty | `.env` only | proxy and host-ports: scheme of the public addresses; empty: `https` with proxy, `http` with host-ports. |
| `PROXY_LISTEN` | IP address | `127.0.0.1` | `.env` only | proxy: the address the web service and the gateways listen on. `127.0.0.1` when the proxy runs on this server; another address only when a firewall lets nothing but the proxy reach those ports, because the visitor's address is taken from a header. |
| `PROXY_CLIENT_IP_HEADER` | str | `X-Real-IP` | `.env` only | proxy: the request header in which your proxy sends the visitor's address. The proxy must set it on every request, replacing any the visitor sent. For `X-Forwarded-For` the last address is taken. |
| `CLOUDFLARED_IMAGE` | str | `cloudflare/cloudflared:latest` | **live** | tunnel: connector image, used for connectors started after the change. |
| `CONNECTOR_PREFIX` | str | `sudoo-connector-` | `.env` only | tunnel: container name prefix. |
| `TUNNEL_TOKEN` | str | _empty_ | **live** (secret) | cloudflare-tunnel: the token of your named Cloudflare Tunnel; stored encrypted, never shown again, never logged. Empty: no connector is started. |
| `TUNNEL_DOMAIN` | str | _empty_ | **live** | cloudflare-tunnel: the domain whose DNS is on Cloudflare. The panel is `panel.<domain>`, an instance `<branch>-<project>.<domain>`. |
| `TUNNEL_GATEWAY_PORT` | int | `20380` | `.env` only | cloudflare-tunnel: the local port (127.0.0.1) of the gateway listener the public hostname `*.<domain>` points to. |
| `CONNECTOR_STATUS_PORT_START` | int | `20300` | `.env` only | tunnel: first status port of a connector. |
| `PANEL_CONNECTOR_STATUS_PORT` | int | `20242` | `.env` only | tunnel: status port of the panel connector. |

---

## Code updates (plugins)

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `UPDATE_TRIGGERS` | str | `polling,github-app` | **restart** | What starts code updates, comma-separated: "polling", "github-app" (the GitHub App's webhook), "github-webhook" (one webhook per repository). See [Plugins](PLUGINS.md#5-update-triggers-what-starts-a-code-update). |
| `GITHUB_WEBHOOK_SECRET` | str | empty | **live** | github-webhook: the secret entered on GitHub (20 or more random characters). Secret: write-only on the Settings page. |
| `POLL_MINUTES` | float | `2` | **live** | polling: check GitHub for new commits this often. |
| `POLL_WITH_PUSHES_MINUTES` | float | `0` | **live** | A repository whose push messages are proven to arrive (Instant updates, or the GitHub App) is checked only this often, as a safety net. When a check finds a commit no message announced, the repository goes back to POLL_MINUTES until a message arrives again. 0, or less than POLL_MINUTES: as POLL_MINUTES. |
| `PUSH_MESSAGE_MAX_KB` | int | `1024` | **live** | Instant updates: the largest push message accepted, in kilobytes (a push of many commits makes a large one). |
| `PUSH_MESSAGES_PER_MINUTE` | int | `120` | **live** | Instant updates: messages a minute accepted from one sender for one repository (0: no limit). |
| `PUSH_LOOK_AGAIN_SECONDS` | int | `60` | **live** | Instant updates: a signed push refused only by PUSH_MESSAGES_PER_MINUTE makes the panel read its repository once, this many seconds later, so the last push of a burst is not missed. 10 to 3600. |
| `PUSH_LOOK_AGAIN_CEILING` | int | `10` | **live** | Instant updates: over the limit, messages are still examined for a signed push up to this many times PUSH_MESSAGES_PER_MINUTE a minute for one repository, and never more than 5000. 1: none, so such a push waits for the regular check. 1 to 20. |
| `REPOSITORY_SETUP_CHECK_SECONDS` | int | `5` | **live** | Connect a repository: while the dialog waits for a step on GitHub, it checks this often by itself (at least 3 seconds apart; never while the page is hidden). 0: only when Check now is pressed. 0 to 300. |
| `REPOSITORY_SETUP_CHECK_MINUTES` | int | `15` | **live** | Connect a repository: the dialog stops checking by itself after this many minutes; Check now starts it again. 1 to 240. |
| `REPOSITORY_LIST_WAIT_SECONDS` | int | `2` | **live** | Choosing a repository: the list waits this many seconds at most for GitHub. What GitHub has not answered by then is added when it does; repositories with a deploy key are there at once. 0 to 30. |
| `REPOSITORIES_WITHOUT_PROJECT` | str | `creators` | **live** | Who sees and uses the repositories that no project has yet: `creators` (everyone who may create instances) or `project_managers` (only people whose panel role may manage projects). For anyone else the panel answers as if such a repository, public or not, did not exist. One of `creators`, `project_managers`. |

---

## Storage, sign-in and e-mail (plugins)

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `STORAGE` | str | `sqlite` | `.env` only | Where the panel keeps its own data (accounts, tokens, audit log, instance state): `sqlite`, the file `/opt/odoo/manager/sudoo.db`. |
| `AUTH` | str | `local` | **restart** | How user names and passwords are checked: `local`, the panel's own accounts. |
| `SECOND_FACTORS` | str | `email,totp` | **restart** | Second factors offered, comma-separated: `email` (a code by e-mail; only when e-mail is set up) and `totp` (an authenticator app). |
| `REQUIRE_SECOND_FACTOR` | str | `admins` | **live** | Who must use a second factor: `none`, `admins` (super admins and administrators) or `everyone`. Such accounts without one can only set one up after signing in. |
| `SUPER_ADMIN_REQUIRES_AUTHENTICATOR` | bool | `true` | **live** | A super admin must have the authenticator app (TOTP), not only a passkey or the e-mail code: one without it can only set it up after signing in ("Super admins must set up an authenticator app."), and cannot remove it. Passkeys and the e-mail code stay optional extras for signing in and confirming. It applies at the next sign-in, also to an account just made super admin. Off: super admins follow `REQUIRE_SECOND_FACTOR` like everyone else. Changing it needs a super admin and a confirmation, like the other security settings. |
| `TOTP_CLOCK_WINDOW_STEPS` | int | `1` | **live** | Authenticator app codes: how many 30-second steps before and after the current one are also accepted, for a phone whose clock is a little off (0 to 2). `0` accepts only the current code; `1` (the default, as before) also the one before and the one after; `2` two of each. Each code still works only once. Changing it needs a super admin and a confirmation, like the other security settings. |
| `SESSION_IDLE_MINUTES` | float | `60` | **live** | Panel sign-out after this long without activity. |
| `SESSION_MAX_HOURS` | float | `12` | **live** | Longest panel session. |
| `RECOVERY_CODES_COUNT` | int | `10` | **live** | How many recovery codes an account gets when it sets up the authenticator app, or makes new ones (4 to 20). Each works once, in place of the app's code. |
| `PASSKEYS` | bool | `false` | **live** | Let people add passkeys (a fingerprint, the face or a PIN on their device or password manager) on their Account page, to sign in without a password and as a second factor. Off (the default) stops only new passkeys: passkeys already added keep working for signing in, as a second factor and for the fresh check. Passkeys need the panel's public address: its host is the passkeys' relying party, so a panel whose address changes (a quick tunnel) makes them stop working. Changing it needs a super admin's password and a fresh second-factor check. See [Passkeys](ADMIN_GUIDE.md#passkeys). |
| `PASSKEYS_MAX_PER_ACCOUNT` | int | `10` | **live** | Passkeys one account may have at most (1 to 10). Lowering it removes none: an account above it cannot add another until it removes some. |
| `INVITATION_HOURS` | int | `72` | **live** | How long an invitation link works (1 to 720 hours). New people are invited by e-mail from **Accounts** and choose their own password; the link works once, and sending it again makes the old one stop working. |
| `INVITATION_PASSWORD_FALLBACK` | `no_mail`, `always`, `never` | `no_mail` | **live** | When administrators may still type or generate a new account's password instead of inviting: only while e-mail is not set up (`no_mail`), `always`, or `never`. |
| `INVITATIONS_PER_HOUR` | int | `20` | **live** | Invitations one administrator may send, new or again, per hour. |
| `SUB_ADDRESS_POLICY` | `allow`, `flag`, `refuse` | `allow` | **live** | What the panel does with a sub-addressed e-mail address (`name+tag@example.com`, delivered to the inbox of `name@example.com`) when an account gets it: invitations, access requests, e-mail changes, GitHub sign-ups. `allow`: accepted as any address. `flag`: accepted; the account is marked on the Accounts page, the mark is audit-logged and the super admins are e-mailed. `refuse`: refused (422, audit-logged), and so is an address that reaches the same inbox as an existing account. Existing accounts are not changed. See [Sub-addressed e-mail addresses](ADMIN_GUIDE.md#sub-addressed-e-mail-addresses). |
| `SUB_ADDRESS_DOMAINS` | str | empty | **live** | E-mail domains (comma separated, such as `example.com`) `SUB_ADDRESS_POLICY` applies to. Empty: every domain. |
| `SUB_ADDRESS_SEPARATORS` | str | `+` | **live** | The characters a tag starts with: one to four of `+`, `-`, `_`, `=`. Add `-` for providers that use it (then `jane-doe@` counts as `jane@`). |
| `ACCESS_RULE_WRONG_CODES` | int | `5` | **live** | Wrong confirmation codes one person may send for one instance's access rules within the minutes below, counted in the panel's storage for every worker process. |
| `ACCESS_RULE_WRONG_CODES_MINUTES` | int | `10` | **live** | The minutes the wrong access-rule codes are counted over, and the wait after the limit. |
| `ACCESS_REQUEST_DOMAINS` | str | empty | **live** | E-mail domains (comma separated, such as `example.com`; a subdomain is not the domain) whose people may ask for an account at `/request-access`: they confirm their address, then an administrator approves or rejects. Empty: off, and everyone is invited instead. |
| `SIGN_IN_EMAIL` | bool | `true` | **live** | E-mail people each time their account signs in: when, from which address and device, and how. Sent only when e-mail is set up and the account has an address. **A security notice**: when off, nobody is told of a sign-in they did not make. |
| `SIGN_IN_EMAIL_OPT_OUT` | bool | `true` | **live** | People may turn the sign-in e-mail off for their own account (Account, Security). Off: everyone gets it while `SIGN_IN_EMAIL` is on. |
| `SIGN_IN_EMAIL_WHEN` | `new_device`, `every` | `new_device` | **live** | At which sign-ins the e-mail goes. `new_device`: only from a device the account has not signed in from (the first device of an account is recorded without an e-mail). `every`: at each sign-in. Clearing cookies, a private window or another browser counts as a new device. Needs a super admin's password and a fresh check to change. |
| `SIGN_IN_KNOWN_DEVICES` | int | `20` | **live** | Devices remembered per account for the sign-in e-mail (1 to 200); the oldest are dropped first. Shown on **My account** with **Forget**. |
| `DEVICE_COOKIE_DAYS` | int | `400` | **live** | Days the browser keeps its device cookie `sudoo_device` (1 to 3650), renewed at each sign-in. The cookie is HttpOnly, SameSite=Lax, Secure on HTTPS, and holds a random value; the panel keeps only a keyed digest of it. |
| `SIGN_IN_METHODS` | str | `password,github` | **live** | How accounts sign in unless an administrator chose otherwise for one (Accounts, **Sign-in**), comma-separated: `password`, `email_code` (a 6-digit code sent by e-mail, no password) and `github` (**Continue with GitHub**). At least one super admin always keeps `password` (break glass): a value without it is refused unless a super admin has Password chosen on their own account. |
| `CLIENT_SIGN_IN_METHODS` | str | `email_code` | **live** | The same for client accounts (people invited to follow their own projects). |
| `EMAIL_CODE_SIGN_IN` | bool | `true` | **live** | Offer **Send me a code** on the sign-in page, for the accounts whose methods include `email_code`. Works only when e-mail is set up. |
| `EMAIL_CODE_SENDS_PER_HOUR` | int | `10` | **live** | Sign-in codes by e-mail one address may ask for per hour (1 to 1000; an IPv6 address counts as its /64). Each account also gets at most one new code a minute. |
| `EMAIL_CODE_SENDS_PER_HOUR_PER_ACCOUNT` | int | `10` | **live** | Sign-in codes by e-mail one account is sent per hour, from all addresses together (1 to 1000). Over it no code is sent and the sign-in page answers the same. There is no cap on wrong tries per account. |
| `GITHUB_SIGN_IN` | bool | `false` | **live** | Offer **Continue with GitHub** on the sign-in page. Needs the panel's GitHub App (**GitHub** page) with `https://<panel>/login/github` as a callback URL ([Admin guide](ADMIN_GUIDE.md#sign-in-with-github)). |
| `GITHUB_SIGN_IN_ORGS` | str | empty | **live** | GitHub organisations, comma-separated, whose members may sign in with GitHub without an invitation; an account is created at their first sign-in. Empty: only people who have an account or an invitation. The App must be installed on these organisations. |
| `GITHUB_SIGN_IN_ROLE` | `member`, `viewer`, `developer`, `maintainer`, `admin` | `member` | **live** | The panel role of an account created for a member of `GITHUB_SIGN_IN_ORGS`. `member` has no rights by itself: each project's role comes from GitHub or from the project's Access tab. |
| `GITHUB_SIGN_IN_SKIPS_SECOND_FACTOR` | bool | `false` | **live** | Accept GitHub's own two-factor authentication in place of the panel's second factor, for people whose GitHub account has it on. Off: `REQUIRE_SECOND_FACTOR` applies after GitHub as after a password ([Security](SECURITY.md#sign-in-with-github-and-e-mail-codes)). |
| `GITHUB_ACCESS_FROM_REPOSITORIES` | bool | `true` | **live** | With `GITHUB_SIGN_IN`: for accounts linked to GitHub (except super admins and administrators), a project's role follows their permission on its repository: admin gives Admin, maintain Maintainer, write Developer, triage or read Tester, none hides the project. A grant to the person still wins. |
| `GITHUB_ACCESS_CHECK_MINUTES` | int | `15` | **live** | How often those permissions, and the members of GitHub teams given a project role, are read from GitHub again (1 to 1440), besides at each sign-in. |
| `GITHUB_READ_ROLE` | `viewer`, `tester` | `viewer` | **live** | The project role GitHub's read permission gives, for projects made from now on: `viewer` (can see the project) or `tester` (can also open Odoo on staging and development with Connect). Projects made earlier keep `tester` until a project Admin changes it on the project's Access tab. Triage always gives Tester. See [Admin guide](ADMIN_GUIDE.md#sign-in-with-github). |
| `PROJECT_ACCESS_MODEL` | `project_roles`, `legacy` | `project_roles` | **live** | The access model of new projects: project roles (Viewer, Tester, Developer, Maintainer, Admin, each with its rights per stage; [Admin guide](ADMIN_GUIDE.md#project-roles)) or `legacy` (the panel role limited by the project's grant, the same in every stage). Projects made before project roles existed keep `legacy` until an admin switches them on their **Access** tab. |
| `ACCESS_EMAILS` | bool | `true` | **live** | E-mail people when they get access to a project, when their role there changes and when it ends (never twice for the same change). |
| `ROLE_CHANGE_EMAILS` | bool | `true` | **live** | E-mail people when their panel role is raised or lowered (for example Administrator to Super admin, or back): the old and new role, who changed it and when, what they can now do or can no longer do, that they were signed out, and for a new super admin that the authenticator app will be asked for. In their own language; never blocks the change. |
| `ACCESS_REQUESTS` | bool | `true` | **live** | People may ask a project's admins for temporary access: a higher role in one stage, for a few hours, with a reason. |
| `ACCESS_REQUEST_MAX_HOURS` | int | `8` | **live** | The longest temporary access that can be asked for (1 to 168 hours). |
| `ACCESS_REVIEW` | bool | `true` | **live** | E-mail each project's admins, every `ACCESS_REVIEW_DAYS`, the list of who has access and why. |
| `ACCESS_REVIEW_DAYS` | int | `30` | **live** | Days between two access reviews of a project (1 to 365). |
| `MAILER` | str | `smtp` | **restart** | How the panel sends e-mail: `smtp` or `none`. |
| `MAIL_FROM` | str | empty | **live** | Sender, for example `Sudoo.sh <no-reply@your-site.com>`; empty: `SMTP_USERNAME`. |
| `SMTP_HOST` | str | empty | **live** | The mail server, for example `mail.your-site.com`. Empty: no e-mail, and no e-mail codes. |
| `SMTP_PORT` | int | `587` | **live** | `587` with `starttls`, `465` with `ssl`. |
| `SMTP_SECURITY` | str | `starttls` | **live** | `starttls`, `ssl` or `none` (only for a mail server on the same machine). |
| `SMTP_USERNAME` | str | empty | **live** | Usually the full address of the mailbox. |
| `SMTP_PASSWORD` | str | empty | **live** | Its password (often an "app password"). Secret: write-only on the Settings page. |
| `MAIL_TEMPLATES_DIR` | str | empty | **live** | A folder with a `layout.html` that replaces the frame every e-mail shares (`src/sudoo/mail/templates/layout.html`). The texts of the e-mails are changed on the **E-mail templates** page instead ([Admin guide](ADMIN_GUIDE.md)). |
| `MAIL_ARABIC_DIGITS` | bool | `false` | **live** | Arabic e-mails write the numbers of dates with Arabic-Indic digits (٢ ديسمبر ٢٠٢٦); off: Western digits (2 ديسمبر 2026). Day and month names are Arabic either way. |

E-mails are HTML in the style of Odoo's own (a white card, the title on the left, the product name on the right,
a button and a footer), with a plain-text version for mail programs that show text only. A super admin changes
their subjects and texts on the **E-mail templates** page. Sign-in codes also say
when, from which address and which browser they were asked for. The code can be selected with one tap; Gmail's
apps also offer their own **Copy code** button.

### Gmail

1. On the Google account that will send the e-mails, turn on **2-Step Verification**
   (myaccount.google.com, Security).
2. Create an **app password**: myaccount.google.com/apppasswords, name it `Sudoo.sh`. Google shows 16 letters once.
3. In the panel, open **Settings**, then **E-mail**, and enter:

   | Field | Value |
   | :--- | :--- |
   | Mail server | `smtp.gmail.com` |
   | Port | `587` |
   | Encryption | STARTTLS |
   | User name | your Gmail address |
   | Password | the app password |
   | Sender | `Sudoo.sh <your.address@gmail.com>` |

   Click **Save**, then **Send a test** and enter an address to send the test e-mail to. The changes apply at
   once.

4. Or put the same values in `/opt/odoo/manager/.env`:

   ```
   MAILER=smtp
   SMTP_HOST=smtp.gmail.com
   SMTP_PORT=587
   SMTP_SECURITY=starttls
   SMTP_USERNAME=your.address@gmail.com
   SMTP_PASSWORD=the16letterapppassword
   MAIL_FROM=Sudoo.sh <your.address@gmail.com>
   ```

   and apply and test them on the server:

   ```
   cd /opt/odoo/manager && docker compose up -d
   docker exec sudoo-panel sudoo.sh test-email you@example.com
   ```

Gmail sends from the signed-in address (or an alias added under Gmail's **Send mail as**), at most about 500
messages a day for a personal account. With Google Workspace on your own domain, use the domain's address. When
the test fails, the message shows the mail server's answer; for Gmail the password must be an app password, not
the account's password.

### Your website's mailbox

The same fields on the Settings page, or in `.env`:

```
MAIL_FROM=Sudoo.sh <no-reply@your-site.com>
SMTP_HOST=mail.your-site.com
SMTP_USERNAME=no-reply@your-site.com
SMTP_PASSWORD=...
```

---

## Limits

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `RATE_LIMITER` | str | `memory` | **restart** | Where request counts are kept: `memory`. |
| `RATE_LIMIT_READS_PER_MINUTE` | int | `600` | **live** | Requests that read, per minute, per signed-in user or API token (per address before signing in); 0: no limit. |
| `RATE_LIMIT_CHANGES_PER_MINUTE` | int | `60` | **live** | Requests that change something, per minute, counted the same way; 0: no limit. |
| `MAX_CONCURRENT_REQUESTS` | int | `8` | **live** | Requests the panel works on at once; the next ones wait their turn (0 to 64; 0: no limit). The panel is one process: more at once only makes each slower. |
| `REQUEST_QUEUE_SECONDS` | float | `10` | **live** | Seconds a request waits for its turn before it is answered 503 "busy, try again" with `Retry-After`, nothing done (1 to 120). `/healthz` and following a log never wait. |
| `MAX_INSTANCES` | int | `0` | **live** | Instances on this server at most, those being created included; 0: no limit. |
| `MAX_INSTANCES_PER_USER` | int | `0` | **live** | Instances one person or API token may have created (or be creating) and not yet deleted; 0: no limit. |
| `CREATE_COOLDOWN_MINUTES` | float | `0` | **live** | Minutes one person or token must wait between two creations, for example `60`; 0: no wait. |
| `APPS_MAX_VERSIONS` | int | `10` | **live** | Odoo versions one call of the module picker's list of apps (`GET /odoo-apps`) may name at most (1 to 50). Used when a starter data template or an instance is meant for several versions. |
| `MAX_INITIAL_MODULES` | int | `200` | **live** | Modules one may choose to install in a new instance's database at most (the module picker of New instance and Create instance, 1 to 2000); Odoo installs their dependencies as well. |

Answers over a request limit are `429 Too Many Requests` with `Retry-After`; every limited answer carries
`RateLimit-Limit`, `RateLimit-Remaining` and `RateLimit-Reset`.

### Capacity

How many instances the server runs comfortably at the same time, and when the panel warns. The panel never refuses
an instance because of these figures unless `MAX_RUNNING_INSTANCES` is set; how the estimate is made:
[How many instances can my server run?](ADMIN_GUIDE.md#how-many-instances-can-my-server-run).

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `CAPACITY_RESERVE_MB` | int | `1024` | **live** | Memory kept free for the operating system, Docker and the file cache, in MB. `CAPACITY_RESERVE_PERCENT` of the server's memory is added to it. |
| `CAPACITY_RESERVE_PERCENT` | float | `10` | **live** | A share of the server's memory kept free in addition to `CAPACITY_RESERVE_MB`, 0 to 90. |
| `CAPACITY_INSTANCE_MEMORY_MB` | int | `700` | **live** | Memory one running instance is counted with until the panel has measured one (a few measurements of a running instance in the last hour), in MB. |
| `CAPACITY_WARNING_PERCENT` | float | `85` | **live** | Server memory use, in %, from which the dashboard warns that instances may slow down; also the share of the processor the estimate lets instances use. |
| `MAX_RUNNING_INSTANCES` | int | `0` | **live** | Instances running at once at most, those being created or started included: creating or starting one more (in the panel or the API) is refused with 403. A visitor opening a paused instance starts it only while the limits leave room (this one and the per-person limits); otherwise they see a "Not starting right now" page and the instance starts when there is room or by hand. 0: never refused, only warned. Production instances are never refused by it. |
| `SLOT_STORE_WAIT_SECONDS` | int | `5` | **live** | Seconds (1 to 9) a start waits to check the running limit and record that it holds a slot, or a job waits to record that it ended, before the start is refused with 503 ("try again") or the record is retried. The slots jobs hold are kept in the panel's storage (see the admin guide), so they survive a restart and are seen by every panel process on the host. Raise it only if the database is slow. |
| `CAPACITY_QUEUE` | bool | `false` | **live** | When `MAX_RUNNING_INSTANCES` or the per-person limit is reached, creating a non-production instance or starting a paused one waits in a line and starts by itself, in queue order, when there is room (a request whose own person is at their limit is passed over), instead of the 403 refusal. Production is never queued, and an upgrade test is still refused at once. The line is kept in the panel's storage and survives a restart. |
| `MAX_RUNNING_NON_PRODUCTION_PER_USER` | int | `0` | **live** | Non-production instances one person may have running or starting at once (the ones they created); one more is refused. 0: no limit. An administrator can set another number for a person on their page. Production instances are never counted or refused. |

---

## Gateway

Where the gateway in front of every instance runs, and what it accepts from visitors ([Gateway](concepts/GATEWAY.md)).
Request bodies are passed on to Odoo piece by piece as they arrive, so an upload never sits whole in memory; these
limits keep one visitor from tying up the gateway that every instance shares.

With `GATEWAY_MODE=service` the gateway runs in its own container, `sudoo-gateway`, which has no `.env`: the panel
hands it the values below (also those changed in the panel) through `<ODOO_ROOT>/gateway/routes.json` within two
seconds. Set them in the panel's `.env` or in the panel, as always.

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `GATEWAY_MODE` | text | `service` | `.env` only | Where the gateways run. `service`: in their own container (`sudoo-gateway`, in `compose.yaml`), so the instances keep answering while the panel restarts or is down; while that container is not running, the panel serves the instances itself. `embedded`: inside the panel process, as before version 3.0 (the instances stop answering while the panel restarts; a `sudoo-gateway` container that runs gives the ports back and stays idle). Switching either way needs no connector restart: see [Administrator Guide, section 8](ADMIN_GUIDE.md#8-services-files-and-folders-on-the-server). |
| `GATEWAY_TAKEOVER_SECONDS` | float | `10` | `.env` only | `service` only: seconds the gateway service may not answer the panel (2 to 600) before the panel serves the instances itself. When the service stopped normally, the panel takes over at once. |
| `GATEWAY_MAX_UPLOAD_MB` | int | `2048` | **live** | Largest request body a visitor may send to an instance (file uploads, imports), in MB. Larger ones get `413 Content Too Large` before Odoo sees them. |
| `GATEWAY_IDLE_TIMEOUT_SECONDS` | float | `120` | **live** | Seconds a visitor may send nothing while sending a request body (5 to 3600); then the gateway answers `408 Request Timeout` and frees the connection. |
| `GATEWAY_WEBSOCKET_MAX_MESSAGE_MB` | int | `16` | **live** | Largest single WebSocket message passed to or from Odoo (Odoo's own live updates are far smaller); a larger one closes that connection (code 1009). |
| `GATEWAY_HEADER_TIMEOUT_SECONDS` | float | `30` | `.env` only | Seconds a visitor's connection has to send a request's line and headers (1 to 3600), counted from when it opens and again after every answer; then the gateway closes it. Requests being answered are not affected: long polling, WebSockets and slow uploads (see `GATEWAY_IDLE_TIMEOUT_SECONDS`) keep going. |
| `GATEWAY_MAX_CONNECTIONS` | int | `1000` | `.env` only | Visitors' connections open at once to one instance's gateway. A new one beyond it is answered `503 Service Unavailable` (`Retry-After: 5`) and closed. A browser tab of Odoo uses up to about 7. |
| `GATEWAY_MAX_CONNECTIONS_TOTAL` | int | `4000` | `.env` only | Visitors' connections open at once to all gateways together; beyond it, the same `503`. Each one can use two of the panel's open files (the visitor's and the one to Odoo): keep this well below the open-files limit of the process that runs the gateways (`ulimit -n` in the `sudoo-gateway` container, or `sudoo-panel` with `GATEWAY_MODE=embedded`). |

### Production access rules (beta)

Who may open a production instance, by country and by address, applied by the gateway
([User Manual](USER_MANUAL.md#production-access-rules-beta), [Administrator Guide](ADMIN_GUIDE.md#31-production-access-rules-beta),
[Security](SECURITY.md#21-production-access-rules-beta)). The rules themselves are set per instance, in its **Settings**
tab; these settings are for the whole panel. The gateway service gets them through `routes.json`, like the settings
above.

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `ACCESS_RULES_BETA` | bool | `false` | **live** | Shows the feature (a **Beta** badge marks it) and lets the rules apply. Off: the feature is hidden, no rule applies and no country database is downloaded; rules already set are kept for when it is switched on again. |
| `ACCESS_RULES_GEO_MISSING` | text | `open` | **live** | What a country rule does while the country database is missing: `open` lets the country part of the rule pass (the panel shows a warning on every instance with country rules), `closed` lets nobody in by country (address rules, exceptions and the panel's passes still work). |
| `ACCESS_RULES_GEO_DOWNLOAD` | bool | `true` | **live** | Download the DB-IP Lite country database once a month (only while `ACCESS_RULES_BETA` is on). Off: nothing is downloaded, and a table already there keeps being used ([Administrator Guide](ADMIN_GUIDE.md#31-production-access-rules-beta)). |
| `ACCESS_RULES_GEO_URL` | text | `https://download.db-ip.com/free/dbip-country-lite-{year}-{month}.csv.gz` | **live** | Where the monthly country database comes from; `{year}` and `{month}` are filled in. Must be `https://`. A DB-IP country CSV file (start address, end address, country code), compressed with gzip or not. |
| `ACCESS_RULES_GEO_MAX_AGE_DAYS` | int | `45` | **live** | The country database counts as out of date when it was built more than this many days ago (1 to 3650). While `ACCESS_RULES_BETA` is on and the database is missing or out of date, administrators see a standing alert in the panel. |
| `ACCESS_RULES_PASS_HOURS` | float | `8` | **live** | How long the pass given when someone opens a production instance from the panel (**Open Odoo**, **Connect as**) lets their browser through the rules, in hours (up to 24). Saving new rules ends every pass given before. |
| `ACCESS_RULES_MAX_USED_PASSES` | int | `100000` | **live** | How many used passes the gateway remembers at once (one small file each in `GATEWAY_DIR/passes/`, kept until the pass expires; 1000 to 10,000,000). When this many are remembered, no new pass is accepted until some expire (fails closed). |
| `ACCESS_RULES_SHOW_IP` | bool | `false` | **live** | Show visitors their full address on the blocked page. Their country and a reference are always shown. |
| `ACCESS_RULES_CONTACT` | text | (empty) | **live** | The "contact the administrator" line of the blocked page, up to 300 characters. Empty: made from `ADMIN_CONTACT_NAME`, `ADMIN_CONTACT_PHONE` and `ADMIN_CONTACT_EMAIL`, in the visitor's language. |

---

## Custom domains

Instances answering on your own names, such as `erp.client.com`, over https
([Administrator Guide, Custom domains](ADMIN_GUIDE.md#19-custom-domains-and-certificates)). On (`acme`) by default
with `EXPOSURE=direct`. Every value here can be changed on the Settings page except the two ports.

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `CUSTOM_DOMAINS` | text | empty: `acme` with direct, `external` with proxy, `off` with tunnel | **live** | `off`: no custom domains (recorded ones are kept, not served). `acme`: the gateway answers custom domains on ports 80 and 443 of the server, gets a certificate for each from the ACME authority and renews it; needs a server that accepts connections on those ports. `external`: something in front (your own proxy) handles https and sends the visits to the instance's gateway port; the panel only records the domains, checks that they reach the instance, and uses the primary one as its address. Choosing `acme` means agreeing to the ACME authority's terms of service (Let's Encrypt's subscriber agreement). |
| `ACME_DIRECTORY` | text | `production` | **live** | The ACME authority: `production` (Let's Encrypt), `staging` (Let's Encrypt's test authority: certificates browsers do not trust, with far higher limits, for trying the setup out) or the `https://` address of another authority's ACME directory. |
| `ACME_EMAIL` | text | empty | **live** | Contact e-mail given to the ACME authority when the panel creates its account there; empty: `ADMIN_CONTACT_EMAIL`, or none. |
| `CERTIFICATE_RENEW_DAYS` | int | `30` | **live** | Renew a certificate this many days before it expires (1 to 90); a short-lived certificate is renewed a third of its lifetime before it expires at the latest. |
| `CERTIFICATE_RETRY_MAX_HOURS` | float | `24` | **live** | After a failed issuance or renewal the panel tries again after 5 minutes, then 10, 20 and so on, at most this many hours apart (1 to 168). |
| `DOMAINS_PER_INSTANCE` | int | `5` | **live** | Custom domains one instance may have (0 to 100); `0`: none. |
| `DOMAIN_DNS_TARGET` | text | empty | **live** | The server's public name (or address) custom domains point to; empty: `PUBLIC_HOST`. A name is shown to users as a CNAME record, an address as an A or AAAA record. Without either, no domain can be checked. |
| `DOMAIN_DNS_TIMEOUT_SECONDS` | float | `5` | **live** | Seconds one DNS lookup of a custom domain may take (1 to 60). |
| `DOMAIN_HTTP_PROBE` | bool | `true` | **live** | Before asking for a certificate, fetch a check answer through the domain over http (port 80), as the ACME authority will, so a closed port is reported clearly instead of costing a failed attempt. Turn it off when the server cannot reach its own public address (some networks do not allow it). |
| `MOVED_CERTIFICATE_CHECK_CHAIN` | bool | `true` | **live** | A custom-domain certificate that comes with a moved instance from its old server is kept only when its chain leads to a trusted authority (the system's trust store; not checked while `ACME_DIRECTORY` is `staging`). Otherwise this server asks for its own. The certificate's key must match it either way. |
| `MOVED_CERTIFICATE_MAX_DAYS` | number | `100` | **live** | The longest remaining lifetime, in days, a moved certificate may have to be kept. A longer one is replaced by this server's own certificate. `0`: no limit. |
| `DOMAIN_HTTP_PORT` | int | `80` | `.env` only | Port the gateway answers custom domains on over http: ACME checks and the redirect to https. The ACME authority always connects to port 80: change this only when something forwards port 80 to it. |
| `DOMAIN_HTTPS_PORT` | int | `443` | `.env` only | Port the gateway answers custom domains on over https. |
| `MANAGED_SUBDOMAINS` | bool | `true` | **live** | Give each instance a name under Sudoo.sh's domain, `<branch>.<stage>.<company>.<base>`, when the linked Sudoo.sh account offers them (every plan; [Administrator Guide, Managed subdomains](ADMIN_GUIDE.md#managed-subdomains)). Sudoo.sh keeps the DNS records; the gateway answers the name on `DOMAIN_HTTP_PORT` / `DOMAIN_HTTPS_PORT` and the panel gets and renews its certificate itself, whatever `CUSTOM_DOMAINS` says (ports 80 and 443 must reach the server). `false`: no name is asked for and none is served; names held are released when their instance is deleted. |
| `MANAGED_SUBDOMAIN_COMPANY` | text | empty | **live** | The company part of the names (a DNS label: `a`-`z`, `0`-`9`, `-`), asked for with the account's first name; empty: Sudoo.sh makes it from the company's name. It cannot change once the account has a name. |
| `MANAGED_SUBDOMAINS_CHECK_MINUTES` | int | `15` | **live** | Minutes between two comparisons of the instances with their names (1 to 1440); new and deleted instances and branch or stage changes are handled at once. |
| `PANEL_MANAGED_NAME` | bool | `true` | **live** | `direct`: when neither `PANEL_DOMAIN` nor `PUBLIC_HOST` gives the panel a name, ask the linked Sudoo.sh account for one under Sudoo.sh's domain, `panel.<company>.<base>`, and serve the panel there with a certificate from the ACME authority ([Administrator Guide, The panel's own managed name](ADMIN_GUIDE.md#the-panels-own-managed-name)). Needs `MANAGED_SUBDOMAINS`. `false`, or once a name is set: the name is released and the panel goes back to the server's address. |

---

## Ports

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `PANEL_PORT` | int | `9000` | `.env` only | Port of the panel: the web app (container `sudoo-web`) listens here. |
| `PANEL_WORKERS` | int | `1` | `.env` only | Worker processes of the backend (gunicorn), 1 to 16, each with 32 threads. Everything that decides correctness (sign-in limits, jobs, one-time codes, settings, locks) is shared by them; one at a time runs the background work, the gateway link and the live events, and another takes over when it stops. |
| `API_PORT` | int | `9002` | `.env` only | Port of the backend (container `sudoo-panel`), on 127.0.0.1 only; the web app forwards `/api`, `/hooks` and `/docs` to it. |
| `EVENTS_PORT` | int | `9001` | `.env` only | Port of the live event stream (`/api/v1/events`), on 127.0.0.1 only. |
| `GATEWAY_PORT_START` | int | `8069` | `.env` only | First gateway port (one per instance). |
| `ODOO_PORT_START` | int | `28069` | `.env` only | First Odoo port (one per instance, 127.0.0.1 only). |

---

## Behaviour

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `IDLE_HOURS` | float | `6` | **live** | Pause an instance after this many hours without visits; 0: never. |
| `FORGOTTEN_PAUSE_MINUTES` | int | `60` | **live** | Pause an instance (never production) whose Odoo was stopped without an error while only its database keeps running, once both have been so for this many minutes; 0: never. |
| `AUTO_PAUSE` | bool | `true` | **live** | New instances pause when idle (each instance can change it). |
| `AUTO_UPDATE` | bool | `true` | **live** | New instances get new code from their branch automatically. |
| `AUTO_UPGRADE` | bool | `true` | **live** | New instances upgrade changed modules after an update. |
| `DELETE_AFTER_DAYS` | int | `30` | **live** | Default lifetime of a new instance, in days; 0: keep. The end date counts from creation, and each person can choose another lifetime when creating. |
| `METRICS_INTERVAL_SECONDS` | float | `5` | **live** | Seconds between two measurements of the server and the instances (2 to 60). One hour of figures is kept in memory; instance figures are also kept on disk (the next four settings). |
| `CONTAINER_LIST_SECONDS` | int | `60` | **live** | How often every container on the server is listed, in seconds, to find ones the panel does not know. The instances' own are read at every measurement (`METRICS_INTERVAL_SECONDS`) in any case, and new ones are noticed at once; 0: list at every measurement, which costs far more processor time. 0 to 3600. |
| `METRICS_HISTORY_DAYS` | int | `7` | **live** | Days of instance figures kept on disk for the chart's longer ranges (1 to 90). They are in their own file, `<ODOO_ROOT>/manager/metrics.db`, apart from the panel's data; deleting it loses only older chart figures. A chart range longer than this is shown as unavailable. |
| `METRICS_RAW_HOURS` | int | `2` | **live** | Hours every measurement is kept on disk (1 to 24). |
| `METRICS_FIVE_MINUTE_HOURS` | int | `48` | **live** | Hours 5-minute points (the average of each 5 minutes) are kept on disk (1 to 2160). Older figures are kept as hourly points, up to `METRICS_HISTORY_DAYS`. A chart range uses the finest points kept for all of it: with the defaults, 1 hour every measurement, 6 hours to 2 days 5-minute points, 7 and 30 days hourly points. |
| `METRICS_WRITE_SECONDS` | int | `60` | **live** | Seconds measurements wait in memory before they are written to disk together (5 to 3600). A restart loses at most this much. |
| `DAILY_BACKUPS` | bool | `true` | **live** | Once a day, back up every instance that was used since its last daily backup. Each instance keeps only its latest daily backup, or, while `BACKUP_RETENTION` is on, the ones its keep policy keeps (`BACKUP_KEEP_DAILY`, `BACKUP_KEEP_WEEKLY`, `BACKUP_KEEP_MONTHLY`); they are removed when the instance is deleted. |
| `DAILY_BACKUP_TIME` | text | `00:00` | **live** | When the daily backups run, `HH:MM` on a 24-hour clock, in `TIMEZONE`. |
| `TIMEZONE` | text | `UTC` | **live** | Time zone of `DAILY_BACKUP_TIME` and of the times in backup names shown in the panel, for example `Africa/Cairo`. |
| `BACKUP_SCHEDULE_PRODUCTION` | text | `daily` | **live** | How often production instances are backed up automatically: `daily` (at `BACKUP_TIME_PRODUCTION`), or every `12h`, `8h`, `6h`, `4h`, `3h`, `2h` or `1h`, counted from that time (with `00:00` and `6h`: 00:00, 06:00, 12:00, 18:00). Every N hours adds hourly backups of an instance used since its last backup; the daily backup is still taken. A project or a branch may choose more often, never less. |
| `BACKUP_SCHEDULE_STAGING` | text | `daily` | **live** | The same for staging instances. |
| `BACKUP_SCHEDULE_DEVELOPMENT` | text | `daily` | **live** | The same for development instances. |
| `BACKUP_TIME_PRODUCTION` | text | empty | **live** | When production's daily backup runs (`HH:MM`, in `TIMEZONE`); empty: `DAILY_BACKUP_TIME`. |
| `BACKUP_TIME_STAGING` | text | empty | **live** | The same for staging; empty: `DAILY_BACKUP_TIME`. |
| `BACKUP_TIME_DEVELOPMENT` | text | empty | **live** | The same for development; empty: `DAILY_BACKUP_TIME`. |
| `BACKUP_SECRETS_KEEP_DAYS` | int | `365` | `.env` only | Days the secrets of a backup (an encryption key, kept apart from the file people download) stay on this server after they were saved when the backup itself is not on it any more, for copies in other storage; 0: always. |
| `BACKUP_KEEP_HOURLY` | int | `24` | **live** | Hourly backups kept per instance: the newest this many (1 to 1000); older ones are deleted when a new one is taken. |
| `BACKUP_DELETE_PROTECT_HOURS` | float | `24` | **live** | Backups (and off-site copies) younger than this many hours cannot be deleted by hand (0 to 8760; `0`: no age protection). The newest backup of each instance can never be deleted by hand, whatever this says. The panel's own retention is not concerned, except the before-update backups beyond `BACKUPS_KEEP_BEFORE_UPDATE`, which wait for it too. |
| `BACKUPS_KEEP_BEFORE_UPDATE` | int | `3` | **live** | Before-update backups kept per instance and database: the newest this many (0 to 1000; `0`: no limit). An update no longer deletes the previous one: an older one is deleted only once it is older than `BACKUP_DELETE_PROTECT_HOURS` and is not the instance's newest backup. Every deletion the panel makes on its own is written to the audit log with the reason. |
| `BACKUP_RETENTION` | bool | `false` | **live** | Delete local backups by the keep policy and by age (the next six settings). Off: nothing is deleted by them, and each instance keeps only its latest daily backup. The newest good backup of each instance is never deleted. |
| `BACKUP_KEEP_DAILY` | int | `7` | **live** | Daily backups kept per instance: the newest of each of this many most recent days that have one (1 to 3650). When it is not set, an older `BACKUP_KEEP_DAYS_PRODUCTION` or `BACKUP_KEEP_DAYS_OTHER` that is set (in `.env` or the panel) gives the number for its stage; once `BACKUP_KEEP_DAILY` is set, it wins. |
| `BACKUP_KEEP_WEEKLY` | int | `4` | **live** | Also kept: the newest daily backup of each of this many most recent weeks (starting on `BACKUP_KEEP_WEEK_START`, in `TIMEZONE`) that have one (0 to 520; 0: none). |
| `BACKUP_KEEP_WEEK_START` | text | `monday` | **live** | The day a week starts on for `BACKUP_KEEP_WEEKLY` (`monday` ... `sunday`, in `TIMEZONE`). |
| `BACKUP_KEEP_MONTHLY` | int | `3` | **live** | Also kept: the newest daily backup of each of this many most recent months that have one (0 to 600; 0: none). |
| `BACKUP_KEEP_DAYS_PRODUCTION` | int | `14` | **live** | Days a production instance's before-update, before-repair, staging-copy and before-upgrade backups are kept (1 to 3650). Before the keep policy it also counted the days of daily backups; see `BACKUP_KEEP_DAILY`. |
| `BACKUP_KEEP_DAYS_OTHER` | int | `7` | **live** | The same for staging and development instances (1 to 3650). |
| `BACKUP_KEEP_BEFORE_UPGRADE_DAYS` | int | `0` | **live** | Days the backups taken before an Odoo upgrade (`before-upgrade`) are kept (0 to 3650). `0`: as before, the days of `BACKUP_KEEP_DAYS_PRODUCTION` or `BACKUP_KEEP_DAYS_OTHER`. |
| `BACKUP_KEEP_MANUAL_DAYS` | int | `30` | **live** | Days manual backups and the backups taken before an instance was deleted are kept (1 to 3650). |
| `ROLLBACK_HOURS` | float | `24` | **live** | After a restore, the state the instance had before it is kept this many hours (up to 720), and the instance page offers **Rollback** meanwhile. Then that backup is removed. That of an unfinished copy of production stays until the copy is finished or deleted. |
| `SAFE_UPDATES` | bool | `true` | **live** | Before an update that changes an instance's code (a push to its branch, **Get latest code**, **Update submodules**), back up its database and files (kind `before-update`); if the update then fails, put the previous code back, restore that backup when the database may have changed, and start Odoo again. `false`: updates run as before, without the backup and the automatic rollback. See [Keeping the code up to date](USER_MANUAL.md#6-keeping-the-code-up-to-date). |
| `UPDATE_STOP_BEFORE_BACKUP` | bool | `true` | **live** | For an update that stops Odoo to upgrade modules, with the `SAFE_UPDATES` backup. `false`: the backup is taken while Odoo serves, then the code is downloaded and Odoo stops; what is written from the start of the backup until then is lost when the update fails and the backup is put back. `true`: the code is downloaded and prepared while Odoo serves, then Odoo stops, the backup is taken and the modules are upgraded; nothing is lost, and the instance is also away while the backup is taken. Updates without an upgrade never stop for the backup. A change of an instance's products that installs or removes modules, and **Use this branch for production** with `BRANCH_PRODUCTION_SWITCH_MAINTENANCE=false`, follow it too; for products Odoo stops before their code is downloaded. Updates applied with `SEAMLESS_UPGRADE_MODE_<STAGE>=rehearse_then_hold` take their snapshot with Odoo stopped already, whatever this says. |
| `UPDATE_KEEP_UNDONE_STATE` | bool | `true` | **live** | When a change is undone after Odoo ran on the new version and the backup from before it is put back, first keep what the instance holds in a `manual` backup with a comment; the job's message names it. For updates that upgrade modules (rehearsed ones too), **Use this branch for production** and a change of an instance's products. Odoo is stopped before it, so the instance is also away while the backup is taken. The disk needs room for the backup and the restore after it (about twice the instance's size and `RESTORE_SPACE_MARGIN_PERCENT`); with less, or when the backup fails, the job warns and the change is undone without it. `false`: what was written after the change is lost. |
| `UPDATE_KEEP_UNDONE_DAYS` | int | `30` | **live** | Days such a backup is kept (0 to 3650), also with `BACKUP_RETENTION` off. The newest backup of an instance stays longer, until there is a newer one. Copies in a backup storage follow `BACKUP_STORAGE_KEEP_DAYS`. `0`: until someone deletes it. |
| `UPDATE_BACKUP_RETRY_TIMES` | int | `3` | **live** | Times an automatic update is tried again after stopping Odoo or its backup failed (0 to 100); each try stops Odoo for a moment. The last failure says so, and the update then waits for a newer commit or **Get latest code**. The regular check for new commits (`polling` in `UPDATE_TRIGGERS`) starts the tries. An update whose download failed is tried again without a limit, first at the next check and then with the same growing pauses. |
| `UPDATE_BACKUP_RETRY_MINUTES` | int | `15` | **live** | Minutes before the first of those tries (1 to 1440); each pause is twice the one before, at most a day. |
| `SEAMLESS_UPDATES_PRODUCTION` | `seamless` or `restart` | `seamless` | **live** | How a code-only update of a production instance on the Docker engine is applied. `seamless`: the new code starts beside the old one, is checked, and visitors switch over without seeing a restart page; `restart`: Odoo restarts with the new code, as before. Updates that upgrade modules follow `SEAMLESS_UPGRADE_MODE_PRODUCTION`. See [Seamless updates](manual/16-seamless-updates.md). |
| `SEAMLESS_UPDATES_STAGING` | `seamless` or `restart` | `seamless` | **live** | The same for staging instances. |
| `SEAMLESS_UPDATES_DEVELOPMENT` | `seamless` or `restart` | `restart` | **live** | The same for development instances. |
| `SEAMLESS_HEALTH_TIMEOUT_SECONDS` | int | `300` | **live** | How long the new code of a seamless update may take to start and pass its checks (30 to 3600 seconds). After that the update falls back to a restart; visitors stay on the old code meanwhile. |
| `SEAMLESS_DRAIN_SECONDS` | int | `60` | **live** | After visitors switch to the new code, how long requests still running on the old code may take to finish before it stops (0 to 900 seconds). |
| `SEAMLESS_SCHEMA_CHECK` | `on` or `off` | `on` | **live** | Before switching, check that every stored field of the new code has its column in the database. A missing column means the update needs a module upgrade: the panel falls back to the usual update. |
| `SEAMLESS_UPGRADE_DETECTION` | `safe` or `strict` | `safe` | **live** | How the panel decides that an update needs no module upgrade. `safe`: a change to a manifest, a data, security or migration file, or to the models and fields of a Python file needs one; static files, tests, translations and documentation never do. `strict`: every Python change in a module needs one too. |
| `CODE_CHECK_MAX_FILE_KB` | int | `2048` | **live** | The largest Python file, in KB, that the panel reads for that decision (64 to 65536). A changed Python file that is larger, or a link in place of one, is not read and counts as needing an upgrade. For ERPNext apps likewise, for a migration. |
| `SEAMLESS_BACKUP_CODE_ONLY` | `on` or `off` | `off` | **live** | Take the before-update backup for seamless code-only updates too. `off`: no backup, as the database does not change and the previous code is kept for a rollback. |
| `SEAMLESS_KEEP_PREVIOUS_HOURS` | float | `24` | **live** | How long the previous code of a seamless update is kept, so **Roll back the code** can switch back to it seamlessly (0 to 720 hours; 0: removed at once). |
| `PROJECT_UPDATE_MODE` | `server`, `seamless` or `restart` | `server` | **live** | What new projects choose for code-only updates. `server`: the instance's stage follows its `SEAMLESS_UPDATES_*` setting. Each project and each branch can change it (build option **Apply code updates**). |
| `SEAMLESS_UPGRADE_MODE_PRODUCTION` | `rehearse_then_hold` or `restart` | `rehearse_then_hold` | **live** | How an update that upgrades modules reaches a production instance on the Docker engine. `rehearse_then_hold`: the upgrade is first rehearsed on an online, neutralised copy of the database while visitors keep working (a failure fails the build and changes nothing), then applied while the gateway holds visitors for a moment, with a fast snapshot to put back on failure; `restart`: Odoo stops, upgrades and starts, as before. See [Seamless updates](manual/16-seamless-updates.md#part-4-updates-that-upgrade-modules). |
| `SEAMLESS_UPGRADE_MODE_STAGING` | `rehearse_then_hold` or `restart` | `rehearse_then_hold` | **live** | The same for staging instances. |
| `SEAMLESS_UPGRADE_MODE_DEVELOPMENT` | `rehearse_then_hold` or `restart` | `restart` | **live** | The same for development instances. |
| `SEAMLESS_HOLD_SECONDS` | int | `20` | **live** | While an upgrade is applied, how long the gateway holds new visits, counted from the start of the hold (0 to 300 seconds). A visit held while the upgrade ends reaches Odoo as if nothing happened; after this time visitors get the **Updating, back in about N minutes** page (HTTP 503 with `Retry-After`), which opens Odoo by itself when it is back. |
| `SEAMLESS_LONG_UPGRADE_MINUTES` | float | `5` | **live** | An upgrade whose rehearsal took longer than this (0 to 1440 minutes) is a long one: it waits for approval where `SEAMLESS_LONG_UPGRADE_ACTION_<STAGE>` is `ask`. |
| `SEAMLESS_LONG_UPGRADE_ACTION_PRODUCTION` | `ask` or `proceed` | `ask` | **live** | What a long upgrade of a production instance does after its rehearsal. `ask`: the instance shows **Ready to apply (~N min)** with **Apply now** and **Apply at** (inside the branch's deploy window when it has one); `proceed`: it is applied at once. Every decision is in the audit log. |
| `SEAMLESS_LONG_UPGRADE_ACTION_STAGING` | `ask` or `proceed` | `proceed` | **live** | The same for staging instances. |
| `SEAMLESS_LONG_UPGRADE_ACTION_DEVELOPMENT` | `ask` or `proceed` | `proceed` | **live** | The same for development instances. |
| `SEAMLESS_FAST_SNAPSHOT` | `on` or `off` | `on` | **live** | Before an upgrade is applied, take a fast snapshot: a PostgreSQL template copy of each database (Odoo is stopped) and a hard-linked copy of its files. When the upgrade fails, the snapshot is renamed back. It is dropped after a success. When it cannot be taken, and with `off`, the usual before-update backup is taken instead (kept by `BACKUPS_KEEP_BEFORE_UPDATE`). |
| `PROJECT_UPGRADE_MODE` | `server`, `rehearse_then_hold` or `restart` | `server` | **live** | What new projects choose for updates that upgrade modules. `server`: the instance's stage follows its `SEAMLESS_UPGRADE_MODE_*` setting. Each project and each branch can change it (build option **Apply upgrades**). |
| `PROJECT_LONG_UPGRADE_ACTION` | `server`, `ask` or `proceed` | `server` | **live** | What new projects choose for long upgrades. `server`: the stage's `SEAMLESS_LONG_UPGRADE_ACTION_*` setting. Each project and each branch can change it (build option **Long upgrades**). |
| `SEAMLESS_MAX_PARALLEL` | int | `1` | **live** | How many seamless updates (a code-only relay or an upgrade rehearsal, each a second copy of Odoo) may run at the same time on this server (1 to 20). More wait in the deploy queue. See [Seamless updates](manual/16-seamless-updates.md#part-6-when-the-server-is-full). |
| `SEAMLESS_MEMORY_HEADROOM_PERCENT` | float | `20` | **live** | Memory of the server kept free when a seamless update starts its second copy of Odoo (0 to 90 percent of the server's memory). The update starts only when the copy's expected memory (the instance's Odoo as measured, else what its limits reserve) fits in the memory available beyond this headroom and beyond the copies already starting. Otherwise it waits in the deploy queue. |
| `SEAMLESS_WHEN_FULL_PRODUCTION` | `wait`, `wait_then_restart` or `restart` | `wait` | **live** | What a seamless update of a production instance does while the server has no room for its second copy. `wait`: it waits in the deploy queue until there is room, or until an admin chooses **Update now with a restart** (so production never restarts by itself); `wait_then_restart`: it waits up to `SEAMLESS_QUEUE_MAX_WAIT_MINUTES`, then runs the usual restart update; `restart`: it runs the usual restart update at once. Each project and each branch can change it (build option **When the server is full**). |
| `SEAMLESS_WHEN_FULL_STAGING` | `wait`, `wait_then_restart` or `restart` | `wait_then_restart` | **live** | The same for staging instances. |
| `SEAMLESS_WHEN_FULL_DEVELOPMENT` | `wait`, `wait_then_restart` or `restart` | `restart` | **live** | The same for development instances. |
| `SEAMLESS_QUEUE_MAX_WAIT_MINUTES` | float | `60` | **live** | How long a seamless update whose stage (or build option) says `wait_then_restart` waits for room before it falls back to the usual restart update (1 to 10080 minutes). |
| `PROJECT_WHEN_FULL` | `server`, `wait`, `wait_then_restart` or `restart` | `server` | **live** | What new projects choose for seamless updates while the server is full. `server`: the stage's `SEAMLESS_WHEN_FULL_*` setting. Each project and each branch can change it (build option **When the server is full**). |
| `ODOOSH_MISSING_MODULES_POLICY` | `warn` or `block` | `warn` | **live** | Custom modules an Odoo.sh backup needs and the project's repository does not have, found by **Check my file**. `warn`: they are listed before production. `block`: production is not imported while one is missing or while a file was not read. Nothing is declared missing when the list of Odoo's own modules for that version is not known here. |
| `PROJECTS_MOVE_FOR_MAINTAINERS` | bool | `true` | **live** | Maintainers hold `projects.move`, the right to run a project's guided move from Odoo.sh (administrators and project admins always do). `false`: only administrators and the project levels that were given it. |
| `ODOOSH_CLIENT_LINK_ENABLED` | bool | `true` | **live** | Members with `projects.move` may make an upload link for a client's Odoo.sh backup (one move, one branch, one file, no account). `false`: no link can be made and the links already made stop working. |
| `ODOOSH_CLIENT_LINK_DAYS` | int | `7` | **live** | Days an upload link works (1 to 90). |
| `ODOOSH_CLIENT_LINK_FAILURES_PER_MINUTE` | int | `10` | **live** | Wrong or ended codes one address may send per minute before it is refused with 429 (1 to 1000). |
| `IMPORT_MAX_GB` | float | `20` | **live** | The largest database dump that can be uploaded with **Import database** on an instance's Backups card (up to 1000). The upload is kept in `BACKUPS_DIR/.imports/` until the import ends, so the server needs this much free disk space besides the backups. |
| `ODOOSH_SSH_ENABLED` | bool | `false` | **live** | Offer the move from Odoo.sh over SSH (a key and a branch's SSH address; the panel runs psql, pg_dump and tar on that build). Off: backup upload only. |
| `ODOOSH_SSH_PANEL_IP` | text | empty | **live** | The public address the panel connects from, shown so a person can allow it in Odoo.sh. |
| `ODOOSH_SSH_FILESTORE_PATH` | text | `~/data/filestore` | **live** | The folder on an Odoo.sh build that holds one filestore folder per database. |
| `ODOOSH_SSH_MAX_GB` | float | `20` | **live** | The most data one pull may take from a build, in GB (above 0, up to 1000). |
| `ODOOSH_SSH_TIMEOUT_MINUTES` | number | `60` | **live** | The longest one pull may take, in minutes (5 to 720). |
| `ODOOSH_SSH_CONNECT_TIMEOUT_SECONDS` | number | `20` | **live** | How long to wait for a build to answer a connection, in seconds (5 to 120). |
| `ODOOSH_SSH_RETRIES` | number | `2` | **live** | How many times a dump or a filestore is started again after a dropped connection (0 to 10). |
| `ODOOSH_SSH_RETRY_PAUSE_SECONDS` | number | `15` | **live** | Seconds to wait before starting again after a dropped connection (1 to 600). |
| `ODOOSH_SSH_MIN_SECONDS_BETWEEN_PULLS` | number | `60` | **live** | The shortest time between two pulls of one project, in seconds (0 to 3600). |
| `LOG_DOWNLOAD_MAX_LINES` | integer | `100000` | **live** | How many lines **Download** on an instance's Logs tab saves at most (the last ones; 1000 to 1000000), and how far back the tab pages through `odoo.log`. |
| `LOG_VIEW_LINES` | integer | `500` | **live** | The lines the live view of an instance's Logs tab opens with and keeps while it follows `odoo.log` (the most recent ones; 100 to 5000), shown as "Up to N recent lines". Earlier lines are still read with **Load earlier lines**. Also the default of `GET /instances/<name>/logs?lines=`. |
| `LOG_VIEW_REFRESH_SECONDS` | text | `5,30,60` | **live** | The refresh intervals the live view of the Logs tab offers, in seconds, comma-separated (1 to 6 of them, each 1 to 3600). The first is the default; each browser remembers the one it picked. |
| `CONFIRM_BY_TYPING` | bool | `true` | **live** | Deleting an instance, upgrading its database to a newer Odoo version, and restoring a backup, rolling back, rebuilding from production or importing a database over it ask the person to type the instance's name before the button works. Off: a plain confirmation is asked instead; the API still needs its confirmation (deleting: `"confirm": true` or the name, and for production `"confirm_production": true` or `"confirm_stage": "production"`). |
| `CONFIRM_BY_TYPING_ACTIONS` | text | `delete,upgrade,restore,rollback,rebuild,import` | **live** | Which of those actions ask for the name while `CONFIRM_BY_TYPING` is on, comma-separated: `delete`, `upgrade` (the database to a newer Odoo version, and cancelling it), `restore` (also Restore another backup), `rollback`, `rebuild` (staging from production), `import` (a database). The others ask a plain question; deleting then needs `"confirm": true` in the API. |
| `CONFIRM_PRODUCTION_RESTART` | bool | `true` | **live** | **Restart** on a production instance asks first, since its users lose access for the minute it takes, and `POST /instances/<name>/actions/restart` needs `"confirm_production": true` for a production instance. Off: one press restarts it, as for development and staging, and the API does not ask for the flag. |
| `RESTORE_TO_NEW_INSTANCE` | bool | `true` | **live** | Offer **Restore to a new instance** next to **Restore**: the backup goes into a new instance of the same branch, or of a development or staging branch of the project, and the instance it was taken from is not touched. Off: the button is gone and the API answers 409. |
| `RECREATE_KEEP_DATA` | bool | `true` | **live** | Offer **Keep the data as it is** on the New instance form when the new instance brings back a deleted one: a backup of that instance, the same name and, where the backup recorded it, the same project. E-mail and scheduled actions then stay on. The data is neutralised unless somebody chooses this. Never where copies are masked, and a backup of a production instance only for a production instance. Off: always neutralised, and the API answers 409. |
| `RESTORE_TO_NEW_STAGES` | text | `development,staging` | **live** | The stages of the project's other branches a backup may go to as a new instance, comma-separated (`development`, `staging`, `production`). The instance's own branch is always offered. A production branch, its own or another, also needs the right to restore there and an explicit confirmation (`"confirm_production": true`): that guard is not a setting. |
| `RESTORE_TO_NEW_NAME` | text | `{instance}-restored-{date}` | **live** | The name a restored instance gets unless the person types one: `{instance}` (the instance the backup comes from, shortened to fit the 28 characters of a panel name) and `{date}`, with lower-case letters, digits and dashes (at most 40). `-2`, `-3`... is added when the name is taken. |
| `RESTORE_TO_NEW_DATE_FORMAT` | text | `%y%m%d` | **live** | How `{date}` is written, in `TIMEZONE`: `%Y` (year), `%y` (its last two digits), `%m`, `%d`, `%H`, `%M` and dashes. |
| `RESTORE_TEST_EVERY_DAYS` | int | `0` | **live** | Test that production's latest backup can really be restored, every this many days: it is restored into a temporary instance, checked (the database opens, the administrator can sign in, the number of installed modules matches the backup) and deleted again; the date of the last verified restore is shown on the production branch. 0: off (as before). Each project can change it. |
| `RESTORE_TEST_OFFSITE` | bool | `true` | **live** | A restore test also tests the latest off-site copy, when off-site backups are set up and the copy can be fetched. |
| `RESTORE_TEST_RESULTS_KEPT` | int | `30` | **live** | Restore test results kept per instance (the newest ones). |
| `RESTORE_PREFLIGHT` | bool | `true` | **live** | Before a restore, check that the server has enough free disk (the state saved first plus the backup's data and RESTORE_SPACE_MARGIN_PERCENT) and memory (RESTORE_MIN_FREE_MEMORY_MB), and refuse the restore with the reason when it has not. Off: the restore starts without the check. |
| `RESTORE_SPACE_MARGIN_PERCENT` | int | `10` | **live** | Extra free disk a restore needs, as a percentage of the backup's data. |
| `RESTORE_MIN_FREE_MEMORY_MB` | int | `256` | **live** | Free memory (MB) the server needs before a restore starts; 0: memory is not checked. |
| `CUTOVER_CHECKLIST` | choice: `off`, `offer`, `require` | `offer` | **live** | The cutover checklist of a production upgrade or move (downtime estimate, freezing writes, final backup, checks afterwards, the way back). "offer": shown and saved in the activity log when ticked, nothing waits for it (as before); "require": the upgrade or move of production waits until it is complete and saved within CUTOVER_CHECKLIST_VALID_HOURS; "off": not shown. |
| `CUTOVER_CHECKLIST_STEPS` | text | `downtime,freeze,final_backup,verify,backout` | **live** | The steps of the cutover checklist, comma-separated, in order: downtime, freeze, final_backup, notify, verify, backout. |
| `CUTOVER_CHECKLIST_VALID_HOURS` | int | `24` | **live** | How long a saved cutover checklist counts for the upgrade or move, in hours. |
| `BUILD_FAILED_MODULES_STATUS` | choice: `warning`, `failed` | `warning` | **live** | The result of a build whose code was deployed but some modules failed to upgrade: "warning" (as before) or "failed". Either way the build shows the module result next to the code. |
| `FAILURE_LOG_LINES` | int | `40` | **live** | Lines of the failed step kept with a failed job and its build: the last ones, with server paths, addresses and secrets (tokens in addresses, passwords, `Authorization` headers, keys) hidden. They are stored with the job and the build history, so they survive a restart, and **Why it failed** shows them (folded away) to people who may read the branch's logs (`instances.logs`); others see the reason only. The failure alert and the e-mail to who pushed carry the last line only. 0 to 500; 0: none kept. |
| `INSTALL_PYTHON_REQUIREMENTS` | bool | `true` | **live** | Builds and code updates install the Python libraries listed in the code's `requirements.txt` files (the repository's root, each module folder and submodules) for that instance, before Odoo starts, with `pip install --user` into the instance's own volume. Each project and branch can change it (build option `python_requirements`). |
| `INSTALL_PYTHON_REQUIREMENTS_TIMEOUT_SECONDS` | int | `600` | **live** | Longest the installation of an instance's Python requirements may take (30 to 7200 seconds); longer fails the build. |
| `INSTALL_PYTHON_REQUIREMENTS_MAX_MB` | int | `500` | **live** | Most space one instance's installed Python requirements may take, in MB (10 to 20000); more fails the build. |
| `REQUIREMENTS_PINNED_ONLY` | bool | `false` | **live** | Only exact versions are accepted in `requirements.txt` (such as `hijridate==2.5.0`); a line without one fails the build. |
| `REQUIREMENTS_REQUIRE_HASHES` | bool | `false` | **live** | Every requirement must carry its `--hash=sha256:...`, and pip checks each download against it. |
| `REQUIREMENTS_ALLOW` | text | empty | **live** | When set, only these Python packages may be installed from `requirements.txt`, comma-separated (pip names); empty: any package. |
| `REQUIREMENTS_DENY` | text | empty | **live** | Python packages that may never be installed from `requirements.txt`, comma-separated (pip names). |
| `REQUIREMENTS_PROTECT_SYSTEM` | bool | `true` | **live** | pip may not replace a library the Odoo image already has (in another version): the image's versions are pip's constraints. |
| `BUILD_PREFLIGHT` | bool | `true` | **live** | Before a build of a project's branch takes a place in the queue, check the repository can be read, the branch exists and every submodule's address is allowed, and stop at once with the exact reason. An update that waited in the deploy queue runs the same check when it starts, against the branch's newest commit. Off: these problems show up later, during the build. |
| `BUILD_PREFLIGHT_PINNED` | bool | `false` | **live** | The repository check before a build also checks that each submodule's pinned commit can be fetched (one more request per submodule). |
| `BUILD_PREFLIGHT_TIMEOUT_SECONDS` | int | `20` | **live** | Seconds each check before a build may take. |
| `CREATE_ACCESS_CHECK` | bool | `true` | **live** | The New instance form and a branch's Create instance dialog check, as soon as a repository and branch are chosen, that the panel can read the repository, the branch exists and every submodule's repository (private ones included) can be read with the access the panel has. A problem is shown in the form with its fix (the Code access page) and Create waits until it is solved (**Check again**). The creation itself also runs the check first while `BUILD_PREFLIGHT` is on, so API and command-line creations fail at once with the same message. Off: the forms do not check. |
| `CREATE_ACCESS_CHECK_CACHE_SECONDS` | int | `60` | **live** | Seconds the result of that check is reused for the same repository and branch, so filling in the form does not ask again and again (0 to 3600; 0: never reused). **Check again** always asks anew, and a creation re-checks a remembered problem before it fails. |
| `CREATE_REPOSITORY_CHECK` | bool | `true` | **live** | Creating an instance of a repository, connecting a repository to an instance, or adding a submodule to one, first asks once whether the panel can read the repository and whether it has the branch; if not, the request is refused at once with what to do. A result of `CREATE_ACCESS_CHECK` that is still remembered is used instead of asking. When the repository does not answer (a time-out, a network problem, too many requests), a branch the panel knows, from its project or its own copy, is accepted as before; any other is refused with the advice to try again. Off: nothing is asked, and the work starts and fails later. A repository or branch that the person does not see is refused all the same, so with this off the answer differs from the one for a repository that does not exist. |
| `CREATE_REPOSITORY_CHECK_SECONDS` | int | `10` | **live** | Seconds that question may take at most, the wait for other git processes included (1 to 60). |
| `ERRORS_TECHNICAL_DETAILS` | bool | `false` | **live** | Failure and problem messages (why a job failed, the checks before a build or a creation, failure e-mails) are written in plain words, without the names of the tools behind them. On: administrators (`settings.manage`, or a super admin) also see a folded **Technical details** line with the original technical reason under the message. The error details and log lines someone opens on purpose are unchanged. |
| `GIT_MAX_PARALLEL` | int | `4` | **live** | Most git processes the panel runs at once to read repositories (its own copies of them, the module lists, the checks before a build; 1 to 64); the others wait their turn. A git server without partial clone support gets a complete copy, and git never fetches missing files one by one. |
| `INSTANCE_OWNER_CHANGE` | choice: `off`, `owner_and_admins`, `admins` | `owner_and_admins` | **live** | Who may change the owner of a staging or development instance: owner_and_admins (its owner and the project's administrators), admins (the project's administrators only), or off. |
| `PROJECT_HANDOFF_EXPORT` | bool | `true` | **live** | Project administrators can download a project's handoff pack: a signed archive with its repository and branches, settings, people and roles, latest backups with checksums, off-site locations and recovery steps (never passwords or keys). |
| `PROJECT_TRANSFER` | bool | `true` | **live** | A project's owner (or an administrator) can hand the project over to another account that has access to it, after typing the project's name. |
| `FULL_EXPORT` | bool | `true` | **live** | Administrators can download a full export of the panel in one click: every project's handoff pack (backups with checksums, code links, settings) in one archive. |
| `PLAN_END_NOTICE_DAYS` | int | `14` | **live** | Days before a trial or plan ends that the Plan page shows what will stop and offers the full export; 0: only once it has ended. |
| `MAIL_INBOUND_TEST` | bool | `false` | **live** | Staging and development instances get a test inbound address (<instance>@MAIL_INBOUND_DOMAIN): e-mails sent there are delivered into that instance only, through Odoo's incoming mail, to test aliases and ticket routing. The panel's form can also send one. Never for production. |
| `MAIL_INBOUND_DOMAIN` | text | empty | **live** | The domain of the test inbound addresses (its MX record points at this server). Empty: only the panel's form can deliver test e-mails. |
| `MAIL_STATUS_PRODUCTION` | bool | `true` | **live** | Production instances show their outgoing mail: sent, failed and queued e-mails of the last MAIL_STATUS_DAYS days and the last error, read from Odoo's mail queue (never the messages themselves). |
| `MAIL_STATUS_DAYS` | int | `7` | **live** | Days of outgoing mail the mail status counts. |
| `MAIL_DAILY_LIMIT` | int | `0` | **live** | The number of e-mails a production instance may send a day with your mail provider, shown next to what it sent today; 0: no limit shown. |
| `SUPPORT_CONTACT` | text | empty | **live** | Who supports this panel's users (a name, an e-mail address or a link), shown on every instance's Who is responsible card. Empty: the help panel's support address. |
| `SUPPORT_BUNDLE_EMAIL` | text | empty | **live** | The support team's e-mail address that Send to support sends an instance's support bundle to (recent log lines, versions, recent changes), after the person checks what is included. Empty: no button. |
| `SUPPORT_BUNDLE_LOG_LINES` | int | `300` | **live** | Recent log lines a support bundle may include. |
| `SERVER_MONTHLY_COST` | float | `0` | **live** | What this server costs a month, entered by the owner: the cost view shares it between the projects by the instances they run. 0: no cost view. |
| `COST_CURRENCY` | text | `USD` | **live** | The currency of the cost view (a three-letter code). |
| `COST_PER_ENVIRONMENT` | float | `0` | **live** | What one environment costs a month with per-environment hosting, for the comparison in the cost view; 0: no comparison. |

### Fixed intervals

These four are read from `.env` only and are not on the Settings page. They are rarely changed; the defaults suit
every server.

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `PAUSE_CHECK_INTERVAL_SECONDS` | int | `120` | `.env` only | Seconds between two looks for idle instances to pause. |
| `INTEGRITY_CHECK_INTERVAL_SECONDS` | int | `20` | `.env` only | Shortest time, in seconds, between two checks for changes made outside the panel. |
| `EXPIRY_CHECK_INTERVAL_SECONDS` | int | `600` | `.env` only | Seconds between two looks for instances at the end of their lifetime. |
| `HISTORY_SAMPLES` | int | `120` | `.env` only | Measurements kept for the short history of the server and of each instance. |

### Stages

What the stage of an instance changes (production, staging, development; see
[Stages](USER_MANUAL.md#stages-production-staging-and-development)). A development instance follows the settings
above exactly. A production instance is never paused or deleted automatically, is backed up every day whatever
`DAILY_BACKUPS` says (even when nobody used it), and is always updated with `SAFE_UPDATES` behaviour.

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `MAX_PRODUCTION_INSTANCES` | int | `1` | **live** | Instances that may be in production at the same time, those being created as production included. Creating one more, or moving one more to production, is refused with 409. 0: no limit. |
| `PRODUCTION_AUTO_UPDATE` | bool | `false` | **live** | New production instances get new code from their branch automatically. Off: a production instance gets new code only when someone asks (**Get latest code**), or once **Get new code automatically** is switched on for it. |
| `STAGING_DELETE_AFTER_DAYS` | int | `90` | **live** | Default lifetime of a new staging instance, in days; 0: keep. |
| `STAGING_MASK_PERSONAL_DATA` | bool | `false` | **live** | When production's data is copied into a staging or development instance (a new staging instance, a rebuild from production, a restore of another instance's backup, an import, an upgrade test or rehearsal), mask personal data in the copy before Odoo starts: names, e-mails, phones, addresses, bank accounts, VAT numbers and notes, with the same fake value for the same person in every table. Each project can change it and add rules. See [Personal data in copies](ADMIN_GUIDE.md#personal-data-in-copies). |
| `STAGING_MASK_RULES_MAX` | int | `100` | **live** | The most masking rules (model, field, kind) a project may add to the standard ones; 0: none. |
| `EXPIRY_EXTEND_MAX_DAYS` | int | `30` | **live** | The most days someone without `instances.extend_unlimited` may add to an instance's lifetime in one extension; 0: no limit. |
| `EXPIRY_EXTEND_MAX_COUNT` | int | `1` | **live** | How many times someone without `instances.extend_unlimited` may extend an instance's lifetime; 0: no limit. |
| `DELETED_HISTORY_DAYS` | int | `90` | **live** | How many days the Deleted tab of the instance list remembers a deleted instance (who deleted it or that its lifetime ended, and when); 0: not kept. |
| `EXPIRY_CARD_DAYS` | int | `7` | **live** | The expiring-soon card on the home page lists instances that expire within this many days. |
| `EXPIRY_CARD_ROWS` | int | `5` | **live** | The most instances the expiring-soon card on the home page lists. |
| `EXPIRY_EXTEND_PRESETS` | str | `1,7,30` | **live** | The extensions the Extend menu offers, in days, comma-separated (a custom number too). |
| `EXPIRY_WARNING_DAYS` | int | `3` | **live** | E-mail the people who look after an instance this many days before it expires; 0: no e-mail. |
| `EXPIRY_GRACE_DAYS` | int | `7` | **live** | An expired instance is stopped, then deleted this many days later (0: at once). While stopped, only `instances.extend_unlimited` can extend it, which starts it again. |
| `STAGING_DAILY_BACKUPS` | bool | `true` | **live** | Staging instances get the daily backup too (while `DAILY_BACKUPS` is on). `false`: only their manual and safety backups. |

### Projects

A project is one GitHub repository; each of its branches can run as an instance, in the branch's stage (see
[Projects and branches](ADMIN_GUIDE.md#24-projects-and-branches)). The settings
below apply to every project; all but `PROJECT_PRODUCTION_BRANCHES`, `PROJECT_BUILDS_KEPT` and
`PROJECT_TEST_TIMEOUT_MINUTES` are defaults that a project can change on its **Settings** tab (a project's own value
wins; reset it to follow the panel again; the build options can also be changed per branch). The lifetimes of new
development and staging instances of a project follow `DELETE_AFTER_DAYS` and `STAGING_DELETE_AFTER_DAYS` unless the
project sets its own.

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `PROJECT_PRODUCTION_BRANCHES` | int | `1` | **live** | Production branches one project may have. Making one more branch production (or creating one more production instance of the project) is refused with 409. 0: no limit; `MAX_PRODUCTION_INSTANCES` still limits the whole server. |
| `PROJECT_DELETE_WITH_INSTANCES` | bool | `false` | **live** | A project that still has instances can be deleted together with all of them ([Deleting a project with its instances](ADMIN_GUIDE.md#deleting-a-project-with-its-instances)). One job deletes the instances one by one, each with its usual deletion backup, then the project; it stops at the first instance that cannot be deleted and keeps the project. The person types the project's name, confirms production instances as an instance deletion asks for it, and confirms it's them (an account without a second factor also types a code sent by e-mail). Off: a project must have no instances left before it can be deleted. Changing it needs a super admin with a second factor and **Confirm it's you**. |
| `PROJECT_DELETE_WITH_INSTANCES_ROLE` | text | `admins` | **live** | Who may delete a project with its instances while `PROJECT_DELETE_WITH_INSTANCES` is on: `admins` (administrators and super admins) or `super_admins` (super admins only). Maintainers never may. Changing it needs a super admin with a second factor and **Confirm it's you**. |
| `PROJECT_AUTO_DEVELOPMENT` | bool | `true` | **live** | A new branch pushed to a project's repository gets a development instance by itself (through the GitHub App's webhook, the `github-webhook` trigger, or the branch check every `POLL_MINUTES`). |
| `PROJECT_NEW_BRANCH_VERSION` | text | `modules` | **live** | The Odoo version of the instance a new branch gets by itself. `modules`: the version all the branch's modules are written for, read from their `__manifest__.py` (`20.0.1.0.0` is Odoo 20.0), when the panel offers it; when the modules name different versions, none, or one the panel does not offer, the project's version, and the creation says why. The branch then keeps that version for its next instances. `project`: always the project's version. A branch given its own version by a person keeps it. |
| `PROJECT_VERSION_FROM_BRANCH_NAME` | bool | `true` | **live** | When the modules do not settle the Odoo version of a new branch's instance (none name one, they name different ones, or the branch's commit is not known yet because GitHub reported the branch before it could be read), a version in the branch's name is used when the panel offers it: `v20`, `v20.0` or `20.0` at the start of the name or after `-`, `_`, `/` or `.` (`v20_car_rent` and `20.0-fix` are Odoo 20.0; `release-2024` names none). Otherwise the project's version. The creation's note in the build says which version was used and why. No effect when `PROJECT_NEW_BRANCH_VERSION` is `project`. This one applies to every project; projects cannot change it. |
| `PROJECT_NEW_BRANCH_COMMIT_TRIES` | int | `3` | **live** | An instance created by itself for a new branch may start before GitHub shows the branch (or its first commit). While git says the branch is not there yet, the download waits and tries again, this many times at most, then the creation fails and says the branch was not available yet. 1 to 10; 1: no second try. Instances people create are never tried again. Applies to every project. |
| `PROJECT_NEW_BRANCH_COMMIT_WAIT_SECONDS` | int | `20` | **live** | Seconds before the second try of `PROJECT_NEW_BRANCH_COMMIT_TRIES`; each later wait is twice the one before (with 3 tries: 20 s, then 40 s, about a minute in all). 1 to 600. Applies to every project. |
| `PROJECT_MAX_AUTO_DEVELOPMENT` | int | `3` | **live** | Development instances a project creates by itself for new branches, at most at the same time; one more new branch then waits until one of them is deleted (the project page offers **Create instance**). 0: no limit. Instances created by people do not count. |
| `PROJECT_DEVELOPMENT_DEMO_DATA` | bool | `true` | **live** | Development instances of projects start with Odoo's demo data. Staging and production never get demo data. |
| `PROJECT_STAGING_ON_PUSH` | text | `rebuild` | **live** | A push to a staging branch: `rebuild` replaces the staging instance's data with a new neutralised copy of production, then takes the new code; `keep_data` only takes the new code (like a development instance). |
| `PROJECT_ODOO_AUTO_UPDATE` | text | `server` | **live** | What new projects choose for automatic Odoo updates when `ODOO_AUTO_UPDATE` is `per_project`: `server` (follow the server: development and staging yes, production as `ODOO_AUTO_UPDATE_PRODUCTION` says), `on`, or `off`. Each project can change it. |
| `PROJECT_BRANCH_DELETED` | text | `archive` | **live** | A branch deleted on GitHub: its development instance is kept (`keep`), backed up and switched off (`archive`), or deleted after a backup (`delete`). A staging instance is archived at most, a production instance only shows that its branch is gone. |
| `PROJECT_BUILDS_KEPT` | int | `200` | **live** | Builds kept in the history of each branch of a project; the oldest are removed first, with the stage changes and restores older than the oldest build kept. 1 to 10000. See [Build history](ADMIN_GUIDE.md#build-history). |
| `PROJECT_UPGRADE_TEST_ON_PUSH` | bool | `true` | **live** | A push to a project's upgrade branch (named after the next Odoo version, such as `19.0`) runs its database upgrade test again on the test instance: a fresh backup of the instance being upgraded, OpenUpgrade, neutralised. With Odoo's upgrade service (Enterprise) the push only gives the test instance the new code, because the subscription code is never kept. See [Database upgrades](ADMIN_GUIDE.md#25-database-upgrades). |
| `PROJECT_DEVELOPMENT_ON_NEW_COMMIT` | text | `update` | **live** | A new commit on a development branch: `update` takes the new code into the same database and upgrades what changed; `new_build` builds a new database from scratch (the old one is replaced); `nothing` only records the commit in the branch's history. A staging branch follows `PROJECT_STAGING_ON_PUSH` (`rebuild` is `new_build`, `keep_data` is `update`) unless the branch sets its own. See [Build options and tests](ADMIN_GUIDE.md#build-options-and-tests). |
| `PROJECT_MODULE_INSTALL` | text | `repository` | **live** | Modules a new development database gets: `repository` (every module of the repository), `all` (every module Odoo has, with the repository's; localisations, test and hardware modules are left out, and tests are off) `list` (only `PROJECT_MODULES`), or `none` (no additional modules installed automatically). |
| `PROJECT_MODULES` | text | *(empty)* | **live** | The modules installed when `PROJECT_MODULE_INSTALL` is `list`, comma-separated module names (at most 200). |
| `PROJECT_SUBMODULE_MODULES` | text | `off` | **live** | The modules of the repository's submodules in a new database: `off` (not installed, only the repository's own modules, as before), `all` (the modules of every submodule too) or `chosen` (those of the submodules `PROJECT_SUBMODULE_PATHS` names). It adds to `PROJECT_MODULE_INSTALL` `repository` and `all`, and to the new database of a staging or production branch made without a copy; `list` and `none` install only what they say. Each project and branch can change it; see [Modules of submodules](ADMIN_GUIDE.md#modules-of-submodules). |
| `PROJECT_SUBMODULE_PATHS` | text | *(empty)* | **live** | The submodules whose modules are installed when `PROJECT_SUBMODULE_MODULES` is `chosen`: their paths in the repository (as `.gitmodules` names them, such as `car_rent` or `vendor/oca-web`), comma-separated, at most 50. A path inside a submodule (a nested submodule) works too. Empty with `chosen`: none are installed. |
| `PROJECT_TEST_SUITE` | text | `off` | **live** | Tests of a build, run before the instance is served: `off`, `selection` (the tests of the repository's installed modules) or `custom` (`PROJECT_TEST_TAGS`). A failed test marks the build failed; the instance still starts. |
| `PROJECT_TEST_TAGS` | text | *(empty)* | **live** | The `--test-tags` of a `custom` test suite, in Odoo's syntax: comma-separated `[-][tag][/module][:class][.method]`, such as `/sale_custom,-slow`. Odoo 15 and earlier run the tests of the upgraded modules instead. |
| `PROJECT_STAGING_TESTS` | bool | `false` | **live** | Staging builds run the project's tests too, on a throw-away copy of the staging database (removed afterwards). |
| `PROJECT_TEST_TIMEOUT_MINUTES` | int | `30` | **live** | Tests of one build that take longer are stopped, and the build fails. 1 to 1440. |
| `PROJECT_COMMIT_STATUSES` | bool | `true` | **live** | Builds report their result on GitHub as commit statuses (`sudoo/development`, `sudoo/staging`, `sudoo/production`), linked to the branch's history in the panel. Needs the GitHub App with **Commit statuses: Read and write**; see [Commit statuses](ADMIN_GUIDE.md#commit-statuses). |
| `BUILD_FIX_SUGGESTIONS` | bool | `true` | **live** | A failed build whose cause has one certain repair offers it as a ready change, with its diff and a patch to copy: a module missing from a manifest's `depends`, a manifest version of another Odoo series, a data file the manifest lists that does not exist, a bare `&` in an XML file, a Python library missing from `requirements.txt`. See [Fixes for failed builds](ADMIN_GUIDE.md#fixes-for-failed-builds). |
| `BUILD_FIX_PULL_REQUESTS` | bool | `false` | **live** | The fix of a failed build can be opened as a pull request (**Open a pull request with this fix**) from a branch of the panel's own, `sudoo/fix-<build>`, made from the branch's newest commit; the panel never pushes to the branch itself. Needs the GitHub App's **Contents: Read and write** and **Pull requests: Read and write**; without them, or with this off, the patch is shown to copy. |
| `PROJECT_EMAIL_PUSHER` | bool | `true` | **live** | When a deployment triggered by a push fails (an automatic update, a rebuild on push), e-mail the person who pushed: what failed, the error details and what to do; at most once per branch and commit, never to a GitHub noreply address. Each project can change it; see [E-mail to the person who pushed](ADMIN_GUIDE.md#e-mail-to-the-person-who-pushed). |
| `DEPLOY_WINDOWS_ENABLED` | bool | `true` | **live** | Deploy windows: a project, one of its stages or a branch can say when pushes are applied to its instances (windows such as every day 22:00-23:59, freezes between two dates with a reason). A push outside a window is received, its commits listed, and applied when the next window opens (only the newest code, backup first, put back on failure). On: nothing waits until a project sets a window. Off: every push is applied at once, as before, and what waited is applied at the next check. See [Deploy windows](ADMIN_GUIDE.md#deploy-windows). |
| `DEPLOY_WINDOW_TIMEZONE` | text | *(empty)* | **live** | The time zone of deploy windows that do not name their own (an IANA name such as `Africa/Cairo`). Empty: `TIMEZONE`. |
| `DEPLOY_FORCE_REQUIRES_REASON` | bool | `true` | **live** | **Apply now** while a deploy window is closed (and **Apply at** a time outside the windows) asks for a reason, kept in the activity log and sent to the project's admins. |
| `DEPLOY_FORCE_ROLES` | text | `admins` | **live** | Who has the right `deploys.force` (apply an update while its deploy window is closed): `admins` (super admins, administrators and each project's Admins) or `maintainers` (maintainers too). A project can also give it to other levels in its roles. |
| `DEPLOY_WINDOW_CHECK_SECONDS` | int | `60` | **live** | How often the panel looks for waiting updates whose deploy window opened or whose scheduled time came, in seconds. 15 to 600. |
| `DEPLOY_WINDOWS_APPLY_TO` | `all` or `production` | `all` | **live** | Which deploys that waited in the deploy queue (for room on the server, or for their busy instance) wait for their branch's deploy window again before they start. `all`: every stage; `production`: production only, the others start as soon as there is room. **Apply now**, a forced and a scheduled update, and **Update now with a restart** do not wait again. |
| `PUSH_SETTLE_SECONDS` | int | `20` | **live** | How long a push waits for more pushes before its update starts, in seconds (0 to 3600). Each push that arrives meanwhile restarts the wait, and they become one update of the newest code. The wait is stored, so a restart of the panel does not lose it. `0`: an update starts at once. An update a person asks for (**Get latest code**) never waits, and takes the waiting pushes with it. |
| `PUSH_SETTLE_MAX_SECONDS` | int | `120` | **live** | The longest a push waits for more pushes in total, in seconds (0 to 86400; `0`: no wait), so a constant stream of pushes is still built. An update whose first push is older than this is not replaced by a newer push either. |
| `PUSH_SETTLE_STAGES` | list of stages | `development,staging,production` | **live** | The stages whose pushes wait `PUSH_SETTLE_SECONDS`; pushes on the others start at once. |
| `PUSH_SUPERSEDE_RUNNING` | list of stages | `development` | **live** | The stages where a newer push replaces an update that already runs, while that update has changed nothing yet (it checks the repository and looks up the new code). Once its backup, its code, its Python requirements, its database or a second copy of Odoo is being worked on, it always finishes and exactly one update follows. Empty: never. |
| `PUSH_COMMITS_SHOWN` | int | `50` | **live** | The most commits a build lists when it covers several pushes (1 to 500). |
| `PROJECT_PROMOTION_BACKUP_HOURS` | int | `24` | **live** | Before a branch goes into production, production's newest backup should be younger than this many hours; an older one (or none) shows amber in the pre-promotion checklist, with **Back up now**. 0 to 720; 0: not checked. See [Promoting to production](ADMIN_GUIDE.md#promoting-to-production). |
| `PROJECT_PROMOTION_BLOCKS` | bool | `true` | **live** | Red items of the pre-promotion checklist (a failed build or failed tests, another Odoo version, a lock that does not let the person through, a production limit) stop the move into production, unless someone with `projects.manage` chooses **Promote anyway** (audit-logged). Off: red items are shown but never stop the move. |
| `PROJECT_MOVE` | bool | `false` | **live** | Moving a whole project to another server is allowed (needs the servers package and `instances.move`). Off by default: no move can be planned and a planned one does not start. A move that already runs finishes or rolls back. See [Moving a project to another server](ADMIN_GUIDE.md#moving-a-project-to-another-server). |
| `PROJECT_MOVE_POLL_SECONDS` | int | `30` | **live** | How often the panel looks for planned project moves whose time has come, and for interrupted ones. 10 to 3600. |
| `PROJECT_MOVE_MAX_INSTANCES` | int | `20` | **live** | Most instances a project may have to be moved in one request (409 beyond it). 0 to 500; 0: no limit. |
| `PROJECT_MOVE_MAX_ACTIVE` | int | `1` | **live** | Most project moves planned or running at the same time on this panel. 1 to 10. |
| `PROJECT_PR_PREVIEWS` | bool | `false` | **live** | Pull requests get a development instance of their branch (a preview), linked from a comment on the pull request and deleted, without a backup, when it is closed or merged. Each project can change it. See [Pull-request previews](ADMIN_GUIDE.md#pull-request-previews). |
| `PROJECT_PR_PREVIEW_LIMIT` | int | `3` | **live** | Previews one project may have at the same time; one more pull request then gets no preview (listed with the reason) until one is closed. 0 to 50; 0: no limit (`MAX_INSTANCES`, the running limit and the plan still apply). Each project can change it. |
| `PROJECT_PR_PREVIEWS_FORKS` | bool | `false` | **live** | Pull requests from forks get previews too. Off by default: a fork's code is written by people outside your repository and runs on your server. Each project can change it. |
| `PROJECT_PR_PREVIEWS_FORKS_ACCESS` | bool | `false` | **live** | Previews of forks read their code and submodules with the panel's own access to GitHub (the GitHub App and deploy keys). Off by default: they read what is public only, so a preview of a private fork is not created. The project of the fork (its module lists, branch lists, comparisons and the check before a creation) is read the same way. |
| `PROJECT_FORK_REPOSITORIES` | text | *(empty)* | **live** | More repositories (`Owner/Repo`, comma-separated) whose projects are read as the project of a fork's preview is: what is public only, while `PROJECT_PR_PREVIEWS_FORKS_ACCESS` is off. It counts before the project is made too, and for the app of an ERPNext instance. For projects of forks that the panel could not recognise by itself ([Pull-request previews](ADMIN_GUIDE.md#pull-request-previews)). |
| `PROJECT_GUARD_CHECKS` | bool | `false` | **live** | The repository guard's CI checks start turned on in a project that has not chosen yet; nothing reaches GitHub until a project Admin saves them. Each project can change it. See [Repository guard](ADMIN_GUIDE.md#repository-guard). |
| `PROJECT_GUARD_STRICTNESS` | text | `standard` | **live** | How strict the repository guard's checks are by default: `relaxed` (errors that break things), `standard` (and the usual Odoo conventions) or `strict` (every rule). Each project can change it. See [Repository guard](ADMIN_GUIDE.md#repository-guard). |
| `PROJECT_GUARD_PRODUCTION_APPROVALS` | int | `1` | **live** | Approvals a pull request into a production branch needs, in the branch rules the repository guard sets on GitHub. 0 to 10. Each project can change it. See [Repository guard](ADMIN_GUIDE.md#repository-guard). |
| `PROJECT_GUARD_STAGING_APPROVALS` | int | `0` | **live** | Approvals a pull request into a staging branch needs, in the repository guard's branch rules. 0 to 10. Each project can change it. See [Repository guard](ADMIN_GUIDE.md#repository-guard). |
| `PROJECT_GUARD_LINEAR_HISTORY` | bool | `false` | **live** | The repository guard's production branch rules require a linear history (no merge commits). Each project can change it. See [Repository guard](ADMIN_GUIDE.md#repository-guard). |
| `PROJECT_GUARD_SIGNED_COMMITS` | bool | `false` | **live** | The repository guard's production branch rules require signed commits. Each project can change it. See [Repository guard](ADMIN_GUIDE.md#repository-guard). |
| `PROJECT_GUARD_PROTECT_GITHUB_DIR` | bool | `true` | **live** | The repository guard's production rules ask for a review by the code owners of `.github/` (a CODEOWNERS entry for the project's GitHub team, people or personal account), so the workflow that makes the required check cannot be changed without review. Turn it off for a team of one. Each project can change it. See [Repository guard](ADMIN_GUIDE.md#repository-guard). |
| `PROJECT_GUARD_PUSHERS` | text | `roles` | **live** | Who may push or merge to production in the repository guard's branch rules: `roles` (GitHub's Admin and Maintain roles, the counterparts of the project's Admin and Maintainer levels) or `anyone` with write access. Each project can change it, and name teams or people instead. See [Repository guard](ADMIN_GUIDE.md#repository-guard). |
| `PROJECT_GUARD_BLOCKS_PROMOTION` | bool | `false` | **live** | Failing CI checks of the repository guard stop a promotion to production (a red item of the pre-promotion checklist); off: they are shown in amber. Each project can change it. See [Repository guard](ADMIN_GUIDE.md#repository-guard). |

## Products and starter data

Products are sets of Odoo modules from the company's own repositories, defined by hand on the **Products** page and
added to the branches of projects ([Admin Guide](ADMIN_GUIDE.md#35-products)). Starter data templates are what the
database of a new instance starts with, made on the **Starter data** page; each project's leads set per stage and per
branch whether people pick one, must pick one, or always get one ([Admin Guide](ADMIN_GUIDE.md#36-starter-data)).
Defining products needs `products.manage`, templates `starter_data.manage` (administrators); adding products to a
branch and setting a project's starter data rules need `projects.manage` in that project.

| Setting | Type | Default | Applies | What it does |
| :--- | :--- | :--- | :--- | :--- |
| `PRODUCTS_ENABLED` | bool | `true` | **live** | Products: sets of Odoo modules from the company's repositories, defined by hand and added to projects' branches (the Products page). Off: the page and adding products to branches are hidden; products already on branches stay. |
| `PRODUCTS_MODULE_WAY` | text | `linked` | **live** | How a new product's modules reach instances: `linked` (the panel downloads the product's branch next to the instance's code and adds it to Odoo's addons path) or `submodule` (the panel adds it to the project's repository as a git submodule under `products/<id>`, committed and pushed; the repository then needs write access). |
| `PRODUCTS_MODULE_WAY_LOCKED` | bool | `false` | **live** | Every product uses `PRODUCTS_MODULE_WAY`: the way cannot be chosen per product. |
| `PRODUCTS_BRANCH_PATTERN` | text | `{version}` | **live** | The name of a product repository's branch for an Odoo version, used when a product does not name its own: `{version}` (19.0) and `{major}` (19) are replaced. The recommended naming is one branch per version named after it (19.0, 20.0). |
| `PRODUCTS_MAX` | number | `200` | **live** | Products this panel may have; 0: no limit. |
| `PRODUCTS_ARCHIVE_NEEDS_NO_SUBSCRIPTIONS` | bool | `true` | **live** | A product whose sales are paused is archived, moved back to draft or taken off the store only once no customer subscription of it is still running (the store is asked). |
| `PRODUCTS_CHECKS_BLOCK_PRODUCTION` | bool | `true` | **live** | A product version whose checks failed, or that was never checked, cannot be added to a production branch; on other branches the panel adds it and warns. The checks: [Product manifest](PRODUCT_MANIFEST.md#the-checks). |
| `STARTER_DATA_ENABLED` | bool | `true` | **live** | Starter data: templates of the data a new instance's database starts with, and each project's rules for them per stage and branch. Off: new instances start as before (the build options' demo data). |
| `STARTER_DATA_POLICY` | text | `ask` | **live** | What happens in a stage whose project sets no rule: `ask` (whoever creates an instance may pick a template, or none) or `always` (they must pick one). Projects can lock a stage or a branch to one template. |
| `STARTER_DATA_MAX_RECORDS` | number | `500` | **live** | Records one starter data template may create (1 to 5000). |
| `STARTER_DATA_MAX_TEMPLATES` | number | `100` | **live** | Starter data templates this panel keeps (1 to 1000). |

## Database upgrades

How databases move to a newer Odoo version ([User Manual](USER_MANUAL.md#upgrading-to-a-newer-odoo-version),
[Admin Guide](ADMIN_GUIDE.md#25-database-upgrades)). Only administrators and super admins upgrade (permission
`instances.upgrade`).

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `UPGRADE_METHODS` | text | `enterprise,openupgrade` | **live** | The methods allowed, comma-separated: `enterprise` (Enterprise databases: Odoo S.A.'s upgrade service, with the customer's own Enterprise subscription code, under Odoo's terms) and `openupgrade` (Community databases: OCA OpenUpgrade). Empty: no upgrades. |
| `UPGRADE_SERVICE_URL` | text | `https://upgrade.odoo.com` | `.env` only | Odoo's upgrade service. Its upgrade script is downloaded from `<address>/upgrade` each time an upgrade runs. Only in `.env`, because the subscription code is sent there. |
| `OPENUPGRADE_REPOSITORY` | text | `https://github.com/OCA/OpenUpgrade` | **live** | The GitHub repository of OpenUpgrade. The temporary container that runs an upgrade downloads its sources from here, at the pinned commit. |
| `OPENUPGRADE_REFS` | text | the 16.0 to 20.0 branches, pinned | **live** | The OpenUpgrade commit used to reach each version: `version=commit` pairs (full 40-character commits), comma-separated, for example `19.0=bdae60ef5cece7c0a5e02ef87bc5834ddb310d35`. A version without one cannot be reached with OpenUpgrade. Move a pin forward after checking OpenUpgrade's changes. |
| `OPENUPGRADE_LIB` | text | `openupgradelib==3.13.7` | **live** | The openupgradelib package installed in the temporary container (a pip requirement). |
| `UPGRADE_ROLLBACK_MINUTES` | int | `60` | **live** | After production was upgraded: how long **Cancel the upgrade** is offered (back to the backup taken just before it), and how long the panel watches Odoo, putting the instance back by itself when Odoo stops answering for two minutes. 0 to 10080; 0: neither. |
| `UPGRADE_MAX_HOURS` | float | `8` | **live** | Longest time one upgrade (Odoo's service, or OpenUpgrade) may take before it is stopped (up to 72). |
| `UPGRADE_REHEARSAL_KEEP_DAYS` | int | `3` | **live** | An upgrade rehearsal's temporary instance (a copy of production upgraded to the next Odoo version, [Upgrade rehearsals](ADMIN_GUIDE.md#upgrade-rehearsals)) is deleted after this many days, like any instance whose lifetime ends; its report is kept. 1 to 60. |
| `UPGRADE_REHEARSAL_RUN_TESTS` | bool | `true` | **live** | An upgrade rehearsal runs the tests of the repository's installed modules on the upgraded copy (stopped after `PROJECT_TEST_TIMEOUT_MINUTES`); their result is in the report. |
| `UPGRADE_REHEARSALS_KEPT` | int | `10` | **live** | Upgrade rehearsals (and their reports) kept per instance; the oldest are forgotten first. |

---

## Off-site copies

Backups copied off this server, to S3-compatible storage, an SFTP server, a WebDAV folder or Google Drive
(`OFFSITE_PROVIDER`), each with a manifest of SHA-256 checksums signed with the panel's Ed25519 key, and checked
before they are used. How it works, what to set up and the trust model:
[Admin guide, Off-site copies](ADMIN_GUIDE.md#20-off-site-copies) and [Security](SECURITY.md#14-off-site-copies). All
of them are on the Settings page, **Backups** tab (with **Test connection** and the signing key); changing them needs
the permission `offsite.configure` (super admins).

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `OFFSITE_BACKUPS` | bool | `false` | **live** | Copy backups off-site. The first time it is switched on, the panel makes its signing key. |
| `OFFSITE_ENDPOINT` | text | empty | **live** | Address of the storage's S3 API, for example `https://<account-id>.r2.cloudflarestorage.com`, `https://s3.eu-central-1.amazonaws.com`, `https://s3.us-west-004.backblazeb2.com`. `https://` only (`http://` only for `localhost`); no path. |
| `OFFSITE_REGION` | text | `auto` | **live** | Region of the bucket: `auto` for Cloudflare R2, the bucket's region otherwise (`eu-central-1`, `us-west-004`, `us-east-1` for MinIO). |
| `OFFSITE_BUCKET` | text | empty | **live** | The bucket. Create it first, private, ideally with object versioning or a lock (see the admin guide). |
| `OFFSITE_PREFIX` | text | `sudoo` | **live** | Folder inside the bucket for this panel's copies; several panels can share a bucket with different folders. |
| `OFFSITE_ADDRESSING` | text | `path` | **live** | `path` (`endpoint/bucket/file`, works with R2, B2, MinIO and S3) or `virtual` (`bucket.endpoint/file`). |
| `OFFSITE_ACCESS_KEY_ID` | text | empty | **live** | Access key ID of a key that may read, write, list and delete in the bucket (that bucket only). |
| `OFFSITE_SECRET_ACCESS_KEY` | text | empty | **live** | Its secret. Secret: write-only on the Settings page, stored encrypted with the vault key. |
| `OFFSITE_PROVIDER` | text | `s3` | **live** | Where new copies go: `s3` (S3-compatible storage, the settings above), `sftp` (an SFTP server), `webdav` (a WebDAV folder) or `gdrive` (a Google Drive folder). Change it at any time: copies made before stay in the storage they were copied to and stay listed, labelled with it. Each storage keeps its own settings, so switching back needs no typing again. A panel upgraded from an earlier version keeps `s3` and its `OFFSITE_*` settings work as before. |
| `OFFSITE_SFTP_HOST` | text | empty | **live** | SFTP: the server's host name or IP address. |
| `OFFSITE_SFTP_PORT` | int | `22` | **live** | SFTP: the server's SSH port (1 to 65535). |
| `OFFSITE_SFTP_USER` | text | empty | **live** | SFTP: the user name. |
| `OFFSITE_SFTP_PASSWORD` | text | empty | **live** | SFTP: the password; leave it empty when a private key is used. Secret: write-only, stored encrypted. |
| `OFFSITE_SFTP_PRIVATE_KEY` | text | empty | **live** | SFTP: a private key without a passphrase (OpenSSH or PEM format), used instead of the password when set. A key pasted on one line gets its line breaks back. Secret: write-only, stored encrypted; written to a private temporary file only while a transfer runs. |
| `OFFSITE_SFTP_HOST_KEY` | text | empty | **live** | SFTP: the server's public host key, as `ssh-keyscan -t ed25519 <host>` prints it (`ssh-ed25519 AAAA...`; a whole `ssh-keyscan` line is accepted). Required: the connection is refused when the server shows another key. |
| `OFFSITE_SFTP_PATH` | text | `sudoo-backups` | **live** | SFTP: the folder copies go to, relative to the user's home folder or absolute; made when missing. |
| `OFFSITE_WEBDAV_URL` | text | empty | **live** | WebDAV: the address of the folder copies go to, for example `https://cloud.example.com/remote.php/dav/files/backup/sudoo` (Nextcloud). `https://` only (`http://` only for `localhost`). |
| `OFFSITE_WEBDAV_USER` | text | empty | **live** | WebDAV: the user name. |
| `OFFSITE_WEBDAV_PASSWORD` | text | empty | **live** | WebDAV: the password, or an app password where the server offers one. Secret: write-only, stored encrypted. |
| `OFFSITE_GDRIVE_FOLDER_ID` | text | empty | **live** | Google Drive: the ID of the folder copies go to (the last part of its address; the whole address is accepted). A service account has no storage of its own: give it a folder in a shared drive it is a member of. |
| `OFFSITE_GDRIVE_SERVICE_ACCOUNT` | text | empty | **live** | Google Drive: the JSON key of a service account (as Google Cloud downloads it). Leave it empty to use an OAuth refresh token instead. Secret: write-only, stored encrypted. |
| `OFFSITE_GDRIVE_CLIENT_ID` | text | empty | **live** | Google Drive, OAuth: the client ID of your OAuth client (used when no service account key is set). |
| `OFFSITE_GDRIVE_CLIENT_SECRET` | text | empty | **live** | Google Drive, OAuth: that client's secret. Secret: write-only, stored encrypted. |
| `OFFSITE_GDRIVE_REFRESH_TOKEN` | text | empty | **live** | Google Drive, OAuth: a refresh token with the `https://www.googleapis.com/auth/drive` scope. Secret: write-only, stored encrypted. |
| `OFFSITE_OTHER_STAGES` | bool | `false` | **live** | Copy the backups of staging and development instances too. Production instances' backups are always copied while `OFFSITE_BACKUPS` is on. |
| `OFFSITE_KINDS` | text | `manual,daily,deletion` | **live** | Which backups are copied, comma-separated: `manual`, `daily`, `deletion`, `before-update`, `before-restore`, `before-rollback`, `before-repair`, `staging-copy`, `before-upgrade`. |
| `OFFSITE_KEEP_DAILY_PRODUCTION` | int | `30` | **live** | Production: keep the newest copy of each of this many most recent days that have a copy (1 to 3650). |
| `OFFSITE_KEEP_MONTHLY_PRODUCTION` | int | `12` | **live** | Production: also keep the newest copy of each of this many most recent months (0 to 600). |
| `OFFSITE_KEEP_DAILY_OTHER` | int | `7` | **live** | Staging and development: days kept, as above. |
| `OFFSITE_KEEP_MONTHLY_OTHER` | int | `0` | **live** | Staging and development: months kept, as above. |
| `OFFSITE_VERIFY_DAYS` | float | `7` | **live** | When an instance's newest verified copy is older than this, download its newest copy and check it (signature and every checksum). `0`: only when someone chooses **Verify now**. |
| `OFFSITE_TIMEOUT_SECONDS` | float | `60` | **live** | Seconds one request to the storage may wait for an answer (5 to 600). |

The newest verified copy of an instance (before any check: its newest stored copy) is never removed by the retention
rules, whatever they say.

### Backup storage

Copies of backups on other storage through destination plugins (the admin guide, "Backup storage"). They need the
plan's off-site backups, and changing them needs the permission `offsite.configure`.

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `BACKUP_STORAGE` | text | empty | **live** | Where copies of backups are also kept, comma-separated destination names: `local` (a mounted folder) or a destination plugin installed from the marketplace (S3, SFTP, ...). Empty: nowhere. |
| `BACKUP_STORAGE_LOCAL_PATH` | text | empty | **live** | `local`: the folder copies go to, as the panel's container sees it (a NAS share or a second disk mounted into it). It must exist; a missing folder is reported as unreachable and never created. |
| `BACKUP_STORAGE_ENCRYPT` | bool | `true` | **live** | Encrypt every copy before it leaves the panel (AES-256-GCM, the key kept in the vault). A destination then only holds encrypted files. |
| `BACKUP_STORAGE_BANDWIDTH_KBPS` | int | `0` | **live** | Speed limit of each upload and download, in KB/s; `0`: no limit. |
| `BACKUP_STORAGE_KINDS` | text | `manual,daily,hourly,deletion` | **live** | Which backups are copied, comma-separated: `manual`, `daily`, `hourly`, `deletion`, `before-update`, `before-restore`, `before-rollback`, `before-repair`, `staging-copy`, `before-upgrade`. |
| `BACKUP_STORAGE_KEEP_DAYS` | int | `0` | **live** | Copies older than this many days are deleted from each destination after a new copy; the newest copy of each instance always stays. `0`: never (a destination's own lifecycle rules may still apply). |

---

## Alerts

Who is told when something needs attention, about what, and how often. How alerts work, their e-mails, webhooks
and the bell: [Admin guide, Alerts](ADMIN_GUIDE.md#16-alerts). All of them are on the Settings page, **Alerts** tab,
with **Send a test alert** for the e-mail and each webhook.

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `ALERTS` | bool | `true` | **live** | Send alerts at all. `false`: no alert is sent, listed in the bell or kept. |
| `ALERT_SUPER_ADMINS` | bool | `true` | **live** | E-mail alerts to every super admin who has an e-mail address. |
| `SUPER_ADMIN_MAIL_UPDATES` | bool | `true` | **live** | E-mail super admins when a newer version of the panel is available (once per version). The `SUPER_ADMIN_MAIL_*` settings are about super admins only and are separate from alerts: [Other e-mails to super admins](ADMIN_GUIDE.md#other-e-mails-to-super-admins). |
| `SUPER_ADMIN_MAIL_PLUGINS` | bool | `true` | **live** | E-mail super admins about plugins and premium features: a licence that ends, one switched off, back on or removed. **Includes a security warning** (a plugin's files were changed): when off, that is only in the audit log. |
| `SUPER_ADMIN_MAIL_ACCOUNT_REQUESTS` | bool | `true` | **live** | E-mail super admins when someone asks for an account. Administrators are still e-mailed. |
| `SUPER_ADMIN_MAIL_SUB_ADDRESSES` | bool | `true` | **live** | E-mail super admins when an account gets an address that shares its inbox with another one (`SUB_ADDRESS_POLICY=flag`). **A security notice**: when off, it is only in the audit log. |
| `SUPER_ADMIN_MAIL_ACCESS_RULES` | bool | `true` | **live** | E-mail super admins when someone changes who may reach an instance (its access rules). **A security notice**: when off, a super admin finds the change only in the audit log. The project's admins and clients are still e-mailed. |
| `SUPER_ADMIN_MAIL_MAINTENANCE` | bool | `true` | **live** | E-mail super admins about planned maintenance: planned, reminders, result. Administrators and clients are not affected. |
| `SUPER_ADMIN_MAIL_PROJECTS` | bool | `true` | **live** | E-mail super admins what a project's admins get: requests for temporary access, access reviews, forced and scheduled updates. When off, only the project's other admins are e-mailed; in a project without one, a request waits until someone opens the project. |
| `SUPER_ADMIN_MAIL_DEMO_REQUESTS` | bool | `true` | **live** | E-mail super admins when someone asks for a demo. Others who manage demos still are. |
| `ALERT_EMAILS` | text | empty | **live** | More addresses that receive alert e-mails, comma-separated (an on-call mailbox, say); at most 50. |
| `ALERT_JOB_FAILED` | bool | `true` | **live** | A job failed: its plain hint (the one the panel shows) and a link to its log. |
| `ALERT_UPDATE_FAILED` | bool | `true` | **live** | An update failed and the instance was put back (`SAFE_UPDATES`), or putting it back failed too. Such a job sends this alert instead of `ALERT_JOB_FAILED`. |
| `ALERT_BACKUP_FAILED` | bool | `true` | **live** | A backup job (manual or daily) failed. Sent instead of `ALERT_JOB_FAILED`. |
| `ALERT_INSTANCE_DOWN` | bool | `true` | **live** | An instance that should run (not paused, not switched off, no job on it) is stopped, or runs without Odoo answering, for `ALERT_INSTANCE_DOWN_MINUTES`. |
| `ALERT_INSTANCE_DOWN_MINUTES` | float | `5` | **live** | Minutes it must stay down before the alert (1 to 1440). |
| `ALERT_WAIT_FOR_MODULES` | bool | `true` | **live** | An instance is not down while Odoo in it installs or updates modules, which somebody started inside Odoo: it answers nobody then. `ALERT_INSTANCE_DOWN_MINUTES` counts from the last sign of that work in its log. Off: only whether Odoo answers counts. |
| `STALL_WATCH` | bool | `true` | **live** | Look at an instance that runs but does not answer: whether it works, for example on modules, or hangs, and why. |
| `STALL_MINUTES` | float | `3` | **live** | Minutes in which nothing moves in an instance that does not answer until it counts as stuck. |
| `STALL_CPU_PERCENT` | float | `5` | **live** | Percent of one processor core, on average, above which an instance that does not answer counts as working. |
| `STALL_LONG_MINUTES` | float | `30` | **live** | Minutes after which an instance that works, answers nobody and writes nothing new into its log is reported too. |
| `STALL_PAGE_SECONDS` | float | `20` | **live** | Seconds an instance must not answer, while it installs modules or hangs, until its visitors get a page that says so instead of waiting. 0: never. |
| `STALL_ASK_WHERE` | bool | `true` | **live** | Ask an application that hangs where in its code it stands. It writes the answer into its own log and goes on. |
| `STALL_END_PROGRAM_MINUTES` | float | `0` | **live** | Minutes an instance must be stuck until a program it started and waits for (such as one that prints a document) is ended by itself. An installation that needs it may end with it. 0: never, somebody decides on the instance's page. |
| `INSTALL_MODULES_MAX_MINUTES` | float | `60` | **live** | Minutes installing modules from an instance's page may take. After that it is stopped and the backup from before it put back. |
| `INSTALL_MODULES_QUIET_MINUTES` | float | `0` | **live** | Minutes an installation from an instance's page may write nothing new until it is stopped by itself and the backup from before it put back. 0: never, somebody decides on the instance's page. |
| `ALERT_DISK` | bool | `true` | **live** | The disk holding `ODOO_ROOT` has less than `ALERT_DISK_FREE_PERCENT` free. |
| `ALERT_DISK_FREE_PERCENT` | float | `10` | **live** | Free disk, in %, below which the alert is sent (1 to 90). |
| `ALERT_STORAGE` | bool | `true` | **live** | An instance's database and files reach `STORAGE_WARNING_PERCENT` of its storage quota, and again when they are over it (every day for production). |
| `ALERT_MEMORY` | bool | `true` | **live** | Server memory stays at or above `CAPACITY_WARNING_PERCENT` for `ALERT_MEMORY_MINUTES`. |
| `ALERT_MEMORY_MINUTES` | float | `10` | **live** | Minutes memory must stay high before the alert (1 to 1440). |
| `ALERT_DRIFT` | bool | `true` | **live** | An instance's containers or files were changed outside the panel (`DRIFT_ACTION`). |
| `ALERT_OFFSITE_FAILED` | bool | `true` | **live** | A backup could not be copied off-site, or an off-site copy failed its check (e-mail "Off-site copy failed"); a notice follows when copies of that instance work again. |
| `ALERT_OFFSITE_MISSING` | bool | `true` | **live** | A production instance has had no successful off-site copy for `ALERT_OFFSITE_MISSING_HOURS` while off-site copies are on (e-mail "No recent off-site copy"). |
| `ALERT_OFFSITE_MISSING_HOURS` | float | `26` | **live** | Hours without a successful off-site copy of a production instance before the alert (1 to 720). |
| `ALERT_PUBLIC_LINK` | bool | `true` | **live** | The panel, or an instance that is online, has had no public link for `ALERT_PUBLIC_LINK_MINUTES` (its connector stopped, say). |
| `ALERT_PUBLIC_LINK_MINUTES` | float | `10` | **live** | Minutes without a public link before the alert (1 to 1440). |
| `ALERT_CERTIFICATE` | bool | `true` | **live** | A custom domain's certificate could not be issued or renewed, or expires within `ALERT_CERTIFICATE_DAYS` and was not renewed yet (e-mails "Certificate not issued" and "Certificate expires soon"). |
| `ALERT_CERTIFICATE_DAYS` | float | `14` | **live** | Days before a certificate expires from which it is shown and alerted as expiring (1 to 60). |
| `ALERT_RECOVERY` | bool | `true` | **live** | Send a notice when a problem that was alerted is over: back online, disk freed, memory normal, link back. |
| `ALERT_QUIET_MINUTES` | float | `60` | **live** | The same alert (same kind, same instance) is sent at most once in this many minutes; a repeat inside it only counts up on the alert in the bell. `0`: every time (0 to 10080). |
| `ALERT_DIGEST` | bool | `false` | **live** | E-mail one summary a day, at `ALERT_DIGEST_TIME`, instead of each alert as it happens. Webhooks and the bell still get each alert at once. |
| `ALERT_DIGEST_TIME` | text | `08:00` | **live** | When the daily summary is sent, `HH:MM` on a 24-hour clock, in `TIMEZONE`. |
| `ALERT_WEBHOOK_TIMEOUT_SECONDS` | float | `10` | **live** | Seconds a webhook may take to answer before the delivery counts as failed (1 to 60). |
| `ALERT_WEBHOOK_1_URL` | text | empty | **live** | Webhook 1: the address alerts are posted to. `https://` only (`http://` only for `localhost`); no user name or password in it; the host must resolve to public addresses only, unless it is listed in `NOTIFICATION_ALLOWED_HOSTS`. Secret: write-only on the Settings page. |
| `ALERT_WEBHOOK_1_SECRET` | text | empty | **live** | Webhook 1: key of the `X-Sudoo-Signature` header (HMAC-SHA256 of the body). Empty: requests are not signed. Secret. |
| `ALERT_WEBHOOK_1_FORMAT` | text | `json` | **live** | Webhook 1: `json` (the panel's own signed JSON), `slack`, `discord` or `teams` (their incoming webhooks). |
| `ALERT_WEBHOOK_2_URL` | text | empty | **live** | Webhook 2: as webhook 1. Secret. |
| `ALERT_WEBHOOK_2_SECRET` | text | empty | **live** | Webhook 2: as webhook 1. Secret. |
| `ALERT_WEBHOOK_2_FORMAT` | text | `json` | **live** | Webhook 2: as webhook 1. |
| `ALERT_WEBHOOK_3_URL` | text | empty | **live** | Webhook 3: as webhook 1. Secret. |
| `ALERT_WEBHOOK_3_SECRET` | text | empty | **live** | Webhook 3: as webhook 1. Secret. |
| `ALERT_WEBHOOK_3_FORMAT` | text | `json` | **live** | Webhook 3: as webhook 1. |

**The notification centre and personal preferences.** The bell lists the alerts (for those who may read the audit
log) and the pushes and builds of the branches each person may see; everyone marks their own as seen or unseen and
deletes their own ([User manual, Notifications](USER_MANUAL.md#notifications)). Each person's preferences (views,
filters, favourites, sounds and notifications, and the search history) are kept on the server. The search history
(the pages and projects opened from Search, up to 50 for 90 days, never the search text) follows
`SEARCH_HISTORY_DEFAULT` for each person until they choose, replaces the recent items kept in the browser by earlier
versions, and is switched on or off in My account (switching off clears it); `SEARCH_HISTORY_ENABLED` turns it off for
everyone. These settings are on the Settings page,
**Alerts** tab, **Notification centre**.

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `NOTIFICATIONS_KEEP_DAYS` | int | `0` | **live** | Days the bell lists a notification; older ones are no longer listed, and older pushes and builds are removed. `0`: no age limit, as before (only the counts: the alerts' 200 and `NOTIFICATIONS_KEEP_ITEMS`). 0 to 3650. |
| `NOTIFICATIONS_KEEP_ITEMS` | int | `500` | **live** | Push and build notifications kept for the bell (shared by everyone; each person's seen and deleted are their own); the oldest are removed first. 50 to 10000. |
| `PREFERENCES_MAX_KB` | int | `16` | **live** | Largest size of one person's saved preferences, in KB (4 to 256). A change that would make them larger is refused. |
| `SEARCH_HISTORY_ENABLED` | bool | `true` | **live** | Search keeps a history of the pages and projects each person opens from it and suggests them again. Off: the history and its switch in My account are hidden for everyone and nothing is stored; entries saved earlier are no longer shown and are cleared on the person's next change. Each person's own choice is kept for when it is turned back on. |
| `SEARCH_HISTORY_DEFAULT` | bool | `true` | **live** | Whether the search history is on for people who have not chosen in My account. A person's own choice still wins. Turning it off stops keeping the history of those who never chose (what they had is no longer shown). |

---

## Project status and notifications

What a project's **Status** tab checks and keeps, and how its notifications are sent. Settings page, **Alerts** tab,
groups **Project status** and **Notifications**. How they work: [Admin guide, Project status and
notifications](ADMIN_GUIDE.md#project-status-and-notifications); the tabs themselves: [User manual, Status and
notifications](USER_MANUAL.md#status-and-notifications).

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `STATUS_CHECKS` | bool | `true` | **live** | Check each project's production instance (through its gateway), the server and the backups every `STATUS_CHECK_INTERVAL_SECONDS`. `false`: nothing is checked or recorded, and the Status tab shows what was recorded before. |
| `STATUS_CHECK_INTERVAL_SECONDS` | float | `60` | **live** | Seconds between two checks (15 to 3600). |
| `STATUS_CHECK_TIMEOUT_SECONDS` | float | `10` | **live** | Seconds a production instance may take to answer before the check counts as down (1 to 60). |
| `STATUS_SLOW_MS` | float | `3000` | **live** | An answer slower than this, in milliseconds, shows the instance as degraded (it still counts as up). |
| `STATUS_BACKUP_GRACE_HOURS` | float | `2` | **live** | Hours a daily backup may be late (after `DAILY_BACKUP_TIME`) before the backups count as failing (0 to 48). |
| `STATUS_MINUTE_HOURS` | int | `48` | **live** | Hours the result of every check is kept; older results are kept per hour only (1 to 168). |
| `STATUS_MIN_COVERAGE_PERCENT` | float | `0` | **live** | An uptime figure (day, week, month) is shown only when the recorded checks cover at least this share of the window; less: the Status tab says it is collecting history and shows the coverage (0 to 100). `0`: always shown, as before. |
| `STATUS_KEEP_DAYS` | int | `90` | **live** | Days hourly results and incidents are kept (7 to 400). |
| `STATUS_PUBLIC_PAGES` | bool | `true` | **live** | Projects may turn on a public status page (a read-only link with a secret token; off in each project until someone turns it on). `false`: every public status page answers 404. |
| `NOTIFICATIONS` | bool | `true` | **live** | Projects may send notifications to Slack, Discord, Telegram, Microsoft Teams, webhooks and e-mail. `false`: nothing is sent. |
| `NOTIFICATION_TIMEOUT_SECONDS` | float | `10` | **live** | Seconds a chat service or webhook may take to answer one delivery (1 to 60). |
| `NOTIFICATION_RETRIES` | int | `5` | **live** | Times a delivery that got no answer, HTTP 429 or a 5xx is tried again: 30 seconds after the first try, then twice as long each time, at most an hour (0 to 10). |
| `NOTIFICATION_CHANNELS_PER_PROJECT` | int | `10` | **live** | Channels one project may have (1 to 50). |
| `NOTIFICATION_ALLOWED_HOSTS` | text | empty | **live** | Host names or networks, comma-separated (`hooks.internal`, `10.0.0.0/8`), that webhooks may reach although they resolve to a private, local or link-local address. Empty: only public addresses. |
| `EXPLAIN_ALLOWED_DESTINATIONS` | text | empty | **live** | The exact `host:port` pairs that "Explain with AI" may send a failed build's excerpt to, comma-separated (`api.example.com:443`). Only public addresses are reachable: a private, loopback or link-local address (a model on your own network, cloud metadata, the panel's own services) is refused whatever is listed. No wildcards or networks. Empty: nothing can be sent. |
| `EXPLAIN_USER_LIMIT_PER_HOUR` | int | `10` | **live** | "Explain with AI": explanations one person may confirm per hour (1 to 1000). A limit on requests, not on what the model provider charges. |
| `EXPLAIN_PROJECT_LIMIT_PER_HOUR` | int | `30` | **live** | "Explain with AI": explanations one project may have confirmed per hour (1 to 10000). A limit on requests, not on what the model provider charges. |

---

## Web shell

A terminal in the browser inside an instance's containers (the Shell tab). Settings page, **Sign-in and security**,
groups **Web shell** and **Shell recordings**. How it works and is protected: [Admin guide, Web shell](ADMIN_GUIDE.md#21-web-shell),
[Security, Web shell](SECURITY.md#15-web-shell).

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `SHELL_ENABLED` | bool | `true` | **live** | Shells can be opened (by the roles allowed). `false`: nobody can, the Shell tab disappears, and open shells close within 15 seconds. |
| `SHELL_ROLES` | text | `admins` | **live** | Who may open the Odoo container's terminal and `odoo shell`: `admins` (super admins and administrators), `maintainers` (and maintainers), `developers` (and maintainers and developers). Viewers never can. `psql` has its own settings below. It is the outer limit for projects that use project roles too: their role matrix can only narrow it (`maintainers` lets in a project's Maintainers and Admins, `developers` its Developers too). |
| `SHELL_PSQL_ROLES` | text | `admins` | **live** | Who may open `psql` (SQL on the whole database) in staging and development instances: `admins` (super admins and administrators), `maintainers` (and maintainers) or `developers` (and maintainers and developers). Never more people than `SHELL_ROLES` lets in, and never viewers. In projects that use project roles, their role matrix can only narrow it. When it lets in people whom production does not, the panel stops rebuilding staging from production by itself in projects where they have `psql` on staging only: the copy would show them production's data. |
| `SHELL_PSQL_PRODUCTION_ROLES` | text | `admins` | **live** | Who may open `psql` in production instances, with the same choices. Never more people than `SHELL_PRODUCTION`, `SHELL_ROLES` and `SHELL_PSQL_ROLES` let in: while `SHELL_PRODUCTION` is `super_admins` (its default), only super admins. |
| `SHELL_REQUIRES_2FA` | bool | `true` | **live** | Opening the Odoo terminal, `odoo shell` or `psql` needs an account with a second factor and a fresh "Confirm it's you" check of the session, as Connect as does. `false`: the role and the project decide alone. |
| `SHELL_PRODUCTION` | text | `super_admins` | **live** | Shells in production instances: `off` (nobody), `super_admins`, or `allowed` (whoever may open shells in other instances). Every production shell is confirmed when it is opened. |
| `SHELL_ROOT` | bool | `false` | **live** | Super admins may open the Odoo container's terminal as root (the container's capabilities stay dropped). |
| `SHELL_PIP_PROTECT_SYSTEM` | bool | `true` | **live** | In the Odoo container's terminal, `pip install` works without flags (into the instance's volume, for that instance only). `true`: the image's library versions are given to pip as constraints, so it never replaces a library Odoo ships. |
| `SHELL_IDLE_MINUTES` | float | `15` | **live** | A shell nobody types in for this long closes (1 to 1440). |
| `SHELL_MAX_MINUTES` | float | `60` | **live** | Longest a shell stays open (1 to 1440). |
| `SHELL_MAX_PER_USER` | int | `2` | **live** | Shells one person may have open at once (1 to 20). |
| `SHELL_MAX_PER_INSTANCE` | int | `3` | **live** | Shells open in one instance at once (1 to 50). |
| `SHELL_TICKET_SECONDS` | int | `15` | **live** | Seconds the one-time ticket that connects a new shell stays valid (5 to 60). |
| `SHELL_RECORDING` | text | `production` | **live** | Record what shells show (their output; what is typed is never recorded): `off`, `production` (production instances and root shells) or `all`. Encrypted; only super admins play recordings. |
| `SHELL_RECORDING_DAYS` | int | `30` | **live** | Days recordings and the list of past shells are kept (1 to 3650). |
| `SHELL_RECORDING_MAX_MB` | float | `5` | **live** | Largest recording of one shell, in MB (0.1 to 50); the shell closes when its recording reaches this size. |
| `SHELL_RECORDINGS_TOTAL_MB` | int | `500` | **live** | Space all recordings may take together, in MB (10 to 100000); the oldest are deleted first. |

---

## Code profiler

Records what an instance's Odoo workers spend their time on, for up to a few minutes, and shows it as a flame graph
(the Tools tab). Settings page, **Sign-in and security**, group **Code profiler**. How it works:
[Admin guide, Code profiler](ADMIN_GUIDE.md#28-code-profiler).

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `PROFILER_ENABLED` | bool | `true` | **live** | Profiles can be recorded (by the roles allowed). `false`: nobody can, and the Tools tab disappears. |
| `PROFILER_ROLES` | text | `maintainers` | **live** | Who may record, read and delete profiles: `admins` (super admins and administrators), `maintainers` (and maintainers) or `developers` (and maintainers and developers). Viewers never can. |
| `PROFILER_PRODUCTION` | bool | `true` | **live** | Production instances may be profiled; each recording is confirmed when it starts. `false`: only staging and development instances. |
| `PROFILER_MAX_MINUTES` | int | `5` | **live** | Longest recording, in minutes (1 to 30); people choose from 1 minute up to this. |
| `PROFILER_KEEP` | int | `5` | **live** | Recordings kept per instance (1 to 50); the oldest is deleted when a new one is saved. |
| `PROFILER_RATE` | int | `100` | **live** | Samples per second taken of each Odoo process (10 to 500). |
| `PROFILER_IMAGE` | text | (empty) | **live** | Container image with `py-spy` (and `sh`) that records profiles. Empty: the panel builds `sudoo-profiler:py-spy-<version>` from `python:3.12-slim` and a pinned py-spy wheel checked against its sha256, the first time a profile is recorded. |

---

## Code checks

Formatting, lint, Odoo module checks, front-end, Odoo tests and security basics that run after every build of a
project's branch, each in an isolated container, and report with the build. In this version they only report: they
never stop a build, a promotion or a deployment. Settings page, **Instances**, group **Code checks** (the image, the
custom checks and the network switch need a super admin and **Confirm it's you**). How it works:
[Admin guide, Code checks](ADMIN_GUIDE.md#38-code-checks).

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `CHECKS_ENABLED` | bool | `true` | **live** | Code checks run after every build. `false`: none anywhere. |
| `CHECKS_DEFAULT` | text | `formatting,lint,module,frontend,tests,security` | **live** | The checks on by default: `formatting`, `lint`, `module`, `frontend`, `tests`, `security`, `repository` (the repository's own `.pre-commit-config.yaml`). Projects and their stages can switch each one. |
| `CHECKS_LOCKED` | text | (empty) | **live** | Checks projects cannot switch off (built-in names, or `custom:<name>` for the server's custom checks); a project may still switch on what the server leaves off. |
| `CHECKS_STAGES` | text | `development,staging,production` | **live** | The stages whose builds run the default checks; a project can switch checks per stage. |
| `CHECKS_FOR_MAINTAINERS` | bool | `false` | **live** | Project maintainers may change a project's checks too; `false`: only the project's admins. |
| `CHECKS_IMAGE` | text | (empty) | **live** | The image the checks run in. Empty: the panel builds `sudoo-checks:<hash>` from `python:3.12-slim` with the versions of `CHECKS_TOOL_VERSIONS` the first time it is needed (the only moment it downloads tools). |
| `CHECKS_TOOL_VERSIONS` | text | (empty) | **live** | Exact tool versions, such as `black=24.10.0,ruff=0.8.4`: `black`, `isort`, `ruff`, `pylint-odoo`, `detect-secrets`, `pre-commit`, `prettier`, `@prettier/plugin-xml`, `eslint`, `@eslint/js`, `globals`. A tool left out keeps the panel's tested version; a new set builds a new image. |
| `CHECKS_BLACK_TARGETS` | text | `14.0=py36,15.0=py37,16.0=py37,17.0=py310,18.0=py310,19.0=py310` | **live** | Black's `--target-version` per Odoo series; a series not listed lets black decide. |
| `CHECKS_PYLINT_ENABLE` | text | `odoolint` | **live** | The pylint messages or groups the lint check enables with the pylint-odoo plugin (`odoolint`: all of its checks). |
| `CHECKS_CUSTOM` | text | (empty) | **live** | The server's own checks, a JSON list: `[{"name": "Upgrade notes", "command": "python3 -m tool", "minutes": 5}]` (at most 20). Each command runs in the checks image on the branch's code, with the same limits. |
| `CHECKS_CPUS` | float | `1.0` | **live** | CPUs of one check's container (0.1 to 16). |
| `CHECKS_MEMORY_MB` | int | `1024` | **live** | Memory of one check's container, in MB (128 to 32768); no swap. The test database gets as much. |
| `CHECKS_PIDS` | int | `256` | **live** | Processes one check's container may have (16 to 8192). |
| `CHECKS_TMP_MB` | int | `512` | **live** | Scratch space (`/tmp`, in memory) of one check's container, in MB (16 to 8192). |
| `CHECK_TIMEOUT_MINUTES` | int | `10` | **live** | Minutes one check may take before it is stopped (1 to 240); custom checks never longer. |
| `CHECKS_TESTS_TIMEOUT_MINUTES` | int | `60` | **live** | Minutes the Odoo tests check may take before it is stopped (1 to 1440). |
| `CHECKS_OUTPUT_KB` | int | `64` | **live** | Output kept from one check, in KB (4 to 1024); the rest is cut. |
| `CHECKS_PARALLEL` | int | `1` | **live** | Builds whose checks run at the same time on this server (1 to 16); the others wait. |
| `CHECKS_REPLACE_OLDER` | bool | `true` | **live** | A newer build of an instance replaces the checks of its older builds: those that wait are dropped, one that runs is stopped, and they show **Replaced by a newer push** (neither a failure nor a warning). `false`: every build is checked, one after another. |
| `CHECKS_FETCH_NETWORK` | bool | `false` | **live** | The repository's own checks may download their hooks in a separate step with network access, without the branch's code. `false`: no check ever has a network. |

---

## Audit log

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `AUDIT_EXPORT_MAX_ROWS` | int | `100000` | **live** | Most entries one export of the audit log (CSV or XLSX) contains (100 to 1000000). An export covers a year at most; each export is itself in the audit log. |

### Staying up

What the panel does when something fails: [ADMIN_GUIDE.md, When something fails](ADMIN_GUIDE.md#when-something-fails).

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `PLUGIN_FAILURE_LIMIT` | int | `5` | **live** | Failures in a row after which a plugin is switched off and the built-in default of its group is used instead (also after a restart), until an administrator switches it on again from the health banner. A success resets the count. 0: never switched off. Storage is never switched off while the panel runs. |
| `BACKGROUND_RESTART_SECONDS` | float | `5` | **live** | Seconds before a background job (monitor, backups, heartbeat, ...) that raised is started again; the pause doubles after each failure in a row (1 to 600). |
| `BACKGROUND_RESTART_MAX_SECONDS` | float | `300` | **live** | Longest pause before a background job that keeps failing is started again (5 to 86400). |
| `BACKGROUND_QUEUE_MAX` | int | `10000` | **live** | Alerts and notifications waiting to be delivered, at most (100 to 1000000); beyond that the one due last is dropped and logged, so a mail server or webhook that is down never fills the memory. |
| `JOB_COMMAND_MAX_HOURS` | float | `24` | **live** | Hours a command of a job (docker, git, a backup) may run when it has no time limit of its own; then it is stopped and the job fails, so a stuck job never holds its instance. 0: no limit. |

---

## Servers

Several servers managed from this panel (a premium feature of Business plans, [Premium features](PREMIUM.md)): the
main server, where the panel runs, and other servers, each running the agent (`sudoo-install agent --join <code>`).
Settings page, **Servers**. How it works: [Admin guide, Servers](ADMIN_GUIDE.md#27-servers),
[Security, Servers](SECURITY.md#18-servers). Without several servers, only `SERVER_NAME` and `SERVER_REGION` are
used: instances show them as their server.

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `SERVER_NAME` | text | `Main` | **live** | Name of this server, the main one, on its instances and the Servers page (1 to 40 characters). |
| `SERVER_REGION` | text | empty | **live** | Region of this server (for example `Frankfurt` or `eu-central`). |
| `SERVERS_PANEL_URL` | text | empty | **live** | Address the other servers' agents reach this panel at (`https://...`). Empty: the panel's own public address. Set it when the agents reach the panel by another address (a private network, a fixed domain in front of a quick tunnel). It is written into every new join code. |
| `SERVERS_JOIN_CODE_MINUTES` | int | `30` | **live** | Minutes a join code stays valid (5 to 1440); a code works once. |
| `SERVERS_HEARTBEAT_SECONDS` | int | `15` | **live** | Seconds between two reports of each agent: its instances, jobs, figures and room (5 to 300). |
| `SERVERS_OFFLINE_SECONDS` | int | `90` | **live** | A server whose agent has not reported for this long is shown offline (15 to 3600). |
| `SERVERS_REQUEST_SECONDS` | int | `30` | **live** | Seconds the panel waits for an agent to answer a request (5 to 300). |
| `SERVERS_WAIT_MINUTES` | int | `60` | **live** | Minutes a job on another server waits for the main panel when it needs it (a GitHub token to read private code), before it fails (1 to 10080). |
| `SERVERS_PACKAGE_RETRY_TIMES` | int | `10` | **live** | Times an agent tries a failed download of its package again (network, timeout, a cut file), before it waits for its next connection to the panel (0 to 1000). A package refused for its signature, hash or version is not tried again until the agent restarts. |
| `SERVERS_PACKAGE_RETRY_SECONDS` | int | `30` | **live** | Seconds before the first new try; each pause is twice the one before (1 to 3600). |
| `SERVERS_PACKAGE_RETRY_MAX_MINUTES` | int | `30` | **live** | Longest pause between two tries, in minutes (1 to 1440). |
| `SERVERS_INSTANCES_KEPT` | int | `2000` | **live** | Instances the panel keeps of what one agent reports (10 to 100000); beyond that, the rest of that server's report is not taken. |
| `SERVERS_REPORT_KB` | int | `64` | **live** | Largest description of one instance or job an agent may report, in KB (8 to 4096); a larger one is not kept (the instance is listed with its basic facts only). |
| `SERVERS_LOG_ENTRIES_PER_DAY` | int | `5000` | **live** | Log entries the panel takes from one agent per day (100 to 1000000); beyond that they are left out until the next day, and the log says so once (`server log entries left out`). The panel's own entries are never limited. |
| `MOVE_MAX_BACKUP_GB` | float | `100` | **live** | Largest backup an instance may have to be moved to another server, in GB (1 to 10000). |
| `MOVE_CHUNK_MB` | int | `8` | **live** | Size of each piece of a backup copied between servers, in MB (1 to 64). |
| `MOVE_AT_ONCE` | int | `1` | **live** | Moves between servers that may run at the same time (1 to 10). |
| `MOVE_HEALTH_SECONDS` | int | `300` | **live** | Seconds a moved instance has to answer on its new server before the move is rolled back (30 to 3600). |

Each agent takes the panel's instance settings (pausing, backups, time zone, stages, resources, images, capacity,
gateway, domains, shells, mail catcher) from the panel; what belongs to its own server stays in its own `.env`
(folders, ports, exposure, Enterprise add-ons). Secrets never leave the panel.

---

## Kubernetes engine (beta)

Instances on a k3s cluster instead of Docker Compose ([Kubernetes engine](KUBERNETES_ENGINE.md)). Off by default;
`sudo sudoo-install engine kubernetes` installs k3s, gives the panel its access and adds the lines it needs
([Admin guide, Kubernetes engine](ADMIN_GUIDE.md#33-kubernetes-engine-beta)). Every setting is `.env` only: change it,
then restart the panel.

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `KUBERNETES_ENGINE_BETA` | bool | `false` | `.env` only | Offer the Kubernetes engine for new instances, next to Docker (still the default). `false`: only Docker; instances already on Kubernetes keep running there. |
| `KUBERNETES_MODE` | text | `kubeconfig` | `.env` only | How the panel reaches the cluster: `kubeconfig` (the file below) or `in-cluster` (the panel runs in a pod with its ServiceAccount). |
| `KUBERNETES_KUBECONFIG` | text | empty | `.env` only | The panel's kubeconfig, JSON, with its ServiceAccount's token (the installer writes it). Empty: `<ODOO_ROOT>/manager/kubernetes/kubeconfig.json`. |
| `KUBERNETES_CONTEXT` | text | empty | `.env` only | The kubeconfig's context to use. Empty: its current context. |
| `KUBERNETES_REQUEST_TIMEOUT_SECONDS` | float | `30` | `.env` only | Seconds the panel waits for one answer of the Kubernetes API (5 to 300). |
| `KUBERNETES_RUNNER_START_SECONDS` | int | `900` | `.env` only | Seconds a runner Job (backups, restores, `odoo -i`) may take to start, the first download of the Odoo image on a node included (30 to 3600). |
| `KUBERNETES_STORAGE_CLASS` | text | `local-path` | `.env` only | Storage class of the instances' volumes (k3s ships `local-path`). Empty: the cluster's default. |
| `KUBERNETES_DB_SIZE_GB` | int | `10` | `.env` only | Size asked for each database volume, in GB. |
| `KUBERNETES_FILES_SIZE_GB` | int | `10` | `.env` only | Size asked for each Odoo files volume (filestore, sessions), in GB. |
| `KUBERNETES_ADDONS_SIZE_GB` | int | `2` | `.env` only | Size asked for each code volume, in GB. |
| `KUBERNETES_QUOTA_CPU` | float | `8` | `.env` only | Processor limit of one instance's namespace, all its pods together, in cores. |
| `KUBERNETES_QUOTA_MEMORY_MB` | int | `8192` | `.env` only | Memory limit of one instance's namespace, all its pods together, in MB. |
| `KUBERNETES_QUOTA_PODS` | int | `5` | `.env` only | Pods one instance's namespace may have at once (Odoo, PostgreSQL and runner Jobs; 3 to 50). |
| `KUBERNETES_CONTAINER_CPU` | float | `2` | `.env` only | Processor limit of a container that has none of its own (the instance's Resources card sets them), in cores. |
| `KUBERNETES_CONTAINER_MEMORY_MB` | int | `2048` | `.env` only | Memory limit of a container that has none of its own, in MB. |
| `KUBERNETES_MAIL_EGRESS` | choice | `off` | **live** | Let the Odoo of a Kubernetes instance send e-mail through the panel's outgoing mail server (`SMTP_HOST`, `SMTP_PORT`): `off` (nothing leaves), `production` (production instances only) or `all`. Only that server's addresses on that port are opened. Reaches an instance the next time it is started or updated ([Kubernetes engine, outgoing e-mail](KUBERNETES_ENGINE.md#outgoing-e-mail-from-an-instance)). |
| `ENGINE_MOVE_NO_ANSWER` | choice | `keep` | **live** | When an instance was moved between Docker and Kubernetes and its Odoo does not answer within four minutes: `keep` (it stays where it was moved to and the job ends with a warning) or `undo` (it is put back where it was, from the backup taken before the move). With `undo`, what visitors wrote after the move is not in the instance any more: the panel first keeps it in a second backup, and does not undo the move without one ([Kubernetes engine, moving instances](KUBERNETES_ENGINE.md#13-moving-instances-between-docker-and-kubernetes)). |
| `KUBERNETES_REQUIREMENTS_INTERNET` | bool | `true` | **live** | Let Kubernetes instances download the Python libraries their code asks for (requirements.txt) from public addresses. Only the pod that installs them may, never the instance itself, and never private addresses or the cluster's. Off: such a build fails and says so, unless the libraries come from the address ranges below. |
| `KUBERNETES_REQUIREMENTS_PORTS` | text | `443` | **live** | The ports that pod may connect to, separated by commas. |
| `KUBERNETES_REQUIREMENTS_ADDRESSES` | text | empty | **live** | More address ranges that pod may connect to, separated by commas, such as 10.20.0.0/24 for a package index of your own. |
| `KUBERNETES_JOIN_URL` | text | empty | `.env` only | Address new nodes reach the k3s server's API at (`https://<address>:6443`), written into the join command. |
| `KUBERNETES_JOIN_TOKEN_MINUTES` | int | `60` | `.env` only | Minutes a node's join token stays valid (5 to 1440). |
| `KUBERNETES_K3S_VERSION` | text | empty | `.env` only | k3s version new nodes install (for example `v1.36.6+k3s1`). Empty: the server's own. |

---

## ERPNext and Frappe

ERPNext instances, and other applications that run on Frappe, next to Odoo ones ([Admin guide, ERPNext
instances](ADMIN_GUIDE.md#43-erpnext-instances)). It is off by default: turn it on in
**Settings > Instances > ERPNext**, or with `FRAPPE_ENABLED=true`, to offer it for new instances. Turned off again, nothing new can be made; the instances that exist go on, and are updated,
backed up and restored as before. A setting that ends in `_DEVELOPMENT`, `_STAGING` or `_PRODUCTION` is for instances of that stage. Every other setting is `.env` only.

A copy of production, for staging or development, is made harmless before anything of it starts: nothing leaves its
network until it was checked and not afterwards either, unless `FRAPPE_STAGING_OUTGOING` is on, the encryption key of production is not
copied, and e-mail, notifications, webhooks, automations, payments, integrations, server scripts, sign-ins and API keys are
switched off. When one of these cannot be switched off, or an app has a version the panel does not know, there is no copy.
The `FRAPPE_STAGING_*` settings below are for copies of both stages; `FRAPPE_STAGING_OUTGOING` also opens staging instances that are not copies. `FRAPPE_STAGING_KEEP` leaves chosen parts on.
They hold for refreshing a copy too; `COPY_REFRESH_BACKUP` says whether what it held before is kept.
The `FRAPPE_IMPORT_*` settings are the limits of importing a site from another server
([User Manual](USER_MANUAL.md#importing-an-erpnext-site)); the `FRAPPE_STAGING_*` ones hold for an imported site too, outside production.

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `FRAPPE_ENABLED` | bool | `false` | **live** | Offer ERPNext and other Frappe applications for new instances. Off by default. Instances that exist go on when it is turned off. |
| `ODOO_ENABLED` | bool | `true` | **live** | Offer Odoo for new instances. Off, for a server of ERPNext only: no new Odoo instance, project or demo is made, nothing new is sold (the store shows the Products on sale as paused), and the Odoo instances and projects that exist go on in full (updates, new branches, previews, backups, restores, upgrades). While nothing of Odoo exists either, the settings, menu items and downloads that are for Odoo only step back. Odoo or ERPNext always stays on: the panel refuses to turn the last one off, and with both off in `.env` Odoo counts as on and Settings says so. |
| `FRAPPE_CHECK_SERVER` | bool | `true` | `.env` only | Refuse a new Frappe instance, with the reason, while this server cannot build its image: Docker older than 28, no buildx, less free memory than `FRAPPE_BUILD_MEMORY` or less free disk than `FRAPPE_BUILD_DISK_GB`. Off: the creation starts all the same. |
| `FRAPPE_BUILD_DISK_GB` | int | `30` | `.env` only | Free disk space, in GB, a new Frappe instance needs for its image; `0`: any. |
| `FRAPPE_UPDATE_DISK_GB` | int | `0` | `.env` only | Free disk space, in GB, building new code for a Frappe instance that exists needs; 0: as `FRAPPE_BUILD_DISK_GB`. Not asked for while `FRAPPE_CHECK_SERVER` is off. |
| `FRAPPE_BUILD_WAIT_HOURS` | number | `6` | `.env` only | Hours an automatic update of a Frappe instance waits for the memory and disk its build needs, before it fails with the reason; 0: it does not wait. |
| `FRAPPE_VERSIONS` | text | `16,15` | `.env` only | Frappe versions offered for new instances, the first pre-selected (15 and 16). |
| `FRAPPE_RECIPE_REPOSITORY` | text | `https://github.com/frappe/frappe_docker` | `.env` only | Where the recipe of the Frappe images comes from (the official one, MIT licence). |
| `FRAPPE_RECIPE_VERSION` | text | `v5.0.0+f{version}` | `.env` only | The tag or commit of that recipe; {version} stands for the Frappe version (16). |
| `FRAPPE_OFFERED_APPS` | text | `frappe=https://github.com/frappe/frappe,erpnext=https://github.com/frappe/erpnext` | `.env` only | Apps the form for a new Frappe instance lists, each name=address, Frappe first. Others can still be added there by their address. |
| `FRAPPE_APP_ALLOWED_HOSTS` | text | empty | `.env` only | Host names or networks, comma-separated (`git.internal`, `10.0.0.0/8`), that the repositories of apps may be on although they resolve to a private or local address. Cloud metadata services and link-local addresses are never asked. |
| `FRAPPE_FOLLOW_DEFAULT` | choice: `own`, `branches`, `none` | `own` | `.env` only | Which apps of a Frappe instance a push updates, unless the instance says otherwise: 'own', those on a branch of a repository the panel has its own access to; 'branches', all on a branch; 'none'. Never Frappe, ERPNext or an app at a release. For now nothing updates by itself after a push. |
| `FRAPPE_PASSWORD_SIGNS_OUT` | bool | `true` | `.env` only | A new administrator's password for a Frappe instance also signs out whoever is signed in as the administrator. |
| `FRAPPE_RELEASES_SHOWN` | int | `10` | `.env` only | Releases of each of those apps the form lists, the newest first. |
| `FRAPPE_APPS_MAX` | number | `20` | `.env` only | Most apps a Frappe instance can be created with, Frappe itself included. |
| `FRAPPE_RELEASES_ONLY` | bool | `true` | `.env` only | Build Frappe and ERPNext from releases only (v16.68.0), never from a branch. |
| `FRAPPE_BUILD_NETWORK` | choice: `filtered`, `open` | `filtered` | `.env` only | What the code of apps may reach while a Frappe image is built. `filtered`: public addresses only, never this server, its instances or its network (needs Docker 28 or later); `open`: whatever this server can. |
| `FRAPPE_BUILD_PORTS` | text | `443,80` | `.env` only | Ports a filtered build may connect to, comma-separated. |
| `FRAPPE_BUILD_ALLOWED_HOSTS` | text | empty | `.env` only | Host names or networks, comma-separated (`packages.internal`, `10.0.0.0/8`), that a filtered build may reach although they are private. Cloud metadata services and link-local addresses are never reached. |
| `FRAPPE_BUILD_ONLY_HOSTS` | text | empty | `.env` only | The only hosts a filtered build may reach, with those below them, comma-separated (`github.com` also means `codeload.github.com`). Empty: every public host. |
| `FRAPPE_BUILD_EXIT_IMAGE` | text | empty | `.env` only | Image that runs the exit of a filtered build; empty: the panel's own. Only for a panel that does not run from its image. |
| `FRAPPE_BUILD_MEMORY` | text | `4g` | `.env` only | Most memory building a Frappe image may take, and what must be free for it; the build fails when it needs more. |
| `FRAPPE_BUILD_NODE_MEMORY_MB` | int | `0` | `.env` only | Memory each step that builds web pages of a Frappe image may take, in MB, out of `FRAPPE_BUILD_MEMORY`; 0: two fifths of it. |
| `FRAPPE_BUILD_THREADS` | int | `1` | `.env` only | Threads the tools that build a Frappe image use. More is faster and takes more memory. |
| `FRAPPE_BUILD_TIMEOUT_MINUTES` | int | `180` | `.env` only | Minutes building a Frappe image may take. A slow connection needs more: a build downloads a lot. One that does nothing any more is ended sooner (FRAPPE_BUILD_STALL_MINUTES). |
| `FRAPPE_BUILD_STALL_MINUTES` | int | `10` | `.env` only | Minutes without any work after which building a Frappe image is stopped; 0: never. |
| `FRAPPE_DOWNLOAD_TIMEOUT_SECONDS` | int | `60` | `.env` only | Seconds a download for a Frappe image may stand still before it is tried again. |
| `FRAPPE_DOWNLOAD_RETRIES` | int | `5` | `.env` only | How often a download for a Frappe image is tried again. |
| `FRAPPE_BUILD_CACHE_GB` | int | `10` | `.env` only | Disk space, in GB, kept to make the next build of a Frappe image faster. |
| `FRAPPE_BUILD_IN_PARTS` | bool | `false` | `.env` only | Build a Frappe image in two parts: the apps at a release, then those that follow a branch. A new commit of a branch then builds the second part only, while `FRAPPE_BUILD_CACHE_GB` has room for the first. Off: every build makes all apps anew. |
| `FRAPPE_IMAGES_KEEP_UNUSED` | int | `2` | `.env` only | Newest Frappe images without an instance that are kept, to go back to. |
| `FRAPPE_IMAGES_KEEP_HOURS` | int | `24` | `.env` only | Hours a Frappe image without an instance is kept at least. |
| `FRAPPE_IMAGES_MAX_GB` | int | `0` | `.env` only | Disk space, in GB, the Frappe images may take together, what they share counted once; 0: no limit. Above it the oldest images without an instance go first, whatever the two settings before say. One that an instance, or a backup that is kept with its code, needs is never removed. |
| `FRAPPE_DATABASE_IMAGE` | text | `mariadb:11.8` | `.env` only | Database image of a Frappe instance. |
| `FRAPPE_CACHE_IMAGE` | text | `valkey/valkey:8.1-alpine` | `.env` only | Image of the cache and the job queue of a Frappe instance (Valkey or Redis). |
| `FRAPPE_WEB_WORKERS_DEVELOPMENT` | int | `1` | `.env` only | Web processes of a Frappe development instance. |
| `FRAPPE_WEB_WORKERS_STAGING` | int | `2` | `.env` only | Web processes of a Frappe staging instance. |
| `FRAPPE_WEB_WORKERS_PRODUCTION` | int | `2` | `.env` only | Web processes of a Frappe production instance. |
| `FRAPPE_WEB_THREADS` | int | `4` | `.env` only | Threads of each web process of a Frappe instance. |
| `FRAPPE_READY_CHECK_SECONDS` | int | `1` | `.env` only | Seconds between two checks whether a service of a Frappe instance that starts is ready. The next service waits for it, so a shorter time shortens a start. 0: as Docker does by itself (5), and Docker before 25 always does. |
| `FRAPPE_WEB_TIMEOUT_SECONDS` | int | `120` | `.env` only | Seconds one request to a Frappe instance may take. |
| `FRAPPE_UPLOAD_MAX_MB` | int | `50` | `.env` only | Largest upload to a Frappe instance, in MB. |
| `FRAPPE_WORKERS_DEVELOPMENT` | choice | `one` | `.env` only | Background workers of a Frappe development instance: `one` for all queues, or `split` into short and long jobs. |
| `FRAPPE_WORKERS_STAGING` | choice | `one` | `.env` only | Background workers of a Frappe staging instance: `one` for all queues, or `split` into short and long jobs. |
| `FRAPPE_WORKERS_PRODUCTION` | choice | `split` | `.env` only | Background workers of a Frappe production instance: `one` for all queues, or `split` into short and long jobs. |
| `FRAPPE_SCHEDULER_DEVELOPMENT` | bool | `false` | `.env` only | Run the timed jobs of a Frappe development instance. |
| `FRAPPE_SCHEDULER_STAGING` | bool | `false` | `.env` only | Run the timed jobs of a Frappe staging instance. |
| `FRAPPE_SCHEDULER_PRODUCTION` | bool | `true` | `.env` only | Run the timed jobs of a Frappe production instance. |
| `FRAPPE_DATABASE_BUFFER_MB_DEVELOPMENT` | int | `128` | `.env` only | MariaDB buffer pool of a Frappe development instance, in MB. Keep it well below the memory of db. |
| `FRAPPE_DATABASE_BUFFER_MB_STAGING` | int | `256` | `.env` only | MariaDB buffer pool of a Frappe staging instance, in MB. Keep it well below the memory of db. |
| `FRAPPE_DATABASE_BUFFER_MB_PRODUCTION` | int | `1024` | `.env` only | MariaDB buffer pool of a Frappe production instance, in MB. Keep it well below the memory of db. |
| `FRAPPE_CPU_DEVELOPMENT` | float | `1` | `.env` only | Processor limit of each service of a Frappe development instance, in cores. |
| `FRAPPE_CPU_STAGING` | float | `1` | `.env` only | Processor limit of each service of a Frappe staging instance, in cores. |
| `FRAPPE_CPU_PRODUCTION` | float | `2` | `.env` only | Processor limit of each service of a Frappe production instance, in cores. |
| `FRAPPE_MEMORY_DEVELOPMENT` | text | `proxy=48m,web=448m,live=160m,worker=288m,worker-short=320m,worker-long=320m,scheduler=128m,cache=64m,queue=64m,db=464m,setup=512m` | `.env` only | Most memory each service of a Frappe development instance may use (service=quantity). A service left out keeps its default. |
| `FRAPPE_MEMORY_STAGING` | text | `proxy=64m,web=832m,live=160m,worker=448m,worker-short=320m,worker-long=448m,scheduler=160m,cache=96m,queue=96m,db=832m,setup=512m` | `.env` only | Most memory each service of a Frappe staging instance may use (service=quantity). A service left out keeps its default. |
| `FRAPPE_MEMORY_PRODUCTION` | text | `proxy=64m,web=1024m,live=160m,worker=512m,worker-short=400m,worker-long=448m,scheduler=200m,cache=128m,queue=128m,db=1536m,setup=512m` | `.env` only | Most memory each service of a Frappe production instance may use (service=quantity). A service left out keeps its default. |
| `FRAPPE_STAGING_OUTGOING` | bool | `false` | `.env` only | Let Frappe staging instances and copies of production reach other networks. Off: nothing leaves them. |
| `COPY_REFRESH_BACKUP` | bool | `true` | `.env` only | Before a safe copy of production is refreshed, keep what it holds in a backup, which Rollback puts back for ROLLBACK_HOURS. Off: what was written in the copy is lost. |
| `COPY_STOP_RETRY_SECONDS` | int | `300` | `.env` only | An unfinished copy of production that runs is stopped by the regular check. When that did not work, it is tried again after this many seconds (20 to 86400). |
| `FRAPPE_STAGING_KEEP` | text | empty | `.env` only | What stays on in a Frappe staging copy of production: secrets, email, notifications, webhooks, automations, payments, integrations, sign_ins, scripts. Empty: everything is switched off. |
| `FRAPPE_STAGING_MASK_PERSONAL_DATA` | bool | `false` | `.env` only | Also remove contact details, bank numbers and messages from a Frappe staging copy. |
| `FRAPPE_IMPORT_DATABASE_MAX_GB` | float | `100` | `.env` only | Largest database, unpacked, that can be imported into an ERPNext instance (GB). `IMPORT_MAX_GB` is the limit of each uploaded file. |
| `FRAPPE_IMPORT_FILES_MAX_GB` | float | `200` | `.env` only | Most the public and private files of an imported ERPNext site may take together, unpacked (GB). |
| `FRAPPE_IMPORT_FILES_MAX_COUNT` | int | `1000000` | `.env` only | Most files and folders an imported ERPNext site may have. |
| `FRAPPE_IMPORT_LINE_MAX_MB` | int | `64` | `.env` only | Longest line of an imported ERPNext database file (MB). A line holds one row or more and is read into the panel's memory. |
| `FRAPPE_IMPORT_CONFIG_MAX_KB` | int | `256` | `.env` only | Largest site_config backup of an imported ERPNext site (KB). |
| `FRAPPE_IMPORT_OLDER_VERSIONS` | int | `1` | `.env` only | How many major versions an imported ERPNext site may be behind the instance. 0: the same major version only. |

---

## Mail catcher

Staging and development instances never send real e-mail: their e-mail goes to the mail catcher and is shown on
their **Mail** tab. Settings page, **E-mail**, group **Mail catcher**. How it works: [Admin guide, Mail
catcher](ADMIN_GUIDE.md#23-mail-catcher), [Security, Mail catcher](SECURITY.md#16-mail-catcher).

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `COMPOSE_PROJECT_NAME` | str | empty | .env only | The panel's Compose project, for several panels on one server (each needs its own); empty: `sudoo-panel`. Docker Compose reads it from the same `.env`, and the panel finds its own mail catcher by it, so it never connects another panel's catcher to its instances. |
| `MAIL_CONTAINER` | str | empty | .env only | The mail catcher's container name. `compose.yaml` reads the same value (empty there: `sudoo-mail`, the name a single panel always had). A second panel on the same server sets its own here, with its own `COMPOSE_PROJECT_NAME`. Empty for the backend: the mail service of its Compose project, else `sudoo-mail` unless that one belongs to another panel. |
| `MAIL_CATCHER_RETENTION_DAYS` | int | `7` | **live** | Days caught e-mails are kept (1 to 365); older ones are deleted every 5 minutes. |
| `MAIL_CATCHER_MAX_MESSAGES` | int | `500` | **live** | E-mails kept per instance (10 to 100000); beyond it the oldest are deleted. |
| `MAIL_CATCHER_MAX_MB` | int | `200` | **live** | Space the caught e-mails of one instance may take, in MB (10 to 100000); beyond it the oldest are deleted. |
| `MAIL_CATCHER_MAX_MESSAGE_MB` | int | `25` | **live** | Largest e-mail the catcher accepts, in MB (1 to 100); a larger one is refused, and Odoo shows it as not sent. |
| `MAIL_CATCHER_RELEASE` | bool | `true` | **live** | Administrators may **Release** a caught e-mail: send a copy, from the panel's own address (`MAIL_FROM`), to one address they type. Every release is audit-logged. `false`: nobody can. |

### Production outgoing mail

A production instance sends real e-mail through its own outgoing mail servers. Its **Settings** tab shows them and a
switch **Allowed / Blocked** ([Admin guide, Production outgoing mail](ADMIN_GUIDE.md#production-outgoing-mail)).
Settings page, **E-mail**, group **Production outgoing mail**.

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `PRODUCTION_MAIL_SWITCH` | bool | `true` | **live** | Show a production instance's outgoing mail status and the switch Allowed / Blocked (super admins and administrators can use it). Nothing changes until someone uses it. `false`: neither is shown. |
| `PRODUCTION_MAIL_STALE_HOURS` | float | `24` | **live** | Before outgoing mail is allowed again, waiting e-mails older than this many hours (1 to 720) may be discarded. It is a choice offered in the dialog, never automatic. |
| `PRODUCTION_MAIL_BLOCK_ALERT_HOURS` | float | `4` | **live** | Hours a block may last (0 to 720) before an alert is sent and the instance's page shows a note. `0`: no alert. Outgoing mail is never allowed again automatically. |

---

## Help panel

The **?** button at the top of every page opens the help panel. Settings page, **General**, group **Help**.

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `DOCS_URL` | text | `https://docs.sudoo.sh` | **live** | Where the panel's links to the documentation site go (`https://`; `http://` only for `localhost`). |
| `SUPPORT_URL` | text | empty | **live** | Where **Contact support** goes while the panel is not linked to a Sudoo.sh account: an `https://` address (your own help desk) or `mailto:` and one address. Empty: an e-mail to `ADMIN_CONTACT_EMAIL`; when that is empty too, the panel names `ADMIN_CONTACT_NAME`. |
| `HUB_SUPPORT_URL` | text | `https://app.sudoo.sh/support` | **live** | The help desk **Contact support** opens while the panel is linked to a Sudoo.sh account (Settings, Marketplace). |
| `PLAN_PRICING_URL` | text | `https://sudoo.sh/pricing` | **live** | Where **Settings, Plan** and every message about a plan's limit send people to compare the Sudoo.sh plans (https). |
| `PLAN_ACCOUNT_URL` | text | `https://app.sudoo.sh` | **live** | The account site where the linked account's plan is managed and, after a downgrade, the production branches to keep are chosen (`<address>/plan`) (https). |

---

## Marketplace

How the panel talks to the Sudoo.sh hub, which lists plugins, sells paid ones and signs every package. See
[Marketplace](MARKETPLACE.md).

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `MARKETPLACE` | bool | `off` | **live** | Off by default until the marketplace opens. `on`: register with the hub, send a signed heartbeat every 15 minutes (version, core hash, fingerprint, installed plugins and coarse server figures) and install plugins from the Plugins page. `off`: the panel never contacts the hub; installed free plugins keep working, paid ones stop at their `run_until` (the last lease's end plus 96 hours, about 7 days). |
| `MARKETPLACE_RECOMMENDED_ABOVE` | int | `6` | **live** | Show **Recommended** on the Plugins page when the marketplace has more plugins than this (0 to 60). In a small one it would only repeat the list right below it. 0: always show it. |
| `SHARE_TOPOLOGY_WITH_SUDOO` | bool | `off` | **live** | Share this panel's topology with Sudoo.sh for its staff's live infrastructure view: servers, projects and instances with their parts (gateway, Odoo, PostgreSQL), statuses, replicas, CPU and memory, request and error rates. Pseudonymous ids, no names unless `TOPOLOGY_INCLUDE_NAMES`, no customer data. Needs `MARKETPLACE`. Switching it off deletes what the hub kept (while `MARKETPLACE` is off, at the next time it is on; the pseudonym key is forgotten at once). See [Sharing the topology](MARKETPLACE.md#13-sharing-the-topology). |
| `TOPOLOGY_INCLUDE_NAMES` | bool | `off` | **live** | With `SHARE_TOPOLOGY_WITH_SUDOO`: send the real names of servers, projects and instances too. Off: short pseudonyms only. |
| `TOPOLOGY_INTERVAL_SECONDS` | int | `30` | **live** | Seconds between two topology snapshots (30 to 300); the hub may ask for a longer interval. |
| `HUB_URL` | text | `https://hub.sudoo.sh` | `.env` only | The hub's address: `https://` (`http://` only for `localhost` while testing). The panel registers with each hub it is pointed at. |
| `PUBLIC_IPV4` | text | empty | **live** | The server's public IPv4 address, sent with the heartbeat so Sudoo.sh can point managed subdomains at it. Empty: the address the server sends from, when it is a public one (behind NAT, set it). On another server of a panel with several servers, set in that server's own `.env`: its agent reports it to the main panel, which asks Sudoo.sh to point the names of that server's instances there (the main panel's value is never passed to agents). |
| `PUBLIC_IPV6` | text | empty | **live** | The same for IPv6. |
| `HUB_PUBLIC_KEYS` | text | empty | `.env` only | The hub's root public keys (Ed25519, base64url, comma-separated). Every answer, lease, command and package must be signed by one of them, or by a newer key one of them endorsed. Empty: the keys this release ships for `hub.sudoo.sh`; for another hub (while testing), the keys it lists the first time the panel reaches it. |
| `MCP_ENABLED` | bool | `false` | **live** | Answer assistant programs at `/mcp`, through an installed MCP plugin, with an API token that was allowed for MCP. `false`: `/mcp` does not exist. See [MCP](PLUGINS.md#mcp). |
| `MCP_PLUGIN` | str | empty | **live** | The MCP plugin that answers at `/mcp` when several are installed, by its id such as `com.sudoo.mcp`. Empty: the first by name. While the chosen one does not run, no other takes its place and `/mcp` does not exist. |
| `MCP_REQUESTS_PER_MINUTE` | int | `60` | **live** | MCP requests one API token may send per minute (1 to 10000). More are refused with 429. |
| `MCP_STREAM_SECONDS` | int | `60` | **live** | How long one streamed MCP answer may stay open, in seconds (1 to 600). |
| `MCP_MAX_STREAMS` | int | `4` | **live** | Streamed MCP answers open at once, in each of the panel's processes (1 to 64). |
| `ASK_AI_ENABLED` | bool | `false` | **live** | Offer 'Ask AI' where a build, check or instance failed, through an installed plugin that is set up and on for the project. Turning it on sends the failure's text, log excerpts and code excerpts to the plugin's provider. |
| `ASK_AI_WHO` | choice | `developers` | **live** | Who may ask, by their level in the project: "developers" (who may update an instance), "maintainers" or "admins", and those above. They must also be allowed to read the branch's logs. |
| `ASK_AI_QUESTIONS_PER_MONTH` | int | `200` | **live** | Questions one plugin may answer in a calendar month (UTC). 0: none. |
| `ASK_AI_TOKENS_PER_MONTH` | int | `1000000` | **live** | The monthly budget: tokens (input and output) one plugin may use in a calendar month (UTC). 0: none. |
| `ASK_AI_TOKENS_PER_QUESTION` | int | `60000` | **live** | Tokens (input and output) one question may use. |
| `ASK_AI_SECONDS` | int | `180` | **live** | How long one question may take, in seconds. |
| `ASK_AI_REQUESTS` | int | `15` | **live** | Requests to the provider one question may make. |
| `ASK_AI_FILE_CALLS` | int | `60` | **live** | Times one question may list, read or search the branch's files. |
| `ASK_AI_PER_PERSON_HOUR` | int | `10` | **live** | Questions one person may ask per hour. |
| `ASK_AI_RUNNING` | int | `2` | **live** | Questions answered at once on the whole panel. |
| `ASK_AI_LOG_LINES` | int | `150` | **live** | The most log lines the plugin is told about a failure, secrets hidden. |
| `ASK_AI_KEEP_DAYS` | int | `30` | **live** | Days a question and its answer are kept. |
| `PLUGIN_HTTP_TIMEOUT_SECONDS` | int | `90` | **live** | How long one outbound request of a plugin may take, in seconds. |
| `PLUGIN_HTTP_REQUEST_KB` | int | `512` | **live** | The largest outbound request of a plugin, in KB. |
| `PLUGIN_HTTP_ANSWER_KB` | int | `256` | **live** | The largest answer to a plugin's outbound request, in KB. |
| `PLUGIN_LOG_LINES` | int | `500` | **live** | The most log lines a plugin gets with one call (1 to 5000). |
| `PLUGIN_WAIT_SECONDS` | int | `25` | **live** | The longest a plugin's call may wait for a job to finish, in seconds (1 to 120). |

---

## Premium features

Premium features (teams and access per project, custom domains, off-site backups, support access, several servers)
install automatically from Sudoo.sh when your plan includes them. See [Premium features](PREMIUM.md).

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `PREMIUM_AUTO_INSTALL` | bool | `on` | **live** | Install and update the premium features your plan includes after each signed lease. `off`: they install only when you press **Check now** in Settings, Premium features. |
| `PREMIUM_CHECK_HOURS` | number | `6` | **live** | Hours between checks for newer versions of the installed premium features (0.25 to 168). |
| `PREMIUM_RETRY_MINUTES` | number | `15` | **live** | Minutes the panel waits before asking Sudoo.sh again after a check, when the check failed or a feature was not ready yet (1 to 1440). |
| `PREMIUM_WATCH_MINUTES` | number | `10` | **live** | Minutes between integrity passes over the installed premium features: their files, their signature and their binding to this server (1 to 1440). |
| `PREMIUM_BINDING_RENEW_DAYS` | number | `7` | **live** | Days before a premium feature's binding to this server ends that the panel asks Sudoo.sh for a new one (1 to 60). |
| `PREMIUM_MAX_PACKAGE_MB` | number | `60` | **live** | The largest premium package the panel downloads, in MB (5 to 500). |
| `API_CLOCK_SKEW_SECONDS` | number | `300` | **live** | How far a signed API request's time may be from the panel's clock, in seconds (30 to 900); the nonce is remembered twice as long. Security setting: super admin, with a confirmation. |
| `HUB_ANSWER_SKEW_SECONDS` | number | `300` | **live** | How far the signed time of an answer from the Sudoo.sh hub may be from the panel's clock, in seconds (30 to 900). Security setting: super admin, with a confirmation. |
| `PREMIUM_MAX_UNPACKED_MB` | number | `400` | **live** | Largest a premium package may be once unpacked, in MB (50 to 2048). Security setting: super admin, with a confirmation. |
| `PLUGIN_MAX_PACKAGE_MB` | number | `25` | **live** | Largest plugin package the panel downloads, in MB (5 to 200). Security setting: super admin, with a confirmation. |
| `PLUGIN_MAX_UNPACKED_MB` | number | `200` | **live** | Largest a plugin package may be once unpacked, in MB (20 to 1024). Security setting: super admin, with a confirmation. |
| `ADDON_XML_MAX_MB` | number | `20` | **live** | Largest XML data file the repository guard's check reads, in MB (1 to 100). It is written into the check file of each guarded repository, so changing it updates those files through a pull request. Security setting: super admin, with a confirmation. |
| `WEBSHELL_INPUT_MAX_KB` | number | `64` | **live** | Largest single message the web shell takes from the browser, in KB (4 to 1024). Security setting: super admin, with a confirmation. |
| `PREMIUM_PUBLIC_KEYS` | text | empty | `.env` only | The premium signing keys the panel trusts (Ed25519, base64url, comma-separated). Empty: the keys this release ships. Set it only on a test panel. |
| `PREMIUM_BINDING_PUBLIC_KEYS` | text | empty | `.env` only | The premium binding keys the panel trusts (Ed25519, base64url, comma-separated): they sign a download's binding to a server, never a package. Empty: the keys this release ships, and those a premium signing key endorsed. Set it only on a test panel. |

---

## Support access

Letting Sudoo.sh support into the panel for a while, through the panel's own connection to the hub (needs
`MARKETPLACE` on). Settings page, **Support access**; how it works: [Admin guide, Support access](ADMIN_GUIDE.md#26-support-access),
[Security, Support access](SECURITY.md#17-support-access).

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `SUPPORT_ACCESS` | bool | `true` | **live** | Super admins and administrators may grant support access. `false`: none can be granted, and every grant ends at once. |
| `SUPPORT_ACCESS_MAX_HOURS` | int | `72` | **live** | The longest a grant may last, in hours (1 to 72): the choices 1 hour, 1 day and 3 days are offered up to it. |

---

## Client portal

Your clients' own view of their projects, and the access switch each client owns. Settings page, **Client portal**;
how it works: [Admin guide, Client portal](ADMIN_GUIDE.md#30-client-portal), [User manual, Client portal](USER_MANUAL.md#16-client-portal),
[Security, Client portal](SECURITY.md#20-client-portal). Adding clients to projects is part of the Business plan.

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `PORTAL_DOMAIN` | text | empty | **live** | `direct` and `proxy`: a second name of the panel for clients, such as `portal.example.com`, pointed at this server (or your proxy). There the web app shows the client portal and only clients sign in; `direct` serves it on port 443 with a certificate from the ACME authority. Empty: clients use the panel's own address. |
| `PORTAL_NAME` | text | empty | **live** | Your company's name, shown to clients at the top of the portal and on its sign-in page (60 characters at most). Empty: no company name. |
| `CLOSED_PROJECTS_SHUT` | bool | `true` | **live** | A project a client closed or locked is shut: people the client does not let through see none of its instances and open none of its pages (whatever their role); the project stays in the list as a card with a "Closed by client" ribbon and Ask for access. Off: a closure takes away only what changes the project (staff keep a view-only look). |
| `CLOSED_SHUT_SUPER_ADMIN` | bool | `true` | **live** | Needs `CLOSED_PROJECTS_SHUT`. Shut a closed project to super admins too (they need the client's emergency access or a pass). Off: super admins keep their view-only access. |
| `CLIENT_CLOSING` | bool | `true` | **live** | Clients may close a project or a branch from the portal. Off: the switch is hidden and the API refuses (409); a closure that already exists stays until the client opens it, and opening always works. |
| `PROJECT_LOCKS` | bool | `true` | **live** | Clients may lock a whole project from the portal. Off: the button is hidden and the API refuses a new lock (409); an existing lock stays until the client unlocks it, and unlocking always works. |
| `BRANCH_LOCKS` | bool | `true` | **live** | The same for a single branch's lock. |
| `LOCK_REASON_MIN` | int | `5` | **live** | Needs `CLOSED_PROJECTS_SHUT`. The fewest characters a reason for a lock must have (project and branch locks, by clients and staff; 0 to 100). |
| `CLIENT_EMERGENCY_ACCESS` | bool | `true` | **live** | Clients' projects start with emergency access allowed: a super admin may open a closed project or branch for a short time by typing a reason, and the client is told at once. Each client can turn it off for its projects. |
| `CLIENT_EMERGENCY_MINUTES` | int | `60` | **live** | How long emergency access lasts, in minutes (5 to 1440). |
| `CLIENT_OPEN_HOURS` | text | `1,4,24` | **live** | The durations offered to clients for **Open for a time**, in hours, comma-separated (at most 8). Clients may also type their own, up to `CLIENT_OPEN_MAX_HOURS`. |
| `CLIENT_OPEN_MAX_HOURS` | int | `720` | **live** | The longest a client can open a project or branch for at once, in hours. |
| `CLIENT_REQUEST_HOURS` | int | `4` | **live** | The duration an access request asks for unless the person changes it, in hours. |
| `CLIENT_REQUEST_MAX_HOURS` | int | `168` | **live** | The longest an access request may ask for (and a client may give), in hours. |
| `CLIENT_REQUEST_EXPIRE_HOURS` | int | `72` | **live** | Hours after which a request the client did not answer lapses. |
| `CLIENT_CONFIRMATIONS` | bool | `true` | **live** | Clients confirm every major change in the portal (opening or closing, locks, emergency access, approving a request, the people they let in) with a one-time link or a 6-digit code sent to their e-mail; the change waits until then. Needs e-mail to be set up. `false`: changes happen at once. |
| `CLIENT_CONFIRM_MINUTES` | int | `15` | **live** | Minutes a confirmation link or code works (5 to 60). |

---

## Maintenance windows

Maintenance Sudoo.sh plans on your panel (an update to a new panel version, new Odoo images, a restart, other work on
the server), and when it runs. Settings page, **Maintenance**; how it works:
[Admin guide, Maintenance windows](ADMIN_GUIDE.md#32-maintenance-windows). Times are in `TIMEZONE`.

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `MAINTENANCE_DEFAULT_WINDOW` | text | `01:00-05:00` | **live** | The default maintenance window, `HH:MM-HH:MM` (it may cross midnight). Maintenance nobody chose a time for runs at the start of the first one that fits before its deadline. |
| `MAINTENANCE_DEFAULT_DAYS` | text | `mon,tue,wed,thu,fri,sat,sun` | **live** | The days the default window opens, comma-separated. |
| `MAINTENANCE_TONIGHT_TIME` | text | `02:00` | **live** | When the **Tonight** and **This weekend** choices start (`HH:MM`). |
| `MAINTENANCE_WEEKEND_DAY` | text | `sat` | **live** | The day **This weekend** falls on: `mon` ... `sun`. |
| `MAINTENANCE_CHOOSE_HOURS` | int | `48` | **live** | Hours after maintenance arrives during which someone may choose its time; then the default window applies. |
| `MAINTENANCE_CUTOFF_HOURS` | int | `12` | **live** | The default window also applies this many hours before the deadline, when nobody chose earlier. |
| `MAINTENANCE_LEAD_MINUTES` | int | `30` | **live** | The soonest a chosen window may start, in minutes from now. |
| `MAINTENANCE_REMINDER_HOURS` | text | `24,1` | **live** | Reminders by e-mail before maintenance starts, in hours, comma-separated (at most 6). Empty: no reminders. |
| `MAINTENANCE_REMIND_CLIENTS` | bool | `true` | **live** | Clients of the projects a maintenance works on get its e-mails too: planned, reminders, result. |
| `MAINTENANCE_CLIENT_CHOICE` | bool | `false` | **live** | Clients may choose the time of maintenance that works on their projects, in the client portal (confirmed by e-mail when `CLIENT_CONFIRMATIONS` is on). |
| `MAINTENANCE_BACKUP_FIRST` | bool | `true` | **live** | Back up production and staging instances before maintenance updates their images. |
| `MAINTENANCE_UPDATE_WAIT_HOURS` | number | `6` | **live** | How long a planned panel update waits for the new version to be installed (`sudoo-install update`) before it counts as failed. |
| `UPDATE_RELEASE_SOURCE` | `off` \| `github` | `off` | **live** | Where the Updates page looks for the latest panel release: `off` (nowhere; no outside request is made) or `github` (the public release list of `UPDATE_RELEASE_REPO`, read-only, over HTTPS; asked at most every 6 hours, and the super admins are e-mailed once per new version). It is `off` for every installation until a super admin turns it on in Settings, Maintenance, Panel updates, so no outside request is made before that. |
| `UPDATE_RELEASE_REPO` | text | `Sudoo-sh/sudoo-panel` | **live** | The repository (owner/name) whose releases the Updates page reads when `UPDATE_RELEASE_SOURCE` is `github`. |
| `UPDATE_AUTO_RULE` | `off` \| `window` | `off` | **live** | Standing rule for minor and patch panel updates: `off` (a super admin starts each one) or `window` (plan each one for the next default maintenance window). |
| `UPDATE_AUTO_MAJOR` | bool | `false` | **live** | Let a major panel update run in the default window without a super admin's confirmation. Off: a major update always waits for a super admin, whatever `UPDATE_AUTO_RULE` says. |

---

## Selling

Orders and their approval chain, demo bookings, subscriptions and the Suggestions board. Settings page, **Selling**;
how they work: [Admin guide, Selling](ADMIN_GUIDE.md#37-selling) and the
[Selling workflow](manual/15-selling.md). Who is in each approval layer, the demo specialists and their working hours,
the leads of the Suggestions board and the company's name and logo are not settings: they are set on the Orders, Demos
and Suggestions pages (`PUT /api/v1/sales/...`, [Panel API](PANEL_API.md#16-selling)). Times are in `TIMEZONE`.

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `SALES_ENABLED` | bool | `true` | **live** | Show the Selling group when allowed by the plan and the account. Does not change API access. |
| `SALES_LEASE_GRACE_HOURS` | int | `72` | **live** | Hours orders, demo bookings and subscriptions keep working after the hub lease expired; then they are read-only until the panel hears from the hub again. Running instances keep running in every case. 0 to 720. |
| `PROJECT_BRANDING_BY_CLIENTS` | bool | `false` | **live** | Off (the default): only super admins, administrators and the admins of the project (permission `projects.branding`, a right of the project's Admin level) change its icon and banner. On: the company heads of the project (client accounts) may too. Maintainers and other client accounts never may. Every change and every refusal is in the audit log. |
| `SALES_COMPANY_HEADS_MAX` | int | `2` | **live** | At most this many client accounts of a project are its company heads: they get the subscription e-mails and the "subscription ended" page; the others see a short notice. With none set, the client account on the order is the head. 1 to 10. |
| `ORDERS_SEPARATE_APPROVERS` | bool | `true` | **live** | One person approves at most one layer of an order. |
| `ORDERS_INSTALL_ON_APPROVAL` | bool | `true` | **live** | Install the sold modules on the order's branch (backup first) as soon as the last layer approves; off: an administrator starts it (**Install now**). |
| `ORDERS_CREATE_INSTANCE` | bool | `true` | **live** | After the last approval layer the panel makes the Workspace's production instance itself (the Product's Odoo version and edition, the usual server rules), then installs the sold modules and reports ready. Capacity full or an instance limit reached: the order waits (`waiting_capacity`) with the reason and a **Try again now**. Off: staff make the instance and the order stays approved. |
| `ORDERS_CAPACITY_RETRY_MINUTES` | int | `10` | **live** | A waiting order is tried again by itself this often (1 to 1440). |
| `ORDERS_STEP_STUCK_MINUTES` | int | `30` | **live** | A step of an order's timeline that has been running longer than this many minutes is flagged as stuck (1 to 1440). |
| `ORDERS_QUEUE_REFRESH_SECONDS` | int | `15` | **live** | How often the staff order queue asks the panel for the list again while the page is open, in seconds (5 to 3600). |
| `ORDERS_POLL_SECONDS` | int | `10` | **live** | How often the order page asks again while the order is not finished, in seconds (2 to 300). |
| `ORDERS_REPORT_ATTEMPTS_MAX` | int | `10` | **live** | How many times the panel tries to tell the store about an order's progress before it stops for that report (1 to 100). |
| `ORDERS_STEP_DETAIL_MAX_CHARS` | int | `500` | **live** | Characters of a step's detail text kept in what is told to the store, staff only (50 to 500; 500 is the most the store accepts today). |
| `ORDERS_CREATE_FAILURES_MAX` | int | `3` | **live** | An order whose instance creation failed (the job is gone and no instance exists) this many times is marked as needing a person, with the reason and an audit record, and the timer stops trying; **Try again now** starts the count over (1 to 20). |
| `DEMO_MINUTES` | int | `60` | **live** | Default length of a booked demo, in minutes (15 to 480). |
| `DEMO_SLOT_MINUTES` | int | `30` | **live** | Demo times are offered on this grid, in minutes. |
| `DEMO_DAYS_AHEAD` | int | `30` | **live** | How many days ahead a demo can be booked. |
| `DEMO_REMINDER_HOURS` | text | `24,1` | **live** | Reminders before a booked demo, to the customer and the specialist, in hours, comma-separated (at most 6). Empty: none. |
| `DEMO_WORKING_HOURS` | text | `mon-fri 09:00-17:00` | **live** | Working hours of a specialist who has none of their own, such as `sun-thu 08:00-12:00, sun-thu 13:00-16:00`. |
| `ORDERS_EMAIL_READY` | bool | `true` | **live** | When the Workspace an order made is ready, e-mail the order's customer (the client account of the order, in its language) once: the Workspace's address and a note that no password is sent by e-mail (`order_ready`, `order_ready_ar` on the E-mail templates page; branded). An order without a customer account, or whose account has no address, sends nothing. Off: no such e-mail. |
| `ORDERS_EMAIL_RETURNED` | bool | `true` | **live** | When an approval layer returns an order the **store** sent, tell its customer (`order_customer_returned`): they cannot correct it themselves. Orders entered in the panel return to the person who entered them, as before. Off: no such e-mail. |
| `ORDERS_EMAIL_DECLINED` | bool | `true` | **live** | When the seller cancels an order the store sent, tell its customer (`order_declined`). Off: no such e-mail. |
| `ORDERS_EMAIL_SHARE_REASON` | bool | `false` | **live** | Put the seller's reason for returning or declining into those two e-mails. Off: the e-mail says the seller will be in touch and the reason stays in the panel. |
| `ORDERS_FIRST_SIGNIN` | choice | `odoo_invite` | **live** | How a store customer first signs in to the Workspace they ordered: `none`, `seller_sends` (the seller invites by hand; the ready e-mail says it will follow), or `odoo_invite` (when the instance is ready, the customer's user is made inside the new Odoo and that Odoo sends its own invitation e-mail to set the password; the password never passes through the panel; needs the Odoo's own outgoing mail). |
| `ORDERS_FIRST_SIGNIN_ACCESS` | choice | `admin` | **live** | What the user made by `odoo_invite` may do in their Odoo: `admin` (the customer owns their Odoo, the default) or `user`. |
| `ORDERS_PLACEMENT_MODE` | choice | `approver_chooses` | **live** | Where a store order's instance goes. approver_chooses: whoever may choose (ORDERS_PLACEMENT_WHO) picks the server in the approval step, with the usual choice marked suggested. automatic: no choice is shown and the usual rules pick the server. suggest_only: the servers and their figures are shown for information and the suggested one is used. |
| `ORDERS_PLACEMENT_WHO` | choice | `final_layer` | **live** | Who may choose the server: the final approval layer (the default), or any technical layer. |
| `ORDERS_PLACEMENT_WARN_PERCENT` | int | `80` | **live** | A server is shown with a warning when, after this instance, one of its resources would be above this percent. |
| `ORDERS_PLACEMENT_WARN_MEMORY_PERCENT` | int | `0` | **live** | The warning percent for memory. 0: use ORDERS_PLACEMENT_WARN_PERCENT. |
| `ORDERS_PLACEMENT_WARN_CPU_PERCENT` | int | `0` | **live** | The warning percent for processor. 0: use ORDERS_PLACEMENT_WARN_PERCENT. |
| `ORDERS_PLACEMENT_WARN_DISK_PERCENT` | int | `0` | **live** | The warning percent for disk. 0: use ORDERS_PLACEMENT_WARN_PERCENT. |
| `ORDERS_PLACEMENT_WARN_INSTANCES_PERCENT` | int | `0` | **live** | The warning percent for the instance count against its limit. 0: use ORDERS_PLACEMENT_WARN_PERCENT. |
| `ORDERS_PLACEMENT_HARD_PERCENT` | int | `100` | **live** | With ORDERS_PLACEMENT_FULL_ACTION=block, a server whose resource would be above this percent after the instance cannot be chosen. |
| `ORDERS_PLACEMENT_FULL_ACTION` | choice | `warn` | **live** | A server above the warning percent. warn: it can be chosen after an explicit "place it anyway" tick, recorded in the audit log with the figures at that moment. block: a server above the hard percent cannot be chosen. |
| `DEMO_READY_EMAIL` | bool | `true` | **live** | When the demo instance made for a booked demo is ready, e-mail the customer who asked (in the language of their request; the person who booked it when the request has no address) once: **Your demo is ready**, with the demo's address, when it ends (if it does), a note that outgoing e-mail is turned off inside the demo and an **Open my demos** button to the Demos page. Branded like the other customer e-mails (`demo_ready`, `demo_ready_ar` on the E-mail templates page). Sent once per demo, whoever notices it first. Off: no such e-mail. |
| `DEMO_INSTANCE_DAYS` | int | `7` | **live** | A demo instance made from a Product for a booked demo (a development instance in the project of the Product's repository) is deleted this many days after it is created; 0: kept until someone deletes it. 0 to 365. |
| `DEMO_SOURCES` | text | `product,branch,plain` | **live** | Where the Odoo of a booked demo can come from: `product` (a Product's own code), `branch` (a branch of a project's repository the booker may create instances in) and `plain` (plain Odoo in a new plain project). Empty: no demo instances; a demo without an instance is always possible. |
| `SALES_TRIAL_DAYS` | int | `14` | **live** | Length of a free trial order (`finance.payment` `trial`) in days when the order does not give `finance.trial_days`; its subscription ends at the end of its last day. 1 to 365. |
| `SUBSCRIPTION_REMINDER_DAYS` | text | `7,3.5` | **live** | E-mails to the head of the customer company before a subscription ends, in days, comma-separated (at most 6; `3.5` is half a week). Empty: none. |
| `SUBSCRIPTION_DAILY_REMINDERS` | bool | `true` | **live** | After the last of `SUBSCRIPTION_REMINDER_DAYS`, one more e-mail every day until the end. |
| `SUBSCRIPTION_END_ACTION` | text | `uninstall` | **live** | What the end of a subscription does, always after a backup: `uninstall` the sold modules, `pause` the instance, or `both`. |
| `SUBSCRIPTION_CHECK_MINUTES` | int | `10` | **live** | How often the panel looks for subscription reminders and ends, in minutes. |
| `SUBSCRIPTION_END_ATTEMPTS_MAX` | int | `3` | **live** | How many times the panel tries to end a subscription before it leaves it for a person (1 to 20). |
| `SUBSCRIPTION_RETENTION_DAYS` | int | `30` | **live** | An ended subscription can be reactivated (backup first, then its modules installed again and its instance started) this many days after its end; later, reactivation is refused with the reason. Nothing new is deleted automatically: data follows the existing deletion rules. |
| `SUGGESTIONS_ENABLED` | bool | `true` | **live** | The Suggestions board of the company's own people. |
| `BRANCH_CREATE_FROM_PANEL` | bool | `true` | **live** | The Create branch button in a project's New branch dialog: the panel creates the branch on GitHub itself, only where its GitHub App has Contents: write on the repository (read again each time the dialog opens). Off: the dialog only shows the git commands. |
| `BRANCH_CREATE_START_INSTANCE` | text | `true` | **live** | Branches created from the panel's New branch dialog start an instance by themselves. `true`: for development and staging branches (a staging branch copies production's data, neutralised, when production has an instance and the person may copy it, else it starts empty like a development one); `development_only`; `false`: none. Each project can change it. |
| `BRANCH_CREATE_ACCESS_CACHE_SECONDS` | int | `180` | **live** | How long what the panel read about its GitHub App's write access to a repository is kept, in seconds (0 to 3600). The New branch dialog always reads it again; 0 reads every time. |
| `BRANCHES_CACHE_SECONDS` | int | `30` | **live** | How long a project's branch list read from GitHub is kept before the panel reads it again, in seconds (0 to 600). A refresh reads at once. |
| `BRANCH_MERGE_REVIEW` | bool | `true` | **live** | The merge review: dropping a branch onto another (or **Merge into...** in its menu) shows what merging it brings (commits, files, modules, whether it merges cleanly, the target's last build) with the git commands and a pre-filled pull request page on GitHub. It only reads. Off: the git commands only. |
| `BRANCH_MERGE_PR_BY_PANEL` | bool | `false` | **live** | The merge review's **Open a pull request** button: the panel opens the pull request itself, only where its GitHub App has Pull requests: write on the repository (read again before each one). GitHub's reviews, checks and branch protection then apply. Off: the pre-filled GitHub page only. |
| `BRANCH_MERGE_BY_PANEL` | bool | `false` | **live** | The merge review's **Merge** button: the panel merges the reviewed commit itself, only where its GitHub App has Contents: write (read again before each merge). Branch protection and rulesets can still refuse it. Never into a production branch unless `BRANCH_MERGE_PRODUCTION_ALLOWED`. |
| `BRANCH_MERGE_PRODUCTION_ALLOWED` | bool | `false` | **live** | Whether the panel's own **Merge** may merge into a production branch. Off: production changes only through a pull request or the panel's production flow. |
| `BRANCH_FORK_SUFFIX` | text | `-fork` | **live** | What the **Fork** dialog adds to a branch's name to suggest the new branch's name (then `-2`, `-3` when that is taken). Letters, digits, `.`, `_` and `-`, at most 40. |
| `BRANCH_PRODUCTION_SWITCH` | bool | `true` | **live** | Offer **Use this branch for production** next to moving a branch into production: the production instance keeps its database, files and address and only takes the branch's code (backup first, checks, update, rollback on failure). |
| `BRANCH_PRODUCTION_SWITCH_MAINTENANCE` | bool | `true` | **live** | During a production branch switch, production is stopped and its visitors see the maintenance page until the new code runs. The backup is taken once it has stopped. Off: it keeps serving the old code until Odoo restarts on the new one, and `UPDATE_STOP_BEFORE_BACKUP` says when the backup is taken. |
| `PROJECT_ADDRESS_RENAME` | bool | `true` | **live** | A project's settings offer to change its production address too, where the exposure lets the panel choose names (`EXPOSURE=cloudflare-tunnel`). DNS, routing and the certificate are checked before anything is saved. |
| `OLD_ADDRESS_REDIRECT_DAYS` | int | `30` | **live** | After a production address changes, the old address redirects to the new one for this many days (0 to 3650). 0: it stops answering at once. |
| `ADDRESS_CHECK_TIMEOUT_SECONDS` | int | `10` | **live** | How long each check of a new address (DNS, routing, certificate) may take, in seconds (1 to 60). |
| `AI_SUPPORT_ENABLED` | bool | `false` | **live** | AI support: an investigator that reads a ticket and the project's code and reports what it found, never changing anything. Off by default; it also needs a provider, a model and a key (below). |
| `AI_SUPPORT_PROVIDER` | text | `anthropic` | **live** | Which AI provider answers for AI support. Only Anthropic (Claude) so far. |
| `AI_SUPPORT_MODEL` | text | empty | **live** | The provider's model name for AI support. Empty: AI support cannot start. There is no default, so the panel never picks a model (and its cost) for you. |
| `AI_SUPPORT_API_VERSION` | text | `2026-10-21` | **live** | The provider's API version for AI support (a date, e.g. 2026-10-21): the one place it is set. The panel's model proxy sends it as the anthropic-version header and the AI support adapter reads the same value. The sampling fields temperature, top_p and top_k are refused by this version, so none is sent. |
| `AI_SUPPORT_API_KEY` | text | empty | **live** | Your own key at the provider for AI support (a secret: stored encrypted, never shown). Stored encrypted. |
| `AI_SUPPORT_FULL_REPORT_TO_ASKER` | bool | `false` | **live** | Off (the default): the full report goes to the project's leads and the person who asked sees the summary line and a link. On: the person or API token that asked gets the full report too. |
| `AI_SUPPORT_TOKEN_PER_HOUR` | int | `10` | **live** | Tickets one API token may start per hour (0: no limit). |
| `AI_SUPPORT_TOKEN_PER_DAY` | int | `50` | **live** | Tickets one API token may start per day (0: no limit). |
| `AI_SUPPORT_TOKEN_RUNNING` | int | `2` | **live** | Tickets one API token may have running at once (0: no limit). |
| `AI_SUPPORT_COMPANY_PER_HOUR` | int | `30` | **live** | Tickets the whole panel may start per hour (0: no limit). |
| `AI_SUPPORT_COMPANY_PER_DAY` | int | `150` | **live** | Tickets the whole panel may start per day (0: no limit). |
| `AI_SUPPORT_COMPANY_RUNNING` | int | `3` | **live** | Tickets the whole panel may have running at once (0: no limit). |
| `AI_SUPPORT_GROUP_PER_HOUR` | int | `5` | **live** | Tickets one external group (an Odoo team or project) may start per hour (0: no limit). |
| `AI_SUPPORT_GROUP_PER_DAY` | int | `25` | **live** | Tickets one external group may start per day (0: no limit). |
| `AI_SUPPORT_GROUP_RUNNING` | int | `1` | **live** | Tickets one external group may have running at once (0: no limit). |
| `AI_SUPPORT_PERSON_PER_HOUR` | int | `5` | **live** | Tickets one person may start per hour in the web app (0: no limit). |
| `AI_SUPPORT_PERSON_PER_DAY` | int | `20` | **live** | Tickets one person may start per day in the web app (0: no limit). |
| `AI_SUPPORT_TICKET_MINUTES` | int | `15` | **live** | Minutes of work one ticket may take. |
| `AI_SUPPORT_TICKET_INPUT_TOKENS` | int | `300000` | **live** | Input tokens one ticket may use. |
| `AI_SUPPORT_TICKET_OUTPUT_TOKENS` | int | `30000` | **live** | Output tokens one ticket may use. |
| `AI_SUPPORT_TICKET_TOOL_CALLS` | int | `60` | **live** | Tool calls one ticket may make. |
| `AI_SUPPORT_MONTHLY_TOKENS` | int | `0` | **live** | Tokens (input and output) the panel may spend on AI support in a calendar month. 0 (the default): new tickets wait until an administrator sets a cap. No price or credit value is set anywhere: the price of AI support is not set. |
| `AI_SUPPORT_ALLOWED_DESTINATIONS` | text | `api.anthropic.com:443` | **live** | Where the AI proxy may send a request, as exact host:port entries separated by commas. Only public addresses are reached, over https, without redirects. Empty: nothing can be sent. |
| `AI_SUPPORT_WEBHOOK_URL` | text | empty | **live** | Where AI support sends a signed ticket.finished message (a secret: https only, stored encrypted, never shown). Empty: no webhook. Stored encrypted. |
| `AI_SUPPORT_WEBHOOK_SECRET` | text | empty | **live** | The key that signs the AI support webhook (a secret: stored encrypted, never shown). Stored encrypted. |
| `AI_SUPPORT_SANDBOX_IMAGE` | text | empty | **live** | The container image of the AI support sandbox. Empty: no investigation can run. The panel never pulls or builds one by itself. |
| `AI_SUPPORT_SANDBOX_MEMORY_MB` | int | `1024` | **live** | Memory of one sandbox, in MB. |
| `AI_SUPPORT_SANDBOX_CPUS` | number | `1.0` | **live** | CPUs of one sandbox. |
| `AI_SUPPORT_SANDBOX_PIDS` | int | `128` | **live** | Processes one sandbox may have. |
| `AI_SUPPORT_SANDBOX_TMP_MB` | int | `64` | **live** | Scratch space of one sandbox, in MB. |
| `AI_SUPPORT_COMMAND_OUTPUT_BYTES` | int | `32768` | **live** | Bytes of output kept from one sandbox command. |

---

## Locations

| Setting | Type | Default | Applies | Meaning |
| :--- | :--- | :--- | :--- | :--- |
| `ODOO_ROOT` | Path | `/opt/odoo` | `.env` only | Folder that holds instances, backups and panel data. |
| `DOCS_DIR` | Path | `/app/documentation` | `.env` only | README.md and docs/ shown in the panel. |
| `MEMORY_DIR` | Path | `/dev/shm` | `.env` only | Memory-backed folder for secrets needed briefly as files. |
