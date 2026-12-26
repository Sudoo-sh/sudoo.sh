"""Putting a branch's products into its instances: the code of each product, its modules, and a restart.

A product's code reaches an instance one of two ways (products/__init__.py, "way"):

    linked      the product's branch is downloaded (latest commit only) into <code>/.sudoo-products/<id>, a folder git
                ignores (.git/info/exclude), and its module folders are added to Odoo's addons_path (addon_paths, called
                by instances/operations.refresh_addons_path)
    submodule   the product's repository is added to the project's repository as a git submodule under
                products/<id> (on the product's branch for the instance's version), committed and pushed, so every
                instance of the branch, and every copy of the repository, has it; module_folders finds it there

What an instance has is kept in its state ("products": the entries of products.plan_entry applied last). `apply` (a job)
compares that with what its branch asks for now and brings the instance there, the way a safe update does: a backup
first (before-update; with UPDATE_STOP_BEFORE_BACKUP Odoo stops before it when modules change), then the code of the
products added, the modules of the products removed uninstalled, their code removed, the modules of the products added installed, and Odoo restarted (a paused instance stays paused). When a step
fails, the code is put back and, when the database was touched, the backup is restored; the job then fails with a
sentence that says so. New instances get their branch's products while they are created (prepare_new).

Submodule changes of one branch are made one at a time (a lock per project and branch): two instances of the branch
applying at once never push twice, the second finds the submodule there already.
"""

from __future__ import annotations

import json
import shutil
from contextlib import nullcontext
from pathlib import Path
from typing import Any

from sudoo import engines, frameworks, products
from sudoo.config import settings
from sudoo.core.jobs import Job, JobError
from sudoo.core.shared import SharedLock
from sudoo.core.shell import capture
from sudoo.core.state import STATE
from sudoo.instances import backups, odoo, store
from sudoo.repos import submodule_guard
from sudoo.repos.gitrepo import git, module_folders

COMPARED = ("way", "address", "branch", "path")
"""An entry whose values differ from the applied one is removed and added again (another branch, another way)."""


def linked_root(name: str) -> Path:
    return store.addons_dir(name) / products.LINKED_FOLDER


def own_folder(folder: Path) -> None:
    """The folder of linked products is the panel's own: JobError when the repository put a file or a link in its place, which
    could lead the panel out of the instance's code."""
    if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
        raise JobError(
            f"The code repository has a file or link named {products.LINKED_FOLDER}, a name the panel keeps for the products "
            "of an instance.",
            hint=f"Remove {products.LINKED_FOLDER} from the repository, push the change and try again.",
        )


def submodule_path(product_id: str) -> str:
    return f"{products.SUBMODULE_FOLDER}/{product_id}"


def applied(name: str) -> list[dict[str, Any]]:
    """The products the instance has (its state)."""
    return [entry for entry in STATE.get(name).get("products") or [] if isinstance(entry, dict) and entry.get("id")]


def wanted(name: str) -> list[dict[str, Any]]:
    """The products the instance's branch asks for now ([] for an instance outside every project)."""
    from sudoo import projects  # late: projects/ imports instances/

    env = store.read_env(name)
    project = projects.get(env.get("PROJECT", ""))
    if project is None or not env.get("GIT_BRANCH") or not frameworks.of(name).supports("modules"):
        return []
    return products.for_branch(project, env["GIT_BRANCH"], env["ODOO_VERSION"])


def addon_paths(name: str) -> list[str]:
    """Odoo's addons_path entries (inside the container) of the instance's linked products: every folder of their
    code that holds modules."""
    root = linked_root(name)
    found: list[str] = []
    for entry in applied(name):
        if entry.get("way") != "linked":
            continue
        folder = root / entry["id"] / (entry.get("path") or "")
        if not folder.is_dir():
            continue
        found += [
            f"{odoo.CUSTOM_ADDONS_MOUNT}/{module_folder.relative_to(store.addons_dir(name))}"
            for module_folder in module_folders(folder)
        ]
    return found


def _ignore(addons: Path) -> None:
    """git leaves linked products out of the repository (never committed, never reported as changes)."""
    exclude = addons / ".git" / "info" / "exclude"
    if not (addons / ".git").is_dir():
        return
    exclude.parent.mkdir(parents=True, exist_ok=True)
    current = exclude.read_text() if exclude.is_file() else ""
    line = f"/{products.LINKED_FOLDER}/"
    if line not in current.splitlines():
        exclude.write_text(current + ("" if current.endswith("\n") or not current else "\n") + line + "\n")


def _download(job: Job, name: str, entry: dict[str, Any]) -> None:
    """The product's branch, latest commit only, into its folder (brought up to date when it is there already)."""
    addons = store.addons_dir(name)
    _ignore(addons)
    folder = linked_root(name) / entry["id"]
    own_folder(folder.parent)
    own_folder(folder)
    job.step(f"Downloading {entry['name']} ({entry['branch']})")
    if (folder / ".git").is_dir():
        job.run(git(folder, "remote", "set-url", "origin", "--", entry["address"]))
        job.run(git(folder, "fetch", "--depth", "1", "origin", entry["branch"]), timeout=900)
        job.run(git(folder, "reset", "--hard", "FETCH_HEAD"))
    else:
        folder.parent.mkdir(parents=True, exist_ok=True)
        job.run(["git", "clone", "--depth", "1", "--branch", entry["branch"], "--", entry["address"], str(folder)],
                timeout=1800)  # fmt: skip
    _require_modules(folder / (entry.get("path") or ""), entry)


def _require_modules(folder: Path, entry: dict[str, Any]) -> None:
    present = {p.name for found in module_folders(folder) for p in found.iterdir() if (p / "__manifest__.py").is_file()}
    present |= {folder.name} if (folder / "__manifest__.py").is_file() else set()
    missing = [module for module in entry.get("modules") or [] if module not in present]
    if missing:
        raise JobError(
            f"{entry['name']}: branch {entry['branch']} has no module {', '.join(missing[:5])}"
            + (f" in {entry['path']}" if entry.get("path") else "")
            + ". Check the product's modules, folder and branch."
        )


def _has_submodule(addons: Path, path: str) -> bool:
    listed = capture(git(addons, "config", "-f", ".gitmodules", "--get-regexp", r"\.path$"))
    return any(line.split(" ", 1)[-1] == path for line in listed.splitlines())


def _push(job: Job, addons: Path, what: str) -> None:
    """Push the commit just made; when GitHub refuses, take it back and fail (the server matches GitHub again)."""
    if not capture(git(addons, "remote", "get-url", "origin")):
        return
    if job.run_unchecked(git(addons, "push"), timeout=300):
        job.run_unchecked(git(addons, "reset", "--hard", "HEAD~1"))
        raise JobError(
            f"The code repository refused {what}. The panel needs write access to the repository (its access key or "
            "the panel's app); the change was undone on the server."
        )


def _branch_lock(name: str) -> SharedLock:
    env = store.read_env(name)
    return SharedLock(f"products-{env.get('PROJECT', '')}-{env.get('GIT_BRANCH', '')}")


def _add_submodule(job: Job, name: str, entry: dict[str, Any]) -> None:
    addons = store.addons_dir(name)
    path = submodule_path(entry["id"])
    job.step(f"Adding {entry['name']} as the submodule {path}")
    with _branch_lock(name):
        if capture(git(addons, "remote", "get-url", "origin")):  # another instance of the branch may have added it
            job.run_unchecked(git(addons, "pull", "--ff-only"), timeout=900)
        if _has_submodule(addons, path):
            submodule_guard.update(job, addons, only=path)
        else:
            home = submodule_guard.home_of(addons)  # refused now rather than at the next update
            submodule_guard.check_scope(entry["address"], home, path)
            job.run(git(addons, "submodule", "add", "-b", entry["branch"], "--", entry["address"], path), timeout=1800)
            submodule_guard.fetch_submodules(job, addons / path, 1, home, f"{path}/")
            job.run(git(addons, "commit", "-m", f"Add product {entry['name']} ({path})"))
            _push(job, addons, f"the submodule of {entry['name']}")
    _require_modules(addons / path / (entry.get("path") or ""), entry)


def _remove_submodule(job: Job, name: str, entry: dict[str, Any]) -> None:
    addons = store.addons_dir(name)
    path = submodule_path(entry["id"])
    job.step(f"Removing the submodule {path} of {entry['name']}")
    with _branch_lock(name):
        if capture(git(addons, "remote", "get-url", "origin")):
            job.run_unchecked(git(addons, "pull", "--ff-only"), timeout=900)
        if not _has_submodule(addons, path):
            return  # removed by another instance of the branch, or never added
        job.run(git(addons, "submodule", "deinit", "-f", "--", path))
        job.run(git(addons, "rm", "-f", "--", path))
        shutil.rmtree(addons / ".git" / "modules" / path, ignore_errors=True)
        job.run(git(addons, "commit", "-m", f"Remove product {entry['name']} ({path})"))
        _push(job, addons, f"the removal of the submodule of {entry['name']}")


def _add(job: Job, name: str, entry: dict[str, Any]) -> None:
    if entry.get("way") == "submodule":
        _add_submodule(job, name, entry)
    else:
        _download(job, name, entry)


def _drop_linked(name: str, entry: dict[str, Any]) -> None:
    if not linked_root(name).is_symlink():  # never through a link out of the instance's code
        shutil.rmtree(linked_root(name) / entry["id"], ignore_errors=True)


def _remove_code(job: Job, name: str, entry: dict[str, Any]) -> None:
    if entry.get("way") == "submodule":
        _remove_submodule(job, name, entry)
    else:
        _drop_linked(name, entry)


def uninstall_script(modules: list[str]) -> str:
    """The odoo shell script that uninstalls `modules` (only those installed); the names are checked module names,
    passed as JSON, never as code."""
    names = json.dumps(sorted(modules))
    return (
        "import json\n"
        f"names = json.loads({names!r})\n"
        "found = env['ir.module.module'].search([('name', 'in', names), ('state', '=', 'installed')])\n"
        "if found:\n"
        "    found.button_immediate_uninstall()\n"
        "env.cr.commit()\n"
    )


def _odoo_stopped(job: Job, name: str) -> None:
    engines.of(name).up(job, name, "db", timeout=300)
    engines.of(name).stop(job, name, "odoo")


def install(job: Job, name: str, modules: list[str], databases: list[str] | None = None) -> None:
    """Install `modules` in every database of the instance (Odoo stopped meanwhile; the caller starts it)."""
    job.step(f"Installing the products' modules ({len(modules)})")
    _odoo_stopped(job, name)
    for db in databases or odoo.databases(name):
        job.run(odoo.run_cmd(name, "-d", db, "-i", ",".join(modules), "--stop-after-init", "--no-http"), timeout=3600)


def _uninstall(job: Job, name: str, modules: list[str]) -> None:
    job.step(f"Uninstalling the modules of the products removed ({len(modules)})")
    _odoo_stopped(job, name)
    for db in odoo.databases(name):
        job.run(odoo.run_cmd(name, "shell", "-d", db, "--no-http"), timeout=3600, input=uninstall_script(modules))


def prepare_new(job: Job, name: str, entries: list[dict[str, Any]]) -> list[str]:
    """While an instance is created (its code is there, its database not yet): the code of its branch's products.
    Returns the modules to install with the others."""
    for entry in entries:
        _add(job, name, entry)
    STATE.update(name, products=entries)
    return list(dict.fromkeys(module for entry in entries for module in entry.get("modules") or []))


def _differs(entry: dict[str, Any], before: dict[str, Any]) -> bool:
    """Another branch, way or folder; for a linked product also a newer commit read since (a submodule's commit is
    the project's repository's business: its own updates move it)."""
    newer = entry.get("way") == "linked" and bool(entry.get("commit")) and entry.get("commit") != before.get("commit")
    return newer or any(entry.get(key) != before.get(key) for key in COMPARED)


def update_available(name: str, product_id: str, commit: str) -> bool:
    """Whether the instance has an older commit of a linked product than the one read last."""
    found = next((e for e in applied(name) if e["id"] == product_id), None)
    return bool(found and commit and found.get("way") == "linked" and found.get("commit") != commit)


def changes(name: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """(wanted now, entries to add, entries to remove) for the instance."""
    now, before = wanted(name), {entry["id"]: entry for entry in applied(name)}
    added = [entry for entry in now if entry["id"] not in before or _differs(entry, before[entry["id"]])]
    kept = {entry["id"] for entry in now} - {entry["id"] for entry in added}
    removed = [entry for product_id, entry in before.items() if product_id not in kept]
    return now, added, removed


def apply(job: Job, name: str) -> None:
    """Bring the instance's products to what its branch asks for now (a job: "Apply products")."""
    from sudoo.instances import operations, sleeping  # late: operations imports this module for addons_path

    now, added, removed = changes(name)
    if not added and not removed:
        STATE.update(name, products=now)
        job.note("The instance already has its branch's products: nothing to change.")
        return
    paused = operations._paused(name)
    with sleeping.after_work(job, name, paused):
        _apply(job, name, now, added, removed, paused)


def _apply(
    job: Job, name: str, now: list[dict[str, Any]], added: list[dict[str, Any]], removed: list[dict[str, Any]],
    paused: bool,
) -> None:  # fmt: skip
    from sudoo.instances import operations

    job.expect(3 + len(added) + len(removed) + bool(added) + bool(removed))
    wanted_modules = {module for entry in now for module in entry.get("modules") or []}
    out = sorted({module for entry in removed for module in entry.get("modules") or []} - wanted_modules)
    new = list(dict.fromkeys(module for entry in added for module in entry.get("modules") or []))
    # the database changes only when modules do. Before the code, not after it as an update: a repository's submodules
    # are pushed, so a backup that fails must come before them
    stop_first = settings.update_stop_before_backup and not paused and bool(out or new)
    with operations._or_as_it_was(job, name) if stop_first else nullcontext():
        if stop_first:
            job.step("Stopping Odoo")
            engines.of(name).stop(job, name, "odoo")
        job.step("Backing up the database and files before changing the products")
        backup = backups.create(job, name, "before-update")
    job.note(f"Backup taken first: {', '.join(path.name for path in backup)}")
    renewed = {entry["id"] for entry in added} & {entry["id"] for entry in removed}  # another branch or way
    downloaded: list[dict[str, Any]] = []
    touched = started = False
    try:
        for entry in removed:
            if entry["id"] in renewed:
                _remove_code(job, name, entry)
        for entry in added:
            _add(job, name, entry)
            downloaded.append(entry)
        if out:
            touched = True
            _uninstall(job, name, out)
        for entry in removed:
            if entry["id"] not in renewed:
                _remove_code(job, name, entry)
        STATE.update(name, products=now)
        operations.refresh_addons_path(job, name)
        if new:
            touched = True
            install(job, name, new)
        if paused:
            job.note("The instance stays paused and has the products when someone opens it.")
        else:
            job.step("Starting Odoo")
            started = True
            operations._start_odoo(job, name, restart=True, strict=True)
    except Exception as error:
        _put_back(job, name, backup, touched, started, downloaded, paused, error)
    names = ", ".join(entry["name"] for entry in added) or "none"
    gone = ", ".join(entry["name"] for entry in removed) or "none"
    job.note(f"Products added: {names}. Products removed: {gone}.")


def _put_back(
    job: Job, name: str, backup: list[Path], touched: bool, started: bool, downloaded: list[dict[str, Any]],
    paused: bool, error: Exception,
) -> None:  # fmt: skip
    """After a failed step: the products downloaded taken out again, the backup restored when the database was
    touched (what was written since Odoo `started` with the products is kept first: instances/undone_state.py), Odoo
    started. Always raises JobError with a sentence for people."""
    from sudoo.core import audit
    from sudoo.instances import operations, undone_state

    job.mark_failure()
    job.write(f"\nChanging the products failed ({error}); putting the instance back.\n")
    problem = ""
    stopped = touched and undone_state.stop(job, name)
    kept = undone_state.keep(job, name, backup, "change") if touched and started else ""
    job.step("Putting the instance back")
    try:
        for entry in downloaded:
            if entry.get("way") != "submodule":
                _drop_linked(name, entry)
        previous = applied(name)
        STATE.update(name, products=[e for e in previous if e["id"] not in {d["id"] for d in downloaded}])
        if touched:
            if not stopped:
                engines.of(name).stop(job, name, "odoo")
            for path in backup:
                found = backups.FILE_RE.match(path.name)
                backups.restore(job, name, {"file": path.name, "db": found["db"] if found else ""})
        if paused:
            operations.refresh_addons_path(job, name)
        else:
            operations._start_odoo(job, name, restart=True, strict=True)
    except Exception as undo_error:  # noqa: BLE001 - said in the job's message, which ends it
        problem = str(undo_error) or type(undo_error).__name__
        job.write(f"Putting the instance back failed: {problem}\n")
    files = ", ".join(path.name for path in backup)
    message = (
        f"Changing the products failed ({error}); the instance was put back"
        + (" from the backup taken first" if touched else "")
        + "."
        if not problem
        else f"Changing the products failed ({error}), and putting the instance back failed too. The backup taken "
        f"first is kept for a restore by hand: {files}."
    )
    message += kept
    audit.record(job.user, None, "products not applied", name, ok=False, detail=message[:500])
    raise JobError(message) from error
