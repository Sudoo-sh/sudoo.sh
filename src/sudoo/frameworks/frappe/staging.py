"""Making a copy of production safe: what is switched off in a staging copy, and in what order.

The order is the protection. The copy is restored while nothing of the application runs and its network has no way
out; it is cleaned directly in the database, because starting Frappe to clean it could already send something; the
result is checked; and only then do the services start. Pausing timed jobs alone is not enough: webhooks run when a
document is saved.

Nothing here runs anything. `plan` gives the steps, and `Cleaning` the SQL of the cleaning ones for the copy at hand.
Everything that reaches out is off unless FRAPPE_STAGING_KEEP names it.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import Enum

from sudoo.config import Settings

Value = str | int | None


class Phase(Enum):
    """In this order; a phase starts when every step of the one before it has succeeded."""

    PREPARE = "prepare"  # before production's data is there
    RESTORE = "restore"
    CLEAN = "clean"  # only the database runs
    CHECK = "check"
    START = "start"


@dataclass(frozen=True, slots=True)
class Turn:
    """Set fields of every record of a DocType (of a single one: its only record)."""

    doctype: str
    values: Mapping[str, Value]
    single: bool = False


@dataclass(frozen=True, slots=True)
class Empty:
    """Delete every record of a DocType."""

    doctype: str


@dataclass(frozen=True, slots=True)
class Forget:
    """Delete every value that was saved encrypted, of any app. Login passwords are not among them."""


@dataclass(frozen=True, slots=True)
class SignOut:
    """Delete every session."""


Action = Turn | Empty | Forget | SignOut


@dataclass(frozen=True, slots=True)
class Step:
    id: str
    phase: Phase
    title: str
    why: str
    actions: tuple[Action, ...] = ()  # what a cleaning step does to the database
    keep: str = ""  # the name in FRAPPE_STAGING_KEEP that leaves this step out; empty: it always runs


def _off(doctype: str, *fields: str, single: bool = False, **more: Value) -> Turn:
    return Turn(doctype, {**dict.fromkeys(fields, 0), **more}, single)


_CLEANING = (
    Step(
        "secrets", Phase.CLEAN, "Delete saved passwords and keys of other services",
        "Covers gateways and integrations of every app, also those the panel does not know.",
        (Forget(),), keep="secrets",
    ),
    Step(
        "email", Phase.CLEAN, "Switch off e-mail accounts and empty the outgoing queue",
        "Queued messages would be sent as soon as sending is allowed; an incoming account would take production's mail.",
        (
            _off("Email Account", "enable_outgoing", "enable_incoming", "enable_auto_reply", "default_outgoing",
                 "default_incoming"),
            Empty("Email Queue Recipient"), Empty("Email Queue"),
            _off("Newsletter", "schedule_sending"),
        ),
        keep="email",
    ),
    Step(
        "notifications", Phase.CLEAN, "Switch off notifications, reports by e-mail and text messages",
        "Addresses for Slack and text messages are not encrypted, so they are removed here.",
        (
            _off("Notification", "enabled"), _off("Auto Email Report", "enabled"), _off("Email Digest", "enabled"),
            Empty("Slack Webhook URL"),
            Turn("SMS Settings", {"sms_gateway_url": ""}, single=True), Empty("SMS Parameter"),
            _off("Push Notification Settings", "enable_push_notification_relay", single=True, api_key=""),
        ),
        keep="notifications",
    ),
    Step(
        "webhooks", Phase.CLEAN, "Switch off webhooks",
        "They run when a document is saved, whether or not timed jobs are paused.",
        (_off("Webhook", "enabled"),), keep="webhooks",
    ),
    Step(
        "automations", Phase.CLEAN, "Switch off automations and AI triggers",
        "They act on their own and can call other services.",
        (
            Turn("Automation Settings", {"disable_automations": 1}, single=True), _off("Flow Trigger", "enabled"),
            _off("Flow Model", "enabled"), _off("Flow Provider", "enabled"),
        ),
        keep="automations",
    ),
    Step(
        "payments", Phase.CLEAN, "Switch payment gateways to their test mode and remove their keys",
        "Stripe, Razorpay and Paymob have no test switch, and some keys are not encrypted.",
        (
            Turn("PayPal Settings", {"paypal_sandbox": 1, "api_username": "", "signature": ""}, single=True),
            Turn("Paytm Settings", {"staging": 1, "merchant_id": ""}, single=True),
            Turn("Razorpay Settings", {"api_key": ""}, single=True),
            Turn("Braintree Settings", {"use_sandbox": 1, "merchant_id": "", "public_key": ""}),
            Turn("GoCardless Settings", {"use_sandbox": 1, "access_token": "", "webhooks_secret": ""}),
            Turn("Mpesa Settings", {"sandbox": 1, "consumer_key": "", "security_credential": ""}),
            Turn("Stripe Settings", {"publishable_key": ""}),
        ),
        keep="payments",
    ),
    Step(
        "integrations", Phase.CLEAN, "Switch off banks, Google, backups to other places and outside look-ups",
        "A copy must not change production's calendars, contacts or backups.",
        (
            _off("Plaid Settings", "enabled", single=True),
            _off("Google Settings", "enable", single=True, api_key=""),
            _off("Google Calendar", "enable"), _off("Google Contacts", "enable"),
            _off("Google Drive", "enable", single=True, refresh_token="", authorization_code=""),
            _off("Dropbox Settings", "enabled", single=True), _off("S3 Backup Settings", "enabled", single=True),
            _off("Website Settings", "enable_google_indexing", single=True, indexing_refresh_token="",
                 indexing_authorization_code="", google_analytics_id=""),
            Turn("Currency Exchange Settings", {"disabled": 1, "access_key": ""}, single=True),
            _off("Geolocation Settings", "enable_address_autocompletion", single=True),
            _off("Video Settings", "enable_youtube_tracking", single=True, api_key=""),
            _off("Print Settings", "enable_print_server", single=True),
        ),
        keep="integrations",
    ),
    Step(
        "sign_ins", Phase.CLEAN, "Sign everyone out and remove API keys and outside sign-ins",
        "A session, token or key of production would work on the copy as well.",
        (
            SignOut(), Empty("OAuth Bearer Token"), Empty("OAuth Authorization Code"), Empty("Token Cache"),
            Turn("OAuth Client", {"client_secret": ""}), Turn("User", {"api_key": None, "reset_password_key": ""}),
            _off("Social Login Key", "enable_social_login"), _off("LDAP Settings", "enabled", single=True),
        ),
        keep="sign_ins",
    ),
    Step(
        "scripts", Phase.CLEAN, "Switch off server scripts",
        "They are code of their own and can call any service, as soon as the copy may reach other networks.",
        (Turn("Server Script", {"disabled": 1}),), keep="scripts",
    ),
)  # fmt: skip

# api_key and mobile_no of a User are unique: they are set to nothing, not to an empty text
_MASKING = Step(
    "personal_data", Phase.CLEAN, "Remove contact details, bank numbers and messages",
    "Names stay, because records are named after them; other apps keep their own personal data.",
    (
        Turn("Contact", {"email_id": "", "phone": "", "mobile_no": ""}),
        Turn("Contact Email", {"email_id": ""}), Turn("Contact Phone", {"phone": ""}),
        Turn("Address", {"address_line1": "-", "address_line2": "", "pincode": "", "email_id": "", "phone": "",
                         "fax": ""}),
        Turn("Customer", {"email_id": "", "mobile_no": "", "primary_address": "", "tax_id": ""}),
        Turn("Supplier", {"email_id": "", "mobile_no": "", "primary_address": "", "tax_id": ""}),
        Turn("Lead", {"email_id": "", "phone": "", "mobile_no": "", "whatsapp_no": "", "fax": ""}),
        Turn("Opportunity", {"contact_email": "", "contact_mobile": "", "phone": "", "whatsapp": "",
                             "address_display": ""}),
        Turn("Employee", {"cell_number": "", "emergency_phone_number": "", "personal_email": "", "company_email": "",
                          "prefered_email": "", "permanent_address": "", "current_address": "", "bank_ac_no": "",
                          "iban": "", "passport_number": "", "date_of_birth": None, "family_background": "",
                          "health_details": ""}),
        Turn("Bank Account", {"iban": "", "bank_account_no": ""}),
        Turn("User", {"phone": "", "mobile_no": None, "birth_date": None, "last_ip": ""}),
        Empty("Communication"), Empty("Comment"),
    ),
)  # fmt: skip

KEEPABLE = tuple(step.keep for step in _CLEANING)
"""What FRAPPE_STAGING_KEEP can name (config.py names the same)."""


def plan(settings: Settings) -> tuple[Step, ...]:
    """The steps that make a staging copy, in order."""
    keep = settings.frappe_staging_kept
    outgoing = settings.frappe_staging_outgoing
    prepare = [
        Step("stop", Phase.PREPARE, "Stop every service except the database",
             "Nothing of the application may run while the copy still has production's settings."),
        Step("empty_queue", Phase.PREPARE, "Start with an empty cache and an empty job queue",
             "Jobs that are already queued run even when timed jobs are paused."),
        Step("site_config", Phase.PREPARE, "Write the copy's own configuration, without production's encryption key",
             "Every secret production saved is then unreadable here."),
    ]  # fmt: skip
    if "secrets" in keep:
        prepare[-1] = Step(
            "site_config", Phase.PREPARE, "Write the copy's own configuration, with production's encryption key",
            "FRAPPE_STAGING_KEEP names the secrets, and they cannot be read without the key.",
        )  # fmt: skip
    prepare.insert(
        1,
        Step("close_network", Phase.PREPARE, "Close the way out of the instance's network",
             "Whatever the cleaning does not know about cannot leave either."),
    )  # fmt: skip
    cleaning = [step for step in _CLEANING if step.keep not in keep]
    if settings.frappe_staging_mask_personal_data:
        cleaning.append(_MASKING)
    after = [
        Step("password", Phase.CLEAN, "Give the administrator a new password",
             "Production's password must not open the copy."),
        Step("check", Phase.CHECK, "Check that everything above is off",
             "The services do not start when one check fails."),
    ]  # fmt: skip
    if outgoing:
        after.append(
            Step("open_network", Phase.START, "Open the way out of the instance's network",
                 "FRAPPE_STAGING_OUTGOING is on.")
        )  # fmt: skip
    after.append(Step("start", Phase.START, "Start the services", "The copy is safe now."))
    restore = Step("restore", Phase.RESTORE, "Restore production's database and files", "The copy itself.")
    return (*prepare, restore, *cleaning, *after)


# ------------------------------------------------------------------ the configuration of the copy

_COPIED = ("max_file_size",)
"""The only keys taken from production's site_config.json. All others are left behind: many are addresses and
passwords of other services, and apps add their own."""


def site_config(production: Mapping[str, object], settings: Settings, stage: str = "staging") -> dict[str, object]:
    """The site_config.json of a copy of `stage`, apart from its own database name and password. Without an encryption key
    Frappe makes a new one."""
    keep = settings.frappe_staging_kept
    result: dict[str, object] = {key: production[key] for key in _COPIED if key in production}
    result["mute_emails"] = 0 if "email" in keep else 1
    result["pause_scheduler"] = 0 if getattr(settings, f"frappe_scheduler_{stage}") else 1
    if "secrets" in keep and "encryption_key" in production:
        result["encryption_key"] = production["encryption_key"]
    return result


# ------------------------------------------------------------------ the SQL of the cleaning

FIELDS_QUERY = (
    "SELECT parent, fieldname FROM `tabDocField` WHERE parenttype = 'DocType'"
    " UNION SELECT name, 'name' FROM `tabDocType`"
)
"""The DocTypes of the copy and their fields: what `Cleaning` is made from."""


class CannotClean(ValueError):
    """A DocType is there without a field this list switches off: the copy must not be started."""


Statement = tuple[str, tuple[Value, ...]]
"""SQL with %s for each value, and the values."""


class Cleaning:
    """The SQL for one copy. A DocType the copy does not have is skipped: apps and versions differ. `older`: the data has
    yet to be migrated, so a field it does not have is skipped too; it is cleaned once more when it is."""

    def __init__(self, fields: Iterable[tuple[str, str]], older: bool = False) -> None:
        self._older = older
        self._fields: dict[str, set[str]] = {}
        for doctype, name in fields:
            self._fields.setdefault(doctype, set()).add(name)
        if "User" not in self._fields:
            raise CannotClean("The restored database has no Frappe site in it.")

    def statements(self, step: Step) -> list[Statement]:
        """What `step` does to the database."""
        result: list[Statement] = []
        for action in self._actions(step):
            match action:
                case Forget():
                    result.append(("DELETE FROM `__Auth` WHERE encrypted = 1", ()))
                case SignOut():
                    result.append(("DELETE FROM `tabSessions`", ()))
                case Empty(doctype) if doctype in self._fields:
                    result.append((f"DELETE FROM `tab{doctype}`", ()))
                case Turn(doctype, values, single) if self._has(doctype, values):
                    if not single:
                        fields = ", ".join(f"`{name}` = %s" for name in values)
                        result.append((f"UPDATE `tab{doctype}` SET {fields}", tuple(values.values())))
                        continue
                    for name, value in values.items():
                        result += [
                            ("DELETE FROM `tabSingles` WHERE doctype = %s AND field = %s", (doctype, name)),
                            ("INSERT INTO `tabSingles` (doctype, field, value) VALUES (%s, %s, %s)",
                             (doctype, name, value if value is None else str(value))),
                        ]  # fmt: skip
        return result

    def checks(self, step: Step) -> list[Statement]:
        """Counts that must all be 0 once `step` has run."""
        result: list[Statement] = []
        for action in self._actions(step):
            match action:
                case Forget():
                    result.append(("SELECT COUNT(*) FROM `__Auth` WHERE encrypted = 1", ()))
                case SignOut():
                    result.append(("SELECT COUNT(*) FROM `tabSessions`", ()))
                case Empty(doctype) if doctype in self._fields:
                    result.append((f"SELECT COUNT(*) FROM `tab{doctype}`", ()))
                case Turn(doctype, values, single) if self._has(doctype, values):
                    for name, value in values.items():
                        if single:
                            result.append((
                                "SELECT 1 - COUNT(*) FROM `tabSingles` WHERE doctype = %s AND field = %s AND value = %s",
                                (doctype, name, str(value)),
                            ))  # fmt: skip
                        elif value is None:
                            result.append((f"SELECT COUNT(*) FROM `tab{doctype}` WHERE `{name}` IS NOT NULL", ()))
                        else:
                            result.append((
                                f"SELECT COUNT(*) FROM `tab{doctype}` WHERE `{name}` IS NULL OR `{name}` <> %s", (value,)
                            ))  # fmt: skip
        return result

    def _actions(self, step: Step) -> Iterable[Action]:
        for action in step.actions:
            if self._older and isinstance(action, Turn):
                known = self._fields.get(action.doctype, set())
                values = {name: value for name, value in action.values.items() if name in known}
                if values:
                    yield Turn(action.doctype, values, action.single)
            else:
                yield action

    def _has(self, doctype: str, values: Iterable[str]) -> bool:
        """Whether the copy has this DocType. Raises CannotClean when it has it without one of the fields."""
        known = self._fields.get(doctype)
        if known is None:
            return False
        missing = sorted(set(values) - known)
        if missing:
            raise CannotClean(f"{doctype} has no {', '.join(missing)}: this version of the app is not known.")
        return True
