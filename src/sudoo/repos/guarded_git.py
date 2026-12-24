"""Asking a repository whose address somebody typed in, without letting it lead into the server's own network.

The rules of webhooks (notifications/guard.py), for git:

    - https only, no user name or password in the address, a host name that has one meaning only;
    - every address the host has must be public. A host name or network an administrator listed may be private, but
      never a cloud metadata service or a link-local address;
    - git connects to the addresses that were checked and does not look the name up again;
    - a redirect is not followed, because nobody checked where it leads. GitHub's are: it sends a renamed repository to
      its new name, on GitHub.
"""

from __future__ import annotations

import ipaddress
import re
import socket

from sudoo.core.jobs import JobError
from sudoo.explain.destination import never
from sudoo.notifications import guard
from sudoo.repos.submodule_guard import PROTOCOLS

REACH_HINT = "Check the server's internet connection, then try again."


class NotReached(JobError):
    """The network failed, not the address: asking again may help."""

    def __init__(self) -> None:
        super().__init__("the repository could not be reached", hint=REACH_HINT)


_HOST = re.compile(r"[a-z0-9]([a-z0-9.-]*[a-z0-9])?|[0-9a-f:.]*:[0-9a-f:.]*")
_REDIRECTS_WITHIN = {"github.com"}


def options(url: str, listed: str = "") -> tuple[str, ...]:
    """The options for `git` with which it may ask `url`. `listed`: host names and networks, comma-separated, that may
    be private. Raises JobError when the address may not be asked, NotReached when its name could not be looked up."""
    try:
        host, port, _ = guard.parse(url)
    except guard.Refused as error:
        raise JobError("the address of the repository cannot be used", hint=str(error)) from None
    # git reads the address itself: only what it cannot read in another way than it was read here
    if not _HOST.fullmatch(host) or re.match(r"https://[^/?#]*[\\\s]", url) or re.match(r"https://[^/:]+\.[:/]", url):
        raise JobError("the address of the repository cannot be used", hint="Its host name is not valid.")
    found = _addresses(host, port)
    hosts, networks = guard.listed(listed)
    for ip in found:
        if never(ip) or not (guard.public(ip) or host in hosts or any(ip in network for network in networks)):
            raise JobError(
                "the repository is at a private or local address, which the panel does not ask",
                hint="Use a repository on a public host. An administrator can allow a host inside the network.",
            )
    given: tuple[str, ...] = PROTOCOLS
    if ":" not in host:
        whole = ",".join(f"[{ip}]" if ip.version == 6 else str(ip) for ip in found)
        given += ("-c", f"http.curloptResolve={host}:{port}:{whole}")
    if host not in _REDIRECTS_WITHIN:
        given += ("-c", "http.followRedirects=false")
    return given


def _addresses(host: str, port: int) -> list[guard.IPAddress]:
    try:
        return [ipaddress.ip_address(host)]
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as error:
        if error.errno == socket.EAI_AGAIN:  # no answer; a name that does not exist has another number
            raise NotReached from None
        infos = []
    except (UnicodeError, OSError):
        infos = []
    if not infos:
        raise JobError(f"the host {host[:60]} could not be found", hint="Check the address for a typing mistake.")
    return list(dict.fromkeys(ipaddress.ip_address(str(info[4][0]).split("%")[0]) for info in infos))
