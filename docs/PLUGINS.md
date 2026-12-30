# Plugins

**Audience:** administrators choosing how the panel works on their server, and developers extending it.
**Covers:** the plugin types, the built-in plugins and their settings, and how to write and install your own.

---

## Contents

1. [Why plugins](#1-why-plugins)
2. [How it works](#2-how-it-works)
3. [Exposure: how instances are reached](#3-exposure-how-instances-are-reached)
4. [Add-on sources: where Enterprise comes from](#4-add-on-sources-where-enterprise-comes-from)
5. [Update triggers: what starts a code update](#5-update-triggers-what-starts-a-code-update)
6. [Writing a plugin](#6-writing-a-plugin)
7. [Rules for plugins](#7-rules-for-plugins)
8. [More plugin types](#8-more-plugin-types)
9. [Plugins from the marketplace](#9-plugins-from-the-marketplace)
10. [Visual effects](#10-visual-effects)
11. [Colour plugins](#11-colour-plugins)

---

## 1. Why plugins

Servers differ. One server accepts no incoming connection; another has a public address and can
simply open ports; a third sits behind the company's reverse proxy. Some teams keep Odoo Enterprise in a folder,
others in a git repository with one branch per version, others do not use Enterprise at all.

Instead of building one of these into the panel, each is a **plugin** chosen by a setting. The panel's core does
not know which one runs: it calls a small, typed interface, and the plugin does the work. Changing how instances are
reached is a change of one line in `.env`, and new ways can be added without touching the panel's code.

---

## 2. How it works

Plugins use **Python entry points**, the standard mechanism also used by pytest, Flask and Sphinx extensions. A
package declares in its `pyproject.toml` which classes it provides, under a group name:

```toml
[project.entry-points."sudoo.exposure"]
direct = "sudoo.exposure.direct:Direct"
proxy = "sudoo.exposure.proxy:Proxy"
tunnel = "sudoo.exposure.cloudflare:CloudflareQuickTunnel"
```

A setting names the plugin (`EXPOSURE=direct`). When the panel starts, `plugins.py` finds the class registered
under that name, creates it **once** with the panel's settings (dependency injection: plugins never read the
environment themselves), and every part of the panel uses that object. The one exception is a plugin written
with the plugin SDK (a `SudooPlugin` subclass): it is created once with the `PluginContext` the SDK defines
(`src/sudoo/plugin_context.py`, see [Plugins from the marketplace](#9-plugins-from-the-marketplace)).

| Plugin type | Entry-point group | Setting | Interface | Built-in plugins |
| :--- | :--- | :--- | :--- | :--- |
| Exposure | `sudoo.exposure` | `EXPOSURE` | `exposure/base.py`: `Exposure` | `direct`, `proxy`, `tunnel` (also as `cloudflare-quick`), `host-ports` |
| Add-on source | `sudoo.addon_sources` | `ENTERPRISE_SOURCE` | `addons/base.py`: `AddonSource` | `folder`, `git` (and `none`) |
| Update trigger | `sudoo.update_triggers` | `UPDATE_TRIGGERS` (a list) | `triggers/base.py`: `UpdateTrigger` | `polling`, `github-app`, `github-webhook` |
| Storage | `sudoo.storage` | `STORAGE` | `storage/base.py`: `Storage` | `sqlite` |
| Authenticator | `sudoo.auth` | `AUTH` | `auth/base.py`: `Authenticator` | `local` |
| Second factor | `sudoo.second_factors` | `SECOND_FACTORS` (a list) | `auth/base.py`: `SecondFactor` | `email`, `totp` |
| Mailer | `sudoo.mailers` | `MAILER` | `mail/base.py`: `Mailer` | `smtp`, `none` |
| Rate limiter | `sudoo.rate_limiters` | `RATE_LIMITER` | `limits/base.py`: `RateLimiter` | `memory` |
| Engine (where an instance runs) | `sudoo.engines` | `ENGINE` in the instance's `.env` | `engines/base.py`: `Engine` | `docker`, `kubernetes` (beta) |
| Framework (what an instance runs) | `sudoo.frameworks` | `FRAMEWORK` in the instance's `.env` | `frameworks/base.py`: `Framework` | `odoo` |

Engines and frameworks differ from the others in three ways. They belong to an instance, not to the panel, so several
can be in use at once. They have no fallback: an instance cannot run on another engine than its own, so the action
fails and says which one could not be loaded. And only those of the panel's own Python environment are used: a plugin
from the marketplace cannot provide one, because it would run every command of every instance. An instance without the
key uses `docker` and `odoo`; the panel does not add the key to instances that exist.

See which plugins are installed and which are in use:

```bash
docker exec sudoo-panel sudoo.sh config
```

A setting that names a plugin that is not installed, or a plugin that fails, never stops the panel: see
[When a plugin fails](#when-a-plugin-fails).

### When a plugin fails

Every plugin is loaded, and every plugin from outside the panel is called, through `src/sudoo/plugin_guard.py`:

* **Loading.** An exception in the plugin's module, in its constructor (even `SystemExit`), or a name that is not
  installed: the plugin is marked failed with the error (without secrets), logged, written to the audit log and
  shown to the administrators on a banner and at `GET /api/v1/health`. The group's built-in default is used instead
  (`local` sign-in, `sqlite` storage, `smtp` mailer, `memory` rate limiter, the default exposure). An Enterprise
  add-on source that fails turns only Enterprise off; an update trigger that fails is left out and the others run;
  a second factor that fails is still asked for, so nobody signs in without the factor they set up.
* **Calls.** An exception from a method of a plugin that is not part of the panel is counted and shown the same
  way. Sign-in and rate limits answer that call with the built-in default; an e-mail plugin's exception becomes a
  `MailError`; other groups pass it on to the request or job, which ends cleanly. A call that succeeds resets the
  count.
* **Switched off.** After `PLUGIN_FAILURE_LIMIT` failures in a row (default 5; 0: never) the plugin is switched off
  and the default is used, also after a restart, until an administrator switches it on again (the banner's
  **Switch on again**, or `POST /api/v1/health/plugins/<group>/<name>/enable`). Storage is never switched off while
  the panel runs.

A plugin should still raise its group's own error for expected failures (`MailError`, `ValueError` for bad
details): those are answers, not faults.

Plugins can also come from the **Sudoo.sh marketplace**, installed from the panel's **Plugins** page without touching
the server: see [Plugins from the marketplace](#9-plugins-from-the-marketplace).

**Changing a plugin.** Plugins are created when the panel starts, so a new choice takes effect after a restart of the
panel:

| Setting | Where to change it |
| :--- | :--- |
| `ENTERPRISE_SOURCE`, `UPDATE_TRIGGERS`, `AUTH`, `SECOND_FACTORS`, `MAILER`, `RATE_LIMITER`, `EXPOSURE` | On the **Settings** page (super admins), section **Plugins**, then **Restart the panel**; or in `.env`. The page marks a changed setting until the restart. The restart stops only the backend for a few seconds (the web app, the connectors and the instances keep running) and is refused while jobs run. |
| `STORAGE`, and an `EXPOSURE` change that moves the web service | In `.env` only, then `cd /opt/odoo/manager && docker compose up -d`: the web service and the containers depend on them too. The Settings page offers `direct`, `proxy` and `tunnel` (**Addresses and domains**) and refuses a change from or to `host-ports`, or to `proxy` with `PROXY_LISTEN` other than `127.0.0.1` ([Public addresses](concepts/PUBLIC_ADDRESSES.md#8-changing-the-mode-later)). |

The settings of a plugin (for example `ENTERPRISE_PATH`, `POLL_MINUTES`, `SMTP_HOST`) mostly apply at once when
changed on the Settings page; [Configuration](CONFIGURATION.md) says which.

---

## 3. Exposure: how instances are reached

The panel and each instance's gateway listen on a local port. The exposure plugin makes those ports reachable and
says what the public address is.

New installations use `direct`; a `.env` without `EXPOSURE` keeps `tunnel`, the behaviour of earlier releases. The
modes are compared in [Public addresses](concepts/PUBLIC_ADDRESSES.md).

### `direct` (default of new installations)

The server answers on ports 80 and 443 itself. The gateway serves every name with a certificate the panel gets and
renews from the ACME authority (Let's Encrypt): the panel at `PANEL_DOMAIN` (else `PUBLIC_HOST` when it is a name,
else the server's address with the panel's own certificate), each instance at its primary custom domain or managed
name, else `https://<server address>:<gateway port>`. Addresses never change. Open TCP 80 and 443.

| Setting | Default | Meaning |
| :--- | :--- | :--- |
| `PANEL_DOMAIN` | empty | The panel's name; its A/AAAA records point at the server |
| `PUBLIC_HOST` | empty | The server's public name or address; empty: its public address |
| `CUSTOM_DOMAINS` | empty: `acme` | Custom domains served with certificates from the ACME authority |

### `proxy`

Your own reverse proxy or load balancer handles https and forwards to the panel's port (`PANEL_PORT`) and each
instance's gateway port on `PROXY_LISTEN`. It must send the visitor's address in `PROXY_CLIENT_IP_HEADER` on every
request.

| Setting | Default | Meaning |
| :--- | :--- | :--- |
| `PANEL_DOMAIN` or `PUBLIC_HOST` | (one required) | The name your proxy serves the panel under; `PUBLIC_HOST` also in instances' addresses (`https://<PUBLIC_HOST>:<gateway port>`) |
| `PROXY_LISTEN` | `127.0.0.1` | Where the web service and the gateways listen |
| `PROXY_CLIENT_IP_HEADER` | `X-Real-IP` | The header with the visitor's address |
| `PUBLIC_SCHEME` | empty: `https` | Scheme of the addresses |
| `CUSTOM_DOMAINS` | empty: `external` | The proxy handles the custom domains' https |

### `tunnel` (earlier name `cloudflare-quick`)

For servers that cannot open ports: a public https address per instance and one for the panel, through a connector
that only makes outgoing connections (free quick tunnels). No open port, no account, no domain; https included.
Addresses look like `https://<words>.trycloudflare.com` and change when a connector restarts. See
[Public addresses](concepts/PUBLIC_ADDRESSES.md#5-tunnel).

| Setting | Default | Meaning |
| :--- | :--- | :--- |
| `CLOUDFLARED_IMAGE` | `cloudflare/cloudflared:latest` | The connector image |
| `CONNECTOR_PREFIX` | `sudoo-connector-` | Container name prefix of the connectors |
| `CONNECTOR_STATUS_PORT_START` | `20300` | First status port; each instance gets one (`CONNECTOR_METRICS_PORT` in its `.env`) |
| `PANEL_CONNECTOR_STATUS_PORT` | `20242` | Status port of the panel's connector |

### `host-ports`

An earlier option, kept for the panels that use it (new servers use `direct` or `proxy`). Visitors connect straight
to the server: the panel on `PANEL_PORT`, each instance on its `GATEWAY_PORT`, on every
network interface. Addresses never change. For servers with a public address, or on an office network.

| Setting | Default | Meaning |
| :--- | :--- | :--- |
| `PUBLIC_HOST` | (required) | The server's public name or address, for example `demo.example.com` |
| `PUBLIC_SCHEME` | empty: `http` | `https` only when a TLS proxy in front of the server handles https on those ports |

```
EXPOSURE=host-ports
PUBLIC_HOST=demo.example.com
```

Then open the ports in the firewall: `PANEL_PORT` (9000) and the gateway range from `GATEWAY_PORT_START` (8069). With
`PUBLIC_SCHEME=http` passwords travel unencrypted: use it only on networks you trust.

---

## 4. Add-on sources: where Enterprise comes from

The add-on source provides the Odoo Enterprise add-ons of a version. The **Edition** field in the panel offers
Enterprise for exactly the versions the source can provide. `ENTERPRISE_SOURCE=none` turns Enterprise off.

### `folder` (default)

The add-ons are already on the server, in a folder per version. `ENTERPRISE_PATH` gives the place, with `{version}`
(for example `19.0`) and `{major}` (`19`) replaced, so any existing naming works:

| `ENTERPRISE_PATH` | Folder for Odoo 19 |
| :--- | :--- |
| `/opt/odoo/enterprise/{version}` (default) | `/opt/odoo/enterprise/19.0` |
| `/data/odoo-enterprise-{major}` | `/data/odoo-enterprise-19` |
| `/srv/ent/v{major}/addons` | `/srv/ent/v19/addons` |

A version counts as available when its folder contains the module named by `ENTERPRISE_MARKER` (`web_enterprise`).
The folder must be readable by the Odoo containers (`chmod -R a+rX <folder>`).

### `git`

The add-ons come from a git repository with one branch per Odoo version; the panel downloads the branch when an
Enterprise instance of that version is created (latest commit only) and refreshes it the next time.

| Setting | Example | Meaning |
| :--- | :--- | :--- |
| `ENTERPRISE_GIT_URL` | `git@github.com:my-company/odoo-enterprise.git` | The repository |
| `ENTERPRISE_GIT_BRANCH` | `{version}` or `enterprise-{major}` | Branch name of a version |

Use a private repository you control, and give the server read-only access with a deploy key (**Code access** in
the panel). An address with a user name or password in it (`https://user:token@...`) is refused. Downloads are kept in `<ODOO_ROOT>/enterprise-git/<version>`.

---

## 5. Update triggers: what starts a code update

An update trigger notices new code and asks the panel to update the instances concerned. The panel itself still
decides: an instance is only updated when its **Update automatically** switch is on and it is not busy. Several
triggers can work together, for example `UPDATE_TRIGGERS=polling,github-app` (the default: the GitHub App's webhook
for speed, polling as a safety net).

| Trigger | How it notices | Delay after a push | Needs |
| :--- | :--- | :--- | :--- |
| `polling` (default) | Asks GitHub every `POLL_MINUTES` whether each instance's branch has new commits (one question per repository, however many instances follow it) | up to `POLL_MINUTES` (2) | nothing; works with changing public addresses |
| `github-app` (default) | The panel's GitHub App sends every push of the repositories it is installed on to `<panel address>/hooks/github-app` | seconds | a connected GitHub App ([Administrator guide](ADMIN_GUIDE.md#15-the-github-app)); the panel keeps the webhook address current itself |
| `github-webhook` | GitHub calls `<panel address>/hooks/github` on every push | seconds | a panel address that does not change, and `GITHUB_WEBHOOK_SECRET` |

### `github-app`

Nothing to set up per repository: the webhook is part of the GitHub App the panel registered, and its secret was
created by GitHub with the app. Each delivery is checked with `X-Hub-Signature-256` and that secret. Besides pushes,
the trigger follows branch creation and deletion (the instance page's "branch deleted" warning) and the app's
installations. While no app is connected, `/hooks/github-app` answers 404. When the panel's public address changes
(the default public-link extension), the panel updates the app's webhook address on GitHub within two minutes.

### Instant updates (no plugin)

Repositories set up under **Instant updates** on the Code access page have their own address
(`/hooks/push/<id>`) and secret, whatever `UPDATE_TRIGGERS` says ([Administrator
guide](ADMIN_GUIDE.md#instant-updates-and-how-often-repositories-are-checked)). Prefer it to `github-webhook`, which
shares one secret between all repositories and keeps working for those that use it.

### `github-webhook`

The older way, one webhook per repository; use `github-app` instead where you can.

1. Generate a secret, for example `openssl rand -hex 32`, and set it on the server:

   ```
   UPDATE_TRIGGERS=github-webhook,polling
   GITHUB_WEBHOOK_SECRET=<the secret>
   ```

   Both can also be set on the panel's **Settings** page; the new trigger starts after **Restart the panel**.

2. On GitHub, in each repository: **Settings, Webhooks, Add webhook**:

   | Field | Value |
   | :--- | :--- |
   | Payload URL | `<panel address>/hooks/github` |
   | Content type | `application/json` |
   | Secret | the same secret |
   | Events | Just the push event |

GitHub then sends a test call (a "ping"), and the panel answers it. Every call is checked with GitHub's signature
(`X-Hub-Signature-256`, an HMAC-SHA256 of the body made with the secret): a call without the right signature is
refused, so only GitHub can trigger updates. A push updates every instance that follows the pushed repository and
branch.

With `EXPOSURE=tunnel` the panel's address changes when the server restarts, so the webhook address would have to be
edited on GitHub each time: use it with `direct` or `proxy`, whose addresses do not change.

---

## 6. Writing a plugin

A plugin is a class that implements one of the interfaces and is registered under the group's entry point. Here is
a complete exposure plugin that gives every instance an address on a wildcard domain served by a reverse proxy you
already run (Traefik, Caddy, nginx):

```python
# my_exposure/wildcard.py
from sudoo.config import Settings
from sudoo.exposure.base import Target


class WildcardDomain:
    """https://<instance>.<domain>; the reverse proxy forwards each name to the instance's gateway port."""

    listen_host = "127.0.0.1"   # the proxy runs on the same server
    https = True
    client_ip_header = None     # or the header your proxy sets with the visitor's address, e.g. "X-Real-IP"

    def __init__(self, settings: Settings) -> None:
        self.domain = "odoo.example.com"   # or read your own environment variable here

    def instance_ports(self) -> dict[str, int]:
        return {}

    def panel_env(self) -> dict[str, str]:
        return {}

    def ensure(self, target: Target) -> None:
        pass   # e.g. write a route file for the proxy: <target.name>.<domain> -> 127.0.0.1:<target.port>

    def remove(self, target: Target) -> None:
        pass   # delete that route

    def address(self, target: Target) -> str | None:
        name = "panel" if target.name == "panel" else target.name
        return f"https://{name}.{self.domain}"
```

```toml
# pyproject.toml of your package
[project]
name = "my-exposure"
version = "0.1.0"
dependencies = ["sudoo"]

[project.entry-points."sudoo.exposure"]
wildcard-domain = "my_exposure.wildcard:WildcardDomain"
```

Install it into the panel's environment, for example by adding it to `pyproject.toml` of the panel and running
`uv lock`, build the images from that source (README, "From source"), then set `EXPOSURE=wildcard-domain`.

`client_ip_header` names a request header that carries the visitor's real address and that only the service in
front can set (the built-in `tunnel` uses Cloudflare's `CF-Connecting-IP`, `proxy` the `PROXY_CLIENT_IP_HEADER`;
`direct` and `host-ports` use `None`). The panel trusts it for sign-in lockout, rate limits and the audit log, so name
a header only when visitors cannot reach the panel without passing through that service, which replaces any value
they send (for a list such as `X-Forwarded-For`, the last address is taken).

A plugin may also have these attributes (read with `getattr`; absent means `None` or `False`):

| Attribute | Meaning | Built-in use |
| :--- | :--- | :--- |
| `panel_client_ip_header` | A header with the visitor's address that only something on the server itself can send to the web service | `direct`: `X-Sudoo-Client-IP`, set by the gateway |
| `gateway_tls` | The instances' gateway ports speak https, with the panel's own certificate | `direct` |
| `serves_panel` | The gateway answers the panel's own address on ports 80 and 443 and forwards it to the web service | `direct` | An add-on source works the same way: implement
`available(version)` and `prepare(version, log)` from `addons/base.py` and register it under
`sudoo.addon_sources`. The panel mounts into an instance only folders it knows hold Enterprise add-ons: give your
source an `owns(folder)` method returning whether a folder is one of yours, so instances made from it keep starting
after the panel restarts and no other folder can be mounted in their place (a source without it is trusted with any
folder outside the system folders). An update trigger implements `start(request_update)` and `blueprint()` from
`triggers/base.py` and is registered under `sudoo.update_triggers`; a webhook's endpoints are served under
`/hooks/` and must check their sender's signature themselves.

---

## 7. Rules for plugins

| Rule | Why |
| :--- | :--- |
| Take everything from the `Settings` object passed to the constructor. | One place for configuration; tests can create a plugin with any settings. |
| Refuse bad configuration in the constructor, with a sentence naming the setting (`raise ValueError(...)`). | The panel stops at start-up with a clear message instead of failing later. |
| `ensure()` must be safe to call again and again. | It runs when the panel starts, and after every restart of an instance. |
| Never restart something that would change an existing address without being asked. | People have shared those links. |
| Run commands as argument lists, never through a shell (`core/shell.py`). | Nothing typed by a user can become a command. |
| Add type hints; the project's mypy and tests must pass. | The interfaces are the contract between the panel and the plugin. |

---

## 8. More plugin types

Everything that one server may want differently is a plugin, written the same way as in
[Writing a plugin](#6-writing-a-plugin). The interfaces are short typed `Protocol` classes; read them for the
details.

### Storage: where the panel keeps its data

`storage/base.py`. Documents in named collections (`get`, `all`, `put`, `delete`, an atomic `change`) and the audit
log (`log`, `logs`). The built-in `sqlite` keeps everything in one file and needs no server. A `postgres` plugin
would implement the same methods, for example to keep the panel's data in a database that is already backed up.

### Authenticator: who may sign in

`auth/base.py`. `authenticate(username, password)` returns an `Identity` or `None`. Built in: `local`. A company
directory plugin, for example LDAP:

```python
class Ldap:
    manages_passwords = False   # passwords are changed in the directory, not in the panel

    def __init__(self, settings: Settings) -> None:
        self.server = "ldaps://ldap.example.com"

    def authenticate(self, username: str, password: str) -> Identity | None:
        if not ldap_bind(self.server, f"uid={username},ou=people,dc=example,dc=com", password):
            return None
        return Identity(username, role="admin" if username in ADMINS else "developer", email=f"{username}@example.com")
```

The first time someone signs in this way, the panel creates the account with that role (one of `super_admin`,
`admin`, `maintainer`, `developer`, `viewer`; `viewer` when none is given); second factors, sessions
and the audit log work as for local accounts.

### Second factors: proving it is really that person

`auth/base.py`, `SecondFactor`: `challenge` (send a code), `verify`, and `begin_setup` / `finish_setup` / `remove`
for the account page. Built in: `email` and `totp`. An SMS plugin works like `email` with a phone number; the
one-time codes helper (`auth/codes.py`: `new`, `check`, with expiry, tries and resend delay) does the hard part:

```python
class Sms:
    name, label, available = "sms", "Text message", True

    def challenge(self, username, account):
        code = codes.new((username, "sign-in"))
        sms_provider.send(account["phone"], f"Your Sudoo.sh code: {code}")
        return {"sent_to": account["phone"][-4:].rjust(10, "*")}

    def verify(self, username, account, code):
        return codes.check((username, "sign-in"), code)[0]
    ...
```

Register it under `sudoo.second_factors` and add it to `SECOND_FACTORS=email,totp,sms`.

### Mailer: how e-mail is sent

`mail/base.py`: `ready` and `send(to, subject, text, html)`. Built in: `smtp` (any mailbox, such as your website's
`no-reply@` address) and `none`. An e-mail service's HTTP API (SendGrid, Amazon SES, Postmark) fits the same
interface.

### Rate limiter: where request counts are kept

`limits/base.py`: `hit(key, limit, window_seconds)` returns a `Decision`. The built-in `memory` counts in the
panel's process, which is exact for one panel. Several panels behind one address would share counts through a
Redis plugin: the same method, with Redis's `INCR` and `EXPIRE`.

---

## 9. Plugins from the marketplace

Besides the built-in plugins and the ones you add to the panel's own package, a super admin can install plugins
from the Sudoo.sh marketplace on the **Plugins** page. The page, buying, licences and troubleshooting are described in
[Marketplace](MARKETPLACE.md); this section says how such a plugin fits the mechanism above.

| Step | What the panel does (`src/sudoo/plugin_manager.py`) |
| :--- | :--- |
| Download | A signed request to the hub; the package goes to a private folder |
| Verify | SHA-256 as stated by the hub, the hub's Ed25519 signature over id, version and SHA-256, with a hub key the panel trusts (active, or retiring before its end) |
| Check | `manifest.json` names the same plugin and version; `min_sudoo_version`, `max_sudoo_version`, `sdk_version` (the panel offers SDK 0.1.0) and `requires` fit; no Python dependencies, compiled files, links or unsafe paths |
| Unpack | `/opt/odoo/manager/plugins/<id>/<version>/package/` (root only); the package file is deleted |
| Register | The manifest's `entry_points` are written as a small `dist-info` folder next to the package, and both folders are added to the **end** of Python's path when the backend starts. `plugins.load(group, name, settings)` then finds the plugin exactly like a built-in one: an installed mailer named `sendgrid` is chosen with `MAILER=sendgrid`. A class written with the plugin SDK (a `SudooPlugin` subclass) is created with its `PluginContext` instead of the settings object (`src/sudoo/plugin_context.py`) |
| Restart | The backend restarts by itself once no job runs; instances and links keep running |
| Keep honest | Every file is hashed at install; the hashes are checked at each start and every 10 minutes. A changed plugin is not loaded |

Rules for a marketplace plugin, on top of [Rules for plugins](#7-rules-for-plugins):

* **Standard library only.** Packages that declare dependencies (`[project] dependencies` in
  `pyproject.toml`, or a `requirements*.txt` with entries) are refused, because this version of the panel has no
  dependency installer. Only `sudoo-plugin-sdk` may be declared, and only runs where the panel has the SDK in a
  version the plugin accepts.
* **Python source only.** No `.so`, `.pyd`, `.pyc` or other compiled files, and no package metadata (`*.dist-info`,
  `*.egg-info`, `*.egg-link`, `*.pth`): the panel writes the entry points from `manifest.json` itself.
* **Your own names.** Entry-point names must not be taken by another plugin of the same group (built in or
  installed), and top-level module names must not clash with the panel's (`sudoo`) or its libraries (`flask`,
  `cryptography`...). Plugins for storage, engines and frameworks
  (`sudoo.storage`, `sudoo.engines`, `sudoo.frameworks`) cannot be installed from the marketplace. A name that two
  installed packages provide is not loaded at all.
* **Declare what you need.** The manifest's `permissions` are shown before installing and checked by the
  marketplace's reviewers.

The `PluginContext` an SDK-built plugin is created with is built from the plugin's install record and its
verified manifest (`src/sudoo/plugin_context.py`): `settings` are the values saved for it (see below); `storage`,
`secrets` and `mail` are the panel's own, one namespace per plugin and present only when the matching permission was
granted at install; `data_dir` is a folder only the plugin writes to, kept across updates and removed on uninstall;
`services` are the panel's own operations (see below).

### Settings of a plugin

An administrator (`settings.manage`) decides four things about an installed plugin. Nothing is on by itself.

| What | How it works (`src/sudoo/plugin_settings.py`) |
| :--- | :--- |
| Settings | What the manifest declares: type, limits, default, and the label and help in English and Arabic. The panel checks each value and keeps it; the plugin reads it live, without a restart |
| Secrets | A setting of type `secret` is encrypted in the panel's vault. It is write-only: no page, answer or log shows it again. A secret that an outbound address uses is never given to the plugin; the panel adds it to the request. When an update no longer links it to an address, the plugin still does not get the saved value: `missing` names it, if it is required, until an administrator enters it again |
| Projects | The plugin is off for every project until it is turned on, for chosen projects or for all of them |
| Addresses | An outbound address the manifest declares works only after an administrator approved it. The approval is for that exact host, port, paths and credential header: an update that changes one asks again, and the page shows what was approved and what it is now |

The API is `GET` and `PATCH /api/v1/plugins/<id>/settings`, `PUT /api/v1/plugins/<id>/projects` and
`PUT /api/v1/plugins/<id>/hosts/<name>`. Saving a secret and approving an address ask for "Confirm it's you". The audit
log names what changed, never a value. Uninstalling the plugin removes all of it.

### Services

`context.services` lets a plugin use the panel for the person or API token a request came from
(`src/sudoo/plugin_services.py`). The plugin passes the `Caller` the panel gave it. Each call checks, in this order:

1. The panel made this caller, for this plugin, and the request it was made for is still running.
2. The plugin has the manifest permission: `instances.read` or `instances.write`.
3. The plugin is on for the project.
4. The person's role and project access, or the token's scope and its owner's rights, as the API checks them.

Then it writes an audit entry with the plugin's id. Answers have the shape of the API's resources; errors are
`ServiceError` with the API's status. A plugin can never do more than the person, nor more than its own permissions.

* **Production.** A plugin can start and back up a production instance, nothing else. A change the panel asks a person to
  confirm is refused, because a plugin cannot confirm.
* **Never available:** passwords, `.env` values, keys, a shell, the database.
* **Limits.** `PLUGIN_LOG_LINES` and `PLUGIN_WAIT_SECONDS` limit what one call returns and how long it waits.
* **Not offered yet** (`ServiceError` 501): instance credentials, a job's technical log, deleting or restoring backups,
  everything of `server`, `events` and `routes`, and calls without a person behind them.

### MCP

`/mcp` lets a person's own assistant program use the panel, through an installed plugin of the group `sudoo.mcp`
(`src/sudoo/web/mcp.py`). It does not exist (404) until such a plugin is installed and on, **and** `MCP_ENABLED` is on.
When several are installed, the first by name answers, or the one `MCP_PLUGIN` names. While that one does not run, no
other takes its place.

* **Who gets in.** An API token whose creator chose **Allow it for MCP**, sent as `Authorization: Bearer`. The choice is
  off by default and made once, when the token is created. Such a token works without a signature at `/mcp` only. Any
  other token needs its usual signature there too. Requests from a page of another site are refused.
* **What it can do.** What the token's scope and its owner's rights allow, and never more than the plugin's
  permissions. The plugin never sees the token. A change to production that needs a confirmation is refused.
* **Limits.** `MCP_REQUESTS_PER_MINUTE` for each token, 64 KB for a request, `MCP_STREAM_SECONDS` and `MCP_MAX_STREAMS`
  for streamed answers. Refused tokens count like wrong sign-ins.
* **Audit.** Every request is recorded as coming from MCP, with its method and the tool's name, never the arguments.

### Failure helpers (Ask AI)

A plugin of the group `sudoo.failure_helpers` answers when a person presses **Ask AI** on a failed build, check or
instance (`src/sudoo/ask_ai/`). It is off until `ASK_AI_ENABLED` is on, the plugin is set up and its addresses are approved,
and it is on for the project.

* **Who may ask.** A signed-in person who may read the branch's logs and has the level `ASK_AI_WHO` names; for
  an instance, one who may read that instance's logs too. API tokens and viewers may not.
* **What the plugin gets.** The reason, the last log lines with secrets hidden, the commit without its author, and,
  with the permission `code.read`, read-only access to the files of that commit. Files that usually hold secrets (`.env`,
  keys, `odoo.conf`...) do not exist for it, and text that looks like a key is hidden in the others. A password without
  quotes is hidden in configuration (YAML, ini, `.env` style), shell and text files, not in code, where it is an expression.
* **What it returns.** A summary, the cause, a suggested fix, and references. The panel cuts long texts, drops references
  that do not exist, shows everything as plain text and never applies a suggested change.
* **Limits.** Time, tokens, provider requests and file look-ups for each question; questions for each person per hour
  and at once; questions and tokens per month (`ASK_AI_*`). The panel counts the tokens itself and stops before a limit
  would be passed. A question also stops when Ask AI, the plugin or the person's access is turned off.

### Outbound addresses

`run.transport(name)` is the way out for such a plugin (`src/sudoo/plugin_transport.py`). The panel makes the request:

* only to a host the manifest declares and an administrator approved, and only to its declared paths, over https;
* only when every address the host resolves to is public; the connection goes to the address that was checked;
* never through a redirect;
* with the saved key added by the panel. The plugin does not get the key, and may not send that header itself;
* within `PLUGIN_HTTP_TIMEOUT_SECONDS`, `PLUGIN_HTTP_REQUEST_KB` and `PLUGIN_HTTP_ANSWER_KB`.

The audit log has the address's name, the sizes and the status, never a body, a header or the key.

These checks cover what goes through the context. They are not a sandbox: a plugin runs inside the panel's process, which
is why only signed and reviewed packages are installed.

The plugin SDK (`sudoo-plugin-sdk`) builds, checks and packs plugins in this format.
It is published on PyPI as [`sudoo-plugin-sdk`](https://pypi.org/project/sudoo-plugin-sdk/):

```bash
pip install sudoo-plugin-sdk
```

## 10. Visual effects

An effect plugin (manifest type `effect`) decorates the panel's pages: falling particles, what settles on the edges of
cards, and frost in their corners. **It is data only.** The package holds one JSON description and, when wanted, a few
small PNG pictures. It has no Python, JavaScript or CSS; the drawing engine is part of the panel, so a new effect needs
no panel update. The page's content policy stays as it is.

### The package

```text
manifest.json          type "effect"; no entry points, permissions, settings, outbound hosts or requirements
assets/effect.json     the description, at most 16 KB
assets/<name>.png      pictures the description names (optional)
README.md, CHANGELOG.md, LICENSE, icon.png or icon.svg (optional)
```

Any other file, a file the description does not name, or anything in the manifest that code would need is refused. The
package is signed and verified like every marketplace plugin; its files are checked again every 10 minutes. Installing,
turning on or off and uninstalling do not restart the panel.

### The description (format 1)

```json
{
  "format": 1,
  "name": { "en": "First snow", "ar": "أول الثلج" },
  "dates": { "from": "12-01", "to": "02-28" },
  "particles": [
    {
      "shape": "dot",
      "size": [2, 9],
      "speed": [18, 64],
      "density": 60,
      "sway": 9,
      "colours": { "light": ["#a8bed9"], "dark": ["#eef5ff"] }
    }
  ],
  "settle": {
    "on": true,
    "height": 5,
    "colours": { "light": ["#ffffff", "#eef4fb"], "dark": ["#fafdff", "#a9bdd6"] }
  }
}
```

| Field | Value |
| :--- | :--- |
| `format` | `1`. A panel refuses a format it does not know |
| `name`, `description` | Texts in `en` and `ar`: at most 60 and 200 characters. `description` is optional |
| `dates` | Optional. `from` and `to` as `MM-DD`, both included; the range may pass the new year. Without it the effect shows all year |
| `particles` | 1 to 4 kinds of particle (below) |
| `settle` | Optional. What comes to rest on the top edge of cards |
| `growth` | Optional. Frost that grows from the corners of cards |

Each kind of particle:

| Field | Value |
| :--- | :--- |
| `shape` | `dot`, `flake`, `leaf`, `petal`, `streak` (rain), `star` or `image` |
| `image` | The name of a PNG in `assets/`, only with the shape `image` |
| `colours` | 1 to 6 colours (`#rrggbb`) for `light` and for `dark`; every shape but `image` needs them |
| `size` | `[smallest, largest]` in pixels, 0.5 to 48. Small ones are far away: slower and fainter |
| `speed` | `[slowest, fastest]` in pixels a second, 2 to 1200 |
| `density` | Particles per million square pixels of the window, 1 to 400; all kinds together at most `VISUAL_EFFECTS_MAX_DENSITY` |
| `opacity` | Optional `[faintest, clearest]`, 0.05 to 1 |
| `sway` | Optional. Pixels a second from side to side, 0 to 80 |
| `wind` | Optional `[lowest, highest]`, -200 to 200 pixels a second; the wind changes slowly between the two |
| `spin` | Optional `[lowest, highest]`, -360 to 360 degrees a second |

`settle`: `on`; `look`, `layer` (a thin, soft, uneven layer: snow) or `pieces` (the fallen particles themselves:
leaves); `height`, 1 to 12 pixels; `colours`, from the top of a layer to its foot; `shadow` under it; and `deep`.

`settle.deep` (optional, only with the look `layer`; Sudoo.sh 3.17.0 or later): the layer gets deeper while it snows.
`height` is how high it lies in the end, 4 to 40 pixels and not lower than `settle.height`, where it begins; `minutes`
is how long that takes, 1 to 240. It lies in soft hills, slides where it is too steep, and never reaches words, controls
or the card above. `VISUAL_EFFECTS_MAX_SNOW` limits it.

`play` (optional, needs `settle.deep`; Sudoo.sh 3.17.0 or later): what people may do with that snow. Each is `true` or
`false`, and `false` when it is not named:

| Field | Value |
| :--- | :--- |
| `brush` | Push the snow with the pointer, and stir what falls |
| `balls` | Roll snowballs out of the snow and throw them |
| `snowman` | Put one ball on another, which makes a snowman. Needs `balls` |

```json
"settle": { "on": true, "height": 5, "deep": { "height": 24, "minutes": 25 }, "colours": { "...": [] } },
"play": { "brush": true, "balls": true, "snowman": true }
```

An older panel refuses a description with these fields. Set `min_sudoo_version` to `3.17.0` in the manifest of a package
that uses them: the marketplace then keeps offering older panels the last version that runs there.

`growth`: `on`; `corners`, one or two of `top-start`, `top-end`, `bottom-start`, `bottom-end`, the main one first (they
are mirrored on right-to-left pages); `extent`, the share of the card's width it reaches, 0.1 to 0.6; `density` of its
marks, 0.1 to 1.5; and its four parts, each optional: `sheen` (a soft light on the card), `rim` (the card's edge
catching light), `cracks` (short grainy lines from the edges) and `crystals` (fine grains).
Marks are never drawn behind words, and the sheen is held back there so that small text keeps a contrast of 4.5:1,
whatever strength the description asks for.

`shadow` and each part of `growth` are given for `light` and `dark` as
`{"colour": "#rrggbb", "strength": 0 to 1}`.

A field the format does not know, a number out of its range, a field named twice, too many particles or pictures, and a
picture that is not one small still PNG are refused, with a sentence that names the field. The limits an administrator
may change are the `VISUAL_EFFECTS_*` settings ([CONFIGURATION](CONFIGURATION.md)).

### How it is drawn

The engine (`web/src/visual-effects/`) is a file of its own that browsers fetch only while an effect shows. It draws on
one canvas under the top bar, menus and dialogs, which takes no clicks and is hidden from screen readers; frost is drawn
once per card, behind the card's content. Nothing is drawn over words, fields, buttons, pictures, charts, logs or status
marks. Only the cards that offer themselves in the code (`useEffectSurface`) carry snow or frost.

It draws at most 60 times a second and at most 2 pixels per pixel, stops while the tab is hidden or a dialog is open,
and draws fewer particles, then none that move, when a frame takes longer than `VISUAL_EFFECTS_FRAME_MS`. With `play`,
it first has less loose snow, then no play. It does the same when the page gets fewer than `VISUAL_EFFECTS_MIN_FPS` frames
a second, and takes a step back that did not help.

The play listens to the pointer without being in its way. A press is the snow's only when there is snow or a ball under
it and the page has nothing there to press, type in, drag or read; right clicks, presses with a key held and everything
else reach the page untouched. On a touch screen a finger scrolls as always: it takes a ball it is put on, or rolls one
when it goes sideways through the snow. Nothing plays while the effect is still, paused or waiting.

## 11. Colour plugins

A colour plugin (manifest type `colours`) gives the panel another colouring: tinted greys, a soft light at the top of the
page, a stronger main button and a glass top bar. **It is data only**, like a visual effect: one JSON description with a
few numbers and at most one colour. It has no Python, JavaScript or CSS, and nothing of its text reaches the page's
styles: the panel works out every colour itself. It is not the type `theme`, which brings files of its own.

One colour plugin shows at a time, the one turned on last, and it shows together with a visual effect. Installing,
turning on or off and uninstalling do not restart the panel.

### The package

```text
manifest.json          type "colours"; no entry points, permissions, settings, outbound hosts or requirements
assets/colours.json    the description, at most 4 KB
README.md, CHANGELOG.md, LICENSE, icon.png or icon.svg, screenshots (optional)
```

Any other file is refused. The package is signed and verified like every marketplace plugin.

### The description (format 1)

```json
{
  "format": 1,
  "name": { "en": "Evening glow", "ar": "وهج المساء" },
  "dark": { "tint": 0.6, "glow": 0.6, "button": 0.6, "glass": 0.6 },
  "light": { "tint": 0.25, "glow": 0.2, "button": 0.6, "glass": 0.6 }
}
```

| Field | Value |
| :--- | :--- |
| `format` | `1`. A panel refuses a format it does not know |
| `name`, `description` | Texts in `en` and `ar`: at most 60 and 200 characters. `description` is optional |
| `accent` | Optional, `#rrggbb`. Without it the colours come from the panel's own accent (`BRAND_COLOR`). With it, links, the main button and the charts' first colour take this accent as well |
| `place` | Optional. Where the light stands: `start`, `center` (usual) or `end`; mirrored on right-to-left pages |
| `dark`, `light` | Four numbers from 0 to 1 for each theme, all of them needed |

| Number | What it does; 0 leaves the panel's own |
| :--- | :--- |
| `tint` | How much of the accent is in the background, the cards, the lines and the text |
| `glow` | The light at the top of the page |
| `button` | A fuller main button with white text, and the open page in the menu |
| `glass` | How much shows through the top bar and the menu |

0.6 is the full colouring; more only adds colour. Light mode needs far less than dark mode to look calm.

### What the panel keeps

- **Text stays readable.** Text has a contrast of at least 4.5:1 on every background, in the light and on the main
  button, whatever the description, the strength or `BRAND_COLOR` asks for: a colour goes only as far as that allows. A
  colour the plugin does not change (a state, `BRAND_COLOR` as text) never reads worse on a background than 4.5:1, or
  than it did before where that was less.
- **Colours with a meaning stay:** states, logs, the web shell, the flame graph and the charts' other colours.
- People whose device asks for more contrast or sets its own colours see the panel's own; with less transparency asked
  for, the bars are solid.

A super admin sets the strength for dark and for light mode under **Options**, 0 to 150 percent; 0 leaves that theme
alone. The usual strengths and the switches are the `COLOUR_PLUGINS_*` settings ([CONFIGURATION](CONFIGURATION.md)).
