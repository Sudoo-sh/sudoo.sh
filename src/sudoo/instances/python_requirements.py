"""The Python libraries an instance's code asks for in its requirements.txt files, installed for that instance only,
as Odoo.sh does on every build.

Where they go: into the instance's own odoo-data volume (/var/lib/odoo, the home of Odoo's user), never into the
Odoo image, so nothing is shared with another instance and nothing is lost when the container is recreated.

    /var/lib/odoo/.local/sudoo-requirements/<key>/     one folder per set of requirements, installed with
                                                       `pip install --user` (PYTHONUSERBASE pointing there)
    /var/lib/odoo/.local/lib/python3.X/site-packages/  Python's user site (the Terminal's own pip installs go here)
        sudoo-requirements.pth                         one line that adds the active <key> folder to sys.path

<key> is a hash of the requirements (every file, in order) and of the Odoo image the instance runs (pinned by
digest), so a build whose files and image did not change installs nothing. The newest folder and the one before it
are kept (an update that is put back finds its libraries there); older ones are removed.

The steps, one function each, so another kind of start (a second Odoo container that takes over without downtime)
can call them for its own code:

    collect(addons)        the requirements.txt files of a checkout: the repository's root, every folder of Odoo
                           modules (submodules too) and every module folder
    check(addons, files)   the files as one requirements text, after the panel's rules (REQUIREMENTS_PINNED_ONLY,
                           REQUIREMENTS_REQUIRE_HASHES, REQUIREMENTS_ALLOW, REQUIREMENTS_DENY); an include (-r) is
                           read from the repository, editable and local installs are refused
    prepare(job, name, addons)
                           all of the above, then the installation in a one-off container of the instance, without
                           changing what the running Odoo uses: returns a Prepared (what the container needs)
    activate(job, name, prepared)
                           make the instance's Odoo use it from its next start (the .pth file, written at once)
    apply(job, name)       what a build or a code update calls: prepare() and activate() of the instance's own code
                           when INSTALL_PYTHON_REQUIREMENTS (or the project's branch) says so
    ensure_site(job, name) Python's user site exists before Odoo starts (once per Odoo image): Python only puts it on
                           sys.path at start when the folder exists, and then a library installed later from the
                           Terminal can be imported without a restart

With REQUIREMENTS_PROTECT_SYSTEM (the default), the versions of the libraries in the Odoo image are given to pip as
constraints: pip may add libraries, never replace one Odoo ships. A failure (pip's error, the time limit
INSTALL_PYTHON_REQUIREMENTS_TIMEOUT_SECONDS, more than INSTALL_PYTHON_REQUIREMENTS_MAX_MB) fails the step with pip's
log in the build; the files the running Odoo uses are not touched.

Docker engine only. On the Kubernetes engine nothing is installed yet: a build looks which libraries are missing there
(missing()) and its result names them, and an instance whose code needs missing ones is not moved there
(refuse_move(), ENGINE_MOVE_WITHOUT_LIBRARIES).
"""

from __future__ import annotations

import hashlib
import os
import re
import shlex
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from sudoo import engines
from sudoo.config import settings
from sudoo.core.hints import has_panel_hint, panel_hint
from sudoo.core.jobs import Job, JobError
from sudoo.core.state import STATE
from sudoo.instances import store

FILE = "requirements.txt"
HOME = "/var/lib/odoo"
STORE = f"{HOME}/.local/sudoo-requirements"
PTH = "sudoo-requirements.pth"
MAX_FILE_BYTES = 256 * 1024  # one requirements file
MAX_TEXT_BYTES = 512 * 1024  # all of them together
MAX_INCLUDE_DEPTH = 5
_SKIP = {".git", "node_modules", "__pycache__", ".venv", "venv"}
_MAX_DEPTH = 6  # folders below the repository's root looked into

# pip options a requirements file may carry: where packages come from and how they are chosen. Anything else
# (editable installs, constraints files, a different target) is refused, so the panel decides where they go.
_OPTIONS_ALLOWED = (
    "-i", "--index-url", "--extra-index-url", "--no-index", "-f", "--find-links", "--trusted-host", "--pre",
    "--prefer-binary", "--only-binary", "--no-binary",
)  # fmt: skip
_INCLUDE = ("-r", "--requirement")
_NAME = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)")
_EGG = re.compile(r"#egg=([A-Za-z0-9][A-Za-z0-9._-]*)")
_PINNED = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*(\[[^\]]*\])?\s*===?\s*[A-Za-z0-9.!+*_-]+\s*(;.*)?$")

# Prints name==version of every library installed in the image itself (never the instance's own folders under
# /var/lib/odoo): pip's constraints, so it can add libraries but never replace one Odoo ships. Versions pip cannot
# read (a distribution's own suffix) are left out.
CONSTRAINTS_PY = """\
import importlib.metadata as m, os, re, sys
home = os.path.realpath(os.path.expanduser("~"))
paths = [p for p in sys.path if p and "-packages" in p and os.path.isdir(p)
         and not os.path.realpath(p).startswith(home + os.sep)]
found = {}
for d in m.distributions(path=paths):
    name, version = d.metadata["Name"], (d.version or "").split("+")[0]
    if not name or name.lower() == "pip":
        continue
    if re.fullmatch(r"\\d+(\\.\\d+)*((a|b|rc)\\d+)?(\\.post\\d+)?(\\.dev\\d+)?", version):
        found.setdefault(re.sub(r"[-_.]+", "-", name).lower(), name + "==" + version)
if found:
    print("\\n".join(sorted(found.values())))
"""

_QUOTED_CONSTRAINTS = CONSTRAINTS_PY.replace("'", "'\"'\"'")  # inside a single-quoted sh word

# Runs in a one-off container of the instance, as Odoo's user. $1 the mode (install, activate, both, site), $2 the
# key ("none": no requirements), $3 1 to protect the image's libraries, $4 the size limit in MB, $5 1 to require
# hashes. The requirements come on stdin (never on the command line: an index address may carry a password).
SCRIPT = f"""\
set -u
mode=$1 key=$2 protect=$3 max_mb=$4 hashes=$5
store={STORE}
site_dir=$(python3 -c 'import site; print(site.getusersitepackages())') || exit 1
mkdir -p "$site_dir" || exit 1
[ "$mode" = site ] && exit 0
pth="$site_dir/{PTH}"
target="$store/$key"
if [ "$mode" != activate ] && [ "$key" != none ]; then
    cat > /tmp/sudoo-requirements.txt
    if [ -f "$target/.done" ]; then
        echo "The same Python requirements are installed already: nothing to download."
    else
        mkdir -p "$store" && rm -rf "$target.partial" || exit 1
        set -- -r /tmp/sudoo-requirements.txt
        if [ "$protect" = 1 ]; then
            python3 -c '{_QUOTED_CONSTRAINTS}' > /tmp/sudoo-image-libraries.txt || exit 1
            set -- "$@" -c /tmp/sudoo-image-libraries.txt
        fi
        [ "$hashes" = 1 ] && set -- "$@" --require-hashes
        if ! PYTHONUSERBASE="$target.partial" PIP_BREAK_SYSTEM_PACKAGES=1 python3 -m pip install --user \\
            --no-cache-dir --disable-pip-version-check --no-warn-script-location --progress-bar off "$@"; then
            rm -rf "$target.partial"
            exit 1
        fi
        size=$(du -sm "$target.partial" | cut -f1)
        if [ "$size" -gt "$max_mb" ]; then
            rm -rf "$target.partial"
            echo "Sudoo.sh: The Python requirements take $size MB, more than the $max_mb MB allowed \\
(INSTALL_PYTHON_REQUIREMENTS_MAX_MB). Nothing was changed for the running instance."
            exit 3
        fi
        touch "$target.partial/.done" && mv "$target.partial" "$target" || exit 1
        echo "Python requirements installed ($size MB)."
    fi
fi
[ "$mode" = install ] && exit 0
previous=$(sed -n "s|.*$store/\\([0-9a-f]*\\)/.*|\\1|p" "$pth" 2>/dev/null | head -n 1)
if [ "$key" = none ]; then
    rm -f "$pth"
else
    [ -f "$target/.done" ] || {{ echo "These Python requirements are not installed." >&2; exit 1; }}
    lib=$(PYTHONUSERBASE="$target" python3 -c 'import site; print(site.getusersitepackages())') || exit 1
    printf "import site; site.addsitedir('%s')\\n" "$lib" > "$pth.new" && mv "$pth.new" "$pth" || exit 1
fi
if [ -d "$store" ]; then
    for folder in "$store"/*; do
        [ -e "$folder" ] || continue
        name=${{folder##*/}}
        [ "$name" = "$key" ] || [ "$name" = "$previous" ] || rm -rf "$folder"
    done
fi
exit 0
"""


# Reads requirement lines (as check() returns them) and prints one line for each library that is not there, or not in a
# version the code accepts. A version that cannot be read counts as fine: only what is surely missing is named.
MISSING_PY = """\
import importlib.metadata as m, re, sys
try:
    from packaging.requirements import Requirement
except ImportError:
    try:
        from pip._vendor.packaging.requirements import Requirement
    except ImportError:
        Requirement = None
for line in sys.stdin:
    line = re.split(r"\\s+--", line.strip())[0].strip()
    if not line or line[0] in "#-":
        continue
    wants = None
    try:
        asked = Requirement(line)
        if asked.marker and not asked.marker.evaluate():
            continue
        name, wants = asked.name, asked.specifier
    except Exception:
        found = re.search(r"#egg=([\\w.-]+)", line) or re.match(r"([\\w.-]+)[^:/;]*$", line)
        if not found:
            continue
        name = found[1]
    try:
        there = m.version(name)
    except m.PackageNotFoundError:
        print("Missing library: " + name)
        continue
    try:
        fits = not wants or wants.contains(there, prereleases=True)
    except Exception:
        fits = True
    if not fits:
        print("Missing library: " + name + " (the code asks for " + str(wants) + ", " + there + " is there)")
"""
MISSING_LINE = re.compile(r"^Missing library: (.+)$", re.M)
# $1 "image": only what the Odoo image has counts, not what was installed in the instance's own files
MISSING_SCRIPT = f"""\
[ "$1" = image ] && export PYTHONNOUSERSITE=1
exec python3 -c {shlex.quote(MISSING_PY)}
"""


class Refused(ValueError):
    """A requirements file breaks one of the panel's rules; the message names the file, the line and the rule."""


@dataclass(frozen=True, slots=True)
class Prepared:
    """A set of requirements installed in an instance's volume: what its Odoo container needs to use them."""

    key: str  # "none": the code has no requirements
    files: tuple[str, ...]  # the requirements files, relative to the repository's root
    text: str  # the requirements as pip got them
    folder: str  # where they are installed, inside the container ("" for none)

    @property
    def empty(self) -> bool:
        return self.key == "none"


# --------------------------------------------------------------------------- reading the code


def collect(addons: Path) -> list[str]:
    """The requirements.txt files of a checkout (paths relative to `addons`, sorted): the root's, those of every
    folder that holds Odoo modules (submodules included) and those of every module folder."""
    found: set[str] = set()
    root = addons.resolve()
    base_depth = len(root.parts)

    def add(path: Path) -> None:
        if path.is_file() and not path.is_symlink() and root in path.resolve().parents:
            found.add(path.relative_to(addons).as_posix())

    add(addons / FILE)
    for dirpath, dirnames, filenames in _walk(addons):
        folder = Path(dirpath)
        if "__manifest__.py" in filenames:
            add(folder / FILE)  # a module folder
            dirnames[:] = []
            continue
        if any((folder / d / "__manifest__.py").is_file() for d in dirnames):
            add(folder / FILE)  # a folder of modules (a submodule's root, an addons folder)
        if len(folder.resolve().parts) - base_depth >= _MAX_DEPTH:
            dirnames[:] = []
    return sorted(found, key=lambda p: (p.count("/"), p))


def _walk(addons: Path) -> Iterator[tuple[str, list[str], list[str]]]:
    for dirpath, dirnames, filenames in os.walk(addons):
        dirnames[:] = sorted(d for d in dirnames if d not in _SKIP and not d.startswith("."))
        yield dirpath, dirnames, filenames


def _names(text: str) -> set[str]:
    return {_normal(part) for part in text.split(",") if part.strip()}


def _normal(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name.strip()).lower()


def _logical_lines(text: str) -> list[tuple[int, str]]:
    """(line number, text) of each requirement line: comments removed, continued lines (a trailing \\) joined."""
    lines: list[tuple[int, str]] = []
    pending, start = "", 0
    for number, raw in enumerate(text.splitlines(), 1):
        line = re.sub(r"(^|\s)#.*$", "", raw).rstrip()
        if not pending:
            start = number
        if line.endswith("\\"):
            pending += line[:-1] + " "
            continue
        line = (pending + line).strip()
        pending = ""
        if line:
            lines.append((start, line))
    if pending.strip():
        lines.append((start, pending.strip()))
    return lines


def check(addons: Path, files: list[str]) -> str:
    """The requirements of `files` (relative to `addons`) as one text for pip, each file under a comment that names
    it; raises Refused when a line breaks a rule."""
    allow, deny = _names(settings.requirements_allow), _names(settings.requirements_deny)
    out: list[str] = []
    seen: set[str] = set()
    root = addons.resolve()

    def read(relative: str, depth: int) -> None:
        path = (addons / relative).resolve()
        if root not in path.parents or not path.is_file():
            raise Refused(f"{relative}: the file is not in the repository.")
        if path.stat().st_size > MAX_FILE_BYTES:
            raise Refused(f"{relative}: the file is larger than {MAX_FILE_BYTES // 1024} KB.")
        text = path.read_text(encoding="utf-8", errors="replace")
        out.append(f"# {relative}")
        for number, line in _logical_lines(text):
            where = f"{relative} (line {number})"
            words = line.split()
            option = words[0].split("=", 1)[0]
            if option in _INCLUDE:
                included = words[1] if len(words) > 1 and "=" not in words[0] else words[0].partition("=")[2]
                if depth >= MAX_INCLUDE_DEPTH:
                    raise Refused(f"{where}: too many requirements files include each other.")
                read((Path(relative).parent / included).as_posix(), depth + 1)
                continue
            if option.startswith("-"):
                if option not in _OPTIONS_ALLOWED:
                    raise Refused(
                        f"{where}: the option {option} is not accepted here (editable installs, constraints and "
                        "other targets are decided by the panel)."
                    )
                if line not in seen:
                    seen.add(line)
                    out.append(line)
                continue
            _check_requirement(where, line, allow, deny)
            if line not in seen:
                seen.add(line)
                out.append(line)

    for relative in files:
        read(relative, 0)
    text = "\n".join(out) + "\n"
    if len(text.encode()) > MAX_TEXT_BYTES:
        raise Refused(f"The requirements files are larger than {MAX_TEXT_BYTES // 1024} KB together.")
    return text


def _check_requirement(where: str, line: str, allow: set[str], deny: set[str]) -> None:
    requirement, _, options = line.partition(" --")
    requirement = requirement.strip()
    if requirement.startswith((".", "/", "~", "file:")) or re.match(r"^[A-Za-z]:\\", requirement):
        raise Refused(f"{where}: a local path ({requirement[:60]}) cannot be installed; name a package instead.")
    url = "://" in requirement
    found = _EGG.search(requirement) if url and " @ " not in requirement else _NAME.match(requirement)
    name = _normal(found[1]) if found else ""
    if not name:
        raise Refused(f"{where}: no package name could be read in {requirement[:60]!r}.")
    if name in deny:
        raise Refused(f"{where}: {name} may not be installed on this panel (REQUIREMENTS_DENY).")
    if allow and name not in allow:
        raise Refused(f"{where}: {name} is not in the packages this panel allows (REQUIREMENTS_ALLOW).")
    if settings.requirements_pinned_only and (url or not _PINNED.match(requirement)):
        raise Refused(f"{where}: {name} needs an exact version, such as {name}==1.2.3 (REQUIREMENTS_PINNED_ONLY).")
    if settings.requirements_require_hashes and "hash=" not in options:
        raise Refused(f"{where}: {name} needs its --hash=sha256:... (REQUIREMENTS_REQUIRE_HASHES).")


def key_of(text: str, image: str) -> str:
    """The folder name of a set of requirements: changes when the files or the Odoo image change."""
    protect = "protect" if settings.requirements_protect_system else "open"
    return hashlib.sha256(f"{image}\n{protect}\n{text}".encode()).hexdigest()[:24]


# --------------------------------------------------------------------------- the instance


def enabled(name: str) -> bool:
    """Whether builds of instance `name` install its requirements: its project's branch option, else the panel's
    INSTALL_PYTHON_REQUIREMENTS."""
    env = store.read_env(name)
    if env.get("PROJECT"):
        from sudoo import projects  # late: projects/ reads instances' files through this package
        from sudoo.projects import build_options

        project = projects.get(env["PROJECT"])
        if project is not None:
            return bool(build_options.effective(project, env.get("GIT_BRANCH", ""))["python_requirements"])
    return bool(settings.install_python_requirements)


def _image(name: str) -> str:
    env = store.read_env(name)
    return engines.named(engines.kind_of(env)).odoo_image(env)


def _command(name: str, mode: str, key: str) -> list[str]:
    engine = engines.of(name)
    command = engine.pip_cmd if key != "none" and mode in ("install", "both") else engine.script_cmd
    flags = [
        "1" if settings.requirements_protect_system else "0",
        str(int(settings.install_python_requirements_max_mb)),
        "1" if settings.requirements_require_hashes else "0",
    ]
    return command(name, SCRIPT, "sudoo-requirements", mode, key, *flags)


def _run(job: Job, name: str, mode: str, prepared: Prepared) -> None:
    """Run the script; a failure fails the step with an explanation (pip's own lines stay in the log above it)."""
    started = len(job.log)
    try:
        job.run(
            _command(name, mode, prepared.key),
            timeout=settings.install_python_requirements_timeout_seconds,
            input=prepared.text if mode in ("install", "both") and not prepared.empty else None,
        )
    except JobError as error:
        written = "".join(job.log[started:])
        if not has_panel_hint(written):
            if "took too long" in f"{error} {written}":
                job.write(panel_hint(TIMEOUT.format(seconds=settings.install_python_requirements_timeout_seconds)))
            elif "(constraint)" in written:
                job.write(panel_hint(PROTECTED))
            else:
                job.write(panel_hint(PIP_FAILED))
        raise


PIP_FAILED = (
    "pip could not install the Python requirements of the code (its lines above say which package and why). The "
    "running instance was not changed. Fix requirements.txt and push again."
)
PROTECTED = (
    "A requirement asks for another version of a library the Odoo image already has, and the panel keeps those as "
    "they are (REQUIREMENTS_PROTECT_SYSTEM). Ask for the version Odoo has, or no version. The running instance was "
    "not changed."
)
TIMEOUT = (
    "Installing the Python requirements took longer than {seconds} seconds "
    "(INSTALL_PYTHON_REQUIREMENTS_TIMEOUT_SECONDS). The running instance was not changed."
)


def _read(job: Job, name: str, addons: Path) -> Prepared:
    """The requirements of the checkout `addons` checked by the panel's rules, and their key (nothing installed)."""
    files = collect(addons)
    if not files:
        return Prepared("none", (), "", "")
    try:
        text = check(addons, files)
    except Refused as refusal:
        job.write(f"Refused requirement: {refusal}\n")
        job.write(panel_hint(f"{refusal} The running instance was not changed."))
        raise JobError(str(refusal)) from refusal
    job.write("Python requirements from: " + ", ".join(files) + "\n")
    key = key_of(text, _image(name))
    return Prepared(key, tuple(files), text, f"{STORE}/{key}")


def prepare(job: Job, name: str, addons: Path) -> Prepared:
    """Install the requirements of the checkout `addons` for instance `name` (in a one-off container of it), without
    changing what its running Odoo uses; a set installed already is not installed again. Raises JobError (with
    the reason in the log) when a rule refuses a line or pip fails. activate() then makes Odoo use it."""
    prepared = _read(job, name, addons)
    if not prepared.empty:
        _run(job, name, "install", prepared)
    return prepared


def activate(job: Job, name: str, prepared: Prepared) -> None:
    """Make instance `name`'s Odoo use `prepared` from its next start (a running Odoo keeps what it loaded)."""
    _run(job, name, "activate", prepared)
    _record(name, prepared)


def _record(name: str, prepared: Prepared) -> None:
    STATE.update(name, python_requirements={"key": prepared.key, "files": list(prepared.files)},
                 python_site=_image(name))  # fmt: skip


def missing(job: Job, name: str, where: str = "instance") -> list[str]:
    """The libraries the code of instance `name` asks for that are not there: in the instance, or (`where` "image")
    in the Odoo image alone. Nothing runs for code without requirements. Raises JobError when it cannot tell."""
    addons = store.addons_dir(name)
    files = collect(addons)
    if not files:
        return []
    try:
        text = check(addons, files)
    except Refused as refusal:
        raise JobError(str(refusal)) from refusal
    begun = len(job.log)
    job.run(engines.of(name).script_cmd(name, MISSING_SCRIPT, "sudoo-missing", where), timeout=900, input=text)
    return list(dict.fromkeys(line.strip() for line in MISSING_LINE.findall("".join(list(job.log)[begun:]))))


def say_missing(job: Job, libraries: list[str]) -> None:
    """The job's warning, which is also the result of its build (projects/builds.py outcome)."""
    text = (
        f"Python libraries the code needs are missing: {', '.join(libraries)}. Modules that use them do not work. "
        "They cannot be installed on Kubernetes yet."
    )
    job.details["missing_libraries"] = text
    job.note(text, "warning")


def refuse_move(job: Job, name: str) -> None:
    """Raises JobError when libraries the code of instance `name` needs would be missing after a move to Kubernetes,
    unless ENGINE_MOVE_WITHOUT_LIBRARIES allows that. Nothing was stopped yet."""
    if settings.engine_move_without_libraries:
        return
    try:
        libraries = missing(job, name, "image")
    except JobError as error:
        job.write(f"{error}\n")
        raise JobError(
            "The Python libraries the code needs could not be checked, so the instance was not moved and goes on as it "
            "was. An administrator can allow the move in Settings."
        ) from error
    if libraries:
        raise JobError(
            f"The instance was not moved and goes on as it was. Python libraries its code needs would be missing on "
            f"Kubernetes: {', '.join(libraries)}. An administrator can allow the move in Settings."
        )


def wanted(name: str) -> bool:
    """Whether apply() has work to do for instance `name` (the job counts a step for it)."""
    if engines.kind_of(store.read_env(name)) != engines.DOCKER or not enabled(name):
        return False
    active = (STATE.get(name).get("python_requirements") or {}).get("key", "none")
    return bool(collect(store.addons_dir(name))) or active != "none"


def apply(job: Job, name: str) -> Prepared | None:
    """A build or a code update of instance `name`: install the requirements of its code and make Odoo use them
    from its next start. None when nothing was done (switched off, no requirements and none before, another
    engine)."""
    env = store.read_env(name)
    files = collect(store.addons_dir(name))
    if engines.kind_of(env) != engines.DOCKER:
        try:
            if libraries := missing(job, name):
                say_missing(job, libraries)
        except JobError as error:
            job.note(f"The Python libraries the code needs could not be checked: {error}", "warning")
        return None
    if not enabled(name):
        if files:
            job.note(
                "The code's requirements.txt was not installed: installing Python requirements is switched off for "
                "this instance (INSTALL_PYTHON_REQUIREMENTS, or its project's build options)."
            )
        return None
    active = (STATE.get(name).get("python_requirements") or {}).get("key", "none")
    if not files and active == "none":
        return None
    job.step("Installing Python requirements" if files else "Removing Python requirements no longer in the code")
    prepared = _read(job, name, store.addons_dir(name))
    _run(job, name, "both", prepared)  # one container: installed (or found installed), then used from the next start
    _record(name, prepared)
    return prepared


def ensure_site(job: Job, name: str) -> None:
    """Python's user site of the instance exists before its Odoo starts, once per Odoo image (see the module's
    description). Never fails the start: a note says when it could not be made."""
    env = store.read_env(name)
    if engines.kind_of(env) != engines.DOCKER or STATE.get(name).get("python_site") == _image(name):
        return
    try:
        job.run(_command(name, "site", "none"), timeout=120)
    except JobError:
        job.note(
            "Python's user folder could not be prepared: a library installed from the Terminal may need a restart "
            "before Odoo can import it.",
            "warning",
        )
        return
    STATE.update(name, python_site=_image(name))
