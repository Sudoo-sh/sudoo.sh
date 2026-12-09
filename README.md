<div align="center">

<a href="https://sudoo.sh"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/brand/mark-animated-dark.svg"><img src="docs/images/brand/mark-animated.svg" alt="Sudoo.sh" width="96" height="96"></picture></a>

<h1>Sudoo.sh</h1>

### Push your code. Get a live Odoo on your own server.

Every branch of your Odoo repository becomes a running Odoo with its own link:<br>
development, staging and production, side by side, on a server you control.

<p>
<a href="https://demo.sudoo.sh"><img alt="Try the live demo" src="https://img.shields.io/badge/Try_the_live_demo-714B67?style=for-the-badge"></a>
<a href="#install-in-one-command"><img alt="Install free" src="https://img.shields.io/badge/Install_free-2B2B2B?style=for-the-badge"></a>
<a href="https://sudoo.sh/pricing"><img alt="See pricing" src="https://img.shields.io/badge/See_pricing-2B2B2B?style=for-the-badge"></a>
</p>

<sub>Free for one production branch. Development and staging branches are unlimited.</sub>

[![CI](https://github.com/Sudoo-sh/sudoo.sh/actions/workflows/ci.yml/badge.svg)](https://github.com/Sudoo-sh/sudoo.sh/actions/workflows/ci.yml)
![Odoo 16+](https://img.shields.io/badge/Odoo-16%2B-714B67?logo=odoo&logoColor=white)
![Community and Enterprise](https://img.shields.io/badge/Community_%26_Enterprise-supported-714B67)
![English and Arabic](https://img.shields.io/badge/English_%26_Arabic-✓-2B2B2B)
[![Licence](https://img.shields.io/badge/licence-Sudoo.sh_Licence_1.0-blue)](LICENSE.md)

</div>

<p align="center">
  <img src="docs/images/manual/branches-1-project-en.png" alt="A project in Sudoo.sh: its branches by stage, each one a running Odoo" width="900">
</p>

## Every extra Odoo environment costs you money

An Odoo team never needs just one database. Every prospect wants a demo. Every feature branch should run before it
reaches the client. Every training class needs its own copy. Every customer wants a link to check a fix.

On hosted platforms, each of those environments adds to the monthly bill. So teams ration them: demos are deleted too
early, features share one staging, and some work never runs anywhere before it goes live.

## Pay for one server, not for every environment

Sudoo.sh gives your team the branch workflow you know, on a server you rent or own. You pay for the server, not for
each environment. Instances nobody is using pause themselves and wake on the next visit, so one ordinary server holds
dozens of them. Your client code and databases never leave your server.

## One push becomes a live update, safely

```mermaid
flowchart LR
    A([You push to staging]) --> B[Backup first]
    B --> C[Upgrade only<br>changed modules]
    C --> D([Staging is live])
    D --> E{Approved?}
    E -- yes --> F[Merge into main]
    F --> G[Backup first]
    G --> H([Production is live])
    C -. a step fails .-> R[Code and database<br>go back]
```

| | |
| :--- | :--- |
| **1. You push to staging** | A commit lands on the staging branch. The panel picks it up on its own. |
| **2. A backup comes first** | Before anything changes, the panel backs up the staging instance. |
| **3. Only what changed is upgraded** | The code is pulled and only the changed modules are upgraded. If a step fails, the code and the database go back. |
| **4. Staging is live** | Odoo restarts with the new code at staging's own link, ready to be checked. |
| **5. Merge into main** | Once the change is approved, merge it. Production updates the same safe way, backup first. |
| **6. Production is live** | The client's Odoo runs the new code, and every step is in the activity log. |

## Everything your team needs, on one server

**Every branch, its own Odoo.** Pick a repository, a branch, the Odoo version and the edition. Each branch gets its own
database, its own HTTPS link and its own stage.

```mermaid
flowchart LR
    subgraph S[" One server you own "]
        direction LR
        D1[feature/invoice] --> ST[staging]
        D2[feature/crm] --> ST
        D3[demo/acme] -.-> ST
        ST -->|promote| P[main · production]
    end
    style P stroke-width:3px
```

| Development | Staging | Production |
| :--- | :--- | :--- |
| Pauses when nobody uses it | Loads a copy of production data | Never paused, never expires |
| Wakes on the next visit | The copy sends no e-mail | Backed up every day |
| Removed after a set time, or kept | Kept longer than development | Asks before risky actions |

**Move from Odoo.sh in an afternoon.** Import an Odoo.sh backup: its Odoo version is checked, a backup is taken first,
and you test it on a staging copy before going live. A guided move *(early access)* takes each branch over, development
first and production last.

```mermaid
flowchart LR
    O[(Odoo.sh backup)] --> V[Odoo version<br>checked] --> B[Backup<br>taken first] --> T[Tested on a<br>staging copy] --> L([Live on your server])
```

**Safe by default.** Five roles decide who can do what. A second step protects each sign-in. The activity log records
every action. Instances in use are backed up every day, and again before every deletion, with one-click restore and
rollback.

**Plugins.** Change how instances are reached (public links or your own domain), where Enterprise comes from and who
signs in. More plugins come from the [marketplace](https://marketplace.sudoo.sh).

**Failed builds, explained** *(early access)*. When an update fails, the panel says why in plain words and what to try
next, while the last working version keeps running.

**Sell your Solutions** *(early access, approved partners)*. Sell ready Odoo Solutions to your customers by the month,
from your own store, with orders, approvals and automatic installation.

**And more:** alerts by e-mail, Slack, Discord and Teams; live figures and charts; upgrades to the next Odoo version;
a signed REST API; and free [Odoo apps](https://github.com/Sudoo-sh/sudoo-odoo) that create instances from a CRM lead,
a project task or a helpdesk ticket. In English and Arabic, light and dark.

<table>
  <tr>
    <td width="50%"><img src="docs/images/manual/backups-1-list-en.png" alt="Backups: daily copies with download and restore"><br><sub><b>Backups.</b> Daily copies, download, restore and rollback.</sub></td>
    <td width="50%"><img src="docs/images/manual/team-1-accounts-en.png" alt="Accounts: roles and second factors for every person"><br><sub><b>Your team.</b> Roles, second factors and who signed in when.</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/images/manual/plugins-1-marketplace-en.png" alt="Plugins from the marketplace, installed from the panel"><br><sub><b>Plugins.</b> Add what your setup needs, from the panel.</sub></td>
    <td width="50%"><img src="docs/images/manual/security-1-audit-en.png" alt="The audit log: every action, by whom and when"><br><sub><b>Audit log.</b> Every action, by whom and when.</sub></td>
  </tr>
</table>

## You control every angle of it

Nothing in Sudoo.sh is fixed for you. Every rule, limit and timing is a setting, with a sensible default that you can
change from the browser:

- **Your server, your data.** It runs on your Linux server, behind your own domain, proxy or tunnel.
- **Your rules.** How long instances live, when they pause, when backups run and how many are kept, who must approve
  what, and which sign-in methods are allowed.
- **Your people.** Roles, teams, per-project and per-branch access, client portals, temporary access with approval,
  and a full audit log.
- **Your workflow.** Which branches are development, staging or production, which modules each instance gets, and
  which Odoo versions and editions you offer.
- **Your integrations.** Plugins, the API, webhooks and alerts, switched on and off as you need.

```mermaid
flowchart TB
    Y((You)) --> S1[Server and data]
    Y --> S2[Rules and timings]
    Y --> S3[People and access]
    Y --> S4[Workflow and stages]
    Y --> S5[Integrations]
    S1 --- s1a[Domain · proxy · tunnel · engine]
    S2 --- s2a[Lifetimes · pauses · backups · approvals]
    S3 --- s3a[Roles · teams · branches · clients · audit]
    S4 --- s4a[Stages · modules · versions · editions]
    S5 --- s5a[Plugins · API · webhooks · alerts]
```

Every setting is described in the [configuration reference](docs/CONFIGURATION.md).

## Built for teams that deliver Odoo

- **Odoo partners and integrators** who demo, test and deliver for many customers.
- **In-house Odoo teams** who want every change tested before production.
- **Trainers and schools** who need an instance per class or student.
- **Freelancers** who want professional environments without a large bill.

## The Odoo.sh way of working, on your own server

| | Odoo.sh | Sudoo.sh |
| :--- | :--- | :--- |
| Where it runs | Odoo S.A.'s cloud | Your own Linux server |
| Code and databases | Held by Odoo S.A. | Stay on your server |
| Odoo Community | Not available | Supported |
| Odoo Enterprise | Included in the subscription | With your own copy of its add-ons |
| Odoo versions | The versions Odoo S.A. supports | Any version from 16.0 |
| Price | Enterprise subscription, plus workers, storage and staging | Free for one production branch, [paid plans](https://sudoo.sh/pricing) for more, plus your server |

More in [Odoo.sh and Sudoo.sh](docs/ODOO_SH.md).

## What to know before you choose

Sudoo.sh is honest about its trade-offs:

- **You run the server.** Installing and updating take one command each, but the server is yours to keep running.
  If you do not want to run any server at all, or want Odoo S.A. to host and support everything under one contract,
  Odoo.sh is the better choice.
- **Enterprise needs your own copy of its add-ons**, under your own Odoo subscription or partner code.
- **Memory sets the pace.** A running instance needs about 1 to 1.5 GB of memory. Idle instances pause, so a small
  server holds many, but only a few run at the same moment.
- **Some features are in early access:** failed-build explanations, the partner store and the guided Odoo.sh move.

The full list is in [Known limitations](docs/ADMIN_GUIDE.md#known-limitations).

## See it before you install anything

Open the **[live demo](https://demo.sudoo.sh)**. It runs in your browser with sample data and needs no sign-up.

## Install in one command

On a Linux server with 2 GB of memory (Ubuntu 22.04 or later, or Debian 12 or later):

```bash
curl -fsSL https://github.com/Sudoo-sh/sudoo.sh/releases/latest/download/sudoo-install.sh | sudo bash
```

```mermaid
flowchart LR
    I[Run the command] --> L[Open the link<br>enter the setup code] --> R[Connect your<br>repository] --> P([Push a branch:<br>it is live])
```

It ends by printing your panel's link and a one-time setup code. Then:

1. Open the link and enter the code to create your account.
2. Connect your repository.
3. Push a branch.

Every release is signed. To check the installer before you run it, and for other ways to install, see the
[installation guide](docs/manual/01-install-sudoo.md) and the [administrator guide](docs/ADMIN_GUIDE.md).

## Documentation

| I want to... | Read |
| :--- | :--- |
| Learn to use the panel | [User manual](docs/USER_MANUAL.md) |
| Follow a task step by step, in English and Arabic | [Workflows](docs/manual/README.md) |
| Install and run the server | [Administrator guide](docs/ADMIN_GUIDE.md) |
| Look up a setting | [Configuration](docs/CONFIGURATION.md) |
| Move from Odoo.sh, or back | [Odoo.sh and Sudoo.sh](docs/ODOO_SH.md) |
| Connect another system | [Panel API](docs/PANEL_API.md) and [API and webhooks](docs/API.md) |
| Review security | [Security](docs/SECURITY.md) |
| Understand how it is built | [Architecture](docs/ARCHITECTURE.md) |
| See everything | [Documentation index](docs/README.md), also at [docs.sudoo.sh](https://docs.sudoo.sh) |

## The Sudoo.sh family

| | |
| :--- | :--- |
| [sudoo.sh](https://sudoo.sh) | Website, plans and pricing |
| [demo.sudoo.sh](https://demo.sudoo.sh) | Live demo of the panel |
| [docs.sudoo.sh](https://docs.sudoo.sh) | Documentation |
| [marketplace.sudoo.sh](https://marketplace.sudoo.sh) | Plugins and Odoo Solutions |
| [app.sudoo.sh](https://app.sudoo.sh) | Your Sudoo.sh account |
| [status.sudoo.sh](https://status.sudoo.sh) | Service status |
| [Odoo apps](https://github.com/Sudoo-sh/sudoo-odoo) | Manage instances from your own Odoo |

## Contact

| | |
| :--- | :--- |
| Help and questions | [support@sudoo.sh](mailto:support@sudoo.sh) |
| Plans, partners and signed agreements | [sales@sudoo.sh](mailto:sales@sudoo.sh) |
| Report a security problem privately | [security@sudoo.sh](mailto:security@sudoo.sh), or see [SECURITY.md](SECURITY.md) |
| Bugs and ideas | [Issue forms](../../issues/new/choose) |

## Your next push, live on your own server

<p>
<a href="https://demo.sudoo.sh"><img alt="Try the live demo" src="https://img.shields.io/badge/Try_the_live_demo-714B67?style=for-the-badge"></a>
<a href="#install-in-one-command"><img alt="Install free" src="https://img.shields.io/badge/Install_free-2B2B2B?style=for-the-badge"></a>
</p>

## Licence

Sudoo.sh is licensed under the [Sudoo.sh Licence Agreement 1.0](LICENSE.md). Use follows the plans at
[sudoo.sh/pricing](https://sudoo.sh/pricing). The source is public so you can review it before you install. "Sudoo"
and "Sudoo.sh" and the logo are trademarks; see [TRADEMARKS.md](TRADEMARKS.md).

Contributions are welcome: read [CONTRIBUTING.md](CONTRIBUTING.md) and the [Code of Conduct](CODE_OF_CONDUCT.md).

<sub>Odoo and Odoo.sh are trademarks of Odoo S.A. Sudoo.sh is an independent project, not affiliated with or endorsed by
Odoo S.A.</sub>
