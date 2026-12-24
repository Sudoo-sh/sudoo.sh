# Documentation

Everything about Sudoo.sh, in one place. The same pages are on GitHub and inside the panel (sidebar, **Help**).

---

## Start here

| If you are... | Read |
| :--- | :--- |
| New to the panel | [Project overview](../README.md), then the [User manual](USER_MANUAL.md) |
| A developer or maintainer (you keep instances up to date) | [User manual](USER_MANUAL.md): sections 1 to 6 |
| Doing a job step by step (install, backups, domains, client portal...) | [Workflows](manual/README.md), in English and Arabic |
| Installing Sudoo.sh, or running the server | [Administrator guide](ADMIN_GUIDE.md): one command installs everything |
| A super admin or administrator of the panel | [User manual](USER_MANUAL.md), then the [Administrator guide](ADMIN_GUIDE.md) |
| A developer connecting another system to an instance | [API and webhooks](API.md) |
| A developer changing the panel | [Architecture](ARCHITECTURE.md), [Design](DESIGN.md) and [Security](SECURITY.md) |
| Reviewing security | [Security](SECURITY.md) |
| Running Sudoo.sh on a Windows server (planned, not supported yet) | [Windows servers](WINDOWS.md) |

---

## Find an answer

| I want to... | Where |
| :--- | :--- |
| Create an instance | [User manual: Creating an instance](USER_MANUAL.md#5-creating-an-instance) |
| Give a private repository to the server | [User manual: GitHub access](USER_MANUAL.md#8-github-access-private-repositories) |
| Get a developer's latest push into an instance | [User manual: Keeping the code up to date](USER_MANUAL.md#6-keeping-the-code-up-to-date) |
| Add an OCA repository | [User manual: Submodules](USER_MANUAL.md#7-submodules) |
| Understand a status (Paused, Switched off...) | [User manual: Statuses](USER_MANUAL.md#statuses) |
| Read the Overview page and its charts | [User manual: The Overview page](USER_MANUAL.md#3-the-overview-page) |
| Create an account or set a new password | [User manual: Accounts and roles](USER_MANUAL.md#9-accounts-and-roles) |
| Know which passwords are accepted | [User manual: Password rules](USER_MANUAL.md#password-rules) |
| Find the panel's and the instances' addresses, or open ports 80 and 443 | [Administrator guide: Public addresses](ADMIN_GUIDE.md#7-public-addresses) |
| Change how the server is reached (direct, proxy, tunnel) | [Administrator guide: Changing how the server is reached](ADMIN_GUIDE.md#14-changing-how-the-server-is-reached) |
| Choose how long an instance lives | [User manual: Creating an instance](USER_MANUAL.md#5-creating-an-instance), step 8 |
| Restore an instance from a backup | [User manual: The Backups card](USER_MANUAL.md#the-backups-card) |
| Find or download a backup, or know when backups are taken | [User manual: Backups and audit log](USER_MANUAL.md#11-backups-and-audit-log) |
| Change the time of the daily backups | [User manual: Settings](USER_MANUAL.md#12-settings), group **Backups** |
| Back up an instance or the panel | [Administrator guide: Backups](ADMIN_GUIDE.md#10-backups) |
| Add a new Enterprise version | [Administrator guide: Enterprise add-ons](ADMIN_GUIDE.md#9-odoo-enterprise-add-ons) |
| Fix a problem | [Administrator guide: Troubleshooting](ADMIN_GUIDE.md#13-troubleshooting) |
| Know how premium features install, or why one is not installed | [Premium features](PREMIUM.md) |
| Call an instance from Python or Postman | [API and webhooks](API.md) |
| Create or restart instances from a CI pipeline or a script | [Panel API](PANEL_API.md) |
| Manage instances from a terminal (`pipx install sudoo-cli`) | [Command line guide](https://docs.sudoo.sh/cli), [sudoo-cli on PyPI](https://pypi.org/project/sudoo-cli/) |
| Build a plugin (`pip install sudoo-plugin-sdk`) | [Plugins](PLUGINS.md), [sudoo-plugin-sdk on PyPI](https://pypi.org/project/sudoo-plugin-sdk/) |
| Update instances the moment code is pushed | [Plugins: update triggers](PLUGINS.md#5-update-triggers-what-starts-a-code-update) |
| Use open ports instead of the default public links, or keep Enterprise in git | [Plugins](PLUGINS.md) |
| Install or buy a plugin from the marketplace, or link the panel to an account | [Marketplace](MARKETPLACE.md) |
| Look up a setting | [Configuration](CONFIGURATION.md) |
| Send sign-in codes from Gmail | [Administrator guide: E-mail](ADMIN_GUIDE.md#6-e-mail) |
| Change the look (colours, fonts, motion) | [Design](DESIGN.md#9-restyling-sudoosh) |
| Know why something was built this way | [Architecture: Design decisions](ARCHITECTURE.md#6-design-decisions) |

---

## Concepts explained with examples

Short explanations of the ideas the panel is built on, written for people who have not met them before. Each one
starts with an everyday comparison, then shows what it looks like on a Sudoo.sh server.

| Concept | In one sentence |
| :--- | :--- |
| [Public addresses](concepts/PUBLIC_ADDRESSES.md) | How the panel and every instance get a public https address: the server's own ports 80 and 443, your reverse proxy, or a tunnel for a server without open ports. |
| [Docker and containers](concepts/DOCKER.md) | How many Odoo versions run side by side on one server without disturbing each other. |
| [The gateway (reverse proxy)](concepts/GATEWAY.md) | The small program in front of every instance that records visits and wakes paused instances. |
| [Deploy keys](concepts/DEPLOY_KEYS.md) | How the server reads a private GitHub repository without anyone's password or token. |
| [Git submodules](concepts/GIT_SUBMODULES.md) | How one repository includes others, such as OCA module collections. |
| [Passwords and encryption](concepts/PASSWORDS_AND_ENCRYPTION.md) | Why panel passwords are hashed, why other secrets are encrypted, and the difference. |
| [Web attacks and how the panel stops them](concepts/WEB_ATTACKS.md) | Password guessing, forged requests, injected scripts and commands, with examples. |

---

## All documents

| Document | Contents |
| :--- | :--- |
| [Project overview](../README.md) | What the panel does, technologies and what they bring, components, installation |
| [User manual](USER_MANUAL.md) | Every page and button, step by step |
| [Administrator guide](ADMIN_GUIDE.md) | Server, installation, settings, files, links, backups, Enterprise, troubleshooting |
| [API and webhooks](API.md) | Odoo's APIs through an instance's link, with examples |
| [Architecture](ARCHITECTURE.md) | Components, request flow, life of an instance, decisions and their reasons |
| [Kubernetes engine (beta)](KUBERNETES_ENGINE.md) | The engine layer, running instances on k3s, isolation, the panel's cluster access, nodes, phases |
| [Frameworks (design)](FRAMEWORKS.md) | How the panel will run other application frameworks than Odoo: engines and frameworks, hooks, capabilities, migration rules, phases |
| [Security](SECURITY.md) | What is protected, how, and what is not |
| [Configuration](CONFIGURATION.md) | Every setting, with its type and default |
| [Performance](PERFORMANCE.md) | How fast the panel and the gateway are, how it is measured, and what keeps them fast |
| [Plugins](PLUGINS.md) | Choosing how instances are reached and where Enterprise comes from; writing your own |
| [Marketplace](MARKETPLACE.md) | Installing and buying plugins, licences, the hub connection, what is protected |
| [Product manifest](PRODUCT_MANIFEST.md) | `sudoo-product.yaml`: how a product's repository describes it, its JSON Schema and the checks |
