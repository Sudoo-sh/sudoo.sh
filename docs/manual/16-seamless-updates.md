# Workflow: Seamless updates

[العربية](16-seamless-updates.ar.md) · [All workflows](README.md)

**Goal:** put new code live without your users seeing a restart page.

**Who can do it:** anyone who can get code for an instance. Administrators choose the defaults in Settings; a project or branch can choose its own (build option **Apply code updates**).

## What a seamless update is
A usual code update restarts Odoo, and for a few seconds visitors see "Update in progress". A **seamless update** starts the new code beside the running one, checks it, and switches visitors over while the old code keeps serving. Nobody is signed out and nothing they type is lost. It applies to updates that need no module upgrade ("code only"): a change to Python methods, to static files (JavaScript, styles, pictures), tests, translations or documentation. A change to a manifest, a view, a data or security file, a migration script, or to the fields of a model needs an upgrade: in production and staging that upgrade is rehearsed first and then applied with a short hold ([Part 4](#part-4-updates-that-upgrade-modules)); in development Odoo restarts as before.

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

## Part 4: updates that upgrade modules
An update that needs a module upgrade cannot switch over without stopping Odoo: the database itself changes. In production and staging (the operator can change it: SEAMLESS_UPGRADE_MODE_*) it is applied with as little waiting as possible. The build shows these steps (Figure 2):

1. **Rehearsing**: the panel copies each database while your users keep working, removes from the copy what could reach the outside world (e-mail, scheduled actions, payments), and runs the upgrade on the copy with the new code. It measures how long that took. Your users see nothing. **If the rehearsal fails**, the build fails with **Why it failed** and nothing changes: fix the code and push again.
2. **Waiting for approval** (only when asked): an upgrade that took longer than 5 minutes on the copy (SEAMLESS_LONG_UPGRADE_MINUTES) waits for you in production. The instance shows **Ready to apply (~N min)** (Figure 3):
   - **Apply now** applies it at once. In production you confirm it first.
   - **Apply at** applies it at a time you choose. When the branch has deploy windows, the time must be inside one.
   Staging and development go on by themselves. Who applied it, and when, is in the audit log.
3. **Holding visitors**: the gateway holds new visits for up to 20 seconds (SEAMLESS_HOLD_SECONDS). If the upgrade ends within that time, visitors only notice a slower page. After that they see **Updating, back in about N minutes** (Figure 4), which opens Odoo by itself when it is back. Pages that were loading finish first.
4. **Upgrading**: Odoo stops, the panel takes a fast snapshot of the databases and files (SEAMLESS_FAST_SNAPSHOT), runs the upgrade on them with the new code, starts Odoo, and checks it like a seamless update.
5. **Done**: the hold ends and visitors reach the new version. The build shows how long they were held.

**If the upgrade fails on the real database:** the snapshot is put back, the previous code starts again, and the hold ends. The build fails with **Why it failed**. Your data is as it was before the update.

The Kubernetes engine (beta) restarts Odoo for upgrades as before, and the build says so.

## Part 5: choosing the upgrade mode
- **Settings, Backups and updates**: **Upgrades, production / staging / development**: **Rehearse, then hold** or **Restart**; **Long upgrades**: **Ask** or **Proceed** for each stage; the hold time, the long-upgrade minutes and the fast snapshot.
- **A project or a branch**: build options **Apply upgrades** and **Long upgrades**.

## Part 6: when the server is full
A seamless update runs a second copy of Odoo for a few minutes, so the server needs memory for it. Before the second copy starts, the panel checks there is room: the copy's expected memory (what the instance's Odoo uses now, or what its limits reserve before it was measured) must fit in the memory the server has free, beyond a headroom of 20% of its memory (SEAMLESS_MEMORY_HEADROOM_PERCENT) and beyond the copies other updates are starting. At most one seamless update runs at a time (SEAMLESS_MAX_PARALLEL). The second copy's memory is counted in the server's capacity figures while it runs.

When there is no room, the update waits in the **deploy queue** instead of starting:

1. The instance shows **Waiting for room on the server** (Figure 5) with its place in the queue and why it waits, for example "needs about 900 MB, 600 MB free". Your users keep working on the current version.
2. Production goes first, then staging, then development; within a stage, the first to arrive goes first. An update never overtakes one before it that waits for room.
3. Several pushes to the same branch while it waits become one update of the newest commit. The branch's **History** shows the commits in between as **Included in the later update**.
4. When the server has room, the update starts by itself.

What happens when the server stays full depends on the stage (the operator can change it: SEAMLESS_WHEN_FULL_*; a project or a branch: build option **When the server is full**):
- **Production waits.** It never falls back to a restart by itself.
- **Staging waits up to 60 minutes** (SEAMLESS_QUEUE_MAX_WAIT_MINUTES), then runs the usual update with a restart, which needs no second copy.
- **Development restarts at once.**

On the waiting update you can also (permission to update the instance):
- **Update now with a restart** (Figure 7): the usual update runs now, with a short restart, instead of waiting. In production you confirm it first. It is in the audit log.
- **Cancel**: the update leaves the queue. The next push, or **Get latest code**, asks again.

Administrators see every waiting update on the **Maintenance** page (Figure 6).

**Pushes that arrive together.** A push first waits a few seconds for more pushes (PUSH_SETTLE_SECONDS, 20), so several pushes become one update of the newest code. The branch's history shows **Waiting for more pushes**, and the build then says how many pushes it covers. **Get latest code** never waits.

**A push while the instance is busy.** A push that arrives while another job runs on the instance (a backup, a restart, an earlier update) also waits in the deploy queue and is applied when that job ends. Before, such a push was lost until the next one.

**Checked again when it starts.** When a waiting update starts, it checks the repository first, the same check a new push goes through (BUILD_PREFLIGHT), against the branch's newest commit, the one it deploys. If the repository cannot be read, the branch is gone or a submodule is not allowed, the update fails with the reason under **Why it failed** and nothing is deployed.

**Deploy windows.** A branch with deploy windows keeps waiting updates for its window too: an update that waited for room starts only inside a window (DEPLOY_WINDOWS_APPLY_TO; `production` keeps the other stages from waiting for their window again).

**Several servers.** Each server checks its own memory: an instance on another server is updated by that server's agent, which runs the same check and keeps its own queue. The Maintenance page lists the queue of the main server. (For the operator: a servers package can answer `memory_of(name)` with the memory of an instance's server; see `src/sudoo/instances/deploy_queue.py`.)

The Kubernetes engine (beta) restarts Odoo for every update, so its updates never wait for room.

## Screenshots
From the demo with invented sample data. Nothing shown is a real account.

![A seamless update in progress](../images/manual/seamless-1-stepper-en.png)

*Figure 1. A seamless update in progress, with its five steps. Shown in step 2.*

![An upgrade being rehearsed](../images/manual/seamless-2-stepper-en.png)

*Figure 2. An upgrade being rehearsed, with its steps. Shown in Part 4.*

![Ready to apply, with Apply now and Apply at](../images/manual/seamless-2-ready-en.png)

*Figure 3. A long upgrade waiting for approval. Shown in Part 4, step 2.*

![The Updating page visitors see](../images/manual/seamless-2-updating-en.png)

*Figure 4. What visitors see when the hold lasts longer than 20 seconds. Shown in Part 4, step 3.*

![An update waiting for room on the server](../images/manual/seamless-3-waiting-en.png)

*Figure 5. An update waiting for room on the server, with its place in the queue and the memory it needs. Shown in Part 6, step 1.*

![The deploy queue on the Maintenance page](../images/manual/seamless-3-queue-en.png)

*Figure 6. The deploy queue on the Maintenance page. Shown in Part 6.*

![Update now with a restart, with its confirmation](../images/manual/seamless-3-restart-en.png)

*Figure 7. Update now with a restart on a production instance. Shown in Part 6.*

## What you see when it worked
The build is green with **Seamless, no downtime**. The instance runs the new commit.

## Common problems
- "No seamless update: the update needs a module upgrade": expected for a change to views, data or fields when the upgrade mode is **Restart** (development by default). The restart is short; plan it like any update.
- "The upgrade ... failed at rehearsing the upgrade; nothing was changed": the upgrade does not work on a copy of your data. Read **Why it failed**, fix the module and push again.
- An open tab shows old screens after the update: the browser keeps the old JavaScript until the page is reloaded.
- "The gateway did not confirm the switch in time": the gateway service runs an earlier version. Update it (`docker compose up -d gateway`).

## Limits
- Two copies of Odoo run for a few minutes: the server needs memory for both, and an update waits in the deploy queue until it has it ([Part 6](#part-6-when-the-server-is-full)). A rehearsal also needs disk space for a copy of the database.
- An upgrade still stops Odoo while it runs on the real database: the hold hides short upgrades, and the rehearsal tells you how long a long one takes before you apply it.
- What users write between the rehearsal and the upgrade is kept: the upgrade runs on the real database, never on the copy.
- A change the panel misjudges as code only is caught by the column check before anyone is switched; a change of behaviour that needs no column (a new default, say) is not.
- On Odoo 15 and earlier, live updates use long polling instead of a WebSocket; a running poll finishes on the old code.
