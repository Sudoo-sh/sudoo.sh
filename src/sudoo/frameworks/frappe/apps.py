"""The apps of an instance and the image they are built into.

An image holds Frappe and every app at one commit each. Its tag is a hash of those commits and of the recipe, so two
instances with the same apps share an image, and staging's image is production's when nothing changed in between.

Images are built with the official recipe (`images/layered` of github.com/frappe/frappe_docker, MIT licence), used as
it is at a pinned version (FRAPPE_RECIPE_VERSION); nothing of it is copied into the panel.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

IMAGE = "sudoo-frappe-apps"
RECIPE = "images/layered/Containerfile"
SECRET = "apps_json"
"""The build secret the recipe reads the list of apps from. A build argument would keep the tokens in the addresses
in the image's history."""

_COMMIT = re.compile(r"[0-9a-f]{40}([0-9a-f]{24})?")
_NAME = re.compile(r"[a-z][a-z0-9_]*")
_REF = re.compile(r"(?!-)(?!.*\.\.)[A-Za-z0-9._/+-]+")


@dataclass(frozen=True, slots=True)
class App:
    name: str  # the Python package: "erpnext"
    url: str  # https://..., without a user or a token
    ref: str  # the branch or tag the recipe clones; it must point at `commit` when the build starts
    commit: str

    def __post_init__(self) -> None:
        if not _NAME.fullmatch(self.name):
            raise ValueError(f"not the name of an app: {self.name!r}")
        address = urlsplit(self.url)
        if address.scheme != "https" or not address.hostname or address.username or address.password:
            raise ValueError(f"the address of {self.name} must be https:// without a user or a password")
        if not _REF.fullmatch(self.ref):
            raise ValueError(f"not a branch or tag of {self.name}: {self.ref!r}")
        if not _COMMIT.fullmatch(self.commit):
            raise ValueError(f"the commit of {self.name} must be a full commit, not {self.commit!r}")


@dataclass(frozen=True, slots=True)
class Recipe:
    version: str  # the tag or commit of the recipe
    base: str = ""  # the digests of the images it starts from, when known: they get fixes under the same tag

    def __post_init__(self) -> None:
        if not self.version:
            raise ValueError("the recipe has no version")


def app_list(apps: Iterable[App]) -> tuple[App, ...]:
    """The apps in the order they are installed: Frappe first, the others as given. Raises ValueError when Frappe is
    missing or an app is there twice."""
    given = list(apps)
    names = [app.name for app in given]
    twice = sorted({name for name in names if names.count(name) > 1})
    if twice:
        raise ValueError(f"in the list of apps more than once: {', '.join(twice)}")
    if "frappe" not in names:
        raise ValueError("the list of apps has no frappe")
    return tuple(sorted(given, key=lambda app: app.name != "frappe"))


def image_key(recipe: Recipe, apps: Iterable[App]) -> str:
    """The same for the same recipe and the same commits, in any order. Branch names and addresses do not count: the
    commit says what the code is."""
    content = {
        "recipe": recipe.version,
        "base": recipe.base,
        "apps": sorted([app.name, app.commit] for app in app_list(apps)),
    }
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def image_ref(recipe: Recipe, apps: Iterable[App]) -> str:
    return f"{IMAGE}:{image_key(recipe, apps)[:32]}"


def build_args(recipe: Recipe, apps: Iterable[App]) -> dict[str, str]:
    """The build arguments of the recipe. FRAPPE_BRANCH also names the base images, so Frappe's `ref` has to be one
    that has them: a release (v16.68.0) or version-16. Docker does not see that a branch moved: without a new
    CACHE_BUST it would reuse the layer with the old code."""
    apps = app_list(apps)
    return {"FRAPPE_PATH": apps[0].url, "FRAPPE_BRANCH": apps[0].ref, "CACHE_BUST": image_key(recipe, apps)}


def apps_json(apps: Iterable[App], tokens: Mapping[str, str] | None = None) -> str:
    """The content of the build secret: every app but Frappe. `tokens`: an access token by app, for private
    repositories; the result is then a secret itself."""
    tokens = tokens or {}
    rows = []
    for app in app_list(apps)[1:]:
        url = app.url
        if token := tokens.get(app.name):
            if not re.fullmatch(r"[A-Za-z0-9._~-]+", token):
                raise ValueError(f"the token of {app.name} has characters that cannot be in an address")
            url = url.replace("https://", f"https://x-access-token:{token}@", 1)
        rows.append({"url": url, "branch": app.ref})
    return json.dumps(rows)
