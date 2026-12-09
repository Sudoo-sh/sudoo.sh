<div align="center">

<a href="https://sudoo.sh"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/brand/mark-animated-dark.svg"><img src="docs/images/brand/mark-animated.svg" alt="Sudoo.sh" width="96" height="96"></picture></a>

<h1>Sudoo.sh</h1>

### Every Odoo environment your team needs, on a server you own.

Demos, test branches, training copies, customer previews and production.<br>
One server, one price, as many environments as it can hold.

<p>
<a href="https://demo.sudoo.sh"><img alt="Try the live demo" src="https://img.shields.io/badge/Try_the_live_demo-714B67?style=for-the-badge"></a>
<a href="#install-in-one-command"><img alt="Install" src="https://img.shields.io/badge/Install_in_one_command-2B2B2B?style=for-the-badge"></a>
<a href="https://docs.sudoo.sh"><img alt="Documentation" src="https://img.shields.io/badge/Documentation-2B2B2B?style=for-the-badge"></a>
</p>

[![CI](https://github.com/Sudoo-sh/sudoo.sh/actions/workflows/ci.yml/badge.svg)](https://github.com/Sudoo-sh/sudoo.sh/actions/workflows/ci.yml)
![Odoo 16+](https://img.shields.io/badge/Odoo-16%2B-714B67?logo=odoo&logoColor=white)
![Community and Enterprise](https://img.shields.io/badge/Community_%26_Enterprise-supported-714B67)
![English and Arabic](https://img.shields.io/badge/English_%26_Arabic-✓-2B2B2B)
[![Licence](https://img.shields.io/badge/licence-Sudoo.sh_Licence_1.0-blue)](LICENSE.md)

</div>

<p align="center">
  <img src="docs/images/manual/branches-1-project-en.png" alt="A project in Sudoo.sh: its branches by stage, each one a running Odoo" width="900">
</p>

## Why teams choose Sudoo.sh

Odoo teams need many environments: a demo for each prospect, a copy for every feature branch, one per training class,
and a link for the customer to check a fix. On hosted platforms each extra environment adds to the monthly bill, so
teams ration them.

Sudoo.sh turns that around. You pay for one server. Every branch of your repository becomes a running Odoo with its
own HTTPS address in about two minutes. Environments nobody is using pause themselves, so one ordinary server holds
dozens of them.

| | Hosted, billed per environment | Sudoo.sh |
| :--- | :--- | :--- |
| One more demo or test branch | adds to the bill | no extra cost |
| Environments nobody is using | billed while idle | paused until someone opens them |
| A demo for a prospect | wait for a build | its own link in about two minutes |
| Where your code and data live | the provider's cloud | your own server |

## What you get

- **A running Odoo for every branch.** Any version from 16, Community or Enterprise, updated on every push to GitHub.
- **Development, staging and production.** Promote code through the stages. Production updates are backed up first
  and tried on a staging copy before they go live.
- **Backups you can trust.** Daily backups, one-click restore and rollback, and optional off-site copies.
- **Your own addresses.** Automatic HTTPS for every instance, on a managed name or your own domain.
- **Built for teams and clients.** Roles, teams, second factors and passkeys, a client portal, and a full audit log.
- **Moving from Odoo.sh.** A guided move brings each branch over, development first and production last.
- **Sell your Odoo solutions.** A store for partners, with orders, approvals and automatic installs.
- **Automation.** A signed REST API, Odoo apps that create instances from a CRM lead, a task or a ticket, and
  plugins from the [marketplace](https://marketplace.sudoo.sh).
- **In English and Arabic,** light and dark.

## Who it is for

**Odoo partners and integrators** who demo, test and deliver for many customers.
**In-house Odoo teams** who want every change tested before production.
**Trainers and schools** who need an instance per class or student.
**Freelancers** who want professional environments without a large bill.

## See it before you install

Open the **[live demo](https://demo.sudoo.sh)**. It runs in your browser with sample data and needs no sign-up.

## Install in one command

On a Linux server (Ubuntu 22.04 or later, or Debian 12 or later):

```bash
curl -fsSL https://github.com/Sudoo-sh/sudoo.sh/releases/latest/download/sudoo-install.sh | sudo bash
```

The installer checks the server, installs what is missing and starts Sudoo.sh. It prints the panel's address and a
setup code. Open the address, enter the code and create your account. Everything else is set up in the browser.

Every release is signed. To check the installer before you run it, and for other ways to install, see the
[installation guide](docs/manual/01-install-sudoo.md) and the [administrator guide](docs/ADMIN_GUIDE.md).

## Documentation

| I want to... | Read |
| :--- | :--- |
| Learn to use the panel | [User manual](docs/USER_MANUAL.md) |
| Follow a task step by step (in English and Arabic) | [Workflows](docs/manual/README.md) |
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
| [marketplace.sudoo.sh](https://marketplace.sudoo.sh) | Plugins and Odoo solutions |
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

## Licence

Sudoo.sh is licensed under the [Sudoo.sh Licence Agreement 1.0](LICENSE.md). Use follows the plans at
[sudoo.sh/pricing](https://sudoo.sh/pricing). The source is public so you can review it. "Sudoo" and "Sudoo.sh" and
the logo are trademarks; see [TRADEMARKS.md](TRADEMARKS.md).

Contributions are welcome: read [CONTRIBUTING.md](CONTRIBUTING.md) and the [Code of Conduct](CODE_OF_CONDUCT.md).

<sub>Odoo and Odoo.sh are trademarks of Odoo S.A. Sudoo.sh is an independent project, not affiliated with or endorsed by
Odoo S.A.</sub>
