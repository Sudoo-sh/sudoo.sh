# Workflow: Seamless updates

[العربية](16-seamless-updates.ar.md) · [All workflows](README.md)

**Goal:** put new code live without your users seeing a restart page.

**Who can do it:** anyone who can get code for an instance. Administrators choose the defaults in Settings; a project or branch can choose its own (build option **Apply code updates**).

## What a seamless update is
A usual code update restarts Odoo, and for a few seconds visitors see "Update in progress". A **seamless update** starts the new code beside the running one, checks it, and switches visitors over while the old code keeps serving. Nobody is signed out and nothing they type is lost. It applies to updates that need no module upgrade ("code only"): a change to Python methods, to static files (JavaScript, styles, pictures), tests, translations or documentation. A change to a manifest, a view, a data or security file, a migration script, or to the fields of a model needs an upgrade, and the update restarts Odoo as before.

It runs on the Docker engine. The Kubernetes engine (beta) restarts Odoo, and the build says so.

## Part 1: what happens
![The steps of a seamless update](../images/seamless-relay.svg)

1. Push your commits, or click **Get latest code**, as usual ([Updating Odoo and your code](06-updating-odoo-and-code.md)).
2. Watch the job in **Activity** or the branch's **History**. A seamless update shows five steps (Figure 1):
   - **Preparing new version**: the panel copies the new code beside the running code and starts a second Odoo from it. The second Odoo runs no scheduled actions. When the code's `requirements.txt` files changed, the panel installs the new Python libraries first; only the second Odoo uses them until **Finishing**.
   - **Checking**: the second Odoo must open the login page of every database, answer its version, accept a live connection (with workers), start without errors, and find every stored field's column in the database. Its style sheets and scripts are built once.
   - **Switching**: visitors go to the new code. Pages that are loading finish on the old code. Open tabs reconnect at once.
   - **Finishing**: the instance's own Odoo restarts on the new code (with its scheduled actions) while the second one serves, then takes the visitors back. The second Odoo is removed.
   - **Done**.
3. The build shows **No downtime** when it worked.

**If the new code does not start, fails a check, or its Python requirements cannot be installed:** nothing changes for your users. They stayed on the previous code the whole time. The build fails with **Why it failed** and the lines of the log that explain it. Fix the code and push again.

**When the update cannot be seamless,** the build says why, and the usual update runs (a restart). For example: the update needs a module upgrade; a new field has no column in the database yet; the branch runs its tests on each update; the instance was not running.

## Part 2: rolling the code back
For a day after a seamless update (the operator can change it: SEAMLESS_KEEP_PREVIOUS_HOURS), the previous code is kept. **Roll back the code** on the instance switches back to it, again without a restart page. An automatic update does not take the commit you rolled back from again; a newer push, or **Get latest code**, does.

## Part 3: choosing the mode
- **Settings, Backups and updates**: **Code-only updates, production / staging / development**: **Seamless** or **Restart**. Production and staging are seamless by default; development restarts.
- **A project or a branch**: build option **Apply code updates**: **Use the server's setting**, **Seamless** or **Restart**.
- The operator can also set how long the new code may take to start, how long running requests may take to finish, whether the column check runs, how changes are judged (SEAMLESS_UPGRADE_DETECTION) and whether a backup is taken first. See [Configuration](../CONFIGURATION.md).

## Screenshots
From the demo with invented sample data. Nothing shown is a real account.

![A seamless update in progress](../images/manual/seamless-1-stepper-en.png)

*Figure 1. A seamless update in progress, with its five steps. Shown in step 2.*

## What you see when it worked
The build is green with **Seamless, no downtime**. The instance runs the new commit.

## Common problems
- "No seamless update: the update needs a module upgrade": expected for a change to views, data or fields. The restart is short; plan it like any update.
- An open tab shows old screens after the update: the browser keeps the old JavaScript until the page is reloaded.
- "The gateway did not confirm the switch in time": the gateway service runs an earlier version. Update it (`docker compose up -d gateway`).

## Limits
- Two copies of Odoo run for a few minutes: the server needs memory for both.
- A change the panel misjudges as code only is caught by the column check before anyone is switched; a change of behaviour that needs no column (a new default, say) is not.
- On Odoo 15 and earlier, live updates use long polling instead of a WebSocket; a running poll finishes on the old code.
