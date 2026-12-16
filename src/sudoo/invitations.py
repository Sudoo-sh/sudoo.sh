"""Invitations: new people are invited by e-mail and choose their own password, rather than receiving one.

An administrator enters the person's e-mail address and role (and, optionally, their name); the panel e-mails them a
link (mail/catalog.py: invitation) to /invite#<id>.<secret>. The secret is in the part of the address after "#",
which browsers never send to a server, so it stays out of access logs and Referer headers. Only a hash of it is kept
(HMAC-SHA256 with a key derived from the vault key), so the stored invitations cannot be turned back into links.

An invitation gives exactly the role it was made with (granted_role): one whose role is missing or unknown, or that
names a client's projects with a role other than client, is refused when it is accepted (it stays listed, to be
revoked). A link works once and until it expires (INVITATION_HOURS, 72 by default). Sending it again makes a new
secret, so the old link stops working; revoking deletes the invitation. Opening the link shows who is invited and
as what; the invitee chooses a password (the usual rules: accounts.password_problem) and their name, the account is
created, the invitation is used up, and they are signed in, then offered a second factor (required first when
REQUIRE_SECOND_FACTOR applies to them).

Invitations are stored in the panel's storage (collection "invitations"), apart from the accounts: an invited person
has no account, receives nothing else and cannot sign in until they accept. Creating and resending is limited per
administrator (INVITATIONS_PER_HOUR); wrong links count against the address like wrong passwords (accounts.THROTTLE).

Whether an administrator may still type or generate a password for a new account instead
(INVITATION_PASSWORD_FALLBACK): "no_mail" (the default: only while e-mail is not set up, as the invitation could not
be sent), "always", or "never".
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass
from typing import Any

from sudoo import accounts, roles
from sudoo.config import settings
from sudoo.core import vault
from sudoo.core.shared import SharedLock, SharedWindow
from sudoo.storage import Document, storage

INVITATIONS = "invitations"
PATH = "/invite"
FORGET_AFTER_SECONDS = 30 * 86400  # an expired invitation stays listed (to resend it) for 30 days, then goes


SAME_MOMENT_SECONDS = (
    60  # an invitation of the same address made this recently is the same request (two admins, two tabs)
)
_CREATE = SharedLock("invitations")  # one address, one invitation: the check and the new one together, every process
ACCEPT = SharedLock("invitation-accept")  # the account's name is chosen and the account made one acceptance at a time


class AlreadyInvited(ValueError):
    """The address has an invitation that has not expired. `recent`: made within SAME_MOMENT_SECONDS (the same
    invitation asked for twice at the same moment): the caller answers with it."""

    def __init__(self, invitation_id: str, recent: bool) -> None:
        super().__init__("This address is already invited. Send the invitation again from the list instead.")
        self.invitation_id = invitation_id
        self.recent = recent


@dataclass(frozen=True, slots=True)
class Link:
    """A new invitation's link: shown in the e-mail only, never stored."""

    invitation_id: str
    token: str


def _digest(secret: str) -> str:
    key = hmac.new(vault.key(), b"invitation-links", hashlib.sha256).digest()
    return hmac.new(key, secret.encode(), hashlib.sha256).hexdigest()


def _new_secret() -> tuple[str, str]:
    secret = secrets.token_urlsafe(32)
    return secret, _digest(secret)


def lifetime_seconds() -> int:
    return int(settings.invitation_hours) * 3600


def all_invitations() -> dict[str, Document]:
    """Every invitation, after forgetting those expired for more than 30 days."""
    found = storage().all(INVITATIONS)
    now = time.time()
    for key, invitation in list(found.items()):
        if invitation.get("expires", 0) + FORGET_AFTER_SECONDS < now:
            storage().delete(INVITATIONS, key)
            del found[key]
    return found


def get(invitation_id: str) -> Document | None:
    return storage().get(INVITATIONS, invitation_id)


def pending_for(email: str) -> str | None:
    """The id of an invitation of this address that has not expired, or None."""
    wanted = email.strip().lower()
    now = time.time()
    for key, invitation in all_invitations().items():
        if str(invitation.get("email", "")).lower() == wanted and invitation.get("expires", 0) > now:
            return key
    return None


def password_allowed(mail_ready: bool) -> bool:
    """Whether an administrator may set a new account's password instead of inviting (INVITATION_PASSWORD_FALLBACK)."""
    rule = settings.invitation_password_fallback
    return rule == "always" or (rule == "no_mail" and not mail_ready)


def create(
    email: str,
    role: str,
    invited_by: str,
    first_name: str = "",
    last_name: str = "",
    github_login: str = "",
    projects: list[dict[str, Any]] | None = None,
) -> tuple[str, Link]:
    """A new invitation; returns its id and its link. Raises ValueError saying why not. `projects`: a client's
    projects ({"id", "backups", "shell"}), which it becomes a client of when it accepts (projects/clients.py)."""
    email = email.strip()
    if role not in accounts.ROLES:
        raise ValueError("Choose a role from the list.")
    if projects and role != roles.CLIENT:
        raise ValueError("Only a client is invited to a client's projects.")
    problem = accounts.profile_problem({"email": email, "first_name": first_name, "last_name": last_name})
    if problem:
        raise ValueError(problem)
    if not email:
        raise ValueError("Enter the person's e-mail address: the invitation is sent to it.")
    with _CREATE:  # every process: two invitations of one address at the same moment make one
        existing = pending_for(email)
        if existing:
            created = float((get(existing) or {}).get("created") or 0)
            raise AlreadyInvited(existing, time.time() - created < SAME_MOMENT_SECONDS)
        if accounts.email_taken(email):
            raise ValueError("An account already uses this e-mail address.")
        invitation_id = secrets.token_urlsafe(9)
        secret, digest = _new_secret()
        now = time.time()
        storage().put(
            INVITATIONS,
            invitation_id,
            {
                "email": email,
                "role": role,
                **{
                    key: value
                    for key, value in (
                        ("first_name", first_name),
                        ("last_name", last_name),
                        ("github_login", github_login),
                    )
                    if value
                },
                "invited_by": invited_by,
                "created": now,
                "sent": now,
                "sent_count": 1,
                "expires": now + lifetime_seconds(),
                "secret_hash": digest,
                **({"projects": list(projects)} if projects else {}),
            },
        )
    return invitation_id, Link(invitation_id, f"{invitation_id}.{secret}")


def give_back(invitation_id: str, invitation: Document) -> None:
    """Put back an invitation used up by an acceptance that could not make the account: its link works again."""
    storage().change(INVITATIONS, invitation_id, lambda found: found if found is not None else dict(invitation))


def add_project(invitation_id: str, project: dict[str, Any]) -> Document | None:
    """Add a project to a client's invitation (or change what it is given there); returns the invitation."""

    def apply(invitation: Document | None) -> Document | None:
        if invitation is None or invitation.get("role") != roles.CLIENT:
            return invitation  # unchanged: a client's projects never go into an invitation of staff
        listed = [p for p in invitation.get("projects") or () if p.get("id") != project["id"]]
        return {**invitation, "projects": [*listed, project]}

    found = storage().change(INVITATIONS, invitation_id, apply)
    return found if found is not None and found.get("role") == roles.CLIENT else None


def granted_role(invitation: Document) -> str | None:
    """The role accepting the invitation gives, or None when it gives none: its role is missing or unknown, or it
    names a client's projects with a role other than client (saved wrongly). Read again at every acceptance, so an
    invitation like that never becomes an account, whatever role it shows."""
    role = str(invitation.get("role") or "")
    if role not in accounts.ROLES:
        return None
    if invitation.get("projects") and role != roles.CLIENT:
        return None
    return role


def renew(invitation_id: str) -> Link:
    """A new link for the invitation (the old one stops working) and a new expiry. Raises ValueError when there is
    no such invitation."""
    secret, digest = _new_secret()

    def apply(invitation: Document | None) -> Document:
        if invitation is None:
            raise ValueError("No such invitation.")
        now = time.time()
        return {
            **invitation,
            "secret_hash": digest,
            "sent": now,
            "sent_count": int(invitation.get("sent_count", 1)) + 1,
            "expires": now + lifetime_seconds(),
        }

    storage().change(INVITATIONS, invitation_id, apply)
    return Link(invitation_id, f"{invitation_id}.{secret}")


def revoke(invitation_id: str) -> Document | None:
    """Delete the invitation; returns it, or None when there was none."""
    found = get(invitation_id)
    if found is not None:
        storage().delete(INVITATIONS, invitation_id)
    return found


def _split(token: str) -> tuple[str, str]:
    invitation_id, _, secret = token.strip().partition(".")
    return invitation_id, secret


def check(token: str) -> tuple[str, Document] | None:
    """(id, invitation) when `token` is the current link of an invitation that has not expired, else None."""
    invitation_id, secret = _split(token)
    if not invitation_id or not secret or len(token) > 200:
        return None
    invitation = get(invitation_id)
    if invitation is None:
        _digest(secret)  # as long as a check of a real invitation
        return None
    if not hmac.compare_digest(str(invitation.get("secret_hash", "")), _digest(secret)):
        return None
    if invitation.get("expires", 0) <= time.time():
        return None
    return invitation_id, invitation


def use(token: str) -> Document | None:
    """Use the link up, atomically: returns the invitation when `token` was its current link and it had not expired
    (it is deleted), else None. Two acceptances of one link at the same time: only one gets it."""
    invitation_id, secret = _split(token)
    used: list[Document] = []

    def apply(invitation: Document | None) -> Document | None:
        if invitation is None:
            return None
        current = hmac.compare_digest(str(invitation.get("secret_hash", "")), _digest(secret))
        if not current or invitation.get("expires", 0) <= time.time():
            return invitation  # unchanged
        used.append(invitation)
        return None  # deleted: the link works once

    if not invitation_id or not secret:
        return None
    storage().change(INVITATIONS, invitation_id, apply)
    return used[0] if used else None


def take(invitation_id: str) -> Document | None:
    """Use an invitation up without its link, atomically: when its person signed in with GitHub and GitHub vouched
    for the invited address or the GitHub login named in it (auth/github.py). Returns it, or None when it is gone or
    expired."""
    used: list[Document] = []

    def apply(invitation: Document | None) -> Document | None:
        if invitation is None or invitation.get("expires", 0) <= time.time():
            return invitation
        used.append(invitation)
        return None

    storage().change(INVITATIONS, invitation_id, apply)
    return used[0] if used else None


class SendLimit:
    """At most INVITATIONS_PER_HOUR invitations sent (new or again) per administrator in any hour. Counted in the
    panel's storage, so every worker process shares the count (core/shared.py SharedWindow); fails closed."""

    WINDOW_SECONDS = 3600

    def __init__(self) -> None:
        self._window = SharedWindow("throttle_invitations")

    def seconds_to_wait(self, who: str) -> int:
        return self._window.wait_seconds(who, settings.invitations_per_hour, self.WINDOW_SECONDS)

    def sent(self, who: str) -> None:
        self._window.add(who, self.WINDOW_SECONDS)

    def clear(self) -> None:
        self._window.clear()


SEND_LIMIT = SendLimit()


def resource_fields(invitation: Document) -> dict[str, Any]:
    """What the accounts list shows of an invitation (never its link or hash)."""
    return {
        "email": invitation.get("email"),
        "first_name": invitation.get("first_name"),
        "last_name": invitation.get("last_name"),
        "role": invitation.get("role"),
        "projects": [str(p.get("id")) for p in invitation.get("projects") or ()],
        "github_login": invitation.get("github_login"),
        "invited_by": invitation.get("invited_by"),
        "sent_count": int(invitation.get("sent_count", 1)),
        "expired": invitation.get("expires", 0) <= time.time(),
    }
