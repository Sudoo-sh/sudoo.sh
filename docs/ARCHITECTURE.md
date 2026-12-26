# Architecture

**Audience:** developers who change the panel, and anyone who wants to know how it works.
**Covers:** the parts, how a visit reaches Odoo, the life of an instance, how code arrives from GitHub, and why
each part was chosen.

---

## Contents

1. [The parts](#1-the-parts)
2. [How a visit reaches Odoo](#2-how-a-visit-reaches-odoo)
3. [Life of an instance](#3-life-of-an-instance)
4. [Creating an instance](#4-creating-an-instance)
5. [Code from GitHub](#5-code-from-github)
6. [Design decisions](#6-design-decisions)
7. [Conventions in the code](#7-conventions-in-the-code)

---

## 1. The parts

| Part | What it is | Where |
| :--- | :--- | :--- |
| **Web app** | The panel in the browser: React, TypeScript and SCSS design tokens, Chart.js for the live charts, built by Vite and served by Caddy (container `sudoo-web`) on `PANEL_PORT` (9000). Caddy forwards `/api`, `/hooks` and `/docs` to the backend and `/api/v1/events` to the live events. The design system is described in [Design](DESIGN.md). | `web/` |
| **Backend** | The API, `/api/v1` (Flask, served by Gunicorn, container `sudoo-panel`) on `127.0.0.1:API_PORT` (9002). | `sudoo/web/` |
| **Live events** | `/api/v1/events`: every change (jobs, instances, resource figures, settings) pushed to connected clients as Server-Sent Events, on the backend's asyncio loop (the one `gateway.py` runs), `127.0.0.1:9001`. Always in the backend. | `sudoo/core/events.py`, `web/v1/events.py` |
| **Gateway** | One small web server per instance (aiohttp) on its gateway port (`127.0.0.1` behind a tunnel or a proxy on the server; every address, over https, with `EXPOSURE=direct`), and, with direct, managed names or custom domains, ports 80 and 443 for every name, each with its certificate. Forwards every request to that instance's Odoo, and with direct the panel's own address to the web service. Runs in its own container, `sudoo-gateway` (`GATEWAY_MODE=service`, the default), or inside the backend (`embedded`). | `sudoo/instances/gateway.py`, `gateway_service.py`, `gateway_link.py` |
| **Mail catcher** | A small SMTP server in its own container, `sudoo-mail` (the panel's image, `sudoo.sh mailcatcher`), that staging and development instances send their e-mail to: nothing reaches real addresses. The backend connects it to those instances' networks, points their `odoo.conf` at it, switches off their own mail servers and reads the caught e-mails from `/opt/odoo/mail` for the Mail tab ([Admin guide](ADMIN_GUIDE.md#23-mail-catcher)). | `sudoo/mailcatcher/` |
| **Metrics** | Figures of the server and every instance (CPU, memory, requests, errors, response times, uptime, disk) with one hour of history, from the monitor and the gateway. | `sudoo/instances/metrics.py` |
| **Roles** | Five roles, each a set of named permissions; every endpoint and action checks a permission, never a role. | `sudoo/roles.py` |
| **Storage** | The panel's own data (accounts, tokens, audit log, instance state) in SQLite, behind a storage plugin. | `sudoo/storage/` |
| **Background work** | Threads in the panel's process: resource monitor (every `METRICS_INTERVAL_SECONDS`, 5 s, reading a continuous `docker stats` stream), automatic pause (every 2 min; the database of an instance that sleeps is stopped too when work on it left it running), automatic deletion (every 10 min), daily backups (checked every minute, run once `DAILY_BACKUP_TIME` has passed in `TIMEZONE`), GitHub polling (every `POLL_MINUTES`; each repository is read once per round for all its instances and its project, `repos/readings.py`), alerts (the end of every job, and the server and instances every `METRICS_INTERVAL_SECONDS`; e-mail, webhooks, the bell). | `sudoo/background.py`, `instances/monitor.py`, `sudoo/alerts/` |
| **Backups** | Odoo-format zips (`dump.sql`, `filestore/`, `manifest.json`) in `BACKUPS_DIR`, named `<instance>__<database>__<YYYYMMDD-HHMMSS>__<kind>.zip`. Seven kinds: `manual`, `daily`, `deletion`, `before-restore`, `before-rollback`, `before-repair`, `before-update`; each instance keeps only its latest `daily`, `before-restore`, `before-rollback` and `before-repair`, and its newest `BACKUPS_KEEP_BEFORE_UPDATE` (3) `before-update` backups (taken before a code update, put back when it fails: `SAFE_UPDATES`; an older one goes only after `BACKUP_DELETE_PROTECT_HOURS`, audit-logged), `before-restore` and `before-rollback` for `ROLLBACK_HOURS`. Restoring replaces an instance's database and filestore in place; a backup of another instance of the same Odoo series is loaded under the target's database name and neutralised. | `sudoo/instances/backups.py`, `instances/operations.py` |
| **Jobs** | Every action (create, update, restart...) runs as a job in its own thread, with steps (and a progress line on the running one), notes, a result and, when it fails, "Why it failed". Its technical log is a server log, never shown to users ([Jobs and their logs](#jobs-and-their-logs)). One job at a time per instance; others wait. | `sudoo/core/jobs.py`, `instances/operations.py` |
| **Exposure plugin** | Makes the panel and each gateway reachable from outside ([Public addresses](concepts/PUBLIC_ADDRESSES.md)). `direct` (the default of new installations): the gateway answers ports 80 and 443 itself with ACME certificates. `proxy`: the owner's reverse proxy in front, local ports and a trusted header with the visitor's address. `tunnel` (earlier name `cloudflare-quick`): one `cloudflared` connector container per target, opening an outgoing connection. `host-ports` (earlier option): the ports opened on the server. | `sudoo/exposure/`, `instances/panel_address.py` |
| **Add-on source plugin** | Provides the Enterprise add-ons of a version: an existing folder (`folder`) or a branch of a git repository (`git`). | `sudoo/addons/` |
| **Settings** | Every setting, typed and checked (pydantic-settings). Almost all can be changed on the Settings page while the panel runs, kept on top of `.env` with secrets encrypted. | `sudoo/config.py` |
| **Instances** | One Docker Compose project per instance: an `odoo` container (official image) and a `db` container (PostgreSQL 16), two volumes. | `/opt/odoo/instances/<name>/` |

The backend (API, live events, background work, jobs) runs in **one container** (`sudoo-panel`), as one process by
default or `PANEL_WORKERS` gunicorn processes. What decides correctness is shared by all of them in the panel's
storage and in lock files of the host (`sudoo/core/shared.py`: sign-in limits, jobs and the same request sent twice,
one-time codes, tickets and nonces, settings, the locks around every check-then-change); one process at a time runs
the background work, the gateway link and the live events, and the others hand their events to it. The web app is a second, separate
container (`sudoo-web`) that holds no state. The gateways run in a third container, `sudoo-gateway`, so that
visitors keep reaching the instances while the backend restarts or is down (next section). All three use the
server's network (`network_mode: host`), so `127.0.0.1` means the same inside and outside them; only the backend
uses the server's Docker, through `/var/run/docker.sock`. A fourth, the mail catcher (`sudoo-mail`), is on no
network of the server: only on its own internal one and those of the staging and development instances.

Each instance uses three ports on `127.0.0.1`, chosen when it is created and stored in its `.env`:

| Port | Starts at | Used by |
| :--- | :--- | :--- |
| `GATEWAY_PORT` | 8069 | The gateway listens here; a proxy or the instance's connector points here. |
| `ODOO_PORT` | 28069 | Odoo itself; only the gateway connects to it. |
| `CONNECTOR_METRICS_PORT` | 20300 | With `tunnel` only: the connector reports its public address here. |

---

## 2. How a visit reaches Odoo

![How a visit reaches Odoo](images/visit-flow.svg)

Odoo runs with `proxy_mode = True`, so it trusts the forwarded headers: it sees the visitor's real address and
knows the visit came over https. WebSocket connections (Odoo's live updates, `/websocket`) take the same path.

**The gateway service.** The gateway ports belong to the `sudoo-gateway` container (`sudoo.sh gateway`,
`instances/gateway_service.py`), not to the backend. It has no Docker socket, no `.env` and none of the panel's
data; it shares one folder with the backend, `<ODOO_ROOT>/gateway` (root only):

| File | Written by | What it is |
| :--- | :--- | :--- |
| `routes.json` | backend | Every instance's gateway and Odoo port and whether it is switched off, the address to listen on, the visitor-address header the exposure trusts, the gateway settings (also those changed in the panel), the names answered on ports 80 and 443 and, with `EXPOSURE=direct`, the panel's name, the server's own addresses and the web service's port; the production access rules (beta) and the key of the panel's passes. |
| `geo/` | backend | The country database of the access rules (`country.bin` and its manifest with a SHA-256, `country.json`), replaced atomically once a month (`instances/geoip.py`). |
| `passes/` | gateway and backend | One empty file per used pass link (named by a hash of its nonce, its time is the pass's expiry): a pass link works once, whichever worker process or the gateway gets it. A folder that cannot be used refuses every pass. |
| `visits.json` | gateway | The last visit of every instance; the backend takes newer ones into the instance state (automatic pause, daily backups). |
| `gateway.sock` | gateway | Control channel: `POST /sync` makes the gateway read `routes.json` and reconcile its listeners now, and answers with them, their errors and the requests counted since the last call (the backend adds them to the metrics); `GET /healthz` for the health check. |
| `panel.sock` | backend | `POST /wake/<name>`: the gateway asks the backend to start a paused instance. |

A Unix socket's path holds at most 107 bytes. When `<ODOO_ROOT>/gateway/gateway.sock` would be longer (a deep
ODOO_ROOT, as in a test run on one machine), both sockets go to `/tmp/sudoo-<hash of the gateway folder>/` (mode
`700`, refused when another user owns it), which the backend, the gateway service and its health check all derive the
same way. Containers each have their own `/tmp`, so keep ODOO_ROOT short where the two run in separate containers.

The backend (`instances/gateway_link.py`) runs one round every 2 seconds and at once when an instance is created or
deleted: write `routes.json` if it changed, `POST /sync`, read `visits.json`. While the backend is down, the gateway
keeps serving with the last `routes.json`, records visits and counts requests; a visitor of a **paused** instance
gets "Starting soon" (the page asks again every 4 seconds) until the backend is back and starts it. While the
gateway service does not answer, the backend serves the instances itself, exactly as in `embedded` mode: at once
when `gateway.sock` is missing (no service, or it stopped normally), after `GATEWAY_TAKEOVER_SECONDS` otherwise.
Both open the ports with `SO_REUSEPORT`, so a port is handed over without a moment where nobody listens. With
`GATEWAY_MODE=embedded` the backend writes `routes.json` with mode `embedded` and keeps the ports; a gateway service
that still runs then holds none.

When the instance is **paused**, the gateway notices that Odoo does not answer, starts the instance once, and
answers in the meantime:

![A visit to a paused instance](images/wake-sequence.svg)

Browsers get a small page that reloads itself; API clients get plain text. Both get HTTP `503` with
`Retry-After`, which API clients and webhook senders understand as "try again shortly".

Each Odoo database also receives its public address, so links that Odoo writes (in e-mails, the portal, payment
and webhook pages) are right:

| Odoo system parameter | Value | Why |
| :--- | :--- | :--- |
| `web.base.url` | the instance's current link | links in e-mails, portal, payments, webhooks |
| `web.base.url.freeze` | `True` | otherwise Odoo replaces it with the address an administrator signs in from |
| `report.url` | `http://localhost:8069` | PDF reports load their styles from Odoo itself, not through the public link |

When a link changes (after a restart), the monitor sees it within 15 seconds and updates `web.base.url`.

---

## 3. Life of an instance

![Life of an instance](images/lifecycle.svg)

| State | What runs |
| :--- | :--- |
| Running | Odoo, PostgreSQL (and its connector with `tunnel`) |
| Paused | nothing of its own, besides a connector with `tunnel` (a visit still reaches the gateway, which starts the rest) |
| Switched off | the same; the gateway answers "Switched off" and does not start anything |

Besides its files, each instance has a small record in the panel's storage (`core/state.py`, collection
`instance_state`):

| Field | Meaning |
| :--- | :--- |
| `last_visit` | The latest request through the gateway, or start; the automatic pause counts from it. |
| `used_since` | The first visit or start after the instance's last daily backup. Set by the gateway and by every start or restart, cleared when the daily backup starts. The daily backup loop backs up an instance only when `used_since` is earlier than the latest backup time. |
| `paused`, `switched_off` | Why the instance is stopped. |
| `branch_missing` | The branch no longer exists on GitHub. |

Visits are kept in memory and written at most every 30 seconds; the other fields are written at once.

### Jobs and their logs

A job (`core/jobs.py`) records what people see: its **steps** (each with when it started and, while it runs, a
**progress** line in plain words and a percentage when known: "Downloading Odoo 19.0: 2 of 5 parts" from the image
download, "Setting up the module sale" from Odoo's log while it installs or upgrades modules), its **notes**, its
**result** and, when it fails, **Why it failed** (`core/failure.py`): the step that failed, a plain-language reason
(`core/hints.py`; "Something went wrong in this step. The server's log has the details; your administrator can read
it." when nothing more specific applies) and the **error details**: only the lines that explain the failure, picked
by kind (repository access, git, Python requirements, tests, Odoo's errors with the tail of their traceback), at most
60, with addresses' passwords, tokens, the server's paths, IP addresses and container names removed. These go
through the API and the live event `job`.

The **technical log** (every command and everything it prints) is a server log. No endpoint, event, e-mail, alert or
download sends it to anyone, whatever their role. Each line goes to the backend's own log, prefixed with the job id
and the instance (`docker logs sudoo-panel`, `job 1a2b3c4d5e6f acme-dev: ...`), with `redact()` and the job's
masked secrets applied. The job also keeps it in memory, for the panel itself: the hints, the error details, a
build's Odoo warnings and test results. The instance's **Logs** tab shows Odoo's own log only (`odoo.log`).

**Backups and restores.** Jobs of kind `backup` take a `manual` backup (**Back up now**), a `daily` one (the daily
loop) or a `deletion` one (first step of a deletion). A backup starts only the database container of a paused
instance and stops it again afterwards. The `restore` job (permission `instances.restore`) saves a `before-restore`
backup, stops Odoo, drops and creates the database, loads `dump.sql` through `psql`, replaces the filestore through
a one-off container of the instance's Odoo image, sets `web.base.url` to the current link and starts Odoo. A
backup of another instance (checked against the Odoo series in its `manifest.json`) goes into the target's database
name and is neutralised and masked (the panel's SQL first, then `odoo neutralize` in a one-off container on Odoo 16+)
before Odoo starts. From before that data is there until it is harmless, `COPYING` in the instance's `.env` keeps
everything from starting it (`operations.another_instances_data`, `built_code.must_be_finished`). A
new instance can be created from one the same way instead of an empty database. The `rollback` job restores the
newest `before-restore` backup while it is younger than `ROLLBACK_HOURS`, after saving a `before-rollback` one (so it
never replaces its own snapshot); a background loop removes expired snapshots every five minutes when no job runs.

---

## 4. Creating an instance

![Creating an instance](images/create-flow.svg)

If any step fails, everything created so far (containers, volumes, connector with `tunnel`, folder) is removed, so the same name
can be used again. `addons_path` lists every folder of the repository that contains modules (including submodules
such as `oca/web`), then the Enterprise add-ons; it is recalculated on every start, restart and update.

---

## 5. Code from GitHub

![Code from GitHub](images/code-update.svg)

How git reaches GitHub is configured once for every git command the panel runs (`github.configure_git`):

| Repository | Way |
| :--- | :--- |
| has a deploy key on the server | SSH with that repository's key (`git_ssh.py` decrypts it for the length of the connection; git starts it for every connection, so it loads no settings: `configure_git` passes it the folders) |
| any other | HTTPS; when GitHub asks for credentials, git's credential helper (`git_credential.py`) hands it a read-only installation token of the panel's GitHub App installed on the repository's owner (`github_app.py`); public repositories need none |

Both `https://github.com/owner/repo` and `git@github.com:owner/repo` addresses, including those written in
`.gitmodules`, are mapped to that one way. See [Deploy keys](concepts/DEPLOY_KEYS.md) and
[Git submodules](concepts/GIT_SUBMODULES.md).

---

## 6. Design decisions

Each decision lists what was chosen, why, what it costs, and the alternatives that were considered.

### Docker with the official Odoo image
- **Chosen:** the official `odoo:<version>` and `postgres:16` images, unchanged.
- **Why:** nothing to build or maintain; every version behaves exactly as Odoo publishes it; a new Odoo version is a
  new tag; instances cannot affect the server's own software.
- **Cost:** Python libraries that custom modules need (`requirements.txt`) are not included: builds install them
  with `pip install --user` into the instance's own data volume (`instances/python_requirements.py`), one folder per
  set of requirements and Odoo image, used by Odoo through one `.pth` line in Python's user folder.
- **Considered:** a custom image per project (more to maintain, slower to start an instance); an image per instance
  built `FROM` the official one (every image reference is pinned by digest and checked for drift, updated by "Update
  Odoo", moved by upgrades and engine moves, and the Kubernetes engine would need a registry: a second image per
  instance would touch all of it); installing Odoo directly on the server (versions would conflict with each other).

### One Docker Compose project per instance
- **Chosen:** every instance has its own Odoo container, its own PostgreSQL container and its own volumes.
- **Why:** instances are fully independent: one can be restarted, paused, broken or deleted without touching the
  others, and deleting removes everything it had.
- **Cost:** each PostgreSQL uses some memory (about 50 to 100 MB), more than one shared database server would.
- **Engines:** the operations reach Docker through an engine (`src/sudoo/engines/`), the Docker engine being the
  default; a Kubernetes engine (beta) runs the same instance as one namespace instead
  ([Kubernetes engine](KUBERNETES_ENGINE.md)).
- **Considered:** one PostgreSQL for all instances (less memory, but one instance's problem or restore could affect
  the others, and deleting would need careful clean-up).

### Frameworks beside engines
- **Chosen:** what an instance runs is a second plugin axis next to where it runs. An engine (`sudoo.engines`) runs a
  set of services without knowing the application; a framework (`sudoo.frameworks`) describes the application without
  knowing the platform. Odoo is the first framework, stays in the panel's own package and keeps every name it uses.
  The design and its phases: [Frameworks](FRAMEWORKS.md).
- **Why:** most of the panel does not depend on Odoo, and with one axis every new application would need its own copy
  of each engine. Instances without a `FRAMEWORK` key are Odoo, so none has to be migrated.
- **Cost:** an interface between the two, and a long series of small changes to move Odoo's code behind it.
- **Considered:** a separate panel for each application (the neutral part would be maintained twice); conditions on
  the application inside the existing code (every feature would have to know every application); Odoo as a package of
  its own from the first day (two releases to keep in step before the interface is proven; it can still be split
  later); frameworks from other authors at once (such a plugin would run every command of every instance, and the
  interface needs a second real framework first).

### A gateway in front of every Odoo
- **Chosen:** visitors reach a small gateway, which forwards to Odoo. See [Gateway](concepts/GATEWAY.md).
- **Why:** a stopped Odoo cannot start itself, and Odoo does not know when it was last used. The gateway sees every
  request, so it records the last visit, starts a paused instance on the first request and shows clear pages
  ("Starting up", "Update in progress", "Switched off").
- **Cost:** the gateway must run for instances to be reachable; it restarts automatically with the server.
- **Considered:** nginx (cannot start a stopped container by itself); keeping every instance running (not enough memory).

### The gateway in its own container, waking through the backend
- **Chosen:** the gateways run in `sudoo-gateway`, without Docker access; to start a paused instance it asks the
  backend over a Unix socket (`panel.sock`). While the backend is down it shows "Starting soon" and asks again.
- **Why:** updating or restarting the backend no longer takes every instance offline, and the process that faces
  the internet holds no key to the server: the Docker socket is root on the host, so a gateway with it would be as
  powerful as the backend, which is exactly what the separation avoids. Running instances, and production instances
  (which never pause), do not need the backend at all; only waking a paused one waits for it.
- **Cost:** a paused instance cannot start while the backend is down; one more container (about 40 MB).
- **Considered:** the gateway starting the instance's two containers itself (needs the Docker socket, or a proxy
  that only allows `start` of `odoo-*` containers: still a way to Docker from the internet-facing process, and
  starting is not enough, since the backend first applies the instance's current configuration); a TCP port with a
  shared secret (a Unix socket in a root-only folder is unreachable from the network and the instances' containers,
  with nothing to leak).

### Public addresses through exposure plugins, the server's own ports by default
- **Chosen:** how the panel and the instances are reached is an exposure plugin. The default of new installations,
  `direct`, has the gateway answer ports 80 and 443 of the server for every name (the panel's name, managed names,
  custom domains), each with a certificate the panel gets and renews from an ACME authority (Let's Encrypt). The
  panel's own address is forwarded by the gateway to the web service on `127.0.0.1`, with the visitor's address in
  `X-Sudoo-Client-IP`. `proxy` fits servers behind the owner's reverse proxy; `tunnel` gives each destination a
  connector that connects out, for servers that accept no incoming connections. See
  [Public addresses](concepts/PUBLIC_ADDRESSES.md).
- **Why:** a server with a public address needs nothing in front of it: fixed addresses, https that ends on the
  server, nothing between the visitor and the server. The certificate code already served custom domains and
  managed names, so the panel's own name is one more name. Servers that cannot open ports still have the tunnel.
- **Cost:** ports 80 and 443 must be open; until the panel has a name it is served with its own certificate, which
  browsers warn about once. With `tunnel`, addresses change when a connector restarts.
- **Existing installations:** a `.env` without `EXPOSURE` keeps `tunnel`, the earlier default, and updates keep the
  value in `.env`, so no update changes how a running panel is reached.
- **Considered:** a separate reverse proxy container (Caddy or Traefik) in front (a second place that holds
  certificates and routes, kept in step with the panel's instances); SSH tunnels (every user, client and webhook
  sender would need SSH access); private networks such as Tailscale (every visitor would need the software).

### One link per instance
- **Chosen:** every instance has its own link and Odoo runs at its normal paths.
- **Why:** Odoo cannot run under a sub-path such as `/instance/sales/`. A shared address would need a cookie to remember
  the instance, which breaks API calls, webhooks, links in e-mails and having two instances open at the same time.
- **Cost:** one name per instance (a managed name or a custom domain, each with its certificate); with `tunnel`, one small connector per instance (about 30 MB of memory).

### One GitHub App per panel, deploy keys as the fallback
- **Chosen:** each panel registers its own private, read-only GitHub App through GitHub's App Manifest flow, and a
  super admin installs it on a personal account or organisations (all or selected repositories). The panel signs a
  short JWT with the app's private key, exchanges it for one-hour installation tokens, and hands them to git through
  a credential helper. Deploy keys (one SSH key per repository) stay for servers without an app. See
  [Administrator guide](ADMIN_GUIDE.md#15-the-github-app) and [Deploy keys](concepts/DEPLOY_KEYS.md).
- **Why:** an app belongs to no person (no personal token whose owner might leave), is read-only, covers every
  repository and submodule of an account in a few clicks, and brings one webhook for all of them, whose address the
  panel can update itself when the panel's public link changes. The manifest flow means no key or secret is ever copied by hand.
- **Cost:** a few minutes of setup per panel; the app is shown on GitHub under the account that created it.
- **Considered:** a personal access token (gives access to everything that person can see, expires, belongs to a
  person); deploy keys only (one key per private repository and submodule, a webhook per repository).

### Projects: one repository each, membership in the instance's own files
- **Chosen:** a project is one GitHub repository (as on Odoo.sh), kept as a document in the panel's storage
  (collection `projects`) with the stage chosen for each branch and the project's own options; an instance belongs
  to it through `PROJECT=<id>` in its `.env`. Existing instances join their repository's project when the panel
  starts (only that line is added: nothing restarts); plain Odoo, which has no repository, stays standalone. Branch
  stages decide how instances of the branch are made: development from a fresh database, staging from a neutralised
  copy of production, production from a fresh database with the production rules. Access to a project goes through
  one function (`projects/access.py`), today the panel-wide roles.
- **Why:** the instance's files stay the truth about the instance (a panel database restored from an older backup
  cannot move instances between projects); the project only adds what concerns several instances. One access check
  is the place where teams and per-project access attach later without touching the callers.
- **Cost:** listing a project's branches asks GitHub (`git ls-remote`, cached 30 seconds); staging copies of large
  production databases take time and disk while they are made.
- **Considered:** a project per instance group chosen by hand (no link to the repository, so pushes could not be
  routed); a "Plain Odoo" project for instances without a repository (branches that do not exist).

### Database upgrades run third-party upgraders in temporary containers
- **Chosen:** an upgrade to a newer Odoo version (`upgrades/`) is tested on a new staging instance of the target
  version before production is upgraded in place, like Odoo.sh. Enterprise databases go through Odoo S.A.'s upgrade
  service with Odoo's own upgrade script, which a temporary PostgreSQL-image container downloads and runs when the
  upgrade starts; Community databases go through OCA OpenUpgrade, whose sources a temporary container of the
  instance's target Odoo image downloads at a pinned commit. Production keeps a `before-upgrade` backup and the
  previous image, add-ons and commit, so a failure or a cancel puts everything back.
- **Why:** neither upgrader is bundled, copied or imported (OpenUpgrade and openupgradelib are AGPL-3.0; Odoo's
  script and service are Odoo S.A.'s, used under the customer's subscription); the panel only starts them and reads
  their results. Testing on a separate instance keeps production serving while people check the result.
- **Cost:** an upgrade needs Internet access from the server (GitHub and PyPI, or Odoo's platform), and disk for a
  backup and the dumps; Odoo's service needs the subscription code each time, so a push to the upgrade branch only
  re-runs the test automatically with OpenUpgrade.
- **Considered:** vendoring OpenUpgrade or Odoo's script in the image (licences, and pinned copies going stale);
  upgrading production without a test instance (no chance to look before users do).

### Update triggers as plugins: polling by default, webhooks where possible
- **Chosen:** what starts a code update is a list of trigger plugins (`UPDATE_TRIGGERS`). `polling` checks each
  branch every 2 minutes; `github-app` receives the panel's GitHub App events, `github-webhook` per-repository push
  events, both checked with GitHub's HMAC signature.
- **Why:** a webhook is immediate but needs a panel address that never changes; polling needs nothing from GitHub
  and nothing reachable from outside, so it works with links that change. Each server enables what fits it, or both.
- **Cost:** with polling only, an update starts up to 2 minutes after a push.

### An API for other systems: token and signature
- **Chosen:** `/api/v1`, authenticated by an API token (who calls; stored as a hash) and an HMAC-SHA256 signature
  over timestamp, nonce, method, path and body (the request is genuine, unchanged and new; the signing secret is
  stored encrypted). Read, instances (connected apps, least privilege) and write scopes; an optional signed
  `X-Sudoo-Acting-For` names the person a call is made for. The endpoints reuse the panel's own views.
- **Why:** a token alone can leak through logs and proxies; the signature means a leaked token is not enough, and
  the timestamp and nonce stop replays. Reusing the panel's views keeps one set of input checks, roles and audit.
- **Considered:** OAuth (an authorization server is more than a self-hosted panel needs); mutual TLS (hard to set up
  behind public-link services and proxies).

### A separate web app on top of the API
- **Chosen:** the browser part is its own service (`web/`, container `sudoo-web`): React with TypeScript, data
  through TanStack Query kept current by the live events, styles as SCSS design tokens, served by Caddy on the
  panel's port. The backend only answers `/api/v1`.
- **Why:** the front end can change, be restyled or be replaced without touching the backend; every page uses the
  same API as other systems; a modern, animated interface without giving up the strict Content-Security-Policy.
  Taking over the panel's port keeps the panel's public address: what is in front of it is not touched.
- **Considered:** the previous plain JavaScript pages served by Flask (no build step, but every page hand-built
  and hard to extend); server-rendered pages (every update a full round trip); Next.js (a Node server to run for
  pages that need none).

### One API for the web app and for other systems
- **Chosen:** the panel's web app calls the same `/api/v1` as other systems, with its session cookie and a CSRF
  token instead of a token and signature.
- **Why:** one set of endpoints, shapes and checks; whatever the web app can do, a script can do the same way, and
  a separate front end can be built on it without a private API.
- **Considered:** a private API for the web app (two APIs drift apart); API tokens in the browser (a token stored
  in a page can be stolen by any script on it; the HttpOnly session cookie cannot be read by scripts).

### Live events with Server-Sent Events
- **Chosen:** `GET /api/v1/events` streams every change as Server-Sent Events; the data of each event is the same
  document a `GET` returns. Recent events are kept so a reconnecting client receives only what it missed.
- **Why:** pages update the moment something happens, without asking every few seconds; one connection per tab
  instead of many requests. SSE is plain HTTP: it passes through public-link services and proxies, browsers
  reconnect by themselves, and it needs no library. The stream runs on the asyncio loop, so open tabs cost almost
  nothing.
- **Considered:** polling (slow to show changes, constant load); WebSockets (two-way, which the panel does not
  need, and more to proxy and secure); webhooks to the browser (a browser cannot receive them).
- **Who receives what:** each event is checked for the person it is sent to, at connection time and for every event
  after it (`web/v1/events.py`). A person a project is shut to gets no event about it, and a topic that has no rule is
  refused for them instead of allowed; a client account receives only the topics of its own projects.

### Metrics in memory, measured where the traffic passes
- **Chosen:** the monitor reads a continuous `docker stats` stream and samples every `METRICS_INTERVAL_SECONDS`
  (5 seconds); the gateway, which every visit already passes, counts
  requests, 5xx answers and the time to Odoo's first byte (in the gateway service, the backend collects the counts
  every 2 seconds). One hour of samples is kept in fixed-size rings and
  served in columns; each new sample is a live event.
- **Why:** no extra service, agent or database, and no work in Odoo; the figures that matter for a demo server (is it
  slow, is it failing, is it full) come from the two places that already see everything.
- **Considered:** Prometheus and Grafana (two more services and their memory on a small server; the panel's API
  can still be scraped); keeping history on disk (an hour is what the dashboard shows; a restart losing it is
  acceptable).

### SQLite for the panel's own data, behind a storage plugin
- **Chosen:** accounts, API tokens, the audit log, instance state and creation times in one SQLite file
  (`sudoo.db`), through the `sudoo.storage` plugin interface; JSON files of earlier versions are moved in once.
- **Why:** transactions (two changes to one account cannot overwrite each other), queries over the audit log, and
  still nothing to install or run: SQLite is part of Python and the data is a few megabytes.
- **Considered:** JSON files (no transactions, the whole file rewritten for every change); PostgreSQL for the
  panel (a server to run and back up for little data; possible later as a plugin).

### No Redis
- **Chosen:** caches stay in each process's memory; what several worker processes must agree on (sign-in limits,
  jobs, one-time codes, the live events handed to the process that serves them) is in the panel's SQLite storage
  and in flock files, on one server.
- **Why:** the panel runs on one server; SQLite and flock already give atomic changes across its processes and cost
  nothing to run. Redis earns its place only when several servers must share counters and events; the rate limiter
  and event bus are small interfaces, so a Redis plugin can be added then.

### Second factors as plugins, required for administrators
- **Chosen:** authenticator apps (TOTP) and e-mail codes from the operator's own mailbox, behind
  `sudoo.second_factors`; `REQUIRE_SECOND_FACTOR=admins` by default; the authenticator (`sudoo.auth`) is a plugin
  too, so a company directory can replace local passwords.
- **Why:** an administrator can delete every instance; a leaked password must not be enough. TOTP costs nothing and
  works offline; e-mail needs nothing on the phone. SMS costs money per message and is the weakest of the three,
  so it is left to a plugin. Recovery codes (`auth/recovery.py`) come with the app, so a lost phone does not need
  an administrator; they are kept as keyed hashes only, like the other secrets that never need to be read back.

### Sign-in e-mails only for a new device
- **Chosen:** a sign-in from a device the account has not used before is e-mailed to its owner (`SIGN_IN_EMAIL_WHEN`,
  `new_device` by default; `every` keeps the earlier behaviour). A device is the browser's own random cookie plus the
  browser family and system; the panel keeps only a keyed digest of those per account, at most `SIGN_IN_KNOWN_DEVICES`
  (`auth/devices.py`). The first device of an account is recorded without an e-mail. People (My account) and account
  administrators (Accounts) can list and forget devices; each is audit-logged.
- **Why:** fewer alert e-mails: a sign-in from a device the owner already uses needs no message. The e-mail never
  blocks a sign-in; it only tells the owner.
- **Cost:** clearing cookies, a private window or another browser counts as a new device, so those sign-ins are
  e-mailed. Details: [Security](SECURITY.md#second-factors).

### E-mail texts as data, not templates
- **Chosen:** every e-mail is listed in `mail/catalog.py` with its built-in subject, title and text in a small plain
  format (placeholders, bold, lists, notes, buttons; `mail/textformat.py`); changes made on the E-mail templates page
  are stored in the panel's storage and checked against the e-mail's placeholders. Only the frame
  (`templates/layout.html`) is a Jinja template, and it is code, not something edited in the browser.
- **Why:** a template language run on text typed in a browser is a way to run code on the server (template
  injection). A fixed list of placeholders, escaped values and no logic keep every e-mail safe to edit, and an update
  can still change the built-in texts without overwriting someone's changes.

### Limits on requests and creations
- **Chosen:** requests per minute per user, token or address (sliding window, IETF `RateLimit` headers); instance
  limits per server and per user and a waiting time between creations, all changeable on the Settings page.
- **Why:** a script in a loop, a stolen token or a careless user must not be able to fill the server's memory with
  instances or keep the panel busy.

### Every setting in the website, `.env` as the base
- **Chosen:** `.env` gives the defaults; super admins change almost every setting on the **Settings** page,
  including the e-mail account; the changes are validated by the same model and kept in `settings.json` on top of
  `.env`, secrets encrypted with the vault key. Settings that choose a plugin apply after **Restart the panel**, which
  stops only the backend for a few seconds. Folders, ports, the exposure and the storage stay in `.env`, because the
  web container and Docker read them too.
- **Why:** running the panel should not need a shell on the server; `.env` stays the single description of how the
  server is set up, and **Use .env** always brings back its value.

### No default accounts: a first-run page with a setup code
- **Chosen:** the installer creates no account. It prints a one-time setup code; whoever opens the panel with it
  creates the first account (a super admin) with their own name, e-mail, phone and password.
- **Why:** default accounts with printed passwords are copied into chats and never changed. The code makes sure the
  person with access to the server, not whoever finds the new public link first, owns the panel.

### Roles as sets of permissions
- **Chosen:** five roles (super admin, administrator, maintainer, developer, viewer), each a set of fourteen named
  permissions; every endpoint and action checks a permission. The web app shows only what the role allows, and the
  backend checks again on every request.
- **Why:** teams differ: some let developers create instances, others only let them follow branches. A new role is
  a new set, without touching the checks.

### One command to install
- **Chosen:** one file per release, `sudoo-install.sh`, checks the server, installs what is missing after asking,
  and starts prebuilt, signed images pinned by digest; it prints the address and the setup code. The images are built
  by GitHub Actions for amd64 and arm64, so servers never build or download the source code.
- **Why:** the person installing a demo server is often not a system administrator. Everything else, including
  e-mail, happens in the website.

### A lifetime per instance, and a backup before every deletion
- **Chosen:** each instance is deleted a set number of days after its creation (30 by default) unless it is set to
  "keep"; the setting is chosen when creating it and can be changed later. Every deletion first writes a backup in
  Odoo's own format; if the backup fails, nothing is deleted.
- **Why:** instances are made for a purpose (a demo, a test, a review) and are easily forgotten; on a small server
  forgotten instances fill the disk. Counting from creation is predictable: the date is shown on the page. The backup
  means an automatic deletion can always be undone, with the tool every Odoo user already knows (Restore Database).
- **Cost:** backups are kept until someone deletes them, so they use disk space.
- **Considered:** deleting after a period without visits (an instance used once a month would disappear
  unexpectedly); pg_dump's custom format (smaller, but cannot be restored from Odoo's database manager).

### Daily backups of used instances, restored in place
- **Chosen:** once a day, at `DAILY_BACKUP_TIME` in `TIMEZONE`, each instance used since its last daily backup is
  backed up, and the new daily backup replaces the previous one. A restore puts a backup back into the same
  instance (or another instance of the same Odoo series, neutralised), after saving the current state as a
  `before-restore` backup that is offered as Rollback for `ROLLBACK_HOURS`.
- **Why:** people change data in an instance and want yesterday's state back with one click, without Odoo's database
  manager or the master password. Backing up only used instances keeps the nightly work and the disk use to what
  changed: an instance nobody opened still has its last daily backup. Keeping one daily and one before-restore
  backup per instance bounds the disk use; the before-restore backup makes a wrong restore undoable.
- **Cost:** only one day back: an older state is only available from a backup taken by hand. The backup runs while
  Odoo runs, so a change made during those seconds may or may not be in it.
- **Considered:** backing up every instance every night (much more disk and work for idle instances); keeping
  several days of daily backups (more disk on small servers; can be added as a setting later); restoring into a new
  instance next to the old one (two links and twice the memory for what is usually an undo).

### Upgrading only the modules that changed
- **Chosen:** after new code arrives, the panel compares the old and new commits (repository and submodules) and runs
  `odoo -u` only for modules whose files changed.
- **Why:** much faster and less risky than upgrading every module.

### Pausing after 6 hours without visits
- **Chosen:** on by default for new instances (`AUTO_PAUSE`), after `IDLE_HOURS`; both can be changed on the
  Settings page, and each instance has its own switch.
- **Why:** a server with 3 GB of memory runs about two instances at once. Paused instances use none and start
  again on the next visit in a few seconds.

### Hashing panel passwords, encrypting other secrets
- **Chosen:** panel passwords are hashed with scrypt and a pepper; deploy keys and Odoo master passwords are
  encrypted with AES-256-GCM; Odoo receives only a hash of its master password. See
  [Passwords and encryption](concepts/PASSWORDS_AND_ENCRYPTION.md).
- **Why:** a password only has to be checked, so it should never be readable, not even by the panel; a deploy key has to be used,
  so it must be readable by the panel, but only by the panel. Keeping the key (`vault.key`) apart from the data means
  a copy of the data alone reveals nothing.
- **Cost:** `vault.key` must be backed up on its own. Losing it means recreating deploy keys and resetting panel
  passwords.
- **Not encrypted:** each instance's database password. The database is reachable only from that instance's Odoo
  container, on a private Docker network, and both must read it at every start; encrypting it would add moving parts
  without protecting anything an attacker could reach.

### One place that checks all input
- **Chosen:** every value received from a browser or API client goes through `web/validation.py`: type, length,
  allowed characters and pattern (allow-list), with a clear message when refused.
- **Why:** reviewing input rules is easy when there is one file to read, and nothing is "cleaned up" silently. See
  [Web attacks](concepts/WEB_ATTACKS.md).

### Plugins for everything that differs between servers
- **Chosen:** how instances are reached (`EXPOSURE`) and where Enterprise add-ons come from (`ENTERPRISE_SOURCE`)
  are plugins, found through Python entry points and created once with the settings. See [Plugins](PLUGINS.md).
- **Why:** servers differ: one has a public address, another sits behind a proxy or accepts no incoming connection; one team keeps
  Enterprise in folders, another in git. Building one way in would force it on everyone. Entry points are the
  standard Python mechanism (pytest, Flask, Sphinx), so a plugin can live in its own package without changing the
  panel.
- **Cost:** two small interfaces to keep stable.
- **Considered:** if/else on a setting inside the core (every new option touches the core); a framework for
  dependency injection (more machinery than two interfaces need).

### Layered settings with locks
- **Chosen:** a value that the server, a project and a branch can each set (Open Odoo's default user and its
  production confirmation, `instances/open_odoo.py`) is resolved by one helper, `layered.py`: `resolve(levels, locks,
  order)` walks the levels from the server down and answers what applies, the level it comes from (shown as
  "Set on this project", "From the server setting", "Required by the server setting"), the bound a lock sets for the
  level below (`floor`, `locked_by`) and the levels whose own value a lock overrides (`ignored`). An empty value
  inherits. Without a lock the higher value is only the lower level's default; a lock with a strictness `order` lets a
  lower level choose only the same or a stricter value (`permitted()` refuses the weaker one when it is written), and a
  lock without an order fixes the value. Each level's own value is stored where that level lives (the server's settings,
  the project's document, the branch's entry in it).
- **Why:** "admin-configurable with a default" settings keep appearing on several levels, and each one written by hand
  answered the same questions (what wins, who locked it, may this level choose that) slightly differently. One helper
  gives the same rules, the same source words in the web app and one exhaustive test (`tests/test_layered.py`).
- **Using it for a new setting:** give the server's setting a value, keep the project's and branch's own values as
  `None` when unset, call `resolve` with the levels in order and, for a security choice, the order from the weakest
  to the strictest; check writes with `permitted(value, resolve(levels_above).floor, order)`; show `source` and
  `locked_by` in the card.

### Typed settings, locked dependencies, enforced checks
- **Chosen:** settings in one typed class (pydantic-settings); dependencies locked with uv (`uv.lock`); black, ruff,
  mypy and the tests run on every commit (pre-commit) and on every pull request (CI).
- **Why:** a wrong setting is named at start-up (it takes its default, and the administrators see which) instead
  of failing later; every installation
  gets the same library versions; style and type mistakes are caught before review.
- **Considered:** the operating system's Python packages (versions differ between servers); pip with requirements
  files (no lock of indirect dependencies).

### Staying up when something fails
- **Chosen:** nothing that fails inside the panel takes it down (`core/resilience.py`, `plugin_guard.py`). Each
  plugin load and each call into a plugin from outside the panel is guarded, with the group's built-in default as
  the fallback and an automatic switch-off after repeated failures; each start-up step is guarded; each background
  loop runs under a supervisor that starts it again with a growing pause; one handler answers any exception in a
  request with a clean error and a request id; the web app has an error screen instead of a blank page; settings
  with wrong values take their defaults. What went wrong is listed for the administrators (banner,
  `GET /api/v1/health`) and `/healthz` says `degraded`. Docker restarts the process if it ever exits.
- **Why:** one faulty plugin, an unreachable dependency at boot or a bug in one loop used to stop the panel or a
  whole feature; the people who can fix it need the panel up to see what is wrong.
- **Considered:** restarting the process on any error (loses the in-memory state and loops on a persistent fault);
  failing hard on a wrong setting (safe, but leaves nobody a way in).

### Small, current dependencies
- **Chosen:** Python with Flask (API) and aiohttp (gateway and live events, for streaming); SQLite from Python's
  standard library; in the browser React, TanStack Query, Chart.js and lucide icons, all on their latest versions,
  pages loaded only when opened; Caddy as the only web server. Dependabot keeps them current.
- **Why:** few moving parts, nothing extra to run, and a first page that downloads about 130 KB of compressed code.

### A calm interface
- **Chosen:** graphite neutrals with Odoo's plum as the single accent; the platform's system font; translucent
  sidebar and top bar; motion only where it explains something (press feedback, origin-aware menus, sheets that
  leave the way they came, a quick fade out and in between pages); status shown only when it matters. Details in [Design](DESIGN.md).
- **Why:** people keep the panel open for hours; quiet chrome lets the instances and their figures read first, and
  motion that is fast and consistent makes the panel feel responsive rather than busy.

### Documentation inside the panel
- **Chosen:** the Markdown files of this repository are shown on the web app's **Help** pages, rendered by the
  backend with the same links and anchors as on GitHub.
- **Why:** one set of documents, always the version that is running, readable without access to GitHub.

### Odoo login admin / admin
- **Why:** instances are shown to clients and colleagues; a predictable login avoids looking up passwords.
- **Cost:** anyone with an instance's link can sign in as administrator. Do not keep real customer data in instances. Change
  `ODOO_ADMIN_PASSWORD` to use another password for new instances.

### Enterprise add-ons shared read-only
- **Chosen:** the add-ons of each version are stored once on the server (where, is decided by the add-on source plugin)
  and mounted read-only.
- **Why:** one copy per version on disk, no instance can change them, updating them updates every instance.

---

## 7. Conventions in the code

| Convention | Example |
| :--- | :--- |
| Every module starts with a docstring saying what it owns. | `vault.py`: "Encryption of the secrets the panel must be able to read back." |
| Type hints everywhere; formatting by black; lint by ruff; mypy in strict-enough mode (`disallow_untyped_defs`). | `def address(self, target: Target) -> str \| None:` |
| Commands are lists of arguments, never shell strings. | `["git", "clone", "-b", branch, "--", url, path]` |
| One way to do each thing; no silent fallbacks. | A repository with a key is fetched over SSH, every other one over HTTPS, nothing else. |
| Errors shown to people are sentences that say what to do. | "This branch name is not valid." rather than a stack trace; "Why it failed" shows the few lines that explain it, and the full technical log is in the server's log. |
| Long actions are jobs with named steps. | "Downloading the code from GitHub", "Starting Odoo" |
| The web app takes its look from tokens and talks to the backend only through `/api/v1`. | Colours, sizes and motion in `web/src/styles/_tokens.scss`; data through `web/src/api/queries.ts`. |
| Every permission check names a permission. | `@require("instances.create")`, `refuse_unless("instances.delete", ...)` |
| Where an instance runs goes through its engine, never straight to Docker. | `engines.of(name).up(job, name, "db")`, `engines.of(name).exec_cmd(name, "db", "psql", ...)` ([Kubernetes engine](KUBERNETES_ENGINE.md#2-the-engine-layer)) |

The full file list is in the [Components](#components) section below.

---

## Technologies and what they bring

| Technology | What it does here | What it brings |
| :--- | :--- | :--- |
| **Docker Engine** | Runs every Odoo, every PostgreSQL, the panel and the connectors as containers. | Instances are isolated from each other and from the server: one can break or be deleted without touching the others. See [Docker](concepts/DOCKER.md). |
| **Docker Compose** | Describes each instance (Odoo + PostgreSQL + volumes) as one project. | One command starts, stops or removes a whole instance, and deleting leaves nothing behind. |
| **Official Odoo images** (`odoo:<version>`) | The Odoo program itself. | Nothing to build or maintain; every version behaves exactly as Odoo publishes it; new versions appear in the panel by themselves (`ODOO_VERSIONS=auto`). |
| **PostgreSQL 16** | The database of each instance. | Odoo's own database; one per instance, so instances never share data. |
| **Exposure plugins** (`direct` for new installations; `proxy`, `tunnel`) | Give the panel and every instance a public https address. | Direct serves fixed addresses with certificates from Let's Encrypt on the server's own ports 80 and 443; proxy fits behind an existing reverse proxy; tunnel works without any open port. See [Public addresses](concepts/PUBLIC_ADDRESSES.md). |
| **Python 3.12+** with type hints | The panel's language. | Same language as Odoo, so every Odoo developer can read and fix it; type hints checked by mypy catch mistakes before they run. |
| **uv** | Installs the dependencies, from a lock file. | Fast, and every installation (servers, CI, developers) gets exactly the same versions. |
| **pydantic-settings** | Reads and checks the settings. | Every setting typed and documented in one class; a wrong value is named at start-up and takes its default. |
| **Entry-point plugins** | How instances are reached, where Enterprise comes from, what starts updates. | Nothing is forced: each server chooses, and new options are added as plugins without changing the panel. See [Plugins](PLUGINS.md). |
| **Flask** | The panel's pages and JSON API. | Small, well known, signed session cookies built in. |
| **Gunicorn** | Serves the Flask app. | Production web server; threads let long actions run without blocking the page. |
| **aiohttp** | The gateway in front of every instance. | Streams large files and keeps thousands of WebSocket connections (Odoo's live updates) open with little memory. See [Gateway](concepts/GATEWAY.md). |
| **cryptography** (AES-256-GCM) | Encrypts the secrets the panel must read back (deploy keys, Odoo master passwords). | Audited library; encryption that also detects any change to the stored value. See [Passwords and encryption](concepts/PASSWORDS_AND_ENCRYPTION.md). |
| **scrypt** (Python standard library) | Hashes panel passwords. | Slow and memory-hungry on purpose, so stolen hashes are very expensive to guess. |
| **Git and SSH deploy keys** | Fetch code; read-only access to one repository per key. | No personal account or token whose owner might leave; each key can be revoked on its own. See [Git submodules](concepts/GIT_SUBMODULES.md). |
| **React 19 + TypeScript + Vite** | The web app (`web/`), a separate service on top of the API. | Typed end to end; pages load only when opened; fast rebuilds; any front-end developer can work on it. |
| **TanStack Query + Server-Sent Events** | Data in the web app, kept current by the live event stream. | Pages update the moment something happens, with no polling; data is cached between pages. |
| **SCSS design tokens** | Every colour, size, material and motion defined once (`web/src/styles/_tokens.scss`), light and dark themes; the system font, translucent chrome and purposeful motion ([Design](DESIGN.md)). | Restyling Sudoo.sh is one file; the accent colour follows `BRAND_COLOR`. |
| **Chart.js** | The live charts: an hour of figures, updated in place as each sample arrives. | Smooth, accessible canvas charts in a small, tree-shaken bundle. |
| **Caddy** | Serves the web app and forwards `/api` to the backend (container `sudoo-web`). | One small binary, compression, strict security headers, no configuration beyond one file. |
| **SQLite** | The panel's own data (accounts, tokens, audit log). | Transactions and queries without a database server. |
| **Python-Markdown** | Shows this documentation inside the panel. | One set of Markdown files, read on GitHub and in the panel. |
| **Alpine Linux** (`python:3.15-alpine`) | The panel's container. | Small image; the Docker command line is copied in from the official Docker image. |
| **black, ruff, mypy, pre-commit** | Formatting, lint, type checks on every commit and in CI. | One style, mistakes caught before review, enforced for everyone. |

Why each of these was chosen over the alternatives is explained in [Architecture: design decisions](ARCHITECTURE.md#6-design-decisions).

## Components

```
sudoo.sh/
├── README.md, LICENSE.md, CHANGELOG.md, CONTRIBUTING.md, SECURITY.md
├── pyproject.toml, uv.lock        # dependencies (locked with uv), plugins, tool settings
├── Dockerfile, compose.yaml       # the backend image (sudoo-panel, with docs/ inside) and the web app (sudoo-web)
├── .github/workflows/             # CI; images.yml builds, signs and publishes the images (release.yml, edge from main)
├── web/                           # the web app: React + TypeScript + Vite, served by Caddy
│   ├── src/api/                   #   typed calls to /api/v1, query hooks, the live event stream
│   ├── src/styles/                #   SCSS: _tokens.scss (colours, sizes, motion), components, layout, pages
│   ├── src/components/            #   frame (Shell), UI pieces, charts
│   ├── src/pages/                 #   one file per page, loaded when first opened
│   └── Caddyfile, Dockerfile      #   serves the app; forwards /api, /hooks, /docs and the live events
├── .env.example                   # every setting, documented (full list: docs/CONFIGURATION.md)
├── .pre-commit-config.yaml        # black, ruff, mypy, shellcheck, ... on every commit and in CI
├── docs/                          # documentation, also shown in the panel (Help); images/ and diagrams/build.py
├── tests/                         # pytest
├── examples/                      # panel_api_client.py: a dependency-free client for the panel's API
└── src/sudoo/
    ├── config.py                  # every setting, typed (pydantic-settings)
    ├── plugins.py                 # finds and loads plugins (entry points)
    ├── cli.py                     # the sudoo command: accounts, links, config, serve
    ├── accounts.py                # accounts, profiles, password hashing, first-run setup, sign-in throttling
    ├── roles.py                   # the five roles and their permissions
    ├── storage/                   # PLUGIN TYPE: where the panel keeps its data (sqlite), migrations
    ├── auth/                      # PLUGIN TYPES: authenticators (local) and second factors (totp, email)
    ├── mail/                      # PLUGIN TYPE: mailers (smtp, none); HTML e-mail templates
    ├── limits/                    # PLUGIN TYPE: rate limiters (memory); instance quotas
    ├── background.py              # monitor, auto-pause, auto-delete, daily backups, GitHub polling, gateway, exposure
    ├── core/                      # infrastructure, no Odoo knowledge
    │   ├── shell.py, jobs.py      #   commands without a shell; background actions, one per instance at a time
    │   ├── state.py, audit.py     #   last visit / paused / switched off; audit log
    │   ├── vault.py, hints.py     #   AES-256-GCM encryption; plain-language error explanations
    ├── instances/                 # the life of an instance
    │   ├── store.py               #   folders, .env files, names, ports
    │   ├── odoo.py                #   compose file, odoo.conf, database parameters, versions
    │   ├── operations.py          #   create, delete, back up, restore, restart, pause, updates, submodules
    │   ├── backups.py             #   Odoo-format backups, kinds, daily schedule, restore
    │   ├── gateway.py, status_pages.py, monitor.py
    ├── mailcatcher/               # the mail catcher (container sudoo-mail): SMTP server, mailboxes, panel side
    ├── repos/                     # git and GitHub: the GitHub App, deploy keys, access checks, connecting a repository step by step (connecting.py), git helpers
    ├── exposure/                  # PLUGIN TYPE: how instances are reached
    │   ├── base.py                #   the interface
    │   ├── direct.py              #   direct (ports 80 and 443, the default of new installations)
    │   ├── proxy.py               #   proxy (behind your own reverse proxy)
    │   ├── cloudflare.py          #   tunnel (earlier name cloudflare-quick)
    │   └── ports.py               #   host-ports (earlier option)
    ├── triggers/                  # PLUGIN TYPE: what starts a code update
    │   ├── base.py                #   the interface
    │   ├── polling.py             #   polling
    │   ├── github_app.py          #   github-app
    │   ├── github_webhook.py      #   github-webhook
    │   ├── push_messages.py       #   Instant updates: each repository's own webhook and secret
    │   └── arrivals.py            #   whose push messages arrive, and how often such a repository is read
    ├── api_tokens.py              # API tokens: hashed tokens, encrypted signing secrets, signature checks
    ├── addons/                    # PLUGIN TYPE: where Enterprise add-ons come from
    │   ├── base.py                #   the interface
    │   ├── folder.py              #   folder
    │   └── git.py                 #   git
    └── web/                       # Flask app: security, sign-in, validation, the API (v1/), documentation
```

### Rules of the layout

| Rule | Why |
| :--- | :--- |
| One module per responsibility, each with a docstring that says what it owns. | Anyone can find where a behaviour lives from the file name. |
| Anything that differs between servers is a plugin or a setting, never a fixed choice. | Each server picks what fits it; the core stays the same. |
| `web/` only receives requests, checks them and calls the other modules. | The work (operations, git, Docker) can be tested and reused without HTTP. |
| Every external command is a list of arguments, run without a shell (`core/shell.py`, `core/jobs.py`). | User input can never be interpreted as a command. |
| Every value from outside goes through `web/validation.py`. | One place to read and review all input rules. |
| Type hints everywhere, checked by mypy; formatting by black (Python) and Prettier (`web/`, `npm run format`); lint by ruff. | Mistakes are caught before review, and the code reads the same everywhere. |
| No inline scripts in the browser code, and the web app talks to the backend only through `/api/v1`. | Allows the strict Content-Security-Policy; the front end can be replaced without touching the backend. |
