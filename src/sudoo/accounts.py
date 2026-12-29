"""Panel accounts, password hashing and sign-in throttling.

Passwords are never stored, only checked, so they are hashed (one-way) rather than encrypted:

    stored hash = scrypt( HMAC-SHA256(pepper, password), random salt )

scrypt is slow and memory-hard on purpose, so guessing passwords from a stolen users.json is expensive. The pepper
is derived from the vault key (vault.py), which is kept outside users.json: without it, the hashes cannot even be
attacked. Hashes made before the pepper existed are replaced the next time their owner signs in.

Accounts are stored in the panel's storage (storage/, collection "users"). Each account has a session_version:
changing or resetting its password, or deleting it, invalidates all of its sessions. The version is a random number,
chosen when the account is created and again whenever it changes, so an account created later under the same user
name never accepts a session of the deleted one.

Roles and their permissions: roles.py. There are no default accounts: the first account, a super admin, is
created on the panel's first-run page with the setup code that the installer prints (complete_setup).

People sign in with their e-mail address (or the user name, which is derived from the address when an account is
created and stays the account's key). An account created by someone else gets a password typed by that person or a
generated one; either way its owner must choose their own at the first sign-in, unless the creator unticks that.

Password rules (password_problem) follow NIST SP 800-63B: length rather than forced character classes (12 to 128
characters, any characters, spaces and pasting allowed), and refusal of what is guessed first: common passwords,
keyboard and alphabet sequences, repeated characters, and the person's own name or address.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import re
import secrets
import threading
import time
from collections.abc import Callable, Mapping
from typing import Any

from sudoo.config import settings
from sudoo.core import vault
from sudoo.core.hidden_text import has_hidden
from sudoo.core.shared import SharedLock
from sudoo.roles import LABELS
from sudoo.storage import Document, storage

ROLES = LABELS
PROFILE_FIELDS = ("first_name", "last_name", "email", "phone")
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[A-Za-z0-9.-]{1,253}\.[A-Za-z]{2,63}$")
PHONE_RE = re.compile(r"^\+?[0-9 ().-]{6,24}$")
USERNAME_RE = re.compile(r"^[a-z][a-z0-9._-]{2,31}$")
MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 128
COMMON_PASSWORDS = {  # lower case; a password containing one of these is refused
    "password",
    "passw0rd",
    "123456",
    "qwerty",
    "azerty",
    "letmein",
    "welcome",
    "admin",
    "administrator",
    "iloveyou",
    "monkey",
    "dragon",
    "football",
    "baseball",
    "sunshine",
    "princess",
    "trustno1",
    "abc123",
    "odoo",
    "changeme",
    "secret",
    "master",
    "login",
    "sudoo",
    "starwars",
    "whatever",
    "superman",
    "batman",
    "shadow",
    "michael",
    "jordan",
    "hello",
    "freedom",
    "summer",
    "winter",
    "spring",
    "autumn",
    "computer",
    "internet",
    "default",
    "temp",
    "test",
}
SEQUENCES = (  # a password containing five characters in a row of one of these (either way) is refused
    "abcdefghijklmnopqrstuvwxyz",
    "0123456789",
    "qwertyuiop",
    "asdfghjkl",
    "zxcvbnm",
    "1qaz2wsx3edc",
    "qazwsxedc",
)

_SCRYPT = {"n": 2**15, "r": 8, "p": 1}  # 32 MB of memory and about 0.1 s per hash
_MAXMEM = 64 * 1024 * 1024
_ALGORITHM = "scrypt-peppered"
_LOCK = SharedLock("accounts")  # every worker process: the last super admin, first-run setup
REASON_MAX = 300  # characters of the reason an account is disabled or enabled for (kept whole)


def session_secret() -> str:
    """Key that signs session cookies, created once."""
    if not settings.secret_file.exists():
        vault.write_private(settings.secret_file, secrets.token_hex(64))
    return settings.secret_file.read_text().strip()


# --------------------------------------------------------------------------- passwords


def _pepper(password: str) -> bytes:
    pepper = hmac.new(vault.key(), b"password-pepper", hashlib.sha256).digest()
    return hmac.new(pepper, password.encode(), hashlib.sha256).digest()


def _scrypt(data: bytes, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(data, salt=salt, n=n, r=r, p=p, maxmem=_MAXMEM, dklen=32)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = _scrypt(_pepper(password), salt, **_SCRYPT)
    return f"{_ALGORITHM}${_SCRYPT['n']}${_SCRYPT['r']}${_SCRYPT['p']}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """True when `password` matches the stored hash (compared in constant time)."""
    algorithm, n, r, p, salt, digest = stored.split("$")
    data = _pepper(password) if algorithm == _ALGORITHM else password.encode()  # "scrypt": made before the pepper
    candidate = _scrypt(data, bytes.fromhex(salt), int(n), int(r), int(p))
    return hmac.compare_digest(candidate.hex(), digest)


def _needs_rehash(stored: str) -> bool:
    algorithm, n, r, p, *_ = stored.split("$")
    return algorithm != _ALGORITHM or (int(n), int(r), int(p)) != tuple(_SCRYPT.values())


_DUMMY_HASH: list[str] = []  # unknown users take as long to reject as known ones
_DUMMY_LOCK = threading.Lock()


def dummy_hash() -> str:
    """A hash of a random password, checked when the account does not exist. Made once, in the background when the
    panel starts (background.py) rather than while it imports: hashing is slow on purpose."""
    with _DUMMY_LOCK:
        if not _DUMMY_HASH:
            _DUMMY_HASH.append(hash_password(secrets.token_hex(16)))
        return _DUMMY_HASH[0]


def generate_password() -> str:
    """24 random characters (144 bits), shown once to the person who receives it."""
    return secrets.token_urlsafe(18)


def _has_sequence(lowered: str) -> bool:
    for sequence in SEQUENCES:
        for text in (sequence, sequence[::-1]):
            if any(text[i : i + 5] in lowered for i in range(len(text) - 4)):
                return True
    return False


def password_problem(password: str, username: str, email: str | None = None, names: tuple[str, ...] = ()) -> str | None:
    """Why `password` is not acceptable for this person, or None."""
    lowered = password.lower()
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"The password must be at least {MIN_PASSWORD_LENGTH} characters long."
    if len(password) > MAX_PASSWORD_LENGTH:
        return f"The password must be at most {MAX_PASSWORD_LENGTH} characters long."
    if any(ord(c) < 32 or ord(c) == 127 for c in password):
        return "The password must not contain control characters."
    personal = [username, (email or "").split("@")[0], *names]
    if any(len(part) >= 3 and part.lower() in lowered for part in personal):
        return "The password must not contain your name, user name or e-mail address."
    if any(word in lowered for word in COMMON_PASSWORDS):
        return "The password contains a common word that is guessed first. Choose another one."
    if _has_sequence(lowered):
        return "The password contains a sequence such as 12345 or qwerty. Choose another one."
    if re.search(r"(.)\1\1\1", password):
        return "The password repeats a character four times in a row. Choose another one."
    if len(set(password)) < 6:
        return "The password is too simple: use at least 6 different characters."
    return None


# --------------------------------------------------------------------------- accounts


USERS = "users"


def all_users() -> dict[str, dict[str, Any]]:
    return storage().all(USERS)


def get(username: str) -> dict[str, Any] | None:
    return storage().get(USERS, username)


def _change(username: str, **values: Any) -> Document:
    """Change fields of an existing account atomically; returns the account."""

    def apply(user: Document | None) -> Document:
        if user is None:
            raise ValueError("No such account.")
        return {**user, **values}

    return storage().change(USERS, username, apply) or {}


EMAIL_TAKEN = "Another account already uses this e-mail address."


def _marked(username: str, values: Mapping[str, Any], current: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """The sub-address mark (sub_address.py) of an account whose e-mail address `values` change: set under the "flag"
    policy when the new address is a sub-address, removed otherwise (None). Nothing when the address does not
    change."""
    if "email" not in values:
        return {}
    if current is not None and str(values.get("email") or "").lower() == str(current.get("email") or "").lower():
        return {}
    from sudoo import sub_address

    return {sub_address.FIELD: sub_address.mark(values.get("email"), username, all_users())}


def update(username: str, **values: Any) -> Document:
    """Change fields of an account (email, second factors, ...); None removes a field. A new e-mail address another
    account uses is refused inside the write (ValueError), so two changes at once cannot share one."""

    def apply(user: Document | None) -> Document:
        if user is None:
            raise ValueError("No such account.")
        if values.get("email") and email_taken(values["email"], other_than=username):
            raise ValueError(EMAIL_TAKEN)
        merged = {**user, **values, **_marked(username, values, user)}
        return {key: value for key, value in merged.items() if value is not None}

    return storage().change(USERS, username, apply) or {}


def update_factors(
    username: str,
    before: Mapping[str, Any],
    fields: Mapping[str, Any],
    refuse: Callable[[Document], str | None] | None = None,
) -> Document:
    """update() for a second factor set up, replaced or removed: `fields` were worked out from the account as it
    was (`before`), so their "second_factors" is applied as the change it makes (each factor added, replaced or
    removed) onto the factors stored now, never as the whole set: a factor removed or a code used meanwhile (an
    administrator's reset, a sign-in) stays as it is. `refuse(account after)` names a reason to change nothing
    (ValueError), judged on the stored account."""
    old = dict(before.get("second_factors") or {})
    new = dict(fields.get("second_factors") or {})
    others = {key: value for key, value in fields.items() if key != "second_factors"}

    def apply(user: Document | None) -> Document:
        if user is None:
            raise ValueError("No such account.")
        if others.get("email") and email_taken(others["email"], other_than=username):
            raise ValueError(EMAIL_TAKEN)
        factors = dict(user.get("second_factors") or {})
        if "second_factors" in fields:
            for name in set(old) | set(new):
                if name not in new:
                    factors.pop(name, None)
                elif old.get(name) != new[name]:
                    factors[name] = new[name]
        merged = {**user, **others, **_marked(username, others, user), "second_factors": factors}
        changed = {key: value for key, value in merged.items() if value is not None}
        reason = refuse(changed) if refuse is not None else None
        if reason:
            raise ValueError(reason)
        return changed

    return storage().change(USERS, username, apply) or {}


def check_password(username: str, password: str) -> dict[str, Any] | None:
    """The account if the password is right, else None (the "local" auth plugin uses this)."""
    user = get(username)
    if not user or "hash" not in user:
        verify_password(password, dummy_hash())
        return None
    if not verify_password(password, user["hash"]):
        return None
    if _needs_rehash(user["hash"]):
        verified, renewed = user["hash"], hash_password(password)

        def rehash(current: Document | None) -> Document | None:
            # only the hash just verified is replaced: a password set meanwhile (a reset) stays
            return {**current, "hash": renewed} if current is not None and current.get("hash") == verified else current

        storage().change(USERS, username, rehash)
    return user


def profile_problem(values: dict[str, Any]) -> str | None:
    """What is wrong with profile fields (first and last name, e-mail, phone), or None."""
    for key in ("first_name", "last_name"):
        value = values.get(key)
        label = key.replace("_", " ")
        if value is not None and (not isinstance(value, str) or len(value) > 60):
            return f"The {label} must be text of at most 60 characters."
        if value is not None and re.search(r"[\x00-\x1f<>]", value):  # each problem named as it is
            return f"The {label} may not contain < or > (or control characters)."
        if value is not None and has_hidden(value):  # U+202E and the like: the name would read otherwise
            return f"The {label} may not contain invisible or right-to-left control characters."
    email = values.get("email")
    if email and not EMAIL_RE.match(str(email)):
        return "Enter a valid e-mail address."
    phone = values.get("phone")
    if phone and not PHONE_RE.match(str(phone)):
        return "Enter a phone number with digits, spaces and an optional leading +."
    return None


def find(login: str) -> str | None:
    """The user name of the account that signs in as `login`: its e-mail address or its user name."""
    login = login.strip().lower()
    if "@" in login:
        return next((name for name, user in all_users().items() if str(user.get("email") or "").lower() == login), None)
    return login if USERNAME_RE.match(login) and get(login) else None


def email_taken(email: str | None, other_than: str | None = None) -> bool:
    """Whether another account already uses this e-mail address."""
    if not email:
        return False
    wanted = email.strip().lower()
    return any(
        str(user.get("email") or "").lower() == wanted for name, user in all_users().items() if name != other_than
    )


def username_for(email: str) -> str:
    """A free user name made from an e-mail address: jane.doe@example.com -> jane.doe (-2, -3, ...)."""
    local = re.sub(r"[^a-z0-9._-]", "", email.split("@")[0].lower()).strip("._-")
    if not local or not local[0].isalpha():
        local = "user" + (f"-{local}" if local else "")
    base = (local + "xx")[: max(3, len(local))][:28]
    users = all_users()
    candidate, number = base, 1
    while candidate in users:
        number += 1
        candidate = f"{base}-{number}"
    return candidate


def new_session_version(current: int | None = None) -> int:
    """A random session version (63 bits), different from `current`. Random rather than counted from 1, so a
    session of a deleted account never matches an account created later under the same user name."""
    while True:
        version = secrets.randbits(63)
        if version != current:
            return version


LANGUAGES = ("en", "ar")
LANGUAGE_FIELD = "language"  # the account's own choice of the web app's language, or absent (the server's default)


def own_language(account: dict[str, Any]) -> str | None:
    choice = account.get(LANGUAGE_FIELD)
    return choice if choice in LANGUAGES else None


def language(account: dict[str, Any]) -> str:
    """The web app's language for this account: its own choice, otherwise the server's default (DEFAULT_LANGUAGE)."""
    return own_language(account) or settings.default_language


def language_of(email: str) -> str:
    """The language for an e-mail to this address: of the account that has it, otherwise the server's default."""
    try:
        name = find(email)
        account = get(name) if name else None
    except Exception:  # noqa: BLE001 - an e-mail in the default language is better than none
        account = None
    return language(account or {})


TOURS_FIELD = "tours"  # the account's guided-tour state: {"seen": [tour ids], "tips": bool}, or absent (nothing seen)
TOUR_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
TOURS_SEEN_MAX = 50


def tours(account: dict[str, Any]) -> dict[str, Any]:
    """What the account has seen of the guided tours and whether it wants tips (on unless it turned them off)."""
    raw = account.get(TOURS_FIELD)
    raw = raw if isinstance(raw, dict) else {}
    seen = raw.get("seen")
    seen = [item for item in seen if isinstance(item, str) and TOUR_ID.match(item)] if isinstance(seen, list) else []
    return {"seen": seen[:TOURS_SEEN_MAX], "tips": raw.get("tips") is not False}


def tours_problem(value: Any) -> str | None:
    """Why a tour change cannot be kept, or None. Keys (any of them): "mark" (tour names seen: added to the list),
    "seen" (only [] : forget every tour seen) and "tips" (true or false)."""
    if not isinstance(value, dict) or not value or set(value) - {"mark", "seen", "tips"}:
        return 'tours must be an object with "mark", "seen" and/or "tips".'
    if "tips" in value and not isinstance(value["tips"], bool):
        return "tips must be true or false."
    if "seen" in value and value["seen"] != []:
        return 'seen can only be [] (show every tour again); use "mark" to add tours seen.'
    if "mark" in value:
        mark = value["mark"]
        if not isinstance(mark, list) or len(mark) > TOURS_SEEN_MAX:
            return f"mark must be a list of at most {TOURS_SEEN_MAX} tour names."
        if not all(isinstance(i, str) and TOUR_ID.match(i) for i in mark):
            return "tour names are lower case letters, digits and hyphens, up to 40."
    return None


def update_tours(username: str, change: dict[str, Any]) -> Document:
    """Apply a checked tour change in one stored change (read and write together), touching nothing else of the
    account. "mark" adds to the tours seen as stored now, so two browsers marking different tours at once keep both;
    "seen": [] forgets them all (applied first, then any "mark"); "tips" sets the choice."""

    def apply(user: Document | None) -> Document:
        if user is None:
            raise ValueError("No such account.")
        now = tours(user)
        seen = [] if "seen" in change else list(now["seen"])
        seen += [name for name in change.get("mark", []) if name not in seen]
        return {**user, TOURS_FIELD: {"seen": seen[:TOURS_SEEN_MAX], "tips": change.get("tips", now["tips"])}}

    return storage().change(USERS, username, apply) or {}


def display_name(username: str, account: dict[str, Any]) -> str:
    full = " ".join(part for part in (account.get("first_name"), account.get("last_name")) if part)
    return full or username


def create(
    username: str, role: str, password: str | None = None, must_change: bool | None = None, **fields: Any
) -> str:
    """Create an account and return its password: the one given, or a generated one (shown to the user once).
    With must_change (the default for a generated password) its owner must replace it at the first sign-in.
    Accounts of an external sign-in (auth plugin) are created with password="" and have no password here."""
    if not USERNAME_RE.match(username):
        raise ValueError(
            "User names are 3 to 32 characters: lower-case letters, digits, dots, dashes and "
            "underscores, starting with a letter."
        )
    if role not in ROLES:
        raise ValueError("Unknown role.")
    problem = profile_problem(fields)
    if problem:
        raise ValueError(problem)
    generated = password is None
    password = generate_password() if password is None else password
    if must_change is None:
        must_change = generated

    hashed = hash_password(password) if password else None  # slow on purpose: outside the transaction

    def add(existing: Document | None) -> Document:
        if existing is not None:
            raise ValueError("An account with this name already exists.")
        if email_taken(fields.get("email")):  # inside the write: two creations at once cannot share an address
            raise ValueError(EMAIL_TAKEN)
        account: Document = {
            "role": role,
            "session_version": new_session_version(),
            "created": time.time(),
            "password_changed": time.time(),
            **{key: value for key, value in fields.items() if value not in (None, "")},
        }
        marked = _marked(username, fields).get("sub_address_of")
        if marked:
            account["sub_address_of"] = marked
        if must_change and password:
            account["must_change_password"] = True
        if hashed:
            account["hash"] = hashed
        return account

    storage().change(USERS, username, add)
    return password


# --------------------------------------------------------------------------- first run


def _setup_file() -> Any:
    return settings.manager_dir / "setup_code"


def setup_needed() -> bool:
    return not storage().all(USERS)


def setup_code() -> str | None:
    """The one-time code that allows creating the first account; made when there is no account yet. The installer
    prints it, and `sudoo.sh setup-code` shows it again. None once an account exists."""
    if not setup_needed():
        _setup_file().unlink(missing_ok=True)
        return None
    if not _setup_file().exists():
        alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I to mistype
        code = "-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(3))
        vault.write_private(_setup_file(), code)
    return _setup_file().read_text().strip()


def complete_setup(code: str, username: str, password: str, profile: dict[str, Any]) -> None:
    """Create the first account, a super admin, when `code` is the setup code. Raises ValueError saying why not."""
    with _LOCK:
        expected = setup_code()
        if expected is None:
            raise ValueError("The panel is already set up. Sign in instead.")
        if not hmac.compare_digest(code.strip().upper().replace(" ", ""), expected.replace(" ", "")):
            raise PermissionError("The setup code is not correct. Show it again with: sudoo.sh setup-code")
        names = tuple(str(profile.get(key) or "") for key in ("first_name", "last_name"))
        problem = password_problem(password, username, profile.get("email"), names)
        if problem:
            raise ValueError(problem)
        create(username, "super_admin", password, must_change=False, **profile)
        _setup_file().unlink(missing_ok=True)


def _way_in_problem(
    users: Mapping[str, Mapping[str, Any]], username: str, values: Mapping[str, Any] | None
) -> str | None:
    """Why changing `username` (`values` applied; None: deleted) would leave the panel without a super admin that
    signs in with a password, or None. Called with _LOCK held, on the accounts read under it."""
    from sudoo.auth import methods  # late: the auth package imports this module

    after = dict(users)
    if values is None:
        after.pop(username, None)
    else:
        merged = {**users[username], **values}
        after[username] = {key: value for key, value in merged.items() if value is not None}
    return methods.break_glass_problem(users, after)


def update_checked(username: str, **values: Any) -> Document:
    """update(), for a change of the role, the sign-in methods or the disabled state: refused (ValueError) when it
    would remove the last active super admin or the last one that signs in with a password. The check and the change
    happen under one lock, so two requests cannot each leave the other as the one that remains."""
    with _LOCK:
        users = all_users()
        if username not in users:
            raise ValueError("No such account.")
        if users[username]["role"] == "super_admin" and values.get("role", "super_admin") != "super_admin":
            others = [n for n, u in users.items() if u["role"] == "super_admin" and n != username]
            active = [n for n in others if not is_disabled(users[n])]
            if not others or (not is_disabled(users[username]) and not active):
                raise ValueError("The last super admin must stay a super admin.")
        problem = _way_in_problem(users, username, values)
        if problem:
            raise ValueError(problem)
        return update(username, **values)


def delete(username: str) -> None:
    """Delete an account; the last administrator cannot be deleted."""
    with _LOCK:
        users = all_users()
        if username not in users:
            raise ValueError("No such account.")
        supers = [name for name, user in users.items() if user["role"] == "super_admin"]
        active = [name for name in supers if not is_disabled(users[name])]  # a disabled one cannot sign in
        if users[username]["role"] == "super_admin" and (len(supers) == 1 or active == [username]):
            raise ValueError("The last super admin cannot be deleted.")
        problem = _way_in_problem(users, username, None)
        if problem:
            raise ValueError(problem)
        storage().delete(USERS, username)
    from sudoo import account_pictures

    account_pictures.forget(username)  # the picture goes with the account
    from sudoo import preferences
    from sudoo.notifications import centre

    preferences.forget(username)  # and so do its preferences and its notification centre's state
    centre.forget(username)


class SessionEnded(Exception):
    """The session a change was asked from was ended meanwhile (by an administrator, a password reset, a sign-out
    everywhere): nothing was changed, and that session stays ended."""


def _still(user: Document, keep: int | None) -> None:
    """Raise SessionEnded when `keep` (the version of the session asking) is no longer the account's."""
    if keep is not None and user.get("session_version") != keep:
        raise SessionEnded("Your session has ended. Please sign in again.")


def set_password(username: str, password: str, must_change: bool = False, keep: int | None = None) -> int:
    """Store a new password and return the new session version (ending all other sessions). With must_change
    (a password generated for someone else), its owner must replace it at the next sign-in. `keep`: the version of
    the session that asks and continues; when every session was ended meanwhile, SessionEnded and nothing changes
    (a reset made at the same moment wins)."""
    new_hash = hash_password(password)  # slow on purpose: outside the transaction

    def apply(user: Document | None) -> Document:
        if user is None:
            raise ValueError("No such account.")
        _still(user, keep)
        changed = {**user, "hash": new_hash, "session_version": new_session_version(user["session_version"])}
        changed["password_changed"] = time.time()
        changed.pop("must_change_password", None)
        if must_change:
            changed["must_change_password"] = True
        return changed

    return int((storage().change(USERS, username, apply) or {})["session_version"])


def end_sessions(username: str, keep: int | None = None) -> int:
    """End every session of the account (e.g. after its second factors changed); returns the new version. `keep`:
    the version of the session that asks and continues with the new one; when that session was ended meanwhile,
    SessionEnded and nothing changes (it must not come out of it with a valid version)."""

    def bump(user: Document | None) -> Document:
        if user is None:
            raise ValueError("No such account.")
        _still(user, keep)
        return {**user, "session_version": new_session_version(user["session_version"])}

    return int((storage().change(USERS, username, bump) or {})["session_version"])


def is_disabled(account: Mapping[str, Any] | None) -> bool:
    return bool(account and account.get("disabled"))


def disable(username: str, by: str, reason: str) -> bool:
    """Disable an account: it cannot sign in, its sessions end now, and the API tokens it owns stop working. Its
    data, its role and its project access stay, for when it is enabled again. False when it was disabled already.
    The last active super admin cannot be disabled (the same guard as deleting it). The reason is required and kept."""
    reason = reason.strip()
    if not reason:
        raise ValueError("Say why: the reason is kept for the other administrators.")
    if len(reason) > REASON_MAX:  # the route's own limit: refused, never cut
        raise ValueError(f"The reason is at most {REASON_MAX} characters.")
    with _LOCK:
        users = all_users()
        account = users.get(username)
        if account is None:
            raise ValueError("No such account.")
        if is_disabled(account):
            return False
        active = [n for n, u in users.items() if u["role"] == "super_admin" and not is_disabled(u)]
        if account["role"] == "super_admin" and active == [username]:
            raise ValueError("The last active super admin cannot be disabled.")
        problem = _way_in_problem(users, username, {"disabled": True})
        if problem:
            raise ValueError(problem)
        update(username, disabled=True, disabled_at=time.time(), disabled_by=by, disabled_reason=reason)
        end_sessions(username)  # a new session version: every cookie of the account stops working
        return True


def enable(username: str, reason: str) -> str | None:
    """Enable a disabled account again (it signs in as before; its old sessions stay ended). Returns the reason it was
    disabled for ("" when none was recorded), read under the same lock as the change, or None when it was not disabled.
    A reason is required (the route writes it in the audit log, next to the reason it was disabled)."""
    if not reason.strip():
        raise ValueError("Say why this account is enabled again: the reason is written in the audit log.")
    with _LOCK:
        account = get(username)
        if account is None:
            raise ValueError("No such account.")
        if not is_disabled(account):
            return None
        was = str(account.get("disabled_reason") or "")
        update(username, disabled=None, disabled_at=None, disabled_by=None, disabled_reason=None)
        return was


def record_sign_in(username: str) -> None:
    _change(username, last_login=time.time())


# --------------------------------------------------------------------------- ended sessions

ENDED_SESSIONS = "ended_sessions"


def end_session(sid: str, started: float) -> None:
    """Remember that the session `sid` (started at `started`) was signed out, so a copy of its cookie no longer
    works. Kept until the session would have ended anyway (SESSION_MAX_HOURS); older records are removed here."""
    store = storage()
    store.put(ENDED_SESSIONS, sid, {"started": started, "ended": time.time()})
    oldest = time.time() - settings.session_max_hours * 3600
    for key, record in store.all(ENDED_SESSIONS).items():
        if record.get("started", 0) < oldest:
            store.delete(ENDED_SESSIONS, key)


def session_ended(sid: str) -> bool:
    """Whether the session `sid` was signed out."""
    return storage().get(ENDED_SESSIONS, sid) is not None


# --------------------------------------------------------------------------- sign-in throttling


def rate_key(ip: str) -> str:
    """The address a rate limit counts: an IPv4 address as it is, an IPv6 address as its /64 (one subscriber usually
    holds a whole /64, so the full address would let one person count as billions); an IPv4-mapped IPv6 address as
    its IPv4 address. Anything that is not an address is kept as it is."""
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped:
            return str(address.ipv4_mapped)
        return str(ipaddress.ip_network((address, 64), strict=False))
    return str(address)


class SignInThrottle:
    """Refuses sign-ins after too many failures: per account and address, and per address (an IPv6 address counts as its
    /64, rate_key).

    Kept in the panel's storage (one record per address, collection `collection`), so every worker process counts the
    same tries. Only failures are kept, and only for WINDOW_SECONDS, plus the tries being checked right now: asking
    about an address that never failed stores nothing, and a flood under made-up names stops at MAX_PER_ADDRESS
    failures of that address.

    A try is counted from the moment it is allowed, not when its answer is known: try_now() reserves it (the slow
    password check runs after), failed() turns the reservation into a failure, succeeded() and the end of the
    request (end_request, web/__init__.py) give it back; seconds_to_wait() only counts. Guesses sent at the same
    moment, to one worker or several, are therefore limited like guesses sent one after another. A reservation not
    given back lapses after RESERVED_SECONDS."""

    WINDOW_SECONDS = 15 * 60
    MAX_PER_ACCOUNT_AND_ADDRESS = 5
    MAX_PER_ADDRESS = 20
    RESERVED_SECONDS = 60
    SWEEP_SECONDS = 60

    def __init__(self, collection: str = "sign_in_throttle") -> None:
        self.collection = collection
        self._mine = threading.local()  # (address, username, token) of the reservations of this thread's request
        self._swept = 0.0

    def _window(self) -> int:
        """For how many seconds a failure counts."""
        return self.WINDOW_SECONDS

    def _limits(self) -> tuple[int, int]:
        """(failures of one account at one address, failures of one address) before tries wait."""
        return self.MAX_PER_ACCOUNT_AND_ADDRESS, self.MAX_PER_ADDRESS

    # one record per address: {"all": part, "accounts": {username: part}}; part = {"failed": [t], "reserved": {tok: t}}

    def _part(self, part: Mapping[str, Any] | None, now: float) -> dict[str, Any]:
        part = part or {}
        return {
            "failed": [t for t in part.get("failed") or [] if now - float(t) <= self._window()],
            "reserved": {
                k: t for k, t in (part.get("reserved") or {}).items() if now - float(t) < self.RESERVED_SECONDS
            },
        }

    def _clean(self, doc: Document | None, now: float) -> dict[str, Any]:
        doc = doc or {}
        accounts_ = {name: self._part(part, now) for name, part in (doc.get("accounts") or {}).items()}
        return {
            "all": self._part(doc.get("all"), now),
            "accounts": {name: part for name, part in accounts_.items() if part["failed"] or part["reserved"]},
        }

    @staticmethod
    def _stored(doc: dict[str, Any]) -> Document | None:
        return doc if doc["accounts"] or doc["all"]["failed"] or doc["all"]["reserved"] else None

    def _wait(self, doc: dict[str, Any], username: str, now: float, with_reserved: bool) -> int:
        account = doc["accounts"].get(username) or {"failed": [], "reserved": {}}
        for part, limit in zip((account, doc["all"]), self._limits(), strict=True):
            failed = part["failed"]
            if len(failed) >= limit:
                return int(self._window() - (now - float(failed[-limit]))) + 1
            if with_reserved and len(failed) + len(part["reserved"]) >= limit:
                return 60  # tries still being checked fill the allowance: their answers decide
        return 0

    def _sweep(self, now: float) -> None:
        """Forget every address without a recent failure or reservation (at most once a minute)."""
        if now - self._swept < self.SWEEP_SECONDS:
            return
        self._swept = now
        for key in list(storage().all(self.collection)):
            storage().change(self.collection, key, lambda doc: self._stored(self._clean(doc, now)))

    def seconds_to_wait(self, ip: str, username: str) -> int:
        """How long to wait before trying again (0: now), counting the failures only: for checks that are fast,
        such as an API call's signature."""
        ip = rate_key(ip)
        now = time.time()
        self._sweep(now)
        found = storage().get(self.collection, ip)
        return self._wait(self._clean(found, now), username, now, with_reserved=False) if found else 0

    def try_now(self, ip: str, username: str) -> int:
        """0, with one try reserved for the caller, or how long to wait before trying again: for a slow check (a
        password, a code) that guesses sent together could otherwise all pass before the first one failed."""
        ip = rate_key(ip)
        now = time.time()
        self._sweep(now)
        token = secrets.token_hex(8)
        waits: list[int] = []

        def reserve(found: Document | None) -> Document | None:
            doc = self._clean(found, now)
            wait = self._wait(doc, username, now, with_reserved=True)
            waits.append(wait)
            if wait:
                return self._stored(doc)
            doc["all"]["reserved"][token] = now
            doc["accounts"].setdefault(username, {"failed": [], "reserved": {}})["reserved"][token] = now
            return doc

        storage().change(self.collection, ip, reserve)
        if waits and waits[-1]:
            return waits[-1]
        self._held().append((ip, username, token))
        return 0

    def _held(self) -> list[tuple[str, str, str]]:
        held: list[tuple[str, str, str]] | None = getattr(self._mine, "held", None)
        if held is None:
            held = self._mine.held = []
        return held

    def _mine_for(self, ip: str, username: str) -> str | None:
        held = self._held()
        found = next((item for item in held if item[0] == ip and item[1] == username), None)
        if found is None:
            return None
        held.remove(found)
        return found[2]

    def _record(self, ip: str, username: str, token: str | None, failed: bool, forget: bool = False) -> None:
        now = time.time()

        def apply(found: Document | None) -> Document | None:
            doc = self._clean(found, now)
            account = doc["accounts"].setdefault(username, {"failed": [], "reserved": {}})
            if token is not None:
                doc["all"]["reserved"].pop(token, None)
                account["reserved"].pop(token, None)
            if failed:
                doc["all"]["failed"].append(now)
                account["failed"].append(now)
            if forget:
                account["failed"] = []
            if not account["failed"] and not account["reserved"]:
                doc["accounts"].pop(username, None)
            return self._stored(doc)

        storage().change(self.collection, ip, apply)

    def failed(self, ip: str, username: str) -> None:
        ip = rate_key(ip)
        self._record(ip, username, self._mine_for(ip, username), failed=True)

    def succeeded(self, ip: str, username: str) -> None:
        ip = rate_key(ip)
        self._record(ip, username, self._mine_for(ip, username), failed=False, forget=True)

    def end_request(self) -> None:
        """Give back the tries this thread reserved and neither failed nor succeeded (the request ended otherwise)."""
        held = self._held()
        while held:
            ip, username, token = held.pop()
            self._record(ip, username, token, failed=False)

    def clear(self) -> None:
        """Forget every failure and reservation (tests)."""
        for key in list(storage().all(self.collection)):
            storage().delete(self.collection, key)

    def stored(self) -> dict[str, Document]:
        """The records kept now, by address."""
        return storage().all(self.collection)


class CodeThrottle(SignInThrottle):
    """The wrong codes of the second step (and recovery codes) of one account, from all addresses together:
    SIGN_IN_CODE_MAX_FAILURES within SIGN_IN_CODE_WINDOW_MINUTES. One record per account. Used only once the first step
    was right (web/signin.py), so nobody without it can make an account wait; passkeys and open sessions do not ask."""

    def __init__(self, collection: str = "sign_in_codes") -> None:
        super().__init__(collection)

    def _window(self) -> int:
        return settings.sign_in_code_window_minutes * 60

    def _limits(self) -> tuple[int, int]:
        return settings.sign_in_code_max_failures, settings.sign_in_code_max_failures

    def wait_for(self, username: str) -> int:
        """0, with one try reserved for the caller, or how many seconds codes for this account wait."""
        return self.try_now(self._key(username), "code")

    def wrong(self, username: str) -> None:
        self.failed(self._key(username), "code")

    def finished(self, username: str) -> None:
        """A sign-in finished: its wrong codes are forgotten."""
        if storage().get(self.collection, self._key(username)) is not None:
            storage().delete(self.collection, self._key(username))

    @staticmethod
    def _key(username: str) -> str:
        return f"account {username}"  # never read as an address (rate_key)


THROTTLE = SignInThrottle()
CODES = CodeThrottle()
