# Workflow: Connect GitHub and create your first project

[العربية](02-connect-github-first-project.ar.md) · [All workflows](README.md)

**Goal:** let the panel read your code on GitHub, then create a project from a repository.

**Who can do it:** a **super admin** connects GitHub (once). Maintainers and up create projects.

## Steps
1. Open **Code access** in the sidebar (Operations) and click **Connect GitHub**. (Figure 1)
2. Answer **Whose repositories will the instances use?** For a company's code choose **An organisation** and type its name (you must be an owner of that organisation on GitHub). Choose **My personal account** only when the code is in your own account. Click **Continue on GitHub**.
3. GitHub shows the new app already filled in. Press **Create GitHub App**. GitHub brings you back and the panel says "GitHub App created".
4. Click **Install on GitHub**, choose **All repositories** or **Only select repositories**, and press **Install**.
5. Open **Projects** and click **New project**.
6. Under **Repository** either **Link a repository** (choose a connected repository from the list, or paste its address) or **Create a new repository** (the panel creates a new, empty, private repository in an organisation the app is installed on). (Figure 2)
7. Check the project's name and the Odoo version and edition new instances get. Click **Create project**.

## Give a project without a repository one later
A plain project (made with **Plain Odoo**, or for a demo) has no repository. Its first tab, **Instances**, lists its
instances. Under the list choose **Connect a repository**, then type the repository's address. The project becomes that repository's project. Its instances keep running plain Odoo,
as they are, and are listed apart from the branches. New instances and branches of the project come from the
repository. Nothing is deleted. A repository whose branches are named after other Odoo versions than the project's is
refused, and the message says so. A
repository that another project has is refused, and the message names that project. A Workspace's project is never
converted.

## Connect one repository
On **Code access** click **Connect a repository** and paste its address. The same dialog opens with **Connect it** wherever
the panel says that it cannot read a repository.
- **Connect with GitHub:** choose the repository on GitHub and confirm. You come back to **Everything is ready**.
- **Use a deploy key:** when you manage the repository but not its account on GitHub. Step 1: **Copy the key and open GitHub**, paste it, leave **Allow write access** off and click **Add key**. Step 2: copy the address and the secret into the page that opens, choose `application/json` and click **Add webhook**. The panel notices each step by itself. **Do this later** skips step 2.

If you close the page, click **Finish setup** on the repository's line. **Send these steps to a colleague** copies them for someone who has the rights; the secret is not in them.

## Screenshots
From the demo with invented sample data. Nothing shown is a real account.

![Code access, with the connected GitHub App](../images/manual/github-1-access-en.png)

*Figure 1. Code access, with the connected GitHub App. Shown in step 1.*

![New project: link or create a repository](../images/manual/github-2-new-project-en.png)

*Figure 2. New project: link or create a repository. Shown in step 6.*

## What you see when it worked
Code access lists the account under **Installed on** (open **Accounts and settings**). The new project appears on **Projects**. A linked repository's branches are listed at once. A new repository has none until you push a first branch.

## Common problems
- **Create a new repository is refused:** the app lacks the **Administration: write** permission. The page says what to do on GitHub (an owner of the organisation accepts the change), then click **Check again**.
- **A personal account cannot get repositories created by an app.** Create an empty repository on GitHub and link it.
- **The installation does not show:** if you installed on GitHub directly or GitHub did not bring you back, it appears within a minute when you open Code access. **Refresh** reads it at once.
- **Repositories of another account than the app's owner** need a deploy key instead (see the Administrator guide, "Which account should own the app").
- You cannot create projects with a role below maintainer.
