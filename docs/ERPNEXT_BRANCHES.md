# ERPNext projects with branches

**Audience:** developers of the panel.
**Covers:** how an ERPNext project gets the branch workflow an Odoo project has: what works, what does not, the data
model, the slices and the risks. Terms are those of [Frameworks](FRAMEWORKS.md).

## The idea

The project's repository is **one Frappe app at its root**: the customer's own. A branch runs as an instance: Frappe,
ERPNext and the other apps at the releases the project chooses, plus the project's app at that branch's commit. An
instance of a branch is an ordinary ERPNext instance whose `.env` also has `GIT_BRANCH`, so stages, locks, access, deploy windows, history and
the project page find it the way they find an Odoo one. A project without a repository, and an instance without a
branch, go on exactly as before.

Generic code asks for the capability **`repository_app`** and calls the framework's hooks. It never asks which framework
it is.

## What the project page does

| Part of the page | ERPNext | Note |
| :--- | :--- | :--- |
| Branch list, stages, drag to a stage, locks, access, search | yes | |
| Create an instance for a branch | yes | staging starts from a safe copy of production with the branch's code |
| Deleted branches, archive after deletion | yes | |
| Commit of a branch, history, builds, reason of a failure, log, link to the commit | yes | |
| Get latest code | yes | backup, migration, back to the old code when it fails |
| Update after a push, instance for a new branch | built, closed | behind `app_updates.OPEN`, as for every ERPNext instance |
| Compare, merge review, pull request, merge | yes | says whether the data has to be migrated, instead of Odoo modules |
| Checklist before production, use a branch for production | yes | backup first, all put back when it fails |
| Deploy windows, Apply now, Apply at | yes | |
| Rebuild staging from production | yes | the refresh of a safe copy, with the branch's code again |
| Settings: apps and version of new instances | new | Odoo has version and edition there |
| Module checks and lists, tests, demo data, starter data | hidden | made for Odoo's modules |
| Submodules | hidden | the build takes one repository for each app |
| Seamless updates | hidden | an ERPNext instance cannot run twice on one database here |
| Pull request previews, CI guard, code checks, Odoo.sh tools, scheduled staging refresh | hidden | later, or Odoo only |

## Data model

Nothing that exists is renamed or rewritten. A project of a framework with `repository_app` gains one key:

```
"code": {"app": "orchard_packing",          the app in the repository, read from its code
         "supports": ["16"],                the versions its pyproject.toml allows; [] when it does not say
         "version": "16",                   what new instances get
         "apps": [{"name", "url", "ref"}]}  the other apps of new instances, Frappe first
```

`repository` and `repository_id` are the same as for Odoo, and `kind: plain` goes when a repository is connected. An
instance of a branch has `GIT_BRANCH` and, in `FRAPPE_APPS`, the project's app with that branch as its `ref`. The commit
there is the one that runs. Builds stay in `build_history`, with the commit of the project's app.

An existing instance that already runs the app from a branch of the repository becomes that branch's instance when the
repository is connected. Only its `.env` changes: nothing restarts, and `ADDRESS_WITHOUT_BRANCH=true` keeps its public address. Every other
instance stays in the project, listed apart from the branches.

## Hooks

| Hook | Says |
| :--- | :--- |
| `repository_app(paths, read)` | the app at the root of a repository, or why it is none |
| `branch_problem(branch)` | why a branch cannot run as an instance because of its name |
| `branch_code(job, env, app, branch)` | an instance's code with the project's app at the newest commit of a branch, built |

## Slices

1. Connect: check the repository, new project from a repository, connect an existing project.
2. Branches: list, stages, create, deleted branches, settings.
3. History and builds with commits.
4. Get latest code; a push behind the closed switch.
5. Development to staging to production.
6. The demo: Orchard Foods with a made-up repository.

## Risks

* **What a repository says is not trusted.** The app's name has to match `[a-z][a-z0-9_]*`, a branch the pattern of
  `apps.py`, and versions are compared, never passed on. Files are read from a bare copy of the repository; nothing is run before the
  build, which is shut in ([Frameworks, section 7](FRAMEWORKS.md#7-the-engine-after-the-change)).
* **Data cannot be migrated back.** Going to another branch may bring older code. The backup taken before is the way back, and it is
  put back when the change fails.
* **Every commit is an image.** Branches cost disk and build time. The limits for images, the build cache and room on
  the server that exist for ERPNext apply.
* **A staging copy shows production's data.** It needs the same rights as for Odoo, and has no way out of its network.
* **Private repositories** are read through the GitHub App or a deploy key only. No token is stored, and none gets into an image.

## State

All six slices are built. What a project of another framework does was not changed on purpose anywhere; the exceptions are listed
under *Decisions*.

### Decisions

* **One capability, `repository_app`,** opens all of this. Generic code asks for it, never for a framework by its id.
* **A branch's instance is an ordinary instance** with `GIT_BRANCH`. An existing instance on a branch of the app is adopted when the repository
  is connected. Where the instances of one branch are in different stages, only those of the highest are.
* **Staging is a safe copy** with production's other apps and the branch's code of the project's app. Without a production instance it is
  refused, as for Odoo. *Rebuild from production* is the refresh of that copy.
* **The gate for pushes is the one that existed,** `app_updates.OPEN`, still closed. It also holds back instances for new branches. A
  person who makes a branch in the panel's *New branch* dialog gets its instance, because that is not a push.
* **Deploy windows** also hold *Get latest code* and *Change the release* of an instance of a branch, as they hold an update of an Odoo one.
* **Names:** a branch called like a release (`v16.1.0`) cannot run, because a ref of that form means a release everywhere else.
* **Empty repositories** are refused, and none is created for such a project: there is no app in it to read.
* **Refusals** have a code and values, and the web app says them in both languages. The API's sentence is English.
* **Restore tests that run by themselves** leave these instances out. This was wrong before this work: the checks sign in to Odoo and
  read its modules, so a test of an ERPNext production instance could only fail.
* **Four page snapshots changed** (New instance in both languages, and the tabs Domains and Plan of Settings). They are drawn from the demo's data,
  which has one more repository, instance and production branch. No text or element of an Odoo page is different.

### Checks

| Check | Result |
| :--- | :--- |
| Python tests, 8 consecutive parts, as an ordinary user | 6801 passed, 23 skipped, 9 expected failures |
| Web tests, 2 parts | all but one passed; it ran into its 5-second limit while an image was built, and passes alone (2 s, as on main) |
| `npm run check`, `build`, `build:demo`, pre-commit | pass |
| Project page in a browser, demo build, English and Arabic, 1360 px and a phone | nothing sticks out, no Odoo part shows on a branch |
| Real instances, Frappe 16.68 and ERPNext 16.64, a made-up app | pass, see below |

When the Python tests ran in another order, up to four of them failed because of what other files left behind (`test_support_bundle`, `test_ownership`,
`test_built_code`, `test_charged`). Each passes alone and in the normal order. Some did so before this work too.

**The real run** used the panel's own operations on one server with 4 processors: production from `main` (11 minutes, with the first build); a
staging copy of it with the code of `staging`, which adds a form (11 minutes); a new commit brought in by *Get latest code* with its
migration (10 minutes); production switched to `staging`, whose image was there already (54 seconds); and a switch to a branch whose
patch deletes data and then fails. Production then had its code, its branch and its data from before, and the administrator could sign in. The
repository was a folder on that server, the build's network filter was off, and there was no gateway. No page was opened through a public
address. Every commit was a build of about ten minutes there, because `FRAPPE_BUILD_IN_PARTS` was at its default.

### Not tested

* A private repository through the GitHub App or a deploy key with GitHub itself. The code for both is the one Odoo projects use.
* The migration of a staging copy to its branch's code, on a real instance, since it runs while the copy is still kept off (as the
  migration of an import does). The real run above was before that change.
* A push that updates an instance, end to end: its switch is closed. The tests open it for themselves.
* Kubernetes and additional servers: ERPNext does not run there.

### Open

* Opening `app_updates.OPEN`. Then the page needs *Behaviour upon new commits* for these branches (`on_new_commit` is in the API already) and
  the project's automation settings.
* A scheduled refresh of staging works in the API. It is not on the page yet.
* Tests of the app, previews of pull requests, submodules, and going to another major version of ERPNext.
