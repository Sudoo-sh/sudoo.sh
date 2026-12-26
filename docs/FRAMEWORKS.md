# Frameworks

**Audience:** developers who change the panel, and later anyone who wants to run another application framework on it.
**Covers:** the design that lets the panel run any application framework through a plugin: engines and frameworks, the
hooks a framework implements, capabilities, the naming and migration rules, who owns which setting, the API and the
web app, and the order the work is done in.

> Odoo stays the default and built in. **Frappe, with ERPNext, is the second framework**: it is off until
> administrators turn it on with `FRAPPE_ENABLED` ([Admin guide](ADMIN_GUIDE.md#43-erpnext-instances)). Nothing here
> changes what an existing instance is called, where its files are or how it behaves. [Section 11](#11-phases) says which
> part is built when.

---

## Contents

1. [Why](#1-why)
2. [Two axes: engine and framework](#2-two-axes-engine-and-framework)
3. [Where the code stands today](#3-where-the-code-stands-today)
4. [The framework plugin](#4-the-framework-plugin)
5. [The hook groups](#5-the-hook-groups)
6. [Capabilities](#6-capabilities)
7. [The engine after the change](#7-the-engine-after-the-change)
8. [Naming and migration rules](#8-naming-and-migration-rules)
9. [Settings: who owns what](#9-settings-who-owns-what)
10. [The API and the web app](#10-the-api-and-the-web-app)
11. [Phases](#11-phases)
12. [How the coupling is measured](#12-how-the-coupling-is-measured)

---

## 1. Why

Most of the panel has nothing to do with Odoo: accounts, teams, projects, branches, stages, jobs, public addresses,
certificates, backup schedules, alerts. They work for any application that runs in containers and follows a branch.
What is special to Odoo is how it is installed, updated, backed up and signed in to.

Today the two are mixed. The goal is to separate them, so that Odoo becomes the first **framework** of the panel, and
another one (Frappe with ERPNext is the first) can be added without touching the rest.

---

## 2. Two axes: engine and framework

| | Engine | Framework |
| :--- | :--- | :--- |
| Question | **Where** does an instance run? | **What** runs? |
| Examples | Docker, Kubernetes (beta) | Odoo, Frappe |
| Knows | containers, volumes, networks, pods | services, commands, versions, modules, backups |
| Does not know | what the application is | which platform runs it |
| Package | `src/sudoo/engines/` | `src/sudoo/frameworks/` |
| Entry-point group | `sudoo.engines` | `sudoo.frameworks` |
| Key in the instance's `.env` | `ENGINE` (absent: `docker`) | `FRAMEWORK` (absent: `odoo`) |

The framework describes a **service set** (its containers) and the engine runs it. Every framework works on every
engine that can run its service set, and neither has a list of the others.

In the web app and the documentation this axis is called **Framework**.

---

## 3. Where the code stands today

**Neutral already.** Accounts, sign-in, teams, roles, entitlements, preferences, jobs, events, the audit log, storage,
exposure, update triggers, off-site backup storage, limits, domains, certificates, stages, backup schedules and
retention, most of the project logic, the git and GitHub code, alerts and notifications. They mention Odoo in messages
and comments, but do not depend on it.

**Odoo's own.** `instances/odoo.py`, `core/odoo_args.py`, `upgrades/`, `addons/` (the Enterprise sources),
`starter_data/`, `products/odoo_apps/` and the Odoo.sh tools (`projects/odoosh_*.py`).

**Mixed.** This is the work:

| Part | What is Odoo's in it |
| :--- | :--- |
| Engines (`engines/base.py`, `docker.py`, `kubernetes/`), before [section 7](#7-the-engine-after-the-change) | `SERVICES = ("odoo", "db")`, `prepare_images(version)`, `odoo_cmd`, `filestore_cmd`, `candidate_odoo_cmd`, `odoo_host`; `logs_cmd` and `Observation` mean the service `odoo` without saying so |
| Compose rendering (`instances/integrity.py`, `resources.py`), before [section 7](#7-the-engine-after-the-change) | the record of what was applied is written for exactly the services `odoo` and `db`, and `.env` keys such as `ODOO_IMAGE_REF` |
| Operations (`instances/operations.py`) | `-i base`, the administrator (user 2), `-u <modules>`, `addons_path`, the database a restore goes into |
| Backups (`instances/backups.py`) | the zip (`dump.sql`, `filestore/`, `manifest.json`), `res_users`, neutralising |
| Seamless updates (`instances/seamless.py`, `seamless_upgrade.py`) | the readiness checks and the rehearsal; the relay itself is neutral |
| Resources (`instances/resources.py`) | workers, cron threads and `limit_*` |
| Gateway (`instances/gateway.py`) | `/websocket`, `/bus/`, `/longpolling/`, the readiness page `/web/login`, the `session_id` cookie |
| Monitor, disk use, integrity checks | the containers `odoo` and `db` by name |
| API (`web/v1/resources.py`) | `odoo: {version, edition, database}`, `newer_odoo_image` |

**Commands that go around the engine.** The engine layer is not the only place that runs Docker. These call
`docker exec`, `docker run` or `docker compose` themselves, so they work on the Docker engine only, whatever the
framework: `upgrades/`, `projects/testing.py`, `projects/staging.py`, `instances/imports.py`,
`instances/connect_as.py`, `instances/profiler.py`, `instances/python_requirements.py`, `instances/seamless.py` (one
command), `instances/integrity.py`, `mailcatcher/panel.py` and `checks/runner.py`. Each moves behind an engine method
with the phase that owns it.

---

## 4. The framework plugin

A framework is a class registered under the entry-point group `sudoo.frameworks`:

```toml
[project.entry-points."sudoo.frameworks"]
odoo = "sudoo.frameworks.odoo:OdooFramework"
```

It is created once, with the panel's settings, through `plugins.load` and `plugin_guard.load_safely` like every other
[plugin](PLUGINS.md). The rest of the panel asks the facade:

| Call | Answer |
| :--- | :--- |
| `frameworks.of(name)` | the framework of an instance |
| `frameworks.named(id)` | the framework with that id |
| `frameworks.id_of(env)` | the id an instance's `.env` names (`odoo` when it names none) |
| `frameworks.installed()` | the ids of the installed frameworks, the default first |

Engines are loaded the same way, from the entry points `pyproject.toml` already declares for them.

**What differs from other plugins:**

* **No fallback.** When a mailer fails, another mailer can take over. When an instance's framework or engine cannot be
  loaded, no other one can run it: the call fails with an error that names it, and nothing is started or removed.
* **First-party only, for now.** Only an entry point of the panel's own Python environment is used. A plugin from the
  marketplace that declares `sudoo.frameworks` or `sudoo.engines` is ignored: such a plugin would run every command of
  every instance. Opening the group to others, through the plugin SDK, is a later decision, taken once a second
  framework has proven the interface.

**Odoo stays in the panel's package** (`src/sudoo/frameworks/odoo/`), as the Docker engine does. It begins as a thin
manifest that points at today's modules; each phase moves one group of code behind it.

---

## 5. The hook groups

A framework implements the groups it supports. A group is an object with a small typed interface; a group a framework
leaves out is one whose [capabilities](#6-capabilities) it does not list.

| Group | What it covers | Odoo | Frappe |
| :--- | :--- | :--- | :--- |
| `manifest` | id, display name (what people choose: ERPNext, whose id is `frappe`; `name_with` says what an instance with other apps is called), editions, services, capabilities; the versions offered, and an instance's version and edition | 16.0 and later, Community and Enterprise | `version-15`, `version-16` |
| `layout` | the service set, configuration files, the `.env` keys it owns, its project, container, network and volume names | `odoo` and `db`, `odoo.conf` | web, socketio, workers, scheduler, Redis, MariaDB |
| `lifecycle` | first installation, start, readiness, stop, delete | `odoo -i base` | `bench new-site` |
| `build` | the source layout, what a push changed, build steps, tests, what can be installed | `__manifest__.py`, `--test-enable` | `apps.txt`, `bench build` |
| `update` | applying new code, detecting that an upgrade is needed, seamless readiness checks, newer images | `-u`, the stored-field check | `bench migrate` |
| `data` | writing, reading and checking a backup, restoring, neutralising a copy, importing | Odoo's own zip | `bench backup --with-files` |
| `access` | administrator sign-in, signing in as a user, Shell targets, the database console | `odoo shell`, `psql` | `bench console`, `mariadb` |
| `observe` | logs, failure rules, health probes, profiler, realtime paths and the session cookie for the gateway | `/websocket`, `session_id` | `/socket.io`, `sid` |
| `resources` | the sizing knobs, their defaults for each stage and how they map to services | workers, cron threads, `limit_*` | gunicorn and queue workers |
| `settings` | the settings it owns | [section 9](#9-settings-who-owns-what) | `FRAPPE_*` |
| `ui` | the tabs, settings sections, cards and words it provides | Upgrade tab, module picker, Odoo.sh pages | its own |

**The service set.** `layout` returns plain data, never Compose or Kubernetes documents:

| Field of a service | Meaning |
| :--- | :--- |
| `name` | the service (`odoo`, `db`) |
| `role` | `web` (what visitors reach, exactly one), `database`, `worker` or `support` |
| `image` | the image, by name and tag; the engine pins the digest |
| `command`, `environment` | as the container gets them |
| `ports` | the ports it listens on, each with the `.env` key that holds its published port |
| `mounts` | its data volumes, and folders and files of the instance mounted read-only; one with a secret `must_exist` |
| `capabilities` | what it needs beyond an unprivileged process (Linux capabilities); every other one is dropped |
| `health` | the command that says it is ready |
| `after` | the services it waits for: until they are healthy when they have a `health`, until they have ended well when they run `once` |
| `once` | it does its work and ends, as preparing the configuration does |
| `limits`, `stop_seconds`, `stop_signal` | its memory and processor limits, and how it is stopped |

Hardening stays with the engine: read-only system files, no new privileges, dropped capabilities, ports on
`127.0.0.1` only. A framework can ask for the few Linux capabilities above, which the panel checks against a fixed
list, and for nothing else.

**Rules for hooks.**

* A hook gets the job, the instance's name and an engine; it never runs `docker` or calls the cluster itself.
* Commands are argument lists, never shell text built from values.
* Job and step titles come from the framework. Odoo's keep their exact words.
* Generic code never branches on a framework's id. It asks for a capability or calls a hook.

---

## 6. Capabilities

A capability is a name in the framework's manifest. The panel offers only what is listed: the web app hides the rest,
and the API answers 404 with a problem document that says the framework does not support it.

The endpoints of an instance (`/instances/<name>/...`) were written for Odoo. For any other framework only those listed
in `web/framework_gate.py` answer; one joins the list once it works without knowing the application. Not there yet:
resources (reading them answers only the right-size advice, which says there is none), access rules.

Logs: `Manifest.logs` names the services whose output people may read, and each is a log of its own (`web.log`). Their
lines have several forms (`instances/log_lines.py`); a line's time is the one the engine gave it, and the values of
parameters that open something (`key`, `token`, `password`...) are masked in addresses.

Shells: `Framework.shells` names what can be opened (a terminal, the application's console, its database), where and as
whom. The rules, tickets, limits and recordings are the panel's (`webshell/policy.py`), and none of them runs as root.
`Shell.database_help` holds the terminal's commands that are listed only to people who may open the database. A terminal
reaches the application's data in any case ([Security](SECURITY.md#what-a-shell-does-not-protect-against)).

| Capability | What it turns on |
| :--- | :--- |
| `editions` | more than one edition (Community, Enterprise) |
| `enterprise_sources` | the add-on source plugins for a licensed edition |
| `modules` | choosing, installing and upgrading modules one by one |
| `tests` | running the repository's tests in a build |
| `upgrades` | moving a database to a newer major version, with a rehearsal |
| `seamless_relay` | code-only updates without a restart (the engine must support it too) |
| `staging_neutralise` | staging instances on a harmless copy of production |
| `python_requirements` | installing the repository's `requirements.txt` |
| `starter_data` | starter templates for a new database |
| `import` | bringing data made elsewhere into an instance |
| `connect_as` | signing in as a chosen user |
| `profiler` | recording a performance profile |
| `mail_catcher` | sending the e-mail of non-production instances to the mail catcher |
| `odoosh_tools` | the Odoo.sh comparison and move |
| `push_updates` | updates after a push for an instance whose code is several apps in one image ([below](#7-the-engine-after-the-change), New code after a push; the switch is still closed) |
| `repository_app` | a project whose repository is one app: its branches run as instances, each with the other apps the project chooses ([ERPNext projects with branches](ERPNEXT_BRANCHES.md)) |

Creating, starting, stopping, backing up, restoring, updating and deleting are not capabilities: every framework has
them.

A capability of the framework and a feature of the engine are both needed where both matter: a seamless update runs
only when the framework lists `seamless_relay` **and** the engine's `supports_seamless` is true.

---

## 7. The engine after the change

The engine receives the service set and speaks of services by name. No method names an application.

| Today | After | Note |
| :--- | :--- | :--- |
| `prepare_images(job, version)` | `prepare_images(job, images)` | the framework says which images |
| `apply(job, name)` | `apply(job, name, services)` | the service set replaces the fixed rendering |
| `odoo_cmd(name, *args)` | `run_cmd(name, service, *args)` | a one-off container of a service |
| `filestore_cmd(name, script, *args)` | `run_cmd(..., entrypoint=, user=, capabilities=)` | the framework writes the script |
| `logs_cmd(name, ...)` | `logs_cmd(name, service, ...)` | |
| `odoo_host(env)` | `host(env, service)` | |
| `candidate_odoo_cmd(name, *args)` | `candidate_run_cmd(name, service, *args)` | |
| `candidate_exec_cmd`, `candidate_logs_cmd` | the same, with a service | |
| `SERVICES` | gone | the framework's manifest lists them |
| `Observation.running`, `db_running` | `Observation.services` | which of its services run |

`up`, `stop`, `restart`, `remove`, `exec_cmd` and `copy_out_cmd` take service names already and stay as they are.

All of these are done, and `apply` keeps its form: the images are pinned inside it, and the service set needs the pinned
ones, so it asks the instance's framework (`Framework.services(name, values)`) instead of being given the set. The set
is data (`Service`, `Mount`, `Port`, `Network` in `frameworks/base.py`); `engines/compose.py` turns it into the Compose
file and adds what no framework can ask for or leave out: no privileges, dropped capabilities, read-only system files,
a process limit, rotated logs and `127.0.0.1`. The images come from
`Framework.images(version)`, the application's own first. The first service of a manifest is the one visitors reach, and
the monitor shows an instance as running when that one runs.

For Odoo on Docker, every command the new methods build must be **the same argument list** as before, and the Compose
file the same text: a different text changes the configuration hash, which would recreate running containers.
`tests/test_engine_golden.py` compares them with golden files made with release 3.11.5.

**What a framework says about its containers, and what checks it.** `instances/integrity.py` pins the images, writes the
Compose file and keeps the record of what was applied for any framework:

| In the framework | Meaning |
| :--- | :--- |
| `inputs`, `late_inputs` | the `.env` keys that shape the containers; they come from the record once there is one |
| `services(name, values)` | what the instance runs now, from those values and the current settings |
| `rules` | the most each service may ever be given: its image's key, capabilities, whether it is published, the one command it may have. A constant, written apart from `services`, so a mistake in one is refused by the other |
| `folder_allowed` | a folder of the server outside the instance's own that may be mounted (Odoo: Enterprise add-ons) |
| `health_signals` | which signals of the project health score an instance can have; the others are left out of the score, what to fix, the history and the API |
| `config_file`, `owner_input` | the configuration file that is protected and put back, and the input with its owner |
| `prepare_inputs`, `complete_inputs`, `applied`, `earlier_image` | what the framework reserves, fills in, notes, and knows about instances older than the records |

`compose.check` compares the finished document with the rules before it is written, and with a ceiling of its own: no
rule can allow a capability that reaches beyond the container. The checks that follow use the record alone, so they go on
when a framework cannot be loaded. The record keeps its keys, and one written by an earlier release is read as it is.

The default framework has such a mark too (`COPYING`, in the .env only): it keeps an Odoo instance off while it holds
another instance's data that is not neutralised and masked yet, and changes no container. What follows is about the
frameworks with a safe copy.

**A safe copy of production** (`frameworks/copies.py`, `Framework.safe_copy`) is a new instance with production's data
and code. From before the data is there until everything was checked, its .env and the panel's record have a mark
(`copying_key`). With the mark the instance has no network with a way out, and nothing but the services that hold the
data (`data_services`) runs: the panel refuses to start, update or back it up, also after it was restarted itself. The
steps of a restore run in containers of their own. What reaches out is switched off in the database, before any code of
the application sees the data, and is counted again at the end. A failure removes the copy. `COPY_OF` in its .env stays:
a framework gives such an instance no way out in any stage but production. When the panel starts, running copies whose
network is still open are started again on a closed one (`built_code.close_copies`). A backup of production is never
restored into another instance. Refreshing a copy (`built_code.refresh`) sets the mark first, removes the data of the
copy and goes through the same steps; its code becomes production's. A failure leaves it off, with the mark. A state
kept from before a change of code this way is put back together with the code it was made with (STATE `code_then`).

**Data from elsewhere** (`frameworks/importing.py`, `instances/site_import.py`): a framework that sets `import_files` takes
the files of its application's own backup. `import_part` tells them by their names, `import_missing` looks at them quickly
while somebody waits, and `incoming` checks all of them and writes them anew, with a `SafeCopy` that says how they get in.
The instance gets the mark of a copy while its data is replaced (`IMPORTED` in `copying_key`), and `put_back` is how its own backup returns.
Data may be of an older version, so `SafeCopy.settle` switches off what it can before the application migrates it, and
`clean` does the rest. Odoo's import (`instances/imports.py`) is its own; both share the uploads.

**Building an image** (`engines/docker_build.py`) runs code of the apps, so the build is shut in
(`engines/build_network.py`). Its network is internal and the server has no address on it. The only other thing there is
the exit (`engines/build_exit.py`), a proxy that connects to public addresses it checked. The exit is on that network
for one build, and answers nowhere else. The panel holds its standard input open, so it ends with the panel, however
that stops. Before each build the panel checks the builder's networks and routes and asks the exit for a local address;
when that is not refused, nothing is built. `FRAPPE_BUILD_NETWORK` turns this off.

**New code after a push** (`instances/app_updates.py`). An instance whose code is a folder follows one branch of one
repository. One whose code is a set of apps follows a branch for each app its framework names (`Framework.followed`):
for Frappe those on a branch of a repository the panel has its own access to (`FRAPPE_FOLLOW_DEFAULT`), never Frappe or
ERPNext. People can choose otherwise for each app on a branch (`Framework.choose_followed`; `follow` in the API).
**The switch is closed** (`app_updates.OPEN`): nothing starts for any such instance, whatever its `.env` says,
and the API refuses to turn it on. The change that opens it comes after a real build and a real push were tried.

* Messages of the GitHub App, the shared webhook and Instant updates ask for an update of each instance that follows
  the pushed app and branch. The regular check reads the same branches, each repository once in a round, and asks
  `Framework.pushed_target` which code an update would bring; nothing is downloaded for that.
* From there on it is the path every push takes: the wait for more pushes (`PUSH_SETTLE_SECONDS`), one update however
  many came, a newer push that replaces an update which has changed nothing yet, the deploy queue. The update takes the
  newest code of all followed apps (`Framework.pushed_code`).
* The deploy window of the instance's stage applies, else the project's, and a lock of the project. A person's
  **Get latest code** is not held back by a window: there is no branch where **Apply now** could be chosen instead.
* Production is never updated by itself, nor an unfinished copy. This is asked again when an update leaves the queue and
  when its job starts.
* Too little memory or disk for the build (`Framework.update_problem`): the update waits with the reason, and fails with
  it after `FRAPPE_BUILD_WAIT_HOURS`. Only time without room counts. When another build took the room between the look and
  the build, the job ends without a failure and its pushes wait again.
* Several instances that need the same image build it once: each looks again when its turn to build comes.
* What failed is kept with the code it was (`update_retries.py`). The same code is not tried again by itself, except
  after a failed download or backup, with the pauses and limits every instance has.
* Nobody is told whose repository was pushed, and who pushed gets no e-mail: an app can be another project's. Those who
  see the project of the instance find a failure in the bell, once for the same code.
* The web app shows the choices once `settings.auto_update_possible` is true, so opening `OPEN` is all that is left to do.

**On Kubernetes** the engine asks `Framework.cluster_layout()`: the workload of each service, the objects to apply and the
Job that one-off commands run in (`engines/kubernetes/layout.py`; Odoo's are in `frameworks/odoo/kubernetes.py`). These are
Kubernetes objects and not made from the service set, an exception to [section 5](#5-the-hook-groups): the engine is a
beta, Odoo alone runs there, and its probes, secrets and volumes differ from the Docker ones. A second framework on
Kubernetes is the moment to look at one description for both. A framework without a layout is refused there.

---

## 8. Naming and migration rules

1. **Nothing that exists is renamed.** No instance, Compose project, container, service, network, volume, file, `.env`
   key, vault label, integrity record, storage collection or backup file. A renamed project or service would recreate
   containers, and a renamed label would make a stored secret unreadable.
2. **No instance is rewritten to migrate it.** `FRAMEWORK` is read as `odoo` when it is absent. An Odoo instance gets
   no `FRAMEWORK` key, not even a new one; the key is written only for another framework. The same rule already holds
   for `ENGINE`.
3. **The Odoo framework keeps every name it uses:** the Compose project `odoo-<name>`, the services `odoo` and `db`, the
   volumes `odoo-data` and `db-data`, `config/odoo.conf`, `ODOO_VERSION`, `ODOO_PORT`, `DB_*`, `ODOO_ADMIN_*`.
4. **A new framework chooses its own names.** Generic code asks the framework for a name and never builds one.
   Until `layout` names the project (phase 4), `store.project` builds it for every framework.
   The prefix `odoo-` belongs to Odoo, so another framework's project can never be taken for an Odoo instance.
5. **Instance names stay unique across frameworks**, because the folder `instances/<name>/`, the public address and
   the backups use the name alone.
6. **Shared `.env` keys** mean the same for every framework: `GATEWAY_PORT`, `STAGE`, `PROJECT`, `GIT_BRANCH`,
   `SOURCE`, `AUTO_*`, `DELETE_AFTER_DAYS`, `CREATED_AT`, `CREATED_BY`, `OWNER`, `INSTANCE_ID`, `ENGINE`, `FRAMEWORK`.
   The administrator's login and password are under `ODOO_ADMIN_LOGIN` and `ODOO_ADMIN_PASSWORD_SEALED` for every
   framework. Every other key belongs to the framework. A key that ends in `_PORT` is a reserved port, whoever owns it.
7. **An instance never changes framework.** `FRAMEWORK` is written once, when the instance is created.
8. **Projects** gain `framework` (absent: `odoo`). `odoo_version` and `edition` stay, and are read through the
   framework.
9. **Backups** of Odoo keep their format and file names. A backup records its framework in its manifest (absent:
   `odoo`), and is only offered to instances of the same framework.
10. **Going back to an older release.** A panel from before the `FRAMEWORK` key takes every instance for Odoo, so it
    must not be used again while the server has instances of another framework.

---

## 9. Settings: who owns what

* **No setting is renamed.** Every `.env` and every value saved on the Settings page keeps working.
* **Every setting gets an owner:** `panel`, an engine's id or a framework's id. The owner is metadata on the field in
  `config.py`, so there is one list and not two. A field without an owner belongs to `panel`.
* **The name does not decide the owner.** `ODOO_ROOT` is the panel's data folder and belongs to `panel`;
  `SEAMLESS_SCHEMA_CHECK` does not mention Odoo and belongs to it.
* A test fails when a setting that belongs to a framework is read by generic code.
* The Settings page and [Configuration](CONFIGURATION.md) group settings by owner. For a panel with Odoo only, the page
  looks as it does today.
* A new framework's settings start with its own prefix (`FRAPPE_*`).

---

## 10. The API and the web app

**API.** New fields are added next to the old ones:

| New | Beside | |
| :--- | :--- | :--- |
| `runtime: {framework, version, edition, database}` on an instance | `odoo: {version, edition, database}` | both filled for Odoo |
| `capabilities: [...]` on an instance | | from its framework |
| `GET /api/v1/frameworks` | `/versions`, `/odoo-apps` | the installed frameworks, their versions and capabilities |

The old fields are marked deprecated in [Panel API](PANEL_API.md) and stay for at least **two minor versions** after the
first release with a second framework. For an instance of another framework, `odoo` is `null`.

**Web app.** Each framework registers its tabs, settings sections, cards and pickers in `web/src/frameworks/<id>/`, and
generic pages show what the instance's capabilities allow. Generic sentences take the framework's display name;
sentences that are only true for Odoo stay in the Odoo framework's language files, in English and Arabic.

The baselines of the Instance page and the Settings page do not change in any phase. A change that alters one has
changed what people see, and is wrong.

---

## 11. Phases

Each phase is one or a few small changes, and each leaves every test and baseline green.

| # | Phase | Result |
| :--- | :--- | :--- |
| 0 | Design | this document |
| 1 | Registry | `frameworks.of`, the `FRAMEWORK` key, engines from their entry points; no change in behaviour |
| 2 | Sample framework | a framework used only in tests, an in-process engine, and tests that name what is still coupled |
| 3 | Engine | the interface of [section 7](#7-the-engine-after-the-change) |
| 4 | `layout`, `lifecycle` | create, start and delete through the framework |
| 5 | `data` | backups, restores, staging copies, imports |
| 6 | `build`, `update` | builds, tests, module upgrades, seamless checks |
| 7 | `access`, `observe` | Shell, connect-as, logs, gateway paths, profiler, probes |
| 8 | `resources`, `settings` | sizing knobs and setting owners |
| 9 | Projects | the `framework` of a project; Odoo.sh tools behind their capability |
| 10 | API | `runtime`, `capabilities`, `GET /frameworks` |
| 11 | Web app | the framework registry and the wording |
| 12 | Documentation | the guides by framework |
| 13 | Hardening | a full check on real instances, then a minor release |

**Later, not planned here:** frameworks from other authors, and a generic framework for any Compose file.

### The branch for this work

The phases are built on the long-lived branch `feature/erpnext`, so that `main` stays free for the panel's normal work.

* **Small pull requests target `feature/erpnext`**, one phase or a part of one each.
* **`main` is merged into the branch often**, at least after each release and before each new phase. The branch is never
  rebased or force-pushed. After such a merge the word count of [section 12](#12-how-the-coupling-is-measured) may
  rise, because new work on `main` speaks of Odoo: move those words behind the framework, or raise that module's
  recorded number in the merge itself, where a reviewer sees it.
* **The checks run locally.** The workflows may not run for pull requests into this branch, so each pull request
  states the results of pre-commit, the full pytest suite and, when web files changed, `npm run check`.
* **It goes into `main` only when existing Odoo instances are shown to be unaffected:** the same containers, still
  running since the same moment, after the panel is replaced; the same Compose files and `.env` files; and unchanged
  visual baselines.

---

## 12. How the coupling is measured

* **The sample framework** (`tests/`) runs one web service with no database, no modules and no editions. Creating,
  starting, backing up, restoring, updating and deleting it must work through the same operations as Odoo. A test that
  cannot pass yet is marked as an expected failure with its reason and the phase that removes it; it is strict, so
  the phase that fixes it has to remove the mark.
* **The word count.** A test counts Odoo's words in every module of `src/sudoo/` that is not Odoo's own and compares
  each with a recorded number. A higher number fails. When a change lowers one, the record is lowered with it, so the
  total only goes down.

The work is done when the sample framework passes every lifecycle test and the count for the generic code paths is
zero, apart from a short list of names that rule 1 of [section 8](#8-naming-and-migration-rules) keeps.
