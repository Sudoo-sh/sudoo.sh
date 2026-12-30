# User Manual

**Audience:** everyone who uses the Sudoo.sh panel in a browser: super admins, administrators, maintainers,
developers and viewers.
**Covers:** the first run, signing in, every page and button of the panel, roles, passwords, backups and restores,
settings, step by step.
**You need:** the panel's link and an account (or, on a new server, the setup code). Nothing has to be installed on
your computer.

---

## Contents

1. [First run and signing in](#1-first-run-and-signing-in)
2. [Projects](#2-projects)
3. [The Overview page](#3-the-overview-page)
4. [An instance's page](#4-an-instances-page)
5. [Creating an instance](#5-creating-an-instance)
6. [Keeping the code up to date](#6-keeping-the-code-up-to-date)
7. [Submodules](#7-submodules)
8. [GitHub access (private repositories)](#8-github-access-private-repositories)
9. [Accounts and roles](#9-accounts-and-roles)
10. [My account](#10-my-account)
11. [Backups and audit log](#11-backups-and-audit-log)
12. [Settings](#12-settings)
13. [Help pages and appearance](#13-help-pages-and-appearance)
14. [When something goes wrong](#14-when-something-goes-wrong)
15. [Questions and answers](#15-questions-and-answers)
16. [Client portal](#16-client-portal)
17. [Maintenance](#17-maintenance)
18. [Panel updates](#18-panel-updates)
19. [Selling and suggestions](#19-selling-and-suggestions)
20. [Recovery, ownership and mail checks](#20-recovery-ownership-and-mail-checks)

Words used in this manual:

| Word | Meaning |
| :--- | :--- |
| **Instance** | One Odoo with its own database and its own link. |
| **Panel** | This website, where instances are managed. |
| **Repository** | The GitHub project that holds the custom modules of an instance. |
| **Branch** | A line of work inside a repository, for example `main` or `19.0`. |
| **Link** | The public https address of an instance, for example `https://river-stone-apple.example.com`. |
| **Job** | One action on an instance (create, get latest code, restart...), with its steps and log. |

The panel only shows the pages and buttons your role may use ([section 9](#9-accounts-and-roles)). If something
described here is missing for you, your role does not include it.

---

## 1. First run and signing in

### The first run: Set up Sudoo.sh

A new server has no accounts. The first person to open the panel's link sees the **Set up Sudoo.sh** page and
creates the first account, which is a **Super admin**.

1. Ask the server administrator for the **setup code**. The installer prints it (it looks like `ABCD-EFGH-JKLM`);
   your administrator can show it again on the server
   ([Administrator guide](ADMIN_GUIDE.md#11-accounts-from-the-command-line)).
2. Open the panel's link. The setup page has eight steps, with **Back** and **Next**: **Welcome**, **Server**,
   **Address**, **E-mail** (optional), **GitHub** (optional), **Account** (optional), **Super admin** and **Done**.
   **Nothing is applied until you confirm in the Super admin step**; you can leave and come back, and your choices
   so far are kept. The engine that runs the instances is chosen by the installer and is shown in the Server step.
3. **Welcome**: enter the **Setup code** from the installer (it is filled in when you open the setup link), then read
   the summary of the [Sudoo.sh Licence Agreement](https://sudoo.sh/legal/license) (**Read the full agreement**
   shows the whole text; **Open the published version** opens it on sudoo.sh). Choose how you will use Sudoo.sh:

   | Choice | When |
   | :--- | :--- |
   | **Personal projects** | Non-commercial only. No work for a business, employer or client. |
   | **My company** | Running Odoo for your company and its group companies only. |
   | **Service provider** | Running, hosting, managing or maintaining Odoo for other companies. |

   Tick **I have read and accept the Sudoo.sh Licence Agreement**; for **My company** and **Service provider** also
   tick **I accept it on behalf of my company, and I am authorised to bind it**, then continue.
4. **Server**, **Address**, **E-mail**, **GitHub** and **Account**: check what the panel found on the server, choose
   how people reach it (direct, behind a proxy, or through a tunnel), and optionally set up e-mail, GitHub and the
   link to your Sudoo.sh account. Each can be skipped and changed later in Settings.
5. **Super admin**: fill in:

   | Field | What to enter |
   | :--- | :--- |
   | **First name**, **Last name** | Your name. |
   | **E-mail** | Required. You sign in with it, and it can later receive sign-in codes. |
   | **Phone** | Optional. |
   | **Password**, **Password again** | 12 to 128 characters that follow the [password rules](#password-rules). A few unrelated words make a strong one. |

6. Confirm. The account is created, your choices are applied, your acceptance of the licence agreement is recorded,
   and you are signed in. If you changed how the panel is reached, the **Done** step offers to restart the panel.

You do not choose a user name. The panel makes one from your e-mail address (`jane.doe@example.com` becomes
`jane.doe`; when it is taken, `jane.doe-2`, `-3` and so on). It is the account's internal key: it appears
in small monospace letters under your name, in the audit log and in the API. You can also sign in with it.

The setup code works once: after the first account exists, the page no longer appears. After 5 wrong codes within
15 minutes, the address you use is blocked for 15 minutes.

### Signing in

The sign-in page offers up to three ways in. Which of them work for your account is chosen by an administrator.
Beside the form, a short story shows how a change goes live (push to a branch, a test copy is built, review on
staging, live after a backup); pointing at it holds it, and a step can be clicked. The eye button in the password
field shows what you typed; the language and the theme are in the form's corner. It stands still when your device
asks for reduced motion, and on a phone it is a small strip under the form. When the panel has its company's own
name and logo (Selling settings), the page shows them instead of Sudoo.sh.

1. Open the panel's link.
2. Sign in one of these ways:
   * **Continue with GitHub** (shown when the panel offers it): GitHub asks you once to authorise the panel's app,
     then sends you back signed in. The first time, your account is linked to your GitHub account when an
     administrator typed your GitHub user name for it, when your e-mail address here is your verified primary
     address on GitHub, or when you are a member of a GitHub organisation the panel accepts.
   * **E-mail and password**: enter your **e-mail address** in the **E-mail** field and your **password**, then click
     **Sign in**. Your user name also works in this field, for example for an older account that has no e-mail
     address.
   * **Sign in with a passkey** (shown when the panel offers passkeys and your browser can use them): your browser
     asks for your fingerprint, your face or your device's PIN, and the passkey says which account it is. No e-mail
     address or password is typed, and no second step follows: the passkey counts as both. See
     [Passkeys](#passkeys).
   * **Send me a code** (shown when e-mail is set up): enter your e-mail address and click **Send me a code** instead
     of typing a password. If an account here signs in that way with this address, a 6-digit code arrives within a
     minute; type it to sign in. It works once, for 10 minutes. **Send a new code** becomes available after 60
     seconds.
3. If your account has a second factor, the **Enter your code** step follows:
   * **E-mail code**: a 6-digit code is sent to your e-mail address at once. **Send a new code** becomes available
     after 60 seconds.
   * **Authenticator app**: open the app and type the 6-digit code shown for Sudoo.sh.
   * **Passkey** (when your account has one; it is offered first): click **Use my passkey** and confirm on your device.
   * When your account has more than one main method, **Choose how to continue** shows your options. Select
     **Use another way** to return to the choices.
   * **Lost your phone?** (under the authenticator code) asks for one of your **recovery codes** instead
     ([section 10](#10-my-account)). Each code works once. **Use the app instead** goes back.
   * Type the code (it is checked as soon as the sixth digit is in) or click **Verify and sign in**. **Back**
     returns to the e-mail address and password.

### Before anything else opens

Three things can be asked of you right after signing in. Until they are done, no other page opens.

| Situation | What you do |
| :--- | :--- |
| Your account is new, or an administrator set a new password for you | **Choose your password**: enter the password you were given, then your own new password twice. An administrator who typed your password can leave this step out. |
| The server requires a second factor for your role, and you have none | **Set up a second factor**: an authenticator app, an e-mail code or, when the panel offers them, a passkey ([section 10](#10-my-account)). |
| You are a super admin, and nobody has accepted the licence agreement this version of the panel requires (a server set up before version 3.0, or a newer version of the agreement) | **Accept the licence agreement**: the same choices as at the first run. Until a super admin accepts, other super admins see this step too; administrators and everyone else carry on, and instances keep running and serving. |

By default super admins and administrators must use a second factor. A super admin can change this
(**Settings, Sign-in and security**).

### Good to know

* A wrong e-mail address and a wrong password give the same message: "Wrong e-mail address or password." The panel
  does not tell which of the two was wrong. **Send me a code** answers the same way whether or not an account uses
  the address.
* **My account, Ways to sign in** shows how your account may sign in. There you link your GitHub account
  (**Link GitHub**) or unlink it (**Unlink**, which asks for your password when you have one). After you sign in
  with GitHub, your role in each project may follow your permission on its GitHub repository: write gives
  Developer, maintain Maintainer, admin Admin, triage or read Tester. Removed from the repository, you no longer
  see the project.
* After **5 wrong passwords** for the same account from the same place, or 20 from the same place, signing in is
  blocked for **15 minutes**. Wait, or ask an administrator to set a new password for you.
* After each sign-in the panel e-mails you when, from which address and from which browser and system your account
  signed in, and how (password, authenticator app, e-mail code or recovery code). If it was not you, change your
  password at once and use **Sign out others** on **My account**. You can turn this e-mail off there, unless the
  administrator keeps it on for everyone.
* You are signed out after **60 minutes without activity**, and after **12 hours** in any case. A super admin can
  change both times on the Settings page.
* **Sign out** (your name at the bottom of the sidebar, or **My account**) ends the session at once, on the server
  too: a copy of the session taken before cannot be used afterwards. Use it on shared computers.
* On a server reached through a tunnel, the panel's address can change when the server restarts. If the address you
  saved stops working, ask the administrator for the new one
  ([when an address changes](concepts/PUBLIC_ADDRESSES.md#6-when-an-address-changes)).

### The right-click menu

A right click on a project, a branch, an instance, a backup, an account, a repository or a plugin opens the same actions
as its **...** menu or its buttons: what your role does not allow is not there, and what asks first still asks. Where the
row has a page or an address, **Open in new tab**, **Copy link** and **Copy address** come first.

With the keyboard, move to the row's link or button and press the Menu key or **Shift+F10**.

The browser's own menu stays on text fields, selected text, code, logs, the terminal, other links, pictures and the empty
parts of the page, and after a long press on a touch screen. Hold **Shift** while you right-click to get it anywhere. An
administrator can turn the panel's menu off (**Settings > General > Right-click menu**).

---

## 2. Projects

A **project** is one GitHub repository, as on Odoo.sh. Each branch of the repository can run as an instance, and
each branch has a **stage**: production, staging or development
([Stages](#stages-production-staging-and-development)). The panel is organised by project: **Overview** (the first
page) and **Projects** lead to them, and an instance is reached inside its project and branch. An old link or bookmark
to the former **All instances** list opens **Projects**.

Above the list, the tabs **All**, **Ready**, **Building** and **Needs attention** show how many projects each holds
under the current search and filters, and narrow the list when pressed. **Ready**: production runs and nothing needs
a person. **Building**: production is updating or the newest build is running. **Needs attention**: a failed update or
build, a stopped production, or changes made by hand. The counts use what the list already holds for you; backup,
certificate and disk problems are not counted there.

Every instance is in a project. Instances that existed before projects joined their repository's project by
themselves, with their names, stages, links and backups unchanged. Plain Odoo (an instance without a repository) lives
in a **plain project**: a project with a name and an Odoo version and no repository, marked **Plain Odoo** in the
lists. When you create plain Odoo (**New instance**, **Plain Odoo**), pick one of the plain projects or name a new
one. Give a plain instance a repository (**Connect a repository** on its page) and it moves to that repository's
project.

### The Projects page

**Grid** shows one card per project, made to be scanned: its banner and icon, its name with a **health dot** and
your **star**, the state of its production (**Live**, **Updating**, **Failed**, **Paused**, **Switched off** or **No
production**) and its repository (or, for a Workspace project the store made, the customer's company). Under them, the
facts: the production address (click it to open the production Odoo), the last deploy (the commit's message, its short
hash, when and by whom), how many branches it has, how many of its instances are running, and its Odoo version. Then
its **tags**, the **people** who have access (their initials, at most four and **+N** for the others; panel
administrators are not counted), and the **quick actions**: **Open Odoo**, **Deploy** (the production instance gets
the newest code of its branch, after you confirm), **Logs** and **Settings**. You only see the actions your role
allows; the panel checks again. On a phone the cards are one column and the actions show their icons only. **List**
shows the same main facts as one row per project; click a column's name to sort by it. The page remembers your choice
in this browser. Click a card or a row to open the project.

* **Health dot.** Green: production is running and its checks found nothing. Amber: production is paused, switched
  off, being updated, changed by hand, its branch was deleted on GitHub, it ends its lifetime within 7 days, or another
  instance of the project needs attention. Red: its last update or deploy failed, it cannot be reached, or its link
  reports an error. Grey ring: no production yet. Hover over the dot, or move to it with `Tab`, to read why.
* **Star (pin).** Click the star on a card or row to pin the project; pinned projects come first on Projects and on the
  Overview, for you only. Click again to unpin.
* **Tags.** Administrators group projects with short tags (the tags button on a card). Everyone who sees a project sees
  its tags, can search by them and can filter the list with **Tag**.

**Search** (press `/` to go to it, `Esc` to clear it) finds projects as you type by their name, repository, branches,
addresses, company, Odoo version or tags, in any case and ignoring accents, Arabic diacritics and the tatweel; what
matched is highlighted. The search is kept in the page's address, so you can share it. Next to it: **Status**, **Odoo
version**, **Tag**, and the order (**Last deploy**, the default; **Name**; **Needs attention first**, failed
productions first). The command palette (header **Search**, `Ctrl K`, or `⌘ K`) finds projects by the same things. When nothing matches, the page
says so with a button that clears the search and the filters; with no project at all, it offers **Create the first
project** (roles that may create projects) and **How projects work**.

**Recently deleted.** Instances stopped at the end of their lifetime (waiting for deletion) and those deleted lately are
not shown on the Overview, on Projects or in a project's branches. When there are any, **Recently deleted (N)** above
the projects opens their page: the stopped ones, each with **Extend** to bring it back, then the deleted ones (project
and branch, who deleted it or that its lifetime ended, and when; kept `DELETED_HISTORY_DAYS` days, 90 by default).

**Icon and banner.** A project's **Settings** tab has its icon and banner. Hover over either one, or move to it with
`Tab`, to see the size to make it and the picture's own size: the icon 512 x 512 px, square, PNG, WebP, JPG or SVG, up
to 256 KB; the banner 1600 x 400 px (4:1), at least 1200 x 300, PNG, WebP or JPG, up to 1 MB. **Upload** (or
**Replace**) opens a window with a tab for each: drag a picture into it, paste one (`Ctrl V`) or choose a file, then
drag the picture to choose the part that is kept and zoom with the slider or the mouse wheel (with the keyboard: the
arrow keys and `+` / `-`). A small copy of the project's card shows how it will look. The browser resizes the picture
and saves it as WebP, so a big photo is fine; the window says when a file is of the wrong type, too big to read or too
small, and shows the upload's progress. **Use the drawn one** goes back to the initials and the soft banner. `Esc`
closes the window. Without the right to change them (`projects.branding`), you see the pictures and the size hint
only.

**Project names.** A project has a name people read everywhere in the panel ("Daet Kall"), with its repository
("acme/daet-kall") shown smaller under it. The name is unique in the panel: two projects cannot both be called "Daet
Kall", whatever the capitals, extra spaces or width of the letters ("daet  KALL" and the full-width "Ｄａｅｔ Ｋａｌｌ" are
the same name). The field says so while you type, and the panel checks again when you save. Change it in the project's
**Settings** tab (roles that may manage the project).

### Creating a project

**New project** (roles that may create projects: maintainers and up):

1. **Repository.** Either **Link a repository** that exists on GitHub (choose one of the
   [connected repositories](#choosing-a-repository), or paste its address), or **Create a new repository**: the panel creates a new, totally empty repository
   (private unless you switch it off, no README, no branch) in an organisation the GitHub App is installed on.
   Creating needs the app's **Administration: write** permission; when it is missing, the page says what to do on
   GitHub (an owner of the organisation accepts the change), then **Check again**. A personal account cannot get
   repositories from an app: create an empty one on GitHub and link it.
2. **Odoo.** The project's name (filled in from the repository's name in words, "daet-kall" becomes "Daet Kall";
   change it if you like; it must not be another project's name), and the Odoo version and edition its new instances
   get. A branch can choose
   another Odoo version when you create its instance.
3. **Create project.** A linked repository's branches are listed at once; a new repository has none until you push
   the first branch.

### An ERPNext project with a repository

An ERPNext project can have a repository too: your own Frappe app, one app at the root of one repository.

* **A new one:** **New project**, then **ERPNext**. Choose the repository; the page shows the app it found and the versions
  it works with. Choose the version, and a release of Frappe, ERPNext and any other app.
* **One that exists:** **Connect a repository** on its **Instances** tab. Instances that run your app from a branch of that
  repository already become that branch's. They keep running with the same address. The others stay in the project, listed apart.

Its page then has **Branches** and **Builds** like an Odoo project's, described below. What differs:

* **Create instance** builds your app from the branch, with the project's version and apps. A **staging** instance starts from
  a safe copy of production's data and gets the branch's code of your app; the other apps are at production's releases.
* **A push does not update an instance yet.** Press **Get latest code** after it. A backup is made first, the data
  is migrated when the new code needs that, and the old code comes back when something fails.
* Tests, module lists, submodules, pull request previews and the Odoo.sh tools are not there.

A private repository needs the GitHub App or a deploy key first, as for Odoo. The version and the apps are what **new**
instances get; change them in the project's **Settings**, **Version and apps**.

### A project's page

A project without a repository (plain Odoo, or ERPNext made from releases) has no branches and no builds. Its first tab is **Instances**: each
one's stage, version, state and address, **Open**, and **New instance** for this project.

**Branches** is the project's workspace. On the left, every branch of the repository (read from GitHub at most every
30 seconds; the refresh button next to **Search branches** reads them now), grouped under **Production**, **Staging**
and **Development**. Each row shows the branch's name, its Odoo version (its instance's, else the branch's own, else
the project's) and a mark for its instance, each with its own shape and colour: a green disc running, a blue
half-filled ring being created, starting or building, two amber bars paused (it starts when opened), a grey ring
switched off or stopped, a crossed grey ring switched off and waiting for deletion, a small grey disc being checked, a
red triangle when its last build failed or it cannot be reached, and a dash when the branch has no instance yet (a
push to such a branch builds nothing until an instance is created). Hover a mark for its name, or open **What the dots
mean** under the list. **Search branches** narrows the list by name. On a phone the list folds into a button at the top that names the chosen branch.

Choose a branch (in the list, or after dragging one) and it opens at `/projects/<project>/branches/<branch>`. The
chosen branch is part of the project's header, under the project's details: its name in a pill with a button that
copies it, its stage and tags (**default** for the repository's default branch, the lock, **deleted on GitHub** when
it is gone) and its menu (**…**); its commands are on the header's right, under **Open on GitHub**. When you choose
another branch, its name, tags and command fade in where the previous ones were, and nothing else on the page moves.
On a phone the header shows the branch's name, then its tags, then its commands across the whole width. On the right
of the list come the branch's instance (its name, status and actions), then its **History** followed by its
instance's tabs (Overview, Activity, Code, Logs, Backups and the others, as on the instance's own page). A branch with
several instances has a list next to its name to choose the instance; a branch without one has **Create instance**
next to its menu and shows its latest commit and its history when it has one. While
an instance of the branch is being created (by you, or by the panel for a new branch), the branch shows its progress
instead, and a second one cannot be created by mistake. Its
settings appear once it has an instance: they describe how the running branch builds. The page opens on the
production branch, else the first branch.

**Commands.** On the right of the project's header, one tab per task and the command for this branch under it, with
a button that copies it (**Example:** marks a command to adapt), and a line under it saying what the command does
(point at it to read it whole when it is cut short). **Clone** downloads the branch with its submodules.
**Fork** makes a new branch from this one: type its name and the command follows. **Merge** merges another branch
into this one (production by default, staging for a production branch; choose another in the list). **SSH** opens a
shell in the instance's Odoo through SSH to the server, and **SQL** opens its database in psql (both need
the right to open a shell or to see the instance's credentials; **Open the web shell** goes to its **Shell** tab).
**Submodule** shows how to add a repository of modules, with **Add submodule** for those who may update the
instance. **Delete** shows how to delete the branch on GitHub and has **Delete instance** for those who may delete
it. The tab you chose stays chosen while the browser tab is open.

**History** (the branch's first tab) lists, newest first and grouped by day, every build of the branch, as on Odoo.sh:
one card per commit an instance was built from, with the author, when, what started it (a new instance, a push,
**Get latest code**, a rebuild from production) and how long it took, the commit's subject and short hash (press it to
copy the whole hash; the arrow opens the commit on GitHub), and its status: **Passed**, **Warning** (Odoo's log
had warnings or errors while loading the modules; **Show the messages** lists them), **Failed** (with **Why it
failed**, below) or **Building**. Press a build's card (or its subject) to open its commit on GitHub in a new tab;
pointing at the card underlines the subject and shows the external-link mark. The buttons on the card do only what
they say (copy the hash, **Open Odoo**, **View steps**). A repository that is not on GitHub has no commit link. Each instance has one live build, its newest successful one, with **Open Odoo** (its arrow offers
**Connect as…** and **Access details**, to those who may see the credentials); older builds are marked **Replaced**. For staging and development, the live build says
when the instance will be deleted. Stage changes (**Stage change: Development › Staging**, with what the new stage
does) and restores appear in the same timeline. **View steps** opens the build's job; the panel keeps the last 300 jobs,
so an older one says **Job no longer kept**. **Show older** reads further back; the panel keeps the last builds of each
branch (**Builds kept per branch**, 200 by default, in **Settings**, **Instances**, **Projects**).

**Why it failed.** A failed build (and a failed job, in the instance's **Activity** tab) shows the step that failed,
the reason in plain words and **Error details**: only the lines that explain the failure, never the whole technical
log. These are, depending on what broke, the Odoo error and the end of its traceback while installing or upgrading
modules, the git message (a submodule's repository not found, a missing access right), the failing tests with their
messages, or the Python package that could not be installed. Server paths, addresses and secrets are removed; the copy
button copies the lines. Below them, **Last lines of the step** (folded away; press it to open) shows the last lines
the step wrote before it stopped, 40 by default (**Lines kept with a failure** in **Settings**). They are kept with the
job and the build, so they are still there after the panel restarts or is upgraded, with server paths, addresses,
passwords, tokens and `Authorization` headers hidden. Only people who may read the branch's logs see the error details
and these lines; everyone else sees the step and the reason. When the panel does not recognise the error, the reason
is its last error line, for example "The download from GitHub stopped: fatal: ...". Known git problems get their own
cause and next step: the branch was not found on GitHub (or was created a moment ago), the server could not reach
GitHub, the connection timed out, GitHub refused for now (too many requests, or a problem on GitHub's side), GitHub
refused access to the repository, and the repository or branch has no commit yet. An instance created by itself for a
new branch waits for a branch GitHub does not show yet and tries again (3 tries over about a minute by default), then
says the branch was not available yet. When the panel
cannot read a repository (a new private submodule, or the main repository), the fix is right there for those who
manage the project: each repository with **Access OK** or **No access**, and **Connect it** for one that cannot be read
([Connect a repository](#connect-a-repository)). **Check again** reads the access again; once
every repository can be read, **Retry the update** runs the update again. The **Builds** tab shows the step and the
reason on each failed build; pressing the reason opens the branch's history.

**Suggested fix.** When a build failed for a known reason with one certain repair, its **Why it failed** also shows
the change that fixes it: a module missing from a manifest's dependencies, a manifest version of another Odoo series,
a data file the manifest lists that does not exist, a bare `&` in an XML file, or a Python library missing from
`requirements.txt`. You see the diff and **Copy the patch** (apply it with `git apply`). When your administrator
allows it and the GitHub App may, **Open a pull request with this fix** proposes it on GitHub from a branch of the
panel's own; the panel never changes your branch by itself, so you review and merge it there.
**Deploy windows.** A project, a stage or a branch can say when pushes are applied (for example every day
22:00-23:59), and freeze deploys between two dates with a reason. A push outside the window waits: the branch's
**Branch settings** tab shows "Waiting for the deploy window", when it opens and the commits waiting, and the newest
code is applied when the window opens (backup first, put back if it fails). **Apply at…** schedules an update at a
time you choose; **Apply now** applies it at once (while the window is closed only people with the right
`deploys.force` can, with a reason). See [Deploy windows](ADMIN_GUIDE.md#deploy-windows).

**E-mail to the person who pushed.** When a build started by a push fails, the person who pushed receives an e-mail
with the project, the branch, the commit, what failed, the error details and what to do (for a repository the panel
cannot read: the same two ways, with a link to the branch). It is sent once per branch and commit, never to a GitHub
noreply address; the build then says whether it was sent. Those who manage the project turn it off with **E-mail the
pusher when a deployment fails** in the project's **Settings**.

**Changing a stage by dragging.** Drag a branch from one group onto another (with a mouse, or a long press on a touch
screen). The groups it can go to are outlined while you drag, the one under it is filled. Dropping it asks for the
same confirmation as **Move to** below; **Cancel** leaves it where it was. With the keyboard, move to a branch, press
Space to pick it up, the up and down arrows to choose the stage, Space to drop it, Escape to put it back. Only those
who may change the branch's stage can drag it (the project's access and the branch's lock apply).

**New branches.** The **+** next to **Staging** and **Development** explains how to add a branch: branches are created
on GitHub, by pushing one. Choose the branch to start from and a name, and copy the command
(`git checkout -b <new> origin/<from> && git push -u origin <new>`). The new branch appears in **Development** when the
branches are read again; drag it to **Staging** to make it a staging branch.

**Merging one branch into another.** Drop a branch onto another branch (or choose **Merge into…** in its menu, or
**Review the merge** on the **Merge** tab of its commands) to open the merge review. It only reads: how many commits it
brings and how many the target has that it lacks, the changed files and Odoo modules, whether it merges cleanly (or the
files in conflict), the target's latest build and, for a production target, the checklist before production. Then
press **Open a pull request on GitHub**: GitHub opens a new pull request, filled in, and you merge it there with your
own rights. The git commands are under it. Where the administrator allows it, the review also has **Open a pull
request** (the panel opens it for you) and **Merge** (the panel merges the reviewed commit; never into production
unless the administrator allows that too, and then only after "Confirm it's you"). The target builds as on any push.

**Forking a branch.** **Fork…** in a branch's menu (or **Fork** on its commands' **Fork** tab) opens the New branch
dialog with a suggested name (`<branch>-fork`): **Create branch** makes it on GitHub as a development branch, with its
instance when the project starts one for new branches.

**Use this branch for production.** When you move a branch into production, the dialog shows two ways side by side:
**Move this branch's own instance** (its instances become production) and **Use this branch for production**: the
production instance keeps its database, its files and its address and takes this branch's code. It shows the
maintenance page, takes a backup (if that fails, Odoo starts again and nothing changes), upgrades the modules that
changed, starts Odoo, and only then makes the branch the production branch. If anything fails, the earlier code comes
back, and the backup too when the database changed: a database change is undone only by that backup, which loses what
was written in between. You type the project's name, confirm, and confirm it's you. Afterwards, make the branch the
default branch on GitHub too (the dialog lists the steps); the panel does not change it.

The menu (**…**) next to the branch's name has its actions:

| Action | What it does | Who |
| :--- | :--- | :--- |
| **Create instance** | A new instance of the branch, in the branch's stage, with the branch's Odoo version and the project's edition. **Odoo version** starts on the branch's own version, else the project's; choose another and the branch keeps it, so its later instances (made by hand, for new commits or for pull requests) get it too. **Name** is filled in with the name the panel would give (repository and branch); type another, or clear it with the **x**. Development: a fresh database, with Odoo's demo data unless you switch it off. Staging: a neutralised copy of the project's production instance (below); when you choose an Odoo version of another series than production's, production's data cannot go into it, a warning says so and the staging instance starts with an empty database. Production: a fresh database without demo data. **Install the repository's modules** (on by default) installs what the project's **Modules to install in new instances** says for a development branch (the repository's modules otherwise); **Odoo apps to install** adds Odoo's apps and other modules as on **New instance** ([section 5](#5-creating-an-instance)). | instances.create (staging also instances.restore) |
| **Logs**, **Backups** | Opens the instance's Odoo log, or its backups (with how many there are). | everyone (Logs: instances.logs) |
| **Move to** a stage | Changes the branch's stage and moves its instances with it, like dragging it. Making a branch production asks you to confirm what changes: its instances never pause, never expire, are backed up every day and get new code only through a backup and an automatic rollback. A project has one production branch unless the administrator allows more. Leaving production asks for a confirmation too. | maintainers and up |
| **Rebuild from production** | Staging only: replaces its database and files with a new neutralised copy of production, then takes the branch's latest code. Everything done in staging since its last rebuild is lost. | instances.restore |
| **Compare** | What the branch brings compared with another one (production's branch first): commits ahead and behind, the commits, how many files changed, the Odoo modules added, removed and with a new version (from each module's manifest), the migration scripts those versions run, and **Open on GitHub**. Swap the two branches with the arrows. | everyone |
| **Promotion check** | Staging only: the pre-promotion checklist (below), to read before merging the branch into production on GitHub. | everyone |
| **Delete instance** | Deletes the instance after a backup (a production instance asks you to type `production` too). The branch stays. | instances.delete |
| **Lock**, **Change the lock**, **Unlock** | Closes the branch to everyone but the people and teams the lock allows ([locked branches](#project-access-and-locked-branches)). | administrators |

**The pre-promotion checklist.** Moving a branch into production (by dragging it or with **Move to**) shows a
checklist first, each line green, amber or red with the reason: the branch's latest build and its tests;
production's newest backup (**Back up now** when it is older than the administrator's limit, 24 hours by default);
the modules that change between production and the branch; the migration scripts that will run; whether both run
the same Odoo version; locks; and the room left in the project, the plan and the server. Red lines stop the move.
If you manage the project and know why a line is red, tick **Promote anyway**: the move is made and the audit log
records it. **Compare with production** opens the full comparison. See
[Promoting to production](ADMIN_GUIDE.md#promoting-to-production).

What you may do in a branch also depends on the project's access: a branch hidden from you is not listed, and a
**Locked** tag marks a locked branch (its menu then offers only what the lock lets you do). **Restricted** marks a
branch seen only by its own grants.

For those who manage backups, the branch's menu shows how many backups its instance has (**3 backups**); the link
opens the instance's **Backups** tab.

**Builds** (the project's tab) shows every branch at once, under **Production**, **Staging** and **Development**: the
branch's name and status dot, **GitHub** (the branch on GitHub) and, for a staging branch you may rebuild,
**Rebuild**, then its last four builds side by side (scroll sideways for more): the commit's subject, its author and
short hash, its age and duration, a coloured band for its status (green passed, amber warning, red failed, grey
replaced, moving stripes while building), and **Open Odoo** on the live build. Press a build to open its commit on
GitHub in a new tab (for a repository that is not on GitHub, the branch's history); its short hash copies the whole
hash, and the reason on a failed build opens the branch's history. **Search
branches** narrows the rows by branch name, commit hash or commit message (over the builds the panel keeps). Two lists
narrow the rows by **stage** and by **result** (succeeded, failed or running). On a build with warnings or a failed
test, **Errors and warnings** opens a short summary of them; the full log stays on the branch's history.

**Backups** (administrators and super admins: those who manage backups) lists the backups of all the project's
branches, one card per branch with its stage, the newest backups first. Each backup has **Download**, **Restore**
(puts it back into the instance it was taken from, after a confirmation, as on the instance's page) and **Delete**.
The project's access applies: a branch hidden from you is not listed, and in a locked branch only what the lock lets
you do is offered. The **Backups** page in the sidebar has the backups of every project and instance.

When the server runs as many instances as it takes comfortably, a warning above the branches says so: many branches
running at once slow every instance down. Development instances pause when nobody uses them.

**Staging from production.** A staging instance runs on a copy of production's data that cannot reach the outside
world: no e-mail goes out (the **Mail** tab shows what it would have sent), scheduled actions are off, payment
providers and other services are in test mode or off, it has its own database identity and its own link, and its
administrator has the instance's own password (on its **Access** tab). By default a push to a staging branch
rebuilds it from a new copy of production. Creating or rebuilding a staging instance by hand needs the right to
restore production's instance too, so a production branch restricted to some people keeps its data from the others;
a push rebuilds staging only when everyone who may open the staging instance (its password, shell, backups or caught
e-mail) may also do so in production, and otherwise just brings the new code.

**What happens on GitHub by itself** (each project can change it on its **Settings** tab):

* **A new branch** gets a development instance, up to a few per project (3 by default). Beyond that, or when the
  project does not do it, use **Create instance**.
* **A push** does what the branch's **Behaviour upon new commits** says (below): by default it updates a development
  instance in place, and a staging instance is rebuilt from production first (or only takes the code, if the project
  says so).
* **A deleted branch:** its development instance is backed up and switched off by default (it can be started again,
  and its lifetime still ends it); the project can keep it or delete it instead. Staging is switched off at most and
  production is never touched.

**Build options and tests**, as on Odoo.sh. The project's **Settings** give every branch its defaults
(**Development branches defaults**), and each branch can change them for itself on its **Branch settings** tab, the
last of the branch's tabs (maintainers and up). The tab first shows the Odoo version the branch's instance runs;
moving a running instance to another version is an upgrade, on the instance's **Upgrade** tab
([Upgrading to a newer Odoo version](#upgrading-to-a-newer-odoo-version)). A branch without an instance has no
settings to show. Clear **Use the project's defaults** to give a branch new build
options of its own; next to each value a quiet label says where it comes from (**This branch**, **Project default**
or **Panel setting**), and the reset button goes back to the default. Production has no options: it always takes new
commits through the safe update.

* **Behaviour upon new commits:** **Update** (the new code in the same database, the changed modules upgraded),
  **New build** (development: a new database built from scratch, the old data is gone; staging: a new copy of
  production) or **Do nothing** (the commit is only listed in the branch's history, as **Commit received**, until
  you click **Get latest code**).
* **Python requirements:** **Install requirements.txt on each build** (on unless an administrator changed it): the
  Python libraries of the code's `requirements.txt` files (the repository's root, each module and submodules) are
  installed for the branch's instance before Odoo starts. If pip fails, the build fails with pip's lines under
  **Why it failed** and the running instance keeps what it had
  ([Python requirements](ADMIN_GUIDE.md#python-requirements)).
* **Modules to install in new instances** (development databases): **the repository's modules**, **all modules**
  (every module Odoo has, with the repository's; no tests), **a list** of module names, or **base installation only**
  (no extra modules are installed automatically). The instances the panel
  creates by itself (for a new branch, for a pull request's preview) get these modules, and so does an instance you
  create by hand with **Install the repository's modules** on.
* **Test suite:** **off**, **the repository's modules** (the tests of its installed modules) or **custom tags**
  (Odoo's `--test-tags`, such as `/sale_custom,-slow`). Tests run before the instance opens; a failed test marks the
  build **failed** ("At least one test failed when loading the modules (module_x)") with the failing lines, and the
  instance still opens. Each build in the history says how its tests went: **Tests: 132 passed**, or how many failed
  and in which module. Staging runs them on a throw-away copy of its database, only when the project turns
  **Tests on staging** on.
* **Demo data** for new development databases.

**Code checks** run after every build, in the background: formatting, lint, Odoo module checks, front-end, Odoo
tests on a fresh database and security basics. The branch list shows a badge for the newest build (**Checks
passed**, **Checks: 2 warnings**, **Checks running**), and **Checks** on a build's card lists each check with its
result (**Passed**, **Warning**, **Timed out**, **Not run**, **Unavailable**), its time, a short summary and the full
output (for those who may read the branch's logs). They only report: a warning never stops the build or a
deployment. The project's **Settings** tab has a **Checks** card where the project's admins switch each check for the
whole project and for each stage, and add the project's own checks (a name, a command and minutes); a check the
server requires shows a lock and cannot be switched off. See the [Admin guide](ADMIN_GUIDE.md#38-code-checks).

When the GitHub App may write commit statuses, each build's result also shows next to its commit on GitHub (and in
pull requests) as `sudoo/development`, `sudoo/staging` or `sudoo/production`; **Details** opens the branch's history
here. The project's **Commit statuses** switches it off.

**Production address** (in the project's **Settings**, under its name). Renaming a project keeps production's address.
Where the panel can choose instance names (a named Cloudflare Tunnel), you can change it here: type the new name
(one name of lower-case letters, digits and dashes) and press **Check**. The panel checks the name, its DNS, that it
reaches production on this server, and its certificate, before anything is saved. The risks are listed (people are
signed out; links holding the old address work only while it redirects), and the old address redirects to the new
one for 30 days unless the administrator chose otherwise. **Change the address** asks you to confirm and to confirm
it's you, then tells Odoo its new address (`web.base.url`). With another kind of address the card says it cannot be
chosen.

**Settings** (the project's tab, maintainers and up): the name, the Odoo version and edition of new instances, what
happens with new, pushed and deleted branches, the build options above, the lifetimes of new development and staging
instances, and
**Delete the project** (only without instances, unless an administrator switched on deleting a project with its instances; the repository on GitHub stays). With that switched on, administrators can delete a project and all its instances at once: the dialog lists each instance (production marked), says that each one is backed up first, asks for the project's name (and `production` when it has production instances) and for **Confirm it's you**; without a second factor you also type a code sent to your e-mail. The instances are deleted one by one; if one cannot be deleted, the deletion stops and the project stays, and the job says which instance failed and why ([Admin guide](ADMIN_GUIDE.md#deleting-a-project-with-its-instances)). A value you do not set follows the
panel's setting (**Settings**, **Instances**, **Projects**); the reset button next to it goes back to it.

**Scheduled refresh from production** (in **Settings**): staging can be rebuilt from a new copy of production by
itself, **Daily** or **Weekly** (choose the day), at a time in the panel's time zone, for every staging branch or the
ones you tick. It does what **Rebuild from production** does, so whatever was done in staging since is lost. A
branch that is locked, busy or cannot be rebuilt is skipped, and its history says why; each refresh appears in the
branch's history. **Refresh now** runs it at once. The card shows the last and the next run. A notification channel
with the event **Staging refreshed from production** is told each time ([Status and notifications](#status-and-notifications)).

**Pull-request previews** (in **Settings**, off by default): each open pull request on GitHub gets a development
instance of its branch, and the panel writes one comment on the pull request with the preview's link, updated after
each build. When the pull request is closed or merged, the preview is deleted (without a backup). A branch that
already had an instance keeps it, and that instance is the preview. **Previews at most** limits how many a project
has at once (3 by default). **Previews of forks** stays off unless you trust the people who send pull requests from
forks: their code would run on your server. The card lists the pull requests with their previews and status. See
[Pull-request previews](ADMIN_GUIDE.md#pull-request-previews).

**Access** (the project's tab, administrators): who sees the project and at which level, per project and per branch,
and its locked branches: see [Project access and locked branches](#project-access-and-locked-branches).

### Project resources

A project's **Settings** tab has a **Resources** section, as Odoo.sh's workers and database size: one card per
stage (production, staging, development) with the values its instances get.

* **Workers** and **Cron workers**: steppers. 0 workers is Odoo's threaded mode (one process). About one worker for
  six people using Odoo at the same time. With workers, Odoo's memory and cores are computed from them when you
  do not set them (for example 2.4 GB and 2 cores). Set **Cron workers** to **Off** to stop scheduled actions,
  including mail and recurring invoices.
* **HTTP timeout** and **Scheduled actions timeout**: the seconds one request, or one scheduled action, may run.
* **More limits**: processor time per request, memory per worker, the memory and cores of Odoo and of its
  database server, the database connections, and requests before an Odoo worker restarts.
* Under each field: where an empty field's value comes from (the stage's default) and the most you may set (the
  administrator's maximum). The arrow next to a value you set brings back the default.
* The line at the bottom says how much memory the server reserves for all its instances, and how much after your
  change, while you type. A change the server cannot hold is refused before it is applied.
* **Apply** restarts the instances of that stage with the new values. Production asks first, is backed up, and gets
  its previous values back if Odoo does not answer with the new ones.

The **Storage** card lists the database and files of every instance of the project against its quota, production's
database size first.

A branch can differ from its project: on its **Branch settings** tab, **Resources of this branch**, click
**Override for this branch** and set only what differs; **Follow the project** removes the branch's own values.
Changing resources needs the **Project resources** permission (administrators by default).


### Status and notifications

**Status** (the project's tab, everyone who sees the project): whether production is up, as Odoo.sh's status page.

* The banner at the top says **All systems operational**, **Degraded** (something is slow or late, or a backup is
  missing) or **Down** (a production instance does not answer).
* One card per production instance, its backups (and off-site copies), and the server: its state now, its uptime over
  the past day, week and month, a bar per day for 30 days (hover or focus a bar for that day's uptime), and, for the
  instance, its response time per day.
* An uptime figure needs enough history behind it. When an administrator sets `STATUS_MIN_COVERAGE_PERCENT`, a
  window the recorded checks cover less than that shows "collecting history" and its coverage instead of a figure.
  The top of the tab says how often production is checked and that the page refreshes every 30 seconds.
* **Incidents**: each time something was not up, when it started, how long it lasted and what was seen.
* **Public status page** (maintainers and up): a read-only link you can give to your customers. It shows only names,
  states and uptime. **New link** makes the old one stop working.

**Personal data in copies.** On a project's **Settings** tab, **Personal data in copies** chooses whether the
copies of production made for staging and development get fake names, e-mails, phones, addresses, bank accounts,
VAT numbers and notes (the same fake for the same person everywhere), and lets those who manage the project add
their own models and fields. The copy is masked before anyone can open it; the instance's **Overview** then says
what was masked.

**Health score.** Each project has a score from 0 to 100 with a colour, on its card (the **Projects** page and the
**Overview**) and at the top of its **Status** tab. The tab also lists the three things to fix first, each with a
button to where you fix it (take a backup, rebuild staging from production, fix the latest build, look at the
logs...), the score of each production branch with what it is made of, and the score over time. What counts, and
how much, is set by your administrator.

**Notifications** (the project's tab, maintainers and up): where the project tells you what happened. **Add channel**,
choose Slack, Discord, Telegram, Microsoft Teams, Webhook or E-mail, paste the address (or the bot token and chat id,
or the addresses), and tick the events you want. Saved addresses and tokens are never shown again, only their last 4
characters; type a new one to replace it. A webhook's signing secret is shown once, when it is made: copy it then.
**Send test** sends a test at once; each channel says how its last delivery went.

### Repository guard

**Repository guard** (a card of the project's **Settings** tab) adds CI checks and pre-commit hooks to the project's
GitHub repository, shows their results in the panel, and sets branch rules on GitHub. Everything is off until you turn
it on, and every part can be turned off again. Everyone who sees the project sees the card; only the project's
**Admins** (and super admins) can change it.

What you do not change on the card follows the panel's settings (**Settings**, **Instances**, **Projects**,
the **Repository guard** lines), which a super admin sets for every project.

**GitHub App permissions.** The guard works through the panel's GitHub App and needs more than reading code. The card
lists what is missing and why: **Contents**, **Pull requests** and **Workflows: Read and write** for the checks'
pull request, **Checks: Read** for the results, **Administration: Read and write** for branch rules. **Open the app's
permissions** takes you to the app's settings on GitHub; after you save, an owner of the account accepts the new
permissions with **Accept on the installation**. Reload the page afterwards. The guard never asks for them before
you use it.

**CI checks.**

1. Turn on **Run CI checks on this repository** and choose the checks: **Lint Python code** (ruff or flake8),
   **pylint-odoo** (the Odoo community's rules), **Manifests** (required keys, a licence Odoo knows, a version that
   starts with the branch's Odoo series), **XML and CSV files are valid**, and optionally **Run the modules' tests** on
   Odoo's official release (slower: each run installs the modules in a new PostgreSQL database).
2. Choose the **Strictness**: **Relaxed** (errors that break things only), **Standard** or **Strict** (every rule).
3. **Preview changes** shows each file the pull request would add, change or remove, with its content. Nothing changes.
4. **Save and open a pull request**. The panel commits the files to its own branch, `sudoo/repository-guard`, and opens
   a pull request into the default branch. The card shows its link and state (**Open**, **Merged**, **Closed**);
   **Read its state again** asks GitHub. Saving again while it is open updates the same pull request.

The pull request adds `.github/workflows/sudoo-checks.yml`, `.github/sudoo/check_addons.py`, `.pre-commit-config.yaml`
and `docs/CHECKS.md`. Nothing runs until someone merges it, through your repository's own reviews. A file the
repository already has, written by someone else, is left alone (the preview says **Left alone**). Turning a check
off, or turning the checks off, opens a pull request that updates or removes the panel's files only.

**Results in the panel.** Once the checks run, each build in **Builds** and in a branch's **History** shows a
**Checks** badge (**Checks passed**, **1 check failed**, **Checks running**); it opens the commit's checks on GitHub.
The pre-promotion checklist gets a **CI checks on GitHub** item. Turn on **Failing checks stop a promotion to
production** to make a failing check a red item (off by default: it is then amber).

**Branch rules on GitHub.**

1. Choose what protects **Production**: **Approvals required** (1 by default), **The check sudoo-checks must pass**,
   **Linear history**, **Signed commits**. Force-pushes and deleting the branch are always blocked. **Staging** has
   the same choices with lighter defaults (no approval required).
2. Choose **Who may push or merge to production**: **Admins and Maintainers** (GitHub's Admin and Maintain roles),
   **Named teams and people**, or **Anyone with write access**.
3. **Preview the rules** shows each rule now and after, side by side, and the rules on GitHub the panel did not make
   (they are never changed). When GitHub's plan does not allow branch rules (private repositories on GitHub Free),
   the preview says so.
4. Type the repository's name (for example `acme/erp`) and click **Apply on GitHub**.

**Turn off the rules** removes only the rules the panel made. See [Repository guard](ADMIN_GUIDE.md#repository-guard)
for how it works and what each permission is for.

---

### Products of a branch

**Products** (in the sidebar) are your company's own sets of Odoo modules, like apps in a store: open one to see what it
adds, its screenshots, its versions and whether each was checked, and where it is installed. To add one to a branch,
open the branch's **Settings** tab (or **Add to a branch** on the product's page): the branch's instances are rebuilt
after a backup and get the product's modules. Removing it uninstalls them, after a backup. Only the project's leads add
and remove products; a product in draft or archived is not offered. See [Products](ADMIN_GUIDE.md#35-products).

### Starter data

When you create an instance of a branch, **Starter data** says what its new database starts with: Odoo's sample data,
a template of your company (a language, the company, records), or nothing. The project's leads decide per stage and
branch whether you pick, must pick, or always get one template. The **Starter data** page shows each template, its
check and what it creates. See [Starter data](ADMIN_GUIDE.md#36-starter-data).

## 3. The Overview page

This is the first page after signing in (**Overview** in the sidebar). It shows your projects at a glance and what
needs you; instances are reached inside their project and branch. The sidebar on the left leads to the other pages:

| Sidebar | Pages | Shown to |
| :--- | :--- | :--- |
| **Workspace** | **Overview** (this page), **Projects**, **Products**, **Starter data**, **New instance**, **Maintenance**, **Updates**, **Suggestions**, **Help** | everyone (New instance: roles that may create instances; Updates: super admins; Suggestions: when the board is on) |
| **Selling** | **Orders**, **Demos**, **Subscriptions** | those who manage them, the members of an approval layer (Orders) and the demo specialists (Demos) |
| **Operations** | **Backups**, **Code access**, **Audit log** | administrators and super admins; Code access also to maintainers |
| **Administration** | **Settings**, **E-mail templates**, **Plugins**, **Accounts**, **Teams**, **API tokens**, **Support access**, **Servers** | each page to the roles allowed to use it, mostly super admins and administrators |
| Bottom | your name and role (opens **My account**), the theme button | everyone |

On a small screen the sidebar opens with the menu button at the top left.

**The summary** (under the title): how many projects there are (and their branches), how many instances run, how
many are paused (they start again when someone opens them), and how many things need attention. Click **Projects** to
open the list, **Needs attention** to go to the list below.

**Projects.** A card for each project (the first six; **All projects** opens the whole list): its name, its repository
under it, the state of its production (**Running**, **Paused**, **Working**, **Switched off**, **Needs attention**, or
**No production yet**), how many branches it has, and its **last deploy** (when the newest build of any branch ended,
with a green dot when it worked and a red one when it failed). Click the card to open the project; the arrow at its
corner opens its production Odoo in a new tab.

### Needs attention

The most urgent first:

* instances whose last code update failed (and whether they were put back), and those the panel cannot reach,
* instances changed outside the panel, and those whose branch was deleted on GitHub,
* orders waiting for approval and demo requests to schedule, when Selling is on and you may see them,
* **Waiting for capacity**: creations waiting in line for a place to run,
* **Expiring soon**: the instances that end soonest, at most `EXPIRY_CARD_ROWS` (5 by default) within
  `EXPIRY_CARD_DAYS` (7 by default), each with its project and branch, its stage and the time left (under 24 hours
  turns amber, an ended one red). **Extend** opens a menu with the extensions the administrator offers
  (`EXPIRY_EXTEND_PRESETS`) and **Another number of days**; the panel applies the same limits as the instance's
  Settings tab. **See all** shows every one inside the window in the card.

When nothing needs attention, the page says so in one line.

### The server

Only administrators and super admins see this part, and only while `SHOW_RESOURCE_FIGURES` is on (the default). The
same rule applies to the resource figures on project, branch and instance cards.

**Server figures** (five cards). Each shows the figure now and, inside it, a small line of the last hour:

| Card | What it shows |
| :--- | :--- |
| Processor | How busy the server's processor is. |
| Memory | Memory in use on the server. |
| Disk | Disk space in use on the server, and about how many more instances fit on the free disk. |
| Panel | Memory the panel itself uses (its backend, its web service and the public-link connectors), the most it used in the last hour, and its share of the processor. |
| Running | How many instances are running now, of about how many the server runs comfortably at once ([How many instances can my server run?](ADMIN_GUIDE.md#how-many-instances-can-my-server-run)). |

When the server's memory is nearly full, or more instances run than it takes comfortably, a warning above the summary
says so. **New instance** and **Start** show the same kind of warning before one more instance starts; they still let
you go ahead.

**Traffic and response times** (click to open; this browser remembers it) shows four charts of the last hour:

| Chart | What it shows |
| :--- | :--- |
| **Requests** | Requests per minute of all instances together, with the errors (answers 500 to 599) as a second line. |
| **Instances** | A ring of the instances by state (**Online**, **Working**, **Paused**, **Switched off**), with the total in the middle. |
| **Response time** | How long Odoo takes to start answering: the slowest instance's 95th percentile (95% of its requests were faster) and the average. |
| **By instance** | Bars of the instances that use the most now. Switch between **CPU**, **Memory** and **Disk**. Click a bar to open that instance. In Arabic the chart reads from right to left. |

**Recent activity** (last, for those who may read the audit log, when an administrator turned on
`OVERVIEW_RECENT_ACTIVITY`; off by default): the last 10 events, with a link to the **Audit log**.

The page updates by itself: new instances, status changes and job progress appear without reloading. When the
connection to the server is lost for a moment, a small **Reconnecting** notice shows until it is back.

---

## 4. An instance's page

### The header

At the top: the instance's name, stage and status, its Odoo version, edition, branch, the short hash of the commit its
current build runs (press it to copy the whole hash; its arrow opens the commit on GitHub in a new tab, for a
repository on GitHub) and its link. While a job runs, a line
below the header shows it with its progress; click it to follow the steps.

A warning appears when the instance's branch no longer exists on GitHub, or when its link has a problem.

### Buttons

| Button | What it does |
| :--- | :--- |
| **Open Odoo** | Opens the instance in a new tab, already signed in as the default Odoo user (`admin` unless the project, the branch or the server names another; [Open Odoo signed in](#open-odoo-signed-in)), for those who may connect. Its arrow offers **Connect as another user…** and **Open without signing in**. Others, and an instance that is paused, switched off or stopped, open it without signing in (sign in with the login on the **Access** tab). |
| **Start** | Shown when the instance is paused, switched off or stopped. Starts it now. |
| **Restart** | Shown while it runs. Stops and starts Odoo (about 30 seconds). Useful when Odoo behaves strangely. A production instance asks first, unless your administrator turned that off (`CONFIRM_PRODUCTION_RESTART`). |
| **Get latest code** | Downloads the newest code of the branch from GitHub, upgrades the modules that changed and restarts. |
| **...** (menu) | The actions below. |

The menu:

| Action | What it does |
| :--- | :--- |
| **Update submodules** | Moves every submodule to the newest commit of its branch and restarts ([section 7](#7-submodules)). |
| **Upgrade modules** | Like **Upgrade** in Odoo's Apps menu. Enter technical names separated by commas, or `all`. |
| **Switch branch** | Moves the instance to another branch of the same repository, upgrades its modules and restarts. The database stays. |
| **Update Odoo** | Moves the instance to the newest Odoo of its version on this server, and its database server with it (same versions): a backup first, then Odoo restarted on the newer copy; when Odoo does not answer, the previous Odoo is put back and started. Until then the instance keeps the exact Odoo it was created with ([Odoo updates](#odoo-updates)). |
| **Pause** | Stops it to free memory now. It starts again on the next visit. A production instance asks first. |
| **Switch off** | Stops it completely. Visitors see that it is switched off, and it does not start until someone clicks **Start**. A production instance asks first. |
| **Delete** | Removes Odoo, its database and its files, after a backup. Type the instance's name to confirm (a production instance: also the word `production`). If the backup fails, nothing is removed; someone who may also manage backups can turn on **Delete even if the backup fails** to remove the instance anyway (the audit log records it). |

**Back up now** and **Restore the latest** are on the **Backups** card of the **Overview** tab
([The Backups card](#the-backups-card)).

**Changed outside the panel.** A red banner with this title means someone changed the instance's Odoo, its database
server or its files on the server directly, not through the panel. It lists what differs. Usually the panel puts its own
configuration back by itself within a minute (you see a **Restore the panel's configuration** job in Activity) and
the banner goes; otherwise the banner has a button for it. Tell your administrator either way.

Each button and menu item is shown only to roles that may use it. While a job runs on the instance, the buttons
wait: one job per instance at a time.

### Odoo updates

Odoo publishes fixes for each version (19.0, 18.0...) often. The panel downloads the newest Odoo of every version in
use in the background (once a day by default). New instances get it at once; an instance that already runs keeps its
own Odoo until it is updated, and its page then says: **A newer Odoo 19.0 is available on this server.** Below that
sentence:

* **Updated by hand**: "This instance keeps its current Odoo until you update it." Click **Update Odoo** (on the
  notice or in the menu).
* **Updated automatically**: "Odoo will be updated in the next maintenance window" with its date. **Update now**
  updates it at once instead (for the roles that may operate the instance).

Every update, by hand or automatic, takes a backup first, then moves Odoo (and the database server with it) to the
newer copy and waits for Odoo to answer. When Odoo does not answer, the previous Odoo is put back and started, and
the instance shows **The last Odoo update failed and was undone** (or **could not be undone**: then restore the
backup taken before it, or ask your administrator). An update that was undone is not tried again automatically for
the same Odoo release; **Update now** still can.

**Keep Odoo up to date automatically**, on the project's **Settings** tab (the roles that may manage the project, and
the project's clients who were given the right), decides which instances are updated automatically:

| Choice | Effect |
| :--- | :--- |
| **Use the server's setting** (default) | Development and staging instances are updated automatically. Production too only when your administrator turned on **Production follows the server too**; otherwise production shows the notice with **Update Odoo** and waits for you. |
| **On** | Every instance of the project, production included. |
| **Off** | None: use **Update Odoo**. |

Your administrator may also decide for the whole server (Settings, Odoo, **Automatic Odoo updates**: every instance
by hand, or every instance automatically). The project's choice is then still shown, and the tab says it has no
effect.

Automatic updates run only in the server's default maintenance window, one instance at a time: development first,
then staging, production last; after a failure, no production instance is touched in that window. An instance is left
for later while a job runs on it, while planned maintenance works on it, or while its project is being moved to
another server, and it is never updated on a branch its client locked or closed. Switched-off instances are skipped;
a paused instance is started for the update and paused again. The audit log has each one ("Odoo updated
automatically", "automatic Odoo update failed").

### Statuses

| Status | Meaning | What to do |
| :--- | :--- | :--- |
| **Online** | Odoo answers. | Nothing. |
| **Starting** | Odoo is started but not answering yet. | Wait up to a minute. If it stays, open the **Logs** tab. |
| **Working** | A job (update, restart, backup...) is running. Other actions wait their turn. | Wait; click the job line to follow it. |
| **Paused** | Stopped to save memory because nobody used it for some hours (6 by default). | Nothing: it starts by itself when someone opens its link, or click **Start**. |
| **Switched off** | Stopped on purpose. It does **not** start when someone opens it. | Someone allowed to do so clicks **Start**. |
| **Stopped** | Odoo stopped unexpectedly, often for lack of memory. | **Start**. If it happens again, check the **Logs** tab and pause other instances. |
| **Checking** | The panel has not measured the instance yet, for example just after the panel started. | Wait a few seconds. |

### Tabs

| Tab | Contents |
| :--- | :--- |
| **Overview** | Four cards with the processor, memory, requests per minute and response time of this instance, each with a small line of the last hour; one chart with a **CPU / Memory / Requests / Response** switch and a time range: 15 minutes to 1 hour follow live, 6 hours to 30 days come from the figures the panel keeps (they survive a restart; a range longer than the panel keeps is greyed out with the reason, and a time the panel was stopped shows as a break in the line); the **Backups** card; details such as the database, its size and how long it has been running. |
| **Activity** | Every job on this instance, newest first. Click one to open a panel with its steps (the running one with its progress, such as "Downloading Odoo 19.0: 2 of 5 parts"), notes and, if it failed, **Why it failed**: the step, the reason and the error details. It follows live while the job runs. |
| **Code** | The repository and branch, the recent commits, and the submodules, with **Add submodule** and **Remove** ([section 7](#7-submodules)). |
| **Logs** | Odoo's log as it is written, taken apart and searchable, and Odoo's own output of the latest module installs and updates ([The Logs tab](#the-logs-tab)). Lines with `ERROR` or `Traceback` usually explain a problem. |
| **Backups** | The **Backups** card on its own ([The Backups card](#the-backups-card)): the instance's backups, **Back up now** and the restores. |
| **Domains** | The instance's own domains, such as `erp.client.com`: their state, the DNS record to create, the certificate and its expiry ([Custom domains](#custom-domains)). Everyone sees them; administrators add and remove them. |
| **Settings** | The stage ([Stages](#stages-production-staging-and-development)), the automation switches and the lifetime ([section 6](#6-keeping-the-code-up-to-date)), saved at once; and **Resources** ([Resources](#resources)). |
| **Access** | The Odoo sign-in (**Connect as**, next to **Open Odoo** at the top of the page, opens Odoo signed in as any of its users without their password: [Connect as](#connect-as)): address, login, password, and the master password (for Odoo's database manager). The passwords are hidden: **Show the Odoo admin password** (and, for super admins, **Show the master password**, with a reason) first asks for your own password and a code from your second factor (the check lasts a few minutes); the password is then shown for 30 seconds and hidden again. Each viewing is recorded in the audit log. |
| **Mail** | Staging and development only: the e-mails the instance sent, caught before they reached anyone ([The Mail tab](#the-mail-tab)). Developers and up. |
| **Shell** | A terminal in the browser, inside the instance itself: a command line next to its Odoo, `odoo shell`, or `psql` on its database ([The Shell tab](#the-shell-tab)). Only for the roles allowed to. |
| **Tools** | The code profiler: record what Odoo spends its time on for a few minutes, then read it as a flame graph ([The Tools tab](#the-tools-tab)). Maintainers and up, by default. |
| **Upgrade** | Administrators: move the database to a newer Odoo version: the pre-check, a test on a new staging instance, then the upgrade itself with its backup and rollback ([Upgrading to a newer Odoo version](#upgrading-to-a-newer-odoo-version)). |

### The Logs tab

The **Logs** tab shows what Odoo writes, live, taken apart so you can read it quickly. The log itself is on a dark
surface in both themes (like the Shell tab) and always reads left to right.

* **Which log.** Choose at the top:
  * **Odoo server** (`odoo.log`): everything Odoo writes, followed live.
  * **Module installs** (`install.log`) and **Module updates** (`update.log`): what Odoo wrote while it installed or
    updated modules during the instance's latest creations, rebuilds, updates and module upgrades. Only Odoo's own
    lines and their tracebacks are kept; the panel's commands never are. They are listed once such a run exists, and
    the panel keeps them until it restarts.

  The technical logs of the panel's jobs are server logs and are not shown here: a job's steps, progress and **Why it
  failed** are in the **Activity** tab, and your administrator can read the full technical log on the server.
* **Columns.** Each line shows its time (UTC, as Odoo writes it; the full date on hover), the process, the level as a
  badge, the database, the logger in bold and the message. Requests from `werkzeug` show the method, the path, the
  status (green for 2xx, teal for 3xx, amber for 4xx, red for 5xx) and the time taken. A traceback is one tinted block
  under its line; fold it with **Hide the traceback**.
* **Live, pause and resume.** The chip says **Live** while the log is followed: the lines that arrived are shown every
  5 s, 30 s or 1 min (**Refresh every**; your browser remembers the choice, and your administrator chooses the
  intervals). The live view keeps the most recent lines ("Up to 500 recent lines" unless an administrator changed
  `LOG_VIEW_LINES`). **Pause** (or scrolling up) holds new lines aside and the chip says **Paused**; **Resume** or
  **Jump to latest** brings them in. Scroll to the top for earlier lines: they load as you go, up to the last
  `LOG_DOWNLOAD_MAX_LINES` lines.
* **Show.** **All** shows every line, those without a level too; **Errors and warnings** shows only the lines Odoo
  wrote as WARNING, ERROR or CRITICAL (filtered on the server, over the whole log).
* **Search.** Type in the search field (or press `/`): matches are highlighted and counted; Enter and Shift+Enter (or
  the arrows) step through them. The `.*` button (Alt+R) makes the search a regular expression. A pattern that could
  take very long, such as `(a+)+`, is refused. **Only matching lines** hides every other line, over the whole log.
* **Focus and levels.** **Warnings and errors**, **Errors** (`E`) and **Tracebacks** show only those lines. The level
  chips (Debug, Info, Warning, Error, Critical) switch each level on or off, with how many lines of it are loaded.
  Click a line's level badge to show only that level, or its logger to show only that logger (and those under it).
* **Time.** **Any time**, the last 15 minutes, hour or 24 hours, or a custom range (in your time zone).
* **Filtered by.** The filters in use are listed above the log, each with an × to remove it, and **Clear all**.
* **Errors and warnings per minute.** A small chart above the log counts them for every minute of the lines loaded.
  Click a minute to go to it.
* **Line actions.** Point at a line (or tap it on a phone) to copy it, copy its traceback, or copy a link to it.
  Opening the link shows the lines around that one, highlighted; **Back to the live log** follows again.
* **Download.** **What is shown** saves the log with the filters in use; **The whole log** saves it all. Both hold
  the last lines (100,000 unless an administrator changed `LOG_DOWNLOAD_MAX_LINES`).
* **View options.** Wrap long lines (on by default; off, the log scrolls sideways), the text size, and the keyboard
  shortcuts. **Full screen** gives the log the whole window (Esc leaves it).
* **Keyboard.** `/` search, Enter and Shift+Enter next and previous match, Alt+R regular expression, `F` follow or
  pause, `E` errors only, `W` wrap, Esc clears the search and then the filters, `?` lists them.

The search, the filters and the download work on the server, over the whole log; the tab draws only the lines in
view, so a log of 100,000 lines scrolls as smoothly as a short one. When Odoo is stopped, the tab shows the last lines
it wrote and follows again once it starts.

### Open Odoo signed in

**Open Odoo** signs you in to the instance's Odoo as its default user, `admin` by default, with the same link as
**Connect as** (below): it works once, for one minute, and the activity log names you, the instance and the Odoo user.

* **Development and staging** ask nothing more than the right to connect and the project's access rules (an
  administrator can make them ask for **Confirm it's you** too).
* **Production** asks for **Confirm it's you** first, by default with any of your methods. A project or a branch can
  ask for a passkey instead, or not ask; an administrator can lock the server's choice so that projects and branches
  can only ask for more.
* When the default user does not exist in this Odoo, or is not an active internal user, the panel opens **Connect as**
  with a short note so you can choose the user.
* When the browser holds the new tab back, a dialog shows the link: press **Open Odoo as ...** within the minute.
* **Open without signing in** (the arrow) opens Odoo's own sign-in page, as before.

The project's and each branch's **Settings** tab have an **Open Odoo** card: the default user (empty: inherited, the
placeholder shows from where) and the confirmation in production. A quiet line says where each value comes from:
**Set on this project**, **Set on this branch**, **From the project**, **From the server setting**, or **Required by
the server setting** / **Required by the project** when a lock above sets it; choices weaker than a lock are greyed
out. On a project, **Branches cannot choose a weaker confirmation** locks its value for its branches (they may still
choose a stricter one). Changing the card needs the right to change the project's settings; the production
confirmation, its lock and a production branch's card also need the rights to production (as much as reading
production's Odoo passwords). Every change is in the activity log.

### Connect as

**Connect as**, next to **Open Odoo** at the top of the instance's page, opens Odoo signed in as one of its users, without knowing or changing their
password, for example to see what a salesperson sees. Click the arrow next to **Open Odoo**, then **Connect as another
user…**, choose the user, and click **Get the sign-in link**, then **Open Odoo as ...**. The link works once, for one
minute.

* Only the roles that may see the Odoo passwords can use it (administrators and up).
* On a production instance you type `production` first: you act as that user on live data. When production asks for
  a passkey before **Open Odoo**, **Connect as** asks for it too.
* Giving the link and opening it are both written to the audit log: who, which instance, which Odoo user.
* Odoo opens an ordinary session for the user: it ends when you sign out of Odoo, when the user's password changes,
  or after Odoo's usual session lifetime. The instance must be running.

### Resources

The **Settings** tab ends with **Resources**: how much of the server this instance may use, and how it is treated
when the server is busy.

* **Priority.** The instance's stage decides it: **Production, first priority under load**, then staging, then
  development. When the server's processor or memory is fully used, production gets them first and development
  gives them up first. On a quiet server this changes nothing: every instance gets what it asks for.
* **Size.** One click per named size (Small, Medium and Large by default; an administrator sets them in
  `RESOURCE_SIZES`) fills the Odoo cores and memory fields. **Custom** shows when the fields match no size. Nothing
  changes until you apply, and applying restarts Odoo. The card also says how much memory the server has left to
  reserve. A size is only a shortcut to those two fields; nothing else changes.
* **Usage.** The processor and memory this instance uses now, against its limits ("no limit" by default).
* **Storage.** The database and files of the instance, measured every hour, against its stage's soft quota. Near
  the quota the bar turns amber, over it red, and the administrators are alerted; nothing is stopped.
* **Do the limits fit?** For administrators: when a memory or processor limit is far above the highest use measured,
  or nearly reached, the card says so, with that use, the period it comes from and a value that would fit. It needs a
  week of measurements with the same limits first, two for production; until then it says from which date. **Review the change** opens the same question as
  **Apply**, with the value filled in; nothing changes until you confirm it there.
* **Limits.** By default there are none. An administrator can set, for this instance only, the Odoo workers and
  cron workers, the memory per worker, the time a request may take (the HTTP timeout), the scheduled actions
  timeout, the database connections, and the processor and memory of its Odoo and its database server. An empty
  field follows what the stage, the project or the branch sets, shown under it. Warnings appear when the values
  look risky for this server; they never stop you.
* **Apply** restarts Odoo with the new values (a production instance asks first and is backed up before). A notice
  says when the instance runs with older values, for example after a change of stage, until it is restarted.

Everyone who can open the tab sees the resources; only administrators change them.

### The Backups card

The **Backups** card holds the instance's backups. It is on the **Overview** tab and has a tab of its own,
**Backups** (the address ends in `/backups`, which the project's page links to).

| Part | What it does |
| :--- | :--- |
| **Back up now** | Saves the database and the files as an Odoo backup now, with an optional comment that says why ("before the price import"). A running instance keeps running; a paused one stays paused. |
| **Import database** | Replaces the instance's database with a dump from elsewhere. |
| **Restore the latest** | Puts back the newest backup taken by hand, daily or before a deletion. Greyed out when the instance has none. |
| **Restore from backup storage** | Lists this instance's copies kept on other storage (a NAS, S3, SFTP...), when the administrator set it up. Pick one and confirm: it is downloaded and checked first, then restored like any backup. Shown to roles that may restore, manage backups and restore off-site copies. |
| **Restore another backup…** | Opens a list of every backup on the server, grouped by instance, with its Odoo version and date. Pick one and confirm to put it into this instance, even a backup of another instance. Backups of another Odoo version, or Enterprise backups on a Community instance, are greyed out with the reason. Shown to roles that may both restore and manage backups (administrators and super admins). |
| **Latest backup** | The date and time of that backup, its kind, its size and how long ago it was taken. |
| The schedule | One sentence that says how often the instance is backed up automatically (daily at a time, or every few hours) and whether its project or branch chose it. |
| The list | Every backup of the instance, newest first, with when it was taken, its kind, the revision (the commit the code was at, linked to the repository), the comment and its size. **Restore** puts back that backup; **Download** (the arrow) saves the zip, for roles that may manage backups. |

The kinds of backup are explained in [section 11](#11-backups-and-audit-log).

**Restoring.** Click **Restore the latest**, or **Restore** on a line of the list. The dialog shows the backup's date,
kind and size, and says that the database and its files go back to how they were then: changes made since are
replaced. Type the instance's name (and `production` as well on a production instance) and click **Restore** to
confirm; your administrator decides which actions ask for the name (`CONFIRM_BY_TYPING`). The job:

1. stops Odoo, so that nothing is written after the next step and lost,
2. saves the current state as a **Before a restore** backup, so the restore can be undone,
3. replaces the database and the files with those of the backup, and sets the instance's current link in the
   database again,
4. starts Odoo.

It takes about a minute or two. The instance is running afterwards, even if it was paused before.

**Restore to a new instance.** **To a new instance** on a line of the list puts that backup into a new instance and
leaves this one as it is, for example to look at last week's data next to today's. Choose the branch (this
instance's own, or a development or staging branch of the project; your administrator chooses which stages are
offered) and, if you like, a name; it is called `<instance>-restored-<date>` otherwise. The new instance runs the same
Odoo version, its data is neutralised (no e-mail, no scheduled actions), and its page says which backup it came from.
It counts toward the same limits as any new instance; a production branch also needs the right to restore there.

**A backup of another instance.** With **Restore another backup…** you can put any instance's backup of the same Odoo
version into this one, for example to give a test instance a copy of the live data. The backup's database is loaded
under this instance's database name, and its files go with it. Because the data comes from another instance, the
job then neutralises it, the way Odoo.sh does for copies: outgoing mail servers and scheduled actions are switched
off (Odoo 16 and later use Odoo's own `neutralize` command, which also covers payment providers and other
integrations of installed apps), and the copy gets its own database identity. The job's notes say so. Switch mail
servers and scheduled actions back on in Odoo when you want them. The copied administrator (the first user, usually
`admin`) gets this instance's admin password, so the **Access** tab still works. The other instance's modules come
with its data: if this instance's repository does not have them, Odoo skips them (their screens are missing) until
you add them. A backup of the same instance is put back as it
was, without neutralising.

**Rollback.** After a restore, a banner at the top of the instance's page says when the instance was restored and
offers **Rollback to before the restore** until a given time (24 hours after the restore unless a super admin changed
`ROLLBACK_HOURS`). Click it and confirm to go back to the state just before the restore. The rollback saves the
current state first as a **Before a rollback** backup, kept as long, and never replaces the state it goes back to.
Once you have rolled back, the banner goes; to go back to that state again, restore the **Before a restore**
backup from the Backups card. After that time the **Before a restore** backup is removed and the banner goes. A second restore within that time
replaces it: Rollback always goes back to just before the last restore.

**Importing a database.** **Import database** puts a database from elsewhere into this instance: a backup
downloaded from Odoo.sh or from Odoo's own database manager (a `.zip` with `dump.sql` and the filestore), a
`pg_dump` file (`.dump`), or a plain SQL file (`.sql` or `.sql.gz`). Drop the file on the dialog or choose it, then
click **Upload and import**.

* The file goes up in pieces. If the connection drops, the upload continues by itself; after closing the page,
  choose the same file again and it continues where it stopped. The largest file is 20 GB unless an administrator
  changed `IMPORT_MAX_GB`.
* The dump must be of the instance's Odoo version (17.0 into 17.0). A dump of another version is refused with the
  reason: import it into an instance of its own version, then upgrade that instance.
* A zip whose paths would leave the archive is refused.
* **Neutralise the imported data** is on by default (off in production): outgoing e-mail, scheduled actions and
  payment providers are switched off, as for a copy. Untick it only when the imported data should act as the original.
* Production asks you to type `production`. On every instance the current state is backed up first and offered as
  **Rollback** for a while, as after a restore.
* Users keep the passwords they have in the dump. Use **Connect as** to sign in as any of them.

A `.dump` or `.sql` file has no filestore: attachments stored as files are not part of it.

### Importing an ERPNext site

**Import a site**, on the Backups card of an ERPNext instance, brings in a site from another server. It is there while an
administrator has ERPNext turned on, for everybody who may restore backups in the instance.

1. On the old server, make a backup with its files: `bench --site <site> backup --with-files`. It writes four files into
   `sites/<site>/private/backups`: the database (`-database.sql.gz`), the public files (`-files.tar`), the private files
   (`-private-files.tar`) and the configuration (`-site_config_backup.json`). When the old server runs ERPNext in
   containers (frappe_docker), do it in the `backend` service, with the name of your Compose project, and copy the files out:

   ```bash
   docker compose --project-name <project> exec backend bench --site <site> backup --with-files
   docker compose --project-name <project> cp backend:/home/frappe/frappe-bench/sites/<site>/private/backups ./backups
   ```
2. Create an instance here with the same apps, each in the same or a newer version, if there is none yet.
3. Click **Import a site**, drop the four files on the dialog and click **Upload and import**.

* **The files are checked first**, while the instance goes on running. An app the instance does not have, a newer version
  than the instance's, a damaged file or one that holds something else than a backup is refused, with the reason and what
  to do. Nothing has changed then.
* **The configuration holds the encryption key.** Without it, passwords saved in the site, such as those of e-mail accounts,
  cannot be read any more. When the key or one of the archives is missing, the dialog says so and asks before anything
  begins. Of the other settings in that file only the largest upload size is taken over.
* **What the instance holds is backed up first.** When a step fails, it is put back. Afterwards **Rollback** is offered for a
  while, as after a restore.
* **Outside production the imported site is made safe** exactly as a safe copy of production: e-mail, webhooks, payments,
  timed jobs, keys and saved passwords of other services are switched off or removed, and the instance cannot reach other
  networks. This is no choice in the dialog.
* **Production asks you to type `production`.** There the site goes on as it was: it sends e-mail and runs its timed jobs from
  here, when they were on there. Switch the old one off first, so that nothing is done twice.
* **Other services know the old address.** When the site gets another address here, change it where you registered it, for
  example the redirect address of a Dropbox or Google app, or signing in to them fails.
* A site that is one major version older is migrated to the instance's version. People keep their passwords; the
  administrator gets the one on the instance's **Access** tab.
* An instance whose import was cut off, for example by a restart of the panel, stays off, because its data is not whole. Its
  page says so: roll back, restore a backup, or import again.

A backup with views, triggers or stored procedures in its database is refused. Encrypted and partial backups, and those of a
PostgreSQL site, cannot be imported.

### Managed address

When your Sudoo.sh account offers managed subdomains, every instance also gets a name under Sudoo.sh's domain, made
of its branch, its stage and your company, for example `main.production.acme.sudoo.cloud`. The **Overview** shows it
under **Managed address**, with "its certificate is on the way" for the first minutes; once it is served it is the
instance's address (unless the instance has a primary custom domain). It follows the instance: a new branch or stage
gives it the new name, and deleting the instance releases it. Administrators find its state in **Settings, Custom
domains** ([Administrator Guide](ADMIN_GUIDE.md#managed-subdomains)).

### Custom domains

An instance, usually a production one, can answer on your client's own domain, such as `erp.client.com`, over
https. The **Domains** tab shows its domains; administrators add and remove them. Your administrator first turns
custom domains on for the server ([Administrator Guide](ADMIN_GUIDE.md#19-custom-domains-and-certificates)); until
then the tab says so, and why (a server reached only through the default public links cannot carry your own
domain without a proxy in front of it).

To add one:

1. On the instance's page, open **Domains** and click **Add domain**.
2. Type the domain: only the name, such as `erp.client.com` (no `https://`, no path). On a production instance the
   button says **Add to production**: adding confirms that its address may change.
3. The panel shows the DNS record to create at the domain's DNS provider, for example a **CNAME** record named
   `erp.client.com` with the value the panel shows. For a bare domain (`client.com`) it shows **A** (and **AAAA**)
   records instead. Copy each value with its copy button. Behind Cloudflare, set the record to **DNS only** (grey
   cloud).
4. Wait. The panel checks DNS on its own, every minute at first and then less often; DNS changes usually show
   within minutes, sometimes hours. **Check now** checks at once.

What the states mean:

| State | Meaning |
| :--- | :--- |
| **Waiting for DNS** | The domain does not point at this server yet; the reason says what was found. Create or fix the record shown. |
| **Getting a certificate** | DNS is right; the certificate is being issued, usually in under a minute. |
| **Active** | The instance answers at `https://<domain>` with a valid certificate (the lock next to the name opens it). Visits over http are sent to https. |
| **Renewing** | The certificate is being renewed (30 days before it expires, on its own). The current one keeps working. |
| **Expires soon** | The certificate ends within the number of days set by `ALERT_CERTIFICATE_DAYS` (shipped default 14) and could not be renewed yet: the reason says why. Administrators get an alert. |
| **Failed** | The certificate could not be issued; the reason says why (often port 80 closed, or the record points elsewhere). The panel tries again later, waiting longer each time; fix the cause and click **Check now**. |

The first domain you add is the **primary** one. Once it is active it becomes the instance's address: **Open Odoo**,
the address in the header, and the links in Odoo's e-mails and portal (`web.base.url`) use it. The instance's own
link (shown as **Default address**) keeps working too. To make another domain primary, open its **⋯** menu and
choose **Make primary**; **Remove** in the same menu removes a domain and deletes its certificate.

When an instance moves to another server (several servers), its custom domains go with it, primary one included,
with their certificates: the new server serves them at once, the old one stops. Their DNS still points at the old
server, so each one shows "moved here from <server>" with the record to create now; change it at the domain's DNS
provider. The panel checks on its own (and with **Check now**) and the note goes once the domain points at the new
server.

---

### Production access rules (beta)

On a production instance, the **Settings** tab can have a **Production access rules** card, marked **Beta**. It is
there when the administrator has switched the feature on (`ACCESS_RULES_BETA`). The rules say who can open the
instance:

* **Who can open it**: people in the **Countries** you choose (search the list by name or code; each has its flag),
  people on the **Addresses** and ranges you list (your office, your VPN; IPv4 or IPv6, such as `203.0.113.0/24`,
  each with a label), or **Either**.
* **What it protects**: **Back office only** (sign-in, the back office, the APIs and the database manager; the
  public website and shop stay open to everyone) or **Whole site**.
* **Always allowed**: payment providers' notifications and automation webhooks are on by default, so payments and
  integrations keep working; add customers' portal sign-in, live chat, links in e-mails, your own paths or
  addresses (an uptime monitor) as needed.

Super admins, the project's administrators and the project's client can change them; the others see them. A change
takes three steps:

1. **Rules**: make your choices, then **Check the rules**.
2. **Check**: see whether your current address would still get in, test another address (a colleague's), and see
   which sample paths a visitor outside the rules could still open. Nothing is saved yet.
3. **Confirm**: type the instance's name and a one-time code, sent by e-mail or shown by your authenticator app,
   then **Apply the rules**. They apply within seconds; the other people who may change them get an e-mail.

**Open Odoo** and **Connect as** keep working from anywhere for the people whose project role lets them open production (unless the client has closed access): the panel
gives your browser a short pass that the gateway accepts, valid for a few hours on that instance only.

A visitor turned away sees a calm page saying "This site isn't available from your location / network", with their
country, a reference to give the administrator and how to reach them. Countries are a convenience barrier: anyone can
appear to be in another country with a VPN. Address rules are stronger. Country data: IP geolocation by DB-IP.

### Outgoing mail of a production instance

A production instance's **Settings** tab has an **Outgoing mail** card. Its status line says whether outgoing mail
is **Allowed** or **Blocked**, how many outgoing mail servers are active in Odoo, how many e-mails wait in the queue
and how many failed in the last 24 hours. When the instance's cron workers are off, it also says that scheduled
actions are off: the queue does not move then either.

Super admins and administrators can switch it (each press asks for the instance's name, a reason and **Confirm it's
you**):

* **Block** switches off the active mail servers. New e-mails wait in Odoo's queue.
* **Allow** switches back on only the servers the block switched off. It shows the oldest waiting e-mail first and
  offers to discard waiting e-mails older than a number of hours, so old reminders do not all go out at once. Servers
  changed by hand meanwhile are listed, not changed.
* **Send the queue now** asks Odoo to send the waiting e-mails at once (not while Blocked).
* **Show failed e-mails** opens Odoo's list of e-mails.

A block left on for hours shows a note on the card and the administrators get an alert. It is never lifted by itself.

### Status pages

When an instance cannot answer, its visitors see a page from the gateway instead of an error: **Starting up**
(a paused instance waking), **Starting soon** (while the panel restarts), **Update in progress**, **Upgrading**,
**Switched off**, **Locked** or **Not found**. Each has a small animated picture, follows the visitor's language
(English or Arabic) and light or dark setting, and stays still for people who asked for less motion.

While a job runs (an update, a restart, a creation), the page shows the step it is on, its progress, which step of
how many, how long it has waited and, when the panel knows how long the same work took before, about how long is
left. It updates in place, without reloading, and opens Odoo by itself as soon as Odoo is ready. Its picture plays
once: reloading the page in the same tab shows it still. Programs that call the instance (APIs, webhooks) get the same
`503` answer with `Retry-After: 4` as before, and try again.

In the panel, the instance's header shows the same job at a glance: its current step, a progress bar and the time
it has run. Click it for every step; a failed job still explains **Why it failed**.

---

### The Mail tab

Staging and development instances never send real e-mail. Everything Odoo sends there (quotations, invoices,
password resets, mass mailings) is caught by the panel's mail catcher and shown on the instance's **Mail** tab,
like the mail catcher of Odoo.sh. Production instances send their e-mail as usual and have no Mail tab.

* The list shows the newest e-mails first: subject, sender, recipients, when, size and a paper clip for
  attachments. **Search** looks in the subject, the addresses and the start of the text.
* Click an e-mail to read it: **HTML** (as a mail program shows it; scripts, forms and remote pictures are blocked),
  **Text**, **Headers** (every header as received), and its attachments to download. **Download .eml** saves the
  whole message, to open in a mail program.
* Administrators can **Delete** one e-mail or **Delete all**, and **Release** one: send a copy to an address they
  type, to check it in a real mailbox. The copy comes from the panel's own address, with the original sender as
  Reply-To. Releasing can be switched off by the administrator, and every release is recorded in the audit log.

Each instance shows only its own e-mails. They are kept 7 days and up to 500 per instance by default (the oldest go
first). When an instance moves out of production, Odoo sends to the catcher after its next **Restart**; until then
its mail servers are switched off, so nothing goes out.

### The Shell tab

The **Shell** tab opens a terminal in your browser, connected to the instance itself, like the
shell of Odoo.sh. It is for people who know the command line: what you type runs at once, on the instance itself.

1. Choose what to open:
   - **Terminal**: a command line (bash) next to the instance's Odoo, as its own user `odoo`, in the folder of
     the instance's code (read-only), shown as `~`. `odoo --version`, `ls`, `python3` and the like work, and so do
     the [useful commands](#the-terminals-welcome-and-useful-commands) below.
   - **odoo shell**: Odoo's Python shell, already connected to the instance's database (`env`, `self`).
   - **psql**: SQL on the instance's database, on its database server. Super admins and
     administrators see it, and maintainers or developers when a super admin allows it.
   - **As root** (super admins, only when an administrator switched root shells on): the terminal runs as root
     inside the instance. The instance keeps its limits: root there is not root on the server.
2. Click **Open shell**. On a **production** instance, the panel asks you to confirm every time.
3. The bar above the terminal says **Connected to** *instance*, with the instance's stage in its colour:
   **production in red**, **staging in amber**, **development in green**. **Recorded** means that what you type and
   see is recorded and super admins can play it back (by default: production instances and root shells).

#### The Terminal's welcome and useful commands

When the **Terminal** opens, it greets you before the prompt:

- the Sudoo.sh banner (left out when the terminal is narrower than it, about 52 columns);
- which instance you are in and its stage ("You are connected to the **staging** instance **shop-staging**"), with
  its Odoo version and edition, project and branch;
- on **production**: "This is production: changes affect live users."; on staging and development: e-mail sent
  from the instance goes to the mail catcher;
- the **useful commands** that work in this terminal (`sudoo-help` shows them again):

| Command | What it does |
| :--- | :--- |
| `odoo-shell` | Odoo's Python shell on the instance's database, with its configuration. |
| `odoo-update <modules>` | Updates the modules (commas or spaces between them) on the instance's database, then stops. |
| `odoo-install <modules>` | Installs the modules, then stops. |
| `psql` | SQL on the instance's database, already signed in. |
| `pip install -r requirements.txt` | Installs the Python libraries of the code for this instance only (see below). |
| `cd` | Back to the code (`~`) from anywhere. |
| `sudoo-help` | Shows the list again. |

`odoo-update` and `odoo-install` run a second Odoo next to the one serving visitors, without a web server or
scheduled actions, and say whether it went well; the running Odoo picks the change up. On a production instance they
first ask you to type the instance's name. In a root terminal the Odoo commands are not offered (root cannot read the
instance's configuration there): open the Terminal as `odoo` for them. Logs, restarts and caught e-mail stay in the
panel's own tabs.

#### Python libraries with pip

`pip install <library>` and `pip install -r requirements.txt` work in the Terminal without any flag. The libraries
go to Odoo's own folder in the instance's data (`/var/lib/odoo/.local`), so they are for **this instance only** and
stay after restarts and updates. The Terminal opens in the code's folder, so `requirements.txt` there is found as it
is; for a module's own file, give its path (`pip install -r sale_custom/requirements.txt`).

- **Odoo's own libraries are protected** (unless an administrator switched it off): pip adds new libraries but does
  not replace one the Odoo image already has. If pip says a version conflicts, the library Odoo ships is the one in
  the way: use the version Odoo has.
- **No restart for new libraries.** Odoo can import a library installed this way at once. A library Odoo had
  already loaded (an upgrade) needs a restart: after a pip command the bar above the terminal offers
  **Restart now** (if your role may restart the instance). The shell closes when the instance restarts.
- Builds install the code's `requirements.txt` files by themselves
  ([Python requirements](ADMIN_GUIDE.md#python-requirements)): pip in the Terminal is for trying a library, or for an
  instance whose builds do not install them.

The prompt is `<instance> [<stage>/<version>]:<folder>$`, in bold and in the stage's colour, for example
`shop-prod [production/18.0]:~/sale_custom$`. The instance's code is `~`; the server's names,
paths, addresses and ports are never shown, and `hostname` answers with the instance's name.

Your own `~/.bashrc` in the instance (if you keep one in Odoo's data folder) is read first, then the panel's welcome
and prompt, so your aliases and history keep working. Set `NO_COLOR=1` (in that `~/.bashrc`) for a terminal without
colours. Nothing in the welcome reaches the network: it shows at once.

Using it:

| What | How |
| :--- | :--- |
| Copy | Select text, then the **Copy** button, Ctrl+Shift+C, or ⌘C on a Mac. Ctrl+C stays an interrupt for the program running. |
| Paste | The **Paste** button, Ctrl+Shift+V, or ⌘V on a Mac. |
| Clear the screen | The eraser button (or `clear`). |
| Full screen | The full-screen button; Esc leaves it. |
| Close | `exit`, or the **×** button. Leaving the page closes the shell too. |
| Reconnect | After a shell closed: **Reconnect** opens a new one (the old one's programs were ended). |

A shell closes by itself after a while without typing (15 minutes by default; a notice comes a minute before), and
after its longest time (60 minutes by default). When it closes, **every program started in it ends**, also those
started in the background: use the panel's own buttons (or a job) for long work, not a shell. How many shells one
person and one instance may have open at once is limited too (2 and 3 by default).

Good to know:

- The instance must be running: start it first.
- A shell reaches only that instance, never the server or the panel.
- Every shell is in the audit log: who opened it, where, for how long, and why it closed.
- The terminal always reads left to right, also when the panel is in Arabic.
- On a phone the panel suggests using a computer; **Open anyway** opens the terminal to read it.

Super admins also see **Shells in this instance** under the terminal: who opened one, when, for how long and how it
ended. **End** closes a shell someone has open; **Play** shows a recording, and **Download (.cast)** saves it in the
asciinema format.

### The Tools tab

**Tools** records what the instance's Odoo workers spend their time on, as on Odoo.sh, and shows it as a flame
graph. It is there for super admins, administrators and maintainers (the administrator can change who, see
[Admin guide](ADMIN_GUIDE.md#28-code-profiler)).

1. Choose a **Duration** (1 to 5 minutes by default) and press **Start profiler**. On a production instance you
   confirm it first, every time. The first recording on a server can take a minute to prepare.
2. Use the instance while it records, or repeat the slow action. A countdown shows how long is left; **Stop now**
   ends it early and keeps what was recorded.
3. The recording opens by itself when it is saved. Each bar of the flame graph is a function; the wider it is, the
   more time was spent in it and in what it called. The colours tell Odoo's own code, add-ons, the database, Python
   and the rest apart. Hover a bar for its file, line and share of the time; click it to zoom in, click a caller
   above it (or **Show everything**) to zoom out; choose one thread instead of all; type in **Highlight functions**
   to see how much time a function takes. **Where the time goes** lists the functions with the most time in their
   own code.

The last 5 recordings are kept. **Download** saves one as a speedscope file (open it at speedscope.app);
**Delete** removes it. For one slow request in detail (each SQL query and call), use Odoo's own profiler, which the
tab links to.

## 5. Creating an instance

Click **New instance** in the sidebar (roles that may create instances). When an administrator turned ERPNext on, the page
asks first what the instance runs: these steps are for Odoo, and for ERPNext you choose the version and the
release of each app instead, or start with a safe copy of production. Under **Code**, choose first:

* **From a repository**: a branch of your GitHub repository, with its modules (the steps below).
* **Plain Odoo (no repository)**: the official Odoo only, Community or Enterprise, any version offered. Only
  **Name** is asked (optional: empty gives `odoo-<version>-<edition>-<4 random characters>`, for example
  `odoo-18-0-community-3f9a`, shown in the hint), then **Project**: one of the plain projects, or **A new project**
  with its name (every instance lives in a project), then the version, edition and options; go on with step 6.
  Such an instance has no code to update: **Get latest code**, **Switch branch**, **Update submodules**, the
  **Code** tab and the automatic update settings do not appear. Everything else works the same: pausing and
  starting, backups and restore, lifetime, its link, figures and the integrity checks. To add code later, open
  the instance, click **⋯** then **Connect a repository…**, pick the repository and branch, and choose whether to
  install its modules. The database and files stay; the instance restarts with the code and from then on works
  like one created from that repository, in that repository's project.

1. **GitHub repository**: choose one of the [connected repositories](#choosing-a-repository), or paste the repository's
   address: on GitHub, open the repository, click the green **Code** button and copy the address, for example `https://github.com/acme-co/sales`.
2. The panel checks the repository while you type. The hint under the field says how many branches it found, or
   what is wrong.
3. **Branch**: pick the branch. The instance only ever takes code from this branch. When the branch is named like a
   version (`19.0`), the Odoo version follows it.
4. **Name**: filled in with the name the panel gives from the repository and the branch (it follows them until you
   type in the field). Type another, or clear it with the **x** to let the panel name it. Once you type, the hint
   shows the final name and the database name, for example "Will be **sales-main** · database `sales_main`".
5. Below the name, the **access report** shows one line for the repository and one for every submodule, each with
   a mark: green when the server can read it, red with the reason when it cannot. The reason says what applies, with
   a button to fix it: the GitHub App belongs to another account, is not installed on the repository's owner, or
   may not read this repository yet. **Connect it** opens [Connect a repository](#connect-a-repository) without leaving
   the page, and the report is read again when it is done.
6. **Version**: the Odoo versions offered on this server.
7. **Edition**: **Community** (Odoo's free edition) or **Enterprise** (Enterprise apps and interface). Enterprise
   can be chosen only for the versions whose Enterprise add-ons are on the server.
8. **Stage**: **Production**, **Staging** or **Development** (the default). The stage sets the options below to
   its own defaults; see [Stages](#stages-production-staging-and-development). When the server already has as many
   production instances as it allows, a warning says so and **Production** cannot be created.
9. **Odoo apps to install**: choose which of Odoo's apps the new database gets besides your repository's modules
   (those follow **Install the repository's modules** under **Options**), all installed in the same run. Type in
   **Search apps** to narrow the list:

   * **Odoo apps**: the standard apps of the chosen version, such as Sales, Invoicing, CRM, Inventory, Purchase,
     Manufacturing, Website, eCommerce, Point of Sale, Project, Employees and Discuss. Enterprise apps (Accounting,
     Helpdesk, Planning, Studio and more) are listed only for an Enterprise instance.
   * **Other modules**: type any other technical names, separated by commas, and click **Add**: a module of an OCA
     submodule (`web_responsive`), or a standard module that is not listed (`l10n_fr`).

   The chosen ones are shown above the list; click the **×** on one to remove it, or **No Odoo apps** to clear
   them. You do not need to pick dependencies: Odoo installs what each module needs by itself. An administrator can
   change how many may be chosen (**Settings**, **Modules chosen for a new instance, at most**, 200 by default).
   With no apps chosen and **Install the repository's modules** off, the database has Odoo's base only.
10. **Options**:

   | Option | Effect |
   | :--- | :--- |
   | **Install the repository's modules** | Installs the repository's own modules (not those of submodules) after the database is created, together with the Odoo apps you chose. On by default. |
   | **Load demo data** | Sample customers, products and orders, useful for presentations. |
   | **Get new code automatically** | New commits on the branch are applied by themselves ([section 6](#6-keeping-the-code-up-to-date)). |
   | **Pause when nobody uses it** | The instance pauses after some hours without visits, to free memory. |
   | **Lifetime** | Deleted that many days after creation (30 by default, 90 for staging), with a backup first; or **Keep until deleted by hand**. Not shown for production. |

11. **Start from a backup** (optional; administrators and super admins): switch it on and pick a backup from the
   list, grouped by instance. Only backups of the chosen Odoo version (and, for Enterprise backups, an Enterprise
   instance) are listed. The new instance starts with that backup's data and files instead of an empty database,
   loaded under its own database name. A backup of another instance is neutralised: no e-mail goes out and no
   scheduled actions run until you switch them back on in Odoo. **Install the repository's modules** then installs
   only the modules the backup does not have yet, and the same goes for the Odoo apps you chose; **Load demo data**
   does not apply. The backup's administrator
   (the first user, usually `admin`) gets the instance's admin password, so the **Access** tab works for it.
12. Click **Create instance**.

If the server has a limit on the number of instances, or a waiting time between two new instances, a warning above
the form says so before you start, and the numbers under the button show how many exist.

The new instance's page opens at once with the status **Creating** (**Waiting to start** while another job on the
same name finishes) and shows each step as it happens, with its progress: downloading
Odoo (the first time for a version takes a few minutes; the log says how far the download is), preparing,
downloading the code, starting the database, creating the Odoo database, installing modules, creating the public
link, starting Odoo. A new instance usually takes **2 to 4 minutes**. You can leave the page: the work continues,
the instance is listed with the status **Creating**, and the job is under **Activity**.

When it is ready, the page becomes the instance's own page: the link is in the header and the login is on the
**Access** tab.

If a step fails, the page says **Not created** and explains what went wrong in plain words, with the step where it
stopped, and **Why it failed**. Everything created so far is removed, so you can simply try again (**Try again**).

### Stages: production, staging and development

Every instance has a stage, shown as a badge on its card and its page. It decides what the panel does with the
instance on its own:

| | Development | Staging | Production |
| :--- | :--- | :--- | :--- |
| What it is for | Day-to-day work on a branch | Rehearsing a release before it goes live | The live database your users work in |
| Pauses when nobody uses it | Yes, unless switched off | Yes, unless switched off | Never |
| Deleted at the end of its lifetime | Yes (30 days by default) | Yes (90 days by default) | Never: kept until someone deletes it |
| Daily backup | After a day it was used | After a day it was used (the administrator can turn it off for staging) | Every day, used or not |
| Updates | Backed up first and undone if they fail, unless the administrator turned that off | The same | Always backed up first and undone if they fail |
| New code automatically | As chosen | As chosen | Off by default: **Get latest code** when you are ready, or switch it on |

Instances created before stages existed are **Development** instances and work exactly as before.

**Production asks before it acts.** Pausing or switching off a production instance asks you to confirm. Restoring a
backup into it or rolling it back says it is the production instance (the state before is always backed up first).
Deleting it needs its name **and** the word `production`.

**How many production instances.** The server allows one production instance by default; the administrator can
change the number (**Settings**, **Instances**, **Stages**). When the limit is reached, **New instance** says so
and an instance cannot be moved to production until another one leaves it.

**Changing the stage.** Open the instance, tab **Settings**, and choose another **Stage** (roles that may change
automation: maintainers, administrators, super admins). Moving to **Production** switches off the automatic pause
and makes its lifetime "keep". Moving out of production asks you to confirm and needs the right to delete instances
(it can then expire); its settings then stay as they are until you change them. The audit log records every change of stage.

---

## 6. Keeping the code up to date

**Automatically.** When **Get new code automatically** is on, the panel checks GitHub for new commits on the
instance's branch (every 2 minutes by default, or at once when GitHub tells the panel about a push through the
GitHub App or a webhook). When there
are new commits, it downloads them, upgrades the modules whose files changed and restarts Odoo. The job appears in
**Activity** as "Get latest code", started automatically.

**By hand.** Click **Get latest code**. Use it right after a developer says "I pushed".

**When an update fails.** Before an update changes the code, the panel backs up the instance's database and files
(a backup "Before an update" in its list). If anything after that fails (the code cannot be downloaded cleanly, a
module upgrade fails, or Odoo does not come back after the restart), the panel puts the instance back by itself: the
previous code, the database from that backup when the upgrade may have changed it, and Odoo started again. The job
fails with a sentence like "The update to 9b1e0c4 failed at upgrading modules; the instance was put back to
4f2a9c1." and the reason, and the instance's page shows it until an update works. Fix the code and push again, or
click **Get latest code** to try the same commit again; automatic updates do not retry it on their own,
except when only the download or the backup failed: the message then says when. If putting
the instance back fails too, the message says so and names the backup to restore (Overview tab, **Restore**). A
paused instance stays paused and is backed up only when modules are upgraded. Your administrator can switch this
off (`SAFE_UPDATES`) for instances that are not in production; **production instances are always backed up first and put
back when an update fails**, whatever `SAFE_UPDATES` says.
When Odoo already ran on the new version, someone may have written in it before the update was undone. The panel then
first keeps that state in a backup of its own, and the message names it: "Records written after the update are in the
backup ..., kept until 2027-01-22". They do not come back by themselves, and **Restore the latest** never chooses that
backup. It is deleted after 30 days, unless your administrator chose another number: download it to keep it longer.

**Upgrade modules.** A new field, view or data file needs the module to be upgraded in Odoo. This happens after an
update when **Upgrade changed modules** is on. Otherwise use **Upgrade modules** in the menu, with the technical
names separated by commas, or `all`.

**Switch branch.** Moves the instance to another branch of its repository (menu, **Switch branch**). Use it when the
branch was merged and deleted on GitHub, or to show other work in the same database. On a production instance the
branch you choose becomes a production branch: as **Use this branch for production**, it needs the right to manage
the project and asks you to **Confirm it's you**.

**Settings tab** of an instance:

| Setting | Effect |
| :--- | :--- |
| **Get new code automatically** | Off: the instance only changes when someone clicks **Get latest code**. Use it for an instance that must not change before a presentation. |
| **Upgrade changed modules** | On: after an update, the modules whose files changed are upgraded in Odoo. Off: Odoo only restarts. |
| **Pause when idle** | Off: the instance never pauses by itself (it keeps using memory). |
| **Lifetime** | The number of days after creation when the instance is deleted, after a backup; or **Keep until deleted by hand**. |

Changes on this tab are saved at once. A lifetime that ends sooner than the current one (also any number of days
instead of **Keep until deleted by hand**) deletes the instance sooner, so only roles that may delete instances can
choose one; a maintainer can make the lifetime longer, not shorter.

### Upgrading to a newer Odoo version

An instance's database can be moved to the next Odoo version, the way Odoo.sh does it: you check, you test on a
copy, then you upgrade production. Open the instance, tab **Upgrade**, which offers **Upgrade to Odoo <next>**
(administrators and super admins).

1. **Check.** **Run the pre-check** reads the modules installed in the database and, for the modules of the
   instance's repository, looks for them in the **upgrade branch**: the branch named after the new version, for
   example `19.0`. Each module is **Ready** (its manifest version starts with `19.0.`), **Not ported** (another
   version, such as `18.0.1.2.0`), **No version series**, **Not installable** or **Missing**. Nothing is changed. If
   the repository has no upgrade branch, the test runs on plain Odoo with standard modules only, so your own modules
   are missing from it.
2. **Test.** **Test the upgrade** backs up the instance, upgrades that copy and puts it into a **new staging
   instance** on the new version (with the upgrade branch's code when there is one). The copy is neutralised like
   every staging copy: no e-mail goes out (it goes to the Mail tab), no scheduled actions run. Open it and test your
   processes. **Run the test again** repeats everything from a fresh backup. When the project's option **A push to
   the upgrade branch runs the test again** is on, a push to the upgrade branch does it for you (with OpenUpgrade;
   with Odoo's upgrade service a push only brings the new code, because the subscription code is never kept).
3. **Upgrade production.** When the test went well, **Upgrade production** asks you to confirm, then: Odoo is put
   into maintenance (visitors see an **Upgrading** page), a final backup is taken, the same upgrade runs on the
   latest data, the instance switches to the new version and the upgrade branch, and Odoo starts. If Odoo does not
   come up, everything is put back from that backup at once.
4. **After the upgrade.** For a while (60 minutes by default) **Cancel the upgrade** puts the instance back on the
   backup taken just before it; the panel also does that by itself if Odoo stops answering. Anything changed in
   Odoo after the upgrade is lost by cancelling (the upgraded state is kept as a backup, kind **Before a rollback**).
   **Keep the upgrade** ends that time early. Delete the test instance when you no longer need it.

**How the database is upgraded.**

* **Enterprise databases** use Odoo S.A.'s official upgrade service, under your Odoo Enterprise subscription and
  Odoo's terms (the page links to them, and you tick that you accept them each time). You type the database's
  **Enterprise subscription code**; it is used for that one job, never stored and never written to a log. The
  database's own code is used when it has one, as Odoo's script decides. The upgrade takes the time Odoo's platform
  needs, often an hour or more.
* **Community databases** use OpenUpgrade, the Odoo Community Association's open-source upgrade project. It goes one
  version at a time, and its coverage varies by module and version: a module it does not cover stops the upgrade.

**Rehearse the upgrade.** Before you plan the real upgrade, **Rehearse the upgrade** on the **Upgrade** tab copies
the instance into a temporary instance, upgrades the copy, installs and tests its modules and writes a report: which
modules fail or are missing in the new version, the errors in Odoo's log, how long it took and how much the database
grew. Your instance does not change. The temporary instance is deleted after a few days (your administrator sets
how many); **Download the report** gives a page you can send to your client or print to PDF.

**What no method does for you.** Your own modules must be ported to the new version by developers, in the upgrade
branch. The upgrade moves your data; the code that runs on it is yours.

---

## 7. Submodules

A submodule is another repository included inside the instance's repository, for example OCA's `web` modules in a
folder `oca/web`. See [Git submodules](concepts/GIT_SUBMODULES.md) for how they work.

The **Code** tab lists the submodules with their folder, address and current version.

| Action | Where | What it does |
| :--- | :--- | :--- |
| **Update submodules** | menu at the top | Moves every submodule to the newest commit of its branch and restarts. |
| **Add submodule** | Code tab | Adds a repository as a submodule and saves the change to GitHub. |
| **Remove** | next to a submodule | Removes it from the instance and from GitHub. Uninstall its modules in Odoo first. |

Adding a submodule:

1. Click **Add submodule**.
2. **Repository**, for example `https://github.com/OCA/web`.
3. **Folder** (filled in with the repository's name; type another, for example `oca/web`) and **Branch**. For OCA repositories
   use the branch that matches the Odoo version, for example `19.0`.
4. Confirm. The panel first checks that it can read the repository.

Adding and removing change the repository on GitHub, so the server needs a deploy key with write access for the
main repository ("Allow write access" ticked on GitHub); the GitHub App only reads. If it is not, GitHub refuses, the panel undoes the change on the
server and tells you so: the server and GitHub never disagree.

**Modules of submodules.** A submodule's modules are on Odoo's addons path, but a new database installs only the
repository's own modules. In a project you can change that: **Settings**, **Development branches defaults**,
**Modules of submodules** (or a branch's **Branch settings**): **All submodules**, or **Only these submodules** with
their folders, such as `car_rent, oca/web`. See [Modules of submodules](ADMIN_GUIDE.md#modules-of-submodules).

**A submodule that is another project's repository.** The panel does not download it unless your project allows that
project: the job stops with "The submodule `car_rent` (`OdooTec/car_rent`) is the repository of the project Car Rent,
so it was not downloaded", and **Open Projects allowed as submodules** takes you to the setting. Someone who may manage
your project and has access to the other project adds it there; then run the job again. See
[Projects allowed as submodules](ADMIN_GUIDE.md#projects-allowed-as-submodules).

---

## 8. GitHub access (private repositories)

Public repositories need nothing. For **private** repositories, including private submodules, the server needs
read access, which it gets in one of two ways:

| Way | What it covers | Who can do it |
| :--- | :--- | :--- |
| **Connect with GitHub** (recommended) | Code and instant pushes together, through the panel's GitHub App. Every repository you allow, submodules included. Read-only code. | The first time on a panel: a super admin. After that: anyone with admin rights on the repository, unless its organisation leaves this to its owners. |
| **Use a deploy key** | Exactly one repository, in two steps: a key for the code, then its new pushes. | Anyone with admin rights on that one repository on GitHub. |

### Connect a repository

The same dialog opens from **Connect a repository** on the **Code access** page, and from **Connect it** wherever the
panel says that it cannot read a repository (New project, New instance, Why it failed). It needs the right to manage
repository access; for a project's repository also the right to manage that project.

1. Paste the repository's address: any page of it on GitHub, or `company/repository`. The panel says at once whether it
   can read it.
2. Choose one way. **Connect with GitHub** is chosen already when it is possible; otherwise its line says why not, and
   **Use a deploy key** is chosen.

**Connect with GitHub:** GitHub opens. Choose the repository and confirm. GitHub brings you back, and the panel shows
**Everything is ready**. The first time on a panel, GitHub first asks you to create the panel's app: press **Create GitHub
App**, and GitHub goes straight on to choosing the repository. When GitHub opened in another tab, close that tab and go back:
the dialog has noticed by itself.

If GitHub offers **Request** instead of **Install**, an owner of the organisation must approve: press it, and the
repository is ready by itself when they do. If your browser blocks the new tab, the dialog shows a link to the page.

**Use a deploy key, step 1 of 2, "Let the panel read the code":**

1. Click **Copy the key and open GitHub**.
2. On GitHub: **Title** `Sudoo.sh`, **Key**: paste, **Allow write access**: leave it off (turn it on only when submodules
   of this repository will be added or removed from the panel). Click **Add key**.
3. Go back to the panel. It notices by itself that the key works; **Check now** asks at once.

**Step 2 of 2, "Get new pushes at once":**

1. Click **Copy the address and open GitHub**, and fill in **Payload URL**, **Content type** `application/json` and
   **Secret** from the dialog. The secret is shown as dots: the copy button copies it, and the eye shows it. Leave **Just the push event** chosen and click **Add webhook**.
2. GitHub sends a first message, and the panel shows **Everything is ready**.

**Do this later** skips step 2: the repository works, and its new pushes are found by the regular check.

* **Someone else has the rights on GitHub:** **Send these steps to a colleague** copies them as text. The secret is never
  in it: send it separately, in a private way.
* **You closed the page:** the repository's line on **Code access** says **Not finished** and keeps **Finish setup** until
  the panel can read the code, or until you choose **Stop this setup** in its menu. If only step 2 is left, it says
  **Connected**, and **Get pushes at once** goes on with it. The secret is shown once, so going on makes a new one.
* **The key was added to another repository:** the dialog says so, and **Make a new key** gives another one. A key
  works for one repository only.

### Changing how a repository is connected

On **Code access**, open the menu of the repository's line and choose **Change how it's connected**. The present way keeps
working until the new one does: a new key is used only once GitHub accepts it, and the deploy key and instant pushes
of a repository that changes to GitHub are removed only once the App can read it. No instance is recreated. After
a change to GitHub, delete the old key and webhook on GitHub too.

Repositories connected earlier, by either way, go on as they are.

### Connecting the GitHub App

A super admin connects GitHub once; the administrator's guide has the screens in detail
([The GitHub App](ADMIN_GUIDE.md#15-the-github-app)).

1. Open **Code access** (sidebar, Operations) and click **Connect GitHub** at the top. The app is optional: deploy keys
   work without it.
2. Answer **Whose repositories will the instances use?** A private GitHub App works only on the account that owns
   it, so for a company's repositories choose **An organisation** and type its name, as in `github.com/acme`:
   `acme` (you must be an owner of the organisation on GitHub). Choose **My personal account** only when the code
   is in your own account. Then **Continue on GitHub**.
3. GitHub shows the new app already filled in. Press **Create GitHub App**. GitHub brings you back to the panel,
   which says "GitHub App created".
4. Click **Install on GitHub**, then **All repositories** or **Only select repositories**, and press **Install**.
   GitHub brings you back again and the account appears under **Installed on**, in **Accounts and settings** of the **GitHub App** card.

**Choose repositories** next to the installation opens GitHub's page where you change its repositories later. If you
installed the app on GitHub directly, or GitHub's page did not bring you back, the installation appears by itself
within a minute when you open **Code access** or check a repository (**Refresh** reads it at once).

Repositories of other accounts (for example your personal ones when the app belongs to the company) need deploy
keys; the administrator's guide explains the choice
([Which account should own the app](ADMIN_GUIDE.md#which-account-should-own-the-app)).

From then on, the **New instance** page offers your repositories as you type in the repository field, and pushes
reach the panel at once through the app (no webhook per repository).

### Deploy keys

A deploy key lets the server read one repository and nothing else. See [Deploy keys](concepts/DEPLOY_KEYS.md) for how they
work. Only the public part of the key leaves the server; the private key is stored encrypted. One key per
repository is shared by every instance that uses that repository.

The menu of the repository's line on **Code access** has **Copy the key**, **Deploy keys on GitHub** and **Delete the key**.
Deleting removes the server's key; remove it on GitHub too (repository Settings, Deploy keys).

### Choosing a repository

New project, New instance, and connecting a project or an instance to a repository list the connected repositories below
the field, whether connected with GitHub or with a deploy key. Type part of a name to search.

* Each says how it is connected and, if a project uses it already, which one. The list has only repositories you may see: one
  of a project you cannot open is not there. An administrator can also leave the repositories that are in no project yet
  to the people who manage projects; ask one of them for a project with the repository you need.
* **Not finished** opens **Finish setup**. The repository is chosen once the panel can read its code.
* **Connect another repository**, the last line, opens [Connect a repository](#connect-a-repository) without leaving the
  form, and chooses the new repository for you.
* A repository of the GitHub App that is missing was not given to it: the link under the list opens the page on GitHub
  where to add it.

### Instant updates

GitHub tells the panel about each push at once, so nobody waits for the next check. A repository connected with GitHub
has this without anything more. One with a deploy key gets it in step 2 of
[Connect a repository](#connect-a-repository), or later with **Get pushes at once** on its line. It is set up once per
repository by anyone with **admin rights on that one repository** on GitHub, and works at once: nothing restarts. A
project's repository is shown only to the people who may manage the project.

Each repository on **Code access** has one status, with its own icon:

| Status | Meaning |
| :--- | :--- |
| **Connected** | The panel reads the code. The line says whether pushes arrive at once; if not, new pushes are found by the regular check, and **Get pushes at once** is offered. |
| **Not finished** | The panel cannot read the code yet: a step on GitHub is left. **Finish setup** goes on with it. |
| **Needs attention** | Something stopped working. The line says what: |

| What needs attention | What to do |
| :--- | :--- |
| GitHub no longer lets the panel read the code | The key was removed on GitHub, or the app lost the repository. Click **Connect again**. |
| A push was missed | The regular check found a change that GitHub did not announce. Nothing is lost, and the repository is checked as often as before. Look at the webhook's **Recent Deliveries** on GitHub. |
| The last message was refused | The line says why, for example because the secret does not match. The repository is checked as often as before until a message is accepted. |
| The panel's address has changed | Messages go to the old address. Click **New secret** and enter the new address and secret on GitHub. |

**New secret**, in the line's menu, replaces the secret at once (enter the new one on GitHub right after). **Stop instant
pushes** removes them for the repository; delete the webhook on GitHub too.

### Switching from deploy keys to the GitHub App

Existing deploy keys keep working: a repository with a deploy key goes on using it. To switch one, use
[Change how it's connected](#changing-how-a-repository-is-connected). The instances keep running and take their next
update through the app.

The GitHub App only reads. Adding or removing a submodule from the panel writes to the repository, so it still
needs a deploy key with write access for that repository.

---

## 9. Accounts and roles

### Roles

Every account has one role. The role decides which pages, buttons and menu items the account sees.

| What | Super admin | Administrator | Maintainer | Developer | Viewer |
| :--- | :---: | :---: | :---: | :---: | :---: |
| See instances, their activity, figures and Odoo log | yes | yes | yes | yes | yes |
| Read the Help pages; change own profile, password and second factors | yes | yes | yes | yes | yes |
| Get latest code, update submodules, add a submodule | yes | yes | yes | yes | no |
| Restart, start | yes | yes | yes | yes | no |
| Create instances | yes | yes | yes | no | no |
| Pause, switch off, upgrade modules, switch branch, back up now, remove a submodule | yes | yes | yes | no | no |
| Restore a backup of an instance (replaces its database and files) | yes | yes | yes | no | no |
| Change an instance's settings tab (automation, a longer lifetime) | yes | yes | yes | no | no |
| Set an instance's resources (workers, limits) | yes | yes | no | no | no |
| Set a project's and a branch's resources within the maxima ([Project resources](#project-resources)) | yes | yes | no | no | no |
| Give an instance a shorter lifetime | yes | yes | no | no | no |
| See the Odoo passwords (Access tab) | yes | yes | yes | no | no |
| GitHub access (deploy keys; see the GitHub App's state) | yes | yes | yes | no | no |
| Connect, install and disconnect the GitHub App | yes | no | no | no | no |
| Delete instances | yes | yes | no | no | no |
| Add and remove an instance's custom domains, choose the primary one | yes | yes | no | no | no |
| Backups page (download, delete) | yes | yes | no | no | no |
| Accounts, API tokens, audit log | yes | yes | no | no | no |
| Teams; a project's access (grants, restricted projects and branches); lock and unlock branches ([Teams](#teams), [Project access and locked branches](#project-access-and-locked-branches)) | yes | yes | no | no | no |
| Add clients to projects and take them out ([Client portal](#16-client-portal)) | yes | yes | no | no | no |
| Ask a client for access to a closed project or branch | yes | yes | yes | yes | yes |
| Emergency access to a project a client closed, where the client allows it | yes | no | no | no | no |
| Create, change and delete super admins | yes | no | no | no | no |
| Settings, restart the panel | yes | no | no | no | no |
| E-mail templates (the texts of the e-mails the panel sends) | yes | no | no | no | no |
| Shell tab: a terminal next to Odoo, `odoo shell` ([The Shell tab](#the-shell-tab)) | yes | yes | if allowed | if allowed | no |
| Mail tab: read the e-mails caught from staging and development instances ([The Mail tab](#the-mail-tab)) | yes | yes | yes | yes | no |
| Delete and release caught e-mails | yes | yes | no | no | no |
| Shell tab: `psql` on the database server | yes | yes | if allowed | if allowed | no |
| Shells in production instances; root shells (when switched on) | yes | if allowed | if allowed | if allowed | no |
| See open and past shells, end them, play recordings | yes | no | no | no | no |

"If allowed": a super admin decides on the Settings page (**Sign-in and security, Web shell**) whether maintainers, or
maintainers and developers, may open shells too, and whether shells in production instances are for super admins
only (the default), for everyone allowed elsewhere, or for nobody. Root shells are always for super admins only.

API tokens act with a role too: a **write** token as an Administrator, a **read** token as a Viewer, limited by the
role of the account that created it (its owner), whose teams and project access apply to it as well. No API token can
open a shell.

Inside a project, a role is the most someone can do: the project's access can narrow it for a team or a person, hide
a project or a branch, or lock a branch ([Project access and locked branches](#project-access-and-locked-branches)).

A **Client** account is not part of your team: it sees only the projects it is a client of, in the client portal,
and opens or closes access to them; nothing in the table above applies to it ([Client portal](#16-client-portal)).

When you try something your role does not allow, the panel says which permission is missing. Ask an administrator.

When an administrator changes your role, you are signed out so that the new role applies, and you get an e-mail in
your language: the old and new role, who changed it, what you can now do or can no longer do, and, when you became a
super admin, that the next sign-in asks you to set up an authenticator app. The panel sends it while
`ROLE_CHANGE_EMAILS` is on (the default) and your account has an e-mail address.

Accounts from an earlier version of the panel were renamed automatically: "administrator" became **Super admin**
and "sync operator" became **Developer**.

### The Accounts page

**Accounts** (sidebar, Administration) lists every account with its name, e-mail address (or user name, when it
has none), role, whether it has a second factor and its last sign-in. Your own account is marked **(you)**, and
**new password pending** shows on accounts that must still choose their own password.

| Action | What happens |
| :--- | :--- |
| **Invite** | Enter the person's **e-mail** (no other account may use it) and **role**; their name is optional. They receive an e-mail with a link that works **once** and for `INVITATION_HOURS` (72 hours by default): they choose their password (the [password rules](#password-rules)) and their name, are signed in, and are offered a second factor (asked to set one up first when the panel requires it). Until then the list shows **Invited** and when the link expires. The account gets exactly the role you chose: a **Client** reaches only the projects it is made a client of (a project's **Clients**), never the others. |
| **Send again**, **Revoke invitation** (row menu of an invitation) | Sending again e-mails a new link with a new expiry; the previous link stops working. Revoking makes the link stop working. |
| **New account** (only while e-mail is not set up, or when `INVITATION_PASSWORD_FALLBACK` allows it) | Enter first name, last name, **e-mail** (required: the person signs in with it, and no other account may use it), phone (optional) and a **role**, then choose the password (below). The user name is made from the e-mail address. |
| **Edit** (row menu) | Change the first and last name, the e-mail address, the phone and the role. |
| **Set a new password** (row menu) | Choose a new password the same way as for a new account. The account's current sessions end. |
| **Remove second factors** (row menu) | For a person who lost their phone or mailbox. They sign in with the password only, and set up a new second factor if one is required. |
| **Delete** (row menu) | The account is removed and signed out at once. |

**The password of a new account**, and **Set a new password**, offer two choices:

| Choice | What happens |
| :--- | :--- |
| **Generate** | The panel makes a random password and shows it **once**. Copy it and give it to the person through a safe channel. At the first sign-in they must choose their own. |
| **Type a password** | Type it twice. It is checked as you type against the [password rules](#password-rules), and a meter of four bars shows its strength: **Acceptable**, **Good**, **Strong**, **Very strong**. **Suggest a strong one** fills in a random password with a copy button. The switch **Ask them to choose their own password when they first sign in** is on by default; turn it off only when the person keeps the password you typed. |

In both cases the password is shown once after you click **Create** or **Set password**.

Rules:

* Only a super admin can create, change or delete a super admin. A super admin can edit other super admins.
* You can edit your own account here: name, e-mail, phone and role. Its menu holds only **Edit**; to change your
  password or second factors use **My account**, and you cannot delete your own account.
* Changing your own role asks for confirmation and signs you out; you sign in again with the new role. When the role
  of another account changes, that account is signed out too.
* There is always at least one super admin: the last one cannot be given another role or be deleted.
* Two accounts cannot share an e-mail address.

Passwords are never stored by the panel, only checked: see
[Passwords and encryption](concepts/PASSWORDS_AND_ENCRYPTION.md).

### Teams

> Teams and access per project are premium features: they install automatically from Sudoo.sh when your plan
> includes them ([Premium features](PREMIUM.md)). Branch locks are on every plan.

**Teams** (sidebar, Administration; administrators) are named groups of accounts, for example the leads who release
to production, a project's developers, or a client's reviewers. **New team** asks for a name, an optional description
and the members (a list of accounts with a search). The list shows each team's members and the projects whose access
or locks name it; **Edit** and **Delete** are in its row menu.

A team gives nothing by itself: a project's **Access** tab gives it a level in the project or in one of its branches,
and a branch's lock can allow it. Deleting a team removes it from every project's access and every lock; deleting
an account removes it from every team, access and lock. Every change is in the audit log, with the members added and
removed.

### Project access and locked branches

Projects use **project roles**: your role in a project decides what you may do in each of its stages, whatever your
role in the panel (super admins and administrators can do everything everywhere).

| Role | Development | Staging | Production | The project |
| :--- | :--- | :--- | :--- | :--- |
| **Viewer** | see branches, status, history, builds | the same | the same | nothing |
| **Tester** | see, and open Odoo signed in (**Connect**) to try it | the same | nothing: production is not shown | nothing |
| **Developer** | everything: logs, shell, database, backups, Connect, passwords, create, update, delete, restore | see, Connect to test, logs; no shell, database, backups or passwords | only that it exists, its history, builds and status | nothing |
| **Maintainer** | as Developer | as Developer in development, staging data included | logs and monitoring, Connect (with the production confirmation), backups (list and download), restart and new code; never its shell, database, restores, deletion | nothing |
| **Admin** | everything | everything | everything | settings, stages, access, roles and locks |

Your project's admins may have changed what a role allows; the project's **Access** tab shows the exact rights. When
something is refused, the message says which role cannot do what, and where. If you need more for a while, open the
project's **Access** tab, **Temporary access**, **Request access**: choose the stage, the role, how many hours, and say
why. The project's admins get an e-mail; once approved, the extra rights apply at once and end by themselves. You get
an e-mail when you are given access to a project, when your role there changes and when it ends.

The rest of this section describes projects made before project roles, until an admin switches them: there, what
someone may do in a project is **their panel role, limited by the level they have there**. A level never gives more
than the role: a Viewer given the level Admin is still a Viewer.

| Level | What it allows (within the role) |
| :--- | :--- |
| **No access** | Nothing: the project (or the branch) is not shown at all. |
| **View** | See the instances, their activity and logs. |
| **Developer** | Also get new code, restart and start, read caught e-mails, open the instance's shell. |
| **Maintainer** | Also create, operate and restore instances, see the Odoo passwords, change the project's settings and the stages of its branches. |
| **Admin** | Everything the role allows in the project, its access and locks included. |

A project's **Access** tab (administrators) chooses:

* **Who sees the project.** **Everyone** (every project starts so, and every project made before teams existed):
  everyone works with their role, and grants change it only for the teams and people they name; a grant of
  **No access** hides the project from them. **Only those granted**: only the teams and people listed see it.
* **Grants.** A team or a person, with a level. A person's own grant comes first; otherwise the highest level of
  their teams applies.
* **Branches.** A branch can give its own levels (they replace the project's for whoever they name), and it can be
  **Restricted**: only its own grants see it, for example production for the leads. The rest of the project stays as
  it is.

Super admins always see every project and branch. The panel refuses a change that would leave you unable to manage
the project's access yourself: grant yourself (or one of your teams) the Admin level first.

**Locked branches.** A branch's menu on the **Branches** tab has **Lock**: give a reason (optional) and the people and
teams it allows (you stay allowed). While a branch is locked, nobody else may open its instances from the panel (the
Odoo link, the Access tab, logs, caught e-mails, the shell), change, update, deploy, back up, restore or delete them,
change the branch's stage, create an instance of it or copy its data into staging (when it is production). Everyone who
sees the branch sees the lock: a **Locked** tag on the branch and its instances (who locked it and why on hover), and
a banner on the instance's page. Super admins are locked out too until they **Unlock**, which they always may; the
others need to be allowed by the lock, and **Change the lock** follows the same rule. Locking, changing and unlocking
are recorded in the audit log.

The panel's own safety work goes on while a branch is locked: a locked production branch keeps serving, is never
paused, and gets its daily backup; monitoring and certificates continue. Automatic changes stop: pushes do not
update its instances (or rebuild its staging), an expired lifetime does not delete them, a branch deleted on GitHub
does not archive or delete them, and a visit to a paused instance of it shows **Locked** instead of starting it.

### API tokens

**API tokens** (sidebar, Administration) let other systems, such as a CI pipeline, create and manage instances
through the panel's API. Click **New token**, give it a name and a scope (**Read only**, **Instances** for a
connected app such as the Odoo module, **Developer** for developers' tools and CI, or **Read and write**); copy the
token and the signing secret, shown once, into the other system. A **Developer** token reads projects, branches,
instances, logs, jobs and caught e-mails, starts, pauses, restarts and updates instances (latest code, submodules) and
creates development instances; it never changes settings, accounts, teams, access or stages, never touches
production, restores, domains, off-site copies or shells. No token ever does more than its creator's role and project
access allow. The list shows when each token was last used (to the minute).
**Revoke** stops a token at once. See [Panel API](PANEL_API.md).

---

## 10. My account

Click your name at the bottom of the sidebar.

**Profile.** First name, last name, e-mail and phone. Click **Save**. While your e-mail address receives your
sign-in codes it is locked here; to change it, remove the e-mail code and set it up again with the new address.
An address that another account uses is refused. A new address signs out your other sessions.

**Profile picture.** Click your name at the bottom of the sidebar and choose **Change picture**. Drag a picture in,
paste it or choose a file (PNG, JPEG, WebP or SVG), move and zoom the square that is kept, and click **Save**. The panel
shows it wherever your initials were: the sidebar, the Accounts page, the people on project cards, the people pickers,
the activity log and the comments. **Remove picture** goes back to the initials. The window shows the size limits
(at most 512 KB, square, 64 to 1024 pixels on a side, unless your administrator chose others). An administrator can
remove your picture but cannot set one for you. When the administrator has turned pictures off, **Change picture** is
not shown and everyone shows as initials.

**Password.** Enter your current password and the new one twice, then click **Change password**. The new password
is checked as you type against the [password rules](#password-rules), and a meter of four bars shows its strength
(**Acceptable**, **Good**, **Strong**, **Very strong**). Changing your password signs out your other sessions.

**Second factor.** A second factor asks for a 6-digit code after the password, so a stolen password alone is not
enough.

| Factor | Setting it up |
| :--- | :--- |
| **Authenticator app** | Click **Set up**, scan the QR code with an app such as Google Authenticator, Microsoft Authenticator or 1Password, and type the code it shows. |
| **E-mail code** | Click **Set up**, check the address, click **Send a code**, and type the code from the e-mail. Only offered when the server can send e-mail. |

**Replace** sets a factor up again, for example on a new phone: type your password, then follow the same steps.
Your other sessions end. **Remove** turns a factor off; type your password to confirm. Your other sessions end. If
your role requires a second factor, keep at least one.

**Recovery codes.** When you set up the authenticator app, the panel shows **10 recovery codes** (the administrator
can choose another number). Each one signs you in once, in place of the app's code, if you lose your phone. They are
shown only that once:

1. Click **Copy all** or **Download** and keep them in a password manager or another safe place, away from your
   phone.
2. Click **I saved them**.

The **Recovery codes** line under your second factors says how many are left. **New codes** (type your password)
makes a new set and the old codes stop working; do this when few are left or if someone may have seen them.
Removing the authenticator app removes its codes too. If your account used the app before recovery codes existed,
a notice at the top of every page asks you to make them.

**Passkeys.** See [Passkeys](#passkeys) below.

**Sign-in alerts.** **E-mail me at each sign-in** turns the sign-in e-mail on or off for your account. The switch is
locked when the administrator keeps the e-mail on for everyone, and nothing is sent while e-mail is not set up on the
panel. **Sign out others** ends every other session of your account, for example a browser you left signed in;
this one stays signed in.

**Notifications.** Sounds, toasts and desktop notifications for pushes and builds; see
[Notifications](#notifications) below.

**Visual effects.** Shown while your administrator has a visual effect on, such as falling snow. Choose whether it
moves, stays still or is off for you, and whether you can play with its snow; see [Visual effects](#visual-effects)
below.

**Colours.** Shown while your administrator has another colouring on. Switch it off to see the panel's own colours, on
every browser you use.

**Preferences.** The panel remembers, for your account and on every browser you use, how you left it: the Projects
page as a grid or a list with its sort and filters, the Activity page's sort and page size, the Overview's charts open
or closed, the last tab of a project's page, the figure and the time range of an instance's chart, the sidebar's
folded groups and your favourites. **Reset my preferences** puts all of them back to how the panel starts, sounds and
notifications included.

### Notifications

The bell at the top right is the notification centre. It lists, newest first:

- the **alerts** (for those who may read the audit log; see [Alerts (the bell)](#alerts-the-bell));
- **Push received**: new code arrived for a branch;
- **Build started**, **Build succeeded**, **Build failed** and **Build has warnings**.

You see pushes and builds of the branches you may see, nothing else. The number on the bell counts the notifications
you have not seen yet, and changes as they arrive.

- **Mark as seen** or **Mark as unseen** on a notification (the dot beside it) changes it for you only; opening one
  marks it seen.
- **Delete** (the cross) removes it from your list only; others still see it.
- **Mark all as seen** and **Delete seen** at the top work on everything.
- **Search** finds words in the title, the text, the branch, the commit or the project; **Filters** narrow the list
  to a kind (alerts, pushes, builds started, succeeded, failed, with warnings), a project, dates, or only the unseen.
- **Mute sounds** in the bell's menu silences every sound until you turn it back on.

The list works with the keyboard: Tab moves between the notifications and their buttons, Enter opens one.

**My account, Notifications** chooses, for each event (push received, build started, build succeeded, build failed or
error, warning), whether it plays a **sound**, shows a **toast** at the corner of the page (on a phone, at the top below the header), and shows a **desktop**
notification while the panel's tab is in the background:

| Event | Sound | Toast | Desktop |
| :--- | :--- | :--- | :--- |
| Push received | off | on | off |
| Build started | off | on | off |
| Build succeeded | on | on | off |
| Build failed or error | on | on | off |
| Warning (a build with warnings, an instance that needs attention) | on | on | off |

- **Volume** sets how loud the sounds are; **Play** beside an event lets you hear it.
- **Which projects**: **Projects I work in** (projects you pinned, created, or that name you or your team in their
  access) or **Everything I can see**. The bell itself always lists everything you may see.
- **Quiet hours** play no sound between two times (for example 22:00 to 07:00, in your browser's time).
- **Mute all sounds** silences them all; the same switch is in the bell's menu.
- **How long toasts stay**: 4 seconds (7 for errors), the default, twice or three times as long, or until you close
  them. A toast waits while the pointer is on it or the keyboard is in it, and a toast with a button (such as **Open
  the log**) stays until you close it. On a phone one toast is shown and the others are counted behind it; a waiting
  toast's time starts when it is shown, and a swipe to either side removes the one in front.
- **Desktop notifications** must be allowed once with **Allow desktop notifications**: the browser asks you then,
  never when a page opens. When a desktop notification is shown, no sound plays for it.

A toast names the branch, the commit and the result, with a link to the build's log. A success closes by itself; a
failure stays until you close it. Several events within a second play one sound, the most serious one. Browsers play
sounds only after you have clicked or typed on the page once; until then the panel stays silent instead of showing an
error.

### Visual effects

An administrator can turn on a seasonal effect for the panel: snow that falls and settles on the cards, or autumn
leaves. It is only decoration and never covers text, fields or buttons. **My account**, **Visual effects** and the menu
under your name decide it for you alone: **Moving**, **Still** or **Off**. If your device asks for less motion, it stays
still.

With **Winter** (1.1.0 or later) the snow gets deeper the longer the panel is open, and you can play with it:

| To | Do this |
| :--- | :--- |
| Brush the snow | Move the pointer through it. A quick stroke throws it up; it falls on the cards below |
| Make a snowball | Press on the snow and roll it along the card: the ball grows. Let go to put it down |
| Throw a ball | Move it and let go while you are moving. It bursts when it lands hard |
| Build a snowman | Put a smaller ball on top of one that lies there. It looks at your pointer, and waves when you come near |

The pointer turns into a hand where there is snow to take. Links, buttons and text always come first: where one of them
is under the pointer, your click goes there. On a touch screen, roll a ball by moving your finger sideways through the
snow; up and down scrolls the page as always. A ball that has no room, because there is text or a button where it would
lie, rolls on or bursts. Snowballs and snowmen are gone when you open another page; how long it has snowed is kept while
the browser tab is open.

To keep the snow but not the playing, switch off **Play with the snow** in **My account**, **Visual effects**. The
switch is there only when the effect can be played with and your administrator allows it.

### Passkeys

A passkey signs you in with your fingerprint, your face or your device's PIN instead of a password and a code. It
stays on your device or in your password manager (some password managers and phone accounts sync it to your other
devices: the list then says **Synced**); the panel keeps only its public half. The **Passkeys** card of the Account
page lists yours, with when each was added and last used.

* **Add a passkey**: give it a name you will recognise (the device or the password manager), type your password (or,
  when your account already has a second factor, confirm it's you with your password and that factor), then follow
  your browser's prompt. The button is replaced by a short note when the administrator has turned new passkeys off,
  when you have the most an account may have (10 unless the administrator chose fewer), or when this browser cannot
  use passkeys here.
* **Rename** changes its name.
* **Remove** confirms with your password and a second factor. It can no longer sign in, and your other sessions end.
  If your role requires a second factor and the passkey is your last one, set up another first.
* You get an e-mail each time a passkey is added to or removed from your account, in your language. If it was not you,
  remove the passkey and change your password.

Good to know:

* A passkey counts as a second factor: after a password it is offered as the second step, and it works for the
  identity check (**Confirm it's you**) asked before instance passwords are shown or security settings change. In
  that check, type your password and click **Confirm with my passkey**.
* A passkey is not a backup: keep your recovery codes (or another factor) for the day you lose the device.
* Passkeys work at the panel's own address only (not at the client portal's address), and only while that address
  stays the same.
* When the administrator turns passkeys off, the passkeys you have keep working; only adding new ones stops.

### Password rules

The same rules apply everywhere a password is chosen: the first run, a new account, **Set a new password** and
**My account**. They follow the NIST guidelines for passwords (SP 800-63B): length counts, forced mixes of
characters do not.

| Rule | Details |
| :--- | :--- |
| Length | 12 to 128 characters. |
| Characters | Any, including spaces. You do not need capitals, digits or symbols. |
| Common passwords | Refused when it contains a common password or word, such as `password`, `qwerty`, `admin`, `odoo`, `sudoo` or `welcome`. |
| Sequences | Refused when it contains five characters in a row of the alphabet, the digits or a keyboard row, in either direction, such as `abcde`, `12345`, `54321`, `qwerty`, `asdfg` or `zxcvb`. |
| Repeats | Refused when one character appears four times in a row, such as `aaaa`. |
| Variety | At least 6 different characters. |
| Personal details | Refused when it contains your first name, last name, user name or the part of your e-mail address before the `@` (each counted when 3 characters or longer). |

Pasting a password and using a password manager both work. A short sentence is the easiest kind of password to
remember and the hardest to guess, for example `green tea at 7 on the balcony`.

---

## 11. Backups and audit log

### Backups

A project's **Backups** tab has **Show automatic backups** (on by default). Off, it lists only the manual backups
and the ones taken before a deletion; on, those come first and the automatic ones (daily, and before an update, a
repair, an upgrade or a staging copy) follow. The sentence above the list tells what is kept, and for how long. With
`BACKUP_KEEP_BEFORE_UPGRADE_DAYS` set (default 0: as before), it names how long the backups before an Odoo upgrade
are kept.

**Backups** (sidebar, Operations) lists every backup: instance, database, **Kind**, when it was taken and its
size. An instance's own backups are also on the **Backups** card of its **Overview** tab
([The Backups card](#the-backups-card)).

| Kind | When it is taken | How long it is kept |
| :--- | :--- | :--- |
| **By hand** | **Back up now** on an instance's page. | Until someone deletes it. |
| **Daily** | Once a day, for each instance that was used since its last daily backup (below). | Only the latest per instance: a new daily backup replaces the previous one. Removed when the instance is deleted. |
| **Before deletion** | Before every deletion, automatic or by hand. If the backup fails, the instance is not deleted. | Until someone deletes it. |
| **Before a restore** | At the start of every restore: the state just before it, offered as **Rollback**. | Only the latest per instance, for 24 hours (`ROLLBACK_HOURS`). Removed when the instance is deleted. |
| **Before a rollback** | At the start of every rollback: the state just before it, so a rollback can be undone by hand. | Only the latest per instance, for 24 hours (`ROLLBACK_HOURS`). Removed when the instance is deleted. |

**Daily backups.** Every day at the time set under **Settings, Backups** (00:00 UTC by default), the panel backs up
each instance that was used since its last daily backup. An instance counts as used when someone opened it through
its link, or when it was started or restarted. An instance nobody used gets no new daily backup, so its last one
stays. A running instance keeps running during the backup, and a paused one stays paused. If the panel was not
running at that time, the backups start as soon as it is back. When an instance is deleted, its daily backup goes
with it: the backup taken before the deletion is newer and is kept.

Backups taken by hand and before deletions are kept until someone deletes them, so look at the list from time to
time; the disk usage is on the Overview page. An administrator can also have old backups deleted by age
(`BACKUP_RETENTION`, off by default; the newest good backup of each instance is always kept;
[Admin guide, Backups](ADMIN_GUIDE.md#instances)).

What a backup contains: one zip file in Odoo's own backup format, with

| Part | Contents |
| :--- | :--- |
| `dump.sql` | The whole database. |
| `filestore/` | The attachments and pictures that Odoo keeps outside the database. |
| `manifest.json` | The database name, the Odoo version and (backups of this version of Sudoo.sh on) the edition. |

**Download** saves the zip. **Delete** removes a backup you no longer need.

**Restoring an instance.** To put an instance back to an earlier state, use **Restore the latest** or **Restore**
on its **Backups** card ([Restoring](#the-backups-card)). The current state is saved first as a **Before a
restore** backup, and the instance offers **Rollback** for a while. **Restore another backup…** puts a backup of
another instance of the same Odoo version into it.

**A new instance from a backup.** On the **New instance** page, switch on **Start from a backup** and pick one of
the backups of the chosen Odoo version: the instance starts with that data instead of an empty database
([section 5](#5-creating-an-instance)).

**Off-site copies.** When the administrator has set them up, backups are also copied to storage away from the
server (every backup of a production instance; the others when the administrator chooses so). The **Backups**
page then groups everything by instance and shows where each backup is: **This server** or **Off-site**, with the
off-site copy's status:

| Status | Meaning |
| :--- | :--- |
| **Uploading** | Being copied. |
| **Stored** | Complete in the off-site storage. |
| **Verifying** | Being downloaded and checked. |
| **Verified** | Downloaded again and checked: its signature and every checksum match (the date says when). |
| **Failed** | The copy or its check failed; the reason is shown next to it. The backup on the server is not affected. |

The off-site storage can be S3-compatible storage, an SFTP server, a WebDAV folder or Google Drive, as the
administrator chooses. **Copy now** copies a backup off-site at once. On an off-site copy, **Verify now** checks it
again, **Copy again** retries a failed copy (while the backup is still on the server), **Download** saves the copy's
file (checked against its checksum first), and **Restore** puts it back into an instance: the copy is downloaded and checked first, and if
anything does not match, nothing is restored. After that it works like any restore: the current state is saved
first and **Rollback** is offered. Restoring needs the right to restore instances and off-site copies
(administrators); deleting a copy needs the right to delete off-site copies. See
[Admin guide, Off-site copies](ADMIN_GUIDE.md#20-off-site-copies).

**Restoring into another Odoo.** The zip also works in any Odoo of the same version, for example to make a copy:

1. Open an Odoo of the **same version** (an instance's link, or any other Odoo) at `/web/database/manager`.
2. Click **Restore Database**.
3. Enter the master password (on the instance's **Access** tab), choose the zip file and a database name.
4. Say whether the database was **moved** (it replaces the original) or is a **copy** (a second database next to
   the original), then confirm.

Restoring brings back both the data and the attachments, because both are in the zip.

### Audit log

**Audit log** (sidebar, Operations) lists what happened, newest first: sign-ins (also failed ones), refused actions,
every job on an instance, viewing an instance's passwords, account, key, token and settings changes. Each line shows
when, the account, what happened, the instance (or project and branch) and the address it came from. A change to an
account (a new role, with the old and new one, disabling, enabling, a new password, removed second factors, a
deletion, an invitation) also names the account it was made to, under **Account:**; click it to see only that
account's entries. A changed
secret setting (a password or webhook secret) appears as `(set)`, never with its value.

Filter by **Project** and **Branch**, **Instance**, **Account** (the account an entry is about), **User**, **Action**, **From** and **To** dates and **Result**
(allowed or refused), or search any text; click a column's title to sort by it, and page through the results.
On a phone each entry is a card, with the titles that sort above the list.
The filters are part of the page's address, so a filtered view can be bookmarked or shared; a project's page links
to its own entries (**Audit log**, under its name). **Export** downloads what the filters show as CSV or Excel
(XLSX), a year at most; each export is recorded in the audit log too.

In the Arabic panel the actions are shown in Arabic. The search, the export and the API use the English text they are kept in.

### Alerts (the bell)

The bell at the top right lists the latest alerts: a job that failed, an update that was rolled back, a failed
backup, an instance that is down, the disk almost full, memory high, a change made outside the panel, a missing
public link, and a **Resolved** line when such a problem is over. The number on the bell counts the notifications
you have not seen yet; mark them seen one by one or with **Mark all as seen** ([Notifications](#notifications)).
Click an alert to open the instance or the job it is about. Super admins
and administrators see the bell (everyone who may read the audit log). Who also gets alerts by e-mail or in Slack,
Discord or Teams is set by a super admin under **Settings**, **Alerts**.

---

## 12. Settings

Super admins only. **Settings** (sidebar, Administration) shows every setting of the panel that can be changed in
the browser, in tabs:

| Tab | What it holds |
| :--- | :--- |
| **General** | Contact and appearance: who people are told to contact, and the accent colour of the panel and its e-mails. |
| **Instances** | What a new instance starts with (pause when idle and after how many hours, automatic updates, upgrades, lifetime, Odoo login); how many instances in total and per person, and how often a new one can be created; the process limit and logs of each instance's Odoo and database server; what visitors may send through the gateway. 0 turns a limit off. |
| **Resources** | How instances share the server when it is busy (production first, then staging, then development) the default limits of each stage, all off by default, with the most project owners may set, how Odoo's limits follow the workers, and the storage quotas ([Administrator guide: Resources and priority](ADMIN_GUIDE.md#resources-and-priority)). |
| **Odoo** | Which versions are offered, where Odoo and PostgreSQL come from, how often the panel looks for a newer Odoo and whether instances get it by themselves (**Automatic Odoo updates**, [Odoo updates](#odoo-updates)), and where the Enterprise add-ons are (including the Enterprise source plugin). |
| **Backups** | Whether daily backups are taken, at what time (`HH:MM`, 24-hour clock) and in which time zone (for example `Africa/Cairo`; UTC by default), and how long a restore can be rolled back. Changes apply at once. |
| **Sign-in and security** | Who must use a second factor (none, administrators, everyone), which second factors are offered, the authenticator, how long a session lasts, the sign-in e-mail (on for everyone by default, and whether each person may turn it off), how many recovery codes an authenticator app comes with, and requests per minute with the rate limiter. |
| **Addresses and domains** | How people reach this server (**Direct**, **Proxy** or **Tunnel**, applied at a restart, with what a change does shown before it is saved), the panel's name and the server's public name or address, custom domains, certificates and managed subdomains ([Public addresses](concepts/PUBLIC_ADDRESSES.md)). |
| **E-mail** | The mailer and the mailbox that sends sign-in codes, with **Send a test**, and a link to **E-mail texts** ([Administrator guide: E-mail templates](ADMIN_GUIDE.md#17-e-mail-templates)). |
| **Alerts** | Who is told when something needs attention (super admins, more addresses, up to three webhooks for Slack, Discord, Teams or your own system), which alerts are sent, their thresholds, how often the same alert may repeat, and a daily summary, with **Send a test alert** ([Administrator guide: Alerts](ADMIN_GUIDE.md#16-alerts)). |
| **GitHub and updates** | How often GitHub is checked, the update triggers, and the webhook secret. |
| **Marketplace** | The connection to the Sudoo.sh marketplace, and linking this panel to an account ([Marketplace](MARKETPLACE.md)). |
| **Plan** | The panel's Sudoo.sh plan, as the signed licence from Sudoo.sh says: what it allows (production branches, servers, projects, teams and access per project, custom domains, off-site backups, support), what the panel uses (production branches by name, instances by stage), whether new production branches are withheld, which production branches leave production after a downgrade, and **Manage the plan** and **Compare plans** ([Plans and limits](#plans-and-limits)). |
| **Advanced** | How often figures are measured, where the tunnel connector is downloaded from, **Restart the panel**, and **Server**: read only, the folders, ports and how the panel is reached, which stay in the server's `.env`. |
| **About** | The licence agreement: the version this release bundles, the **Required licence version** (a newer one asks super admins to accept again), who accepted it, when and for which use, every acceptance (in the panel and by the installer, and whether your Sudoo.sh account has it), the full text, and **Review and accept again** (super admins) ([Administrator guide: The licence agreement](ADMIN_GUIDE.md#22-the-licence-agreement)). |

The chosen tab is part of the address (for example `/settings?tab=backups`), so it can be linked and survives a
reload. Changes can be made in several tabs and saved together: the bar at the bottom counts them and names the tabs,
and a dot after a tab's name marks unsaved changes in it (accent) or a change waiting for a restart (amber). The
arrow keys move between tabs; on a narrow screen the tabs scroll sideways.

### Plans and limits

What the panel may run is its **Sudoo.sh plan**. A panel linked to a Sudoo.sh account (Settings, Marketplace) gets
its plan from Sudoo.sh with every heartbeat, signed, so it cannot be changed in the panel; a panel that is not linked
has the **Free** plan of the licence: one production branch on one server, the paid features off. A banner tells
super admins so, with a link to link the panel.

**Link within 7 days.** A panel is linked to a Sudoo.sh account within 7 days of its first run (`LINK_DEADLINE_DAYS`,
Settings, About). Until then, super admins and administrators see a banner on every page, **Link this panel to your
Sudoo.sh account**, with the days left; it cannot be closed. Once the days have passed and the panel is still not
linked, no new instances, no moves into production and no updates (latest code, submodules, switch branch, upgrade)
can be made until a super admin links it; instances keep serving and backups keep running. Linking lifts this at
once ([Administrator guide](ADMIN_GUIDE.md#linking-the-panel-within-7-days)).

* **Production branches.** Every production branch of every project, and every production instance outside a project,
  counts. One more (a branch made production, a new production instance) is refused beyond the plan's number, with a
  sentence that says how to get more; extra branches bought and privileges granted by Sudoo.sh are in that number.
  Development and staging branches are never limited by the plan.
* **Paid features.** Teams, access per project and per branch, adding custom domains and turning off-site backups on
  come with Pro and Business. On a plan without them the page says so (**Compare plans**), and what was set up before
  keeps working: domains keep serving and their certificates keep renewing, off-site copies already made stay where
  they are, access rules and locks stay (and can always be removed). Locked branches are on every plan.
* **Withheld production.** While the Sudoo.sh account must still declare its use, verify its company or accept the
  current licence, new production branches are withheld; the production branches you have keep serving.
* **When Sudoo.sh cannot be reached,** the last plan applies for its validity (24 hours by default); after that new
  production branches wait until the panel hears from Sudoo.sh again. Nothing that runs is ever stopped.
* **After a downgrade** that left more production branches than the new plan allows, choose which to keep on the
  account site (**Choose the branches to keep**). When the downgrade applies, the others become **development**
  branches: their instances keep their data, keep running and are never deleted, and an alert and the audit log say
  which. Settings, Plan lists them beforehand.

How changes apply:

* **At once.** Almost every change applies as soon as you save it. It is kept on top of the server's `.env` file.
* **Use .env** next to a changed setting brings back the value from `.env`.
* **Passwords** (mail password, Odoo admin password, webhook secrets, alert webhook addresses) are write-only: the page shows whether one is
  set, never the value. They are stored encrypted.
* **Plugins** (settings tagged "plugin, needs a restart": the mailer, second factors, authenticator, rate limiter,
  update triggers and Enterprise source) apply after **Restart the panel**: a notice with the button appears above
  the tabs while a restart is waiting, and the button is always under **Advanced**. The restart stops only the
  panel's backend for a few seconds; instances keep running. It is refused while jobs run.
* **Server** settings (Advanced tab) can only be changed by the server administrator, in `.env` on the server.

**Send a test** (E-mail tab) sends a test message with the saved settings to an address you enter. If it fails,
the message says why; for Gmail, the password must be an app password
([Administrator guide: E-mail](ADMIN_GUIDE.md#6-e-mail)).

### Support access

When you ask Sudoo.sh support for help, you can let them into the panel for a while: **Settings › Support access**
(administrators: **Support access** in the side bar). Choose what they may do (**View**, **Panel admin**, or
**Panel admin + shell**), for how long (1 hour, 1 day or 3 days), where (all projects and instances, or the ones you
choose; locked branches stay locked), and, if you have one, the ticket number. Then **Grant access**.

While support is connected, every page shows **Sudoo.sh support is connected** with their name. Press **End now**
to end it at once; **Withdraw** ends one grant. Everything they do is in the audit log, marked **Support**, and their
shells are recorded. They cannot see or change accounts, API tokens, teams, access rules or the panel's settings.

Every setting is described in [Configuration](CONFIGURATION.md).

**Customise the interface.** Super admins can hide, rename and reorder the menu, the Projects list's columns, page
sections and tabs, for everyone or for chosen roles: the sliders button in the top bar, or **Administration,
Customise** ([Admin guide](ADMIN_GUIDE.md#39-customise-the-interface)). This only changes what is shown, never what
anyone may do. If a page is missing from your menu, Search still finds it. On the Projects list (list view),
**Columns** lets you pick your own columns; **Back to the default** drops your choice.

---

## 13. Help pages and appearance

**Help** (sidebar) shows this documentation inside the panel: the same pages as in the project's `docs` folder,
with a table of contents and an **On this page** list of the current page's sections. Links between the pages work
as in the repository.

### Page tours

A short tour starts by itself the first time you open the **Overview**, **Projects**, **Backups**, the **Audit log**, **Settings**, **Plugins**, **Accounts**, **API tokens**, **E-mail templates**, **Code access**, **Maintenance**, **New instance** or an **instance's own page**, once you have seen the first-visit
tour. It outlines one item at a time in plum and never clicks anything for you; the **bin** on a backup is only
pointed at, and deleting still asks you first. The tour does not take the keyboard focus: a screen reader announces
it, **Tab** reaches its buttons, and **F6** moves into it and back to where you were. **Next**, **Back** and **Skip**
work, and **Esc** closes it. When you close another dialog while a tour is open, focus goes back to the button that
opened that dialog. When a link leads to one
setting or place of a page, its tour does not start on that visit but on your next ordinary one. To see a
tour again, press the small **?** beside the page title (**Take the tour**; it is not the **?** at the top right,
which opens the help panel). **Restart all tours** and the tips switch are on the Account page. An administrator
can turn every tour off with the `TOURS_ENABLED` setting, which also hides the small **?**. What you have seen is
kept on your account on the server.

### The help button

The **?** button at the top right of every page opens the help panel at the side (press **?** on the keyboard
anywhere but in a text field; **Esc** closes it). It has:

* **On this page**: a few sentences about the page you are on, and links to the matching part of these pages, in
  the panel and on the documentation site.
* **Keyboard shortcuts** the panel knows.
* **Contact support**: the Sudoo.sh help desk when the panel is linked to a Sudoo.sh account, otherwise the help
  address or e-mail your administrator set (**Settings, General, Help**).
* The panel's **version**, and **Copy diagnostics**: the version, your browser, the page, the time and the request
  id of the last error the panel showed you, to paste into a message to support. It holds no password, address of
  an instance or other secret.

**Theme.** The button at the bottom of the sidebar switches between **System** (follows your computer's setting),
**Light** and **Dark**. The choice is kept in your browser. The accent colour is chosen by a super admin
(**Settings, General**).

**Motion.** Small effects answer what you do: a figure's digits roll to its new value, **Restart** says
**Restarting…** and then **Restarted**, menus grow out of their button, a cleared search dissolves. A super admin can
turn them off for everyone (**Settings, General, Interface effects**). When your device asks for reduced motion, the
panel shows none of them and changes happen in place.

**Language.** The panel is in English and Arabic (right to left). The button next to the theme button at the bottom
of the sidebar switches to the other language, and **My account, Language** chooses one, or the panel's default
(**Settings, General, Default language**). The choice is kept on your account, so every browser you sign in with
shows the panel in it. Before you sign in, the sign-in page uses your browser's language, and has the same switch.
Code, branches, addresses, logs and e-mail addresses stay left to right in Arabic, digits are 0-9, and messages
written by the server itself (a job's log, an error's explanation, Odoo's logs) are shown as the server wrote them,
in English, unless the panel has Arabic for the sentence. E-mails the panel sends to a person follow that person's
language setting. An invitation is in the language of the person who invites.

---

## 14. When something goes wrong

1. Read the message: the panel explains failures in plain words.
2. Open the job in the instance's **Activity** tab to see **Why it failed**: which step failed, the reason and the error details. The full technical log is in the server's log; your administrator can read it.
3. Try **Restart** if Odoo behaves strangely, and look at the **Logs** tab if it does not start.
4. If a button is missing or an action is refused, your role may not include it ([section 9](#9-accounts-and-roles)).
5. If it is still not solved, contact the administrator (on the sign-in page, press **the administrator** to see how
   to reach them), and say which instance, what you did and what the message said.

Common messages are listed in the [Administrator guide's troubleshooting table](ADMIN_GUIDE.md#13-troubleshooting).

---

## 15. Questions and answers

**Do the people I show an instance to need an account?**
No. They only need the instance's link and the Odoo login. Panel accounts are only for people who manage instances.

**Can two instances be open in the same browser at the same time?**
Yes. Each instance has its own link, so each has its own Odoo sign-in.

**The instance shows "Starting up". Is it broken?**
No. It was paused because nobody used it for some hours. The page opens Odoo by itself after 20 to 60 seconds.

**I pushed to GitHub but the instance does not show my change.**
Wait 2 minutes or click **Get latest code**. If the change is a new field or view, the module must be upgraded:
check that **Upgrade changed modules** is on (Settings tab), or use **Upgrade modules**.

**The page says the branch no longer exists on GitHub.**
The branch was deleted on GitHub, usually after its pull request was merged, so there is nothing left to update
from. Use **Switch branch** in the menu and pick the branch the instance should follow now, usually `main`. The
database and its data stay as they are.

**I lost my phone with the authenticator app.**
Ask an administrator to use **Remove second factors** on your account. Then sign in with your password and set up a
new one.

**I forgot my password.**
On the sign-in page, press **the administrator** in "Forgot your password? Contact the administrator." A card shows
the administrator's name, e-mail address and phone number (the ones that are set), with **Send an e-mail**, **Call**
and **Copy**. Ask them to use **Set a new password** on your account. You get a new password once and usually choose
your own at the next sign-in.

**What do I type in the E-mail field when I sign in?**
Your e-mail address. Your user name works too, for example on an older account without an e-mail address.

**Why is my password refused?**
The message says which [password rule](#password-rules) it breaks. Most often it contains a common word, a sequence
such as `12345`, or your name. A short sentence of unrelated words is accepted and easy to remember.

**Does a backup include the attachments?**
Yes. The zip holds the database (`dump.sql`), the filestore with the attachments, and a manifest
([section 11](#11-backups-and-audit-log)).

**When are backups taken?**
Once a day for every instance that was used since its last daily backup (at 00:00 UTC unless a super admin changed
it), before every deletion, at the start of every restore, and whenever someone clicks **Back up now**
([section 11](#11-backups-and-audit-log)).

**How do I restore an instance?**
Open the instance, **Overview** tab, **Backups** card. Click **Restore the latest**, or **Restore** next to an older
backup, and confirm. The current state is saved first as a **Before a restore** backup, so you can go back. It takes
a minute or two ([The Backups card](#the-backups-card)).

**I restored the wrong backup. Can I undo it?**
Yes, for 24 hours (unless your administrator changed it): click **Rollback to before the restore** in the banner at
the top of the instance's page. It puts back the state just before the last restore.

**Can I copy one instance's data into another?**
Yes, if both run the same Odoo version: on the target instance's **Backups** card click **Restore another
backup…**, or start a new instance from the backup on the **New instance** page. The copy is neutralised: it sends
no e-mail and runs no scheduled actions until you switch them back on. Administrators and super admins can do this.

**Can another system send webhooks to an instance, or call its API?**
Yes, through the instance's link. See [API and webhooks](API.md). Remember the link can change after a server
restart.

**Is my data safe in an instance?**
Instances are for showing and testing Odoo. Anyone with the link and the Odoo login can sign in. Do not put real
customer data in them.

---

## 16. Client portal

The client portal is what your **clients** see (adding a client to a project is a feature of the Business plan; on other plans the panel refuses it and says so): the Odoo projects you run for them, and a switch that decides
whether your team may open them. A client signs in at the portal's own address when your administrator set one
(`PORTAL_DOMAIN`, such as `portal.example.com`), otherwise at the panel's address; either way a client account sees the
portal and nothing else of the panel.

### For the client

**Your projects** lists each project you are a client of, with its switch (**Open**, **Closed** or **Open until** a
time), the branches you closed, the requests waiting for you, and a mark while emergency access is in use. Open a
project to see:

* **Access by your provider's team**: the switch of the project as a whole.
  * **Open**: your provider's team works with their usual access.
  * **Closed**: only you and the people you let in may open, change, back up, restore, open a shell, read logs or
    see passwords. Everyone else, your provider's super admins included, is refused, and each attempt is in your
    activity log. Daily backups, monitoring and certificates go on, and production keeps serving. Closing also ends
    the access you gave before.
  * **Open for a time**: 1, 4 or 24 hours (your provider may offer others), or a number of hours you type; then it
    closes again by itself.
* **Branches**: each branch follows the project unless you give it its own setting, for example production closed
  while development stays open. Each instance shows its status and **Open Odoo**.
* **Access requests**: your provider's team asks before opening something you closed, with a reason and a
  duration. **Approve** lets them in (you may choose other people of their team and a shorter time) and it closes
  again by itself; **Refuse** keeps it closed. You get an e-mail for each request.
* **Who can get in now**: the approved requests and emergency access in use, with **End now**.
* **People you let in**: people of your provider's team who may work here even while it is closed.
* **Locks**: **Lock the project**, or **Lock** on a branch. A lock is as strong as **Closed**: nobody of your
  provider's team can open or change what you locked, super admins included, and nothing is deployed to it
  automatically, whatever the switch says. Unlike the switch, a lock lets nobody else through: not the people you
  let in, not approved requests; only emergency access while you allow it. Only you can unlock it.
* **Emergency access**: allowed by default. If production breaks, one of your provider's super admins can get in
  for a short time (an hour unless they changed it) by writing a reason and typing the branch's or project's name.
  You get an e-mail at once and it shows in red at the top of the project and of your log. Turn it off and nobody of
  your provider can get in while you keep the project closed, even in an emergency.
* **Backups**, when your provider gave them to you: download a copy of your database and files.
* **Odoo updates**, when your provider gave you the right: whether your instances get a newer Odoo by themselves, in
  the maintenance window (**Use the server's setting**, **On** or **Off**; see
  [Odoo updates](#odoo-updates)).
* **Activity log**: everything done in the project: opening and closing, requests and answers, emergencies, and
  every time someone opened data (passwords viewed, shells, backups downloaded, restores), allowed or refused.
  **Access only** keeps the access events; **Export CSV** downloads it (a year at most).

**Confirming by e-mail.** Every major change (opening or closing, locks and unlocks, emergency access on or off,
approving a request, the people you let in) waits until you confirm it: you get an e-mail with a link and a 6-digit
code, and the portal shows **Waiting for your e-mail confirmation** with a field for the code and **Cancel**. Open the
link, or type the code, in the same browser where you asked, within 15 minutes (unless your provider changed it).
Each link and code works once; nothing changes if you do not confirm. Refusing a request and ending someone's access
now happen at once, since they only take access away.

**What the switch protects.** Closing a project stops everyone in the panel, its super admins included, and every
attempt is recorded. It is a control inside the panel: whoever administers the server itself (its root account) can
still reach the data without the panel. For stronger isolation, run your projects on a server of your
own.

### For your team

A project with a client shows **Closed by client** on a closed branch and its instances, and a notice with
**Request access** on the project, the branch and the instance: write why you need it and for how many hours; the
client gets an e-mail and answers in the portal. Super admins also see **Emergency access** while the client allows
it. The project's **Clients** tab lists its clients, the requests and their answers, and the access in use;
administrators add a client there (**Add a client**: an existing client account at once, a new address by e-mail
invitation; the client may be given backups, a shell and **Choose automatic Odoo updates**, there or later) and
take one out. Nobody of your team can lift a client's
closure, change or reset a client's account while it keeps something closed, or add another client to a closed
project. See [Admin guide, Client portal](ADMIN_GUIDE.md#30-client-portal).

---

## 17. Maintenance

When Sudoo.sh plans an update or a restart of your panel, a banner shows at the top of every page, with the time it
starts and a countdown once a time is chosen. Open **Maintenance** to see what is done, why, which instances it works
on and how long it takes.

Super admins and admins choose when it runs: **Tonight**, **This weekend**, the **Default window**, or another time
between its earliest start and its deadline. If nobody chooses, the panel picks the default window and e-mails you.

During the work an instance may restart for a minute or two; visitors see a **Scheduled maintenance** page that opens
Odoo again by itself. Instances are handled one after another, with production last. Automatic Odoo updates run in
the default window too ([Odoo updates](#odoo-updates)). When the work is an update of
Odoo, production and staging instances are backed up first (a backup "before maintenance"); other kinds
of work, such as a restart, take no backup.

**Clients** see the maintenance of their projects under **Maintenance** in the client portal. When the project is
closed or locked, the maintenance skips it unless the client lets it run there. If the provider allows it, the client
can choose the time too. Both are confirmed by e-mail. See [Admin guide, Maintenance windows](ADMIN_GUIDE.md#32-maintenance-windows).

---

## 18. Panel updates

**Updates** in the sidebar (super admins only) shows the version of the panel you run and, when the administrator has
turned on reading the releases (**Settings, Maintenance, Panel updates**; off by default), the latest release and
whether it is a major, minor or patch update. When a newer version appears, every super admin gets one e-mail for it;
nothing is installed by itself. Plan the update for now, the default maintenance window or another time: it then runs
like other maintenance ([section 17](#17-maintenance)). A major update always waits until a super admin confirms it.
See [Admin guide, The Updates page](ADMIN_GUIDE.md#the-updates-page).

## 19. Selling and suggestions

These pages show only to the people who use them:

* **Products** and **Starter data** (in the Workspace menu): the sets of modules your company sells or installs, and
  what a new instance's database starts with ([Products of a branch](#products-of-a-branch),
  [Starter data](#starter-data)).
* **Orders**, **Demos** and **Subscriptions** (the **Selling** menu): customers' orders and their approvals, demo
  bookings and demo instances (two tabs), and the subscriptions with their end dates. When a demo instance is ready,
  the customer gets a **Your demo is ready** e-mail, in English or Arabic.
* **Suggestions**: your company's own people post ideas, vote and comment; leads set the status with a reply. Client
  accounts never see it.

Step by step: [Selling](manual/15-selling.md). For administrators: [Admin guide, Selling](ADMIN_GUIDE.md#37-selling).

## 20. Recovery, ownership and mail checks

* **Restore preview.** Before you restore a backup, the dialog shows when it was taken, the Odoo version then and
  now, the size of the database and files, and the installed modules then and now. The panel checks that the server
  has enough free disk and memory first; when it has not, the restore is refused and the dialog says why.
* **Verified recovery.** A production instance's **Backups** tab shows the **Last verified restore**: the latest
  backup was restored into a temporary instance, checked and deleted again. **Test a restore now** runs one. Your
  administrator chooses how often it runs; each project can change it in **Settings > Lifetimes**.
* **Cutover checklist.** Before you upgrade or move production, tick the steps on the **Upgrade** tab (downtime,
  freezing writes, final backup, checks afterwards, the way back) and save them. The save is in the activity log. Your
  panel may wait for a complete checklist before it upgrades or moves production.
* **Module result of a build.** Each build in a branch's history shows the modules it upgraded and those that failed
  or were skipped, with the view errors and schema warnings, next to the code it deployed.
* **Owner and lifetime.** A staging or development instance's overview shows its exact end date with the time zone
  and its owner. The owner gets the expiry warnings. The owner or a project administrator can change the owner.
* **Who is responsible.** Every instance's overview names its owner, the project's administrators and who to
  contact for support. **Send to support** shows the bundle (versions, recent changes, recent log lines) before it is
  sent, and sends it only after you confirm.
* **Mail.** A production instance's overview shows sent, failed and waiting e-mails and the last error. On a staging
  or development instance, the **Mail** tab can deliver a test e-mail into that instance only, to test aliases and
  ticket routing, when your administrator has switched it on.
* **Handoff.** A project's **Settings** tab downloads a signed handoff pack for another team, and its owner can hand
  the project to someone who already manages it.
