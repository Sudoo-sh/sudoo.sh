# Pulling a branch from Odoo.sh over SSH (optional)

Off by default (`ODOOSH_SSH_ENABLED`). The panel makes one key pair per project; the private key is kept encrypted and
never shown. A person adds the public key under their **own Odoo.sh profile** (not on GitHub), allows the panel's address
in Odoo.sh if Odoo.sh asks for it (the address is shown when `ODOOSH_SSH_PANEL_IP` is set), pastes each branch's SSH
address (`<build number>@<project>-<branch>-<build number>.dev.odoo.com`; it changes when the build is rebuilt) and runs
**Test connection**. The panel never asks for or stores an Odoo.sh login, token or password.

What runs on the build is a fixed list of ordinary commands, shown on the screen and never built from typed text:
`psql` to read the database name and Odoo's version, `pg_dump --no-owner`, and `tar` of the filestore, all streamed
over the SSH channel. Nothing is written to, installed on or left on the build, and the panel does not try to hide or
change anything there. The host key is pinned the first time and checked strictly afterwards; the connection uses
BatchMode, no agent and no forwarding. The pull is limited in size, time and rate by settings
(`ODOOSH_SSH_MAX_GB`, `ODOOSH_SSH_TIMEOUT_MINUTES`, `ODOOSH_SSH_MIN_SECONDS_BETWEEN_PULLS`), retries a dropped connection
a few times, and every connect, test and pull is in the audit log. A production pull needs an Odoo.sh Admin role. Odoo.sh's
own backup download stays available and needs no SSH.

The result is a backup zip with `dump.sql`, `filestore/` and a `manifest.json` (the version read from the build, or
"version not stated"), stored as an upload of an instance's imports, which Import database or the guided move takes like
any file. In the guided move, the step action `pull` starts the pull for a branch; the step shows `pulling`, then takes the upload and checks it, and a failed pull puts the step back to waiting with the reason. Pushing back over SSH is not built. Check your agreement with Odoo before using it. See
[PANEL_API.md](PANEL_API.md) for the routes and [CONFIGURATION.md](CONFIGURATION.md) for the settings.
