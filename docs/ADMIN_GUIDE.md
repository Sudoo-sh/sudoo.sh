# Administrator Guide

**Audience:** the person responsible for the server and the panel.
**Covers:** installing, updating, rolling back and uninstalling, the first account, settings, e-mail, links, files and services, Enterprise
add-ons, backups, daily backups and restores, the command line, checks and troubleshooting, the GitHub App, custom
domains and certificates, off-site copies of backups.
**You need:** SSH access to the server as root (or with `sudo`).

---

## Contents

1. [The server](#1-the-server)
2. [Installing](#2-installing)
3. [The first account](#3-the-first-account)
4. [Updating, rolling back, uninstalling](#4-updating-rolling-back-uninstalling)
5. [Settings](#5-settings)
6. [E-mail](#6-e-mail)
7. [Public addresses](#7-public-addresses)
8. [Services, files and folders on the server](#8-services-files-and-folders-on-the-server)
9. [Odoo Enterprise add-ons](#9-odoo-enterprise-add-ons)
10. [Backups](#10-backups)
11. [Accounts from the command line](#11-accounts-from-the-command-line)
12. [Checking that everything works](#12-checking-that-everything-works)
13. [Troubleshooting](#13-troubleshooting)
14. [Changing how the server is reached](#14-changing-how-the-server-is-reached)
15. [The GitHub App](#15-the-github-app)
16. [Alerts](#16-alerts)
17. [E-mail templates](#17-e-mail-templates)
18. [Sign-in e-mails, recovery codes and passkeys](#18-sign-in-e-mails-recovery-codes-and-passkeys)
19. [Custom domains and certificates](#19-custom-domains-and-certificates)
20. [Off-site copies](#20-off-site-copies)
21. [Web shell](#21-web-shell)
22. [The licence agreement](#22-the-licence-agreement)
23. [Mail catcher](#23-mail-catcher)
24. [Projects and branches](#24-projects-and-branches)
25. [Database upgrades](#25-database-upgrades)
26. [Support access](#26-support-access)
27. [Servers](#27-servers)
28. [Code profiler](#28-code-profiler)
29. [Audit log](#29-audit-log)
30. [Client portal](#30-client-portal)
31. [Production access rules (beta)](#31-production-access-rules-beta)
32. [Maintenance windows](#32-maintenance-windows)
33. [Kubernetes engine (beta)](#33-kubernetes-engine-beta)
34. [AI explanation of failed builds (optional)](#34-ai-explanation-of-failed-builds-optional)
35. [Products](#35-products)
36. [Starter data](#36-starter-data)
37. [Selling](#37-selling)
38. [Code checks](#38-code-checks)
39. [Customise the interface](#39-customise-the-interface)
40. [Recovery checks, handoff and costs](#40-recovery-checks-handoff-and-costs)
41. [Plugin settings and MCP](#41-plugin-settings-and-mcp)
42. [Ask AI](#42-ask-ai)
43. [ERPNext instances](#43-erpnext-instances)

---

## 1. The server

| Need | Why |
| :--- | :--- |
| Ubuntu 22.04+ or Debian 12+ (others may work, with a warning), amd64 or arm64, booted with systemd | Every part runs on Docker ([Docker](concepts/DOCKER.md)), built for both architectures. |
| 2 CPU cores, 2 GB of memory or more (4 GB recommended); about 0.7 to 1.5 GB per running instance | Odoo and PostgreSQL. Paused instances use none; [how many instances a server runs](#how-many-instances-can-my-server-run). |
| 20 GB of free disk on `/opt` and on Docker's folder (`/var/lib/docker`) | Odoo downloads (about 1.5 GB per version), databases, attachments, backups. |
| Docker Engine 24+ with the Compose v2 plugin (the installer installs them after asking) | The panel and every instance are Compose projects. |
| Outgoing HTTPS to github.com, ghcr.io and registry-1.docker.io (443); GitHub SSH (22) for private repositories | Releases and code, the Sudoo.sh and Odoo downloads. |
| **Incoming TCP 80 and 443** (the default, `EXPOSURE=direct`) | The server answers the panel's and the instances' addresses itself, with certificates from Let's Encrypt; the certificate authority checks port 80 ([Public addresses](concepts/PUBLIC_ADDRESSES.md)). Nothing else on the server may use these ports. Plus SSH for administration. |
| Or: behind your own reverse proxy (`proxy`) | The proxy handles https and forwards to the panel's and the gateways' local ports; no port of the server is opened to the internet. |
| Or: no incoming port at all (`tunnel`) | For a server that cannot accept connections: public access goes through connections the server opens itself, which needs outgoing TCP and UDP 7844. Addresses change when a connector restarts. |

The installer checks all of this before it changes anything. To only check (changes nothing):

```bash
curl -fsSL https://github.com/Sudoo-sh/sudoo.sh/releases/latest/download/sudoo-install.sh | sudo bash -s -- check
```

Each line is marked ✓ (fine), ! (a warning) or ✗ (must be fixed), and every problem has a `Fix:` line;
[section 13](#installer-checks) lists them all.

### How many instances can my server run?

Memory decides. A running instance (Odoo and its database) keeps its memory while it runs; when the server runs
short, it starts swapping or stops processes, and every instance on it slows down at once. A busy processor only
makes instances take turns. Paused and switched-off instances use no memory and no processor, only disk.

The panel works the number out from what it measures (the dashboard shows it on the **Running** card, and
`GET /api/v1/server/capacity` returns it, see the [Panel API](PANEL_API.md#9-metrics)):

1. **The server's memory**, minus a **reserve** for the operating system, the engine and the file cache: 1 GB plus 10 %
   of the memory, added together (`CAPACITY_RESERVE_MB`, `CAPACITY_RESERVE_PERCENT`).
2. Minus **the panel itself**: its backend, its web service and the Cloudflare connectors, at the most they used
   in the last hour. The dashboard shows it on the **Panel** card, now and at its highest; usually 150 to 400 MB.
3. Divided by **the memory of one running instance**: the most each running instance used in the last hour,
   averaged over the instances. Until one has run for a few measurements, the panel counts 700 MB
   (`CAPACITY_INSTANCE_MEMORY_MB`), what a lightly used Odoo with its database takes. The API also gives the figure
   per Odoo version.
4. Rounded down. If the processor is the tighter limit (instances that keep it busy all the time), the lower
   number is used: instances may use together up to `CAPACITY_WARNING_PERCENT` (85 %) of it.

The result is how many instances can run **at the same time, comfortably**. You can have many more instances: the
ones nobody uses pause (Settings, **Pause after, hours without visits**) and start again when someone opens them.

| | 8 GB server | 16 GB server |
| :--- | ---: | ---: |
| Memory | 8,192 MB | 16,384 MB |
| Reserve (1 GB or 10 %, the larger) | 1,024 MB | 1,638 MB |
| The panel (an example) | 300 MB | 300 MB |
| Left for instances | 6,868 MB | 14,446 MB |
| Instances at once, nothing measured yet (700 MB each) | **9** | **20** |
| Instances at once, measured 1.1 GB each (busier instances) | **6** | **12** |

**Disk.** Paused instances keep their database and files. The **Disk** card says how many more instances of the
average size fit on the free disk (for example 120 GB free and 1.5 GB per instance: about 80 more). Backups and the
Odoo downloads (about 1.5 GB per version) take disk too.

**Warnings.** When as many instances run as the server takes comfortably, **New instance** and **Start** say so:
"This server can run about 9 instances at once; 9 are running. Starting another may slow every instance." They do
not stop you. The dashboard warns when the server's memory use reaches `CAPACITY_WARNING_PERCENT` (85 %), or when
more instances run than the estimate. To refuse creating and starting instances beyond a number, set
`MAX_RUNNING_INSTANCES` (Settings, **Instances** tab, **Capacity**). A visitor opening a paused instance starts it only
when both limits allow one more (the person's is the one of whoever created the instance); otherwise the visitor sees
a "Not starting right now" page that refreshes by itself, and the instance starts when there is room or someone
starts it from the panel (starting it by hand is refused the same way).
A job that starts or stops an instance (creating, waking, restarting, updating, restoring, applying resources, a
repair, an automatic update or rollback, maintenance) holds the instance's running slot while it runs and until the
monitor has read the instance after the job ended, whether the job worked or failed. The holds are kept in the panel's
storage, so a restart does not forget them and a second panel process on the same host counts them; the check and the
hold happen under one lock shared by those processes. A start that cannot be recorded within
`SLOT_STORE_WAIT_SECONDS` is refused (503), never started unrecorded. A hold of a process that died is ended when
another process finds its lock free, and is released by the next reading of the instance. Starts nobody waits on
(maintenance, automatic updates, repairs, the automatic upgrade rollback) are skipped at the limit, written to the audit
log, and tried again at their next pass. Not covered: panel processes on different hosts sharing one database, and
instances no job started that a cluster does not report. A check that cannot read the record of what runs refuses
the start (the same 503), never counts from the panel's own memory. With a storage plugin that has no bounded write
(`bounded_change`) every such start is refused until the storage is changed. A hold whose owner's lock file is missing
or cannot be tried stays counted and is only said so in the unsettled note. A restart does not end it (a new process
gets a new owner id and never recreates the old file); there is no operator step for it yet. A "running"
reading published by a panel process that has stopped keeps counting until a live one publishes a newer reading.
The limits are judged twice: before the start, and again inside the write that records its hold, on the shared record
alone (the holds in it and the readings published into it, not this process's own memory), so two starts that both saw
room cannot both pass. The count is limited to those published readings and holds: an instance started by
something other than the panel is seen only after a monitor read of it is published, and a monitor that is dead or
stuck in another process leaves its last reading in place. While this process cannot publish a reading, new
non-production starts are refused with 503, as a temporary fault and not as a limit (production is not), until a publication works. A queued start that is refused
this way keeps its place in the line. Production instances count in that total but are never refused. To limit one person, set
`MAX_RUNNING_NON_PRODUCTION_PER_USER` (the non-production instances they created that run or start at once; 0: no
limit), or give one person another number on their page in **Accounts** (0 there: no limit for them). Both limits are
off by default, are checked in the API, and are changed in the audit log like every setting.

**Capacity queue.** With `CAPACITY_QUEUE` on, a creation or a start that one of these two limits would refuse waits in
line instead and starts by itself, in queue order, when there is room (checked every few seconds). The line is kept
in storage, so a restart keeps it. If the person at the front is at their own limit, the next one that fits starts. A
person leaves the line with `DELETE /capacity-queue/<id>`; `capacity.manage` (administrators) sees everyone's requests,
cancels any and moves one to the front. Production is never queued, and a memory or disk refusal is not a capacity wait. Known limit: an item is taken out of
the line just before its job is created, so a process crash in that moment loses the item (the person asks again); a
restart otherwise keeps the line, and it does not promise to start each item exactly once across a crash.

An instance the panel creates by itself (for a new branch, or a pull-request preview) counts against one person's
limit, and always against the panel-wide limit. That person is the panel account linked to the GitHub account that
GitHub's signed webhook names as the sender, when that account can reach the project; otherwise the person who
created the project; otherwise nobody (only the panel-wide limit applies). Names and e-mail addresses typed in a
commit are never used for this. The audit entry and the refusal text say whose limit was used.

The figures cover the last hour and start again when the panel restarts, so right after a restart the panel counts
the default until it has measured again.

### Resources and priority

**No limits by default.** An instance has no processor or memory cap and Odoo runs with its own defaults
(threaded mode, no `workers`). It may use the whole server when nothing else needs it.

**Production first under load.** Each instance's Odoo and database server carry its stage's weights:

| | Production | Staging | Development |
| :--- | ---: | ---: | ---: |
| Processor weight (`cpu_shares`; the engine's default is 1024) | 4096 | 2048 | 1024 |
| Memory reservation, Odoo / database (`mem_reservation`) | 1 GB / 512 MB | none | none |
| Out-of-memory score (`oom_score_adj`) | 0 | 300 | 600 |

What each one does:

1. **Processor weight.** When the processor is fully busy, the kernel shares it in proportion to the weights: a
   production instance gets four times the share of a development one, twice that of a staging one. A heavy import
   on a development branch then slows the development branch, not the client's live system.
2. **Memory reservation.** A soft limit: when the server runs short of memory, the kernel takes memory back from
   processes above their reservation first, so production keeps up to its reservation longest. It reserves
   nothing in advance and caps nothing.
3. **Out-of-memory score.** When memory runs out completely, the kernel stops the process with the highest score
   first: development first, then staging, production last. What was stopped starts again by itself. The panel
   never switches the out-of-memory killer off (`-1000` is refused).

Be honest with yourself about what this does: **the weights only act under contention.** On a quiet server they
change nothing. They do not make a slow instance faster, they do not stop a production instance from using all the
memory itself, and they cannot help if the server simply has too little memory: then add memory, pause instances,
or set limits.

The weights are settings (**Settings**, **Resources**, or `PRIORITY_*` in `.env`, see
[Configuration](CONFIGURATION.md#resources-and-priority)). An instance gets its stage's weights when it next starts;
after moving an instance to another stage, its **Settings** tab says when a restart is needed.

**Limits, when you want them.** On **Settings**, **Resources**, each stage has default limits, all off: Odoo
workers and cron workers, memory per worker (`limit_memory_soft`, `limit_memory_hard`), time per request
(`limit_time_cpu`, `limit_time_real`: the HTTP timeout), the scheduled actions timeout (`limit_time_real_cron`),
the database's connections (PostgreSQL `max_connections`, from which the panel shares out Odoo's `db_maxconn`
between its processes), and the processor and memory of Odoo and of the database server. They stay off, so
existing instances do not change until someone sets a value. Each layer below overrides the one before:

1. the stage's default (administrators, **Settings**, **Resources**);
2. the project's value for that stage (project **Settings**, **Resources**, permission `projects.resources`);
3. the branch's own value (the branch's **Branch settings** tab, the same permission);
4. the instance's own value (administrators, permission `instances.resources`, its **Settings** tab, **Resources**).

Project owners stay within the **maxima** (the last column of the table, `RESOURCES_MAX_*`): a higher value is
refused, and one set before a maximum was lowered is lowered to it. Administrators' stage defaults and an instance's
own limits are not bound by them, except the workers (`RESOURCES_MAX_ODOO_WORKERS` binds an instance's own too). The permission `projects.resources` belongs to administrators and super admins by
default, and to a project's **admin** level in its access settings.

**Computed limits.** With workers set anywhere (a stage default, a project, a branch or one instance) and no Odoo limit set anywhere,
Odoo gets limits computed from them (`RESOURCES_COMPUTED_LIMITS`): memory `RESOURCES_BASE_MEMORY_MB` + (workers + cron workers) ×
memory per worker before recycling, and max(1, workers) cores. With 2 workers, 1 cron worker and 640 MB per
worker that is 2.4 GB and 2 cores. A value typed anywhere wins. Before this change, workers set as a stage default
or for one instance got no computed limit (a layer-name mismatch in the code); they now do, so applying such an
instance again gives its Odoo a memory cap and a core limit.

**The reservation check.** Every instance counts on the server with, for its Odoo and its database server, the memory limit, else
its stage's memory reservation; an Odoo with workers and no memory limit counts at least `RESOURCES_BASE_MEMORY_MB` + (workers + cron threads) × the hard memory limit per worker (Odoo's 2560 MB when unset); staging and development count `CAPACITY_OVERCOMMIT` of it (half by default, they
pause when unused), production fully. A change of resources that raises this total above the memory the server can
spare for instances (see Capacity above) is refused with the figures; lowering is always allowed. The project's
**Resources** section shows the line "This server: 9.1 GB of 14 GB reserved after this change" while you type, and
an instance's **Resources** section checks its values the same way as you type. A new instance whose memory would take
the total above what the server can spare is refused the same way (nothing is refused before the first measurement).
`RESOURCES_RESERVATION_CHECK=false` turns both refusals off. The default refuses: a server whose reservations pass its
memory slows every instance down or has Odoo stopped by the kernel, so going past it should be a choice.

An instance's own workers are bound by `RESOURCES_MAX_ODOO_WORKERS` (8 by default), the maximum project owners have.
Memory reads in `m`, `mb`, `mib`, `g`, `gb` or `gib`, in any case (`2GB` is kept as `2g`).

The pages show what applies, where it comes from, and warn (without refusing) when:

- the memory reserved by all instances is more than the server has, or than it can spare for instances;
- Odoo's memory limit looks too small for its workers;
- there are more workers than Odoo suggests for the processor (cores × 2 + 1).

**Apply** writes `odoo.conf` and the compose file and restarts Odoo (it is recreated when its limits
change; the data stays). On a production instance it asks for confirmation, takes a backup first, and puts the
previous limits back if Odoo does not answer with the new ones. A paused instance gets them when it next starts.

**Workers.** With workers, Odoo serves WebSockets (live chat, notifications) on a second port, its gevent server
(8072 inside the instance). The panel reserves it the first time (`ODOO_GEVENT_PORT` in the instance's `.env`),
publishes it on `127.0.0.1` only, and the gateway sends WebSocket traffic there, and the long-polling bus of Odoo 15
and earlier (`/longpolling/`) too. A rule of thumb: one worker for about six people using Odoo at the same time.

**Applying from a project.** Saving a stage of a project (or a branch) applies it at once to the instances it
changes: a job "Apply resources" each, as above (production: confirmation, backup, the previous values put back if
Odoo does not answer). An instance with a job running, or on a locked branch you may not change, keeps its
current limits and shows "Restart pending" until it next starts.

**Storage.** The monitor measures each running instance's database (`pg_database_size`) and files (its filestore)
every `STORAGE_MEASURE_MINUTES` (an hour) and keeps the result, so a paused instance still shows its size. Each
stage has a soft quota (`STORAGE_QUOTA_GB_*`: 20 GB production, 10 GB staging, 5 GB development): from
`STORAGE_WARNING_PERCENT` (80 %) an instance is shown as near its quota and an alert is sent, over it a second alert
(production: again every day). Nothing is refused or stopped. The sizes show on the instance's **Settings** tab and
on the project's **Settings**, **Resources** (production's database size first, as on Odoo.sh).

**Upgrading from 2.x.** `ODOO_MEMORY_LIMIT`, `ODOO_CPU_LIMIT`, `DB_MEMORY_LIMIT` and `DB_CPU_LIMIT` are no longer
read, so the 2 GB / 2 cores of the old template no longer cap anything. A value you had changed on the Settings page
becomes the default of every stage. Instances get the new rules at their next start or restart.

---

## 2. Installing

On a fresh server, one command does everything:

```bash
curl -fsSL https://github.com/Sudoo-sh/sudoo.sh/releases/latest/download/sudoo-install.sh | sudo bash
```

`sudoo-install.sh` is one file attached to every release; nothing else is downloaded except the release's own packages. To
read it before running it:

```bash
curl -fsSLO https://github.com/Sudoo-sh/sudoo.sh/releases/latest/download/sudoo-install.sh
curl -fsSLO https://github.com/Sudoo-sh/sudoo.sh/releases/latest/download/SHA256SUMS
sha256sum --check --ignore-missing SHA256SUMS      # must print: sudoo-install.sh: OK
less sudoo-install.sh
sudo bash sudoo-install.sh
```

With [cosign](https://docs.sigstore.dev/cosign/system_config/installation/), also check who built it: the release
workflow signs it ([Security](SECURITY.md#13-releases-and-signatures)).

What it does, in order:

0. **Asks you to accept the licence agreement**: it prints a short summary of the
   [Sudoo.sh Licence Agreement](https://sudoo.sh/legal/license) and the address of the exact version, and you type `accept`. Without a
   terminal it stops unless `--accept-licence` is given ([section 22](#the-installer)). Nothing is checked or
   installed before.
1. **Asks how people should reach this server** (a fresh installation only): **Direct** (pre-selected and
   recommended: the server answers on ports 80 and 443 itself), **Proxy** (your own reverse proxy or load balancer
   in front) or **Tunnel** (no open port). Before it accepts Direct it checks that ports 80 and 443 are free on the
   server, that the server has a public address of its own and that a host firewall (ufw, firewalld) lets them in
   (whether they are open from the internet cannot be seen from the server itself; the panel checks port 80 again
   before each certificate); it explains what it found and suggests Proxy or Tunnel when something is not right.
   Direct and Proxy then ask for the panel's name (`PANEL_DOMAIN`). The answer is written to `.env` as `EXPOSURE`;
   an update never asks again and never changes it.
   Then it **chooses the engine** that runs the instances ([The engine](#the-engine)): it checks whether
   Kubernetes can run here (the minimum), asks three short questions when it can, recommends an engine with the
   reason, and asks which one, with **Docker** pre-selected. The choice is written to `.env` as `ENGINE`.
2. **Checks the server** (read only): root, operating system, architecture, systemd, processor, memory, disk, clock,
   the panel's ports, the tools it needs, internet access (port 7844 only for a tunnel), Docker. When a check fails it
   stops, with the fix, before changing anything.
3. **Installs what is missing, after asking**: curl, openssl, ca-certificates, Docker Engine (from Docker's
   repository, or the distribution's packages when Docker has none for this release), the Compose and buildx
   plugins, starting Docker. Each question is answered **[y]es**, **[n]o** or **[a]ll** (yes to every later question).
   Without a terminal it stops and prints the command to run again with `--yes` (also `--allow-all`).
4. **Downloads the images** `ghcr.io/sudoo-sh/sudoo-panel` and `ghcr.io/sudoo-sh/sudoo-web`, pinned by digest in the
   installer, and checks their signatures when `cosign` is installed ([Security](SECURITY.md#13-releases-and-signatures)).
5. **Writes the files**: `/opt/odoo/{manager,instances,enterprise,gateway,mail}` (root only), `/opt/odoo/manager/.env`
   from the release's settings template (values already there are kept), and `/opt/odoo/manager/compose.yaml`.
6. **Starts** `sudoo-panel`, `sudoo-gateway`, `sudoo-mail` and `sudoo-web` and waits until all are healthy.
7. Prints the panel's address and, on a new server, the **setup link** with its setup code (and a QR code of it
   when `qrencode` is installed), then a summary box ([section 3](#3-the-first-account)). Colours and spinners
   appear only on a terminal; `NO_COLOR` gives plain text.

It keeps a copy of itself as `/opt/odoo/manager/installer/sudoo-install.sh`, on the path as **`sudoo-install`**.

| Option | Meaning |
| :--- | :--- |
| `--version 3.21.2` | Install that release instead of the latest. `edge` follows `main` ([section 4](#following-main-edge)). |
| `--yes`, `--allow-all` | Answer yes to every question (for scripts). |
| `--accept-licence` | Accept the licence agreement without the prompt (for scripts). `--yes` does not accept it. |
| `--dry-run` | Show what would be done; change nothing. |
| `--docker-source official` or `distro` | Where a missing Docker comes from. |
| `--force` | Continue although a check failed (not recommended). |
| `--engine docker`, `kubernetes` or `auto` | The engine, without the question. Without a terminal and without this option, the engine is Docker. `auto` takes the recommendation; `--needs grow,separation,team` (or `none`) answers the three questions. |
| `--code XXXX-XXXX` | A one-time install code from your Sudoo.sh account: it pre-fills the link to the account, the company label, the version, the engine, the time zone and the language; the setup page shows them to check. The installer checks the hub's signature and takes nothing else. |
| `--exposure direct`, `proxy` or `tunnel` | How people reach the server, without the question (for scripts). Without a terminal and without this option, a fresh installation takes `direct`; a busy port 80 or 443 then fails the check before anything is changed. `--domain NAME` sets the panel's name (`PANEL_DOMAIN`). |

Settings you want from the start (another `PANEL_PORT`, `PANEL_DOMAIN=panel.example.com`, `EXPOSURE=proxy`...) can be
written to `/opt/odoo/manager/.env` before installing; the installer keeps them (an `EXPOSURE` there is not asked
again) and adds the rest.

#### Workers suggestion

The resources page shows a suggestion for an instance's workers and limits. It is a suggestion only: the panel never
applies it, changes no setting and restarts nothing; an admin copies the values into the fields with **Copy into the fields**, checks them and applies them. It uses the latest
server measurement and shows its inputs and the age of the measurement.

- **Room** = the server's memory, minus the reserve (1 GB plus 10% of that memory added together, the same as the capacity estimate: `CAPACITY_RESERVE_MB`, `CAPACITY_RESERVE_PERCENT`), minus the panel's own
  footprint, minus the memory the other instances already reserve (at their own weights), minus this instance's fixed
  part (its database server and the base memory of its Odoo). The footprint and the fixed part are
  taken off as well, so the suggestion is never larger than what the reservation check allows.
- **Workers** = the smaller of twice the processor cores and the room divided by the hard memory limit per worker,
  and at least 1 when the room allows one.
- **Per worker**: soft memory 2 GB and hard memory 2.5 GB. When the room is small, the hard limit is scaled down to
  the room and the soft limit to 0.8 of it, never below 640 MB soft and 768 MB hard; below that, no suggestion.
- **Cron threads**: 1, or 2 with 4 or more workers. **Time limits**: 600 s of processor time, 1200 s of real time.
- The suggestion has no stage weight: the instance's own reservation is not counted in the room. The suggested values
  are not applied. **Copy into the fields** only fills the form: nothing is sent, applied or restarted until an admin applies the form. The button shows only when applying the values would raise no warning.
- **No suggestion** when there is no measurement, when it is older than 15 minutes, or when the room is too small. A measurement dated in the future counts as no measurement.

#### Right-size advice

An instance's **Resources** card also says whether its limits fit what it was measured to use. It is advice only: the
panel changes nothing. **Review the change** opens the card's own question with the value filled in, and a person
confirms it. Only people who may change the instance's resources and see resource figures get it. The settings are
`RIGHT_SIZE_*` ([Configuration](CONFIGURATION.md#right-size-advice)); `RIGHT_SIZE_ADVICE` turns all of it off.

- **Based on peaks**, kept for Odoo and its database apart, one row an hour in `manager/metrics.db`. The chart's figures
  cannot serve: after two days they are hourly averages, and they count Odoo and its database together. Peaks are kept
  from the update that brought this on, so the first advice comes a week after it (two for production).
- **Too high**: the highest measurement, and the margin (25%, production 50%), rounded up to 256 MB or half a core, is
  still at least 30% below the limit.
- **Nearly reached**: Odoo's memory peak is at 90% of its limit, or the busiest whole five minutes are at 90% of a
  processor limit (short moments at a processor limit are ordinary). What the instance would use without the limit
  cannot be measured, so the value is the limit and the margin; look again some days after the change.
- **Never below** what Odoo needs (`RESOURCES_BASE_MEMORY_MB`, half of what its workers may take, the stage's memory
  reservation, the `RIGHT_SIZE_MIN_*` settings), and never above what the server has.
- **What it costs**: no measuring of its own (it uses the monitor's measurements) and about 110 KB on disk per instance
  with the default 30 days, beside the 210 KB of the chart's figures; older peaks are removed. The peaks are written
  apart from the chart's figures, so a failure there is logged and never stops those.
- **Until there are enough days** the card says from which date there can be advice.
- **No advice** before enough days with the same limits (any change of a limit starts them again), for an instance that
  sleeps or was off for more than a fifth of the time, is not running or is an unfinished copy, or while other limits
  wait for a restart. There is no advice yet for ERPNext instances, as their limits are settings of the stage, nor for
  instances on Kubernetes, where Odoo and its database are not measured apart; their **Settings** tab says so.
- **What it cannot know**: use shorter than the time between two measurements (`METRICS_INTERVAL_SECONDS`), and peaks
  rarer than the period, such as closing the year. Measured memory includes some files kept in memory that could be
  given back, so a memory limit can look fuller than it is. A database server fills the memory it is given that way,
  so more memory is never advised for it.

### Docker network defaults

The setup server check and **Settings > Servers** show whether Docker reports the built-in address pools or has
live restore turned off. Some Docker versions omit the address pools; the check then cannot tell whether they are
custom. It does not estimate a server's capacity or expose its address ranges.

When a job says the server has no room for more instance networks, use an installer that supports
`sudo sudoo-install docker defaults`. Run it on the Docker host and follow its maintenance instructions before
retrying. Changing the default pools does not resize existing networks. Plan a maintenance window for a Docker
restart; live restore does not guarantee uninterrupted operation under all configuration changes.

### The engine

The engine runs the instances: **Docker**, or **Kubernetes** (k3s, beta). Kubernetes makes it easier to grow to more
servers and isolates clients and teams more strongly; neither engine is high availability, which needs three servers
and replicated storage (a later phase).

The engine is chosen by need, not by the server's size. The figures are only a **minimum check** for Kubernetes:
k3s's own 2 cores and 2 GB of memory ([k3s requirements](https://docs.k3s.io/installation/requirements)) plus room
for Odoo (shown as *to be measured* until real measurements replace the placeholder), a server that is not a
container (LXC, OpenVZ...) and Ubuntu 22.04+ or Debian 12+. Then three questions decide:

- Will you add more servers later?
- Do you need stronger separation between clients or teams?
- Will one person or a team run it?

Docker is recommended unless the answers point to Kubernetes (more servers later, or stronger separation), with the
reason in one line, and **Docker stays pre-selected** while Kubernetes is beta. The installer only prepares a server
for Kubernetes (a hardened k3s, from the release's script); a release without that script keeps Docker and remembers
the choice (`ENGINE_WANTED=kubernetes`). Look and switch later on the server:

```bash
sudo sudoo-install engine              # the figures, whether Kubernetes can run, the engine in use
sudo sudoo-install engine kubernetes   # prepare k3s and switch (asks first)
sudo sudoo-install engine docker       # back to Docker
```

The setup page asks the same questions; when you choose another engine there than the one installed, it shows the
command to run on the server instead of doing it from the browser.

### Manual installation

Without the installer, on a server with Docker Engine 24+ and the Compose plugin:

```bash
sudo install -d -m 700 /opt/odoo /opt/odoo/manager /opt/odoo/instances /opt/odoo/enterprise /opt/odoo/gateway /opt/odoo/mail
cd /opt/odoo/manager
sudo curl -fsSLO https://github.com/Sudoo-sh/sudoo.sh/releases/latest/download/compose.yaml
sudo curl -fsSL -o .env https://github.com/Sudoo-sh/sudoo.sh/releases/latest/download/env.example
sudo chmod 600 .env compose.yaml          # edit .env now if needed (CONFIGURATION.md): EXPOSURE=direct is the
                                          # template's choice; set PANEL_DOMAIN, or EXPOSURE=proxy or tunnel
sudo docker compose pull
sudo docker compose up -d
sudo docker exec sudoo-panel sudoo.sh urls
sudo docker exec sudoo-panel sudoo.sh setup-code
```

The release's `compose.yaml` names both images by digest (`sudoo-panel`, `sudoo-gateway` and `sudoo-mail` run the
panel's image). `SHA256SUMS` of the same release covers `compose.yaml` and
`env.example`.

### From source

For developers, from a clone of the repository: the README's "From source" section builds the two images with
`docker compose build` and starts them with the same container names, folders and settings.

---

## 3. The first account

A new server has **no accounts and no default passwords**. The installer prints a setup link with a setup code, for
example:

```
Open the setup page to finish in your browser: ...

      https://203.0.113.10/setup#code=ABCD-EFGH-JKLM

Setup code (the link carries it; type it if you open the panel's address yourself):  ABCD-EFGH-JKLM
```

The code is in the part after `#`, which the browser never sends to a server; the page removes it from the address
bar at once. The **setup page** walks through eight steps, with the progress at the top, **Back** and **Next**:

1. **Welcome**: the setup code and the **licence agreement**: its summary, the full text and a link to the published
   version. Choose how you will use Sudoo.sh (**Personal projects**, **My company** or **Service provider**), tick
   **I have read and accept**, and for a company also **I accept it on behalf of my company, and I am authorised to
   bind it**, then **Accept and continue** ([section 22](#22-the-licence-agreement)).
2. **Server**: memory, processors, free disk, system, virtualisation and ports 80 and 443, measured now (**Check
   again** measures again), what the server will run (Odoo, ERPNext or both, as answered to the installer;
   [section 43](#43-erpnext-instances)), whether Kubernetes can run, the three questions and the engine ([The
   engine](#the-engine)). ERPNext runs on Docker only, so with ERPNext alone there is no engine to choose.
3. **Address**: Direct, Proxy or Tunnel ([section 7](#7-public-addresses)), and the panel's name: the server's
   address for now, your own name, or a sudoo.cloud name (with a linked account).
4. **E-mail** (optional): your mail server (SMTP), with **Send a test** before anything is saved ([section 6](#6-e-mail)).
5. **GitHub** (optional): whether to connect a GitHub App after the setup; GitHub's pages need you signed in, so the
   last step takes you there ([section 15](#15-the-github-app)).
6. **Account** (optional): link the panel to your Sudoo.sh account with a link code (an install code fills it in).
7. **Super admin**: first name, last name, e-mail (required), phone (optional) and a password twice (12 to 128
   characters, following the [password rules](USER_MANUAL.md#password-rules)), with what the confirm will do.
8. **Done**: a summary, the engine command when you chose another engine, **Restart the panel now** when the address
   changed, **Connect GitHub**, and **Open the panel**.

Each step is kept on the server as a draft (`/opt/odoo/manager/setup-draft.json`, the mail password encrypted), so
you can leave and come back, from another browser too, with the code. **Nothing is applied before the confirm** on
step 7, which creates the account and applies the choices together. The setup page needs no user name either. There is no user name field: the user name is made from the
e-mail address (`jane.doe@example.com` becomes `jane.doe`, then `-2`, `-3` when taken) and stays the
account's internal key. It creates the first account, a **Super admin**, and signs it in. Everyone signs in with
their e-mail address; the user name works too. The other accounts are then created on the **Accounts** page
([User manual](USER_MANUAL.md#9-accounts-and-roles)).

| Good to know | |
| :--- | :--- |
| Show the code again | `docker exec sudoo-panel sudoo.sh setup-code` |
| The code works once | After the first account exists, the setup page is gone and the command says the panel is already set up. |
| Wrong codes | 5 wrong codes within 15 minutes block the address they came from for 15 minutes. |
| Second factor | By default super admins and administrators must set up a second factor right after signing in. Without e-mail set up, only the authenticator app is offered, so set up e-mail first ([section 6](#6-e-mail)) if you want e-mail codes. |

Keep the setup code private until the first account exists: whoever uses it first becomes super admin.

---

## 4. Updating, rolling back, uninstalling

```bash
sudo sudoo-install update
```

(or, on a server without the `sudoo-install` command, the install command with `-s -- update`). It runs the checks,
downloads the latest release's installer and checks it against that release's `SHA256SUMS` and, when `cosign` is
installed, its signature by that release's workflow (a missing or failing signature stops the update), then:

1. backs up `/opt/odoo/manager` to `/opt/odoo/manager-backup-<date>.tgz`;
2. keeps the running version under a name, for a rollback;
3. adds the new settings to `.env` with their defaults (every value already set is kept) and writes the new
   `compose.yaml`. The one exception: an `ODOO_ADMIN_PASSWORD` still set to the well-known `admin` is replaced by a
   random value (the old `.env` is in the backup of step 1). New instances get the new password; existing instances
   keep theirs until it is changed in the panel, and a password set on the Settings page still applies;
4. recreates **only the panel's own services** (`sudoo-panel`, `sudoo-gateway`, `sudoo-mail` and `sudoo-web`; an
   update from a release without the gateway service or the mail catcher adds them), waits until they are healthy, and
   checks that every instance and connector still runs unchanged, with the same start time.

| Kept | Replaced or restarted |
| :--- | :--- |
| Instances, their databases, files and links | `sudoo-panel`, `sudoo-gateway`, `sudoo-mail` and `sudoo-web` (a few seconds) |
| The connectors (tunnel), so every public address stays the same, and `EXPOSURE` | `compose.yaml`; new settings in `.env` |
| Accounts, API tokens, audit log (`sudoo.db`), deploy keys, vault key, secret key | |
| Settings in `.env` and `settings.json` | |
| Caught e-mails (`/opt/odoo/mail`) | |

Running instances are not restarted. From version 3.0 on, the instances' gateway ports belong to their own service,
`sudoo-gateway`, so the instances keep answering while `sudoo-panel` is recreated; while `sudoo-gateway` itself is
recreated, the panel serves them ([section 8](#what-keeps-running-when-the-panel-is-down)). Read the release notes before updating to a new major version. A specific
version: `sudo sudoo-install update --version 1.2.0`.

Earlier versions wrote the value of a secret setting changed on the Settings page (mail password, webhook secret,
default Odoo admin password) into the audit log. The first start after updating replaces those values with
`(set)`. When administrators or `write` API tokens could read the audit log, change the mail password and the
webhook secret after updating.

### Rolling back

```bash
sudo sudoo-install update --rollback
```

Puts back the panel and `compose.yaml` of the version that ran before the last update (the `.env` stays). Running it
again switches forward. The backup of `/opt/odoo/manager` taken by the update is there if data must go back too.
Going back to a version without the mail catcher (or the gateway service) removes `sudoo-mail` (or `sudoo-gateway`);
the caught e-mails stay in `/opt/odoo/mail` and are shown again after the next update.

### Following main (edge)

Every commit on `main` that passes the checks publishes a build tagged `edge` and `sha-<commit>`. A test server can
follow them:

```bash
sudo sudoo-install update --version edge
```

The build is pinned to its digest at that moment, with the `compose.yaml` and `.env.example` of the same commit.
Later `sudo sudoo-install update` runs keep following `edge`; `--version 1.2.0` goes back to releases.

### Servers installed with the earlier install.sh

Servers installed by the earlier `get.sh` / `install.sh` (the panel built on the server, the kit in
`/opt/sudoo.sh-kit`) update with the same command. The services keep their names, `/opt/odoo` and `.env` stay, the
connectors and instances are not touched. The source files in `/opt/odoo/manager` and `/opt/sudoo.sh-kit` are removed
afterwards (they are in the backup), and the builds made on the server are kept for `update --rollback`.

### Updating by hand

For a [manual installation](#manual-installation): download the new release's `compose.yaml` into
`/opt/odoo/manager`, add the new keys of its `env.example` to `.env`, then
`sudo docker compose pull && sudo docker compose up -d` there (from a release without the mail catcher, first
`sudo install -d -m 700 /opt/odoo/mail`). `docker compose` only recreates `sudoo-panel`, `sudoo-gateway`, `sudoo-mail`
and `sudoo-web`; never use `--remove-orphans` or restart the connectors.

### Uninstalling

```bash
sudo sudoo-install uninstall
```

Removes `sudoo-panel`, `sudoo-gateway`, `sudoo-mail`, `sudoo-web`, their downloads, the tunnel connectors, if any (the public addresses stop working) and the
`sudoo-install` command, and stops the instances. `/opt/odoo` (settings, accounts, keys, backups, caught e-mails) and
the instances' databases and files are kept; installing again brings them back, with new links.

`sudo sudoo-install uninstall --purge` also deletes every instance with its volumes and all of `/opt/odoo`. It asks you
to type `DELETE` (`--yes` does not answer it). Docker stays installed.

---

## 5. Settings

Settings come from two places:

| Where | What |
| :--- | :--- |
| `/opt/odoo/manager/.env` (mode 600) | The base value of every setting, written by the installer. |
| `/opt/odoo/manager/settings.json` | The changes made on the panel's **Settings** page, applied on top of `.env`. Passwords in it are encrypted with the vault key. |

A super admin changes most settings in the browser (**Settings** in the sidebar, grouped in tabs: General, Instances,
Resources, Odoo, Backups, Sign-in and security, Addresses and domains, E-mail, Servers, Alerts, GitHub and updates,
Marketplace, Plan, Support access, Client portal, Maintenance, Selling, Advanced, About; [User manual](USER_MANUAL.md#12-settings)).
A tab can be linked directly, for example `/settings?tab=email`.
Every setting belongs to one of three classes:

| Class | Settings | How a change applies |
| :--- | :--- | :--- |
| **Now** | Almost everything: second factor requirement, session times, e-mail (including the mail password), limits, defaults for new instances, daily backups (`DAILY_BACKUPS`, `DAILY_BACKUP_TIME`, `TIMEZONE`), `SAFE_UPDATES`, Odoo versions and downloads, instance limits and `DRIFT_ACTION`, Enterprise paths, update checks, webhook secret, contact, accent colour, `METRICS_INTERVAL_SECONDS` and how long instance figures are kept (`METRICS_HISTORY_DAYS`, `METRICS_RAW_HOURS`, `METRICS_FIVE_MINUTE_HOURS`, `METRICS_WRITE_SECONDS`). | At once, when saved on the Settings page. Instance limits reach an instance when it next starts or restarts. |
| **Restart** | The settings that choose plugins: `MAILER`, `SECOND_FACTORS`, `UPDATE_TRIGGERS`, `ENTERPRISE_SOURCE`, `AUTH`, `RATE_LIMITER`. | After **Restart the panel** (Settings, Advanced, or the notice above the tabs while a restart waits). The restart stops only the backend for a few seconds and is refused while jobs run. |
| **.env only** | `ODOO_ROOT`, `DOCS_DIR`, `MEMORY_DIR`, `EXPOSURE`, `STORAGE`, `PUBLIC_HOST`, `PUBLIC_SCHEME`, all ports (`PANEL_PORT`, `API_PORT`, `EVENTS_PORT`, `GATEWAY_PORT_START`, `ODOO_PORT_START`, connector ports), `CONNECTOR_PREFIX`. | Edit `.env`, then `cd /opt/odoo/manager && docker compose up -d`. The Settings page lists them under **Advanced**, **Server**, read only. |

A value changed on the Settings page wins over `.env`. **Use .env** on that page removes the change and brings back
the `.env` value. Editing `.env` by hand therefore has no effect on a setting that was changed in the browser until
someone clicks **Use .env**.

Every setting, with its type, default and meaning, is in [Configuration](CONFIGURATION.md); the template with
comments is `.env.example`. To see what the panel is actually using, and which plugins are installed:

```bash
docker exec sudoo-panel sudoo.sh config
```

A wrong value in `.env` (for example `IDLE_HOURS=soon`) or an unknown plugin name does not stop the panel: the
setting takes its default (a plugin, its group's built-in one), and administrators see a banner naming it
([When something fails](#when-something-fails)); `docker logs sudoo-panel` names it too. The Settings page checks
every value before saving it.

While `ODOO_ADMIN_PASSWORD` is still the well-known `admin` (a setup made by hand; the installer sets a random
one), the panel warns in its log at start-up, shows admins a standing alert in the bell (with a link to the setting
for those who may change it) and shows the same notice on the Settings page. The alert goes away by itself once the
password is changed. Only that the password is the default is sent to the browser, never the password itself.

The two choices that shape a server are plugins ([Plugins](PLUGINS.md)):

| Setting | Options |
| :--- | :--- |
| `EXPOSURE` | `direct` (the default of new installations: the server answers on ports 80 and 443 with automatic certificates), `proxy` (behind your own reverse proxy), `tunnel` (no open port; addresses change when a connector restarts) or `cloudflare-tunnel` (no open port, stable addresses under your own domain on Cloudflare: `TUNNEL_TOKEN`, `TUNNEL_DOMAIN`; [section 7](#7-public-addresses)); the earlier `cloudflare-quick` (= `tunnel`) and `host-ports` still work ([section 14](#14-changing-how-the-server-is-reached)) |
| `ENTERPRISE_SOURCE` | `folder` (default), `git` (a branch per version) or `none` |

Per instance, the **Settings** tab of the instance's page changes the stage, automation and lifetime (stored as
`STAGE`, `AUTO_UPDATE`, `AUTO_UPGRADE`, `AUTO_PAUSE`, `DELETE_AFTER_DAYS` in the instance's `.env`).

### Language of the web app

The web app is in English and Arabic (right to left). `DEFAULT_LANGUAGE` (`en` or `ar`; **Settings, General**,
applies at once) is the language of every account that has not chosen one; each person can choose their own on
**My account** or with the switch at the bottom of the sidebar, and the choice is kept on the account, so it follows
them to every browser. Before signing in, the sign-in and setup pages use the browser's language (or a `sudoo_lang`
cookie, which the other Sudoo.sh sites set), and the default when the browser asks for neither. What the
server says itself (alerts, refusals, why something failed) is shown in Arabic where the panel knows the sentence; the
API, exports, signed webhooks and Odoo's logs stay in English.

E-mails follow the reader: the language of the account with that address, or `DEFAULT_LANGUAGE` when there is none
(alert addresses, a person who asks for access). An invitation is in the language of the person who sends it. Chat
channels (Slack, Discord, Teams, Telegram) follow `DEFAULT_LANGUAGE`. Only the support bundle, which goes to the support
team, is always in English.

### What the web app shows

A few settings in **Settings, General** change what people see (all apply at once;
[Configuration](CONFIGURATION.md#contact)):

| Setting | Default | What it does |
| :--- | :--- | :--- |
| `SHOW_RESOURCE_FIGURES` | on | Resource figures (processor, memory, requests, disk, response time, the server's charts) on the Overview and on project, branch and instance cards. Only administrators and super admins ever see them; off hides them from everyone. The API refuses them too. |
| `OVERVIEW_RECENT_ACTIVITY` | off | The last audit events at the bottom of the Overview, for those who may read the audit log. The Audit log page is not affected. |
| `ACCOUNT_PICTURES`, `ACCOUNT_PICTURE_MAX_KB`, `ACCOUNT_PICTURE_MIN_PX`, `ACCOUNT_PICTURE_MAX_PX` | on, 512, 64, 1024 | Profile pictures: each person sets their own (PNG, JPEG, WebP or an SVG without scripts or outside links; square, the size in KB and the pixels on a side as set here). Off: the panel shows, sends and accepts none, and the stored pictures stay. Administrators can remove someone's picture (`DELETE /api/v1/accounts/<name>/picture`, audit-logged) but never set it. |
| `PANEL_EFFECTS` | on | The extra interface effects (cards tilting, figures rolling, labels changing state, menus growing out of their button, a burst on a star). Off: the plain motion only. Reduced motion on a person's device always turns them off for that person. |
| `VISUAL_EFFECTS`, `VISUAL_EFFECTS_DEFAULT`, `VISUAL_EFFECTS_STRENGTH` | on, on, 100 | Visual effects such as snow or leaves: whether they are allowed, whether people who have not chosen see them, and their usual strength ([Visual effects](#visual-effects)). |
| `COLOUR_PLUGINS`, `COLOUR_PLUGINS_DEFAULT`, `COLOUR_PLUGINS_DARK`, `COLOUR_PLUGINS_LIGHT` | on, on, 100, 100 | Colour plugins: whether they are allowed, whether people who have not chosen see them, and their usual strength in dark and in light mode ([Colours](#colours)). |
| `PANEL_TEXT_SELECTION` | off | Off: the page's text cannot be selected, except code, addresses, tokens, form fields, logs and tables of names. It is a display choice only, not a protection. |
| `PANEL_CONTEXT_MENU` | on | A right click on a project, a branch, an instance, a backup or another row with actions opens those actions ([User manual, The right-click menu](USER_MANUAL.md#the-right-click-menu)). Off: the browser's own menu everywhere. |
| `PROJECT_PINS`, `PROJECT_TAGS_MAX`, `PROJECT_CARD_PEOPLE`, `PROJECT_HEALTH_DOT`, `PROJECT_QUICK_ACTIONS` | on, 8, 4, on, on | The star, the tags, the people, the health dot and the quick actions on project cards ([User manual, The Projects page](USER_MANUAL.md#the-projects-page)). |

### Visual effects

A visual effect decorates the whole panel for a season: snow that falls and settles on the cards, or autumn leaves. It
is a marketplace plugin that holds only a description (numbers and colours); the panel draws it. No effect is installed
or turned on by itself.

1. Open **Plugins**, **Visual effects**. Each effect has a small preview. Effects are in **Marketplace** as well.
2. Press **Turn on**, in either tab. The panel installs the effect and shows it at once, to everyone; nothing restarts.
   When you do not see it, its card says why: outside its dates, or effects turned off for you or by your device.
3. Under **Options**, choose whether it shows on its own dates or all year, and its strength in percent.

**Turn off** hides it at once. When several effects are on, the one turned on last shows. Only a super admin can turn
effects on or off; clients never see them.

Each person decides for themselves, too: the account menu has **Pause the visual effect** and **Turn off visual
effects**, and **My account**, **Visual effects** has the same choice (moving, still or off). A person whose device asks
for reduced motion gets the still version: settled snow and frost, nothing falling.

Some effects can be played with, such as Winter from version 1.1.0: the snow gets deeper while it snows (about 25
minutes from thin to deep), and people can brush it, roll and throw snowballs and build a snowman
([User manual](USER_MANUAL.md#visual-effects)). Links, buttons, fields, text, right clicks and scrolling keep working:
the snow takes a press only where there is snow and nothing else. To allow the effect but not the playing, turn off
**Playing with the snow** (`VISUAL_EFFECTS_PLAY`) in **Settings**, **General**; each person can also switch it off in
**My account**. `VISUAL_EFFECTS_MAX_SNOW`, `VISUAL_EFFECTS_MAX_BALLS` and `VISUAL_EFFECTS_MAX_GRAINS` limit how much
there is of it.

An effect never covers text, fields, buttons, charts, logs, menus or dialogs. Only a snowball in the air or in the hand
passes over the page for a moment. It stops while the browser tab is hidden
or a dialog is open, and draws less, then stops moving, on a computer that is too slow for it: when one frame takes longer
than `VISUAL_EFFECTS_FRAME_MS`, or the page gets fewer than `VISUAL_EFFECTS_MIN_FPS` frames a second. To allow no effects at
all, turn off **Visual effects** in **Settings**, **General**. All the limits are in
[CONFIGURATION](CONFIGURATION.md) (`VISUAL_EFFECTS_*`).

### Colours

A colour plugin gives the whole panel another colouring, made from its accent colour (`BRAND_COLOR`) or from one of its
own. It is a marketplace plugin that holds only a few numbers; the panel makes the colours and keeps text readable. None
is installed or turned on by itself.

1. Open **Plugins**, **Colours**. Each one has a small picture in dark and in light mode.
2. Press **Turn on**. Everyone sees it at once; nothing restarts.
3. Under **Options**, set how strong it is in dark and in light mode. 0 leaves the panel's own colours in that mode.

**Turn off** brings the panel's own colours back. One colour plugin shows at a time, the one turned on last, also together
with a visual effect. Only a super admin can turn one on or off; clients never see it. Each person can switch it off for
themselves in **My account**, **Colours**. The colours of states, logs, the web shell and charts keep their meaning.

### Instance passwords

`PROTECT_INSTANCE_CREDENTIALS` is on by default, for new and existing installations. An instance's Odoo admin
password is then shown only after the person confirms it is them with a second factor ("Confirm it's you": one check
covers every sensitive action for `CONFIRM_WINDOW_MINUTES`, 15 minutes by default, and a finished sign-in counts as the
check while `SIGN_IN_CONFIRMS` is on; being away for `CONFIRM_IDLE_MINUTES`, 5 by default, ends it early; people never
see a timer, they are simply asked again); only a super admin can read the master password, with a reason.
API tokens never read passwords. Changes to project access, teams and tokens that could give someone the passwords
need the same check. Every reading is in the audit log. An administrator can turn it off in Settings; the change itself
needs the same check ([Configuration](CONFIGURATION.md#odoo)).

### Open Odoo

**Open Odoo** signs people in to an instance's Odoo as a default user through the one-time Connect as link (it works
once, for one minute, and the activity log names who, the instance and the Odoo user). Who may use it does not change:
it needs `instances.connect` in the instance and passes the project's access rules. The settings are on the Settings
page under **Sign-in and security**, **Open Odoo**; changing them needs a super admin and "Confirm it's you":

| Setting | Default | What it decides |
| :--- | :--- | :--- |
| `OPEN_ODOO_DEFAULT_USER` | `admin` | The Odoo login Open Odoo signs in as. Projects and branches can name another one; when the user is missing, people choose one in Connect as |
| `OPEN_ODOO_CONFIRM_NON_PRODUCTION` | `false` | Whether development and staging ask for "Confirm it's you" too |
| `OPEN_PRODUCTION_CONFIRMATION` | `any_second_factor` | What production asks first: `any_second_factor`, `passkey_only` or `off` |
| `OPEN_PRODUCTION_CONFIRMATION_LOCKED` | `false` | Projects and branches may only choose the same or a stricter value |

The values are layered: the server's setting, then the project's **Open Odoo** card, then the branch's. Without a lock
the level above is only the default of the level below; with a lock, a lower level may choose only the same or a
stricter confirmation (`off` < `any_second_factor` < `passkey_only`), a weaker value is refused, and a weaker one
saved before the lock does not apply. A project can lock its own value for its branches. With `passkey_only`,
**Connect as** in production needs a passkey as well, so it is never the weaker way in. With
`PROTECT_INSTANCE_CREDENTIALS` on, Open Odoo is for people signed in with a password, never for API tokens, as Connect
as. Every change of these values and every link is in the activity log ([Configuration](CONFIGURATION.md#odoo)).

### Instance stages

Each instance is in a stage: `production`, `staging` or `development` (`STAGE` in its `.env`; an instance without
it, such as one created before stages existed, is `development` and behaves exactly as before). What the stage
changes for users is in the [User manual](USER_MANUAL.md#stages-production-staging-and-development); for the server:

| | Development | Staging | Production |
| :--- | :--- | :--- | :--- |
| Automatic pause (`IDLE_HOURS`) | when the instance's switch is on | when the instance's switch is on | never |
| Automatic deletion | after its lifetime (`DELETE_AFTER_DAYS` offered) | after its lifetime (`STAGING_DELETE_AFTER_DAYS` offered) | never; a lifetime is refused |
| Daily backup | `DAILY_BACKUPS`, when used | `DAILY_BACKUPS` and `STAGING_DAILY_BACKUPS`, when used | every day, used or not, whatever `DAILY_BACKUPS` says |
| Backup before an update, rollback when it fails | `SAFE_UPDATES` | `SAFE_UPDATES` | always |
| New code automatically, for new instances | `AUTO_UPDATE` | `AUTO_UPDATE` | `PRODUCTION_AUTO_UPDATE` (off by default) |

`MAX_PRODUCTION_INSTANCES` (1 by default; 0: no limit) caps the instances in production at the same time, those
being created as production included: creating one more, or moving one more into production, is refused. Every
setting above is on the Settings page (**Instances**, **Stages**; `STAGING_DAILY_BACKUPS` under **Backups**) and
in [Configuration](CONFIGURATION.md#stages). Changes of stage are in the audit log ("instance stage changed").

Plan the disk for production: its daily backup is taken every day, but each instance keeps only its latest daily
backup, so it needs room for about one more copy of its database and files (with the keep policy on, see
[Backups](#10-backups), room for as many copies as it keeps).

---

## 6. E-mail

The panel sends e-mail for sign-in codes, sign-in notices, alerts, plugin notices and test messages. Without e-mail
the panel works, but the **E-mail code** second factor is not offered and nothing else is sent. Their texts can be
changed on the [E-mail templates](#17-e-mail-templates) page. E-mails use a shared HTML layout with a plain-text part. A code
stands alone on its line, large, and can be selected with one tap; it is not in the subject. Mail programs that recognise
codes, such as Gmail's apps, add their own **Copy code** button.

### Gmail, step by step

1. On the Google account that will send the e-mails, turn on **2-Step Verification** (myaccount.google.com,
   Security). Google offers app passwords only with it.
2. Open **myaccount.google.com/apppasswords**, create an app password named `Sudoo.sh` and copy the 16 letters
   Google shows once.
3. In the panel, as a super admin, open **Settings, E-mail** and fill in:

   | Field | Value |
   | :--- | :--- |
   | Mail server | `smtp.gmail.com` |
   | Port | `587` |
   | Encryption | STARTTLS |
   | User name | the Gmail address |
   | Password | the app password (not the account's normal password) |
   | Sender | `Sudoo.sh <your.address@gmail.com>` |

4. Click **Save**, then **Send a test** and enter an address. The test e-mail should arrive within a minute (look in
   the spam folder too).

The same in `/opt/odoo/manager/.env` instead of the browser:

```
MAILER=smtp
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_SECURITY=starttls
SMTP_USERNAME=your.address@gmail.com
SMTP_PASSWORD=the16letterapppassword
MAIL_FROM=Sudoo.sh <your.address@gmail.com>
```

Apply and test:

```bash
cd /opt/odoo/manager && docker compose up -d
docker exec sudoo-panel sudoo.sh test-email you@example.com
```

Gmail sends from the signed-in address (or an alias added under Gmail's **Send mail as**), at most about 500
messages a day for a personal account. Other mail servers are described in
[Configuration: Gmail](CONFIGURATION.md#gmail) and the sections after it.

---

## 7. Public addresses

The panel and every instance have their own public https address. How they get it is `EXPOSURE`
([Public addresses](concepts/PUBLIC_ADDRESSES.md)):

| `EXPOSURE` | The panel | An instance |
| :--- | :--- | :--- |
| `direct` (default of new installations) | `https://<PANEL_DOMAIN>`, else the server's public name, else its managed name from Sudoo.sh (`panel.<company>.<base>`, a linked panel), else `https://<server address>` with the panel's own certificate (browsers warn once) | its primary custom domain, else its managed name (`<branch>.<stage>.<company>.<base>`), else `https://<server address>:<gateway port>` |
| `proxy` | `https://<PANEL_DOMAIN or PUBLIC_HOST>`, served by your proxy | its custom domain, else `https://<PUBLIC_HOST>:<gateway port>` |
| `tunnel` | `https://<words>.trycloudflare.com` | the same, one per instance |
| `cloudflare-tunnel` | `https://panel.<TUNNEL_DOMAIN>` | `https://<branch>-<project>.<TUNNEL_DOMAIN>`; stable, one connector for the server, no open port ([setup](concepts/PUBLIC_ADDRESSES.md#5b-cloudflare-tunnel-with-your-own-domain-exposurecloudflare-tunnel)) |

**Renaming a production address (`cloudflare-tunnel`):** a project's **Settings** has **Production address**
(`PROJECT_ADDRESS_RENAME`, on). The new name is checked before anything is saved: one label, free, its DNS resolves
(amber when not where the panel's name does), it reaches this server's gateway and that instance
(`/.well-known/sudoo-address-check`, served for ten minutes while it is checked) over https with a valid certificate.
The earlier name then answers with a redirect (308) for `OLD_ADDRESS_REDIRECT_DAYS` (30; 0: none) and is not given to
another instance meanwhile; the instance's `web.base.url` is updated by a job. The chosen name stays when the branch
changes. The other exposures give addresses the panel cannot choose, so the card only says so.

**Firewall with `direct`:** open TCP 80 and 443 to the internet (at the hosting provider too). The certificate
authority checks port 80; everything else is https on 443. Open the gateway ports (from `GATEWAY_PORT_START`, 8069)
only if instances without a name must be reachable. With `proxy`, open nothing: only the proxy reaches the local
ports. With `tunnel`, allow outgoing TCP and UDP 7844.

**Setting the panel's name with `direct`:** create an A (and AAAA) record for a name such as `panel.example.com`
pointing at the server, set **Panel's name** (`PANEL_DOMAIN`) on **Settings, Addresses and domains**, and the panel
gets its certificate within a minute or two (the page shows its state). Until then, and without a name, it answers
on the server's address with its own certificate. A panel linked to a Sudoo.sh account needs no name of its own:
it gets one from Sudoo.sh ([The panel's own managed name](#the-panels-own-managed-name)).

**With `tunnel`, addresses change when the server restarts, or when a connector restarts.** The panel
always shows the current ones and tells every Odoo its new address within about 15 seconds (so links inside Odoo,
such as those in e-mails, follow). The GitHub App's webhook address follows too, within two minutes
([section 15](#15-the-github-app)). Addresses shared earlier, and webhook addresses registered at other services
(such as a per-repository `github-webhook`), must be updated by hand. Direct and proxy addresses do not change.

**Moving from the quick tunnel to your own domain (guided switch).** On a server that uses `tunnel`, **Settings,
Addresses and domains** shows **Move to your own domain**. **Start** works once the tunnel token (`TUNNEL_TOKEN`) and
the base domain (`TUNNEL_DOMAIN`) are saved. It has three steps, and no instance is stopped, restarted or recreated by any of them:

1. **Start.** The new connector (`sudoo-connector-server`) starts next to the old quick-tunnel connectors and every
   instance gets its new name. The screen shows the old and the new address of the panel and of each instance side
   by side. The old addresses keep working.
2. **Check.** Open the new addresses. Add the two public hostnames in Cloudflare first if you have not
   ([setup](concepts/PUBLIC_ADDRESSES.md#5b-cloudflare-tunnel-with-your-own-domain-exposurecloudflare-tunnel)).
   **Cancel** stops the new connector and frees the names; the old connectors were never touched.
3. **Confirm.** Saves `EXPOSURE=cloudflare-tunnel` (it applies when the panel restarts) and removes the old
   connectors. Restart the panel afterwards (the Settings page offers the restart). Going back later means setting
   `EXPOSURE=tunnel` again; new quick-tunnel addresses are then random again.

Updating Sudoo.sh never changes `EXPOSURE` and does not touch the connectors, so the addresses stay the
same through an update.

To see the current addresses on the server:

```bash
docker exec sudoo-panel sudoo.sh urls
```

Administrators can also reach the panel without its public address, through SSH (9000 is the default `PANEL_PORT`):

```bash
ssh -N -L 9000:localhost:9000 <user>@<server>
```

then open `http://localhost:9000`.

---


## 8. Services, files and folders on the server

### Services

| Service | What it is |
| :--- | :--- |
| `sudoo-web` | The web app (React, served by Caddy) on `PANEL_PORT` (9000). Forwards `/api`, `/hooks` and `/docs` to the backend and `/api/v1/events` to the live events. |
| `sudoo-panel` | The backend: the API on `127.0.0.1:API_PORT` (9002), live events on `127.0.0.1:EVENTS_PORT` (9001), the monitor and the jobs; it starts, stops and changes the instances through the engine. |
| `sudoo-gateway` | The gateways in front of the instances: every instance's `GATEWAY_PORT`, where its connector points. Same program as `sudoo-panel`, without access to the engine or the panel's data ([Gateway](concepts/GATEWAY.md#5-where-it-runs-its-own-container)). |
| `sudoo-mail` | The mail catcher: the e-mail of staging and development instances ends here, never at real addresses ([Mail catcher](#23-mail-catcher)). Same program as `sudoo-panel`, without access to the engine, `.env` or a published port. |
| `sudoo-connector-panel` | The panel's Cloudflare connector. |
| `sudoo-connector-<name>` | One connector per instance. |
| `odoo-<name>-odoo-1`, `odoo-<name>-db-1` | The instance's Odoo and PostgreSQL. |
| volumes `odoo-<name>_db-data`, `odoo-<name>_odoo-data` | The instance's database and its attachments (filestore). |

Do not restart or recreate the connectors by hand: their links would change.

### Files and folders

```
/opt/odoo/                                   root only
├── manager/
│   ├── .env                                 settings (mode 600)
│   ├── compose.yaml                         sudoo-panel, sudoo-gateway, sudoo-mail and sudoo-web, versions pinned (written by
│   │                                        the installer)
│   ├── installer/                           sudoo-install.sh (the sudoo-install command), the running and the
│   │                                        previous version (release, previous-release)
│   ├── settings.json                        settings changed on the Settings page, on top of .env;
│   │                                        passwords in it are ENCRYPTED
│   ├── sudoo.db                             SQLite: accounts (password HASHES), second factors, API tokens,
│   │                                        audit log, instance state, creation times (mode 600)
│   ├── metrics.db                           SQLite: instance figures for the longer chart ranges (mode 600;
│   │                                        can be deleted, see "Instance figures on disk")
│   ├── vault.key                            encrypts stored secrets, peppers password hashes (mode 600)
│   ├── secret_key                           signs session cookies (mode 600)
│   ├── keys/known_hosts                     GitHub's SSH host key, recorded on first use
│   ├── keys/github-app.json                 the GitHub App: id, slug, installations; its private key,
│   │                                        webhook secret and client secret ENCRYPTED (mode 600)
│   ├── keys/deploy/<owner>__<repo>.key      deploy key, ENCRYPTED (mode 600)
│   ├── keys/setup/deploy/                   a new key GitHub has not accepted yet, ENCRYPTED (mode 600)
│   ├── keys/deploy/<owner>__<repo>.pub      its public part (what is added on GitHub)
│   ├── keys/deploy/<owner>__<repo>.name     the repository name as written on GitHub
│   └── documentation, code                  none: they ship inside the release (the documentation of the running
│                                            version is in sudoo-panel under /app/documentation)
├── gateway/                                 shared by sudoo-panel and sudoo-gateway (mode 700), nothing secret:
│   ├── routes.json                          the instances and their ports, written by the panel
│   ├── visits.json                          the last visit of every instance, written by the gateway
│   ├── passes/                              the pass links already used (empty files), until they expire
│   └── gateway.sock, panel.sock             how the two talk to each other
├── mail/                                    shared by sudoo-panel and sudoo-mail (mode 700):
│   ├── catcher.json                         the mailboxes (SHA-256 of each instance's SMTP password) and limits
│   └── boxes/<name>/<id>.eml, <id>.json     the caught e-mails of a staging or development instance
├── manager-backup-<date>.tgz                /opt/odoo/manager before an update or rollback (mode 600)
├── enterprise/<version>/                    Enterprise add-ons (folder source, default ENTERPRISE_PATH)
├── enterprise-git/<version>/                Enterprise add-ons downloaded by the git source
├── backups/                                 Odoo-format backup zips (mode 600)
└── instances/<name>/
    ├── .env                                 version, edition, ports, database, automation, pinned Odoo
    │                                        (mode 600); MASTER_PASSWORD in it is ENCRYPTED
    ├── docker-compose.yml                   the instance's Odoo and database server, written by the panel (mode 600)
    ├── config/odoo.conf                     Odoo configuration; master password as a HASH only (mode 600,
    │                                        owned by Odoo's user)
    └── addons/                              the repository, with its submodules (empty for plain Odoo)
```

### Instance figures on disk

The panel measures every instance every `METRICS_INTERVAL_SECONDS` and keeps the last hour in memory. For the
longer ranges of an instance's chart (6 hours to 30 days) it also writes the figures to `manager/metrics.db`, a
file of its own, apart from `sudoo.db`:

| Kept | For | Setting |
| :--- | :--- | :--- |
| Every measurement | 2 hours | `METRICS_RAW_HOURS` |
| One point per 5 minutes (the average) | 48 hours | `METRICS_FIVE_MINUTE_HOURS` |
| One point per hour (the average) | 7 days, at most 90 | `METRICS_HISTORY_DAYS` |
| The peaks of each hour, Odoo and its database apart ([Right-size advice](#right-size-advice)) | 30 days, at most 90 | `RIGHT_SIZE_PERIOD_DAYS` |

Measurements are written together every 60 seconds (`METRICS_WRITE_SECONDS`), so a restart loses at most that much.
A range longer than `METRICS_HISTORY_DAYS` is greyed out in the chart with the reason. Deleting an instance deletes
its figures. With the defaults the chart's figures take about 210 KB per instance (measured with
`perf/metrics_history_cost.py`: 6 MB for 30 instances over 7 days). Writing it takes well under a thousandth of one
processor core, and about 2 MB of disk writes per hour per instance (60 MB an hour for 30 instances); a longer
`METRICS_WRITE_SECONDS` writes less often and less in total. To start the figures afresh, delete `metrics.db` (and `metrics.db-wal`, `metrics.db-shm`) while
the panel is stopped: it makes a new, empty file, and only the older chart figures are lost. All four settings are
on the Settings page, **Advanced** > **Monitoring**.

### Useful commands

| Task | Command |
| :--- | :--- |
| Everything running | `docker ps` |
| Backend log | `docker logs -f sudoo-panel` |
| Web app log | `docker logs -f sudoo-web` |
| Gateway log | `docker logs -f sudoo-gateway` |
| Is the gateway service answering? | `docker exec sudoo-gateway sudoo.sh gateway --check && echo yes` |
| Mail catcher log, and is it answering? | `docker logs -f sudoo-mail`, `docker exec sudoo-mail python -m sudoo.mailcatcher.health && echo yes` |
| Odoo log of an instance | `cd /opt/odoo/instances/<name> && docker compose logs -f odoo` |
| Current links | `docker exec sudoo-panel sudoo.sh urls` |
| Effective settings | `docker exec sudoo-panel sudoo.sh config` |
| Memory | `free -m` |
| Disk per instance part and volume | `docker system df -v` |

Do not run `docker compose up` or `down` for an instance by hand: use the panel, which also keeps its gateway,
connector and state in step. A change made by hand to an instance's Odoo, database server or files is found and, with
`DRIFT_ACTION=restore`, undone (next section).

### What keeps running when the panel is down

With `GATEWAY_MODE=service` (the default), stopping, restarting or updating `sudoo-panel` does not stop the
instances' links:

| | While `sudoo-panel` is down |
| :--- | :--- |
| Running instances | Answer as usual, through `sudoo-gateway`. Visits are recorded and reach the panel when it is back. |
| Paused instances | Answer "Starting soon" and start as soon as the panel is back (the page asks every 4 seconds). |
| Switched-off instances | Answer "Switched off". |
| The panel's own link, the API, jobs, automatic pause and backups, new instances | Wait for the panel. |

And while `sudoo-gateway` is down (stopped, being updated), the panel serves the instances itself: at once when it
was stopped normally, after `GATEWAY_TAKEOVER_SECONDS` (10) when it stopped answering. It hands the ports back when
the gateway is up again. The connectors are never restarted: their links stay the same.

### Moving to the gateway service, or back

A server that runs a version before 3.0 has the gateways inside `sudoo-panel`. Updating moves them:

1. Update as usual ([section 4](#4-updating-rolling-back-uninstalling)), so that `compose.yaml` has the `gateway`
   service. Leave `GATEWAY_MODE` unset (or set it to `service`).
2. `sudoo-panel` is recreated with the new version. While it starts, the instances do not answer for a few seconds,
   as with every update before 3.0. It writes `/opt/odoo/gateway/routes.json` and, while no gateway service
   answers yet, opens the gateway ports itself.
3. `sudoo-gateway` starts, reads `routes.json` and opens the same ports next to the panel (both use
   `SO_REUSEPORT`); the panel sees it answer and closes its own, within 2 seconds. No connector is restarted.
4. Check: `docker exec sudoo-gateway sudoo.sh gateway --check && echo yes`, every link answers
   (`docker exec sudoo-panel sudoo.sh urls`), and `docker logs sudoo-panel` says nothing about the gateway service
   not answering. From now on, `docker restart sudoo-panel` leaves the instances answering.

If `sudoo-gateway` is not started (an older `compose.yaml`, or an installer that recreates only `sudoo-panel` and
`sudoo-web`), nothing breaks: the panel keeps serving the instances, as before.

To keep the gateways in the panel, set `GATEWAY_MODE=embedded` in `.env` and recreate `sudoo-panel`
(`docker compose up -d manager`); `sudoo-gateway`, if it runs, gives the ports back and stays idle (stop it with
`docker compose stop gateway`). To move back to `service`, remove the line, recreate `sudoo-panel` and start
`sudoo-gateway` (`docker compose up -d`). Either way the ports change hands without a connector restart.


### Hardened instances and changes made by hand

Each instance's `odoo` and `db` services run with no extra privileges, read-only system files, as few Linux
capabilities as they need, limits, rotated logs, versions pinned by digest, and the database on an internal
network only. What exactly, and what cannot be protected: [Security](SECURITY.md#10-instance-containers).

**Limits.** Processor and memory have no limit by default (see [Resources and priority](#resources-and-priority)).
The others are set on the Settings page (**Instances**) or in `.env`:

| Setting | Default | Meaning |
| :--- | :--- | :--- |
| `CONTAINER_PIDS_LIMIT` | `1024` | Processes and threads for each of an instance's Odoo and database server |
| `CONTAINER_LOG_MAX_SIZE`, `CONTAINER_LOG_MAX_FILES` | `10m`, `3` | Log rotation for each of an instance's Odoo and database server |

A change reaches an instance the next time it starts or restarts through the panel; running instances are never
restarted for it. The same is true of instances made before this version: they get these protections at their
next start or restart (the database server is recreated too; its data stays in its volume).

**Changes made by hand (drift).** Every 20 seconds the panel compares each instance with what it applied. When
something differs twice in a row:

* the instance's page shows a red banner, **Changed outside the panel**, listing what differs, and the instance card
  a tag of the same name;
* the audit log gets "configuration changed outside the panel", with the details;
* every super admin with an e-mail address gets a message (when e-mail is set up).

What happens next is `DRIFT_ACTION`:

| `DRIFT_ACTION` | Odoo and database server, compose file, odoo.conf | Connector, `.env` |
| :--- | :--- | :--- |
| `restore` (default) | A job **Restore the panel's configuration** runs as soon as no other job runs on the instance: database backup first if the database server is affected (kind "Before a repair", one kept per instance), the panel's files written back, anything extra the panel did not start stopped, what was affected recreated. A paused instance stays paused. Tried once per set of differences, again after 30 minutes if they remain. | Reported only. |
| `warn` | Reported only; the banner has a **Restore the panel's configuration** button (`instances.operate`, action `repair`). | Reported only. |

The banner goes away by itself once the instance matches again. A connector is never recreated by the panel (its
link would change): undo the change by hand, or remove the connector and let the panel create a new one (new link).
A hand-edited `.env` never changes the running instance; **Restore the panel's configuration** accepts it as it is, after
you have checked it.

To see what the check sees, without changing anything:

```bash
docker exec sudoo-panel python -c "from sudoo.instances import integrity; print(*integrity.findings('<name>'), sep='\n')"
```

### Odoo updates

An instance keeps the exact Odoo and database server (PostgreSQL) it was created with, pinned by digest in its
`.env` as `ODOO_IMAGE_REF` and `DB_IMAGE_REF`. Creating an instance uses the Odoo already on this server at once; only
a version that is not here yet is downloaded, as a step of its own ("Downloading Odoo 19.0, first time on this
server", with its progress). `ODOO_IMAGE` and `POSTGRES_IMAGE` apply to new instances only, so an instance never jumps
to another PostgreSQL major version.

**A newer Odoo in the background.** Every `ODOO_IMAGE_CHECK_HOURS` (24 by default, 1 to 168, Settings, Odoo) the
panel downloads the newest Odoo of every version an instance uses and of the newest offered version, quietly (no job;
its output is in `docker logs sudoo-panel`), waiting while a job is downloading. When nothing changed, this costs one
check. New instances then get the newest Odoo; existing ones keep theirs, and their page says "A newer Odoo 19.0 is
available on this server." The panel never deletes an older Odoo download: every one an instance is pinned to stays
on the server, and removing unused ones (`docker image prune`) is up to you.

**Update Odoo**, in the instance's menu or on that notice (`POST /api/v1/instances/<name>/actions/update-images`,
permission `instances.operate`), moves the instance to the newest copy on this server of its Odoo version and of its
database server, same versions (downloaded only when missing): a backup first, then both started on the new copy and
pinned, then Odoo must answer. When it does not, the previous Odoo is put back and started.

**Automatic Odoo updates** (`ODOO_AUTO_UPDATE`, Settings, Odoo, **Automatic Odoo updates**):

| Value | When a newer Odoo of an instance's version is on this server |
| :--- | :--- |
| `off` | Nothing happens by itself: each instance is updated with **Update Odoo**. |
| `automatic` | Every instance is updated in the next default maintenance window. |
| `per_project` (default) | Each project chooses on its **Settings** tab, **Keep Odoo up to date automatically**: **Use the server's setting** (the default: development and staging instances are updated automatically, production only with `ODOO_AUTO_UPDATE_PRODUCTION`), **On** (every instance of the project) or **Off** (none). |

`ODOO_AUTO_UPDATE_PRODUCTION` (**Production follows the server too**, off by default): with `per_project`, the
production instances of projects that use the server's setting are updated automatically too. Off, production shows
the notice with **Update Odoo** and waits for someone. `PROJECT_ODOO_AUTO_UPDATE` (`server` by default, or `on`,
`off`) is what new projects choose. With `off` or `automatic` the server decides for every project; the project's
choice is kept and shown, and its page says it has no effect.

A project's choice can be changed by the people who may manage the project (`projects.manage`) and by its clients
who were given **Choose automatic Odoo updates** ([Client portal](#30-client-portal)), on the **Odoo updates** card
of the project in the portal. An instance that will be updated automatically shows "Odoo will be updated in the next
maintenance window" with its date, and **Update now** for the people with `instances.operate`.

**How an automatic update runs.**

* Only inside the default maintenance window (`MAINTENANCE_DEFAULT_WINDOW` on `MAINTENANCE_DEFAULT_DAYS`, Settings,
  Maintenance; [Maintenance windows](#32-maintenance-windows)), one instance at a time: development first, then
  staging, production last. After a failure, no production instance is touched in that window.
* Never while a job runs on the instance, while a planned maintenance works on it, or while its project has a move
  planned or running; never on a branch that is locked, or closed by its client. Switched-off instances are skipped;
  a paused instance is started for the check and paused again.
* Each update is the same as **Update Odoo**: a backup first, then Odoo (and the database server) updated with the
  copy already on this server, then Odoo must answer. When it does not, the previous Odoo is put back and started,
  and the instance shows "The last Odoo update failed and was undone" (or "could not be undone": restore the backup
  by hand). An update that was undone is not tried again automatically for the same Odoo release; **Update now**
  still can.
* The audit log has each one: "Odoo updated automatically" or "automatic Odoo update failed".

---

## 9. Odoo Enterprise add-ons

**The Enterprise add-ons are not part of this project** and never go into its repository: they are Odoo's
proprietary code, available to Odoo partners and subscribers. Each server needs its own copy. Where the panel finds
it is chosen by the add-on source plugin (`ENTERPRISE_SOURCE`, see [Plugins](PLUGINS.md#4-add-on-sources-where-enterprise-comes-from)).
The paths and the git address can be changed on the Settings page (**Odoo**, **Enterprise add-ons**); changing the source
itself needs **Restart the panel**.

The **Edition** field offers Enterprise for each version the source can provide. The add-ons are mounted read-only
into every Enterprise instance of that version, after the instance's own modules (so a custom module can replace an
Enterprise one), and `web_enterprise` is installed with the database.

**Folder source** (default): a folder per version, wherever you keep them. `ENTERPRISE_PATH` names it, with
`{version}` (19.0) and `{major}` (19) replaced:

| `ENTERPRISE_PATH` | Folder for Odoo 19 |
| :--- | :--- |
| `/opt/odoo/enterprise/{version}` (default) | `/opt/odoo/enterprise/19.0` |
| `/data/odoo-enterprise-{major}` | `/data/odoo-enterprise-19` |

Each folder holds the modules directly:

```
/opt/odoo/enterprise/19.0/
├── web_enterprise/         required: Enterprise is offered only when this module (ENTERPRISE_MARKER) is there
├── account_accountant/
└── ...                     every Enterprise module directly inside, not in a sub-folder
```

| Rule | Right | Wrong |
| :--- | :--- | :--- |
| Modules sit directly inside the version's folder | `19.0/web_enterprise/` | `19.0/enterprise/web_enterprise/` |
| The add-ons match the version | Odoo 19 add-ons for 19.0 | Odoo 18 add-ons for 19.0 |
| Readable by Odoo | `chmod -R a+rX <folder>` | files readable by root only |

**Git source**: set `ENTERPRISE_SOURCE=git`, `ENTERPRISE_GIT_URL` (a private repository you control, with one branch
per version) and `ENTERPRISE_GIT_BRANCH` (for example `{version}`). Give the server a deploy key for that repository
under **Code access**. The branch is downloaded when an Enterprise instance of that version is created, and
refreshed the next time. Use an SSH address (`git@github.com:my-company/odoo-enterprise.git`): an address with a user
name or password in it (`https://user:token@...`) is refused, because it would be written in job logs and kept in the
downloaded folder, which every Enterprise instance can read. If your `.env` still has such an address, the panel does
not start until you replace it.

Adding or updating a version, from a computer that has the add-ons folder (the folder that directly contains
`web_enterprise`, `account_accountant` and so on):

```bash
tar czf - -C "<folder with the add-ons>" . | ssh <user>@<server> \
  'mkdir -p /opt/odoo/enterprise/21.0 && tar xzf - -C /opt/odoo/enterprise/21.0 && chmod -R a+rX /opt/odoo/enterprise/21.0'
```

(for the default `ENTERPRISE_PATH`; use your own path otherwise.) The new version is offered as soon as Odoo
of that version is published (`ODOO_VERSIONS=auto`) or listed in `ODOO_VERSIONS`. After updating a version,
restart its Enterprise instances and upgrade modules where needed. Enterprise databases must be registered with an
Odoo subscription or partner code, otherwise Odoo shows its expiry notice after the trial period.

---

## 10. Backups

### Instances

**Instances are backed up by the panel.** Every backup writes one zip per database to `/opt/odoo/backups/`
(`BACKUPS_DIR`):

```
/opt/odoo/backups/<instance>__<database>__<YYYYMMDD-HHMMSS>__<kind>.zip      mode 600
├── dump.sql          the database (pg_dump --no-owner)
├── filestore/        attachments and pictures
└── manifest.json     database name, Odoo version, edition (backups of this version of Sudoo.sh on), instance
```

The time in the name is when the backup started. Files from earlier versions have no `__<kind>`
part and count as `manual`.

| Kind | Taken | Kept |
| :--- | :--- | :--- |
| `manual` | **Back up now** on an instance's page; also what an instance held when an update was undone after Odoo ran on the new version (`UPDATE_KEEP_UNDONE_STATE`, below). | Until someone deletes it, or for `BACKUP_KEEP_MANUAL_DAYS` (30) with `BACKUP_RETENTION` on. The state of an undone update: always for `UPDATE_KEEP_UNDONE_DAYS` (30). |
| `daily` | Once a day, for each instance used since its last daily backup (below). | Only the latest per instance; the new one replaces the previous. Removed when the instance is deleted. |
| `hourly` | Every N hours, when the [backup schedule](#10-backups) of the instance's stage, project or branch says so, for each instance used since its last backup. | The newest `BACKUP_KEEP_HOURLY` (24) per instance. Removed when the instance is deleted. |
| `deletion` | Before every deletion, automatic or by hand. If it fails, the instance is not deleted. | Until someone deletes it. |
| `before-restore` | At the start of every restore: the state just before it, offered as **Rollback**. | Only the latest per instance, for `ROLLBACK_HOURS` (24 by default). Removed when the instance is deleted. |
| `before-rollback` | At the start of every rollback: the state just before it. | Only the latest per instance, for `ROLLBACK_HOURS`. Removed when the instance is deleted. |
| `before-repair` | Before the panel recreates a database server that was changed outside the panel ([drift](#hardened-instances-and-changes-made-by-hand)). | Only the latest per instance. Removed when the instance is deleted. |
| `before-update` | Before an update changes an instance's code (a push, **Get latest code**, **Update submodules**), when `SAFE_UPDATES` is on; for a paused instance only when modules will be upgraded. Put back automatically when the update fails (below). | The newest `BACKUPS_KEEP_BEFORE_UPDATE` (3) per instance and database; an older one is deleted only once it is older than `BACKUP_DELETE_PROTECT_HOURS` and is not the instance's newest backup, and each such deletion is in the audit log. One is kept for a restore by hand when the automatic rollback failed. Removed when the instance is deleted. |

This is Odoo's own backup format, with both the database and the filestore: restore it with **Restore Database**
in any Odoo's database manager of the same version, or by hand (`createdb`, `psql -f dump.sql`, copy `filestore/`
into the new Odoo's `filestore/<database>`). The files are listed (with their kind), downloaded and deleted under
**Backups** in the panel; an instance's own backups are also on its **Overview** tab. Copy the ones you want to keep
off the server.

**Deleting a backup by hand.** The newest backup of each instance is never deleted by hand, also once the instance is
deleted: it may be all that is left of its data, and it can be deleted once a newer backup exists. A backup younger
than `BACKUP_DELETE_PROTECT_HOURS` (default `24`; `0` turns the age protection off; **Settings**, **Backups**) is
refused too, with the time from which it can be deleted. Deleting a production instance's backup asks for the
production confirmation and a fresh **Confirm it's you** check, as other production actions do. Off-site copies follow
the same rules. The panel's own retention is not concerned by these rules, and it never deletes the newest backup either.

**Daily backups.** Every minute the panel checks whether today's backup time has passed (`DAILY_BACKUP_TIME`,
default `00:00`, in `TIMEZONE`, default `UTC`). When it has, it backs up each instance that was **used** since its
last daily backup: opened through its link, or started or restarted. The panel records the first use after each
daily backup (`used_since` in the instance state) and clears it when the daily backup starts.

* An instance nobody used gets no new daily backup, so its last one stays.
* A **production** instance is backed up every day, used or not, even with `DAILY_BACKUPS=false`
  ([Instance stages](#instance-stages)). `STAGING_DAILY_BACKUPS=false` leaves staging instances out.
* A running instance keeps running during the backup; a paused one stays paused (only its database server is
  started for the backup, then stopped again).
* An instance with a job running is tried again a minute later. A daily backup that fails waits for the next day.
* If the panel was down at the backup time, the backups run as soon as it is back.
* `DAILY_BACKUPS=false` turns them off. All three settings are on the Settings page under **Backups** and apply at
  once. `TIMEZONE` takes a name of the time zone database, such as `UTC` or `Africa/Cairo` (the panel includes
  the time zone data).

**Backup schedule.** Under **Settings**, **Backups**, **Backup schedule**, each stage has its own daily time
(`BACKUP_TIME_PRODUCTION`, `_STAGING`, `_DEVELOPMENT`; empty: `DAILY_BACKUP_TIME`) and its own schedule
(`BACKUP_SCHEDULE_PRODUCTION`, `_STAGING`, `_DEVELOPMENT`): `daily`, the default, or every `12h`, `8h`, `6h`, `4h`, `3h`,
`2h` or `1h`, counted from the daily time (with `00:00` and `6h`: 00:00, 06:00, 12:00 and 18:00).

* Every N hours adds `hourly` backups: at each slot, an instance used since its newest hourly or daily backup is
  backed up. The daily backup is still taken, so production keeps its daily backup whatever happens.
* Each instance keeps its newest `BACKUP_KEEP_HOURLY` (24) hourly backups; older ones are deleted when a new one is
  taken. Daily, weekly and monthly backups follow the keep policy as before.
* Stages whose automatic backups are off (`DAILY_BACKUPS`, `STAGING_DAILY_BACKUPS`) get no hourly backups either.
* A backup already running is never started twice, and a slot already covered by a newer backup is not caught up
  again after a restart.
* A project or a branch can back up **more often** than the level above it, never less: **Backup schedule** on its
  Settings tab (needs `projects.manage` there). The instance's Backups tab says which schedule applies and where it
  comes from.

### Backup storage

Besides off-site copies, backups can be copied to other storage through **destination plugins**: the built-in
`local` destination (a folder mounted into the panel's container, such as a NAS share or a second disk), or a
destination plugin installed from the marketplace (S3-compatible storage, SFTP and others). Set it up under
**Settings**, **Backups**, **Backup storage** (needs `offsite.configure` and the plan's off-site backups):

1. `BACKUP_STORAGE`: the destinations, comma-separated, for example `local`.
2. `BACKUP_STORAGE_LOCAL_PATH`: for `local`, the folder as the container sees it. Mount it first; a missing folder is
   reported as unreachable and never created.
3. On the **Backups** page, **Test** writes, lists, reads back and deletes a small file.

What the panel does for every destination:

* **Encrypts** each copy before it leaves the server (AES-256-GCM, `BACKUP_STORAGE_ENCRYPT`, on by default). The key is
  made once and kept encrypted with the vault key: keep a copy of the vault key, or the copies cannot be read on a
  rebuilt server.
* Records the **SHA-256** of each copy, and whether it is encrypted, in the panel and checks both whenever the copy is
  read back (**Check**, and before a restore). A copy that does not match, or that is not in the form it was stored in,
  is never used; an encrypted copy also opens only under the name of its own backup. The SHA-256 is written beside the
  copy too (`<copy>.sha256`), for checking it without the panel. Copies made before the panel recorded this stay
  restorable: they are checked against the file beside them, and the check and the restore say so.
* Limits each upload and download to `BACKUP_STORAGE_BANDWIDTH_KBPS` (0: no limit).
* Copies the kinds in `BACKUP_STORAGE_KINDS` (`manual,daily,hourly,deletion`) after each backup, in the background.
  The last result of each destination is shown on the Backups page; a failed copy says whether the destination was
  full or could not be reached, and is in the audit log ("backup copy failed").
* Deletes copies older than `BACKUP_STORAGE_KEEP_DAYS` after each copy (0, the default: never). The newest copy of each
  instance always stays. A destination's own lifecycle rules (for example on an S3 bucket) may also apply.

**Restoring from backup storage.** On an instance's **Backups** tab, **Restore from backup storage** lists that
instance's copies. Choose one and confirm as for any restore: the copy is downloaded, checked against its SHA-256 and
decrypted into `BACKUPS_DIR`, then the usual restore runs (the current state is saved first and **Rollback** is
offered). The fetched file is removed afterwards. It needs `instances.restore`, `backups.manage` and
`offsite.restore`; a production instance must be confirmed.

**Restoring.** Roles with the `instances.restore` permission (maintainer, administrator, super admin) restore an
instance from its **Overview** tab: **Restore the latest** (the newest `manual`, `daily` or `deletion` backup of a
database the instance has) or **Restore** on any backup in the list. The job "Restore a backup":

1. stops Odoo, so that nothing is written after the next step and lost,
2. saves the current state as a `before-restore` backup, so the restore can be undone (when this fails, nothing is
   replaced and the instance goes on as it was),
3. drops the database, creates it again and loads `dump.sql`, replaces the filestore with the backup's
   `filestore/`, and sets the instance's current public address in the database again,
4. starts Odoo and waits until it answers.

It takes about a minute or two, depending on the size. The instance is running afterwards. A backup of the
instance itself goes back into the database it was taken from (the instance must still have it).

**Backups of other instances.** **Restore another backup…** on the Backups card (and `{"file"}` of the `restore`
action) takes a backup of any instance, and **Start from a backup** on the New instance page (`from_backup`) starts a
new instance from one. Both need `instances.restore` and `backups.manage` (administrators and super admins; a
maintainer only restores an instance's own backups), and creating also needs `instances.create`. The panel checks:

* the backup exists (only names from the backup folder are accepted, never a path);
* its Odoo series, read from `version` in its `manifest.json`, is the instance's (`17.0` goes only into `17.0`; a
  backup without a readable version is refused);
* an Enterprise backup goes only into an Enterprise instance (backups taken before this version of Sudoo.sh do not
  record the edition and are not checked for it).

The backup's database is loaded under the target instance's database name (the dump has no database name or owner
in it), and its filestore goes to the target's `filestore/<database>`. Then, because the data comes from another
instance, the job neutralises it, before any code of the instance runs on the data: it switches off
`ir_mail_server`, incoming mail servers, payment providers and every scheduled action except Odoo's database cleanup
directly in SQL, and masks personal data where that is on ([Personal data in copies](#personal-data-in-copies)). Then,
on Odoo 16 and later, it runs `odoo neutralize -d <database>` in a temporary copy of the instance's Odoo, which
switches off the other integrations each installed app declares. The copy gets a new `database.uuid` and `database.secret`, so it is not taken for the original and
sessions of the original do not work in it. The job's notes say it was neutralised. Finally web.base.url is set to
the instance's own address, as for every restore. The instance's own backups are not neutralised.

**Bringing back a deleted instance with its data as it was (`RECREATE_KEEP_DATA`, on by default).** A new instance that
starts from the backup of a deleted one is neutralised too. To bring back a production instance as it was, choose its
backup under **Start from a backup** on the New instance form, give the new instance the **same name** and stage, in the
same project, and switch on **Keep the data as it is**: outgoing e-mail, scheduled actions, payment providers and
integrations then work as they did as soon as it starts. (The e-mail of a staging or development instance still goes to
its Mail tab while the mail catcher is on.) The form says what is missing when the choice is not there. It
needs the right to restore in the stage the deleted instance had, it is written to the audit log ("data kept as it is"),
and it is never offered in staging and development where personal data is masked, nor for production's data in another
stage. The administrator of the instance gets the panel's password, as in every new instance.

Until all of this is done, nothing starts the instance: when a step fails, or the panel stops in the middle, it stays
off, no visit, restart or repair starts it, no shell opens in it and no backup of it is taken. Rebuild it from
production (staging), restore a backup into it, or delete it. The same holds for a rebuild from production, a repeated
upgrade test and an import that is neutralised.

A backup of an earlier, deleted instance with the same name is not the instance's own: each instance has a random `INSTANCE_ID`
(in its `.env`, and in the `manifest.json` of every backup taken from it), so such a backup needs `backups.manage`,
is never picked by **Restore the latest backup**, and is neutralised like any other instance's data. Instances and
backups from before `INSTANCE_ID` was recorded are told apart by time: a backup without an id is the instance's own
when it was taken after the instance was created.

A new instance started from a backup skips creating an empty database (and demo data). If **Install the
repository's modules** is on, only the repository's modules the backup does not have installed are installed;
modules it has are left at their version (upgrade them with **Upgrade modules** if the code is newer). The backup's
user 2 (the first administrator) gets `ODOO_ADMIN_PASSWORD`, so the instance's **Access** tab is right, and the job's
result shows that user's login.

**Rollback.** For `ROLLBACK_HOURS` (default 24, on the Settings page under **Backups**) after a restore, the
instance's page shows **Rollback to before the restore (until …)**, and the `rollback` action puts back the newest
`before-restore` backup of the instance. A rollback first saves the current state as `before-rollback`, never as
`before-restore`, so it cannot replace the snapshot it restores; if that backup fails (for example after a restore
that failed halfway and left no database), the rollback goes on with a warning. Restoring an instance's own
`before-restore` backup from the list is a rollback too. Every five minutes the panel removes `before-restore` and
`before-rollback` backups older than `ROLLBACK_HOURS`, but never while a job runs (a restore or a creation may be
about to read one); the Rollback offer ends with the file. After a rollback the banner goes away.

**Writes during the backup of an update.** An update that upgrades modules downloads and prepares the new code while Odoo
serves, then stops Odoo, takes the `before-update` backup and upgrades. Nothing written is lost when the upgrade fails
and that backup is put back, and the instance is also away for the length of the backup. With
`UPDATE_STOP_BEFORE_BACKUP=false` (Settings > Backups) the backup is taken while Odoo serves: the stop is shorter, and what
was written from the start of the backup until Odoo stopped is lost when the upgrade fails. Updates without an upgrade do
not stop for it, and updates that rehearse the upgrade first (`SEAMLESS_UPGRADE_MODE_<STAGE>=rehearse_then_hold`, on
Docker) take their snapshot with Odoo stopped already.

The setting also covers a change of an instance's products and a production branch switch without the maintenance page.
Restoring, rolling back, importing a database, cancelling an Odoo upgrade and a production switch with the maintenance
page always stop Odoo before the backup. Two things can still write while Odoo is stopped: a `psql` terminal someone has
open, and an administrator's change to the production mail queue in the panel. Close open `psql` terminals first when it
matters.

**Writes after an update that is undone.** An upgrade can work and Odoo then not answer in time. Odoo ran on the new
version meanwhile, so scheduled actions and visitors may have written, and the `before-update` backup that is put back
does not have it. The panel therefore stops Odoo first and, with `UPDATE_KEEP_UNDONE_STATE=true` (the default; Settings >
Backups), saves what the instance holds in a `manual` backup whose comment says what it is. The job's message names it.
Its records do not come back by themselves: restore it into another instance that has the new code, and take from there
what is missing. **Restore the latest** and restore tests skip it, because its database is upgraded for code the
instance no longer has. It is deleted after `UPDATE_KEEP_UNDONE_DAYS` (30; `0`: only by hand), also with
`BACKUP_RETENTION` off, by the same hourly job and with an audit log entry. It stays longer while it is the newest backup
of its instance, or while a job runs. Copies in a backup storage are not touched: `BACKUP_STORAGE_KEEP_DAYS` ends them. The instance is also away while it is taken. When the disk has no room for it and the restore
after it, or it fails, the job warns and the update is undone without it. A failed update leaves one such backup: an
automatic update does not try that commit again. A production branch switch, a change of products and rehearsed upgrades
do the same. When the panel itself was stopped in the middle of an update, no such backup is taken.

**Failed updates that are tried again.** An automatic update whose code does not work is not tried again. Two failures
say nothing about the code. When the download fails, Odoo was not stopped: the update is tried at the next check for new
commits, then with growing pauses, without a limit. When stopping Odoo or the backup fails, it is tried
`UPDATE_BACKUP_RETRY_TIMES` times more (3), `UPDATE_BACKUP_RETRY_MINUTES` (15) after the failure and then after twice the
pause before, because each try stops Odoo. The message of the last try says why it failed and that nothing more is
tried; it is sent as every failed update is, and whoever pushed gets the e-mail then.

**Safe updates.** With `SAFE_UPDATES` on (the default, on the Settings page under **Backups**), an update that
changes an instance's code first saves a `before-update` backup (database and filestore) and records the commit of
the repository and of every submodule. When a later step fails (the new commits cannot be fast-forwarded, a submodule cannot be
checked out, the module upgrade fails, or Odoo does not answer within the usual wait after the restart), the panel
puts the instance back on its own: the previous commits, the `before-update` backup when an upgrade ran or started
(the database may have changed), then Odoo restarted and checked. The job fails with "The update to `<sha>` failed
at `<step>`; the instance was put back to `<previous sha>`." and the explanation of the error; the instance's page
shows it until an update works, and the audit log has an entry ("update failed, instance put back"). Automatic
updates do not try the same commit again (a new push does, and so does **Get latest code**). When putting the
instance back fails too, the message says so and names the `before-update` backup, which is then kept (a later
update does not replace it) so you can restore it by hand. A paused instance stays paused: it is backed up only when
modules are upgraded. `SAFE_UPDATES=false` updates as before, without the backup and the rollback.

**Disk use.** Backups by hand and before deletions add up until someone deletes them. Daily, before-restore,
before-rollback, before-repair and before-update backups stay bounded: at most one of each per instance, before-restore
and before-rollback only for `ROLLBACK_HOURS`. Plan for about three zips per instance in use on top of the
ones kept by hand, and check `du -sh /opt/odoo/backups` from time to time; the server's disk use is also on the
Overview page.

**Lifetime.** Each instance has `DELETE_AFTER_DAYS` in its `.env` (0: kept). Every 10 minutes the panel deletes the
instances whose lifetime is over, backup first; if the backup fails, the instance is not deleted. Code running in an
instance can make its own backup fail, so after three failed automatic deletions in a row the panel switches the
instance off instead, stops trying, and records "automatic deletion stopped" in the audit log; the failed job says
so too. Delete it by hand then: **Delete even if the backup fails** in the Delete dialog (`"without_backup": true`
in the API) removes it without a complete backup and needs `backups.manage` as well as `instances.delete`. Giving
the instance another lifetime starts the automatic attempts again. A backup's `pg_dump` waits at most five minutes
for a lock, so a lock held inside the instance makes it fail rather than hang. New instances get
the default lifetime (30 days; Settings, Instances, New instances) unless "Keep until deleted by hand" is chosen; it can be
changed on the instance's Settings tab. Making it end sooner (also from "Keep" to a number of days) needs
`instances.delete` as well, since it deletes the instance sooner: maintainers can only make it longer.

**What happens when the lifetime ends.** The instance is stopped first, with everything kept, and deleted
`EXPIRY_GRACE_DAYS` later (7 by default; 0 deletes at once, as before). An instance already past its date when this
is installed is stopped on the first pass and its grace period starts then. The people who look after it (who made
it, the creator of the API token that made it, and the project's administrators) get an e-mail `EXPIRY_WARNING_DAYS`
(3) before the date, once for each date, and one when it is stopped with the date of deletion. Each person can turn
these off on their account page; an administrator who made the instance cannot. Extending ("+N days") counts from the
current end date. Without the permission `instances.extend_unlimited` (given to the Admin role and always to super
admins; editable like other role permissions) a person may extend by at most `EXPIRY_EXTEND_MAX_DAYS` (30) days, at
most `EXPIRY_EXTEND_MAX_COUNT` (1) times, and never to "keep", and a connected app is always limited so. Only
someone with the permission extends an instance that was stopped; that starts it again, unless the server cannot run
one more instance now (`MAX_RUNNING_INSTANCES`): it then stays stopped and the answer says why. The defaults of
`DELETE_AFTER_DAYS` and `STAGING_DELETE_AFTER_DAYS` are the "default lifetime" of new instances.

**Off the server.** Everything above stays on this server's disk: a lost server takes its backups with it. Copy
them to storage somewhere else with [off-site copies](#20-off-site-copies).

**By hand**, for an instance (database and attachments):

```bash
NAME=sales-main; DB=sales_main
docker exec odoo-$NAME-db-1 pg_dump -U odoo -Fc $DB > $NAME.dump
docker run --rm -v odoo-${NAME}_odoo-data:/data -v "$PWD":/backup alpine tar czf /backup/$NAME-files.tgz -C /data .
```


**The keep policy (`BACKUP_RETENTION`, off by default).** Without it nothing in `BACKUPS_DIR` is deleted by age, and
each instance keeps only its latest daily backup (a new one replaces the one before). When a super admin turns it on
(Settings, **Backups**, **Keep policy**), daily backups are no longer replaced: an hourly job keeps, for each
instance, the newest daily backup of each of the `BACKUP_KEEP_DAILY` (7) most recent days that have one, of each of
the `BACKUP_KEEP_WEEKLY` (4) most recent weeks (starting on `BACKUP_KEEP_WEEK_START`, Monday) and of each of the
`BACKUP_KEEP_MONTHLY` (3) most recent months, counted in `TIMEZONE`, and deletes the other daily backups. A day, week
or month without a backup does not count, so an instance nobody used keeps its last backups. The Backups page and
each project's Backups tab say the policy in words ("Kept: 7 daily, 4 weekly, 3 monthly").

The other kinds follow their existing rules: manual backups and those taken before an instance was deleted (the final
backups) are deleted after `BACKUP_KEEP_MANUAL_DAYS` (30 days); backups taken before an update, a repair or an Odoo
upgrade, and copies for staging, after `BACKUP_KEEP_DAYS_PRODUCTION` (14 days) for production and
`BACKUP_KEEP_DAYS_OTHER` (7 days) for the others. Before the keep policy those two also counted the days daily
backups were kept: a panel where one of them was set (in `.env` or the panel) and `BACKUP_KEEP_DAILY` is not keeps
that many daily backups for that stage; once `BACKUP_KEEP_DAILY` is set, it wins.

Retention never deletes the newest good backup of an instance (manual, daily or deletion, a readable zip), the
before-restore and before-rollback safety copies (they end after `ROLLBACK_HOURS`), or before-update backups kept
for a restore by hand after an automatic rollback failed. Nothing is deleted while a job runs, a second run deletes
nothing more, and each deletion is written to the audit log (file, kind, size). Plan the disk for up to
`BACKUP_KEEP_DAILY` + `BACKUP_KEEP_WEEKLY` + `BACKUP_KEEP_MONTHLY` daily backups per instance. Off-site copies follow
`OFFSITE_KEEP_*` and are not touched. Not in this version: an override per project or instance.

**Restore to a new instance (`RESTORE_TO_NEW_INSTANCE`, on by default).** Next to **Restore** on an instance's
Backups tab and on a project's Backups tab, **To a new instance** puts the backup into a new instance and leaves the
instance it was taken from as it is. The new instance goes to the same branch, or to another branch of the project
whose stage `RESTORE_TO_NEW_STAGES` names (development and staging by default), runs the same Odoo version, and is
named `RESTORE_TO_NEW_NAME` (`<instance>-restored-<YYMMDD>`, the date written with `RESTORE_TO_NEW_DATE_FORMAT`) unless
the person types another name. It is created the usual way: it needs the restore permission on the instance and the
create and restore permissions in the target branch (and backups management for another instance's backup); the
instance limits, the capacity checks and the production limits apply; its data is neutralised; and the audit log
records "Restore to a new instance". A production branch also needs the right to restore in that branch and a
confirmation; that guard is not a setting. The new instance's page says which backup it came from.

**Typing the name to confirm (`CONFIRM_BY_TYPING`, on by default).** Deleting an instance, upgrading its database to
a newer Odoo version (and cancelling that upgrade), and restoring a backup, rolling back, rebuilding staging from
production or importing a database over it ask the person to type the instance's name before the button works
(and `production` as well on a production instance). `CONFIRM_BY_TYPING_ACTIONS` chooses which of these ask. Off, or
for an action not listed, a plain confirmation is asked; the API still needs its explicit confirmation (deleting:
`"confirm": true` or the name).

**Asking before restarting production (`CONFIRM_PRODUCTION_RESTART`, on by default).** **Restart** on a production
instance asks first, since its users lose access for about a minute, and the API needs `"confirm_production": true`.
Turn it off to restart production with one press, as development and staging always do.

**The live log view.** An instance's Logs tab follows `odoo.log` and shows what arrived every 5 s, 30 s or 1 min (the
choices are `LOG_VIEW_REFRESH_SECONDS`; each browser remembers its own), keeps the most recent `LOG_VIEW_LINES` lines
(500), and offers **Pause** and **Resume**, a Live or Paused status, and **Show: All** or **Errors and warnings**.

### Personal data in copies

When production's data is copied into a staging or development instance (a new staging instance, a rebuild from
production, a restore of another instance's backup, an import, an upgrade's test or rehearsal), the panel can mask
the copy's personal data with Odoo still stopped and before any code of the copy runs, the migration of an upgrade
included, so nobody can open the copy before it is masked. `STAGING_MASK_PERSONAL_DATA` (off by default) decides for the server; each project chooses **As the
server decides**, **On** or **Off** on its **Settings** tab, card **Personal data in copies**. A copy into a
production instance is never changed.

* **What is masked.** Standard rules cover Odoo's contacts (names, e-mails, phones, streets, VAT numbers, internal
  notes), their bank accounts, employees (work and private contact details, identification and passport numbers,
  notes), leads, the sender addresses of messages and the recipients and bodies of outgoing mail. The contacts of
  the companies themselves keep their details. User logins are not masked: people still sign in to the copy.
* **Project rules.** Those who manage the project add their own rules (an Odoo model, a field and a kind: name,
  e-mail, phone, address, VAT number, bank account, identifier, note), at most `STAGING_MASK_RULES_MAX` (100), or
  keep a standard field as it is with the kind **Keep**. A field the database does not have, or that is not text,
  is skipped.
* **Consistent fake values.** Each value becomes a fixed function of the original and a random salt drawn for that
  copy: the same person gets the same fake name and address in every table, so records still match; the salt is
  never stored. Notes are emptied. Everything runs in one transaction.
* **If it fails** the job fails before Odoo starts, so a half-masked copy is never served.
* **The report.** The instance's **Overview** shows what was masked (each field with how many values) and the rules
  that did not apply; the job's notes and the activity log say it too. Values are never kept.

Masking is not anonymisation: free text, attachments and fields without a rule may still hold personal data.

### The panel itself

Back up `/opt/odoo/manager`. The parts that cannot be recreated:

| File | Holds | Without it |
| :--- | :--- | :--- |
| `sudoo.db` | Accounts, second factors, API tokens, audit log, instance state | Every account and token must be created again. |
| `vault.key` | The key of every encrypted secret | Encrypted deploy keys, master passwords and passwords in `settings.json` cannot be read; account passwords must be reset. |
| `settings.json` | Settings changed in the browser | The `.env` values apply. |
| `.env` | The base settings | The installer writes the defaults. |
| `secret_key` | Signs session cookies | A new one is made; everyone signs in again. |
| `keys/` | Deploy keys (encrypted) | Deploy keys must be created and added on GitHub again. |

`compose.yaml` and `installer/` are written again by the installer; the code and the documentation come with the release.

**The vault key** deserves its own place:

* Store it **separately** from the other backups (for example in the team's password manager, as a file
  attachment). A backup that contains both the encrypted secrets and their key protects nothing.
* Without it, encrypted deploy keys and master passwords cannot be read: deploy keys must be created again and
  added on GitHub again, and the panel's account passwords must be reset (the key also peppers their hashes).

See [Security](SECURITY.md) for why it works this way.

---

## 11. Accounts from the command line

For the first account, and for when nobody can sign in. Every command runs inside the panel's backend, `sudoo-panel`:

| Command | What it does |
| :--- | :--- |
| `docker exec sudoo-panel sudoo.sh setup-code` | Shows the setup code for the first account, or says the panel is already set up. |
| `docker exec sudoo-panel sudoo.sh create-user NAME ROLE` | Creates an account and prints its password once. `ROLE` is `super_admin`, `admin`, `maintainer`, `developer` or `viewer`. The account has no e-mail address, so it signs in with the user name `NAME`; add an e-mail address on the Accounts page (or in **My account**) to sign in with it. |
| `docker exec sudoo-panel sudoo.sh reset-password NAME` | Sets a new password, prints it once and signs the account out everywhere. The person chooses their own at the next sign-in. |
| `docker exec sudoo-panel sudoo.sh list-users` | Lists the accounts with their role and last sign-in. |
| `docker exec sudoo-panel sudoo.sh create-token NAME SCOPE` | Creates an API token (`SCOPE` is `read` or `write`) and prints the token and signing secret once. |
| `docker exec sudoo-panel sudoo.sh test-email ADDRESS` | Sends a test e-mail with the current mail settings, and says what went wrong if it cannot. |
| `docker exec sudoo-panel sudoo.sh urls` | Prints the panel's and every instance's current link. |
| `docker exec sudoo-panel sudoo.sh config` | Prints the effective settings (secrets hidden) and the installed plugins. |

`sudoo` works as a shorter name for `sudoo.sh`. Commands that change something are recorded in the audit log as
"command line".
Every other account task is done in the panel ([User manual](USER_MANUAL.md#9-accounts-and-roles)): new accounts
need an e-mail address that no other account uses; the password is generated or typed by the administrator
(checked against the [password rules](USER_MANUAL.md#password-rules)); super admins, including your own account,
can be edited; and the last super admin cannot be demoted or deleted.

### Sub-addressed e-mail addresses

Many mail providers deliver `name+anything@example.com` to the inbox of `name@example.com`. One person can then make
several accounts with one mailbox, for example `mrash+admin2@`, `mrash+client@` and `mrash+dev@`. Choose what the
panel does with such addresses in **Settings**, **Sign-in and security**, **Invitations** (`SUB_ADDRESS_POLICY`):

| Value | What happens |
| :--- | :--- |
| `allow` (default) | Nothing changes: the address is accepted like any other. |
| `flag` | The address is accepted, and the account is marked **Sub-address** on the Accounts page (point at the mark to see which inbox it shares). The mark is in the audit log, and the super admins get an e-mail (**Sub-address flagged**). |
| `refuse` | The address is refused with a clear message, and the refusal is in the audit log. An address that reaches the same inbox as an existing account is refused too: `a+x@example.com` when `a@example.com` has an account, and `a@example.com` when `a+x@example.com` has one. |

The policy applies wherever an account gets its address: invitations from the Accounts page and from a project's
**Clients** tab, accepting an invitation, access requests and their approval, changing an e-mail address (yours or
someone else's), sign-ups with GitHub, and the same calls through the API. On the public **Request access** form, an
address that shares an inbox with an account gets the same answer as everyone else and no e-mail, so the form never
tells anyone which addresses have an account.

- `SUB_ADDRESS_DOMAINS`: limit the policy to some domains (comma separated). Empty means every domain.
- `SUB_ADDRESS_SEPARATORS`: the characters a tag starts with. `+` by default; add `-` for providers that use it
  (then `jane-doe@` counts as `jane@`).

The panel only compares addresses without their tag. The address stays as it was typed, and the mail still goes to
it. Accounts made before you change the policy are not changed: open the **Sub-addresses** tab of the Accounts page
to review them.

A person who forgot their password presses **the administrator** under the sign-in form ("Forgot your password?
Contact the administrator."): a card shows how to reach you, from `ADMIN_CONTACT_NAME`, `ADMIN_CONTACT_EMAIL` and
`ADMIN_CONTACT_PHONE` (only the ones you set; the sign-in page itself shows no address or number). Give them a new
password with **Set a new password** on the Accounts page.

A person who is locked out by a lost second factor does not need the command line: an administrator uses **Remove
second factors** on the Accounts page. If no administrator can sign in, create a new super admin with
`create-user NAME super_admin`.

---

## 12. Checking that everything works

After installing or updating:

1. `docker ps` shows `sudoo-web`, `sudoo-panel`, `sudoo-gateway`, `sudoo-mail`, `sudoo-connector-panel`, and for each instance its connector, Odoo
   and database (paused and switched-off instances show only their connector).
2. `docker exec sudoo-panel sudoo.sh urls` prints the panel's link and every instance's link.
3. Open the panel's link and sign in (on a new server: the setup page, [section 3](#3-the-first-account)).
4. **Help** in the sidebar opens these pages.
5. As a super admin, **Settings, E-mail, Send a test** delivers a test e-mail (when e-mail is set up).
6. Create a small test instance (no repository, name `check`, the newest version, Community). It should be ready in
   about 2 minutes; open its link and sign in with the login on its **Access** tab.
7. On its page: **Restart**, then **Pause** (menu), then open its link: "Starting up" appears and Odoo opens by
   itself.
8. Delete it (menu, **Delete**). A backup appears under **Backups**, and `docker ps` no longer lists the instance.
9. The logs show no errors: `docker logs sudoo-panel 2>&1 | grep -i error` and `docker logs sudoo-web`.

---

## 13. Troubleshooting

| Symptom | Likely cause | What to do |
| :--- | :--- | :--- |
| The panel's link does not open | The link changed after a restart | `docker exec sudoo-panel sudoo.sh urls` |
| No link at all | `sudoo-panel` or the connector is not running | `docker ps -a`, `docker logs sudoo-panel`, then `cd /opt/odoo/manager && docker compose up -d` |
| The link opens but shows an error, or nothing | `sudoo-web` is not running or not starting | `docker logs sudoo-web`, then `cd /opt/odoo/manager && docker compose up -d` |
| A red or yellow banner "Something is wrong with the panel" | A plugin failed, a setting has a wrong value, part of the panel did not start or a background job keeps failing; the panel works around it | The banner says what and why ([When something fails](#when-something-fails)); fix the cause, then **Switch on again** for a plugin that was switched off |
| `sudoo-panel` is "unhealthy" | `/healthz` answers 503: the panel's own storage (`/opt/odoo/manager`) cannot be read | `docker logs sudoo-panel`; check the disk (`df -h`) and the folder's permissions |
| The setup code was lost | It is only printed once by the installer | `docker exec sudoo-panel sudoo.sh setup-code` |
| The setup page refuses even the right code | 5 wrong setup codes within 15 minutes blocked the address | Wait 15 minutes; check the code with `sudoo.sh setup-code` |
| Nobody can sign in (password lost, last super admin locked out) | | `sudoo.sh reset-password NAME`, or `sudoo.sh create-user NAME super_admin` ([section 11](#11-accounts-from-the-command-line)) |
| Lost phone or mailbox with the second factor | | An administrator uses **Remove second factors** on the Accounts page |
| "Too many failed attempts" at sign-in | Sign-in lockout (15 minutes) | Wait, or reset the password |
| "Wrong e-mail address or password" for an account created with `create-user` | The account has no e-mail address | Sign in with the user name, then add the e-mail address in **My account** |
| No daily backup of an instance | Nobody used it since its last daily backup, `DAILY_BACKUPS` is off, or the backup time has not come yet in `TIMEZONE` | Check **Settings, Backups**; the instance's **Activity** tab shows "Daily backup" jobs and why one failed |
| **Restore the latest** is greyed out | The instance has no `manual`, `daily` or `deletion` backup of a database it has | Click **Back up now** to take one, or use **Restore another backup…** for a backup of another instance |
| A backup is greyed out in the backup list | It is of another Odoo version, its version is unknown (no `manifest.json`), or it is an Enterprise backup and the instance is Community | The reason is shown next to it; use an instance of that version and edition |
| A restore failed | The backup file is damaged, or the database did not start | The **Activity** tab shows the step and the reason. Click **Rollback to before the restore** on the instance's page to go back |
| A copy of another instance sends no e-mail | It was neutralised on purpose | In Odoo, switch the outgoing mail servers and the scheduled actions you need back on |
| E-mail codes or the test e-mail do not arrive | Wrong mail settings, or Gmail refuses the normal password | **Send a test** (or `sudoo.sh test-email ADDRESS`) shows the reason. For Gmail, `SMTP_PASSWORD` must be an app password and 2-Step Verification must be on ([section 6](#6-e-mail)). Look in the spam folder. |
| "E-mail code" is not offered | No mail server set, or `email` not in `SECOND_FACTORS` | Set up e-mail ([section 6](#6-e-mail)); after changing `SECOND_FACTORS`, **Restart the panel** |
| A plugin setting changed in the browser has no effect | Plugin settings apply after a restart | Settings, Advanced, **Restart the panel** (refused while jobs run: wait for them) |
| A value changed in `.env` has no effect | The same setting was changed on the Settings page, which wins | Click **Use .env** next to it on the Settings page |
| "Starting up" for several minutes | Odoo fails to start | The instance's **Logs** tab |
| A job failed and "Why it failed" is not enough | The error details show only the lines that explain the failure | Read the whole technical log in the backend's log: `docker logs sudoo-panel 2>&1 \| grep 'job <id>'` (the job's id is in its address, `?job=<id>`); every line starts with `job <id> <instance>:` |
| "Starting soon" on a paused instance | `sudoo-panel` is down or restarting; only it can start an instance | `docker ps -a`, `docker logs sudoo-panel`; the instance starts once the panel is back |
| An instance's page says its gateway port is used by another program | Another program holds that port | `ss -ltnp 'sport = :<port>'` shows which; stop it, and the gateway takes the port within seconds |
| `docker logs sudoo-panel` says the gateway service does not answer | `sudoo-gateway` is stopped, restarting or hangs (the panel serves the instances meanwhile) | `docker logs sudoo-gateway`, then `cd /opt/odoo/manager && docker compose up -d gateway` |
| An access report line is red on New instance | The message says which: the app belongs to another account, is not installed on the repository's owner, the repository is not among its selected ones; or no app and no deploy key | Follow the button next to the line ([When a repository cannot be read](#when-a-repository-cannot-be-read)); or create a deploy key ([User manual](USER_MANUAL.md#8-github-access-private-repositories)) |
| GitHub's page after **Create GitHub App** or **Install** does not open | The panel's public address changed since the app was created (GitHub still has the old one) | Open the panel at its current address, **Code access**, **Refresh**. A new app: connect again |
| Pushes do not start updates at once | `github-app` is not in `UPDATE_TRIGGERS`, or GitHub cannot reach the panel | Settings, Plugins; on GitHub, the app's **Advanced** page lists recent deliveries and their answers |
| Update fails: "branch ... no longer exists on GitHub" (or "no such ref was fetched"); the instance page warns about it | The branch was deleted on GitHub, usually after its pull request was merged | Menu, **Switch branch**, choose the branch to follow now (for example `main`) |
| Update fails: "went in different directions" | Something was changed directly in the instance's `addons` folder | A developer resets that folder to the GitHub branch |
| Module changes not visible | The module was not upgraded | **Upgrade modules**, or turn on **Upgrade changed modules** |
| Instance "Stopped" | Odoo crashed, often out of memory | **Start**; pause other instances; `free -m` |
| "Cannot decrypt the value" in a log | `vault.key` was replaced or lost | Restore `vault.key` from its backup; otherwise recreate deploy keys, set the passwords on the Settings page again and reset account passwords |
| Deletion failed: "the database did not start, so no backup could be taken" | The instance's database server is broken | Nothing was deleted. Check `docker logs odoo-<name>-db-1`; to delete anyway, fix or remove the database by hand |
| JSON-2 API: 401 with a valid key | Odoo 20 API key without an expiry date | Create the key with an expiry date ([API](API.md)) |
| Requests over 100 MB, or over 100 seconds, fail | Limits of the free tunnel (`EXPOSURE=tunnel`) | Split uploads; run long operations in the background, or switch to `direct` ([section 14](#14-changing-how-the-server-is-reached)) |
| The browser warns about the panel's certificate | `EXPOSURE=direct` without a name for the panel: it uses its own certificate | Point a name at the server and set **Panel's name** (`PANEL_DOMAIN`) |
| The panel's name has no certificate | Port 80 is closed, or the name does not point at the server | Open TCP 80 and 443; check the name's A/AAAA records; **Settings, Addresses and domains** shows the reason |


### When something fails

The panel is built to stay up whatever goes wrong inside it, and to say what went wrong:

| What fails | What the panel does |
| :--- | :--- |
| A plugin cannot be imported or created (sign-in, second factor, storage, e-mail, rate limits, exposure, Enterprise add-on source, update trigger) | It is marked failed with the error (passwords and tokens removed), logged and written to the audit log. The built-in default is used instead: the panel's own accounts, its own storage, the default mailer, the built-in rate limiter, the default exposure. A failed Enterprise source turns only Enterprise off; a failed update trigger or second factor leaves only itself out. |
| A second-factor plugin fails | It is still asked for (shown as "not available right now"): an account that set it up is never let in without a second factor because it broke. It signs in with another factor it set up, or a recovery code. |
| A plugin raises on a call | Counted and shown the same way. Sign-in and rate limits are answered by the built-in default for that call; an e-mail plugin's error is an e-mail error the panel already handles. After `PLUGIN_FAILURE_LIMIT` failures in a row (5) it is switched off until an administrator clicks **Switch on again** in the banner. |
| A setting has a wrong value | That setting takes its default; the banner names it. |
| The engine, the database, the mail server or the hub do not answer when the panel starts | The panel starts anyway (health check, sign-in, the banner); the work that needs them is tried again with growing pauses until they answer. |
| A request raises | A clean error with a `request_id`; the same id is in `docker logs sudoo-panel` next to the error. The panel goes on serving. |
| A background job raises (monitor, backups, heartbeat, ...) | It is started again after `BACKGROUND_RESTART_SECONDS`, doubling up to `BACKGROUND_RESTART_MAX_SECONDS`; the other jobs never notice. |
| A job's command hangs | It is stopped after `JOB_COMMAND_MAX_HOURS` when it has no limit of its own, and the job fails. |
| The panel's process exits | The engine starts it again (`restart: unless-stopped`). |

`GET /api/v1/health` (super admins and administrators) lists the same problems. `/healthz`, which the engine's health
check calls, answers `ok`, `degraded` (the panel works around a problem: see the banner) or, with 503,
`unavailable` when the panel's own storage cannot be read.

### Installer checks

Every check the installer runs, what a failure means and what to do. A ✗ stops the installer before it changes
anything; a ! is a warning. `sudo sudoo-install check` runs them all without changing anything.

| Check | ✗ or ! means | Fix |
| :--- | :--- | :--- |
| Running as root | It was run without `sudo` | Run it with `sudo` (`... \| sudo bash`) |
| Operating system | ✗ Ubuntu older than 22.04 or Debian older than 12; ! another distribution (not tested) | `sudo do-release-upgrade` (Ubuntu) or upgrade Debian; elsewhere it may work |
| Architecture | Not amd64 (x86_64) or arm64 | Use an x86_64 or arm64 server |
| Service manager: systemd | The system does not boot with systemd (a container, WSL) | Use a server or VM with Ubuntu or Debian |
| Processor | Fewer than 2 cores | A server with 2 or more cores |
| Memory | ✗ under 2 GB; ! under 4 GB | A bigger server; at least add a swap file (`fallocate -l 2G /swapfile`, `mkswap`, `swapon`) |
| Free disk for /opt and /var/lib/docker | Under 20 GB free (5 GB for an update) | Free space (`docker system df`, `docker image prune`) or enlarge the disk |
| Clock | ! The clock is not synchronised | `sudo timedatectl set-ntp true` |
| Ports 80 and 443 for Direct | ! Another program listens on port 80 or 443, the server has no public address of its own, or a host firewall (ufw, firewalld) does not let them in | Stop the other program (`sudo ss -ltnp 'sport = :443'`), open the ports at the firewall and the hosting provider, or choose Proxy or Tunnel (`--exposure proxy` or `tunnel`) |
| Port ... is free | Another program listens on `PANEL_PORT`, `API_PORT` or `EVENTS_PORT` | `sudo ss -ltnp 'sport = :9000'` shows it; stop it, or set another port in `/opt/odoo/manager/.env` and run the installer again |
| Tools | curl, tar, openssl or ca-certificates is missing | Answer yes when asked, or `sudo apt-get install -y curl openssl ca-certificates` |
| HTTPS to github.com, ghcr.io, registry-1.docker.io, download.docker.com (and api.trycloudflare.com for a tunnel) | No connection | Allow outgoing TCP 443; check DNS (`getent hosts ghcr.io`) and any proxy (`HTTPS_PROXY`, and Docker's own proxy settings) |
| Port 7844 (tunnel only) | ! Outgoing 7844 is blocked | Allow outgoing TCP and UDP 7844 to `*.argotunnel.com` |
| Docker Engine | Missing, from a snap, not running, or older than 24 | Answer yes to install or start it; a snap: `sudo snap remove docker`, then run again; old: upgrade from Docker's repository |
| Docker Compose | The Compose v2 plugin is missing | Answer yes, or `sudo apt-get install -y docker-compose-plugin` (Ubuntu's `docker.io`: `docker-compose-v2`) |
| Docker buildx | ! Missing (only needed to build images yourself) | `sudo apt-get install -y docker-buildx-plugin` (or `docker-buildx`) |
| Control groups | ! cgroup v1 | Boot with cgroup v2 (`systemd.unified_cgroup_hierarchy=1`), the default on Ubuntu 22.04+ and Debian 12+ |
| Docker starts after a reboot | ! Not enabled | `sudo systemctl enable docker` |

| Message after the checks | What to do |
| :--- | :--- |
| "There is no terminal to ask, so nothing was changed." | Run the printed command (the same, with `--yes`). |
| "The licence agreement must be accepted, and there is no terminal to ask" | Read the agreement at the printed address, then run the same command with `--accept-licence` ([section 22](#the-installer)). |
| "Could not download ghcr.io/sudoo-sh/..." | Check access to `ghcr.io`; `docker pull` the image by hand to see Docker's message. |
| "The signature of ... could not be verified" | Do not install it; report it ([Security](SECURITY.md#13-releases-and-signatures)). |
| "Sudoo.sh did not become healthy." | `docker logs sudoo-panel` names the problem (usually `.env`); fix it and run `sudo sudoo-install update`, or go back with `sudo sudoo-install update --rollback`. |
| "These containers changed meanwhile" | The installer does not touch instances or connectors; the panel itself may have started or paused an instance. Check `docker ps`. |
| "No earlier version is kept on this server." | A rollback needs an update made by this installer; install a given version with `update --version X`. |

### An ERPNext instance is not created

While an image is built, the code of its apps runs on this server. The panel therefore shuts the build in: it reaches
public addresses on ports 443 and 80, and never this server, its instances or the network the server is in.

Before a creation the panel checks what a build needs, and refuses with the reason: Docker 28 or later, Docker's build
tool (buildx, part of the panel), free memory (`FRAPPE_BUILD_MEMORY`, 4 GB) and free disk (`FRAPPE_BUILD_DISK_GB`, 30 GB).
Memory and disk are checked again before new code of an instance is built (`FRAPPE_UPDATE_DISK_GB`); an instance whose
image is on the server already needs neither. `FRAPPE_CHECK_SERVER=false` lets a build start all the same.

| Message | Reason | What to do |
| :--- | :--- | :--- |
| This server's software is too old to keep the building of an instance away from the server's own network | Docker is older than 28 | Upgrade Docker Engine to 28 or later from Docker's repository |
| This server cannot build instances now | The panel cannot run `docker buildx` | `docker logs sudoo-panel` has the reason |
| too little free memory, too little free disk | Building needs them for a while; the image stays on the disk | Pause instances nobody uses, delete what is no longer needed, or lower the setting the message names |
| this server's software is too old to keep it away from the server's own network | Docker is older than 28; `docker logs sudoo-panel` says so too | Upgrade Docker Engine to 28 or later from Docker's repository |
| it could not be kept away from this server's own network | The networks, or what checks the addresses, did not start, or the check before the build failed | `docker logs sudoo-panel` has the reason. Often there is no free address range for a new network (`docker network ls`) |
| the build failed after it asked for addresses it may not reach | An app downloads from inside your network, or from another port | Allow the host in `FRAPPE_BUILD_ALLOWED_HOSTS` or the port in `FRAPPE_BUILD_PORTS` |

`FRAPPE_BUILD_ONLY_HOSTS` allows a list of hosts and nothing else. `FRAPPE_BUILD_NETWORK=open` turns the protection
off: any app can then connect to whatever this server can, other instances included.

---

## 14. Changing how the server is reached

`EXPOSURE` can be changed later on **Settings, Addresses and domains, How people reach this server**: the page shows
the current mode and the panel's address, explains what the change does, and the change applies when the panel
restarts (**Restart the panel**). It offers `direct`, `proxy` and `tunnel`; a change that would move the web service
to another address (from or to `host-ports`, or `proxy` with `PROXY_LISTEN` other than `127.0.0.1`) is refused there:
change `EXPOSURE` in `/opt/odoo/manager/.env` instead and run `cd /opt/odoo/manager && docker compose up -d`. The
gateway, the instances and their data stay as they are; only the addresses change.

| From | To | Before switching |
| :--- | :--- | :--- |
| `tunnel` | `direct` | Open TCP 80 and 443; point a name at the server and set **Panel's name**. A `.env` written by an earlier release has `CUSTOM_DOMAINS=off`: set it to `acme` (or empty) to serve custom domains. The `sudoo-connector-*` connectors keep running until removed (`docker rm -f $(docker ps -aq --filter name=sudoo-connector-)`). |
| `tunnel` or `direct` | `proxy` | Set up the proxy first ([Public addresses](concepts/PUBLIC_ADDRESSES.md#4-proxy)), with `PANEL_DOMAIN` or `PUBLIC_HOST`. |
| `direct` or `proxy` | `tunnel` | Nothing; the connectors start with the panel. |

Keep the Settings page open at the current address until the new one works. If the panel cannot be reached
afterwards, set `EXPOSURE` back in `.env` and run `docker compose up -d`, or reach it through SSH
([section 7](#7-public-addresses)). The options are compared in
[Public addresses](concepts/PUBLIC_ADDRESSES.md#2-choosing).

---

## 15. The GitHub App

The panel reads private repositories through **one GitHub App of its own**, created by GitHub from a description
the panel sends (GitHub's "App Manifest" flow). Nothing is copied by hand: no keys, no secrets, no webhook per
repository. Only super admins connect, install and disconnect it.

What the app may do, and nothing more:

| | |
| :--- | :--- |
| Repository permissions | **Contents: read**, **Metadata: read** (no write to code); **Commit statuses: write**, to show each build's result next to its commit ([Commit statuses](#commit-statuses)); **Pull requests: write** and **Issues: write**, to hear of pull requests and write one comment on each with its preview's link ([Pull-request previews](#pull-request-previews)); **Administration: write** only when you allow it, to create empty repositories for new projects ([below](#creating-repositories-for-new-projects)) |
| Optional: Contents: write | Grant **Contents: write** on a repository in GitHub (the app's page, Permissions, accept the change) to let "New branch" in the panel create the branch there. Without it the dialog shows the git commands instead. The panel only creates a branch reference with it; setting `BRANCH_CREATE_FROM_PANEL` turns it off. With `BRANCH_MERGE_BY_PANEL` on (off by default), the merge review's **Merge** uses it too, for one call: `POST /repos/{owner}/{repo}/merges` of the reviewed commit (GitHub's REST reference lists Contents: write for it); never into a production branch unless `BRANCH_MERGE_PRODUCTION_ALLOWED`. |
| Optional: Pull requests: write for the merge review | With `BRANCH_MERGE_PR_BY_PANEL` on (off by default), the merge review's **Open a pull request** calls `POST /repos/{owner}/{repo}/pulls` (Pull requests: write) with a token limited to that one repository and permission. Without it, or with the setting off, the review links to GitHub's own pre-filled pull request page, where people merge with their own rights. Each button appears only where GitHub reports the permission, read again before each call. The panel never changes the repository's default branch: after **Use this branch for production** it shows the steps. |
| Events | **Push**, **Create**, **Delete** (branches), **Pull request**, plus the installation events GitHub always sends |
| Visibility | Public when made by **Connect a repository** (whoever manages a repository can add it; the panel uses only [what it accepted](#whose-installations-count)); private when made with **Connect GitHub**: only the account that owns it can install it |
| Webhook | `<panel address>/hooks/github-app`, signed with a secret GitHub creates |

### Whose installations count

Anyone on GitHub can install a public app. The panel uses an installation only when one of these is true, and every
other one is ignored: no code is read, no repository listed, its events are answered without being handled, and nothing
about it is stored.

* It gives the app a repository that someone who may manage it in the panel is connecting with **Connect with GitHub**.
  The panel asks GitHub about that repository itself; an installation number in a link proves nothing.
* A super admin accepted the account by name (`POST /api/v1/github/app/installations` with `{"account"}`).
* The app is private and the installation is on the account that owns it, or the panel used it already before.

An accepted installation keeps counting when repositories are added to it or removed from it on GitHub. Who sees a
project's repository in the panel does not change: only people who may manage the project.

GitHub lets a repository admin install an app when it asks for no Administration and for nothing about the organisation,
and the organisation has not turned this off. Otherwise GitHub offers **Request**: an owner of the organisation
approves, and the repository is ready by itself. The app made by **Connect a repository** therefore has no
**Members: read**: sign-in for members of an organisation (`GITHUB_SIGN_IN_ORGS`), access by GitHub team, creating
repositories and the repository guard need an app made with **Connect GitHub** under the organisation.

### Using an app from before for other accounts

An app that is connected already keeps working and needs no change. It is private. To add it to repositories of other
accounts, open its settings on GitHub (**Code access**, **GitHub App**, **App settings**):

1. **Advanced**, **Make public**.
2. So that people who manage only a repository can add it: **Permissions and events**, set **Organization permissions**,
   **Members** and **Repository permissions**, **Administration** to **No access**. What stops working then is in the
   paragraph above. Leave them when an owner of each organisation adds the app.

The panel notices within ten minutes. GitHub does not let an app become private again while other accounts have it.

### Which account should own the app

For an app that everyone can add, this does not matter: it belongs to whoever created it. If that person leaves, transfer
it on GitHub (**Advanced**, **Transfer ownership**). The rest of this section is about a private app.

A private GitHub App can be installed **only on the account that owns it**. An app created on your personal account
can never read the repositories of your company's organisation, and an app created under the organisation cannot
read your personal repositories. The panel connects one app, so choose its owner by where the instances' code is:

| The code is in | Create the app under | Other repositories |
| :--- | :--- | :--- |
| A company organisation (the usual case) | The organisation (**An organisation** in step 2 below). An owner of the organisation on GitHub has to do it | Personal or other repositories: deploy keys ([User manual](USER_MANUAL.md#8-github-access-private-repositories)), one per repository |
| Your personal account only | Your account (**My personal account**) | Company repositories: deploy keys, or reconnect the app under the organisation |

The app stays private and never writes code either way. Connecting a second app at the same time is not
supported: each app has its own private key, webhook secret and webhook, and one app per panel keeps that simple and
safe.

An app already connected under the wrong account (for example created on a personal account when the repositories
are the company's): click **Disconnect**, delete the old app on GitHub (the links the panel shows), then **Connect
GitHub** again and choose **An organisation**. Instances keep their code; they get new code again once the new app is
installed on the organisation.

### Connecting

1. Sign in as a super admin, open **Code access** and click **Connect GitHub**.
2. Answer **Whose repositories will the instances use?**: **An organisation** (a company's repositories) or **My
   personal account** (see [Which account should own the app](#which-account-should-own-the-app)). For an
   organisation, type its name as in `github.com/<name>`; you must be an owner of the organisation (GitHub refuses
   otherwise). Click **Continue on GitHub**.
3. GitHub shows **Create GitHub App for &lt;account&gt;** with the name filled in, for example
   `Sudoo.sh panel-3f9a`. The name must be unique on all of GitHub; change it if GitHub says it is taken (34
   characters at most). Click **Create GitHub App for &lt;account&gt;**.
4. GitHub sends you back to the panel, which exchanges GitHub's one-time code for the app's credentials (within
   an hour, and only for the connection this browser session started) and shows "GitHub App created".

The private key, the webhook secret and the client secret are stored encrypted with the vault key in
`/opt/odoo/manager/keys/github-app.json`. They are never shown again, not even to super admins.

### Installing

1. Click **Install on GitHub**. GitHub offers only the account that owns the app (the app is private).
2. Choose **All repositories** or **Only select repositories** (then pick them), and click **Install**.
3. GitHub sends you back; the panel checks the installation with GitHub and lists it under **Installed on** (**Accounts and settings** in the card). In an
   organisation where you are not an owner, GitHub sends a request to the owners instead.

The panel also reads the app's installations from GitHub by itself, at most once a minute: when the Code access
page opens and before it checks a repository. An installation made directly on GitHub, approved later by an
organisation owner, or whose return to the panel never arrived therefore shows up without pressing **Refresh**
(which reads them at once). The panel uses, for each repository, the installation of the repository's owner.

### When a repository cannot be read

When the panel cannot read a repository (the **New instance** page's check, or the first step of creating an
instance), it says what applies, with a button to fix it:

| Message begins with | What it means | What to do |
| :--- | :--- | :--- |
| The panel's GitHub App belongs to &lt;account&gt; | The repository's owner is another account; a private app cannot be installed there | [Make the app public](#using-an-app-from-before-for-other-accounts), reconnect it under that organisation ([Which account should own the app](#which-account-should-own-the-app)), or use a deploy key |
| The GitHub App is not installed on &lt;owner&gt; | The app belongs to that account but has no installation there | **Install on &lt;owner&gt;** |
| The GitHub App's installation on &lt;owner&gt; is suspended | Someone suspended it on GitHub | Unsuspend it in the installation's settings on GitHub |
| The GitHub App is installed on &lt;owner&gt;, but &lt;repository&gt; is not among the repositories it may read | The installation has **Only select repositories** | **Choose repositories** and add it |
| The GitHub App can read the repositories of &lt;owner&gt;, but GitHub does not know &lt;repository&gt; | The address is wrong | Check the address |

Without a connected app, the message advises a deploy key instead.

### How the panel uses it

* For each installation the panel asks GitHub for an **installation access token**: read-only, valid one hour. The
  request is signed with a short JSON Web Token (RS256, valid nine minutes) made from the app's private key. Tokens
  are reused until five minutes before they expire, kept encrypted in memory (`MEMORY_DIR`).
* git receives a token only from the panel's credential helper, when GitHub asks for credentials. Tokens are never
  written into repository addresses, `.git/config` or job logs. Submodules on GitHub whose owner has an installation
  are read the same way.
* The **New instance** page lists the repositories of all installations, and branches come from GitHub's API.
* With `github-app` in `UPDATE_TRIGGERS` (the default for new servers), a push updates the instances that follow
  the branch within seconds; keep `polling` next to it as a safety net. On a server installed earlier, add
  `github-app` on the Settings page (Plugins) and restart the panel.
* Every two minutes the panel compares its public address with the app's webhook address and, when the default
  public-link extension gave the panel a new address, updates the webhook on GitHub (an audit-log entry says so).

### Projects allowed as submodules

One installation token reads every repository the GitHub App is installed on. So the panel does not download a
submodule that is the repository of **another project** of this panel: otherwise anyone who may work in project A
could get the code of a project B they were never given, by naming B's repository in A's `.gitmodules`. The job stops
at **Downloading the code** and says which submodule (its path and repository), which project it belongs
to and what to do, with a button to the setting. This holds for a relative address (`../other`) and for the submodules of
a submodule too. Putting back the code an instance had before an update uses what is on the server and is not refused.

When project A really uses project B's repository as a submodule (a shared module repository that is also deployed on
its own), allow it on A:

1. Open project A, **Settings**, **Projects allowed as submodules**, and choose **Add a project**.
2. Pick B. You need to be able to manage project A (**Manage projects**) and to have access to the whole of project
   B: the panel checks both, refuses otherwise, and writes the change to the activity log.
3. Run the job again (create the instance, or **Get latest code**).

From then on, everyone who works in A gets B's code through A's instances: allow only projects whose code they may
see. Removing B from the list needs only the right to manage A. A super admin can still allow every project's
repository everywhere with `SUBMODULES_OF_OTHER_PROJECTS` (**Settings**, **Security**, with "Confirm it's you";
[Configuration](CONFIGURATION.md)), as before the list existed. API: `PUT /projects/<id>/submodule-projects`
([Panel API](PANEL_API.md#projects)).

The other submodule checks name the submodule too: one whose address is on a private or local network, whose host
cannot be found, that uses a way of fetching other than https or ssh, or that is nested more than eight levels deep
is not downloaded, and the message says what to change in `.gitmodules` ([Security](SECURITY.md)).

* When a build of a project's branch starts and ends, the panel sets the commit's status on GitHub with a separate
  token that may only write statuses ([Commit statuses](#commit-statuses)).
* For pull-request previews the panel reads open pull requests and writes its one comment per pull request with a
  separate token that has only the installation's **Pull requests** and **Issues** access, valid one hour and kept in
  memory only. Without these permissions previews still work from the webhook, without the comment
  ([Pull-request previews](#pull-request-previews)).

A repository that still has a deploy key keeps using it. **Change how it's connected** in the menu of its line on **Code
access** switches it to the app, and removes the key once the app can read the repository.

### Creating repositories for new projects

A new project can start from a **new, totally empty repository** that the panel creates in an organisation
([Projects and branches](#24-projects-and-branches)). That needs one more permission, **Administration: Read and
write** (creating repositories), which the app does not have unless you give it:

* **When connecting:** tick **Also allow creating repositories** on the Code access page before **Connect
  GitHub**; the app is created with the permission.
* **For an app connected earlier:** on GitHub open the app's settings, **Permissions and events**, **Repository
  permissions**, set **Administration** to **Read and write** and save. GitHub then asks an owner of each
  organisation to accept the new permission (an e-mail, and a banner on the installation's page). The new-project
  wizard shows both links and **Check again** once it is accepted.

The panel uses the permission only for creating a repository: it asks GitHub for a separate token with
Administration: write and Metadata: read, valid one hour, used for that one call and never kept; the tokens git uses
stay read-only. A repository is created private (unless chosen otherwise), with no README and no branch. GitHub lets
an app create repositories only in **organisations**: for a personal account, create an empty repository on GitHub
and link it. Each creation is in the audit log ("repository created on GitHub").

### Checking a project's connection

On a project's **Settings** tab, **GitHub connection, Check connection** checks every part of the project's link to
GitHub at once, like **Verify Deploy Key** and **Verify Webhook** on Odoo.sh, and changes nothing:

| Check | What it looks at |
| :--- | :--- |
| Repository | The server can read the repository (through the App, a deploy key, or as a public repository). |
| GitHub App installation | The App is installed on the repository's owner, not suspended, and covers the repository (all repositories, or among the selected ones). |
| Permissions and events | **Contents: read** and **Metadata: read** are needed; **Commit statuses: write** (builds shown on commits) and the push, create and delete events (changes arrive at once, not at the next poll) are recommended. |
| Webhook | The App's webhook goes to this panel's address, and its latest deliveries for this repository (or the App's) arrived; a failed delivery links to the App's **Advanced** page on GitHub, where it can be redelivered. A delivery is handled once: the same delivery sent again, or the same push sent by the App and a repository webhook, updates the instances once (a delivery that failed is handled when it is sent again). |
| Submodules and deploy keys | Every submodule of the default branch can be read; a private one the App does not cover needs a deploy key. |

Each check that fails or warns says what to do and links to the page where it is done. The check needs
`projects.manage` in the project and is in the audit log (`GitHub connection checked`). API:
`POST /api/v1/projects/<id>/github/check` ([Panel API](PANEL_API.md#projects)).

### Disconnecting

**Disconnect** deletes the app's credentials, installations and tokens from the server, and shows two links: one to
uninstall the app from each account, one to the app's settings on GitHub, where **Advanced, Delete GitHub App**
removes it for good. Do both: until then the app still exists on GitHub (without its private key it can do
nothing). Instances of private repositories cannot get new code until an app is connected again or deploy keys are
added.

Every step (connection started, refused, connected, installed, refreshed, forgotten, disconnected, webhook address
changed) is recorded in the audit log.

### Sign-in with GitHub

The same app can also identify people, so staff and developers sign in with **Continue with GitHub** instead of a
password. The panel uses GitHub's web flow with a one-time `state` and PKCE, and GitHub sends the browser back to the
panel's own address, `<panel address>/login/github`. The person's GitHub token is used for a few seconds (who they
are, their verified e-mail address, their organisations) and revoked at once; it is never stored. What the panel
keeps on the account: the GitHub user id, the login and the verified primary e-mail address.

**An app connected from now on** is created with everything sign-in needs: `/login/github` as its callback URL,
**Email addresses: read** (account permission) and **Members: read** (organisation permission).

**An app connected before this version** needs one step on GitHub, once:

1. Open the app's settings on GitHub (the **Settings on GitHub** link on the panel's **Code access** page).
2. Under **Identifying and authorizing users**, add the **Callback URL** `https://<panel address>/login/github`
   (several are allowed: add one per address the panel is opened at). Leave **Request user authorization (OAuth)
   during installation** off. Click **Save changes**.
3. Optional but recommended, under **Permissions & events**: **Account permissions, Email addresses: Read-only**
   (without it nobody is linked by e-mail address, only by GitHub login) and, when you use
   `GITHUB_SIGN_IN_ORGS`, **Organization permissions, Members: Read-only**. Save; each installation's owner then
   accepts the new permissions on GitHub (GitHub e-mails them).

Then turn it on: **Settings, Sign-in and security, GitHub sign-in**, `GITHUB_SIGN_IN` on.

**Who may sign in with GitHub:**

| Who | What happens at the first sign-in |
| :--- | :--- |
| Someone with an account whose **GitHub user name** you typed (Accounts, **Sign-in**) | The account is linked to that GitHub account once the sign-in succeeded, the account's second factor included |
| Someone with an account whose e-mail address is their **verified** primary address on GitHub | Linked once the sign-in succeeded, the account's second factor included. An address GitHub has not verified never links anything |
| Someone with a pending invitation naming their GitHub user name or their verified address | The invitation is accepted and the account created, with the invited role (refused for an invitation that cannot be accepted: [Inviting clients](#inviting-clients)) |
| A member of one of `GITHUB_SIGN_IN_ORGS` | An account is created with `GITHUB_SIGN_IN_ROLE` |
| Anyone else | Refused, and recorded in the audit log |

After the first sign-in, the account is found by its GitHub user id, which never changes, so renaming the GitHub
account changes nothing. People link or unlink GitHub themselves on their account page; an administrator can unlink
it on the **Accounts** page.

**Second factor.** GitHub counts as the first factor, like a password: `REQUIRE_SECOND_FACTOR` still asks for the
panel's code afterwards. With `GITHUB_SIGN_IN_SKIPS_SECOND_FACTOR` on, people whose GitHub account has two-factor
authentication on skip the panel's code. That is easier, but the panel then trusts GitHub's 2FA and session: whoever
holds a signed-in GitHub session can sign in. Keep it off for panels that run production data.

**Project access from GitHub.** With `GITHUB_ACCESS_FROM_REPOSITORIES` on (the default when GitHub sign-in is on), a
linked person's access to a project follows their permission on the project's repository:

| GitHub permission | Project role |
| :--- | :--- |
| admin | Admin |
| maintain | Maintainer |
| write | Developer |
| triage | Tester (Viewer in a project that keeps the earlier access model) |
| read | Viewer or Tester, as the project chose (below) |
| none | none: the project is hidden |

**What read gives.** Read is the permission everyone has on a public repository and the usual base permission of an
organisation, so it should not by default let someone open Odoo on staging and development (Connect). `GITHUB_READ_ROLE`
(`viewer` by default) sets what read gives in projects made from now on. Projects made earlier keep Tester until a
project Admin changes it on the project's **Access** tab, in **Access from GitHub** (or `PUT
/projects/<id>/access/github-read-role`), so nobody gains or loses access by an upgrade. Triage always gives Tester.

GitHub works the permission out from everything that gives it, the repository's teams included; the project's
**Who can do what** names the team ("via team acme/backend") when one gives it.

* The permission is read with the app's own installation token at each sign-in and every
  `GITHUB_ACCESS_CHECK_MINUTES` (15). Someone removed from the repository loses the project at the next reading.
* A grant to the person on the project's **Access** tab always wins (also "none"); otherwise the highest of GitHub's
  role, their panel teams' grants and their GitHub teams' grants applies ([Project roles](#project-roles)).
* Super admins and administrators are not limited by it. A repository the app is not installed on is not checked:
  the panel's own rules apply to it.
* The project's **Access** tab lists each linked person with their GitHub permission and level, and a Project Admin
  chooses there what read gives in this project (Viewer or Tester).

### Project roles

Inside a project, what someone may do is decided by their **project role**, per stage. Panel roles keep only the
panel-wide rights (accounts, settings, tokens, the audit log, plugins, GitHub, servers): super admins and
administrators have every right in every project, and a new panel role, **Member**, has no rights by itself.

| Role | Development | Staging | Production | The project |
| :--- | :--- | :--- | :--- | :--- |
| **Viewer** | see branches, status, history, builds | the same | the same | nothing |
| **Tester** | see, and open Odoo signed in (**Connect**) to try it | the same | nothing: production is not shown | nothing |
| **Developer** | everything: logs, shell, database, backups, Connect, passwords, create, update, delete, restore | see, Connect to test, logs; no shell, database, backups or passwords | only that it exists, its history, builds and status | nothing |
| **Maintainer** | as Developer | as Developer in development, staging data included | logs and monitoring, Connect (with the production confirmation), backups (list and download), restart and new code; never its shell, database, restores, deletion | nothing |
| **Admin** | everything | everything | everything | settings, stages, access, roles and locks |

**Where a role comes from**, highest first:

1. A role given to the person on the project's **Access** tab: it always wins, also "No access".
2. Otherwise the highest of: the roles given to their panel teams, the roles given to **GitHub teams** they are in
   (type **GitHub team** on the Access tab, `organisation/team-slug`), and their GitHub repository permission
   (above).
3. Otherwise, in a project open to everyone, their panel role's usual role: Viewer, Developer or Maintainer for
   those panel roles, nothing for Members.

Locks still close a branch to everyone they do not allow, administrators included.

**Changing what a role may do.** Each project's **Access** tab shows the matrix: one row per right and stage, one
column per role. An admin of the project ticks or unticks any cell (Admin is fixed) and saves; **Back to the
defaults** removes the project's changes. Only the changed cells are stored, so better defaults of later versions
still reach the others.

**GitHub teams.** Their members are read with the GitHub App's installation token, which needs **Organization
permissions, Members: Read-only** (added once on the App's settings page; each installation's owner accepts it).
They are read again every `GITHUB_ACCESS_CHECK_MINUTES`: joining or leaving the team on GitHub changes the access in
the panel, with the e-mails below.

**Access e-mails** (`ACCESS_EMAILS`): people are told when they get access to a project, when their role there
changes and when it ends, whoever made the change (a person, a team, GitHub). The last role each person was told
about is kept, so a change is told once. The texts are on the **E-mail templates** page, in English and Arabic
(`access_granted`, `access_changed`, `access_removed` and their `_ar` versions); each person gets their own
language.

**Panel role e-mails** (`ROLE_CHANGE_EMAILS`, on by default): when you raise or lower an account's panel role on the
**Accounts** page (Administrator to Super admin, Super admin back to Administrator, Maintainer to Viewer, and so on),
the person gets an e-mail: the old and new role, who changed it and when, what they can now do or can no longer do,
and that they were signed out. A new super admin is also told that the next sign-in asks for the authenticator app
(`SUPER_ADMIN_REQUIRES_AUTHENTICATOR`). Raised or lowered is decided by the roles' permissions, not their names. The
texts are `role_raised` and `role_lowered` (and their `_ar` versions) on the **E-mail templates** page. Nothing is
sent when the setting is off, e-mail is not set up or the account has no address; a failing mail server never stops
the change, and every e-mail sent or failed is in the audit log.

**Temporary access** (`ACCESS_REQUESTS`, `ACCESS_REQUEST_MAX_HOURS`): anyone with access to a project can ask, on its
Access tab, for a higher role in one stage for a few hours, with a reason ("Maintainer in production for 2 hours to
read the import's logs"). The project's admins get an e-mail and approve or refuse it on the same tab; nobody
decides on their own request. An approved request adds the rights of that role in that stage only, and ends by
itself. Other parts of the panel can add conditions that refuse it, at the request, at the approval and at each
use; the client portal uses this for its client's switches. Every step is in the audit log.

**Access review** (`ACCESS_REVIEW`, `ACCESS_REVIEW_DAYS`): every 30 days each project's admins receive the list of
who has access, with their role and where it comes from. The first review of a project is sent one interval after
the upgrade, never at once.

**Who can do what.** The Access tab lists every person with access, their role, where it comes from (given, a team,
a GitHub team, GitHub, their panel role, administrator) and how many rights they have in each stage (the list shows
when the pointer rests on it). `GET /api/v1/projects/<id>/access/people` gives the same.

**Upgrading.** Projects made before this version keep the **earlier access model** (the panel role limited by the
project's grant, the same in every stage), so nobody gains or loses access by the upgrade. Each such project's Access
tab offers **Switch to project roles**: it first shows, person by person, the role they get and the rights that
change, and keeps everyone's role with a grant on the project where the default would differ. The switch cannot be
undone (grants can be changed afterwards). New projects use project roles (`PROJECT_ACCESS_MODEL`).

### Ways to sign in

Each account signs in with one or more of **Password**, **E-mail code** (a 6-digit code sent to its address, no
password) and **GitHub**. Without a choice, staff accounts use `SIGN_IN_METHODS` (`password,github`) and client
accounts `CLIENT_SIGN_IN_METHODS` (`email_code`). Change them for one account on the **Accounts** page, **Sign-in**.

* **Break glass:** at least one super admin always keeps a password. The panel refuses to take Password away from
  the last super admin that has one, to demote or delete them, or to set `SIGN_IN_METHODS` without `password` unless
  a super admin has Password chosen on their own account.
* E-mail codes need e-mail to be set up and `EMAIL_CODE_SIGN_IN` on. The sign-in page answers the same whether an
  account uses the address or not. Each address (an IPv6 address counts as its /64) may ask for `EMAIL_CODE_SENDS_PER_HOUR` codes an hour, and each
  account is sent at most `EMAIL_CODE_SENDS_PER_HOUR_PER_ACCOUNT` (10) an hour from all addresses together; wrong
  codes count like wrong passwords. After an e-mail code, the e-mail code is not accepted again as the second factor.
* Every sign-in, link and unlink is in the audit log, and the sign-in e-mail says which way was used.

---

## 16. Alerts

The panel tells the right people when something needs attention, so nobody has to watch the dashboard. Set it up on
the **Settings** page, **Alerts** tab (`/settings?tab=alerts`); every switch, threshold and duration there is a
setting with a default ([Configuration, Alerts](CONFIGURATION.md#alerts)).

### What is alerted

| Alert | When | Setting |
| :--- | :--- | :--- |
| A job failed | Any job on an instance fails. The alert carries the plain hint the panel shows next to the job, the step that failed and a link that opens the job. | `ALERT_JOB_FAILED` |
| An update failed | An update failed and the instance was put back to its previous code and database (`SAFE_UPDATES`), or putting it back failed too (the before-update backup is then kept for a restore by hand). | `ALERT_UPDATE_FAILED` |
| A backup failed | A manual or daily backup failed. | `ALERT_BACKUP_FAILED` |
| An instance is down | An instance that should run (not paused, not switched off, no job on it) is stopped, or Odoo in it does not answer, for `ALERT_INSTANCE_DOWN_MINUTES` (5). While Odoo installs or updates modules it answers nobody; that does not count as down (`ALERT_WAIT_FOR_MODULES`), as long as it moves. When nothing moves in it for `STALL_MINUTES` (3), the alert says that it is stuck, at which module, and why when that can be told. The instance's page then offers what gets it out: end the program or the open change it waits for, or stop the installation and put back the modules that were not finished (an ordinary restart begins it again). | `ALERT_INSTANCE_DOWN` |
| Disk almost full | The disk holding the instances and backups has less than `ALERT_DISK_FREE_PERCENT` (10 %) free. | `ALERT_DISK` |
| Storage near or over its quota | An instance's database and files reach `STORAGE_WARNING_PERCENT` (80 %) of its stage's storage quota, and again when they are over it (production: every day until it is back under) ([Resources and priority](#resources-and-priority)). Nothing is stopped. | `ALERT_STORAGE` |
| Memory high | Server memory stays at or above the capacity warning (`CAPACITY_WARNING_PERCENT`, 85 %) for `ALERT_MEMORY_MINUTES` (10). | `ALERT_MEMORY` |
| Changed outside the panel | An instance's Odoo, database server or files were changed by hand ([Hardened instances](#hardened-instances-and-changes-made-by-hand)). | `ALERT_DRIFT` |
| No public link | The panel, or an instance that is online, has had no public address for `ALERT_PUBLIC_LINK_MINUTES` (10): its tunnel connector stopped, for example. | `ALERT_PUBLIC_LINK` |

When a problem that lasts is over (the instance answers again, the disk has room, memory is back below the warning,
the link is back), a **resolved** notice follows, unless `ALERT_RECOVERY` is off. A paused, switched-off or deleted
instance is not watched; an open alert about it is closed without a notice. While a job runs on an instance (a
restart, an update), the countdown waits.

### Who receives them

* **E-mail**: every super admin with an e-mail address (`ALERT_SUPER_ADMINS`, on by default) and the addresses in
  `ALERT_EMAILS` (an on-call mailbox, say). E-mail must be set up ([E-mail](#6-e-mail)).
* **Webhooks**: up to three (`ALERT_WEBHOOK_1_URL` to `ALERT_WEBHOOK_3_URL`), each in a format: `json` (the panel's
  own JSON, signed), `slack`, `discord` or `teams` (paste the incoming webhook address from Slack, Discord or a
  Teams workflow).
* **The bell** at the top of the panel (the notification centre) lists the latest alerts for everyone who may read
  the audit log (super admins and administrators), next to the pushes and builds each person may see; new ones appear
  as they happen, and the bell counts those not seen yet. Each person marks their own seen or unseen and deletes
  their own; nobody else's list changes. `NOTIFICATIONS_KEEP_DAYS` (0: no age limit) and `NOTIFICATIONS_KEEP_ITEMS`
  (500) decide how much it keeps ([Configuration, Alerts](CONFIGURATION.md#alerts),
  [User manual, Notifications](USER_MANUAL.md#notifications)).

### Other e-mails to super admins

Super admins also get e-mails that are not alerts. Each kind has a switch on the **Alerts** tab, group **Other e-mails
to super admins**; all are on by default, and each is about super admins only: administrators, project admins and
clients who get the same e-mail still get it.

| E-mail | Setting |
| :--- | :--- |
| A newer version of the panel | `SUPER_ADMIN_MAIL_UPDATES` |
| Plugins and premium features: licence ending, switched off, back on, removed, files changed (security) | `SUPER_ADMIN_MAIL_PLUGINS` |
| Someone asked for an account | `SUPER_ADMIN_MAIL_ACCOUNT_REQUESTS` |
| An account shares its inbox with another one (security) | `SUPER_ADMIN_MAIL_SUB_ADDRESSES` |
| Someone changed who may reach an instance (security) | `SUPER_ADMIN_MAIL_ACCESS_RULES` |
| Planned maintenance | `SUPER_ADMIN_MAIL_MAINTENANCE` |
| What a project's admins get: access requests, access reviews, forced and scheduled updates | `SUPER_ADMIN_MAIL_PROJECTS` |
| Someone asked for a demo | `SUPER_ADMIN_MAIL_DEMO_REQUESTS` |

Keep the ones marked security on: when they are off, the event is only in the audit log. E-mails about a person's own
sign-in, second factor and password are not in this list and are not changed by these switches.

### Testing the recipients

**Send a test alert** next to the recipients and next to each webhook sends a test with the saved settings, and says
what went wrong when it fails. Save your changes first.

### How often

The same alert (same kind, same instance) is sent at most once in `ALERT_QUIET_MINUTES` (60). A repeat inside that
time is not sent again; the bell counts it on the alert already listed ("3 times"). With `ALERT_DIGEST` on, e-mails
come as one summary a day at `ALERT_DIGEST_TIME` (08:00 in `TIMEZONE`) instead of one per alert; webhooks and the
bell still get each alert at once.

### Webhooks in detail

A `json` webhook receives a POST with `Content-Type: application/json`:

```json
{"event": "alert", "id": "3f9c2a1b7d4e", "type": "instance_down", "severity": "problem",
 "title": "shop-main is down", "text": "Instance shop-main is stopped, for 5 minutes now. ...",
 "hint": null, "details": [], "instance": "shop-main", "link": "https://panel.example.com/i/shop-main",
 "count": 1, "at": "2026-11-17T08:00:00+00:00", "sent_at": "2026-11-17T08:00:01+00:00"}
```

`type` is one of `job_failed`, `update_failed`, `backup_failed`, `instance_down`, `disk`, `memory`, `drift`,
`public_link` and `test`; `severity` is `problem`, `recovered` (the problem is over) or `info` (a test). The header
`X-Sudoo-Event` repeats the type.

With a secret (`ALERT_WEBHOOK_<n>_SECRET`), every request carries
`X-Sudoo-Signature: sha256=<hex HMAC-SHA256 of the raw body, keyed with the secret>`. Check it before trusting the
body, in constant time, and ignore a `sent_at` older than a few minutes:

```python
import hashlib, hmac

def genuine(body: bytes, header: str, secret: str) -> bool:
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header)
```

Rules the panel keeps for every webhook:

* Only `https://` addresses (`http://` only for `localhost`), without a user name or password in them. An `https://` host must resolve to public addresses only (no private, loopback, link-local or shared
  address); a receiver inside your own network must be listed in `NOTIFICATION_ALLOWED_HOSTS`. The connection goes to
  the address that was checked.
* Redirects are never followed: a 3xx answer counts as a failed delivery.
* Each request may take `ALERT_WEBHOOK_TIMEOUT_SECONDS` (10); the body is at most 64 KB, and at most 64 KB of the
  answer is read.
* A webhook's address and secret are secrets: stored encrypted, never shown on the Settings page, never written to
  the audit log (a failed delivery is logged as "alert webhook failed", naming the webhook by its number).

### What an alert never contains

Alerts are written by the panel in plain words; they never copy a job's log, an instance's passwords, API tokens or
keys, and any address with a user name or password in it is masked. The link in an alert opens the panel, which asks
the reader to sign in.


### Project health score

Each project gets one score from 0 to 100 and a colour (green, amber, red; grey without a score), per production
branch and for the project (its worst production branch). It shows on the project's card (the **Projects** page and
the **Overview**) and, with the three things to fix first (each with a button to where it is fixed), every
production branch's signals and a chart of its history, at the top of the project's **Status** tab. `HEALTH_SCORE`
turns it off.

Each production instance is scored on these signals, 0 to 100 points each. An instance of another application than
Odoo is scored only on those it can have. For ERPNext these are the last backup, the last restore test (its newest safe
copy), the error rate, the response time, the growth, the certificate and the updates:

| Signal | Full points | No points |
| :--- | :--- | :--- |
| Last backup | up to `HEALTH_BACKUP_HOURS` (26) old | four times as old, or no backup |
| Last restore test (a staging instance rebuilt from production: a backup alone proves nothing) | up to `HEALTH_RESTORE_TEST_DAYS` (30) old | three times as old, or never |
| Code checks: the branch's latest build and its tests | success (warning: 60) | failed |
| Error rate over the last hour (the gateway's metrics) | 0 % | `HEALTH_ERROR_PERCENT` (5) |
| Response time over the last hour | up to `HEALTH_RESPONSE_MS` (800) | four times as long |
| Disk and database growth (the storage quota, and a week's growth from the score's history) | up to `HEALTH_GROWTH_PERCENT` (10) a week, under the quota's warning | five times as much, or over the quota |
| Certificate expiry (the instance's own domains) | `HEALTH_CERTIFICATE_DAYS` (21) or more left | expired |
| Odoo version support | among the newest `HEALTH_SUPPORTED_ODOO_VERSIONS` (3) of `ODOO_VERSIONS` (the oldest of them: 60) | older |
| Pending updates | none (a newer Odoo waiting: 70) | a failed update |
| Failed scheduled actions (Odoo 17 and later, read every `HEALTH_CACHE_MINUTES`) | none (25 points less each) | four or more |

A signal the panel cannot measure (no traffic in the last hour, no own domain, an older Odoo) is left out, never
guessed, and the card says how much of the score was measured. The score is the average of the measured signals
weighted by `HEALTH_WEIGHT_<SIGNAL>` (0 leaves one out); colours from `HEALTH_GREEN` (80) and `HEALTH_AMBER` (50).
A point of history is kept every `HEALTH_RECORD_MINUTES` (60) for `HEALTH_HISTORY_DAYS` (90); the project list shows
the last one. Everyone who sees the project sees its score; branches hidden from them are left out of the detail.
All of these are under **Settings**, **Instances**, **Project health score**.

### Project status and notifications

Next to the alerts for the whole panel, each project has a **Status** tab and its own **Notifications**, as Odoo.sh
has a status page and chat notifications. Settings: [Configuration, Project status and
notifications](CONFIGURATION.md#project-status-and-notifications).

**Status checks.** Every `STATUS_CHECK_INTERVAL_SECONDS` (60) the panel checks, for each project:

| What | Up when | Degraded when |
| :--- | :--- | :--- |
| Each production instance | `GET /web/health` through the instance's own gateway port answers below 500 within `STATUS_CHECK_TIMEOUT_SECONDS` (it is not counted as a visit) | It answers slower than `STATUS_SLOW_MS`, or fails while a job runs on it or while it installs modules (one that hangs is down) |
| The server | The monitor measured it recently (its heartbeat) | The disk is below `ALERT_DISK_FREE_PERCENT` free, or memory above `CAPACITY_WARNING_PERCENT` |
| The production instance's backups | Its latest backup is newer than the last `DAILY_BACKUP_TIME`, `STATUS_BACKUP_GRACE_HOURS` (2) allowed | |
| Its off-site copies (with off-site copies on) | The latest successful copy is newer than `ALERT_OFFSITE_MISSING_HOURS` | |

A switched-off production instance counts as down. Results are kept per minute for `STATUS_MINUTE_HOURS` (48) and per
hour for `STATUS_KEEP_DAYS` (90), with the incidents (from the first failed check until the next good one). Uptime is
the share of checked minutes that were up; for the server, a minute without any check (the panel was not running)
counts as down. Days are UTC days. Each figure also has a coverage: the share of its window (day, week, month) that
the recorded checks cover at the current `STATUS_CHECK_INTERVAL_SECONDS`. With `STATUS_MIN_COVERAGE_PERCENT` above 0 (default 0:
always show), a window covered less than that shows "collecting history" and its coverage instead of an uptime figure.
The Status tab also says how often the checks run and when it last refreshed. Nothing is sent to another server: the checks run inside the panel.

**Public status page.** Someone who manages a project can turn on a read-only page for it (off by default; a link
with a 43-character random token, which can be replaced at any time). It shows the project's name, each target's
name, state and uptime, and nothing else; `STATUS_PUBLIC_PAGES` off closes every such page.

**Notifications.** A project's channels: Slack (incoming webhook), Discord (webhook), Telegram (bot token and chat
id), Microsoft Teams (Workflows webhook), a webhook of your own (JSON signed with HMAC-SHA256 in
`X-Sudoo-Signature: sha256=<hex>`, its secret made by the panel and shown once), and e-mail (the panel's mailer). Each
channel chooses its events: build failed, build with warnings, build working again, stage change, promotion to
production, production down (after two failed checks in a row) and back up, backup failed, backup restored, storage
over its quota (the last one needs `ALERTS` and `ALERT_STORAGE`). They are taken from what the panel already
publishes (a branch's history, the jobs, the alerts): nothing is watched twice.

* Addresses and tokens are stored encrypted with the vault key and never shown again, logged or audited: the page
  shows their last 4 characters.
* Every request is checked first: `https://` only, no user name or password in the address, and the host name must
  resolve to public addresses only (no private, loopback, link-local, shared or multicast address, IPv4 inside IPv6
  included). The connection goes to the address that was checked, with the certificate checked for the host name,
  and redirects are never followed. A receiver inside your own network must be listed in
  `NOTIFICATION_ALLOWED_HOSTS`.
* Delivery runs in the background. No answer, HTTP 429 or a 5xx is tried again `NOTIFICATION_RETRIES` (5) times, 30
  seconds after the first try and twice as long each time after; other answers are not retried. Each channel shows
  how its last delivery went, and **Send test** sends one at once. Deliveries still waiting when the panel restarts
  are not sent.

---

## 17. E-mail templates

**E-mail templates** (sidebar, Administration; super admins only, permission `mail.manage`) lists every e-mail the
panel sends. For each one you can change the **subject**, the **title** (the large line at the top) and the
**text**. The built-in texts stay in the panel: **Reset to default** brings one back, and a panel update never
overwrites a text you changed.

| E-mail | When it is sent | To |
| :--- | :--- | :--- |
| Sign-in code | Signing in with the e-mail code | The person signing in |
| E-mail address confirmation | Setting up the e-mail code | The address being set up |
| New sign-in | After every sign-in ([section 18](#18-sign-in-e-mails-recovery-codes-and-passkeys)) | The account that signed in |
| Passkey added, Passkey removed (and their Arabic versions) | A passkey was added to or removed from an account ([Passkeys](#passkeys)) | The account |
| Access request: confirm your address | Someone asks for an account at `/request-access` (needs `ACCESS_REQUEST_DOMAINS`) | The person who asked |
| Access request waiting | The person confirmed the address | Administrators with an e-mail address |
| Sub-address flagged | An account was made with, or changed to, a sub-addressed e-mail address while `SUB_ADDRESS_POLICY` is `flag` ([Sub-addressed e-mail addresses](#sub-addressed-e-mail-addresses)) | Super admins with an e-mail address |
| Invitation | **Invite** and **Send again** on the Accounts page: the link that accepts it (works once, `INVITATION_HOURS`) | The person invited |
| Alert | An alert as it happens, and its recovery ([Alerts](#16-alerts)) | Alert recipients |
| Daily summary of alerts | Once a day with `ALERT_DIGEST` | Alert recipients |
| Plugin notice | A plugin's licence ends soon or ended, a plugin was switched off | Every super admin with an address |
| Deployment of a push failed (and its Arabic version) | A build started by a push failed ([E-mail to the person who pushed](#e-mail-to-the-person-who-pushed)) | The person who pushed |
| Scheduled update result (and its Arabic version) | A scheduled update ended ([Deploy windows](#deploy-windows)) | Who scheduled it and the project's admins |
| Update forced outside the deploy window (and its Arabic version) | **Apply now** while the window was closed, or **Apply at** outside it | The project's admins |
| Test e-mail | **Send a test** on Settings, E-mail, and `sudoo.sh test-email` | The address typed |

The panel sends no invitation or password-reset e-mails: new accounts and new passwords are handed over by the
administrator who makes them ([Accounts from the command line](#11-accounts-from-the-command-line)).

### Writing a text

Texts are plain text with a few marks. There is no template code: nothing you type is run, and every value the panel
fills in is escaped, so HTML you type shows as text.

| You type | You get |
| :--- | :--- |
| `{{ name }}` | The value of a placeholder. Each e-mail lists its own placeholders with what they hold; click one to insert it where the cursor is |
| A blank line | A new paragraph (a single line break stays a line break) |
| `**words**` | Bold |
| `- item` | A bulleted list, one item per line |
| `> words` | An aside in a quieter colour, for "not you?" and the like |
| `[label](https://...)` or `[label]({{ link }})` | A link; alone on its line, a button. Only `https://`, `http://`, `mailto:` and link placeholders are accepted |

A few placeholders are blocks drawn by the panel (the code box, the details of a sign-in, an alert's details, the
list of alerts): they stand alone on their line. A line whose placeholders are all empty is left out, so
`Seen {{ repeats }} times.` disappears when an alert was seen once.

**Save** refuses a text with an unknown placeholder, a placeholder not written like `{{ name }}`, a block that is
not alone on its line, a link that is not allowed, or, for the code e-mails, a text without the code. The message
lists every problem. The preview shows the e-mail with sample values as you type (**E-mail** and **Text only**, the
part mail programs show when they show no HTML). **Send me a test** sends the preview, unsaved changes included, to
your own address with `[Test]` before the subject. Every change and reset is in the audit log.

Every e-mail is a letter: a title that says what happened, a few lines, at most the facts it needs, one button and the
name of the panel. Its colours say how things are:

| Colours | When |
| :--- | :--- |
| Plum and pink | Ordinary messages: codes, invitations, requests, reminders |
| Orange | Something needs you: an alert, a failed update, a certificate that runs out, an instance that will be deleted |
| Green | It went well: an update succeeded, an alert is over, a demo or an order is ready |

An alert and the result of an update or of maintenance take the colours of how it went; the preview shows one of them.
In dark mode the letter is dark, with one night for all three.

The pictures (the colour at the top, the landscape and the mark) are served by the panel at `<panel>/mail/`. They need
the panel's own address, and a mail program shows them only when it can reach it and may load pictures. Without them
the e-mail is plain paper with the same text. Older Outlook for Windows does not show the colour at the top.

The frame is `src/sudoo/mail/templates/layout.html`. To change it, put your own `layout.html` in a folder and set
`MAIL_TEMPLATES_DIR` to that folder ([Configuration](CONFIGURATION.md)); a layout you made before keeps working. Beside
what it had, it now gets `mood`, `pictures`, `timeline`, `facts_block`, and the text in two parts, `body_above` and
`body_below` its first button. `body` is still the whole text, with the times of `timeline` in it. The colour of the button and the links is `BRAND_COLOR`. A mail program may ignore or
change some of the styles: a preview in the panel is not a test in a mail program, so use **Send me a test**.

---

## 18. Sign-in e-mails, recovery codes and passkeys

### The sign-in e-mail

After every successful sign-in the panel e-mails the account: when, from which address, from which browser and
system (read from the browser's description, so approximate), and how it signed in (password, authenticator app,
e-mail code or recovery code), with a link to the account page to change the password or sign out everywhere. It is
sent in the background: a slow or failing mail server never delays a sign-in. Nothing is sent while e-mail is not
set up, or to an account without an address.

| Setting | Default | What it does |
| :--- | :--- | :--- |
| `SIGN_IN_EMAIL` | on | Whether accounts get the e-mail, unless their owner chose otherwise |
| `SIGN_IN_EMAIL_OPT_OUT` | on | Whether people may turn it off on their account page. Off: everyone gets it while `SIGN_IN_EMAIL` is on |

Both are on **Settings, Sign-in and security**. Anyone may turn the e-mail on for their own account, even when
`SIGN_IN_EMAIL` is off.

### Recovery codes

When someone sets up the authenticator app, the panel makes `RECOVERY_CODES_COUNT` recovery codes (10 by default,
4 to 20) and shows them once. Each code works once at sign-in in place of the app's code. They protect against a
lost phone without asking an administrator.

* The panel keeps only a keyed hash of each code (HMAC-SHA256 with a key derived from the vault key), never the
  codes. A code is 10 characters from 31 that are hard to confuse (about 49 bits).
* Wrong codes count like wrong passwords: 5 per account and address, 20 per address, in 15 minutes. Every use is in
  the audit log ("recovery code used", with how many are left), and the sign-in e-mail names it.
* New codes need the account's password and replace the old ones. Removing the authenticator app removes its codes.
* Accounts that used the app before recovery codes existed see a notice on every page until they make them.

If someone has lost both the phone and the codes, a super admin or administrator removes their second factors on
the **Accounts** page; that removes the recovery codes too, and the person sets the app up again at the next
sign-in.

### Passkeys

A passkey is a key pair kept on a person's device or in their password manager, unlocked with a fingerprint, the face
or a PIN. With passkeys on, people add them on their Account page and then sign in with one alone (no e-mail address,
no password), or use one as the second step after a password and as the identity check of credential protection.

| Setting | Default | What it does |
| :--- | :--- | :--- |
| `PASSKEYS` | off | Whether people may add passkeys. Off stops only new ones: passkeys already added keep working |
| `PASSKEYS_MAX_PER_ACCOUNT` | 10 | Passkeys one account may have (1 to 10) |

Both are on **Settings, Sign-in and security**; changing them needs your password and a fresh second-factor check.

How it works, and what to know before you turn it on:

* **The panel's own address is the relying party.** A passkey belongs to the host of the panel's public address
  (`PANEL_DOMAIN`, a named tunnel's name, or the address the exposure gives), and the panel accepts an answer only
  from that exact origin (scheme, host and port). Passkeys do not work at the client portal's address, and they stop
  working when the panel's address changes (a quick tunnel gets a new address at each restart): use a fixed address
  before you turn them on. Without a public address no passkey can be used, and the Account page says so.
* **User verification is required** every time: a security key that cannot check a PIN or a fingerprint is refused.
* **Super admins need the authenticator app** while `SUPER_ADMIN_REQUIRES_AUTHENTICATOR` is on (the default): a
  passkey or the e-mail code does not replace it for them, and they cannot remove the app. Other accounts are not
  affected.
* **A passkey counts as a second factor.** It satisfies `REQUIRE_SECOND_FACTOR`, it is offered as the second step
  after a password, an e-mail code or GitHub, and a fresh check with it counts as a fresh second-factor check for
  reading instance passwords and changing protected settings. Removing the last second factor of an account that
  must have one is refused, as for the other factors.
* **A passkey is not a backup method.** Recovery codes stay with the authenticator app; people should keep them or a
  second factor for a lost device.
* **Adding one** or **removing one** needs "Confirm it's you"; removing one ends the account's other sessions.
* **Challenges** are kept on the server for 5 minutes and work once; a failed try uses one up.
* **Sign counts.** Each passkey's sign count is kept; an answer whose count did not go up is refused and written in
  the audit log as "passkey refused: its sign count went backwards (it may have been copied)". Many synced passkeys
  always report 0: for them the single-use challenge stops replays.
* **Rate limits.** Failed passkey sign-ins count like wrong passwords (5 per account and address, 20 per address, in
  15 minutes); before the account is known they count under the name `passkey` for the address.
* **Audit log and e-mails.** Adding, renaming and removing a passkey, signing in with one, and every refusal are in
  the audit log. The account is e-mailed (in its language) when a passkey is added or removed; the texts are on the
  **E-mail templates** page ("Passkey added", "Passkey removed").
* **A lost device.** **Remove second factors** on the **Accounts** page removes the account's passkeys too.

---

## 19. Custom domains and certificates

> Adding custom domains is a premium feature: it installs automatically from Sudoo.sh when your plan includes it.
> Domains set up before keep being served and renewed by the panel itself, whatever the plan. See
> [Premium features](PREMIUM.md).

An instance (usually a production instance) can answer on your client's own names, such as `erp.client.com`, over
https. Administrators add the domains on the instance's **Domains** tab ([User Manual](USER_MANUAL.md#custom-domains)); this
section is about what the server needs. How https is handled is `CUSTOM_DOMAINS` on **Settings, Addresses and
domains** ([Configuration](CONFIGURATION.md#custom-domains)); left empty it follows `EXPOSURE`: `acme` with
`direct`, `external` with `proxy`, off with `tunnel`.

### Which mode

| Your server | `CUSTOM_DOMAINS` | What happens |
| :--- | :--- | :--- |
| Accepts connections from the internet on ports 80 and 443 (`EXPOSURE=direct`, the default) | `acme` | The gateway answers the domains on ports 80 and 443, gets a certificate for each from Let's Encrypt (or the authority in `ACME_DIRECTORY`) and renews it. |
| Behind a proxy or load balancer you run (`EXPOSURE=proxy`) | `external` | The proxy handles https and forwards to `http://<PROXY_LISTEN>:<the instance's gateway port>` (shown under **Credentials**); the panel records the domain, checks that it reaches the instance, and uses it as the instance's address. |
| Reached only through a tunnel (`EXPOSURE=tunnel`, no open port) | `external`, or none | The tunnel's random addresses cannot carry your own domain. A tunnel of your own account, or another proxy, that sends the domain to the instance's gateway port works as `external`. Otherwise custom domains are not available on this server, and the Domains tab says so. |

### Setting up `acme`

1. Open ports 80 and 443 (TCP) to the internet in the server's firewall and at your hosting provider. Nothing else on
   the server may use them (the panel's own web service does not).
2. Set `DOMAIN_DNS_TARGET` to the server's public name, such as `server.yourcompany.com` (a name you control, with
   an A/AAAA record pointing at the server), or leave it empty to use `PUBLIC_HOST`. Users are told to create a
   CNAME record pointing at it; for a bare domain (`client.com`) they get A/AAAA records with its addresses. An IP
   address works too (users then create A or AAAA records), but a name lets you move the server later without
   asking every client to change their records.
3. Optionally set `ACME_EMAIL` (the contact the authority has for the account; empty uses `ADMIN_CONTACT_EMAIL`).
4. Set `CUSTOM_DOMAINS=acme`. Choosing it means you agree to the authority's terms of service (for Let's Encrypt,
   its subscriber agreement). To try the setup without using up Let's Encrypt's limits, set `ACME_DIRECTORY=staging`
   first: certificates then come from its test authority, browsers do not trust them, and the Domains tab says so.
5. Make sure the `sudoo-gateway` service runs with the current `compose.yaml` (it needs the `NET_BIND_SERVICE`
   capability to open ports below 1024): `cd /opt/odoo/manager && docker compose up -d gateway`.

If the gateway cannot open port 80 or 443 (another program holds it, or the capability is missing), the Domains tab
of every instance shows the error.

### What happens to a domain

1. **Waiting for DNS.** The panel looks the domain up from the server (with `DOMAIN_DNS_TIMEOUT_SECONDS` per lookup)
   every minute at first, then less often (up to once an hour). It passes when every address of the domain is one of
   the target's. A domain proxied by Cloudflare (orange cloud) resolves to Cloudflare's addresses: switch the record
   to DNS only, or use `external`.
2. **Checking over http.** With `DOMAIN_HTTP_PROBE` on, the panel fetches a random answer through
   `http://<domain>/.well-known/acme-challenge/...`, as the authority will. A closed port 80 is reported here instead
   of costing a failed attempt at the authority. Some networks do not let a server reach its own public address:
   turn the probe off then.
3. **Issuing.** The panel asks the authority for a certificate (HTTP-01 challenge, answered by the gateway on port
   80), with a new P-256 key for each certificate. Usually under a minute.
4. **Active.** The gateway serves the domain over https (TLS 1.2 or later, the certificate chosen by the name the
   browser asks for) and redirects http to https. If it is the instance's primary domain, it becomes the instance's
   address in the panel, and Odoo's `web.base.url` follows within a few seconds, so links in e-mails and the portal
   use it.
5. **Renewing.** `CERTIFICATE_RENEW_DAYS` (30) before it expires, the certificate is renewed; the old one is served
   until the new one is in place, and the gateway picks the new one up at the next connection, without a restart.

A failed issuance or renewal is tried again after 5 minutes, then 10, 20 and so on, at most
`CERTIFICATE_RETRY_MAX_HOURS` apart (the authority allows only a few failed checks per domain per hour). Each
failure is an alert (type certificate, e-mail "Certificate not issued"), and a certificate that expires within
`ALERT_CERTIFICATE_DAYS` without being renewed is alerted once a day (e-mail "Certificate expires soon"). Both
e-mails can be changed on the **E-mail templates** page. **Check now** on the Domains tab skips the wait.

### Where things are kept

| What | Where |
| :--- | :--- |
| Certificates and their private keys | `<ODOO_ROOT>/gateway/certs/<domain>.pem`, mode 600, in a folder only root can open; the gateway reads them |
| Challenge answers while a check runs | `<ODOO_ROOT>/gateway/acme-challenge/`, removed after each check |
| The ACME account key | `<ODOO_ROOT>/manager/keys/acme-accounts.json`, encrypted with the vault key |
| The domains and their state | the panel's storage (collection `domains`) |

Removing a domain deletes its certificate and key at once. Deleting an instance removes its domains.

### Permissions

Administrators and super admins add and remove domains and choose the primary one (permission `domains.manage`);
every change is in the audit log. Everyone who can see the instance can see its domains and their state. On a
production instance every domain change must be confirmed, since it moves where the instance's users reach it.

### Managed subdomains

On every plan, while the panel is linked to a Sudoo.sh account that offers them, each instance gets a name under
Sudoo.sh's domain: `<branch>.<stage>.<company>.<base>`, for example `main.production.acme.sudoo.cloud`. Nothing has
to be set up on your side but the network:

* Sudoo.sh creates and keeps the DNS records (A and AAAA) from the server's public addresses, which the panel sends
  with its heartbeat. Behind NAT, set `PUBLIC_IPV4` / `PUBLIC_IPV6` (Settings, Plan).
* Ports 80 and 443 of the server must reach the gateway: the panel gets each name's certificate itself (ACME,
  HTTP-01) and renews it like a custom domain's, whatever `CUSTOM_DOMAINS` says.
* The branch is the instance's branch (its name for plain Odoo), made a DNS label; the stage is its stage. The
  company label is chosen with the account's first name (`MANAGED_SUBDOMAIN_COMPANY`, else Sudoo.sh makes it from the
  company's name) and does not change unless Sudoo.sh support changes it on request; the names then move to the new
  label at the next check (each gets a new certificate, the old names are released). Two instances of the same branch
  and stage share one name: the first keeps it.

Once its certificate is there, the managed name is the instance's address (shown on its **Overview**), unless it has a
primary custom domain. When the instance switches branch or stage it gets the new name and the old one is released;
when it is deleted its name is released. A name Sudoo.sh could not release at once is tried again at the next check.
The plan sets how many names the account may hold; a lower limit after a change of plan removes none, it only refuses
new ones. **Settings, Custom domains, Managed subdomains** shows whether Sudoo.sh offers them, the end of the names,
the company label, how many are used and the addresses sent, with **Check now**. `MANAGED_SUBDOMAINS` turns them off
on this panel ([Configuration](CONFIGURATION.md#custom-domains)).

With several servers ([Servers](#27-servers)), instances on the other servers get their names too. Only the main panel
talks to Sudoo.sh, for every server: it asks for the name with the public addresses of the server the instance runs
on (each agent reports its own, from that server's `PUBLIC_IPV4` / `PUBLIC_IPV6` or the address it sends from), and
Sudoo.sh points the DNS records there. No server ever holds a DNS token. The panel tells each agent the names its
server serves: that server's gateway answers them on its ports 80 and 443, and its agent gets and renews their
certificates (ACME, HTTP-01) on that server. When an instance moves, its name stays the same: it is pointed at the new
server, its certificate goes with it (so it is served at once, without asking for a new one), and the old server stops
serving it. When a server's addresses change, the names of its instances follow at the next check. An instance whose
server reported no public address gets no name until it does (the state says so).

### The panel's own managed name

With `EXPOSURE=direct`, a panel linked to a Sudoo.sh account that offers managed subdomains also gets a name for
itself: `panel.<company>.<base>`, for example `panel.acme.sudoo.cloud`. Instance names always have a branch and a stage
in front of the company label, so the two can never be the same name. It is used only when you have not given the
panel a name yourself:

1. **Panel's name** (`PANEL_DOMAIN`) always wins;
2. else `PUBLIC_HOST`, when it is a name;
3. else the managed name, once its certificate is issued;
4. else `https://<server address>` with the panel's own certificate.

Sudoo.sh creates its DNS records (A and AAAA, from the server's public addresses, following them when they change),
the gateway answers it on ports 80 and 443, and the panel gets and renews its certificate (ACME, HTTP-01) like its
other names. It does not count toward the plan's managed subdomains unless Sudoo.sh says otherwise. **Settings,
Addresses and domains** shows the name and the state of its certificate.

When you set a name of your own, turn `PANEL_MANAGED_NAME` off, turn `MANAGED_SUBDOMAINS` off, log out of the
account, or Sudoo.sh stops offering it, the panel goes back to the previous address (your name, or the server's
address) and the managed name is released. It is checked with the managed subdomains (every
`MANAGED_SUBDOMAINS_CHECK_MINUTES`, and with **Check now**).

---

## 20. Off-site copies

> Off-site copies is a premium feature: it installs automatically from Sudoo.sh when your plan includes it. See
> [Premium features](PREMIUM.md).

Backups on the server's own disk are lost with the server. Off-site copies send them to storage somewhere else, each
with a signed list of checksums, and check them before they are ever used. Choose the storage with
`OFFSITE_PROVIDER`:

| Storage | `OFFSITE_PROVIDER` | Examples |
| :--- | :--- | :--- |
| S3-compatible storage | `s3` (the default) | Cloudflare R2, AWS S3, Backblaze B2, MinIO on another machine |
| SFTP server | `sftp` | any server you reach over SSH, a storage box, a NAS |
| WebDAV folder | `webdav` | Nextcloud, ownCloud, any WebDAV server |
| Google Drive | `gdrive` | a folder in Google Drive (a shared drive for a service account) |

You can change the storage at any time. Copies made before stay in the storage they were copied to, and stay listed
on the Backups page with that storage's name; you can still restore, download, check and delete them, as long as that
storage's settings are kept (each storage keeps its own settings, so switching only changes where new copies go).

### What is copied

While **Off-site copies** is on, after each backup that finished:

* **Production instances:** always, every backup of a kind in `OFFSITE_KINDS` (manual, daily and deletion by
  default; production instances get the daily backup every day).
* **Staging and development instances:** only when `OFFSITE_OTHER_STAGES` is on.

One copy is one backup: its zip (one per database), a `manifest.json` and its signature `manifest.json.sig`, in the
bucket (or the SFTP folder, the WebDAV folder, the Drive folder) under:

```
<folder>/<instance>/<YYYYMMDD-HHMMSS>__<kind>/
├── <instance>__<database>__<YYYYMMDD-HHMMSS>__<kind>.zip    the backup, exactly as on the server
├── manifest.json        instance (name and id), stage, kind, time, and each file's name, size and SHA-256
└── manifest.json.sig    Ed25519 signature of manifest.json (64 raw bytes)
```

The zips go first, the signature next, and the manifest last: a folder without `manifest.json` is an unfinished copy.
Every request to the storage carries the SHA-256 of its data, signed, so the storage refuses data changed on the
way (S3; the other storages are checked when a copy is verified). On S3, files above 64 MB go in 64 MB parts. Copies run one at a time, as jobs of the panel itself, so a long upload never
holds up an instance's own actions.

### Setting it up

1. **Create a bucket** at your storage provider, private (no public access). If the provider offers it, turn on
   object versioning or an object lock with a retention of a few days: then even someone holding the access key
   cannot destroy the copies at once (see the trust model below).
2. **Create an access key** for that bucket only, allowed to read, write, list and delete objects. On Cloudflare R2:
   R2, **Manage API tokens**, **Object Read & Write**, limited to the bucket. On AWS: an IAM user with
   `s3:PutObject`, `s3:GetObject`, `s3:DeleteObject`, `s3:ListBucket`, `s3:AbortMultipartUpload` on the bucket.
3. In the panel, **Settings**, **Backups**, **Off-site copies**: fill in the address of the storage's S3 API, the
   region (`auto` for R2), the bucket, a folder (`OFFSITE_PREFIX`), the access key ID and its secret, and save. The
   secret is stored encrypted and never shown again.
4. Choose **Test connection**: the panel writes a small file, reads it back, lists the folder and deletes it.
5. Switch **Off-site copies** on and save. The panel makes its **signing key** now.
6. **Download the public key** (same tab, **Signing key**) and keep it **off the server**: in your password manager
   or next to your other recovery documents. Write down its fingerprint too.

Only super admins change these settings and test the storage (permission `offsite.configure`); every change and
every test is in the audit log.

Typical addresses:

| Storage | `OFFSITE_ENDPOINT` | `OFFSITE_REGION` |
| :--- | :--- | :--- |
| Cloudflare R2 | `https://<account-id>.r2.cloudflarestorage.com` | `auto` |
| AWS S3 | `https://s3.<region>.amazonaws.com` | the bucket's region |
| Backblaze B2 | `https://s3.<region>.backblazeb2.com` | `us-west-004` and so on |
| MinIO | `https://minio.example.com` | `us-east-1` |

### Other storage: SFTP, WebDAV and Google Drive

Choose the storage in **Settings**, **Backups**, **Off-site copies**, **Storage**: only the chosen storage's settings
are shown. Fill them in, save, then choose **Test connection** (on the Settings page or the Backups page). Every
secret (passwords, the private key, the service account key, the OAuth secret and refresh token) is stored encrypted
and never shown again: the page says **Set**, and typing a new value replaces it.

**SFTP server.** The panel uses the system's own `sftp` client (OpenSSH) in batch mode; nothing else is installed.

1. Make a user on the backup server that may write only its own folder (a `ChrootDirectory` with
   `ForceCommand internal-sftp` is a good choice).
2. Sign in with a password (`OFFSITE_SFTP_PASSWORD`) or, better, a private key without a passphrase
   (`OFFSITE_SFTP_PRIVATE_KEY`): make one with `ssh-keygen -t ed25519 -N "" -f sudoo-backups`, add
   `sudoo-backups.pub` to the user's `~/.ssh/authorized_keys`, and paste the content of `sudoo-backups`.
3. Pin the server's host key: run `ssh-keyscan -t ed25519 backup.example.com` from a machine you trust and paste its
   line into **Host key of the server** (`OFFSITE_SFTP_HOST_KEY`). The panel refuses a server that shows another key,
   so a server in the middle cannot receive your backups.
4. Set the folder (`OFFSITE_SFTP_PATH`, `sudoo-backups` by default, in the user's home folder): it is made when
   missing.

The key and the password are written to a private temporary folder (mode 700) only while a transfer runs, and
removed afterwards; they never appear on a command line or in a log.

**WebDAV folder.** Set the folder's address (`OFFSITE_WEBDAV_URL`, for Nextcloud
`https://cloud.example.com/remote.php/dav/files/<user>/sudoo`), the user and the password. On Nextcloud and ownCloud
make an **app password** for the panel (Personal settings, Security) rather than using your own. Folders are made
when missing.

**Google Drive.** Make a folder for the copies and copy its ID (the last part of its address; pasting the whole
address works too) into **Folder ID** (`OFFSITE_GDRIVE_FOLDER_ID`). Then either:

* **A service account** (for a Google Workspace with shared drives): in Google Cloud, enable the Google Drive API,
  create a service account and a JSON key for it, and paste the JSON into **Service account key**. A service account
  has no storage of its own: put the folder in a **shared drive** and add the service account's e-mail address to
  that shared drive as a Content manager.
* **An OAuth refresh token** (for a personal Google account): create an OAuth client (type Desktop app) with the
  Google Drive API enabled, get a refresh token for the scope `https://www.googleapis.com/auth/drive` once (for
  example with Google's OAuth Playground using your own client), and fill in the client ID, the client secret and the
  refresh token. Leave **Service account key** empty.

The panel talks to the Drive API directly (no Google library). Inside the Drive folder each file is named by its
path (`<instance>/<stamp>__<kind>/manifest.json` and so on), as a flat list.

### Statuses

The **Backups** page lists, per instance, the backups on this server and the off-site copies, each with a location
badge (**This server** or **Off-site**):

| Status | Meaning |
| :--- | :--- |
| Uploading | Being copied, or waiting for the copy before it. |
| Stored | Complete in the bucket. The storage accepted every file with its checksum. |
| Verifying | Being downloaded and checked. |
| Verified | Downloaded again; the signature and every checksum were checked (when, and with which key). |
| Failed | The copy or its check failed; the reason is shown. The backup on the server is not affected. |

Each copy also shows its **storage** (S3, SFTP, WebDAV or Google Drive) and where it is.

**Copy now** (at the top of the off-site copies) copies a backup on this server off-site at once, to the storage
chosen now, whatever `OFFSITE_KINDS` and `OFFSITE_OTHER_STAGES` say: choose the backup in the list. A backup that has
a copy already is not copied twice (delete that copy first). It needs `backups.manage` on the backup's instance.

**Download** (in a copy's menu) downloads one of the copy's files from its storage to your browser. The file is
fetched into the panel's private work folder, its size and SHA-256 are compared with what was recorded when it was
copied, and only then is it sent; it needs `backups.manage` and is in the audit log ("off-site copy downloaded").

**Verify now** downloads a copy and checks it. The panel also checks the newest copy of each instance by itself when
none was verified for `OFFSITE_VERIFY_DAYS` (7). **Copy again** retries a failed copy from the backup on the server,
if it is still there. **Read the bucket** lists the bucket again: copies the panel does not know (after the server
was rebuilt) are added as stored, and known copies whose manifest is gone are marked failed. The panel reads the
bucket once a day by itself too.

### Retention

Per instance, the panel keeps the newest copy of each of the most recent days that have a copy and of each of the
most recent months, as `restic --keep-daily --keep-monthly` count them:

| | Days | Months |
| :--- | :--- | :--- |
| Production | `OFFSITE_KEEP_DAILY_PRODUCTION` (30) | `OFFSITE_KEEP_MONTHLY_PRODUCTION` (12) |
| Staging and development | `OFFSITE_KEEP_DAILY_OTHER` (7) | `OFFSITE_KEEP_MONTHLY_OTHER` (0) |

The rules run after each copy and once a day. They never remove the newest verified copy of an instance (before any
check: its newest stored copy), copies being uploaded or checked, or failed copies (delete those by hand). Days are
counted only when they have a copy, so the copies of a deleted instance stay until removed by hand. The rules apply to
the copies in the storage chosen now; copies in a storage used before stay listed until you delete them by hand. Every removal is
in the audit log ("off-site copy removed by the retention rules").

### Restoring from an off-site copy

On the Backups page, **Restore** on an off-site copy:

1. Choose the instance to restore into (the copy's own by default; another instance of the same Odoo series works
   too, and its data is then neutralised as with any backup of another instance). To restore a deleted or lost
   instance, create an instance of the same Odoo version first, then restore into it.
2. Optionally paste or load a **public key kept off the server**. Use it after the server was rebuilt: the new
   panel has a new signing key, and the copies were signed with the old one.
3. Confirm. The job downloads the copy into `/opt/odoo/backups/.offsite/` (mode 700), checks the signature of the
   manifest, that the manifest is the one of this copy (instance, time and kind), and the size and SHA-256 of every
   file. **Anything missing or different stops the restore**, nothing is changed, and the copy is marked failed with
   the reason. When everything matches, the zip joins the backups on the server (with its original time) and the
   panel's own restore runs: the current state is saved first and **Rollback** is offered for `ROLLBACK_HOURS`.

Restoring needs `offsite.restore` and `instances.restore` (administrators and super admins); a production instance
must be confirmed. Deleting a copy by hand needs `offsite.delete`; the newest good copy of an instance that still
exists cannot be deleted. Both are in the audit log.

**Checking a copy without the panel**, for example on your laptop with the public key you kept:

```bash
openssl pkeyutl -verify -pubin -inkey sudoo-offsite-signing.pub.pem -rawin \
  -in manifest.json -sigfile manifest.json.sig       # "Signature Verified Successfully"
openssl pkey -pubin -in sudoo-offsite-signing.pub.pem -outform DER | sha256sum    # the fingerprint
sha256sum *.zip                                       # compare with "sha256" in manifest.json
```

### Alerts

* **Off-site copy failed** (`ALERT_OFFSITE_FAILED`): a backup could not be copied (the storage refused it, the
  connection failed, the file was removed first) or a copy failed its check. A notice follows when copies of that
  instance work again.
* **No recent off-site copy** (`ALERT_OFFSITE_MISSING`): a production instance has had no successful copy for
  `ALERT_OFFSITE_MISSING_HOURS` (26) while off-site copies are on.

Both e-mails can be changed on the **E-mail templates** page.

### The trust model

The signing key is made on the server and kept like the panel's other secrets: encrypted with the vault key, in
`/opt/odoo/manager/offsite/signing.key` (mode 600); the public key is next to it in `signing.pub.pem`. So:

* **Protected:** someone who can write to the bucket (a leaked access key, a compromised storage account) but not
  to the server cannot change a copy, replace it, or pass a copy off as another instance's or another day's: the
  check fails and nothing is restored.
* **Not protected:** someone with root on the server can read the vault key and sign anything; and someone holding
  the access key can delete copies (versioning or an object lock at the provider limits this). The copies are not
  encrypted by the panel: choose a provider you trust with the data, or one that encrypts at rest.
* **Why the public key off the server:** after the server is lost, the copies are only as trustworthy as the key
  you check them with. A key kept elsewhere, with its fingerprint, is what proves they are yours.

Back up `/opt/odoo/manager/offsite/` with the rest of the panel's data ([The panel itself](#the-panel-itself)); a new
key can always be made, but copies signed with the old one then need its public key to be checked.

---

## 21. Web shell

The **Shell** tab of an instance opens a terminal in the browser inside that instance
([User manual](USER_MANUAL.md#the-shell-tab)): bash next to its Odoo as Odoo's user `odoo`,
`odoo shell` on the instance's database, or `psql` on its database server. It is on by default for super admins
and administrators. How it is protected is in [Security](SECURITY.md#15-web-shell).

### Who may open one

| Setting (**Settings, Sign-in and security, Web shell**) | Default | What it does |
| :--- | :--- | :--- |
| `SHELL_ENABLED` | `true` | Off: nobody can open a shell, the tab disappears and open shells close within 15 seconds. |
| `SHELL_ROLES` | `admins` | Who may open the instance's terminal and `odoo shell`: `admins` (super admins and administrators), `maintainers` (and maintainers) or `developers` (and developers). Viewers never can. In a project that uses project roles this is still the limit: the project's role matrix can only narrow it, never give a shell to more people. |
| `SHELL_PSQL_ROLES` | `admins` | Who may open `psql` in staging and development instances: `admins`, `maintainers` or `developers`, as above. Never more people than `SHELL_ROLES` lets in: to give developers `psql`, set both to `developers`. |
| `SHELL_PSQL_PRODUCTION_ROLES` | `admins` | Who may open `psql` in production instances. It only narrows: `SHELL_PRODUCTION`, `SHELL_ROLES` and `SHELL_PSQL_ROLES` must let the person in too. |
| `SHELL_REQUIRES_2FA` | `true` | Opening a shell needs an account with a second factor and a fresh **Confirm it's you** check, as **Connect as** does. Off: the role and the project decide alone. |
| `SHELL_PRODUCTION` | `super_admins` | Shells in production instances: `off` (nobody), `super_admins` or `allowed` (whoever may open shells elsewhere). Each production shell is confirmed when it is opened. |
| `SHELL_ROOT` | `false` | Super admins may choose **As root** for the instance's terminal. The instance keeps every limit (capabilities dropped, no new privileges, read-only system files): root there cannot reach the server. |
| `SHELL_PIP_PROTECT_SYSTEM` | `true` | In the instance's terminal, `pip install` works without flags and installs into the instance's own volume (for that instance only, kept across restarts and updates). On: the image's library versions are pip's constraints, so pip never replaces a library Odoo ships. |

No API token can open a shell, whatever its scope: a shell is opened by a person in the panel.

### Limits

| Setting | Default | What it does |
| :--- | :--- | :--- |
| `SHELL_IDLE_MINUTES` | `15` | A shell nobody types in for this long closes (a notice a minute before). Output alone, such as `tail -f`, does not keep it open. |
| `SHELL_MAX_MINUTES` | `60` | The longest a shell stays open, typing or not. |
| `SHELL_MAX_PER_USER` | `2` | Shells one person may have open at once. |
| `SHELL_MAX_PER_INSTANCE` | `3` | Shells open in one instance at once. |
| `SHELL_TICKET_SECONDS` | `15` | How long the one-time ticket that connects a new shell stays valid. |

At most 100 shells are open on the panel at once. A shell's programs run inside the instance, so its
memory, processor and process limits (`ODOO_MEMORY_LIMIT`, `ODOO_CPU_LIMIT`, `CONTAINER_PIDS_LIMIT`,
and the `DB_` ones) apply to them, and they run with a lower priority than Odoo itself (`nice 10`). A heavy command
can still use the instance's memory up to its limit: that slows or restarts that instance, never the others.

When a shell closes, for whatever reason (the person closed it, left the page, lost the connection, the idle or
longest time, an administrator ended it, the panel stopped), every program started in it is ended, also those
started in the background or with `nohup`: each carries the shell's id in its environment, and the panel sends them
SIGHUP, then SIGKILL a second later. A shell left open when the panel crashed is ended the same way when it starts
again.

The instance's **Terminal** starts with the panel's welcome, useful commands (`odoo-shell`, `odoo-update`,
`odoo-install`, `psql`) and a prompt in the stage's colour ([The Shell tab](USER_MANUAL.md#the-shell-tab)). The panel
passes its start file to bash in the environment of the process it starts, never as a file: nothing is written or
mounted in the instance and nothing in its Odoo is changed, so every instance has it, those made before too, without
being recreated. The person's own `~/.bashrc` in the instance is read first. Only commands that work there
are listed (an Odoo without `psql` does not show it; root terminals do not show the Odoo commands). An Odoo without
bash gets a plain `sh` as before.

pip needs no flags there: the terminal's environment sets pip's own variables (`PIP_USER=1`,
`PIP_BREAK_SYSTEM_PACKAGES=1`, `PIP_NO_WARN_SCRIPT_LOCATION=1`) and puts `~/.local/bin` on `PATH`, and with
`SHELL_PIP_PROTECT_SYSTEM` it lists the image's libraries once per container as `PIP_CONSTRAINT`. Before Odoo starts,
the panel makes Python's user folder in the instance's volume, so Odoo can import a library installed later without a
restart; after a pip command the terminal offers **Restart now** for a library Odoo had already loaded. Shells keep
their rules: the `instances.shell` permission, `SHELL_PRODUCTION` and its confirmation, and the recordings.

### Recordings

| Setting | Default | What it does |
| :--- | :--- | :--- |
| `SHELL_RECORDING` | `production` | What is recorded: `off`, `production` (shells in production instances and root shells) or `all`. |
| `SHELL_RECORDING_DAYS` | `30` | Days recordings, and the list of past shells, are kept. |
| `SHELL_RECORDING_MAX_MB` | `5` | Largest recording of one shell. The shell closes when its recording reaches this size, so nobody escapes the recording by printing a lot. |
| `SHELL_RECORDINGS_TOTAL_MB` | `500` | Space all recordings may take together; the oldest are deleted first. |

A recording holds what the terminal showed, never what was typed (as `asciinema` records by default), so a password
typed at a prompt that does not show it (`read -s`, `\password` in `psql`, `sudo`) is not in it. Recordings made by
version 3.10.3 and earlier also held what was typed: if they may hold typed passwords, delete them (they are in the
folder below, one `<id>.cast` file per shell; the panel does not delete them for you before `SHELL_RECORDING_DAYS`).
A recording is in the asciicast v2
format, each line encrypted with the vault key, in `/opt/odoo/manager/shell-recordings/` (mode 600). Only super
admins see the list of shells (**Shells in this instance** on the Shell tab) and play recordings; each playing is
in the audit log. **Download (.cast)** saves a recording for `asciinema play`.

### The audit log

| Entry | Detail |
| :--- | :--- |
| `shell opened` | What was opened, as which user, recorded or not, and the shell's id. |
| `shell closed` | How long it was open and why it closed (`exit`, `closed`, `idle`, `max-length`, `not-allowed`, `ended`, `stopping`, `recording-full`, `error`). |
| `shell refused` | A refused ticket or connection, with the reason (no permission, production rules, limits, wrong origin, expired ticket). |
| `shell ended by a super admin`, `shell recording played` | Supervision by super admins. |

### How it reaches the browser

The terminal is a WebSocket on the same server as the live events (`127.0.0.1:EVENTS_PORT`); the web service
forwards `/api/v1/instances/<name>/shell/socket` there. A proxy of your own in front of the panel must pass
WebSocket upgrades (`Upgrade` and `Connection` headers) on that path; Cloudflare tunnels do.

---

## 22. The licence agreement

Sudoo.sh is licensed under the [Sudoo.sh Licence Agreement](https://sudoo.sh/legal/license) (published at
<https://sudoo.sh/legal/license>; each version keeps its own address, such as <https://sudoo.sh/legal/license/v1.0>).
Each release bundles the text of the version current when it was made, and asks for it to be accepted in two places:
the installer, and the panel.

### In the panel

- **First-run setup:** accepting is the first step, before the first account is created ([section 3](#3-the-first-account)).
- **A server installed before 3.0:** after the update, the first super admin to sign in sees **Accept the licence
  agreement** before anything else. Until a super admin accepts, super admins can open only that step, their own
  account and sign out. Other people, API tokens and every instance carry on: instances keep running and serving,
  backups and updates keep their schedule.
- **A new version:** `LICENCE_REQUIRED_VERSION` (**Settings, About**, default `1.0`) is the oldest version that
  counts. When it names a newer version than the last one accepted, super admins see the same step again. It cannot
  name a version newer than the one the running release bundles (update the panel first); one set that way in `.env`
  stops nobody and **Settings, About** says to update.
- **Accepting again** is possible at any time from **Settings, About, Review and accept again**, for example when the
  way you use Sudoo.sh changed. Every acceptance is added; none is replaced.

**Settings, About** shows the version this release bundles, the required version, who accepted, when and the declared
use, every acceptance (the installer's too) with the address and browser it came from, and the full text.

### What is recorded

Each acceptance in the panel is kept in the panel's database (collection `licence_acceptances`), append-only: nothing
in the panel changes or deletes one. It holds the version, the SHA-256 of the exact text shown, the time (UTC), the
address and browser (user agent), the account (user name, e-mail, name, role), the declared use (`personal`,
`company` or `service_provider`), for a company the statement that the person may bind it, the sentences ticked, the
language of the screen, where it was given (`panel_setup` or `panel`) and the panel's version. The audit log also
says **accepted the Sudoo.sh Licence Agreement**. `GET /api/v1/licence` reads them ([Panel API](PANEL_API.md)).

### The installer

Before a fresh installation, and before an update to a release whose bundled agreement differs from the last one
accepted on this server (a different SHA-256), the installer prints a short summary and the address of the exact
version, then asks you to type `accept`. A run without a terminal (a script, CI, `curl ... | sudo bash` without a
terminal) stops with a message unless it is given `--accept-licence` (or `SUDOO_ACCEPT_LICENCE=<version>`, for
example `1.0`). `--yes` never accepts the agreement for you. A rollback asks nothing.

Each acceptance is appended to `/opt/odoo/manager/licence-acceptance.log` (mode 600, root only), one line each:

```
2026-11-18T10:00:00Z version=1.0 sha256=<64 hex> host=<host name> user=<who ran sudo> via=prompt installer=3.0.0 command=install
```

`via` is `prompt`, `flag` or `env`. The panel reads this file and lists its lines under **Settings, About**.

### Sent to your Sudoo.sh account

When the panel is linked to a Sudoo.sh account (**Plugins**, marketplace), it sends every acceptance, the
installer's too, to the hub once: right after linking, after each acceptance and with each heartbeat until they are
taken. Which ones were sent is kept apart (collection `licence_sync`), so the records themselves never change.

**To do:** the hub does not take acceptances yet (`POST /api/v1/installations/licence-acceptances` answers 404).
Until it does, the panel keeps them and tries again with every heartbeat; **Settings, About** shows them as
**Waiting**. Nothing else depends on it.

### Linking the panel within 7 days

A panel is linked to a Sudoo.sh account within `LINK_DEADLINE_DAYS` (**Settings, About**, default `7`) of its first
run. The first run is recorded once in the panel's database (collection `installation`), the first time the panel
starts (for a panel installed before this rule, the first start of the release that has it); no setting, restart or
update changes it. The clock used never goes back, so changing the server's time gives no more days.

- **Until it is linked,** super admins and administrators see a banner on every page that cannot be closed: **Link
  this panel to your Sudoo.sh account**, with the days left. Super admins have the **Link this panel** button
  (**Settings, Marketplace**: turn the marketplace on, then link with the code from the account site); administrators
  are told that a super admin links it. Other roles see nothing.
- **After the deadline, while it is not linked,** managing is limited: no new instances (by hand, through the API, or
  for a new branch), no stage change into production (an instance or a branch), and no updates or deploys (get
  latest code, submodules, switch branch, connect a repository, upgrade modules, Odoo updates, rebuild staging;
  pushes do not update instances either). Each refusal says why and is in the audit log. Nothing stops serving:
  instances keep running and serving, and start, pause, restart, backups (daily and by hand), restores, monitoring and
  certificates go on.
- **Linking lifts the limits at once.** Logging out of the account, or turning the marketplace off, makes the panel
  unlinked again; past the deadline the limits are then back.

The licence acceptance and the link flow itself are unchanged.

---

## 23. Mail catcher

Like Odoo.sh, staging and development instances never send real e-mail: a test that confirms an order, resets a
password or runs a mass mailing must not reach customers. Their e-mail goes to the **mail catcher**, a small SMTP
service of its own, `sudoo-mail`, and each instance's **Mail** tab shows what it sent
([User manual](USER_MANUAL.md#the-mail-tab)). Production instances keep their own mail settings and are never
touched. How it is protected: [Security](SECURITY.md#16-mail-catcher).

### How e-mail reaches it

* **The service.** `sudoo-mail` runs the panel's own program (`sudoo.sh mailcatcher`), started with the others by
  `docker compose up -d`. It has no access to the engine, no `.env`, no published port, read-only system files and every
  capability dropped, and its own network has no way out. It writes only `/opt/odoo/mail`.
* **The network.** The panel connects `sudoo-mail` to the network of each staging and development instance's Odoo
  (`odoo-<name>_default`; the database is on another network) and disconnects it from production
  instances, within 30 seconds of a change and at once when an instance starts.
* **Several panels on one server.** Each panel needs its own catcher: in the second panel's `.env` set its own
  `COMPOSE_PROJECT_NAME` and `MAIL_CONTAINER` (for example `panel-b` and `panel-b-mail`). Each panel then connects
  only its own catcher; one that belongs to another Compose project is never touched.
* **odoo.conf.** For staging and development the panel writes `smtp_server = sudoo-mail`, `smtp_port = 2525`,
  `smtp_user = <instance>` and a password of the instance's own (`.env`, `MAIL_CATCHER_PASSWORD`); production's
  `odoo.conf` has none of these.
* **Odoo's own mail servers.** Odoo uses an outgoing mail server set up in its database (Settings, Technical,
  Outgoing Mail Servers) before `odoo.conf`'s, so the panel switches every one of them off in staging and
  development instances when they start, when they leave production, and every 5 minutes while they run. The
  instance's job notes say when it did. Restoring another instance's data still neutralises it (no scheduled
  actions, no mail servers), as before.

An instance knows only its own SMTP password, and the catcher files each e-mail in the mailbox of the instance whose
password was given: no instance can put e-mail in another's mailbox, and the panel shows each instance only its own.

**Changing the stage.** Out of production: the instance's mail servers are switched off at once, so nothing goes
out; Odoo sends to the catcher after its next start (Restart). Into production: `odoo.conf` loses the catcher's
settings and its caught e-mails are deleted; switch its own mail server back on in Odoo (Settings, Technical,
Outgoing Mail Servers) and restart it.

### Settings

**Settings, E-mail, Mail catcher** ([Configuration](CONFIGURATION.md#mail-catcher)):

| Setting | Default | What it does |
| :--- | :--- | :--- |
| `MAIL_CATCHER_RETENTION_DAYS` | `7` | Caught e-mails older than this are deleted (checked every 5 minutes). |
| `MAIL_CATCHER_MAX_MESSAGES` | `500` | E-mails kept per instance; the oldest go first. |
| `MAIL_CATCHER_MAX_MB` | `200` | Space per instance; the oldest go first. |
| `MAIL_CATCHER_MAX_MESSAGE_MB` | `25` | A larger e-mail is refused: Odoo shows it as not sent, with the catcher's answer. |
| `MAIL_CATCHER_RELEASE` | `true` | Administrators may **Release** a caught e-mail (below). |

### Who sees what

| Permission | Roles | What it allows |
| :--- | :--- | :--- |
| `caught_mail.view` | developers, maintainers, administrators, super admins | The Mail tab: list, search, read, download the `.eml` and attachments. |
| `caught_mail.manage` | administrators, super admins | Delete caught e-mails (one or all) and release them. |

**Releasing** sends a copy of a caught e-mail to one address typed in the panel, for example to check how an
invoice looks in a real mailbox. The copy keeps the content and attachments; it is sent through the panel's own
e-mail settings (**Settings, E-mail**), from `MAIL_FROM` (sending as the original sender would fail SPF and DKIM),
with the original sender as Reply-To, `[<instance>]` before the subject and an `X-Sudoo-Released-From` header.
Every release, and every refused one, is in the audit log with the address. Set `MAIL_CATCHER_RELEASE=false` to
make sure nothing caught can ever leave the server.

### Production outgoing mail

Production instances send real e-mail through their own outgoing mail servers (Odoo, Settings, Technical, Outgoing
Mail Servers). For a data migration or a risky import you can stop that for a while from the panel: a production
instance's **Settings** tab has a card **Outgoing mail** with a status line (Allowed or Blocked, the active outgoing
mail servers, the e-mails waiting in the queue, those failed in the last 24 hours) and the switch.

* **Blocked** switches off the mail servers that are active and remembers exactly which ones. Nothing else in the
  database changes. Odoo keeps new e-mails waiting in its queue; the person who clicked "send" in Odoo sees no error.
* **Allowed** switches back on only the servers the block switched off that are still off. A server someone switched
  on or deleted by hand meanwhile, and one turned on while blocked, are listed, never changed. Before it, the dialog
  shows the oldest waiting e-mail and offers **Discard waiting e-mails older than N hours**
  (`PRODUCTION_MAIL_STALE_HOURS`): a choice, never automatic. Discarded e-mails are cancelled in Odoo, not deleted.
* **Send the queue now** asks Odoo's mail queue job to run at once. It is a separate confirmation, refused while
  Blocked and while the instance's cron workers are off (the status line then says that scheduled actions are off,
  which stops the queue too).
* **Show failed e-mails** opens Odoo's e-mail list.
* A restore of the instance's database forgets the block (the remembered servers were in the old database).
* A block left on longer than `PRODUCTION_MAIL_BLOCK_ALERT_HOURS` sends an alert and shows a note on the card. The
  panel never allows mail again by itself.

Each press needs the permission `instances.mail_switch` (super admins and administrators) and `projects.manage` in the
project, the instance's name typed, a reason, and **Confirm it's you**. Every press is in the activity log with the
reason, the servers and the figures of that moment. Settings: [Configuration](CONFIGURATION.md#production-outgoing-mail).

| Permission | Roles | What it allows |
| :--- | :--- | :--- |
| `instances.mail_switch` | administrators, super admins | Block and allow a production instance's outgoing mail, and send its queue now. |

### When the Mail tab stays empty

| Check | How |
| :--- | :--- |
| The catcher runs | `docker ps` lists `sudoo-mail` as healthy; else `cd /opt/odoo/manager && docker compose up -d mail`. A `compose.yaml` from before 3.0 has no `mail` service: take the release's one. The Mail tab says when the catcher is not running. |
| It is on the instance's network | `docker inspect sudoo-mail --format '{{json .NetworkSettings.Networks}}'` lists `odoo-<name>_default` (the panel adds it within 30 seconds). |
| Odoo sends to it | The instance was restarted since it left production; in Odoo, Settings, Technical, Emails, the e-mail's state and its failure reason. |
| Code that opens its own SMTP connection | Not caught: only Odoo's own mail sending goes through `odoo.conf` and `ir.mail_server`. A module that connects to an SMTP server by itself is not stopped (the instances can reach the Internet). |

---

## 24. Projects and branches

A **project** is one GitHub repository, as on Odoo.sh: it links an existing repository, or the panel creates a
new, totally empty one in an organisation ([Creating repositories for new projects](#creating-repositories-for-new-projects)).
Its page lists every branch of the repository with the
branch's stage (production, staging or development), its instances and its latest commit. Every instance of a
repository belongs to that repository's project. What people do with projects is in the
[User manual](USER_MANUAL.md#2-projects); this section is for the server.

### Existing instances

When the panel starts, every instance that is in no project joins its repository's project, and a project is
created for each repository that has none ("adopted"; its Odoo version and edition are those of its production
instance, else its staging instance, else its newest instance). Only `PROJECT=<id>` is added to the instance's
`.env`: its name, stage, address, backups, Odoo and settings stay as they are, and **nothing restarts**. The
stage of each branch is recorded from its instances (the highest when several instances follow one branch; each
instance keeps its own stage). Running it again changes nothing. The audit log has "project created from existing
instances" and "instance joined a project" for each.

**Plain Odoo lives in a plain project.** An instance created without a repository has no branch and no code, so it
goes into a plain project: a project with a name, an Odoo version and an edition, and no repository (nothing is read
from or written to GitHub for it). **New instance**, **Plain Odoo** asks for one of the plain projects or the name of a
new one. At the upgrade, each plain instance that was in no project got a plain project of its own, named after the
instance. Administrators then see a one-time question on Projects: **Gather in Sandbox** moves all these instances into
one project called Sandbox (the emptied projects go), **Keep them apart** leaves them as they are. Only
`PROJECT=<id>` in each `.env` changes; nothing restarts and nothing is deleted. When someone gives a plain instance a
repository (**Connect a repository**), it moves to that repository's project.

### What each stage does

The rules of [Instance stages](#instance-stages) apply to every instance; projects add:

| | Development | Staging | Production |
| :--- | :--- | :--- | :--- |
| New instance of the branch | a fresh database (with demo data when `PROJECT_DEVELOPMENT_DEMO_DATA`) | a neutralised copy of the project's production instance | a fresh database, without demo data |
| A push to the branch | by the branch's **Behaviour upon new commits** ([Build options and tests](#build-options-and-tests)): new code (`AUTO_UPDATE`) by default | with `PROJECT_STAGING_ON_PUSH=rebuild`: a new neutralised copy of production, then the new code; `keep_data`: new code only (a branch can choose its own behaviour) | new code only when asked, or with its automatic updates switched on; always backup + automatic rollback |
| The branch deleted on GitHub | `PROJECT_BRANCH_DELETED` (keep, archive, delete) | archived at most | marked only |
| How many per project | any | any | `PROJECT_PRODUCTION_BRANCHES` (1) |

**A branch deleted from the repository** is marked **Deleted** in the project's branch list (its name muted, last
in its stage) and shows **Deleted from the repository** on its instance's page, with **Back up and download** (a
backup that downloads when it is done), **Switch off** and **Delete instance** (asks first; never offered for
production). When `PROJECT_BRANCH_DELETED` archived the instance, the page says **Backed up and switched off** and
links the backup it made (for an instance archived before the panel recorded it: its newest manual backup made in
the hour before it was switched off, else its Backups tab). The panel notices deleted branches through GitHub's
webhooks within seconds and, every `POLL_MINUTES`, by reading the repository's branches. A deleted branch stays in
the list only while an instance follows it: one without an instance goes as soon as the deletion is noticed, and
one whose instances are kept goes when its last instance is deleted. A look that cannot read the repository, or
that lists no branch at all where branches were seen before, changes nothing.

Changing a branch's stage moves every instance of the branch to that stage, with the same checks as changing one
instance's stage: making a branch production needs a confirmation and is refused beyond `PROJECT_PRODUCTION_BRANCHES`
production branches in the project and beyond `MAX_PRODUCTION_INSTANCES` production instances on the server; leaving production needs a confirmation too. Changing one instance's stage on its
own page records that stage for its branch.

Each branch can have its own Odoo version, as on Odoo.sh: the version chosen in **Create instance** is kept on the
branch (`branches[<branch>].odoo_version` in the project; none: the project's version) and every new instance of the
branch gets it, also those created for new branches, pull requests and staging. The choice is checked against the
versions the panel offers (`ODOO_VERSIONS`). A running instance keeps its version until it is upgraded.

### Staging from production

A staging instance starts from production's data (unless its branch was given an Odoo version of another series: then it
starts with an empty database, and rebuilds are refused): creating it, and rebuilding it, start from a new backup of
the project's production instance (kind `staging-copy`; each production instance keeps only its latest one, and
the production instance keeps serving while it is taken; no update or restore runs on it meanwhile). The copy is then
neutralised:

* **E-mail:** Odoo's mail servers are switched off and the instance sends to the [mail catcher](#23-mail-catcher)
  (every instance that is not production does).
* **Scheduled actions:** switched off (except Odoo's own database clean-up).
* **Payment providers, IAP and other services that act on the outside world:** Odoo's `neutralize` (Odoo 16 and
  later) puts them in test mode or switches them off and marks the database as neutralised; older versions get the
  same for mail servers, scheduled actions and payment providers in SQL.
* **Identity and address:** a new database identity (`database.uuid`, `database.secret`), the instance's own admin
  password, and `web.base.url` set to the staging instance's address.

On a rebuild the branch's latest code is downloaded first, then the repository's modules that are installed in the
copy are upgraded, so staging shows production's data with the branch's code. A rebuild replaces the staging
instance's database and files without a backup of them: staging data is meant to be thrown away. Use
`PROJECT_STAGING_ON_PUSH=keep_data` (or a project's own option) when testers keep work in staging.

### Connect a repository

One dialog connects a repository, from **Code access** and wherever the panel says that it cannot read one
([User manual](USER_MANUAL.md#connect-a-repository)). It offers two ways, one at a time for a repository: with the GitHub App,
or with a deploy key and then the repository's own webhook. Who may do it: `github.manage`, and for a project's
repository also `projects.manage` in that project. Creating the GitHub App, which the first use of **Connect with GitHub** on a
panel does, stays with super admins (`settings.manage`); others are told to ask one, and can use a deploy key. The
app belongs to the account of the person who creates it and can be added to any repository by its admin;
[only what was connected here counts](#whose-installations-count).

* A new key waits in `keys/setup` until GitHub accepts it, so it never takes the place of access that works.
* The list of repositories in the forms waits for GitHub at most `REPOSITORY_LIST_WAIT_SECONDS` (2). Repositories with a
  deploy key are there at once; those GitHub tells about later are added when it answers.
* Repositories that no project has yet are shown to everyone who may create instances, also in one project only. With
  `REPOSITORIES_WITHOUT_PROJECT=project_managers` (**Settings, GitHub**: Who sees repositories that are in no project) only
  people whose panel role has `projects.manage` see and use them; managing a single project is not enough. The panel
  refuses everyone else, API tokens and plugins without that right too, on every page and request: in the list, for the
  branches, access and modules of a repository, and when it would start an instance, connect a project or an instance, or
  add a submodule. The answer is the same whether the repository exists or not. This counts for public repositories too,
  so a public submodule of a repository in no project is then added in git or by someone with the right.
* While the dialog waits for a step on GitHub it looks every `REPOSITORY_SETUP_CHECK_SECONDS` (5; 0: only **Check now**),
  for at most `REPOSITORY_SETUP_CHECK_MINUTES` (15), and never while the page is hidden.
* A private app cannot be added to other accounts than its owner's: for their repositories the dialog offers the deploy
  key ([how to change that](#using-an-app-from-before-for-other-accounts)).
* The app tells about pushes only while `UPDATE_TRIGGERS` names `github-app` (the default). Without it the dialog says that
  pushes are found by the regular check.

### Instant updates and how often repositories are checked

On **Code access**, **Instant updates** gives a repository its own webhook address and secret
([User manual](USER_MANUAL.md#instant-updates)). It is meant for repositories read with deploy keys, which the GitHub
App does not hear about. It needs no change of `UPDATE_TRIGGERS` and no restart, and works next to the App and the
older shared `/hooks/github` with `GITHUB_WEBHOOK_SECRET`: a push told twice is handled once. Whoever has
`github.manage` can set it up, for a project's repository only with `projects.manage` in that project. On GitHub, admin
rights on that one repository are enough: nobody has to own the organisation. The panel must be reachable from the internet at an address that does not change; with a
quick tunnel the page warns about this.

The regular check stays as a safety net. By default every repository is still checked every `POLL_MINUTES`. Set
`POLL_WITH_PUSHES_MINUTES` (Settings, GitHub and updates; for example 30) to check a repository less often while its
messages are proven to arrive, through Instant updates, the App or the shared webhook:

* A repository counts as proven after its first accepted push. A new secret starts this again.
* When a check finds a new commit, or a new or deleted branch, that no message announced, the repository is checked
  every `POLL_MINUTES` again until the next message arrives, and its line says **Needs attention** and why. The longer you
  set the interval, the longer such a missed push can wait.
* The same happens at once when messages are refused (for example a wrong secret).
* An update that could not start (a busy instance, a limit) is still tried again every `POLL_MINUTES`.
* After the panel starts, every repository is checked once. A check that fails changes nothing.
* Open pull requests (previews) are still looked at every `POLL_MINUTES`.

`PUSH_MESSAGE_MAX_KB` and `PUSH_MESSAGES_PER_MINUTE` limit the messages; a push over a limit is found by the check.
A signed push refused only by `PUSH_MESSAGES_PER_MINUTE` also makes the panel look at the repository once,
`PUSH_LOOK_AGAIN_SECONDS` (60) later, so the last push of a burst is not missed. To stay cheap in a flood, at most
`PUSH_LOOK_AGAIN_CEILING` (10) times the limit is examined per minute, and never more than 5,000 messages.

### New and deleted branches

A project learns that a branch was created or deleted from the GitHub App's webhook (create, delete and push events)
or the `github-webhook` trigger (push events) within seconds, and, as a safety net that needs nothing from GitHub,
from a look at every project's branches every `POLL_MINUTES` (`git ls-remote`, through the app, a deploy key or
anonymously). Each branch is handled once, whichever tells first. A project made from existing instances records its
branches at its first look without creating anything, so turning projects on never creates an instance for every
existing branch.

* **New branch:** with `PROJECT_AUTO_DEVELOPMENT` (or the project's own option) a development instance is created,
  as the user `system`, unless the branch has an instance or another stage recorded, the project has
  `PROJECT_MAX_AUTO_DEVELOPMENT` instances it created this way already, or the server is at `MAX_INSTANCES` or
  `MAX_RUNNING_INSTANCES`. A refusal is in the audit log ("no instance for a new branch") with the reason; the
  project page still offers **Create instance**. Its Odoo version follows `PROJECT_NEW_BRANCH_VERSION` (or the
  project's **Odoo version for new branches**): by default the version all the branch's modules are written for
  (their `__manifest__.py`, read from the panel's own copy of the repository, never run), else the project's; the
  first line of the creation's log says why when it differs from the project's or could not be used.
* **Deleted branch:** its instances show that the branch is gone. With `archive` a development instance is backed
  up and switched off (it can be started again, and its lifetime still ends it); with `delete` it is deleted after a
  backup. Staging is archived at most and production is never touched. A busy instance is left as it is.

### Build history

Every branch of a project keeps a history, as on Odoo.sh. A **build** is recorded each time an instance of the
branch gets code from it: when the instance is created, when a push updates it (or rebuilds staging from production),
when someone uses **Get latest code** or **Update submodules**, and when someone rebuilds staging by hand. A build
shows the commit (sha, message, author), who or what started it, when it was queued, started and finished, how long
it took, the instance, the job (whose steps you can open) and a short result:

* **building** while its job runs;
* **success** when the job succeeded;
* **warning** when the job succeeded but Odoo's log has `WARNING` or `ERROR` lines while loading the modules (the
  first ten are kept with the build), or the job left a warning, such as modules that could not be upgraded;
* **failed** when the job failed, with **Why it failed** (the step, the reason, the error details and, when the panel recognises the cause, what it is and what to do about it, `core/failure.py`, `core/failure_rules.py`;
  for a repository the panel cannot read, the fix next to it); an update that was put back keeps the instance on its
  previous build, which stays live;
* **dropped** when the instance moved on: a newer build of it succeeded, it follows another branch now, or it was
  deleted. Only the latest build of an instance is live. A build cut off by a restart of the panel is dropped too.

An update that finds nothing new on GitHub is not a build. Between the builds, the history shows each change of the
branch's stage (who moved it, from which stage to which, and what the new stage does), including the moves made by a
database upgrade and by a plan that no longer allows a production branch, and each restore of a backup into one of
its instances.

#### E-mail to the person who pushed

When a build started by a push fails (an automatic update, or a staging rebuild on push), the panel e-mails the person
who pushed: the project, the branch, the commit, what failed, the error details and what to do. For a repository the
panel cannot read (a new private submodule, or the main repository), it says to give the panel's GitHub App access to
that repository, or else to add a read-only deploy key, with a link to the branch's page. The address comes from
GitHub's push (the pusher, else the head commit's committer or author); with polling, from the commit's author in
the instance's clone. GitHub's noreply addresses are skipped. Without a usable address nobody is e-mailed: the
project's notification channels receive their usual "build failed", and the build says that nobody could be e-mailed.

It is sent at most once per branch and commit, in Arabic when the address belongs to a panel account that uses
Arabic (or the panel's default language is Arabic). The texts are on the **E-mail templates** page ("Deployment of a
push failed" and its Arabic version). Each e-mail is recorded in the audit log with its recipient, never its text.
`PROJECT_EMAIL_PUSHER` (on by default) and each project's **E-mail the pusher when a deployment fails** turn it off.

Each branch keeps its last `PROJECT_BUILDS_KEPT` builds (200 by default; **Settings**, **Projects**). The history is
kept in the panel's storage (collection `build_history`) and removed with its project. Reading it needs what
reading the project needs; branches hidden from someone keep their history from them too
([API](PANEL_API.md#projects): `GET /projects/<id>/builds`, `GET /projects/<id>/branches/<branch>/history`).

### Deploy windows

Deploy windows say **when** pushes are applied to a branch's instances, so production (or any branch) only changes at
agreed times. They are set in a project's **Settings** (the whole project, and each stage) and in a branch's
**Branch settings** ([API](PANEL_API.md#deploy-windows)). Nothing is restricted until a window or a freeze is set:
pushes are applied at once, as before.

* **Windows**: days of the week and a time span, for example every day 22:00-23:59, weekdays 18:00-24:00, or every day
  but Friday 00:00-00:00 (the whole day). A span whose end is not after its start crosses midnight and belongs to the
  day it starts (Friday 22:00-02:00 is Friday night). No window at all: any time, except the freezes.
* **Freezes**: no deploys between two dates (both included), with a reason shown to everyone on the branch, such as
  holidays or month-end closing. A freeze wins over every window.
* **Time zone**: each policy can name its own; otherwise `DEPLOY_WINDOW_TIMEZONE`, else `TIMEZONE`. The page shows
  the zone and its UTC offset next to the next opening. On the days the clocks change the windows follow the local
  clock: a window starting in the skipped hour opens when the clock jumps, and in the repeated hour at the first time.

**Levels.** A branch follows its stage, a stage the project, and the project the server (nothing restricted). A lower
level's own policy wins, unless a level above **locked** its policy: then the levels below keep it, and their own
policy is ignored and refused when saved. Changing a level needs `projects.manage` there.

**What happens to a push.** Outside the window the push is received and the commits it brings are read from GitHub
(the running code is not touched), but it is not applied: the branch shows "Waiting for the deploy window", when it
opens and how many commits wait. When the window opens, the newest code is applied the usual way: backup first,
update, put back when the update or its tests fail. Several pushes become one update listing all their commits. A
locked branch or a busy instance keeps waiting until the next check (`DEPLOY_WINDOW_CHECK_SECONDS`). **Get latest
code**, **Update submodules** and adding or removing a submodule wait for the window too. An instance on another of
your servers follows the same windows, branch locks and "do nothing on new commits": its server is asked for the update
when the window opens, and once it is connected.

**Pushes that arrive together.** Inside a window (or without one) a push waits `PUSH_SETTLE_SECONDS` (20) for more
pushes before its update starts. Each further push restarts the wait, up to `PUSH_SETTLE_MAX_SECONDS` (120) after the
first one, and then **one** update takes the newest code; its build says "3 pushes in one run" and lists the commits.
However many pushes arrive, an instance has at most one update running and one waiting. While it waits, the branch's
history shows **Waiting for more pushes**; **Update now** there, or **Get latest code**, starts at once and takes the
waiting pushes with it. The regular check for new commits (`POLL_MINUTES`) is not counted as a push and never makes
the wait longer. The wait survives a restart of the panel. `PUSH_SETTLE_STAGES` chooses the stages that wait.

A push that arrives while an update runs waits for it, and one update follows. On the stages of
`PUSH_SUPERSEDE_RUNNING` (development by default) the newer push replaces the running update instead, but only while
that update has changed nothing yet: it stops by itself between two steps while it checks the repository and looks up
the new code. From the moment it makes a backup, changes the code, installs requirements, touches the database or
starts a second copy of Odoo, it always runs to its end.

**Apply at.** Anyone who may get new code (`instances.update`) can schedule an update at a chosen time, on a waiting
update or on any branch. A time outside the windows needs `deploys.force` and a reason. The person who scheduled it
and the project's admins get the result by e-mail ("Scheduled update result") and in the bell.

**Apply now.** Inside a window it applies at once. While the window is closed it needs the right `deploys.force`:
super admins, administrators and each project's Admins by default; `DEPLOY_FORCE_ROLES` adds maintainers, and a
project's roles can give it to other levels. A reason is required (`DEPLOY_FORCE_REQUIRES_REASON`), production also
asks to **Confirm it's you**, the activity log records it and the project's admins are told ("Update forced outside
the deploy window").

**Seeing it.** The branch and the project show the window, the next opening, what waits and who forced what (the
last 50 updates applied this way per project). The Builds page marks builds **Applied in window**, **Scheduled** or
**Forced**. `DEPLOY_WINDOWS_ENABLED` off applies every push at once again, and what waited is applied at the next
check.

### Build options and tests

Each project has **build options**, as Odoo.sh's "New build options", and each branch can change them for itself
(project **Settings**, **Development branches defaults**; a branch's **Branch settings** tab; [API](PANEL_API.md#projects):
`GET/PUT /projects/<id>/branches/<branch>/options`). A branch's value wins over the project's, and the project's over
the panel's settings ([Configuration](CONFIGURATION.md#projects)):

| Option | Choices | Default |
| :--- | :--- | :--- |
| Behaviour upon new commits (`on_new_commit`) | `update`: the new code in the same database, the changed modules upgraded; `new_build`: development builds a new database from scratch (the old one and its files are replaced), staging is rebuilt from a new neutralised copy of production; `nothing`: the commit is only recorded in the branch's history | development: `PROJECT_DEVELOPMENT_ON_NEW_COMMIT` (`update`); staging: `PROJECT_STAGING_ON_PUSH` (`rebuild` is `new_build`) |
| Module installation (`module_install`) | `repository`: every module of the repository; `all`: every module Odoo has, with the repository's (localisations, `test_*`, `hw_*` and `theme_*` modules are left out, and modules Odoo marks as not installable; tests are off); `list`: only `modules`; `none`: base installation only (Enterprise keeps its interface) | `PROJECT_MODULE_INSTALL` (`repository`) |
| Test suite (`test_suite`) | `off`; `selection`: the tests of the repository's installed modules; `custom`: `test_tags` in Odoo's `--test-tags` syntax | `PROJECT_TEST_SUITE` (`off`) |
| Demo data (`demo_data`) | new development databases get Odoo's demo data | `PROJECT_DEVELOPMENT_DEMO_DATA` |
| Modules of submodules (`submodule_modules`, `submodule_paths`) | `off`: only the repository's own modules; `all`: the modules of every submodule too; `chosen`: those of the submodules whose paths `submodule_paths` lists ([below](#modules-of-submodules)) | `PROJECT_SUBMODULE_MODULES` (`off`) |

Module installation and demo data apply to new development databases (a new instance, or a `new_build`). Demo data
uses the flag each version knows: Odoo 19 and later load it with `--with-demo`; Odoo 18 and earlier load it unless
told `--without-demo=all`. Production
is never built by these options: its new code always comes through the safe update with a backup and automatic
rollback, and its tests never run on its database.

**How the tests run.** When a build creates or updates an instance of a development branch whose test suite is not
`off`, the panel stops Odoo and runs, in a one-off copy of the instance's own Odoo,
`odoo -d <database> --test-enable --stop-after-init --no-http -u <the repository's installed modules>` with
`--test-tags=/<module>,...` (`selection`) or `--test-tags=<test_tags>` (`custom`); Odoo 15 and earlier run the tests
of the upgraded modules instead (no `--test-tags`). Only then is the instance started. Staging runs them too when the
project's **Tests on staging** (`PROJECT_STAGING_TESTS`) is on or the branch sets its own test suite, on a
**throw-away copy** of the staging database and its files (a PostgreSQL template copy, removed afterwards), so the
tests never touch the data testers work with. A template copy needs the source database to itself: the panel stops
Odoo and ends any other session on it first. Tests that take longer than `PROJECT_TEST_TIMEOUT_MINUTES` (30) are
stopped.

**The result.** The panel reads Odoo's log of the run (checked against real runs of Odoo 17, 18 and 19): the
"N failed, N error(s) of M tests" summary of `odoo.tests.result`, which counts the post-install tests too, the
"Module x: N failures, N errors of M tests" lines, the failing tests (`ERROR` lines of `odoo.addons.<module>.tests`,
with the exception that ended them), `ERROR` lines of `odoo.modules.loading` and `unittest`, and warnings (each
distinct line once). Odoo exits with code 1 when a test fails. The build is then **failed** with "At least one test failed when loading the modules (module_x)" and the
first ten error lines, **warning** when the tests passed with warnings in the log, or **success** with the number of
tests that passed. A failed test does not stop the instance: it starts with the new code, and the build shows that it
failed, as on Odoo.sh.

### Modules of submodules

A submodule's code is downloaded with the repository and is on Odoo's addons path, but by default its modules are not
installed in a new database: only the repository's own modules are (a submodule often brings many modules, such as a
whole OCA repository, of which you need a few). **Modules of submodules** changes that, per project (**Settings**,
**Development branches defaults**) and per branch (**Branch settings**):

* **Off** (`off`, the default): the repository's own modules only, as before.
* **All submodules** (`all`): the modules of every submodule too, nested submodules included.
* **Only these submodules** (`chosen`): the modules of the submodules whose paths you list, comma-separated, as
  `.gitmodules` names them (`car_rent`, `vendor/oca-web`). A path inside a submodule (a nested submodule, or one of
  its folders) works too; a path outside every submodule installs nothing. Choosing it without a path is refused.

It adds to **Install all the modules of the repository** and to **Install every Odoo module**; **Install only these
modules** and **Base installation only** install exactly what they say. It applies to every new database of the
project made without a copy: a new development instance or build, and a new staging or production instance that
starts empty. The job's log lists the submodules' modules it installed, and a note says so when none was found. The
panel's default is `PROJECT_SUBMODULE_MODULES` (with `PROJECT_SUBMODULE_PATHS`), [Configuration](CONFIGURATION.md#projects).

### Commit statuses

The result of each build is shown on GitHub next to its commit (pull requests show it in their checks), when the
GitHub App may write statuses and the project's **Commit statuses** (`PROJECT_COMMIT_STATUSES`) is on:

* `pending` ("Building") when the build starts, `success` when it ends with success or warning, `failure` when a test
  failed, `error` when the build failed otherwise;
* the context is `sudoo/<stage>` (`sudoo/development`, `sudoo/staging`, `sudoo/production`), and **Details** opens
  the branch's history in the panel (`<panel address>/projects/<id>/branches/<branch>`);
* GitHub is told in the background: a slow or refusing GitHub never holds or fails a build (the panel's log says
  when a status could not be set).

**The permission.** Apps connected from this version on ask for **Commit statuses: Read and write**. For an app
connected earlier: on GitHub open the app's settings, **Permissions and events**, **Repository permissions**, set
**Commit statuses** to **Read and write** and save; then an owner of each account it is installed on accepts the new
permission on the installation's page (GitHub sends them an e-mail). The panel sees the accepted permission at its
next look at the installations (within a minute of opening Code access, or **Refresh**). Until then no status is
set, and the project's branch options say so (`commit_statuses.available`).

### Fixes for failed builds

When a build fails for a known reason that has one certain repair, its **Why it failed** shows that repair as a
ready change (`BUILD_FIX_SUGGESTIONS`, on by default). The panel reads the files of the build's commit from the
instance's code on the server and offers a fix only when it is sure:

* **A module missing from the manifest's dependencies**: a view or data file uses another module's record
  ("External ID not found in the system: sale.view_order_form") and that module is not in `depends`;
* **A version of another Odoo series**: "Invalid version '17.0.1.0.3'" on Odoo 18 becomes `18.0.1.0.3`;
* **A data file that does not exist**: the manifest lists a file the repository does not have; the entry is removed;
* **A bare `&` in XML** ("xmlParseEntityRef: no name"): written `&amp;`, and offered only when the file is then
  valid XML;
* **A missing Python library** ("No module named 'yaml'"): its pip name (`PyYAML`) is added to the repository's
  `requirements.txt`.

Anything else, or a case where the repair is not certain, keeps the explanation only. Only people who may read the
branch's logs see the fix.

**Pull requests.** With `BUILD_FIX_PULL_REQUESTS` on (off by default), **Open a pull request with this fix** opens a
pull request from a branch of the panel's own, `sudoo/fix-<build>`, made from the branch's newest commit; the fix is
computed again on that commit, so a branch that moved on is never given a stale change. The panel never pushes to the
branch itself. It needs the GitHub App's **Contents: Read and write** and **Pull requests: Read and write**
(add them in the app's permissions, then accept them on the installation); without them the patch is shown to copy.
Opening it needs **instances.update** in the branch and is recorded in the activity log.

### Promoting to production

Moving a branch into production (dragging it onto **Production**, or **Move to, Production** in its menu) opens the
**pre-promotion checklist**; staging branches also have **Promotion check** in their menu, to read it before merging
into the production branch on GitHub. Each item is green, amber or red, with the reason:

| Item | Green | Amber | Red |
| :--- | :--- | :--- | :--- |
| Build | the branch's latest build succeeded (and its tests passed) | warnings, still building, or never built | the build failed or its tests failed, or modules failed to install or upgrade (a module with a syntax error: Odoo runs, the module does not) |
| Backup | production's newest backup is younger than `PROJECT_PROMOTION_BACKUP_HOURS` (or there is no production yet) | older, or none: **Back up now** starts one | |
| Modules | the modules added and with a new version, read from each `__manifest__.py` at both commits | a module removed, or a version going down | |
| Migrations | no migration scripts to run | scripts in `<module>/migrations/<new version>/` will run on production's next upgrade: run them on staging first | |
| Odoo version | the branch and production run the same Odoo series | | another series, or modules written for another series |
| Lock | no lock on either branch | a lock that lets you through | a lock that does not |
| Capacity | room in the project, the plan and the server | the server is near its capacity (production never pauses) | the project's or the plan's production limit |
| CI checks (with the [repository guard](#repository-guard)'s checks on) | the checks of the latest build's commit passed on GitHub | running, none, unreadable, or failed while **Failing checks stop a promotion** is off | failed, with **Failing checks stop a promotion** on |

Red items stop the move while `PROJECT_PROMOTION_BLOCKS` is on. Someone with `projects.manage` in the branch can tick
**Promote anyway**; the move is then made and the audit log records "promotion checklist overridden" with the red
items. The API does the same: `PUT .../stage` answers 409 unless the body has `"promote_anyway": true`.

The modules and migrations come from the panel's own copy of the repository (`<ODOO_ROOT>/manager/mirrors/`, a bare
clone without file contents: git downloads the history and folder listings, and only the `__manifest__.py` files
the panel reads). It is fetched at most every 30 seconds, through the GitHub App, a deploy key or anonymously, like
the instances' code. Manifests are read as data and never run. When git cannot read the repository and the GitHub
App covers it, GitHub's compare API answers instead, without module versions.

**Compare** in a branch's menu shows the same comparison between any two branches: commits ahead and behind, the
commits, the number of changed files, the modules and the pending migrations, with a link to GitHub's compare page.

### Scheduled staging refresh

A project's Settings tab has **Scheduled refresh from production**: off, daily or weekly (a day), at a time in the
panel's `TIMEZONE`, for every staging branch or the ones you choose. At that time each staging instance of those
branches is rebuilt exactly as **Rebuild from production** does it ([Staging from production](#staging-from-production)).
An instance is skipped, with the reason, when its branch or production's branch is locked, it is busy with another
job, it cannot be rebuilt (no production instance, another Odoo version), or production's data would reach people
production's branch is hidden from. Each branch's history gets a **refresh** entry listing what was rebuilt and
what was skipped (the web app is told at once, and the project's notification channels with the event `staging_refreshed`); the run is in the audit log ("staging refreshed from production").
**Refresh now** runs it at once. Changing the schedule needs `projects.manage` and `instances.restore`.

### Moving a project to another server

Moving is **off by default**: an administrator turns on `PROJECT_MOVE` in Settings first (`PROJECT_MOVE_POLL_SECONDS`, `PROJECT_MOVE_MAX_INSTANCES` and `PROJECT_MOVE_MAX_ACTIVE` are the other settings; see [Configuration](CONFIGURATION.md)). There is no move of a single instance here, only of a project. A project's whole set of instances can be moved to another server in one request (`POST /projects/<id>/move`, needs
`instances.move` and the servers package). The panel plans it first: it checks that every instance is on the same
server, that the target is another one, that the package sees no reason against it, and that you confirmed the
production instance (production is switched off for a short time while it moves). **When** is now, the next default
maintenance window (the one in Settings, Maintenance) or a time you choose; until it starts you can cancel it.

Instances move one after the other, development first, then staging, production last, each with the servers
package's own instance move (backup, restore, start check, switch; the old copy is deleted after the switch, only the usual deletion backup stays). Only one move per project runs at a time (a second request answers 409), and while it runs every change to the project and its instances is refused with a message (reading still works). A planned move that finds the project changed when its time comes is cancelled and has to be planned again. If a step fails, the instances
already switched are moved back, last first, and the move ends as **rolled back** with the reason. If moving one
back fails as well, it ends as **needs attention** and lists where each instance is now; nothing is hidden. After
a restart of the panel a move continues from its stored steps and asks where an instance is before moving it. A
finished move can be moved back: that is a new move to the server it came from. Every step is in the audit log.

### Pull-request previews

With a project's **Pull-request previews** on (`PROJECT_PR_PREVIEWS`, off by default), each open pull request gets a
development instance of its branch:

* The panel hears of pull requests from the GitHub App's webhook (**Pull request** events) and, when a webhook did
  not arrive, by looking at the open pull requests every `POLL_MINUTES`.
* When the branch already has an instance (a project that creates instances for new branches made one), that
  instance is the preview and is never deleted for the pull request. Otherwise a development instance of the
  branch is created, as for a new branch.
* At most `PROJECT_PR_PREVIEW_LIMIT` previews per project (3 by default), and never beyond `MAX_INSTANCES`, the
  running limit or the plan; a pull request beyond them is listed with the reason, and gets a comment saying so.
* The panel writes **one comment** on the pull request with the preview's address and the panel's link, and changes
  it when a build of the preview starts and ends (status and commit). This needs **Pull requests: Read and write**
  (or **Issues: Read and write**) on the installation. Apps connected from this version on ask for them; for an app
  connected earlier, add them on GitHub (the app's **Permissions and events**; tick the **Pull request** event too)
  and have an owner accept them on the installation. GitHub sends pull-request events only to an app that may read
  pull requests: with **Pull requests: Read** alone previews work without the comment; without it, there are no
  previews.
* When the pull request is closed or merged, a preview the panel created is deleted **without a backup** (its data is
  throw-away). A preview that was moved to staging or production, or whose branch is locked or closed by its client, is
  kept, and the comment says so.
* **Forks.** Pull requests from forks get no preview unless the project's **Previews of forks**
  (`PROJECT_PR_PREVIEWS_FORKS`) is on: a fork's code is written by people outside your repository, and a preview runs
  it on your server, with the server's resources and network. When it is on, a fork's preview follows the fork's
  branch and belongs to a project of its own for the fork's repository (it creates nothing by itself), so it never
  mixes with your branches. It reads the fork and its submodules as anyone can, without the panel's GitHub App and
  deploy keys, so a private fork gets no preview unless **Previews of forks use the panel's access**
  (`PROJECT_PR_PREVIEWS_FORKS_ACCESS`) is on. Previews made before this setting existed keep reading as they did.
  The project that a preview made for the fork follows the same setting: its module lists, branch lists and comparisons,
  and the check before an instance of it is created. A fork with a deploy key of its own is read with that key, its
  submodules without any. Instances that exist keep reading as they did.
* **Projects of forks from earlier versions.** When the panel starts, it recognises the projects that earlier previews
  made, as long as the preview they were made for is still listed, and reads them the same way (the audit log names
  them). It leaves any other project as it is. If a project belongs to a fork and its preview is gone, name its
  repository (`Owner/Repo`) in **More repositories of forks** (`PROJECT_FORK_REPOSITORIES`), in Settings, Projects.

The project's Settings tab lists the previews with their status. Each creation, refusal and deletion is in the audit
log.

### Repository guard

A project's **Repository guard** (Settings tab; `repo_guard/` in the code, `/api/v1/projects/<id>/guard` in the
[API](PANEL_API.md#repository-guard)) adds CI checks to the project's repository, reads their results, and sets branch
rules on GitHub. Everything is off by default, per project, and every part can be turned off again. Only the
project's Admins and super admins change it (`projects.access` in the project); every change is in the audit log
("repository guard: ...").

**Defaults are settings.** What a project starts with comes from the panel's settings (**Settings**, **Instances**,
**Projects**; [Configuration](CONFIGURATION.md#projects)): `PROJECT_GUARD_CHECKS` (checks on or off),
`PROJECT_GUARD_STRICTNESS`, `PROJECT_GUARD_PRODUCTION_APPROVALS` (1) and `PROJECT_GUARD_STAGING_APPROVALS` (0),
`PROJECT_GUARD_LINEAR_HISTORY`, `PROJECT_GUARD_SIGNED_COMMITS` and `PROJECT_GUARD_PROTECT_GITHUB_DIR` (production), `PROJECT_GUARD_PUSHERS` (`roles` or
`anyone`) and `PROJECT_GUARD_BLOCKS_PROMOTION`. A project keeps only the values it changes; everything else follows the
settings, also when they change later. Turning the checks on by default only pre-fills the form: nothing reaches
GitHub until a project Admin saves, and results are read only once the panel's pull request exists.

**The permissions it needs.** On top of what the panel's GitHub App already has:

| Permission | Level | For |
| :--- | :--- | :--- |
| Contents | Read and write | committing the check files to the panel's own branch, `sudoo/repository-guard` |
| Pull requests | Read and write | opening, updating and closing the pull request with the check files |
| Workflows | Read and write | GitHub refuses any change under `.github/workflows` without it |
| Checks | Read | reading the checks' results for builds and the pre-promotion checklist |
| Administration | Read and write | creating, changing and removing the panel's rulesets (or classic branch protection) |
| Members (organisation) | Read | already asked for by sign-in with GitHub; used to find the id of a named team |

The panel never asks for them before a project uses the guard. When one is missing, the card names it and links to
the app's **Permissions and events** page and to the installation, where an owner accepts it. Apps connected from now
on can ask for all of them at once: **Connect GitHub** has **Also allow the repository guard** (the manifest's
`default_permissions` then include `administration`, `contents`, `pull_requests` and `workflows: write` and
`checks: read`; `github_app.GUARD_PERMISSIONS`). Each call asks GitHub for a token with only what that call needs; the
code-reading token stays read-only.

**The checks.** The panel commits the files to `sudoo/repository-guard` (a branch only the panel writes; it is
replaced by each new proposal) and opens a pull request into the default branch. It never pushes to a branch people
work on. The files:

* `.github/workflows/sudoo-checks.yml`: on every push and pull request. A first job picks the Odoo series of the
  branch (the project's, or the branch's own version); lint (ruff or flake8), pylint-odoo, the manifest, XML and CSV
  checks and the tests run once per series (the matrix). The tests run on Odoo's official `odoo:<series>` release with a
  PostgreSQL service; any `ERROR` or `CRITICAL` line in Odoo's log fails them. Every action is pinned to a full commit
  hash, the Python tools to exact versions, and the workflow's token may only read the repository. The last job,
  `sudoo-checks`, fails when any other failed: it is the check branch rules require.
* `.github/sudoo/check_addons.py`: the manifest, XML and CSV checks (standard library only).
* `.pre-commit-config.yaml`: the same linters before each commit, each hook pinned to a commit.
* `docs/CHECKS.md`: what each check does and how to run them locally.

Each file starts with "Managed by Sudoo.sh (repository guard)". A file without that line is never overwritten or
removed. Turning checks off opens a pull request that updates or removes the panel's files; when the repository
already matches the choices, an open pull request of the panel is closed and its branch deleted.

**Results.** The panel reads a commit's check runs and commit statuses (its own `sudoo/<stage>` statuses left out) at
most once a minute and shows them on builds. A check run or status named `sudoo-checks` counts only when GitHub Actions
made it (a commit status never does): anyone with write access can post one under that name, so the panel ignores the
others. With **Failing checks stop a promotion to production** on (off by
default), a failing result of the branch's latest build is a red item of the pre-promotion checklist; otherwise it is
amber. Running, missing or unreadable results are amber.

**Branch rules.** The panel prefers rulesets and falls back to classic branch protection:

| Rule | Ruleset (`Sudoo.sh guard: production`, `... staging`) | Classic branch protection |
| :--- | :--- | :--- |
| Pull request with N approvals | `pull_request` rule | required reviews |
| `sudoo-checks` must pass, from GitHub Actions only | `required_status_checks` with `integration_id` 15368 (GitHub Actions) | required status checks with `app_id` 15368 |
| Changes to `.github/` need review (production, `PROJECT_GUARD_PROTECT_GITHUB_DIR`) | `require_code_owner_review` in the `pull_request` rule | `require_code_owner_reviews` |
| No force-push, no deletion | `non_fast_forward`, `deletion` | `allow_force_pushes`, `allow_deletions` off |
| Linear history, signed commits | `required_linear_history`, `required_signatures` | the same settings |
| Admins and Maintainers only | `Sudoo.sh guard: production merges`: an `update` rule with GitHub's Admin and Maintain repository roles as its bypass list | not possible (roles cannot be named): the preview says so |
| Named teams | the same ruleset, the teams as bypass list (organisations only) | push restrictions |
| Named people | not possible in rulesets: **Automatic** switches to classic protection | push restrictions (organisations only) |

**Automatic** uses rulesets, and classic protection when rulesets are not available or people are named. A ruleset is
the panel's when its name starts with `Sudoo.sh guard: `; classic protection has no name, so the panel records the
branches it protected and never changes a branch that was protected before (the preview shows it as left alone).
**Turn off the rules** removes only those. Private repositories on GitHub Free have neither rulesets nor branch
protection: GitHub answers "Upgrade to GitHub Pro or make this repository public", and the preview explains it.

**Who owns `.github/`.** With "Changes to `.github/` need review" on (the default for production), the checks' pull
request also adds `.github/CODEOWNERS` with one entry, `/.github/`, owned by the teams (organisation repositories) and
people named in the pushers, or by the owner of a personal repository. GitHub's CODEOWNERS names teams and people, not
roles: an organisation that names nobody gets a note in the preview and no review rule, until a team is named. Turn it
off, per project or with `PROJECT_GUARD_PROTECT_GITHUB_DIR`, for a team of one. The rule asks for the review once the
CODEOWNERS file is merged; applying the rules before that does not block anything extra.
A repository that already has its own `CODEOWNERS` (at the root or in `docs/`) keeps it: GitHub reads only
the first one it finds, starting with `.github/`, so the panel adds none there and the preview shows the line to add to
the repository's own file.

**Rules already on GitHub.** The next time the rules are previewed or applied, rules written before this change show as
changed (the check's source, the code-owner review) and are updated, which only tightens them. Each application writes
one line per repository to the log ("repository guard: <repository>: branch rules applied (...)").

Applying rules that change production needs the repository's name typed as confirmation (`confirm` in the API).
Every preview, and `"dry_run": true` on the API, shows what would change without changing anything.

### Many branches at once

Every running instance takes memory and processor time, so many branches running in parallel slow every instance.
The project page shows the server's capacity estimate ([How many instances can my server run?](#how-many-instances-can-my-server-run))
and warns when one more running instance would go beyond it; development instances pause when idle, which keeps
the number down. `MAX_RUNNING_INSTANCES` turns the warning into a limit.

### Deleting a project with its instances

A project is normally deleted only once it has no instances left (the project's **Settings** tab, **Delete the
project**; the repository on GitHub is never touched). Set `PROJECT_DELETE_WITH_INSTANCES=true` to let a project be
deleted together with all its instances. It is off by default, and only a super admin with a second factor can change
it (it is one of the security settings).

- **Who:** the roles in `PROJECT_DELETE_WITH_INSTANCES_ROLE`: `admins` (administrators and super admins, the default)
  or `super_admins`. Maintainers, who may delete an empty project, never may delete one with its instances. The person
  must also be allowed to delete each of its instances.
- **What the dialog asks:** it lists every instance that will be deleted, with production instances marked, and says
  that each instance gets its usual deletion backup first (kept like any deletion backup). The person types the
  project's name; when the project has production instances, they also type `production` (or tick the confirmation
  when `CONFIRM_BY_TYPING` is off or does not list `delete`), as for deleting one production instance.
- **Confirm it's you:** the deletion needs a fresh **Confirm it's you** window. An account without a second factor,
  which confirms with its password alone, also types a code the panel e-mails to the account's address (the panel's
  e-mail must be set up; otherwise set up a second factor first).
- **The job:** one job deletes the instances one by one, each through the usual instance deletion (its own job, its
  deletion backup, its line in **Recently deleted**), then the project. When an instance cannot be deleted (for
  example its backup fails), the job stops there: the project and the instances not deleted yet are kept, and the job
  says which instance failed and why. Fix the cause and delete the project again. The deletion does not start while
  one of the instances is busy, still being created, or runs on another server.
- **Audit log:** "project deletion with its instances requested" (with the list of instances), "instance deleted with
  its project" for each instance, "project deletion stopped" when one fails, and "project deleted".

### Permissions and data

Seeing projects needs `instances.view`; creating and linking projects, changing their options and the stages of
their branches need `projects.manage` (maintainers, administrators, super admins); creating an instance of a branch
needs `instances.create`, a staging one and a rebuild also `instances.restore` (they replace data with production's).
Projects are documents in the panel's storage (collection `projects`); each records its access (below).

### Project cards, icons and banners

Each project has an icon and a banner, uploaded on its **Settings** tab or drawn from its name. Super admins,
administrators and the project's admins (permission `projects.branding`) may change them; with
`PROJECT_BRANDING_BY_CLIENTS` on, the company heads of the project may too. Every change and refusal is in the audit
log. Administrators also give projects tags (at most `PROJECT_TAGS_MAX`). Each person's star (pin) is their own.
Instances stopped at the end of their lifetime, and those deleted lately, are listed on the **Recently deleted** page
instead of on Projects ([User manual](USER_MANUAL.md#the-projects-page)).

### Workspace projects (the store)

A store Workspace is a project of its own kind: it is bound to the store's Workspace (`workspace_id`), its code comes
from the Product's repository, and its Odoo version and edition are fixed. The store's API token with the
`orders.write` scope creates it with the first order; the project lists show the customer's company instead of a
repository. Staff can create its instance from the project page (the Product's code at the ordered version). An
administrator can move one Workspace, or all the Workspaces bound to the same token, to another `orders.write` token by typing a confirmation. A
Workspace project can be deleted only while no order or subscription refers to it. Every step is in the audit log.

### Teams, project access and locked branches

> Teams and access per project and branch (branch locks are on every plan) is a premium feature: it installs automatically from Sudoo.sh when your plan includes it. See
> [Premium features](PREMIUM.md).

Teams (**Teams** in the sidebar, `teams.manage`), each project's **Access** tab and branch locks (`projects.access`)
are for administrators and super admins. What people see is in the
[User manual](USER_MANUAL.md#project-access-and-locked-branches); the rules are in
[Security](SECURITY.md#teams-project-access-and-locked-branches). For the server:

* **Upgrading locks nobody out.** Every project made before teams existed has the mode "panel roles": everyone keeps
  the access their role gives, until an administrator adds grants, restricts the project, restricts a branch or
  locks one.
* **Super admins** see every project and branch whatever its grants, so a project nobody else can reach can always be
  repaired. A lock applies to them too, until they unlock the branch (always allowed, audited).
* **Production.** A locked production branch keeps serving, never pauses and keeps its daily backup; only people
  are kept out. Restricting the production branch to a team ("production for the leads") hides it from everyone
  else, its instances included.
* **Automatic work on a locked branch stops:** no update or staging rebuild on a push (the audit log has "automatic
  update skipped (branch locked)"), no deletion when its lifetime ends, nothing when it is deleted on GitHub, no new
  instance for it, and a visit to a paused instance shows a "Locked" page instead of starting it. Data of a locked
  production branch is not copied into staging, by hand or on a push (a push then only brings new code).
* **API tokens** act for the account that created them; tokens made with `sudoo.sh create-token` belong to no
  account and are kept out of restricted projects and locked branches. Give a CI pipeline a token created by an
  account that has the access it needs.
* **Data.** Teams are documents in the collection `teams`; a project's grants, branch rules and locks are in its
  `access`. Deleting an account or a team removes it from every team, grant and lock.

### The plan's limits

Teams and access per project are features of the Pro and Business plans; locked branches are on every plan. The
plan comes from Sudoo.sh in the signed licence (`entitlements.py`); what people see is in the
[User manual](USER_MANUAL.md#plans-and-limits). For the server:

* **Production branches** are counted on the whole panel: each project's production branches (`<project>/<branch>`)
  and each production instance outside a project (`<instance>`), the names the heartbeat reports to Sudoo.sh
  (`usage.production_branch_names`). The plan's number applies on top of `PROJECT_PRODUCTION_BRANCHES` (per project)
  and `MAX_PRODUCTION_INSTANCES` (per server).
* **Not linked** (or `MARKETPLACE` off): the Free plan of the licence. **Linked:** the licence's entitlements, trusted
  until their `valid_until` (24 hours after the last heartbeat by default) while the hub cannot be reached; after
  that the features stay as they were and only new production branches wait.
* **After a downgrade** the licence's `production_keep` names the production branches this server keeps; at the
  heartbeat that brings it, the panel moves every instance of the other production branches to development (its
  `STAGE`, the branch's recorded stage; lifetime "keep", automation and data unchanged; a busy instance waits for the
  next heartbeat), with an audit entry "production branch left production (plan)" and an alert of kind `plan`.
* **The hub's daily API quota.** Calls the panel makes for the account (the catalogue, installs, checkout) count
  toward it; past it the hub answers 429 until midnight UTC, and the panel stops sending them until then (Plugins
  says when they work again). Heartbeats, registration, licence checks, licence acceptances and command
  acknowledgements never count, so licences and plans keep working.

---

## 25. Database upgrades

People's side: [User Manual](USER_MANUAL.md#upgrading-to-a-newer-odoo-version). Settings:
[Configuration](CONFIGURATION.md#database-upgrades). Permission: `instances.upgrade` (administrators and super
admins); upgrading or cancelling on a production instance also needs `"confirm_production": true` in the API.

### How it works

* **Targets.** The next major version this panel offers (`ODOO_VERSIONS`), for example 18.0 to 19.0. Odoo's service
  can skip versions, so an Enterprise database may also go further; OpenUpgrade goes one version at a time.
* **The test** creates a staging instance named `<instance>-odoo<version>` from a new backup of the instance (kind
  `staging-copy`), on the target version, with the repository's upgrade branch (named after the target) or plain
  Odoo when there is none. It belongs to the project and follows that branch. **Run the test again** reuses it.
* **The promotion** runs as one job on the instance itself (kind `db-upgrade`): Odoo stopped (the gateway shows
  **Upgrading**), backup kind `before-upgrade` (the instance keeps its latest one), the method on the live data, the
  code switched to the upgrade branch, Odoo switched to the target version (pinned by digest; Enterprise
  add-ons of the target prepared by the Enterprise source), the database's version checked, Odoo started and waited
  for. Any failure puts back the previous Odoo, the add-ons, the commit and the backup, and starts Odoo again. The project
  records the upgrade branch as its production branch.
* **The rollback window.** For `UPGRADE_ROLLBACK_MINUTES` the instance offers **Cancel the upgrade**, and the panel
  checks Odoo every 30 seconds: after two minutes without an answer (not while a job runs, not when paused or
  switched off) it rolls back by itself and audit-logs it. A cancel stops Odoo and saves the upgraded state first (`before-rollback`).
* **Audit.** Every pre-check, test, promotion, failure, cancel and automatic rollback is in the audit log
  (`database upgrade: ...`) and in the upgrade's own history on the Upgrade tab.

### Upgrade rehearsals

**Rehearse the upgrade** (the instance's **Upgrade** tab, `instances.upgrade`) answers "what would break?" before
anyone plans the real upgrade, in one click: the pre-check runs, a new backup of the instance is copied into a
temporary staging instance, the copy is upgraded with the same method as a test (OpenUpgrade or Odoo's service), the
repository's installed modules are tested there (`UPGRADE_REHEARSAL_RUN_TESTS`), and a report is written:

* a verdict: ready, needs work first, or failed;
* the modules installed before that fail after the upgrade (left to upgrade or install), are missing from the new
  version, or are not ported in the upgrade branch;
* the result of the tests, Odoo's errors and warnings during the job (cleaned like **Why it failed**), how long each
  step took, and the database's size before and after.

Nothing in production changes: it is only read (its backup, installed modules and size). The temporary instance is
deleted after `UPGRADE_REHEARSAL_KEEP_DAYS` (3), like any instance whose lifetime ends; open it meanwhile to look at
the key pages, as the panel takes no screenshots (no browser runs on the server). A rehearsal that fails keeps its
report too. **Download the report** gives one self-contained HTML page to send to the client (print it to PDF from
the browser); reading or downloading it needs `instances.logs`. The last `UPGRADE_REHEARSALS_KEPT` (10) rehearsals of
an instance are kept. Starting one and downloading a report are in the activity log.

### The methods and what the server needs

* **Odoo's upgrade service (Enterprise databases).** A temporary helper with the instance's PostgreSQL version, on the
  instance's database network and with Internet access, installs python3, rsync and ssh, downloads Odoo's upgrade
  script from `UPGRADE_SERVICE_URL/upgrade` at that moment and runs it as Odoo documents it (`test` or `production`,
  `--no-restore`). The script dumps the database, sends it to Odoo's platform with the customer's subscription code
  and downloads the upgraded dump; the panel loads it and merges the new filestore files. The server must reach
  Odoo's platform on port 443 and on a TCP port between 32768 and 60999. The code is passed in a file the helper
  deletes when it has read it, masked in the job's log, and never stored. Using the service needs a valid Odoo
  Enterprise subscription for the database, and it is subject to Odoo S.A.'s terms (Enterprise Subscription
  Agreement, Upgrade Services); the panel asks people to accept that each time.
* **OpenUpgrade (Community databases).** A temporary helper with the instance's own Odoo of the target version
  downloads OpenUpgrade's sources from `OPENUPGRADE_REPOSITORY` at the commit pinned in `OPENUPGRADE_REFS`, installs
  `OPENUPGRADE_LIB` in its own `/tmp`, and runs Odoo with OpenUpgrade's framework and migration scripts (`-u all`).
  It needs Internet access to GitHub and PyPI. Move a pinned commit forward only after reading OpenUpgrade's changes
  for that version.
* **Disk.** An upgrade needs room for a backup and, with Odoo's service, a dump and the upgraded dump at once (in
  `<ODOO_ROOT>/upgrades/work`, removed after the job).

### Honest limits

* Custom modules must be ported by developers, in the upgrade branch. The pre-check only reads manifests: a module
  marked **Ready** may still fail its upgrade.
* Enterprise upgrades need a valid subscription and follow Odoo's terms; Odoo's platform decides how long it takes,
  and a failed request is explained on Odoo's side (its report is in the job's log).
* OpenUpgrade's coverage varies by version and module (see its documentation); Enterprise modules are not covered,
  which is why Enterprise databases use Odoo's service.
* Data changed in production after the final backup is part of the upgrade; data changed after the upgrade is lost
  by cancelling it (the upgraded state is kept as a `before-rollback` backup).
* With Odoo's service, a push to the upgrade branch does not run the test again by itself (the code is not kept).

### Third-party software (notice)

The panel bundles, copies and imports none of the following; it starts them as separate, unmodified programs in
temporary helpers that download them when an upgrade runs:

* **OpenUpgrade** by the Odoo Community Association (OCA), licensed under the GNU Affero General Public License
  v3.0 (AGPL-3.0); source: https://github.com/OCA/OpenUpgrade. Run unmodified, at the commit pinned in
  `OPENUPGRADE_REFS`.
* **openupgradelib** by the OCA, AGPL-3.0; source: https://github.com/OCA/openupgradelib (installed from PyPI).
* **Odoo's upgrade script and upgrade service** by Odoo S.A., downloaded from Odoo's own address at run time and
  used under the customer's Odoo Enterprise subscription and Odoo S.A.'s terms.

---

## 26. Support access

> Support access is a premium feature: it installs automatically from Sudoo.sh when your plan includes it. See
> [Premium features](PREMIUM.md).

A super admin or administrator can let Sudoo.sh support into the panel for a while, to look into a problem with
them: **Settings › Support access** (super admins) or **Support access** in the side bar (administrators; the
permission `support_access.manage`). It needs the panel connected to Sudoo.sh (`MARKETPLACE` on) and
`SUPPORT_ACCESS` on (the default).

### Granting

A grant says:

| Choice | What it means |
| :--- | :--- |
| **View** | See instances, their activity and logs (the viewer role). |
| **Panel admin** | What an administrator does to instances: restart, update, back up, change, restore, delete. Never accounts, API tokens, teams, project access and locks, GitHub, the panel's settings, plugins or support access itself, and no shells. Nothing that would stay after the access ends either: notification channels, a repository's connection, upload links and the public status page are the team's to set up. |
| **Panel admin + shell** | The same with terminals in instances (never as root). Every support shell is recorded, whatever `SHELL_RECORDING` says; production shells follow `SHELL_PRODUCTION`. |
| **For how long** | 1 hour, 1 day or 3 days, up to `SUPPORT_ACCESS_MAX_HOURS`. It ends on its own then. |
| **Where** | All projects and instances (restricted projects and branches stay closed), or chosen projects and instances (a chosen project's restricted branches stay closed; a chosen instance is open whatever restricts it). **Locked branches stay locked** in every case: support is never allowed by a lock and cannot unlock one. |
| **Ticket** | Optional: the Sudoo.sh support ticket it is for. |

**Withdraw** ends one grant at once; **End now** (on the banner every page shows while support is connected) ends
every grant and every support session. Switching `SUPPORT_ACCESS` off ends them all too. At most 20 grants are active
at once.

### How support reaches the panel

Nothing on the server is opened. While a grant is active, the panel keeps asking the Sudoo.sh hub for work over the
connection it already has (the same signed link as the heartbeat: every call signed with the installation key, every
answer checked against the hub's keys), about every 20 seconds while nothing happens. A support person at Sudoo.sh
opens a **session** on the grant with a fresh code from their authenticator app; their requests come to the panel
through that call, and the panel carries each out against its own API as **"Sudoo.sh support (their name)"** with
exactly the grant's level and scope, then sends the answer back. Before each request it checks again that the grant
is active and the session open; withdrawing works at once on the panel, and the hub hears of it within a second or
two. When no grant is active the panel does not call for support at all.

### What you see

* **The banner** "Sudoo.sh support is connected (name)" on every page while a session is open, with **End now** for
  those who manage support access.
* **The activity log**: every request support makes that changes something or is refused, what it reads (each address
  once a session), sessions starting and ending, shells opened and closed, all under "Sudoo.sh support (name)" with a **Support** tag; granting, withdrawing
  and "End now" under the admin's name; expiry under `system`.
* **Shells**: support's are in the list of past shells and recorded like any other (super admins play them).

Support access runs inside the panel: when the panel itself is down, it cannot help.

---

## 27. Servers

> Several servers is a premium feature of Business plans: it installs automatically from Sudoo.sh when your plan
> includes it. See [Premium features](PREMIUM.md).

One panel can manage instances on several servers: the **main server** (where the panel runs) and **other
servers**, for example one in another region, closer to a customer. Each other server runs a small agent
(`sudoo-agent`, the panel's own program) with its own gateway and mail catcher. How many servers you may have comes
from your plan (the main server counts), shown on **Servers**. Without several servers, every instance runs on this
server, shown under its name (`SERVER_NAME`, `SERVER_REGION`).

### Adding a server

1. On the new server: Ubuntu or Debian with ports 80 and 443 open for its visitors. It needs no other open port: the
   agent connects out to the panel.
2. In the panel, **Servers**, **Add a server**: give it a name, a region (free text, for example `Riyadh` or
   `me-central`) and, if you want, the most instances it may take. The panel shows a **join code** and the exact
   command to run, once. The code works once and for `SERVERS_JOIN_CODE_MINUTES` (30); **New join code** makes another.
3. On the new server, run the command as root:

   ```bash
   curl -fsSL https://github.com/Sudoo-sh/sudoo.sh/releases/latest/download/sudoo-install.sh \
     | sudo bash -s -- agent --join '<join code>'
   ```

   The installer checks the server, installs Docker if you allow it, asks you to accept the licence agreement and
   starts the agent. The agent fetches the panel's premium packages with the join code (each checked like on the
   panel: the premium key's signature, and a binding to your panel), joins, and prints the server's
   **fingerprint** (for example `3F2A-91C0-7D4E-B812`).
4. In the panel the server shows **Waiting for approval** with **Approve**. Type the fingerprint the server printed.
   It must match the key that used the join code: if it does not, someone else may have used the code; revoke the
   server and add it again. Once approved, the server is **Online** within seconds.

The agents reach the panel at its public address. If they must use another address (a private network, a fixed
domain), set **Address for other servers** (`SERVERS_PANEL_URL`) before you create the join code.

### Where new instances go

**New instance** asks which server the instance goes to; without a choice it goes to the project's **Default
server** (project settings), else to the main server. A server must be online and have room. Each instance shows its
server on its page. Automatic development instances for new branches go to the project's default server.

Good to know:

* Starting an instance from a backup works on the main server; to start on another server, create it on the main
  server and move it.
* A staging copy of production is made on the server of the production instance.
* Each server needs its own Enterprise add-ons (`ENTERPRISE_SOURCE` in its `.env`) and its own exposure. Private
  repositories are read through the panel's GitHub App: the server asks the panel for a short-lived token when it
  needs one. Deploy keys stay on the main server.
* The panel's instance settings (pausing, backups, time zone, stages, resources, Odoo updates, shells, mail catcher)
  apply on every server; its own secrets never leave it.

### Moving an instance

On the instance, **Move to another server** (permission `instances.move`): choose the server and confirm (production
asks again). The move is a job:

1. the instance is switched off (its visitors see the "switched off" page: **the downtime starts**);
2. it is backed up on its server;
3. the backup is copied to the other server through the panel and checked (size and SHA-256);
4. the instance is created there from the backup: same name, stage, project, branch, version, database and admin
   password; the data is not neutralised;
5. its custom domains go to the new server, each with the certificate it is served with (over the servers' signed
   channel): the new server's gateway serves them at once and the old one stops;
6. its managed name (if it has one, [Managed subdomains](#managed-subdomains)) is pointed at the new server, with its
   certificate, and it is deleted on its old server (which keeps the deletion backup).

The downtime lasts about as long as a backup, the copy and a restore of that instance. When a step fails, the move is
rolled back: what was made on the target is removed and the instance starts again where it was. Its managed name stays
its address; an address given by the exposure (a tunnel link or a port of the server) changes with the server.

Its custom domains stay its domains (the primary one stays its address), but their DNS records still point at the old
server: whoever manages each domain's DNS must point it at the new server. The move's job says so for each domain, and
on the instance's **Domains** tab each moved domain shows "moved here from <server>", the reason (for example "still
points at the old server ... Update its DNS to A 203.0.113.7") and the record to create. The new server checks the
domain on the DNS back-off (and on **Check now**); once it points there the note goes, and a domain that came without
a valid certificate gets its own. A domain the new server already has for another instance is not taken (the job
warns). Each server keeps its own `DOMAIN_DNS_TARGET` (the main panel does not pass it on to other servers); a server
without one (nor `PUBLIC_HOST`) tells people to point domains at its public address. Limits: `MOVE_MAX_BACKUP_GB`,
`MOVE_AT_ONCE`, `MOVE_CHUNK_MB` ([Configuration](CONFIGURATION.md#servers)).

### When the main panel is down

Every other server keeps working on its own: its instances keep serving, paused instances wake when someone opens
them, daily backups run, certificates are renewed, idle instances pause and expired ones are deleted, with the
panel's last settings. Nothing can be changed on them meanwhile, and a job that needs the panel (reading private
code from GitHub) waits up to `SERVERS_WAIT_MINUTES`, then fails with a clear message. When the panel is back, the
agents reconnect within a minute and the Servers page catches up.

When another server is down, its instances stay listed with the status **Unreachable**; the panel refuses actions on
them until the server is back.

### Revoking and removing

**Revoke** (type the server's name) closes its connection at once and refuses its key from then on; its instances
keep running there but the panel can no longer reach them. On the server, `sudo sudoo-install agent leave` stops and
removes the agent and the premium packages it fetched (its instances are kept unless you ask to delete them).
**Remove** takes a revoked server, or one that never joined, off the list; when the panel still knows instances on
it, move or delete them first, or remove it with **Forget its instances**.

On a server: `sudo sudoo-install agent status` shows whether it joined, whether it is approved and connected, its
fingerprint and the panel's.

### Additional servers in the plan

A plan may limit the **additional servers** (the main server is never counted); the plan page shows, for example,
"Additional servers: 3 of 5". A server that would go over the allowance cannot join, and the panel shows the add-on or
upgrade offer. Servers already joined keep working, and nothing is switched off. A plan that states no limit refuses
nothing.

### When the plan no longer includes several servers

The other servers keep running their instances on their own, but the panel no longer reaches them: new instances go
to the main server, and their instances are not listed. When the plan includes several servers again, everything
comes back as it was.

---

## 28. Code profiler

The **Tools** tab of an instance records, for 1 to `PROFILER_MAX_MINUTES` minutes, what its Odoo processes spend
their time on, and shows the result as a flame graph ([User manual](USER_MANUAL.md#the-tools-tab)), as the Tools
tab of Odoo.sh does. Nothing in the instance is restarted or changed.

### How it records

1. The panel makes sure the profiler is on the server. With `PROFILER_IMAGE` empty (the default) it builds
   `sudoo-profiler:py-spy-<version>` the first time, from `python:3.12-slim` and the py-spy wheel from PyPI, pinned
   to one version and checked against its sha256 (`pip install --require-hashes`); this needs the server to reach
   Docker Hub and PyPI once. Set `PROFILER_IMAGE` to a build of your own (with `sh` and `py-spy`) to avoid that.
2. It checks that the instance's Odoo is running and is the one the panel made for it (name and labels).
3. It starts a one-off helper, `sudoo-profiler-<instance>`, that joins the process namespace of the instance's
   Odoo (`--pid=container:odoo-<instance>-odoo-1`) with only the `SYS_PTRACE` capability, no network, no new
   privileges, 256 MB of memory, one processor and 64 processes. It finds the Odoo main process and runs
   `py-spy record --format speedscope --subprocesses --duration <seconds> --rate <PROFILER_RATE>`: the main process,
   its HTTP and cron workers and the gevent process are all sampled. **Stop now** sends py-spy SIGINT; it then writes
   what it has.
4. The file is copied out (`docker cp`), the helper removed, the processes' command lines are taken out of the file
   (they may hold passwords), and a compact call tree for the flame graph is computed once.

Recordings are kept in `/opt/odoo/manager/profiles/<instance>/` (mode 600): the speedscope file, the call tree and a
short description; the last `PROFILER_KEEP` per instance, and all of them go when the instance is deleted. One
recording per instance runs at a time.

If the recording fails with a ptrace error, the server's Docker does not let containers trace processes: check
that the Docker seccomp profile is the default one (Docker 20.10 or later allows `ptrace` with `SYS_PTRACE`) and,
on hosts with AppArmor or SELinux policies of their own, that they allow it.

### Who may record

| Setting (**Settings, Sign-in and security, Code profiler and audit exports**) | Default | What it does |
| :--- | :--- | :--- |
| `PROFILER_ENABLED` | `true` | Off: nobody can record; the Tools tab disappears. |
| `PROFILER_ROLES` | `maintainers` | Besides super admins and administrators: `maintainers`, or `developers` (maintainers and developers), or `admins` only. Viewers never can. The permission is `instances.profile`; project access and locked branches apply. |
| `PROFILER_PRODUCTION` | `true` | Production instances may be profiled; each recording is confirmed when it starts. Off: staging and development only. |
| `PROFILER_MAX_MINUTES` | `5` | Longest recording (people choose from 1 minute up to this). |
| `PROFILER_KEEP` | `5` | Recordings kept per instance. |
| `PROFILER_RATE` | `100` | Samples per second. Each sample pauses the Odoo processes for a fraction of a millisecond. |
| `PROFILER_IMAGE` | (empty) | The build with py-spy; empty: built here as described above. |

Audit log entries: `profiler started` (with the minutes, and `production, confirmed`), `profiler stopped`,
`profile recorded`, `profile failed` (with the reason), `profile downloaded`, `profile deleted`.

---

## 29. Audit log

**Audit log** in the sidebar lists who did what, from where, and whether it was allowed. Each entry also names the
project and branch it is about, when there is one: those of its instance, or of the project it changed. Filter by
project and branch, instance, user, action, result (allowed or refused), dates and any text; sort by a column; page
through it. A project's page links to its own entries (**Audit log**, next to its version), which opens the page
filtered to the project (`/activity?project=<id>`).

**Export** downloads what the filters show as CSV or Excel (XLSX): a year at most and `AUDIT_EXPORT_MAX_ROWS`
entries at most (100,000 by default). Each export is itself an entry (`audit log exported`, with the format, how many
entries and the filters). The panel keeps the newest 200,000 entries. API: `GET /api/v1/audit`,
`GET /api/v1/audit/facets` and `GET /api/v1/audit/export` ([Panel API](PANEL_API.md#accounts-roles-and-the-audit-log)).

---

## 30. Client portal

> Adding clients to projects is part of the Business plan; it comes with the premium teams package
> ([Premium features](PREMIUM.md)). What protects clients (their switch, requests, emergency access and its refusal,
> the activity log) works on every plan, also after a downgrade.

The client portal gives your clients their own view of the projects you run for them, and the switch that closes
them to your team (how clients use it: [User manual, Client portal](USER_MANUAL.md#16-client-portal)).

### The portal's address

Without anything set, clients sign in at the panel's own address and get the portal by their role. To give them an
address of their own:

1. Point a name at the server, for example `portal.example.com` (A and AAAA records, like the panel's name).
2. Set `PORTAL_DOMAIN=portal.example.com` (**Settings › Client portal**, or `.env`), and `PORTAL_NAME` to your
   company's name, shown at the top of the portal and on its sign-in page.
3. With `EXPOSURE=direct` the gateway answers the name on ports 80 and 443 and gets its certificate from the ACME
   authority, as for the panel's own name (Settings shows its state). With `EXPOSURE=proxy`, send the name to the
   panel's port from your proxy, keeping the `Host` header. A tunnel serves only the panel's address.

The portal is the same panel, served on a second name. At the portal's address only clients sign in: anyone else
who signs in there with a correct password is sent to the panel's address, and a client who signs in at the panel's
address is sent to the portal (nothing is started at the wrong one). A session belongs to the address it started at
and never works at the other one. A managed name under Sudoo.sh's domain (`portal.<company>.sudoo.cloud`) needs the
hub to keep its DNS records; until it does, use a name of your own.

### Inviting clients

Open a project's **Clients** tab and click **Add a client** (administrators and super admins: the permission
`clients.manage`, and the project's access). An address that belongs to a client account adds it at once; a new address
gets an invitation by e-mail (it opens the portal's address), and the client joins the project when it accepts.
Choose whether the client may download the project's backups, open a shell in its instances (only while shells are
on, `SHELL_ENABLED`) and **Choose automatic Odoo updates** (the project's **Keep Odoo up to date automatically**, in
the portal: [Odoo updates](#odoo-updates)); the project's **Clients** tab changes them later. Add the same client to more projects the same way; **Remove** takes it out (not the
last client of a project it closed). A client account (role **Client**) sees its projects and nothing else of the
panel: no settings, accounts, other projects or instances outside its projects. A client stays a client: its role
cannot be changed to a staff role, nor the other way round. Inviting someone as **Client** on the **Accounts** page,
or approving an access request with the role **Client** (no role is chosen for you there), makes a client account
too; it reaches nothing until you add it to a project. An invitation that names a client's projects with any role
other than **Client**, or no known role, is refused when it is opened: it never becomes an account. Revoke it and
invite the person again. An account whose stored role is unknown is treated as a **Member** (no rights by itself),
never as a role that sees every project.

### The switch, requests and emergency access

| What | Who | Notes |
| :--- | :--- | :--- |
| Open, close, open for a time | the project's clients | per project and per branch; `CLIENT_OPEN_HOURS` are the durations offered, `CLIENT_OPEN_MAX_HOURS` the longest |
| Name people who pass a closure | the project's clients | people of your team who see the project |
| Ask for access | anyone of your team who sees the project | reason and hours (`CLIENT_REQUEST_HOURS` by default, `CLIENT_REQUEST_MAX_HOURS` at most); a request nobody answered lapses after `CLIENT_REQUEST_EXPIRE_HOURS` |
| Approve, refuse, end access now | the project's clients | an approval names people and hours |
| Emergency access | a signed-in super admin (never an API token) | only while the client allows it (`CLIENT_EMERGENCY_ACCESS` for new projects); a reason and the branch's or project's name typed; lasts `CLIENT_EMERGENCY_MINUTES`; the clients are e-mailed at once |

**Shutting closed projects.** With `CLOSED_PROJECTS_SHUT` off a closure leaves the project visible (view only) to
staff. With it on (the default) a closed or locked project is shut to everyone the client does not let through: no
instances, no pages, no API routes of the project, for every role and token. It stays in the project list as a card
with a ribbon, the client's reason and **Ask for access**. Super admins are shut out too while `CLOSED_SHUT_SUPER_ADMIN` is on (the default; turn it off and they keep
view-only access): that takes access from the people who can repair a panel, who then need the client's emergency
access or a pass, so it needs the owner's own confirmation before release. Locks need a reason (`LOCK_REASON_MIN`, default 5
characters). An administrator with `projects.manage` can lock a whole project from the API.

What a client may do is set by three more switches in **Settings > Clients** (all on by default): `CLIENT_CLOSING` (close a project or a branch), `PROJECT_LOCKS` (lock a whole project) and `BRANCH_LOCKS` (lock a branch). Off hides the control in the client portal and makes the API refuse a new closure or lock (409). Turning one off never lifts what already exists: a closure or lock stays until the client opens or unlocks it, and opening and unlocking always work. They do not change the administrator's own project lock.

A closure works like a locked branch for everyone it does not let through, super admins included, with one
difference: **nobody but the client can lift it**. It lets through the project's clients, the people they named, the
people of an approved request (for its branch, or the whole project) and a super admin's emergency access while it
lasts; never Sudoo.sh support. The panel's own work goes on as for a locked branch: daily backups, monitoring and
certificates continue, production keeps serving, and automatic changes stop (pushes, rebuilds, deletion at the end of
a lifetime, archiving when a branch is deleted on GitHub). A visit still starts a paused instance. While a client
keeps something closed, nobody can add another client to that project, take its last client out, or change, reset,
take the second factors of or delete the client's account.

**Client locks.** A client can also lock a branch or the whole project. A client lock is as strong as a closed switch
(nobody in the panel lifts it, super admins included), lets through only the project's clients and emergency access
while the client allows it (never the people it named or approved requests), and stops automatic deploys and every
other automatic change of what it locks, whatever the switch says.

**Confirmation by e-mail.** With `CLIENT_CONFIRMATIONS` on (the default), every major change a client makes in the
portal (the switch, locks and unlocks, emergency access, approving a request, the people it lets in) waits until the
client confirms it with a one-time link or a 6-digit code sent to its e-mail address, within `CLIENT_CONFIRM_MINUTES`
(15) and in the same browser session that asked. It needs e-mail to be set up; without it these changes are refused
with a sentence that says why. Asking, confirming, a wrong code or session, cancelling and expiry are in the audit log.

The e-mails are on **E-mail templates**: **Access request (client portal)**, **Emergency access (client portal)** and
**Confirm a change (client portal)**, each with its Arabic version, sent in the client's language. Everything is in the audit log, scoped to the project,
and the client reads it as its activity log (its CSV export uses the audit log's).

**The limit.** The switch is an audited control inside the panel. Whoever has root on the server can reach the
instances, their databases and files without the panel (and could reset a client's
password from the command line). Say so to clients who ask; a client that needs stronger isolation runs its
projects on its own server.

---

## 31. Production access rules (beta)

A production instance can say who may open it: people in some countries, people on some addresses or ranges (your
office, your VPN), or either. The gateway applies the rules before anything reaches Odoo. This is a **beta**: the
feature is off until you switch it on, and it is marked **Beta** wherever it shows.

### Switching it on

1. Set `ACCESS_RULES_BETA` to on (**Settings**, **Security**, **Production access rules (beta)**, or `.env`).
2. The panel downloads the country database within a minute (see below). Until it has it, country rules let
   everyone through and every instance with country rules shows a warning (`ACCESS_RULES_GEO_MISSING=open`, the
   default), or let nobody in by country (`closed`).
   The panel's alerts show a standing alert to administrators while the database is missing or older than
   `ACCESS_RULES_GEO_MAX_AGE_DAYS` days (45 by default).
3. Open a production instance, **Settings** tab, **Production access rules**, **Set up rules**.

Turning `ACCESS_RULES_BETA` off hides the feature and stops every rule at once; the rules stay saved. Rules apply only
while the instance is in the production stage: moving it to staging or development keeps them but stops them.

### What the rules can say

| Part | Choices |
| :--- | :--- |
| Who can open it | **Countries** (two-letter codes, chosen from a searchable list with flags), **Addresses** (IPv4 and IPv6 addresses and ranges such as `203.0.113.0/24`, each with a label), or **Either**. |
| What it protects | **Back office only** (the default) or **Whole site**. |
| Always allowed | Paths and addresses that pass whatever the rules say: payment providers' notifications (`/payment/`) and automation webhooks (`/web/hook/`) are on by default; customers' portal sign-in, live chat with website visitors and links in e-mails can be added, and any path of your own. |

**Back office only** covers what someone needs to work inside Odoo or to read its data, and leaves the public website
and the shop open:

| Blocked from outside the rules | Left open |
| :--- | :--- |
| `/web` and everything below it (sign-in, `/web/login`, `/web/signup`, the RPC routes, sessions, the database manager `/web/database/...`) | `/web/assets/`, `/web/bundle/`, `/web/static/`, `/web/image`, `/web/content`, `/web/binary/company_logo`, `/web/webclient/translations`, `/web/webclient/locale`, `/web/health` (the website uses them too) |
| `/odoo` (the back office's addresses since Odoo 17.2) | Every other path: `/`, `/shop`, `/my`, `/blog`, `/website/...`, `/payment/...` |
| `/json` (the JSON-2 API), `/xmlrpc`, `/jsonrpc` | |
| `/websocket`, `/longpolling`, `/bus` (live notifications) | |
| `/report` (printed reports), `/doc` (the API documentation), `/__sudoo/connect` (Connect as links) | |

Paths are compared after decoding (also twice-encoded characters), with `.` and `..` resolved, repeated slashes
merged and in lower case, so `/WEB//login`, `/shop/../web/login` and `/web%2Flogin` are all the back office. The
website's language in front of a path does not matter either: `/fr/web/login` is `/web/login`, and an exception for `/my`
also holds for `/fr/my`.

Customers who sign in to the portal use `/web/login` too: with **Back office only**, they can sign in only from the
allowed places unless you add **Customers' portal sign-in** to the exceptions. Routes the website and the back office
share (for example `/mail/...`) stay open with **Back office only**; they need a signed-in session, which cannot be
opened from outside the rules. Choose **Whole site** when nothing should answer outside them.

### Changing the rules

Only super admins, the project's administrators (those who may change its access) and, with the client portal, the
project's client can change them, and only in the panel: API tokens cannot. A change takes three steps:

1. **Rules**: the choices above.
2. **Check**: the panel shows, before saving anything, whether your current address would still get in (with its
   country), lets you test any other address, and lists sample paths with **Open** or **Blocked** for a visitor
   outside the rules.
3. **Confirm**: type the instance's name and a one-time code, sent by e-mail or read from your authenticator app
   (each code works once; after 5 wrong codes, wait 10 minutes).

The change applies within two seconds and ends every pass given before. The other people who may change the rules
(and the client) get an e-mail (`access_rules_changed`, English or Arabic as each account prefers; texts on the
**E-mail templates** page). The audit log records every code asked, every change and every refusal.

### Opening production from the panel: the pass

**Open Odoo** and **Connect as** on a production instance with active rules go through a pass, so the people who
work in the panel get in from anywhere:

1. The panel checks that the person's project role lets them open Odoo in production (`instances.connect` in the
   production column of the project's roles: Maintainer and Admin by default) and that the client has not closed
   access (client portal: a closed or expired switch, or a client lock). While it is closed nobody gets a pass, and
   the gateway refuses the passes given before. Otherwise no pass is given, and the audit log says why.
2. It signs a token with a key derived from the vault key: the instance, the host name, the version of the rules,
   a random nonce and an expiry two minutes later. The gateway service gets the key in `routes.json`.
3. The browser opens `https://<instance>/__sudoo/pass?token=...&next=/odoo`. The gateway checks the signature, the
   host, the version, the expiry and that the nonce was not used, then sets a cookie for that host only (`HttpOnly`,
   `SameSite=Lax`, `Secure` over https) valid for `ACCESS_RULES_PASS_HOURS` (8 by default) and sends the browser on.
   The cookie never reaches Odoo.

Each pass given, used or refused is an audit log entry (`access rules: pass given`, `pass accepted`,
`pass refused: expired`...).

### The visitor's address

The rules use exactly the address the gateway already trusts for `X-Forwarded-For`:

| `EXPOSURE` | The visitor's address |
| :--- | :--- |
| `direct`, `host-ports`, and custom domains on ports 80 and 443 | The connection's own address. Headers the visitor sends are ignored. |
| `proxy` | The header your proxy sets (`PROXY_CLIENT_IP_HEADER`; with `X-Forwarded-For`, its last address). Your proxy must replace any copy the visitor sent. |
| `tunnel` | Cloudflare's `CF-Connecting-IP`, from the connector. |

### The country database

Countries come from **DB-IP Lite** (IP to Country Lite, [db-ip.com](https://db-ip.com)), licensed under
[Creative Commons Attribution 4.0](https://creativecommons.org/licenses/by/4.0/): no account and no payment, and
the attribution "IP geolocation by DB-IP" is shown next to every country rule.

* While `ACCESS_RULES_BETA` and `ACCESS_RULES_GEO_DOWNLOAD` are on, the panel checks every 6 hours whether a newer
  month is available and downloads it from `ACCESS_RULES_GEO_URL` (this month's file, else last month's while the new
  one is not published).
* It turns the CSV file into a compact range table and refuses implausibly small files. The table and a manifest
  with its SHA-256 are written into `<ODOO_ROOT>/gateway/geo/` (`country.bin`, `country.json`), each replaced
  atomically. The gateway (and the panel) load a new table only when its checksum matches.
* A server that cannot reach db-ip.com: download the month's `dbip-country-lite-YYYY-MM.csv.gz` on another machine,
  serve it over https on your own network, and set `ACCESS_RULES_GEO_URL` to that address (with `{year}` and
  `{month}` in it, or the file's own name). The panel then takes it from there once a month as usual.

### The blocked page

A visitor turned away gets HTTP 403: a page in their language (English or Arabic, by the browser's
`Accept-Language`), light or dark as their system is, with a small animated illustration (no motion when they asked
for less), their country, a reference to quote and the contact line (`ACCESS_RULES_CONTACT`, else made from
`ADMIN_CONTACT_*`). Their address is shown only with `ACCESS_RULES_SHOW_IP`. API clients get a JSON 403
(`{"error": "access_denied", "message", "country", "reference"}`) when they ask for JSON, plain text otherwise. The
gateway's log has one line per blocked request with the same reference (at most 20 a minute per instance):

```
Access rules: blocked 3FA2C91B acme-main 198.51.100.20 US /odoo
```

### Honest limits

Countries are a convenience barrier: anyone can appear to be in another country with a VPN or a rented server, and
the database can be wrong for some addresses. Address rules are much stronger; use them for what matters. See
[Security](SECURITY.md#21-production-access-rules-beta).

---

## 32. Maintenance windows

Sometimes Sudoo.sh plans work on your panel that needs a restart or a short downtime: an update to a new panel
version, a newer Odoo, a restart, or work on the server itself. You choose when it runs. Settings:
[Configuration, Maintenance windows](CONFIGURATION.md#maintenance-windows).

**How it reaches you.** The panel must be linked to Sudoo.sh (`MARKETPLACE` on). Planned maintenance arrives with the
signed answer to the panel's heartbeat: as the signed command `maintenance` and in the signed lease. Nothing else
from Sudoo.sh is run. The panel checks every item against its own allow-list: one of four kinds (`panel_update`,
`odoo_images`, `restart`, `custom`), on the panel, servers, instances or projects, with valid names, a version for a
panel update and nothing else. An item outside the list is refused, and Sudoo.sh is told why. Super admins and admins
are e-mailed (`maintenance_planned`), and a banner shows at the top of the panel.

**Choosing the time.** Open **Maintenance** in the menu. Each item shows what is done, why (in your language), what
it works on, how long it takes, and when it may start: from its earliest start to its deadline (the latest start).
Super admins and admins (permission `maintenance.manage`) choose:

1. **Tonight**: the next `MAINTENANCE_TONIGHT_TIME` (02:00 by default).
2. **This weekend**: the next `MAINTENANCE_WEEKEND_DAY` at the same time.
3. **Default window**: the next `MAINTENANCE_DEFAULT_WINDOW` (01:00-05:00 every day by default).
4. **Another time**: any start between the bounds, at least `MAINTENANCE_LEAD_MINUTES` from now.

Times are in `TIMEZONE`. The account's owner may also choose on app.sudoo.sh; the choice made last wins. If nobody
chooses within `MAINTENANCE_CHOOSE_HOURS` of its arrival, or `MAINTENANCE_CUTOFF_HOURS` before its deadline, the panel
picks the first default window that fits and says so by e-mail. If the deadline has passed (the panel was off), an
optional item fails, and a required one runs as soon as possible.

**Clients.** Clients of the projects an item works on see it in the client portal (only their own instances) and get
its e-mails (`MAINTENANCE_REMIND_CLIENTS`). With `MAINTENANCE_CLIENT_CHOICE` on, they may choose its time too,
confirmed by e-mail like their other major changes.

**Reminders.** `MAINTENANCE_REMINDER_HOURS` (24 and 1 hours by default) before it starts, administrators and the
clients of affected projects get a reminder. Visitors of an instance during the work see a **Scheduled maintenance**
page, and the project's public status page shows upcoming maintenance.

**How it runs.** One item at a time, at its window:

- **Instances** (a newer Odoo, restarts): through the usual jobs, one instance at a time. Development first, then
  staging, production last. Before a newer Odoo, production and staging instances are backed up
  (`MAINTENANCE_BACKUP_FIRST`). Afterwards Odoo must answer, otherwise the step fails. After a failure, no production
  instance is touched. A paused instance stays paused; it starts with the newer Odoo when someone opens it.
- **Automatic Odoo updates** are not sent by Sudoo.sh: the panel runs them itself in the default window, in the same
  order and with the same backup first ([Odoo updates](#odoo-updates)).
- **Closed and locked projects**: an instance whose branch its client closed or locked is skipped, unless that client
  let this maintenance run (in the portal, confirmed by e-mail). A branch your team locked is skipped too.
- **A restart of the panel**: the backend restarts once no job runs. Instances keep serving.
- **A panel update**: the panel asks for it in `<ODOO_ROOT>/manager/update-request.json` and waits up to
  `MAINTENANCE_UPDATE_WAIT_HOURS` for the new version. Install it with `sudo sudoo-install update --version X.Y.Z`.
  Once the panel runs that version, the item is done.
- **Other work** (`custom`): Sudoo.sh does it during the window; the item ends when the window ends.

Instances on other servers are skipped (their agents do not run maintenance yet). The Cloudflare connectors
(`sudoo-connector-*`) are never started, stopped or recreated by maintenance.

**Afterwards.** Each step's result is shown on the Maintenance page and sent to Sudoo.sh, signed. Administrators and
clients are e-mailed the result (`maintenance_result`). Everything is in the audit log.

### The Updates page

**Updates** in the menu (super admins only). The page shows the installed version, the latest release and its class: a
*major* release changes the first number, *minor* the second, *patch* the third. Reading the latest release is off by
default (`UPDATE_RELEASE_SOURCE=off`): the panel contacts no outside source until a super admin sets it to `github` in
Settings, Panel updates (the public release list of `UPDATE_RELEASE_REPO`, read-only, no sign-in, at most every 6
hours). When a newer version appears, every super admin with an e-mail address gets one e-mail for that version
(`panel_update_available`, English or Arabic); it installs nothing. The settings are in Settings, Maintenance, Panel
updates. You plan an update now, in the default
window or at a time you choose, and it then runs as the maintenance above (reminders, the request for the host's
`sudoo-install update`). A major update never starts until a super admin confirms it on this page: planning it there
is the confirmation, and neither the default window nor `UPDATE_AUTO_RULE` confirms it. With `UPDATE_AUTO_RULE=window`
minor and patch updates are planned in the default window by themselves. Only super admins have the permission
`updates.manage`.

---

## 33. Kubernetes engine (beta)

> A **beta**: try it on a server you can rebuild. Docker stays the default engine, and the instances you have stay on
> Docker until you move them. How it works and why: [Kubernetes engine](KUBERNETES_ENGINE.md).

The Kubernetes engine runs an instance in its own namespace of a k3s cluster instead of as a Docker Compose project.
The panel reaches the cluster with a ServiceAccount whose rights stop at its own namespaces, instead of the Docker
socket, and the cluster can grow by nodes you add from the panel.

**What you need:** at least 8 GB of memory on the server (k3s itself takes about 1 to 1.5 GB), Ubuntu or Debian, and
the panel installed. Enterprise instances, the mail catcher, Connect as, the code profiler, database upgrades,
project builds and imports do not work on Kubernetes instances yet (they stay on Docker).

### Installing k3s

1. On the panel's server, as root:

   ```bash
   sudo sudoo-install engine kubernetes
   ```

   The installer carries the k3s preparation script (`k3s-prepare.sh`) and runs it, after asking. It installs k3s (a
   pinned version) with Pod Security `restricted` as every namespace's default, Secrets encrypted on disk, an audit
   log in `/var/log/k3s/`, and Traefik switched off (the panel's gateway serves visitors). It creates the namespace
   `sudoo-system`, the panel's ServiceAccount and its rights, writes the panel's kubeconfig to
   `<ODOO_ROOT>/manager/kubernetes/kubeconfig.json` (mode 600), adds the panel's lines to its `.env` (at least
   `KUBERNETES_ENGINE_BETA=true`; all settings: [Configuration](CONFIGURATION.md#kubernetes-engine-beta)) and starts
   the panel's services again. A new installation can choose Kubernetes the same way (`--engine kubernetes`).
2. **New instance** now shows **Engine**: Docker or Kubernetes (beta).

### Moving an instance between Docker and Kubernetes

On the instance, **Move to another engine** (permission `instances.move`). The instance is switched off, backed up,
removed from its engine, created on the other one from that backup and started; its name, link, database, files and
passwords stay. If it does not start, it is put back where it was from the same backup. Production asks you to
confirm.

### Adding nodes

Settings, **Kubernetes (beta)** lists the cluster's nodes: status, version, processor and memory, and what is used
now. **Add a node** (several servers, a premium feature of Business plans) shows the command to run on the new
server once, with a join token that works for `KUBERNETES_JOIN_TOKEN_MINUTES` (60):

```bash
curl -sfL https://get.k3s.io | INSTALL_K3S_VERSION='v1.36.6+k3s1' \
  K3S_URL='https://<your server>:6443' K3S_TOKEN='K10...' sh -s - agent
```

Set `KUBERNETES_JOIN_URL` to the address the new server reaches this one at, and open TCP 6443 and UDP 8472 between
your servers only (a private network or the firewall), never to the internet. The token starts with the hash of
your cluster's certificate authority, so the new node refuses any other server. The panel does not keep it.

### Good to know

* Each node downloads Odoo and the database server the first time it runs them; the first instance on a node takes
  longer to start.
* Volumes are folders on the node (`local-path`): an instance stays on the node it started on, and if that node is
  lost, its instances' data is lost with it. Back up as usual: more nodes give more room, not high availability
  ([Kubernetes engine, section 16](KUBERNETES_ENGINE.md#16-real-high-availability-later-phase)).
* Remove k3s with `/usr/local/bin/k3s-uninstall.sh` once no instance runs on it (move them to Docker first): it
  deletes every Kubernetes instance's data.

---

## 34. AI explanation of failed builds (optional)

Off by default. When an administrator turns it on, a person who may read a branch's logs can press **Explain with AI**
on a failed build of a project that opted in. The panel shows the exact text it would send, and nothing leaves the
server until that person confirms. The answer is plain text, labelled as written by a model, and is not stored; the
panel runs nothing and changes nothing because of it.

**Set up** (Settings, Advanced; needs `settings.manage`):

1. Add the service's `host:port` to `EXPLAIN_ALLOWED_DESTINATIONS` in the server's settings. This list is separate
   from the notification allowlist, and is empty by default. Only public addresses are accepted: servers on a private
   network or the same machine are **not supported in this version** (a later mode would need its own review). The
   panel's own address and cloud metadata or link-local addresses are always refused.
2. In Settings enter the chat-completions URL (no query string, parameters or `#`: the address is shown as plain text
   to administrators, so put the key in the key field only, and nothing secret in the path either: the panel does not treat the address as a secret), a model name and an API key (saved in the panel's vault, never shown
   again), and switch it on.
3. Turn it on for each project that should use it (a person with `projects.manage`, from a failed build's card).

**What is sent.** A fixed instruction (English or Arabic), the recognised cause's title when there is one, and at
most 40 lines (4000 characters) of the stored error details of that build, scrubbed again. Never the step's title,
the branch, the instance name, the repository or the person's name. The scrubber hides the patterns it knows (private
keys, bearer tokens, `key=value` secrets, URL credentials, JWTs, known key shapes, long random strings, e-mail and IP
addresses, and some wrapped lines). It is best effort: **it cannot guarantee that no secret or personal text is left
in**, which is why the person sees and confirms the text first. A hosted service receives it under its own terms;
nothing is promised from the type of endpoint alone.

**Limits.** Each person can have a few previews open at once (and the panel a fixed number in all, counted atomically). A preview works once and for five minutes, and is checked again at confirm (the person's rights, the
project's opt-in, the settings, the build and the destination). One request is in flight at a time, and the hourly
limits `EXPLAIN_USER_LIMIT_PER_HOUR` (10) and `EXPLAIN_PROJECT_LIMIT_PER_HOUR` (30) apply. They limit the number of
requests, not what the service charges. The connection is verified TLS to the checked, pinned address; the whole
exchange has a total deadline and an answer-size cap; errors never repeat the address, the key or the answer.

The audit log records who asked, the project, the build, the host and the size, never the text, the answer or the key.
A model can be wrong, and text in a log can try to mislead it: treat the answer as a hint.

## 35. Products

A **Product** is a building block your company defines: a set of Odoo modules from one of its repositories, with a
name, description, logo and banner, and the Odoo versions it supports. The **Products** page (in the sidebar, for
everyone who sees instances) shows every product of the company like an app store, with where each one is installed
across your projects and servers; search, and filter by category, Odoo version, status, sales and project. A
product's own page has its banner, description, screenshots, modules, versions and their checks, dependencies,
changelog, the branches it is on, and the actions your role allows.

**Who does what** (each a permission, [roles](USER_MANUAL.md#roles)): administrators define, change, update and archive products
(`products.manage`) and sell them (`products.sell`); a project's leads (`projects.manage` in the project and branch)
add products to its branches and remove them. Everything is in the audit log.

### Defining a product

Products are defined by hand: the panel never discovers them by itself. Two ways:

- **From a repository** (recommended): enter `owner/repository`. The panel reads `sudoo-product.yaml` at the top of
  its default branch (or the branch you name), then downloads and checks each version branch the manifest lists
  ([Product manifest](PRODUCT_MANIFEST.md)). The product's id is the manifest's slug.
- **By hand**: name, repository, folder, modules, versions, and optionally a logo (PNG, JPEG or WebP, 96 KB at most).

Anything you change by hand on a product read from its repository stays on top of the manifest (shown as **Set by
hand**) until you clear it. **Update from the repository** reads every version branch again, which also happens each
time the product is added to a branch, and by itself when the repository gets new commits (a push GitHub sends, or
the polling of `UPDATE_TRIGGERS`): the people who define products are told (the bell, the administrators' alert
e-mails). Nothing is applied to any branch by itself: the branch's Products card shows **New version available**,
and **Apply again** takes it.

**Odoo versions and branches.** The repository has one branch per Odoo version. The panel maps a version to the
branch of the same name (`PRODUCTS_BRANCH_PATTERN`, `{version}` by default: 19.0 → 19.0; `odoo-{major}` → odoo-19);
the manifest or the product can name another branch for a version.

**How modules reach the instances** (`PRODUCTS_MODULE_WAY`, per product unless `PRODUCTS_MODULE_WAY_LOCKED`):

| Way | What the panel does |
| :--- | :--- |
| Linked by the panel (`linked`) | Downloads the product's branch next to the instance's code (`.sudoo-products/<id>`, ignored by git) and adds its module folders to Odoo's addons path. Nothing is committed to your repository. |
| Git submodule (`submodule`) | Adds the product's repository to the project's repository as a submodule under `products/<id>`, on the version's branch, commits and pushes (the deploy key or GitHub App needs write access). One instance of the branch does it; the others find it there. |

**Where it may be added** (scope): some stages, and branch names or patterns (`release/*`); empty means everywhere.

### Checks

Each version branch has a **Checked** status: Passed, Warning, Failed or Not checked. The checks (the manifest
against its schema, pictures, modules present, the manifest's versions matching the branch, dependencies) are those of
[Product manifest, The checks](PRODUCT_MANIFEST.md#the-checks); open a version on the product's page to see each one.
With `PRODUCTS_CHECKS_BLOCK_PRODUCTION` (on by default) a version that failed, or was never checked, is not added to a
production branch; elsewhere the panel adds it and warns. A product defined by hand has no manifest: that is only a
warning, and the same checks run on what was entered (its modules are in the branch, its versions, its
dependencies), so it reaches production when the rest passes.

### Product statuses

Two statuses, apart from each other:

| Lifecycle | Meaning |
| :--- | :--- |
| **Draft** | Being prepared: only the people who define products see it; it cannot be added to a branch. New products start here. |
| **Active** | Usable inside the company: it can be added to branches. |
| **Archived** | Hidden from the catalog unless you filter for it, and never added again; branches that have it keep it and their instances keep working (it shows as archived). Archiving needs a reason. |

| Sales (Partner plan, active products only) | Meaning |
| :--- | :--- |
| **Not for sale** | The default. |
| **On sale** | Published to the store with its price (amount, currency, term); needs every version checked. Shows a **For sale** badge. |
| **Sales paused** | No new sales or trials; customers keep everything and keep receiving updates per their terms. Needs a reason. |

**Selling options** (the Sales card, `products.sell`): a price for each term you offer (monthly, yearly, 2 years,
lifetime: any of them), in one currency; the update policy (customers stay on the version they bought, or follow new
versions); and options, each priced as a percent of the term's price or a fixed amount. A product is put on sale
only with them; when they change while it is on sale, the store is told first.

Only administrators change the sales status (`products.sell`), and only with a valid link to the Sudoo.sh account
(the hub's lease): the store is told first, and nothing changes when it cannot be reached. A product on sale is never
archived, moved back to draft or taken off the store directly: pause its sales first; then, with
`PRODUCTS_ARCHIVE_NEEDS_NO_SUBSCRIPTIONS` (on by default), the panel asks the store and waits until no customer
subscription is still running. Every change keeps who, when and why in the product's history and in the audit log.
Two administrators changing the status at the same moment get one change each, the second judged on what the first
left.

### Adding a product to a branch

On a branch's **Settings** tab, the **Products** card lists the branch's products and adds or removes one. Adding or
removing rebuilds the branch's instances (the **Apply products** job on each): a backup first, then the code, the
modules installed (or uninstalled when removed), and a restart; a paused instance stays paused. When a step fails the
instance is put back (from the backup when the database was touched) and the job says why; **Apply again** retries.
New instances of the branch get its products while they are created.

## 36. Starter data

**Starter data** is what the database of a new instance starts with: Odoo's sample data, a language, the main
company (name, country, currency), modules, and records you choose. Templates are made on the **Starter data** page,
field by field (no file to edit); the built-in **Sample data** template is Odoo's own demo data. Products can offer
templates too ([manifest](PRODUCT_MANIFEST.md)): they appear as `<product>-<template>`.

A template's page has two panes: on one side what the template is and its live state (where it applies, mandatory and
locked badges with who set them, its check with links to each problem, what it creates per model, the last change,
and the actions); on the other side the editor, which scrolls on its own. On a phone the summary comes first and folds
away.

**Checks.** **Check** previews what loading the template does, without keeping anything. A passing check shows a
short notification. Problems remain visible with links to their fields. A template with problems is never saved, and every template is checked again when it is used. Templates never write Odoo's
system models (`ir.*`, users, groups, settings, outgoing mail) or system fields: they fill a database with business
data, never change who may do what. Records are created through Odoo's ORM, as the administrator; values are text,
numbers, yes/no, empty, another record of the template (`{"ref": "<key>"}`) or a record Odoo knows (`base.sa`).

**Modules only, and the edition.** A template's **content** is *Records and modules* (as before) or *Modules only*: it
installs its modules and creates no records, so it needs at least one module and no records. Its **edition** is
*Community* (fits Community and Enterprise instances, because Community modules are part of every Enterprise database)
or *Enterprise* (Enterprise instances only). A Community template cannot name Enterprise modules. An Enterprise
template is not offered for a Community instance, and picking it there is refused ("needs an Enterprise instance").
Today's templates are *Records and modules* and *Community*. The API fields are `content` and `edition`
([Panel API](PANEL_API.md)). Several Odoo versions can be named for the module list (`APPS_MAX_VERSIONS`,
[Configuration](CONFIGURATION.md)).

**Rules per stage and branch.** On a project's **Settings** tab (each stage) and a branch's **Settings** tab (its own
rule, which wins over its stage's):

| Rule | New instances |
| :--- | :--- |
| People pick, or none (`ask`) | Whoever creates the instance picks an allowed template, or starts empty. |
| People must pick one (`always`) | They pick one of the allowed templates. |
| Always this template (`lock`) | Every new instance gets the template; nobody picks. |

The project's leads (`projects.manage`) set the rules: the template offered first, which templates are allowed, and
mandatory or locked ones (also from a template's page, **Make mandatory or lock**). Others only pick from what the rule
allows, in the new instance dialog. A stage without a rule follows `STARTER_DATA_POLICY`. A staging instance that
copies production's data, and an instance started from a backup, get no starter data. Every change is in the audit
log; templates are made and changed by administrators (`starter_data.manage`).
## 37. Selling

A company that sells Odoo Solutions to its customers runs the sale in its panel: orders pass an approval chain before
anything is installed, customers book demos with a free specialist, subscriptions end on time (after a backup), and
the company's own people share ideas on a Suggestions board. The step-by-step guide is the
[Selling workflow](manual/15-selling.md); the API is in [Panel API, Selling](PANEL_API.md#16-selling); the settings
are in [Configuration, Selling](CONFIGURATION.md#selling) (Settings, **Selling**).

**The hub lease.** Selling needs the panel to be linked to Sudoo.sh. Without a valid lease, orders, bookings and
subscriptions keep working for `SALES_LEASE_GRACE_HOURS` (72), then become read-only; no reminder is sent and no
subscription is ended until the panel hears from the hub again. Running instances keep running in every case. The
Suggestions board does not depend on the lease.

**Permissions** (roles.py): `orders.manage`, `demos.manage`, `subscriptions.manage` and `suggestions.manage` belong
to super admins and administrators. Everyone else takes part through the company's own lists, set on the pages
(never in `.env`): the members of each approval layer, the demo specialists, the suggestion leads. A member of a layer
needs no permission and sees only that layer's orders, cut to its part (finance: payment and terms; technical: the
modules and the branch, only for projects they can see). The cut is made by the server.

**Orders.** Every finance layer comes before every technical layer. Each layer approves or returns with a reason; two
answers at once decide once (the order has a version, and the second answer is refused with 409). With
`ORDERS_SEPARATE_APPROVERS` one person approves one layer only. Nothing is installed before the last approval; then a
job backs up the branch's instance and installs the sold modules (it holds the instance's running slot, under the
running limits), and the customer's subscription starts.

**Demo bookings.** A specialist is free for a time inside their working hours (or `DEMO_WORKING_HOURS`), in
`TIMEZONE`, and outside their other demos; booking checks again under a lock, so two bookings at once never overlap.
The customer's confirmation carries the company's name and logo (Orders page; the logo is served at
`/api/v1/company/logo` without a session because mail programs fetch it) and an `.ics` file. When the request names a
Product, booking can also prepare a **demo instance** from it (`sales/products_hook.py` asks `products/demo.py`): a
development instance of the Product's newest version this panel runs (and whose checks did not fail), in the project of
the Product's repository (created like the first instance of a repository creates it, so it is never an orphan), on
that version's branch, with the Product's modules and its own starter data template (else the built-in sample data;
the branch's starter data rule still decides when it locks the choice), deleted after `DEMO_INSTANCE_DAYS` (7; 0 keeps
it). It counts like a development instance the panel creates by itself: a locked branch, `MAX_INSTANCES` or the
running limits refuse it, and the booking is then kept without one.

**The Demos page** (Selling, **Demos**; `demos.manage` and the specialists) is the one place for demos. When there are
demo instances, or the panel can make them, it has two tabs: **Demo instances** (each instance made for a booking, and
any other instance named `demo-<product>`, with its Product and project, its status, a sleeping one being paused and
woken by the next visit, when it ends and its link) and **Booking requests** (the queue, the booked and the past
demos, as before). Only the instances the person may see are listed.

**Your demo is ready.** When the demo instance of a booked demo is ready (created, and running or asleep), the customer
who asked gets one branded e-mail in the language of the request (the person who booked it, when the request has no
address): the demo's address, when it ends (left out when it is kept), a note that outgoing e-mail is turned off inside
the demo, and an **Open my demos** button to the Demos page. It goes as soon as the creation ends, and the minute timer
catches any it missed (a restart); the request records it, so it is sent once whoever notices first. A cancelled or
finished demo gets none. `DEMO_READY_EMAIL` (on by default) turns it off; the demos booked while it is off are told
when it is turned on again, if they are still booked.
While e-mail is not set up nothing is marked, so it goes when e-mail works. An e-mail that cannot be sent (the mail
server refuses it, or there is no address to send to) is not counted as sent: the audit log shows "demo ready e-mail not
sent", and the minute timer tries again, three times in all.

**Order configuration.** Administrators with `orders.manage` can follow **Approval layers** from Orders or
Settings > Selling, and open **Company settings** from Orders or Settings. The order queue stays on Orders.

**Orders of a Product.** An order that names a Product and no modules sells the Product's modules for the branch's
Odoo version. Installing it adds the Product to the branch first (its code linked or as a submodule, as the Product
says), so the branch's other instances and new ones get it too; then the modules are installed after the backup.

**Subscriptions.** An end is always the last second of a day in `TIMEZONE`. Reminders (`SUBSCRIPTION_REMINDER_DAYS`,
then daily) and the end run in the panel's timer (`SUBSCRIPTION_CHECK_MINUTES`). Both are claimed in the storage
before anything is sent or started, so a timer that fires twice sends once and ends once. The end backs up first, then
uninstalls the sold modules and/or pauses the instance (`SUBSCRIPTION_END_ACTION`); each finished step is recorded,
so a retry never backs up or uninstalls twice, and three failed attempts leave it for an administrator. The head of
the customer company (the order's client account) sees a "subscription ended" page in the client portal; the other
client accounts of the project see a short notice.

**Company heads.** Each project's client accounts that lead the customer company are flagged on the Subscriptions page
(at most `SALES_COMPANY_HEADS_MAX`, 2). They get the subscription e-mails and the "subscription ended" page; the other
client accounts see a short notice. Without a flagged head, the client account on the order leads.

**Renewing and reactivating.** A renewal before the end adds a term from the old end, with no gap. After the end, a
subscription can be reactivated for `SUBSCRIPTION_RETENTION_DAYS` (30): a backup first, then the sold modules are
installed again (when the end uninstalled them) and the instance started; after the window it is refused with the
date it closed, and nothing new is deleted automatically (data follows the existing deletion rules). A paid renewal
or reactivation is an order (`kind` `renew` or `reactivate`) and goes through the approval layers; staff with
`subscriptions.manage` can also do either directly, with a reason. Everything is in the subscription's history and
the audit log.

**The store's orders.** The hub pushes paid store orders with an API token of the `orders.write` scope (it only
enters orders) and an `Idempotency-Key` equal to the store's order id, so a retried push never makes two orders. The
store sends the Product (the panel takes its modules), the priced options chosen (`finance.options`, kept with the
order and its subscription), and:

- **free trials** (`finance.payment: "trial"`): nothing to pay, so a trial skips the finance layers and waits for the
  first technical one; it ends at the end of its last day (`finance.trial_days`, else `SALES_TRIAL_DAYS`, 14), and so
  does its subscription;
- **paid updates** (`kind: "update"`, a newer `version` of the subscription's Product): finance, then technical, then
  a backup, the newer version's code and the modules updated; the instance must run that Odoo version already (a
  database upgrade comes first, [section 25](#25-database-upgrades)).

Every answer to a push, and every progress report the panel sends back to the hub
(`/api/v1/store/panel/orders/<id>/progress`: approved, installing, ready, cancelled), names the panel's subscription
(`panel_subscription`, `null` until there is one), so the store can push renewals and updates against it. A report the
hub could not take is sent again by the selling timer.

**Dates in Arabic e-mails** use Arabic day and month names; `MAIL_ARABIC_DIGITS` switches their digits to
Arabic-Indic (default: Western digits). This applies to every Arabic e-mail that names a day.

**E-mails** (E-mail templates page): `order_waiting`, `order_returned`, `demo_requested`, `demo_booked`,
`demo_assigned`, `demo_reminder`, `demo_cancelled`, `demo_ready`, `subscription_ending`, `subscription_ended`, each
with an Arabic twin. Those to customers carry the company's name and logo.

### How a store customer first signs in

When a store order's instance is ready, the panel makes the customer's user inside the new Odoo (`ORDERS_FIRST_SIGNIN=odoo_invite`, the default) and that Odoo sends its own invitation e-mail, where the customer sets their password. The password never passes through the panel. The user is an administrator of their own Odoo (`ORDERS_FIRST_SIGNIN_ACCESS=admin`, the default), because the customer owns it; set `user` for an internal user instead. The ready e-mail promises an invitation only when it really went out, and says it comes from the customer's own Odoo address so it is not mistaken for spam. The Odoo needs its own outgoing mail to work. Set `ORDERS_FIRST_SIGNIN=none` or `seller_sends` to change this.

The buyer's e-mail address is sent to the seller's panel with the order, and is shown to the whole view only, not to layer members.

Terms line for the store (placeholder, **owner to approve**): "[Wording owned by the product owner: the buyer's e-mail address is shared with the seller that prepares the order, to set up and support the Workspace.]"

## 38. Code checks

After every build of a project's branch, the panel runs code checks on the code that was built and shows the
results with the build, in the branch list (a badge) and on the build's card. This version only reports: a check that
finds something is a **warning**, and nothing stops a build, a promotion or a deployment. GitHub commit statuses do
not carry the checks yet. Turn them all off with `CHECKS_ENABLED=false`.

### The checks

| Check | What it runs |
| :--- | :--- |
| Formatting | black (`--target-version` per Odoo series, `CHECKS_BLACK_TARGETS`) and isort |
| Lint | ruff, and pylint with the OCA's pylint-odoo plugin (`CHECKS_PYLINT_ENABLE`) |
| Odoo modules | each manifest is a dictionary, its version starts with the branch's series, a license is set, the data and demo files it lists exist, each dependency is in the repository or in Odoo, every XML file is well-formed, every `.po`/`.pot` file parses |
| Front-end | prettier and eslint on the `static/` folders (JavaScript, SCSS, XML), only when there is one |
| Odoo tests | the repository's modules installed with demo data on a fresh database, their tests run (post_install included); a failing test or any ERROR or CRITICAL line in Odoo's log is a warning, and the whole log is kept |
| Security | a secret scanner (detect-secrets: the file, the line and the kind, never the value) and debug leftovers (`pdb`, `breakpoint()`, `print()` in models) |
| The repository's own | its `.pre-commit-config.yaml`, only when there is one; off unless a level switches it on |

`CHECKS_DEFAULT` sets which are on and `CHECKS_STAGES` in which stages. `CHECKS_CUSTOM` adds the server's own checks:
a name, a command and minutes each, run in the checks image on the branch's code with the same limits.

### Who changes them

* **Server** (super admins and administrators, the Settings page): the default set, the stages, the tool versions,
  the server's custom checks, the limits, and `CHECKS_LOCKED`, the checks no project may switch off.
* **Project** (the project's admins; maintainers too with `CHECKS_FOR_MAINTAINERS`): the **Checks** card of the
  project's **Settings** tab switches each check for the whole project and for each stage (development, staging,
  production), and adds the project's own custom checks. A locked check cannot be switched off; a value saved before
  the lock does not apply. Every change is in the audit log.

### How a check runs

1. When the build's job succeeds, the panel copies the built code without `.git` (no remote address, no credential)
   into `<ODOO_ROOT>/checks/<run>/`, with Odoo's module names and the repository's `.pre-commit-config.yaml` beside
   it. The checks then run in the background: the instance is already serving, and at most `CHECKS_PARALLEL` builds
   are checked at once.
2. The checks image is made ready: `CHECKS_IMAGE`, or `sudoo-checks:<hash>` built the first time from
   `python:3.12-slim` with the exact versions of `CHECKS_TOOL_VERSIONS`. This is the only moment tools are downloaded;
   it needs the server to reach Docker Hub, PyPI and npm once. Use your own scanned image in `CHECKS_IMAGE` to avoid
   it.
3. Each tool runs in a fresh container, removed when it ends: no network, no Docker socket, a read-only root, every
   capability dropped, no-new-privileges, the unprivileged user 65534, `CHECKS_CPUS`, `CHECKS_MEMORY_MB` (no swap),
   `CHECKS_PIDS` and a `/tmp` of `CHECKS_TMP_MB` in memory (noexec). It sees only the read-only copy of the code and
   the read-only inputs: no variable of the panel, no secret, token or vault key, no other instance's data. It is
   stopped and removed after `CHECK_TIMEOUT_MINUTES`.
4. The Odoo tests run in the instance's own Odoo image (its unprivileged `odoo` user, no capability, the same limits)
   against a throwaway PostgreSQL whose data lives in memory, both on an internal network created for that run only;
   the containers and the network are removed afterwards, also after a timeout or an error
   (`CHECKS_TESTS_TIMEOUT_MINUTES`). Enterprise projects also get the Enterprise add-ons, read-only.
5. The repository's own checks read their hooks from a Docker volume of the project, read-only. With
   `CHECKS_FETCH_NETWORK=true`, a separate step downloads them first with a network, given only the
   `.pre-commit-config.yaml` (never the code). Off (the default), hooks that need downloading make the check
   **not run**, with a note.
6. Each result is plain text: the status, the seconds, a one-line summary and the output, cut to `CHECKS_OUTPUT_KB`
   and passed through the secret scrubber. Results go with the builds a branch keeps (`PROJECT_BUILDS_KEPT`). A
   restart of the panel marks unfinished checks **unavailable**.
7. When a newer build of the instance succeeds, the checks of its older builds that still wait are dropped and one
   that runs is stopped; they show **Replaced by a newer push**, which is neither a failure nor a warning. So at most
   one run waits per instance. `CHECKS_REPLACE_OLDER=false` checks every build, one after another.

**Cost per build:** the copy of the code, one short container per tool (seconds each) and the Odoo tests (minutes:
an install of the repository's modules with demo data). Switch the tests off per stage on busy servers.

**Not yet:** a check that blocks promotion or deployment, and GitHub commit statuses for the checks; both will come as
separate settings, off by default. Egress to an allow-list of hosts is not built: the fetch step has a network or
none.
## 39. Customise the interface

Super admins (and administrators when `UI_CUSTOMISATION_ROLES` is `admins`) can shape what the panel shows, without
code: hide, rename and reorder menu items and menu groups, choose which columns the Projects list shows by default and
in which order, and hide or reorder the sections of the Overview, of a project's **Settings** tab, the tabs of an
instance and the optional sections of the client portal. Each change applies to everyone or to chosen roles
(Viewer, Developer, Maintainer, Administrator, Member, Client).

**Hiding only tidies the screen.** It never gives or takes a permission: the server checks every request as before,
a hidden page still opens by its link, and Search still lists it. Renaming changes the menu label and the page's
title (the top bar, the browser tab and Search), in English and Arabic; the original name still finds the page in
Search. A rule for clients only changes how the portal shows what clients already see.

Some parts can never be hidden or renamed: signing in and its second factor, **My account** (its security), the
**Audit log**, the **Customise** page itself and the licence. The menu groups that hold them can be renamed and moved
but not hidden. Rules about them are left out when you save or import, and the answer says so. Anything new that an
update adds shows by default: the layout keeps only what is hidden.

### Customise mode

1. Press the sliders button in the top bar (or **Edit in place** on **Administration, Customise**).
2. Choose who the changes apply to: **Everyone** or one role. The page shows at once what that role would see
   (each role still sees only what its permissions allow).
3. On the menu and on the pages, use the eye to hide or show a part, the handle to move it (drag it, or focus it and
   use the arrow keys; Home and End move it to the start or the end), and the pencil to rename a menu item, group or
   tab. On the Projects list in the list view, **Columns** sets the default columns and their order.
4. **Save** keeps the changes as a new version, **Discard** drops them, **Reset to default** goes back to how
   Sudoo.sh shows everything (as a new version too).

People still choose their own columns from **Columns** (kept for their account); their choice wins over the default.

### The Customise page

**Administration, Customise** lists every part that can be customised, including pages you are not on and the client
portal, with the same controls in Customise mode. It also lists rules about parts this version does not have
(removed by an update or from another server's file; they are ignored), and the **History**: each version with who
changed it and when, and **Go back to this version**, which saves the earlier rules as a new version. The last
`UI_CUSTOMISATION_VERSIONS` versions are kept.

**Export** downloads the layout as a JSON file; **Import a file** reads one from another Sudoo.sh server, shows what it
holds first (how many rules, those left out, those naming parts this version does not have), then asks you to
confirm it's you (`UI_CUSTOMISATION_IMPORT_CONFIRM`). A file of another kind or schema, a name with markup, an unknown
action or a file over `UI_CUSTOMISATION_MAX_KB` is refused. Nothing in the file can touch rights, accounts or
settings.

Every save, reset, revert, export and import is in the audit log, with the parts and roles it touched. Turning
`UI_CUSTOMISATION` off stops every rule at once (they are kept). Changing `UI_CUSTOMISATION`,
`UI_CUSTOMISATION_ROLES` or `UI_CUSTOMISATION_IMPORT_CONFIRM` asks you to confirm it's you.

---

## 40. Recovery checks, handoff and costs

Every rule below is a setting (docs/CONFIGURATION.md); the defaults keep the panel as it was, except where noted.

* **Restore tests** (`RESTORE_TEST_EVERY_DAYS`, 0: off; each project can change it). The latest backup of each
  production instance is restored into a temporary development instance, checked (the database opens, the
  administrator signs in through XML-RPC, the installed modules match the backup's manifest) and deleted without a
  backup. The temporary instance passes the running limits like any new instance; a test refused by a limit is tried
  again an hour later. With `RESTORE_TEST_OFFSITE` the latest off-site copy is tested too when the off-site package
  can fetch it. Results: `RESTORE_TEST_RESULTS_KEPT` per instance.
* **Restore capacity check** (`RESTORE_PREFLIGHT`, on). A restore needs free disk for the state saved first plus the
  backup's data and `RESTORE_SPACE_MARGIN_PERCENT`, and `RESTORE_MIN_FREE_MEMORY_MB` of free memory; otherwise it is
  refused with the reason and the refusal is in the audit log.
* **Cutover checklist** (`CUTOVER_CHECKLIST`: `offer`, `require`, `off`). With `require`, the production upgrade,
  the engine move and a project move wait for a complete checklist saved within `CUTOVER_CHECKLIST_VALID_HOURS`.
* **Builds.** `BUILD_PREFLIGHT` checks the repository, the branch and the submodules' addresses before an automatic
  build takes a running slot; a problem becomes a failed build with the reason. `BUILD_FAILED_MODULES_STATUS` makes a
  build whose modules failed a warning or a failure.
* **Creating.** `CREATE_ACCESS_CHECK` makes the New instance form and a branch's Create instance dialog check the
  repository, the branch and every submodule's repository (private ones included) before Create; a problem is shown
  with a link to the Code access page and Create waits (**Check again**). The answer is reused for
  `CREATE_ACCESS_CHECK_CACHE_SECONDS`. With `BUILD_PREFLIGHT` on, the creation job runs the same check first, so an
  API or command-line creation fails at once with the same message. The check
  (`GET /api/v1/repositories/access-check`) needs `instances.create`, and for a project's repository the right to
  create in that branch; it takes GitHub addresses only (never a local, private-network or file address). A project or a
  branch that the caller does not see is answered as one that does not exist.
* **Error messages.** Failure messages and e-mails are written in plain words, without tool names (no Docker, GitHub,
  git, containers or deploy keys), and show no installer commands. Turn on `ERRORS_TECHNICAL_DETAILS` to let
  administrators (`settings.manage`, super admins) see the original technical reason folded under each message.

### Python requirements

Builds install the Python libraries a code asks for, as Odoo.sh does: creating an instance, **Get latest code**, an
automatic update, a branch switch, a new submodule. They read every `requirements.txt` of the code: the repository's
root, each folder of modules (a submodule's root too) and each module folder. The libraries are installed for that
instance only, before Odoo starts and before any module is installed or upgraded (Odoo refuses a module whose
`external_dependencies` are missing).

How it works: a short-lived container of the instance runs `pip install --user` into Odoo's folder in the instance's
own data volume (`/var/lib/odoo/.local/sudoo-requirements/<key>`), and one line in Python's user folder points Odoo
at it from its next start. `<key>` follows the files and the Odoo image, so a build whose files did not change
downloads nothing. The newest set and the one before stay (an update that is put back uses the one before again);
older ones are deleted. Libraries installed by hand from the Terminal (`pip install`, into the same user folder) keep
working alongside and come first.

| Setting (**Settings, Deploys**) | Default | What it does |
| :--- | :--- | :--- |
| `INSTALL_PYTHON_REQUIREMENTS` | `true` | Builds install `requirements.txt`. Each project and branch can change it (**Build options**, **Python requirements**). |
| `INSTALL_PYTHON_REQUIREMENTS_TIMEOUT_SECONDS` | `600` | Longest the installation may take; longer fails the build. |
| `INSTALL_PYTHON_REQUIREMENTS_MAX_MB` | `500` | Most space one instance's installed libraries may take; more fails the build. |
| `REQUIREMENTS_PINNED_ONLY` | `false` | Only exact versions (`hijridate==2.5.0`); another line fails the build. |
| `REQUIREMENTS_REQUIRE_HASHES` | `false` | Every requirement carries `--hash=sha256:...`; pip checks each download against it. |
| `REQUIREMENTS_ALLOW` | empty | When set, only these packages (pip names, comma-separated). |
| `REQUIREMENTS_DENY` | empty | Packages that are never installed. |
| `REQUIREMENTS_PROTECT_SYSTEM` | `true` | The versions of the libraries in the Odoo image are pip's constraints: pip adds libraries, never replaces one Odoo ships. |

A requirements file may name packages (with versions, extras and markers), include another file of the repository
(`-r`) and choose where packages come from (`--index-url`, `--extra-index-url`, `--find-links`, `--trusted-host`).
Editable installs (`-e`), constraints files (`-c`) and local paths are refused with the file and line. A password in
an index address stays out of the command line and of the build's log.

When the installation fails (pip's error, the time or the size limit, a refused line), the build fails with pip's
lines under **Why it failed** (kind "requirements"); the running instance keeps the libraries it had. On the
Kubernetes engine the same settings apply, and three more say where the libraries may come from
([Python libraries of the code](KUBERNETES_ENGINE.md#python-libraries-of-the-code)).
* **Owners.** `INSTANCE_OWNER_CHANGE` says who may change the owner of a staging or development instance.
* **Handoff and export.** `PROJECT_HANDOFF_EXPORT`, `PROJECT_TRANSFER` and `FULL_EXPORT`. A pack is signed with the
  panel's installation key (Ed25519; `signature.json` holds the public key) and never holds passwords, keys, tokens,
  e-mail addresses or the backup files. `PLAN_END_NOTICE_DAYS` sets when Settings > Plan starts showing what stops
  when the plan ends.
* **Mail checks.** `MAIL_INBOUND_TEST` (off) and `MAIL_INBOUND_DOMAIN` for test inbound e-mails into staging and
  development; the panel's form hands them to the instance's Odoo. Routing a real MX record to the server is not part
  of the panel. `MAIL_STATUS_PRODUCTION`, `MAIL_STATUS_DAYS` and `MAIL_DAILY_LIMIT` for production's mail status.
* **Support.** `SUPPORT_CONTACT`, `SUPPORT_BUNDLE_EMAIL` (empty: no button) and `SUPPORT_BUNDLE_LOG_LINES`.
* **Costs.** `SERVER_MONTHLY_COST` (0: hidden), `COST_CURRENCY` and `COST_PER_ENVIRONMENT`.

---

## 41. Plugin settings and MCP

**A plugin's settings.** Open **Plugins, Installed**, then **Manage, Settings** next to the plugin (needs
`settings.manage`). The page has three parts:

1. **Settings:** what the plugin needs. A secret is saved encrypted and never shown again; type a new one to replace it.
   A value that was only sent to an address is not given to the plugin when an update stops sending it there: the page
   asks for it again.
2. **Addresses it may reach:** the plugin reaches none until you approve it. The page shows the paths it may ask for, and
   which value is sent in which header. After an update, a new or changed address asks again, and the page shows what
   changed.
3. **Projects:** the plugin is off until you turn it on for a project, or for every project.

**MCP** lets a person's own assistant program use the panel with that person's rights.

1. Install an MCP plugin, and turn it on for the projects it may be used in.
2. Turn on **Settings, Marketplace, Allow MCP** (`MCP_ENABLED`). When several MCP plugins are installed, choose the
   **Plugin that answers** there (`MCP_PLUGIN`); without a choice it is the first by name.
3. Create an API token with **Allow it for MCP**. Choose the smallest scope that is enough: **Read only** cannot change
   anything.
4. Give the program the panel's address followed by `/mcp`, and the token.

An assistant that runs on the internet (not on your own computer) can use the panel only when the panel's address can be
reached from the internet.

Anyone who has such a token can use it without a signature, so revoke it when it is no longer needed. Every request is
in the audit log, marked `MCP`. Changes to production that ask a person to confirm are refused; make them in the panel.

## 42. Ask AI

**Ask AI** is a button where a build, a check or an instance failed. An installed plugin explains what went wrong. It is
off by default.

**Before you turn it on:** each question sends the failure, excerpts of its log and excerpts of the branch's code to the
provider the plugin uses, under your own contract with that provider. The panel hides what it recognises as a secret
first, but **it cannot guarantee that none is left**.

1. Install the plugin. On its settings page, enter the provider's key, approve the provider's address and turn the plugin
   on for the projects that may use it.
2. Turn on **Settings, Marketplace, Offer Ask AI** (`ASK_AI_ENABLED`).
3. Set the monthly budget (`ASK_AI_TOKENS_PER_MONTH`) and who may ask (`ASK_AI_WHO`: developers and above, by default).

The plugin's settings page shows the month's questions and tokens. The panel counts them from the provider's answers;
the provider's own bill is what counts for payment. When the budget is used up, running questions stop and new ones wait
until the next month (UTC).

An answer is written by AI and can be wrong. It is shown as plain text and nothing is changed because of it. Questions
and answers are kept for `ASK_AI_KEEP_DAYS` (30) and are visible to people who may ask about the same branch. The
audit log records who asked about what, each request's size and status, and the tokens, never the text or the key.

This is separate from [AI explanation of failed builds](#34-ai-explanation-of-failed-builds-optional), which needs no
plugin.

## Known limitations

* **With `EXPOSURE=tunnel`, addresses change after a restart** of the server or of a connector, and the free tunnel
  carries at most 100 MB per request, ends requests that take longer than about 100 seconds, and has no uptime
  guarantee. Direct and proxy addresses are fixed.
* **Direct mode needs ports 80 and 443** of the server; until the panel has a name, it is served with its own
  certificate, which browsers warn about once.
* **Memory**: about 1 to 1.5 GB per running instance. On a 3 GB server, keep one or two instances running; the
  others pause by themselves.
* **Python libraries** a module needs are installed for its instance from the code's `requirements.txt` files
  ([Python requirements](#python-requirements)), not added to the Odoo image.
* **An instance's Odoo version changes only by upgrading its database** to a newer one, tested on a copy first
  ([Database upgrades](#25-database-upgrades)). It cannot go back to an older version.
* **Without the GitHub App or a webhook, updates start up to 2 minutes after a push** (GitHub is polled).
* **The vault key is on the same server** as the secrets it protects: it protects copies and backups of the data,
  not a person who already has full control of the server. See [Security](SECURITY.md#7-what-is-not-protected).

---

## 43. ERPNext instances

The panel can also run **ERPNext**, and other applications made with the Frappe framework, next to Odoo. It is **off**
until an administrator turns it on: **Settings > Instances > ERPNext**. It applies at once, without a
restart (`FRAPPE_ENABLED=true` in the panel's `.env` does the same from the next start). **New instance** then asks first
what the instance runs. While it is off, nothing of it is shown.

**What the server needs.** An ERPNext instance is built on this server from the apps you choose, so it needs Docker 28
or later, 4 GB of free memory while it is built and 30 GB of free disk. The system, the panel and the running instances
use memory and disk too, so the server needs 8 GB of memory and 50 GB of free disk before the installation. The first
build downloads a lot and can take from several minutes to hours on a slow connection; the next ones are faster.
Running, an instance takes more memory than an Odoo one, because it has more services: the `FRAPPE_MEMORY_*` settings
are the most each of them may take.

**What works:** creating it from releases of ERPNext and Frappe (15 and 16) and from your own apps, projects and stages,
starting, pausing and its public address, its logs and terminal, newer releases with a backup first and a way back when
one fails, daily and manual backups and their restore, importing a site from another server ([User
Manual](USER_MANUAL.md#importing-an-erpnext-site)), and a safe copy of production for staging or development.
Such a copy cannot reach other services, unless `FRAPPE_STAGING_OUTGOING` is on. It can be refreshed from production
in its place; when that fails it stays off until it is refreshed again or deleted.

**Branches.** An ERPNext project can have a repository with your own app: one Frappe app at its root. Its branches
then work as an Odoo project's do: each can run as an instance with your app at the branch's commit, a staging instance starts
from a safe copy of production, and a change goes from development to staging to production with the project's locks,
access and deploy windows, a backup first and a way back. Version and other apps of new instances are chosen in the project's settings. A project
without a repository stays as it is.

**What it does not do today:** ERPNext instances run on Docker only and on the panel's own server, not on Kubernetes or
another server. There are no automatic updates after a push: **Get latest code** and newer releases are a person's
choice, and the settings for updates after a push (`FRAPPE_FOLLOW_DEFAULT`, `FRAPPE_BUILD_WAIT_HOURS`) have no effect
yet. A backup is not restored into another instance, and what is made for Odoo only is not there (modules, upgrades
between versions, tools, the mail catcher, code checks, submodules, updates without a restart, previews of pull
requests, running an app's tests, automatic restore tests). Try your apps and a new release in a development instance
first, and keep backups outside this server.

**Importing a site** needs free disk for the uploaded files, for a copy of them that the panel writes anew, and for the data
itself; the import is refused when there is too little. The uploads wait in `BACKUPS_DIR/.imports/`, readable by the panel
only, and are removed when the import ends or after 24 hours without a new piece; the uploaded configuration is among them,
with its passwords. The limits are the `FRAPPE_IMPORT_*` settings and `IMPORT_MAX_GB`.
`tests/erpnext_import.py` tries an import on real instances, on a machine with Docker that runs nothing else.

**Turning it off again** stops new ones: no creation, no safe copy, no import of a site. The ERPNext instances that exist go on, and you manage
them as before: updates, newer releases, backups, restores and deletion.

**A server for ERPNext only.** The installer asks what a new server will run, and the setup page shows the answer to
check. Later, with ERPNext on, turn off **Settings > Instances > Odoo** (`ODOO_ENABLED`, also at once).
**New instance** then starts with ERPNext, and no new Odoo instance, project or demo is made. The Odoo instances and projects
that exist go on in full: updates, new branches, previews, backups, restores and upgrades; a project of plain Odoo gets
another instance from its own page (**New instance**).

Nothing new can be sold meanwhile, because the Products are for Odoo: the store shows those on sale as paused, so nobody can
pay for one, and the selling pages say so. Orders already placed are carried out, a new customer's first Workspace
included, and renewals and updates go on. When the store cannot be told, the switch stays on and the message names the
Products. Once Odoo is on again they are for sale again. The selling pages leave the menu only when there are no Products
and no orders.

While there are no Odoo instances, projects or Products, what is only
for Odoo steps back: Products, Starter data, the **Odoo** tab of Settings, and the download of Odoo images ahead of time. One
of the two always stays on, so the switch of the last one is locked and says why.

Its settings are in [Configuration, ERPNext and Frappe](CONFIGURATION.md#erpnext-and-frappe) and are changed in `.env`
only, except the switch. The Settings page lists them with the others of the server; while ERPNext is off and no instance runs it, only
`FRAPPE_ENABLED`.

ERPNext and Frappe are trademarks of their owners; Sudoo.sh is not affiliated with them.
