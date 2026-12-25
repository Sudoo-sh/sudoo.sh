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
| `branch_apps(code, url, branch)` | the apps of a new instance of a branch |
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
