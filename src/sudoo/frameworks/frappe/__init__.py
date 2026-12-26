"""Frappe, which ERPNext runs on (docs/FRAMEWORKS.md). New instances are offered only while FRAPPE_ENABLED is
on. Those that exist go on being managed when it is turned off."""

from __future__ import annotations

import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar

from sudoo.config import memory_bytes
from sudoo.core.jobs import JobError

from ..base import Framework, Heads, Image, Manifest, RepositoryApp, ServerProblem, ServiceRules, ServiceSet, Shell
from ..copies import COPY_OF, SafeCopy
from ..data import Backup, Restore
from ..importing import Incoming, Missing, Versions
from ..update import Installation, Needs, NewCode, Read, Step
from .backup import backup, restore
from .install import address, admin_password, installation
from .layout import BENCH, CACHE_IMAGE, COPYING, DB_IMAGE, IMAGE, PORT, RULES, USER, layout, write_secrets
from .manifest import CAPABILITIES, ID, NAME, RUNS_ON, SITE, VERSIONS
from .needs import needs

if TYPE_CHECKING:
    from sudoo.core.jobs import Job

    from .apps import App

VERSION_KEY = "FRAPPE_VERSION"  # in an instance's .env


def _app(app: App) -> dict[str, str]:
    return {"name": app.name, "url": app.url, "ref": app.ref, "commit": app.commit}


def _sentences(error: JobError) -> str:
    return " ".join(filter(None, (f"{str(error)[0].upper()}{str(error)[1:]}.", error.hint)))


class FrappeFramework(Framework):
    manifest = Manifest(
        id=ID,
        name=NAME,
        runs_on=RUNS_ON,
        # those every instance has; the workers and the scheduler depend on the settings (layout.py), and `setup` ends
        services=("proxy", "web", "live", "cache", "queue", "db"),
        logs=("web", "worker", "worker-short", "worker-long", "scheduler", "live", "proxy", "db"),
        capabilities=CAPABILITIES,
    )

    shells = (
        Shell(
            "shell", "web", USER, folder=BENCH,
            help=(
                (f"bench --site {SITE} list-apps", "The installed apps and their versions"),
                (f"bench --site {SITE} console", "A Python console on this instance's data"),
                (f"bench --site {SITE} clear-cache", "Forget what is cached"),
                (f"bench --site {SITE} doctor", "The background jobs that wait and who works on them"),
            ),
            database_help=((f"bench --site {SITE} mariadb", "SQL on this instance's database, signed in already"),),
        ),
        Shell("console", "web", USER, ("bench", "--site", SITE, "console"), BENCH),
        Shell("database", "web", USER, ("bench", "--site", SITE, "mariadb"), BENCH),
    )  # fmt: skip

    inputs = (IMAGE, DB_IMAGE, CACHE_IMAGE, PORT, COPYING, COPY_OF)
    built_image = IMAGE
    data_services = ("db", "cache", "queue")
    copying_key = COPYING
    port_key = PORT
    settings_prefix, switch = "frappe_", "frappe_enabled"
    # a safe copy of production proves that its data restores; an instance has no branch whose builds could be checked
    health_signals = Framework.health_signals | {"restore_test"}
    disk_folders: ClassVar = {"db": ("db", "/var/lib/mysql"), "files": ("web", f"{BENCH}/sites/{SITE}")}

    import_files = (
        "Upload the files that bench backup --with-files makes: the database (.sql.gz), the public and the private files "
        "(.tar or .tgz) and the site_config backup (.json)."
    )

    @property
    def rules(self) -> tuple[ServiceRules, ...]:
        return RULES

    def offered(self) -> bool:
        return self.settings.frappe_enabled

    def server_problem(self) -> ServerProblem | None:
        from . import server

        return server.problem(self.settings)

    def update_problem(self) -> ServerProblem | None:
        from . import server

        return server.update_problem(self.settings)

    def versions(self) -> list[str]:
        return sorted(self.settings.frappe_versions.split(","), key=VERSIONS.index)

    def images(self, version: str) -> tuple[Image, ...]:
        # not the application's own: it is built from the instance's apps (apps.py), so no registry has it
        return (
            Image(self.settings.frappe_database_image, "the database server"),
            Image(self.settings.frappe_cache_image, "the cache"),
        )

    def services(self, name: str, values: Mapping[str, str]) -> ServiceSet:
        from sudoo.instances import resources, store

        return layout(self.settings, resources.stage_of(name), values, store.folder(name) / "config")

    def memory(self, stage: str) -> int:
        services = layout(self.settings, stage, dict.fromkeys(self.inputs, "0"), Path("/")).services
        return sum(memory_bytes(str(one.limits["mem_limit"])) for one in services if not one.once)

    def needs(self, source: str, paths: Iterable[str], read: Read) -> Needs:
        return needs(source, paths, read)

    def backup(self, name: str, stamp: str) -> Backup:
        return backup(stamp)

    def offered_apps(self, version: str) -> list[dict[str, Any]]:
        from . import code

        return code.offered(version, self.settings)

    def apps_problem(self, apps: Iterable[Mapping[str, str]], version: str) -> str | None:
        from . import code

        try:
            code.named(apps, version, self.settings)
        except JobError as error:
            return _sentences(error)
        return None

    def first_code(self, job: Job, apps: Iterable[Mapping[str, str]], version: str) -> NewCode:
        from . import code

        found = code.first_code(job, apps, version, self.settings)
        return replace(found, values={VERSION_KEY: version, **found.values})

    def prepare(self, config: Path) -> None:
        write_secrets(config)

    def installation(self, env: Mapping[str, str], password: str) -> Installation:
        from . import code

        # the data of a copy brings its apps along
        names = [] if env.get(COPYING) else [app.name for app in code.from_env(env) if app.name != "frappe"]
        return installation(names, password, self.settings.timezone)

    def admin_password(self, password: str) -> tuple[str, Step]:
        return admin_password(password, self.settings.frappe_password_signs_out)

    def address(self, url: str) -> tuple[str, Step]:
        return address(url)

    def new_code(self, job: Job, name: str, env: Mapping[str, str]) -> NewCode | None:
        from . import code

        return code.new_code(job, env, self.version_of(env), self.settings)

    def followed(self, env: Mapping[str, str]) -> list[dict[str, str]]:
        from . import code, follow

        return [_app(app) for app in follow.followed(code.from_env(env), env, self.settings)]

    def followable(self, env: Mapping[str, str]) -> list[str]:
        from . import code, follow

        return [app.name for app in code.from_env(env) if follow.why_not(app) is None]

    def choose_followed(self, env: Mapping[str, str], chosen: Mapping[str, bool]) -> dict[str, str]:
        from . import code, follow

        return {follow.FOLLOW: follow.choose(code.from_env(env), env, chosen)}

    def pushed_target(self, env: Mapping[str, str], heads: Callable[[str, Sequence[str]], Heads]) -> str | None:
        from . import code

        return code.pushed_target(env, self.version_of(env), self.settings, heads)

    def pushed_code(
        self, job: Job, name: str, env: Mapping[str, str], wanted: Callable[[str], bool] = lambda target: True
    ) -> NewCode | None:
        from . import code

        return code.pushed_code(job, env, self.version_of(env), self.settings, wanted)

    def newer_releases(self, env: Mapping[str, str]) -> list[dict[str, Any]]:
        from . import code

        return code.newer_releases(env, self.settings)

    def releases_problem(self, env: Mapping[str, str], releases: Mapping[str, str]) -> str | None:
        from . import code

        try:
            code.moved(code.from_env(env), releases)
        except JobError as error:
            return _sentences(error)
        return None

    def code_at(self, job: Job, env: Mapping[str, str], releases: Mapping[str, str]) -> NewCode | None:
        from . import code

        return code.at_releases(job, env, releases, self.version_of(env), self.settings)

    def same_code(self, env: Mapping[str, str]) -> NewCode:
        from . import code, follow

        apps = code.from_env(env)
        marks = {follow.FOLLOW: env[follow.FOLLOW]} if env.get(follow.FOLLOW) else {}
        return NewCode(
            image=env[IMAGE],
            needs=Needs(),
            target="",
            summary=", ".join(f"{app.name} {app.ref} ({app.commit[:7]})" for app in apps),
            values={VERSION_KEY: env[VERSION_KEY], code.APPS: env[code.APPS], **marks},
        )

    def safe_copy(self, env: Mapping[str, str], stage: str, stamp: str, secrets: Mapping[str, str]) -> SafeCopy:
        from . import code
        from .copying import safe_copy

        return safe_copy([app.name for app in code.from_env(env)], stage, stamp, secrets, self.settings)

    def repository_app(self, paths: Sequence[str], read: Read) -> RepositoryApp:
        from . import repository

        return repository.app_of(paths, read, reserved=self.settings.frappe_offered)

    def branch_problem(self, branch: str) -> str | None:
        from . import repository

        return repository.branch_problem(branch)

    def branch_code(self, job: Job, env: Mapping[str, str], app: str, branch: str) -> NewCode | None:
        from . import code

        return code.on_branch(job, env, app, branch, self.version_of(env), self.settings)

    def migration(self) -> tuple[str, Step]:
        return "web", Step(("bench", "--site", SITE, "migrate"))

    def restore(self, name: str, stamp: str, secrets: Mapping[str, str]) -> Restore:
        return restore(stamp, secrets)

    def import_part(self, file_name: str) -> str | None:
        from . import incoming

        return incoming.part(file_name)

    def import_missing(self, files: Mapping[str, Path], stage: str) -> list[Missing]:
        from . import incoming

        return incoming.missing(files, stage == "production", self.settings)

    def code_versions(self) -> tuple[str, Step, Callable[[str], dict[str, str | None]]]:
        from . import incoming

        return incoming.code_versions()

    def incoming(self, files: Mapping[str, Path], folder: Path, versions: Versions, stage: str, stamp: str) -> Incoming:
        from . import incoming

        return incoming.incoming(files, folder, versions, stage, stamp, self.settings)

    def put_back(self, stamp: str, secrets: Mapping[str, str]) -> SafeCopy:
        from .copying import put_back

        return put_back(stamp, secrets)

    def answers(self, env: Mapping[str, str]) -> bool:
        asked = urllib.request.Request(f"http://127.0.0.1:{int(env[PORT])}/api/method/ping", headers={"Host": SITE})
        try:
            with urllib.request.urlopen(asked, timeout=5) as answer:
                return bool(answer.status == 200)
        except (urllib.error.URLError, OSError):
            return False

    def clean_up_images(self, envs: Iterable[Mapping[str, str]], busy: Callable[[], bool]) -> list[str]:
        from . import images

        return images.clean_up(envs, self.settings, busy)

    def name_with(self, apps: Iterable[str]) -> str:
        return NAME if "erpnext" in apps else RUNS_ON

    def apps_of(self, env: Mapping[str, str]) -> list[dict[str, str]]:
        from . import code

        try:
            return [_app(app) for app in code.from_env(env)]
        except JobError:  # shown only: updating says that the list cannot be read
            return []

    def version_of(self, env: Mapping[str, str]) -> str:
        return env[VERSION_KEY]
