# Odoo.sh and Sudoo.sh, in both directions

Odoo.sh is a product of Odoo S.A. Sudoo.sh is not affiliated with it. This page describes what the panel does, nothing
more. The panel never asks for an Odoo.sh login, token or key, and it makes no request to Odoo.sh.

## Moving from Odoo.sh

A project's **Settings** tab has the guided move. You download one backup file per branch from your own Odoo.sh and
upload it in the panel. The move runs development first, staging next and production last, and production is confirmed
by typing "production". An Enterprise check comes first, every import is followed by a health check, and a cut-over
checklist is ticked before the move ends. The steps for getting the file are on the card, in English and Arabic, with a
link to Odoo's own documentation. See [PANEL_API.md](PANEL_API.md) for the routes.

**Check my file** reads a branch's uploaded backup without importing it and lists the modules the database has
installed that the repository does not have. Production is imported only after you saw that list (and, with
`ODOOSH_MISSING_MODULES_POLICY=block`, only when nothing is missing).

**Starting from nothing.** `POST /projects/from-odoosh` makes the project from a repository and a list of branches with their stages (checked against the repository's own branches, at most one production) and plans the move at once. A branch with no instance yet can still receive its file: it is uploaded under the move and follows the branch to its instance when that is made. The client upload link still needs the branch's instance.

Running the move needs `projects.move` in the project (administrators, project admins and, by default, maintainers).
When the client holds the Odoo.sh account, a member makes an **upload link** for one branch and sends it: the client
uploads the backup without a panel account, once, before the link expires (7 days by default) or is revoked. The link
reads nothing of the project and starts no import; the member checks the file and attaches it to the branch. Nothing
here contacts Odoo.sh.

## Moving back to Odoo.sh

Nothing ties a project to Sudoo.sh. Your code stays in your own GitHub, and every backup the panel makes is an
Odoo-format zip (`dump.sql`, `filestore/` and `manifest.json`; see `src/sudoo/instances/backups.py`). To go back:

1. Open the project's **Backups** tab and make a fresh backup of the branch.
2. Download it with the **Download** button (`GET /api/v1/backups/<file>`, needs `backups.manage`). Do not unpack it.
3. In your own Odoo.sh, open the **Backups** tab of the matching branch and import the file with **Import Database**.
4. In your Odoo.sh project, point the branch at the same GitHub branch.

The same four steps are on the move card and at the foot of the project's Backups tab, in English and Arabic. Odoo.sh may
change its screens, so the panel says so and links to Odoo's documentation:
<https://www.odoo.com/documentation/20.0/administration/odoo_sh/getting_started/branches.html>.
