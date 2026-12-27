"""An import of a site made elsewhere, on real ERPNext instances: into a development instance, where it must be as safe as
a copy of production; into production, where its saved passwords must stay readable; files that must be refused; an
import that fails, after which everything must be as it was; and going back.

Not a test file: started by hand, with an empty ODOO_ROOT and Docker:

    ODOO_ROOT=<empty folder> FRAPPE_ENABLED=true uv run python -m tests.erpnext_import <image with ERPNext> [<older>]

The image is one with Frappe v16.68.0 and ERPNext v16.64.0. <older>: an image with an older ERPNext, of which a site is
made with bench alone, as on any server, or a folder with a backup of an older site, made with `bench backup
--with-files`. It is imported and migrated at the end; of a folder only the user "Administrator" is asked for.

Everything goes through the panel's own operations. Only the build of the image is replaced, by the
one given, and what is made to fail. The secrets in it are invented on every run. The helpers are those of
erpnext_refresh.py.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import secrets
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from typing import Any

import tests.erpnext_refresh as real  # first: it says how the panel is set up
from tests.erpnext_refresh import DEV, LIVE, SITE, do, docker, expect, inside, say, sql, web

from sudoo import engines
from sudoo.config import settings
from sudoo.core.jobs import JOBS, Job
from sudoo.frameworks import frappe
from sudoo.frameworks.copies import COPY_OF
from sudoo.frameworks.data import unseal
from sudoo.frameworks.frappe.layout import CACHE_IMAGE, DB_IMAGE
from sudoo.frameworks.importing import IMPORTED
from sudoo.frameworks.update import Step
from sudoo.instances import backups, built_code, gateway, imports, integrity, monitor, operations, site_import, store

real.APPS.pop("payments")
OLD = "old"
real.PROJECTS[OLD] = "sudoo-check-old"  # so that it is removed with the others
REDIS = ("cache", "queue", "socketio")
CONFIG = f"sites/{SITE}/site_config.json"
CARD, MAIL = f"card-{secrets.token_hex(12)}", f"mail-{secrets.token_hex(12)}"
PASSWORD = f"Pw-{secrets.token_urlsafe(16)}"
WHO = "asked@example.com"

MAKE = f"""
frappe.get_doc({{"doctype": "User", "email": "{WHO}", "first_name": "Asked", "send_welcome_email": 0}}).insert()
from frappe.utils.password import update_password
update_password("{WHO}", "{PASSWORD}")
frappe.get_doc({{"doctype": "ToDo", "description": "from the old server /* ' \\\\ ; */ ﷽"}}).insert()
frappe.get_doc({{"doctype": "Webhook", "name": "old hook", "webhook_doctype": "ToDo", "webhook_docevent": "on_update", "enabled": 1,
    "request_url": "https://example.com/hook", "request_method": "POST"}}).insert()
from frappe.utils.password import set_encrypted_password
set_encrypted_password("Email Account", "Old", "{CARD}", "password")
from frappe.utils.file_manager import save_file
save_file("open.txt", b"for everybody", None, None, is_private=0)
save_file("closed.txt", b"for some", None, None, is_private=1)
print("ok")
"""
READ = (
    "from frappe.utils.password import get_decrypted_password\n"
    'print(get_decrypted_password("Email Account", "Old", "password", raise_exception=False))'
)


def take_backup(name: str, folder: Path) -> dict[str, Path]:
    """`bench backup --with-files`, as on any server, and its files by the parts they are."""
    made = f"/home/frappe/frappe-bench/sites/{SITE}/private/backups"
    docker("exec", web(name), "sh", "-c", f"rm -rf {made}/*")
    ran = docker("exec", web(name), "bench", "--site", SITE, "backup", "--with-files")
    if ran.returncode:
        raise RuntimeError(ran.stderr[-500:])
    docker("cp", f"{web(name)}:{made}/.", str(folder))
    return parts(folder)


def parts(folder: Path) -> dict[str, Path]:
    found = {}
    for path in sorted(folder.iterdir()):
        if part := frappe.FrappeFramework(settings).import_part(path.name):
            found[part] = path
    return found


def upload(name: str, files: dict[str, Path]) -> dict[str, str]:
    """The files in pieces, as the web app sends them."""
    ids = {}
    for part, path in files.items():
        meta = imports.start(name, "check", path.name, path.stat().st_size)
        with path.open("rb") as file:
            while piece := file.read(imports.CHUNK_SIZE):
                meta = imports.append(meta, meta["received"], piece)
        ids[part] = meta["id"]
    return ids


def bring(title: str, name: str, files: dict[str, Path], production: bool = False) -> None:
    do(title, site_import.import_site, name, name, upload(name, files), "check", production)


def refused(title: str, name: str, files: dict[str, Path], says: str) -> None:
    try:
        bring(title, name, files)
    except site_import.JobError as error:
        expect(f"{title}: refused, with the reason", says in str(error), error)
    else:
        expect(f"{title}: refused", False, "it was imported")


def scheduler(name: str, to: str) -> None:
    docker("exec", web(name), "bench", "--site", SITE, f"{to}-scheduler")


def timed_jobs(name: str) -> bool:
    text = "SELECT value FROM tabSingles WHERE doctype='System Settings' AND field='enable_scheduler';"
    return sql(name, text) == [["1"]]


def config(name: str) -> dict[str, Any]:
    found: dict[str, Any] = json.loads(docker("exec", web(name), "cat", CONFIG).stdout)
    return found


def signs_in(name: str, user: str, password: str) -> bool:
    port = store.read_env(name)["FRAPPE_PORT"]
    said = subprocess.run(
        ["curl", "-sS", "-m", "20", "-o", "/dev/null", "-w", "%{http_code}", "--data-urlencode", f"usr={user}",
         "--data-urlencode", "pwd@-", f"http://127.0.0.1:{port}/api/method/login"],
        input=password, capture_output=True, text=True,
    ).stdout  # fmt: skip
    return said == "200"


def reads(name: str, path: str) -> str:
    port = store.read_env(name)["FRAPPE_PORT"]
    return subprocess.run(
        ["curl", "-sS", "-m", "20", f"http://127.0.0.1:{port}{path}"], capture_output=True, text=True
    ).stdout


def only_its_own_database(name: str) -> None:
    """What the user who writes the rows of a dump may do, whatever is in it."""
    user = config(name).get("db_user") or config(name)["db_name"]
    grants = " ".join(row[0] for host in sql(name, f"SELECT Host FROM mysql.user WHERE User='{user}';")
                      for row in sql(name, f"SHOW GRANTS FOR '{user}'@'{host[0]}';"))  # fmt: skip
    beyond = [word for word in (" FILE", "SUPER", "WITH GRANT OPTION", "ON *.* TO") if word in grants.replace(
        "GRANT USAGE ON *.* TO", "")]  # fmt: skip
    expect("the site's database user has rights in its own database only", not beyond and "ON `" in grants, beyond)


def with_sql(files: dict[str, Path], folder: Path, text: str) -> dict[str, Path]:
    """The same backup with `text` before the end of its database."""
    database = next(path for part, path in files.items() if part.endswith(".sql.gz"))
    bad = folder / "bad-database.sql.gz"
    before, end, after = gzip.decompress(database.read_bytes()).rpartition(b"-- Dump completed")
    bad.write_bytes(gzip.compress(before + text.encode() + end + after, 1))
    return {part: bad if path == database else path for part, path in files.items()}


def check(older: str) -> None:
    with tempfile.TemporaryDirectory() as temporary:
        folder = Path(temporary)
        (folder / "old").mkdir()
        do("create production", operations.create, LIVE, real.plan_of(LIVE))
        do("create development", operations.create, DEV, real.plan_of(DEV, stage="development"))
        for name in (LIVE, DEV):
            real.find_database(name)
        made = inside(LIVE, MAKE)
        expect("the old site has data", made.endswith("ok"), made[-600:])
        docker("exec", web(LIVE), "bench", "--site", SITE, "set-config", "mail_password", MAIL)
        docker("exec", web(LIVE), "bench", "--site", SITE, "set-config", "-p", "max_file_size", "7340032")
        for name in (LIVE, DEV):  # a new instance has them off
            scheduler(name, "enable")
        key = config(LIVE)["encryption_key"]
        files = take_backup(LIVE, folder / "old")
        expect("bench made four files", len(files) == 4, files)

        into_development(files, folder)
        into_production(files, key)
        if older:
            given = Path(older).is_dir()
            from_an_older_version(Path(older) if given else older_backup(older, folder / "older"), made_here=not given)

        passwords = store.admin_password(DEV), store.admin_password(LIVE)
        stopped_and_deleted(files)

    written = "".join("".join(log) for log in real.logs)
    secrets_ = (CARD, MAIL, PASSWORD, key, *passwords)
    expect("no secret in the logs of the jobs", not any(value in written for value in secrets_))
    expect("no upload is left", not list(imports.folder().iterdir()))
    do("delete production", operations.delete, LIVE, LIVE, False, True)


def into_development(files: dict[str, Path], folder: Path) -> None:
    real.note(DEV, "written here before")
    inside(
        DEV, 'from frappe.utils.file_manager import save_file\nsave_file("own.txt", b"own", None, None, is_private=0)'
    )
    held, had = real.notes(DEV), config(DEV)

    for title, text, says in (
        ("a command of the client", "\\! touch /tmp/ran\n", "nothing that bench backup writes"),
        ("another database", "DROP DATABASE mysql;\n", "nothing that bench backup writes"),
        ("a definer", "/*!50003 CREATE*/ /*!50017 DEFINER=`root`@`%`*/ /*!50003 TRIGGER `t` */;;\n", "a trigger"),
        ("a file", "INSERT INTO `tabToDo` VALUES\n(LOAD_FILE('/etc/passwd'));\n", "plain values"),
    ):
        refused(title, DEV, with_sql(files, folder, text), says)
    expect("after the refusals it is as it was", real.notes(DEV) == held and config(DEV) == had)

    framework = frappe.FrappeFramework
    migration = framework.migration
    framework.migration = lambda self: ("web", Step(("sh", "-c", "exit 1")))  # type: ignore[method-assign]
    try:
        bring("an import that fails", DEV, files)
    except site_import.JobError as error:
        expect("the instance was put back", "put back to what it held" in str(error.hint), (error, error.hint))
    else:
        expect("the import was made to fail", False)
    finally:
        framework.migration = migration  # type: ignore[method-assign]
    real.find_database(DEV)
    expect("its data is back", real.notes(DEV) == held, real.notes(DEV))
    expect("its files are back, and only they", reads(DEV, "/files/own.txt") == "own"
           and "for everybody" not in reads(DEV, "/files/open.txt"))  # fmt: skip
    expect("its timed jobs are on again", timed_jobs(DEV))
    expect("its configuration is back", config(DEV) == had, set(config(DEV)) ^ set(had))
    real.reaches(DEV, True, "after a failed import")

    back_after_a_cut(files, held, had)

    bring("import into development", DEV, files)
    real.find_database(DEV)
    expect("it has the data of the old site, to the character", "from the old server /* ' \\\\ ; */ ﷽" in real.notes(DEV),
           real.notes(DEV))  # fmt: skip
    expect("nothing of its own is left", "before" not in real.notes(DEV))
    expect("it has the files", reads(DEV, "/files/open.txt") == "for everybody"
           and docker("exec", web(DEV), "cat", f"sites/{SITE}/private/files/closed.txt").stdout == "for some"
           and reads(DEV, "/files/own.txt") != "own")  # fmt: skip
    for step, counts in real.left_on(DEV).items():
        if step != "sign_ins":
            # without the payments app there is nothing to switch off for them
            expect(f"it has it off: {step}", (bool(counts) or step == "payments") and not any(counts), counts)
    real.reaches(DEV, False, "after the import")
    now = config(DEV)
    expect("no key and no password of the old server", "mail_password" not in now and CARD not in real.dump(DEV)
           and now.get("encryption_key") == had.get("encryption_key") and now["max_file_size"] == 7340032)  # fmt: skip
    expect("it sends no e-mail and runs no timed jobs", now["mute_emails"] == 1 and now["pause_scheduler"] == 1)
    expect("the administrator has the panel's password", signs_in(DEV, "Administrator", store.admin_password(DEV)))
    expect("the others keep theirs", signs_in(DEV, WHO, PASSWORD))
    env = store.read_env(DEV)
    expect("it has no mark, and says where its data is from", not env["FRAPPE_COPYING"] and env[COPY_OF] == IMPORTED)
    expect("nothing was changed by hand", not integrity.findings(DEV), integrity.findings(DEV))
    only_its_own_database(DEV)

    do("roll back", operations.rollback, DEV, DEV)
    real.find_database(DEV)
    expect("its own data, files and configuration are back", real.notes(DEV) == held
           and reads(DEV, "/files/own.txt") == "own" and config(DEV) == had)  # fmt: skip
    expect("its timed jobs are on after the rollback", timed_jobs(DEV))
    real.reaches(DEV, True, "after the rollback")


def cut_off(files: dict[str, Path]) -> None:
    """The panel is stopped when the data was replaced and not yet migrated."""
    framework = frappe.FrappeFramework
    migration = framework.migration

    def stopped(self: Any) -> Any:
        raise KeyboardInterrupt

    framework.migration = stopped  # type: ignore[method-assign]
    try:
        bring("an import that is cut off", DEV, files)
    except KeyboardInterrupt:
        pass
    finally:
        framework.migration = migration  # type: ignore[method-assign]


def back_after_a_cut(files: dict[str, Path], held: str, had: dict[str, Any]) -> None:
    cut_off(files)
    for what, work in (("start", operations.wake), ("restart", operations.restart), ("backup", operations.backup)):
        try:
            work(real.job_on(DEV, what), DEV)
        except site_import.JobError as error:
            expect(f"after an import that was cut off: no {what}", "not finished" in str(error), error)
        else:
            expect(f"after an import that was cut off: no {what}", False, "it was done")
    ran = real.services_of(DEV)
    expect("only what holds the data runs", ran <= real.DATA, ran)
    do("roll back what was cut off", operations.rollback, DEV, DEV)
    real.find_database(DEV)
    expect("it is as it was before", real.notes(DEV) == held and config(DEV) == had)


def stopped_and_deleted(files: dict[str, Path]) -> None:
    """An import that was cut off, of an instance that runs all the same: the regular check stops it, and what it held
    before outlives its deletion."""
    say("---- an instance of an unfinished import runs, and is deleted")
    real.note(DEV, "the last state")
    do("a daily backup", operations.backup, DEV, DEV, "daily")
    cut_off(files)
    last = backups.last_state(DEV)
    assert last and last["kind"] == "before-restore", last
    path, secrets_folder = settings.backups_dir / last["file"], built_code.secrets_folder()
    content, kept_apart = hashlib.sha256(path.read_bytes()).hexdigest(), unseal(last["file"], secrets_folder)
    expect("the last state has secrets", bool(kept_apart))
    later = time.time() + (settings.rollback_hours + 1) * 3600
    expired = [backup["file"] for backup in backups.expired_snapshots(later)]
    expect("the last state does not expire", last["file"] not in expired, expired)

    # as the automatic repair of versions before 3.18.0 could start it: past the panel's own refusal
    up = real.busy(lambda job, name: engines.of(name).up(job, name, timeout=900))
    up(real.job_on(DEV, "start it all the same"), DEV)
    ran = real.services_of(DEV)
    expect("its application runs", {"web", "worker"} <= ran, ran)  # no timed jobs in development
    threading.Thread(target=monitor.run_forever, daemon=True).start()
    began = time.time()
    while time.time() - began < 120 and not any(job.finished for job in stops()):
        time.sleep(1)
    say(f"    stopped after {time.time() - began:.0f} s")
    done = [(job.status, " ".join(str(note) for note in job.notes)) for job in stops()]
    expect("the regular check stopped it, and says why", len(done) == 1 and done[0][0] == "success"
           and "import into this instance was not finished" in done[0][1], done)  # fmt: skip
    ran = real.services_of(DEV)
    expect("what holds its data runs on, and nothing else", ran == real.DATA, ran)
    time.sleep(50)  # two more looks
    expect("it stays so", real.services_of(DEV) == real.DATA and len(stops()) == 1, real.services_of(DEV))
    expect("it has its mark", site_import.cut_off(DEV) and integrity.unfinished(DEV))
    expect("a visit is told that it is off", gateway.wake_decision(DEV)[0] == "off")

    by_hand = {found["file"] for found in backups.of_instance(DEV, ("manual", "deletion"))}
    title = "delete the instance of the unfinished import"
    job = real.job_on(DEV, title)
    real.busy(operations.delete)(job, DEV)
    left = [found for found in backups.of_instance(DEV) if found["file"] not in by_hand]
    names = [(found["kind"], found["file"]) for found in left]
    expect("one backup is left, as its deletion backup", [kind for kind, _ in names] == ["deletion"], names)
    file = left[0]["file"]
    path = settings.backups_dir / file
    expect("it is the last state, to the byte", hashlib.sha256(path.read_bytes()).hexdigest() == content
           and left[0]["created"] == last["created"])  # fmt: skip
    expect("it is whole, and its secrets can be read", built_code.is_whole(file)
           and unseal(file, secrets_folder) == kept_apart and not unseal(last["file"], secrets_folder))  # fmt: skip
    with zipfile.ZipFile(path) as archive:
        database = gzip.decompress(archive.read("database.sql.gz"))
    expect("it has what was written last before the import", b"the last state" in database)
    expect("the job names it", file in str(job.notes), job.notes)
    expect("nothing of the instance runs", not store.exists(DEV) and not real.containers(DEV), real.containers(DEV))


def stops() -> list[Job]:
    return [job for job in list(JOBS.values()) if job.instance == DEV and job.action == built_code.STOP_IMPORT]


def into_production(files: dict[str, Path], key: str) -> None:
    """Back into the instance it was made of, which lost its key and got other data in between."""
    text = f'import json; p="{CONFIG}"; c=json.load(open(p)); c["encryption_key"]="{"A" * 43}="; json.dump(c, open(p, "w"))'
    docker("exec", web(LIVE), "env/bin/python", "-c", text)
    real.note(LIVE, "written later")
    scheduler(LIVE, "disable")
    bring("import into production", LIVE, files, True)
    real.find_database(LIVE)
    expect("production has the data", "from the old server" in real.notes(LIVE) and "later" not in real.notes(LIVE))
    expect("production has the key, and reads what was saved", config(LIVE)["encryption_key"] == key
           and inside(LIVE, READ) == CARD)  # fmt: skip
    expect("its timed jobs are on, as on the old server", timed_jobs(LIVE))
    expect("nothing was switched off", sql(LIVE, "SELECT enabled FROM tabWebhook;") == [["1"]])
    expect("people sign in", signs_in(LIVE, WHO, PASSWORD)
           and signs_in(LIVE, "Administrator", store.admin_password(LIVE)))  # fmt: skip
    real.reaches(LIVE, True, "after the import")
    kept = [backup["kind"] for backup in backups.of_instance(LIVE)]
    expect("the state before is kept", kept == ["before-restore"], kept)


def older_backup(image: str, folder: Path) -> Path:
    """The backup of a site of `image`, on a server the panel has nothing to do with."""
    project = real.PROJECTS[OLD]
    label, password = ("--label", f"com.docker.compose.project={project}"), secrets.token_hex(16)
    env = store.read_env(DEV)

    def run(service: str, *words: str) -> None:
        place = ("--network", project, "--network-alias", service, "--name", f"{project}-{service}-1")
        ran = docker("run", "-d", *label, *place, *words)
        if ran.returncode:
            raise RuntimeError(ran.stderr[-500:])

    def bench(*words: str) -> None:
        ran = docker("exec", web(OLD), *words)
        if ran.returncode:
            raise RuntimeError(f"{words[:4]}: {(ran.stdout + ran.stderr)[-1500:].replace(password, '***')}")

    began = time.time()
    docker("network", "create", *label, project)
    run("db", "-e", f"MARIADB_ROOT_PASSWORD={password}", env[DB_IMAGE], "--character-set-server=utf8mb4",
        "--collation-server=utf8mb4_unicode_ci", "--skip-character-set-client-handshake")  # fmt: skip
    run("cache", env[CACHE_IMAGE])
    run("web", image, "sleep", "infinity")
    asked = 'for i in $(seq 60); do mariadb-admin -h127.0.0.1 -uroot -p"$MARIADB_ROOT_PASSWORD" ping && exit; sleep 2; done; exit 1'
    ready = docker("exec", f"{project}-db-1", "sh", "-c", asked)
    expect("the old server's database answers", ready.returncode == 0, ready.stderr[-300:])
    bench("sh", "-c", "ls -1 apps > sites/apps.txt")
    for key, value in {"db_host": "db", **{f"redis_{one}": "redis://cache:6379" for one in REDIS}}.items():
        bench("bench", "set-config", "-g", key, value)
    bench("bench", "new-site", SITE, "--mariadb-user-host-login-scope=%", "--db-root-password", password,
          "--admin-password", secrets.token_urlsafe(16), "--install-app", "erpnext")  # fmt: skip
    made = inside(OLD, MAKE)
    expect("the older site has data", made.endswith("ok"), made[-600:])
    folder.mkdir()
    take_backup(OLD, folder)
    say(f"== an older site and its backup: {time.time() - began:.0f} s", [path.name for path in folder.iterdir()])
    return folder


def from_an_older_version(folder: Path, made_here: bool) -> None:
    bring("import of an older site", DEV, parts(folder))
    real.find_database(DEV)
    versions = sql(DEV, "SELECT app_name, app_version FROM `tabInstalled Application` ORDER BY idx;")
    expect("it was migrated", versions[0] == ["frappe", real.APPS["frappe"][1:]], versions)
    expect(
        "it is off as well", not any(any(counts) for step, counts in real.left_on(DEV).items() if step != "sign_ins")
    )
    real.reaches(DEV, False, "after the import of an older site")
    expect("the administrator signs in", signs_in(DEV, "Administrator", store.admin_password(DEV)))
    if made_here:
        expect("it has the older site's data and files", "from the old server" in real.notes(DEV)
               and reads(DEV, "/files/open.txt") == "for everybody", real.notes(DEV))  # fmt: skip
        expect("the older site's users keep their passwords", signs_in(DEV, WHO, PASSWORD))
        expect("no secret of the older site", CARD not in real.dump(DEV))


if __name__ == "__main__":
    began = time.time()
    real.check = lambda image: check(sys.argv[2] if len(sys.argv) > 2 else "")
    code = real.main(sys.argv[1])
    say(f"{time.time() - began:.0f} s")
    sys.stdout.flush()
    os._exit(code)  # the panel's threads run on
