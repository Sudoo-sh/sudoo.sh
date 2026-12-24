"""A new site of a Frappe instance. `bench` asks for the database's root password and then for the administrator's, so
neither is on a command line."""

from __future__ import annotations

import json
from collections.abc import Iterable

from sudoo.frameworks.update import Installation, Step

from .layout import ROOT_PASSWORD
from .manifest import SITE

LOGIN = "Administrator"


def installation(apps: Iterable[str], password: str, timezone: str) -> Installation:
    """`apps`: every app but Frappe itself, in the order they are installed."""
    chosen = [word for app in apps for word in ("--install-app", app)]
    zone = json.dumps(["System Settings", "time_zone", timezone])
    return Installation(
        start=("db", "cache", "queue"),
        steps=(
            ("setup", Step(())),
            # the site's database user may connect from any address: its containers get a new one at every start
            (
                "web",
                Step(
                    ("bench", "new-site", SITE, "--mariadb-user-host-login-scope=%", *chosen),
                    stdin=f"{password}\n{password}\n",  # version 15 asks for it again; 16 leaves the second line
                    secret=ROOT_PASSWORD,
                ),
            ),
            # else it is Asia/Kolkata until somebody finishes the setup in the browser
            ("web", Step(("bench", "--site", SITE, "execute", "frappe.db.set_single_value", "--args", zone))),
        ),
        login=LOGIN,
    )


def admin_password(password: str, sign_out: bool) -> tuple[str, Step]:
    """bench asks for it when it is not on the command line. `sign_out`: whoever is signed in as the administrator."""
    out = ("--logout-all-sessions",) if sign_out else ()
    return "web", Step(("bench", "--site", SITE, "set-admin-password", *out), stdin=f"{password}\n")


def address(url: str) -> tuple[str, Step]:
    return "web", Step(("bench", "--site", SITE, "set-config", "host_name", url))
