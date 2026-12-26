"""Building the image of an instance's apps (apps.py says which apps and what the image is called).

The panel fetches the exact commit of every app itself, with the access it has to the repository, and gives the build
these local copies. So no token or key gets into the build. That matters: `bench` writes the address of every app it
clones into a log file of the image, and with it a token that is part of the address.

The official recipe is used as it is. It clones what it is told to; here that is a folder which one more stage, before
its first, puts beside the tools it starts from.

In two parts (FRAPPE_BUILD_IN_PARTS): the recipe makes an image of the apps that are at a release, and a second one adds
the apps that follow a branch. A new commit of a branch then changes the second part only. The first comes from the
builder's cache, as long as FRAPPE_BUILD_CACHE_GB has room for it, and both images share its layers.
"""

from __future__ import annotations

import ast
import json
import logging
import re
import shlex
import shutil
import tempfile
import time
from collections.abc import Callable, Collection, Iterable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

from sudoo.config import Settings, memory_bytes
from sudoo.core.build_reasons import URLS, info, reason
from sudoo.core.jobs import CommandFailed, JobError, TimedOut
from sudoo.engines import build_network, docker_build
from sudoo.engines.docker_build import BuiltImage
from sudoo.frameworks.base import NoRoom
from sudoo.repos import change_kind, guarded_git, mirror
from sudoo.repos.submodule_guard import PROTOCOLS

from . import difference
from .apps import RECIPE, RELEASE, SECRET, App, Recipe, app_list, apps_json, build_args, image_ref
from .build_errors import about, called, code_of, explain
from .layout import BENCH
from .manifest import ID, app_info, findings

if TYPE_CHECKING:
    from sudoo.core.jobs import Job

log = logging.getLogger(__name__)

_FULL = re.compile("No space left on device|Disk quota exceeded")

SOURCES = "/opt/sudoo-apps"  # where the copies are during the build; no part of the image
RETRY_SECONDS = 5.0
OFFICIAL = ("frappe", "erpnext")

_STAGE = """\
FROM {base}
ENV {limits}
COPY --chown=frappe:frappe . {folder}
"""

_ADDED = "/home/frappe/sudoo-added"
_SCRIPT = "sudoo-difference.py"  # beside the copies of the apps; no app can be called that

_SOME = """\
FROM {base}{stage}
ENV {limits}
USER frappe
{copies}
"""
"""Like _STAGE, with some of the apps. What git keeps about a download differs from one to the next, so it stays outside
(.dockerignore) and the copies are made repositories again here, for bench to clone: otherwise nothing after this would
ever come from the cache."""

_SECOND = """\
COPY {script} /opt/{script}
RUN --mount=type=bind,from=releases,source={bench},target=/opt/sudoo-before \\
    --mount=type=bind,from=releases,source={bench},target={bench},rw \\
    cd {bench} && touch /tmp/before && cp -a assets sites/assets && \\
    {install} && \\
    find apps -mindepth 2 -name .git -prune -exec rm -rf {{}} + && \\
    find . ! -type l -cnewer /tmp/before -exec chmod g=u {{}} + && \\
    rm -rf assets && cp -r sites/assets assets && rm -rf sites/assets && \\
    python3 /opt/{script} /opt/sudoo-before {bench} {added}

FROM releases
USER root
RUN --mount=type=bind,from=added,source={added},target=/opt/sudoo-added \\
    cd {bench} && xargs -0 -r rm -rf -- < /opt/sudoo-added/removed
COPY --from=added --chown=frappe:0 {added}/files/ {bench}/
USER frappe
"""
"""The apps of the second part, installed into the bench of the first as the recipe installs its own. Writing to that
bench changes nothing of the first image: only what differs afterwards is added to it (difference.py). The files get
their rights in the order of the recipe: the group may write to the bench, and not to the copy of the assets."""


def _node_memory(settings: Settings) -> int:
    """In MB, for each Node process: several run at once, and what is not Node's heap needs the rest of the build's."""
    return settings.frappe_build_node_memory_mb or max(
        512, memory_bytes(settings.frappe_build_memory) * 2 // 5 // 1024**2
    )


def build_limits(settings: Settings) -> dict[str, str]:
    """How long uv, pip and yarn wait for a download that does not move, how often they try again, and how much Node and
    the build tools take: left alone, ERPNext's pages need more than FRAPPE_BUILD_MEMORY. The first stage sets them, so
    the recipe's build stage has them and the image does not."""
    seconds, again = settings.frappe_download_timeout_seconds, str(settings.frappe_download_retries)
    threads = str(settings.frappe_build_threads)
    return {
        "NODE_OPTIONS": f"--max-old-space-size={_node_memory(settings)}",
        **dict.fromkeys(("RAYON_NUM_THREADS", "TOKIO_WORKER_THREADS", "GOMAXPROCS"), threads),
        "UV_HTTP_TIMEOUT": str(seconds),
        "UV_HTTP_RETRIES": again,
        "PIP_DEFAULT_TIMEOUT": str(seconds),
        "PIP_RETRIES": again,
        "YARN_NETWORK_TIMEOUT": str(seconds * 1000),
    }


def check_refs(apps: Iterable[App], settings: Settings) -> None:
    """Frappe and ERPNext from a release only (FRAPPE_RELEASES_ONLY): between releases their version branches hold
    commits that cannot be built, some with merge conflicts in them. Raises JobError."""
    for app in app_list(apps):
        if settings.frappe_releases_only and app.name in OFFICIAL and not RELEASE.fullmatch(app.ref):
            raise JobError(
                f"{app.name}: {app.ref} is not a release",
                hint=f"Choose a release of {app.name}, for example v16.68.0, and not a branch.",
                info=info(about(app, "not_a_release", release=app.ref)),
            )


# ------------------------------------------------------------------ fetching


def fetch(job: Job, url: str, commit: str, folder: Path, branch: str, settings: Settings) -> None:
    """One commit of a repository in `folder`, on a local branch called `branch`. A download that stops moving is ended
    and tried again (FRAPPE_DOWNLOAD_TIMEOUT_SECONDS, FRAPPE_DOWNLOAD_RETRIES)."""
    git = ["git", "-C", str(folder), *PROTOCOLS]
    folder.mkdir(parents=True)
    job.run([*git, "init", "--quiet"], timeout=60)
    fetch_commit(job, url, commit, folder, settings)
    job.run([*git, "checkout", "--quiet", "-B", branch, "FETCH_HEAD"], timeout=600)


class NotDownloaded(JobError):
    """The code of an app could not be fetched, or not be stored."""


def fetch_commit(job: Job, url: str, commit: str, folder: Path, settings: Settings) -> None:
    """Download one more commit into the repository in `folder`; nothing there changes."""
    seconds = settings.frappe_download_timeout_seconds
    # the recipe's address is the administrator's own; the others somebody typed in
    ours = url == settings.frappe_recipe_repository
    slow = ["-c", "http.lowSpeedLimit=1", "-c", f"http.lowSpeedTime={seconds}"]

    def fetched() -> bool:
        try:
            allowed = PROTOCOLS if ours else guarded_git.options(url, settings.frappe_app_allowed_hosts)
        except guarded_git.NotReached as error:
            job.write(f"{error}\n")
            return False
        git = ["git", "-C", str(folder), *allowed]
        command = [*git, *slow, "fetch", "--quiet", "--depth", "1", "--no-tags", "--", url, commit]
        return job.run_unchecked(mirror.as_read(url, command), timeout=settings.frappe_build_timeout_minutes * 60) == 0

    for left in range(settings.frappe_download_retries, -1, -1):
        start = len(job.log)
        if fetched():
            break
        if _FULL.search("".join(job.log[start:])):  # trying again does not help, and it is not the connection
            raise NotDownloaded(
                f"the code of {folder.name} could not be stored",
                hint="There is no room for it on the server's disk. Delete instances or backups that are no longer "
                "needed, then try again.",
                info=info(reason("disk")),
            )
        if not left:
            raise NotDownloaded(
                f"the code of {folder.name} could not be downloaded",
                hint="The log says why. Check the server's internet connection and its access to the repository.",
                info=info(reason("download") if ours else reason("app_download", app=folder.name)),
            )
        time.sleep(RETRY_SECONDS)


def read_file(folder: Path, path: str) -> str | None:
    """A text file of a fetched repository; None for one that is not there or not read: a link, or a file larger than
    CODE_CHECK_MAX_FILE_KB."""
    try:
        return None if ".." in Path(path).parts else change_kind.read_file(folder, path)
    except change_kind.NotRead:
        return None


def required_apps(hooks: str) -> tuple[str, ...]:
    """The apps an app's hooks.py asks for (`required_apps`), by name: "frappe/erpnext" is erpnext."""
    try:
        tree = ast.parse(hooks)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return ()
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "required_apps" for t in node.targets
        ):
            names = [n.value for n in ast.walk(node.value) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
            return tuple(name.split("@")[0].rstrip("/").rsplit("/", 1)[-1].removesuffix(".git") for name in names)
    return ()


def check_sources(apps: Iterable[App], sources: Path) -> None:
    """Refuse a set of apps that cannot work together, before a long build. Raises JobError with every reason."""
    chosen = {app.name: app for app in app_list(apps)}
    names, found = list(chosen), {}
    wrong: list[tuple[str, dict[str, str]]] = []
    for name in names:
        folder = sources / name
        hooks = read_file(folder, f"{name}/hooks.py")
        if hooks is None:
            text = f"{name} is not a Frappe app: it has no {name}/hooks.py."
            wrong.append((text, reason("not_an_app", app=name, file=f"{name}/hooks.py")))
            continue
        # bench would download a missing one by itself, in a version nobody chose
        wrong += [
            (f"{name} needs the app {other}, which is not in the list.", reason("app_needed", app=name, other=other))
            for other in required_apps(hooks) if other not in names
        ]  # fmt: skip
        found[name] = app_info(name, read_file(folder, f"{name}/__init__.py"), read_file(folder, "pyproject.toml"))
    if "frappe" in found:
        wrong += findings(found)
    if wrong:
        raise JobError("the apps do not fit together", hint=" ".join(dict.fromkeys(text for text, _ in wrong)),
                       info=info(*(_with_urls(one, chosen) for _, one in wrong)))  # fmt: skip


def _with_urls(one: dict[str, str], chosen: Mapping[str, App]) -> dict[str, str]:
    """A refusal with the branch or release of its app, and the repositories of the apps it names."""
    named = [chosen[name] for name in (one.get("app", ""), one.get("other", "")) if name in chosen]
    return one | {"app": called(named[0]) if named else "frappe", URLS: " ".join(app.url for app in named)}


# ------------------------------------------------------------------ building


def network(settings: Settings) -> build_network.Filter | None:
    """What a build may reach (FRAPPE_BUILD_NETWORK), None: whatever this server can. Raises JobError on a server that
    cannot keep a build away from its own network."""
    from sudoo.instances import integrity  # late: it uses the frameworks

    if settings.frappe_build_network == "open":
        return None
    if not integrity.isolated_networks():
        log.warning("Frappe images are not built: FRAPPE_BUILD_NETWORK=filtered needs Docker 28 or later")
        raise JobError(
            "the build was not started: this server's software is too old to keep it away from the server's own network",
            hint="An administrator can update it (the admin guide says to which version), or allow builds without this "
            "protection with the setting FRAPPE_BUILD_NETWORK.",
        )
    return build_network.Filter(
        ports=settings.frappe_build_ports,
        allowed=settings.frappe_build_allowed_hosts,
        only=settings.frappe_build_only_hosts,
        image=settings.frappe_build_exit_image,
        setting="FRAPPE_BUILD_NETWORK",
    )


def definition(
    recipe: Recipe, apps: Iterable[App], recipe_folder: Path, sources: Path, secret: Path, settings: Settings
) -> dict[str, Any]:
    """What to build, for engines/docker_build.py."""
    apps = app_list(apps)
    if settings.frappe_build_in_parts and (added := second_part(apps)):
        return _in_parts(recipe, apps, added, recipe_folder, sources, secret, settings)
    args = build_args(recipe, apps) | {"FRAPPE_PATH": f"{SOURCES}/frappe"}
    base = f"frappe/build:{args['FRAPPE_BRANCH']}"  # the first stage of the recipe starts from it
    limits = _limits(settings)
    return {
        "group": {"default": {"targets": ["image"]}},
        "target": {
            "sources": {
                "context": str(sources),
                "dockerfile-inline": _STAGE.format(base=base, folder=SOURCES, limits=limits),
            },
            "image": {
                "context": str(recipe_folder),
                "dockerfile": RECIPE,
                "contexts": {base: "target:sources"},
                "args": args,
                "labels": _labels(apps),
                "secret": [f"type=file,id={SECRET},src={secret}"],
                "tags": [image_ref(recipe, apps)],
            },
        },
    }


def _limits(settings: Settings) -> str:
    return " ".join(f"{key}={value}" for key, value in build_limits(settings).items())


def _labels(apps: Iterable[App]) -> dict[str, str]:
    return {
        docker_build.LABEL_FRAMEWORK: ID,
        "sh.sudoo.frappe.apps": json.dumps({app.name: app.commit for app in apps}, sort_keys=True),
    }


def second_part(apps: Iterable[App]) -> tuple[App, ...]:
    """The apps added to an image of the others: those that follow a branch. Empty when Frappe itself does,
    since everything else is built on it."""
    apps = app_list(apps)
    if not RELEASE.fullmatch(apps[0].ref):
        return ()
    return tuple(app for app in apps if not RELEASE.fullmatch(app.ref))


def _word(text: str) -> str:
    return shlex.quote(text)


def _copies(apps: Iterable[App]) -> str:
    """The lines that put these apps into a stage, each a repository with one commit on its branch or release."""
    found = []
    for app in apps:
        folder = f"{SOURCES}/{app.name}"
        found.append(f"COPY --chown=frappe:frappe {app.name} {folder}")
        found.append(
            f"RUN cd {folder} && git init -q && git checkout -q -b {_word(app.ref)} && git add -A -f . && "
            "git config user.name Sudoo && git config user.email sudoo@localhost && "
            "GIT_AUTHOR_DATE=2000-01-01T00:00:00Z GIT_COMMITTER_DATE=2000-01-01T00:00:00Z git commit -q -m copy"
        )
    return "\n".join(found)


def _in_parts(
    recipe: Recipe,
    apps: tuple[App, ...],
    added: tuple[App, ...],
    recipe_folder: Path,
    sources: Path,
    secret: Path,
    settings: Settings,
) -> dict[str, Any]:
    first = tuple(app for app in apps if app not in added)
    (sources / ".dockerignore").write_text("**/.git\n")
    shutil.copyfile(difference.__file__, sources / _SCRIPT)
    secret.write_text(apps_json(first, SOURCES))
    args = build_args(recipe, first) | {"FRAPPE_PATH": f"{SOURCES}/frappe"}
    base, limits = f"frappe/build:{args['FRAPPE_BRANCH']}", _limits(settings)
    install = " && ".join(f"bench get-app --branch {_word(app.ref)} {SOURCES}/{app.name}" for app in added)
    second = _SOME.format(base=base, stage=" AS added", limits=limits, copies=_copies(added)) + _SECOND.format(
        script=_SCRIPT, bench=BENCH, install=install, added=_ADDED
    )
    return {
        "group": {"default": {"targets": ["image"]}},
        "target": {
            "sources": {
                "context": str(sources),
                "dockerfile-inline": _SOME.format(base=base, stage="", limits=limits, copies=_copies(first)),
            },
            "releases": {
                "context": str(recipe_folder),
                "dockerfile": RECIPE,
                "contexts": {base: "target:sources"},
                "args": args,
                "secret": [f"type=file,id={SECRET},src={secret}"],
            },
            "image": {
                "context": str(sources),
                "dockerfile-inline": second,
                "contexts": {"releases": "target:releases"},
                "labels": _labels(apps),
                "tags": [image_ref(recipe, apps)],
            },
        },
    }


def ensure(
    job: Job,
    recipe: Recipe,
    apps: Iterable[App],
    settings: Settings,
    inspect: Callable[[Path], None] | None = None,
) -> str:
    """The reference of the image with these apps, built first when this server does not have it. `inspect`: given the
    folder with the code of every app before a build; what it raises stops the build. An image that is there already does
    not need the code: when that cannot be downloaded, `inspect` is not finished and the image is used all the same."""
    apps = app_list(apps)
    check_refs(apps, settings)
    reference = image_ref(recipe, apps)
    if docker_build.present(reference):
        job.write(f"The image with these apps is on this server already: {reference}\n")
        if inspect is not None:
            _look(job, apps, settings, inspect)
        return reference
    reach = network(settings)  # before anything is downloaded
    with tempfile.TemporaryDirectory(prefix="sudoo-frappe-") as temporary:
        work = Path(temporary)
        sources, recipe_folder, secret = work / "apps", work / "recipe", work / "apps.json"
        sources.mkdir()
        _fetch_all(job, apps, sources, settings)
        check_sources(apps, sources)
        if inspect is not None:
            inspect(sources)
        fetch(job, settings.frappe_recipe_repository, recipe.version, recipe_folder, "recipe", settings)
        shutil.rmtree(recipe_folder / ".git")
        secret.write_text(apps_json(apps, SOURCES))
        try:
            docker_build.build(
                job,
                definition(recipe, apps, recipe_folder, sources, secret, settings),
                [work],
                memory=settings.frappe_build_memory,
                # with a limit of its own, Node takes no more however much the build may take
                memory_setting="FRAPPE_BUILD_MEMORY"
                + (", and FRAPPE_BUILD_NODE_MEMORY_MB with it" if settings.frappe_build_node_memory_mb else ""),
                cache_gb=settings.frappe_build_cache_gb,
                timeout=settings.frappe_build_timeout_minutes * 60,
                timeout_setting="FRAPPE_BUILD_TIMEOUT_MINUTES",
                stall=settings.frappe_build_stall_minutes * 60,
                network=reach,
                ready=lambda: _still_needed(reference, settings),
                explain=lambda log: explain(log, apps),
            )
        except _BuiltMeanwhile:
            job.write(f"The image with these apps was built meanwhile, for another instance: {reference}\n")
    _check_image(reference, [app.name for app in apps])
    return reference


def _fetch_all(job: Job, apps: Iterable[App], sources: Path, settings: Settings) -> None:
    for app in apps:
        with code_of(app):
            fetch(job, app.url, app.commit, sources / app.name, app.ref, settings)


def _look(job: Job, apps: Iterable[App], settings: Settings, inspect: Callable[[Path], None]) -> None:
    """Let `inspect` see the code of an image that needs no build."""
    with tempfile.TemporaryDirectory(prefix="sudoo-frappe-") as temporary:
        try:
            _fetch_all(job, apps, Path(temporary), settings)
            inspect(Path(temporary))
        except (NotDownloaded, CommandFailed, TimedOut) as error:
            job.write(f"What changed could not be looked at ({error}), so its data is migrated to be safe.\n")


class _BuiltMeanwhile(Exception):
    """Another instance needed the same image, and its build came first."""


def _still_needed(reference: str, settings: Settings) -> None:
    """Asked when it is a build's turn: whether there is something to build, and room for it."""
    from . import server

    if docker_build.present(reference):
        raise _BuiltMeanwhile
    if problem := server.update_problem(settings):
        raise NoRoom(problem)


def _check_image(reference: str, wanted: list[str]) -> None:
    """An image with other apps than asked for is removed: bench resolves what apps require on its own."""
    listed = docker_build.docker(
        "run", "--rm", "--network", "none", "--memory", "256m", "--entrypoint", "cat", reference,
        "/home/frappe/frappe-bench/sites/apps.txt",
    )  # fmt: skip
    if listed.returncode != 0 or sorted(listed.stdout.split()) != sorted(wanted):
        docker_build.remove(reference)
        raise JobError(
            "the image does not have the apps it was built for",
            hint=f"Expected {', '.join(wanted)}; found {', '.join(listed.stdout.split()) or 'none'}.",
        )


# ------------------------------------------------------------------ cleaning up


def removable(images: Iterable[BuiltImage], used: Collection[str], settings: Settings, now: float) -> list[str]:
    """The images to remove: no instance uses them, they are older than FRAPPE_IMAGES_KEEP_HOURS, and they are not
    among the newest FRAPPE_IMAGES_KEEP_UNUSED of the unused ones, which are kept to go back to."""
    unused = sorted((one for one in images if one.reference not in used), key=lambda one: one.created, reverse=True)
    oldest = now - settings.frappe_images_keep_hours * 3600
    return [one.reference for one in unused[settings.frappe_images_keep_unused :] if one.created < oldest]


def clean_up(
    envs: Iterable[Mapping[str, str]], settings: Settings, busy: Callable[[], bool] = lambda: False
) -> list[str]:
    """Remove the images that are not needed any more; those that were. `envs`: the .env of every instance of the
    server, stopped ones included, and the code of every backup that is kept with its own. `busy`: whether another job
    may be about to use an image that no .env names yet; then nothing is removed."""
    used = {env[IMAGE_KEY] for env in envs if env.get(IMAGE_KEY)}
    there = docker_build.built(ID)
    removed: list[str] = []
    for reference in removable(there, used, settings, time.time()):
        if busy():
            return removed
        if docker_build.remove(reference):
            removed.append(reference)
    left = [one for one in there if one.reference not in removed]
    return removed + _make_room(left, used, settings, busy)


def _make_room(
    images: Iterable[BuiltImage], used: Collection[str], settings: Settings, busy: Callable[[], bool]
) -> list[str]:
    """Remove the oldest unused images until all take no more than FRAPPE_IMAGES_MAX_GB; which those were."""
    if not settings.frappe_images_max_gb:
        return []
    made_of = {one.reference: docker_build.layers(one.reference) for one in images}
    known = {reference: layers for reference, layers in made_of.items() if layers}
    if len(known) < len(made_of):
        log.warning("The size of an image could not be read, so none is removed to make room.")
        return []
    removed = []
    for one in sorted(images, key=lambda one: one.created):
        if docker_build.disk_space(known.values()) <= settings.frappe_images_max_gb * 1000**3 or busy():
            break
        if one.reference not in used and docker_build.remove(one.reference):
            removed.append(one.reference)
            del known[one.reference]
    return removed


IMAGE_KEY = "FRAPPE_IMAGE"
"""The key of an instance's .env with the image it runs."""
