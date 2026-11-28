# Product manifest (`sudoo-product.yaml`)

A **Product** is a set of Odoo modules from one of your company's repositories that your panel can add to the
branches of your projects ([Admin Guide](ADMIN_GUIDE.md#35-products)). The panel learns what a product is from a
manifest: a file named `sudoo-product.yaml` at the top of **every version branch** of the product's repository
(19.0, 20.0, ...). It reads the manifest when the product is created from its repository, when someone presses
**Refresh** (Update) on the product's page, and each time the product is added to a branch. Fields someone changes by
hand on the panel stay on top of the manifest's (overrides) until they are cleared.

The format is described by a JSON Schema, the one source both the panel and the product checker use:

| Where | Path |
| :--- | :--- |
| In the panel's package (what the panel and the checker load) | `src/sudoo/products/schema/sudoo-product.schema.json` |
| In the documentation (the same file, for tools and editors) | `docs/schemas/sudoo-product.schema.json` |
| Its `$id` | `https://sudoo.sh/schemas/sudoo-product/1.json` |

The checks (the product's **Checked** status) are in `src/sudoo/products/manifest_check.py`, a module that needs only
Python and PyYAML, so a template repository's CI or a command line can run exactly what the panel runs:

```bash
python src/sudoo/products/manifest_check.py path/to/checked-out-branch --branch 19.0 --version 19.0
```

It prints each check and ends with `PASSED`, `WARNING` or `FAILED` (exit code 1 when failed); `--json` prints the
result as JSON. The standard Odoo Community apps of each version, which a module may depend on without declaring them,
are listed in `src/sudoo/products/odoo_apps/<version>.txt`: the same lists as the `sudoo product check` command line
(sudoo-cli), made from the official `odoo:<version>` images by its `scripts/odoo_apps.sh`; copy them from there when
they are refreshed. A tool that copies the checker takes the schema folder and the `odoo_apps` folder with it.

## Example

```yaml
schema: 1
slug: crm-plus
name:
  en: CRM Plus
  ar: إدارة العملاء بلس
summary:
  en: A sales pipeline with forecasts, follow-up reminders and Arabic reports.
  ar: مسار مبيعات مع توقعات وتذكيرات متابعة وتقارير عربية.
description:
  en: |
    ## What it adds

    - Forecasts per salesperson and team
    - Reminders for leads nobody followed up
  ar: |
    ## ما الذي يضيفه

    - توقعات لكل مندوب وفريق
author:
  name: Acme Integrators
  website: https://acme.example
  email: support@acme.example
logo: assets/logo.png
banner: assets/banner.png
screenshots:
  - assets/pipeline.png
  - assets/forecast.png
category: crm
tags: [crm, sales, arabic]
licence: LGPL-3
versions:
  "19.0": "19.0"
  "20.0": "20.0"
path: addons
modules: [crm_plus, crm_plus_reports]
depends:
  products: [arabic-reports]
  odoo: [crm, sale_management]
starter_data:
  - id: crm-demo
    path: starter-data/crm-demo.yaml
changelog: CHANGELOG.md
```

## Fields

| Field | Required | What it is |
| :--- | :---: | :--- |
| `schema` | yes | The version of this format: `1`. |
| `slug` | yes | The product's id: lower-case letters, digits and hyphens, at most 40. It never changes; the panel's product has this id. |
| `name` | yes | The name per language: `en` (required) and `ar`, at most 200 characters each. |
| `summary` | yes | One or two sentences for the product's card, per language, at most 200 characters each. |
| `description` | | The long description on the product's page, per language, in Markdown (raw HTML and images are not shown; links open outside the panel). |
| `author` | yes | `name` (the company), and optionally `website` (https only) and `email` (support). |
| `logo` | | A square image, PNG (at least 128 x 128) or SVG (no scripts, no outside links), path in the repository. |
| `banner` | | A wide image, PNG, JPEG or WebP, at least 1600 x 400. |
| `screenshots` | | Up to 12 images (PNG, JPEG or WebP) for the product's gallery. |
| `category` | | One of `accounting`, `sales`, `crm`, `inventory`, `manufacturing`, `point_of_sale`, `website`, `ecommerce`, `human_resources`, `project`, `services`, `marketing`, `productivity`, `localisation`, `reporting`, `integrations`, `technical`, `industry`, `other`. |
| `tags` | | Up to 12 short words (lower-case letters, digits, hyphens). |
| `licence` | | Such as `LGPL-3`, `OPL-1` or `Proprietary`. |
| `versions` | yes | Odoo version → the repository's branch of that version. Name each branch after its version (19.0 → 19.0): it is the recommended naming, and what the panel assumes when a version has no branch of its own (`PRODUCTS_BRANCH_PATTERN`). |
| `path` | | The folder that holds the modules; left out: the top of the repository. |
| `modules` | yes | The technical names of the modules the product installs (1 to 100). |
| `depends.products` | | Slugs of other products of the same company that must be on the branch too (the panel warns when they are not). |
| `depends.odoo` | | Odoo apps the modules need, such as `sale_management`. |
| `starter_data` | | Starter data templates the product offers: `id` and `path` of a file in the panel's template format (the fields of [Starter data](ADMIN_GUIDE.md#36-starter-data): `name`, `demo`, `language`, `company`, `modules`, `records`, `versions`). The panel adds each as the template `<slug>-<id>`. |
| `changelog` | | A Markdown file with the product's changes, shown on its page. |

Any other field is refused, so a typing mistake is found at once.

## The checks

Each version branch gets its own **Checked** status: **Passed**, **Warning** (shown, nothing is blocked) or
**Failed**. With `PRODUCTS_CHECKS_BLOCK_PRODUCTION` (on by default) a version that failed, or was never checked, cannot
be added to a production branch; on other branches the panel adds it and shows the warning.

| Check | Fails when | Warns when |
| :--- | :--- | :--- |
| `manifest` | the file is missing, is not YAML, or breaks the schema | the panel's product was defined by hand: there the file is not needed, and the checks below run on what was entered |
| `slug` | the manifest's slug is not the product's | |
| `versions` | the manifest does not list the version, or maps it to another branch | no version names the branch (command line without `--version`) |
| `logo`, `banner`, `screenshot n` | the file is missing, larger than 5 MB, of another kind, too small, or an SVG with scripts or outside links | there is no logo or banner, or the logo is not square |
| `modules` | a module is not in the branch (its folder with `__manifest__.py`, under `path`) | |
| `module_versions` | a module's own version does not start with the Odoo version (`19.0.`) | |
| `installable` | a module says `installable: False` | |
| `dependencies` | a module depends on a module that is in the branch but not in `modules`, or on one found nowhere: neither the product's modules, nor `depends.odoo`, nor a standard Odoo Community app of that version | the module it needs may come from a product of `depends.products`; there is no list of standard apps for the version |
| `product_dependencies` | another product it needs does not exist on the panel | the command line cannot tell (no panel) |
| `changelog`, `starter_data` | a file the manifest names is not in the branch | |
