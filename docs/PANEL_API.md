# Panel API

**Audience:** developers connecting other systems to the panel: CI pipelines, chat bots, scripts, dashboards.
**Covers:** API tokens, how to sign a request, every endpoint and the permission it needs, settings, live events,
and a ready-to-use client.

This is the API of the **panel** (create, change, restart, delete instances). To talk to the **Odoo** inside an
instance, see [API and webhooks](API.md).

**Command line:** the `sudoo` command uses this API from a terminal or a CI job. Install it from PyPI with
`pipx install sudoo-cli` (or `pip install sudoo-cli`; [sudoo-cli on PyPI](https://pypi.org/project/sudoo-cli/)), and see
the [command line guide](https://docs.sudoo.sh/cli).

It is the panel's only API: the panel's own web app uses it too (the internal API of earlier versions is removed).
Two kinds of callers are accepted, with the same checks:

| Caller | Authentication |
| :--- | :--- |
| Another system (CI, bot, script) | An API token and a signature on every request ([1](#1-getting-a-token), [2](#2-signing-a-request)) |
| The panel's web app in a browser | The session cookie set by `POST /api/v1/session`, plus `X-CSRF-Token` on every change |

Every endpoint needs a **permission** (for example `instances.create`). A person's role gives a set of permissions
([Security: roles](SECURITY.md#9-roles-and-the-audit-log)); an API token acts as a role: a `write` token as an
**Administrator**, a `read` token as a **Viewer**, an `instances` token as a **Connected app**
([the instances scope](#the-instances-scope)).

---

## Contents

1. [Getting a token](#1-getting-a-token)
2. [Signing a request](#2-signing-a-request)
3. [Endpoints](#3-endpoints)
4. [Examples](#4-examples)
5. [Errors](#5-errors)
6. [Security notes](#6-security-notes)
7. [Settings](#7-settings)
8. [Live events](#8-live-events)
9. [Metrics](#9-metrics)
10. [Signing in from a web app](#10-signing-in-from-a-web-app)
11. [Limits](#11-limits)
12. [Web shell](#12-web-shell)
13. [Code profiler](#13-code-profiler)
14. [Client portal](#14-client-portal)
15. [Maintenance windows](#15-maintenance-windows)
16. [Selling](#16-selling)
17. [Recovery, cutover, ownership and mail checks](#17-recovery-cutover-ownership-and-mail-checks)

---

## 1. Getting a token

Someone with the permission `tokens.manage` (super admins and administrators) creates tokens in the panel:
**API tokens** in the sidebar, then **Create token**, with a name saying what will use it and a scope:

| Scope | Acts as | Allows |
| :--- | :--- | :--- |
| `read` | Viewer | Read instances, their figures, activity and logs, jobs and versions. Every change is refused with 403. |
| `instances` | Connected app | For connected apps such as the Odoo module: list, create, start, pause, restart, back up, extend and delete instances; nothing else ([below](#the-instances-scope)). |
| `developer` | Developer (API) | For developers' tools and CI: list and read projects, branches and instances, their logs, jobs and caught e-mails; start, pause, restart, get latest code, update submodules; create and delete development instances. Never settings, accounts, teams, access, stages, production, restores, domains, off-site copies or shells ([below](#the-developer-scope)). |
| `write` | Administrator | Everything an Administrator may do: create, change, run actions on and delete instances, read Odoo passwords, manage accounts, tokens, backups and deploy keys. Not the panel's settings. |
| `orders.write` | Store (orders) | For the store, through the hub: `POST /orders` only, with an `Idempotency-Key` ([Selling](#16-selling)). Everything else is refused with 403. |
| `support.ask` | AI support (ask and read) | `POST /support/tickets`, cancelling and reading tickets (AI support): the rights of the token's owner limited to `support.ask` and `support.read`; it reads only the tickets it asked. Everything else is refused with 403. |
| `support.read` | AI support (read only) | Reads tickets, their timeline and report; asks and cancels nothing. Everything else is refused with 403. |

The panel shows two values **once**: the **token** (`sudoo_...`) and the **signing secret**. Store both where the other
system keeps secrets. A token can be revoked at any time on the same page; it stops working at once.

A token belongs to the account that created it: it never does more than that account's role allows, and that
account's teams, project access and locked branches apply to it ([Projects](#projects)). A token made on the command
line (below) belongs to no account: it keeps its scope's role but does not see restricted projects or branches and
cannot act on locked branches.

On the server, a token can also be created from the command line:

```bash
docker exec sudoo-panel sudoo.sh create-token "CI pipeline" write
```

### The instances scope

An `instances` token is the least a connected app (such as the [Sudoo.sh apps for Odoo](https://apps.odoo.com/apps/modules/browse?author=Sudoo.sh),
source at [Sudoo-sh/sudoo-odoo](https://github.com/Sudoo-sh/sudoo-odoo)) needs. It acts as the role
**Connected app**, which only a token can have, with the permissions `instances.view`, `instances.create`,
`instances.update`, `instances.operate` and `instances.delete`, and it may call these endpoints and nothing else:

| Call | What it may do |
| :--- | :--- |
| `GET /versions` | The Odoo versions |
| `GET /instances`, `GET /instances/<name>` | List and read instances |
| `GET /instance-quota` | How many instances it may still create, and the running figures: `running` (in all, production included), `running_production`, `max_running` (`MAX_RUNNING_INSTANCES`), `running_own` (the non-production instances the caller created that run or start) and `max_running_own` (`null` when off) |
| `POST /instances` | Create an instance; `from_backup` is refused with 403 |
| `GET /capacity-queue` | `instances.view` | | 200, the waiting requests (`id`, `kind` create or start, `instance`, `user`, `position`, `status`): your own, all with `capacity.manage` |
| `GET /capacity-queue/<id>` | `instances.view` | | 200, one waiting request; 404 once it started or was cancelled (or is not yours) |
| `DELETE /capacity-queue/<id>` | `instances.view` | | 204; your own request, or any with `capacity.manage`; 404 otherwise |
| `POST /capacity-queue/<id>/front` | `capacity.manage` | | 200, the request first in line |
| `POST /instances/<name>/actions/<action>` | Only `start`, `pause`, `restart` and `backup`; every other action (`update`, `upgrade`, `switch-branch`, `restore`, `rollback`, `repair`, ...) is refused with 403 |
| `PATCH /instances/<name>` | Only `delete_after_days`, and only to make the lifetime end later (not `0`, "keep", unless the instance is kept already); anything else is refused with 403. It is also limited like a person without `instances.extend_unlimited` (see below) |
| `DELETE /instances/<name>` | Delete an instance after a backup; `without_backup` is refused with 403 |
| `GET /jobs/<id>` | Follow a job it started |

Every other call is refused with 403 and written to the audit log, among them Odoo passwords
(`/instances/<name>/credentials`), logs, restores, backups, GitHub, accounts, tokens, settings, plugins, metrics and
the [live event stream](#8-live-events) (follow jobs with `GET /jobs/<id>` instead).

### The developer scope

A `developer` token is for developers' own tools and CI. It acts as the role **Developer (API)**, which only a token
can have, with the permissions `instances.view`, `instances.logs`, `instances.update`, `instances.operate` (for
pausing only), `instances.create` and `instances.delete` (development instances only) and `caught_mail.view`. As every
token, it never does more than the account that created it: its rights are the scope's ∩ that account's role, and
that account's teams, project access and locked branches apply (a project or branch hidden from the account is
hidden from the token, 404). It may call these endpoints and nothing else:

| Call | What it may do |
| :--- | :--- |
| `GET /versions` | The Odoo versions |
| `GET /projects`, `GET /projects/<id>` | List and read the projects it may see, with their branches |
| `GET /instances`, `GET /instances/<name>`, `GET /instances/<name>/resources` | List and read instances |
| `GET /instances/<name>/logs` | Odoo's log |
| `GET /instances/<name>/logs/files`, `.../logs/entries`, `.../logs/stream`, `.../logs/download` | Odoo's logs: which there are, reading them in pages, following one, downloading one |
| `GET /instances/<name>/mail...` | Caught e-mails (reading only) |
| `GET /jobs`, `GET /jobs/<id>` | Jobs: their steps, progress and why they failed |
| `GET /instance-quota`, `GET /instance-plan` | How many it may still create, and the name a new one would get |
| `GET /repositories/modules`, `GET /odoo-apps` | The modules a new instance may get ([Choosing the modules](#choosing-the-modules)) |
| `GET /events` | The [live event stream](#8-live-events) |
| `POST /instances` | Create a **development** instance; another `stage` or `from_backup` is refused with 403 |
| `POST /projects/<id>/branches/<branch>/instances` | Create an instance of a **development** branch; staging and production branches are refused with 403 |
| `POST /instances/<name>/actions/<action>` | Only `start`, `pause`, `restart`, `update` and `update-submodules`; every other action (`backup`, `upgrade`, `switch-branch`, `restore`, `rollback`, `repair`, `update-images`, submodules added or removed, ...) is refused with 403 |
| `DELETE /instances/<name>` | Delete a **development** instance after a backup; staging and production are refused with 403 |

Every other call is refused with 403 and written to the audit log: changing an instance (`PATCH`, its settings,
lifetime or stage), resources, Odoo passwords, settings, accounts, tokens, teams, project settings, access, locks and
branch stages, backups, restores, custom domains, off-site copies, shells, the audit log and plugins.

---

## 2. Signing a request

Every request carries four headers, and a fifth when it is made on someone's behalf:

| Header | Value |
| :--- | :--- |
| `Authorization` | `Bearer <token>` |
| `X-Sudoo-Timestamp` | the current time, Unix seconds, for example `1794430123` |
| `X-Sudoo-Nonce` | 16 to 64 random letters, digits, `-` or `_`; new for every request |
| `X-Sudoo-Signature` | `sha256=` and the hex HMAC-SHA256 of the text below, with the signing secret as the key |
| `X-Sudoo-Acting-For` | optional: the person in the calling system on whose behalf the call is made, 1 to 120 letters, digits, `.`, `_`, `@`, `+` or `-` ([below](#acting-for-someone)) |

The signed text is five lines joined with `\n` (no newline at the end), and six with `X-Sudoo-Acting-For`:

```
<X-Sudoo-Timestamp>
<X-Sudoo-Nonce>
<METHOD in capitals>
<path, with ?query if there is one>
<hex SHA-256 of the exact request body; of an empty body when there is none>
<X-Sudoo-Acting-For, exactly as sent; only when the header is sent>
```

For example, `GET /api/v1/instances` at `1794430123` with nonce `p4Xq9mW2...`:

```
1794430123
p4Xq9mW2...
GET
/api/v1/instances
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855
```

Requests with a body send it as JSON (`Content-Type: application/json`) and sign the exact bytes sent.

### Acting for someone

A connected app used by many people (the Odoo module, a chat bot) can say who asked for a call with
`X-Sudoo-Acting-For`, for example `X-Sudoo-Acting-For: sara@example.com`. The value is signed as the sixth line, so
it cannot be added, removed or changed on the way: a request whose signature does not cover it exactly is refused
with 401. A value that is empty, longer than 120 characters or has other characters is refused with 400.

The call is then made as `api:<token name> for <person>` instead of `api:<token name>`:

* in the audit log;
* as `created_by` of the instances it creates;
* in the [instance limits](#11-limits): `MAX_INSTANCES_PER_USER` and `CREATE_COOLDOWN_MINUTES` count per person,
  `MAX_INSTANCES` for the whole server still applies. Requests per minute are still counted per token.

The panel trusts the token holder to name the person truthfully: the header records who asked, it gives no rights
of its own. Without the header, nothing changes: the five-line text, and the caller is `api:<token name>`.

```
POST /api/v1/instances  (token "Odoo module", X-Sudoo-Acting-For: sara@example.com)
1794430123
p4Xq9mW2...
POST
/api/v1/instances
<hex SHA-256 of the body>
sara@example.com
  -> 202; the instance's created_by is "api:Odoo module for sara@example.com"
```

What each part protects against:

| Part | Stops |
| :--- | :--- |
| Token | Unknown callers. Revoking it ends access at once. |
| Signature over method, path and body | A request being changed on the way, and anyone who only has the token (from a log, a proxy, a screenshot) |
| Timestamp (within 5 minutes) | Old requests being sent again later |
| Nonce (each one accepted once) | The same request being sent twice within those 5 minutes |
| Acting-for line (when sent) | Someone adding, removing or changing the person a call is made for |

---

## 3. Endpoints

All paths start with `/api/v1`, and every answer follows the same conventions:

| Convention | Detail |
| :--- | :--- |
| Success | `{"data": <resource or list>}`, and `"meta"` for lists |
| Background work | **202 Accepted**, the job in `data`, and a `Location` header pointing to it (`/api/v1/jobs/<id>`) |
| Sent twice | The same `POST /instances` or instance action, by the same caller with the same body, sent again while its job waits or runs answers with **that** job (202, the same id), whichever worker process gets it: a retry, a second tab or a double click never starts the work twice. Change the body (a backup's `comment`) to start another one. Inviting an address that was invited less than a minute ago answers with that invitation (200, `meta.existing`) |
| Errors | [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457) problem details, `Content-Type: application/problem+json` (see [Errors](#5-errors)) |
| Times | ISO 8601 in UTC: `2026-11-12T08:30:00Z` |
| Request id | Every answer has `X-Request-ID`; send your own (8 to 64 letters, digits, `-`, `_`, `.`) to find a call in both logs |
| Links | Each resource has `links.self`, the path to read it again |
| Secrets | Never in a resource: no Odoo passwords, no master password, no ports. They are only in `GET /instances/<name>/credentials` (permission `instances.credentials`) while `PROTECT_INSTANCE_CREDENTIALS` is off, and in `POST /instances/<name>/admin-password/reveal` and `.../master-password/reveal` (see below) |

The **Permission** column names what the caller needs. Without it the answer is 403, and `detail` says what the
role is missing. "public" means no sign-in; "signed in" means any account or token.

### Instances, jobs and versions

| Method and path | Permission | Body | Answer |
| :--- | :--- | :--- | :--- |
| `GET /instances?limit=100&offset=0` | `instances.view` | | 200, a list of instances (those being created too, status `creating`); `meta`: `total`, `count`, `limit` (1 to 500), `offset` |
| `GET /deleted-instances` | `instances.view` | | 200, the instances deleted in the last `DELETED_HISTORY_DAYS` days, latest first: `name`, `project` (`id`, `name`, or `null`), `branch`, `stage`, `created_at`, `deleted_at`, `deleted_by` (`null` when its lifetime ended) and `expired`. Those of a project the caller may not see are left out |
| `GET /instances/<name>` | `instances.view` | | 200, the instance with `disk`, `recent_commits`, `submodules`, `backups`, `restorable_backup`, `newer_odoo_image` (a newer copy of its Odoo image is on this server: `update-images` moves it there) and `recent_jobs` ([below](#instances-jobs-and-actions-in-detail)); also while it is being created (status `creating`). For callers with `instances.shell` or `instances.credentials` in it, `containers`: `odoo` and `db` (container names), `db_user` and `host` (PUBLIC_HOST, or `null`), for the SSH and psql commands of a project's branch; never a password |
| `GET /instances/<name>/credentials` | `instances.credentials` | | 200, Odoo `login`, `admin_password`, `master_password`, `ports`, `admin_password_state` (`legacy`, `sealed`, `pending`, `uncertain`) and `secrets_read_by` (`get` or `post`); written to the audit log. `admin_password` and `master_password` are `null` for an instance with its own password and, with the setting `PROTECT_INSTANCE_CREDENTIALS` on, for every instance (the two POST routes below read them). A password is never sent in a URL or query string |
| `POST /credential-step-up` | `instances.credentials` | `{"method": "totp" \| "email" \| "recovery", "code", "password"}` | 200, `{"fresh_for_seconds", "expires_at"}`: the older form of `POST /session/confirm`; it opens the same confirmation window (`CONFIRM_WINDOW_MINUTES`). 409 when the account has no second factor, 400 for a wrong password (checked first, before any code is looked at, and counted like a wrong sign-in) or a wrong code. The e-mail code of this step is a separate kind from the sign-in code: neither works for the other, and it is tied to the session that asked, 403 for a token or an account without a password. A person only, never an API token |
| `POST /credential-step-up/passkey/options` | a person with a passkey | `{}` | 200, `{"ceremony", "options"}` for one of the account's passkeys, bound to this session. 409 without a passkey |
| `POST /credential-step-up/passkey` | a person with a passkey | `{"password", "ceremony", "credential"}` | 200, `{"fresh_for_seconds", "expires_at"}`: a fresh passkey check counts as a fresh second-factor check. 400 for a wrong password (checked first), 401 for a refused passkey (counted like a wrong code) |
| `POST /credential-step-up/challenge` | `instances.credentials` | `{"method": "email", "password"}` | 200: sends the code of a factor that is sent, only after the password is right (400 and nothing sent otherwise); one a minute, 5 tries. The app's code needs nothing sent |
| `POST /instances/<name>/admin-password/reveal` | `instances.credentials` | `{"password"}` | 200, `{"login", "admin_password"}` (`Cache-Control: no-store`). The caller's own current password in the body, on every request; an account with a second factor also needs a fresh `POST /credential-step-up` in the same session (403 otherwise). 409 while the password is `pending` or `uncertain`: nothing is shown and nothing is deleted. A person only |
| `POST /instances/<name>/master-password/reveal` | `instances.credentials` | `{"password", "reason", "reference"?}` | 200, `{"master_password"}` (`no-store`). Super admins only (403 otherwise); `reason` is required and is one of `restore`, `incident`, `support-request`, `migration`, `audit`, `security-review` (no free text is accepted or kept); `reference` is an optional ticket number (`4521` or `OPS-4521`). Both go to the audit log. Same password and fresh-check rules as above |
| `POST /instances/<name>/admin-password/rotate` | `instances.credentials` | `{"password"}` | **202**, a job that gives the instance a new generated admin password. Same password and fresh-check rules. A failed or interrupted change leaves the state `uncertain` (the database may hold the old or the new password), keeps both, and is finished by running the change again; no rollback is made |
| `GET /instances/<name>/logs?lines=500` | `instances.logs` | | 200, `{"text"}`: the end of Odoo's log (1 to 5000 lines; left out: `LOG_VIEW_LINES`) |
| `GET /instances/<name>/logs/files` | `instances.logs` | | 200, the logs that can be read, as `{"name", "job", "status", "started_at"}`: `odoo.log` (Odoo's container), then `install.log` and `update.log` when the panel keeps such a run of Odoo (`started_at`: the latest; `job` and `status` always `null`) ([Reading logs](#reading-logs)); `meta.view_lines`: the lines the live view opens with and keeps (`LOG_VIEW_LINES`), `meta.refresh_seconds`: the refresh intervals it offers, the first the default (`LOG_VIEW_REFRESH_SECONDS`). Jobs' technical logs are server logs: they are never listed, streamed or downloaded |
| `GET /instances/<name>/logs/entries?log=odoo.log&limit=500&before=\|after=\|around=&level=&logger=&q=&regex=&since=&until=&tracebacks=` | `instances.logs` | | 200, a page of entries, oldest first: `[{"id", "time", "level", "pid", "database", "logger", "traceback", "text"}]` (`text`: the line and the lines that belong to it, such as its traceback). Without a cursor the last `limit` (1 to 2000); `before` and `after` page from an entry's `id`, `around` gives the entry and about `limit` entries around it. `meta`: `log`, `has_before`, `has_after`, `first`, `last`. Filters below; 400 for a bad value or a pattern that could take very long, **422** when a pattern takes too long on this log ([Reading logs](#reading-logs)) |
| `GET /instances/<name>/logs/stream?log=odoo.log&tail=300&<filters>` | `instances.logs` | | Server-Sent Events: the last `tail` lines (0 to 5000), then new ones as they are written; the filters below keep whole entries. Events `lines` (`{"lines": [...], "ids": [...]}`, `ids` one per line) and `end` (`{"reason": "max_duration"}` after 5 minutes, `"stopped"` when Odoo's container stops, `"slow_pattern"` when the pattern took too long); every event's `id` is where to continue: send it back as `Last-Event-ID` or `?after=`. Only `odoo.log` is followed (400 for another). A caller follows at most 4 logs at once (429) ([Following a log](#following-a-log)) |
| `GET /instances/<name>/logs/download?log=odoo.log&<filters>` | `instances.logs` | | 200, the log as a text file (`text/plain`, attachment): its last `LOG_DOWNLOAD_MAX_LINES` lines, only the entries the filters keep; audit-logged with the filters |
| `GET /instances/<name>/odoo-users` | `instances.credentials` | | 200, the active internal Odoo users: `[{"id", "login", "name"}]` (read again after 30 seconds); 409 when the database is not running |
| `POST /instances/<name>/connect` | `instances.connect` | `{"uid": 7}`; a production instance also `"confirm_stage": "production"`. Or `{"default": true}`: Open Odoo's default user | **201**, `{"url", "expires_at", "login"}`: a link that opens Odoo signed in as that user, once, within 60 seconds ([Connect as](#connect-as)); audit-logged, and so is its use. With active access rules the link goes through the panel's pass first. `"default": true` asks only what the Open Odoo settings say (nothing in development and staging by default; "Confirm it's you" in production: 403 `confirm_required`, with `"methods": ["passkey"]` under `passkey_only`, or 403 `passkey_required` for an account without one); 409 `"code": "default_user_missing"` with `"login"` when that user does not exist or is not an active internal user |
| `GET /projects/<id>/checks` | `instances.view` | | 200, the project's code checks: per check the server's value, the project's own (`own`), `locked`, and per stage the `value` with its `source` and `locked_by`; the project's `custom` checks; `level` (`warning`: they only report); `can_change` |
| `PUT /projects/<id>/checks` | the project's admins (`projects.access`), maintainers too with `CHECKS_FOR_MAINTAINERS` | `{"own"?: {check: "on" \| "off" \| null}, "stages"?: {stage: {check: ...}}, "custom"?: [{"name", "command", "minutes"?}]}` | 200, the same. A check locked by `CHECKS_LOCKED` cannot be switched off (400). Audit-logged |
| `GET /projects/<id>/builds/<build>/checks` | `instances.view` in the branch | | 200, `{"build", "status" (running, done, none), "summary", "results": [{"id", "name", "kind", "status", "seconds", "summary", "output", "cut"}]}`; `output` is empty without `instances.logs` there |
| `GET /instances/<name>/open-odoo` | `instances.connect` | | 200, what Open Odoo does here: `{"default_user", "default_user_source", "stage", "confirmation", "confirmation_source"}` |
| `GET /projects/<id>/open-odoo` | `instances.view` | | 200, the Open Odoo settings of the project: the server's values, the project's own (`own`), what applies with its `source`, the bound a lock sets (`floor`, `locked_by`), `can_change`, `can_change_production` |
| `PUT /projects/<id>/open-odoo` | `projects.manage` | `{"default_user"?, "production_confirmation"?, "production_confirmation_locked"?}` (null or "" inherits) | 200, the same. The production values also need `instances.credentials` in production; a value weaker than the server's lock is 400. Audit-logged |
| `GET /projects/<id>/branches/<branch>/open-odoo` | `instances.view` | | 200, the same for a branch |
| `PUT /projects/<id>/branches/<branch>/open-odoo` | `projects.manage` | `{"default_user"?, "production_confirmation"?}` | 200. The production confirmation, and anything of a production branch, also need `instances.credentials` in production; a value weaker than a lock above (server or project) is 400. Audit-logged |
| `GET /instances/<name>/access-rules` | `instances.view` | | 200, the production access rules (beta): `{"available", "production", "active", "rules", "can_change", "channels", "geo", "geo_missing", "you", "presets", "back_office", "public_under_web"}`; only `{"available": false}` while `ACCESS_RULES_BETA` is off ([Administrator Guide](ADMIN_GUIDE.md#31-production-access-rules-beta)) |
| `POST /instances/<name>/access-rules/preview` | `instances.view` | `{"rules", "test_address"?}` | 200, `{"you", "test", "samples", "warnings", "geo"}`: what the rules would do, nothing saved; 400 for rules that are not valid |
| `POST /instances/<name>/access-rules/code` | `instances.view` and may change the rules (super admins, the project's administrators, its client; never a token) | `{"method": "email" \| "app"}` | 200, `{"method", "sent_to"?}`; 409 for an instance that is not in production, 429 when asked again within a minute |
| `PUT /instances/<name>/access-rules` | the same | `{"rules", "confirm_name", "method", "code"}` | 200, the same as GET; 400 for a wrong name or code, 429 after 5 wrong codes in 10 minutes; audit-logged |
| `GET /instances/<name>/production-mail` | `instances.view` | | 200, a production instance's outgoing mail: `{"available", "production", "blocked", "blocked_at", "blocked_by", "reason", "alert", "readable", "active_servers", "waiting", "failed_24h", "oldest_waiting", "stale_waiting", "stale_hours", "alert_hours", "cron_off", "can_change", "failed_path"}`; only `{"available": false}` while `PRODUCTION_MAIL_SWITCH` is off ([Administrator Guide](ADMIN_GUIDE.md#production-outgoing-mail)) |
| `POST /instances/<name>/production-mail` | `instances.mail_switch` and `projects.manage`, a person (never a token), Confirm it's you | `{"blocked": true \| false, "confirm_name", "reason", "discard_stale"?}` | 200, the same as GET with `"result"` (`switched_off`, or `switched_on`, `mismatches` and `discarded`); 400 for a wrong name or no reason, 409 when not in production, already in that state, nothing to block or the database does not answer; audit-logged |
| `POST /instances/<name>/production-mail/send-queue` | the same | `{"confirm_name", "reason", "confirm_send": true}` | 200, the same as GET with `"result": {"databases"}`; 409 while blocked or while the cron workers are off; audit-logged |
| `POST /instances/<name>/open-link` | `instances.view` | `{"target"?: "/odoo"}` | 200, `{"url", "pass"}`: the address that opens the instance, through a signed pass when its access rules apply and the caller may open it (audit-logged). **403 for an API token**: a pass lets its holder past the country and address rules, so it needs a signed-in session |
| `POST /instances/<name>/imports` | `instances.restore` | `{"file_name": "prod.zip", "size": 734003200}` | **201**, a new upload `{"id", "file_name", "format", "size", "received", "complete", "chunk_size"}`; 400 for a file that is not `.zip`, `.dump`, `.sql` or `.sql.gz`, 413 beyond `IMPORT_MAX_GB` ([Import database](#import-database)) |
| `GET /instances/<name>/imports/<id>` | `instances.restore` | | 200, the upload: how much arrived |
| `PUT /instances/<name>/imports/<id>?offset=0` | `instances.restore` | the next piece as `application/octet-stream` (at most 8 MB) | 200, the upload; **409** with `meta.received` when `offset` is not where the upload stands |
| `DELETE /instances/<name>/imports/<id>` | `instances.restore` | | **204**, the upload removed |
| `GET /projects/<id>/odoosh-ssh` | `instances.restore` | | 200, the state of the move over SSH: `enabled` (ODOOSH_SSH_ENABLED), `notice_accepted`, `public_key` (to add under the person's own Odoo.sh profile), `panel_ip`, the fixed `commands` the panel runs on a build, and each branch's address, pinned host key fingerprint and last test. The private key is never returned |
| `POST /projects/<id>/odoosh-ssh/notice` | `projects.manage` | | 200, the first-use notice accepted. 403 while ODOOSH_SSH_ENABLED is off |
| `POST /projects/<id>/odoosh-ssh/key` | `projects.manage` | | **201**, the project's key pair made once; the public half is returned |
| `PUT /projects/<id>/odoosh-ssh/branches/<branch>` | `projects.manage` | `{"address": "1234567@project-branch-1234567.dev.odoo.com"}` | 200. 400 unless the address is an Odoo.sh one (build number, then a name ending `.odoo.com`); a new address forgets the pinned host key |
| `DELETE /projects/<id>/odoosh-ssh/branches/<branch>` | `projects.manage` | | 200 |
| `POST /projects/<id>/odoosh-ssh/branches/<branch>/test` | `instances.restore` in the branch | | 200, `{ok, database, version, fingerprint}` or `{ok: false, detail}` (a refusal is explained without naming one cause). Runs two read-only commands; pins the host key the first time |
| `POST /projects/<id>/odoosh-ssh/branches/<branch>/pull` | `instances.restore` in the branch | `{"instance": "<an instance of the branch>"}` | **202**, the pull started in the background: pg_dump and a tar of the filestore streamed over SSH, made into a backup zip (dump.sql, filestore/, manifest.json) and stored as an upload of that instance's imports. 409 while one runs, 429 inside the pause between pulls, 413 over the size limit |
| `GET /projects/<id>/odoosh-ssh/branches/<branch>/pull` | `instances.restore` in the branch | | 200, `{state: running/done/failed, lines, upload, error}` |
| `POST /instances/<name>/imports/<id>/restore` | `instances.restore` | `{"neutralize": true}` (default `true`, `false` in production); a production instance also `"confirm_production": true` and `"confirm_stage": "production"` | **202**, the job "Import a database"; 400 when the file is not a valid dump, unsafe (paths outside the archive), or of another major Odoo version |
| `GET /instances/<name>/deploy` | `instances.view` | | 200, how code updates are applied ([Seamless updates](manual/16-seamless-updates.md)): `mode` (`seamless` or `restart`), `mode_source` (`branch`, `project` or `server`), `engine_supports`, `deploy` (`null`, or the seamless update under way: `phase`, `serving` (`normal` or `candidate`), `target`, `previous`, `started_at`, `job`, `switch`), `previous_code` (`null`, or `commit`, `kept_until`, `rollback_possible`: the code kept for **Roll back the code**); for upgrades also `upgrade_mode` (`rehearse_then_hold` or `restart`), `upgrade_mode_source`, `long_upgrade_action` (`ask` or `proceed`), `long_upgrade_action_source`, `pending_upgrade` (`null`, or the upgrade rehearsed and waiting: `target`, `previous`, `modules`, `estimate_seconds`, `estimate_minutes`, `rehearsed_at`, `apply_at`, `scheduled_by`, `job`), and in `deploy` `kind` (`relay` or `upgrade`) and `hold` (`null`, or `since`, `seconds`, `minutes`); `queue` (`null`, or the update waiting in the deploy queue, as in `GET /deploy-queue`, with its `position`) |
| `POST /instances/<name>/deploy/apply` | `instances.update` | `{}` (apply now), `{"at": "2026-12-20T22:00:00Z"}` (apply at) or `{"at": null}` (cancel the time); a production instance also `"confirm_production": true` | **202**, the job "Apply the upgrade" (now); 200, the deploy status as above (a time). 409 when no upgrade waits or the instance is busy; 409 `deploy_window_closed` now while the branch's deploy window is closed, or for a time outside it; 400 for a time in the past or more than 400 days ahead ([Seamless updates, Part 4](manual/16-seamless-updates.md#part-4-updates-that-upgrade-modules)) |
| `POST /instances/<name>/deploy/restart-now` | `instances.update` | `{}`; a production instance also `"confirm_production": true` | **Update now with a restart**: the update waiting in the deploy queue runs as the usual restart update (no second copy of Odoo). **202**, the job; **202**, the queue item when the instance is busy (it runs when that job ends). 409 when nothing waits; 409 `deploy_window_closed` while the branch's deploy window is closed. Audit-logged ([Seamless updates, Part 6](manual/16-seamless-updates.md#part-6-when-the-server-is-full)) |
| `DELETE /instances/<name>/deploy/queue` | `instances.update` | | **204**, the waiting update left the deploy queue; 404 when nothing waits |
| `POST /instances/<name>/stop-installing` | `instances.operate` | `{}` | **204**, the installation of modules that runs (`install-modules`) stops within seconds and its job puts the instance back; 409 when none runs |
| `GET /deploy-queue` | `instances.view` | | 200, the updates waiting in the deploy queue, in their order (production, staging, development, then by arrival), of the instances you see: each `id`, `kind` (`deploy`), `instance`, `stage`, `user`, `position` (1 first), `since`, `updated_at`, `reason` (`room`: no memory for the second copy; `parallel`: another seamless update runs; `turn`: an earlier update waits for room; `busy`: another job runs on the instance; `window`: its deploy window is closed; `locked`: a locked branch or an unlinked panel; `settling`: it waits for more pushes, `PUSH_SETTLE_SECONDS`; `limit`: a running limit; `memory`, `disk`: too little of it free to build new code on this server), `settles_at` (`settling`: when it starts unless another push arrives), `needed_bytes` and `free_bytes` (for `room`, `memory` and `disk`; `free_bytes` is `null` before the first measurement), `pushes` (requests it coalesced), `when_full` (`wait`, `wait_then_restart` or `restart`) and `when_full_source`, `restart_at` (`wait_then_restart`: when it falls back to a restart), `restart_now`, `can_restart` (`false` for an instance whose code is built on this server: it has no other way to update), `status` |
| `GET /instances/<name>/resources` | `instances.view` | | 200, `stage`, `priority` (`rank` 1 production to 3 development, `cpu_weight`, `oom_score_adj`, `memory_reservation`, `db_memory_reservation`), `limits` (what applies), `own` (set for this instance), `stage_defaults`, `odoo_defaults`, `suggestion` (a suggested `odoo_workers` and limits, never applied: `{"suggestion": {...knobs}, "inputs": {...}}`, or `{"suggestion": null, "reason": "no_measurement"|"measurement_too_old"|"room_too_small", "inputs": {...}}`; [Workers suggestion](ADMIN_GUIDE.md#workers-suggestion)), `right_size` (whether the limits fit what was measured; `null` for callers without `instances.resources` or who may not see resource figures, and while `RIGHT_SIZE_ADVICE` is off: `advice`, a list of `knob` (`odoo_memory_limit`, `odoo_cpu_limit`, `db_memory_limit`, `db_cpu_limit`), `direction` (`lower`, `raise`), `limit` and `peak` (bytes or cores; for a processor limit to raise, `peak` is the busiest five minutes) and `value` (as `PUT` takes it); `reason` when the list is empty: `collecting`, `sleeps`, `no_change`, `no_more` (nearly reached, but the server has no more), `no_limit`, `pending`, `not_running`, `unfinished_copy`, `not_adjustable` (ERPNext: its limits are settings of the stage), `not_measured` (on Kubernetes); `days` measured with these limits, `needed_days`, `advice_from` (while `collecting`: the Unix time from which there can be advice, else `null`), `margin_percent`, `refusal` (why the server cannot hold the values); never applied by itself; [Right-size advice](ADMIN_GUIDE.md#right-size-advice); for an ERPNext instance the answer holds this field alone), `unlimited`, `pending` (the containers run with older values until a restart), `warnings` (each `code`, `text`, `values`; they never refuse anything), `server` (`cores`, `memory_bytes`, `usable_bytes`, `reserved_bytes`), `project` and `branch` (the values its project sets for its stage and its branch sets), `inherited` (what applies without its own), `sources` (each knob's layer: `stage`, `project`, `branch`, `instance`), `computed` (container limits computed from the workers), `maxima`, `storage` (`database_bytes`, `files_bytes`, `total_bytes`, `measured_at`, `quota_bytes`, `percent`, `level`: `none`, `ok`, `warning`, `over`) ([Resources and priority](ADMIN_GUIDE.md#resources-and-priority)) |
| `PUT /instances/<name>/resources` | `instances.resources` | `{"limits": {"odoo_workers": 2, "odoo_memory_limit": "4g"}}`: the instance's own limits, each of `odoo_workers`, `odoo_cron_threads`, `odoo_limit_memory_soft_mb`, `odoo_limit_memory_hard_mb`, `odoo_limit_time_cpu`, `odoo_limit_time_real`, `odoo_limit_time_real_cron`, `odoo_memory_limit`, `odoo_cpu_limit`, `db_memory_limit`, `db_cpu_limit`, `db_max_connections` (a missing one or `null` follows the branch, the project and the stage); a production instance also `"confirm_production": true`; with `"preview": true` nothing is saved: **200** `{"plan", "limits", "warnings"}` (`plan.refusal`: why applying would be refused), for checking values as they are typed. Memory reads in `m`, `mb`, `mib`, `g`, `gb`, `gib`, any case | **202**, the job "Apply resources"; 400 for a value Docker or Odoo cannot use, or workers above `RESOURCES_MAX_ODOO_WORKERS`; **409** when the change raises the memory reserved by all instances above what the server can spare (`RESOURCES_RESERVATION_CHECK`) |
| `GET /projects/<id>/resources` | `instances.view` in the project | | 200, `stages` (for each stage: `own`, `inherited`, `applies`, `computed`, `sources`, `quota_bytes`), `maxima`, `odoo_defaults`, `instances` (each `name`, `branch`, `stage`, `limits`, `pending`, `storage`), `storage` (`instances`, `by_stage`, `total_bytes`), `server`, `changed` |
| `PUT /projects/<id>/resources` | `projects.resources` in the project | `{"stage": "production", "limits": {"odoo_workers": 2, "odoo_limit_time_real": 300}}`: replaces the project's values for that stage (the same knobs as above; left out or `null`: the stage's default); `"preview": true` changes nothing; a change that restarts production instances also `"confirm_production": true` | 200, the resources with `plan` (`before_bytes`, `after_bytes`, `usable_bytes`, `refusal`), `jobs` (one "Apply resources" per instance it changes) and `waiting` (instances busy or locked: they apply at their next start); a preview answers `plan`, `changes` and `view`; 400 above a maximum (`RESOURCES_MAX_*`), **409** when the server cannot hold it |
| `GET /projects/<id>/branches/<branch>/resources` | `instances.view` in the branch | | 200, the branch's `stage`, `own`, `inherited` (the stage and the project), `applies`, `computed`, `sources`, `maxima`, `instances`, `quota_bytes`, `server`, `changed` |
| `PUT /projects/<id>/branches/<branch>/resources` | `projects.resources` in the branch | `{"limits": {...}}`, `"preview"`, `"confirm_production"` as for a project; `{"limits": {}}` follows the project again | as for a project |
| `GET /projects/<id>/status` | `instances.view` in the project | | 200, `state` (`operational`, `degraded`, `down`, `unknown`), `checks`, `interval_seconds`, `slow_ms`, `production` (whether the project has a production instance), `targets` (each `id`, `kind`: `instance`, `backups`, `offsite`, `server`; `name`, `branch`, `state`: `up`, `degraded`, `down` or null before the first check; `since`, `checked_at`, `detail`, `response_ms`, `uptime` (`day`, `week`, `month` in %, null without checks), `days` (30, oldest first: `day` as Unix time, `uptime`, `avg_ms`, `degraded`), `hourly_ms` (24, instances only)), `incidents` (30 days, newest first: `id`, `target`, `kind`, `name`, `start`, `end` (null while open), `duration` seconds, `severity`, `what`), `public` (`enabled`, `allowed`, `path`; null without `projects.manage`) ([Project status and notifications](ADMIN_GUIDE.md#project-status-and-notifications)) |
| `GET /projects/<id>/health` | `instances.view` in the project | | 200, the health score ([Project health score](ADMIN_GUIDE.md#project-health-score)): `score` (0 to 100, or null), `colour` (`green`, `amber`, `red`, `grey`), `coverage` (% of the weights measured), `branches` (each production branch the caller sees, worst first: `branch`, `instance`, `score`, `colour`, `coverage`, `signals`: `key`, `score` (null: not measured), `value`, `weight`, `action`; only the signals the instance's application can have, all of them for Odoo), `fixes` (the three signals losing the most points, with `branch` and `instance`), `history` (`at`, `score`), `weights` (of the same signals), `thresholds` (`green`, `amber`); 404 when `HEALTH_SCORE` is off. `GET /projects` adds `health` (`score`, `colour` of the last recorded point, or null) to each project; for someone a production branch is hidden from, the score is that of the worst production branch they see (null when they see none) |
| `PUT /projects/<id>/status/public` | `projects.manage` in the project | `{"enabled": true, "new_link": false}`: turns the public status page on or off; `new_link` replaces its token (the old link stops working) | 200, `enabled`, `allowed`, `path` (`/status/<token>`) |
| `GET /public-status/<token>` | none (the token) | | 200, `name`, `state`, `targets` (each `kind`, `name`, `state`, `uptime`, `days` with `day` and `uptime`), `at`; **404** for an unknown token, a page that is off, or `STATUS_PUBLIC_PAGES` off |
| `GET /projects/<id>/notifications` | `projects.manage` in the project | | 200, `enabled` (`NOTIFICATIONS`), `channels` (each `id`, `type`, `name`, `events`, `enabled`, `config` (`chat_id`, `addresses`), `secrets` (each secret's last 4 characters, never the value), `last` (the last delivery: `at`, `ok`, `result`, `event`, `attempts`, `retry_at`)), `events`, `default_events`, `types`, `limit` |
| `POST /projects/<id>/notifications` | `projects.manage` in the project | `{"type": "slack", "name": "Ops", "events": ["build_failed"], "secrets": {"url": "https://hooks.slack.com/..."}}`; `type` one of `slack`, `discord`, `teams`, `telegram` (`secrets.bot_token`, `config.chat_id`), `webhook`, `email` (`config.addresses`) | **201**, the channel; a webhook's also `signing_secret`, shown this once. 400 for an address that is not plain `https://` |
| `PATCH /projects/<id>/notifications/<channel>` | `projects.manage` in the project | any of `name`, `events`, `enabled`, `config`, `secrets` (a secret left out stays as it is) | 200, the channel |
| `DELETE /projects/<id>/notifications/<channel>` | `projects.manage` in the project | | 204 |
| `POST /projects/<id>/notifications/<channel>/test` | `projects.manage` in the project | | 200, `channel` and `delivery` (`ok`, `result`); sent at once, not retried |
| `POST /projects/<id>/notifications/<channel>/signing-secret` | `projects.manage` in the project | | 200, the webhook channel with its new `signing_secret`, shown this once |
| `POST /instances` | `instances.create` | as below | **202**, the job; `Content-Location` names the new instance. With `CAPACITY_QUEUE` on and a running limit reached: **202**, the waiting request (`Location: /capacity-queue/<id>`) instead of 403. **409** when the memory the new instance reserves would take the instances' total above what the server can spare (`RESOURCES_RESERVATION_CHECK`), and when the panel cannot read the repository or it has no such branch, with what to do; a repository or branch that the caller does not see is answered the same way |
| `PATCH /instances/<name>` | `instances.operate`; another `stage` also needs `projects.manage` where the instance belongs, in both stages, as changing a branch's stage does (403 with the code `stage_not_allowed` otherwise); also `instances.delete` for a `delete_after_days` that ends the lifetime sooner (403 otherwise) | any of `auto_update`, `auto_upgrade`, `auto_pause` (true or false), `delete_after_days` (0 keeps it), `stage` ([Stages](#stages)), `follow` (only for an instance built from apps: `{"<app>": true}`, whether a push updates it; 409 for Frappe, ERPNext and an app at a release) | 200, the instance. A later `delete_after_days` is an extension: without `instances.extend_unlimited` (Admin and super admin roles) it adds at most `EXPIRY_EXTEND_MAX_DAYS` days to the current end date, only `EXPIRY_EXTEND_MAX_COUNT` times (403 otherwise), never `0` (keep), and never to an instance stopped at the end of its lifetime. Extending one starts it again; when the server cannot run one more, it stays stopped and `meta.restart` says why. A safe copy of production that is not finished does not move to `production`: 409 with the code `copy_unfinished` |
| `POST /instances/<name>/actions/<action>` | depends on the action (below) | `{}`, or the action's fields | **202**, the job |
| `DELETE /instances/<name>` | `instances.delete`; with `without_backup` also `backups.manage` | `{"confirm": "<name>"}` (a production instance also `"confirm_stage": "production"`; with `CONFIRM_BY_TYPING` off, or `delete` not in `CONFIRM_BY_TYPING_ACTIONS`, `"confirm": true` is enough, and for production `"confirm_production": true`), and `"without_backup": true` to delete even when the backup fails (audit-logged) | **202**, the job; a backup is taken first, and without `without_backup` a failed backup stops the deletion. Of a safe copy of production that is not finished (`safe_copy.unfinished`) no backup is taken of what it holds now: the last state it had before (`safe_copy.last_state_at`) is kept as a deletion backup, if there is one; when it cannot be kept, only `without_backup` deletes the copy. The same goes for an instance whose import was not finished (`import_unfinished`, `import_last_state_at`), and for an instance that another one's data was not made ready in (`unfinished_copy`: `{"can_rebuild", "last_state_at"}`, `null` for every other instance): it stays off until a backup is restored into it or, when `can_rebuild`, it is rebuilt from production |
| `GET /instance-plan?repo=&branch=&name=&version=&edition=&stage=` | `instances.create` | | 200, the name and database a new instance would get, the defaults of `stage` (development when not given) and of every stage (`stage_defaults`), and `production`: `limit`, `instances`, `refusal` (why one more production instance is refused, or `null`); without `repo` and `name`, a name for plain Odoo with a random part (`odoo-19-0-community-3f9a`), new on each call |
| `GET /instance-plan/keep-data?file=&name=&repo=&branch=&project=&version=&edition=&stage=` | `instances.restore`, and the rights to use that backup | | 200, whether a new instance from the backup `file`, created with these values, may keep its data as it is (`"keep_data"` of `POST /instances`): `{"offered", "instance", "code", "reason"}`; `instance` is the one the backup was taken from, `code` why not: `off`, `exists` (that instance still exists), `name`, `project`, `stage`, `masked` or `rights` |
| `GET /instance-quota` | `instances.view` | | 200, how many instances the caller may still create, and when ([Limits](#11-limits)) |
| `GET /repositories/modules?url=&branch=` | `instances.create` (in a project's branch: there) | | 200, the Odoo modules of the branch (for API users; the panel's form does not use it), read without creating anything ([Choosing the modules](#choosing-the-modules)); 404 when GitHub has no such branch, 502 when the repository cannot be read |
| `GET /odoo-apps?version=&edition=` | `instances.create` | | 200, the standard Odoo apps offered for that version and edition: `[{"name", "title", "enterprise"}]`. Name several versions (`version=17.0&version=18.0`, or `version=17.0,18.0`, at most `APPS_MAX_VERSIONS`) and each app also has `missing_in`, the chosen versions without it (an app no chosen version has is left out). `meta.max_modules`: how many modules a new instance may get; `meta.max_versions` |
| `GET /jobs?instance=&limit=30&offset=0` | `instances.view` | | 200, recent jobs, newest first |
| `GET /jobs/<id>` | `instances.view` | | 200, the job: its steps with their progress, notes, result and `failure`; never its technical log, which stays in the server's log (`docker logs sudoo-panel`) |
| `GET /instances/<name>/releases` | `instances.update` | | 200, the apps of an instance that are at a release, and the newer ones of the same major version each can go to: `[{"name": "erpnext", "ref": "v16.63.0", "releases": ["v16.64.0"], "problem": null}, ...]` |
| `GET /frameworks/<id>/apps?version=` | `instances.create` | | 200, the apps the form for a new instance lists: `[{"name": "erpnext", "url": "https://github.com/...", "required": false, "releases": ["v16.64.0", ...], "problem": null}, ...]`, the newest release first. `[]` for a framework without apps of its own; 404 when it is not offered |
| `GET /frameworks` | `instances.view` | | 200, what instances can run here (one that is switched off only while an instance runs it): `[{"id": "odoo", "name": "Odoo", "runs_on": null, "offered": true, "versions": ["19.0", ...], "editions": ["community", "enterprise"], "capabilities": [...]}, ...]`. `offered`: whether new instances can be made with it (`FRAPPE_ENABLED` for ERPNext). `problem`, for those who may create: why this server cannot make one now (`code`: `server_version`, `build_tool`, `memory` or `disk`, `detail`, `needed_bytes`, `free_bytes`), or `null`; creating one then answers **409**. `runs_on`: the framework under it, when the name is an application's (`frappe` is called ERPNext and runs on Frappe) |
| `GET /versions` | `instances.view` | | 200, `[{"version": "19.0", "enterprise": true}, ...]` |
| `GET /instances/<name>/domains` | `instances.view` | | 200, the instance's custom domains and how to set them up: `mode` (`off`, `acme`, `external`), `limit`, `default_url`, `target` (`{"host", "record_type"}` or `null`), `exposure`, `listener_error`, `authority` (`production`, `staging`, `custom`), `domains`: each with `domain`, `primary`, `status` (`waiting_dns`, `issuing`, `active`, `renewing`, `expiring`, `failed`), `reason`, `tls`, `dns_records` (`[{"type", "name", "value"}]`), `addresses`, `added_at`, `added_by`, `checked_at`, `next_check_at`, `renews_at`, `certificate` (`issued_at`, `expires_at`, `issuer`, `staging`), `url`, `moved_from` (the server the domain moved here from with its instance, or `null`) and `dns_pending` (`true` while a moved domain's DNS does not point at this server yet: `reason` says where to point it) ([Administrator Guide](ADMIN_GUIDE.md#19-custom-domains-and-certificates)) |
| `POST /instances/<name>/domains` | `domains.manage` | `{"domain": "erp.client.com"}`; a production instance also `"confirm_production": true` | **201**, the domain, `Location`; 400 for a name that cannot be used, 409 when custom domains are off, the domain is taken or the instance has `DOMAINS_PER_INSTANCE` |
| `PATCH /instances/<name>/domains/<domain>` | `domains.manage` | `{"primary": true}` (production: also `"confirm_production": true`) | 200, the domain: it is the primary one now |
| `POST /instances/<name>/domains/<domain>/check` | `domains.manage` | | 200, the domain: checked (and issued) now instead of at its next attempt |
| `DELETE /instances/<name>/domains/<domain>` | `domains.manage` | production: `{"confirm_production": true}` | **204**; its certificate and key are deleted, the next domain becomes primary |
| `GET /instances/<name>/mail?q=&limit=50&offset=0` | `caught_mail.view` | | 200, the e-mails the mail catcher caught from this staging or development instance, newest first: `id`, `received_at` (seconds), `subject`, `from`, `to`, `cc`, `mail_from`, `rcpt_to`, `date`, `size`, `has_html`, `attachments`, `snippet`; `q` searches subject, addresses and text; `meta`: `total`, `count`, `limit` (1 to 200), `offset`, `catcher` (`running`, `exists`), `usage` (`messages`, `bytes`), `limits`, `release`; **409** for a production instance ([Admin guide](ADMIN_GUIDE.md#23-mail-catcher)) |
| `GET /instances/<name>/mail/<id>` | `caught_mail.view` | | 200, the e-mail with `headers` (`[[name, value]]`), `text` and `attachment_list` (`index`, `filename`, `content_type`, `size`) |
| `GET /instances/<name>/mail/<id>/html` | `caught_mail.view` | | 200, its HTML (`text/html`) with its own Content-Security-Policy (no scripts, forms or remote content; `sandbox`), for a sandboxed frame of the panel; 404 when it has none |
| `GET /instances/<name>/mail/<id>/raw` | `caught_mail.view` | | 200, the message as received, as a download (`.eml`) |
| `GET /instances/<name>/mail/<id>/attachments/<index>` | `caught_mail.view` | | 200, one attachment, as a download (`application/octet-stream`) |
| `DELETE /instances/<name>/mail/<id>` | `caught_mail.manage` | | **204**; audit-logged |
| `DELETE /instances/<name>/mail` | `caught_mail.manage` | | **204**, every caught e-mail of the instance deleted; audit-logged |
| `POST /instances/<name>/mail/<id>/release` | `caught_mail.manage` | `{"to": "qa@example.com"}` | 200, `{"released", "to", "id"}`: a copy was sent from the panel's own address (`MAIL_FROM`), audit-logged; 400 for an address, **403** when `MAIL_CATCHER_RELEASE` is off, 503 when the panel cannot send e-mail |

### Database upgrades

An instance's database moved to a newer Odoo version ([Database upgrades](ADMIN_GUIDE.md#25-database-upgrades)).
Reading needs `instances.view`; everything else `instances.upgrade`. A production instance also needs
`"confirm_production": true` to be upgraded or to cancel its upgrade. For an Enterprise database (Odoo S.A.'s upgrade
service) the test and the upgrade also need `"subscription_code"` (the database's Odoo Enterprise subscription code,
passed to the job only: never stored, never logged) and `"accept_odoo_terms": true` (the service is used under the
customer's subscription and Odoo's terms, `terms_url`).

| Method and path | Permission | Body | Answer |
| :--- | :--- | :--- | :--- |
| `GET /instances/<name>/upgrade` | `instances.view` | | 200: `from_version`, `edition`, `method` (`enterprise` or `openupgrade`), `allowed`, `targets` (the next version first), `skips_versions`, `terms_url`, `refusal`, `state` (`checked`, `testing`, `tested`, `test_failed`, `promoting`, `promoted`, `promotion_failed`, `rolled_back`), `target`, `branch` (the upgrade branch, when the repository has it), `report` (the pre-check), `staging` (the test instance), `tested_at`, `promotion` (`job`, `at`, `by`, `backup`, `rollback_until`, ...), `rollback_open`, `rollback_minutes`, `history` |
| `POST /instances/<name>/upgrade/check` | `instances.upgrade` | `{"target": "19.0"}` (the next version when left out) | 200, the upgrade with its `report`: `installed`, `modules` (each `name`, `version`, `target_version`, `status`: `ready`, `version_mismatch`, `unknown_version`, `not_installable`, `missing`), `branch_exists`, `warnings` and `blocking` (each `code`, `text`) |
| `POST /instances/<name>/upgrade/test` | `instances.upgrade` | `{"target"}` and, for Enterprise, `subscription_code`, `accept_odoo_terms` | **202**, the job: a new staging instance on the target version, or the test run again on the one there is; 409 without a pre-check of that target or with a blocking finding |
| `POST /instances/<name>/upgrade/promote` | `instances.upgrade` | `confirm_production` (production), and for Enterprise `subscription_code`, `accept_odoo_terms` | **202**, the job "Upgrade to Odoo <version>"; 409 before a successful test, or when the repository has no upgrade branch |
| `POST /instances/<name>/upgrade/rehearsals` | `instances.upgrade` | `{"target"?, "subscription_code", "accept_odoo_terms"}` (Enterprise, as the test) | **202**, the job: the pre-check, then a temporary staging instance (deleted after `UPGRADE_REHEARSAL_KEEP_DAYS`) with a copy upgraded to `target` (the next version by default), its modules tested, and a report ([Upgrade rehearsals](ADMIN_GUIDE.md#upgrade-rehearsals)); production is only read. 409 when the pre-check blocks |
| `GET /instances/<name>/masking` | `instances.view` | | 200, the report of the last copy masked into the instance, or null: `at`, `rules` (`model`, `field`, `kind`, `rows`), `skipped` (`model`, `field`, `kind`, `reason`: `missing` or `not_text`), `masked_rows`, `masked_columns`, `project_rules` |
| `GET /instances/<name>/upgrade/rehearsals` | `instances.view` | | 200, the rehearsals, newest first: `id`, `source`, `target`, `method`, `instance`, `instance_exists`, `state` (`running`, `done`, `failed`), `by`, `job`, `started_at`, `finished_at`, `verdict` (`ready`, `problems`, `failed`, or null while running), `counts` (`checked`, `ok`, `failed`, `missing`, `not_ported`), `keep_days` |
| `GET /instances/<name>/upgrade/rehearsals/<id>` | `instances.logs` | | 200, as listed plus `report`: `status`, `error`, `verdict`, `modules` (`modules`: `name`, `status`; `counts`), `tests`, `log` (`errors`, `warnings`, `lines`), `timings` (`step`, `seconds`), `database` (`size_before`, `size_after`, `change_percent`), `duration_seconds`, `screenshots` (always empty) |
| `GET /instances/<name>/upgrade/rehearsals/<id>/report` | `instances.logs` | | 200, the report as one self-contained HTML page (`Content-Disposition: attachment`); 409 while it runs; audit-logged |
| `POST /instances/<name>/upgrade/cancel` | `instances.upgrade` | `confirm_production` (production) | **202**, the job: back to the backup taken before the upgrade; 409 after `UPGRADE_ROLLBACK_MINUTES` |
| `POST /instances/<name>/upgrade/keep` | `instances.upgrade` | | 200: the rollback window ends now |
| `DELETE /instances/<name>/upgrade` | `instances.upgrade` | | **204**: the upgrade is forgotten (its test instance stays); 409 while it runs or can be cancelled |

### Projects

A project is one GitHub repository; every instance of a repository belongs to its project (`project` of an
instance; `null` for plain Odoo). See [Projects and branches](ADMIN_GUIDE.md#24-projects-and-branches).

| Method and path | Permission | Body | Answer |
| :--- | :--- | :--- | :--- |
| `GET /projects` | `instances.view` | | 200, every project: `id`, `name`, `repository` (`full_name`, `url`), `framework` (what its instances run), `framework_name` (its name for people), `capabilities` (what it supports beyond what every framework does), `odoo` (`version`, `edition`; `null` for another framework), `origin` (`linked`, `created`, `adopted`), `created_at`, `created_by`, `branches` (`total` and the count per stage of the branches it knows), `instances` (`total`, `by_status`, `names`), `attention` (instances with a failed update, changes made by hand or a deleted branch), `production_branches`, `options` (what applies), `own_options` (set for the project), `submodule_projects` (the projects allowed as submodules: `id`, `name`, `repository`, `hidden`; a project the caller does not see has only its `id`, with `hidden: true`), `access` (`mode`: `panel_roles` or `restricted`, `grants` (how many), `restricted_branches`, `locked_branches`); `meta.standalone`: the instances in no project (plain Odoo). Only the projects, branches and instances the caller may see are listed |
| `GET /projects/repository-owners?refresh=1` | `projects.manage` | | 200, each account the GitHub App is installed on: `account`, `account_type`, `possible`, `reason` (`ok`, `no_app`, `not_installed`, `suspended`, `personal_account`, `permission_missing`), `message`, `url` and `label` (where to fix it), `accept_url` (where an owner accepts a new permission); `refresh=1` reads the installations from GitHub now |
| `POST /projects` | `projects.manage` | link: `{"repository": "https://github.com/acme/erp", "odoo_version": "19.0", "edition": "community", "name"?}`; or create a new, empty repository (also `github.manage`): `{"create": {"owner": "acme", "name": "erp", "private": true, "description"?}, "odoo_version", "edition", "name"?}` | **201**, the project (`origin` `linked` or `created`) and `default_branch`, `Location`; 400 when the server cannot read the repository (the GitHub App's explanation) or the name is not one GitHub accepts, 409 when it has a project already, the name is taken on GitHub, the app may not create repositories there, or another project has the `name` (`detail` says what to do, in the caller's language). Without `name` the project is named after the repository in words ("daet-kall": "Daet Kall") |
| `POST /projects` for ERPNext | `projects.manage` | `{"framework": "frappe", "repository", "name"?, "version"?, "apps"?: [{"name", "url", "ref"}]}`: a project whose repository is one Frappe app at its root. What is left out is what `GET /projects/repository-app` suggests | **201**, the project, with `code`: `app` (the app in the repository), `supports` (the versions it says it works with), and `version` and `apps`, which new instances get. 409 with the reason when the repository is no such app, or the version and apps do not fit it. Change them with `{"code": {"version", "apps"}}` in `PATCH /projects/<id>`; instances that exist keep what they have |
| `GET /projects/repository-app?framework=&repository=&project=` | `projects.manage` | | 200, what such a repository holds, before a project gets it: `app`, `supports`, `requires`, `versions` (those to choose from), `default_branch`, `suggested` (`version`, `apps`) and, with `project`, `adopts`: its instances that run the app from a branch already and become that branch's (`instance`, `branch`). 409 with the reason when it cannot be used, 404 for a repository the caller may not use |
| The branches of an ERPNext project | as for every project | | The endpoints of branches work for a project whose repository is one app, with these differences. `POST .../branches/<branch>/instances` takes `name` and `another` only; a staging instance is a safe copy of production (409 without one). `POST .../rebuild` refreshes that copy. `.../options` has `on_new_commit` only, which has no effect while a push updates nothing. `GET .../compare` and the merge review have `app` instead of modules: `name`, `migration` (`no`, `unsure`, `yes`), `reasons` (`path`, `why`) and `conflicts`. The promotion check has the item `version` instead of `modules` and `odoo`. 409 has `code` and `values` beside `detail` when the branch cannot be used (`branch_name`, `branch_version`, `branch_other_app`, `app_none`...) |
| `GET /projects/name-check?name=&project=` | `projects.manage` | | 200 `{"name", "available", "message"}`: whether a project could be called `name` now (names are unique in the panel, compared in any case, with spaces collapsed, after NFKC; `project`: the one being renamed, whose own name stays free for it). 400 for a name with invisible or direction-changing characters. Never says which project has it |
| `GET /projects/<id>?refresh=1` | `instances.view` | | 200, the project with `branches_list`: each branch's `name`, `stage`, `default`, `on_github` (`null` when GitHub could not be read), `commit` (`sha`, `full_sha`, `subject`, `when`, `author`), `instances`, `auto_created`, `odoo_version` (the branch's own Odoo version; `null`: the project's), `lock` (`locked_by`, `locked_at`, `reason`, `allow`; `null`), `restricted`, `permissions` (what the caller may do in that branch); production first; branches hidden from the caller are left out. 404 for a project the caller may not see. `meta`: `permissions` (in the project as a whole), `default_branch`, `branches_error`, `branches_read_at` (GitHub is read at most every 30 seconds; `refresh=1` reads it now), `capacity` (`comfortable`, `running`, `headroom`, `warning`, `message`, `overloaded`), `production_limit`, `server_production_limit`, `commit_statuses` (`available`: whether the GitHub App may write commit statuses in the repository) |
| `PATCH /projects/<id>` | `projects.manage` | any of `name`, `odoo_version` and `edition` (for new instances), `options`: `{"auto_development": false, "max_auto_development": 5, "development_demo_data": true, "staging_on_push": "rebuild" or "keep_data", "branch_deleted": "keep", "archive" or "delete", "development_lifetime_days": 7, "staging_lifetime_days": 30, "development_on_new_commit": "update", "new_build" or "nothing", "module_install": "repository", "all" or "list", "modules": "sale_custom,stock_custom", "submodule_modules": "off", "all" or "chosen", "submodule_paths": "car_rent,oca/web", "test_suite": "off", "selection" or "custom", "test_tags": "/sale_custom,-slow", "python_requirements": true, "staging_tests": false, "commit_statuses": true, "email_pusher": true, "pr_previews": false, "pr_preview_limit": 3, "pr_previews_forks": false, "branch_create_start_instance": "true", "development_only" or "false"}`; `null` follows the panel's setting again | 200, the project; 400 for an unknown option or value, a module name or test tag Odoo would not accept, `module_install` `list` without `modules`, `test_suite` `custom` without `test_tags`, or `submodule_modules` `chosen` without `submodule_paths`; 409 when another project has the `name` (checked under the projects' lock) |
| `GET /projects/<id>/masking` | `instances.view` in the project | | 200, personal data in copies ([Personal data in copies](ADMIN_GUIDE.md#personal-data-in-copies)): `enabled` (copies of this project are masked), `own` (the project's choice, or null: the server's), `server` (`STAGING_MASK_PERSONAL_DATA`), `rules` (the project's own: `model`, `field`, `kind`), `defaults` (the standard rules), `kinds`, `rules_max` |
| `PUT /projects/<id>/masking` | `projects.manage` in the project | `{"mask"?: true, false or null, "rules"?: [{"model", "field", "kind"}]}` (`kind`: `name`, `email`, `phone`, `street`, `vat`, `bank_account`, `identifier`, `note`, or `keep` to leave a standard field unmasked) | 200, as `GET`; 400 for a model, field or kind Odoo would not have, or more than `STAGING_MASK_RULES_MAX` rules. Audit-logged |
| `PUT /projects/<id>/submodule-projects` | `projects.manage` in the project; for each project added, also `instances.view` in that whole project | `{"projects": ["car-rent"]}`: replaces the projects whose repository this project's code may use as a submodule ([Projects allowed as submodules](ADMIN_GUIDE.md#projects-allowed-as-submodules)) | 200, the project with `submodule_projects`; 400 for a list that is not project ids, the project itself or more than 50; 403 without access to a project added; 404 for a project added that the caller does not see. Audit-logged with the ids added and removed |
| `DELETE /projects/<id>` | `projects.manage` | `{"confirm": "<id>"}` | **204**; 409 while it has instances (unless deleted with them, below). The repository on GitHub is never touched |
| `DELETE /projects/<id>` with its instances | `projects.manage`, a role in `PROJECT_DELETE_WITH_INSTANCES_ROLE` and `instances.delete` on each instance; a person signed in with a password | `{"with_instances": true, "confirm": "<project name>"}`; with production instances also `"confirm_stage": "production"` (or `"confirm_production": true` while typing is off for deletions, as for `DELETE /instances/<name>`); `"email_code"` for an account without a second factor | **202**, the job (`kind` `project-delete`) that deletes the instances one by one (each its own instance deletion job, with its deletion backup), then the project; it fails at the first instance that cannot be deleted and keeps the project, naming that instance and why. 409 while `PROJECT_DELETE_WITH_INSTANCES` is off, while an instance is busy, being created or on another server, or while the project is being deleted already; 403 for another role, **403** `confirm_required` without a fresh **Confirm it's you**, **403** `email_code_required` (with `sent_to`) without the e-mailed code; 400 for a wrong name, an unconfirmed production instance or a wrong code. Audit-logged |
| `GET /projects/<id>/deletion` | `projects.manage` | | 200: `instances` (`name`, `stage`, `branch`, `production`, `blocked`: `null`, `creating`, `elsewhere` or `busy`; `unfinished`: an unfinished copy of production, of which no backup is taken), `with_instances` (`enabled`, `allowed`, `role`, `refusal`), `blockers` (in words), `backups` (`deletion`: each instance gets its deletion backup), `production_typed` (production is confirmed by typing `production`) and `email_code` (the caller must type an e-mailed code). Instances hidden from the caller are not listed; while there are any, `with_instances.allowed` is false with the reason in `refusal`, and deleting the project with its instances is refused (403) |
| `POST /projects/<id>/deletion/code` | `projects.manage` and a role that may delete with instances | `{}` | 200, `sent_to` (masked): a code for the deletion, valid 10 minutes, tied to this session and project. 400 for an account with a second factor (it confirms with that), 409 when no e-mail can be sent, 429 when asked again within a minute |
| `PUT /projects/<id>/branches/<branch>/stage` | `projects.manage` | `{"stage": "production", "confirm_production": true}` | 200, the branch; every instance of it moves to the stage (the checks of `PATCH /instances/<name>`). Making a branch production, or moving it out of production, needs `"confirm_production": true` (400), and moving it out also `instances.delete` (403); **409** beyond `PROJECT_PRODUCTION_BRANCHES` in the project or `MAX_PRODUCTION_INSTANCES` on the server, and when the pre-promotion checklist has red items (below) unless the body has `"promote_anyway": true` (audit-logged as "promotion checklist overridden"; never while `PROJECT_PROMOTION_BLOCKS` is off). A branch name may contain `/` |
| `GET /projects/<id>/branches/<branch>/promotion-check?refresh=1&mode=merge` | `instances.view` in the branch | | 200, the [pre-promotion checklist](ADMIN_GUIDE.md#promoting-to-production) of the branch going into production (`mode=merge`: being merged into production's branch on GitHub, without the capacity item): `branch`, `mode` (`move` or `merge`), `production` (`branch`, `instance`; `null` when there is none), `items`: each `key` (`build`, `ci` (only with the [repository guard](#repository-guard)'s checks on: `ci` has `state`, `total`, `failed`, `pending`, `url`), `backup`, `modules`, `migrations`, `odoo`, `lock`, `capacity`), `status` (`ok`, `warning`, `blocked`), `text` (the explanation) and its facts (`build`: `id`, `status`, `at`, `commit`, `tests`; `backup`: `file`, `created`, `instance`, `max_hours`, `busy`; `modules`: `added`, `removed`, `changed`, `known`, with `ahead` and `behind`; `migrations`: `module`, `version`, `scripts`; `branch_series` and `production_series`; `branches` (locked)); `blocked` (the keys of the red items), `blocking` (whether they stop the move), `compare` (`ahead`, `behind`, `files_changed`, `github_url`, `source`; `null` when the branches could not be compared), `checked_at`. `refresh=1` reads GitHub again |
| `GET /projects/<id>/compare?base=<branch>&head=<branch>&refresh=1` | `instances.view` in both branches | | 200, what merging `head` into `base` brings: `ahead`, `behind`, `commits` (of `head` not in `base`, newest first, at most 50: `sha`, `full_sha`, `subject`, `author`, `when`), `files_changed`, `modules` (`added` and `removed`: `name`, `version`; `changed`: `name`, `from`, `to`, `bump` `up`, `down`, `same` or `unknown`; `known`: false when only GitHub's compare API answered, without versions), `migrations` (`module`, `version`, `scripts`), `source` (`git` or `github`), `base` and `head` (`branch`, `sha`), `github_url`, `odoo_series`. 400 for the same branch twice, 404 when GitHub has no such branch, 502 when the repository cannot be read |
| `GET /projects/<id>/staging-refresh` | `instances.view` | | 200, the [scheduled staging refresh](ADMIN_GUIDE.md#scheduled-staging-refresh): `frequency` (`off`, `daily`, `weekly`), `time` (`HH:MM` in the panel's time zone), `weekday` (0 Monday to 6 Sunday), `branches` (empty: every staging branch), `last_run` (the last refresh that started a rebuild, null before the first), `next_run`, `changed_by`; `meta.branches`: the staging branches and their staging instances, `meta.timezone` |
| `PUT /projects/<id>/staging-refresh` | `projects.manage` and `instances.restore` | `{"frequency": "weekly", "time": "03:00", "weekday": 6, "branches": ["staging"]}` | 200, the schedule; a time already past waits for the next one. 400 for a value it does not accept |
| `POST /projects/<id>/staging-refresh/run` | `instances.restore` | | **202** (200 when nothing started), `{"started": [instances], "skipped": [{"instance", "reason"}]}`: each started instance has a job "Scheduled refresh from production"; 403 when production's branch is locked against the caller |
| `GET /projects/<id>/odoosh-move` | `instances.restore` | | 200, the latest [moves from Odoo.sh]of the project, newest first; `meta.checklist`: the cut-over checklist keys, in order |
| `POST /projects/<id>/odoosh-move` | `instances.restore` | | **201**, the planned move: one step per branch with an instance, development first, production last; 409 while another move of the project is active |
| `GET /projects/<id>/odoosh-move/<move>` | `instances.restore` | | 200, the move; running imports are read and the health checks of finished ones run. Branches the caller does not see are left out |
| `POST /projects/<id>/odoosh-move/<move>/step` | `instances.restore` in the branch | `{"branch": "staging", "action": "file", "upload": "<id>"}`; actions: `file` (a finished import upload of the branch's instance, checked), `pull` (pull the branch over SSH, see odoosh-ssh below; the step is `pulling` until the pull is done, then its upload is attached and checked, or the step goes back to `waiting` with the reason), `stage`, `skip`, `import` (`neutralize` optional), `recheck` | 200, the move; 409 with the reason when production is not last or not confirmed, Enterprise was not checked, or the file is missing; 400 for a bad file |
| `POST /projects/<id>/odoosh-move/<move>/step` with `"action": "check"` | `instances.restore` in the branch | `{"branch": "staging", "action": "check"}` | 200, the move; the branch's step gets a `report`: format, size, version, installed modules (a count), Enterprise modules found, custom modules, `missing` (null when Odoo's module list for the version is not known here). Nothing is imported or restored; table data is never read. 409 when no checked file is attached |
| `POST /projects/from-odoosh` | `projects.manage` (and `instances.restore` and `projects.manage` in production when a branch is production) | `{"repository": "https://github.com/company/repo", "odoo_version": "18.0", "edition": "community", "name": "optional", "branches": [{"name": "main", "stage": "production"}]}` | **201**, `{project, move}`: a project with origin `odoosh`, its branches recorded with the given stages and the move planned before any instance exists (a step's `instance` is null). 400 for a branch the repository does not have, a stage that is not development, staging or production, a duplicate, more than 20 branches or more production branches than the project may have; 409 when the repository has a project already |
| `POST /projects/<id>/odoosh-move/<move>/uploads` | `instances.restore` in the branch | `{"branch": "main", "file_name": "main.zip", "size": 123}` | **201**, an upload held under the move for a branch that has no instance yet; send the pieces with `PUT .../uploads/<upload>?offset=` (application/octet-stream), read it with `GET`, then attach it with the step action `file`. When the branch's instance is made, the step takes it and the file follows |
| `GET /projects/<id>/odoosh-move/<move>/missing-modules` | `projects.move` | | 200, `missing` per branch, the branches `checked` and those `unknown`, and the `policy` |
| `POST /projects/<id>/odoosh-move/<move>/enterprise-check` | `instances.restore` | | 200, the move with the result of the Enterprise check |
| `POST /projects/<id>/odoosh-move/<move>/confirm-production` | `instances.restore` | `{"confirm_stage": "production"}` (typed) | 200; 400 for any other word |
| `POST /projects/<id>/odoosh-move/<move>/checklist` | `instances.restore` | `{"item": "users", "done": true}` | 200; 400 for an item that is not on the checklist |
| `POST /projects/<id>/odoosh-move/<move>/finish` | `instances.restore` | | 200; 409 until every branch is healthy or left out and the checklist is ticked |
| `POST /projects/<id>/odoosh-move/<move>/cancel` | `instances.restore` | | 200; 409 while an import runs |
| `POST /projects/<id>/odoosh-move/<move>/links` | `projects.move` and `instances.restore` in the branch | `{"branch": "staging"}` | **201**, an upload link for one branch: the link and its `code`, shown once; `path` is the page that takes it (send the client `path#code`: the code after `#` never reaches a server). An older open link of the branch is revoked. 403 when `ODOOSH_CLIENT_LINK_ENABLED` is off; 409 when the branch has its database |
| `GET /projects/<id>/odoosh-move/<move>/links` | `projects.move` | | 200, the links of the move (never their codes) |
| `DELETE /projects/<id>/odoosh-move/<move>/links/<link>` | `projects.move` and `instances.restore` in the branch | | 204; 409 when the link is not open |
| `POST /projects/<id>/odoosh-move/<move>/links/<link>/attach` | `projects.move` and `instances.restore` in the branch | | 200, the move with the received file attached to its branch; 409 when no file was received |
| `GET /odoosh-moves` | `projects.move` in each project | `?state=`, `?project=`, `?format=csv\|xlsx` | 200, one row per branch of every move the caller may run: state, stage, branch state, who it waits on (`client`, `member`, `panel`); `csv` and `xlsx` download the same rows |
| `POST /odoosh-upload/open`, `POST /odoosh-upload/files`, `PUT /odoosh-upload/files/<upload>?offset=`, `POST /odoosh-upload/finish` | none: the header `X-Upload-Code` | as the import upload (`file_name`, `size`, pieces of `application/octet-stream`) | the client's side of a link. Every wrong, expired, revoked, used or switched-off code gets the same 404; wrong codes are counted per address (429). The link can upload one file and cannot read anything of the project or start an import. Answers carry `X-Robots-Tag: noindex` |
| `GET /projects/<id>/move` | `instances.move` | | 200, the latest 20 [moves of the whole project](ADMIN_GUIDE.md#moving-a-project-to-another-server), newest first: `id`, `source`, `target`, `state` (`planned`, `running`, `done`, `rolled_back`, `needs_attention`, `cancelled`), `error`, `actor`, `start_at`, `steps` (each `instance`, `stage`, `state` (`pending`, `moving`, `moved`, `moving_back`, `back`, `failed`), `error`; instances hidden from the caller are left out); `meta`: `enabled` (`PROJECT_MOVE`), `servers` (`id`, `name`, `region`: where a project may go), `current` (the servers its instances run on now), `max_instances` |
| `POST /projects/<id>/move` | `instances.move` | `{"server": "s2", "when": "window", "confirm_production": true}` | **202**, the planned move. `when`: `now` (default), `window` (the next default maintenance window) or a Unix time. Development and staging instances go first, production last; a failed step moves the instances already switched back. 400 without `server` or for a past time, **403** while `PROJECT_MOVE` is off (the default), 402 without the servers package, 404 for an unknown project, **409** when the instances are not all on one server, the project is on that server already, production is in it and `confirm_production` is not `true`, the package names a reason against it, the project has more instances than `PROJECT_MOVE_MAX_INSTANCES`, `PROJECT_MOVE_MAX_ACTIVE` moves are planned or running, or another move of the project is planned or running. While a move **runs**, every change (`POST`, `PUT`, `PATCH`, `DELETE`) to the project's instances (`/instances/<name>...`) and to the project (`/projects/<id>...`, except its move routes) answers **409** "This project is being moved to another server"; reading is not refused. A planned move locks nothing and is cancelled at its start when the project's instances or their server changed |
| `POST /projects/<id>/move/<move>/cancel` | `instances.move` | | 200, the move; 409 once it has started |
| `POST /projects/<id>/move/<move>/back` | `instances.move` | | **202**, a new move to the server the finished move came from; 409 when the move is not finished or a later move exists |
| `GET /projects/<id>/previews` | `instances.view` | | 200, the project's [pull-request previews](ADMIN_GUIDE.md#pull-request-previews), newest first: `number`, `title`, `url`, `branch`, `repository`, `fork`, `head_sha`, `instance` (`null` when there is none or it is hidden from the caller), `instance_exists`, `existing` (the branch's instance from before the pull request: never deleted for it), `status` (`creating`, `building`, `ready`, `failed`, `deleted`, `refused`), `reason`, `commented`, `opened_at`; `meta`: `enabled`, `limit`, `forks`, `app_connected`, `can_comment` (the GitHub App may comment on pull requests), `created` |
| `GET /projects/<id>/branches/create-access` | `branches.create` | | 200, `{"mode": "write" or "read_only" or "repo_not_in_installation" or "unknown", "enabled"}`: the live check of the GitHub App's access (cached 3 minutes, cleared by installation events); `fork_suffix`: what the Fork dialog adds to a branch's name (`BRANCH_FORK_SUFFIX`) |
| `GET /projects/<id>/merge-review?source=<branch>&target=<branch>&refresh=1` | `instances.view` in both branches | | 200, what merging `source` into `target` brings, read only: `source` and `target` (`branch`, `sha`; the target's `stage`), `ahead`, `behind`, `commits`, `files_changed`, `modules`, `migrations` (as `/compare`), `mergeable` (`state`: `clean`, `conflicts`, `unknown`, `up_to_date`; `conflicts`: paths), `target_build` (a checklist item), `production`, `checklist` (a production target: `items`, `blocked`, `blocking`), `links` (`compare`, `pull_request`: GitHub's pre-filled page), `commands`, `actions` (`pull_request`, `merge`: `available`, `state` `off`, `no_right`, `production`, `write`, `read_only`, `repo_not_in_installation`, `unknown`, and `message`), `rollback`. 409 when `BRANCH_MERGE_REVIEW` is off |
| `POST /projects/<id>/merge-review/pull-request` | `instances.update` in `target`; production also `projects.manage`, `"confirm_production"` and "Confirm it's you" | `{"source", "target", "title"?, "body"?}` | 201, `{"number", "url"}`: the pull request opened on GitHub (`BRANCH_MERGE_PR_BY_PANEL`; the App's Pull requests: write, re-read first). 409 when off, without the permission (`state`), or one is open already |
| `POST /projects/<id>/merge-review/merge` | as above | `{"source", "target", "head_sha" (the reviewed commit), "confirm_production"?}` | 200, `{"merged", "sha", "message"}` (`BRANCH_MERGE_BY_PANEL`; the App's Contents: write, re-read first). 409 into a production branch unless `BRANCH_MERGE_PRODUCTION_ALLOWED`, when the source moved since the review (`moved`), on a conflict or a branch protection refusal |
| `GET /projects/<id>/branches/<branch>/production-switch` | `instances.view` | | 200, "Use this branch for production": `available`, `reason` (`off`, `production_already`, `no_production`, `same_branch`, `busy`), `reason_text`, `may`, `production` (`branch`, `instance`, `address`), `checklist`, `maintenance`, `warning`, `default_branch` (`url`, `steps`) |
| `POST /projects/<id>/branches/<branch>/production-switch` | `projects.manage` in the branch and production's branch, `instances.update` on production, "Confirm it's you" | `{"confirm" (the project's name), "confirm_production": true, "promote_anyway"?}` | **202**, the job on the production instance: maintenance (`BRANCH_PRODUCTION_SWITCH_MAINTENANCE`), a backup, the branch's code, upgrade, start; a failure puts the earlier code (and the backup when the database changed) back. 409 when not available, red checklist items, or production limits |
| `GET /projects/<id>/address` | `instances.view` | | 200, the production address: `supported`, `reason` (`off`, `exposure`, `no_production`), `may`, `instance`, `address`, `label`, `suggested`, `domain`, `redirect_days`, `risks` |
| `POST /projects/<id>/address/check` | `projects.manage` in production's branch | `{"label"}` | 200, `{"ok", "url", "checks": [{"key" (`name`, `dns`, `routing`, `certificate`), "status", "text"}]}`; nothing saved |
| `PUT /projects/<id>/address` | as above, `"confirm_production"` and "Confirm it's you" | `{"label", "confirm_production": true}` | 200, `{"address", "old_address", "redirect_until", "job"}` (the job updates `web.base.url`); 409 with `checks` when a check fails |
| `POST /projects/<id>/branches` | `branches.create` | `{"name", "base"? (default branch), "stage"? ("development" or "staging"), "resume"?}` | 201, the branch created on GitHub from `base`; the access is re-read uncached first (**403** when it is not write, with the git commands' data). The instance starts as `BRANCH_CREATE_START_INSTANCE` (or the project's option `branch_create_start_instance`: `true`, `development_only`, `false`) says: development through the normal automation, staging from a neutralised copy of production's data when production has an instance and the caller may restore it, else empty like a development instance (the branch's history records the choice). The answer has `instance`, `instance_note` (what was started, or why not) and `instance_retry` (the start was refused for limits or capacity: the same request with `"resume": true` starts it, never a second one). `"resume": true` continues after the ref exists without creating it twice. **409** when the branch exists, **400** for a bad name or base |
| `POST /projects/<id>/branches/<branch>/instances` | `instances.create`; staging also `instances.restore` | `{"name"?, "demo"? (development only; the project's option by default), "install_modules"? (true), "modules"? (more modules, [Choosing the modules](#choosing-the-modules)), "odoo_version"? (one of `GET /versions`)}` | **202**, the creation's job: an instance of the branch in the branch's stage, with the branch's Odoo version (`"odoo_version"` when given, which the branch keeps from then on; else the branch's own; else the project's) and the project's edition and lifetime. Staging starts from a neutralised copy of the project's production instance (**409** when it has none, or another Odoo version or edition; **403** when the caller may not restore production's instance); a staging branch with its own Odoo version of another series than production's starts with an empty database instead. **400** for a version the panel does not offer; **409** when the branch has an instance, or one is being created for it (the panel's own for a new branch included), unless the body has `"another": true`; 404 when GitHub has no such branch |
| `POST /projects/<id>/branches/<branch>/rebuild` | `instances.restore` | `{"instance"?}` (the branch's first instance by default) | **202**, the job "Rebuild from production"; 409 for an instance that is not staging, or a project without a production instance; 403 when production's branch is locked against the caller, or the caller may not restore production's instance |
| `GET /projects/<id>/builds?per_branch=10` | `instances.view` | | 200, per branch the caller may see (production first): `branch`, `stage`, `builds`: its last `per_branch` builds (1 to 200, default 10), newest first. A build: `id`, `type` (`build`), `project`, `branch`, `instance`, `trigger` (`create`, `push`, `manual`, `rebuild`), `status` (`building`, `success`, `warning`, `failed`, `dropped`), `commit` (`sha`, `full_sha`, `subject`, `author`, `when`; `null` until known), `by`, `at`, `queued_at`, `started_at`, `finished_at`, `duration_seconds`, `dropped_at`, `result` (a sentence), `messages` (Odoo's warning and error lines), `tests` (`null` when the build ran none; else `status`, `tests`, `failed`, `errors`, `warnings` and `modules`, the modules with a failing test), `action`, `job`, `failure` (`null` unless it failed; as a job's `failure`), `notified` (a failed build of a push: `{"emailed": true, "at"}`, or `{"emailed": false, "reason"}` with `no_address`, `option_off`, `already` or `mail_failed`; else `null`) and `links` (`self`, `job`, `instance`; a job is kept in memory for the last 300 jobs). `meta`: `per_branch`, `kept_per_branch` (`PROJECT_BUILDS_KEPT`). See [Build history](ADMIN_GUIDE.md#build-history) |
| `GET /projects/<id>/branches/<branch>/options` | `instances.view` in the branch | | 200, the branch's build options ([Build options and tests](ADMIN_GUIDE.md#build-options-and-tests)): `project`, `branch`, `stage`, `options` (what applies: `on_new_commit` `update`, `new_build` or `nothing`; `module_install` `repository`, `all` or `list`; `modules`; `test_suite` `off`, `selection` or `custom`; `test_tags`; `demo_data`; `submodule_modules` `off`, `all` or `chosen`; `submodule_paths`; `python_requirements`: builds install the code's `requirements.txt`), `sources` (where each comes from: `branch`, `project`, or why it is forced: `production`, `module_install`, `empty_list`, `empty_tags`, `empty_paths`), `own` (the values the branch sets), `project_defaults` (what it gets without them), `changed_by`, `changed_at`, `commit_statuses` (`enabled`: the project's option, `available`: the GitHub App may write statuses, `context`: `sudoo/<stage>`) |
| `PUT /projects/<id>/branches/<branch>/options` | `projects.manage` in the branch | any of `on_new_commit`, `module_install`, `modules` (comma-separated or a list), `test_suite`, `test_tags`, `demo_data`, `submodule_modules`, `submodule_paths` (comma-separated or a list), `python_requirements` (true or false); `null` follows the project again; keys left out are kept | 200, the branch's build options as above; 400 for an unknown key or value, a module name or test tag Odoo would not accept, `list` without modules, `custom` without tags or `chosen` without submodule paths. Production branches keep `update` and no tests whatever they set |
| `GET /projects/<id>/builds/<build_id>` | `instances.view` | | 200, one entry of a branch's history (a build, a stage change or a restore); 404 when the project has none with that id, or its branch is hidden from the caller |
| `GET /projects/<id>/builds/<build_id>/fix` | `instances.logs` in the build's branch | | 200, the fix a failed build offers ([Fixes for failed builds](ADMIN_GUIDE.md#fixes-for-failed-builds)): `fix` (`null`, or `id` (`missing_dependency`, `version_prefix`, `missing_data_file`, `xml_syntax`, `python_requirement`), `title`, `explanation`, `captured`, `files` (`path`, `before`, `after`, `diff`), `patch`), `reason` (why there is none: `off`, `not_failed`, `code_gone`, `none`; else `null`), `pull_requests` (`enabled`: `BUILD_FIX_PULL_REQUESTS`, `allowed`: the GitHub App may, `missing`: the permissions it lacks), `pull` (the pull request opened: `number`, `url`, `branch`; else `null`) |
| `POST /projects/<id>/builds/<build_id>/fix/pull-request` | `instances.logs` and `instances.update` in the build's branch | | **201**, `pull` (`number`, `url`, `branch`): the fix as a pull request from the panel's own branch `sudoo/fix-<build>`, made from the branch's newest commit (the fix is computed again there); never a push to the branch itself. Audit-logged. **409** when `BUILD_FIX_PULL_REQUESTS` is off, the GitHub App lacks Contents: write or Pull requests: write, or the newest commit no longer needs the fix; 502 when GitHub refuses |
| `GET /projects/<id>/branches/<branch>/history?limit=50&offset=0&commits=0` | `instances.view` in the branch | | 200, the branch's timeline, newest first, `limit` (1 to 200) entries from `offset`: builds as above, stage changes (`type` `stage`: `from`, `to`, `by`, `at`, `explanation` (what the new stage does), `reason` (`null` for a change of the branch's stage; else what made it, such as a database upgrade)) restores (`type` `restore`: `instance`, `status` `success` or `failed`, `action`, `result`, `job`), scheduled staging refreshes (`type` `refresh`: the same fields; `result` lists what was rebuilt and what was skipped) and, with `commits=1`, the commits recorded for a branch that builds nothing on new commits (`type` `commit`: `instance`, `status` `skipped`, `commit`, `result`). A build's `result` and `messages` include its tests: a failed test makes it `failed` with "At least one test failed when loading the modules (module_x)". `meta`: `total`, `limit`, `offset`. **404** for a branch the project never had (not on GitHub, without instances and without history); a branch deleted since still answers with the history it had |
| `GET /projects/<id>/access` | `projects.access` | | 200, `{"mode", "grants": [{"type": "team" or "user", "id", "level", "name"}], "branches": {"<branch>": {"restricted", "grants"}}, "locks": {"<branch>": {"locked_by", "locked_at", "reason", "allow": [{"type", "id", "name"}]}}, "levels"}`; `name` is `null` for a team or account that no longer exists |
| `PUT /projects/<id>/access` | `projects.access` | `{"mode": "panel_roles" or "restricted", "grants": [{"type", "id", "level"}], "branches": {"<branch>": {"restricted": true, "grants": [...]}}}`; `level` is `none`, `view`, `developer`, `maintainer` or `admin` | 200, the access (locks unchanged); 400 for an unknown team or account; **409** when the change would leave the caller without `projects.access` in the project. The audit log gets `project access changed` (the mode before and after, how many were added, removed and changed) and one `project access grant changed` per team or account, with the old and new level ("acme: user rana developer -> maintainer", "acme branch main: team Support added as view"); for an account its `target` is the account |
| `PUT /projects/<id>/branches/<branch>/lock` | `projects.access` in the branch; to change an existing lock, also allowed by it (super admins always) | `{"reason"?, "allow": [{"type": "team" or "user", "id"}]}` | 200, the lock; the caller is always added to `allow`. 404 for a branch the project does not know |
| `DELETE /projects/<id>/branches/<branch>/lock` | `projects.access`, allowed by the lock (super admins always) | | **204**; 404 when the branch is not locked |
| `POST /projects/<id>/github/check` | `projects.manage` | `{}` | 200, `status` (`ok`, `warning` or `error`), `checked_at` and `checks`: one per part of the link to GitHub, in order, each `{"id", "status", "message", "fix"}` with `status` `ok`, `warning`, `error` or `skipped` and `fix` `{"url", "label"}` or `null`. `id`: `repository` (the server can read it), `installation` (the GitHub App is installed on its owner, not suspended, and covers it), `permissions` (Contents and Metadata: read; Commit statuses: write and the push, create and delete events are recommended), `webhook` (the app's webhook goes to this panel; the latest deliveries for this repository, or the app's, arrived), `submodules` (each submodule of the default branch can be read). Nothing is changed; audit-logged ([Admin guide](ADMIN_GUIDE.md#checking-a-projects-connection)) |

Inside a project every permission is the caller's role ∩ the level the project (or the branch) gives them, and a
locked branch takes every project permission but `instances.view` from whoever its lock does not allow
([Security](SECURITY.md#teams-project-access-and-locked-branches)). This applies to every endpoint about an instance
(`/instances/<name>/...`, its jobs, backups, off-site copies, shell tickets): an instance hidden from the caller
answers 404 like one that does not exist, a refused permission 403 with the reason, and lists leave hidden ones out.
`GET /instances/<name>` has `meta.permissions`, what the caller may do in it, and every instance has `lock`.

### Deploy windows

When pushes are applied to a project's branches ([Deploy windows](ADMIN_GUIDE.md#deploy-windows)). A policy is
`{"timezone": "Africa/Cairo" or null, "windows": [{"days": [0-6, Monday is 0], "start": "HH:MM", "end": "HH:MM" or
"24:00"}], "freezes": [{"start": "YYYY-MM-DD", "end": "YYYY-MM-DD", "reason"}]}` (at most 20 windows and 50 freezes);
`null` inherits. What applies says `status` (`open`, `waiting`, `frozen`, `no_opening`), `next_opening` (UTC),
`timezone`, `utc_offset` and `freeze`. Changes, forces and schedules are audit-logged.

| Method and path | Permission | Body | Answer |
| :--- | :--- | :--- | :--- |
| `GET /projects/<id>/deploy-windows` | `instances.view` | | 200, `own` (`policy`, `locked`), what applies (`applies`, `source`, `status`, ...), `stages` (each stage's own `policy` and `locked`, and what applies), `waiting` (the instances of visible branches with something waiting), `log` (updates applied this way, newest first: `kind` `window`, `scheduled`, `forced` or `now`, `by`, `reason`, `commits`), `server`, `can_change` |
| `PUT /projects/<id>/deploy-windows` | `projects.manage` | `{"stage"?, "policy"?, "locked"?}` | 200, the same. 400 for a policy that is not valid, or a stage while the project locked its policy |
| `GET /projects/<id>/branches/<branch>/deploy-windows` | `instances.view` | | 200, the branch's `policy`, `source` (`server`, `project`, `stage`, `branch`), `locked_by`, `own`, what applies now, `waiting` (`count`, `commits`, `head`, `pushes`, `since`, `scheduled`: `at`, `by`, `reason`, `forced`), `log`, `can_change`, `can_apply`, `can_force`, `requires_reason` |
| `PUT /projects/<id>/branches/<branch>/deploy-windows` | `projects.manage` | `{"policy"}` | 200, the same; 400 while a level above locked its policy |
| `POST /projects/<id>/branches/<branch>/deploy-windows/apply` | `instances.update`; while closed also `deploys.force` | `{"reason"?}` | 202, the job. While closed: a reason (`DEPLOY_FORCE_REQUIRES_REASON`), and in production 403 `confirm_required` without a fresh "Confirm it's you"; the project's admins are told. 409 when the branch has no instance or it is busy |
| `POST /projects/<id>/branches/<branch>/deploy-windows/schedule` | `instances.update`; outside the windows also `deploys.force` | `{"at": "2026-12-15T22:00:00Z", "reason"?}` | 200, the branch as above. 400 for a time in the past or more than 400 days ahead |
| `DELETE /projects/<id>/branches/<branch>/deploy-windows/schedule` | `instances.update` | | 200, the branch; a waiting push keeps waiting for its window |

While a branch's window is closed, `POST /instances/<name>/actions/update`, `update-submodules`, `add-submodule` and
`remove-submodule` answer 409 with the problem code `deploy_window_closed` and `next_opening`.

### Repository guard

A project's [repository guard](ADMIN_GUIDE.md#repository-guard): CI checks added through a pull request, their
results, and branch rules on GitHub. Changes need `projects.access` in the project (its Admins and super admins; never
Sudoo.sh support) and are audit-logged. GitHub refusing answers 409 (a permission or plan) or 502 (unreachable) with
GitHub's reason.

| Method and path | Permission | Body | Answer |
| :--- | :--- | :--- | :--- |
| `GET /projects/<id>/guard` | `instances.view` | | 200, `checks` (`enabled`, `lint`, `linter` `ruff` or `flake8`, `pylint_odoo`, `manifest`, `xml_csv`, `tests`, `strictness` `relaxed`, `standard` or `strict`), `block_promotion`, `own` (the values the project chose; the rest follows the `PROJECT_GUARD_*` settings), `defaults` (those settings, as `checks`, `rules`, `block_promotion`), `rules` (`enabled`, `method` `auto`, `rulesets` or `branch_protection`, `production` and `staging`: `approvals`, `require_checks`, `linear_history`, `signed_commits`, production also `code_owner_review`, staging also `enabled`; `pushers`: `mode` `anyone`, `roles` or `named`, `teams`, `users`), `pull` (the panel's pull request: `number`, `url`, `state` `open`, `closed` or `merged`, `purpose`, `files`, `by`, `at`; `null`), `applied` (`method`, `rulesets`, `protections`, `by`, `at`; `null`), `versions`, `required_check`, `files`, `may_change`, `github` (`app_connected`, `installed`, `permissions`: each `key`, `level`, `feature`, `why`, `granted`, `ok`; `missing` per feature; `app_permissions_url`, `installation_url`, `install_url`). Nothing is read from GitHub |
| `PATCH /projects/<id>/guard` | `projects.access` | `{"block_promotion": true}` | 200, the guard as above |
| `POST /projects/<id>/guard/checks/preview` | `projects.access` | `{"checks": {...}}` (keys left out keep their value) | 200, `files`: each `path`, `action` (`add`, `update`, `remove`, `unchanged`, `kept`: written by someone else, left alone), `content`, `reason`; `base`, `note`, `changes`. Nothing changes |
| `PUT /projects/<id>/guard/checks` | `projects.access` | `{"checks": {...}, "dry_run"?: true}` | 200, the files as above, `pull`, `result` (`opened`, `updated`, `up_to_date`: nothing to change, an open pull request of the panel is closed; `dry_run`); 400 for an unknown key or value; 409 when the GitHub App lacks Contents, Pull requests or Workflows: write |
| `POST /projects/<id>/guard/pull/refresh` | `projects.manage` | | 200, the pull request as GitHub has it now |
| `GET /projects/<id>/guard/results?sha=<sha>,<sha>` | `instances.view` | | 200, `{"<sha>": {"state", "total", "failed", "pending", "runs", "url"}}` (`state`: `success`, `failure`, `pending`, `none` or `unknown`) for up to 30 full commit hashes, read from GitHub at most once a minute; `{}` while the checks are off or the app lacks Checks: read |
| `POST /projects/<id>/guard/rules/preview` | `projects.access` | `{"rules": {...}, "turn_off"?: true}` | 200, `repository`, `method`, `available`, `limitations` (`reason`: `plan`, `people_in_rulesets`, `personal_repository`, `roles_in_protection`, `method_changed`; `message`), `targets` (each `key`, `kind` `ruleset` or `protection`, `name`, `action` `create`, `update`, `delete`, `unchanged` or `blocked`, `changes`: `field`, `label`, `before`, `after`), `untouched` (rules the panel did not make), `branches`, `affects_production`, `changes`. Nothing changes |
| `PUT /projects/<id>/guard/rules` | `projects.access` | `{"rules": {...}, "confirm": "<owner/repo>", "dry_run"?: true}` | 200, the plan as above with `result` `applied` (or `dry_run`) and `applied`; 400 without the repository's name when production changes; 409 when GitHub's plan does not allow branch rules or the app lacks Administration: write |
| `DELETE /projects/<id>/guard/rules` | `projects.access` | `{"confirm": "<owner/repo>", "dry_run"?: true}` | 200, the plan with `result` `removed`: only the panel's rulesets and branch protection are removed |

### The plan

| Method and path | Permission | Body | Answer |
| :--- | :--- | :--- | :--- |
| `GET /plan` | `instances.view` | | 200, `plan`, `source` (`hub`, `grace`: the hub cannot be reached and the last licence applies, `expired`: no new production branches until it is heard again, `unlinked`, `default`: the Free plan), `linked`, `account_name`, `received_at`, `valid_until`, `entitlements` (`max_production_branches`, `max_servers`, `max_additional_servers` (the servers that may join besides the main one, which is never counted; `null`: no limit, or unknown when `additional_servers_known` is false: an older hub), `additional_servers_known`, `max_projects` (`null`: unlimited), `teams`, `features` (`per_project_access`, `custom_domains`, `offsite_backups`), `support_level`, `addons`, and `period`, `renews_at`, `trial_plan` when the hub says them), `production_withheld`, `banned`, `over_limit`, `usage` (`servers`, `projects`, `production_branches`, `production_branch_names` (only those the caller may see; `production_branches` counts them all), `instances_by_stage`), `production_refusal` (why one more production branch would be refused, or `null`), `production_keep`, `leaving_production`, `links` (`pricing`, `account`, `keep`), `link_deadline` (for super admins and administrators, `null` for everyone else: `linked`, `first_run`, `deadline_days`, `deadline`, `days_left`, `restricted`: the panel was not linked to a Sudoo.sh account within `LINK_DEADLINE_DAYS` of its first run, so new instances, moves into production and updates are refused until it is) |

A request the plan does not allow answers 403 with a sentence naming the plans that have it and the addresses of the
pricing page and the account site (`POST /teams`, `PATCH /teams/<id>` beyond taking members out, `PUT /projects/<id>/access`
beyond clearing it, `POST /instances/<name>/domains`, `PATCH /settings` turning `offsite_backups` on, `POST
/offsite/test`); one more production branch beyond the plan, while production is withheld or once the licence
expired answers 409 with the reason. While the hub answers 429 for the account's daily API quota, the marketplace
endpoints answer **429** with `Retry-After` (seconds to midnight UTC) and say when they work again.

### Support access

Letting Sudoo.sh support into the panel for a while ([Admin guide](ADMIN_GUIDE.md#26-support-access)). Granting,
withdrawing and ending are for people only: an API token is refused with 403.

| Request | Permission | Body | Answer |
| :--- | :--- | :--- | :--- |
| `GET /support-access/status` | signed in | | 200, `connected`, `sessions` (`id`, `grant_id`, `staff_name`, `opened_at`, `expires_at`), `active_grants`, `can_end` |
| `GET /support-access` | `support_access.manage` | | 200, `enabled`, `unavailable` (`off`, `not_connected` or `null`), `max_hours`, `durations`, `levels`, `shell_enabled`, `grants` (active first, then the last 20: `id`, `level`, `scope`, `ticket`, `hours`, `created_by`, `created_at`, `expires_at`, `revoked_at`, `revoked_by`, `state`, `sessions`), `sessions`, `channel` (`last_ok`, `error`) |
| `POST /support-access/grants` | `support_access.manage` | `{"level": "view" \| "admin" \| "admin_shell", "hours": 1, "scope": {"all": true} or {"projects": [ids], "instances": [names]}, "ticket": "T-1042"}` | **201**, the grant; 400 for a choice that is not offered or a project or instance you do not see; 409 when support access is off or the panel is not connected to Sudoo.sh |
| `DELETE /support-access/grants/<id>` | `support_access.manage` | | **204**: withdrawn at once |
| `POST /support-access/end` | `support_access.manage` | | **204**: every grant withdrawn, every support session ended ("End now") |

Audit entries (`GET /audit`) carry `support: true` when Sudoo.sh support made them.

### Servers

Several servers managed from one panel, a premium feature of Business plans ([Admin guide](ADMIN_GUIDE.md#27-servers);
without it these answer **402**). `main` is the main server's id. Every instance has `server` (`id`, `name`,
`region`, `online`); requests about an instance of another server (`/instances/<name>/...`, its jobs) are answered by
that server's agent with the same shapes, and an instance whose server is offline has the status `unreachable`.

| Method and path | Permission | Body | Answer |
| :--- | :--- | :--- | :--- |
| `GET /servers` | `servers.manage` | | 200, every server: `id`, `name`, `region`, `main`, `status` (`waiting`, `joined`, `active`, `revoked`), `online`, `last_seen_at`, `version`, `instances`, `capacity` (`max_instances`), `room`, `metrics`; `meta`: `limit` (the plan's servers, the main one included; null: no limit), `counted`, `refusal`, `panel_url` |
| `GET /servers/<id>` | `servers.manage` | | 200, the server, with `fingerprint`, `facts`, who joined, approved or revoked it and when |
| `POST /servers` | `servers.manage` | `{"name", "region"?, "capacity"?: {"max_instances": n or null}}` | **201**, the server with `join_code` and `install_command` (shown once); 403 beyond the plan's servers |
| `PATCH /servers/<id>` | `servers.manage` | any of `name`, `region`, `capacity` (`main`: name and region) | 200, the server |
| `POST /servers/<id>/join-code` | `servers.manage` | | 200, a new `join_code` for a server that has not joined |
| `POST /servers/<id>/approve` | `servers.manage` | `{"fingerprint"}`: what the server printed | 200; 400 when it is not the fingerprint of the key that joined |
| `POST /servers/<id>/revoke` | `servers.manage` | `{"confirm": "<name>"}` | 200; the agent's channel closes and its key is refused |
| `DELETE /servers/<id>` | `servers.manage` | `{"forget_instances"?: true}` | **204** for a revoked server or one that never joined |
| `POST /instances/<name>/move` | `instances.move` | `{"server", "confirm_production"?: true}` | **202**, the move's job ([Admin guide](ADMIN_GUIDE.md#moving-an-instance)) |

`POST /instances` and `POST /projects/<id>/branches/<branch>/instances` take `"server"` (default: the project's
`default_server`, else `main`; another server without the feature answers 402); `GET /instance-plan` lists the
servers a new instance may go to (`servers`, the main server first); `PATCH /projects/<id>` takes
`"default_server"`. The agents use `POST /servers/join` and `GET /servers/agent-packages[/<id>]` (no session: a join
code or the agent's signature).

### Teams

| Method and path | Permission | Body | Answer |
| :--- | :--- | :--- | :--- |
| `GET /teams` | `teams.manage` or `projects.access` | | 200, every team: `id`, `name`, `description`, `members` (`name`, `display_name`, `role`), `projects` (`id`, `name`: the projects whose access or locks name it), `created_at`, `created_by`, `changed_at`, `changed_by` |
| `GET /teams/<id>` | `teams.manage` or `projects.access` | | 200, the team |
| `POST /teams` | `teams.manage` | `{"name", "description"?, "members"?: ["<account>"]}` | **201**, the team; 409 when another team has the name (case aside), 400 for an unknown account |
| `PATCH /teams/<id>` | `teams.manage` | any of `name`, `description`, `members` | 200, the team |
| `DELETE /teams/<id>` | `teams.manage` | | **204**; the team leaves every grant and lock |

### Products

A product is a set of Odoo modules from one of the company's repositories (Admin Guide, [Products](ADMIN_GUIDE.md#35-products)); its
repository describes it in `sudoo-product.yaml` ([Product manifest](PRODUCT_MANIFEST.md)). `PRODUCTS_ENABLED=false`:
404 for everything here but reading a branch's products.

| Method and path | Permission | Body | Answer |
| :--- | :--- | :--- | :--- |
| `GET /products` | `instances.view` | | 200, every product the caller may see (drafts only with `products.manage`; `pricing`: the selling options): `id`, `name`, `name_ar`, `description` (the short one), `summary_ar`, `long_description`(`_ar`), `author`, `category`, `tags`, `licence`, `depends` (`products`, `odoo`), `starter_data`, `logo`, `banner`, `screenshots` (addresses), `repository`, `path`, `modules`, `versions`, `branches` (version → the repository's branch), `own_branches`, `way`, `scope`, `from_manifest`, `overrides` (fields set by hand), `checks` (per version: `status` `passed` / `warning` / `failed` / `unchecked`, `branch`, `commit`, `at`, `checks`), `checked` (the worst of them), `status`, `sales_status`, `price`, `history`, `used_by` (`project`, `project_name`, `branch`, `stage`, `instances`), `revision`; meta: `way`, `way_locked`, `branch_pattern`, `versions`, `max`, `checks_block_production`, `may_sell` |
| `POST /products` | `products.manage` | by hand: `{"name", "repository", "modules", "versions", "description"?, "logo"?, "path"?, "branches"?, "way"?, "scope"?}`; from the repository: `{"from_manifest": true, "repository", "branch"?}` (and fields to set by hand on top) | **201**, the product, in `draft`; **422** when the repository cannot be read or has no valid manifest; 409 for a name or id in use, or beyond `PRODUCTS_MAX` |
| `GET /products/<id>` | `instances.view` | | 200, the product with `description_html`(`_ar`) and `changelog_html` (Markdown made safe: raw HTML escaped, no images, only web and e-mail links) |
| `PATCH /products/<id>` | `products.manage` | any field above; `null` on a product read from its repository puts the manifest's value back; `"revision"`: refused (409) when someone changed it meanwhile | 200, the product |
| `POST /products/<id>/refresh` | `products.manage` | | 200, the product read again: each version branch downloaded and checked; meta `warnings` (starter data it offers that was left out) |
| `GET /products/<id>/assets/<logo\|banner>`, `GET /products/<id>/assets/screenshot/<n>` | `instances.view` | | 200, the image the manifest names (PNG, JPEG, WebP or SVG without scripts), only when it is what it claims to be; 404 otherwise |
| `PUT /products/<id>/status` | `products.manage` | `{"status": "draft" \| "active" \| "archived", "reason"?, "revision"?}` (a reason is needed to archive) | 200, the product; 409 with the reason a move is refused ([statuses](ADMIN_GUIDE.md#product-statuses)) |
| `PUT /products/<id>/sales` | `products.sell` | `{"sales_status": "not_for_sale" \| "on_sale" \| "paused", "reason"?, "pricing"?, "revision"?}` (a reason is needed to pause; on sale needs selling options) | 200, the product; 403 without the Partner plan and a valid hub lease; 409 with the reason; **503** when the store could not be told (nothing changed) |
| `PUT /products/<id>/pricing` | `products.sell` | `{"pricing": {"currency", "terms": {"monthly" \| "yearly" \| "two_years" \| "lifetime": price, ...}, "update_policy": "current" \| "follow", "options": [{"id", "name", "kind": "percent" \| "fixed", "value"}]}, "revision"?}` | 200, the product; on sale, the store is told first (**503**, nothing changed, when it cannot be) |
| `DELETE /products/<id>` | `products.manage` | | **204**; 409 while a branch has it |
| `GET /projects/<id>/branches/<branch>/products` | `instances.view` in the branch | | 200, `products` (each with `repository_branch`, `instances`: whether each instance has it, and `update_available`: a newer version was read and is not applied yet), `available` (`id`, `name`, `refusal`), `stage`, `odoo_version`; meta `enabled` |
| `POST /projects/<id>/branches/<branch>/products` | `projects.manage` in the branch | `{"product"}` | **202** with `jobs` (an "Apply products" job per instance: a backup first, then code, modules and a restart) and `warnings`, 200 when the branch has no instance; the product is read from its repository first; 409 for a product that is not active, out of its scope or Odoo versions, or whose version failed its checks on a production branch (`PRODUCTS_CHECKS_BLOCK_PRODUCTION`) |
| `DELETE /projects/<id>/branches/<branch>/products/<product>` | `projects.manage` in the branch | | **202** with the jobs (its modules are uninstalled, after a backup); 404 when the branch does not have it |
| `POST /projects/<id>/branches/<branch>/products/apply` | `projects.manage` in the branch | | **202**, the jobs again (after a failed one) |

#### Products and the store

When a product's sales status changes, the panel tells the hub first, with its signed installation identity, and
changes nothing when the hub does not answer 200 (the store is built on the hub; this is the panel's side of it):

| Call to the hub | Body | Expected answer |
| :--- | :--- | :--- |
| `PUT /api/v1/store/products/<id>/sales-status` | `{"product", "sales_status": "on_sale" \| "paused" \| "not_for_sale", "reason", "pricing" (as `PUT /products/<id>/pricing` takes it; also sent again, `on_sale`, when the selling options of a product on sale change; `paused` for every product on sale while `ODOO_ENABLED` is off, and `on_sale` again after), "name", "name_ar", "summary", "summary_ar", "versions", "checks": {version: status}, "repository", "changed_at"}` | 200 once recorded |
| `GET /api/v1/store/products/<id>/subscriptions` | | 200, `{"active": <customer subscriptions still running>}`: asked before a product whose sales are paused is archived, moved to draft or taken off the store (`PRODUCTS_ARCHIVE_NEEDS_NO_SUBSCRIPTIONS`) |

### Starter data

Templates of the data a new database starts with, and the rules of a project's stages and branches (Admin Guide,
[Starter data](ADMIN_GUIDE.md#36-starter-data)). `STARTER_DATA_ENABLED=false`: 404 for every change.

| Method and path | Permission | Body | Answer |
| :--- | :--- | :--- | :--- |
| `GET /starter-data` | `instances.view` | | 200, every template, the built-in `sample` first: `id`, `name`, `description`, `builtin`, `product` (the product that offers it), `demo`, `language`, `company`, `modules`, `records`, `versions`, `content` (`records_and_modules` or `modules_only`), `edition` (empty: Community, or `enterprise`), `ok`, `problems` (`where`, `message`), `revision`, `created_*`, `changed_*`; meta `enabled`, `policy`, `max_records`, `max_templates` |
| `POST /starter-data/validate` | `instances.view` | a template | 200, `{"ok", "problems", "steps", "models"}`: nothing is kept |
| `POST /starter-data` | `starter_data.manage` | `{"name", "description"?, "demo"?, "language"?, "company"?: {"name", "country", "currency"}, "modules"?, "records"?: [{"model", "values", "key"?}], "versions"?, "content"?, "edition"?}` | **201**, the template; 400 with `problems` when it has some. `modules_only` needs modules and no records; an empty `edition` (Community) cannot name Enterprise modules |
| `GET /starter-data/<id>` | `instances.view` | | 200, the template with `used_by` and `rules` (each rule that names it: `project`, `project_name`, `stage` or `branch`, `policy`, `mandatory`, `locked`, `changed_by`, `changed_at`) |
| `GET /starter-data/<id>/preview` | `instances.view` | | 200, what loading it does |
| `PATCH /starter-data/<id>` | `starter_data.manage` | any field, and `"revision"` | 200; 409 when changed meanwhile, or for `sample` |
| `DELETE /starter-data/<id>` | `starter_data.manage` | | **204**; 409 while a rule names it, or for `sample` |
| `GET /projects/<id>/starter-data` | `instances.view` | | 200, `stages` (a rule or null each), `branches`, `panel`, `may_change` |
| `PUT /projects/<id>/starter-data` | `projects.manage` (in the branch for a branch) | `{"stage" \| "branch", "rule": {"policy": "ask" \| "always" \| "lock", "template"?, "allowed"?} \| null}` | 200, the rules; 400 for `lock` without a template; 404 for an unknown template; 409 for a template with problems |
| `GET /projects/<id>/branches/<branch>/starter-data` | `instances.view` in the branch | | 200, what someone creating an instance may pick: `policy`, `template`, `source` (`branch`, `stage`, `panel`), `required`, `choices` |

`POST /instances` and `POST /projects/<id>/branches/<branch>/instances` take `"starter_data"`: a template id, or
`null` for none; left out, the rule decides. A pick the rule does not allow is refused (400, 403 or 409) before
anything is counted.

### Server, metrics and settings

| Method and path | Permission | Body | Answer |
| :--- | :--- | :--- | :--- |
| `GET /server` | `settings.manage` or `servers.manage` (403 for everyone else) | | 200, the panel's version and address, the plugins in use, `public_address` (`mode`: `direct`, `proxy`, `tunnel` or the plugin's name; `url`; `domain`: the panel's name or `null`; `status` of its certificate: `waiting`, `active`, `failed` or `null`; `reason`; `server_addresses`), the server's figures, the number of live-event clients |
| `POST /server/restart` | `settings.manage` | `{}` | **202** `{"restarting": true}`: the backend stops and Docker starts it again within seconds; the web app, the connectors and the instances keep running. **409** while jobs run |
| `GET /metrics` | `instances.view` | | 200, the latest figures of the server and every instance, and the capacity estimate ([Metrics](#9-metrics)) |
| `GET /server/managed-subdomains` | `instances.view` | | 200, managed subdomains: `setting` (`MANAGED_SUBDOMAINS`), `linked`, `enabled` (Sudoo.sh offers them), `active`, `base_domain`, `company`, `limit`, `used`, `held` (the names this panel holds, for every server), `other_servers` (of those, the names other servers serve), `checked_at`, `error`, `pending_release`, `addresses` (the public addresses sent) |
| `POST /server/managed-subdomains/sync` | `settings.manage` | | 200, the same after comparing the instances with their names now; 409 when the panel is not linked |
| `GET /server/capacity` | `instances.view` | | 200, how many instances the server can run at once, how many run, the panel's own use, disk headroom ([Capacity](#capacity)); **503** before the first measurement |
| `GET /metrics/history?minutes=60` | `instances.view` | | 200, up to one hour of figures, in columns |
| `GET /instances/<name>/metrics?minutes=60` | `instances.view` | | 200, one instance's latest figures and history |
| `GET /instances/<name>/metrics/history?range=7d` | `instances.view` | | 200, one instance's figures over a longer range (`1h`, `6h`, `24h`, `2d`, `7d`, `30d`), from the figures kept on disk; `available` false and `reason` beyond `METRICS_HISTORY_DAYS` ([Metrics](#9-metrics)) |
| `GET /metrics/ranges` | `instances.view` | | 200, the instance chart's ranges, each with `available`, `reason` and `kept_days` |
| `GET /settings` | `settings.manage` | | 200, every setting ([Settings](#7-settings)) |
| `PATCH /settings` | `settings.manage` | `{"idle_hours": 4}` | 200, the settings |
| `DELETE /settings/<key>` | `settings.manage` | | **204**, back to the `.env` value |
| `POST /settings/test-email` | `settings.manage` | `{"to": "you@example.com"}` | 200 `{"sent_to"}`; 400 when e-mail is not set up, 502 with the mail server's answer when sending fails |
| `GET /settings/tunnel-switch` | `settings.manage` | | 200, the guided switch from the quick tunnel to your own domain: `step` (`idle`, `started`, `confirmed`), `token_set`, `token_problem` (never the token), `domain`, the panel's and every instance's `current_address` and `new_address`, `old_connectors`, and `can_start`, `can_confirm`, `can_cancel` |
| `POST /settings/tunnel-switch/start` | `settings.manage` | | 200, the same after starting the new connector next to the old ones; 409 with the reason (not on the quick tunnel, no usable token or domain, the connector did not start) |
| `POST /settings/tunnel-switch/confirm` | `settings.manage` | `{"confirm": true}` | 200, the same after saving `EXPOSURE=cloudflare-tunnel` (it applies at the panel's restart) and removing the old connectors; 409 when not started or the new connector is not running |
| `POST /settings/tunnel-switch/cancel` | `settings.manage` | | 200, back to `idle`: the new connector is stopped and the new names are freed; the old connectors were never touched |
| `GET /licence/text` | public | | 200, the licence agreement this release bundles: `version`, `effective`, `sha256`, `url`, `version_url`, `statements`, `summary_html`, `summary_ar_html`, `html` ([Administrator Guide](ADMIN_GUIDE.md#22-the-licence-agreement)) |
| `GET /licence` | signed in | | 200, `bundled_version`, `required_version`, `pending`, `update_needed`, `accepted` (the latest acceptance: version, time, who, declared use); with `settings.manage` also `history`: every acceptance with its address, browser and `synced_at`, and the installer's |
| `POST /licence/acceptances` | a super admin's session | `{"accepted": true, "version", "sha256", "use": "personal"\|"company"\|"service_provider", "on_behalf", "language"}` | **201**, the licence state; 400 when the version or SHA-256 is not the bundled text's, or a company use without `"on_behalf": true`. While acceptance is pending, every other endpoint answers a super admin's session with 403 |
| `GET /alerts?limit=50` | `audit.view` | | 200, the newest alerts first (1 to 200; the bell of the web app), see below |
| `GET /notifications` | a person signed in (not an API token) | | 200, the notification centre (the bell): alerts (with `audit.view`), pushes and builds of the branches the caller may see, newest first, each with the caller's own `seen`. Filters: `q`, `kind` (`alert`, `push_received`, `build_started`, `build_succeeded`, `build_failed`, `build_warning`; comma-separated), `project`, `since`, `until` (ISO 8601 or Unix time from 1970 to 9999, **422** otherwise), `seen` (`true`/`false`); `limit` 1 to 200 (default 50), `offset`. `meta`: `total`, `count`, `limit`, `offset`, `unseen` (whatever the filters), `kinds`, `my_projects` |
| `PUT /notifications/<id>/seen` | the same | | **204**, seen (for the caller only); 404 when the caller may not see it |
| `DELETE /notifications/<id>/seen` | the same | | **204**, unseen again; 409 for a standing notice |
| `POST /notifications/seen` | the same | `{}` or `{"before": <Unix time>}` | 200 `{"unseen"}`: everything (until `before`) seen |
| `DELETE /notifications/<id>` | the same | | **204**, deleted for the caller only; 409 for a standing notice |
| `DELETE /notifications?state=seen` | the same | | 200 `{"deleted"}`: every seen one deleted for the caller |
| `POST /alerts/test` | `settings.manage` | `{"channel": "email"}` or `{"channel": "webhook", "webhook": 1}` | 200 `{"alert", "sent_to"}` or `{"alert", "webhook", "status"}`, sent with the saved settings; **400** when there is nothing to send to (e-mail not set up, no recipient, the webhook has no address), **502** when the delivery failed, with the reason |
| `GET /events` | signed in | | the live event stream ([Live events](#8-live-events)) |
| `GET /mail-templates` | `mail.manage` | | 200, every e-mail the panel sends (below); `meta.mail_ready` says whether e-mail is set up |
| `GET /mail-templates/<key>` | `mail.manage` | | 200, one e-mail |
| `PUT /mail-templates/<key>` | `mail.manage` | `{"subject", "title", "body"}` | 200, the e-mail; **400** naming every problem: an unknown placeholder, one not written like `{{ name }}`, a block placeholder not alone on its line, a link that is not `https://`, `http://`, `mailto:` or a link placeholder, a missing required placeholder |
| `DELETE /mail-templates/<key>` | `mail.manage` | | **204**, back to the built-in text |
| `POST /mail-templates/<key>/preview` | `mail.manage` | `{"subject", "title", "body"}`, each optional (the current text) | 200, `{"subject", "html", "text", "problems"}` with sample values; with problems, the other fields are `null` |
| `POST /mail-templates/<key>/test` | `mail.manage` | as for preview | 200 `{"sent_to"}`: the preview sent to your own address, subject starting `[Test]`; 400 when e-mail is not set up or your account has no address, 502 when sending fails |

An e-mail as `GET /mail-templates` lists it ([Admin guide, E-mail templates](ADMIN_GUIDE.md#17-e-mail-templates)):

```json
{"key": "test", "name": "Test e-mail", "description": "...", "recipients": "...",
 "subject": "Sudoo.sh e-mail works", "title": "It works", "body": "Hello,\n\n...",
 "default": {"subject": "...", "title": "...", "body": "..."}, "customized": false, "changed_at": null,
 "changed_by": null, "placeholders": [{"name": "server", "description": "...", "kind": "text"}], "required": []}
```

`kind` is `text`, `link` (an address, usable as a link target) or `block` (drawn by the panel, alone on its line).
Keys: `sign_in_code`, `email_confirmation`, `sign_in_notice`, `invitation`, `alert`, `alert_digest`, `plugin_notice`, `test`.

An alert, as `GET /alerts` lists it and the `alert` live event carries it ([Admin guide, Alerts](ADMIN_GUIDE.md#16-alerts)):

```json
{"id": "3f9c2a1b7d4e", "key": "instance_down:shop-main", "type": "instance_down", "severity": "problem",
 "title": "shop-main is down", "text": "Instance shop-main is stopped, for 5 minutes now. ...", "hint": null,
 "details": [], "instance": "shop-main", "link": "/i/shop-main", "at": 1763366400.0, "last_at": 1763366400.0,
 "count": 1, "resolved_at": null, "delivery": ["e-mailed to 2 of 2 addresses", "webhook 1: delivered (HTTP 200)"]}
```

`type`: `job_failed`, `update_failed`, `backup_failed`, `instance_down`, `disk`, `memory`, `drift`, `public_link`,
`test`. `severity`: `problem`, `recovered` or `info`. `count` grows when the same alert repeats inside
`ALERT_QUIET_MINUTES` (it is not sent again); `last_at` is its latest time and the list's order. `link` is a path of
the web app. `resolved_at` is set when the problem is over. Webhooks are named by number, never by address.

### Accounts, roles and the audit log

| Method and path | Permission | Body | Answer |
| :--- | :--- | :--- | :--- |
| `GET /roles` | signed in | | 200, `{"roles": [{"name", "label", "description", "permissions"}], "permissions": {"<name>": "<what it allows>"}}` |
| `GET /users` | `accounts.manage` | | 200, accounts (below), each with `second_factor_required` (`REQUIRE_SECOND_FACTOR` applies to it), `sub_address_of` (the address whose inbox it shares, when it was marked under `SUB_ADDRESS_POLICY=flag`; else `null`) and `sub_address` (`true` when it is marked or its address is a sub-address in `SUB_ADDRESS_DOMAINS`, whatever the policy: the Accounts page's **Sub-addresses** tab) |
| `POST /users` | `accounts.manage` | Only when `INVITATION_PASSWORD_FALLBACK` allows it (by default while e-mail is not set up; otherwise invite). `{"email", "role"}` required; optional `first_name`, `last_name`, `phone`, `name` (made from the e-mail address when absent), `password` (generated when absent), `must_change_password` (default `true`) | **201**, the account with its `password`, shown once |
| `GET /invitations` | `accounts.manage` | | 200, invitations (`id`, `email`, `first_name`, `last_name`, `role`, `invited_by`, `sent_count`, `expired`, `invited_at`, `sent_at`, `expires_at`); `meta`: `mail_ready`, `password_allowed` (`POST /users` is allowed: `INVITATION_PASSWORD_FALLBACK`), `invitation_hours` |
| `POST /invitations` | `accounts.manage` | `{"email", "role"}` required; optional `first_name`, `last_name`, `github_login` | **201**, the invitation; the link is e-mailed (never returned). The account gets exactly this role when it accepts (`client` makes a client account, which reaches only the projects it is made a client of). 400 when e-mail is not set up, 429 beyond `INVITATIONS_PER_HOUR` |
| `POST /invitations/<id>/resend` | `accounts.manage` | | 200, the invitation, with a new link and expiry (the old link stops working). 400 for an invitation that cannot be accepted (below): revoke it and invite again |
| `DELETE /invitations/<id>` | `accounts.manage` | | **204**: the link stops working |
| `POST /invitation` | public | `{"token"}` (the part of the link after `#`) | 200, `{"email", "first_name", "last_name", "role", "role_label", "invited_by", "expires_at", "second_factor_required"}`; **410** for a used, replaced, revoked or expired link (counted like a wrong password), and for an invitation that names no known role, or a client's projects with a role other than `client` (it never becomes an account; audit-logged) |
| `POST /invitation/accept` | public | `{"token", "password", "first_name"}`; optional `last_name`, `phone` | **201**, signed in (as `GET /session`; `restricted: "second_factor"` when one is required); the link is used up. **410** as for `POST /invitation` |
| `PATCH /users/<name>` | `accounts.manage` | any of `role`, `first_name`, `last_name`, `email`, `phone` (`""` clears one), `running_limit` (the most non-production instances this person runs at once: a number 0 to 1000, 0 for no limit, `null` for `MAX_RUNNING_NON_PRODUCTION_PER_USER`; 400 otherwise); also for your own account | 200, the account; a new role ends its sessions |
| `POST /users/<name>/password` | `accounts.manage` | `{"confirm_password"}` (the caller's own), plus `{"password", "must_change_password"}` to choose one | 200, `{"password"}`, shown once; the account's sessions end. Needs a fresh second-factor check of the caller (403 without one or without a second factor), see "Sensitive routes" below |
| `DELETE /users/<name>/second-factors` | `accounts.manage` | `{"confirm_password"}` | **204** (the same fresh check as above): removes the account's second factors and recovery codes (a lost phone) and signs it out |
| `DELETE /users/<name>` | `accounts.manage` | | **204** |
| `POST /users/<name>/disable` | `accounts.manage` | `{"reason": "..."}` (required, up to 300 characters; 400 without it) | 200, `meta.changed` is false when it was already disabled (nothing changed, no reason kept); the account with `disabled`, `disabled_at`, `disabled_by`, `disabled_reason`: it cannot sign in, its sessions end and the API tokens it owns are refused (403). 400 for your own account and for the last active super admin; only a super admin changes a super admin |
| `POST /users/<name>/enable` | `accounts.manage` | `{"reason": "..."}` (required, up to 300 characters; 400 without it) | 200, the account, enabled again; the audit log keeps both reasons. `meta.changed` is false when it was already enabled (nothing changed, no reason kept) |
| `POST /access-requests` | public | `{"email", "first_name", "last_name"}` | **202**, always `{"received": true}`: the same for an allowed or other domain, a known address, a throttled one, or the feature off (`ACCESS_REQUEST_DOMAINS`). A confirmation link is e-mailed only when a request was made |
| `POST /access-requests/confirm` | public | `{"token"}` | 200 and the request waits for an administrator; 400 for a wrong, used or old link (48 hours), counted against the caller's address like wrong passwords |
| `GET /access-requests` | `accounts.manage` | | 200, confirmed requests newest first (`id`, `email`, `first_name`, `last_name`, `status` pending, approved or rejected, `reason`, `role`, `decided_by`, `requested_at`, `confirmed_at`, `decided_at`); `meta`: `domains`, `enabled`, `awaiting_confirmation` (how many requests have not been confirmed by e-mail yet: a count only, no names and no action) |
| `POST /access-requests/<id>/approve` | `accounts.manage` | `{"role"}` (required: no role is given by default) | 200: an invitation with that role is e-mailed (same limits as `POST /invitations`; only a super admin approves `super_admin`). 409 when already decided |
| `POST /access-requests/<id>/reject` | `accounts.manage` | `{"reason"}` | 200; the reason is required and stays in the list; the person is not e-mailed. 409 when already decided |
| `GET /audit?limit=200&offset=0&sort=-ts&...` | `audit.view` | | 200, audit-log entries (`ts`, `user`, `ip`, `event`, `ok`, `instance`?, `detail`?, `project`?, `branch`?, `target`?, `support`), `limit` (1 to 2000) from `offset`, sorted by `sort` (`ts`, `user`, `event`, `instance`, `ip` or `ok`; a leading `-` for descending, the default `-ts`). Filters: `user`, `event`, `instance`, `ip`, `target` (exact), `ok` (`allowed` or `refused`), `since` and `until` (ISO 8601 or Unix time from 1970 to 9999, **422** otherwise; `until` excluded), `project` and `branch` (a branch needs its project), `q` (text in any field). `meta`: `total`, `limit`, `offset`. An entry names the project and branch of its instance, or of the project it changed; older entries are found by the instances the project and branch have now. `target` is the account an entry is about: the user name of the account created, changed, disabled, enabled, reset, unlinked or deleted, or the e-mail address of an invitation or access request (never a password, link or code) |
| `GET /audit/facets` | `audit.view` | | 200, `users` and `events` found in the log, `projects` (`id`, `name`), `export_max_rows` (`AUDIT_EXPORT_MAX_ROWS`) |
| `GET /audit/export?format=csv` | `audit.view` | | 200, the entries the same filters and `sort` choose, as a file: `format` `csv` (UTF-8 with a byte order mark; a cell that starts with `=`, `+`, `-` or `@` is prefixed with `'`) or `xlsx`. Columns: time (UTC), user, event, allowed, project, branch, instance, address, detail, account (the `target`). At most a year (`since` defaults to a year before `until`; 400 for a longer range) and `AUDIT_EXPORT_MAX_ROWS` entries; headers `X-Total-Count` (matching) and `X-Exported-Count`. Each export is itself audit-logged (`audit log exported`) |

`role` is one of `super_admin`, `admin`, `maintainer`, `developer`, `viewer`. Only a super admin creates, changes,
resets or deletes super admins (403 otherwise).

| Rule | Answer when broken |
| :--- | :--- |
| `email` is required for a new account | 400 "Enter the person's e-mail address: they sign in with it." |
| No two accounts share an e-mail address (compared without case) | 400 "Another account already uses this e-mail address." |
| With `SUB_ADDRESS_POLICY=refuse`, no sub-addressed address (`name+tag@`), and no address that reaches the same inbox as an existing account | **422**, `code` `sub_address_tag` (with `base`: the address without the tag) or `sub_address_shared`. The same for `POST /invitations`, `POST /invitation/accept`, `POST /projects/<id>/clients`, `POST /access-requests/<id>/approve`, `PATCH /account` and the e-mail code set-up. `POST /access-requests` answers 422 `sub_address_tag` for a tagged address, and its usual 202 (no e-mail) for one that shares an inbox. Every refusal is audit-logged (`refused: sub-addressed e-mail`) |
| A typed `password` follows the [password rules](USER_MANUAL.md#password-rules) | 400, `detail` names the rule, for example "The password contains a sequence such as 12345 or qwerty. Choose another one." |
| The last super admin stays a super admin and cannot be deleted | 400 "The last super admin must stay a super admin." or "The last super admin cannot be deleted." |
| Nobody deletes their own account or sets their own password here | 400; use `PUT /session/password` for your own password |

`PATCH /users/<name>` works on your own account too, including your role; a new role ends your sessions as well,
so you sign in again. `name` is the account's user name: 3 to 32 lower-case letters, digits, dots, dashes and
underscores, starting with a letter. When it is left out, it is made from the e-mail address
(`jane.doe@example.com` gives `jane.doe`, then `jane.doe-2` when that is taken).

The password: without `password` one is generated and `must_change_password` is always `true`. With a typed
`password`, `must_change_password: false` lets the owner keep it. While `must_change_password` is `true` the
owner's session is restricted until they choose their own ([10](#10-signing-in-from-a-web-app)).

```
POST /api/v1/users  {"email": "sam@example.com", "role": "maintainer", "first_name": "Sam", "last_name": "Lee"}
  -> 201 {"data": {"name": "sam", "email": "sam@example.com", "must_change_password": true, ...,
                   "password": "generated-and-shown-once"}}

POST /api/v1/users/sam/password  {"password": "green tea at 7 on the balcony", "must_change_password": false}
  -> 200 {"data": {"password": "green tea at 7 on the balcony"}}
```

An account:

```json
{
  "name": "sam", "display_name": "Sam Lee",
  "first_name": "Sam", "last_name": "Lee", "email": "sam@example.com", "phone": null,
  "role": "maintainer", "role_label": "Maintainer",
  "last_sign_in_at": "2026-11-12T08:01:10Z", "password_changed_at": "2026-11-01T09:12:44Z",
  "must_change_password": false, "second_factors": ["totp"],
  "links": {"self": "/api/v1/users/sam"}
}
```

### API tokens, backups and GitHub

| Method and path | Permission | Body | Answer |
| :--- | :--- | :--- | :--- |
| `GET /tokens` | `tokens.manage` | | 200, API tokens (never their secrets) |
| `POST /tokens` | `tokens.manage` | `{"name", "scope", "mcp"?}` (`read`, `instances`, `developer`, `write`, `orders.write`, `support.ask` or `support.read`) | **201**, with `token` and `signing_secret`, shown once. `"mcp": true` also lets it in at `/mcp`, there without a signature (default `false`). Created by a token, the new token acts for the same account (403 when that account no longer exists) |
| `DELETE /tokens/<id>` | `tokens.manage` | | **204**, revoked |
| `GET /backups` | `backups.manage` | `?instance=<name>`, `?project=<id>` optional | 200, backups, newest first (below); `instance` keeps those taken from that instance, `project` those of the project's instances (the ones it has now). The project's access applies either way: those of a hidden project or branch are not listed |
| `GET /backups/<file>` | `backups.manage` | | the zip (`dump.sql`, the filestore, `manifest.json`) |
| `DELETE /backups/<file>` | `backups.manage` | `{"confirm_production": true}` for a production instance's backup | **204**. **409** with `"code": "backup_newest"` for the newest backup of its instance and database (never deleted by hand), or `"backup_too_new"` (with `"hours"` and `"deletable_at"`) for one younger than `BACKUP_DELETE_PROTECT_HOURS`. A production instance's backup also needs a fresh "Confirm it's you" check (**403** `"confirm_required"` otherwise), so an API token cannot delete it. `GET /backups` gives each backup's `"production"` and `"delete_refusal"` (null, or the code, detail, hours and deletable_at a deletion would get). |
| `GET /backups/keep-policy` | `backups.manage` | | 200, what local retention keeps: `retention` (`BACKUP_RETENTION`), `production` and `other` (`daily`, `weekly`, `monthly`: how many of each are kept), `week_start`, `manual_days`, `safety_days` (`production`, `other`) |
| `GET /instances/<name>/restore-to-new` | `instances.restore` | | 200, where a backup of the instance may go as a new instance: `available`, `reason` (why not), `name` (the suggested name, `RESTORE_TO_NEW_NAME`), `branch` (the instance's), `branches` (`name`, `stage`, `problem`: the instance's branch first, then the project's branches of the stages `RESTORE_TO_NEW_STAGES` names, among those the caller may create and restore in) |
| `POST /instances/<name>/restore-to-new` | `instances.restore`; `instances.create` and `instances.restore` in the target branch; `backups.manage` for another instance's backup | `{"file", "branch"?, "name"?, "confirm_production"?}` | **202**, the new instance's creation job (`Content-Location`: the new instance). The instance the backup comes from is not touched. 400: a branch whose stage is not allowed, or production without `"confirm_production": true`; 409: another Odoo series, `RESTORE_TO_NEW_INSTANCE` off, or the limits. The new instance's `from_backup` (`file`, `instance`, `taken_at`) says which backup it came from |
| `GET /projects/<id>/backup-schedule` | `instances.view` in the project | | 200, `{"server"` (each stage's `BACKUP_SCHEDULE_*`), `"own"` (the project's, `null`: inherit), `"effective"` (per stage: `value`, `source`), `"floor"` (the least often it may choose), `"order"`, `"can_change"`, `"changed_by"`, `"changed_at"}` |
| `PUT /projects/<id>/backup-schedule` | `projects.manage` in the project | `{"schedule"}`: `daily`, `12h`, `8h`, `6h`, `4h`, `3h`, `2h`, `1h`, or `null` to inherit | 200, as above; 400 for a value less often than the server's; audit-logged |
| `GET`/`PUT /projects/<id>/branches/<branch>/backup-schedule` | as above, in the branch | `{"schedule"}` | 200, the same for a branch, with `stage`, `effective` (`value`, `source`), `ignored`, `floor` and `daily_time`; 400 for a value less often than the project's |
| `GET /backup-storage` | `backups.manage` | | 200, `{"entitled", "encrypt", "bandwidth_kbps", "kinds", "keep_days", "destinations": [{"name", "label", "last"}], "available"}` |
| `POST /backup-storage/<dest>/test` | `offsite.configure` | | 200, `{"ok", "steps", "error", "reason"}` (`reason`: `full`, `unreachable` or `error`); 403 without the plan's off-site backups |
| `GET /backup-storage/<dest>/copies` | `backups.manage` | `?instance=<name>` optional | 200, the copies, newest first: `{"file", "instance", "database", "kind", "size_bytes", "created_at", "encrypted", "destination"}` (only those the caller manages as backups: an instance's own copies in that instance, any other copy, such as one of a deleted instance whose name another instance has now, in the project and branch it was taken in; 404 for the others on verify, delete and `restore-from-storage`); 502 when the destination fails |
| `POST /backup-storage/<dest>/copies/<file>/verify` | `backups.manage` | | 200, `{"ok", "sha256", "size", "error", "reason", "notice"}`: downloaded, checked against the SHA-256 the panel recorded and decrypted. `notice` (a text, else `null`): the copy is from before the panel recorded copies, so it was checked against the checksum stored beside it |
| `DELETE /backup-storage/<dest>/copies/<file>` | `offsite.delete` | `{"confirm_production": true}` for a production instance's copy | **204**, the copy and its checksum deleted; audit-logged. The rules of `DELETE /backups/<file>` apply: the newest copy of each instance is kept, younger ones are refused, production needs the confirmation. The copies list gives `"production"` and `"delete_refusal"` too. |
| `GET /offsite` | `backups.manage` | | 200, `{"enabled", "provider", "configured", "active", "location", "endpoint", "other_stages", "kinds", "public_key", "fingerprint", "last_scan"}` (never the secret) |
| `GET /offsite/public-key` | `backups.manage` | | the public signing key, `sudoo-offsite-signing.pub.pem` |
| `POST /offsite/test` | `offsite.configure` | | 200, `{"provider", "location", "steps"}`: a test file written, read back, listed and deleted with the saved settings of the chosen storage; 502 with the storage's reason |
| `POST /offsite/scan` | `backups.manage` | | 200, `{"found", "missing"}`: the bucket's list read again |
| `GET /offsite/copies` | `backups.manage` | | 200, off-site copies, newest first: `{"id", "instance", "stage", "kind", "stamp", "created", "production", "status", "reason", "size", "files", "provider" (`s3`, `sftp`, `webdav` or `gdrive`: the storage it is in), "location", "uploaded_at", "verified_at", "verified_with", "job", "found_in_bucket"}`; `status` is `uploading`, `stored`, `verifying`, `verified` or `failed` |
| `POST /offsite/copies` | `backups.manage` (in the backup's instance) | `{"backup"}`: the file name of a backup on this server | **202**, the job that copies it now to the chosen storage ("Copy now"); 409 when it has a copy already or the storage is not set up |
| `GET /offsite/copies/<id>/files/<file>` | `backups.manage` | | the file, downloaded from the copy's storage and checked against its recorded size and SHA-256 first; audit-logged |
| `POST /offsite/copies/<id>/verify` | `backups.manage` | `{"public_key"}` optional (PEM, a key kept off the server) | **202**, the job that downloads and checks the copy; with a key that did not sign the copy, the job fails and the copy's status stays as it was |
| `POST /offsite/copies/<id>/retry` | `backups.manage` | | **202**, the job that copies a failed copy again from the backup on the server; 409 when that backup is gone, or when the copy did not fail |
| `POST /offsite/copies/<id>/restore` | `offsite.restore` and `instances.restore` | `{"instance"}` (default: the copy's), `{"public_key"}` optional, `"confirm_production": true` for a production instance | **202**, the job: download, check (fails closed), then the usual restore with Rollback |
| `DELETE /offsite/copies/<id>` | `offsite.delete` | `"confirm_production": true` for a copy of a production instance, which also asks to "Confirm it's you" | **204**; 409 for the newest good copy of an existing instance (and `backup_too_new` for one younger than `BACKUP_DELETE_PROTECT_HOURS`) |
| `GET /deploy-keys` | `github.manage` | | 200, deploy keys |
| `POST /deploy-keys` | `github.manage` | `{"repo"}` | **201**, the public key and the GitHub page to add it on |
| `DELETE /deploy-keys/<owner>/<repo>` | `github.manage` | | **204** |
| `GET /push-messages` | `github.manage` | | 200, Instant updates: the repositories with a deploy key, with Instant updates or of a project (a project's only with `projects.manage` in it, for all four calls): `{"repo", "name", "set_up", "address", "address_changed", "state", "via", "last_push", "last_refused", "missed", "check_minutes", "page_url", "status", "problem"}`. `status`: `connected`, `unfinished` or `attention`, then with `problem`: `unread` (GitHub refuses the code), `refused`, `missed` or `address`. `state`: `off`, `waiting` (no message yet), `ready` (the first message came), `working` (pushes arrive; `via`: `repository`, `app` or `shared`), `missed` (a check found a change no message announced) or `failing` (the last message was refused). `last_refused.reason`: `signature`, `repository`, `too_large`, `too_old`, `unreadable`, `too_many` or `branch_exists`. `meta.address_may_change`. Never a secret |
| `POST /push-messages` | `github.manage` | `{"repo"}` | **201**, the same with `secret` (shown only in this answer) and `new_page_url`; 409 when it is set up already |
| `POST /push-messages/<owner>/<repo>/secret` | `github.manage` | | 200, a new `secret`, shown once; the old one stops working at once |
| `DELETE /push-messages/<owner>/<repo>` | `github.manage` | | **204** |
| `POST /repository-setup` | `github.manage` | `{"repo"}`: any address of the repository | 200, how it is connected and what each way needs; nothing is created. `{"repo", "name", "way" (`github`, `key` or null), "step" (`choose`, `github`, `key`, `messages` or `done`), "started", "reading": {"ok", "reason"}, "github": {"action", "url", "possible", "app_owner", "owner_type", "public"}, "instant", "key": {"public_key", "page_url"}, "messages"}`; `meta`: `check_seconds`, `check_minutes`. For a project's repository all six calls need `projects.manage` in it |
| `GET /repository-setup/<owner>/<repo>?check=` | `github.manage` | | 200, the same, as remembered; `check=true` asks GitHub now |
| `POST /repository-setup/<owner>/<repo>/way` | `github.manage` | `{"way": "github" \| "key"}` | 200, the same. What works now keeps working until the new way does; 409 when the way is not possible |
| `POST /repository-setup/<owner>/<repo>/key` | `github.manage` | | **201**, another key instead of the one GitHub has not accepted; 409 when the panel can read the repository |
| `POST /repository-setup/<owner>/<repo>/messages` | `github.manage` | `{"new_secret"?}` | **201**, the same with `messages.secret` (shown only in this answer); 409 when set up already and `new_secret` is not true |
| `DELETE /repository-setup/<owner>/<repo>` | `github.manage` | | **204**, ends the setup; what works stays, a key GitHub never accepted is deleted; 404 when none is open |
| `GET /repositories/branches?url=` | `instances.view` | | 200, `{"branches", "default"}`; through the GitHub App's API when it covers the repository; 400 with what keeps the server from the repository (below). The repository of a project that the caller does not see is answered as one that does not exist, here and in the row below |
| `GET /repositories/access?url=&branch=` | `instances.view` | | 200, whether the server can read the repository and each submodule, and how (`via`: `deploy-key`, `github-app` or `public`); a line that cannot be read has `problem` and, when the GitHub App explains it, `fix` (below); `refused` (`true`) on a submodule the panel does not download, with the reason in `problem`; `meta.can_manage_keys`, `meta.github_app` |
| `GET /github/app` | `github.manage` | | 200, `{"connected", "app", "trigger_running", "expected_hook_url", "deploy_keys"}`; `meta.can_manage` (below). The installations are read from GitHub first when the last reading is more than a minute old |
| `POST /github/app/manifest` | `settings.manage` | `{"organization", "create_repositories"?, "repository_guard"?, "public"?}` (`public`: an app that repository admins can install, without Members and not together with the two others; empty organisation: the personal account; `create_repositories`: also Administration: write; `repository_guard`: also what the [repository guard](#repository-guard) needs) | 200, `{"action", "manifest", "state"}`: post `manifest` as a form field to `action` from the browser; the state is kept in the session for one hour |
| `POST /github/app` | `settings.manage` | `{"code", "state"}` from GitHub's redirect to `/github/app/created` | **201**, the app; 400 when the state does not match the session's or the code expired |
| `DELETE /github/app` | `settings.manage` | | 200, `{"settings_url", "installations"}`: GitHub pages to uninstall and delete the app; the panel forgets its credentials |
| `POST /github/app/installations` | `settings.manage` | `{"installation_id"}` from GitHub's redirect to `/github/app/installed`, or `{"account"}`: accept the app's installation on this account | **201**, the installation, after GitHub confirms it; 409 for an `installation_id` on another account than the app's owner |
| `POST /github/app/installations/sync` | `settings.manage` | | 200, the [accepted installations](ADMIN_GUIDE.md#whose-installations-count) as they are on GitHub now |
| `DELETE /github/app/installations/<id>` | `settings.manage` | | **204**, forgotten by the panel (uninstall it on GitHub too) |
| `GET /github/repositories?q=` | `instances.create` | | 200, every connected repository the caller may see, through the app or with a deploy key, newest push first, filtered by words of `q` (at most 200, `meta.total` counts all). One of a project only for people who see the project; one without a project that the app does not list only with `github.manage`, and any without a project only with a panel role's `projects.manage` while `REPOSITORIES_WITHOUT_PROJECT` is `project_managers` ([below](#repositories-without-a-project)). `meta.connected` (an app is), `meta.complete` (`false`: GitHub had not answered everything within `REPOSITORY_LIST_WAIT_SECONDS`; ask again), and `meta.installations` (`[{"account", "settings_url"}]`: where to choose on GitHub which repositories the app may read) |

The GitHub App in `GET /github/app` (`app` is `null` while none is connected; secrets are never returned):

```json
{"id": 123456, "slug": "sudoo-sh-panel-3f9a", "name": "Sudoo.sh panel-3f9a", "client_id": "Iv23li...",
 "owner": {"login": "acme", "type": "Organization"}, "created": 1794441612,
 "hook_url": "https://panel.example.com/hooks/github-app",
 "settings_url": "https://github.com/organizations/acme/settings/apps/sudoo-sh-panel-3f9a",
 "install_url": "https://github.com/apps/sudoo-sh-panel-3f9a/installations/new",
 "public": false, "only_owners": ["private", "members"],
 "installations": [{"id": 777, "account": "acme", "account_type": "Organization", "repository_selection": "all",
                    "settings_url": "https://github.com/organizations/acme/settings/installations/777",
                    "suspended": false, "added": 1794441700}]}
```

`only_owners` says why someone who only manages a repository cannot add the app to it: `private`, or a permission for which
GitHub wants an owner of the organisation. An installation accepted for a repository has `accepted`: `{"by", "for", "at"}`.

Both repository checks also read the app's installations from GitHub when the last reading is more than a minute
old, so installations made on GitHub itself count at once. When a repository cannot be read and an app is connected,
`problem` (and the 400's `detail`) says what applies, and the access report's line carries `fix`:

```json
{"url": "https://github.com/acme/erp", "role": "main", "ok": false,
 "problem": "The GitHub App is not installed on acme. Install it there and give it this repository.",
 "fix": {"reason": "not_installed", "url": "https://github.com/apps/sudoo-sh-panel-3f9a/installations/new",
         "label": "Install on acme"}}
```

`reason` is `app_owned_elsewhere` (the app is private and belongs to another account, so it can never be installed on
the repository's owner; `url` is the panel's `/github`), `not_installed`, `suspended`, `not_selected` (installed, but
the repository is not among the selected ones; `url` is the installation's settings on GitHub) or `not_found`
(`url` and `label` empty). Without an app, `fix` is `null` and `problem` advises a deploy key.

A repository in `GET /github/repositories`:

```json
{"full_name": "acme/sales", "url": "https://github.com/acme/sales", "private": true, "default_branch": "main",
 "description": "Sales customisations", "pushed_at": "2026-11-12T08:30:00Z", "account": "acme",
 "connected_by": "github-app", "status": "connected", "can_connect": true, "project": {"id": "sales", "name": "Sales"}}
```

`connected_by` is `github-app`, `deploy-key` or `public`; `private` and `default_branch` are `null` when only GitHub's app could
tell them (`GET /repositories/branches` tells the default branch). `project` is the one that uses it, or `null`. Keys,
secrets and webhook addresses are never in this answer.

#### Repositories without a project

`REPOSITORIES_WITHOUT_PROJECT` says who sees and uses the repositories that no project has: `creators` (the default: whoever
the endpoint's own permission allows) or `project_managers` (only people whose panel role has `projects.manage`; the right
in one project is not enough). With `project_managers`, for everyone else:

* `GET /github/repositories`, `/deploy-keys` and `/push-messages` leave them out, and `meta.installations` is empty;
* the endpoints that take a repository (`/repositories/*`, `POST /instances`, the actions `connect-repository` and
  `add-submodule`, `POST /projects/<id>/connect-repository`, `/deploy-keys`, `/push-messages`, `/repository-setup`, `/products`)
  answer 404 `This repository does not exist, or you may not use it.` before reading anything. The answer is the same for a
  repository without a project, one of a project the caller does not see, and one that does not exist. `POST /instances`
  checks each of its `apps` too; the apps of `FRAPPE_OFFERED_APPS` are open to everyone who may create such an instance;
* `repository` of a product made from one is `null`.

When GitHub refuses or cannot be reached, these endpoints answer 502 with GitHub's message (never 401, which would
mean the caller's own session ended).

A backup in `GET /backups` (`created` in Unix seconds, `size` in bytes):

```json
{"file": "sales-main__sales_main__20261112-000012__daily.zip", "instance": "sales-main", "db": "sales_main",
 "stamp": "20261112-000012", "kind": "daily", "size": 48213504, "created": 1794441612.4,
 "version": "19.0", "series": "19.0", "edition": "community", "revision": "9f2c4e1...", "comment": null}
```

`revision` is the commit the instance's code was at when the backup was taken, `comment` what was given with **Back
up now** (`null` for backups without them). An instance lists its own backups with both too.

`version` and `edition` come from the backup's `manifest.json` (`null` when it does not say; backups of earlier
versions of Sudoo.sh have no `edition`). `series` is the Odoo release the database belongs to (`"17.1"` for
`saas~17.1`): a backup only goes into an instance of the same series, and an Enterprise backup only into an
Enterprise instance.

`kind` is one of:

| `kind` | Taken | Kept |
| :--- | :--- | :--- |
| `manual` | The `backup` action (**Back up now**); also every file of earlier versions, which have no kind in their name | Until deleted |
| `daily` | Once a day for each instance used since its last daily backup | Only the latest per instance; removed with the instance |
| `hourly` | Every N hours (`BACKUP_SCHEDULE_*`, or a project's or branch's backup schedule) for each instance used since its newest hourly or daily backup | The newest `BACKUP_KEEP_HOURLY` per instance; removed with the instance |
| `deletion` | Before an instance is deleted | Until deleted |
| `before-restore` | At the start of a `restore` action | Only the latest per instance, for `ROLLBACK_HOURS`; removed with the instance |
| `before-rollback` | At the start of a `rollback` action | Only the latest per instance, for `ROLLBACK_HOURS`; removed with the instance |
| `before-repair` | Before the panel recreates a database container that was changed outside the panel (`repair`) | Only the latest per instance; removed with the instance |
| `before-update` | Before an `update` or `update-submodules` job (also an automatic one) changes the code, when `SAFE_UPDATES` is on; for a paused instance only when modules will be upgraded | The newest `BACKUPS_KEEP_BEFORE_UPDATE` (3) per instance and database, older ones only after `BACKUP_DELETE_PROTECT_HOURS` (audit-logged; one kept for a restore by hand when an automatic rollback failed); removed with the instance |

To restore a backup into an instance (its own, or another instance's), use the `restore` action; to start a new
instance from one, `from_backup` of `POST /instances` ([below](#instances-jobs-and-actions-in-detail)).

### Plugins and the marketplace

What the **Plugins** page uses ([Marketplace](MARKETPLACE.md)). The panel talks to the hub itself, with its own
signed requests; callers of these endpoints never need a hub account or key. When the hub cannot be reached, the
`/marketplace/...` endpoints answer **503** with a sentence saying so, and the `/plugins` endpoints keep working. A
hub refusal is passed on as **409** (404 for something that does not exist) with the hub's reason in plain words,
for example that the panel must be linked first. With `MARKETPLACE=off` the `/marketplace/...` endpoints and
installing answer **409**.

| Method and path | Permission | Body | Answer |
| :--- | :--- | :--- | :--- |
| `GET /plugins` | `plugins.view` | | 200, the installed plugins: `id`, `name`, `version`, `tier`, `publisher` and `icon_url` (as the store gives them, never the package's own claim; null when not known), `permissions`, `requires`, `enabled`, `status` (`active`, `disabled`, `modified`, `blocked`, `switched_off`, `unlicensed`), `loaded`, `restart_pending`, `licence` (`state`, `standing`, `expires_at`, `grace_until`, `phase`: `active`, `expiring`, `grace`, `ended`, `no_lease`, `unlicensed`; null for free plugins), `latest_version`, `update_available`; `meta.restart_pending` |
| `GET /plugins/work` | `plugins.view` | | 200, the plugin jobs that wait or run now, oldest first: `[{"plugin", "restarts", "job"}]`; `restarts` says whether the panel restarts afterwards |
| `GET /plugins/notices` | `plugins.view` | | 200, banners: `[{"plugin", "kind", "level", "text", "date"}]` for licences ending, in grace or ended, changed files, and the hub refusing the panel |
| `GET /health` | `plugins.view` | | 200, `{"status": "ok" \| "degraded", "problems": [{"kind", "key", "title", "detail", "level", "since", "last", "count"}], "plugins": [{"group", "name", "label", "failures", "stage", "error", "disabled", "since", "last"}]}`: settings with wrong values (`kind` `config`), plugins that failed or were switched off (`plugin`), parts that did not start (`startup`), background jobs that keep failing (`background`). Errors are cleaned of secrets ([ADMIN_GUIDE](ADMIN_GUIDE.md#when-something-fails)) |
| `POST /health/plugins/<group>/<name>/enable` | `settings.manage` | | 200; switches a plugin that was switched off after failing on again (loaded again at its next use); audit-logged. 404 when it has not failed |
| `POST /plugins` | `settings.manage` | `{"id": "com.sudoo.smtp", "version": "1.2.0"}` (version optional: the newest); `"turn_on": true` also turns on a visual effect or a colour plugin, which are otherwise installed off | **202**, the job (kind `plugin-install`); the backend restarts when it has finished (once, after the last plugin job). Another plugin's job is waited for. **409** while a job for the same plugin waits or runs, while instances' jobs run, or when that version is installed |
| `POST /plugins/<id>/update` | `settings.manage` | `{}` | **202**, the job installing the newest version |
| `POST /plugins/<id>/disable` | `settings.manage` | `{}` | 200, the plugin; the backend restarts without it. **409** when another installed plugin needs it |
| `POST /plugins/<id>/enable` | `settings.manage` | `{}` | 200, the plugin; the backend restarts with it. **409** when its files were changed |
| `DELETE /plugins/<id>` | `settings.manage` | `{"confirm": "<id>"}` | **202**, the job: backs up the panel's data, removes the plugin, restarts |
| `GET /plugins/<id>/settings` | `settings.manage` | | 200, the settings the plugin declares with their values (a secret says only `is_set`, and `ask_again` when its saved value was for an address and must be entered again), `projects`, `hosts` (with `changed`, and `was`: what was approved before), `missing` and `ready` |
| `PATCH /plugins/<id>/settings` | `settings.manage` | `{"settings": {"model": "x", "api_key": null}}` | 200, the same. `null` is the default, or removes a secret. A secret asks for "Confirm it's you" |
| `PUT /plugins/<id>/projects` | `settings.manage` | `{"all": false, "projects": ["<id>"]}` | 200, the same: where the plugin is on |
| `PUT /plugins/<id>/hosts/<name>` | `settings.manage` | `{"approved": true, "fingerprint": "<from GET>"}` | 200, the same. Approving asks for "Confirm it's you" |
| `GET /projects/<id>/ask-ai/<kind>/<target>` | `instances.view` in the branch | | 200, `available`, `reason`, `helper`, `sent_to` and the `latest` question. `kind`: `build` (its id), `check` (`<build>.<check>`) or `instance` (its name) |
| `POST /projects/<id>/ask-ai/<kind>/<target>` | a signed-in person with `instances.logs` and the level of `ASK_AI_WHO` in the branch, and for `instance` with `instances.logs` in that instance; no API token | `{"question"?, "language"?}` | **202**, the question. A refusal has a `code`: `role`, `off`, `no_plugin`, `project_off`, `not_ready`, `not_failed`, `busy`, `person`, `questions`, `budget` |
| `GET /ask-ai/questions/<id>`, `POST /ask-ai/questions/<id>/cancel` | as asking | | 200, the question: `status`, `reason`, `step`, `answer`, `usage` |
| `GET /ask-ai/usage` | `settings.manage` | | 200, this month's questions and tokens of each plugin, with the limits |
| `GET /visual-effects` | `plugins.view` | | 200, the visual effects ([PLUGINS](PLUGINS.md#10-visual-effects)), installed ones first, then those the marketplace offers: `id`, `name` (`en`, `ar`), `version`, `publisher`, `tier`, `installed`, `on`, `status` (`showing`, `off`, `not_allowed`, `refused`, `out_of_season`, `behind`: another effect shows; `available`: `POST /plugins` turns it on; `marketplace`: buy or update it there first), `show` (`dates` or `always`), `strength`, `effect` (its description, or null when it is not known before installing) and `images`; `meta`: `allowed` (`VISUAL_EFFECTS`), `marketplace` (whether it was reached) |
| `GET /visual-effects/current` | anyone signed in, except clients | | 200, the effect that shows now: `id`, `revision`, `effect`, `images` (name to address), `strength`, `limits` (`particles`, `frame_ms`, `min_fps`, `snow`, `balls`, `grains`); **404** when none shows |
| `PATCH /visual-effects/<id>` | `settings.manage` | `{"show": "dates" or "always", "strength": 10 to 150}`, either or both | 200, the effect; audit-logged. **404** when it is not installed |
| `GET /visual-effects/<id>/images/<name>` | anyone signed in, except clients | | 200, a PNG picture of the effect that shows (of any installed effect with `plugins.view`) |
| `GET /colours` | `plugins.view` | | 200, the colour plugins ([PLUGINS](PLUGINS.md#11-colour-plugins)), installed ones first, then those the marketplace offers: `id`, `name` (`en`, `ar`), `version`, `publisher`, `tier`, `installed`, `on`, `status` (`showing`, `off`, `not_allowed`, `refused`, `behind`: another one shows; `available`; `marketplace`), `dark` and `light` (its strength in percent) and `colours` (its description, or null when it is not known before installing); `meta`: `allowed` (`COLOUR_PLUGINS`), `marketplace`. The one that shows is in `GET /session`: `colours`, with `showing` (`id`, `colours`, `dark`, `light`, or null) and `default`; null for clients |
| `PATCH /colours/<id>` | `settings.manage` | `{"dark": 0 to 150, "light": 0 to 150}`, either or both | 200, the colour plugin; audit-logged. **404** when it is not installed |
| `GET /marketplace` | `plugins.view` | | 200, the connection: `enabled`, `hub_url`, `installation_id`, `registered`, `hub_keys` (accepted key ids), `reachable`, `error`, `error_code` (`unreachable`, `unverified` for an answer that was not signed by an accepted key, or the hub's code), `hub_status`, `flags` (`fingerprint_mismatch`), `linked` (`account_name`), `key_revoked_at`, `removing_paid_plugins`, `last_heartbeat_at`, `next_heartbeat_at`, `lease_expires_at`, `lease_valid`, `lease_ending_soon` |
| `POST /marketplace/link` | `settings.manage` | `{"code": "<one-time code from app.sudoo.sh>"}` | 200, `{"account_name", "linked_at"}`; 404 for a wrong or used code; 409 when the account already has a server or this server belongs to another account |
| `POST /marketplace/unlink` | `settings.manage` | `{"confirm": true}` | Log out of the account: the hub revokes this server's paid licences and the panel removes its paid plugins after a backup (a job, `plugin-remove-paid`). The panel, free plugins and instances keep running. 200, the connection |
| `POST /marketplace/heartbeat` | `settings.manage` | `{}` | 200, the connection after a heartbeat sent now |
| `GET /marketplace/catalog?q=&type=&tier=&installed=&sort=&limit=50&offset=0` | `plugins.view` | | 200, the hub's catalogue for this panel (`tier`: `free` or `paid`; `installed`: `true` or `false`; `sort`: `popular`, `rating`, `newest`, `name`, `trusted`). Each plugin has `publisher` (`verified`, `official`), `icon_url` (the panel's own address for the icon, or null), `countries`, `languages`, `odoo_versions`, `local`, `plans` (cheapest first: `id`, `kind` `monthly`, `yearly`, `fixed_term` or `one_time`, `price_cents`, `currency`, `period_days`, `interval`, `perpetual`, `monthly_equivalent_cents`, `savings_percent`), `latest_version`, `compatible_version` (the newest that runs on this panel), `installed_version`, `license` and `action`: `install`, `update`, `installed`, `buy`, `renew` (a licence that ended), `incompatible` or `coming_soon` (announced, not available yet: `availability` is `coming_soon`, `tier` is null, and there is no plan or version) |
| `GET /marketplace/catalog/<id>` | `plugins.view` | | 200, the plugin's page: `permissions`, screenshots, plans, `installed_version`. The panel tells the hub the page was shown (a recommendation signal, kept only with the account owner's consent) |
| `GET /marketplace/recommendations?limit=8` | `plugins.view` | | 200, `[{"plugin", "score", "reasons"}]`: plugins the hub suggests for this server, each with up to three reasons ("Because you use Sample mailer") |
| `GET /marketplace/icons/<id>?v=` | `plugins.view` | | 200, the plugin's icon (PNG or SVG), fetched from the hub with a signed request; 404 when it has none |
| `GET /marketplace/categories` | `plugins.view` | | 200, `[{"type", "count"}]` |
| `GET /marketplace/billing` | `plugins.view` | | 200, whether a checkout session can be opened now: `payments_enabled`, `linked`, `account_name`, `can_buy`, `reason` (`payments_disabled`, `link_required`, `fingerprint_mismatch`), `currency`, `manage_url` (app.sudoo.sh, Servers) |
| `POST /marketplace/checkout-sessions` | `settings.manage` | `{"plugin_id", "plan_id", "idempotency_key"}` | Asks to buy for this server; the panel never charges anything. The caller's name and e-mail go with the request (shown on the checkout page and the receipt). `idempotency_key` (16 to 64 of `A-Za-z0-9_-`) is new for each press of Buy and the same when that request is retried: the hub answers the same session. **201** + `Location`, the session: `id`, `status` (`open`, `processing`, `checkout_required`, `succeeded`, `expired`, `cancelled`, `failed`), `url` (`https://app.sudoo.sh/checkout/...`: open it in a new tab, where the account owner pays), `expires_at`, `plugin_id`, `plugin_name`, `plan`, `amount_cents`, `currency`, `method`, `reason` (why the last payment failed), `receipt_number`, `requested_by`, `created_at`, `completed_at`. 409 for `already_licensed`, `purchase_in_progress`, `idempotency_key_reused` ...; 503 when payments are off |
| `GET /marketplace/checkout-sessions/<id>` | `settings.manage` | | 200, the session; poll it every few seconds while `open`, `processing` or `checkout_required` (a declined card leaves it `open` with a `reason`); on `succeeded` install with `POST /plugins`; on `expired`, `cancelled` or `failed` start again with a new key |
| `GET /marketplace/checkout-sessions` | `plugins.view` | | 200, the sessions opened from this server, newest first (the same objects); `?format=csv` answers a CSV file |
| `GET /marketplace/receipts` | `plugins.view` | | 200, receipts and credit notes of this server's plugins: `number`, `kind` (`receipt` or `credit_note`), `issued_at`, `plugin_name`, `plan_kind`, `payment_kind` (`purchase` or `renewal`), `total_cents`, `currency`, `requested_by_name`; `?format=csv` answers a CSV file |

No endpoint returns a plugin's files or its package.

### Documentation

| Method and path | Permission | Body | Answer |
| :--- | :--- | :--- | :--- |
| `GET /docs` | `instances.view` | | 200, `{"index", "sections": [{"title", "pages": [{"path", "title"}]}]}`: the table of contents |
| `GET /docs/<path>` | `instances.view` | | 200, `{"path", "title", "html", "headings": [{"level", "id", "text"}]}`, for example `GET /docs/docs/PANEL_API.md` |
| `GET /help` | `instances.view` | | 200, what the help panel (the **?** button) shows: `version`, `docs_url`, `support` (`kind`: `hub`, `link`, `email` or `none`; `url`; `name` with `none`) |

These are the same Markdown files as in the repository's `docs/`, rendered on the server. Links between pages point
to `/help/<path>`, the web app's Help pages.

### First run, session and own account (the web app)

| Method and path | Permission | Body | Answer |
| :--- | :--- | :--- | :--- |
| `GET /setup` | public | | 200, `{"needed", "contact", "default_language"}`: whether the panel still has no account, and the server's default language (`en` or `ar`) |
| `GET /setup/server-check` | setup code (`X-Setup-Code`) before the first account, then `settings.manage` | `?grow=`, `?separation=`, `?team=` (`yes` or `no`): the answers to the engine questions; `?fresh=1` measures again | 200, the server's figures, `needs`, `recommendation` (`fits`, `recommended`, `default`, `reason`, `reason_code`, `reasons`, `beta`), `figures` (`measured` false while they are placeholders), `engine` (`current`, `wanted`, `available`, `switch_command`). Read only |
| `GET /setup/draft` | setup code | | 200, the setup wizard's choices so far (secrets only as set or not); 409 once the panel is set up |
| `PUT /setup/draft` | setup code | any of `step`, `language`, `runs` (`odoo`, `erpnext` or `both`: what new instances can be made with), `engine`, `needs`, `exposure`, `name`, `mail` (with `password`), `github`, `account`, `admin` | 200, the draft; nothing is applied; 400 naming a wrong value |
| `POST /setup/test-email` | setup code | `{"to"}`, optionally `mail` and `password` | 200 `{"sent_to"}`, sent with the draft's mail server; at most 5 every 15 minutes |
| `POST /setup` | public | `{"setup_code", "password", "first_name", "email", "licence"}` required (`licence`: the acceptance of the licence agreement, as `POST /licence/acceptances` takes it); `last_name`, `phone`, `username` optional (made from `email` when absent) | **201**, signed in as the first account, a super admin ([10](#10-signing-in-from-a-web-app)); the setup wizard's draft is checked first and applied after, and `setup` says what was applied (`settings`, `restart_needed`, `linked`, `link_error`, `github`, `engine`) |
| `GET /contact` | public | | 200, who to contact, and `default_language` |
| `POST /session` | public | `{"username", "password"}`; `username` is the e-mail address (up to 254 characters) or the user name | **201**, the session (as `GET /session`); sets the session cookie. Or **200** with `second_factor` when a code is needed (`methods`, `sent_to` for an e-mailed code, and `expires_in`: the seconds this sign-in still has, from `SIGN_IN_PENDING_SECONDS`, 300 by default; after that the next step answers **401** "took too long" and the first step starts again). **401** "Wrong e-mail address or password." |
| `POST /session/second-factor` | public | `{"method", "code"}`; `"method": "recovery"` takes a recovery code (`"k7m2p-x9qrt"`, capitals, spaces and the dash optional) | **201**, signed in; each recovery code works once. **401** for a wrong or used code; wrong codes count like wrong passwords |
| `POST /session/second-factor/<method>` | public | `{}` | 200, a new code was sent (`email`); the answer has `sent_to` and `expires_in` as above. **401** "took too long" when the sign-in has run out |
| `POST /session/passkey/options` | public | `{}` | 200, `{"ceremony", "options"}`: the options for `navigator.credentials.get()` (no allowed list: the browser offers this panel's passkeys). 409 while the panel has no public address; 429 while sign-ins from this address wait |
| `POST /session/passkey` | public | `{"ceremony", "credential"}` (the browser's answer as JSON, binary values in base64url) | **201**, signed in with a passkey alone (it counts as both steps), or 200 with `redirect`. **401** `"That passkey did not work..."` for every refusal (unknown passkey, bad signature, wrong origin or RP id, no user verification, a used or expired ceremony, a sign count that went backwards); counted like wrong passwords |
| `POST /session/second-factor/passkey/options` | public, between the steps | `{}` | 200, `{"ceremony", "options"}` for the account's own passkeys, bound to this sign-in. 400 when the account has none |
| `POST /session/second-factor/passkey/verify` | public, between the steps | `{"ceremony", "credential"}` | **201**, signed in. **401** for every refusal; counted like wrong codes |
| `GET /session` | signed in | | 200, the signed-in account (below) |
| `DELETE /session` | signed in | | **204**, signed out; the session ends on the server too, so a copy of its cookie stops working |
| `PUT /session/password` | signed in | `{"current", "new"}` | **204**; other sessions of the account end, and a `password` restriction is lifted |
| `GET /account` | signed in | | 200, own account: profile, role, `has_password` (a boolean, never the hash), second factors, whether one is required, `recovery_codes` (`{"left", "total", "created_at"}` or `null`), `recovery_codes_needed`, `sign_in_email` (`{"enabled", "own_choice", "default", "can_turn_off", "mail_ready"}`), `expiry_email` (`true`, `false` or `null`: the person's own choice for the e-mails about instances that expire), `language` (`{"value", "own_choice", "default"}`: the web app's language, the person's own choice or `null`, and `DEFAULT_LANGUAGE`) and `tours` (`{"seen", "tips", "enabled"}`: the guided tours this person has seen, whether they want tips, and `TOURS_ENABLED`) |
| `PATCH /account` | signed in | any of `first_name`, `last_name`, `email`, `phone`, `sign_in_email` (`true`, `false`, or `null` for the server's default), `expiry_email` (`true`, `false` or `null`), `language` (`"en"`, `"ar"`, or `null` for the server's default), and `tours` (`{"mark": [tour names], "seen": [], "tips": true\|false}`, any key; `mark` adds to the tours seen as stored at that moment, so two browsers cannot drop each other's; `"seen": []` is the only form of `seen` and shows every tour again; 400 for anything else) | 200, the account. `sign_in_email: false` is **403** when `SIGN_IN_EMAIL_OPT_OUT` is off. The e-mail address cannot change while it receives sign-in codes. An address another account uses is refused: 400 "Another account already uses this e-mail address." A new address ends the account's other sessions |
| `POST /account/second-factors/<name>` | signed in | `email`: `{"email"}`; `totp`: `{}`. Always add `"password"` (the first factor too); to replace, add or remove a factor, or to make new recovery codes, the session also needs a fresh `POST /credential-step-up` | 200: a code was sent, or `{"secret", "otpauth_uri"}` for the app. 400 when the password is missing or wrong, or the e-mail address belongs to another account |
| `PUT /account/second-factors/<name>` | signed in | `{"code"}` | 200, the factors; it is set up. Setting up `totp` on an account without recovery codes also returns them, once, in `meta.recovery_codes`. Replacing a factor, or a new e-mail address, ends the account's other sessions |
| `DELETE /account/second-factors/<name>` | signed in | `{"password"}` (and a fresh second-factor check) | **204**; the account's other sessions end; removing `totp` removes the recovery codes |
| `POST /account/recovery-codes` | signed in | `{"password"}` | **201**, `{"codes", "left", "total", "created_at"}`: new codes, shown once; the earlier ones stop working. 400 without the authenticator app or with a wrong password |
| `GET /account/preferences` | a person signed in (not an API token) | | 200, the caller's saved preferences `{key: value}` (only those changed); `meta`: `keys`, `max_bytes` |
| `PUT /account/preferences` | the same | `{key: value}`; `null` puts a key back to its default. Keys: `projects.view`, `projects.sort`, `projects.filters`, `overview.charts`, `audit.sort`, `audit.size`, `project.tab`, `instance.chart`, `instance.range`, `sidebar.folded`, `sidebar.favourites`, `columns` (per list, `{"hidden", "shown"}`: the person's own columns over the interface layout's default), `notifications`, `search_history`, `visual_effects` (`on`, `paused` or `off`), `visual_effects_play` (`true` or `false`: playing with an effect's snow), `colours` (`on` or `off`: the colour plugin that is turned on) | 200, every saved preference; the keys not named are kept. 400 for an unknown key or a value of the wrong kind; 413 beyond `PREFERENCES_MAX_KB` |
| `DELETE /account/preferences` | the same | | **204**, every preference back to its default |
| `GET /ui-layout` | signed in (clients too) | | 200, the interface layout's rules for the caller's role: `{"version", "rules", "enabled"}` (no rules while `UI_CUSTOMISATION` is off); `ETag`, so an unchanged layout answers **304** |
| `GET /ui-layout/document` | `ui.customise` | | 200, the whole layout `{"version", "updated_by", "updated_at", "rules"}`; `meta`: `protected`, `unhideable`, `actions`, `roles`, `name_max`, `max_bytes`, `import_confirm` |
| `PUT /ui-layout` | `ui.customise` | `{"version", "rules"}`; a rule is `{"target", "action": "hide" \| "rename" \| "order", "value"?, "roles": "everyone" \| [roles]}` | 200, the new version; rules on protected parts are left out and listed in `meta.dropped`. **409** when someone saved meanwhile, 400 for a bad rule, 413 beyond `UI_CUSTOMISATION_MAX_KB`. Audit-logged |
| `DELETE /ui-layout` | `ui.customise` | | 200, back to the default (no rules) as a new version. Audit-logged |
| `GET /ui-layout/versions` | `ui.customise` | | 200, the versions kept, newest first: `version`, `updated_by`, `updated_at`, `change` (`save`, `reset`, `import`, `revert:<n>`), `rules` (how many) |
| `POST /ui-layout/versions/<n>/revert` | `ui.customise` | | 200, version n's rules as a new version; **404** when it is no longer kept. Audit-logged |
| `GET /ui-layout/export` | `ui.customise` | | 200, a JSON file `{"kind": "sudoo-ui-layout", "schema": 1, "version", "rules"}` |
| `POST /ui-layout/import` | `ui.customise` | `{"document", "dry_run"?}` | `dry_run: true`: 200 `{"rules", "dropped"}`, nothing changes; otherwise 200 the new version, after "Confirm it's you" while `UI_CUSTOMISATION_IMPORT_CONFIRM` is on (403 `confirm_required`). 400 for a file of another kind or schema, an unknown action or a name with markup |
| `GET /account/devices` | signed in | | 200, `{devices: [{id, browser, system, last_seen, current}], when, limit}`: the devices the account has signed in from (auth/devices.py), newest first; `current` marks the browser asking |
| `DELETE /account/devices/<id>` | signed in | | **204**; the device is forgotten and its next sign-in sends the e-mail again; 404 for an unknown id |
| `DELETE /account/devices` | signed in | | **204**; every device of the account is forgotten |
| `GET /users/<name>/devices`, `DELETE /users/<name>/devices[/<id>]` | `accounts.manage` | | the same for another account (a super admin's only by a super admin; a closed client's account is refused as elsewhere); audited |
| `DELETE /account/sessions` | signed in | | **204**; every other session of the account ends, this one continues |
| `GET /account/passkeys` | signed in | | 200, the account's passkeys: `{"id", "name", "created_at", "last_used_at", "synced", "transports"}` (never the key or the credential id); `meta`: `{"count", "max", "registration_open", "available"}`. The same `meta` is `passkeys` in `GET /account` |
| `POST /account/passkeys/options` | signed in | `{"password"}`; with a second factor set up (a passkey counts), also a fresh `POST /credential-step-up` | 200, `{"ceremony", "options"}` for `navigator.credentials.create()`: RP id the panel's host, user verification and a discoverable credential required, no attestation, the account's passkeys excluded. **404** while `PASSKEYS` is off; **409** at `PASSKEYS_MAX_PER_ACCOUNT` or without a public address; 403 for an account with no password |
| `POST /account/passkeys` | signed in | `{"ceremony", "credential", "name"}` (1 to 64 characters, no `<` or `>`) | **201**, the passkey. **409** for a used, expired or other session's ceremony, a passkey added already, or the cap reached meanwhile; **400** for an answer that does not verify (wrong origin or RP id, no user verification). The account is e-mailed; a `second_factor` restriction is lifted |
| `PATCH /account/passkeys/<id>` | signed in | `{"name"}` | 200, the passkey renamed; 404 for a passkey of another account |
| `DELETE /account/passkeys/<id>` | signed in | `{"password"}` and a fresh second-factor check | **204**; the account's other sessions end, and the account is e-mailed. **400** when it is the last second factor of an account `REQUIRE_SECOND_FACTOR` applies to |

`GET /session`:

```json
{
  "data": {
    "user": "sam", "display_name": "Sam Lee",
    "first_name": "Sam", "last_name": "Lee", "email": "sam@example.com", "phone": null,
    "role": "maintainer", "role_label": "Maintainer",
    "permissions": ["github.manage", "instances.create", "instances.credentials", "instances.logs", "..."],
    "csrf_token": "...",
    "restricted": null,
    "must_set_up_second_factor": false,
    "recovery_codes_needed": false,
    "brand_color": "#714B67",
    "language": "en",
    "odoo": {"offered": true, "shown": true},
    "tours": {"seen": ["panel-welcome"], "tips": true, "enabled": true},
    "search_history": {"enabled": true, "default": true}
  }
}
```

`permissions` is what the web app uses to show or hide buttons; the server checks again on every call.
`odoo` is about `ODOO_ENABLED`: `offered` says whether new instances can be made with Odoo, `shown` whether what is only for
Odoo has a use here (it is offered, or an instance, a project or a Product of it exists). While it is not offered, a new Odoo
instance outside the projects that exist, a new project, a demo of its own and a new order entered in the panel answer
**409**; an order the store pushes was placed there and is taken.
`search_history` is Search's history: `enabled` is `SEARCH_HISTORY_ENABLED` (false: hidden and nothing stored for
anyone) and `default` is `SEARCH_HISTORY_DEFAULT` (whether it is on for people who never chose in My account).
`restricted` is `"password"` (choose your own password first), `"second_factor"` (set one up first) or `null`.
While it is set, only `/session`, `/account` and `/contact` answer; every other call is refused with 403.

### Pictures, project roles, AI explanations and other routes

Routes that the tables above do not list. Each row says who may call it, what it takes and what it answers.

Pictures. A picture is sent as the request body with `Content-Type: application/octet-stream` (PNG, JPEG, WebP or SVG;
415 for another type, 400 when the picture is refused). Pictures are served with `X-Content-Type-Options: nosniff`, and
an SVG with a policy that runs no script and loads nothing.

| Method and path | Permission | Body | Answer |
| :--- | :--- | :--- | :--- |
| `GET /accounts/me/picture/limits` | signed in | | 200, `enabled` (`ACCOUNT_PICTURES`), `max_kb`, `min_px`, `max_px` (`ACCOUNT_PICTURE_MAX_KB`, `ACCOUNT_PICTURE_MIN_PX`, `ACCOUNT_PICTURE_MAX_PX`), `picture_url` and `picture` (your own, or null) |
| `PUT /accounts/me/picture` | signed in | the picture | 200, `picture_url` and `picture`. 403 for a client account, 404 while `ACCOUNT_PICTURES` is off. Audit-logged |
| `GET /projects/<id>/images/<icon\|banner>` | signed in, sees the project | | 200, the picture; 404 when the project has none |
| `PUT /projects/<id>/images/<icon\|banner>` | the right to change the project's pictures in this project | the picture | 200, the project's picture addresses. 403 for a client account (it uses the client portal) |
| `DELETE /projects/<id>/images/<icon\|banner>` | as the `PUT` above | | **204** |
| `GET /client/projects/<id>/images/<icon\|banner>` | a client of the project | | 200, the picture; 404 when there is none |
| `PUT /client/projects/<id>/images/<icon\|banner>` | a client of the project who was given the right to change its pictures | the picture | 200, the picture addresses (portal addresses) |
| `DELETE /client/projects/<id>/images/<icon\|banner>` | as the client `PUT` above | | **204** |
| `GET /products/<id>/assets/<logo\|banner>` and `GET /products/<id>/assets/<kind>/<n>` | `instances.view` | | 200, an image the product's manifest names (screenshot number `n`), only when it is what it claims to be; 404 otherwise |

Client portal:

| Method and path | Permission | Body | Answer |
| :--- | :--- | :--- | :--- |
| `PUT /client/projects/<id>/odoo-updates` | a client who was given the choice | `{"choice": "server" \| "on" \| "off"}` | 200, `odoo_updates` (the project's automatic Odoo updates as the project shows them); 403 when the client was not given the choice; 409 when the project's instances do not run Odoo; 400 for another `choice` |

Project roles and projects:

| Method and path | Permission | Body | Answer |
| :--- | :--- | :--- | :--- |
| `PUT /projects/<id>/access/matrix` | `projects.access` in the project | `{"matrix": {...}}` or `{"matrix": null}` for the defaults | 200, the project's access (as `GET /projects/<id>/access`); 400 for a matrix that is not valid. Audit-logged |
| `GET /projects/<id>/access/model` | `projects.access` | | 200, `model` (`legacy` or `project_roles`) and `changes` (what switching would do to each person, empty once on project roles) |
| `POST /projects/<id>/access/model` | `projects.access` | `{"model": "project_roles"}` | 200, `model` and `changes`; 409 when the project already uses project roles. There is no way back |
| `GET /projects/<id>/role-requests` | signed in, sees the project | | 200, the requests (`id`, `user`, `name`, `stage`, `level`, `hours`, `reason`, `status`, `asked_at`, `decided_by`, `decided_at`, `expires_at`, `note`): all of them for `projects.access`, otherwise your own; `meta`: `can_decide`, `enabled`, `max_hours` |
| `POST /projects/<id>/role-requests` | a person (not an API token) | `{"stage", "level", "hours", "reason"}` | **201**, the request |
| `POST /projects/<id>/role-requests/<request_id>/approve` | `projects.access` | `{"note"?}` (up to 300 characters) | 200, the request. 403 for your own request, and when the request's stage has a branch whose rule you may not change; 409 when it is already decided. An approval gives the person a role for the hours asked |
| `POST /projects/<id>/role-requests/<request_id>/refuse` | `projects.access` | `{"note"?}` | 200, the request; 403 for your own request; 409 when already decided |
| `DELETE /projects/<id>/role-requests/<request_id>` | the person who asked, or `projects.access` | | **204**: the access ends; 409 when it cannot end |
| `POST /projects/<id>/connect-repository` | `projects.manage` | `{"repository": "https://github.com/company/repository" or "company/repository"}` | 200, the project with `default_branch` and `branches_found`. A plain project gets that repository: its instances keep running plain Odoo, new instances and branches come from the repository. 400 for an address that is not a repository or one GitHub does not answer for; 409 when the repository's branches are named for other Odoo versions than the project's |
| `POST /projects/<id>/workspace-token` | `projects.manage`, administrators only | `{"token_id", "scope"?: "one" \| "all"}` | 200, `moved` (project ids) and `token`. Moves this Workspace, or with `all` every Workspace of the same connection, to another API token that has the `orders.write` scope; 409 when the project is not a Workspace |
| `POST /projects/sandbox` | `projects.manage` | `{"keep"?: true}` | 200, `project`, `moved`, `removed`: gathers the loose instances the upgrade gave a project each into one "Sandbox" project (only `PROJECT` in each `.env` changes; nothing restarts or is deleted). With `"keep": true`, each stays in its own project, the offer is not made again, and the answer has `project: null` |

Accounts and orders:

| Method and path | Permission | Body | Answer |
| :--- | :--- | :--- | :--- |
| `DELETE /users/<name>/devices/<device_id>` | `accounts.manage` | | **204**: the known device is forgotten, so signing in from it is checked again; 404 for an unknown device. The same role guards as the other account changes apply |
| `GET /orders/by-key?key=...` | staff only (`orders.manage`); an API token is refused | | 200, the order made with that `Idempotency-Key` (1 to 100 letters, digits, dots, colons, hyphens or underscores), for an order no token owns; 400 for a key of another shape, 404 when none has it |

"Explain with AI" (a failed build's log excerpt sent, after a preview, to a model the administrator chose; off until
turned on; the audit log names the person, project, build, host and size of a send, never the text, the answer or the
key; limits `EXPLAIN_USER_LIMIT_PER_HOUR` and `EXPLAIN_PROJECT_LIMIT_PER_HOUR`):

| Method and path | Permission | Body | Answer |
| :--- | :--- | :--- | :--- |
| `GET /explain` | `settings.manage` | | 200, `enabled`, `endpoint`, `model`, `key_set` (never the key), `projects`, `version`, `destination_problem`, `allowed_destinations`, `limits` (`per_user_hour`, `per_project_hour`) |
| `PUT /explain` | `settings.manage` | any of `enabled` (true or false), `endpoint`, `model`, `key` | 200, the settings as `GET` shows them |
| `PUT /projects/<id>/explain` | `projects.manage` | `{"enabled": true \| false}` | 200, `project` and `enabled`: the project opts in or out |
| `GET /projects/<id>/builds/<build>/explain` | `instances.logs` in the build's branch | | 200, `available`, `reason` (`off`, `not_configured`, `project_off`, `not_failed`, `no_details` or null), `enabled_for_project` |
| `POST /projects/<id>/builds/<build>/explain/preview` | `instances.logs` in the build's branch | `{"lang"?}` | 200, exactly what would be sent and nothing is sent: `id`, `expires_in`, `host`, `model`, `payload`, `bytes`, `hidden` (places the scrubber changed); 409 when the build cannot be explained now; 429 beyond the open previews |
| `POST /projects/<id>/builds/<build>/explain/confirm` | `instances.logs` in the build's branch | `{"preview"}` (the preview's `id`) | 200, `text` (the answer, model-generated), `model`, `host`, `bytes`; the preview is used up (409 on a second use) |

Premium packages and servers:

| Method and path | Permission | Body | Answer |
| :--- | :--- | :--- | :--- |
| `GET /premium` | signed in | | 200, every premium package: whether the plan includes it, its status (`active`, `pending`, `restart_pending`, `failed`, `switched_off`, `not_included`) and version; problems and dates only with `settings.manage`; for those that run, their web routes, sections, styles, strings and files, each with its SHA-256 |
| `POST /premium/sync` | `settings.manage` | | **202**, the job ("check now": installs or updates what the plan includes); 409 while premium features are being installed |
| `POST /kubernetes/join-command` | `settings.manage` | | 200, `command` (to run on the new node), `expires` (Unix time) and `version` (k3s); `Cache-Control: no-store`, and the command holds a secret token that expires after `KUBERNETES_JOIN_TOKEN_MINUTES`. 409 when `KUBERNETES_JOIN_URL` is not set or the cluster's certificate authority is unknown; 503 when the cluster made no token; 402 without the servers package. Audit-logged without the token |
| `/offsite/<path>` and `/support-access/<path>` (any method) | | | **402** with a sentence naming the plans that include it, while the off-site or support package is not installed. The `/servers` paths answer the same |

### Instances, jobs and actions in detail

An instance:

```json
{
  "data": {
    "name": "sales-main",
    "status": "online",
    "stage": "development",
    "project": {"id": "sales", "name": "sales", "links": {"self": "/api/v1/projects/sales"}},
    "url": "https://river-stone-apple.example.com",
    "odoo": {"version": "19.0", "edition": "enterprise", "database": "sales_main"},
    "runtime": {"framework": "odoo", "name": "Odoo", "version": "19.0", "edition": "enterprise", "database": "sales_main"},
    "capabilities": ["connect_as", "editions", "..."],
    "apps": [],
    "source": "repository",
    "git": {
      "repository": "https://github.com/acme-co/sales",
      "branch": "main",
      "branch_deleted_on_github": false,
      "branch_archived": null,
      "commit": {"sha": "4f2a9c1", "subject": "Add delivery report", "author": "Sam", "age": "2 hours ago"}
    },
    "settings": {"auto_update": true, "auto_upgrade": true, "auto_pause": true, "delete_after_days": 30},
    "usage": {
      "cpu_percent": 3.2, "memory_bytes": 905969664, "memory_limit_bytes": 3011510272, "memory_percent": 30.1,
      "requests_per_minute": 42.0, "error_rate_percent": 0.0, "response_ms_avg": 38.5, "response_ms_p95": 120.4,
      "uptime_seconds": 7260, "disk_bytes": 412090368
    },
    "created_at": "2026-11-11T10:16:47Z",
    "last_visit_at": "2026-11-12T08:01:10Z",
    "pauses_at": "2026-11-12T14:01:10Z",
    "expires_at": "2026-12-11T10:16:47Z",
    "expired_at": null,
    "deletes_at": null,
    "not_answering": null,
    "installing": null,
    "current_job": null,
    "links": {"self": "/api/v1/instances/sales-main"}
  }
}
```

`built_seconds` is how long its creation took (`null` for an instance created before the panel measured it).
`expired_at` is when the instance was stopped at the end of its lifetime and `deletes_at` when it will be deleted
(`EXPIRY_GRACE_DAYS` later); both are `null` otherwise.

`GET /instances/<name>` adds, among others, the instance's backups, newest first, and the one the `restore` action
would use without a `file` (`null` when there is none):

```json
"backups": [
  {"file": "sales-main__sales_main__20261112-000012__daily.zip", "kind": "daily", "database": "sales_main",
   "size_bytes": 48213504, "created_at": "2026-11-12T00:00:12Z"},
  {"file": "sales-main__sales_main__20261110-153001__manual.zip", "kind": "manual", "database": "sales_main",
   "size_bytes": 47120384, "created_at": "2026-11-10T15:30:01Z"}
],
"restorable_backup": "sales-main__sales_main__20261112-000012__daily.zip",
"rollback": {"backups": ["sales-main__sales_main__20261112-101500__before-restore.zip"],
             "taken_at": "2026-11-12T10:15:00Z", "until": "2026-11-13T10:15:00Z"}
```

Every instance also has `managed_name`: `null`, or its name under Sudoo.sh's domain (managed subdomains, every plan;
[Administrator Guide](ADMIN_GUIDE.md#managed-subdomains)). Once `serving`, it is the instance's `url` too, unless
the instance has a primary custom domain:

```json
"managed_name": {"hostname": "main.development.acme.sudoo.cloud", "status": "active", "reason": null,
                 "serving": true, "url": "https://main.development.acme.sudoo.cloud"}
```

`rollback` is `null` unless the instance was restored in the last `ROLLBACK_HOURS` (and not rolled back since):
then it names the `before-restore` backup(s) the `rollback` action puts back, and until when it is offered.

Every instance also has `update_failure`: `null`, or, when its last code update failed (and no update has worked
since), what happened:

```json
"update_failure": {"message": "The update to 9b1e0c4 failed at upgrading modules; the instance was put back to 4f2a9c1. One of the modules has an error in its XML files (views or data). ...",
                   "failed_at": "2026-11-12T10:20:31Z", "rolled_back": true, "job": "/api/v1/jobs/7d0e5f2a9b13",
                   "build": null, "next_try": null}
```

`rolled_back` is `false` when putting the instance back failed too; `message` then names the `before-update` backup
to restore by hand. `build` is what was missing when the new code of an application built from apps could not be built,
as `build` of a job's `failure`, and `null` for every other failure. `next_try` is when the update is tried again by
itself, or `null`.

`status` is one of `creating`, `online`, `starting`, `busy` (a job is running), `paused`, `switched_off`, `stopped`,
`unknown`. `stage` is `production`, `staging` or `development` ([Stages](#stages)).

`not_answering` says what an instance does while it runs and answers nobody (`status` `starting`), and is `null`
otherwise. `state` is `looking` (not known yet), `working`, `long` (it works, but has answered nobody and written nothing new
into its log for `STALL_LONG_MINUTES`) or `stuck` (nothing moved in it for `STALL_MINUTES`). `progress` is the module it
installs or updates, or `null`. `cause` is there for `long` and `stuck`: its `kind` is `print`, `helper`, `outside`,
`database_lock`, `database`, `memory`, `sleep`, `code` or `unknown`, and `module`, `file`, `line` and `function` are the
place in the code when that is known. `ways` is what the action `unblock` can do about it, the least first: `end_program`,
`end_change`, `start_clean`; empty while it is not stuck.

```json
"not_answering": {"state": "stuck", "since": "2026-12-27T08:44:10Z", "moved_at": "2026-12-27T09:02:47Z",
  "progress": {"module": "sales_extra", "number": 190, "of": 199, "since": "2026-12-27T09:02:45Z"},
  "cause": {"kind": "print", "program": "wkhtmltopdf", "seconds": 412,
            "module": "sales_extra", "file": "models/order.py", "line": 88, "function": "send_offer"},
  "ways": ["end_program", "start_clean"]}
```

`creating`: the instance's creation is queued or running. The instance answers (and is listed) from the moment
`POST /instances` is accepted, before any of its files exist: then it shows what the creation was asked for (version,
edition, database, repository and branch, settings) and `null` or empty for everything else. `current_job` is the
creation job with its steps so far (`status` `queued` while it waits for another job on the same name, then
`running`); follow it with `GET /jobs/<id>` or the live `job` events. Actions, settings, credentials and logs answer
409 until the creation has finished. When the creation fails, what it made is removed: `GET /instances/<name>`
answers 404 again (a live `instance.deleted` event is sent) and the job, with its error, stays under `/jobs`.

```json
"status": "creating",
"current_job": {"id": "b7e0c2a41f93", "action": "Create instance", "status": "running", "progress_percent": 0,
                "steps": [{"title": "Downloading Odoo 19.0, first time on this server", "status": "running",
                           "started_at": "2026-11-12T08:30:58Z", "progress": "Downloading Odoo 19.0: 2 of 5 parts",
                           "progress_percent": 40}],
                "links": {"self": "/api/v1/jobs/b7e0c2a41f93"}}
```

While another job runs, `current_job` has the same shape.

A job (the answer to every 202, and to `GET /jobs/<id>`):

```json
{
  "data": {
    "id": "a12fff66a05d",
    "instance": "sales-main",
    "action": "Restart",
    "status": "running",
    "progress_percent": 50,
    "requested_by": "api:CI pipeline",
    "started_at": "2026-11-12T08:31:02Z",
    "finished_at": null,
    "steps": [{"title": "Restarting Odoo", "status": "running", "started_at": "2026-11-12T08:31:03Z",
               "progress": null, "progress_percent": null}],
    "notes": [],
    "error": null,
    "failure": null,
    "links": {"self": "/api/v1/jobs/a12fff66a05d", "instance": "/api/v1/instances/sales-main"}
  }
}
```

`status` goes from `queued` to `running` to `success` or `failed`; when it failed, `error` explains why in plain words
and `failure` is "Why it failed": `step` (the step that failed), `reason` (the same sentence as `error`), `kind`
(`repository`, `git`, `requirements`, `tests`, `odoo` or `other`), `details` (only the lines that explain the failure,
at most 60, without server paths, addresses or secrets; empty when nothing explains it) and `repository` (for
`repository`: the repository the panel could not read, `owner/name`). When a submodule was not downloaded,
`failure.submodule` says why as data: `code` (`other_project`: it is the repository of another project the project
does not allow; `private_address`, `host_not_found`, `bad_address` or `too_deep`), `path` (its folder), `address`
(its url, without a user or password), `repository` (`owner/name` for `other_project`), `host`, `project` (`id` and
`name` of the other project, or `null`) and `home` (the id of the project whose code it is, or `null`); `reason` then
says the same in plain words with what to do. When the code of an instance could not be built (ERPNext),
`failure.build` says why as data, to everyone who sees the failure: `reasons`, a list of `code` (such as
`package_missing`, `package_version`, `app_failed`, `branch_missing`, `memory` or `unknown`) with the values it names
(`app`, `package`, `branch`, ...; nothing about an app that belongs to another project: `other_app`), and `kept`: `version` (the instance was not changed and has the version from before),
`nothing` (no instance was created) or `null`; `reason` then says the same in English. When the panel recognised the
cause,
`failure.rule` gives it: `id` (for example `python_module_missing`), `title`, `explanation`, `fix`, `captured` (what
the log named, cleaned: any of `module`, `file`, `line`, `package`, `port`) and `excerpt_line` (the 1-based line of
`details` where the cause was found, when it is among them). `rule` is missing when nothing was recognised. People who
may not read a branch's logs get a build's `rule` without `captured` and `excerpt_line`. Each step has `started_at` and, while it runs,
`progress` (a plain sentence such as "Downloading Odoo 19.0: 2 of 5 parts", or `null`) and `progress_percent`. A job's
technical log is never part of the answer: it is in the backend's log.
`progress_percent` is the share of steps done (below 100 until the job has finished), or `null` for jobs whose
number of steps is not known in advance.

Creating an instance takes the same fields as the **New instance** form:

```json
{
  "repo": "https://github.com/acme-co/sales",
  "branch": "main",
  "version": "19.0",
  "edition": "community",
  "name": "",
  "install_modules": true,
  "modules": ["sale_management", "crm"],
  "demo": false,
  "delete_after_days": 30,
  "stage": "development",
  "from_backup": "sales-main__sales_main__20261112-000012__daily.zip"
}
```

**Plain Odoo.** `repo` is optional: without it the instance runs the official Odoo only (Community or Enterprise,
any offered version), with no code from GitHub. Nothing is cloned (its add-ons folder stays empty and is not on
Odoo's add-ons path), `branch` is ignored, `auto_update` and `auto_upgrade` are false and `install_modules` does
nothing. Without `name` either, it is called `odoo-<version>-<edition>-<4 random characters>` (for example
`odoo-18-0-community-3f9a`); the usual name rules apply to a given name. It shows `"source": "plain"` and
`"git": {"repository": null, "branch": null, ...}`. Everything else works as for any instance (pause and start,
backups, restore and rollback, lifetime, links, metrics, the integrity watchdog, `upgrade` of Odoo's own modules).
The actions that need a repository (`update`, `update-submodules`, `switch-branch`, `add-submodule`,
`remove-submodule`) and `PATCH` with `auto_update` or `auto_upgrade` set to true answer **409** with a problem
detail saying it runs plain Odoo. To give it a repository later, run `connect-repository` (below): its database
and files are kept, and from then on it works like an instance created from that repository.

```json
{"type": "about:blank", "title": "Conflict", "status": 409,
 "detail": "odoo-18-0-community-3f9a runs plain Odoo without a GitHub repository: it has no code to update, no branch and no submodules. Connect a repository to it first.",
 "instance": "/api/v1/instances/odoo-18-0-community-3f9a/actions/update", "request_id": "..."}
```

`stage` is optional (`development` by default) and decides the defaults of the fields not sent: `delete_after_days`
(`DELETE_AFTER_DAYS`, `STAGING_DELETE_AFTER_DAYS` for staging, always 0 for production), `auto_pause` (never for
production) and `auto_update` (`PRODUCTION_AUTO_UPDATE` for production). A production instance with
`delete_after_days` other than 0 or `"auto_pause": true` answers 400; one more production instance than
`MAX_PRODUCTION_INSTANCES` allows answers **409** with a problem detail naming those in production.

`from_backup` is optional: the new instance starts with that backup's database and files (loaded under the new
database name) instead of an empty database. It needs `instances.restore` and `backups.manage` besides
`instances.create`; an unknown file answers 404, a backup of another Odoo series (or an Enterprise backup for a
Community instance) 400. `demo` is ignored then, and of the modules asked for (the repository's with
`install_modules`, and `modules`) only those the backup does not have are installed. The data is neutralised (no e-mail, no scheduled
actions; the job's notes say so), also when it is of a deleted instance with the same name. `"keep_data": true` keeps it
as it is (`RECREATE_KEEP_DATA`), for a new instance that brings back the deleted one the backup was taken from: the same
name and, where the backup recorded it, the same project, on the main server, never where copies are masked, and
production's data only in production; otherwise **409**. It needs `instances.restore` in the stage the backup recorded
(production when it recorded none), else **403**. `GET /instance-plan/keep-data` answers it beforehand.

Actions (`POST /instances/<name>/actions/<action>`); each needs its own permission:

| Action | Does | Permission | Body |
| :--- | :--- | :--- | :--- |
| `update` | Get latest code | `instances.update` | `{}` |
| `update-submodules` | Update submodules | `instances.update` | `{}` |
| `rollback-code` | Roll back the code to the version a seamless update replaced, itself as a seamless update; 409 when none is kept (`SEAMLESS_KEEP_PREVIOUS_HOURS`) | `instances.update` | `{}` |
| `change-release` | Move apps of an instance built from apps to newer releases of the same major version: the data is always backed up first, and a failure puts the instance back. 409 for an older release, another major version, or an app that follows a branch | `instances.update` | `{"releases": {"erpnext": "v16.64.0"}}` (`GET /instances/<name>/releases` lists the choices) |
| `restart` | Restart | `instances.update` | `{}` |
| `start` | Start a paused or switched-off instance | `instances.update` | `{}` |
| `add-submodule` | Add a submodule | `instances.update` | `{"url": "https://github.com/OCA/web", "path": "oca/web", "branch": "19.0"}` (`path` and `branch` optional); 409 when the panel cannot read the repository or it has no such branch, with what to do; a repository or branch that the caller does not see is answered the same way, unless it is a project allowed as a submodule |
| `pause` | Pause | `instances.operate` | `{}` |
| `switch-off` | Switch off (stays off until started) | `instances.operate` | `{}` |
| `upgrade` | Upgrade modules | `instances.operate` | `{"modules": "sale_custom,stock_custom"}` or `{"modules": "all"}` |
| `install-modules` | Install modules into the instance's databases: Odoo stops, a backup is taken (`SAFE_UPDATES`, always in production), the modules are installed and Odoo starts. When that fails, the backup is put back; without one, what it had saved until then can still be in the data. Modules that are installed already stay as they are; a name Odoo does not know is named in the job's notes. Meanwhile the instance's `installing` is `{"modules": [...], "stopping": false, "backup": true}` (`backup`: one is taken first) | `instances.operate` | `{"modules": ["sale_management", "stock"]}` (at most `MAX_INITIAL_MODULES`; production: also `"confirm_production": true`) |
| `remove-submodule` | Remove a submodule | `instances.operate` | `{"path": "oca/web"}` |
| `switch-branch` | Switch branch | `instances.operate`; a production instance moved to another branch of its project also needs `projects.manage` in the new branch and the earlier one, `instances.create` in the new branch as a production branch, and **Confirm it's you** (as `production-switch`) | `{"branch": "main"}` (production: also `"confirm_production": true`); for a production instance the new branch becomes a production branch in place of the earlier one (which stays production only while another production instance follows it); **409** when that is beyond the project's or the plan's limits, **403** without the rights, **403** `confirm_required` without a fresh **Confirm it's you** |
| `connect-repository` | Give an instance of plain Odoo a GitHub repository: clone it, install its modules if asked, restart (data kept); 409 when it has one, or when a production instance would take its repository's project beyond its production branches, and when the panel cannot read the repository or it has no such branch, with what to do; a repository or branch that the caller does not see is answered the same way | `instances.operate` | `{"repo": "https://github.com/acme/odoo-addons", "branch": "main", "install_modules": true}` (`branch` defaults to `main`) |
| `backup` | Back up now | `instances.operate` | `{}`, or `{"comment": "before the price import"}` (up to 200 characters, kept in the backup's `manifest.json`) |
| `update-images` | Download the instance's Odoo and PostgreSQL images again (same names and tags), pin the new digests, recreate the containers | `instances.operate` | `{}` |
| `unblock` | Get an instance that hangs to answer again, one of the `ways` of its `not_answering`: `end_program` ends the program it waits for, `end_change` the open change its database waits for, `start_clean` stops Odoo, puts back the modules that were not finished and starts it. 409 when it does something else now | `instances.operate` | `{"way": "end_program"}` (production: also `"confirm_production": true`) |
| `repair` | Restore the panel's configuration after a change made outside the panel (also started on its own with `DRIFT_ACTION=restore`) | `instances.operate` | `{}` |
| `restore` | Restore a backup: replaces the database and the filestore | `instances.restore` (and `backups.manage` for another instance's backup) | `{}` for the latest, or `{"file": "<backup file name>"}` |
| `rollback` | Go back to the state before the last restore, while it is kept (`ROLLBACK_HOURS`) | `instances.restore` | `{}` |
| `refresh-copy` | Make a safe copy of production anew in its place: production's data and code of now, through the same steps as a new copy. The name, address, settings and administrator password stay, what the copy held is kept for `rollback` (`COPY_REFRESH_BACKUP`), and after a failure the copy stays off and can be refreshed again. 409 for an instance that is no safe copy, or whose production is gone | `instances.restore`, on that production instance too; when the copy is in another project, also `backups.manage` there | `{}` |
| `restore-from-storage` | Restore a copy kept in backup storage: downloaded, checked against its SHA-256 and decrypted, then restored as `restore` does | `instances.restore` and `offsite.restore` (and, for a copy that is not the instance's own, `backups.manage` where it was taken: its instance, or the project and branch it recorded), with the plan's off-site backups | `{"destination", "file"}` |
| `delete` | Delete, after a backup (same as `DELETE /instances/<name>`) | `instances.delete` | `{"confirm": "<name>"}`; production: also `"confirm_stage": "production"` |

By role: a Developer may run the `instances.update` actions, a Maintainer every action except `delete`, a Super
admin or Administrator all of them. On a production instance, `pause`, `switch-off`, `restore`, `restore-from-storage`,
`rollback`, `change-engine`, `switch-branch` and `change-release` also need `"confirm_production": true` in the body, and `delete` needs `"confirm_stage": "production"` besides the name;
without them the answer is 400 and nothing starts. `restart` needs `"confirm_production": true` too while
`CONFIRM_PRODUCTION_RESTART` is on (the default). `GET /session` says which: `"confirm_production_restart"`.

#### Choosing the modules

`install_modules` installs the repository's own modules once the database exists (for a development branch of a
project, what the project's **Modules to install in new instances** says: the repository's modules, every module, or
a list); `false` by default for `POST /instances`, `true` for `POST /projects/<id>/branches/<branch>/instances`.
`modules` is optional: more modules installed in the same run (`odoo -i` with the repository's and these), such as
Odoo's apps (`GET /odoo-apps?version=19.0&edition=enterprise` lists the standard ones, the Enterprise apps only for
`enterprise`) or a module of a submodule; Odoo installs their dependencies itself. It works for plain Odoo too. Each
name is lower-case letters, digits and `_` (at most 64 characters), duplicates count once, and there may be at most
`MAX_INITIAL_MODULES` (200 by default); anything else answers **400** before anything is created. Without the
repository's modules and with an empty (or no) `modules`, the database has Odoo's base only.

For API users, `GET /repositories/modules?url=<address>&branch=<branch>` lists the branch's modules from the
panel's own copy of the repository (the GitHub App's token, a deploy key or anonymously, as for creating), its
submodules included, without creating anything:

```json
{
  "repository": "acme-co/sales",
  "branch": "main",
  "commit": "3f9a0c1e...",
  "modules": [
    {"name": "sales_custom", "title": "Sales custom", "summary": "", "application": true,
     "path": "addons/sales_custom", "submodule": null},
    {"name": "web_responsive", "title": "Web Responsive", "summary": "", "application": false,
     "path": "oca/web/web_responsive", "submodule": "oca/web"}
  ],
  "problems": []
}
```

`problems` lists the submodules that could not be read. A module marked `"installable": False` is left out, as are
those Odoo would not find (inside another module, in hidden or `setup` folders, more than four folders deep).

#### An instance of another framework

`GET /frameworks` says what the panel offers. With `"framework"` (default `odoo`), `POST /instances` takes the
version and the apps, in the order they are installed:

```json
{
  "framework": "frappe", "version": "16", "name": "books", "stage": "development",
  "apps": [
    {"name": "frappe", "url": "https://github.com/frappe/frappe", "ref": "v16.68.0"},
    {"name": "erpnext", "url": "https://github.com/frappe/erpnext", "ref": "v16.64.0"}
  ]
}
```

`"copy_of": "<production instance>"` makes a safe copy instead: a staging or development instance with the data and the
code of that production instance, so without `version` and `apps`. It needs `instances.restore` there too. It goes into
production's project; with another `project` or a `new_project`, whose people would see production's data, it also
needs `backups.manage` on that production instance. Everything that reaches out is switched off in the copy before
anything of it starts ([Configuration](CONFIGURATION.md#erpnext-and-frappe)). Another stage than production answers
**409**.

The id of ERPNext is `frappe`, after the framework it runs on. An instance without the `erpnext` app is called Frappe
(`runtime.name`). `GET /instance-plan?framework=frappe&version=16&apps=frappe,erpnext` suggests its name.

`ref` is a release or a branch; the instance gets the commit it is at when the creation runs. `project`,
`new_project`, `delete_after_days` and `auto_pause` are as for Odoo, and so are the answers. A project's instances all
run the same framework: another one answers **409**. An app whose repository is a project's needs `instances.create`
there. What only Odoo has (`repo`, `branch`, `edition`, `modules`, `install_modules`, `demo`, `starter_data`) answers
**400**, and so do, for now, `from_backup`, `keep_data`, `auto_update`, another server and another engine. `PATCH /instances/<name>`
answers **409** when `auto_update` or `auto_upgrade` is turned on for such an instance (`settings.auto_update_possible`
is `false`). Read alone, the instance says of each of its `apps` whether a push updates it (`followed`) and whether
people may choose that (`can_follow`); nothing uses the choice before `auto_update` can be turned on.

#### Following a log

An instance that runs something else than Odoo has a log for each of its services (`web.log`, `worker.log`...), all of
which can be read, followed and downloaded with the same filters. Without `log`, the first one is used. A line's time is
in its `id`; the page's entries also have `message`, and the stream's `lines` event has `heads`: one item for each
line, `{"level", "logger", "message"}` for a line that starts an entry, `null` for the others.

`GET /instances/<name>/logs/stream` answers with Server-Sent Events, served next to the live events. A browser's
`EventSource` reconnects by itself and sends the last event's id as `Last-Event-ID`; other clients send it as
`?after=<id>` with `tail=0`. The id of `odoo.log` is the time stamp Docker gave the last line, so a stream opened again
continues exactly after it. The server ends a stream after 5 minutes
(`end` with `"max_duration"`) and when Odoo's container stops (`"stopped"`): open it again from the last id. Lines are
read from Docker only as fast as the client takes them. With filters, an entry (a line and its traceback) is sent
once it is complete: when the next one starts, or after a quarter of a second without a new line.

#### Reading logs

A log is read as **entries**: a line in Odoo's format (`2026-11-22 08:00:00,123 7 INFO shop odoo.http: text`) and
the lines after it that are not, such as a traceback. Each entry has an `id` that orders them: for `odoo.log` the time
stamp Docker gave its first line, with nine decimals (`2026-11-22T08:00:00.123456789Z`), the same as the stream's
`ids`; for `install.log` and `update.log` the start of the job and the line's place in it. A link to a line keeps that
`id` and opens it with `around=`.

* `install.log` and `update.log` are cut out of the jobs' technical logs: only the output of Odoo's own
  `--stop-after-init` runs (`-i` for installs, `-u` for updates), and of it only the lines in Odoo's format and the
  tracebacks that follow them, redacted as the server's log is. Commands, paths, step titles and notes of the panel
  never appear. They exist while the panel keeps the jobs in memory (the last 300 jobs, until it restarts).
* Filters, the same on the pages, the stream and the download: `level` (one or more of `DEBUG`, `INFO`, `WARNING`,
  `ERROR`, `CRITICAL`, separated by commas; `WARN` counts as `WARNING`), `logger` (that logger and those under it:
  `odoo.addons` keeps `odoo.addons.sale.models.sale_order`), `tracebacks=1`, `since` and `until` (ISO 8601 with a
  zone; Odoo writes its time stamps in UTC), and `q`: a text, any case, or with `regex=1` a regular expression (any
  case). Only the first 4,096 characters of an entry are searched.
* A regular expression is compiled by the `regex` package and run with a time limit on each entry (20 ms) and on the
  whole request (2 s). One that already takes too long on short probe texts, such as `(a+)+$`, is refused with 400;
  one that takes too long on the log itself answers 422 (the stream ends with `"slow_pattern"`). A pattern can never
  hold the panel's threads.
* Pages read at most the last `LOG_DOWNLOAD_MAX_LINES` lines of `odoo.log` and at most 64 MB of it.

#### Connect as

`POST /instances/<name>/connect` gives a link `https://<instance address>/__sudoo/connect?token=...`. The token is
random, valid once and for 60 seconds, for that instance and that Odoo user only, and kept by the panel only as its
SHA-256. The instance's gateway answers the link: it asks the panel to use up the token, the panel writes a session for
the user into the instance's own session store through Odoo's session API (in `odoo shell` inside the Odoo container),
and the gateway sets Odoo's `session_id` cookie for the instance's address and redirects to `/web`. No password is
read, reset or changed; the session ends as any Odoo session does (sign out, password change, Odoo's session
lifetime). Giving the link and every use of it are written to the audit log (who, instance, which Odoo user). A used,
expired or unknown link answers 403 with a short page. **Open Odoo** asks for the same link with `{"default": true}`:
the user is the server's `OPEN_ODOO_DEFAULT_USER`, or the project's or branch's own (`/open-odoo` routes above), and
what is asked first follows `OPEN_ODOO_CONFIRM_NON_PRODUCTION` and `OPEN_PRODUCTION_CONFIRMATION` (layered, with
locks: [Configuration](CONFIGURATION.md#odoo)).

#### Import database

An Odoo dump from elsewhere goes into an instance in three steps: `POST .../imports` announces the file, `PUT
.../imports/<id>?offset=` sends it piece by piece (the web app sends 4 MB pieces; after a lost connection, `GET
.../imports/<id>` says how much arrived), and `POST .../imports/<id>/restore` starts the job. Accepted: `.zip`
(Odoo's backup format: `dump.sql`, `filestore/`, `manifest.json`), `.dump` (`pg_dump -Fc`), `.sql` and `.sql.gz`.
Before the job starts, a zip is checked: a valid archive, every entry inside it (no absolute paths, no `..`, no
links), `dump.sql` present, and the Odoo version in `manifest.json` of the instance's major version. A dump without a
manifest is checked by the job, from the version of the `base` module recorded in the dump. The job backs up the
current state first (Rollback is offered afterwards), replaces the database and the filestore (a dump without a
filestore leaves it empty), neutralises the data unless `"neutralize": false`, and starts Odoo. Users keep their
passwords from the dump. An upload belongs to the person who started it and is removed after the import, when
cancelled, or after 24 hours without a new piece.

##### The files of an ERPNext site

An ERPNext instance takes the files of `bench backup --with-files` instead, while ERPNext is offered (`importable` of the
instance is true; **404** otherwise). Each file is an upload of its own, announced and sent as above, and `format` says
which part of the backup its name makes it: `database.sql.gz`, `files.tar`, `private-files.tar` or `site_config.json`.
The import is asked of the database's upload, with the ids of the others:

```json
POST /instances/shop/imports/<id of the database>/restore
{"uploads": ["<id>", "<id>", "<id>"], "accept_missing": false}
```

**202** is the job. **409** with `"code": "incomplete_backup"` and `"missing": [{"code", "text"}]` says what the backup is
without (`config`, `key`, `damaged_key`, `config_only`, `public_files`, `private_files`); the same request with
`"accept_missing": true` goes on without it. A production instance needs `confirm_production` and `confirm_stage` as above.
`neutralize` is refused (**400**): outside production the data is always made safe as a copy of production. The job checks
the whole of the files, the apps and their versions before it changes anything, backs up what the instance holds, and puts it
back when a step fails. When that fails too, or the panel was stopped in the middle, `import_unfinished` of the instance is
true: nothing starts it until `rollback`, `restore` or another import, and the regular check stops it when it runs.
`import_last_state_at` is then when the last state was taken that a deletion keeps, or `null`.

#### Stages

Every instance has a `stage`: `production`, `staging` or `development`. Instances made before stages existed are
`development` and behave exactly as before.

| | Development | Staging | Production |
| :--- | :--- | :--- | :--- |
| Paused when idle | when `auto_pause` | when `auto_pause` | never (`auto_pause: true` answers 409) |
| Deleted automatically | after `delete_after_days` | after `delete_after_days` (new ones: `STAGING_DELETE_AFTER_DAYS`) | never (`delete_after_days` other than 0 answers 409) |
| Daily backup | when `DAILY_BACKUPS` and used since the last one | the same, and `STAGING_DAILY_BACKUPS` | every day, used or not, whatever `DAILY_BACKUPS` says |
| Safe updates | when `SAFE_UPDATES` | when `SAFE_UPDATES` | always |
| New code automatically | `AUTO_UPDATE` for new ones | `AUTO_UPDATE` for new ones | `PRODUCTION_AUTO_UPDATE` for new ones (off by default) |

Change it with `PATCH /instances/<name>` (`instances.operate`, and `projects.manage` for the stage) and
`{"stage": "production"}`. A new instance needs `instances.create` in the stage it gets. Moving an instance into
production answers **409** when `MAX_PRODUCTION_INSTANCES` instances are in production already; otherwise its
lifetime becomes "keep" and its automatic pause is switched off. Moving one out of production needs
`"confirm_production": true` (400 without it) and `instances.delete` (403), as the instance can then expire; its
settings stay as they are. A lifetime sent in the same request is weighed with the new stage. Each change is in the audit log
("instance stage changed", with the stages before and after).

```
PATCH /api/v1/instances/sales-main  {"stage": "staging", "confirm_production": true}
  -> 200 {"data": {"name": "sales-main", "stage": "staging", ...}}
```

`restore` without `file` puts back the newest `manual`, `daily` or `deletion` backup of a database the instance has
(`restorable_backup` in `GET /instances/<name>`); 409 when there is none. With `file`, it may be any backup of the
same Odoo series (`series` in `GET /backups`): one of the instance's own `backups`, or, with `backups.manage` too,
another instance's (403 without it). A backup of an earlier, deleted instance with the same name is another
instance's: it is not in `backups`, not chosen without `file`, needs `backups.manage` and is neutralised. An unknown file answers 404, a backup of another series or an Enterprise backup
for a Community instance 400. The job (`"action": "Restore a backup"`) saves the current state as a `before-restore`
backup, stops Odoo, replaces the database and the filestore, sets the instance's public address again and starts
Odoo. Another instance's backup is loaded under this instance's database name and neutralised first (Odoo's
`neutralize` on Odoo 16 and later: mail servers, scheduled actions and integrations off; a new database identity);
the job's notes say so; its administrator (user 2) then gets this instance's admin password, and
`GET /instances/<name>/credentials` shows that administrator's `login`. When the backup is of a database the
instance does not have, the job fails and `error` says so.

`update` and `update-submodules` with `SAFE_UPDATES` on (the default): when the update changes the code, the job
first saves a `before-update` backup (for a paused instance only when modules will be upgraded), then pulls,
upgrades and restarts. If a later step fails (a pull that cannot fast-forward, a submodule, the module upgrade, or
Odoo not answering after the restart), the job puts the instance back: the previous commit of the repository and of
every submodule, the `before-update` backup when an upgrade ran or started, then Odoo restarted and checked. The job
ends `failed` and its `error` reads "The update to `<sha>` failed at `<step>`; the instance was put back to
`<previous sha>`." followed by the explanation of the failure, when there is one; `update_failure` of the instance
shows the same, and the audit log has an entry. An automatic update does not try a commit whose update was put back
again; `update` does. Two failures say nothing about the code and are tried again, which `error` says with the time: a
download that failed (Odoo is not restarted then), and a backup that failed (`UPDATE_BACKUP_RETRY_TIMES`,
`UPDATE_BACKUP_RETRY_MINUTES`). With `SAFE_UPDATES` off, updates run without the backup and the rollback, except on a
production instance, which is always updated this way. With `UPDATE_STOP_BEFORE_BACKUP` on (the default), an update that upgrades modules
stops Odoo first and then takes the backup, after the pull. When Odoo had started on the new version before the update was
put back, `UPDATE_KEEP_UNDONE_STATE` (on by default) first saves what the instance holds as a `manual` backup, and
`error` goes on with "Records written after the update are in the backup `<file>`, kept until <date>. They do not come back by themselves."

Seamless updates. On the Docker engine, an `update` whose changes need no module upgrade, of a running instance whose
mode is `seamless` (`SEAMLESS_UPDATES_PRODUCTION`, `_STAGING`, `_DEVELOPMENT`, or the branch's build option
`update_mode`), starts the new code beside the running Odoo, checks it, switches visitors to it and then lets the
instance's own Odoo take over the new code ([Seamless updates](manual/16-seamless-updates.md)). The job then has
`switch`: `{"mode": "seamless", "phase", "phases": [{"id", "status", "started_at", "finished_at"}],
"downtime_seconds", "fallback_reason"}`, with the phases `preparing`, `checking`, `switching`, `finishing` and
`done`, each `pending`, `running`, `done`, `failed` or `skipped`; the build in the branch's history keeps the same
`switch`. When the update cannot be seamless (it needs a module upgrade, a missing column, the engine, tests on each
update), `switch.mode` is `restart` with `fallback_reason`, and the usual update runs. When the new code fails its
checks the job fails before any visitor reaches it: `update_failure` says "visitors stayed on `<sha>`".

The deploy queue. A seamless update (a code-only relay, or an upgrade's rehearsal) starts only when the server has
room for its second copy of Odoo (`SEAMLESS_MEMORY_HEADROOM_PERCENT`) and fewer than `SEAMLESS_MAX_PARALLEL` run.
Otherwise a push waits in the deploy queue (`GET /deploy-queue`), and so does a push that arrives while another job
runs on the instance; `POST /instances/<name>/actions/update` then answers **202** with the queue item (`kind`
`deploy`, `position`, `reason`, `Location: /instances/<name>/deploy`) instead of a job. When the server stays full,
`SEAMLESS_WHEN_FULL_<STAGE>` (or the build option `when_full`) makes the update run as the usual restart (at once,
or after `SEAMLESS_QUEUE_MAX_WAIT_MINUTES`): its job's `switch.mode` is `restart` with the reason in
`fallback_reason`. A job that coalesced several pushes has `details.queued.pushes`, and the branch's history lists
the commits in between as `commit` entries with `status` `included`. The build itself has `merged`: `{"pushes",
"commits" (oldest first, at most `PUSH_COMMITS_SHOWN` before its own; empty until it ends), "total"}`, `null` for a
build of one push. A push to an idle instance waits in the same queue for more pushes first (`reason` `settling`);
`POST /instances/<name>/actions/update` never waits for them and takes them with it.

Upgrades with a hold. When the changes need a module upgrade and the instance's upgrade mode is `rehearse_then_hold`
(`SEAMLESS_UPGRADE_MODE_PRODUCTION`, `_STAGING`, `_DEVELOPMENT`, or the build option `upgrade_mode`), `switch.mode`
is `rehearse_then_hold` and its phases are `preparing`, `rehearsing`, `approval` (`skipped`, or `waiting` until
someone applies it), `holding`, `upgrading` and `done`; `switch.estimate_seconds` is the rehearsal's time and
`downtime_seconds` how long visitors were held. A rehearsal that fails fails the job and changes nothing; a long
upgrade (`SEAMLESS_LONG_UPGRADE_MINUTES`) whose action is `ask` ends the job with the upgrade waiting
(`pending_upgrade` in `GET /instances/<name>/deploy`) for `POST /instances/<name>/deploy/apply`.

`rollback` puts back the `before-restore` backup named in `rollback` of `GET /instances/<name>`; 409 when there is
none (also once the instance was rolled back to it; restoring that file with `restore` still puts it back). It
saves the current state as `before-rollback` first (never as `before-restore`, so it cannot replace what it
restores). Restoring the instance's own `before-restore` file with `restore` does the same.

```
POST /api/v1/instances/sales-main/actions/restore  {"file": "sales-main__sales_main__20261110-153001__manual.zip"}
  -> 202 {"data": {"id": "c3d41e0b7a92", "action": "Restore a backup", "status": "queued", ...}}
```

---

`search_history` stores only `{enabled, entries}` for the caller. `enabled` is the person's own choice from My account (`true` or `false`), or `null` while they have not chosen: then `SEARCH_HISTORY_DEFAULT` applies (nothing saved means the same, with no entries). The panel's settings are in `GET /session` as `search_history: {enabled, default}` (`SEARCH_HISTORY_ENABLED`, `SEARCH_HISTORY_DEFAULT`). `entries` has up to 50 page/project IDs with Unix-second `at` values, never query text or labels. Entries older than 90 days are omitted from reads and removed on writes. Switching off clears the entries in the same update; while the history is off for the person, or `SEARCH_HISTORY_ENABLED` is off, entries are neither returned nor stored. A `null` choice with no entries is not kept.

## 4. Examples

**Python**: [`examples/panel_api_client.py`](../examples/panel_api_client.py) is a complete client using only the
standard library. Copy it into your project:

```python
from panel_api_client import PanelAPI

api = PanelAPI("https://panel.example.com", token="sudoo_...", signing_secret="...")
for instance in api.instances():                    # follows the pages of the list
    print(instance["name"], instance["status"], instance["url"])

job = api.action("sales-main", "update")           # waits until the update is finished
print(job["status"], job["error"])                  # success None, or failed and the reason

job = api.create(repo="https://github.com/acme-co/sales", branch="feature-x", version="19.0",
                 edition="community", install_modules=True, delete_after_days=7)
print(job["status"], job["instance"])
```

A connected app with an [`instances` token](#the-instances-scope), calling for one of its users:

```python
odoo_module = PanelAPI("https://panel.example.com", token="sudoo_...", signing_secret="...",
                       acting_for="sara@example.com")      # signed as the sixth line
job = odoo_module.create(version="19.0", edition="community", delete_after_days=7)
print(job["instance"])                              # created_by: "api:<token name> for sara@example.com"
odoo_module.request("PATCH", f"/api/v1/instances/{job['instance']}", {"delete_after_days": 14})  # extend
```

**Shell** (bash with openssl):

```bash
URL=https://panel.example.com TOKEN=sudoo_... SECRET=...
call() {  # call METHOD PATH [JSON]
  local body="${3:-}" ts nonce sig
  ts=$(date +%s); nonce=$(openssl rand -hex 16)
  sig=$(printf '%s\n%s\n%s\n%s\n%s' "$ts" "$nonce" "$1" "$2" "$(printf '%s' "$body" | sha256sum | cut -d' ' -f1)" \
        | openssl dgst -sha256 -hmac "$SECRET" -hex | awk '{print $NF}')
  curl -s -X "$1" "$URL$2" -H "Authorization: Bearer $TOKEN" -H "X-Sudoo-Timestamp: $ts" \
       -H "X-Sudoo-Nonce: $nonce" -H "X-Sudoo-Signature: sha256=$sig" \
       ${body:+-H "Content-Type: application/json" --data "$body"}
}
call GET /api/v1/instances
call POST /api/v1/instances/sales-main/actions/restart '{}'
```

**A CI pipeline** that gives every pull request its own instance: create an instance from the pull request's branch
with `delete_after_days: 7`, post its `url` as a comment, and delete it when the pull request is closed.

---

## 5. Errors

Errors follow [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457) ("problem details"), with
`Content-Type: application/problem+json`:

```json
{
  "type": "about:blank",
  "title": "Bad Request",
  "status": 400,
  "detail": "Choose an Odoo version from the list.",
  "instance": "/api/v1/instances",
  "request_id": "5f0c9a3e2b8d4e7a9c1d0b6f3e2a1c4d"
}
```

`detail` says what is wrong and what to do; quote `request_id` when asking for help.

| Status | Meaning |
| :--- | :--- |
| 400 | A field is missing or not valid (also `X-Sudoo-Acting-For`); `detail` says which and what to send. A body sent as JSON that is not valid JSON (`{bad`) is refused, never read as an empty object. A text field with a control character, or with an invisible or direction-changing one (Unicode categories Cc and Cf, such as U+202E RIGHT-TO-LEFT OVERRIDE or a zero-width space, and the line and paragraph separators) is refused, in the caller's language; Arabic and other letters are accepted |
| 401 | Token, timestamp, nonce or signature not accepted, the session has ended, or a wrong e-mail address or password at `POST /session`; `detail` says which |
| 403 | The caller's role lacks the permission; `detail` names what is missing, for example "Your role cannot do this (delete instances)." A `read` token sending a change, an `instances` token calling anything [outside its scope](#the-instances-scope), a `developer` token calling anything [outside its scope](#the-developer-scope), a call refused because the panel was not linked to a Sudoo.sh account within `LINK_DEADLINE_DAYS` (new instances, moves into production, updates), a restricted session, a wrong setup code, and a reached instance limit (`MAX_INSTANCES`, `MAX_INSTANCES_PER_USER`, `MAX_RUNNING_INSTANCES`) are also 403, each with its own `detail` |
| 404 | No such instance, job, account, action or documentation page, or an address under `/api` the panel does not have (`/api` itself and other versions than `/api/v1` included, signed in or not) |
| 405 | The method is not allowed on this path |
| 409 | `POST /server/restart` while jobs are running |
| 415 | The body is not sent as JSON |
| 422 | Text with half of a character pair (a lone surrogate such as `\ud800`) anywhere in the body, keys included; a date or time in the address that is not a real time between 1970 and 9999 (`since`, `until`) |
| 429 | Too many requests per minute, too many refused calls, wrong passwords or wrong setup codes from this address (5 in 15 minutes), or a creation within `CREATE_COOLDOWN_MINUTES`; `Retry-After` says how many seconds to wait |
| 500 | Something unexpected on the server; quote the `request_id` |
| 502 | `POST /settings/test-email`: the mail server refused the message; `detail` has its answer |
| 503 | An e-mail code could not be sent |

---

## 6. Security notes

* The token is stored only as a SHA-256 hash, and the signing secret encrypted with the vault key. Neither is ever
  shown again; a lost one means creating a new token.
* A `write` token acts as an Administrator: it can do everything an administrator can, including deleting instances,
  reading Odoo passwords and managing accounts (but not the panel's settings). A `read` token acts as a Viewer. An
  `instances` token can only list, create, start, pause, restart, back up, extend and delete instances.
  Give each system its own token, with the `read` scope where reading is enough and the `instances` scope for a
  connected app such as the Odoo module, and revoke tokens that are no
  longer used.
* Every call is in the audit log as `api:<token name>` (`api:<token name> for <person>` with
  [`X-Sudoo-Acting-For`](#acting-for-someone)), and every refused call with its reason and address.
* Resources never contain passwords (Odoo admin, master password) or the server's ports; only
  `GET /instances/<name>/credentials` returns them, to callers with `instances.credentials`, and each read is in the
  audit log.
* API tokens do not open the panel's pages. The browser's session opens the API only from the panel's own
  address, and every change also needs the session's CSRF token, so another website cannot use a visitor's session.

---

## 7. Settings

The settings in `.env` are the defaults. A super admin (permission `settings.manage`) can change almost all of them
while the panel runs, on the **Settings** page or through the API; the change is kept in
`/opt/odoo/manager/settings.json` on top of `.env`. Each setting says when a change takes effect, in `applies`:

| `applies` | When | Which |
| :--- | :--- | :--- |
| `now` | At once, without a restart | Almost every setting: limits, sessions, e-mail, daily backups (`daily_backups`, `daily_backup_time`, `timezone`), Odoo images and versions, Enterprise paths, contact, accent colour (marked **live** in [Configuration](CONFIGURATION.md)) |
| `restart` | After the panel restarts (`POST /api/v1/server/restart`, or **Restart the panel** on the Settings page) | The settings that choose plugins: `mailer`, `second_factors`, `update_triggers`, `enterprise_source`, `auth`, `rate_limiter` |
| `env` | Only in `.env`; the API refuses a change with 400 | Folders, ports, the proxy's address, storage. `EXPOSURE` applies at restart; the API takes `direct`, `proxy` or `tunnel` and answers 409 for a change that would move the web service ([Public addresses](concepts/PUBLIC_ADDRESSES.md#8-changing-the-mode-later)) |

```json
GET /api/v1/settings
{
  "data": [
    {
      "key": "idle_hours", "env": "IDLE_HOURS",
      "value": 4, "env_value": 6, "changed_in_panel": true,
      "editable": true, "applies": "now", "pending_restart": false,
      "secret": false, "type": "number", "minimum": 0,
      "description": "Pause an instance after this many hours without visits; 0: never.",
      "problem": null, "invalid_value": null
    },
    ...
  ]
}
```

`pending_restart` is `true` for a `restart` setting whose new value is not in use yet. `editable` is `true` for
`now` and `restart` settings. `problem` says why a value in `.env` was not taken (for example "Input should be greater
than or equal to 1"); that setting uses its default meanwhile, and `invalid_value` is what `.env` holds (never for a
secret). A wrong value in `.env` never blocks a change of another setting, and the panel never rewrites `.env`: fix it
there, or set the setting in the panel.

| Request | Effect |
| :--- | :--- |
| `PATCH /api/v1/settings` `{"idle_hours": 4, "auto_pause": false}` | Change several at once; all are checked before any is kept |
| `PATCH /api/v1/settings` `{"idle_hours": null}` | Back to the `.env` value |
| `DELETE /api/v1/settings/idle_hours` | The same |
| `POST /api/v1/settings/test-email` `{"to": "you@example.com"}` | Send a test e-mail with the current mail settings |
| `POST /api/v1/alerts/test` `{"channel": "webhook", "webhook": 2}` | Send a test alert to webhook 2 (or `{"channel": "email"}`: to every alert recipient) |
| `POST /api/v1/server/restart` | Apply the `restart` settings; refused with 409 while jobs run |

A wrong value is refused with 400 and the setting's name (`IDLE_HOURS: Input should be greater than or equal to
0.`); a setting that can only be set in `.env` is refused with 400. Secrets (`smtp_password`,
`odoo_admin_password`, `github_webhook_secret`, `alert_webhook_<n>_url`, `alert_webhook_<n>_secret`) are write-only: `value` and `env_value` only say whether they are
set, and they are stored encrypted with the vault key. The audit log records their change as `SMTP_PASSWORD=(set)`,
never the value. Every change sends the `settings` [live event](#8-live-events).

---

## 8. Live events

`GET /api/v1/events` keeps the connection open and sends every change the moment it happens, as
[Server-Sent Events](https://html.spec.whatwg.org/multipage/server-sent-events.html), a standard every browser
reads with `EventSource`. Nothing needs to ask "anything new?" again and again: a job's progress, an instance going
online, new resource figures arrive by themselves.

```
id: 4182
event: job
data: {"key": "a12fff66a05d", "data": {"id": "a12fff66a05d", "status": "running", "steps": [...], ...}}

id: 4183
event: metrics
data: {"key": "", "data": {"server": {"cpu": 12.5, ...}, "instances": {"sales-main": {"cpu_percent": 3.1, ...}}}}
```

| Event | When | `data` |
| :--- | :--- | :--- |
| `instance` | An instance changed: status, code, address, settings, a job started or ended | The instance, as `GET /instances/<name>` |
| `instance.deleted` | An instance was deleted | `{"name"}` |
| `project` | A project changed: created, changed, deleted, a branch's stage changed (key: the project's id) | The project, as `GET /projects` lists it, or `{"id", "deleted": true}` |
| `build` | An entry of a branch's history was added or changed: a build started, ended or was dropped, a stage changed, a backup was restored (key: the entry's id); only for callers who may see the branch | The entry, as `GET /projects/<id>/builds/<build_id>`, or `{"id", "project", "branch", "removed": true}` for an update that found nothing new |
| `domains` | An instance's custom domains changed: added, removed, checked, issued, renewed (key: the instance) | As `GET /instances/<name>/domains` |
| `job` | A job started, moved to another step, reported progress on its running step (at most once a second), added a note or ended. A job's technical log is never sent (the `job.output` event of earlier versions is gone) | The job, as `GET /jobs/<id>` |
| `metrics` | Every `METRICS_INTERVAL_SECONDS` (5 by default) | The new figures, as `GET /metrics` ([Metrics](#9-metrics)) |
| `settings` | A setting was changed | `{"changed": ["idle_hours", ...]}` |
| `alert` | An alert was raised, repeated, resolved or delivered; only for callers with `audit.view` | The alert, as `GET /alerts` |
| `inbox` | A push or a build was added to the notification centre (key: its id); only for callers who may see its branch, never client accounts | The notification, as `GET /notifications` lists it (without `seen`), or `{"id", "project", "branch", "removed": true}` |
| `deploy` | A seamless update moved to another phase (key: the instance); only for callers who may see the instance | `{"instance", "job", "mode", "phase", "phases", "downtime_seconds", "fallback_reason"}` |
| `inbox.state` | The caller's own notification centre changed (seen, unseen, deleted), in another tab; only for that person | `{"changed": true}` |
| `reset` | After a reconnection, when more was missed than the panel keeps | `{}`: reload everything |

* `?topics=job,instance` sends only those events.
* A line starting with `:` is sent every 20 seconds to keep the connection open through proxies; ignore it.
* When the connection drops, `EventSource` reconnects by itself and sends the last `id` it received
  (`Last-Event-ID`); the stream starts with what was missed, only the latest state of each instance and job.
  Other clients can send `?last_event_id=` instead.
* An open stream checks its caller every minute and ends when the session was signed out or ended, the account was
  deleted, or the API token was revoked. Reconnecting then answers **401**.
* One account or API token can hold **8** streams at once; one more is answered **429**. The panel holds 500 in all;
  beyond that the answer is **503**. Both carry `Retry-After`: wait, then open the stream again. The panel's web
  app does this by itself.

In a browser (the session cookie is sent by itself):

```js
const events = new EventSource("/api/v1/events?topics=job,instance");
events.addEventListener("job", (message) => {
  const { data: job } = JSON.parse(message.data);
  console.log(job.action, job.status);
});
```

From another system, sign `GET /api/v1/events` like any other request; the signature's 5-minute window applies to
opening the stream, which then stays open. With the [Python client](../examples/panel_api_client.py):

```python
for event in api.events(topics=["job"]):
    print(event["event"], event["data"]["status"])
```

---

## 9. Metrics

The panel measures the server and every instance every `METRICS_INTERVAL_SECONDS` (5 seconds by default, 2 to 60,
changeable on the Settings page) and keeps one hour of figures in memory (they start again empty when the panel
restarts). Container figures come from a continuous `docker stats` stream.

| Figure | Meaning |
| :--- | :--- |
| `cpu_percent` | Share of the whole server's processor (all cores); for an instance, Odoo and its database together |
| `memory_percent`, `memory_bytes`, `memory_limit_bytes` | Memory in use, of the containers' limit (the server's memory when they have none) |
| `requests_per_minute` | Requests the gateway forwarded to Odoo: pages, RPC and API calls (the background traffic of open tabs is left out) |
| `error_rate_percent` | Share of those requests answered with a 5xx error; `null` without requests |
| `response_ms_avg`, `response_ms_p95` | Time until Odoo started answering: average, and the time 95 % of requests stayed under |
| `uptime_seconds` | Since Odoo's container started; `null` when it is not running |
| `disk_bytes` | Database and files, measured every 5 minutes while running |
| Server only: `memory_*_bytes`, `disk_percent`, `disk_*_bytes`, `load_1m`, `cores`, `uptime_seconds`, `instances_running`, `instances_total` | `instances_running`: how many instances run now |
| Server only: `panel_cpu_percent`, `panel_memory_bytes`, `panel_cpu_peak_percent`, `panel_memory_peak_bytes` | The panel's own use (its backend, its web service and, with `EXPOSURE=tunnel`, the connectors): now, and the highest over the history kept |

`GET /api/v1/metrics` returns the latest sample:

```json
{
  "data": {
    "at": 1794430123,
    "interval_seconds": 5,
    "server": {"cpu_percent": 12.5, "memory_percent": 61.2, "disk_percent": 48.0, "load_1m": 0.42, ...},
    "instances": {"sales-main": {"running": true, "cpu_percent": 3.2, "memory_percent": 30.1, ...}}
  }
}
```

`GET /api/v1/metrics/history?minutes=60` returns the history in **columns**, one list per figure, the shape chart
libraries draw from directly; `t` holds the times (Unix seconds):

```json
{
  "data": {
    "server": {"t": [1794426523, ...], "cpu_percent": [11.0, ...], "memory_percent": [...], "disk_percent": [...], "load_1m": [...],
               "instances_running": [3, ...]},
    "instances": {"sales-main": {"t": [...], "cpu_percent": [...], "memory_percent": [...], "requests_per_minute": [...], ...}}
  },
  "meta": {"minutes": 60, "interval_seconds": 5}
}
```

A dashboard loads the history once, then appends the sample of every `metrics` [live event](#8-live-events).

Longer ranges of one instance come from the figures kept on disk (`METRICS_HISTORY_DAYS`, 7 days by default):
`GET /api/v1/instances/<name>/metrics/history?range=7d` (`1h`, `6h`, `24h`, `2d`, `7d` or `30d`) returns
`range`, `seconds`, `step_seconds` (seconds between two points: every measurement, 300 or 3600), `available`,
`reason`, `kept_days` and `history` in the same columns. A time the panel did not measure has one point with empty
figures, so a chart breaks its line there. A range longer than `METRICS_HISTORY_DAYS` has `available` false, an
empty `history` and the `reason`. `GET /api/v1/metrics/ranges` lists every range with `available`, `reason` and
`kept_days`, so a range picker can grey out those not kept.

`GET /metrics` and the `metrics` event also carry `capacity`, the estimate below (`null` before the first
measurement).

### Capacity

`GET /api/v1/server/capacity` says how many instances the server can run at the same time comfortably, so a tool
can check before it creates or starts one. How the figures are made, in plain language:
[How many instances can my server run?](ADMIN_GUIDE.md#how-many-instances-can-my-server-run).

```json
{
  "data": {
    "comfortable": 9, "running": 9, "headroom": 0, "limited_by": "memory",
    "warning": true,
    "message": "This server can run about 9 instances at once; 9 are running. Starting another may slow every instance.",
    "overloaded": false, "alert": null, "memory_percent": 71.4, "warning_percent": 85,
    "hard_limit": null, "blocked": false,
    "memory": {"total_bytes": 8589934592, "reserve_bytes": 1073741824, "panel_bytes": 314572800,
               "usable_bytes": 7201619968, "per_instance_bytes": 734003200, "per_instance_source": "default",
               "instance_average_bytes": null, "instance_peak_bytes": null, "instance_largest_bytes": null,
               "measured_instances": 0, "instances": 9},
    "processor": {"cores": 4, "panel_percent": 0.6, "per_instance_percent": null, "instances": null},
    "disk": {"free_bytes": 128849018880, "instance_average_bytes": 1610612736, "more_instances": 80},
    "by_version": [],
    "panel": {"cpu_percent": 0.4, "cpu_peak_percent": 3.1, "memory_bytes": 251658240, "memory_peak_bytes": 314572800,
              "parts": {"backend": {"cpu_percent": 0.3, "memory_bytes": 167772160, "containers": 1},
                        "web": {"cpu_percent": 0.0, "memory_bytes": 20971520, "containers": 1},
                        "connectors": {"cpu_percent": 0.1, "memory_bytes": 62914560, "containers": 3}}}
  }
}
```

| Field | Meaning |
| :--- | :--- |
| `comfortable` | Instances that can run at once: `memory.instances`, or `processor.instances` when that is lower (`limited_by`) |
| `running`, `headroom` | Instances running now or being created or started, and `comfortable - running` (negative when over) |
| `warning`, `message` | `true` when starting one more goes beyond `comfortable`, with the sentence the panel shows |
| `overloaded`, `alert` | `true` when the server's memory use reached `warning_percent` (`CAPACITY_WARNING_PERCENT`) or more instances run than `comfortable`, with the dashboard's sentence |
| `hard_limit`, `blocked` | `MAX_RUNNING_INSTANCES` (`null` when off), and whether creating or starting one more is refused now (403) |
| `running_production` | How many of the running instances are production ones: they count in `running` but a limit never refuses them |
| `memory` | `usable_bytes = total_bytes - reserve_bytes - panel_bytes`; `per_instance_bytes` is the measured peak of a running instance, averaged over `measured_instances`, or `CAPACITY_INSTANCE_MEMORY_MB` (`per_instance_source: "default"`) |
| `processor` | The average share of the server's processor one running instance uses; `instances`: how many fit under `warning_percent` (`null` before one is measured) |
| `disk` | Free disk, the average size of an instance (database and files) and how many more of that size fit |
| `by_version` | Per Odoo version, once instances of it were measured: `{"version": "18.0", "instances": 3, "average_bytes", "peak_bytes"}` |
| `panel` | The panel's own use: now, the highest over the history, and by part |
| `reservations` | The memory all instances reserve under load (their stage's `PRIORITY_*MEMORY_RESERVATION_*`): `total_bytes` and `by_stage` ([Resources and priority](ADMIN_GUIDE.md#resources-and-priority)) |

The estimate is never a refusal unless `MAX_RUNNING_INSTANCES` is set: then `POST /instances` and the `start` action
answer 403 with `detail` "This server runs at most 9 instances at once and 9 are running or starting. Pause one
first." while that many run. A production instance is never refused by it (it counts in the total). With
`MAX_RUNNING_NON_PRODUCTION_PER_USER` (or the number on the person's account) the same two routes, and the upgrade
test, answer 403 "You have 2 of your 2 running instances (not counting production) running or starting. Pause one of
yours first." for the person who created the instance; both limits are off by default.

---

## 10. Signing in from a web app

On a new server there is no account yet. `GET /api/v1/setup` answers `{"needed": true}`, and the first account is
created with the setup code the installer printed (`docker exec sudoo-panel sudoo.sh setup-code` shows it again):

```
POST /api/v1/setup  {"setup_code": "K7QH-3MXP-9TAD", "password": "...",
                     "first_name": "Sam", "last_name": "Lee", "email": "sam@example.com", "phone": ""}
  -> 201 {"data": {"user": "sam", "role": "super_admin", "csrf_token": "...", ...}}    signed in
```

`email` and `first_name` are required. Without `username`, the user name is made from the e-mail address (here
`sam`); it is the account's key in `user` and in `/users/<name>`. The password follows the
[password rules](USER_MANUAL.md#password-rules). The code works once. A wrong one is 403; 5 wrong ones from an address in 15 minutes block it (429). Once an account
exists, `POST /api/v1/setup` is refused with 400.

The panel's own web app then signs in with a session cookie. Without a second factor it is one call; with one, two:

```
POST /api/v1/session            {"username": "sam@example.com", "password": "..."}
  -> 201 {"data": {"user": "sam", "csrf_token": "...", ...}}                 signed in
  -> 200 {"data": {"second_factor": {
            "methods": [{"name": "totp", "label": "Authenticator app"}, {"name": "email", "label": "E-mail code"}],
            "sent_to": "s***@example.com"}}}                                   a code is needed

POST /api/v1/session/second-factor/email          (only to send a new e-mail code)
POST /api/v1/session/second-factor  {"method": "totp", "code": "123456"}
  -> 201 {"data": {"user": "sam", "csrf_token": "...", ...}}
```

`username` takes the e-mail address or the user name. A wrong e-mail address and a wrong password give the same
**401** "Wrong e-mail address or password.", in the same time.

Between the two calls the session opens nothing, for 5 minutes at most.

Project roles (`GET /api/v1/projects/<id>/access` has `model`, `roles` and the matrix): `PUT .../access/matrix`
`{"matrix": {"developer": {"staging": ["instances.view", "instances.connect"]}}}` (null: the defaults), `GET
.../access/people` (who can do what), `GET`/`POST .../access/model` (preview and switch a project of the earlier
model), and temporary access: `GET`/`POST /api/v1/projects/<id>/role-requests` (`{"stage", "level", "hours",
"reason"}`), `POST .../role-requests/<rid>/approve|refuse`, `DELETE .../role-requests/<rid>`. A refused right in a
project answers 403 with a sentence that names the role, the right and the stage.

`GET /api/v1/session/options` (public) says which other ways the page offers, `{"password", "email_code", "github",
"passkey"}` (true or false; `passkey` at the panel's own address once it has a public address, while `PASSKEYS` is on
or any account still has a passkey). Each is a first step like the password; the second factor follows the same way:

```
POST /api/v1/session/email-code         {"email": "sam@example.com"}
  -> 200 {"data": {"sent_to": "s***@example.com"}}       the same answer whether or not an account uses it
POST /api/v1/session/email-code/verify  {"email": "sam@example.com", "code": "123456"}
  -> 201 signed in, or 200 {"second_factor": ...}

POST /api/v1/session/github             {}
  -> 200 {"data": {"url": "https://github.com/login/oauth/authorize?..."}}    the browser goes there
POST /api/v1/session/github/callback    {"code", "state"}      what GitHub sent back to /login/github
  -> 201 signed in, 200 {"second_factor": ...}, or 200 {"linked": "<login>"} after POST /api/v1/account/github
```

The state is bound to the session cookie that started the flow and works once (10 minutes). Wrong e-mail codes
count like wrong passwords; refused GitHub sign-ins are 403 with the reason. An account whose methods do not include
the one used is refused with 403 (`PATCH /api/v1/users/<name>` `{"sign_in_methods": [...]}` chooses them;
`DELETE /api/v1/users/<name>/github` unlinks GitHub; `DELETE /api/v1/account/github` unlinks one's own).

A signed-in session can be **restricted** (`"restricted"` in the answer). Only `/api/v1/session`,
`/api/v1/account` and `/api/v1/contact` answer until the task is done:

| `restricted` | Why | Done with |
| :--- | :--- | :--- |
| `"password"` | The password was set by someone else (a new account, or `POST /users/<name>/password`) with `must_change_password` | `PUT /api/v1/session/password` `{"current", "new"}` |
| `"second_factor"` | `REQUIRE_SECOND_FACTOR` applies and the account has no second factor (`"must_set_up_second_factor": true`) | setting one up, as below |

Setting up an authenticator app:

```
POST /api/v1/account/second-factors/totp   {}      -> {"secret": "JBSW...", "otpauth_uri": "otpauth://totp/..."}
                                                       (show the URI as a QR code)
PUT  /api/v1/account/second-factors/totp   {"code": "123456"}
  -> 200 {"data": [...factors], "meta": {"recovery_codes": ["k7m2p-x9qrt", ...]}}   show them once
```

With the app set up, the sign-in challenge also lists `{"name": "recovery", "label": "Recovery code"}`: a lost phone
signs in with `POST /api/v1/session/second-factor {"method": "recovery", "code": "k7m2p-x9qrt"}`. Every successful
sign-in is e-mailed to the account when `SIGN_IN_EMAIL` applies.

Passkeys (`PASSKEYS`, off by default; off stops only new ones). Each ceremony is an options call that returns a
`ceremony` token and the WebAuthn options as JSON (binary values in base64url), then the browser's answer with the
same token. The token is kept on the server as a keyed digest for 5 minutes and works once, also after a failed try.
The relying party is the panel itself: RP id the host of its public address, and the origin in the client data must
be that address's origin exactly.

```
POST /api/v1/session/passkey/options    {}                         -> {"ceremony", "options"}
POST /api/v1/session/passkey            {"ceremony", "credential"} -> 201 signed in (no second step)

with a password first, a passkey as the second step ({"name": "passkey"} is listed first in second_factor.methods):
POST /api/v1/session/second-factor/passkey/options  {}                         -> {"ceremony", "options"}
POST /api/v1/session/second-factor/passkey/verify   {"ceremony", "credential"} -> 201 signed in
```

A passkey counts as a second factor (it satisfies `REQUIRE_SECOND_FACTOR` and the `second_factor` restriction); it is
not a backup method, so it makes no recovery codes.

API tokens are not affected: a token already is something only its system has.

`GET /api/v1/session` returns the same document at any time; read `permissions` from it to decide which controls
to show.

---

## 11. Limits

**Requests per minute.** Every caller (signed-in user, API token, or address before signing in) may send
`RATE_LIMIT_READS_PER_MINUTE` reading requests (600) and `RATE_LIMIT_CHANGES_PER_MINUTE` changing ones (60). Answers
carry the standard fields:

```
RateLimit-Limit: 60
RateLimit-Remaining: 57
RateLimit-Reset: 41          seconds until the window has moved on
```

Over the limit: `429 Too Many Requests` and `Retry-After`. Well-behaved clients wait that long.

**Requests at once.** The panel works on at most `MAX_CONCURRENT_REQUESTS` requests at once (8); the next ones wait
their turn for up to `REQUEST_QUEUE_SECONDS` (10). One still waiting then is answered `503 Service Unavailable` with
`Retry-After: 5` and the problem detail "The panel is busy. Try again in a few seconds."; nothing was done, so it is
safe to send again.

**Instances.** `MAX_INSTANCES` (server), `MAX_INSTANCES_PER_USER` and `CREATE_COOLDOWN_MINUTES` limit creation; all
are off (0) unless set, and can be changed on the Settings page. Before offering **New instance**, ask:

```json
GET /api/v1/instance-quota
{"data": {"instances": 4, "max_instances": 10, "own_instances": 2, "max_instances_per_user": 3,
          "cooldown_minutes": 60, "next_creation_at": 1794433723}}
```

With [`X-Sudoo-Acting-For`](#acting-for-someone) the caller is `api:<token name> for <person>`: `own_instances`,
`MAX_INSTANCES_PER_USER` and the waiting time then count per person.

`next_creation_at` (Unix time) is set while the caller has to wait. A creation that breaks a limit is refused with
403 (a number is reached) or 429 with `Retry-After` (wait). Creations that are queued or running count as instances
(of whoever started them), in `instances` and `own_instances` too, so creations started together cannot pass a limit.

---

## 12. Web shell

The Shell tab of the web app ([User manual](USER_MANUAL.md#the-shell-tab)) uses these calls. They are for a person
signed in to the panel: **no API token can obtain a ticket**, whatever its scope (403).

| Method and path | Permission | Body | Answer |
| :--- | :--- | :--- | :--- |
| `GET /instances/<name>/shell` | `instances.view` | | What the caller may open here, and why not: `{"enabled", "production", "running", "status", "targets": {"shell" \| "odoo-shell" \| "psql": {"allowed": true, "user", "recorded"} or {"allowed": false, "code", "reason"}}, "root": {...}, "limits": {"idle_minutes", "max_minutes", "per_user", "per_instance"}, "open", "open_mine"}` An instance that runs something else than Odoo has "shell", "console" (the application's own) and "database" instead, and nothing as root |
| `POST /instances/<name>/shell/tickets` | `instances.shell` (`psql`: `instances.database_shell`) | `{"target": "shell", "as_root": false, "confirm_production": false}` | **201** `{"ticket", "expires_in", "socket", "protocol": "sudoo.shell.v1", "target", "container", "container_user", "root", "production", "recorded"}`. While `SHELL_REQUIRES_2FA` is on (the default) it also needs, as Connect as, an account with a second factor (**403** `"second_factor_required"`) and a fresh "Confirm it's you" check of the session (**403** `"confirm_required"`) |
| `GET /instances/<name>/shell/socket` | the ticket | WebSocket, see below | 101 Switching Protocols |
| `GET /shells?instance=<name>` | `shells.supervise` | | Open shells, then past ones (newest first): `id`, `instance`, `target`, `container_user`, `root`, `production`, `user`, `ip`, `started_at`, `ended_at`, `duration_seconds`, `reason`, `recorded`, `recording` (can be played), `open` |
| `DELETE /shells/<id>` | `shells.supervise` | | **204**; the shell closes with reason `ended` |
| `GET /shells/<id>/recording` | `shells.supervise` | | `{"session", "header", "events"}`: an [asciicast v2](https://docs.asciinema.org/manual/asciicast/v2/) recording, `events` as `[seconds, "o" \| "r" \| "m", text]` (output, new size `COLSxROWS`, note). What is typed is never recorded; recordings made by 3.10.3 and earlier may also hold `"i"` (input) events. Audit-logged. |

Refusals of a ticket: 400 (unknown target; production not confirmed: `"confirm_production": true` is needed every
time; `as_root` for another target than `shell`), 403 (shells off, no permission, an API token, production or root
rules), 404 (no such instance), 409 (the instance is not running), 429 (the person or the instance has as many
shells as allowed, counting tickets not used yet; or five tickets are waiting).

**The socket.** Open `wss://<panel>/api/v1/instances/<name>/shell/socket?cols=120&rows=32` from the panel's page
(the `Origin` header must be the panel's address) within `expires_in` seconds, offering two subprotocols:
`sudoo.shell.v1` and `ticket.<ticket>`. The panel session cookie must be the one the ticket was issued to. Before
the upgrade, a refusal is a plain HTTP answer: 400 (subprotocols missing), 401 (ticket unknown, used or expired; or
no session), 403 (wrong origin, another session or instance, rules), 409 (container not running or not the
panel's), 429 (limits). A ticket works once, refused or not.

| Direction | Frame | Meaning |
| :--- | :--- | :--- |
| browser to panel | binary | What is typed, as bytes (at most 64 KB per message) |
| browser to panel | text | `{"type": "resize", "cols": 120, "rows": 32}` |
| panel to browser | binary | What the terminal shows |
| panel to browser | text | `{"type": "ready", "session", "instance", "target", "container", "container_user", "user", "root", "production", "recorded", "idle_seconds", "max_seconds", "started"}` |
| panel to browser | text | `{"type": "notice", "code": "idle" \| "ending", "seconds": 60}`: the shell closes soon |
| panel to browser | text | `{"type": "closed", "reason", "detail"}`, then the socket closes (1000 when the process ended or the browser closed, 4000 otherwise) |

Reasons: `exit` (the program ended), `closed` (the browser closed), `idle`, `max-length`, `not-allowed` (session
ended or rules changed; checked every 15 seconds), `ended` (by a super admin), `stopping` (the panel stopped),
`recording-full`, `error`. Whatever the reason, every process of the shell is then ended.

---

## 13. Code profiler

The Tools tab of the web app ([User manual](USER_MANUAL.md#the-tools-tab)) uses these calls. Every one needs
`instances.profile` in the instance (super admins and administrators, plus the roles `PROFILER_ROLES` adds; project
access and locked branches apply). How it works: [Admin guide](ADMIN_GUIDE.md#28-code-profiler).

| Method and path | Body | Answer |
| :--- | :--- | :--- |
| `GET /instances/<name>/profiler` | | 200, `enabled`, `production`, `production_allowed`, `running` (the instance runs), `status`, `max_minutes`, `keep`, `rate`, `current` (the recording being made, or `null`: `id`, `phase` `preparing`, `recording` or `saving`, `minutes`, `user`, `started_at`, `recording_since`, `ends_at`, `stopping`, `production`), `last_error` (`message`, `code`, `at`, or `null`), `recordings` (newest first: `id`, `user`, `minutes`, `seconds`, `samples`, `threads`, `rate`, `size`, `started_at`, `ended_at`, `stopped_early`, `production`, `links`) |
| `POST /instances/<name>/profiler` | `{"minutes": 1}` (1 to `PROFILER_MAX_MINUTES`); a production instance also `"confirm_production": true` | **202**, the recording being made; 400 for minutes out of range or a missing confirmation, 403 when the profiler or production profiles are off, **409** when the instance is not running or a recording of it is being made. Audit-logged |
| `POST /instances/<name>/profiler/stop` | | **202**, the recording, `stopping: true`: py-spy writes what it has; 409 when nothing is recorded. Audit-logged |
| `GET /instances/<name>/profiles/<id>` | | 200, the recording and its `tree`: `total` (samples), `seconds`, `threads` (`name`, `samples`), `root` (the call tree: `n` name, `w` file and line, `v` samples, `c` children; the first level is the threads, calls under 0.02% of the samples are left out) and `top` (the functions with the most samples in their own code: `name`, `where`, `self`, `total`) |
| `GET /instances/<name>/profiles/<id>/download` | | 200, the speedscope file (`application/json`, attachment), for speedscope.app or another viewer; the processes' command lines are removed from it. Audit-logged |
| `DELETE /instances/<name>/profiles/<id>` | | **204**. Audit-logged |

---

## 14. Client portal

How it works: [Admin guide, Client portal](ADMIN_GUIDE.md#30-client-portal). A project's resource has
`client_access` (the project's switch, or `null` without a client), and so has each branch of
`GET /projects/<id>` and each instance: `state` (`open`, `closed`, `timed`), `until`, `scope` (`project`, or `branch`
for a branch's own switch), `changed_by`, `changed_at`, `emergency_allowed`, `clients`, and `lets_you_through` where
the answer is for you. Inside a closure the usual calls answer 403 with "closed by its client".

The panel's people:

| Method and path | Body | Answer |
| :--- | :--- | :--- |
| `GET /projects/<id>/clients` | | 200, `clients`, `invited`, `project` and `branches` (switches), `allow`, `emergency_allowed`, `passes`, `requests`; `meta`: `may_manage`, `may_force`, `emergency_minutes`, `request_hours`, `request_max_hours`, `portal_url` (`instances.view` in the project) |
| `POST /projects/<id>/clients` | `{"email", "first_name"?, "last_name"?, "backups"?, "shell"?}` | **201**: an existing client account is added, a new address invited (`clients.manage` and `projects.access` in the project; 402 without the premium teams package, 403 without the plan's `client_portal`; 409 for a staff address or a closed project) |
| `PATCH /projects/<id>/clients/<name>` | `{"backups"?, "shell"?}` | 200 (as POST) |
| `DELETE /projects/<id>/clients/<name>` | | **204** (`clients.manage`; 409 for the only client of a closed project) |
| `GET /projects/<id>/access-requests` | | 200, the requests: `id`, `branch`, `by`, `reason`, `hours`, `status` (`pending`, `approved`, `refused`, `lapsed`), `asked_at`, `decided_by`, `decided_at`, `people`, `until`, `note` |
| `POST /projects/<id>/access-requests` | `{"branch"?, "reason", "hours"?}` | **201**, the request; 409 when it is open or you asked already. The clients are e-mailed |
| `POST /projects/<id>/emergency-access` | `{"branch"?, "reason", "confirm"}` (`confirm`: the branch's name, or the project's id) | **201**, the access (`id`, `kind`, `branch`, `people`, `until`, `reason`); 403 unless a signed-in super admin, or when the client turned it off. The clients are e-mailed at once |

The client (a client account's session; nothing else is open to it):

| Method and path | Body | Answer |
| :--- | :--- | :--- |
| `GET /client/projects` | | 200, its projects: `id`, `name`, `switch`, `closed_branches`, `pending_requests`, `emergency_active`, `instances` |
| `GET /client/projects/<id>` | | 200, the project with `branches` (`name`, `stage`, `switch`, `instances`: `name`, `status`, `stage`, `url`, `odoo` (its version; `null` for an instance that runs something else, which `runs` names: `ERPNext 16`)), `allow`, `people` (whom it may name), `emergency_allowed`, `passes`, `requests`, `notices` (emergency access of the last 7 days), `given`; `meta`: `open_hours`, `open_max_hours`, `request_max_hours`, `emergency_minutes` |
| `PUT /client/projects/<id>/switch` | `{"branch"?, "state", "hours"?, "inherit"?}` | 200, or **202** (below) |
| `PUT /client/projects/<id>/allow` | `{"people": [names]}` | 200, or **202** (below) |
| `PUT /client/projects/<id>/emergency` | `{"allowed": bool}` | 200, or **202** (below) |
| `PUT /client/projects/<id>/lock` | `{"branch"?, "locked": bool, "reason"?}` | 200, or **202** (below): the client's lock of the branch, or of the whole project without `branch` |
| `POST /client/confirmations/<id>` | `{"code"}` or `{"token"}` (the link's secret) | 200 `{"done": true, "project"}`: the change that waited is made; 401 for a wrong code, 403 from another session, 410 used or expired |
| `DELETE /client/confirmations/<id>` | | **204**: the change that waited is dropped |
| `DELETE /client/projects/<id>/passes/<pass>` | | **204** |
| `POST /client/requests/<id>/approve` | `{"hours"?, "people"?, "note"?}` | 200, or **202** (below) |
| `POST /client/requests/<id>/refuse` | `{"note"?}` | 200, the request |
| `GET /client/projects/<id>/backups` | | 200, its instances' backups where it was given them (download: `GET /backups/<file>`) |
| `GET /client/projects/<id>/activity` | `?kind=all\|access&limit&offset` | 200, the project's audit entries (`at`, `user`, `event`, `allowed`, `branch`, `instance`, `detail`, `address` (its own only), `emergency`) |
| `GET /client/projects/<id>/activity/export` | `?kind=` | 200, CSV (the audit export's columns), a year at most |

While `CLIENT_CONFIRMATIONS` is on, the switch, locks, emergency access, the people let in and approvals answer
**202** `{"done": false, "confirmation": {"id", "kind", "summary", "asked_at", "expires_at", "status"}}`: the change
waits until the client confirms it (`POST /client/confirmations/<id>`), and `GET /client/projects/<id>` lists those
waiting in `confirmations` (and the project's lock in `locked`; each switch has `locked` too). With it off they answer
200 `{"done": true}` at once.

`GET /portal` (public) says whether the address is the portal's (`portal`), with `name` (`PORTAL_NAME`),
`brand_color` and `company` (`{"name", "logo_url"}`: the company's own name and logo from the Selling settings, or
nulls; the sign-in page shows them); `POST /session` answers 200 `{"redirect": {"address", "url"}}` when the account signs in at the other
address.

---

## 15. Maintenance windows

How it works: [Admin guide, Maintenance windows](ADMIN_GUIDE.md#32-maintenance-windows). Items arrive only from the
hub, signed. Times are ISO 8601 with the offset of `TIMEZONE`; a `start` without an offset is read in `TIMEZONE`.

An item: `id`, `kind` (`panel_update`, `odoo_images`, `restart`, `custom`), `scope` (`panel`, `server`, `instance`,
`project`), `targets`, `version`, `title` and `reason` (`en`, `ar`), `estimated_minutes`, `earliest_start`,
`deadline` (the latest start), `required`, `status` (`proposed`, `scheduled`, `running`, `done`, `failed`,
`cancelled`), `window` (`start`, `end`, `source`: `panel`, `client`, `account` or `default`, `chosen_by`,
`chosen_at`; `null` before a choice), `choose_from` and `choose_until`, `presets` (`id`: `tonight`, `weekend` or
`default`, `start`, `end`), `auto_at` and `default_start` (when and where the default window applies), `instances`
(`name`, `stage`, `project`, `held`: why it would be skipped), `approvals` (projects whose client let it run),
`steps` (`name`, `instance`, `stage`, `status`, `job`, `detail`), `detail`, `received_at`, `started_at`,
`finished_at`.

| Method and path | Body | Answer |
| :--- | :--- | :--- |
| `GET /maintenance` | | 200, the open items and those that ended in the last 30 days; `meta`: `timezone`, `lead_minutes`, `default_window`, `default_days`, `tonight_time`, `weekend_day`, `reminder_hours`, `client_choice`, `may_choose` (`instances.view`) |
| `PUT /maintenance/<id>/window` | `{"preset": "tonight" \| "weekend" \| "default"}` or `{"start": "2026-11-29T02:00"}` | 200, the item with only the instances the caller may see, as `GET /maintenance` shows it (`maintenance.manage`); 404 for an item that works only on instances hidden from the caller; 409 once it runs or ended; 422 outside its bounds |
| `GET /client/maintenance` | | 200 (a client): the items that work on its projects, with only its instances, `projects` and `held` (its closed or locked ones); `meta` as above with `confirmations` |
| `PUT /client/maintenance/<id>/window` | as above | 200 `{"done": true}`, or **202** `{"confirmation"}` while `CLIENT_CONFIRMATIONS` is on; 403 unless `MAINTENANCE_CLIENT_CHOICE` |
| `POST /client/maintenance/<id>/approve` | `{"project"?}` | the same: lets it run on that closed or locked project |

**Updates** (`src/sudoo/panel_updates.py`, super admins only: `updates.manage`, which the administrator role does not
have). The answer of each call is the page: `current`, `latest` (`version`, `class`: `major`, `minor` or `patch`,
`newer`, `notes`, `url`, `checked_at`, `source`; `null` until a release is known), `planned` (the maintenance item),
`needs_confirmation`, `history`, `rules`.

| Method and path | Body | Answer |
| :--- | :--- | :--- |
| `GET /updates` | | 200 |
| `POST /updates/check` | | 200 after reading the latest release; 409 while `UPDATE_RELEASE_SOURCE` is `off` (the default: nothing is read from outside) |
| `POST /updates/plan` | `{"version", "mode": "now" \| "window" \| "at", "start"?}` | 200; a major update is confirmed by this call, a standing rule never confirms one; 409 for a version that is not newer than the installed one, or while it runs |

`GET /public-status/<token>` also has `maintenance`: running or scheduled within 14 days on the project's instances
(`kind`, `title`, `status`, `window_start`, `window_end`; never the reason).

**The hub's side** (signed both ways, [Security](SECURITY.md#22-maintenance-windows)): the heartbeat's answer carries
the command `maintenance` (its payload: `maintenance_id`, `kind`, `scope`, `targets`, `version`, `reason`,
`estimated_minutes`, `earliest_start`, `deadline`, `required`), acknowledged `done` when recorded or `failed` with the
allow-list's reason, and the lease's claim `maintenance` (each item with `status`, `window_start`, `window_end`,
`window_source`, `chosen_by`, `updated_at`). The panel reports with `POST /api/v1/maintenance/<id>/report`
(`status`: `scheduled` with `window_start`, `window_end`, `window_source`, `chosen_by`; `running`, `done` or
`failed` with `steps` and `detail`).

### Sensitive routes and settings

The confirmation window ("Confirm it's you"): one check opens it for every sensitive action of that browser session, for `CONFIRM_WINDOW_MINUTES` (default 15, 5 to 60). A sign-in that finished opens it too (`SIGN_IN_CONFIRMS`, on by default), under the same rules: a second factor or a passkey always; the password, an e-mail sign-in code or GitHub alone only when the account has no second factor and no passkey (such a weaker window stops counting once the account has one). A restricted session (a password or a second factor still to set up) gets nothing. It is never renewed by use; signing out, changing the password, ending the other sessions or `DELETE /session/confirm` ends it, and it never works in another session or for another account. Its length is never in an answer.

**Being away ends it.** The session keeps the time of the last request that carried the header `X-Sudoo-Activity: 1`. When the gap since then is longer than `CONFIRM_IDLE_MINUTES` (default 5, 1 to 30), the window is removed on the next request, whatever it is. The web app sends the header only with requests that follow a real input of the person (a change within 10 seconds of one, a page read within a second), never with background polls or refetches; it also ends the window itself with `DELETE /session/confirm` when there was no input for that long, when the tab was hidden longer, or after the computer slept. A client that never sends the header keeps the window for at most `CONFIRM_IDLE_MINUTES` after the check.

| Call | Body | Answer |
|---|---|---|
| `GET /session/confirm` | | `{"confirmed", "methods", "idle_minutes"}` (no end time: the person is simply asked again when the window has ended). `methods` is computed from the account: `passkey` (it has one), `totp`, `email` (set up), `recovery` (authenticator app with codes left), and `password` only when the account has no second factor and no passkey |
| `POST /session/confirm` | `{"method": "totp" \| "email" \| "recovery", "code"}`, `{"method": "passkey", "ceremony", "credential"}` or `{"method": "password", "password"}` | 200, the same as GET. 400 for a wrong code or password, or a method the account does not have (`password` with a second factor is always refused). Failures count like wrong sign-ins: 429 while limited |
| `POST /session/confirm/email` | | `{"sent_to"}` (masked): an e-mailed code for this check only (never a sign-in code), tied to this session. 429 when asked again too soon |
| `POST /session/confirm/passkey/options` | | `{"ceremony", "options"}` for `navigator.credentials.get()`, bound to this account and session |
| `DELETE /session/confirm` | | 204: the window ends now (the web app calls it quietly when the person is away) |

Every guarded call without a valid window answers 403 with `{"code": "confirm_required", "methods": [...]}` next to the usual problem fields; the web app then asks once and sends the call again. A call that needs a second factor and comes from an account without one answers 403 with `{"code": "second_factor_required"}`. The guarded calls no longer need a password in the body. For older clients: an account with no second factor and no passkey may still send its password (`password`, or `confirm_password` where the body already uses `password`); it is checked and starts the window. With a second factor, a password alone is never enough. Each check is audited as "confirmed it's you", "confirmation refused" or "confirmation locked". The older `POST /credential-step-up` (password and a code) still works and opens the same window.

| Route | Needs |
| --- | --- |
| `POST /instances/<name>/admin-password/reveal`, `.../master-password/reveal`, `.../admin-password/rotate` | the caller's `password`, a fresh check, and an enrolled factor: an account without one gets 403 "Set up an authenticator to view instance passwords." (no password-only read). Master: super admin only |
| `DELETE`/`POST /account/second-factors/<name>`, `POST /account/recovery-codes` | the caller's `password`; with a factor set up, also a fresh check. The first factor needs the password. An account with no password is refused (403, "signs in without a password"), for begin and finish alike, so a challenge made earlier cannot finish either. One exception: the authenticator app (`totp`) as the first and only factor, from the restricted session the panel made at a GitHub or e-mail-code sign-in because a second factor is required and none exists. It takes no address; an e-mail factor, a session that is not restricted, or a second factor next to an existing one stays refused |
| `POST /users/<name>/password`, `DELETE /users/<name>/second-factors` | the caller's `confirm_password`, a fresh check and an enrolled factor of the caller |
| `POST /users`, `PATCH /users/<name>` (role) | the same, only when the role carries `instances.credentials` and (for a change) the old role did not: a comparison of the permission sets, not of role names. A change that adds only a right over accounts or the panel's settings (a maintainer who becomes an administrator, an administrator who becomes a super admin) needs a valid confirmation window too, which the password gives to a caller without a second factor. An account without a password gives a role with its second factor or passkey; with neither, 403 says to ask another administrator |
| `PATCH /users/<name>` when the e-mail, `github_login` or `sign_in_methods` really changes, `DELETE /users/<name>`, `DELETE /users/<name>/github` | the same, for every account whatever its role: access to instances also comes from project, team and GitHub grants, so the gate does not guess by role. The changed account's sessions end. This widens what an admin must do today |
| `POST /invitations`, `POST /invitations/<id>/resend` | the same, only for a role that carries `instances.credentials` (the invited person sets their own password; grants made later are not covered) |
| `PATCH /account` (own e-mail, when it changes), `POST`/`DELETE /account/github` | the caller's `password`; with a factor set up, also a fresh check. An account with no password is refused (403, "signs in without a password"); there is no password bootstrap, so such an account cannot change its own e-mail or link or unlink GitHub from the panel. Unlinking asks for the password whether or not the password sign-in method is on |
| `PATCH /settings`, `DELETE /settings/<key>` for `PROTECT_INSTANCE_CREDENTIALS`, `CONFIRM_WINDOW_MINUTES`, `ODOO_ADMIN_PASSWORD_PER_INSTANCE`, `SECOND_FACTORS`, `REQUIRE_SECOND_FACTOR`, `SIGN_IN_METHODS`, `CLIENT_SIGN_IN_METHODS`, `EMAIL_CODE_SIGN_IN`, `SIGN_IN_EMAIL`, `SIGN_IN_EMAIL_OPT_OUT`, `GITHUB_SIGN_IN`, `GITHUB_SIGN_IN_ORGS`, `GITHUB_SIGN_IN_ROLE`, `GITHUB_SIGN_IN_SKIPS_SECOND_FACTOR`, `SESSION_IDLE_MINUTES`, `SESSION_MAX_HOURS` | a super admin (a person) with a second factor and a valid confirmation window; no enrolled factor means 403 `second_factor_required`. A refused request changes nothing, including other keys in the same body. The audit line holds only the old and new plain value |

**Breaking change for existing clients.** Every row above applies as soon as this version runs; no setting switches it off (only the data-access gate for projects, teams and tokens follows `PROTECT_INSTANCE_CREDENTIALS`, which is on by default, so that gate also applies after an upgrade until an administrator turns the setting off). These routes already existed and used to work with a session (or, for some, an API token) and no extra proof: `DELETE`/`POST /account/second-factors/<name>`, `POST /account/recovery-codes`, `POST /users/<name>/password`, `DELETE /users/<name>/second-factors`, `DELETE /users/<name>`, `DELETE /users/<name>/github`, `PATCH /users/<name>` (identity or credentials role), `PATCH /account` (own e-mail), `POST`/`DELETE /account/github`, and `PATCH /settings` / `DELETE /settings/<key>` for the listed keys. They now answer 403 or 400 until the caller sends the password field the row names and holds a fresh check, and an account with no enrolled factor, no password, or an API token is refused. A script that calls them must be changed first. The routes under `/instances/<name>/` and `POST /credential-step-up` are new.

A change to a project's access document needs no password and no second factor only when it is proven, from the two documents themselves, not to widen anyone's access, and a dry run with the panel's own resolver agrees; it is audited. The proof covers: no change; a role matrix that opens no more data rights in any level and stage; and a list of grants that only lowers entries or drops team or GitHub team entries of a restricted project, under a matrix in which a higher level never opens less than a lower one. Everything else needs both: raising or adding a grant, removing a person's own grant, a branch rule, the mode, the GitHub read role, a matrix that is not ordered by level, and the switch to project roles (always). A check that cannot be completed also needs both. A change is bound to the documents the check read: if one of them changes in between, nothing is written and the answer is 409.

A person only: an API token is refused. While `PROTECT_INSTANCE_CREDENTIALS` is on (the default) the old `GET /instances/<name>/credentials` never returns a password and a token gets 403 naming the scope `instances.credentials`, which is not offered yet. With the setting turned off the old answer is as before for everyone, tokens included. Not covered: the roles list itself, and a sign-in that needs no password (GitHub-only or e-mail-only accounts cannot take these steps at all).

#### What this does not protect

Reading a stored password is one way to reach an instance. These give equivalent access and have no new guard here: connect-as, the shell and the database shell (`instances.shell`), downloading a backup, project, team and GitHub-derived access grants, changing an instance's image or source, and the settings outside the list above (mail transport, authentication plugins, exposure and proxy address settings, support access, the shared Odoo password, domains, enterprise, plugin install). Do not describe this contract as protection of instance access. A sole super admin who lost both the factor and the recovery codes has no panel path; no off-panel recovery is provided or documented as a feature.

---

## 16. Selling

Orders and their approval chain, demo bookings, subscriptions and the Suggestions board (src/sudoo/sales/). How they
work: [Admin guide, Selling](ADMIN_GUIDE.md#37-selling); settings: [Configuration, Selling](CONFIGURATION.md#selling).
Changes to orders, bookings and subscriptions need the hub lease: without it they are refused with 403 once
`SALES_LEASE_GRACE_HOURS` have passed (reading still works). Every change is in the audit log.

**Least privilege.** Members of an approval layer need no permission of their own. The server decides what each caller
reads: `orders.manage` reads every order whole (`view`: `all`); a finance layer's member reads the orders waiting for
or decided by their layers without the technical part (`modules`, `project`, `branch`, `product`, `instance`,
`install`; `view`: `finance`); a technical layer's member reads them without `finance` and only for projects they can
see (`view`: `technical`). Reasons written by the other kind of layer come back empty. An order the caller may not
read answers 404, as one that does not exist.

### Settings of selling

| Method and path | Body | Answer |
| :--- | :--- | :--- |
| `GET /sales` | | 200: `gate` (`state`: `on`, `grace`, `read_only` or `off`; `until`), `on_hold` (`null`, or `{"store_told"}` while `ODOO_ENABLED` is off and nothing new can be sold: whether the store knows it already), `me` (`layers`, `specialist`, `lead`), `timezone`, `demo_instances`, `suggestions`; with the permission, `layers`, `specialists` (and `default_hours`), `leads` |
| `PUT /sales/layers` | `{"layers": [{"id", "name", "kind": "finance" \| "technical", "members": [account]}]}` | 200, the layers (`orders.manage`); 400 unless every finance layer comes first, 2 to 6 layers, members are the panel's own accounts |
| `PUT /sales/specialists` | `{"specialists": [{"name", "hours": "mon-fri 09:00-17:00" \| ""}]}` | 200 (`demos.manage`) |
| `GET /sales/people` | | 200, the company's own active accounts (never clients): `name`, `display_name`, `role` (`orders.manage`, `demos.manage` or `suggestions.manage`) |
| `GET /sales/heads` | | 200, every project with client accounts and which are its company heads; `meta.max` (`subscriptions.manage`) |
| `PUT /sales/heads/<project>` | `{"heads": [client account]}` | 200 (`subscriptions.manage`); 400 for an account that is not a client of the project or more than `SALES_COMPANY_HEADS_MAX` |
| `PUT /sales/leads` | `{"leads": [account]}` | 200 (`suggestions.manage`) |
| `GET /company/brand` | | 200 `{"name", "logo", "logo_url"}` (`orders.manage` or `demos.manage`) |
| `PUT /company/brand` | `{"name"?, "logo"?: base64 PNG or JPEG (40 KB at most), "remove_logo"?}` | 200 (`orders.manage`) |
| `GET /company/logo` | | the logo itself, without a session (mail programs fetch it); 404 without one |

### Orders

An order: `id`, `version`, `view`, `kind` (`new`; `renew` or `reactivate` an existing subscription, `renews`;
`update`: a paid move of the subscription `renews` to a newer version of its Product), `idempotency_key`, `status`
(`pending`, `returned`, `approved`, `waiting_capacity`, `installing`, `installed`, `install_failed`, `completed`: a renewal, reactivation
or update applied, `cancelled`), `customer` (the head's client account), `customer_name`, `customer_email` (the buyer's e-mail when the store sent one; the whole view only), `solution`, `product` (the
Product's id), `product_version` (the Product's version sold, an Odoo version; for an update, the version it moves
to), `modules`, `project`, `branch`, `instance`, `finance` (`amount`, `currency`, `term`: `monthly`, `yearly`, `2y`,
`lifetime`; `updates`: `stay`, `follow`; `payment` (`trial` for a free trial), `reference`, `options`: the ids of the
priced options chosen, `trial_days`), `trial_ends_at` (a trial: the end of its last day), `steps` (`layer`,
`layer_name`, `kind`, `action`: `submitted`, `skipped` (a trial skips finance), `approved`, `returned`,
`resubmitted`, `cancelled`; `by`, `at`, `reason`), `waiting_for` (the layer, while pending), `can_decide` (the caller
may answer it now), `subscription`, `panel_subscription` (the panel's subscription of the order once there is one:
the one its installation made, or the one it renews, reactivates or updates; else `null`), `provision` (`instance`, `reason`, `since`, `tries`, `last`, `failures`, `attention`: while the panel makes the production
instance, why it waits for capacity, and `attention: true` once its creation failed `ORDERS_CREATE_FAILURES_MAX` times), `created_at`,
`created_by`, `source`. The technical and full views also carry `timeline` and `poll_seconds`: `timeline` is the list of timed
steps (`id`, `name`, `state`: `pending`, `running`, `done`, `failed`, `skipped`; `started_at`, `ended_at`, `running_for`, `retries`, `stuck`,
`observed`, `detail`). A step with `observed: false` is inferred from the order's state and has no times (the panel has no
event for it). `stuck` is true after `ORDERS_STEP_STUCK_MINUTES`. `poll_seconds` (`ORDERS_POLL_SECONDS`) is how often to ask
again while the order is not finished, else `null`. There is no events stream for orders yet: clients poll.
The order report to the hub (`store_report`) carries `schema: 2` and `steps` (`id`, `state`, `retries`, times and the staff `detail`; the hub keeps `detail` from the buyer).

**The Product of an order.** With `product` and no `modules` (or an empty list), the sold modules are the Product's
for `version` (left out: the branch's Odoo version); a Product that does not exist or has no such version is 400.
Installing an order of a Product adds the Product to the branch first (its code linked or as a submodule, as the
Product says), then installs the modules after the backup. A paid update installs the newer version's code and
updates the modules (`-i`/`-u`) after a backup; the instance must already run that Odoo version (otherwise the order
is `install_failed` with that sentence: upgrade the database first, then **Install now**).

**Trials.** `finance.payment: "trial"` is a free trial: nothing for finance to approve, so the order starts at the
first technical layer (a `skipped` step says so) and finance members never see it. It ends at the end of its last
day in `TIMEZONE`: `finance.trial_days` days (1 to 365), else `SALES_TRIAL_DAYS`; its subscription ends then. A
renewal, reactivation or update is never a trial (400).

| Method and path | Body | Answer |
| :--- | :--- | :--- |
| `GET /orders[?status=]` | | 200, the orders the caller may read, newest first; `meta.manage` |
| `POST /orders` | `{"customer"?, "customer_name", "customer_email"?, "solution", "product"?, "version"?, "modules"?, "project", "branch", "finance"}` (`modules` or `product`; `project`: the project's id, or its name when only one project has it), or `{"kind": "renew" \| "reactivate", "subscription", "finance"}`, or `{"kind": "update", "subscription", "version", "finance"}` (what is sold comes from the subscription; `version` newer than the subscription's and one of its Product's) | 201 (`orders.manage`, or a token of the `orders.write` scope); the first layer's members are e-mailed. With `Idempotency-Key`: the same key answers 200 with the order made the first time. Every answer has `panel_subscription` |
| `GET /orders/<id>` | | 200; 404 when the caller may not read it |
| `POST /orders/<id>/approve` | `{"version"?}` | 200 (a member of the layer it waits for); 403 when it waits for another layer or the caller approved another layer of it (`ORDERS_SEPARATE_APPROVERS`); **409** when `version` is older (someone answered first) or it is not pending. The last approval starts the installation (`ORDERS_INSTALL_ON_APPROVAL`) |
| `POST /orders/<id>/return` | `{"reason", "version"?}` | 200: back to whoever entered it, who is e-mailed; 400 without a reason |
| `POST /orders/<id>/resubmit` | `{"note"?}` | 200: a returned order waits for the first layer again (`orders.manage`) |
| `POST /orders/<id>/cancel` | `{"reason"}` | 200 (`orders.manage`); 409 once installing or installed |
| `POST /orders/<id>/retry` | | **202** (`orders.manage`): an order in `waiting_capacity`, or with `provision.attention`, tries to make its production instance now (and the failure count starts over); 409 for any other order. The timer also retries every `ORDERS_CAPACITY_RETRY_MINUTES` |
| `POST /orders/<id>/install` | | **202** with the job (`orders.manage`): an approved order, or again after a failure; a backup first. 409 otherwise, or while the instance is busy or a running limit refuses it |

**The store's orders.** The hub pushes each paid store order with `POST /api/v1/orders`, signed with an API token of
the `orders.write` scope (a role that only enters orders: every other endpoint answers 403, and it reads back only
`id`, `status`, `kind`, `idempotency_key`, `subscription` and `panel_subscription` (both the panel's subscription id,
`null` until there is one), `trial_ends_at` and `links`) and the header `Idempotency-Key: <the store's order id>`
(1 to 100 letters, digits, `.`, `:`, `-`, `_`). A retried push, even two at the same moment, never makes a second
order: the second answer is 200 with the first order. The order then waits for the approval layers like any other.
The store sends the Product and no modules, `finance.options`, trials (`payment: "trial"`), and paid renewals and
updates against the panel's subscription id it was given.

**Progress reports to the store.** For each order the store pushed, the panel tells the hub how it is coming along,
signed with its installation identity: `POST <hub>/api/v1/store/panel/orders/<the store's order id>/progress`
`{"status": "provisioning" | "ready" | "failed", "step", "apps_installed", "installed_version"?, "last_backup_at"?,
"panel_subscription"}` when the last layer approves (`provisioning`), while it installs, when it is installed or
applied (`ready`, with `panel_subscription` and, for an update, `installed_version`) and when it is cancelled
(`failed`). `panel_subscription` is in every report (`null` until the subscription exists). A report the hub could
not take is kept on the order (`store_report`) and sent again by the selling timer (every
`SUBSCRIPTION_CHECK_MINUTES`, up to 10 times); a refusal from the hub is not sent again.

```http
POST /api/v1/orders
Authorization: Bearer sudoo_<id>_<secret>
X-Sudoo-Timestamp: ... X-Sudoo-Nonce: ... X-Sudoo-Signature: sha256=...
Idempotency-Key: store-order-1001
Content-Type: application/json

{"customer_name": "Gaza Sweets", "solution": "Retail POS", "product": "retail-pos", "modules": [],
 "project": "acme-retail", "branch": "main", "finance": {"amount": "300", "currency": "USD", "term": "yearly",
 "updates": "follow", "payment": "paddle", "reference": "store-order-1001", "options": ["priority-support"]}}
```

```json
{"data": {"id": "3qL9xY2a", "status": "pending", "kind": "new", "idempotency_key": "store-order-1001",
          "subscription": null, "panel_subscription": null, "trial_ends_at": null, "links": {"self": "..."}}}
```

### Demo requests

A request: `id`, `name`, `email`, `company`, `language` (`en`, `ar`), `solution`, `product`, `note`, `preferred`,
`status` (`new`, `scheduled`, `done`, `cancelled`), `source` (`client`, `panel`, `api`), `assignees` (one or several
specialists), `assignee_names`, `assignee` and `assignee_name` (the first, and all names joined, for earlier readers),
`start`, `end`, `minutes`, `instance`, `history`, `created_at`.

| Method and path | Body | Answer |
| :--- | :--- | :--- |
| `GET /demo-requests` | | 200, every request (`demos.manage`) or the demos booked for the caller (a specialist); `meta`: `manage`, `timezone`, `minutes`, `slot_minutes`, `days_ahead`, `specialists`, `demo_instances` |
| `POST /demo-requests` | `{"name", "email", "company"?, "language"?, "solution", "product"?, "note"?, "preferred"?}` | 201 (`demos.manage`; another system with a write token: `source` `api`) |
| `GET /demo-requests/slots?day=YYYY-MM-DD[&minutes=60]` | | 200, `[{"start", "free": [{"name", "display_name"}]}]`: the times of that day (`TIMEZONE`) when a specialist is free (`demos.manage`) |
| `GET /demo-requests/availability?start=&end=[&request=<id>]` | | 200, every specialist for that time: `name`, `display_name`, `free`, `reason` (a sentence), `busy` (the clashing booking's `[start, end]`), `hours` (outside their working hours); `request` leaves that booking out (moving it) (`demos.manage`) |
| `POST /demo-requests/<id>/schedule` | `{"assignees": [account], "start": "2026-12-03T07:00:00Z", "end": "2026-12-03T08:00:00Z", "demo_instance"?}` (or `"minutes"` instead of `end`; `"assignee"` for one) | 200: booked or moved; the customer gets the confirmation with an `.ics` file listing every specialist, each specialist too. **409** when one of them has another booking that overlaps (any overlap; 10:00-11:00 then 11:00-12:00 is fine) or does not work then, naming them and the clashing booking; checked again under a lock. 400 without a specialist, or with the end not after the start. `demo_instance: true` with a request that names a Product starts its demo instance (a development instance of the Product's newest usable version, in the project of its repository, on that version's branch, with its modules and its starter data or the sample data, deleted after `DEMO_INSTANCE_DAYS`); the request's `instance` names it. When it cannot be made (an archived Product, no version this panel runs, a locked branch, a running limit) the booking is kept without it and the reason is in the audit log |
| `POST /demo-requests/<id>/done` | | 200 (`demos.manage` or the specialist) |
| `POST /demo-requests/<id>/cancel` | `{"reason"}` | 200 (`demos.manage`); the customer is told, with a cancelling `.ics` |
| `GET /client/demo-requests` | | 200 (a client): its own requests, without the seller's history |
| `POST /client/demo-requests` | `{"solution", "note"?, "preferred"?}` | 201 (a client): name, e-mail and language come from its account; 429 with five waiting |

### Subscriptions

A subscription: `id`, `order`, `customer`, `customer_name`, `project`, `branch`, `instance`, `solution`, `modules`,
`term`, `status` (`active`, `ending`, `ended`, `cancelled`), `starts_at`, `ends_at` (always the last second of a day
in `TIMEZONE`; `null`: lifetime), `ends_on` (that day), `days_left`, `reminders` (sent, in days before the end), `end`
(`done`: `backup`, `uninstall`, `pause`; `attempts`, `error`, `claimed_at`, `finished_at`), `reactivate_until`
(ended ones), `history` (`renewed`, `reactivated`, with `by`, `at`, `reason`, `order`), `reactivation`. Status
`reactivating` while a reactivation runs.

| Method and path | Body | Answer |
| :--- | :--- | :--- |
| `GET /subscriptions` | | 200 (`subscriptions.manage`); `meta`: `timezone`, `reminder_days`, `end_action` |
| `POST /subscriptions` | `{"customer"?, "customer_name", "project", "branch", "instance"?, "solution", "modules", "term", "starts_on"?, "ends_on"?}` | 201 (`subscriptions.manage`): one for a customer who bought earlier |
| `PATCH /subscriptions/<id>` | `{"ends_on": "YYYY-MM-DD" \| null}` | 200: a new last day, reminders start again (`subscriptions.manage`); 409 unless active |
| `POST /subscriptions/<id>/cancel` | | 200: no longer followed, nothing uninstalled (`subscriptions.manage`) |
| `POST /subscriptions/<id>/renew` | `{"reason", "term"?}` | 200: a new term from the old end, no gap (`subscriptions.manage`, directly with a reason; a paid renewal is an order of kind `renew`); 409 unless active with an end |
| `POST /subscriptions/<id>/reactivate` | `{"reason"}` | **202** with the job: backup first, then the sold modules installed again (when the end uninstalled them) and the instance started; 200 when no instance is left. 409 unless ended, and after the retention window (`SUBSCRIPTION_RETENTION_DAYS`) with the date it closed |
| `GET /client/subscriptions` | | 200 (a client): the subscriptions of its projects; in full for a company head (flagged with `PUT /sales/heads`, else the order's client account; with `reactivate_until`) (`head`: true, `ended`, `ended_at`, `ends_at`, `term`...), `{"id", "head": false, "solution", "status", "ended"}` for the others; `meta.contact` |

### Suggestions

The company's own accounts only (403 for client accounts and API tokens; 404 while `SUGGESTIONS_ENABLED` is off).
A suggestion: `id`, `title`, `body`, `kind` (`feature`, `product`, `starter_data`, `other`), `by`, `by_name`, `at`,
`status` (`new`, `planned`, `done`, `declined`), `reply` (`text`, `by`, `by_name`, `at`), `votes`, `voted`, `mine`,
`comments`.

| Method and path | Body | Answer |
| :--- | :--- | :--- |
| `GET /suggestions` | | 200, most votes first; `meta.lead` |
| `POST /suggestions` | `{"title", "body"?, "kind"?}` | 201, with the author's vote |
| `PATCH /suggestions/<id>` | `{"title"?, "body"?}` | 200 (the author, while it is new) |
| `DELETE /suggestions/<id>` | | 204 (the author while it is new, or a lead) |
| `POST /suggestions/<id>/vote` | `{"on": true \| false}` | 200 (one vote per person) |
| `POST /suggestions/<id>/comments` | `{"text"}` | 201 |
| `POST /suggestions/<id>/status` | `{"status", "reply"}` | 200 (leads); 400 without a reply for every status but `new` |

### AI support

Off by default (`AI_SUPPORT_ENABLED`; 404 while off, and until a model and a key are set a new ticket is 409). For the
company's own people and API tokens with the `support.ask` or `support.read` scope (403 for client accounts and Sudoo.sh
support). A token reaches what its owner reaches: the owner's project access, closed and shut rules included.
Nothing here changes a project: a ticket asks for an investigation and its report.

A ticket: `id`, `project`, `branch`, `title`, `text`, `language` (`en`, `ar`), `source` (`web`, `api`), `by`,
`external_reference`, `external_group`, `status` (`queued`, `waiting`, `running`, `found`, `not_found`, `stopped`),
`reason` (why it waits: `cap_not_set`, `cap_reached`; why it stopped: `cancelled`), `estimate` (the most a ticket may use:
`max_minutes`, `max_input_tokens`, `max_output_tokens`, `max_tool_calls`; `text_tokens`, the rough size of the text;
`price`, always `null` until a price is set), `usage`, `summary`, `created_at`, `finished_at`, `links`.

| Method and path | Body | Answer |
| :--- | :--- | :--- |
| `POST /support/tickets` | `{"project", "branch", "title", "text", "language"?, "external_reference"?, "external_group"?}` | 202 with the ticket (`support.ask`); 200 with the existing ticket for the same `external_reference` and the same content; 409 for the same reference with other content; 429 over a limit |
| `GET /support/tickets` | `?external_reference=&status=` | 200, the tickets the caller may read |
| `GET /support/tickets/<id>` | | 200 (404 when not visible) |
| `GET /support/tickets/<id>/timeline` | `?after=<cursor>` | 200, the entries after the cursor; `meta.cursor` for the next call |
| `GET /support/tickets/<id>/report` | | 200: `summary`, `details`, `full`. Leads of the project (and the asker, when `AI_SUPPORT_FULL_REPORT_TO_ASKER` is on) read `details`; everyone else gets `details: null`. 404 until there is a report |
| `POST /support/tickets/<id>/cancel` | | 200 (the one who asked, or `support.manage`); 409 once finished |

A limit is 429 with `Retry-After` and a problem body that adds `code` (`token_hour`, `token_day`, `company_hour`,
`company_day`, `group_hour`, `group_day`, `person_hour`, `person_day`, `concurrent`), `limit`, `used` and `retry_after`.
The limits are counted from stored tickets, so they hold across processes and a restart. A refused ticket is not
created. A ticket over the monthly token cap is created and waits (`status: waiting`); a cap of 0 means no ticket
starts until an administrator sets one.

**The webhook.** With `AI_SUPPORT_WEBHOOK_URL` and `AI_SUPPORT_WEBHOOK_SECRET` set (both secrets: stored encrypted, never
shown back), the panel POSTs `ticket.finished` when a ticket ends (`found`, `not_found` or `stopped`, which includes
cancelled). The body is JSON of at most 8 KB: `event`, `ticket`, `project`, `branch`, `external_reference`, `outcome`,
`reason`, `summary` (one line, 300 characters at most), `link`, `attempt` and `sent_at` (reject a message whose
`sent_at` is old). It never holds the report: fetch it with `GET /support/tickets/<id>/report` and your token.
Headers: `X-Sudoo-Event: ticket.finished` and `X-Sudoo-Signature: sha256=<hex HMAC-SHA256 of the raw body with the
secret>`, as the alert webhooks sign. https only, a redirect is never followed, the address must resolve to public
addresses and is checked again before each send. A failed send (a timeout, 429 or 5xx) is tried again after 1 minute,
5 minutes, 30 minutes, 2 hours, 6 hours and 12 hours, and not after 24 hours; a 4xx answer or a refused address is
not retried. Every attempt is a line in the ticket's timeline (`kind: webhook`).

#### Where an order's instance goes

| Request | Permission | Body | Answer |
| --- | --- | --- | --- |
| `GET /orders/<id>/placement` | people who see the technical part of the order | | 200: `mode` (`approver_chooses`, `automatic`, `suggest_only`), `can_choose`, `chosen`, and unless `automatic`: `servers` (each with `id`, `name`, `region`, `suggested`, `available`, `resources` (`resource`, `now`, `after`, `threshold`, `warn`, `over`) and `reserve_bytes`), `suggested`, `full_action`, `hard_percent`, `hidden` (servers a project pin leaves out, with why) and `roomier` (a server with room); 403 for the others |
| `POST /orders/<id>/approve` | the layer the order waits for | adds `server` and `override` (the "place it anyway" tick) | the server is kept on the order as `placement` (`server`, `name`, `by`, `at`, `suggested`, `overridden`, `figures`); 403 when the person may not choose, 400 for a server that is not offered, 409 when it needs the tick (`warn`) or is above the hard percent (`block`) |
| `POST /orders/<id>/retry` | `orders.manage` | optional `server` and `override` | the order tries again on that server, with the same checks |

`placement` is shown with the order to people who see the technical part. A server `placement` that cannot take the instance when it is made sends the order to `waiting_capacity`, with the reason naming the server.

#### Pinning servers

| Request | Permission | Body | Answer |
| --- | --- | --- | --- |
| `GET /placement/servers` | signed in | | 200: `[{id, name, region}]`, the main server first |
| `PUT /projects/<id>/servers` | `projects.manage` in the project | `{"servers": [ids]}` (`[]` = any server) | 200: the project, with `pinned_servers`; 400 for an id the panel does not know |
| `PUT /products/<id>/servers` | `products.manage` | `{"servers": [ids], "revision"?}` | 200: the Product, with `pinned_servers`; 400, 409 on a changed revision |

With both a project pin and a Product pin only the servers in both are offered. If none is in both, `GET /orders/<id>/placement` answers `servers: []` with a `message`, nothing can be chosen, and an order that reaches creation waits for capacity with that reason. A pin also binds the usual pick (also in automatic mode).

## 17. Recovery, cutover, ownership and mail checks

| Route | Permission | Body | Answer |
| --- | --- | --- | --- |
| `GET /instances/<name>/restore-preview?file=` | `instances.restore` | | 200: `backup`, `current`, `modules`, `preflight` (`ok`, `reasons`, `needed_bytes`, `free_disk_bytes`, `free_memory_bytes`, `min_memory_bytes`, `enforced`) |
| `GET /instances/<name>/restore-tests` | `instances.view` | | 200: `last_verified`, `last`, `every_days`, `results`, `production` |
| `POST /instances/<name>/restore-tests` | `instances.restore` | | 202: the job; 409 when not production, no backup or a running limit |
| `GET /instances/<name>/cutover` | `instances.view` | | 200: `mode`, `steps`, `valid_hours`, `saved`, `missing` |
| `PUT /instances/<name>/cutover` | `instances.upgrade` | `{"operation": "upgrade"\|"move", "ticked", "downtime_minutes", "notes"?}` | 200: as GET; 409 when not production or off |
| `GET /instances/<name>/ownership` | `instances.view` | | 200: `owner`, `expires_at`, `expires_text`, `timezone`, `warning_days`, `may_change_owner`, ... |
| `PUT /instances/<name>/owner` | `instances.view` and `INSTANCE_OWNER_CHANGE` | `{"owner"}` | 200: as GET; 403, 404, 409 |
| `GET /instances/<name>/responsibility` | `instances.view` | | 200: `owner`, `owner_name`, `project_admins`, `support_contact`, `bundle` |
| `POST /instances/<name>/support-bundle/preview` | `instances.logs` | `{"parts": ["versions", "changes", "logs"]}` | 200: `parts` (the text of each) |
| `POST /instances/<name>/support-bundle` | `instances.logs` | `{"parts", "confirm": true}` | 200: `sent`; 409 without `SUPPORT_BUNDLE_EMAIL`; 502 when mail fails |
| `GET /instances/<name>/inbound-mail` | `instances.view` | | 200: `enabled`, `reason`, `address` |
| `POST /instances/<name>/inbound-mail` | `instances.operate` | `{"alias", "from", "subject", "body"}` | 202: the job; 409 when off or production |
| `GET /instances/<name>/mail-status` | `instances.logs` | | 200: `enabled`, `sent`, `failed`, `queued`, `sent_today`, `daily_limit`, `last_error` |
| `GET /projects/<id>/handoff` | `projects.manage` | | 200: the zip (`manifest.json`, `signature.json`, `RECOVERY.md`); branches hidden from the caller, their instances and their backups are left out |
| `GET /projects/<id>/owner` | `instances.view` | | 200: `owner`, `may_transfer`, `transfer`, `handoff_export` |
| `PUT /projects/<id>/owner` | the owner or `projects.access` | `{"owner", "confirm": project name}` | 200: as GET |
| `GET /projects/<id>/staging-refresh/preview?branch=` | `instances.view` | | 200: one entry per staging branch: `source`, `targets`, `replaced`, `kept`, `neutralised`, `lost` |
| `GET /plan/readiness` | `settings.manage` | | 200: `ends_at`, `days_left`, `ended`, `notice`, `stops`, `export` |
| `GET /export` | `settings.manage` | | 200: a zip with every visible project's handoff pack (each as `GET /projects/<id>/handoff` shows it to the caller) |
| `GET /server/costs` | `settings.manage` | | 200: `enabled`, and with a cost `currency`, `monthly_cost`, `per_instance`, `projects`, `comparison` |

A build in a branch's history also carries `modules`: `state` (`not_run`, `upgraded`, `failed`, `unknown`),
`requested`, `upgraded`, `failed`, `skipped`, `view_errors`, `schema_errors` (the two lists are empty for someone who
may not read the branch's logs). Instances carry `owner`.
